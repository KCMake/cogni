"""Round 4 review finding S4: a spurious "points outside" error while another thread or
process is creating .cogni/memories for the first time (seen on Windows CI).

On Windows, resolving a folder that is half created can come back as a different spelling
of the path. The test forces that interleaving on any system: one writer is stopped in the
middle of creating the folder while a second one looks at it, and resolving a folder that
does not exist yet answers with an alias the way the Windows call did.
"""

import threading
import time
from pathlib import Path

import pytest

from cogni.store import CogniError, Store


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    return tmp_path.resolve()


def test_a_folder_that_is_still_being_created_is_not_a_link(repo, monkeypatch):
    first_store, second_store = Store(repo), Store(repo)
    folder = first_store.folder
    real_resolve, real_mkdir = Path.resolve, Path.mkdir
    midway, release = threading.Event(), threading.Event()
    seen_alias = []

    def resolve(self, *args, **kwargs):
        if (
            self == folder and folder.parent.exists() and not folder.exists()
        ):  # half made: the Windows glitch, an alias
            seen_alias.append(True)
            return Path("/alias-of-nothing") / "memories"
        return real_resolve(self, *args, **kwargs)

    def mkdir(self, *args, **kwargs):
        if self == folder and not midway.is_set():
            self.parent.mkdir(exist_ok=True)  # .cogni exists, memories does not yet
            midway.set()
            release.wait(5)
        return real_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve)
    monkeypatch.setattr(Path, "mkdir", mkdir)
    errors, saved = [], []

    def writer(store, text):
        try:
            saved.append(store.remember(text))
        except CogniError as error:
            errors.append(str(error))

    one = threading.Thread(target=writer, args=(first_store, "one"))
    one.start()
    assert midway.wait(5)
    two = threading.Thread(target=writer, args=(second_store, "two"))
    two.start()
    time.sleep(0.1)  # the second writer is looking at the half-made folder
    release.set()
    one.join(10)
    two.join(10)
    assert seen_alias, "the interleaving was not reached"
    assert errors == []
    assert sorted(m.text for m in saved) == ["one", "two"]
    assert len(list(folder.glob("*.json"))) == 2


def test_six_threads_creating_the_store_together(repo):
    errors, ids = [], []

    def go(n):
        try:
            ids.append(Store(repo).remember(f"fact number {n}").id)
        except CogniError as error:
            errors.append(str(error))

    threads = [threading.Thread(target=go, args=(n,)) for n in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert errors == []
    assert len(set(ids)) == 6


@pytest.mark.skipif(not hasattr(Path, "symlink_to"), reason="needs symlinks")
def test_a_real_link_out_of_the_project_is_still_refused_at_once(repo, tmp_path_factory):
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    (repo / ".cogni").symlink_to(elsewhere, target_is_directory=True)
    started = time.monotonic()
    with pytest.raises(CogniError, match="points outside"):
        Store(repo).remember("x")
    assert time.monotonic() - started < 0.2  # no waiting for a link, it is not transient
    assert list(elsewhere.iterdir()) == []


def test_a_resolution_that_stays_outside_is_refused_after_a_few_waits(repo, monkeypatch):
    store = Store(repo)
    real_resolve = Path.resolve

    def resolve(self, *args, **kwargs):
        if self == store.folder:
            return Path("/somewhere/else")
        return real_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", resolve)
    with pytest.raises(CogniError, match="points outside"):
        store.remember("x")
