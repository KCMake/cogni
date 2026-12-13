"""Seeded draw of the study repositories for agent study v3.

Uses ONLY the table of Python repositories in ``bench/agents/STAGE0-RESULTS.md`` whose
last column starts with ``yes`` (the 19 qualifying repositories) and their pinned new
commits. Nothing else (no result counts, no model output) influences the draw.

The draw is a pure function of the seed and the repository names:

* every repository gets the key sha256("<seed>:repo:<owner/name>") and the repositories
  are sorted by that key (independent of the table order and of the Python version);
* the first ``--main-repos`` are the main-study repositories, the next ``--pilot-repos``
  the pilot repositories (never used in the main study), the rest are the reserve, used
  strictly in this order if a drawn repository cannot supply its sessions (the generator
  reports why; the replacement is recorded in the report);
* each session gets a gap of 150 or 400 first-parent commits: sessions are ranked by
  sha256("<seed>:gap:<stage>:<k>") and the first half gets 150, the second half 400
  (so the split is exactly balanced within each stage).

Usage:
    python choose_repos.py --seed SEED [--table PATH] [--out draw.json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

DEFAULT_TABLE = Path(__file__).resolve().parent.parent / "STAGE0-RESULTS.md"
GAPS = (150, 400)


def parse_table(text: str) -> list[dict[str, str]]:
    """Rows of the Stage 0 repository table: Python rows marked ``yes`` in the last column."""
    out: list[dict[str, str]] = []
    for line in text.splitlines():
        if not line.startswith("| py |"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 7:
            continue
        lang, repo, sha, study = cells[0], cells[1], cells[2], cells[-1]
        if lang != "py":
            continue
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            continue
        if not re.fullmatch(r"[0-9a-f]{12}", sha):
            continue
        if study.lower().startswith("yes"):
            out.append({"repo": repo, "new_sha12": sha})
    return out


def _key(seed: int, *parts: object) -> str:
    return hashlib.sha256(":".join([str(seed), *map(str, parts)]).encode()).hexdigest()


def assign_gaps(seed: int, stage: str, n: int) -> list[int]:
    """Gap per session index 0..n-1; exactly balanced between the two gap values."""
    ranked = sorted(range(n), key=lambda k: _key(seed, "gap", stage, k))
    gaps = [0] * n
    for rank, k in enumerate(ranked):
        gaps[k] = GAPS[0] if rank < n // 2 else GAPS[1]
    return gaps


def draw(
    table_text: str,
    seed: int,
    *,
    main_repos: int = 8,
    sessions_per_main_repo: int = 3,
    pilot_repos: int = 3,
    sessions_per_pilot_repo: int = 2,
) -> dict[str, Any]:
    rows = parse_table(table_text)
    need = main_repos + pilot_repos
    if len(rows) < need:
        raise ValueError(f"only {len(rows)} qualifying repositories, need {need}")
    if len({r["repo"] for r in rows}) != len(rows):
        raise ValueError("duplicate repository in the table")
    order = sorted(rows, key=lambda r: _key(seed, "repo", r["repo"]))
    main = order[:main_repos]
    pilot = order[main_repos:need]
    reserve = order[need:]

    def with_sessions(repos: list[dict[str, str]], per: int, stage: str) -> list[dict[str, Any]]:
        gaps = assign_gaps(seed, stage, len(repos) * per)
        res = []
        for i, r in enumerate(repos):
            sess = [{"session_index": i * per + j, "gap": gaps[i * per + j]} for j in range(per)]
            res.append({**r, "sessions": sess})
        return res

    return {
        "seed": seed,
        "table_file": "bench/agents/STAGE0-RESULTS.md",
        "table_sha256": hashlib.sha256(table_text.encode()).hexdigest(),
        "n_qualifying": len(rows),
        "main": with_sessions(main, sessions_per_main_repo, "main"),
        "pilot": with_sessions(pilot, sessions_per_pilot_repo, "pilot"),
        "reserve": reserve,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Seeded repository draw for agent study v3")
    ap.add_argument("--seed", type=int, required=True, help="written in the pre-registration")
    ap.add_argument("--table", default=str(DEFAULT_TABLE))
    ap.add_argument("--main-repos", type=int, default=8)
    ap.add_argument("--sessions-per-main-repo", type=int, default=3)
    ap.add_argument("--pilot-repos", type=int, default=3)
    ap.add_argument("--sessions-per-pilot-repo", type=int, default=2)
    ap.add_argument("--out", help="write JSON here (default: stdout)")
    args = ap.parse_args(argv)
    text = Path(args.table).read_text(encoding="utf-8")
    result = draw(
        text,
        args.seed,
        main_repos=args.main_repos,
        sessions_per_main_repo=args.sessions_per_main_repo,
        pilot_repos=args.pilot_repos,
        sessions_per_pilot_repo=args.sessions_per_pilot_repo,
    )
    payload = json.dumps(result, indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(payload, encoding="utf-8")
    else:
        sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
