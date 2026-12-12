"""Detector version 4: cases that used to say VERIFIED although the claim had changed.

Each group has the change that must now be flagged, and controls that must stay quiet.
The memory in `data/v3_project` was written by the version 3 code.
"""

import json
import shutil
from pathlib import Path

import pytest

from cogni.detectors import check
from cogni.evidence import DETECTOR_LEVEL, Anchor, capture
from cogni.store import Store, parse_citation

SAME, FLAG = "verified", "changed"


class Named:
    def __init__(self, tree):
        self.read, self.relative = tree.read, str


def judge(make_tree, path, old, new, cite):
    """Cite a line (substring), a (first, last) pair or `::name`, edit, and check."""
    before = make_tree({path: old})
    source = before.read(path)
    if cite.startswith("::"):
        anchor = parse_citation(Named(before), path + cite)
    else:
        lines = source.split("\n")
        start = next(i for i, line in enumerate(lines, 1) if cite in line)
        anchor = capture(path, source, start, start, tree=before)
    return SAME if check(anchor, make_tree({path: new})).trusted else FLAG


# (a) keyword-only and positional-only parameters --------------------------------------------


@pytest.mark.parametrize(
    "old, new, cite, expected",
    [
        ("def f(a, b=1):\n    pass\n", "def f(a, *, b=1):\n    pass\n", "::f(b)", FLAG),
        ("def f(a, b):\n    pass\n", "def f(a, *, b):\n    pass\n", "::f(b)", FLAG),
        ("def f(a, b):\n    pass\n", "def f(a, /, b):\n    pass\n", "::f(a)", FLAG),
        ("def f(a, *, b=1):\n    pass\n", "def f(a, b=1):\n    pass\n", "::f(b)", FLAG),
        # controls
        ("def f(a, b=1):\n    pass\n", "def f(a, b=1):\n    pass\n", "::f(b)", SAME),
        ("def f(a, b=1):\n    pass\n", "def f(a, b: int = 1):\n    pass\n", "::f(b)", SAME),
        ("def f(a, b=1):\n    pass\n", "def f(a,\n      b=1):\n    pass\n", "::f(b)", SAME),
        # another parameter becomes keyword-only; the cited one is as it was
        ("def f(a, b=1):\n    pass\n", "def f(a, b=1, *, c=2):\n    pass\n", "::f(b)", SAME),
        ("def f(a, b, c):\n    pass\n", "def f(a, b, /, c):\n    pass\n", "::f(c)", SAME),
        ("def f(a, *, b=1):\n    pass\n", "def f(a, *, c=0, b=1):\n    pass\n", "::f(b)", SAME),
        ("def f(a, /, b):\n    pass\n", "def f(a, /, b, c=1):\n    pass\n", "::f(a)", SAME),
        # `self` is always the same kind
        (
            "class A:\n    def m(self, x):\n        pass\n",
            "class A:\n    def m(self, x):\n        pass\n",
            "::A.m(x)",
            SAME,
        ),
    ],
)
def test_parameter_kind(make_tree, old, new, cite, expected):
    assert judge(make_tree, "a.py", old, new, cite) == expected


def test_a_default_of_a_keyword_only_parameter_is_still_a_default(make_tree):
    old = "def f(a, *, b=1):\n    pass\n"
    assert judge(make_tree, "a.py", old, old.replace("b=1", "b=2"), "::f(b)") == FLAG


# (b) the order of base classes stays a caution -----------------------------------------------


def test_reordered_bases_are_still_only_a_caution(make_tree):
    old = "class A(B, C):\n    def m(self):\n        return 1\n"
    new = "class A(C, B):\n    def m(self):\n        return 1\n"
    before = make_tree({"a.py": old})
    anchor = capture("a.py", old, 3, 3, tree=before)
    verdict = check(anchor, make_tree({"a.py": new}))
    assert verdict.trusted and any("reordered" in c for c in verdict.cautions)


# (c) a later def of the same name replaces the first -----------------------------------------

CLASS = """
class A:
    def m(self, a=1):
        return a * 2

    def n(self):
        return 0
"""


def add_after_m(text):
    return CLASS.replace(
        "    def n(self):", "    def m(self, a=1):\n        return a * 3\n\n    def n(self):"
    ).replace("a * 3", text)


@pytest.mark.parametrize(
    "old, new, cite, expected",
    [
        # the first def is dead: its parameter default and its statements no longer run
        (
            CLASS,
            add_after_m("a * 3").replace(
                "a=1):\n        return a * 3", "a=5):\n        return a * 3"
            ),
            "::A.m(a)",
            FLAG,
        ),
        (CLASS, add_after_m("a * 3"), "return a * 2", FLAG),
        (
            "def helper(x):\n    return x + 1\n\n\nvalue = 3\n",
            "def helper(x):\n    return x + 1\n\n\ndef helper(x):\n    return x + 2\n\n\nvalue = 3\n",
            "return x + 1",
            FLAG,
        ),
        # controls: the later def says the same, so the claim is still true
        (CLASS, add_after_m("a * 2"), "return a * 2", SAME),
        (CLASS, add_after_m("a * 2"), "::A.m(a)", SAME),
        # property setters, overloads and registered functions keep both
        (
            "class A:\n    @property\n    def x(self):\n        return 1\n",
            "class A:\n    @property\n    def x(self):\n        return 1\n\n"
            "    @x.setter\n    def x(self, v):\n        pass\n",
            "return 1",
            SAME,
        ),
        (
            "from typing import overload\n\n@overload\ndef f(a: int) -> int: ...\n",
            "from typing import overload\n\n@overload\ndef f(a: int) -> int: ...\n\n"
            "def f(a):\n    return a\n",
            "def f(a: int)",
            SAME,
        ),
        (
            "@app.get('/a')\ndef handler():\n    return 1\n",
            "@app.get('/a')\ndef handler():\n    return 1\n\n@app.get('/b')\ndef handler():\n    return 2\n",
            "return 1",
            SAME,
        ),
        # one of two branches
        (
            "if X:\n    def f():\n        return 1\nelse:\n    def f():\n        return 2\n",
            "if X:\n    def f():\n        return 1\nelse:\n    def f():\n        return 3\n",
            "return 1",
            SAME,
        ),
        # something used the first one before it was replaced
        (
            "def f():\n    return 1\n\n\nold = f\n",
            "def f():\n    return 1\n\n\nold = f\n\n\ndef f():\n    return 2\n",
            "return 1",
            SAME,
        ),
        # unrelated change in another method
        (CLASS, CLASS.replace("return 0", "return 9"), "return a * 2", SAME),
    ],
)
def test_second_def_of_the_same_name(make_tree, old, new, cite, expected):
    assert judge(make_tree, "a.py", old, new, cite) == expected


def test_citing_the_overridden_def_does_not_crash_or_raise_a_false_alarm(make_tree):
    both = add_after_m("a * 3")
    before = make_tree({"a.py": both})
    anchor = capture("a.py", both, 3, 4, tree=before)  # the first def, already replaced
    assert check(anchor, before).trusted


# (d) lowercase module variables: tried, measured, not kept ----------------------------------
#
# Following `timeout = 30` when cited code reads `timeout` was built and replayed on the
# development repositories. It caught nothing the answer key calls outdated and flagged 23
# more memories that are still true (bench/PREREGISTRATION-v4.md). So Python still follows
# only UPPER_CASE names, and these two tests record that limit instead of hiding it.


def test_a_changed_lowercase_module_variable_is_still_not_followed(make_tree):
    old = "timeout = 30\n\n\ndef get(url):\n    return fetch(url, timeout)\n"
    assert judge(make_tree, "a.py", old, old.replace("= 30", "= 60"), "return fetch") == SAME


def test_a_changed_upper_case_module_variable_is_followed(make_tree):
    old = "TIMEOUT = 30\n\n\ndef get(url):\n    return fetch(url, TIMEOUT)\n"
    assert judge(make_tree, "a.py", old, old.replace("= 30", "= 60"), "return fetch") == FLAG


# (e) TypeScript const / let / var ------------------------------------------------------------


@pytest.mark.parametrize(
    "old, new, expected",
    [
        ("const limit = 5;\n", "let limit = 5;\n", FLAG),
        ("const limit = 5;\n", "var limit = 5;\n", FLAG),
        (
            "function f() {\n  const n = 1;\n  use(n);\n}\n",
            "function f() {\n  let n = 1;\n  use(n);\n}\n",
            FLAG,
        ),
        # controls: a declaration that gets stricter, or changes between the mutable kinds
        ("let limit = 5;\n", "const limit = 5;\n", SAME),
        ("var limit = 5;\n", "const limit = 5;\n", SAME),
        ("var limit = 5;\n", "let limit = 5;\n", SAME),
        ("const limit = 5;\n", "const limit = 5;\n", SAME),
        ("const limit = 5;\n", "export const limit = 5;\n", SAME),
        ("const limit = 5;\n", "const limit: number = 5;\n", SAME),
        ("const limit = 5;\n", "const limit = 5;\nconst other = 1;\n", SAME),
    ],
)
def test_typescript_declaration_kind(make_tree, old, new, expected):
    cite = "n = 1" if "n = 1" in old else "limit = 5"
    assert judge(make_tree, "a.ts", old, new, cite) == expected


def test_a_const_arrow_function_turned_into_a_function_is_not_a_kind_change(make_tree):
    old = "const f = (a: number) => {\n  return a + 1;\n};\n"
    new = "function f(a: number) {\n  return a + 1;\n}\n"
    assert judge(make_tree, "a.ts", old, new, "return a + 1") == SAME


# (f) `async for` / `async with` are not `for` / `with` --------------------------------------

LOOP = "async def f(src):\n    async for item in src:\n        use(item)\n"
WITH = "async def f(lock):\n    async with lock:\n        use(1)\n"


@pytest.mark.parametrize(
    "old, new, cite, expected",
    [
        (LOOP, LOOP.replace("async for", "for"), "async for", FLAG),
        (LOOP.replace("async for", "for"), LOOP, "for item", FLAG),
        (LOOP, LOOP.replace("async for", "for"), "use(item)", FLAG),
        (WITH, WITH.replace("async with", "with"), "async with", FLAG),
        (WITH.replace("async with", "with"), WITH, "with lock", FLAG),
        (WITH, WITH.replace("async with", "with"), "use(1)", FLAG),
        # controls
        (LOOP, LOOP, "async for", SAME),
        (LOOP, LOOP.replace("item in src", "item   in   src"), "async for", SAME),
        (WITH, WITH, "use(1)", SAME),
        # a `with` or a loop may still be added around the code (existing rule)
        (
            WITH,
            WITH.replace(
                "    async with lock:\n        use(1)",
                "    with other:\n        async with lock:\n            use(1)",
            ),
            "use(1)",
            SAME,
        ),
        (
            "def f(s):\n    for x in s:\n        use(x)\n",
            "def f(s):\n    for x in s:\n        use(x)\n",
            "use(x)",
            SAME,
        ),
    ],
)
def test_async_for_and_with(make_tree, old, new, cite, expected):
    assert judge(make_tree, "a.py", old, new, cite) == expected


# memories written by version 3 ---------------------------------------------------------------

FIXTURE = Path(__file__).parent / "data" / "v3_project"


@pytest.fixture
def v3_project(tmp_path, monkeypatch):
    shutil.copytree(FIXTURE, tmp_path / "p")
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path / "p"))
    return tmp_path / "p"


def test_the_fixture_was_written_before_version_4(v3_project):
    files = sorted((v3_project / ".cogni" / "memories").glob("*.json"))
    assert len(files) == 11
    for file in files:
        for anchor in json.loads(file.read_text())["anchors"]:
            assert "detector" not in anchor
            assert Anchor.from_dict(anchor).detector == 0 < DETECTOR_LEVEL


def test_memories_from_version_3_load_and_check_without_new_flags(v3_project):
    checked = Store().verify_all()
    assert len(checked) == 11
    assert [c.status for c in checked] == ["verified"] * 11
    assert not any(v.cautions for c in checked for v in c.verdicts)


def test_memories_from_version_3_survive_edits_that_change_nothing(v3_project):
    api = v3_project / "pkg" / "api.py"
    text = api.read_text()
    api.write_text("# a comment\n" + text.replace("timeout = 30", "timeout   = 30"))
    for item in Store().verify_all():
        assert item.status in ("verified", "moved"), item.memory.text


def test_memories_from_version_3_still_catch_what_they_caught(v3_project):
    api = v3_project / "pkg" / "api.py"
    api.write_text(api.read_text().replace("retries=3", "retries=5"))
    outdated = [c.memory.text for c in Store().verify_all() if c.outdated]
    assert outdated == ["retries defaults to 3 and is keyword-only"]


def test_a_new_memory_gets_the_new_checks(v3_project):
    api = v3_project / "pkg" / "api.py"
    store = Store()
    memory = store.remember("verify is a normal parameter", ["pkg/api.py::Client.put(key)"])
    assert memory.anchors[0].detector == DETECTOR_LEVEL
    api.write_text(
        api.read_text().replace("def put(self, url, key, /", "def put(self, url, /, key")
    )
    changed = {c.memory.id: c.status for c in Store().verify_all()}
    assert changed[memory.id] == "changed"
    # the version 3 memory about the same parameter cannot know it was positional-only
    assert changed["1f03a5aa"] == "verified"


def test_the_old_json_has_no_detector_field_and_extra_fields_are_ignored():
    data = Anchor("a.py", 1, 1, "x = 1").to_dict()
    data["detector"] = 99  # written by a later version
    data["future_field"] = []
    assert Anchor.from_dict(data).detector == 99
    data.pop("detector")
    assert Anchor.from_dict(data).detector == 0


def test_a_const_object_that_moves_to_another_file_is_still_followed(make_tree):
    obj = "const DEFAULTS = {\n  a: 1,\n  b: 2,\n  c: 3,\n};\n"
    old = {"index.ts": obj + "export function f() {\n  return DEFAULTS;\n}\n"}
    before = make_tree(old)
    anchor = capture("index.ts", before.read("index.ts"), 2, 3, tree=before)
    after = make_tree({"index.ts": "export function f() {\n  return 1;\n}\n", "defaults.ts": obj})
    verdict = check(anchor, after)
    assert verdict.status == "moved" and verdict.path == "defaults.ts"


def test_const_does_not_enter_the_fingerprints_that_recognise_moved_code():
    from cogni.evidence import parse_file, shape_of, symbol_ast_form

    consts = parse_file("a.ts", "function f() {\n  const x = 1;\n  use(x);\n}\n")
    lets = parse_file("a.ts", "function f() {\n  let x = 1;\n  use(x);\n}\n")
    assert consts and lets
    assert shape_of(consts, "f") == shape_of(lets, "f")
    assert symbol_ast_form(consts, "f") == symbol_ast_form(lets, "f")
