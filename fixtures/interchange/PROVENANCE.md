# Canonical LML and profile interchange fixtures — provenance and licensing

This directory holds the canonical LML (RS 3001 / RS 3010) and profile
interchange fixtures of the Selagraph conformance suite (Selagraph R8). The
fixtures are declarative inputs and canonical expected outputs; the cases in
`cases/interchange/` refer to them through `input_file`, `expect.file` and
`profiles`.

## Layout

- `canonical/<name>.input.lml` — an LML document, not necessarily canonical,
  and `canonical/<name>.canonical.lml` — its deterministic canonical LML form.
  `canonical-form.input.lml` is already canonical and is its own fixed point.
  Every pair must satisfy `canonical(input) == expected` and
  `canonical(expected) == expected`.
- `profiles/selm/1.0/manifest.lml` — the canonical LML profile manifest of the
  Selagraph profile (`selm`, namespace `https://www.selagraph.org/ns/selm#`,
  evaluator `selagraph`, profile version `1.0`).
- `profiles/primmel/1.0/manifest.lml` — the canonical LML profile manifest of
  the Primmel profile (`primmel`, namespace `urn:primmel:vocab:`, evaluator
  `primmel`, profile version `1.0`).
- `profiles/malformed/` — manifests with a structural defect (a missing
  field, an unknown construct, a namespace URI that is not the reserved one,
  a wrong instance type, or no evaluator). A conforming processor reports
  `SG-Profile-001`.
- `profiles/mismatched/` — a manifest whose profile version conflicts with
  the version the document requires. A conforming processor reports
  `SG-Profile-002`.
- `profiles/selm/1.0/manifest.lml` and `profiles/primmel/1.0/manifest.lml`
  are byte-for-byte the manifests of the profile model packages in
  [selagraph/selagraph-models](https://github.com/selagraph/selagraph-models)
  `registry/selm/1.0/manifest.lml` and `registry/primmel/1.0/manifest.lml`;
  the profile models are mirrored under `models/selm/1.0/` and
  `models/primmel/1.0/`. Both suites therefore pin the same canonical form.

## Sources and licenses

- **Core LML fixtures** (`core-classes`, `core-instances`, `core-references`,
  `core-attributes`, `core-mapping`, `canonical-form`) are adapted from the
  RS 3001 / RS 3010 examples and the LutaML canonical LML corpus
  (`lutaml/lutaml` and `lutaml/lutaml-rs` `tests/fixtures/lml/rs3001` and
  `expected_canonical`, and `lutaml/lutaml-lml`), Copyright Ribose Inc.,
  licensed under the BSD 2-Clause License (LutaML) and MIT (lutaml-lml).
  `core-requires` and the profile documents are original fixtures written for
  this suite.
- **Profile documents and manifests** (`selm-profile`, `selm-extensions`,
  `primmel-profile`, `mixed-profile`, `unknown-profile`) are original
  fixtures of the Selagraph project (MIT, Ribose Inc.), written in canonical
  LML using standard LML constructs only.
- **Primmel profile constructs** derive from the Primmel construct registry
  (Annex A of the Primmel specification, `primmel/spec`), Copyright Primmel
  project contributors, MIT License. The `primmel` profile model is a pinned
  canonical LML transcription published through
  `selagraph/selagraph-models`; the owner decides the final upstream
  publication and release version numbers.
- **Reserved namespaces**: `selm` -> `https://www.selagraph.org/ns/selm#`
  (Selagraph) and `primmel` -> `urn:primmel:vocab:` (Primmel). The namespace
  reservation and profile manifest contract are specified by the canonical
  LML profile interchange contract (LutaML) and
  [selagraph/docs#63](https://github.com/selagraph/docs/issues/63); the
  `SG-Profile-001`, `SG-Profile-002` and `SG-Profile-003` diagnostics are
  proposed here and await the R3 diagnostics catalogue entry.

The canonical form implemented by the gate (`tools/canonical_lml.py`) follows
the LutaML canonical formatter rules (RS 3001 *Canonical form*): member group
order, two-space indentation, one blank line between members at every level,
the terse attribute form for a name and type, the block attribute form
otherwise, and canonical scalar quoting.
