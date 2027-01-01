#!/usr/bin/env python3
"""Validate the Selagraph conformance suite.

Checks the manifest and its documents, the layout (one directory under cases/
per document of the manifest, and every document given cases), every case
against schema/case.schema.json, the uniqueness and the prefix of every
identifier, the expectations each kind of case requires (diagnose codes,
project text or value, read node or inlines, evaluate value, values or a read
expectation, canonical canonical LML text and fixed point), the schemas a case
names and every schema fixture's parse, the model library index (every listed
model exists and its sha3-256 checksum matches its bytes, every model file is
listed, and every profile model's manifest matches its index metadata and
reserved namespace), the fixtures a case names (every fixture named in a case
exists under fixtures/, and every YAML, JSON and XML fixture parses — including
the interop document surface extensions), the proposed compliance-kit corpus
under proposed/compliance/ (case schema, identifiers and imported kit models;
see proposed/compliance/README.md), the canonical LML interchange
fixtures (every input/canonical pair canonicalizes to the expected bytes and
is a fixed point; every valid profile manifest matches the mirrored profile
model; every instance typed with a mirrored profile class names a class and
attributes the model declares; every malformed or mismatched manifest is
diagnosed with its expected code), and the clause/SHALL traceability crosswalk
(every case names a clause of the locked crosswalk `traceability/clauses.yaml`,
every SHALL statement of `traceability/shall.yaml` belongs to a clause, every
alias resolves, and with `--docs <path>` the crosswalk is fresh against the
specification sources), and the sample corpus recursively (every sample is non-empty and every
YAML, JSON and XML sample parses).

Exit status is 0 when the suite is well-formed and 1 otherwise.

Every runtime runs this before its own runner, so a malformed case never
reaches an engine. The case format is Selagraph R8, Conformance suite; the
canonical LML and profile interchange class is the canonical LML interchange
program (selagraph/selagraph#38, selagraph/testsuite#17).
"""

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).resolve().parent))
import canonical_lml  # noqa: E402
import clauses as clauses_tool  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TRACEABILITY = ROOT / "traceability"
CLAUSES_INDEX = TRACEABILITY / "clauses.yaml"
SHALL_INDEX = TRACEABILITY / "shall.yaml"

READ_KEYS = ("node", "title", "depth", "id", "locale", "slots", "inlines")

FIXTURE_PATH = re.compile(r'"(fixtures/[^"]+)"')
REQUIRE_PROFILE = re.compile(r'^require\s+"([^"]+)"', re.MULTILINE)


def fixture_path(value, relative, problems, label):
    """Resolve a fixture path named by a case and record it for coverage."""
    if not isinstance(value, str) or not value.startswith("fixtures/"):
        problems.append(f"{relative}: {label} {value!r} is not under fixtures/")
        return None
    candidate = (ROOT / value).resolve()
    try:
        candidate.relative_to(ROOT.resolve())
    except ValueError:
        problems.append(f"{relative}: {label} {value!r} escapes the suite root")
        return None
    if candidate.is_symlink() or not candidate.is_file():
        problems.append(f"{relative}: fixture {value} does not exist")
        return None
    return value


def validate_models(problems):
    """Every model in models/index.yaml exists with its checksum, and every
    model.selm under models/ is listed in the index. A profile model entry
    also declares its canonical LML manifest, licence and provenance, and
    the manifest agrees with the profile model and the reserved namespace."""
    index_path = ROOT / "models" / "index.yaml"
    if not index_path.exists():
        problems.append("models/index.yaml: the model index is missing")
        return
    index = yaml.safe_load(index_path.read_text()) or {}
    entries = index.get("models", [])
    listed = set()
    profile_manifests = set()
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
        profile = entry.get("profile")
        if profile is not None:
            validate_profile_model_entry(
                entry, profile, file, module, version, problems, profile_manifests
            )
    for file in sorted((ROOT / "models").glob("*/*/model.selm")):
        relative = file.relative_to(ROOT).as_posix()
        if relative not in listed:
            problems.append(f"{relative}: the model is not listed in models/index.yaml")
    for file in sorted((ROOT / "models").glob("*/*/manifest.lml")):
        relative = file.relative_to(ROOT).as_posix()
        if relative not in profile_manifests:
            problems.append(
                f"{relative}: the profile manifest is not listed in models/index.yaml"
            )


def validate_profile_model_entry(
    entry, profile, model_file, module, version, problems, profile_manifests
):
    """Validate one profile model entry: model and manifest are canonical LML
    and agree with the index metadata and the reserved namespace."""
    label = f"models/index.yaml: {module} {version}"
    for field in ("name", "version", "namespace", "uri", "evaluator", "manifest", "checksum"):
        if not isinstance(profile.get(field), str) or not profile[field]:
            problems.append(f"{label}: profile metadata has no `{field}`")
    if not isinstance(entry.get("license"), str) or not entry["license"]:
        problems.append(f"{label}: profile entry has no `license`")
    if not isinstance(entry.get("provenance"), str) or not entry["provenance"]:
        problems.append(f"{label}: profile entry has no `provenance`")
    if entry.get("namespace") != profile.get("uri"):
        problems.append(f"{label}: entry namespace does not equal profile uri")
    manifest_path = profile.get("manifest", "")
    expected_manifest = f"models/{module}/{version}/manifest.lml"
    if manifest_path != expected_manifest:
        problems.append(
            f"{label}: manifest {manifest_path!r} is not {expected_manifest!r}"
        )
    manifest_file = ROOT / manifest_path
    if not manifest_file.is_file():
        problems.append(f"{label}: manifest {manifest_path} does not exist")
        return
    profile_manifests.add(manifest_path)
    manifest_checksum = str(profile.get("checksum", ""))
    actual_manifest = (
        "sha3-256:" + hashlib.sha3_256(manifest_file.read_bytes()).hexdigest()
    )
    if manifest_checksum != actual_manifest:
        problems.append(
            f"{label}: manifest checksum {manifest_checksum} does not match {actual_manifest}"
        )
    try:
        model_text = model_file.read_text()
        model = canonical_lml.inspect_model(model_text)
        if not canonical_lml.is_canonical(model_text):
            problems.append(f"{label}: model file is not canonical LML")
    except canonical_lml.LmlError as error:
        problems.append(f"{label}: model is not canonical LML: {error}")
        return
    try:
        manifest_text = manifest_file.read_text()
        info = canonical_lml.parse_profile_manifest(manifest_text)
        if not canonical_lml.is_canonical(manifest_text):
            problems.append(f"{label}: manifest is not canonical LML")
    except canonical_lml.LmlError as error:
        problems.append(f"{label}: manifest is not a canonical LML Profile instance: {error}")
        return
    expected = canonical_lml.RESERVED_PROFILES.get(module)
    if expected is not None:
        for field in ("name", "version", "namespace", "uri", "evaluator"):
            if profile.get(field) != expected[field]:
                problems.append(
                    f"{label}: profile {field} {profile.get(field)!r} is reserved as {expected[field]!r}"
                )
    for code, message in canonical_lml.reserved_profile_errors(
        info, model, expected_version=profile.get("version")
    ):
        problems.append(f"{label}: {code}: {message}")
    for field in ("name", "version", "namespace", "uri", "evaluator"):
        if profile.get(field) != getattr(info, field):
            problems.append(
                f"{label}: profile {field} {profile.get(field)!r} does not match manifest {getattr(info, field)!r}"
            )
    if profile.get("constructs") != info.constructs:
        problems.append(f"{label}: profile constructs do not match the manifest")
    if model.uri != entry.get("namespace"):
        problems.append(
            f"{label}: model namespace {model.uri!r} does not match entry namespace {entry.get('namespace')!r}"
        )


YAML_SUFFIXES = (".yaml", ".yml", ".linkml")
JSON_SUFFIXES = (".json", ".aas")
XML_SUFFIXES = (
    ".xsd",
    ".xml",
    ".rng",
    ".xmi",
    ".jats",
    ".niso-sts",
    ".dita",
    ".s1000d",
    ".xliff",
)


def parse_data_file(file, relative, problems, label):
    """Check one data file: YAML, JSON or XML by its suffix. The interop
    fixtures carry the surface's extension (`.jats`, `.niso-sts`, `.aas`,
    `.linkml`, `.xliff`), so those suffixes are checked by their content
    format too; Turtle is not parsed by the standard library and is only
    checked non-empty."""
    text = file.read_text()
    if not text.strip():
        problems.append(f"{relative}: empty {label}")
        return
    suffix = file.suffix.lower()
    try:
        if suffix in YAML_SUFFIXES:
            yaml.safe_load(text)
        elif suffix in JSON_SUFFIXES:
            json.loads(text)
        elif suffix in XML_SUFFIXES:
            ElementTree.fromstring(text)
    except Exception as error:  # noqa: BLE001 — report every parse failure
        problems.append(f"{relative}: the {label} does not parse: {error}")


def validate_proposed(validator, problems):
    """Validate the proposed compliance-kit corpus under proposed/compliance/.

    The proposed cases do not enter the suite: the specification series has no
    compliance clause (see proposed/compliance/README.md). They are still
    checked against the case schema, their identifiers and the kit models
    they import, so the corpus is complete and lands unchanged when the
    clause exists."""
    root = ROOT / "proposed" / "compliance"
    if not root.is_dir():
        return 0
    cases_root = root / "cases"
    ids: set[str] = set()
    count = 0
    for file in sorted(cases_root.glob("*.yaml")):
        relative = file.relative_to(ROOT)
        data = yaml.safe_load(file.read_text()) or {}
        cases = data.get("cases", [])
        if not isinstance(cases, list) or not cases:
            problems.append(f"{relative}: no cases")
            continue
        for case in cases:
            count += 1
            for error in validator.iter_errors(case):
                problems.append(
                    f"{relative}: {error.message} at {list(error.path)}"
                )
            case_id = case.get("id", "")
            if case_id in ids:
                problems.append(f"{relative}: duplicate id {case_id}")
            ids.add(case_id)
            if not case_id.startswith(f"compliance/{file.stem}/"):
                problems.append(
                    f"{relative}: id {case_id} does not start with "
                    f"compliance/{file.stem}/"
                )
            if not str(case.get("clause", "")).startswith(f"compliance#"):
                problems.append(
                    f"{relative}: clause {case.get('clause')} does not name "
                    "compliance"
                )
            for fixture in FIXTURE_PATH.findall(str(case.get("input", ""))):
                if not (root / fixture).is_file():
                    problems.append(
                        f"{relative}: proposed fixture {fixture} does not exist "
                        "under proposed/compliance/"
                    )
    fixtures = root / "fixtures"
    if fixtures.is_dir():
        for file in sorted(fixtures.rglob("*")):
            if file.is_file() and not file.read_text().strip():
                problems.append(f"{file.relative_to(ROOT)}: empty proposed fixture")
    return count


def validate_fixtures(problems):
    """Every fixture is non-empty; every YAML, JSON and XML fixture (including
    the interop document surfaces) parses. Returns the number of fixture
    files."""
    fixtures = ROOT / "fixtures"
    if not fixtures.is_dir():
        return 0
    count = 0
    for file in sorted(fixtures.rglob("*")):
        if not file.is_file():
            continue
        count += 1
        parse_data_file(file, file.relative_to(ROOT), problems, "fixture")
    return count


def validate_schemas(problems):
    """Every schema fixture is non-empty; every JSON, XML and RELAX NG/XMI
    schema parses. Returns the number of schema files."""
    schemas = ROOT / "schemas"
    if not schemas.is_dir():
        return 0
    count = 0
    for file in sorted(schemas.rglob("*")):
        if not file.is_file():
            continue
        count += 1
        relative = file.relative_to(ROOT)
        text = file.read_text()
        if not text.strip():
            problems.append(f"{relative}: empty schema")
            continue
        # A `bad.*` schema is deliberately malformed or underivable: a case
        # expects SG-Schema-002 for it.
        if file.name.startswith("bad."):
            continue
        suffix = file.suffix.lower()
        try:
            if suffix == ".json":
                json.loads(text)
            elif suffix in (".xsd", ".rng", ".xmi"):
                ElementTree.fromstring(text)
        except Exception as error:  # noqa: BLE001 — report every parse failure
            problems.append(f"{relative}: the schema does not parse: {error}")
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
        parse_data_file(
            file, file.relative_to(ROOT), problems, "sample"
        )
    return len(samples)


def validate_profile_instances(text, relative, problems):
    """Every instance typed with a mirrored profile class names a class the
    mirrored profile model declares and only attributes it declares, and
    carries its required attributes."""
    try:
        doc = canonical_lml.parse_document(text)
    except canonical_lml.LmlError as error:
        problems.append(f"{relative}: profile instances do not parse: {error}")
        return
    required_profiles = {path.split("/")[0] for path in doc.requires}
    instances = list(doc.instances.instances if doc.instances else [])
    if doc.instance is not None:
        instances.append(doc.instance)
    models = {}
    for instance in instances:
        if not instance.type or "::" not in instance.type:
            continue
        prefix, _, class_name = instance.type.partition("::")
        if prefix not in canonical_lml.RESERVED_PROFILES:
            continue
        if prefix not in required_profiles:
            problems.append(
                f"{relative}: instance {instance.name!r} type {instance.type!r} is not in a required profile"
            )
            continue
        if prefix not in models:
            model_file = ROOT / "models" / prefix / "1.0" / "model.selm"
            try:
                models[prefix] = canonical_lml.inspect_model(model_file.read_text())
            except (OSError, canonical_lml.LmlError) as error:
                problems.append(f"{relative}: profile {prefix} model does not parse: {error}")
                models[prefix] = None
        model = models[prefix]
        if model is None:
            continue
        if class_name not in model.classes:
            problems.append(
                f"{relative}: instance {instance.name!r} type {instance.type!r} names no class of profile {prefix}"
            )
            continue
        declared = model.classes[class_name]["attributes"]
        used = {attribute.name for attribute in instance.attributes if attribute.name}
        for name in used:
            if name not in declared:
                problems.append(
                    f"{relative}: instance {instance.name!r} sets {name!r}, which is not an attribute of {prefix}::{class_name}"
                )
        for name, attribute in declared.items():
            if attribute.cardinality == "1" and name not in used:
                problems.append(
                    f"{relative}: instance {instance.name!r} of {prefix}::{class_name} omits required attribute {name!r}"
                )


def validate_interchange(problems, referenced, profile_refs):
    """Validate the canonical LML and profile interchange fixtures: every
    input/canonical pair (canonicalizes to the expected bytes and is a fixed
    point), the valid profile manifests against the mirrored profile models,
    the malformed and mismatched manifests, and that every fixture is named by
    a case."""
    interchange = ROOT / "fixtures" / "interchange"
    if not interchange.is_dir():
        problems.append("fixtures/interchange: the interchange fixtures are missing")
        return 0
    provenance = interchange / "PROVENANCE.md"
    if not provenance.is_file() or not provenance.read_text().strip():
        problems.append("fixtures/interchange/PROVENANCE.md: missing provenance notes")
    canonical_dir = interchange / "canonical"
    pairs = 0
    if not canonical_dir.is_dir():
        problems.append("fixtures/interchange/canonical: no canonical fixtures")
    else:
        for input_file in sorted(canonical_dir.glob("*.input.lml")):
            pairs += 1
            relative = input_file.relative_to(ROOT).as_posix()
            expected_file = input_file.with_name(
                input_file.name[: -len(".input.lml")] + ".canonical.lml"
            )
            expected_relative = expected_file.relative_to(ROOT).as_posix()
            if relative not in referenced:
                problems.append(f"{relative}: canonical fixture input is unused by a case")
            if not expected_file.is_file():
                problems.append(
                    f"{relative}: no canonical expected fixture {expected_file.name}"
                )
                continue
            if expected_relative not in referenced:
                problems.append(
                    f"{expected_relative}: canonical expected fixture is unused by a case"
                )
            input_text = input_file.read_text()
            expected_text = expected_file.read_text()
            try:
                rendered = canonical_lml.canonicalize(input_text)
            except canonical_lml.LmlError as error:
                problems.append(f"{relative}: the input does not parse as LML: {error}")
                continue
            if rendered != expected_text:
                problems.append(
                    f"{relative}: canonical form does not match {expected_file.name}"
                )
            if canonical_lml.canonicalize(expected_text) != expected_text:
                problems.append(
                    f"{expected_relative}: the canonical expected fixture is not a fixed point"
                )
            validate_profile_instances(rendered, relative, problems)
        inputs = {file.name for file in canonical_dir.glob("*.input.lml")}
        for expected_file in sorted(canonical_dir.glob("*.canonical.lml")):
            expected_input = expected_file.name[: -len(".canonical.lml")] + ".input.lml"
            if expected_input not in inputs:
                problems.append(
                    f"{expected_file.relative_to(ROOT)}: no input fixture {expected_input}"
                )

    models_dir = ROOT / "models"
    for name, reserved in canonical_lml.RESERVED_PROFILES.items():
        manifest_file = interchange / "profiles" / name / "1.0" / "manifest.lml"
        mirror_file = models_dir / name / "1.0" / "manifest.lml"
        relative = manifest_file.relative_to(ROOT).as_posix()
        if not manifest_file.is_file():
            problems.append(f"{relative}: the {name} profile manifest is missing")
            continue
        if relative not in profile_refs:
            problems.append(f"{relative}: the profile manifest is unused by a case")
        if not mirror_file.is_file():
            problems.append(
                f"{mirror_file.relative_to(ROOT)}: the mirrored {name} manifest is missing"
            )
        elif manifest_file.read_bytes() != mirror_file.read_bytes():
            problems.append(
                f"{relative}: does not match the mirrored manifest {mirror_file.relative_to(ROOT)}"
            )
        try:
            text = manifest_file.read_text()
            info = canonical_lml.parse_profile_manifest(text)
            model = canonical_lml.inspect_model(
                (models_dir / name / "1.0" / "model.selm").read_text()
            )
        except (OSError, canonical_lml.LmlError) as error:
            problems.append(f"{relative}: the profile manifest or model does not parse: {error}")
            continue
        if not canonical_lml.is_canonical(text):
            problems.append(f"{relative}: the profile manifest is not canonical LML")
        for field in ("name", "version", "namespace", "uri", "evaluator"):
            if getattr(info, field) != reserved[field]:
                problems.append(
                    f"{relative}: {field} {getattr(info, field)!r} is not the reserved {reserved[field]!r}"
                )
        for code, message in canonical_lml.reserved_profile_errors(
            info, model, expected_version=reserved["version"]
        ):
            problems.append(f"{relative}: {code}: {message}")

    for kind, expected_code in (
        ("malformed", "SG-Profile-001"),
        ("mismatched", "SG-Profile-002"),
    ):
        directory = interchange / "profiles" / kind
        if not directory.is_dir():
            problems.append(f"fixtures/interchange/profiles/{kind}: missing")
            continue
        for manifest_file in sorted(directory.glob("*.lml")):
            relative = manifest_file.relative_to(ROOT).as_posix()
            if relative not in profile_refs:
                problems.append(f"{relative}: the manifest fixture is unused by a case")
            text = manifest_file.read_text()
            name = "primmel" if manifest_file.name.startswith("primmel") else "selm"
            try:
                if not canonical_lml.is_canonical(text):
                    problems.append(f"{relative}: the manifest fixture is not canonical LML")
                model = canonical_lml.inspect_model(
                    (models_dir / name / "1.0" / "model.selm").read_text()
                )
                codes = [
                    code
                    for code, _ in canonical_lml.diagnose_manifest(
                        text, model, required=f"{name}/1.0"
                    )
                ]
            except (OSError, canonical_lml.LmlError) as error:
                problems.append(f"{relative}: the manifest fixture does not parse: {error}")
                continue
            if expected_code not in codes:
                problems.append(
                    f"{relative}: expected {expected_code}, the gate diagnoses {codes}"
                )
    return pairs


def validate_traceability(problems, manifest, docs=None):
    """Validate the locked clause/SHALL crosswalk and return the clause ids.

    Every case's clause must name a clause of `traceability/clauses.yaml`,
    every SHALL statement must belong to one of those clauses, every alias
    must resolve to a heading, and when `docs` (a selagraph/docs checkout) is
    given the crosswalk must be fresh against its sources.
    """
    clause_ids: set[str] = set()
    if not CLAUSES_INDEX.is_file():
        problems.append("traceability/clauses.yaml: the clause crosswalk is missing")
        return clause_ids
    data = yaml.safe_load(CLAUSES_INDEX.read_text()) or {}
    if data.get("suite") != manifest.get("suite"):
        problems.append(
            "traceability/clauses.yaml: suite name does not match manifest.yaml"
        )
    if data.get("edition") != manifest.get("edition"):
        problems.append(
            "traceability/clauses.yaml: edition does not match manifest.yaml"
        )
    index_documents = data.get("documents") or {}
    for document in manifest.get("documents", []):
        if document not in index_documents:
            problems.append(
                f"traceability/clauses.yaml: no clauses for manifest document {document}"
            )
    for document, meta in index_documents.items():
        if document not in manifest.get("documents", []):
            problems.append(
                f"traceability/clauses.yaml: document {document} is not in manifest.yaml"
            )
        source = (meta or {}).get("source")
        if not isinstance(source, str) or not source.startswith("sources/"):
            problems.append(
                f"traceability/clauses.yaml: {document} has no sources/ path"
            )
        for entry in (meta or {}).get("clauses", []):
            clause = entry.get("id")
            if not isinstance(clause, str) or not clause.startswith(f"{document}#"):
                problems.append(
                    f"traceability/clauses.yaml: clause id {clause!r} does not name {document}"
                )
                continue
            if clause in clause_ids:
                problems.append(f"traceability/clauses.yaml: duplicate clause {clause}")
            clause_ids.add(clause)
            if not isinstance(entry.get("title"), str) or not entry["title"]:
                problems.append(
                    f"traceability/clauses.yaml: clause {clause} has no title"
                )
            if not isinstance(entry.get("level"), int) or not 2 <= entry["level"] <= 7:
                problems.append(
                    f"traceability/clauses.yaml: clause {clause} has a bad level"
                )
            if not isinstance(entry.get("line"), int) or entry["line"] < 1:
                problems.append(
                    f"traceability/clauses.yaml: clause {clause} has a bad line"
                )
    if not SHALL_INDEX.is_file():
        problems.append("traceability/shall.yaml: the SHALL crosswalk is missing")
    else:
        shall = yaml.safe_load(SHALL_INDEX.read_text()) or {}
        if shall.get("suite") != manifest.get("suite"):
            problems.append(
                "traceability/shall.yaml: suite name does not match manifest.yaml"
            )
        if shall.get("edition") != manifest.get("edition"):
            problems.append(
                "traceability/shall.yaml: edition does not match manifest.yaml"
            )
        statements = shall.get("statements", [])
        if shall.get("total") != len(statements):
            problems.append(
                "traceability/shall.yaml: `total` does not match the statement count"
            )
        statement_ids: set[str] = set()
        for statement in statements:
            statement_id = statement.get("id", "")
            clause = statement.get("clause", "")
            document = statement.get("document", "")
            if statement_id in statement_ids:
                problems.append(
                    f"traceability/shall.yaml: duplicate statement id {statement_id}"
                )
            statement_ids.add(statement_id)
            if not statement_id.startswith(f"{clause}#shall-"):
                problems.append(
                    f"traceability/shall.yaml: statement id {statement_id!r} does not name {clause}"
                )
            if clause not in clause_ids:
                problems.append(
                    f"traceability/shall.yaml: statement {statement_id} names unknown clause {clause}"
                )
            if clause.split("#", 1)[0] != document:
                problems.append(
                    f"traceability/shall.yaml: statement {statement_id} names document {document!r}"
                )
            text = statement.get("text", "")
            if not isinstance(text, str) or not text.strip() or "SHALL" not in text:
                problems.append(
                    f"traceability/shall.yaml: statement {statement_id} has no SHALL text"
                )
            if not isinstance(statement.get("line"), int):
                problems.append(
                    f"traceability/shall.yaml: statement {statement_id} has no line"
                )
    try:
        _, aliases = clauses_tool.load_aliases()
    except clauses_tool.CrosswalkError as error:
        problems.append(str(error))
    else:
        for (document, _), suffix in aliases.items():
            clause = f"{document}#{suffix}"
            if clause not in clause_ids:
                problems.append(
                    f"traceability/aliases.yaml: alias {clause} resolves to no heading"
                )
    if docs is not None:
        try:
            commit = clauses_tool.committed_commit(CLAUSES_INDEX)
            expected_clauses, expected_shall = clauses_tool.build(Path(docs), commit)
        except clauses_tool.CrosswalkError as error:
            problems.append(f"traceability: {error}")
        else:
            for path, expected in (
                (CLAUSES_INDEX, expected_clauses),
                (SHALL_INDEX, expected_shall),
            ):
                if not path.is_file() or path.read_text() != expected:
                    problems.append(
                        f"{path.relative_to(ROOT)}: stale against the docs sources "
                        f"({docs}); regenerate with "
                        "`python3 tools/clauses.py generate --docs <path>`"
                    )
    return clause_ids


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--docs",
        type=Path,
        default=None,
        help="the selagraph/docs checkout to verify the clause crosswalk against",
    )
    args = parser.parse_args(argv)
    problems = []
    manifest = yaml.safe_load((ROOT / "manifest.yaml").read_text()) or {}
    documents = manifest.get("documents", [])
    if not manifest.get("suite"):
        problems.append("manifest.yaml: no `suite` name")
    if not manifest.get("edition"):
        problems.append("manifest.yaml: no `edition`")
    if not documents:
        problems.append("manifest.yaml: no `documents`")
    clause_ids = validate_traceability(problems, manifest, args.docs)
    schema = json.loads((ROOT / "schema" / "case.schema.json").read_text())
    validator = Draft202012Validator(schema)
    ids = set()
    covered = set()
    referenced = set()
    profile_refs = set()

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
            elif clause_ids and case.get("clause") not in clause_ids:
                problems.append(
                    f"{relative}: clause {case.get('clause')} is not a clause of the "
                    "specification series (traceability/clauses.yaml)"
                )
            covered.add(document)
            for name in case.get("schemas", []):
                if not (ROOT / "schemas" / name).exists():
                    problems.append(f"{relative}: schema {name} does not exist under schemas/")
            for fixture in FIXTURE_PATH.findall(str(case.get("input", ""))):
                if not (ROOT / fixture).is_file():
                    problems.append(f"{relative}: fixture {fixture} does not exist")
            input_file = case.get("input_file")
            if input_file is not None:
                recorded = fixture_path(input_file, relative, problems, "input_file")
                if recorded:
                    referenced.add(recorded)
            expect = case.get("expect", {})
            if isinstance(expect, dict):
                expected_file = expect.get("file")
                if expected_file is not None:
                    recorded = fixture_path(
                        expected_file, relative, problems, "expect.file"
                    )
                    if recorded:
                        referenced.add(recorded)
            for profile_file in case.get("profiles", []):
                recorded = fixture_path(profile_file, relative, problems, "profile")
                if recorded:
                    referenced.add(recorded)
                    profile_refs.add(recorded)
            kind = case.get("kind")
            if not isinstance(expect, dict):
                continue
            # Every kind states its expectation exactly.
            if kind in ("read", "diagnose", "evaluate", "project") and "input" not in case:
                problems.append(f"{relative}: {kind} case {case_id} has no input")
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
            elif kind == "canonical":
                if ("input" in case) == ("input_file" in case):
                    problems.append(
                        f"{relative}: canonical case {case_id} needs exactly one of input and input_file"
                    )
                if ("text" in expect) == ("file" in expect):
                    problems.append(
                        f"{relative}: canonical case {case_id} needs exactly one of expect.text and expect.file"
                    )
                if expect.get("fixed_point") is not True:
                    problems.append(
                        f"{relative}: canonical case {case_id} does not require a fixed point"
                    )
                if "input_file" in case and input_file:
                    input_text = (ROOT / input_file).read_text()
                else:
                    input_text = case.get("input", "")
                if "file" in expect and expect.get("file"):
                    expected_text = (ROOT / expect["file"]).read_text()
                else:
                    expected_text = expect.get("text", "")
                try:
                    rendered = canonical_lml.canonicalize(input_text)
                    if rendered != expected_text:
                        problems.append(
                            f"{relative}: canonical case {case_id} canonical output does not match expect"
                        )
                    if canonical_lml.canonicalize(expected_text) != expected_text:
                        problems.append(
                            f"{relative}: canonical case {case_id} expect is not a fixed point"
                        )
                except canonical_lml.LmlError as error:
                    problems.append(
                        f"{relative}: canonical case {case_id} input does not parse as LML: {error}"
                    )
                capabilities = expect.get("capabilities")
                if isinstance(capabilities, dict):
                    required_profiles = {
                        path.split("/")[0] for path in REQUIRE_PROFILE.findall(input_text)
                    }
                    unknown = set(capabilities) - required_profiles
                    if unknown:
                        problems.append(
                            f"{relative}: canonical case {case_id} names capabilities for profiles it does not require: {sorted(unknown)}"
                        )

    missing = [document for document in documents if document not in covered]
    for document in missing:
        problems.append(f"manifest document {document}: no cases")

    validate_models(problems)
    proposed_count = validate_proposed(validator, problems)
    schema_count = validate_schemas(problems)
    validate_fixtures(problems)
    sample_count = validate_samples(problems)
    interchange_count = validate_interchange(problems, referenced, profile_refs)

    for problem in problems:
        print("FAIL", problem)
    print(
        f"{len(ids)} cases, {proposed_count} proposed compliance cases, "
        f"{schema_count} schemas, {sample_count} samples, "
        f"{interchange_count} interchange fixtures, {len(problems)} problems"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
