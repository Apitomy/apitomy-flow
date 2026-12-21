"""Installed-distribution smoke tests: the wheel and the sdist each work from a clean environment.

Each artifact is installed (core only, without the ``document-tools`` extra) into its own virtual environment
created outside the repository checkout and exercised from a working directory outside the checkout, so neither
the source tree, the TCK adapter, nor the optional ``rfc8785`` dependency can mask packaging errors.

When ``APITOMY_FLOW_DIST_DIR`` names a directory of already-built artifacts (as the publish workflow does), those
exact files are verified instead of a fresh build, so the uploaded artifacts are the tested artifacts.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1]
REPOSITORY = PROJECT.parent
EXAMPLE = PROJECT / "examples" / "pending_approval.py"

_PROBE = """
import importlib.metadata, importlib.util, json, sys
from pathlib import Path
import apitomy_flow
from apitomy_flow import WorkflowEngine, dump_instance, load_instance, workflow_from_dict, NodeResult, NodeResultStatus
from apitomy_flow import dump_workflow, load_workflow
package = Path(apitomy_flow.__file__).resolve().parent
meta = importlib.metadata.metadata("apitomy-flow")
dist = importlib.metadata.distribution("apitomy-flow")
wf = load_workflow(dump_workflow(workflow_from_dict({"id": "w", "name": "W",
    "nodes": [{"id": "s", "type": "start", "name": "S", "config": {}},
              {"id": "t", "type": "human-task", "name": "T", "config": {}},
              {"id": "e", "type": "end", "name": "E", "config": {}}],
    "edges": [{"id": "st", "source": "s", "target": "t", "priority": 0, "isDefault": False},
              {"id": "te", "source": "t", "target": "e", "priority": 0, "isDefault": False}]})))
engine = WorkflowEngine()
parked = engine.start_workflow(wf, {"n": 1}, "i-1")
resumed = engine.complete_current_node(wf, load_instance(dump_instance(parked)),
                                       NodeResult(NodeResultStatus.COMPLETED, {"ok": True}))
print(json.dumps({
    "package": str(package),
    "pyTyped": (package / "py.typed").is_file(),
    "license": meta.get("License-Expression") or meta.get("License"),
    "licenseFiles": sorted(str(f) for f in (dist.files or []) if "LICENSE" in str(f)),
    "requires": dist.requires or [],
    "rfc8785": importlib.util.find_spec("rfc8785") is not None,
    "tckAdapter": importlib.util.find_spec("tck_adapter") is not None,
    "statuses": [parked.status.value, resumed.status.value],
    "context": dict(resumed.context or {}),
}))
"""


def _run(command: list[str], cwd: Path) -> str:
    completed = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    assert completed.returncode == 0, f"{command} failed:\n{completed.stdout}\n{completed.stderr}"
    return completed.stdout


@pytest.fixture(scope="module")
def workspace() -> Iterator[Path]:
    """A temporary directory outside the checkout holding the artifacts under test.

    Artifacts come from ``APITOMY_FLOW_DIST_DIR`` when set (copied verbatim), otherwise from a fresh build.
    """
    root = Path(tempfile.mkdtemp(prefix="apitomy-flow-dist-")).resolve()
    assert not root.is_relative_to(REPOSITORY)
    prebuilt = os.environ.get("APITOMY_FLOW_DIST_DIR")
    if prebuilt:
        source = Path(prebuilt).resolve()
        (root / "dist").mkdir()
        for artifact in [*source.glob("apitomy_flow-*.whl"), *source.glob("apitomy_flow-*.tar.gz")]:
            shutil.copy2(artifact, root / "dist" / artifact.name)
    else:
        uv = shutil.which("uv")
        assert uv is not None, "uv is required to build and install the distribution"
        _run([uv, "build", "--project", str(PROJECT), "--out-dir", str(root / "dist")], REPOSITORY)
    yield root
    shutil.rmtree(root, ignore_errors=True)


def _install(workspace: Path, pattern: str) -> Path:
    """Install the single artifact matching ``pattern`` into a new venv; return its interpreter."""
    uv = shutil.which("uv")
    assert uv is not None
    [artifact] = sorted((workspace / "dist").glob(pattern))
    venv = workspace / f"venv-{artifact.suffix.lstrip('.')}"
    interpreter = f"{sys.version_info.major}.{sys.version_info.minor}"
    _run([uv, "venv", "--python", interpreter, str(venv)], workspace)
    python = venv / "bin" / "python"
    _run([uv, "pip", "install", "--python", str(python), str(artifact)], workspace)
    return python


@pytest.mark.parametrize("pattern", ["apitomy_flow-*.whl", "apitomy_flow-*.tar.gz"])
def test_installed_artifact_works_outside_the_checkout(workspace: Path, pattern: str) -> None:
    python = _install(workspace, pattern)
    probe = json.loads(_run([str(python), "-I", "-c", _PROBE], workspace))

    package = Path(probe["package"])
    assert package.is_relative_to(python.parent.parent), package
    assert not package.is_relative_to(REPOSITORY), package
    assert probe["pyTyped"] is True
    assert probe["license"] == "Apache-2.0"
    assert any(name.endswith("LICENSE") for name in probe["licenseFiles"]), probe["licenseFiles"]
    assert [r.replace("'", '"') for r in probe["requires"]] == ['rfc8785>=0.1.4; extra == "document-tools"']
    assert probe["rfc8785"] is False
    assert probe["tckAdapter"] is False
    assert probe["statuses"] == ["waiting", "completed"]
    assert probe["context"] == {"n": 1, "ok": True}

    shutil.copy(EXAMPLE, workspace / "pending_approval.py")
    example = json.loads(_run([str(python), "-I", "pending_approval.py"], workspace))
    assert example == {
        "context": {"amount": 250, "approved": True, "risk": "high"},
        "status": "completed",
        "taskTitle": "Approve expense of 250",
    }


def test_sdist_contains_the_sources_needed_to_rebuild(workspace: Path) -> None:
    import tarfile

    [sdist] = sorted((workspace / "dist").glob("apitomy_flow-*.tar.gz"))
    with tarfile.open(sdist) as archive:
        names = {name.split("/", 1)[1] for name in archive.getnames() if "/" in name}
    assert {"pyproject.toml", "README.md", "LICENSE", "src/apitomy_flow/py.typed"} <= names
    # The tests need the conformance corpus, which lives outside the distribution.
    assert not any(name.startswith(("tck_adapter/", ".tck/", "tests/")) for name in names)
