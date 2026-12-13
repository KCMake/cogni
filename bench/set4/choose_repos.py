#!/usr/bin/env python3
"""Seeded draw of the set 4 repositories (bench/PREREGISTRATION-v6-set4.md).

The candidates and the excluded repositories are read from two marked tables in the
pre-registration; nothing else influences the draw (no metadata, no code, no results).

The draw is a pure function of the seed and the names:

* every candidate gets the key sha256("<seed>:set4:<lang>:<owner/name lower-case>");
* the candidates of one language are sorted by that key, ascending;
* the first N (default 5) are the drawn repositories, the rest are the reserves, used strictly
  in this order when a drawn repository fails a hard filter on public metadata (see the document).

The script also refuses to run when a candidate is an excluded repository, matched by full name
or by bare name (so a renamed owner does not slip through), when a name is listed twice, or when
a language has fewer candidates than the minimum.

Usage:
    python bench/set4/choose_repos.py --seed SEED [--doc PATH] [--json OUT] [--repos-file OUT]
    python bench/set4/choose_repos.py --check            # validate the tables, draw nothing
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DEFAULT_DOC = HERE.parent / "PREREGISTRATION-v6-set4.md"

LANGS = ("py", "ts", "js", "go")
DRAWN = {"py": 5, "ts": 5, "js": 5, "go": 5}
MINIMUM = {"py": 18, "ts": 18, "js": 16, "go": 16}

ROW = re.compile(
    r"^\|\s*(py|ts|js|go|x)\s*\|\s*(\*|[A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)\s*\|\s*(.*?)\s*\|\s*$"
)
MARKS = {
    "candidates": ("<!-- candidates:start -->", "<!-- candidates:end -->"),
    "excluded": ("<!-- excluded:start -->", "<!-- excluded:end -->"),
}


def _section(text: str, name: str) -> str:
    start, end = MARKS[name]
    if start not in text or end not in text:
        raise ValueError(f"the document has no {name} table between {start} and {end}")
    return text.split(start, 1)[1].split(end, 1)[0]


def parse_doc(text: str) -> tuple[dict[str, list[str]], list[tuple[str, str]]]:
    """Candidates per language (owner/name) and excluded repositories (owner/name, reason)."""
    candidates: dict[str, list[str]] = {lang: [] for lang in LANGS}
    for line in _section(text, "candidates").splitlines():
        m = ROW.match(line.strip())
        if m and m.group(1) in LANGS:
            if m.group(2) == "*":
                raise ValueError(f"a candidate needs an owner: {line.strip()}")
            candidates[m.group(1)].append(f"{m.group(2)}/{m.group(3)}")
    excluded: list[tuple[str, str]] = []
    for line in _section(text, "excluded").splitlines():
        m = ROW.match(line.strip())
        if m and m.group(1) == "x":
            excluded.append((f"{m.group(2)}/{m.group(3)}", m.group(4)))
    return candidates, excluded


def tables_sha256(text: str) -> str:
    """Hash of the two tables only, so that adding the draw result to the document keeps it."""
    both = _section(text, "candidates") + "\n" + _section(text, "excluded")
    return hashlib.sha256(both.encode("utf-8")).hexdigest()


def validate(
    candidates: dict[str, list[str]],
    excluded: list[tuple[str, str]],
    minimum: dict[str, int] | None = None,
) -> list[str]:
    """Problems found; an empty list means the tables can be drawn from."""
    minimum = MINIMUM if minimum is None else minimum
    problems: list[str] = []
    full = {name.lower() for name, _ in excluded}
    bare = {name.lower().split("/", 1)[1] for name, _ in excluded}
    seen: dict[str, str] = {}
    for lang in LANGS:
        names = candidates.get(lang, [])
        if len(names) < minimum.get(lang, 0):
            problems.append(f"{lang}: {len(names)} candidates, at least {minimum[lang]} needed")
        for name in names:
            low = name.lower()
            if low in seen:
                problems.append(f"{name} is listed twice ({seen[low]} and {lang})")
            seen[low] = lang
            if low in full:
                problems.append(f"{name} ({lang}) is an excluded repository")
            elif low.split("/", 1)[1] in bare:
                problems.append(f"{name} ({lang}) has the bare name of an excluded repository")
    if len({n.lower() for n, _ in excluded}) != len(excluded):
        problems.append("a repository is listed twice in the excluded table")
    return problems


def _key(seed: int, lang: str, name: str) -> str:
    return hashlib.sha256(f"{seed}:set4:{lang}:{name.lower()}".encode()).hexdigest()


def draw(
    candidates: dict[str, list[str]], seed: int, drawn: dict[str, int] | None = None
) -> dict[str, Any]:
    """Per language: the drawn repositories and the reserves, both in order."""
    drawn = DRAWN if drawn is None else drawn
    out: dict[str, Any] = {"seed": seed, "languages": {}}
    for lang in LANGS:
        names = candidates.get(lang, [])
        if len(names) < drawn[lang]:
            raise ValueError(f"{lang}: {len(names)} candidates, {drawn[lang]} to draw")
        order = sorted(names, key=lambda n: _key(seed, lang, n))
        out["languages"][lang] = {
            "drawn": order[: drawn[lang]],
            "reserve": order[drawn[lang] :],
            "keys": {n: _key(seed, lang, n) for n in order},
        }
    return out


def repos_file(result: dict[str, Any]) -> str:
    """`lang owner/name role` lines, roles `drawn` and `reserve1`, `reserve2`, ..."""
    lines = []
    for lang in LANGS:
        entry = result["languages"][lang]
        lines += [f"{lang} {name} drawn" for name in entry["drawn"]]
        lines += [f"{lang} {name} reserve{i}" for i, name in enumerate(entry["reserve"], 1)]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Seeded repository draw for set 4")
    ap.add_argument("--seed", type=int, help="written in the pre-registration")
    ap.add_argument("--doc", default=str(DEFAULT_DOC))
    ap.add_argument("--json", help="write the full result here")
    ap.add_argument("--repos-file", help="write `lang owner/name role` lines here")
    ap.add_argument("--check", action="store_true", help="only validate the tables")
    args = ap.parse_args(argv)
    text = Path(args.doc).read_text(encoding="utf-8")
    candidates, excluded = parse_doc(text)
    problems = validate(candidates, excluded)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    if args.check:
        counts = ", ".join(f"{lang} {len(candidates[lang])}" for lang in LANGS)
        print(f"ok: candidates {counts}; {len(excluded)} excluded repositories")
        return 0
    if args.seed is None:
        ap.error("--seed is required unless --check is given")
    result = draw(candidates, args.seed)
    result["tables_sha256"] = tables_sha256(text)
    payload = json.dumps(result, indent=2) + "\n"
    if args.json:
        Path(args.json).write_text(payload, encoding="utf-8")
    if args.repos_file:
        Path(args.repos_file).write_text(repos_file(result), encoding="utf-8")
    if not args.json and not args.repos_file:
        sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
