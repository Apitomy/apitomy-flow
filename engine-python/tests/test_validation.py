"""Workflow validation: raw shape preflight, phases, codes, severities, and identities (Java-compatible)."""

import math
from typing import Any

import pytest
from workflows import action, edge, end, node, start, wire, workflow

from apitomy_flow import Workflow, WorkflowNode, workflow_from_dict
from apitomy_flow.errors import WorkflowValidationError
from apitomy_flow.validation import (
    ValidationProblem,
    ValidationSeverity,
    has_errors,
    validate_document,
    validate_shape,
    validate_workflow,
)

ERROR = ValidationSeverity.ERROR
WARNING = ValidationSeverity.WARNING


def triples(problems: tuple[ValidationProblem, ...]) -> list[tuple[str, str, str | None, str | None]]:
    return [(p.code, p.severity.value, p.nodeId, p.edgeId) for p in problems]


def codes(problems: tuple[ValidationProblem, ...]) -> list[str]:
    return [p.code for p in problems]


def with_node(n: dict[str, Any]) -> Workflow:
    return workflow([start(), n, end()], [edge("sa", "start", n["id"]), edge("ae", n["id"], "end")])


def with_node_wire(n: dict[str, Any]) -> dict[str, Any]:
    return wire([start(), n, end()], [edge("sa", "start", n["id"]), edge("ae", n["id"], "end")])


# --- problem value -------------------------------------------------------------------------------------------


def test_problem_defaults_and_wire_form() -> None:
    problem = ValidationProblem("X", ERROR)
    assert (problem.nodeId, problem.edgeId, problem.field, problem.message) == (None, None, None, None)
    assert problem.to_dict() == {"code": "X", "severity": "error", "nodeId": None, "edgeId": None, "field": None}
    assert ValidationSeverity("warning") is WARNING
    assert has_errors((problem,)) and not has_errors((ValidationProblem("Y", WARNING),))


def test_validation_error_carries_problems() -> None:
    problems = (ValidationProblem("NO_END_NODE", ERROR, message="No end node found"),)
    error = WorkflowValidationError(problems)
    assert error.problems == problems
    assert "NO_END_NODE" in str(error)
    assert isinstance(error, Exception)


# --- raw shape preflight -------------------------------------------------------------------------------------


@pytest.mark.parametrize("data", [None, [], "workflow", 3])
def test_raw_non_object_workflow(data: object) -> None:
    assert triples(validate_shape(data)) == [("INVALID_WORKFLOW", "error", None, None)]


def test_raw_non_list_collections_are_invalid_workflow() -> None:
    assert codes(validate_shape({"id": "w", "name": "W", "nodes": {}, "edges": []})) == ["INVALID_WORKFLOW"]
    assert codes(validate_shape({"id": "w", "name": "W", "nodes": [], "edges": "x"})) == ["INVALID_WORKFLOW"]


def test_raw_entries_must_be_objects() -> None:
    assert codes(validate_shape(wire([None, "bad"], [None, 3]))) == [
        "INVALID_NODE",
        "INVALID_NODE",
        "INVALID_EDGE",
        "INVALID_EDGE",
    ]


def test_raw_node_identity_kind_and_position_reach_shape_before_construction() -> None:
    data = wire(
        [
            {"id": 7, "type": "action", "config": {"actionType": "a"}},
            {"id": "x", "type": "bogus"},
            {"id": "  ", "type": "end"},
            {"id": "p", "type": "end", "position": {"x": "1", "y": 0}},
            {"id": "q", "type": "end", "position": {"x": math.inf, "y": 0}},
            {"id": "r", "type": "end", "position": [0, 0]},
        ],
        [],
    )
    assert triples(validate_shape(data)) == [
        ("MISSING_NODE_ID", "error", None, None),
        ("INVALID_NODE_TYPE", "error", "x", None),
        ("MISSING_NODE_ID", "error", "  ", None),
        ("INVALID_NODE_POSITION", "error", "p", None),
        ("INVALID_NODE_POSITION", "error", "q", None),
        ("INVALID_NODE_POSITION", "error", "r", None),
    ]
    with pytest.raises(ValueError):
        workflow_from_dict(data)


def test_raw_edge_endpoints() -> None:
    data = wire([start(), end()], [{"id": "e", "source": " ", "target": 4}, {"source": "start", "target": "end"}])
    assert triples(validate_shape(data)) == [
        ("MISSING_EDGE_SOURCE", "error", None, "e"),
        ("MISSING_EDGE_TARGET", "error", None, "e"),
        ("MISSING_EDGE_ID", "error", None, None),
    ]


def test_raw_shape_messages_name_the_config_path() -> None:
    data = with_node_wire(node("a", "action", {"actionType": "x", "outputs": [{"name": "o", "options": [7]}]}))
    (problem,) = validate_shape(data)
    assert (problem.code, problem.nodeId) == ("MALFORMED_OUTPUT_OPTION", "a")
    assert problem.message is not None and "config.outputs[0].options[0]" in problem.message
    assert problem.field is None


def test_raw_shape_detects_non_string_keys_that_a_model_would_also_reject() -> None:
    data = with_node_wire(node("a", "action", {"actionType": "x", "inputs": {1: "context.x"}}))
    assert codes(validate_shape(data)) == ["INVALID_INPUTS_TYPE"]


def test_validate_document_separates_shape_semantics_and_boundary() -> None:
    assert codes(validate_document(wire([None], []))) == ["INVALID_NODE"]
    assert codes(validate_document(wire([start(), end()], [edge("e", "start", "end")]))) == []
    with pytest.raises(ValueError):
        validate_document({"id": "w", "name": "W", "nodes": [{"id": "a", "type": "end", "config": []}]})


# --- model shape (same checks over constructed models) -------------------------------------------------------


def test_model_null_entries() -> None:
    assert codes(validate_workflow(Workflow("w", "W", None, None, [None], []))) == ["INVALID_NODE"]
    wf = Workflow("w", "W", None, None, workflow([start(), end()], []).nodes, [None])
    assert codes(validate_workflow(wf)) == ["INVALID_EDGE"]


def test_model_missing_kind_and_id_stop_before_traversal() -> None:
    noKind = WorkflowNode("a", None, "A", {}, None)
    assert codes(validate_workflow(Workflow("w", "W", None, None, [noKind], []))) == ["INVALID_NODE_TYPE"]
    wf = workflow(
        [start(), {"id": None, "type": "action", "config": {"actionType": "t"}}, action("a1"), action("a2"), end()],
        [edge("e1", "start", "a1"), edge("e2", "a1", "a2"), edge("e3", "a2", "a1"), edge("e4", "a2", "end")],
    )
    assert codes(validate_workflow(wf)) == ["MISSING_NODE_ID"]


@pytest.mark.parametrize(
    ("kind", "config", "code"),
    [
        ("action", {"actionType": "noop", "inputs": []}, "INVALID_INPUTS_TYPE"),
        ("action", {"actionType": "noop", "outputs": {}}, "INVALID_OUTPUTS_TYPE"),
        ("action", {"outputs": [None]}, "INVALID_OUTPUT_DEFINITION"),
        ("action", {"outputs": [{"name": 3}]}, "INVALID_OUTPUT_DEFINITION"),
        ("action", {"actionType": 3}, "INVALID_ACTION_TYPE_VALUE"),
        ("start", {"inputs": {}}, "INVALID_INPUTS_TYPE"),
        ("start", {"inputs": [None]}, "INVALID_INPUT_DEFINITION"),
        ("start", {"inputs": [{"name": "x", "required": "false"}]}, "INVALID_INPUT_DEFINITION"),
        ("human-task", {"description": {}}, "INVALID_TASK_DESCRIPTION"),
        ("human-task", {"title": 42}, "INVALID_TASK_TITLE"),
        ("human-task", {"body": 42}, "INVALID_TASK_BODY"),
        ("human-task", {"assignees": "alice"}, "INVALID_TASK_ASSIGNEES"),
        ("human-task", {"assignees": ["'alice'", 42]}, "INVALID_TASK_ASSIGNEES"),
        ("human-task", {"timeout": 60}, "INVALID_HUMAN_TASK_TIMEOUT"),
        ("human-task", {"outputs": [{"name": "x", "options": {}}]}, "INVALID_OUTPUT_DEFINITION"),
        ("human-task", {"outputs": [{"name": "x", "options": [None]}]}, "MALFORMED_OUTPUT_OPTION"),
        ("receive-event", {"match": {}}, "INVALID_MATCH_TYPE"),
        ("receive-event", {"match": [None]}, "INVALID_MATCH_TYPE"),
        ("receive-event", {"eventType": 1}, "INVALID_EVENT_TYPE_VALUE"),
        ("receive-event", {"timeout": 60}, "INVALID_RECEIVE_EVENT_TIMEOUT"),
        ("receive-event", {"lookback": True}, "INVALID_LOOKBACK"),
        ("receive-event", {"correlationKey": "k"}, "INVALID_CORRELATION_KEY"),
        ("receive-event", {"correlationKey": {"eventKey": 1}}, "INVALID_CORRELATION_KEY"),
        ("receive-event", {"outputs": [None]}, "MISSING_OUTPUT_CONTEXT_KEY"),
        ("receive-event", {"outputs": [{"contextKey": 42, "expression": "event.id"}]}, "MISSING_OUTPUT_CONTEXT_KEY"),
        ("receive-event", {"outputs": [{"contextKey": "a", "expression": 42}]}, "MISSING_OUTPUT_EXPRESSION"),
        ("wait", {"duration": 3}, "INVALID_WAIT_DURATION"),
    ],
)
def test_config_shape_errors(kind: str, config: dict[str, Any], code: str) -> None:
    data = with_node_wire(node("a", kind, config))
    expected = [(code, "error", "a", None)]
    assert triples(validate_shape(data)) == expected
    assert triples(validate_workflow(workflow_from_dict(data))) == expected


@pytest.mark.parametrize("key", [42, None])
@pytest.mark.parametrize(
    ("kind", "option", "code"),
    [
        ("start", False, "INVALID_INPUT_DEFINITION"),
        ("start", True, "MALFORMED_OUTPUT_OPTION"),
        ("action", False, "INVALID_OUTPUT_DEFINITION"),
        ("action", True, "MALFORMED_OUTPUT_OPTION"),
        ("human-task", False, "INVALID_OUTPUT_DEFINITION"),
        ("human-task", True, "MALFORMED_OUTPUT_OPTION"),
        ("receive-event", False, "INVALID_OUTPUT_DEFINITION"),
    ],
)
def test_non_string_declaration_and_option_keys(kind: str, option: bool, code: str, key: object) -> None:
    malformed: dict[Any, Any] = {key: "host"}
    declaration: dict[Any, Any] = (
        {"contextKey": "received", "expression": "event.value"} if kind == "receive-event" else {"name": "id"}
    )
    if option:
        declaration["options"] = [{**malformed, "label": "Yes", "value": "yes"}]
    else:
        declaration.update(malformed)
    collection = "inputs" if kind == "start" else "outputs"
    n = node("a", kind, {collection: [declaration], "actionType": "noop"})
    data = wire([n, end("e")], [edge("ae", "a", "e")]) if kind == "start" else with_node_wire(n)
    path = f"config.{collection}[0]" + (".options[0]" if option else "")
    problems = validate_shape(data)
    assert any(
        p.code == code and p.severity is ERROR and p.nodeId == "a" and path in (p.message or "") for p in problems
    )


def test_literal_inputs_absent_layout_and_extensions_are_accepted() -> None:
    n = node(
        "a",
        "action",
        {
            "actionType": "noop",
            "inputs": {"count": 3, "enabled": False, "data": {"x": [1]}},
            "outputs": [],
            "host": {"custom": True},
        },
    )
    assert not has_errors(validate_workflow(with_node(n)))


def test_null_config_is_empty() -> None:
    assert "MISSING_ACTION_TYPE" in codes(validate_workflow(with_node(node("a", "action", None))))


# --- structure ------------------------------------------------------------------------------------------------


def test_minimal_valid_workflow_has_no_problems() -> None:
    wf = workflow(
        [start(inputs=[{"name": "input1", "type": "string", "required": True}]), action("a"), end()],
        [edge("e1", "start", "a"), edge("e2", "a", "end")],
    )
    assert validate_workflow(wf) == ()


def test_identity_and_empty_workflow() -> None:
    assert triples(validate_workflow(Workflow(None, " ", None, None, [], []))) == [
        ("MISSING_WORKFLOW_ID", "error", None, None),
        ("MISSING_WORKFLOW_NAME", "error", None, None),
        ("EMPTY_WORKFLOW", "error", None, None),
    ]


def test_structure_codes_in_java_order() -> None:
    wf = workflow(
        [
            start("s1"),
            start("s2"),
            node("dup", "action", {"actionType": "", "inputs": {"x": " ", "y": None}}, name=None),
            node("dup", "action", {"inputs": {}, "outputs": [{"name": "a"}, {"name": "b", "contextKey": "a"}]}),
        ],
        [
            edge("e", "s1", "dup"),
            edge("e", "s2", "dup"),
            edge("x", "ghost", "nowhere"),
            edge("loop", "dup", "dup"),
            edge("again", "s1", "dup"),
            edge("back", "dup", "s1"),
        ],
    )
    problems = triples(validate_workflow(wf))
    assert problems[:14] == [
        ("MISSING_NODE_NAME", "warning", "dup", None),
        ("DUPLICATE_NODE_ID", "error", "dup", None),
        ("DUPLICATE_EDGE_ID", "error", None, "e"),
        ("MULTIPLE_START_NODES", "error", None, None),
        ("NO_END_NODE", "error", None, None),
        ("INVALID_EDGE_SOURCE", "error", None, "x"),
        ("INVALID_EDGE_TARGET", "error", None, "x"),
        ("SELF_LOOP_EDGE", "warning", None, "loop"),
        ("DUPLICATE_EDGE", "warning", None, "again"),
        ("START_HAS_INCOMING", "error", "s1", None),
        ("INVALID_ACTION_TYPE_VALUE", "error", "dup", None),
        ("EMPTY_ACTION_INPUT_EXPRESSION", "warning", "dup", None),
        ("EMPTY_ACTION_INPUT_EXPRESSION", "warning", "dup", None),
        ("MISSING_ACTION_TYPE", "error", "dup", None),
    ]
    assert ("DUPLICATE_OUTPUT_NAME", "warning", "dup", None) in problems
    assert ("CROSSING_PARALLEL_REGIONS", "error", "s1", None) not in problems  # topology skipped


def test_end_outgoing_and_missing_action_inputs() -> None:
    wf = workflow(
        [start(), node("a", "action", {"actionType": "t"}), end(), action("after")],
        [edge("e1", "start", "a"), edge("e2", "a", "end"), edge("e3", "end", "after"), edge("e4", "after", "end")],
    )
    problems = triples(validate_workflow(wf))
    assert ("END_HAS_OUTGOING", "error", "end", None) in problems
    assert ("MISSING_ACTION_INPUTS", "warning", "a", None) in problems


# --- connectivity ---------------------------------------------------------------------------------------------


def test_connectivity() -> None:
    wf = workflow(
        [start(), action("a"), action("lonely"), action("orphan"), action("sink"), end()],
        [
            edge("e1", "start", "a"),
            edge("e2", "a", "end"),
            edge("e3", "orphan", "end"),
            edge("e4", "a", "sink", "context.x", 1),
        ],
    )
    problems = triples(validate_workflow(wf))
    assert ("DISCONNECTED_NODE", "error", "lonely", None) in problems
    assert ("NO_INCOMING_EDGES", "warning", "orphan", None) in problems
    assert ("UNREACHABLE_NODE", "warning", "orphan", None) in problems
    assert ("NO_OUTGOING_EDGES", "error", "sink", None) in problems
    assert ("NO_PATH_TO_END", "warning", "sink", None) in problems


# --- edge conditions ------------------------------------------------------------------------------------------


def test_edge_condition_rules() -> None:
    wf = workflow(
        [start(), action("a"), action("b"), action("c"), action("d"), end()],
        [
            edge("s", "start", "a", "context.only", 0),
            edge("ab", "a", "b", "context.x", 1),
            edge("ac", "a", "c", "context.y", 1),
            edge("bd", "b", "d", isDefault=True),
            edge("cd1", "c", "d", "context.z", 0, isDefault=True),
            edge("cd2", "c", "end", isDefault=True),
            edge("de", "d", "end", "context.(", 0),
            edge("de2", "d", "end", isDefault=True, priority=1),
        ],
    )
    problems = triples(validate_workflow(wf))
    assert ("SINGLE_CONDITIONAL_EDGE", "warning", "start", None) in problems
    assert ("NO_DEFAULT_EDGE", "warning", "a", None) in problems
    assert ("DUPLICATE_EDGE_PRIORITY", "warning", "a", None) in problems
    assert ("REDUNDANT_DEFAULT_EDGE", "warning", None, "bd") in problems
    assert ("DEFAULT_EDGE_WITH_CONDITION", "warning", None, "cd1") in problems
    assert ("MULTIPLE_DEFAULT_EDGES", "warning", "c", None) in problems
    assert ("INVALID_CONDITION", "warning", None, "de") in problems


def test_unsupported_dialect_is_a_python_warning_not_invalid() -> None:
    wf = workflow(
        [
            start(),
            node("h", "human-task", {"description": "d", "title": "empty []", "body": "${x -> x}", "outputs": []}),
            node(
                "r",
                "receive-event",
                {
                    "eventType": "e",
                    "outputs": [{"contextKey": "k", "expression": "context.café"}],
                    "correlationKey": {"subscriptionKey": "{1, 2}", "eventKey": "event.id"},
                },
            ),
            end(),
        ],
        [
            edge("c", "start", "h", "a = 1", 0),
            edge("d", "start", "end", isDefault=True, priority=1),
            edge("hr", "h", "r"),
            edge("re", "r", "end"),
        ],
    )
    assert triples(validate_workflow(wf)) == [
        ("UNSUPPORTED_EXPRESSION_DIALECT", "warning", None, "c"),
        ("UNSUPPORTED_EXPRESSION_DIALECT", "warning", "r", None),
        ("UNSUPPORTED_EXPRESSION_DIALECT", "warning", "r", None),
        ("UNSUPPORTED_EXPRESSION_DIALECT", "warning", "h", None),
        ("UNSUPPORTED_EXPRESSION_DIALECT", "warning", "h", None),
    ]


# --- semantics -----------------------------------------------------------------------------------------------


def test_receive_event_semantics() -> None:
    recv = node(
        "r",
        "receive-event",
        {
            "eventType": " ",
            "lookback": "PT0S",
            "outputs": [
                {"expression": "event.a"},
                {"contextKey": "k", "expression": "event.a"},
                {"contextKey": "k", "expression": " "},
                {"contextKey": "z", "expression": "event.("},
            ],
            "correlationKey": {"subscriptionKey": " ", "eventKey": "event.("},
        },
    )
    assert triples(validate_workflow(with_node(recv))) == [
        ("INVALID_EVENT_TYPE_VALUE", "warning", "r", None),
        ("MISSING_OUTPUT_CONTEXT_KEY", "warning", "r", None),
        ("DUPLICATE_OUTPUT_NAME", "warning", "r", None),
        ("MISSING_OUTPUT_EXPRESSION", "warning", "r", None),
        ("INVALID_OUTPUT_EXPRESSION", "error", "r", None),
        ("INVALID_LOOKBACK", "error", "r", None),
        ("MISSING_CORRELATION_KEY_EXPRESSION", "error", "r", None),
        ("INVALID_CORRELATION_KEY_EXPRESSION", "error", "r", None),
    ]


@pytest.mark.parametrize("lookback", ["run-start", "none", "PT5M", "P1D"])
def test_valid_lookbacks(lookback: str) -> None:
    recv = node("r", "receive-event", {"eventType": "e", "lookback": lookback})
    assert validate_workflow(with_node(recv)) == ()


def test_missing_event_type_and_duplicate_receivers() -> None:
    wf = workflow(
        [
            start(),
            node("r0", "receive-event", {}),
            node("r1", "receive-event", {"eventType": "e", "match": ["event.a"]}),
            node("r2", "receive-event", {"eventType": "e", "match": ["event.a"]}),
            node("r3", "receive-event", {"eventType": "e", "match": ["event.b"]}),
            end(),
        ],
        [
            edge("a", "start", "r0"),
            edge("b", "r0", "r1"),
            edge("c", "r1", "r2"),
            edge("d", "r2", "r3"),
            edge("e", "r3", "end"),
        ],
    )
    assert triples(validate_workflow(wf)) == [
        ("MISSING_EVENT_TYPE", "warning", "r0", None),
        ("DUPLICATE_EVENT_RECEIVER", "warning", "r2", None),
    ]


def test_duplicate_receiver_comparison_is_type_strict() -> None:
    wf = workflow(
        [
            start(),
            node("r1", "receive-event", {"eventType": "e", "match": ["x"], "extra": 1}),
            node("r2", "receive-event", {"eventType": "e", "match": ["x"]}),
            end(),
        ],
        [edge("a", "start", "r1"), edge("b", "r1", "r2"), edge("c", "r2", "end")],
    )
    assert codes(validate_workflow(wf)) == ["DUPLICATE_EVENT_RECEIVER"]


@pytest.mark.parametrize(
    ("timeout", "timeoutEdges", "normal", "expected"),
    [
        ("PT1M", 1, True, []),
        ("PT0S", 1, True, ["INVALID_RECEIVE_EVENT_TIMEOUT"]),
        ("-PT1M", 1, True, ["INVALID_RECEIVE_EVENT_TIMEOUT"]),
        ("P1M", 1, True, ["INVALID_RECEIVE_EVENT_TIMEOUT"]),
        ("soon", 1, True, ["INVALID_RECEIVE_EVENT_TIMEOUT"]),
        ("PT1M", 0, True, ["MISSING_TIMEOUT_EDGE"]),
        ("PT1M", 2, True, ["MULTIPLE_TIMEOUT_EDGES"]),
        ("PT1M", 1, False, ["MISSING_EVENT_EDGE"]),
    ],
)
def test_receive_event_timeout_rules(timeout: str, timeoutEdges: int, normal: bool, expected: list[str]) -> None:
    edges = [edge("s", "start", "r")]
    if normal:
        edges.append(edge("ok", "r", "end"))
    edges += [edge(f"t{i}", "r", "late", isTimeout=True) for i in range(timeoutEdges)]
    edges.append(edge("le", "late", "end"))
    wf = workflow(
        [start(), node("r", "receive-event", {"eventType": "e", "timeout": timeout}), action("late"), end()], edges
    )
    unrelated = {"DUPLICATE_EDGE", "NO_INCOMING_EDGES", "UNREACHABLE_NODE"}
    assert [c for c in codes(validate_workflow(wf)) if c not in unrelated] == expected


@pytest.mark.parametrize(
    ("timeout", "timeoutEdges", "normal", "expected"),
    [
        ("PT1M", 1, True, []),
        ("PT0S", 1, True, ["INVALID_HUMAN_TASK_TIMEOUT"]),
        ("-PT1M", 1, True, ["INVALID_HUMAN_TASK_TIMEOUT"]),
        ("P1M", 1, True, ["INVALID_HUMAN_TASK_TIMEOUT"]),
        ("soon", 1, True, ["INVALID_HUMAN_TASK_TIMEOUT"]),
        ("PT1M", 0, True, ["MISSING_TIMEOUT_EDGE"]),
        ("PT1M", 2, True, ["MULTIPLE_TIMEOUT_EDGES"]),
        ("PT1M", 1, False, ["MISSING_EVENT_EDGE"]),
    ],
)
def test_human_task_timeout_rules(timeout: str, timeoutEdges: int, normal: bool, expected: list[str]) -> None:
    edges = [edge("s", "start", "r")]
    if normal:
        edges.append(edge("ok", "r", "end"))
    edges += [edge(f"t{i}", "r", "late", isTimeout=True) for i in range(timeoutEdges)]
    edges.append(edge("le", "late", "end"))
    task = node("r", "human-task", {"description": "d", "outputs": [], "timeout": timeout})
    wf = workflow([start(), task, action("late"), end()], edges)
    unrelated = {"DUPLICATE_EDGE", "NO_INCOMING_EDGES", "UNREACHABLE_NODE"}
    assert [c for c in codes(validate_workflow(wf)) if c not in unrelated] == expected


def test_timeout_edge_sources_and_ignored_flags() -> None:
    wf = workflow(
        [start(), node("r", "receive-event", {"eventType": "e"}), end()],
        [
            edge("s", "start", "r"),
            edge("ok", "r", "end"),
            edge("t1", "r", "end", "context.x", 0, isDefault=False, isTimeout=True),
            edge("t2", "start", "end", isTimeout=True, isDefault=True),
        ],
    )
    problems = triples(validate_workflow(wf))
    assert problems == [
        ("DUPLICATE_EDGE", "warning", None, "t1"),
        ("INVALID_TIMEOUT_EDGE", "error", None, "t1"),
        ("TIMEOUT_EDGE_WITH_CONDITION", "warning", None, "t1"),
        ("INVALID_TIMEOUT_EDGE", "error", None, "t2"),
        ("TIMEOUT_EDGE_WITH_CONDITION", "warning", None, "t2"),
    ]


def test_timeout_edges_are_not_routing_edges() -> None:
    wf = workflow(
        [start(), node("r", "receive-event", {"eventType": "e", "timeout": "PT1M"}), action("late"), end()],
        [
            edge("s", "start", "r"),
            edge("ok", "r", "end", isDefault=True),
            edge("t", "r", "late", isTimeout=True),
            edge("le", "late", "end"),
        ],
    )
    assert codes(validate_workflow(wf)) == ["REDUNDANT_DEFAULT_EDGE"]


def test_human_task_semantics_and_output_metadata() -> None:
    task = node(
        "h",
        "human-task",
        {
            "title": "context.(",
            "body": "Hello ${context.name",
            "inputs": {"a": "", "b": None, "c": "context.c"},
            "outputs": [
                {"name": "n", "type": "number", "widget": "textarea", "defaultValue": "1"},
                {"name": "s", "widget": "select"},
                {"name": "o", "options": [{"label": "L"}], "defaultValue": 3},
                {"name": "n"},
            ],
        },
    )
    assert triples(validate_workflow(with_node(task))) == [
        ("INVALID_TASK_TITLE_EXPRESSION", "warning", "h", None),
        ("INVALID_TASK_BODY_EXPRESSION", "warning", "h", None),
        ("MISSING_TASK_DESCRIPTION", "warning", "h", None),
        ("EMPTY_TASK_INPUT_EXPRESSION", "warning", "h", None),
        ("EMPTY_TASK_INPUT_EXPRESSION", "warning", "h", None),
        ("DUPLICATE_OUTPUT_NAME", "warning", "h", None),
        ("WIDGET_TYPE_MISMATCH", "warning", "h", None),
        ("DEFAULT_VALUE_TYPE_MISMATCH", "warning", "h", None),
        ("SELECT_MISSING_OPTIONS", "warning", "h", None),
        ("MALFORMED_OUTPUT_OPTION", "warning", "h", None),
        ("DEFAULT_VALUE_TYPE_MISMATCH", "warning", "h", None),
    ]


def test_human_task_assignee_expressions() -> None:
    assignees = ["'alice'", "context.owner", "'a' +=", " ", "x -> x"]
    task = node("h", "human-task", {"description": "d", "outputs": [], "assignees": assignees})
    assert triples(validate_workflow(with_node(task))) == [
        ("INVALID_TASK_ASSIGNEE_EXPRESSION", "warning", "h", None),
        ("EMPTY_TASK_ASSIGNEE", "warning", "h", None),
        ("UNSUPPORTED_EXPRESSION_DIALECT", "warning", "h", None),
    ]


def test_human_task_valid_title_body_and_null_description() -> None:
    task = node(
        "h",
        "human-task",
        {
            "title": "'Hi ' += context.n",
            "body": "## ${context.n} ✓",
            "description": None,
            "outputs": [{"name": "ok", "type": "boolean", "defaultValue": False}],
        },
    )
    assert validate_workflow(with_node(task)) == ()


def test_missing_task_outputs() -> None:
    assert codes(validate_workflow(with_node(node("h", "human-task", {"description": "d"})))) == [
        "MISSING_TASK_OUTPUTS"
    ]


@pytest.mark.parametrize(
    ("duration", "expected"),
    [
        (None, [("MISSING_WAIT_DURATION", "warning", "w", None)]),
        ("PT30S", []),
        ("PT0S", []),
        ("-PT1S", []),
        ("pt1s", []),
        ("PT", [("INVALID_WAIT_DURATION", "error", "w", None)]),
        ("P1M", [("INVALID_WAIT_DURATION", "error", "w", None)]),
    ],
)
def test_wait_duration(duration: str | None, expected: list[Any]) -> None:
    config = {} if duration is None else {"duration": duration}
    assert triples(validate_workflow(with_node(node("w", "wait", config)))) == expected


def test_start_inputs() -> None:
    assert codes(validate_workflow(workflow([node("start", "start"), end()], [edge("e", "start", "end")]))) == [
        "MISSING_START_INPUTS"
    ]
    wf = workflow([start(inputs=[{"name": " "}, {"name": "a"}, {"name": "a"}]), end()], [edge("e", "start", "end")])
    assert triples(validate_workflow(wf)) == [
        ("INVALID_INPUT_DEFINITION", "warning", "start", None),
        ("DUPLICATE_INPUT_NAME", "warning", "start", None),
    ]


def test_automated_cycles_reported_per_component_in_declaration_order() -> None:
    wf = workflow(
        [start(), action("a1"), action("a2"), action("b1"), action("b2"), action("solo"), end()],
        [
            edge("e1", "start", "a1"),
            edge("e2", "a1", "a2"),
            edge("e3", "a2", "a1"),
            edge("e4", "a2", "b1", "context.x", 0),
            edge("e4d", "a2", "solo", isDefault=True, priority=1),
            edge("e5", "b2", "b1"),
            edge("e6", "b1", "b2"),
            edge("e7", "b2", "end"),
            edge("s1", "solo", "solo", "context.again", 0),
            edge("s2", "solo", "end", isDefault=True, priority=1),
        ],
    )
    cycles = [p.nodeId for p in validate_workflow(wf) if p.code == "AUTOMATED_CYCLE"]
    assert cycles == ["b1", "solo", "a1"]  # Tarjan completion order, as in Java


def test_unicode_identifiers_and_text() -> None:
    wf = workflow(
        [start("开始"), node("任务", "action", {"actionType": "é", "inputs": {"ü": "context['ключ']"}}), end("终")],
        [edge("边1", "开始", "任务"), edge("边2", "任务", "终")],
    )
    assert validate_workflow(wf) == ()


# --- parallel structure ---------------------------------------------------------------------------------------


def test_parallel_problems_are_errors_with_messages() -> None:
    wf = workflow(
        [start(), action("a"), action("b"), end()],
        [
            edge("e1", "start", "a"),
            edge("e2", "start", "b", "context.x == 1", 1),
            edge("e3", "a", "end"),
            edge("e4", "b", "end"),
        ],
    )
    (problem,) = [p for p in validate_workflow(wf) if p.code == "MIXED_FORK_EDGES"]
    assert (problem.severity, problem.nodeId, problem.edgeId) == (ERROR, "start", None)
    assert problem.message and "mixes unconditional" in problem.message


def test_balanced_fork_join_has_no_parallel_problems() -> None:
    wf = workflow(
        [start(), action("a1"), action("a2"), action("j"), end()],
        [
            edge("e1", "start", "a1"),
            edge("e2", "start", "a2"),
            edge("e3", "a1", "j"),
            edge("e4", "a2", "j"),
            edge("e5", "j", "end"),
        ],
    )
    assert triples(validate_workflow(wf)) == [("DUPLICATE_EDGE_PRIORITY", "warning", "start", None)]


def test_parallel_analysis_skipped_after_invalid_edge_references() -> None:
    wf = workflow(
        [start(), action("a1"), action("a2"), end("end1"), end("end2")],
        [
            edge("e1", "start", "a1"),
            edge("e2", "start", "a2"),
            edge("e3", "a1", "end1"),
            edge("e4", "a2", "end2"),
            edge("bad", "ghost", "end1"),
        ],
    )
    problems = codes(validate_workflow(wf))
    assert "INVALID_EDGE_SOURCE" in problems
    assert "PARALLEL_BRANCH_REACHES_END" not in problems


def test_problems_are_returned_as_tuple() -> None:
    assert isinstance(validate_workflow(with_node(action("a"))), tuple)


def test_per_source_edge_problems_follow_declaration_order() -> None:
    # Cross-source order is unspecified by the TCK (Java uses a HashMap); Python uses declaration order.
    wf = workflow(
        [start(), action("b"), action("a"), action("Bb"), action("Aa"), end()],
        [
            edge("s1", "start", "b"),
            edge("s2", "start", "a"),
            edge("s3", "start", "Bb"),
            edge("s4", "start", "Aa"),
            edge("b1", "b", "end", "context.x", 0),
            edge("b2", "b", "a", "context.y", 1),
            edge("a1", "a", "end", "context.x", 0),
            edge("a2", "a", "Bb", "context.y", 1),
            edge("B1", "Bb", "end", "context.x", 0),
            edge("B2", "Bb", "Aa", "context.y", 1),
            edge("A1", "Aa", "end", "context.x", 0),
            edge("A2", "Aa", "b", "context.y", 1),
        ],
    )
    noDefault = [p.nodeId for p in validate_workflow(wf) if p.code == "NO_DEFAULT_EDGE"]
    assert noDefault == ["b", "a", "Bb", "Aa"]
