"""Memories on disk, one JSON file each, under `.cogni/memories/`.

One file per memory means two people (or two agents) adding memories on
different branches never get a merge conflict, and every change shows up in an
ordinary code review.
"""

from __future__ import annotations

import contextlib
import errno
import json
import math
import os
import re
import secrets
import stat
import time
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import golang
from .detectors import CHANGED, MISSING, MOVED, UNPARSED, VERIFIED, Verdict, check, find_lines
from .evidence import (
    DETECTOR_LEVEL,
    GO,
    JAVASCRIPT,
    PYTHON,
    TYPESCRIPT,
    Anchor,
    cannot_parse,
    capture,
    param_name,
    parse_file,
)
from .renames import renamed_anchor
from .worktree import WorkTree, find_secret

UNCITED = "uncited"
WIDE_CITATION = 8  # lines; wider citations raise false alarms noticeably
MAX_TEXT = 2000
MAX_CITATION = 80  # lines; beyond this almost any edit would mark it outdated
MEMORY_ID = re.compile(r"[0-9a-f]{4,32}")
MAX_FILE = 500_000  # bytes; far more than a memory needs
MAX_LINE = 2000  # characters in one cited line
MAX_LINE_NUMBER = 10_000_000  # a stored citation beyond this cannot be real
LOCK_WAIT = 30.0  # seconds to wait for another Cogni process before giving up
LOCK_POLL = 0.05
RESOLVE_TRIES = 6  # looks at a store folder that might be half created, 0.31 s of waiting in all
RESOLVE_WAIT = 0.01
# What a lock that someone else holds looks like: POSIX says EAGAIN or EACCES, Windows
# says EACCES, or EDEADLK after msvcrt has retried for about ten seconds.
LOCK_BUSY = {errno.EAGAIN, errno.EACCES, errno.EDEADLK, getattr(errno, "EDEADLOCK", errno.EDEADLK)}
# A folder with none of these is probably not a project, for example a home folder.
PROJECT_MARKERS = (
    ".git",
    ".hg",
    ".svn",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    "package.json",
    "tsconfig.json",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "Gemfile",
    "composer.json",
    "CMakeLists.txt",
    "Makefile",
)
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
        if tree.too_large(path):
            raise CogniError(f"cannot read {path}: it is larger than 1 MB")
        raise CogniError(f"cannot read {path}: no such file")
    if symbol:
        symbol, start, end = _locate(path, source, symbol, param)
    elif end < start:
        raise CogniError(f"{citation}: the range is backwards; write it as {path}:{end}-{start}")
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
    if warnings is not None and (note := _text_note(anchor, citation)):
        warnings.append(note)
    unreadable = path.endswith(PYTHON + TYPESCRIPT) and parse_file(path, source) is None
    if path.endswith(GO) and anchor.tkind != "text" and parse_file(path, source) is None:
        unreadable = True  # the grammar is installed, but it cannot read this file
    if warnings is not None and unreadable:
        warnings.append(
            f"Warning: {cannot_parse(path, source)}. Until it parses, citations into it are "
            "checked as plain text only: a moved function or a changed constant they "
            "rely on will not be noticed."
        )
    return anchor


def _text_note(anchor: Anchor, citation: str) -> str:
    """For Go without its grammar and for JavaScript that could not be parsed, which are only
    searched as text, say what that cannot see."""
    if anchor.path.endswith(GO) and anchor.tkind == "text" and not golang.available():
        return (
            f"Note: {anchor.path} is Go and the Go grammar is not installed ({golang.INSTALL}): "
            f"{citation} is checked as text only. The cited lines and the line before them are "
            "compared, so a changed condition around them, a renamed variable they use, or a "
            "moved function will not be noticed."
        )
    if not anchor.path.lower().endswith(JAVASCRIPT) or not anchor.tkind:
        return ""
    return (
        f"Note: Cogni cannot parse {anchor.path} (a syntax error, or syntax its grammar does "
        f"not know, such as Flow types): {citation} is checked as text only. The cited lines "
        "and the line before them are compared, so a changed condition around them, a renamed "
        "variable they use, or a moved function will not be noticed."
    )


def _refuse_secrets(anchor: Anchor, citation: str) -> None:
    """Cited lines and referenced constants are written to disk and often committed."""
    stored = [*anchor.readable.values(), *(f"{k} {v}" for k, v in anchor.tfacts)]
    kind = find_secret("\n".join([anchor.text, *stored]), anchor.path)
    if kind:
        raise CogniError(f"{citation} would copy what looks like {kind} into .cogni/")


UNSEEN = {"Cc", "Cf", "Cs", "Zl", "Zp"}  # the same set that render.py hides


def _dump(data: object) -> str:
    """JSON that keeps non-ASCII code readable in a diff.

    Characters that cannot be seen or cannot be encoded as UTF-8 (control, invisible
    formatting, direction and separator characters, and lone surrogates) are still
    written as \\u escapes, so a reviewer sees them and a memory with one in it saves.
    """
    out = []
    for char in json.dumps(data, indent=2, ensure_ascii=False):
        if char != "\n" and unicodedata.category(char) in UNSEEN:
            code = ord(char)
            if code > 0xFFFF:  # JSON spells these as a surrogate pair
                code -= 0x10000
                out.append(f"\\u{0xD800 + (code >> 10):04x}\\u{0xDC00 + (code & 0x3FF):04x}")
            else:
                out.append(f"\\u{code:04x}")
        else:
            out.append(char)
    return "".join(out)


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
    def from_dict(cls, data: object) -> Memory:
        """Read a memory from JSON that nobody has vetted.

        Anything wrong raises ValueError with a short reason, never anything else.
        """
        try:
            return cls._from_dict(data)
        except (KeyError, TypeError, AttributeError, RecursionError, OverflowError) as error:
            raise ValueError(f"malformed memory ({type(error).__name__})") from None

    @classmethod
    def _from_dict(cls, data: object) -> Memory:
        if not isinstance(data, dict):
            raise ValueError("a memory must be a JSON object")
        for name in ("id", "text"):
            if name not in data:
                raise ValueError(f"{name} is missing")
        text, created, updated = data["text"], data.get("created", ""), data.get("updated", "")
        history, anchors = data.get("history", []), data.get("anchors", [])
        if not all(isinstance(v, str) for v in (data["id"], text, created, updated)):
            raise ValueError("a field that should be text is not")
        if not isinstance(history, list) or not all(isinstance(h, dict) for h in history):
            raise ValueError("history is not a list of objects")
        if not isinstance(anchors, list) or not all(isinstance(a, dict) for a in anchors):
            raise ValueError("anchors is not a list of objects")
        parsed = [Anchor.from_dict(a) for a in anchors]
        for anchor in parsed:
            if not 1 <= anchor.start <= anchor.end <= MAX_LINE_NUMBER:
                raise ValueError("an anchor has impossible line numbers")
        return cls(data["id"], text, parsed, created, updated, history)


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


def _try_lock(handle) -> None:
    """Take the lock without waiting; raises OSError if someone else holds it."""
    try:
        import fcntl
    except ImportError:  # Windows
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)  # type: ignore[attr-defined]
    else:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(handle) -> None:
    """POSIX drops the lock when the file closes; Windows is told to, to be safe."""
    try:
        import msvcrt
    except ImportError:
        return
    with contextlib.suppress(OSError):
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined]


def _acquire(
    attempt: Callable[[], None],
    wait: float,
    poll: float = LOCK_POLL,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Try `attempt` until it works. Another process holding the lock is waited for,
    for up to `wait` seconds; anything else going wrong is reported at once."""
    deadline = clock() + wait
    while True:
        try:
            return attempt()
        except OSError as error:
            if error.errno not in LOCK_BUSY:
                raise CogniError(f"cannot lock .cogni/: {error.strerror or error}") from None
            if clock() >= deadline:
                raise CogniError(
                    "another Cogni process holds the lock on .cogni/; try again in a moment"
                ) from None
            sleep(poll)


class Store:
    def __init__(self, root: Path | None = None):
        # A root that someone chose is used as given; a guessed one is checked before
        # .cogni/ is created in it.
        self.explicit = bool(root) or bool(os.environ.get("COGNI_ROOT"))
        self.root = Path(root).resolve() if root else find_root()
        if self.explicit and not self.root.is_dir():
            raise CogniError(f"{self.root} is not a folder; check --root or COGNI_ROOT")
        self.folder = self.root / ".cogni" / "memories"

    def tree(self) -> WorkTree:
        return WorkTree(self.root)  # fresh for each call; a tree that is kept re-checks files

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
            except (OSError, ValueError, RecursionError):  # from_dict raises only ValueError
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

    @staticmethod
    def _check_one(anchor: Anchor, tree: WorkTree) -> Verdict:
        """One anchor's verdict. A failure inside the checker (a file the parser cannot
        take, a bug) must not take the other memories down: that anchor is unchecked."""
        try:
            return check(anchor, tree)
        except Exception as error:  # noqa: BLE001 - MemoryError and the like, never a crash
            note = (
                f"{anchor.path} could not be checked ({type(error).__name__}); "
                "the cited code is neither confirmed nor ruled out."
            )
            return Verdict(UNPARSED, anchor.path, None, note=note)

    def verify(self, memory: Memory, tree: WorkTree | None = None) -> Checked:
        tree = tree or self.tree()
        if not memory.anchors:
            return Checked(memory, UNCITED, [])
        verdicts = [self._check_one(anchor, tree) for anchor in memory.anchors]
        worst = max(verdicts, key=lambda v: SEVERITY[v.status])
        return Checked(memory, worst.status, verdicts)

    def verify_all(self) -> list[Checked]:
        tree = self.tree()
        with tree.snapshot():  # one run: each file is read once, however many memories look in it
            return [self.verify(m, tree) for m in self.all()]

    def recall(self, query: str = "", limit: int = 5) -> list[Checked]:
        if limit < 1:
            return []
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
        with tree.snapshot():
            return [self.verify(m, tree) for m in memories[:limit]]

    # -- writing -------------------------------------------------------------

    def _inside_root(self) -> None:
        """A symlinked store would read and write some other project's notes.

        While another thread or process is creating `.cogni/memories` for the first time,
        resolving the folder can briefly give a different answer (on Windows the path comes
        back unresolved when the folder is half created or locked), which is not a link.
        Only a path that stays outside after a few short waits, or that goes through a
        link, is refused.
        """
        links = self.folder.is_symlink() or self.folder.parent.is_symlink()
        for attempt in range(RESOLVE_TRIES):
            if self.folder.resolve().is_relative_to(self.root):
                return
            if links or attempt == RESOLVE_TRIES - 1:
                break
            time.sleep(RESOLVE_WAIT * 2**attempt)
        raise CogniError(f"{self.folder} points outside {self.root}; remove that link")

    def _unsuitable(self) -> str | None:
        """Why Cogni should not start a store in a guessed root, if it should not."""
        if self.root == Path.home().resolve():
            return "your home folder"
        if self.root == Path(self.root.anchor):
            return "the top of the filesystem"
        if not any((self.root / marker).exists() for marker in PROJECT_MARKERS):
            return "a folder with no .git, pyproject.toml, package.json or similar"
        return None

    def _prepare(self) -> None:
        self._inside_root()
        if not self.folder.exists() and not self.explicit and (why := self._unsuitable()):
            raise CogniError(
                f"{self.root} is {why}, so Cogni will not create .cogni/ there. Run it inside "
                "your project, or use this folder anyway with `cogni --root . ...` "
                "(or set COGNI_ROOT)."
            )
        self.folder.mkdir(parents=True, exist_ok=True)
        self._inside_root()  # again: something may have replaced the folder with a link
        ignore = self.folder.parent / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*.tmp\nlock\n", encoding="utf-8")

    @contextlib.contextmanager
    def _locked(self):
        """One writer at a time, for every change to the memories.

        Not reentrant: nothing inside the block may take the lock again.
        """
        self._prepare()
        with open(self.folder.parent / "lock", "a+b") as handle:
            _acquire(lambda: _try_lock(handle), LOCK_WAIT)
            try:
                yield
            finally:
                _unlock(handle)

    def _save(self, memory: Memory) -> None:
        for anchor in memory.anchors:
            _refuse_secrets(anchor, anchor.path)
        body = _dump(memory.to_dict()) + "\n"
        data = body.encode("utf-8")  # exactly what is stored: LF line ends on every system
        if len(data) > MAX_FILE // 2:
            raise CogniError("that memory would be too large to store; cite fewer or shorter lines")
        self._prepare()
        # A file made with the default permissions, so the umask decides who can read it (a
        # mkstemp file is private to its owner). The name is random; O_EXCL never reuses one.
        temp = self.folder / f"{memory.id}.{os.urandom(4).hex()}.tmp"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        try:
            handle = os.open(temp, flags, 0o666)
            with os.fdopen(handle, "wb") as out:  # bytes: no newline translation
                out.write(data)
            os.replace(temp, self.folder / f"{memory.id}.json")
        except BaseException:
            with contextlib.suppress(OSError):
                temp.unlink()  # a failed write must not leave a .tmp behind
            raise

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
        with self._locked():  # so two writers cannot both save the same new fact
            for existing in self.all():  # agents often re-learn the same thing
                same = " ".join(existing.text.lower().split()) == " ".join(text.lower().split())
                if same and list(map(_evidence, existing.anchors)) == list(map(_evidence, anchors)):
                    return existing
            memory_id = secrets.token_hex(4)
            while (self.folder / f"{memory_id}.json").exists():  # never overwrite another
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
        for cited, verdict in zip(memory.anchors, self.verify(memory, tree).verdicts):
            # After a rename the facts are compared under the names the code has now.
            old = renamed_anchor(cited, verdict.renames) if verdict.trusted else cited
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
            # (A file read as text or by key path was found at verdict.lines; searching
            # for the bare text would accept the same line under another key.)
            exact = (find_lines(source, old.text, old.start), verdict.lines)
            for lines in (verdict.lines,) if old.tkind else exact:
                if lines is None:
                    continue
                # The old facts are keyed as the Cogni that wrote them described the code, so
                # compare in that vocabulary; the anchor that is saved uses the current one.
                level = min(old.detector, DETECTOR_LEVEL)
                kept = capture(
                    verdict.path, source, *lines, tree=tree, only=_only(old), level=level
                )
                if not Counter(old.facts) - Counter(kept.facts):
                    anchors.append(
                        kept
                        if level == DETECTOR_LEVEL
                        else capture(verdict.path, source, *lines, tree=tree, only=_only(old))
                    )
                    break
            else:
                raise changed
        return anchors

    def forget(self, memory_id: str) -> None:
        with self._locked():
            self.get(memory_id)
            (self.folder / f"{memory_id}.json").unlink()
