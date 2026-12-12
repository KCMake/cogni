import json

import pytest

from cogni.cli import main
from cogni.store import CogniError, Store


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    (tmp_path / "a.py").write_text(
        "import functools\n\n\n@functools.cache\ndef f(x):\n    return x\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    return tmp_path


def test_a_poisoned_layout_entry_does_not_crash_check(repo, capsys):
    memory = Store(repo).remember("f is cached", ["a.py::f"])
    path = repo / ".cogni" / "memories" / f"{memory.id}.json"
    data = json.loads(path.read_text())
    data["anchors"][0]["layout"] = [["f", "decorators", ["notab"]]]
    path.write_text(json.dumps(data))
    (repo / "a.py").write_text(
        "import functools\n\n\n@functools.lru_cache\ndef f(x):\n    return x\n"
    )
    assert main(["check"]) in (0, 1)  # reported, never a traceback
    capsys.readouterr()
    assert main(["recall", "cached"]) == 0


def test_strict_makes_an_unparseable_file_fail_the_check(repo):
    Store(repo).remember("f returns x", ["a.py::f"])
    (repo / "a.py").write_text("def f(:\n")
    assert main(["check"]) == 0
    assert main(["check", "--strict"]) == 1


def test_a_mistyped_root_is_an_error_not_a_new_folder(tmp_path, capsys):
    typo = tmp_path / "typo" / "dir"
    assert main(["--root", str(typo), "add", "x"]) == 2
    assert not typo.exists()
    assert "not a folder" in capsys.readouterr().err
    with pytest.raises(CogniError):
        Store(typo)


def test_a_root_that_is_a_file_is_an_error(tmp_path, capsys):
    target = tmp_path / "f.py"
    target.write_text("x = 1\n")
    assert main(["--root", str(target), "check"]) == 2
    assert "Traceback" not in capsys.readouterr().err


def test_a_cogni_that_is_a_file_is_an_error_not_a_traceback(repo, capsys):
    (repo / ".cogni").write_text("not a folder")
    assert main(["add", "x"]) == 2
    assert "Traceback" not in capsys.readouterr().err
