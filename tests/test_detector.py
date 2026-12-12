from cogni.detectors import CHANGED, MISSING, MOVED, VERIFIED, check
from cogni.evidence import Anchor, capture

BEFORE = """
    TIMEOUT = 30

    class Client:
        retries = 3

        def get(self, url, timeout=TIMEOUT, verify=True):
            if not url:
                raise ValueError("url required")
            return send(url, timeout)
    """


def anchor_for(tree, needle, path="client.py"):
    source = tree.read(path)
    line = next(i for i, text in enumerate(source.splitlines(), 1) if needle in text)
    return capture(path, source, line, line, tree=tree)


def verdict(make_tree, needle, before=BEFORE, after=None, after_files=None):
    old = make_tree({"client.py": before})
    new = make_tree(after_files if after_files is not None else {"client.py": after})
    return check(anchor_for(old, needle), new)


def test_untouched_code_is_verified(make_tree):
    assert verdict(make_tree, "retries = 3", after=BEFORE).status == VERIFIED


def test_comments_formatting_and_shifted_lines_do_not_matter(make_tree):
    after = BEFORE.replace("retries = 3", "# a new comment\n        retries   =   3  # why")
    result = verdict(
        make_tree, "retries = 3", after="import os\n" + __import__("textwrap").dedent(after)
    )
    assert result.status == VERIFIED
    assert result.lines != (4, 4)  # the new position is reported


def test_changed_value_is_caught(make_tree):
    result = verdict(make_tree, "retries = 3", after=BEFORE.replace("retries = 3", "retries = 5"))
    assert result.status == CHANGED
    assert [(scope, key.split(" = ")[0]) for scope, key in result.lost] == [("Client", "retries")]


def test_adding_a_type_hint_is_not_a_change(make_tree):
    after = BEFORE.replace("retries = 3", "retries: int = 3").replace(
        "url, timeout=TIMEOUT", "url: str, timeout=TIMEOUT"
    )
    assert verdict(make_tree, "retries = 3", after=after).status == VERIFIED


def test_constant_changed_elsewhere_is_caught(make_tree):
    after = BEFORE.replace("TIMEOUT = 30", "TIMEOUT = 5")
    result = verdict(make_tree, "def get", after=after)
    assert result.status == CHANGED
    assert [(scope, key.split(" = ")[0]) for scope, key in result.lost] == [("", "TIMEOUT")]


def test_imported_constant_changed_is_caught(make_tree):
    client = "from .settings import LIMIT\n\ndef run(n=LIMIT):\n    return n\n"
    old = make_tree({"pkg/client.py": client, "pkg/settings.py": "LIMIT = 10\n"})
    new = make_tree({"pkg/client.py": client, "pkg/settings.py": "LIMIT = 99\n"})
    anchor = anchor_for(old, "def run", "pkg/client.py")
    assert [(path, anchor.describe(key)) for path, key in anchor.deps] == [
        ("pkg/settings.py", "LIMIT = 10")
    ]
    assert check(anchor, old).status == VERIFIED
    assert check(anchor, new).status == CHANGED


def test_code_moved_to_another_file_is_followed(make_tree):
    result = verdict(make_tree, "retries = 3", after_files={"src/net/client.py": BEFORE})
    assert result.status == MOVED
    assert result.path == "src/net/client.py"


def test_ambiguous_move_is_not_guessed(make_tree):
    result = verdict(make_tree, "retries = 3", after_files={"a.py": BEFORE, "b.py": BEFORE})
    assert result.status == MISSING


def test_deleted_function_is_missing(make_tree):
    assert verdict(make_tree, "return send", after="TIMEOUT = 30\n").status == MISSING


def test_deleting_one_of_two_identical_lines_is_caught(make_tree):
    before = "def f(a, b):\n    if a:\n        return None\n    if b:\n        return None\n    return 1\n"
    after = "def f(a, b):\n    if b:\n        return None\n    return 1\n"
    old = make_tree({"client.py": before})
    anchor = capture("client.py", old.read("client.py"), 3, 3)
    assert check(anchor, make_tree({"client.py": after})).status == CHANGED


def test_non_python_files_fall_back_to_text_search(make_tree):
    old = make_tree({"app.toml": "[server]\nport = 8000\n"})
    anchor = capture("app.toml", old.read("app.toml"), 2, 2)
    assert (
        check(anchor, make_tree({"app.toml": "# x\n[server]\nport   = 8000\n"})).status == VERIFIED
    )
    assert check(anchor, make_tree({"app.toml": "[server]\nport = 9000\n"})).status == CHANGED
    assert check(anchor, make_tree({})).status == MISSING


def test_syntax_error_after_edit_is_not_trusted(make_tree):
    assert not verdict(make_tree, "retries = 3", after="class Client(:\n").trusted


def test_anchor_survives_serialisation(make_tree):
    tree = make_tree({"client.py": BEFORE})
    anchor = anchor_for(tree, "def get")
    import json

    assert Anchor.from_dict(json.loads(json.dumps(anchor.to_dict()))) == anchor


def test_unrelated_class_with_the_same_name_is_not_a_move(make_tree):
    before = """
        class Channel:
            _client = None

            def connect(self, host):
                self.db = couch(host)

            def drop(self, queue):
                self.db.delete(queue)
        """
    unrelated = """
        class Channel:
            _client = None

            def subscribe(self, topic):
                return zk(topic)

            def publish(self, topic, body):
                zk(topic).send(body)
        """
    old = make_tree({"couch.py": before})
    anchor = anchor_for(old, "_client = None", "couch.py")
    assert check(anchor, make_tree({"zk.py": unrelated})).status == MISSING
    assert check(anchor, make_tree({"db/couch.py": before})).status == MOVED


def test_identities_are_the_same_on_every_python_version():
    """A memory saved on 3.10 must not look outdated on 3.13."""
    from cogni.evidence import digest, parse

    source = (
        "(a, b) = pair\n"
        "key = lambda: [x for x, y in items]\n"
        "msg = f\"{a!r} and {b:>4} {'q'}\"\n"
        "def f(*args, size: int = 3, **kw):\n"
        "    for i, j in args:\n"
        '        raise ValueError(f"bad {i}")\n'
    )
    found = digest("|".join(f"{u.scope}:{u.key}" for u in parse(source).units))
    assert found == "b0bbe3901c3b3cdd"
