"""Round 4 review finding S2: the hook exits 0 and prints valid JSON or nothing, even when
the libraries behind it cannot be imported.

The command is run in a child process with an import blocked the way a broken install would
behave, using the same `python -m cogni hook ...` that hooks.json starts.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SRC = str(Path(__file__).resolve().parent.parent / "src")

BLOCK = """
import sys
for name in sys.argv[1].split(","):
    sys.modules[name] = None  # `import name` raises ImportError, like a missing wheel
sys.argv = ["cogni"] + sys.argv[2:]
import runpy
runpy.run_module("cogni", run_name="__main__", alter_sys=True)
"""


def run_blocked(blocked, *args, stdin=b"{}"):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("COGNI_", "CLAUDE_"))}
    return subprocess.run(
        [sys.executable, "-c", BLOCK, blocked, *args],
        input=stdin,
        capture_output=True,
        env={**env, "PYTHONPATH": SRC},
        timeout=60,
    )


@pytest.mark.parametrize(
    "blocked",
    ["tree_sitter", "cogni.store", "cogni.hooks", "cogni.evidence"],
)
@pytest.mark.parametrize("event", ["SessionStart", "PostToolUse", "UserPromptSubmit", ""])
def test_the_hook_exits_zero_when_an_import_fails(blocked, event):
    done = run_blocked(blocked, "hook", *([event] if event else []))
    assert done.returncode == 0, done.stderr.decode()
    out = done.stdout.decode()
    if out.strip():
        json.loads(out)  # empty, or one valid JSON object
    assert b"Traceback" not in done.stderr
    assert done.stderr  # one line saying what happened, so the failure is not silent


def test_importing_the_command_module_does_not_need_the_tree_libraries():
    code = (
        "import sys\nsys.modules['tree_sitter'] = None\n"
        "import cogni.cli\nprint('ok')\n"  # fails on ImportError if cli pulls them in
    )
    done = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        env={**os.environ, "PYTHONPATH": SRC},
        timeout=60,
    )
    assert done.returncode == 0 and done.stdout.strip() == b"ok", done.stderr.decode()


def test_other_commands_still_report_the_import_failure_normally():
    done = run_blocked("tree_sitter", "check")
    assert done.returncode != 0  # only the hook promises exit code 0
