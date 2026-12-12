"""Python constructs: each is cited, then edited in a harmless and a real way."""

import pytest
from coverage_support import Files, cite, edit, judge

from cogni.detectors import CHANGED, MISSING, UNPARSED, VERIFIED, check
from cogni.evidence import parse_file

MODULE_SOURCE = """
from limits import *
LIMIT = 10
counter = 0

async def fetch(url, retries=LIMIT):
    async with session.get(url) as resp:
        async for chunk in resp.content:
            await sink(chunk)
    return await resp.text()

def handle(cmd):
    match cmd:
        case ["go", direction]:
            return move(direction)
        case {"op": "stop", "now": True}:
            return halt()
        case Point(x=0, y=0) if LIMIT > 5:
            return origin()
        case _:
            return None

def parse(data):
    if (n := len(data)) > LIMIT:
        raise ValueError(n)
    return [x for x in data if (y := x * 2) > 3]

def outer(a):
    total = 0
    def inner(b):
        nonlocal total
        total += b
        return total * 3
    key = lambda item: item[1] + 1
    return inner, key

def bump():
    global counter
    counter += 5

class Config:
    HOST = "localhost"
    PORT = 8080
    ready = False
    class Meta:
        ordering = ["id"]
    def url(self):
        return f"{self.HOST}:{self.PORT}"
"""

# (name, needle to cite, old text, new text, scope reported as lost)
REAL_EDITS = [
    ("await statement", "await sink", "sink(chunk)", "sink(chunk, 1)", "fetch"),
    ("async with", "async with", "session.get(url)", "session.post(url)", "fetch"),
    ("await return", "return await", "resp.text()", "resp.json()", "fetch"),
    ("match arm body", "return move", "move(direction)", "move(direction, 1)", "handle"),
    ("match mapping pattern", "return halt", '"stop"', '"quit"', "handle"),
    ("match guard", "return origin", "LIMIT > 5", "LIMIT > 6", "handle"),
    ("walrus in condition", "if (n :=", "> LIMIT", "> 99", "parse"),
    ("walrus in comprehension", "return [x", "x * 2", "x * 3", "parse"),
    ("nested function", "return total * 3", "total * 3", "total * 4", "outer.inner"),
    ("nonlocal", "nonlocal total", "nonlocal total", "nonlocal total, b", "outer.inner"),
    ("lambda", "key = lambda", "item[1] + 1", "item[1] + 2", "outer"),
    ("global", "counter += 5", "+= 5", "+= 6", "bump"),
    ("class body constant", "PORT = 8080", "8080", "9090", "Config"),
    ("nested class", "ordering", '["id"]', '["name"]', "Config.Meta"),
    ("f-string in method", "return f", "{self.HOST}", "{self.HOSTNAME}", "Config.url"),
]


@pytest.mark.parametrize(
    ("needle", "old", "new", "scope"), [r[1:] for r in REAL_EDITS], ids=[r[0] for r in REAL_EDITS]
)
def test_real_edit_makes_the_memory_outdated(needle, old, new, scope):
    files = {"m.py": MODULE_SOURCE}
    result = judge(files, edit(files, "m.py", old, new), "m.py", needle)
    assert result.status == CHANGED
    assert scope in {s for s, _ in result.lost}


@pytest.mark.parametrize("needle", [r[1] for r in REAL_EDITS], ids=[r[0] for r in REAL_EDITS])
def test_every_construct_is_verified_when_nothing_changed(needle):
    files = {"m.py": MODULE_SOURCE}
    assert judge(files, files, "m.py", needle).status == VERIFIED


@pytest.mark.parametrize(
    ("needle", "old", "new"),
    [
        ("counter += 5", "counter += 5", "counter += 5  # why"),
        ("counter += 5", "counter += 5", "counter  +=  5"),
        ("await sink", "await sink(chunk)", "await sink( chunk )"),
        ("PORT = 8080", "PORT = 8080", "PORT: int = 8080"),
        ("return move", "move(direction)", "move(direction)  # go"),
        ("key = lambda", "lambda item:", "lambda   item :"),
        ("nonlocal total", "nonlocal total", "nonlocal  total"),
    ],
)
def test_harmless_edits_keep_python_verified(needle, old, new):
    files = {"m.py": MODULE_SOURCE}
    assert judge(files, edit(files, "m.py", old, new), "m.py", needle).status == VERIFIED


def test_async_default_reads_the_constant_it_names():
    files = {"m.py": MODULE_SOURCE}
    result = judge(files, edit(files, "m.py", "LIMIT = 10", "LIMIT = 11"), "m.py", "retries=LIMIT")
    assert result.status == CHANGED
    assert [k.split(" = ")[0] for _, k in result.lost] == ["LIMIT"]


def test_f_string_reading_class_constants_follows_them():
    files = {"m.py": MODULE_SOURCE}
    result = judge(files, edit(files, "m.py", "8080", "9090"), "m.py", "return f")
    assert result.status == CHANGED
    assert [k.split(" = ")[0] for _, k in result.lost] == ["PORT"]


def test_star_import_of_a_changed_name_is_a_change():
    files = {"m.py": MODULE_SOURCE}
    result = judge(files, edit(files, "m.py", "from limits", "from limits2"), "m.py", "import *")
    assert result.status == CHANGED


def test_scopes_include_nested_functions_and_classes():
    parsed = parse_file("m.py", Files({"m.py": MODULE_SOURCE}).read("m.py"))
    for name in ("fetch", "handle", "outer", "outer.inner", "Config", "Config.Meta", "Config.url"):
        assert name in parsed.scopes
    assert parsed.constants["LIMIT"].startswith("LIMIT = ")
    assert ("Config", "PORT") in parsed.class_constants
    assert parsed.star_imports == [(0, "limits")]


# Constants that live in another file ----------------------------------------------------

PACKAGE = {
    "pkg/__init__.py": "",
    "pkg/settings.py": "TIMEOUT = 30\nRETRIES = 3\n",
    "pkg/base.py": "class Base:\n    LIMIT = 5\n",
    "pkg/star.py": "from .settings import *\n",
    "pkg/app.py": (
        "from . import settings\n"
        "from .settings import TIMEOUT as T\n"
        "from .base import Base\n"
        "from .star import RETRIES\n"
        "import pkg.settings\n"
        "\n"
        "def a():\n    return T\n"
        "def b():\n    return settings.RETRIES\n"
        "def c():\n    return pkg.settings.TIMEOUT\n"
        "def d():\n    return RETRIES\n"
        "class Child(Base):\n"
        "    def e(self):\n        return self.LIMIT\n"
        "    def f(self):\n        return Base.LIMIT\n"
    ),
}


@pytest.mark.parametrize(
    ("needle", "constant", "old", "new"),
    [
        ("return T", "TIMEOUT", "TIMEOUT = 30", "TIMEOUT = 60"),  # aliased import
        ("settings.RETRIES", "RETRIES", "RETRIES = 3", "RETRIES = 4"),  # module attribute
        ("pkg.settings.TIMEOUT", "TIMEOUT", "TIMEOUT = 30", "TIMEOUT = 31"),  # dotted module
        ("return RETRIES", "RETRIES", "RETRIES = 3", "RETRIES = 9"),  # through a star import
    ],
)
def test_constants_in_other_files_are_followed(needle, constant, old, new):
    path = "pkg/settings.py"
    assert judge(PACKAGE, PACKAGE, "pkg/app.py", needle).status == VERIFIED
    result = judge(PACKAGE, edit(PACKAGE, path, old, new), "pkg/app.py", needle)
    assert result.status == CHANGED
    assert [k.split(" = ")[0] for _, k in result.lost] == [constant]


@pytest.mark.parametrize("needle", ["return self.LIMIT", "return Base.LIMIT"])
def test_inherited_class_constants_are_followed(needle):
    after = edit(PACKAGE, "pkg/base.py", "LIMIT = 5", "LIMIT = 6")
    assert judge(PACKAGE, PACKAGE, "pkg/app.py", needle).status == VERIFIED
    result = judge(PACKAGE, after, "pkg/app.py", needle)
    assert result.status == CHANGED
    assert [k.split(" = ")[0] for _, k in result.lost] == ["LIMIT"]


def test_constant_moved_to_its_own_module_is_still_the_same_fact():
    after = {
        **PACKAGE,
        "pkg/settings.py": "from .values import TIMEOUT\nRETRIES = 3\n",
        "pkg/values.py": "TIMEOUT = 30\n",
    }
    assert judge(PACKAGE, after, "pkg/app.py", "return T").status == VERIFIED


def test_import_redirected_to_a_different_constant_is_a_change():
    after = {
        **PACKAGE,
        "pkg/settings.py": "from .values import TIMEOUT\nRETRIES = 3\n",
        "pkg/values.py": "TIMEOUT = 31\n",
    }
    assert judge(PACKAGE, after, "pkg/app.py", "return T").status == CHANGED


def test_deleting_the_defining_file_of_a_constant_is_a_change():
    after = {k: v for k, v in PACKAGE.items() if k != "pkg/settings.py"}
    assert judge(PACKAGE, after, "pkg/app.py", "return T").status == CHANGED


def test_constant_file_that_stops_parsing_is_unchecked_not_outdated():
    after = edit(PACKAGE, "pkg/settings.py", "TIMEOUT = 30", "TIMEOUT = = 30")
    result = judge(PACKAGE, after, "pkg/app.py", "return T")
    assert result.status == UNPARSED
    assert "pkg/settings.py" in result.note
    assert "line numbers" not in result.note  # the cited file itself parses


# Conditions around the cited statement --------------------------------------------------

GUARDED = """
def run(job, cfg):
    if job.ready:
        send(job)
    else:
        wait(job)
    for item in job.items:
        push(item)
    with lock:
        write(job)
    try:
        step(job)
    finally:
        close(job)
"""


@pytest.mark.parametrize(
    ("needle", "old", "new"),
    [
        ("send(job)", "if job.ready:", "if job.done:"),
        ("wait(job)", "if job.ready:", "if not job.ready:"),
        ("push(item)", "for item in job.items:", "while job.items:"),
        ("write(job)", "with lock:", "if True:"),
    ],
)
def test_changing_the_condition_a_statement_runs_under_is_a_change(needle, old, new):
    files = {"a.py": GUARDED}
    assert judge(files, edit(files, "a.py", old, new), "a.py", needle).status == CHANGED


def test_taking_away_a_finally_is_a_change():
    files = {"a.py": GUARDED}
    after = edit(
        files,
        "a.py",
        "    try:\n        step(job)\n    finally:\n        close(job)",
        "    close(job)",
    )
    assert judge(files, after, "a.py", "close(job)").status == CHANGED


def test_adding_a_with_or_loop_around_a_statement_is_allowed_but_not_an_if():
    files = {"a.py": "def f(x):\n    send(x)\n"}
    with_lock = {"a.py": "def f(x):\n    with lock:\n        send(x)\n"}
    in_loop = {"a.py": "def f(x):\n    for _ in range(3):\n        send(x)\n"}
    in_if = {"a.py": "def f(x):\n    if x:\n        send(x)\n"}
    assert judge(files, with_lock, "a.py", "send").status == VERIFIED
    assert judge(files, in_loop, "a.py", "send").status == VERIFIED
    assert judge(files, in_if, "a.py", "send").status == CHANGED


def test_changed_conditions_are_described_with_what_they_used_to_be():
    files = {"a.py": GUARDED}
    result = judge(files, edit(files, "a.py", "job.ready", "job.done"), "a.py", "send(job)")
    assert result.status == CHANGED
    assert "it used to run under: if job.ready" in result.lost[0][1]


def test_use_guards_false_ignores_conditions():
    files = {"a.py": "def f(x):\n    if x:\n        send(x)\n"}
    after = {"a.py": "def f(x):\n    send(x)\n"}
    anchor = cite(files, "a.py", "send")
    assert check(anchor, Files(after)).status == CHANGED
    assert check(anchor, Files(after), use_guards=False).status == VERIFIED


def test_use_deps_false_ignores_constants():
    files = {"a.py": "LIMIT = 1\ndef f():\n    return LIMIT\n"}
    after = edit(files, "a.py", "LIMIT = 1", "LIMIT = 2")
    anchor = cite(files, "a.py", "return LIMIT")
    assert check(anchor, Files(after)).status == CHANGED
    assert check(anchor, Files(after), use_deps=False).status == VERIFIED


# Cautions -------------------------------------------------------------------------------


def _body(prefix: str) -> dict[str, str]:
    return {"a.py": f"def f(x):\n{prefix}    send(x)\n    return 1\n"}


@pytest.mark.parametrize(
    ("prefix", "expected"),
    [
        ("    assert x\n", ["now before it: assert x"]),
        ("    if not x:\n        return\n", ["now before it: if not x"]),
        ("    if not x:\n        raise ValueError\n", ["now before it: if not x"]),
        ("    return 0\n", ["an unconditional `return` now comes before it, so it may never run"]),
        (
            "    raise ValueError\n",
            ["an unconditional `raise` now comes before it, so it may never run"],
        ),
        (
            "    if a:\n        return 1\n    elif b:\n        raise E\n",
            ["now before it: if a", "now before it: if b"],
        ),
    ],
    ids=["assert", "early return", "early raise", "plain return", "plain raise", "if/elif chain"],
)
def test_python_cautions_for_things_added_before_the_statement(prefix, expected):
    result = judge(_body(""), _body(prefix), "a.py", "send(x)")
    assert result.status == VERIFIED
    assert sorted(result.cautions) == sorted(expected)


def test_check_that_is_removed_is_reported_as_no_longer_before_it():
    result = judge(_body("    if not x:\n        return\n"), _body(""), "a.py", "send(x)")
    assert result.status == VERIFIED
    assert result.cautions == ("no longer before it: if not x",)


def test_swallowing_try_is_a_caution_but_a_narrow_one_is_not():
    plain = {"a.py": "def f(x):\n    send(x)\n"}
    broad = {"a.py": "def f(x):\n    try:\n        send(x)\n    except Exception:\n        pass\n"}
    bare = {"a.py": "def f(x):\n    try:\n        send(x)\n    except:\n        pass\n"}
    narrow = {"a.py": "def f(x):\n    try:\n        send(x)\n    except KeyError:\n        pass\n"}
    reraise = {
        "a.py": "def f(x):\n    try:\n        send(x)\n    except Exception:\n        raise\n"
    }
    suppress = {"a.py": "def f(x):\n    with suppress(Exception):\n        send(x)\n"}
    for after in (broad, bare, suppress):
        result = judge(plain, after, "a.py", "send(x)")
        assert result.status == VERIFIED and len(result.cautions) == 1, after
        assert "swallow" in result.cautions[0] or "silent" in result.cautions[0]
    for after in (narrow, reraise):
        assert judge(plain, after, "a.py", "send(x)").cautions == ()


def test_class_options_and_bases_are_cautions():
    before = {"a.py": "class A(B, C, metaclass=M):\n    def f(self):\n        send(1)\n"}
    swapped = edit(before, "a.py", "(B, C, metaclass=M)", "(C, B, metaclass=M)")
    options = edit(before, "a.py", "metaclass=M", "metaclass=N")
    assert judge(before, swapped, "a.py", "send").cautions == (
        "base classes of A were reordered: was B, C; now C, B",
    )
    result = judge(before, options, "a.py", "send")
    assert result.status == VERIFIED
    assert result.cautions == ("class options of A changed: was metaclass=M; now metaclass=N",)


def test_cautions_never_appear_on_an_outdated_memory():
    files = _body("    assert x\n")
    after = {"a.py": "def f(x):\n    send(x + 1)\n    return 1\n"}
    result = judge(files, after, "a.py", "send(x)")
    assert result.status == CHANGED and result.cautions == ()


def test_anchor_without_caution_level_is_not_compared_on_newer_marks():
    anchor = cite(_body(""), "a.py", "send(x)")
    anchor.caution_level = 0  # written before the "~" marks existed
    after = Files(_body("    return 0\n"))
    assert check(anchor, after).cautions == ()
    anchor.caution_level = 1
    assert check(anchor, after).cautions != ()


# Files that cannot be read --------------------------------------------------------------


def test_python_file_with_a_syntax_error_is_unchecked_not_outdated():
    files = {"a.py": "def f():\n    return 1\n"}
    result = judge(files, {"a.py": "def f(:\n    return 1\n"}, "a.py", "return 1")
    assert result.status == UNPARSED
    assert "does not parse" in result.note and "a.py" in result.note


def test_note_blames_the_python_version_when_the_memory_came_from_a_newer_one():
    files = {"a.py": "def f():\n    return 1\n"}
    anchor = cite(files, "a.py", "return 1")
    anchor.python = "9.9"
    result = check(anchor, Files({"a.py": "def f(:\n"}))
    assert result.status == UNPARSED
    assert "newer syntax" in result.note and "9.9" in result.note


def test_missing_python_file_is_missing():
    files = {"a.py": "def f():\n    return 1\n"}
    assert judge(files, {}, "a.py", "return 1").status == MISSING


def test_source_too_deeply_nested_to_parse_is_unparsable_not_a_crash():
    deep = "x = " + "(" * 400 + "1" + ")" * 400 + "\n"
    assert parse_file("a.py", deep) is None
    files = {"a.py": "x = 1\ny = 2\n"}
    assert judge(files, {"a.py": deep}, "a.py", "x = 1").status == UNPARSED
