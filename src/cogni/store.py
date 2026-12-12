"""Memories on disk, one JSON file each, under `.cogni/memories/`.

One file per memory means two people (or two agents) adding memories on
different branches never get a merge conflict, and every change shows up in an
ordinary code review.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import secrets
import stat
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .detectors import CHANGED, MISSING, MOVED, UNPARSED, VERIFIED, Verdict, check, find_lines
from .evidence import PYTHON, TYPESCRIPT, Anchor, cannot_parse, capture, param_name, parse_file
from .worktree import WorkTree, find_secret

UNCITED = "uncited"
WIDE_CITATION = 8  # lines; wider citations raise false alarms noticeably
MAX_TEXT = 2000
MAX_CITATION = 80  # lines; beyond this almost any edit would mark it outdated
MEMORY_ID = re.compile(r"[0-9a-f]{4,32}")
MAX_FILE = 500_000  # bytes; far more than a memory needs
MAX_LINE = 2000  # characters in one cited line
SEVERITY = {VERIFIED: 0, MOVED: 1, UNPARSED: 2, CHANGED: 3, MISSING: 4}


class CogniError(Exception):
    """A mistake the caller can fix; the message says how."""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def find_root(start: Path | None = None) -> Path:
    """The repository to use.

    $COGNI_ROOT wins. Otherwise search upwards for .cogni or .git, starting from
    $CLAUDE_PROJECT_DIR (set by Claude Code for MCP servers) or the current folder.
    The nearest one wins, so a checkout nested inside another has its own memory.
    """
    if os.environ.get("COGNI_ROOT"):
        return Path(os.environ["COGNI_ROOT"]).resolve()
    here = Path(start or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()
    for folder in (here, *here.parents):
        if folder != Path.home() and any((folder / m).exists() for m in (".cogni", ".git")):
            return folder
    return here


def parse_citation(tree: WorkTree, citation: str, warnings: list[str] | None = None) -> Anchor:
    """Turn `file:10`, `file:10-14`, `file::Name` or `file::func(param)` into an anchor.

    GitHub's `file#L10-L14` and pytest's `file::Class::method` are accepted too.
    If this Python cannot parse the file, line numbers still work, but the citation can
    only be checked as plain text: that is added to `warnings`. A name cannot be found
    without parsing, so that is refused.
    """
    text = citation.strip()
    symbol = param = None
    start = end = 0
    if "::" in text:
        raw_path, symbol = text.split("::", 1)
        symbol = symbol.replace("::", ".")
        match = re.fullmatch(r"([\w.$#]+)(?:\(([\w$]+)\))?", symbol)
        if not match:
            raise CogniError(f"cannot read {citation!r}; try file.py::Class.method(param)")
        symbol, param = match.groups()
    else:
        match = re.fullmatch(r"(.+?)(?::|#L)(\d+)(?:-L?(\d+))?", text)
        if not match:
            raise CogniError(
                f"{citation!r} does not say which lines; try file.py:12-14 or file.py::name"
            )
        raw_path, start, end = match[1], int(match[2]), int(match[3] or match[2])
    try:
        path = tree.relative(raw_path.replace("\\", "/"))
    except ValueError as error:
        raise CogniError(str(error)) from None
    source = tree.read(path)
    if source is None:
        raise CogniError(f"cannot read {path} (missing, or larger than 1 MB)")
    if symbol:
        symbol, start, end = _locate(path, source, symbol, param)
    if end - start + 1 > MAX_CITATION:
        raise CogniError(
            f"{citation} spans {end - start + 1} lines (limit {MAX_CITATION}). "
            "Cite the few lines that prove the fact, for example one method or assignment."
        )
    try:
        only = (symbol, param) if symbol and param else None
        anchor = capture(path, source, start, end, tree=tree, only=only)
    except ValueError as error:
        raise CogniError(str(error)) from None
    if any(len(line) > MAX_LINE for line in anchor.text.split("\n")):
        raise CogniError(f"{citation} has a line over {MAX_LINE} characters; cite other lines")
    _refuse_secrets(anchor, citation)
    unreadable = path.endswith(PYTHON + TYPESCRIPT) and parse_file(path, source) is None
    if warnings is not None and unreadable:
        warnings.append(
            f"Warning: {cannot_parse(path, source)}. Until it parses, {citation} is "
            "checked as plain text only (whitespace ignored): a moved function or a "
            "changed constant it relies on will not be noticed."
        )
    return anchor


def _refuse_secrets(anchor: Anchor, citation: str) -> None:
    """Cited lines and referenced constants are written to disk and often committed."""
    kind = find_secret("\n".join([anchor.text, *anchor.readable.values()]))
    if kind:
        raise CogniError(f"{citation} would copy what looks like {kind} into .cogni/")


def _locate(path: str, source: str, symbol: str, param: str | None) -> tuple[str, int, int]:
    """(full name, first line, last line) of what `symbol` refers to."""
    parsed = parse_file(path, source)
    if parsed is None:
        raise CogniError(
            f"{cannot_parse(path, source)}. A name cannot be found without parsing, "
            "so cite line numbers instead"
        )
    scope, _, name = symbol.rpartition(".")  # an assignment such as Class.attr
    assigned = [u for u in parsed.units if u.scope == scope and u.key.startswith(f"{name} = ")]
    if symbol not in parsed.scopes and not (assigned and param is None):
        # `get` is enough for `Client.get` when only one thing is called that.
        matches = sorted(s for s in parsed.scopes if s.endswith(f".{symbol}"))
        if len(matches) == 1:
            symbol = matches[0]
        elif matches:
            raise CogniError(f"{symbol!r} is ambiguous in {path}: {', '.join(matches[:8])}")
    if param is not None:
        for unit in parsed.units:
            if unit.scope == symbol and param_name(unit.key) == param:
                return symbol, unit.start, unit.end
        if symbol in parsed.scopes:
            raise CogniError(f"{symbol} in {path} has no parameter {param!r}")
    elif symbol in parsed.scopes:
        return (symbol, *parsed.scopes[symbol])
    elif assigned:
        return symbol, assigned[0].start, assigned[0].end
    known = ", ".join(sorted(parsed.scopes)[:15]) or "none"
    raise CogniError(f"nothing called {symbol!r} in {path}; functions and classes: {known}")


def _only(anchor: Anchor) -> tuple[str, str] | None:
    """Was this a single-parameter citation? Then keep it one when re-anchoring."""
    if len(anchor.facts) == 1:
        scope, key = anchor.facts[0]
        name = param_name(key)
        if name:
            return scope, name
    return None


def _evidence(anchor: Anchor) -> tuple:
    """Everything a check depends on. Equal evidence means a true duplicate."""
    return anchor.path, anchor.text, anchor.facts, anchor.deps, anchor.guards


@dataclass
class Memory:
    id: str
    text: str
    anchors: list[Anchor] = field(default_factory=list)
    created: str = field(default_factory=now)
    updated: str = field(default_factory=now)
    history: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list, compare=False)  # not stored

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "text": self.text,
            "created": self.created,
            "updated": self.updated,
            "anchors": [a.to_dict() for a in self.anchors],
            "history": self.history,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Memory:
        text, created, updated = data["text"], data.get("created", ""), data.get("updated", "")
        history = data.get("history", [])
        if not all(isinstance(v, str) for v in (data["id"], text, created, updated)):
            raise ValueError("a field that should be text is not")
        if not isinstance(history, list):
            raise ValueError("history is not a list")
        anchors = [Anchor.from_dict(a) for a in data.get("anchors", [])]
        return cls(data["id"], text, anchors, created, updated, history)


@dataclass
class Checked:
    memory: Memory
    status: str
    verdicts: list[Verdict]

    @property
    def outdated(self) -> bool:
        return self.status in (CHANGED, MISSING)

    @property
    def unparsed(self) -> bool:
        """Cited code exists, but this Python cannot read the file: neither true nor false."""
        return self.status == UNPARSED


CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def tokenize(text: str) -> list[str]:
    """Split prose and identifiers: `getUserID` and `get_user_id` both match "user"."""
    words = []
    words += CJK.findall(text)  # written without spaces, so search by character
    for raw in re.findall(r"[^\W]+", CJK.sub(" ", text)):
        parts = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", raw)
        words.append(_singular(raw.lower()))
        if len(parts) > 1 or (parts and parts[0].lower() != raw.lower()):
            words += [_singular(p.lower()) for p in parts]
    return words


def _singular(word: str) -> str:
    """So "admins" finds "admin". Crude, but applied to queries and notes alike."""
    return word[:-1] if len(word) > 3 and word.endswith("s") and word[-2] != "s" else word


def rank(query: str, documents: list[str]) -> list[float]:
    """BM25 relevance of each document to the query."""
    docs = [Counter(tokenize(d)) for d in documents]
    lengths = [sum(d.values()) for d in docs]
    average = (sum(lengths) / len(lengths)) if docs else 0
    scores = [0.0] * len(docs)
    for term in set(tokenize(query)):
        containing = sum(term in d for d in docs)
        if not containing:
            continue
        idf = math.log(1 + (len(docs) - containing + 0.5) / (containing + 0.5))
        for i, doc in enumerate(docs):
            tf = doc[term]
            if tf:
                scores[i] += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * lengths[i] / average))
    return scores


class Store:
    def __init__(self, root: Path | None = None):
        self.root = Path(root).resolve() if root else find_root()
        self.folder = self.root / ".cogni" / "memories"

    def tree(self) -> WorkTree:
        return WorkTree(self.root)  # fresh each time: files change between calls

    # -- reading -------------------------------------------------------------

    def load(self) -> tuple[list[Memory], list[str]]:
        """(memories, names of files that could not be read as one).

        These files can arrive with a cloned repository, so nothing in them is
        trusted. In particular the id becomes a file name: it must be plain hex and
        match the file it came from, or it could point anywhere on disk.
        """
        memories, damaged = [], []
        self._inside_root()
        for path in sorted(self.folder.glob("*.json")):
            try:
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE:
                    raise ValueError("not an ordinary, small file")
                memory = Memory.from_dict(json.loads(path.read_text(encoding="utf-8")))
                if memory.id != path.stem or not MEMORY_ID.fullmatch(memory.id):
                    raise ValueError("id does not match the file name")
            except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
                damaged.append(path.name)  # one bad file must not take down the rest
                continue
            memories.append(memory)
        return sorted(memories, key=lambda m: (m.created, m.id)), damaged

    def all(self) -> list[Memory]:
        return self.load()[0]

    def get(self, memory_id: str) -> Memory:
        memories, damaged = self.load()
        for memory in memories:
            if memory.id == memory_id:
                return memory
        if f"{memory_id}.json" in damaged:
            raise CogniError(
                f"cannot read .cogni/memories/{memory_id}.json (a merge conflict?); fix the file"
            )
        raise CogniError(f"no memory with id {memory_id!r}")

    def verify(self, memory: Memory, tree: WorkTree | None = None) -> Checked:
        tree = tree or self.tree()
        if not memory.anchors:
            return Checked(memory, UNCITED, [])
        verdicts = [check(anchor, tree) for anchor in memory.anchors]
        worst = max(verdicts, key=lambda v: SEVERITY[v.status])
        return Checked(memory, worst.status, verdicts)

    def verify_all(self) -> list[Checked]:
        tree = self.tree()
        return [self.verify(m, tree) for m in self.all()]

    def recall(self, query: str = "", limit: int = 5) -> list[Checked]:
        memories = self.all()
        if query.strip():
            documents = [
                " ".join([m.text] + [f"{a.path} {a.symbol} {a.text}" for a in m.anchors])
                for m in memories
            ]
            scored = sorted(zip(rank(query, documents), range(len(memories))), reverse=True)
            memories = [memories[i] for score, i in scored if score > 0]
        else:
            memories = memories[::-1]
        tree = self.tree()
        return [self.verify(m, tree) for m in memories[: max(1, limit)]]

    # -- writing -------------------------------------------------------------

    def _inside_root(self) -> None:
        """A symlinked store would read and write some other project's notes."""
        if not self.folder.resolve().is_relative_to(self.root):
            raise CogniError(f"{self.folder} points outside {self.root}; remove that link")

    def _prepare(self) -> None:
        self._inside_root()
        self.folder.mkdir(parents=True, exist_ok=True)
        ignore = self.folder.parent / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*.tmp\nlock\n", encoding="utf-8")

    @contextlib.contextmanager
    def _locked(self):
        """One writer at a time for changes to existing memories."""
        self._prepare()
        with open(self.folder.parent / "lock", "a+b") as handle:
            try:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX)  # released when the file closes
            except ImportError:  # Windows
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)  # type: ignore[attr-defined]
            yield

    def _save(self, memory: Memory) -> None:
        for anchor in memory.anchors:
            _refuse_secrets(anchor, anchor.path)
        body = json.dumps(memory.to_dict(), indent=2) + "\n"
        if len(body.encode("utf-8")) > MAX_FILE // 2:
            raise CogniError("that memory would be too large to store; cite fewer or shorter lines")
        self._prepare()
        handle, temp = tempfile.mkstemp(dir=self.folder, suffix=".tmp")
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(body)
        mask = os.umask(0)
        os.umask(mask)
        os.chmod(temp, 0o666 & ~mask)  # mkstemp makes files only the owner can read
        os.replace(temp, self.folder / f"{memory.id}.json")

    @staticmethod
    def _clean(text: str) -> str:
        text = text.strip()
        kind = find_secret(text)
        if kind:
            raise CogniError(f"that text contains what looks like {kind}; leave it out")
        if not text:
            raise CogniError("a memory needs some text")
        if len(text) > MAX_TEXT:
            raise CogniError(f"keep a memory under {MAX_TEXT} characters; store one fact at a time")
        return text

    def remember(self, text: str, citations: list[str] | None = None) -> Memory:
        tree = self.tree()
        warnings: list[str] = []
        anchors = [parse_citation(tree, c, warnings) for c in citations or []]
        text = self._clean(text)
        for existing in self.all():  # agents often re-learn the same thing
            same_text = " ".join(existing.text.lower().split()) == " ".join(text.lower().split())
            if same_text and list(map(_evidence, existing.anchors)) == list(
                map(_evidence, anchors)
            ):
                return existing
        memory_id = secrets.token_hex(4)
        while (self.folder / f"{memory_id}.json").exists():  # never overwrite another memory
            memory_id = secrets.token_hex(4)
        memory = Memory(memory_id, text, anchors, warnings=warnings)
        self._save(memory)
        return memory

    def update(self, memory_id: str, text: str, citations: list[str] | None = None) -> Memory:
        """Replace what a memory says, keeping the old version as history."""
        with self._locked():
            return self._update(self.get(memory_id), text, citations)

    def _update(self, memory: Memory, text: str, citations: list[str] | None) -> Memory:
        tree = self.tree()
        warnings: list[str] = []
        if not citations:  # nothing new given: never drop the evidence silently
            anchors = self._reanchor(memory, tree)
        else:
            anchors = [parse_citation(tree, c, warnings) for c in citations]
        memory.history.append(
            {
                "text": memory.text,
                "replaced": now(),
                "cited": [f"{a.path}:{a.start}-{a.end}" for a in memory.anchors],
            }
        )
        memory.text, memory.anchors, memory.updated = self._clean(text), anchors, now()
        self._save(memory)
        memory.warnings = warnings
        return memory

    def confirm(self, memory_id: str, citations: list[str] | None = None) -> Memory:
        """Someone checked the memory is still true: record the code as it is now."""
        with self._locked():
            memory = self.get(memory_id)
            return self._update(memory, memory.text, citations)

    def _reanchor(self, memory: Memory, tree: WorkTree) -> list[Anchor]:
        anchors = []
        for old, verdict in zip(memory.anchors, self.verify(memory, tree).verdicts):
            changed = CogniError(
                f"the code cited at {old.path}:{old.start} has changed, "
                "so give new citations (for example file.py::name)"
            )
            if verdict.status == UNPARSED:  # not changed, just unreadable: say so
                raise CogniError(f"cannot re-confirm {old.path}:{old.start}: {verdict.note}")
            if not verdict.trusted or verdict.lines is None:
                raise changed
            source = tree.read(verdict.path)
            if source is None:
                raise CogniError(f"cannot read {verdict.path}")
            # Prefer the exact cited text: with repeated statements, the span of
            # the matching facts can be wider than what was originally cited. But
            # an identical line elsewhere in the file is not the cited line.
            for lines in (find_lines(source, old.text, old.start), verdict.lines):
                if lines is None:
                    continue
                anchor = capture(verdict.path, source, *lines, tree=tree, only=_only(old))
                if not Counter(old.facts) - Counter(anchor.facts):
                    anchors.append(anchor)
                    break
            else:
                raise changed
        return anchors

    def forget(self, memory_id: str) -> None:
        with self._locked():
            self.get(memory_id)
            (self.folder / f"{memory_id}.json").unlink()
