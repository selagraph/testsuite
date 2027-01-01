# The conformance matrix — how runtimes update it

`matrix/matrix.yaml` is the published per-runtime conformance matrix of the
Selagraph conformance suite (R8). It records:

- the suite identity: its name, edition, case digest (`sha3-256`, computed
  over `manifest.yaml`, `schema/case.schema.json` and every case file under
  `cases/`), the total case count and the cumulative size of each R8
  conformance class (`reader`, `evaluator`, `validator`, `projector`,
  `engine`);
- a row for **every runtime of the org** — the engine `selagraph-rs` and the
  three bindings `selagraph-py`, `selagraph-ruby` and `selagraph-ts`: its
  repository, kind (`engine` or `binding`), exact runtime version, engine
  version, the date recorded, its status and its pass/fail counts per
  conformance class.

`matrix/matrix.md` is the human-readable page and `matrix/matrix.json` is the
same data as JSON for a site or dashboard. All three files are generated from
`matrix/matrix.yaml` by `tools/matrix.py`; CI runs `tools/matrix.py check`
(and `check-releases`) and uploads `matrix/` as the `conformance-matrix`
artifact. The specification series is at
[selagraph.org/docs](https://www.selagraph.org/docs/); the runtimes live at
[selagraph/selagraph-rs](https://github.com/selagraph/selagraph-rs),
[selagraph/selagraph-py](https://github.com/selagraph/selagraph-py),
[selagraph/selagraph-ruby](https://github.com/selagraph/selagraph-ruby) and
[selagraph/selagraph-ts](https://github.com/selagraph/selagraph-ts).

## The gate

`tools/matrix.py check` fails when:

- the suite digest, case count or any class size in `matrix.yaml` does not
  match the current cases (a case change requires refreshing the matrix);
- a runtime row is missing (all four rows — `selagraph-rs`, `selagraph-py`,
  `selagraph-ruby`, `selagraph-ts` — are required), has the wrong
  repository or kind, or records no exact `X.Y.Z` runtime version;
- a runtime's per-class `passed + failed` does not equal the class size, its
  `status` does not agree with its counts, or it was recorded after the
  matrix `updated` date;
- `matrix/matrix.md` or `matrix/matrix.json` is stale against the YAML.

`tools/matrix.py check-releases` runs the same check and also fetches the
latest published release of the engine (`selagraph` on crates.io) and of each
runtime (`selagraph` on PyPI, RubyGems and npm) and fails when a row records
a different runtime version (or engine version, for `selagraph-rs`) than the
latest published release. CI runs it in the `matrix-releases` job, so a
release that lands without its matrix row fails the build until the release
run is recorded.

`tools/matrix.py digest` prints the current suite digest. It is the value a
runtime's release CI passes to `record --suite-digest` to prove the result
was run against the suite now in the repository.

## How a runtime records its result

Run the conformance suite of the runtime against the current suite and record
the result in a small JSON file:

```json
{
  "classes": {
    "reader": {"passed": 25, "failed": 0},
    "evaluator": {"passed": 54, "failed": 0},
    "validator": {"passed": 131, "failed": 0},
    "projector": {"passed": 197, "failed": 0},
    "engine": {"passed": 686, "failed": 0}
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
`test` verb runs the full suite and returns `{ok, passed, failed, failures}`:
the `engine` class counts are `passed` and `failed`, and the failure list
(identifier and clause) gives the per-class counts — a failing case counts in
every class that covers it (the classes are cumulative, with the same mapping
as `tools/matrix.py`). A result may therefore be recorded as the engine class
alone (`{"passed": N, "failed": M}`) or with the per-class breakdown; this
matrix records the breakdown for every runtime.

Record the run from the runtime repository after its CI is green:

```sh
python3 tools/matrix.py record \
  --name selagraph-py \
  --repository selagraph/selagraph-py \
  --kind binding \
  --runtime-version 0.0.9 \
  --engine-version 0.0.21 \
  --suite-digest "$(python3 tools/matrix.py digest)" \
  --source "CI run https://github.com/selagraph/selagraph-py/actions/runs/<id>" \
  --result conformance-result.json
```

`record` accepts JSON class counts, a binding's `{passed, failed}` result, or
the text output of `selagraph test --conformance` (the `class: <name>` and
`<failed> failed, <passed> passed` lines). It refuses an unknown runtime, a
repository or kind that is not the runtime's, a missing runtime version, and
a `--suite-digest` that differs from the current suite (the result is stale
and must be re-run). It upserts the runtime entry, updates the suite digest
and class totals from the current suite, sets `status` to `pass` when every
recorded class has no failure, regenerates `matrix/matrix.md` and
`matrix/matrix.json`, and runs `check` before writing — a record that would
leave the matrix inconsistent is refused. Open a pull request with the three
matrix files.

## Release-time recording

Every runtime repository records its row at release time, after the release
artifacts are published:

1. Check out the released tag and `selagraph/testsuite` at the released
   suite commit (the `testsuite/` submodule of the engine release tag or the
   testsuite commit named in the release).
2. Run the runtime's conformance suite against that checkout
   (`selagraph test --conformance testsuite/` for the engine; the bound
   `test` verb for a binding) and save its result as `conformance-result.json`.
3. Compute the digest: `python3 testsuite/tools/matrix.py digest` (or
   `python3 tools/matrix.py digest` in the testsuite repository).
4. Record the row against that digest with `tools/matrix.py record` as above
   (`--runtime-version` and `--engine-version` the exact released versions,
   `--source` the CI run URL), and open a pull request to
   `selagraph/testsuite` with `matrix/matrix.{yaml,md,json}`.

The runtime release workflow may run steps 2–4 in a job that checks out
`selagraph/testsuite` (with a token that can open the PR) and runs
`python3 tools/matrix.py record ... --suite-digest <digest>`. The suite
repository never fabricates a runtime result: every row names the exact
runtime version, engine version, suite digest and CI run it came from.

## When the matrix is refreshed

- On every pull request that changes a case: the suite digest and class totals
  change, so `tools/matrix.py check` fails until the matrix is refreshed; a
  runtime's recorded counts must be re-recorded against the new suite.
- On a runtime release: the release records its row as above; the
  `matrix-releases` CI job fails on the version drift until it is recorded.
- On a runtime whose release is pending its next engine bind: the row records
  the current release honestly against the current suite (status `fail` when
  it fails the newly added cases), with the pending release noted in the pull
  request; the next release re-records the row.
- Manually: `python3 tools/matrix.py render` rewrites `matrix/matrix.md` and
  `matrix/matrix.json` from `matrix/matrix.yaml`.

The matrix is data, not a claim of general correctness: a runtime row names
the exact suite digest, engine version and runtime version it was recorded
against.
