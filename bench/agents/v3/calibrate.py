#!/usr/bin/env python3
"""Choose the tool-call budget T for the briefing study (v3) from calibration runs.

    calibrate.py GRADED.jsonl --out chosen_T.json [--budgets 6 8 10 12]

The input is graded.jsonl (grade.py) of calibration runs on DEVELOPMENT repositories, arms
`none` and `oracle`, at several budgets (each row carries its `budget`). The rule, from the
plan, fixed before any result is seen:

    T = the smallest T in {6, 8, 10, 12} such that
        accuracy of `none`   is in [0.15, 0.60]   and
        accuracy of `oracle` is at least 0.90

Accuracy is the share of questions answered correctly, all questions pooled (stale-target
and true-target, UNSURE and no answer count as wrong). `plain` and `cogni` rows, if any are
in the file, are ignored and never read: T is chosen without them.

Exit status 0 and `T` set if a budget qualifies; exit status 3 and `T` null if none does
(then the tasks or the tools are wrong: fix them and recalibrate on fresh sessions).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BUDGETS = (6, 8, 10, 12)
NONE_RANGE = (0.15, 0.60)
ORACLE_MIN = 0.90


def accuracy(rows: list[dict], arm: str, budget: int) -> tuple[float | None, int]:
    picked = [r for r in rows if r["arm"] == arm and r.get("budget") == budget]
    if not picked:
        return None, 0
    return sum(bool(r["correct"]) for r in picked) / len(picked), len(picked)


def choose(rows: list[dict], budgets: tuple[int, ...] = BUDGETS) -> dict:
    table = []
    chosen = None
    for budget in sorted(budgets):
        none, n_none = accuracy(rows, "none", budget)
        oracle, n_oracle = accuracy(rows, "oracle", budget)
        ok = (
            none is not None
            and oracle is not None
            and NONE_RANGE[0] <= none <= NONE_RANGE[1]
            and oracle >= ORACLE_MIN
        )
        table.append(
            {
                "T": budget,
                "none_accuracy": none,
                "none_questions": n_none,
                "oracle_accuracy": oracle,
                "oracle_questions": n_oracle,
                "qualifies": ok,
            }
        )
        if ok and chosen is None:
            chosen = budget
    return {
        "rule": "smallest T with none accuracy in [0.15, 0.60] and oracle accuracy >= 0.90",
        "T": chosen,
        "table": table,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("graded")
    parser.add_argument("--out", required=True)
    parser.add_argument("--budgets", type=int, nargs="+", default=list(BUDGETS))
    args = parser.parse_args(argv)
    rows = [json.loads(line) for line in Path(args.graded).read_text().splitlines() if line]
    result = choose(rows, tuple(args.budgets))
    Path(args.out).write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result))
    if result["T"] is None:
        print("no budget qualifies: do not go on; fix the tasks or tools", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
