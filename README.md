# selagraph/testsuite

The Selagraph conformance suite: the one suite every runtime runs — the Rust
engine (`selagraph/selagraph-rs`), its bindings, and any other implementation.
The format is Selagraph R8, *Conformance suite*; the clauses the cases test are
in the Core and Extension series at
[selagraph.org/docs](https://www.selagraph.org/docs/).

A runtime conforms to a clause when every case of that clause passes. The suite
is data: it ships no code and depends on no engine, and every engine depends on
it — as a git submodule at `testsuite/`, read by its runner.

## Layout

- `manifest.yaml` — the suite: its name, the edition of the series it tracks,
  and the documents it covers (all 15 documents of the series and the
  `interchange` canonical LML and profile interchange class have cases).
- `cases/<document>/<clause>.yaml` — one directory per document, one file per
  clause; each file is a `cases:` list.
- `samples/` — the sample corpus (G4), mirrored from `selagraph/docs`
  `samples/`: the 21 syntax-v2 samples, the reference document `rice.sel` (the
  ISO rice standard, a model fill-in in the syntax of edition 5), the
  `change/` samples (`diff`, `merge`, `review`), `samples/limits.yaml` (the
  data file `data.sel` and `data-structures.sel` declare with
  `data limits from "limits.yaml" as limit-set`), and the sample fixtures the
  samples import (`samples/models/rice.selm`, `samples/schemas/`,
  `samples/sources/`). Every runtime parses every sample green; the samples are
  read relative to their own directory, and `samples/models/rice.selm` is the
  rice model the `fill-in` and `nesting` samples import
  (`use rice from "models/rice.selm"`). The reference document checks clean on
  the engine (the Rust engine's sample check asserts it), evaluates, and
  projects to every target.
- `models/` — the standard model library, mirrored from
  [selagraph/selagraph-models](https://github.com/selagraph/selagraph-models)
  `registry/` in the registry layout `<module>/<version>/model.selm`:
  `iso-standard`, `relaton`, `glossarist`, `pubid`, `units`, `unitsml`,
  `edoxen` and `cham`, with `models/index.yaml` the registry index (module,
  version, SHA3-256 checksum, description). The model library cases import the
  models by path relative to the suite root (`use relaton from
  "models/relaton/1.0.0/model.selm"`). The canonical LML profile model
  libraries `selm` and `primmel` are mirrored the same way at
  `models/selm/1.0/model.selm` and `models/primmel/1.0/model.selm`, with their
  canonical LML `Profile` manifests `models/<module>/1.0/manifest.lml`; the
  index entry of a profile model carries `license`, `provenance` and a
  `profile` block (name, version, namespace, uri, evaluator, manifest
  checksum and constructs).
- `models/profile/1.0.0/model.selm` — the document-profile fixture model
  (`profile`): roles, a content model with a title region, `fn` declarations,
  templates, a view, an assertion, a surface, configuration options, metadata
  and shorthands. `models/profile/1.0.0/impure.selm`, `failing.selm` and
  `malformed.selm` are its variants for the purity (`SG-Eval-005`), model
  assertion (`SG-Eval-002`) and malformed surface (`SG-Model-004`) cases.
- `schema/case.schema.json` — the shape of a case: the typed expectation of
  every kind, `inputs` as a mapping and `base` as a string.
- `schemas/` — the schemas the data cases validate against, the schemas the
  schema-import cases import as models: JSON Schema (`paddy.schema.json`,
  `oneof.schema.json`, `node.schema.json`, `closed.schema.json`,
  `demo.schema.json`, `recursive.schema.json`, `bounded.schema.json`), XML
  Schema (`paddy.xsd`), RELAX NG XML and compact (`paddy.rng`, `paddy.rnc`),
  EXPRESS (`paddy.exp`) and UML/XMI (`paddy.xmi`), and the malformed or
  unsupported schemas that report `SG-Schema-002` (`bad.schema.json`,
  `string.schema.json`, `unsupported.rng`).
- `fixtures/` — the files cases name relative to the suite root: `include/`
  (included documents, an include cycle, an included document with its own
  model, a CHAM text, an AsciiDoc document, `guide.rst` and `readme.md` for
  the reStructuredText and Markdown document surfaces), `data/` (data files in
  YAML, JSON, TOML, LML, XML and table format), `models/` (fixture models for
  derived slots, named instances, transforms, deprecation, match
  exhaustiveness, references and a domain annotation profile),
  `interchange/` (canonical LML core documents and their canonical expected
  forms, the `selm` and `primmel` profile manifests, malformed and mismatched
  manifests, and `PROVENANCE.md` recording sources and licensing), and
  `interop/` (interoperability surface fixtures for NISO STS, JATS 1.4, DITA
  topic and map, S1000D data module and BREX, iiRDS, AAS JSON, LinkML, SHACL,
  OWL and XLIFF 2.2, with `PROVENANCE.md` recording their source).
- `proposed/compliance/` — the proposed compliance-kit conformance corpus
  (29 cases for the EU Machinery, Battery passport/DPP and CRA kits, with the
  three kit models). It is a recorded boundary, not part of the suite: the
  specification series has no compliance clause yet, so the corpus is kept
  outside `cases/`, validated by the gate, and lands unchanged when the owner
  approves the clause (`proposed/compliance/README.md`).
- `traceability/` — the clause/SHALL traceability lock and coverage:
  `aliases.yaml` (curated clause-to-heading aliases and the `interchange`
  source map), `clauses.yaml` (generated crosswalk: every clause of every
  document with title, level and source line), `shall.yaml` (every SHALL
  statement with its clause, line and text), `coverage-policy.yaml` (the
  per-document coverage targets), and the generated `coverage.yaml` and
  `coverage.md` report (clause/SHALL-to-case map, uncovered clauses and SHALL
  statements).
- `matrix/` — the per-runtime conformance matrix: `matrix.yaml` (source:
  suite digest, class sizes, a row for each runtime of the org — the engine
  `selagraph-rs` and the bindings `selagraph-py`, `selagraph-ruby` and
  `selagraph-ts` — with its exact runtime and engine version and pass/fail
  counts per R8 class), `matrix.schema.json`, the generated `matrix.md` page
  and `matrix.json` page data, and `README.md` documenting how runtimes
  record a result and the release-time recording step.
- `tools/validate.py` — the gate: every case is well-formed before any runtime
  runs it. It checks the manifest and that every manifest document has cases,
  every case against the schema, identifier uniqueness and prefix, the
  clause/SHALL crosswalk (every case clause resolves in
  `traceability/clauses.yaml`, every SHALL statement belongs to a clause,
  every alias resolves, and with `--docs <path>` the crosswalk is fresh
  against the specification sources), the expectation each kind requires
  (`codes` on diagnose, `text` or `value` on project, `node` or `inlines` on
  read, `value`/`values`/a read expectation on evaluate, `base` on a `diff`
  projection, `text` or `file` with `fixed_point` on canonical), the schemas
  a case names and every schema fixture's parse (JSON, XSD, RNG, XMI; a
  `bad.*` schema is deliberately malformed), the fixtures a case names and
  every fixture's parse (YAML, JSON and XML, including the interop surface
  extensions `.jats`, `.niso-sts`, `.dita`, `.s1000d`, `.aas`, `.linkml`,
  `.xliff`), the proposed compliance-kit corpus against the same case schema,
  the model index checksums and coverage (and, for a profile model, the
  canonical LML manifest, reserved namespace, licence and provenance), the
  canonical LML interchange fixtures (canonicalizing each input to its
  expected bytes and verifying the fixed point, the valid manifests against
  the mirrored profile models, and the malformed and mismatched manifests
  against their diagnostics), and the sample corpus recursively (every sample
  is non-empty and every YAML, JSON and XML sample parses).
  `tools/canonical_lml.py` implements the canonical LML parser, renderer and
  profile manifest checks the gate uses.
- `tools/clauses.py` — generates and checks the clause/SHALL crosswalk from
  a selagraph/docs checkout (`generate --docs <path>`, `check --docs <path>`).
- `tools/coverage.py` — generates the coverage report and enforces the
  per-document targets (`--check`).
- `tools/matrix.py` — validates the conformance matrix (`check`), checks the
  rows against the latest published releases (`check-releases`), prints the
  suite digest (`digest`), records a runtime result (`record ... --result
  <file> [--suite-digest <digest>]`), and renders the page data (`render`).
- `tests/test_tools.py` — unit tests for the traceability, coverage and matrix
  tools.

## A case

```yaml
- id: core-1/heading/002
  clause: core-1#title-delegation
  kind: read
  modules: [iso-standard]
  input: |
    ~~
    type: iso-standard.section.foreword
    title-from: iso-standard.foreword
  expect:
    node: iso-standard.section.foreword
    title: Foreword
```

- `id` is `<document>/<clause-file>/<nnn>` and unique across the suite.
- `clause` is the clause the case tests, `<document>#<clause>`.
- `kind` is one of `read` (the graph), `diagnose` (the codes, in order, with
  the path), `evaluate` (a value — `expr` over `input`, or the expressions the
  document writes), `project` (the bytes of a target) or `canonical` (the
  canonical LML bytes of an LML document; `input` or `input_file`, and
  `expect.text` or `expect.file`, with `expect.fixed_point: true` — the
  expected canonical form is a fixed point and canonicalizing the input
  produces it).
- `modules` names the models a case loads; `schemas` names files under
  `schemas/`; `profiles` names the profile manifest files (canonical LML
  instances of `<prefix>::Profile`) a canonical LML case loads; `input_file`
  names an LML fixture document under `fixtures/`. A case's input resolves
  relative paths — model imports, included documents, data files, resources,
  attachments and fixtures — against the suite root.
- `inputs` binds values for an evaluation (a mapping of names to core values);
  `base` is the graph a diff or a merge compares against.
- `expect` is what a conforming processor produces, compared exactly. A
  `diagnose` case may name `path` — the first diagnostic's path, or the path of
  every diagnostic in order. A `project` case with `target: diff` and a `base`
  expects the canonical semantic diff (Extension 10) of the base graph to the
  input graph. A `canonical` case states `expect.file` (or `expect.text`) and
  `expect.fixed_point: true`; any case may state `expect.capabilities`, a
  mapping of a required profile name to `native`, `delegated` or `refused`
  (the capability outcome of the profile).
- A `diagnose` case reports the diagnostics of the full pipeline: the reader's
  diagnostics, then the static check, then the evaluation (rules, assertions
  and expressions), then the security declarations and the review annotations,
  stopping at the first stage that reports. `codes: []` states that a
  conforming processor reports no diagnostic.

## Canonical LML and profile interchange

Canonical LML (RS 3001 / RS 3010) is the interchange interface between
Selagraph and Primmel (`selagraph/selagraph#38`). Language-specific constructs
are versioned canonical LML profile models in reserved namespaces — `selm` ->
`https://www.selagraph.org/ns/selm#` and `primmel` -> `urn:primmel:vocab:` —
using standard LML constructs only; LML core gains no language keywords. A
profile manifest is a canonical LML instance of `<prefix>::Profile` with
`name`, `version`, `namespace`, `uri`, `evaluator` and `constructs`, and a
document declares the namespace and requires the profile as
`require "<profile>/<version>"`.

The `interchange` document (`cases/interchange/`) is the declarative
conformance class for the contract:

- `core-lml` — core LML constructs (packages, classes, enums, attributes,
  instances, references, strings, null, requires, mappings) canonicalized;
- `canonical-form` — the deterministic canonical form and its fixed point;
- `selm-profile` — the Selagraph profile document (nodes, slots, regions,
  templates, views, rules, assertions, surfaces, projections, data, security,
  evaluation);
- `primmel-profile` — the Primmel profile document (subjects, requirements,
  limits, conformance tests, verdicts, evidence);
- `mixed-profile` — a document requiring both profiles, capabilities
  `selm: native` and `primmel: delegated`;
- `unknown-profile` — lossless preservation of an unknown foreign profile
  (`acme`) in canonical LML, with its semantics refused (`SG-Profile-003`);
- `profile-manifest` — a valid manifest (`codes: []`), a malformed manifest
  (`SG-Profile-001`: missing field, unknown construct, wrong namespace URI,
  wrong instance type, missing evaluator) and a manifest whose version
  conflicts with the required profile version (`SG-Profile-002`).

The `SG-Profile-001`, `SG-Profile-002` and `SG-Profile-003` diagnostic codes
are proposed by this class and await the R3 catalogue entry (selagraph/docs#63).
The fixtures under `fixtures/interchange/` are canonical LML inputs and their
canonical expected forms; `fixtures/interchange/PROVENANCE.md` records their
sources and licensing. The valid `selm` and `primmel` manifests are
byte-for-byte the manifests of the profile model packages published by
`selagraph/selagraph-models`, so both suites pin the same canonical form.

## The gate

```sh
pip install pyyaml jsonschema
python3 tools/validate.py                      # case schema, schemas, fixtures, models, crosswalk
python3 tools/validate.py --docs ../docs       # also: crosswalk is fresh against docs
python3 tools/coverage.py --check              # coverage report current and within targets
python3 tools/matrix.py check                  # conformance matrix current
python3 tools/matrix.py check-releases         # matrix rows at the latest published releases
python3 tools/matrix.py digest                 # the current suite digest
python3 -m unittest discover -s tests -p "test_*.py"
python3 tools/clauses.py check --docs ../docs  # crosswalk stale check
```

The CI of this repository runs the validator (including the proposed
compliance-kit corpus), the coverage gate, the matrix check and the tool
tests, a `matrix-releases` job that runs `tools/matrix.py check-releases`
(the matrix fails on version drift when a runtime releases without its row),
uploads the conformance matrix as the `conformance-matrix` artifact, and
checks out `selagraph/docs` to check that the clause crosswalk is fresh (a
renamed, added or removed clause or a changed SHALL statement fails CI until
the crosswalk is regenerated). A runtime's CI runs `tools/validate.py` again
and then its runner (`selagraph test --conformance testsuite/`, Selagraph
G5). A malformed case never reaches an engine.

## Traceability and coverage

`traceability/clauses.yaml` is the clause crosswalk generated from the
specification sources: every clause of every document with its title, heading
level and source line. `traceability/shall.yaml` is the SHALL statement
ledger: every SHALL statement with its clause, source line and text (a
statement in a `Purpose`, `Syntax`, `Notes` or `Implementation notes`
subsection belongs to its enclosing clause; front matter, terms, normative
references and the bibliography are not clauses). `traceability/aliases.yaml`
maps the stable short clause identifiers (`core-1#heading`,
`core-1#title-delegation`, ...) and the Extension 12 `interchange` class to
their headings.

`tools/coverage.py` joins the crosswalk with the cases: it maps every clause
to its cases and SHALL statements, lists the uncovered clauses, SHALL-bearing
clauses and SHALL statements, and computes per-document clause coverage
(clauses with a case / clauses), SHALL coverage (SHALL statements whose
clause has a case / SHALL statements) and SHALL-clause coverage. The
per-document minimums are in `traceability/coverage-policy.yaml`; document-level
`#conformance` clauses are excluded because every case exercises them
collectively. `tools/coverage.py --check` fails when a document falls below
its target or the generated report is stale.

## Conformance matrix

`matrix/matrix.yaml` is the published per-runtime conformance matrix:
`matrix/matrix.md` (the human-readable page) and `matrix/matrix.json` (page
data) are generated from it. It records the suite digest and case/class
counts (reader, evaluator, validator, projector, engine) and a row for every
runtime of the org — the engine `selagraph-rs` and the bindings
`selagraph-py`, `selagraph-ruby` and `selagraph-ts` — with its exact runtime
and engine version, recorded date, status and pass/fail counts per class.
Runtimes record a run from their repository after CI is green:

```sh
python3 tools/matrix.py record --name selagraph-py \
  --repository selagraph/selagraph-py --kind binding \
  --runtime-version 0.0.9 --engine-version 0.0.21 \
  --suite-digest "$(python3 tools/matrix.py digest)" \
  --source "CI run <url>" --result conformance-result.json
```

`--result` accepts JSON class counts, a binding's `{passed, failed}` result, or
the text output of `selagraph test --conformance`. `record` refuses a stale
`--suite-digest`, an unknown runtime, a wrong repository or kind, or a
missing runtime version, and `--name`/`--repository`/`--kind` must match the
runtime. `tools/matrix.py check-releases` fetches the latest published
release of the engine (crates.io) and of each runtime (PyPI, RubyGems, npm)
and fails when a row records another version, so the matrix cannot drift from
the latest releases; CI runs it in the `matrix-releases` job. See
`matrix/README.md` for the full procedure, the release-time recording step
and the refresh triggers (a case change alters the suite digest and class
sizes, so the check fails until every row is re-recorded against the new
suite; a runtime release records its row against the same digest).

## Adding a case

1. Name the clause of the series the case tests; the case mirrors an example
   that states a result.
2. Give it the next number of its clause file and the id prefix of its directory.
3. State the input and the expected result exactly — a graph, the codes, a
   value, or the bytes.
4. Run the validator.

## Status

686 cases across all 16 documents of the manifest (reader 25, evaluator 54,
validator 131, projector 197, engine 686 cumulative class sizes): Core 0 (the model graph,
expressions, rules and derivation, projection and model-to-text programming),
Core I (headings and title delegation, the value forms, inline constructs and
interpolation, predicates, indexes and `match`, locale, references and include),
Core II (the evaluator, contexts and scoping, `let` and inputs, iteration,
introspection, purity and budgets, limits, static checking, templates, type
checking of calls, recursion, derived slots and instances, schema import,
diagnostics and machine-readable model descriptions), R7 (error recovery),
Extension 1 (the document profile — roles, content model, region, functions,
surfaces and projections, model views, configuration, metadata, shorthand and
model assertions — and the model library: derived slots, named instances,
transforms, and JSON Schema, XML Schema, RELAX NG XML and compact, EXPRESS and
UML/XMI import as models, with the JSON Schema keyword annotations,
`$dynamicRef`/`$recursiveRef` resolution, `not` enum filtering and closed
classes, and slot bounds and constants), Extension 2 (data with a
schema, data blocks in JSON, YAML, LML, TOML and table format, data from files,
wire mappings, include and embedding, resources and attachments, identity,
pubid strings, the document and ASCII surfaces, the Mermaid and PlantUML
diagram surfaces, and the interoperability document surfaces — NISO STS, JATS
1.4, DITA topic and map, S1000D data module and BREX, iiRDS, AAS JSON, LinkML,
SHACL, OWL and XLIFF 2.2 — read through `include`), Extension 3 (projections to
JSON, YAML, XML, CSV, text, HTML, SVG, TOML, LML, URN, RDF, MathML, LaTeX,
Mermaid, PlantUML and GML, the interoperability targets, escaping, unknown and
unsupported targets, output directives, font selectors, views, accessible
projections including the accessible SVG name, description and language and
media alternative text), Extension 4 (template declarations, parameters, named
slots, block parameters, calls as expressions, argument types, arity, recursion
and model templates), Extension 5 (rules, selection and splice, order and
recursion, assertions and model assertions, validation constraints), Extension
6 (numbers, quantities, affine temperatures and dimension conversion,
temporal values, durations, intervals, date ranges and eras, versions and
schemes, formulas in ASCIIMath, LaTeX and MathML, transliteration and
equality), Extension 7 (classification, effective classification, algorithms,
escrow and rotation, stored content, deterministic encryption and muted
content), Extension 8 (the base annotation model, markers and entries, kinds,
natures, layers, registries, frontmatter, CHAM — typed annotations, overrides,
references, the CHAM file surface and projections — and a domain annotation
profile), Extension 9 (the document model, requirements, terminology,
bibliography, identifiers, units and quantities, mathematics, dates and
versions, governance and decisions), Extension 10 (the diff, the canonical
diff with `base`, the merge conflict, the change set and review annotations),
Extension 11 (collection members, cross-document references and their positive
resolution), the model library cases that import the standard models of
`selagraph/selagraph-models`, fill samples of each domain, report their
constraint violations, and report their declarations through `model.describe`
and JSON-LD, and the `interchange` class (23 cases: canonical LML core and
fixed-point fixtures, the `selm` and `primmel` profile documents, the
mixed-profile document, unknown-profile preservation and refusal, and
malformed and mismatched profile manifests). The suite also covers the sparse
areas with new cases: Core I references and identifiers (cross-references,
reference paths, duplicate identifiers, anchor lines), R7 recovery (triple
braced spans, invalid declaration keys, malformed inline constructs, recovery
after each), Extension 5 rules (guards, selection and splice, terminating
recursion), Core II templates (defaults, block parameters, surplus arguments,
undeclared named slots), Core 0 interoperability rules (JSON-LD projection)
and the reStructuredText and Markdown document surfaces. The 0.0.20–0.0.21
follow-up adds conformance cases for the schema importers (RELAX NG XML and
compact, EXPRESS, UML/XMI and the remaining JSON Schema keywords), the Mermaid
and PlantUML diagram surfaces and visual targets (`mermaid`, `plantuml`,
`gml`, the recognised unsupported R4 targets), the interoperability adapters
(import through `include` and projection to NISO STS, JATS 1.4, DITA, S1000D,
iiRDS, AAS JSON, LinkML, SHACL, OWL and XLIFF 2.2, including round-trip and
loss cases), the accessible projections (media alternative text `SG-IO-005`
and accessible SVG), the canonical LML profile delegation (`SG-Profile-004`)
and the built-in `selm`/`primmel` vocabulary, and slot bounds and constants
(`SG-Type-016`, `SG-Type-004`) and derived-slot cycles (`SG-Type-015`). The
CLI-only 0.0.20–0.0.21 features (the `a11y`, `l10n`, `provenance` and
`evaluator` verbs, `--root` path confinement and the `--provenance` options)
are not expressible in the R8 case kinds; they are exercised by the engine's
own integration tests, a recorded boundary. The 29 proposed compliance-kit
cases (Machinery, Battery passport/DPP, CRA) are kept as a validated proposed
corpus under `proposed/compliance/` — the recorded boundary for #22 until the
specification series carries a compliance clause (see
`proposed/compliance/README.md`). The generator from
the identified examples of the specifications is tracked in selagraph/docs#12;
the runner in selagraph/selagraph#21. The clause/SHALL traceability lock,
coverage gate, per-runtime conformance matrix and their tools are described
above.
