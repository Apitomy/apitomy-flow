"""Typed Configuration guide example: read a node's configuration through its typed view.

The sections between ``--8<--`` markers are included in ``docs/user-guide/typed-configuration.md``; the test
suite runs this file (``tests/test_docs_examples.py``), so the published snippets stay correct.
"""

from apitomy_flow import NodeType, WorkflowNode

node = WorkflowNode(
    "analyze",
    NodeType.ACTION,
    "Analyze",
    {
        "actionType": "analyze-cve",
        "inputs": {"CVE ID": "context.cveId"},
        "outputs": [{"name": "severity", "required": True, "contextKey": "cveSeverity"}],
        "x-acme": {"owner": "security"},
    },
    None,
)

# --8<-- [start:views]
from apitomy_flow.config import ActionConfig  # noqa: E402

config = node.typed_config()
if isinstance(config, ActionConfig):
    executor_type = config.action_type()
    inputs = config.inputs()
    outputs = config.outputs()
    # --8<-- [end:views]
    assert executor_type == "analyze-cve" and dict(inputs) == {"CVE ID": "context.cveId"}
    assert outputs[0].type() == "string" and outputs[0].effective_context_key() == "cveSeverity"
    assert config.wire["x-acme"] == {"owner": "security"}
else:
    raise AssertionError(type(config))
