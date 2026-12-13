"""Plain-text output shared by the command line and the MCP server."""

from __future__ import annotations

import difflib
import textwrap
import unicodedata

from . import textfacts
from .detectors import MOVED, UNPARSED, VERIFIED
from .evidence import SIGNATURE, param_name, parse_file, split_lines
from .renames import renamed_anchor, tidy
from .store import UNCITED, WIDE_CITATION, Checked, Memory
from .worktree import WorkTree

LABELS = {
    "verified": "VERIFIED against the current code",
    "moved": "VERIFIED (the code moved)",
    "changed": "OUTDATED: the cited code changed. Do not rely on this.",
    "missing": "OUTDATED: the cited code is gone. Do not rely on this.",
    UNCITED: "UNCHECKED: no code cited",
    UNPARSED: "UNCHECKED: the cited file cannot be parsed, so Cogni cannot tell if this is true.",
}
SNIPPET_LINES = 15
DIFF_LINES = 30
# Control, invisible formatting, unpaired surrogate and separator characters.
HIDDEN = {"Cc", "Cf", "Cs", "Zl", "Zp"}
UNDER = "  (it used to run under: "


def visible(text: str) -> str:
    return "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in HIDDEN)


def one_line(text: str, limit: int = 200) -> str:
    """For paths and names, which appear inside Cogni's own lines."""
    return " ".join(visible(text).split())[:limit]


def inert(text: str, indent: str = "  ") -> str:
    """Make stored text safe to show.

    Status lines start at column 0, so indenting every line of untrusted text
    means a memory cannot forge a "VERIFIED" header. Control and direction
    characters are removed.
    """
    lines = visible(text[:6000].replace("\r\n", "\n").replace("\r", "\n")).split("\n")
    lines = [line if len(line) <= 300 else line[:300] + " ..." for line in lines]
    return "\n".join(indent + line for line in lines)


def clip(text: str, limit: int = SNIPPET_LINES) -> str:
    lines = text.splitlines()
    more = [f"... {len(lines) - limit} more lines"] if len(lines) > limit else []
    return inert("\n".join(lines[:limit] + more), "      ")


def current_code(tree: WorkTree, path: str, symbol: str, near: int) -> str | None:
    """The function or class as it is now, windowed around the cited spot."""
    source = tree.read(path)
    if source is None or not symbol:
        return None
    parsed = parse_file(path, source)
    if parsed is None or symbol not in parsed.scopes:
        return None
    first, last = parsed.scopes[symbol]
    start = min(max(first, near - SNIPPET_LINES // 3), max(first, last - SNIPPET_LINES + 1))
    skipped = [f"... {start - first} lines above"] if start > first else []
    return "\n".join(skipped + split_lines(source)[start - 1 : last])


def replacement(tree: WorkTree, anchor, path: str, scope: str, key: str) -> str | None:
    """For a changed assignment, default or parameter list, what it says today."""
    if key.startswith(SIGNATURE):
        source = tree.read(path)
        parsed = None if source is None else parse_file(path, source)
        return (
            next((g.show for g in parsed.signatures if g.scope == scope), None) if parsed else None
        )
    if " = " in key:
        label = key.split(" = ", 1)[0] + " = "
    elif param_name(key):  # a parameter, possibly now of another kind
        label = ""
    else:
        return None
    if (scope, key) in anchor.facts:
        paths = [path]
    else:  # a constant the cited code reads, possibly defined in another file
        paths = [path if p == anchor.path else p for p, k in anchor.deps if k == key]
    for candidate in paths:
        source = tree.read(candidate)
        parsed = None if source is None else parse_file(candidate, source)
        for unit in parsed.units if parsed else []:
            if unit.scope != scope:
                continue
            if label and unit.key.startswith(label):
                return unit.show
            if not label and param_name(unit.key) == param_name(key):
                return unit.show
    return None


def lost_fact(text: str, place: str) -> list[str]:
    statement, under, conditions = text.partition(UNDER)
    if not under:
        return [inert(f"no longer found{place}: {one_line(statement, 100)}", "    ")]
    return [
        inert(f"now runs under different conditions{place}: {one_line(statement, 100)}", "    "),
        inert(f"it used to run under: {one_line(conditions.removesuffix(')'), 160)}", "    "),
    ]


def comparison(before: str, now: str, symbol: str) -> list[str]:
    """The code then and now. Long blocks are shown as a diff, because their
    first lines are usually identical."""
    old, new = before.splitlines(), now.splitlines()
    if max(len(old), len(new)) <= SNIPPET_LINES:
        return ["    when it was written:", clip(before), f"    {symbol} now:", clip(now)]
    diff = list(difflib.unified_diff(old, new, lineterm="", n=2))[2:]
    if len(diff) > DIFF_LINES:
        diff = diff[:DIFF_LINES] + [f"... {len(diff) - DIFF_LINES} more lines"]
    return [f"    how {symbol} differs from when it was written:", inert("\n".join(diff), "      ")]


CAUTION = "VERIFIED WITH A CAUTION: the cited code is unchanged, what surrounds it is not."
RENAMED = "VERIFIED (the code was renamed: the note may still use the old name)"


def checked(item: Checked, tree: WorkTree) -> str:
    memory = item.memory
    label = LABELS[item.status]
    if item.status == MOVED and any(v.renames for v in item.verdicts):
        label = RENAMED
    if item.status in (VERIFIED, MOVED) and any(v.cautions for v in item.verdicts):
        label = CAUTION
    out = [f"[{memory.id}] {label}", inert(memory.text)]
    for cited, verdict in zip(memory.anchors, item.verdicts):
        anchor = renamed_anchor(cited, verdict.renames)  # the facts under today's names
        lines = verdict.lines or (anchor.start, anchor.end)
        where = f"{one_line(verdict.path)}:{lines[0]}"
        where += f"-{lines[1]}" if lines[1] != lines[0] else ""
        if verdict.trusted:
            note = f" (was in {one_line(anchor.path)})" if verdict.path != anchor.path else ""
            if verdict.renames:
                note += f" (renamed: {one_line(tidy(verdict.renames))})"
            weak = textfacts.limits_note(anchor)
            note += f" ({weak})" if weak else ""
            out.append(f"  evidence: {where}{note}")
            for caution in verdict.cautions[:4]:
                out.append(inert(one_line(caution, 120), "    "))
            continue
        out.append(f"  evidence: {one_line(anchor.path)}:{anchor.start} {verdict.status}")
        if verdict.renames:
            out.append(
                f"    the code was renamed ({one_line(tidy(verdict.renames))}) "
                f"and is now in {one_line(verdict.path)}:{lines[0]}, but not everything cited holds"
            )
        if verdict.status == UNPARSED:  # not a change to the code: do not show a diff
            out.append(inert(one_line(verdict.note, 400), "    "))
            out += ["    when it was written:", clip(anchor.text)]
            continue
        if tree.too_large(anchor.path):
            out.append("    the file is now over 1 MB, which is too large to check")
            continue
        for scope, key in verdict.lost[:4]:
            place = f" in {one_line(scope)}" if scope else ""
            out += lost_fact(anchor.describe(key), place)
            today = replacement(tree, anchor, verdict.path, scope, key)
            if today is None and anchor.tkind in textfacts.STRUCTURED:
                now = tree.read(verdict.path) or ""
                today = textfacts.now_value(anchor, now, key.split(" = ")[0])
            if today:
                out.append(inert(f"it is now: {one_line(today, 100)}", "    "))
        code = current_code(tree, verdict.path, anchor.symbol, (verdict.lines or lines)[0])
        if code:
            out += comparison(anchor.text, code, one_line(anchor.symbol))
        else:
            out += ["    when it was written:", clip(anchor.text)]
    return "\n".join(out)


def unreadable(names: list[str]) -> str:
    """Silence would make a memory with a merge conflict simply disappear."""
    return "\n".join(
        f"Warning: cannot read .cogni/memories/{one_line(name)} (a merge conflict?)"
        for name in names[:10]
    )


def saved(memory: Memory) -> str:
    out = [f"Saved memory {memory.id}."]
    for warning in memory.warnings:  # wrapped, not cut: the advice comes last
        lines = textwrap.wrap(one_line(warning, 1200), 260)
        out += [inert(line, "" if i == 0 else "  ") for i, line in enumerate(lines)]
    if not memory.anchors:
        out.append("No code was cited, so Cogni cannot tell if this ever goes out of date.")
    for anchor in memory.anchors:
        size = anchor.end - anchor.start + 1
        out.append(f"  watching {one_line(anchor.path)}:{anchor.start}-{anchor.end}")
        for path, key in anchor.deps:
            out.append(f"  also watching {one_line(anchor.describe(key))} in {one_line(path)}")
        for scope, key in anchor.signatures:  # the citation shows all of it, so all of it counts
            out.append(
                f"  also watching the {one_line(anchor.describe(key))} of {one_line(scope)}: "
                f"a parameter added, removed or reordered makes this outdated "
                f"(cite {one_line(anchor.path)}::{one_line(scope)}(name) to watch one parameter)"
            )
        if size > WIDE_CITATION:
            out.append(
                f"  Tip: that is {size} lines. A change to any statement in them marks this "
                "outdated, even one your fact does not depend on. Cite only what proves it."
            )
    return "\n".join(out)
