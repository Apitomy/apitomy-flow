# Python Engine

`apitomy-flow` is an embeddable Python engine for the same workflow definitions and instance JSON as the
Java engine. Like the Java engine it is stateless and synchronous: state in, updated state out. The host
stores definitions and instances, schedules timers, stores events, and performs asynchronous work.

The Python engine, the Java engine and the browser simulator accept the same **EL subset**. See
[Expression dialect](#expression-dialect) below.

The other guides show Python next to Java: [Quick Start](../getting-started/quick-start.md),
[Engine Usage](engine-usage.md), [Node Executors](node-executors.md),
[Event Correlation](event-correlation.md), [Error Handling](error-handling.md) and
[Validation](validation.md). This page covers what is specific to Python.

## Installation

The runtime core requires Python 3.12 or newer and has no third-party dependencies:

```bash
pip install apitomy-flow                    # runtime core
pip install "apitomy-flow[document-tools]"  # adds RFC 8785 content revisions and change sets
```

The distribution is published to [PyPI](https://pypi.org/project/apitomy-flow/) from 4.0.1 on, with the same
version number as the Java and npm artifacts. Pick the release that matches the engines you exchange instances
with. The import package is `apitomy_flow`; the package ships `py.typed` type information.

## Java and Python names

Python uses snake_case for methods and attributes, and attributes instead of record accessor methods
(`instance.active_branches`, not `instance.activeBranches()`). `null` is `None`. Other differences:

| Java | Python |
|---|---|
| `NodeExecutorProvider.fromList(a, b)` | `ExecutorProvider.from_list([a, b])`, or subclass `ExecutorProvider` |
| `matchesEvent(workflow, instance, nodeId, event)` | `matches_event(workflow, instance, event, node_id=...)` |
| `getHumanTaskInfo(workflow, instance, nodeId)` and the other info overloads | `get_human_task_info(workflow, instance, node_id=None)` |
| `ActionInfo.inputs()`, `expectedOutputs()` | `ActionInfo.resolved_inputs`, `expected_outputs` |
| `WorkflowErrorHandler.handleError(...)`, plus legacy `handleNodeError` / `handleNoMatchingEdge` | `WorkflowErrorHandler.handle_error(...)` only |
| `ErrorResolution.transitionTo(nodeId)` | `ErrorResolution.transition_to(nodeId)` |
| `IllegalStateException` | `WorkflowStateError` |
| `WorkflowValidationException` | `WorkflowValidationError` |
| `ConditionEvaluationException` | `ExpressionError` |
| `ConditionEvaluator.evaluate`, `resolve`, `isValid` | `evaluate_condition`, `resolve_expression`, `validate_expression` (see [Expressions outside a workflow](#expressions-outside-a-workflow)) |
| `new WorkflowValidator().validate(workflow)` | `validate_workflow(workflow)`, or `validate_document(data)` for raw JSON |
| Jackson binding of `Workflow` and `WorkflowInstance` | `workflow_from_dict` / `load_workflow`, `load_instance` / `dump_instance` |
| `node.typedConfig()` | `node.typed_config()` (views in `apitomy_flow.config`) |
| `ContentRevision.of`, `ChangeSets.apply` / `applyChecked` | `document_tools.content_revision`, `apply_changeset` / `apply_changeset_checked` |
| `java.time.Instant`, `java.time.Duration` | `apitomy_flow.Instant`, `apitomy_flow.Duration` (nanosecond precision) |

A few data fields keep their wire spelling in Python: `ValidationProblem.nodeId` / `edgeId`,
`WorkflowError.nodeId` / `edgeId`, `ErrorResolution.targetNodeId` and `ChangeSetError.opIndex`; the
parameter of `ErrorResolution.transition_to` is also named `nodeId`.

## Complete example

This example registers a synchronous executor, parks on a human task, persists and reloads the waiting
instance, and completes the task. It is verified in CI against the installed wheel and sdist
(`engine-python/examples/pending_approval.py`):

```python
--8<-- "engine-python/examples/pending_approval.py"
```

## Registering executors

An `action` node delegates to the `NodeExecutor` whose `action_type()` equals the node's `actionType`.
`execute(context)` receives a `NodeExecutionContext` with the `workflow`, `instance`, `node`, resolved
`inputs` and `node_config`, and returns a `NodeResult`:

| Status | Meaning |
|---|---|
| `NodeResultStatus.COMPLETED` | Output is validated against declared outputs, mapped, and merged; routing continues |
| `NodeResultStatus.FAILED` | Enters recovery through the error handler |
| `NodeResultStatus.PENDING` | The branch parks; the host completes it later (partial output may be merged) |

Register executors with `ExecutorProvider.from_list([...])`, which snapshots the list and rejects duplicate
or invalid action types, or implement `ExecutorProvider.get_executor(action_type)` for dynamic lookup.
`WorkflowEngine(executor_provider, listeners, error_handler, *, clock=...)` takes every dependency in its
constructor and is immutable. The optional `clock` returns an `Instant` and makes tests deterministic.

## The start, complete, persist loop

1. `start_workflow(workflow, initial_context, instance_id)` validates the definition (raising
   `WorkflowValidationError`) and required start inputs, then advances every runnable branch until each one
   parks or the instance terminates.
2. Persist the returned `WorkflowInstance` with `dump_instance(instance)` (or `instance_to_dict`). The
   instance JSON is the same wire format the Java engine reads and writes.
3. When external input arrives, load the instance (`load_instance`), call `complete_node(...)`, and persist
   the result. Instances are immutable; every call returns a new instance (no-op calls may return the input).

Definitions, instances and the values in them also support `pickle` and `copy`, for example to hand one to
another process. The copies are immutable too; use `thaw` for data you can change. `copy.deepcopy` and `pickle`
also copy opaque host objects held in a context, and an error's cause; they fail if such an object does not
support them. Store instances as JSON rather than pickles: a pickle can only
be read by Python and may not load in another version of the package.

Hosts serialize deliveries per instance and deduplicate them; the engine has no locking, storage or
background threads.

### Branch-addressed completion

With parallel forks, several branches can be parked at once and `current_node_id` is `None`. Enumerate
`instance.active_branches` and complete one branch at a time with
`complete_node(workflow, instance, node_id, result)`. Completion resumes only the addressed branch; its
unanswered siblings stay parked. `complete_current_node(workflow, instance, result)` is a convenience for the
single-cursor case and raises `WorkflowStateError` when several branches are parked. Parked-node details come
from `get_action_info`, `get_human_task_info`, `get_receive_event_info` and `get_wait_info`, each accepting
an optional `node_id`.

### Synchronous versus external asynchronous work

Executors run synchronously inside the engine call. Return `COMPLETED` only for work that finished within
the call. For long-running or remote work, start it idempotently (for example through an outbox committed
with the instance), return `PENDING`, and later call `complete_node` with the real result. Human tasks, waits
and receive-event nodes always park for external completion; the host schedules wait timers and completes
the wait node when they fire.

## Event correlation, timeouts and lookback

Receive-event nodes behave as described in [Event Correlation](event-correlation.md); method names use
snake_case:

- `matches_event(workflow, instance, event, node_id=...)` is read-only. It checks the event `type`, the
  correlation key (when configured), then every `match` expression with `context` and `event` in scope.
- `evaluate_event_key(workflow, node_id, event)` evaluates the configured event key; store
  `ReceiveEventInfo.subscription_key` in an indexed column to find candidate instances.
- Deliver the chosen event with `complete_node(workflow, instance, node_id,
  NodeResult(NodeResultStatus.COMPLETED, event))`. Output mappings see one pre-merge context and commit
  atomically; a node without `outputs` does not merge event data.
- `ReceiveEventInfo.timeout` is a `Duration`. Schedule a timer and call
  `on_receive_event_timeout(workflow, instance, node_id)` when it fires; this follows the node's timeout edge
  and is a no-op if the branch is no longer parked. Human tasks work the same way with
  `HumanTaskInfo.timeout` and `on_human_task_timeout(workflow, instance, node_id)`.
- `ReceiveEventInfo.lookback` is a parsed `EventLookback` (`LookbackMode.RUN_START`, `NONE` or `DURATION`
  with a `Duration`). Running the lookback search over stored events is the host's job.

`Instant` and `Duration` keep Java's nanosecond precision, so instance timestamps survive Java/Python
round trips exactly.

## Error and listener policies

Runtime failures are structured `WorkflowError` values with a `WorkflowErrorPhase` (`input-resolution`,
`executor-lookup`, `execution`, `result-validation`, `output-validation`, `output-mapping`,
`edge-condition`, `edge-selection`, `error-handler`) and the offending node, edge, or expression. A
`WorkflowErrorHandler.handle_error(instance, node, result, error)` returns an `ErrorResolution`:
`ErrorResolution.fail()`, `ErrorResolution.retry()` or `ErrorResolution.transition_to(nodeId)`. Without a
handler every error fails the instance. The same budgets as Java apply: 100 driver units per advancement and
ten local executor retries after the first attempt. Routing RETRY re-evaluates edges without re-running the
completed action. An exception raised by the error handler fails the instance once, and so does a transition
that would disturb an [unfinished parallel region](error-handling.md#transition-targets-in-parallel-regions).

`WorkflowEventListener` callbacks (`on_workflow_started`, `on_node_entered`, `on_node_completed`,
`on_edge_followed`, `on_workflow_completed`, `on_workflow_failed`, `on_workflow_cancelled`) are synchronous
observations, not transaction boundaries. Each listener exception is logged and swallowed independently.
Host exception handling catches `Exception`, never `BaseException`.

## Expression dialect

Conditions, inputs, titles and correlation keys use the EL subset shared with the Java engine and the browser
simulator:

- Root beans `context` and `event`; property access (`context.order.id`), indexes (`context.items[0]`,
  `context['key with spaces']`) and array `length` (`context.items.length`).
  Reading a property or index of `null`, or with a `null` index, yields `null`, so
  `context.review.approved == true` is `false` when `review` is missing.
- Literals: strings in single or double quotes, numbers, `true`, `false`, `null`.
- Operators by increasing precedence: `?:`, `||`/`or`, `&&`/`and`, `==`/`eq` `!=`/`ne`, `<` `>` `<=` `>=`
  (`lt` `gt` `le` `ge`), string concatenation `+=`, `+` `-`, `*` `/` `div` `%` `mod`, unary `-` `!` `not`
  `empty`.
- `+=` concatenates the text of both operands, for example `'Approve ' += context.amount`. It raises an
  `ExpressionError` when an operand is `null` (including a missing context key) or an object or array, so a
  task title built with `+=` falls back to the node name when a value is missing. `+` is numeric addition
  (numeric strings are coerced), never concatenation.

**Unsupported syntax** is classified separately from malformed syntax: lambdas (`->`), collection and map
literals, assignment, `;` sequences, method calls, and non-ASCII identifiers. Evaluation raises an
`ExpressionError` with category `unsupported`. Validation reports the `UNSUPPORTED_EXPRESSION_DIALECT` warning
for edge conditions, task titles, bodies and assignees, correlation keys and event output mappings. It does not check
action inputs, human-task inputs or receive-event `match` expressions, so unsupported or malformed text there
is found only at runtime. The Java engine and validator classify and reject the same text. Each call site keeps
its existing failure policy: routing and input failures enter recovery, event matching returns `False`, and presentation text falls back.

**Numeric boundary.** Evaluation follows the browser's JavaScript semantics, not Python's: booleans are not
numbers (comparing one with a number, as in `context.flag == 1`, raises an `ExpressionError` rather than
returning `false`), arithmetic is binary64 (so it rounds integers above 2^53), `%` takes the sign of the dividend, and division by zero produces
a non-finite value. A condition may use such a value (`1 / 0 > 5` is `true`), but an instance stores only finite
numbers, so the engine rejects NaN and infinity, at any depth, where they would enter it:

| Source | Failure |
|---|---|
| Action and human-task inputs | `INPUT_RESOLUTION`, before the action runs or the task parks |
| Values mapped from an event | `OUTPUT_MAPPING`; unmapped event fields are not checked |
| Executor results, and results passed to `complete_node` for other nodes | `RESULT_VALIDATION` |
| `start_workflow` context, `instance_from_dict`, `load_instance` | `ValueError` |

The first three go to the [error handler](#error-and-listener-policies). `get_action_info` and
`get_human_task_info` raise the `INPUT_RESOLUTION` error if an input has become non-finite. `json.loads` accepts
`NaN` and reads `1e400` as infinity, so host data can contain these values. The Java engine does not check:
it accepts them and Jackson writes them as the strings `"NaN"` and `"Infinity"`.

Integers above 2^53 keep every digit when they are compared with another integer or with whole-number text, and when
they are converted to text, as in the Java engine. A comparison with a floating-point number is binary64.
Converting an integer of more than 640 digits to text, or comparing it with whole-number text that is also longer than
640 digits, is an `ExpressionError`. The browser simulator rounds integers above 2^53 when it reads the JSON.

Arithmetic on integers above 2^53 and opaque host objects are outside the cross-engine guarantee. Float-valued numbers render
as `7` and `100000000000000000000` where Java renders `7.0` and `1.0E20`; do not rely on float-valued correlation keys or
assignees when mixing engines.

**Differences from the browser simulator.** Python shares the browser's expression semantics and renders
template containers as compact JSON (Java uses map/list text). It differs where the browser is a simulator:
the browser does not execute actions, fire timers, apply recovery, or persist runtime instances, and it
applies start-input defaults where Python follows Java. Every difference is listed with evidence in
`conformance/tck/v1/deviations.json`.

## Expressions outside a workflow

A host can use the workflow expression language for its own purposes, such as filtering which events start a
workflow, previewing which stored events a filter matches, or checking an expression when a user saves it.
These functions run the engine's own evaluator, so the text behaves as it does inside a workflow:

```python
--8<-- "engine-python/examples/expressions.py:usage"
```

- `evaluate_condition(expression, *, context=None, event=None)` returns `True` only for a boolean `true`
  result; `1` and `'true'` are not coerced. **A blank or `None` expression is `True`**, like an edge without a
  condition, so an empty filter matches everything.
- `resolve_expression(expression, *, context=None, event=None)` returns the value, or `None` for a blank or
  `None` expression. Objects and arrays are new `dict` and `list` values that you can change freely. Opaque host
  objects are returned by reference, and division by zero gives a non-finite float.
- `validate_expression(expression)` parses without evaluating and returns a tuple of `ExpressionProblem`
  (`code`, `category`, `expression`, `message`), empty when the expression is usable or blank.

| `code` | `category` | Meaning |
|---|---|---|
| `INVALID_EXPRESSION` | `syntax` | Malformed text. The workflow validator reports it under a code naming the location, such as `INVALID_CONDITION`. |
| `UNSUPPORTED_EXPRESSION_DIALECT` | `unsupported` | Syntax outside the subset, as described above. Evaluating it always fails. |

Evaluation raises `ExpressionError`, whose `category` is `syntax`, `unsupported` or `evaluation`. An omitted
`context` is empty and an omitted `event` is `null`, so anything read from either resolves to `null`:
`event.type == 'x'` is then `false`, and `event.type != 'x'` is `true`. Inside a workflow, only receive-event
matches, event keys and output mappings can read `event`; elsewhere it is an unknown name and raises. Parsing
cannot find failures that depend on the data, or a root name other than `context` and `event`; those raise
category `evaluation`. The functions never modify `context` or `event`.

## Java and Python instance interchange

Instance JSON written by either runtime can be resumed by the other for the portable contract: pending
actions, parked human tasks, waits and receivers, nested parallel arrivals, event mappings, timeout paths,
recorded history input/title/body/assignees, and recovery after resume. Timestamps keep nanosecond text. The TCK
checks Java→Python, Python→Java, and both same-runtime controls on every build.

Interchange does not cover executor implementations (each host registers its own), opaque host objects in
context, non-finite or very large numbers, or float-valued correlation keys. Historical titles and bodies are preserved verbatim; a newly entered task may render
container values differently by runtime.

## Document tools

With the `document-tools` extra, `apitomy_flow.document_tools` provides `content_revision` (RFC 8785
canonical hash with layout stripped), `strip_layout`, and change-set application (`apply_changeset`,
`apply_changeset_checked`). Importing it without the extra raises `ImportError`; the engine core never
imports it.
