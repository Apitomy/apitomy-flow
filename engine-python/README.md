# apitomy-flow

Embeddable Python engine for [Apitomy Flow](https://github.com/Apitomy/apitomy-flow) workflow definitions:
directed graphs with conditional routing, human tasks, external events, waits, and parallel fork/join.

The engine is stateless and synchronous: state in, updated state out. Your application supplies the action
executors, stores workflow instances as JSON, and schedules timers. Instance JSON is interchangeable with the
Apitomy Flow Java engine.

## Installation

Requires Python 3.12 or newer. The core has no third-party dependencies.

```bash
pip install apitomy-flow
pip install "apitomy-flow[document-tools]"  # adds RFC 8785 content revisions and change sets
```

## Example

Run an action, park on a human task, persist the instance, then resume it:

```python
from apitomy_flow import (
    ExecutorProvider,
    NodeExecutor,
    NodeResult,
    NodeResultStatus,
    WorkflowEngine,
    dump_instance,
    load_instance,
    workflow_from_dict,
)

workflow = workflow_from_dict({
    "id": "expense",
    "name": "Expense approval",
    "nodes": [
        {"id": "start", "type": "start", "name": "Start", "config": {}},
        {"id": "score", "type": "action", "name": "Score risk",
         "config": {"actionType": "score-risk", "inputs": {"amount": "context.amount"}}},
        {"id": "approve", "type": "human-task", "name": "Approve",
         "config": {"title": "'Approve expense of ' += context.amount"}},
        {"id": "end", "type": "end", "name": "End", "config": {}},
    ],
    "edges": [
        {"id": "e1", "source": "start", "target": "score", "priority": 0, "isDefault": False},
        {"id": "e2", "source": "score", "target": "approve", "priority": 0, "isDefault": False},
        {"id": "e3", "source": "approve", "target": "end", "priority": 0, "isDefault": False},
    ],
})


class ScoreRisk(NodeExecutor):
    def action_type(self):
        return "score-risk"

    def execute(self, context):
        risk = "high" if context.inputs["amount"] > 100 else "low"
        return NodeResult(NodeResultStatus.COMPLETED, {"risk": risk})


engine = WorkflowEngine(ExecutorProvider.from_list([ScoreRisk()]))
instance = engine.start_workflow(workflow, {"amount": 250}, "expense-1")
print(engine.get_human_task_info(workflow, instance).title)  # Approve expense of 250

stored = dump_instance(instance)  # a JSON string: save it anywhere

instance = engine.complete_node(
    workflow, load_instance(stored), "approve", NodeResult(NodeResultStatus.COMPLETED, {"approved": True})
)
print(instance.status.value)  # completed
```

## Expression support

Conditions, inputs and titles use a subset of Jakarta EL: property access, literals, and arithmetic,
comparison, logical and `+=` (concatenation) operators. Lambdas, method calls, assignment and collection
literals are not supported; definitions that need full Jakarta EL must run on the Java engine.

## Documentation

- [Python engine guide](https://github.com/Apitomy/apitomy-flow/blob/main/docs/user-guide/python-engine.md):
  executors, persistence, events, error handling and Java interchange
- [Apitomy Flow documentation](https://www.apitomy.io/projects/flow/docs/)
- [Building and contributing](https://github.com/Apitomy/apitomy-flow/blob/main/docs/developer-guide/building.md)

Released under the [Apache License 2.0](https://github.com/Apitomy/apitomy-flow/blob/main/LICENSE).
