"""The JavaScript answer key (bench/js_truth.js, the TypeScript compiler reading JavaScript)
is tested by itself. It needs Node.js and the `typescript` package, so these tests are
skipped where they are missing (set NODE_PATH to a folder with node_modules/typescript)."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parent.parent / "bench"
sys.path.insert(0, str(BENCH))


def _has_compiler() -> bool:
    if shutil.which("node") is None:
        return False
    done = subprocess.run(["node", "-e", "require('typescript')"], capture_output=True, timeout=60)
    return done.returncode == 0


pytestmark = pytest.mark.skipif(not _has_compiler(), reason="needs node and typescript")


@pytest.fixture(scope="module")
def key():
    import stalebench_js as jb

    compiler = jb.Compiler()
    yield jb, compiler
    compiler.node.kill()


def facts(key, source, qual, kind):
    _, compiler = key
    model = compiler("a.js", source)
    assert model is not None
    return [f for entry in model["scopes"][qual] for f in entry["facts"].get(kind, [])]


def test_functions_assigned_the_commonjs_way_are_scopes(key):
    source = (
        "exports.a = function (x, y = 2) {};\n"
        "Foo.prototype.run = function (z = 3) { if (!z) throw new Error('no'); };\n"
        "module.exports = { go(w = 4) {}, N: 5 };\n"
    )
    assert facts(key, source, "exports.a", "default") == [["y", "2"]]
    assert facts(key, source, "Foo.run", "default") == [["z", "3"]]
    assert facts(key, source, "Foo.run", "raises-when") == [["Error", "! z"]]
    assert facts(key, source, "module.exports.go", "default") == [["w", "4"]]
    assert facts(key, source, "module.exports", "constant") == [["N", "5"]]


def test_exports_constants_and_upper_case_var_are_readable_from_other_files(key):
    source = "exports.SIZE = 4;\nvar LIMIT = 3;\nvar lower = 1;\nmodule.exports.NAME = 'x';\n"
    constants = facts(key, source, "", "constant")
    assert ["SIZE", "4"] in constants and ["LIMIT", "3"] in constants
    assert ["NAME", '"x"'] in constants
    assert not any(name == "lower" for name, _ in constants)


def test_require_forms_are_imports(key):
    _, compiler = key
    model = compiler(
        "a.js",
        "const { A, B: C } = require('./m');\nconst D = require('./n').D;\n"
        "const E = require('./o');\nconst F = require('pkg');\n",
    )
    assert model["imports"] == {
        "A": ["./m", "A"],
        "C": ["./m", "B"],
        "D": ["./n", "D"],
    }


def test_jsx_and_class_fields_are_read_and_a_syntax_error_is_not(key):
    _, compiler = key
    assert compiler("a.js", "class A { x = 1; static y = 2 }\nconst e = <A k='1' />;\n")
    assert compiler("a.js", "function (") is None


def test_an_indirect_default_is_followed_through_require(key):
    jb, compiler = key

    class Files(dict):
        def read(self, path):
            return self.get(path)

        def python_files(self):
            return sorted(self)

    files = Files(
        {
            "a.js": "const { SIZE } = require('./lib');\nfunction f(n = SIZE) {}\n",
            "lib/index.js": "exports.SIZE = 4;\n",
        }
    )
    truth = jb.Truth(compiler, files)
    claim = {
        "kind": "indirect-default",
        "path": "a.js",
        "qual": "f",
        "fact": ["n", "4"],
    }
    assert truth(claim)[0]
    files["lib/index.js"] = "exports.SIZE = 5;\n"
    truth = jb.Truth(compiler, files)
    assert not truth(claim)[0]
