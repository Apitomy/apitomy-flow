# Workflow Model

A workflow is a directed graph of **nodes** connected by **edges**. It defines process steps and the
conditions that determine routing.

## Workflow Definition

| Field | Type | Description |
|-------|------|-------------|
| `id` | String | Unique identifier |
| `name` | String | Display name |
| `description` | String | Optional description |
| `version` | Integer | Optional host-managed revision; instances are not automatically pinned to it |
| `nodes` | List | The nodes in the graph |
| `edges` | List | The edges connecting nodes |

Workflow definitions are JSON-serializable. The consuming application stores them however it chooses.

See [typed configuration and wire contract v1](typed-configuration.md) for the shared schema, per-node
TypeScript, Java and Python APIs, host extension fields, defaults, and source-compatibility guidance.

## Node Types

Every node has an `id`, `type`, `name`, and `config` (type-specific configuration). `position` (visual
coordinates) is optional and nullable; the browser can lay out definitions that omit it.
A missing or null `name` or `config` is accepted and read as an empty name or configuration.

### Start

Entry point for the workflow. One per workflow.

- **Config**: Defines expected inputs via an `inputs` array
- **Behavior**: Validates the initial context against the input schema, then transitions to the next node
- **Edges**: Supports multiple conditional outgoing edges evaluated against the initial context

```json
{
  "inputs": [
    { "name": "cveId", "type": "string", "required": true, "description": "CVE to triage" },
    { "name": "severity", "type": "string", "required": false }
  ]
}
```

### Action

Automated work delegated to a `NodeExecutor` provided by the host application.

- **Config**: Must include an `actionType` field matching a registered executor
- **Behavior**: Invokes the executor synchronously. COMPLETED output is checked/mapped into context;
  PENDING parks the action for host completion. FAILED enters error recovery.

```json
{
  "actionType": "analyze-cve",
  "param1": "value1"
}
```

### Human Task

Blocks until a human responds. The engine sets the instance to `WAITING` status.

- **Config**: The engine interprets six keys:
    - `title` (String, optional) — an EL expression computing the task title, e.g. the subject of the item
      in a task inbox. Join text and values with the EL string concatenation operator `+=`
      (e.g. `"'Review ' += context.cveId"`; note that `+` is numeric addition in EL). When the title is
      absent or blank, fails to evaluate, or yields `null`, the node name is used instead.
    - `description` (String) — instructions for the person completing the task
    - `body` (String, optional) — a markdown template for rich task content, with EL expressions embedded
      as `${...}` (e.g. `"## Review ${context.cveId}\n\nSeverity: **${context.severity}**"`). Each
      expression is evaluated separately: one that fails or yields `null` renders as an empty string and
      is logged. Write `\${` for a literal `${`. When the body is absent or blank, or cannot be parsed
      (e.g. an unterminated `${`), the description is used instead. The result is raw markdown and is
      **not escaped** — context values are inserted verbatim, so hosts must sanitize it when rendering.
    - `assignees` (List<String>, optional) — who should complete the task. Like string `inputs`, every entry
      is an EL expression: quote a literal name (`"'alice'"`) and leave other expressions bare
      (`"context.event.owner"`). An unquoted name such as `"alice"` is an unknown variable, not a literal.
      Results are converted to text; an entry that fails or yields `null`, an object or a list is dropped and
      logged. Absent or empty means the host default. The engine never interprets the values: mapping them to
      users or groups, claiming and reassignment are host concerns.
    - `inputs` (Map<String, Object>) — expression strings or JSON literals, resolved on entry and info reads
      (e.g. `{"Credit Score": "context.creditScore"}`)
    - `outputs` (List of `{name, type, required}`) — defines the form schema for task completion
    - `timeout` (String, optional) — how long to wait for an answer; see **Timeout** below

  The validator emits `MISSING_TASK_DESCRIPTION` and `MISSING_TASK_OUTPUTS` warnings when these are absent,
  an `INVALID_TASK_TITLE_EXPRESSION` warning when the title is not valid EL, an
  `INVALID_TASK_BODY_EXPRESSION` warning when the body has an invalid or unterminated `${...}` expression, and
  an `INVALID_TASK_ASSIGNEE_EXPRESSION` or `EMPTY_TASK_ASSIGNEE` warning for an assignee entry that is not
  valid EL or is blank. It does not check that assignees exist.
- **Behavior**: Completes when the host calls `completeNode` with the response (`completeCurrentNode` for
  one parked branch). The host validates the submitted form values.
- **Timeout** (optional): `timeout` is a positive ISO 8601 duration (e.g. `P2D`). As for receive-event nodes,
  a task with a timeout must have exactly one outgoing edge with `isTimeout: true` plus at least one normal
  edge. The host schedules a timer from `HumanTaskInfo.timeout()` and calls `onHumanTaskTimeout` when it
  fires; the engine then follows the timeout edge. See
  [Human Task Timeouts](engine-usage.md#human-task-timeouts).

### Receive Event

Blocks until a matching external event arrives.

- **Config**: `eventType` (required) and `match` expressions (optional) for event correlation
- **Behavior**: The host uses `matchesEvent` to correlate, then `completeNode` to deliver a matching event.
  Optional `outputs` (`contextKey` + EL `expression` over `event`) write selected event values into
  context; with no outputs, nothing from the event is written to context.
- **Timeout** (optional): `timeout` is a positive ISO 8601 duration (e.g. `PT1H`). A node with a timeout
  must have exactly one outgoing edge with `isTimeout: true` (like a BPMN boundary timer) plus at least one
  normal edge. The host schedules a timer from `ReceiveEventInfo.timeout()` and calls
  `onReceiveEventTimeout` when it fires; the engine then follows the timeout edge. See
  [Event Correlation](event-correlation.md#timeouts).

See [Event Correlation](event-correlation.md) for details.

### Wait

Blocks for a configured duration. The engine sets the instance to `WAITING` status.

- **Config**: `duration` (String) — ISO 8601, e.g. `PT30M`, `PT2H`, `P1D`.
  The validator emits `MISSING_WAIT_DURATION` if absent.
- **Behavior**: The host reads `getWaitInfo`, schedules a timer, then calls `completeNode` when it expires.

### End

Terminal state. One or more per workflow.

- **Config**: Pass-through — typically carries outcome metadata (e.g. `"outcome": "mitigated"`)
- **Behavior**: Sets the instance to `COMPLETED` status

## Edges

Edges connect nodes and control the flow of execution.

| Field | Type | Description |
|-------|------|-------------|
| `id` | String | Unique identifier |
| `source` | String | Source node ID |
| `target` | String | Target node ID |
| `condition` | String | EL expression (optional); see [Expressions](#expressions) |
| `priority` | int | Evaluation order — lower numbers first |
| `isDefault` | boolean | Fallback when no conditions match |
| `label` | String | Display label (optional) |
| `isTimeout` | boolean | Receive-event or human-task timeout edge (optional, default `false`); never chosen by normal routing |

### Conditional Routing

When a node completes, the engine evaluates its outgoing edges:

1. Edges are sorted by `priority` (ascending)
2. Each edge's `condition` is evaluated against the workflow context
3. The first edge whose condition returns `true` is followed
4. If no condition matches, the `default` edge is followed
5. If no edge matches and there is no default, the error handler is invoked

Condition expressions use `context` as the root variable.

#### Expressions

Conditions, inputs, titles, event matches and correlation keys are EL expressions. The Java engine, the Python
engine and the editor's browser simulator all accept the same subset of Jakarta EL: property and
index access, literals, and arithmetic, comparison, logical, ternary and `+=` (concatenation) operators, but
no lambdas, method calls, assignment or collection literals. Definitions route and
evaluate the same in every engine, although rendered text can differ (Java renders `7.0` where Python renders
`7`, and formats maps and lists differently); see [Expression dialect](python-engine.md#expression-dialect)
for the details. In every engine, reading a property or index of `null` or of a missing value yields `null`,
as does reading with a `null` index: with no `context.review`, `context.review.approved == true` is `false` and `context.review.approved != true`
is `true`. A number used to index an object finds the entry with the same text: `context.approvals[42]` reads
`{"approvals": {"42": true}}`. Text next to a number is read as a number, so `context.total > 100` works when
`total` is `"149.95"`; blank text is 0, and other text that is not a number is an error. `context.items.length` is the
number of elements of an array; write it with a dot, because `context.items['length']` is `null` in Python and the
simulator. In Java, a `BigDecimal` is compared by its value, so `100.00` equals `100` and `19.99` equals the literal
`19.99`, and arithmetic on a `BigDecimal` or `BigInteger` fails if a number has more than 2,000 digits before or after
the decimal point.
Examples:

```
context.result.status == 'affected'
context.score > 80
context.approved && context.reviewCount >= 2
```

##### Migrating Java definitions that use other EL syntax

**Breaking change for Java hosts.** Earlier versions of the Java engine evaluated every Jakarta EL expression,
so a definition could run on Java and fail in Python and the editor. The Java engine now accepts only the shared
subset. These no longer evaluate:

- method and function calls (`context.name.toUpperCase()`, `Math.max(1, 2)`), lambdas, list, set and map
  literals, assignment and `;` sequences;
- unquoted non-ASCII names; write `context['café']` instead of `context.café`;
- root names other than `context` and `event`;
- properties of Java objects other than maps, lists, arrays and Jackson trees. Such an object can still be
  passed through and compared. Store a map in the context if expressions need its fields;
- more than 50 levels of nested parentheses, ternaries, indexes or unary operators, or an expression tree
  deeper than 200, such as a chain of more than 200 operands.

Validate your definitions with the new version before deploying it: `WorkflowValidator` reports the `UNSUPPORTED_EXPRESSION_DIALECT`
warning for syntax outside the subset in the [locations it checks](validation.md#rule-coverage). Check action and
human-task inputs and receive-event `match` expressions with `new ConditionEvaluator().classify(expression)`.
At runtime such an expression fails like any other failing expression at the same place. To migrate, compute the
value in an action or in host code, store it in the context, and refer to it there:

```
context.name.toUpperCase() == 'ANN'    before
context.upperName == 'ANN'             after an action writes upperName
```

### Parallel Fork/Join

A node with **two or more outgoing edges that are all unconditional** (no `condition` and
`isDefault: false`) is a **fork**: completing it activates every outgoing branch, rather
than choosing one. This is the parallel counterpart to conditional routing, where exactly one edge is
taken.

```json
{ "id": "e-analyze", "source": "fetch-cve", "target": "analyze-impact", "priority": 0, "isDefault": false }
{ "id": "e-notify",  "source": "fetch-cve", "target": "notify-team",    "priority": 1, "isDefault": false }
```

The branches re-converge at a **join** — the first node reachable from every branch. A join behaves as
an **AND-join**: it waits for *all* incoming parallel branches to arrive before it fires, and it fires
exactly once. No special node type or config marks a join; it is identified statically from the graph
shape.

Fork/join regions must be well-formed:

- Every fork must have exactly one matching join (otherwise `FORK_WITHOUT_JOIN`).
- A parallel branch must not reach an `end` node before joining (otherwise
  `PARALLEL_BRANCH_REACHES_END`).
- A node's outgoing edges must be *all* unconditional (fork) or use conditions/a default (exclusive
  choice) — never a mix (otherwise `MIXED_FORK_EDGES`).

See [Validation](validation.md#parallel-structure-error) for the rules and
[the worked example](parallel-fork-join.md) for a complete fork/join workflow.

### Cycles

Edges can loop back to earlier nodes — this is intentional for retry/re-review patterns:

```
Human Task (approve plan)
  → [approved] Action (implement)
  → [rejected] Action (revise plan) → Human Task (approve plan)  // loop back
```

## Workflow Instance

A workflow instance is the execution's runtime state, held in a single JSON document. The host handles
persistence.

| Field | Type | Description |
|-------|------|-------------|
| `id` | String | Instance identifier (UUID by default) |
| `workflowId` | String | Reference to the workflow definition |
| `currentNodeId` | String \| null | Convenience cursor for one branch; null during parallel waits. Terminal snapshots may retain a final/failing cursor. |
| `activeBranches` | Array | Branch records `{ branchId, nodeId }`. Interpret activity together with status; failed/cancelled snapshots may retain records. A sequential run uses `root`. |
| `joinArrivals` | Object | For each pending join node, the incoming edge ids that have already arrived and are waiting for the rest. |
| `status` | Enum | `running`, `waiting`, `completed`, `failed`, `cancelled` |
| `context` | Map | Initial data plus mapped completed and partial pending outputs |
| `history` | List | Record of visited nodes with timestamps and edge info |
| `failureReason` | String | Why the instance failed (null if not failed) |
| `createdOn` | Instant | When the instance was created |
| `updatedOn` | Instant | When the instance was last modified |

At a parallel wait, `currentNodeId` is null; it is a convenience for the single-branch case, not a
substitute for status and branch records. Each `HistoryEntry` has an optional `branchId` tagging its visit;
a missing history branch ID denotes `root`. Entries also record, when the node is entered, the `input`
values it received (declared workflow inputs for a start node, resolved inputs for action and human-task
nodes) and, for human-task nodes, the computed task `title` and, when the node configures a `body`, the
rendered `body`, and, when it configures `assignees`, the resolved list; all are omitted when absent, so
viewers can show per-visit values even after later nodes change the context. Timestamps serialize as ISO 8601 strings
with nanosecond precision, so instances move between the Java and Python engines without loss. Java uses
Jackson 3 (built-in `java.time` support; no module registration); Python reads and writes instances with
`load_instance` / `dump_instance`. Old instances missing branch collections normalize to empty collections
in Java; that alone does not synthesize parked branches for safe resume. Hosts must migrate legacy runtime
state and retain the correct definition. See [current contracts](current-contracts.md).

### Status Lifecycle

```
          ┌─────────┐
          │ RUNNING  │ ← startWorkflow / completeNode
          └────┬─────┘
               │
    ┌──────────┼──────────┐
    ▼          ▼          ▼
┌────────┐ ┌──────┐ ┌───────────┐
│WAITING │ │ END  │ │  ERROR    │
│        │ │      │ │           │
└───┬────┘ └──┬───┘ └─────┬─────┘
    │         │           │
    │    ┌────▼───┐  ┌────▼───┐
    │    │COMPLETED│  │ FAILED │
    │    └────────┘  └────────┘
    │
    ▼
┌──────────┐
│CANCELLED │ ← cancelWorkflow
└──────────┘
```
