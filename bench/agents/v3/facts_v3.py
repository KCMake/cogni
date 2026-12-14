"""Facts for the briefing study, each derived twice.

derive_tree   walks syntax trees (stalebench's scope helpers).
derive_text   re-reads the file text from git and uses a small hand-written scanner and
              regular expressions; it takes only the line where a function starts from
              the tree, and nothing else.

A fact enters the pool only if both give the same canonical answer at the old commit and
at the new one. Facts on which they disagree are dropped and counted.
"""

from __future__ import annotations

import ast
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE),
    str(HERE.parent),
    str(HERE.parent.parent),
    str(HERE.parent.parent.parent / "src"),
]

import make_tasks_v2 as mt  # noqa: E402
import stalebench as sb  # noqa: E402
import study_common as sc  # noqa: E402

MAX_HEADER_LINES = 30
SELF_NAMES = ("self", "cls")


@dataclass(frozen=True)
class Fact:
    family: str  # default | constant | params
    path: str
    qual: str  # "Class.method" or "func"; "" for a constant
    name: str  # parameter name (default), constant name, "" for params
    answer: str  # canonical answer
    display: str  # how the value is written in a note
    lines: tuple[int, int]  # the lines a note cites
    start: int  # first line of the `def` or of the assignment (for the text reader)

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.family, self.path, self.qual, self.name)

    @property
    def subject(self) -> tuple[str, str]:
        """What the note is about: a function, or a constant. One note per subject."""
        return (self.path, self.qual or self.name)


# ------------------------------------------------------ from syntax trees ---


def _bound_names(stmt: ast.stmt) -> list[str]:
    """Names a statement binds in its own scope (assignment, import, def, loop)."""
    out: list[str] = []
    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [stmt.name]
    if isinstance(stmt, (ast.Import, ast.ImportFrom)):
        return [(a.asname or a.name).split(".")[0] for a in stmt.names]
    targets: list[ast.expr] = []
    if isinstance(stmt, ast.Assign):
        targets = list(stmt.targets)
    elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign, ast.For, ast.AsyncFor)):
        targets = [stmt.target]
    elif isinstance(stmt, (ast.With, ast.AsyncWith)):
        targets = [i.optional_vars for i in stmt.items if i.optional_vars is not None]
    for target in targets:
        out += [n.id for n in ast.walk(target) if isinstance(n, ast.Name)]
    return out


def _scalar(node: ast.expr) -> tuple[str, str] | None:
    """(canonical answer, display) for a plain scalar literal, else None."""
    try:
        value = ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None
    if not sc.eligible_scalar(value):
        return None
    return sc.canon_value(value), ast.unparse(node)


def _param_names(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    a = fn.args
    names = [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs]
    if a.vararg:
        names.append(a.vararg.arg)
    if a.kwarg:
        names.append(a.kwarg.arg)
    return [n for n in names if n not in SELF_NAMES]


def derive_tree(snap: mt.Snapshot) -> dict[tuple[str, str, str, str], Fact]:
    facts: dict[tuple[str, str, str, str], Fact] = {}
    for path in snap.python_files():
        source = snap.read(path)
        root = None if source is None else sb.module(source)
        if root is None:
            continue
        # -- module constants: bound exactly once at module scope, directly in the body.
        bound: Counter = Counter()
        for stmt in sb.children(root):
            bound.update(_bound_names(stmt))
        for stmt in root.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                target, value = stmt.targets[0], stmt.value
            elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
                target, value = stmt.target, stmt.value
            else:
                continue
            if not isinstance(target, ast.Name) or bound[target.id] != 1:
                continue
            if target.id.startswith("__") or stmt.lineno != stmt.end_lineno:
                continue
            scalar = _scalar(value)
            if scalar:
                f = Fact(
                    "constant",
                    path,
                    "",
                    target.id,
                    scalar[0],
                    scalar[1],
                    (stmt.lineno, stmt.lineno),
                    stmt.lineno,
                )
                facts[f.key] = f
        # -- functions: module-level, or a method of a module-level class.
        classes = {n.name for n in sb.children(root) if isinstance(n, ast.ClassDef)}
        for qual, node in sb.walk_scopes(root):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            parts = qual.split(".")
            if len(parts) > 2 or (len(parts) == 2 and parts[0] not in classes):
                continue
            if len(sb.lookup(root, qual)) != 1:
                continue  # overloaded or redefined: ambiguous
            if len(parts) == 2 and len(sb.lookup(root, parts[0])) != 1:
                continue
            end = mt.header_end(node)
            names = _param_names(node)
            if names and len(names) <= sc.MAX_NAMES and end - node.lineno < MAX_HEADER_LINES:
                f = Fact(
                    "params",
                    path,
                    qual,
                    "",
                    sc.canon_names(names),
                    ", ".join(names),
                    (node.lineno, end),
                    node.lineno,
                )
                facts[f.key] = f
            for arg, default in sb.arguments(node):
                if default is None or arg.arg in SELF_NAMES:
                    continue
                scalar = _scalar(default)
                if scalar and default.end_lineno is not None:
                    first = min(arg.lineno, default.lineno)
                    f = Fact(
                        "default",
                        path,
                        qual,
                        arg.arg,
                        scalar[0],
                        scalar[1],
                        (first, default.end_lineno),
                        node.lineno,
                    )
                    facts[f.key] = f
    return facts


# ------------------------------------------------------ from the text only ---


def _scan(text: str, start: int, stop: str | None = None) -> tuple[list[str], int]:
    """Split `text[start:]` at depth-0 commas until the bracket that closes the list.

    Quote- and comment-aware. Returns (pieces, index just after the closing bracket)."""
    pieces: list[str] = []
    depth, current, i, quote = 0, [], start, ""
    while i < len(text):
        ch = text[i]
        if quote:
            current.append(ch)
            if ch == "\\":
                current.append(text[i + 1 : i + 2])
                i += 1
            elif text.startswith(quote, i):
                current.append(quote[1:])
                i += len(quote) - 1
                quote = ""
        elif ch == "#":
            while i < len(text) and text[i] != "\n":
                i += 1
            continue
        elif ch == "\\" and text[i + 1 : i + 2] == "\n":  # a line continuation
            i += 2
            continue
        elif ch in "'\"":
            quote = ch * 3 if text.startswith(ch * 3, i) else ch
            current.append(quote)
            i += len(quote) - 1
        elif ch in "([{":
            depth += 1
            current.append(ch)
        elif ch in ")]}":
            if depth == 0:
                pieces.append("".join(current))
                return pieces, i + 1
            depth -= 1
            current.append(ch)
        elif ch == "," and depth == 0:
            pieces.append("".join(current))
            current = []
        else:
            current.append(ch)
        i += 1
    raise ValueError("unbalanced brackets")


def _first_top_level(text: str, char: str) -> int:
    """Index of the first `char` outside quotes and brackets, or -1."""
    depth, quote, i = 0, "", 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 1
            elif text.startswith(quote, i):
                i += len(quote) - 1
                quote = ""
        elif ch in "'\"":
            quote = ch * 3 if text.startswith(ch * 3, i) else ch
            i += len(quote) - 1
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == char and depth == 0:
            return i
        i += 1
    return -1


PARAM = re.compile(r"(\*{0,2})\s*([A-Za-z_]\w*)\s*(.*)\Z", re.S)


def text_signature(text: str, start_line: int, qual: str) -> list[tuple[str, str | None]] | None:
    """[(parameter name, default source or None)] read from the `def` that starts at
    `start_line`, or None if the text there is not that function."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not 1 <= start_line <= len(lines):
        return None
    chunk = "\n".join(lines[start_line - 1 : start_line - 1 + MAX_HEADER_LINES + 5])
    head = re.match(r"[ \t]*(?:async[ \t]+)?def[ \t]+(\w+)[ \t]*\(", chunk)
    if not head or head.group(1) != qual.rsplit(".", 1)[-1]:
        return None
    try:
        pieces, _ = _scan(chunk, head.end())
    except ValueError:
        return None
    out: list[tuple[str, str | None]] = []
    for piece in pieces:
        piece = piece.strip()
        if piece in ("", "*", "/"):
            continue
        eq = _first_top_level(piece, "=")
        left, default = (piece, None) if eq < 0 else (piece[:eq], piece[eq + 1 :].strip())
        colon = _first_top_level(left, ":")
        if colon >= 0:
            left = left[:colon]
        match = PARAM.match(left.strip())
        if not match or match.group(3).strip():
            return None
        out.append((match.group(2), default))
    return out


def text_constant(text: str, name: str) -> str | None:
    """The canonical value of `NAME = <literal>` found at the start of exactly one line."""
    pattern = re.compile(
        rf"^{re.escape(name)}[ \t]*(?::[^=\n]+?)?[ \t]*=(?!=)[ \t]*(.+?)[ \t]*$", re.M
    )
    stripped = re.sub(r"[ \t]+#[^\n'\"]*$", "", text, flags=re.M)  # comment after code
    found = pattern.findall(stripped)
    if len(found) != 1:
        return None
    try:
        value = ast.literal_eval(found[0])
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        return None
    return sc.canon_value(value) if sc.eligible_scalar(value) else None


def derive_text(
    snap: mt.Snapshot, family: str, path: str, qual: str, name: str, start: int
) -> str | None:
    """The canonical answer for one fact, from text only; None if it cannot be read."""
    text = snap.read(path)
    if text is None:
        return None
    if family == "constant":
        return text_constant(text, name)
    params = text_signature(text, start, qual)
    if params is None:
        return None
    names = [n for n, _ in params if n not in SELF_NAMES]
    if family == "params":
        return sc.canon_names(names) if names else None
    for arg, default in params:
        if arg == name and default is not None:
            try:
                value = ast.literal_eval(default)
            except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
                return None
            return sc.canon_value(value) if sc.eligible_scalar(value) else None
    return None


# ------------------------------------------------------------------ pool ---


@dataclass
class Candidate:
    old: Fact
    new: Fact
    stale: bool
    file_changed: bool  # the cited file differs between the two commits (or is gone)
    # Where the new value of a stale fact first took effect on the first-parent history
    # (transitions.py); None until looked up, and for facts that are not stale.
    changed_commit: str | None = None
    changed_ts: int | None = None
    changed_date: str | None = None

    @property
    def family(self) -> str:
        return self.old.family


def build_pool(
    old: mt.Snapshot, new: mt.Snapshot, moves: dict[str, str]
) -> tuple[list[Candidate], Counter]:
    """Every fact that has a canonical answer at both commits, derived twice.

    `moves` maps a path at the old commit to its path at the new one. The statistics
    count, per family, what was lost at each step."""
    f0, f1 = derive_tree(old), derive_tree(new)
    stats: Counter = Counter()
    pool: list[Candidate] = []
    for _key, a in sorted(f0.items()):
        stats[f"{a.family}: facts at the old commit"] += 1
        moved = moves.get(a.path)
        b = f1.get((a.family, moved, a.qual, a.name)) if moved else None
        if b is None:
            stats[f"{a.family}: dropped, no canonical answer at the new commit"] += 1
            continue
        t0 = derive_text(old, a.family, a.path, a.qual, a.name, a.start)
        t1 = derive_text(new, b.family, b.path, b.qual, b.name, b.start)
        if t0 != a.answer or t1 != b.answer:
            stats[f"{a.family}: dropped, tree and text derivations disagree"] += 1
            continue
        stale = a.answer != b.answer
        changed = old.blobs.get(a.path) != new.blobs.get(a.path)
        stats[f"{a.family}: in the pool"] += 1
        stats[f"{a.family}: in the pool and stale"] += stale
        pool.append(Candidate(a, b, stale, changed))
    return pool, stats
