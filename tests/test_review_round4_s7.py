"""Round 4 review findings S7 and N4 (`cogni init`).

S7a new files follow the umask (not owner-only 0600); S7b numbers and key order of an
existing JSON file are kept and a reformat is announced; S7c values JSON cannot hold are
refused, never written as `Infinity`; S7d no machine path in a committed config unless asked.
N4 a closed output pipe never stops a --write and never prints a traceback.
"""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from cogni import cli, init_cmd

SRC = str(Path(__file__).resolve().parent.parent / "src")


@pytest.fixture
def project(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    folder = tmp_path / "project"
    (folder / ".git").mkdir(parents=True)
    monkeypatch.chdir(folder)
    monkeypatch.setattr(init_cmd.shutil, "which", lambda name: "/usr/bin/cogni")
    return folder


def run(*args):
    return cli.main(["init", *args])


def mcp(project):
    return json.loads((project / ".mcp.json").read_text(encoding="utf-8"))


# -- S7a ------------------------------------------------------------------------------------


@pytest.mark.skipif(sys.platform == "win32", reason="permission bits")
def test_new_files_follow_the_umask(project):
    old = os.umask(0o022)
    try:
        assert run("claude-code", "--write") == 0
    finally:
        os.umask(old)
    for name in (".mcp.json", "CLAUDE.md"):
        assert stat.S_IMODE((project / name).stat().st_mode) == 0o644, name


@pytest.mark.skipif(sys.platform == "win32", reason="permission bits")
def test_a_stricter_umask_is_respected_too(project):
    old = os.umask(0o077)
    try:
        assert run("claude-code", "--write") == 0
    finally:
        os.umask(old)
    assert stat.S_IMODE((project / ".mcp.json").stat().st_mode) == 0o600


def test_no_temporary_file_is_left_behind(project):
    assert run("claude-code", "--write") == 0
    assert [p.name for p in project.iterdir() if p.name.startswith(".cogni-init")] == []


# -- S7b / S7c --------------------------------------------------------------------------------


ODD = '{"other": {"command": "x", "args": ["a"]}, "f": 1.0E5, "i": -0, "big": 123456789012345678901234567890, "e": 2e-3, "list": [1.50, 2E2]}\n'


def test_existing_numbers_and_key_order_are_kept_as_written(project):
    (project / ".mcp.json").write_text(ODD, encoding="utf-8")
    assert run("claude-code", "--write") == 0
    text = (project / ".mcp.json").read_text(encoding="utf-8")
    for spelling in ("1.0E5", "-0", "123456789012345678901234567890", "2e-3", "[1.50, 2E2]"):
        assert spelling in text, spelling
    assert list(json.loads(text)) == ["other", "f", "i", "big", "e", "list", "mcpServers"]
    assert text.index('"f"') < text.index('"mcpServers"')


def test_a_rewrite_that_changes_the_layout_says_so(project, capsys):
    (project / ".mcp.json").write_text(ODD, encoding="utf-8")
    run("claude-code")  # dry run
    assert "layout was normalised" in capsys.readouterr().out


def test_a_file_in_init_layout_is_added_and_removed_exactly(project, capsys):
    original = '{\n  "name": "demo",\n  "version": 1.0E2\n}\n'
    (project / ".mcp.json").write_text(original, encoding="utf-8")
    assert run("claude-code", "--write") == 0
    assert "layout was normalised" not in capsys.readouterr().out
    assert run("claude-code", "--write", "--remove") == 0
    assert (project / ".mcp.json").read_text(encoding="utf-8") == original


@pytest.mark.parametrize("value", ["1e400", "-1e999", "NaN", "Infinity", "-Infinity"])
def test_values_json_cannot_hold_are_refused_not_written_as_infinity(project, capsys, value):
    original = f'{{"x": {value}}}\n'
    (project / ".mcp.json").write_text(original, encoding="utf-8")
    assert run("claude-code", "--write") == 1
    assert (project / ".mcp.json").read_text(encoding="utf-8") == original
    out = capsys.readouterr().out
    assert "refused" in out and "Merge this in by hand" in out


def test_the_renderer_itself_never_emits_a_non_finite_number():
    with pytest.raises(ValueError):
        init_cmd.dump_json({"x": float("inf")}, "  ", True, "", "\n")


# -- S7d --------------------------------------------------------------------------------------


def test_without_cogni_on_the_path_the_file_still_says_cogni_and_warns(
    project, monkeypatch, capsys
):
    monkeypatch.setattr(init_cmd.shutil, "which", lambda name: None)
    assert run("claude-code", "--write") == 0
    entry = mcp(project)["mcpServers"]["cogni"]
    assert entry == {"command": "cogni", "args": ["mcp"]}
    assert sys.executable not in (project / ".mcp.json").read_text(encoding="utf-8")
    assert "not on the PATH" in capsys.readouterr().out


def test_no_warning_when_cogni_is_on_the_path(project, capsys):
    assert run("claude-code") == 0
    assert "not on the PATH" not in capsys.readouterr().out


def test_an_absolute_path_is_written_only_when_asked(project, monkeypatch):
    monkeypatch.setattr(init_cmd.shutil, "which", lambda name: None)
    assert run("claude-code", "--write", "--this-python") == 0
    assert mcp(project)["mcpServers"]["cogni"]["command"] == sys.executable


# -- N4 ---------------------------------------------------------------------------------------


class ClosedPipe:
    """Standard output whose reader has gone away."""

    def write(self, text):
        raise BrokenPipeError(32, "Broken pipe")

    def flush(self):
        raise BrokenPipeError(32, "Broken pipe")

    def fileno(self):
        raise OSError("no descriptor")


def test_a_closed_pipe_does_not_stop_the_write_or_raise(project, monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdout", ClosedPipe())
    assert run("claude-code", "cursor", "--write") == 0
    assert (project / ".mcp.json").exists()
    assert (project / ".cursor" / "mcp.json").exists()
    assert (project / "CLAUDE.md").exists() and (project / ".cursor/rules/cogni.mdc").exists()


@pytest.mark.xfail(
    sys.platform == "win32",
    reason="closed-pipe behaviour on Windows differs (BrokenPipe vs OSError); Windows is experimental",
    strict=False,
)
def test_a_closed_pipe_in_a_real_shell_pipeline(project):
    env = {k: v for k, v in os.environ.items() if not k.startswith("COGNI_")}
    child = subprocess.Popen(
        [sys.executable, "-m", "cogni", "init", "--all", "--write"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=project,
        env={**env, "PYTHONPATH": SRC, "HOME": str(project.parent / "home")},
    )
    assert child.stdout is not None
    child.stdout.close()  # `| head -0`: nobody reads
    _, err = child.communicate(timeout=60)
    assert child.returncode in (0, 1)  # 1 only if a file was refused, never a crash
    assert b"Traceback" not in err and b"BrokenPipe" not in err
    for name in (".mcp.json", ".cursor/mcp.json", ".gemini/settings.json", "AGENTS.md"):
        assert (project / name).exists(), name  # every file was written before reporting
