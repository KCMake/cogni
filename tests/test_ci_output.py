"""`cogni check --format github`: annotations for CI, and no way for stored text to forge one.

Memory files can arrive with a cloned repository. If one could end an annotation early or
start another, a pull request could plant fake errors, hide real ones, or (with
`::set-output`-style commands in older runners) change what a workflow does.
"""

import json
import re
import sys

import pytest

from cogni import ci
from cogni.cli import main
from cogni.store import Store

CODE = "MAX = 5\n\ndef take(wait=True):\n    return wait\n"
BROKEN = "def take(wait=True:\n    return wait\n"

HOSTILE = (
    "100% sure\n::error file=evil.py,line=1::pwned\r\n::warning::fake\n"
    "%0A%0D%25 ::stop-commands::token\n::add-mask::secret"
)
ANNOTATION = re.compile(r"^::(error|warning) ((?:\w+=[^,:\r\n]*,?)+)::([^\r\n]*)$")


def unescape(text):
    """What the Actions runner does with the data part (and, plus `:` `,`, with properties)."""
    return (
        text.replace("%0D", "\r")
        .replace("%0A", "\n")
        .replace("%3A", ":")
        .replace("%2C", ",")
        .replace("%25", "%")
    )


def annotations_in(out):
    """Every line of output must be an annotation or the one-line summary."""
    found = []
    for line in out.splitlines():
        if line.startswith("::"):
            match = ANNOTATION.match(line)
            assert match, f"malformed annotation: {line!r}"
            props = dict(p.split("=", 1) for p in match[2].split(","))
            found.append((match[1], props, match[3]))
        else:
            assert re.fullmatch(r"\d+ memor(y|ies): .*", line), f"unexpected line: {line!r}"
    assert "\r" not in out
    return found


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / "pool.py").write_text(CODE)
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run(capsys, *args):
    capsys.readouterr()
    code = main(["check", *args])
    return code, capsys.readouterr()


# --- escaping ---------------------------------------------------------------


def test_data_escaping_matches_the_actions_toolkit():
    assert ci.escape_data("50%\r\nnext") == "50%25%0D%0Anext"
    assert ci.escape_data("%0A") == "%250A"  # an escape sequence in the text stays text
    assert ci.escape_property("a:b,c\n%") == "a%3Ab%2Cc%0A%25"


def test_an_annotation_is_always_one_line():
    line = ci.annotation("error", HOSTILE, "a,b::c\n.py", 3, 5, title="t\n::error::x")
    assert "\n" not in line and "\r" not in line
    assert line.startswith("::error file=a%2Cb%3A%3Ac%0A.py,line=3,endLine=5,title=")
    assert "::" not in line[2 : line.index("::", 2)]  # nothing ends the properties early
    assert unescape(line.split("::", 2)[2]) == HOSTILE


def test_one_line_range_has_no_end_line():
    assert (
        ci.annotation("warning", "m", "a.py", 4, 4) == "::warning file=a.py,line=4,title=Cogni::m"
    )


# --- the command ------------------------------------------------------------


def test_outdated_memory_is_an_error_at_the_cited_file_and_line(repo, capsys):
    Store().remember("take waits by default", ["pool.py::take(wait)"])
    code, out = run(capsys, "--format", "github")
    assert code == 0 and annotations_in(out.out) == []
    (repo / "pool.py").write_text(CODE.replace("wait=True", "wait=False"))
    code, out = run(capsys, "--format", "github")
    assert code == 1
    [(level, props, message)] = annotations_in(out.out)
    assert level == "error"
    assert props["file"] == "pool.py" and props["line"] == "3"
    assert "take waits by default" in unescape(message)
    assert "1 outdated" in out.out


def test_hostile_memory_text_cannot_inject_annotations(repo, capsys):
    Store().remember(HOSTILE, ["pool.py::take(wait)"])
    (repo / "pool.py").write_text(CODE.replace("wait=True", "wait=False"))
    code, out = run(capsys, "--format", "github")
    assert code == 1
    found = annotations_in(out.out)  # also fails on any stray `::` line
    assert [level for level, _, _ in found] == ["error"]  # not three
    assert found[0][1]["file"] == "pool.py"
    message = unescape(found[0][2])
    assert "::error file=evil.py,line=1::pwned" in message  # present, but only as text
    assert "\n::stop-commands::" not in out.out
    assert sum(1 for line in out.out.splitlines() if line.startswith("::")) == 1


def test_hostile_stored_paths_and_facts_cannot_inject_annotations(repo, capsys):
    store = Store()
    memory = store.remember("take waits", ["pool.py::take(wait)"])
    file = store.folder / f"{memory.id}.json"
    data = json.loads(file.read_text())
    evil = "x.py,line=999,title=boom::\n::error file=y.py::injected\r%0A"
    data["anchors"][0]["path"] = evil.replace("\n", "").replace("\r", "")  # loading refuses these
    data["anchors"][0]["readable"] = {k: evil for k in data["anchors"][0]["readable"]}
    file.write_text(json.dumps(data))
    (repo / "pool.py").write_text("MAX = 5\n")  # take is gone from everywhere
    code, out = run(capsys, "--format", "github")
    assert code == 1
    found = annotations_in(out.out)
    assert len(found) == 1 and found[0][0] == "error"
    assert found[0][1]["line"] != "999" and found[0][1]["title"].startswith("Cogni")
    assert set(found[0][1]) <= {"file", "line", "endLine", "title"}


@pytest.mark.skipif(
    sys.platform == "win32", reason="Windows cannot create a file name with a newline or colons"
)
def test_a_hostile_file_name_in_the_damaged_list_is_escaped(repo, capsys):
    store = Store()
    store.remember("x", ["pool.py:1"])
    (store.folder / "bad,line=1::\n::error::boom.json").write_text("{")
    code, out = run(capsys, "--format", "github")
    assert code == 1
    found = annotations_in(out.out)
    assert [level for level, _, _ in found] == ["error"]
    assert "damaged" in found[0][1]["title"]


def test_unparsed_is_a_warning_and_an_error_with_strict(repo, capsys):
    Store().remember("take waits", ["pool.py::take(wait)"])
    (repo / "pool.py").write_text(BROKEN)
    code, out = run(capsys, "--format", "github")
    assert code == 0 and [lv for lv, _, _ in annotations_in(out.out)] == ["warning"]
    code, out = run(capsys, "--format", "github", "--strict")
    assert code == 1 and [lv for lv, _, _ in annotations_in(out.out)] == ["error"]


def test_paths_are_relative_to_the_folder_the_job_runs_in_without_a_workspace(
    repo, capsys, monkeypatch
):
    monkeypatch.delenv("GITHUB_WORKSPACE", raising=False)
    Store().remember("take waits", ["pool.py::take(wait)"])
    (repo / "pool.py").write_text(CODE.replace("wait=True", "wait=False"))
    (repo / "sub").mkdir()
    monkeypatch.chdir(repo / "sub")  # --root is the project, the job is in a subfolder
    code, out = run(capsys, "--format", "github")
    assert code == 1
    assert annotations_in(out.out)[0][1]["file"] == "pool.py"


def test_paths_are_relative_to_the_repository_root_when_the_job_runs_in_a_subfolder(
    tmp_path, capsys, monkeypatch
):
    """GitHub reads `file=` from the repository root, whatever `working-directory` is."""
    project = tmp_path / "work" / "services" / "api"
    project.mkdir(parents=True)
    (tmp_path / "work" / ".git").mkdir()
    (project / "pyproject.toml").write_text("")
    (project / "pool.py").write_text(CODE)
    monkeypatch.setenv("COGNI_ROOT", str(project))
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path / "work"))
    monkeypatch.chdir(project)  # the Action's working-directory
    store = Store()
    store.remember("take waits", ["pool.py::take(wait)"])
    (project / "pool.py").write_text(CODE.replace("wait=True", "wait=False"))
    (store.folder / "bad.json").write_text("{")
    code, out = run(capsys, "--format", "github")
    assert code == 1
    files = {props["file"] for _, props, _ in annotations_in(out.out)}
    assert files == {"services/api/pool.py", "services/api/.cogni/memories/bad.json"}


def test_a_workspace_that_is_a_symbolic_link_is_resolved(tmp_path, capsys, monkeypatch):
    real = tmp_path / "real"
    (real / ".git").mkdir(parents=True)
    (real / "app").mkdir()
    (real / "app" / "pool.py").write_text(CODE)
    link = tmp_path / "link"
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("cannot make symbolic links here")
    monkeypatch.setenv("COGNI_ROOT", str(real / "app"))
    monkeypatch.setenv("GITHUB_WORKSPACE", str(link))
    monkeypatch.chdir(real / "app")
    Store().remember("take waits", ["pool.py::take(wait)"])
    (real / "app" / "pool.py").write_text(CODE.replace("wait=True", "wait=False"))
    code, out = run(capsys, "--format", "github")
    assert code == 1
    assert annotations_in(out.out)[0][1]["file"] == "app/pool.py"


def test_a_file_outside_the_workspace_falls_back_to_the_current_folder(
    repo, tmp_path_factory, capsys, monkeypatch
):
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    monkeypatch.setenv("GITHUB_WORKSPACE", str(elsewhere))
    Store().remember("take waits", ["pool.py::take(wait)"])
    (repo / "pool.py").write_text(CODE.replace("wait=True", "wait=False"))
    code, out = run(capsys, "--format", "github")
    assert code == 1
    assert annotations_in(out.out)[0][1]["file"] == "pool.py"


def test_json_flag_and_format_json_are_the_same_and_text_is_unchanged(repo, capsys):
    Store().remember("take waits", ["pool.py::take(wait)"])
    (repo / "pool.py").write_text(CODE.replace("wait=True", "wait=False"))
    _, old = run(capsys, "--json")
    code, new = run(capsys, "--format", "json")
    assert code == 1 and old.out == new.out
    assert json.loads(new.out)[0]["status"] == "changed"
    _, text = run(capsys)
    _, explicit = run(capsys, "--format", "text")
    assert text.out == explicit.out and "OUTDATED" in text.out and "::" not in text.out


def test_unknown_format_is_a_usage_error(repo, capsys):
    with pytest.raises(SystemExit) as stop:
        main(["check", "--format", "xml"])
    assert stop.value.code == 2
