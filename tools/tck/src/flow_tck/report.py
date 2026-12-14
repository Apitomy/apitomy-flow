"""Write TCK run reports: JSON (with all observations), JUnit XML and a human-readable summary."""

import json
import xml.etree.ElementTree as ElementTree
from dataclasses import asdict
from pathlib import Path
from typing import Any

from flow_tck.assertions import json_difference
from flow_tck.runner import ERROR, FAILED, NOT_APPLICABLE, AdapterReport, RunReport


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


def compare_reports(reports: list[dict[str, Any]]) -> list[str]:
    """Return per-case observation differences between JSON reports for cases executed by every report."""
    differences: list[str] = []
    byCase = [{result["caseId"]: result for result in report["results"] if result["observations"] is not None}
              for report in reports]
    shared = sorted(set.intersection(*(set(cases) for cases in byCase))) if byCase else []
    baseline = reports[0]["adapter"]
    for caseId in shared:
        expected = byCase[0][caseId]["observations"]
        for report, cases in zip(reports[1:], byCase[1:], strict=True):
            difference = json_difference(expected, cases[caseId]["observations"])
            if difference is not None:
                differences.append(f"{caseId}: {baseline} vs {report['adapter']}: {difference}")
    return differences
