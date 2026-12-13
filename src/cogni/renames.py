"""Following code that was renamed, or moved with a rename.

A memory cites `Client.send`. Later `send` is called `dispatch` and does the same. Nothing the
memory says has stopped being true, but its facts are filed under the scope `Client.send`, so
without this module they are "gone".

What is done, in order of how much has to hold:

1. Find the scope that the cited code was in (`Client.send`, or `Client` when the class was
   renamed) and see that it is no longer in the file.
2. Look for a scope in the same file (or in the file git says this one was renamed to) that has
   the same shape: the same facts inside, with names taken relative to the symbol. Two grades:
   `exact` (the syntax tree of the cited symbol is identical, apart from its name) and `fuzzy`
   (most facts of the old symbol are in the new one, and not much else; needs the fingerprint
   that anchors written by this version keep).
3. Accept the match only when it is the only one, with the same parent (a method stays in its
   class; a class renamed as a whole is the exception that takes its methods along). Several
   equal copies, a name that was already there when the memory was written (the old
   fingerprint of the surrounding class knows), a symbol that became private, and a memory that
   cites nothing but the definition line (it is about the name) are not followed.
4. Re-read the cited facts against the match. All present: MOVED, with the new name. Some
   different: the memory stays OUTDATED, and the message says where the code went.

Also here: a constant renamed inside a class or object (same value, a name that shares a word
with the old one, nothing else new in that scope), a cited module constant that moved to
another module and is imported back, and a file that git moved.

Everything is conservative on purpose: an answer of OUTDATED costs a re-read, a wrong MOVED
means trusting a note about code that is not there.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, replace

from .evidence import (
    DECLARED,
    MODULE,
    SHAPE_LIMIT,
    Anchor,
    Parsed,
    Unit,
    digest,
    find_constant,
    parse_file,
)

# Thresholds were chosen on the development projects only (click, requests, jinja; hono, zod,
# tRPC) and are described in docs/BENCHMARK.md.
MIN_EXACT = 3  # facts inside a symbol before an identical syntax tree means anything
MIN_FUZZY = 6  # facts in the old symbol before a partial match means anything
FUZZY_RECALL = 0.75  # share of the old symbol's facts that must be in the new one
FUZZY_PRECISION = 0.6  # share of the new symbol's facts that must be in the old one
EXISTED = 0.8  # share of a candidate already in the old fingerprint: it was there before
CLASS_RESEMBLANCE = 0.5  # a renamed class must still look like the old class

# ("scope", old, new): a function, class or object was renamed; everything inside follows.
# ("name", old, new): an assignment in a class or object has another name.
Rename = tuple[str, str, str]

HOW_RENAME, HOW_IMPORT, HOW_FILE = "rename", "import", "git"


@dataclass
class Followed:
    """Where the cited code is now, found by something other than an unchanged name."""

    path: str
    lines: tuple[int, int] | None
    how: str
    renames: tuple[Rename, ...] = ()
    lost: tuple[tuple[str, str], ...] = ()  # set when the match exists but its facts differ


def tidy(renames: tuple[Rename, ...]) -> str:
    """For messages: `Client.send -> Client.dispatch`."""
    return ", ".join(f"{old} -> {new}" for _, old, new in renames)


# --- Writing an anchor in terms of the new names -----------------------------------------------


def _scope(scope: str, renames: tuple[Rename, ...]) -> str:
    for kind, old, new in renames:
        if kind == "scope" and (scope == old or scope.startswith(old + ".")):
            return new + scope[len(old) :]
    return scope


def _key(scope: str, key: str, renames: tuple[Rename, ...]) -> str:
    for kind, old, new in renames:
        if kind == "name":
            head, sep, rest = key.partition(" = ")
            if sep and head == old:
                return f"{new} = {rest}"
            if key in (f"{DECLARED}{old}", f"let {old}"):
                return key.replace(old, new, 1)
        elif scope == old and key == f"{DECLARED}{old.rpartition('.')[2]}":
            # TypeScript `const config = {...}` keeps `const config` inside the object's scope
            return f"{DECLARED}{new.rpartition('.')[2]}"
    return key


def renamed_anchor(anchor: Anchor, renames: tuple[Rename, ...]) -> Anchor:
    """The same anchor, with its facts filed under the names the code has now."""
    if not renames:
        return anchor

    def fact(scope: str, key: str) -> tuple[str, str]:
        return _scope(scope, renames), _key(scope, key, renames)

    readable = dict(anchor.readable)
    for scope, key in anchor.facts:
        now = _key(scope, key, renames)
        if now != key:
            readable[now] = anchor.describe(key).replace(
                key.split(" = ")[0], now.split(" = ")[0], 1
            )
    return replace(
        anchor,
        symbol=_scope(anchor.symbol, renames),
        facts=[fact(s, k) for s, k in anchor.facts],
        guards=[(_scope(s, renames), k, list(g)) for s, k, g in anchor.guards],
        exits=[(_scope(s, renames), k, list(e)) for s, k, e in anchor.exits],
        layout=[(_scope(s, renames), k, list(i)) for s, k, i in anchor.layout],
        reads=[(n, _scope(s, renames), k) for n, s, k in anchor.reads],
        signatures=[(_scope(s, renames), k) for s, k in anchor.signatures],
        readable=readable,
    )


# --- A file as an index of scopes --------------------------------------------------------------


class Index:
    """The facts of one parsed file, grouped by scope, with each scope's descendants at hand."""

    def __init__(self, parsed: Parsed):
        self.parsed = parsed
        self.by_scope: dict[str, list[Unit]] = defaultdict(list)
        for unit in parsed.units:
            if not unit.key.startswith(DECLARED):
                self.by_scope[unit.scope].append(unit)
        self.names = sorted(set(self.by_scope) | set(parsed.scopes))
        self._sets: dict[str, set[str]] = {}

    def under(self, scope: str) -> list[Unit]:
        """Facts of `scope` and of everything inside it, in source order."""
        i, j = bisect_left(self.names, scope + "."), bisect_left(self.names, scope + "/")
        found = list(self.by_scope.get(scope, ()))
        for name in self.names[i:j]:
            found += self.by_scope.get(name, ())
        return sorted(found, key=lambda u: (u.start, u.end))

    def relative(self, scope: str) -> set[str]:
        """`symbol_shape` of a scope in this file."""
        if scope not in self._sets:
            self._sets[scope] = {
                digest(f"{u.scope[len(scope) :]}|{u.key}")[:8] for u in self.under(scope)
            }
        return self._sets[scope]

    def named(self, scope: str, as_scope: str) -> set[str]:
        """`shape_of`'s hashes for `scope`, as if it were called `as_scope`."""
        return {digest(f"{as_scope}{u.scope[len(scope) :]}|{u.key}")[:8] for u in self.under(scope)}

    def form(self, scope: str, as_scope: str) -> str:
        """`symbol_ast_form` of `scope`, as if it were called `as_scope`."""
        return "\n".join(f"{as_scope}{u.scope[len(scope) :]}|{u.key}" for u in self.under(scope))


def _old_shape(anchor: Anchor) -> set[str] | None:
    """The hashes (with names) of the whole enclosing top-level symbol, if all were kept."""
    old = set(anchor.shape.split())
    return old if old and len(old) < SHAPE_LIMIT else None


# --- Renamed functions, classes, methods --------------------------------------------------------


def _roots(anchor: Anchor, here: Parsed) -> list[str]:
    """The outermost cited scopes that are no longer in the file: `Client` when the memory
    is about `Client.send` and the whole class went, `Client.send` when only the method did."""
    roots = set()
    for scope, _ in anchor.facts:
        parts = scope.split(".") if scope else []
        for i in range(1, len(parts) + 1):
            if ".".join(parts[:i]) not in here.scopes:
                roots.add(".".join(parts[:i]))
                break
    return sorted(roots)


def _match(anchor: Anchor, index: Index, root: str, candidate: str) -> tuple[str, float] | None:
    """How well `candidate` is the old `root` under a new name: ("exact" | "fuzzy", score)."""
    symbol = anchor.symbol
    inside = candidate + symbol[len(root) :]  # where the cited symbol would be now
    if inside not in index.parsed.scopes and inside not in index.by_scope:
        return None
    units = index.under(inside)
    if root != symbol:
        # A class was renamed and the memory is about something in it: the class must still be
        # the same one. Only a top-level class, whose old fingerprint we have.
        old = _old_shape(anchor)
        if "." in root or old is None:
            return None
        named = index.named(candidate, root)
        if len(named & old) / len(old) < CLASS_RESEMBLANCE:
            return None
    form = index.form(inside, symbol)
    if anchor.symbol_ast_hash and digest(form) == anchor.symbol_ast_hash:
        return ("exact", 1.0) if len(units) >= MIN_EXACT else None
    new = index.relative(inside)
    if anchor.sshape:
        old_set = set(anchor.sshape.split())
        have = len(old_set & new)
        if len(old_set) >= MIN_FUZZY and new:
            recall, precision = have / len(old_set), have / len(new)
            if recall >= FUZZY_RECALL and precision >= FUZZY_PRECISION:
                return "fuzzy", recall
        return None
    old_top = _old_shape(anchor)
    if "." not in symbol and old_top is not None and len(old_top) >= MIN_FUZZY and new:
        have = len(index.named(inside, symbol) & old_top)  # an anchor without `sshape`
        recall, precision = have / len(old_top), have / len(new)
        if recall >= FUZZY_RECALL and precision >= FUZZY_PRECISION:
            return "fuzzy", recall
    return None


HEADERS = ("def", "async def", "class", "interface", "enum", "object")


def _already_there(anchor: Anchor, index: Index, candidate: str) -> str:
    """Was this scope in the file when the memory was written? "yes", "no", "outside" or "unknown".

    A rename gives code a name it did not have. The fingerprint of the enclosing top-level
    symbol lists what that symbol held: if the candidate's own header (`def`, `class`), or most
    of its facts with names, are in it, the candidate is old. A fingerprint cut at SHAPE_LIMIT
    hashes can prove presence but not absence, and a candidate outside the symbol is not covered."""
    old = set(anchor.shape.split())
    if not old or candidate.split(".")[0] != anchor.symbol.split(".")[0]:
        return "outside"  # not covered by the fingerprint: nothing is known either way
    for unit in index.by_scope.get(candidate, ()):
        header = unit.key in HEADERS or unit.key.startswith("def ")
        if header and digest(f"{candidate}|{unit.key}")[:8] in old:
            return "yes"
    mine = index.named(candidate, candidate)
    if mine and len(mine & old) / len(mine) >= EXISTED:
        return "yes"
    return "no" if len(old) < SHAPE_LIMIT else "unknown"


def rename_target(anchor: Anchor, here: Parsed, index: Index | None = None) -> str | None:
    """The new name of the scope the anchor cited, when there is exactly one good candidate."""
    if not anchor.symbol:
        return None
    roots = _roots(anchor, here)
    symbol = anchor.symbol
    if len(roots) != 1 or not (symbol == roots[0] or symbol.startswith(roots[0] + ".")):
        return None
    root = roots[0]
    index = index or Index(here)
    parent = root.rpartition(".")[0]
    found: list[tuple[str, str]] = []
    for candidate in sorted(here.scopes):
        if candidate == root or candidate.startswith(root + "."):
            continue
        got = _match(anchor, index, root, candidate)
        if got is None:
            continue
        if candidate.rpartition(".")[0] != parent:
            continue  # into another class or function: a move, and "class X has m" is then false
        before = _already_there(anchor, index, candidate)
        if before == "yes" or (got[0] != "exact" and before == "unknown"):
            continue  # old, or possibly old and only partly alike
        found.append((candidate, got[0]))
    if len(found) != 1:
        return None  # nothing, or several: not guessed
    return found[0][0]


def _lost_in(anchor: Anchor, parsed: Parsed) -> tuple[tuple[str, str], ...]:
    """Facts of the anchor that the (already parsed, as-written) file does not have."""
    have = Counter((u.scope, u.key) for u in parsed.units)
    needed = Counter(anchor.facts)
    return tuple(f for f, count in needed.items() if have[f] < count)


def _span(anchor: Anchor, parsed: Parsed) -> tuple[int, int] | None:
    wanted = set(anchor.facts)
    spots: dict[tuple[str, str], list[Unit]] = {}
    for unit in parsed.units:
        if (unit.scope, unit.key) in wanted:
            spots.setdefault((unit.scope, unit.key), []).append(unit)
    if not spots:
        return None
    nearest = [min(us, key=lambda u: abs(u.start - anchor.start)) for us in spots.values()]
    return min(u.start for u in nearest), max(u.end for u in nearest)


def _private(name: str) -> bool:
    """`#x` (TypeScript), `_x` and `__x` (Python); not `__x__`."""
    last = name.rpartition(".")[2]
    return last.startswith("#") or (
        last.startswith("_") and not (last.startswith("__") and last.endswith("__"))
    )


def _says_more_than_the_name(anchor: Anchor, root: str) -> bool:
    """Does the citation hold any fact about the symbol besides that it exists?

    A memory that cites only a `def` line (the header, `self`, nothing else) can only be about
    the name, and a rename makes it untrue. Parameters, defaults, decorators, base classes and
    statements are about what the symbol does, which a rename does not change."""
    for scope, key in anchor.facts:
        if scope != root and not scope.startswith(root + "."):
            return True  # also cites something that is not the renamed symbol
        if (
            key not in HEADERS
            and key not in ("param self", "param cls")
            and not key.startswith(("def ", "order "))
        ):
            return True
    return False


def follow_scope(anchor: Anchor, path: str, parsed: Parsed) -> Followed | None:
    """The cited function, class or method under its new name in this file."""
    roots = _roots(anchor, parsed)
    if len(roots) != 1 or not _says_more_than_the_name(anchor, roots[0]):
        return None
    target = rename_target(anchor, parsed)
    if target is None:
        return None
    root = roots[0]
    if _private(target) and not _private(root):
        return None  # no longer public: what a caller may use has changed
    renames: tuple[Rename, ...] = (("scope", root, target),)
    moved = renamed_anchor(anchor, renames)
    lost = _lost_in(moved, parsed)
    return Followed(path, _span(moved, parsed), HOW_RENAME, renames, lost)


# --- A constant with another name ---------------------------------------------------------------

FILLER = {"default", "defaults", "value", "values", "the", "is", "a", "of", "to", "for"}


def _words(name: str) -> set[str]:
    parts = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", name)
    return {p.lower() for p in parts} - FILLER


def _assignment(key: str) -> tuple[str, str] | None:
    name, sep, value = key.partition(" = ")
    return (name, value) if sep and name.isidentifier() and value.startswith("#") else None


def follow_name(anchor: Anchor, path: str, parsed: Parsed) -> Followed | None:
    """A cited constant, class attribute or object property under another name.

    Only inside a class or object whose old contents we know (so that "new" means new), with
    the same value, one candidate, and a name that shares a word with the old one."""
    old = _old_shape(anchor)
    if old is None or not anchor.symbol:
        return None
    lost = _lost_in(anchor, parsed)
    index = Index(parsed)
    renames: list[Rename] = []
    for scope, key in lost:
        if key.startswith((DECLARED, "let ")):
            continue  # follows its assignment
        parts = _assignment(key)
        if parts is None or not scope or scope.split(".")[0] != anchor.symbol.split(".")[0]:
            return None
        name, value = parts
        here = [got for u in index.by_scope.get(scope, ()) if (got := _assignment(u.key))]
        if any(n == name for n, _ in here):
            return None  # the name is still there, so its value changed: not a rename
        options = {
            new
            for new, other in here
            if other == value
            and digest(f"{scope}|{new} = {value}")[:8] not in old
            and _words(name) & _words(new)
        }
        if len(options) != 1:
            return None
        new = options.pop()
        if _private(new) and not _private(name):
            return None
        renames.append(("name", name, new))
    if not renames or len({n for _, _, n in renames}) != len(renames):
        return None
    shifted = tuple(renames)
    moved = renamed_anchor(anchor, shifted)
    if _lost_in(moved, parsed):
        return None  # something else differs as well: leave it to the ordinary answer
    return Followed(path, _span(moved, parsed), HOW_RENAME, shifted)


# --- A constant that moved to another module and is imported back ---------------------------------


def follow_import(anchor: Anchor, tree, path: str, parsed: Parsed) -> Followed | None:
    """Every cited fact was a module constant, which now lives elsewhere and is imported here."""
    if not anchor.facts or any(scope != MODULE for scope, _ in anchor.facts):
        return None
    where: set[str] = set()
    spans: list[tuple[int, int]] = []
    for _, key in dict.fromkeys(anchor.facts):
        name = key.split(" = ", 1)[0].removeprefix(DECLARED)
        if not name.isidentifier():
            return None
        found = find_constant(tree, path, parsed, name, MODULE)
        if found is None or found[0] == path:
            return None
        if key.startswith(DECLARED):  # `const NAME`: the other file declares it, same name
            continue
        if found[1] != key:
            return None  # the value is not the one that was cited
        other_path, _ = found
        source = tree.read(other_path)
        other = None if source is None else parse_file(other_path, source)
        if other is None:
            return None
        units = [u for u in other.units if u.scope == MODULE and u.key == key]
        if len(units) != 1:
            return None
        where.add(other_path)
        spans.append((units[0].start, units[0].end))
    if len(where) != 1 or not spans:
        return None
    return Followed(where.pop(), (min(s for s, _ in spans), max(e for _, e in spans)), HOW_IMPORT)


# --- A file that git moved ----------------------------------------------------------------------


def moved_by_git(tree, path: str) -> list[str]:
    """Where git says `path` went (empty when the tree cannot say, or it did not go anywhere)."""
    asking = getattr(tree, "renamed_files", None)
    return list(asking(path)) if asking is not None else []
