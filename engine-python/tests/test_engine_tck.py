"""In-process run of the shared runtime cases through the TCK adapter session.

Each applicable case's program executes in a fresh :class:`tck_adapter.session.Session` (the same code the
``python -m tck_adapter`` process serves) and the ``python-runtime-v1`` expectations are checked with the
minimal local comparator. The independent ``tools/tck`` runner remains the authority.
"""

import json
from typing import Any

import pytest
from tck_support import TCK, check, pointer, profile_assertions

from tck_adapter.session import Session

FILES = ("lifecycle", "actions", "history", "budgets", "parallel", "recovery", "introspection", "events")


def execute(case: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Run ``case``'s program and return observations by command ID plus harness errors."""
    request = {
        "protocolVersion": 1,
        "requestId": case["id"],
        "operation": "execute",
        "caseId": case["id"],
        "program": case["program"],
        "host": case.get("host", {}),
    }
    response = Session().run(request)
    return {o["commandId"]: o for o in response["observations"]}, response.get("harnessErrors", [])


def _cases() -> list[Any]:
    """Every runtime case as a pytest param; cases the Python profile does not require are explicit skips."""
    profiles = json.loads((TCK / "profiles.json").read_text(encoding="utf-8"))["profiles"]
    capabilities = profiles["python-runtime-v1"]["capabilities"]
    params: list[Any] = []
    for name in FILES:
        for case in json.loads((TCK / "cases" / f"{name}.json").read_text(encoding="utf-8"))["cases"]:
            unsupported = [cap for cap in case["requires"] if capabilities.get(cap, {}).get("status") != "required"]
            if unsupported:
                reason = f"capability not required by python-runtime-v1: {', '.join(unsupported)}"
                params.append(pytest.param(case, id=case["id"], marks=pytest.mark.skip(reason=reason)))
            else:
                params.append(pytest.param(case, id=case["id"]))
    return params


@pytest.mark.parametrize("case", _cases())
def test_runtime_case(case: dict[str, Any]) -> None:
    observations, harnessErrors = execute(case)
    assert harnessErrors == []

    for assertion in profile_assertions(case):
        check(pointer(observations[assertion["at"]], assertion["path"]), assertion)
