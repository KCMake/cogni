"""The `cogni` command."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from . import __version__, render
from .store import UNCITED, CogniError, Store


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        prog="cogni", description="Code memory for AI agents that knows when it is out of date."
    )
    top.add_argument("--version", action="version", version=__version__)
    where = argparse.ArgumentParser(add_help=False)
    where.add_argument(
        "--root",
        metavar="DIR",
        # SUPPRESS: a subcommand that is not given --root must not erase the top-level one.
        default=argparse.SUPPRESS,
        help="use DIR as the project, even if it has no .git or other project files; "
        "without this Cogni looks upwards for .cogni or .git, and refuses to create .cogni "
        "in your home folder or a folder that does not look like a project",
    )
    top.add_argument("--root", metavar="DIR", default=None, help=argparse.SUPPRESS)
    commands = top.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add", parents=[where], help="save a fact")
    add.add_argument("text")
    add.add_argument(
        "-c",
        "--cite",
        action="append",
        default=[],
        help="file.py:10-12, file.ts::name or file.py::func(param); repeatable",
    )

    recall = commands.add_parser("recall", parents=[where], help="search memories and check them")
    recall.add_argument("query", nargs="*")
    recall.add_argument("-n", "--limit", type=int, default=5)

    check = commands.add_parser(
        "check", parents=[where], help="verify every memory; exit 1 if any is outdated"
    )
    check.add_argument("--json", action="store_true")

    for name, help_text in (("confirm", "mark a memory as still true"), ("update", "reword it")):
        command = commands.add_parser(name, parents=[where], help=help_text)
        command.add_argument("id")
        if name == "update":
            command.add_argument("text")
        command.add_argument("-c", "--cite", action="append")

    commands.add_parser("forget", parents=[where], help="delete a memory").add_argument("id")
    commands.add_parser("demo", help="see it work in a throwaway folder")
    commands.add_parser("mcp", parents=[where], help="run the MCP server for coding agents")
    return top


def from_here(store: Store, citations: list[str] | None) -> list[str] | None:
    """On the command line, paths are relative to the folder you are in."""
    if citations is None:
        return None
    result = []
    for citation in citations:
        split = re.search(r"::|:\d|#L", citation)
        at = split.start() if split else len(citation)
        path, rest = citation[:at].strip(), citation[at:].strip()
        full = Path.cwd() / path
        if path and full.is_file() and full.resolve().is_relative_to(store.root):
            path = full.resolve().relative_to(store.root).as_posix()
        result.append(path + rest)
    return result


def run_check(store: Store, as_json: bool) -> int:
    results = store.verify_all()
    outdated = [r for r in results if r.outdated]
    unchecked = sum(r.status == UNCITED for r in results)
    damaged = store.load()[1]
    if damaged:  # a silent skip would let CI pass with memories missing
        print(render.unreadable(damaged), file=sys.stderr)
    if as_json:
        report = [
            {
                "id": r.memory.id,
                "status": r.status,
                "text": r.memory.text,
                "evidence": [
                    {
                        "path": v.path,
                        "lines": v.lines,
                        "status": v.status,
                        "reasons": [anchor.describe(key) for _, key in v.lost],
                        "cautions": list(v.cautions),
                    }
                    for anchor, v in zip(r.memory.anchors, r.verdicts)
                ],
            }
            for r in results
        ]
        print(json.dumps(report, indent=2))
    else:
        tree = store.tree()
        cautious = [r for r in results if not r.outdated and any(v.cautions for v in r.verdicts)]
        for item in outdated + cautious:
            print(render.checked(item, tree), end="\n\n")
        count = f"{len(results)} {'memory' if len(results) == 1 else 'memories'}"
        verified = len(results) - len(outdated) - unchecked
        note = f" ({len(cautious)} with a caution)" if cautious else ""
        print(
            f"{count}: {verified} verified{note}, {len(outdated)} outdated, "
            f"{unchecked} cite no code."
        )
    return 1 if outdated or damaged else 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # old Windows consoles cannot print everything
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = parser().parse_args(argv)
    if args.command == "demo":
        from .demo import run

        run()
        return 0
    if args.command == "mcp":
        from .server import main as serve

        if args.root:
            os.environ["COGNI_ROOT"] = str(Path(args.root).resolve())

        serve()
        return 0
    try:
        store = Store(Path(args.root) if args.root else None)
        if args.command == "add":
            print(render.saved(store.remember(args.text, from_here(store, args.cite))))
        elif args.command == "recall":
            tree = store.tree()
            results = store.recall(" ".join(args.query), args.limit)
            print("\n\n".join(render.checked(r, tree) for r in results) or "No matching memories.")
            damaged = store.load()[1]
            if damaged:
                print(render.unreadable(damaged), file=sys.stderr)
        elif args.command == "check":
            return run_check(store, args.json)
        elif args.command == "confirm":
            print(render.saved(store.confirm(args.id, from_here(store, args.cite))))
        elif args.command == "update":
            print(render.saved(store.update(args.id, args.text, from_here(store, args.cite))))
        elif args.command == "forget":
            store.forget(args.id)
            print(f"Deleted {args.id}.")
    except CogniError as error:
        print(f"cogni: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
