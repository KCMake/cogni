"""`cogni import FILE.md`: claims kept in AGENTS.md become memories that CI re-verifies."""

import os

import pytest

from cogni import claims
from cogni.cli import main
from cogni.store import Store

CODE = "MAX = 5\n\ndef take(wait=True):\n    return wait\n"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / "pool.py").write_text(CODE)
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run(capsys, *args):
    capsys.readouterr()
    code = main(["import", *args])
    return code, capsys.readouterr()


def stored(repo):
    return (
        sorted((repo / ".cogni" / "memories").glob("*.json")) if (repo / ".cogni").exists() else []
    )


# --- parsing ------------------------------------------------------------------


def test_parse_finds_cited_bullets_only():
    text = (
        "# Rules\n"
        "- Always run the tests.\n"
        "- The pool holds 5 [cite: pool.py::MAX]\n"
        "* take waits by default [cite: pool.py::take(wait); pool.py:1]\n"
        "+ plus bullets work [cite: a.py:1-2]\n"
        "not a bullet [cite: a.py:1]\n"
    )
    found = claims.parse(text)
    assert [(c.line, c.text, c.cites) for c in found] == [
        (3, "The pool holds 5", ["pool.py::MAX"]),
        (4, "take waits by default", ["pool.py::take(wait)", "pool.py:1"]),
        (5, "plus bullets work", ["a.py:1-2"]),
    ]


def test_parse_joins_wrapped_bullets_and_skips_code_blocks():
    text = (
        "- A long fact that\n"
        "  wraps onto a second line [cite: pool.py:1]\n"
        "\n"
        "  - nested [cite: pool.py:3]\n"
        "```markdown\n"
        "- example in a fence [cite: pool.py:1]\n"
        "```\n"
        "- after the fence [cite: pool.py:2]\r\n"
        "- crlf wrapped\r\n  tail [cite: pool.py:4]\r\n"
    )
    assert [(c.line, c.text) for c in claims.parse(text)] == [
        (1, "A long fact that wraps onto a second line"),
        (4, "nested"),
        (8, "after the fence"),
        (9, "crlf wrapped tail"),
    ]


def test_the_cite_tag_must_end_the_bullet():
    found = claims.parse("- see [cite: a.py:1] for why it is 5\n- empty [cite: ]\n")
    assert [(c.text, c.cites) for c in found] == [("empty", [])]


# --- importing ----------------------------------------------------------------

FILE = (
    "- Be careful.\n"
    "- The pool holds 5 connections [cite: pool.py::MAX]\n"
    "- take waits by default [cite: pool.py::take(wait)]\n"
)


def test_import_stores_claims_and_is_idempotent(repo, capsys):
    (repo / "AGENTS.md").write_text(FILE)
    code, out = run(capsys, "AGENTS.md")
    assert code == 0 and out.out.count("added") == 2
    assert "Imported 2, skipped 0" in out.out
    files = {p.name: p.read_text() for p in stored(repo)}
    assert len(files) == 2

    code, out = run(capsys, "AGENTS.md")
    assert code == 0 and "added" not in out.out and out.out.count("skipped") == 3  # 2 + summary
    assert "Imported 0, skipped 2" in out.out
    assert {p.name: p.read_text() for p in stored(repo)} == files  # not even rewritten
    memory = Store().all()[0]
    assert memory.anchors and main(["check"]) == 0


def test_a_repeated_claim_in_one_file_is_stored_once(repo, capsys):
    (repo / "AGENTS.md").write_text(FILE + "- The pool holds   5 CONNECTIONS [cite: pool.py:1]\n")
    code, out = run(capsys, "AGENTS.md")
    assert code == 0 and len(stored(repo)) == 2 and "already stored" in out.out


def test_reimporting_does_not_hide_a_claim_that_went_out_of_date(repo, capsys):
    (repo / "AGENTS.md").write_text(FILE)
    run(capsys, "AGENTS.md")
    (repo / "pool.py").write_text(CODE.replace("MAX = 5", "MAX = 9"))
    code, _ = run(capsys, "AGENTS.md")  # must not re-anchor on the new code
    assert code == 0 and len(stored(repo)) == 2
    capsys.readouterr()
    assert main(["check"]) == 1
    assert "pool holds 5" in capsys.readouterr().out


def test_check_mode_writes_nothing_and_fails_for_unstored_claims(repo, capsys):
    (repo / "AGENTS.md").write_text(FILE)
    code, out = run(capsys, "AGENTS.md", "--check")
    assert code == 1 and "2 not stored yet" in out.out and stored(repo) == []
    assert not (repo / ".cogni").exists()
    run(capsys, "AGENTS.md")
    code, out = run(capsys, "AGENTS.md", "--check")
    assert code == 0 and "0 not stored yet, 2 stored" in out.out
    (repo / "AGENTS.md").write_text(FILE + "- new claim [cite: pool.py:2]\n")
    assert run(capsys, "AGENTS.md", "--check")[0] == 1
    assert len(stored(repo)) == 2


# --- hostile input ------------------------------------------------------------


def test_secrets_in_claim_text_are_refused_but_other_claims_are_kept(repo, capsys):
    key = "AKIA" + "ABCDEFGHIJKLMNOP"
    (repo / "AGENTS.md").write_text(f"- the key is {key} [cite: pool.py:1]\n" + FILE)
    code, out = run(capsys, "AGENTS.md")
    assert code == 1 and "refused  AGENTS.md:1" in out.out and key not in out.out
    assert len(stored(repo)) == 2
    assert key not in "".join(p.read_text() for p in stored(repo))


def test_secrets_in_cited_lines_and_secret_files_are_refused(repo, capsys):
    (repo / "cfg.py").write_text('KEY = "ghp_' + "a" * 36 + '"\n')
    (repo / ".env").write_text("TOKEN=hunter2\n")
    (repo / "AGENTS.md").write_text(
        "- cfg has a key [cite: cfg.py:1]\n- env has a token [cite: .env:1]\n"
    )
    code, out = run(capsys, "AGENTS.md")
    assert code == 1 and out.out.count("refused") == 3 and stored(repo) == []
    assert "hunter2" not in out.out


def test_paths_outside_the_repository_are_refused(repo, capsys, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (outside / "secret.py").write_text("X = 1\n")
    (repo / "link.py").symlink_to(outside / "secret.py")
    (repo / "AGENTS.md").write_text(
        "- up [cite: ../x.py:1]\n"
        f"- absolute [cite: {outside}/secret.py:1]\n"
        "- symlink [cite: link.py:1]\n"
        "- etc [cite: /etc/passwd:1]\n"
        "- sneaky [cite: pool.py/../../x.py:1]\n"
    )
    code, out = run(capsys, "AGENTS.md")
    refusals = [line for line in out.out.splitlines() if line.startswith("refused  ")]
    assert code == 1 and len(refusals) == 5 and stored(repo) == []
    assert "Imported 0, skipped 0 already stored, refused 5" in out.out


def test_missing_files_missing_citations_and_too_many_are_refused(repo, capsys):
    many = "; ".join(f"pool.py:{i % 4 + 1}" for i in range(claims.MAX_CITES + 1))
    (repo / "AGENTS.md").write_text(
        "- gone [cite: nope.py:1]\n- no lines [cite: pool.py]\n"
        f"- empty [cite: ;]\n- many [cite: {many}]\n"
    )
    code, out = run(capsys, "AGENTS.md")
    assert code == 1 and out.out.count("refused") == 5 and stored(repo) == []  # 4 + summary


def test_output_cannot_be_forged_by_the_claim_text(repo, capsys):
    (repo / "AGENTS.md").write_text(
        "- evil \x1b[31m‮ text\u0085 [cite: ../../etc/passwd:1]\n"
        "  \x1b]0;title\x07 more [cite: nope.py:1]\n"
    )
    code, out = run(capsys, "AGENTS.md")
    assert code == 1
    for line in out.out.splitlines():
        assert line.startswith(("refused  ", "Imported "))
    assert "\x1b" not in out.out and "‮" not in out.out


def test_bad_instruction_files_are_a_usage_error(repo, capsys):
    assert run(capsys, "nope.md")[0] == 2
    assert run(capsys, ".")[0] == 2  # a folder
    (repo / "big.md").write_text("x" * (claims.MAX_BYTES + 1))
    code, out = run(capsys, "big.md")
    assert code == 2 and "larger than 1 MB" in out.err


def test_too_many_claims_are_refused_before_anything_is_stored(repo, capsys):
    (repo / "big.md").write_text("- c [cite: pool.py:1]\n" * (claims.MAX_CLAIMS + 1))
    code, out = run(capsys, "big.md")
    assert code == 2 and stored(repo) == []


def test_binary_garbage_does_not_crash(repo, capsys):
    (repo / "junk.md").write_bytes(os.urandom(5000) + b"\n- ok [cite: pool.py:1]\n")
    assert run(capsys, "junk.md")[0] in (0, 1)


# --- a bullet that mentions [cite: but does not end in one ---------------------------


def test_one_final_period_or_semicolon_after_the_bracket_is_accepted():
    text = (
        "- with a period [cite: pool.py::MAX].\n"
        "- with a semicolon [cite: pool.py::MAX] ;\n"
        "- plain [cite: pool.py::MAX]\n"
    )
    found, bad = claims.scan(text)
    assert [(c.text, c.cites) for c in found] == [
        ("with a period", ["pool.py::MAX"]),
        ("with a semicolon", ["pool.py::MAX"]),
        ("plain", ["pool.py::MAX"]),
    ]
    assert bad == []


def test_other_text_after_the_bracket_is_malformed_not_guessed():
    text = (
        "- trailing words [cite: pool.py::MAX] see above\n"
        "- two periods [cite: pool.py::MAX]..\n"
        "- never closed [cite: pool.py::MAX\n"
        "- wrong capitals [Cite: pool.py::MAX] and more\n"
        "- fine [cite: pool.py::MAX]\n"
        "- no citation at all\n"
        "```\n"
        "- in a code block [cite: nope\n"
        "```\n"
    )
    found, bad = claims.scan(text)
    assert [c.line for c in found] == [5]
    assert [b.line for b in bad] == [1, 2, 3, 4]
    assert claims.parse(text) == found


def test_import_warns_on_stderr_counts_malformed_and_still_imports_the_rest(repo, capsys):
    (repo / "AGENTS.md").write_text(
        "- good [cite: pool.py::MAX]\n- bad one [cite: pool.py::MAX] see above\n"
    )
    code, out = run(capsys, "AGENTS.md")
    assert code == 0
    assert "Imported 1, skipped 0 already stored, refused 0, 1 malformed." in out.out
    assert "warning" in out.err and "AGENTS.md:2" in out.err and "[cite:" in out.err
    assert "warning" not in out.out
    assert len(stored(repo)) == 1


def test_check_exits_non_zero_for_a_malformed_bullet_even_when_all_else_is_stored(repo, capsys):
    (repo / "AGENTS.md").write_text("- good [cite: pool.py::MAX].\n")
    run(capsys, "AGENTS.md")
    code, out = run(capsys, "AGENTS.md", "--check")
    assert code == 0 and "0 not stored yet, 1 stored, 0 refused." in out.out
    assert out.err == ""
    (repo / "AGENTS.md").write_text("- good [cite: pool.py::MAX].\n- bad [cite: pool.py::MAX\n")
    code, out = run(capsys, "AGENTS.md", "--check")
    assert code == 1
    assert "0 not stored yet, 1 stored, 0 refused, 1 malformed." in out.out
    assert "AGENTS.md:2" in out.err
