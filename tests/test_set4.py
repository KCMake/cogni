"""Set 4 tooling: the seeded draw (bench/set4/draw_set4.py) and the pre-registration tables."""

import hashlib
import random
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SET4 = ROOT / "bench" / "set4"
sys.path.insert(0, str(SET4))

import draw_set4 as cr  # noqa: E402

DOC = ROOT / "bench" / "PREREGISTRATION-v6-set4.md"


def doc_text(candidates: dict[str, list[str]], excluded: list[str]) -> str:
    out = ["intro", "<!-- candidates:start -->", "| lang | repository | note |", "|---|---|---|"]
    for lang, names in candidates.items():
        out += [f"| {lang} | {n} | a note |" for n in names]
    out += [
        "<!-- candidates:end -->",
        "text",
        "<!-- excluded:start -->",
        "| x | repository | why |",
    ]
    out += [f"| x | {n} | used before |" for n in excluded]
    out += ["<!-- excluded:end -->", "tail"]
    return "\n".join(out) + "\n"


def synthetic(per_lang: int = 8) -> dict[str, list[str]]:
    return {lang: [f"owner{i}/{lang}lib{i}" for i in range(per_lang)] for lang in cr.LANGS}


FEW = {lang: 3 for lang in cr.LANGS}


# ------------------------------------------------------------------ the draw ---


def test_key_is_the_documented_sha256():
    expected = hashlib.sha256(b"1:set4:py:psf/black").hexdigest()
    assert cr._key(1, "py", "psf/black") == expected
    # pinned: the key must not change between Python versions or releases of this script
    assert expected == "bdc2369f324e7477fc29d1a6075dd8948c14de07fb0100e404b4e7a7b470b586"
    assert cr._key(1, "py", "PSF/Black") == expected  # case does not matter
    assert cr._key(2, "py", "psf/black") != expected
    assert cr._key(1, "ts", "psf/black") != expected


def test_draw_is_deterministic_and_independent_of_input_order():
    cands = synthetic()
    a = cr.draw(cands, 20261213)
    shuffled = {lang: random.Random(7).sample(names, len(names)) for lang, names in cands.items()}
    b = cr.draw(shuffled, 20261213)
    assert a == b
    assert cr.draw(cands, 20261213) == a


def test_different_seeds_give_different_orders():
    cands = synthetic(12)
    orders = {tuple(cr.draw(cands, s)["languages"]["py"]["drawn"]) for s in range(8)}
    assert len(orders) > 1


def test_drawn_and_reserves_partition_the_candidates():
    cands = synthetic(9)
    res = cr.draw(cands, 5)
    for lang in cr.LANGS:
        entry = res["languages"][lang]
        assert len(entry["drawn"]) == cr.DRAWN[lang]
        assert sorted(entry["drawn"] + entry["reserve"]) == sorted(cands[lang])
        keys = [entry["keys"][n] for n in entry["drawn"] + entry["reserve"]]
        assert keys == sorted(keys)  # ascending by key, drawn first, reserves in order


def test_draw_needs_enough_candidates():
    cands = synthetic(4)
    with pytest.raises(ValueError):
        cr.draw(cands, 1)


def test_repos_file_lists_roles_in_order():
    res = cr.draw(synthetic(7), 3)
    lines = cr.repos_file(res).splitlines()
    py = [line for line in lines if line.startswith("py ")]
    assert [line.split()[2] for line in py] == ["drawn"] * 5 + ["reserve1", "reserve2"]
    assert py[0].split()[1] == res["languages"]["py"]["drawn"][0]
    assert len(lines) == 4 * 7


# ------------------------------------------------------------ the validation ---


def test_validate_accepts_clean_tables():
    assert cr.validate(synthetic(), [("other/thing", "x")], minimum=FEW) == []


def test_validate_rejects_an_excluded_candidate_by_full_name_in_any_case():
    cands = synthetic()
    problems = cr.validate(cands, [("OWNER1/PYLIB1", "dev")], minimum=FEW)
    assert any("excluded repository" in p and "owner1/pylib1" in p for p in problems)


def test_validate_rejects_a_bare_name_match_under_another_owner():
    cands = synthetic()
    problems = cr.validate(cands, [("someone/pylib2", "was moved")], minimum=FEW)
    assert any("bare name" in p for p in problems)


def test_validate_rejects_wildcard_owner_bare_name():
    cands = synthetic()
    problems = cr.validate(cands, [("*/golib3", "owner not recorded")], minimum=FEW)
    assert any("bare name" in p for p in problems)


def test_validate_rejects_duplicates_and_too_few():
    cands = synthetic()
    cands["ts"] = cands["ts"] + ["OWNER0/PYLIB0"]  # same repository as a Python candidate
    cands["go"] = cands["go"][:2]
    problems = cr.validate(cands, [], minimum=FEW)
    assert any("listed twice" in p for p in problems)
    assert any(p.startswith("go: 2 candidates") for p in problems)


def test_parse_doc_reads_only_the_marked_tables():
    cands = synthetic(3)
    text = doc_text(cands, ["a/b", "*/c"])
    text += "| py | stray/row | outside the markers |\n"
    got, excluded = cr.parse_doc(text)
    assert got == cands
    assert [n for n, _ in excluded] == ["a/b", "*/c"]


def test_parse_doc_needs_both_tables():
    with pytest.raises(ValueError):
        cr.parse_doc("nothing here")


def test_tables_hash_ignores_the_rest_of_the_document():
    text = doc_text(synthetic(3), ["a/b"])
    assert cr.tables_sha256(text) == cr.tables_sha256(text + "\nthe draw result\n")
    assert cr.tables_sha256(text) != cr.tables_sha256(text.replace("a/b", "a/c"))


def test_cli_check_draw_and_refusal(tmp_path, capsys):
    good = tmp_path / "doc.md"
    good.write_text(doc_text(synthetic(20), ["x/y"]), encoding="utf-8")
    assert cr.main(["--doc", str(good), "--check"]) == 0
    out_json, out_repos = tmp_path / "d.json", tmp_path / "r.txt"
    assert (
        cr.main(
            [
                "--doc",
                str(good),
                "--seed",
                "9",
                "--json",
                str(out_json),
                "--repos-file",
                str(out_repos),
            ]
        )
        == 0
    )
    assert out_json.read_text().count('"drawn"') == 4
    assert len(out_repos.read_text().splitlines()) == 4 * 20
    bad = tmp_path / "bad.md"
    bad.write_text(doc_text(synthetic(20), ["owner1/pylib1"]), encoding="utf-8")
    assert cr.main(["--doc", str(bad), "--seed", "9"]) == 1
    assert "excluded repository" in capsys.readouterr().err


# ------------------------------------------------------ the real pre-registration ---


def real():
    return cr.parse_doc(DOC.read_text(encoding="utf-8"))


def test_real_tables_pass_validation_and_have_the_required_pool():
    candidates, excluded = real()
    assert cr.validate(candidates, excluded) == []
    assert {lang: len(v) >= cr.MINIMUM[lang] for lang, v in candidates.items()} == dict.fromkeys(
        cr.LANGS, True
    )


def names_in_block(path: Path) -> set[str]:
    """owner/name tokens of the 'Unseen repositories' block of an earlier pre-registration."""
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("**Unseen repositories**"))
    block = []
    for line in lines[start + 1 :]:
        if not line.strip():
            break
        block.append(line)
    tokens = re.findall(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", " ".join(block))
    return {t.rstrip(".,") for t in tokens}


@pytest.mark.parametrize(
    "name", ["PREREGISTRATION-v2.md", "PREREGISTRATION-v3.md", "PREREGISTRATION-v4-set3.md"]
)
def test_every_repository_of_an_earlier_set_is_excluded(name):
    _, excluded = real()
    full = {n.lower() for n, _ in excluded}
    found = names_in_block(ROOT / "bench" / name)
    assert len(found) >= 10
    assert {n for n in found if n.lower() not in full} == set()


def test_development_and_version_1_projects_are_excluded_by_bare_name():
    _, excluded = real()
    bare = {n.lower().split("/", 1)[1] for n, _ in excluded}
    used = [
        "click",
        "requests",
        "jinja",
        "hono",
        "zod",
        "trpc",
        "express",
        "axios",
        "cobra",
        "mux",
        "chi",
        "flask",
        "httpx",
        "rich",
        "urllib3",
        "starlette",
        "attrs",
        "marshmallow",
        "werkzeug",
        "tqdm",
        "uvicorn",
        "kombu",
        "loguru",
        "poetry-core",
        "query",
        "nest",
        "redux-toolkit",
        "vite",
        "core",
    ]
    assert [n for n in used if n not in bare] == []


def test_set_3_backups_and_audit_repositories_are_excluded():
    _, excluded = real()
    bare = {n.lower().split("/", 1)[1] for n, _ in excluded}
    for name in ("textual", "langchain", "pnpm", "berry", "chart.js", "rollup", "immer", "ajv"):
        assert name in bare
    for name in ("cognee", "crewai", "litellm", "mem0", "ruff", "typer", "orca", "vllm", "airflow"):
        assert name in bare


def test_no_candidate_is_in_the_excluded_table_by_any_name():
    candidates, excluded = real()
    bare = {n.lower().split("/", 1)[1] for n, _ in excluded}
    for lang, names in candidates.items():
        for name in names:
            assert name.lower().split("/", 1)[1] not in bare, (lang, name)


def test_the_seed_in_the_document_is_the_one_the_draw_uses():
    text = DOC.read_text(encoding="utf-8")
    assert "**Seed: 20261213**" in text
    assert "--seed 20261213" in text


def test_the_result_written_in_the_document_is_what_the_script_gives():
    text = DOC.read_text(encoding="utf-8")
    block = text.split("<!-- draw:start -->", 1)[1].split("<!-- draw:end -->", 1)[0]
    assert cr.tables_sha256(text) in block
    shown: dict[str, list[tuple[str, str]]] = {lang: [] for lang in cr.LANGS}
    for line in block.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0] in cr.LANGS and cells[1].isdigit():
            shown[cells[0]].append((cells[2], cells[3].strip("*")))
    candidates, _ = real()
    result = cr.draw(candidates, 20261213)
    for lang in cr.LANGS:
        entry = result["languages"][lang]
        order = entry["drawn"] + entry["reserve"]
        assert [n for n, _ in shown[lang]] == order
        assert [r for _, r in shown[lang]][: cr.DRAWN[lang]] == ["drawn"] * cr.DRAWN[lang]
    assert (SET4 / "repos.txt").read_text(encoding="utf-8") == cr.repos_file(result)


def test_the_committed_draw_json_is_what_the_script_gives():
    import json

    candidates, _ = real()
    text = DOC.read_text(encoding="utf-8")
    result = cr.draw(candidates, 20261213)
    result["tables_sha256"] = cr.tables_sha256(text)
    assert json.loads((SET4 / "draw.json").read_text(encoding="utf-8")) == result


def test_every_drawn_project_has_a_row_in_the_pin_table():
    text = DOC.read_text(encoding="utf-8")
    pins = text.split("| lang | repository | pinned commit", 1)[1]
    rows = [
        tuple(c.strip() for c in line.strip().strip("|").split("|")[:2])
        for line in pins.splitlines()
        if re.match(r"^\| (py|ts|js|go) \|", line)
    ]
    candidates, _ = real()
    result = cr.draw(candidates, 20261213)
    want = [(lang, n) for lang in cr.LANGS for n in result["languages"][lang]["drawn"]]
    assert rows == want


# ------------------------------------------------ set4_tools.py (prefilter) ---

import datetime as dt  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import subprocess  # noqa: E402

import set4_tools as tools  # noqa: E402

CAP = dt.date(2026, 12, 12)


def meta(**over):
    base = {
        "language": "Python",
        "license": {"spdx_id": "MIT"},
        "stargazers_count": 9000,
        "pushed_at": "2026-12-01T10:00:00Z",
        "size": 120_000,
        "archived": False,
        "fork": False,
    }
    base.update(over)
    return base


def test_prefilter_passes_a_good_repository():
    assert tools.failures(meta(), "py", CAP) == []


@pytest.mark.parametrize(
    ("over", "lang", "filter_no"),
    [
        ({"license": {"spdx_id": "GPL-3.0"}}, "py", "2"),
        ({"license": None}, "py", "2"),
        ({"stargazers_count": 4499}, "py", "3"),
        ({"pushed_at": "2026-10-12T00:00:00Z"}, "py", "4"),
        ({"pushed_at": None}, "py", "4"),
        ({"size": 400_000}, "py", "5"),
        ({"language": "JavaScript"}, "ts", "6"),
        ({"archived": True}, "py", "7"),
        ({"fork": True}, "py", "7"),
    ],
)
def test_prefilter_names_the_filter_that_fails(over, lang, filter_no):
    bad = tools.failures(meta(**over), lang, CAP)
    assert bad and bad[0].split()[0] == filter_no


def test_prefilter_edges_pass():
    assert (
        tools.failures(meta(stargazers_count=4500, size=399_999, pushed_at="2026-10-13"), "py", CAP)
        == []
    )


def test_prefilter_cli_exit_codes(tmp_path):
    script = SET4 / "set4_tools.py"

    def run(payload: str, lang="py"):
        return subprocess.run(
            [sys.executable, str(script), "prefilter", "--lang", lang],
            input=payload,
            capture_output=True,
            text=True,
        )

    ok = run(json.dumps(meta()))
    assert ok.returncode == 0 and ok.stdout.startswith("PASS")
    bad = run(json.dumps(meta(license={"spdx_id": "AGPL-3.0"})))
    assert bad.returncode == 3 and bad.stdout.startswith("FILTER 2 licence")
    gone = run("{not json")
    assert gone.returncode == 3 and "does not resolve" in gone.stdout
    notfound = run(json.dumps({"message": "Not Found"}))
    assert notfound.returncode == 3 and notfound.stdout.startswith("FILTER")


REPOS = [
    ("py", "a/one", "drawn"),
    ("py", "a/two", "drawn"),
    ("py", "a/res1", "reserve1"),
    ("py", "a/res2", "reserve2"),
    ("go", "g/one", "drawn"),
    ("go", "g/res1", "reserve1"),
]


def test_a_reserve_is_allowed_only_for_a_filter_failure_and_only_once_each():
    assert tools.next_reserve(REPOS, "py", [], []) is None
    # a project that failed after the clone for another reason is not replaced
    assert tools.next_reserve(REPOS, "py", ["a/one"], []) is None
    assert tools.next_reserve(REPOS, "py", ["a/one"], ["a/one"]) == "a/res1"
    # the reserve has been tried: no second replacement for one failure
    assert tools.next_reserve(REPOS, "py", ["a/one", "a/res1"], ["a/one"]) is None
    # the reserve failed too: the next reserve is allowed
    assert tools.next_reserve(REPOS, "py", ["a/one", "a/res1"], ["a/one", "a/res1"]) == "a/res2"
    # the other language is unaffected
    assert tools.next_reserve(REPOS, "go", ["a/one"], ["a/one"]) is None
    assert tools.next_reserve(REPOS, "go", ["g/one"], ["g/one"]) == "g/res1"
    assert (
        tools.next_reserve(REPOS, "py", ["a/one", "a/two", "a/res1", "a/res2"], ["a/one", "a/two"])
        is None
    )


# ----------------------------------------------------------------- run.sh smoke ---

needs_bash = pytest.mark.skipif(
    sys.platform == "win32",
    reason="runs bench/set4/run.sh, which needs a POSIX shell and tools (on a Windows runner `bash` "
    "is the WSL launcher, which has no distribution installed)",
)

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]


def make_remote(path: Path, commits: int = 70) -> None:
    """A tiny library whose defaults and parameters change over `commits` commits in 2026."""
    path.mkdir(parents=True)
    subprocess.run([*GIT, "init", "-q", "-b", "main", str(path)], check=True)
    day = dt.datetime(2026, 3, 1, 12, 0, tzinfo=dt.timezone.utc)
    for i in range(commits):
        lib = path / "pkg"
        lib.mkdir(exist_ok=True)
        for m in range(3):
            step = i // (8 + m)
            extra = ", extra=None" if step % 3 == 2 else ""
            (lib / f"mod{m}.py").write_text(
                f"LIMIT = {10 * (step + 1)}\n\n\n"
                f"def run{m}(url, retries={step + 1}{extra}):\n"
                f"    if not url:\n        raise ValueError('url')\n"
                f"    return url, retries, LIMIT\n"
            )
        (path / "NOTES.txt").write_text(f"{i}\n")  # every commit changes something
        when = (day + dt.timedelta(days=i)).strftime("%Y-%m-%dT%H:%M:%S+0000")
        env = {**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
        subprocess.run([*GIT, "-C", str(path), "add", "-A"], check=True, env=env)
        subprocess.run([*GIT, "-C", str(path), "commit", "-q", "-m", f"c{i}"], check=True, env=env)


def fake_gh(bin_dir: Path, answers: dict[str, dict]) -> None:
    bin_dir.mkdir()
    lines = ["#!/bin/sh", 'case "$2" in']
    for slug, payload in answers.items():
        lines.append(f"  repos/{slug}) cat <<'JSON'\n{json.dumps(payload)}\nJSON\n  ;;")
    lines.append('  *) echo \'{"message": "Not Found"}\'; exit 1;;\nesac')
    (bin_dir / "gh").write_text("\n".join(lines) + "\n")
    (bin_dir / "gh").chmod(0o755)


@needs_bash
def test_run_sh_smoke(tmp_path):
    remote = tmp_path / "remote"
    make_remote(remote / "o" / "good")
    make_remote(remote / "o" / "spare")
    fake_gh(
        tmp_path / "bin",
        {
            "o/good": meta(),
            "o/bad": meta(license={"spdx_id": "GPL-3.0"}),
            "o/spare": meta(),
        },
    )
    repos = tmp_path / "repos.txt"
    repos.write_text("py o/good drawn\npy o/bad drawn\npy o/spare reserve1\n")
    work = tmp_path / "work"
    env = {
        **os.environ,
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "WORK": str(work),
        "REPOS": str(repos),
        "FREEZE": "TEST",
        "PYTHON": sys.executable,
        "MIN_COMMITS": "5",
        # the real default also needs `cogni-no-renames`, which exists once rename following is in
        "REQUIRE_DETECTORS": "cogni cogni-no-signatures line-search line-search+moves",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"url.{remote}/.insteadOf",
        "GIT_CONFIG_VALUE_0": "https://github.com/",
    }
    run = lambda *args: subprocess.run(  # noqa: E731
        ["bash", str(SET4 / "run.sh"), *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=600,
    )
    first = run()
    assert first.returncode == 0, first.stdout + first.stderr
    results = work / "results"
    assert (results / "o__good.done").exists()
    rows = [json.loads(x) for x in (results / "o__good.rows.jsonl").read_text().splitlines()]
    assert rows and {r["style"] for r in rows} == {"exact", "padded", "whole-symbol"}
    assert {"cogni", "cogni-no-signatures", "line-search"} <= set(rows[0]["flag"])
    assert rows[0]["repo"] == "o__good"
    assert not (work / "repos" / "o__good").exists()  # the clone is deleted
    assert not (work / "repos" / "o__bad").exists()  # never cloned
    pins = (work / "pins.txt").read_text().split()
    assert pins[0] == "o/good" and len(pins[1]) == 40 and int(pins[2]) == 70
    assert (work / "skipped.txt").read_text().startswith("o/bad FILTER 2 licence GPL-3.0")
    assert (
        "freeze" in (work / "env.txt").read_text()
        and "FREEZE=TEST" in (work / "env.txt").read_text()
    )
    assert not (work / ".lock").exists()
    # rerun: nothing is redone
    again = run("o/good")
    assert "already done o/good" in again.stdout
    # the reserve is allowed because o/bad failed a filter
    reserve = run("--reserve", "py")
    assert reserve.returncode == 0, reserve.stdout + reserve.stderr
    assert (results / "o__spare.done").exists()
    # and only once
    second = run("--reserve", "py")
    assert second.returncode == 1 and "no reserve of py may be used now" in second.stdout


@needs_bash
def test_run_sh_refuses_a_wrong_checkout(tmp_path):
    env = {**os.environ, "WORK": str(tmp_path / "w"), "FREEZE": "0000000", "PYTHON": sys.executable}
    out = subprocess.run(["bash", str(SET4 / "run.sh")], env=env, capture_output=True, text=True)
    assert out.returncode == 1 and "not the freeze commit" in out.stdout
    env.pop("FREEZE")
    out = subprocess.run(["bash", str(SET4 / "run.sh")], env=env, capture_output=True, text=True)
    assert out.returncode == 1 and "FREEZE is not set" in out.stdout


@needs_bash
def test_run_sh_refuses_a_harness_without_the_controls(tmp_path):
    env = {
        **os.environ,
        "WORK": str(tmp_path / "w"),
        "FREEZE": "TEST",
        "PYTHON": sys.executable,
        "REQUIRE_DETECTORS": "cogni cogni-no-such-control",
    }
    out = subprocess.run(["bash", str(SET4 / "run.sh")], env=env, capture_output=True, text=True)
    assert out.returncode == 1 and "lacks detectors ['cogni-no-such-control']" in out.stderr


def test_run_sh_requires_both_controls_by_default():
    text = (SET4 / "run.sh").read_text()
    assert "cogni-no-renames cogni-no-signatures" in text
