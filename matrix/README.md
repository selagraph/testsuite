# The conformance matrix — how runtimes update it

`matrix/matrix.yaml` is the published per-runtime conformance matrix of the
Selagraph conformance suite (R8). It records:

- the suite identity: its name, edition, case digest (`sha3-256`, computed
  over `manifest.yaml`, `schema/case.schema.json` and every case file under
  `cases/`), the total case count and the cumulative size of each R8
  conformance class (`reader`, `evaluator`, `validator`, `projector`,
  `engine`);
- for each runtime, its repository, kind (`engine` or `binding`), runtime
  version, engine version, the date recorded, its status and its pass/fail
  counts per conformance class.

`matrix/matrix.md` is the human-readable page and `matrix/matrix.json` is the
same data as JSON for a site or dashboard. All three files are generated from
`matrix/matrix.yaml` by `tools/matrix.py`; CI runs `tools/matrix.py check` and
uploads `matrix/` as the `conformance-matrix` artifact.

## How a runtime updates the matrix

Run the conformance suite of the runtime against the current suite and record
the result in a small JSON file:

```json
{
  "classes": {
    "reader": {"passed": 18, "failed": 0},
    "evaluator": {"passed": 38, "failed": 0},
    "validator": {"passed": 101, "failed": 0},
    "projector": {"passed": 137, "failed": 0},
    "engine": {"passed": 508, "failed": 0}
  }
}
```

For the engine (`selagraph-rs`) run each R8 class:

```sh
selagraph test --conformance testsuite/ --class reader
selagraph test --conformance testsuite/ --class evaluator
selagraph test --conformance testsuite/ --class validator
selagraph test --conformance testsuite/ --class projector
selagraph test --conformance testsuite/ --class engine
```

For a binding (`selagraph-py`, `selagraph-ruby`, `selagraph-ts`) the bound
`test` verb runs the full suite, the `engine` class; record that class (the
five-class breakdown is the engine's).

Record the run from the runtime repository after its CI is green:

```sh
python3 tools/matrix.py record \
  --name selagraph-py \
  --repository selagraph/selagraph-py \
  --kind binding \
  --runtime-version 0.0.7 \
  --engine-version 0.0.19 \
  --source "CI run https://github.com/selagraph/selagraph-py/actions/runs/<id>" \
  --result conformance-result.json
```

`record` also accepts the raw text output of `selagraph test --conformance`
(the `class: <name>` and `<failed> failed, <passed> passed` lines). It upserts
the runtime entry, updates the suite digest and class totals from the current
suite, sets `status` to `pass` when every recorded class has no failure, and
regenerates `matrix/matrix.md` and `matrix/matrix.json`. Open a pull request
with the three matrix files; `tools/matrix.py check` validates the schema, the
suite digest and class totals, that the recorded counts add up to the class
size and that `matrix.md` / `matrix.json` are current.

## When the matrix is refreshed

- On every pull request that changes a case: the suite digest and class totals
  change, so `tools/matrix.py check` fails until the matrix is refreshed; a
  runtime's recorded counts must be re-recorded against the new suite.
- On a runtime release: the runtime's CI records the run against the current
  suite and opens the matrix pull request (the suite repository never
  fabricates a runtime result).
- Manually: `python3 tools/matrix.py render` rewrites `matrix/matrix.md` and
  `matrix/matrix.json` from `matrix/matrix.yaml`.

The matrix is data, not a claim of general correctness: a runtime row names
the exact suite digest and engine version it was recorded against.
