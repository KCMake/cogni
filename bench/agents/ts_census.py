#!/usr/bin/env python3
"""Stage 0 census for TypeScript: how many `default` facts could a repository yield?

    ts_census.py --repo PATH [--repo PATH ...] [--pin NAME=SHA] [--gap 400] [--out census.json]

`make_tasks_v2.py` reads Python only. This counts the same kind of fact in TypeScript so
the feasibility check (PLAN-v2.md section 9) can include it: a parameter whose default is
a named constant that is a literal, defined in another file (up to 3 imports away), at
two commits `--gap` first-parent commits apart. The value is the literal's text from the
TypeScript compiler (`bench/ts_truth.js`). Unlike the Python generator there is no second,
text-based derivation, so "pass" here means "cross-file at both commits" only. It selects
nothing and writes no task. Needs Node.js and the `typescript` package (NODE_PATH).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent)]

import stalebench as sb  # noqa: E402
import stalebench_ts as st  # noqa: E402


def locate(truth: st.Truth, path: str, name: str, hops: int = 3) -> tuple[str, str, str] | None:
    """(literal, file that defines it, its name there) for a module-level name, following
    imports and re-exports. The same walk as `Truth.constant`, but it says where it ended."""
    model = truth.model(path)
    if model is None:
        return None
    values = {n: v for n, v in model["scopes"][""][0]["facts"].get("constant", [])}
    if name in values:
        return values[name], path, name
    if name in model["imports"] and hops:
        specifier, original = model["imports"][name]
        target = st.resolve(truth.tree, path, specifier)
        return target and locate(truth, target, original, hops - 1)
    return None


def defaults(compiler: st.Compiler, tree: st.CommitTree) -> dict[tuple[str, str, str], dict]:
    """(file, scope, parameter) -> the literal behind its default and where it is defined."""
    truth = st.Truth(compiler, tree)
    found: dict[tuple[str, str, str], dict] = {}
    for path in tree.python_files():
        model = truth.model(path)
        for claim in (model or {}).get("claims", []):
            if claim["kind"] != "indirect-default" or len(model["scopes"][claim["qual"]]) != 1:
                continue
            argument, ident = claim["fact"]
            where = locate(truth, path, ident)
            if where:
                value, site, name = where
                found[(path, claim["qual"], argument)] = {
                    "value": value,
                    "site": site,
                    "name": name,
                }
    return found


def census_world(repo_path: Path, gap: int, new_sha: str | None = None) -> dict:
    repo = sb.Repo(repo_path)
    history = repo.git("rev-list", "--first-parent", "--reverse", new_sha or "HEAD").split()
    gap = min(gap, len(history) // 2)
    new, old = history[-1], history[-1 - gap]
    compiler = st.Compiler()
    try:
        before = defaults(compiler, st.CommitTree(repo, old))
        after = defaults(compiler, st.CommitTree(repo, new))
    finally:
        compiler.node.kill()
    renames = sb.renames_between(repo, old, new)
    facts = []
    for (path, qual, argument), then in sorted(before.items()):
        if then["site"] == path:
            continue  # defined in the same file: cheap to check
        moved = renames.get(path, path)
        now = after.get((moved, qual, argument))
        if now is not None:
            facts.append((moved, then, now))
    cross = [f for f in facts if f[2]["site"] != f[0]]  # still another file at the new commit
    stale = [f for f in cross if f[1]["value"] != f[2]["value"]]
    files = Counter(f[0] for f in stale)
    row = {
        "facts": len(facts),
        "stale": sum(f[1]["value"] != f[2]["value"] for f in facts),
        "strict": len(cross),
        "strict_stale": len(stale),
        "pass": len(cross),
        "pass_stale": len(stale),
        "pass_stale_capped": sum(min(2, n) for n in files.values()),
        "pass_stale_touched": 0,
        "pass_stale_constants": len({(f[2]["site"], f[2]["name"]) for f in stale}),
    }
    return {
        "world": repo_path.name,
        "old": old,
        "new": new,
        "gap": gap,
        "first_parent_commits": len(history),
        "families": {"default": row},
        "dropped": {},
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--repo", action="append", required=True)
    parser.add_argument("--gap", type=int, default=400)
    parser.add_argument("--pin", action="append", help="NAME=SHA: the new commit")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    pinned = dict(p.split("=", 1) for p in args.pin or [])
    worlds = []
    for repo in map(Path, args.repo):
        worlds.append(census_world(repo, args.gap, pinned.get(repo.name)))
        print(json.dumps(worlds[-1]), file=sys.stderr)
    keys = worlds[0]["families"]["default"]
    totals = {"default": {k: sum(w["families"]["default"][k] for w in worlds) for k in keys}}
    text = json.dumps({"version": 1, "gap": args.gap, "worlds": worlds, "totals": totals}, indent=1)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
