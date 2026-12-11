import json

import pytest

from cogni.cli import main
from cogni.store import CogniError, Store, tokenize

CODE = (
    "MAX = 5\n\nclass Pool:\n    size = 10\n\n    def take(self, wait=True):\n        return wait\n"
)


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


@pytest.mark.parametrize(
    "citation,lines",
    [
        ("pool.py:1", (1, 1)),
        ("pool.py:3-4", (3, 4)),
        ("pool.py::Pool", (3, 7)),
        ("pool.py::Pool.take", (6, 7)),
        ("pool.py::Pool.take(wait)", (6, 6)),
        ("pool.py::MAX", (1, 1)),
    ],
)
def test_citation_forms(repo, citation, lines):
    anchor = Store().remember("x", [citation]).anchors[0]
    assert (anchor.start, anchor.end) == lines


@pytest.mark.parametrize(
    "citation",
    [
        "pool.py",
        "pool.py:0",
        "pool.py:99",
        "pool.py::Nope",
        "pool.py::Pool.take(nope)",
        "missing.py:1",
    ],
)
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
    assert set(tokenize("retry")) <= set(tokenize("MAX_RETRY"))
    assert set(tokenize("admin")) <= set(tokenize("only admins may delete a class"))
    assert "class" in tokenize("a class")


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


def test_outdated_output_says_what_the_value_is_now(repo):
    from cogni import render

    (repo / "pool.py").write_text("LIMIT = 4\n\ndef run(n=LIMIT, retry=2):\n    return n\n")
    store = Store()
    store.remember("run uses 4 workers and retries twice", ["pool.py:3"])
    store.remember("LIMIT is 4", ["pool.py::LIMIT"])
    edit(repo, "LIMIT = 4", "LIMIT = 16")
    edit(repo, "retry=2", "retry=9")
    shown = "\n".join(render.checked(c, store.tree()) for c in store.verify_all())
    assert shown.count("it is now: LIMIT = 16") == 2
    assert "it is now: param retry=9" in shown


def test_long_functions_are_shown_around_the_cited_line(repo):
    from cogni import render

    body = "".join(f"    step_{i}()\n" for i in range(60))
    (repo / "pool.py").write_text("def long():\n" + body)
    store = Store()
    store.remember("calls step 50", ["pool.py:52"])
    edit(repo, "step_50()", "step_fifty()")
    assert "step_fifty()" in render.checked(store.verify_all()[0], store.tree())


def test_the_same_memory_is_not_saved_twice(repo):
    store = Store()
    first = store.remember("size is 10", ["pool.py::Pool.size"])
    assert store.remember("Size   is 10", ["pool.py::Pool.size"]).id == first.id
    assert store.remember("size is 10", ["pool.py::MAX"]).id != first.id


def test_citing_one_parameter_ignores_its_neighbours(repo):
    (repo / "pool.py").write_text("LIMIT = 4\n\ndef run(n=LIMIT, retry=2):\n    return n\n")
    store = Store()
    memory = store.remember("run uses 4 workers", ["pool.py::run(n)"])
    edit(repo, "retry=2", "retry=9")
    assert store.verify(memory).status == "verified"
    assert store.verify(store.confirm(memory.id)).status == "verified"
    edit(repo, "retry=9", "retry=7")
    assert store.verify(store.get(memory.id)).status == "verified"
    edit(repo, "LIMIT = 4", "LIMIT = 5")
    assert store.verify(store.get(memory.id)).status == "changed"


def test_resaving_after_a_constant_changed_gives_a_fresh_memory(repo):
    (repo / "pool.py").write_text("LIMIT = 4\n\ndef run(n=LIMIT):\n    return n\n")
    store = Store()
    old = store.remember("run defaults to LIMIT workers", ["pool.py:3"])
    edit(repo, "LIMIT = 4", "LIMIT = 16")
    new = store.remember("run defaults to LIMIT workers", ["pool.py:3"])
    assert new.id != old.id
    assert store.verify(new).status == "verified"


def test_resaving_under_a_changed_condition_gives_a_fresh_memory(repo):
    (repo / "pool.py").write_text("def f(x):\n    if x < 0:\n        raise ValueError\n")
    store = Store()
    old = store.remember("rejects bad x", ["pool.py:3"])
    assert store.remember("rejects bad x", ["pool.py:3"]).id == old.id
    edit(repo, "x < 0", "x < 5")
    assert store.remember("rejects bad x", ["pool.py:3"]).id != old.id


@pytest.mark.parametrize(
    "citation",
    [
        "src/c.py::Client.get",
        "src/c.py::get",
        "src/c.py::Client::get",
        "src\\c.py::Client.get",
        "src/c.py:2-3",
        "src/c.py#L2-L3",
        "src/c.py::get(timeout)",
    ],
)
def test_common_citation_styles(repo, citation):
    (repo / "src").mkdir()
    (repo / "src" / "c.py").write_text(
        "class Client:\n    def get(self, timeout=3):\n        pass\n"
    )
    memory = Store().remember("a fact", [citation])
    assert memory.anchors[0].path == "src/c.py" and memory.anchors[0].start == 2


def test_citation_mistakes_say_what_to_do(repo):
    (repo / "c.py").write_text(
        "class A:\n    def go(self):\n        pass\nclass B:\n    def go(self):\n        pass\n"
    )
    store = Store()
    for citation, hint in [
        ("c.py", "which lines"),
        ("c.py::go", "A.go, B.go"),
        ("c.py::stop", "functions and classes"),
        ("c.py::stop(x)", "functions and classes"),
    ]:
        with pytest.raises(CogniError, match=hint):
            store.remember("a fact", [citation])


def test_search_looks_inside_the_cited_code(repo):
    store = Store()
    store.remember("the cap", ["pool.py::MAX"])
    assert [r.memory.text for r in store.recall("MAX")] == ["the cap"]
    (repo / "notes.md").write_text("The port is 8080.\n")
    store.remember("server setting", ["notes.md:1"])
    assert [r.memory.text for r in store.recall("port")] == ["server setting"]
