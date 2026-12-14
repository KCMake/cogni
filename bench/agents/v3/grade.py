#!/usr/bin/env python3
"""Grade the runs of the briefing study (v3) mechanically: no model, no judge.

    grade.py --tasks DIR/tasks.private.json --map STUDY/private/run_map.json \
             --results STUDY/results --out graded.jsonl

Reads STUDY/results/<run_id>.json, as handed back by a run:

    {"run_id", "session_id", "arm", "answers": {qid: str}, "tool_calls": int|null,
     "tokens": int|null, "final_text": str}

and writes one row per question to graded.jsonl:

    {"session_id", "qid", "arm", "correct", "unsure", "stale_target", "family",
     "tool_calls", "tokens", "over_budget",
     "run_id", "verdict", "budget"}      (the last three are extras)

How an answer is read (the only thing read is the final text; `answers` is used only if
there is no final text):

  - Lines `ANSWER n: ...` with upper-case ANSWER at the start of a line (leading spaces,
    `>`, `*`, `-` allowed). If a number appears twice, the last one counts.
  - `UNSURE` (any case, backticks and a full stop allowed) is `unsure`: not correct.
  - No line for a question, or text that is not a valid answer for it (normalisation rules
    in study_common.py): `no_answer`: not correct.
  - Otherwise the normalised answer is hashed with the question's salt and compared with
    the stored hash: `correct` or `wrong`.

`over_budget` is true if the run reports more tool calls than its budget; such a run is
still graded (the analysis decides what to do with it). A closed-book run (arm none, budget 0,
v3.1) has no tools: any reported call makes it over budget. Tool calls and tokens come from
the hand-back, and are null if the run could not report them.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]

import study_common as sc  # noqa: E402


def answers_of(result: dict) -> dict[int, str]:
    """`n -> raw text`, from the final text, else from the `answers` dictionary."""
    text = result.get("final_text") or ""
    found = sc.parse_answers(text)
    if found or text.strip():
        return found
    out: dict[int, str] = {}
    for key, raw in (result.get("answers") or {}).items():
        number = str(key).rsplit("-Q", 1)[-1]
        if number.isdigit() and isinstance(raw, str):
            out[int(number)] = raw
    return out


def grade_run(session: dict, result: dict, budget: int | None) -> list[dict]:
    """The graded rows of one run."""
    found = answers_of(result)
    calls = result.get("tool_calls")
    rows = []
    for q in session["questions"]:
        number = int(q["qid"].rsplit("-Q", 1)[1])
        raw = found.get(number)
        verdict = (
            "no_answer"
            if raw is None
            else sc.check_answer(q["family"], raw, q["salt"], q["gold_sha256"])
        )
        rows.append(
            {
                "session_id": session["session_id"],
                "qid": q["qid"],
                "arm": result["arm"],
                "correct": verdict == "correct",
                "unsure": verdict == "unsure",
                "stale_target": q["stale_target"],
                "family": q["family"],
                "tool_calls": calls,
                "tokens": result.get("tokens"),
                "over_budget": bool(calls is not None and budget is not None and calls > budget),
                "run_id": result.get("run_id"),
                "verdict": verdict,
                "budget": budget,
            }
        )
    return rows


def grade_all(tasks: dict, run_map: dict, results_dir: Path) -> tuple[list[dict], dict]:
    sessions = {s["session_id"]: s for s in tasks["sessions"]}
    rows: list[dict] = []
    missing, graded = [], 0
    for run_id, info in sorted(run_map.items()):
        path = results_dir / f"{run_id}.json"
        if not path.exists():
            missing.append(run_id)
            continue
        result = json.loads(path.read_text(encoding="utf-8"))
        if result.get("run_id", run_id) != run_id:
            raise SystemExit(f"{path}: run_id does not match the file name")
        for field in ("session_id", "arm"):
            if result.get(field, info[field]) != info[field]:
                raise SystemExit(f"{path}: {field} does not match the run map")
        result = {**result, "run_id": run_id, "arm": info["arm"]}
        rows += grade_run(sessions[info["session_id"]], result, info.get("budget"))
        graded += 1
    rows.sort(key=lambda r: (r["session_id"], r["arm"], r["qid"]))
    return rows, {"runs_graded": graded, "runs_missing": missing}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--tasks", required=True)
    parser.add_argument("--map", required=True)
    parser.add_argument("--results", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    tasks = sc.load_tasks(Path(args.tasks))
    run_map = sc.load_json(Path(args.map))["runs"]
    rows, info = grade_all(tasks, run_map, Path(args.results))
    Path(args.out).write_text(
        "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8", newline="\n"
    )
    verdicts: dict[str, int] = {}
    for r in rows:
        verdicts[r["verdict"]] = verdicts.get(r["verdict"], 0) + 1
    print(
        json.dumps(
            {
                "rows": len(rows),
                "runs_graded": info["runs_graded"],
                "runs_missing": len(info["runs_missing"]),
                "verdicts": verdicts,
            }
        ),
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
