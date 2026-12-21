# Python Engine PyPI Publishing — Design

**Goal:** publish `engine-python` to PyPI as `apitomy-flow`, so Python applications can embed the engine with
`pip install apitomy-flow`.

## Decisions

- **Shared version.** Java, npm and Python release under one number from one `vX.Y.Z` tag. An independent
  `0.x` line was rejected: it needs its own tags and a compatibility table. The development version
  `X.Y.Z-SNAPSHOT` is not valid in Python and maps to `X.Y.Z.dev0`; a test enforces the mapping.
- **`uv version` sets the version**, because editing only `pyproject.toml` makes `uv.lock` stale and breaks
  `uv sync --locked`. `release.yaml` runs the Python checks before it commits and tags.
- **`python-publish.yaml` is a top-level workflow**, triggered by the GitHub release like npm, with a manual
  retry. PyPI trusted publishing does not support reusable workflows, so `release.yaml` cannot call it.
- **The tested files are the uploaded files.** One job builds and verifies; a separate job, the only one with
  `id-token: write`, uploads. No PyPI token is stored.
- **TestPyPI rehearsals** are manual runs that publish `X.Y.Z.dev<run number>` from the selected branch.
- **The sdist omits `tests/`**, which need the repository's conformance corpus.

## Maintainer setup

1. Create GitHub environments `pypi` and `testpypi`. If `pypi` restricts deployments, allow tags `v*` (releases)
   and branch `main` (manual retries).
2. On PyPI and on TestPyPI add a pending trusted publisher: project `apitomy-flow`, owner `Apitomy`, repository
   `apitomy-flow`, workflow `python-publish.yaml`, environment `pypi` or `testpypi` respectively. A pending
   publisher does not reserve the name.
3. Run **Python Publish Workflow** with target `testpypi`, and install the result in a clean environment.
4. Run the normal release. v4.0.0 and earlier tags do not contain the Python engine and cannot be published.

After the first release is live, remove the "not yet published" notes from the user documentation.
