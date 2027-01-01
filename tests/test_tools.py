#!/usr/bin/env python3
"""Unit tests for the suite traceability, coverage and matrix tools.

Run with `python3 -m unittest discover -s tests -p "test_*.py"` from the
repository root.
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import clauses  # noqa: E402
import coverage  # noqa: E402
import matrix  # noqa: E402
import validate  # noqa: E402

SANDBOX = """= Example

== Introduction

=== Conformance

A conforming reader SHALL read every construct.

== Terms and definitions

=== term
a word SHALL NOT count as a requirement here.

== Headings

=== The node

==== Purpose

The node is the unit.

==== Implementation notes

1. A conforming reader SHALL represent every construct
   as a node of the graph.
2. A conforming reader SHALL report a diagnostic.

[source,text]
----
~~ Not a heading
A conforming reader SHALL NOT parse this listing as a requirement.
----

== Bibliography

* [[[ex,Example]]] Example
"""


class ClausesTest(unittest.TestCase):
    def test_parse_document_indexes_clauses_and_shall_statements(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "document.adoc"
            path.write_text(SANDBOX)
            clauses_list, statements = clauses.parse_document(path, "doc", {})
        ids = [entry["id"] for entry in clauses_list]
        self.assertIn("doc#conformance", ids)
        self.assertIn("doc#the-node", ids)
        self.assertNotIn("doc#terms-and-definitions", ids)
        self.assertNotIn("doc#bibliography", ids)
        self.assertNotIn("doc#not-a-heading", ids)
        self.assertNotIn("doc#purpose", ids)
        self.assertNotIn("doc#implementation-notes", ids)
        by_clause: dict[str, list[str]] = {}
        for statement in statements:
            by_clause.setdefault(statement["clause"], []).append(statement["text"])
        self.assertEqual(by_clause["doc#conformance"], ["A conforming reader SHALL read every construct."])
        self.assertEqual(len(by_clause["doc#the-node"]), 2)
        self.assertTrue(
            by_clause["doc#the-node"][0].startswith("A conforming reader SHALL represent every construct as a node")
        )
        self.assertNotIn(
            "A conforming reader SHALL NOT parse this listing as a requirement.",
            [text for texts in by_clause.values() for text in texts],
        )
        self.assertNotIn("doc#term", by_clause)

    def test_alias_renames_the_clause_id_of_its_heading(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "document.adoc"
            path.write_text(SANDBOX)
            aliases = {("doc", "headings"): "heading"}
            clauses_list, _ = clauses.parse_document(path, "doc", aliases)
        ids = [entry["id"] for entry in clauses_list]
        self.assertIn("doc#heading", ids)
        self.assertNotIn("doc#headings", ids)

    def test_missing_heading_is_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "document.adoc"
            path.write_text("# empty\n")
            with self.assertRaises(clauses.CrosswalkError):
                clauses.parse_document(path, "doc", {})

    def test_repository_aliases_resolve_in_the_crosswalk(self):
        overrides, aliases = clauses.load_aliases()
        self.assertEqual(overrides["interchange"], "sources/ext-interchange/document.adoc")
        self.assertEqual(aliases[("core-1", "headings")], "heading")
        self.assertEqual(aliases[("interchange", "the-profile-class")], "profile-manifest")


class CoverageTest(unittest.TestCase):
    def test_ratio_rounds_and_handles_zero_denominator(self):
        self.assertEqual(coverage.ratio(1, 3), 0.3333)
        self.assertEqual(coverage.ratio(0, 0), 1.0)

    def test_repository_coverage_is_current_and_meets_targets(self):
        report, problems = coverage.build_report()
        self.assertEqual(problems, [])
        policy = coverage.load_policy()
        self.assertEqual(coverage.check_targets(report, policy), [])
        self.assertEqual(coverage.check_report_freshness(report), [])
        self.assertEqual(report["cases"], 686)
        self.assertEqual(report["clause_coverage"], coverage.ratio(
            report["covered_clauses"], report["clauses"]
        ))
        self.assertEqual(report["shall_coverage"], coverage.ratio(
            report["covered_shall"], report["shall_statements"]
        ))
        self.assertEqual(
            set(report["documents"]),
            {
                "core-0", "core-1", "core-2", "ext-model", "ext-surfaces",
                "ext-projections", "ext-templates", "ext-rules", "ext-types",
                "ext-security", "ext-annotation", "ext-domains", "ext-change",
                "ext-collection", "r7", "interchange",
            },
        )
        self.assertTrue(any(
            document["uncovered_clauses"]
            for document in report["documents"].values()
        ))

    def test_a_lowered_target_fails(self):
        report, _ = coverage.build_report()
        policy = coverage.load_policy()
        policy = copy.deepcopy(policy)
        policy["documents"]["core-1"]["shall_coverage"] = 0.99
        problems = coverage.check_targets(report, policy)
        self.assertTrue(any("core-1" in problem and "below the target" in problem for problem in problems))


class ProposedCorpusTest(unittest.TestCase):
    def test_proposed_compliance_corpus_is_complete(self):
        from jsonschema import Draft202012Validator

        schema = json.loads((ROOT / "schema" / "case.schema.json").read_text())
        problems: list[str] = []
        count = validate.validate_proposed(Draft202012Validator(schema), problems)
        self.assertEqual(count, 29)
        self.assertEqual(problems, [])


class MatrixTest(unittest.TestCase):
    def test_parse_result_from_json_classes_and_binding_result(self):
        classes = matrix.parse_result(
            '{"classes": {"reader": {"passed": 25, "failed": 0}, "engine": {"passed": 527, "failed": 0}}}'
        )
        self.assertEqual(classes["reader"], {"passed": 25, "failed": 0})
        self.assertEqual(classes["engine"], {"passed": 527, "failed": 0})
        binding = matrix.parse_result('{"ok": true, "passed": 527, "failed": 0}')
        self.assertEqual(binding, {"engine": {"passed": 527, "failed": 0}})

    def test_parse_result_from_cli_text(self):
        text = (
            "class: reader\n"
            "0 failed, 25 passed\n"
            "class: evaluator\n"
            "FAIL core-1/x/001 (core-1#x)\n"
            "1 failed, 48 passed\n"
        )
        classes = matrix.parse_result(text)
        self.assertEqual(classes["reader"], {"passed": 25, "failed": 0})
        self.assertEqual(classes["evaluator"], {"passed": 48, "failed": 1})

    def test_repository_matrix_matches_the_suite(self):
        data = matrix.load_matrix()
        self.assertEqual(matrix.check_matrix(data), [])
        summary = matrix.suite_summary()
        self.assertEqual(data["suite"]["cases"], summary["cases"])
        self.assertEqual(data["suite"]["classes"], summary["classes"])
        self.assertEqual(data["suite"]["digest"], summary["digest"])
        markdown = matrix.render_markdown(data)
        for name in matrix.RUNTIME_NAMES:
            self.assertEqual(markdown.count(f"| `{name}` |"), 1)
        self.assertEqual(
            [runtime["name"] for runtime in data["runtimes"]],
            list(matrix.RUNTIME_NAMES),
        )

    def test_all_four_runtime_rows_are_required(self):
        data = copy.deepcopy(matrix.load_matrix())
        data["runtimes"] = [
            runtime
            for runtime in data["runtimes"]
            if runtime["name"] != "selagraph-ruby"
        ]
        problems = matrix.check_matrix(data)
        self.assertTrue(
            any("selagraph-ruby" in problem and "no row" in problem for problem in problems)
        )

    def test_runtime_identity_and_version_are_checked(self):
        data = copy.deepcopy(matrix.load_matrix())
        data["runtimes"][0]["repository"] = "selagraph/other"
        self.assertTrue(
            any("repository" in problem for problem in matrix.check_matrix(data))
        )
        data = copy.deepcopy(matrix.load_matrix())
        data["runtimes"][0]["kind"] = "binding"
        self.assertTrue(
            any("kind" in problem for problem in matrix.check_matrix(data))
        )
        data = copy.deepcopy(matrix.load_matrix())
        data["runtimes"][1]["runtime_version"] = None
        self.assertTrue(
            any("runtime version" in problem for problem in matrix.check_matrix(data))
        )

    def test_release_version_parsers(self):
        self.assertEqual(
            matrix.latest_engine_release(
                {"crate": {"max_stable_version": "0.0.21"}, "versions": []}
            ),
            "0.0.21",
        )
        self.assertEqual(
            matrix.latest_engine_release(
                {
                    "crate": {},
                    "versions": [
                        {"num": "0.0.20"},
                        {"num": "0.0.21"},
                        {"num": "0.0.22", "yanked": True},
                    ],
                }
            ),
            "0.0.21",
        )
        self.assertEqual(
            matrix.latest_python_release({"info": {"version": "0.0.8"}}), "0.0.8"
        )
        self.assertEqual(
            matrix.latest_ruby_release(
                [
                    {"number": "0.0.9"},
                    {"number": "0.0.10"},
                    {"number": "0.1.0.pre", "prerelease": True},
                ]
            ),
            "0.0.10",
        )
        self.assertEqual(
            matrix.latest_npm_release({"dist-tags": {"latest": "0.0.8"}}), "0.0.8"
        )

    def test_release_drift_fails(self):
        data = matrix.load_matrix()
        latest = {
            runtime["name"]: runtime["runtime_version"]
            for runtime in data["runtimes"]
        }
        self.assertEqual(matrix.check_releases(data, latest), [])
        drifted = dict(latest, **{"selagraph-py": "9.9.9"})
        problems = matrix.check_releases(data, drifted)
        self.assertTrue(
            any("selagraph-py" in problem and "latest published" in problem for problem in problems)
        )
        drifted = dict(latest, **{"selagraph-rs": "99.99.99"})
        problems = matrix.check_releases(data, drifted)
        self.assertTrue(
            any("selagraph-rs" in problem and "engine" in problem for problem in problems)
        )

    def test_latest_releases_reads_every_source(self):
        payloads = {
            matrix.RELEASES["selagraph-rs"][1]: {
                "crate": {"max_stable_version": "0.0.21"}
            },
            matrix.RELEASES["selagraph-py"][1]: {"info": {"version": "0.0.8"}},
            matrix.RELEASES["selagraph-ruby"][1]: [{"number": "0.0.9"}],
            matrix.RELEASES["selagraph-ts"][1]: {
                "dist-tags": {"latest": "0.0.8"}
            },
        }
        self.assertEqual(
            matrix.latest_releases(lambda url: payloads[url]),
            {
                "selagraph-rs": "0.0.21",
                "selagraph-py": "0.0.8",
                "selagraph-ruby": "0.0.9",
                "selagraph-ts": "0.0.8",
            },
        )

    def test_stale_suite_digest_fails(self):
        data = copy.deepcopy(matrix.load_matrix())
        data["suite"]["digest"] = "sha3-256:" + "0" * 64
        problems = matrix.check_matrix(data)
        self.assertTrue(any("digest is stale" in problem for problem in problems))

    def test_wrong_status_and_count_fail(self):
        data = copy.deepcopy(matrix.load_matrix())
        runtime = data["runtimes"][0]
        runtime["status"] = "fail"
        problems = matrix.check_matrix(data)
        self.assertTrue(any("status" in problem for problem in problems))
        data = copy.deepcopy(matrix.load_matrix())
        data["runtimes"][0]["classes"]["engine"]["passed"] -= 1
        problems = matrix.check_matrix(data)
        self.assertTrue(any("cases" in problem for problem in problems))


if __name__ == "__main__":
    unittest.main()
