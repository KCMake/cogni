"""A citation that shows a function's whole parameter list is a claim about all of it.

Before, only the parameters that a citation touched were anchored, so a parameter added
beside them (the usual way a signature grows) left the memory VERIFIED. Now a citation that
shows every parameter and stays inside the def's header also anchors the list as a whole.
Formatting, comments and type hints are not part of it.
"""

import pytest

from cogni import render
from cogni.detectors import CHANGED, MOVED, VERIFIED, check
from cogni.evidence import Anchor, capture, parse
from cogni.store import parse_citation


class Named:
    def __init__(self, tree):
        self.read, self.relative = tree.read, str


def anchor_for(make_tree, source, first, last=None, path="a.py"):
    """Cite from the line holding `first` to the line holding `last` (default: the same)."""
    tree = make_tree({path: source})
    text = tree.read(path)
    lines = text.split("\n")
    start = next(i for i, line in enumerate(lines, 1) if first in line)
    end = next(i for i, line in enumerate(lines, 1) if (last or first) in line and i >= start)
    return capture(path, text, start, end, tree=tree)


def verdict(make_tree, anchor, new, path="a.py"):
    return check(anchor, make_tree({path: new})).status


BEFORE = "def f(a, b=1):\n    return a\n"


@pytest.mark.parametrize(
    "new, expected",
    [
        # what the study found: a parameter added beside the cited ones
        ("def f(a, b=1, c=2):\n    return a\n", CHANGED),  # at the end, with a default
        ("def f(a, b=1, *, c):\n    return a\n", CHANGED),  # keyword-only, required
        ("def f(ctx, a, b=1):\n    return a\n", CHANGED),  # in front
        ("def f(a, b=1, **kw):\n    return a\n", CHANGED),
        ("def f(a, b=1, *rest):\n    return a\n", CHANGED),
        ("def f(a):\n    return a\n", CHANGED),  # removed
        ("def f(a, c=1):\n    return a\n", CHANGED),  # renamed
        ("def f(b=1, a=2):\n    return a\n", CHANGED),  # reordered
        ("def f(a, /, b=1):\n    return a\n", CHANGED),  # changed kind
        ("def f(a, *, b=1):\n    return a\n", CHANGED),
        # controls: nothing about the list changed
        ("def f(a, b=1):\n    return a\n", VERIFIED),
        ("def f(a: int, b: int = 1) -> int:\n    return a\n", VERIFIED),  # type hints
        ("def f(\n    a,\n    b=1,  # the default\n):\n    return a\n", VERIFIED),  # layout
        ("def f(a, b=1):\n    '''Doc.'''\n    return a + b\n", VERIFIED),  # the body
        ("import os\n\n\ndef f(a, b=1):\n    return a\n", VERIFIED),  # moved down
        ("async def f(a, b=1):\n    return a\n", CHANGED),  # no longer the same def
    ],
)
def test_a_one_line_header_that_shows_the_whole_list(make_tree, new, expected):
    anchor = anchor_for(make_tree, BEFORE, "def f")
    assert [s for s, _ in anchor.signatures] == ["f"]
    assert verdict(make_tree, anchor, new) == expected


def test_the_message_names_the_old_and_the_current_list(make_tree):
    anchor = anchor_for(make_tree, BEFORE, "def f")
    new = make_tree({"a.py": "def f(a, b=1, c=2):\n    return a\n"})
    result = check(anchor, new)
    assert result.status == CHANGED
    ((scope, key),) = result.lost
    assert scope == "f" and anchor.describe(key) == "parameters (a, b)"
    assert render.replacement(new, anchor, "a.py", scope, key) == "parameters (a, b, c)"


def test_keyword_only_parameters_are_a_set_positional_ones_are_a_list(make_tree):
    anchor = anchor_for(make_tree, "def f(a, *, b, c):\n    pass\n", "def f")
    assert verdict(make_tree, anchor, "def f(a, *, c, b):\n    pass\n") == VERIFIED
    anchor = anchor_for(make_tree, "def f(a, b, *, c):\n    pass\n", "def f")
    assert verdict(make_tree, anchor, "def f(b, a, *, c):\n    pass\n") == CHANGED


# What a citation has to show for the list to be anchored ---------------------------------

MULTI = (
    "import os\n\n\ndef f(\n    a,\n    b=1,\n    **kw,\n) -> None:\n    '''Doc.'''\n    return a\n"
)
MULTI_GROWN = MULTI.replace("    **kw,\n", "    c=2,\n    **kw,\n")


def test_a_multi_line_header_cited_whole_is_anchored(make_tree):
    anchor = anchor_for(make_tree, MULTI, "def f(", ") -> None")
    assert [s for s, _ in anchor.signatures] == ["f"]
    assert verdict(make_tree, anchor, MULTI_GROWN) == CHANGED
    assert verdict(make_tree, anchor, MULTI) == VERIFIED


def test_the_parameter_lines_alone_are_enough(make_tree):
    anchor = anchor_for(make_tree, MULTI, "    a,", "    **kw,")
    assert [s for s, _ in anchor.signatures] == ["f"]
    assert verdict(make_tree, anchor, MULTI_GROWN) == CHANGED


@pytest.mark.parametrize(
    "first, last",
    [
        ("def f(", None),  # only the first line of a signature that goes on
        ("    b=1,", None),  # one parameter
        ("    a,", "    b=1,"),  # some of them
        ("def f(", "Doc."),  # reaches into the body: a claim about more than the list
        ("def f(", "return a"),
        ("import os", ") -> None"),  # starts before the def
    ],
)
def test_a_citation_that_does_not_show_the_whole_list_claims_only_what_it_shows(
    make_tree, first, last
):
    anchor = anchor_for(make_tree, MULTI, first, last)
    assert anchor.signatures == []
    # as before: only the cited parameters are watched, a new neighbour is not noticed
    assert verdict(make_tree, anchor, MULTI_GROWN) == VERIFIED


def test_citing_the_def_with_its_decorators(make_tree):
    source = "class A:\n    @property\n    def x(self, a):\n        return 1\n"
    anchor = anchor_for(make_tree, source, "@property", "def x")
    assert [s for s, _ in anchor.signatures] == ["A.x"]
    grown = source.replace("self, a", "self, a, b")
    assert verdict(make_tree, anchor, grown) == CHANGED


def test_self_and_cls_are_not_parameters_to_show(make_tree):
    source = "class A:\n    def m(\n        self,\n        a,\n    ):\n        pass\n"
    anchor = anchor_for(make_tree, source, "        a,")  # the line with `a` only
    assert [s for s, _ in anchor.signatures] == ["A.m"]
    assert verdict(make_tree, anchor, source.replace("a,\n", "a,\n        b,\n")) == CHANGED
    # a method whose only parameter is self has no list to watch
    bare = anchor_for(make_tree, "class A:\n    def m(self):\n        pass\n", "def m")
    assert bare.signatures == []


def test_one_parameter_citations_and_whole_symbols_do_not_anchor_the_list(make_tree):
    tree = make_tree({"a.py": BEFORE})
    one = parse_citation(Named(tree), "a.py::f(b)")
    assert one.signatures == []
    assert verdict(make_tree, one, "def f(a, b=1, c=2):\n    return a\n") == VERIFIED
    whole = parse_citation(Named(tree), "a.py::f")  # the body is cited too
    assert whole.signatures == []


def test_a_def_replaced_later_in_the_same_block_has_no_list_of_its_own():
    parsed = parse("def f(a):\n    pass\n\n\ndef f(a, b):\n    pass\n")
    assert [(g.scope, g.show) for g in parsed.signatures] == [("f", "parameters (a, b)")]


def test_overloads_each_have_their_own_list(make_tree):
    source = (
        "from typing import overload\n\n"
        "@overload\ndef f(a: int) -> int: ...\n"
        "@overload\ndef f(a: str, b: str) -> str: ...\n"
        "def f(a, b=None):\n    return a\n"
    )
    anchor = anchor_for(make_tree, source, "def f(a: int)")
    assert [s for s, _ in anchor.signatures] == ["f"]
    assert verdict(make_tree, anchor, source) == VERIFIED
    assert verdict(make_tree, anchor, source.replace("a: int", "x: int")) == CHANGED


# Moved code, old memories, stored form ------------------------------------------------------


def test_code_that_moved_and_grew_a_parameter_is_outdated_where_it_is_now(make_tree):
    anchor = anchor_for(make_tree, BEFORE, "def f")
    moved = make_tree({"pkg/a.py": BEFORE})
    result = check(anchor, moved)
    assert (result.status, result.path) == (MOVED, "pkg/a.py")
    grown = make_tree({"pkg/a.py": "def f(a, b=1, c=2):\n    return a\n"})
    result = check(anchor, grown)
    assert (result.status, result.path) == (CHANGED, "pkg/a.py")


def test_a_memory_written_before_this_check_is_read_and_checked_as_it_was(make_tree):
    anchor = anchor_for(make_tree, BEFORE, "def f")
    stored = anchor.to_dict()
    assert stored["signatures"]
    del stored["signatures"]  # what an earlier Cogni wrote
    old = Anchor.from_dict(stored)
    assert old.signatures == []
    assert verdict(make_tree, old, "def f(a, b=1, c=2):\n    return a\n") == VERIFIED
    assert verdict(make_tree, old, "def f(a):\n    return a\n") == CHANGED


def test_the_stored_list_survives_a_round_trip_and_bad_ones_are_refused(make_tree):
    anchor = anchor_for(make_tree, BEFORE, "def f")
    again = Anchor.from_dict(anchor.to_dict())
    assert again.signatures == anchor.signatures
    for bad in ([["f"]], [["f", 3]], "f", [["f", "x", "y"]]):
        data = anchor.to_dict() | {"signatures": bad}
        with pytest.raises((ValueError, TypeError)):
            Anchor.from_dict(data)


def test_files_other_than_python_have_no_lists(make_tree):
    anchor = anchor_for(
        make_tree, "export function f(a: number, b = 1) {}\n", "export", path="a.ts"
    )
    assert anchor.signatures == []
