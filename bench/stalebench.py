#!/usr/bin/env python3
"""StaleBench: how well can a memory system tell that a code memory is outdated?

Method
  1. Pick an old commit. Generate facts from its source code ("`retries` of
     `Client.get` defaults to 3"). Each fact cites the lines that prove it.
  2. Jump forward N commits. Work out from the syntax tree whether each fact is
     still true. This is the ground truth.
  3. Ask every detector whether it would flag the memory. Detectors only see the
     citation, never the fact, so none of them is told the answer.

No language model is involved, so results are exactly reproducible.
"""

from __future__ import annotations

import argparse
import ast
import difflib
import json
import random
import subprocess
import sys
import time
import warnings
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from cogni.detectors import DETECTORS, check  # noqa: E402
from cogni.evidence import capture  # noqa: E402

CITATION_STYLES = ("exact", "padded", "whole-symbol")
# "testsuite" (werkzeug, flask, jinja) and "t" (kombu) are test folders too.
EXCLUDED_PARTS = {"tests", "test", "testsuite", "t", "docs", "examples", "benchmarks", "scripts"}


def split_like_editor(source: str) -> list[str]:
    return source.replace("\r\n", "\n").replace("\r", "\n").removesuffix("\n").split("\n")


# --------------------------------------------------------------------- git ---


class Repo:
    def __init__(self, path: Path):
        self.path = path
        self._cat = subprocess.Popen(
            ["git", "-C", str(path), "cat-file", "--batch"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        self._blobs: dict[str, str] = {}

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(self.path), *args],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        ).stdout

    def history(self) -> list[str]:
        """First-parent commits, oldest first."""
        return self.git("rev-list", "--first-parent", "--reverse", "HEAD").split()

    def blob(self, sha: str) -> str:
        if sha not in self._blobs:
            self._cat.stdin.write(f"{sha}\n".encode())
            self._cat.stdin.flush()
            size = int(self._cat.stdout.readline().split()[2])
            data = self._cat.stdout.read(size + 1)[:-1]
            self._blobs[sha] = data.decode("utf-8", "replace")
        return self._blobs[sha]


def renames_between(repo: Repo, old: str, new: str) -> dict[str, str]:
    out = repo.git("diff", "-M", "--name-status", "--diff-filter=R", "-l0", old, new)
    return {a: b for _, a, b in (line.split("\t") for line in out.splitlines())}


class CommitTree:
    """The repository as of one commit, library code only."""

    def __init__(self, repo: Repo, commit: str):
        self.repo = repo
        self.files: dict[str, str] = {}
        for line in repo.git("ls-tree", "-r", commit).splitlines():
            meta, path = line.split("\t", 1)
            mode, kind, sha = meta.split()
            if kind != "blob" or mode == "120000" or not path.endswith(".py"):
                continue
            self.files[path] = sha
        self._library = [p for p in sorted(self.files) if is_library(p)]
        # Files that git moved between the old and this commit (`git diff -M`), given to the
        # detector the way a working tree gets them from `git log -M`. Set by `run_repo`.
        self.moves: dict[str, str] = {}

    def renamed_files(self, path: str) -> list[str]:
        there = self.moves.get(path)
        return [there] if there and self.read(there) is not None else []

    def read(self, path: str) -> str | None:
        sha = self.files.get(path)
        return None if sha is None else self.repo.blob(sha)

    def code_files(self, like: str) -> list[str]:
        return self._library

    def python_files(self) -> list[str]:
        return self._library


def is_library(path: str) -> bool:
    parts = Path(path).parts
    return not (EXCLUDED_PARTS & set(parts[:-1])) and not parts[-1].startswith(
        ("test_", "conftest")
    )


# ------------------------------------------------------------------ claims ---
# This section is deliberately independent of cogni.evidence: it defines what is
# *true*, and must not share code with the thing being graded.

_trees: dict[str, ast.Module | None] = {}


def module(source: str) -> ast.Module | None:
    if source not in _trees:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant):
                    node.kind = None  # u'x' and 'x' are the same value
            _trees[source] = tree
        except (SyntaxError, ValueError):
            _trees[source] = None
    return _trees[source]


DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def children(node) -> list:
    """Statements directly in this scope, looking through if/try/with blocks."""
    out = []
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.stmt):
            out.append(child)
            if not isinstance(child, DEFS):
                out.extend(children(child))
        elif isinstance(child, (ast.excepthandler, ast.match_case)):
            out.extend(children(child))
    return out


def lookup(tree: ast.Module, qualname: str) -> list:
    nodes = [tree]
    for part in filter(None, qualname.split(".")):
        nodes = [c for n in nodes for c in children(n) if isinstance(c, DEFS) and c.name == part]
    return nodes


def walk_scopes(tree: ast.Module):
    stack = [("", tree)]
    while stack:
        name, node = stack.pop()
        yield name, node
        for child in children(node):
            if isinstance(child, DEFS):
                stack.append((f"{name}.{child.name}" if name else child.name, child))


def arguments(fn):
    a = fn.args
    positional = a.posonlyargs + a.args
    pad = [None] * (len(positional) - len(a.defaults))
    yield from zip(positional, pad + list(a.defaults))
    yield from zip(a.kwonlyargs, a.kw_defaults)


def signature_fact(fn) -> tuple[str]:
    """The whole parameter list as one fact: the kind and name of every parameter, in call
    order; keyword-only ones are a set (their order does not matter), defaults and type
    hints are left out."""
    a = fn.args
    parts = [f"posonly {x.arg}" for x in a.posonlyargs] + [f"param {x.arg}" for x in a.args]
    if a.vararg:
        parts.append(f"vararg {a.vararg.arg}")
    parts += sorted(f"kwonly {x.arg}" for x in a.kwonlyargs)
    if a.kwarg:
        parts.append(f"kwarg {a.kwarg.arg}")
    return (", ".join(parts),)


def is_literal(node) -> bool:
    try:
        ast.literal_eval(node)
        return True
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return False


def call_name(node: ast.Call) -> str:
    return ast.unparse(node.func)


def own_calls(statement):
    """Calls made by a statement itself, not by blocks nested inside it."""
    for child in ast.iter_child_nodes(statement):
        # Not only expressions: `with f() as x` holds its call in a `withitem`.
        if not isinstance(child, (ast.stmt, ast.excepthandler, ast.match_case)):
            yield from (n for n in ast.walk(child) if isinstance(n, ast.Call))


def facts_of(node, kind: str) -> set:
    """Every fact of one kind that holds for one scope node."""
    if kind == "default" and not isinstance(node, (ast.Module, ast.ClassDef)):
        return {(a.arg, ast.unparse(d)) for a, d in arguments(node) if d is not None}
    if kind == "param" and not isinstance(node, (ast.Module, ast.ClassDef)):
        return {(a.arg,) for a, _ in arguments(node)}
    if kind == "signature" and not isinstance(node, (ast.Module, ast.ClassDef)):
        return {signature_fact(node)}
    if kind == "constant" and isinstance(node, (ast.Module, ast.ClassDef)):
        last = {}
        for c in children(node):
            if isinstance(c, ast.Assign) and len(c.targets) == 1:
                target, value = c.targets[0], c.value
            elif isinstance(c, ast.AnnAssign) and c.value is not None:
                target, value = c.target, c.value
            else:
                continue
            if isinstance(target, ast.Name):
                last[target.id] = ast.unparse(value)
        return set(last.items())
    if kind == "method" and isinstance(node, ast.ClassDef):
        return {(c.name,) for c in children(node) if isinstance(c, DEFS[:2])}
    if kind == "base" and isinstance(node, ast.ClassDef):
        return {(ast.unparse(b),) for b in node.bases}
    if kind == "raises" and isinstance(node, DEFS[:2]):
        out = set()
        for c in children(node):
            if isinstance(c, ast.Raise) and c.exc is not None:
                exc = c.exc.func if isinstance(c.exc, ast.Call) else c.exc
                out.add((ast.unparse(exc),))
        return out
    if kind == "calls" and isinstance(node, DEFS[:2]):
        return {
            (call_name(n),) for c in children(node) if not isinstance(c, DEFS) for n in own_calls(c)
        }
    return set()


def source_file(tree, from_path: str, level: int, dotted: str) -> str | None:
    """Which file in the repository does `from <dotted> import ...` refer to?"""
    tail = dotted.split(".") if dotted else []
    if level:
        base = list(Path(from_path).parts[:-1])
        base = base[: len(base) - (level - 1)]
        roots = [base]
    else:
        roots = [[], ["src"]]
    for root in roots:
        stem = "/".join(root + tail)
        for candidate in (f"{stem}.py", f"{stem}/__init__.py" if stem else "__init__.py"):
            if tree.read(candidate) is not None:
                return candidate
    return None


def same_module(paths: list[str], original: str) -> list[str]:
    """Narrow candidates to the same module under another root (pkg/ -> src/pkg/)."""
    exact = [
        p for p in paths if f"/{p}".endswith(f"/{original}") or f"/{original}".endswith(f"/{p}")
    ]
    return exact if len(exact) == 1 else paths


def named_value(tree, path: str, name: str, hops: int = 3) -> str | None:
    """The literal behind a module-level name, following imports."""
    source = tree.read(path)
    root = None if source is None else module(source)
    if root is None:
        return None
    constants = dict(facts_of(root, "constant"))
    if name in constants:
        value = ast.parse(constants[name], mode="eval").body
        return constants[name] if is_literal(value) else None
    for c in children(root):
        if isinstance(c, ast.ImportFrom) and hops:
            for alias in c.names:
                if (alias.asname or alias.name) == name:
                    target = source_file(tree, path, c.level, c.module or "")
                    return target and named_value(tree, target, alias.name, hops - 1)
    return None


def guarded_raises(node) -> set:
    """(exception, condition) pairs: `if <condition>: raise <exception>`."""
    out = set()
    for c in children(node):
        if isinstance(c, ast.If):
            for inner in c.body:
                if isinstance(inner, ast.Raise) and inner.exc is not None:
                    exc = inner.exc.func if isinstance(inner.exc, ast.Call) else inner.exc
                    out.add((ast.unparse(exc), ast.unparse(c.test)))
    return out


def effective_defaults(tree, path: str, node) -> set:
    out = set()
    for arg, default in arguments(node):
        if default is None:
            continue
        if isinstance(default, ast.Name):
            value = named_value(tree, path, default.id)
            if value is not None:
                out.add((arg.arg, value))
        elif is_literal(default):
            out.add((arg.arg, ast.unparse(default)))
    return out


def generate(tree: CommitTree) -> list[dict]:
    """All claims that can be made about the library code at one commit."""
    claims = []

    def add(kind, path, qual, fact, node):
        claims.append(
            {
                "kind": kind,
                "path": path,
                "qual": qual,
                "fact": fact,
                "start": node.lineno,
                "end": node.end_lineno,
            }
        )

    for path in tree.python_files():
        root = module(tree.read(path))
        if root is None:
            continue
        for qual, node in walk_scopes(root):
            if len(lookup(root, qual)) != 1:
                continue  # overloaded or redefined names are ambiguous
            if isinstance(node, DEFS[:2]):
                params = [a for a, _ in arguments(node) if a.arg not in ("self", "cls")]
                if params:
                    # "`f` takes parameters a, b, c": cites the header, up to its last parameter
                    a = node.args
                    nodes = [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg]
                    nodes += [*a.defaults, *[d for d in a.kw_defaults if d]]
                    last = max(n.end_lineno or n.lineno for n in nodes if n)
                    claims.append(
                        {
                            "kind": "signature",
                            "path": path,
                            "qual": qual,
                            "fact": signature_fact(node),
                            "start": node.lineno,
                            "end": max(node.lineno, last),
                        }
                    )
                for arg, default in arguments(node):
                    if arg.arg in ("self", "cls"):
                        continue
                    add("param", path, qual, (arg.arg,), arg)
                    if isinstance(default, ast.Name) and default.id.lstrip("_").isupper():
                        value = named_value(tree, path, default.id)
                        if value is not None:
                            add("indirect-default", path, qual, (arg.arg, value), default)
                    if default is not None and is_literal(default):
                        add("default", path, qual, (arg.arg, ast.unparse(default)), default)
                for c in children(node):
                    if isinstance(c, ast.Raise) and c.exc is not None:
                        exc = c.exc.func if isinstance(c.exc, ast.Call) else c.exc
                        add("raises", path, qual, (ast.unparse(exc),), c)
                    elif isinstance(c, ast.If):
                        # Cites only the `raise` line; the claim includes the condition.
                        for inner in c.body:
                            if isinstance(inner, ast.Raise) and inner.exc is not None:
                                exc = (
                                    inner.exc.func if isinstance(inner.exc, ast.Call) else inner.exc
                                )
                                add(
                                    "raises-when",
                                    path,
                                    qual,
                                    (ast.unparse(exc), ast.unparse(c.test)),
                                    inner,
                                )
                    elif isinstance(c, (ast.Assign, ast.Expr, ast.Return, ast.AnnAssign)):
                        for call in own_calls(c):
                            name = call_name(call)
                            if len(name) < 40 and "(" not in name:
                                add("calls", path, qual, (name,), c)
                                break
            else:
                constants = dict(facts_of(node, "constant"))
                for c in children(node):
                    if isinstance(c, (ast.Assign, ast.AnnAssign)) and c.value is not None:
                        target = c.targets[0] if isinstance(c, ast.Assign) else c.target
                        if (
                            isinstance(target, ast.Name)
                            and is_literal(c.value)
                            and constants.get(target.id) == ast.unparse(c.value)
                        ):
                            add("constant", path, qual, (target.id, ast.unparse(c.value)), c)
                if isinstance(node, ast.ClassDef):
                    for base in node.bases:
                        add("base", path, qual, (ast.unparse(base),), base)
                    for c in children(node):
                        if isinstance(c, DEFS[:2]) and not c.name.startswith("__"):
                            claims.append(
                                {
                                    "kind": "method",
                                    "path": path,
                                    "qual": qual,
                                    "fact": (c.name,),
                                    "start": c.lineno,
                                    "end": c.lineno,
                                }
                            )
    return claims


def sample(claims: list[dict], per_kind: int, rng: random.Random) -> list[dict]:
    by_kind = defaultdict(list)
    for c in claims:
        by_kind[c["kind"]].append(c)
    picked = []
    for kind in sorted(by_kind):
        picked += rng.sample(by_kind[kind], min(per_kind, len(by_kind[kind])))
    return picked


class Truth:
    """Is a claim still true in a later snapshot?"""

    def __init__(
        self,
        tree: CommitTree,
        renames: dict[str, str] | None = None,
        old: CommitTree | None = None,
    ):
        self.tree = tree
        self.renames = renames or {}  # git's own rename detection
        self.old = old  # the snapshot the claims were made at; needed for the rename key
        self._index: dict[str, list[str]] | None = None

    def index(self) -> dict[str, list[str]]:
        if self._index is None:
            self._index = defaultdict(list)
            for path in self.tree.python_files():
                root = module(self.tree.read(path))
                if root is not None:
                    for qual, _ in walk_scopes(root):
                        if qual:
                            self._index[qual].append(path)
        return self._index

    def holds_at(self, claim: dict, path: str) -> bool | None:
        """None means the subject itself is not in this file."""
        source = self.tree.read(path)
        root = None if source is None else module(source)
        if root is None:
            return None
        nodes = lookup(root, claim["qual"])
        if not nodes:
            return None
        if claim["kind"] == "indirect-default":
            return any(
                tuple(claim["fact"]) in effective_defaults(self.tree, path, n)
                for n in nodes
                if isinstance(n, DEFS[:2])
            )
        if claim["kind"] == "raises-when":
            return any(tuple(claim["fact"]) in guarded_raises(n) for n in nodes)
        return any(tuple(claim["fact"]) in facts_of(n, claim["kind"]) for n in nodes)

    def __call__(self, claim: dict) -> tuple[bool, bool]:
        """(true following moved code, true at the original path only)."""
        at_path = self.holds_at(claim, claim["path"])
        if at_path is not None:
            return at_path, at_path
        renamed = self.renames.get(claim["path"])
        if renamed:
            there = self.holds_at(claim, renamed)
            if there is not None:
                return there, False
        if claim["qual"]:
            homes = sorted(set(self.index().get(claim["qual"], [])))
        else:  # module constant whose file is gone: look for the same name
            homes = [
                p
                for p in self.tree.python_files()
                if self.tree.read(claim["path"]) is None and self.holds_at(claim, p)
            ]
        homes = same_module(homes, claim["path"])
        moved = len(homes) == 1 and bool(self.holds_at(claim, homes[0]))
        return moved, False

    # The rename-aware key. `__call__` above is strict: a claim about `get` is false once
    # `get` has another name. This asks the other question, with code that does not import
    # Cogni: did the cited symbol (or its class) only get a new name?

    def pure_rename(self, claim: dict) -> dict | None:
        """Where the claim's subject went when only its name changed, else None.

        A pure rename here is exact: the new definition has the same syntax tree as the old
        one, name aside, and its name was not in the old file. A constant is renamed when it
        is the only new constant of the scope with the same value and the old name is gone.
        Returns a claim about the new name, or None when there is no unique such place."""
        if self.old is None:
            return None
        old_root = module(self.old.read(claim["path"]) or "")
        where = claim["path"] if self.tree.read(claim["path"]) is not None else None
        where = where or self.renames.get(claim["path"])
        new_root = module(self.tree.read(where) or "") if where else None
        if old_root is None or new_root is None or where is None:
            return None
        parts = claim["qual"].split(".") if claim["qual"] else []
        for i in range(1, len(parts) + 1):
            prefix = ".".join(parts[:i])
            if lookup(new_root, prefix):
                continue
            old_nodes = lookup(old_root, prefix)
            if len(old_nodes) != 1:
                return None
            want = normalised_dump(old_nodes[0])
            known = {q for q, _ in walk_scopes(old_root)}
            found = [
                q
                for q, n in walk_scopes(new_root)
                if q and q not in known and normalised_dump(n) == want
            ]
            if len(found) != 1:
                return None
            return dict(claim, qual=found[0] + claim["qual"][len(prefix) :], path=where)
        if claim["kind"] == "constant":
            old_nodes = lookup(old_root, claim["qual"]) if claim["qual"] else [old_root]
            new_nodes = lookup(new_root, claim["qual"]) if claim["qual"] else [new_root]
            if len(old_nodes) == 1 and len(new_nodes) == 1:
                name, value = claim["fact"]
                before = dict(facts_of(old_nodes[0], "constant"))
                now = dict(facts_of(new_nodes[0], "constant"))
                options = [n for n, v in now.items() if v == value and n not in before]
                if name not in now and len(options) == 1:
                    return dict(claim, fact=(options[0], value), path=where)
        return None

    SIMILAR = 0.8  # share of lines two definitions must have in common to be called one symbol
    CLEAR = 0.1  # how far ahead of the next best candidate it must be

    def similar_rename(self, claim: dict) -> dict | None:
        """Looser than `pure_rename`: the one new definition that reads (line by line) like the
        old one, with the old name gone. Written and fixed before looking at what Cogni does."""
        if self.old is None:
            return None
        old_root = module(self.old.read(claim["path"]) or "")
        where = claim["path"] if self.tree.read(claim["path"]) is not None else None
        where = where or self.renames.get(claim["path"])
        new_root = module(self.tree.read(where) or "") if where else None
        if old_root is None or new_root is None or where is None:
            return None
        parts = claim["qual"].split(".") if claim["qual"] else []
        for i in range(1, len(parts) + 1):
            prefix = ".".join(parts[:i])
            if lookup(new_root, prefix):
                continue
            old_nodes = lookup(old_root, prefix)
            if len(old_nodes) != 1 or not isinstance(old_nodes[0], DEFS):
                return None
            known = {q for q, _ in walk_scopes(old_root)}
            want = definition_lines(old_nodes[0])
            scored = sorted(
                (
                    (difflib.SequenceMatcher(None, want, definition_lines(n)).ratio(), q)
                    for q, n in walk_scopes(new_root)
                    if q and q not in known and isinstance(n, DEFS)
                ),
                reverse=True,
            )
            if not scored or scored[0][0] < self.SIMILAR:
                return None
            if len(scored) > 1 and scored[1][0] > scored[0][0] - self.CLEAR:
                return None
            return dict(claim, qual=scored[0][1] + claim["qual"][len(prefix) :], path=where)
        return None


def definition_lines(node) -> list[str]:
    """The source lines of a definition, its own name blanked, formatting normalised."""
    copy = ast.parse(ast.unparse(node)).body[0]
    copy.name = "_"
    return ast.unparse(copy).splitlines()


def normalised_dump(node) -> str:
    """The syntax tree of a definition with its own name left out."""
    if not isinstance(node, DEFS):
        return ""
    copy = ast.parse(ast.unparse(node)).body[0]  # a private copy, so that the name can be blanked
    for child in ast.walk(copy):
        if isinstance(child, ast.Constant):
            child.kind = None
    copy.name = ""
    return ast.dump(copy)


def after_renames(claim: dict, renames: list) -> dict:
    """The same claim, about the names Cogni says the code has now."""
    qual, fact = claim["qual"], list(claim["fact"])
    for kind, old, new in renames:
        if kind == "scope" and (qual == old or qual.startswith(old + ".")):
            qual = new + qual[len(old) :]
        elif kind == "name" and claim["kind"] == "constant" and fact and fact[0] == old:
            fact[0] = new
    return dict(claim, qual=qual, fact=tuple(fact))


def rename_columns(truth, claim: dict, anchor, new_tree) -> dict:
    """What Cogni said, whether it followed a rename or a move, and what the key says about it."""
    verdict = check(anchor, new_tree)
    out = {"status": verdict.status, "how": verdict.how, "path": verdict.path}
    if verdict.how:
        out["renames"] = [list(r) for r in verdict.renames]
        out["claim"] = {"path": claim["path"], "qual": claim["qual"], "fact": list(claim["fact"])}
        about = after_renames(claim, out["renames"])
        # Does the claim hold of the place Cogni pointed at? (judged by the answer key's code)
        out["holds_there"] = bool(truth.holds_at(about, verdict.path))
    pure = truth.pure_rename(claim)
    if pure is not None:
        out["pure_rename"] = {"holds": bool(truth.holds_at(pure, pure["path"]))}
    similar = truth.similar_rename(claim)
    if similar is not None:
        out["similar_rename"] = {"holds": bool(truth.holds_at(similar, similar["path"]))}
        if verdict.how:  # does the key see the same place?
            about = after_renames(claim, out.get("renames", []))
            out["similar_rename"]["same_place"] = (
                about["qual"] == similar["qual"] and verdict.path == similar["path"]
            )
    return out


# --------------------------------------------------------------- the run -----


def cite(claim: dict, source: str, style: str) -> tuple[int, int]:
    start, end = claim["start"], claim["end"]
    total = len(source.splitlines())
    if style == "padded":  # a careless citation: three extra lines each side
        return max(1, start - 3), min(total, end + 3)
    if style == "whole-symbol" and claim["qual"]:
        node = lookup(module(source), claim["qual"])[0]
        first = min([node.lineno] + [d.lineno for d in node.decorator_list])
        return first, node.end_lineno
    return start, end


def run_repo(path: Path, bases: int, horizons: list[int], per_kind: int, seed: int) -> list[dict]:
    repo = Repo(path)
    history = repo.history()
    rng = random.Random(f"{seed}:{path.name}")
    # Spread starting points over the second half of history.
    first, last = len(history) // 2, len(history) - 1 - min(horizons)
    starts = [first + (last - first) * i // max(1, bases - 1) for i in range(bases)]
    rows = []
    for start in starts:
        old = CommitTree(repo, history[start])
        claims = sample(generate(old), per_kind, rng)
        anchors = {}
        for i, claim in enumerate(claims):
            source = old.read(claim["path"])
            for style in CITATION_STYLES:
                anchors[i, style] = capture(
                    claim["path"], source, *cite(claim, source, style), tree=old
                )
        for horizon in horizons:
            if start + horizon >= len(history):
                continue
            new = CommitTree(repo, history[start + horizon])
            moves = renames_between(repo, history[start], history[start + horizon])
            new.moves = moves
            truth = Truth(new, moves, old)
            for i, claim in enumerate(claims):
                true_moved, true_strict = truth(claim)
                for style in CITATION_STYLES:
                    anchor = anchors[i, style]
                    rows.append(
                        {
                            "repo": path.name,
                            "base": history[start][:10],
                            "horizon": horizon,
                            "kind": claim["kind"],
                            "style": style,
                            "true": true_moved,
                            "true_strict": true_strict,
                            "flag": {n: d(anchor, new) for n, d in DETECTORS.items()},
                            "cogni": rename_columns(truth, claim, anchor, new),
                        }
                    )
    return rows


def score(rows: list[dict], name: str, truth_key: str = "true") -> dict:
    tp = fp = fn = tn = 0
    for r in rows:
        stale, flagged = not r[truth_key], r["flag"][name]
        tp += stale and flagged
        fn += stale and not flagged
        fp += (not stale) and flagged
        tn += (not stale) and not flagged
    recall = tp / (tp + fn) if tp + fn else float("nan")
    false_alarm = fp / (fp + tn) if fp + tn else float("nan")
    precision = tp / (tp + fp) if tp + fp else float("nan")
    f1 = 2 * tp / (2 * tp + fp + fn) if tp else 0.0
    return {
        "caught": recall,
        "false_alarm": false_alarm,
        "precision": precision,
        "f1": f1,
        "balanced_accuracy": (recall + 1 - false_alarm) / 2,
        "n": len(rows),
        "stale": tp + fn,
    }


def table(rows: list[dict], truth_key: str = "true") -> str:
    out = [
        "| Detector | Outdated memories caught | False alarms on true memories | Precision | F1 |",
        "|---|---|---|---|---|",
    ]
    for name in DETECTORS:
        s = score(rows, name, truth_key)
        precision = "n/a" if s["precision"] != s["precision"] else f"{s['precision']:.1%}"
        out.append(
            f"| {name} | {s['caught']:.1%} | {s['false_alarm']:.1%} | {precision} | {s['f1']:.2f} |"
        )
    return "\n".join(out)


def report(rows: list[dict], args, heads: dict) -> None:
    for style in CITATION_STYLES:
        subset = [r for r in rows if r["style"] == style]
        s = score(subset, "cogni")
        print(f"\n### {style} citations ({s['n']} checks, {s['stale']} outdated)\n")
        print(table(subset))
    for kind in ("indirect-default", "raises-when"):
        hard = [r for r in rows if r["style"] == "exact" and r["kind"] == kind]
        if hard:
            s = score(hard, "cogni")
            print(f"\n### {kind} claims only ({s['n']} checks, {s['stale']} outdated)\n")
            print(table(hard))

    if args.out:
        summary = {
            "config": {
                "bases": args.bases,
                "horizons": args.horizons,
                "per_kind": args.per_kind,
                "seed": args.seed,
                "heads": heads,
            },
            "scores": {
                style: {n: score([r for r in rows if r["style"] == style], n) for n in DETECTORS}
                for style in CITATION_STYLES
            },
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
        args.out.with_suffix(".rows.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8", newline="\n"
        )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("repos", nargs="+", type=Path, help="paths to local git clones")
    ap.add_argument("--bases", type=int, default=8)
    ap.add_argument("--horizons", type=int, nargs="+", default=[25, 100, 400])
    ap.add_argument("--per-kind", type=int, default=25)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, help="write raw rows and scores as JSON")
    args = ap.parse_args()

    rows, heads = [], {}
    for path in args.repos:
        started = time.time()
        got = run_repo(path, args.bases, args.horizons, args.per_kind, args.seed)
        heads[path.name] = Repo(path).git("rev-parse", "HEAD").strip()
        print(f"{path.name}: {len(got)} rows in {time.time() - started:.0f}s", file=sys.stderr)
        rows += got

    report(rows, args, heads)


if __name__ == "__main__":
    main()
