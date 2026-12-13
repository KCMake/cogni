#!/usr/bin/env python3
"""Before and after following renames, from StaleBench rows.

`python bench/rename_report.py rows.jsonl [more rows] [--base earlier-rows.jsonl]`

Every row was produced with both `cogni-no-renames` (the answer before renames were followed)
and `cogni` (now), so the two columns come from the same checks. Two answer keys are used:

- strict: the key StaleBench always used. A claim about `get` is false once `get` has another
  name, so a followed rename counts as a missed stale memory under it.
- rename-aware: strict, or the cited symbol has a *pure rename* that the key found with code
  that does not import Cogni (an identical syntax tree under another name for Python, identical
  compiler facts for TypeScript; for constants, the one new constant of the scope with the same
  value), and the claim holds there.

With `--base`, the rows of a run of the unmodified detector are compared flag by flag with the
`cogni-no-renames` flags, to show that the control really is the old behaviour.
"""

from __future__ import annotations

import gzip
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path


def load(path: str) -> list[dict]:
    data = Path(path).read_bytes()
    if path.endswith(".gz"):
        data = gzip.decompress(data)
    return [json.loads(line) for line in data.decode().splitlines() if line]


def rename_true(row: dict) -> bool:
    pure = row["cogni"].get("pure_rename")
    return row["true"] or bool(pure and pure["holds"])


def similar_true(row: dict) -> bool:
    """Strict, or a pure rename, or the line-similar rename the key found holds the claim."""
    near = row["cogni"].get("similar_rename")
    return rename_true(row) or bool(near and near["holds"])


def tally(rows: list[dict], detector: str, key) -> list[int]:
    c = [0, 0, 0, 0]  # caught, missed, false alarm, correctly quiet
    for r in rows:
        stale, flag = not key(r), r["flag"][detector]
        c[(0 if flag else 1) if stale else (2 if flag else 3)] += 1
    return c


def rates(c: list[int]) -> tuple[float, float]:
    tp, fn, fp, tn = c
    return tp / (tp + fn) if tp + fn else float("nan"), fp / (fp + tn) if fp + tn else float("nan")


def interval(rows: list[dict], detector: str, key, rounds: int = 1000):
    groups = defaultdict(list)
    for r in rows:
        groups[r["repo"], r["base"]].append(r)
    parts = [tally(g, detector, key) for g in groups.values()]
    rng = random.Random(0)
    draws = [
        rates([sum(col) for col in zip(*rng.choices(parts, k=len(parts)))]) for _ in range(rounds)
    ]
    out = []
    for i in range(2):
        values = sorted(d[i] for d in draws if d[i] == d[i])
        out.append((values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]))
    return out


def line(rows, detector, key, label):
    c = tally(rows, detector, key)
    caught, alarm = rates(c)
    (c_lo, c_hi), (a_lo, a_hi) = interval(rows, detector, key)
    return (
        f"| {label} | {caught:.2%} [{c_lo:.2%}, {c_hi:.2%}] ({c[0]}/{c[0] + c[1]}) | "
        f"{alarm:.2%} [{a_lo:.2%}, {a_hi:.2%}] ({c[2]}/{c[2] + c[3]}) |"
    )


def summary(rows: list[dict], title: str) -> None:
    print(f"\n### {title}: {len(rows)} checks\n")
    for name, key in (
        ("strict key", lambda r: r["true"]),
        ("rename-aware key (pure rename)", rename_true),
        ("rename-aware key (pure or line-similar rename)", similar_true),
    ):
        print(f"{name}\n")
        print("| Detector | Outdated caught [95% CI] | False alarms [95% CI] |")
        print("|---|---|---|")
        print(line(rows, "cogni-no-renames", key, "before (cogni-no-renames)"))
        print(line(rows, "cogni", key, "after (cogni)"))
        print()


def flips(rows: list[dict]) -> None:
    """Rows the detector used to flag and no longer flags (or the reverse)."""
    gone = [r for r in rows if r["flag"]["cogni-no-renames"] and not r["flag"]["cogni"]]
    new = [r for r in rows if not r["flag"]["cogni-no-renames"] and r["flag"]["cogni"]]
    print(f"OUTDATED turned into trusted: {len(gone)}   trusted turned into OUTDATED: {len(new)}")
    if not gone:
        return
    by = Counter(r["cogni"]["how"] for r in gone)
    print("  by how it was found:", dict(by))
    renamed = [r for r in gone if "rename" in r["cogni"]["how"]]
    print(f"  MOVED by rename (OUTDATED before): {len(renamed)}")
    kinds = Counter(r["kind"] for r in renamed)
    print("    claim kinds:", dict(kinds))
    print(
        "    the key (strict) calls them still true:",
        sum(r["true"] for r in renamed),
        "| rename-aware key calls them still true:",
        sum(rename_true(r) for r in renamed),
        "| a pure rename was found by the key:",
        sum(1 for r in renamed if r["cogni"].get("pure_rename")),
    )
    print(
        "    an independent line-similar rename exists:",
        sum(1 for r in renamed if r["cogni"].get("similar_rename")),
        "| and it is the place Cogni named:",
        sum(1 for r in renamed if r["cogni"].get("similar_rename", {}).get("same_place")),
    )
    held = Counter(r["cogni"].get("holds_there") for r in renamed)
    print("    the claim holds at the place Cogni pointed to (key's own check):", dict(held))
    wrong = [r for r in renamed if not r["cogni"].get("holds_there")]
    print(f"    followed although the claim does not hold there: {len(wrong)}")
    others = [r for r in gone if "rename" not in r["cogni"]["how"]]
    if others:
        print(
            "  imported back / git-moved file:",
            len(others),
            "| strict key says still true:",
            sum(r["true"] for r in others),
        )
    stale = [r for r in new]
    if stale:
        print("  newly flagged rows (should be none):", len(stale))


def changed_with_rename(rows: list[dict]) -> None:
    both = [r for r in rows if r["cogni"]["status"] == "changed" and "rename" in r["cogni"]["how"]]
    print(f"OUTDATED with the rename named in the answer: {len(both)}")


def check_base(rows: list[dict], base: list[dict]) -> None:
    if len(rows) != len(base):
        print(f"--base has {len(base)} rows, this run {len(rows)}: not comparable")
        return
    differs = sum(a["flag"]["cogni-no-renames"] != b["flag"]["cogni"] for a, b in zip(rows, base))
    print(f"rows where cogni-no-renames differs from the unmodified detector: {differs}")
    others = sum(
        a["flag"][n] != b["flag"][n]
        for a, b in zip(rows, base)
        for n in b["flag"]
        if not n.startswith("cogni")
    )
    print(f"flag differences in the baselines (file-hash, line-search, ...): {others}")


def main(argv: list[str]) -> None:
    base = None
    if "--base" in argv:
        i = argv.index("--base")
        base = load(argv[i + 1])
        del argv[i : i + 2]
    rows = [r for path in argv for r in load(path)]
    exact = [r for r in rows if r["style"] == "exact"]
    summary(exact, "exact citations")
    for style in ("padded", "whole-symbol"):
        summary([r for r in rows if r["style"] == style], f"{style} citations")
    for repo in sorted({r["repo"] for r in rows}):
        mine = [r for r in rows if r["repo"] == repo and r["style"] == "exact"]
        b, a = (rates(tally(mine, d, lambda r: r["true"])) for d in ("cogni-no-renames", "cogni"))
        print(
            f"{repo}: caught {b[0]:.2%} -> {a[0]:.2%}, false alarms {b[1]:.2%} -> {a[1]:.2%} "
            f"(strict, exact)"
        )
    print("\nAll citation styles together:")
    flips(rows)
    changed_with_rename(rows)
    if base is not None:
        check_base(rows, base)


if __name__ == "__main__":
    main(sys.argv[1:])
