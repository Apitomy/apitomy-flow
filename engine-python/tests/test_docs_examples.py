"""The Python examples included in the documentation run, and every snippet the docs reference exists.

Docs include sections of ``engine-python/examples/*.py`` with ``--8<-- "path:section"``. MkDocs fails on a
missing file but not on a missing section, so section references are checked here.
"""

import re
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
REPOSITORY = PROJECT.parent
EXAMPLES = sorted((PROJECT / "examples").glob("*.py"))
REFERENCE = re.compile(r'--8<-- "(engine-python/examples/[^":]+\.py)(?::([\w-]+))?"')


@pytest.mark.parametrize("example", EXAMPLES, ids=[path.stem for path in EXAMPLES])
def test_example_runs(example: Path, tmp_path: Path) -> None:
    completed = subprocess.run([sys.executable, "-I", str(example)], cwd=tmp_path, capture_output=True, text=True)
    assert completed.returncode == 0, completed.stderr


def _references() -> list[tuple[Path, str, str | None]]:
    found = []
    for page in sorted((REPOSITORY / "docs").rglob("*.md")):
        for path, section in REFERENCE.findall(page.read_text()):
            found.append((page.relative_to(REPOSITORY), path, section or None))
    return found


def test_docs_include_python_examples() -> None:
    assert len(_references()) >= 10


@pytest.mark.parametrize("page,path,section", _references())
def test_snippet_reference_resolves(page: Path, path: str, section: str | None) -> None:
    source = (REPOSITORY / path).read_text()
    if section is not None:
        assert f"# --8<-- [start:{section}]" in source, f"{page}: no section {section!r} in {path}"
        assert f"# --8<-- [end:{section}]" in source, f"{page}: section {section!r} in {path} is not closed"
