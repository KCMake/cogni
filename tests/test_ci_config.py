"""The CI file and pyproject.toml must agree about the lowest supported dependencies."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def lower_bound(package: str) -> str:
    match = re.search(rf'"{re.escape(package)}>=([0-9][^,"]*)', PYPROJECT)
    assert match, f"no lower bound for {package} in pyproject.toml"
    return match.group(1)


def test_the_minimum_job_installs_the_lowest_versions_pyproject_allows():
    # tree-sitter's bound is "0.25", which means 0.25.0
    mcp = lower_bound("mcp")
    tree_sitter = lower_bound("tree-sitter")
    if tree_sitter.count(".") == 1:
        tree_sitter += ".0"
    assert f'pip install "mcp=={mcp}" "tree-sitter=={tree_sitter}"' in CI


def test_the_package_does_not_claim_an_os_independence_ci_does_not_show():
    assert "OS Independent" not in PYPROJECT
    # every operating system listed has a CI leg that must pass (Windows is experimental)
    for classifier, runner in (("MacOS", "macos-latest"), ("POSIX :: Linux", "ubuntu-latest")):
        assert f'"Operating System :: {classifier}"' in PYPROJECT
        assert runner in CI
    assert "Operating System :: Microsoft" not in PYPROJECT


def test_macos_is_not_experimental():
    after = CI.split("- os: macos-latest\n", 1)[1].splitlines()
    assert after[0].strip().startswith("python:")
    assert (
        not after[1].strip().startswith("experimental")
    )  # the next line is a comment or the next leg
