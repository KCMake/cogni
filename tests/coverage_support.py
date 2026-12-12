"""Small helpers shared by the tests/test_coverage_*.py files."""

from __future__ import annotations

import textwrap

from cogni.detectors import check
from cogni.evidence import capture


class Files:
    """An in-memory repository: just enough of the tree interface for `check`."""

    def __init__(self, files: dict[str, str]):
        self.files = {p: textwrap.dedent(s).lstrip("\n") for p, s in files.items()}

    def read(self, path):
        return self.files.get(path)

    def code_files(self, like):
        suffix = ".py" if like.endswith(".py") else (".ts", ".tsx")
        return sorted(p for p in self.files if p.endswith(suffix))


def cite(files: dict[str, str] | Files, path: str, needle: str, last: str | None = None):
    """Anchor for the first line containing `needle` (through the line containing `last`)."""
    tree = files if isinstance(files, Files) else Files(files)
    lines = tree.read(path).splitlines()
    first = next(i for i, text in enumerate(lines, 1) if needle in text)
    end = first
    if last is not None:
        end = next(i for i, text in enumerate(lines, 1) if i >= first and last in text)
    return capture(path, tree.read(path), first, end, tree=tree)


def judge(before, after, path, needle, last=None, **options):
    """Cite `needle` in `before`, then check it against `after`."""
    before_tree = before if isinstance(before, Files) else Files(before)
    after_tree = after if isinstance(after, Files) else Files(after)
    return check(cite(before_tree, path, needle, last), after_tree, **options)


def edit(files: dict[str, str], path: str, old: str, new: str) -> dict[str, str]:
    """A copy of `files` where `old` became `new` in `path` (the old text must exist)."""
    dedented = {p: textwrap.dedent(s).lstrip("\n") for p, s in files.items()}
    assert old in dedented[path], f"{old!r} not in {path}"
    return {**dedented, path: dedented[path].replace(old, new)}
