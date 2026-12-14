#!/usr/bin/env python3
"""Two checks of the Go reader on real Go code, independent of any answer key.

reformat  Cite random lines, write each file again with a different layout (go/printer raw
          format, every token on one line, a new line after every token Go allows one after;
          comments are dropped), and check that every citation is still verified. Layout must
          change nothing.
mutate    Change one token on a cited line (a number plus one, `==` to `!=`, `<` to `<=`,
          `&&` to `||`, a string, a type, `nil`) and check that the citation is no longer
          verified.

Usage: python bench/go_invariants.py reformat|mutate DIR_OR_GO_FILES...
Needs the Go toolchain (it builds `go_truth` for the re-layout) and the Go grammar.
"""

from __future__ import annotations

import random
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

from stalebench_go import build_truth  # noqa: E402

from cogni import golang  # noqa: E402
from cogni.detectors import check  # noqa: E402
from cogni.evidence import capture, split_lines  # noqa: E402

STYLES = ("raw", "crush", "spread")
MUTATIONS = [
    ("number+1", re.compile(r"(?<![\w.\"'])(\d+)(?![\w.\"'])"), lambda m: str(int(m[1]) + 1)),
    ("== to !=", re.compile(r"=="), lambda m: "!="),
    ("!= to ==", re.compile(r"!="), lambda m: "=="),
    ("< to <=", re.compile(r" < "), lambda m: " <= "),
    ("> to >=", re.compile(r" > "), lambda m: " >= "),
    ("&& to ||", re.compile(r"&&"), lambda m: "||"),
    ("string", re.compile(r'"([A-Za-z ]{2,})"'), lambda m: f'"{m[1]}x"'),
    ("nil to false", re.compile(r"\bnil\b"), lambda m: "false"),
    ("string to int", re.compile(r"\bstring\b"), lambda m: "int"),
    ("bool to string", re.compile(r"\bbool\b"), lambda m: "string"),
]


class Files:
    def __init__(self, files: dict[str, str]):
        self.files = files

    def read(self, path):
        return self.files.get(path)

    def code_files(self, like):
        return sorted(self.files)


def go_files(args: list[str]) -> dict[str, str]:
    paths: list[Path] = []
    for arg in args:
        root = Path(arg)
        paths += sorted(root.rglob("*.go")) if root.is_dir() else [root]
    out = {}
    for path in paths:
        if path.name.endswith("_test.go") or "testdata" in path.parts or "vendor" in path.parts:
            continue
        try:
            out[path.as_posix()] = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
    return out


def relayout(source: str, style: str, binary: Path) -> str | None:
    done = subprocess.run(
        [str(binary), "-reformat", style],
        input=source,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return done.stdout if done.returncode == 0 and golang.parse(done.stdout) else None


def reformat(files: dict[str, str], per_file: int, seed: int) -> int:
    binary = build_truth()
    rng = random.Random(seed)
    views = {
        style: {p: r for p, s in files.items() if (r := relayout(s, style, binary)) is not None}
        for style in STYLES
    }
    tree = Files(files)
    total, bad, shown = 0, Counter(), 0
    for path, source in files.items():
        if not all(path in views[style] for style in STYLES):
            continue
        lines = split_lines(source)
        rows = [i for i, line in enumerate(lines, 1) if line.strip()]
        rng.shuffle(rows)
        for row in rows[:per_file]:
            anchor = capture(path, source, row, row, tree=tree)
            if not anchor.facts:
                continue
            total += 1
            for style in STYLES:
                verdict = check(anchor, Files({**files, path: views[style][path]}))
                if not verdict.trusted:
                    bad[style] += 1
                    if shown < 10:
                        shown += 1
                        print(f"  {style}: {path}:{row} {lines[row - 1].strip()[:70]!r}")
    used = sum(all(p in views[style] for style in STYLES) for p in files)
    print(
        f"{total} citations in {used} of {len(files)} files (the rest could not be laid out "
        f"again); not verified after a new layout: {dict(bad) or 'none'}"
    )
    return 1 if bad else 0


def mutate(files: dict[str, str], seed: int) -> int:
    rng = random.Random(seed)
    tree = Files(files)
    tried, caught, missed = Counter(), Counter(), []
    for path, source in files.items():
        lines = split_lines(source)
        for row, line in enumerate(lines, 1):
            if not line.strip() or line.strip().startswith("//"):
                continue
            for name, pattern, change in MUTATIONS:
                found = pattern.search(line)
                if not found or "//" in line[: found.start()] or rng.random() > 0.5:
                    continue
                new = lines[:]
                new[row - 1] = line[: found.start()] + change(found) + line[found.end() :]
                text = "\n".join(new) + "\n"
                if golang.parse(text) is None:
                    continue
                anchor = capture(path, source, row, row, tree=tree)
                if not anchor.facts:
                    continue
                tried[name] += 1
                if check(anchor, Files({**files, path: text})).trusted:
                    missed.append((name, path, row, line.strip()[:70]))
                else:
                    caught[name] += 1
    for name in tried:
        print(f"  {name}: {caught[name]} of {tried[name]} no longer verified")
    print(
        f"{sum(caught.values())} of {sum(tried.values())} mutated citations are no longer verified"
    )
    for item in missed[:10]:
        print("  still verified:", item)
    return 1 if missed else 0


def main() -> int:
    if len(sys.argv) < 3 or sys.argv[1] not in ("reformat", "mutate") or not golang.available():
        print(__doc__)
        return 2
    files = go_files(sys.argv[2:])
    if sys.argv[1] == "reformat":
        return reformat(files, per_file=60, seed=2)
    return mutate(files, seed=4)


if __name__ == "__main__":
    sys.exit(main())
