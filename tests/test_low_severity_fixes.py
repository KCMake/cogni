"""Low-severity review fixes: wording, edge cases and non-ASCII memory files."""

import json
import sys

import pytest
from conftest import DictTree

from cogni import evidence, render
from cogni.detectors import check
from cogni.evidence import Anchor, capture
from cogni.store import Store
from cogni.worktree import MAX_BYTES, WorkTree


def verdict(path, before, after, cited):
    line = next(i for i, text in enumerate(before.split("\n"), 1) if cited in text)
    anchor = capture(path, before, line, line, tree=DictTree({path: before}))
    anchor = Anchor.from_dict(anchor.to_dict())  # as it comes back from disk
    return check(anchor, DictTree({path: after}))


BODY = "    def f(self):\n        db.delete(1)\n"


def cls(header, before=""):
    return f"{before}class A{header}:\n{BODY}"


# (1) metaclass spellings -------------------------------------------------------


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (cls("(with_metaclass(Meta, B))"), cls("(B, metaclass=Meta)")),
        (cls("(six.with_metaclass(Meta, B))"), cls("(B, metaclass=Meta)")),
        (cls("(B, metaclass=Meta)"), cls("(with_metaclass(Meta, B))")),
        (cls("(B)", "@six.add_metaclass(Meta)\n"), cls("(B, metaclass=Meta)")),
        (cls("(B, metaclass=Meta)"), cls("(B)", "@add_metaclass(Meta)\n")),
        (cls("(with_metaclass(m.Meta, B), C)"), cls("(B, C, metaclass=m.Meta)")),
    ],
)
def test_the_same_metaclass_spelled_differently_is_not_a_caution(old, new):
    result = verdict("a.py", old, new, "db.delete")
    assert result.trusted and not result.cautions


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (cls("(with_metaclass(Meta, B))"), cls("(B, metaclass=Other)")),
        (cls("(with_metaclass(Meta, B))"), cls("(B, metaclass=Meta, frozen=True)")),
        (cls("(B, metaclass=Meta)"), cls("(B, metaclass=Other)")),
    ],
)
def test_a_different_metaclass_is_still_a_caution(old, new):
    result = verdict("a.py", old, new, "db.delete")
    assert result.trusted and len(result.cautions) == 1
    assert result.cautions[0].startswith("class options of A")


def test_adding_a_class_option_says_added_not_changed():
    result = verdict("a.py", cls("(B)"), cls("(B, metaclass=Meta)"), "db.delete")
    assert result.cautions == ("class options of A added: metaclass=Meta",)


def test_changing_a_class_option_still_says_was_and_now():
    result = verdict("a.py", cls("(B, x=1)"), cls("(B, x=2)"), "db.delete")
    assert result.cautions == ("class options of A changed: was x=1; now x=2",)


# (2) swallowing wording -----------------------------------------------------------

LOGGED = (
    "def f(u):\n    try:\n        db.delete(u)\n    except Exception:\n        log.exception('x')\n"
)
PLAIN = "def f(u):\n    db.delete(u)\n"


def test_swallow_caution_does_not_claim_the_failure_is_silent():
    result = verdict("a.py", PLAIN, LOGGED, "db.delete")
    (caution,) = result.cautions
    assert "silent" not in caution
    assert caution.endswith("so errors raised here are now caught and may be hidden")


def test_typescript_swallow_caution_wording():
    before = "function f(u) {\n  db.delete(u)\n}\n"
    after = "function f(u) {\n  try {\n    db.delete(u)\n  } catch (e) {\n    log(e)\n  }\n}\n"
    result = verdict("a.ts", before, after, "db.delete")
    (caution,) = result.cautions
    assert "silent" not in caution and "may be hidden" in caution


# (3) a file that grew past 1 MB ------------------------------------------------------


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    return Store()


def test_a_file_that_grows_past_1_mb_is_unchecked_not_missing(store):
    (store.root / "a.py").write_text("def f(retries=3):\n    return retries\n")
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    (store.root / "a.py").write_text(
        "def f(retries=3):\n    return retries\n" + "# x\n" * MAX_BYTES
    )
    item = store.verify(store.get(memory.id))
    assert item.status == "unparsed" and not item.outdated
    assert "file is larger than 1 MB; cannot check" in item.verdicts[0].note
    (store.root / "a.py").unlink()  # really gone: still outdated
    assert store.verify(store.get(memory.id)).status == "missing"


def test_a_plain_text_citation_in_a_file_that_grows_past_1_mb_is_unchecked(store):
    (store.root / "a.txt.py").write_text("# only a comment\n")
    memory = store.remember("a note", ["a.txt.py:1"])
    (store.root / "a.txt.py").write_text("# only a comment\n" + "# x\n" * MAX_BYTES)
    assert store.verify(store.get(memory.id)).status == "unparsed"


# (4) the line-numbers advice -----------------------------------------------------------


def test_line_number_advice_only_when_the_cited_file_is_the_broken_one(store):
    (store.root / "config.py").write_text("TIMEOUT = 30\n")
    (store.root / "a.py").write_text(
        "from config import TIMEOUT\n\n\ndef get(t=TIMEOUT):\n    return t\n"
    )
    memory = store.remember("get uses the default timeout", ["a.py::get(t)"])
    (store.root / "config.py").write_text("TIMEOUT = 30\nclass (:\n")
    note = store.verify(store.get(memory.id)).verdicts[0].note
    assert "config.py does not parse" in note
    assert "cite line numbers" not in note
    (store.root / "config.py").write_text("TIMEOUT = 30\n")
    (store.root / "a.py").write_text("def get(t=TIMEOUT:\n    return t\n")  # now the cited file
    note = store.verify(store.get(memory.id)).verdicts[0].note
    assert "a.py does not parse" in note and "cite line numbers" in note


# (5) deeply nested file ------------------------------------------------------------------


def test_a_deeply_nested_file_is_not_called_a_syntax_error():
    source = "x = " + "+".join(["1"] * 200_000) + "\n"  # 400 KB; one 200,000-term expression
    note = evidence.cannot_parse("big.py", source)
    if sys.version_info >= (3, 11):  # RecursionError is raised and caught
        assert "too deeply nested to analyse" in note
        assert "too deeply nested to analyse" in evidence.cannot_parse("big.py", source, "3.99")
    else:  # CPython 3.10 would crash on this file, so it is never handed to ast.parse
        assert "cannot read safely" in note and "3.11" in note
    assert "syntax" not in note
    assert evidence.parse_file("big.py", source) is None
    ordinary = evidence.cannot_parse("a.py", "def f(:\n")
    assert "syntax error" in ordinary


def test_before_3_11_a_large_file_is_not_parsed(monkeypatch):
    """On a Python that can crash on deep nesting, big sources are refused, whatever the version."""
    monkeypatch.setattr(evidence, "_before_3_11", lambda: True)
    big = "x = 1\n" * (evidence.OLD_PYTHON_PARSE_LIMIT // 6 + 10)
    assert len(big) > evidence.OLD_PYTHON_PARSE_LIMIT
    assert evidence.parse_file("big.py", big) is None
    assert "cannot read safely" in evidence.cannot_parse("big.py", big)
    assert evidence.parse_file("small.py", "x = 1\n") is not None
    monkeypatch.setattr(evidence, "_before_3_11", lambda: False)
    assert evidence.parse_file("big.py", big + "y = 2\n") is not None  # (results are cached)


def test_before_3_11_a_large_file_is_unparsed_not_changed(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    small = "def f(a):\n    return a + 1\n"
    (tmp_path / "m.py").write_text(small)
    store = Store(tmp_path)
    store.remember("f adds one", ["m.py:1-2"])
    (tmp_path / "m.py").write_text(small + "# pad\n" * 40_000)
    monkeypatch.setattr(evidence, "_before_3_11", lambda: True)
    results = store.verify_all()
    assert [r.status for r in results] == ["unparsed"]
    assert "cannot read safely" in results[0].verdicts[0].note


# (6) the file list -------------------------------------------------------------------------


def test_the_file_list_is_refreshed_when_a_snapshot_starts(tmp_path):
    (tmp_path / "a.py").write_text("a = 1\n")
    tree = WorkTree(tmp_path)
    assert tree.code_files("a.py") == ["a.py"]
    (tmp_path / "b.py").write_text("b = 1\n")
    assert tree.code_files("a.py") == ["a.py"]  # remembered, as the docstring says
    assert "until the" in (WorkTree.__doc__ or "") and "snapshot" in (WorkTree.__doc__ or "")
    with tree.snapshot():
        assert tree.code_files("a.py") == ["a.py", "b.py"]


# (8) the unparseable-file warning survives recall output --------------------------------------


def test_the_advice_in_the_unparseable_warning_is_not_cut_off(store):
    folder = "a_rather_long_folder_name/" * 4
    (store.root / folder).mkdir(parents=True)
    path = f"{folder}module_with_a_long_name.py"
    (store.root / path).write_text("def f(retries=3:\n    return retries\n")
    memory = store.remember("retries default to 3", [f"{path}:1-2"])
    message = render.saved(memory)
    assert message.rstrip().count("will not be noticed") == 1
    assert "fix it or upgrade Python" in message
    assert "..." not in message
    assert all(len(line) <= 300 for line in message.splitlines())


# (9) non-ASCII memory files ---------------------------------------------------------------


def test_non_ascii_code_is_stored_readably(store):
    (store.root / "a.py").write_text('GREETING = "héllo 世界"\n', encoding="utf-8")
    memory = store.remember("greeting is hello", ["a.py:1"])
    raw = (store.folder / f"{memory.id}.json").read_text(encoding="utf-8")
    assert "héllo 世界" in raw and "\\u" not in raw
    assert store.get(memory.id).anchors[0].text == 'GREETING = "héllo 世界"'


def test_a_lone_surrogate_still_saves_and_loads(store):
    bad = b'NAME = "caf\xff"\n'.decode("utf-8", errors="surrogateescape")
    assert "\udcff" in bad
    (store.root / "a.py").write_text("NAME = 1\n")
    memory = store.remember("a note \udcff with é", ["a.py:1"])
    memory.anchors[0].text = bad.strip()  # a cited line that holds a lone surrogate
    store._save(memory)
    loaded = store.get(memory.id)
    assert loaded.text == "a note \udcff with é"
    assert loaded.anchors[0].text == bad.strip()
    raw = (store.folder / f"{memory.id}.json").read_bytes().decode("utf-8")  # valid UTF-8
    assert "\\udcff" in raw and "é" in raw


def test_invisible_and_astral_format_characters_stay_escaped(store):
    (store.root / "a.py").write_text("X = 1\n")
    memory = store.remember("a‮b\U000e0041c d\x7f", ["a.py:1"])
    raw = (store.folder / f"{memory.id}.json").read_text(encoding="utf-8")
    assert raw.isascii()  # nothing a reviewer cannot see
    assert "\\u202e" in raw and "\\udb40\\udc41" in raw and "\\u2028" in raw
    assert store.get(memory.id).text == memory.text
    json.loads(raw)
