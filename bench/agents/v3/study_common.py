"""Shared pieces of the briefing study (v3): answer normalisation, hashing, file formats.

Nothing here runs a model. Everything is deterministic.

Three families of fact, each with one short canonical answer:

  default   the default value of one parameter of a function (a plain literal)
  constant  the value of a module-level constant (a plain literal)
  params    the set of parameter names of a function

Normalisation (used for the gold answer AND for what an agent writes, so both sides
go through the same function):

Scalars (`default`, `constant`)
  1. Surrounding whitespace and backticks are removed; one trailing full stop is removed.
  2. The text is read as a Python literal when it is one. Quotes then do not matter:
     `'utf-8'`, `"utf-8"` and unquoted `utf-8` are the same answer.
  3. None / True / False in any letter case (`none`, `TRUE`) are the Python values.
     `null`, `nil`, `yes` are NOT accepted (they are read as those words).
  4. Numbers compare by value: `1_000`, `0x3E8`, `1e3` and `1000.0` are all `1000`;
     `0.5` and `.5` are the same. A bool is not a number: `True` is not `1`.
  5. A string answer is its content; a quoted number (`'30'`) equals the number 30.
  6. Anything that is not a plain scalar (a tuple, a list, `timeout=30`, a sentence) is
     not a valid answer ("no_answer"). Facts whose answer is an empty string, or a string
     that would read differently without quotes (`'1.0'`, `'true'`), are not used.

Names (`params`)
  1. Backticks and one pair of outer brackets, parentheses or braces are removed.
  2. Split on commas, semicolons, whitespace; order and repeats do not matter.
  3. Quotes, backticks and leading stars of a name are removed (`*args` is `args`).
  4. `self`, `cls`, a bare `*` and `/` are ignored.
  5. Every remaining token must be a Python identifier that is not a keyword, otherwise
     the answer is not valid ("no_answer"). So `a: int` and `b=5` are not valid.
  6. An empty set is not valid.
"""

from __future__ import annotations

import ast
import hashlib
import json
import keyword
import math
import re
import warnings
from pathlib import Path

VERSION = 3
FAMILIES = ("default", "constant", "params")
SCALAR_FAMILIES = ("default", "constant")
ARMS = ("none", "plain", "verify", "filehash", "cogni", "oracle")
QUESTIONS_PER_SESSION = 6
UNSURE = "UNSURE"
KEYWORD_VALUES = {"true": "True", "false": "False", "none": "None"}
MAX_STRING = 40
MAX_NAMES = 10

# ------------------------------------------------------------- scalars ---


def eligible_scalar(value: object) -> bool:
    """Is this value a short, unambiguous scalar that has one canonical written form?"""
    kind = type(value)
    if value is None or kind is bool:
        return True
    if kind is int:
        return isinstance(value, int) and len(str(abs(value))) <= 12
    if kind is float:
        return isinstance(value, float) and math.isfinite(value) and len(repr(value)) <= 12
    if kind is str:
        assert isinstance(value, str)
        if len(value) > MAX_STRING or not value.isascii() or not value.isprintable():
            return False
        if any(c in value for c in "\\'\"`") or value != value.strip():
            return False
        if value == "":
            return False  # an empty string is written many ways ("", '', "empty")
        if value.lower() in ("null", "nil", "nan", "inf", "infinity"):
            return False  # a person may read these as None or as a number
        # Written without quotes, the text must not mean something else (`1.0`, `0x10`,
        # `true`): such a string would make the right answer depend on quoting.
        return normalise_scalar(value) in (None, value)
    return False


def canon_value(value: object) -> str:
    """The canonical text of an eligible scalar."""
    if value is None:
        return "None"
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value == int(value) and abs(value) < 1e15:
            return str(int(value))
        return repr(value)
    assert isinstance(value, str)
    return value


def _unwrap(text: str) -> str:
    text = text.strip()
    while len(text) >= 2 and text[0] == "`" and text[-1] == "`":
        text = text[1:-1].strip()
    text = text.strip("`").strip()
    if len(text) > 1 and text.endswith(".") and not text.endswith(".."):
        text = text[:-1].rstrip()
    return text


def normalise_scalar(text: str) -> str | None:
    """Canonical text of a scalar answer, or None if the text is not a valid answer."""
    text = _unwrap(text)
    if not text:
        return None
    value: object
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            value = ast.literal_eval(text)
    except (ValueError, SyntaxError, MemoryError, RecursionError, TypeError):
        if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
            return text[1:-1]  # quoted, but not a clean literal (for example a stray quote)
        raw = text.strip("'\"").strip()
        if raw.lower() in KEYWORD_VALUES:
            return KEYWORD_VALUES[raw.lower()]
        if not raw or re.search(r"[\s=]", raw):
            return None  # a sentence or `timeout=30`: not a value
        return raw
    if value is None or type(value) in (bool, int, float, str):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return canon_value(value)
    return None


# --------------------------------------------------------------- names ---

_OUTER = {"[": "]", "(": ")", "{": "}"}


def normalise_names(text: str) -> str | None:
    """Canonical text (sorted, comma separated) of a set of parameter names, or None."""
    text = _unwrap(text)
    if len(text) >= 2 and text[0] in _OUTER and text[-1] == _OUTER[text[0]]:
        text = text[1:-1]
    names = set()
    for token in re.split(r"[,;\s]+", text):
        token = token.strip("`'\" ").lstrip("*")
        if token in ("", "/", "*", "self", "cls"):
            continue
        if not token.isidentifier() or keyword.iskeyword(token):
            return None
        names.add(token)
    return ",".join(sorted(names)) if names else None


def normalise(family: str, text: str) -> str | None:
    if family == "params":
        return normalise_names(text)
    if family in SCALAR_FAMILIES:
        return normalise_scalar(text)
    raise ValueError(f"unknown family {family!r}")


def canon_names(names: list[str]) -> str:
    return ",".join(sorted(set(names)))


# ------------------------------------------------------------- hashing ---


def make_salt(seed: int, qid: str) -> str:
    return hashlib.sha256(f"cogni-v3-salt:{seed}:{qid}".encode()).hexdigest()[:16]


def gold_hash(salt: str, canonical: str) -> str:
    return hashlib.sha256(f"{salt}:{canonical}".encode()).hexdigest()


# ------------------------------------------------------------- answers ---

ANSWER_LINE = re.compile(
    r"^[ \t>*_#-]*ANSWER[ \t]+(\d+)[ \t]*[:\uff1a]\*{0,2}[ \t]*(.*?)[ \t]*$", re.M
)


def parse_answers(final_text: str) -> dict[int, str]:
    """`ANSWER n: ...` lines (upper case ANSWER, at the start of a line). The last line for
    a number wins. Nothing else in the text is read."""
    found: dict[int, str] = {}
    for number, raw in ANSWER_LINE.findall(final_text or ""):
        found[int(number)] = raw
    return found


def is_unsure(raw: str) -> bool:
    return raw.strip().strip("`").strip().rstrip(".").strip().upper() == UNSURE


def check_answer(family: str, raw: str, salt: str, gold_sha256: str) -> str:
    """One of correct, wrong, unsure, no_answer."""
    if is_unsure(raw):
        return "unsure"
    canonical = normalise(family, raw)
    if canonical is None:
        return "no_answer"
    return "correct" if gold_hash(salt, canonical) == gold_sha256 else "wrong"


# ------------------------------------------------------------------ io ---


def dump_json(data: object, path: Path) -> None:
    """Deterministic JSON (sorted keys, fixed indent, trailing newline)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, indent=1, sort_keys=True, ensure_ascii=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def load_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_tasks(path: Path) -> dict:
    data = load_json(path)
    if data.get("version") != VERSION:
        raise ValueError(f"{path}: expected version {VERSION}, got {data.get('version')!r}")
    return data
