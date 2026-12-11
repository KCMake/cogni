"""The `cogni` command."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__, render
from .store import CogniError, Store


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        prog="cogni", description="Code memory for AI agents that knows when it is out of date."
    )
    top.add_argument("--version", action="version", version=__version__)
    commands = top.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add", help="save a fact")
    add.add_argument("text")
    add.add_argument(
        "-c",
        "--cite",
        action="append",
        default=[],
        help="file.py:10-12, file.ts::name or file.py::func(param); repeatable",
    )

    recall = commands.add_parser("recall", help="search memories and check them")
    recall.add_argument("query", nargs="*")
    recall.add_argument("-n", "--limit", type=int, default=5)

    check = commands.add_parser("check", help="verify every memory; exit 1 if any is outdated")
    check.add_argument("--json", action="store_true")

    for name, help_text in (("confirm", "mark a memory as still true"), ("update", "reword it")):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("id")
        if name == "update":
            command.add_argument("text")
        command.add_argument("-c", "--cite", action="append")

    commands.add_parser("forget", help="delete a memory").add_argument("id")
    commands.add_parser("demo", help="see it work in a throwaway folder")
    commands.add_parser("mcp", help="run the MCP server for coding agents")
    return top


def run_check(store: Store, as_json: bool) -> int:
    results = store.verify_all()
    outdated = [r for r in results if r.outdated]
    damaged = store.load()[1]
    for name in damaged:  # a silent skip would let CI pass with memories missing
        print(f"cogni: cannot read .cogni/memories/{name}", file=sys.stderr)
    if as_json:
        print(
            json.dumps(
                [{"id": r.memory.id, "status": r.status, "text": r.memory.text} for r in results],
                indent=2,
            )
        )
    else:
        tree = store.tree()
        for item in outdated:
            print(render.checked(item, tree), end="\n\n")
        print(f"{len(results)} memories checked, {len(outdated)} outdated.")
    return 1 if outdated or damaged else 0


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "demo":
        from .demo import run

        run()
        return 0
    if args.command == "mcp":
        from .server import main as serve

        serve()
        return 0
    store = Store()
    try:
        if args.command == "add":
            print(render.saved(store.remember(args.text, args.cite)))
        elif args.command == "recall":
            tree = store.tree()
            results = store.recall(" ".join(args.query), args.limit)
            print("\n\n".join(render.checked(r, tree) for r in results) or "No matching memories.")
        elif args.command == "check":
            return run_check(store, args.json)
        elif args.command == "confirm":
            print(render.saved(store.confirm(args.id, args.cite)))
        elif args.command == "update":
            print(render.saved(store.update(args.id, args.text, args.cite)))
        elif args.command == "forget":
            store.forget(args.id)
            print(f"Deleted {args.id}.")
    except CogniError as error:
        print(f"cogni: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
