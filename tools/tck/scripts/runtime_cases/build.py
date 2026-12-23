"""Authoring builder for the hand-reviewed runtime TCK cases (task 06).

The ``g_*.py`` modules build cases whose expectations were written from the Java runtime tests and engine
source, then confirmed against the Java adapter; they are not snapshots. ``lib.py`` holds workflow, host
and assertion helpers (it rejects failureReason patterns other than ``transition limit``/``retry limit``),
``devs.py`` the deviations these cases introduce, and ``mapmig.py`` updates migration-map dispositions from
case provenance. Run from the repository root:

    python3 tools/tck/scripts/runtime_cases/build.py     # rewrite authored cases, manifest IDs, deviations
    python3 tools/tck/scripts/runtime_cases/mapmig.py    # refresh runtime migration-map records

Legacy-generated cases in the same files are preserved; edit the builder, not the JSON, for these cases.
"""
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from flow_tck.legacy import dump_case_file, dump_json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[4] / "conformance" / "tck" / "v1"
import importlib

FILES = {  # path: (category, description, modules)
    "cases/lifecycle.json": ("lifecycle", None, ["g_lifecycle", "g_loan", "g_simulate", "g_misc"]),
    "cases/actions.json": ("actions", "Action execution, results, retries, context keys and host extension failures (Java-backed scripted-host scenarios).", ["g_actions"]),
    "cases/recovery.json": ("recovery", "Recovery handler decisions, structured WorkflowError phases and shared recovery budgets (Java-backed scripted-host scenarios).", ["g_recovery"]),
    "cases/events.json": ("events", "Receive-event matching, correlation keys, lookback, output mappings and timeouts (Java-backed scenarios).", ["g_events"]),
    "cases/introspection.json": ("introspection", "Info method eligibility and metadata for parked nodes (Java-backed scenarios).", ["g_info"]),
    "cases/history.json": ("history", "History inputs, human-task titles and bodies captured per visit (Java-backed scenarios).", ["g_history"]),
    "cases/parallel.json": ("parallel", None, ["g_parallel", "g_recovery_targets", "g_generated"]),
    "cases/expressions.json": ("expressions", None, ["g_expressions", "g_conditions"]),
    "cases/validation.json": ("validation", None, ["g_validation", "g_boundary"]),
    "cases/document-tools.json": ("document-tools", None, ["g_documents"]),
    "cases/topology.json": ("topology", None, ["g_regions"]),
    "cases/templates.json": ("templates", "Text template parsing, classification and rendering (hand-authored, characterized against Java and browser).", ["g_templates"]),
}

def main(only=None):
    manifest = json.loads((ROOT / "manifest.json").read_text())
    entries = {e["path"]: e for e in manifest["caseFiles"]}
    for path, (category, description, modules) in FILES.items():
        authored = []
        for m in modules:
            try:
                mod = importlib.import_module(m)
            except ModuleNotFoundError:
                continue
            authored += mod.cases()
        if not authored:
            continue
        drafts = [c["id"] for c in authored if c["assertions"] == [{"at": "validate", "path": "/problems", "op": "present"}]]
        assert not drafts or os.environ.get("CHARACTERIZE") == "1", f"unpinned characterization drafts: {drafts}"
        p = ROOT / path
        existing = json.loads(p.read_text())["cases"] if p.exists() else []
        desc = description or json.loads(p.read_text())["description"]
        authoredIds = {c["id"] for c in authored}
        legacy = [c for c in existing if any(x.startswith("conformance/") and not x.startswith("conformance/tck/") for x in c.get("provenance", []))]
        cases = legacy + authored
        ids = [c["id"] for c in cases]
        assert len(ids) == len(set(ids)), [i for i in ids if ids.count(i) > 1]
        p.write_text(dump_case_file(desc, cases))
        e = entries.setdefault(path, {"path": path, "category": category, "caseIds": []})
        e["caseIds"] = ids
    manifest["caseFiles"] = list(entries.values())
    sync_deviations(manifest)
    (ROOT / "manifest.json").write_text(dump_json(manifest))

def sync_deviations(manifest):
    import devs
    path = ROOT / "deviations.json"
    data = json.loads(path.read_text())
    known = {d["id"]: d for d in data["deviations"]}
    for d in devs.DEVIATIONS:
        if d["id"] not in known:
            entry = dict(d, caseIds=[])
            data["deviations"].append(entry)
            known[d["id"]] = entry
        else:
            for k in ("kind", "profiles", "summary", "rationale", "sources"):
                known[d["id"]][k] = d[k]
    used = {}
    for e in manifest["caseFiles"]:
        for c in json.loads((ROOT / e["path"]).read_text())["cases"]:
            for v in c.get("variants", []):
                used.setdefault(v["deviationId"], []).append(c["id"])
    for did, ids in used.items():
        lst = known[did]["caseIds"]
        for i in ids:
            if i not in lst:
                lst.append(i)
    path.write_text(dump_json(data))


if __name__ == "__main__":
    main()
