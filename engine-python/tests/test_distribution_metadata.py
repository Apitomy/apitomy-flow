"""Release metadata: the shared version, the PyPI page metadata, and the README example."""

import re
import tomllib
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest
from packaging.version import Version

PROJECT = Path(__file__).resolve().parents[1]
REPOSITORY = PROJECT.parent
README = PROJECT / "README.md"


def test_version_matches_the_java_engine() -> None:
    """All artifacts share one version; Java's ``-SNAPSHOT`` corresponds to Python's ``.dev0``."""
    pom = ElementTree.parse(REPOSITORY / "engine-java" / "pom.xml")
    java = pom.findtext("{http://maven.apache.org/POM/4.0.0}version")
    assert java is not None
    python = tomllib.loads((PROJECT / "pyproject.toml").read_text())["project"]["version"]
    assert Version(python) == Version(java.replace("-SNAPSHOT", ".dev0"))


def test_project_page_metadata_is_present() -> None:
    project = tomllib.loads((PROJECT / "pyproject.toml").read_text())["project"]
    assert {"Homepage", "Documentation", "Repository", "Issues"} <= project["urls"].keys()
    assert "Typing :: Typed" in project["classifiers"]
    assert project["keywords"]


def test_readme_links_are_absolute() -> None:
    """PyPI renders the README outside the repository, so relative links would break."""
    targets = re.findall(r"\]\(([^)]+)\)", README.read_text())
    assert targets
    assert all(target.startswith("https://") for target in targets), targets


def test_readme_example_runs(capsys: pytest.CaptureFixture[str]) -> None:
    [example] = re.findall(r"```python\n(.*?)```", README.read_text(), re.DOTALL)
    exec(compile(example, str(README), "exec"), {"__name__": "readme_example"})
    assert capsys.readouterr().out == "Approve expense of 250\ncompleted\n"
