# Installation

## Engine (Java)

Add the engine dependency to your Maven project:

```xml
<dependency>
    <groupId>io.apitomy</groupId>
    <artifactId>apitomy-flow-engine</artifactId>
    <version>${apitomy-flow.version}</version>
</dependency>
```

Set `apitomy-flow.version` to your selected release. The Java engine, the Python engine and the UI share one
version number per release. See [current contracts](../user-guide/current-contracts.md) for compatibility.

### Requirements

- Java 21+
- No additional framework dependencies required

The engine is a pure Java library. It works in any Java application — Quarkus, Spring, standalone,
or otherwise.

## Engine (Python)

The Python engine runs the same workflow definitions and instance JSON with the browser-compatible EL subset:

```bash
pip install apitomy-flow                    # runtime core, no third-party dependencies
pip install "apitomy-flow[document-tools]"  # optional RFC 8785 revisions and change sets
uv add apitomy-flow                         # or add it to a uv-managed project
```

The import package is `apitomy_flow`.

Requires Python 3.12+. The package is published to [PyPI](https://pypi.org/project/apitomy-flow/) from 4.0.1
on, with the same version number as the Java engine and the UI. See [Python
Engine](../user-guide/python-engine.md).

## Visual Editor (React)

Install the UI component library:

```bash
npm install @apitomy/flow-ui
```

### Peer Dependencies

The visual editor requires:

- React 19+
- React DOM 19+
- [@xyflow/react](https://reactflow.dev/) 13+
- [@patternfly/react-core](https://www.patternfly.org/) 6+
- [@patternfly/react-icons](https://www.patternfly.org/) 6+
- `@patternfly/patternfly` 6+

Import the required CSS in your application entry point:

```typescript
import '@patternfly/patternfly/patternfly.css';
import '@xyflow/react/dist/style.css';
import '@apitomy/flow-ui/style.css';
```

## Building from Source

```bash
git clone git@github.com:Apitomy/apitomy-flow.git
cd apitomy-flow
./build.sh
```

This builds the Java engine (`engine-java/`), the UI (`ui/`) and the Python engine (`engine-python/`), then runs the
conformance TCK. See
[Building](../developer-guide/building.md) for details.
