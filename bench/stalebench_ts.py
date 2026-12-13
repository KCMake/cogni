#!/usr/bin/env python3
"""StaleBench for TypeScript.

Same method as `stalebench.py`: write down facts at an old commit, jump forward,
and ask each detector whether it would flag the citation. What is *true* is
decided by the TypeScript compiler (`ts_truth.js`), never by Cogni's own parser.

Needs Node.js and the `typescript` package (set NODE_PATH if it is not local).
"""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

import stalebench as sb

SUFFIXES = (".ts", ".tsx", ".mts", ".cts")
# Generated output (compiled copies of the source) is not library code.
GENERATED_DIRS = {"dist", "deno_dist", "deno", "build", "lib-dist"}
EXCLUDED_DIRS = (
    sb.EXCLUDED_PARTS
    | GENERATED_DIRS
    | {"__tests__", "__mocks__", "__testfixtures__", "www", "e2e", "fixtures", "playground"}
    | {"bench", "integration", "sample"}
)
EXCLUDED_ENDINGS = (
    ".d.ts",
    ".test.ts",
    ".test.tsx",
    ".spec.ts",
    ".spec.tsx",
    ".bench.ts",
    ".test-d.ts",
    ".test-d.tsx",
)


class Compiler:
    """The answer key, running as one long-lived Node process."""

    def __init__(self):
        script = Path(__file__).with_name("ts_truth.js")
        self.node = subprocess.Popen(
            ["node", "--stack-size=4000", str(script)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        self.cache: dict[tuple[str, bool], dict | None] = {}

    def __call__(self, path: str, source: str) -> dict | None:
        key = (source, path.endswith(".tsx"))
        if key not in self.cache:
            clean = source.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
            self.node.stdin.write(json.dumps({"source": clean, "tsx": key[1]}) + "\n")
            self.node.stdin.flush()
            self.cache[key] = json.loads(self.node.stdout.readline())
        return self.cache[key]


def is_library(path: str) -> bool:
    parts = Path(path).parts
    if EXCLUDED_DIRS & set(parts[:-1]) or path.endswith(EXCLUDED_ENDINGS):
        return False
    return not any(p.startswith("template-") for p in parts[:-1])  # project starters


class CommitTree(sb.CommitTree):
    def __init__(self, repo: sb.Repo, commit: str):
        self.repo = repo
        self.files = {}
        for line in repo.git("ls-tree", "-r", commit).splitlines():
            meta, path = line.split("\t", 1)
            mode, kind, sha = meta.split()
            if kind == "blob" and mode != "120000" and path.endswith(SUFFIXES):
                self.files[path] = sha
        self._library = [p for p in sorted(self.files) if is_library(p)]


def resolve(tree, from_path: str, specifier: str) -> str | None:
    """Which file does `from "./x"` mean? (Only relative imports are ours.)"""
    if not specifier.startswith("."):
        return None
    parts = list(Path(from_path).parts[:-1])
    for piece in specifier.split("/"):
        if piece == "..":
            parts = parts[:-1]
        elif piece not in (".", ""):
            parts.append(piece)
    stem = "/".join(parts)
    for ending in (".js", ".jsx", ".mjs", ".cjs"):
        stem = stem.removesuffix(ending)
    for candidate in (
        stem,
        f"{stem}.ts",
        f"{stem}.tsx",
        f"{stem}.mts",
        f"{stem}/index.ts",
        f"{stem}/index.tsx",
    ):
        if candidate.endswith(SUFFIXES) and tree.read(candidate) is not None:
            return candidate
    return None


class Truth(sb.Truth):
    def __init__(self, compiler: Compiler, tree: CommitTree, renames=None, old=None):
        super().__init__(tree, renames, old)
        self.compiler = compiler

    def model(self, path: str) -> dict | None:
        source = self.tree.read(path)
        return None if source is None else self.compiler(path, source)

    def index(self):
        if self._index is None:
            self._index = defaultdict(list)
            for path in self.tree.python_files():
                model = self.model(path)
                for qual in (model or {}).get("scopes", {}):
                    if qual:
                        self._index[qual].append(path)
        return self._index

    def constant(self, path: str, name: str, hops: int = 3) -> str | None:
        """The literal behind a module-level name, following imports."""
        model = self.model(path)
        if model is None:
            return None
        values = {n: v for n, v in model["scopes"][""][0]["facts"].get("constant", [])}
        if name in values:
            return values[name]
        if name in model["imports"] and hops:
            specifier, original = model["imports"][name]
            target = resolve(self.tree, path, specifier)
            return target and self.constant(target, original, hops - 1)
        return None

    def pure_rename(self, claim: dict) -> dict | None:
        """The rename-aware key (see `stalebench.Truth.pure_rename`), from the compiler's facts.

        A scope is a pure rename of another when its name was not in the old file and every
        fact the compiler lists for it (parameters, defaults, raises, calls, constants,
        methods, bases) is the same, over the same number of lines."""
        if self.old is None:
            return None
        where = claim["path"] if self.tree.read(claim["path"]) is not None else None
        where = where or self.renames.get(claim["path"])
        old_model = self.compiler(claim["path"], self.old.read(claim["path"]) or "")
        new_model = self.model(where) if where else None
        if old_model is None or new_model is None or where is None:
            return None
        before, now = old_model["scopes"], new_model["scopes"]
        parts = claim["qual"].split(".") if claim["qual"] else []
        for i in range(1, len(parts) + 1):
            prefix = ".".join(parts[:i])
            if prefix in now:
                continue
            if len(before.get(prefix, ())) != 1:
                return None
            old = before[prefix][0]
            height = old["span"][1] - old["span"][0]
            found = [
                q
                for q, entries in now.items()
                if q
                and q not in before
                and len(entries) == 1
                and entries[0]["facts"] == old["facts"]
                and entries[0]["span"][1] - entries[0]["span"][0] == height
            ]
            if len(found) != 1 or not old["facts"]:
                return None
            return dict(claim, qual=found[0] + claim["qual"][len(prefix) :], path=where)
        if claim["kind"] == "constant" and len(before.get(claim["qual"], ())) == 1:
            name, value = claim["fact"]
            then = {tuple(f) for f in before[claim["qual"]][0]["facts"].get("constant", [])}
            have = {
                tuple(f)
                for f in now.get(claim["qual"], [{"facts": {}}])[0]["facts"].get("constant", [])
            }
            options = [n for n, v in have if v == value and (n, v) not in then]
            if (name, value) not in have and len(options) == 1:
                return dict(claim, fact=[options[0], value], path=where)
        return None

    def similar_rename(self, claim: dict) -> dict | None:
        """Looser than `pure_rename`: the one new scope whose compiler facts overlap the old
        scope's by at least SIMILAR (Jaccard), clearly ahead of the next one."""
        if self.old is None:
            return None
        where = claim["path"] if self.tree.read(claim["path"]) is not None else None
        where = where or self.renames.get(claim["path"])
        old_model = self.compiler(claim["path"], self.old.read(claim["path"]) or "")
        new_model = self.model(where) if where else None
        if old_model is None or new_model is None or where is None:
            return None
        before, now = old_model["scopes"], new_model["scopes"]

        def facts(entry):
            return {(kind, tuple(f)) for kind, items in entry["facts"].items() for f in items}

        parts = claim["qual"].split(".") if claim["qual"] else []
        for i in range(1, len(parts) + 1):
            prefix = ".".join(parts[:i])
            if prefix in now:
                continue
            if len(before.get(prefix, ())) != 1:
                return None
            want = facts(before[prefix][0])
            if len(want) < 2:
                return None
            scored = sorted(
                (len(want & got) / len(want | got), q)
                for q, entries in now.items()
                if q and q not in before and len(entries) == 1 and (got := facts(entries[0]))
            )[::-1]
            if not scored or scored[0][0] < self.SIMILAR:
                return None
            if len(scored) > 1 and scored[1][0] > scored[0][0] - self.CLEAR:
                return None
            return dict(claim, qual=scored[0][1] + claim["qual"][len(prefix) :], path=where)
        return None

    def holds_at(self, claim: dict, path: str) -> bool | None:
        model = self.model(path)
        entries = (model or {}).get("scopes", {}).get(claim["qual"])
        if not entries:
            return None
        fact = list(claim["fact"])
        if claim["kind"] == "indirect-default":
            argument, value = fact
            for entry in entries:
                for name, ident in entry["facts"].get("indirect", []):
                    if name == argument and self.constant(path, ident) == value:
                        return True
                if [argument, value] in entry["facts"].get("default", []):
                    return True  # the literal was inlined
            return False
        return any(fact in entry["facts"].get(claim["kind"], []) for entry in entries)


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
                continue  # overloaded or redefined names are ambiguous
            claim = dict(claim, path=path)
            if claim["kind"] == "indirect-default":
                value = truth.constant(path, claim["fact"][1])
                if value is None:
                    continue  # not a constant we can follow
                claim["fact"] = [claim["fact"][0], value]
            claims.append(claim)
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
            for style in sb.CITATION_STYLES:
                lines = cite(claim, compiler(claim["path"], source), total, style)
                anchors[i, style] = sb.capture(claim["path"], source, *lines, tree=old)
        for horizon in horizons:
            if start + horizon >= len(history):
                continue
            new = CommitTree(repo, history[start + horizon])
            moves = sb.renames_between(repo, history[start], history[start + horizon])
            new.moves = moves
            truth = Truth(compiler, new, moves, old)
            for i, claim in enumerate(claims):
                true_moved, true_strict = truth(claim)
                for style in sb.CITATION_STYLES:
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
                            "flag": {n: d(anchor, new) for n, d in sb.DETECTORS.items()},
                            "cogni": sb.rename_columns(truth, claim, anchor, new),
                        }
                    )
    return rows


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
        heads[path.name] = sb.Repo(path).git("rev-parse", "HEAD").strip()
        print(f"{path.name}: {len(got)} rows in {time.time() - started:.0f}s", file=sys.stderr)
        rows += got
    sb.report(rows, args, heads)


if __name__ == "__main__":
    main()
