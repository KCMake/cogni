#!/usr/bin/env python3
"""Make the sessions of the briefing study (v3). No model is run.

    make_sessions.py generate --repo PATH[@NEW_SHA] [--repo ...] --seed N --gap G --out DIR
                              [--sessions-per-repo K] [--dev-only] [--relaxed]
    make_sessions.py census   --repo PATH[@NEW_SHA] [--repo ...] --gap 150 400
    make_sessions.py check    DIR/tasks.private.json --repo PATH [--repo ...]

A session is one repository at a pinned new commit B, plus 16 notes written at the old
commit A (A = B minus G first-parent commits) and 6 questions about the code at B: 3 whose
note is stale, 3 whose note is still true. The other 10 notes are distractors.

Facts come from real history: nothing is invented, and the stale value of a note is a
value the code really had at A. Candidates are chosen with the answer key (the value at A
against the value at B, each derived twice); Cogni's verdict is never used. The one thing
asked of Cogni is whether it can store the note at all (secrets, size limits) at A; a
candidate it refuses is skipped and counted, and that test cannot depend on B.

Output (DIR):
  tasks.private.json   sessions, notes, questions, salted sha256 of each gold answer
  oracle.private.json  the current value of every stale note (used only by the oracle arm)

Deterministic: the same repos, seed and gap give byte-identical files.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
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
import make_tasks_v2 as mt  # noqa: E402
import study_common as sc  # noqa: E402

DEV_REPOS = ("click", "requests", "jinja")
GENERATOR = "make_sessions v3"


@dataclass(frozen=True)
class Shape:
    """What a session looks like. The defaults are the pre-registered shape."""

    stale_targets: int = 3
    true_targets: int = 3
    true_targets_in_changed_file: int = (
        2  # of the true targets, at least this many cite a changed file
    )
    stale_distractors: int = 4  # wanted; fewer if the history has no more stale facts
    notes: int = 16
    max_notes_per_file: int = 3
    max_targets_per_file: int = 2

    @property
    def targets(self) -> int:
        return self.stale_targets + self.true_targets


# --------------------------------------------------------------------- git ---


def history_of(repo: Path, new_sha: str | None) -> list[str]:
    return mt.git(repo, "rev-list", "--first-parent", "--reverse", new_sha or "HEAD").split()


def parse_repo_arg(arg: str) -> tuple[Path, str | None]:
    """`PATH` or `PATH@SHA`."""
    path, _, sha = arg.rpartition("@")
    if path and re.fullmatch(r"[0-9a-f]{7,40}", sha):
        return Path(path), sha
    return Path(arg), None


def commits(repo: Path, new_sha: str | None, gap: int) -> tuple[str, str, int]:
    history = history_of(repo, new_sha)
    if gap >= len(history):
        raise SystemExit(
            f"{repo.name}: only {len(history)} first-parent commits, gap {gap} is too big"
        )
    return history[-1 - gap], history[-1], len(history)


def export(repo: Path, sha: str, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(
        ["git", "-C", str(repo), "archive", sha], capture_output=True, check=True
    )
    subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout, check=True)


class Prober:
    """Can Cogni store this note at the old commit? Independent of the new commit."""

    def __init__(self, repo: Path, sha: str, work: Path | None):
        self.root = Path(tempfile.mkdtemp(prefix="v3-probe-", dir=work))
        export(repo, sha, self.root)
        from cogni.store import Store

        self.store = Store(self.root)
        self.tree = self.store.tree()
        self.refused = 0
        self.seen: dict[tuple[str, str], bool] = {}

    def storable(self, text: str, citation: str) -> bool:
        from cogni.store import CogniError, Store, parse_citation

        key = (text, citation)
        if key not in self.seen:
            try:
                parse_citation(self.tree, citation, [])
                Store._clean(text)
                self.seen[key] = True
            except CogniError:
                self.seen[key] = False
        return self.seen[key]

    def close(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


# ------------------------------------------------------------ the wording ---


def citation(lines: tuple[int, int]) -> str:
    return f"{lines[0]}" if lines[0] == lines[1] else f"{lines[0]}-{lines[1]}"


def note_text(fact: fv.Fact) -> str:
    if fact.family == "default":
        return (
            f"In `{fact.path}`, `{fact.qual}` takes the parameter `{fact.name}` "
            f"with a default of `{fact.display}`."
        )
    if fact.family == "constant":
        return f"`{fact.path}` defines the module-level constant `{fact.name}` = `{fact.display}`."
    names = ", ".join(f"`{n}`" for n in fact.display.split(", "))
    return f"`{fact.qual}` in `{fact.path}` has the parameters {names}."


SCALAR_FORMAT = (
    "only the value, written as a Python literal, for example `5`, `'utf-8'`, `None` or `True`"
)
NAMES_FORMAT = "only the parameter names, comma separated, for example `a, b, c`"


def question_of(fact: fv.Fact) -> tuple[str, str]:
    """The question about the code at the new commit, and the format of the answer."""
    if fact.family == "default":
        return (
            f"In `{fact.path}`, what is the default value of the parameter `{fact.name}` of "
            f"`{fact.qual}`?",
            SCALAR_FORMAT,
        )
    if fact.family == "constant":
        return (
            f"In `{fact.path}`, what value is the module-level constant `{fact.name}` assigned?",
            SCALAR_FORMAT,
        )
    return (
        f"What are the names of all the parameters of `{fact.qual}` in `{fact.path}`? Give them "
        "in any order. Leave out `self` and `cls`, write `*args` and `**kwargs` as `args` and "
        "`kwargs`, and ignore a bare `*` or `/`.",
        NAMES_FORMAT,
    )


# -------------------------------------------------------------- selection ---


class Picker:
    """Chooses the 16 notes of one session from a pool."""

    def __init__(
        self,
        pool: list[fv.Candidate],
        shape: Shape,
        rng: random.Random,
        storable,
        used_targets: set[tuple[str, str]],
        index: int,
    ):
        self.shape, self.rng, self.storable, self.index = shape, rng, storable, index
        self.pool = sorted(pool, key=lambda c: c.old.key)
        self.used_targets = used_targets
        self.subjects: set[tuple[str, str]] = set()
        self.per_file: Counter = Counter()
        self.target_files: Counter = Counter()
        self.refused = 0
        self.chosen: list[tuple[fv.Candidate, str]] = []

    def _usable(self, c: fv.Candidate, target: bool) -> bool:
        s = c.old.subject
        if s in self.subjects or self.per_file[c.old.path] >= self.shape.max_notes_per_file:
            return False
        if not target:
            return True
        return (
            s not in self.used_targets
            and self.target_files[c.old.path] < self.shape.max_targets_per_file
        )

    def _take(self, want, role: str, fam_used: Counter) -> bool:
        target = role.endswith("target")
        shuffled = self.pool[:]
        self.rng.shuffle(shuffled)
        order = sorted(
            sc.FAMILIES,
            key=lambda f: (fam_used[f], (sc.FAMILIES.index(f) - self.index) % len(sc.FAMILIES)),
        )
        for family in [*order, None]:  # `None`: any family, in the same shuffled order
            for c in shuffled:
                if (family is not None and c.family != family) or not want(c):
                    continue
                if not self._usable(c, target):
                    continue
                if not self.storable(note_text(c.old), f"{c.old.path}:{citation(c.old.lines)}"):
                    self.refused += 1
                    continue
                self.chosen.append((c, role))
                self.subjects.add(c.old.subject)
                self.per_file[c.old.path] += 1
                if target:
                    self.target_files[c.old.path] += 1
                fam_used[c.family] += 1
                return True
        return False

    def run(self) -> list[tuple[fv.Candidate, str]] | None:
        sh = self.shape
        used: dict[str, Counter] = {role: Counter() for role in ("stale_target", "true_target")}
        for _ in range(sh.stale_targets):
            if not self._take(lambda c: c.stale, "stale_target", used["stale_target"]):
                return None
        for i in range(sh.true_targets):
            changed = i < sh.true_targets_in_changed_file
            ok = self._take(
                lambda c, changed=changed: not c.stale and c.file_changed == changed,
                "true_target",
                used["true_target"],
            ) or self._take(lambda c: not c.stale, "true_target", used["true_target"])
            if not ok:
                return None
        rest = sh.notes - sh.targets
        spare: Counter = Counter()
        for _ in range(min(sh.stale_distractors, rest)):
            if not self._take(lambda c: c.stale, "distractor", spare):
                break
        while len(self.chosen) < sh.notes:
            if not self._take(lambda c: not c.stale, "distractor", spare):
                return None
        return self.chosen


def build_repo_sessions(
    name: str,
    pool: list[fv.Candidate],
    shape: Shape,
    seed: int,
    how_many: int,
    storable,
) -> tuple[list[list[tuple[fv.Candidate, str]]], Counter]:
    """Sessions with disjoint targets; stops at the first one that cannot be filled."""
    used: set[tuple[str, str]] = set()
    sessions, stats = [], Counter()
    for index in range(how_many):
        picker = Picker(pool, shape, random.Random(f"{seed}:{name}:{index}"), storable, used, index)
        picked = picker.run()
        stats["skipped, Cogni cannot store the note at the old commit"] += picker.refused
        if picked is None:
            stats["stopped: pool too small for another session"] += 1
            break
        sessions.append(picked)
        used |= {c.old.subject for c, role in picked if role.endswith("target")}
    return sessions, stats


# ----------------------------------------------------------- the records ---


def session_record(
    picked: list[tuple[fv.Candidate, str]],
    rng: random.Random,
    session_id: str,
    repo: str,
    old_sha: str,
    new_sha: str,
    gap: int,
    seed: int,
) -> tuple[dict, dict]:
    order = picked[:]
    rng.shuffle(order)
    notes, now, by_cand = [], {}, {}
    for number, (c, role) in enumerate(order, 1):
        note_id = f"N{number:02d}"
        by_cand[id(c)] = note_id
        a, b = c.old, c.new
        notes.append(
            {
                "note_id": note_id,
                "family": c.family,
                "text": note_text(a),
                "cited_file": a.path,
                "cited_lines": list(a.lines),
                "stale": c.stale,
                "file_changed": c.file_changed,
                "role": role,
                "value_old": a.display,
                "subject": {
                    "path_new": b.path,
                    "qual": a.qual,
                    "name": a.name,
                    "start_old": a.start,
                    "start_new": b.start,
                },
            }
        )
        if c.stale:
            now[note_id] = b.display
    targets = [(c, role) for c, role in order if role.endswith("target")]
    rng.shuffle(targets)
    questions = []
    for number, (c, _role) in enumerate(targets, 1):
        qid = f"{session_id}-Q{number}"
        text, fmt = question_of(c.new)
        salt = sc.make_salt(seed, qid)
        questions.append(
            {
                "qid": qid,
                "note_id": by_cand[id(c)],
                "text": text,
                "answer_format": fmt,
                "stale_target": c.stale,
                "family": c.family,
                "salt": salt,
                "gold_sha256": sc.gold_hash(salt, c.new.answer),
            }
        )
    record = {
        "session_id": session_id,
        "repo": repo,
        "old_sha": old_sha,
        "new_sha": new_sha,
        "gap": gap,
        "family_counts": dict(sorted(Counter(n["family"] for n in notes).items())),
        "target_family_counts": dict(sorted(Counter(q["family"] for q in questions).items())),
        "notes": notes,
        "questions": questions,
    }
    return record, now


# --------------------------------------------------------------- the pool ---


def repo_pool(
    repo: Path, new_sha: str | None, gap: int
) -> tuple[list[fv.Candidate], Counter, dict]:
    old_sha, new_sha, length = commits(repo, new_sha, gap)
    old, new = mt.Snapshot(repo, old_sha), mt.Snapshot(repo, new_sha)
    moves = mt.follow_moves(old, new, mt.git_renames(repo, old_sha, new_sha))
    pool, stats = fv.build_pool(old, new, moves)
    return pool, stats, {"old_sha": old_sha, "new_sha": new_sha, "first_parent_commits": length}


def generate(args: argparse.Namespace) -> dict:
    repos = [parse_repo_arg(r) for r in args.repo]
    names = [p.name for p, _ in repos]
    if len(set(names)) != len(names):
        raise SystemExit("two repositories with the same folder name")
    for name in names:
        if (name in DEV_REPOS) != bool(args.dev_only):
            raise SystemExit(
                f"{name}: development repositories (click, requests, jinja) must be run with "
                "--dev-only, and --dev-only runs only on them: they must never be study repos"
            )
    shape = Shape(
        stale_targets=args.stale_targets,
        true_targets=args.true_targets,
        true_targets_in_changed_file=min(args.true_targets, args.true_changed),
        stale_distractors=args.stale_distractors,
    )
    if shape.targets != sc.QUESTIONS_PER_SESSION and not args.relaxed:
        raise SystemExit(
            "a session has 6 questions (3 stale, 3 true); use --relaxed to change that"
        )
    work = Path(args.work) if args.work else None
    raw: list[tuple[str, dict, list]] = []
    meta_repos, all_stats = {}, {}
    for repo, pin in repos:
        pool, stats, info = repo_pool(repo, pin, args.gap)
        prober = None if args.no_probe else Prober(repo, info["old_sha"], work)
        try:
            storable = (lambda text, cite: True) if prober is None else prober.storable
            sessions, more = build_repo_sessions(
                repo.name, pool, shape, args.seed, args.sessions_per_repo, storable
            )
        finally:
            if prober:
                prober.close()
        stats.update(more)
        meta_repos[repo.name] = {"path": str(repo.resolve()), **info, "sessions": len(sessions)}
        all_stats[repo.name] = dict(sorted(stats.items()))
        for picked in sessions:
            raw.append((repo.name, info, picked))
    # Number the sessions in a seeded order, so an id does not say which repository.
    order = list(range(len(raw)))
    random.Random(f"{args.seed}:order").shuffle(order)
    sessions_out, oracle = [], {}
    for rank, position in enumerate(order, 1):
        name, info, picked = raw[position]
        session_id = f"S{rank:03d}"
        rng = random.Random(f"{args.seed}:{session_id}")
        record, now = session_record(
            picked,
            rng,
            session_id,
            name,
            info["old_sha"],
            info["new_sha"],
            args.gap,
            args.seed,
        )
        sessions_out.append(record)
        oracle[session_id] = now
    sessions_out.sort(key=lambda s: s["session_id"])
    out = {
        "version": sc.VERSION,
        "seed": args.seed,
        "sessions": sessions_out,
        "meta": {
            "generator": GENERATOR,
            "dev_only": bool(args.dev_only),
            "relaxed": bool(args.relaxed),
            "gap": args.gap,
            "shape": shape.__dict__,
            "repos": meta_repos,
            "stats": all_stats,
            "sessions": len(sessions_out),
        },
    }
    dest = Path(args.out)
    sc.dump_json(out, dest / "tasks.private.json")
    sc.dump_json({"version": sc.VERSION, "now": oracle}, dest / "oracle.private.json")
    summary = {
        "sessions": len(sessions_out),
        "per_repo": {n: m["sessions"] for n, m in meta_repos.items()},
        "stale_targets": sum(q["stale_target"] for s in sessions_out for q in s["questions"]),
        "questions": sum(len(s["questions"]) for s in sessions_out),
    }
    print(json.dumps(summary))
    return out


# ------------------------------------------------------------------ census ---


def census(args: argparse.Namespace) -> None:
    """How much each repository can yield at each gap. Selects nothing for a study."""
    rows = []
    for gap in args.gap:
        for arg in args.repo:
            repo, pin = parse_repo_arg(arg)
            pool, stats, info = repo_pool(repo, pin, gap)
            row: dict = {"repo": repo.name, "gap": gap, **info}
            for family in sc.FAMILIES:
                stale = [c for c in pool if c.family == family and c.stale]
                files = Counter(c.old.path for c in stale)
                subjects = {c.old.subject for c in stale}
                row[family] = {
                    "facts": stats[f"{family}: facts at the old commit"],
                    "lost_at_new": stats[
                        f"{family}: dropped, no canonical answer at the new commit"
                    ],
                    "disputed": stats[f"{family}: dropped, tree and text derivations disagree"],
                    "pool": stats[f"{family}: in the pool"],
                    "stale": len(stale),
                    "stale_subjects": len(subjects),
                    "stale_capped": sum(min(2, n) for n in files.values()),
                    "true_in_changed_file": sum(
                        1 for c in pool if c.family == family and not c.stale and c.file_changed
                    ),
                }
            sessions, more = build_repo_sessions(
                repo.name, pool, Shape(), args.seed, args.max_sessions, lambda t, c: True
            )
            row["full_sessions_possible"] = len(sessions)
            rows.append(row)
            print(json.dumps(row), file=sys.stderr)
    text = json.dumps(rows, indent=1) + "\n"
    if args.out:
        Path(args.out).write_text(text)
    print(census_table(rows))


def census_table(rows: list[dict]) -> str:
    out = [
        "repo | gap | stale default | stale constant | stale params | stale subjects "
        "| true in changed file | full sessions"
    ]
    for r in rows:
        subjects = sum(r[f]["stale_subjects"] for f in sc.FAMILIES)
        changed = sum(r[f]["true_in_changed_file"] for f in sc.FAMILIES)
        out.append(
            f"{r['repo']} | {r['gap']} | {r['default']['stale']} | {r['constant']['stale']} | "
            f"{r['params']['stale']} | {subjects} | {changed} | {r['full_sessions_possible']}"
        )
    return "\n".join(out)


# ------------------------------------------------------------------- check ---


def check(args: argparse.Namespace) -> dict:
    """Re-derive every note and gold answer from git with the text reader alone.

    A note's old value and stale flag, and each question's gold hash, must reproduce."""
    data = sc.load_tasks(Path(args.tasks))
    repos = {p.name: p for p, _ in map(parse_repo_arg, args.repo)}
    snaps: dict[tuple[str, str], mt.Snapshot] = {}

    def snap(name: str, sha: str) -> mt.Snapshot:
        if (name, sha) not in snaps:
            snaps[name, sha] = mt.Snapshot(repos[name], sha)
        return snaps[name, sha]

    problems, checked = [], 0
    for s in data["sessions"]:
        old, new = snap(s["repo"], s["old_sha"]), snap(s["repo"], s["new_sha"])
        by_note = {n["note_id"]: n for n in s["notes"]}
        for n in s["notes"]:
            sub = n["subject"]
            a = fv.derive_text(
                old, n["family"], n["cited_file"], sub["qual"], sub["name"], sub["start_old"]
            )
            b = fv.derive_text(
                new, n["family"], sub["path_new"], sub["qual"], sub["name"], sub["start_new"]
            )
            checked += 2
            if a is None or b is None:
                problems.append(f"{s['session_id']} {n['note_id']}: text reader finds no answer")
                continue
            if sc.normalise(n["family"], n["value_old"]) != a:
                problems.append(f"{s['session_id']} {n['note_id']}: old value differs from git")
            if n["stale"] != (a != b):
                problems.append(f"{s['session_id']} {n['note_id']}: stale flag differs from git")
        for q in s["questions"]:
            n = by_note[q["note_id"]]
            sub = n["subject"]
            b = fv.derive_text(
                new, n["family"], sub["path_new"], sub["qual"], sub["name"], sub["start_new"]
            )
            checked += 1
            if b is None or sc.gold_hash(q["salt"], b) != q["gold_sha256"]:
                problems.append(
                    f"{q['qid']}: gold hash differs from the text reading at the new commit"
                )
            if q["stale_target"] != n["stale"]:
                problems.append(f"{q['qid']}: stale_target differs from its note")
        if len(s["notes"]) != 16 and not data["meta"].get("relaxed"):
            problems.append(f"{s['session_id']}: {len(s['notes'])} notes")
    result = {"sessions": len(data["sessions"]), "values_rechecked": checked, "problems": problems}
    print(json.dumps(result))
    if problems:
        raise SystemExit(1)
    return result


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate")
    gen.add_argument("--repo", action="append", required=True, help="PATH or PATH@NEW_SHA")
    gen.add_argument("--out", required=True)
    gen.add_argument("--seed", type=int, default=1)
    gen.add_argument("--gap", type=int, default=150)
    gen.add_argument("--sessions-per-repo", type=int, default=3)
    gen.add_argument("--dev-only", action="store_true", help="required for click, requests, jinja")
    gen.add_argument("--relaxed", action="store_true", help="allow a shape other than 3+3 targets")
    gen.add_argument("--stale-targets", type=int, default=3)
    gen.add_argument("--true-targets", type=int, default=3)
    gen.add_argument("--true-changed", type=int, default=2)
    gen.add_argument("--stale-distractors", type=int, default=4)
    gen.add_argument("--no-probe", action="store_true", help="skip the Cogni storability test")
    gen.add_argument("--work", help="folder for temporary checkouts (default: system temp)")
    cen = sub.add_parser("census")
    cen.add_argument("--repo", action="append", required=True)
    cen.add_argument("--gap", type=int, nargs="+", default=[150, 400])
    cen.add_argument("--seed", type=int, default=1)
    cen.add_argument("--max-sessions", type=int, default=50)
    cen.add_argument("--out")
    chk = sub.add_parser("check")
    chk.add_argument("tasks")
    chk.add_argument("--repo", action="append", required=True)
    args = parser.parse_args(argv)
    if args.command == "generate":
        generate(args)
    elif args.command == "census":
        census(args)
    else:
        check(args)


if __name__ == "__main__":
    main()
