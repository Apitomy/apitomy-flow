"""Content revisions identical to Java ``ContentRevision`` and the browser ``computeContentRevision``.

``"sha256:" + hex(SHA-256(UTF-8(RFC 8785 JCS(strip_layout(document)))))``.
"""

import copy
import hashlib
from collections.abc import Mapping

import rfc8785

from apitomy_flow.snapshots import JsonValue, OwnedList

_MAX_SAFE_INTEGER = 2**53 - 1


def strip_layout(document: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    """Return a deep copy of ``document`` with ``position`` removed from every node; the input is untouched."""
    if not isinstance(document, Mapping):
        raise TypeError("workflow must be a JSON object")
    stripped: dict[str, JsonValue] = copy.deepcopy(dict(document))
    nodes = stripped.get("nodes")
    if isinstance(nodes, list | OwnedList):
        stripped["nodes"] = [
            {key: value for key, value in node.items() if key != "position"} if isinstance(node, Mapping) else node
            for node in nodes
        ]
    return stripped


def content_revision(document: Mapping[str, JsonValue]) -> str:
    """Compute the content revision of a raw workflow JSON document.

    Integers outside the IEEE-754 safe range are hashed as the nearest double, as the Java and browser
    implementations do; integers beyond the double range raise :class:`ValueError`.
    """
    canonical = rfc8785.dumps(_as_jcs_numbers(strip_layout(document)))
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def _as_jcs_numbers(value: JsonValue) -> JsonValue:
    if isinstance(value, bool) or value is None or isinstance(value, str | float):
        return value
    if isinstance(value, int):
        if abs(value) <= _MAX_SAFE_INTEGER:
            return value
        try:
            return float(value)
        except OverflowError as error:
            raise ValueError(f"integer {value} is outside the IEEE-754 double range") from error
    if isinstance(value, list | OwnedList):
        return [_as_jcs_numbers(item) for item in value]
    return {key: _as_jcs_numbers(item) for key, item in value.items()}
