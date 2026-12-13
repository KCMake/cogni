"""Set 4 tooling: the seeded draw (bench/set4/choose_repos.py) and the pre-registration tables."""

import hashlib
import random
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SET4 = ROOT / "bench" / "set4"
sys.path.insert(0, str(SET4))

import choose_repos as cr  # noqa: E402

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
