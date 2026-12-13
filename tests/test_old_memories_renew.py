"""Memories written by an older Cogni can be confirmed and updated, and one from a newer Cogni is refused.

`confirm` and `update` without new citations re-read the cited code. The facts stored in an old
memory are keyed the way the old Cogni described the code (keyword-only parameters were plain
`param`, a swallowed `raise` was only `caught by X`, ...), so they are compared in that
vocabulary, and the memory that is saved afterwards is written in the current one.
"""

import json
import shutil
from pathlib import Path

import pytest

from cogni.detectors import NEWER_COGNI
from cogni.evidence import DETECTOR_LEVEL, PYTHON, TYPESCRIPT
from cogni.store import CogniError, Store

DATA = Path(__file__).parent / "data"
PROJECTS = ("v3_project", "v4_project")


def _ids(name):
    return sorted(p.stem for p in (DATA / name / ".cogni" / "memories").glob("*.json"))


CASES = [(name, memory_id) for name in PROJECTS for memory_id in _ids(name)]


def _copy(tmp_path, name):
    shutil.copytree(DATA / name, tmp_path / "p")
    return tmp_path / "p"


def _levels(root, memory_id):
    data = json.loads((root / ".cogni" / "memories" / f"{memory_id}.json").read_text())
    return [
        a.get("detector", 0) for a in data["anchors"] if a["path"].endswith(PYTHON + TYPESCRIPT)
    ]


def test_the_fixtures_cover_both_old_levels_and_are_not_current():
    assert len(CASES) == 19
    for name, memory_id in CASES:
        root = DATA / name
        assert max(_levels(root, memory_id), default=0) < DETECTOR_LEVEL


@pytest.mark.parametrize(("name", "memory_id"), CASES)
def test_confirm_renews_an_old_memory_whose_code_still_verifies(tmp_path, name, memory_id):
    root = _copy(tmp_path, name)
    store = Store(root)
    before = store.get(memory_id)
    assert store.verify(before).status == "verified"
    store.confirm(memory_id)
    after = Store(root).get(memory_id)
    assert after.text == before.text
    assert len(after.anchors) == len(before.anchors)
    assert _levels(root, memory_id) == [DETECTOR_LEVEL] * len(_levels(root, memory_id))
    assert Store(root).verify(after).status == "verified"


@pytest.mark.parametrize(("name", "memory_id"), CASES)
def test_update_renews_an_old_memory_whose_code_still_verifies(tmp_path, name, memory_id):
    root = _copy(tmp_path, name)
    store = Store(root)
    store.update(memory_id, store.get(memory_id).text + " (checked)")
    after = Store(root).get(memory_id)
    assert after.text.endswith("(checked)")
    levels = _levels(root, memory_id)
    assert levels == [DETECTOR_LEVEL] * len(levels)
    assert Store(root).verify(after).status == "verified"


def _write(root, source):
    (root / "m.py").write_text(source)
    (root / ".git").mkdir(exist_ok=True)


def _as_version_3(root, memory_id):
    """Rewrite a memory the way Cogni 3 stored it: keyword-only parameters were `param`."""
    path = root / ".cogni" / "memories" / f"{memory_id}.json"
    data = json.loads(path.read_text())
    for anchor in data["anchors"]:
        anchor["facts"] = [[s, k.replace("kwonly ", "param ")] for s, k in anchor["facts"]]
        anchor["guards"] = []
        anchor.pop("detector", None)
    path.write_text(json.dumps(data))


def test_a_version_3_memory_about_a_keyword_only_parameter_can_be_confirmed(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    _write(root, "def f(a, *, timeout=30):\n    return a\n")
    store = Store(root)
    memory = store.remember("f times out after 30 seconds by default", ["m.py:1"])
    assert any(k.startswith("kwonly ") for _, k in memory.anchors[0].facts)
    _as_version_3(root, memory.id)
    store = Store(root)
    assert store.verify(store.get(memory.id)).status == "verified"
    store.confirm(memory.id)
    renewed = Store(root).get(memory.id)
    assert renewed.anchors[0].detector == DETECTOR_LEVEL
    assert any(k.startswith("kwonly ") for _, k in renewed.anchors[0].facts)
    assert Store(root).verify(renewed).status == "verified"


def test_a_really_changed_anchor_still_fails_to_confirm(tmp_path):
    root = _copy(tmp_path, "v3_project")
    api = root / "pkg" / "api.py"
    text = api.read_text()
    assert "timeout" in text
    api.write_text(text.replace("timeout", "deadline"))
    store = Store(root)
    failures = 0
    for memory in store.all():
        if store.verify(memory).status in ("changed", "missing"):
            with pytest.raises(CogniError, match="has changed"):
                store.confirm(memory.id)
            failures += 1
    assert failures


# memories from a newer Cogni ---------------------------------------------------------------


def _newer(root, memory_id, level=99):
    path = root / ".cogni" / "memories" / f"{memory_id}.json"
    data = json.loads(path.read_text())
    for anchor in data["anchors"]:
        anchor["detector"] = level
        anchor["facts"] = [[s, "invented " + k] for s, k in anchor["facts"]]
    path.write_text(json.dumps(data))


def test_a_memory_from_a_newer_cogni_is_unchecked_not_outdated(tmp_path):
    root = _copy(tmp_path, "v4_project")
    memory_id = _ids("v4_project")[0]
    _newer(root, memory_id)
    store = Store(root)
    checked = store.verify(store.get(memory_id))
    assert checked.status == "unparsed"
    assert not checked.outdated
    note = checked.verdicts[0].note
    assert note == NEWER_COGNI.format(99)
    assert "written by a newer Cogni (detector level 99); upgrade to check it" in note
    others = [c for c in store.verify_all() if c.memory.id != memory_id]
    assert others and all(c.status == "verified" for c in others)


def test_confirm_and_update_refuse_a_memory_from_a_newer_cogni(tmp_path):
    root = _copy(tmp_path, "v4_project")
    memory_id = _ids("v4_project")[0]
    _newer(root, memory_id)
    store = Store(root)
    stored = (root / ".cogni" / "memories" / f"{memory_id}.json").read_text()
    with pytest.raises(CogniError, match=r"written by a newer Cogni \(detector level 99\)"):
        store.confirm(memory_id)
    with pytest.raises(CogniError, match=r"written by a newer Cogni \(detector level 99\)"):
        store.update(memory_id, "new wording")
    assert (root / ".cogni" / "memories" / f"{memory_id}.json").read_text() == stored


def test_the_current_level_is_not_treated_as_newer(tmp_path):
    root = tmp_path / "p"
    root.mkdir()
    _write(root, "def f(a):\n    return a\n")
    store = Store(root)
    memory = store.remember("f returns a", ["m.py:2"])
    assert memory.anchors[0].detector == DETECTOR_LEVEL
    assert store.verify(memory).status == "verified"
