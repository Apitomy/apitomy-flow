[![Verify Build Workflow](https://github.com/Apitomy/apitomy-flow/actions/workflows/verify.yaml/badge.svg)](https://github.com/Apitomy/apitomy-flow/actions/workflows/verify.yaml?query=branch%3Amain)

# Apitomy Flow

Lightweight visual workflow engine for orchestrating long-running project lifecycles.
Designed as a standalone library that integrates into Apitomy products (starting with
[Axiom](https://github.com/Apitomy/apitomy-axiom)).

Each release publishes the Java engine to Maven Central, the Python engine to PyPI and the UI components to
npm, all under one version number (prereleases go to Maven Central only). These documents describe the source
on `main`; check the [releases](https://github.com/Apitomy/apitomy-flow/releases) for what a published version
contains and the [current-contract guide](docs/user-guide/current-contracts.md) for compatibility.

## What It Does

- Defines workflows as directed graphs with conditional edge routing
- Executes workflows through a stateless engine (state in, state out), in Java or Python
- Supports human-in-the-loop tasks and external event correlation
- Supports structured parallel fork/join and asynchronous actions that return `PENDING`
- Provides a visual drag-and-drop editor, routing simulator, instance viewer, and definition diff viewer
- Validates workflow definitions with [structural and semantic checks](docs/user-guide/validation.md)

## Architecture

Three components, side by side:

| Component | Path | Technology | Purpose |
|-----------|------|-----------|---------|
| **Engine** | `engine-java/` | Java 21 / Maven | Stateless workflow execution library |
| **Python Engine** | `engine-python/` | Python 3.12+ / uv | [Embeddable Python engine](docs/user-guide/python-engine.md) using the EL subset |
| **Visual Editor** | `ui/` | React 19 / TypeScript / Vite | Editor and viewer components |

The Java engine, Python engine and browser simulator are held to one shared behavioral contract, the
[conformance TCK](docs/developer-guide/conformance-tck.md) in `conformance/tck/v1/`.

The engine is a pure Java library with no framework dependencies (no Quarkus, CDI, JPA).
All dependencies (node executors, event listeners, error handler) are passed via constructor.
Workflow instance state is a single JSON document — the consuming application handles persistence.

The UI library exports `WorkflowEditor`, `WorkflowViewer`, and `WorkflowDiffViewer`.
It uses [@xyflow/react](https://reactflow.dev/) for the canvas and [PatternFly 6](https://www.patternfly.org/)
for UI chrome.

## Node Types

| Type | Purpose |
|------|---------|
| **Start** | Entry point with input schema. Supports conditional routing based on initial context. |
| **Action** | Automated work. Delegates to a `NodeExecutor` provided by the host application. |
| **Human Task** | Blocks until a human responds. Engine interprets `description`, `inputs` (label-to-expression map), and `outputs` (form schema) from config. |
| **Receive Event** | Blocks until a matching external event arrives. Supports EL-based correlation. |
| **Wait** | Blocks for a configured duration (ISO 8601). The consuming application schedules the wake-up. |
| **End** | Terminal state with outcome metadata. |

## Prerequisites

- Java 21+
- Maven 3.9+
- Node.js 22+
- [uv](https://docs.astral.sh/uv/) (Python 3.12+ for the Python engine and TCK tooling)

## Build

```bash
./build.sh
```

This builds the Java engine (Maven), the UI (npm + Vite) and the Python engine (uv), then runs the
conformance TCK across all three implementations.

To build components individually:

```bash
# Engine only
cd engine-java && ./mvnw clean install

# UI only
cd ui && npm ci && npm run lint && npm test && npm run build

# Python engine only (from the repository root)
uv sync --project engine-python --locked --extra document-tools
uv run --project engine-python pytest engine-python/tests
uv build --project engine-python
```

## Development

To run the visual editor dev app:

```bash
cd ui
npm ci
npm run dev
```

The dev server starts at **http://localhost:5173** with selectable editor, viewer, and diff scenarios.
Viewer scenarios have their own definitions/instances rather than previewing the current editor graph.

## Engine Usage

The Java engine is shown below. The Python engine has the same operations with snake_case names; install it
with `pip install apitomy-flow` and see its [README](engine-python/README.md) for a complete example.

```java
// Create executors for your action types
NodeExecutor analyzeExecutor = new NodeExecutor() {
    public String actionType() { return "analyze-cve"; }
    public NodeResult execute(NodeExecutionContext context) {
        // do work...
        return new NodeResult(NodeResultStatus.COMPLETED, Map.of("severity", "high"));
    }
};

// Build the engine
WorkflowEngine engine = new WorkflowEngine(
    NodeExecutorProvider.fromList(analyzeExecutor),  // node executor provider
    List.of(myEventListener),                        // event listeners
    myErrorHandler                                   // error handler (optional)
);

// Start a workflow
WorkflowInstance instance = engine.startWorkflow(workflowDefinition, Map.of("cveId", "CVE-2024-1234"));

// Complete a parked human task by node ID (also works with parallel waits)
instance = engine.completeNode(workflowDefinition, instance, "review",
    new NodeResult(NodeResultStatus.COMPLETED, Map.of("affected", true)));

// Check if an event matches a waiting instance
boolean matches = engine.matchesEvent(workflowDefinition, instance, "await-event", eventPayload);

// Cancel a workflow
instance = engine.cancelWorkflow(workflowDefinition, instance);
```

The sketch assumes the named parked nodes exist in your definition. See
[Engine Usage](docs/user-guide/engine-usage.md) for branch enumeration, pending actions, and host duties;
[executable examples](docs/developer-guide/documentation-checks.md) link to runnable fixtures and tests.

## Project Structure

```
engine-java/              Java workflow engine library
  src/main/java/io/apitomy/flow/
    model/               Workflow, WorkflowNode, WorkflowEdge, WorkflowInstance, HumanTaskInfo, ReceiveEventInfo
    engine/              WorkflowEngine, ConditionEvaluator, JsonNodeELResolver
    changeset/           ChangeSets, ContentRevision (AI-assisted editing support)
    spi/                 NodeExecutor, WorkflowEventListener, WorkflowErrorHandler
    validation/          WorkflowShape preflight and WorkflowValidator
engine-python/            Python engine (apitomy-flow), test-only TCK adapter, examples
conformance/tck/v1/      Shared TCK corpus: cases, schemas, profiles, deviations, migration map
tools/tck/               Independent TCK runner (flow_tck)
ui/                      React visual editor components
  src/
    components/          Editor, instance/diff viewers, custom nodes/edges, panels
    validation/          Shape normalization and semantic workflow validator
    types/               TypeScript types mirroring the Java model
```

## License

[Apache License 2.0](LICENSE)

## Links

- [GitHub Repository](https://github.com/Apitomy/apitomy-flow)
- [Documentation](docs/index.md)
- [Historical audit and current backlog](BACKLOG.md)
- [Apitomy Website](https://www.apitomy.io)
- [Apitomy Axiom](https://github.com/Apitomy/apitomy-axiom)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines on how to contribute to this project.
