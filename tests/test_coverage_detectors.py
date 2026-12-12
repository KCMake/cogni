"""Detector helpers, the benchmark baselines, and the evidence functions underneath them."""

import pytest
from coverage_support import Files, cite, edit, judge

from cogni import detectors
from cogni.detectors import (
    CHANGED,
    DETECTORS,
    MISSING,
    MOVED,
    UNPARSED,
    VERIFIED,
    Verdict,
    check,
    find_lines,
)
from cogni.evidence import (
    Anchor,
    cannot_parse,
    capture,
    digest,
    find_constant,
    parse_file,
    python_label,
    shape_of,
    split_lines,
    squash,
    symbol_ast_form,
    symbol_range,
    symbol_text,
    syntax_problem,
)

# find_lines ------------------------------------------------------------------------------


def test_find_lines_ignores_whitespace_and_blank_lines():
    source = "a = 1\n\n\n  b   =   2\nc = 3\n"
    assert find_lines(source, "a = 1\nb = 2") == (1, 4)
    assert find_lines(source, "c = 4") is None


def test_find_lines_picks_the_copy_closest_to_the_old_place():
    source = "x = 1\ny = 2\nz = 0\nx = 1\ny = 2\nz = 0\nx = 1\ny = 2\n"
    assert find_lines(source, "x = 1\ny = 2", near=1) == (1, 2)
    assert find_lines(source, "x = 1\ny = 2", near=5) == (4, 5)
    assert find_lines(source, "x = 1\ny = 2", near=8) == (7, 8)


def test_find_lines_needs_the_whole_block_in_order():
    assert find_lines("a\nb\nc\n", "a\nc") is None
    assert find_lines("a\nb\n", "b\na") is None
    assert find_lines("", "a") is None


def test_split_lines_counts_lines_the_way_python_does():
    assert split_lines("a\r\nb\rc\n") == ["a", "b", "c"]
    assert split_lines("a\x0cb\u2028c\n") == ["a\x0cb\u2028c"]  # form feed is not a line break
    assert split_lines("") == []
    assert split_lines("\n") == [""]


def test_squash_collapses_spacing_and_drops_blank_lines():
    assert squash("  a   b \n\n\tc\n") == "a b\nc"


# Verdict ---------------------------------------------------------------------------------


def test_only_verified_and_moved_are_trusted():
    for status, trusted in ((VERIFIED, True), (MOVED, True), (CHANGED, False), (MISSING, False)):
        assert Verdict(status, "a.py").trusted is trusted
    assert not Verdict(UNPARSED, "a.py").trusted


# Non-code files are compared as text ----------------------------------------------------


def test_files_that_are_not_code_are_matched_as_text_with_whitespace_ignored():
    files = {"conf.yaml": "db:\n  port: 5432\n  host: x\n"}
    assert judge(files, files, "conf.yaml", "port").status == VERIFIED
    spaced = {"conf.yaml": "db:\n    port:   5432\n\n    host: x\n"}
    assert judge(files, spaced, "conf.yaml", "port").status == VERIFIED
    result = judge(files, edit(files, "conf.yaml", "5432", "5433"), "conf.yaml", "port")
    assert result.status == CHANGED
    assert judge(files, {}, "conf.yaml", "port").status == MISSING


def test_text_citation_reports_where_the_text_moved_to():
    files = {"conf.yaml": "a: 1\nport: 5432\n"}
    after = {"conf.yaml": "# comment\n# more\na: 1\nport: 5432\n"}
    assert judge(files, after, "conf.yaml", "port").lines == (4, 4)


def test_a_comment_only_citation_has_no_facts_and_falls_back_to_text():
    files = {"a.py": '"""Docs."""\n# remember this\nX = 1\n'}
    anchor = cite(files, "a.py", "remember this")
    assert anchor.facts == []
    assert check(anchor, Files(files)).status == VERIFIED
    assert check(anchor, Files({"a.py": "X = 1\n"})).status == CHANGED
    assert check(anchor, Files({})).status == MISSING


# Constants the cited code reads ----------------------------------------------------------

DEPS = {
    "settings.py": "TIMEOUT = 30\nOTHER = 1\n",
    "app.py": "from settings import TIMEOUT\n\ndef f():\n    return TIMEOUT\n",
}


def test_constant_defined_in_a_file_that_was_deleted_but_exists_in_one_other_is_not_lost():
    after = {"app.py": DEPS["app.py"], "config/settings.py": "TIMEOUT = 30\n"}
    result = judge(DEPS, after, "app.py", "return TIMEOUT")
    assert result.status == VERIFIED


def test_constant_in_two_places_after_the_defining_file_vanished_is_lost():
    after = {
        "app.py": DEPS["app.py"],
        "a/s1.py": "TIMEOUT = 30\n",
        "b/s2.py": "TIMEOUT = 30\n",
    }
    result = judge(DEPS, after, "app.py", "return TIMEOUT")
    assert result.status == CHANGED
    assert [k.split(" = ")[0] for _, k in result.lost] == ["TIMEOUT"]
    # ... unless one of the two still has the old file's name
    after["a/settings.py"] = after.pop("a/s1.py")
    assert judge(DEPS, after, "app.py", "return TIMEOUT").status == VERIFIED


def test_constant_gone_altogether_is_lost():
    after = {"app.py": DEPS["app.py"]}
    assert judge(DEPS, after, "app.py", "return TIMEOUT").status == CHANGED


def test_import_pointing_somewhere_else_is_noticed_even_if_the_old_file_still_has_the_name():
    after = {
        "settings.py": "TIMEOUT = 30\n",
        "other.py": "TIMEOUT = 99\n",
        "app.py": "from other import TIMEOUT\n\ndef f():\n    return TIMEOUT\n",
    }
    assert judge(DEPS, after, "app.py", "return TIMEOUT").status == CHANGED


def test_typescript_constant_in_a_file_that_stopped_parsing_is_lost_not_unchecked():
    files = {
        "config.ts": "export const MAX = 10;\n",
        "app.ts": "import { MAX } from './config';\nexport const f = () => MAX;\n",
    }
    after = edit(files, "config.ts", "export const MAX = 10;", "export const MAX = (( 10;")
    assert judge(files, after, "app.ts", "=> MAX").status == CHANGED


def test_find_constant_gives_up_after_three_hops():
    tree = Files(
        {
            "a.py": "from b import V\n",
            "b.py": "from c import V\n",
            "c.py": "from d import V\n",
            "d.py": "from e import V\n",
            "e.py": "V = 1\n",
        }
    )
    parsed = parse_file("a.py", tree.read("a.py"))
    assert find_constant(tree, "a.py", parsed, "V") is None
    short = Files({**tree.files, "d.py": "V = 1\n"})
    assert find_constant(short, "a.py", parsed, "V") == ("d.py", short_key(short))


def short_key(tree):
    return parse_file("d.py", tree.read("d.py")).constants["V"]


def test_find_constant_survives_import_cycles():
    tree = Files({"a.py": "from b import V\n", "b.py": "from a import V\n"})
    parsed = parse_file("a.py", tree.read("a.py"))
    assert find_constant(tree, "a.py", parsed, "V") is None


# _resembles and _prefer_same_name --------------------------------------------------------


def test_look_alike_guard_rejects_unparsable_candidates_and_low_overlap():
    files = {"a.py": "class C:\n    def f(self, a):\n        return a + 1\n        pass\n"}
    anchor = cite(files, "a.py", "return a")
    assert detectors._resembles("b.py", files["a.py"], anchor)
    assert not detectors._resembles("b.py", "class C:\n    pass\n", anchor)
    assert not detectors._resembles("b.py", "class C(:\n", anchor)
    anchor.shape = ""  # an anchor from before shapes were recorded cannot be compared
    assert detectors._resembles("b.py", "class C(:\n", anchor)


def test_prefer_same_name_keeps_all_candidates_when_none_match():
    homes = [("a/x.py", None), ("b/y.py", None)]
    assert detectors._prefer_same_name("old/z.py", homes) == homes
    assert detectors._prefer_same_name("old/x.py", homes) == [("a/x.py", None)]


# Baselines used by the benchmark ----------------------------------------------------------

CODE = (
    "TIMEOUT = 30\n\n\nclass Client:\n    def get(self, url):\n        return send(url, TIMEOUT)\n"
)


def flagged(after, needle="return send", before=None):
    anchor = cite(before or {"c.py": CODE}, "c.py", needle)
    tree = Files(after)
    return {name: detect(anchor, tree) for name, detect in DETECTORS.items()}


def test_every_detector_is_registered_by_name():
    assert set(DETECTORS) == {
        "never-check",
        "file-deleted",
        "file-hash",
        "line-range",
        "line-search",
        "line-search+moves",
        "symbol-hash",
        "symbol-ast-hash",
        "cogni-no-moves",
        "cogni-no-deps",
        "cogni-no-guards",
        "cogni",
    }


def test_nothing_changed_flags_nothing():
    assert not any(flagged({"c.py": CODE}).values())


def test_a_comment_added_above_flags_only_the_cruder_baselines():
    flags = flagged({"c.py": "# note\n" + CODE})
    assert flags["file-hash"] and flags["line-range"] and flags["symbol-hash"] is False
    assert not flags["line-search"] and not flags["symbol-ast-hash"] and not flags["cogni"]
    # the symbol text did not change, only its position
    assert flags["never-check"] is False and flags["file-deleted"] is False


def test_reformatting_the_function_flags_text_baselines_but_not_syntax_ones():
    reformatted = CODE.replace("send(url, TIMEOUT)", "send(url,   TIMEOUT)")
    flags = flagged({"c.py": reformatted})
    assert flags["file-hash"] and flags["line-range"] and flags["symbol-hash"]  # exact text
    assert not flags["line-search"]  # ignores whitespace
    assert not flags["symbol-ast-hash"] and not flags["cogni"]


def test_a_real_edit_flags_everything_that_looks_at_the_code():
    flags = flagged({"c.py": CODE.replace("send(url, TIMEOUT)", "send(url)")})
    for name in DETECTORS:
        assert flags[name] is (name not in ("never-check", "file-deleted")), name


def test_a_constant_change_is_seen_only_by_the_detectors_that_follow_constants():
    flags = flagged({"c.py": CODE.replace("TIMEOUT = 30", "TIMEOUT = 5")})
    assert flags["cogni"] and flags["cogni-no-moves"] and flags["cogni-no-guards"]
    assert not flags["cogni-no-deps"]
    assert not flags["line-search"] and not flags["symbol-hash"]
    assert flags["file-hash"]


def test_a_new_condition_is_seen_only_by_the_detectors_that_follow_guards():
    before = {"c.py": "def f(x):\n    send(x)\n"}
    after = {"c.py": "def f(x):\n    if x:\n        send(x)\n"}
    flags = flagged(after, "send(x)", before)
    assert flags["cogni"] and flags["cogni-no-moves"] and flags["cogni-no-deps"]
    assert not flags["cogni-no-guards"]


def test_deleting_the_file_is_flagged_by_everything_except_never():
    flags = flagged({})
    assert flags.pop("never-check") is False
    assert all(flags.values())


def test_moving_the_code_is_followed_only_by_the_move_aware_detectors():
    flags = flagged({"net/http.py": CODE})
    assert flags["file-deleted"] and flags["file-hash"] and flags["line-search"]
    assert flags["line-range"] and flags["symbol-hash"] and flags["symbol-ast-hash"]
    assert flags["cogni-no-moves"]
    assert not flags["cogni"] and not flags["line-search+moves"]


def test_line_search_with_moves_stops_at_two_copies():
    flags = flagged({"a/x.py": CODE, "b/y.py": CODE})
    assert flags["line-search+moves"] and flags["cogni"]


def test_line_search_with_moves_prefers_the_file_with_the_same_name():
    flags = flagged({"a/c.py": CODE, "b/other.py": CODE})
    assert not flags["line-search+moves"] and not flags["cogni"]


def test_text_edit_of_a_file_that_still_exists_is_not_called_a_move():
    flags = flagged({"c.py": CODE.replace("send(url, TIMEOUT)", "send(url)"), "x.py": CODE})
    assert flags["line-search+moves"] and flags["cogni"]


def test_symbol_hash_baselines_on_unparsable_and_missing_symbols():
    broken = flagged({"c.py": "def (:\n"})
    assert broken["symbol-hash"] and broken["symbol-ast-hash"]
    renamed = flagged({"c.py": CODE.replace("class Client", "class Other")})
    assert renamed["symbol-hash"] and renamed["symbol-ast-hash"]


def test_symbol_hash_of_module_level_citation_covers_the_whole_file():
    before = {"c.py": CODE}
    flags = flagged({"c.py": CODE.replace("send(url", "send(urls")}, "TIMEOUT = 30", before)
    assert flags["symbol-hash"] and flags["symbol-ast-hash"]  # the file changed
    assert not flags["cogni"]  # but the cited constant did not


# evidence.capture and friends -------------------------------------------------------------


def test_capture_refuses_bad_ranges_and_blank_lines():
    source = "a = 1\n\nb = 2\n"
    with pytest.raises(ValueError, match="has 3 lines; cannot cite 4-4"):
        capture("a.py", source, 4, 4)
    with pytest.raises(ValueError, match="cannot cite 0-1"):
        capture("a.py", source, 0, 1)
    with pytest.raises(ValueError, match="cannot cite 3-2"):
        capture("a.py", source, 3, 2)
    with pytest.raises(ValueError, match="is blank"):
        capture("a.py", source, 2, 2)


def test_capture_of_a_file_that_does_not_parse_keeps_only_the_text():
    anchor = capture("a.py", "def (:\n    x\n", 2, 2)
    assert anchor.facts == [] and anchor.text == "    x" and anchor.python == ""
    other = capture("notes.md", "# title\nsome words\n", 2, 2)
    assert other.facts == [] and other.symbol == ""


def test_capture_records_the_python_that_read_it_and_the_enclosing_symbol():
    anchor = capture("a.py", "class A:\n    def f(self):\n        return 1\n", 3, 3)
    assert anchor.symbol == "A.f"
    assert anchor.python == python_label()
    assert anchor.symbol_text_hash == digest("    def f(self):\n        return 1")
    assert anchor.shape  # a fingerprint of the enclosing class, used to recognise a move


def test_capture_only_watches_the_one_parameter_asked_for():
    source = "def f(a, b=1, c=2):\n    return a\n"
    everything = capture("a.py", source, 1, 1)
    one = capture("a.py", source, 1, 1, only=("f", "b"))
    assert len(one.facts) == 1 and one.facts[0][1].startswith("param b=")
    assert len(everything.facts) > len(one.facts)


def test_a_fact_that_occurs_twice_is_recorded_twice():
    source = "def f():\n    log()\n    work()\n    log()\n"
    anchor = capture("a.py", source, 2, 2)
    assert len(anchor.facts) == 2 and anchor.facts[0] == anchor.facts[1]
    one_copy_gone = {"a.py": "def f():\n    log()\n    work()\n"}
    assert judge({"a.py": source}, one_copy_gone, "a.py", "log()").status == CHANGED


def test_symbol_helpers():
    source = "class A:\n    def f(self):\n        return 1\n\nX = 1\n"
    parsed = parse_file("a.py", source)
    assert symbol_text(source, parsed, "") == source
    assert symbol_text(source, parsed, "A.f") == "    def f(self):\n        return 1"
    assert symbol_text(source, parsed, "Nope") is None
    assert "A|class" in symbol_ast_form(parsed, "A")
    assert "|X = " in symbol_ast_form(parsed, "")
    assert shape_of(parsed, "A") and shape_of(parsed, "Nope") == set()
    assert symbol_range(source, "A.f") == (2, 3)


def test_symbol_range_explains_what_it_could_not_find():
    with pytest.raises(ValueError, match="no function or class named 'zz'; found: A, A.f"):
        symbol_range("class A:\n    def f(self): pass\n", "zz")
    with pytest.raises(ValueError, match=r"\(file does not parse\)"):
        symbol_range("def (:\n", "zz")


def test_syntax_problem_and_cannot_parse_messages():
    assert syntax_problem("x = 1\n") == ""
    assert syntax_problem("def f(:\n") == "line 1: invalid syntax"
    assert syntax_problem("x = 1\x00") == "source code string cannot contain null bytes"
    assert syntax_problem("x = " + "(" * 400 + ")" * 400).startswith("line 1:")
    assert "TypeScript grammar" in cannot_parse("a.ts", "((")
    here = python_label()
    assert f"does not parse under Python {here}" in cannot_parse("a.py", "def (:\n")
    newer = cannot_parse("a.py", "def (:\n", remembered="99.1")
    assert "newer syntax" in newer and "99.1" in newer
    older = cannot_parse("a.py", "def (:\n", remembered="2.7")
    assert "does not parse under Python" in older  # a memory from an older Python proves nothing
    assert "does not parse under" in cannot_parse("a.py", "def (:\n", remembered="garbage")


def test_a_bom_does_not_stop_a_file_from_parsing():
    assert parse_file("a.py", "\ufeffX = 1\n") is not None
    assert parse_file("a.py", "x = 1\x00") is None


def test_anchor_round_trips_through_a_dict_and_ignores_unknown_fields():
    anchor = capture("a.py", "def f(a=1):\n    return a\n", 1, 1)
    data = anchor.to_dict() | {"added_by_a_newer_cogni": [1, 2]}
    again = Anchor.from_dict(data)
    assert again == anchor
    assert again.facts == anchor.facts and isinstance(again.facts[0], tuple)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"path": 3}, "path is not text"),
        ({"text": None}, "text is not text"),
        ({"start": "1"}, "start is not a number"),
        ({"start": True}, "start is not a number"),
        ({"end": 1.5}, "end is not a number"),
        ({"caution_level": "1"}, "caution_level is not a number"),
        ({"path": "a\x1b[2J.py"}, "path contains control characters"),
        ({"symbol": "a\nb"}, "symbol contains control characters"),
        ({"facts": [["only one"]]}, "facts is malformed"),
        ({"facts": ["ab"]}, "facts is malformed"),
        ({"deps": [["a", 1]]}, "deps is malformed"),
        ({"reads": [["a", "b"]]}, "reads is malformed"),
        ({"deps": [["a\x00", "k"]]}, "a path contains control characters"),
        ({"guards": [["s", "k", [1]]]}, "guards is malformed"),
        ({"exits": [["s", "k", "no"]]}, "exits is malformed"),
        ({"readable": []}, "readable is malformed"),
        ({"readable": {"k": 1}}, "readable is malformed"),
    ],
)
def test_hand_edited_anchor_data_is_refused_with_a_reason(change, message):
    data = {"path": "a.py", "start": 1, "end": 1, "text": "x = 1"} | change
    with pytest.raises(ValueError, match=message):
        Anchor.from_dict(data)


@pytest.mark.xfail(
    strict=True,
    reason="BUG: _check_types validates 'symbol_hash' and 'ast_hash', but the fields are named "
    "symbol_text_hash and symbol_ast_hash, so a non-text value in those two is accepted",
)
@pytest.mark.parametrize("field", ["symbol_text_hash", "symbol_ast_hash"])
def test_symbol_hash_fields_are_type_checked(field):
    data = {"path": "a.py", "start": 1, "end": 1, "text": "x = 1", field: 5}
    with pytest.raises(ValueError):
        Anchor.from_dict(data)


def test_a_memory_with_a_malformed_layout_is_refused_as_a_whole():
    from cogni.store import Memory

    data = {
        "id": "abcd1234",
        "text": "t",
        "anchors": [{"path": "a.py", "start": 1, "end": 1, "text": "x", "layout": [["s", "k", 5]]}],
    }
    with pytest.raises(ValueError, match="malformed memory"):
        Memory.from_dict(data)
