"""The benchmark's idea of what is true needs testing as much as the detector."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bench"))

import stalebench as sb  # noqa: E402


class Files(dict):
    def read(self, path):
        return self.get(path)

    def python_files(self):
        return sorted(self)


def claim(kind, path, qual, *fact):
    return {"kind": kind, "path": path, "qual": qual, "fact": fact}


def holds(files, c):
    return sb.Truth(Files(files))(c)[0]


def test_dropping_a_u_prefix_does_not_make_a_fact_false():
    old = sb.module("def f(sep=u', '):\n    pass\n").body[0]
    fact = next(iter(sb.facts_of(old, "default")))
    assert holds({"a.py": "def f(sep=', '):\n    pass\n"}, claim("default", "a.py", "f", *fact))


def test_calls_in_a_with_header_count():
    files = {"a.py": "def f(p):\n    with open(p) as h:\n        return h\n"}
    assert holds(files, claim("calls", "a.py", "f", "open"))
    assert not holds(files, claim("calls", "a.py", "f", "close"))


def test_move_into_src_is_followed_despite_a_namesake():
    body = "def first(s):\n    return head(s)\n"
    files = {"src/pkg/a.py": body, "src/pkg/b.py": "def first(s):\n    return None\n"}
    assert holds(files, claim("calls", "pkg/a.py", "first", "head"))
    assert not holds(files, claim("calls", "pkg/b.py", "first", "head"))


def test_two_unrelated_namesakes_stay_ambiguous():
    files = {"x.py": "def f():\n    g()\n", "y.py": "def f():\n    g()\n"}
    assert not holds(files, claim("calls", "gone.py", "f", "g"))


def test_a_signature_claim_is_the_whole_list_in_call_order():
    old = sb.module("def f(a, b=1, *, d, c, **kw):\n    pass\n").body[0]
    (fact,) = sb.facts_of(old, "signature")
    c = claim("signature", "a.py", "f", *fact)
    assert holds(
        {"a.py": "def f(a, b=2, *, c, d, **kw):\n    pass\n"}, c
    )  # defaults, keyword order
    assert holds({"a.py": "def f(a: int, b=1, *, d, c, **kw) -> int:\n    pass\n"}, c)
    assert not holds({"a.py": "def f(a, b=1, e=2, *, d, c, **kw):\n    pass\n"}, c)  # added
    assert not holds({"a.py": "def f(b, a=1, *, d, c, **kw):\n    pass\n"}, c)  # reordered
    assert not holds({"a.py": "def f(a, b=1, d=0, c=0, **kw):\n    pass\n"}, c)  # kind changed


def test_signature_claims_cite_the_header_and_skip_functions_without_parameters():
    source = "class A:\n    def m(self):\n        pass\n\n    def n(self,\n          x, y=1):\n        pass\n"
    tree = Files({"a.py": source})
    tree.python_files = lambda: ["a.py"]  # type: ignore[method-assign]
    found = [c for c in sb.generate(tree) if c["kind"] == "signature"]
    assert [(c["qual"], c["start"], c["end"]) for c in found] == [("A.n", 5, 6)]
