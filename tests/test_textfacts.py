"""Files that are neither Python nor TypeScript: key paths for YAML, JSON, TOML and INI,
and text with indentation and context for everything else."""

import json
import time

import pytest

from cogni import render, textfacts
from cogni.cli import main
from cogni.detectors import CHANGED, MISSING, VERIFIED, check
from cogni.evidence import Anchor, capture
from cogni.store import Store

YAML = """\
prod:
  debug: false
  name: shop
dev:
  debug: true
"""


def anchor_for(tree, path, start, end=None):
    return capture(path, tree.read(path), start, end or start)


def verdict(path, before, after, start, end=None, make_tree=None):
    anchor = capture(path, before, start, end or start)
    tree = _Tree({path: after})
    return check(anchor, tree), anchor


class _Tree:
    def __init__(self, files):
        self.files = files

    def read(self, path):
        return self.files.get(path)

    def code_files(self, like):
        return sorted(self.files)


def status(path, before, after, start, end=None):
    return verdict(path, before, after, start, end)[0]


# --- the reproduction from the review --------------------------------------------------


def test_yaml_line_moved_under_another_key_is_outdated():
    after = "prod:\n  name: shop\ndev:\n  debug: false\n  extra: 1\n"
    found, anchor = verdict("c.yml", YAML, after, 2)
    assert anchor.tkind == "yaml" and anchor.tfacts == [("prod.debug", "false")]
    assert found.status == CHANGED
    assert found.lost == (("", "prod.debug = false"),)


def test_yaml_value_changed_is_outdated_and_says_what_it_is_now():
    found = status("c.yml", YAML, YAML.replace("debug: false", "debug: true"), 2)
    assert found.status == CHANGED and found.lost == (("", "prod.debug = false"),)
    now = textfacts.now_value(
        capture("c.yml", YAML, 2, 2), YAML.replace("debug: false", "debug: true"), "prod.debug"
    )
    assert now == "prod.debug = true"


def test_yaml_key_removed_is_outdated():
    assert status("c.yml", YAML, "prod:\n  name: shop\n", 2).status == CHANGED


def test_yaml_missing_file_is_missing():
    anchor = capture("c.yml", YAML, 2, 2)
    assert check(anchor, _Tree({})).status == MISSING


# --- changes that must stay verified ------------------------------------------------------


@pytest.mark.parametrize(
    "after",
    [
        "# config\n\n" + YAML,
        YAML.replace("prod:\n", "prod:\n\n  # tuned for speed\n"),
        YAML.replace("debug: false", "debug: false   # keep off"),
        YAML.replace("  debug: false", "    debug: false").replace("  name", "    name"),
        YAML.replace("debug: false", 'debug: false # a "quoted" note'),
        "dev:\n  debug: true\n" + YAML.split("dev:")[0],  # blocks reordered
        YAML + "\n\n# trailing\n",
        YAML.replace("\n", "\r\n"),
    ],
)
def test_yaml_harmless_edits_stay_verified(after):
    found = status("c.yml", YAML, after, 2)
    assert found.status == VERIFIED and not found.cautions, found


def test_yaml_verified_reports_the_new_line():
    found = status("c.yml", YAML, "# a\n# b\n" + YAML, 2)
    assert found.status == VERIFIED and found.lines == (4, 4)


def test_yaml_quoting_style_is_ignored_but_quoted_vs_plain_is_not():
    before = "a:\n  name: 'shop'\n"
    assert status("c.yml", before, 'a:\n  name: "shop"\n', 2).status == VERIFIED
    assert status("c.yml", before, "a:\n  name: shop\n", 2).status == CHANGED


def test_yaml_cited_key_with_children_ignores_unrelated_children():
    before = "prod:\n  debug: false\n  name: shop\n"
    assert status("c.yml", before, "prod:\n  debug: false\n  name: other\n", 1).status == VERIFIED
    assert status("c.yml", before, "staging:\n  debug: false\n", 1).status == CHANGED


# --- duplicates, lists, nesting ----------------------------------------------------------


def test_yaml_duplicate_key_added_later_overrides_and_is_flagged():
    before = "a: 1\nb: 2\n"
    after = "a: 1\nb: 2\na: 9\n"
    assert status("c.yml", before, after, 1).status == CHANGED  # the last `a` wins: 9


def test_yaml_duplicate_key_with_same_last_value_has_a_caution():
    before = "a: 1\nb: 2\n"
    found = status("c.yml", before, "a: 0\nb: 2\na: 1\n", 1)
    assert found.status == VERIFIED and "appears 2 times" in found.cautions[0]


def test_yaml_citing_one_of_two_duplicate_keys_tracks_that_one():
    before = "a: 1\nb: 2\na: 3\n"
    anchor = capture("c.yml", before, 3, 3)
    assert anchor.tfacts == [("a #2", "3")]
    assert check(anchor, _Tree({"c.yml": before})).status == VERIFIED
    assert check(anchor, _Tree({"c.yml": "a: 1\nb: 2\na: 4\n"})).status == CHANGED
    assert check(anchor, _Tree({"c.yml": "a: 1\nb: 2\n"})).status == CHANGED


LISTS = """\
servers:
  - name: alpha
    port: 80
  - name: beta
    port: 443
tags:
  - web
  - [a, b]
matrix:
  -
    - 1
    - 2
"""


def test_yaml_nested_lists_get_paths():
    nodes = textfacts.scan("yaml", "c.yml", LISTS)
    paths = {n.path: n.value for n in nodes}
    assert paths["servers[1].port"] == "443"
    assert paths["tags[0]"] == "web" and paths["tags[1]"] == "[a,b]"
    assert paths["matrix[0][1]"] == "2"
    assert paths["servers"] == "[...]"


def test_yaml_list_item_value_changed_is_outdated():
    assert status("c.yml", LISTS, LISTS.replace("port: 443", "port: 8443"), 5).status == CHANGED


def test_yaml_list_item_moved_to_other_position_is_verified_with_a_caution():
    after = LISTS.replace("  - web\n", "  - new\n  - web\n")
    found = status("c.yml", LISTS, after, 7)
    assert found.status == VERIFIED
    assert found.cautions == ("list position changed: tags[0] is now tags[1]",)


def test_yaml_list_item_removed_is_outdated():
    assert status("c.yml", LISTS, LISTS.replace("  - web\n", ""), 7).status == CHANGED


def test_yaml_sequence_at_the_same_indent_as_its_key():
    text = "deps:\n- a\n- b\nother: 1\n"
    paths = {n.path: n.value for n in textfacts.scan("yaml", "c.yml", text)}
    assert paths == {"deps": "[...]", "deps[0]": "a", "deps[1]": "b", "other": "1"}


def test_yaml_block_scalar_is_one_value_and_its_lines_belong_to_the_key():
    text = "script: |\n  echo one\n  echo two\nnext: 1\n"
    assert status("c.yml", text, text.replace("two", "three"), 3).status == CHANGED
    assert status("c.yml", text, "# x\n" + text, 3).status == VERIFIED
    paths = {n.path for n in textfacts.scan("yaml", "c.yml", text)}
    assert paths == {"script", "next"}  # the lines inside are not keys


def test_yaml_fully_nested_keys_with_colons_and_quotes():
    text = 'a:\n  "x: y": 1\n  url: http://h:80/p\n'
    paths = {n.path: n.value for n in textfacts.scan("yaml", "c.yml", text)}
    assert paths['a["x: y"]'] == "1" and paths["a.url"] == "http://h:80/p"


@pytest.mark.parametrize(
    "text",
    [
        "a: &x 1\nb: *x\n",  # anchors and aliases
        "base: &b\n  k: 1\nd:\n  <<: *b\n",  # merge keys
        "a: 1\n---\nb: 2\n",  # a second document
        "a: !!str 1\n",  # tags
        "a: long text\n  continued here\n",  # a multi-line plain scalar
        'a: "unfinished\n  string"\n',
        "a: [1,\n  2]\n",  # a flow list over lines
        "? complex\n: key\n",
        "a:\n\tb: 1\n",  # tab indentation
        "a:\n    b: 1\n  c: 2\n",  # inconsistent dedent
    ],
)
def test_yaml_the_reader_cannot_handle_falls_back_to_text(text):
    assert textfacts.scan("yaml", "c.yml", text) is None
    anchor = capture("c.yml", text, 1, 1)
    assert anchor.tkind == "text" and not anchor.tfacts


def test_yaml_fallback_to_text_keeps_indentation_significant():
    before = "base: &b\n  debug: false\nother:\n  x: 1\n"
    assert anchor_for(_Tree({"c.yml": before}), "c.yml", 2).tkind == "text"
    moved = "base: &b\n  x: 1\nother:\n  debug: false\n"
    assert status("c.yml", before, moved, 2).cautions == (
        "found elsewhere in the file, context differs",
    )
    shifted = before.replace("  debug: false", "    debug: false")
    assert status("c.yml", before, shifted, 2).status == CHANGED


def test_a_file_that_stops_being_readable_yaml_is_checked_as_text_with_a_caution():
    found = status("c.yml", YAML, YAML.replace("prod:", "prod: &p"), 2)
    assert found.status == VERIFIED
    assert "checked as text only" in found.cautions[0]


# --- JSON -------------------------------------------------------------------------------

JSON = """{
  "name": "app",
  "scripts": {
    "build": "tsc",
    "test": "jest"
  },
  "files": ["a", "b"],
  "list": [
    {"id": 1},
    {"id": 2}
  ]
}
"""


def test_json_key_paths():
    paths = {n.path: n.whole() for n in textfacts.scan("json", "p.json", JSON)}
    assert paths["scripts.build"] == '"tsc"' and paths["list[1].id"] == "2"
    assert paths["files"] == '["a","b"]'


def test_json_value_moved_to_another_object_is_outdated():
    after = JSON.replace('    "build": "tsc",\n', "").replace(
        '"name": "app",', '"name": "app", "build": "tsc",'
    )
    assert status("p.json", JSON, after, 4).status == CHANGED


def test_json_value_changed_is_outdated_and_reformatting_is_not():
    assert status("p.json", JSON, JSON.replace('"tsc"', '"swc"'), 4).status == CHANGED
    spaced = JSON.replace('"build": "tsc"', '"build"  :   "tsc"')
    assert status("p.json", JSON, spaced, 4).status == VERIFIED
    compact = json.dumps(json.loads(JSON), separators=(",", ":"))
    assert status("p.json", JSON, compact, 4).status == VERIFIED  # even one line


def test_json_whole_one_line_container_is_compared_by_content_not_layout():
    one = status("p.json", JSON, JSON.replace('["a", "b"]', '[\n "a",\n "b"\n ]'), 7)
    assert one.status == VERIFIED
    assert status("p.json", JSON, JSON.replace('["a", "b"]', '["a", "c"]'), 7).status == CHANGED


def test_json_whole_multiline_object_cited_is_checked_in_full():
    assert status("p.json", JSON, JSON.replace('"jest"', '"vitest"'), 3, 6).status == CHANGED
    assert status("p.json", JSON, JSON.replace('"jest"', '"vitest"'), 3).status == VERIFIED


def test_json_that_is_not_valid_json_is_read_as_text():
    text = '{\n  // comment\n  "a": 1,\n}\n'
    assert textfacts.scan("json", "t.json", text) is None
    assert capture("t.json", text, 3, 3).tkind == "text"


def test_json_duplicate_keys_are_tracked_like_yaml():
    text = '{"a": 1, "b": 2, "a": 3}'
    assert [n.path for n in textfacts.scan("json", "d.json", text)] == ["a", "b", "a"]


def test_json_list_of_objects_shift():
    after = JSON.replace('    {"id": 1},\n', '    {"id": 0},\n    {"id": 1},\n')
    found = status("p.json", JSON, after, 10)
    assert found.status == VERIFIED and "list position changed" in found.cautions[0]


# --- TOML --------------------------------------------------------------------------------

TOML = """\
[tool.ruff]
line-length = 100
select = [
    "E",   # errors
    "F",
]

[tool.pytest]
addopts = "-q"

[[servers]]
name = "a"

[[servers]]
name = "b"
a.b = 1
"""


def test_toml_paths():
    paths = {n.path: n.value for n in textfacts.scan("toml", "p.toml", TOML)}
    assert paths["tool.ruff.line-length"] == "100"
    assert paths["tool.ruff.select"] == '["E","F",]'
    assert paths["servers[1].name"] == '"b"' and paths["servers[1].a.b"] == "1"


def test_toml_value_under_another_table_is_outdated():
    moved = TOML.replace("line-length = 100\n", "").replace('addopts = "-q"', "line-length = 100")
    assert status("p.toml", TOML, moved, 2).status == CHANGED


def test_toml_comments_and_spacing_are_ignored_but_values_are_not():
    assert status("p.toml", TOML, TOML.replace("= 100", "=   100  # wide"), 2).status == VERIFIED
    assert status("p.toml", TOML, TOML.replace("= 100", "= 88"), 2).status == CHANGED


def test_toml_multiline_array_is_one_value():
    assert status("p.toml", TOML, TOML.replace('"F",', '"F", "W",'), 4).status == CHANGED
    assert status("p.toml", TOML, TOML.replace("# errors", "# the errors"), 4).status == VERIFIED


def test_toml_invalid_file_is_read_as_text():
    assert textfacts.scan("toml", "p.toml", "a = \nb = 1\n") is None
    assert textfacts.scan("toml", "p.toml", 'a = "unfinished\n') is None


# --- INI ---------------------------------------------------------------------------------

INI = """\
[flake8]
max-line-length = 100
exclude =
    build
    dist

[tool:pytest]
addopts = -q
"""


def test_ini_section_and_value_are_the_identity():
    after = INI.replace("max-line-length = 100\n", "").replace(
        "addopts = -q", "max-line-length = 100"
    )
    assert status("setup.cfg", INI, after, 2).status == CHANGED
    assert status("setup.cfg", INI, INI.replace("= 100", "=100"), 2).status == VERIFIED
    assert status("setup.cfg", INI, INI.replace("= 100", "= 79"), 2).status == CHANGED


def test_ini_continued_values_belong_to_their_key():
    assert status("setup.cfg", INI, INI.replace("dist", "out"), 4).status == CHANGED
    assert status("setup.cfg", INI, INI.replace("dist", "out"), 3).status == CHANGED


def test_properties_file():
    text = "# c\na.b=1\nlong=x \\\n  y\n"
    paths = {n.path: n.value for n in textfacts.scan("ini", "x.properties", text)}
    assert paths == {'["a.b"]': "1", "long": "x y"}


# --- other text files --------------------------------------------------------------------

JS = """\
function a() {
  if (!user) return;
  retries = 3;
}
function b() {
  retries = 3;
}
"""


def test_identical_line_elsewhere_in_a_js_file_no_longer_plainly_verifies():
    before = "function a() {\n  retries = 3;\n}\nfunction b() {\n  other();\n}\n"
    after = "function a() {\n  other();\n}\nfunction b() {\n  retries = 3;\n}\n"
    found = status("app.js", before, after, 2)
    assert found.status == VERIFIED
    assert found.cautions == ("found elsewhere in the file, context differs",)


def test_js_with_the_same_context_is_plainly_verified_even_after_moving():
    after = "// header\n\n" + JS.replace("  if (!user) return;\n", "  if (!user) return;\n\n")
    found = status("app.js", JS, after, 2)
    assert found.status == VERIFIED and not found.cautions and found.lines == (4, 4)


def test_js_text_that_is_gone_is_outdated_unless_a_copy_remains_elsewhere():
    gone = JS.replace("retries = 3;", "retries = 4;")
    assert status("app.js", JS, gone, 3).status == CHANGED
    copy = JS.replace("retries = 3;\n}\nfunction", "retries = 4;\n}\nfunction")
    found = status("app.js", JS, copy, 3)  # function b still has the same line
    assert found.status == VERIFIED
    assert found.cautions == ("found elsewhere in the file, context differs",)


def test_js_indentation_is_significant():
    before = "if (a) {\n  x();\n}\n"
    assert status("a.js", before, "if (a) {\nx();\n}\n", 2).status == CHANGED
    assert status("a.js", before, "if (a) {\n    x();\n}\n", 2).status == CHANGED
    assert status("a.js", before, "if (a) {\n  x();   \n}\n", 2).status == VERIFIED
    assert status("a.js", before, "if (a) {\n  x(  );\n}\n", 2).status == CHANGED


def test_js_inner_whitespace_and_blank_lines_are_not_significant():
    before = "if (a) {\n  x(1,  2);\n}\n"
    assert status("a.js", before, "if (a) {\n\n  x(1, 2);\n}\n", 2).status == VERIFIED


def test_first_line_of_a_file_has_no_context_and_is_still_found():
    before = "#!/bin/sh\nset -e\n"
    assert status("run.sh", before, before, 1).status == VERIFIED
    found = status("run.sh", before, "echo hi\n#!/bin/sh\n", 1)
    assert found.status == VERIFIED and found.cautions  # now preceded by something


def test_multi_line_block_in_a_dockerfile():
    before = "FROM python:3.12\nRUN pip install a\nRUN pip install b\n"
    assert status("Dockerfile", before, before.replace("3.12", "3.12"), 2, 3).status == VERIFIED
    assert (
        status("Dockerfile", before, before.replace("install b", "install c"), 2, 3).status
        == CHANGED
    )


def test_markdown_heading_context():
    before = "# A\n\nUse port 80.\n\n# B\n\nUse port 80.\n"
    after = "# A\n\nUse port 9.\n\n# B\n\nUse port 80.\n"
    found = status("README.md", before, after, 3)
    assert found.cautions == ("found elsewhere in the file, context differs",)


# --- the output -------------------------------------------------------------------------


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_reproduction_through_the_store_and_the_output(repo):
    (repo / "c.yml").write_text(YAML)
    store = Store()
    memory = store.remember("prod debug is off", ["c.yml:2"])
    assert store.verify(memory).status == VERIFIED
    (repo / "c.yml").write_text("prod:\n  name: shop\ndev:\n  debug: false\n")
    item = store.verify(store.get(memory.id))
    assert item.status == CHANGED
    text = render.checked(item, store.tree())
    assert "OUTDATED" in text and "no longer found: prod.debug = false" in text


def test_the_output_says_a_text_file_is_checked_as_text_only(repo):
    (repo / "app.js").write_text(JS)
    store = Store()
    memory = store.remember("a retries three times", ["app.js:3"])
    assert any("JavaScript" in w and "text only" in w for w in memory.warnings)
    assert "checked as text only" in render.saved(memory)
    text = render.checked(store.verify(memory), store.tree())
    assert "(checked as text only: JavaScript is not parsed)" in text


def test_a_caution_is_shown_for_a_block_found_elsewhere(repo):
    (repo / "run.sh").write_text("echo a\nset -e\necho b\nset -e\n")
    store = Store()
    memory = store.remember("strict mode", ["run.sh:4"])
    (repo / "run.sh").write_text("echo a\nset -e\necho c\n")
    text = render.checked(store.verify(store.get(memory.id)), store.tree())
    assert "VERIFIED WITH A CAUTION" in text
    assert "found elsewhere in the file, context differs" in text


def test_structured_files_do_not_get_the_text_only_note(repo):
    (repo / "c.yml").write_text(YAML)
    store = Store()
    memory = store.remember("prod debug off", ["c.yml:2"])
    assert "text only" not in render.saved(memory)
    assert "text only" not in render.checked(store.verify(memory), store.tree())


def test_confirm_reanchors_a_moved_yaml_key_under_the_same_path(repo):
    (repo / "c.yml").write_text(YAML)
    store = Store()
    memory = store.remember("prod debug off", ["c.yml:2"])
    (repo / "c.yml").write_text("# top\n" + YAML)
    store.confirm(memory.id)
    again = store.get(memory.id)
    assert again.anchors[0].start == 3 and again.anchors[0].tfacts == [("prod.debug", "false")]


def test_confirm_refuses_when_the_key_moved_to_another_parent(repo):
    (repo / "c.yml").write_text(YAML)
    store = Store()
    memory = store.remember("prod debug off", ["c.yml:2"])
    (repo / "c.yml").write_text("prod:\n  name: shop\ndev:\n  debug: false\n")
    with pytest.raises(Exception, match="has changed"):
        store.confirm(memory.id)


def test_a_secret_in_a_cited_structured_value_is_still_refused(repo):
    (repo / "c.yml").write_text("a:\n  password: 'hunter2!hunter2'\n")
    with pytest.raises(Exception, match="secret"):
        Store().remember("x", ["c.yml:2"])


def test_the_line_before_the_block_is_stored_hashed_not_copied(repo):
    (repo / "run.sh").write_text(
        'export TOKEN="ghp_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"\nset -e\n'
    )
    store = Store()
    store.remember("strict mode", ["run.sh:2"])
    stored = next(store.folder.glob("*.json")).read_text()
    assert "ghp_" not in stored


def test_cli_check_still_exits_1_on_the_reproduction(repo, capsys):
    (repo / "c.yml").write_text(YAML)
    Store().remember("prod debug off", ["c.yml:2"])
    assert main(["check"]) == 0
    (repo / "c.yml").write_text("prod:\n  name: shop\ndev:\n  debug: false\n")
    assert main(["check"]) == 1
    assert "prod.debug = false" in capsys.readouterr().out


# --- memories written by the current (older) code -----------------------------------------


def old_memory(path, text, start, end):
    """What the version before this change wrote: no tkind, tfacts or tcontext."""
    return {
        "id": "abcd1234",
        "text": "old note",
        "created": "2026-12-01T00:00:00+00:00",
        "updated": "2026-12-01T00:00:00+00:00",
        "history": [],
        "anchors": [
            {
                "path": path,
                "start": start,
                "end": end,
                "text": text,
                "symbol": "",
                "facts": [],
                "file_hash": "0123456789abcdef",
                "symbol_text_hash": "",
                "symbol_ast_hash": "",
                "deps": [],
                "reads": [],
                "guards": [],
                "exits": [],
                "layout": [],
                "caution_level": 1,
                "shape": "",
                "readable": {},
                "python": "",
            }
        ],
    }


def test_old_anchors_are_checked_exactly_as_before(repo):
    store = Store()
    store.folder.mkdir(parents=True, exist_ok=True)
    (repo / "c.yml").write_text(YAML)
    data = old_memory("c.yml", "  debug: false", 2, 2)
    (store.folder / "abcd1234.json").write_text(json.dumps(data))
    memory = store.get("abcd1234")
    assert memory.anchors[0].tkind == "" and memory.anchors[0].tfacts == []
    assert store.verify(memory).status == VERIFIED
    # The old, loose rule: the same line anywhere still verifies, and whitespace is ignored.
    (repo / "c.yml").write_text("prod:\n  name: shop\ndev:\n  debug: false\n")
    assert store.verify(store.get("abcd1234")).status == VERIFIED
    (repo / "c.yml").write_text("prod:\n  name: shop\n")
    assert store.verify(store.get("abcd1234")).status == CHANGED
    # Old anchors get no new cautions, but the output still says how weak the check is.
    (repo / "c.yml").write_text(YAML)
    text = render.checked(store.verify(store.get("abcd1234")), store.tree())
    assert "(checked as text only)" in text and "CAUTION" not in text


def test_old_anchor_round_trips_without_gaining_fields_that_change_its_check():
    anchor = Anchor.from_dict(old_memory("a.js", "x = 1", 1, 1)["anchors"][0])
    assert anchor.tkind == "" and check(anchor, _Tree({"a.js": "  x  =  1"})).status == VERIFIED


def test_new_fields_are_validated_when_loading_a_memory_file():
    base = old_memory("c.yml", "a: 1", 1, 1)["anchors"][0]
    for bad in ({"tkind": 3}, {"tfacts": [["only one"]]}, {"tcontext": []}, {"tfacts": "x"}):
        with pytest.raises(ValueError):
            Anchor.from_dict({**base, **bad})
    newer = Anchor.from_dict({**base, "tkind": "yaml", "tfacts": [["a", "1"]], "future": 1})
    assert newer.tfacts == [("a", "1")]


def test_python_and_typescript_citations_are_untouched(repo):
    (repo / "m.py").write_text("X = 1  # c\n")
    (repo / "t.ts").write_text("export const x = 1;\n")
    for name in ("m.py:1", "t.ts:1"):
        anchor = Store().remember("n " + name, [name]).anchors[0]
        assert anchor.tkind == "" and anchor.tfacts == [] and anchor.tcontext == ""
    (repo / "broken.py").write_text("def f(:\n  pass\n")
    assert Store().remember("b", ["broken.py:2"]).anchors[0].tkind == ""


def test_a_hand_written_tkind_on_a_python_path_is_ignored():
    anchor = Anchor("m.py", 1, 1, "x = 1", tkind="text", tcontext="zzz")
    assert check(anchor, _Tree({"m.py": "# c\nx = 1\n"})).status == VERIFIED


# --- hostile input -----------------------------------------------------------------------


def test_deeply_nested_json_does_not_crash():
    deep = "[" * 5000 + "]" * 5000
    assert textfacts.scan("json", "d.json", deep) is None
    deep = '{"a":' * 200 + "1" + "}" * 200
    assert textfacts.scan("json", "d.json", deep) is None  # beyond our depth limit
    anchor = capture("d.json", deep, 1, 1)
    assert anchor.tkind == "text"


def test_deeply_nested_yaml_does_not_crash():
    text = "".join("  " * i + f"k{i}:\n" for i in range(500)) + "  " * 500 + "v: 1\n"
    assert textfacts.scan("yaml", "d.yml", text) is None
    flow = "a: " + "[" * 5000 + "]" * 5000 + "\n"
    anchor = capture("d.yml", flow, 1, 1)
    assert anchor.tkind in ("text", "yaml")
    dashes = "- " * 5000 + "x\n"
    assert textfacts.scan("yaml", "d.yml", dashes) is None


def test_huge_files_are_scanned_in_reasonable_time():
    many = "".join(f"k{i}: {i}\n" for i in range(40_000))
    started = time.time()
    anchor = capture("big.yml", many, 20_000, 20_000)
    assert anchor.tfacts == [("k19999", "19999")]
    found = check(anchor, _Tree({"big.yml": many}))
    assert found.status == VERIFIED and time.time() - started < 10
    toobig = "".join(f"k{i}: 1\n" for i in range(textfacts.MAX_LINES + 1))
    assert textfacts.scan("yaml", "big.yml", toobig) is None
    assert capture("big.yml", toobig, 5, 5).tkind == "text"


def test_a_wide_json_array_is_not_quadratic():
    text = "[" + ",".join(["1"] * 100_500) + "]"
    started = time.time()
    assert textfacts.scan("json", "w.json", text) is None  # beyond the node limit
    assert time.time() - started < 10


def test_many_nested_containers_in_json_stay_fast():
    text = '{"a":' + "[" * 60 + "1" + "]" * 60 + "}"
    started = time.time()
    nodes = textfacts.scan("json", "n.json", text)
    assert nodes is not None and time.time() - started < 5


def test_binary_and_odd_bytes_do_not_crash():
    blob = "\x00\x01\x02{[:::---\ufffd\n" * 50
    for path in ("a.yml", "a.json", "a.toml", "a.ini", "a.js", "a.properties"):
        anchor = capture(path, blob + "x: 1\n", 51, 51)
        check(anchor, _Tree({path: blob + "x: 2\n"}))
        check(anchor, _Tree({path: "\x00"}))
        check(anchor, _Tree({path: ""}))


def test_citing_blank_or_comment_only_lines_in_yaml_is_text():
    text = "# note\na: 1\n"
    anchor = capture("c.yml", text, 1, 1)
    assert anchor.tkind == "text" and anchor.tfacts == []
    assert check(anchor, _Tree({"c.yml": "# note\na: 2\n"})).status == VERIFIED
    assert check(anchor, _Tree({"c.yml": "# other\na: 2\n"})).status == CHANGED


def test_a_tampered_memory_with_a_huge_fact_list_does_not_hang():
    anchor = Anchor(
        "c.yml", 1, 1, "a: 1", tkind="yaml", tfacts=[(f"k{i}", "1") for i in range(50_000)]
    )
    started = time.time()
    assert check(anchor, _Tree({"c.yml": "a: 1\n"})).status == CHANGED
    assert time.time() - started < 10


def test_line_endings_and_bom_do_not_matter_for_text():
    before = "set -e\necho hi\n"
    assert status("run.sh", before, "\ufeffset -e\r\necho hi\r\n", 2).status == VERIFIED


# --- a UTF-8 byte order mark is not part of the first key ------------------------------

BOM = "﻿"
FILES = {
    "c.yml": "name: shop\nport: 80\n",
    "c.ini": "name = shop\n[db]\nport = 80\n",
    "c.json": '{"name": "shop", "port": 80}\n',
    "c.toml": 'name = "shop"\nport = 80\n',
}


@pytest.mark.parametrize("path", FILES)
def test_a_leading_byte_order_mark_is_not_part_of_the_first_key(path):
    plain = textfacts.scan(textfacts.kind_of(path), path, FILES[path])
    marked = textfacts.scan(textfacts.kind_of(path), path, BOM + FILES[path])
    assert plain and marked
    assert [(n.path, n.line, n.value) for n in marked] == [(n.path, n.line, n.value) for n in plain]
    assert not any(BOM in n.path for n in marked)


@pytest.mark.parametrize("path", FILES)
@pytest.mark.parametrize(("before", "after"), [("", BOM), (BOM, ""), (BOM, BOM), ("", "")])
def test_the_first_key_verifies_with_or_without_a_mark(path, before, after):
    source = FILES[path]
    anchor = capture(path, before + source, 1, 1)
    assert anchor.tkind == textfacts.kind_of(path) and not any(BOM in k for k, _ in anchor.tfacts)
    assert check(anchor, _Tree({path: after + source})).status == VERIFIED
    changed = source.replace("shop", "other")
    assert check(anchor, _Tree({path: after + changed})).status == CHANGED


def test_lines_are_counted_the_same_with_a_mark():
    text = BOM + "name: shop\nport: 80\n"
    anchor = capture("c.yml", text, 2, 2)
    assert anchor.tfacts == [("port", "80")]
    found = check(anchor, _Tree({"c.yml": text}))
    assert found.status == VERIFIED and found.lines == (2, 2)


def test_a_memory_made_before_the_mark_was_ignored_still_verifies():
    source = "name: shop\nport: 80\n"
    anchor = capture("c.yml", source, 1, 1)
    old = Anchor.from_dict(
        {**anchor.to_dict(), "tfacts": [[f'["{BOM}name"]', "shop"]]}  # how it was written
    )
    assert check(old, _Tree({"c.yml": BOM + source})).status == VERIFIED
    assert check(old, _Tree({"c.yml": source})).status == VERIFIED
    assert check(old, _Tree({"c.yml": source.replace("shop", "x")})).status == CHANGED
