"""Python engine guide example: use workflow expressions outside a workflow, as an event filter.

The section between ``--8<--`` markers is included in ``docs/user-guide/python-engine.md``; the test suite
runs this file (``tests/test_docs_examples.py``), so the published snippet stays correct.
"""

# --8<-- [start:usage]
from apitomy_flow import ExpressionError, evaluate_condition, resolve_expression, validate_expression

event_filter = "event.type == 'order' && event.payload.value < context.limit"

# When the filter is saved: report problems without evaluating it
for problem in validate_expression(event_filter):
    print(problem.code, problem.message)

# When an event arrives: decide whether it starts a workflow
event = {"type": "order", "payload": {"value": 40}}
try:
    matched = evaluate_condition(event_filter, context={"limit": 100}, event=event)
except ExpressionError as error:  # for example, a comparison of incompatible types
    print(error.category, error.detail)
    matched = False

# Any expression can also be resolved to its value
payload = resolve_expression("event.payload", event=event)
# --8<-- [end:usage]

assert matched is True
assert payload == {"value": 40}
assert validate_expression(event_filter) == ()
assert [problem.code for problem in validate_expression("event.type ==")] == ["INVALID_EXPRESSION"]
assert [problem.code for problem in validate_expression("x -> x")] == ["UNSUPPORTED_EXPRESSION_DIALECT"]
