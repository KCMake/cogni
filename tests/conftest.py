import sys
import textwrap
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

# Fixtures are written byte for byte as the test source spells them: UTF-8, and "\n" stays "\n".
# Without this, Path.write_text uses the locale encoding (cp1252 on Windows, which cannot encode
# a right-to-left override) and turns every "\n" into "\r\n", so a test that wrote "X = 1\n" and
# compared it with what Cogni read would see a different file. A test that wants CRLF writes
# "\r\n" itself, and one that needs a particular encoding still passes it.
_write_text = Path.write_text
_read_text = Path.read_text


def _write_text_utf8(self, data, encoding=None, errors=None, newline=None):
    return _write_text(self, data, encoding or "utf-8", errors, "" if newline is None else newline)


def _read_text_utf8(self, encoding=None, errors=None):
    return _read_text(self, encoding or "utf-8", errors)


Path.write_text = _write_text_utf8  # type: ignore[method-assign]
Path.read_text = _read_text_utf8  # type: ignore[method-assign]


class DictTree:
    def __init__(self, files):
        self.files = {p: textwrap.dedent(s).lstrip("\n") for p, s in files.items()}

    def read(self, path):
        return self.files.get(path)

    def code_files(self, like):
        if like.endswith(".py"):
            suffix = ".py"
        elif like.endswith((".js", ".jsx", ".mjs", ".cjs")):
            suffix = (".js", ".jsx", ".mjs", ".cjs")
        else:
            suffix = (".ts", ".tsx")
        return sorted(p for p in self.files if p.endswith(suffix))


@pytest.fixture
def make_tree():
    return DictTree
