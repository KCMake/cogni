"""Go behaves like Python and TypeScript: harmless edits pass, meaningful ones do not.

All of this needs the optional Go grammar (`pip install 'cogni-memory[go]'`); without it the
module is skipped and `test_go_without_grammar.py` covers what Cogni does instead.
"""

import textwrap

import pytest

pytest.importorskip("tree_sitter_go")

from cogni import golang  # noqa: E402
from cogni.detectors import CHANGED, MISSING, MOVED, UNPARSED, VERIFIED, check  # noqa: E402
from cogni.evidence import capture, parse_file  # noqa: E402
from cogni.store import Store  # noqa: E402

GO_MOD = "module example.com/app\n\ngo 1.21\n"

LIMITS = """\
package limits

const MaxBody = 1 << 20

var Default = 30
"""

CONFIG = """\
package app

import "time"

const (
	MaxSize = 100
	Timeout = 5 * time.Second
)

type Color int

const (
	Red Color = iota
	Green
	Blue
)

const Name string = "app"

var ErrTooBig = errors.New("too big")

var retries = 3
"""

SERVER = """\
package app

import (
	"errors"
	"fmt"
	"log"
	"os"

	"example.com/app/limits"
)

// Server answers requests.
type Server struct {
	Name    string `json:"name"`
	Port    int
	Retries int `json:"retries,omitempty"`
	*Base
	mu sync.Mutex
}

type Reader interface {
	Read(p []byte) (n int, err error)
	Close() error
	io.Writer
}

type Base struct{ ID int }

func (s *Server) Handle(ctx context.Context, size int, args ...string) (int, error) {
	if err := check(args); err != nil {
		return 0, err
	}
	if size > MaxSize {
		return 0, ErrTooBig
	}
	if size > limits.MaxBody {
		panic("body")
	}
	switch size {
	case 1, 2:
		log.Fatalf("bad size %d", size)
	case 3:
		os.Exit(2)
	default:
		fmt.Println("ok")
	}
	for _, a := range args {
		if a == "" {
			continue
		}
		s.Retries++
	}
	return size, nil
}

func Plain(a, b int) int {
	return a + b
}
"""


class GoTree:
    def __init__(self, files):
        self.files = {p: textwrap.dedent(s) if p.endswith(".go") else s for p, s in files.items()}

    def read(self, path):
        return self.files.get(path)

    def code_files(self, like):
        return sorted(p for p in self.files if p.endswith(".go"))


def base_files():
    return {
        "go.mod": GO_MOD,
        "app/config.go": CONFIG,
        "app/server.go": SERVER,
        "limits/limits.go": LIMITS,
    }


def line_of(source, needle):
    return next(i for i, line in enumerate(source.split("\n"), 1) if needle in line)


def cite(needle, path="app/server.go", files=None, end=None):
    files = files or base_files()
    tree = GoTree(files)
    source = tree.read(path)
    row = line_of(source, needle)
    anchor = capture(path, source, row, end or row, tree=tree)
    assert anchor.facts, "no facts recorded"
    return anchor, files


def verdict(needle, old, new, path="app/server.go", edit_path=None, end=None):
    """Cite the line holding `needle`, change `old` to `new` in a file, check again."""
    anchor, files = cite(needle, path, end=end)
    target = edit_path or path
    assert old in files[target], f"{old!r} is not in {target}"
    files = {**files, target: files[target].replace(old, new)}
    return check(anchor, GoTree(files))


def status(*args, **kwargs):
    return verdict(*args, **kwargs).status


# --- the facts -----------------------------------------------------------------------------


def test_scopes_and_facts_are_named_like_the_code():
    parsed = parse_file("app/server.go", textwrap.dedent(SERVER))
    assert {"Server", "Reader", "Reader.Read", "Server.Handle", "Plain"} <= set(parsed.scopes)
    keys = {(u.scope, u.show) for u in parsed.units}
    assert ("Server.Handle", "size int") in keys
    assert ("Server.Handle", "args ...string") in keys
    assert ("Server.Handle", "receiver *Server") in keys
    assert ("Server", 'Name string `json:"name"`') in keys
    assert ("Reader.Read", "Read(p []byte) (n int, err error)") in keys
    assert ("Reader", "io.Writer") in keys


def test_constants_are_recorded_with_iota_and_types():
    parsed = parse_file("app/config.go", textwrap.dedent(CONFIG))
    assert {"MaxSize", "Timeout", "Red", "Green", "Blue", "Name", "retries"} <= set(
        parsed.constants
    )
    shown = {u.show for u in parsed.units}
    assert "Green Color = the line above repeats: iota (iota = 1)" in shown
    assert "Timeout = 5 * time.Second" in shown


# --- edits that must not matter ------------------------------------------------------------


@pytest.mark.parametrize(
    "needle,path",
    [
        ("const Name", "app/config.go"),
        ("MaxSize = 100", "app/config.go"),
        ("Green", "app/config.go"),
        ("Name    string", "app/server.go"),
        ("func (s *Server) Handle", "app/server.go"),
        ("if err := check(args)", "app/server.go"),
        ("return 0, err", "app/server.go"),
        ('panic("body")', "app/server.go"),
        ("case 1, 2:", "app/server.go"),
        ("log.Fatalf", "app/server.go"),
        ("continue", "app/server.go"),
        ("return size, nil", "app/server.go"),
        ("func Plain", "app/server.go"),
    ],
)
def test_comments_and_blank_lines_change_nothing(needle, path):
    anchor, files = cite(needle, path)
    text = files[path]
    noisy = (
        text.replace("{\n", "{ // note\n")
        .replace("\n\t", "\n\n\t/* a block comment */\n\t")
        .replace("package app", "// Package app does things.\npackage app")
    )
    assert noisy != text
    assert check(anchor, GoTree({**files, path: noisy})).status == VERIFIED


def test_gofmt_style_reformatting_of_a_call_and_a_composite_is_verified():
    source = """\
    package p

    func Setup() {
        register("name", 1, []string{"a", "b"}, map[string]int{"x": 1})
    }
    """
    reformatted = """\
    package p

    func Setup() {
        register(
            "name",
            1,
            []string{
                "a",
                "b",
            },
            map[string]int{
                "x": 1,
            },
        )
    }
    """
    files = {"p.go": source}
    tree = GoTree(files)
    anchor = capture("p.go", tree.read("p.go"), 4, 4, tree=tree)
    assert check(anchor, GoTree({"p.go": reformatted})).status == VERIFIED


def test_the_spelling_of_literals_does_not_matter():
    before = 'package p\n\nconst Limit = 1000000\n\nconst Tag = "a\\tb"\n\nconst Mask = 0o17\n'
    after = "package p\n\nconst Limit = 1_000_000\n\nconst Tag = `a\tb`\n\nconst Mask = 017\n"
    tree = GoTree({"p.go": before})
    for row in (3, 5, 7):
        anchor = capture("p.go", before, row, row, tree=tree)
        assert check(anchor, GoTree({"p.go": after})).status == VERIFIED, row


def test_interface_empty_and_any_are_the_same_type():
    before = "package p\n\nfunc Put(v interface{}) {}\n"
    after = "package p\n\nfunc Put(v any) {}\n"
    anchor = capture("p.go", before, 3, 3, tree=GoTree({"p.go": before}))
    assert check(anchor, GoTree({"p.go": after})).status == VERIFIED


def test_adding_unrelated_code_around_it_changes_nothing():
    assert (
        status(
            "size > MaxSize",
            "func Plain(a, b int) int {",
            "var x = 1\n\nfunc Other() {}\n\nfunc Plain(a, b int) int {",
        )
        == VERIFIED
    )


# --- constants ------------------------------------------------------------------------------


def test_a_changed_constant_value_is_outdated():
    assert (
        status("MaxSize = 100", "MaxSize = 100", "MaxSize = 200", path="app/config.go") == CHANGED
    )


def test_a_typed_constant_changing_type_is_outdated():
    assert (
        status("const Name", 'Name string = "app"', 'Name = "app"', path="app/config.go") == CHANGED
    )


def test_a_var_becoming_const_is_fine_and_the_reverse_is_not():
    files = {"p.go": "package p\n\nvar Limit = 5\n\nconst Cap = 8\n"}
    tree = GoTree(files)
    var_anchor = capture("p.go", tree.read("p.go"), 3, 3, tree=tree)
    const_anchor = capture("p.go", tree.read("p.go"), 5, 5, tree=tree)
    now = GoTree({"p.go": "package p\n\nconst Limit = 5\n\nvar Cap = 8\n"})
    assert check(var_anchor, now).status == VERIFIED
    assert check(const_anchor, now).status == CHANGED


def test_iota_members_follow_their_position():
    assert (
        status(
            "Green", "Red Color = iota\n\tGreen", "Green\n\tRed Color = iota", path="app/config.go"
        )
        == CHANGED
    )


def test_a_member_inserted_into_an_iota_group_changes_those_after_it():
    assert status("Blue", "Green\n", "Green\n\tViolet\n", path="app/config.go") == CHANGED


def test_a_member_added_after_an_iota_group_changes_none_of_it():
    assert status("Blue", "\tBlue\n", "\tBlue\n\tViolet\n", path="app/config.go") == VERIFIED


def test_a_package_variable_with_a_simple_value_is_checked():
    assert status("var retries", "retries = 3", "retries = 5", path="app/config.go") == CHANGED


def test_an_error_message_is_part_of_a_sentinel_error():
    assert (
        status("var ErrTooBig", '"too big"', '"payload too big"', path="app/config.go") == CHANGED
    )


# --- types: fields, tags, interface methods -------------------------------------------------


def test_a_field_type_change_is_outdated():
    assert status("Port    int", "Port    int", "Port    int64") == CHANGED


def test_a_tag_change_is_outdated():
    assert status("Name    string", '`json:"name"`', '`json:"title"`') == CHANGED


def test_a_raw_tag_and_a_quoted_tag_are_the_same():
    assert status("Name    string", '`json:"name"`', '"json:\\"name\\""') == VERIFIED


def test_a_removed_field_is_outdated():
    verdict_ = verdict("Port    int", "\tPort    int\n", "")
    assert verdict_.status == CHANGED
    assert any("Port" in key for _, key in verdict_.lost) or verdict_.lost


def test_a_field_added_elsewhere_in_the_struct_does_not_matter():
    assert status("Port    int", "\tPort    int\n", "\tPort    int\n\tHost    string\n") == VERIFIED


def test_an_embedded_type_changing_to_a_value_is_outdated():
    assert status("*Base", "*Base", "Base") == CHANGED


def test_an_interface_method_signature_change_is_outdated():
    assert (
        status("Read(p []byte)", "Read(p []byte) (n int, err error)", "Read(p []byte) (int, error)")
        == CHANGED
    )


def test_an_interface_method_added_beside_it_is_fine():
    assert (
        status("Close() error", "Close() error\n", "Close() error\n\tFlush() error\n") == VERIFIED
    )


def test_an_interface_losing_an_embedded_type_is_outdated():
    assert status("io.Writer", "\tio.Writer\n", "") == CHANGED


# --- functions: parameters, results, receivers ---------------------------------------------


def test_a_parameter_type_change_is_outdated():
    assert status("func Plain", "a, b int", "a, b int64") == CHANGED


def test_a_parameter_regrouping_is_not_a_change():
    assert status("func Plain", "a, b int", "a int, b int") == VERIFIED


def test_a_new_parameter_beside_the_cited_ones_is_not_noticed():
    """A known gap, as in Python: the old parameters are all still there."""
    assert status("func Plain", "a, b int", "a, b int, c int") == VERIFIED


def test_swapping_parameters_is_outdated():
    assert status("func Plain", "a, b int", "b, a int") == CHANGED


def test_a_variadic_becoming_a_slice_is_outdated():
    assert status("func (s *Server) Handle", "args ...string", "args []string") == CHANGED


def test_a_result_change_is_outdated():
    assert status("func Plain", ") int {", ") int64 {") == CHANGED


def test_a_pointer_receiver_becoming_a_value_receiver_is_outdated():
    assert status("func (s *Server) Handle", "(s *Server)", "(s Server)") == CHANGED


def test_renaming_the_receiver_variable_is_not_a_change():
    assert status("func (s *Server) Handle", "(s *Server)", "(srv *Server)") == VERIFIED


def test_citing_one_parameter_ignores_the_others():
    anchor, files = cite("func Plain")
    only = capture(
        "app/server.go",
        files["app/server.go"],
        anchor.start,
        anchor.end,
        tree=GoTree(files),
        only=("Plain", "a"),
    )
    files = {
        **files,
        "app/server.go": files["app/server.go"].replace("a, b int", "a int, b string"),
    }
    assert [k for _, k in only.facts] == [k for _, k in only.facts[:1]]
    assert check(only, GoTree(files)).status == VERIFIED  # a is still an int


def test_generic_functions_keep_their_constraints():
    before = "package p\n\nfunc Map[T any](xs []T) []T { return xs }\n"
    after = "package p\n\nfunc Map[T comparable](xs []T) []T { return xs }\n"
    anchor = capture("p.go", before, 3, 3, tree=GoTree({"p.go": before}))
    assert check(anchor, GoTree({"p.go": after})).status == CHANGED


# --- conditions and exits -------------------------------------------------------------------


def test_a_changed_guard_condition_is_outdated():
    assert status("return 0, ErrTooBig", "size > MaxSize", "size >= MaxSize") == CHANGED


def test_a_changed_returned_value_is_outdated():
    assert status("return 0, ErrTooBig", "return 0, ErrTooBig", "return -1, ErrTooBig") == CHANGED


def test_the_if_err_nil_guard_is_checked():
    assert status("return 0, err", "err != nil", "err == nil") == CHANGED


def test_the_init_statement_of_an_if_is_part_of_its_condition():
    assert status("return 0, err", "err := check(args)", "err := verify(args)") == CHANGED


def test_a_guard_moved_under_another_condition_is_outdated():
    assert (
        status(
            "return 0, ErrTooBig",
            "\tif size > MaxSize {\n\t\treturn 0, ErrTooBig\n\t}",
            "\tif ready {\n\tif size > MaxSize {\n\t\treturn 0, ErrTooBig\n\t}\n\t}",
        )
        == CHANGED
    )


def test_a_changed_panic_is_outdated():
    assert status('panic("body")', 'panic("body")', 'panic("oversized body")') == CHANGED


def test_a_changed_os_exit_code_is_outdated():
    assert status("os.Exit(2)", "os.Exit(2)", "os.Exit(3)") == CHANGED


def test_log_fatal_becoming_log_print_is_outdated():
    assert status("log.Fatalf", "log.Fatalf", "log.Printf") == CHANGED


def test_a_changed_case_is_outdated():
    assert status("os.Exit(2)", "case 3:", "case 4:") == CHANGED


def test_a_new_case_beside_it_is_fine():
    assert status("os.Exit(2)", "case 3:", "case 7:\n\t\tlog.Println(7)\n\tcase 3:") == VERIFIED


def test_the_cited_range_check_inside_a_loop_follows_the_loop():
    assert status("continue", "for _, a := range args", "for _, a := range args[1:]") == CHANGED


def test_a_check_removed_above_the_cited_code_is_a_caution_not_a_change():
    result = verdict(
        "return size, nil",
        "\tif size > MaxSize {\n\t\treturn 0, ErrTooBig\n\t}\n",
        "",
    )
    assert result.status == VERIFIED
    assert any("size > MaxSize" in c for c in result.cautions)


def test_an_early_return_added_above_the_cited_code_is_a_caution():
    result = verdict(
        "return size, nil", "\tfor _, a := range args", "\treturn 1, nil\n\tfor _, a := range args"
    )
    assert result.status == VERIFIED
    assert any("return" in c for c in result.cautions)


def test_an_added_panic_above_the_cited_code_is_a_caution():
    result = verdict(
        "return size, nil", "\tfor _, a := range args", '\tpanic("never")\n\tfor _, a := range args'
    )
    assert result.status == VERIFIED
    assert any("panic" in c for c in result.cautions)


def test_statements_in_a_closure_are_separate_from_the_statement_around_them():
    before = """\
    package p

    func Run(ch chan int) {
        go func() {
            ch <- 1
        }()
        wait()
    }
    """
    tree = GoTree({"p.go": before})
    outer = capture("p.go", tree.read("p.go"), 4, 4, tree=tree)
    inner = capture("p.go", tree.read("p.go"), 5, 5, tree=tree)
    after = GoTree({"p.go": tree.read("p.go").replace("ch <- 1", "ch <- 2")})
    assert check(outer, after).status == VERIFIED
    assert check(inner, after).status == CHANGED


# --- following the constants that cited code reads ------------------------------------------


def test_a_constant_read_by_a_cited_condition_in_the_same_file_is_followed():
    anchor, files = cite("size > MaxSize")
    assert any("MaxSize" in key for _, key in anchor.deps)
    changed = {
        **files,
        "app/config.go": files["app/config.go"].replace("MaxSize = 100", "MaxSize = 7"),
    }
    result = check(anchor, GoTree(changed))
    assert result.status == CHANGED
    assert any("MaxSize" in key for _, key in result.lost)


def test_a_constant_in_another_file_of_the_package_is_followed():
    anchor, files = cite("size > MaxSize")
    assert "app/config.go" in {p for p, _ in anchor.deps}
    assert check(anchor, GoTree(files)).status == VERIFIED
    files = {
        **files,
        "app/config.go": files["app/config.go"].replace("MaxSize = 100", "MaxSize = 7"),
    }
    assert check(anchor, GoTree(files)).status == CHANGED


def test_a_constant_that_moved_to_another_file_of_the_package_is_still_followed():
    anchor, files = cite("size > MaxSize")
    moved = files["app/config.go"].replace("\tMaxSize = 100\n", "")
    files = {**files, "app/config.go": moved, "app/size.go": "package app\n\nconst MaxSize = 100\n"}
    assert check(anchor, GoTree(files)).status == VERIFIED
    files["app/size.go"] = "package app\n\nconst MaxSize = 101\n"
    assert check(anchor, GoTree(files)).status == CHANGED


def test_a_deleted_constant_is_outdated():
    anchor, files = cite("size > MaxSize")
    files = {**files, "app/config.go": files["app/config.go"].replace("\tMaxSize = 100\n", "")}
    assert check(anchor, GoTree(files)).status == CHANGED


def test_a_constant_of_an_imported_package_in_the_same_repository_is_followed():
    anchor, files = cite("size > limits.MaxBody")
    assert "limits/limits.go" in {p for p, _ in anchor.deps}
    assert check(anchor, GoTree(files)).status == VERIFIED
    files = {**files, "limits/limits.go": files["limits/limits.go"].replace("1 << 20", "1 << 21")}
    assert check(anchor, GoTree(files)).status == CHANGED


def test_an_import_of_another_module_is_not_followed():
    source = (
        'package p\n\nimport "other.org/lib"\n\nfunc F(n int) bool {\n\treturn n > lib.Max\n}\n'
    )
    tree = GoTree({"go.mod": GO_MOD, "p.go": source})
    anchor = capture("p.go", source, 6, 6, tree=tree)
    assert anchor.deps == []
    assert check(anchor, tree).status == VERIFIED


def test_a_local_variable_with_a_constants_name_is_not_a_read_of_it():
    source = """\
    package p

    const Limit = 10

    func F() int {
        Limit := 3
        return Limit * 2
    }
    """
    tree = GoTree({"p.go": source})
    anchor = capture("p.go", tree.read("p.go"), 7, 7, tree=tree)
    assert anchor.deps == []


def test_a_struct_literal_key_is_not_a_read_of_a_constant():
    source = """\
    package p

    const Timeout = 10

    func New() *S {
        return &S{Timeout: 3}
    }
    """
    tree = GoTree({"p.go": source})
    anchor = capture("p.go", tree.read("p.go"), 6, 6, tree=tree)
    assert anchor.deps == []


def test_a_constant_built_from_another_constant_depends_on_both():
    source = """\
    package p

    const Base = 10
    const Limit = Base * 2

    func F(n int) bool {
        return n > Limit
    }
    """
    tree = GoTree({"p.go": source})
    anchor = capture("p.go", tree.read("p.go"), 7, 7, tree=tree)
    changed = GoTree({"p.go": tree.read("p.go").replace("Base = 10", "Base = 11")})
    assert check(anchor, changed).status == CHANGED


# --- moved code -----------------------------------------------------------------------------


def test_a_function_moved_to_another_file_of_the_package_is_moved():
    anchor, files = cite("func Plain")
    server = files["app/server.go"]
    body = server[server.index("func Plain") :]
    files = {
        **files,
        "app/server.go": server.replace(body, ""),
        "app/plain.go": "package app\n\n" + body,
    }
    result = check(anchor, GoTree(files))
    assert result.status == MOVED
    assert result.path == "app/plain.go"


def test_a_deleted_function_is_missing():
    anchor, files = cite("func Plain")
    server = files["app/server.go"]
    files = {**files, "app/server.go": server[: server.index("func Plain")]}
    assert check(anchor, GoTree(files)).status == MISSING


def test_a_deleted_file_is_missing():
    anchor, files = cite("func Plain")
    files.pop("app/server.go")
    assert check(anchor, GoTree(files)).status == MISSING


# --- files the grammar cannot read ----------------------------------------------------------


def test_a_syntax_error_is_unparsed_not_outdated():
    anchor, files = cite("func Plain")
    broken = files["app/server.go"].replace(
        "func Plain(a, b int) int {", "func Plain(a, b int int {"
    )
    result = check(anchor, GoTree({**files, "app/server.go": broken}))
    assert result.status == UNPARSED
    assert "Go" in result.note or "parsed" in result.note


def test_parse_returns_none_for_a_file_with_a_syntax_error():
    assert golang.parse("package p\n\nfunc (") is None


def test_crlf_files_are_read_like_lf_files():
    anchor, files = cite("func Plain")
    crlf = files["app/server.go"].replace("\n", "\r\n")
    assert check(anchor, GoTree({**files, "app/server.go": crlf})).status == VERIFIED


def test_a_byte_order_mark_is_ignored():
    source = "package p\n\nconst A = 1\n"
    anchor = capture("p.go", source, 3, 3, tree=GoTree({"p.go": source}))
    assert check(anchor, GoTree({"p.go": "﻿" + source})).status == VERIFIED


# --- citing by name, through the store ------------------------------------------------------


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for path, text in base_files().items():
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(textwrap.dedent(text) if path.endswith(".go") else text)
    monkeypatch.setenv("COGNI_ROOT", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize(
    "citation",
    [
        "app/server.go::Server",
        "app/server.go::Server.Handle",
        "app/server.go::Handle",
        "app/server.go::Server.Handle(size)",
        "app/server.go::Reader.Read",
        "app/server.go::Server.Name",
        "app/config.go::MaxSize",
        "app/config.go::Green",
    ],
)
def test_names_can_be_cited(repo, citation):
    memory = Store().remember("a note", [citation])
    assert memory.anchors[0].facts


def test_the_memory_goes_outdated_when_a_cited_condition_changes(repo):
    store = Store()
    row = line_of(textwrap.dedent(SERVER), "size > MaxSize")
    store.remember("Handle rejects bodies over MaxSize", [f"app/server.go:{row}"])
    assert store.recall("rejects")[0].status == VERIFIED
    config = repo / "app" / "config.go"
    config.write_text(config.read_text().replace("MaxSize = 100", "MaxSize = 1"))
    assert store.recall("rejects")[0].status == CHANGED


def test_a_name_that_does_not_exist_is_refused_with_the_known_names(repo):
    with pytest.raises(Exception) as caught:
        Store().remember("x", ["app/server.go::Nope"])
    assert "Server.Handle" in str(caught.value)


def test_the_go_file_is_listed_for_the_package_search(repo):
    from cogni.worktree import WorkTree

    tree = WorkTree(repo)
    assert "limits/limits.go" in tree.code_files("app/server.go")
    assert "go.mod" not in tree.code_files("app/server.go")


def test_a_worktree_follows_a_constant_across_packages(repo):
    store = Store()
    row = line_of(textwrap.dedent(SERVER), "size > limits.MaxBody")
    store.remember("big bodies panic", [f"app/server.go:{row}"])
    memory = store.recall("panic")[0]
    assert memory.status == VERIFIED
    (repo / "limits" / "limits.go").write_text(LIMITS.replace("1 << 20", "1 << 10"))
    assert store.recall("panic")[0].status == CHANGED


def test_looking_for_go_mod_stops_at_the_top_of_an_absolute_path():
    tree = GoTree({"/srv/app/go.mod": GO_MOD})
    assert golang._module_roots(tree, "/srv/app/pkg/x.go") == [("/srv/app", "example.com/app")]
    assert golang._module_roots(tree, "/elsewhere/x.go") == []
    assert golang._module_roots(tree, "x.go") == []
