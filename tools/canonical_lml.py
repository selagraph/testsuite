"""Canonical LML (RS 3001 / RS 3010) parse, render and profile-manifest checks.

This is a dependency-free implementation of the subset of the LutaML LML
canonical form (RS 3001, *Canonical form*) used by the canonical LML and
profile interchange fixtures and the profile model libraries. It parses a
document into a small AST and renders it in the canonical form:

* member groups in canonical order (requires, namespaces, packages, classes,
  enums, data types, primitives, serialization mappings, associations,
  diagrams, instances), declaration order preserved within a group;
* two-space indentation, one blank line between members at every level, and a
  single trailing newline;
* the terse attribute form for an attribute with only a name and a type, and
  the block form otherwise, with canonical member order;
* canonical quoting: bare words for runs of ``[A-Za-z0-9_]`` where a scalar is
  emitted bare, double-quoted strings elsewhere.

It also parses and validates the profile manifest contract: a canonical LML
instance of ``<prefix>::Profile`` with ``name``, ``version``, ``namespace``,
``uri``, ``evaluator`` and ``constructs``, loaded by a document through
``require "<profile>/<version>"`` in a reserved namespace:

* ``selm`` -> ``https://www.selagraph.org/ns/selm#``
* ``primmel`` -> ``urn:primmel:vocab:``
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional

RESERVED_PROFILES = {
    "selm": {
        "name": "selm",
        "namespace": "selm",
        "uri": "https://www.selagraph.org/ns/selm#",
        "evaluator": "selagraph",
        "version": "1.0",
    },
    "primmel": {
        "name": "primmel",
        "namespace": "primmel",
        "uri": "urn:primmel:vocab:",
        "evaluator": "primmel",
        "version": "1.0",
    },
}

PROFILE_REQUIRED_FIELDS = (
    "name",
    "version",
    "namespace",
    "uri",
    "evaluator",
    "constructs",
)

# The LML declaration keywords this module accepts. Selagraph model-extension
# keywords (`profile`, `region`, `template`, `assert`, `surface`, `config`,
# `meta`, `shorthand`, `fn`, `view`) are deliberately absent: a canonical LML
# profile model uses standard LML constructs only.
LML_KEYWORDS = {
    "lml",
    "require",
    "namespace",
    "models",
    "package",
    "class",
    "enum",
    "attribute",
    "mapping",
    "value",
    "definition",
    "instance",
    "instances",
    "data_type",
    "primitive",
    "view",
}

BARE_WORD = re.compile(r"\A[A-Za-z0-9_]+\Z")
NUMBER = re.compile(r"\A-?(?:[0-9]+(?:\.[0-9]+)?)(?:[eE][+-]?[0-9]+)?\Z")
QUOTED = re.compile(r'\A"(.*)"\Z', re.DOTALL)


class LmlError(ValueError):
    """A document outside the LML subset this module parses."""


# ---------------------------------------------------------------------------
# Lexer
# ---------------------------------------------------------------------------


@dataclass
class Token:
    kind: str  # "word", "string", "punct", "newline"
    raw: str
    value: str
    line: int


PUNCT = set("{}[](),=")


def tokenize(text: str) -> list[Token]:
    tokens: list[Token] = []
    i = 0
    line = 1
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\n":
            tokens.append(Token("newline", "\n", "\n", line))
            line += 1
            i += 1
            continue
        if ch in " \t\r":
            i += 1
            continue
        if text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end < 0:
                raise LmlError(f"line {line}: unterminated block comment")
            line += text.count("\n", i, end)
            i = end + 2
            continue
        if text.startswith("**", i) or text.startswith("*|", i):
            if text.startswith("*|", i):
                end = text.find("|*", i + 2)
                if end < 0:
                    raise LmlError(f"line {line}: unterminated comment block")
                line += text.count("\n", i, end)
                i = end + 2
            else:
                while i < n and text[i] != "\n":
                    i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
            start = i
            i += 1
            parts = []
            while i < n:
                c = text[i]
                if c == "\\":
                    if i + 1 >= n:
                        raise LmlError(f"line {line}: unterminated string")
                    nxt = text[i + 1]
                    if nxt in (quote, "\\"):
                        parts.append(nxt)
                        i += 2
                        continue
                    raise LmlError(f"line {line}: invalid escape \\{nxt}")
                if c == quote:
                    i += 1
                    break
                if c == "\n":
                    raise LmlError(f"line {line}: newline in string")
                parts.append(c)
                i += 1
            else:
                raise LmlError(f"line {line}: unterminated string")
            raw = text[start:i]
            tokens.append(Token("string", raw, "".join(parts), line))
            continue
        if ch == "/" and not text.startswith("//", i) and not text.startswith("/*", i):
            start = i
            i += 1
            while i < n:
                if text[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if text[i] == "/":
                    i += 1
                    break
                if text[i] == "\n":
                    raise LmlError(f"line {line}: newline in pattern literal")
                i += 1
            else:
                raise LmlError(f"line {line}: unterminated pattern literal")
            raw = text[start:i]
            tokens.append(Token("word", raw, raw, line))
            continue
        if ch in PUNCT:
            tokens.append(Token("punct", ch, ch, line))
            i += 1
            continue
        start = i
        while i < n:
            c = text[i]
            if c.isspace() or c in PUNCT:
                break
            if text.startswith("//", i) or text.startswith("/*", i):
                break
            i += 1
        if i == start:
            raise LmlError(f"line {line}: unexpected character {ch!r}")
        word = text[start:i]
        tokens.append(Token("word", word, word, line))
    return tokens


# ---------------------------------------------------------------------------
# AST
# ---------------------------------------------------------------------------


@dataclass
class DataValue:
    kind: str  # "string", "number", "bool", "null", "word", "list", "ref"
    value: object


@dataclass
class Attribute:
    name: str
    typ: Optional[str] = None
    cardinality: Optional[str] = None
    values: list[str] = field(default_factory=list)
    default: Optional[DataValue] = None
    pattern: Optional[str] = None
    definition: Optional[str] = None
    properties: list[tuple[str, DataValue]] = field(default_factory=list)
    has_block: bool = False


@dataclass
class MappingRule:
    kind: str  # "map", "element", ...
    wire: Optional[str] = None
    field_name: Optional[str] = None
    raw_tokens: list[Token] = field(default_factory=list)


@dataclass
class Mapping:
    format: str
    target: Optional[str] = None
    rules: list[MappingRule] = field(default_factory=list)


@dataclass
class EnumValue:
    name: str
    definition: Optional[str] = None
    has_block: bool = False


@dataclass
class Enum:
    name: str
    definition: Optional[str] = None
    values: list[EnumValue] = field(default_factory=list)


@dataclass
class Class:
    name: str
    definition: Optional[str] = None
    attributes: list[Attribute] = field(default_factory=list)
    mappings: list[Mapping] = field(default_factory=list)


@dataclass
class Package:
    name: str
    classes: list[Class] = field(default_factory=list)
    enums: list[Enum] = field(default_factory=list)
    packages: list["Package"] = field(default_factory=list)


@dataclass
class Namespace:
    name: str
    uri: Optional[str] = None
    prefix: Optional[str] = None


@dataclass
class InstanceAttribute:
    name: str
    value: Optional[DataValue] = None
    definition: Optional[str] = None
    definition_block: Optional[list[str]] = None


@dataclass
class Instance:
    type: Optional[str] = None
    name: Optional[str] = None
    attributes: list[InstanceAttribute] = field(default_factory=list)


@dataclass
class InstanceCollection:
    name: Optional[str] = None
    instances: list[Instance] = field(default_factory=list)


@dataclass
class Document:
    lml: Optional[str] = None
    requires: list[str] = field(default_factory=list)
    name: Optional[str] = None
    model_versions: dict[str, str] = field(default_factory=dict)
    namespaces: list[Namespace] = field(default_factory=list)
    packages: list[Package] = field(default_factory=list)
    classes: list[Class] = field(default_factory=list)
    enums: list[Enum] = field(default_factory=list)
    mappings: list[Mapping] = field(default_factory=list)
    instance: Optional[Instance] = None
    instances: Optional[InstanceCollection] = None


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


class Parser:
    def __init__(self, text: str):
        self.tokens = tokenize(text)
        self.pos = 0

    # -- token helpers -------------------------------------------------------

    def peek(self) -> Optional[Token]:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def next(self) -> Token:
        token = self.peek()
        if token is None:
            raise LmlError("unexpected end of document")
        self.pos += 1
        return token

    def skip_newlines(self) -> None:
        while self.peek() is not None and self.peek().kind == "newline":
            self.pos += 1

    def expect(self, raw: str) -> Token:
        token = self.next()
        if token.raw != raw:
            raise LmlError(f"line {token.line}: expected {raw!r}, got {token.raw!r}")
        return token

    def read_line_tokens(self) -> list[Token]:
        """Read tokens to the end of the line, not consuming the newline."""
        result: list[Token] = []
        depth = 0
        while True:
            token = self.peek()
            if token is None:
                break
            if token.kind == "newline" and depth == 0:
                break
            if token.kind == "punct" and token.raw == "}" and depth == 0:
                break
            if token.kind == "punct" and token.raw in "([":
                depth += 1
            elif token.kind == "punct" and token.raw in ")]":
                depth -= 1
                if depth < 0:
                    raise LmlError(f"line {token.line}: unbalanced {token.raw!r}")
            self.pos += 1
            result.append(token)
        return result

    def read_header_tokens(self) -> tuple[list[Token], bool]:
        """Read tokens up to `{` (returns has_block True, cursor after `{`)
        or to the end of the line (has_block False)."""
        result: list[Token] = []
        depth = 0
        while True:
            token = self.peek()
            if token is None:
                return result, False
            if token.kind == "newline" and depth == 0:
                return result, False
            if token.kind == "punct" and depth == 0:
                if token.raw == "{":
                    self.pos += 1
                    return result, True
                if token.raw == "}":
                    return result, False
            if token.kind == "punct" and token.raw in "([":
                depth += 1
            elif token.kind == "punct" and token.raw in ")]":
                depth -= 1
            self.pos += 1
            result.append(token)

    def read_block_tokens(self) -> list[Token]:
        """Read raw tokens to the matching `}`, consuming it."""
        result: list[Token] = []
        depth = 1
        while True:
            token = self.next()
            if token.kind == "punct" and token.raw == "{":
                depth += 1
            elif token.kind == "punct" and token.raw == "}":
                depth -= 1
                if depth == 0:
                    return result
            result.append(token)

    # -- top level -----------------------------------------------------------

    def parse(self) -> Document:
        doc = Document()
        self.skip_newlines()
        if self.peek() is not None and self.peek().kind == "word" and self.peek().raw == "lml":
            self.next()
            token = self.next()
            if token.kind != "string":
                raise LmlError(f"line {token.line}: lml version must be a quoted string")
            doc.lml = token.value
            line = token.line
            self.skip_newlines()
            if self.peek() is not None and self.peek().line == line:
                raise LmlError(f"line {line}: trailing tokens after lml version")
        while True:
            self.skip_newlines()
            if self.peek() is None:
                break
            self.parse_top(doc)
        return doc

    def parse_top(self, doc: Document) -> None:
        token = self.peek()
        if token is None:
            return
        if token.kind == "string":
            raise LmlError(f"line {token.line}: unexpected string at top level")
        word = token.raw
        if word == "require":
            self.next()
            tokens = self.read_line_tokens()
            if len(tokens) != 1 or tokens[0].kind != "string":
                raise LmlError(f"line {token.line}: require takes one quoted path")
            doc.requires.append(tokens[0].value)
            return
        if word == "namespace":
            doc.namespaces.append(self.parse_namespace())
            return
        if word == "models":
            self.parse_models(doc)
            return
        if word == "package":
            doc.packages.append(self.parse_package())
            return
        if word == "class":
            doc.classes.append(self.parse_class())
            return
        if word == "enum":
            doc.enums.append(self.parse_enum())
            return
        if word == "mapping":
            doc.mappings.append(self.parse_mapping())
            return
        if word == "instance":
            doc.instance = self.parse_instance()
            return
        if word == "instances":
            collection = self.parse_instances()
            if doc.instances is None:
                doc.instances = collection
            else:
                doc.instances.instances.extend(collection.instances)
            return
        # A top-level typed instance: `Type "name" { ... }`.
        if self.peek() is not None and self.peek().kind == "word":
            nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
            if nxt is not None and nxt.kind == "string":
                doc.instance = self.parse_instance()
                return
        raise LmlError(f"line {token.line}: unknown or unsupported declaration {word!r}")

    def parse_namespace(self) -> Namespace:
        self.next()  # namespace
        header, has_block = self.read_header_tokens()
        if not has_block or len(header) != 1 or header[0].kind != "word":
            line = header[0].line if header else 0
            raise LmlError(f"line {line}: namespace needs a name and a block")
        namespace = Namespace(name=header[0].raw)
        while True:
            self.skip_newlines()
            token = self.peek()
            if token is None:
                raise LmlError("unterminated namespace block")
            if token.kind == "punct" and token.raw == "}":
                self.pos += 1
                break
            line = self.read_line_tokens()
            if not line:
                continue
            key = line[0].raw
            if key not in ("uri", "prefix") or len(line) != 2:
                raise LmlError(f"line {line[0].line}: namespace member must be uri or prefix")
            value = self.scalar_text(line[1])
            if key == "uri":
                namespace.uri = value
            else:
                namespace.prefix = value
        return namespace

    def parse_models(self, doc: Document) -> None:
        self.next()  # models
        header, has_block = self.read_header_tokens()
        if not has_block or not header:
            raise LmlError("models needs a name and a block")
        name = header[0].raw
        version = None
        if len(header) > 1:
            if len(header) != 3 or header[1].raw != "version" or header[2].kind != "string":
                raise LmlError(f"line {header[0].line}: malformed models header")
            version = header[2].value
        doc.name = name
        if version is not None:
            doc.model_versions[name] = version
        self.parse_model_members(doc)

    def parse_model_members(self, doc: Document) -> None:
        while True:
            self.skip_newlines()
            token = self.peek()
            if token is None:
                raise LmlError("unterminated models block")
            if token.kind == "punct" and token.raw == "}":
                self.pos += 1
                return
            if token.kind != "word":
                raise LmlError(f"line {token.line}: unexpected token in models block")
            word = token.raw
            if word == "namespace":
                doc.namespaces.append(self.parse_namespace())
            elif word == "package":
                doc.packages.append(self.parse_package())
            elif word == "class":
                doc.classes.append(self.parse_class())
            elif word == "enum":
                doc.enums.append(self.parse_enum())
            elif word == "mapping":
                doc.mappings.append(self.parse_mapping())
            elif word == "attribute":
                raise LmlError(f"line {token.line}: attribute outside a class")
            else:
                raise LmlError(f"line {token.line}: unknown declaration {word!r} in models block")

    def parse_package(self) -> Package:
        self.next()  # package
        header, has_block = self.read_header_tokens()
        if not has_block or len(header) != 1 or header[0].kind != "word":
            raise LmlError("package needs a name and a block")
        package = Package(name=header[0].raw)
        while True:
            self.skip_newlines()
            token = self.peek()
            if token is None:
                raise LmlError("unterminated package block")
            if token.kind == "punct" and token.raw == "}":
                self.pos += 1
                return package
            if token.kind != "word":
                raise LmlError(f"line {token.line}: unexpected token in package block")
            if token.raw == "class":
                package.classes.append(self.parse_class())
            elif token.raw == "enum":
                package.enums.append(self.parse_enum())
            elif token.raw == "package":
                package.packages.append(self.parse_package())
            else:
                raise LmlError(f"line {token.line}: unknown declaration {token.raw!r} in package")

    def parse_class(self) -> Class:
        token = self.next()  # class
        header, has_block = self.read_header_tokens()
        if not has_block or not header:
            raise LmlError(f"line {token.line}: class needs a name and a block")
        name = header[0].raw
        klass = Class(name=name)
        while True:
            self.skip_newlines()
            tok = self.peek()
            if tok is None:
                raise LmlError("unterminated class block")
            if tok.kind == "punct" and tok.raw == "}":
                self.pos += 1
                return klass
            if tok.kind != "word":
                raise LmlError(f"line {tok.line}: unexpected token in class block")
            word = tok.raw
            if word == "definition":
                klass.definition = self.parse_definition()
            elif word == "attribute":
                klass.attributes.append(self.parse_attribute())
            elif word == "mapping":
                klass.mappings.append(self.parse_mapping())
            else:
                raise LmlError(f"line {tok.line}: unknown declaration {word!r} in class")

    def parse_definition(self) -> str:
        token = self.next()  # definition
        if self.peek() is not None and self.peek().kind == "punct" and self.peek().raw == "{":
            self.pos += 1
            body = self.read_block_tokens()
            lines: list[str] = []
            current: list[str] = []
            for tok in body:
                if tok.kind == "newline":
                    if current:
                        lines.append(" ".join(current))
                        current = []
                    else:
                        lines.append("")
                else:
                    current.append(tok.raw)
            if current:
                lines.append(" ".join(current))
            # trim leading/trailing blanks
            while lines and not lines[0].strip():
                lines.pop(0)
            while lines and not lines[-1].strip():
                lines.pop()
            return "\n".join(line.strip() for line in lines)
        tokens = self.read_line_tokens()
        if len(tokens) == 1 and tokens[0].kind == "string":
            return tokens[0].value
        raise LmlError(f"line {token.line}: definition expects a quoted string or a block")

    def parse_attribute(self) -> Attribute:
        token = self.next()  # attribute
        header, has_block = self.read_header_tokens()
        if not header:
            raise LmlError(f"line {token.line}: attribute needs a name")
        # header forms: name | name , Type | name Type
        tokens = [tok for tok in header if not (tok.kind == "punct" and tok.raw == ",")]
        name_token = tokens[0]
        name = name_token.value if name_token.kind == "string" else name_token.raw
        typ = None
        if len(tokens) > 1:
            type_token = tokens[1]
            typ = type_token.value if type_token.kind == "string" else type_token.raw
        attribute = Attribute(name=name, typ=typ, has_block=has_block)
        if not has_block:
            return attribute
        self.parse_attribute_block(attribute)
        return attribute

    def parse_attribute_block(self, attribute: Attribute) -> None:
        while True:
            self.skip_newlines()
            token = self.peek()
            if token is None:
                raise LmlError("unterminated attribute block")
            if token.kind == "punct" and token.raw == "}":
                self.pos += 1
                return
            if token.kind != "word":
                raise LmlError(f"line {token.line}: unexpected token in attribute block")
            key = token.raw
            self.next()
            if key == "type":
                tokens, has_block = self.read_header_tokens()
                if has_block or len(tokens) != 1:
                    raise LmlError(f"line {token.line}: malformed type member")
                attribute.typ = tokens[0].raw
            elif key == "cardinality":
                tokens, has_block = self.read_header_tokens()
                if has_block or len(tokens) != 1:
                    raise LmlError(f"line {token.line}: malformed cardinality member")
                attribute.cardinality = tokens[0].raw
            elif key == "values":
                tokens, has_block = self.read_header_tokens()
                if not has_block:
                    raise LmlError(f"line {token.line}: values needs a block")
                body = self.read_block_tokens()
                attribute.values = self.parse_value_set(body)
            elif key == "default":
                tokens, has_block = self.read_header_tokens()
                if has_block:
                    raise LmlError(f"line {token.line}: default takes a value")
                if tokens and tokens[0].kind == "punct" and tokens[0].raw in ("=", ":"):
                    tokens = tokens[1:]
                attribute.default = self.parse_data_value_tokens(tokens)
            elif key == "pattern":
                tokens, has_block = self.read_header_tokens()
                if has_block or len(tokens) != 1:
                    raise LmlError(f"line {token.line}: malformed pattern member")
                value = tokens[0].raw
                if len(value) >= 2 and value.startswith("/") and value.endswith("/"):
                    value = value[1:-1]
                attribute.pattern = value
            elif key == "definition":
                tokens = self.read_line_tokens()
                if tokens and tokens[0].kind == "punct" and tokens[0].raw in ("=", ":"):
                    tokens = tokens[1:]
                if len(tokens) == 1 and tokens[0].kind == "string":
                    attribute.properties.append(
                        ("definition", DataValue("string", tokens[0].value))
                    )
                else:
                    raise LmlError(f"line {token.line}: malformed definition in attribute")
            else:
                tokens, has_block = self.read_header_tokens()
                if tokens and tokens[0].kind == "punct" and tokens[0].raw == "=":
                    tokens = tokens[1:]
                attribute.properties.append((key, self.parse_data_value_tokens(tokens)))

    def parse_value_set(self, tokens: list[Token]) -> list[str]:
        values: list[str] = []
        current: list[Token] = []
        for tok in tokens:
            if tok.kind == "punct" and tok.raw == ",":
                if current:
                    values.append(self.scalar_text(current[0]))
                    current = []
                continue
            if tok.kind == "newline":
                continue
            current.append(tok)
        if current:
            values.append(self.scalar_text(current[0]))
        return values

    def parse_mapping(self) -> Mapping:
        token = self.next()  # mapping
        header, has_block = self.read_header_tokens()
        if not has_block or not header:
            raise LmlError(f"line {token.line}: mapping needs a format and a block")
        mapping = Mapping(format=header[0].raw)
        if len(header) > 1:
            mapping.target = header[1].raw
        while True:
            self.skip_newlines()
            tok = self.peek()
            if tok is None:
                raise LmlError("unterminated mapping block")
            if tok.kind == "punct" and tok.raw == "}":
                self.pos += 1
                return mapping
            line = self.read_line_tokens()
            if not line:
                continue
            mapping.rules.append(self.parse_mapping_rule(line))

    def parse_mapping_rule(self, tokens: list[Token]) -> MappingRule:
        first = tokens[0].raw
        if first == "map":
            rest = [
                tok
                for tok in tokens[1:]
                if not (tok.kind == "punct" and tok.raw == ",")
                and tok.raw not in ("to:", "to")
            ]
            wire = level = None
            if len(rest) == 1:
                level = rest[0].value if rest[0].kind == "string" else rest[0].raw
            elif len(rest) >= 2:
                wire = rest[0].value if rest[0].kind == "string" else rest[0].raw
                level = rest[1].value if rest[1].kind == "string" else rest[1].raw
            return MappingRule(kind="map", wire=wire, field_name=level, raw_tokens=tokens)
        return MappingRule(kind=first, raw_tokens=tokens)

    def parse_enum(self) -> Enum:
        token = self.next()  # enum
        header, has_block = self.read_header_tokens()
        if not has_block or not header:
            raise LmlError(f"line {token.line}: enum needs a name and a block")
        enum = Enum(name=header[0].raw)
        while True:
            self.skip_newlines()
            tok = self.peek()
            if tok is None:
                raise LmlError("unterminated enum block")
            if tok.kind == "punct" and tok.raw == "}":
                self.pos += 1
                return enum
            if tok.kind != "word":
                raise LmlError(f"line {tok.line}: unexpected token in enum block")
            if tok.raw == "definition":
                enum.definition = self.parse_definition()
            elif tok.raw == "value":
                value_token = self.next()  # value
                value_header, has_block = self.read_header_tokens()
                if not value_header:
                    raise LmlError(f"line {value_token.line}: value needs a name")
                name_token = value_header[0]
                name = name_token.value if name_token.kind == "string" else name_token.raw
                value = EnumValue(name=name, has_block=has_block)
                if has_block:
                    while True:
                        self.skip_newlines()
                        inner = self.peek()
                        if inner is None:
                            raise LmlError("unterminated value block")
                        if inner.kind == "punct" and inner.raw == "}":
                            self.pos += 1
                            break
                        if inner.kind == "word" and inner.raw == "definition":
                            value.definition = self.parse_definition()
                        else:
                            raise LmlError(
                                f"line {inner.line}: unsupported member in enum value block"
                            )
                enum.values.append(value)
            else:
                raise LmlError(f"line {tok.line}: unknown declaration {tok.raw!r} in enum")

    def parse_instance(self) -> Instance:
        token = self.peek()
        if token is not None and token.raw == "instance":
            self.next()
            header, has_block = self.read_header_tokens()
            if not has_block:
                raise LmlError(f"line {token.line}: instance needs a block")
            name = typ = None
            if len(header) == 1:
                if header[0].kind == "string":
                    name = header[0].value
                else:
                    typ = header[0].raw
            elif len(header) == 2:
                if header[0].kind == "string":
                    name = header[0].value
                    typ = header[1].value if header[1].kind == "string" else header[1].raw
                else:
                    typ = header[0].raw
                    name = header[1].value if header[1].kind == "string" else header[1].raw
            elif len(header) > 2:
                raise LmlError(f"line {token.line}: malformed instance header")
            instance = Instance(type=typ, name=name)
        else:
            # class_instance: Type "name" { ... }
            header, has_block = self.read_header_tokens()
            if not has_block or len(header) != 2 or header[1].kind != "string":
                raise LmlError(f"line {token.line}: malformed typed instance header")
            instance = Instance(type=header[0].raw, name=header[1].value)
        self.parse_instance_body(instance)
        return instance

    def parse_instance_body(self, instance: Instance) -> None:
        while True:
            self.skip_newlines()
            tok = self.peek()
            if tok is None:
                raise LmlError("unterminated instance block")
            if tok.kind == "punct" and tok.raw == "}":
                self.pos += 1
                return
            if tok.kind == "word" and tok.raw == "definition":
                self.next()
                if self.peek() is not None and self.peek().kind == "punct" and self.peek().raw == "{":
                    self.pos += 1
                    body = self.read_block_tokens()
                    lines: list[str] = []
                    current: list[str] = []
                    for item in body:
                        if item.kind == "newline":
                            if current:
                                lines.append(" ".join(current))
                                current = []
                            else:
                                lines.append("")
                        else:
                            current.append(item.raw)
                    if current:
                        lines.append(" ".join(current))
                    while lines and not lines[0].strip():
                        lines.pop(0)
                    while lines and not lines[-1].strip():
                        lines.pop()
                    instance.attributes.append(
                        InstanceAttribute(name="", definition_block=lines)
                    )
                else:
                    line = self.read_line_tokens()
                    if len(line) == 1 and line[0].kind == "string":
                        instance.attributes.append(
                            InstanceAttribute(name="", definition=line[0].value)
                        )
                    else:
                        raise LmlError(f"line {tok.line}: malformed definition")
                continue
            # assignment: key = value or key += value
            line = self.read_line_tokens()
            if not line:
                continue
            if len(line) < 3 or line[1].raw not in ("=", "+="):
                raise LmlError(f"line {tok.line}: malformed assignment in instance")
            name_token = line[0]
            name = name_token.value if name_token.kind == "string" else name_token.raw
            value = self.parse_data_value_tokens(line[2:])
            instance.attributes.append(InstanceAttribute(name=name, value=value))

    def parse_instances(self) -> InstanceCollection:
        token = self.next()  # instances
        header, has_block = self.read_header_tokens()
        if not has_block:
            raise LmlError(f"line {token.line}: instances needs a block")
        collection = InstanceCollection()
        if len(header) == 1:
            collection.name = (
                header[0].value if header[0].kind == "string" else header[0].raw
            )
        elif len(header) > 1:
            raise LmlError(f"line {token.line}: malformed instances header")
        while True:
            self.skip_newlines()
            tok = self.peek()
            if tok is None:
                raise LmlError("unterminated instances block")
            if tok.kind == "punct" and tok.raw == "}":
                self.pos += 1
                return collection
            if tok.kind == "word" and tok.raw == "instance":
                collection.instances.append(self.parse_instance())
            elif tok.kind == "word":
                nxt = self.tokens[self.pos + 1] if self.pos + 1 < len(self.tokens) else None
                if nxt is not None and nxt.kind == "string":
                    collection.instances.append(self.parse_instance())
                else:
                    raise LmlError(f"line {tok.line}: unexpected declaration in instances")
            else:
                raise LmlError(f"line {tok.line}: unexpected token in instances")

    # -- data values ---------------------------------------------------------

    def scalar_text(self, token: Token) -> str:
        if token.kind == "string":
            return token.value
        return token.raw

    def parse_data_value_tokens(self, tokens: list[Token]) -> DataValue:
        values = [tok for tok in tokens if tok.kind != "newline"]
        if not values:
            raise LmlError("missing value")
        value, pos = self.read_data_value(values, 0)
        if pos != len(values):
            raise LmlError(f"line {values[pos].line}: trailing tokens in value")
        return value

    def read_data_value(self, tokens: list[Token], pos: int) -> tuple[DataValue, int]:
        token = tokens[pos]
        if token.kind == "string":
            return DataValue("string", token.value), pos + 1
        if token.kind == "word" and token.raw == "ref:":
            if pos + 1 >= len(tokens) or tokens[pos + 1].raw != "(":
                raise LmlError(f"line {token.line}: malformed reference")
            pos += 2
            parts: list[str] = []
            while pos < len(tokens) and tokens[pos].raw != ")":
                parts.append(tokens[pos].raw)
                pos += 1
            if pos >= len(tokens):
                raise LmlError(f"line {token.line}: unterminated reference")
            return DataValue("ref", "".join(parts)), pos + 1
        if token.kind == "punct" and token.raw == "[":
            pos += 1
            items: list[DataValue] = []
            while pos < len(tokens) and tokens[pos].raw != "]":
                if tokens[pos].raw == ",":
                    pos += 1
                    continue
                item, pos = self.read_data_value(tokens, pos)
                items.append(item)
            if pos >= len(tokens):
                raise LmlError(f"line {token.line}: unterminated list")
            return DataValue("list", items), pos + 1
        if token.raw == "null":
            return DataValue("null", None), pos + 1
        if token.raw in ("true", "false"):
            return DataValue("bool", token.raw), pos + 1
        if NUMBER.match(token.raw):
            return DataValue("number", token.raw), pos + 1
        if token.kind == "word":
            return DataValue("word", token.raw), pos + 1
        raise LmlError(f"line {token.line}: unexpected value token {token.raw!r}")


def parse_document(text: str) -> Document:
    return Parser(text).parse()


# ---------------------------------------------------------------------------
# Canonical render (RS 3001, Canonical form; the LutaML formatter rules)
# ---------------------------------------------------------------------------


def quote_scalar(scalar: object) -> str:
    text = str(scalar)
    return text if BARE_WORD.match(text) else quote_always(text)


def quote_always(scalar: object) -> str:
    text = str(scalar).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


def render_data_value(value: DataValue) -> str:
    if value.kind == "string":
        return quote_always(value.value)
    if value.kind in ("number", "bool"):
        return str(value.value)
    if value.kind == "null":
        return "null"
    if value.kind == "ref":
        return f"ref:({value.value})"
    if value.kind == "list":
        return "[" + ", ".join(render_data_value(item) for item in value.value) + "]"
    if value.kind == "word":
        return quote_always(value.value)
    raise LmlError(f"cannot render value kind {value.kind}")


class Renderer:
    def __init__(self):
        self.lines: list[str] = []
        self.level = 0
        self.bodies: list[int] = []

    def render(self, doc: Document) -> str:
        self.render_document(doc)
        while self.lines and self.lines[-1] == "":
            self.lines.pop()
        if not self.lines:
            return ""
        return "\n".join(self.lines) + "\n"

    # -- layout --------------------------------------------------------------

    def line(self, text: str) -> None:
        self.lines.append("  " * self.level + text)

    def blank_line(self) -> None:
        if self.lines and self.lines[-1] != "":
            self.lines.append("")

    def trim_trailing_blanks(self) -> None:
        while self.lines and self.lines[-1] == "":
            self.lines.pop()

    def block(self, header: str, body: Callable[[], None]) -> None:
        self.line(f"{header} {{")
        self.level += 1
        self.bodies.append(len(self.lines))
        body()
        self.bodies.pop()
        self.level -= 1
        self.trim_trailing_blanks()
        self.line("}")

    def member(self, body: Callable[[], None]) -> None:
        if self.bodies and len(self.lines) > self.bodies[-1]:
            self.blank_line()
        body()

    def top(self, body: Callable[[], None]) -> None:
        if not self.bodies or len(self.lines) > self.bodies[-1]:
            self.blank_line()
        body()

    # -- document ------------------------------------------------------------

    def render_document(self, doc: Document) -> None:
        if doc.lml:
            self.line(f"lml {quote_always(doc.lml)}")
            self.blank_line()
        for path in doc.requires:
            self.line(f"require {quote_always(path)}")
        if doc.requires:
            self.blank_line()
        if doc.name:
            version = doc.model_versions.get(doc.name)
            suffix = f" version {quote_always(version)}" if version else ""
            self.top(
                lambda: self.block(
                    f"models {quote_scalar(doc.name)}{suffix}",
                    lambda: self.render_model_members(doc),
                )
            )
        else:
            self.render_model_members(doc)
        if doc.instance is not None:
            self.top(lambda: self.render_instance(doc.instance))
        if doc.instances is not None:
            self.top(lambda: self.render_instance_collection(doc.instances))

    def render_model_members(self, doc: Document) -> None:
        groups: list[list] = [
            doc.namespaces,
            doc.packages,
            doc.classes,
            doc.enums,
            doc.mappings,
        ]
        for group in groups:
            for item in group:
                self.top(lambda item=item: self.render_group_member(item))

    def render_group_member(self, item: object) -> None:
        if isinstance(item, Namespace):
            self.render_namespace(item)
        elif isinstance(item, Package):
            self.render_package(item)
        elif isinstance(item, Class):
            self.render_class(item)
        elif isinstance(item, Enum):
            self.render_enum(item)
        elif isinstance(item, Mapping):
            self.render_mapping(item)
        else:
            raise LmlError(f"unknown group member {item!r}")

    def render_namespace(self, namespace: Namespace) -> None:
        def body() -> None:
            if namespace.uri is not None:
                self.line(f"uri {quote_scalar(namespace.uri)}")
            if namespace.prefix is not None:
                self.line(f"prefix {quote_scalar(namespace.prefix)}")

        self.block(f"namespace {namespace.name}", body)

    def render_package(self, package: Package) -> None:
        def body() -> None:
            for item in package.classes:
                self.member(lambda item=item: self.render_class(item))
            for item in package.enums:
                self.member(lambda item=item: self.render_enum(item))
            for item in package.packages:
                self.member(lambda item=item: self.render_package(item))

        self.block(f"package {package.name}", body)

    def render_class(self, klass: Class) -> None:
        def body() -> None:
            if klass.definition:
                self.member(lambda: self.render_definition(klass.definition))
            for attribute in klass.attributes:
                self.member(lambda attribute=attribute: self.render_attribute(attribute))
            for mapping in klass.mappings:
                self.member(lambda mapping=mapping: self.render_mapping(mapping))

        self.block(f"class {klass.name}", body)

    def render_enum(self, enum: Enum) -> None:
        def body() -> None:
            if enum.definition:
                self.member(lambda: self.render_definition(enum.definition))
            for value in enum.values:
                self.member(lambda value=value: self.render_enum_value(value))

        self.block(f"enum {enum.name}", body)

    def render_definition(self, text: str) -> None:
        if "\n" in text:
            self.line("definition {")
            self.level += 1
            for part in text.split("\n"):
                if part:
                    self.line(part)
                else:
                    self.lines.append("")
            self.level -= 1
            self.trim_trailing_blanks()
            self.line("}")
        else:
            self.line(f"definition {quote_always(text)}")

    def render_enum_value(self, value: EnumValue) -> None:
        if not value.has_block and not value.definition:
            self.line(f"value {quote_scalar(value.name)}")
            return

        def body() -> None:
            if value.definition:
                self.member(lambda: self.render_definition(value.definition))

        self.block(f"value {quote_scalar(value.name)}", body)

    def render_attribute(self, attribute: Attribute) -> None:
        cardinality = attribute.cardinality
        if cardinality == "0..1":
            cardinality = None
        terse = (
            attribute.typ is not None
            and cardinality is None
            and not attribute.values
            and attribute.default is None
            and attribute.pattern is None
            and attribute.definition is None
            and not attribute.properties
        )
        if terse:
            self.line(f"attribute {quote_scalar(attribute.name)}, {attribute.typ}")
            return

        def body() -> None:
            if attribute.typ is not None:
                self.line(f"type {attribute.typ}")
            if cardinality is not None:
                self.line(f"cardinality {cardinality}")
            if attribute.values:
                rendered = ", ".join(quote_scalar(v) for v in attribute.values)
                self.line(f"values {{ {rendered} }}")
            if attribute.default is not None:
                self.line(f"default = {render_data_value(attribute.default)}")
            if attribute.pattern is not None:
                self.line(f"pattern /{attribute.pattern}/")
            for name, value in sorted(attribute.properties, key=lambda item: item[0]):
                self.line(f"{name} = {render_data_value(value)}")

        self.block(f"attribute {quote_scalar(attribute.name)}", body)

    def render_mapping(self, mapping: Mapping) -> None:
        header = f"mapping {mapping.format}"
        if mapping.target:
            header += f" {mapping.target}"

        def body() -> None:
            for rule in mapping.rules:
                if rule.kind == "map":
                    if rule.wire is not None:
                        self.line(f"map {quote_always(rule.wire)} {rule.field_name}")
                    else:
                        self.line(f"map {rule.field_name}")
                else:
                    self.line(" ".join(tok.raw for tok in rule.raw_tokens))

        self.block(header, body)

    def instance_header(self, instance: Instance) -> str:
        if not instance.name and not instance.type:
            return "instance"
        if not instance.name:
            return f"instance {instance.type}"
        if not instance.type:
            return f"instance {quote_always(instance.name)}"
        return f"{instance.type} {quote_always(instance.name)}"

    def render_instance(self, instance: Instance) -> None:
        def body() -> None:
            for attribute in instance.attributes:
                self.member(lambda attribute=attribute: self.render_instance_attribute(attribute))

        self.block(self.instance_header(instance), body)

    def render_instance_collection(self, collection: InstanceCollection) -> None:
        header = "instances"
        if collection.name:
            header += f" {quote_scalar(collection.name)}"

        def body() -> None:
            for instance in collection.instances:
                self.member(lambda instance=instance: self.render_instance(instance))

        self.block(header, body)

    def render_instance_attribute(self, attribute: InstanceAttribute) -> None:
        if not attribute.name:
            if attribute.definition_block is not None:
                self.line("definition {")
                self.level += 1
                for part in attribute.definition_block:
                    if part:
                        self.line(part)
                    else:
                        self.lines.append("")
                self.level -= 1
                self.line("}")
            elif attribute.definition:
                self.line(f"definition {quote_always(attribute.definition)}")
            return
        self.line(
            f"{quote_scalar(attribute.name)} = {render_data_value(attribute.value)}"
        )


def canonicalize(text: str) -> str:
    """Parse an LML document and render it in canonical form."""
    return Renderer().render(parse_document(text))


def is_canonical(text: str) -> bool:
    """True when the text is already its own canonical form."""
    return canonicalize(text) == text


# ---------------------------------------------------------------------------
# Profile models and manifests
# ---------------------------------------------------------------------------


@dataclass
class ModelInfo:
    name: Optional[str]
    version: Optional[str]
    namespace: Optional[str]
    uri: Optional[str]
    classes: dict[str, dict]
    enums: dict[str, list[str]]


def inspect_model(text: str) -> ModelInfo:
    """Parse an LML model file and return its namespace, classes and enums."""
    doc = parse_document(text)
    name = doc.name
    version = doc.model_versions.get(name) if name else None
    namespace = prefix = uri = None
    # The canonical model file places the namespace in the models wrapper.
    if doc.namespaces:
        namespace = doc.namespaces[0].name
        prefix = doc.namespaces[0].prefix or namespace
        uri = doc.namespaces[0].uri
    classes: dict[str, dict] = {}
    enums: dict[str, list[str]] = {}
    members: list[object] = list(doc.classes) + list(doc.enums)
    for package in doc.packages:
        members.extend(package.classes)
        members.extend(package.enums)
    for member in members:
        if isinstance(member, Class):
            classes[member.name] = {
                "attributes": {attr.name: attr for attr in member.attributes},
                "definition": member.definition,
            }
        elif isinstance(member, Enum):
            enum_name = member.name
            enums[enum_name] = [value.name for value in member.values]
    return ModelInfo(
        name=name,
        version=version,
        namespace=prefix,
        uri=uri,
        classes=classes,
        enums=enums,
    )


@dataclass
class ManifestInfo:
    name: str = ""
    version: str = ""
    namespace: str = ""
    uri: str = ""
    evaluator: str = ""
    constructs: list[str] = field(default_factory=list)
    type: str = ""
    requires: list[str] = field(default_factory=list)
    present: set[str] = field(default_factory=set)
    doc: Optional[Document] = None


def parse_profile_manifest(text: str) -> ManifestInfo:
    """Parse a canonical LML `<prefix>::Profile` instance."""
    doc = parse_document(text)
    info = ManifestInfo(requires=list(doc.requires), doc=doc)
    if doc.instance is None:
        raise LmlError("a profile manifest must contain one <prefix>::Profile instance")
    if doc.name:
        raise LmlError("a profile manifest is a root-scope instance document")
    if any(
        [doc.namespaces, doc.packages, doc.classes, doc.enums, doc.mappings, doc.instances]
    ):
        raise LmlError("a profile manifest carries only requires and the Profile instance")
    if doc.instance.type:
        info.type = doc.instance.type
    if doc.instance.name:
        info.name = doc.instance.name
    for attribute in doc.instance.attributes:
        if not attribute.name:
            continue
        if attribute.name in info.present:
            raise LmlError(f"duplicate manifest field {attribute.name!r}")
        info.present.add(attribute.name)
        value = attribute.value
        if attribute.name == "constructs":
            if value is None or value.kind != "list":
                raise LmlError("constructs must be a list")
            items = []
            for item in value.value:
                if item.kind != "string":
                    raise LmlError("constructs entries must be strings")
                items.append(item.value)
            info.constructs = items
            continue
        if value is None or value.kind != "string":
            raise LmlError(f"{attribute.name} must be a string")
        if attribute.name == "version":
            info.version = value.value
        elif attribute.name == "namespace":
            info.namespace = value.value
        elif attribute.name == "uri":
            info.uri = value.value
        elif attribute.name == "evaluator":
            info.evaluator = value.value
        elif attribute.name == "name":
            info.name = value.value
    return info


def diagnose_manifest(
    manifest_text: str,
    model: ModelInfo,
    required: Optional[str] = None,
) -> list[tuple[str, str]]:
    """Validate a profile manifest against its profile model and requirement.

    Returns a list of ``(code, message)`` pairs:

    * ``SG-Profile-001`` — the manifest is malformed or disagrees with its
      profile model (missing required field, unknown construct, wrong
      namespace or URI, wrong instance type, malformed require);
    * ``SG-Profile-002`` — the manifest's profile version does not match the
      version a document requires (or the model's declared version).
    """
    try:
        info = parse_profile_manifest(manifest_text)
    except LmlError as error:
        return [("SG-Profile-001", f"malformed profile manifest: {error}")]

    problems: list[tuple[str, str]] = []
    for field_name in PROFILE_REQUIRED_FIELDS:
        if field_name not in info.present:
            problems.append(
                ("SG-Profile-001", f"profile manifest has no {field_name} field")
            )
    if not info.name:
        problems.append(("SG-Profile-001", "profile manifest has no name"))
    if not info.version:
        problems.append(("SG-Profile-001", "profile manifest has no version"))
    if not info.namespace:
        problems.append(("SG-Profile-001", "profile manifest has no namespace"))
    if not info.uri:
        problems.append(("SG-Profile-001", "profile manifest has no uri"))
    if not info.evaluator:
        problems.append(("SG-Profile-001", "profile manifest has no evaluator"))
    if not info.constructs:
        problems.append(("SG-Profile-001", "profile manifest lists no constructs"))

    prefix = model.namespace or info.namespace or info.name
    expected_type = f"{prefix}::Profile"
    if info.type != expected_type:
        problems.append(
            (
                "SG-Profile-001",
                f"profile manifest instance type is {info.type!r}, expected {expected_type!r}",
            )
        )
    if model.namespace and info.namespace and info.namespace != model.namespace:
        problems.append(
            (
                "SG-Profile-001",
                f"profile manifest namespace {info.namespace!r} does not match model {model.namespace!r}",
            )
        )
    if model.uri and info.uri and info.uri != model.uri:
        problems.append(
            (
                "SG-Profile-001",
                f"profile manifest uri {info.uri!r} does not match model {model.uri!r}",
            )
        )
    if "Profile" not in model.classes:
        problems.append(("SG-Profile-001", "profile model declares no Profile class"))
    if info.constructs:
        enum_values = model.enums.get("ConstructKind")
        if enum_values is None:
            problems.append(
                ("SG-Profile-001", "profile model declares no ConstructKind enum")
            )
        else:
            unknown = [value for value in info.constructs if value not in enum_values]
            if unknown:
                problems.append(
                    (
                        "SG-Profile-001",
                        f"profile manifest names unknown constructs: {', '.join(unknown)}",
                    )
                )

    expected_require = f"{info.name}/{info.version}"
    for path in info.requires:
        if info.name and path.split("/")[0] != info.name:
            problems.append(
                (
                    "SG-Profile-001",
                    f"profile manifest requires {path!r}, not profile {info.name!r}",
                )
            )
        elif info.version and path != expected_require:
            problems.append(
                (
                    "SG-Profile-002",
                    f"profile manifest requires {path!r}, profile is {expected_require!r}",
                )
            )
    if required and info.version and required != expected_require:
        problems.append(
            (
                "SG-Profile-002",
                f"required profile is {required!r}, manifest is {expected_require!r}",
            )
        )
    if model.version and info.version and info.version != model.version:
        problems.append(
            (
                "SG-Profile-002",
                f"profile manifest version {info.version!r} differs from model version {model.version!r}",
            )
        )

    # De-duplicate while preserving order.
    seen: set[str] = set()
    result: list[tuple[str, str]] = []
    for code, message in problems:
        if code not in seen:
            seen.add(code)
            result.append((code, message))
    return result


def reserved_profile_errors(
    info: ManifestInfo, model: ModelInfo, expected_version: Optional[str] = None
) -> list[tuple[str, str]]:
    """Check a manifest against the reserved namespace table."""
    problems: list[tuple[str, str]] = []
    reserved = RESERVED_PROFILES.get(info.name)
    if reserved is None:
        return problems
    if info.namespace != reserved["namespace"]:
        problems.append(
            (
                "SG-Profile-001",
                f"{info.name}: namespace {info.namespace!r} is reserved as {reserved['namespace']!r}",
            )
        )
    if info.uri != reserved["uri"]:
        problems.append(
            (
                "SG-Profile-001",
                f"{info.name}: uri {info.uri!r} is reserved as {reserved['uri']!r}",
            )
        )
    if info.evaluator != reserved["evaluator"]:
        problems.append(
            (
                "SG-Profile-001",
                f"{info.name}: evaluator {info.evaluator!r} is reserved as {reserved['evaluator']!r}",
            )
        )
    for code, message in diagnose_manifest_fields(info, model):
        problems.append((code, message))
    if model.namespace and info.namespace != model.namespace:
        problems.append(
            ("SG-Profile-001", f"{info.name}: manifest namespace does not match model")
        )
    if model.uri and info.uri != model.uri:
        problems.append(
            ("SG-Profile-001", f"{info.name}: manifest uri does not match model")
        )
    if expected_version and info.version != expected_version:
        problems.append(
            (
                "SG-Profile-002",
                f"{info.name}: manifest version {info.version!r}, expected {expected_version!r}",
            )
        )
    return problems


def diagnose_manifest_fields(info: ManifestInfo, model: ModelInfo) -> list[tuple[str, str]]:
    """Field-level checks on an already parsed manifest against its model."""
    problems: list[tuple[str, str]] = []
    for field_name in PROFILE_REQUIRED_FIELDS:
        if field_name not in info.present:
            problems.append(
                ("SG-Profile-001", f"profile manifest has no {field_name} field")
            )
    prefix = model.namespace or info.namespace or info.name
    if info.type != f"{prefix}::Profile":
        problems.append(
            (
                "SG-Profile-001",
                f"profile manifest instance type is {info.type!r}, expected {prefix + '::Profile'!r}",
            )
        )
    if model.uri and info.uri and info.uri != model.uri:
        problems.append(
            (
                "SG-Profile-001",
                f"profile manifest uri {info.uri!r} does not match model {model.uri!r}",
            )
        )
    enum_values = model.enums.get("ConstructKind")
    if enum_values is None:
        problems.append(("SG-Profile-001", "profile model declares no ConstructKind enum"))
    else:
        unknown = [value for value in info.constructs if value not in enum_values]
        if unknown:
            problems.append(
                (
                    "SG-Profile-001",
                    f"profile manifest names unknown constructs: {', '.join(unknown)}",
                )
            )
    expected_require = f"{info.name}/{info.version}"
    for path in info.requires:
        if info.name and path.split("/")[0] != info.name:
            problems.append(
                (
                    "SG-Profile-001",
                    f"profile manifest requires {path!r}, not profile {info.name!r}",
                )
            )
        elif info.version and path != expected_require:
            problems.append(
                (
                    "SG-Profile-002",
                    f"profile manifest requires {path!r}, profile is {expected_require!r}",
                )
            )
    if model.version and info.version and info.version != model.version:
        problems.append(
            (
                "SG-Profile-002",
                f"profile manifest version {info.version!r} differs from model version {model.version!r}",
            )
        )
    seen: set[str] = set()
    result: list[tuple[str, str]] = []
    for code, message in problems:
        if code not in seen:
            seen.add(code)
            result.append((code, message))
    return result
