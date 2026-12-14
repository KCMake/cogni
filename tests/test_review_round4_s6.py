"""Round 4 review finding S6: `cogni check` with no memories passed silently, even with
--strict, so a CI gate with a wrong working-directory or an uncommitted .cogni/ passed forever.
"""

import json

import pytest

from cogni.cli import main
from cogni.store import Store


@pytest.fixture
def empty(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    return tmp_path


def test_strict_fails_when_there_is_nothing_to_check(empty, capsys):
    assert main(["check", "--strict"]) == 1
    out = capsys.readouterr()
    assert "no memories found" in out.err and "nothing was checked" in out.err
    assert out.out == "0 memories: 0 verified, 0 outdated, 0 cite no code.\n"


def test_without_strict_it_still_exits_zero_but_says_so(empty, capsys):
    assert main(["check"]) == 0
    err = capsys.readouterr().err
    assert "warning" in err and "no memories found" in err


def test_the_github_format_puts_the_notice_in_the_log_as_an_annotation(empty, capsys):
    assert main(["check", "--format", "github"]) == 0
    assert "::warning title=Cogni no memories::no memories" in capsys.readouterr().out
    assert main(["check", "--format", "github", "--strict"]) == 1
    assert "::error title=Cogni no memories::no memories" in capsys.readouterr().out


def test_json_stays_valid_json_on_standard_output(empty, capsys):
    assert main(["check", "--json", "--strict"]) == 1
    out = capsys.readouterr()
    assert json.loads(out.out) == []
    assert "no memories found" in out.err


def test_the_notice_is_not_printed_when_there_are_memories(empty, capsys):
    Store(empty).remember("a fact with no code")
    assert main(["check", "--strict"]) == 0
    assert "no memories" not in capsys.readouterr().err


def test_a_damaged_file_still_fails_without_strict(empty, capsys):
    (empty / ".cogni" / "memories").mkdir(parents=True)
    (empty / ".cogni" / "memories" / "abcd1234.json").write_text("{not json")
    assert main(["check"]) == 1
