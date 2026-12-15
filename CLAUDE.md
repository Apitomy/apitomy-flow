# Apitomy Flow

`@apitomy/flow-ui` — an embeddable React component library for authoring (`WorkflowEditor`) and
visualizing (`WorkflowViewer`) Apitomy workflow definitions. The library source lives under `ui/`.

## Tech Stack

- TypeScript + React 19
- `@xyflow/react` (React Flow v13) for the node/edge canvas
- Vite for the dev app and library build
- vitest for tests (no `@testing-library/react` / jsdom — testable logic is kept pure)

## Build & Test

All commands run from the `ui/` directory:

- Dev app: `npm run dev` (served at <http://localhost:5173/>)
- Tests: `npm test` (`vitest run`) or `npx vitest run <path>` for a single file
- Typecheck: `npx tsc --noEmit`
- Lint: `npm run lint`
- Build: `npm run build`

### Python engine and conformance TCK

Run from the repository root (requires `uv`):

- Python sync: `uv sync --project engine-python --locked --extra document-tools`
- Python tests: `uv run --project engine-python pytest engine-python/tests`
- Python typecheck: `uv run --project engine-python mypy engine-python/src engine-python/tck_adapter engine-python/examples`
- Python lint: `uv run --project engine-python ruff check engine-python`
- Python package: `uv build --project engine-python`
- TCK tooling: `uv run --project tools/tck pytest tools/tck/tests` and
  `uv run --project tools/tck mypy tools/tck/src`
- TCK gates: `uv run --project tools/tck python -m flow_tck validate` and `... inventory --strict`
- TCK run (after `engine-java/tck-adapter.sh --prepare`, `npm run build:tck` in `ui/`, and copying
  `tools/tck/adapters.local.json.example` to `.tck/adapters.json`):
  `uv run --project tools/tck python -m flow_tck run --adapter java --adapter python --adapter browser --strict`

## Testing Expectations For AI Agents

AI agents MUST run the relevant tests and typecheck to validate their work before considering a task
complete. When you add or change behavior, run `npx vitest run` for the affected tests and
`npx tsc --noEmit` to confirm the change compiles. For Python or TCK changes, run the matching pytest,
mypy and ruff commands above. Do not report work as done on unverified code.
