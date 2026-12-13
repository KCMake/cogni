#!/usr/bin/env python3
"""Small helpers of `run.sh` (kept in Python so that they can be tested).

    gh api repos/OWNER/NAME | set4_tools.py prefilter --lang ts [--cap 2026-12-12]
        reads GitHub's repository JSON on stdin, prints one line, exits 0 when every hard filter
        that public metadata can decide holds and 3 when one fails (the line says which)
    set4_tools.py next-reserve LANG --repos repos.txt --work DIR
        prints the first reserve of LANG that may replace a drawn project, or nothing

The filters are the ones in bench/PREREGISTRATION-v6-set4.md (licence, stars, activity, size,
language, archived/fork). The commit count of filter 4 needs the clone and is done by run.sh.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

PERMISSIVE = {
    "MIT",
    "MIT-0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "Apache-2.0",
    "ISC",
    "0BSD",
    "Unlicense",
}
MIN_STARS = 4500
MAX_SIZE_KB = 400_000
RECENT_DAYS = 60
LANGUAGE = {"py": "Python", "ts": "TypeScript", "js": "JavaScript", "go": "Go"}


def failures(meta: dict, lang: str, cap: dt.date) -> list[str]:
    """Which hard filters (numbers as in the pre-registration) the metadata fails."""
    bad: list[str] = []
    licence = (meta.get("license") or {}).get("spdx_id")
    if licence not in PERMISSIVE:
        bad.append(f"2 licence {licence}")
    stars = meta.get("stargazers_count")
    if not isinstance(stars, int) or stars < MIN_STARS:
        bad.append(f"3 stars {stars}")
    pushed = str(meta.get("pushed_at") or "")[:10]
    try:
        last = dt.date.fromisoformat(pushed)
    except ValueError:
        bad.append(f"4 pushed_at {pushed!r}")
    else:
        if last < cap - dt.timedelta(days=RECENT_DAYS):
            bad.append(f"4 last push {pushed}")
    size = meta.get("size")
    if not isinstance(size, int) or size >= MAX_SIZE_KB:
        bad.append(f"5 size {size} KB")
    if meta.get("language") != LANGUAGE[lang]:
        bad.append(f"6 language {meta.get('language')}")
    if meta.get("archived"):
        bad.append("7 archived")
    if meta.get("fork"):
        bad.append("7 fork")
    return bad


def summary(meta: dict) -> str:
    licence = (meta.get("license") or {}).get("spdx_id")
    return (
        f"language={meta.get('language')} licence={licence} stars={meta.get('stargazers_count')} "
        f"size_kb={meta.get('size')} pushed={str(meta.get('pushed_at'))[:10]} "
        f"archived={meta.get('archived')} fork={meta.get('fork')}"
    )


def read_repos(path: Path) -> list[tuple[str, str, str]]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 3:
            out.append((parts[0], parts[1], parts[2]))
    return out


def next_reserve(
    repos: list[tuple[str, str, str]], lang: str, attempted: list[str], filter_failed: list[str]
) -> str | None:
    """The first reserve of `lang` not tried yet, allowed only while the number of reserves
    already tried is below the number of projects of `lang` that failed a filter."""
    mine = [(slug, role) for lg, slug, role in repos if lg == lang]
    failed = [s for s, _ in mine if s in filter_failed]
    tried = [s for s, role in mine if role.startswith("reserve") and s in attempted]
    if len(tried) >= len(failed):
        return None
    for slug, role in mine:
        if role.startswith("reserve") and slug not in attempted:
            return slug
    return None


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    pf = sub.add_parser("prefilter")
    pf.add_argument("--lang", required=True, choices=sorted(LANGUAGE))
    pf.add_argument("--cap", default="2026-12-12", help="cap date, YYYY-MM-DD")
    nr = sub.add_parser("next-reserve")
    nr.add_argument("lang", choices=sorted(LANGUAGE))
    nr.add_argument("--repos", required=True, type=Path)
    nr.add_argument("--work", required=True, type=Path)
    args = ap.parse_args(argv)
    if args.cmd == "prefilter":
        try:
            meta = json.load(sys.stdin)
        except json.JSONDecodeError:
            print("FILTER no metadata (the repository does not resolve)")
            return 3
        bad = failures(meta, args.lang, dt.date.fromisoformat(args.cap))
        print(("FILTER " + "; ".join(bad) if bad else "PASS") + " | " + summary(meta))
        return 3 if bad else 0
    repos = read_repos(args.repos)
    attempted = [x.split()[0] for x in _lines(args.work / "attempted.txt") if x.split()]
    failed = [
        x.split()[0] for x in _lines(args.work / "skipped.txt") if x.split()[1:2] == ["FILTER"]
    ]
    pick = next_reserve(repos, args.lang, attempted, failed)
    if pick:
        print(pick)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
