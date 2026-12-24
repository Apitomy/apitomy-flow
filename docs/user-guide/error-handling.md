# Error Handling

The host supplies a `WorkflowErrorHandler` to choose failure, retry, or recovery transitions. The default
handler fails. Errors carry structured diagnostics; Java also keeps its legacy callback methods, and both
engines keep the legacy wire fields. See [current contracts](current-contracts.md) for compatibility.

## Structured and legacy callbacks

`handleError(instance, node, result, WorkflowError error)` is an additive default method. Override it to
inspect `phase()`, `nodeId()`, `edgeId()`, `expression()`, `field()`, message, and cause. IDs/fields that do
not apply are null. Existing handlers can continue implementing:

```java
ErrorResolution handleNodeError(WorkflowInstance instance, WorkflowNode node,
                                NodeResult result, Exception error);
ErrorResolution handleNoMatchingEdge(WorkflowInstance instance, WorkflowNode node);
```

The Python engine has only the structured method. Subclass `WorkflowErrorHandler`, override `handle_error`,
and pass the handler as the engine's third argument:

```python
--8<-- "engine-python/examples/error_handling.py:handler"

--8<-- "engine-python/examples/error_handling.py:register"
```

In Java, the default adapter preserves legacy dispatch. Explicit FAILED results supply the result and a null
exception. Executor exceptions preserve their original identity; newly diagnosed input/output/result
failures supply `WorkflowError`. Edge-condition exceptions carry the expression via
`ConditionEvaluationException` rather than being reduced to “no matching edge.” Missing-edge selection
still invokes `handleNoMatchingEdge`. Override structured handling for a uniform view across phases.

Python's `WorkflowErrorPhase` members have the same names; their values are the lowercase wire names
(`input-resolution`, `executor-lookup`, ...).

| Phase | Examples |
|---|---|
| `INPUT_RESOLUTION` | Action/human-task input expression threw before work or parking |
| `EXECUTOR_LOOKUP`, `EXECUTION` | Missing/throwing provider, thrown executor, explicit failed result |
| `RESULT_VALIDATION`, `OUTPUT_VALIDATION` | Null result/status, malformed output keys, missing required action output |
| `OUTPUT_MAPPING` | Receive-event mapping failed before merging |
| `EDGE_CONDITION`, `EDGE_SELECTION` | Condition exception or no matching edge |
| `ERROR_HANDLER` | Handler threw or returned an invalid resolution |

The Python engine also reports NaN and infinite numbers in inputs, results and mapped event values. See
"Numeric boundary" in its [expression dialect](python-engine.md#expression-dialect).

## Recovery decisions

| Decision | Behavior |
|---|---|
| `ErrorResolution.fail()` | Set FAILED, preserve a diagnostic `failureReason`, notify `onWorkflowFailed` |
| `ErrorResolution.retry()` | Retry at the failed boundary; see the phase-specific behavior below |
| `ErrorResolution.transitionTo("repair")` (Python: `transition_to`) | Enter an existing non-START node through normal execution/parking behavior; [parallel regions](#transition-targets-in-parallel-regions) restrict the target |

Recovery affects the failed branch; unanswered parked siblings remain parked. Invalid output is not
merged. A malformed handler fails once without recursive handler invocation, retaining the handler cause
and original error. Failure of one branch fails the instance.

### Transition targets in parallel regions

A parallel region is unfinished from the moment its fork activates the branches until its join fires. While
other branches are active or have already arrived at a join, a transition of the failing branch must not
disturb them:

| Failing branch | Valid target | Rejected target |
|---|---|---|
| Inside a region | Any node of its own arm, between the fork and join of the innermost region | The fork, the join, a sibling arm, or any other node of an enclosing region |
| Inside a region, leaving it | A node with no path back to the fork or join of any enclosing region, for example a repair node leading to an end | Anything from which a fork or join of an enclosing region is reachable, including through a loop |
| Already outside every region, while other branches remain | A node ahead of it, or a path that no other branch can reach and that contains no join | The region it left, or a node that another branch has a path to in the definition, even through a join that can no longer fire |

END nodes are always valid: they complete the instance and cancel the siblings. With no unfinished region,
for example in a linear workflow, or once the join has fired and no other branch remains, every non-START
node is valid. This includes going back before the fork, which runs the whole region again.

Enter a region only through its fork. The engine accepts a target inside a region that has not started, such as
a nested one further along the same arm, but only that one branch then reaches the join, so the instance later
fails with a parallel deadlock.

A branch that leaves its region gives up on the join, which can then never fire. Its siblings stay parked,
and the instance completes when a branch reaches an END node. If two branches leave the region, their paths
must not share a node other than END, because a node holds at most one branch.

A rejected target is an invalid handler decision: the instance becomes FAILED with an `ERROR_HANDLER` error
whose message says that the target "conflicts with an unfinished parallel region". Instead of restarting a
region from one of its branches, a handler can:

- return `retry()` or transition to an earlier node of the same arm;
- transition to a repair node inside the same arm that continues to the join;
- let the branch reach the join with an error flag in its output, and loop back to the fork after the join;
- return `fail()`, or transition to a repair path or END, and start a new instance.

### What RETRY repeats

| Failure boundary | RETRY behavior | Guard |
|---|---|---|
| Action input resolution, provider lookup, execution, result/required-output validation during execution | Repeat the action attempt from input resolution; executor side effects may repeat if execution is reached | Local action retry loop |
| Rejected external ACTION completion (result/required-output failure or FAILED result) | Queue action re-execution, resolving inputs again; do not merely await another completion | External retry consumes a driver unit; action re-execution has its own local retry loop |
| Non-action external completion or external output-mapping failure | Leave the instance parked for another host delivery; do not merge rejected output | No immediate retry loop |
| Human-task input failure on entry | Repeat input resolution before parking; this is not an external completion retry | Shared driver budget |
| `EDGE_CONDITION` or `EDGE_SELECTION` | Re-evaluate outgoing routing, without re-executing the completed action or awaiting another delivery | Unsuccessful selection consumes a shared driver unit |

### Retry limits and durability

Each local action execution retry loop allows **ten retries after its initial attempt**. This is not a
total allowance across every action in an engine call. Recovery entries, externally requested action
retries, human input retries, ordinary edge moves, and unsuccessful edge selections use the shared
**100-unit driver budget**. Successful selection itself adds no charge; a fork charges each child move.
These guards bound in-process loops; they do not schedule backoff or persist an attempt policy. A repeated
immutable input error will not repair itself through immediate retries.

For transient action failures a handler can return `retry()` under its own host policy; for bad config or
data, transition to a repair node or fail. Do not mutate `instance.context()` (Python: `instance.context`) to
increment a retry counter:
it is an owned snapshot. Persist durable attempt counts and scheduling in the host. Declarative retry and
backoff remain proposed in [#86](https://github.com/Apitomy/apitomy-flow/issues/86).

## Errors outside recovery

| Situation | Java | Python |
|---|---|---|
| Invalid definition at start | `WorkflowValidationException` | `WorkflowValidationError` (its `problems` lists every problem) |
| Missing or null required start input | `IllegalArgumentException` before execution | `ValueError` before execution |
| Completing a non-WAITING instance or a node that is not parked | `IllegalStateException` | `WorkflowStateError` |
| Input-resolution failure in a read-only action/human info call | `WorkflowError` | `WorkflowError` |
| `resolveExpression` / `resolve_expression` cannot evaluate | `ConditionEvaluationException` | `ExpressionError` |
| Fatal host errors | JVM `Error`s propagate | `BaseException`s that are not `Exception`s propagate |

Inspect validation problems rather than treating a start failure as an executor retry. Read-only info calls
cannot change state. Event matching returns false on evaluation failure, and correlation does not complete
the node. Listener exceptions are logged and swallowed, and later listeners still run.

## Host integration

`failureReason` remains a string for wire compatibility, not a stable machine-readable format.
`onWorkflowFailed` receives the structured error, or null (Python: `None`) when the failure has no structured
cause, for example when the 100-unit driver budget runs out. Error recovery does not roll back external side
effects; use idempotency and durable host transactions/outboxes. Listeners are synchronous observations
without exactly-once delivery, replay, veto, or persistence guarantees.

See [Engine errors and host extension contracts](../developer-guide/engine-errors.md) for registration
validation, nullability, callback ordering, legacy adapter details, and migration guidance. The
[executable examples](../developer-guide/documentation-checks.md) exercise these paths.
