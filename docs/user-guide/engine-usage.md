# Engine Usage

`WorkflowEngine` is a stateless class, in Java and in Python, with synchronous calls and support for
asynchronous work. Python method and field names are the snake_case forms of the Java names
(`startWorkflow` → `start_workflow`, `activeBranches` → `active_branches`); the
[Python Engine](python-engine.md#java-and-python-names) page lists every difference.
State-changing calls return snapshots without mutating the input; read-only calls return info or values.
Some no-op paths return the same snapshot. See [current contracts](current-contracts.md).

## Creating the Engine

=== "Java"

    ```java
    WorkflowEngine engine = new WorkflowEngine(
        NodeExecutorProvider.fromList(executor1, executor2),  // NodeExecutorProvider
        List.of(listener1, listener2),                        // WorkflowEventListener implementations
        myErrorHandler                                        // WorkflowErrorHandler (optional, defaults to fail-on-error)
    );
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/engine_usage.py:create"
    ```

`NodeExecutorProvider` is a functional interface: implement custom lookup (e.g. a service registry), or
use `fromList`. In Python, use `ExecutorProvider.from_list`, or subclass `ExecutorProvider` and override
`get_executor`. All dependencies are passed via constructor — no CDI or service discovery. The Python
constructor also takes an optional keyword-only `clock` for deterministic tests.

## Starting a Workflow

=== "Java"

    ```java
    // With auto-generated UUID
    WorkflowInstance instance = engine.startWorkflow(definition, initialContext);

    // With caller-provided ID
    WorkflowInstance instance = engine.startWorkflow(definition, initialContext, "my-id-123");
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/engine_usage.py:start"
    ```

`startWorkflow` does the following:

1. Validates the workflow definition (rejects if any ERROR-level validation problems exist)
2. Validates the initial context against the start node's input schema
3. Creates a new instance in `RUNNING` status
4. Fires `onWorkflowStarted`
5. Enters the start node and evaluates outgoing edges
6. Chains through action nodes until a wait state or end is reached

The returned instance is in `WAITING` (all remaining branches parked, including pending actions),
`COMPLETED` (reached an end node), or `FAILED` (unrecovered execution error).

## Completing a Waiting Node

=== "Java"

    ```java
    NodeResult result = new NodeResult(NodeResultStatus.COMPLETED,
        Map.of("approved", true, "comment", "Looks good"));

    WorkflowInstance updated = engine.completeCurrentNode(definition, instance, result);
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/engine_usage.py:complete"
    ```

- Throws `IllegalStateException` (Python: `WorkflowStateError`) if the instance is not `WAITING` or has no
  single current node
- Merges the result's output into the workflow context
- Evaluates outgoing edges and chains through action nodes until the next wait or end

Use `completeNode(definition, instance, nodeId, result)` when parallel branches may be parked. It rejects
a node that is not an active parked branch. Completed ACTION results must supply non-null required outputs
under their declared names, before alias mapping. Invalid/failed results enter
[error recovery](error-handling.md); they are not successful completions. Human-task output declarations
remain presentation metadata rather than submission validation.

## Cancelling a Workflow

=== "Java"

    ```java
    WorkflowInstance cancelled = engine.cancelWorkflow(definition, instance);
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/engine_usage.py:cancel"
    ```

- Sets status to `CANCELLED` and fires `onWorkflowCancelled`
- No-op if the instance is already in a terminal state (`COMPLETED`, `FAILED`, `CANCELLED`)

## Checking Event Correlation

=== "Java"

    ```java
    boolean matches = engine.matchesEvent(definition, instance, eventPayload);
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/event_correlation.py:matches-any"
    ```

See [Event Correlation](event-correlation.md) for details.

## Handling Wait States

Human Task, Receive Event, Wait, and ACTION returning `PENDING` park until the host resumes them.
The driver continues runnable siblings before returning `WAITING`. Use this branch-aware host pattern:

1. **Detect** — after start/completion returns, check `instance.status() == WAITING`
2. **Introspect** — enumerate `activeBranches` and call node-addressed `get*Info` methods
3. **Handle** — perform the external work (present a task inbox, listen for events, schedule a timer)
4. **Resume** — call `completeNode(workflow, latestInstance, nodeId, result)` with the outcome

=== "Java"

    ```java
    WorkflowInstance instance = engine.startWorkflow(workflow, inputs);

    if (instance.status() == InstanceStatus.WAITING) {
        for (ActiveBranch branch : instance.activeBranches()) {
            String nodeId = branch.nodeId();
            HumanTaskInfo task = engine.getHumanTaskInfo(workflow, instance, nodeId);
            ReceiveEventInfo event = engine.getReceiveEventInfo(workflow, instance, nodeId);
            WaitInfo wait = engine.getWaitInfo(workflow, instance, nodeId);
            ActionInfo action = engine.getActionInfo(workflow, instance, nodeId);
            // For this node, dispatch the applicable task/event/timer/action integration.
            // Store nodeId with the work item; persist state before durable dispatch.
        }
    }
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/engine_usage.py:wait-states"
    ```

The host persists the returned instance, schedules timers, manages subscriptions and serializes delivery
against the latest saved state. Use durable dispatch/idempotency for external side effects; callbacks and
completion IDs provide no exactly-once guarantee. See [compatibility](current-contracts.md).

### Pending actions

An executor may dispatch external work and return:

=== "Java"

    ```java
    return new NodeResult(NodeResultStatus.PENDING, Map.of("jobId", jobId));
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/engine_usage.py:pending"
    ```

Partial output is mapped/merged immediately; the history entry stays open and no `onNodeCompleted` fires.
The host later supplies `COMPLETED` or `FAILED` through `completeNode`. A `PENDING` completion re-parks the
node and may merge further partial output. Required ACTION outputs are checked on the final result itself;
an earlier partial value in context does not satisfy a missing required field in that result.

`getActionInfo(workflow, instance, nodeId)` returns `nodeId`, `nodeName`, `actionType`, resolved `inputs`, and
`expectedOutputs` for an active parked action, or null otherwise. In Python, `get_action_info` returns
`node_id`, `node_name`, `action_type`, `resolved_inputs` and `expected_outputs`. Info reads do not execute the
action. Input resolution failures in action/human info reads throw `WorkflowError` rather than applying
recovery.

The overloads without `nodeId` (Python: calls without `node_id`) use the single current node, or the first
eligible branch in `activeBranches` order when multiple branches are parked. They do not enumerate all work.
The corresponding `matchesEvent` convenience overload means “any parked receiver matches”; it does not
identify the node to finish.

## Resolving Expressions

=== "Java"

    ```java
    Object value = engine.resolveExpression("context.creditScore", instance.context());
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/engine_usage.py:resolve"
    ```

Evaluates an expression against workflow context and returns the resolved value. This is useful for resolving
human-task display values. Both engines evaluate the
[EL subset](workflow-model.md#expressions). Java navigates maps, lists, arrays and Jackson `JsonNode` values, and
throws `ConditionEvaluationException` when an expression cannot be parsed or evaluated. A scalar node becomes its
plain Java value (JSON null as `null`, binary as base64 text, a decimal as a `Double` unless that would lose
digits), while an object or array result stays a `JsonNode`; the stored context is not converted. Python navigates
mappings and lists and raises `ExpressionError` (from `apitomy_flow`). Other host objects can be returned and
compared, but their properties cannot be read.

## Getting Human Task Info

=== "Java"

    ```java
    HumanTaskInfo info = engine.getHumanTaskInfo(definition, instance);
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/engine_usage.py:task-info"
    ```

Returns `HumanTaskInfo` for an eligible parked human-task node, null (Python: `None`) otherwise. The record
contains the fields below; Python spells them in snake_case (`node_id`, `node_name`, ...) and returns
`outputs` and `assignees` as tuples.

| Field | Type | Description |
|-------|------|-------------|
| `nodeId` | String | The human-task node ID |
| `nodeName` | String | The human-task node name |
| `title` | String | The task title (e.g. an inbox subject): the node's `title` expression resolved, else the node name |
| `description` | String | Instructions for the person completing the task |
| `body` | String | Rich task content as raw markdown: the node's `body` template rendered, else the `description` |
| `assignees` | List<String> | Who should complete the task, resolved from the node's `assignees`; empty means the host default |
| `inputs` | Map<String, Object> | Display labels as keys, resolved context values as values |
| `outputs` | List<OutputDefinition> | The form fields to complete the task (see below) |
| `timeout` | Duration | Configured timeout to schedule, or null when the task waits indefinitely (see [below](#human-task-timeouts)) |

Input expression strings resolve against instance context; non-string JSON inputs remain literals.

`title` is resolved against the instance context each time the info is read, and non-string results are
converted to text. It falls back to `nodeName` when the node has no title, the expression fails, or it
yields `null`; a failing title is logged as a warning and never blocks the task. Use `title` rather than
`nodeName` as the subject of task inbox items.

`body` is also rendered each time the info is read. Every embedded `${...}` expression is evaluated on its
own; one that fails or yields `null` renders as an empty string (logged as a warning), so the rest of the
body still renders. When the node has no body, or the template cannot be parsed, `body` is the
`description` (possibly `null`), so hosts can always render `body` as the main task content. The value is
**raw, unescaped markdown**: context values are inserted verbatim and may contain markdown, HTML, or links
from external data, so hosts must sanitize it when rendering.

`assignees` is resolved each time the info is read, in authored order. Entries that fail or yield `null`, an
object or a list are dropped and logged as a warning, so check for an empty list even when the node
configures assignees. The strings are opaque to the engine: the host maps them to its users or groups. The
list resolved when the task was entered is kept on its history entry.

### Output field metadata

Each `OutputDefinition` describes one form field a person fills in to complete the task. Only `name`
is required; every other attribute is optional and backward-compatible — an output that declares only
`{name, type, required}` behaves exactly as before, and the engine derives sensible defaults for
anything omitted. Hosts (such as Axiom) use this metadata to render the runtime completion form.

| Field | Required | Meaning | Default when omitted |
|-------|----------|---------|----------------------|
| `name` | yes | context key the answer is stored under | — |
| `type` | no | semantic type: `string`/`number`/`boolean`/`object` | `string` |
| `required` | no | must be provided to complete | `false` |
| `label` | no | human-readable field label | `name` |
| `description` | no | help/hint text shown under the field | none |
| `widget` | no | rendering hint: `text`/`textarea`/`select` (string types only) | inferred from `type` |
| `defaultValue` | no | pre-filled value (Python attribute: `default_value`) | none |
| `options` | no | `List<OutputOption>` (`label`, `value`) — choices for `widget: select` | none |

**Default widget inference** (when `widget` is omitted): `string` → `text`, `number` → `number`,
`boolean` → `checkbox`, `object` → `textarea`. `widget` only meaningfully applies to `string`-typed
outputs, and `select` requires `options`. The values in `HumanTaskInfo.outputs` are fully resolved —
`label` and `widget` are populated with their defaults so the caller never has to re-derive them.

These attributes are authoring metadata only. As before, the engine does **not** validate submitted
human answers against the declared outputs — hosts remain responsible for validating submissions.

## Human Task Timeouts

When `HumanTaskInfo.timeout()` is non-null, the host stores and fires a timer for that node. When it fires,
call:

=== "Java"

    ```java
    WorkflowInstance next = engine.onHumanTaskTimeout(definition, instance, nodeId);
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/engine_usage.py:task-timeout"
    ```

The engine completes the parked task with an empty output, merges nothing into context, and follows the
node's timeout edge (`isTimeout: true`). The same rules as for [receive-event
timeouts](#receive-event-timeouts) apply: the call is a no-op when the task is no longer parked, a stale timer
matters only if the branch is parked at the node again, and a parked node without a timeout edge throws
`IllegalStateException` (Python: `WorkflowStateError`). Each call acts only on its own node type. A host
that closes the task in its inbox should do so when the timeout path is taken; a later `completeNode` for that
node is rejected unless a loop has parked the branch there again, in which case it completes the new visit.

## Getting Receive Event Info

=== "Java"

    ```java
    ReceiveEventInfo info = engine.getReceiveEventInfo(definition, instance);
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/event_correlation.py:info"
    ```

Returns `ReceiveEventInfo` for an eligible parked receiver, null otherwise. The record contains the fields
below (Python: `node_id`, `event_type`, `match_expressions`, ... as for human tasks), plus `lookback` and
`subscriptionKey`, described in [Event Correlation](event-correlation.md):

| Field | Type | Description |
|-------|------|-------------|
| `nodeId` | String | The receive-event node ID |
| `nodeName` | String | The receive-event node name |
| `eventType` | String | The event type this node is waiting for |
| `matchExpressions` | List<String> | Raw EL expressions used for event correlation |
| `outputMappings` | List<EventOutputMapping> | Optional expressions mapping the event into context |
| `timeout` | Duration | Configured timeout to schedule, or null when the node waits indefinitely. Python has its own `Duration` type with nanosecond precision |

Use `eventType` to index waiting instances and avoid checking unrelated instances when an event arrives.

## Receive-Event Timeouts

When `ReceiveEventInfo.timeout()` is non-null, the host stores and fires a timer for that node. When it
fires, call:

=== "Java"

    ```java
    WorkflowInstance next = engine.onReceiveEventTimeout(definition, instance, nodeId);
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/event_correlation.py:timeout"
    ```

The engine completes the parked node without merging any event output and follows the node's timeout
edge (`isTimeout: true`). Timers race with event delivery, so the call is a no-op (the same instance is
returned) when the instance is not `WAITING` or the node is not a currently parked receive-event branch,
for example because the event was already delivered. Inside loops only the current open activation can
time out; a stale timer from an earlier pass is a no-op unless the branch is parked at the node again,
so hosts should cancel or version their timers per activation. Calling it for a parked node that has no
timeout edge throws `IllegalStateException` (Python: `WorkflowStateError`).

## Getting Wait Info

=== "Java"

    ```java
    WaitInfo info = engine.getWaitInfo(definition, instance);
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/engine_usage.py:wait-info"
    ```

Returns `WaitInfo` for an eligible parked wait node, null otherwise. The record contains:

| Field | Type | Description |
|-------|------|-------------|
| `nodeId` | String | The wait node ID |
| `nodeName` | String | The wait node name |
| `duration` | Duration | The configured wait duration (parsed from ISO 8601) |

The host reads the duration, schedules a timer, and calls `completeNode` for that node when it expires.

## Action Chaining

After action completion, the engine evaluates edges and enters the next node. Another synchronous action
executes immediately; chaining continues until parking or termination. One start/completion call can
therefore execute several actions.

The shared call-local budget of 100 bounds transitions and recovery. Exhaustion fails the workflow with
a diagnostic `failureReason`; see [Error Handling](error-handling.md) for the separate action retry limit.

## Parallel Execution

When execution reaches a fork (a node whose outgoing edges are all unconditional), the engine activates
every branch. `advance` progresses all runnable branches; the instance stays `RUNNING` while any branch
can still make progress and `WAITING` when every remaining branch is parked on a human task, received
event, or wait node.

=== "Java"

    ```java
    WorkflowInstance instance = engine.startWorkflow(workflow, context);
    // After a fork, more than one branch may be active at once.
    List<ActiveBranch> active = instance.activeBranches();
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/engine_usage.py:parallel"
    ```

Key semantics:

- **AND-join (wait-for-all).** A join node fires once, only after every parallel branch has arrived.
  Arrivals accumulate in `joinArrivals` until the last one lands. Error recovery cannot bypass this:
  [transitions that would re-enter an unfinished region](error-handling.md#transition-targets-in-parallel-regions)
  are rejected.
- **Fail-fast.** If any branch fails and is not recovered by an error handler, the whole instance
  transitions to `FAILED`; sibling branches stop.
- **END cancels siblings.** An `end` node reached on any branch terminates the entire instance.
- **`currentNodeId` is `null`** during a multi-branch wait. It is a convenience cursor, not the complete
  execution state; terminal states may retain a final/failing cursor. Use `activeBranches` and status.

Resume a specific parked branch by node id — sibling branches keep waiting:

=== "Java"

    ```java
    // Complete one waiting human-task/event/wait branch, addressed by node id:
    WorkflowInstance next = engine.completeNode(workflow, instance, "notify-team", result);
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/engine_usage.py:parallel-complete"
    ```

`completeCurrentNode` remains available and delegates to `completeNode` for the single-branch case.
`getActionInfo`, `getHumanTaskInfo`, `getReceiveEventInfo`, `getWaitInfo`, and `matchesEvent` accept a
`nodeId` so concurrent waiting branches can be inspected independently.

## Immutability

Execution snapshots own acyclic JSON-like payloads: nested maps and lists are recursively read-only,
and Jackson trees are detached on ingress and read. Mutating an original input collection or a tree read
from the snapshot cannot change its JSON state. Already-owned collections may be shared internally.

In Python, nested JSON is held in read-only snapshots (`OwnedMap`, `OwnedList` in `apitomy_flow.snapshots`);
`thaw` converts one back to plain `dict`s and `list`s, and `dump_instance` and `instance_to_dict` produce
plain JSON.

Opaque Java objects (including non-JSON extension values) remain host-owned references and must stay
immutable. Cyclic object graphs are outside this contract. The same ownership applies to definitions,
history payloads, result values, and typed config adapters; it is not a general-purpose object freezer.

State-changing calls preserve the input snapshot. Terminal cancellation and some parked retry paths can
return the input object itself, so do not rely on fresh identity:

=== "Java"

    ```java
    WorkflowInstance waiting = engine.startWorkflow(definition, context);
    WorkflowInstance completed = engine.completeCurrentNode(definition, waiting, result);

    // 'waiting' is unchanged
    assert waiting.status() == InstanceStatus.WAITING;
    assert completed.status() == InstanceStatus.COMPLETED;
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/engine_usage.py:immutability"
    ```

## Threading

Engine calls and executor invocations are synchronous. A `PENDING` executor can arrange asynchronous work
outside the call; the engine starts no worker threads. Parallel branches share context and are driven in
deterministic queue order, not on separate threads. Hosts may call the engine concurrently for different
instances, but callbacks/providers must be safe for that usage. Serialize updates to the same instance to
avoid lost writes. Distinct output aliases avoid accidental last-write-wins collisions between branches.

See [executable examples](../developer-guide/documentation-checks.md) for pending actions, serialized
parallel resumes, input ownership, and error recovery checked against this implementation.
