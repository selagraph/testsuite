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
  and the documents it covers (all 15 documents of the series have cases).
- `cases/<document>/<clause>.yaml` — one directory per document, one file per
  clause; each file is a `cases:` list.
- `samples/` — the syntax-v2 sample corpus (G4), one document per feature,
  mirrored from `selagraph/docs` `samples/`: the 21 syntax-v2 samples, the
  `change/` samples (`diff`, `merge`, `review`), `samples/limits.yaml` (the
  data file `data.sel` and `data-structures.sel` declare with
  `data limits from "limits.yaml" as limit-set`), and the sample fixtures the
  samples import (`samples/models/rice.selm`, `samples/schemas/`,
  `samples/sources/`). Every runtime parses every sample green; the samples are
  read relative to their own directory, and `samples/models/rice.selm` is the
  rice model the `fill-in` and `nesting` samples import
  (`use rice from "models/rice.selm"`). The edition-4 reference document
  `rice.sel` is deliberately not in `samples/` yet: it is being rewritten as a
  model fill-in (selagraph/selagraph#22) and does not parse green on the
  current engine; it joins the corpus when the rewrite lands.
- `models/` — the standard model library, mirrored from
  [selagraph/selagraph-models](https://github.com/selagraph/selagraph-models)
  `registry/` in the registry layout `<module>/<version>/model.selm`:
  `iso-standard`, `relaton`, `glossarist`, `pubid`, `units`, `unitsml`,
  `edoxen` and `cham`, with `models/index.yaml` the registry index (module,
  version, SHA3-256 checksum, description). The model library cases import the
  models by path relative to the suite root (`use relaton from
  "models/relaton/1.0.0/model.selm"`).
- `models/profile/1.0.0/model.selm` — the document-profile fixture model
  (`profile`): roles, a content model with a title region, `fn` declarations,
  templates, a view, an assertion, a surface, configuration options, metadata
  and shorthands. `models/profile/1.0.0/impure.selm`, `failing.selm` and
  `malformed.selm` are its variants for the purity (`SG-Eval-005`), model
  assertion (`SG-Eval-002`) and malformed surface (`SG-Model-004`) cases.
- `schema/case.schema.json` — the shape of a case: the typed expectation of
  every kind, `inputs` as a mapping and `base` as a string.
- `schemas/` — the schemas the data cases validate against, the schemas the
  schema-import cases import as models (`paddy.schema.json`, `paddy.xsd`,
  `oneof.schema.json`, and the malformed or unsupported schemas that report
  `SG-Schema-002`).
- `fixtures/` — the files cases name relative to the suite root: `include/`
  (included documents, an include cycle, an included document with its own
  model, a CHAM text and an AsciiDoc document), `data/` (data files in YAML,
  JSON, TOML, LML, XML and table format), and `models/` (fixture models for
  derived slots, named instances, transforms, deprecation, match
  exhaustiveness, references and a domain annotation profile).
- `tools/validate.py` — the gate: every case is well-formed before any runtime
  runs it. It checks the manifest and that every manifest document has cases,
  every case against the schema, identifier uniqueness and prefix, the
  expectation each kind requires (`codes` on diagnose, `text` or `value` on
  project, `node` or `inlines` on read, `value`/`values`/a read expectation on
  evaluate, `base` on a `diff` projection), the schemas a case names, the
  fixtures a case names and every fixture's parse, the model index checksums
  and coverage, and the sample corpus recursively (every sample is non-empty
  and every YAML, JSON and XML sample parses).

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
  document writes) or `project` (the bytes of a target).
- `modules` names the models a case loads; `schemas` names files under
  `schemas/`. A case's input resolves relative paths — model imports, included
  documents, data files, resources, attachments and fixtures — against the
  suite root.
- `inputs` binds values for an evaluation (a mapping of names to core values);
  `base` is the graph a diff or a merge compares against.
- `expect` is what a conforming processor produces, compared exactly. A
  `diagnose` case may name `path` — the first diagnostic's path, or the path of
  every diagnostic in order. A `project` case with `target: diff` and a `base`
  expects the canonical semantic diff (Extension 10) of the base graph to the
  input graph.
- A `diagnose` case reports the diagnostics of the full pipeline: the reader's
  diagnostics, then the static check, then the evaluation (rules, assertions
  and expressions), then the security declarations and the review annotations,
  stopping at the first stage that reports. `codes: []` states that a
  conforming processor reports no diagnostic.

## The gate

```sh
pip install pyyaml jsonschema
python3 tools/validate.py
```

The CI of this repository runs the validator and the spell check; a runtime's
CI runs the validator again and then its runner (`selagraph test --conformance
testsuite/`, Selagraph G5). A malformed case never reaches an engine.

## Adding a case

1. Name the clause of the series the case tests; the case mirrors an example
   that states a result.
2. Give it the next number of its clause file and the id prefix of its directory.
3. State the input and the expected result exactly — a graph, the codes, a
   value, or the bytes.
4. Run the validator.

## Status

485 cases across all 15 documents of the manifest: Core 0 (the model graph,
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
transforms, and JSON Schema and XSD import as models), Extension 2 (data with a
schema, data blocks in JSON, YAML, LML, TOML and table format, data from files,
wire mappings, include and embedding, resources and attachments, identity,
pubid strings and the document and ASCII surfaces), Extension 3 (projections to
JSON, YAML, XML, CSV, text, HTML, SVG, TOML, LML, URN, RDF, MathML and LaTeX,
escaping, unknown targets, output directives, font selectors, views and
accessible projections), Extension 4 (template declarations, parameters, named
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
resolution) and the model library cases that import the standard models of
`selagraph/selagraph-models`, fill samples of each domain, report their
constraint violations, and report their declarations through `model.describe`
and JSON-LD. The generator from the identified examples of the specifications
is tracked in selagraph/docs#12; the runner in selagraph/selagraph#21.
