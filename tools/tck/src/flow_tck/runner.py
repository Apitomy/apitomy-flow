"""Run TCK cases against adapter processes and compare observations with hand-authored expectations.

Every selected case ends in exactly one status: ``passed``, ``failed`` (an assertion mismatch or harness error
reported by the adapter), ``error`` (transport, protocol or coverage fault) or ``notApplicable`` (the adapter's
profile does not require every capability the case needs). Errors never become passes or skips, and a run
with zero executed cases is not green.
"""

import fnmatch
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from flow_tck.assertions import MISSING, Assertion, AssertionMismatch, assert_observation
from flow_tck.corpus import REQUIRED_STATUS, Corpus
from flow_tck.process import DEFAULT_TIMEOUT, MAX_RESPONSE_BYTES, AdapterError, AdapterProcess
from flow_tck.protocol import ProtocolValidator, ProtocolViolation, describe_request, execute_request

PASSED: str = "passed"
FAILED: str = "failed"
ERROR: str = "error"
NOT_APPLICABLE: str = "notApplicable"
STATUSES: tuple[str, ...] = (PASSED, FAILED, ERROR, NOT_APPLICABLE)


class ConfigError(Exception):
    """The adapter configuration file is missing or invalid."""


@dataclass(frozen=True)
class AdapterConfig:
    """One configured adapter: an ID, its declared profile, an argv command and an absolute working directory."""

    id: str
    profile: str
    command: tuple[str, ...]
    cwd: Path


@dataclass
class CaseResult:
    """The outcome of one case for one adapter."""

    caseId: str
    category: str
    status: str
    reason: str = ""
    deviationIds: list[str] = field(default_factory=list)
    failures: list[dict[str, Any]] = field(default_factory=list)
    observations: list[dict[str, Any]] | None = None


@dataclass
class AdapterReport:
    """Results for one adapter run against the corpus."""

    adapterId: str
    profile: str
    corpusDigest: str
    implementation: str = ""
    revision: str = ""
    results: list[CaseResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def totals(self) -> dict[str, int]:
        """Return the number of cases per status."""
        counts = dict.fromkeys(STATUSES, 0)
        for result in self.results:
            counts[result.status] += 1
        return counts

    def category_totals(self) -> dict[str, dict[str, int]]:
        """Return the number of cases per status within each manifest category."""
        categories: dict[str, dict[str, int]] = {}
        for result in self.results:
            categories.setdefault(result.category, dict.fromkeys(STATUSES, 0))[result.status] += 1
        return categories

    @property
    def passed(self) -> bool:
        """True only when at least one case executed and nothing failed or errored."""
        totals = self.totals()
        return not self.errors and totals[PASSED] > 0 and totals[FAILED] == 0 and totals[ERROR] == 0


@dataclass
class RunReport:
    """Results of a run across all selected adapters."""

    adapters: list[AdapterReport]

    @property
    def passed(self) -> bool:
        """True only when at least one adapter ran and every adapter passed."""
        return bool(self.adapters) and all(adapter.passed for adapter in self.adapters)


def load_adapter_configs(path: Path, repoRoot: Path) -> list[AdapterConfig]:
    """Load adapter configs from ``path``; relative ``cwd`` values resolve against ``repoRoot``.

    Raises ``ConfigError`` when the file is missing or malformed. Commands are argv arrays; no shell is used.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"adapter config {path} not found; copy tools/tck/adapters.local.json.example "
                          f"to {path} after building the adapters") from None
    except (OSError, json.JSONDecodeError) as error:
        raise ConfigError(f"adapter config {path} is unreadable: {error}") from error
    entries = data.get("adapters") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ConfigError(f"adapter config {path} must be an object with an 'adapters' array")
    configs: list[AdapterConfig] = []
    for index, entry in enumerate(entries):
        command = entry.get("command") if isinstance(entry, dict) else None
        if (not isinstance(entry, dict) or not isinstance(entry.get("id"), str)
                or not isinstance(entry.get("profile"), str) or not isinstance(command, list) or not command
                or not all(isinstance(part, str) for part in command)
                or not isinstance(entry.get("cwd", "."), str)):
            raise ConfigError(f"adapter config {path}: entry {index} needs string 'id', 'profile', 'cwd' and a "
                              f"non-empty string-array 'command'")
        configs.append(AdapterConfig(entry["id"], entry["profile"], tuple(command),
                                     (repoRoot / entry.get("cwd", ".")).resolve()))
    ids = [config.id for config in configs]
    if len(ids) != len(set(ids)):
        raise ConfigError(f"adapter config {path}: duplicate adapter IDs")
    return configs


def _categories(corpus: Corpus) -> dict[str, str]:
    return {caseId: entry["category"] for entry in corpus.manifest["caseFiles"] for caseId in entry["caseIds"]}


def _not_applicable_reason(corpus: Corpus, profileId: str, case: dict[str, Any]) -> str:
    capabilities = corpus.profiles["profiles"][profileId]["capabilities"]
    missing = [f"{capability} is {capabilities[capability]['status']}" for capability in case["requires"]
               if capabilities[capability]["status"] != REQUIRED_STATUS]
    return f"profile {profileId}: " + ", ".join(missing)


def evaluate_observations(case: dict[str, Any], profileId: str, response: dict[str, Any],
                          result: CaseResult) -> None:
    """Check observation coverage against ``case["program"]`` and apply its assertions, filling ``result``."""
    observations: list[dict[str, Any]] = response["observations"]
    result.observations = observations
    commandIds = [command["id"] for command in case["program"]]
    byCommand: dict[str, dict[str, Any]] = {}
    coverage: list[str] = []
    for observation in observations:
        commandId = observation["commandId"]
        if commandId not in commandIds:
            coverage.append(f"unknown observation ID '{commandId}'")
        elif commandId in byCommand:
            coverage.append(f"duplicate observation for '{commandId}'")
        byCommand[commandId] = observation
    coverage.extend(f"missing observation for '{commandId}'" for commandId in commandIds if commandId not in byCommand)
    if coverage:
        result.status = ERROR
        result.reason = "; ".join(coverage)
        return
    harnessErrors: list[dict[str, Any]] = response.get("harnessErrors", [])
    for harnessError in harnessErrors:
        result.failures.append({"commandId": harnessError.get("commandId"), "pointer": None, "op": "harness",
                                "expected": None, "actual": harnessError, "message": harnessError["message"]})
    assertions = list(case["assertions"])
    for variant in case.get("variants", []):
        if profileId in variant["profiles"]:
            assertions.extend(variant["assertions"])
            result.deviationIds.append(variant["deviationId"])
    for raw in assertions:
        assertion = Assertion(path=raw["path"], op=raw["op"], value=raw.get("value"))
        try:
            assert_observation(byCommand[raw["at"]], assertion)
        except AssertionMismatch as mismatch:
            missing = mismatch.actual is MISSING
            result.failures.append({"commandId": raw["at"], "pointer": mismatch.pointer, "op": mismatch.op,
                                    "expected": mismatch.expected, "actual": None if missing else mismatch.actual,
                                    "actualMissing": missing, "message": mismatch.detail})
    result.status = FAILED if result.failures else PASSED


class AdapterSession:
    """Owns the adapter process for one adapter, restarting it after transport failures."""

    def __init__(self, config: AdapterConfig, validator: ProtocolValidator, timeout: float,
                 maxResponseBytes: int) -> None:
        """Create an unstarted session for ``config``."""
        self.config = config
        self.validator = validator
        self.timeout = timeout
        self.maxResponseBytes = maxResponseBytes
        self.process: AdapterProcess | None = None

    def ensure_started(self, corpus: Corpus, report: AdapterReport) -> None:
        """Start the adapter if needed and verify it with ``describe``; raise ``AdapterError`` if unverified."""
        if self.process is not None:
            return
        self.process = AdapterProcess(self.config.command, self.config.cwd, self.timeout,
                                      max_response_bytes=self.maxResponseBytes)
        fatal = _describe(self, corpus, report)
        if fatal is not None:
            self.discard()
            raise AdapterError("describe", fatal)

    def request(self, message: dict[str, Any]) -> dict[str, Any]:
        """Send ``message`` and return its validated response; discard the process on any fault."""
        if self.process is None:
            raise AdapterError("not-started", "adapter process is not running")
        try:
            return self.validator.check_response(message, self.process.request(message))
        except (AdapterError, ProtocolViolation):
            self.discard()
            raise

    def discard(self) -> None:
        """Kill and forget the adapter process."""
        if self.process is not None:
            self.process.kill()
            try:
                self.process.close()
            except AdapterError:
                pass
            self.process = None

    def close(self) -> None:
        """Close the adapter process cleanly, raising ``AdapterError`` on shutdown faults."""
        if self.process is not None:
            process, self.process = self.process, None
            process.close()


def _describe(session: AdapterSession, corpus: Corpus, report: AdapterReport) -> str | None:
    """Run ``describe`` and verify profile/capabilities; return a fatal reason or ``None``."""
    try:
        description = session.request(describe_request())
    except (AdapterError, ProtocolViolation) as error:
        return f"describe failed: {error}"
    report.implementation = description["implementation"]
    report.revision = description["revision"]
    if description["profile"] != session.config.profile:
        return f"adapter declares profile {description['profile']} but is configured as {session.config.profile}"
    capabilities = corpus.profiles["profiles"][session.config.profile]["capabilities"]
    required = {capability for capability, entry in capabilities.items() if entry["status"] == REQUIRED_STATUS}
    missing = sorted(required - set(description["capabilities"]))
    if missing:
        return f"adapter does not declare required capabilities {missing}"
    return None


def _run_adapter(corpus: Corpus, config: AdapterConfig, cases: list[dict[str, Any]], timeout: float,
                 maxResponseBytes: int) -> AdapterReport:
    report = AdapterReport(adapterId=config.id, profile=config.profile, corpusDigest=corpus.digest)
    categories = _categories(corpus)
    if config.profile not in corpus.profiles["profiles"]:
        report.errors.append(f"unknown profile '{config.profile}'")
        report.results = [CaseResult(case["id"], categories.get(case["id"], ""), ERROR, "unknown profile")
                          for case in cases]
        return report
    session = AdapterSession(config, ProtocolValidator(corpus.root), timeout, maxResponseBytes)
    fatal: str | None = None
    try:
        session.ensure_started(corpus, report)
    except AdapterError as error:
        fatal = str(error)
    try:
        for case in cases:
            result = CaseResult(case["id"], categories.get(case["id"], ""), ERROR)
            report.results.append(result)
            if config.profile not in corpus.applicable_profiles(case):
                result.status = NOT_APPLICABLE
                result.reason = _not_applicable_reason(corpus, config.profile, case)
                continue
            if fatal is not None:
                result.reason = fatal
                continue
            try:
                session.ensure_started(corpus, report)
                response = session.request(execute_request(case))
            except (AdapterError, ProtocolViolation) as error:
                result.reason = str(error)
                continue
            evaluate_observations(case, config.profile, response, result)
    finally:
        try:
            session.close()
        except AdapterError as error:
            report.errors.append(f"adapter shutdown failed: {error}")
    if fatal is not None:
        report.errors.append(fatal)
    return report


def run_cases(corpus: Corpus, adapters: Sequence[AdapterConfig], case_filter: str | None, *,
              timeout: float = DEFAULT_TIMEOUT, max_response_bytes: int = MAX_RESPONSE_BYTES) -> RunReport:
    """Run every case whose ID matches the ``case_filter`` glob (all when ``None``) against each adapter."""
    cases = [case for case in corpus.cases if case_filter is None or fnmatch.fnmatchcase(case["id"], case_filter)]
    return RunReport([_run_adapter(corpus, config, cases, timeout, max_response_bytes) for config in adapters])
