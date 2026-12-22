"""One isolated request: a fresh scripted host, engine, workflow and instance.

Every command calls public ``apitomy_flow`` APIs. Engine exceptions become error observations; adapter and
script faults become harness errors.
"""

import json
import uuid
from collections.abc import Callable
from typing import Any

from apitomy_flow import (
    ExpressionError,
    Instant,
    NodeResult,
    Workflow,
    WorkflowEngine,
    WorkflowInstance,
    WorkflowValidationError,
    dump_instance,
    dump_workflow,
    evaluate_condition,
    load_instance,
    load_workflow,
    resolve_expression,
    system_instant,
    validate_expression,
    workflow_from_dict,
)
from apitomy_flow.expressions import classify_template, parse_template, render_template
from apitomy_flow.topology import analyze_parallel_regions
from apitomy_flow.validation import validate_shape, validate_workflow
from tck_adapter import document_ops
from tck_adapter.host import ScriptedHost, parse_status
from tck_adapter.observations import checkpoint, is_mapped, normalized_error, problems, typed_value

_RUNTIME_OPS = frozenset({"start", "complete", "cancel", "timeout", "matchesEvent", "eventKey", "info", "roundTrip"})
_CLASSIFICATION = {"syntax": "invalid", "unsupported": "unsupported"}


class Session:
    """Executes one ``execute``, ``export`` or ``import`` request against a fresh engine."""

    def __init__(self, clock: Callable[[], Instant] = system_instant) -> None:
        """Create a session; ``clock`` is the engine clock (tests inject a fixed one)."""
        self._clock = clock
        self._workflow: Workflow | None = None
        self._instance: WorkflowInstance | None = None
        self._host = ScriptedHost({}, self._start_node_id)
        self._engine = WorkflowEngine()

    def run(self, request: dict[str, Any]) -> dict[str, Any]:
        """Run a validated request and return its observation (or export) response."""
        operation = request["operation"]
        self._host = ScriptedHost(request["host"], self._start_node_id)
        self._engine = WorkflowEngine(
            self._host.provider(), self._host.listeners(), self._host.error_handler(), clock=self._clock
        )
        if operation == "import":
            try:
                self._workflow = load_workflow(json.dumps(request["workflow"]))
                self._instance = load_instance(json.dumps(request["instance"]))
            except Exception as error:
                self._host.harness_error("adapterFailure", f"cannot import runtime wire: {error}")
        observations: list[dict[str, Any]] = []
        for command in request["program"]:
            commandId = command.get("id") if isinstance(command, dict) else None
            self._host.set_command_id(commandId if isinstance(commandId, str) else None)
            observation: dict[str, Any] = {"commandId": commandId}
            observations.append(observation)
            try:
                self._run(command, observation)
            except Exception as error:
                op = command.get("op") if isinstance(command, dict) else None
                self._host.harness_error("adapterFailure", f"{op} failed in the adapter: {error!r}")
        response: dict[str, Any] = {
            "protocolVersion": 1,
            "requestId": request["requestId"],
            "observations": observations,
        }
        if operation in ("export", "import"):
            response["workflow"] = {} if self._workflow is None else json.loads(dump_workflow(self._workflow))
            response["instance"] = {} if self._instance is None else json.loads(dump_instance(self._instance))
        harnessErrors = self._host.finish()
        if operation == "export" and self._instance is None:
            self._host.harness_error("adapterFailure", "export program produced no runtime instance")
        if harnessErrors:
            response["harnessErrors"] = harnessErrors
        return response

    def _run(self, command: dict[str, Any], observation: dict[str, Any]) -> None:
        op = command["op"]
        if op == "expression":
            self._expression(command, observation)
        elif op == "template":
            self._template(command, observation)
        elif op == "validate":
            self._validate(command["workflow"], observation)
        elif op == "definitionRoundTrip":
            parsed = self._parse(command["workflow"], observation)
            if parsed is not None:
                observation["document"] = json.loads(dump_workflow(parsed))
        elif op == "topology":
            self._topology(command, observation)
        elif op in _RUNTIME_OPS:
            self._runtime(command, observation)
        elif op in document_ops.OPS and document_ops.AVAILABLE:
            document_ops.run(command, observation)
        else:
            self._host.harness_error("unsupportedCommand", f"python-runtime-v1 does not implement '{op}'")

    def _expression(self, command: dict[str, Any], observation: dict[str, Any]) -> None:
        source: str = command["source"]
        context = command.get("context") or {}
        event = command.get("event")
        found = validate_expression(source)
        observation["classification"] = _CLASSIFICATION[found[0].category] if found else "supported"
        try:
            value = resolve_expression(source, context=context, event=event)
            typed = typed_value(value)
            if typed is None:
                self._host.harness_error(
                    "unrepresentableValue", f"expression produced a value with no JSON form: {type(value).__name__}"
                )
            else:
                observation["value"] = typed
            observation["condition"] = evaluate_condition(source, context=context, event=event)
        except Exception as error:
            self._observe_error(observation, error)

    def _template(self, command: dict[str, Any], observation: dict[str, Any]) -> None:
        source: str = command["source"]
        context = command.get("context") or {}
        observation["classification"] = classify_template(source)
        try:
            segments = parse_template(source)
        except ValueError as error:
            observation["text"] = None
            observation["error"] = {"category": "template-syntax", "message": str(error)}
            return
        observation["segments"] = [
            {"kind": "expression" if segment.expression else "literal", "text": segment.text} for segment in segments
        ]
        try:
            observation["text"] = render_template(
                source, lambda expression: resolve_expression(expression, context=context)
            )
        except ExpressionError as error:
            observation["text"] = None
            self._observe_error(observation, error)

    def _topology(self, command: dict[str, Any], observation: dict[str, Any]) -> None:
        parsed = self._parse(command["workflow"], observation)
        if parsed is None:
            return
        analysis = analyze_parallel_regions(parsed)
        observation["topology"] = {
            "forks": [{"nodeId": fork, "joinNodeId": analysis.join_for(fork)} for fork in analysis.forks],
            "joins": list(analysis.joins),
            "joinArrivals": {join: list(edges) for join, edges in analysis.arrival_edges.items()},
            "problems": [{"code": problem.code, "nodeId": problem.nodeId} for problem in analysis.problems],
        }

    def _runtime(self, command: dict[str, Any], observation: dict[str, Any]) -> None:
        op = command["op"]
        try:
            if op == "start":
                self._start(command, observation)
            elif self._workflow is None or self._instance is None:
                self._host.harness_error("adapterFailure", f"{op} requires a started instance")
            else:
                self._continue(op, command, observation, self._workflow, self._instance)
        except Exception as error:
            self._observe_error(observation, error)
            if isinstance(error, WorkflowValidationError):
                observation["problems"] = problems(error.problems)
        observation.update(self._host.drain())

    def _start(self, command: dict[str, Any], observation: dict[str, Any]) -> None:
        if command.get("executionMode") == "step":
            self._host.harness_error("unsupportedCommand", "python-runtime-v1 has no step execution mode")
            return
        self._workflow = self._parse(command["workflow"], observation)
        if self._workflow is None:
            return
        if command.get("parkActions", False):
            self._host.parkActions = True
        instanceId = command.get("instanceId", str(uuid.uuid4()))
        self._instance = self._engine.start_workflow(self._workflow, command.get("context") or {}, instanceId)
        observation["state"] = checkpoint(self._instance)

    def _continue(
        self,
        op: str,
        command: dict[str, Any],
        observation: dict[str, Any],
        workflow: Workflow,
        instance: WorkflowInstance,
    ) -> None:
        engine = self._engine
        nodeId: str | None = command.get("nodeId")
        if op == "complete":
            raw = command["result"]
            if "error" in raw:
                self._host.harness_error(
                    "unsupportedCommand",
                    "python-runtime-v1 NodeResult has no error field; complete.result.error cannot be delivered",
                )
                return
            status = parse_status(raw.get("status"))
            if status is None:
                self._host.harness_error("invalidScript", f"unknown result status {raw.get('status')!r}")
                return
            result = NodeResult(status, raw.get("output"))
            if "nodeId" in command:
                self._instance = engine.complete_node(workflow, instance, command["nodeId"], result)
            else:
                self._instance = engine.complete_current_node(workflow, instance, result)
        elif op == "cancel":
            self._instance = engine.cancel_workflow(workflow, instance)
        elif op == "timeout":
            isTask = command.get("kind") == "human-task"
            timeout = engine.on_human_task_timeout if isTask else engine.on_receive_event_timeout
            self._instance = timeout(workflow, instance, command["nodeId"])
        elif op == "matchesEvent":
            observation["matched"] = engine.matches_event(workflow, instance, command["event"], node_id=nodeId)
            return
        elif op == "eventKey":
            observation["key"] = engine.evaluate_event_key(workflow, command["nodeId"], command["event"])
            return
        elif op == "info":
            getter = {
                "action": engine.get_action_info,
                "human-task": engine.get_human_task_info,
                "receive-event": engine.get_receive_event_info,
                "wait": engine.get_wait_info,
            }[command["kind"]]
            info = getter(workflow, instance, nodeId)
            observation["info"] = None if info is None else info.to_dict()
            return
        else:
            self._workflow = load_workflow(dump_workflow(workflow))
            self._instance = load_instance(dump_instance(instance))
        assert self._instance is not None
        observation["state"] = checkpoint(self._instance)

    def _observe_error(self, observation: dict[str, Any], error: Exception) -> None:
        observation["error"] = normalized_error(error)
        if not is_mapped(error):
            self._host.harness_error("adapterFailure", f"unmapped exception {type(error).__name__}: {error}")

    def _validate(self, document: object, observation: dict[str, Any]) -> None:
        """validate_document, with only the codec step's documented ValueError mapped to a definition error."""
        shape = validate_shape(document)
        if shape or not isinstance(document, dict):
            observation["problems"] = problems(shape)
            return
        try:
            workflow = workflow_from_dict(document)
        except ValueError as error:  # codec boundary failure after an empty shape preflight
            observation["error"] = {"category": "definition", "message": str(error)}
            return
        observation["problems"] = problems(validate_workflow(workflow))

    def _parse(self, document: object, observation: dict[str, Any]) -> Workflow | None:
        try:
            if not isinstance(document, dict):
                raise TypeError("workflow must be a JSON object")
            return workflow_from_dict(document)
        except Exception as error:
            observation["error"] = {"category": "definition", "message": str(error)}
            return None

    def _start_node_id(self) -> str | None:
        if self._workflow is None:
            return None
        return next(
            (n.id for n in self._workflow.nodes if n is not None and n.type is not None and n.type.value == "start"),
            None,
        )
