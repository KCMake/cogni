#!/usr/bin/env python3
"""How long does `cogni check` take when many cited files are gone?

Builds a synthetic repository of small Python files, saves memories that cite
some of them, then deletes or moves those files so that every memory has to look
through the rest of the repository for its code. Prints how long one check run
takes. No network, no benchmark data; a few thousand files take a few seconds.

    python bench/perf_check.py --files 3000 --memories 50
    python bench/perf_check.py --files 3000 --memories 50 --dump verdicts.json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from cogni.store import Store  # noqa: E402

TEMPLATE = '''"""Module {i}."""

LIMIT_{i} = {i}
RETRIES = {n}


class Widget{i}:
    """A small class, one of many."""

    timeout = {n}

    def __init__(self, name, size={n}):
        self.name = name
        self.size = size

    def run(self, data, retries=RETRIES):
        if not data:
            raise ValueError("no data")
        for attempt in range(retries):
            if attempt > {n}:
                break
        return len(data) + self.size

    def handle_{i}(self, request, limit=LIMIT_{i}):
        if request is None:
            return None
        total = 0
        for part in request:
            total += part * limit
        return total

    def close(self):
        self.name = None


def helper_{i}(value, scale={n}):
    if value < 0:
        raise ValueError("negative")
    return value * scale
'''


def build(root: Path, files: int) -> list[str]:
    """Write `files` modules under `root`; return their paths, relative."""
    paths = []
    for i in range(files):
        path = f"pkg{i // 50}/mod{i}.py"
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(TEMPLATE.format(i=i, n=i % 7 + 2), encoding="utf-8")
        paths.append(path)
    return paths


def remember_and_remove(root: Path, paths: list[str], memories: int, names: str = "mixed") -> Store:
    """Save one memory per chosen file, then delete or move that file.

    With `names="mixed"`, a third of the files are deleted after citing a rarely
    used name, a third are deleted after citing a method name that every module has
    (so every module is a candidate and must be parsed), and a third are moved to a
    new path, which `cogni check` should find. `"unique"` cites only rare names.
    """
    store = Store(root)
    step = max(1, len(paths) // memories)
    chosen = paths[::step][:memories]
    for k, path in enumerate(chosen):
        i = int(path.rsplit("mod", 1)[1].split(".")[0])
        common = names == "mixed" and k % 3 == 1
        symbol = f"Widget{i}.run" if common else f"Widget{i}.handle_{i}"
        store.remember(f"{path} {symbol} behaves as written", [f"{path}::{symbol}"])
    for k, path in enumerate(chosen):
        if k % 3 == 2:
            target = root / "moved" / Path(path).name
            target.parent.mkdir(exist_ok=True)
            shutil.move(str(root / path), target)
        else:
            (root / path).unlink()
    return store


def summary(store: Store) -> list[dict]:
    """Everything a check reports, in a form that can be compared between versions."""
    out = []
    for item in store.verify_all():
        out.append(
            {
                "text": item.memory.text,
                "status": item.status,
                "verdicts": [
                    [v.status, v.path, v.lines, [list(x) for x in v.lost], list(v.cautions)]
                    for v in item.verdicts
                ],
            }
        )
    return out


def prepare(
    directory: Path, files: int, memories: int, git: bool = True, names: str = "mixed"
) -> Store:
    directory.mkdir(parents=True, exist_ok=True)
    if git:
        subprocess.run(["git", "init", "-q", str(directory)], check=True)
    paths = build(directory, files)
    return remember_and_remove(directory, paths, memories, names)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--files", type=int, default=3000)
    ap.add_argument("--memories", type=int, default=50)
    ap.add_argument("--repeat", type=int, default=3, help="timed runs, each in a fresh process")
    ap.add_argument("--dump", help="write the verdicts here, to compare two versions")
    ap.add_argument("--keep", help="build in this folder and keep it")
    ap.add_argument("--names", choices=("mixed", "unique"), default="mixed")
    ap.add_argument("--no-git", action="store_true", help="walk the folder instead of git ls-files")
    ap.add_argument("--_time", metavar="DIR", help=argparse.SUPPRESS)
    args = ap.parse_args()

    if args._time:  # child: one timed check run of an existing repository
        store = Store(Path(args._time))
        start = time.perf_counter()
        results = store.verify_all()
        print(f"{time.perf_counter() - start:.3f}")
        print(json.dumps(sorted(r.status for r in results)), file=sys.stderr)
        return

    parent = Path(args.keep) if args.keep else Path(tempfile.mkdtemp(prefix="cogni-perf-"))
    root = parent / "repo"
    try:
        store = prepare(root, args.files, args.memories, git=not args.no_git, names=args.names)
        if args.dump:
            Path(args.dump).write_text(json.dumps(summary(store), indent=1), encoding="utf-8")
        times = []
        for _ in range(args.repeat):
            out = subprocess.run(
                [sys.executable, __file__, "--_time", str(root)],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env={
                    **os.environ,
                    "PYTHONPATH": str(Path(__file__).resolve().parent.parent / "src"),
                },
            )
            times.append(float(out.stdout.split()[0]))
        statuses = json.loads(out.stderr.strip().splitlines()[-1])
        counts = {s: statuses.count(s) for s in sorted(set(statuses))}
        n = len(statuses)
        print(f"{args.files} files, {n} memories {counts}")
        print(f"verify_all: best {min(times):.2f}s, runs {[round(t, 2) for t in times]}")
        print(f"            {min(times) / max(n, 1) * 1000:.0f} ms per memory")
    finally:
        if not args.keep:
            shutil.rmtree(parent, ignore_errors=True)


if __name__ == "__main__":
    main()
