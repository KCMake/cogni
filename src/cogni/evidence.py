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
import functools
import hashlib
import warnings
from dataclasses import asdict, dataclass, field

MODULE = ""  # scope name for code that is not inside any function or class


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
    key: str  # normalised source, independent of formatting and comments
    refs: tuple[str, ...] = ()  # CONSTANT_STYLE names this piece reads
    guards: tuple[str, ...] = ()  # `if` / `except` conditions it runs under


@dataclass
class Parsed:
    units: list[Unit]
    scopes: dict[str, tuple[int, int]]  # name -> (first line, last line)
    constants: dict[str, str] = field(default_factory=dict)  # NAME -> its fact key
    imports: dict[str, tuple[int, str, str]] = field(default_factory=dict)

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


def is_constant_name(name: str) -> bool:
    return len(name) > 1 and name.lstrip("_").isupper()


def _refs(*nodes: ast.AST | None) -> tuple[str, ...]:
    names = {
        n.id
        for node in nodes
        if node is not None
        for n in ast.walk(node)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and is_constant_name(n.id)
    }
    return tuple(sorted(names))


def _params(fn: ast.FunctionDef | ast.AsyncFunctionDef):
    """Yield (kind, arg, default) for every parameter."""
    a = fn.args
    positional = a.posonlyargs + a.args
    defaults = [None] * (len(positional) - len(a.defaults)) + list(a.defaults)
    for arg, default in zip(positional, defaults):
        yield "param", arg, default
    if a.vararg:
        yield "vararg", a.vararg, None
    for arg, default in zip(a.kwonlyargs, a.kw_defaults):
        yield "param", arg, default
    if a.kwarg:
        yield "kwarg", a.kwarg, None


class _Collector:
    def __init__(self) -> None:
        self.units: list[Unit] = []
        self.scopes: dict[str, tuple[int, int]] = {}
        self.guards: tuple[str, ...] = ()

    def guarded(self, guard: str, statements: list[ast.stmt], scope: str) -> None:
        outer = self.guards
        self.guards = outer + (guard,)
        self.body(statements, scope)
        self.guards = outer

    def add(self, scope: str, node, key: str, end_node=None, refs=()) -> None:
        end = getattr(end_node or node, "end_lineno", None) or node.lineno
        self.units.append(Unit(scope, node.lineno, end, key, refs, self.guards))

    def body(self, statements: list[ast.stmt], scope: str) -> None:
        for node in statements:
            self.statement(node, scope)

    def statement(self, node: ast.stmt, scope: str) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            self.definition(node, scope)
        elif isinstance(node, (ast.If, ast.While)):
            word = "if" if isinstance(node, ast.If) else "while"
            test = _src(node.test)
            self.add(scope, node, f"{word} {test}", node.test, _refs(node.test))
            self.guarded(f"{word} {test}", node.body, scope)
            self.guarded(f"else of {word} {test}", node.orelse, scope)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            key = f"for {_src(node.target)} in {_src(node.iter)}"
            self.add(scope, node, key, node.iter, _refs(node.iter))
            self.body(node.body, scope)
            self.body(node.orelse, scope)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                self.add(scope, node, f"with {_src(item.context_expr)}", item.context_expr)
            self.body(node.body, scope)
        elif isinstance(node, ast.Try) or type(node).__name__ == "TryStar":
            self.body(node.body, scope)
            for handler in node.handlers:
                self.add(scope, handler, f"except {_src(handler.type)}", handler.type or handler)
                self.guarded(f"except {_src(handler.type)}", handler.body, scope)
            self.body(node.orelse, scope)
            self.body(node.finalbody, scope)
        elif isinstance(node, ast.Match):
            self.add(scope, node, f"match {_src(node.subject)}", node.subject)
            for case in node.cases:
                self.body(case.body, scope)
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            # Same rule as parameters: adding a type hint is not a change.
            key = f"{_src(node.target)} = {_src(node.value)}"
            self.add(scope, node, key, refs=_refs(node.value))
        elif not _is_docstring(node):
            self.add(scope, node, _src(node), refs=_refs(node))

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
            self.add(name, deco, f"@{_src(deco)}")
        if isinstance(node, ast.ClassDef):
            self.units.append(Unit(name, node.lineno, node.lineno, "class"))
            for base in node.bases:
                self.add(name, base, f"base {_src(base)}")
        else:
            self.units.append(Unit(name, node.lineno, node.lineno, "def"))
            for kind, arg, default in _params(node):
                # Type annotations are left out on purpose: typing clean-ups
                # rarely change what a function does.
                key = f"{kind} {arg.arg}"
                if default is not None:
                    key += f"={_src(default)}"
                self.add(name, arg, key, default or arg, _refs(default))
        outer, self.guards = self.guards, ()  # conditions do not cross into a def
        self.body(node.body, name)
        self.guards = outer


@functools.lru_cache(maxsize=4096)
def parse(source: str) -> Parsed | None:
    """Parse Python source; None if it is not valid Python."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source.removeprefix("\ufeff"))
        collector = _Collector()
        collector.body(tree.body, MODULE)
    except (SyntaxError, ValueError, RecursionError):
        return None
    parsed = Parsed(collector.units, collector.scopes)
    for unit in collector.units:
        name = unit.key.split(" = ", 1)[0]
        if unit.scope == MODULE and " = " in unit.key and is_constant_name(name):
            parsed.constants[name] = unit.key
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                local = alias.asname or alias.name
                parsed.imports[local] = (node.level, node.module or "", alias.name)
    return parsed


def import_target(tree, from_path: str, level: int, dotted: str) -> str | None:
    """The repository file behind `from <dotted> import ...`, if it is ours."""
    tail = dotted.split(".") if dotted else []
    if level:
        base = from_path.split("/")[:-1]
        roots = [base[: len(base) - (level - 1)]]
    else:
        roots = [[], ["src"]]
    for root in roots:
        stem = "/".join(root + tail)
        for candidate in (f"{stem}.py", f"{stem}/__init__.py" if stem else "__init__.py"):
            if tree.read(candidate) is not None:
                return candidate
    return None


def find_constant(tree, path: str, parsed: Parsed, name: str, hops: int = 3):
    """Where a constant is defined: (path, fact key), following imports."""
    if name in parsed.constants:
        return path, parsed.constants[name]
    if name not in parsed.imports or not hops:
        return None
    level, dotted, original = parsed.imports[name]
    target = import_target(tree, path, level, dotted)
    source = None if target is None else tree.read(target)
    other = None if source is None else parse(source)
    return None if other is None else find_constant(tree, target, other, original, hops - 1)


def squash(text: str) -> str:
    """Whitespace-insensitive form used by the plain-text fallback."""
    return "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())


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
    guards: list[tuple[str, str, list[str]]] = field(default_factory=list)
    shape: str = ""  # hashes of the enclosing code, used to recognise a move

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Anchor":
        data = dict(data)
        data["facts"] = [tuple(f) for f in data.get("facts", [])]
        data["deps"] = [tuple(d) for d in data.get("deps", [])]
        data["guards"] = [(s, k, list(g)) for s, k, g in data.get("guards", [])]
        return cls(**data)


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
        if not symbol or u.scope == symbol or u.scope.startswith(prefix)
    )


def shape_of(parsed: Parsed, symbol: str) -> set[str]:
    """A fingerprint of everything inside one top-level function or class."""
    prefix = f"{symbol}."
    return {
        digest(f"{u.scope}|{u.key}")[:8]
        for u in parsed.units
        if u.scope == symbol or u.scope.startswith(prefix)
    }


def capture(path: str, source: str, start: int, end: int, tree=None) -> Anchor:
    """Build an anchor for lines start..end (1-based, inclusive) of a file.

    With `tree` given, constants that the cited code reads are recorded too,
    even when they are defined on another line or in another file.
    """
    lines = split_lines(source)
    if not 1 <= start <= end <= len(lines):
        raise ValueError(f"{path} has {len(lines)} lines; cannot cite {start}-{end}")
    if not "".join(lines[start - 1 : end]).strip():
        raise ValueError(f"{path}:{start}-{end} is blank; cite the lines that hold the fact")
    anchor = Anchor(path, start, end, "\n".join(lines[start - 1 : end]), file_hash=digest(source))
    parsed = parse(source) if path.endswith((".py", ".pyi")) else None
    if parsed is None:
        return anchor
    anchor.symbol = innermost_symbol(parsed, start, end)
    cited = [u for u in parsed.units if u.start <= end and u.end >= start]
    # A fact that occurs twice in a scope is recorded twice, so that deleting one
    # copy is noticed even though the other still exists.
    wanted = {(u.scope, u.key) for u in cited}
    anchor.facts = sorted(
        (u.scope, u.key) for u in parsed.units if (u.scope, u.key) in wanted
    )
    # Remember the conditions around cited statements, unless the condition itself
    # was cited (then it is already a fact).
    anchor.guards = sorted(
        {(u.scope, u.key, u.guards) for u in cited if u.guards}
    )
    anchor.guards = [(s, k, list(g)) for s, k, g in anchor.guards]
    if anchor.symbol:
        anchor.shape = " ".join(sorted(shape_of(parsed, anchor.symbol.split(".")[0]))[:300])
    deps = set()
    for name in {r for u in cited for r in u.refs}:
        if tree is not None:
            found = find_constant(tree, path, parsed, name)
        else:
            found = (path, parsed.constants[name]) if name in parsed.constants else None
        if found and not (found[0] == path and (MODULE, found[1]) in anchor.facts):
            deps.add(found)
    anchor.deps = sorted(deps)
    anchor.symbol_text_hash = digest(symbol_text(source, parsed, anchor.symbol) or "")
    anchor.symbol_ast_hash = digest(symbol_ast_form(parsed, anchor.symbol))
    return anchor


def symbol_range(source: str, symbol: str) -> tuple[int, int]:
    parsed = parse(source)
    if parsed is None or symbol not in parsed.scopes:
        known = ", ".join(sorted(parsed.scopes)[:20]) if parsed else "(file does not parse)"
        raise ValueError(f"no function or class named {symbol!r}; found: {known}")
    return parsed.scopes[symbol]
