"""TypeScript constructs: each one is cited, then edited in a harmless and a real way.

A harmless edit (a comment, spacing, a quote style) must keep the memory VERIFIED; a real
edit to the cited fact must make it OUTDATED, and the reported lost fact must point at the
right scope.
"""

import pytest
from coverage_support import Files, edit, judge

from cogni.detectors import CHANGED, MISSING, VERIFIED
from cogni.evidence import parse_file


def parsed_from(files, path):
    return parse_file(path, Files(files).read(path))


DECLARATIONS = """
export enum Color { Red = 'r', Green = 'g' }
const enum Speed { Slow = 1 }
declare namespace Api { export const URL = 'x'; }
namespace Inner.Deep { export const N = 3 }
abstract class Shape {
  abstract area(): number;
  protected static count = 0;
  get radius(): number { return this._r }
  set radius(v: number) { this._r = v }
}
function over(a: string): string;
function over(a: number): number;
function over(a: any) { return a }
export default class Foo { x = 1 }
"""

# (name, needle, old text, new text, scope that must be reported as lost)
REAL_EDITS = [
    ("enum string member", "Red", "'r'", "'q'", "Color"),
    ("enum renamed member", "Green", "Green = 'g'", "Blue = 'b'", "Color"),
    ("const enum", "Slow", "Slow = 1", "Slow = 2", "Speed"),
    ("declared namespace constant", "URL", "'x'", "'y'", "Api"),
    ("dotted namespace constant", "N = 3", "N = 3", "N = 4", "Inner.Deep"),
    ("abstract class static field", "count", "count = 0", "count = 1", "Shape"),
    ("getter body", "get radius", "this._r }", "this._q }", "Shape.radius"),
    ("setter body", "set radius", "this._r = v", "this._r = v + 1", "Shape.radius"),
    ("overload implementation", "return a", "return a", "return a + 1", "over"),
    ("default exported class field", "x = 1", "x = 1", "x = 2", "Foo"),
]


@pytest.mark.parametrize(
    ("needle", "old", "new", "scope"), [r[1:] for r in REAL_EDITS], ids=[r[0] for r in REAL_EDITS]
)
def test_real_edit_makes_the_memory_outdated(needle, old, new, scope):
    files = {"a.ts": DECLARATIONS}
    result = judge(files, edit(files, "a.ts", old, new), "a.ts", needle)
    assert result.status == CHANGED
    assert {s for s, _ in result.lost} == {scope}


@pytest.mark.parametrize(
    ("needle", "old", "new"),
    [
        ("Red", "Red = 'r'", "Red='r'"),
        ("Red", "'r'", '"r"'),
        ("Slow", "Slow = 1", "Slow = 1 /* c */"),
        ("URL", "'x';", "'x'"),
        ("count", "count = 0;", "count = 0; // total"),
        ("get radius", "{ return this._r }", "{\n    return this._r;\n  }"),
        ("a: number): number;", "number): number;", "number): string;"),  # types are not facts
        ("abstract area", "area(): number;", "area(): number /* c */;"),
    ],
)
def test_harmless_edit_keeps_the_memory_verified(needle, old, new):
    files = {"a.ts": DECLARATIONS}
    assert judge(files, edit(files, "a.ts", old, new), "a.ts", needle).status == VERIFIED


def test_overloads_are_one_scope_and_removing_one_is_noticed():
    files = {"a.ts": DECLARATIONS}
    parsed = parsed_from(files, "a.ts")
    first, last = parsed.scopes["over"]
    assert last - first == 2  # three declarations share one name, so the scope covers all
    after = edit(files, "a.ts", "function over(a: number): number;\n", "")
    result = judge(files, after, "a.ts", "function over(a: string)", last="return a")
    assert result.status == CHANGED
    assert {k for _, k in result.lost} == {"def", "param a"}  # one copy of each is gone


def test_enum_members_without_a_value_follow_the_previous_one():
    files = {"a.ts": "enum E { A, B, C = 10, D }\n"}
    parsed = parsed_from(files, "a.ts")
    keys = {u.key.split(" = ")[0]: u.key for u in parsed.units if " = " in u.key}
    assert keys["A"] == "A = auto 0" and keys["B"] == "B = auto 1" and keys["D"] == "D = auto 11"
    after = edit(files, "a.ts", "C = 10", "C = 20")
    result = judge(files, after, "a.ts", "enum E")
    assert result.status == CHANGED
    # D has no value of its own but depends on C, so it is reported with it.
    assert {k.split(" = ")[0] for _, k in result.lost} == {"C", "D"}


DECORATED = """
@Component({ selector: 'app' })
@Injectable()
class Svc {
  run() {
    return 1;
  }
}
"""


def test_decorator_arguments_changing_is_a_caution_not_an_outdated_memory():
    files = {"a.ts": DECORATED}
    result = judge(files, edit(files, "a.ts", "'app'", "'other'"), "a.ts", "return 1")
    assert result.status == VERIFIED
    assert result.cautions == (
        "decorator of Svc changed: was @Component({ selector: 'app' }); "
        "now @Component({ selector: 'other' })",
    )


def test_decorators_swapped_are_a_caution():
    files = {"a.ts": DECORATED}
    swapped = edit(
        files,
        "a.ts",
        "@Component({ selector: 'app' })\n@Injectable()",
        "@Injectable()\n@Component({ selector: 'app' })",
    )
    result = judge(files, swapped, "a.ts", "return 1")
    assert result.status == VERIFIED
    assert len(result.cautions) == 1 and "were reordered" in result.cautions[0]


def test_citing_a_decorated_class_by_name_includes_its_decorators():
    files = {"a.ts": DECORATED}
    parsed = parsed_from(files, "a.ts")
    assert parsed.scopes["Svc"][0] == 1  # starts at the first decorator, not at `class`
    result = judge(
        files,
        edit(files, "a.ts", "Injectable()", "Injectable({ root: true })"),
        "a.ts",
        "@Component",
        last="return 1",
    )
    assert result.status == CHANGED


def test_property_decorator_is_a_fact_of_the_class():
    source = "class A {\n  @Input() name = 'x';\n  @Output() done = new Emitter();\n}\n"
    files = {"a.ts": source}
    assert judge(files, files, "a.ts", "@Input").status == VERIFIED
    changed = edit(files, "a.ts", "@Input()", "@Input('alias')")
    assert judge(files, changed, "a.ts", "@Input").status == CHANGED
    assert judge(files, changed, "a.ts", "@Output").status == VERIFIED


TSX = """
import React from 'react';
const LIMIT = 5;
export function Card({ title, items }: Props) {
  const shown = items.slice(0, LIMIT);
  return (
    <div className="card">
      <h1>{title}</h1>
      <p>
        hello world
      </p>
      {shown.map((i) => <Item key={i.id} {...i} />)}
    </div>
  );
}
export default Card;
export const Fn = () => <span>hi</span>;
"""


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('"card"', '"panel"'),
        ("<h1>{title}</h1>", "<h2>{title}</h2>"),
        ("hello world", "hello there"),
    ],
)
def test_jsx_content_changes_are_noticed(old, new):
    files = {"c.tsx": TSX}
    result = judge(files, edit(files, "c.tsx", old, new), "c.tsx", "<div", last="</div>")
    assert result.status == CHANGED
    assert {s for s, _ in result.lost} == {"Card"}


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("hello world", "hello\n        world"),  # re-wrapped text
        ("<h1>{title}</h1>", "<h1>{ title }</h1>"),
        ('className="card"', "className='card'"),
    ],
)
def test_jsx_layout_changes_are_not(old, new):
    files = {"c.tsx": TSX}
    result = judge(files, edit(files, "c.tsx", old, new), "c.tsx", "<div", last="</div>")
    assert result.status == VERIFIED


@pytest.mark.xfail(
    strict=True,
    reason="BUG: a JSX comment child `{/* ... */}` is an empty expression node, not a comment, "
    "so adding one marks a memory about the surrounding element OUTDATED although it renders "
    "nothing (the README says comments never matter)",
)
def test_jsx_comment_between_children_is_harmless():
    files = {"c.tsx": TSX}
    after = edit(files, "c.tsx", "{shown.map", "{/* list */}\n      {shown.map")
    assert judge(files, after, "c.tsx", "<div", last="</div>").status == VERIFIED


def test_jsx_component_reads_the_constant_it_uses():
    files = {"c.tsx": TSX}
    result = judge(files, edit(files, "c.tsx", "LIMIT = 5", "LIMIT = 6"), "c.tsx", "items.slice")
    assert result.status == CHANGED
    assert [k.split(" = ")[0] for _, k in result.lost] == ["LIMIT"]


def test_arrow_component_and_default_export_of_a_name():
    files = {"c.tsx": TSX}
    assert (
        judge(files, edit(files, "c.tsx", "<span>hi", "<span>bye"), "c.tsx", "Fn =").status
        == CHANGED
    )
    other = edit(files, "c.tsx", "export default Card;", "export default Other;")
    result = judge(files, other, "c.tsx", "export default Card")
    assert result.status == CHANGED
    assert result.lost[0][1].startswith("default = ")


def test_tsx_file_is_parsed_as_jsx_but_ts_is_not():
    source = "const a = <div>hi</div>;\n"
    assert parse_file("a.tsx", source) is not None
    assert parse_file("a.ts", source) is None  # angle-bracket element is not TypeScript


def test_export_default_function_class_and_expression():
    files = {
        "f.ts": "export default function (a: number) {\n  return a + 1;\n}\n",
        "k.ts": "export default class {\n  limit = 3;\n}\n",
        "v.ts": "export default { retries: 3 };\n",
    }
    assert "default" in parse_file("f.ts", files["f.ts"]).scopes
    assert "default" in parse_file("k.ts", files["k.ts"]).scopes
    result = judge(files, edit(files, "f.ts", "a + 1", "a + 2"), "f.ts", "return a")
    assert result.status == CHANGED and result.lost[0][0] == "default"
    result = judge(files, edit(files, "k.ts", "limit = 3", "limit = 4"), "k.ts", "limit")
    assert result.status == CHANGED and result.lost[0][0] == "default"
    result = judge(files, edit(files, "v.ts", "retries: 3", "retries: 4"), "v.ts", "retries")
    assert result.status == CHANGED


REEXPORTS = {
    "config.ts": "export const MAX = 10;\nexport const NAME = 'x';\n",
    "index.ts": "export { MAX } from './config';\nexport * from './config';\n",
    "renamed.ts": "export { MAX as LIMIT } from './config';\n",
    "app.ts": "import { MAX } from './index';\nexport function f() {\n  return MAX * 2;\n}\n",
    "alias.ts": "import { LIMIT } from './renamed';\nexport const g = () => LIMIT + 1;\n",
    "star.ts": "import { NAME } from './index';\nexport const h = () => NAME;\n",
    "ns.ts": "import * as cfg from './config';\nexport function k() {\n  return cfg.NAME;\n}\n",
}


@pytest.mark.parametrize(
    ("path", "needle"),
    [
        ("app.ts", "return MAX"),  # through `export { MAX } from`
        ("alias.ts", "LIMIT + 1"),  # through `export { MAX as LIMIT } from`
        ("star.ts", "=> NAME"),  # through `export * from`
    ],
)
def test_constants_are_followed_through_reexports(path, needle):
    files = REEXPORTS
    changed = edit(files, "config.ts", "MAX = 10", "MAX = 11").copy()
    changed["config.ts"] = changed["config.ts"].replace("NAME = 'x'", "NAME = 'y'")
    assert judge(files, files, path, needle).status == VERIFIED
    result = judge(files, changed, path, needle)
    assert result.status == CHANGED
    assert result.lost[0][0] == ""  # a module-level constant, not a fact of the function


def test_a_comment_on_the_reexported_constant_is_harmless():
    after = edit(REEXPORTS, "config.ts", "MAX = 10;", "MAX = 10; // ten")
    assert judge(REEXPORTS, after, "app.ts", "return MAX").status == VERIFIED


def test_namespace_import_member_is_followed():
    after = edit(REEXPORTS, "config.ts", "NAME = 'x'", "NAME = 'y'")
    result = judge(REEXPORTS, after, "ns.ts", "return cfg.NAME")
    assert result.status == CHANGED


def test_redirecting_a_reexport_is_a_change_to_the_export_line():
    after = edit(
        REEXPORTS,
        "index.ts",
        "export { MAX } from './config';",
        "export { MAX } from './elsewhere';",
    )
    result = judge(REEXPORTS, after, "index.ts", "export { MAX }")
    assert result.status == CHANGED


def test_esm_style_js_specifiers_resolve_to_ts_files():
    files = {
        "config.ts": "export const MAX = 10;\n",
        "app.ts": "import { MAX } from './config.js';\nexport const f = () => MAX;\n",
    }
    assert judge(files, edit(files, "config.ts", "10", "11"), "app.ts", "=> MAX").status == CHANGED


def test_directory_index_imports_resolve():
    files = {
        "lib/index.ts": "export const MAX = 10;\n",
        "app.ts": "import { MAX } from './lib';\nexport const f = () => MAX;\n",
    }
    assert (
        judge(files, edit(files, "lib/index.ts", "10", "11"), "app.ts", "=> MAX").status == CHANGED
    )


def test_package_imports_are_not_followed():
    files = {"app.ts": "import { MAX } from 'some-package';\nexport const f = () => MAX;\n"}
    assert judge(files, files, "app.ts", "=> MAX").status == VERIFIED


STATEMENTS = """
#!/usr/bin/env node
'use strict';
let pending;
const Mode = { dev: 1, prod: { level: 2, run() { return 3 } } };
interface Opts<T> extends Base { name: string; run(x: number): void; }
type Pair = { left: number; right: string };
type Id = string | number;
function f(this: Window, { a, b = 3 }: Props, ...rest: number[]) {
  try {
    risky(a);
  } catch (e) {
    log(e);
  } finally {
    done();
  }
  switch (b) {
    case 1:
    case 2:
      return 'low';
    default:
      return 'hi';
  }
  outer: for (let i = 0; i < 3; i++) { go(i) }
  do { tick() } while (x < 5);
  return rest;
}
"""

STATEMENT_EDITS = [
    ("nested object property", "level", "level: 2", "level: 3", {"Mode.prod", ""}),
    ("object method body", "return 3", "return 3", "return 4", {"Mode.prod.run", ""}),
    ("interface member", "name: string", "name: string", "name: number", {"Opts"}),
    (
        "interface method signature",
        "run(x: number)",
        "x: number): void",
        "x: string): void",
        {"Opts.run"},
    ),
    ("object type alias member", "right", "right: string", "right: number", {"Pair"}),
    ("union alias", "type Id", "string | number", "string | boolean", {"Id"}),
    ("destructured default", "function f", "b = 3", "b = 4", {"f"}),
    ("rest parameter", "function f", "...rest", "...others", {"f"}),
    ("try body", "risky(a)", "risky(a)", "risky(a, 1)", {"f"}),
    ("catch body", "log(e)", "log(e)", "log(e, 2)", {"f"}),
    ("finally body", "done()", "done()", "done(1)", {"f"}),
    ("switch result", "return 'low'", "'low'", "'lower'", {"f"}),
    ("switch case label", "return 'low'", "case 2", "case 3", {"f"}),
    ("switch default result", "return 'hi'", "'hi'", "'high'", {"f"}),
    ("for condition", "go(i)", "i < 3", "i < 4", {"f"}),
    ("do while condition", "tick()", "x < 5", "x < 6", {"f"}),
]


@pytest.mark.parametrize(
    ("needle", "old", "new", "scopes"),
    [r[1:] for r in STATEMENT_EDITS],
    ids=[r[0] for r in STATEMENT_EDITS],
)
def test_statement_kinds_notice_real_edits(needle, old, new, scopes):
    files = {"a.ts": STATEMENTS}
    result = judge(files, edit(files, "a.ts", old, new), "a.ts", needle)
    assert result.status == CHANGED
    assert {s for s, _ in result.lost} == scopes


def test_statement_kinds_ignore_layout_edits():
    files = {"a.ts": STATEMENTS}
    for old, new, needle in [
        ("string | number", "| string | number", "type Id"),
        ("case 1:\n    case 2:", "case 1: case 2:", "return 'low'"),
        ("log(e)", "log(e); // noisy", "log(e)"),
        ("i < 3", "i<3", "go(i)"),
    ]:
        assert judge(files, edit(files, "a.ts", old, new), "a.ts", needle).status == VERIFIED, old


def _after(body: str) -> dict[str, str]:
    return {"a.ts": f"function g() {{\n{body}  return 1;\n}}\n"}


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            "  try {\n    risky();\n  } catch (e) {\n    log(e);\n  }\n",
            [
                "it now runs inside a `try ... catch` that swallows errors, so errors raised here are now caught and may be hidden"
            ],
        ),
        ("  try {\n    risky();\n  } catch (e) {\n    log(e);\n    throw e;\n  }\n", []),
        ("  if (!ok) return;\n  risky();\n", ["now before it: if (!ok)"]),
        (
            "  return 0;\n  risky();\n",
            ["an unconditional `return` now comes before it, so it may never run"],
        ),
        (
            "  if (a) { return 0 } else if (b) { throw 1 }\n  risky();\n",
            ["now before it: if (a)", "now before it: if (b)"],
        ),
    ],
    ids=[
        "swallowing catch",
        "catch that rethrows",
        "early return",
        "unconditional return",
        "chain",
    ],
)
def test_typescript_cautions(body, expected):
    before = _after("  risky();\n")
    result = judge(before, _after(body), "a.ts", "risky()")
    assert result.status == VERIFIED
    assert sorted(result.cautions) == sorted(expected)


def test_class_heritage_and_implements():
    source = "class A extends Base implements X, Y {\n  run() {\n    return 1;\n  }\n}\n"
    files = {"a.ts": source}
    parsed = parse_file("a.ts", source)
    assert any(u.key.startswith("base ") for u in parsed.units if u.scope == "A")
    # `implements` order is not a change, but swapping the interface is a caution.
    reordered = edit(files, "a.ts", "X, Y", "Y, X")
    assert judge(files, reordered, "a.ts", "return 1").cautions == ()
    swapped = edit(files, "a.ts", "X, Y", "X, Z")
    result = judge(files, swapped, "a.ts", "return 1")
    assert result.status == VERIFIED
    assert result.cautions == ("`implements` of A changed: was X, Y; now X, Z",)
    rebased = edit(files, "a.ts", "extends Base", "extends Other")
    assert judge(files, rebased, "a.ts", "extends Base").status == CHANGED


def test_callback_bodies_are_separate_facts_from_the_statement_around_them():
    source = (
        "export function load(items) {\n"
        "  items.forEach((item) => {\n"
        "    process(item);\n"
        "  });\n"
        "  return items;\n"
        "}\n"
    )
    files = {"a.ts": source}
    inner = edit(files, "a.ts", "process(item)", "process(item, 1)")
    # Citing the outer call is unaffected by an edit inside the callback ...
    assert judge(files, inner, "a.ts", "items.forEach", last="});").status == CHANGED
    # ... and citing the callback's own statement notices it.
    result = judge(files, inner, "a.ts", "process(item)")
    assert result.status == CHANGED
    assert "inside" in result.lost[0][1] or result.lost[0][0] == "load"


def test_variance_annotations_and_export_type_star_still_parse():
    source = (
        "export type * from './types';\n"
        "interface Box<in out T> { value: T }\n"
        "type Reader<out T> = () => T;\n"
        "export const LIMIT = 3;\n"
    )
    parsed = parse_file("a.ts", source)
    assert parsed is not None
    assert parsed.constants["LIMIT"].startswith("LIMIT = ")


def test_syntax_error_in_typescript_cannot_be_parsed():
    assert parse_file("a.ts", "function (( {\n") is None
    # The text of the cited lines is then compared instead, so a still-present line is verified.
    broken = Files({"a.ts": "const a = 1;\nfunction (( {\n"})
    anchor_source = Files({"a.ts": "const a = 1;\nconst b = 2;\n"})
    from coverage_support import cite

    from cogni.detectors import check

    assert check(cite(anchor_source, "a.ts", "const a"), broken).status == VERIFIED
    assert check(cite(anchor_source, "a.ts", "const b"), broken).status == CHANGED


def test_deleted_typescript_file_is_missing():
    files = {"a.ts": "export const A = 1;\nexport const B = 2;\n"}
    result = judge(files, {"other.ts": "export const Z = 9;\n"}, "a.ts", "A = 1")
    assert result.status == MISSING


def test_bom_and_crlf_do_not_change_facts():
    source = "export const LIMIT = 3;\nexport function f(a: number) {\n  return a * LIMIT;\n}\n"
    files = {"a.ts": source}
    crlf = {"a.ts": "﻿" + source.replace("\n", "\r\n")}
    assert judge(files, crlf, "a.ts", "return a").status == VERIFIED
