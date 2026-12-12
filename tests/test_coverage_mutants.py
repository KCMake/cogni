"""Tests added after a mutation check of detectors.py and evidence.py.

Each one pins behaviour that a small change to the code (a flipped comparison, a removed
statement) left undetected by the earlier tests. The comment on each says what the change was.
"""

import pytest
from coverage_support import Files, cite, edit, judge

from cogni import render
from cogni.detectors import CHANGED, VERIFIED, check, find_lines
from cogni.evidence import capture, find_constant, parse_file, symbol_range

# find_lines: distance is measured to the start of the block -----------------------------


def test_find_lines_measures_distance_to_the_start_of_a_longer_block():
    # Copies at 1-3 and 7-9; the old place was line 5. By start: 4 and 2 away, so 7-9 wins.
    # (Measured to the end it would be 2 and 4 away, and 1-3 would win.)
    block = "a = 1\nb = 2\nc = 3\n"
    source = block + "x = 0\ny = 0\nz = 0\n" + block
    assert find_lines(source, block, near=5) == (7, 9)
    assert find_lines(source, block, near=2) == (1, 3)


# Constants of memories saved before `reads` was recorded --------------------------------


def _without_reads(files, path, needle):
    anchor = cite(files, path, needle)
    assert anchor.reads and anchor.deps
    anchor.reads = []  # as in a memory file written by an older Cogni
    return anchor


def test_older_memories_without_reads_still_notice_a_changed_constant():
    files = {
        "cfg.py": "LIMIT = 5\n",
        "app.py": "from cfg import LIMIT\n\ndef f():\n    return LIMIT\n",
    }
    anchor = _without_reads(files, "app.py", "return LIMIT")
    assert check(anchor, Files(files)).status == VERIFIED
    after = Files(edit(files, "cfg.py", "LIMIT = 5", "LIMIT = 6"))
    result = check(anchor, after)
    assert result.status == CHANGED
    assert [k.split(" = ")[0] for _, k in result.lost] == ["LIMIT"]


def test_older_memories_accept_a_class_constant_that_is_still_there():
    files = {"app.py": "class A:\n    LIMIT = 5\n    def f(self):\n        return self.LIMIT\n"}
    anchor = _without_reads(files, "app.py", "return self.LIMIT")
    assert check(anchor, Files(files)).status == VERIFIED
    after = Files(edit(files, "app.py", "LIMIT = 5", "LIMIT = 6"))
    assert check(anchor, after).status == CHANGED


# Expressions the constant finder must ignore ----------------------------------------------


def test_attribute_of_a_call_result_is_not_a_constant_read():
    source = "def f():\n    return get().LIMIT\n"
    parsed = parse_file("a.py", source)
    assert parsed is not None
    anchor = capture("a.py", source, 2, 2)
    assert anchor.deps == [] and anchor.reads == []


def test_attribute_chains_longer_than_three_names_are_not_followed():
    source = "def f():\n    return a.b.c.d.LIMIT\n"
    anchor = capture("a.py", source, 2, 2)
    assert anchor.reads == []
    near = capture("a.py", "def f():\n    return a.b.LIMIT\n", 2, 2)
    assert near.reads == []  # `a` is not an import, so there is nothing to find


def test_capture_without_a_tree_records_constants_from_the_same_file():
    source = "LIMIT = 5\n\n\ndef f():\n    return LIMIT\n"
    anchor = capture("a.py", source, 5, 5)
    assert [name for name, _, _ in anchor.reads] == ["LIMIT"]
    assert [k.split(" = ")[0] for _, k in anchor.deps] == ["LIMIT"]
    other = capture("a.py", "def f():\n    return LIMIT\n", 2, 2)
    assert other.reads == [] and other.deps == []  # not defined here


def test_class_attribute_of_a_class_in_the_same_file_is_followed():
    files = {"a.py": "class Config:\n    PORT = 80\n\ndef f():\n    return Config.PORT\n"}
    assert judge(files, files, "a.py", "return Config.PORT").status == VERIFIED
    result = judge(files, edit(files, "a.py", "PORT = 80", "PORT = 81"), "a.py", "return Config")
    assert result.status == CHANGED
    assert [k.split(" = ")[0] for _, k in result.lost] == ["PORT"]


def test_second_star_import_is_searched_when_the_first_has_no_such_name():
    tree = Files(
        {
            "a.py": "from b import *\nfrom c import *\n",
            "b.py": "OTHER = 1\n",
            "c.py": "WANTED = 2\n",
        }
    )
    parsed = parse_file("a.py", tree.read("a.py"))
    path, key = find_constant(tree, "a.py", parsed, "WANTED")
    assert path == "c.py" and key.startswith("WANTED = ")
    assert find_constant(tree, "a.py", parsed, "NOPE") is None


def test_star_import_of_the_file_itself_ends():
    tree = Files({"a.py": "from a import *\nX = 1\n"})
    parsed = parse_file("a.py", tree.read("a.py"))
    assert find_constant(tree, "a.py", parsed, "MISSING") is None


# Statements that must be recorded as facts ----------------------------------------------------


@pytest.mark.parametrize(
    "source",
    [
        "def f(xs):\n    for x in xs:\n        use(x)\n    else:\n        done()\n",
        "def f(xs):\n    while xs:\n        use(xs)\n    else:\n        done()\n",
        "def f():\n    try:\n        use()\n    except KeyError:\n        pass\n    else:\n        done()\n",
        "def f(x):\n    if x:\n        return 1\n    else:\n        done()\n",
    ],
    ids=["for-else", "while-else", "try-else", "if-else after return"],
)
def test_statements_in_else_blocks_are_facts(source):
    files = {"a.py": source}
    parsed = parse_file("a.py", source)
    assert any(u.scope == "f" and u.show == "done()" for u in parsed.units)
    anchor = cite(files, "a.py", "done()")
    assert anchor.facts  # without facts the memory would only be compared as text
    changed = edit(files, "a.py", "done()", "done(1)")
    assert check(anchor, Files(changed)).status == CHANGED
    # a reformatted call is the same fact, though its text differs
    spaced = edit(files, "a.py", "done()", "done(  )")
    assert check(anchor, Files(spaced)).status == VERIFIED


def test_match_cases_are_facts_with_their_guards_shown():
    source = (
        "def f(cmd):\n"
        "    match cmd:\n"
        '        case ["go", where] if where:\n'
        "            return 1\n"
        "        case _:\n"
        "            return 2\n"
    )
    files = {"a.py": source}
    parsed = parse_file("a.py", source)
    shows = [u.show for u in parsed.units if u.key.startswith("case ")]
    assert shows == ["case ['go', where] if where", "case _"]
    # citing only the `case` line is a real citation, and changing the pattern is noticed
    anchor = cite(files, "a.py", 'case ["go"')
    assert anchor.facts
    assert check(anchor, Files(edit(files, "a.py", '"go"', '"stop"'))).status == CHANGED
    assert check(anchor, Files(edit(files, "a.py", "if where", "if not where"))).status == CHANGED
    assert check(anchor, Files(files)).status == VERIFIED


def test_parameter_order_is_only_watched_when_the_citation_covers_both_parameters():
    source = "def f(\n    a,\n    b,\n    c,\n):\n    return 1\n"
    files = {"a.py": source}
    one = cite(files, "a.py", "    b,")
    assert not any(k.startswith("order") for _, k in one.facts)
    shuffled = edit(files, "a.py", "    a,\n    b,\n    c,", "    c,\n    b,\n    a,")
    assert check(one, Files(shuffled)).status == VERIFIED
    both = cite(files, "a.py", "    a,", last="    b,")
    assert ("f", "order a b") in both.facts
    assert check(both, Files(shuffled)).status == CHANGED


def test_with_suppress_names_what_it_swallows_for_a_bare_raise():
    anchor = cite(
        {"a.py": "def f():\n    with suppress(KeyError):\n        raise\n"}, "a.py", "raise"
    )
    keys = [k for _, k in anchor.facts]
    assert keys == ["caught by KeyError"]
    assert anchor.describe("caught by KeyError") == "with suppress(KeyError)"
    named = {"a.py": "def f():\n    with suppress(KeyError, OSError):\n        raise KeyError\n"}
    anchor = cite(named, "a.py", "raise KeyError")
    assert anchor.describe("caught by KeyError") == "with suppress(KeyError)"  # not OSError


@pytest.mark.xfail(
    strict=True,
    reason="BUG: Collector.add in evidence.py overwrites the fact key of a `raise` with "
    "'caught by X' when a try/except or `with suppress` could catch it, so changing the "
    "exception's arguments (ValueError('a') -> ValueError('b')) is not noticed",
)
@pytest.mark.parametrize(
    "source",
    [
        "def f():\n    try:\n        raise ValueError('a')\n    except ValueError:\n        pass\n",
        "def f():\n    with suppress(KeyError):\n        raise KeyError('a')\n",
    ],
    ids=["try/except", "with suppress"],
)
def test_changing_what_a_caught_raise_says_is_noticed(source):
    files = {"a.py": source}
    result = judge(files, edit(files, "a.py", "('a')", "('b')"), "a.py", "raise ")
    assert result.status == CHANGED


def test_raise_outside_any_handler_is_noticed_when_its_arguments_change():
    # The same edit is caught when nothing could catch the raise, so only the case above is wrong.
    files = {"a.py": "def f():\n    raise ValueError('a')\n"}
    result = judge(files, edit(files, "a.py", "('a')", "('b')"), "a.py", "raise ")
    assert result.status == CHANGED


def test_layout_is_recorded_only_for_the_scopes_around_the_citation():
    source = (
        "@first\nclass A:\n    def f(self):\n        return 1\n\n"
        "@second\nclass B:\n    def g(self):\n        return 2\n"
    )
    anchor = capture("a.py", source, 4, 4)
    assert [(scope, kind) for scope, kind, _ in anchor.layout] == [
        ("A", "decorators"),
        ("A", "keywords"),
    ]  # nothing about B, which is not around the cited line
    assert anchor.layout[0][2][0].startswith("first\t@")


def test_layout_of_an_overloaded_name_is_not_compared():
    source = "@a\ndef f(x):\n    return 1\n\n@b\ndef f(x):\n    return 1\n"
    anchor = capture("a.py", source, 3, 3)
    assert anchor.layout == []  # two definitions: which one was cited is not known


def test_class_options_and_implements_are_recorded_even_when_empty():
    py = capture("a.py", "class A(B):\n    def f(self):\n        return 1\n", 3, 3)
    assert ("A", "keywords", []) in py.layout
    ts = capture("a.ts", "class A {\n  f() {\n    return 1;\n  }\n}\n", 3, 3)
    assert ("A", "implements", []) in ts.layout
    assert all(kind != "decorators" for _, kind, _ in ts.layout)  # none, so nothing to compare


def test_symbol_range_lists_at_most_twenty_known_names():
    source = "".join(f"def f{i:02d}(): pass\n" for i in range(25))
    with pytest.raises(ValueError) as error:
        symbol_range(source, "zz")
    listed = str(error.value).split("found: ")[1].split(", ")
    assert len(listed) == 20 and listed[0] == "f00" and listed[-1] == "f19"


def test_render_shows_the_condition_of_a_case_that_changed(tmp_path, monkeypatch, capsys):
    from cogni.cli import main

    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    (tmp_path / "a.py").write_text(
        "def f(c):\n    match c:\n        case [x] if x > 1:\n            return 1\n"
    )
    main(["add", "single big item", "-c", "a.py:3"])
    (tmp_path / "a.py").write_text(
        "def f(c):\n    match c:\n        case [x] if x > 2:\n            return 1\n"
    )
    capsys.readouterr()
    main(["recall", "item"])
    assert "no longer found in f: case [x] if x > 1" in capsys.readouterr().out
    assert render.LABELS["changed"].startswith("OUTDATED")


def test_star_import_of_a_module_outside_the_repository_is_skipped_on_a_real_checkout(tmp_path):
    from cogni.worktree import WorkTree

    (tmp_path / "a.py").write_text("from somewhere_else import *\nfrom os.path import *\nX = 1\n")
    tree = WorkTree(tmp_path)
    parsed = parse_file("a.py", tree.read("a.py"))
    assert find_constant(tree, "a.py", parsed, "NOT_THERE") is None
    assert find_constant(tree, "a.py", parsed, "X")[1].startswith("X = ")


def test_a_bare_except_catches_everything_a_try_body_raises():
    source = "def f():\n    try:\n        raise ValueError\n    except:\n        pass\n"
    anchor = cite({"a.py": source}, "a.py", "raise ValueError")
    assert [k for _, k in anchor.facts] == ["caught by everything"]
    assert anchor.describe("caught by everything") == "try ... except everything"
