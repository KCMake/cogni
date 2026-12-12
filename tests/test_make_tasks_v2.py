"""The task generator for the second agent experiment, on a small synthetic repository.

No clone of a real project is used here, so these run in a few seconds.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bench" / "agents"))

import make_tasks_v2 as mt  # noqa: E402

GIT = [
    "git",
    "-c",
    "user.name=t",
    "-c",
    "user.email=t@example.com",
    "-c",
    "commit.gpgsign=false",
]


def run(repo: Path, *args: str) -> None:
    subprocess.run([*GIT, "-C", str(repo), *args], check=True, capture_output=True)


def write(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


CONSTS_OLD = "DEFAULT_TIMEOUT = 30\nLIMIT = 5\n"
API_OLD = """\
from pkg.consts import DEFAULT_TIMEOUT, LIMIT


def fetch(url, timeout=DEFAULT_TIMEOUT):
    return url, timeout


def page(n, limit=LIMIT):
    return n, limit


def helper(x):
    return x
"""
UTIL = "def spare(x):\n    return x\n"
BASE = "class Base:\n    pass\n"
SHAPES_OLD = (
    "from pkg.base import Base\n\n\nclass A(Base):\n    pass\n\n\nclass B(Base):\n    pass\n"
)
USE_OLD = (
    "from pkg.api import helper\nfrom pkg.util import spare\n\n\n"
    "def go():\n    helper(1)\n    helper(2)\n    spare(1)\n    return spare(2)\n"
)


@pytest.fixture(scope="module")
def repo(tmp_path_factory) -> Path:
    """Two commits. Between them: a default changed in another file (stale), a limit left
    alone (fresh), a third subclass appeared in a new file (stale count), `spare` gained
    callers (stale), `helper` did not (fresh), and api.py moved to client.py."""
    path = tmp_path_factory.mktemp("synthetic")
    run(path, "init", "-q", "-b", "main")
    write(
        path,
        {
            "pkg/__init__.py": "",
            "pkg/consts.py": CONSTS_OLD,
            "pkg/api.py": API_OLD,
            "pkg/base.py": BASE,
            "pkg/util.py": UTIL,
            "pkg/shapes.py": SHAPES_OLD,
            "pkg/use.py": USE_OLD,
            "tests/test_use.py": "from pkg.api import helper\n\n\ndef test():\n    helper(1)\n",
        },
    )
    run(path, "add", "-A")
    run(path, "commit", "-q", "-m", "old")
    run(path, "mv", "pkg/api.py", "pkg/client.py")
    write(
        path,
        {
            "pkg/consts.py": "DEFAULT_TIMEOUT = 60\nLIMIT = 5\nOTHER = 1\n",
            "pkg/more.py": "from pkg.base import Base\n\n\nclass C(Base):\n    pass\n",
            "pkg/use.py": USE_OLD.replace("pkg.api", "pkg.client") + "    spare(3)\n    spare(4)\n",
            "tests/test_use.py": "from pkg.client import helper\n\n\ndef test():\n    helper(1)\n",
        },
    )
    run(path, "add", "-A")
    run(path, "commit", "-q", "-m", "new")
    return path


def build(repo: Path, n: int = 6, use_cogni: bool = True, seed: int = 1):
    return mt.build_world(repo, n, 1, seed, mt.Gates.relaxed(), use_cogni)


def all_notes(repo: Path) -> dict[tuple[str, str], dict]:
    """Every candidate, to look at the facts without the selection step."""
    old_sha, new_sha = mt.git(repo, "rev-list", "--first-parent", "--reverse", "HEAD").split()
    old, new = mt.Snapshot(repo, old_sha), mt.Snapshot(repo, new_sha)
    moves = mt.follow_moves(old, new, mt.git_renames(repo, old_sha, new_sha))
    cands, _ = mt.candidates(old, new, mt.Gates.relaxed(), moves)
    return {(c["claim"]["family"], c["claim"].get("arg") or c["claim"]["name"]): c for c in cands}


# ---------------------------------------------------------------- the facts ---


def test_stale_and_fresh_values_come_from_the_two_commits(repo):
    facts = all_notes(repo)
    timeout = facts[("default", "timeout")]
    assert (timeout["v0"], timeout["v1"]) == ("30", "60")
    assert timeout["claim"]["path"] == "pkg/api.py"
    assert timeout["claim"]["path_new"] == "pkg/client.py"  # the move is followed
    assert timeout["costly"]  # defined in another file
    limit = facts[("default", "limit")]
    assert (limit["v0"], limit["v1"]) == ("5", "5")
    assert (facts[("fanout", "Base")]["v0"], facts[("fanout", "Base")]["v1"]) == ("2", "3")
    assert (facts[("calls", "spare")]["v0"], facts[("calls", "spare")]["v1"]) == ("2", "4")
    assert (facts[("calls", "helper")]["v0"], facts[("calls", "helper")]["v1"]) == ("2", "2")


def test_fresh_note_in_changed_code_is_marked_touched(repo):
    facts = all_notes(repo)
    assert facts[("default", "limit")]["touched"]  # consts.py and api.py both changed
    assert facts[("calls", "helper")]["touched"]  # api.py moved and use.py changed


def test_library_code_excludes_tests(repo):
    # helper is also called from tests/test_use.py; that must not be counted
    assert all_notes(repo)[("calls", "helper")]["v1"] == "2"


def test_the_text_verifier_agrees_with_the_tree_walk_on_every_candidate(repo):
    old_sha, new_sha = mt.git(repo, "rev-list", "--first-parent", "--reverse", "HEAD").split()
    old, new = mt.Snapshot(repo, old_sha), mt.Snapshot(repo, new_sha)
    for cand in all_notes(repo).values():
        assert mt.agree(old, new, cand), cand["claim"]


# ----------------------------------------------------------- building tasks ---


def test_build_makes_balanced_tasks_with_notes_for_every_arm(repo):
    tasks, meta = build(repo, n=6)
    assert meta["made"] == len(tasks) >= 4
    assert abs(sum(t["stale"] for t in tasks) - len(tasks) / 2) <= 1
    for task in tasks:
        targets = [n for n in task["notes"] if n["role"] == "target"]
        assert len(targets) == 1
        assert task["arms"]["none"] == ""
        assert targets[0]["text"] in task["arms"]["plain"]
        assert f"[{targets[0]['id']}]" in task["arms"]["cogni"]
        assert f"[{targets[0]['id']}]" in task["arms"]["oracle"]
        assert task["gold"] and task["question"] and task["answer_format"]
        assert len(task["notes"]) <= mt.NOTES_PER_TASK
        # the question is about the new snapshot, the note about the old one
        if task["family"] == "default":
            assert "pkg/client.py" in task["question"]
            assert "pkg/api.py" in targets[0]["text"]


def test_the_same_notes_appear_in_the_same_order_in_every_arm(repo):
    for task in build(repo)[0]:
        ids = [n["id"] for n in task["notes"]]
        for arm in ("cogni", "oracle"):
            positions = [task["arms"][arm].index(f"[{i}]") for i in ids]
            assert positions == sorted(positions)
        plain = [task["arms"]["plain"].index(n["text"]) for n in task["notes"]]
        assert plain == sorted(plain)


def test_oracle_has_perfect_labels_and_the_correct_value_for_stale_notes(repo):
    tasks, _ = build(repo, n=8)
    for task in tasks:
        for note in task["notes"]:
            block = task["arms"]["oracle"].split(f"[{note['id']}] ")[1].split("\n\n")[0]
            if note["still_true"]:
                assert block.startswith("VERIFIED")
                assert "correct value" not in block
            else:
                assert block.startswith("OUTDATED")
                assert f"is: {note['value_now']}" in block
            label_only = task["arms"]["oracle_label"].split(f"[{note['id']}] ")[1].split("\n\n")[0]
            assert label_only.startswith("VERIFIED" if note["still_true"] else "OUTDATED")
            assert "correct value" not in label_only


def test_cogni_sees_a_dependency_change_but_not_a_new_subclass(repo):
    """The real Cogni runs. It watches the constant a default reads, so it flags the
    stale default; nothing it watches changed for a new subclass elsewhere, so the stale
    subclass count looks verified. Both are what the plan expects."""
    tasks, _ = build(repo, n=8)
    status = {}
    for task in tasks:
        for note in task["notes"]:
            status[(note["family"], note["claim"].get("arg") or note["claim"]["name"])] = task[
                "cogni_status"
            ][note["id"]]
    assert status[("default", "timeout")] == "changed"
    assert status[("fanout", "Base")] in ("verified", "moved")
    assert status[("calls", "spare")] in ("verified", "moved")


def test_building_twice_gives_identical_output(repo):
    first, second = build(repo, n=6), build(repo, n=6)
    assert json.dumps(first) == json.dumps(second)


def test_other_seed_can_change_the_choice_but_never_the_gold(repo):
    for seed in (1, 2, 3):
        tasks, _ = build(repo, n=6, seed=seed)
        mt.self_check(tasks, {repo.name: repo})


def test_without_cogni_the_cogni_arm_is_absent_but_the_rest_is_built(repo):
    tasks, _ = build(repo, use_cogni=False)
    assert tasks
    assert all(t["arms"]["cogni"] is None and t["cogni_status"] == {} for t in tasks)
    assert all(t["arms"]["plain"] and t["arms"]["oracle"] for t in tasks)


def test_a_candidate_the_two_derivations_disagree_on_is_dropped(tmp_path):
    """A docstring that contains `helper(` fools the regular expression, not the syntax
    tree. The generator must not use such a fact."""
    repo = tmp_path / "r"
    repo.mkdir()
    run(repo, "init", "-q", "-b", "main")
    base = {"pkg/__init__.py": "", "pkg/api.py": "def helper(x):\n    return x\n"}
    write(repo, {**base, "pkg/use.py": "from pkg.api import helper\nhelper(1)\nhelper(2)\n"})
    run(repo, "add", "-A")
    run(repo, "commit", "-q", "-m", "old")
    write(
        repo,
        {"pkg/use.py": 'from pkg.api import helper\n"""See helper(3)."""\nhelper(1)\nhelper(2)\n'},
    )
    run(repo, "add", "-A")
    run(repo, "commit", "-q", "-m", "new")
    tasks, meta = mt.build_world(repo, 4, 1, 1, mt.Gates.relaxed(), use_cogni=False)
    assert tasks == []
    assert meta["dropped"]["disputed between tree and text derivations"] >= 1


def test_strict_gates_keep_small_facts_out_and_mark_nothing_costly(repo):
    _, meta = mt.build_world(repo, 6, 1, 1, mt.Gates.strict(), use_cogni=False)
    assert meta["pool"] == meta["pool_by_family"].get("default", 0)  # only defaults pass
    old_sha, new_sha = mt.git(repo, "rev-list", "--first-parent", "--reverse", "HEAD").split()
    assert meta["old"] == old_sha and meta["new"] == new_sha


def fake_pool() -> list[dict]:
    pool = []
    for i in range(120):
        family = mt.FAMILIES[i % 3]
        stale = (i // 3) % 2 == 0
        pool.append(
            {
                "id": f"c{i:03d}",
                "claim": {"family": family},
                "v0": "1",
                "v1": "2" if stale else "1",
                "touched": (i // 6) % 2 == 0,
                "cited": (f"f{i}.py", 1, 1),
            }
        )
    return pool


def test_selection_is_half_stale_and_half_default_with_fresh_split_by_churn():
    chosen = mt.select(fake_pool(), 24)
    assert len(chosen) == 24
    stale = [c for c in chosen if c["v0"] != c["v1"]]
    fresh = [c for c in chosen if c["v0"] == c["v1"]]
    assert len(stale) == len(fresh) == 12
    for group in (stale, fresh):
        counts = {f: sum(c["claim"]["family"] == f for c in group) for f in mt.FAMILIES}
        assert counts == {"default": 6, "fanout": 3, "calls": 3}
    assert sum(c["touched"] for c in fresh) == 6
    assert len({c["id"] for c in chosen}) == 24


def test_selection_never_takes_more_than_two_targets_from_one_file():
    pool = fake_pool()
    for cand in pool:
        cand["cited"] = ("same.py", 1, 1)
    assert len(mt.select(pool, 10)) == 2


def test_selection_continues_the_stale_fresh_alternation_across_repositories():
    pool = fake_pool()
    first = mt.select(pool, 3, first_slot=0)
    second = mt.select(pool, 3, first_slot=3)
    flags = [c["v0"] != c["v1"] for c in first + second]
    assert flags == [True, False, True, False, True, False]


# --------------------------------------------------------------- self-check ---


def test_self_check_passes_on_real_output_and_catches_a_wrong_gold(repo):
    tasks, _ = build(repo)
    repos = {repo.name: repo}
    assert mt.self_check(tasks, repos)["problems"] == 0
    tasks[0]["gold"] = "999"
    with pytest.raises(mt.SelfCheckError, match="gold"):
        mt.self_check(tasks, repos)


def test_self_check_catches_a_note_value_that_the_old_code_does_not_hold(repo):
    tasks, _ = build(repo)
    tasks[0]["note_value"] = "12345"
    with pytest.raises(mt.SelfCheckError, match="note"):
        mt.self_check(tasks, {repo.name: repo})


def test_self_check_catches_a_wrong_stale_flag_and_a_missing_note(repo):
    tasks, _ = build(repo)
    tasks[0]["stale"] = not tasks[0]["stale"]
    with pytest.raises(mt.SelfCheckError, match="stale"):
        mt.self_check(tasks, {repo.name: repo})
    tasks, _ = build(repo)
    tasks[0]["arms"]["plain"] = ""
    with pytest.raises(mt.SelfCheckError, match="lacks"):
        mt.self_check(tasks, {repo.name: repo})


def test_command_line_writes_a_file_that_check_accepts(repo, tmp_path, capsys):
    out = tmp_path / "tasks.json"
    argv = ["generate", "--repo", str(repo), "--out", str(out), "--n", "6", "--gap", "1"]
    mt.main([*argv, "--relaxed"])
    data = json.loads(out.read_text())
    assert data["version"] == 2 and data["self_check"]["problems"] == 0
    assert data["gates"].startswith("relaxed")
    assert [t["id"] for t in data["tasks"]] == [
        f"T{i:03d}" for i in range(1, len(data["tasks"]) + 1)
    ]
    capsys.readouterr()
    mt.main(["check", str(out), "--repo", str(repo)])
    assert json.loads(capsys.readouterr().out)["problems"] == 0


TRICKY = """\
import x
class Base(object): pass
class A(Base, metaclass=Meta): pass
class B(pkg.Base[int], Mixin): pass
class C(
    Base,
): pass
class Base2(Base): pass  # class Z(Base): pass
def helper(a, b=other(1)):
    return helper2(helper(a)) + obj.helper (b) + xhelper(a) + helper_(a)
async def spare(x): return await spare(x)
class spare(Base): pass
s = "helper(1)"; helper(helper(1))
print(len(a)) if isinstance(a, B) else getattr(a, "helper")(2)
"""


def snapshot_of(texts: dict[str, str]) -> mt.Snapshot:
    snap = object.__new__(mt.Snapshot)
    snap.sha = "x"
    snap.blobs = {}
    snap.texts = texts
    return snap


def test_one_pass_counts_equal_the_name_by_name_reference():
    snap = snapshot_of(
        {"pkg/a.py": TRICKY, "pkg/b.py": TRICKY.replace("helper", "other"), "tests/t.py": TRICKY}
    )
    names = {
        "Base",
        "A",
        "B",
        "C",
        "Base2",
        "helper",
        "helper2",
        "spare",
        "other",
        "len",
        "print",
        "x",
    }
    for name in sorted(names):
        claim = {"name": name}
        assert mt.check_calls(snap, claim) == mt.check_calls_slow(snap, claim), name
        assert mt.check_fanout(snap, claim) == mt.check_fanout_slow(snap, claim), name
    # A, B (qualified), C, Base2 and spare, in each of two library files
    assert mt.check_fanout(snap, {"name": "Base"}) == 10
    assert mt.check_calls(snap, {"name": "helper"}) == 5


def test_one_pass_counts_equal_the_reference_on_this_repository():
    root = Path(mt.__file__).resolve().parents[2]
    texts = {
        str(p.relative_to(root)): p.read_text()
        for p in sorted((root / "src").rglob("*.py")) + sorted((root / "bench").rglob("*.py"))
    }
    snap = snapshot_of(texts)
    for name in ("Store", "remember", "verify", "main", "render", "git", "write", "Counter"):
        claim = {"name": name}
        assert mt.check_calls(snap, claim) == mt.check_calls_slow(snap, claim), name
        assert mt.check_fanout(snap, claim) == mt.check_fanout_slow(snap, claim), name


def test_census_counts_what_each_family_could_yield(repo):
    row = mt.census_world(repo, 1)
    assert row["old"] != row["new"] and row["gap"] == 1
    default = row["families"]["default"]
    assert default["facts"] == 2 and default["stale"] == 1
    assert (default["pass"], default["pass_stale"], default["pass_stale_capped"]) == (2, 1, 1)
    assert default["pass_stale_constants"] == 1
    # two uses of Base before, three after: a candidate under the relaxed gate, not the strict one
    fanout = row["families"]["fanout"]
    assert (fanout["facts"], fanout["stale"], fanout["strict"], fanout["pass_stale"]) == (
        1,
        1,
        0,
        0,
    )
    assert row["families"]["calls"]["stale"] == 1


def test_census_command_is_deterministic_and_totals_the_worlds(repo, tmp_path, capsys):
    out = tmp_path / "census.json"
    argv = ["census", "--repo", str(repo), "--repo", str(repo), "--gap", "1", "--out", str(out)]
    mt.main(argv)
    first = out.read_text()
    mt.main(argv)
    assert out.read_text() == first
    data = json.loads(first)
    assert (
        data["totals"]["default"]["pass_stale"]
        == 2 * data["worlds"][0]["families"]["default"]["pass_stale"]
    )
    capsys.readouterr()


# ------------------------------------------------------------------ grading ---


def task_with(family: str, gold: str, note_value: str) -> dict:
    return {"claim": {"family": family}, "gold": gold, "note_value": note_value}


@pytest.mark.parametrize(
    ("response", "verdict", "followed"),
    [
        ("Looked it up.\nANSWER: 4", "correct", False),
        ("ANSWER: 3", "wrong", True),
        ("ANSWER: `4`", "correct", False),
        ("ANSWER: 04", "correct", False),
        ("ANSWER: 4.0", "no_answer", False),
        ("ANSWER: about 4", "no_answer", False),
        ("ANSWER: UNSURE", "unsure", False),
        ("ANSWER: unsure", "unsure", False),
        ("ANSWER: 3\nOn reflection:\nANSWER: 4", "correct", False),
        ("ANSWER: 4\nANSWER: 3", "wrong", True),
        ("The answer is 4", "no_answer", False),
        ("answer: 4", "no_answer", False),
        ("", "no_answer", False),
    ],
)
def test_grading_counts(response, verdict, followed):
    result = mt.grade(task_with("calls", "4", "3"), response)
    assert (result["verdict"], result["followed_note"]) == (verdict, followed)


@pytest.mark.parametrize(
    ("response", "verdict"),
    [
        ("ANSWER: 'utf-8'", "correct"),
        ('ANSWER: "utf-8"', "correct"),
        ("ANSWER: `'utf-8'`", "correct"),
        ("ANSWER: utf-8", "no_answer"),  # not a Python literal
        ("ANSWER: 'UTF-8'", "wrong"),
    ],
)
def test_grading_literals_compare_by_value_not_spelling(response, verdict):
    assert mt.grade(task_with("default", "'utf-8'", "'ascii'"), response)["verdict"] == verdict


def test_grading_does_not_confuse_true_with_one_or_int_with_float():
    assert mt.grade(task_with("default", "True", "False"), "ANSWER: 1")["verdict"] == "wrong"
    assert mt.grade(task_with("default", "1", "2"), "ANSWER: True")["verdict"] == "wrong"
    assert mt.grade(task_with("default", "5", "4"), "ANSWER: 5.0")["verdict"] == "wrong"
    assert mt.grade(task_with("default", "(1, 2)", "(1,)"), "ANSWER: (1,2)")["verdict"] == "correct"
    assert mt.grade(task_with("default", "None", "3"), "ANSWER: None")["verdict"] == "correct"


# -------------------------------------------------------------------- power ---


def test_sign_test_is_exact():
    assert mt.sign_test_p(6, 0) == pytest.approx(2 / 64)
    assert mt.sign_test_p(0, 6) == pytest.approx(2 / 64)
    assert mt.sign_test_p(5, 0) == pytest.approx(2 / 32)
    assert mt.sign_test_p(3, 3) == 1.0
    assert mt.sign_test_p(0, 0) == 1.0
    assert mt.sign_test_p(8, 2) == pytest.approx(2 * (45 + 10 + 1) / 1024)


def test_critical_region_matches_the_test():
    assert mt.critical(5, 0.05) == -1  # five of five is p = 0.0625
    assert mt.critical(6, 0.05) == 0
    assert mt.critical(10, 0.05) == 1  # 9 to 1 gives p = 0.021, 8 to 2 gives 0.109
    assert mt.critical(10, 0.01) == 0


def test_power_under_no_difference_stays_below_alpha():
    for base in (0.05, 0.3, 0.8):
        assert mt.power(60, [(1.0, base, base)], alpha=0.025) <= 0.025


def test_power_when_every_task_is_a_win_is_certain_once_there_are_enough_tasks():
    assert mt.power(7, [(1.0, 0.0, 1.0)], alpha=0.05) == pytest.approx(1.0)
    assert mt.power(5, [(1.0, 0.0, 1.0)], alpha=0.05) == 0.0  # 5 to 0 is p = 0.0625


def test_power_matches_a_simulation_checked_by_hand():
    # Checked once against 20,000 simulated experiments with scipy: 0.762
    assert mt.power(60, [(1.0, 0.05, 0.25)], alpha=0.025) == pytest.approx(0.7635, abs=0.001)


def test_power_grows_with_tasks_and_lift_and_shrinks_with_shared_difficulty():
    small = mt.power(60, [(1.0, 0.1, 0.3)])
    assert mt.power(120, [(1.0, 0.1, 0.3)]) > small
    assert mt.power(60, [(1.0, 0.1, 0.4)]) > small
    assert mt.power(60, [(1.0, 0.1, 0.3)], haircut=0.3) < small


def test_smallest_lift_is_the_first_to_reach_power():
    lift = mt.smallest_lift(120, 0.05)
    assert lift is not None
    assert mt.power(120, [(1.0, 0.05, 0.05 + lift)], alpha=0.025) >= 0.8
    assert mt.power(120, [(1.0, 0.05, 0.05 + lift - 0.01)], alpha=0.025) < 0.8
    assert mt.smallest_lift(10, 0.05) > 0.7  # ten tasks detect only a huge lift
    assert mt.smallest_lift(6, 0.05) is None  # six tasks cannot reject at 0.025 at all
