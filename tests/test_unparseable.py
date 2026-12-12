"""A file that this Python cannot parse says nothing about the memory citing it.

Two causes look the same from here: an edit broke the file, or it uses syntax newer
than the Python doing the checking (a memory made on 3.14, checked on 3.11). Neither
is evidence that the cited code changed, so neither may report OUTDATED.
"""

import ast
import asyncio
import json

import pytest

from cogni import detectors, evidence, render, server
from cogni.cli import main
from cogni.store import CogniError, Store

GOOD = "def f[T](x: T, retries=3):\n    return x\n"  # PEP 695, valid from Python 3.12
PLAIN = "def f(x, retries=3):\n    return x\n"
BROKEN = "def f(x, retries=3:\n    return x\n"
NEWER_SYNTAX = ("def f[T]", 'f"{d["k"]}"')


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    return Store()


@pytest.fixture
def old_python(monkeypatch):
    """Pretend to be Python 3.11, which cannot read the newer syntax above."""
    real = evidence.parse

    def parse(source):
        return None if any(marker in source for marker in NEWER_SYNTAX) else real(source)

    monkeypatch.setattr(evidence, "parse", parse)
    monkeypatch.setattr(evidence, "running_python", lambda: (3, 11))


def write(store, text, name="a.py"):
    (store.root / name).write_text(text)


def written_on(store, memory, version):
    """Make the memory look as if it had been written under another Python."""
    for anchor in memory.anchors:
        anchor.python = version
    store._save(memory)


def verdict_of(store, memory):
    return store.verify(store.get(memory.id)).verdicts[0]


# --- a file broken by an edit ---------------------------------------------


def test_a_syntax_error_is_unchecked_not_outdated(store):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    write(store, BROKEN)
    item = store.verify(store.get(memory.id))
    assert item.status == "unparsed"
    assert not item.outdated
    verdict = item.verdicts[0]
    assert not verdict.trusted
    assert verdict.lost == ()  # nothing is reported as "no longer found"
    assert "does not parse" in verdict.note
    assert "line 1" in verdict.note  # where Python gave up
    assert "syntax error" in verdict.note


def test_the_output_says_the_file_does_not_parse(store):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    write(store, BROKEN)
    text = render.checked(store.verify(store.get(memory.id)), store.tree())
    assert text.startswith(f"[{memory.id}] UNCHECKED: the cited file cannot be parsed")
    assert "OUTDATED" not in text
    assert "no longer found" not in text
    assert "a.py does not parse under Python" in text
    assert "retries=3" in text  # what the memory said, for the reader to compare


def test_a_file_that_parses_again_is_verified_again(store):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    write(store, BROKEN)
    assert store.verify(store.get(memory.id)).status == "unparsed"
    write(store, PLAIN)
    assert store.verify(store.get(memory.id)).status == "verified"


def test_a_change_to_a_file_that_parses_is_still_outdated(store):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    write(store, PLAIN.replace("retries=3", "retries=5"))
    assert store.verify(store.get(memory.id)).status == "changed"


def test_the_benchmark_detector_still_flags_an_unreadable_file(store):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    write(store, BROKEN)
    # Unchecked is not trusted: the benchmark counts it as flagged, as before.
    assert detectors.cogni(memory.anchors[0], store.tree()) is True


# --- a file written in syntax newer than this Python ------------------------


def test_a_memory_from_a_newer_python_is_not_outdated_here(store, old_python):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    written_on(store, memory, "3.14")
    write(store, GOOD)
    item = store.verify(store.get(memory.id))
    assert item.status == "unparsed"
    assert not item.outdated
    note = item.verdicts[0].note
    assert "cannot be parsed by this Python (3.11)" in note
    assert "written under Python 3.14" in note
    assert "newer syntax" in note
    assert "cite line numbers" in note


def test_newer_syntax_cannot_be_cited_by_name_on_an_older_python(store, old_python):
    write(store, GOOD)
    with pytest.raises(CogniError, match="cite line numbers"):
        store.remember("retries default to 3", ["a.py::f(retries)"])
    memory = store.remember("retries default to 3", ["a.py:1-2"])  # text only, with a warning
    assert "Warning: a.py does not parse under Python 3.11" in render.saved(memory)


def test_the_same_memory_is_verified_on_the_python_that_wrote_it(store):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    written_on(store, memory, "3.14")
    write(store, PLAIN)
    assert store.verify(store.get(memory.id)).status == "verified"


@pytest.mark.parametrize(
    "source",
    ['d = {"k": 1}\nf"{d["k"]}"\n', "def f[T](x: T):\n    pass\n"],
    ids=["nested-quote f-string", "PEP 695"],
)
def test_nothing_in_the_message_depends_on_which_syntax_it_was(store, old_python, source):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    written_on(store, memory, "3.14")
    write(store, PLAIN + source)
    item = store.verify(store.get(memory.id))
    assert item.status == "unparsed"
    assert "Python 3.14 or newer" in item.verdicts[0].note


def test_a_memory_from_an_older_python_gets_the_generic_message(store, old_python):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    written_on(store, memory, "3.9")
    write(store, GOOD)
    note = verdict_of(store, memory).note
    assert "does not parse under Python 3.11" in note
    assert "syntax error" in note and "newer than this Python" in note


def test_a_memory_that_did_not_record_a_version_still_works(store, old_python):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    written_on(store, memory, "")  # a memory saved before versions were recorded
    write(store, GOOD)
    verdict = verdict_of(store, memory)
    assert verdict.status == "unparsed"
    assert "does not parse under Python 3.11" in verdict.note


def test_real_newer_syntax_on_this_interpreter(store):
    """PEP 758 (`except A, B:` without brackets) needs 3.14."""
    source = "try:\n    pass\nexcept ValueError, TypeError:\n    pass\n"
    try:
        ast.parse(source)
    except SyntaxError:
        pass
    else:
        pytest.skip("this Python can already read it")
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    written_on(store, memory, "3.14")
    write(store, PLAIN + source)
    item = store.verify(store.get(memory.id))
    assert item.status == "unparsed"
    assert "written under Python 3.14" in item.verdicts[0].note


# --- several citations, and the files they depend on ----------------------


def test_a_real_change_outranks_an_unreadable_file(store):
    write(store, PLAIN)
    write(store, "LIMIT = 1\n", "b.py")
    memory = store.remember("both", ["a.py::f(retries)", "b.py::LIMIT"])
    write(store, BROKEN)
    write(store, "LIMIT = 2\n", "b.py")
    item = store.verify(store.get(memory.id))
    assert item.status == "changed"
    assert [v.status for v in item.verdicts] == ["unparsed", "changed"]
    text = render.checked(item, store.tree())
    assert "OUTDATED" in text and "does not parse" in text


def test_one_unreadable_file_makes_the_whole_memory_unchecked(store):
    write(store, PLAIN)
    write(store, "LIMIT = 1\n", "b.py")
    memory = store.remember("both", ["a.py::f(retries)", "b.py::LIMIT"])
    write(store, BROKEN)
    item = store.verify(store.get(memory.id))
    assert item.status == "unparsed"
    assert [v.status for v in item.verdicts] == ["unparsed", "verified"]


def test_a_constant_in_an_unreadable_file_is_unchecked_not_changed(store):
    write(store, "TIMEOUT = 30\n", "config.py")
    write(store, "from config import TIMEOUT\n\n\ndef get(t=TIMEOUT):\n    return t\n")
    memory = store.remember("get uses the default timeout", ["a.py::get(t)"])
    assert memory.anchors[0].deps  # the cited default reads a constant from config.py
    write(store, "TIMEOUT = 30\nclass (:\n", "config.py")
    item = store.verify(store.get(memory.id))
    assert item.status == "unparsed"
    assert "config.py" in item.verdicts[0].note
    assert "does not parse" in item.verdicts[0].note
    write(store, "TIMEOUT = 31\n", "config.py")  # readable again, and really different
    assert store.verify(store.get(memory.id)).status == "changed"


# --- remembering, updating and confirming ----------------------------------


def test_citing_lines_of_an_unreadable_file_works_with_a_warning(store):
    write(store, BROKEN)
    memory = store.remember("retries default to 3", ["a.py:1-2"])
    message = render.saved(memory)
    assert "Warning: a.py does not parse" in message
    assert "checked as plain text only" in message
    assert memory.anchors[0].facts == []
    assert memory.anchors[0].python == ""  # nothing was read, so no version to record
    assert "Warning" not in json.dumps(memory.to_dict())  # warnings are not stored
    # It is a plain-text memory from now on: found while the text is there...
    assert store.verify(store.get(memory.id)).status == "verified"
    write(store, BROKEN.replace("retries=3", "retries=5"))
    assert store.verify(store.get(memory.id)).status == "changed"


def test_citing_a_name_in_an_unreadable_file_is_refused_clearly(store):
    write(store, BROKEN)
    with pytest.raises(CogniError) as caught:
        store.remember("retries default to 3", ["a.py::f(retries)"])
    message = str(caught.value)
    assert "does not parse under Python" in message
    assert "cite line numbers" in message
    assert not list(store.folder.glob("*.json"))


def test_a_readable_file_gives_no_warning_and_records_the_version(store):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py:1-2"])
    assert memory.warnings == []
    assert "Warning" not in render.saved(memory)
    assert memory.anchors[0].python == evidence.python_label()
    assert json.loads(next(store.folder.glob("*.json")).read_text())["anchors"][0]["python"]


def test_a_memory_written_before_versions_were_recorded_still_loads(store):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    path = store.folder / f"{memory.id}.json"
    data = json.loads(path.read_text())
    del data["anchors"][0]["python"]
    path.write_text(json.dumps(data))
    assert store.get(memory.id).anchors[0].python == ""
    assert store.verify(store.get(memory.id)).status == "verified"


def test_confirming_an_unreadable_memory_says_why_not(store):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    write(store, BROKEN)
    with pytest.raises(CogniError) as caught:
        store.confirm(memory.id)
    assert "does not parse" in str(caught.value)
    assert "has changed" not in str(caught.value)
    assert store.get(memory.id).anchors == memory.anchors  # nothing was lost


def test_updating_with_line_numbers_records_a_plain_text_memory(store):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    write(store, BROKEN)
    updated = store.update(memory.id, "retries default to 3", ["a.py:1-2"])
    assert any("does not parse" in w for w in updated.warnings)
    assert "Warning" in render.saved(updated)
    assert store.verify(store.get(memory.id)).status == "verified"


# --- every way of reading the result ---------------------------------------


def run(capsys, *args):
    code = main(list(args))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_the_command_line_summary_counts_it_separately(store, capsys):
    write(store, PLAIN)
    write(store, "LIMIT = 1\n", "b.py")
    store.remember("retries default to 3", ["a.py::f(retries)"])
    store.remember("limit is 1", ["b.py::LIMIT"])
    store.remember("no code here")
    write(store, BROKEN)
    code, out, _ = run(capsys, "check")
    assert code == 0  # nothing is known to be outdated
    assert (
        "3 memories: 1 verified, 0 outdated, 1 cite no code, 1 unchecked (file does not parse)."
        in out
    )
    assert "UNCHECKED: the cited file cannot be parsed" in out
    assert "does not parse" in out
    assert "OUTDATED" not in out


def test_the_summary_is_unchanged_when_every_file_parses(store, capsys):
    write(store, PLAIN)
    store.remember("retries default to 3", ["a.py::f(retries)"])
    _, out, _ = run(capsys, "check")
    assert out.strip() == "1 memory: 1 verified, 0 outdated, 0 cite no code."


def test_a_real_change_still_fails_the_check_beside_an_unreadable_file(store, capsys):
    write(store, PLAIN)
    write(store, "LIMIT = 1\n", "b.py")
    store.remember("retries default to 3", ["a.py::f(retries)"])
    store.remember("limit is 1", ["b.py::LIMIT"])
    write(store, BROKEN)
    write(store, "LIMIT = 2\n", "b.py")
    code, out, _ = run(capsys, "check")
    assert code == 1
    assert "1 outdated" in out and "1 unchecked (file does not parse)" in out


def test_json_reports_the_status_and_the_reason(store, capsys):
    write(store, PLAIN)
    store.remember("retries default to 3", ["a.py::f(retries)"])
    write(store, BROKEN)
    code, out, _ = run(capsys, "check", "--json")
    assert code == 0
    [item] = json.loads(out)
    assert item["status"] == "unparsed"
    [evidence_] = item["evidence"]
    assert evidence_["status"] == "unparsed"
    assert len(evidence_["reasons"]) == 1
    assert evidence_["reasons"][0].startswith("a.py does not parse under Python")


def test_recall_on_the_command_line(store, capsys):
    write(store, PLAIN)
    store.remember("retries default to 3", ["a.py::f(retries)"])
    write(store, BROKEN)
    _, out, _ = run(capsys, "recall", "retries")
    assert "UNCHECKED: the cited file cannot be parsed" in out
    assert "OUTDATED" not in out


def test_an_old_python_message_reaches_the_command_line(store, capsys, old_python):
    write(store, PLAIN)
    memory = store.remember("retries default to 3", ["a.py::f(retries)"])
    written_on(store, memory, "3.14")
    write(store, GOOD)
    _, out, _ = run(capsys, "check")
    assert "cannot be parsed by this Python (3.11)" in out
    assert "OUTDATED" not in out
    assert "no longer found" not in out


def text_of(result):
    if hasattr(result, "content"):  # MCP SDK 2.x
        return result.content[0].text
    result = result[0] if isinstance(result, tuple) else result  # MCP SDK 1.x
    return result[0].text


def test_the_mcp_tools_report_it(store):
    write(store, PLAIN)
    tools = server.build(store)

    def call(name, **arguments):
        return text_of(asyncio.run(tools.call_tool(name, arguments)))

    saved = call("remember", text="retries default to 3", citations=["a.py::f(retries)"])
    assert "Warning" not in saved
    write(store, BROKEN)
    recalled = call("recall", query="retries")
    assert "UNCHECKED: the cited file cannot be parsed" in recalled
    assert "OUTDATED" not in recalled
    warned = call("remember", text="again", citations=["a.py:1-2"])
    assert "Warning: a.py does not parse" in warned
    assert "UNCHECKED" in server.INSTRUCTIONS
