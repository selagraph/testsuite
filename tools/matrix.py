#!/usr/bin/env python3
"""Verify, record and publish the per-runtime conformance matrix.

`matrix/matrix.yaml` is the source of the matrix: the suite identity and the
per-runtime conformance class results (Selagraph R8, *Conformance classes*).
`matrix/matrix.md` and `matrix/matrix.json` are the rendered page data.
`matrix/matrix.schema.json` is its JSON Schema.

Commands:

    python3 tools/matrix.py check
        Validate the matrix (schema, suite digest, class totals, runtime
        counts, status) and that the rendered page data is current.

    python3 tools/matrix.py check-releases
        As `check`, and fetch the latest published release of the engine and
        of each runtime (crates.io, PyPI, RubyGems, npm) and fail when the
        matrix records a different runtime or engine version (version drift).

    python3 tools/matrix.py record --name <runtime> --repository <owner/repo>
        --kind engine|binding --engine-version <v> [--runtime-version <v>]
        --result <file> [--recorded YYYY-MM-DD] [--source <text>]
        Upsert one runtime result and re-render the matrix. `--result` is
        either JSON (`{"classes": {...}}`, or a binding's
        `{"passed": N, "failed": M}` for the `engine` class) or the text
        output of `selagraph test --conformance`.

    python3 tools/matrix.py render
        Rewrite `matrix/matrix.md` and `matrix/matrix.json` from the YAML.

The matrix carries a row for each runtime of the org: the engine
`selagraph-rs` and the bindings `selagraph-py`, `selagraph-ruby` and
`selagraph-ts`. The R8 conformance classes are cumulative and follow the
engine's mapping:

    reader     read and diagnose cases of core-1 and r7
    evaluator  reader plus evaluate cases of core-1 and core-2
    validator  evaluator plus diagnose cases of core-2 and ext-rules
    projector  validator plus every project case
    engine     every case of the suite
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml

LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def load_yaml(text: str):
    return yaml.load(text, Loader=LOADER)

try:
    from jsonschema import Draft202012Validator
except ImportError:  # pragma: no cover - the CI installs jsonschema
    Draft202012Validator = None

ROOT = Path(__file__).resolve().parent.parent
MATRIX_DIR = ROOT / "matrix"
MATRIX_YAML = MATRIX_DIR / "matrix.yaml"
MATRIX_MD = MATRIX_DIR / "matrix.md"
MATRIX_JSON = MATRIX_DIR / "matrix.json"
MATRIX_SCHEMA = MATRIX_DIR / "matrix.schema.json"

CLASSES = ("reader", "evaluator", "validator", "projector", "engine")
RESULT_RE = re.compile(r"^(\d+) failed, (\d+) passed$")
CLASS_RE = re.compile(r"^class: ([a-z]+)$")

# Every runtime of the org has a row: the engine and the three bindings.
# `record` orders the rows in this sequence and `check` requires them all.
RUNTIMES = (
    ("selagraph-rs", "selagraph/selagraph-rs", "engine"),
    ("selagraph-py", "selagraph/selagraph-py", "binding"),
    ("selagraph-ruby", "selagraph/selagraph-ruby", "binding"),
    ("selagraph-ts", "selagraph/selagraph-ts", "binding"),
)
RUNTIME_NAMES = tuple(name for name, _, _ in RUNTIMES)
RUNTIME_REPOSITORIES = {name: repository for name, repository, _ in RUNTIMES}
RUNTIME_KINDS = {name: kind for name, _, kind in RUNTIMES}
RELEASES = {
    "selagraph-rs": ("crates.io", "https://crates.io/api/v1/crates/selagraph"),
    "selagraph-py": ("PyPI", "https://pypi.org/pypi/selagraph/json"),
    "selagraph-ruby": (
        "RubyGems",
        "https://rubygems.org/api/v1/versions/selagraph.json",
    ),
    "selagraph-ts": ("npm", "https://registry.npmjs.org/selagraph"),
}
VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


class MatrixError(Exception):
    """A malformed matrix, result or command argument."""


def case_files() -> list[Path]:
    return sorted((ROOT / "cases").rglob("*.yaml"))


def suite_digest() -> str:
    """The digest naming the suite content: manifest, case schema and cases."""
    digest = hashlib.sha3_256()
    files = [ROOT / "manifest.yaml", ROOT / "schema" / "case.schema.json", *case_files()]
    for file in files:
        digest.update(file.relative_to(ROOT).as_posix().encode())
        digest.update(b"\0")
        digest.update(file.read_bytes())
        digest.update(b"\0")
    return "sha3-256:" + digest.hexdigest()


def class_index(document: str, kind: str) -> int:
    """The narrowest R8 conformance class that claims a case (0..4)."""
    if kind in ("read", "diagnose") and document in ("core-1", "r7"):
        return 0
    if kind == "evaluate" and document in ("core-1", "core-2"):
        return 1
    if kind == "diagnose" and document in ("core-2", "ext-rules"):
        return 2
    if kind == "project":
        return 3
    return 4


def suite_summary() -> dict:
    manifest = load_yaml((ROOT / "manifest.yaml").read_text()) or {}
    counts = [0] * len(CLASSES)
    total = 0
    for file in case_files():
        data = load_yaml(file.read_text()) or {}
        for case in data.get("cases", []):
            total += 1
            clause = str(case.get("clause", ""))
            document = clause.split("#", 1)[0] if "#" in clause else str(case.get("id", "")).split("/", 1)[0]
            index = class_index(document, str(case.get("kind", "")))
            for position in range(index, len(CLASSES)):
                counts[position] += 1
    return {
        "name": manifest.get("suite", "selagraph-conformance"),
        "edition": manifest.get("edition", 5),
        "digest": suite_digest(),
        "cases": total,
        "classes": dict(zip(CLASSES, counts)),
    }


def load_matrix() -> dict:
    if not MATRIX_YAML.is_file():
        raise MatrixError(f"{MATRIX_YAML.relative_to(ROOT)}: the matrix is missing")
    data = load_yaml(MATRIX_YAML.read_text()) or {}
    if not isinstance(data, dict):
        raise MatrixError(f"{MATRIX_YAML.relative_to(ROOT)}: the matrix is not a mapping")
    return data


def schema_validate(data: dict) -> list[str]:
    if Draft202012Validator is None:
        raise MatrixError("jsonschema is required: pip install pyyaml jsonschema")
    schema = json.loads(MATRIX_SCHEMA.read_text())
    validator = Draft202012Validator(schema)
    return [
        f"matrix.yaml: {error.message} at {list(error.path)}"
        for error in validator.iter_errors(data)
    ]


def check_matrix(data: dict) -> list[str]:
    problems = schema_validate(data)
    if problems:
        return problems
    summary = suite_summary()
    suite = data["suite"]
    if suite["name"] != summary["name"]:
        problems.append(
            f"matrix.yaml: suite name {suite['name']!r} is not {summary['name']!r}"
        )
    if suite["edition"] != summary["edition"]:
        problems.append(
            f"matrix.yaml: suite edition {suite['edition']!r} is not {summary['edition']!r}"
        )
    if suite["cases"] != summary["cases"]:
        problems.append(
            f"matrix.yaml: suite cases {suite['cases']} is not {summary['cases']}"
        )
    if suite["digest"] != summary["digest"]:
        problems.append(
            "matrix.yaml: suite digest is stale for the current cases; "
            "record or render the matrix again"
        )
    for name in CLASSES:
        if suite["classes"][name] != summary["classes"][name]:
            problems.append(
                f"matrix.yaml: suite class {name} is {suite['classes'][name]}, "
                f"the cases give {summary['classes'][name]}"
            )
    seen: set[str] = set()
    for runtime in data["runtimes"]:
        name = runtime["name"]
        if name in seen:
            problems.append(f"matrix.yaml: duplicate runtime {name!r}")
        seen.add(name)
        expected_repository = RUNTIME_REPOSITORIES.get(name)
        if expected_repository is not None:
            if runtime["repository"] != expected_repository:
                problems.append(
                    f"matrix.yaml: runtime {name!r} repository "
                    f"{runtime['repository']!r} is not {expected_repository!r}"
                )
            expected_kind = RUNTIME_KINDS[name]
            if runtime["kind"] != expected_kind:
                problems.append(
                    f"matrix.yaml: runtime {name!r} kind {runtime['kind']!r} is not "
                    f"{expected_kind!r}"
                )
        runtime_version = runtime.get("runtime_version")
        if not isinstance(runtime_version, str) or not VERSION_RE.match(runtime_version):
            problems.append(
                f"matrix.yaml: runtime {name!r} records no runtime version; "
                "record --runtime-version <v>"
            )
        elif runtime["kind"] == "engine" and runtime["engine_version"] != runtime_version:
            problems.append(
                f"matrix.yaml: the engine runtime {name!r} records engine "
                f"{runtime['engine_version']!r} but runtime {runtime_version!r}"
            )
        classes = runtime["classes"]
        if "engine" not in classes:
            problems.append(
                f"matrix.yaml: runtime {name!r} records no engine class result"
            )
        if runtime["kind"] == "engine" and set(classes) != set(CLASSES):
            problems.append(
                f"matrix.yaml: the engine runtime {name!r} must record every class; "
                f"missing {sorted(set(CLASSES) - set(classes))}"
            )
        for class_name, result in classes.items():
            expected = summary["classes"][class_name]
            total = result["passed"] + result["failed"]
            if total != expected:
                problems.append(
                    f"matrix.yaml: runtime {name!r} class {class_name} records "
                    f"{total} cases, the current suite class has {expected}"
                )
        all_passed = all(result["failed"] == 0 for result in classes.values())
        expected_status = "pass" if all_passed else "fail"
        if runtime["status"] != expected_status:
            problems.append(
                f"matrix.yaml: runtime {name!r} status {runtime['status']!r} is not "
                f"{expected_status!r} for its counts"
            )
        if runtime["recorded"] > data["updated"]:
            problems.append(
                f"matrix.yaml: runtime {name!r} is recorded after the matrix update"
            )
    for name in RUNTIME_NAMES:
        if name not in seen:
            problems.append(
                f"matrix.yaml: no row for runtime {name!r}; every runtime of the "
                "org (selagraph-rs, selagraph-py, selagraph-ruby, selagraph-ts) "
                "has a row"
            )
    return problems


def parse_version(text: dict | str) -> tuple[int, ...]:
    """A version string as a comparable tuple; raises MatrixError."""
    if isinstance(text, str) and VERSION_RE.match(text):
        return tuple(int(part) for part in text.split("."))
    raise MatrixError(f"{text!r} is not a version of the form X.Y.Z")


def latest_engine_release(payload: dict) -> str:
    """The latest crates.io release of the `selagraph` engine crate."""
    crate = payload.get("crate") or {}
    version = crate.get("max_stable_version") or crate.get("max_version")
    if isinstance(version, str) and VERSION_RE.match(version):
        return version
    versions = [
        entry.get("num")
        for entry in payload.get("versions", [])
        if isinstance(entry.get("num"), str)
        and VERSION_RE.match(entry["num"])
        and not entry.get("yanked", False)
    ]
    if not versions:
        raise MatrixError("crates.io reports no stable selagraph release")
    return max(versions, key=parse_version)


def latest_python_release(payload: dict) -> str:
    """The latest PyPI release of `selagraph`."""
    version = (payload.get("info") or {}).get("version")
    if isinstance(version, str) and VERSION_RE.match(version):
        return version
    raise MatrixError("PyPI reports no stable selagraph release")


def latest_ruby_release(payload: list) -> str:
    """The latest RubyGems release of the `selagraph` gem."""
    versions = [
        entry.get("number")
        for entry in payload
        if isinstance(entry, dict)
        and isinstance(entry.get("number"), str)
        and VERSION_RE.match(entry["number"])
        and not entry.get("prerelease", False)
    ]
    if not versions:
        raise MatrixError("RubyGems reports no stable selagraph release")
    return max(versions, key=parse_version)


def latest_npm_release(payload: dict) -> str:
    """The latest npm release of the `selagraph` package."""
    version = (payload.get("dist-tags") or {}).get("latest")
    if isinstance(version, str) and VERSION_RE.match(version):
        return version
    raise MatrixError("npm reports no latest selagraph release")


def fetch_json(url: str) -> object:
    request = urllib.request.Request(
        url, headers={"User-Agent": "selagraph-testsuite-matrix/1.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
        raise MatrixError(f"{url}: cannot read the release metadata: {error}") from error


def latest_releases(fetcher=fetch_json) -> dict[str, str]:
    """The latest published release version of the engine and each runtime."""
    parsers = {
        "selagraph-rs": latest_engine_release,
        "selagraph-py": latest_python_release,
        "selagraph-ruby": latest_ruby_release,
        "selagraph-ts": latest_npm_release,
    }
    releases: dict[str, str] = {}
    for name, (source, url) in RELEASES.items():
        releases[name] = parsers[name](fetcher(url))
    return releases


def check_releases(data: dict, latest: dict[str, str]) -> list[str]:
    """Compare each runtime row with the latest published release version:
    a row older or newer than the published release is version drift."""
    problems: list[str] = []
    rows = {runtime["name"]: runtime for runtime in data["runtimes"]}
    for name in RUNTIME_NAMES:
        runtime = rows.get(name)
        published = latest.get(name)
        if runtime is None or published is None:
            continue
        recorded = runtime.get("runtime_version")
        if not isinstance(recorded, str) or not VERSION_RE.match(recorded):
            continue
        if recorded != published:
            problems.append(
                f"matrix.yaml: runtime {name!r} records {recorded} but the latest "
                f"published release is {published}; record the release run with "
                "`python3 tools/matrix.py record`"
            )
        if runtime["kind"] == "engine" and runtime["engine_version"] != published:
            problems.append(
                f"matrix.yaml: engine {name!r} records {runtime['engine_version']} "
                f"but the latest published engine release is {published}"
            )
    return problems


def render_markdown(data: dict) -> str:
    suite = data["suite"]
    lines = [
        "# Selagraph conformance matrix",
        "",
        "The per-runtime conformance matrix of the Selagraph conformance suite "
        "(R8). Generated by `tools/matrix.py` from `matrix/matrix.yaml`; do not "
        "edit by hand. See `matrix/README.md` for how runtimes update it.",
        "",
        "- Specification series: https://www.selagraph.org/docs/",
        "- Runtimes: "
        + ", ".join(
            f"https://github.com/{RUNTIME_REPOSITORIES[name]}" for name in RUNTIME_NAMES
        ),
        f"- Suite: `{suite['name']}` (edition {suite['edition']})",
        f"- Cases: {suite['cases']}",
        "- Class sizes: "
        + ", ".join(f"`{name}` {suite['classes'][name]}" for name in CLASSES),
        f"- Suite digest: `{suite['digest']}`",
        f"- Updated: {data['updated']}",
        "",
        "| Runtime | Kind | Runtime version | Engine version | Recorded | "
        + " | ".join(f"`{name}`" for name in CLASSES)
        + " | Status |",
        "|---|---|---|---|---|" + "---|" * len(CLASSES) + "---|",
    ]
    for runtime in data["runtimes"]:
        cells = []
        for name in CLASSES:
            result = runtime["classes"].get(name)
            if result is None:
                cells.append("—")
            else:
                cells.append(
                    f"{result['passed']} / {suite['classes'][name]}"
                    + (f" ({result['failed']} failed)" if result["failed"] else "")
                )
        lines.append(
            "| `{name}` | {kind} | {runtime_version} | {engine_version} | {recorded} | {classes} | {status} |".format(
                name=runtime["name"],
                kind=runtime["kind"],
                runtime_version=runtime.get("runtime_version") or "—",
                engine_version=runtime["engine_version"],
                recorded=runtime["recorded"],
                classes=" | ".join(cells),
                status=runtime["status"],
            )
        )
    lines.append("")
    sources = [
        (runtime["name"], runtime.get("source"))
        for runtime in data["runtimes"]
        if runtime.get("source")
    ]
    if sources:
        lines.append("## Sources")
        lines.append("")
        for name, source in sources:
            lines.append(f"- `{name}`: {source}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_json(data: dict) -> str:
    return json.dumps(data, indent=2, sort_keys=False, ensure_ascii=False) + "\n"


def write_rendered(data: dict) -> None:
    MATRIX_DIR.mkdir(parents=True, exist_ok=True)
    MATRIX_MD.write_text(render_markdown(data))
    MATRIX_JSON.write_text(render_json(data))


def write_yaml(data: dict) -> None:
    header = (
        "# The per-runtime conformance matrix of the Selagraph conformance suite.\n"
        "# Source of matrix/matrix.md and matrix/matrix.json; generated and\n"
        "# validated by tools/matrix.py. See matrix/README.md for how a runtime\n"
        "# records a result against the current suite.\n"
    )
    MATRIX_YAML.write_text(
        header
        + yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000)
    )


def parse_result(text: str) -> dict:
    """Parse a runtime result: JSON classes, JSON binding result or CLI text."""
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as error:
            raise MatrixError(f"the result JSON does not parse: {error}") from error
        if isinstance(data, dict) and isinstance(data.get("classes"), dict):
            collected = {}
            for name, result in data["classes"].items():
                collected[name] = {
                    "passed": int(result["passed"]),
                    "failed": int(result["failed"]),
                }
            return collected
        if isinstance(data, dict) and "passed" in data and "failed" in data:
            return {
                "engine": {
                    "passed": int(data["passed"]),
                    "failed": int(data["failed"]),
                }
            }
        raise MatrixError(
            "the result JSON names neither `classes` nor `passed`/`failed`"
        )
    collected: dict[str, dict] = {}
    current: str | None = None
    for line in text.splitlines():
        line = line.strip()
        match = CLASS_RE.match(line)
        if match:
            current = match.group(1)
            continue
        match = RESULT_RE.match(line)
        if match and current is not None:
            failed, passed = int(match.group(1)), int(match.group(2))
            collected[current] = {"passed": passed, "failed": failed}
            current = None
    if not collected:
        raise MatrixError(
            "the result names no class result: expected JSON classes or "
            "`selagraph test --conformance` output (`class: <name>` then "
            "`<failed> failed, <passed> passed`)"
        )
    return collected


def record(args) -> int:
    if args.name not in RUNTIME_REPOSITORIES:
        raise MatrixError(
            f"unknown runtime {args.name!r}; the matrix carries rows for "
            + ", ".join(RUNTIME_NAMES)
        )
    if args.repository != RUNTIME_REPOSITORIES[args.name]:
        raise MatrixError(
            f"runtime {args.name!r} is {RUNTIME_REPOSITORIES[args.name]!r}, not "
            f"{args.repository!r}"
        )
    if args.kind != RUNTIME_KINDS[args.name]:
        raise MatrixError(
            f"runtime {args.name!r} is a {RUNTIME_KINDS[args.name]!r}, not "
            f"{args.kind!r}"
        )
    if not args.runtime_version or not VERSION_RE.match(args.runtime_version):
        raise MatrixError(
            "record needs --runtime-version <X.Y.Z>, the exact runtime version"
        )
    data = load_matrix()
    result_path = Path(args.result)
    if not result_path.is_file():
        raise MatrixError(f"{args.result}: no such result file")
    classes = parse_result(result_path.read_text())
    unknown = [name for name in classes if name not in CLASSES]
    if unknown:
        raise MatrixError(f"unknown conformance class(es): {', '.join(unknown)}")
    summary = suite_summary()
    if args.suite_digest and args.suite_digest != summary["digest"]:
        raise MatrixError(
            f"the result was run against suite digest {args.suite_digest}, "
            f"the current suite is {summary['digest']}; re-run the suite at the "
            "current digest before recording"
        )
    data["suite"] = summary
    recorded = args.recorded or datetime.date.today().isoformat()
    datetime.date.fromisoformat(recorded)
    runtimes = [runtime for runtime in data.get("runtimes", []) if runtime.get("name") != args.name]
    entry = {
        "name": args.name,
        "repository": args.repository,
        "kind": args.kind,
        "runtime_version": args.runtime_version,
        "engine_version": args.engine_version,
        "recorded": recorded,
        "status": "pass" if all(item["failed"] == 0 for item in classes.values()) else "fail",
        "classes": {name: classes[name] for name in CLASSES if name in classes},
    }
    if args.source:
        entry["source"] = args.source
    runtimes.append(entry)
    order = {name: index for index, name in enumerate(RUNTIME_NAMES)}
    runtimes.sort(key=lambda runtime: (order.get(runtime["name"], len(order)), runtime["name"]))
    data["runtimes"] = runtimes
    data["updated"] = max(data.get("updated", recorded), recorded)
    problems = check_matrix(data)
    if problems:
        for problem in problems:
            print("FAIL", problem)
        return 1
    write_yaml(data)
    write_rendered(data)
    print(
        f"recorded {args.name} against suite {summary['digest'][:23]} "
        f"({summary['cases']} cases): {entry['status']}"
    )
    return 0


def matrix_problems(data: dict) -> list[str]:
    """The matrix is valid, current against the suite, and its rendered pages
    are fresh."""
    problems = check_matrix(data)
    if problems:
        return problems
    if not MATRIX_MD.is_file() or MATRIX_MD.read_text() != render_markdown(data):
        problems.append(
            f"{MATRIX_MD.relative_to(ROOT)}: the rendered page is stale; "
            "run `python3 tools/matrix.py render`"
        )
    if not MATRIX_JSON.is_file() or MATRIX_JSON.read_text() != render_json(data):
        problems.append(
            f"{MATRIX_JSON.relative_to(ROOT)}: the rendered page data is stale; "
            "run `python3 tools/matrix.py render`"
        )
    return problems


def check() -> int:
    try:
        data = load_matrix()
        problems = matrix_problems(data)
    except MatrixError as error:
        print(f"matrix: {error}", file=sys.stderr)
        return 1
    for problem in problems:
        print("FAIL", problem)
    if problems:
        return 1
    print(
        f"matrix is current: {len(data['runtimes'])} runtimes, "
        f"suite {data['suite']['cases']} cases, digest {data['suite']['digest'][:23]}"
    )
    return 0


def check_releases_command() -> int:
    """`check`, and the runtime rows record the latest published releases."""
    try:
        data = load_matrix()
        problems = matrix_problems(data)
        latest = latest_releases()
        if not problems:
            problems.extend(check_releases(data, latest))
    except MatrixError as error:
        print(f"matrix: {error}", file=sys.stderr)
        return 1
    for problem in problems:
        print("FAIL", problem)
    if problems:
        return 1
    print(
        "matrix releases are current: "
        + ", ".join(f"{name} {latest[name]}" for name in RUNTIME_NAMES)
    )
    return 0


def digest() -> int:
    summary = suite_summary()
    print(summary["digest"])
    return 0


def render() -> int:
    data = load_matrix()
    problems = check_matrix(data)
    for problem in problems:
        print("FAIL", problem)
    if problems:
        return 1
    write_rendered(data)
    print(f"rendered {MATRIX_MD.relative_to(ROOT)} and {MATRIX_JSON.relative_to(ROOT)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("check")
    subparsers.add_parser("check-releases")
    subparsers.add_parser("digest")
    subparsers.add_parser("render")
    record_parser = subparsers.add_parser("record")
    record_parser.add_argument("--name", required=True)
    record_parser.add_argument("--repository", required=True)
    record_parser.add_argument("--kind", choices=("engine", "binding"), required=True)
    record_parser.add_argument("--runtime-version", default=None)
    record_parser.add_argument("--engine-version", required=True)
    record_parser.add_argument("--recorded", default=None)
    record_parser.add_argument("--source", default=None)
    record_parser.add_argument(
        "--suite-digest",
        default=None,
        help="the suite digest the release CI ran; refuses a stale result",
    )
    record_parser.add_argument("--result", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            return check()
        if args.command == "check-releases":
            return check_releases_command()
        if args.command == "digest":
            return digest()
        if args.command == "render":
            return render()
        return record(args)
    except MatrixError as error:
        print(f"matrix: {error}", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"matrix: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
