"""The engine core and TCK adapter work when the optional ``rfc8785`` dependency is unavailable."""

import subprocess
import sys
from pathlib import Path

_SCRIPT = """
import io, json, sys
sys.modules["rfc8785"] = None  # simulate the extra not being installed
import apitomy_flow
from apitomy_flow import WorkflowEngine, workflow_from_dict
wf = workflow_from_dict({"id": "w", "name": "W",
    "nodes": [{"id": "s", "type": "start", "name": "S", "config": {}},
              {"id": "e", "type": "end", "name": "E", "config": {}}],
    "edges": [{"id": "se", "source": "s", "target": "e", "priority": 0, "isDefault": False}]})
print(WorkflowEngine().start_workflow(wf, {}, "i-1").status.value)
try:
    import apitomy_flow.document_tools
    print("document-tools imported")
except ImportError as error:
    print("ImportError", error.name)
from tck_adapter import protocol
print("document-tools-v1" in protocol.CAPABILITIES)
"""


def test_core_and_adapter_without_rfc8785() -> None:
    root = Path(__file__).resolve().parents[1]
    completed = subprocess.run(
        [sys.executable, "-c", _SCRIPT],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
        env={"PYTHONPATH": f"{root / 'src'}:{root}", "PATH": ""},
    )
    assert completed.stdout.split("\n")[:3] == ["completed", "ImportError rfc8785", "False"]
