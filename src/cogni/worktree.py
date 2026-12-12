"""Read-only view of a repository on disk, with safety limits.

Cited lines are copied into `.cogni/`, which people commit and share. So an
agent must never be able to cite a file outside the repository, or a file that
usually holds secrets.
"""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from pathlib import Path

from .evidence import TYPESCRIPT

MAX_BYTES = 1_000_000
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
SECRET_VALUES = (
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

SCAN_LINE = 4000  # longer lines are cut before matching, so a hostile one cannot stall us


def find_secret(text: str) -> str | None:
    text = "\n".join(line[:SCAN_LINE] for line in text.split("\n"))
    return next((kind for kind, pattern in SECRET_VALUES if pattern.search(text)), None)


class UnsafePath(ValueError):
    pass


def looks_secret(path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    return any(fnmatch.fnmatch(name, pattern) for pattern in SECRET_PATTERNS)


class WorkTree:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self._files: dict[tuple[str, ...], list[str]] = {}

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

    def read(self, path: str) -> str | None:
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

    def too_large(self, path: str) -> bool:
        try:
            return (self.root / self.relative(path)).stat().st_size > MAX_BYTES
        except (UnsafePath, OSError, RuntimeError, ValueError):
            return False

    def code_files(self, like: str) -> list[str]:
        suffixes = TYPESCRIPT if like.endswith(TYPESCRIPT) else (".py",)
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
