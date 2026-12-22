# Contributing

See [CONTRIBUTING.md](https://github.com/Apitomy/apitomy-flow/blob/main/CONTRIBUTING.md) for the full contribution guide.

## Quick Reference

### Prerequisites

- Java 21+ (Maven comes with the `engine-java/mvnw` wrapper)
- Node.js 22+
- [uv](https://docs.astral.sh/uv/) (Python 3.12+ for the Python engine and TCK tooling)

### Build and Test

```bash
# Full build
./build.sh

# Engine tests
cd engine-java && ./mvnw test

# UI lint + tests
cd ui && npm run lint && npm test

# Python engine (from the repository root)
uv sync --project engine-python --locked --extra document-tools
uv run --project engine-python pytest engine-python/tests
uv run --project engine-python mypy engine-python/src engine-python/tck_adapter engine-python/examples
uv run --project engine-python ruff check engine-python
```

### Coding Standards

**Engine (Java):**

- Pure Java library — no framework dependencies
- Records for immutable data types
- All engine methods return new state (never mutate input)
- JUnit 5 for tests

**Engine (Python):**

- Python 3.12+; the runtime core has no third-party dependencies
- Frozen dataclasses and read-only snapshots for immutable data
- `mypy --strict` and `ruff`; pytest for tests
- Documentation examples live in `engine-python/examples/` and run in the test suite

**UI (React/TypeScript):**

- Named exports, `function` declarations
- TypeScript strict mode
- Plain CSS with PatternFly CSS variables
- ESLint with `typescript-eslint` + `react-hooks`
- Vitest for tests

### CI Checks

All PRs must pass:

- **Engine Build + Test** — `./mvnw clean install`
- **UI Lint + Build + Test** — `npm run lint`, `npm test`, `npx tsc --noEmit`, `npm run typecheck:tck`,
  `npm run build`
- **UI Browser + Packed Consumer** — `npm run test:browser` (Playwright, Chromium)
- **Python Lint + Type + Test + Package** — `ruff`, `mypy`, `pytest` and `uv build`, on Python 3.12 and 3.14
- **TCK Tooling + Corpus Gates** — `tools/tck` lint, typecheck and tests, `flow_tck validate`,
  `inventory --strict` and `legacy`
- **TCK Cross-Runtime** — a strict run of the Java, Python and browser adapters, plus instance interchange
  between Java and Python
