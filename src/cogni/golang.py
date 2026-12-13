"""The same facts as `evidence.py` records for Python, taken from Go.

Parsing is done by tree-sitter with the optional `tree-sitter-go` grammar
(`pip install 'cogni-memory[go]'`). Without it `parse` returns None, and Cogni says so: a Go
file is then checked as text and the output says "checked as text only" (a memory that was
written with the grammar is reported UNCHECKED instead of being compared as text).

As with Python and TypeScript, formatting, comments and the spelling of literals are ignored,
so `gofmt` changes nothing. Unlike TypeScript, the types of parameters, results and fields are
kept: in Go they are the content of a signature.

The facts, by scope ("" is the package, `T` a type, `F` a function, `T.M` a method):

- package level: `package`, imports, `const` and `var` (iota groups, typed constants, the
  value of each name), types (struct fields with their tags, interface methods and embedded
  types, other type declarations), functions and methods;
- functions: receiver, type parameters, parameters (variadic too) with their types and order,
  results, and every statement with the conditions it runs under (`if`, `for`, `switch`,
  `select` and `case`), the earlier exits that decide whether it runs at all (`return`,
  `break`, `continue`, `goto`, `panic`, `os.Exit`, `log.Fatal`), and the package-level names it
  reads, so that a changed constant is noticed (see `find_constant`).

The keys of these facts are frozen at DETECTOR_LEVEL 5: changing one needs a bump.
"""

from __future__ import annotations

import ast
import contextlib
import posixpath
import re
from typing import Any

from tree_sitter import Language, Node, Parser

from .cache import bounded
from .evidence import MODULE, Parsed, Unit, digest

tree_sitter_go: Any
try:
    import tree_sitter_go
except ImportError:  # the grammar is an optional extra
    tree_sitter_go = None

INSTALL = "pip install 'cogni-memory[go]'"
GO = (".go",)
MISSING_GRAMMAR = f"Go is not parsed here: the optional Go grammar is not installed ({INSTALL})"

_parser: Parser | None = None


def available() -> bool:
    """Is the Go grammar installed?"""
    return tree_sitter_go is not None


def _get_parser() -> Parser | None:
    global _parser
    if _parser is None and tree_sitter_go is not None:
        _parser = Parser(Language(tree_sitter_go.language()))
    return _parser


def cannot_parse(path: str) -> str:
    """Why a Go file could not be read."""
    if not available():
        return f"{path} is Go, which is not parsed here: install the Go grammar ({INSTALL})"
    return (
        f"{path} cannot be parsed (a syntax error, or syntax that Cogni's Go grammar does not "
        "know), so Cogni cannot check the cited code"
    )


PUNCTUATION = {";", ",", "(", ")", "{", "}"}
FUNCTION_VALUES = {"func_literal"}
EXIT_CALLS = {
    "panic",
    "os.Exit",
    "log.Fatal",
    "log.Fatalf",
    "log.Fatalln",
    "log.Panic",
    "log.Panicf",
    "log.Panicln",
}
LEAVING = {
    "return_statement": "return",
    "break_statement": "break",
    "continue_statement": "continue",
    "goto_statement": "goto",
}
STRINGS = {"interpreted_string_literal", "raw_string_literal"}
BODIES = {"block", "expression_case", "type_case", "default_case", "communication_case"}
MAP_LIKE = {"map_type", "slice_type", "array_type", "implicit_length_array_type"}
SIMPLE_BUDGET = 40  # nodes in a `var` initialiser that is still "a simple value"


def _text(node: Node | None) -> str:
    return "" if node is None or node.text is None else node.text.decode("utf-8", "replace")


def _show(node: Node | None) -> str:
    return " ".join(_text(node).split())[:200]


def _kids(node: Node) -> list[Node]:
    return [c for c in node.named_children if c.type != "comment"]


def _fields(node: Node, name: str) -> list[Node]:
    return [c for c in node.children_by_field_name(name) if c.is_named and c.type != "comment"]


def _stmts(node: Node | None) -> list[Node]:
    """The statements of a block or of a `case`."""
    if node is None:
        return []
    lists = [c for c in node.named_children if c.type == "statement_list"]
    if lists:
        return [c for c in lists[0].named_children if c.type != "comment"]
    return _kids(node) if node.type == "block" else []  # older grammars: no statement_list


# ---------------------------------------------------------------------------------------
# What a piece of code means, apart from how it is written


def _go_string(node: Node) -> str:
    text = _text(node)
    if node.type == "raw_string_literal":
        return text[1:-1].replace("\r", "")
    try:
        value = ast.literal_eval(text)
        return value if isinstance(value, str) else text
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return text[1:-1]


def _go_int(text: str) -> str:
    clean = text.replace("_", "").lower()
    try:
        if re.fullmatch(r"0[0-7]+", clean):  # the old octal spelling
            return str(int(clean, 8))
        return str(int(clean, 0))
    except ValueError:
        return clean


def _go_float(text: str) -> str:
    clean = text.replace("_", "").lower()
    try:
        return repr(float.fromhex(clean) if clean.startswith("0x") else float(clean))
    except ValueError:
        return clean


def _is_empty_block(node: Node) -> bool:
    return node.type == "block" and not _stmts(node)


def _canonical(node: Node, out: list[str], elide: bool = False) -> None:
    kind = node.type
    if kind == "comment":
        return
    if (
        elide
        and kind == "block"
        and node.parent is not None
        and node.parent.type in FUNCTION_VALUES
    ):
        out.append("{...}")  # its statements are separate facts
        return
    if kind in ("parenthesized_expression", "parenthesized_type"):
        inner = _kids(node)
        if inner:
            _canonical(inner[0], out, elide)
            return
    if kind == "interface_type" and not _kids(node):  # `interface{}` is `any`
        out.append("type_identifier:any")
        return
    if kind in STRINGS:  # `a` and "a" are the same value
        out.append("str:" + repr(_go_string(node)))
        return
    if kind == "int_literal":  # 10_000 is 10000, 0x10 is 16
        out.append("int:" + _go_int(_text(node)))
        return
    if kind == "float_literal":
        out.append("float:" + _go_float(_text(node)))
        return
    if not node.is_named:
        if kind not in PUNCTUATION:
            out.append(kind)
        return
    if node.child_count == 0:
        out.append(f"{kind}:{_text(node)}")
        return
    out.append(kind + "(")
    for child in node.children:
        _canonical(child, out, elide)
    out.append(")")


def mark(*nodes: Node | None, elide: bool = False) -> str:
    out: list[str] = []
    for node in nodes:
        if node is not None:
            _canonical(node, out, elide)
        out.append("|")
    return "#" + digest(" ".join(out))


def _is_closure_body(node: Node) -> bool:
    return node.type == "block" and node.parent is not None and node.parent.type in FUNCTION_VALUES


def _closure_bodies(node: Node) -> list[Node]:
    found, stack = [], [node]
    while stack:
        current = stack.pop()
        if _is_closure_body(current):
            found.append(current)
        else:
            stack.extend(current.named_children)
    return sorted(found, key=lambda n: n.start_byte)


def _call_name(node: Node | None) -> str:
    """`os.Exit` for `os.Exit(1)`, `panic` for `panic("x")`; empty if it is neither."""
    if node is None or node.type != "call_expression":
        return ""
    function = node.child_by_field_name("function")
    if function is None:
        return ""
    if function.type == "identifier":
        return _text(function)
    if function.type == "selector_expression":
        owner = function.child_by_field_name("operand")
        field = function.child_by_field_name("field")
        if owner is not None and owner.type == "identifier":
            return f"{_text(owner)}.{_text(field)}"
    return ""


def _statement_call(node: Node) -> str:
    kids = _kids(node)
    if node.type == "expression_statement" and kids:
        return _call_name(kids[0])
    return ""


def _is_exit(node: Node | None) -> str:
    """The word for a statement that always leaves the function or loop, else empty."""
    if node is None:
        return ""
    if node.type in LEAVING:
        return LEAVING[node.type]
    name = _statement_call(node)
    return name if name in EXIT_CALLS else ""


def _block_exits(block: Node | None) -> bool:
    """Does control always leave? Then `else` after it is only a matter of style."""
    if block is None:
        return False
    stmts = _stmts(block)
    return bool(stmts) and bool(_is_exit(stmts[-1]))


def _is_simple(node: Node | None, budget: list[int] | None = None) -> bool:
    """A value that is data, not behaviour: literals, names, `pkg.Name`, `errors.New("x")`,
    and small composite literals of those. Package variables with such a value are followed."""
    budget = [SIMPLE_BUDGET] if budget is None else budget
    budget[0] -= 1
    if node is None or budget[0] < 0:
        return False
    kind = node.type
    if kind in STRINGS or kind in (
        "int_literal",
        "float_literal",
        "imaginary_literal",
        "rune_literal",
        "true",
        "false",
        "nil",
        "iota",
        "identifier",
        "type_identifier",
        "field_identifier",
        "package_identifier",
    ):
        return True
    if kind in ("parenthesized_expression", "unary_expression", "binary_expression"):
        return all(_is_simple(c, budget) for c in _kids(node))
    if kind == "selector_expression":
        return all(_is_simple(c, budget) for c in _kids(node))
    if kind == "expression_list":
        return all(_is_simple(c, budget) for c in _kids(node))
    if kind == "call_expression":
        if _call_name(node) not in ("errors.New", "fmt.Errorf"):
            return False
        args = node.child_by_field_name("arguments")
        return args is not None and all(_is_simple(c, budget) for c in _kids(args))
    if kind in ("composite_literal", "literal_value", "literal_element", "keyed_element"):
        return all(_is_simple(c, budget) for c in _kids(node))
    return kind in ("slice_type", "array_type", "map_type", "qualified_type", "pointer_type")


# ---------------------------------------------------------------------------------------


class _Collector:
    def __init__(self) -> None:
        self.units: list[Unit] = []
        self.scopes: dict[str, tuple[int, int]] = {}
        self.guards: tuple[str, ...] = ()
        self.exits: tuple[str, ...] = ()  # earlier checks that can leave the function
        self.constants: dict[str, str] = {}
        self.imports: dict[str, tuple[int, str, str]] = {}
        self.readable: dict[str, str] = {}
        self.layout: dict[tuple[str, str], list[tuple[str, ...]]] = {}
        self.local: set[str] = set()  # names declared inside the function being read

    # -- bookkeeping ---------------------------------------------------------

    def add(
        self,
        scope: str,
        node: Node,
        key: str,
        show: str,
        end: Node | None = None,
        refs: tuple[str, ...] = (),
    ) -> None:
        first = node.start_point.row + 1
        last = max(first, (end or node).end_point.row + 1)
        self.units.append(Unit(scope, first, last, key, refs, self.guards, show, exits=self.exits))

    def scope(self, parent: str, name: str, node: Node) -> str:
        full = f"{parent}.{name}" if parent else name
        first, last = node.start_point.row + 1, node.end_point.row + 1
        if full in self.scopes:  # `init` may be declared more than once: widen the span
            a, b = self.scopes[full]
            first, last = min(a, first), max(b, last)
        self.scopes[full] = (first, last)
        return full

    def header(self, scope: str, node: Node, key: str) -> None:
        row = node.start_point.row + 1
        self.units.append(Unit(scope, row, row, key, show=key))

    def refs(self, *nodes: Node | None, elide: bool = False) -> tuple[str, ...]:
        """Names that are read and could be package-level constants or variables:
        `Name` (unless the function declares a local of that name) and `pkg.Name`."""
        names: set[str] = set()
        stack = [n for n in nodes if n is not None]
        while stack:
            node = stack.pop()
            if elide and _is_closure_body(node):
                continue
            if node.type == "identifier":
                name = _text(node)
                if name not in self.local:
                    names.add(name)
            elif node.type == "selector_expression":
                owner = node.child_by_field_name("operand")
                if (
                    owner is not None
                    and owner.type == "identifier"
                    and _text(owner) in self.imports
                    and _text(owner) not in self.local
                ):
                    names.add(f"{_text(owner)}.{_text(node.child_by_field_name('field'))}")
                    continue
            elif node.type == "keyed_element":
                key = node.named_children[0] if node.named_children else None
                if key is not None and _skip_key(node):
                    stack.extend(c for c in node.named_children if c != key)
                    continue
            stack.extend(node.named_children)
        names.discard("iota")
        return tuple(sorted(names))

    # -- statements ----------------------------------------------------------

    def plain(self, scope: str, node: Node, value: Node, prefix: str = "", show: str = "") -> None:
        """An ordinary statement. Closures written inside it are read separately, so a change
        in one does not alter the statement around it."""
        key = prefix + mark(value, elide=True)
        self.add(scope, node, key, show or _show(node), refs=self.refs(value, elide=True))
        for number, body in enumerate(_closure_bodies(value)):
            label = f"inside a closure {number} of {mark(value, elide=True)}"
            self.readable[label] = f"a closure in `{_show(value)[:60]}`"
            outer, exits = self.guards, self.exits
            self.guards, self.exits = outer + (label,), ()
            self.statements(_stmts(body), scope)
            self.guards, self.exits = outer, exits

    def guarded(self, guard: str, node: Node | None, scope: str) -> None:
        if node is None:
            return
        outer = self.guards
        self.guards = outer + (guard,)
        if node.type in BODIES:
            self.statements(_stmts(node), scope)
        else:
            self.statement(node, scope)
        self.guards = outer

    def statements(self, nodes: list[Node], scope: str) -> None:
        outer = self.exits
        for node in nodes:
            self.statement(node, scope)
            self.exits += self.leaves(node)
        self.exits = outer

    def leaves(self, node: Node) -> tuple[str, ...]:
        """Checks that decide whether the statements after this one run at all."""
        word = _is_exit(node)
        if word:  # not inside an `if`: nothing after it in this block runs
            key = f"~{word}"
            self.readable[key] = (
                f"an unconditional `{word}` now comes before it, so it may never run"
            )
            return (key,)
        if node.type != "if_statement":
            return ()
        found: tuple[str, ...] = ()
        if _block_exits(node.child_by_field_name("consequence")):
            init, test = (
                node.child_by_field_name("initializer"),
                node.child_by_field_name("condition"),
            )
            found = (f"if {mark(init, test)}",)
        other = node.child_by_field_name("alternative")
        if other is not None and other.type == "if_statement":
            found += self.leaves(other)
        return found

    def statement(self, node: Node, scope: str) -> None:
        kind = node.type
        if kind == "comment":
            return
        if kind == "block":
            self.statements(_stmts(node), scope)
        elif kind == "if_statement":
            self.if_(node, scope)
        elif kind == "for_statement":
            self.for_(node, scope)
        elif kind in ("expression_switch_statement", "type_switch_statement"):
            self.switch(node, scope)
        elif kind == "select_statement":
            self.select(node, scope)
        elif kind == "labeled_statement":
            for child in _kids(node):
                if child.type != "label_name":
                    self.statement(child, scope)
        elif kind in ("go_statement", "defer_statement"):
            self.plain(scope, node, node, f"{kind.split('_')[0]} ")
        elif kind in ("empty_statement", "label_name"):
            return
        else:
            self.plain(scope, node, node)

    def if_(self, node: Node, scope: str) -> None:
        init = node.child_by_field_name("initializer")
        test = node.child_by_field_name("condition")
        key = f"if {mark(init, test)}"
        self.add(scope, node, key, f"if {_show(test)}", test, self.refs(init, test))
        consequence = node.child_by_field_name("consequence")
        self.guarded(key, consequence, scope)
        other = node.child_by_field_name("alternative")
        if other is None:
            return
        if _block_exits(consequence):  # what follows an exiting `if` runs under no new condition
            self.guarded_flat(other, scope)
        else:
            self.guarded(f"else of {key}", other, scope)

    def guarded_flat(self, node: Node, scope: str) -> None:
        if node.type in BODIES:
            self.statements(_stmts(node), scope)
        else:
            self.statement(node, scope)

    def for_(self, node: Node, scope: str) -> None:
        body = node.child_by_field_name("body")
        head = [c for c in _kids(node) if c != body]
        key = f"for {mark(*head)}"
        show = " ".join(_show(c) for c in head)
        last = head[-1] if head else node
        self.add(scope, node, key, f"for {show}".strip(), last, self.refs(*head))
        self.readable[key] = f"for {show}".strip()
        self.guarded(key, body, scope)

    def switch(self, node: Node, scope: str) -> None:
        init = node.child_by_field_name("initializer")
        value = node.child_by_field_name("value")
        alias = node.child_by_field_name("alias")
        head = mark(init, alias, value)
        word = "typeswitch" if node.type == "type_switch_statement" else "switch"
        self.add(
            scope,
            node,
            f"{word} {head}",
            f"{word} {_show(value)}",
            value or init or node,
            self.refs(init, value),
        )
        for case in _kids(node):
            if case.type not in ("expression_case", "type_case", "default_case"):
                continue
            tests = [c for c in _fields(case, "value") + _fields(case, "type")]
            if case.type == "default_case":
                key, show = f"default of {head}", "default"
            else:
                key = f"case {mark(init, alias, value, *tests)}"
                show = "case " + ", ".join(_show(t) for t in tests)
            self.add(
                scope, case, key, show, tests[-1] if tests else case.child(0), self.refs(*tests)
            )
            self.readable[key] = show
            self.guarded(key, case, scope)

    def select(self, node: Node, scope: str) -> None:
        self.add(scope, node, "select", "select", node.child(0))
        for case in _kids(node):
            if case.type not in ("communication_case", "default_case"):
                continue
            comm = case.child_by_field_name("communication")
            key = f"comm {mark(comm)}" if comm is not None else "default of select"
            show = f"case {_show(comm)}" if comm is not None else "default"
            self.add(scope, case, key, show, comm or case.child(0), self.refs(comm))
            self.readable[key] = show
            self.guarded(key, case, scope)

    # -- declarations --------------------------------------------------------

    def source_file(self, root: Node) -> None:
        for node in _kids(root):  # imports first: `pkg.Name` is only a constant if pkg is one
            if node.type == "import_declaration":
                self.import_(node)
        for node in _kids(root):
            kind = node.type
            if kind == "package_clause":
                name = _text(node.named_children[0]) if node.named_children else ""
                self.add(MODULE, node, f"package {name}", f"package {name}")
            elif kind == "import_declaration":
                continue
            elif kind == "const_declaration":
                self.const_declaration(node)
            elif kind == "var_declaration":
                self.var_declaration(node)
            elif kind == "type_declaration":
                for spec in _kids(node):
                    if spec.type in ("type_spec", "type_alias"):
                        self.type_spec(spec)
            elif kind in ("function_declaration", "method_declaration"):
                self.function(node)
            else:
                self.plain(MODULE, node, node)

    def import_(self, node: Node) -> None:
        specs = []
        for child in _kids(node):
            specs += _kids(child) if child.type == "import_spec_list" else [child]
        for spec in specs:
            if spec.type != "import_spec":
                continue
            path_node = spec.child_by_field_name("path")
            alias = _text(spec.child_by_field_name("name"))
            path = _go_string(path_node) if path_node is not None else ""
            local = alias or _package_name(path)
            self.add(MODULE, spec, f"import {alias} {path}".replace("  ", " "), f"import {path}")
            if local and local not in ("_", "."):
                self.imports[local] = (0, path, "")

    def const_declaration(self, node: Node) -> None:
        last_type: Node | None = None
        last_values: list[Node] = []
        repeated = False
        for index, spec in enumerate(s for s in _kids(node) if s.type == "const_spec"):
            names = _fields(spec, "name")
            type_node = spec.child_by_field_name("type")
            value_list = spec.child_by_field_name("value")
            values = _kids(value_list) if value_list is not None else []
            if values:
                last_type, last_values, repeated = type_node, values, False
            else:  # the line above repeats, with the next iota
                type_node, values, repeated = last_type, last_values, True
            for position, name in enumerate(names):
                if _text(name) == "_" or position >= len(values):
                    continue
                expr = values[position]
                uses_iota = any(n.type == "iota" for n in _walk(expr))
                key_value = mark(type_node, expr) + (f"+iota{index}" if uses_iota else "")
                label = _text(name)
                key = f"{label} = {key_value}"
                typed = f" {_show(type_node)}" if type_node is not None else ""
                tail = f" (iota = {index})" if uses_iota else ""
                again = "the line above repeats: " if repeated else ""
                show = f"{label}{typed} = {again}{_show(expr)}{tail}"
                self.add(MODULE, spec, key, show, refs=self.refs(expr))
                # `const` is a fact: a `var` can be assigned later. A `var` that becomes a
                # `const` with the same value is not a change.
                self.add(MODULE, spec, f"const {label}", f"const {label}", end=name)
                self.constants[label] = key

    def var_declaration(self, node: Node) -> None:
        for spec in _kids(node):
            if spec.type != "var_spec":
                continue
            names = _fields(spec, "name")
            type_node = spec.child_by_field_name("type")
            value_list = spec.child_by_field_name("value")
            values = _kids(value_list) if value_list is not None else []
            if values and len(values) != len(names):  # `a, b := f()`: one fact for the group
                key = f"{','.join(_text(n) for n in names)} = {mark(type_node, value_list)}"
                self.add(MODULE, spec, key, _show(spec), refs=self.refs(value_list))
                continue
            for position, name in enumerate(names):
                if _text(name) == "_":
                    continue
                value = values[position] if values else None
                key = f"{_text(name)} = {mark(type_node, value)}"
                typed = f" {_show(type_node)}" if type_node is not None else ""
                show = f"var {_text(name)}{typed}" + (f" = {_show(value)}" if value else "")
                self.add(MODULE, spec, key, show, refs=self.refs(value))
                if value is None or _is_simple(value):
                    self.constants.setdefault(_text(name), key)

    def type_spec(self, spec: Node) -> None:
        name = _text(spec.child_by_field_name("name"))
        scope = self.scope(MODULE, name, spec)
        body = spec.child_by_field_name("type")
        params = spec.child_by_field_name("type_parameters")
        if params is not None:
            self.add(scope, params, f"tparams {mark(params)}", f"[{_show(params)[1:-1]}]")
        if body is not None and body.type == "struct_type":
            self.header(scope, spec, "struct")
            self.struct(scope, body)
        elif body is not None and body.type == "interface_type":
            self.header(scope, spec, "interface")
            self.interface(scope, body)
        else:
            alias = "alias " if spec.type == "type_alias" else ""
            self.add(scope, spec, f"typedef {mark(body)}", f"type {name} {alias}{_show(body)}")

    def struct(self, scope: str, body: Node) -> None:
        for declaration in _kids(body):
            for item in _kids(declaration):
                if item.type == "field_declaration":
                    self.field(scope, item)

    def field(self, scope: str, item: Node) -> None:
        names = _fields(item, "name")
        type_node = item.child_by_field_name("type")
        tag = item.child_by_field_name("tag")
        tag_text = _go_string(tag) if tag is not None else ""
        shown = _show(type_node) + (f" `{tag_text}`" if tag is not None else "")
        if not names:  # an embedded type: its name is the type's name
            label = _embedded_name(type_node)
            star = "*" if any(c.type == "*" for c in item.children) else ""  # `*Base`
            self.add(
                scope,
                item,
                f"{label} = {star}{mark(type_node)}|{digest(tag_text)}",
                f"{label} (embedded {star}{shown})",
            )
            return
        for name in names:
            label = _text(name)
            key = f"{label} = {mark(type_node)}|{digest(tag_text)}"
            self.add(scope, item, key, f"{label} {shown}")

    def interface(self, scope: str, body: Node) -> None:
        for item in _kids(body):
            if item.type == "method_elem":
                name = _text(item.child_by_field_name("name"))
                inner = self.scope(scope, name, item)
                signature = [
                    item.child_by_field_name("parameters"),
                    item.child_by_field_name("result"),
                ]
                shown = f"{name}{_show(signature[0])} {_show(signature[1])}".strip()
                self.add(inner, item, f"signature {mark(*signature)}", shown)
            else:  # an embedded interface, or a union of types for generics
                self.add(scope, item, f"embed {mark(item)}", _show(item))

    # -- functions -----------------------------------------------------------

    def function(self, node: Node) -> None:
        name = _text(node.child_by_field_name("name"))
        receiver = node.child_by_field_name("receiver")
        type_node = None
        if receiver is not None:
            declared = [c for c in _kids(receiver) if c.type == "parameter_declaration"]
            type_node = declared[0].child_by_field_name("type") if declared else None
        owner = _embedded_name(type_node) if type_node is not None else ""
        scope = self.scope(MODULE, f"{owner}.{name}" if owner else name, node)
        self.header(scope, node, "def")
        if type_node is not None:
            self.add(scope, type_node, f"recv {mark(type_node)}", f"receiver {_show(type_node)}")
        type_params = node.child_by_field_name("type_parameters")
        if type_params is not None:
            self.add(
                scope, type_params, f"tparams {mark(type_params)}", f"[{_show(type_params)[1:-1]}]"
            )
        self.local = _locals(node)
        parameters = node.child_by_field_name("parameters")
        self.parameters(scope, parameters)
        self.results(scope, node.child_by_field_name("result"))
        body = node.child_by_field_name("body")
        if body is not None:
            outer = self.guards, self.exits
            self.guards, self.exits = (), ()
            self.statements(_stmts(body), scope)
            self.guards, self.exits = outer
        self.local = set()

    def parameters(self, scope: str, parameters: Node | None) -> None:
        if parameters is None:
            return
        named: list[tuple[Node, str]] = []
        position = 0
        for item in _kids(parameters):
            if item.type not in ("parameter_declaration", "variadic_parameter_declaration"):
                continue
            variadic = item.type == "variadic_parameter_declaration"
            type_node = item.child_by_field_name("type")
            shown = ("..." if variadic else "") + _show(type_node)
            names: list[Node | None] = [*_fields(item, "name")] or [None]
            for name in names:
                label = _text(name) if name is not None else f"${position}"
                position += 1
                word = "vararg" if variadic else "param"
                key = f"{word} {label}={mark(type_node)}"
                self.add(scope, item, key, f"{label} {shown}")
                named.append((item, label))
        for i, (first, a) in enumerate(named[:12]):
            for second, b in named[i + 1 : 12]:
                start, end = first.start_point.row + 1, second.end_point.row + 1
                self.units.append(
                    Unit(
                        scope,
                        start,
                        end,
                        f"order {a} {b}",
                        show=f"{a} comes before {b}",
                        whole=True,
                    )
                )

    def results(self, scope: str, result: Node | None) -> None:
        if result is None:
            return
        if result.type != "parameter_list":  # one unnamed result
            self.add(scope, result, f"result 0={mark(result)}", f"result {_show(result)}")
            return
        position = 0
        for item in _kids(result):
            if item.type not in ("parameter_declaration", "variadic_parameter_declaration"):
                continue
            type_node = item.child_by_field_name("type")
            names: list[Node | None] = [*_fields(item, "name")] or [None]
            for name in names:
                label = _text(name)
                shown = f"{label} {_show(type_node)}".strip()
                self.add(
                    scope, item, f"result {position}={mark(name, type_node)}", f"result {shown}"
                )
                position += 1


# ---------------------------------------------------------------------------------------


def _walk(node: Node):
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(current.children)


def _skip_key(keyed: Node) -> bool:
    """`Name:` in `T{Name: 1}` is a field, not a read of a package-level `Name`. A map or slice
    literal does read its keys; so does one with no stated type (it may be either)."""
    literal = keyed.parent.parent if keyed.parent is not None else None
    if literal is None or literal.type != "composite_literal":
        return False
    literal_type = literal.child_by_field_name("type")
    return literal_type is not None and literal_type.type not in MAP_LIKE


def _embedded_name(type_node: Node | None) -> str:
    """`*pkg.Name[T]` is embedded as `Name`; the receiver `*Server` is `Server`."""
    node = type_node
    while node is not None:
        if node.type == "pointer_type" or node.type == "parenthesized_type":
            inner = _kids(node)
            node = inner[0] if inner else None
        elif node.type == "generic_type":
            node = node.child_by_field_name("type")
        elif node.type == "qualified_type":
            return _text(node.child_by_field_name("name"))
        else:
            break
    return _text(node)


def _package_name(path: str) -> str:
    """The name a file usually gives an import: the last element, but not a `/v2` suffix."""
    parts = [p for p in path.split("/") if p]
    if len(parts) > 1 and re.fullmatch(r"v\d+", parts[-1]):
        parts = parts[:-1]
    name = parts[-1] if parts else ""
    return re.sub(r"[^A-Za-z0-9_]", "_", name) if name else ""


def _locals(function: Node) -> set[str]:
    """Names that the function declares itself: its parameters and results, `:=`, `var`,
    `const`, `range` variables, type switch bindings. A read of one is not a read of a
    package-level name of the same spelling."""
    names: set[str] = set()
    for node in _walk(function):
        kind = node.type
        if kind in ("parameter_declaration", "variadic_parameter_declaration"):
            names.update(_text(n) for n in _fields(node, "name"))
        elif kind in ("short_var_declaration", "range_clause", "receive_statement"):
            left = node.child_by_field_name("left")
            if left is not None:
                names.update(_text(n) for n in _kids(left) if n.type == "identifier")
        elif kind in ("var_spec", "const_spec"):
            names.update(_text(n) for n in _fields(node, "name"))
        elif kind == "type_switch_statement":
            alias = node.child_by_field_name("alias")
            if alias is not None:
                names.update(_text(n) for n in _kids(alias) if n.type == "identifier")
        elif kind in ("type_spec", "type_alias"):
            names.add(_text(node.child_by_field_name("name")))
    names.discard("_")
    return names


@bounded()
def parse(source: str) -> Parsed | None:
    """Parse Go source; None if the grammar is not installed or cannot read all of it."""
    parser = _get_parser()
    if parser is None:
        return None
    clean = source.removeprefix("﻿").replace("\r\n", "\n").replace("\r", "\n")
    tree = parser.parse(clean.encode("utf-8", "replace"))
    if tree.root_node.has_error:
        return None
    collector = _Collector()
    try:
        collector.source_file(tree.root_node)
    except RecursionError:
        return None
    parsed = Parsed(
        collector.units,
        collector.scopes,
        constants=collector.constants,
        imports=collector.imports,
    )
    parsed.layout = collector.layout
    parsed.readable = {u.key: u.show for u in collector.units} | collector.readable
    return parsed


# ---------------------------------------------------------------------------------------
# Following a name to where it is defined: the same package, or an imported package of the
# same repository.


def _package_of(parsed: Parsed) -> str:
    return next(
        (u.key.removeprefix("package ") for u in parsed.units if u.key.startswith("package ")), ""
    )


def _directory_files(tree: Any, path: str, directory: str) -> list[str]:
    """The `.go` files of one folder, as the tree lists them."""
    index = getattr(tree, "_go_folders", None)
    if index is None:
        index = {}
        for candidate in tree.code_files(path if path.endswith(".go") else "x.go"):
            index.setdefault(posixpath.dirname(candidate), []).append(candidate)
        with contextlib.suppress(AttributeError):  # a tree that takes none: recompute each time
            tree._go_folders = index
    return sorted(index.get(directory, []))


def _in_package(tree: Any, path: str, directory: str, name: str, files: list[str]):
    """Where `name` is declared among the non-test files of a folder (or all of them, when
    the citing file is itself a test)."""
    tests = path.endswith("_test.go")
    for candidate in files:
        if candidate == path or (candidate.endswith("_test.go") and not tests):
            continue
        source = tree.read(candidate)
        other = None if source is None else parse(source)
        if other is not None and name in other.constants:
            return candidate, other.constants[name], other
    return None


def _module_roots(tree: Any, path: str) -> list[tuple[str, str]]:
    """(folder, module path) of each go.mod above `path`, nearest first."""
    found = []
    folder = posixpath.dirname(path)
    while True:
        text = tree.read(posixpath.join(folder, "go.mod") if folder else "go.mod")
        if text is not None:
            match = re.search(r"^\s*module\s+(\S+)", text, re.M)
            if match:
                found.append((folder, match.group(1).strip('"')))
        parent = posixpath.dirname(folder)
        if parent == folder:  # "" for a relative path, "/" for an absolute one
            return found
        folder = parent


def import_directory(tree: Any, path: str, import_path: str) -> str | None:
    """The folder in this repository that `import "<import_path>"` means, if it is ours."""
    for folder, module in _module_roots(tree, path):
        if import_path == module or import_path.startswith(module + "/"):
            relative = import_path[len(module) :].strip("/")
            target = posixpath.normpath(posixpath.join(folder, relative)) if relative else folder
            target = "" if target == "." else target
            if _directory_files(tree, path, target):
                return target
    return None


def find_constant(
    tree: Any, path: str, parsed: Parsed, name: str, scope: str = MODULE, hops: int = 3
):
    """Where a name read by the code at `path` is defined: (path, fact key), or None.

    A plain name is looked for in this file, then in the other files of the same package
    (the same folder). `pkg.Name` is followed through an import of this repository's own
    packages, found through `go.mod`; other imports are not followed."""
    if "." in name:
        owner, _, attr = name.partition(".")
        if owner not in parsed.imports:
            return None
        directory = import_directory(tree, path, parsed.imports[owner][1])
        if directory is None:
            return None
        files = _directory_files(tree, path, directory)
        return _first_exported(tree, files, attr)
    if name in parsed.constants:
        return path, parsed.constants[name]
    directory = posixpath.dirname(path)
    found = _in_package(tree, path, directory, name, _directory_files(tree, path, directory))
    if found is None:
        return None
    sibling, key, other = found
    if _package_of(other) != _package_of(parsed):  # `x_test` beside `x`, or a second package
        return None
    return sibling, key


def _first_exported(tree: Any, files: list[str], name: str):
    for candidate in files:
        if candidate.endswith("_test.go"):
            continue
        source = tree.read(candidate)
        other = None if source is None else parse(source)
        if other is not None and name in other.constants:
            return candidate, other.constants[name]
    return None
