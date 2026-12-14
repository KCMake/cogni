#!/usr/bin/env python3
"""Build one workspace per (session, arm) run for the briefing study (v3).

    make_run_dirs.py --tasks DIR/tasks.private.json --prompts DIR/prompts_T08 \
                     [--study-root study] [--arms none oracle ...] \
                     [--sessions S001 S002 ...] [--append]

For every (session, arm) it creates

    STUDY/runs/<random id>/repo         the repository tree at the new commit, no .git
    STUDY/runs/<random id>/prompt.txt   that arm's prompt, with <<REPO_ROOT>> replaced by
                                        the absolute path of that repo folder

and records `run_id -> session, arm, budget, ...` in STUDY/private/run_map.json, outside
the run folders. A run id is 12 random hex digits and says nothing about the arm.

Disk. The tree of a session is exported once (STUDY/exports/<repo>-<sha12>, shared by every
session of that repository at that commit) and each run folder holds hard links to those
files, so a run costs only its directory entries, not a copy of the files. The files are
made read-only (they are shared). `--copy` makes real copies instead (isolated, costs
sessions x arms x tree size). The disk used is printed (measured from free space).

Closed-book runs (v3.1). If the prompts were rendered at budget 0 (arm none only), the run
folder holds only prompt.txt: there is no repository to read, and no export is made. Its
run map entry has `"budget": 0` and `"repo_dir": null`.

Nothing here stops an agent that ignores its instructions from listing STUDY/runs; the
prompt tells it to stay inside its repo folder.
"""

from __future__ import annotations

import argparse
import os
import random
import secrets
import shutil
import stat
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE),
    str(HERE.parent),
    str(HERE.parent.parent),
    str(HERE.parent.parent.parent / "src"),
]

import make_sessions as ms  # noqa: E402
import render_arms as ra  # noqa: E402
import study_common as sc  # noqa: E402

DEFAULT_ROOT = Path("study")


def free_bytes(path: Path) -> int:
    # shutil.disk_usage works on Windows too (os.statvfs does not exist there); on POSIX it reports
    # the space available to an ordinary user, which is what statvfs's f_bavail * f_frsize was.
    return shutil.disk_usage(path).free


def tree_size(path: Path) -> int:
    total = 0
    for base, _, files in os.walk(path):
        total += sum((Path(base) / f).lstat().st_size for f in files)
    return total


def export_tree(repo: Path, sha: str, dest: Path) -> dict:
    """`git archive`, then drop anything that could hold study data or history."""
    if dest.exists():
        return {"reused": True}
    tmp = dest.with_name(dest.name + ".part")
    shutil.rmtree(tmp, ignore_errors=True)
    ms.export(repo, sha, tmp)
    for extra in (".git", ".cogni"):
        shutil.rmtree(tmp / extra, ignore_errors=True)
    outside = 0
    for base, dirs, files in os.walk(tmp):
        for name in [*dirs, *files]:
            path = Path(base) / name
            if path.is_symlink():
                target = Path(os.path.realpath(path))
                if not target.is_relative_to(tmp.resolve()):
                    path.unlink()  # a link that leaves the tree is dropped
                    outside += 1
    for base, _dirs, files in os.walk(tmp, topdown=False):
        for name in files:
            path = Path(base) / name
            if not path.is_symlink():
                path.chmod(path.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
    tmp.rename(dest)
    return {"reused": False, "links_dropped": outside}


def link_tree(src: Path, dst: Path, copy: bool = False) -> None:
    """A copy of `src` whose files are hard links (or copies) of the originals."""
    for base, dirs, files in os.walk(src):
        rel = Path(base).relative_to(src)
        (dst / rel).mkdir(parents=True, exist_ok=True)
        for name in dirs:
            path = Path(base) / name
            if path.is_symlink():
                os.symlink(os.readlink(path), dst / rel / name)
        dirs[:] = [d for d in dirs if not (Path(base) / d).is_symlink()]
        for name in files:
            path = Path(base) / name
            if path.is_symlink():
                os.symlink(os.readlink(path), dst / rel / name)
            elif copy:
                shutil.copy2(path, dst / rel / name)
            else:
                os.link(path, dst / rel / name)


def new_run_id(rng: random.Random | None, taken: set[str]) -> str:
    while True:
        run_id = f"{rng.getrandbits(48):012x}" if rng else secrets.token_hex(6)
        if run_id not in taken:
            return run_id


def build(
    tasks: dict,
    prompts: Path,
    study_root: Path,
    arms: list[str],
    sessions: list[str] | None,
    repo_paths: dict[str, Path],
    id_seed: int | None = None,
    append: bool = False,
    copy: bool = False,
    map_name: str = "run_map.json",
) -> dict:
    meta = sc.load_json(prompts / "render.json")
    closed_book = meta["budget"] == 0
    if closed_book and arms != ["none"]:
        raise SystemExit("prompts rendered at budget 0 (closed book) exist only for the arm none")
    map_path = study_root / "private" / map_name
    run_map: dict = {}
    if map_path.exists():
        if not append:
            raise SystemExit(f"{map_path} exists; use --append to add runs to it")
        run_map = sc.load_json(map_path)["runs"]
    rng = random.Random(id_seed) if id_seed is not None else None
    taken = set(run_map) | {p.name for p in (study_root / "runs").glob("*")}
    wanted = [s for s in tasks["sessions"] if not sessions or s["session_id"] in sessions]
    before = free_bytes(study_root if study_root.exists() else study_root.parent)
    (study_root / "runs").mkdir(parents=True, exist_ok=True)
    exported: dict[str, Path] = {}
    created = 0
    for s in wanted:
        key = f"{s['repo']}-{s['new_sha'][:12]}"
        if key not in exported and not closed_book:
            exported[key] = study_root / "exports" / key
            export_tree(repo_paths[s["repo"]], s["new_sha"], exported[key])
        for arm in arms:
            template = prompts / "arms" / arm / f"{s['session_id']}.prompt.txt"
            if not template.exists():
                raise SystemExit(f"missing prompt {template}")
            run_id = new_run_id(rng, taken)
            taken.add(run_id)
            run_dir = study_root / "runs" / run_id
            if closed_book:
                run_dir.mkdir(parents=True)
                text = template.read_text(encoding="utf-8")
            else:
                link_tree(exported[key], run_dir / "repo", copy)
                text = template.read_text(encoding="utf-8").replace(
                    ra.REPO_PLACEHOLDER, str(run_dir / "repo")
                )
            (run_dir / "prompt.txt").write_text(text, encoding="utf-8", newline="\n")
            run_map[run_id] = {
                "session_id": s["session_id"],
                "arm": arm,
                "budget": meta["budget"],
                "repo": s["repo"],
                "new_sha": s["new_sha"],
                "repo_dir": None if closed_book else str(run_dir / "repo"),
                "prompt_file": str(run_dir / "prompt.txt"),
            }
            created += 1
    sc.dump_json({"version": sc.VERSION, "runs": run_map}, map_path)
    used = before - free_bytes(study_root)
    report = {
        "runs_created": created,
        "exports": {k: tree_size(v) for k, v in exported.items()},
        "disk_used_bytes": used,
        "map": str(map_path),
    }
    return report


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--tasks", required=True)
    parser.add_argument("--prompts", required=True, help="folder written by render_arms.py")
    parser.add_argument("--study-root", default=str(DEFAULT_ROOT))
    parser.add_argument(
        "--arms", nargs="+", choices=sc.ARMS, help="default: all (none, if budget 0)"
    )
    parser.add_argument("--sessions", nargs="+")
    parser.add_argument("--repo", action="append", default=[], help="NAME=PATH, overrides tasks")
    parser.add_argument("--id-seed", type=int, help="deterministic run ids (tests only)")
    parser.add_argument("--append", action="store_true")
    parser.add_argument("--copy", action="store_true", help="copy files instead of hard links")
    parser.add_argument("--map-name", default="run_map.json")
    args = parser.parse_args(argv)
    tasks = sc.load_tasks(Path(args.tasks))
    repo_paths = {n: Path(m["path"]) for n, m in tasks["meta"]["repos"].items()}
    repo_paths |= {k: Path(v) for k, v in (r.split("=", 1) for r in args.repo)}
    arms = args.arms
    if arms is None:
        closed = sc.load_json(Path(args.prompts) / "render.json")["budget"] == 0
        arms = ["none"] if closed else list(sc.ARMS)
    report = build(
        tasks,
        Path(args.prompts),
        Path(args.study_root),
        arms,
        args.sessions,
        repo_paths,
        args.id_seed,
        args.append,
        args.copy,
        args.map_name,
    )
    mib = 1 << 20
    print(
        f"{report['runs_created']} runs; exports "
        f"{sum(report['exports'].values()) / mib:.1f} MiB; disk used "
        f"{report['disk_used_bytes'] / mib:.1f} MiB; map {report['map']}"
    )


if __name__ == "__main__":
    main()
