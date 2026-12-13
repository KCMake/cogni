"""Checking files that are neither Python, TypeScript nor (parsable) JavaScript.

Two cases, both without any dependency:

* YAML, JSON, TOML and INI-style files are read by small scanners that give every
  key a *path* (`prod.debug`, `servers[0].port`) and a value. A citation records the
  path and value of the cited lines, so moving `debug: false` from under `prod:` to
  under `dev:` is a change, and reformatting, comments and blank lines are not.
* Everything else (shell, Dockerfile, Markdown, ...) is matched as text, and so is
  JavaScript saved before Cogni parsed it, or in a file it could not parse. The
  cited block must appear with the same leading indentation, and with the same line
  before it. If it appears only with a different line before it, the answer carries a
  caution instead of a plain VERIFIED.

None of this is a real parser: the YAML reader handles plain block YAML and gives up
(the file is then matched as text) on anchors, aliases, tags, multi-line plain
scalars, multiple documents and the like. Giving up is always safe: it can only make
a check weaker, and the output says so.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .evidence import GO, JAVASCRIPT, PYTHON, TYPESCRIPT, digest, split_lines

if sys.version_info >= (3, 11):
    import tomllib
else:  # Python 3.10 has no TOML reader: the scanner below still works, unchecked
    tomllib = None

OBJECT, ARRAY = "{...}", "[...]"  # the value of a key that holds a mapping or a list
HASHED = "hash:"  # a value too long, or reaching past the cited lines, is stored as a hash
MAX_DEPTH = 64
MAX_NODES = 100_000
MAX_LINES = 60_000
MAX_FACTS = 300
MAX_VALUE = 400

STRUCTURED = ("yaml", "json", "toml", "ini")


class _Bail(Exception):
    """The file is outside what the scanner reads. The caller falls back to text."""


@dataclass(eq=False)
class Node:
    """One key or list item with its path and value."""

    comps: tuple
    line: int
    last: int
    value: str  # a scalar, or OBJECT / ARRAY for a container
    container: bool = False
    close: int = 0  # last line of a container
    canon: Callable[[], str] | None = None  # the whole value, for a container that has one
    path: str = field(default="", init=False)
    erased: str = field(default="", init=False)

    def __post_init__(self) -> None:
        self.path, self.erased = _paths(self.comps)

    def whole(self) -> str:
        return self.canon() if self.canon is not None else self.value


_SIMPLE = re.compile(r"[A-Za-z0-9_\-$@/]+")


def _paths(comps: tuple) -> tuple[str, str]:
    """`a.b[0].c` and the same with list positions erased (`a.b[].c`)."""
    out, erased = [], []
    for comp in comps:
        if isinstance(comp, int):
            out.append(f"[{comp}]")
            erased.append("[]")
        elif _SIMPLE.fullmatch(comp):
            out.append(("." if out else "") + comp)
            erased.append(("." if erased else "") + comp)
        else:  # quoted, and never containing a bare `[`, so `[0]` always means a position
            quoted = (
                '["' + json.dumps(comp, ensure_ascii=False)[1:-1].replace("[", "\\u005b") + '"]'
            )
            out.append(quoted)
            erased.append(quoted)
    return "".join(out), "".join(erased)


_DOUBLE = re.compile(r'"(?:[^"\\]|\\.)*"')
_SINGLE = re.compile(r"'(?:[^']|'')*'")
_SPACE = re.compile(r"\s+")
MAX_FLOW = 10_000  # a value this long is not tokenised: quote matching must stay cheap


def _tokens(text: str) -> list[str]:
    """Quoted strings, runs of whitespace and single characters. A quote that never
    closes is a single character, so a caller can tell."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        end = i
        if ch in "\"'":
            if text.startswith(ch * 3, i):
                close = text.find(ch * 3, i + 3)
                end = close + 3 if close >= 0 else i
            else:
                quoted = (_DOUBLE if ch == '"' else _SINGLE).match(text, i)
                end = quoted.end() if quoted else i
        elif ch.isspace():
            end = _SPACE.match(text, i).end()  # type: ignore[union-attr]
        if end <= i:
            end = i + 1
        out.append(text[i:end])
        i = end
    return out


def _compact(text: str) -> str:
    """Whitespace outside quotes removed next to punctuation and squashed elsewhere."""
    parts = _tokens(text)
    out: list[str] = []
    for i, part in enumerate(parts):
        if part.isspace():
            before = out[-1][-1:] if out else ""
            after = parts[i + 1][:1] if i + 1 < len(parts) else ""
            if not out or not after or before in "[]{},:=" or after in "[]{},:=":
                continue
            out.append(" ")
        else:
            out.append(part)
    return "".join(out).strip()


# --- JSON -----------------------------------------------------------------------------

_JSON_TOKEN = re.compile(r'\s*(?:("(?:[^"\\]|\\.)*")|([{}\[\],:])|([^\s{}\[\],:"]+))')


def _json_compact(text: str) -> str:
    return "".join(re.findall(r'"(?:[^"\\]|\\.)*"|[^\s"]+', text))


def _json(source: str) -> list[Node]:
    text = "\n".join(split_lines(source))
    try:
        json.loads(text)  # the scanner below trusts that this is valid JSON
    except (ValueError, RecursionError):
        raise _Bail from None
    nodes: list[Node] = []
    # Each frame: [kind, comps, next list index, key of the value to come, line of that key]
    frames: list[list[Any]] = []
    opened: list[tuple[Node | None, int]] = []  # a container's node and where it starts
    pos, line, counted = 0, 1, 0
    while True:
        match = _JSON_TOKEN.match(text, pos)
        if not match:
            break
        token = match.group(1) or match.group(2) or match.group(3)
        start = match.end() - len(token)
        pos = match.end()
        line += text.count("\n", counted, start)
        counted = start
        frame = frames[-1] if frames else None
        if token == ",":
            continue
        if token == ":":
            continue
        if token in "}]":
            frames.pop()
            node, begun = opened.pop()
            if node is not None:
                node.close = line
                node.canon = _lazy(_json_compact, text, begun, start + 1)
            continue
        if frame is not None and frame[0] == "obj" and frame[3] is None:
            frame[3], frame[4] = json.loads(token), line  # an object key
            continue
        where: tuple = ()
        at = line
        if frame is not None:
            if frame[0] == "obj":
                where, at = (*frame[1], frame[3]), frame[4]
                frame[3] = None
            else:
                where = (*frame[1], frame[2])
                frame[2] += 1
        node = None
        if where:
            if len(nodes) >= MAX_NODES:
                raise _Bail
            if token in "{[":
                node = Node(where, at, at, OBJECT if token == "{" else ARRAY, True)
            else:
                node = Node(where, at, at, _json_scalar(token))
            nodes.append(node)
        if token in "{[":
            if len(frames) >= MAX_DEPTH:
                raise _Bail
            frames.append(["obj" if token == "{" else "arr", where, 0, None, 0])
            opened.append((node, start))
    return nodes


def _lazy(fn: Callable[[str], str], text: str, a: int, b: int) -> Callable[[], str]:
    return lambda: fn(text[a:b])


def _json_scalar(token: str) -> str:
    if token.startswith('"'):
        return json.dumps(json.loads(token), ensure_ascii=False)
    return token


# --- YAML -----------------------------------------------------------------------------

_BLOCK = re.compile(r"[|>][+\-0-9]*")


@dataclass
class _Ctx:
    indent: int
    kind: str  # "map" or "seq"
    comps: tuple
    count: int = 0


def _is_dash(body: str) -> bool:
    return body == "-" or body.startswith("- ")


def _yaml_key(body: str) -> tuple[str, str] | None:
    """(key, text after the colon) for `key: value`, or None when this is no mapping line."""
    if not body or body[0] in "[{?&*!|>%@`":
        raise _Bail
    if body[0] in "\"'":
        quoted = (_DOUBLE if body[0] == '"' else _SINGLE).match(body)
        if not quoted:
            raise _Bail
        rest = body[quoted.end() :].lstrip(" ")
        if not (rest == ":" or rest.startswith(": ")):
            return None
        token = quoted.group(0)
        key = _decode_quoted(token)
        return key, rest[1:].strip()
    match = re.search(r":(?:\s|$)", body)
    if not match:
        return None
    key = body[: match.start()].rstrip()
    if not key or " #" in key or key == "<<":
        raise _Bail
    return key, body[match.end() :].strip()


def _decode_quoted(token: str) -> str:
    if token[0] == "'":
        return token[1:-1].replace("''", "'")
    try:
        return json.loads(token)
    except ValueError:
        return token[1:-1]


def _strip_comment(value: str) -> str:
    """Drop a trailing ` # comment` that is outside quotes."""
    quote = ""
    for i, ch in enumerate(value):
        if quote:
            if ch == "\\" and quote == '"':
                continue
            if ch == quote:
                quote = ""
        elif ch in "\"'" and (i == 0 or value[i - 1] in " \t[{,:"):
            quote = ch
        elif ch == "#" and (i == 0 or value[i - 1] in " \t"):
            return value[:i].rstrip()
    return value


def _yaml_scalar(value: str) -> str:
    """The canonical text of a value on one line."""
    if not value or value.startswith("#"):
        return "null"
    if value[0] in "&*!@`%":
        raise _Bail
    if value[0] in "\"'":
        quoted = (_DOUBLE if value[0] == '"' else _SINGLE).match(value)
        if not quoted:
            raise _Bail  # a string that continues on the next line
        rest = value[quoted.end() :].strip()
        if rest and not rest.startswith("#"):
            raise _Bail
        return json.dumps(_decode_quoted(quoted.group(0)), ensure_ascii=False)
    value = _strip_comment(value)
    if value[:1] in "[{":
        if len(value) > MAX_FLOW:
            raise _Bail
        depth = 0
        for part in _tokens(value):
            if part in ("[", "{"):
                depth += 1
            elif part in ("]", "}"):
                depth -= 1
            elif part in ('"', "'"):  # a quote that never closes
                raise _Bail
            if depth < 0:
                raise _Bail
        if depth:
            raise _Bail
        return _compact(value)
    value = " ".join(value.split())
    return "null" if value in ("~", "null", "Null", "NULL") else value


def _yaml(source: str) -> list[Node]:
    lines = split_lines(source)
    if len(lines) > MAX_LINES:
        raise _Bail
    nodes: list[Node] = []
    ctxs: list[_Ctx] = []
    # (node, indent of the line that opened it, may a list sit at the same indent)
    pending: tuple[Node, int, bool] | None = None
    i = 0

    def add(comps: tuple, lineno: int, value: str, last: int = 0) -> Node:
        if len(nodes) >= MAX_NODES:
            raise _Bail
        node = Node(comps, lineno, last or lineno, value)
        nodes.append(node)
        return node

    def block_scalar(header: str, parent: int, at: int, node: Node) -> None:
        """Consume the indented lines that belong to a `|` or `>` value."""
        nonlocal i
        body: list[str] = []
        while i < len(lines):
            raw = lines[i]
            if raw.strip() and len(raw) - len(raw.lstrip(" ")) <= parent:
                break
            body.append(raw)
            i += 1
        while body and not body[-1].strip():
            body.pop()
        common = min((len(r) - len(r.lstrip(" ")) for r in body if r.strip()), default=0)
        text = "\n".join(r[common:].rstrip() for r in body)
        node.value = f"{header}\n{text}"
        node.last = at + len(body)

    def emit(indent: int, body: str, lineno: int, ctx: _Ctx) -> None:
        nonlocal pending
        if len(ctxs) > MAX_DEPTH:
            raise _Bail
        if ctx.kind == "seq":
            comps = (*ctx.comps, ctx.count)
            ctx.count += 1
            rest = body[1:]
            inner = rest.lstrip(" ")
            col = indent + 1 + len(rest) - len(inner)
            if not inner or inner.startswith("#"):
                pending = (add(comps, lineno, "null"), indent, False)
            elif _is_dash(inner):
                sub = _Ctx(col, "seq", comps)
                ctxs.append(sub)
                emit(col, inner, lineno, sub)
            elif _has_key(inner):
                sub = _Ctx(col, "map", comps)
                ctxs.append(sub)
                emit(col, inner, lineno, sub)
            else:
                scalar(comps, inner, lineno, indent)
            return
        found = _yaml_key(body)
        if found is None:
            raise _Bail  # a line that is not `key: value` inside a mapping
        key, value = found
        comps = (*ctx.comps, key)
        if not _strip_comment(value) or value.startswith("#"):
            pending = (add(comps, lineno, "null"), indent, True)
            return
        scalar(comps, value, lineno, indent)

    def scalar(comps: tuple, value: str, lineno: int, parent: int) -> None:
        head = _strip_comment(value)
        if _BLOCK.fullmatch(head):
            node = add(comps, lineno, head)
            block_scalar(head, parent, lineno, node)
            return
        add(comps, lineno, _yaml_scalar(value))

    def _has_key(text: str) -> bool:
        try:
            return _yaml_key(text) is not None
        except _Bail:
            return False

    seen_content = False
    while i < len(lines):
        raw = lines[i]
        lineno = i + 1
        i += 1
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith(("%", "...")):
            raise _Bail
        if stripped == "---" or stripped.startswith("--- "):
            if seen_content or stripped != "---":  # a second document, or content after it
                raise _Bail
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if raw[indent : indent + 1] == "\t" or "\t" in raw[:indent]:
            raise _Bail
        body = raw[indent:].rstrip()
        seen_content = True
        if pending is not None:
            node, opened, from_key = pending
            pending = None
            if indent > opened or (indent == opened and from_key and _is_dash(body)):
                dash = _is_dash(body)
                node.container, node.value = True, ARRAY if dash else OBJECT
                ctxs.append(_Ctx(indent, "seq" if dash else "map", node.comps))
        while ctxs and (
            ctxs[-1].indent > indent
            or (ctxs[-1].indent == indent and ctxs[-1].kind == "seq" and not _is_dash(body))
        ):
            ctxs.pop()
        if not ctxs:
            if nodes:  # text dedented below the first line
                raise _Bail
            ctxs.append(_Ctx(indent, "seq" if _is_dash(body) else "map", ()))
        top = ctxs[-1]
        if top.indent != indent or (top.kind == "seq") != _is_dash(body):
            raise _Bail
        emit(indent, body, lineno, top)
    return nodes


# --- TOML -----------------------------------------------------------------------------

_BARE = re.compile(r"[A-Za-z0-9_\-]+")


def _toml_key(text: str, pos: int) -> tuple[list[str], int]:
    parts: list[str] = []
    n = len(text)
    while True:
        while pos < n and text[pos] in " \t":
            pos += 1
        if pos >= n:
            raise _Bail
        if text[pos] == '"':
            m = _DOUBLE.match(text, pos)
            if not m:
                raise _Bail
            parts.append(_decode_quoted(m.group(0)))
            pos = m.end()
        elif text[pos] == "'":
            end = text.find("'", pos + 1)
            if end < 0:
                raise _Bail
            parts.append(text[pos + 1 : end])
            pos = end + 1
        else:
            m = _BARE.match(text, pos)
            if not m:
                raise _Bail
            parts.append(m.group(0))
            pos = m.end()
        while pos < n and text[pos] in " \t":
            pos += 1
        if pos < n and text[pos] == ".":
            pos += 1
            continue
        return parts, pos


def _toml_value(lines: list[str], i: int, col: int) -> tuple[str, int]:
    """(canonical value, index of its last line) of the value that starts at lines[i][col:]."""
    buf: list[str] = []
    depth, mode = 0, ""
    while True:
        line, pos = lines[i], col
        col = 0
        while pos < len(line):
            ch = line[pos]
            if not mode:
                if ch == "#":
                    break
                if line.startswith('"""', pos) or line.startswith("'''", pos):
                    mode = line[pos : pos + 3]
                    buf.append(mode)
                    pos += 3
                    continue
                if ch in "\"'":
                    mode = ch
                elif ch in "[{":
                    depth += 1
                elif ch in "]}":
                    depth -= 1
                    if depth < 0:
                        raise _Bail
                buf.append(ch)
                pos += 1
            elif mode in ('"', '"""') and ch == "\\":
                buf.append(line[pos : pos + 2])
                pos += 2
            elif line.startswith(mode, pos):
                buf.append(mode)
                pos += len(mode)
                mode = ""
            else:
                buf.append(ch)
                pos += 1
        if mode in ('"', "'"):
            raise _Bail
        if mode or depth:
            buf.append("\n")
            i += 1
            if i >= len(lines):
                raise _Bail
            continue
        joined = "".join(buf)
        if len(joined) > MAX_FLOW:
            raise _Bail
        return _compact(joined), i


def _toml(source: str) -> list[Node]:
    text = "\n".join(split_lines(source))
    if tomllib is not None:
        try:
            tomllib.loads(text)
        except (tomllib.TOMLDecodeError, ValueError, RecursionError):
            raise _Bail from None
    lines = text.split("\n")
    if len(lines) > MAX_LINES:
        raise _Bail
    nodes: list[Node] = []
    table: tuple = ()
    arrays: dict[tuple, int] = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        lineno = i + 1
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if len(nodes) >= MAX_NODES:
            raise _Bail
        if stripped.startswith("["):
            double = stripped.startswith("[[")
            start = line.index("[") + (2 if double else 1)
            keys, pos = _toml_key(line, start)
            tail = line[pos:].lstrip()
            closer = "]]" if double else "]"
            after = tail[len(closer) :].strip()
            if not tail.startswith(closer) or (after and not after.startswith("#")):
                raise _Bail
            key = tuple(keys)
            if double:
                arrays[key] = arrays.get(key, -1) + 1
                for old in [a for a in arrays if a[: len(key)] == key and a != key]:
                    del arrays[old]
            comps: list = []
            for j in range(1, len(key) + 1):
                comps.append(key[j - 1])
                if key[:j] in arrays:
                    comps.append(arrays[key[:j]])
            table = tuple(comps)
            node = Node(table, lineno, lineno, OBJECT, True)
            nodes.append(node)
            i += 1
            continue
        keys, pos = _toml_key(line, 0)
        rest = line[pos:].lstrip()
        if not rest.startswith("="):
            raise _Bail
        col = len(line) - len(rest) + 1
        value, last = _toml_value(lines, i, col)
        if not value:
            raise _Bail
        nodes.append(Node((*table, *keys), lineno, last + 1, value))
        i = last + 1
    return nodes


# --- INI ------------------------------------------------------------------------------


def _ini(source: str, properties: bool) -> list[Node]:
    lines = split_lines(source)
    if len(lines) > MAX_LINES:
        raise _Bail
    nodes: list[Node] = []
    section: tuple = ()
    last_key: Node | None = None
    key_indent = 0
    i = 0
    while i < len(lines):
        raw = lines[i]
        lineno = i + 1
        i += 1
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped[0] in "#;" or (properties and stripped[0] == "!"):
            continue
        indent = len(raw) - len(raw.lstrip())
        if last_key is not None and not properties and indent > key_indent:
            last_key.value += "\n" + " ".join(stripped.split())  # a continued value
            last_key.last = lineno
            continue
        if not properties and stripped.startswith("[") and stripped.endswith("]"):
            section = (stripped[1:-1].strip(),)
            nodes.append(Node(section, lineno, lineno, OBJECT, True))
            last_key = None
            continue
        match = re.search(r"[=:]" if not properties else r"(?<!\\)[=:\s]", stripped)
        key = stripped[: match.start()].strip() if match else stripped
        value = stripped[match.end() :].strip() if match else ""
        if properties:
            while value.endswith("\\") and not value.endswith("\\\\") and i < len(lines):
                value = value[:-1] + lines[i].strip()
                i += 1
        if not key:
            raise _Bail
        last_key = Node((*section, key), lineno, i, " ".join(value.split()) or "null")
        key_indent = indent
        nodes.append(last_key)
    return nodes


# --- choosing and capturing -----------------------------------------------------------


def kind_of(path: str) -> str:
    name = path.rsplit("/", 1)[-1].lower()
    if name.endswith((".yml", ".yaml")):
        return "yaml"
    if name.endswith(".json"):
        return "json"
    if name.endswith(".toml"):
        return "toml"
    if name.endswith((".ini", ".cfg", ".properties")) or name in (
        ".editorconfig",
        ".gitconfig",
        ".gitmodules",
        ".flake8",
        ".coveragerc",
        ".pylintrc",
    ):
        return "ini"
    return ""


BOM = "\ufeff"
_BOM_KEY = re.compile(r'\["\ufeff((?:[^"\\]|\\.)*)"\]')


def _without_bom(key: str) -> str:
    """A key recorded before a leading byte order mark was ignored: `["<BOM>name"]` is `name`."""
    match = _BOM_KEY.match(key)
    if not match:
        return key
    try:
        comp = json.loads('"' + match[1].replace("\\u005b", "[") + '"')
    except ValueError:
        return key
    return _paths((comp,))[0] + key[match.end() :]


def scan(kind: str, path: str, source: str) -> list[Node] | None:
    """The nodes of a file, or None when the scanner does not read this file."""
    source = source.removeprefix(BOM)  # a byte order mark is not part of the first key
    try:
        if kind == "yaml":
            return _yaml(source)
        if kind == "json":
            return _json(source)
        if kind == "toml":
            return _toml(source)
        if kind == "ini":
            return _ini(source, path.lower().endswith(".properties"))
    except (_Bail, RecursionError, ValueError, IndexError, OverflowError):
        return None
    return None


def _occurrences(nodes: list[Node]) -> dict[str, list[Node]]:
    by_path: dict[str, list[Node]] = {}
    for node in nodes:
        by_path.setdefault(node.path, []).append(node)
    return by_path


def _stored(node: Node, start: int, end: int, inside: bool) -> str:
    """What to remember of a node's value."""
    if node.container:
        if inside and node.canon is not None and len(node.whole()) <= MAX_VALUE:
            return node.whole()
        return node.value
    if node.line < start or node.last > end or len(node.value) > MAX_VALUE:
        return HASHED + digest(node.value)
    return node.value


def _previous(lines: list[str], start: int) -> str:
    for text in reversed(lines[: start - 1]):
        if text.strip():
            return text
    return ""


def norm_line(line: str) -> str:
    """Leading indentation kept as written; everything else squashed."""
    line = line.lstrip(BOM).rstrip()
    body = line.lstrip()
    return line[: len(line) - len(body)] + " ".join(body.split())


def annotate(anchor, source: str) -> None:
    """Record, on a new anchor for a file that is neither Python nor TypeScript, what
    the checks below need. Python and TypeScript files are left alone."""
    if anchor.path.endswith(PYTHON + TYPESCRIPT):
        return
    lines = split_lines(source)
    before = _previous(lines, anchor.start)
    anchor.tkind = "text"
    anchor.tcontext = digest(norm_line(before)) if before else ""
    kind = kind_of(anchor.path)
    nodes = scan(kind, anchor.path, source) if kind else None
    if not nodes:
        return
    start, end = anchor.start, anchor.end
    occ = _occurrences(nodes)
    facts: list[tuple[str, str]] = []
    whole: list[tuple] = []
    for node in nodes:
        if node.last < start or node.line > end:
            continue
        if any(node.comps[: len(p)] == p and len(node.comps) > len(p) for p in whole):
            continue
        inside = node.line >= start and (node.close or node.last) <= end
        value = _stored(node, start, end, inside)
        if node.container and value not in (OBJECT, ARRAY):
            whole.append(node.comps)
        same = occ[node.path]
        order = next(n for n, other in enumerate(same, 1) if other is node)
        key = node.path if len(same) == 1 else f"{node.path} #{order}"
        facts.append((key, value))
    if facts and len(facts) <= MAX_FACTS:
        anchor.tkind, anchor.tfacts = kind, sorted(facts)


# --- checking -------------------------------------------------------------------------


@dataclass
class Result:
    ok: bool
    lines: tuple[int, int] | None = None
    lost: tuple[tuple[str, str], ...] = ()
    cautions: tuple[str, ...] = ()


def _split_key(key: str) -> tuple[str, int]:
    match = re.fullmatch(r"(.*) #(\d+)", key)
    return (match[1], int(match[2])) if match else (key, 0)


def _same_value(node: Node, stored: str) -> bool:
    if stored in (OBJECT, ARRAY):
        return node.container and node.value == stored
    if stored.startswith(HASHED):
        return HASHED + digest(node.whole()) == stored
    return node.whole() == stored


def _shown(key: str, value: str) -> str:
    path = _split_key(key)[0]
    return f"{path} = {value}" if not value.startswith(HASHED) else f"{path} (its value)"


def check(anchor, source: str) -> Result:
    """Is what a text-mode anchor recorded still in the file?"""
    if anchor.tkind in STRUCTURED:
        nodes = scan(anchor.tkind, anchor.path, source)
        if nodes is not None:
            return _check_structured(anchor, nodes)
        result = _check_text(anchor, source)
        if result.ok:
            name = {"yaml": "YAML", "json": "JSON", "toml": "TOML", "ini": "INI"}[anchor.tkind]
            note = (
                f"the file is no longer read as {name} by Cogni's small reader, so this "
                "was checked as text only"
            )
            result.cautions = (note, *result.cautions)
        return result
    return _check_text(anchor, source)


def _check_structured(anchor, nodes: list[Node]) -> Result:
    by_path = _occurrences(nodes)
    erased: dict[str, list[Node]] = {}
    for each in nodes:
        erased.setdefault(each.erased, []).append(each)
    lost: list[tuple[str, str]] = []
    cautions: list[str] = []
    spots: list[Node] = []
    for key, value in anchor.tfacts:
        if BOM in key:
            key = _without_bom(key)
        path, nth = _split_key(key)
        here = by_path.get(path, [])
        node = (
            (here[nth - 1] if nth <= len(here) else None) if nth else (here[-1] if here else None)
        )
        if node is not None and _same_value(node, value):
            spots.append(node)
            if not nth and len(here) > 1:
                cautions.append(f"{path} now appears {len(here)} times; the last one wins")
            continue
        # The same path with another list position, and the same value: the list changed.
        other = [n for n in erased.get(_erase(path), []) if _same_value(n, value)]
        if len(other) == 1 and "[" in path and not nth:
            spots.append(other[0])
            cautions.append(f"list position changed: {path} is now {other[0].path}")
            continue
        lost.append(("", _shown(key, value)))
    lines = (min(n.line for n in spots), max(n.last for n in spots)) if spots else None
    return Result(not lost, lines, tuple(lost), tuple(dict.fromkeys(cautions)))


def _erase(path: str) -> str:
    return re.sub(r"\[\d+\]", "[]", path)


def _check_text(anchor, source: str) -> Result:
    """The cited block, with its indentation, and the line that came before it."""
    want = [norm_line(t) for t in split_lines(anchor.text) if t.strip()]
    have = [(n + 1, norm_line(t)) for n, t in enumerate(split_lines(source)) if t.strip()]
    if not want:
        return Result(False)
    spans = [
        i
        for i in range(len(have) - len(want) + 1)
        if all(have[i + j][1] == want[j] for j in range(len(want)))
    ]
    if not spans:
        return Result(False)

    def before(i: int) -> str:
        return digest(have[i - 1][1]) if i else ""

    def where(i: int) -> tuple[int, int]:
        return have[i][0], have[i + len(want) - 1][0]

    def near(i: int) -> int:
        return abs(have[i][0] - anchor.start)

    same = [i for i in spans if before(i) == anchor.tcontext]
    if same:
        return Result(True, where(min(same, key=near)))
    best = min(spans, key=near)
    return Result(
        True,
        where(best),
        cautions=("found elsewhere in the file, context differs",),
    )


def now_value(anchor, source: str, key: str) -> str | None:
    """What a structured fact says in the file today, for the message."""
    if anchor.tkind not in STRUCTURED:
        return None
    nodes = scan(anchor.tkind, anchor.path, source)
    path, nth = _split_key(key)
    here = [n for n in nodes or [] if n.path == path]
    if not here:
        return None
    node = here[nth - 1] if nth and nth <= len(here) else here[-1]
    value = node.value if node.container else node.whole()
    return f"{path} = {value}"


def limits_note(anchor) -> str:
    """For files checked with a weak method, say so. Empty for the stronger ones."""
    if anchor.path.endswith(PYTHON + TYPESCRIPT) or anchor.tkind in STRUCTURED:
        return ""
    if anchor.path.endswith(GO):
        if anchor.tkind != "text":  # written with the grammar: facts, not text
            return ""
        return "checked as text only: Go is not parsed here (pip install 'cogni-memory[go]')"
    if anchor.path.lower().endswith(JAVASCRIPT):
        if not anchor.tkind:  # parsed: its facts are checked like TypeScript's
            return ""
        return (
            "checked as text only: this JavaScript was saved without a syntax check (an older "
            "Cogni, or a file Cogni could not parse); cite it again to check its syntax"
        )
    return "checked as text only"
