import sys
import textwrap
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


class DictTree:
    def __init__(self, files):
        self.files = {p: textwrap.dedent(s).lstrip("\n") for p, s in files.items()}

    def read(self, path):
        return self.files.get(path)

    def code_files(self, like):
        suffix = ".py" if like.endswith(".py") else (".ts", ".tsx")
        return sorted(p for p in self.files if p.endswith(suffix))


@pytest.fixture
def make_tree():
    return DictTree
