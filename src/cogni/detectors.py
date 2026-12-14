"""Staleness detectors.

Every detector answers one question: given an anchor recorded earlier and the
repository as it is now, should the memory still be trusted?

All of them are used by the benchmark in `bench/`. The product uses `check`
(the "cogni" detector). The others are faithful, minimal versions of common
approaches so they can be compared on equal terms.
"""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import Protocol

from . import renames as follow
from .evidence import (
    CAUTION_LEVEL,
    DETECTOR_LEVEL,
    GO,
    JAVASCRIPT,
    MODULE,
    PYTHON,
    TS_JS,
    Anchor,
    cannot_parse,
    digest,
    find_constant,
    parse_as_written,
    parse_file,
    shape_of,
    split_lines,
    squash,
    symbol_ast_form,
    symbol_text,
)


class Tree(Protocol):
    """A snapshot of a repository: either a working directory or a git commit."""

    def read(self, path: str) -> str | None: ...

    def code_files(self, like: str) -> Iterable[str]:
        """Source files in the same language as the path `like`."""
        ...


VERIFIED, MOVED, CHANGED, MISSING = "verified", "moved", "changed", "missing"
# The file exists but this Python cannot read it (a syntax error, or syntax newer than
# this Python). Not a change to the cited code, and not a reason to trust it either.
UNPARSED = "unparsed"
LINE_NUMBERS = "; or cite line numbers instead, which are checked as plain text"
TRUSTED = (VERIFIED, MOVED)
PYTHON_OR_TS = (*PYTHON, *TS_JS)


@dataclass
class Verdict:
    status: str
    path: str  # where the evidence is now
    lines: tuple[int, int] | None = None
    lost: tuple[tuple[str, str], ...] = ()  # facts that can no longer be found
    cautions: tuple[str, ...] = ()  # trusted, but something worth a second look
    note: str = ""  # for UNPARSED: which file could not be read, and what to do
    # Set when the cited code was found under another name or in a file git moved: what was
    # renamed (`("scope", "Client.send", "Client.dispatch")`) and how it was found. A verdict
    # with `how` set is MOVED when every cited fact holds there, CHANGED when one does not.
    renames: tuple[follow.Rename, ...] = ()
    how: str = ""

    @property
    def trusted(self) -> bool:
        return self.status in TRUSTED


def find_lines(source: str, cited: str, near: int = 1) -> tuple[int, int] | None:
    """Locate the cited block, ignoring whitespace; the copy closest to `near`."""
    want = squash(cited).split("\n")
    have = [(i + 1, " ".join(s.split())) for i, s in enumerate(split_lines(source)) if s.strip()]
    spans = [
        (have[i][0], have[i + len(want) - 1][0])
        for i in range(len(have) - len(want) + 1)
        if all(have[i + j][1] == want[j] for j in range(len(want)))
    ]
    return min(spans, key=lambda span: abs(span[0] - near), default=None)


def _holding(tree: Tree, like: str, names: list[str]) -> list[tuple[str, str]]:
    """(path, text) of each readable code file whose text contains all of `names`."""
    fast = getattr(tree, "holding", None)
    if fast is not None:  # a WorkTree searches each name once per check run
        return fast(like, names)
    found = []
    for path in tree.code_files(like):
        text = tree.read(path)
        if text is not None and all(name in text for name in names):
            found.append((path, text))
    return found


def _parsed(path: str, source: str, anchor: Anchor):
    """The file's facts, in the vocabulary the anchor was written in."""
    return parse_as_written(path, source, anchor.detector)


def _facts_in(path: str, source: str, anchor: Anchor):
    """Return (lost facts, line span of the found ones) for a candidate file."""
    parsed = _parsed(path, source, anchor)
    if parsed is None:
        return tuple(anchor.facts), None
    wanted = set(anchor.facts)
    found: dict[tuple[str, str], list] = {}
    for unit in parsed.units:
        if (unit.scope, unit.key) in wanted:
            found.setdefault((unit.scope, unit.key), []).append(unit)
    needed = Counter(anchor.facts)
    lost = tuple(f for f, count in needed.items() if len(found.get(f, ())) < count)
    if not found:
        return lost, None
    # When a fact appears several times, report the copy nearest the old spot.
    spots = [min(us, key=lambda u: abs(u.start - anchor.start)) for us in found.values()]
    return lost, (min(u.start for u in spots), max(u.end for u in spots))


# How much of the original function or class must appear in another file before
# Cogni believes the code moved there. Chosen on the development repositories.
MIN_RESEMBLANCE = 0.4


def _resembles(path: str, source: str, anchor: Anchor) -> bool:
    """Guard against unrelated code that merely shares a name, like `Channel`."""
    if not anchor.shape:
        return True
    parsed = _parsed(path, source, anchor)
    if parsed is None:
        return False
    found = shape_of(parsed, anchor.symbol.split(".")[0])
    original = set(anchor.shape.split())
    return len(found & original) / len(original) >= MIN_RESEMBLANCE


def _prefer_same_name(old_path: str, homes: list) -> list:
    """If several files match, a file with the same name is the likely move."""
    name = old_path.rsplit("/", 1)[-1]
    same = [h for h in homes if h[0].rsplit("/", 1)[-1] == name]
    return same or homes


def _lost_deps(anchor: Anchor, tree: Tree, home: str) -> tuple[tuple, str]:
    """Constants the cited code relied on that no longer have the same value.

    Also returns a note when one of them could not be judged because the file that
    defines it exists but cannot be parsed by this Python.
    """
    lost, followed, unreadable = [], set(), ""
    # First ask what each name means today, from where the code is now. This
    # notices a changed import, and accepts a constant moved to its own module.
    source = tree.read(home)
    here = None if source is None else parse_file(home, source)
    if here is not None:
        for name, scope, key in anchor.reads:
            found = find_constant(tree, home, here, name, scope)
            if found is not None:
                followed.add(key)
                if found[1] != key:
                    lost.append((MODULE, key))
    # Names that cannot be followed any more: look for the old definition.
    for path, key in anchor.deps:
        if key in followed:
            continue
        # A constant defined beside the cited code travels with it.
        where = home if path == anchor.path else path
        source = tree.read(where)
        parsed = None if source is None else parse_file(where, source)
        name = key.split(" = ", 1)[0]
        if parsed is not None:
            if parsed.constants.get(name) != key and key not in parsed.class_constants.values():
                lost.append((MODULE, key))
            continue
        homes = []
        for other_path, other in _holding(tree, path, [name]):
            found_in = parse_file(other_path, other)
            if found_in is not None and found_in.constants.get(name) == key:
                homes.append((other_path, None))
        if len(_prefer_same_name(path, homes)) != 1:
            if source is not None and where.endswith(PYTHON + GO):
                # Citing line numbers helps only when the cited file is the unreadable one.
                advice = LINE_NUMBERS if where == home else ""
                unreadable = unreadable or cannot_parse(where, source, anchor.python) + advice
            else:
                lost.append((MODULE, key))
    return tuple(dict.fromkeys(lost)), unreadable


def _still_runs(before: tuple[str, ...], now: tuple[str, ...]) -> bool:
    """Conditions must be the same. A `with`, a loop or a `finally` may be added
    around code, but taking one away loses something the code used to have."""

    def split(guards):
        soft = [
            g
            for g in guards
            if g == "finally" or g.startswith(("with ", "for ", "async with ", "async for "))
        ]
        return [g for g in guards if g not in soft], set(soft)

    strict_before, soft_before = split(before)
    strict_now, soft_now = split(now)
    return strict_before == strict_now and soft_before <= soft_now


def _lost_guards(anchor: Anchor, tree: Tree, home: str) -> tuple:
    """Cited statements that now run under different conditions."""
    source = tree.read(home)
    parsed = None if source is None else _parsed(home, source, anchor)
    if parsed is None:
        return ()
    have = {(u.scope, u.key, u.guards) for u in parsed.units}

    def condition(guard: str) -> str:
        plain = guard.removeprefix("else of ")
        return ("else of " if plain != guard else "") + anchor.describe(plain)

    present: dict[tuple[str, str], list[tuple[str, ...]]] = {}
    for scope, key, guards in have:
        present.setdefault((scope, key), []).append(guards)

    def story(key: str, guards: list[str]) -> str:
        before = " / ".join(map(condition, guards)) or "no condition"
        return f"{anchor.describe(key)}  (it used to run under: {before})"

    # Statements that are gone altogether are already reported as lost facts.
    return tuple(
        (scope, story(key, guards))
        for scope, key, guards in anchor.guards
        if (scope, key) in present
        and not any(_still_runs(tuple(guards), now) for now in present[scope, key])
    )


def _lost_signatures(anchor: Anchor, tree: Tree, home: str) -> tuple[tuple[str, str], ...]:
    """Cited parameter lists that no longer read the same: a parameter was added, removed,
    renamed, reordered or changed kind (positional-only, keyword-only)."""
    source = tree.read(home)
    parsed = None if source is None else parse_file(home, source)
    if parsed is None:
        return ()
    have = {(g.scope, g.key) for g in parsed.signatures}
    # A def that is gone, or has no parameter left, is reported as lost facts already.
    return tuple(
        (scope, key)
        for scope, key in anchor.signatures
        if (scope, key) not in have and any(g.scope == scope for g in parsed.signatures)
    )


def _changed_exits(anchor: Anchor, tree: Tree, home: str) -> tuple[str, ...]:
    """Early checks before a cited statement that were removed, changed or added.

    The statement itself is as it was, so this does not make the memory outdated;
    but whether and when it runs may have changed."""
    source = tree.read(home)
    parsed = None if source is None else _parsed(home, source, anchor)
    if parsed is None:
        return ()
    # Anchors written before "~" marks existed cannot say whether one was already there.
    new_marks = anchor.caution_level >= CAUTION_LEVEL
    present: dict[tuple[str, str], list[set[str]]] = {}
    for unit in parsed.units:
        found = {e for e in unit.exits if new_marks or not e.startswith("~")}
        present.setdefault((unit.scope, unit.key), []).append(found)
    notes: dict[str, None] = {}  # ordered, without repeats
    for scope, key, recorded in anchor.exits:
        before = set(recorded)
        copies = present.get((scope, key))
        if not copies or before in copies:
            continue
        now = min(copies, key=lambda found: len(found ^ before))
        for check_ in sorted(before - now):
            if not check_.startswith("~"):  # an unreachable statement coming back is not news
                notes[f"no longer before it: {anchor.describe(check_)}"] = None
        for check_ in sorted(now - before):
            text = parsed.readable.get(check_, check_)
            notes[text if check_.startswith("~") else f"now before it: {text}"] = None
    return tuple(notes)


def _shown(anchor: Anchor, parsed, item: str) -> str:
    key = item.partition("\t")[2] or item
    text = parsed.readable.get(key) or anchor.describe(key)
    return text.removeprefix("base ").removeprefix("extends ")


METACLASS_HELPERS = ("with_metaclass", "add_metaclass")  # six, future, Django's old six copy


def _normal(text: str) -> str:
    try:
        return ast.unparse(ast.parse(text.strip(), mode="eval").body)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return text.strip()


def _metaclasses(shown: list[str]) -> set[str]:
    """The metaclasses named by `metaclass=Y`, `with_metaclass(Y, ...)` and
    `@six.add_metaclass(Y)`, given the source text of class options, bases and decorators."""
    found = set()
    for text in shown:
        if text.startswith("metaclass="):
            found.add(_normal(text.removeprefix("metaclass=")))
            continue
        try:
            call = ast.parse(text.removeprefix("@"), mode="eval").body
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            continue
        if isinstance(call, ast.Call) and call.args:
            func = call.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name in METACLASS_HELPERS:
                found.add(_normal(ast.unparse(call.args[0])))
    return found


def _same_metaclass(anchor: Anchor, parsed, scope: str) -> bool:
    """True when the class had a metaclass when the memory was written and has the
    same one now, however it is spelled (`with_metaclass(Y, B)` against `metaclass=Y`)."""
    kinds = ("keywords", "bases", "decorators")
    before = [
        _shown(anchor, parsed, i)
        for s, k, items in anchor.layout
        if s == scope
        for i in items
        if k in kinds
    ]
    now = [
        _shown(anchor, parsed, i)
        for k in kinds
        for definition in parsed.layout.get((scope, k), [])[:1]
        for i in definition
    ]
    wanted = _metaclasses(before)
    return bool(wanted) and wanted == _metaclasses(now)


def _changed_layout(anchor: Anchor, tree: Tree, home: str) -> tuple[str, ...]:
    """Decorators, base classes and class options that changed without the cited
    code itself changing: the order of decorators and bases, arguments passed to a
    decorator, class keywords such as `metaclass=`, TypeScript `implements`."""
    source = tree.read(home)
    parsed = None if source is None else _parsed(home, source, anchor)
    if parsed is None or not anchor.layout:
        return ()
    notes: dict[str, None] = {}
    for scope, kind, recorded in anchor.layout:
        definitions = parsed.layout.get((scope, kind), [])
        if len(definitions) != 1:
            continue
        now = list(definitions[0])
        if kind in ("keywords", "implements"):  # their order does not matter
            now, recorded = sorted(now), sorted(recorded)
        if now == recorded:
            continue
        show_before = ", ".join(_shown(anchor, parsed, i) for i in recorded) or "none"
        show_now = ", ".join(_shown(anchor, parsed, i) for i in now) or "none"
        place = f" of {scope}"
        if kind in ("decorators", "bases") and sorted(now) == sorted(recorded):
            what = "decorators" if kind == "decorators" else "base classes"
            notes[f"{what}{place} were reordered: was {show_before}; now {show_now}"] = None
        elif kind == "decorators":
            names_before = [i.split("\t", 1)[0] for i in recorded]
            names_now = [i.split("\t", 1)[0] for i in now]
            for item in recorded:
                name = item.split("\t", 1)[0]
                if names_before.count(name) == 1 and names_now.count(name) == 1 and item not in now:
                    other = next(i for i in now if i.split("\t", 1)[0] == name)
                    was, is_ = _shown(anchor, parsed, item), _shown(anchor, parsed, other)
                    notes[f"decorator{place} changed: was {was}; now {is_}"] = None
        elif kind == "keywords":
            if _same_metaclass(anchor, parsed, scope):  # only the spelling of the metaclass
                others = [i for i in recorded if not i.startswith("metaclass\t")]
                if others == [i for i in now if not i.startswith("metaclass\t")]:
                    continue
            if not recorded:
                notes[f"class options{place} added: {show_now}"] = None
            else:
                notes[f"class options{place} changed: was {show_before}; now {show_now}"] = None
        elif kind == "implements":
            notes[f"`implements`{place} changed: was {show_before}; now {show_now}"] = None
    return tuple(notes)


def check(
    anchor: Anchor,
    tree: Tree,
    follow_moves: bool = True,
    use_deps: bool = True,
    use_guards: bool = True,
    follow_renames: bool = True,
    use_signatures: bool = True,
) -> Verdict:
    """The Cogni detector: are the cited facts, and what they rely on, intact?"""
    if anchor.detector > DETECTOR_LEVEL:  # keys this Cogni cannot read would look like changes
        return Verdict(UNPARSED, anchor.path, None, note=NEWER_COGNI.format(anchor.detector))
    verdict = _check_facts(anchor, tree, follow_moves, follow_renames)
    if verdict.status in (MISSING, UNPARSED):
        return verdict
    if verdict.renames:  # from here on the facts are filed under the names the code has now
        anchor = follow.renamed_anchor(anchor, verdict.renames)
    # Collect every reason, so the reader is told everything that changed.
    extra: tuple = ()
    unreadable = ""
    if use_guards and verdict.trusted and anchor.guards:
        extra += _lost_guards(anchor, tree, verdict.path)
    if use_signatures and verdict.trusted and anchor.signatures:
        extra += _lost_signatures(anchor, tree, verdict.path)
    if use_deps and anchor.deps:
        lost_deps, unreadable = _lost_deps(anchor, tree, verdict.path)
        extra += lost_deps
    if extra:
        return Verdict(
            CHANGED,
            verdict.path,
            verdict.lines,
            verdict.lost + extra,
            renames=verdict.renames,
            how=verdict.how,
        )
    if unreadable:  # a real change would have been reported above; this is only "unknown"
        return Verdict(UNPARSED, verdict.path, verdict.lines, note=unreadable)
    if use_guards and verdict.trusted and (anchor.exits or anchor.layout):
        cautions = _changed_exits(anchor, tree, verdict.path) if anchor.exits else ()
        verdict.cautions = cautions + _changed_layout(anchor, tree, verdict.path)
    return verdict


NEWER_COGNI = "written by a newer Cogni (detector level {}); upgrade to check it"
TOO_LARGE = "file is larger than 1 MB; cannot check"


def _check_facts(
    anchor: Anchor, tree: Tree, follow_moves: bool, follow_renames: bool = True
) -> Verdict:
    source = tree.read(anchor.path)
    too_large = getattr(tree, "too_large", None)
    if source is None and too_large is not None and too_large(anchor.path):
        # The file is still there: it grew past what Cogni reads, which is not "gone".
        return Verdict(UNPARSED, anchor.path, None, note=f"{anchor.path}: {TOO_LARGE}")

    if not anchor.facts:  # not Python, or only comments/docstrings were cited
        if source is None:
            return Verdict(MISSING, anchor.path)
        # JavaScript saved before Cogni parsed it (or that it could not parse) is text-only too.
        text_only = not anchor.path.endswith(PYTHON_OR_TS) or anchor.path.endswith(JAVASCRIPT)
        if anchor.tkind and text_only:
            from . import textfacts  # key paths for YAML/JSON/TOML/INI, else text with context

            found = textfacts.check(anchor, source)
            status = VERIFIED if found.ok else CHANGED
            return Verdict(status, anchor.path, found.lines, found.lost, found.cautions)
        span = find_lines(source, anchor.text)
        if span is None:
            return Verdict(CHANGED, anchor.path)
        return Verdict(VERIFIED, anchor.path, span)

    scopes = {scope for scope, _ in anchor.facts}
    lost, span = tuple(anchor.facts), None
    if source is not None:
        lost, span = _facts_in(anchor.path, source, anchor)
        if not lost:
            return Verdict(VERIFIED, anchor.path, span)

    # Maybe the code was moved to another file. Only follow it if the whole
    # function or class is gone from here, and exactly one other file has it.
    here = parse_file(anchor.path, source) if source is not None else None
    if source is not None and here is None:  # this Python cannot read the file
        if anchor.path.endswith(TS_JS):
            # Most likely syntax the grammar does not know, so compare the text. If the
            # cited text is gone, that is evidence of a change.
            span = find_lines(source, anchor.text, anchor.start)
            if span is not None:
                return Verdict(VERIFIED, anchor.path, span)
            return Verdict(CHANGED, anchor.path, None, lost)
        if anchor.path.endswith(GO):
            # Without the grammar, or with a syntax error, nothing is known about the cited
            # code: not a change, and not a reason to trust it.
            return Verdict(
                UNPARSED, anchor.path, None, note=cannot_parse(anchor.path, source) + LINE_NUMBERS
            )
        # A Python file that this Python cannot read says nothing about the cited code:
        # it may have been broken by an edit, or use syntax newer than this Python.
        note = cannot_parse(anchor.path, source, anchor.python) + LINE_NUMBERS
        return Verdict(UNPARSED, anchor.path, None, note=note)
    gone = here is None or any(s != MODULE and s not in here.scopes for s in scopes)
    if follow_moves and follow_renames and source is None:
        for path in follow.moved_by_git(tree, anchor.path):  # git knows where the file went
            text = tree.read(path)
            if text is not None:
                moved_lost, where = _facts_in(path, text, anchor)
                if not moved_lost:
                    return Verdict(MOVED, path, where, how=follow.HOW_FILE)
    if follow_moves and (source is None or (gone and MODULE not in scopes)):
        # Cheap text filter before parsing every file in the repository.
        names = [s.rsplit(".", 1)[-1] for s in scopes if s]
        for scope, key in anchor.facts:  # `NAME = ...` at the top level of a file
            label = key.split(" = ", 1)[0]
            if scope == MODULE and " = " in key and label.isidentifier() and label != "type":
                names.append(label)
        homes = []
        for path, other in _holding(tree, anchor.path, names):
            if path == anchor.path:
                continue
            other_lost, other_span = _facts_in(path, other, anchor)
            if not other_lost:
                homes.append((path, other_span))
        # Two checks, both of which can only reject: one candidate, and it must
        # look like the original. When in doubt, ask for the code to be re-read.
        homes = _prefer_same_name(anchor.path, homes)
        if len(homes) == 1 and _resembles(homes[0][0], tree.read(homes[0][0]) or "", anchor):
            return Verdict(MOVED, homes[0][0], homes[0][1])

    if follow_moves and follow_renames:
        followed = _follow_rename(anchor, tree, source, span)
        if followed is not None:
            return followed

    if source is None or (gone and span is None):
        return Verdict(MISSING, anchor.path, None, lost)
    return Verdict(CHANGED, anchor.path, span, lost)


def _verdict_of(found: follow.Followed) -> Verdict:
    status = CHANGED if found.lost else MOVED
    return Verdict(
        status, found.path, found.lines, found.lost, renames=found.renames, how=found.how
    )


def _follow_rename(
    anchor: Anchor, tree: Tree, source: str | None, span: tuple[int, int] | None
) -> Verdict | None:
    """The cited code under another name, or in a file that git moved, or imported back."""
    here = None if source is None else _parsed(anchor.path, source, anchor)
    if here is not None:
        found = follow.follow_scope(anchor, anchor.path, here) or follow.follow_name(
            anchor, anchor.path, here
        )
        if found is None and span is None and anchor.path.endswith(PYTHON_OR_TS):
            found = follow.follow_import(anchor, tree, anchor.path, here)
        return None if found is None else _verdict_of(found)
    if source is not None:
        return None
    for path in follow.moved_by_git(tree, anchor.path):  # the file is gone: did git move it?
        text = tree.read(path)
        parsed = None if text is None else _parsed(path, text, anchor)
        if parsed is None:
            continue
        found = follow.follow_scope(anchor, path, parsed)
        if found is not None:
            return _verdict_of(replace(found, how=f"{follow.HOW_FILE}+{found.how}"))
    return None


# --- Baselines. Each returns True when it would flag the memory as stale. ---


def never(anchor: Anchor, tree: Tree) -> bool:
    return False


def file_deleted(anchor: Anchor, tree: Tree) -> bool:
    return tree.read(anchor.path) is None


def file_hash(anchor: Anchor, tree: Tree) -> bool:
    source = tree.read(anchor.path)
    return source is None or digest(source) != anchor.file_hash


def lines_fixed(anchor: Anchor, tree: Tree) -> bool:
    source = tree.read(anchor.path)
    if source is None:
        return True
    now = "\n".join(split_lines(source)[anchor.start - 1 : anchor.end])
    return now != anchor.text


def lines_search(anchor: Anchor, tree: Tree) -> bool:
    source = tree.read(anchor.path)
    return source is None or find_lines(source, anchor.text) is None


def lines_search_moves(anchor: Anchor, tree: Tree) -> bool:
    """Control: text search that also follows moved files, with no syntax tree."""
    if not lines_search(anchor, tree):
        return False
    if tree.read(anchor.path) is not None:
        return True
    homes = []
    for path in tree.code_files(anchor.path):
        other = tree.read(path)
        if other is not None and find_lines(other, anchor.text):
            homes.append((path, None))
    return len(_prefer_same_name(anchor.path, homes)) != 1


def _symbol_hash(anchor: Anchor, tree: Tree, normalised: bool) -> bool:
    source = tree.read(anchor.path)
    if source is None:
        return True
    parsed = parse_file(anchor.path, source)
    if parsed is None:
        return True
    if normalised:
        if anchor.symbol and anchor.symbol not in parsed.scopes:
            return True
        return digest(symbol_ast_form(parsed, anchor.symbol)) != anchor.symbol_ast_hash
    text = symbol_text(source, parsed, anchor.symbol)
    return text is None or digest(text) != anchor.symbol_text_hash


def symbol_hash_text(anchor: Anchor, tree: Tree) -> bool:
    return _symbol_hash(anchor, tree, normalised=False)


def symbol_hash_ast(anchor: Anchor, tree: Tree) -> bool:
    return _symbol_hash(anchor, tree, normalised=True)


def cogni(anchor: Anchor, tree: Tree) -> bool:
    return not check(anchor, tree).trusted


def cogni_no_deps(anchor: Anchor, tree: Tree) -> bool:
    """Control: do not track the constants that the cited code reads."""
    return not check(anchor, tree, use_deps=False).trusted


def cogni_no_guards(anchor: Anchor, tree: Tree) -> bool:
    """Control: ignore the conditions around the cited statements."""
    return not check(anchor, tree, use_guards=False).trusted


def cogni_no_renames(anchor: Anchor, tree: Tree) -> bool:
    """Control: as `cogni`, but a renamed symbol or constant is not followed (the answer
    before renames were followed); a constant imported back and a file git moved are not either."""
    return not check(anchor, tree, follow_renames=False).trusted


def cogni_no_signatures(anchor: Anchor, tree: Tree) -> bool:
    """Control: a parameter added next to the cited ones goes unnoticed (before this check)."""
    return not check(anchor, tree, use_signatures=False).trusted


def cogni_no_moves(anchor: Anchor, tree: Tree) -> bool:
    """Control: syntax-tree facts only, without following moved code."""
    return not check(anchor, tree, follow_moves=False).trusted


DETECTORS: dict[str, Callable[[Anchor, Tree], bool]] = {
    "never-check": never,
    "file-deleted": file_deleted,
    "file-hash": file_hash,
    "line-range": lines_fixed,
    "line-search": lines_search,
    "line-search+moves": lines_search_moves,
    "symbol-hash": symbol_hash_text,
    "symbol-ast-hash": symbol_hash_ast,
    "cogni-no-moves": cogni_no_moves,
    "cogni-no-renames": cogni_no_renames,
    "cogni-no-deps": cogni_no_deps,
    "cogni-no-guards": cogni_no_guards,
    "cogni-no-signatures": cogni_no_signatures,
    "cogni": cogni,
}
