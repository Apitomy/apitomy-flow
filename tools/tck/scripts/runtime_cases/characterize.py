"""Draft ``<module>_expect.py`` problem lists from a characterization run (authoring aid, task 19).

Usage (repository root), after building the cases with ``CHARACTERIZE=1`` and the new slugs absent from EXPECT and running all three adapters with
``--report-dir DIR``:

    python3 tools/tck/scripts/runtime_cases/characterize.py g_boundary validation.boundary. DIR DEVIATIONS_JSON

``DEVIATIONS_JSON`` maps a slug to the deviation that explains a per-profile difference (or to a map from an
outcome group such as ``java+python`` to its deviation); any unexplained difference aborts. A ``None`` problem
list records a definition error (the document was rejected before semantic validation). The draft must be reviewed against the native assertions before it is committed.
"""
import json
import sys
from pathlib import Path

PROFILES = {"java": "java-runtime-v1", "python": "python-runtime-v1", "browser": "browser-simulation-v1"}
HEADER = '''"""Reviewed expected problem lists for {module} cases: slug -> [(profiles, deviationId, problems[, unordered])].

``profiles`` None marks the shared base expectation. Drafted by characterize.py from all three validators and
reviewed against the native test assertions (code, severity and node/edge identity) and validator source.
"""


def p(code, severity, nodeId=None, edgeId=None):
    return {{"code": code, "severity": severity, "nodeId": nodeId, "edgeId": edgeId, "field": None}}


EXPECT = {{
'''


def fmtList(problems):
    return "None" if problems is None else "[" + ", ".join(map(fmt, problems)) + "]"


def fmt(problem):
    assert problem["field"] is None, problem
    args = [repr(problem["code"]), repr(problem["severity"])]
    if problem["nodeId"] is not None or problem["edgeId"] is not None:
        args.append(repr(problem["nodeId"]))
    if problem["edgeId"] is not None:
        args.append(repr(problem["edgeId"]))
    return "p(" + ", ".join(args) + ")"


def main(module, prefix, reportDir, deviationsJson):
    deviations = json.loads(deviationsJson)
    observed = {}
    for adapter in PROFILES:
        for result in json.loads((Path(reportDir) / f"{adapter}.json").read_text())["results"]:
            if result["caseId"].startswith(prefix):
                observation = result["observations"][0]
                if "problems" not in observation:  # rejected before validation: pinned as a definition error
                    assert observation["error"]["category"] == "definition", observation
                observed.setdefault(result["caseId"][len(prefix):], {})[adapter] = observation.get("problems")
    lines = [HEADER.format(module=module)]
    for slug, lists in observed.items():
        groups = {}
        for adapter, problems in lists.items():
            groups.setdefault(json.dumps(problems, sort_keys=True), []).append(adapter)
        if len(groups) == 1:
            lines.append(f"    {slug!r}: [(None, None, {fmtList(lists['java'])})],\n")
            continue
        if slug not in deviations:
            raise SystemExit(f"unexplained difference for {slug}: {json.dumps(lists)}")
        lines.append(f"    {slug!r}: [\n")
        for members in groups.values():
            profiles = ", ".join(repr(PROFILES[m]) for m in members)
            deviation = deviations[slug]
            if isinstance(deviation, dict):  # per outcome group, keyed by its adapters joined with '+'
                deviation = deviation["+".join(members)]
            lines.append(f"        ([{profiles}], {deviation!r}, {fmtList(lists[members[0]])}),\n")
        lines.append("    ],\n")
    lines.append("}\n")
    (Path(__file__).resolve().parent / f"{module}_expect.py").write_text("".join(lines))


if __name__ == "__main__":
    main(*sys.argv[1:])
