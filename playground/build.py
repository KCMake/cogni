#!/usr/bin/env python3
"""Build docs/playground.html from the template and the real detector source."""

import json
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
        .replace("__VERSION__", PYODIDE_VERSION)
    )
    (ROOT / "docs" / "playground.html").write_text(page)


if __name__ == "__main__":
    main()
