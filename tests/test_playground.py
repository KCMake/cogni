"""The committed playground must contain the current detector source."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_playground_is_rebuilt_after_detector_changes():
    page = (ROOT / "docs" / "playground.html").read_text()
    for name in ("evidence.py", "renames.py", "detectors.py"):
        embedded = json.dumps((ROOT / "src" / "cogni" / name).read_text()).replace("</", "<\\/")
        assert embedded in page, "run: python playground/build.py"


def _build_module():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "playground_build", ROOT / "playground" / "build.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_replay_data_is_deterministic_and_matches_the_set4_report():
    build = _build_module()
    first, second = build.replay_data(), build.replay_data()
    assert first == second
    assert len(first["repos"]) == 19
    for by_horizon in first["grid"].values():
        for codes in by_horizon.values():
            assert len(codes) == build.REPLAY_SAMPLE
    # Set 4 headline (strict key, exact width, all projects, all horizons): Cogni caught 97.5%
    # of the Python outdated rows; pooled over every language and horizon it stays above 95%.
    stale = sum(p["stale"] for p in first["pooled"].values())
    caught = sum(p["cogni"][0] for p in first["pooled"].values())
    assert caught / stale > 0.95


def test_playground_page_embeds_the_replay():
    page = (ROOT / "docs" / "playground.html").read_text()
    assert "__REPLAY__" not in page and "Real history, replayed" in page
    assert json.dumps(_build_module().replay_data()["pooled"]) in page
