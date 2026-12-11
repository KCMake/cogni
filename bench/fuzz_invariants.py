#!/usr/bin/env python3
"""Two promises, checked on random citations from real repositories:

1. A memory is never outdated the moment it is saved.
2. Adding a comment line and a blank line at the top of a file changes nothing.
"""

import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from cogni.detectors import check  # noqa: E402
from cogni.evidence import capture, split_lines  # noqa: E402
from cogni.worktree import WorkTree  # noqa: E402


class Shifted:
    def __init__(self, tree, path):
        self.tree, self.path = tree, path

    def read(self, path):
        source = self.tree.read(path)
        return f"# new comment\n\n{source}" if path == self.path else source

    def python_files(self):
        return self.tree.python_files()


def main(roots, per_repo=1500):
    rng = random.Random(1)
    failures, total, skipped = Counter(), 0, 0
    examples = []
    for root in roots:
        tree = WorkTree(root)
        files = tree.python_files()
        for _ in range(per_repo):
            path = rng.choice(files)
            source = tree.read(path)
            if not source:
                continue
            count = len(split_lines(source))
            start = rng.randint(1, count)
            end = min(count, start + rng.choice([0, 0, 0, 1, 3, 10]))
            try:
                anchor = capture(path, source, start, end, tree=tree)
            except ValueError:
                skipped += 1
                continue
            total += 1
            for name, view in (("fresh", tree), ("shifted", Shifted(tree, path))):
                if not check(anchor, view).trusted:
                    failures[name] += 1
                    if len(examples) < 8:
                        examples.append((name, Path(root).name, path, start, end, anchor.text[:80]))
    outcome = dict(failures) or "none"
    print(f"{total} citations tested, {skipped} rejected as empty, failures: {outcome}")
    for example in examples:
        print("  ", example)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main([Path(p) for p in sys.argv[1:]]))
