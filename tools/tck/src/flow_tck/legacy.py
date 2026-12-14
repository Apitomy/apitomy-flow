"""Deterministic migration of the legacy ``conformance/*.json`` vectors into TCK v1 cases.

This is a format converter, not an engine: every expected value comes from a legacy fixture or from the
assertions its legacy runners made (``ConformanceTest``, ``ParallelTopologyTest``, the change-set and
content-revision tests, and the Vitest conformance suites). Values that the legacy runners obtained from an
engine at test time (the content revision used for ``"@current"`` change sets and the state-dependent
completion order of parallel resume drivers) are pinned in ``legacy-characterization.json``; the generated
cases re-assert them so a wrong pin fails instead of being trusted.

``expand_legacy`` dispatches on a closed set of legacy formats keyed by source file name; an unknown source
fails. ``materialize_budget_fixture`` produces the concrete per-profile budget workflows, so the browser's
ACTION→WAIT substitution is reviewable test data rather than hidden test code.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

JsonObject = dict[str, Any]
Case = JsonObject

#: Profiles named by profile-specific variants.
JAVA: str = "java-runtime-v1"
PYTHON: str = "python-runtime-v1"
BROWSER: str = "browser-simulation-v1"
RUNTIME_PROFILES: list[str] = [JAVA, PYTHON]
SUBSET_PROFILES: list[str] = [BROWSER, PYTHON]

#: Pinned values that legacy runners obtained from an engine at test time (see module docstring).
CHARACTERIZATION_FILE: str = "legacy-characterization.json"

#: Legacy expression fixtures whose case ID predates the migration.
EXPRESSION_ID_OVERRIDES: dict[str, str] = {"numeric coercion": "expression.common.numeric-string-addition"}

#: Legacy budget transition-limit failure text checked by every legacy budget runner.
TRANSITION_LIMIT_PATTERN: str = "transition limit"


class LegacyFormatError(ValueError):
    """Raised for a legacy source whose format is not in the closed format registry."""


@dataclass(frozen=True)
class BudgetParameters:
    """One legacy budget vector: either resume-segment (``budgets.json``) or fork (``fork-budgets.json``)."""

    kind: str
    transitionsPerResume: int = 0
    prefixMoves: int = 0
    children: int = 0


def slug(name: str) -> str:
    """Return a case-ID segment for a legacy fixture name."""
    value = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not value:
        raise ValueError(f"legacy name {name!r} has no case-ID form")
    return value


def _eq(at: str, path: str, value: Any) -> JsonObject:
    return {"at": at, "path": path, "op": "equals", "value": value}


def _contains(at: str, path: str, value: JsonObject) -> JsonObject:
    return {"at": at, "path": path, "op": "containsFields", "value": value}


def _length(at: str, path: str, value: int) -> JsonObject:
    return {"at": at, "path": path, "op": "length", "value": value}


def _absent(at: str, path: str) -> JsonObject:
    return {"at": at, "path": path, "op": "absent"}


def _present(at: str, path: str) -> JsonObject:
    return {"at": at, "path": path, "op": "present"}


def _pattern(at: str, path: str, value: str) -> JsonObject:
    return {"at": at, "path": path, "op": "matchesPattern", "value": value}


def _pointer(token: str | int) -> str:
    return str(token).replace("~", "~0").replace("/", "~1")


def _has_array(value: Any) -> bool:
    if isinstance(value, list):
        return True
    if isinstance(value, dict):
        return any(_has_array(item) for item in value.values())
    return False


def supplied_field_assertions(at: str, path: str, supplied: Any) -> list[JsonObject]:
    """Assert that every supplied field survives at ``path`` (legacy ``assertSuppliedFields``/``toMatchObject``).

    Objects may gain fields (absent optional fields materialized as null/defaults); arrays keep their exact
    length and order; scalars are compared exactly by JSON type.
    """
    if isinstance(supplied, dict):
        if not _has_array(supplied):
            return [_contains(at, path, supplied)]
        result: list[JsonObject] = [_present(at, path)] if not supplied else []
        for key, value in supplied.items():
            result.extend(supplied_field_assertions(at, f"{path}/{_pointer(key)}", value))
        return result
    if isinstance(supplied, list):
        result = [_length(at, path, len(supplied))]
        for index, item in enumerate(supplied):
            result.extend(supplied_field_assertions(at, f"{path}/{index}", item))
        return result
    return [_eq(at, path, supplied)]


def _problem_assertions(at: str, problems: list[str], edgeIds: set[str]) -> list[JsonObject]:
    """Convert legacy ``code:severity:site`` strings, where the site is ``edgeId ?? nodeId``."""
    result = [_length(at, "/problems", len(problems))]
    for index, problem in enumerate(problems):
        code, severity, site = problem.split(":", 2)
        siteFields: JsonObject = {"edgeId": site} if site in edgeIds else {"nodeId": site, "edgeId": None}
        result.append(_contains(at, f"/problems/{index}", {"code": code, "severity": severity, **siteFields}))
    return result


def _case(caseId: str, requires: list[str], program: list[JsonObject], assertions: list[JsonObject],
          provenance: str, variants: list[JsonObject] | None = None, description: str | None = None) -> Case:
    case: Case = {"id": caseId}
    if description:
        case["description"] = description
    case["requires"] = requires
    case["provenance"] = [provenance]
    case["program"] = program
    case["assertions"] = assertions
    if variants:
        case["variants"] = variants
    return case


def _variant(profiles: list[str], deviationId: str, assertions: list[JsonObject]) -> JsonObject:
    return {"profiles": profiles, "deviationId": deviationId, "assertions": assertions}


# ---------------------------------------------------------------------------------------------------------
# expressions.json
# ---------------------------------------------------------------------------------------------------------

def expression_workflow(expression: str) -> JsonObject:
    """The legacy two-site workflow: the expression as an edge condition and as an event-output mapping."""
    return {
        "id": "expression", "name": "Expression",
        "nodes": [
            {"id": "start", "name": "Start", "type": "start", "config": {"inputs": []},
             "position": {"x": 0, "y": 0}},
            {"id": "event", "name": "Event", "type": "receive-event", "position": {"x": 100, "y": 0},
             "config": {"eventType": "test", "outputs": [{"contextKey": "result", "expression": expression}]}},
            {"id": "end", "name": "End", "type": "end", "config": {}, "position": {"x": 200, "y": 0}},
        ],
        "edges": [
            {"id": "condition", "source": "start", "target": "event", "condition": expression, "priority": 0,
             "isDefault": False},
            {"id": "fallback", "source": "start", "target": "end", "priority": 1, "isDefault": True},
            {"id": "finish", "source": "event", "target": "end", "priority": 0, "isDefault": False},
        ],
    }


def _expression_problems(at: str, codes: list[tuple[str, str]]) -> list[JsonObject]:
    """Problems for the two expression sites: (code, severity) for the condition edge, then the event node."""
    if not codes:
        return [_eq(at, "/problems", [])]
    (edgeCode, edgeSeverity), (nodeCode, nodeSeverity) = codes
    return [
        _length(at, "/problems", 2),
        _contains(at, "/problems/0", {"code": edgeCode, "severity": edgeSeverity, "edgeId": "condition"}),
        _contains(at, "/problems/1", {"code": nodeCode, "severity": nodeSeverity, "nodeId": "event",
                                      "edgeId": None}),
    ]


def _expand_expressions(rows: list[JsonObject], source: str) -> list[Case]:
    cases: list[Case] = []
    for row in rows:
        name: str = row["name"]
        expression: str = row["expression"]
        unsupported = row.get("browser") == "unsupported"
        caseId = EXPRESSION_ID_OVERRIDES.get(
            name, f"expression.{'dialect' if unsupported else 'common'}.{slug(name)}")
        evaluate: JsonObject = {"id": "evaluate", "op": "expression", "source": expression}
        if "context" in row:
            evaluate["context"] = row["context"]
        if "event" in row:
            evaluate["event"] = row["event"]
        program = [evaluate]
        requires = ["expression-common-v1"]
        validates = bool(expression.strip())
        if validates:
            program.append({"id": "validate", "op": "validate", "workflow": expression_workflow(expression)})
            requires.append("validation-v1")
        positive = [
            _eq("evaluate", "/classification", "supported"),
            _eq("evaluate", "/value", {"kind": "json", "value": row.get("value")}),
            _eq("evaluate", "/condition", row.get("condition", row.get("value") is True)),
            _absent("evaluate", "/error"),
        ]
        if validates:
            positive.extend(_expression_problems("validate", []))
        provenance = f"conformance/expressions.json#{name}"
        if row.get("invalid"):
            assertions = [
                _eq("evaluate", "/classification", "invalid"),
                _contains("evaluate", "/error", {"category": "expression"}),
                _absent("evaluate", "/value"),
                _absent("evaluate", "/condition"),
            ]
            assertions.extend(_expression_problems("validate", [("INVALID_CONDITION", "warning"),
                                                                ("INVALID_OUTPUT_EXPRESSION", "error")]))
            cases.append(_case(caseId, requires, program, assertions, provenance))
        elif row.get("error"):
            assertions = [
                _eq("evaluate", "/classification", "supported"),
                _contains("evaluate", "/error", {"category": "expression"}),
                _absent("evaluate", "/value"),
                _absent("evaluate", "/condition"),
            ]
            assertions.extend(_expression_problems("validate", []))
            cases.append(_case(caseId, requires, program, assertions, provenance))
        elif unsupported:
            program.append({"id": "import", "op": "definitionRoundTrip",
                            "workflow": expression_workflow(expression)})
            requires.append("definition-v1")
            rejected = [
                _eq("evaluate", "/classification", "unsupported"),
                _contains("evaluate", "/error", {"category": "expression"}),
                _absent("evaluate", "/value"),
                _absent("evaluate", "/condition"),
                _eq("import", "/document/edges/0/condition", expression),
                _eq("import", "/document/nodes/1/config/outputs",
                    [{"contextKey": "result", "expression": expression}]),
            ]
            rejected.extend(_expression_problems("validate", [("UNSUPPORTED_EXPRESSION_DIALECT", "warning"),
                                                              ("UNSUPPORTED_EXPRESSION_DIALECT", "warning")]))
            variants = [
                _variant([JAVA], "subset-unsupported-expression", positive),
                _variant(SUBSET_PROFILES, "subset-unsupported-expression", rejected),
                _variant([BROWSER], "subset-unsupported-expression",
                         [_pattern("evaluate", "/error/message", "(?i)unsupported.*browser")]),
            ]
            cases.append(_case(caseId, requires, program, [], provenance, variants))
        else:
            cases.append(_case(caseId, requires, program, positive, provenance))
    return cases


# ---------------------------------------------------------------------------------------------------------
# validation.json (durations) and config-invalid-v1.json
# ---------------------------------------------------------------------------------------------------------

def _node(nodeId: str, nodeType: str, config: JsonObject) -> JsonObject:
    """The legacy Java ``node(id, type, config)`` helper: name equals ID, position at the origin."""
    return {"id": nodeId, "name": nodeId, "type": nodeType, "config": config, "position": {"x": 0, "y": 0}}


def _edge(edgeId: str, source: str, target: str, priority: int = 0, condition: str | None = None,
          isDefault: bool = False) -> JsonObject:
    edge: JsonObject = {"id": edgeId, "source": source, "target": target, "priority": priority,
                        "isDefault": isDefault}
    if condition is not None:
        edge["condition"] = condition
    return edge


def _node_problem_assertions(at: str, problems: list[str]) -> list[JsonObject]:
    """Legacy duration runners print ``code:severity:nodeId``."""
    result = [_length(at, "/problems", len(problems))]
    for index, problem in enumerate(problems):
        code, severity, nodeId = problem.split(":", 2)
        result.append(_contains(at, f"/problems/{index}", {"code": code, "severity": severity, "nodeId": nodeId}))
    return result


def _expand_durations(rows: list[JsonObject], source: str) -> list[Case]:
    cases: list[Case] = []
    for row in rows:
        config: JsonObject = {"duration": row["duration"]} if "duration" in row else {}
        workflow = {
            "id": "duration", "name": "Duration",
            "nodes": [_node("start", "start", {"inputs": []}), _node("wait", "wait", config),
                      _node("end", "end", {})],
            "edges": [_edge("begin", "start", "wait"), _edge("finish", "wait", "end")],
        }
        program = [{"id": "validate", "op": "validate", "workflow": workflow}]
        provenance = f"conformance/validation.json#{row['name']}"
        caseId = f"validation.duration.{slug(row['name'])}"
        if "browserProblems" in row:
            variants = [
                _variant(RUNTIME_PROFILES, "browser-duration-grammar",
                         _node_problem_assertions("validate", row["problems"])),
                _variant([BROWSER], "browser-duration-grammar",
                         _node_problem_assertions("validate", row["browserProblems"])),
            ]
            cases.append(_case(caseId, ["validation-v1"], program, [], provenance, variants))
        else:
            cases.append(_case(caseId, ["validation-v1"], program,
                               _node_problem_assertions("validate", row["problems"]), provenance))
    return cases


def _expand_invalid_configs(rows: list[JsonObject], source: str,
                            characterization: JsonObject) -> list[Case]:
    cases: list[Case] = []
    indexes: dict[str, int] = characterization["configInvalidProblemIndex"]
    for number, row in enumerate(rows, start=1):
        caseId = f"validation.config.{number:02d}-{slug(row['type'])}-{slug(row['code'])}"
        workflow = {"id": "bad", "name": "Bad", "version": 1,
                    "nodes": [{"id": "bad", "type": row["type"], "name": "Bad", "config": row["config"]}],
                    "edges": []}
        index = indexes[caseId]
        assertions = [_contains("validate", f"/problems/{index}",
                                {"code": row["code"], "severity": "error", "nodeId": "bad"})]
        cases.append(_case(caseId, ["validation-v1"], [{"id": "validate", "op": "validate", "workflow": workflow}],
                           assertions, f"conformance/config-invalid-v1.json#{number - 1}"))
    return cases


# ---------------------------------------------------------------------------------------------------------
# config-v1.json
# ---------------------------------------------------------------------------------------------------------

def _expand_config(data: JsonObject, source: str, characterization: JsonObject) -> list[Case]:
    workflow: JsonObject = data["workflow"]
    program = [
        {"id": "validate", "op": "validate", "workflow": workflow},
        {"id": "import", "op": "definitionRoundTrip", "workflow": workflow},
    ]
    assertions, variants = _pinned_equals("validate", "/problems", characterization["configProblems"],
                                          "browser-advisory-validation-warnings")
    assertions.append(_length("import", "/document/nodes", len(workflow["nodes"])))
    for index, node in enumerate(workflow["nodes"]):
        assertions.append(_eq("import", f"/document/nodes/{index}/config", node["config"]))
    return [_case("definition.config.all-built-in-configs", ["definition-v1", "validation-v1"], program, assertions,
                  "conformance/config-v1.json#workflow", variants)]


def _pinned_equals(at: str, path: str, pinned: Any, deviationId: str) -> tuple[list[JsonObject], list[JsonObject]]:
    """Assert a pinned value; a ``{"java": ..., "browser": ...}`` pin becomes runtime and browser variants.

    Python follows the Java runtime value.
    """
    if isinstance(pinned, dict) and set(pinned) == {"java", "browser"}:
        return [], [_variant(RUNTIME_PROFILES, deviationId, [_eq(at, path, pinned["java"])]),
                    _variant([BROWSER], deviationId, [_eq(at, path, pinned["browser"])])]
    return [_eq(at, path, pinned)], []


# ---------------------------------------------------------------------------------------------------------
# routing.json
# ---------------------------------------------------------------------------------------------------------

ROUTING_IDS: dict[str, tuple[str, str]] = {
    "event mappings, nulls, literal inputs, aliases and persisted fork arrivals":
        ("parallel", "event-mappings-literal-inputs-and-persisted-fork-arrivals"),
    "priority, strict boolean conditions, lazy ternary and default fallback":
        ("lifecycle", "priority-strict-boolean-lazy-ternary-default-fallback"),
}


def _expand_routing(rows: list[JsonObject], source: str) -> list[Case]:
    cases: list[Case] = []
    for row in rows:
        category, name = ROUTING_IDS[row["name"]]
        workflow: JsonObject = row["workflow"]
        provenance = f"conformance/routing.json#{row['name']}"
        definition = [
            {"id": "validate", "op": "validate", "workflow": workflow},
            {"id": "import", "op": "definitionRoundTrip", "workflow": workflow},
        ]
        definitionAssertions = _problem_assertions("validate", row["problems"],
                                                   {edge["id"] for edge in workflow["edges"]})
        definitionAssertions.extend(supplied_field_assertions("import", "/document", workflow))
        cases.append(_case(f"serialization.routing.{name}", ["definition-v1", "validation-v1"], definition,
                           definitionAssertions, provenance,
                           description="Validation problems and supplied-field preservation of the routing "
                                       "fixture definition."))

        hasFork = any(len(step["activeBranches"]) > 1 for step in row["steps"])
        requires = ["routing-pending-v1"] + (["parallel-v1"] if hasFork else [])
        start: JsonObject = {"id": "start", "op": "start", "workflow": workflow, "context": row.get("context", {})}
        if any(node["type"] == "action" for node in workflow["nodes"]):
            start["parkActions"] = True
        program: list[JsonObject] = [start]
        assertions: list[JsonObject] = []
        variantAssertions: list[JsonObject] = []
        expectedInputs: JsonObject = row.get("inputs", {})
        for number, step in enumerate(row["steps"]):
            program.append({"id": f"persist{number}", "op": "roundTrip"})
            at = f"persist{number}"
            if "resume" in step:
                at = f"resume{number}"
                program.append({"id": at, "op": "complete", "nodeId": step["resume"],
                                "result": {"status": "completed", "output": step["output"]}})
            assertions.extend(_checkpoint_assertions(at, step))
        variantAssertions.extend(_executor_input_assertions(program, row, expectedInputs))
        variants = [_variant(RUNTIME_PROFILES, "browser-actions-not-executed", variantAssertions)] \
            if variantAssertions else None
        cases.append(_case(f"{category}.routing.{name}", requires, program, assertions, provenance, variants,
                           description="Routing checkpoints after every resume, with a serialization round trip "
                                       "before each completion."))
    return cases


def _checkpoint_assertions(at: str, step: JsonObject) -> list[JsonObject]:
    """The legacy routing checkpoint: status, active branches, join arrivals, context and visited nodes."""
    visited: list[str] = step["visited"]
    result = [
        _eq(at, "/state/status", "completed" if step.get("completed") else "waiting"),
        _eq(at, "/state/activeBranches", step["activeBranches"]),
        _eq(at, "/state/joinArrivals", step["joinArrivals"]),
        _eq(at, "/state/context", step["context"]),
        _length(at, "/state/history", len(visited)),
    ]
    result.extend(_eq(at, f"/state/history/{index}/nodeId", nodeId) for index, nodeId in enumerate(visited))
    return result


def _executor_input_assertions(program: list[JsonObject], row: JsonObject,
                               expectedInputs: JsonObject) -> list[JsonObject]:
    """Resolved action inputs actually delivered to the executor (legacy Java pending executor)."""
    result: list[JsonObject] = []
    steps = row["steps"]
    for number, step in enumerate(steps):
        at = f"resume{number}" if "resume" in step else ("start" if number == 0 else None)
        if at is None:
            continue
        previous = steps[number - 1]["visited"] if number > 0 else []
        entered = [nodeId for nodeId in step["visited"][len(previous):] if nodeId in expectedInputs]
        if number == 0:
            entered = [nodeId for nodeId in step["visited"] if nodeId in expectedInputs]
        for index, nodeId in enumerate(entered):
            result.append(_contains(at, f"/executorCalls/{index}", {
                "actionType": "pending", "nodeId": nodeId, "response": "result"}))
            result.append(_eq(at, f"/executorCalls/{index}/inputs", expectedInputs[nodeId]))
    return result


# ---------------------------------------------------------------------------------------------------------
# budgets.json and fork-budgets.json
# ---------------------------------------------------------------------------------------------------------

def materialize_budget_fixture(parameters: BudgetParameters, profile: str) -> JsonObject:
    """Return the concrete budget workflow for ``profile``.

    Runtime profiles use immediately completing ``complete`` actions for automatic moves (the legacy Java
    fixture). The browser simulator parks every action, so it substitutes WAIT nodes, which it routes
    immediately (deviation ``budget-automatic-node-substitution``); the control flow is equivalent, the
    document is not.
    """
    if profile not in (JAVA, PYTHON, BROWSER):
        raise ValueError(f"unknown profile '{profile}'")

    def automatic(nodeId: str) -> JsonObject:
        if profile == BROWSER:
            return _node(nodeId, "wait", {})
        return _node(nodeId, "action", {"actionType": "complete"})

    if parameters.kind == "resume":
        nodes = [_node("start", "start", {}), _node("task", "human-task", {}), _node("end", "end", {})]
        edges = [_edge("begin", "start", "task")]
        source = "task"
        for index in range(1, parameters.transitionsPerResume):
            nodeId = f"auto{index}"
            nodes.append(automatic(nodeId))
            edges.append(_edge(f"e{index}", source, nodeId))
            source = nodeId
        edges.append(_edge("repeat", source, "task", 0, "context.repeat"))
        edges.append(_edge("finish", source, "end", 1, isDefault=True))
        return {"id": "budget", "name": "Budget", "nodes": nodes, "edges": edges}
    if parameters.kind == "fork":
        nodes = [_node("start", "start", {}), _node("end", "end", {})]
        edges = []
        source = "start"
        for index in range(1, parameters.prefixMoves + 1):
            nodeId = f"auto{index}"
            nodes.append(automatic(nodeId))
            edges.append(_edge(f"prefix{index}", source, nodeId))
            source = nodeId
        # Reverse declaration order: arrivals must follow priority, including at budget failure.
        for index in range(parameters.children - 1, -1, -1):
            nodes.append(_node(f"task{index}", "human-task", {}))
            edges.append(_edge(f"child{index}", source, f"task{index}", index))
            edges.append(_edge(f"finish{index}", f"task{index}", "end"))
        return {"id": "fork-budget", "name": "Fork budget", "nodes": nodes, "edges": edges}
    raise ValueError(f"unknown budget kind '{parameters.kind}'")


def _complete_host(workflow: JsonObject) -> JsonObject:
    """Runtime host for immediately completing automatic actions (none when the workflow has no action)."""
    if not any(node["type"] == "action" for node in workflow["nodes"]):
        return {}
    return {"executors": {"complete": {"responses": [{"kind": "result", "status": "completed", "output": {}}],
                                       "repeatLast": True}}}


def _resume_budget_program(row: JsonObject, workflow: JsonObject,
                           mode: str | None) -> tuple[list[JsonObject], list[JsonObject]]:
    """Start, then one ``task`` completion per resume; every pre-resume checkpoint waits."""
    resumes: int = row["resumes"]
    start: JsonObject = {"id": "start", "op": "start", "workflow": workflow, "context": {}}
    program: list[JsonObject] = [start]
    assertions: list[JsonObject] = []
    if mode == "step":
        start["executionMode"] = "step"
        program.append({"id": "settle", "op": "step", "untilSettled": True})
    previous = program[-1]["id"]
    for index in range(resumes):
        assertions.append(_eq(previous, "/state/status", "waiting"))
        commandId = f"resume{index}"
        program.append({"id": commandId, "op": "complete", "nodeId": "task",
                        "result": {"status": "completed", "output": {"repeat": index < resumes - 1}}})
        previous = commandId
        if mode == "step":
            previous = f"settle{index}"
            program.append({"id": previous, "op": "step", "untilSettled": True})
    assertions.append(_eq(previous, "/state/status", row["status"]))
    if row["status"] == "failed":
        assertions.append(_pattern(previous, "/state/failureReason", TRANSITION_LIMIT_PATTERN))
    return program, assertions


def _expand_budgets(rows: list[JsonObject], source: str) -> list[Case]:
    cases: list[Case] = []
    for row in rows:
        parameters = BudgetParameters(kind="resume", transitionsPerResume=row["transitionsPerResume"])
        name = slug(row["name"])
        provenance = f"conformance/budgets.json#{row['name']}"
        runtimeWorkflow = materialize_budget_fixture(parameters, JAVA)
        program, assertions = _resume_budget_program(row, runtimeWorkflow, None)
        case = _case(f"budget.resume.{name}", ["routing-pending-v1", "runtime-host-v1"], program, assertions,
                     provenance, description="Each successful resume receives a fresh 100-transition budget.")
        host = _complete_host(runtimeWorkflow)
        if host:
            case["host"] = host
        cases.append(_reorder(case))
        browserWorkflow = materialize_budget_fixture(parameters, BROWSER)
        for mode in ("run", "step"):
            program, assertions = _resume_budget_program(row, browserWorkflow, mode)
            cases.append(_case(f"budget.resume.{name}.simulation-{mode}", ["routing-pending-v1",
                                                                            "simulation-step-v1"],
                               program, assertions, provenance,
                               description="Browser equivalent-control-flow coverage: WAIT nodes substitute "
                                           "for immediately completing actions (budget-automatic-node-"
                                           f"substitution); {mode} mode."))
    return cases


def _fork_budget_assertions(at: str, row: JsonObject) -> list[JsonObject]:
    prefix = ["start"] + [f"auto{index}" for index in range(1, row["prefixMoves"] + 1)]
    arrived: int = row["arrived"]
    branches = [{"branchId": f"root.{index}", "nodeId": f"task{index}"} for index in range(arrived)]
    status = "waiting" if row["status"] == "blocked" else "failed"
    result = [
        _eq(at, "/state/status", status),
        _eq(at, "/state/activeBranches", branches),
        _eq(at, "/state/context", {"retained": "context"}),
        _eq(at, "/state/joinArrivals", {}),
        _length(at, "/state/history", len(prefix) + arrived),
    ]
    for index, nodeId in enumerate(prefix):
        result.append(_contains(at, f"/state/history/{index}", {"nodeId": nodeId, "branchId": "root",
                                                                  "completed": True}))
    for index, branch in enumerate(branches):
        result.append(_contains(at, f"/state/history/{len(prefix) + index}", {
            "nodeId": branch["nodeId"], "branchId": branch["branchId"], "edgeId": f"child{index}",
            "completed": False}))
    if status == "failed":
        result.append(_pattern(at, "/state/failureReason", TRANSITION_LIMIT_PATTERN))
    else:
        result.append(_eq(at, "/state/failureReason", None))
    return result


def _fork_budget_program(row: JsonObject, workflow: JsonObject,
                         mode: str | None) -> tuple[list[JsonObject], list[JsonObject]]:
    """Start (and settle), then re-assert the retained state after a serialization round trip.

    The legacy "no validation errors" precondition is implied for runtime profiles, whose start rejects any
    validation error; the browser keeps it as a native assertion (the fixture has only advisory warnings).
    """
    start: JsonObject = {"id": "start", "op": "start", "workflow": workflow, "context": {"retained": "context"}}
    program: list[JsonObject] = [start]
    last = "start"
    if mode == "step":
        start["executionMode"] = "step"
        program.append({"id": "settle", "op": "step", "untilSettled": True})
        last = "settle"
    program.append({"id": "persist", "op": "roundTrip"})
    assertions = _fork_budget_assertions(last, row)
    assertions.extend(_fork_budget_assertions("persist", row))
    if mode == "step":
        program.append({"id": "afterSettled", "op": "step"})
        assertions.extend(_fork_budget_assertions("afterSettled", row))
    return program, assertions


def _expand_fork_budgets(rows: list[JsonObject], source: str) -> list[Case]:
    cases: list[Case] = []
    for row in rows:
        parameters = BudgetParameters(kind="fork", prefixMoves=row["prefixMoves"], children=row["children"])
        name = slug(row["name"])
        provenance = f"conformance/fork-budgets.json#{row['name']}"
        requires = ["routing-pending-v1", "parallel-v1"]
        runtimeWorkflow = materialize_budget_fixture(parameters, JAVA)
        program, assertions = _fork_budget_program(row, runtimeWorkflow, None)
        case = _case(f"budget.fork.{name}", requires + ["runtime-host-v1"], program, assertions,
                     provenance, description="Per-MOVE fork budget with ordered arrivals, retained failure state "
                                             "and a serialization round trip.")
        host = _complete_host(runtimeWorkflow)
        if host:
            case["host"] = host
        cases.append(_reorder(case))
        browserWorkflow = materialize_budget_fixture(parameters, BROWSER)
        for mode in ("run", "step"):
            program, assertions = _fork_budget_program(row, browserWorkflow, mode)
            cases.append(_case(f"budget.fork.{name}.simulation-{mode}",
                               requires + ["simulation-step-v1"], program, assertions, provenance,
                               description="Browser equivalent-control-flow coverage: WAIT nodes substitute for "
                                           "immediately completing actions (budget-automatic-node-substitution); "
                                           f"{mode} mode."))
    return cases


def _reorder(case: Case) -> Case:
    """Place ``host`` before ``program`` for readability."""
    order = ["id", "description", "requires", "provenance", "host", "program", "assertions", "variants"]
    return {key: case[key] for key in order if key in case}


# ---------------------------------------------------------------------------------------------------------
# parallel-topology.json
# ---------------------------------------------------------------------------------------------------------

def topology_workflow(row: JsonObject) -> JsonObject:
    """The legacy topology fixture as a workflow: recording actions, edge ``e<i>`` with priority ``i``."""
    nodes = []
    for nodeId in row["nodes"]:
        nodeType = nodeId if nodeId in ("start", "end") else "action"
        config: JsonObject = {} if nodeType != "action" else {"actionType": "record"}
        nodes.append({"id": nodeId, "name": nodeId, "type": nodeType, "config": config,
                      "position": {"x": 0, "y": 0}})
    edges = []
    for index, edge in enumerate(row["edges"]):
        condition = edge[2] if len(edge) > 2 else None
        edges.append(_edge(f"e{index}", edge[0], edge[1], index,
                           None if condition == "default" else condition, condition == "default"))
    return {"id": "topology", "name": "Topology", "nodes": nodes, "edges": edges}


def _expand_topology(rows: list[JsonObject], source: str, characterization: JsonObject) -> list[Case]:
    cases: list[Case] = []
    drivers: JsonObject = characterization["parallelDrivers"]
    validation: JsonObject = characterization["topologyProblems"]
    for row in rows:
        name = slug(row["name"])
        workflow = topology_workflow(row)
        provenance = f"conformance/parallel-topology.json#{row['name']}"
        problem: JsonObject | None = row.get("problem")
        program = [{"id": "analyze", "op": "topology", "workflow": workflow},
                   {"id": "validate", "op": "validate", "workflow": workflow}]
        caseId = f"topology.{name}"
        variants: list[JsonObject] = []
        if problem:
            analyzed: list[JsonObject] = characterization["topologyAnalyzerProblems"][caseId]
            if problem not in analyzed:
                raise ValueError(f"pinned analyzer problems for {caseId} lack the legacy problem {problem}")
            assertions = [_eq("analyze", "/topology/problems", analyzed)]
            index = validation[caseId]
            assertions.append(_contains("validate", f"/problems/{index}", {**problem, "severity": "error"}))
        else:
            pinned, variants = _pinned_equals("validate", "/problems", validation[caseId],
                                              "browser-advisory-validation-warnings")
            assertions = [_eq("analyze", "/topology/problems", []), *pinned]
        cases.append(_case(caseId, ["parallel-v1", "validation-v1"], program, assertions, provenance,
                           variants if not problem else None,
                           description="Analyzer and validator agree on C2 parallel topology."))
        for choose in (True, False):
            if problem:
                start = {"id": "start", "op": "start", "workflow": workflow, "context": {"choose": choose},
                         "parkActions": True}
                runtime = [
                    _contains("start", "/error", {"category": "validation"}),
                    _absent("start", "/state"),
                    _eq("start", "/executorCalls", []),
                    _contains("start", f"/problems/{validation[caseId]}", {**problem, "severity": "error"}),
                ]
                browser = [
                    _eq("start", "/state/status", "failed"),
                    _pattern("start", "/state/failureReason", re.escape(problem["code"])),
                    _eq("start", "/state/history", []),
                    _eq("start", "/state/activeBranches", []),
                ]
                cases.append(_case(f"parallel.topology.{name}.rejected-{'chosen' if choose else 'default'}",
                                   ["parallel-v1"], [start], [], provenance, [
                                       _variant(RUNTIME_PROFILES, "invalid-topology-start", runtime),
                                       _variant([BROWSER], "invalid-topology-start", browser)],
                                   description="Invalid topology is rejected before any node runs."))
                continue
            for order in ("first", "last"):
                key = f"{name}.{'chosen' if choose else 'default'}-{order}"
                driver: JsonObject = drivers[key]
                start = {"id": "start", "op": "start", "workflow": workflow, "context": {"choose": choose},
                         "parkActions": True}
                program = [start]
                for index, step in enumerate(driver["completions"]):
                    program.append({"id": f"complete{index}", "op": "complete", "nodeId": step["nodeId"],
                                    "result": {"status": "completed", "output": step["output"]}})
                last = program[-1]["id"]
                history: list[str] = driver["history"]
                assertions = [
                    _eq(last, "/state/status", "completed"),
                    _eq(last, "/state/activeBranches", []),
                    _eq(last, "/state/joinArrivals", {}),
                    _length(last, "/state/history", len(history)),
                ]
                assertions.extend(_eq(last, f"/state/history/{index}/nodeId", nodeId)
                                  for index, nodeId in enumerate(history))
                expected = next((c for c in row.get("cases", []) if c["choose"] == choose), None)
                if expected:
                    assertions.append(_eq(last, "/state/context", expected["context"]))
                cases.append(_case(f"parallel.topology.{key}", ["routing-pending-v1", "parallel-v1"], program,
                                   assertions, provenance,
                                   description=f"Parked branches resumed {order}-active-branch-first; "
                                               "complete history and context."))
    return cases


def topology_visit_counts(row: JsonObject, history: list[str]) -> dict[str, int]:
    """Count visits per fixture node (used to check a pinned driver history against legacy visit counts)."""
    counts = {nodeId: 0 for nodeId in row["nodes"]}
    for nodeId in history:
        counts[nodeId] = counts.get(nodeId, 0) + 1
    return counts


def topology_output(row: JsonObject, nodeId: str, count: int) -> JsonObject:
    """The legacy completion output for the ``count``-th visit (1-based) of ``nodeId``."""
    if nodeId == row.get("repeatAt"):
        return {"repeat": count < 2}
    output: JsonObject = row.get("outputs", {}).get(nodeId, {})
    return output


# ---------------------------------------------------------------------------------------------------------
# content-revision.json and changesets.json
# ---------------------------------------------------------------------------------------------------------

def _expand_revisions(rows: list[JsonObject], source: str) -> list[Case]:
    return [_case(f"document-tools.revision.{slug(row['name'])}", ["document-tools-v1"],
                  [{"id": "revision", "op": "revision", "document": row["workflow"]}],
                  [_eq("revision", "/revision", row["revision"])],
                  f"conformance/content-revision.json#{row['name']}") for row in rows]


def _expand_changesets(data: JsonObject, source: str, characterization: JsonObject) -> list[Case]:
    cases: list[Case] = []
    revisions: dict[str, str] = characterization["changeSetBaseRevisions"]
    for row in data["cases"]:
        document = data["workflows"][row["workflow"]]
        changeSet = dict(row["changeSet"])
        program: list[JsonObject] = []
        assertions: list[JsonObject] = []
        if changeSet.get("baseRevision") == "@current":
            revision = revisions[row["workflow"]]
            changeSet["baseRevision"] = revision
            program.append({"id": "base", "op": "revision", "document": document})
            assertions.append(_eq("base", "/revision", revision))
        program.append({"id": "apply", "op": "applyChanges", "document": document, "changeSet": changeSet})
        variants: list[JsonObject] = []
        if "expected" in row:
            assertions.append(_absent("apply", "/error"))
            variants = _changed_document_variants("apply", row["expected"])
        else:
            error: JsonObject = {"category": "change-set", "code": row["error"]["code"]}
            assertions.append(_contains("apply", "/error", error))
            if "opIndex" in row["error"]:
                assertions.append(_eq("apply", "/error/field", f"ops/{row['error']['opIndex']}"))
            else:
                assertions.append(_absent("apply", "/error/field"))
        cases.append(_case(f"document-tools.change-set.{slug(row['name'])}", ["document-tools-v1"], program,
                           assertions, f"conformance/changesets.json#{row['name']}", variants))
    return cases


def _changed_document_variants(at: str, expected: JsonObject) -> list[JsonObject]:
    """The legacy comparison ``stripLayout(actual) == expected``.

    Java/Python return no layout, so the document equals the expectation exactly. The browser places every
    node; its document equals the expectation exactly apart from one ``position`` member per node.
    """
    browser: list[JsonObject] = [_length(at, "/document", len(expected))]
    for key, value in expected.items():
        if key != "nodes":
            browser.append(_eq(at, f"/document/{_pointer(key)}", value))
    nodes: list[JsonObject] = expected.get("nodes", [])
    browser.append(_length(at, "/document/nodes", len(nodes)))
    for index, node in enumerate(nodes):
        browser.append(_length(at, f"/document/nodes/{index}", len(node) + 1))
        browser.extend(_eq(at, f"/document/nodes/{index}/{_pointer(key)}", value) for key, value in node.items())
        browser.append(_present(at, f"/document/nodes/{index}/position"))
    return [_variant(RUNTIME_PROFILES, "browser-change-set-layout", [_eq(at, "/document", expected)]),
            _variant([BROWSER], "browser-change-set-layout", browser)]


# ---------------------------------------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------------------------------------

_Expander = Callable[[Any, str, JsonObject], list[Case]]

#: Closed legacy format registry: source file name → (format name, target case file, expander).
LEGACY_FORMATS: dict[str, tuple[str, str, _Expander]] = {
    "expressions.json": ("expression-rows-v0", "cases/expressions.json",
                         lambda data, source, _: _expand_expressions(data, source)),
    "validation.json": ("duration-rows-v0", "cases/validation.json",
                        lambda data, source, _: _expand_durations(data, source)),
    "config-invalid-v1.json": ("invalid-config-rows-v1", "cases/validation.json", _expand_invalid_configs),
    "config-v1.json": ("config-contract-v1", "cases/definitions.json", _expand_config),
    "routing.json": ("routing-steps-v0", "cases/lifecycle.json",
                     lambda data, source, _: _expand_routing(data, source)),
    "budgets.json": ("resume-budget-rows-v0", "cases/budgets.json",
                     lambda data, source, _: _expand_budgets(data, source)),
    "fork-budgets.json": ("fork-budget-rows-v0", "cases/budgets.json",
                          lambda data, source, _: _expand_fork_budgets(data, source)),
    "parallel-topology.json": ("parallel-topology-v0", "cases/topology.json", _expand_topology),
    "content-revision.json": ("content-revision-rows-v0", "cases/document-tools.json",
                              lambda data, source, _: _expand_revisions(data, source)),
    "changesets.json": ("change-set-vectors-v0", "cases/document-tools.json", _expand_changesets),
}

#: Case-ID prefix → case file, for sources whose cases are split across categories.
CASE_FILE_BY_PREFIX: dict[str, str] = {
    "serialization.": "cases/serialization.json",
    "lifecycle.": "cases/lifecycle.json",
    "parallel.": "cases/parallel.json",
    "topology.": "cases/topology.json",
}


def legacy_format(source: Path) -> str:
    """Return the closed legacy format name of ``source``; raise ``LegacyFormatError`` when unknown."""
    entry = LEGACY_FORMATS.get(source.name)
    if entry is None:
        raise LegacyFormatError(f"unknown legacy format for '{source.name}'")
    return entry[0]


def load_characterization(source: Path) -> JsonObject:
    """Read the pinned characterization data that sits beside the TCK manifest for ``source``'s corpus."""
    path = source.parent / "tck" / "v1" / CHARACTERIZATION_FILE
    data: JsonObject = json.loads(path.read_text(encoding="utf-8"))
    return data


def expand_legacy(source: Path) -> list[Case]:
    """Convert one legacy ``conformance/*.json`` file into TCK v1 cases, deterministically."""
    legacy_format(source)
    _, _, expander = LEGACY_FORMATS[source.name]
    data = json.loads(source.read_text(encoding="utf-8"))
    return expander(data, source.name, load_characterization(source))


def case_file_for(source: Path, case: Case) -> str:
    """Return the TCK case file that holds ``case`` expanded from ``source``."""
    for prefix, path in CASE_FILE_BY_PREFIX.items():
        if case["id"].startswith(prefix):
            return path
    return LEGACY_FORMATS[source.name][1]


# ---------------------------------------------------------------------------------------------------------
# Writing and checking the generated case files
# ---------------------------------------------------------------------------------------------------------

#: Generated JSON keeps containers inline while they fit within this width.
INLINE_WIDTH: int = 110


def dump_json(data: Any) -> str:
    """Serialize deterministically: four-space indentation, short containers inline, trailing newline."""
    return _dump(data, 0) + "\n"


def _dump(value: Any, level: int) -> str:
    inline = json.dumps(value, ensure_ascii=False, separators=(", ", ": "))
    if not isinstance(value, (dict, list)) or not value or len(inline) + 4 * level <= INLINE_WIDTH:
        return inline
    pad = "    " * (level + 1)
    if isinstance(value, dict):
        items = [f"{pad}{json.dumps(key, ensure_ascii=False)}: {_dump(item, level + 1)}"
                 for key, item in value.items()]
        return "{\n" + ",\n".join(items) + "\n" + "    " * level + "}"
    items = [f"{pad}{_dump(item, level + 1)}" for item in value]
    return "[\n" + ",\n".join(items) + "\n" + "    " * level + "]"


#: Case members written one item per line (other members stay on one line).
_LISTED_MEMBERS: frozenset[str] = frozenset(["program", "assertions", "variants"])


def dump_case_file(description: str, cases: list[Case]) -> str:
    """Serialize a case file compactly but reviewably: one command, assertion or variant per line."""
    def member(key: str, value: Any) -> str:
        name = json.dumps(key)
        if key in _LISTED_MEMBERS and value:
            items = ",\n".join(" " * 16 + json.dumps(item, ensure_ascii=False) for item in value)
            return f"            {name}: [\n{items}\n            ]"
        return f"            {name}: {json.dumps(value, ensure_ascii=False)}"

    rendered = ["        {\n" + ",\n".join(member(key, value) for key, value in case.items()) + "\n        }"
                for case in cases]
    return ("{\n    \"schemaVersion\": 1,\n    \"description\": " + json.dumps(description, ensure_ascii=False)
            + ",\n    \"cases\": [\n" + ",\n".join(rendered) + "\n    ]\n}\n")


#: Description written into each generated case file.
CASE_FILE_DESCRIPTIONS: dict[str, str] = {
    "cases/expressions.json": "Expression evaluation and two-site validation (migrated from "
                              "conformance/expressions.json).",
    "cases/validation.json": "Duration and structural config validation (migrated from conformance/validation.json "
                             "and conformance/config-invalid-v1.json).",
    "cases/definitions.json": "Built-in config wire contract (migrated from conformance/config-v1.json).",
    "cases/serialization.json": "Definition preservation of the routing fixtures (migrated from "
                                "conformance/routing.json).",
    "cases/lifecycle.json": "Routing lifecycle checkpoints (migrated from conformance/routing.json).",
    "cases/parallel.json": "Parallel routing, parked-branch resume orders and invalid-topology starts (migrated "
                           "from conformance/routing.json and conformance/parallel-topology.json).",
    "cases/topology.json": "C2 topology analysis and validation (migrated from conformance/parallel-topology.json).",
    "cases/budgets.json": "Advancement and fork budgets (migrated from conformance/budgets.json and "
                          "conformance/fork-budgets.json).",
    "cases/document-tools.json": "Content revisions and change sets (migrated from conformance/content-revision.json "
                                 "and conformance/changesets.json).",
}

#: Manifest category of each generated case file.
CASE_FILE_CATEGORIES: dict[str, str] = {
    "cases/expressions.json": "expressions", "cases/validation.json": "validation",
    "cases/definitions.json": "definitions", "cases/serialization.json": "serialization",
    "cases/lifecycle.json": "lifecycle", "cases/parallel.json": "parallel", "cases/topology.json": "topology",
    "cases/budgets.json": "budgets", "cases/document-tools.json": "document-tools",
}


def legacy_sources(conformanceRoot: Path) -> list[Path]:
    """Every legacy source in registry order."""
    return [conformanceRoot / name for name in LEGACY_FORMATS]


def generated_case_files(conformanceRoot: Path) -> dict[str, list[Case]]:
    """Expand every legacy source and group the cases by TCK case file."""
    files: dict[str, list[Case]] = {}
    for source in legacy_sources(conformanceRoot):
        for case in expand_legacy(source):
            files.setdefault(case_file_for(source, case), []).append(case)
    return files


def _is_legacy(case: Case) -> bool:
    return any(entry.startswith("conformance/") and not entry.startswith("conformance/tck/")
               and entry.split("#", 1)[0].split("/", 1)[1] in LEGACY_FORMATS
               for entry in case.get("provenance", []))


def write_legacy_cases(conformanceRoot: Path) -> list[str]:
    """Regenerate legacy cases in place, keeping hand-authored cases, and update the manifest's case IDs."""
    tckRoot = conformanceRoot / "tck" / "v1"
    manifestPath = tckRoot / "manifest.json"
    manifest: JsonObject = json.loads(manifestPath.read_text(encoding="utf-8"))
    entries: dict[str, JsonObject] = {entry["path"]: entry for entry in manifest["caseFiles"]}
    written: list[str] = []
    for relativePath, generated in generated_case_files(conformanceRoot).items():
        path = tckRoot / relativePath
        existing: list[Case] = []
        if path.exists():
            existing = json.loads(path.read_text(encoding="utf-8"))["cases"]
        cases = generated + [case for case in existing if not _is_legacy(case)
                             and case["id"] not in {c["id"] for c in generated}]
        path.write_text(dump_case_file(CASE_FILE_DESCRIPTIONS[relativePath], cases), encoding="utf-8")
        entry = entries.setdefault(relativePath, {"path": relativePath,
                                                  "category": CASE_FILE_CATEGORIES[relativePath], "caseIds": []})
        entry["caseIds"] = [case["id"] for case in cases]
        written.append(relativePath)
    manifest["caseFiles"] = list(entries.values())
    manifestPath.write_text(dump_json(manifest), encoding="utf-8")
    return written


def check_legacy_cases(conformanceRoot: Path) -> list[str]:
    """Return drift problems: committed legacy cases must equal a fresh expansion, in order, with none extra."""
    tckRoot = conformanceRoot / "tck" / "v1"
    problems: list[str] = []
    generatedFiles = generated_case_files(conformanceRoot)
    for relativePath, generated in generatedFiles.items():
        path = tckRoot / relativePath
        if not path.exists():
            problems.append(f"{relativePath}: missing; run `python -m flow_tck legacy --write`")
            continue
        committed = [case for case in json.loads(path.read_text(encoding="utf-8"))["cases"] if _is_legacy(case)]
        if committed != generated:
            committedIds = [case["id"] for case in committed]
            generatedIds = [case["id"] for case in generated]
            detail = "case IDs differ" if committedIds != generatedIds else "case content differs: " + ", ".join(
                c["id"] for c, g in zip(committed, generated, strict=True) if c != g)
            problems.append(f"{relativePath}: legacy cases are stale ({detail}); "
                            "run `python -m flow_tck legacy --write`")
    for path in sorted((tckRoot / "cases").glob("*.json")):
        relativePath = path.relative_to(tckRoot).as_posix()
        if relativePath not in generatedFiles and any(
                _is_legacy(case) for case in json.loads(path.read_text(encoding="utf-8"))["cases"]):
            problems.append(f"{relativePath}: holds legacy cases that no legacy source generates")
    return problems
