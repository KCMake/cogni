"""Evidence: what a memory points at, and how to tell whether it is still there.

The idea in one paragraph: a memory cites some lines of code. Instead of hashing
those lines (which breaks when code merely moves or gets reformatted), we break
them into small *facts* taken from the syntax tree, such as "parameter `timeout`
of `fetch` defaults to 30" or "`Client.send` contains `raise TimeoutError`".
Each fact is remembered together with the function or class it lives in. Later
we ask: is every one of those facts still present in that function or class?
"""

from __future__ import annotations

import ast
import hashlib
import posixpath
import sys
import warnings
from dataclasses import asdict, dataclass, field, replace
from typing import cast

from .cache import bounded

CAUTION_LEVEL = 1  # raised when anchors record something new that cautions use
# Raised when fact keys change. Anchors written before the change (level 0) are matched with
# the old keys, so a memory made by an earlier Cogni does not turn into a false alarm.
# Level 6: JavaScript files are parsed (before, they were matched as text), with CommonJS
# facts. Levels 5 and 6 describe Python and TypeScript the same way, so the only effect on
# memories made before level 6 is that a Cogni older than 6 refuses to read the new ones.
DETECTOR_LEVEL = 6
SHAPE_LIMIT = 300  # most hashes an anchor keeps of the code around what it cites
MODULE = ""  # scope name for code that is not inside any function or class

# Facts about how something is declared (TypeScript `const`), not about its contents. They
# are kept out of the fingerprints that recognise moved code and out of the text-search baselines.
DECLARED = "const "

PYTHON = (".py", ".pyi")
TYPESCRIPT = (".ts", ".tsx", ".mts", ".cts")
# JavaScript is read with the TSX grammar (a superset; see docs/HOW_IT_WORKS.md).
JAVASCRIPT = (".js", ".jsx", ".mjs", ".cjs")
TS_JS = TYPESCRIPT + JAVASCRIPT  # every file that typescript.py reads
GO = (".go",)  # parsed only when the optional `cogni-memory[go]` grammar is installed


def parse_file(path: str, source: str) -> Parsed | None:
    """Facts for a file in a supported language, or None."""
    if path.endswith(PYTHON):
        return parse(source)
    if path.endswith(TS_JS):
        from . import typescript  # loaded only when a TypeScript or JavaScript file is involved

        if path.endswith(JAVASCRIPT):
            return typescript.parse(source, True, js=True)  # JSX is common in .js files
        return typescript.parse(source, path.endswith(".tsx"))
    if path.endswith(GO):
        from . import golang  # None when the Go grammar is not installed

        return golang.parse(source)
    return None


def running_python() -> tuple[int, int]:
    """The Python version that is checking memories now."""
    return sys.version_info[0], sys.version_info[1]


def python_label() -> str:
    return "{}.{}".format(*running_python())


def _version(label: str) -> tuple[int, ...] | None:
    try:
        return tuple(int(part) for part in label.split("."))
    except ValueError:
        return None


TOO_DEEP = "too deeply nested"
TOO_BIG = "too large for this Python"

# CPython before 3.11 has no recursion guard when it turns a parsed file into a syntax tree,
# so a file that is one very long chain (`1+1+1+...`, `a.b.b.b...`, `f()()()...`) crashes the
# whole process with a segmentation fault instead of raising RecursionError. Measured on
# CPython 3.10.20 with an 8 MB stack: chains of 130,000 terms parse, 150,000 crash. Every term
# takes at least two characters, so a source of at most 200,000 characters has at most 100,000
# terms, which leaves a margin. Larger files are not parsed on those versions.
OLD_PYTHON_PARSE_LIMIT = 200_000


def _before_3_11() -> bool:
    return sys.version_info < (3, 11)


class TooComplex(RecursionError):
    """`ast.parse` gave up on a file in a way that is not a syntax error.

    CPython 3.13 raises `MemoryError: Parser stack overflowed` for a very long `elif`
    chain, and other versions or builds can raise other classes. Whatever the class, the
    file is "too deeply nested" to read, never a reason to crash the check."""


def parse_tree(source: str) -> ast.Module:
    """`ast.parse` of Python source. Raises SyntaxError, ValueError or RecursionError only."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            return ast.parse(source.removeprefix("\ufeff"))
    except (SyntaxError, ValueError, RecursionError):
        raise
    except Exception as error:  # noqa: BLE001 - MemoryError, OverflowError, anything else
        raise TooComplex(type(error).__name__) from error


def too_big_for_this_python(source: str) -> bool:
    """True when parsing `source` could crash this (pre-3.11) Python."""
    return len(source) > OLD_PYTHON_PARSE_LIMIT and _before_3_11()


def syntax_problem(source: str) -> str:
    """Where this Python gives up on a file, such as "line 4: invalid syntax"."""
    if too_big_for_this_python(source):
        return TOO_BIG
    try:
        tree = parse_tree(source)
        _Collector().body(tree.body, MODULE)  # parse() fails on the same files
    except SyntaxError as error:
        return f"line {error.lineno}: {error.msg}" if error.lineno else str(error.msg)
    except RecursionError:
        return TOO_DEEP
    except ValueError as error:
        return str(error)
    return ""


def cannot_parse(path: str, source: str, remembered: str = "") -> str:
    """Why a file could not be read, and how to get it read.

    A file that fails to parse is not evidence that a memory went out of date. It
    was either broken by an edit, or written in syntax that this Python is too old
    to read (for example the memory was made on 3.14 and is checked on 3.11).
    `remembered` is the Python version the memory was made under, if known.
    """
    if path.endswith(TS_JS):
        return (
            f"{path} cannot be parsed (a syntax error, or syntax that Cogni's TypeScript "
            "grammar does not know), so Cogni cannot check the cited code"
        )
    if path.endswith(GO):
        from . import golang

        return golang.cannot_parse(path)
    now = python_label()
    problem = syntax_problem(source)
    where = f" ({problem})" if problem else ""
    if problem == TOO_BIG:  # not a syntax error either; a newer Python reads it
        return (
            f"{path} is larger than {OLD_PYTHON_PARSE_LIMIT // 1000} KB, which Python {now} "
            "cannot read safely (before 3.11 a very deeply nested file can crash it): run "
            "Cogni under Python 3.11 or newer to check this file"
        )
    if problem == TOO_DEEP:  # not a syntax error, and a newer Python would not help
        return (
            f"{path} is too deeply nested to analyse under Python {now}: flatten the "
            "deepest expression or split the file"
        )
    older, written = _version(now), _version(remembered)
    if older and written and written > older:
        remembered = ".".join(map(str, written))
        return (
            f"{path} cannot be parsed by this Python ({now}){where}. The memory was written "
            f"under Python {remembered}, so the file probably uses newer syntax: check it "
            f"with Python {remembered} or newer"
        )
    return (
        f"{path} does not parse under Python {now}{where}. It has a syntax error, or it "
        "uses syntax newer than this Python: fix it or upgrade Python"
    )


def split_lines(source: str) -> list[str]:
    """Split the way Python's parser counts lines.

    `str.splitlines` also breaks on form feeds and Unicode separators, which would
    shift every line number after one of them.
    """
    lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return lines[:-1] if lines and lines[-1] == "" else lines


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


@dataclass(frozen=True)
class Unit:
    """One checkable piece of a syntax tree."""

    scope: str  # dotted name, e.g. "Client.send"; "" for module level
    start: int
    end: int
    key: str  # identity, independent of formatting, comments and Python version
    refs: tuple[str, ...] = ()  # CONSTANT_STYLE names this piece reads
    guards: tuple[str, ...] = ()  # the conditions, loops and handlers it runs under
    show: str = ""  # readable form, for messages only
    whole: bool = False  # only counts when a citation covers all of it
    exits: tuple[str, ...] = ()  # earlier checks in the function that can leave it


SIGNATURE = "params "  # key prefix of a whole parameter list; see Signature


@dataclass(frozen=True)
class Signature:
    """The whole parameter list of one def: what "`f` takes a, b, c" is about.

    It is anchored only when a citation shows all of it and stays inside the def's header
    (decorators, `def` line, parameters), so that an added, removed, renamed or reordered
    parameter is noticed, which the per-parameter facts alone cannot do for a new one."""

    scope: str
    key: str  # SIGNATURE + hash of the kinds and names in call order; not defaults or hints
    show: str  # "parameters (a, b, *args, c, **kw)", for messages only
    first: int  # the first line that holds a parameter other than a leading self or cls
    last: int  # the last line that holds a parameter or its default
    top: int  # the first decorator, or the `def` line
    header_end: int  # the last line before the body (the `def` line for a one-liner)


@dataclass
class Parsed:
    units: list[Unit]
    scopes: dict[str, tuple[int, int]]  # name -> (first line, last line)
    constants: dict[str, str] = field(default_factory=dict)  # NAME -> its fact key
    class_constants: dict[tuple[str, str], str] = field(default_factory=dict)  # (class, NAME)
    imports: dict[str, tuple[int, str, str]] = field(default_factory=dict)
    star_imports: list[tuple[int, str]] = field(default_factory=list)  # from m import *
    bases: dict[str, list[str]] = field(default_factory=dict)  # class -> its base classes
    readable: dict[str, str] = field(default_factory=dict)  # key -> readable form
    # (scope, kind) -> one tuple of "name<TAB>key" items per definition of that scope.
    # Kinds: decorators, bases, keywords, implements. Used only for cautions, so it is
    # kept out of `units`, which decide whether a memory is outdated.
    layout: dict[tuple[str, str], list[tuple[str, ...]]] = field(default_factory=dict)
    # Units of a def that a later def of the same name in the same block has replaced.
    # They are not facts about the code that runs; kept only to read old memories.
    shadowed: list[Unit] = field(default_factory=list)
    signatures: list[Signature] = field(default_factory=list)  # Python defs with parameters

    def keys(self, scope: str) -> set[str]:
        return {u.key for u in self.units if u.scope == scope}


def _is_docstring(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _src(node: ast.AST | None) -> str:
    return "" if node is None else ast.unparse(node)


# Fields that carry no meaning here, or that only some Python versions produce.
IGNORED_FIELDS = {"ctx", "kind", "type_comment"}


def canonical(value) -> str:
    """The structure of a piece of code, identical on every Python version.

    `ast.unparse` is not: 3.10 and 3.12 print the same tuple or lambda differently.
    """
    if isinstance(value, ast.AST):
        parts = []
        for name in value._fields:
            child = getattr(value, name, None)
            if name not in IGNORED_FIELDS and child is not None and child != []:
                parts.append(f"{name}={canonical(child)}")
        return f"{type(value).__name__}({','.join(parts)})"
    if isinstance(value, list):
        return f"[{','.join(canonical(v) for v in value)}]"
    return repr(value)


def mark(*nodes) -> str:
    """Short stable identifier for some syntax nodes."""
    return "#" + digest("|".join(canonical(n) for n in nodes))


def is_constant_name(name: str) -> bool:
    return name.lstrip("_").isupper()


def _dotted(node: ast.expr) -> str:
    """`pkg.config` for a chain of plain names, else an empty string."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name) and len(parts) < 4:
        return ".".join([node.id, *reversed(parts)])
    return ""


def _refs(*nodes: ast.AST | None) -> tuple[str, ...]:
    """Constants that are read: `NAME`, `self.NAME`, `Class.NAME`, `module.NAME`."""
    names = set()
    for node in nodes:
        for n in ast.walk(node) if node is not None else ():
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and is_constant_name(n.id):
                names.add(n.id)
            elif isinstance(n, ast.Attribute) and is_constant_name(n.attr):
                owner = _dotted(n.value)
                if owner:
                    names.add(f"{'self' if owner == 'cls' else owner}.{n.attr}")
    return tuple(sorted(names))


def _last_name(node: ast.expr | None) -> str:
    """`errors.Timeout(...)` -> `Timeout`."""
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _catches(handler: ast.ExceptHandler, raised: str) -> list[str]:
    """Names in this handler that could swallow an exception called `raised`."""
    last = handler.body[-1]
    if isinstance(last, ast.Raise) and last.exc is None:  # it passes it on
        return []
    if handler.type is None:
        return ["everything"]
    types = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    names = [_last_name(t) for t in types]
    return [n for n in names if n in (raised, "Exception", "BaseException") or not raised]


def _exits(statements: list[ast.stmt]) -> bool:
    """Does control always leave? Then `else` after it is only a matter of style."""
    last = statements[-1] if statements else None
    return isinstance(last, (ast.Return, ast.Raise, ast.Continue, ast.Break))


def _same_scope(node: ast.AST):
    """Walk a statement without going into functions, lambdas or classes."""
    yield node
    for child in ast.iter_child_nodes(node):
        if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            yield from _same_scope(child)


BROAD = ("Exception", "BaseException")


def _swallowing(handlers: list[ast.ExceptHandler]) -> list[str]:
    """Broad `except` clauses that never raise again: the error stops there."""
    found = []
    for handler in handlers:
        if any(isinstance(n, ast.Raise) for stmt in handler.body for n in _same_scope(stmt)):
            continue
        if handler.type is None:
            found.append("a bare except")
            continue
        types = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
        found += [f"except {n}" for n in (_last_name(t) for t in types) if n in BROAD]
    return sorted(set(found))


def _params(fn: ast.FunctionDef | ast.AsyncFunctionDef):
    """Yield (kind, arg, default) for every parameter.

    Kinds: param (either way), posonly (before `/`), kwonly (after `*`), vararg, kwarg."""
    a = fn.args
    positional = a.posonlyargs + a.args
    defaults = [None] * (len(positional) - len(a.defaults)) + list(a.defaults)
    for i, (arg, default) in enumerate(zip(positional, defaults)):
        # A parameter before `/` can no longer be passed by name, one after `*` only by name.
        yield "posonly" if i < len(a.posonlyargs) else "param", arg, default
    if a.vararg:
        yield "vararg", a.vararg, None
    for arg, default in zip(a.kwonlyargs, a.kw_defaults):
        yield "kwonly", arg, default
    if a.kwarg:
        yield "kwarg", a.kwarg, None


def _signature(scope: str, fn: ast.FunctionDef | ast.AsyncFunctionDef) -> Signature | None:
    """The parameter list of a def as one fact; None if it has no parameter besides self/cls.

    Positional parameters keep their order and kind (positional-only or not), keyword-only
    ones are a set because their order changes nothing for a caller, defaults and type
    hints are left out (a default is a fact of its own, hints are not tracked)."""
    a = fn.args
    positional = a.posonlyargs + a.args
    called = [
        f"{'posonly' if i < len(a.posonlyargs) else 'param'} {x.arg}"
        for i, x in enumerate(positional)
    ]
    shown = [x.arg for x in a.posonlyargs] + (["/"] if a.posonlyargs else [])
    shown += [x.arg for x in a.args]
    if a.vararg:
        called.append(f"vararg {a.vararg.arg}")
        shown.append(f"*{a.vararg.arg}")
    elif a.kwonlyargs:
        shown.append("*")
    called += sorted(f"kwonly {x.arg}" for x in a.kwonlyargs)
    shown += [x.arg for x in a.kwonlyargs]
    if a.kwarg:
        called.append(f"kwarg {a.kwarg.arg}")
        shown.append(f"**{a.kwarg.arg}")
    nodes: list[ast.arg | ast.expr] = [
        *positional,
        *a.kwonlyargs,
        *a.defaults,
        *(d for d in a.kw_defaults if d),
    ]
    nodes += [n for n in (a.vararg, a.kwarg) if n]
    if positional and positional[0].arg in ("self", "cls"):
        nodes.remove(positional[0])
    if not any(isinstance(n, ast.arg) for n in nodes):
        return None
    first = min(n.lineno for n in nodes)
    last = max(getattr(n, "end_lineno", None) or n.lineno for n in nodes)
    top = min([fn.lineno] + [d.lineno for d in fn.decorator_list])
    header_end = max(fn.lineno, fn.body[0].lineno - 1, last)
    key = SIGNATURE + "#" + digest("|".join(called))
    return Signature(scope, key, f"parameters ({', '.join(shown)})", first, last, top, header_end)


PLAIN_DECORATORS = {
    "staticmethod",
    "classmethod",
    "property",
    "abstractmethod",
    "abc.abstractmethod",
    "cached_property",
    "functools.cached_property",
}


def _replaced(statements: list[ast.stmt]) -> set[int]:
    """Positions of plain defs that a later def of the same name in this block replaces.

    Only when nothing else can keep the first one alive: it carries no decorator that
    could register it (only `staticmethod`, `property` and the like), the later one does
    not build on it (`@name.setter`, `@name.register`), and nothing reads the name in
    between. Overloads and property setters are therefore left alone."""
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    dead: set[int] = set()
    latest: dict[str, int] = {}
    for i, node in enumerate(statements):
        if not isinstance(node, functions):
            continue
        name = node.name
        j = latest.get(name)
        latest[name] = i
        if j is None or not name.strip("_"):
            continue
        first = cast(ast.FunctionDef, statements[j])
        if any(_src(d) not in PLAIN_DECORATORS for d in first.decorator_list):
            continue
        if any(
            isinstance(n, ast.Name) and n.id == name
            for d in node.decorator_list
            for n in ast.walk(d)
        ):
            continue
        between = statements[j + 1 : i]
        if any(
            isinstance(n, ast.Name) and n.id == name for stmt in between for n in ast.walk(stmt)
        ):
            continue
        dead.add(j)
    return dead


class _Collector:
    def __init__(self) -> None:
        self.units: list[Unit] = []
        self.scopes: dict[str, tuple[int, int]] = {}
        self.guards: tuple[str, ...] = ()
        self.handlers: tuple[list[ast.ExceptHandler], ...] = ()  # enclosing `try`s
        self.exits: tuple[str, ...] = ()
        self.suppressing: tuple[tuple[str, ...], ...] = ()  # `with suppress(...)` blocks
        self.bases: dict[str, list[str]] = {}
        self.readable: dict[str, str] = {}
        self.layout: dict[tuple[str, str], list[tuple[str, ...]]] = {}
        self.shadowed: list[Unit] = []  # units of defs that a later def replaced
        self.signatures: list[Signature] = []

    def swallows(self, names: list[str], what: str) -> tuple[str, ...]:
        """Cautions-only marker for code that runs where errors are swallowed."""
        if not names:
            return ()
        key = f"~swallowed by {', '.join(names)}"
        where = f"{what} ({', '.join(names)})"
        self.readable[key] = (
            f"it now runs inside {where} that swallows errors, "
            "so errors raised here are now caught and may be hidden"
        )
        return (key,)

    def guarded(self, guard: str, statements: list[ast.stmt], scope: str) -> None:
        outer = self.guards
        self.guards = outer + (guard,)
        self.body(statements, scope)
        self.guards = outer

    def add(self, scope: str, node, key: str, show: str, end_node=None, refs=()) -> None:
        end = getattr(end_node or node, "end_lineno", None) or node.lineno
        guards = self.guards
        if isinstance(node, ast.Raise):
            raised = _last_name(node.exc)
            caught_by = where = ""  # what could swallow it; the innermost enclosing block wins
            for handlers in self.handlers:
                caught = sorted({n for h in handlers for n in _catches(h, raised)})
                if caught:
                    caught_by = f"caught by {', '.join(caught)}"
                    where = f"try ... except {', '.join(caught)}"
                    guards += (caught_by,)
                    self.readable[caught_by] = where
            for names in self.suppressing:
                caught = sorted({n for n in names if n in (raised, "Exception", "BaseException")})
                if caught or not raised:
                    caught_by = f"caught by {', '.join(caught or names)}"
                    where = f"with suppress({', '.join(caught or names)})"
                    guards += (caught_by,)
                    self.readable[caught_by] = where
            if caught_by:
                # Before DETECTOR_LEVEL 5 the key was only `caught by X`, which hid what was raised.
                key = f"{key} {caught_by}"
                self.readable[key] = f"{show}  (inside {where})"
        unit = Unit(scope, node.lineno, end, key, refs, guards, show, exits=self.exits)
        self.units.append(unit)

    def body(self, statements: list[ast.stmt], scope: str) -> None:
        outer = self.exits
        replaced = _replaced(statements)
        for i, node in enumerate(statements):
            before, before_signatures = len(self.units), len(self.signatures)
            self.statement(node, scope)
            if i in replaced:  # what a def that is overridden says is not true of the code
                self.shadowed += self.units[before:]
                del self.units[before:]
                del self.signatures[before_signatures:]
            self.exits += self.leaves(node)
        self.exits = outer

    def leaves(self, node: ast.stmt) -> tuple[str, ...]:
        """Checks that decide whether the statements after this one run at all."""
        found: tuple[str, ...] = ()
        if isinstance(node, ast.Assert):
            key = f"assert {mark(node.test)}"
            self.readable[key] = f"assert {_src(node.test)}"
            found = (key,)
        elif isinstance(node, ast.If):
            if _exits(node.body):
                found = (f"if {mark(node.test)}",)
            if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                found += self.leaves(node.orelse[0])
        elif isinstance(node, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
            word = type(node).__name__.lower()
            key = f"~{word}"
            self.readable[key] = (
                f"an unconditional `{word}` now comes before it, so it may never run"
            )
            found = (key,)
        return found

    def statement(self, node: ast.stmt, scope: str) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            self.definition(node, scope)
        elif isinstance(node, (ast.If, ast.While)):
            word = "if" if isinstance(node, ast.If) else "while"
            key = f"{word} {mark(node.test)}"
            show = f"{word} {_src(node.test)}"
            self.add(scope, node, key, show, node.test, _refs(node.test))
            self.guarded(key, node.body, scope)
            if isinstance(node, ast.If) and _exits(node.body):
                self.body(node.orelse, scope)
            else:
                self.guarded(f"else of {key}", node.orelse, scope)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            word = "async for" if isinstance(node, ast.AsyncFor) else "for"
            key = f"{word} {mark(node.target, node.iter)}"
            show = f"{word} {_src(node.target)} in {_src(node.iter)}"
            self.add(scope, node, key, show, node.iter, _refs(node.iter))
            self.guarded(key, node.body, scope)
            self.body(node.orelse, scope)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            outer = self.guards
            word = "async with" if isinstance(node, ast.AsyncWith) else "with"
            for item in node.items:
                expr = item.context_expr
                key = f"{word} {mark(expr)}"
                self.add(scope, node, key, f"{word} {_src(expr)}", expr, _refs(expr))
                self.readable[key] = f"{word} {_src(expr)}"
            self.guards = outer + tuple(f"{word} {mark(i.context_expr)}" for i in node.items)
            outer_suppressing, outer_exits = self.suppressing, self.exits
            for item in node.items:
                call = item.context_expr
                if isinstance(call, ast.Call) and _last_name(call) == "suppress":
                    names = tuple(_last_name(a) for a in call.args)
                    self.suppressing += (names,)
                    broad = [n for n in names if n in BROAD]
                    self.exits += self.swallows(
                        [f"suppress({n})" for n in broad], "a `with suppress(...)`"
                    )
            self.body(node.body, scope)
            self.suppressing, self.exits = outer_suppressing, outer_exits
            self.guards = outer
        elif isinstance(node, ast.Try) or type(node).__name__ == "TryStar":
            node = cast(ast.Try, node)  # TryStar (3.11+) has the same fields
            outer_handlers = self.handlers
            if node.handlers:
                self.handlers = outer_handlers + (node.handlers,)
            outer_exits = self.exits
            self.exits += self.swallows(_swallowing(node.handlers), "a `try`")
            self.body(node.body, scope)
            self.exits = outer_exits
            self.handlers = outer_handlers
            for handler in node.handlers:
                key = f"except {mark(handler.type)}"
                show = f"except {_src(handler.type)}"
                self.add(scope, handler, key, show, handler.type or handler)
                self.guarded(key, handler.body, scope)
            self.body(node.orelse, scope)
            self.guarded("finally", node.finalbody, scope)
        elif isinstance(node, ast.Match):
            subject = node.subject
            self.add(scope, node, f"match {mark(subject)}", f"match {_src(subject)}", subject)
            for case in node.cases:
                key = f"case {mark(subject, case.pattern, case.guard)}"
                show = f"case {_src(case.pattern)}"
                if case.guard is not None:
                    show += f" if {_src(case.guard)}"
                refs = _refs(case.pattern, case.guard)
                self.add(scope, case.pattern, key, show, case.guard, refs)
                self.readable[key] = show
                self.guarded(key, case.body, scope)
        elif not _is_docstring(node):
            self.simple(node, scope)

    def simple(self, node: ast.stmt, scope: str) -> None:
        target = value = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign):
            # Same rule as parameters: adding a type hint is not a change.
            target, value = node.target, node.value
        if isinstance(target, ast.Name) and value is not None:
            show = f"{target.id} = {_src(value)}"
            self.add(scope, node, f"{target.id} = {mark(value)}", show, refs=_refs(value))
        elif (
            isinstance(target, (ast.Tuple, ast.List))
            and isinstance(value, (ast.Tuple, ast.List))
            and len(target.elts) == len(value.elts)
            and all(isinstance(t, ast.Name) for t in target.elts)
        ):  # LO, HI = 1, 10 is two assignments
            for t, v in zip(target.elts, value.elts):
                name = cast(ast.Name, t).id
                self.add(scope, node, f"{name} = {mark(v)}", f"{name} = {_src(v)}", refs=_refs(v))
        elif target is not None and value is not None:  # self.x = ..., with or without a hint
            show = f"{_src(target)} = {_src(value)}"
            self.add(scope, node, mark(target, value), show, refs=_refs(value))
        else:
            self.add(scope, node, mark(node), _src(node), refs=_refs(node))

    def definition(self, node, parent: str) -> None:
        name = f"{parent}.{node.name}" if parent else node.name
        first = min([node.lineno] + [d.lineno for d in node.decorator_list])
        # Overloads and conditional redefinitions share a name: widen the span.
        if name in self.scopes:
            a, b = self.scopes[name]
            self.scopes[name] = (min(a, first), max(b, node.end_lineno))
        else:
            self.scopes[name] = (first, node.end_lineno)
        for deco in node.decorator_list:
            self.add(name, deco, f"@{mark(deco)}", f"@{_src(deco)}")
        decorators = tuple(
            f"{_src(d.func if isinstance(d, ast.Call) else d)}\t@{mark(d)}"
            for d in node.decorator_list
        )
        self.layout.setdefault((name, "decorators"), []).append(decorators)
        if isinstance(node, ast.ClassDef):
            self.bases[name] = [_src(base) for base in node.bases]
            self.layout.setdefault((name, "bases"), []).append(
                tuple(f"{_src(b)}\tbase {mark(b)}" for b in node.bases)
            )
            keywords = []
            for kw in node.keywords:
                key = f"kw {kw.arg}={mark(kw.value)}"
                label = f"{kw.arg}={_src(kw.value)}" if kw.arg else f"**{_src(kw.value)}"
                self.readable[key] = label
                keywords.append(f"{kw.arg or '**'}\t{key}")
            self.layout.setdefault((name, "keywords"), []).append(tuple(keywords))
            self.units.append(Unit(name, node.lineno, node.lineno, "class", show="class"))
            for base in node.bases:
                self.add(name, base, f"base {mark(base)}", f"base {_src(base)}")
        else:
            header = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
            self.units.append(Unit(name, node.lineno, node.lineno, header, show=header))
            self.order(name, node.args.posonlyargs + node.args.args)
            if signature := _signature(name, node):
                self.signatures.append(signature)
            for kind, arg, default in _params(node):
                # Type annotations are left out on purpose: typing clean-ups
                # rarely change what a function does.
                key = f"{kind} {arg.arg}"
                show = f"{PARAM_LABEL.get(kind, kind)} {arg.arg}"
                if default is not None:
                    key += f"={mark(default)}"
                    show += f"={_src(default)}"
                self.add(name, arg, key, show, default or arg, _refs(default))
        outer = self.guards, self.handlers, self.exits, self.suppressing
        self.guards, self.handlers, self.exits, self.suppressing = (), (), (), ()  # stop at a def
        self.body(node.body, name)
        self.guards, self.handlers, self.exits, self.suppressing = outer

    def order(self, scope: str, positional: list[ast.arg]) -> None:
        """Positional parameters keep their order. Counted only when a citation
        covers both, and unaffected by parameters added elsewhere."""
        names = [a for a in positional if a.arg not in ("self", "cls")]
        for i, first in enumerate(names[:12]):
            for second in names[i + 1 : 12]:
                key = f"order {first.arg} {second.arg}"
                show = f"{first.arg} comes before {second.arg}"
                end = second.end_lineno or second.lineno
                unit = Unit(scope, first.lineno, end, key, show=show, whole=True)
                self.units.append(unit)


@bounded()
def parse(source: str) -> Parsed | None:
    """Parse Python source; None if it is not valid Python (or too big to parse safely)."""
    if too_big_for_this_python(source):
        return None
    try:
        tree = parse_tree(source)
        collector = _Collector()
        collector.body(tree.body, MODULE)
    except (SyntaxError, ValueError, RecursionError):
        return None
    parsed = Parsed(collector.units, collector.scopes, bases=collector.bases)
    parsed.shadowed = collector.shadowed
    parsed.layout = collector.layout
    parsed.signatures = collector.signatures
    parsed.readable = {u.key: u.show for u in collector.units} | collector.readable
    parsed.readable |= {sig.key: sig.show for sig in collector.signatures}
    classes = {u.scope for u in collector.units if u.key == "class"}
    for unit in collector.units:
        name = unit.key.split(" = ", 1)[0]
        if " = " not in unit.key or not is_constant_name(name):
            continue
        if unit.scope == MODULE:
            parsed.constants[name] = unit.key
        elif unit.scope in classes:
            parsed.class_constants[unit.scope, name] = unit.key
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "*":
                    parsed.star_imports.append((node.level, node.module or ""))
                local = alias.asname or alias.name
                parsed.imports[local] = (node.level, node.module or "", alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                parsed.imports[alias.asname or alias.name] = (0, alias.name, "")
    return parsed


def import_target(tree, from_path: str, level: int, dotted: str) -> str | None:
    """The repository file behind `from <dotted> import ...`, if it is ours."""
    if from_path.endswith(TS_JS):
        return _typescript_target(tree, from_path, dotted)
    tail = dotted.split(".") if dotted else []
    if level:
        base = from_path.split("/")[:-1]
        roots = [base[: len(base) - (level - 1)]]
    else:
        folders = from_path.split("/")[:-1]  # a project may live in a subfolder
        roots = [[], ["src"]] + [folders[:i] for i in range(len(folders), 0, -1)]
    for root in roots:
        stem = "/".join(root + tail)
        for candidate in (f"{stem}.py", f"{stem}/__init__.py" if stem else "__init__.py"):
            if tree.read(candidate) is not None:
                return candidate
    return None


def _typescript_target(tree, from_path: str, specifier: str) -> str | None:
    """The file behind `import ... from "./x"` or `require("./x")`. Package imports are not
    followed. TypeScript files are tried first, then JavaScript ones, so a `.js` specifier
    that stands for a `.ts` file (ESM-style TypeScript) still finds the `.ts` file."""
    if not specifier.startswith("."):
        return None
    base = posixpath.normpath(posixpath.join(posixpath.dirname(from_path), specifier))
    written = base
    if base.endswith(JAVASCRIPT):  # ESM-style TypeScript
        base = base.rsplit(".", 1)[0]
    candidates = [base] if base.endswith(TYPESCRIPT) else []
    candidates += [f"{base}{suffix}" for suffix in TYPESCRIPT]
    candidates += [posixpath.join(base, "index.ts"), posixpath.join(base, "index.tsx")]
    found = next((c for c in candidates if tree.read(c) is not None), None)
    if found is not None:
        return found
    candidates = [written] if written.endswith(JAVASCRIPT) else []
    candidates += [f"{base}{suffix}" for suffix in JAVASCRIPT]
    candidates += [posixpath.join(base, f"index{suffix}") for suffix in JAVASCRIPT]
    return next((c for c in candidates if tree.read(c) is not None), None)


def find_constant(tree, path: str, parsed: Parsed, name: str, scope: str = MODULE, hops=3):
    """Where a constant read from `scope` is defined: (path, fact key), or None."""
    if path.endswith(GO):
        from . import golang

        return golang.find_constant(tree, path, parsed, name, scope, hops)
    if "." in name:
        return _find_attribute(tree, path, parsed, name, scope, hops)
    if name in parsed.constants:
        return path, parsed.constants[name]
    if name in parsed.imports and hops:
        level, dotted, original = parsed.imports[name]
        target = import_target(tree, path, level, dotted)
        other = None if target is None else _parse_at(tree, target)
        if target is not None and other is not None:
            return find_constant(tree, target, other, original, hops=hops - 1)
    found = _class_constant(tree, path, parsed, scope, name, hops)  # a default in a class body
    if found is None and hops:
        for level, dotted in parsed.star_imports:
            target = import_target(tree, path, level, dotted)
            other = None if target is None or target == path else _parse_at(tree, target)
            found = None
            if target is not None and other is not None:
                found = find_constant(tree, target, other, name, hops=hops - 1)
            if found is not None:
                break
    return found


def _parse_at(tree, path: str) -> Parsed | None:
    source = tree.read(path)
    return None if source is None else parse_file(path, source)


def _class_constant(tree, path: str, parsed: Parsed, scope: str, name: str, hops: int = 3):
    """Look outwards from `scope` for a class that defines `name`, or inherits it."""
    while scope:
        found = _inherited(tree, path, parsed, scope, name, hops)
        if found is not None:
            return found
        scope = scope.rpartition(".")[0]
    return None


def _inherited(tree, path: str, parsed: Parsed, cls: str, name: str, hops: int, seen=()):
    if (cls, name) in parsed.class_constants:
        return path, parsed.class_constants[cls, name]
    if not hops or cls in seen:
        return None
    for base in parsed.bases.get(cls, []):
        head, _, rest = base.partition(".")
        if not rest and base in parsed.scopes:  # a class in the same file
            found = _inherited(tree, path, parsed, base, name, hops - 1, seen + (cls,))
        elif head in parsed.imports:  # `from m import Base`, `import m` or `from p import m`
            level, dotted, original = parsed.imports[head]
            if rest:  # m.Base
                module, wanted = (f"{dotted}.{original}" if original else dotted).strip("."), rest
            else:
                module, wanted = dotted, original
            target = import_target(tree, path, level, module)
            other = None if target is None or target == path else _parse_at(tree, target)
            if other is None or not wanted:
                continue
            found = _inherited(tree, target or path, other, wanted, name, hops - 1, seen + (cls,))
        else:
            continue
        if found is not None:
            return found
    return None


def _find_attribute(tree, path: str, parsed: Parsed, name: str, scope: str, hops: int):
    """`self.NAME`, `Class.NAME` or `module.NAME`."""
    owner, _, attr = name.rpartition(".")
    if owner == "self":
        return _class_constant(tree, path, parsed, scope, attr, hops)
    found = _inherited(tree, path, parsed, owner, attr, hops) if owner in parsed.scopes else None
    if found is not None:
        return found
    if owner not in parsed.imports or not hops:
        return None
    level, dotted, original = parsed.imports[owner]
    if original not in ("", "*"):  # `from pkg import module`, or an imported class
        inside = import_target(tree, path, level, f"{dotted}.{original}".strip("."))
        if inside is None:
            target = import_target(tree, path, level, dotted)
            other = None if target is None else _parse_at(tree, target)
            if other is None or (original, attr) not in other.class_constants:
                return None
            return target, other.class_constants[original, attr]
    else:
        inside = import_target(tree, path, level, dotted)
    if inside is None:
        return None
    other = _parse_at(tree, inside)
    return None if other is None else find_constant(tree, inside, other, attr, hops=hops - 1)


# Go facts about a declaration: package, import, receiver, type parameters, result, a named
# type, an embedded type. None of these is a key that Python or TypeScript writes.
GO_DECLARATIONS = ("package ", "import ", "recv ", "tparams ", "result ", "typedef ", "embed ")


def _defines(key: str) -> bool:
    """Facts about a definition itself, as opposed to statements that run."""
    return key in ("def", "async def", "class", "interface", "enum", "struct") or key.startswith(
        ("param ", "posonly ", "kwonly ", "vararg ", "kwarg ", DECLARED, "@", "base ")
        + GO_DECLARATIONS
    )


def squash(text: str) -> str:
    """Whitespace-insensitive form used by the plain-text fallback."""
    return "\n".join(" ".join(line.split()) for line in split_lines(text) if line.strip())


def _check_types(data: dict) -> None:
    """Memory files can come from anyone's repository, so check what is in them."""

    def strings(value, length: int) -> bool:
        return (
            isinstance(value, (list, tuple))
            and len(value) == length
            and all(isinstance(v, str) for v in value)
        )

    for name in (
        "path",
        "symbol",
        "text",
        "file_hash",
        "symbol_text_hash",
        "symbol_ast_hash",
        "symbol_hash",  # the names an early version gave these two; still accepted
        "ast_hash",
        "shape",
        "sshape",
        "python",
        "tkind",
        "tcontext",
    ):
        if name in data and not isinstance(data[name], str):
            raise ValueError(f"{name} is not text")
    for name in ("start", "end", "caution_level", "detector"):
        if name in data and type(data[name]) is not int:
            raise ValueError(f"{name} is not a number")
    for name in ("path", "symbol"):  # shown on their own lines in the output
        if not data.get(name, "").isprintable():
            raise ValueError(f"{name} contains control characters")
    for name, length in (("facts", 2), ("deps", 2), ("reads", 3), ("tfacts", 2), ("signatures", 2)):
        if not all(strings(item, length) for item in data.get(name, [])):
            raise ValueError(f"{name} is malformed")
    if not all(p.isprintable() for p, _ in data.get("deps", [])):
        raise ValueError("a path contains control characters")
    for name in ("guards", "exits", "layout"):
        for scope, key, items in data.get(name, []):
            if not (strings([scope, key], 2) and strings(items, len(items))):
                raise ValueError(f"{name} is malformed")
    readable = data.get("readable", {})
    if not isinstance(readable, dict) or not strings(list(readable.values()), len(readable)):
        raise ValueError("readable is malformed")


@dataclass
class Anchor:
    """Everything recorded about one citation at the moment it was made."""

    path: str
    start: int
    end: int
    text: str  # the cited lines, verbatim
    symbol: str = MODULE  # innermost function/class containing the citation
    facts: list[tuple[str, str]] = field(default_factory=list)  # (scope, key)
    file_hash: str = ""
    symbol_text_hash: str = ""
    symbol_ast_hash: str = ""
    deps: list[tuple[str, str]] = field(default_factory=list)  # (path, key) elsewhere
    reads: list[tuple[str, str, str]] = field(default_factory=list)  # (name, scope, key)
    guards: list[tuple[str, str, list[str]]] = field(default_factory=list)
    exits: list[tuple[str, str, list[str]]] = field(default_factory=list)  # for cautions
    layout: list[tuple[str, str, list[str]]] = field(default_factory=list)  # for cautions
    # (scope, key) of each whole parameter list that the citation showed; see Signature. A
    # field of its own, not part of `facts`, so an older Cogni ignores it instead of
    # reading a fact it cannot find as a change. Empty in anchors written before it existed.
    signatures: list[tuple[str, str]] = field(default_factory=list)
    caution_level: int = 0  # 0: written before `layout` and the "~" exits existed
    detector: int = 0  # DETECTOR_LEVEL that wrote the keys in `facts` and `guards`; 0 before 4
    shape: str = ""  # hashes of the enclosing code, used to recognise a move
    # Hashes of what is inside `symbol` itself, with names taken relative to it, so that the
    # symbol can be recognised under another name. Empty in anchors written before renames
    # were followed; those are still followed when the syntax tree is exactly the same.
    sshape: str = ""
    readable: dict[str, str] = field(default_factory=dict)  # for messages only
    python: str = ""  # "3.14": the Python that read this file when it was cited
    # Files that are neither Python nor TypeScript (see textfacts.py), and JavaScript that
    # was saved before Cogni parsed it or that it could not parse. Anchors written before
    # these existed have tkind "" and are checked as they always were.
    tkind: str = ""  # "yaml", "json", "toml", "ini" (key paths) or "text"
    tfacts: list[tuple[str, str]] = field(default_factory=list)  # (key path, value)
    tcontext: str = ""  # hash of the line before the cited block; "" if there was none

    def describe(self, key: str) -> str:
        return self.readable.get(key, key)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Anchor:
        # Ignore fields added by newer versions instead of dropping the memory.
        data = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        _check_types(data)
        data["facts"] = [tuple(f) for f in data.get("facts", [])]
        data["deps"] = [tuple(d) for d in data.get("deps", [])]
        data["tfacts"] = [tuple(f) for f in data.get("tfacts", [])]
        data["signatures"] = [tuple(f) for f in data.get("signatures", [])]
        data["reads"] = [tuple(r) for r in data.get("reads", [])]
        data["guards"] = [(s, k, list(g)) for s, k, g in data.get("guards", [])]
        data["exits"] = [(s, k, list(g)) for s, k, g in data.get("exits", [])]
        data["layout"] = [(s, k, list(g)) for s, k, g in data.get("layout", [])]
        return cls(**data)


def key_before_v5(key: str) -> str:
    """The key an anchor written before DETECTOR_LEVEL 5 would have for this fact.

    A raise that a surrounding `except` or `with suppress` may swallow was recorded as
    `caught by X` alone; it is now `<the raise> caught by X`, so that a different exception
    or message is noticed."""
    if key.startswith("#") and " caught by " in key:
        return key.partition(" ")[2]
    return key


def old_key(key: str) -> str:
    """The key an anchor written before DETECTOR_LEVEL 4 would have for this fact."""
    key = key_before_v5(key)
    head, _, rest = key.partition(" ")
    if head in ("kwonly", "posonly"):
        return f"param {rest}"
    if head == "async" and rest.startswith(("for ", "with ")):
        return rest
    return key


def as_written_before_v5(parsed: Parsed) -> Parsed:
    """The same syntax tree, with a swallowed `raise` described as before DETECTOR_LEVEL 5."""

    def old(unit: Unit) -> Unit:
        return replace(
            unit, key=key_before_v5(unit.key), guards=tuple(key_before_v5(g) for g in unit.guards)
        )

    return replace(parsed, units=[old(u) for u in parsed.units])


def as_written_before_v4(parsed: Parsed) -> Parsed:
    """The same syntax tree, described the way Cogni did before DETECTOR_LEVEL 4.

    Parameters of every kind are `param`, `async for` and `async with` are `for` and
    `with`, and a def that a later def replaces still counts. An anchor from an older
    Cogni is compared against this, so reading it with a newer Cogni flags nothing new.
    (Such an anchor also predates DETECTOR_LEVEL 5, so that is undone as well.)"""

    def old(unit: Unit) -> Unit:
        return replace(unit, key=old_key(unit.key), guards=tuple(old_key(g) for g in unit.guards))

    units = sorted([*parsed.units, *parsed.shadowed], key=lambda u: u.start)
    return replace(parsed, units=[old(u) for u in units], shadowed=[])


def parse_as_written(path: str, source: str, level: int) -> Parsed | None:
    """The file's facts, in the vocabulary of an anchor written at DETECTOR_LEVEL `level`."""
    parsed = parse_file(path, source)
    if parsed is None or level >= 5:  # levels 5 and 6 describe Python and TypeScript alike
        return parsed
    if path.endswith(PYTHON):
        return as_written_before_v5(parsed) if level == 4 else as_written_before_v4(parsed)
    if path.endswith(TYPESCRIPT):
        from . import typescript

        return typescript.parse(source, path.endswith(".tsx"), before_v5=True)
    return parsed


def innermost_symbol(parsed: Parsed, start: int, end: int) -> str:
    holding = [(b - a, name) for name, (a, b) in parsed.scopes.items() if a <= start and end <= b]
    return min(holding)[1] if holding else MODULE


def symbol_text(source: str, parsed: Parsed, symbol: str) -> str | None:
    if symbol == MODULE:
        return source
    if symbol not in parsed.scopes:
        return None
    a, b = parsed.scopes[symbol]
    return "\n".join(split_lines(source)[a - 1 : b])


def symbol_ast_form(parsed: Parsed, symbol: str) -> str:
    prefix = f"{symbol}." if symbol else ""
    return "\n".join(
        f"{u.scope}|{u.key}"
        for u in parsed.units
        if not u.key.startswith(DECLARED)
        and (not symbol or u.scope == symbol or u.scope.startswith(prefix))
    )


def shape_of(parsed: Parsed, symbol: str) -> set[str]:
    """A fingerprint of everything inside one top-level function or class."""
    prefix = f"{symbol}."
    return {
        digest(f"{u.scope}|{u.key}")[:8]
        for u in parsed.units
        if not u.key.startswith(DECLARED) and (u.scope == symbol or u.scope.startswith(prefix))
    }


def symbol_shape(parsed: Parsed, symbol: str) -> set[str]:
    """A fingerprint of one function or class that does not depend on what it is called.

    Every fact inside it is hashed with its scope written relative to `symbol`, so the same
    code under another name has the same fingerprint (`shape_of` includes the names)."""
    prefix = f"{symbol}."
    return {
        digest(f"{u.scope[len(symbol) :]}|{u.key}")[:8]
        for u in parsed.units
        if not u.key.startswith(DECLARED) and (u.scope == symbol or u.scope.startswith(prefix))
    }


PARAM_KINDS = ("param", "posonly", "kwonly", "vararg", "kwarg")
PARAM_LABEL = {"posonly": "positional-only param", "kwonly": "keyword-only param"}


def param_name(key: str) -> str | None:
    words = key.split("=", 1)[0].split()
    return words[1] if len(words) == 2 and words[0] in PARAM_KINDS else None


def capture(
    path: str,
    source: str,
    start: int,
    end: int,
    tree=None,
    only: tuple[str, str] | None = None,
    level: int = DETECTOR_LEVEL,
) -> Anchor:
    """Build an anchor for lines start..end (1-based, inclusive) of a file.

    With `tree` given, constants that the cited code reads are recorded too,
    even when they are defined on another line or in another file. With `only`
    set to (function, parameter), neighbours on the same line are not watched.
    With `level` below DETECTOR_LEVEL the facts are described the way that older Cogni did,
    which is how a memory written then can be compared with the code as it is now.
    """
    lines = split_lines(source)
    if not 1 <= start <= end <= len(lines):
        raise ValueError(f"{path} has {len(lines)} lines; cannot cite {start}-{end}")
    if not "".join(lines[start - 1 : end]).strip():
        raise ValueError(f"{path}:{start}-{end} is blank; cite the lines that hold the fact")
    anchor = Anchor(path, start, end, "\n".join(lines[start - 1 : end]), file_hash=digest(source))
    parsed = parse_as_written(path, source, level)
    if parsed is None:
        if not path.endswith(PYTHON + TYPESCRIPT):
            from . import textfacts  # other files: key paths, or text with its context

            textfacts.annotate(anchor, source)
        return anchor
    if path.endswith(PYTHON):
        anchor.python = python_label()
    anchor.symbol = innermost_symbol(parsed, start, end)
    cited = [
        u
        for u in parsed.units
        if (start <= u.start and u.end <= end if u.whole else u.start <= end and u.end >= start)
    ]
    if only:
        cited = [u for u in cited if u.scope == only[0] and param_name(u.key) == only[1]]
    # A fact that occurs twice in a scope is recorded twice, so that deleting one
    # copy is noticed even though the other still exists.
    wanted = {(u.scope, u.key) for u in cited}
    anchor.facts = sorted((u.scope, u.key) for u in parsed.units if (u.scope, u.key) in wanted)
    if not only and level >= DETECTOR_LEVEL:  # a one-parameter citation is about that parameter
        anchor.signatures = sorted(
            (g.scope, g.key)
            for g in parsed.signatures
            if g.top <= start <= g.first and g.last <= end <= g.header_end
        )
    # Remember what each cited statement runs under, including "nothing": putting
    # it behind a new condition changes when it happens.
    # (A definition made under `if PY2:` says nothing new about its parameters.)
    guarded = sorted(
        {
            (u.scope, u.key, u.guards)
            for u in cited
            if not u.whole and (u.guards or not _defines(u.key))
        }
    )
    anchor.guards = [(s, k, list(g)) for s, k, g in guarded]
    exits = sorted(
        {(u.scope, u.key, u.exits) for u in cited if not u.whole and not _defines(u.key)}
    )
    anchor.exits = [(s, k, list(e)) for s, k, e in exits]
    anchor.caution_level = CAUTION_LEVEL
    anchor.detector = min(level, DETECTOR_LEVEL)
    anchor.layout = _layout_of(parsed, {u.scope for u in cited})
    if anchor.symbol:
        anchor.shape = " ".join(sorted(shape_of(parsed, anchor.symbol.split(".")[0]))[:SHAPE_LIMIT])
        anchor.sshape = " ".join(sorted(symbol_shape(parsed, anchor.symbol))[:SHAPE_LIMIT])
    readable = dict(parsed.readable)
    # Constants read by the cited code, or by the conditions it runs under.
    conditions = {(u.scope, g.removeprefix("else of ")) for u in cited for g in u.guards}
    around = [u for u in parsed.units if (u.scope, u.key) in conditions]
    wanted_reads = [(name, u.scope) for u in cited + around for name in u.refs]
    deps: set[tuple[str, str]] = set()
    reads: set[tuple[str, str, str]] = set()
    seen: set[tuple[str, str]] = set()
    while wanted_reads:
        name, scope = wanted_reads.pop()
        if (name, scope) in seen or len(seen) > 200:
            continue
        seen.add((name, scope))
        if tree is not None:
            found = find_constant(tree, path, parsed, name, scope)
        else:
            found = (path, parsed.constants[name]) if name in parsed.constants else None
        if found is None:
            continue
        where, key = found
        other = parsed if where == path else _parse_at(tree, where)
        if where == path:
            # A constant built from other constants depends on those too.
            wanted_reads += [(n, u.scope) for u in parsed.units if u.key == key for n in u.refs]
        reads.add((name, scope, key))
        if not (where == path and any(k == key for _, k in anchor.facts)):
            deps.add(found)
            if other is not None:
                readable[key] = other.readable.get(key, key)
    anchor.deps, anchor.reads = sorted(deps), sorted(reads)
    used = {k for _, k in anchor.facts} | {k for _, k in anchor.deps}
    used |= {k for _, k in anchor.signatures}
    used |= {g.removeprefix("else of ") for _, _, guards in anchor.guards for g in guards}
    used |= {e for _, _, checks in anchor.exits for e in checks}
    used |= {i.split("\t", 1)[1] for _, _, items in anchor.layout for i in items}
    anchor.readable = {k: readable[k] for k in sorted(used) if readable.get(k, k) != k}
    anchor.symbol_text_hash = digest(symbol_text(source, parsed, anchor.symbol) or "")
    anchor.symbol_ast_hash = digest(symbol_ast_form(parsed, anchor.symbol))
    return anchor


def _layout_of(parsed: Parsed, scopes: set[str]) -> list[tuple[str, str, list[str]]]:
    """Decorators, base classes and class options of the cited code and what encloses it."""
    wanted = set()
    for scope in scopes:
        parts = scope.split(".") if scope else []
        wanted |= {".".join(parts[:i]) for i in range(1, len(parts) + 1)}
    found = []
    for (scope, kind), definitions in sorted(parsed.layout.items()):
        if (
            scope in wanted
            and len(definitions) == 1
            and (definitions[0] or kind in ("keywords", "implements"))
        ):
            found.append((scope, kind, list(definitions[0])))
    return found


def symbol_range(source: str, symbol: str) -> tuple[int, int]:
    parsed = parse(source)
    if parsed is None or symbol not in parsed.scopes:
        known = ", ".join(sorted(parsed.scopes)[:20]) if parsed else "(file does not parse)"
        raise ValueError(f"no function or class named {symbol!r}; found: {known}")
    return parsed.scopes[symbol]
