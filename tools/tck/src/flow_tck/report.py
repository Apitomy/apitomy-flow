"""Write TCK run reports: JSON (with all observations), JUnit XML and a human-readable summary."""

import json
import xml.etree.ElementTree as ElementTree
from dataclasses import asdict
from pathlib import Path
from typing import Any

from flow_tck.assertions import Assertion, AssertionMismatch, assert_observation, json_difference, resolve_pointer
from flow_tck.corpus import Corpus
from flow_tck.runner import ERROR, FAILED, NOT_APPLICABLE, PASSED, AdapterReport, RunReport


def adapter_report_json(report: AdapterReport) -> dict[str, Any]:
    """Return the machine-readable JSON form of one adapter report."""
    return {
        "adapter": report.adapterId,
        "implementation": report.implementation,
        "revision": report.revision,
        "profile": report.profile,
        "corpusDigest": report.corpusDigest,
        "passed": report.passed,
        "errors": report.errors,
        "totals": report.totals(),
        "categoryTotals": report.category_totals(),
        "results": [asdict(result) for result in report.results],
    }


def adapter_report_junit(report: AdapterReport) -> ElementTree.Element:
    """Return a JUnit ``testsuite`` with one test case per applicable case."""
    totals = report.totals()
    applicable = [result for result in report.results if result.status != NOT_APPLICABLE]
    suite = ElementTree.Element("testsuite", {
        "name": f"flow-tck.{report.adapterId}", "tests": str(len(applicable)),
        "failures": str(totals[FAILED]), "errors": str(totals[ERROR] + len(report.errors)), "skipped": "0"})
    properties = ElementTree.SubElement(suite, "properties")
    for name, value in (("implementation", report.implementation), ("revision", report.revision),
                        ("profile", report.profile), ("corpusDigest", report.corpusDigest)):
        ElementTree.SubElement(properties, "property", {"name": name, "value": value})
    for result in applicable:
        testCase = ElementTree.SubElement(suite, "testcase", {"classname": f"{report.adapterId}.{result.category}",
                                                              "name": result.caseId})
        if result.status == FAILED:
            ElementTree.SubElement(testCase, "failure", {"message": _failure_summary(result.failures)}).text = \
                json.dumps(result.failures, indent=2)
        elif result.status == ERROR:
            ElementTree.SubElement(testCase, "error", {"message": result.reason[:500]}).text = result.reason
    for error in report.errors:
        testCase = ElementTree.SubElement(suite, "testcase", {"classname": report.adapterId, "name": "adapter"})
        ElementTree.SubElement(testCase, "error", {"message": error[:500]}).text = error
    return suite


def _failure_summary(failures: list[dict[str, Any]]) -> str:
    return "; ".join(f"{failure['commandId']}{failure['pointer'] or ''}: {failure['message']}"
                     for failure in failures)[:500]


def write_reports(report: RunReport, directory: Path) -> list[Path]:
    """Write ``<adapter>.json`` and ``<adapter>.xml`` for each adapter into ``directory``; return the paths."""
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for adapterReport in report.adapters:
        jsonPath = directory / f"{adapterReport.adapterId}.json"
        jsonPath.write_text(json.dumps(adapter_report_json(adapterReport), indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8")
        xmlPath = directory / f"{adapterReport.adapterId}.xml"
        ElementTree.ElementTree(adapter_report_junit(adapterReport)).write(xmlPath, encoding="utf-8",
                                                                           xml_declaration=True)
        written.extend([jsonPath, xmlPath])
    return written


def render_summary(report: RunReport) -> str:
    """Return a human-readable summary listing every non-passing case."""
    lines: list[str] = []
    for adapterReport in report.adapters:
        totals = adapterReport.totals()
        lines.append(f"{adapterReport.adapterId} [{adapterReport.profile}] {adapterReport.implementation} "
                     f"{adapterReport.revision} corpus {adapterReport.corpusDigest[:12]}: "
                     + ", ".join(f"{status} {count}" for status, count in totals.items()))
        for error in adapterReport.errors:
            lines.append(f"  ADAPTER ERROR {error}")
        for result in adapterReport.results:
            deviations = f" deviations {result.deviationIds}" if result.deviationIds else ""
            if result.status == FAILED:
                lines.append(f"  FAILED {result.caseId}{deviations}")
                for failure in result.failures:
                    actual = "<missing>" if failure.get("actualMissing") else json.dumps(failure["actual"])
                    lines.append(f"    {failure['commandId']} {failure['pointer']} {failure['op']}: "
                                 f"{failure['message']}; expected {json.dumps(failure['expected'])}, actual {actual}")
            elif result.status == ERROR:
                lines.append(f"  ERROR {result.caseId}: {result.reason}")
            elif result.status == NOT_APPLICABLE:
                lines.append(f"  N/A {result.caseId}: {result.reason}")
        if not any(totals[status] for status in ("passed", FAILED, ERROR)):
            lines.append("  no case executed and passed; a run with zero applicable cases is not green")
    lines.append("RESULT: " + ("PASSED" if report.passed else "FAILED"))
    return "\n".join(lines)


def compare_reports(reports: list[dict[str, Any]], corpus: Corpus) -> list[str]:
    """Return problems found when comparing JSON reports that claim to have run ``corpus``.

    Reports must carry the corpus digest, have no adapter errors, and hold a passing result for every case
    applicable to their profile (errored, failed, missing or wrongly not-applicable cases are problems, never
    skipped). For each case executed by two or more reports, each base assertion is an equivalence claim: ``equals``
    targets are compared value-for-value (type-aware) and every other base assertion must hold in each
    report. Profile variants are never compared, so no equivalence is inferred for profile-specific outcomes.

    Interchange reports (those with a ``from`` field) are checked only for the corpus digest, adapter errors and
    their overall ``passed`` verdict; they take no part in observation equivalence.
    """
    problems: list[str] = []
    for exchange in [report for report in reports if "from" in report]:
        label = f"interchange {exchange['from']}->{exchange.get('to')}"
        if exchange.get("corpusDigest") != corpus.digest:
            problems.append(f"{label}: corpus digest {exchange.get('corpusDigest')} is not {corpus.digest}")
        problems.extend(f"{label}: adapter error: {error}" for error in exchange.get("errors", []))
        if exchange.get("passed") is not True:
            problems.append(f"{label}: report did not pass")
    reports = [report for report in reports if "from" not in report]
    casesById = {case["id"]: case for case in corpus.cases}
    for report in reports:
        adapter = report["adapter"]
        if report.get("corpusDigest") != corpus.digest:
            problems.append(f"{adapter}: corpus digest {report.get('corpusDigest')} is not {corpus.digest}")
        problems.extend(f"{adapter}: adapter error: {error}" for error in report.get("errors", []))
        results = {result["caseId"]: result for result in report["results"]}
        for caseId in sorted(set(results) - set(casesById)):
            problems.append(f"{caseId}: {adapter}: case is not in the corpus")
        for caseId, case in casesById.items():
            applicable = report["profile"] in corpus.applicable_profiles(case)
            result = results.get(caseId)
            if result is None:
                if applicable:
                    problems.append(f"{caseId}: {adapter}: applicable case is missing from the report")
                continue
            status = result["status"]
            if applicable and status != PASSED:
                problems.append(f"{caseId}: {adapter}: status {status} {result.get('reason', '')}".rstrip())
            elif not applicable and status != NOT_APPLICABLE:
                problems.append(f"{caseId}: {adapter}: status {status} for a case its profile does not require")
    for caseId, case in casesById.items():
        observed: list[tuple[str, dict[str, dict[str, Any]]]] = []
        for report in reports:
            result = next((r for r in report["results"] if r["caseId"] == caseId), None)
            if result is not None and result["status"] == PASSED and result["observations"] is not None:
                observed.append((report["adapter"], {o["commandId"]: o for o in result["observations"]}))
        if len(observed) > 1:
            problems.extend(_base_differences(caseId, case, observed))
    return problems


def _base_differences(caseId: str, case: dict[str, Any],
                      observed: list[tuple[str, dict[str, dict[str, Any]]]]) -> list[str]:
    """Compare base-assertion targets across the reports that executed ``caseId``."""
    baseline = observed[0][0]
    differences: list[str] = []
    for raw in case["assertions"]:
        assertion = Assertion(path=raw["path"], op=raw["op"], value=raw.get("value"))
        values: list[object] = []
        for adapter, byCommand in observed:
            observation = byCommand.get(raw["at"], {})
            try:
                assert_observation(observation, assertion)
            except AssertionMismatch as mismatch:
                differences.append(f"{caseId}: {adapter}: {raw['at']}{mismatch.pointer}: {mismatch.detail}")
            values.append(resolve_pointer(observation, raw["path"]))
        if raw["op"] != "equals" or not values:
            continue
        for (adapter, _), value in zip(observed[1:], values[1:], strict=True):
            difference = json_difference(values[0], value, raw["path"])
            if difference is not None:
                differences.append(f"{caseId}: {baseline} vs {adapter}: {raw['at']}: {difference}")
    return differences
