"""Round 4 review finding S5: the secret scanner needed a quoted value, so unquoted
`password: x` (YAML), `password = x` (INI), `export DB_PASSWORD=x` (shell) and tokens in
URLs were saved into .cogni/memories in plain text.

Both directions are tested: the shapes that must be refused, and ordinary configuration and
prose that must not be (the scanner knows shapes; it is not a promise to find every secret).
"""

import json

import pytest

from cogni.store import CogniError, Store
from cogni.worktree import find_secret


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    return tmp_path


FILES = {
    "config/app.yml": "app:\n  name: demo\n  password: hunter2hunter2\n  port: 8080\n",
    "config/app.yaml": "db:\n  - password: hunter2hunter2 # prod\n",
    "app.ini": "[db]\nhost = localhost\npassword = hunter2hunter2\n",
    "prod.cfg": "[main]\ndb_password=hunter2hunter2\n",
    "deploy.sh": "#!/bin/sh\nexport DB_PASSWORD=hunter2hunter2\n",
    "Dockerfile": "FROM alpine\nENV API_TOKEN=abc123def456ghi789\n",
    "settings.conf": "secret_key: 8f3k2j4h5g6l7m\n",
    "notes.txt": "client_secret = Zq9!kd82Lp0x\n",
    "hooks.md": "call https://ci.example.com/hook?access_token=0123456789abcdef now\n",
    "curl.sh": 'curl -H "Authorization: Bearer abc123def456ghi789jkl" https://x.test\n',
    "headers.yml": "headers:\n  Authorization: Bearer abc123def456ghi789jkl\n",
}


@pytest.mark.parametrize("name", sorted(FILES))
def test_common_config_shapes_are_refused_when_cited(repo, name):
    target = repo / name
    target.parent.mkdir(exist_ok=True)
    target.write_text(FILES[name])
    count = len(FILES[name].splitlines())
    with pytest.raises(CogniError, match="looks like"):
        Store(repo).remember("config", [f"{name}:1-{count}"])
    assert not list((repo / ".cogni" / "memories").glob("*.json"))  # nothing was saved


def test_nothing_with_the_password_reaches_the_store(repo):
    (repo / "app.yml").write_text(FILES["config/app.yml"].replace("app:\n", "app:\n", 1))
    with pytest.raises(CogniError):
        Store(repo).remember("password is set", ["app.yml:1-4"])
    for path in (repo / ".cogni").rglob("*.json"):
        assert "hunter2" not in path.read_text()


@pytest.mark.parametrize(
    "text",
    [
        "password: hunter2hunter2",
        "  password = hunter2hunter2",
        "export DB_PASSWORD=hunter2hunter2",
        "- password: hunter2hunter2",
        "ENV API_TOKEN=abc123def456ghi789",
        "https://api.test/v1/items?token=abc123def456",
        "https://api.test/v1/items?x=1&client_secret=abc123def456",
        "wget 'https://api.test/f?sig=0123456789abcdef'",
    ],
)
def test_find_secret_sees_these_shapes_in_notes_too(text):
    assert find_secret(text)
    with pytest.raises(CogniError):
        Store._clean(f"remember that {text}\n{text}")


@pytest.mark.parametrize(
    "text",
    [
        "password: ${DB_PASSWORD}",
        "password: $DB_PASSWORD",
        "password: <your password here>",
        "password: changeme-please1",
        "password: your_password_here",
        "password: ********",
        "password: required",
        "password: hunter2",  # shorter than 8 characters: a word, not a made-up value
        "password = os.environ['DB_PASSWORD']",
        "password = get_password(user)",
        "PASSWORD_FILE=/run/secrets/db_password",
        "token_url: https://example.com/oauth/token",
        "max_tokens: 4096",
        "token_expires_in = 3600000",
        "secret_name: prod-db-credentials",
        "api_key_id: 0123456789ab",
        "SECRET_KEY=${SECRET_KEY:-dev}",
        "access_token: ${{ secrets.GITHUB_TOKEN }}",
        "password: correct horse battery staple",
        "tokenizer: sentencepiece2",
        "version: 1.2.3.4.5.6",
        "The password: must be rotated every 90 days",
        "see https://example.com/docs?token=<TOKEN>",
        "https://example.com/page?page=2&sort=name",
        "Authorization: Bearer <token>",
        "send a Bearer token in the header",
        "uses password-based auth, see docs",
    ],
)
def test_ordinary_configuration_and_prose_are_not_mistaken_for_secrets(text):
    assert find_secret(text) is None


def test_in_source_code_an_unquoted_value_is_a_variable():
    code = "password = hunter2hunter2\nDB_PASSWORD=hunter2hunter2\n"
    assert find_secret(code, "app/settings.py") is None
    assert find_secret(code, "app/settings.go") is None
    assert find_secret(code, "app/settings.ts") is None
    assert find_secret(code, "app/settings.yml")  # but the same lines in a config file


def test_quoted_values_in_source_code_are_still_refused():
    assert find_secret('DB_PASSWORD = "p@ssw0rd!"', "a.py")
    assert find_secret("api_key: 'abcd1234efgh5678'", "a.py")


def test_hooks_do_not_quote_such_a_value_into_the_model_context(repo):
    from cogni import hooks

    assert hooks.find_secret("password: hunter2hunter2", "app.yml")


def test_the_json_report_of_a_clean_config_is_unaffected(repo):
    (repo / "app.yml").write_text("name: demo\nport: 8080\nmax_tokens: 4096\n")
    memory = Store(repo).remember("limits", ["app.yml:1-3"])
    stored = (repo / ".cogni" / "memories" / f"{memory.id}.json").read_text()
    assert json.loads(stored)["text"] == "limits"
