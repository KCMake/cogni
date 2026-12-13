"""Without the optional Go grammar, Go files are checked as text and Cogni says so.

These tests run with or without `tree-sitter-go`: where it is installed they switch it off.
"""

import subprocess
import sys
import textwrap

import pytest

from cogni import golang, render
from cogni.detectors import CHANGED, UNPARSED, VERIFIED, check
from cogni.evidence import capture, parse_file
from cogni.store import CogniError, Store
from cogni.worktree import WorkTree

SOURCE = textwrap.dedent(
    """\
    package app

    const MaxSize = 100

    func Plain(a, b int) int {
        if a > MaxSize {
            return 0
        }
        return a + b
    }
    """
)


class GoTree:
    def __init__(self, files):
        self.files = dict(files)

    def read(self, path):
        return self.files.get(path)

    def code_files(self, like):
        return sorted(p for p in self.files if p.endswith(".go"))


@pytest.fixture
def no_grammar(monkeypatch):
    golang.parse.cache_clear()
    monkeypatch.setattr(golang, "tree_sitter_go", None)
    monkeypatch.setattr(golang, "_parser", None)
    yield
    golang.parse.cache_clear()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / "app.go").write_text(SOURCE)
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    return tmp_path


def test_the_grammar_is_reported_as_missing(no_grammar):
    assert not golang.available()
    assert parse_file("app.go", SOURCE) is None
    assert "cogni-memory[go]" in golang.cannot_parse("app.go")


def test_a_citation_is_text_and_is_checked_as_text(no_grammar):
    tree = GoTree({"app.go": SOURCE})
    anchor = capture("app.go", SOURCE, 3, 3, tree=tree)
    assert anchor.facts == [] and anchor.tkind == "text"
    assert check(anchor, tree).status == VERIFIED
    changed = GoTree({"app.go": SOURCE.replace("= 100", "= 200")})
    assert check(anchor, changed).status == CHANGED


def test_the_output_says_go_is_checked_as_text_only(no_grammar, repo):
    store = Store()
    memory = store.remember("the cap is 100", ["app.go:3"])
    assert any("Go grammar is not installed" in w for w in memory.warnings)
    assert any("cogni-memory[go]" in w for w in memory.warnings)
    item = store.recall("cap")[0]
    text = render.checked(item, store.tree())
    assert "checked as text only" in text
    assert "cogni-memory[go]" in text


def test_the_text_check_cannot_see_what_the_parsed_check_can(no_grammar):
    """A renamed variable around the cited line is invisible as text: the honest limit."""
    tree = GoTree({"app.go": SOURCE})
    anchor = capture("app.go", SOURCE, 7, 7, tree=tree)
    renamed = GoTree({"app.go": SOURCE.replace("if a > MaxSize", "if a > Other")})
    assert check(anchor, renamed).status == VERIFIED  # the cited `return 0` is still there


def test_citing_a_name_without_the_grammar_says_how_to_get_it(no_grammar, repo):
    with pytest.raises(CogniError) as caught:
        Store().remember("x", ["app.go::Plain"])
    assert "cogni-memory[go]" in str(caught.value)


def test_a_memory_written_with_the_grammar_is_unparsed_without_it(repo):
    pytest.importorskip("tree_sitter_go")
    store = Store()
    store.remember("the cap is 100", ["app.go::MaxSize"])
    assert store.recall("cap")[0].status == VERIFIED
    golang.parse.cache_clear()
    old, golang._parser = golang._parser, None
    saved, golang.tree_sitter_go = golang.tree_sitter_go, None
    try:
        item = Store().recall("cap")[0]
        assert item.status == UNPARSED
        text = render.checked(item, Store().tree())
        assert "UNCHECKED" in text
        assert "cogni-memory[go]" in text
        assert "OUTDATED" not in text
    finally:
        golang.tree_sitter_go, golang._parser = saved, old
        golang.parse.cache_clear()


def test_the_search_for_moved_code_does_not_crash_without_the_grammar(no_grammar):
    tree = GoTree({"app.go": SOURCE, "other.go": "package app\n"})
    anchor = capture("app.go", SOURCE, 5, 5, tree=tree)
    gone = GoTree({"other.go": SOURCE.replace("func Plain", "func Renamed")})
    assert check(anchor, gone).status in (CHANGED, "missing")


def test_a_worktree_still_lists_go_files(no_grammar, repo):
    assert "app.go" in WorkTree(repo).code_files("app.go")


def test_importing_cogni_works_when_the_grammar_package_is_absent():
    """A real ImportError, not a flag: the interpreter cannot import tree_sitter_go at all."""
    code = (
        "import sys; sys.modules['tree_sitter_go'] = None\n"
        "from cogni import golang, evidence\n"
        "assert not golang.available()\n"
        "assert evidence.parse_file('a.go', 'package a\\n') is None\n"
        "print('ok')\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.stdout.strip() == "ok", done.stderr
