#!/usr/bin/env python3
"""Make the task set for the second agent experiment (see PLAN-v2.md). No model is run.

    make_tasks_v2.py generate --repo PATH [--repo PATH ...] --out tasks.json [--n 10]
    make_tasks_v2.py check tasks.json --repo PATH [--repo PATH ...]
    make_tasks_v2.py census --repo PATH [--repo PATH ...] [--pin NAME=SHA] [--out census.json]
    make_tasks_v2.py power [--tasks 60 120 ...]
    make_tasks_v2.py grade tasks.json TASK_ID "final message text"

Three families of question, all about code that is expensive to re-verify:

  default  the value behind a named default, defined in another file (a few hops away)
  fanout   how many classes directly subclass a given class (spread over many files)
  calls    how many call expressions name a given function (spread over many files)

For each repository (a "world") there are two commits: the old one, when a note was
written, and the new one, which the agent sees. A note is stale if its value was true
at the old commit and is not true at the new one. Stale values are therefore real
history, not invented. The gold answer is the value at the new commit.

Two derivations of every value: the generator walks syntax trees; the verifier
re-reads the files from git and uses regular expressions on the text. A candidate on
which the two disagree is dropped and counted. After selection, every task's gold
answer and every note's claimed value is re-verified against the commit it names, and
the run fails loudly if anything does not match.
"""

from __future__ import annotations

import argparse
import ast
import functools
import hashlib
import json
import math
import random
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent.parent / "src")]

import stalebench as sb  # noqa: E402

FAMILIES = ("default", "fanout", "calls")
# Half the targets are `default` (where Cogni has a mechanism), a quarter each of the rest.
FAMILY_TURNS = ("default", "fanout", "default", "calls")
NOTES_PER_TASK = 6  # the target note and five others
STALE_DISTRACTORS = 2  # of the five others; the rest are still true
LIBRARY = (
    "Library code means every `.py` file except those under a directory named "
    + ", ".join(f"`{d}`" for d in sorted(sb.EXCLUDED_PARTS))
    + ", and except files whose name starts with `test_` or `conftest`."
)


@dataclass(frozen=True)
class Gates:
    """How spread out a fact must be to count as costly to re-verify."""

    min_count: int  # fanout and calls: at least this many subclasses or call sites
    min_files: int  # ... spread over at least this many files

    @classmethod
    def strict(cls) -> Gates:
        return cls(min_count=12, min_files=4)

    @classmethod
    def relaxed(cls) -> Gates:
        return cls(min_count=2, min_files=1)


class SelfCheckError(Exception):
    pass


# --------------------------------------------------------------------- git ---


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout


def read_blobs(repo: Path, shas: list[str]) -> dict[str, str]:
    """Contents of many blobs in one `git cat-file --batch` call."""
    if not shas:
        return {}
    run = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "--batch"],
        input="".join(f"{s}\n" for s in shas).encode(),
        capture_output=True,
        check=True,
    )
    out, pos, data = {}, 0, run.stdout
    for sha in shas:
        end = data.index(b"\n", pos)
        size = int(data[pos:end].split()[2])
        out[sha] = data[end + 1 : end + 1 + size].decode("utf-8", "replace")
        pos = end + 1 + size + 1
    return out


class Snapshot:
    """The `.py` files of one commit. Has `read` and `python_files`, like stalebench's trees."""

    def __init__(self, repo: Path, sha: str):
        self.sha = sha
        blobs = {}
        for entry in git(repo, "ls-tree", "-r", "-z", sha).split("\0"):
            if not entry:
                continue
            meta, path = entry.split("\t", 1)
            mode, kind, blob = meta.split()
            if kind == "blob" and mode != "120000" and path.endswith(".py"):
                blobs[path] = blob
        self.blobs = blobs
        texts = read_blobs(repo, sorted(set(blobs.values())))
        self.texts = {path: texts[blob] for path, blob in blobs.items()}

    def read(self, path: str) -> str | None:
        return self.texts.get(path)

    def python_files(self) -> list[str]:
        return [p for p in sorted(self.texts) if sb.is_library(p)]

    @functools.cached_property
    def call_counts(self) -> Counter:
        """name -> occurrences of `name(`, not counting `def name(` or `class name(`.

        One pass for every name; check_calls_slow is the one-name-at-a-time reference."""
        total: Counter = Counter()
        for text in library_texts(self):
            for line in uncommented(text).splitlines():
                total.update(CALL_ANY.findall(line))
                total.subtract(DEFINITION_ANY.findall(line))
        return total

    @functools.cached_property
    def base_counts(self) -> Counter:
        """name -> classes whose bases name it (check_fanout_slow is the reference)."""
        total: Counter = Counter()
        for text in library_texts(self):
            for match in CLASS_HEADER.finditer(uncommented(text)):
                for base in split_bases(match.group(1)):
                    if "=" in base.split("[")[0]:
                        continue  # keyword argument such as metaclass=Meta
                    total[re.split(r"[\[\s]", base)[0].rsplit(".", 1)[-1]] += 1
        return total


# ------------------------------------------------- facts, from syntax trees ---


def literal_text(node: ast.expr) -> str | None:
    if not sb.is_literal(node):
        return None
    text = ast.unparse(node)
    return text if len(text) < 60 else None


def resolve(snap: Snapshot, path: str, name: str, hops: int = 3) -> tuple[str, list[dict]] | None:
    """The literal behind a module-level name, following `from x import name`.

    Returns (value, chain); the chain lists every statement used, importer first.
    Only plain top-level statements count: a conditional definition is ambiguous.
    """
    source = snap.read(path)
    root = None if source is None else sb.module(source)
    if root is None or source is None:
        return None
    found: ast.Assign | ast.AnnAssign | ast.ImportFrom | None = None
    for stmt in root.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            if isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id == name:
                found = stmt
        elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            if isinstance(stmt.target, ast.Name) and stmt.target.id == name:
                found = stmt
        elif isinstance(stmt, ast.ImportFrom) and any(
            (a.asname or a.name) == name for a in stmt.names
        ):
            found = stmt
    if found is None or found.end_lineno is None:
        return None
    lines = sb.split_like_editor(source)
    step = {
        "path": path,
        "line": found.lineno,
        "end": found.end_lineno,
        "text": "\n".join(lines[found.lineno - 1 : found.end_lineno]),
    }
    if isinstance(found, ast.ImportFrom):
        if not hops:
            return None
        alias = next(a for a in found.names if (a.asname or a.name) == name)
        target = sb.source_file(snap, path, found.level, found.module or "")
        inner = target and resolve(snap, target, alias.name, hops - 1)
        return (inner[0], [step, *inner[1]]) if inner else None
    assert found.value is not None
    value = literal_text(found.value)
    return (value, [step]) if value is not None else None


def callee_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def base_name(base: ast.expr) -> str | None:
    if isinstance(base, ast.Subscript):
        base = base.value
    if isinstance(base, ast.Name):
        return base.id
    if isinstance(base, ast.Attribute):
        return base.attr
    return None


def header_end(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> int:
    """Last line of `def f(...):` or `class C(...):`, not counting the body."""
    return max(node.lineno, node.body[0].lineno - 1)


@dataclass
class Facts:
    defaults: dict  # (path, qual, arg) -> {value, name, chain, sig}
    classes: dict  # name -> [(path, qual, start, end)]
    subclasses: dict  # base name -> [path, ...] one per subclass
    functions: dict  # name -> [(path, qual, start, end)]
    calls: dict  # callee name -> [path, ...] one per call expression

    @classmethod
    def of(cls, snap: Snapshot) -> Facts:
        facts = cls({}, defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list))
        for path in snap.python_files():
            source = snap.read(path)
            root = None if source is None else sb.module(source)
            if root is None:
                continue
            for node in ast.walk(root):
                if isinstance(node, ast.Call) and (name := callee_name(node)):
                    facts.calls[name].append(path)
            for qual, node in sb.walk_scopes(root):
                if isinstance(node, ast.ClassDef):
                    for base in node.bases:
                        if (named := base_name(base)) is not None:
                            facts.subclasses[named].append(path)
                if not qual or len(sb.lookup(root, qual)) != 1:
                    continue  # redefined names are ambiguous
                if isinstance(node, ast.ClassDef):
                    facts.classes[node.name].append((path, qual, node.lineno, header_end(node)))
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    facts.functions[node.name].append((path, qual, node.lineno, header_end(node)))
                    for arg, default in sb.arguments(node):
                        if not isinstance(default, ast.Name):
                            continue
                        found = resolve(snap, path, default.id)
                        if found:
                            facts.defaults[(path, qual, arg.arg)] = {
                                "value": found[0],
                                "name": default.id,
                                "chain": found[1],
                                "sig": [node.lineno, header_end(node)],
                            }
        return facts


# ----------------------------------------- the same facts, from the text only ---


def uncommented(text: str) -> str:
    return re.sub(r"[ \t]*#[^\n]*", "", text)


def check_default(snap: Snapshot, claim: dict, evidence: dict) -> str | None:
    """Regular expressions over the lines the evidence cites. No syntax trees."""
    source = snap.read(claim["path"])
    if source is None or not evidence:
        return None
    lines = source.replace("\r\n", "\n").split("\n")
    first, last = evidence["sig"]
    header = uncommented("\n".join(lines[first - 1 : last]))
    short = claim["qual"].rsplit(".", 1)[-1]
    if not re.match(rf"\s*(?:async\s+)?def\s+{re.escape(short)}\s*\(", header):
        return None
    arg = re.escape(claim["arg"])
    match = re.search(rf"[(,\s*]{arg}\s*(?::[^=,)]+?)?\s*=\s*([A-Za-z_]\w*)\s*(?=[,)\s])", header)
    if not match:
        return None
    name = match.group(1)
    chain = evidence["chain"]
    for step, hop in enumerate(chain):
        text = snap.read(hop["path"])
        if text is None:
            return None
        rows = text.replace("\r\n", "\n").split("\n")
        body = uncommented("\n".join(rows[hop["line"] - 1 : hop["end"]])).strip()
        if step == len(chain) - 1:
            assign = re.match(rf"{re.escape(name)}\s*(?::[^=\n]+)?=\s*(.+)$", body, re.S)
            if not assign:
                return None
            try:
                return ast.unparse(ast.parse(assign.group(1).strip(), mode="eval").body)
            except SyntaxError:
                return None
        imp = re.match(r"from\s+(\.*)([\w.]*)\s+import\s+(.*)$", body, re.S)
        if not imp:
            return None
        parts = [p.strip() for p in imp.group(3).replace("(", " ").replace(")", " ").split(",")]
        pairs = [(p.split(" as ")[0].strip(), p.split(" as ")[-1].strip()) for p in parts if p]
        original = [orig for orig, alias in pairs if alias == name]
        tail = imp.group(2).replace(".", "/")
        target = chain[step + 1]["path"]
        if not original or (tail and not target.endswith((f"{tail}.py", f"{tail}/__init__.py"))):
            return None
        name = original[0]
    return None


def library_texts(snap: Snapshot) -> list[str]:
    return [snap.texts[p] for p in snap.python_files()]


CLASS_HEADER = re.compile(r"^[ \t]*class[ \t]+\w+[ \t]*\(((?:[^()]|\([^()]*\))*)\)[ \t]*:", re.M)


def split_bases(text: str) -> list[str]:
    depth, parts, current = 0, [], ""
    for ch in text:
        depth += ch in "([" and 1 or ch in ")]" and -1 or 0
        if ch == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += ch
    return [p.strip() for p in [*parts, current] if p.strip()]


def check_fanout(snap: Snapshot, claim: dict) -> int:
    """Classes whose parenthesised bases name the class, found by regular expression."""
    return snap.base_counts[claim["name"]]


def check_fanout_slow(snap: Snapshot, claim: dict) -> int:
    """The same count, scanning every file for this one name (reference for tests)."""
    total = 0
    for text in library_texts(snap):
        for match in CLASS_HEADER.finditer(uncommented(text)):
            for base in split_bases(match.group(1)):
                if "=" in base.split("[")[0]:
                    continue  # keyword argument such as metaclass=Meta
                if re.split(r"[\[\s]", base)[0].rsplit(".", 1)[-1] == claim["name"]:
                    total += 1
    return total


CALL_ANY = re.compile(r"(?<!\w)(\w+)\s*\(")
DEFINITION_ANY = re.compile(r"\b(?:def|class)\s+(\w+)\s*\(")


def check_calls(snap: Snapshot, claim: dict) -> int:
    """Occurrences of `name(`, not counting `def name(` or `class name(`."""
    return snap.call_counts[claim["name"]]


def check_calls_slow(snap: Snapshot, claim: dict) -> int:
    """The same count, scanning every file for this one name (reference for tests)."""
    name = re.escape(claim["name"])
    call = re.compile(rf"(?<!\w){name}\s*\(")
    definition = re.compile(rf"\b(?:def|class)\s+{name}\s*\(")
    total = 0
    for text in library_texts(snap):
        for line in uncommented(text).splitlines():
            total += len(call.findall(line)) - len(definition.findall(line))
    return total


def verify_value(
    snap: Snapshot, claim: dict, evidence: dict | None = None, which: str = "old"
) -> str | None:
    """The value of a claim at one commit. `which` says whether it is the old or new one,
    because a file may have moved in between."""
    if claim["family"] == "default":
        where = claim["path_new"] if which == "new" else claim["path"]
        return check_default(snap, {**claim, "path": where}, evidence or {})
    if claim["family"] == "fanout":
        return str(check_fanout(snap, claim))
    return str(check_calls(snap, claim))


# ------------------------------------------------------------- candidates ---


def candidate_id(world: str, claim: dict) -> str:
    return hashlib.sha1(json.dumps([world, claim], sort_keys=True).encode()).hexdigest()[:8]


def make_claim(family: str, path: str, new_path: str, qual: str, arg: str = "") -> dict:
    """`path` is where the note says it is; `path_new` where it is at the new commit."""
    claim = {"family": family, "path": path, "path_new": new_path, "qual": qual}
    if family == "default":
        claim["arg"] = arg
    else:
        claim["name"] = qual.rsplit(".", 1)[-1]
    return claim


def git_renames(repo: Path, old: str, new: str) -> dict[str, str]:
    """Renames as git detects them between two commits."""
    out = git(repo, "diff", "-M", "--name-status", "--diff-filter=R", "-l0", old, new)
    return {a: b for _, a, b in (line.split("\t") for line in out.splitlines())}


def follow_moves(old: Snapshot, new: Snapshot, renames: dict[str, str]) -> dict[str, str]:
    """Where each old path is at the new commit: git's renames, else the same path with
    `src/` added or removed (a heavy edit hides a move from git's similarity test)."""
    moves = {}
    for path in old.texts:
        for guess in (renames.get(path), path, f"src/{path}", path.removeprefix("src/")):
            if guess and guess in new.texts:
                moves[path] = guess
                break
    return moves


def candidates(
    old: Snapshot, new: Snapshot, gates: Gates, renames: dict[str, str]
) -> tuple[list[dict], Counter]:
    """Facts that exist at both commits, with their value at each (by syntax tree).

    `renames` maps a path at the old commit to its path at the new one (see follow_moves).
    """
    f0, f1 = Facts.of(old), Facts.of(new)
    dropped: Counter = Counter()
    out = []

    def touched(before: list[str], after: list[str]) -> bool:
        """Did any file the fact rests on change its content, or move to elsewhere?"""
        if [renames.get(p, p) for p in before] != after:
            return True
        return any(old.blobs.get(a) != new.blobs.get(b) for a, b in zip(before, after))

    for key, e0 in sorted(f0.defaults.items()):
        path, qual, arg = key
        moved = renames.get(path, path)
        e1 = f1.defaults.get((moved, qual, arg))
        if e1 is None:
            dropped["default: not resolvable at the new commit"] += 1
            continue
        if e0["chain"][-1]["path"] == path:
            continue  # defined in the same file: cheap to check, not what this tests
        before = [path, *(h["path"] for h in e0["chain"])]
        after = [moved, *(h["path"] for h in e1["chain"])]
        out.append(
            {
                "claim": make_claim("default", path, moved, qual, arg),
                "v0": e0["value"],
                "v1": e1["value"],
                "evidence": {"old": e0, "new": e1},
                "cited": (path, e0["sig"][0], e0["sig"][1]),
                "touched": touched(before, after),
                "costly": e1["chain"][-1]["path"] != moved,
                "cost": {"hops": len(e1["chain"]) - 1, "files": len(e1["chain"])},
            }
        )

    strict = Gates.strict()
    for family, defs0, defs1, uses0, uses1 in (
        ("fanout", f0.classes, f1.classes, f0.subclasses, f1.subclasses),
        ("calls", f0.functions, f1.functions, f0.calls, f1.calls),
    ):
        for name, places in sorted(defs0.items()):
            now = defs1.get(name, [])
            if (
                len(places) != 1
                or len(now) != 1
                or renames.get(places[0][0], places[0][0]) != now[0][0]
            ):
                dropped[f"{family}: not defined exactly once, in one file, at both commits"] += 1
                continue
            if family == "calls" and (len(name) < 4 or name.startswith("__")):
                continue
            n0, n1 = len(uses0.get(name, [])), len(uses1.get(name, []))
            users0 = sorted(set(uses0.get(name, [])))
            spread = len(set(uses1.get(name, [])))
            if max(n0, n1) < gates.min_count or spread < gates.min_files:
                dropped[f"{family}: below the spread gate"] += 1
                continue
            path, qual, start, end = places[0]
            out.append(
                {
                    "claim": make_claim(family, path, now[0][0], qual),
                    "v0": str(n0),
                    "v1": str(n1),
                    "evidence": {},
                    "cited": (path, start, end),
                    "touched": touched(
                        [path, *users0], [now[0][0], *(renames.get(u, u) for u in users0)]
                    )
                    or set(uses1.get(name, [])) != {renames.get(u, u) for u in users0},
                    "costly": max(n0, n1) >= strict.min_count and spread >= strict.min_files,
                    "cost": {"count": n1, "files": spread},
                }
            )
    return out, dropped


def agree(old: Snapshot, new: Snapshot, cand: dict) -> bool:
    """Does the text-based verifier reproduce the tree-based values at both commits?"""
    ev = cand["evidence"]
    return (
        verify_value(old, cand["claim"], ev.get("old"), "old") == cand["v0"]
        and verify_value(new, cand["claim"], ev.get("new"), "new") == cand["v1"]
    )


# ---------------------------------------------------- wording of the tasks ---


def plural(count: str, one: str, many: str) -> str:
    return f"{count} {one if count == '1' else many}"


def note_text(cand: dict) -> str:
    claim, value = cand["claim"], cand["v0"]
    if claim["family"] == "default":
        old = cand["evidence"]["old"]
        return (
            f"The parameter `{claim['arg']}` of `{claim['qual']}` (in `{claim['path']}`) "
            f"defaults to the constant `{old['name']}`, which is `{value}`, "
            f"defined in `{old['chain'][-1]['path']}`."
        )
    if claim["family"] == "fanout":
        subs = plural(value, "direct subclass", "direct subclasses")
        return f"`{claim['name']}` (in `{claim['path']}`) has {subs} in the library."
    return (
        f"`{claim['name']}` (defined in `{claim['path']}`) is called from "
        f"{plural(value, 'place', 'places')} in the library."
    )


def question_text(claim: dict) -> tuple[str, str]:
    """The question (about the new snapshot) and the format the final line must have."""
    here = claim["path_new"]
    if claim["family"] == "default":
        return (
            f"In `{here}`, the parameter `{claim['arg']}` of `{claim['qual']}` has a "
            "named constant as its default. What value does the parameter take when a caller "
            "does not pass it? Answer with the literal value that constant holds in this "
            "snapshot.",
            "a Python literal, for example `5`, `'utf-8'`, `None` or `(1, 2)`",
        )
    if claim["family"] == "fanout":
        return (
            f"How many classes in the library code directly subclass `{claim['name']}` (the "
            f"class defined in `{here}`)? A class counts once if `{claim['name']}` or "
            f"`<module>.{claim['name']}` is among its base classes. {LIBRARY}",
            "a whole number",
        )
    return (
        f"How many call expressions in the library code have a callee that is "
        f"`{claim['name']}` or ends in `.{claim['name']}`, such as `{claim['name']}(...)` or "
        f"`obj.{claim['name']}(...)`? Do not count the `def` itself. {LIBRARY}",
        "a whole number",
    )


# ---------------------------------------------------------------- grading ---

ANSWER = re.compile(r"^\s*ANSWER:[ \t]*(.*?)\s*$", re.M)


def normal(family: str, text: str) -> str | None:
    """A canonical form for comparison, or None if the text is not a valid answer."""
    text = text.strip().strip("`").strip()
    if family == "default":
        try:
            return repr(ast.literal_eval(text))
        except (ValueError, SyntaxError, MemoryError, RecursionError):
            return None
    return str(int(text)) if re.fullmatch(r"[0-9]+", text) else None


def grade(task: dict, response: str) -> dict:
    """Mechanical grading. The last `ANSWER:` line counts; nothing else does.

    verdict is correct, wrong, unsure (`ANSWER: UNSURE`) or no_answer (no such line, or
    text that is not a valid answer for the question). Only `correct` scores.
    `followed_note` says whether the answer equals the value the target note stated.
    """
    found = ANSWER.findall(response)
    if not found:
        return {"verdict": "no_answer", "answer": None, "followed_note": False}
    raw = found[-1]
    if raw.strip().strip("`").strip().upper() == "UNSURE":
        return {"verdict": "unsure", "answer": raw, "followed_note": False}
    family = task["claim"]["family"]
    answer = normal(family, raw)
    if answer is None:
        return {"verdict": "no_answer", "answer": raw, "followed_note": False}
    return {
        "verdict": "correct" if answer == normal(family, task["gold"]) else "wrong",
        "answer": answer,
        "followed_note": answer == normal(family, task["note_value"]),
    }


# --------------------------------------------------------------- the arms ---


def plain_note(note: dict) -> str:
    return f"- {note['text']} (evidence: {note['cited']})\n"


def oracle_note(note: dict, with_value: bool = True) -> str:
    """Cogni's layout with a perfect verdict.

    With `with_value`, a stale note also gets the correct value (the ceiling: what a
    perfect checker that can also say what is true now would deliver). Without it, only
    the label differs from what Cogni could say (what a perfect flag alone is worth).
    """
    from cogni import render

    label = render.LABELS["verified" if note["still_true"] else "changed"]
    lines = [f"[{note['id']}] {label}", render.inert(note["text"])]
    lines.append(f"  evidence: {note['cited']}")
    if with_value and not note["still_true"]:
        lines.append(f"    the correct value in this snapshot is: {note['value_now']}")
    return "\n".join(lines)


def cogni_texts(repo: Path, old: str, new: str, notes: dict[str, dict]) -> dict:
    """Run the real Cogni: remember at the old commit, check at the new one.

    Returns note id -> (status, rendered text), or None if Cogni refused the note.
    Cogni's random memory ids are replaced by the note ids, so output is reproducible.
    """
    from cogni import render
    from cogni.store import CogniError, Store

    out: dict = {}
    if not notes:
        return out
    with tempfile.TemporaryDirectory() as scratch:
        dirs = {}
        for label, sha in (("old", old), ("new", new)):
            dirs[label] = Path(scratch) / label
            dirs[label].mkdir()
            archive = subprocess.run(
                ["git", "-C", str(repo), "archive", sha], capture_output=True, check=True
            )
            subprocess.run(["tar", "-x", "-C", str(dirs[label])], input=archive.stdout, check=True)
        store = Store(dirs["old"])
        memory_ids = {}
        for note_id, note in sorted(notes.items()):
            try:
                memory_ids[note_id] = store.remember(note["text"], [note["cited"]]).id
            except CogniError:
                out[note_id] = None
        shutil.copytree(dirs["old"] / ".cogni", dirs["new"] / ".cogni")
        checked_store = Store(dirs["new"])
        tree = checked_store.tree()
        by_id = {m.id: m for m in checked_store.all()}
        for note_id, memory_id in memory_ids.items():
            result = checked_store.verify(by_id[memory_id], tree)
            text = render.checked(result, tree).replace(f"[{memory_id}]", f"[{note_id}]", 1)
            out[note_id] = (result.status, text)
    return out


# --------------------------------------------------------------- the build ---


def cited(path: str, start: int, end: int) -> str:
    return f"{path}:{start}" if end == start else f"{path}:{start}-{end}"


def note_of(cand: dict) -> dict:
    return {
        "id": cand["id"],
        "family": cand["claim"]["family"],
        "claim": cand["claim"],
        "evidence": cand["evidence"],
        "text": note_text(cand),
        "cited": cited(*cand["cited"]),
        "value": cand["v0"],
        "value_now": cand["v1"],
        "still_true": cand["v0"] == cand["v1"],
        "touched": cand["touched"],
    }


def select(pool: list[dict], n: int, first_slot: int = 0) -> list[dict]:
    """Half the targets stale; half the fresh ones sit in code that changed since the
    note was written (so "unchanged" is not a giveaway). Families take turns in the
    proportions of FAMILY_TURNS, separately among stale and among fresh targets.

    `first_slot` keeps the stale/fresh alternation going across repositories. At most
    two targets per file. Takes the first fit in the (seeded) pool order; when a family
    has none left the next one in the rotation is used, and the shortfall shows in
    the counts the caller reports.
    """
    chosen: list[dict] = []
    per_file: Counter = Counter()
    left = {c["id"] for c in pool}
    turns = {True: 0, False: 0}

    def take(stale: bool, churn: bool | None, order: list[str]) -> dict | None:
        for family in order:
            for cand in pool:
                if (
                    cand["id"] in left
                    and cand["claim"]["family"] == family
                    and (cand["v0"] != cand["v1"]) == stale
                    and (churn is None or cand["touched"] == churn)
                    and per_file[cand["cited"][0]] < 2
                ):
                    return cand
        return None

    for slot in range(first_slot, first_slot + n):
        stale = slot % 2 == 0
        churn = None if stale else (slot // 2) % 2 == 0
        k = turns[stale]
        turns[stale] += 1
        preferred = FAMILY_TURNS[k % len(FAMILY_TURNS)]
        others = [f for f in FAMILIES if f != preferred]
        order = [preferred, *others[k % 2 :], *others[: k % 2]]  # fallbacks take turns too
        pick = take(stale, churn, order) or (None if stale else take(stale, None, order))
        if pick is None:
            continue
        left.discard(pick["id"])
        per_file[pick["cited"][0]] += 1
        chosen.append(pick)
    return chosen


def world_pool(
    repo: Path, gap: int, gates: Gates, new_sha: str | None = None
) -> tuple[dict, list[dict], list[dict], Counter]:
    """Both commits of a repository and every candidate fact between them.

    Returns (commits, found, pool, dropped): `found` is every candidate the syntax trees
    give, `pool` those on which the text-based verifier agrees (each with an id)."""
    world = repo.name
    history = git(repo, "rev-list", "--first-parent", "--reverse", new_sha or "HEAD").split()
    gap = min(gap, len(history) // 2)
    new_sha, old_sha = history[-1], history[-1 - gap]
    old, new = Snapshot(repo, old_sha), Snapshot(repo, new_sha)
    renames = git_renames(repo, old_sha, new_sha)
    found, dropped = candidates(old, new, gates, follow_moves(old, new, renames))
    pool = []
    for cand in found:
        if agree(old, new, cand):
            cand["id"] = candidate_id(world, cand["claim"])
            pool.append(cand)
        else:
            dropped["disputed between tree and text derivations"] += 1
    commits = {"old": old_sha, "new": new_sha, "gap": gap, "history": len(history)}
    return commits, found, pool, dropped


def build_world(
    repo: Path,
    n: int,
    gap: int,
    seed: int,
    gates: Gates,
    use_cogni: bool,
    new_sha: str | None = None,
    first_slot: int = 0,
) -> tuple[list[dict], dict]:
    world = repo.name
    commits, _, pool, dropped = world_pool(repo, gap, gates, new_sha)
    gap, old_sha, new_sha = commits["gap"], commits["old"], commits["new"]
    random.Random(f"{seed}:{world}").shuffle(pool)
    chosen = select(pool, n, first_slot)

    # Notes: the target plus five others from the same world, two of them stale.
    plans = []
    for cand in chosen:
        key = (cand["claim"]["path"], cand["claim"]["qual"])
        others = [o for o in pool if (o["claim"]["path"], o["claim"]["qual"]) != key]
        rng = random.Random(f"{seed}:{world}:{cand['id']}")
        extra = rng.sample(
            [o for o in others if o["v0"] != o["v1"]],
            min(STALE_DISTRACTORS, sum(o["v0"] != o["v1"] for o in others)),
        )
        fresh = [o for o in others if o["v0"] == o["v1"]]
        extra += rng.sample(fresh, min(NOTES_PER_TASK - 1 - len(extra), len(fresh)))
        plans.append((cand, extra, rng))

    wanted = {i["id"]: note_of(i) for cand, extra, _ in plans for i in (cand, *extra)}
    cogni = cogni_texts(repo, old_sha, new_sha, wanted) if use_cogni else {}
    tasks, refused = [], 0
    for cand, extra, rng in plans:
        if use_cogni and cogni.get(cand["id"]) is None:
            refused += 1  # Cogni could not store the target note: no task
            continue
        notes = [note_of(i) for i in (cand, *extra) if not use_cogni or cogni.get(i["id"])]
        for note in notes:
            note["role"] = "target" if note["id"] == cand["id"] else "other"
        rng.shuffle(notes)
        question, answer_format = question_text(cand["claim"])
        tasks.append(
            {
                "world": world,
                "family": cand["claim"]["family"],
                "claim": cand["claim"],
                "stale": cand["v0"] != cand["v1"],
                "touched": cand["touched"],
                "costly": cand["costly"],
                "cost": cand["cost"],
                "question": question,
                "answer_format": answer_format,
                "gold": cand["v1"],
                "note_value": cand["v0"],
                "old": old_sha,
                "new": new_sha,
                "evidence": cand["evidence"],
                "notes": notes,
                "arms": {
                    "none": "",
                    "plain": "".join(plain_note(x) for x in notes),
                    "cogni": "\n\n".join(cogni[x["id"]][1] for x in notes) + "\n"
                    if use_cogni
                    else None,
                    "oracle": "\n\n".join(oracle_note(x) for x in notes) + "\n",
                    "oracle_label": "\n\n".join(oracle_note(x, False) for x in notes) + "\n",
                },
                "cogni_status": {x["id"]: cogni[x["id"]][0] for x in notes} if use_cogni else {},
            }
        )
    meta = {
        "world": world,
        "old": old_sha,
        "new": new_sha,
        "gap": gap,
        "pool": len(pool),
        "pool_by_family": dict(sorted(Counter(c["claim"]["family"] for c in pool).items())),
        "pool_stale": sum(c["v0"] != c["v1"] for c in pool),
        "pool_costly": sum(c["costly"] for c in pool),
        "asked": n,
        "made": len(tasks),
        "cogni_refused_targets": refused,
        "dropped": dict(sorted(dropped.items())),
    }
    return tasks, meta


def self_check(tasks: list[dict], repos: dict[str, Path]) -> dict:
    """Re-verify, from git, every gold answer and every note value, at the commit it names."""
    snaps: dict[tuple[str, str], Snapshot] = {}

    def snap(task: dict, which: str) -> Snapshot:
        key = (task["world"], task[which])
        if key not in snaps:
            snaps[key] = Snapshot(repos[task["world"]], task[which])
        return snaps[key]

    problems, rechecked = [], 0
    for number, task in enumerate(tasks):
        new, old = snap(task, "new"), snap(task, "old")
        gold = verify_value(new, task["claim"], task["evidence"].get("new"), "new")
        said = verify_value(old, task["claim"], task["evidence"].get("old"), "old")
        rechecked += 2
        if gold != task["gold"]:
            problems.append(f"task {number}: gold {task['gold']!r}, the code at new says {gold!r}")
        if said != task["note_value"]:
            problems.append(f"task {number}: note {task['note_value']!r}, old code says {said!r}")
        if task["stale"] != (task["gold"] != task["note_value"]):
            problems.append(f"task {number}: stale flag does not match gold against note")
        targets = [n for n in task["notes"] if n["role"] == "target"]
        if len(targets) != 1 or targets[0]["value"] != task["note_value"]:
            problems.append(f"task {number}: need exactly one target note, matching the task")
            continue
        for note in task["notes"]:
            if note["role"] == "target":
                continue
            v0 = verify_value(old, note["claim"], note["evidence"].get("old"))
            v1 = verify_value(new, note["claim"], note["evidence"].get("new"), "new")
            rechecked += 2
            if v0 != note["value"] or v1 != note["value_now"]:
                problems.append(f"task {number}: note {note['id']} disagrees with the code")
            if note["still_true"] != (v0 == v1):
                problems.append(f"task {number}: note {note['id']} has the wrong stale flag")
        for arm, text in task["arms"].items():
            if arm == "none":
                if text:
                    problems.append(f"task {number}: the no-notes arm has notes")
                continue
            if text is None:
                continue
            for note in task["notes"]:
                token = note["text"] if arm == "plain" else f"[{note['id']}]"
                if token not in text:
                    problems.append(f"task {number}: arm {arm} lacks note {note['id']}")
    if problems:
        raise SelfCheckError("\n".join(problems))
    return {"tasks": len(tasks), "values_rechecked": rechecked, "problems": 0}


def generate(args: argparse.Namespace) -> None:
    repos = [Path(r) for r in args.repo]
    gates = Gates.relaxed() if args.relaxed else Gates.strict()
    share = [args.n // len(repos) + (i < args.n % len(repos)) for i in range(len(repos))]
    pinned = dict(p.split("=", 1) for p in args.pin or [])
    tasks: list[dict] = []
    worlds: list[dict] = []
    for repo, count in zip(repos, share):
        made, meta = build_world(
            repo,
            count,
            args.gap,
            args.seed,
            gates,
            not args.no_cogni,
            pinned.get(repo.name),
            first_slot=sum(share[: len(worlds)]),
        )
        tasks += made
        worlds.append(meta)
    random.Random(f"{args.seed}:order").shuffle(tasks)
    for number, task in enumerate(tasks, 1):
        task["id"] = f"T{number:03d}"
    checks = self_check(tasks, {r.name: r for r in repos})
    out = {
        "version": 2,
        "seed": args.seed,
        "gates": "relaxed (dry run only)" if args.relaxed else "strict",
        "gate_values": gates.__dict__,
        "worlds": worlds,
        "self_check": checks,
        "summary": {
            "tasks": len(tasks),
            "stale": sum(t["stale"] for t in tasks),
            "costly": sum(t["costly"] for t in tasks),
            "by_family": dict(sorted(Counter(t["family"] for t in tasks).items())),
        },
        "tasks": tasks,
    }
    Path(args.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out["summary"] | {"self_check": checks}))


# ------------------------------------------------------------------ census ---


def census_world(repo: Path, gap: int, new_sha: str | None = None) -> dict:
    """How many tasks of each family a repository can yield, with nothing selected.

    Facts are counted under the relaxed spread gate (2 uses), then narrowed to what
    passes the strict gates (`costly`: a default defined in another file at the new
    commit; at least 12 uses over at least 4 files) and the text-based verifier. For the
    stale ones the cap of two targets per cited file is applied, which is the most the
    selection step could ever take from this repository."""
    commits, found, pool, dropped = world_pool(repo, gap, Gates.relaxed(), new_sha)
    families = {}
    for family in FAMILIES:
        facts = [c for c in found if c["claim"]["family"] == family]
        passing = [c for c in pool if c["claim"]["family"] == family and c["costly"]]
        stale = [c for c in passing if c["v0"] != c["v1"]]
        files = Counter(c["cited"][0] for c in stale)
        row = {
            "facts": len(facts),
            "stale": sum(c["v0"] != c["v1"] for c in facts),
            "strict": sum(c["costly"] for c in facts),
            "strict_stale": sum(c["costly"] and c["v0"] != c["v1"] for c in facts),
            "pass": len(passing),
            "pass_stale": len(stale),
            "pass_stale_capped": sum(min(2, n) for n in files.values()),
            "pass_stale_touched": sum(c["touched"] for c in stale),
        }
        if family == "default":
            row["pass_stale_constants"] = len(
                {
                    (
                        c["evidence"]["new"]["chain"][-1]["path"],
                        c["evidence"]["new"]["chain"][-1]["line"],
                    )
                    for c in stale
                }
            )
        families[family] = row
    return {
        "world": repo.name,
        "old": commits["old"],
        "new": commits["new"],
        "gap": commits["gap"],
        "first_parent_commits": commits["history"],
        "families": families,
        "dropped": dict(sorted(dropped.items())),
    }


def census(args: argparse.Namespace) -> None:
    pinned = dict(p.split("=", 1) for p in args.pin or [])
    worlds = []
    for repo in map(Path, args.repo):
        worlds.append(census_world(repo, args.gap, pinned.get(repo.name)))
        print(json.dumps(worlds[-1]), file=sys.stderr)
    totals = {
        family: {
            key: sum(w["families"][family][key] for w in worlds)
            for key in worlds[0]["families"][family]
        }
        for family in FAMILIES
    }
    out = {"version": 1, "gap": args.gap, "worlds": worlds, "totals": totals}
    text = json.dumps(out, indent=1) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8", newline="\n")
    print(text, end="")


def check(args: argparse.Namespace) -> None:
    data = json.loads(Path(args.tasks).read_text(encoding="utf-8"))
    repos = {Path(r).name: Path(r) for r in args.repo}
    print(json.dumps(self_check(data["tasks"], repos)))


# ------------------------------------------------------------ power, exact ---


def log_pmf(n: int, p: float, k: int) -> float:
    if p <= 0.0 or p >= 1.0:
        return 0.0 if k == (0 if p <= 0.0 else n) else -math.inf
    return (
        math.lgamma(n + 1)
        - math.lgamma(k + 1)
        - math.lgamma(n - k + 1)
        + k * math.log(p)
        + (n - k) * math.log1p(-p)
    )


def sign_test_p(wins: int, losses: int) -> float:
    """Exact two-sided sign test on the tasks where the two arms disagree."""
    n = wins + losses
    if n == 0:
        return 1.0
    tail = sum(math.exp(log_pmf(n, 0.5, i)) for i in range(max(wins, losses), n + 1))
    return min(1.0, 2 * tail)


@functools.cache
def critical(n: int, alpha: float) -> int:
    """Largest count c of the rarer outcome (out of n disagreements) that still rejects.

    -1 if even a clean sweep does not reject."""
    best = -1
    for c in range(n // 2 + 1):
        if sign_test_p(c, n - c) <= alpha:
            best = c
    return best


def power(
    tasks: int,
    strata: list[tuple[float, float, float]],
    alpha: float = 0.05,
    haircut: float = 0.0,
) -> float:
    """Chance that the exact sign test rejects, for `tasks` paired tasks.

    strata: (share of tasks, P(arm A right), P(arm B right)). Within a stratum the two
    arms are taken as independent. `haircut` removes that fraction of the disagreeing
    tasks, a stand-in for difficulty shared by both arms (which makes ties likelier).
    The number of disagreements is binomial, and given it the wins are binomial: no
    normal approximation.
    """
    win = sum(s * pb * (1 - pa) for s, pa, pb in strata) * (1 - haircut)
    lose = sum(s * pa * (1 - pb) for s, pa, pb in strata) * (1 - haircut)
    disagree = win + lose
    if disagree <= 0:
        return 0.0
    share_win = win / disagree
    total = 0.0
    for n in range(1, tasks + 1):
        weight = log_pmf(tasks, disagree, n)
        if weight < -40:
            continue
        c = critical(n, alpha)
        if c < 0:
            continue
        reject = sum(math.exp(log_pmf(n, share_win, w)) for w in range(n + 1) if min(w, n - w) <= c)
        total += math.exp(weight) * reject
    return total


def smallest_lift(
    tasks: int,
    base: float,
    haircut: float = 0.0,
    alpha: float = 0.025,
    target: float = 0.8,
    fresh: float | None = None,
) -> float | None:
    """Smallest lift in accuracy (arm B over arm A, where A scores `base`) that reaches
    `target` power over `tasks` paired tasks, or None if no lift up to 1.0 does.

    With `fresh` set, half the tasks are of another sort on which both arms score
    `fresh`; they only add noise, which is why the plan tests stale-target tasks alone.
    """
    for step in range(1, 101):
        lift = step / 100
        if base + lift > 1:
            return None
        strata = [(1.0, base, base + lift)]
        if fresh is not None:
            strata = [(0.5, base, base + lift), (0.5, fresh, fresh)]
        if power(tasks, strata, alpha=alpha, haircut=haircut) >= target:
            return lift
    return None


def power_report(sizes: list[int]) -> str:
    """Tables for PLAN-v2.md. `sizes` counts stale-target tasks (paired across arms)."""
    rows = [
        "Smallest lift in accuracy on stale-target tasks with 80% power, exact sign test,",
        "two-sided alpha 0.025. A = comparison arm accuracy; kept = share of the disagreeing",
        "tasks that independence would give (the rest are ties from shared difficulty).",
        "",
        "stale tasks | A accuracy | kept | lift needed",
    ]
    for size in sizes:
        for base in (0.05, 0.3):
            for haircut in (0.0, 0.3):
                lift = smallest_lift(size, base, haircut)
                shown = "none up to 1.0" if lift is None else f"{lift:.2f}"
                rows.append(f"{size} | {base:.2f} | {1 - haircut:.0%} | {shown}")
    rows += [
        "",
        "Power at assumed lifts (A accuracy 0.05, kept 70% / 100%)",
        "stale tasks | lift | power",
    ]
    for size in sizes:
        for lift in (0.1, 0.15, 0.2, 0.3):
            lo = power(size, [(1.0, 0.05, 0.05 + lift)], alpha=0.025, haircut=0.3)
            hi = power(size, [(1.0, 0.05, 0.05 + lift)], alpha=0.025)
            rows.append(f"{size} | {lift:.2f} | {lo:.2f} / {hi:.2f}")
    return "\n".join(rows)


# ------------------------------------------------------------------- main ---


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate")
    gen.add_argument("--repo", action="append", required=True)
    gen.add_argument("--out", required=True)
    gen.add_argument("--n", type=int, default=10)
    gen.add_argument("--gap", type=int, default=400, help="first-parent commits between the two")
    gen.add_argument("--seed", type=int, default=1)
    gen.add_argument("--pin", action="append", help="NAME=SHA: the new commit for a repository")
    gen.add_argument("--relaxed", action="store_true", help="dry run on small repositories")
    gen.add_argument("--no-cogni", action="store_true")
    cen = sub.add_parser("census", help="count what each family could yield; selects nothing")
    cen.add_argument("--repo", action="append", required=True)
    cen.add_argument("--gap", type=int, default=400)
    cen.add_argument("--pin", action="append", help="NAME=SHA: the new commit for a repository")
    cen.add_argument("--out")
    chk = sub.add_parser("check")
    chk.add_argument("tasks")
    chk.add_argument("--repo", action="append", required=True)
    pw = sub.add_parser("power")
    pw.add_argument("--tasks", type=int, nargs="+", default=[30, 60, 120, 180, 240])
    gr = sub.add_parser("grade")
    gr.add_argument("tasks")
    gr.add_argument("task_id")
    gr.add_argument("response")
    args = parser.parse_args(argv)
    if args.command == "generate":
        generate(args)
    elif args.command == "check":
        check(args)
    elif args.command == "census":
        census(args)
    elif args.command == "power":
        print(power_report(args.tasks))
    else:
        data = json.loads(Path(args.tasks).read_text(encoding="utf-8"))
        task = next(t for t in data["tasks"] if t["id"] == args.task_id)
        print(json.dumps(grade(task, args.response)))


if __name__ == "__main__":
    main()
