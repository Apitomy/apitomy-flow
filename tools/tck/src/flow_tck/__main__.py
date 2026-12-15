"""Command-line entry point: ``python -m flow_tck {validate,inventory,run,interchange,compare,legacy}``.

Exit codes: 0 success, 1 conformance/validation failure, 2 usage or configuration error.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from flow_tck.corpus import CorpusError, load_corpus
from flow_tck.coverage import coverage_metrics, metric_problems, render_metrics
from flow_tck.interchange import render_interchange_summary, run_interchange, write_interchange_report
from flow_tck.inventory import inventory_sources, validate_inventory
from flow_tck.legacy import check_legacy_cases, write_legacy_cases
from flow_tck.process import DEFAULT_TIMEOUT
from flow_tck.report import compare_reports, render_summary, write_reports
from flow_tck.runner import ConfigError, load_adapter_configs, run_cases

#: Repository root discovered from the package location (tools/tck/src/flow_tck), never the caller's cwd.
REPO_ROOT: Path = Path(__file__).resolve().parents[4]
DEFAULT_ROOT: Path = REPO_ROOT / "conformance" / "tck" / "v1"
DEFAULT_CONFIG: Path = REPO_ROOT / ".tck" / "adapters.json"
DEFAULT_REPORT_DIR: Path = REPO_ROOT / ".tck" / "reports"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="flow-tck", description="Apitomy Flow conformance kit runner.")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="validate the corpus contract")
    validate.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="corpus root (manifest directory)")
    inventory = commands.add_parser("inventory", help="check the migration map against native tests")
    inventory.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    inventory.add_argument("--strict", action="store_true",
                           help="release gate: pending records, zero-case required capabilities and a shared share "
                                "below target fail")
    inventory.add_argument("--json", type=Path, default=None, help="write the coverage metrics as JSON")
    run = commands.add_parser("run", help="run cases against configured adapters")
    run.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    run.add_argument("--adapter", action="append", default=[], help="adapter ID to run (repeatable; default all)")
    run.add_argument("--case", default=None, help="case ID glob")
    run.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR)
    run.add_argument("--adapter-config", type=Path, default=DEFAULT_CONFIG)
    run.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="per-request timeout in seconds")
    run.add_argument("--strict", action="store_true",
                     help="release gate: reject pending inventory and uncovered required categories")
    interchange = commands.add_parser("interchange", help="export runtime wire from one adapter, resume in another")
    interchange.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    interchange.add_argument("--from", dest="source", required=True, help="exporting adapter ID")
    interchange.add_argument("--to", dest="target", required=True, help="importing adapter ID")
    interchange.add_argument("--case", default=None, help="case ID glob")
    interchange.add_argument("--report-dir", type=Path, default=DEFAULT_REPORT_DIR)
    interchange.add_argument("--adapter-config", type=Path, default=DEFAULT_CONFIG)
    interchange.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="per-request timeout in seconds")
    compare = commands.add_parser("compare", help="compare observations across JSON reports")
    compare.add_argument("reports", nargs="+", type=Path)
    compare.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="corpus the reports claim to have run")
    legacy = commands.add_parser("legacy", help="regenerate or check cases migrated from conformance/*.json")
    legacy.add_argument("--conformance", type=Path, default=REPO_ROOT / "conformance",
                        help="legacy conformance directory")
    legacy.add_argument("--write", action="store_true", help="rewrite the generated cases and manifest IDs")
    return parser


def _strict_problems(root: Path) -> list[str]:
    """Release-gate problems: inventory issues (including pending) and required categories without cases."""
    corpus = load_corpus(root)
    problems = [f"inventory {problem.kind}: {problem.sourceId}: {problem.message}"
                for problem in validate_inventory(corpus, inventory_sources(REPO_ROOT))]
    covered = {entry["category"] for entry in corpus.manifest["caseFiles"] if entry["caseIds"]}
    problems.extend(f"required category '{category}' has no cases"
                    for category in corpus.manifest["requiredCategories"] if category not in covered)
    problems.extend(metric_problems(coverage_metrics(corpus)))
    problems.extend(f"deviation '{deviation['id']}' names no cases"
                    for deviation in corpus.deviations["deviations"] if not deviation["caseIds"])
    return problems


def _interchange(args: argparse.Namespace) -> int:
    """Run one interchange direction and return its exit code."""
    corpus = load_corpus(args.root)
    configs = {config.id: config for config in load_adapter_configs(args.adapter_config, REPO_ROOT)}
    unknown = sorted({args.source, args.target} - set(configs))
    if unknown:
        raise ConfigError(f"adapters {unknown} are not in adapter config {args.adapter_config}")
    report = run_interchange(corpus, configs[args.source], configs[args.target], args.case, timeout=args.timeout)
    write_interchange_report(report, args.report_dir)
    print(render_interchange_summary(report))
    return 0 if report.passed else 1


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return its exit code."""
    args = _parser().parse_args(argv)
    try:
        if args.command == "validate":
            corpus = load_corpus(args.root)
            print(f"corpus valid: {len(corpus.cases)} cases, digest {corpus.digest}")
            return 0
        if args.command == "inventory":
            corpus = load_corpus(args.root)
            problems = validate_inventory(corpus, inventory_sources(REPO_ROOT))
            blocking = [p for p in problems if args.strict or p.kind != "pending"]
            for problem in problems:
                print(f"{problem.kind}: {problem.sourceId}: {problem.message}")
            metrics = coverage_metrics(corpus)
            print(render_metrics(metrics))
            if args.json is not None:
                args.json.parent.mkdir(parents=True, exist_ok=True)
                args.json.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
            gate = metric_problems(metrics) if args.strict else []
            for gateProblem in gate:
                print(f"STRICT {gateProblem}")
            print(f"{len(problems)} inventory problems ({len(blocking)} blocking)")
            return 1 if blocking or gate else 0
        if args.command == "legacy":
            if args.write:
                for written in write_legacy_cases(args.conformance):
                    print(f"wrote {written}")
                return 0
            drift = check_legacy_cases(args.conformance)
            for driftProblem in drift:
                print(driftProblem)
            print(f"{len(drift)} legacy drift problems")
            return 1 if drift else 0
        if args.command == "compare":
            reports = [json.loads(path.read_text(encoding="utf-8")) for path in args.reports]
            differences = compare_reports(reports, load_corpus(args.root))
            for difference in differences:
                print(difference)
            print(f"{len(differences)} comparison problems")
            return 1 if differences else 0
        if args.command == "interchange":
            return _interchange(args)
        corpus = load_corpus(args.root)
        configs = load_adapter_configs(args.adapter_config, REPO_ROOT)
        if args.adapter:
            unknown = sorted(set(args.adapter) - {config.id for config in configs})
            if unknown:
                raise ConfigError(f"adapters {unknown} are not in adapter config {args.adapter_config}")
            configs = [config for config in configs if config.id in args.adapter]
        report = run_cases(corpus, configs, args.case, timeout=args.timeout)
        write_reports(report, args.report_dir)
        print(render_summary(report))
        ok = report.passed
        if args.strict:
            strictProblems = _strict_problems(args.root)
            for strictProblem in strictProblems:
                print(f"STRICT {strictProblem}")
            ok = ok and not strictProblems
        return 0 if ok else 1
    except CorpusError as error:
        print(error, file=sys.stderr)
        return 1
    except (ConfigError, OSError, json.JSONDecodeError) as error:
        print(f"flow-tck: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
