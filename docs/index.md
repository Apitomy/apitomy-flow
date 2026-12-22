# Apitomy Flow

**Lightweight visual workflow engine for orchestrating long-running project lifecycles.**

Apitomy Flow is a standalone library designed to integrate into [Apitomy](https://www.apitomy.io/) products.
It provides a stateless workflow execution engine, in Java and in Python, and a visual drag-and-drop
editor (React) for defining and monitoring workflows.

## Key Features

- **Directed graph workflows** with 6 node types and conditional edge routing
- **Stateless engine** — takes state in, returns state out; no persistence opinions
- **Human-in-the-loop** tasks and external event correlation
- **Visual editor** with drag-and-drop node placement and real-time validation
- **Read-only viewer** for monitoring workflow instance progress
- **Shape and semantic validation** catches definition problems before execution
- **Parallel fork/join and pending actions** support multiple parked branches
- **Routing simulation and definition diff** support authoring and review

## Components

| Component | Package | Technology | Purpose |
|-----------|---------|-----------|---------|
| **Engine (Java)** | `io.apitomy:apitomy-flow-engine` (Maven) | Java 21, pure library | Workflow execution, validation, event correlation |
| **Engine (Python)** | `apitomy-flow` (PyPI) | Python 3.12+, no dependencies | The same engine for Python applications |
| **UI** | `@apitomy/flow-ui` (npm) | React 19, TypeScript | `WorkflowEditor`, `WorkflowViewer`, and `WorkflowDiffViewer` |

Both engines run the same workflow definitions and read and write the same instance JSON, so one engine can
resume an instance the other saved. Neither has framework dependencies. The Java engine supports full Jakarta
EL in expressions; the Python engine supports a subset (see [Python Engine](user-guide/python-engine.md)). The
visual editor is a React component library that consuming applications import and render. All three packages
are released together under one version number.

## Getting Started

Code examples show the Java and Python engines side by side; choose a tab once and every page follows it.
See [current contracts](user-guide/current-contracts.md) for compatibility.

- [Installation](getting-started/installation.md) — Maven, PyPI and npm packages
- [Quick Start](getting-started/quick-start.md) — Run your first workflow in minutes

## User Guide

- [Workflow Model](user-guide/workflow-model.md) — nodes, edges, and instances
- [Typed Configuration](user-guide/typed-configuration.md) — wire schema and source migration
- [Engine Usage](user-guide/engine-usage.md) — running and resuming workflows with `WorkflowEngine`
- [Python Engine](user-guide/python-engine.md) — Python names, expression subset, and Java interchange
- [Node Executors](user-guide/node-executors.md) — implementing action nodes
- [Error Handling](user-guide/error-handling.md) — fail / retry / transition strategies
- [Event Correlation](user-guide/event-correlation.md) — matching external events to waiting instances
- [Validation](user-guide/validation.md) — the validation rules reference
- [Visual Editor](user-guide/visual-editor.md) — the `WorkflowEditor` component
- [Workflow Viewer](user-guide/workflow-viewer.md) — the `WorkflowViewer` component
- [Workflow Diff Viewer](user-guide/workflow-diff.md) — compare definitions by ID
- [Parallel Fork/Join](user-guide/parallel-fork-join.md) — a worked fork/join workflow

## Developer Guide

- [Architecture](developer-guide/architecture.md) — engine and UI internals
- [Engine Errors](developer-guide/engine-errors.md) — structured diagnostics and host SPI
- [Indexed Architecture](developer-guide/indexed-architecture.md) — ownership and benchmark evidence
- [Documentation Checks](developer-guide/documentation-checks.md) — executable examples and browser checks
- [Building](developer-guide/building.md) — build from source and run the dev app
- [Contributing](developer-guide/contributing.md) — contribution workflow

## Links

- [GitHub Repository](https://github.com/Apitomy/apitomy-flow)
- [Apitomy Website](https://www.apitomy.io)
- [Apitomy Axiom](https://github.com/Apitomy/apitomy-axiom) — the first product integrating Flow
