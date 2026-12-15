# apitomy-flow (Python)

Embeddable Python engine for Apitomy Flow workflow definitions. The runtime core has no third-party
dependencies and requires Python 3.12 or newer. The optional `document-tools` extra adds RFC 8785
canonicalization through `rfc8785`.

Development uses `uv`:

```bash
uv run --project engine-python pytest engine-python/tests
uv run --project engine-python mypy engine-python/src
uv run --project engine-python ruff check engine-python
```
