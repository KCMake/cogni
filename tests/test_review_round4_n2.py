"""Round 4 review finding N2: the plugin's hook matcher must name every tool that hooks.py
handles, or the handler for that tool never runs."""

import json
from pathlib import Path

from cogni import hooks

ROOT = Path(__file__).resolve().parent.parent


def test_the_plugin_matcher_covers_every_edit_tool_the_hook_handles():
    data = json.loads((ROOT / "integrations/claude-code/hooks/hooks.json").read_text("utf-8"))
    matcher = data["hooks"]["PostToolUse"][0]["matcher"]
    assert set(matcher.split("|")) == hooks.EDIT_TOOLS


def test_the_documented_settings_snippet_uses_the_same_matcher():
    text = (ROOT / "docs/INTEGRATIONS.md").read_text("utf-8")
    assert '"matcher": "' + "|".join(["Edit", "Write", "MultiEdit", "NotebookEdit"]) + '"' in text
