"""Local data-driven run of shared runtime cases (lifecycle through recovery, introspection, events).

A minimal scripted host mirrors the Java TCK adapter's observation shapes for the commands this engine
supports today. The independent ``tools/tck`` runner and the full Python adapter remain the authority.
Cases using commands this local host does not drive yet are reported as explicit skips with reasons.
"""

import json
import uuid
from typing import Any

import pytest
from tck_support import TCK, check, pointer, profile_assertions

from apitomy_flow import (
    ErrorAction,
    ErrorResolution,
    ExecutorProvider,
    NodeExecutionContext,
    NodeExecutor,
    NodeResult,
    NodeResultStatus,
    Workflow,
    WorkflowEdge,
    WorkflowEngine,
    WorkflowError,
    WorkflowErrorHandler,
    WorkflowEventListener,
    WorkflowInstance,
    WorkflowNode,
    WorkflowStateError,
    WorkflowValidationError,
    instance_from_dict,
    instance_to_dict,
    thaw,
    workflow_from_dict,
)
from apitomy_flow.expressions import ExpressionError
from apitomy_flow.validation import validate_document

FILES = ("lifecycle", "actions", "history", "budgets", "parallel", "recovery", "introspection", "events")
SUPPORTED_OPS = {"start", "complete", "cancel", "roundTrip", "validate", "info", "timeout", "matchesEvent", "eventKey"}


class ScriptedFailure(Exception):
    """A scripted host ``throw``."""


class HarnessFailure(Exception):
    """A script fault (exhaustion or invalid response)."""


def _lower(value: Any) -> str | None:
    return None if value is None else value.name.lower().replace("_", "-")


def _status(text: object) -> NodeResultStatus | None:
    return NodeResultStatus.__members__.get(str(text).upper())


def normalized_error(error: BaseException | None) -> dict[str, Any] | None:
    """Normalize an exception per the README error categories."""
    if error is None:
        return None
    result: dict[str, Any]
    if isinstance(error, WorkflowError):
        result = {"category": "workflow-error", "phase": error.phase.value}
        for key in ("nodeId", "edgeId", "expression", "field"):
            if getattr(error, key) is not None:
                result[key] = getattr(error, key)
    elif isinstance(error, WorkflowValidationError):
        result = {"category": "validation"}
    elif isinstance(error, ExpressionError):
        result = {"category": "expression", "expression": error.expression}
    elif isinstance(error, WorkflowStateError):
        result = {"category": "invalid-call"}
    elif isinstance(error, ValueError | TypeError):
        result = {"category": "invalid-argument"}
    elif isinstance(error, ScriptedFailure):
        result = {"category": "scripted"}
    else:
        result = {"category": "harness"}
    if str(error):
        result["message"] = str(error)
    return result


class Script:
    """An ordered response script."""

    def __init__(self, script: dict[str, Any]) -> None:
        self.responses = script.get("responses", [])
        self.repeatLast = script.get("repeatLast", False)
        self.expectedUnused = script.get("expectedUnused", 0)
        self.consumed = 0

    def next(self) -> dict[str, Any] | None:
        if self.consumed < len(self.responses):
            self.consumed += 1
            return self.responses[self.consumed - 1]  # type: ignore[no-any-return]
        if self.repeatLast and self.responses:
            self.consumed += 1
            return self.responses[-1]  # type: ignore[no-any-return]
        return None

    def unused(self) -> int:
        return max(0, len(self.responses) - self.consumed)


class Host:
    """Request-scoped scripted host recording executor, recovery, and listener observations."""

    def __init__(self, host: dict[str, Any], startNodeId: Any) -> None:
        self.executorScripts = {k: Script(v) for k, v in host.get("executors", {}).items()}
        self.providerScripts = {k: Script(v) for k, v in host.get("provider", {}).items()}
        self.recoveryScript = Script(host["recovery"]) if "recovery" in host else None
        self.startNodeId = startNodeId
        self.parkActions = False
        self.executorCalls: list[dict[str, Any]] = []
        self.recoveryCalls: list[dict[str, Any]] = []
        self.callbacks: list[dict[str, Any]] = []
        self.harnessErrors: list[str] = []
        self.listeners = [_Listener(self, item["name"], item.get("throwOn")) for item in host.get("listeners", [])]

    def provider(self) -> ExecutorProvider:
        host = self

        class Provider(ExecutorProvider):
            def get_executor(self, action_type: str) -> NodeExecutor | None:
                script = host.providerScripts.get(action_type)
                if script is None:
                    known = action_type in host.executorScripts or host.parkActions
                    return _Executor(host, action_type) if known else None
                response = host.next(script, "provider")
                kind = response.get("kind")
                if kind == "executor":
                    return _Executor(host, action_type)
                if kind == "missing":
                    return None
                if kind == "throw":
                    raise ScriptedFailure(response.get("message"))
                host.harnessErrors.append(f"invalid provider response {response}")
                raise HarnessFailure("invalid provider script")

        return Provider()

    def error_handler(self) -> WorkflowErrorHandler | None:
        return None if self.recoveryScript is None else _Handler(self)

    def next(self, script: Script, name: str) -> dict[str, Any]:
        response = script.next()
        if response is None:
            self.harnessErrors.append(f"{name} script exhausted")
            raise HarnessFailure(f"{name} script exhausted")
        return response

    def drain(self) -> dict[str, list[dict[str, Any]]]:
        drained = {
            "executorCalls": self.executorCalls,
            "recoveryCalls": self.recoveryCalls,
            "callbacks": self.callbacks,
        }
        self.executorCalls, self.recoveryCalls, self.callbacks = [], [], []
        return drained

    def finish(self) -> None:
        scripts = [*self.executorScripts.values(), *self.providerScripts.values()]
        if self.recoveryScript is not None:
            scripts.append(self.recoveryScript)
        for script in scripts:
            if script.unused() != script.expectedUnused:
                self.harnessErrors.append(f"script left {script.unused()} unused response(s)")


class _Executor(NodeExecutor):
    def __init__(self, host: Host, actionType: str) -> None:
        self.host = host
        self.actionTypeName = actionType

    def action_type(self) -> str:
        return self.actionTypeName

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        call: dict[str, Any] = {"actionType": self.actionTypeName, "nodeId": context.node.id}
        call["inputs"] = thaw(context.inputs)
        self.host.executorCalls.append(call)
        script = self.host.executorScripts.get(self.actionTypeName)
        if script is None and self.host.parkActions:
            call["response"] = "result"
            return NodeResult(NodeResultStatus.PENDING, {})
        response = script.next() if script is not None else None
        if response is None:
            call["response"] = "exhausted"
            self.host.harnessErrors.append(f"executor {self.actionTypeName} exhausted")
            raise HarnessFailure("executor script exhausted")
        kind = response.get("kind")
        form = response.get("form") if kind == "malformed" else kind
        status = _status(response.get("status"))
        known = (form == "result" and status is not None) or form in (
            "throw",
            "nullResult",
            "nullStatus",
            "nonStringOutputKey",
        )
        call["response"] = form if known else "invalid"
        if not known:
            self.host.harnessErrors.append(f"invalid executor response {response}")
            raise HarnessFailure("invalid executor script")
        if form == "result":
            return NodeResult(status, response.get("output"))
        if form == "throw":
            raise ScriptedFailure(response.get("message"))
        if form == "nullResult":
            return None  # type: ignore[return-value]
        if form == "nullStatus":
            return NodeResult(None, {})
        return NodeResult(NodeResultStatus.COMPLETED, {1: "non-string key"})  # type: ignore[dict-item]


class _Handler(WorkflowErrorHandler):
    def __init__(self, host: Host) -> None:
        self.host = host

    def handle_error(
        self, instance: WorkflowInstance, node: WorkflowNode, result: NodeResult | None, error: WorkflowError
    ) -> ErrorResolution:
        cause = error.cause
        call: dict[str, Any] = {
            "phase": error.phase.value,
            "nodeId": error.nodeId,
            "edgeId": error.edgeId,
            "expression": error.expression,
            "field": error.field,
            "handlerNodeId": node.id,
            "resultStatus": None if result is None or result.status is None else _lower(result.status),
            "hasCause": cause is not None,
        }
        if cause is not None:
            call["causeCategory"] = (
                "scripted"
                if isinstance(cause, ScriptedFailure)
                else "harness"
                if isinstance(cause, HarnessFailure)
                else "engine"
            )
            if isinstance(cause, ScriptedFailure):
                call["causeMessage"] = str(cause)
        call["suppressedCount"] = 0 if error.original is None else 1
        self.host.recoveryCalls.append(call)
        assert self.host.recoveryScript is not None
        response = self.host.recoveryScript.next()
        if response is None:
            call["response"] = "exhausted"
            self.host.harnessErrors.append("recovery exhausted")
            raise HarnessFailure("recovery script exhausted")
        kind = response.get("kind")
        action = ErrorAction.__members__.get(str(response.get("action")).upper())
        if kind == "resolution":
            form = "invalid" if action is None else _lower(action)
        elif kind == "throw":
            form = "throw"
        elif kind == "malformed" and response.get("form") in (
            "nullResolution",
            "nullAction",
            "unexpectedTarget",
            "missingTarget",
            "startTarget",
        ):
            form = response["form"]
        else:
            form = "invalid"
        call["response"] = form
        if form == "invalid":
            self.host.harnessErrors.append(f"invalid recovery response {response}")
            raise HarnessFailure("invalid recovery script")
        if form == "throw":
            raise ScriptedFailure(response.get("message"))
        if form == "nullResolution":
            return None  # type: ignore[return-value]
        if form == "nullAction":
            return ErrorResolution(None)
        if form == "unexpectedTarget":
            return ErrorResolution(ErrorAction.RETRY, node.id)
        if form == "missingTarget":
            return ErrorResolution(ErrorAction.TRANSITION, None)
        if form == "startTarget":
            return ErrorResolution(ErrorAction.TRANSITION, self.host.startNodeId())
        return ErrorResolution(action, response.get("targetNodeId"))


class _Listener(WorkflowEventListener):
    def __init__(self, host: Host, name: str, throwOn: str | None) -> None:
        self.host = host
        self.name = name
        self.throwOn = throwOn

    def _record(self, callback: str, instance: WorkflowInstance, **details: Any) -> None:
        entry = {"listener": self.name, "callback": callback, "status": _lower(instance.status), **details}
        self.host.callbacks.append(entry)
        if callback == self.throwOn:
            entry["threw"] = True
            raise ScriptedFailure(f"listener {self.name} throws on {callback}")

    def on_workflow_started(self, instance: WorkflowInstance) -> None:
        self._record("workflowStarted", instance)

    def on_node_entered(self, instance: WorkflowInstance, node: WorkflowNode) -> None:
        self._record("nodeEntered", instance, nodeId=node.id)

    def on_node_completed(self, instance: WorkflowInstance, node: WorkflowNode, result: NodeResult | None) -> None:
        status = None if result is None or result.status is None else _lower(result.status)
        output = None if result is None or result.output is None else thaw(result.output)
        self._record("nodeCompleted", instance, nodeId=node.id, resultStatus=status, output=output)

    def on_edge_followed(self, instance: WorkflowInstance, edge: WorkflowEdge) -> None:
        self._record("edgeFollowed", instance, edgeId=edge.id)

    def on_workflow_completed(self, instance: WorkflowInstance) -> None:
        self._record("workflowCompleted", instance)

    def on_workflow_failed(self, instance: WorkflowInstance, error: Exception | None) -> None:
        self._record("workflowFailed", instance, error=normalized_error(error))

    def on_workflow_cancelled(self, instance: WorkflowInstance) -> None:
        self._record("workflowCancelled", instance)


def checkpoint(instance: WorkflowInstance) -> dict[str, Any]:
    """Behavioral checkpoint per the README observation contract."""
    history = []
    for entry in instance.history or ():
        visit: dict[str, Any] = {
            "nodeId": entry.node_id,
            "branchId": entry.branch_id,
            "edgeId": entry.edge_id,
            "completed": entry.completed_on is not None,
            "output": thaw(entry.output),
        }
        if entry.input is not None:
            visit["input"] = thaw(entry.input)
        if entry.title is not None:
            visit["title"] = entry.title
        if entry.body is not None:
            visit["body"] = entry.body
        history.append(visit)
    return {
        "instanceId": instance.id,
        "workflowId": instance.workflow_id,
        "status": None if instance.status is None else instance.status.value,
        "currentNodeId": instance.current_node_id,
        "context": thaw(instance.context),
        "activeBranches": [{"branchId": b.branch_id, "nodeId": b.node_id} for b in instance.active_branches],
        "joinArrivals": thaw(instance.join_arrivals),
        "failureReason": instance.failure_reason,
        "history": history,
    }


def execute(case: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Run ``case``'s program and return observations by command ID plus harness errors."""
    state: dict[str, Any] = {"workflow": None, "instance": None}

    def startNodeId() -> str | None:
        flow: Workflow | None = state["workflow"]
        if flow is None:
            return None
        return next(
            (n.id for n in flow.nodes if n is not None and n.type is not None and n.type.value == "start"), None
        )

    host = Host(case.get("host", {}), startNodeId)
    engine = WorkflowEngine(host.provider(), host.listeners, host.error_handler())
    observations: dict[str, dict[str, Any]] = {}
    for command in case["program"]:
        observation: dict[str, Any] = {"commandId": command["id"]}
        observations[command["id"]] = observation
        op = command["op"]
        try:
            if op == "validate":
                observation["problems"] = [p.to_dict() for p in validate_document(command["workflow"])]
                continue
            if op == "start":
                try:
                    flow = workflow_from_dict(command["workflow"])
                except Exception as error:
                    observation["error"] = {"category": "definition", "message": str(error)}
                    continue
                state["workflow"] = flow
                host.parkActions = command.get("parkActions", False)
                instanceId = command.get("instanceId", str(uuid.uuid4()))
                state["instance"] = engine.start_workflow(flow, command.get("context") or {}, instanceId)
            elif op == "complete":
                raw = command["result"]
                result = NodeResult(_status(raw.get("status")), raw.get("output"))
                if "nodeId" in command:
                    state["instance"] = engine.complete_node(
                        state["workflow"], state["instance"], command["nodeId"], result
                    )
                else:
                    state["instance"] = engine.complete_current_node(state["workflow"], state["instance"], result)
            elif op == "cancel":
                state["instance"] = engine.cancel_workflow(state["workflow"], state["instance"])
            elif op == "info":
                observation["info"] = _info(engine, state["workflow"], state["instance"], command)
                continue
            elif op == "timeout":
                state["instance"] = engine.on_receive_event_timeout(
                    state["workflow"], state["instance"], command["nodeId"]
                )
            elif op == "matchesEvent":
                observation["matched"] = engine.matches_event(
                    state["workflow"], state["instance"], command["event"], node_id=command.get("nodeId")
                )
                continue
            elif op == "eventKey":
                observation["key"] = engine.evaluate_event_key(state["workflow"], command["nodeId"], command["event"])
                continue
            elif op == "roundTrip":
                state["instance"] = instance_from_dict(json.loads(json.dumps(instance_to_dict(state["instance"]))))
            observation["state"] = checkpoint(state["instance"])
        except Exception as error:
            observation["error"] = normalized_error(error)
            if isinstance(error, WorkflowValidationError):
                observation["problems"] = [p.to_dict() for p in error.problems]
        finally:
            observation.update(host.drain())
    host.finish()
    return observations, host.harnessErrors


def _info(engine: WorkflowEngine, flow: Workflow, instance: WorkflowInstance, command: dict[str, Any]) -> Any:
    """Observe one ``info`` command as the protocol ``nodeInfo`` shape (or ``None``)."""
    getter = {
        "action": engine.get_action_info,
        "human-task": engine.get_human_task_info,
        "receive-event": engine.get_receive_event_info,
        "wait": engine.get_wait_info,
    }[command["kind"]]
    info = getter(flow, instance, command.get("nodeId"))
    return None if info is None else info.to_dict()


def _cases() -> list[Any]:
    """Every runtime case as a pytest param; inapplicable or not-yet-drivable cases are explicit skips."""
    profiles = json.loads((TCK / "profiles.json").read_text(encoding="utf-8"))["profiles"]
    capabilities = profiles["python-runtime-v1"]["capabilities"]
    params: list[Any] = []
    for name in FILES:
        for case in json.loads((TCK / "cases" / f"{name}.json").read_text(encoding="utf-8"))["cases"]:
            unsupported = [cap for cap in case["requires"] if capabilities.get(cap, {}).get("status") != "required"]
            missing = sorted({command["op"] for command in case["program"]} - SUPPORTED_OPS)
            if unsupported:
                reason = f"capability not required by python-runtime-v1: {', '.join(unsupported)}"
                params.append(pytest.param(case, id=case["id"], marks=pytest.mark.skip(reason=reason)))
            elif missing:
                reason = f"pending: local host does not drive op(s) {', '.join(missing)} yet"
                params.append(pytest.param(case, id=case["id"], marks=pytest.mark.skip(reason=reason)))
            else:
                params.append(pytest.param(case, id=case["id"]))
    return params


@pytest.mark.parametrize("case", _cases())
def test_runtime_case(case: dict[str, Any]) -> None:
    observations, harnessErrors = execute(case)
    assert harnessErrors == []

    for assertion in profile_assertions(case):
        check(pointer(observations[assertion["at"]], assertion["path"]), assertion)
