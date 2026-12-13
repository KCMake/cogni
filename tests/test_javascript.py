"""JavaScript (.js .jsx .mjs .cjs) is parsed like TypeScript: harmless edits pass, meaningful ones
do not, and CommonJS (`module.exports`, `exports.x`, `Foo.prototype.m`, `require`) is understood."""

import dataclasses
import json
import shutil
from pathlib import Path

import pytest

from cogni import render
from cogni.detectors import check
from cogni.evidence import (
    DETECTOR_LEVEL,
    JAVASCRIPT,
    Anchor,
    capture,
    parse_file,
)
from cogni.store import Store
from cogni.worktree import WorkTree

CONFIG = """\
'use strict';

/** How long to wait, in milliseconds. */
const DEFAULT_TIMEOUT = 30;
var MAX_RETRIES = 3;

module.exports = {
  DEFAULT_TIMEOUT,
  LIMIT: 10,
  name: 'config',
};
exports.VERSION = '1.0';
"""

CLIENT = """\
'use strict';

const { DEFAULT_TIMEOUT } = require('./config');
const config = require('./config');
const express = require('express');

/**
 * Fetch a thing.
 * @param {string} url
 * @param {number} [timeout=DEFAULT_TIMEOUT]
 */
function get(url, timeout = DEFAULT_TIMEOUT, { retries = config.LIMIT, quiet } = {}, ...rest) {
  if (!url) {
    throw new TypeError('url required');
  }
  return fetch(url, { timeout, retries });
}

exports.get = get;
exports.post = function post(url, body = {}) {
  return send('POST', url, body);
};

function Pool(size, idle) {
  this.size = size || 4;
}

Pool.prototype.acquire = function acquire(wait = 100) {
  if (this.closed) throw new Error('closed');
  return wait;
};

class Client extends Base {
  static limit = 10;
  #secret = 1;
  retries = 3;

  constructor(opts = {}) {
    super(opts);
  }

  get size() {
    return this.#secret;
  }

  send(body, timeout = 5) {
    return body;
  }
}

module.exports = { get, Client, Pool, make(x = 2) { return x; } };
"""

VIEW = """\
import React from 'react';

export default function Card({ title = 'untitled', size = 4 }) {
  // a comment
  return (
    <div className="card">
      {/* the heading */}
      <h1>{title}</h1>
      <p>hello world</p>
    </div>
  );
}
"""


class Tree:
    def __init__(self, files):
        self.files = dict(files)

    def read(self, path):
        return self.files.get(path)

    def code_files(self, like):
        suffix = JAVASCRIPT if like.endswith(JAVASCRIPT) else (".ts", ".tsx")
        return sorted(p for p in self.files if p.endswith(suffix))


def line_of(source, needle):
    return next(i for i, line in enumerate(source.split("\n"), 1) if needle in line)


FILES = {"client.js": CLIENT, "config.js": CONFIG, "view.jsx": VIEW}


def verdict(needle, old, new, files=FILES, last=None):
    """Cite the line holding `needle` (in the first file that has it), apply one edit to every
    file, and check again."""
    before = Tree(files)
    path = next(name for name, text in files.items() if needle in text)
    source = before.read(path)
    row = line_of(source, needle)
    anchor = capture(path, source, row, last or row, tree=before)
    assert anchor.facts, "no facts recorded"
    assert anchor.detector == DETECTOR_LEVEL and not anchor.tkind
    assert old in "".join(files.values()), old
    after = Tree({name: text.replace(old, new) for name, text in files.items()})
    return check(anchor, after).status


@pytest.mark.parametrize(
    "needle, old, new",
    [
        ("function get(", "timeout = DEFAULT_TIMEOUT", "timeout=DEFAULT_TIMEOUT"),  # spacing
        ("function get(", " * @param {number} [timeout=DEFAULT_TIMEOUT]", " * @param {number} t"),
        ("function get(", "/**\n * Fetch a thing.", "/**\n * Fetch things.\n *"),  # JSDoc text
        ("function get(", "'use strict';", "'use strict'; // on"),  # a comment elsewhere
        ("throw new TypeError", "'url required'", '"url required"'),  # quote style
        (
            "throw new TypeError",
            "throw new TypeError('url required');",
            "throw new TypeError('url required')",
        ),
        ("return fetch", "{ timeout, retries }", "{\n    timeout,\n    retries,\n  }"),
        (
            "return fetch",
            "return fetch(url, { timeout, retries });",
            "return fetch(url, { timeout, retries }); // go",
        ),
        ("retries = 3", "retries = 3;", "retries = 3; // per host"),
        ("static limit", "static limit = 10;", "static limit = 10"),
        ("exports.get = get", "exports.get = get;", "exports.get = get"),
        ("DEFAULT_TIMEOUT = 30", "const DEFAULT_TIMEOUT = 30;", "const DEFAULT_TIMEOUT = 30 // ms"),
        ("DEFAULT_TIMEOUT = 30", "'use strict';", "'use strict';\n\n\n"),  # lines move
        ("function get(", "function get(url, timeout", "function get(\n  url,\n  timeout"),
        ("send(body", "timeout = 5", "timeout = 5,"),  # trailing comma
        ("size = 4", "size = 4 }", "size = 4, }"),
        ("hello world", "<p>hello world</p>", "<p>hello\n        world</p>"),  # JSX text re-wrapped
        ("<h1>", "{/* the heading */}", "{/* the title */}"),  # JSX comment
        ("<h1>", '<div className="card">', "<div className='card'>"),
        ("function get(", "require('./config')", 'require("./config")'),  # quote style in require
    ],
)
def test_harmless_edits_keep_the_memory(needle, old, new):
    assert verdict(needle, old, new) in ("verified", "moved")


@pytest.mark.parametrize(
    "needle, old, new",
    [
        ("function get(", "timeout = DEFAULT_TIMEOUT", "timeout = 5"),  # parameter default
        ("function get(", "DEFAULT_TIMEOUT = 30", "DEFAULT_TIMEOUT = 5"),  # in another file
        ("function get(", "retries = config.LIMIT", "retries = 7"),  # destructured default
        (
            "function get(",
            "{ retries = config.LIMIT, quiet } = {}",
            "{ retries = config.LIMIT, quiet }",
        ),
        ("function get(", "LIMIT: 10", "LIMIT: 12"),  # a constant read through `require`
        ("function get(", "function get(url,", "function get(href,"),
        ("function get(", "...rest", "...others"),
        ("throw new TypeError", "!url", "url === ''"),  # the guard around the throw
        ("throw new TypeError", "TypeError", "RangeError"),
        ("throw new TypeError", "'url required'", "'url needed'"),
        ("return fetch", "fetch(url", "fetch(url + '/'"),
        ("retries = 3", "retries = 3;", "retries = 4;"),  # class field
        ("static limit", "limit = 10", "limit = 11"),
        ("extends Base", "extends Base", "extends Other"),
        ("send(body", "timeout = 5", "timeout = 6"),
        ("send(body", "send(body, timeout = 5)", "send(timeout = 5, body)"),  # parameter order
        ("exports.get = get", "exports.get = get", "exports.get = post"),
        ("exports.get = get", "exports.get = get;", ""),  # export removed
        ("exports.post", "body = {}", "body = []"),  # `exports.x = function`
        ("Pool.prototype.acquire", "wait = 100", "wait = 10"),  # `Foo.prototype.m = function`
        ("this.closed", "if (this.closed)", "if (!this.closed)"),
        ("this.closed", "throw new Error('closed')", "throw new Error('shut')"),
        ("this.size = size", "size || 4", "size || 8"),  # a constructor function
        ("module.exports = {", "{ get, Client, Pool,", "{ get, Pool,"),  # removed from the exports
        ("make(x", "x = 2", "x = 3"),  # a method in `module.exports = {...}`
        ("DEFAULT_TIMEOUT = 30", "DEFAULT_TIMEOUT = 30", "DEFAULT_TIMEOUT = 31"),
        ("MAX_RETRIES", "MAX_RETRIES = 3", "MAX_RETRIES = 4"),  # `var`, old style
        ("exports.VERSION", "'1.0'", "'2.0'"),
        ("title = 'untitled'", "'untitled'", "'none'"),  # a destructured prop default in JSX
        ("hello world", "hello world", "hello there"),
        ("<h1>", "<h1>{title}</h1>", "<h2>{title}</h2>"),
    ],
)
def test_meaningful_edits_flag_the_memory(needle, old, new):
    assert verdict(needle, old, new) in ("changed", "missing")


def test_extensions_are_all_parsed_and_others_are_not():
    for name in ("a.js", "a.jsx", "a.mjs", "a.cjs"):
        parsed = parse_file(name, "export const A = 1;\n")
        assert parsed is not None and parsed.constants == {"A": "A = #51ef18e90a418159"}
    assert parse_file("a.json", "const A = 1;") is None


def test_jsx_in_a_dot_js_file_and_class_fields_parse():
    source = "class A { x = 1; static #y = 2; #z() {} }\nconst el = <A key='k'>{1}</A>;\n"
    parsed = parse_file("a.js", source)
    assert parsed is not None
    assert {"A.#z", "A"} <= set(parsed.scopes)
    assert any(u.scope == "A" and u.key.startswith("x = ") for u in parsed.units)


# --- CommonJS ------------------------------------------------------------------------------


def scopes(source, path="a.js"):
    parsed = parse_file(path, source)
    assert parsed is not None
    return parsed.scopes


def test_commonjs_assignments_are_scopes_named_by_what_they_assign():
    source = (
        "exports.a = function (x = 1) {};\n"
        "module.exports.b = (y) => y;\n"
        "Foo.prototype.run = function (z = 2) {};\n"
        "app.use = function (route) {};\n"
        "module.exports = { c(w = 3) {}, d: 4, nested: { e: 5 } };\n"
    )
    found = scopes(source)
    for name in (
        "exports.a",
        "module.exports.b",
        "Foo.run",  # `.prototype` is not part of the name
        "app.use",
        "module.exports",
        "module.exports.c",
        "module.exports.nested",
    ):
        assert name in found, (name, sorted(found))


def test_module_exports_with_a_function_or_class():
    found = scopes("module.exports = function make(a, b = 1) {};\n")
    assert "module.exports" in found
    found = scopes("module.exports = class Foo { m(x) {} };\n")
    assert {"module.exports", "module.exports.m"} <= set(found)
    found = scopes("exports = module.exports = function f() {};\n")
    assert "module.exports" in found


def test_commonjs_is_a_javascript_feature_only():
    source = "module.exports = { a: 1 };\nexports.f = function (x) {};\n"
    assert "module.exports" not in scopes(source, "a.ts")
    assert "exports.f" not in scopes(source, "a.ts")
    assert "module.exports" in scopes(source, "a.js")


def test_citing_a_parameter_of_an_assigned_function_by_name(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    (tmp_path / "client.js").write_text(CLIENT)
    (tmp_path / "config.js").write_text(CONFIG)
    monkeypatch.chdir(tmp_path)
    store = Store()
    for citation, first in [
        ("client.js::get(timeout)", "function get("),
        ("client.js::post(body)", "exports.post"),
        ("client.js::exports.post", "exports.post"),
        ("client.js::Pool.acquire(wait)", "Pool.prototype.acquire"),
        ("client.js::acquire", "Pool.prototype.acquire"),
        ("client.js::Client.send", "send(body"),
        ("client.js::Client.limit", "static limit"),
        ("client.js::make(x)", "make(x"),
        ("config.js::DEFAULT_TIMEOUT", "DEFAULT_TIMEOUT"),
        ("config.js::module.exports.LIMIT", "LIMIT"),
    ]:
        memory = store.remember("a fact", [citation])
        assert first in memory.anchors[0].text, citation
        assert store.verify(memory).status == "verified", citation


def test_a_constant_read_through_require_is_followed():
    files = {
        "a.js": "const { SIZE } = require('./b');\nfunction f(n = SIZE) { return n; }\n",
        "b.js": "exports.SIZE = 4;\n",
    }
    tree = Tree(files)
    anchor = capture("a.js", files["a.js"], 2, 2, tree=tree)
    assert any(path == "b.js" for path, _ in anchor.deps)
    assert check(anchor, tree).status == "verified"
    assert check(anchor, Tree({**files, "b.js": "exports.SIZE = 5;\n"})).status == "changed"
    assert (
        check(anchor, Tree({**files, "b.js": "module.exports = { SIZE: 5 };\n"})).status
        == "changed"
    )
    same = Tree({**files, "b.js": "module.exports = { SIZE: 4 };\n"})
    assert check(anchor, same).status == "verified"


def test_a_constant_read_through_a_required_namespace_is_followed():
    files = {
        "a.js": "const cfg = require('./lib/b.js');\nfunction f(n = cfg.SIZE) { return n; }\n",
        "lib/b.js": "const SIZE = 4;\nmodule.exports = { SIZE };\n",
    }
    tree = Tree(files)
    anchor = capture("a.js", files["a.js"], 2, 2, tree=tree)
    assert any(path == "lib/b.js" for path, _ in anchor.deps)
    assert check(anchor, tree).status == "verified"
    assert (
        check(anchor, Tree({**files, "lib/b.js": files["lib/b.js"].replace("4", "5")})).status
        == "changed"
    )


def test_require_of_an_index_file_and_of_a_package():
    files = {
        "a.js": "const { SIZE } = require('./lib');\nconst { x } = require('lodash');\nfunction f(n = SIZE) {}\n",
        "lib/index.js": "exports.SIZE = 4;\n",
    }
    anchor = capture("a.js", files["a.js"], 3, 3, tree=Tree(files))
    assert [path for path, _ in anchor.deps] == ["lib/index.js"]


def test_var_with_an_upper_case_name_is_a_constant_in_javascript_only():
    source = "var LIMIT = 3;\nvar count = 0;\n"
    assert list(parse_file("a.js", source).constants) == ["LIMIT"]
    assert parse_file("a.ts", source).constants == {}


def test_export_default_object_is_a_scope_so_one_property_can_be_cited():
    old = "export default {\n  retries: 3,\n  delay: 100,\n};\n"
    one = capture("a.js", old, 2, 2, tree=Tree({"a.js": old}))
    whole = capture("a.js", old, 1, 4, tree=Tree({"a.js": old}))
    new = old.replace("delay: 100", "delay: 200")
    assert check(one, Tree({"a.js": new})).status == "verified"
    assert check(whole, Tree({"a.js": new})).status == "changed"
    assert check(one, Tree({"a.js": old.replace("retries: 3", "retries: 4")})).status == "changed"
    # TypeScript keeps treating it as one expression
    assert "default" not in scopes(old, "a.ts")


def test_a_moved_function_in_javascript_is_followed():
    before = Tree({"lib/a.js": CLIENT, "config.js": CONFIG})
    row = line_of(CLIENT, "return fetch")
    anchor = capture("lib/a.js", CLIENT, row, row, tree=before)
    moved = Tree({"lib/b.js": CLIENT, "config.js": CONFIG})
    result = check(anchor, moved)
    assert result.status == "moved" and result.path == "lib/b.js"


# --- unparsable JavaScript and old memories -----------------------------------------------


def test_flow_syntax_cannot_be_read_and_falls_back_to_text():
    source = "// @flow\nfunction f(x: ?number): string %checks { return ''; }\nconst A = 1;\n"
    assert parse_file("a.js", source) is None
    anchor = capture("a.js", source, 3, 3)
    assert anchor.tkind == "text" and not anchor.facts
    assert check(anchor, Tree({"a.js": source})).status == "verified"
    assert check(anchor, Tree({"a.js": source.replace("A = 1", "A = 2")})).status == "changed"


def test_a_file_that_stops_parsing_is_compared_as_text():
    before = Tree({"a.js": "const SIZE = 4;\n"})
    anchor = capture("a.js", before.read("a.js"), 1, 1, tree=before)
    assert anchor.facts
    broken = "const SIZE = 4;\n@@ ??\n"
    assert check(anchor, Tree({"a.js": broken})).status == "verified"
    assert check(anchor, Tree({"a.js": broken.replace("4", "5")})).status == "changed"


def test_unparsable_javascript_is_saved_with_a_warning(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    (tmp_path / "f.js").write_text("// @flow\nconst a: ?number = 1;\nlet b = <<<;\n")
    monkeypatch.chdir(tmp_path)
    memory = Store().remember("a is one", ["f.js:2"])
    assert any("cannot parse f.js" in w and "text only" in w for w in memory.warnings)


def test_parsable_javascript_is_saved_without_a_text_only_warning(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    (tmp_path / "f.js").write_text("const a = 1;\n")
    monkeypatch.chdir(tmp_path)
    store = Store()
    memory = store.remember("a is one", ["f.js:1"])
    assert memory.warnings == []
    shown = render.checked(store.verify(memory), store.tree())
    assert "text only" not in shown


def legacy(path, text, source, row):
    """A JavaScript anchor as Cogni wrote it before JavaScript was parsed: text with context."""
    anchor = capture("notes.lua", source, row, row)  # the text-only route that JavaScript took
    assert anchor.tkind == "text" and not anchor.facts
    return dataclasses.replace(anchor, path=path, text=text, detector=0)


def test_an_old_text_anchor_for_a_javascript_file_is_still_checked_as_text():
    source = "function f() {\n  retries = 3;\n}\n"
    anchor = legacy("a.js", "  retries = 3;", source, 2)
    assert anchor.tkind == "text"
    assert check(anchor, Tree({"a.js": source})).status == "verified"
    assert check(anchor, Tree({"a.js": "// new\n" + source})).status == "verified"
    assert check(anchor, Tree({"a.js": source.replace("3", "4")})).status == "changed"
    # a CommonJS rewrite that changes nothing about the line is still just text for it
    assert check(anchor, Tree({})).status == "missing"


def _as_saved_before_javascript_was_parsed(store, memory_id):
    """Rewrite a stored JavaScript memory the way an earlier Cogni wrote it: text with context."""
    path = store.folder / f"{memory_id}.json"
    data = json.loads(path.read_text())
    for old in data["anchors"]:
        old.update(facts=[], guards=[], exits=[], layout=[], tkind="text", tcontext="", shape="")
        old["tfacts"] = []
        old.pop("detector", None)
    path.write_text(json.dumps(data))


def test_an_old_text_anchor_says_how_weak_the_check_is(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    (tmp_path / "a.js").write_text("function f() {\n  retries = 3;\n}\n")
    monkeypatch.chdir(tmp_path)
    store = Store()
    memory = store.remember("retries is 3", ["a.js:2"])
    _as_saved_before_javascript_was_parsed(store, memory.id)
    store = Store()
    shown = render.checked(store.verify(store.get(memory.id)), store.tree())
    assert "checked as text only" in shown and "cite it again" in shown


def test_confirming_an_old_javascript_memory_upgrades_it_to_parsed_facts(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    source = "function f(a, b = 3) {\n  return a + b;\n}\n"
    (tmp_path / "a.js").write_text(source)
    monkeypatch.chdir(tmp_path)
    store = Store()
    memory = store.remember("b defaults to 3", ["a.js:1"])
    anchor = memory.anchors[0]
    assert anchor.facts and anchor.detector == DETECTOR_LEVEL
    _as_saved_before_javascript_was_parsed(store, memory.id)
    store = Store()
    assert store.verify(store.get(memory.id)).status == "verified"
    store.confirm(memory.id)
    renewed = Store().get(memory.id).anchors[0]
    assert renewed.facts and renewed.detector == DETECTOR_LEVEL and not renewed.tkind
    (tmp_path / "a.js").write_text(source.replace("b = 3", "b = 4"))
    assert Store().verify(Store().get(memory.id)).status == "changed"


def test_a_javascript_memory_from_a_newer_cogni_is_refused_not_flagged():
    anchor = capture("a.js", "const A = 1;\n", 1, 1)
    newer = dataclasses.replace(anchor, detector=DETECTOR_LEVEL + 1)
    result = check(newer, Tree({"a.js": "const A = 2;\n"}))
    assert result.status == "unparsed" and "newer Cogni" in result.note


def test_anchors_survive_a_round_trip_through_json():
    anchor = capture("a.js", CONFIG, 12, 12, tree=Tree({"a.js": CONFIG}))
    again = Anchor.from_dict(json.loads(json.dumps(anchor.to_dict())))
    assert again == anchor and check(again, Tree({"a.js": CONFIG})).status == "verified"


# --- the work tree -------------------------------------------------------------------------


def test_a_work_tree_lists_javascript_for_a_javascript_citation(tmp_path):
    (tmp_path / ".git").mkdir()
    for name in ("a.js", "b.mjs", "c.jsx", "d.cjs", "e.ts", "f.py"):
        (tmp_path / name).write_text("const a = 1;\n")
    tree = WorkTree(tmp_path)
    assert tree.code_files("x.js") == ["a.js", "b.mjs", "c.jsx", "d.cjs"]
    assert tree.code_files("x.ts") == ["e.ts"]
    assert tree.code_files("x.py") == ["f.py"]


def test_the_checked_out_files_are_read_through_the_store(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    shutil.copy(Path(__file__), tmp_path / "unused.txt")  # a stray file changes nothing
    (tmp_path / "view.jsx").write_text(VIEW)
    monkeypatch.chdir(tmp_path)
    store = Store()
    memory = store.remember("size defaults to 4", ["view.jsx::Card(size)"])
    assert store.verify(memory).status == "verified"
    (tmp_path / "view.jsx").write_text(VIEW.replace("size = 4", "size = 5"))
    assert store.verify(store.get(memory.id)).status == "changed"


# --- ES modules with a .js extension in the specifier --------------------------------------


def test_an_esm_import_with_an_extension_is_followed():
    files = {
        "src/a.mjs": "import { SIZE } from './b.mjs';\nexport function f(n = SIZE) { return n; }\n",
        "src/b.mjs": "export const SIZE = 4;\n",
    }
    tree = Tree(files)
    anchor = capture("src/a.mjs", files["src/a.mjs"], 2, 2, tree=tree)
    assert [path for path, _ in anchor.deps] == ["src/b.mjs"]
    assert (
        check(anchor, Tree({**files, "src/b.mjs": "export const SIZE = 5;\n"})).status == "changed"
    )


def test_a_typescript_import_of_a_dot_js_specifier_prefers_the_ts_file():
    files = {
        "a.ts": "import { SIZE } from './b.js';\nexport function f(n = SIZE) { return n; }\n",
        "b.ts": "export const SIZE = 4;\n",
        "b.js": "export const SIZE = 9;\n",
    }
    anchor = capture("a.ts", files["a.ts"], 2, 2, tree=Tree(files))
    assert [path for path, _ in anchor.deps] == ["b.ts"]
    only_js = {k: v for k, v in files.items() if k != "b.ts"}  # allowJs projects
    anchor = capture("a.ts", files["a.ts"], 2, 2, tree=Tree(only_js))
    assert [path for path, _ in anchor.deps] == ["b.js"]
