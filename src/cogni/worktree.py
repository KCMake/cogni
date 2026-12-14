"""Read-only view of a repository on disk, with safety limits.

Cited lines are copied into `.cogni/`, which people commit and share. So an
agent must never be able to cite a file outside the repository, or a file that
usually holds secrets.
"""

from __future__ import annotations

import contextlib
import fnmatch
import os
import re
import subprocess
import threading
import time
from collections.abc import Iterator, Sequence
from pathlib import Path

from .evidence import GO, JAVASCRIPT, TYPESCRIPT

MAX_BYTES = 1_000_000
RENAME_HISTORY = 1000  # commits searched for a file that was renamed
MAX_FILES = 20_000  # stop walking if pointed at something enormous
SKIP_DIRS = {
    ".git",
    ".cogni",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "site-packages",
    "build",
    "dist",
    ".tox",
    ".mypy_cache",
}
SECRET_PATTERNS = (
    ".env",
    ".env.*",
    "*.env",
    ".envrc",
    "secrets.toml",
    ".git-credentials",
    ".pgpass",
    "id_ecdsa*",
    "id_dsa*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "id_rsa*",
    "id_ed25519*",
    "*credentials*.json",
    "*secret*.json",
    "*secrets*.y*ml",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "credentials",
    "*.keystore",
    "*.jks",
    "*.tfvars",
    "*.tfstate",
    ".htpasswd",
    "*.p8",
    "*.ppk",
    "*.gpg",
    "*.asc",
    "service-account*.json",
    "google-services.json",
    "kubeconfig",
    ".dockercfg",
    ".s3cfg",
    ".boto",
)

# Well-known token shapes. This catches the obvious cases, not every secret.
SECRET_VALUES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("a private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("an AWS access key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("a Stripe key", re.compile(r"\b[sr]k_live_[0-9A-Za-z]{16,}")),
    ("an npm token", re.compile(r"\bnpm_[A-Za-z0-9]{36}")),
    ("a signed token", re.compile(r"\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}")),
    (  # user:password@host, unless the password is an obvious placeholder
        "a password in a URL",
        re.compile(
            r"\b[a-z][a-z0-9+.-]{0,20}://[^/\s:@'\"]{0,200}:"
            r"(?!(?:pass|password|passwd|secret|changeme|x+|\*+)@)[^/\s@'\"{}$<>%]{4,}@"
        ),
    ),
    ("a GitHub token", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("an API key", re.compile(r"\bsk-[A-Za-z0-9_-]{24,}")),
    ("a Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{20,}")),
    ("a Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    (  # SECRET_KEY = "django-insecure-...", DB_PASSWORD = 'p@ssw0rd!'; needs a digit or symbol
        "a secret assigned to a name",
        re.compile(
            r"(?i)(secret|passw|token|api_?key|private_?key|credential)\w*[\"']?\s*[:=]\s*"
            r"[\"'](?=[^\"'\s]*[\d!@#$%^&*])[^\"'\s]{8,}[\"']"
        ),
    ),
)

# Token shapes inside URLs and headers, which the named-secret rule does not see.
SECRET_VALUES += (
    (
        "a token in a URL",  # https://host/hook?access_token=..., needs a digit or 24+ characters
        re.compile(
            r"(?i)\b[a-z][a-z0-9+.-]{0,20}://[^\s'\"<>]{0,300}?[?&;#]"
            r"(?:access_?token|auth_?token|private_?token|api_?key|token|secret|client_?secret"
            r"|password|passwd|signature|sig|x-amz-signature)="
            r"(?=[^&\s'\"<>]*\d|[A-Za-z0-9._~%+/=-]{24})[A-Za-z0-9._~%+/=-]{8,}"
        ),
    ),
    (
        "an authorization header value",
        re.compile(
            r"(?i)\bauthorization[\"']?\s*[:=]\s*[\"']?(?:bearer|basic|token)[ \t]+"
            r"(?=[A-Za-z0-9._~+/=-]*\d)[A-Za-z0-9._~+/=-]{16,}"
        ),
    ),
    (
        "a bearer token",
        re.compile(r"\bBearer[ \t]+(?=[A-Za-z0-9._~+/-]*\d)[A-Za-z0-9._~+/=-]{20,}"),
    ),
)

# `password: hunter2hunter2` (YAML), `password = hunter2hunter2` (INI, .cfg, .conf),
# `DB_PASSWORD=hunter2hunter2` and `export DB_PASSWORD=...` (.env and shell, Dockerfile ENV):
# a name that says it is secret, then a value without quotes. Only whole lines of this shape
# count, and the value must look made up of more than a word: at least 8 characters with a
# digit or a symbol. Source code is left to the quoted-value rule above, because in code an
# unquoted value is a variable.
UNQUOTED_ASSIGNMENT = re.compile(
    r"^[ \t]*(?:-[ \t]+)?(?:(?:export|set|ENV|ARG)[ \t]+)?[\"']?([\w.-]{1,80})[\"']?"
    r"[ \t]*[:=][ \t]*"
    r"([^\s\"'`#;,<>(){}\[\]$\\|]{8,}?)[ \t]*;?[ \t]*(?:#.*)?$",
    re.MULTILINE,
)
SECRET_NAME = re.compile(
    r"(?i)secret|passw|token(?!iz)|api[_-]?key|private[_-]?key|credential|access[_-]?key"
)
# `token_url`, `secret_name`, `password_file`: the name says what the value is about
NOT_A_SECRET_NAME = re.compile(
    r"(?i)[_.-](url|uri|path|file|name|type|header|ttl|expires?|expiry|endpoint|length|len|count"
    r"|prefix|suffix|env|var|field|id|cmd|command|policy|dir|regex|pattern|key_id|required"
    r"|enabled|min|max|limit|label|hint|placeholder)$"
)
LOOKS_MADE_UP = re.compile(r"[\d!@%^&*+=~]")
PLACEHOLDER = re.compile(
    r"(?i)(your|change|example|dummy|placeholder|sample|redacted|todo|none|null|true|false"
    r"|env\.|process\.|os\.|secrets?\.|config\.|vault|xxx|\*\*\*|\.\.\.)"
)
VERSION_OR_NUMBER = re.compile(r"^[\d._-]+$")
# Whole files of these kinds are read as code: an unquoted value there is a variable.
CODE_SUFFIXES = (".py", ".pyi", ".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs", ".go")

SCAN_LINE = 4000  # longer lines are cut before matching, so a hostile one cannot stall us


def _unquoted_secret(text: str) -> bool:
    for match in UNQUOTED_ASSIGNMENT.finditer(text):
        name, value = match.group(1), match.group(2)
        if not SECRET_NAME.search(name) or NOT_A_SECRET_NAME.search(name):
            continue
        if value[0] in "/.~" or VERSION_OR_NUMBER.match(value) or PLACEHOLDER.match(value):
            continue
        if LOOKS_MADE_UP.search(value):
            return True
    return False


def find_secret(text: str, path: str = "") -> str | None:
    """What kind of secret `text` seems to hold, or None.

    This knows a list of shapes, nothing more: well-known token formats, a password in a URL,
    a token in a URL or an authorization header, and a value assigned to a name that says it is
    secret (quoted anywhere, or unquoted in files that are not source code, which is where
    `password: x`, `password = x` and `export DB_PASSWORD=x` live). A secret without such a
    shape, for example a plain word or a quoted value in a name it does not recognise, is not
    found. `path` is the file the text came from, when there is one.
    """
    text = "\n".join(line[:SCAN_LINE] for line in text.split("\n"))
    found = next((kind for kind, pattern in SECRET_VALUES if pattern.search(text)), None)
    if found:
        return found
    if not path.lower().endswith(CODE_SUFFIXES) and _unquoted_secret(text):
        return "a secret assigned to a name"
    return None


def _suffixes(like: str) -> tuple[str, ...]:
    if like.endswith(GO):
        return GO
    if like.endswith(TYPESCRIPT):
        return TYPESCRIPT
    return JAVASCRIPT if like.endswith(JAVASCRIPT) else (".py",)


class UnsafePath(ValueError):
    pass


def looks_secret(path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    return any(fnmatch.fnmatch(name, pattern) for pattern in SECRET_PATTERNS)


# A file whose timestamp is this close to the moment we read it may be rewritten
# without the timestamp changing (file systems keep time in coarse ticks), so a
# remembered read is only trusted once the file has been quiet for longer than this.
QUIET_NS = 2_000_000_000
CACHE_CHARS = 64_000_000  # most file text one WorkTree keeps; the oldest reads are dropped


class _Read:
    """What we last saw at a path."""

    __slots__ = ("sig", "text", "trusted")

    def __init__(self, sig: tuple | None, text: str | None, trusted: bool):
        self.sig, self.text, self.trusted = sig, text, trusted


class WorkTree:
    """The repository as it is now.

    Reads are remembered, so a check that looks through every file for moved code
    reads each file once. A remembered read is used only while the file still has
    the same size, timestamps and identity on disk, so a tree that lives for a
    long time never returns text that has since changed. Inside `snapshot()` that
    check is skipped as well: the repository is treated as frozen for one run.

    The list of files from `code_files()` is different: it is remembered until the
    next `snapshot()` starts, so a file added in between is not listed before then.
    `Store.recall` and `verify_all` each run inside a snapshot, so they start from a fresh list.
    """

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self._base = str(self.root)
        self._files: dict[tuple[str, ...], list[str]] = {}
        self._reads: dict[str, _Read] = {}
        self._held = 0  # characters of text in `_reads`
        self._frozen = 0
        self._holding: dict[tuple[tuple[str, ...], str], tuple[str, ...]] = {}
        self._moves: dict[str, str] | None = None  # git's renames, read once per snapshot
        self._lock = threading.RLock()

    def relative(self, path: str) -> str:
        """Normalise a user-supplied path to a repository-relative one."""
        full = (self.root / path).resolve()
        if not full.is_relative_to(self.root):
            raise UnsafePath(f"{path} is outside the repository")
        rel = full.relative_to(self.root).as_posix()
        if looks_secret(rel) or looks_secret(path):
            raise UnsafePath(f"{path} looks like it holds secrets, so it cannot be cited")
        if {".git", ".cogni"} & set(rel.lower().split("/")):  # macOS ignores case
            raise UnsafePath(f"{path} is internal and cannot be cited")
        return rel

    @contextlib.contextmanager
    def snapshot(self) -> Iterator[WorkTree]:
        """Treat the files as frozen while one check runs.

        Each file is read from disk at most once inside the block, and files that
        change meanwhile are not noticed. Reads made before the block are not
        reused, so a snapshot always starts from what is on disk now.
        """
        with self._lock:
            if not self._frozen:
                self._reads.clear()
                self._files.clear()
                self._moves = None
                self._held = 0
            self._frozen += 1
        try:
            yield self
        finally:
            with self._lock:
                self._frozen -= 1
                if not self._frozen:
                    self._holding.clear()

    def read(self, path: str) -> str | None:
        with self._lock:
            known = self._reads.get(path)
            if known is not None and self._frozen:
                return known.text
        try:
            info = self._stat(path)
        except (OSError, ValueError):  # missing, a link loop, or a name no file can have
            return self._remember(path, None, None, False)
        sig = (info.st_mtime_ns, info.st_size, info.st_ino, info.st_dev, info.st_ctime_ns)
        if known is not None and known.trusted and known.sig == sig:
            return known.text
        started = time.time_ns()
        text = self._load(path)
        if known is not None and known.sig == sig and known.text == text:
            text = known.text  # the same object, so caches keyed on the text still hit
        return self._remember(path, sig, text, started - info.st_mtime_ns > QUIET_NS)

    def _stat(self, path: str) -> os.stat_result:
        return os.stat(os.path.join(self._base, path))

    def _remember(self, path: str, sig: tuple | None, text: str | None, quiet: bool) -> str | None:
        with self._lock:
            old = self._reads.pop(path, None)
            if old is not None:
                self._held -= len(old.text or "")
            if text is None and sig is None and not self._frozen:
                return None  # a missing file costs one stat; it is remembered only in a snapshot
            self._reads[path] = _Read(sig, text, quiet and sig is not None)
            self._held += len(text or "")
            while self._held > CACHE_CHARS and len(self._reads) > 1:
                oldest = self._reads.pop(next(iter(self._reads)))
                self._held -= len(oldest.text or "")
        return text

    def _load(self, path: str) -> str | None:
        try:
            full = self.root / self.relative(path)
            if not full.is_file() or full.stat().st_size > MAX_BYTES:
                return None
            data = full.read_bytes()
        except (UnsafePath, OSError, RuntimeError, ValueError):  # RuntimeError: link loop
            return None
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:  # keep every byte distinct, so edits still show
            return data.decode("latin-1")

    def holding(self, like: str, names: Sequence[str]) -> list[tuple[str, str]]:
        """(path, text) of each readable code file, in the language of `like`, whose
        text contains every one of `names`, in the order of `code_files`.

        The same answer as reading every file and testing `name in text`; inside a
        snapshot each name is searched for only once."""
        suffixes = _suffixes(like)
        pool = self.code_files(like)
        for name in names:
            memo = (suffixes, name)
            with self._lock:
                paths = self._holding.get(memo) if self._frozen else None
            if paths is None and self._frozen:
                paths = tuple(p for p in self.code_files(like) if name in (self.read(p) or ""))
                with self._lock:
                    self._holding[memo] = paths
            if paths is None:  # no snapshot: only the files that are still candidates
                pool = [p for p in pool if name in (self.read(p) or "")]
            else:
                allowed = set(paths)
                pool = [p for p in pool if p in allowed]
        texts = ((p, self.read(p)) for p in pool)
        return [(p, t) for p, t in texts if t is not None]

    def renamed_files(self, path: str) -> list[str]:
        """Where git says `path` went, when it was renamed or moved and the new file exists.

        Looks at uncommitted changes and at the last RENAME_HISTORY commits. Empty when this is
        not a git repository, git is missing or slow, or the file was not renamed."""
        with self._lock:
            if self._moves is None:
                self._moves = self._git_renames()
            moves = self._moves
        seen, here = {path}, path
        while here in moves and moves[here] not in seen:
            here = moves[here]
            seen.add(here)
        if here == path or self.read(here) is None:
            return []
        return [here]

    def _git_renames(self) -> dict[str, str]:
        base = ["git", "-c", "core.fsmonitor=false", "-C", str(self.root)]
        moves: dict[str, str] = {}
        runs = (  # (arguments, newest first?)
            (["diff", "-M", "--name-status", "HEAD", "--"], True),
            (
                [
                    "log",
                    "-M",
                    "--diff-filter=R",
                    "--name-status",
                    "--format=",
                    f"-n{RENAME_HISTORY}",
                ],
                True,
            ),
        )
        for args, _ in runs:
            try:
                out = subprocess.run(
                    [*base, "-c", "core.quotepath=false", *args],
                    check=True,
                    capture_output=True,
                    timeout=20,
                    stdin=subprocess.DEVNULL,
                ).stdout.decode("utf-8", "replace")
            except (OSError, subprocess.SubprocessError):
                continue
            for line in out.splitlines():
                parts = line.split("\t")
                if len(parts) == 3 and parts[0].startswith("R"):
                    try:  # a name that cannot be cited (outside the repository, a secret)
                        moves.setdefault(self.relative(parts[1]), self.relative(parts[2]))
                    except UnsafePath:
                        continue
        return moves

    def too_large(self, path: str) -> bool:
        try:
            full = self.root / self.relative(path)
            return full.is_file() and full.stat().st_size > MAX_BYTES
        except (UnsafePath, OSError, RuntimeError, ValueError):
            return False

    def code_files(self, like: str) -> list[str]:
        suffixes = _suffixes(like)
        if suffixes not in self._files:
            self._files[suffixes] = self._list(suffixes)
        return self._files[suffixes]

    def _list(self, suffixes: tuple[str, ...]) -> list[str]:
        try:  # respects .gitignore when this is a git repository
            out = subprocess.run(
                [
                    "git",
                    "-c",
                    "core.fsmonitor=false",  # a repository must not choose what we run
                    "-C",
                    str(self.root),
                    "ls-files",
                    "-z",
                    "--cached",
                    "--others",
                    "--exclude-standard",
                    "--",
                    *(f"*{suffix}" for suffix in suffixes),
                ],
                check=True,
                capture_output=True,
                timeout=30,
                stdin=subprocess.DEVNULL,
            ).stdout.decode("utf-8", "replace")
            return sorted(p for p in out.split("\0") if p and not SKIP_DIRS & set(p.split("/")))
        except (OSError, subprocess.SubprocessError):
            found: list[str] = []
            seen = 0  # files and folders looked at: a deep or a wide tree both stop here
            for folder, dirs, files in os.walk(self.root):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                files = sorted(files)[: max(0, MAX_FILES - seen)]
                seen += len(files) + len(dirs)
                found += [
                    Path(folder, f).relative_to(self.root).as_posix()
                    for f in files
                    if f.endswith(suffixes)
                ]
                if seen >= MAX_FILES:
                    break
            return sorted(found)
