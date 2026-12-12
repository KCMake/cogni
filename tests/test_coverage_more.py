"""Remaining gaps: inherited and imported constants, long diffs, the file walker, snapshots."""

import threading

import pytest
from coverage_support import Files, edit, judge

from cogni import render, worktree
from cogni.cli import main
from cogni.detectors import CHANGED, VERIFIED
from cogni.evidence import find_constant, parse_file
from cogni.store import Store
from cogni.worktree import WorkTree

# Constants reached through base classes and modules ---------------------------------------

TREE = {
    "pkg/__init__.py": "",
    "pkg/base.py": "class Base:\n    LIMIT = 5\n\nclass Mid(Base):\n    pass\n",
    "pkg/settings.py": "TIMEOUT = 30\n",
    "app.py": (
        "import external\n"
        "from external import Foreign\n"
        "from pkg import base\n"
        "from pkg.base import Base, Mid\n"
        "\n"
        "class ViaModule(base.Base):\n"
        "    def a(self):\n        return self.LIMIT\n"
        "class ViaName(Mid):\n"
        "    def b(self):\n        return self.LIMIT\n"
        "class Local(Base):\n"
        "    pass\n"
        "class Grand(Local):\n"
        "    def c(self):\n        return self.LIMIT\n"
        "class Abroad(Foreign):\n"
        "    def d(self):\n        return self.LIMIT\n"
        "class Dynamic(make_base()):\n"
        "    def e(self):\n        return self.LIMIT\n"
        "class Plain:\n"
        "    def f(self):\n        return Base.NOPE\n"
        "    def g(self):\n        return external.PATH_LIMIT\n"
        "    def h(self):\n        return Base.LIMIT\n"
    ),
}


@pytest.mark.parametrize(
    "needle",
    [
        "return self.LIMIT",  # first match: base.Base through a module attribute
        "return Base.LIMIT",
    ],
)
def test_limit_changes_in_a_base_class_in_another_file_are_seen(needle):
    after = edit(TREE, "pkg/base.py", "LIMIT = 5", "LIMIT = 6")
    assert judge(TREE, TREE, "app.py", needle).status == VERIFIED
    assert judge(TREE, after, "app.py", needle).status == CHANGED


def test_inheritance_through_several_hops_is_followed():
    tree = {
        "pkg/base.py": "class Base:\n    LIMIT = 5\n",
        "pkg/mid.py": "from pkg.base import Base\n\nclass Mid(Base):\n    pass\n",
        "app.py": (
            "from pkg.mid import Mid\n\n"
            "class Local(Mid):\n    pass\n\n"
            "class Grand(Local):\n    def c(self):\n        return self.LIMIT\n"
        ),
    }
    after = edit(tree, "pkg/base.py", "LIMIT = 5", "LIMIT = 7")
    assert judge(tree, tree, "app.py", "return self.LIMIT").status == VERIFIED
    result = judge(tree, after, "app.py", "return self.LIMIT")
    assert result.status == CHANGED
    assert [k.split(" = ")[0] for _, k in result.lost] == ["LIMIT"]


def test_a_base_reached_through_a_module_attribute_is_followed():
    tree = {
        "pkg/base.py": "class Base:\n    LIMIT = 5\n",
        "app.py": (
            "from pkg import base\n\n"
            "class Child(base.Base):\n    def c(self):\n        return self.LIMIT\n"
        ),
    }
    after = edit(tree, "pkg/base.py", "LIMIT = 5", "LIMIT = 7")
    assert judge(tree, after, "app.py", "return self.LIMIT").status == CHANGED


@pytest.mark.parametrize("cls", ["Abroad", "Dynamic"])
def test_constants_from_bases_that_cannot_be_resolved_are_not_followed(cls):
    files = Files(TREE)
    parsed = parse_file("app.py", files.read("app.py"))
    scope = f"{cls}.{'d' if cls == 'Abroad' else 'e'}"
    assert scope in parsed.scopes
    assert find_constant(files, "app.py", parsed, "self.LIMIT", scope) is None


def test_attributes_that_cannot_be_found_are_not_followed():
    files = Files(TREE)
    parsed = parse_file("app.py", files.read("app.py"))
    assert find_constant(files, "app.py", parsed, "Base.NOPE") is None  # imported class lacks it
    assert find_constant(files, "app.py", parsed, "external.PATH_LIMIT") is None  # not in repo
    assert find_constant(files, "app.py", parsed, "nothing.X") is None  # not imported at all
    found = find_constant(files, "app.py", parsed, "Base.LIMIT")
    assert found is not None and found[0] == "pkg/base.py"
    # Only `owner.NAME` is understood: a longer chain is not followed.
    assert find_constant(files, "app.py", parsed, "base.Base.LIMIT") is None


def test_a_cycle_of_base_classes_does_not_loop_forever():
    tree = Files({"a.py": "class A(B):\n    pass\nclass B(A):\n    pass\n"})
    parsed = parse_file("a.py", tree.read("a.py"))
    assert find_constant(tree, "a.py", parsed, "self.X", "A") is None


# What the report shows for long or unusual changes ------------------------------------------


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    return tmp_path


def test_a_very_long_diff_is_cut_with_a_count_of_what_is_left(repo, capsys):
    before = "def big(x):\n" + "".join(f"    step_{i}(x)\n" for i in range(60))
    (repo / "big.py").write_text(before)
    main(["add", "big does steps", "-c", "big.py::big"])
    (repo / "big.py").write_text(before.replace("step_", "other_"))
    capsys.readouterr()
    main(["recall", "steps"])
    out = capsys.readouterr().out
    assert "how big differs from when it was written:" in out
    assert "more lines" in out
    assert out.count("\n-") < 40  # the diff is cut, not printed whole


def test_typescript_that_no_longer_parses_shows_the_old_text_only(repo, capsys):
    (repo / "a.ts").write_text("export function f() {\n  return 1;\n}\n")
    main(["add", "f returns 1", "-c", "a.ts::f"])
    (repo / "a.ts").write_text("export function f() {\n  return ((1;\n}\n")
    capsys.readouterr()
    main(["recall", "returns"])
    out = capsys.readouterr().out
    assert "OUTDATED: the cited code changed" in out
    assert "when it was written:" in out and "      export function f()" in out
    assert " now:" not in out


def test_a_constant_that_changed_shows_what_it_says_today_even_from_another_file(repo, capsys):
    (repo / "config.py").write_text("TIMEOUT = 30\n")
    (repo / "app.py").write_text("from config import TIMEOUT\n\n\ndef f():\n    return TIMEOUT\n")
    main(["add", "f uses the timeout", "-c", "app.py::f"])
    (repo / "config.py").write_text("TIMEOUT = 5\n")
    capsys.readouterr()
    main(["recall", "timeout"])
    out = capsys.readouterr().out
    assert "no longer found: TIMEOUT = 30" in out
    assert "it is now: TIMEOUT = 5" in out


def test_replacement_is_not_offered_for_things_that_are_not_assignments():
    anchor = None
    tree = WorkTree.__new__(WorkTree)  # never read: the key alone decides
    assert render.replacement(tree, anchor, "a.py", "f", "return #abc") is None


def test_a_parameter_default_that_changed_shows_the_new_default(repo, capsys):
    (repo / "a.py").write_text("def f(a, retries=3):\n    return a\n")
    main(["add", "retries default", "-c", "a.py::f(retries)"])
    (repo / "a.py").write_text("def f(a, retries=4):\n    return a\n")
    capsys.readouterr()
    main(["recall", "retries"])
    assert "it is now: param retries=4" in capsys.readouterr().out


def test_current_code_windows_a_long_function_around_the_cited_spot(repo):
    body = "".join(f"    x{i} = {i}\n" for i in range(50))
    (repo / "a.py").write_text("def f():\n" + body)
    tree = Store().tree()
    code = render.current_code(tree, "a.py", "f", near=40)
    assert code.startswith("... ") and "lines above" in code.splitlines()[0]
    assert "x38 = 38" in code
    assert render.current_code(tree, "a.py", "nothing", near=1) is None
    assert render.current_code(tree, "missing.py", "f", near=1) is None
    assert render.current_code(tree, "a.py", "", near=1) is None


# The file walker and snapshots --------------------------------------------------------------


def test_walker_without_git_stops_at_the_file_limit_and_skips_vendored_folders(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(worktree, "MAX_FILES", 5)
    monkeypatch.setenv("PATH", "")  # no git to ask
    for i in range(10):
        (tmp_path / f"f{i}.py").write_text("X = 1\n")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "dep.py").write_text("X = 1\n")
    found = WorkTree(tmp_path).code_files("a.py")
    assert len(found) == 5 and all(not p.startswith("node_modules") for p in found)
    monkeypatch.setattr(worktree, "MAX_FILES", 10_000)
    assert "node_modules/dep.py" not in WorkTree(tmp_path).code_files("a.py")


def test_nested_snapshots_keep_reading_the_same_files(tmp_path):
    (tmp_path / "a.py").write_text("X = 1\n")
    tree = WorkTree(tmp_path)
    with tree.snapshot():
        assert tree.read("a.py") == "X = 1\n"
        with tree.snapshot():
            (tmp_path / "a.py").write_text("X = 2\n")
            assert tree.read("a.py") == "X = 1\n"  # a snapshot does not notice changes
        assert tree.read("a.py") == "X = 1\n"
    assert tree.read("a.py") == "X = 2\n"


def test_snapshots_from_two_threads_do_not_corrupt_each_other(tmp_path):
    (tmp_path / "a.py").write_text("X = 1\n")
    tree = WorkTree(tmp_path)
    seen: list[str | None] = []

    def reader():
        with tree.snapshot():
            seen.append(tree.read("a.py"))

    threads = [threading.Thread(target=reader) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert seen == ["X = 1\n"] * 4
