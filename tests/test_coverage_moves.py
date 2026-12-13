"""Following code that moved: one candidate is followed, anything else is not guessed."""

import pytest
from coverage_support import Files, cite, edit, judge

from cogni.detectors import CHANGED, MISSING, MOVED, VERIFIED, check

CLIENT = """
class Client:
    def get(self, url, timeout=30):
        if not url:
            raise ValueError("url required")
        return send(url, timeout)
"""

BEFORE = {"client.py": CLIENT, "other.py": "X = 1\n"}


def moved_to(**files):
    return {"other.py": "X = 1\n", **files}


def test_one_other_file_with_the_code_is_a_move():
    result = judge(BEFORE, moved_to(**{"net/http.py": CLIENT}), "client.py", "return send")
    assert result.status == MOVED
    assert result.path == "net/http.py"
    assert result.lines == (5, 5)
    assert result.trusted


def test_two_candidates_with_different_names_are_not_guessed():
    after = moved_to(**{"net/http.py": CLIENT, "net/web.py": CLIENT})
    result = judge(BEFORE, after, "client.py", "return send")
    assert result.status == MISSING
    assert result.path == "client.py"  # still reported against the old place
    assert not result.trusted


def test_two_candidates_where_only_one_keeps_the_file_name_prefers_that_one():
    after = moved_to(**{"net/client.py": CLIENT, "net/web.py": CLIENT})
    result = judge(BEFORE, after, "client.py", "return send")
    assert result.status == MOVED and result.path == "net/client.py"


def test_two_candidates_with_the_same_file_name_are_still_ambiguous():
    after = moved_to(**{"a/client.py": CLIENT, "b/client.py": CLIENT})
    assert judge(BEFORE, after, "client.py", "return send").status == MISSING


def test_the_line_reported_is_where_the_code_is_now():
    shifted = "# header\n# header\n" + CLIENT.lstrip("\n")
    result = judge(BEFORE, moved_to(**{"net/http.py": shifted}), "client.py", "return send")
    assert result.status == MOVED and result.lines == (7, 7)


def test_a_move_with_an_edit_elsewhere_in_the_function_is_still_a_move_of_the_cited_line():
    edited = CLIENT.replace("timeout=30", "timeout=60")
    after = moved_to(**{"net/http.py": edited})
    assert judge(BEFORE, after, "client.py", "return send").status == MOVED
    # but a fact that did change in the new place is not found there, so nothing is followed
    result = judge(BEFORE, after, "client.py", "timeout=30")
    assert result.status == MISSING
    assert ("Client.get", "def") in result.lost


def test_moved_and_changed_is_not_verified():
    edited = CLIENT.replace("send(url, timeout)", "send(url, timeout, True)")
    after = moved_to(**{"net/http.py": edited})
    assert judge(BEFORE, after, "client.py", "return send").status == MISSING


def test_unrelated_class_with_the_same_name_is_not_a_move():
    lookalike = "class Client:\n    def get(self):\n        return send(1)\n"
    result = judge({"client.py": CLIENT}, {"x.py": lookalike}, "client.py", "return send")
    assert result.status == MISSING


def test_file_that_still_holds_the_class_is_not_searched_elsewhere():
    # The class is still here with a different body: that is a change, not a move.
    after = {
        "client.py": CLIENT.replace("send(url, timeout)", "send(url)"),
        "net/http.py": CLIENT,
    }
    result = judge(BEFORE, after, "client.py", "return send")
    assert result.status == CHANGED
    assert result.path == "client.py"


def test_whole_function_removed_from_a_file_that_still_exists_can_be_followed():
    after = {"client.py": "class Client:\n    pass\n", "net/http.py": CLIENT}
    result = judge(BEFORE, after, "client.py", "return send")
    assert result.status == MOVED and result.path == "net/http.py"


def test_deleting_the_cited_code_when_an_identical_copy_exists_elsewhere_reads_as_a_move():
    # A known limit (README, "what it cannot see"): the copy is indistinguishable from a move.
    after = {"client.py": "class Client:\n    pass\n", "legacy/client_copy.py": CLIENT}
    assert judge(BEFORE, after, "client.py", "return send").status == MOVED


def test_follow_moves_false_reports_missing():
    after = moved_to(**{"net/http.py": CLIENT})
    result = judge(BEFORE, after, "client.py", "return send", follow_moves=False)
    assert result.status == MISSING


def test_deleted_file_with_no_copy_is_missing():
    assert judge(BEFORE, {"other.py": "X = 1\n"}, "client.py", "return send").status == MISSING


def test_renaming_the_function_in_place_is_not_a_move():
    after = moved_to(**{"client.py": CLIENT.replace("def get", "def fetch")})
    # it is followed as a rename (tests/test_renames.py), and only when asked to
    assert judge(BEFORE, after, "client.py", "return send", follow_renames=False).status == MISSING
    assert judge(BEFORE, after, "client.py", "return send").how == "rename"


def test_module_constant_moved_to_one_other_file():
    files = {"cfg.py": "TIMEOUT = 30\n"}
    one = judge(files, {"settings.py": "TIMEOUT = 30\n"}, "cfg.py", "TIMEOUT")
    assert one.status == MOVED and one.path == "settings.py"
    two = judge(files, {"settings.py": "TIMEOUT = 30\n", "s2.py": "TIMEOUT = 30\n"}, "cfg.py", "T")
    assert two.status == MISSING


def test_module_constant_with_a_different_value_elsewhere_is_not_a_move():
    files = {"cfg.py": "TIMEOUT = 30\n"}
    assert judge(files, {"settings.py": "TIMEOUT = 31\n"}, "cfg.py", "TIMEOUT").status == MISSING


TS_CLIENT = "export class Client {\n  get(url: string) {\n    return send(url);\n  }\n}\n"


def test_typescript_move_follows_one_candidate_and_stops_at_two():
    before = {"c.ts": TS_CLIENT}
    one = judge(before, {"net/c2.ts": TS_CLIENT}, "c.ts", "return send")
    assert one.status == MOVED and one.path == "net/c2.ts" and one.lines == (3, 3)
    two = judge(before, {"n/a.ts": TS_CLIENT, "n/b.ts": TS_CLIENT}, "c.ts", "return send")
    assert two.status == MISSING


def test_typescript_code_moved_to_a_tsx_file_is_followed():
    result = judge({"c.ts": TS_CLIENT}, {"n/a.tsx": TS_CLIENT}, "c.ts", "return send")
    assert result.status == MOVED and result.path == "n/a.tsx"


def test_python_code_is_never_followed_into_typescript_files():
    result = judge(BEFORE, {"net/http.ts": TS_CLIENT}, "client.py", "return send")
    assert result.status == MISSING


def test_moved_code_whose_constant_changed_is_outdated_at_its_new_home():
    files = {"client.py": "TIMEOUT = 30\n\n\ndef get():\n    return TIMEOUT\n"}
    after = {"net/http.py": "TIMEOUT = 45\n\n\ndef get():\n    return TIMEOUT\n"}
    result = judge(files, after, "client.py", "return TIMEOUT")
    assert result.status == CHANGED
    assert [k.split(" = ")[0] for _, k in result.lost] == ["TIMEOUT"]


def test_moved_code_keeps_its_guards_check():
    files = {"client.py": "def get(x):\n    if x:\n        send(x)\n"}
    after = {"net/http.py": "def get(x):\n    send(x)\n"}
    result = judge(files, after, "client.py", "send(x)")
    # The statement is found at the new home, but it no longer runs under `if x`.
    assert result.status == CHANGED and result.path == "net/http.py"


def test_a_moved_memory_survives_a_second_unchanged_check():
    anchor = cite(BEFORE, "client.py", "return send")
    after = Files(moved_to(**{"net/http.py": CLIENT}))
    assert check(anchor, after).status == MOVED
    assert check(anchor, after).status == MOVED


@pytest.mark.parametrize("harmless", ["# note\n", "\n\n", "import os\n"])
def test_unrelated_text_added_to_the_new_home_does_not_stop_the_move(harmless):
    after = moved_to(**{"net/http.py": harmless + CLIENT.lstrip("\n")})
    assert judge(BEFORE, after, "client.py", "return send").status == MOVED


def test_verified_in_place_wins_over_a_copy_elsewhere():
    after = edit(BEFORE, "client.py", "ValueError", "ValueError")
    after["net/http.py"] = CLIENT
    result = judge(BEFORE, after, "client.py", "return send")
    assert result.status == VERIFIED and result.path == "client.py"
