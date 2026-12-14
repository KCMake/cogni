#!/usr/bin/env python3
"""Build docs/playground.html from the template and the real detector source."""

import gzip
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYODIDE_VERSION = "314.0.8"

BASE = """TIMEOUT = 30


class Client:
    retries = 3

    def get(self, url, timeout=TIMEOUT):
        if not url:
            raise ValueError("url required")
        return send(url, timeout)
"""


GUARDED = """def delete_user(actor, user):
    if not actor.is_admin:
        raise PermissionError("admins only")
    db.delete(user.id)
"""


def preset(title, note, cite, after, before=BASE):
    return {"title": title, "note": note, "cite": cite, "before": before, "after": after}


PRESETS = [
    preset(
        "Constant changed elsewhere",
        "get() times out after 30 seconds",
        "7",
        BASE.replace("TIMEOUT = 30", "TIMEOUT = 5"),
    ),
    preset(
        "Just comments and type hints",
        "Client retries 3 times",
        "5",
        "# HTTP client\n" + BASE.replace("retries = 3", "retries: int = 3  # per request"),
    ),
    preset(
        "Condition changed",
        "get() raises ValueError when url is empty",
        "9",
        BASE.replace("if not url:", "if url is None:"),
    ),
    preset(
        "Unrelated edit in the same class",
        "Client retries 3 times",
        "5",
        BASE.replace("return send(url, timeout)", "return send(url, timeout, verify=True)"),
    ),
    preset(
        "The value itself changed",
        "Client retries 3 times",
        "5",
        BASE.replace("retries = 3", "retries = 10"),
    ),
    preset(
        "Admin check removed",
        "Only admins can delete a user",
        "4",
        "def delete_user(actor, user):\n    db.delete(user.id)\n",
        before=GUARDED,
    ),
]


# --- Real-history replay -------------------------------------------------------------------
# Rows come from the pre-registered Set 4 run (bench/results/set4-*.rows.jsonl.gz). Each row is
# one note (a citation at a base commit) checked HORIZON commits later. The page shows a seeded
# random sample of 300 per repository and horizon, and pooled figures over every row.
REPLAY_SEED = 20261214
REPLAY_SAMPLE = 300
HORIZONS = (25, 100, 400)
LANGUAGES = {"py": "Python", "ts": "TypeScript", "js": "JavaScript", "go": "Go"}
METHODS = ("file-hash", "line-search", "symbol-hash", "cogni")


def encode(row):
    flag = row["flag"]
    value = 0 if row["true"] else 1
    for bit, name in enumerate(METHODS, start=1):
        value |= (1 if flag[name] else 0) << bit
    return chr(48 + value)


def replay_data():
    grid, repos, pooled = {}, [], {}
    for code, language in LANGUAGES.items():
        rows = {}
        path = ROOT / "bench" / "results" / f"set4-{code}.rows.jsonl.gz"
        with gzip.open(path, "rt") as handle:
            for line in handle:
                row = json.loads(line)
                if row["style"] == "exact":
                    rows.setdefault((row["repo"], row["horizon"]), []).append(row)
        for repo in sorted({key[0] for key in rows}, key=str.lower):
            repos.append({"id": repo, "name": repo.replace("__", "/"), "language": language})
            for horizon in HORIZONS:
                chosen = rows.get((repo, horizon), [])
                rng = random.Random(f"{REPLAY_SEED}:{repo}:{horizon}")
                sample = rng.sample(chosen, min(REPLAY_SAMPLE, len(chosen)))
                grid.setdefault(repo, {})[str(horizon)] = "".join(encode(r) for r in sample)
                blank = {"n": 0, "stale": 0, **{m: [0, 0] for m in METHODS}}
                total = pooled.setdefault(str(horizon), blank)
                for row in chosen:
                    total["n"] += 1
                    total["stale"] += not row["true"]
                    for name in METHODS:
                        if row["flag"][name]:
                            total[name][1 if row["true"] else 0] += 1
    return {"repos": repos, "grid": grid, "pooled": pooled, "horizons": list(HORIZONS)}


def script_json(value):
    return json.dumps(value).replace("</", "<\\/")


def main():
    sources = {
        n: (ROOT / "src" / "cogni" / n).read_text()
        for n in ("cache.py", "evidence.py", "renames.py", "detectors.py")
    }
    page = (ROOT / "playground" / "template.html").read_text()
    page = (
        page.replace("__SOURCES__", script_json(sources))
        .replace("__PRESETS__", script_json(PRESETS))
        .replace("__REPLAY__", script_json(replay_data()))
        .replace("__VERSION__", PYODIDE_VERSION)
    )
    (ROOT / "docs" / "playground.html").write_text(page)


if __name__ == "__main__":
    main()
