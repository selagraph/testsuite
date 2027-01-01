#!/usr/bin/env python3
"""Generate the clause and SHALL coverage report of the conformance suite.

The report joins the locked clause/SHALL crosswalk (`traceability/clauses.yaml`
and `traceability/shall.yaml`) with the cases under `cases/`:

* every clause maps to the test cases that name it, and to the SHALL
  statements it carries;
* every document reports its clause coverage (clauses with at least one case),
  SHALL coverage (SHALL statements whose clause has a case), and SHALL-clause
  coverage;
* the uncovered clauses, the uncovered SHALL-bearing clauses and the uncovered
  SHALL statements are listed in full;
* the per-document minimum coverage thresholds of
  `traceability/coverage-policy.yaml` are enforced.

`traceability/coverage.yaml` is the machine-readable report;
`traceability/coverage.md` is its human-readable form. Both are generated and
checked in; CI runs `--check`, which fails when the report is stale or a
document is below its target.

Usage:

    python3 tools/coverage.py            # regenerate the report
    python3 tools/coverage.py --check    # verify freshness and thresholds
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def load_yaml(text: str):
    return yaml.load(text, Loader=LOADER)

ROOT = Path(__file__).resolve().parent.parent
TRACEABILITY = ROOT / "traceability"
CLAUSES_FILE = TRACEABILITY / "clauses.yaml"
SHALL_FILE = TRACEABILITY / "shall.yaml"
POLICY_FILE = TRACEABILITY / "coverage-policy.yaml"
REPORT_YAML = TRACEABILITY / "coverage.yaml"
REPORT_MD = TRACEABILITY / "coverage.md"

METRICS = ("clause_coverage", "shall_coverage", "shall_clause_coverage")


class CoverageError(Exception):
    """A malformed policy or report configuration."""


def load_policy(path: Path = POLICY_FILE) -> dict:
    if not path.is_file():
        raise CoverageError(f"{path.relative_to(ROOT)}: the coverage policy is missing")
    policy = load_yaml(path.read_text()) or {}
    if not isinstance(policy.get("documents"), dict) or not policy["documents"]:
        raise CoverageError(f"{path.relative_to(ROOT)}: the policy has no documents")
    return policy


def load_crosswalk():
    if not CLAUSES_FILE.is_file():
        raise CoverageError(f"{CLAUSES_FILE.relative_to(ROOT)}: the clause crosswalk is missing")
    if not SHALL_FILE.is_file():
        raise CoverageError(f"{SHALL_FILE.relative_to(ROOT)}: the SHALL crosswalk is missing")
    clauses = load_yaml(CLAUSES_FILE.read_text()) or {}
    shall = load_yaml(SHALL_FILE.read_text()) or {}
    return clauses, shall


def load_cases() -> dict[str, list[str]]:
    """Clause -> sorted test identifiers of the cases that name it."""
    mapping: dict[str, list[str]] = {}
    for file in sorted((ROOT / "cases").rglob("*.yaml")):
        data = load_yaml(file.read_text()) or {}
        for case in data.get("cases", []):
            clause = case.get("clause")
            case_id = case.get("id")
            if isinstance(clause, str) and isinstance(case_id, str):
                mapping.setdefault(clause, []).append(case_id)
    for case_ids in mapping.values():
        case_ids.sort()
    return mapping


def excluded_clauses(crosswalk: dict, policy: dict) -> set[str]:
    excluded: set[str] = set()
    rules = policy.get("excluded") or []
    if isinstance(rules, dict):
        rules = [rules]
    for rule in rules:
        if not isinstance(rule, dict):
            raise CoverageError("coverage-policy.yaml: an `excluded` entry is not a mapping")
        suffix = rule.get("suffix")
        clause = rule.get("clause")
        if suffix and clause:
            raise CoverageError("coverage-policy.yaml: an exclusion names both `suffix` and `clause`")
        if not suffix and not clause:
            raise CoverageError("coverage-policy.yaml: an exclusion names neither `suffix` nor `clause`")
        for document in crosswalk.get("documents", {}).values():
            for entry in document.get("clauses", []):
                identifier = entry["id"]
                if (suffix and identifier.endswith(suffix)) or identifier == clause:
                    excluded.add(identifier)
    return excluded


def ratio(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 1.0


def build_report() -> tuple[dict, list[str]]:
    clauses, shall = load_crosswalk()
    policy = load_policy()
    manifest = load_yaml((ROOT / "manifest.yaml").read_text()) or {}
    cases = load_cases()
    statements = shall.get("statements", [])
    shall_by_clause: dict[str, list[str]] = {}
    statements_by_clause: dict[str, list[dict]] = {}
    for statement in statements:
        clause = statement["clause"]
        shall_by_clause.setdefault(clause, []).append(statement["id"])
        statements_by_clause.setdefault(clause, []).append(statement)

    excluded = excluded_clauses(clauses, policy)
    document_names = list(clauses.get("documents", {}).keys())
    missing_documents = [doc for doc in manifest.get("documents", []) if doc not in document_names]
    problems: list[str] = []
    for document in missing_documents:
        problems.append(f"{document}: the clause crosswalk has no clauses for the manifest document")
    targets = policy.get("documents", {})
    for document in document_names:
        if document not in targets:
            problems.append(f"coverage-policy.yaml: no target for document {document}")

    totals = {
        "cases": sum(len(ids) for ids in cases.values()),
        "clauses": 0,
        "covered_clauses": 0,
        "shall_statements": 0,
        "covered_shall": 0,
        "shall_clauses": 0,
        "covered_shall_clauses": 0,
    }
    report_documents: dict[str, dict] = {}
    for document, meta in clauses.get("documents", {}).items():
        entries = meta.get("clauses", [])
        covered = [entry for entry in entries if entry["id"] in cases]
        uncovered = [entry for entry in entries if entry["id"] not in cases]
        included = [entry for entry in entries if entry["id"] not in excluded]
        excluded_here = [entry for entry in entries if entry["id"] in excluded]
        shall_bearing = [
            entry for entry in included if shall_by_clause.get(entry["id"])
        ]
        covered_shall_bearing = [
            entry for entry in shall_bearing if entry["id"] in cases
        ]
        shall_total = sum(len(shall_by_clause.get(entry["id"], [])) for entry in included)
        shall_covered = sum(
            len(shall_by_clause.get(entry["id"], []))
            for entry in included
            if entry["id"] in cases
        )
        clause_coverage = ratio(len(covered), len(included))
        shall_coverage = ratio(shall_covered, shall_total)
        shall_clause_coverage = ratio(
            len(covered_shall_bearing), len(shall_bearing)
        )
        clause_map: dict[str, dict] = {}
        for entry in included:
            identifier = entry["id"]
            case_ids = cases.get(identifier, [])
            statement_ids = shall_by_clause.get(identifier, [])
            if not case_ids and not statement_ids:
                continue
            clause_map[identifier] = {
                "title": entry.get("title"),
                "cases": case_ids,
                "shall": statement_ids,
            }
        uncovered_shall = [
            statement["id"]
            for entry in shall_bearing
            if entry["id"] not in cases
            for statement in statements_by_clause[entry["id"]]
        ]
        report_documents[document] = {
            "source": meta.get("source"),
            "clauses": len(included),
            "covered_clauses": sum(
                1 for entry in included if entry["id"] in cases
            ),
            "clause_coverage": clause_coverage,
            "shall_statements": shall_total,
            "covered_shall": shall_covered,
            "shall_coverage": shall_coverage,
            "shall_clauses": len(shall_bearing),
            "covered_shall_clauses": len(covered_shall_bearing),
            "shall_clause_coverage": shall_clause_coverage,
            "excluded_clauses": [entry["id"] for entry in excluded_here],
            "uncovered_clauses": [entry["id"] for entry in uncovered if entry["id"] not in excluded],
            "uncovered_shall_clauses": [
                entry["id"] for entry in shall_bearing if entry["id"] not in cases
            ],
            "uncovered_shall": uncovered_shall,
            "clause_map": clause_map,
        }
        totals["clauses"] += len(included)
        totals["covered_clauses"] += sum(1 for entry in included if entry["id"] in cases)
        totals["shall_statements"] += shall_total
        totals["covered_shall"] += shall_covered
        totals["shall_clauses"] += len(shall_bearing)
        totals["covered_shall_clauses"] += len(covered_shall_bearing)

    report = {
        "suite": clauses.get("suite"),
        "edition": clauses.get("edition"),
        "docs_commit": clauses.get("docs_commit"),
        "cases": totals["cases"],
        "clauses": totals["clauses"],
        "covered_clauses": totals["covered_clauses"],
        "clause_coverage": ratio(totals["covered_clauses"], totals["clauses"]),
        "shall_statements": totals["shall_statements"],
        "covered_shall": totals["covered_shall"],
        "shall_coverage": ratio(totals["covered_shall"], totals["shall_statements"]),
        "shall_clauses": totals["shall_clauses"],
        "covered_shall_clauses": totals["covered_shall_clauses"],
        "shall_clause_coverage": ratio(
            totals["covered_shall_clauses"], totals["shall_clauses"]
        ),
        "excluded": policy.get("excluded", []),
        "targets": {
            document: {
                metric: targets.get(document, {}).get(metric)
                for metric in METRICS
            }
            for document in document_names
            if document in targets
        },
        "documents": report_documents,
    }
    return report, problems


def render_yaml(report: dict) -> str:
    header = (
        "# Selagraph conformance suite - clause and SHALL coverage report.\n"
        "# Generated by tools/coverage.py from traceability/clauses.yaml,\n"
        "# traceability/shall.yaml and cases/; do not edit by hand.\n"
        "# Regenerate with: python3 tools/coverage.py\n"
    )
    return header + yaml.safe_dump(
        report, sort_keys=False, allow_unicode=True, width=1000
    )


def percent(value: float) -> str:
    return f"{value * 100:.1f}%"


def render_markdown(report: dict, policy: dict) -> str:
    lines: list[str] = []
    lines.append("# Conformance coverage report")
    lines.append("")
    lines.append(
        "Generated by `tools/coverage.py` from the clause and SHALL crosswalk "
        "(`traceability/clauses.yaml`, `traceability/shall.yaml`) and the cases "
        "under `cases/`. Do not edit by hand; run `python3 tools/coverage.py`."
    )
    lines.append("")
    lines.append(f"- Suite: `{report['suite']}` (edition {report['edition']})")
    lines.append(f"- Specification source: selagraph/docs at `{report['docs_commit']}`")
    lines.append(f"- Cases: {report['cases']}")
    lines.append(
        f"- Clauses: {report['clauses']} ({report['covered_clauses']} covered, "
        f"{percent(report['clause_coverage'])})"
    )
    lines.append(
        f"- SHALL statements: {report['shall_statements']} "
        f"({report['covered_shall']} covered, {percent(report['shall_coverage'])})"
    )
    lines.append(
        f"- SHALL-bearing clauses: {report['shall_clauses']} "
        f"({report['covered_shall_clauses']} covered, "
        f"{percent(report['shall_clause_coverage'])})"
    )
    excluded = report.get("excluded") or []
    if excluded:
        lines.append("")
        lines.append("Excluded from the coverage target:")
        for rule in excluded:
            if isinstance(rule, dict):
                what = rule.get("suffix") or rule.get("clause")
                lines.append(f"- `{what}` — {rule.get('reason', '')}")
    lines.append("")
    lines.append("## Per-document coverage and targets")
    lines.append("")
    lines.append(
        "| Document | Clauses | Clause coverage | SHALL statements | SHALL coverage | "
        "SHALL clauses | SHALL-clause coverage | Targets (clause / SHALL / SHALL-clause) |"
    )
    lines.append("|---|---|---|---|---|---|---|---|")
    targets = policy.get("documents", {})
    labels = {
        "clause_coverage": "clause",
        "shall_coverage": "SHALL",
        "shall_clause_coverage": "SHALL-clause",
    }
    for document, data in report["documents"].items():
        target = targets.get(document, {})
        target_text = " / ".join(
            f"{labels[metric]}: {target[metric]:.2f}"
            if target.get(metric) is not None
            else f"{labels[metric]}: -"
            for metric in METRICS
        )
        lines.append(
            f"| `{document}` | {data['clauses']} | {percent(data['clause_coverage'])} | "
            f"{data['shall_statements']} | {percent(data['shall_coverage'])} | "
            f"{data['shall_clauses']} | {percent(data['shall_clause_coverage'])} | "
            f"{target_text} |"
        )
    lines.append("")
    lines.append("## Uncovered clauses")
    lines.append("")
    for document, data in report["documents"].items():
        uncovered = data["uncovered_clauses"]
        lines.append(
            f"### `{document}` — {len(uncovered)} uncovered clause(s)"
        )
        lines.append("")
        if uncovered:
            lines.append(", ".join(f"`{clause}`" for clause in uncovered))
        else:
            lines.append("Every clause has at least one case.")
        lines.append("")
    lines.append("## Uncovered SHALL-bearing clauses")
    lines.append("")
    for document, data in report["documents"].items():
        uncovered = data["uncovered_shall_clauses"]
        if not uncovered:
            continue
        lines.append(f"### `{document}`")
        lines.append("")
        for clause in uncovered:
            statements = (
                data["clause_map"].get(clause, {}).get("shall", [])
            )
            lines.append(f"- `{clause}` ({len(statements)} SHALL)")
        lines.append("")
    lines.append("## Clauses mapped to cases")
    lines.append("")
    lines.append(
        "Every clause with a case or a SHALL statement is listed below with the "
        "cases that cover it and the SHALL statements it carries; the complete "
        "machine-readable mapping is in `traceability/coverage.yaml`."
    )
    lines.append("")
    for document, data in report["documents"].items():
        lines.append(f"### `{document}`")
        lines.append("")
        for clause, mapping in data["clause_map"].items():
            cases = ", ".join(f"`{case}`" for case in mapping["cases"]) or "—"
            shall = len(mapping["shall"])
            lines.append(
                f"- `{clause}` — cases: {cases}; SHALL statements: {shall}"
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def check_targets(report: dict, policy: dict) -> list[str]:
    problems: list[str] = []
    targets = policy.get("documents", {})
    for document, data in report["documents"].items():
        target = targets.get(document) or {}
        for metric in METRICS:
            minimum = target.get(metric)
            if minimum is None:
                continue
            try:
                minimum = float(minimum)
            except (TypeError, ValueError):
                problems.append(
                    f"coverage-policy.yaml: {document}.{metric} {minimum!r} is not a number"
                )
                continue
            actual = data[metric]
            if actual + 1e-9 < minimum:
                problems.append(
                    f"{document}: {metric} is {actual:.4f} ({percent(actual)}), "
                    f"below the target {minimum:.4f} ({percent(minimum)})"
                )
    return problems


def check_report_freshness(report: dict) -> list[str]:
    _, problems = build_report()
    if problems:
        return problems
    expected_yaml = render_yaml(report)
    if not REPORT_YAML.is_file() or REPORT_YAML.read_text() != expected_yaml:
        return [
            f"{REPORT_YAML.relative_to(ROOT)}: the coverage report is stale; "
            "run `python3 tools/coverage.py`"
        ]
    return []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the committed report is current and every document meets its target",
    )
    args = parser.parse_args(argv)
    try:
        report, problems = build_report()
        policy = load_policy()
        if args.check:
            problems.extend(check_report_freshness(report))
            problems.extend(check_targets(report, policy))
            for problem in problems:
                print("FAIL", problem)
            if problems:
                return 1
            print(
                f"coverage is current: {report['cases']} cases, "
                f"clause coverage {percent(report['clause_coverage'])}, "
                f"SHALL coverage {percent(report['shall_coverage'])}, "
                f"all {len(report['documents'])} documents meet their targets"
            )
            return 0
        for problem in problems:
            print("FAIL", problem)
        if problems:
            return 1
        TRACEABILITY.mkdir(parents=True, exist_ok=True)
        REPORT_YAML.write_text(render_yaml(report))
        REPORT_MD.write_text(render_markdown(report, policy))
        print(
            f"wrote {REPORT_YAML.relative_to(ROOT)} and {REPORT_MD.relative_to(ROOT)}: "
            f"{report['cases']} cases, clause coverage {percent(report['clause_coverage'])}, "
            f"SHALL coverage {percent(report['shall_coverage'])}"
        )
        return 0
    except CoverageError as error:
        print(f"coverage: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
