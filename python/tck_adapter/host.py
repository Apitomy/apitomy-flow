"""Request-scoped scripted host built from the closed ``host`` vocabulary of ``case.schema.json``.

It supplies a native executor provider, error handler and listeners, and records append-only observations of
every call. Script exhaustion, invalid responses and unconsumed responses are harness errors, never
fabricated workflow results, even when the engine's own exception boundary catches the raised failure.
"""

from collections.abc import Callable
from typing import Any

from apitomy_flow import (
    ErrorAction,
    ErrorResolution,
    ExecutorProvider,
    NodeExecutionContext,
    NodeExecutor,
    NodeResult,
    NodeResultStatus,
    WorkflowEdge,
    WorkflowError,
    WorkflowErrorHandler,
    WorkflowEventListener,
    WorkflowInstance,
    WorkflowNode,
    thaw,
)
from tck_adapter.observations import HarnessFailure, ScriptedFailure, lower, normalized_error

_MALFORMED_EXECUTOR = ("throw", "nullResult", "nullStatus", "nonStringOutputKey")
_MALFORMED_RECOVERY = ("nullResolution", "nullAction", "unexpectedTarget", "missingTarget", "startTarget")


def parse_status(value: object) -> NodeResultStatus | None:
    """Return the ``NodeResultStatus`` named by a lowercase wire value, or ``None``."""
    return NodeResultStatus.__members__.get(value.upper()) if isinstance(value, str) else None


class _Script:
    """An ordered response script with optional repeat-last and an expected unused suffix."""

    def __init__(self, name: str, script: dict[str, Any]) -> None:
        self.name = name
        self.responses: list[dict[str, Any]] = list(script.get("responses", []))
        self.repeatLast: bool = bool(script.get("repeatLast", False))
        self.expectedUnused: int = int(script.get("expectedUnused", 0))
        self.consumed = 0

    def next(self) -> dict[str, Any] | None:
        if self.consumed < len(self.responses):
            self.consumed += 1
            return self.responses[self.consumed - 1]
        if self.repeatLast and self.responses:
            self.consumed += 1
            return self.responses[-1]
        return None

    def unused(self) -> int:
        return max(0, len(self.responses) - self.consumed)


class ScriptedHost:
    """Replays host scripts and records executor calls, recovery calls, callbacks and harness errors."""

    def __init__(self, host: dict[str, Any], startNodeId: Callable[[], str | None]) -> None:
        """Create a host from a case's ``host`` object; ``startNodeId`` serves ``startTarget`` responses."""
        self._startNodeId = startNodeId
        self._executorScripts = {k: _Script(f"executor {k}", v) for k, v in host.get("executors", {}).items()}
        self._providerScripts = {k: _Script(f"provider {k}", v) for k, v in host.get("provider", {}).items()}
        self._recoveryScript = _Script("recovery", host["recovery"]) if "recovery" in host else None
        self._executors: dict[str, NodeExecutor] = {}
        self._listeners: list[WorkflowEventListener] = [
            _RecordingListener(self, item["name"], item.get("throwOn")) for item in host.get("listeners", [])
        ]
        self._executorCalls: list[dict[str, Any]] = []
        self._recoveryCalls: list[dict[str, Any]] = []
        self._callbacks: list[dict[str, Any]] = []
        self._harnessErrors: list[dict[str, Any]] = []
        self._commandId: str | None = None
        self.parkActions = False

    def set_command_id(self, commandId: str | None) -> None:
        """Attribute subsequently recorded harness errors to ``commandId``."""
        self._commandId = commandId

    def provider(self) -> ExecutorProvider:
        """Return the scripted provider; without a provider script, executor-scripted types resolve."""
        return _ScriptedProvider(self)

    def error_handler(self) -> WorkflowErrorHandler | None:
        """Return the scripted handler, or ``None`` (engine default fail) without a recovery script."""
        return None if self._recoveryScript is None else _RecordingErrorHandler(self)

    def listeners(self) -> list[WorkflowEventListener]:
        """Return the scripted listeners in registration order."""
        return list(self._listeners)

    def drain(self) -> dict[str, list[dict[str, Any]]]:
        """Return and clear the executor calls, recovery calls and callbacks recorded since the last drain."""
        drained = {
            "executorCalls": self._executorCalls,
            "recoveryCalls": self._recoveryCalls,
            "callbacks": self._callbacks,
        }
        self._executorCalls, self._recoveryCalls, self._callbacks = [], [], []
        return drained

    def harness_error(self, kind: str, message: str) -> None:
        """Record a harness error attributed to the current command."""
        error: dict[str, Any] = {"kind": kind, "message": message}
        if self._commandId is not None:
            error["commandId"] = self._commandId
        self._harnessErrors.append(error)

    def finish(self) -> list[dict[str, Any]]:
        """Report scripts whose unused responses differ from the expected suffix; return all harness errors."""
        self._commandId = None
        scripts = [*self._executorScripts.values(), *self._providerScripts.values()]
        if self._recoveryScript is not None:
            scripts.append(self._recoveryScript)
        for script in scripts:
            if script.unused() != script.expectedUnused:
                self.harness_error(
                    "unusedResponses",
                    f"{script.name} left {script.unused()} unused response(s); expected {script.expectedUnused}",
                )
        return self._harnessErrors

    def _next(self, script: _Script) -> dict[str, Any]:
        response = script.next()
        if response is None:
            self.harness_error("scriptExhausted", f"{script.name} has no response for call {script.consumed}")
            raise HarnessFailure(f"{script.name} script exhausted")
        return response

    def _invalid(self, scriptName: str, response: object) -> HarnessFailure:
        self.harness_error("invalidScript", f"{scriptName} has an unknown response {response}")
        return HarnessFailure(f"{scriptName} script is invalid")

    def _executor(self, actionType: str) -> NodeExecutor:
        if actionType not in self._executors:
            self._executors[actionType] = _ScriptedExecutor(self, actionType)
        return self._executors[actionType]


class _ScriptedProvider(ExecutorProvider):
    def __init__(self, host: ScriptedHost) -> None:
        self._host = host

    def get_executor(self, action_type: str) -> NodeExecutor | None:
        host = self._host
        script = host._providerScripts.get(action_type)
        if script is None:
            known = action_type in host._executorScripts or host.parkActions
            return host._executor(action_type) if known else None
        response = host._next(script)
        kind = response.get("kind")
        if kind == "executor":
            return host._executor(action_type)
        if kind == "missing":
            return None
        if kind == "throw":
            raise ScriptedFailure(response.get("message", ""))
        raise host._invalid(script.name, response)


class _ScriptedExecutor(NodeExecutor):
    def __init__(self, host: ScriptedHost, actionType: str) -> None:
        self._host = host
        self._actionType = actionType

    def action_type(self) -> str:
        return self._actionType

    def execute(self, context: NodeExecutionContext) -> NodeResult:
        host = self._host
        call: dict[str, Any] = {
            "actionType": self._actionType,
            "nodeId": context.node.id,
            "inputs": thaw(context.inputs),
        }
        host._executorCalls.append(call)
        script = host._executorScripts.get(self._actionType)
        if script is None and host.parkActions:
            call["response"] = "result"
            return NodeResult(NodeResultStatus.PENDING, {})
        response = None if script is None else script.next()
        if response is None:
            call["response"] = "exhausted"
            host.harness_error(
                "scriptExhausted", f"executor {self._actionType} has no response for node {context.node.id}"
            )
            raise HarnessFailure(f"executor {self._actionType} script exhausted")
        kind = response.get("kind")
        form = response.get("form") if kind == "malformed" else kind
        status = parse_status(response.get("status"))
        known = (form == "result" and status is not None) or form in _MALFORMED_EXECUTOR
        call["response"] = form if known else "invalid"
        if not known:
            raise host._invalid(f"executor {self._actionType}", response)
        if form == "result":
            return NodeResult(status, response.get("output"))
        if form == "throw":
            raise ScriptedFailure(response.get("message", ""))
        if form == "nullResult":
            return None  # type: ignore[return-value]
        if form == "nullStatus":
            return NodeResult(None, {})
        return NodeResult(NodeResultStatus.COMPLETED, {1: "non-string key"})  # type: ignore[dict-item]


class _RecordingErrorHandler(WorkflowErrorHandler):
    def __init__(self, host: ScriptedHost) -> None:
        self._host = host

    def handle_error(
        self, instance: WorkflowInstance, node: WorkflowNode, result: NodeResult | None, error: WorkflowError
    ) -> ErrorResolution:
        host = self._host
        cause = error.cause
        call: dict[str, Any] = {
            "phase": error.phase.value,
            "nodeId": error.nodeId,
            "edgeId": error.edgeId,
            "expression": error.expression,
            "field": error.field,
            "handlerNodeId": node.id,
            "resultStatus": None if result is None else lower(result.status),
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
        host._recoveryCalls.append(call)
        assert host._recoveryScript is not None
        response = host._recoveryScript.next()
        if response is None:
            call["response"] = "exhausted"
            host.harness_error("scriptExhausted", f"recovery has no response for {call['phase']}")
            raise HarnessFailure("recovery script exhausted")
        kind = response.get("kind")
        action = ErrorAction.__members__.get(str(response.get("action")).upper())
        if kind == "resolution":
            form = "invalid" if action is None else str(lower(action))
        elif kind == "throw":
            form = "throw"
        elif kind == "malformed" and response.get("form") in _MALFORMED_RECOVERY:
            form = str(response["form"])
        else:
            form = "invalid"
        call["response"] = form
        if form == "invalid":
            raise host._invalid("recovery", response)
        if form == "throw":
            raise ScriptedFailure(response.get("message", ""))
        if form == "nullResolution":
            return None  # type: ignore[return-value]
        if form == "nullAction":
            return ErrorResolution(None)
        if form == "unexpectedTarget":
            return ErrorResolution(ErrorAction.RETRY, node.id)
        if form == "missingTarget":
            return ErrorResolution(ErrorAction.TRANSITION, None)
        if form == "startTarget":
            return ErrorResolution(ErrorAction.TRANSITION, host._startNodeId())
        return ErrorResolution(action, response.get("targetNodeId"))


class _RecordingListener(WorkflowEventListener):
    def __init__(self, host: ScriptedHost, name: str, throwOn: str | None) -> None:
        self._host = host
        self._name = name
        self._throwOn = throwOn

    def _record(self, callback: str, instance: WorkflowInstance, **details: Any) -> None:
        entry = {"listener": self._name, "callback": callback, "status": lower(instance.status), **details}
        self._host._callbacks.append(entry)
        if callback == self._throwOn:
            entry["threw"] = True
            raise ScriptedFailure(f"listener {self._name} throws on {callback}")

    def on_workflow_started(self, instance: WorkflowInstance) -> None:
        self._record("workflowStarted", instance)

    def on_node_entered(self, instance: WorkflowInstance, node: WorkflowNode) -> None:
        self._record("nodeEntered", instance, nodeId=node.id)

    def on_node_completed(self, instance: WorkflowInstance, node: WorkflowNode, result: NodeResult | None) -> None:
        status = None if result is None else lower(result.status)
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
