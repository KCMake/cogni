"""`cogni init`: dry run by default, merges that keep other content, idempotent, removable."""

import json
import os
import sys
from pathlib import Path

import pytest

from cogni import cli, init_cmd

JSON_AGENTS = {
    # agent: (project file, key)
    "claude-code": (".mcp.json", "mcpServers"),
    "cursor": (".cursor/mcp.json", "mcpServers"),
    "vscode": (".vscode/mcp.json", "servers"),
    "gemini": (".gemini/settings.json", "mcpServers"),
}
# files an agent writes besides the one in JSON_AGENTS
EXTRA_JSON = {"vscode": (".mcp.json", "mcpServers")}
MARKDOWN = {
    "claude-code": "CLAUDE.md",
    "cursor": ".cursor/rules/cogni.mdc",
    "codex": "AGENTS.md",
    "vscode": "AGENTS.md",
    "gemini": "GEMINI.md",
    "windsurf": ".windsurf/rules/cogni.md",
    "zed": "AGENTS.md",
}
ALL_AGENTS = list(init_cmd.AGENTS)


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


def snapshot(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file() and ".git" not in p.relative_to(folder).parts
    }


def tree(folder: Path) -> set[str]:
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if ".git" not in p.parts}


# -- every agent ----------------------------------------------------------------------------


@pytest.mark.parametrize("agent", ALL_AGENTS)
def test_dry_run_changes_nothing(project, agent, capsys):
    before = tree(project)
    assert run(agent) == 0
    assert tree(project) == before
    out = capsys.readouterr().out
    assert "nothing is changed" in out and "--write" in out
    assert not any((project.parent / "home").rglob("*"))


@pytest.mark.parametrize("agent", ALL_AGENTS)
def test_fresh_project_write(project, agent, capsys):
    assert run(agent, "--write") == 0
    files = snapshot(project)
    if agent in JSON_AGENTS:
        path, key = JSON_AGENTS[agent]
        data = json.loads(files[path])
        entry = data[key]["cogni"]
        assert entry["command"] == "cogni" and entry["args"] == ["mcp"]
        assert (entry.get("type") == "stdio") == (agent == "vscode")
    if agent in EXTRA_JSON:
        extra_path, extra_key = EXTRA_JSON[agent]
        extra = json.loads(files[extra_path])[extra_key]["cogni"]
        assert extra == {"type": "stdio", "command": "cogni", "args": ["mcp"]}
    if agent in MARKDOWN:
        text = files[MARKDOWN[agent]].decode()
        assert init_cmd.BEGIN in text and init_cmd.END in text
        assert "re-read the code" in text and "does not mean the" in text
    assert set(files) == {
        *([JSON_AGENTS[agent][0]] if agent in JSON_AGENTS else []),
        *([EXTRA_JSON[agent][0]] if agent in EXTRA_JSON else []),
        *([MARKDOWN[agent]] if agent in MARKDOWN else []),
    }
    assert not any(n.startswith(".cogni-init-") for n in tree(project))


@pytest.mark.parametrize("agent", ALL_AGENTS)
def test_idempotent(project, agent, capsys):
    assert run(agent, "--write") == 0
    after_first = snapshot(project)
    capsys.readouterr()
    assert run(agent, "--write") == 0
    assert snapshot(project) == after_first
    out = capsys.readouterr().out
    assert "0 files applied" in out


@pytest.mark.parametrize("agent", ALL_AGENTS)
def test_remove_round_trip_fresh(project, agent):
    before = tree(project)
    assert run(agent, "--write") == 0
    assert run(agent, "--write", "--remove") == 0
    assert tree(project) == before  # files and the folders init made are gone


@pytest.mark.parametrize("agent", JSON_AGENTS)
def test_existing_config_with_other_servers_is_kept(project, agent):
    path, key = JSON_AGENTS[agent]
    target = project / path
    target.parent.mkdir(parents=True, exist_ok=True)
    original = {
        "theme": "dark",
        key: {"other": {"command": "npx", "args": ["-y", "other-server"], "env": {"A": "1"}}},
    }
    target.write_text(json.dumps(original, indent=4) + "\n", encoding="utf-8")
    assert run(agent, "--write") == 0
    text = target.read_text(encoding="utf-8")
    data = json.loads(text)
    assert data["theme"] == "dark"
    assert data[key]["other"] == original[key]["other"]
    assert list(data[key]) == ["other", "cogni"]
    assert text.startswith('{\n    "theme"') and text.endswith("}\n")  # indent kept
    assert run(agent, "--write", "--remove") == 0
    assert json.loads(target.read_text(encoding="utf-8")) == original


@pytest.mark.parametrize("agent", JSON_AGENTS)
@pytest.mark.parametrize(
    "broken",
    [
        '{\n  // comment\n  "mcpServers": {}\n}\n',
        '{"mcpServers": {"a": {},}}',
        '{"mcpServers": ',
        "[1, 2]",
        '{"a": 1, "a": 2}',
    ],
)
def test_malformed_config_is_refused(project, agent, broken, capsys):
    path, key = JSON_AGENTS[agent]
    target = project / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(broken, encoding="utf-8")
    assert run(agent, "--write") == 1
    assert target.read_text(encoding="utf-8") == broken
    out = capsys.readouterr().out
    assert "refused" in out and "Merge this in by hand" in out and '"cogni"' in out
    assert run(agent, "--write", "--remove") == 1
    assert target.read_text(encoding="utf-8") == broken


def test_refusal_does_not_stop_the_other_files(project):
    (project / ".mcp.json").write_text("{ // no\n}", encoding="utf-8")
    assert run("claude-code", "--write") == 1
    assert init_cmd.BEGIN in (project / "CLAUDE.md").read_text(encoding="utf-8")


def test_wrong_shape_is_refused(project):
    (project / ".mcp.json").write_text('{"mcpServers": []}', encoding="utf-8")
    assert run("claude-code", "--write") == 1
    assert (project / ".mcp.json").read_text(encoding="utf-8") == '{"mcpServers": []}'


# -- JSON details ---------------------------------------------------------------------------


def test_existing_different_cogni_entry_is_left_alone(project, capsys):
    custom = {"mcpServers": {"cogni": {"command": "/opt/cogni/bin/cogni", "args": ["mcp", "-v"]}}}
    (project / ".mcp.json").write_text(json.dumps(custom), encoding="utf-8")
    assert run("claude-code", "--write") == 0
    assert json.loads((project / ".mcp.json").read_text(encoding="utf-8")) == custom
    assert "left as it is" in capsys.readouterr().out
    # and a custom entry that does not start `cogni mcp` is not removed either
    other = {"mcpServers": {"cogni": {"command": "node", "args": ["x.js"]}}}
    (project / ".mcp.json").write_text(json.dumps(other), encoding="utf-8")
    assert run("claude-code", "--write", "--remove") == 0
    assert json.loads((project / ".mcp.json").read_text(encoding="utf-8")) == other


def test_remove_keeps_other_keys_and_servers(project):
    path = project / ".mcp.json"
    path.write_text('{"mcpServers": {"b": {"command": "b"}}, "x": 1}\n', encoding="utf-8")
    run("claude-code", "--write")
    run("claude-code", "--write", "--remove")
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "mcpServers": {"b": {"command": "b"}},
        "x": 1,
    }


def test_bom_crlf_and_tab_indent_survive(project):
    path = project / ".mcp.json"
    raw = '\ufeff{\r\n\t"mcpServers": {\r\n\t\t"b": {"command": "b"}\r\n\t}\r\n}\r\n'
    path.write_bytes(raw.encode("utf-8"))
    assert run("claude-code", "--write") == 0
    data = path.read_bytes()
    assert data.startswith(b"\xef\xbb\xbf{\r\n\t")
    assert b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b"")
    assert json.loads(data.decode("utf-8-sig"))["mcpServers"]["cogni"]["args"] == ["mcp"]


def test_empty_file_is_treated_as_new(project):
    (project / ".mcp.json").write_text("", encoding="utf-8")
    assert run("claude-code", "--write") == 0
    assert "cogni" in json.loads((project / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]


def test_generated_json_layout():
    text = init_cmd.dump_json({"a": {"args": ["x", "y"], "n": [], "o": {}}}, "  ", True, "", "\n")
    assert text == '{\n  "a": {\n    "args": ["x", "y"],\n    "n": [],\n    "o": {}\n  }\n}\n'


# -- the command that is written ---------------------------------------------------------------


def test_this_python_flag_writes_the_interpreter(project, monkeypatch):
    monkeypatch.setattr(init_cmd.shutil, "which", lambda name: None)
    assert run("claude-code", "--write", "--this-python") == 0
    entry = json.loads((project / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["cogni"]
    assert entry == {"command": sys.executable, "args": ["-m", "cogni", "mcp"]}
    assert run("claude-code", "--write", "--remove") == 0
    assert not (project / ".mcp.json").exists()


def test_command_flag(project):
    assert run("claude-code", "--write", "--command", "/opt/x/cogni") == 0
    entry = json.loads((project / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["cogni"]
    assert entry == {"command": "/opt/x/cogni", "args": ["mcp"]}


@pytest.mark.parametrize(
    ("command", "args", "ours"),
    [
        ("cogni", ["mcp"], True),
        ("/home/a/.venv/bin/cogni", ["mcp"], True),
        ("C:\\Python\\Scripts\\cogni.exe", ["mcp"], True),
        ("python3", ["-m", "cogni", "mcp"], True),
        ("python3", ["-m", "other", "cogni", "mcp"], False),
        ("cogni", ["check"], False),
        ("cogni", [], False),
        ("node", ["mcp"], False),
        (None, ["mcp"], False),
    ],
)
def test_looks_like_ours(command, args, ours):
    assert init_cmd.looks_like_ours(command, args) is ours


# -- Markdown --------------------------------------------------------------------------------


@pytest.mark.parametrize("original", ["# Rules\n\nBe kind.\n", "# Rules\n\nBe kind.\n\n", "x\n"])
def test_markdown_append_and_exact_remove(project, original):
    path = project / "CLAUDE.md"
    path.write_text(original, encoding="utf-8")
    assert run("claude-code", "--write") == 0
    text = path.read_text(encoding="utf-8")
    assert text.startswith(original) and text.count(init_cmd.BEGIN) == 1
    assert run("claude-code", "--write", "--remove") == 0
    assert path.read_text(encoding="utf-8") == original.rstrip("\n") + "\n" or (
        path.read_text(encoding="utf-8") == original
    )


def test_markdown_without_trailing_newline(project):
    path = project / "CLAUDE.md"
    path.write_text("no newline", encoding="utf-8")
    run("claude-code", "--write")
    run("claude-code", "--write", "--remove")
    assert path.read_text(encoding="utf-8").rstrip("\n") == "no newline"


def test_markdown_block_text_is_updated_in_place(project):
    path = project / "CLAUDE.md"
    old = f"before\n\n{init_cmd.BEGIN}\nold text\n{init_cmd.END}\n\nafter\n"
    path.write_text(old, encoding="utf-8")
    assert run("claude-code", "--write") == 0
    text = path.read_text(encoding="utf-8")
    assert text.startswith("before\n\n") and text.endswith("\n\nafter\n")
    assert "old text" not in text and "re-read the code" in text
    # a block in the middle comes out cleanly
    assert run("claude-code", "--write", "--remove") == 0
    assert path.read_text(encoding="utf-8") == "before\n\nafter\n"


@pytest.mark.parametrize(
    "broken",
    [
        f"{init_cmd.BEGIN}\nno end\n",
        f"{init_cmd.END}\nonly end\n",
        f"{init_cmd.END}\n{init_cmd.BEGIN}\nswapped\n",
        f"{init_cmd.BEGIN}\na\n{init_cmd.END}\n{init_cmd.BEGIN}\nb\n{init_cmd.END}\n",
    ],
)
def test_unbalanced_markers_are_refused(project, broken, capsys):
    path = project / "CLAUDE.md"
    path.write_text(broken, encoding="utf-8")
    assert run("claude-code", "--write") == 1
    assert path.read_text(encoding="utf-8") == broken
    assert run("claude-code", "--write", "--remove") == 1
    assert path.read_text(encoding="utf-8") == broken


def test_markdown_crlf_is_kept(project):
    path = project / "CLAUDE.md"
    path.write_bytes(b"# Rules\r\n\r\nBe kind.\r\n")
    run("claude-code", "--write")
    data = path.read_bytes()
    assert b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b"")
    run("claude-code", "--write", "--remove")
    assert path.read_bytes() == b"# Rules\r\n\r\nBe kind.\r\n"


def test_mdc_and_windsurf_rule_have_front_matter(project):
    run("cursor", "windsurf", "--write")
    mdc = (project / ".cursor/rules/cogni.mdc").read_text(encoding="utf-8")
    assert mdc.startswith("---\n") and "alwaysApply: true" in mdc
    rule = (project / ".windsurf/rules/cogni.md").read_text(encoding="utf-8")
    assert rule.startswith("---\ntrigger: always_on\n---\n")


def test_mdc_edited_by_hand_is_not_deleted_on_remove(project):
    run("cursor", "--write")
    path = project / ".cursor/rules/cogni.mdc"
    path.write_text(path.read_text(encoding="utf-8") + "\nMy own rule.\n", encoding="utf-8")
    run("cursor", "--write", "--remove")
    text = path.read_text(encoding="utf-8")
    assert "My own rule." in text and init_cmd.BEGIN not in text


def test_instruction_text_says_outdated_means_reread():
    text = init_cmd.INSTRUCTIONS
    assert "OUTDATED means the cited code changed" in text
    assert "does not mean the" in text and "re-read the code" in text
    for tool in ("recall", "remember", "update_memory", "forget"):
        assert f"`{tool}`" in text
    assert len(text.splitlines()) < 25


# -- files outside the project -------------------------------------------------------------------


def test_codex_prints_toml_and_does_not_touch_home(project, capsys):
    home = project.parent / "home"
    assert run("codex", "--write") == 0
    out = capsys.readouterr().out
    assert "[mcp_servers.cogni]" in out and 'command = "cogni"' in out and "--global" in out
    assert not (home / ".codex").exists()
    assert (project / "AGENTS.md").exists()


def test_codex_global_write_merge_and_remove(project):
    home = project.parent / "home"
    config = home / ".codex" / "config.toml"
    config.parent.mkdir()
    original = 'model = "o3"\n\n[mcp_servers.other]\ncommand = "npx"\nargs = ["-y", "x"]\n'
    config.write_text(original, encoding="utf-8")
    assert run("codex", "--write", "--global") == 0
    text = config.read_text(encoding="utf-8")
    assert text.startswith(original) and "[mcp_servers.cogni]" in text
    if init_cmd.tomllib:
        data = init_cmd.tomllib.loads(text)
        assert data["mcp_servers"]["cogni"] == {"command": "cogni", "args": ["mcp"]}
        assert data["mcp_servers"]["other"]["command"] == "npx"
    again = text
    assert run("codex", "--write", "--global") == 0
    assert config.read_text(encoding="utf-8") == again
    assert run("codex", "--write", "--global", "--remove") == 0
    assert config.read_text(encoding="utf-8") == original


def test_codex_global_fresh_round_trip(project):
    home = project.parent / "home"
    assert run("codex", "--write", "--global") == 0
    assert (home / ".codex" / "config.toml").exists()
    assert run("codex", "--write", "--global", "--remove") == 0
    assert not (home / ".codex" / "config.toml").exists()
    assert not (project / "AGENTS.md").exists()


def test_codex_hand_written_table_is_left_alone(project, capsys):
    home = project.parent / "home"
    config = home / ".codex" / "config.toml"
    config.parent.mkdir()
    mine = '[mcp_servers.cogni]\ncommand = "/x/cogni"\nargs = ["mcp"]\n'
    config.write_text(mine, encoding="utf-8")
    assert run("codex", "--write", "--global") == 0
    assert config.read_text(encoding="utf-8") == mine
    assert run("codex", "--write", "--global", "--remove") == 0
    assert config.read_text(encoding="utf-8") == mine


@pytest.mark.skipif(init_cmd.tomllib is None, reason="needs a TOML parser (Python 3.11+)")
def test_codex_malformed_toml_is_refused(project, capsys):
    home = project.parent / "home"
    config = home / ".codex" / "config.toml"
    config.parent.mkdir()
    config.write_text("model = \n[oops", encoding="utf-8")
    assert run("codex", "--write", "--global") == 1
    assert config.read_text(encoding="utf-8") == "model = \n[oops"
    assert "Merge this in by hand" in capsys.readouterr().out


def test_toml_windows_path_is_escaped():
    block = init_cmd.toml_block("C:\\Users\\me\\cogni.exe", ["mcp"])
    assert 'command = "C:\\\\Users\\\\me\\\\cogni.exe"' in block
    if init_cmd.tomllib:
        data = init_cmd.tomllib.loads(block)
        assert data["mcp_servers"]["cogni"]["command"] == "C:\\Users\\me\\cogni.exe"


def test_windsurf_and_zed_global(project):
    home = project.parent / "home"
    assert run("windsurf", "zed", "--write", "--global") == 0
    wind = json.loads((home / ".codeium/windsurf/mcp_config.json").read_text(encoding="utf-8"))
    assert wind["mcpServers"]["cogni"]["command"] == "cogni"
    zed = json.loads((home / ".config/zed/settings.json").read_text(encoding="utf-8"))
    assert zed["context_servers"]["cogni"] == {"command": "cogni", "args": ["mcp"], "env": {}}
    assert run("windsurf", "zed", "--write", "--global", "--remove") == 0
    assert not (home / ".codeium/windsurf/mcp_config.json").exists()
    assert not (home / ".config/zed/settings.json").exists()


def test_zed_settings_with_comments_print_the_snippet(project, capsys):
    home = project.parent / "home"
    settings = home / ".config/zed/settings.json"
    settings.parent.mkdir(parents=True)
    raw = '// Zed settings\n{\n  "theme": "One Dark",\n}\n'
    settings.write_text(raw, encoding="utf-8")
    assert run("zed", "--write", "--global") == 1
    assert settings.read_text(encoding="utf-8") == raw
    assert '"context_servers"' in capsys.readouterr().out


# -- all, list, errors, safety ---------------------------------------------------------------


def test_all_agents_and_remove_all(project):
    before = tree(project)
    assert run("--all", "--write") == 0
    files = snapshot(project)
    assert {".mcp.json", ".cursor/mcp.json", ".vscode/mcp.json", ".gemini/settings.json"} <= set(
        files
    )
    assert files["AGENTS.md"].decode().count(init_cmd.BEGIN) == 1  # codex and zed share it
    assert not (project.parent / "home" / ".codex").exists()
    assert run("--all", "--write", "--remove") == 0
    assert tree(project) == before


def test_list_names_every_agent_and_what_is_unverified(project, capsys):
    assert run("--list") == 0
    out = capsys.readouterr().out
    for name in ALL_AGENTS:
        assert name in out
    assert "unverified" in out and "Cursor" in out
    assert tree(project) == set()


def test_every_agent_documents_what_is_unverified():
    for agent in init_cmd.AGENTS.values():
        assert agent.verified and agent.unverified


def test_usage_errors(project, capsys):
    assert run() == 2
    assert run("nope") == 2
    assert "unknown agent nope" in capsys.readouterr().err


def test_no_project_is_an_error(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "plain"
    folder.mkdir()
    monkeypatch.chdir(folder)
    monkeypatch.setenv("HOME", str(tmp_path / "nowhere"))
    assert run("claude-code", "--write") == 2
    assert "no project found" in capsys.readouterr().err
    assert not (folder / ".mcp.json").exists()
    assert run("claude-code", "--write", "--root", str(folder)) == 0
    assert (folder / ".mcp.json").exists()


def test_root_flag_and_subfolder(project, monkeypatch):
    sub = project / "src" / "deep"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)
    assert run("claude-code", "--write") == 0
    assert (project / ".mcp.json").exists() and not (sub / ".mcp.json").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks")
def test_symlink_leading_outside_the_project_is_refused(project, tmp_path, capsys):
    outside = tmp_path / "dotfiles"
    outside.mkdir()
    (outside / "mcp.json").write_text("{}", encoding="utf-8")
    os.symlink(outside / "mcp.json", project / ".mcp.json")
    assert run("claude-code", "--write") == 1
    assert (outside / "mcp.json").read_text(encoding="utf-8") == "{}"
    assert "outside the project" in capsys.readouterr().out


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no POSIX permission bits")
def test_file_mode_is_kept(project):
    path = project / ".mcp.json"
    path.write_text("{}", encoding="utf-8")
    path.chmod(0o640)
    run("claude-code", "--write")
    assert path.stat().st_mode & 0o777 == 0o640


def test_unreadable_target_is_a_refusal_not_a_crash(project, capsys):
    (project / ".mcp.json").mkdir()
    assert run("claude-code", "--write") == 1
    assert "refused" in capsys.readouterr().out
    (project / ".mcp.json").rmdir()
    (project / ".mcp.json").write_bytes(b"\xff\xfe\x00")
    assert run("claude-code", "--write") == 1


# -- Python 3.10 has no TOML parser: the fallbacks ------------------------------------------------


@pytest.mark.parametrize(
    "hand",
    [
        '[mcp_servers.cogni]\ncommand = "x"\n',
        'mcp_servers.cogni.command = "x"\n',
        '[mcp_servers."cogni"]\ncommand = "x"\n',
    ],
)
def test_toml_without_a_parser_still_spots_a_hand_written_table(project, monkeypatch, hand):
    monkeypatch.setattr(init_cmd, "tomllib", None)
    home = project.parent / "home"
    config = home / ".codex" / "config.toml"
    config.parent.mkdir()
    config.write_text(hand, encoding="utf-8")
    assert run("codex", "--write", "--global") == 0
    assert config.read_text(encoding="utf-8") == hand


def test_toml_without_a_parser_round_trip(project, monkeypatch):
    monkeypatch.setattr(init_cmd, "tomllib", None)
    home = project.parent / "home"
    config = home / ".codex" / "config.toml"
    config.parent.mkdir()
    original = "model = 'o3'\n[mcp_servers.other]\ncommand = 'x'\n"
    config.write_text(original, encoding="utf-8")
    assert run("codex", "--write", "--global") == 0
    assert "[mcp_servers.cogni]" in config.read_text(encoding="utf-8")
    assert run("codex", "--write", "--global", "--remove") == 0
    assert config.read_text(encoding="utf-8") == original


# -- formats checked against the vendors' documentation (2026-12-14) ---------------------------


def test_documented_key_names_per_agent(project):
    """Root keys and stdio fields as the vendors' pages give them (see docs/INTEGRATIONS.md)."""
    assert run("--all", "--write", "--global") == 0
    home = project.parent / "home"
    plain = {"command": "cogni", "args": ["mcp"]}
    typed = {"type": "stdio", **plain}

    def entry(path: Path, key: str) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))[key]["cogni"]

    assert entry(project / ".mcp.json", "mcpServers") == plain  # Claude Code: no type
    assert entry(project / ".cursor/mcp.json", "mcpServers") == plain
    assert entry(project / ".vscode/mcp.json", "servers") == typed  # Local harness: type
    assert entry(project / ".gemini/settings.json", "mcpServers") == plain
    assert entry(home / ".codeium/windsurf/mcp_config.json", "mcpServers") == plain
    assert entry(home / ".config/zed/settings.json", "context_servers") == {**plain, "env": {}}
    toml = (home / ".codex/config.toml").read_text(encoding="utf-8")
    assert '[mcp_servers.cogni]\ncommand = "cogni"\nargs = ["mcp"]' in toml


@pytest.mark.parametrize("first", [["claude-code", "vscode"], ["vscode", "claude-code"]])
def test_claude_code_and_vscode_share_the_root_mcp_json(project, first, capsys):
    assert run(*first, "--write") == 0
    data = json.loads((project / ".mcp.json").read_text(encoding="utf-8"))
    assert list(data["mcpServers"]) == ["cogni"]
    assert "different 'cogni' entry" not in capsys.readouterr().out
    assert run(*first, "--write") == 0
    assert run(*first, "--write", "--remove") == 0
    assert not (project / ".mcp.json").exists()


def test_vscode_keeps_an_existing_untyped_root_entry(project, capsys):
    assert run("claude-code", "--write") == 0
    before = snapshot(project)
    capsys.readouterr()
    assert run("vscode", "--write") == 0
    assert snapshot(project)[".mcp.json"] == before[".mcp.json"]
    assert "already configured" in capsys.readouterr().out


def test_new_claude_md_imports_an_existing_agents_md(project):
    (project / "AGENTS.md").write_text("# Team rules\n\nUse tabs.\n", encoding="utf-8")
    assert run("claude-code", "--write") == 0
    text = (project / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.startswith("@AGENTS.md\n\n" + init_cmd.BEGIN)
    assert run("claude-code", "--write") == 0  # idempotent
    assert (project / "CLAUDE.md").read_text(encoding="utf-8") == text
    assert run("claude-code", "--write", "--remove") == 0
    assert not (project / "CLAUDE.md").exists()
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == "# Team rules\n\nUse tabs.\n"


def test_claude_md_imports_the_agents_md_that_the_same_run_creates(project):
    before = tree(project)
    assert run("codex", "claude-code", "--write") == 0
    assert (project / "CLAUDE.md").read_text(encoding="utf-8").startswith("@AGENTS.md\n\n")
    assert run("codex", "claude-code", "--write", "--remove") == 0
    assert tree(project) == before


def test_existing_claude_md_gets_no_import(project):
    (project / "AGENTS.md").write_text("rules\n", encoding="utf-8")
    (project / "CLAUDE.md").write_text("# Mine\n", encoding="utf-8")
    assert run("claude-code", "--write") == 0
    assert "@AGENTS.md" not in (project / "CLAUDE.md").read_text(encoding="utf-8")


def test_claude_md_without_agents_md_has_no_import(project):
    assert run("claude-code", "--write") == 0
    assert "@AGENTS.md" not in (project / "CLAUDE.md").read_text(encoding="utf-8")


def test_zed_warns_when_an_earlier_rules_file_hides_agents_md(project, capsys):
    (project / ".rules").write_text("be brief\n", encoding="utf-8")
    assert run("zed") == 0
    out = capsys.readouterr().out
    assert "note: Zed reads .rules and ignores AGENTS.md" in out
    capsys.readouterr()
    (project / ".rules").unlink()
    assert run("zed") == 0
    assert "note:" not in capsys.readouterr().out


def test_levels_and_hooks_are_listed(project, capsys):
    levels = {name: agent.level for name, agent in init_cmd.AGENTS.items()}
    assert {n for n, v in levels.items() if v == "unverified"} == {"cursor", "windsurf"}
    assert run("--list") == 0
    out = capsys.readouterr().out
    assert out.count("hooks:") == len(ALL_AGENTS)
    assert "never installs hooks" in out
