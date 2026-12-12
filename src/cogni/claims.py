"""`cogni import`: keep claims in an instructions file, have Cogni verify them.

A team can write facts in `AGENTS.md` or `CLAUDE.md` as bullets that name their proof:

    - Uploads are capped at 10 MB [cite: app/config.py::MAX_UPLOAD]

`cogni import AGENTS.md` stores each as a memory, so `cogni check` can say when one goes
out of date. Paths are relative to the repository, not to the instructions file. A bullet
without `[cite: ...]` is an ordinary instruction and is left alone.

The file is not trusted any more than `.cogni/` is: every claim goes through the same
checks as `cogni add` (secrets refused, paths outside the repository refused).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .render import one_line
from .store import CogniError, Store, parse_citation

MAX_BYTES = 1_000_000
MAX_CLAIMS = 500
MAX_CITES = 10  # per claim
BULLET = re.compile(r"^(\s*)[-*+]\s+(.*)$")
CITE = re.compile(r"\[cite:([^\]]*)\]\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")


@dataclass
class Claim:
    line: int  # where the bullet starts, counting from 1
    text: str
    cites: list[str]


def parse(markdown: str) -> list[Claim]:
    """The bullets that end in `[cite: a; b]`. Code blocks are skipped, so documentation
    that shows the syntax does not import its own examples. A bullet may continue on
    following lines that are indented further."""
    bullets: list[list] = []  # [line number, indent, text]
    current: list | None = None
    in_code = False
    for number, raw in enumerate(markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        if FENCE.match(raw):
            in_code, current = not in_code, None
            continue
        if in_code:
            continue
        bullet = BULLET.match(raw)
        if bullet:
            current = [number, len(bullet[1]), bullet[2].strip()]
            bullets.append(current)
        elif current and raw.strip() and len(raw) - len(raw.lstrip()) > current[1]:
            current[2] += " " + raw.strip()
        else:
            current = None
    claims = []
    for number, _, body in bullets:
        tag = CITE.search(body)
        if tag:
            cites = [c.strip() for c in tag[1].split(";") if c.strip()]
            claims.append(Claim(number, body[: tag.start()].strip(), cites))
    return claims


def read(path: Path) -> list[Claim]:
    with open(path, "rb") as handle:
        data = handle.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise CogniError(f"{one_line(str(path))} is larger than 1 MB")
    claims = parse(data.decode("utf-8", errors="replace"))
    if len(claims) > MAX_CLAIMS:
        raise CogniError(f"{one_line(str(path))} has more than {MAX_CLAIMS} cited claims")
    return claims


def same(text: str) -> str:
    return " ".join(text.lower().split())


def run_import(store: Store, path: Path, check_only: bool = False) -> int:
    """Store the claims in `path` and print what happened to each. Returns the exit code:
    0 if every claim is stored (or was just stored), 1 if any was refused or, with
    `check_only`, is not stored yet."""
    name = one_line(str(path), 120)
    claims = read(path)
    known = {same(m.text): m.id for m in store.all()}
    tree = store.tree()
    added = skipped = refused = 0
    for claim in claims:
        where = f"{name}:{claim.line}"
        key = same(claim.text)
        try:
            if key in known:
                skipped += 1
                print(f"skipped  {where}  already stored as [{known[key]}]")
                continue
            if not claim.cites:
                raise CogniError("no citation inside [cite: ...]")
            if len(claim.cites) > MAX_CITES:
                raise CogniError(f"more than {MAX_CITES} citations")
            if check_only:  # the same checks as storing, without writing anything
                for cite in claim.cites:
                    parse_citation(tree, cite)
                Store._clean(claim.text)
                added += 1
                print(f"new      {where}  not stored yet: {one_line(claim.text, 80)}")
                continue
            memory = store.remember(claim.text, claim.cites)
            known[key] = memory.id
            added += 1
            print(f"added    {where}  [{memory.id}] {one_line(claim.text, 80)}")
            for warning in memory.warnings:
                print(f"         note: {one_line(warning, 300)}")
        except CogniError as error:
            refused += 1
            print(f"refused  {where}  {one_line(str(error), 300)}")
    if check_only:
        print(f"{added} not stored yet, {skipped} stored, {refused} refused.")
        return 1 if added or refused else 0
    print(f"Imported {added}, skipped {skipped} already stored, refused {refused}.")
    return 1 if refused else 0
