# Quick Start

This guide walks through creating a simple workflow, executing it with the engine, and displaying it in the visual editor.
Engine examples are shown for Java and Python; pick a tab to switch every example on the site.

## Define a Workflow

A workflow is a directed graph of nodes connected by edges. In Python, definitions are built from the same
JSON shape that the editor exports and that both engines read:

=== "Java"

    ```java
    Workflow workflow = new Workflow("my-workflow", "Review Process", null, null,
        List.of(
            new WorkflowNode("start", NodeType.START, "Start",
                Map.of("inputs", List.of(Map.of("name", "itemId", "type", "string", "required", true))),
                new Position(0, 100)),
            new WorkflowNode("review", NodeType.HUMAN_TASK, "Review Item",
                Map.of("description", "Please review this item"),
                new Position(250, 100)),
            new WorkflowNode("end-approved", NodeType.END, "Approved",
                Map.of("outcome", "approved"),
                new Position(500, 50)),
            new WorkflowNode("end-rejected", NodeType.END, "Rejected",
                Map.of("outcome", "rejected"),
                new Position(500, 150))
        ),
        List.of(
            new WorkflowEdge("e1", "start", "review", null, 0, false, null),
            new WorkflowEdge("e2", "review", "end-approved",
                "context.decision == 'approve'", 1, false, "Approved"),
            new WorkflowEdge("e3", "review", "end-rejected",
                null, 2, true, "Rejected")
        )
    );
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/quick_start.py:define"
    ```

Human task nodes can also define `inputs` (a map of label to EL expression, evaluated from the workflow context) and `outputs` (a form schema describing the fields a human should fill in). See [Workflow Model](../user-guide/workflow-model.md) for details.

## Start the Engine

=== "Java"

    ```java
    // Implement a NodeExecutor for each action type you use
    // (this example has no action nodes, so none needed)

    WorkflowEngine engine = new WorkflowEngine(
        NodeExecutorProvider.fromList(),  // no action executors
        List.of(),                        // no event listeners
        null                              // default error handler
    );

    // Start the workflow with initial context
    WorkflowInstance instance = engine.startWorkflow(workflow,
        Map.of("itemId", "ITEM-42"));

    // The instance is now WAITING at the "review" node
    System.out.println(instance.status());        // WAITING
    System.out.println(instance.currentNodeId()); // review
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/quick_start.py:start"
    ```

## Complete a Human Task

=== "Java"

    ```java
    // Simulate a human approving the item
    WorkflowInstance completed = engine.completeCurrentNode(workflow, instance,
        new NodeResult(NodeResultStatus.COMPLETED, Map.of("decision", "approve")));

    System.out.println(completed.status());        // COMPLETED
    System.out.println(completed.currentNodeId()); // end-approved
    ```

=== "Python"

    ```python
    --8<-- "engine-python/examples/quick_start.py:complete"
    ```

## Display in the Visual Editor

```tsx
import { useState } from 'react';
import { WorkflowEditor, WorkflowViewer } from '@apitomy/flow-ui';
import type { FlowTheme } from '@apitomy/flow-ui';

// Edit mode — drag-and-drop workflow builder
function MyEditor() {
  const [workflow, setWorkflow] = useState(myWorkflow);
  const theme: FlowTheme = 'light'; // or 'dark'

  return (
    <WorkflowEditor
      workflow={workflow}
      onChange={setWorkflow}
      theme={theme}
      onValidationChange={(problems) => {
        console.log('Validation:', problems);
      }}
    />
  );
}

// View mode — read-only instance visualization
function MyViewer() {
  return (
    <WorkflowViewer
      workflow={myWorkflow}
      instance={myInstance}
      theme="light"
    />
  );
}
```

## Next Steps

- [Workflow Model](../user-guide/workflow-model.md) — understand nodes, edges, and conditions
- [Engine Usage](../user-guide/engine-usage.md) — full API reference
- [Python Engine](../user-guide/python-engine.md) — Python names, expression subset, and Java interchange
- [Node Executors](../user-guide/node-executors.md) — implement automated action nodes
- [Visual Editor](../user-guide/visual-editor.md) — editor component props and features
