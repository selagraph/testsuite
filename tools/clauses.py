#!/usr/bin/env python3
"""Generate and check the clause/SHALL crosswalk of the conformance suite.

The suite's cases name the clause of the specification series they test
(`<document>#<clause>`). The specification sources live in selagraph/docs;
this tool reads them and writes the locked crosswalk the validator resolves
case clauses against:

* `traceability/clauses.yaml` — every clause of every suite document: its
  identifier, title, heading level and source line;
* `traceability/shall.yaml` — every SHALL statement of those documents: its
  identifier, clause, source line and text.

The sources are parsed from the AsciiDoc documents with the heading structure
tracked: a SHALL statement in the `Purpose`, `Syntax`, `Notes` or
`Implementation notes` subsection belongs to the clause of its enclosing
heading, and the front matter, terms, normative references and bibliography
are not clauses. `traceability/aliases.yaml` maps the few stable short clause
identifiers and the Extension 12 `interchange` class to their headings.

Usage:

    python3 tools/clauses.py generate --docs /path/to/selagraph/docs
    python3 tools/clauses.py check --docs /path/to/selagraph/docs

`generate` rewrites the two lock files; `check` regenerates them in memory and
exits non-zero when the committed crosswalk is stale (a clause was renamed,
added or removed, or a SHALL statement changed). Both commands exit 1 on a
malformed alias, a missing source document or an unresolvable clause.

The docs repository is optional for `tools/validate.py`; it uses the committed
lock. CI checks out selagraph/docs and runs `check`, so a stale clause fails the
build instead of silently drifting.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

import yaml

LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def load_yaml(text: str):
    return yaml.load(text, Loader=LOADER)

ROOT = Path(__file__).resolve().parent.parent
TRACEABILITY = ROOT / "traceability"
ALIASES_FILE = TRACEABILITY / "aliases.yaml"
CLAUSES_FILE = TRACEABILITY / "clauses.yaml"
SHALL_FILE = TRACEABILITY / "shall.yaml"

HEADING = re.compile(r"^(={2,7})\s+(.+?)\s*$")
GENERIC_HEADINGS = frozenset({"purpose", "syntax", "notes", "implementation-notes"})
# Sections that are front matter or back matter, not clauses of the series.
# `terms and definitions` and `normative references` are skipped with their
# whole subtree; a top-level `Bibliography` is the back-matter bibliography,
# while a level-three Bibliography clause (Extension 9) is a real clause.
SKIPPED_SECTIONS = frozenset({"terms-and-definitions", "normative-references"})
SHALL_WORD = re.compile(r"\bSHALL\b")
LIST_ITEM = re.compile(r"^(?:\d+\.|[-*])\s+")
BLOCK_DELIMITERS = ("----", "....", "====", "|===")


class CrosswalkError(Exception):
    """A malformed source, alias or crosswalk."""


def slugify(title: str) -> str:
    """The clause slug of a heading title: lowercase ASCII words joined by `-`."""
    text = title.replace("`", "")
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()


def load_aliases(path: Path = ALIASES_FILE) -> tuple[dict[str, str], dict[str, str]]:
    """Return (document source overrides, heading aliases by (document, slug)).

    The aliases are returned keyed by `(document, heading_slug) -> clause
    suffix`; an alias whose `heading` is written as a title is slugified.
    """
    if not path.is_file():
        raise CrosswalkError(f"{path}: the clause alias file is missing")
    data = load_yaml(path.read_text()) or {}
    documents: dict[str, str] = {}
    for document, meta in (data.get("documents") or {}).items():
        source = (meta or {}).get("source")
        if not isinstance(source, str) or not source:
            raise CrosswalkError(f"{path}: document {document!r} names no source")
        documents[document] = source
    aliases: dict[tuple[str, str], str] = {}
    seen_clauses: set[str] = set()
    for entry in data.get("aliases") or []:
        clause = entry.get("clause")
        heading = entry.get("heading")
        if not isinstance(clause, str) or "#" not in clause:
            raise CrosswalkError(f"{path}: alias clause {clause!r} is not <document>#<clause>")
        if not isinstance(heading, str) or not heading:
            raise CrosswalkError(f"{path}: alias {clause} names no heading")
        document, _, suffix = clause.partition("#")
        if not suffix:
            raise CrosswalkError(f"{path}: alias clause {clause} has no clause name")
        if clause in seen_clauses:
            raise CrosswalkError(f"{path}: duplicate alias clause {clause}")
        seen_clauses.add(clause)
        key = (document, slugify(heading))
        if key in aliases:
            raise CrosswalkError(
                f"{path}: heading {heading!r} of {document} is aliased twice"
            )
        aliases[key] = suffix
    return documents, aliases


def source_path(docs: Path, document: str, overrides: dict[str, str]) -> Path:
    relative = overrides.get(document, f"sources/{document}/document.adoc")
    return docs / relative


def _clause_id(document: str, slug: str, aliases: dict[tuple[str, str], str]) -> str:
    return f"{document}#{aliases.get((document, slug), slug)}"


def parse_document(path: Path, document: str, aliases: dict[tuple[str, str], str]):
    """Parse one specification source.

    Returns (clauses, statements): clauses as a list of
    `{id, title, level, line}` in source order (de-duplicated, the higher
    level heading preferred for a repeated slug), and SHALL statements as a
    list of `{clause, line, text}` in source order.
    """
    if not path.is_file():
        raise CrosswalkError(f"{path}: the specification source does not exist")
    lines = path.read_text().splitlines()

    stack: list[tuple[int, str, str]] = []
    clauses: list[dict] = []
    clause_index: dict[str, int] = {}
    statements: list[dict] = []

    block: str | None = None
    paragraph: list[str] = []
    paragraph_line = 0

    def skipped() -> bool:
        for level, _, slug in stack:
            if slug in SKIPPED_SECTIONS:
                return True
            if slug == "bibliography" and level == 2:
                return True
        return False

    def clause_at() -> str | None:
        if skipped():
            return None
        index = len(stack) - 1
        while index >= 0 and stack[index][2] in GENERIC_HEADINGS:
            index -= 1
        if index < 0:
            return None
        slug = stack[index][2]
        return _clause_id(document, slug, aliases)

    def flush() -> None:
        nonlocal paragraph, paragraph_line
        if not paragraph:
            return
        text = " ".join(part.strip() for part in paragraph).strip()
        text = re.sub(r"\s+", " ", text)
        text = re.sub(r"^(?:\d+\.|[-*])\s+", "", text)
        paragraph = []
        if not SHALL_WORD.search(text):
            return
        clause = clause_at()
        if clause is None:
            return
        statements.append({"clause": clause, "line": paragraph_line, "text": text})

    for number, raw in enumerate(lines, 1):
        line = raw.rstrip()
        stripped = line.strip()

        # Delimited blocks (source listings, examples, literals, tables) hold
        # examples, not prose requirements; headings inside them are content.
        if stripped in BLOCK_DELIMITERS:
            flush()
            if block == stripped:
                block = None
            elif block is None:
                block = stripped
            # A block delimiter inside another block is nested example content.
            continue
        if block is not None:
            continue

        heading = HEADING.match(line)
        if heading:
            flush()
            level = len(heading.group(1))
            title = heading.group(2).strip()
            slug = slugify(title)
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title, slug))
            if slug in GENERIC_HEADINGS or skipped():
                continue
            clause = _clause_id(document, slug, aliases)
            entry = {
                "id": clause,
                "title": title,
                "level": level,
                "line": number,
            }
            if clause in clause_index:
                existing = clauses[clause_index[clause]]
                # A repeated slug (e.g. Conformance in the introduction and
                # at the end, or Assertions chapter and clause) is one clause;
                # keep its topmost heading as the representative.
                if level < existing["level"]:
                    existing.update(
                        {"title": title, "level": level, "line": number}
                    )
            else:
                clause_index[clause] = len(clauses)
                clauses.append(entry)
            continue

        if not stripped:
            flush()
            continue

        # AsciiDoc block attributes, block titles, comments and callouts are
        # not prose; they end a paragraph.
        if (
            stripped.startswith("//")
            or stripped.startswith("[")
            or stripped.startswith(".")
            or stripped.startswith("<")
            or stripped.startswith("|")
        ):
            flush()
            continue

        if LIST_ITEM.match(stripped):
            flush()
            paragraph_line = number
            paragraph = [line]
            continue

        if not paragraph:
            paragraph_line = number
        paragraph.append(line)

    flush()
    if not clauses:
        raise CrosswalkError(f"{path}: no clauses found")
    return clauses, statements


def build(docs: Path, commit: str | None = None) -> tuple[str, str]:
    """Build the two crosswalk files from the docs tree.

    `docs` is the path to a selagraph/docs checkout (with `sources/`). The
    suite manifest supplies the documents and their order.
    """
    manifest_path = ROOT / "manifest.yaml"
    manifest = load_yaml(manifest_path.read_text()) or {}
    suite = manifest.get("suite", "selagraph-conformance")
    edition = manifest.get("edition", 5)
    documents = manifest.get("documents", [])
    if not documents:
        raise CrosswalkError(f"{manifest_path}: no documents")

    overrides, aliases = load_aliases()
    for document in overrides:
        if document not in documents:
            raise CrosswalkError(
                f"{ALIASES_FILE}: document override {document!r} is not in manifest.yaml"
            )
    for document, _ in aliases:
        if document not in documents:
            raise CrosswalkError(
                f"{ALIASES_FILE}: alias document {document!r} is not in manifest.yaml"
            )

    clauses_data: dict[str, dict] = {}
    statements: list[dict] = []
    statement_counts: dict[str, int] = {}

    for document in documents:
        path = source_path(docs, document, overrides)
        clauses, statements_in_document = parse_document(path, document, aliases)
        relative = path.relative_to(docs).as_posix()
        clauses_data[document] = {
            "source": relative,
            "clauses": clauses,
        }
        for statement in statements_in_document:
            clause = statement["clause"]
            statement_counts[clause] = statement_counts.get(clause, 0) + 1
            statements.append(
                {
                    "id": f"{clause}#shall-{statement_counts[clause]:03d}",
                    "document": document,
                    "clause": clause,
                    "line": statement["line"],
                    "text": statement["text"],
                }
            )
    all_clause_ids = {
        entry["id"]
        for document_data in clauses_data.values()
        for entry in document_data["clauses"]
    }
    for (document, heading), suffix in aliases.items():
        if f"{document}#{suffix}" not in all_clause_ids:
            raise CrosswalkError(
                f"{ALIASES_FILE}: alias {document}#{suffix} names heading {heading!r}, "
                "which the specification source does not have"
            )

    header_clauses = (
        "# Selagraph conformance suite - the clause crosswalk.\n"
        "# Generated by tools/clauses.py from the specification sources of\n"
        "# selagraph/docs; do not edit by hand. Regenerate with:\n"
        "#   python3 tools/clauses.py generate --docs <path-to-docs>\n"
    )
    clauses_document = {
        "suite": suite,
        "edition": edition,
        "source": "selagraph/docs",
        "docs_commit": commit or "unknown",
        "documents": clauses_data,
    }
    clauses_text = header_clauses + yaml.safe_dump(
        clauses_document, sort_keys=False, allow_unicode=True, width=1000
    )

    header_shall = (
        "# Selagraph conformance suite - the SHALL statements of the series.\n"
        "# Generated by tools/clauses.py from the specification sources of\n"
        "# selagraph/docs; do not edit by hand. A SHALL statement belongs to\n"
        "# the clause of its enclosing heading; `id` is\n"
        "# `<clause>#shall-<nnn>` in source order.\n"
    )
    shall_document = {
        "suite": suite,
        "edition": edition,
        "source": "selagraph/docs",
        "docs_commit": commit or "unknown",
        "total": len(statements),
        "statements": statements,
    }
    shall_text = header_shall + yaml.safe_dump(
        shall_document, sort_keys=False, allow_unicode=True, width=1000
    )
    return clauses_text, shall_text


def git_commit(docs: Path) -> str | None:
    """The commit of a docs checkout, when it is a git working tree."""
    try:
        result = subprocess.run(
            ["git", "-C", str(docs), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    commit = result.stdout.strip()
    return commit or None


def committed_commit(path: Path) -> str | None:
    if not path.is_file():
        return None
    try:
        data = load_yaml(path.read_text()) or {}
    except yaml.YAMLError:
        return None
    commit = data.get("docs_commit")
    return commit if isinstance(commit, str) and commit != "unknown" else None


def diff_summary(path: Path, expected: str) -> str:
    """A short first-difference description for a stale crosswalk file."""
    current = path.read_text()
    current_lines = current.splitlines()
    expected_lines = expected.splitlines()
    for index, (old, new) in enumerate(zip(current_lines, expected_lines), 1):
        if old != new:
            return (
                f"{path.relative_to(ROOT)}: stale at line {index}: "
                f"committed {old!r}, docs give {new!r}"
            )
    if len(current_lines) != len(expected_lines):
        return (
            f"{path.relative_to(ROOT)}: stale: committed {len(current_lines)} lines, "
            f"docs give {len(expected_lines)}"
        )
    return f"{path.relative_to(ROOT)}: stale"


def generate(docs: Path, commit: str | None) -> int:
    clauses_text, shall_text = build(docs, commit)
    TRACEABILITY.mkdir(parents=True, exist_ok=True)
    CLAUSES_FILE.write_text(clauses_text)
    SHALL_FILE.write_text(shall_text)
    clauses = load_yaml(clauses_text)["documents"]
    statement_count = load_yaml(shall_text)["total"]
    clause_count = sum(len(doc["clauses"]) for doc in clauses.values())
    print(
        f"wrote {CLAUSES_FILE.relative_to(ROOT)} ({clause_count} clauses) and "
        f"{SHALL_FILE.relative_to(ROOT)} ({statement_count} SHALL statements)"
    )
    return 0


def check(docs: Path) -> int:
    commit = committed_commit(CLAUSES_FILE) or git_commit(docs)
    clauses_text, shall_text = build(docs, commit)
    problems: list[str] = []
    for path, expected in ((CLAUSES_FILE, clauses_text), (SHALL_FILE, shall_text)):
        if not path.is_file():
            problems.append(f"{path.relative_to(ROOT)}: the crosswalk is missing")
            continue
        if path.read_text() != expected:
            problems.append(diff_summary(path, expected))
    for problem in problems:
        print("FAIL", problem)
    if problems:
        print(
            "the clause crosswalk is stale; regenerate with: "
            "python3 tools/clauses.py generate --docs <path-to-docs>"
        )
        return 1
    data = load_yaml(clauses_text)
    clause_count = sum(len(doc["clauses"]) for doc in data["documents"].values())
    statement_count = load_yaml(shall_text)["total"]
    print(
        f"crosswalk is current: {clause_count} clauses, "
        f"{statement_count} SHALL statements"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name in ("generate", "check"):
        command = subparsers.add_parser(name)
        command.add_argument(
            "--docs",
            required=True,
            type=Path,
            help="the selagraph/docs checkout (contains sources/)",
        )
        if name == "generate":
            command.add_argument(
                "--commit",
                default=None,
                help="the docs commit to record (default: git rev-parse HEAD)",
            )
    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            commit = args.commit or git_commit(args.docs)
            return generate(args.docs, commit)
        return check(args.docs)
    except CrosswalkError as error:
        print(f"clauses: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
