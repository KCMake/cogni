#!/usr/bin/env python3
"""A check on JavaScript that uses no answer key: does layout matter to Cogni?

Every file is re-emitted by the TypeScript printer (new layout, no comments, semicolons added).
Then up to 40 random one-line citations per file are made on the original and checked against
the re-emitted file. Each should still be VERIFIED. Cogni's own check is the only judge, so
this shows that layout and comments do not matter, not that the facts are the right ones.

    NODE_PATH=node_modules python bench/js_invariants.py path/to/clone [more clones...]
"""

from __future__ import annotations

import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from cogni.detectors import check  # noqa: E402
from cogni.evidence import capture, parse_file, split_lines  # noqa: E402


class Files:
    def __init__(self, files: dict[str, str]):
        self.files = files

    def read(self, path: str) -> str | None:
        return self.files.get(path)

    def code_files(self, like: str) -> list[str]:
        return sorted(self.files)


def main() -> None:
    paths: list[str] = []
    for clone in sys.argv[1:]:
        out = subprocess.run(
            ["git", "-C", clone, "ls-files", "*.js", "*.mjs", "*.cjs", "*.jsx"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        ).stdout.split()
        paths += [str(Path(clone, p)) for p in out if not p.endswith(".min.js")]
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder, "printed.json")
        subprocess.run(
            ["node", str(Path(__file__).with_name("js_reprint.js")), "strip", str(target)],
            input=json.dumps(paths),
            text=True,
            encoding="utf-8",
            check=True,
        )
        printed = json.loads(target.read_text(encoding="utf-8"))
    rng = random.Random(1)
    total = flagged = 0
    for path, new in printed.items():
        old = Path(path).read_text(encoding="utf-8", errors="replace")
        before, after = parse_file("x.js", old), parse_file("x.js", new)
        if before is None or after is None:
            continue
        lines = split_lines(old)
        rows = sorted(
            {u.start for u in before.units if u.start == u.end and lines[u.start - 1].strip()}
        )
        rng.shuffle(rows)
        for row in rows[:40]:
            anchor = capture("x.js", old, row, row)
            if not anchor.facts:
                continue
            total += 1
            if not check(anchor, Files({"x.js": new})).trusted:
                flagged += 1
                print(f"{path}:{row}: {lines[row - 1].strip()[:80]}")
    print(f"{total} citations in {len(printed)} files, {flagged} no longer verified")


if __name__ == "__main__":
    main()
