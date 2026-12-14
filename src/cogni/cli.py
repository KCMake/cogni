"""The `cogni` command."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from . import __version__

# Nothing heavy is imported here: `cogni hook ...` must reach its own error handling even if
# the syntax-tree libraries behind `store` cannot be imported. The command functions below
# import what they need when they run.
if TYPE_CHECKING:
    from .store import Store


def positive(text: str) -> int:
    """An argparse type: a whole number of at least 1."""
    try:
        number = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        prog="cogni",
        description="Code memory for AI agents that knows when it is out of date. "
        "Each memory cites the code that proves it; every time a memory is shown, "
        "the citation is checked against the code as it is now.",
        epilog="Run `cogni demo` for a short tour. Memories are kept in .cogni/ at the top of "
        "the repository (the nearest folder with .git or .cogni). "
        "Exit codes: 0 fine, 1 `check` found outdated memories, 2 a mistake in the command.",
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
    commands = top.add_subparsers(dest="command", required=True, metavar="command")

    add = commands.add_parser(
        "add",
        parents=[where],
        help="save a fact, with the code that proves it",
        description="Save a fact about the code and print its id. Cite the narrowest code "
        "that proves it. Without a citation the memory is stored but can never be checked.",
    )
    add.add_argument("text", help="the fact, as one sentence")
    add.add_argument(
        "-c",
        "--cite",
        action="append",
        default=[],
        help="code that proves the fact: file.py:10-12, file.py::name, file.py::func(param) "
        "or file.ts::Class.method; repeat for more than one",
    )

    recall = commands.add_parser(
        "recall",
        parents=[where],
        help="search memories; each is checked against the code",
        description="Search memories by keyword and check each result against the code. "
        "With no words, show the newest. Results are labelled VERIFIED, OUTDATED or UNCHECKED.",
    )
    recall.add_argument("query", nargs="*", help="keywords; quotes are not needed")
    recall.add_argument(
        "-n",
        "--limit",
        type=positive,
        default=5,
        help="most results to show, at least 1 (default 5)",
    )

    check = commands.add_parser(
        "check",
        parents=[where],
        help="verify every memory; exit 1 if any is outdated",
        description="Check every memory against the code and print the outdated ones and "
        "any with a caution, then a one-line count. Exits 1 if any memory is outdated or a "
        "memory file is damaged (with --strict, also if a cited file cannot be parsed or there "
        "are no memories at all), so it can fail a CI job. With no memories it prints a "
        "notice and, without --strict, still exits 0.",
    )
    check.add_argument(
        "--format",
        choices=("text", "json", "github"),
        default="text",
        help="text (default), json (the full report), or github (GitHub Actions annotations "
        "on the outdated memories' files and lines)",
    )
    check.add_argument(
        "--json",
        action="store_const",
        const="json",
        dest="format",
        help="same as --format json",
    )
    check.add_argument(
        "--strict",
        action="store_true",
        help="also exit 1 when a cited file cannot be parsed (UNCHECKED) or when there are no "
        "memories to check, for CI gates",
    )

    for name, help_text, long_text in (
        (
            "confirm",
            "say a memory is still true; re-record the code as it is now",
            "Use after reading the code and finding the memory's wording is still true "
            "although the code changed (for example after a rename). The wording is kept. "
            "If the fact itself changed, use `update` instead. Give new citations if the "
            "old ones no longer match.",
        ),
        (
            "update",
            "reword a memory (the old wording is kept as history)",
            "Replace a memory's wording. Without -c the memory keeps watching the same "
            "code, which only works while that code is unchanged; after a change, give "
            "new citations.",
        ),
    ):
        command = commands.add_parser(name, parents=[where], help=help_text, description=long_text)
        command.add_argument("id", help="the memory's id, as printed by add and recall")
        if name == "update":
            command.add_argument("text", help="the new wording")
        command.add_argument(
            "-c",
            "--cite",
            action="append",
            help="new citation, in the same forms as for add; repeat for more than one",
        )

    claims = commands.add_parser(
        "import",
        parents=[where],
        help="store the `- fact [cite: file.py:10-12]` bullets of an instructions file",
        description="Read bullets of the form `- fact [cite: path:lines; path::name]` from a "
        "Markdown file such as AGENTS.md and store each as a memory, so `check` can verify "
        "them. Paths are relative to the repository. Bullets already stored (same wording) "
        "are skipped. Exits 1 if any claim is refused (a secret, a path outside the "
        "repository, a missing file). The code is recorded as it is now, so run this "
        "when the claims are true, and commit .cogni/.",
    )
    claims.add_argument("file", help="the Markdown file, for example AGENTS.md")
    claims.add_argument(
        "--check",
        action="store_true",
        help="write nothing; exit 1 if a claim in the file is not stored yet or is refused",
    )
    forget = commands.add_parser("forget", parents=[where], help="delete a memory")
    forget.add_argument("id", help="the memory's id, as printed by add and recall")
    commands.add_parser(
        "demo",
        help="see it work in a throwaway folder (touches nothing of yours)",
        description="Save two facts about a small file in a temporary folder, edit the file, "
        "and show which memory went out of date. Nothing is written outside that folder.",
    )
    hook = commands.add_parser(
        "hook",
        help="Claude Code hook handler (started by Claude Code, not by you)",
        description="Read a Claude Code hook's JSON from standard input and print at most one "
        "JSON object. Events: SessionStart (summary of the notes), PostToolUse (notes that "
        "cite a file Claude just edited and are now outdated), UserPromptSubmit (off unless "
        "you register it). Always exits 0, so it can never break a session. Set "
        "COGNI_HOOK_DISABLE=1 to silence it. See docs/INTEGRATIONS.md.",
    )
    hook.add_argument(
        "event", nargs="?", default="", help="SessionStart, PostToolUse or UserPromptSubmit"
    )
    commands.add_parser(
        "mcp",
        parents=[where],
        help="run the MCP server for coding agents (started by the agent, not by you)",
        description="Run the MCP server on standard input and output. You normally do not run "
        "this yourself: register it with your agent, for example "
        "`claude mcp add --scope user cogni -- cogni mcp`. It offers the tools recall, "
        "remember, update_memory and forget.",
    )
    from . import init_cmd

    init = commands.add_parser(
        "init",
        parents=[where],
        help="wire the MCP server and instructions into Claude Code, Cursor, VS Code, ...",
        description="Add the Cogni MCP server and a short instruction block to an agent's "
        "project files. Prints what would change; nothing is written without --write. "
        "Existing settings are kept. See docs/INTEGRATIONS.md.",
    )
    init_cmd.add_arguments(init)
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


def run_check(store: Store, output: str = "text", strict: bool = False) -> int:
    from . import ci, render
    from .store import UNCITED

    results = store.verify_all()
    outdated = [r for r in results if r.outdated]
    unchecked = sum(r.status == UNCITED for r in results)
    unparsed = [r for r in results if r.unparsed]
    damaged = store.load()[1]
    if damaged and output != "github":  # a silent skip would let CI pass with memories missing
        print(render.unreadable(damaged), file=sys.stderr)
    if output == "json":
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
                        "reasons": [anchor.describe(key) for _, key in v.lost]
                        + ([v.note] if v.note else []),
                        "cautions": list(v.cautions),
                        **(
                            {"renamed": [list(r) for r in v.renames], "found_by": v.how}
                            if v.how
                            else {}
                        ),
                    }
                    for anchor, v in zip(r.memory.anchors, r.verdicts)
                ],
            }
            for r in results
        ]
        print(json.dumps(report, indent=2))
    else:
        if output == "github":
            for line in ci.github(results, store.root, damaged, strict):
                print(line)
        tree = store.tree()
        cautious = [
            r
            for r in results
            if not r.outdated and not r.unparsed and any(v.cautions for v in r.verdicts)
        ]
        for item in [] if output == "github" else outdated + unparsed + cautious:
            print(render.checked(item, tree), end="\n\n")
        count = f"{len(results)} {'memory' if len(results) == 1 else 'memories'}"
        verified = len(results) - len(outdated) - unchecked - len(unparsed)
        note = f" ({len(cautious)} with a caution)" if cautious else ""
        cannot = f", {len(unparsed)} unchecked (file does not parse)" if unparsed else ""
        print(
            f"{count}: {verified} verified{note}, {len(outdated)} outdated, "
            f"{unchecked} cite no code{cannot}."
        )
    empty = not results
    if empty:  # a gate that checks nothing must not look like a gate that passed
        notice = (
            f"no memories found in {store.folder}: nothing was checked. If memories are "
            "expected, check the folder Cogni runs in (--root, working-directory) and that "
            ".cogni/ is committed."
        )
        if output == "github":
            print(
                ci.annotation("error" if strict else "warning", notice, title="Cogni no memories")
            )
        else:
            print(f"cogni: {'error' if strict else 'warning'}: {notice}", file=sys.stderr)
    return 1 if outdated or damaged or (strict and (unparsed or empty)) else 0


def run_hook(args: list[str]) -> int:
    """`cogni hook`: exit code 0 and nothing but valid JSON (or nothing) on standard output,
    whatever goes wrong, including a failure to import the hook code itself."""
    try:
        from .hooks import main as hook_main

        return hook_main(args)
    except BaseException as error:  # noqa: BLE001 - a hook must never break the session
        with contextlib.suppress(Exception):  # even a closed standard error is no reason
            print(f"cogni hook: unexpected {type(error).__name__}: {error}", file=sys.stderr)
        return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # old Windows consoles cannot print everything
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    given = list(sys.argv[1:] if argv is None else argv)
    if given[:1] == ["hook"]:  # a hook never exits non-zero, so it skips argparse
        return run_hook(given[1:])
    args = parser().parse_args(argv)
    if args.command == "init":
        from . import init_cmd

        return init_cmd.run(args)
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
    from . import render
    from .store import CogniError, Store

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
            return run_check(store, args.format, args.strict)
        elif args.command == "import":
            from .claims import run_import

            return run_import(store, Path(args.file), args.check)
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
    except OSError as error:  # an unwritable or mistyped folder is a mistake, not a crash
        print(
            f"cogni: {error.strerror or error}" + (f": {error.filename}" if error.filename else ""),
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
