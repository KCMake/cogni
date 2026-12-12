"""The runnable examples must keep working: they are the first thing a new user tries."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(shutil.which("git") is None, reason="the example builds a git repository")
def test_agent_session_example():
    env = {k: v for k, v in os.environ.items() if k not in ("COGNI_ROOT", "CLAUDE_PROJECT_DIR")}
    run = subprocess.run(
        [sys.executable, str(ROOT / "examples" / "agent_session.py")],
        capture_output=True,
        text=True,
        timeout=90,
        env=env,
        cwd=ROOT,  # not the temporary repository: the server must find it by itself
    )
    assert run.returncode == 0, run.stdout + run.stderr
    out = run.stdout
    assert "forget, recall, remember, update_memory" in out
    # Before the change: both memories check out.
    assert out.count("VERIFIED against the current code") >= 2
    # A changed constant is reported with the reason.
    assert "OUTDATED: the cited code changed" in out
    assert "no longer found: DEFAULT_TIMEOUT = 30" in out
    assert "it is now: DEFAULT_TIMEOUT = 5" in out
    # A deleted check above an unchanged line is a caution, not an outdated memory.
    assert "VERIFIED WITH A CAUTION" in out
    assert "no longer before it: if not user.is_admin" in out
    # After the agent updates the memory it is verified again, with the new wording.
    tail = out.split("--- 5.", 1)[1]
    assert "Client.get gives up after 5 seconds" in tail
    final = tail.rsplit("[agent] recall", 1)[1]
    assert "VERIFIED against the current code" in final
    assert "OUTDATED" not in final
    assert "Traceback" not in run.stderr
