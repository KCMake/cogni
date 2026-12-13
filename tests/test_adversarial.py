"""Cases an independent reviewer used to fool the detector, in both directions."""

import pytest

from cogni.detectors import check
from cogni.evidence import capture
from cogni.store import parse_citation

SAME, FLAG = "verified", "changed"


class Named:
    """What citing by name needs on top of reading files."""

    def __init__(self, tree):
        self.read, self.relative = tree.read, str


def outcome(make_tree, files, new_files, path, cite):
    """Cite a line (by substring), a (first, last) pair or a `::name`, then edit."""
    before = make_tree(files)
    source = before.read(path)
    if isinstance(cite, str) and cite.startswith("::"):
        anchor = parse_citation(Named(before), path + cite)
    else:
        first, last = (cite, cite) if isinstance(cite, str) else cite
        lines = source.split("\n")
        start = next(i for i, line in enumerate(lines, 1) if first in line)
        end = next(i for i, line in enumerate(lines, 1) if i >= start and last in line)
        anchor = capture(path, source, start, end, tree=before)
    return SAME if check(anchor, make_tree({**files, **new_files})).trusted else FLAG


def one_file(make_tree, path, old, new, cite):
    return outcome(make_tree, {path: old}, {path: new}, path, cite)


@pytest.mark.parametrize(
    "path, old, new, cite, expected",
    [
        # a statement put behind a condition it did not have
        (
            "a.py",
            "def f(u):\n    u.delete()\n    log(u)\n",
            "def f(u):\n    u.delete()\n    if DEBUG:\n        log(u)\n",
            "log(u)",
            FLAG,
        ),
        (
            "a.ts",
            "function f(u) {\n  u.delete();\n  log(u);\n}\n",
            "function f(u) {\n  u.delete();\n  if (debug) {\n    log(u);\n  }\n}\n",
            "log(u)",
            FLAG,
        ),
        # `else` after `return` is the same program with or without the word
        (
            "a.py",
            "def f(a):\n    if a:\n        return 1\n    else:\n        go(a)\n",
            "def f(a):\n    if a:\n        return 1\n    go(a)\n",
            "go(a)",
            SAME,
        ),
        (
            "a.ts",
            "function f(a) {\n  if (a) {\n    return 1;\n  } else {\n    go(a);\n  }\n}\n",
            "function f(a) {\n  if (a) {\n    return 1;\n  }\n  go(a);\n}\n",
            "go(a)",
            SAME,
        ),
        # loops, locks, handlers and finally blocks
        (
            "a.py",
            "def f(s, n):\n    with s.lock:\n        s.total += n\n",
            "def f(s, n):\n    s.total += n\n",
            "total +=",
            FLAG,
        ),
        (
            "a.py",
            "def f(c):\n    for i in range(3):\n        c.send()\n",
            "def f(c):\n    c.send()\n",
            "c.send()",
            FLAG,
        ),
        (
            "a.py",
            "def f(x):\n    raise ValueError(x)\n",
            "def f(x):\n    try:\n        raise ValueError(x)\n    except Exception:\n        pass\n",
            "raise ValueError",
            FLAG,
        ),
        (
            "a.ts",
            "function f(x) {\n  throw new Error(x);\n}\n",
            "function f(x) {\n  try {\n    throw new Error(x);\n  } catch {}\n}\n",
            "throw new",
            FLAG,
        ),
        (
            "a.ts",
            "function f(c) {\n  try {\n    c.use();\n  } finally {\n    c.release();\n  }\n}\n",
            "function f(c) {\n  c.use();\n  c.release();\n}\n",
            "release()",
            FLAG,
        ),
        (
            "a.py",
            'def f(r):\n    match r:\n        case "admin":\n            return True\n',
            'def f(r):\n    match r:\n        case "guest":\n            return True\n',
            ("case", "return True"),
            FLAG,
        ),
        # type hints on attributes
        (
            "a.py",
            "class C:\n    def __init__(self):\n        self.retries = 3\n",
            "class C:\n    def __init__(self):\n        self.retries: int = 3\n",
            "retries",
            SAME,
        ),
        # signature changes
        (
            "a.py",
            "def move(src, dst):\n    pass\n",
            "def move(dst, src):\n    pass\n",
            "def move",
            FLAG,
        ),
        # the cited line shows the whole parameter list, so a new parameter changes the claim
        (
            "a.py",
            "def move(src):\n    pass\n",
            "def move(src, dst):\n    pass\n",
            "def move",
            FLAG,
        ),
        (
            "a.py",
            "def move(src):\n    pass\n",
            "def move(src, force=False):\n    pass\n",
            "def move",
            FLAG,
        ),
        (
            "a.ts",
            "function move(src, dst) {}\n",
            "function move(dst, src) {}\n",
            "function move",
            FLAG,
        ),
        ("a.py", "def f():\n    pass\n", "async def f():\n    pass\n", "def f", FLAG),
        # formatters and lint autofixes
        ("a.ts", "const t = (x) => sum(x, i => i.tax);\n",
         "const t = (x) => sum(x, (i) => i.tax);\n", "sum", SAME),
        ("a.ts", "const o = send({ \"method\": \"POST\", size: 10000 });\n",
         "const o = send({ method: 'POST', size: 10_000 });\n", "send", SAME),
        ("a.ts", "const f = (x) => {\n  return x + 1;\n};\n",
         "const f = (x) => x + 1;\n", "return", SAME),
        ("a.ts", "type K = 'a' | 'b';\n", "type K =\n  | 'a'\n  | 'b';\n", "type K", SAME),
        ("a.tsx", "const A = () => <p>Hello there</p>;\n",
         "const A = () => (\n  <p>\n    Hello there\n  </p>\n);\n", "Hello", SAME),
    ],
)  # fmt: skip
def test_single_file_edits(make_tree, path, old, new, cite, expected):
    assert one_file(make_tree, path, old, new, cite) == expected


GUARD = "from .limits import MAX\n\ndef pay(n):\n    if n > MAX:\n        raise ValueError(n)\n"


@pytest.mark.parametrize(
    "files, edit, path, cite, expected",
    [
        # the constant inside the condition above a cited raise
        ({"limits.py": "MAX = 100\n", "pay.py": GUARD}, {"limits.py": "MAX = 9000\n"},
         "pay.py", "raise", FLAG),
        # one letter constant, class constants, derived constants
        ({"a.py": "T = 30\n\ndef get(timeout=T):\n    pass\n"},
         {"a.py": "T = 5\n\ndef get(timeout=T):\n    pass\n"}, "a.py", "def get", FLAG),
        ({"a.py": "class C:\n    LIMIT = 30\n\n    def get(self):\n        send(self.LIMIT)\n"},
         {"a.py": "class C:\n    LIMIT = 5\n\n    def get(self):\n        send(self.LIMIT)\n"},
         "a.py", "send", FLAG),
        ({"a.py": "class C:\n    LIMIT = 30\n\n    def get(self, n=LIMIT):\n        pass\n"},
         {"a.py": "class C:\n    LIMIT = 5\n\n    def get(self, n=LIMIT):\n        pass\n"},
         "a.py", "def get", FLAG),
        ({"a.py": "BASE = 1\nWAIT = BASE * 10\n\ndef f():\n    sleep(WAIT)\n"},
         {"a.py": "BASE = 2\nWAIT = BASE * 10\n\ndef f():\n    sleep(WAIT)\n"},
         "a.py", "sleep", FLAG),
        ({"conf.py": "LIMIT = 30\n", "a.py": "import conf\n\ndef f():\n    send(conf.LIMIT)\n"},
         {"conf.py": "LIMIT = 5\n"}, "a.py", "send", FLAG),
        ({"c.ts": "export const LIMIT = 30;\n",
          "a.ts": "import * as conf from './c';\nexport function f() {\n  send(conf.LIMIT);\n}\n"},
         {"c.ts": "export const LIMIT = 5;\n"}, "a.ts", "send", FLAG),
        # a project that lives in a subfolder
        ({"api/app/c.py": "LIMIT = 30\n",
          "api/app/a.py": "from app.c import LIMIT\n\ndef f():\n    send(LIMIT)\n"},
         {"api/app/c.py": "LIMIT = 5\n"}, "api/app/a.py", "send", FLAG),
        # the name now comes from somewhere else
        ({"slow.py": "WAIT = 30\n", "fast.py": "WAIT = 2\n",
          "a.py": "from slow import WAIT\n\ndef f():\n    sleep(WAIT)\n"},
         {"a.py": "from fast import WAIT\n\ndef f():\n    sleep(WAIT)\n"},
         "a.py", "sleep", FLAG),
        # a constant moved to its own module, with the same value
        ({"a.py": "WAIT = 30\n\ndef f():\n    sleep(WAIT)\n"},
         {"a.py": "from consts import WAIT\n\ndef f():\n    sleep(WAIT)\n",
          "consts.py": "WAIT = 30\n"}, "a.py", "sleep", SAME),
    ],
)  # fmt: skip
def test_constants(make_tree, files, edit, path, cite, expected):
    assert outcome(make_tree, files, edit, path, cite) == expected


def test_removing_a_decorator_from_a_cited_method(make_tree):
    old = "class C {\n  @UseGuards(Admin)\n  @Delete()\n  remove(id) {\n    go(id);\n  }\n}\n"
    new = old.replace("  @UseGuards(Admin)\n", "")
    assert one_file(make_tree, "a.ts", old, new, "::C.remove") == FLAG


def test_a_statement_that_moves_to_another_callback(make_tree):
    old = (
        "export function setup(app) {\n"
        "  app.get('/admin', (req) => {\n    requireAdmin(req);\n    list();\n  });\n"
        "  app.get('/health', (req) => {\n    ping();\n  });\n}\n"
    )
    new = old.replace("    requireAdmin(req);\n", "").replace(
        "    ping();\n", "    requireAdmin(req);\n    ping();\n"
    )
    assert one_file(make_tree, "a.ts", old, new, "requireAdmin") == FLAG


@pytest.mark.parametrize(
    "path,old,new,cite,expected",
    [
        (  # a handler that cannot catch it
            "a.py",
            "def f():\n    try:\n        raise KeyError(1)\n    except OSError:\n        pass\n",
            "def f():\n    try:\n        raise KeyError(1)\n    except (OSError, ValueError):\n        pass\n",
            "raise KeyError",
            SAME,
        ),
        (  # a handler that passes it on
            "a.py",
            "def f():\n    raise KeyError(1)\n",
            "def f():\n    try:\n        raise KeyError(1)\n    except KeyError:\n        log()\n        raise\n",
            "raise KeyError",
            SAME,
        ),
        (
            "a.ts",
            "function f(x) {\n  throw new Error(x);\n}\n",
            "function f(x) {\n  try {\n    throw new Error(x);\n  } catch (e) {\n    throw e;\n  }\n}\n",
            "throw new",
            SAME,
        ),
        (  # adding a lock or a loop around code keeps what it did
            "a.py",
            "def f():\n    send()\n",
            "def f():\n    with lock:\n        send()\n",
            "send()",
            SAME,
        ),
        (  # a function that is now defined per platform still has the parameter
            "a.py",
            "def f(size=3):\n    pass\n",
            "if WINDOWS:\n    def f(size=3):\n        pass\nelse:\n    def f(size=3):\n        pass\n",
            "def f",
            SAME,
        ),
        (  # types in a type position are content
            "a.ts",
            "interface O {\n  run(job: Job): void;\n}\n",
            "interface O {\n  run(job: Task): void;\n}\n",
            "run(",
            FLAG,
        ),
        (
            "a.ts",
            "type H = (opts: { a: number }) => void;\n",
            "type H = (opts: { a: number; b: number }) => void;\n",
            "type H",
            FLAG,
        ),
    ],
)
def test_changes_that_do_and_do_not_matter(make_tree, path, old, new, cite, expected):
    result = outcome(make_tree, {path: old}, {path: new}, path, cite)
    assert result == expected


def test_a_case_that_falls_through_into_the_cited_one(make_tree):
    old = 'function f(r) {\n  switch (r) {\n    case "owner":\n      return true;\n  }\n}\n'
    new = old.replace('case "owner":', 'case "guest":\n    case "owner":')
    assert outcome(make_tree, {"a.ts": old}, {"a.ts": new}, "a.ts", "return true") == FLAG
