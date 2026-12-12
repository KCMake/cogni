import time

import pytest

from cogni.store import CogniError, Store
from cogni.worktree import find_secret


def make(tmp_path, name, body):
    (tmp_path / ".git").mkdir(exist_ok=True)
    (tmp_path / name).write_text(body)
    return Store(tmp_path)


@pytest.mark.parametrize(
    "line",
    [
        'SECRET_KEY = "django-insecure-8f3k2j4h5g"',
        'DB_PASSWORD="p@ssw0rd!"',
        "api_key: 'abcd1234efgh5678'",
    ],
)
def test_named_secrets_are_refused(tmp_path, line):
    store = make(tmp_path, "settings.py", line + "\n")
    with pytest.raises(CogniError):
        store.remember("settings", ["settings.py:1"])


def test_ordinary_constants_are_not_mistaken_for_secrets(tmp_path):
    store = make(
        tmp_path, "a.py", 'TOKEN_URL = "https://example.com/oauth/token"\nMAX_TOKENS = 4096\n'
    )
    assert store.remember("limits", ["a.py:2"]).id


def test_hostile_long_line_does_not_stall_the_scanner():
    start = time.time()
    find_secret("x = '" + "a." * 100_000 + "'")
    assert time.time() - start < 2


def test_very_long_cited_line_is_refused(tmp_path):
    store = make(tmp_path, "a.py", "x = [" + ",".join(["1"] * 3000) + "]\n")
    with pytest.raises(CogniError):
        store.remember("big", ["a.py:1"])


def test_new_ids_never_overwrite(tmp_path, monkeypatch):
    store = make(tmp_path, "a.py", "x = 1\ny = 2\n")
    first = store.remember("one", ["a.py:1"])
    ids = iter([first.id, "deadbeef"])
    monkeypatch.setattr("cogni.store.secrets.token_hex", lambda n: next(ids))
    second = store.remember("two", ["a.py:2"])
    assert second.id == "deadbeef"
    assert store.get(first.id).text == "one"
