"""Following renamed code: a cited symbol that has another name but the same shape.

Each followed case has controls that must NOT be followed: a different body, several equal
candidates, a candidate that was already there, a changed cited fact.
"""

import json
import subprocess

import pytest
from coverage_support import Files, cite, judge

from cogni.detectors import CHANGED, MISSING, MOVED, VERIFIED, check
from cogni.evidence import Anchor
from cogni.renames import renamed_anchor
from cogni.store import Store

CLIENT = """
class Client:
    scheme = 'https'
    retries = 3

    def get(self, url, timeout=30):
        if not url:
            raise ValueError("url required")
        data = send(url, timeout)
        log(data)
        return data

    def close(self):
        self.sock.close()
        self.sock = None
        return True
"""

FUNC = """
def fetch_all(urls, timeout=30, retries=3):
    if not urls:
        raise ValueError("urls required")
    results = []
    for url in urls:
        results.append(send(url, timeout))
    log(results)
    return results
"""


def renamed(source, old, new):
    return source.replace(old, new)


class Git(Files):
    """Files that also know which file git moved."""

    def __init__(self, files, moves):
        super().__init__(files)
        self.moves = moves

    def renamed_files(self, path):
        return [self.moves[path]] if path in self.moves else []


# --- Python: functions -------------------------------------------------------------------------


def test_a_pure_rename_is_followed_and_shows_the_new_name():
    before, after = {"a.py": FUNC}, {"a.py": renamed(FUNC, "fetch_all", "fetch_many")}
    for needle in ("timeout=30", "raise ValueError", "return results", "def fetch_all"):
        got = judge(before, after, "a.py", needle)
        assert got.status == MOVED, needle
        assert got.trusted and got.path == "a.py"
        assert got.renames == (("scope", "fetch_all", "fetch_many"),)
        assert got.how == "rename"


def test_the_line_reported_is_where_the_renamed_code_is():
    shifted = "# one\n# two\n" + FUNC.lstrip("\n")
    got = judge(
        {"a.py": FUNC}, {"a.py": renamed(shifted, "fetch_all", "fetch_many")}, "a.py", "timeout=30"
    )
    assert got.status == MOVED and got.lines == (3, 3)


def test_the_control_without_rename_following_is_outdated_as_before():
    before, after = {"a.py": FUNC}, {"a.py": renamed(FUNC, "fetch_all", "fetch_many")}
    got = judge(before, after, "a.py", "timeout=30", follow_renames=False)
    assert got.status == MISSING and not got.renames


def test_rename_and_a_new_parameter_is_followed_when_the_cited_fact_is_in_the_body():
    after = renamed(FUNC, "fetch_all", "fetch_many").replace(
        "retries=3):", "retries=3, proxy=None):"
    )
    got = judge({"a.py": FUNC}, {"a.py": after}, "a.py", "raise ValueError")
    assert got.status == MOVED and got.renames[0][2] == "fetch_many"
    # citing the `def` line shows the whole parameter list, so the new parameter is a change
    assert judge({"a.py": FUNC}, {"a.py": after}, "a.py", "timeout=30").status == CHANGED


def test_rename_and_a_different_cited_fact_is_outdated_and_names_the_change():
    after = renamed(FUNC, "fetch_all", "fetch_many").replace("timeout=30", "timeout=5")
    got = judge({"a.py": FUNC}, {"a.py": after}, "a.py", "timeout=30")
    assert got.status == CHANGED and not got.trusted
    assert got.renames == (("scope", "fetch_all", "fetch_many"),)
    assert any(
        scope == "fetch_many" and key.startswith("param timeout=") for scope, key in got.lost
    )


def test_rename_with_a_changed_body_statement_but_the_same_cited_fact_is_followed():
    after = renamed(FUNC, "fetch_all", "fetch_many").replace("log(results)", "audit(results)")
    got = judge({"a.py": FUNC}, {"a.py": after}, "a.py", "timeout=30")
    assert got.status == MOVED


def test_rename_with_the_body_replaced_is_not_followed():
    other = """
    def fetch_many(a, b):
        return a + b
    """
    got = judge({"a.py": FUNC}, {"a.py": other}, "a.py", "timeout=30")
    assert got.status == MISSING


def test_a_removed_function_with_an_unrelated_one_next_to_it_is_not_followed():
    unrelated = FUNC.split("def fetch_all")[0] + "def other(x):\n    return x * 2\n"
    assert judge({"a.py": FUNC}, {"a.py": unrelated}, "a.py", "timeout=30").status == MISSING


def test_two_equal_candidates_are_ambiguous_and_nothing_is_followed():
    twin = renamed(FUNC, "fetch_all", "fetch_many") + renamed(FUNC, "fetch_all", "fetch_each")
    assert judge({"a.py": FUNC}, {"a.py": twin}, "a.py", "timeout=30").status == MISSING


def test_one_exact_and_one_edited_copy_is_still_ambiguous():
    edited = renamed(FUNC, "fetch_all", "fetch_each").replace("log(results)", "audit(results)")
    both = renamed(FUNC, "fetch_all", "fetch_many") + edited
    assert judge({"a.py": FUNC}, {"a.py": both}, "a.py", "timeout=30").status == MISSING


def test_a_tiny_function_is_not_matched_by_shape_alone():
    tiny = "def one():\n    return 1\n"
    after = "def uno():\n    return 1\n"
    assert judge({"a.py": tiny}, {"a.py": after}, "a.py", "return 1").status == MISSING


def test_the_renamed_function_with_a_guard_changed_is_outdated():
    before = {
        "a.py": "def run(x, mode):\n    if mode == 'fast':\n        y = quick(x)\n        z = more(y)\n        return z\n    return slow(x)\n"
    }
    after = {
        "a.py": "def go(x, mode):\n    if mode == 'safe':\n        y = quick(x)\n        z = more(y)\n        return z\n    return slow(x)\n"
    }
    got = judge(before, after, "a.py", "y = quick")
    assert got.status == CHANGED and got.renames


# --- Python: methods and classes ---------------------------------------------------------------


def test_a_renamed_method_is_followed_inside_its_class():
    after = renamed(CLIENT, "def get(", "def fetch(")
    got = judge({"c.py": CLIENT}, {"c.py": after}, "c.py", "raise ValueError")
    assert got.status == MOVED
    assert got.renames == (("scope", "Client.get", "Client.fetch"),)


TWINS = """
class Box:
    def a(self, x):
        y = clean(x)
        self.items.append(y)
        return len(self.items)

    def b(self, x):
        y = clean(x)
        self.items.append(y)
        return len(self.items)
"""


def test_a_renamed_method_next_to_an_identical_old_sibling_is_not_followed():
    after = TWINS.replace(TWINS[TWINS.index("    def a") : TWINS.index("    def b")], "")
    assert "def a" not in after and "def b" in after
    # `b` was already there when the memory about `a` was written, so it is not `a` renamed
    got = judge({"c.py": TWINS}, {"c.py": after}, "c.py", "y = clean")
    assert got.status in (MISSING, CHANGED) and not got.trusted


def test_the_same_method_renamed_without_a_twin_is_followed():
    only_a = TWINS[: TWINS.index("    def b")].rstrip() + "\n"
    after = only_a.replace("def a(", "def c(")
    got = judge({"c.py": only_a}, {"c.py": after}, "c.py", "y = clean")
    assert got.status == MOVED and got.renames == (("scope", "Box.a", "Box.c"),)


def test_a_renamed_class_with_a_cited_method_is_followed():
    after = renamed(CLIENT, "class Client", "class HttpClient")
    got = judge({"c.py": CLIENT}, {"c.py": after}, "c.py", "raise ValueError")
    assert got.status == MOVED
    assert got.renames == (("scope", "Client", "HttpClient"),)


def test_a_renamed_class_citing_a_class_constant_is_followed():
    after = renamed(CLIENT, "class Client", "class HttpClient")
    got = judge({"c.py": CLIENT}, {"c.py": after}, "c.py", "retries = 3")
    assert got.status == MOVED and got.renames[0][2] == "HttpClient"


def test_a_method_moved_into_another_class_is_not_followed():
    before = CLIENT + "\nclass Other:\n    def keep(self):\n        return 1\n"
    method = CLIENT[CLIENT.index("    def get") : CLIENT.index("    def close")]
    moved = before.replace(method, "") + method.replace("def get", "def pull").rstrip() + "\n"
    assert "def pull" in moved and "def get" not in moved
    got = judge({"c.py": before}, {"c.py": moved}, "c.py", "raise ValueError")
    assert got.status == MISSING and not got.renames


# --- constants ---------------------------------------------------------------------------------


def test_a_class_constant_with_a_new_name_that_shares_a_word_is_followed():
    after = renamed(CLIENT, "scheme = 'https'", "url_scheme = 'https'")
    got = judge({"c.py": CLIENT}, {"c.py": after}, "c.py", "scheme = 'https'")
    assert got.status == MOVED
    assert got.renames == (("name", "scheme", "url_scheme"),)


def test_a_class_constant_with_an_unrelated_new_name_is_not_followed():
    after = renamed(CLIENT, "scheme = 'https'", "protocol = 'https'")
    assert judge({"c.py": CLIENT}, {"c.py": after}, "c.py", "scheme = 'https'").status == CHANGED


def test_a_renamed_constant_with_a_new_value_is_outdated():
    after = renamed(CLIENT, "scheme = 'https'", "url_scheme = 'http'")
    assert judge({"c.py": CLIENT}, {"c.py": after}, "c.py", "scheme = 'https'").status == CHANGED


def test_a_constant_whose_value_changed_is_not_a_rename():
    after = renamed(CLIENT, "retries = 3", "retries = 4")
    assert judge({"c.py": CLIENT}, {"c.py": after}, "c.py", "retries = 3").status == CHANGED


def test_two_possible_new_names_are_not_guessed():
    after = renamed(CLIENT, "retries = 3", "max_retries = 3\n    num_retries = 3")
    assert judge({"c.py": CLIENT}, {"c.py": after}, "c.py", "retries = 3").status == CHANGED


def test_a_constant_that_was_already_there_is_not_a_rename():
    before = CLIENT.replace("retries = 3", "retries = 3\n    max_retries = 3")
    after = before.replace("    retries = 3\n", "")
    assert judge({"c.py": before}, {"c.py": after}, "c.py", "    retries = 3").status == CHANGED


# --- a constant moved to another module and imported back --------------------------------------

CONSTANTS = "TIMEOUT = 30\nRETRIES = 3\n\n\ndef get(url):\n    return send(url, TIMEOUT)\n"


def test_a_cited_constant_moved_to_another_module_and_imported_back_is_followed():
    after = {
        "a.py": "from defaults import TIMEOUT, RETRIES\n\n\ndef get(url):\n    return send(url, TIMEOUT)\n",
        "defaults.py": "TIMEOUT = 30\nRETRIES = 3\n",
    }
    got = judge({"a.py": CONSTANTS}, after, "a.py", "TIMEOUT = 30")
    assert got.status == MOVED and got.path == "defaults.py" and got.lines == (1, 1)
    assert got.how == "import"


def test_the_control_without_following_is_outdated_for_an_imported_constant():
    after = {"a.py": "from defaults import TIMEOUT\n", "defaults.py": "TIMEOUT = 30\n"}
    got = judge({"a.py": CONSTANTS}, after, "a.py", "TIMEOUT = 30", follow_renames=False)
    assert got.status == CHANGED


def test_an_imported_constant_with_another_value_is_outdated():
    after = {"a.py": "from defaults import TIMEOUT\n", "defaults.py": "TIMEOUT = 5\n"}
    assert judge({"a.py": CONSTANTS}, after, "a.py", "TIMEOUT = 30").status == CHANGED


def test_an_imported_constant_is_not_followed_when_part_of_the_citation_remains():
    after = {
        "a.py": "from defaults import TIMEOUT\n\n\ndef get(url):\n    return send(url, TIMEOUT)\n",
        "defaults.py": "TIMEOUT = 30\n",
    }
    got = judge({"a.py": CONSTANTS}, after, "a.py", "TIMEOUT = 30", "RETRIES = 3")
    assert got.status == CHANGED


# --- a file that git moved ---------------------------------------------------------------------


def test_a_file_moved_by_git_and_a_symbol_renamed_is_followed():
    before = Files({"old/net.py": FUNC})
    anchor = cite(before, "old/net.py", "timeout=30")
    after = Git(
        {"new/web.py": renamed(FUNC, "fetch_all", "fetch_many")}, {"old/net.py": "new/web.py"}
    )
    got = check(anchor, after)
    assert got.status == MOVED and got.path == "new/web.py"
    assert got.how == "git+rename"
    assert got.renames == (("scope", "fetch_all", "fetch_many"),)


def test_without_git_the_moved_and_renamed_file_is_not_followed():
    before = Files({"old/net.py": FUNC})
    anchor = cite(before, "old/net.py", "timeout=30")
    after = Files({"new/web.py": renamed(FUNC, "fetch_all", "fetch_many")})
    assert check(anchor, after).status == MISSING


def test_a_file_moved_by_git_with_the_same_names_is_followed_even_with_two_copies():
    before = Files({"old/net.py": FUNC})
    anchor = cite(before, "old/net.py", "timeout=30")
    after = Git({"new/web.py": FUNC, "elsewhere/net.py": FUNC}, {"old/net.py": "new/web.py"})
    got = check(anchor, after)
    assert got.status == MOVED and got.path == "new/web.py" and got.how == "git"


def test_the_file_git_moved_to_has_a_different_function_then_nothing_is_followed():
    before = Files({"old/net.py": FUNC})
    anchor = cite(before, "old/net.py", "timeout=30")
    after = Git({"new/web.py": "def f(a):\n    return a\n"}, {"old/net.py": "new/web.py"})
    assert check(anchor, after).status == MISSING


def test_renamed_code_in_another_file_that_git_did_not_move_is_not_guessed():
    before = Files({"a.py": FUNC, "b.py": "X = 1\n"})
    anchor = cite(before, "a.py", "timeout=30")
    after = Files({"b.py": renamed(FUNC, "fetch_all", "fetch_many")})
    assert check(anchor, after).status == MISSING


def test_a_real_git_repository_follows_git_mv_and_a_rename(tmp_path):
    def git(*args):
        subprocess.run(
            ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *args],
            check=True,
            capture_output=True,
        )

    git("init", "-q")
    (tmp_path / "net.py").write_text(FUNC)
    git("add", ".")
    git("commit", "-qm", "one")
    store = Store(tmp_path)
    store.remember("fetch_all waits 30 seconds", ["net.py:2"])
    (tmp_path / "pkg").mkdir()
    git("mv", "net.py", "pkg/web.py")
    (tmp_path / "pkg" / "web.py").write_text(renamed(FUNC, "fetch_all", "fetch_many"))
    git("add", ".")
    git("commit", "-qm", "two")
    (item,) = store.verify_all()
    assert item.status == MOVED
    assert item.verdicts[0].path == "pkg/web.py"
    assert item.verdicts[0].renames == (("scope", "fetch_all", "fetch_many"),)


# --- old anchors, storage, output --------------------------------------------------------------


def test_an_anchor_without_the_new_fingerprint_follows_an_exact_rename_only():
    before = Files({"a.py": FUNC})
    anchor = cite(before, "a.py", "timeout=30")
    old = Anchor.from_dict({k: v for k, v in anchor.to_dict().items() if k != "sshape"})
    assert old.sshape == ""
    exact = Files({"a.py": renamed(FUNC, "fetch_all", "fetch_many")})
    assert check(old, exact).status == MOVED
    edited = Files(
        {"a.py": renamed(FUNC, "fetch_all", "fetch_many").replace("log(results)", "audit(results)")}
    )
    assert check(old, edited).status == MOVED  # a top-level symbol is still recognised by `shape`
    assert check(anchor, edited).status == MOVED


def test_a_method_in_an_old_anchor_follows_only_when_exactly_the_same():
    before = Files({"c.py": CLIENT})
    anchor = cite(before, "c.py", "raise ValueError")
    old = Anchor.from_dict({k: v for k, v in anchor.to_dict().items() if k != "sshape"})
    exact = Files({"c.py": renamed(CLIENT, "def get(", "def fetch(")})
    assert check(old, exact).status == MOVED
    edited = Files(
        {"c.py": renamed(CLIENT, "def get(", "def fetch(").replace("log(data)", "audit(data)")}
    )
    assert check(old, edited).status == MISSING
    assert check(anchor, edited).status == MOVED


def test_the_new_field_is_saved_and_unknown_ones_are_still_ignored():
    anchor = cite(Files({"a.py": FUNC}), "a.py", "timeout=30")
    data = json.loads(json.dumps(anchor.to_dict()))
    assert data["sshape"]
    data["from_the_future"] = 1
    assert Anchor.from_dict(data).sshape == anchor.sshape
    data["sshape"] = 5
    with pytest.raises(ValueError):
        Anchor.from_dict(data)


def test_renamed_anchor_files_every_fact_under_the_new_name():
    anchor = cite(Files({"a.py": FUNC}), "a.py", "timeout=30", "retries=3")
    now = renamed_anchor(anchor, (("scope", "fetch_all", "fetch_many"),))
    assert {s for s, _ in now.facts} == {"fetch_many"} and now.symbol == "fetch_many"
    assert renamed_anchor(anchor, ()) is anchor


def test_confirm_after_a_rename_saves_the_new_name(tmp_path):
    (tmp_path / "net.py").write_text(FUNC)
    store = Store(tmp_path)
    memory = store.remember("fetch_all waits 30 seconds", ["net.py:2"])
    (tmp_path / "net.py").write_text(renamed(FUNC, "fetch_all", "fetch_many"))
    (item,) = store.verify_all()
    assert item.status == MOVED
    saved = store.confirm(memory.id)
    assert {s for s, _ in saved.anchors[0].facts} == {"fetch_many"}
    (item,) = store.verify_all()
    assert item.status == VERIFIED and not item.verdicts[0].renames


def test_output_names_the_new_place(tmp_path, capsys):
    from cogni import cli, render

    (tmp_path / "net.py").write_text(FUNC)
    store = Store(tmp_path)
    store.remember("fetch_all waits 30 seconds", ["net.py:2"])
    (tmp_path / "net.py").write_text(renamed(FUNC, "fetch_all", "fetch_many"))
    (item,) = store.verify_all()
    text = render.checked(item, store.tree())
    assert "renamed" in text and "fetch_all -> fetch_many" in text
    assert text.startswith(f"[{item.memory.id}] VERIFIED (the code was renamed")
    cli.main(["--root", str(tmp_path), "check", "--json"])
    report = json.loads(capsys.readouterr().out)
    assert report[0]["evidence"][0]["renamed"] == [["scope", "fetch_all", "fetch_many"]]
    assert report[0]["evidence"][0]["found_by"] == "rename"


def test_without_renames_the_verdict_is_exactly_the_old_one_on_unrelated_changes():
    before = {"a.py": FUNC}
    after = {"a.py": FUNC.replace("timeout=30", "timeout=5")}
    new = judge(before, after, "a.py", "timeout=30")
    old = judge(before, after, "a.py", "timeout=30", follow_renames=False)
    assert (new.status, new.lost) == (old.status, old.lost) == (CHANGED, old.lost)
    assert not new.renames


# --- TypeScript --------------------------------------------------------------------------------

TS = """
export function fetchAll(urls: string[], timeout = 30, retries = 3) {
  if (urls.length === 0) {
    throw new Error('urls required');
  }
  const results = [];
  for (const url of urls) {
    results.push(send(url, timeout));
  }
  log(results);
  return results;
}

export const pick = (items: number[], size = 10, step = 2) => {
  const out = [];
  for (let i = 0; i < items.length; i += step) {
    out.push(items[i]);
  }
  trace(out);
  return out.slice(0, size);
};

export class Pool {
  static limit = 4;
  take(count: number, wait = 100) {
    if (count > Pool.limit) {
      throw new RangeError('too many');
    }
    const got = grab(count, wait);
    note(got);
    return got;
  }
}
"""


def ts(old, new):
    return TS.replace(old, new)


def test_ts_function_rename_is_followed():
    got = judge({"a.ts": TS}, {"a.ts": ts("fetchAll", "fetchMany")}, "a.ts", "timeout = 30")
    assert got.status == MOVED and got.renames == (("scope", "fetchAll", "fetchMany"),)


def test_ts_function_rename_with_a_changed_fact_is_outdated():
    after = ts("fetchAll", "fetchMany").replace("timeout = 30", "timeout = 5")
    got = judge({"a.ts": TS}, {"a.ts": after}, "a.ts", "timeout = 30")
    assert got.status == CHANGED and got.renames


def test_ts_const_arrow_function_rename_is_followed():
    got = judge({"a.ts": TS}, {"a.ts": ts("const pick", "const choose")}, "a.ts", "size = 10")
    assert got.status == MOVED and got.renames == (("scope", "pick", "choose"),)


def test_ts_arrow_becoming_a_function_declaration_and_renamed_is_followed():
    after = ts(
        "export const pick = (items: number[], size = 10, step = 2) => {",
        "export function choose(items: number[], size = 10, step = 2) {",
    ).replace("  return out.slice(0, size);\n};", "  return out.slice(0, size);\n}")
    got = judge({"a.ts": TS}, {"a.ts": after}, "a.ts", "size = 10")
    assert got.status == MOVED


def test_ts_method_rename_within_a_class_is_followed():
    got = judge({"a.ts": TS}, {"a.ts": ts("take(", "grabSome(")}, "a.ts", "wait = 100")
    assert got.status == MOVED and got.renames == (("scope", "Pool.take", "Pool.grabSome"),)


def test_ts_class_rename_is_followed():
    got = judge(
        {"a.ts": TS},
        {"a.ts": ts("class Pool", "class Group").replace("Pool.limit", "Group.limit")},
        "a.ts",
        "wait = 100",
    )
    assert got.status == MOVED and got.renames[0][2] == "Group"


def test_ts_two_equal_copies_are_ambiguous():
    twin = ts("fetchAll", "fetchMany") + ts("fetchAll", "fetchEach").split("export const pick")[0]
    assert judge({"a.ts": TS}, {"a.ts": twin}, "a.ts", "timeout = 30").status == MISSING


def test_ts_file_moved_by_git_and_function_renamed_is_followed():
    anchor = cite(Files({"src/a.ts": TS}), "src/a.ts", "timeout = 30")
    after = Git({"src/net/a.ts": ts("fetchAll", "fetchMany")}, {"src/a.ts": "src/net/a.ts"})
    got = check(anchor, after)
    assert got.status == MOVED and got.path == "src/net/a.ts" and got.how == "git+rename"


def test_ts_object_property_rename_is_followed():
    before = "export const config = {\n  retries: 3,\n  timeout: 30,\n  host: 'a',\n};\n"
    after = before.replace("timeout: 30", "requestTimeout: 30")
    got = judge({"a.ts": before}, {"a.ts": after}, "a.ts", "timeout: 30")
    assert got.status == MOVED and got.renames == (("name", "timeout", "requestTimeout"),)


def test_ts_object_renamed_as_a_whole_is_followed():
    before = "export const config = {\n  retries: 3,\n  timeout: 30,\n  host: 'a',\n  mode: 'x',\n  deep: 1,\n  wide: 2,\n};\n"
    after = before.replace("const config", "const settings")
    got = judge({"a.ts": before}, {"a.ts": after}, "a.ts", "timeout: 30")
    assert got.status == MOVED and got.renames == (("scope", "config", "settings"),)


# --- the new name must be new ---------------------------------------------------------------

MERGE = """
class Param:
    def full(self, value, ctx):
        value = self.convert(value, ctx)
        if value is None:
            value = self.default(ctx)
        if value is None:
            raise MissingError(self.name)
        self.check(value)
        return value

    def convert(self, value, ctx):
        return self.type(value, ctx)
"""


def test_a_method_folded_into_an_existing_one_is_not_a_rename():
    # `full` is removed and `convert`, which was there before, now does all of it
    after = """
class Param:
    def convert(self, value, ctx):
        value = self.type(value, ctx)
        if value is None:
            value = self.default(ctx)
        if value is None:
            raise MissingError(self.name)
        self.check(value)
        return value
"""
    got = judge({"p.py": MERGE}, {"p.py": after}, "p.py", "raise MissingError")
    assert got.status == MISSING and not got.renames


def test_a_memory_that_cites_only_the_definition_line_is_about_the_name():
    only = {
        "c.py": "class A:\n    def keys(self):\n        a = 1\n        b = 2\n        c = 3\n        return a\n"
    }
    after = {"c.py": only["c.py"].replace("keys", "names")}
    assert judge(only, after, "c.py", "def keys").status == MISSING
    # with a parameter on that line, what is cited is about what the method takes
    wide = {"c.py": only["c.py"].replace("keys(self)", "keys(self, deep=False)")}
    after = {"c.py": wide["c.py"].replace("keys", "names")}
    assert judge(wide, after, "c.py", "def keys").status == MOVED


def test_a_rename_that_makes_the_symbol_private_is_not_followed():
    for new in ("_fetch_many", "__fetch_many"):
        after = renamed(FUNC, "fetch_all", new)
        assert judge({"a.py": FUNC}, {"a.py": after}, "a.py", "timeout=30").status == MISSING
    # the other way round, and a dunder, are fine
    hidden = {"a.py": renamed(FUNC, "fetch_all", "_fetch_all")}
    assert judge(hidden, {"a.py": FUNC}, "a.py", "timeout=30").status == MOVED
    consts = renamed(CLIENT, "scheme = 'https'", "_url_scheme = 'https'")
    assert judge({"c.py": CLIENT}, {"c.py": consts}, "c.py", "scheme = 'https'").status == CHANGED


def test_a_typescript_method_made_private_is_not_followed():
    after = ts("take(", "#take(")
    assert judge({"a.ts": TS}, {"a.ts": after}, "a.ts", "wait = 100").status == MISSING


# --- together with the whole-parameter-list check --------------------------------------------


def test_a_renamed_function_whose_parameter_list_changed_is_not_moved_clean():
    after = renamed(FUNC, "fetch_all", "fetch_many").replace(
        "retries=3):", "retries=3, proxy=None):"
    )
    got = judge({"a.py": FUNC}, {"a.py": after}, "a.py", "def fetch_all")
    assert got.renames == (("scope", "fetch_all", "fetch_many"),)
    assert got.status == CHANGED and not got.trusted
    assert any(key.startswith("params ") and scope == "fetch_many" for scope, key in got.lost)


def test_a_renamed_function_with_the_same_parameter_list_stays_moved():
    after = renamed(FUNC, "fetch_all", "fetch_many")
    got = judge({"a.py": FUNC}, {"a.py": after}, "a.py", "def fetch_all")
    assert got.status == MOVED and got.renames
    assert (
        judge({"a.py": FUNC}, {"a.py": after}, "a.py", "def fetch_all", use_signatures=False).status
        == MOVED
    )


def test_a_reordered_parameter_list_after_a_rename_is_outdated():
    after = renamed(FUNC, "fetch_all", "fetch_many").replace(
        "timeout=30, retries=3", "retries=3, timeout=30"
    )
    got = judge({"a.py": FUNC}, {"a.py": after}, "a.py", "def fetch_all")
    assert got.status == CHANGED
