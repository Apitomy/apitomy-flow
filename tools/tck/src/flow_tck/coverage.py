"""Coverage accounting for the migration matrix (section 1): shared, eligible, native and per-profile metrics.

Behaviors are counted, not records: a record contributes its ``behaviorIds``, or the stems of its case IDs
(a trailing ``.info`` companion case is the same behavior), or, without cases, its own source ID. A behavior
is shared when a record maps it to corpus cases (``shared`` records, and ``native`` records that split off a
native residual). It is eligible when it is shared or a native record marks it ``jsonObservable`` (an
unmigrated JSON-observable remainder). Sharing breadth is decided by the profiles each case applies to.
"""

from collections import Counter
from typing import Any

from flow_tck.corpus import REQUIRED_STATUS, Corpus

#: Minimum share of eligible JSON-observable behaviors backed by shared fixtures (migration matrix section 1).
SHARED_TARGET: float = 0.9
JAVA: str = "java-runtime-v1"
PYTHON: str = "python-runtime-v1"
BROWSER: str = "browser-simulation-v1"


def _stem(caseId: str) -> str:
    return caseId[:-len(".info")] if caseId.endswith(".info") else caseId


def record_behaviors(record: dict[str, Any]) -> list[str]:
    """Return the distinct behavior IDs a migration record accounts for."""
    if record["behaviorIds"]:
        return list(record["behaviorIds"])
    if record["caseIds"]:
        return list(dict.fromkeys(_stem(caseId) for caseId in record["caseIds"]))
    return [record["sourceId"]]


def _breadth(profiles: set[str]) -> str:
    if {JAVA, PYTHON, BROWSER} <= profiles:
        return "allThree"
    if {JAVA, PYTHON} <= profiles:
        return "javaPython"
    return "other"


def coverage_metrics(corpus: Corpus) -> dict[str, Any]:
    """Compute the section 1 report from the corpus migration map, cases, profiles and deviations."""
    records: list[dict[str, Any]] = corpus.migration_map.get("records", [])
    cases = {case["id"]: case for case in corpus.cases}
    applicable = {caseId: set(corpus.applicable_profiles(case)) for caseId, case in cases.items()}
    shared: dict[str, set[str]] = {}
    eligibleOnly: set[str] = set()
    nativeOnly: dict[str, str] = {}
    pending: set[str] = set()
    allBehaviors: set[str] = set()
    for record in records:
        behaviors = record_behaviors(record)
        allBehaviors.update(behaviors)
        if record["disposition"] == "pending":
            pending.update(behaviors)
        elif record["caseIds"]:
            for behavior in behaviors:
                own = [caseId for caseId in record["caseIds"] if _stem(caseId) == behavior]
                shared.setdefault(behavior, set()).update(own or record["caseIds"])
        elif record.get("jsonObservable"):
            eligibleOnly.update(behaviors)
        else:
            for behavior in behaviors:
                nativeOnly[behavior] = record.get("reason", "")
    eligibleOnly -= set(shared)
    breadth = Counter(_breadth(set().union(*(applicable.get(c, set()) for c in caseIds)) if caseIds else set())
                      for caseIds in shared.values())
    caseBreadth = Counter(_breadth(profiles) for profiles in applicable.values())
    eligible = len(shared) + len(eligibleOnly)
    profiles = corpus.profiles["profiles"]
    zeroCapabilities = sorted(
        f"{profileId}:{capability}" for profileId, profile in profiles.items()
        for capability, entry in profile["capabilities"].items()
        if entry["status"] == REQUIRED_STATUS and not any(capability in case["requires"] for case in cases.values()))
    deviations = corpus.deviations.get("deviations", [])
    return {
        "corpusDigest": corpus.digest,
        "records": len(records),
        "behaviors": len(allBehaviors),
        "pendingBehaviors": len(pending),
        "eligibleBehaviors": eligible,
        "sharedEligibleBehaviors": len(shared),
        "sharedEligibleShare": round(len(shared) / eligible, 4) if eligible else 0.0,
        "eligibleUnsharedBehaviors": sorted(eligibleOnly),
        "sharedBehaviorBreadth": {"allThree": breadth["allThree"], "javaPythonOnly": breadth["javaPython"],
                                  "other": breadth["other"]},
        "caseBreadth": {"allThree": caseBreadth["allThree"], "javaPythonOnly": caseBreadth["javaPython"],
                        "other": caseBreadth["other"]},
        "nativeOnlyBehaviors": len(nativeOnly),
        "nativeOnlyByReason": dict(Counter(nativeOnly.values()).most_common()),
        "requiredCapabilitiesWithoutCases": zeroCapabilities,
        "notApplicableCases": {profileId: sum(profileId not in profilesOf for profilesOf in applicable.values())
                               for profileId in profiles},
        "deviations": {kind: {"count": sum(d["kind"] == kind for d in deviations),
                              "cases": len({c for d in deviations if d["kind"] == kind for c in d["caseIds"]})}
                       for kind in ("intentional", "tracked-defect")},
    }


def metric_problems(metrics: dict[str, Any]) -> list[str]:
    """Release-gate failures in ``metrics``: zero-case required capabilities and a share below target."""
    problems = [f"required capability without cases: {entry}" for entry in metrics["requiredCapabilitiesWithoutCases"]]
    if metrics["pendingBehaviors"]:
        problems.append(f"{metrics['pendingBehaviors']} behaviors are still pending")
    if metrics["sharedEligibleShare"] < SHARED_TARGET:
        problems.append(f"shared share {metrics['sharedEligibleShare']:.2%} of eligible behaviors is below "
                        f"{SHARED_TARGET:.0%}")
    return problems


def render_metrics(metrics: dict[str, Any]) -> str:
    """Return the human-readable section 1 report."""
    breadth = metrics["sharedBehaviorBreadth"]
    lines = [
        f"inventoried records: {metrics['records']}; distinct behaviors: {metrics['behaviors']}; "
        f"pending/unmapped behaviors: {metrics['pendingBehaviors']}",
        f"eligible JSON-observable behaviors: {metrics['eligibleBehaviors']}; shared: "
        f"{metrics['sharedEligibleBehaviors']} ({metrics['sharedEligibleShare']:.2%})",
        f"shared behaviors executed by all three: {breadth['allThree']}; Java/Python only: "
        f"{breadth['javaPythonOnly']}; other: {breadth['other']}",
        f"cases applicable to all three: {metrics['caseBreadth']['allThree']}; Java/Python only: "
        f"{metrics['caseBreadth']['javaPythonOnly']}; other: {metrics['caseBreadth']['other']}",
        f"native-only behaviors: {metrics['nativeOnlyBehaviors']}",
        f"required capabilities without cases: {metrics['requiredCapabilitiesWithoutCases'] or 'none'}",
        "not-applicable cases per profile: " + ", ".join(f"{k} {v}" for k, v in metrics["notApplicableCases"].items()),
        "deviations: " + ", ".join(f"{k} {v['count']} ({v['cases']} cases)" for k, v in metrics["deviations"].items()),
    ]
    lines.extend(f"eligible but unshared: {behavior}" for behavior in metrics["eligibleUnsharedBehaviors"])
    return "\n".join(lines)
