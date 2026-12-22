# Contributing to Apitomy Flow

Thank you for your interest in contributing to Apitomy Flow! We welcome contributions from the community.

## Ways to Contribute

- **Bug Reports**: Found a bug? Please open an issue with details about the problem and how to reproduce it.
- **Feature Requests**: Have an idea for a new feature? Open an issue to discuss it with the maintainers.
- **Code Contributions**: Submit pull requests for bug fixes or new features.
- **Documentation**: Help improve documentation, examples, or tutorials.
- **Testing**: Help test new features or bug fixes.

## Getting Started

1. **Fork the repository** on GitHub
2. **Clone your fork** locally
3. **Create a branch** for your changes: `git checkout -b feature/my-feature`
4. **Make your changes** following our coding standards
5. **Test your changes** thoroughly
6. **Commit your changes** with clear, descriptive commit messages
7. **Push to your fork** and submit a pull request

## Development Setup

See the [README](README.md) for prerequisites and setup instructions.

### Building and Testing

```bash
# Build everything
./build.sh

# Engine only
cd engine-java && ./mvnw clean install

# UI only
cd ui && npm ci && npm run lint && npm test && npm run build

# UI dev server
cd ui && npm run dev

# Python engine (from the repository root)
uv sync --project engine-python --locked --extra document-tools
uv run --project engine-python pytest engine-python/tests
uv run --project engine-python mypy engine-python/src engine-python/tck_adapter engine-python/examples
uv run --project engine-python ruff check engine-python
```

Publishing credentials are never needed to build or test. See
[Conformance TCK](docs/developer-guide/conformance-tck.md) for preparing the adapters.

## Coding Standards

### Engine (Java)

- Java 21, pure library (no framework dependencies)
- Follow existing code patterns (records, immutable state)
- Run `./mvnw test` before committing

### UI (React/TypeScript)

- React 19, TypeScript 6 with strict mode
- Named exports, `function` declarations (not arrow-const)
- Plain CSS with PatternFly CSS variables
- Run `npm run lint` and `npm test` before committing

### Python engine

- Python 3.12+, managed with `uv`; commit `uv.lock` changes. The runtime core has no third-party dependencies.
- Public APIs have docstrings and explicit type annotations; methods use snake_case, local variables
  camelCase.
- Run `ruff check`, `mypy` and `pytest` (commands above) before committing.
- Python code samples in the documentation are included from `engine-python/examples/` and run by the tests;
  change the example file, not the page (see the documentation checks guide).

### Engine behavior and the shared conformance kit (TCK)

The Java engine, the Python engine and the browser simulation share one behavioral contract: the TCK corpus in
`conformance/tck/v1` (see its [README](conformance/tck/v1/README.md)). When you add or change engine behavior:

- **Add or update a TCK case** for every JSON-observable outcome (routing, context, history, validation
  problems, errors, callbacks, wire). Author it through the builders in `tools/tck/scripts/runtime_cases/`
  and write the expected values from the intended behavior and the source, never by copying whatever an
  implementation currently returns. Never edit an existing expected value to make an implementation pass.
- **Keep native tests only where a language mechanism needs them**: object identity and ownership, typed
  API construction, caches, concurrency, UI presentation and editor behavior. A test that mixes both is
  split: the JSON-observable part becomes a TCK case, the residual stays native.
- **Record the test in `conformance/tck/v1/migration-map.json`** as `shared` (with case IDs) or `native`
  (with a reason); `flow-tck inventory --strict` fails on new tests without a record.
- **Name every intentional difference** between implementations as a per-case deviation in
  `deviations.json` (kind `intentional` or `tracked-defect`), with sources. Never exempt a whole profile.

Run the kit against all implementations before opening a pull request:

```bash
uv run --project tools/tck pytest tools/tck/tests
uv run --project tools/tck python -m flow_tck inventory --strict
uv run --project tools/tck python -m flow_tck run --adapter java --adapter python --adapter browser --strict
```

## Pull Request Process

1. **Ensure all CI checks pass** (engine build + test, UI lint + build + test, UI browser tests, Python
   lint + type + test, and the TCK)
2. **Keep PRs focused** on a single feature or bug fix
3. **Include a clear description** of what the PR does and why
4. **Reference related issues** in your PR description (e.g., "Fixes #123")
5. **Be responsive** to review feedback and questions

## Commit Message Format

We use conventional commit messages:

- `feat: add new feature`
- `fix: resolve bug in X`
- `docs: update documentation`
- `refactor: restructure code without changing behavior`
- `test: add or update tests`
- `chore: update dependencies or tooling`

Scope is optional but encouraged for clarity: `feat(ui): add node palette`, `fix(engine): handle retry loop`.

## Reporting Bugs

When reporting bugs, please include:

- A clear, descriptive title
- Steps to reproduce the issue
- Expected behavior vs. actual behavior
- Your environment (Java version, Node.js version, OS)
- Relevant logs or error messages

## License

By contributing to Apitomy Flow, you agree that your contributions will be licensed under the Apache License 2.0.

---

Thank you for contributing to Apitomy Flow!
