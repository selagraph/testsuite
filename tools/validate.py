#!/usr/bin/env python3
"""Validate the Selagraph conformance suite.

Checks the manifest, the layout (one directory under cases/ per document of
the manifest), every case against schema/case.schema.json, the uniqueness and
the prefix of every identifier, and that every schema a case names exists
under schemas/. Exit status is 0 when the suite is well-formed and 1 otherwise.

Every runtime runs this before its own runner, so a malformed case never
reaches an engine. The case format is Selagraph R8, Conformance suite.
"""

import json
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    problems = []
    manifest = yaml.safe_load((ROOT / "manifest.yaml").read_text())
    documents = set(manifest.get("documents", []))
    schema = json.loads((ROOT / "schema" / "case.schema.json").read_text())
    validator = Draft202012Validator(schema)
    ids = set()

    for file in sorted((ROOT / "cases").rglob("*.yaml")):
        document = file.parent.name
        if document not in documents:
            problems.append(f"{file.relative_to(ROOT)}: directory {document} is not in the manifest")
        data = yaml.safe_load(file.read_text()) or {}
        for case in data.get("cases", []):
            for error in validator.iter_errors(case):
                problems.append(f"{file.relative_to(ROOT)}: {error.message} at {list(error.path)}")
            case_id = case.get("id", "")
            if case_id in ids:
                problems.append(f"{file.relative_to(ROOT)}: duplicate id {case_id}")
            ids.add(case_id)
            if not case_id.startswith(f"{document}/{file.stem}/"):
                problems.append(f"{file.relative_to(ROOT)}: id {case_id} does not start with {document}/{file.stem}/")
            if not str(case.get("clause", "")).startswith(f"{document}#"):
                problems.append(f"{file.relative_to(ROOT)}: clause {case.get('clause')} does not name {document}")
            for name in case.get("schemas", []):
                if not (ROOT / "schemas" / name).exists():
                    problems.append(f"{file.relative_to(ROOT)}: schema {name} does not exist under schemas/")
            # An evaluate case names its expression, unless it evaluates the
            # expressions the document itself writes (an expression value, an
            # interpolation): then expect names where the values land.
            if case.get("kind") == "evaluate" and "expr" not in case and "value" in case.get("expect", {}):
                problems.append(f"{file.relative_to(ROOT)}: evaluate case {case_id} has no expr")
            if case.get("kind") == "project" and "target" not in case:
                problems.append(f"{file.relative_to(ROOT)}: project case {case_id} has no target")

    samples = sorted((ROOT / "samples").glob("*.sel"))
    if not samples:
        problems.append("samples/: no sample documents")
    for sample in samples:
        if not sample.read_text().strip():
            problems.append(f"{sample.relative_to(ROOT)}: empty sample")

    for problem in problems:
        print("FAIL", problem)
    print(f"{len(ids)} cases, {len(samples)} samples, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
