# Node Executors

The host implements the `NodeExecutor` SPI to handle action nodes. Each executor handles one action type.
In Python, subclass `NodeExecutor` and override both methods; names follow Python conventions
(`action_type()`, `node_config`).

## Interface

=== "Java"

    ```java
    public interface NodeExecutor {
        String actionType();
        NodeResult execute(NodeExecutionContext context);
    }
    ```

=== "Python"

    ```python
    class NodeExecutor:
        def action_type(self) -> str: ...
        def execute(self, context: NodeExecutionContext) -> NodeResult: ...
    ```

| Method | Description |
|--------|-------------|
| `actionType()` | The action type this executor handles (e.g. `"analyze-cve"`, `"create-pr"`). Matched against the `actionType` field in the action node's config. |
| `execute(context)` | Performs the work. Receives the node, workflow context, and node config. Returns a `NodeResult`. |

## Execution Context

=== "Java"

    ```java
    public record NodeExecutionContext(
        WorkflowNode node,                // the action node being executed
        Map<String, Object> inputs,      // resolved input values (label → value)
        Map<String, Object> nodeConfig   // the node's config map (includes actionType)
    ) {}
    ```

=== "Python"

    ```python
    @dataclass(frozen=True)
    class NodeExecutionContext:
        workflow: Workflow          # the workflow definition
        instance: WorkflowInstance  # the instance snapshot being advanced
        node: WorkflowNode          # the action node being executed
        inputs: OwnedMap            # resolved input values (label -> value)

        @property
        def node_config(self) -> OwnedMap: ...  # the node's config map (includes actionType)
    ```

`inputs` contains resolved input expressions and literal values. The executor receives only declared
inputs, not the full workflow context. The Python context also carries the `workflow` and the `instance`
snapshot; treat them as read-only. In Python, `inputs` is immutable: call `thaw(context.inputs)` for
plain `dict`s and `list`s that the executor can change.

## Result

=== "Java"

    ```java
    public record NodeResult(
        NodeResultStatus status,       // COMPLETED, FAILED, or PENDING
        Map<String, Object> output     // merged into workflow context on success
    ) {}
    ```

=== "Python"

    ```python
    class NodeResult:
        def __init__(self, status: NodeResultStatus, output: Mapping[str, object] | None = None): ...
        # status: COMPLETED, FAILED, or PENDING
        # output: merged into workflow context on success
    ```

On `COMPLETED`, required declared outputs must be present and non-null before merging into context.
On `FAILED`, the error handler is invoked (see [Error Handling](error-handling.md)).

This is a required-presence check, not full value/type validation. `contextKey` aliases apply after that
check. `PENDING` parks the action and can merge partial output; the host completes it later through
`completeNode`. See [pending actions](engine-usage.md#pending-actions) for the complete contract.

## Example

=== "Java"

    ```java
    public class AnalyzeCveExecutor implements NodeExecutor {

        @Override
        public String actionType() {
            return "analyze-cve";
        }

        @Override
        public NodeResult execute(NodeExecutionContext context) {
            String cveId = (String) context.inputs().get("CVE ID");

            // Perform analysis...
            String severity = analyzeCve(cveId);

            return new NodeResult(NodeResultStatus.COMPLETED,
                Map.of("severity", severity, "analyzed", true));
        }
    }
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/node_executors.py:example"
    ```

## Registration

Executors are provided to the `WorkflowEngine` via a `NodeExecutorProvider`:

=== "Java"

    ```java
    WorkflowEngine engine = new WorkflowEngine(
        NodeExecutorProvider.fromList(new AnalyzeCveExecutor(), new CreatePrExecutor()),
        List.of(),
        null
    );
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/node_executors.py:registration"
    ```

The provider's functional method is `getExecutor(String actionType)`. `fromList` snapshots registrations
and rejects null entries, blank/null action types, and duplicates. Implement the provider directly for
custom lookup. A missing/throwing provider enters structured recovery and fails by default.

In Python, `ExecutorProvider.from_list` applies the same checks, raising `TypeError` or `ValueError`. For
custom lookup, subclass `ExecutorProvider`:

```python
--8<-- "engine-python/examples/node_executors.py:custom-provider"
```

## Action Node Config

Action nodes must include an `actionType` field and should declare `inputs` and `outputs`:

```json
{
  "actionType": "analyze-cve",
  "inputs": {
    "CVE ID": "context.cveId",
    "Repository": "context.repository"
  },
  "outputs": [
    { "name": "severity", "type": "string", "required": true },
    { "name": "analyzed", "type": "boolean", "required": true }
  ]
}
```

- **`inputs`** — map of label to expression string or JSON literal. Strings resolve against context;
  non-string values remain literals. Use an EL quoted string such as `'hello'` for a constant string.
  The executor receives the resolved values as `context.inputs()` (Python: `context.inputs`).
- **`outputs`** — list of `{name, type, required}` with optional `contextKey`. Missing/null required
  outputs enter error recovery before any output is merged.

An absent `inputs` declaration produces a `MISSING_ACTION_INPUTS` warning; `outputs` is optional. The executor also
receives the full config map as `nodeConfig` (Python: `node_config`).
