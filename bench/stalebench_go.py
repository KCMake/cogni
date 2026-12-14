#!/usr/bin/env python3
"""StaleBench for Go.

Same method as `stalebench.py` and `stalebench_ts.py`: write down facts at an old commit, jump
forward, and ask each detector whether it would flag the citation. What is *true* is decided by
Go's own tooling (`go_truth/main.go`: go/parser, go/ast and go/scanner), never by Cogni's
tree-sitter reading of the same file.

Needs the Go toolchain (`go` on PATH, or /usr/local/go/bin) and the optional Go grammar for
Cogni (`pip install 'cogni-memory[go]'`). Standard library only on the Go side.

Fact families (the `kind` column of the report):

  constant     a package-level `const` with a literal value, typed or from an iota group
  var          a package-level `var` with a literal value
  field        a struct field: name, type and tag
  imethod      a method of an interface: name and signature
  embed        an embedded type of an interface
  receiver     the receiver type of a method
  param        a parameter: name and type (variadic `...T` included)
  result       a result: position, name and type
  guard-exit   `if cond { return ... }` (also panic, os.Exit, log.Fatal, break, continue, goto);
               cites the exit statement, the claim includes the condition
  guard-const  the same, when the condition reads a package-level constant: the claim holds the
               condition with the constant's value in place of its name, and cites the whole
               `if`, so a changed constant (same package, or an imported package of the same
               repository) makes it stale
  exit         `panic(...)`, `os.Exit(...)`, `log.Fatal*(...)`
  return       a `return` statement
  case         a `case` of a `switch`, with what is switched on
  calls        the first call of a statement

The report prints the same tables as the other benchmarks plus one table per kind.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

import stalebench as sb

SUFFIXES = (".go",)
EXCLUDED_DIRS = (
    sb.EXCLUDED_PARTS
    | {"vendor", "testdata", "third_party", "_examples", "example", "internal_test", "hack"}
    | {"bench", "benchmark", "tools", "contrib", "fixtures", "generated", "mocks", "mock"}
)
GENERATED = re.compile(
    r"(\.pb\.go|\.pb\.gw\.go|_gen\.go|_generated\.go|^zz_generated|bindata\.go)$"
)
HERE = Path(__file__).resolve().parent


def find_go() -> str:
    found = shutil.which("go")
    if found:
        return found
    for candidate in ("/usr/local/go/bin/go", "/usr/lib/go/bin/go"):
        if Path(candidate).exists():
            return candidate
    sys.exit("the Go toolchain is needed for the answer key (go not found)")


def build_truth() -> Path:
    """Compile go_truth once per checkout; the binary is not committed."""
    out = Path(os.environ.get("COGNI_GO_TRUTH", HERE / "go_truth" / ".go_truth"))
    newest = max(p.stat().st_mtime for p in (HERE / "go_truth").glob("*.go"))
    if not out.exists() or out.stat().st_mtime < newest:
        subprocess.run(
            [find_go(), "build", "-o", str(out), "."],
            cwd=HERE / "go_truth",
            check=True,
            env={**os.environ, "GOFLAGS": "-mod=mod"},
        )
    return out


class Compiler:
    """The answer key, running as one long-lived Go process."""

    def __init__(self):
        self.proc = subprocess.Popen(
            [str(build_truth())],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        self.cache: dict[tuple, dict | None] = {}

    def __call__(self, source: str, consts: dict[str, str] | None = None) -> dict | None:
        key = (source, tuple(sorted((consts or {}).items())))
        if key not in self.cache:
            clean = source.removeprefix("﻿").replace("\r\n", "\n").replace("\r", "\n")
            self.proc.stdin.write(json.dumps({"source": clean, "consts": consts or {}}) + "\n")
            self.proc.stdin.flush()
            self.cache[key] = json.loads(self.proc.stdout.readline())
        return self.cache[key]


def is_library(path: str) -> bool:
    parts = Path(path).parts
    name = parts[-1]
    if EXCLUDED_DIRS & set(parts[:-1]) or name.endswith("_test.go") or GENERATED.search(name):
        return False
    return not name.startswith(("mock_", "fake_")) and not name.endswith(("_mock.go", "_fake.go"))


class CommitTree(sb.CommitTree):
    def __init__(self, repo: sb.Repo, commit: str):
        self.repo = repo
        self.files = {}
        for line in repo.git("ls-tree", "-r", commit).splitlines():
            meta, path = line.split("\t", 1)
            mode, kind, sha = meta.split()
            if (
                kind == "blob"
                and mode != "120000"
                and (path.endswith(SUFFIXES) or path.endswith("go.mod"))
            ):
                self.files[path] = sha
        self._library = [p for p in sorted(self.files) if p.endswith(".go") and is_library(p)]
        # No git move list is given to the detector for this language (as before rename following);
        # the base class reads the attribute.
        self.moves: dict[str, str] = {}


def module_of(tree, path: str) -> list[tuple[str, str]]:
    """(folder, module path) for each go.mod above a file, nearest first."""
    out, folder = [], str(Path(path).parent)
    while True:
        gomod = tree.read("go.mod" if folder == "." else f"{folder}/go.mod")
        if gomod is not None:
            m = re.search(r"^module\s+(\S+)", gomod, re.M)
            if m:
                out.append(("" if folder == "." else folder, m.group(1)))
        if folder == ".":
            return out
        folder = str(Path(folder).parent)


def package_files(tree, folder: str) -> list[str]:
    return [p for p in tree.python_files() if str(Path(p).parent) == (folder or ".")]


class Truth(sb.Truth):
    def __init__(self, compiler: Compiler, tree: CommitTree, renames=None):
        super().__init__(tree, renames)
        self.compiler = compiler
        self._guards: dict[str, list[dict]] = {}

    def model(self, path: str) -> dict | None:
        source = self.tree.read(path)
        return None if source is None else self.compiler(source)

    def index(self):
        if self._index is None:
            self._index = defaultdict(list)
            for path in self.tree.python_files():
                for qual in (self.model(path) or {}).get("scopes") or {}:
                    if qual:
                        self._index[qual].append(path)
        return self._index

    # -- names, followed within the package and into imported packages of this repository

    def values(self, path: str) -> dict[str, str]:
        model = self.model(path)
        if model is None:
            return {}
        facts = model["scopes"][""][0]["facts"]
        return {n: v for kind in ("constant", "var") for n, v in facts.get(kind, [])}

    def constant(self, path: str, ref: str) -> str | None:
        model = self.model(path)
        if model is None:
            return None
        if "." in ref:
            owner, _, attr = ref.partition(".")
            import_path = model["imports"].get(owner)
            if import_path is None:
                return None
            for folder, module in module_of(self.tree, path):
                if import_path == module or import_path.startswith(module + "/"):
                    inner = import_path[len(module) :].strip("/")
                    where = str(Path(folder) / inner) if inner else folder
                    for candidate in package_files(self.tree, where.removeprefix("./")):
                        value = self.values(candidate).get(attr)
                        if value is not None:
                            return value
                    return None
            return None
        own = self.values(path)
        if ref in own:
            return own[ref]
        folder = str(Path(path).parent)
        for sibling in package_files(self.tree, "" if folder == "." else folder):
            if sibling != path and (self.model(sibling) or {}).get("package") == model["package"]:
                value = self.values(sibling).get(ref)
                if value is not None:
                    return value
        return None

    def guards(self, path: str) -> list[dict]:
        """Every `if cond { exit }` of a file, the condition with named constants replaced."""
        if path not in self._guards:
            model = self.model(path)
            out = []
            if model is not None and model["guards"]:
                refs = {r for g in model["guards"] for r in g["refs"] or []}
                consts = {r: v for r in sorted(refs) if (v := self.constant(path, r)) is not None}
                resolved = self.compiler(self.tree.read(path), consts)
                out = (resolved or model)["guards"]
            self._guards[path] = out
        return self._guards[path]

    def holds_at(self, claim: dict, path: str) -> bool | None:
        model = self.model(path)
        entries = (model or {}).get("scopes", {}).get(claim["qual"])
        if not entries:
            return None
        fact = list(claim["fact"])
        if claim["kind"] == "guard-const":
            exit_, resolved = fact
            return any(
                g["qual"] == claim["qual"] and g["exit"] == exit_ and g["resolved"] == resolved
                for g in self.guards(path)
            )
        kinds = [claim["kind"]]
        if claim["kind"] == "var":  # a `var` that became a `const` still has its value
            kinds.append("constant")
        return any(fact in entry["facts"].get(k, []) for entry in entries for k in kinds)

    def __call__(self, claim: dict) -> tuple[bool, bool]:
        """(true following moved code, true at the original path only).

        In Go a function or type that moves to another file of the same package keeps its
        meaning, so that counts as moved; a package-level name whose file is gone is looked
        for under the same name. A file that git renames is followed."""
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
        else:
            homes = [
                p
                for p in self.tree.python_files()
                if self.tree.read(claim["path"]) is None and self.holds_at(claim, p)
            ]
        folder = str(Path(claim["path"]).parent)
        homes = [h for h in homes if str(Path(h).parent) == folder] or homes
        moved = len(homes) == 1 and bool(self.holds_at(claim, homes[0]))
        return moved, False


def generate(compiler: Compiler, tree: CommitTree) -> list[dict]:
    """All claims that can be made about the library code at one commit."""
    truth = Truth(compiler, tree)
    claims = []
    for path in tree.python_files():
        model = truth.model(path)
        if model is None:
            continue
        for claim in model["claims"]:
            if len(model["scopes"][claim["qual"]]) != 1:
                continue  # `init`, or a name declared twice: ambiguous
            claims.append(dict(claim, path=path))
        for g in truth.guards(path):
            if g["resolved"] != g["cond"] and g["sole"] and len(model["scopes"][g["qual"]]) == 1:
                claims.append(
                    {
                        "kind": "guard-const",
                        "path": path,
                        "qual": g["qual"],
                        "fact": [g["exit"], g["resolved"]],
                        "start": g["start"],
                        "end": g["end"],
                    }
                )
    return claims


def cite(claim: dict, model: dict, total: int, style: str) -> tuple[int, int]:
    start, end = claim["start"], claim["end"]
    if style == "padded":
        return max(1, start - 3), min(total, end + 3)
    if style == "whole-symbol" and claim["qual"]:
        first, last = model["scopes"][claim["qual"]][0]["span"]
        return first, last
    return start, end


def run_repo(path: Path, bases: int, horizons: list[int], per_kind: int, seed: int) -> list[dict]:
    from cogni.detectors import check

    compiler = Compiler()
    repo = sb.Repo(path)
    history = repo.history()
    rng = random.Random(f"{seed}:{path.name}")
    first, last = len(history) // 2, len(history) - 1 - min(horizons)
    starts = [first + (last - first) * i // max(1, bases - 1) for i in range(bases)]
    rows = []
    for start in starts:
        old = CommitTree(repo, history[start])
        claims = sb.sample(generate(compiler, old), per_kind, rng)
        anchors = {}
        for i, claim in enumerate(claims):
            source = old.read(claim["path"])
            total = len(sb.split_like_editor(source))
            model = compiler(source)
            for style in sb.CITATION_STYLES:
                lines = cite(claim, model, total, style)
                anchors[i, style] = sb.capture(claim["path"], source, *lines, tree=old)
        for horizon in horizons:
            if start + horizon >= len(history):
                continue
            new = CommitTree(repo, history[start + horizon])
            truth = Truth(
                compiler, new, sb.renames_between(repo, history[start], history[start + horizon])
            )
            for i, claim in enumerate(claims):
                true_moved, true_strict = truth(claim)
                for style in sb.CITATION_STYLES:
                    anchor = anchors[i, style]
                    verdict = check(anchor, new)
                    rows.append(
                        {
                            "repo": path.name,
                            "base": history[start][:10],
                            "new": history[start + horizon][:10],
                            "horizon": horizon,
                            "kind": claim["kind"],
                            "path": claim["path"],
                            "qual": claim["qual"],
                            "fact": claim["fact"],
                            "lines": [claim["start"], claim["end"]],
                            "style": style,
                            "true": true_moved,
                            "true_strict": true_strict,
                            "parsed": bool(anchor.facts),
                            "status": verdict.status,
                            "flag": {n: d(anchor, new) for n, d in sb.DETECTORS.items()},
                        }
                    )
    return rows


def by_kind(rows: list[dict]) -> str:
    out = [
        "| Kind | Checks (outdated) | Cogni caught | Cogni false alarms | Text search caught "
        "| Text search false alarms |",
        "|---|---|---|---|---|---|",
    ]

    def pct(x: float) -> str:
        return "n/a" if x != x else f"{x:.1%}"

    for kind in sorted({r["kind"] for r in rows}):
        subset = [r for r in rows if r["kind"] == kind]
        c, t = sb.score(subset, "cogni"), sb.score(subset, "line-search")
        out.append(
            f"| {kind} | {c['n']} ({c['stale']}) | {pct(c['caught'])} | {pct(c['false_alarm'])} "
            f"| {pct(t['caught'])} | {pct(t['false_alarm'])} |"
        )
    return "\n".join(out)


def report(rows: list[dict], args, heads: dict) -> None:
    exact = [r for r in rows if r["style"] == "exact"]
    print("\n### exact citations, by kind\n")
    print(by_kind(exact))
    unparsed = sum(r["status"] == "unparsed" for r in rows)
    unreadable = sum(not r["parsed"] for r in rows)
    print(
        f"\nverdicts UNPARSED: {unparsed} of {len(rows)}; "
        f"anchors written with no facts (file unreadable at the base commit): {unreadable}"
    )
    sb.report(rows, args, heads)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("repos", nargs="+", type=Path, help="paths to local git clones")
    ap.add_argument("--bases", type=int, default=8)
    ap.add_argument("--horizons", type=int, nargs="+", default=[25, 100, 400])
    ap.add_argument("--per-kind", type=int, default=25)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, help="write raw rows and scores as JSON")
    args = ap.parse_args()

    from cogni import golang

    if not golang.available():
        sys.exit(f"the Go grammar is not installed: {golang.INSTALL}")
    rows, heads = [], {}
    for path in args.repos:
        started = time.time()
        got = run_repo(path, args.bases, args.horizons, args.per_kind, args.seed)
        heads[path.name] = sb.Repo(path).git("rev-parse", "HEAD").strip()
        print(f"{path.name}: {len(got)} rows in {time.time() - started:.0f}s", file=sys.stderr)
        rows += got
    report(rows, args, heads)


if __name__ == "__main__":
    main()
