"""Claude Code hooks: `cogni hook SessionStart|PostToolUse|UserPromptSubmit`.

Claude Code starts the command, writes one JSON object to its standard input and reads
at most one JSON object from its standard output. The protocol facts used here were read
from code.claude.com/docs (hooks page) and are listed in docs/INTEGRATIONS.md, together
with what could not be verified. Nothing here has run inside Claude Code; the tests feed
the documented input shapes through a pipe.

Rules this module keeps:

- A hook must never break the user's session, so every internal error ends in exit code 0
  and a one-line message on standard error. (Exit code 2 would be a blocking error.)
- Standard output is either empty or exactly one JSON object.
- The text given to Claude states facts ("this note is OUTDATED: the cited code changed"),
  not instructions, and is capped below Claude Code's own limit of 10,000 characters.
- Stored note text and paths arrive with a cloned repository, so they are treated as
  untrusted: control characters are removed, quotes and angle brackets are neutralised, and
  each note is quoted as data.
- No network access and nothing is written: the hooks only read `.cogni/` and the code.
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from . import render, textfacts
from .detectors import CHANGED, MISSING, MOVED, UNPARSED, VERIFIED
from .store import UNCITED, Checked, CogniError, Store, find_root
from .worktree import find_secret

EVENTS = {
    "sessionstart": "SessionStart",
    "posttooluse": "PostToolUse",
    "userpromptsubmit": "UserPromptSubmit",
}
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
# Claude Code documents `file_path` for Edit and Write; the others are guesses for tools whose
# input was not documented (MultiEdit, NotebookEdit) and for older or newer versions.
PATH_KEYS = ("file_path", "filePath", "path", "notebook_path")
DISABLE_VARIABLE = "COGNI_HOOK_DISABLE"

MAX_CONTEXT = 10_000  # Claude Code truncates additionalContext beyond this
SAFE_CONTEXT = 9_600  # leave room so that our own cut-off notice survives
MAX_STDIN = 16_000_000  # bytes; a Write call carries the whole file
MAX_LISTED = 10  # outdated notes named in one message
NOTE_CHARS = 220  # characters of one note's text
REASON_CHARS = 110
SOFT_BUDGET = 8.0  # seconds of checking before the rest is skipped and said so
HARD_LIMIT = 25.0  # seconds; hooks.json asks Claude Code to stop us at 30
PROMPT_NOTES = 3
STOP_WORDS = frozenset(
    {
        "about",
        "after",
        "again",
        "also",
        "because",
        "been",
        "before",
        "being",
        "could",
        "does",
        "from",
        "have",
        "into",
        "just",
        "like",
        "make",
        "more",
        "only",
        "other",
        "over",
        "please",
        "should",
        "some",
        "than",
        "that",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "very",
        "want",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "will",
        "with",
        "would",
        "your",
    }
)


def log(message: str) -> None:
    print(f"cogni hook: {message}", file=sys.stderr)


# -- input ----------------------------------------------------------------------------------


def read_payload(stream: Any) -> dict:
    """The hook's JSON input, or {} if there is none or it is not an object."""
    try:
        if stream is None or (hasattr(stream, "isatty") and stream.isatty()):
            return {}  # run by hand in a terminal: do not wait for input
        raw = stream.read(MAX_STDIN)
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "replace")
        data = json.loads(raw) if raw and raw.strip() else {}
    except (OSError, ValueError, RecursionError) as error:
        log(f"cannot read the hook input ({type(error).__name__}); doing nothing")
        return {}
    return data if isinstance(data, dict) else {}


def edited_path(payload: dict) -> str | None:
    """The file an Edit, Write or MultiEdit call changed, as Claude Code reported it."""
    tool = payload.get("tool_name")
    if isinstance(tool, str) and tool and tool not in EDIT_TOOLS:
        return None
    sources = []
    for key in ("tool_input", "tool_response"):
        value = payload.get(key)
        if isinstance(value, str):  # the error text of a failed call, or a JSON string
            try:
                value = json.loads(value)
            except ValueError:
                continue
        if isinstance(value, dict):
            sources.append(value)
    for source in sources:
        for key in PATH_KEYS:
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def open_store(payload: dict) -> Store | None:
    """The project's store, or None when there is no `.cogni/memories/` (then say nothing)."""
    cwd = payload.get("cwd")
    start = Path(cwd) if isinstance(cwd, str) and cwd and Path(cwd).is_dir() else None
    root = find_root(start)
    if not (root / ".cogni" / "memories").is_dir():
        return None
    return Store(root)


def project_path(store: Store, payload: dict, given: str) -> str | None:
    """`given` (absolute, or relative to the session's folder) as a path inside the project."""
    path = Path(given)
    if not path.is_absolute():
        cwd = payload.get("cwd")
        path = (Path(cwd) if isinstance(cwd, str) and cwd else store.root) / path
    try:
        return path.resolve().relative_to(store.root).as_posix()
    except (OSError, RuntimeError, ValueError):
        return None


# -- text for Claude --------------------------------------------------------------------------


def clean(text: str, limit: int) -> str:
    """Untrusted text as one short line that cannot close the quote or a tag around it."""
    flat = render.one_line(text, 4 * limit)
    flat = flat.replace('"', "'").replace("`", "'")
    flat = re.sub(r"<(?=[/!?A-Za-z])", "< ", flat)
    return flat if len(flat) <= limit else flat[: limit - 3].rstrip() + "..."


def where(anchor: Any) -> str:
    lines = f"{anchor.start}-{anchor.end}" if anchor.end != anchor.start else str(anchor.start)
    return f"{clean(anchor.path, 160)}:{lines}"


def now_value(tree: Any, anchor: Any, verdict: Any, scope: str, key: str) -> str | None:
    """What a changed constant or default says today, when Cogni can tell."""
    today = render.replacement(tree, anchor, verdict.path, scope, key)
    if today is None and anchor.tkind in textfacts.STRUCTURED:
        text = tree.read(verdict.path) or ""
        today = textfacts.now_value(anchor, text, key.split(" = ")[0])
    if today and find_secret(today, verdict.path):  # this text goes into the model's context
        return None
    return today


def outdated_line(item: Checked, tree: Any) -> str:
    """One bullet: the note, where it cites, and what changed (up to two lost facts)."""
    note = f'- [{clean(item.memory.id, 32)}] "{clean(item.memory.text, NOTE_CHARS)}"'
    details = []
    for anchor, verdict in zip(item.memory.anchors, item.verdicts):
        if verdict.status not in (CHANGED, MISSING):
            continue
        state = "the cited code is gone" if verdict.status == MISSING else "the cited code changed"
        detail = f"cites {where(anchor)}: {state}"
        try:
            for scope, key in verdict.lost[:2]:
                detail += f"; {clean(anchor.describe(key), REASON_CHARS)} is no longer found"
                today = now_value(tree, anchor, verdict, scope, key)
                if today:
                    detail += f", it is now: {clean(today, REASON_CHARS)}"
        except Exception as error:  # noqa: BLE001 - the bullet is still useful without a detail
            log(f"no detail for note {item.memory.id} ({type(error).__name__})")
        details.append(detail)
    return f"{note} ({'; '.join(details)})" if details else note


def cap(text: str) -> str:
    if len(text) <= SAFE_CONTEXT:
        return text
    return text[:SAFE_CONTEXT].rstrip() + "\n... (cut: over the 10,000 character limit)"


def verify_some(
    store: Store, memories: Iterable[Any], deadline: float
) -> tuple[list[Checked], int]:
    """Check notes until the deadline. Returns (results, how many were not reached)."""
    results: list[Checked] = []
    todo = list(memories)
    tree = store.tree()
    with tree.snapshot():
        for index, memory in enumerate(todo):
            if time.monotonic() > deadline:
                return results, len(todo) - index
            results.append(store.verify(memory, tree))
    return results, 0


# -- the three events ---------------------------------------------------------------------------


def session_start(payload: dict, deadline: float) -> str | None:
    store = open_store(payload)
    if store is None:
        return None
    memories, damaged = store.load()
    if not memories and not damaged:
        return None
    results, skipped = verify_some(store, memories, deadline)
    count = {name: 0 for name in (VERIFIED, MOVED, CHANGED, MISSING, UNPARSED, UNCITED)}
    for item in results:
        count[item.status] += 1
    bad = [item for item in results if item.outdated]
    parts = [
        f"{count[VERIFIED] + count[MOVED]} VERIFIED",
        f"{count[CHANGED]} OUTDATED (cited code changed)",
        f"{count[MISSING]} MISSING (cited code gone)",
    ]
    if count[UNPARSED] + count[UNCITED]:
        parts.append(f"{count[UNPARSED] + count[UNCITED]} UNCHECKED (no citation or unparsable)")
    lines = [
        f"Cogni code memory: {len(memories)} stored notes about this project, checked just now "
        f"against the code on disk: {', '.join(parts)}."
    ]
    if damaged:
        lines.append(f"{len(damaged)} note file(s) in .cogni/memories could not be read.")
    if skipped:
        lines.append(f"{skipped} note(s) were not checked: the time budget ran out.")
    if bad:
        lines.append("OUTDATED and MISSING notes (quoted, written by earlier sessions):")
        tree = store.tree()
        with tree.snapshot():
            lines += [outdated_line(item, tree) for item in bad[:MAX_LISTED]]
        if len(bad) > MAX_LISTED:
            lines.append(f"... and {len(bad) - MAX_LISTED} more; `cogni check` lists all of them.")
        lines.append(
            "A note marked OUTDATED or MISSING describes the code as it was; "
            "the code it cites is different now."
        )
    return cap("\n".join(lines))


def post_tool_use(payload: dict, deadline: float) -> str | None:
    given = edited_path(payload)
    if given is None:
        return None
    store = open_store(payload)
    if store is None:
        return None
    rel = project_path(store, payload, given)
    if rel is None:
        return None
    memories, _ = store.load()
    related = [
        m
        for m in memories
        if any(a.path == rel or any(path == rel for path, _ in a.deps) for a in m.anchors)
    ]
    if not related:
        return None
    results, skipped = verify_some(store, related, deadline)
    bad = [item for item in results if item.outdated]
    if not bad:
        return None
    still = len(results) - len(bad)
    count = f"{len(bad)} stored note{'s' if len(bad) != 1 else ''}"
    lines = [
        f"Cogni: after the change to {clean(rel, 160)}, {count} citing it "
        f"{'are' if len(bad) != 1 else 'is'} OUTDATED against the code now on disk "
        f"({still} other note(s) citing it still verify). Quoted notes, written earlier:"
    ]
    tree = store.tree()
    with tree.snapshot():
        lines += [outdated_line(item, tree) for item in bad[:MAX_LISTED]]
    if len(bad) > MAX_LISTED:
        lines.append(f"... and {len(bad) - MAX_LISTED} more.")
    if skipped:
        lines.append(f"{skipped} note(s) citing this file were not checked: time budget.")
    return cap("\n".join(lines))


def user_prompt(payload: dict, deadline: float) -> str | None:
    """Optional: the notes that best match the prompt, with their status. Not on by default."""
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return None
    words = re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", prompt[:4000])
    words = [w for w in words if w.lower() not in STOP_WORDS]
    if not words:
        return None
    store = open_store(payload)
    if store is None:
        return None
    memories, _ = store.load()
    if not memories:
        return None
    results = store.recall(" ".join(words[:40]), PROMPT_NOTES)
    if not results or time.monotonic() > deadline:
        return None
    labels = {VERIFIED: "VERIFIED", MOVED: "VERIFIED", CHANGED: "OUTDATED", MISSING: "OUTDATED"}
    tree = store.tree()
    lines = ["Cogni notes matching this prompt by keyword (checked against the code just now):"]
    with tree.snapshot():
        for item in results:
            label = labels.get(item.status, "UNCHECKED")
            if item.outdated:
                lines.append(outdated_line(item, tree).replace("- [", f"- {label} [", 1))
                continue
            cites = ", ".join(where(a) for a in item.memory.anchors[:3])
            tail = f" (cites {cites})" if cites else ""
            lines.append(
                f'- {label} [{clean(item.memory.id, 32)}] "{clean(item.memory.text, NOTE_CHARS)}"'
                f"{tail}"
            )
    return cap("\n".join(lines))


HANDLERS = {
    "SessionStart": session_start,
    "PostToolUse": post_tool_use,
    "UserPromptSubmit": user_prompt,
}


def output(event: str, context: str) -> str:
    return json.dumps(
        {"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}
    )


def respond(event_arg: str, payload: dict, budget: float = SOFT_BUDGET) -> str | None:
    """The JSON text to print for this event, or None for no output."""
    if os.environ.get(DISABLE_VARIABLE, "").strip().lower() in ("1", "true", "yes", "on"):
        return None
    event = EVENTS.get(re.sub(r"[^a-z]", "", event_arg.lower()))
    if event is None:  # fall back to what Claude Code says it is running
        named = payload.get("hook_event_name")
        event = EVENTS.get(re.sub(r"[^a-z]", "", named.lower())) if isinstance(named, str) else None
    if event is None:
        log(f"unknown event {event_arg!r}; supported: {', '.join(EVENTS.values())}")
        return None
    context = HANDLERS[event](payload, time.monotonic() + budget)
    return output(event, context) if context else None


def main(
    argv: list[str] | None = None,
    stdin: Any = None,
    stdout: Any = None,
    hard_limit: float = HARD_LIMIT,
) -> int:
    """Always returns 0: a failing hook must not stop or alarm the user's session."""
    out = stdout or sys.stdout
    done = threading.Event()

    def give_up() -> None:  # a stuck git call or a huge file must not hang the session
        if not done.is_set():
            log(f"gave up after {hard_limit:g} s; no output")
            os._exit(0)

    watchdog = threading.Timer(hard_limit, give_up)
    watchdog.daemon = True
    watchdog.start()
    try:
        args = list(sys.argv[1:] if argv is None else argv)
        event_arg = next((a for a in args if not a.startswith("-")), "")
        if stdin is None:
            stdin = getattr(sys.stdin, "buffer", sys.stdin)
        payload = read_payload(stdin)
        text = respond(event_arg or str(payload.get("hook_event_name", "")), payload)
        if text:
            out.write(text + "\n")
            out.flush()
    except (CogniError, OSError, ValueError, RecursionError) as error:
        log(f"{type(error).__name__}: {error}")
    except Exception as error:  # noqa: BLE001 - nothing may escape a hook
        log(f"unexpected {type(error).__name__}: {error}")
    finally:
        done.set()
        watchdog.cancel()
    return 0
