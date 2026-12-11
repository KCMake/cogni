"""Plain-text output shared by the command line and the MCP server."""

from __future__ import annotations

import re

from .detectors import MOVED
from .evidence import parse_file, split_lines
from .store import UNCITED, WIDE_CITATION, Checked, Memory
from .worktree import WorkTree

LABELS = {
    "verified": "VERIFIED against the current code",
    "moved": "VERIFIED (the code moved)",
    "changed": "OUTDATED: the cited code changed. Do not rely on this.",
    "missing": "OUTDATED: the cited code is gone. Do not rely on this.",
    UNCITED: "UNCHECKED: no code cited",
}
SNIPPET_LINES = 15
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069]")


def inert(text: str, indent: str = "  ") -> str:
    """Make stored text safe to show.

    Status lines start at column 0, so indenting every line of untrusted text
    means a memory cannot forge a "VERIFIED" header. Control and direction
    characters are removed.
    """
    lines = CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n")).split("\n")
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
    """For a changed assignment or default, what it says today."""
    if " = " in key:
        label = key.split(" = ", 1)[0] + " = "
    elif key.startswith("param ") and "=" in key:
        label = key.split("=", 1)[0] + "="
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
            if unit.scope == scope and unit.key.startswith(label):
                return unit.show
    return None


def checked(item: Checked, tree: WorkTree) -> str:
    memory = item.memory
    out = [f"[{memory.id}] {LABELS[item.status]}", inert(memory.text)]
    for anchor, verdict in zip(memory.anchors, item.verdicts):
        lines = verdict.lines or (anchor.start, anchor.end)
        where = f"{verdict.path}:{lines[0]}" + (f"-{lines[1]}" if lines[1] != lines[0] else "")
        if verdict.trusted:
            note = f" (was in {anchor.path})" if verdict.status == MOVED else ""
            out.append(f"  evidence: {where}{note}")
            continue
        out.append(f"  evidence: {anchor.path}:{anchor.start} {verdict.status}")
        out.append("    when it was written:")
        out.append(clip(anchor.text))
        for scope, key in verdict.lost[:4]:
            place = f" in {scope}" if scope else ""
            lost = " ".join(anchor.describe(key).split())[:100]
            out.append(inert(f"no longer found{place}: {lost}", "    "))
            today = replacement(tree, anchor, verdict.path, scope, key)
            if today:
                out.append(inert(f"it is now: {' '.join(today.split())[:100]}", "    "))
        code = current_code(tree, verdict.path, anchor.symbol, (verdict.lines or lines)[0])
        if code:
            out.append(f"    {anchor.symbol} now:")
            out.append(clip(code))
    return "\n".join(out)


def saved(memory: Memory) -> str:
    out = [f"Saved memory {memory.id}."]
    if not memory.anchors:
        out.append("No code was cited, so Cogni cannot tell if this ever goes out of date.")
    for anchor in memory.anchors:
        size = anchor.end - anchor.start + 1
        out.append(f"  watching {anchor.path}:{anchor.start}-{anchor.end}")
        for path, key in anchor.deps:
            out.append(f"  also watching {anchor.describe(key)} in {path}")
        if size > WIDE_CITATION:
            out.append(
                f"  Tip: that is {size} lines. Any edit inside them marks this outdated. "
                "Cite only the lines that prove the fact."
            )
    return "\n".join(out)
