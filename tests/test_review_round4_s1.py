"""Round 4 review findings S1: a Python file that `ast.parse` cannot swallow.

CPython 3.13 raises `MemoryError: Parser stack overflowed` for a very long elif chain,
which used to escape every handler: `cogni check` printed a traceback and the SessionStart
hook said nothing about any memory. The file must now be reported as unchecked while every
other memory is still reported.
"""

import ast
import io
import json

import pytest

from cogni import hooks
from cogni.cli import main
from cogni.store import Store

MARKER = "# parser-" + "breaks-here"
HEAD = "def f(a):\n    if a == 0:\n        return 0\n"
SMALL = HEAD + "    return a\n"


def elif_chain(count=6000):
    return HEAD + "".join(f"    elif a == {i}:\n        return {i}\n" for i in range(1, count))


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    (tmp_path / "big.py").write_text(SMALL)
    (tmp_path / "ok.py").write_text("def g(x):\n    return x + 1\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    return tmp_path


def break_parser(monkeypatch, error):
    real = ast.parse

    def parse(source, *args, **kwargs):
        if isinstance(source, str) and MARKER in source:
            raise type(error)(*error.args)
        return real(source, *args, **kwargs)

    monkeypatch.setattr(ast, "parse", parse)


def test_the_real_pathological_file_never_gives_a_traceback(repo, capsys):
    Store(repo).remember("g adds one", ["ok.py::g"])
    Store(repo).remember("f returns a", ["big.py::f"])
    (repo / "big.py").write_text(elif_chain())
    assert main(["check"]) == 0
    out = capsys.readouterr()
    assert "Traceback" not in out.err
    assert "2 memories" in out.out and "1 unchecked" in out.out
    assert main(["check", "--strict"]) == 1  # unchecked, not "outdated" and not a crash


@pytest.mark.parametrize(
    "error",
    [
        MemoryError("Parser stack overflowed"),
        RecursionError("too deep"),
        OverflowError("x"),
        TypeError("odd"),
        RuntimeError("odd"),
    ],
)
def test_any_exception_from_parsing_is_an_unchecked_verdict(repo, capsys, monkeypatch, error):
    Store(repo).remember("g adds one", ["ok.py::g"])
    Store(repo).remember("f returns a", ["big.py::f"])
    (repo / "big.py").write_text(SMALL + f"    {MARKER}\n")
    break_parser(monkeypatch, error)
    assert main(["check", "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    statuses = {r["text"]: r["status"] for r in report}
    assert statuses["g adds one"] == "verified"
    assert statuses["f returns a"] == "unparsed"


def test_adding_a_citation_into_such_a_file_is_a_refusal(repo, capsys, monkeypatch):
    (repo / "big.py").write_text(SMALL + f"    {MARKER}\n")
    break_parser(monkeypatch, MemoryError("Parser stack overflowed"))
    code = main(["add", "f returns a", "-c", "big.py::f"])
    err = capsys.readouterr().err
    assert code != 0 and "Traceback" not in err and err.strip()


def test_the_session_start_hook_still_reports_the_other_memories(repo, monkeypatch):
    Store(repo).remember("g adds one", ["ok.py::g"])
    Store(repo).remember("f returns a", ["big.py::f"])
    (repo / "ok.py").write_text("def g(x):\n    return x + 2\n")  # makes g outdated
    (repo / "big.py").write_text(SMALL + f"    {MARKER}\n")
    break_parser(monkeypatch, MemoryError("Parser stack overflowed"))
    out = io.StringIO()
    code = hooks.main(
        ["SessionStart"], stdin=io.BytesIO(json.dumps({"cwd": str(repo)}).encode()), stdout=out
    )
    assert code == 0
    context = json.loads(out.getvalue())["hookSpecificOutput"]["additionalContext"]
    assert "g adds one" in context


def test_a_verifier_that_raises_for_one_memory_does_not_hide_the_others(repo, monkeypatch):
    import cogni.store as store_module

    Store(repo).remember("g adds one", ["ok.py::g"])
    Store(repo).remember("f returns a", ["big.py::f"])
    real = store_module.check

    def check(anchor, tree):
        if anchor.path == "big.py":
            raise MemoryError("boom")
        return real(anchor, tree)

    monkeypatch.setattr(store_module, "check", check)
    results = Store(repo).verify_all()
    assert {r.memory.text: r.status for r in results} == {
        "g adds one": "verified",
        "f returns a": "unparsed",
    }
