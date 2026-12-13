"""The committed playground must contain the current detector source."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_playground_is_rebuilt_after_detector_changes():
    page = (ROOT / "docs" / "playground.html").read_text()
    for name in ("evidence.py", "renames.py", "detectors.py"):
        embedded = json.dumps((ROOT / "src" / "cogni" / name).read_text()).replace("</", "<\\/")
        assert embedded in page, "run: python playground/build.py"
