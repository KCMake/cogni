"""GitHub Actions workflow commands for `cogni check --format github`.

A line that starts with `::warning` or `::error` on a job's output becomes an
annotation on the pull request, attached to a file and line. Memory text comes from
`.cogni/`, which arrives with a cloned repository, so nothing stored there may be able
to end an annotation early, start another one or set a property. Every annotation is
therefore one physical line: the text is escaped the way GitHub's own toolkit does it.
"""

from __future__ import annotations

import os
from pathlib import Path

from .detectors import CHANGED, MISSING, UNPARSED
from .renames import tidy
from .render import one_line, visible
from .store import Checked

MAX_MESSAGE = 1500  # characters of memory text and reasons in one annotation
TITLE = "Cogni"


def escape_data(text: str) -> str:
    """The message part. `%` first, or the escapes themselves would be escaped."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_property(text: str) -> str:
    """A `key=value` part, where `:` and `,` also have a meaning."""
    return escape_data(text).replace(":", "%3A").replace(",", "%2C")


def annotation(
    level: str,
    message: str,
    file: str = "",
    line: int | None = None,
    end_line: int | None = None,
    title: str = TITLE,
) -> str:
    """One workflow command, always on a single line."""
    properties = []
    if file:
        properties.append(f"file={escape_property(file)}")
        if line:
            properties.append(f"line={int(line)}")
            if end_line and end_line != line:
                properties.append(f"endLine={int(end_line)}")
    properties.append(f"title={escape_property(title)}")
    return f"::{level} {','.join(properties)}::{escape_data(message)}"


def _text(text: str, limit: int = MAX_MESSAGE) -> str:
    """Stored text with invisible and control characters removed (line breaks kept)."""
    flat = text.replace("\r\n", "\n").replace("\r", "\n")
    flat = visible(flat[: limit * 2])
    return flat if len(flat) <= limit else flat[:limit] + " ..."


def _where(root: Path, path: str, base: Path, fallback: Path) -> str:
    """The path GitHub should use: relative to the repository root (`base`, the workspace).

    GitHub reads `file=` from the root of the repository. Outside a workspace, or for a file
    outside it, the path is relative to the folder the job runs in (`fallback`), and failing
    that to the project root."""
    path = one_line(path, 400)
    full = root / path
    for start in (base, fallback):
        try:
            return full.relative_to(start).as_posix()
        except ValueError:
            continue
    return path  # not under either: say it relative to the project root


def _workspace(cwd: Path) -> Path:
    """$GITHUB_WORKSPACE (symbolic links resolved) when GitHub Actions set it, else the cwd."""
    given = os.environ.get("GITHUB_WORKSPACE", "").strip()
    if given:
        try:
            return Path(given).resolve()
        except (OSError, RuntimeError):
            pass
    return cwd


def github(
    results: list[Checked],
    root: Path,
    damaged: list[str],
    strict: bool = False,
    cwd: Path | None = None,
) -> list[str]:
    """Annotations for outdated memories (errors), memories that cannot be checked
    (warnings, errors with `strict`), cautions (warnings) and unreadable memory files.

    File names are relative to $GITHUB_WORKSPACE (the repository root) when it is set, and
    to the current folder otherwise."""
    cwd = (cwd or Path.cwd()).resolve()
    base = _workspace(cwd)
    lines = [
        annotation(
            "error",
            "cannot read this memory file (a merge conflict?)",
            _where(root, f".cogni/memories/{name}", base, cwd),
            title="Cogni damaged memory",
        )
        for name in damaged
    ]
    for item in results:
        memory = item.memory
        for anchor, verdict in zip(memory.anchors, item.verdicts):
            level, kind, reasons = "", "", []
            if verdict.status in (CHANGED, MISSING):
                level, kind = "error", "outdated memory"
                gone = verdict.status == MISSING
                reasons = ["the cited code is gone" if gone else "the cited code changed"]
                reasons += [anchor.describe(key) for _, key in verdict.lost[:4]]
            elif verdict.status == UNPARSED:
                level, kind = "error" if strict else "warning", "unchecked memory"
                reasons = [verdict.note or "the cited file cannot be parsed"]
            elif verdict.cautions:
                level, kind = "warning", "memory with a caution"
                reasons = list(verdict.cautions[:4])
            elif verdict.renames:
                level, kind = "warning", "memory about renamed code"
                reasons = [f"the cited code was renamed: {tidy(verdict.renames)}"]
            if not level:
                continue
            lines_at = verdict.lines if verdict.trusted and verdict.lines else None
            first, last = lines_at or (anchor.start, anchor.end)
            path = verdict.path if verdict.trusted else anchor.path
            body = [f"Memory {memory.id}: {_text(memory.text, 600)}"]
            body += [_text(reason, 300) for reason in reasons]
            lines.append(
                annotation(
                    level,
                    "\n".join(body),
                    _where(root, path, base, cwd),
                    first,
                    last,
                    title=f"Cogni {kind}",
                )
            )
    return lines
