"""Runtime wire interchange: export a parked instance from one runtime adapter and resume it in another.

For every selected case that declares ``interchange``, the coordinator sends the case program as an ``export``
request to the source adapter, checks the intermediate assertions, then passes the exported ``workflow`` and
``instance`` objects unchanged to the destination adapter's ``import`` together with the continuation program
and fresh host scripts. The continuation assertions and the wire preservation rules (identity, existing
instants, branch IDs and recorded visit fields kept exactly; new instants present and valid) decide the
result. A case whose interchange declares a fixed ``seed`` wire imports that seed on the source (its program is
an import continuation) and the seed's recorded instants must survive both hops exactly. Only profiles that
require ``runtime-wire-v1`` can take part; browser ``SimState`` is never runtime wire.
"""

import fnmatch
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from flow_tck.corpus import REQUIRED_STATUS, Corpus
from flow_tck.process import DEFAULT_TIMEOUT, MAX_RESPONSE_BYTES, AdapterError
from flow_tck.protocol import PROTOCOL_VERSION, ProtocolValidator, ProtocolViolation, case_request
from flow_tck.runner import (
    ERROR,
    FAILED,
    PASSED,
    AdapterConfig,
    AdapterReport,
    AdapterSession,
    CaseResult,
    ConfigError,
    evaluate_observations,
)

WIRE_CAPABILITY: str = "runtime-wire-v1"
#: RFC 3339 UTC instant with up to nanosecond precision, as written by both runtime codecs.
INSTANT_PATTERN: re.Pattern[str] = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,9})?Z")
_IDENTITY_FIELDS: tuple[str, ...] = ("id", "workflowId", "createdOn")
_VISIT_FIELDS: tuple[str, ...] = ("nodeId", "branchId", "edgeId", "enteredOn", "input", "title", "body", "assignees")


@dataclass
class InterchangeResult:
    """The outcome of one interchange case."""

    caseId: str
    status: str
    reason: str = ""
    failures: list[dict[str, Any]] = field(default_factory=list)
    wireProblems: list[str] = field(default_factory=list)
    exportObservations: list[dict[str, Any]] | None = None
    importObservations: list[dict[str, Any]] | None = None
    exportedInstance: dict[str, Any] | None = None
    resumedInstance: dict[str, Any] | None = None


@dataclass
class InterchangeReport:
    """Results of one source→target direction."""

    source: str
    target: str
    corpusDigest: str
    sourceImplementation: str = ""
    targetImplementation: str = ""
    results: list[InterchangeResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """True only when at least one case ran and every case passed."""
        return not self.errors and bool(self.results) and all(r.status == PASSED for r in self.results)


def wire_problems(exported: dict[str, Any], resumed: dict[str, Any]) -> list[str]:
    """Return preservation problems between the exported wire and the destination's resumed wire.

    Identity fields and every field of each previously recorded history visit must be unchanged (instants
    compared as strings, so nanoseconds must survive decode/re-encode); a completion instant recorded before
    export must survive too. Every instant in the resumed wire must be present (top level) and valid.
    """
    if not resumed:
        return ["destination returned no instance wire"]
    problems = [f"/{name}: {resumed.get(name)!r} != exported {exported[name]!r}"
                for name in _IDENTITY_FIELDS if name in exported and resumed.get(name) != exported[name]]
    exportedHistory: list[dict[str, Any]] = exported.get("history") or []
    resumedHistory: list[dict[str, Any]] = resumed.get("history") or []
    if len(resumedHistory) < len(exportedHistory):
        problems.append(f"/history: {len(resumedHistory)} visits, fewer than the {len(exportedHistory)} exported")
    for index, (before, after) in enumerate(zip(exportedHistory, resumedHistory, strict=False)):
        names = [name for name in _VISIT_FIELDS if name in before]
        if before.get("completedOn") is not None:
            names.append("completedOn")
        problems.extend(f"/history/{index}/{name}: {after.get(name)!r} != exported {before[name]!r}"
                        for name in names if after.get(name) != before[name])
    instants: list[tuple[str, Any, bool]] = [("/createdOn", resumed.get("createdOn"), True),
                                             ("/updatedOn", resumed.get("updatedOn"), True)]
    for index, visit in enumerate(resumedHistory):
        instants.append((f"/history/{index}/enteredOn", visit.get("enteredOn"), True))
        instants.append((f"/history/{index}/completedOn", visit.get("completedOn"), False))
    for pointer, value, required in instants:
        if value is None and not required:
            continue
        if not isinstance(value, str) or not INSTANT_PATTERN.fullmatch(value):
            problems.append(f"{pointer}: missing or invalid instant {value!r}")
    return problems


def _check_endpoint(corpus: Corpus, config: AdapterConfig) -> None:
    capabilities = corpus.profiles["profiles"].get(config.profile, {}).get("capabilities", {})
    if capabilities.get(WIRE_CAPABILITY, {}).get("status") != REQUIRED_STATUS:
        raise ConfigError(f"adapter '{config.id}' (profile {config.profile}) does not require {WIRE_CAPABILITY}; "
                          f"only runtime adapters exchange instance wire")


def _start(session: AdapterSession, corpus: Corpus, report: AdapterReport, role: str) -> None:
    try:
        session.ensure_started(corpus, report)
    except AdapterError as error:
        raise _Fault(f"{role} adapter '{session.config.id}' unavailable: {error}") from error


class _Fault(Exception):
    """A transport, protocol or startup fault that makes a case an error."""


def _request(session: AdapterSession, message: dict[str, Any], role: str) -> dict[str, Any]:
    try:
        return session.request(message)
    except (AdapterError, ProtocolViolation) as error:
        raise _Fault(f"{role} on '{session.config.id}' failed: {error}") from error


def _merge(target: InterchangeResult, partial: CaseResult, stage: str) -> bool:
    """Copy a stage's evaluation into ``target``; return False when the stage was a coverage error."""
    for failure in partial.failures:
        target.failures.append(dict(failure, stage=stage))
    if partial.status == ERROR:
        target.status = ERROR
        target.reason = f"{stage}: {partial.reason}"
        return False
    return True


def _run_case(case: dict[str, Any], sessions: tuple[AdapterSession, AdapterSession],
              reports: tuple[AdapterReport, AdapterReport], corpus: Corpus) -> InterchangeResult:
    source, target = sessions
    result = InterchangeResult(case["id"], ERROR)
    exportRequest = case_request(case, "export", f"{case['id']}#export")
    seed = case["interchange"].get("seed")
    try:
        _start(source, corpus, reports[0], "export")
        exported = _request(source, exportRequest, "export")
    except _Fault as fault:
        result.reason = str(fault)
        return result
    result.exportedInstance = exported["instance"]
    partial = CaseResult(case["id"], "", ERROR)
    evaluate_observations(case, source.config.profile, exported, partial)
    result.exportObservations = partial.observations
    if not _merge(result, partial, "export"):
        return result
    continuation = case["interchange"]
    importRequest = {"protocolVersion": PROTOCOL_VERSION, "requestId": f"{case['id']}#import",
                     "operation": "import", "caseId": case["id"], "program": continuation["program"],
                     "host": continuation.get("host", {}), "workflow": exported["workflow"],
                     "instance": exported["instance"]}
    try:
        _start(target, corpus, reports[1], "import")
        resumed = _request(target, importRequest, "import")
    except _Fault as fault:
        result.reason = str(fault)
        return result
    result.resumedInstance = resumed["instance"]
    partial = CaseResult(case["id"], "", ERROR)
    evaluate_observations({"program": continuation["program"], "assertions": continuation["assertions"]},
                          target.config.profile, resumed, partial)
    result.importObservations = partial.observations
    if not _merge(result, partial, "import"):
        return result
    result.wireProblems = wire_problems(exported["instance"], resumed["instance"])
    if seed is not None:  # the fixed wire's instants must survive the source hop and the destination hop
        seeded = seed["instance"]
        result.wireProblems += [f"source {problem}" for problem in wire_problems(seeded, exported["instance"])]
        result.wireProblems += [f"seed {problem}" for problem in wire_problems(seeded, resumed["instance"])]
    result.status = FAILED if result.failures or result.wireProblems else PASSED
    if result.status == FAILED:
        result.reason = "; ".join([failure["message"] for failure in result.failures] + result.wireProblems)
    return result


def run_interchange(corpus: Corpus, source: AdapterConfig, target: AdapterConfig, case_filter: str | None, *,
                    timeout: float = DEFAULT_TIMEOUT,
                    max_response_bytes: int = MAX_RESPONSE_BYTES) -> InterchangeReport:
    """Run every interchange case matching the ``case_filter`` glob from ``source`` to ``target``.

    Raises ``ConfigError`` when either adapter's profile does not require ``runtime-wire-v1``.
    """
    _check_endpoint(corpus, source)
    _check_endpoint(corpus, target)
    report = InterchangeReport(source.id, target.id, corpus.digest)
    cases = [case for case in corpus.cases if "interchange" in case
             and (case_filter is None or fnmatch.fnmatchcase(case["id"], case_filter))]
    validator = ProtocolValidator(corpus.root)
    sourceReport = AdapterReport(source.id, source.profile, corpus.digest)
    targetReport = AdapterReport(target.id, target.profile, corpus.digest)
    sessions = (AdapterSession(source, validator, timeout, max_response_bytes),
                AdapterSession(target, validator, timeout, max_response_bytes))
    try:
        for case in cases:
            report.results.append(_run_case(case, sessions, (sourceReport, targetReport), corpus))
    finally:
        for session in sessions:
            try:
                session.close()
            except AdapterError as error:
                report.errors.append(f"adapter '{session.config.id}' shutdown failed: {error}")
    report.sourceImplementation = sourceReport.implementation
    report.targetImplementation = targetReport.implementation
    return report


def write_interchange_report(report: InterchangeReport, directory: Path) -> Path:
    """Write ``interchange-<source>-<target>.json`` into ``directory`` and return its path."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"interchange-{report.source}-{report.target}.json"
    statuses = [result.status for result in report.results]
    document = {"from": report.source, "to": report.target, "corpusDigest": report.corpusDigest,
                "sourceImplementation": report.sourceImplementation,
                "targetImplementation": report.targetImplementation, "passed": report.passed,
                "errors": report.errors, "totals": {status: statuses.count(status) for status in sorted(set(statuses))},
                "results": [asdict(result) for result in report.results]}
    path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def render_interchange_summary(report: InterchangeReport) -> str:
    """Return a human-readable summary of one direction."""
    lines = [f"interchange {report.source} -> {report.target}: "
             f"{sum(r.status == PASSED for r in report.results)}/{len(report.results)} passed"]
    lines.extend(f"  {result.status.upper()} {result.caseId}: {result.reason}"
                 for result in report.results if result.status != PASSED)
    lines.extend(f"  ERROR {error}" for error in report.errors)
    if not report.results:
        lines.append("  no interchange cases selected")
    return "\n".join(lines)
