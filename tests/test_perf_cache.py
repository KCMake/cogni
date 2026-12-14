"""Caching must make `cogni check` faster without changing a single verdict.

The expected verdicts below were recorded by running the same scenarios on the
code as it was before any caching was added.
"""

import importlib.util
import os
import sys
import textwrap
import time
from pathlib import Path

import pytest

from cogni.detectors import check
from cogni.evidence import capture
from cogni.store import Store
from cogni.worktree import WorkTree

CLIENT = """
    TIMEOUT = 30
    RETRIES = 3

    class Client:
        retries = 3

        def get(self, url, timeout=TIMEOUT, verify=True):
            if not url:
                raise ValueError("url required")
            return send(url, timeout)

        def close(self):
            self.session = None
    """
UNRELATED = """
    class Client:
        retries = 3

        def subscribe(self, topic):
            return zk(topic)
    """
TS_CLIENT = """
    export class Client {
      limit = 10;

      async get(url: string, timeout = 30): Promise<Response> {
        if (!url) {
          throw new TypeError('url required');
        }
        return fetch(url, { timeout });
      }
    }
    """
SETTINGS = "LIMIT = 10\n"
USER = "from .settings import LIMIT\n\ndef run(n=LIMIT):\n    return n\n"

# name: (files before, files after, [(path, text on the cited line)])
SCENARIOS = {
    "unchanged": ({"client.py": CLIENT}, {"client.py": CLIENT}, [("client.py", "retries = 3")]),
    "moved": ({"client.py": CLIENT}, {"src/net/client.py": CLIENT}, [("client.py", "return send")]),
    "moved_module_constant": (
        {"client.py": CLIENT},
        {"net/other.py": CLIENT, "x.py": "RETRIES = 4\n"},
        [("client.py", "RETRIES = 3")],
    ),
    "ambiguous": (
        {"client.py": CLIENT},
        {"a.py": CLIENT, "b.py": CLIENT},
        [("client.py", "return send")],
    ),
    "same_name_wins": (
        {"client.py": CLIENT},
        {"a.py": CLIENT, "deep/client.py": CLIENT},
        [("client.py", "return send")],
    ),
    "deleted": ({"client.py": CLIENT}, {"other.py": "X = 1\n"}, [("client.py", "return send")]),
    "unrelated_same_name": (
        {"client.py": CLIENT},
        {"zk.py": UNRELATED},
        [("client.py", "retries = 3")],
    ),
    "candidate_does_not_parse": (
        {"client.py": CLIENT},
        {"broken.py": "class Client(:\n    get retries = 3\n", "ok.py": CLIENT},
        [("client.py", "return send")],
    ),
    "changed_value": (
        {"client.py": CLIENT},
        {"client.py": CLIENT.replace("retries = 3", "retries = 9")},
        [("client.py", "retries = 3")],
    ),
    "dependency_moved_once": (
        {"pkg/client.py": USER, "pkg/settings.py": SETTINGS},
        {"pkg/client.py": USER, "pkg/other.py": SETTINGS},
        [("pkg/client.py", "def run")],
    ),
    "dependency_in_two_places": (
        {"pkg/client.py": USER, "pkg/settings.py": SETTINGS},
        {"pkg/client.py": USER, "pkg/a.py": SETTINGS, "pkg/b.py": SETTINGS},
        [("pkg/client.py", "def run")],
    ),
    "typescript_moved": (
        {"client.ts": TS_CLIENT},
        {"http/client.ts": TS_CLIENT, "http/other.ts": "export const A = 1;\n"},
        [("client.ts", "return fetch")],
    ),
    "typescript_deleted": (
        {"client.ts": TS_CLIENT},
        {"other.ts": "export const A = 1;\n"},
        [("client.ts", "return fetch")],
    ),
}

# What the code before this change answered: (status, path, lines, lost facts).
EXPECTED = {
    "unchanged": [("verified", "client.py", (5, 5), [], [])],
    "moved": [("moved", "src/net/client.py", (10, 10), [], [])],
    "moved_module_constant": [("moved", "net/other.py", (2, 2), [], [])],
    "ambiguous": [("missing", "client.py", None, [["Client.get", "#6b1664dfe096faf7"]], [])],
    "same_name_wins": [("moved", "deep/client.py", (10, 10), [], [])],
    "deleted": [("missing", "client.py", None, [["Client.get", "#6b1664dfe096faf7"]], [])],
    "unrelated_same_name": [
        ("missing", "client.py", None, [["Client", "retries = #9084d9e7883c1863"]], [])
    ],
    "candidate_does_not_parse": [("moved", "ok.py", (10, 10), [], [])],
    "changed_value": [
        ("changed", "client.py", None, [["Client", "retries = #9084d9e7883c1863"]], [])
    ],
    "dependency_moved_once": [("verified", "pkg/client.py", (3, 3), [], [])],
    "dependency_in_two_places": [
        ("changed", "pkg/client.py", (3, 3), [["", "LIMIT = #a2838193f9273215"]], [])
    ],
    "typescript_moved": [("moved", "http/client.ts", (8, 8), [], [])],
    "typescript_deleted": [
        ("missing", "client.ts", None, [["Client.get", "return #961c680b81c3a67f"]], [])
    ],
}


class Dict:
    """A repository held in memory: it has no caches and no fast paths."""

    def __init__(self, files):
        self.files = {p: textwrap.dedent(s).lstrip("\n") for p, s in files.items()}

    def read(self, path):
        return self.files.get(path)

    def code_files(self, like):
        suffix = ".py" if like.endswith(".py") else (".ts", ".tsx")
        return sorted(p for p in self.files if p.endswith(suffix))


def write(root: Path, files) -> Path:
    for path, text in Dict(files).files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    return root


def anchors(before, cites):
    tree = Dict(before)
    found = []
    for path, needle in cites:
        source = tree.read(path)
        row = next(i for i, line in enumerate(source.splitlines(), 1) if needle in line)
        found.append(capture(path, source, row, row, tree=tree))
    return found


def answers(tree, found):
    return [
        (v.status, v.path, v.lines, [list(x) for x in v.lost], list(v.cautions))
        for v in (check(a, tree) for a in found)
    ]


@pytest.mark.parametrize("name", sorted(SCENARIOS))
def test_every_way_of_reading_gives_the_recorded_verdict(name, tmp_path):
    before, after, cites = SCENARIOS[name]
    found = anchors(before, cites)
    root = write(tmp_path, after)
    plain = answers(Dict(after), found)
    assert plain == EXPECTED[name]
    assert answers(WorkTree(root), found) == plain  # remembered reads
    assert answers(WorkTree(root), found) == plain
    kept = WorkTree(root)
    with kept.snapshot():
        assert answers(kept, found) == plain  # one run, frozen
        assert answers(kept, found) == plain  # and asked again
    assert answers(kept, found) == plain  # and after the run


def test_scenarios_reach_every_verdict():
    seen = {row[0] for rows in EXPECTED.values() for row in rows}
    assert {"verified", "moved", "changed", "missing"} <= seen


def test_holding_matches_reading_every_file(tmp_path):
    files = {f"p/m{i}.py": f"def f{i}():\n    return 'send run {i}'\n" for i in range(12)}
    files["p/bad.py"] = "def (:\n  send run\n"
    root = write(tmp_path, files)
    (root / "p" / "latin.py").write_bytes(b"# caf\xe9 send run\n")
    (root / "p" / "huge.py").write_text("send run\n" + "#" * 1_100_000)
    for names in ([], ["send"], ["send", "run"], ["f3"], ["nothing"], ["run", "f11"]):
        expected = []
        old = WorkTree(root)
        for path in old.code_files("x.py"):
            text = old.read(path)
            if text is not None and all(n in text for n in names):
                expected.append((path, text))
        assert WorkTree(root).holding("x.py", names) == expected
        tree = WorkTree(root)
        with tree.snapshot():
            assert tree.holding("x.py", names) == expected
            assert tree.holding("x.py", names) == expected  # from the memo


# --- Reads are remembered, but never served stale -----------------------------


def age(path: Path, seconds: float = 3600) -> None:
    """Make a file look as if it was written long ago, as files in a checkout are."""
    then = time.time() - seconds
    os.utime(path, (then, then))


class Counting(WorkTree):
    loads = 0

    def _load(self, path):
        self.loads += 1
        return super()._load(path)


def test_an_unchanged_file_is_read_from_disk_once(tmp_path):
    (tmp_path / "a.py").write_text("X = 1\n")
    age(tmp_path / "a.py")
    tree = Counting(tmp_path)
    assert [tree.read("a.py") for _ in range(5)] == ["X = 1\n"] * 5
    assert tree.loads == 1


def test_a_changed_file_is_read_again(tmp_path):
    path = tmp_path / "a.py"
    path.write_text("X = 1\n")
    age(path, 3600)
    tree = Counting(tmp_path)
    assert tree.read("a.py") == "X = 1\n"
    path.write_text("X = 2\n")  # same size
    age(path, 1800)
    assert tree.read("a.py") == "X = 2\n"
    path.write_text("X = 22\n")  # different size
    age(path, 1800)
    assert tree.read("a.py") == "X = 22\n"
    assert tree.loads == 3


@pytest.mark.xfail(
    sys.platform == "win32",
    reason="Windows file timestamps are coarse; the cache key can miss a same-size edit within one tick (known, Windows is experimental)",
    strict=False,
)
def test_same_size_same_timestamp_edit_is_noticed(tmp_path):
    """A rewrite that keeps size and modification time still changes the inode's ctime."""
    path = tmp_path / "a.py"
    path.write_text("X = 1\n")
    age(path)
    tree = WorkTree(tmp_path)
    assert tree.read("a.py") == "X = 1\n"
    stamp = path.stat().st_mtime_ns
    time.sleep(0.02)
    path.write_text("X = 2\n")
    os.utime(path, ns=(stamp, stamp))
    assert tree.read("a.py") == "X = 2\n"


def test_a_file_edited_just_after_being_read_is_not_served_stale(tmp_path):
    """File systems keep time in coarse ticks, so a recent file is never trusted."""
    path = tmp_path / "a.py"
    for i in range(30):  # no sleeping and no timestamp tricks
        path.write_text(f"X = {i % 10}\n")
        assert WorkTree(tmp_path).read("a.py") == f"X = {i % 10}\n"
    tree = WorkTree(tmp_path)
    for i in range(30):
        path.write_text(f"X = {i % 10}\n")
        assert tree.read("a.py") == f"X = {i % 10}\n"


def test_a_coarse_clock_cannot_hide_a_recent_edit(tmp_path, monkeypatch):
    """Pretend the file system's clock is too coarse to tell two writes apart."""
    from types import SimpleNamespace

    now = time.time_ns()

    def coarse(self, path):
        info = os.stat(tmp_path / path)
        return SimpleNamespace(
            st_mtime_ns=now, st_ctime_ns=now, st_size=info.st_size, st_ino=1, st_dev=1
        )

    monkeypatch.setattr(WorkTree, "_stat", coarse)
    path = tmp_path / "a.py"
    path.write_text("X = 1\n")
    tree = WorkTree(tmp_path)
    assert tree.read("a.py") == "X = 1\n"
    path.write_text("X = 2\n")  # same size, same timestamps as far as anyone can tell
    assert tree.read("a.py") == "X = 2\n"
    # a file that has been quiet for a while is trusted
    monkeypatch.setattr(
        WorkTree,
        "_stat",
        lambda self, path: SimpleNamespace(
            st_mtime_ns=now - 10**10, st_ctime_ns=now - 10**10, st_size=6, st_ino=1, st_dev=1
        ),
    )
    quiet = Counting(tmp_path)
    assert [quiet.read("a.py") for _ in range(3)] == ["X = 2\n"] * 3
    assert quiet.loads == 1


def test_deleted_then_recreated_files_follow_the_disk(tmp_path):
    path = tmp_path / "a.py"
    path.write_text("X = 1\n")
    age(path)
    tree = WorkTree(tmp_path)
    assert tree.read("a.py") == "X = 1\n"
    path.unlink()
    assert tree.read("a.py") is None
    path.write_text("X = 3\n")
    assert tree.read("a.py") == "X = 3\n"


def test_remembered_reads_do_not_bypass_the_safety_rules(tmp_path):
    (tmp_path / "secret.env").write_text("A=1\n")
    (tmp_path / "ok.py").write_text("A = 1\n")
    tree = WorkTree(tmp_path)
    assert tree.read("secret.env") is None
    assert tree.read("secret.env") is None
    assert tree.read("../outside.py") is None
    assert tree.read(".git/config") is None
    assert tree.read("bad\0name.py") is None
    (tmp_path / "link.py").symlink_to("/etc/hostname")
    assert tree.read("link.py") is None
    assert tree.read("link.py") is None


def test_the_read_cache_is_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr("cogni.worktree.CACHE_CHARS", 1000)
    for i in range(20):
        (tmp_path / f"m{i}.py").write_text("#" * 300 + "\n")
    tree = WorkTree(tmp_path)
    for i in range(20):
        assert tree.read(f"m{i}.py") == "#" * 300 + "\n"
    assert tree._held <= 1000
    assert len(tree._reads) <= 3
    assert tree.read("m0.py") == "#" * 300 + "\n"


def test_a_snapshot_is_frozen_and_the_next_one_starts_fresh(tmp_path):
    path = tmp_path / "a.py"
    path.write_text("X = 1\n")
    tree = WorkTree(tmp_path)
    with tree.snapshot():
        assert tree.read("a.py") == "X = 1\n"
        path.write_text("X = 2\n")
        assert tree.read("a.py") == "X = 1\n"  # one run sees one version
    assert tree.read("a.py") == "X = 2\n"  # leaving it brings the disk back
    path.write_text("X = 3\n")
    with tree.snapshot():
        assert tree.read("a.py") == "X = 3\n"  # nothing from before is reused


def test_a_snapshot_sees_files_created_since_the_tree_was_made(tmp_path):
    (tmp_path / "a.py").write_text("X = 1\n")
    tree = WorkTree(tmp_path)
    assert tree.code_files("a.py") == ["a.py"]
    (tmp_path / "b.py").write_text("Y = 1\n")
    with tree.snapshot():
        assert tree.code_files("a.py") == ["a.py", "b.py"]
        assert [p for p, _ in tree.holding("a.py", ["Y"])] == ["b.py"]


# --- A long-lived Store keeps giving true answers -------------------------------


def repo(tmp_path, source):
    (tmp_path / "app.py").write_text(source, encoding="utf-8")
    age(tmp_path / "app.py")
    return Store(tmp_path)


def test_store_checks_follow_edits_between_calls(tmp_path):
    store = repo(tmp_path, "def f(timeout=30):\n    return timeout\n")
    store.remember("f times out after 30 seconds", ["app.py::f(timeout)"])
    assert [c.status for c in store.verify_all()] == ["verified"]
    (tmp_path / "app.py").write_text("def f(timeout=5):\n    return timeout\n")
    assert [c.status for c in store.verify_all()] == ["changed"]
    assert [c.status for c in store.recall()] == ["changed"]
    (tmp_path / "app.py").unlink()
    assert [c.status for c in store.verify_all()] == ["missing"]
    (tmp_path / "moved.py").write_text("def f(timeout=30):\n    return timeout\n")
    assert [c.status for c in store.verify_all()] == ["moved"]


def test_a_kept_tree_is_not_stale_after_edits(tmp_path):
    store = repo(tmp_path, "def f(timeout=30):\n    return timeout\n")
    memory = store.remember("f times out after 30 seconds", ["app.py::f(timeout)"])
    tree = store.tree()
    assert store.verify(memory, tree).status == "verified"
    (tmp_path / "app.py").write_text("def f(timeout=7):\n    return timeout\n")
    assert store.verify(memory, tree).status == "changed"
    (tmp_path / "app.py").write_text("def f(timeout=30):\n    return timeout\n")
    assert store.verify(memory, tree).status == "verified"


def test_the_move_search_sees_a_file_added_to_a_kept_tree(tmp_path):
    store = repo(tmp_path, "def f(timeout=30):\n    return timeout\n")
    memory = store.remember("f times out after 30 seconds", ["app.py::f(timeout)"])
    (tmp_path / "app.py").unlink()
    tree = store.tree()
    assert store.verify(memory, tree).status == "missing"
    (tmp_path / "new.py").write_text("def f(timeout=30):\n    return timeout\n")
    with tree.snapshot():  # a new run looks at the repository again
        assert store.verify(memory, tree).status == "moved"


# --- The parse caches are bounded by size ----------------------------------------


def test_bounded_cache_limits_total_size():
    from cogni.cache import bounded

    calls = []

    @bounded(max_entries=100, max_chars=1000)
    def length(source, extra=0):
        calls.append(source)
        return len(source) + extra

    for i in range(50):
        length(f"{i:03d}" + "x" * 297)  # 300 characters each
    entries, held = length.cache_info()
    assert held <= 1000 and entries <= 3
    assert length("x" * 5000) == 5000  # too big to keep, still answered
    assert length.cache_info() == (entries, held)
    first = len(calls)
    assert length("049" + "x" * 297) == 300  # the newest is still remembered
    assert len(calls) == first
    assert length("a", extra=2) == length("a", extra=2) == 3  # keyword arguments work


def test_bounded_cache_limits_the_count_and_keeps_none_results():
    from cogni.cache import bounded

    calls = []

    @bounded(max_entries=2, max_chars=10**6)
    def first_word(source):
        calls.append(source)
        return None if source == "bad" else source.split()[0]

    assert [first_word(s) for s in ("bad", "bad", "a b", "c d", "e f")] == [
        None,
        None,
        "a",
        "c",
        "e",
    ]
    assert calls == ["bad", "a b", "c d", "e f"]  # None was remembered; the oldest went
    assert first_word.cache_info()[0] == 2
    first_word.cache_clear()
    assert first_word.cache_info() == (0, 0)


def test_the_real_parsers_use_the_bounded_cache():
    from cogni import cache, evidence

    assert evidence.parse.cache_info()[1] <= cache.MAX_CHARS
    evidence.parse.cache_clear()
    big = "X = 1\n" + "# " + "y" * 3_000_000 + "\n"
    for i in range(10):
        evidence.parse(big + str(i))
    assert evidence.parse.cache_info()[1] <= cache.MAX_CHARS
    assert evidence.parse("def f(a=1):\n    pass\n") is evidence.parse("def f(a=1):\n    pass\n")
    typescript = pytest.importorskip("cogni.typescript")
    assert typescript.parse.cache_info()[1] <= cache.MAX_CHARS


def test_perf_script_builds_a_repository_that_checks_the_same_every_way(tmp_path):
    path = Path(__file__).resolve().parent.parent / "bench" / "perf_check.py"
    spec = importlib.util.spec_from_file_location("perf_check", path)
    perf = importlib.util.module_from_spec(spec)
    sys.modules["perf_check"] = perf
    spec.loader.exec_module(perf)
    store = perf.prepare(tmp_path, files=60, memories=9, git=False)
    results = store.verify_all()
    assert sorted({r.status for r in results}) == ["missing", "moved"]
    legacy = Dict({p: (tmp_path / p).read_text() for p in WorkTree(tmp_path).code_files("x.py")})
    for item in results:
        for anchor, verdict in zip(item.memory.anchors, item.verdicts):
            assert check(anchor, legacy) == verdict
