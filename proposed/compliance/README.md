# Proposed compliance-kit conformance corpus — recorded boundary

This directory holds the 29 proposed R8 conformance cases of the 2027
compliance kits (`selagraph/selagraph/compliance-kits`, source commit
`49c87613973b3f559e178612311d6ad03c6a1950`) and the three kit models they
import, as a proposed corpus that is **not part of the conformance suite yet**.

## What is here

- `cases/machinery.yaml` — 12 cases for `compliance#machinery` (EU Machinery
  Regulation (EU) 2023/1230, digital instructions: the complete instruction
  set, required slot `designation`, the `ItemCode` enum, assertion failures
  `A-MACH-01`–`A-MACH-06`, `model.describe` slot count, JSON-LD projection of
  a minimal instruction set, and the delegated Primmel requirement).
- `cases/battery-passport.yaml` — 9 cases for `compliance#battery-passport`
  (EU Battery Regulation (EU) 2023/1542, battery passport: the complete
  passport, required slot `identifier`, category enum, assertions
  `A-DPP-02`, `A-DPP-04`, `A-DPP-10`, `model.describe` slot count, JSON-LD
  projection, delegated Primmel requirement).
- `cases/cra.yaml` — 8 cases for `compliance#cra` (Cyber Resilience Act
  (EU) 2024/2847, user information: the complete document, required slot
  `single-point-of-contact`, instruction topic enum, assertions `A-CRA-06`,
  `A-CRA-07`, `model.describe` slot count, JSON-LD projection, delegated
  Primmel requirement).
- `fixtures/compliance/{machinery,dpp,cra}/model.selm` — the three kit
  models, copied byte for byte from the compliance kits.

Each case file is the suite's R8 case format; when the corpus lands, the
files move to `cases/compliance/` and the models to `fixtures/compliance/`
unchanged.

## The boundary

The cases are **not landed in the suite** and the suite gives `compliance` no
manifest document, no clause and no crosswalk entry:

- The specification series (`selagraph/docs`, Edition 1.0) has no compliance
  clause. Every suite case must name a clause of `traceability/clauses.yaml`,
  and the CI crosswalk check requires the crosswalk to be fresh against the
  docs sources; a `compliance` clause cannot be invented on this side.
- Whether a `compliance` document joins the specification series and
  conformance suite is an owner decision (the compliance-kits README,
  *Owner decisions*, item 2). The docs follow-up (selagraph/docs#70) does not
  add a compliance source document; it links the kits and the published
  `machinery`/`dpp`/`cra` registry models instead.
- The kit models are proposals and are not in the standard model library
  registry (`selagraph/selagraph-models#4`); the cases import them by path.

This is the recorded owner-approved boundary for selagraph/testsuite#22: the
corpus is kept, validated and complete, and is not silently dropped, but it
does not enter `cases/`, the manifest, or any runtime's suite until the
specification clause exists.

## Validation of the proposed corpus

Against the reference engine 0.0.21 in a scratch copy of the 686-case suite
with these cases copied to `cases/compliance/` and the models to
`fixtures/compliance/`:

```
$ selagraph test --conformance <scratch-suite>
class: engine
0 failed, 715 passed
```

686 + 29 = 715 cases pass; the existing 686 cases are unaffected. The corpus
was originally validated by the kits against engine 0.0.19 (508 + 29 = 537
pass); the JSON-LD expectations remained stable on engine 0.0.21.

`tools/validate.py` validates the proposed corpus too: every proposed case is
checked against `schema/case.schema.json`, its identifier prefix and
uniqueness, and every `fixtures/...` path it names exists under this
directory.

## How the corpus lands

When the owner approves a compliance clause:

1. `selagraph/docs` adds the source document (proposal: a compliance guide)
   with the headings `Machinery`, `Battery passport` and `CRA` (or three
   clauses) and merges it.
2. `selagraph/testsuite` adds `compliance` to `manifest.yaml`; maps the
   document to that source in `traceability/aliases.yaml` (`documents:
   compliance: { source: sources/<document>/document.adoc }`) with aliases
   `compliance#machinery`, `compliance#battery-passport`, `compliance#cra`;
   copies `cases/` to `cases/compliance/` and `fixtures/compliance/` to
   `fixtures/compliance/`; regenerates the crosswalk, coverage report and
   matrix; and runs the gate.
3. `selagraph/selagraph-models` optionally publishes the three models in the
   registry; the fixtures remain the suite's copy either way.
4. The runtime releases re-record their matrix rows against the new suite
   digest and the runtime suites pass the 29 new cases.

## Cross-references

- selagraph/selagraph#33 — build 2027 compliance kits (the kits and
  `shared/validation-plan.md`).
- selagraph/selagraph#42 — compliance-kit design partners and execution.
- selagraph/testsuite#22 — add conformance cases for 0.0.20–0.0.21 features
  and compliance kits.
- selagraph/docs#70 — Edition 1.0 alignment, links and testsuite count sync.
