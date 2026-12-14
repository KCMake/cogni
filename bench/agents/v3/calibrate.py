#!/usr/bin/env python3
"""Choose the tool-call budget T for the briefing study (v3) from calibration runs.

    calibrate.py GRADED.jsonl --out chosen_T.json [--budgets 2 3 4 6 8]

The input is graded.jsonl (grade.py) of calibration runs on DEVELOPMENT repositories: arms
`none` and `oracle` at several budgets (each row carries its `budget`), and the closed-book
control (arm `none` at budget 0: no tools, the agent answers from memory). The rules, from
the plan, fixed before any result is seen:

    closed book   accuracy of the closed-book control on STALE-target questions must be
                  at most 0.35. If it is higher the stale values are in the model's memory:
                  the design is VOID, no T is chosen, and the reason is printed (v3.1).
    T             the smallest T in the grid such that
                  accuracy of `none`   is in [0.15, 0.60]   and
                  accuracy of `oracle` is at least 0.90

Accuracy is the share of questions answered correctly, all questions pooled (stale-target
and true-target, UNSURE and no answer count as wrong), except where a rule says stale-target.
`plain` and `cogni` rows, if any are in the file, are ignored and never read: T is chosen
without them. A file with no closed-book rows cannot pass: the control is part of the rule.

The default grid of budgets is (2, 3, 4, 6, 8). It was (6, 8, 10, 12) in the first version
of this file and was widened after the first calibration: there the `none` arm answered
about 90% of the questions at T=6 and at T=2, so no budget in the old grid could qualify,
and small budgets had to be tried. The cause was not the budget: the agents reported
answering from memory (the repositories are famous), which v3.1 addresses with a date filter
on the stale targets and with the closed-book control above.

Exit status 0 and `T` set if a budget qualifies and the closed-book control passed; exit
status 3 and `T` null otherwise (then the tasks or the tools are wrong: fix them and
recalibrate on fresh sessions).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BUDGETS = (2, 3, 4, 6, 8)
NONE_RANGE = (0.15, 0.60)
ORACLE_MIN = 0.90
CLOSED_BOOK_MAX_STALE = 0.35


def accuracy(rows: list[dict], arm: str, budget: int) -> tuple[float | None, int]:
    picked = [r for r in rows if r["arm"] == arm and r.get("budget") == budget]
    if not picked:
        return None, 0
    return sum(bool(r["correct"]) for r in picked) / len(picked), len(picked)


def closed_book(rows: list[dict]) -> dict:
    """The closed-book control: arm `none` at budget 0, stale-target questions."""
    picked = [r for r in rows if r["arm"] == "none" and r.get("budget") == 0]
    stale = [r for r in picked if r["stale_target"]]
    if not stale:
        return {
            "stale_questions": 0,
            "stale_accuracy": None,
            "all_accuracy": None,
            "max_stale_accuracy": CLOSED_BOOK_MAX_STALE,
            "passes": False,
            "reason": "no closed-book rows (arm none at budget 0) with stale-target questions: "
            "the control was not run, so the design cannot be shown to be answerable only "
            "from the code",
        }
    acc = sum(bool(r["correct"]) for r in stale) / len(stale)
    passes = acc <= CLOSED_BOOK_MAX_STALE
    return {
        "stale_questions": len(stale),
        "stale_accuracy": acc,
        "all_accuracy": sum(bool(r["correct"]) for r in picked) / len(picked),
        "max_stale_accuracy": CLOSED_BOOK_MAX_STALE,
        "passes": passes,
        "reason": None
        if passes
        else f"closed-book accuracy on stale-target questions is {acc:.2f}, above "
        f"{CLOSED_BOOK_MAX_STALE}: the model knows the current values without the code, so "
        "the questions do not test the notes. The design is void.",
    }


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
    control = closed_book(rows)
    void = not control["passes"]
    return {
        "rule": "closed-book accuracy on stale-target questions <= 0.35, and the smallest T "
        "with none accuracy in [0.15, 0.60] and oracle accuracy >= 0.90",
        "T": None if void else chosen,
        "void": void,
        "void_reason": control["reason"],
        "closed_book": control,
        "table": table,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("graded")
    parser.add_argument("--out", required=True)
    parser.add_argument("--budgets", type=int, nargs="+", default=list(BUDGETS))
    args = parser.parse_args(argv)
    rows = [
        json.loads(line)
        for line in Path(args.graded).read_text(encoding="utf-8").splitlines()
        if line
    ]
    result = choose(rows, tuple(args.budgets))
    Path(args.out).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result))
    if result["void"]:
        print(f"DESIGN VOID: {result['void_reason']}", file=sys.stderr)
        return 3
    if result["T"] is None:
        print("no budget qualifies: do not go on; fix the tasks or tools", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
