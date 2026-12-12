"""More ways code around a cited statement can change while the statement stays
the same: an unconditional return or raise above it, a `try` that swallows its
errors, reordered decorators and base classes, changed class options.

These are cautions, not detections. A caution never changes whether a memory is
flagged; the last tests prove that against verdicts recorded before they existed."""

import json
from pathlib import Path

import pytest
from conftest import DictTree
from verdict_corpus import pairs, verdict_row

from cogni import render
from cogni.detectors import check
from cogni.evidence import Anchor, capture
from cogni.store import Store


def verdict(path, before, after, cited):
    line = next(i for i, text in enumerate(before.split("\n"), 1) if cited in text)
    anchor = capture(path, before, line, line, tree=DictTree({path: before}))
    anchor = Anchor.from_dict(anchor.to_dict())  # as it comes back from disk
    return check(anchor, DictTree({path: after}))


PY = "def f(u):\n    log(u)\n    db.delete(u.id)\n    return True\n"
TS = "function f(u) {\n  log(u)\n  db.delete(u.id)\n  return true\n}\n"


def edit(source, old, new):
    assert old in source
    return source.replace(old, new, 1)


# (a) code that can no longer run ---------------------------------------------------


@pytest.mark.parametrize(
    ("path", "before", "old", "new", "word"),
    [
        ("a.py", PY, "    db.delete", "    return\n    db.delete", "return"),
        ("a.py", PY, "    db.delete", "    return None\n    db.delete", "return"),
        ("a.py", PY, "    db.delete", "    raise RuntimeError('off')\n    db.delete", "raise"),
        ("a.ts", TS, "  db.delete", "  return\n  db.delete", "return"),
        ("a.ts", TS, "  db.delete", "  return false\n  db.delete", "return"),
        ("a.ts", TS, "  db.delete", "  throw new Error('off')\n  db.delete", "throw"),
    ],
)
def test_unconditional_exit_above_is_a_caution(path, before, old, new, word):
    result = verdict(path, before, edit(before, old, new), "db.delete")
    assert result.trusted
    assert len(result.cautions) == 1
    assert f"unconditional `{word}`" in result.cautions[0]
    assert "never run" in result.cautions[0]


@pytest.mark.parametrize(
    ("path", "before", "after", "word"),
    [
        (
            "a.py",
            "def f(xs):\n    for x in xs:\n        send(x)\n",
            "def f(xs):\n    for x in xs:\n        break\n        send(x)\n",
            "break",
        ),
        (
            "a.py",
            "def f(xs):\n    for x in xs:\n        send(x)\n",
            "def f(xs):\n    for x in xs:\n        continue\n        send(x)\n",
            "continue",
        ),
        (
            "a.ts",
            "function f(xs) {\n  for (const x of xs) {\n    send(x)\n  }\n}\n",
            "function f(xs) {\n  for (const x of xs) {\n    break\n    send(x)\n  }\n}\n",
            "break",
        ),
        (
            "a.ts",
            "function f(xs) {\n  for (const x of xs) {\n    send(x)\n  }\n}\n",
            "function f(xs) {\n  for (const x of xs) {\n    continue\n    send(x)\n  }\n}\n",
            "continue",
        ),
    ],
)
def test_break_and_continue_above_are_cautions(path, before, after, word):
    result = verdict(path, before, after, "send(x)")
    assert result.trusted
    assert [f"unconditional `{word}`" in c for c in result.cautions] == [True]


@pytest.mark.parametrize(
    ("path", "before", "old", "new"),
    [
        # moved a comment, reformatted
        ("a.py", PY, "    log(u)\n", "    # about to delete\n    log(u)\n"),
        ("a.py", PY, "    db.delete(u.id)", "    db.delete( u.id )  # gone"),
        ("a.ts", TS, "  log(u)\n", "  // about to delete\n  log(u)\n"),
        ("a.ts", TS, "  db.delete(u.id)", "  db.delete( u.id );"),
        # the exit is after the cited statement, not above it
        ("a.py", PY, "    return True", "    log(u)\n    return True"),
        ("a.ts", TS, "  return true", "  log(u)\n  return true"),
        # the exit is inside another function or another branch
        ("a.py", PY, "    log(u)\n", "    def inner():\n        return 1\n    log(u)\n"),
        ("a.py", PY, "    log(u)\n", "    for _ in u:\n        break\n    log(u)\n"),
        ("a.ts", TS, "  log(u)\n", "  const inner = () => {\n    return 1\n  }\n  log(u)\n"),
        ("a.ts", TS, "  log(u)\n", "  function inner() {\n    return 1\n  }\n  log(u)\n"),
    ],
)
def test_exits_that_do_not_cover_the_statement_are_not_cautions(path, before, old, new):
    after = edit(before, old, new)
    result = verdict(path, before, after, "db.delete")
    assert result.trusted and not result.cautions


def test_an_exit_in_an_earlier_if_body_does_not_cover_the_statement_after_the_if():
    before = "def f(u):\n    if u.x:\n        log(u)\n    db.delete(u.id)\n"
    after = "def f(u):\n    if u.x:\n        log(u)\n        return\n    db.delete(u.id)\n"
    result = verdict("a.py", before, after, "db.delete")
    # only the existing early-check caution: the `return` is not unconditional
    assert result.trusted and result.cautions == ("now before it: if u.x",)


def test_a_switch_case_break_does_not_reach_the_next_case():
    before = (
        "function f(k) {\n  switch (k) {\n    case 1:\n      a()\n    case 2:\n      b()\n  }\n}\n"
    )
    after = before.replace("      a()\n", "      a()\n      break\n")
    assert not verdict("a.ts", before, after, "b()").cautions


# (b) errors swallowed ---------------------------------------------------------------

WRAP = "    try:\n        db.delete(u.id)\n    {handler}\n"


@pytest.mark.parametrize(
    "handler",
    [
        "except Exception:\n        pass",
        "except:\n        pass",
        "except BaseException:\n        pass",
        "except Exception as e:\n        log(e)",
        "except (ValueError, Exception):\n        pass",
        "except Exception:\n        return None",
    ],
)
def test_python_swallowing_try_is_a_caution(handler):
    after = edit(PY, "    db.delete(u.id)\n", WRAP.format(handler=handler) + "\n")
    result = verdict("a.py", PY, after.replace("\n\n", "\n"), "db.delete")
    assert result.trusted
    assert len(result.cautions) == 1
    assert "swallows errors" in result.cautions[0]


def test_python_suppress_is_a_caution():
    after = edit(
        PY, "    db.delete(u.id)\n", "    with suppress(Exception):\n        db.delete(u.id)\n"
    )
    result = verdict("a.py", PY, after, "db.delete")
    assert result.trusted and "swallows errors" in result.cautions[0]


@pytest.mark.parametrize(
    "body",
    [
        "  try {\n    db.delete(u.id)\n  } catch {}\n",
        "  try {\n    db.delete(u.id)\n  } catch (e) {}\n",
        "  try {\n    db.delete(u.id)\n  } catch (e) {\n    console.log(e)\n  }\n",
        "  try {\n    db.delete(u.id)\n  } catch (e) {\n    return false\n  }\n",
    ],
)
def test_typescript_swallowing_catch_is_a_caution(body):
    after = edit(TS, "  db.delete(u.id)\n", body)
    result = verdict("a.ts", TS, after, "db.delete")
    assert result.trusted
    assert len(result.cautions) == 1
    assert "swallows errors" in result.cautions[0]


@pytest.mark.parametrize(
    ("path", "before", "after"),
    [
        # control: errors still reach the caller
        ("a.py", PY, WRAP.format(handler="except Exception:\n        raise")),
        ("a.py", PY, WRAP.format(handler="except Exception as e:\n        log(e)\n        raise")),
        ("a.py", PY, WRAP.format(handler="except Exception as e:\n        raise Oops() from e")),
        ("a.py", PY, WRAP.format(handler="finally:\n        log(u)")),
        ("a.py", PY, WRAP.format(handler="except KeyError:\n        pass")),  # a narrow handler
        (
            "a.ts",
            TS,
            "  try {\n    db.delete(u.id)\n  } catch (e) {\n    log(e)\n    throw e\n  }\n",
        ),
        ("a.ts", TS, "  try {\n    db.delete(u.id)\n  } finally {\n    log(u)\n  }\n"),
    ],
)
def test_try_that_lets_errors_through_is_not_a_caution(path, before, after):
    call = "    db.delete(u.id)\n" if path.endswith("py") else "  db.delete(u.id)\n"
    body = after.replace("\n\n", "\n")
    if path.endswith("py"):
        body += "\n" if not body.endswith("\n") else ""
    result = verdict(path, before, edit(before, call, body), "db.delete")
    assert result.trusted and not result.cautions


def test_a_swallowing_try_that_was_already_there_is_not_news():
    before = PY.replace(
        "    db.delete(u.id)\n",
        "    try:\n        db.delete(u.id)\n    except Exception:\n        pass\n",
    )
    after = before.replace("log(u)", "log(u)  # logged")
    assert not verdict("a.py", before, after, "db.delete").cautions


def test_statement_outside_the_try_is_not_swallowed():
    after = edit(
        PY,
        "    db.delete(u.id)\n",
        "    try:\n        log(u)\n    except Exception:\n        pass\n    db.delete(u.id)\n",
    )
    assert not verdict("a.py", PY, after, "db.delete").cautions


def test_a_function_defined_inside_a_swallowing_try_is_not_swallowed():
    before = "def f():\n    def g():\n        db.delete(1)\n    return g\n"
    after = (
        "def f():\n    try:\n        def g():\n            db.delete(1)\n"
        "    except Exception:\n        pass\n    return g\n"
    )
    assert not verdict("a.py", before, after, "db.delete").cautions


# (c) decorators ----------------------------------------------------------------------

DECO = "@a\n@b(1)\ndef f(u):\n    db.delete(u)\n"
TSDECO = "@a()\n@b(1)\nclass C {\n  run() {\n    db.delete(1)\n  }\n}\n"


def test_python_decorator_reorder_is_a_caution():
    result = verdict("a.py", DECO, "@b(1)\n@a\ndef f(u):\n    db.delete(u)\n", "db.delete")
    assert result.trusted
    assert result.cautions == ("decorators of f were reordered: was @a, @b(1); now @b(1), @a",)


def test_typescript_decorator_reorder_is_a_caution():
    result = verdict("a.ts", TSDECO, TSDECO.replace("@a()\n@b(1)\n", "@b(1)\n@a()\n"), "db.delete")
    assert result.trusted
    assert len(result.cautions) == 1 and "were reordered" in result.cautions[0]


def test_reordered_decorators_on_the_enclosing_class_count_for_a_method():
    before = "@a\n@b\nclass C:\n    def run(self):\n        db.delete(1)\n"
    after = before.replace("@a\n@b\n", "@b\n@a\n")
    assert (
        "decorators of C were reordered" in verdict("a.py", before, after, "db.delete").cautions[0]
    )


def test_changed_decorator_arguments_are_a_caution():
    before = "@dataclass(frozen=True)\nclass A:\n    def f(self):\n        db.delete(1)\n"
    after = before.replace("(frozen=True)", "()")
    result = verdict("a.py", before, after, "db.delete")
    assert result.trusted
    assert result.cautions == (
        "decorator of A changed: was @dataclass(frozen=True); now @dataclass()",
    )


@pytest.mark.parametrize(
    ("path", "before", "after"),
    [
        ("a.py", DECO, "@a\n@b(1)\n\n\ndef f(u):\n    # note\n    db.delete(u)\n"),
        ("a.py", DECO, "@a\n@b( 1 )\ndef f(u):\n    db.delete(u)\n"),
        ("a.py", DECO, DECO),
        ("a.ts", TSDECO, "@a()\n@b( 1 )\nclass C {\n  run() {\n    db.delete(1)\n  }\n}\n"),
        ("a.ts", TSDECO, TSDECO.replace("run() {", "// note\n  run() {")),
    ],
)
def test_decorators_that_did_not_move_are_not_a_caution(path, before, after):
    result = verdict(path, before, after, "db.delete")
    assert result.trusted and not result.cautions


# (d) base classes and class options ---------------------------------------------------

CLS = "class A(B, C):\n    def f(self):\n        db.delete(1)\n"
TSCLS = "class A implements X, Y {\n  f() {\n    db.delete(1)\n  }\n}\n"


def test_base_class_reorder_is_a_caution():
    result = verdict("a.py", CLS, CLS.replace("(B, C)", "(C, B)"), "db.delete")
    assert result.trusted
    assert result.cautions == ("base classes of A were reordered: was B, C; now C, B",)


def test_base_classes_of_a_dotted_scope_count():
    before = "class Outer:\n    class A(B, C):\n        def f(self):\n            db.delete(1)\n"
    result = verdict("a.py", before, before.replace("(B, C)", "(C, B)"), "db.delete")
    assert "base classes of Outer.A were reordered" in result.cautions[0]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("(B, C)", "(B, C, metaclass=Meta)"),
        ("(B, C)", "(B, C, frozen=True)"),
    ],
)
def test_added_class_keyword_is_a_caution(old, new):
    result = verdict("a.py", CLS, CLS.replace(old, new), "db.delete")
    assert result.trusted
    assert len(result.cautions) == 1 and "class options of A changed" in result.cautions[0]


def test_changed_class_keyword_is_a_caution():
    before = CLS.replace("(B, C)", "(B, C, frozen=True)")
    result = verdict("a.py", before, before.replace("frozen=True", "frozen=False"), "db.delete")
    assert result.cautions == ("class options of A changed: was frozen=True; now frozen=False",)


@pytest.mark.parametrize("new", ["implements X", "implements X, Y, Z", "implements Z"])
def test_typescript_implements_change_is_a_caution(new):
    result = verdict("a.ts", TSCLS, TSCLS.replace("implements X, Y", new), "db.delete")
    assert result.trusted
    assert len(result.cautions) == 1 and "`implements` of A changed" in result.cautions[0]


@pytest.mark.parametrize(
    ("path", "before", "after"),
    [
        ("a.py", CLS, CLS.replace("(B, C)", "(\n    B,\n    C,\n)")),
        ("a.py", CLS, CLS.replace("class A", "# the base\nclass A")),
        ("a.py", CLS, CLS.replace("db.delete(1)", "db.delete( 1 )  # gone")),
        (
            "a.py",
            CLS.replace("(B, C)", "(B, C, x=1, y=2)"),
            CLS.replace("(B, C)", "(B, C, y=2, x=1)"),  # keyword order is not meaningful
        ),
        ("a.ts", TSCLS, TSCLS.replace("implements X, Y", "implements Y, X")),  # nor is this
        ("a.ts", TSCLS, TSCLS.replace("implements X, Y", "implements X,\n    Y")),
    ],
)
def test_unchanged_bases_and_options_are_not_a_caution(path, before, after):
    result = verdict(path, before, after, "db.delete")
    assert result.trusted and not result.cautions


# how it is shown, and old memories ---------------------------------------------------------


def test_old_memory_without_the_new_records_gets_no_new_cautions():
    # A memory saved before these cautions existed has no way to say what was already there.
    before = "def f(u):\n    try:\n        db.delete(u.id)\n    except Exception:\n        pass\n"
    anchor = capture("a.py", before, 3, 3, tree=DictTree({"a.py": before}))
    data = anchor.to_dict()
    for field in ("layout", "caution_level"):
        data.pop(field)
    old = Anchor.from_dict(data)
    assert old.caution_level == 0
    after = before.replace("log", "log2")
    assert not check(old, DictTree({"a.py": after})).cautions


def test_shown_in_check_output_and_json(tmp_path, monkeypatch, capsys):
    from cogni.cli import main

    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    (tmp_path / "users.py").write_text(PY)
    memory = Store().remember("deleting a user removes the row", ["users.py:3"])
    (tmp_path / "users.py").write_text(edit(PY, "    db.delete", "    return\n    db.delete"))
    [item] = Store().verify_all()
    text = render.checked(item, Store().tree())
    assert "VERIFIED WITH A CAUTION" in text and "unconditional `return`" in text
    assert main(["check"]) == 0
    assert "1 with a caution" in capsys.readouterr().out
    assert main(["check", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report[0]["id"] == memory.id and report[0]["status"] == "verified"
    assert "unconditional `return`" in report[0]["evidence"][0]["cautions"][0]


# cautions never change a verdict -----------------------------------------------------------

BASELINE = json.loads(
    (Path(__file__).parent / "data" / "verdicts_before_new_cautions.json").read_text()
)
CORPUS = {item[0]: item for item in pairs()}


def test_the_corpus_covers_every_recorded_pair():
    assert set(CORPUS) == set(BASELINE)
    assert len(CORPUS) > 150


@pytest.mark.parametrize("pair_id", sorted(CORPUS))
def test_verdict_is_what_it_was_before_these_cautions_existed(pair_id):
    _, path, before, after, needle = CORPUS[pair_id]
    now = verdict_row(check, Anchor, capture, DictTree, path, before, after, needle)
    assert now == BASELINE[pair_id]


def test_the_number_flagged_outdated_is_unchanged():
    def outdated(rows):
        return sum(row[0] not in ("verified", "moved") for row in rows)

    now = [
        verdict_row(check, Anchor, capture, DictTree, p, b, a, n)
        for _, p, b, a, n in CORPUS.values()
    ]
    assert outdated(now) == outdated(BASELINE.values()) > 0


def test_some_pairs_in_the_corpus_do_carry_the_new_cautions():
    def cautions(item):
        _, path, before, after, needle = item
        line = next(i for i, t in enumerate(before.split("\n"), 1) if needle in t)
        anchor = capture(path, before, line, line, tree=DictTree({path: before}))
        return check(anchor, DictTree({path: after})).cautions

    flagged = [i for i in CORPUS.values() if cautions(i)]
    assert len(flagged) > 20
