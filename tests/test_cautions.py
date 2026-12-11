"""A check before the cited line can decide whether it runs. Changing one leaves
the cited code as it was, so it is reported as a caution, not as outdated."""

import pytest
from conftest import DictTree

from cogni.detectors import check
from cogni.evidence import Anchor, capture

PY = """def delete(user):
    if not user.is_admin:
        raise PermissionError
    db.delete(user.id)
"""
TS = """export function remove(user: User) {
  if (!user.isAdmin) {
    throw new Error('no')
  }
  db.delete(user.id)
}
"""


def verdict(path, before, after, cited="db.delete"):
    line = next(i for i, text in enumerate(before.split("\n"), 1) if cited in text)
    anchor = capture(path, before, line, line, tree=DictTree({path: before}))
    anchor = Anchor.from_dict(anchor.to_dict())  # as it comes back from disk
    return check(anchor, DictTree({path: after}))


@pytest.mark.parametrize(
    ("path", "before", "old", "new"),
    [
        ("a.py", PY, "    if not user.is_admin:\n        raise PermissionError\n", ""),
        ("a.py", PY, "not user.is_admin", "not user"),
        ("a.py", PY, "    db.delete", "    if user.id in KEEP:\n        return\n    db.delete"),
        ("a.ts", TS, "  if (!user.isAdmin) {\n    throw new Error('no')\n  }\n", ""),
        ("a.ts", TS, "!user.isAdmin", "!user"),
        ("a.ts", TS, "  db.delete", "  if (user.locked) return\n  db.delete"),
    ],
)
def test_changed_early_check_is_a_caution(path, before, old, new):
    result = verdict(path, before, before.replace(old, new))
    assert result.trusted and result.cautions


@pytest.mark.parametrize(
    ("path", "before", "old", "new"),
    [
        ("a.py", PY, "raise PermissionError", "raise PermissionError('admins only')"),
        ("a.py", PY, "    db.delete", "    log(user)\n    db.delete"),
        ("a.py", PY, "def delete(user):\n", "def delete(user):\n    # admins only\n\n"),
        ("a.ts", TS, "throw new Error('no')", "throw new Error('admins only')"),
        ("a.ts", TS, "  db.delete", "  log(user)\n  db.delete"),
    ],
)
def test_other_edits_raise_no_caution(path, before, old, new):
    result = verdict(path, before, before.replace(old, new))
    assert result.trusted and not result.cautions


def test_removed_assert_is_a_caution():
    before = "def f(n):\n    assert n > 0\n    save(n)\n"
    result = verdict("a.py", before, "def f(n):\n    save(n)\n", "save")
    assert result.cautions == ("no longer before it: assert n > 0",)


def test_checks_in_another_function_do_not_count():
    before = "def f():\n    save()\n\ndef g(x):\n    return x\n"
    after = before.replace("    return x", "    if not x:\n        return\n    return x")
    assert not verdict("a.py", before, after, "save").cautions
