# Building

## Prerequisites

- Java 21+
- Node.js 22+
- Maven is optional: `engine-java/mvnw` downloads the pinned Maven version on first use
- [uv](https://docs.astral.sh/uv/) (provisions Python 3.12+ for the Python engine and TCK tooling)

## Full Build

```bash
./build.sh
```

This builds and checks every component in sequence:

1. **Engine**: `./mvnw clean install` — compiles, runs tests, installs to local Maven repo
2. **UI**: `npm ci`, `npm run lint`, `npm run build` — installs the locked deps, lints, builds the library
3. **Python**: locked `uv sync`, ruff, mypy, pytest, and `uv build` (wheel and sdist)
4. **TCK**: corpus validation, strict inventory, adapter preparation, and a strict run of all three adapters

The script does not run Vitest or Playwright. Run those explicitly as shown below.

The script exits immediately on any failure (`set -euo pipefail`).

## Engine Only

```bash
cd engine-java
./mvnw clean install
```

Runs the JUnit 5 suite covering execution, validation, ownership, errors, and event correlation.

## UI Only

```bash
cd ui
npm ci
npm run lint       # ESLint with typescript-eslint + react-hooks
npm test           # Vitest pure-logic and shared conformance suites
npx tsc --noEmit    # Application/test source typecheck
npm run build      # TypeScript type checking + Vite library build
```

## Python Engine Only

From the repository root:

```bash
uv sync --project engine-python --locked --extra document-tools
uv run --project engine-python pytest engine-python/tests
uv run --project engine-python mypy engine-python/src engine-python/tck_adapter engine-python/examples
uv run --project engine-python ruff check engine-python
uv build --project engine-python      # wheel and sdist in engine-python/dist/
```

`engine-python/tests/test_installed_package.py` builds the wheel and sdist, installs each core-only into a clean
virtual environment outside the checkout, and runs a resume smoke test plus
`engine-python/examples/pending_approval.py`. `engine-python/tests/test_docs_examples.py` runs every example
used by the documentation.

The Python version always matches the Java engine: `X.Y.Z-SNAPSHOT` in `engine-java/pom.xml` is `X.Y.Z.dev0` in
`engine-python/pyproject.toml`. To change it by hand, run `uv version --project engine-python X.Y.Z.dev0`, which
also updates `uv.lock`. The release workflow sets both, and `python-publish.yaml` publishes the package when the
GitHub release is published; prereleases are not published to PyPI or npm (Maven Central publishing runs
for every release). Run that workflow manually with target `testpypi` to rehearse a publish.

## Conformance TCK

See [Conformance TCK](conformance-tck.md) for adapter preparation, `flow_tck` commands, and reports.

## UI Dev Server

```bash
cd ui
npm run dev
```

Starts the Vite dev server at **http://localhost:5173** with selectable sample scenarios:

- **Editor** — renders `WorkflowEditor` with drag-and-drop editing
- **Viewer** — renders `WorkflowViewer` with a sample workflow instance
- **Diff** — renders `WorkflowDiffViewer` with before/after definitions
- **AI Assisted Editor** — renders `WorkflowEditor` with a simulated assistant that proposes change sets

See [Documentation Checks](documentation-checks.md) for focused executable examples, strict MkDocs/link
checks, and the real-browser packed-consumer suite. Test counts come from runner output rather than this
guide.

## Project Structure

```
apitomy-flow/
  build.sh                     Full build script
  serve-docs.sh                Local MkDocs server
  engine-java/                 Java workflow engine
    pom.xml
    src/main/java/             Source code
    src/test/java/             JUnit 5 tests
  ui/                          React visual editor
    package.json
    vite.config.ts
    eslint.config.js
    src/                       Source code
    src/**/*.test.ts           Vitest tests, next to the code they test
    browser/                   Playwright browser tests and packed-consumer check
    tck/                       Browser TCK adapter
  engine-python/               Python engine (apitomy-flow)
    pyproject.toml, uv.lock
    src/apitomy_flow/          Source code
    tck_adapter/               Test-only TCK adapter (not packaged)
    tests/                     pytest tests
    examples/                  Executable examples verified in CI
  conformance/                 Shared JSON fixtures read by the Java and TypeScript tests
  conformance/tck/v1/          Shared TCK corpus, schemas, profiles, deviations
  tools/tck/                   Independent TCK runner (flow_tck)
  docs/                        MkDocs documentation
  .github/workflows/           CI/CD pipelines
```
