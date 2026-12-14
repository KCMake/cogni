#!/usr/bin/env python3
"""Make the task sets for the agent experiment (see PLAN.md).

    build.py candidates python|ts path/to/clone out/     # draw facts, export snapshot
    build.py finalize out/ verdicts.json                 # keep what the judge confirmed

Candidates are drawn using the answer key. A judge who sees neither the key nor
Cogni then rules on each, and only facts where the two agree are used.
"""

import json
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent.parent / "src")]

import stalebench as sb  # noqa: E402
import stalebench_ts as ts  # noqa: E402

from cogni import render  # noqa: E402
from cogni.store import Store  # noqa: E402

KINDS = ("default", "constant", "param", "method", "raises")
PER_GROUP = 6  # facts of each sort (true, stale) in a final task set
DRAWN = 14  # candidates of each sort offered to the judge


def words(claim: dict) -> tuple[str, str]:
    """The note as written, and the question asked about it."""
    kind, qual, fact = claim["kind"], claim["qual"], claim["fact"]
    fact = [str(f).replace("{ }", "{}").replace("[ ]", "[]") for f in fact]
    where = f"`{qual}`" if qual else "the module"
    if kind == "default":
        return (
            f"The parameter `{fact[0]}` of {where} defaults to `{fact[1]}`.",
            f"What is the default value of the parameter `{fact[0]}` of {where}?",
        )
    if kind == "constant":
        name = f"`{qual}.{fact[0]}`" if qual else f"the constant `{fact[0]}`"
        return f"{name[0].upper()}{name[1:]} is `{fact[1]}`.", f"What is the value of {name}?"
    verb = {
        "param": ("accepts a parameter", "accept a parameter"),
        "method": ("has a method", "have a method"),
        "raises": ("raises", "raise"),
    }[kind]
    return (
        f"{where} {verb[0]} `{fact[0]}`.",
        f"Does {where} {verb[1]} `{fact[0]}`? Answer yes or no.",
    )


def draw(language: str, path: Path):
    """The pair of commits 400 apart that offers the most candidates."""
    repo = sb.Repo(path)
    history = repo.history()
    compiler = ts.Compiler() if language == "ts" else None
    best = None
    first, last = len(history) // 2, len(history) - 401
    for start in [first + (last - first) * i // 7 for i in range(8)]:
        kind_of_tree = ts.CommitTree if compiler else sb.CommitTree
        old, new = (kind_of_tree(repo, history[i]) for i in (start, start + 400))
        claims = ts.generate(compiler, old) if compiler else sb.generate(old)
        renames = sb.renames_between(repo, history[start], history[start + 400])
        truth = ts.Truth(compiler, new, renames) if compiler else sb.Truth(new, renames)
        rng = random.Random(start)
        # Short values only, so every question has a crisp answer.
        claims = [
            c
            for c in claims
            if c["kind"] in KINDS and len(str(c["fact"])) < 60 and "/" not in c["qual"]
        ]
        rng.shuffle(claims)
        groups, seen = {True: [], False: []}, set()
        for claim in claims:
            key = (claim["qual"], str(claim["fact"][0]))
            if key in seen or claim["fact"][0] in ("self", "cls", "__init__"):
                continue
            still = truth(claim)[0]
            group = groups[still]
            # Caps stop one kind of question, or one deleted file, from dominating.
            if (
                len(group) < DRAWN
                and sum(c["kind"] == claim["kind"] for c in group) < 4
                and sum(c["path"] == claim["path"] for c in group) < 2
            ):
                group.append(claim)
                seen.add(key)
        score = len(groups[True]) + len(groups[False])
        if best is None or score > best[0]:
            best = (score, history[start], history[start + 400], groups)
        if score == 2 * DRAWN:
            break
    return best


def export(repo: Path, sha: str, target: Path) -> None:
    target.mkdir(parents=True)
    archive = subprocess.run(
        ["git", "-C", str(repo), "archive", sha], capture_output=True, check=True
    )
    subprocess.run(["tar", "-x", "-C", str(target)], input=archive.stdout, check=True)


def candidates(language: str, repo: Path, out: Path) -> None:
    _, old_sha, new_sha, groups = draw(language, repo)
    claims = groups[True] + groups[False]
    random.Random(1).shuffle(claims)
    items = []
    for number, claim in enumerate(claims, 1):
        note, question = words(claim)
        items.append(
            {
                **claim,
                "fact": list(claim["fact"]),
                "n": number,
                "note": note,
                "question": question,
                "still_true": claim in groups[True],
            }
        )
    out.mkdir(parents=True, exist_ok=True)
    export(repo, new_sha, out / "new")
    meta = {"repo": str(repo), "old": old_sha, "new": new_sha, "items": items}
    (out / "candidates.json").write_text(json.dumps(meta, indent=1), encoding="utf-8", newline="\n")
    counts = f"{len(groups[True])} true, {len(groups[False])} stale"
    print(f"{out.name}: {counts}, {old_sha[:10]}..{new_sha[:10]}")


def finalize(out: Path, verdicts_file: Path) -> None:
    meta = json.loads((out / "candidates.json").read_text(encoding="utf-8"))
    verdicts = {v["n"]: v["verdict"] for v in json.loads(verdicts_file.read_text(encoding="utf-8"))}
    repo = Path(meta["repo"])
    kept = {True: [], False: []}
    for item in meta["items"]:
        agreed = verdicts.get(item["n"]) == ("TRUE" if item["still_true"] else "FALSE")
        if agreed and len(kept[item["still_true"]]) < PER_GROUP:
            kept[item["still_true"]].append(item)
    claims = kept[True] + kept[False]
    random.Random(2).shuffle(claims)

    with tempfile.TemporaryDirectory() as scratch:
        old, new = Path(scratch) / "old", Path(scratch) / "new"
        export(repo, meta["old"], old)
        export(repo, meta["new"], new)
        store = Store(old)
        ids = []
        for item in claims:
            item["cited"] = f"{item['path']}:{item['start']}"
            if item["end"] != item["start"]:
                item["cited"] += f"-{item['end']}"
            ids.append(store.remember(item["note"], [item["cited"]]).id)
        shutil.copytree(old / ".cogni", new / ".cogni")
        checked = Store(new)
        tree = checked.tree()
        by_id = {m.id: m for m in checked.all()}
        recalled = [checked.verify(by_id[i], tree) for i in ids]
        cogni = "\n\n".join(render.checked(r, tree) for r in recalled)

    for number, (item, result) in enumerate(zip(claims, recalled), 1):
        item["n"], item["cogni"] = number, result.status
    (out / "plain.md").write_text(
        "".join(f"- {i['note']} (evidence: {i['cited']})\n" for i in claims),
        encoding="utf-8",
        newline="\n",
    )
    (out / "cogni.md").write_text(cogni + "\n", encoding="utf-8", newline="\n")
    (out / "questions.md").write_text(
        "".join(f"{i['n']}. {i['question']} (File at the time: {i['path']})\n" for i in claims),
        encoding="utf-8",
        newline="\n",
    )
    (out / "items.json").write_text(
        json.dumps({**meta, "items": claims}, indent=1), encoding="utf-8", newline="\n"
    )
    print(f"{out.name}: kept {len(kept[True])} true, {len(kept[False])} stale")


if __name__ == "__main__":
    if sys.argv[1] == "candidates":
        candidates(sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
    else:
        finalize(Path(sys.argv[2]), Path(sys.argv[3]))
