#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "=== Building Apitomy Flow ==="
echo ""

echo "--- Engine (Java) ---"
cd "$SCRIPT_DIR/engine-java"
./mvnw -B -q clean install
echo "Engine build complete."
echo ""

echo "--- UI (React) ---"
cd "$SCRIPT_DIR/ui"
npm ci --silent
npm run lint
npm run build
echo "UI build complete."
echo ""

echo "--- Python engine ---"
cd "$SCRIPT_DIR"
uv sync --project engine-python --locked --extra document-tools
uv run --project engine-python ruff check engine-python
uv run --project engine-python mypy engine-python/src engine-python/tck_adapter engine-python/examples
uv run --project engine-python pytest -q engine-python/tests
uv build --project engine-python
echo "Python build complete."
echo ""

echo "--- Conformance TCK ---"
uv sync --project tools/tck --locked
uv run --project tools/tck python -m flow_tck validate
uv run --project tools/tck python -m flow_tck inventory --strict
"$SCRIPT_DIR/engine-java/tck-adapter.sh" --prepare
(cd "$SCRIPT_DIR/ui" && npm run build:tck)
if [[ ! -f "$SCRIPT_DIR/.tck/adapters.json" ]]; then
    mkdir -p "$SCRIPT_DIR/.tck"
    cp "$SCRIPT_DIR/tools/tck/adapters.local.json.example" "$SCRIPT_DIR/.tck/adapters.json"
fi
uv run --project tools/tck python -m flow_tck run --strict --report-dir .tck/build
echo "TCK complete."
echo ""

echo "=== Build successful ==="
