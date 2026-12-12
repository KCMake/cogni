"""The TypeScript census, on a small synthetic repository (needs Node.js and `typescript`)."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

NODE_PATH = os.environ.get("NODE_PATH") or "/opt/npm-tools/node_modules"


def have_typescript() -> bool:
    if not shutil.which("node"):
        return False
    probe = subprocess.run(
        ["node", "-e", "require('typescript')"],
        env={**os.environ, "NODE_PATH": NODE_PATH},
        capture_output=True,
    )
    return probe.returncode == 0


pytestmark = pytest.mark.skipif(not have_typescript(), reason="needs node and typescript")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bench" / "agents"))

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]


def run(repo: Path, *args: str) -> None:
    subprocess.run([*GIT, "-C", str(repo), *args], check=True, capture_output=True)


def write(repo: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)


@pytest.fixture(scope="module")
def repo(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("tsrepo")
    run(path, "init", "-q", "-b", "main")
    api = (
        'import { TIMEOUT, LIMIT } from "./consts";\n'
        'import { RETRIES } from "./reexport";\n\n'
        "export function fetchIt(url: string, timeout = TIMEOUT, retries = RETRIES) {\n"
        "  return [url, timeout, retries];\n}\n\n"
        "export class Page {\n  go(n: number, limit = LIMIT) {\n    return [n, limit];\n  }\n}\n"
        "const LOCAL = 3;\nexport function local(x = LOCAL) {\n  return x;\n}\n"
    )
    write(
        path,
        {
            "src/consts.ts": "export const TIMEOUT = 30;\nexport const LIMIT = 5;\n"
            "export const RETRIES = 2;\n",
            "src/reexport.ts": 'export { RETRIES } from "./consts";\n',
            "src/api.ts": api,
        },
    )
    run(path, "add", "-A")
    run(path, "commit", "-q", "-m", "old")
    write(
        path,
        {
            "src/consts.ts": "export const TIMEOUT = 60;\nexport const LIMIT = 5;\n"
            "export const RETRIES = 3;\n"
        },
    )
    run(path, "add", "-A")
    run(path, "commit", "-q", "-m", "new")
    return path


def test_census_counts_stale_cross_file_defaults(repo, tmp_path, monkeypatch):
    monkeypatch.setenv("NODE_PATH", NODE_PATH)
    import ts_census

    row = ts_census.census_world(repo, 1)["families"]["default"]
    # timeout, retries (through a re-export) and limit are cross-file; local is not
    assert row["facts"] == 3
    assert (row["stale"], row["pass"], row["pass_stale"]) == (2, 3, 2)
    assert row["pass_stale_capped"] == 2  # both sit in src/api.ts: the cap is two per file
    assert row["pass_stale_constants"] == 2  # TIMEOUT and RETRIES


def test_census_command_writes_a_deterministic_file(repo, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NODE_PATH", NODE_PATH)
    import ts_census

    out = tmp_path / "ts.json"
    ts_census.main(["--repo", str(repo), "--gap", "1", "--out", str(out)])
    first = out.read_text()
    ts_census.main(["--repo", str(repo), "--gap", "1", "--out", str(out)])
    assert out.read_text() == first
    assert json.loads(first)["totals"]["default"]["pass_stale"] == 2
    capsys.readouterr()
