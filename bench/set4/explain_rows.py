#!/usr/bin/env python3
"""Recover the claim behind rows of a StaleBench run (for the audit and the list of misses).

The rows do not store the claim (file, symbol, fact). The benchmark is deterministic, so this
runs the same replay again on the same clone and records every claim the grader is asked about:
`Truth.__call__` is called once per claim and horizon, and each call yields three rows (exact,
padded, whole-symbol) in that order. It checks that what it reproduces matches the stored rows
(same count, and the same repository, base, horizon, kind, style and strict verdict row by row)
before it writes anything, and refuses to write otherwise.

    explain_rows.py LANG CLONE ROWS --ids FILE --out claims.jsonl

LANG   py, ts, js or go (the benchmark script used)
CLONE  the repository at its pinned head, in a directory named as in the run (OWNER__NAME):
       git clone https://github.com/OWNER/NAME OWNER__NAME
       git -C OWNER__NAME checkout -q -B bench-head SHA
ROWS   the repository's NAME.rows.jsonl (or .gz) from the run
--ids  JSONL with a `row_id` per line (`repo#index`, as in the report's -audit-sample.jsonl and
       -misses.jsonl), or `--all`; rows of other repositories are ignored
"""

from __future__ import annotations

import argparse
import gzip
import importlib
import json
import sys
from pathlib import Path
from typing import Any

BENCH = Path(__file__).resolve().parent.parent
MODULES = {"py": "stalebench", "ts": "stalebench_ts", "js": "stalebench_js", "go": "stalebench_go"}
STYLES = ("exact", "padded", "whole-symbol")


def load_rows(path: Path) -> list[dict[str, Any]]:
    data = path.read_bytes()
    if path.suffix == ".gz":
        data = gzip.decompress(data)
    return [json.loads(x) for x in data.decode("utf-8").splitlines() if x]


def replay(lang: str, clone: Path, bases=8, horizons=(25, 100, 400), per_kind=25, seed=0):
    """The rows of a fresh run and, for each call of the grader, the claim it was asked about."""
    sys.path.insert(0, str(BENCH))
    sys.path.insert(0, str(BENCH.parent / "src"))
    module = importlib.import_module(MODULES[lang])
    recorded: list[dict[str, Any]] = []
    original = module.Truth.__call__

    def spy(self, claim):
        recorded.append(claim)
        return original(self, claim)

    module.Truth.__call__ = spy
    try:
        rows = module.run_repo(clone, bases, list(horizons), per_kind, seed)
    finally:
        module.Truth.__call__ = original
    return rows, recorded


def check(
    stored: list[dict[str, Any]], rows: list[dict[str, Any]], claims: list[dict[str, Any]]
) -> None:
    if len(stored) != len(rows):
        raise SystemExit(f"the replay gives {len(rows)} rows, the stored file has {len(stored)}")
    if len(rows) != len(STYLES) * len(claims):
        raise SystemExit(
            f"{len(claims)} grader calls for {len(rows)} rows: the row layout is not as assumed"
        )
    for i, (a, b) in enumerate(zip(stored, rows)):
        for field in ("repo", "base", "horizon", "kind", "style", "true"):
            if a[field] != b[field]:
                raise SystemExit(
                    f"row {i}: {field} differs ({a[field]!r} stored, {b[field]!r} replayed)"
                )
        if b["style"] != STYLES[i % 3] or claims[i // 3]["kind"] != b["kind"]:
            raise SystemExit(f"row {i}: does not match its claim")


def explain(stored, claims, wanted: set[str] | None) -> list[dict[str, Any]]:
    out = []
    for i, row in enumerate(stored):
        rid = f"{row['repo']}#{i}"
        if wanted is not None and rid not in wanted:
            continue
        claim = claims[i // 3]
        out.append(
            {
                "row_id": rid,
                "repo": row["repo"],
                "base": row["base"],
                "horizon": row["horizon"],
                "kind": row["kind"],
                "style": row["style"],
                "strict_true": row["true"],
                "flagged": row["flag"].get("cogni"),
                "path": claim.get("path"),
                "qual": claim.get("qual"),
                "fact": claim.get("fact"),
                "lines": [claim.get("start"), claim.get("end")],
            }
        )
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("lang", choices=sorted(MODULES))
    ap.add_argument("clone", type=Path)
    ap.add_argument("rows", type=Path)
    ap.add_argument("--ids", type=Path)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    if bool(args.ids) == args.all:
        ap.error("give --ids FILE or --all")
    stored = load_rows(args.rows)
    if {r["repo"] for r in stored} != {args.clone.name}:
        raise SystemExit(
            f"the rows are of {sorted({r['repo'] for r in stored})}, the clone is {args.clone.name}"
        )
    rows, claims = replay(args.lang, args.clone)
    check(stored, rows, claims)
    wanted = None
    if args.ids:
        wanted = {
            json.loads(x)["row_id"]
            for x in args.ids.read_text(encoding="utf-8").splitlines()
            if x.strip()
        }
    result = explain(stored, claims, wanted)
    args.out.write_text(
        "".join(json.dumps(r, default=list) + "\n" for r in result), encoding="utf-8"
    )
    print(f"{len(result)} rows explained for {args.clone.name}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
