"""The briefing study (v3) tooling: normalisation, sessions, arms, run folders, grading.

Everything runs on a small synthetic repository (and a few standard-library files); no
clone of a real project and no model.
"""

import hashlib
import json
import os
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

V3 = Path(__file__).resolve().parent.parent / "bench" / "agents" / "v3"
sys.path.insert(0, str(V3))

import calibrate  # noqa: E402
import facts_v3 as fv  # noqa: E402
import grade  # noqa: E402
import make_run_dirs as mrd  # noqa: E402
import make_sessions as ms  # noqa: E402
import render_arms as ra  # noqa: E402
import study_common as sc  # noqa: E402

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]


def git(repo: Path, *args: str) -> None:
    subprocess.run([*GIT, "-C", str(repo), *args], check=True, capture_output=True)


# ----------------------------------------------------------- a small repo ---


def module(i: int, new: bool) -> str:
    """Ten modules. In the new version (modules 0 to 6 only): f_0's default changes (stale
    default), f_1 and f_4 gain a parameter (stale parameter sets), K_A changes for modules
    0 to 4 (stale constant), C.meth's default changes in even modules. Modules 7 to 9 never
    change."""
    changed = new and i < 7
    return f"""\
K{i}A = {11 if changed and i < 5 else 10}
K{i}B = "mode"


def f{i}_0(a, b={100 if changed else 1}, c="x"):
    return a


def f{i}_1(a, b=2, c="y"{", d=None" if changed else ""}):
    return a


def f{i}_2(a, b=3):
    return a


def f{i}_3(a, b=4):
    return a


def f{i}_4(a{", extra" if changed else ""}):
    return a


def f{i}_5(a, b=None):
    return a


class C{i}:
    def meth(self, p, q={6 if changed and i % 2 == 0 else 5}):
        return p
"""


@pytest.fixture(scope="module")
def repo(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("synthetic") / "world"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    (path / "pkg").mkdir()
    (path / "pkg" / "__init__.py").write_text("")
    for i in range(10):
        (path / "pkg" / f"m{i}.py").write_text(module(i, False))
    (path / "pkg" / "filler.py").write_text("def filler():\n    return 0\n")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "old")
    for n in range(3):
        (path / "pkg" / "filler.py").write_text(f"def filler():\n    return {n + 1}\n")
        git(path, "commit", "-q", "-am", f"filler {n}")
    for i in range(10):
        (path / "pkg" / f"m{i}.py").write_text(module(i, True))
    git(path, "commit", "-q", "-am", "new")
    return path


GAP = 4


def generate(repo: Path, out: Path, seed: int = 1, extra: tuple[str, ...] = ()) -> dict:
    args = ["generate", "--repo", str(repo), "--out", str(out), "--seed", str(seed)]
    args += ["--gap", str(GAP), "--sessions-per-repo", "2", *extra]
    ms.main(args)
    return json.loads((out / "tasks.private.json").read_text())


@pytest.fixture(scope="module")
def made(repo, tmp_path_factory):
    out = tmp_path_factory.mktemp("sessions")
    # The synthetic repo is not a development repository, so no --dev-only here.
    return out, generate(repo, out)


# ---------------------------------------------------------- normalisation ---


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("5", "5"),
        ("`5`", "5"),
        ("``5``", "5"),
        (" 5 ", "5"),
        ("5.", "5"),
        ("'utf-8'", "utf-8"),
        ('"utf-8"', "utf-8"),
        ("utf-8", "utf-8"),
        ("`'utf-8'`", "utf-8"),
        ("True", "True"),
        ("true", "True"),
        ("FALSE", "False"),
        ("None", "None"),
        ("none", "None"),
        ("1_000", "1000"),
        ("0x3E8", "1000"),
        ("1e3", "1000"),
        ("1000.0", "1000"),
        (".5", "0.5"),
        ("0.5", "0.5"),
        ("-1", "-1"),
        ("+3", "3"),
        ("''", ""),
        ('""', ""),
        ("}}", "}}"),
        ("{%", "{%"),
        ("' '", " "),
        ("'30'", "30"),  # a quoted number equals the number
        ("null", "null"),  # not None: read as the text "null"
        ("(1, 2)", None),
        ("[1]", None),
        ("timeout=30", None),
        ("about 5", None),
        ("30 seconds", None),
        ("", None),
        ("   ", None),
    ],
)
def test_normalise_scalar(text, want):
    assert sc.normalise_scalar(text) == want


def test_a_bool_is_not_a_number_and_floats_keep_their_fraction():
    assert sc.normalise_scalar("True") != sc.normalise_scalar("1")
    assert sc.normalise_scalar("0.25") == "0.25"
    assert sc.normalise_scalar("1e-05") == "1e-05"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("a, b, c", "a,b,c"),
        ("c, b, a", "a,b,c"),
        ("a,b,c", "a,b,c"),
        ("a b c", "a,b,c"),
        ("[a, b]", "a,b"),
        ("(a, b)", "a,b"),
        ("{a, b}", "a,b"),
        ("`a`, `b`", "a,b"),
        ("'a', 'b'", "a,b"),
        ("*args, **kwargs", "args,kwargs"),
        ("self, a", "a"),
        ("cls, a", "a"),
        ("a, a, b", "a,b"),
        ("a, *, b", "a,b"),
        ("a, /, b", "a,b"),
        ("a;b", "a,b"),
        ("a, b.", "a,b"),
        ("a: int", None),
        ("b=5", None),
        ("a, class", None),
        ("a-b", None),
        ("self", None),
        ("", None),
    ],
)
def test_normalise_names(text, want):
    assert sc.normalise_names(text) == want


def test_only_short_unambiguous_scalars_are_eligible():
    good = [None, True, False, 0, -3, 2.5, "utf-8", "a b", "r", "}}", "{%", "{}"]
    bad = [
        "true",
        "1.0",
        "0x10",
        "null",
        " x",
        "x ",
        "a'b",
        "a\\b",
        "é",
        "x" * 41,
        10**13,
        float("inf"),
    ]
    assert all(sc.eligible_scalar(v) for v in good)
    assert not any(sc.eligible_scalar(v) for v in bad)
    assert not sc.eligible_scalar((1, 2))
    assert not sc.eligible_scalar(b"x")


def test_gold_and_agent_go_through_the_same_function():
    salt = sc.make_salt(1, "S001-Q1")
    gold = sc.gold_hash(salt, "utf-8")
    for text in ("'utf-8'", "`utf-8`", '"utf-8"', "utf-8."):
        assert sc.check_answer("default", text, salt, gold) == "correct"
    assert sc.check_answer("default", "'latin-1'", salt, gold) == "wrong"
    assert sc.check_answer("default", "unsure", salt, gold) == "unsure"
    assert sc.check_answer("default", "`UNSURE`", salt, gold) == "unsure"
    assert sc.check_answer("default", "a sentence here", salt, gold) == "no_answer"
    other = sc.gold_hash(sc.make_salt(1, "S001-Q2"), "utf-8")
    assert other != gold  # salted: the same answer hashes differently per question


def test_parameter_name_sets_compare_as_sets():
    salt = sc.make_salt(1, "S001-Q2")
    gold = sc.gold_hash(salt, sc.canon_names(["name", "sources", "kwargs"]))
    for text in ("name, sources, kwargs", "kwargs, name, sources", "`name`, `sources`, `kwargs`"):
        assert sc.check_answer("params", text, salt, gold) == "correct"
    assert sc.check_answer("params", "name, sources", salt, gold) == "wrong"
    assert sc.check_answer("params", "name, sources, attrs", salt, gold) == "wrong"
    assert sc.check_answer("params", "name: str, sources", salt, gold) == "no_answer"


def test_answer_lines():
    text = "\n".join(
        [
            "Some reasoning with ANSWER 1: not at line start",
            "answer 1: lower case is ignored",
            "ANSWER 1: first",
            "  ANSWER 2: `x`",
            "> ANSWER 3: quoted",
            "**ANSWER 4:** 5",
            "ANSWER 5:",
            "ANSWER 1: last one wins",
            "ANSWER 6: UNSURE",
        ]
    )
    found = sc.parse_answers(text)
    assert found == {1: "last one wins", 2: "`x`", 3: "quoted", 4: "5", 5: "", 6: "UNSURE"}
    assert sc.parse_answers("") == {}
    assert sc.parse_answers("ANSWER: 5") == {}


# ----------------------------------------------------- the two derivations ---


class FakeSnap:
    def __init__(self, files: dict[str, str]):
        self.texts = files
        self.blobs: dict[str, str] = {}

    def read(self, path: str) -> str | None:
        return self.texts.get(path)

    def python_files(self) -> list[str]:
        return sorted(self.texts)


def both(source: str):
    snap = FakeSnap({"m.py": source})
    out = {}
    for key, fact in fv.derive_tree(snap).items():
        out[key] = (fact.answer, fv.derive_text(snap, *key[:1], "m.py", *key[2:], fact.start))
    return out


def test_tree_and_text_agree_on_awkward_signatures():
    source = """\
import os
K = 5
LOCAL: int = -2
S = "a # b"
T = 3  # a comment with "quotes"

def plain(a, b=1, *args, c="x, y", d=(1, 2), **kw):
    return a

async def coro(self, x: "list[int]" = None, *, flag: bool = True) -> None:
    pass

def wrapped(
    a,
    b=2,  # trailing comment, with a comma
    c='it\\'s',
    /,
    d=-1.5,
):
    return a

def continued(a, b=1, \\
              c=2):
    return a

class C:
    def method(self, p, q: dict[str, int] = {}, r=None):
        return p
"""
    got = both(source)
    assert got[("params", "m.py", "plain", "")][0] == "a,args,b,c,d,kw"
    assert (
        got[("default", "m.py", "plain", "c")][0] == "x, y"
        or ("default", "m.py", "plain", "c") not in got
    )
    assert got[("default", "m.py", "plain", "b")] == ("1", "1")
    assert got[("params", "m.py", "coro", "")] == ("flag,x", "flag,x")
    assert got[("default", "m.py", "coro", "flag")] == ("True", "True")
    assert got[("params", "m.py", "wrapped", "")] == ("a,b,c,d", "a,b,c,d")
    assert got[("default", "m.py", "wrapped", "d")] == ("-1.5", "-1.5")
    assert got[("params", "m.py", "continued", "")] == ("a,b,c", "a,b,c")
    assert got[("params", "m.py", "C.method", "")] == ("p,q,r", "p,q,r")
    assert got[("default", "m.py", "C.method", "r")] == ("None", "None")
    assert ("default", "m.py", "C.method", "q") not in got  # a dict is not a scalar
    assert got[("constant", "m.py", "", "K")] == ("5", "5")
    assert got[("constant", "m.py", "", "LOCAL")] == ("-2", "-2")
    assert got[("constant", "m.py", "", "S")] == ("a # b", "a # b")
    assert all(tree == text for tree, text in got.values() if text is not None)


def test_a_constant_bound_twice_or_not_literal_is_not_a_fact():
    source = "A = 1\nB = 2\nB = 3\nif x:\n    C = 4\nC = 5\nD = [1]\nE = 'e'\n__version__ = '1'\n"
    snap = FakeSnap({"m.py": source})
    names = {k[3] for k in fv.derive_tree(snap) if k[0] == "constant"}
    assert names == {"A", "E"}


def test_redefined_and_nested_functions_are_ignored():
    source = (
        "def f(a):\n    pass\n\ndef f(a, b):\n    pass\n\n"
        "def outer(a):\n    def inner(x, y=1):\n        pass\n    return inner\n\n"
        "class K:\n    class Inner:\n        def m(self, z):\n            pass\n"
        "    @property\n    def p(self):\n        return 1\n\n"
        "    @p.setter\n    def p(self, v):\n        pass\n"
    )
    snap = FakeSnap({"m.py": source})
    quals = {k[2] for k in fv.derive_tree(snap) if k[0] == "params"}
    assert quals == {"outer"}  # f twice, inner nested, K.Inner.m too deep, p twice


def test_text_reader_agrees_with_the_tree_on_the_standard_library():
    stdlib = Path(sysconfig.get_paths()["stdlib"])
    files = {}
    for pattern in ("*.py", "json/*.py", "logging/*.py", "email/*.py"):
        for path in sorted(stdlib.glob(pattern))[:80]:
            files[str(path.relative_to(stdlib))] = path.read_text(errors="replace")
    if len(files) < 20:
        pytest.skip("no standard library sources")
    snap = FakeSnap(files)
    facts = fv.derive_tree(snap)
    assert len(facts) > 1000
    differ = unread = 0
    for fact in facts.values():
        text = fv.derive_text(snap, fact.family, fact.path, fact.qual, fact.name, fact.start)
        differ += text is not None and text != fact.answer
        unread += text is None
    assert differ == 0
    assert unread / len(facts) < 0.01  # the text reader cannot read PEP 695 generics, say


def test_disagreement_between_the_derivations_drops_the_fact(repo, monkeypatch):
    old_sha, new_sha = ms.history_of(repo, None)[-1 - GAP], ms.history_of(repo, None)[-1]
    old, new = ms.mt.Snapshot(repo, old_sha), ms.mt.Snapshot(repo, new_sha)
    moves = ms.mt.follow_moves(old, new, {})
    pool, stats = fv.build_pool(old, new, moves)
    assert stats["constant: dropped, tree and text derivations disagree"] == 0
    real = fv.derive_text

    def wrong_for_k0(snap, family, path, qual, name, start):
        out = real(snap, family, path, qual, name, start)
        return "999" if (family, path, name) == ("constant", "pkg/m0.py", "K0A") else out

    monkeypatch.setattr(fv, "derive_text", wrong_for_k0)
    pool2, stats2 = fv.build_pool(old, new, moves)
    assert stats2["constant: dropped, tree and text derivations disagree"] == 1
    assert len(pool2) == len(pool) - 1


def test_pool_has_real_stale_and_true_facts(repo):
    old_sha, new_sha = ms.history_of(repo, None)[-1 - GAP], ms.history_of(repo, None)[-1]
    old, new = ms.mt.Snapshot(repo, old_sha), ms.mt.Snapshot(repo, new_sha)
    pool, _ = fv.build_pool(old, new, ms.mt.follow_moves(old, new, {}))
    by_key = {c.old.key: c for c in pool}
    assert by_key[("default", "pkg/m0.py", "f0_0", "b")].stale
    assert by_key[("default", "pkg/m0.py", "f0_0", "b")].old.answer == "1"
    assert by_key[("default", "pkg/m0.py", "f0_0", "b")].new.answer == "100"
    assert by_key[("params", "pkg/m0.py", "f0_1", "")].stale
    assert by_key[("params", "pkg/m0.py", "f0_1", "")].new.answer == "a,b,c,d"
    assert by_key[("constant", "pkg/m0.py", "", "K0A")].stale
    assert not by_key[("constant", "pkg/m5.py", "", "K5A")].stale
    assert by_key[("constant", "pkg/m5.py", "", "K5A")].file_changed  # the file changed anyway
    assert not by_key[("constant", "pkg/m8.py", "", "K8A")].file_changed
    assert not by_key[("params", "pkg/m8.py", "f8_1", "")].stale


# ----------------------------------------------------------------- sessions ---


def test_a_session_has_16_notes_and_6_questions_3_and_3(made):
    _, data = made
    assert data["version"] == 3 and len(data["sessions"]) == 2
    for s in data["sessions"]:
        assert len(s["notes"]) == 16 and len(s["questions"]) == 6
        assert sum(q["stale_target"] for q in s["questions"]) == 3
        by_note = {n["note_id"]: n for n in s["notes"]}
        assert len(by_note) == 16
        subjects = [
            (n["cited_file"], n["subject"]["qual"] or n["subject"]["name"]) for n in s["notes"]
        ]
        assert len(set(subjects)) == 16  # one note per function or constant
        targets = [by_note[q["note_id"]] for q in s["questions"]]
        assert len({n["note_id"] for n in targets}) == 6
        assert all(q["stale_target"] == by_note[q["note_id"]]["stale"] for q in s["questions"])
        assert sum(n["stale"] for n in s["notes"]) >= 3
        assert sum(sc.FAMILIES.count(f) and c for f, c in s["family_counts"].items()) == 16
        for key in ("session_id", "repo", "old_sha", "new_sha", "gap", "family_counts"):
            assert key in s
        for n in s["notes"]:
            assert set(n) >= {"note_id", "family", "text", "cited_file", "cited_lines", "stale"}
            assert len(n["cited_lines"]) == 2
        for q in s["questions"]:
            assert set(q) >= {
                "qid",
                "note_id",
                "text",
                "answer_format",
                "stale_target",
                "family",
                "gold_sha256",
            }
            assert len(q["gold_sha256"]) == 64
    first = data["sessions"][0]
    assert first["gap"] == GAP
    assert first["old_sha"] != first["new_sha"]


def test_targets_are_disjoint_across_sessions_of_one_repo(made):
    _, data = made
    seen = set()
    for s in data["sessions"]:
        by_note = {n["note_id"]: n for n in s["notes"]}
        keys = {
            (
                by_note[q["note_id"]]["cited_file"],
                by_note[q["note_id"]]["subject"]["qual"],
                by_note[q["note_id"]]["subject"]["name"],
            )
            for q in s["questions"]
        }
        assert not keys & seen
        seen |= keys


def test_true_targets_mix_changed_and_unchanged_files(made):
    _, data = made
    for s in data["sessions"]:
        by_note = {n["note_id"]: n for n in s["notes"]}
        true = [by_note[q["note_id"]] for q in s["questions"] if not q["stale_target"]]
        assert sum(n["file_changed"] for n in true) == 2
        assert all(not n["stale"] for n in true)


def gold_of(repo: Path, session: dict, note: dict) -> str:
    """What the code says at the new commit for a note, recomputed from git."""
    new = ms.mt.Snapshot(repo, session["new_sha"])
    sub = note["subject"]
    got = fv.derive_text(
        new, note["family"], sub["path_new"], sub["qual"], sub["name"], sub["start_new"]
    )
    assert got is not None
    return got


def test_the_private_file_holds_only_hashes_of_answers(made, repo):
    out, data = made
    text = (out / "tasks.private.json").read_text()
    oracle = json.loads((out / "oracle.private.json").read_text())
    for s in data["sessions"]:
        by_note = {n["note_id"]: n for n in s["notes"]}
        for q in s["questions"]:
            gold = gold_of(repo, s, by_note[q["note_id"]])
            assert q["gold_sha256"] == hashlib.sha256(f"{q['salt']}:{gold}".encode()).hexdigest()
        # the oracle file has a current value for every stale note, and only for them
        stale = {n["note_id"] for n in s["notes"] if n["stale"]}
        assert set(oracle["now"][s["session_id"]]) == stale
    assert "gold" not in text.replace("gold_sha256", "")


def test_self_check_reproduces_every_note_and_gold_hash(made, repo, capsys):
    out, _ = made
    result = ms.check(
        ms.argparse.Namespace(tasks=str(out / "tasks.private.json"), repo=[str(repo)])
    )
    assert result["problems"] == [] and result["values_rechecked"] > 40


def test_self_check_fails_when_a_hash_is_wrong(made, repo, tmp_path):
    out, data = made
    data = json.loads(json.dumps(data))
    data["sessions"][0]["questions"][0]["gold_sha256"] = "0" * 64
    path = tmp_path / "tasks.private.json"
    path.write_text(json.dumps(data))
    with pytest.raises(SystemExit):
        ms.check(ms.argparse.Namespace(tasks=str(path), repo=[str(repo)]))


def test_same_seed_gives_byte_identical_files_and_another_seed_does_not(repo, made, tmp_path):
    out, _ = made
    again = tmp_path / "again"
    generate(repo, again)
    for name in ("tasks.private.json", "oracle.private.json"):
        assert (out / name).read_bytes() == (again / name).read_bytes()
    other = tmp_path / "other"
    generate(repo, other, seed=2)
    assert (out / "tasks.private.json").read_bytes() != (other / "tasks.private.json").read_bytes()


def test_development_repositories_need_the_flag_and_nothing_else_may_use_it(repo, tmp_path):
    dev = tmp_path / "click"
    dev.mkdir()
    with pytest.raises(SystemExit, match="dev-only"):
        ms.main(["generate", "--repo", str(dev), "--out", str(tmp_path / "o")])
    with pytest.raises(SystemExit, match="dev-only"):
        ms.main(["generate", "--repo", str(repo), "--out", str(tmp_path / "o"), "--dev-only"])


def test_a_session_that_cannot_be_filled_is_not_made(repo, tmp_path):
    out = tmp_path / "o"
    ms.main(
        [
            "generate",
            "--repo",
            str(repo),
            "--out",
            str(out),
            "--gap",
            str(GAP),
            "--sessions-per-repo",
            "40",
        ]
    )
    data = json.loads((out / "tasks.private.json").read_text())
    assert 2 <= len(data["sessions"]) < 40
    assert data["meta"]["stats"]["world"]["stopped: pool too small for another session"] == 1


def test_candidates_cogni_cannot_store_are_skipped_and_counted(repo, tmp_path, monkeypatch):
    real = ms.Prober.storable

    def refuse_m0(self, text, citation):
        return False if "pkg/m0.py" in citation else real(self, text, citation)

    monkeypatch.setattr(ms.Prober, "storable", refuse_m0)
    out = tmp_path / "o"
    ms.main(
        [
            "generate",
            "--repo",
            str(repo),
            "--out",
            str(out),
            "--gap",
            str(GAP),
            "--sessions-per-repo",
            "1",
        ]
    )
    data = json.loads((out / "tasks.private.json").read_text())
    assert all(n["cited_file"] != "pkg/m0.py" for n in data["sessions"][0]["notes"])
    refused = data["meta"]["stats"]["world"][
        "skipped, Cogni cannot store the note at the old commit"
    ]
    assert refused > 0


# --------------------------------------------------------------------- arms ---


@pytest.fixture(scope="module")
def rendered(made, repo, tmp_path_factory):
    out, data = made
    tasks = sc.load_tasks(out / "tasks.private.json")
    oracle = sc.load_json(out / "oracle.private.json")
    prompts, status = ra.render_all(tasks, oracle, 8, list(sc.ARMS), {"world": repo})
    return tasks, oracle, prompts, status


def test_every_arm_has_a_prompt_for_every_session(rendered):
    tasks, _, prompts, _ = rendered
    assert set(prompts) == set(sc.ARMS)
    for arm in sc.ARMS:
        assert set(prompts[arm]) == {s["session_id"] for s in tasks["sessions"]}


def test_arms_differ_only_in_the_notes_block(rendered):
    tasks, _, prompts, _ = rendered
    sid = tasks["sessions"][0]["session_id"]
    none = prompts["none"][sid]
    assert "NOTES FROM AN EARLIER SESSION" not in none
    assert "8 tool calls IN TOTAL" in none and "<<REPO_ROOT>>" in none
    frame = none.split("QUESTIONS", 1)
    for arm in ("plain", "verify", "filehash", "cogni", "oracle"):
        text = prompts[arm][sid]
        head, rest = text.split("NOTES FROM AN EARLIER SESSION", 1)
        assert head == frame[0]
        assert "QUESTIONS" + rest.split("QUESTIONS", 1)[1] == "QUESTIONS" + frame[1]
    plain, verify = prompts["plain"][sid], prompts["verify"][sid]
    squash = " ".join
    assert ra.VERIFY_SENTENCE in squash(verify.split())
    assert ra.VERIFY_SENTENCE not in squash(plain.split())
    assert ra.without_sentence(verify, ra.VERIFY_SENTENCE) == plain.split()


def test_plain_notes_carry_text_and_cited_lines_but_no_label(rendered):
    tasks, _, prompts, _ = rendered
    s = tasks["sessions"][0]
    text = prompts["plain"][s["session_id"]]
    for n in s["notes"]:
        a, b = n["cited_lines"]
        assert f"[{n['note_id']}]\n  {n['text']}\n  evidence: {n['cited_file']}:" in text
    assert "VERIFIED" not in text and "OUTDATED" not in text and "CHANGED" not in text


def test_filehash_labels_follow_the_file_not_the_fact(rendered, repo):
    tasks, _, prompts, _ = rendered
    s = tasks["sessions"][0]
    text = prompts["filehash"][s["session_id"]]
    old = ms.mt.Snapshot(repo, s["old_sha"])
    new = ms.mt.Snapshot(repo, s["new_sha"])
    for n in s["notes"]:
        differs = old.blobs[n["cited_file"]] != new.blobs.get(n["cited_file"])
        assert n["file_changed"] == differs
        label = ra.FILEHASH_LABELS[differs]
        assert f"[{n['note_id']}] {label}" in text
    # a still-true note in a changed file is labelled CHANGED: the false alarm H4 measures
    assert any(n["file_changed"] and not n["stale"] for n in s["notes"])


def test_oracle_label_and_value_are_perfect(rendered):
    tasks, oracle, prompts, _ = rendered
    for s in tasks["sessions"]:
        text = prompts["oracle"][s["session_id"]]
        for n in s["notes"]:
            if n["stale"]:
                value = oracle["now"][s["session_id"]][n["note_id"]]
                assert f"[{n['note_id']}] OUTDATED" in text
                assert ra.ORACLE_VALUE.format(value=value) in text
            else:
                assert f"[{n['note_id']}] VERIFIED" in text
        assert text.count("the correct value in this snapshot") == sum(
            n["stale"] for n in s["notes"]
        )


def test_cogni_arm_is_real_cogni_output_with_fixed_ids(rendered):
    tasks, _, prompts, status = rendered
    s = tasks["sessions"][0]
    text = prompts["cogni"][s["session_id"]]
    for n in s["notes"]:
        assert f"[{n['note_id']}] " in text
    stale_flagged = [
        n
        for n in s["notes"]
        if n["stale"] and status[s["session_id"]][n["note_id"]] in ("changed", "missing")
    ]
    assert stale_flagged  # Cogni sees at least some of these changes
    assert "OUTDATED: the cited code changed" in text
    assert "when it was written" in text or "no longer found" in text
    import re

    assert not re.search(r"\[[0-9a-f]{8}\]", text)  # no random Cogni id left


def test_no_private_data_reaches_a_prompt_outside_the_oracle_arm(rendered):
    tasks, oracle, prompts, _ = rendered
    for arm, by_session in prompts.items():
        for s in tasks["sessions"]:
            text = by_session[s["session_id"]]
            for q in s["questions"]:
                assert q["gold_sha256"] not in text and q["salt"] not in text
            low = text.lower()
            for word in ("oracle", "filehash", "stale_target", "sha256"):
                assert word not in low
            if arm != "oracle":
                assert "the correct value in this snapshot" not in text
            if arm in ("none", "plain", "verify", "filehash"):
                assert "VERIFIED" not in text and "OUTDATED" not in text


def test_the_audit_catches_a_leak(rendered):
    tasks, _, prompts, _ = rendered
    sid = tasks["sessions"][0]["session_id"]
    bad = {arm: dict(by) for arm, by in prompts.items()}
    bad["plain"][sid] = bad["plain"][sid] + "\nthe correct value in this snapshot is: 5\n"
    bad["none"][sid] = bad["none"][sid].replace("QUESTIONS", "oracle QUESTIONS")
    blocks = {a: {s: "" for s in p} for a, p in bad.items()}
    problems = ra.audit(bad, blocks, tasks)
    assert any("oracle value outside" in p for p in problems)
    assert any("'oracle'" in p for p in problems)


def test_rendering_twice_gives_identical_prompts(rendered, made, repo):
    tasks, oracle, prompts, status = rendered
    again, status2 = ra.render_all(tasks, oracle, 8, list(sc.ARMS), {"world": repo})
    assert again == prompts and status2 == status


def test_the_budget_is_the_only_difference_between_budgets(rendered, made, repo):
    tasks, oracle, prompts, _ = rendered
    other, _ = ra.render_all(tasks, oracle, 12, ["none", "plain"], {"world": repo})
    sid = tasks["sessions"][0]["session_id"]
    assert (
        prompts["plain"][sid]
        .replace("8 tool calls", "12 tool calls")
        .replace("used all 8", "used all 12")
        == other["plain"][sid]
    )


# ----------------------------------------------------------------- run dirs ---


@pytest.fixture(scope="module")
def runs(rendered, made, repo, tmp_path_factory):
    tasks, oracle, prompts, _ = rendered
    out = tmp_path_factory.mktemp("render")
    for arm, by in prompts.items():
        for sid, text in by.items():
            path = out / "arms" / arm / f"{sid}.prompt.txt"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    sc.dump_json({"version": 3, "budget": 8, "arms": sorted(prompts)}, out / "render.json")
    root = tmp_path_factory.mktemp("study")
    report = mrd.build(tasks, out, root, list(sc.ARMS), None, {"world": repo})
    return tasks, root, report, out


def test_run_folders_hold_the_repo_without_git_and_a_prompt(runs):
    tasks, root, report, _ = runs
    run_map = sc.load_json(root / "private" / "run_map.json")["runs"]
    assert len(run_map) == len(tasks["sessions"]) * 6 == report["runs_created"]
    for run_id, info in run_map.items():
        run = root / "runs" / run_id
        assert (run / "repo" / "pkg" / "m0.py").is_file()
        assert not (run / "repo" / ".git").exists() and not (run / "repo" / ".cogni").exists()
        prompt = (run / "prompt.txt").read_text()
        assert str(run / "repo") in prompt and "<<REPO_ROOT>>" not in prompt
        assert sorted(p.name for p in run.iterdir()) == ["prompt.txt", "repo"]
        assert info["arm"] not in run_id and len(run_id) == 12
        assert info["budget"] == 8


def test_run_ids_are_random_and_the_map_is_outside_the_runs(runs, repo, tmp_path):
    tasks, root, _, out = runs
    run_map = sc.load_json(root / "private" / "run_map.json")["runs"]
    ids = list(run_map)
    assert len(set(ids)) == len(ids)
    mrd.build(tasks, out, tmp_path / "again", list(sc.ARMS), None, {"world": repo})
    again = sc.load_json(tmp_path / "again" / "private" / "run_map.json")["runs"]
    assert not set(again) & set(ids)  # fresh randomness each time
    assert all(len(i) == 12 and set(i) <= set("0123456789abcdef") for i in ids)
    seeded = tmp_path / "seeded"
    mrd.build(tasks, out, seeded, ["none"], None, {"world": repo}, id_seed=7)
    mrd.build(tasks, out, tmp_path / "seeded2", ["none"], None, {"world": repo}, id_seed=7)
    assert set(sc.load_json(seeded / "private" / "run_map.json")["runs"]) == set(
        sc.load_json(tmp_path / "seeded2" / "private" / "run_map.json")["runs"]
    )
    names = [p.name for p in (root / "runs").iterdir()]
    assert sorted(names) == sorted(ids)
    arms = " ".join(sc.ARMS)
    for p in (root / "runs").rglob("*"):
        assert not any(a in p.name for a in arms.split() if a != "none")
    assert not (root / "runs" / "run_map.json").exists()


def test_files_are_hard_linked_and_read_only(runs):
    tasks, root, _, _ = runs
    run_map = sc.load_json(root / "private" / "run_map.json")["runs"]
    first, second = list(run_map)[:2]
    a = root / "runs" / first / "repo" / "pkg" / "m1.py"
    b = root / "runs" / second / "repo" / "pkg" / "m1.py"
    assert os.path.samestat(a.stat(), b.stat())
    assert a.stat().st_nlink >= len(run_map)
    assert not os.access(a, os.W_OK) or getattr(os, "geteuid", lambda: 1)() == 0


def test_a_second_batch_needs_append_and_never_reuses_an_id(runs, repo):
    tasks, root, _, out = runs
    with pytest.raises(SystemExit, match="append"):
        mrd.build(tasks, out, root, ["none"], None, {"world": repo})
    before = set(sc.load_json(root / "private" / "run_map.json")["runs"])
    mrd.build(tasks, out, root, ["none"], None, {"world": repo}, append=True)
    after = set(sc.load_json(root / "private" / "run_map.json")["runs"])
    assert len(after) == len(before) + len(tasks["sessions"]) and before < after


def test_copy_mode_makes_independent_files(runs, repo, tmp_path):
    tasks, _, _, out = runs
    report = mrd.build(tasks, out, tmp_path / "s", ["none"], None, {"world": repo}, copy=True)
    run_map = sc.load_json(tmp_path / "s" / "private" / "run_map.json")["runs"]
    run = next(iter(run_map))
    assert (tmp_path / "s" / "runs" / run / "repo" / "pkg" / "m1.py").stat().st_nlink == 1
    assert report["runs_created"] == len(tasks["sessions"])


# ------------------------------------------------------------------- grading ---


def result_for(run_id: str, info: dict, session: dict, answers: dict[int, str], **extra) -> dict:
    text = "I looked at the code.\n" + "\n".join(f"ANSWER {n}: {a}" for n, a in answers.items())
    return {
        "run_id": run_id,
        "session_id": info["session_id"],
        "arm": info["arm"],
        "answers": {},
        "tool_calls": extra.get("tool_calls", 5),
        "tokens": extra.get("tokens", 1000),
        "final_text": text,
    }


def true_answers(session: dict, repo: Path) -> dict[int, str]:
    new = ms.mt.Snapshot(repo, session["new_sha"])
    out = {}
    by_note = {n["note_id"]: n for n in session["notes"]}
    for q in session["questions"]:
        n = by_note[q["note_id"]]
        sub = n["subject"]
        out[int(q["qid"].rsplit("-Q", 1)[1])] = fv.derive_text(
            new, n["family"], sub["path_new"], sub["qual"], sub["name"], sub["start_new"]
        )
    return out


def test_grading_end_to_end(runs, repo, tmp_path):
    tasks, root, _, _ = runs
    run_map = sc.load_json(root / "private" / "run_map.json")["runs"]
    results = tmp_path / "results"
    results.mkdir()
    sessions = {s["session_id"]: s for s in tasks["sessions"]}
    perfect = next(r for r, i in run_map.items() if i["arm"] == "oracle")
    sloppy = next(r for r, i in run_map.items() if i["arm"] == "none")
    info = run_map[perfect]
    s = sessions[info["session_id"]]
    answers = true_answers(s, repo)
    (results / f"{perfect}.json").write_text(json.dumps(result_for(perfect, info, s, answers)))
    # the other run: question 1 wrong, 2 unsure, 3 missing, 4 not a value, rest right; over budget
    info2 = run_map[sloppy]
    s2 = sessions[info2["session_id"]]
    right = true_answers(s2, repo)
    mixed = dict(right)
    mixed[1] = "zzz_not_it"
    mixed[2] = "UNSURE"
    del mixed[3]
    mixed[4] = "two or three of them"
    (results / f"{sloppy}.json").write_text(
        json.dumps(result_for(sloppy, info2, s2, mixed, tool_calls=11, tokens=None))
    )
    rows, summary = grade.grade_all(tasks, run_map, results)
    assert summary["runs_graded"] == 2 and len(summary["runs_missing"]) == len(run_map) - 2
    good = [r for r in rows if r["run_id"] == perfect]
    assert len(good) == 6 and all(r["correct"] for r in good)
    assert {r["arm"] for r in good} == {"oracle"} and not any(r["over_budget"] for r in good)
    bad = {r["qid"].rsplit("-Q", 1)[1]: r for r in rows if r["run_id"] == sloppy}
    assert [bad[str(n)]["verdict"] for n in range(1, 7)] == [
        "wrong",
        "unsure",
        "no_answer",
        "no_answer",
        "correct",
        "correct",
    ]
    assert bad["2"]["unsure"] and not bad["2"]["correct"]
    assert all(
        r["over_budget"] and r["tokens"] is None and r["tool_calls"] == 11 for r in bad.values()
    )
    for r in rows:
        assert set(r) >= {
            "session_id",
            "qid",
            "arm",
            "correct",
            "unsure",
            "stale_target",
            "family",
            "tool_calls",
            "tokens",
            "over_budget",
        }
    stale = {q["qid"]: q["stale_target"] for q in s2["questions"]}
    assert all(r["stale_target"] == stale[r["qid"]] for r in bad.values())


def test_grading_uses_answers_only_when_there_is_no_final_text(runs):
    tasks, _, _, _ = runs
    s = tasks["sessions"][0]
    result = {
        "run_id": "x",
        "arm": "none",
        "final_text": "",
        "answers": {s["questions"][0]["qid"]: "abc"},
    }
    assert grade.answers_of(result) == {1: "abc"}
    result["final_text"] = "no answer lines here"
    assert grade.answers_of(result) == {}


def test_a_result_that_contradicts_the_run_map_is_refused(runs, tmp_path):
    tasks, root, _, _ = runs
    run_map = sc.load_json(root / "private" / "run_map.json")["runs"]
    run_id, info = next(iter(run_map.items()))
    (tmp_path / f"{run_id}.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "session_id": info["session_id"],
                "arm": "cogni" if info["arm"] != "cogni" else "none",
            }
        )
    )
    with pytest.raises(SystemExit, match="arm"):
        grade.grade_all(tasks, run_map, tmp_path)


# ---------------------------------------------------------------- calibration ---


def rows(arm: str, budget: int, right: int, total: int) -> list[dict]:
    return [
        {"arm": arm, "budget": budget, "correct": i < right, "stale_target": i % 2 == 0}
        for i in range(total)
    ]


def closed(right_stale: int, total_stale: int) -> list[dict]:
    """Closed-book rows (arm none, budget 0): only the stale-target ones decide."""
    stale = [
        {"arm": "none", "budget": 0, "correct": i < right_stale, "stale_target": True}
        for i in range(total_stale)
    ]
    true = [{"arm": "none", "budget": 0, "correct": True, "stale_target": False}] * 5
    return stale + true


OLD_GRID = (6, 8, 10, 12)


def test_calibration_picks_the_smallest_budget_that_qualifies():
    data = (
        rows("none", 6, 1, 20)
        + rows("oracle", 6, 17, 20)  # none 0.05: too low
        + rows("none", 8, 6, 20)
        + rows("oracle", 8, 17, 20)  # oracle 0.85: too low
        + rows("none", 10, 8, 20)
        + rows("oracle", 10, 19, 20)  # qualifies
        + rows("none", 12, 9, 20)
        + rows("oracle", 12, 20, 20)  # also qualifies, but larger
        + closed(2, 20)
    )
    result = calibrate.choose(data, OLD_GRID)
    assert result["T"] == 10 and result["void"] is False
    assert [r["qualifies"] for r in result["table"]] == [False, False, True, True]


def test_calibration_bounds_are_inclusive_and_plain_cogni_rows_are_ignored():
    data = rows("none", 6, 3, 20) + rows("oracle", 6, 18, 20)  # 0.15 and 0.90 exactly
    data += rows("plain", 6, 0, 20) + rows("cogni", 6, 20, 20) + closed(0, 10)
    assert calibrate.choose(data)["T"] == 6
    high = rows("none", 6, 12, 20) + rows("oracle", 6, 20, 20) + closed(0, 10)  # 0.60 ok
    assert calibrate.choose(high)["T"] == 6
    toohigh = rows("none", 6, 13, 20) + rows("oracle", 6, 20, 20) + closed(0, 10)
    assert calibrate.choose(toohigh)["T"] is None


def test_calibration_with_no_qualifying_budget_exits_nonzero(tmp_path):
    graded = tmp_path / "g.jsonl"
    data = rows("none", 6, 0, 10) + rows("oracle", 6, 10, 10) + closed(0, 10)
    graded.write_text("".join(json.dumps(r) + "\n" for r in data))
    assert calibrate.main([str(graded), "--out", str(tmp_path / "t.json")]) == 3
    assert json.loads((tmp_path / "t.json").read_text())["T"] is None


def test_the_default_grid_was_widened_after_the_first_calibration():
    assert calibrate.BUDGETS == (2, 3, 4, 6, 8)
    assert "widened after the first calibration" in (calibrate.__doc__ or "")
    data = rows("none", 2, 6, 20) + rows("oracle", 2, 19, 20) + closed(1, 10)
    assert calibrate.choose(data)["T"] == 2


def test_closed_book_accuracy_on_stale_targets_above_035_voids_the_design(tmp_path, capsys):
    good = rows("none", 4, 6, 20) + rows("oracle", 4, 20, 20)
    ok = calibrate.choose(good + closed(7, 20))  # 0.35 exactly: allowed
    assert ok["T"] == 4 and ok["void"] is False
    assert ok["closed_book"]["stale_accuracy"] == pytest.approx(0.35)
    bad = calibrate.choose(good + closed(8, 20))  # 0.40
    assert bad["T"] is None and bad["void"] is True
    assert "closed-book accuracy" in bad["void_reason"] and "void" in bad["void_reason"]
    # the true-target rows of the control do not count towards the limit
    assert calibrate.choose(good + closed(7, 20))["closed_book"]["stale_questions"] == 20
    graded = tmp_path / "g.jsonl"
    graded.write_text("".join(json.dumps(r) + "\n" for r in good + closed(8, 20)))
    assert calibrate.main([str(graded), "--out", str(tmp_path / "t.json")]) == 3
    assert "DESIGN VOID" in capsys.readouterr().err


def test_no_closed_book_rows_means_no_qualifying_budget():
    good = rows("none", 4, 6, 20) + rows("oracle", 4, 20, 20)
    result = calibrate.choose(good)
    assert result["T"] is None and result["void"] is True
    assert "not run" in result["void_reason"]
    # a closed-book row is arm none at budget 0 and never counts as a budget in the grid
    assert [r["T"] for r in result["table"]] == list(calibrate.BUDGETS)


# ------------------------------------------------- closed-book control (v3.1) ---


def test_budget_zero_is_a_closed_book_prompt_without_tools_or_a_folder(rendered, repo):
    tasks, oracle, prompts, _ = rendered
    closed_prompts, _ = ra.render_all(tasks, oracle, 0, ["none"], {"world": repo})
    sid = tasks["sessions"][0]["session_id"]
    text = closed_prompts["none"][sid]
    assert "You have no tools" in text and "Read tool" not in text
    assert ra.REPO_PLACEHOLDER not in text and "root directory" not in text
    assert "tool calls" not in text and "NOTES FROM" not in text
    # same questions and answer lines as the arm with tools
    questions = lambda t: t[t.index("QUESTIONS") :]  # noqa: E731
    assert questions(text) == questions(prompts["none"][sid])
    # the notes arms and a closed-book run of them do not exist
    with pytest.raises(SystemExit, match="only defined for the arm none"):
        ra.render_all(tasks, oracle, 0, ["none", "plain"], {"world": repo})
    with pytest.raises(SystemExit, match="only defined for the arm none"):
        ra.build_prompt(tasks["sessions"][0], "plain", "", 0)


def test_the_audit_flags_a_placeholder_in_a_closed_book_prompt(rendered):
    tasks, _, prompts, _ = rendered
    sid = tasks["sessions"][0]["session_id"]
    none = {"none": {sid: prompts["none"][sid]}}
    blocks = {"none": {sid: ""}}
    assert ra.audit(none, blocks, tasks, budget=0)  # a tool prompt has the placeholder
    assert not ra.audit(none, blocks, tasks, budget=8)


def test_closed_book_run_folders_hold_only_a_prompt(rendered, repo, tmp_path):
    tasks, oracle, _, _ = rendered
    closed_prompts, _ = ra.render_all(tasks, oracle, 0, ["none"], {"world": repo})
    out = tmp_path / "render"
    for sid, text in closed_prompts["none"].items():
        path = out / "arms" / "none" / f"{sid}.prompt.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    sc.dump_json({"version": 3, "budget": 0, "arms": ["none"]}, out / "render.json")
    root = tmp_path / "study"
    report = mrd.build(tasks, out, root, ["none"], None, {"world": repo})
    assert report["runs_created"] == len(tasks["sessions"]) and report["exports"] == {}
    run_map = sc.load_json(root / "private" / "run_map.json")["runs"]
    for run_id, info in run_map.items():
        assert info["budget"] == 0 and info["repo_dir"] is None and info["arm"] == "none"
        assert sorted(p.name for p in (root / "runs" / run_id).iterdir()) == ["prompt.txt"]
    assert not (root / "exports").exists() or not list((root / "exports").iterdir())
    with pytest.raises(SystemExit, match="only for the arm none"):
        mrd.build(tasks, out, tmp_path / "other", ["none", "plain"], None, {"world": repo})


def test_closed_book_runs_grade_like_any_other_with_budget_zero(rendered, repo, tmp_path):
    tasks, oracle, _, _ = rendered
    s = tasks["sessions"][0]
    result = {"arm": "none", "tool_calls": 0, "final_text": "ANSWER 1: UNSURE\n"}
    graded = grade.grade_run(s, result, 0)
    assert all(r["budget"] == 0 and not r["over_budget"] and r["unsure"] for r in graded[:1])
    again = grade.grade_run(s, {**result, "tool_calls": 2}, 0)
    assert all(r["over_budget"] for r in again)  # a tool call in a closed-book run


# -------------------------------------- post-cutoff stale targets (v3.1) ---

CUTOFF = "2026-07-01"


def dated_commit(repo: Path, message: str, date: str) -> None:
    env = {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
    subprocess.run(
        [*GIT, "-C", str(repo), "commit", "-q", "-am", message],
        check=True,
        capture_output=True,
        env=env,
    )


@pytest.fixture(scope="module")
def dated_repo(tmp_path_factory) -> Path:
    """Six first-parent commits with known committer dates.

    c0 2026-01-10 old; c1 2026-02-01 filler; c2 2026-03-05 modules 0-2 change (before the
    cutoff); c3 2026-08-02 filler; c4 2026-08-10 modules 3-6 change and K1A goes to 12 (after
    the cutoff); c5 2026-09-01 K1A goes back to 11 and pkg/m3.py is renamed to pkg/n3.py."""
    path = tmp_path_factory.mktemp("dated") / "world"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    (path / "pkg").mkdir()
    (path / "pkg" / "__init__.py").write_text("")
    for i in range(10):
        (path / "pkg" / f"m{i}.py").write_text(module(i, False))
    (path / "pkg" / "filler.py").write_text("def filler():\n    return 0\n")
    git(path, "add", "-A")
    dated_commit(path, "c0", "2026-01-10T12:00:00+00:00")
    (path / "pkg" / "filler.py").write_text("def filler():\n    return 1\n")
    dated_commit(path, "c1", "2026-02-01T12:00:00+00:00")
    for i in range(3):
        (path / "pkg" / f"m{i}.py").write_text(module(i, True))
    dated_commit(path, "c2", "2026-03-05T12:00:00+00:00")
    (path / "pkg" / "filler.py").write_text("def filler():\n    return 2\n")
    dated_commit(path, "c3", "2026-08-02T12:00:00+00:00")
    for i in range(3, 7):
        (path / "pkg" / f"m{i}.py").write_text(module(i, True))
    m1 = (path / "pkg" / "m1.py").read_text()
    (path / "pkg" / "m1.py").write_text(m1.replace("K1A = 11", "K1A = 12"))
    dated_commit(path, "c4", "2026-08-10T12:00:00+00:00")
    (path / "pkg" / "m1.py").write_text(m1)  # back to 11
    git(path, "mv", "pkg/m3.py", "pkg/n3.py")
    dated_commit(path, "c5", "2026-09-01T12:00:00+00:00")
    return path


def sha_at(repo: Path, back: int) -> str:
    history = ms.history_of(repo, None)
    return history[-1 - back]


def test_the_last_transition_of_a_fact_is_found_from_git(dated_repo):
    pool, stats, info = ms.repo_pool(dated_repo, None, 5, CUTOFF)
    by_key = {c.old.key: c for c in pool}
    c2, c4, c5 = sha_at(dated_repo, 3), sha_at(dated_repo, 1), sha_at(dated_repo, 0)
    # changed once, before the cutoff
    k0 = by_key[("constant", "pkg/m0.py", "", "K0A")]
    assert (k0.changed_commit, k0.changed_date) == (c2, "2026-03-05T12:00:00+00:00")
    # changed once, after the cutoff
    f4 = by_key[("params", "pkg/m4.py", "f4_1", "")]
    assert (f4.changed_commit, f4.changed_date) == (c4, "2026-08-10T12:00:00+00:00")
    # 10 -> 11 (c2), 11 -> 12 (c4), 12 -> 11 (c5): judged by the last transition, c5
    k1 = by_key[("constant", "pkg/m1.py", "", "K1A")]
    assert k1.stale and k1.new.answer == "11"
    assert (k1.changed_commit, k1.changed_date) == (c5, "2026-09-01T12:00:00+00:00")
    # a later pure rename of the file does not move the transition
    f3 = by_key[("params", "pkg/m3.py", "f3_1", "")]
    assert f3.new.path == "pkg/n3.py" and f3.changed_commit == c4
    # facts that did not change have no transition
    assert not by_key[("constant", "pkg/m8.py", "", "K8A")].stale
    assert by_key[("constant", "pkg/m8.py", "", "K8A")].changed_commit is None
    assert stats["params: stale, history not traceable"] == 0
    assert all(c.changed_ts is not None for c in pool if c.stale)
    assert info["old_sha"] == sha_at(dated_repo, 5)


def test_without_a_date_nothing_is_looked_up(dated_repo):
    pool, stats, _ = ms.repo_pool(dated_repo, None, 5)
    assert all(c.changed_commit is None for c in pool)
    assert not any("last transition" in k for k in stats)


def test_a_path_that_cannot_be_followed_is_not_guessed():
    touched = {
        "c1": {"a.py": "a.py"},
        "c2": {"b.py": None},  # created here: no history before
        "c3": {"b.py": "b.py"},
    }
    order = ["c1", "c2", "c3"]
    assert ms.tr.lineage(order, touched, "b.py", "b.py") is None
    assert ms.tr.lineage(order, touched, "a.py", "a.py") == [("c1", "a.py")]
    moved = {"c1": {"n.py": "m.py"}, "c2": {"n.py": "n.py"}}
    assert ms.tr.lineage(["c1", "c2"], moved, "n.py", "m.py") == [("c2", "n.py"), ("c1", "n.py")]
    assert ms.tr.lineage(["c1", "c2"], moved, "n.py", "other.py") is None


def test_a_malformed_date_is_refused(dated_repo, tmp_path):
    with pytest.raises(SystemExit, match="YYYY-MM-DD"):
        ms.main(
            ["generate", "--repo", str(dated_repo), "--out", str(tmp_path), "--changed-after", "x"]
        )
    assert ms.tr.cutoff_timestamp("1970-01-02") == 86400


def generate_dated(repo: Path, out: Path, after: str | None = CUTOFF, seed: int = 1) -> dict:
    extra = () if after is None else ("--changed-after", after)
    return generate_with(repo, out, seed, extra)


def generate_with(repo: Path, out: Path, seed: int, extra: tuple[str, ...]) -> dict:
    args = ["generate", "--repo", str(repo), "--out", str(out), "--seed", str(seed), "--gap", "5"]
    ms.main([*args, "--sessions-per-repo", "2", *extra])
    return json.loads((out / "tasks.private.json").read_text())


def test_every_stale_target_changed_after_the_cutoff(dated_repo, tmp_path):
    data = generate_dated(dated_repo, tmp_path / "o")
    assert data["meta"]["changed_after"] == CUTOFF and len(data["sessions"]) == 2
    cutoff = ms.tr.cutoff_timestamp(CUTOFF)
    stale_targets = 0
    for s in data["sessions"]:
        targets = {q["note_id"] for q in s["questions"] if q["stale_target"]}
        for n in s["notes"]:
            if not n["stale"]:
                assert "changed_commit" not in n or n["changed_commit"] is None
                continue
            assert n["changed_commit"] and n["changed_date"]  # recorded for every stale note
            if n["note_id"] in targets:
                stale_targets += 1
                stamp = ms.mt.git(dated_repo, "show", "-s", "--format=%ct", n["changed_commit"])
                assert int(stamp) >= cutoff and n["changed_date"] >= "2026-07-01"
    assert stale_targets == 6
    # the unfiltered generator picks pre-cutoff stale targets too (the filter has an effect)
    plain = generate_dated(dated_repo, tmp_path / "plain", after=None)
    assert "changed_after" in plain["meta"] and plain["meta"]["changed_after"] is None
    assert all("changed_commit" not in n for s in plain["sessions"] for n in s["notes"])


def test_the_date_filter_is_deterministic_and_checked(dated_repo, tmp_path, capsys):
    a = generate_dated(dated_repo, tmp_path / "a")
    generate_dated(dated_repo, tmp_path / "b")
    for name in ("tasks.private.json", "oracle.private.json"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()
    result = ms.check(
        ms.argparse.Namespace(
            tasks=str(tmp_path / "a" / "tasks.private.json"), repo=[str(dated_repo)]
        )
    )
    assert result["problems"] == []
    # a stale target moved to a date before the cutoff is caught by `check`
    bad = json.loads(json.dumps(a))
    s = bad["sessions"][0]
    target = next(q["note_id"] for q in s["questions"] if q["stale_target"])
    note = next(n for n in s["notes"] if n["note_id"] == target)
    note["changed_commit"] = sha_at(dated_repo, 3)  # c2, March
    note["changed_date"] = "2026-03-05T12:00:00+00:00"
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(bad))
    with pytest.raises(SystemExit):
        ms.check(ms.argparse.Namespace(tasks=str(path), repo=[str(dated_repo)]))
    assert "stale target changed before 2026-07-01" in capsys.readouterr().out


def test_a_cutoff_after_every_change_leaves_no_session(dated_repo, tmp_path):
    data = generate_dated(dated_repo, tmp_path / "late", after="2027-01-01")
    assert data["sessions"] == []


def test_census_counts_the_stale_targets_that_survive_the_date(dated_repo, tmp_path, capsys):
    out = tmp_path / "census.json"
    args = ["census", "--repo", str(dated_repo), "--gap", "5", "50", "--out", str(out)]
    ms.main([*args, "--changed-after", CUTOFF])
    table = capsys.readouterr().out
    assert "stale after cutoff (subjects)" in table and "gap too big (6 commits)" in table
    rows = json.loads(out.read_text())
    row = next(r for r in rows if r["gap"] == 5)
    assert next(r for r in rows if r["gap"] == 50)["too_big"] is True
    before = sum(row[f]["stale"] for f in sc.FAMILIES)
    after = sum(row[f]["stale_post_cutoff"] for f in sc.FAMILIES)
    assert 0 < after < before
    assert row["changed_after"] == CUTOFF and row["full_sessions_possible"] >= 1
    ms.main([*args, "--changed-after", "2027-01-01"])
    capsys.readouterr()
    late = next(r for r in json.loads(out.read_text()) if r["gap"] == 5)
    assert late["full_sessions_possible"] == 0
    assert sum(late[f]["stale_post_cutoff"] for f in sc.FAMILIES) == 0
    ms.main(["census", "--repo", str(dated_repo), "--gap", "5", "--out", str(out)])
    assert "stale_post_cutoff" not in json.loads(out.read_text())[0]["default"]
