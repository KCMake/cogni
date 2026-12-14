"""When did the current value of a fact first take effect? (briefing study v3.1)

For a fact whose value differs between the old commit A and the new commit B, find the last
transition of its value along the first-parent history from A to B: the earliest commit X
such that the fact has B's value at X and at every later commit up to B, and a different
value (or no value) at the commit before X. Facts that changed back and forth are judged by
this last transition. The answer is the commit X, its committer date and timestamp.

The walk is deterministic and needs no model:

1. One `git log --first-parent --name-status -M A..B` gives, for every commit, the files it
   touched and the renames it made.
2. For each file, the path is followed backwards from B to A through those renames; the
   commits that touch the file along the way are the only places its content can change.
   If the path cannot be followed back to its path at A (a delete and re-add, a move that
   git did not see as a rename), the fact is "not traceable" and is dropped when a date
   filter is used. It is never guessed.
3. The file at each of those commits is read (one `git cat-file --batch` call) and the fact
   is derived with the same tree reader as the pool (`facts_v3.derive_tree`), cached by
   blob.

The committer date of a first-parent commit is when that change reached the main line (for
a merge commit, when it was merged).
"""

from __future__ import annotations

import datetime as dt
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE),
    str(HERE.parent),
    str(HERE.parent.parent),
    str(HERE.parent.parent.parent / "src"),
]

import facts_v3 as fv  # noqa: E402
import stalebench as sb  # noqa: E402

LOG_MARK = "\x01"


@dataclass(frozen=True)
class Change:
    commit: str
    timestamp: int
    date: str  # committer date, ISO 8601 with offset


def cutoff_timestamp(date: str) -> int:
    """Start of the given day (YYYY-MM-DD), UTC, as a Unix timestamp."""
    try:
        day = dt.date.fromisoformat(date)
    except ValueError as exc:
        raise SystemExit(f"--changed-after must be a date YYYY-MM-DD, got {date!r}") from exc
    return int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc).timestamp())


class OneFile:
    """Just enough of a snapshot for `facts_v3.derive_tree`: one file."""

    def __init__(self, path: str, text: str):
        self.path, self.text = path, text

    def python_files(self) -> list[str]:
        return [self.path] if sb.is_library(self.path) else []

    def read(self, path: str) -> str | None:
        return self.text if path == self.path else None


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "core.quotepath=off", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    ).stdout


def read_log(
    repo: Path, old_sha: str, new_sha: str
) -> tuple[dict[str, tuple[int, str]], dict[str, dict[str, str | None]]]:
    """(commit -> (timestamp, ISO date), commit -> {path after the commit: path before}).

    `None` as the path before means the commit created the file."""
    text = _git(
        repo,
        "log",
        "--first-parent",
        "--name-status",
        "-M",
        f"--format={LOG_MARK}%H\t%ct\t%cI",
        f"{old_sha}..{new_sha}",
    )
    dates: dict[str, tuple[int, str]] = {}
    touched: dict[str, dict[str, str | None]] = {}
    commit = ""
    for line in text.split("\n"):
        if line.startswith(LOG_MARK):
            commit, ts, iso = line[1:].split("\t")
            # newer git versions print UTC as "Z"; keep one spelling
            iso = iso[:-1] + "+00:00" if iso.endswith("Z") else iso
            dates[commit] = (int(ts), iso)
            touched[commit] = {}
        elif line.strip() and commit:
            parts = line.split("\t")
            status = parts[0]
            if status.startswith("R") and len(parts) == 3:
                touched[commit][parts[2]] = parts[1]
            elif status == "A" and len(parts) == 2:
                touched[commit][parts[1]] = None
            elif status in ("M", "T") and len(parts) == 2:
                touched[commit][parts[1]] = parts[1]
            # D, and anything else, leave no file behind: nothing to follow.
    return dates, touched


def lineage(
    order: list[str], touched: dict[str, dict[str, str | None]], path_new: str, path_old: str
) -> list[tuple[str, str]] | None:
    """[(commit, path of the file after that commit)] for the commits that touch the file,
    latest first, or None if the path cannot be followed back to `path_old`."""
    path, out = path_new, []
    for commit in reversed(order):
        before = touched[commit]
        if path in before:
            out.append((commit, path))
            if before[path] is None:
                return None  # the file was created inside the range
            path = before[path] or path
    return out if path == path_old else None


def cat_files(repo: Path, specs: list[str]) -> dict[str, tuple[str, str] | None]:
    """spec (`commit:path`) -> (blob sha, text), None if the object is missing."""
    if not specs:
        return {}
    run = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "--batch"],
        input="".join(f"{s}\n" for s in specs).encode(),
        capture_output=True,
        check=True,
    )
    data, pos, out = run.stdout, 0, {}
    for spec in specs:
        end = data.index(b"\n", pos)
        head = data[pos:end].split()
        if len(head) == 2 and head[1] == b"missing":
            out[spec] = None
            pos = end + 1
            continue
        size = int(head[2])
        out[spec] = (
            head[0].decode(),
            data[end + 1 : end + 1 + size].decode("utf-8", "replace"),
        )
        pos = end + 1 + size + 1
    return out


def last_transitions(
    repo: Path,
    old_sha: str,
    new_sha: str,
    history: list[str],
    pool: list[fv.Candidate],
    stats: Counter,
) -> None:
    """Set `changed_commit`, `changed_date` and `changed_ts` on every stale candidate of the
    pool whose last transition can be found; count the others in `stats`."""
    stale = [c for c in pool if c.stale]
    if not stale:
        return
    start = history.index(old_sha) + 1
    order = history[start:]
    dates, touched = read_log(repo, old_sha, new_sha)
    if set(dates) != set(order):
        raise SystemExit("git log and rev-list disagree about the first-parent history")
    lineages: dict[tuple[str, str], list[tuple[str, str]] | None] = {}
    for c in stale:
        key = (c.old.path, c.new.path)
        if key not in lineages:
            lineages[key] = lineage(order, touched, c.new.path, c.old.path)
    specs = sorted({f"{commit}:{p}" for lin in lineages.values() if lin for commit, p in lin})
    files = cat_files(repo, specs)
    facts_by_blob: dict[tuple[str, str], dict] = {}

    def value(commit: str, path: str, key: tuple[str, str, str]) -> str | None:
        got = files.get(f"{commit}:{path}")
        if got is None:
            return None
        blob, text = got
        if (blob, path) not in facts_by_blob:
            facts_by_blob[blob, path] = fv.derive_tree(OneFile(path, text))
        fact = facts_by_blob[blob, path].get((key[0], path, key[1], key[2]))
        return None if fact is None else fact.answer

    for c in stale:
        lin = lineages[c.old.path, c.new.path]
        if not lin:
            stats[f"{c.family}: stale, history not traceable"] += 1
            continue
        key = (c.old.family, c.old.qual, c.old.name)
        values = [(commit, value(commit, path, key)) for commit, path in lin]  # latest first
        if values[0][1] != c.new.answer:
            stats[f"{c.family}: stale, value at the new commit not reproduced"] += 1
            continue
        x = values[0][0]
        for commit, v in values:
            if v != c.new.answer:
                break
            x = commit
        ts, iso = dates[x]
        c.changed_commit, c.changed_ts, c.changed_date = x, ts, iso
        stats[f"{c.family}: stale, last transition found"] += 1
