import json

import pytest

from cogni.cli import main
from cogni.store import CogniError, Store, tokenize

CODE = "MAX = 5\n\nclass Pool:\n    size = 10\n\n    def take(self, wait=True):\n        return wait\n"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / "pool.py").write_text(CODE)
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    return tmp_path


def edit(repo, old, new):
    path = repo / "pool.py"
    path.write_text(path.read_text().replace(old, new))


def test_remember_recall_and_detect_change(repo):
    store = Store()
    memory = store.remember("Pool holds 10 connections", ["pool.py::Pool.size"])
    assert (repo / ".cogni" / "memories" / f"{memory.id}.json").exists()
    assert store.recall("how many connections")[0].status == "verified"
    edit(repo, "size = 10", "size = 20")
    assert store.recall("connections")[0].status == "changed"


@pytest.mark.parametrize("citation,lines", [
    ("pool.py:1", (1, 1)),
    ("pool.py:3-4", (3, 4)),
    ("pool.py::Pool", (3, 7)),
    ("pool.py::Pool.take", (6, 7)),
    ("pool.py::Pool.take(wait)", (6, 6)),
    ("pool.py::MAX", (1, 1)),
])
def test_citation_forms(repo, citation, lines):
    anchor = Store().remember("x", [citation]).anchors[0]
    assert (anchor.start, anchor.end) == lines


@pytest.mark.parametrize("citation", [
    "pool.py", "pool.py:0", "pool.py:99", "pool.py::Nope", "pool.py::Pool.take(nope)", "missing.py:1",
])
def test_bad_citations_explain_themselves(repo, citation):
    with pytest.raises(CogniError):
        Store().remember("x", [citation])
    assert Store().all() == []


def test_cannot_cite_outside_the_repository(repo, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "private.py"
    outside.write_text("PASSWORD = 'hunter2'\n")
    (repo / "link.py").symlink_to(outside)
    for citation in (f"{outside}:1", "../private.py:1", "link.py:1"):
        with pytest.raises(CogniError):
            Store().remember("x", [citation])


@pytest.mark.parametrize("name", [".env", ".env.local", "server.pem", "id_rsa", "credentials.json"])
def test_cannot_cite_secret_files(repo, name):
    (repo / name).write_text("TOKEN=abc\n")
    with pytest.raises(CogniError, match="secrets"):
        Store().remember("x", [f"{name}:1"])


def test_update_keeps_history_and_confirm_reanchors(repo):
    store = Store()
    memory = store.remember("size is 10", ["pool.py::Pool.size"])
    edit(repo, "MAX = 5", "MAX = 5\n\n\n")
    assert store.confirm(memory.id).anchors[0].start == 7
    edit(repo, "size = 10", "size = 20")
    with pytest.raises(CogniError, match="new citations"):
        store.confirm(memory.id)
    updated = store.update(memory.id, "size is 20", ["pool.py::Pool.size"])
    assert store.verify(updated).status == "verified"
    assert [h["text"] for h in updated.history] == ["size is 10", "size is 10"]


def test_damaged_file_does_not_break_the_store(repo):
    store = Store()
    store.remember("fine")
    (store.folder / "broken.json").write_text("{not json")
    assert [m.text for m in store.all()] == ["fine"]


def test_identifiers_are_split_for_search():
    assert {"get", "user", "id"} <= set(tokenize("getUserID"))
    assert {"max", "retries"} <= set(tokenize("MAX_RETRIES"))


def test_forget(repo):
    store = Store()
    memory = store.remember("temp")
    store.forget(memory.id)
    assert store.all() == []
    with pytest.raises(CogniError):
        store.forget("../../etc")


def test_cli_check_fails_ci_when_outdated(repo, capsys):
    assert main(["add", "size is 10", "-c", "pool.py::Pool.size"]) == 0
    assert main(["check"]) == 0
    edit(repo, "size = 10", "size = 20")
    capsys.readouterr()
    assert main(["check", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)[0]["status"] == "changed"
    assert main(["add", "x", "-c", "nope"]) == 2


def test_uses_the_project_folder_claude_code_provides(tmp_path, monkeypatch):
    project, elsewhere = tmp_path / "project", tmp_path / "elsewhere"
    (project / ".git").mkdir(parents=True)
    elsewhere.mkdir()
    monkeypatch.delenv("COGNI_ROOT", raising=False)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))
    monkeypatch.chdir(elsewhere)
    assert Store().root == project.resolve()


def test_very_wide_citations_are_refused(repo):
    (repo / "big.py").write_text("class Big:\n" + "    x = 1\n" * 100)
    with pytest.raises(CogniError, match="limit"):
        Store().remember("x", ["big.py::Big"])
