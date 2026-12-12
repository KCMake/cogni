"""Detector level 5: three correctness fixes made before the detector was frozen.

1. A `raise` inside a `try ... except` or `with suppress(...)` that may swallow it is
   recorded together with what it raises, so a different exception or message is noticed.
2. An empty JSX expression, `{/* comment */}` or `{}`, between JSX children is not content.
3. The hash fields of a memory file are type-checked under their real names.

Each group has the change that must be flagged and controls that must stay quiet. Memories
written before the fix are compared the way they were written (`data/v3_project` was written
by the version 3 code, `data/v4_project` by version 4 before this fix).
"""

import json
import shutil
from pathlib import Path

import pytest
from coverage_support import Files, cite, edit, judge

from cogni.detectors import CHANGED, VERIFIED, check
from cogni.evidence import (
    DETECTOR_LEVEL,
    Anchor,
    as_written_before_v4,
    as_written_before_v5,
    capture,
    key_before_v5,
    old_key,
    parse,
)
from cogni.store import Store

# (1) a raise that a handler may swallow ---------------------------------------------------

TRY_EXCEPT = """
def f(x):
    try:
        raise ValueError('a')
    except ValueError:
        return None
"""

CASES = {
    "except same type": TRY_EXCEPT,
    "except Exception": TRY_EXCEPT.replace("except ValueError", "except Exception"),
    "bare except": TRY_EXCEPT.replace("except ValueError", "except"),
    "tuple of types": TRY_EXCEPT.replace("except ValueError", "except (KeyError, ValueError)"),
    "with suppress": "def f(x):\n    with suppress(ValueError):\n        raise ValueError('a')\n",
    "suppress Exception": "def f(x):\n    with suppress(Exception):\n        raise ValueError('a')\n",
    "nested try": (
        "def f(x):\n    try:\n        try:\n            raise ValueError('a')\n"
        "        except KeyError:\n            pass\n    except ValueError:\n        pass\n"
    ),
    "try inside with": (
        "def f(x):\n    with suppress(OSError):\n        try:\n            raise OSError('a')\n"
        "        except OSError:\n            pass\n"
    ),
    "async def": "async def f(x):\n    try:\n        raise ValueError('a')\n    except ValueError:\n        pass\n",
    "method": (
        "class A:\n    def f(self):\n        try:\n            raise ValueError('a')\n"
        "        except ValueError:\n            pass\n"
    ),
}


@pytest.mark.parametrize("name", CASES)
def test_changing_what_a_swallowed_raise_says_is_noticed(name):
    files = {"a.py": CASES[name]}
    after = edit(files, "a.py", "('a')", "('b')")
    assert judge(files, after, "a.py", "raise ").status == CHANGED


@pytest.mark.parametrize("name", CASES)
def test_swallowed_raise_is_verified_when_nothing_changed(name):
    files = {"a.py": CASES[name]}
    assert judge(files, files, "a.py", "raise ").status == VERIFIED


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("raise ValueError('a')", "raise TypeError('a')"),  # a different exception
        ("raise ValueError('a')", "raise ValueError"),  # the arguments are gone
        ("raise ValueError('a')", "raise ValueError('a', 1)"),
        ("raise ValueError('a')", "raise ValueError('a') from None"),
        ("raise ValueError('a')", "raise"),
    ],
)
@pytest.mark.parametrize("name", ["except Exception", "bare except", "with suppress"])
def test_changing_which_exception_is_raised_is_noticed(name, old, new):
    files = {"a.py": CASES[name]}
    assert judge(files, edit(files, "a.py", old, new), "a.py", "raise ").status == CHANGED


@pytest.mark.parametrize(
    "new",
    [
        "raise ValueError(  'a'  )",  # spacing
        'raise ValueError("a")',  # quote style
        "raise ValueError(('a'))",  # redundant parentheses
        "raise ValueError('a')  # explained",  # a comment
    ],
)
@pytest.mark.parametrize("name", ["except same type", "bare except", "with suppress"])
def test_layout_of_a_swallowed_raise_is_not_a_change(name, new):
    files = {"a.py": CASES[name]}
    after = edit(files, "a.py", "raise ValueError('a')", new)
    assert judge(files, after, "a.py", "raise ").status == VERIFIED


def test_raise_wrapped_over_several_lines_is_not_a_change():
    files = {"a.py": TRY_EXCEPT}
    after = edit(
        files, "a.py", "raise ValueError('a')", "raise ValueError(\n            'a'\n        )"
    )
    assert judge(files, after, "a.py", "raise ", last="'a'").status == VERIFIED


def test_other_edits_around_a_swallowed_raise_are_not_a_change():
    files = {"a.py": TRY_EXCEPT}
    for old, new in [
        ("def f(x):", "# note\ndef f(x):"),
        ("    try:", "    log(x)\n    try:"),  # before the try
        ("        raise ValueError('a')", "        log(x)\n        raise ValueError('a')"),
        ("        return None", "        log(x)\n        return None"),  # the handler body
        ("return None", "pass"),
    ]:
        assert judge(files, edit(files, "a.py", old, new), "a.py", "raise ").status == VERIFIED


def test_changing_another_raise_in_the_same_try_does_not_touch_this_one():
    source = (
        "def f(x):\n    try:\n        if x:\n            raise ValueError('a')\n"
        "        raise ValueError('b')\n    except ValueError:\n        pass\n"
    )
    files = {"a.py": source}
    after = edit(files, "a.py", "ValueError('b')", "ValueError('c')")
    assert judge(files, after, "a.py", "raise ValueError('a')").status == VERIFIED
    assert judge(files, after, "a.py", "raise ValueError('b')").status == CHANGED


def test_the_message_names_the_raise_and_the_handler():
    files = {"a.py": TRY_EXCEPT}
    result = judge(files, edit(files, "a.py", "('a')", "('b')"), "a.py", "raise ")
    anchor = cite(files, "a.py", "raise ")
    assert [scope for scope, _ in result.lost] == ["f"]
    shown = anchor.describe(result.lost[0][1])
    assert shown == "raise ValueError('a')  (inside try ... except ValueError)"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # moves between "may be swallowed" and "is not": still a change, as before
        (
            "    try:\n        raise ValueError('a')\n    except ValueError:\n        return None\n",
            "    raise ValueError('a')\n",
        ),
        ("except ValueError", "except KeyError"),  # the handler no longer catches it
        (
            "except ValueError:\n        return None",
            "except ValueError:\n        raise",
        ),  # re-raises
    ],
)
def test_a_raise_that_stops_being_swallowed_is_still_a_change(old, new):
    files = {"a.py": TRY_EXCEPT}
    assert judge(files, edit(files, "a.py", old, new), "a.py", "raise ").status == CHANGED


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("def f(x):\n    raise ValueError('a')\n", TRY_EXCEPT),
        ("def f(x):\n    raise ValueError('a')\n", CASES["with suppress"]),
    ],
)
def test_a_raise_that_starts_being_swallowed_is_still_a_change(before, after):
    result = judge({"a.py": before}, {"a.py": after}, "a.py", "raise ")
    assert result.status == CHANGED


def test_a_raise_nothing_can_swallow_keeps_its_key():
    files = {
        "a.py": "def f(x):\n    try:\n        raise ValueError('a')\n    except KeyError:\n        pass\n"
    }
    anchor = cite(files, "a.py", "raise ")
    assert [k for _, k in anchor.facts][0].startswith("#")
    assert "caught by" not in anchor.facts[0][1]
    after = edit(files, "a.py", "('a')", "('b')")
    assert check(anchor, Files(after)).status == CHANGED


def test_the_swallowed_raise_fact_is_the_raise_plus_the_handler():
    anchor = cite({"a.py": TRY_EXCEPT}, "a.py", "raise ")
    ((scope, key),) = anchor.facts
    assert scope == "f"
    assert key.startswith("#") and key.endswith(" caught by ValueError")
    assert key_before_v5(key) == "caught by ValueError"
    assert anchor.detector == DETECTOR_LEVEL == 5
    # the guards keep their wording, so that nothing else about the anchor changes
    assert anchor.guards == [("f", key, ["caught by ValueError"])]


def test_old_key_rewrites_only_swallowed_raises():
    assert key_before_v5("#0123456789abcdef caught by A, B") == "caught by A, B"
    assert key_before_v5("caught by A") == "caught by A"
    assert key_before_v5("if #0123") == "if #0123"
    assert key_before_v5("x = #0123") == "x = #0123"
    assert old_key("#0123 caught by A") == "caught by A"
    assert old_key("kwonly a") == "param a"


def test_the_rewriting_for_old_anchors_is_exact():
    """Described the old way, a file has exactly the keys version 4 gave it."""
    source = TRY_EXCEPT + "\ndef g(x):\n    with suppress(Exception):\n        raise\n"
    parsed = parse(source)
    assert parsed is not None
    before = as_written_before_v5(parsed)
    keys = [u.key for u in before.units if u.scope in ("f", "g")]
    assert "caught by ValueError" in keys and "caught by Exception" in keys
    assert not any(" caught by " in k for k in keys)
    guards = [u.guards for u in before.units if u.key.startswith("caught")]
    assert guards[0] == ("caught by ValueError",)
    assert guards[1][-1] == "caught by Exception"
    assert [u.key for u in as_written_before_v4(parsed).units if u.scope == "f"] == [
        u.key for u in before.units if u.scope == "f"
    ]


def _written_before_v5(files, path, needle, level):
    """An anchor as an earlier Cogni would have written it."""
    anchor = cite(files, path, needle)
    anchor.facts = [(s, key_before_v5(k)) for s, k in anchor.facts]
    anchor.guards = [(s, key_before_v5(k), g) for s, k, g in anchor.guards]
    anchor.detector = level
    return anchor


@pytest.mark.parametrize("level", [0, 4])
def test_an_anchor_from_before_the_fix_is_compared_as_it_was_written(level):
    files = {"a.py": TRY_EXCEPT}
    anchor = _written_before_v5(files, "a.py", "raise ", level)
    assert check(anchor, Files(files)).status == VERIFIED
    # what it could not notice then, it does not claim to notice now
    assert check(anchor, Files(edit(files, "a.py", "('a')", "('b')"))).status == VERIFIED
    # what it could notice, it still does
    moved = edit(files, "a.py", "except ValueError", "except KeyError")
    assert check(anchor, Files(moved)).status == CHANGED
    out = {"a.py": "def f(x):\n    raise ValueError('a')\n"}
    assert check(anchor, Files(out)).status == CHANGED


# memories written before the fix, as files --------------------------------------------------

DATA = Path(__file__).parent / "data"


@pytest.fixture(params=["v3_project", "v4_project"])
def project(request, tmp_path, monkeypatch):
    shutil.copytree(DATA / request.param, tmp_path / "p")
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path / "p"))
    return tmp_path / "p"


def _texts(project):
    return {c.memory.text: c for c in Store().verify_all()}


def test_the_fixtures_were_written_before_the_fix(project):
    levels = set()
    for file in (project / ".cogni" / "memories").glob("*.json"):
        for anchor in json.loads(file.read_text())["anchors"]:
            levels.add(Anchor.from_dict(anchor).detector)
    assert levels and max(levels) < DETECTOR_LEVEL


def test_old_memories_about_swallowed_raises_and_jsx_still_verify(project):
    checked = _texts(project)
    for text in (
        "load rejects a bad path with a ValueError",
        "check raises ValueError when x is negative",
        "quiet swallows the KeyError it raises",
        "Panel renders a section with a heading and a note",
    ):
        assert checked[text].status == "verified", text


def test_old_memories_are_not_given_the_new_checks(project):
    errors = project / "pkg" / "errors.py"
    errors.write_text(errors.read_text().replace('"bad path"', '"other path"'))
    checked = _texts(project)
    assert checked["load rejects a bad path with a ValueError"].status == "verified"
    assert (
        checked["check raises ValueError when x is negative"].status == "verified"
    )  # not swallowed


def test_old_memories_still_catch_a_raise_that_is_no_longer_swallowed(project):
    errors = project / "pkg" / "errors.py"
    errors.write_text(errors.read_text().replace("except ValueError", "except KeyError"))
    checked = _texts(project)
    assert checked["load rejects a bad path with a ValueError"].status == "changed"


def test_old_memories_still_catch_a_changed_uncaught_raise(project):
    errors = project / "pkg" / "errors.py"
    errors.write_text(errors.read_text().replace('"negative"', '"below zero"'))
    assert _texts(project)["check raises ValueError when x is negative"].status == "changed"


def test_old_jsx_memory_is_read_with_the_old_description(project):
    panel = project / "pkg" / "panel.tsx"
    panel.write_text(panel.read_text().replace("{/* heading */}", "{/* the heading */}"))
    assert _texts(project)["Panel renders a section with a heading and a note"].status == "verified"
    panel.write_text(panel.read_text().replace("shown first", "shown second"))
    assert _texts(project)["Panel renders a section with a heading and a note"].status == "changed"


def test_a_memory_made_now_gets_the_new_checks(project):
    store = Store()
    raised = store.remember("load rejects bad paths", ["pkg/errors.py:7"])
    panel = store.remember("Panel is a section", ["pkg/panel.tsx:3-8"])
    assert raised.anchors[0].detector == panel.anchors[0].detector == DETECTOR_LEVEL
    errors, tsx = project / "pkg" / "errors.py", project / "pkg" / "panel.tsx"
    errors.write_text(errors.read_text().replace('"bad path"', '"other path"'))
    tsx.write_text(tsx.read_text().replace("<h1>", "{/* more */}\n      <h1>"))
    checked = {c.memory.id: c.status for c in Store().verify_all()}
    assert checked[raised.id] == "changed"
    assert checked[panel.id] == "verified"
    # the memory of the same raise made by the old code does not know
    old = [
        c for t, c in _texts(project).items() if t == "load rejects a bad path with a ValueError"
    ]
    assert old[0].status == "verified"


# (2) empty JSX expressions -------------------------------------------------------------------

JSX = """
export function Card({ title, user }: Props) {
  return (
    <div className="card">
      <h1>{title}</h1>
      <p>hello world</p>
      <Item key="a" />
    </div>
  );
}
"""


def tsx(files):
    return {"c.tsx": files}


def card(after_source):
    return judge({"c.tsx": JSX}, {"c.tsx": after_source}, "c.tsx", "<div", last="</div>")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("<h1>{title}</h1>", "{/* heading */}\n      <h1>{title}</h1>"),  # first child
        ("<h1>{title}</h1>", "<h1>{title}</h1>\n      {/* after */}"),  # between children
        ('<Item key="a" />', '<Item key="a" />\n      {/* last */}'),  # last child
        ("<p>hello world</p>", "<p>hello {/* inline */} world</p>"),  # between two words
        ("<p>hello world</p>", "<p>{/* before */}hello world</p>"),
        ("<h1>{title}</h1>", "<h1>{/* a */}{title}{/* b */}</h1>"),  # inside an expression holder
        (
            "<h1>{title}</h1>",
            "<h1>{title}</h1>\n      {/*\n        a long\n        comment\n      */}",
        ),
        ("<h1>{title}</h1>", "<h1>{title}</h1>\n      {\n        // a line comment\n      }"),
        ("<h1>{title}</h1>", "<h1>{title}</h1>{}"),  # an empty expression
        ("<h1>{title}</h1>", "<h1>{title}</h1>{/* a */}{/* b */}"),  # several
    ],
)
def test_a_jsx_comment_child_is_not_a_change(old, new):
    after = JSX.replace(old, new, 1)
    assert after != JSX
    assert card(after).status == VERIFIED


def test_changing_or_removing_a_jsx_comment_is_not_a_change():
    with_comment = JSX.replace("<h1>", "{/* a */}\n      <h1>", 1)
    files = {"c.tsx": with_comment}
    for after in (with_comment.replace("a */", "b */"), JSX):
        assert judge(files, {"c.tsx": after}, "c.tsx", "<div", last="</div>").status == VERIFIED


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("<h1>{title}</h1>", "<h1>{title}</h1>\n      {user}"),  # a real expression child
        ("<h1>{title}</h1>", "<h1>{title}</h1>\n      {user.name}"),
        ("<h1>{title}</h1>", "<h1>{user}</h1>"),  # a different expression
        ("<h1>{title}</h1>", "<h1></h1>"),  # the expression is gone
        ("<h1>{title}</h1>", "<h1>{title}</h1>\n      {...user}"),  # a spread
        ("<h1>{title}</h1>", "<h1>{title}</h1>\n      {''}"),  # an empty string still renders
        ("<h1>{title}</h1>", "<h1>{title}</h1>\n      {null}"),  # an explicit value
        ("hello world", "hello there"),
        ("hello world", "hello"),
        ("hello world", "hello brave world"),
        ("hello world", "world hello"),
        ('key="a"', 'key="b"'),
        ('className="card"', 'className="panel"'),
        ("<Item", "<Other"),
    ],
)
def test_real_jsx_changes_are_still_noticed(old, new):
    after = JSX.replace(old, new, 1)
    assert after != JSX
    assert card(after).status == CHANGED


def test_a_comment_in_the_text_does_not_hide_a_change_to_it():
    after = JSX.replace("hello world", "hello {/* c */} there")
    assert card(after).status == CHANGED


def test_jsx_comment_in_an_attribute_value_position_is_ordinary_code():
    source = "export const a = <A value={/* c */ 1} />;\n"
    files = {"a.tsx": source}
    assert judge(files, files, "a.tsx", "const a").status == VERIFIED
    after = edit(files, "a.tsx", "{/* c */ 1}", "{/* c */ 2}")
    assert judge(files, after, "a.tsx", "const a").status == CHANGED


def test_typescript_comments_outside_jsx_were_already_ignored():
    source = "export const f = () => {\n  return 1;\n};\n"
    files = {"a.ts": source}
    after = edit(files, "a.ts", "return 1;", "/* x */ return 1; // y")
    assert judge(files, after, "a.ts", "return 1").status == VERIFIED


def test_old_anchor_of_an_element_that_already_had_a_comment_stays_verified():
    from cogni.typescript import parse as parse_ts

    with_comment = JSX.replace("<h1>", "{/* a */}\n      <h1>", 1)
    old_style = parse_ts(with_comment, True, before_v5=True)
    new_style = parse_ts(with_comment, True)
    plain = parse_ts(JSX, True)
    assert old_style is not None and new_style is not None and plain is not None
    keys = lambda p: sorted(u.key for u in p.units)  # noqa: E731
    assert keys(new_style) != keys(old_style)  # the old description counted the comment
    assert keys(new_style) == keys(plain)  # the new one does not


# (3) the hash fields -----------------------------------------------------------------------


@pytest.mark.parametrize("field", ["symbol_text_hash", "symbol_ast_hash"])
@pytest.mark.parametrize("value", [5, None, ["a"], {"a": 1}, 1.5, True])
def test_the_real_hash_fields_must_be_text(field, value):
    data = {"path": "a.py", "start": 1, "end": 1, "text": "x = 1", field: value}
    with pytest.raises(ValueError, match=f"{field} is not text"):
        Anchor.from_dict(data)


@pytest.mark.parametrize("field", ["symbol_text_hash", "symbol_ast_hash", "file_hash"])
def test_text_hash_fields_are_accepted(field):
    data = {"path": "a.py", "start": 1, "end": 1, "text": "x = 1", field: "0123456789abcdef"}
    assert getattr(Anchor.from_dict(data), field) == "0123456789abcdef"


@pytest.mark.parametrize("field", ["symbol_hash", "ast_hash"])
@pytest.mark.parametrize("value", ["0123456789abcdef", 5])
def test_the_names_an_early_version_used_are_still_accepted(field, value):
    # they were never fields of an Anchor: files that carry them load, and the value is dropped
    data = {"path": "a.py", "start": 1, "end": 1, "text": "x = 1", field: value}
    anchor = Anchor.from_dict(data)
    assert not hasattr(anchor, field)
    assert anchor.to_dict() == Anchor("a.py", 1, 1, "x = 1").to_dict()


def test_a_real_anchor_survives_a_round_trip_through_json():
    anchor = capture("a.py", TRY_EXCEPT.lstrip("\n"), 3, 3)
    again = Anchor.from_dict(json.loads(json.dumps(anchor.to_dict())))
    assert again == anchor
    assert again.symbol_text_hash and again.symbol_ast_hash
