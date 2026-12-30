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
  and the documents it covers.
- `cases/<document>/<clause>.yaml` — one directory per document, one file per
  clause; each file is a `cases:` list.
- `samples/` — the syntax-v2 sample corpus (G4), one document per feature,
  mirrored from `selagraph/docs` `samples/`. Every runtime parses every sample
  green. `samples/models/rice.selm` is the rice model the `fill-in` and
  `nesting` samples import (`use rice from "models/rice.selm"`), read relative
  to the sample's directory.
- `models/` — the standard model library, mirrored from
  [selagraph/selagraph-models](https://github.com/selagraph/selagraph-models)
  `registry/` in the registry layout `<module>/<version>/model.selm`:
  `iso-standard`, `relaton`, `glossarist`, `pubid`, `units`, `unitsml`,
  `edoxen` and `cham`, with `models/index.yaml` the registry index (module,
  version, SHA3-256 checksum, description). The model library cases import the
  models by path relative to the suite root (`use relaton from
  "models/relaton/1.0.0/model.selm"`).
- `schema/case.schema.json` — the shape of a case.
- `schemas/` — the schemas the data cases validate against.
- `tools/validate.py` — the gate: every case is well-formed before any runtime
  runs it.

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
- `kind` is one of `read` (the graph), `diagnose` (the codes, in order), `evaluate`
  (a value — `expr` over `input`, or the expressions the document writes), `project`
  (the bytes of a target).
- `modules` names the models a case loads; `schemas` names files under `schemas/`.
- `expect` is what a conforming processor produces, compared exactly.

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

58 cases across Core I (headings and title delegation, the value forms, inline
constructs and interpolation, predicates, indexes and `match`, locale), Core II
(validation, static checking), R7 (error recovery), Extension 2 (data with a
schema, in JSON and in XML), Extension 8 (CHAM annotations), Extension 9 (the
document model, requirements, terminology, bibliography, identifiers, units
and quantities, governance and decisions) and Extension 11 (collection,
cross-document references), including the model library cases that import the
standard models of `selagraph/selagraph-models`, fill samples of each domain,
report their constraint violations, and report their declarations through
`model.describe` and JSON-LD. The generator from the identified examples of the
specifications is tracked in selagraph/docs#12; the runner in
selagraph/selagraph#21.
