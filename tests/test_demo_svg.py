"""docs/demo.svg is drawn from the real output of `cogni demo`; it must not drift."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _builder():
    spec = importlib.util.spec_from_file_location(
        "build_demo", ROOT / "playground" / "build_demo.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_demo_svg_matches_the_demo_output():
    committed = (ROOT / "docs" / "demo.svg").read_text()
    assert _builder().build() == committed, "run: python playground/build_demo.py"


def test_demo_svg_shows_both_verdicts():
    svg = (ROOT / "docs" / "demo.svg").read_text()
    assert "VERIFIED" in svg and "OUTDATED" in svg
    assert "<script" not in svg
