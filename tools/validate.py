#!/usr/bin/env python3
"""Validate the Selagraph conformance suite.

Checks the manifest and its documents, the layout (one directory under cases/
per document of the manifest, and every document given cases), every case
against schema/case.schema.json, the uniqueness and the prefix of every
identifier, the expectations each kind of case requires (diagnose codes,
project text or value, read node or inlines, evaluate value, values or a read
expectation), the schemas a case names, the model library index (every listed
model exists and its sha3-256 checksum matches its bytes, and every model file
is listed), the fixtures a case names (every fixture named in a case exists
under fixtures/, and every YAML, JSON and XML fixture parses), and the sample
corpus recursively (every sample is non-empty and every YAML, JSON and XML
sample parses).

Exit status is 0 when the suite is well-formed and 1 otherwise.

Every runtime runs this before its own runner, so a malformed case never
reaches an engine. The case format is Selagraph R8, Conformance suite.
"""

import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent

READ_KEYS = ("node", "title", "depth", "id", "locale", "slots", "inlines")

FIXTURE_PATH = re.compile(r'"(fixtures/[^"]+)"')


def validate_models(problems):
    """Every model in models/index.yaml exists with its checksum, and every
    model.selm under models/ is listed in the index."""
    index_path = ROOT / "models" / "index.yaml"
    if not index_path.exists():
        problems.append("models/index.yaml: the model index is missing")
        return
    index = yaml.safe_load(index_path.read_text()) or {}
    entries = index.get("models", [])
    listed = set()
    for entry in entries:
        module = entry.get("module", "")
        version = entry.get("version", "")
        path = entry.get("path", "")
        expected = f"models/{module}/{version}/model.selm"
        if path != expected:
            problems.append(
                f"models/index.yaml: {module} {version}: path {path!r} is not {expected!r}"
            )
        listed.add(path)
        checksum = str(entry.get("checksum", ""))
        if not checksum.startswith("sha3-256:"):
            problems.append(
                f"models/index.yaml: {module} {version}: checksum {checksum!r} is not sha3-256"
            )
        file = ROOT / path
        if not file.exists():
            problems.append(f"models/index.yaml: {path}: the model file does not exist")
            continue
        actual = "sha3-256:" + hashlib.sha3_256(file.read_bytes()).hexdigest()
        if actual != checksum:
            problems.append(
                f"models/index.yaml: {path}: checksum {checksum} does not match {actual}"
            )
    for file in sorted((ROOT / "models").glob("*/*/model.selm")):
        relative = file.relative_to(ROOT).as_posix()
        if relative not in listed:
            problems.append(f"{relative}: the model is not listed in models/index.yaml")


def validate_fixtures(problems):
    """Every fixture is non-empty; every YAML, JSON and XML fixture parses.
    Returns the number of fixture files."""
    fixtures = ROOT / "fixtures"
    if not fixtures.is_dir():
        return 0
    count = 0
    for file in sorted(fixtures.rglob("*")):
        if not file.is_file():
            continue
        count += 1
        relative = file.relative_to(ROOT)
        text = file.read_text()
        if not text.strip():
            problems.append(f"{relative}: empty fixture")
            continue
        suffix = file.suffix.lower()
        try:
            if suffix in (".yaml", ".yml"):
                yaml.safe_load(text)
            elif suffix == ".json":
                json.loads(text)
            elif suffix in (".xsd", ".xml"):
                ElementTree.fromstring(text)
        except Exception as error:  # noqa: BLE001 — report every parse failure
            problems.append(f"{relative}: the fixture does not parse: {error}")
    return count


def validate_samples(problems):
    """Every sample document is non-empty; every YAML, JSON and XML sample
    parses. The corpus is walked recursively, including samples/change/."""
    samples = sorted((ROOT / "samples").rglob("*.sel"))
    if not samples:
        problems.append("samples/: no sample documents")
    for sample in samples:
        if not sample.read_text().strip():
            problems.append(f"{sample.relative_to(ROOT)}: empty sample")
    for file in sorted((ROOT / "samples").rglob("*")):
        if not file.is_file():
            continue
        suffix = file.suffix.lower()
        relative = file.relative_to(ROOT)
        try:
            if suffix in (".yaml", ".yml"):
                yaml.safe_load(file.read_text())
            elif suffix == ".json":
                json.loads(file.read_text())
            elif suffix in (".xsd", ".xml"):
                ElementTree.fromstring(file.read_text())
        except Exception as error:  # noqa: BLE001 — report every parse failure
            problems.append(f"{relative}: the sample does not parse: {error}")
    return len(samples)


def main() -> int:
    problems = []
    manifest = yaml.safe_load((ROOT / "manifest.yaml").read_text()) or {}
    documents = manifest.get("documents", [])
    if not manifest.get("suite"):
        problems.append("manifest.yaml: no `suite` name")
    if not manifest.get("edition"):
        problems.append("manifest.yaml: no `edition`")
    if not documents:
        problems.append("manifest.yaml: no `documents`")
    schema = json.loads((ROOT / "schema" / "case.schema.json").read_text())
    validator = Draft202012Validator(schema)
    ids = set()
    covered = set()

    for file in sorted((ROOT / "cases").rglob("*.yaml")):
        relative = file.relative_to(ROOT)
        document = file.parent.name
        if document not in documents:
            problems.append(f"{relative}: directory {document} is not in the manifest")
        data = yaml.safe_load(file.read_text()) or {}
        cases = data.get("cases", [])
        if not isinstance(cases, list) or not cases:
            problems.append(f"{relative}: no cases")
            continue
        for case in cases:
            for error in validator.iter_errors(case):
                problems.append(f"{relative}: {error.message} at {list(error.path)}")
            case_id = case.get("id", "")
            if case_id in ids:
                problems.append(f"{relative}: duplicate id {case_id}")
            ids.add(case_id)
            if not case_id.startswith(f"{document}/{file.stem}/"):
                problems.append(
                    f"{relative}: id {case_id} does not start with {document}/{file.stem}/"
                )
            if not str(case.get("clause", "")).startswith(f"{document}#"):
                problems.append(
                    f"{relative}: clause {case.get('clause')} does not name {document}"
                )
            covered.add(document)
            for name in case.get("schemas", []):
                if not (ROOT / "schemas" / name).exists():
                    problems.append(f"{relative}: schema {name} does not exist under schemas/")
            for fixture in FIXTURE_PATH.findall(str(case.get("input", ""))):
                if not (ROOT / fixture).is_file():
                    problems.append(f"{relative}: fixture {fixture} does not exist")
            kind = case.get("kind")
            expect = case.get("expect", {})
            if not isinstance(expect, dict):
                continue
            # Every kind states its expectation exactly.
            if kind == "diagnose":
                if "codes" not in expect:
                    problems.append(f"{relative}: diagnose case {case_id} has no codes")
                if "path" in expect and not (
                    isinstance(expect["path"], str)
                    or (
                        isinstance(expect["path"], list)
                        and all(isinstance(path, str) for path in expect["path"])
                    )
                ):
                    problems.append(f"{relative}: diagnose case {case_id} has a malformed path")
            elif kind == "project":
                if "target" not in case:
                    problems.append(f"{relative}: project case {case_id} has no target")
                if "text" not in expect and "value" not in expect:
                    problems.append(
                        f"{relative}: project case {case_id} expects neither text nor value"
                    )
                if case.get("target") == "diff" and "base" not in case:
                    problems.append(
                        f"{relative}: project case {case_id} with target diff has no base"
                    )
            elif kind == "read":
                if "node" not in expect and "inlines" not in expect:
                    problems.append(
                        f"{relative}: read case {case_id} expects neither node nor inlines"
                    )
            elif kind == "evaluate":
                # An evaluate case names its expression, unless it evaluates the
                # expressions the document itself writes (an expression value, an
                # interpolation): then expect names where the values land.
                if "expr" in case:
                    if "value" not in expect:
                        problems.append(
                            f"{relative}: evaluate case {case_id} with expr has no value"
                        )
                elif "values" in expect:
                    pass
                elif not ("node" in expect or "inlines" in expect):
                    problems.append(
                        f"{relative}: evaluate case {case_id} has no expr, values, node or inlines"
                    )

    missing = [document for document in documents if document not in covered]
    for document in missing:
        problems.append(f"manifest document {document}: no cases")

    validate_models(problems)
    validate_fixtures(problems)
    sample_count = validate_samples(problems)

    for problem in problems:
        print("FAIL", problem)
    print(f"{len(ids)} cases, {sample_count} samples, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
