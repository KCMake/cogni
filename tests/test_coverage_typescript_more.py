"""More TypeScript: what counts as the same code, which declarations are watched, and constants."""

import pytest
from coverage_support import Files, edit, judge

from cogni.detectors import CHANGED, VERIFIED
from cogni.evidence import find_constant, parse_file

# (source, needle, old, new) pairs that must NOT change the verdict.
SAME_CODE = {
    "block that only returns equals an expression body": (
        "export const f = (x) => { return x + 1; };\n",
        "export const f",
        "{ return x + 1; }",
        "x + 1",
    ),
    "expression body equals a block that only returns": (
        "export const f = (x) => x + 1;\n",
        "export const f",
        "x + 1;",
        "{ return x + 1; };",
    ),
    "callback that only returns equals an expression body": (
        "const r = xs.map((i) => { return i * 2; });\n",
        "const r",
        "{ return i * 2; }",
        "i * 2",
    ),
    "types on destructured parameters": (
        "const f = ({ a, b }: P, c: number) => a;\n",
        "const f",
        "({ a, b }: P, c: number)",
        "({ a, b }, c)",
    ),
    "type assertion is not code": ("const v = foo(x as any);\n", "foo", "x as any", "x"),
    "non-null assertion is not code": ("const v = foo(x!);\n", "foo", "x!", "x"),
    "parentheses are not code": ("const v = foo((x));\n", "foo", "foo((x))", "foo(x)"),
    "parameter types are not code": (
        "function f(a: number, b: string) { return a; }\n",
        "function f",
        "a: number, b: string",
        "a, b",
    ),
    "optional parameter default type": (
        "function f(a: number, b = 2) { return a; }\n",
        "function f",
        "a: number",
        "a",
    ),
    "quoted property names": ("const o = { 'a': 1, b: 2 };\n", "o =", "'a'", "a"),
    "string quotes": ("const s = 'hi';\n", "const s", "'hi'", '"hi"'),
    "numeric separators": ("const n = 10000;\n", "const n", "10000", "10_000"),
    "trailing commas": ("const a = [1, 2];\n", "const a", "[1, 2]", "[1, 2,]"),
}

# Meaningful edits that must be noticed, with the scope of the lost fact.
DIFFERENT_CODE = {
    "else branch condition": (
        "function f(x) {\n  if (x) { a(); } else { b(); }\n}\n",
        "b()",
        "if (x)",
        "if (!x)",
        "f",
    ),
    "destructuring declaration": ("const { a, b } = obj;\n", "const {", "= obj", "= other", ""),
    "uninitialised declaration": ("let x;\nfunction f() {}\n", "let x", "let x;", "let y;", ""),
    "class expression field": (
        "const K = class { limit = 3; };\n",
        "limit",
        "limit = 3",
        "limit = 4",
        "K",
    ),
    "function in an object": (
        "const o = { run: function () { return 1; }, go: () => 2 };\n",
        "return 1",
        "return 1",
        "return 2",
        "o.run",
    ),
    "arrow in an object": (
        "const o = { run: function () { return 1; }, go: () => 2 };\n",
        "go",
        "=> 2",
        "=> 3",
        "o.go",
    ),
    "spread in an object": ("const o = { ...base, a: 1 };\n", "o =", "...base", "...other", "o"),
    "callback inside an object argument": (
        "register({ onClick: () => { run(); } });\n",
        "run()",
        "run()",
        "run(1)",
        "",
    ),
    "class field holding an arrow": (
        "class A { handler = () => { run(); }; name: string; }\n",
        "run()",
        "run()",
        "run(1)",
        "A.handler",
    ),
    "class field without a value": (
        "class A { name: string; }\n",
        "name",
        "name: string",
        "title: string",
        "A",
    ),
    "single parameter arrow": (
        "const f = x => x + 1;\n",
        "const f",
        "x => x",
        "y => y",
        "f",
    ),
    "renamed destructured default": (
        "function f({ a: renamed = 3, ...rest }) { return renamed; }\n",
        "function f",
        "renamed = 3",
        "renamed = 4",
        "f",
    ),
    "destructured rest": (
        "function f({ a: renamed = 3, ...rest }) { return renamed; }\n",
        "function f",
        "...rest",
        "...others",
        "f",
    ),
    "callback result": (
        "const r = xs.map((i) => { return i * 2; });\n",
        "const r",
        "i * 2",
        "i * 3",
        "",
    ),
    "statement inside a callback with several statements": (
        "const r = xs.map((i) => { log(i); return i * 2; });\n",
        "log(i)",
        "log(i)",
        "log(i, 1)",
        "",
    ),
    "block with two statements": (
        "export const f = (x) => { log(); return x + 1; };\n",
        "export const f",
        "x + 1",
        "x + 2",
        "f",
    ),
}


@pytest.mark.parametrize("case", SAME_CODE.values(), ids=SAME_CODE.keys())
def test_same_code_written_differently_stays_verified(case):
    source, needle, old, new = case
    files = {"a.ts": source}
    assert judge(files, edit(files, "a.ts", old, new), "a.ts", needle).status == VERIFIED


@pytest.mark.parametrize("case", DIFFERENT_CODE.values(), ids=DIFFERENT_CODE.keys())
def test_real_changes_are_noticed_in_the_right_scope(case):
    source, needle, old, new, scope = case
    files = {"a.ts": source}
    result = judge(files, edit(files, "a.ts", old, new), "a.ts", needle)
    assert result.status == CHANGED
    assert scope in {s for s, _ in result.lost}


LITERALS = (
    "const LIMITS = [1, 2];\n"
    "const neg = -1;\n"
    "const tpl = `abc`;\n"
    "const obj = { a: 1, b: [2] };\n"
    "const dyn = compute();\n"
    "const tpl2 = `a${x}`;\n"
    "export function f() { return [LIMITS, neg, tpl, obj, dyn, tpl2]; }\n"
)


def test_literal_constants_are_watched_whatever_their_name_but_computed_ones_are_not():
    parsed = parse_file("a.ts", LITERALS)
    assert sorted(parsed.constants) == ["LIMITS", "neg", "obj", "tpl"]  # not dyn, not tpl2


@pytest.mark.parametrize(
    ("old", "new"),
    [("[1, 2]", "[1, 3]"), ("-1", "-2"), ("`abc`", "`abd`"), ("b: [2]", "b: [3]")],
)
def test_a_changed_literal_constant_marks_code_that_reads_it_outdated(old, new):
    files = {"a.ts": LITERALS}
    result = judge(files, edit(files, "a.ts", old, new), "a.ts", "return [LIMITS")
    assert result.status == CHANGED
    assert result.lost[0][0] == ""


def test_a_computed_constant_is_not_followed():
    files = {"a.ts": LITERALS}
    after = edit(files, "a.ts", "compute()", "compute(1)")
    assert judge(files, after, "a.ts", "return [LIMITS").status == VERIFIED


STATIC = "class A { static MAX = 3; run() { return A.MAX + this.MAX; } }\n"


def test_static_class_constants_are_read_through_the_class_and_this():
    parsed = parse_file("a.ts", STATIC)
    assert list(parsed.class_constants) == [("A", "MAX")]
    files = {"a.ts": STATIC}
    result = judge(files, edit(files, "a.ts", "MAX = 3", "MAX = 4"), "a.ts", "return A.MAX")
    assert result.status == CHANGED and result.lost[0][0] == "A"


def test_find_constant_follows_typescript_imports_and_namespace_members():
    tree = Files(
        {
            "config.ts": "export const MAX = 10;\n",
            "app.ts": "import { MAX as LIMIT } from './config';\nimport * as cfg from './config';\n",
        }
    )
    parsed = parse_file("app.ts", tree.read("app.ts"))
    path, key = find_constant(tree, "app.ts", parsed, "LIMIT")
    assert path == "config.ts" and key.startswith("MAX = ")
    assert find_constant(tree, "app.ts", parsed, "cfg.MAX") == (path, key)
    assert find_constant(tree, "app.ts", parsed, "cfg.NOPE") is None
    assert find_constant(tree, "app.ts", parsed, "missing") is None


def test_input_nested_too_deeply_is_unparsable_not_a_crash():
    deep = "const x = " + "[" * 600 + "1" + "]" * 600 + ";\n"
    assert parse_file("a.ts", deep) is None


def test_ts_module_extensions_are_typescript():
    for name in ("a.mts", "a.cts", "a.ts", "a.tsx", "a.js", "a.jsx", "a.mjs", "a.cjs"):
        assert parse_file(name, "export const A = 1;\n") is not None
    assert parse_file("a.json", "export const A = 1;\n") is None
    assert parse_file("a.d.ts", "declare const A: number;\nexport function f(a: number): void;\n")


def test_type_only_declarations_keep_their_types_as_the_content():
    source = (
        "export interface Opts {\n  retries: number;\n  name?: string;\n}\n"
        "export type Mode = 'a' | 'b';\n"
        "export type Shape = { w: number };\n"
    )
    files = {"a.ts": source}
    for old, new, needle in [
        ("retries: number", "retries: string", "retries"),
        ("name?: string", "name: string", "name"),
        ("'a' | 'b'", "'a' | 'c'", "type Mode"),
        ("w: number", "w: string", "w:"),
    ]:
        assert judge(files, edit(files, "a.ts", old, new), "a.ts", needle).status == CHANGED, old
    assert (
        judge(
            files, edit(files, "a.ts", "retries: number", "retries : number"), "a.ts", "retries"
        ).status
        == VERIFIED
    )
