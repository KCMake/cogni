"""Round 4 review findings S3 and N6 (the write path of the store).

S3: memories were written in text mode, so Windows stored CRLF and the size cap measured
the LF text. The bytes on disk are now the LF text on every system.
N6: a failed write leaves no .tmp file; new files follow the umask; `recall -n 0` or a
negative number is an error (or no results) and not one result.
"""

import json
import os
import stat
import sys

import pytest

from cogni.cli import main
from cogni.store import CogniError, Store


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    return tmp_path


def test_stored_bytes_are_lf_only_and_the_text_that_was_measured(repo, monkeypatch):
    # Simulate a system that translates newlines when a file is written in text mode.
    real_fdopen = os.fdopen

    def fdopen(handle, mode="r", *args, **kwargs):
        if "b" not in mode and kwargs.get("newline") is None:
            kwargs["newline"] = "\r\n"
        return real_fdopen(handle, mode, *args, **kwargs)

    monkeypatch.setattr(os, "fdopen", fdopen)
    memory = Store(repo).remember("a fact")
    raw = (repo / ".cogni" / "memories" / f"{memory.id}.json").read_bytes()
    assert b"\r" not in raw
    assert raw.endswith(b"}\n")
    assert json.loads(raw)["text"] == "a fact"


def test_the_size_cap_is_measured_on_the_stored_bytes(repo):
    from cogni.store import MAX_FILE, _dump

    store = Store(repo)
    memory = store.remember("a fact\nwith a line break")
    path = repo / ".cogni" / "memories" / f"{memory.id}.json"
    assert path.read_bytes() == (_dump(memory.to_dict()) + "\n").encode("utf-8")
    assert path.stat().st_size <= MAX_FILE // 2


@pytest.mark.skipif(sys.platform == "win32", reason="permission bits")
def test_new_memories_follow_the_umask(repo):
    old = os.umask(0o022)
    try:
        memory = Store(repo).remember("readable by the team")
    finally:
        os.umask(old)
    mode = stat.S_IMODE((repo / ".cogni" / "memories" / f"{memory.id}.json").stat().st_mode)
    assert mode == 0o644


def test_a_failed_write_leaves_no_temporary_file(repo, monkeypatch):
    store = Store(repo)

    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        store.remember("will not be saved")
    assert [p.name for p in store.folder.iterdir()] == []


def test_a_failure_while_writing_the_bytes_leaves_no_temporary_file(repo, monkeypatch):
    real_fdopen = os.fdopen

    class Broken:
        def __init__(self, handle):
            self.handle = real_fdopen(handle, "wb")

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.handle.close()

        def write(self, data):
            raise OSError("no space left on device")

    monkeypatch.setattr(os, "fdopen", lambda handle, *a, **k: Broken(handle))
    store = Store(repo)
    with pytest.raises(OSError):
        store.remember("will not be saved")
    assert list(store.folder.glob("*")) == []


@pytest.mark.parametrize("number", ["0", "-1", "-5", "x"])
def test_recall_refuses_a_limit_below_one(repo, capsys, number):
    Store(repo).remember("the cache is warm")
    with pytest.raises(SystemExit) as stopped:
        main(["recall", "-n", number, "cache"])
    assert stopped.value.code == 2
    assert "Traceback" not in capsys.readouterr().err


def test_the_store_returns_nothing_for_a_limit_below_one(repo):
    store = Store(repo)
    store.remember("the cache is warm")
    assert store.recall("cache", 0) == []
    assert store.recall("cache", -3) == []
    assert len(store.recall("cache", 1)) == 1


def test_oversize_memories_are_still_refused(repo):
    with pytest.raises(CogniError):
        Store(repo).remember("y" * 5000)
