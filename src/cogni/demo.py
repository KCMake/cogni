"""`cogni demo`: a ten-second tour in a throwaway folder."""

from __future__ import annotations

import tempfile
from pathlib import Path

from . import render
from .store import Store

BEFORE = """DEFAULT_TIMEOUT = 30


class Client:
    retries = 3

    def get(self, url, timeout=DEFAULT_TIMEOUT):
        return send(url, timeout)
"""

# Someone reformats, adds comments and type hints, and changes one constant.
AFTER = '''"""HTTP client."""

DEFAULT_TIMEOUT = 5  # was far too generous


class Client:
    # How often to try again.
    retries: int = 3

    def get(self, url: str, timeout=DEFAULT_TIMEOUT):
        """Fetch a URL."""
        return send(url, timeout)
'''


def run() -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "client.py").write_text(BEFORE)
        store = Store(root)
        print("1. An agent reads client.py and saves two facts, citing the code.\n")
        store.remember("Client retries 3 times", ["client.py::Client.retries"])
        store.remember("Client.get times out after 30 seconds", ["client.py::Client.get(timeout)"])
        show(store)
        print("2. The file is edited: comments, type hints, a docstring, lines move,")
        print("   and DEFAULT_TIMEOUT changes. The `timeout=DEFAULT_TIMEOUT` default is")
        print("   itself unchanged, yet one of the two memories is now false.\n")
        (root / "client.py").write_text(AFTER)
        show(store)
        print("Cogni kept the true memory and caught the false one, without any AI call.")


def show(store: Store) -> None:
    tree = store.tree()
    for item in (store.verify(m, tree) for m in store.all()):
        print(render.checked(item, tree), end="\n\n")
