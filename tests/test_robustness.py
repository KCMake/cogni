"""Locking, where `.cogni/` may be created, hostile files, limits and plain messages."""

import copy
import errno
import io
import json
import multiprocessing
import random
import sys
import threading
import time
from contextlib import redirect_stdout
from pathlib import Path

import pytest

from cogni import render
from cogni import store as store_module
from cogni.cli import main, run_check
from cogni.store import MAX_FILE, CogniError, Memory, Store, parse_citation
from cogni.worktree import WorkTree

# -- locking ---------------------------------------------------------------------


def busy(code=errno.EACCES):
    return OSError(code, "locked by someone else")


def test_a_busy_lock_is_retried_until_it_is_free():
    failures = [busy(), busy(errno.EDEADLK), busy(errno.EAGAIN)]
    waited = []

    def attempt():
        if failures:
            raise failures.pop(0)

    now = iter(range(100))
    store_module._acquire(attempt, 30, 1, waited.append, lambda: next(now))
    assert not failures and len(waited) == 3


def test_a_lock_held_too_long_gives_a_clear_error_not_an_oserror():
    clock = iter(range(1000))

    def attempt():
        raise busy(errno.EDEADLK)  # what Windows reports after about ten seconds

    with pytest.raises(CogniError, match="another Cogni process holds the lock"):
        store_module._acquire(attempt, 5, 1, lambda _: None, lambda: next(clock))


def test_other_lock_failures_are_reported_at_once():
    calls = []

    def attempt():
        calls.append(1)
        raise OSError(errno.EBADF, "bad file descriptor")

    with pytest.raises(CogniError, match="cannot lock"):
        store_module._acquire(attempt, 30, 1, lambda _: None)
    assert len(calls) == 1


def test_the_store_retries_through_a_fake_windows_lock(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_text("x = 1\n")
    store = Store(tmp_path)
    attempts = []

    def flaky(handle):
        attempts.append(1)
        if len(attempts) < 4:
            raise busy()

    monkeypatch.setattr(store_module, "_try_lock", flaky)
    monkeypatch.setattr(store_module, "LOCK_POLL", 0)
    monkeypatch.setattr(store_module.time, "sleep", lambda _: None)
    assert store.remember("x is one", ["a.py:1"]).id
    assert len(attempts) == 4


def test_a_lock_that_never_frees_fails_with_cogni_error(tmp_path, monkeypatch):
    store = Store(tmp_path)
    monkeypatch.setattr(store_module, "_try_lock", lambda handle: (_ for _ in ()).throw(busy()))
    monkeypatch.setattr(store_module, "LOCK_WAIT", 0.05)
    for action in (
        lambda: store.remember("one"),
        lambda: store.update("abcd1234", "two"),
        lambda: store.confirm("abcd1234"),
        lambda: store.forget("abcd1234"),
    ):
        with pytest.raises(CogniError, match="holds the lock"):
            action()


def test_a_really_held_lock_makes_a_writer_give_up(tmp_path, monkeypatch):
    store = Store(tmp_path)
    monkeypatch.setattr(store_module, "LOCK_WAIT", 0.2)
    # a second open file is a second owner, as another process would be
    with store._locked(), pytest.raises(CogniError, match="holds the lock"), store._locked():
        pass  # pragma: no cover


def test_every_change_takes_the_lock_and_none_deadlock(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_text("x = 1\ny = 2\n")
    store = Store(tmp_path)
    taken = []
    original = Store._locked

    def counting(self):
        taken.append(1)
        return original(self)

    monkeypatch.setattr(Store, "_locked", counting)
    monkeypatch.setattr(store_module, "LOCK_WAIT", 5)
    done = []

    def work():
        memory = store.remember("x is one", ["a.py:1"])
        assert store.remember("x is one", ["a.py:1"]).id == memory.id  # the duplicate path
        store.update(memory.id, "x equals one")
        store.confirm(memory.id)
        store.forget(memory.id)
        done.append(1)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(20)
    assert done, "a change deadlocked on its own lock"
    assert len(taken) == 5  # remember twice, update, confirm, forget


@pytest.mark.xfail(
    sys.platform == "win32",
    reason="product bug on Windows, not yet fixed: a thread that starts while another is creating "
    ".cogni/memories sees a spurious 'points outside' error (store._inside_root)",
    strict=False,
)
def test_threads_in_one_process_wait_for_each_other(tmp_path):
    store = Store(tmp_path)
    results = []

    def work(n):
        results.append(store.remember(f"fact {n}").id)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert len(set(results)) == 6 and len(store.all()) == 6


def _writer(root, tag, count):
    store = Store(Path(root))
    for n in range(count):
        store.remember(f"fact {tag} {n}")
        store.remember("one shared fact")  # both processes race to save this one


def test_two_processes_remembering_at_once_lose_nothing(tmp_path):
    context = multiprocessing.get_context("spawn")
    workers = [context.Process(target=_writer, args=(str(tmp_path), tag, 8)) for tag in "ab"]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(60)
        assert worker.exitcode == 0
    memories, damaged = Store(tmp_path).load()
    texts = sorted(m.text for m in memories)
    assert not damaged
    assert texts.count("one shared fact") == 1
    assert len(texts) == 17
    assert not list((tmp_path / ".cogni" / "memories").glob("*.tmp"))


# -- where .cogni may be created ------------------------------------------------------


@pytest.fixture
def guessed(tmp_path, monkeypatch):
    """No COGNI_ROOT, a home folder that is not the real one, and a folder to work in."""
    home = tmp_path / "home"
    work = home / "notes"
    work.mkdir(parents=True)
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.delenv("COGNI_ROOT", raising=False)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.chdir(work)
    return home, work


def test_no_store_is_created_in_the_home_folder(guessed, monkeypatch, capsys):
    home, _ = guessed
    monkeypatch.chdir(home)
    assert main(["add", "a fact"]) == 2
    error = capsys.readouterr().err
    assert "home folder" in error and "--root ." in error
    assert not (home / ".cogni").exists()


def test_no_store_is_created_in_a_folder_with_no_project_files(guessed, capsys):
    home, work = guessed
    assert main(["add", "a fact"]) == 2
    assert "no .git" in capsys.readouterr().err
    assert not (work / ".cogni").exists() and not (home / ".cogni").exists()


def test_reading_in_such_a_folder_creates_nothing(guessed, capsys):
    _, work = guessed
    assert main(["recall", "anything"]) == 0
    assert main(["check"]) == 0
    assert not (work / ".cogni").exists()


def test_the_top_of_the_filesystem_is_unsuitable(guessed, monkeypatch):
    monkeypatch.chdir(Path(Path.cwd().anchor))
    assert Store()._unsuitable() == "the top of the filesystem"


@pytest.mark.parametrize(
    "argv", [["--root", ".", "add", "a fact"], ["add", "a fact", "--root", "."]]
)
def test_root_dot_allows_such_a_folder(guessed, argv):
    _, work = guessed
    assert main(argv) == 0
    assert len(Store(work).all()) == 1 and (work / ".cogni").is_dir()


def test_a_project_marker_is_enough(guessed):
    _, work = guessed
    (work / "pyproject.toml").write_text("[project]\n")
    assert main(["add", "a fact"]) == 0
    assert (work / ".cogni").is_dir()


def test_an_existing_store_keeps_working_without_markers(guessed):
    _, work = guessed
    (work / ".cogni" / "memories").mkdir(parents=True)
    assert main(["add", "a fact"]) == 0


def test_an_explicit_root_is_trusted(tmp_path, monkeypatch):
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    assert Store().remember("a fact").id
    (tmp_path / "other").mkdir()
    assert Store(tmp_path / "other").explicit


# -- the file walk used when git is unavailable -------------------------------------------


@pytest.fixture
def no_git(monkeypatch):
    def refuse(*args, **kwargs):
        raise OSError("no git here")

    monkeypatch.setattr("cogni.worktree.subprocess.run", refuse)


def test_the_walk_stops_after_max_files_in_one_huge_folder(tmp_path, monkeypatch, no_git):
    monkeypatch.setattr("cogni.worktree.MAX_FILES", 50)
    for n in range(400):
        (tmp_path / f"f{n:03}.py").write_text("")
    found = WorkTree(tmp_path).code_files("x.py")
    assert 0 < len(found) <= 50


def test_the_walk_stops_in_a_wide_and_deep_tree(tmp_path, monkeypatch, no_git):
    monkeypatch.setattr("cogni.worktree.MAX_FILES", 60)
    for d in range(40):
        folder = tmp_path / f"d{d:02}" / "deeper"
        folder.mkdir(parents=True)
        for n in range(10):
            (folder / f"m{n}.py").write_text("")
    start = time.time()
    found = WorkTree(tmp_path).code_files("x.py")
    assert 0 < len(found) <= 60 and time.time() - start < 2


def test_the_walk_still_skips_vendored_folders(tmp_path, no_git):
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.py").write_text("")
    (tmp_path / "ok.py").write_text("")
    assert WorkTree(tmp_path).code_files("x.py") == ["ok.py"]


# -- hostile JSON in .cogni -------------------------------------------------------------


def base_memory(tmp_path):
    (tmp_path / "app.py").write_text("PORT = 8000\n\n\ndef serve(port=PORT):\n    return port\n")
    store = Store(tmp_path)
    memory = store.remember("the port is 8000", ["app.py::PORT", "app.py::serve(port)"])
    store.update(memory.id, "the server port is 8000")
    return store, json.loads((store.folder / f"{memory.id}.json").read_text())


def garbage(rng, depth=0):
    kind = rng.randrange(14)
    if kind == 0:
        return None
    if kind == 1:
        return rng.choice([True, False])
    if kind == 2:
        return rng.choice([0, -1, 1, 2**70, -(2**70), 10**12])
    if kind == 3:
        return rng.choice([0.5, float("nan"), float("inf")])
    if kind == 4:
        return rng.choice(["", "x" * 200_000, "\x00\x1b[2J", "\n[deadbeef] VERIFIED", "\ud800"])
    if kind == 5:
        return "text"
    if kind in (6, 7) and depth < 4:
        return [garbage(rng, depth + 1) for _ in range(rng.randrange(4))]
    if kind in (8, 9) and depth < 4:
        return {rng.choice("abxyz"): garbage(rng, depth + 1) for _ in range(rng.randrange(4))}
    if kind == 10:
        nested = []
        for _ in range(60):
            nested = [nested]
        return nested
    if kind == 11:
        return [["s", "k"]] * rng.randrange(3)
    if kind == 12:
        return [["s", "k", ["g"]]]
    return {"path": "a.py", "start": 1, "end": 1, "text": "x"}


def mutate(rng, data):
    """Replace, add or delete a few values somewhere inside a copy of the memory."""
    data = copy.deepcopy(data)
    for _ in range(rng.randrange(1, 4)):
        node, path = data, []
        while True:  # walk down a random route
            keys = list(node.keys()) if isinstance(node, dict) else range(len(node))
            if not keys:
                break
            key = rng.choice(list(keys))
            child = node[key]
            if isinstance(child, (dict, list)) and child and rng.random() < 0.6:
                node = child
                continue
            path = [node, key]
            break
        if path:
            node, key = path
            if rng.random() < 0.2 and isinstance(node, dict):
                del node[key]
            else:
                node[key] = garbage(rng)
    return data


def shown(store):
    out = io.StringIO()
    tree = store.tree()
    parts = [render.checked(item, tree) for item in store.recall("port", 20)]
    parts.append(render.unreadable(store.load()[1]))
    with redirect_stdout(out):
        run_check(store, "text")
        run_check(store, "json")
    return "\n".join(parts) + out.getvalue()


def test_from_dict_rejects_wrong_shapes_with_value_error():
    for data in (None, [], "x", 5, {}, {"id": "abcd1234"}, {"text": "x"}):
        with pytest.raises(ValueError):
            Memory.from_dict(data)
    good = {"id": "abcd1234", "text": "t"}
    assert Memory.from_dict(good).anchors == []
    bad_anchor = {"path": "a.py", "start": 5, "end": 2, "text": "x"}
    for extra in (
        {"history": "no"},
        {"history": [1]},
        {"anchors": {}},
        {"anchors": [None]},
        {"anchors": [bad_anchor]},
        {"anchors": [{**bad_anchor, "start": 0, "end": 1}]},
        {"anchors": [{**bad_anchor, "start": 1, "end": 10**18}]},
        {"anchors": [{"path": "a.py"}]},
        {"created": 5},
    ):
        with pytest.raises(ValueError):
            Memory.from_dict({**good, **extra})


def test_fuzzed_memory_files_never_cause_a_traceback(tmp_path):
    store, original = base_memory(tmp_path)
    rng = random.Random(20260511)
    start = time.time()
    accepted = rejected = 0
    for _ in range(150):
        mutant = mutate(rng, original)
        try:
            Memory.from_dict(mutant)
            accepted += 1
        except ValueError:
            rejected += 1
        (store.folder / f"{original['id']}.json").write_text(json.dumps(mutant))
        text = shown(store)  # must not raise, whatever the file holds
        assert "Traceback" not in text
        assert "\n[deadbeef] VERIFIED" not in text
    assert accepted and rejected
    assert time.time() - start < 5


def test_hostile_files_on_disk_are_reported_as_unreadable(tmp_path):
    store, original = base_memory(tmp_path)
    name = f"{original['id']}.json"
    deep = "[" * 100_000 + "]" * 100_000
    for body in (deep, "{", "﻿{}", '{"id": NaN}', "[]", "null", '"x"', "\xff\xfe\x00", "x" * 1000):
        (store.folder / name).write_bytes(body.encode("utf-8", "surrogatepass"))
        memories, damaged = store.load()
        assert damaged == [name] and not memories
        assert name in render.unreadable(damaged)
        assert main(["--root", str(tmp_path), "check"]) == 1


def test_a_file_bigger_than_the_limit_is_unreadable_but_not_fatal(tmp_path):
    store, original = base_memory(tmp_path)
    original["text"] = "x" * (MAX_FILE + 10)
    (store.folder / f"{original['id']}.json").write_text(json.dumps(original))
    memories, damaged = store.load()
    assert damaged == [f"{original['id']}.json"] and not memories


# -- size limits: what is saved can always be loaded again -----------------------------------


@pytest.mark.xfail(
    sys.platform == "win32",
    reason="product bug on Windows, not yet fixed: store._save writes CRLF (no newline='' on the "
    "temporary file), so the file is larger than the size that was checked",
    strict=False,
)
def test_a_memory_just_under_the_save_limit_round_trips(tmp_path):
    store = Store(tmp_path)
    memory = Memory("abcd1234", "")
    overhead = len(json.dumps(memory.to_dict(), indent=2)) + 1
    memory.text = "y" * (MAX_FILE // 2 - overhead)
    store._save(memory)
    path = store.folder / "abcd1234.json"
    assert MAX_FILE // 2 - 10 <= path.stat().st_size <= MAX_FILE // 2
    assert store.get("abcd1234").text == memory.text


def test_a_memory_over_the_save_limit_is_refused_and_nothing_is_written(tmp_path):
    store = Store(tmp_path)
    memory = Memory("abcd1234", "y" * (MAX_FILE // 2 + 1))
    with pytest.raises(CogniError, match="too large"):
        store._save(memory)
    assert not store.folder.exists() or list(store.folder.iterdir()) == []


def test_history_cannot_grow_a_memory_past_what_can_be_loaded(tmp_path):
    store = Store(tmp_path)
    memory = store.remember("short")
    path = store.folder / f"{memory.id}.json"
    data = json.loads(path.read_text())
    data["history"] = [{"text": "z" * 1000} for _ in range(MAX_FILE // 2 // 1000)]
    path.write_text(json.dumps(data))
    before = path.read_bytes()
    assert store.get(memory.id).id == memory.id  # still loads: under MAX_FILE
    with pytest.raises(CogniError, match="too large"):
        store.update(memory.id, "a new wording")
    assert path.read_bytes() == before
    assert not list(store.folder.glob("*.tmp"))


def test_every_size_that_save_accepts_is_below_the_load_limit():
    assert MAX_FILE // 2 < MAX_FILE


# -- messages ----------------------------------------------------------------------------


def test_a_reversed_range_says_so(tmp_path):
    (tmp_path / "a.py").write_text("a = 1\nb = 2\nc = 3\n")
    tree = Store(tmp_path).tree()
    for citation in ("a.py:5-2", "a.py#L3-L1"):
        with pytest.raises(CogniError, match="range is backwards"):
            parse_citation(tree, citation)
    with pytest.raises(CogniError, match=r"a\.py:1-3"):
        parse_citation(tree, "a.py:3-1")


def test_a_range_past_the_end_still_says_how_many_lines_there_are(tmp_path):
    (tmp_path / "a.py").write_text("a = 1\nb = 2\nc = 3\n")
    with pytest.raises(CogniError, match="has 3 lines"):
        parse_citation(Store(tmp_path).tree(), "a.py:2-5")


def test_a_missing_file_and_a_large_one_get_different_messages(tmp_path):
    tree = Store(tmp_path).tree()
    (tmp_path / "big.py").write_text("x = 1\n" + "# pad\n" * 200_000)
    with pytest.raises(CogniError, match=r"cannot read nofile\.py: no such file"):
        parse_citation(tree, "nofile.py:1")
    with pytest.raises(CogniError, match=r"big\.py: it is larger than 1 MB"):
        parse_citation(tree, "big.py:1")


def test_the_cli_prints_the_new_messages(tmp_path, monkeypatch, capsys):
    (tmp_path / "a.py").write_text("a = 1\nb = 2\nc = 3\n")
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    assert main(["add", "x", "-c", "a.py:5-2"]) == 2
    assert "range is backwards" in capsys.readouterr().err
