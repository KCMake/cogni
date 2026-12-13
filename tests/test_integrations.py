"""The CI files are data, so test what can be tested without GitHub: that they parse and say
what docs/INTEGRATIONS.md says. (Schema validation and a real run are manual steps.)"""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "INTEGRATIONS.md"


def load(name):
    return yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))


def test_pre_commit_hook_definition():
    [hook] = load(".pre-commit-hooks.yaml")
    assert hook["id"] == "cogni-check"
    assert hook["entry"] == "cogni check --strict"
    assert hook["language"] == "python"
    assert hook["pass_filenames"] is False and hook["always_run"] is True
    assert {"name", "description"} <= set(hook)


def test_action_inputs_and_steps():
    action = load("action.yml")
    inputs = action["inputs"]
    assert inputs["python-version"]["default"] == "3.12"
    assert inputs["strict"]["default"] == "true"
    assert inputs["format"]["default"] == "github"
    assert action["runs"]["using"] == "composite"
    steps = action["runs"]["steps"]
    assert steps[0]["uses"].startswith("actions/setup-python@")
    assert steps[0]["with"]["python-version"] == "${{ inputs.python-version }}"
    for step in steps[1:]:
        assert step["shell"] == "bash"
        # inputs reach the script as environment variables, never as text in the script
        assert "inputs." not in step["run"] and "github." not in step["run"]
    assert "cogni" in steps[-1]["run"] and "--format" in steps[-1]["run"]


@pytest.mark.skipif(sys.platform == "win32", reason="runs the action's bash script")
@pytest.mark.parametrize(
    ("value", "strict"),
    [("true", True), ("True", True), ("TRUE", True), ("1", True), ("yes", True), ("Yes", True)]
    + [("false", False), ("False", False), ("0", False), ("no", False), ("", False)],
)
def test_the_strict_input_is_read_case_insensitively(tmp_path, value, strict):
    script = load("action.yml")["runs"]["steps"][-1]["run"]
    fake = tmp_path / "bin" / "cogni"
    fake.parent.mkdir()
    fake.write_text('#!/bin/sh\necho "$@"\n')
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}"}
    env |= {"COGNI_FORMAT": "github", "COGNI_STRICT": value}
    done = subprocess.run(
        ["bash", "-c", script], env=env, capture_output=True, text=True, check=True
    )
    assert done.stdout.split() == ["check", "--format", "github"] + (["--strict"] if strict else [])


def test_documented_yaml_parses_and_names_this_action():
    text = DOC.read_text(encoding="utf-8")
    blocks = re.findall(r"```yaml\n(.*?)```", text, re.S)
    assert len(blocks) >= 3
    for block in blocks:
        yaml.safe_load(block)
    assert any("uses: KCMake/cogni@" in block for block in blocks)
    config = next(yaml.safe_load(b) for b in blocks if b.lstrip().startswith("# .pre-commit"))
    hooks = config["repos"][0]["hooks"]
    assert hooks == [{"id": "cogni-check"}]
    assert config["repos"][0]["repo"] == "https://github.com/KCMake/cogni"
