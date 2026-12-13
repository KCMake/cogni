"""Before/after code pairs used to show that cautions never change a verdict.

`python tests/verdict_corpus.py --write PATH` records what the detector says for
every pair. The committed file `data/verdicts_before_new_cautions.json` was written
with the detector as it was before the cautions for unreachable code, swallowed
errors, decorator order and class options were added (commit 7a091e6). The test in
`test_cautions_more.py` checks that the current detector still gives the same
status, location and lost facts for each pair.

One row was edited by hand for detector version 4: `ts:func:7:const LIMIT = 5` now reports
line 4 as the place of the facts that are still found (the new `const LIMIT` fact), where
it reported none. Its status and lost facts are unchanged.

Six rows were edited for rename following: `py:func:30:*` and `ts:loop:21:*` rename the whole
cited function without changing its body, which used to be `missing` and is now `moved` (the
new name is in `Verdict.renames`). No other row changed.
"""

import json
import sys
from pathlib import Path

PY_BASES = {
    "func": (
        "def f(u, retries=3):\n    log(u)\n    db.delete(u.id)\n    LIMIT = 5\n    return u.name\n",
        ["db.delete", "LIMIT = 5", "return u.name", "log(u)"],
    ),
    "loop": (
        "def g(items):\n    for x in items:\n        if x.skip:\n            continue\n"
        "        send(x)\n    return len(items)\n",
        ["send(x)", "return len(items)"],
    ),
    "klass": (
        "@a\n@b\nclass A(B, C):\n    size = 10\n\n    def run(self, n=2):\n"
        "        db.delete(n)\n        return self.size\n",
        ["size = 10", "db.delete", "return self.size"],
    ),
    "guarded": (
        "def h(user):\n    if not user.is_admin:\n        raise PermissionError\n"
        "    try:\n        fetch(user)\n    except KeyError:\n        pass\n    save(user)\n",
        ["save(user)", "fetch(user)"],
    ),
}
PY_EDITS = [
    ("    log(u)\n", "    log(u)\n    return\n"),
    ("    log(u)\n", "    log(u)\n    raise ValueError\n"),
    (
        "    db.delete(u.id)\n",
        "    try:\n        db.delete(u.id)\n    except Exception:\n        pass\n",
    ),
    ("    db.delete(u.id)\n", "    try:\n        db.delete(u.id)\n    finally:\n        log(u)\n"),
    ("    db.delete(u.id)\n", "    # gone\n    db.delete( u.id )\n"),
    ("retries=3", "retries=4"),
    ("def f(u, retries=3)", "def f(u)"),
    ("def f(u, retries=3)", "def f(retries, u)"),
    ("LIMIT = 5", "LIMIT = 6"),
    ("    log(u)\n", ""),
    ("    db.delete(u.id)\n    LIMIT = 5\n", "    LIMIT = 5\n    db.delete(u.id)\n"),
    ("    if x.skip:\n            continue\n", "    break\n"),
    ("        send(x)\n", "        break\n        send(x)\n"),
    ("        send(x)\n", "        with suppress(Exception):\n            send(x)\n"),
    ("@a\n@b\n", "@b\n@a\n"),
    ("@a\n@b\n", "@a\n"),
    ("@a\n@b\n", "@a(1)\n@b\n"),
    ("(B, C)", "(C, B)"),
    ("(B, C)", "(B, C, metaclass=M)"),
    ("(B, C)", "(B)"),
    ("size = 10", "size = 11"),
    ("        raise PermissionError\n", "        return\n"),
    ("    if not user.is_admin:\n        raise PermissionError\n", ""),
    ("    except KeyError:\n        pass\n", "    except Exception:\n        pass\n"),
    ("    except KeyError:\n        pass\n", "    except Exception:\n        raise\n"),
    ("db.delete(u.id)", "db.remove(u.id)"),
    ("    db.delete(u.id)\n", ""),
    ("return u.name", "return u.id"),
    ("send(x)", "send(x, 1)"),
    ("save(user)", "save(user, now)"),
    ("def f(u", "def ff(u"),
    ("db.delete(n)", "db.remove(n)"),
    ("    log(u)\n", "    return\n"),
    ("    save(user)\n", "    return\n    save(user, 1)\n"),
    ("    db.delete(u.id)\n", "    try:\n        db.remove(u.id)\n    except:\n        pass\n"),
    ("class A(B, C)", "class A(C, B, D)"),
    ("def run(self, n=2)", "def run(self, n=3)"),
]
TS_BASES = {
    "func": (
        "export function remove(u: User, n = 3) {\n  log(u)\n  db.delete(u.id)\n"
        "  const LIMIT = 5\n  return u.name\n}\n",
        ["db.delete", "const LIMIT = 5", "return u.name", "log(u)"],
    ),
    "loop": (
        "function g(items: Item[]) {\n  for (const x of items) {\n    if (x.skip) continue\n"
        "    send(x)\n  }\n  return items.length\n}\n",
        ["send(x)", "return items.length"],
    ),
    "klass": (
        "@a()\n@b()\nclass A implements X, Y {\n  size = 10\n  run(n = 2) {\n"
        "    db.delete(n)\n    return this.size\n  }\n}\n",
        ["size = 10", "db.delete", "return this.size"],
    ),
}
TS_EDITS = [
    ("  log(u)\n", "  log(u)\n  return\n"),
    ("  log(u)\n", "  log(u)\n  throw new Error('x')\n"),
    ("  db.delete(u.id)\n", "  try {\n    db.delete(u.id)\n  } catch {}\n"),
    ("  db.delete(u.id)\n", "  try {\n    db.delete(u.id)\n  } catch (e) {\n    throw e\n  }\n"),
    ("  db.delete(u.id)\n", "  try {\n    db.delete(u.id)\n  } finally {\n    log(u)\n  }\n"),
    ("  db.delete(u.id)\n", "  // gone\n  db.delete( u.id );\n"),
    ("n = 3", "n = 4"),
    ("const LIMIT = 5", "const LIMIT = 6"),
    ("  log(u)\n", ""),
    ("    if (x.skip) continue\n", "    break\n"),
    ("    send(x)\n", "    break\n    send(x)\n"),
    ("@a()\n@b()\n", "@b()\n@a()\n"),
    ("@a()\n@b()\n", "@a()\n"),
    ("@a()\n@b()\n", "@a(1)\n@b()\n"),
    ("implements X, Y", "implements Y, X"),
    ("implements X, Y", "implements X"),
    ("size = 10", "size = 11"),
    ("db.delete(u.id)", "db.remove(u.id)"),
    ("  db.delete(u.id)\n", ""),
    ("return u.name", "return u.id"),
    ("send(x)", "send(x, 1)"),
    ("function g(", "function gg("),
    ("db.delete(n)", "db.remove(n)"),
    ("  log(u)\n", "  return\n"),
    ("  db.delete(u.id)\n", "  try {\n    db.remove(u.id)\n  } catch {}\n"),
    ("class A implements X, Y", "class A implements Y, X, Z"),
    ("run(n = 2)", "run(n = 3)"),
]


class DictTree:
    def __init__(self, files):
        self.files = files

    def read(self, path):
        return self.files.get(path)

    def code_files(self, like):
        suffix = ".py" if like.endswith(".py") else (".ts", ".tsx")
        return sorted(p for p in self.files if p.endswith(suffix))


def pairs():
    out = []
    for kind, bases, edits, path in (
        ("py", PY_BASES, PY_EDITS, "m.py"),
        ("ts", TS_BASES, TS_EDITS, "m.ts"),
    ):
        for name, (before, cited) in bases.items():
            for number, (old, new) in enumerate(edits):
                if old not in before:
                    continue
                for needle in cited:
                    out.append(
                        (
                            f"{kind}:{name}:{number}:{needle}",
                            path,
                            before,
                            before.replace(old, new, 1),
                            needle,
                        )
                    )
    return out


def verdict_row(check, anchor_cls, capture, tree_cls, path, before, after, needle):
    lines = before.split("\n")
    line = next(i for i, text in enumerate(lines, 1) if needle in text)
    anchor = capture(path, before, line, line, tree=tree_cls({path: before}))
    anchor = anchor_cls.from_dict(anchor.to_dict())
    got = check(anchor, tree_cls({path: after}))
    return [got.status, got.path, list(got.lines or ()), [list(x) for x in got.lost]]


def record(src):
    sys.path.insert(0, src)
    from cogni.detectors import check
    from cogni.evidence import Anchor, capture

    return {
        id_: verdict_row(check, Anchor, capture, DictTree, path, before, after, needle)
        for id_, path, before, after, needle in pairs()
    }


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--write":
        Path(sys.argv[3]).write_text(json.dumps(record(sys.argv[2]), indent=0, sort_keys=True))
    else:
        sys.exit("usage: verdict_corpus.py --write SRC_DIR OUT.json")
