"""Constants reached by less direct routes, and raises that are swallowed."""

import pytest
from conftest import DictTree

from cogni.detectors import check
from cogni.evidence import capture


def verdict(before, after, cited, path=None):
    path = path or next(iter(before))
    line = next(i for i, text in enumerate(before[path].split("\n"), 1) if cited in text)
    anchor = capture(path, before[path], line, line, tree=DictTree(before))
    return check(anchor, DictTree(after))


def changing(files, path, old, new):
    return files | {path: files[path].replace(old, new)}


INHERITED = {
    "a.py": "class Base:\n    LIMIT = 3\n\n\nclass Child(Base):\n    def f(self, n):\n"
    "        if n > self.LIMIT:\n            raise ValueError\n"
}
IMPORTED_BASE = {
    "a.py": "from base import Base\n\n\nclass Child(Base):\n    def f(self, n):\n"
    "        if n > self.LIMIT:\n            raise ValueError\n",
    "base.py": "class Base:\n    LIMIT = 3\n",
}
MODULE_ATTR = {
    "a.py": "import pkg.config\n\n\ndef f(n):\n    if n > pkg.config.LIMIT:\n        raise ValueError\n",
    "pkg/__init__.py": "",
    "pkg/config.py": "LIMIT = 3\n",
}
STAR = {
    "a.py": "from config import *\n\n\ndef f(n):\n    if n > LIMIT:\n        raise ValueError\n",
    "config.py": "LIMIT = 3\n",
}
UNPACKED = {"a.py": "LO, HI = 1, 10\n\n\ndef f(n):\n    if n > HI:\n        raise ValueError\n"}
BARREL = {
    "a.ts": "import { LIMIT } from './index';\nexport function f(n: number) {\n"
    "  if (n > LIMIT) throw new Error('x');\n}\n",
    "index.ts": "export * from './config';\n",
    "config.ts": "export const LIMIT = 3;\n",
}


@pytest.mark.parametrize(
    ("files", "path", "old", "new"),
    [
        (INHERITED, "a.py", "LIMIT = 3", "LIMIT = 9"),
        (INHERITED, "a.py", "class Child(Base):\n", "class Child(Base):\n    LIMIT = 9\n\n"),
        (IMPORTED_BASE, "base.py", "LIMIT = 3", "LIMIT = 9"),
        (MODULE_ATTR, "pkg/config.py", "LIMIT = 3", "LIMIT = 9"),
        (STAR, "config.py", "LIMIT = 3", "LIMIT = 9"),
        (UNPACKED, "a.py", "1, 10", "1, 99"),
        (BARREL, "config.ts", "LIMIT = 3", "LIMIT = 9"),
    ],
)
def test_change_to_a_constant_reached_indirectly_is_noticed(files, path, old, new):
    result = verdict(
        files, changing(files, path, old, new), "raise" if path.endswith("py") else "throw"
    )
    assert not result.trusted


@pytest.mark.parametrize(
    ("files", "path", "old", "new"),
    [
        (INHERITED, "a.py", "LIMIT = 3", "LIMIT = 3  # items"),
        (IMPORTED_BASE, "base.py", "class Base:", "class Base:\n    OTHER = 1\n"),
        (MODULE_ATTR, "pkg/config.py", "LIMIT = 3", "OTHER = 1\nLIMIT = 3"),
        (STAR, "config.py", "LIMIT = 3", "OTHER = 1\nLIMIT = 3"),
        (UNPACKED, "a.py", "1, 10", "5, 10"),  # the constant that is read did not change
        (BARREL, "config.ts", "LIMIT = 3", "LIMIT = 3;\nexport const OTHER = 1"),
    ],
)
def test_unrelated_edits_stay_verified(files, path, old, new):
    result = verdict(
        files, changing(files, path, old, new), "raise" if path.endswith("py") else "throw"
    )
    assert result.trusted


def test_swallowed_raise_is_noticed():
    before = {"a.py": "def f(x):\n    raise ValueError(x)\n"}
    after = {
        "a.py": "def f(x):\n    with contextlib.suppress(ValueError):\n        raise ValueError(x)\n"
    }
    assert not verdict(before, after, "raise").trusted


def test_suppressing_another_exception_changes_nothing():
    before = {"a.py": "def f(x):\n    raise ValueError(x)\n"}
    after = {"a.py": "def f(x):\n    with suppress(KeyError):\n        raise ValueError(x)\n"}
    assert verdict(before, after, "raise").trusted


def test_inheritance_cycles_do_not_hang():
    files = {
        "a.py": "class A(B):\n    pass\n\n\nclass B(A):\n    def f(self):\n        return self.LIMIT\n"
    }
    assert verdict(files, files, "return").trusted
