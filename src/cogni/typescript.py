"""The same facts as `evidence.py` records for Python, taken from TypeScript and JavaScript.

Parsing is done by tree-sitter. As with Python, formatting, comments, quote style
and type annotations on code are ignored. Inside `interface`, `type` and `enum`
declarations the types *are* the content, so there they are kept.

JavaScript (`.js .jsx .mjs .cjs`) is read with the TSX grammar, which accepts it all
(JSX included) and gives the same node names, so one collector serves both. With `js=True`
the collector also understands CommonJS: `module.exports = ...`, `exports.x = ...`,
`Foo.prototype.m = function () {}` and `require()`.
"""

from __future__ import annotations

import re
from contextvars import ContextVar

import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

from .cache import bounded
from .evidence import MODULE, Parsed, Unit, digest, is_constant_name

_TS = Parser(Language(tree_sitter_typescript.language_typescript()))
_TSX = Parser(Language(tree_sitter_typescript.language_tsx()))

# Nodes that only say something about types, or nothing at all.
NOISE = {
    "comment",
    "type_annotation",
    "type_arguments",
    "type_parameters",
    "accessibility_modifier",
    "override_modifier",
}
PUNCTUATION = {";", ",", "(", ")", "{", "}"}
# `x as T`, `x!`, `x satisfies T`, `(x)`: the value is still just x.
WRAPPERS = {
    "as_expression",
    "satisfies_expression",
    "non_null_expression",
    "parenthesized_expression",
    "type_assertion",
}
FUNCTION_VALUES = {"arrow_function", "function_expression", "generator_function"}
KINDLESS = FUNCTION_VALUES | {"class"}  # `const f = () => ...` may become `function f() {}`
LITERALS = {"string", "number", "true", "false", "null", "template_string", "regex"}


def _text(node: Node | None) -> str:
    return "" if node is None or node.text is None else node.text.decode("utf-8", "replace")


def _show(node: Node | None) -> str:
    return " ".join(_text(node).split())[:200]


def _kids(node: Node) -> list[Node]:
    return [c for c in node.named_children if c.type != "comment"]


def _unwrap(node: Node | None) -> Node | None:
    while node is not None and node.type in WRAPPERS:
        kids = _kids(node)
        if not kids:
            break
        node = kids[-1] if node.type == "type_assertion" else kids[0]
    return node


def _only_returns(body: Node) -> Node | None:
    """The value, if a block does nothing but `return value`."""
    kids = _kids(body)
    if body.type == "statement_block" and len(kids) == 1 and kids[0].type == "return_statement":
        value = _kids(kids[0])
        return value[0] if value else None
    return None


def _is_callback_body(node: Node) -> bool:
    return (
        node.type == "statement_block"
        and node.parent is not None
        and node.parent.type in FUNCTION_VALUES | {"method_definition"}
        # `x => { return y }` is read like `x => y`
        and not (node.parent.type == "arrow_function" and _only_returns(node) is not None)
    )


def _plain_parameters(node: Node) -> list[str] | None:
    """Names, if every parameter is just a name (types and brackets aside)."""
    names = []
    for item in _kids(node):
        parts = [c for c in _kids(item) if c.type not in NOISE]
        if item.type != "required_parameter" or [c.type for c in parts] != ["identifier"]:
            return None
        names.append(_text(parts[0]))
    return names


# Set while reading a file for an anchor written before DETECTOR_LEVEL 5 (see below).
_BEFORE_V5: ContextVar[bool] = ContextVar("cogni_before_v5", default=False)


def _is_empty_expression(node: Node) -> bool:
    """`{/* a comment */}` or `{}` between JSX children: it renders nothing."""
    return node.type == "jsx_expression" and all(c.type == "comment" for c in node.named_children)


def _canonical(node: Node, keep_types: bool, out: list[str], elide: bool = False) -> None:
    before_v5 = _BEFORE_V5.get()
    if not before_v5 and _is_empty_expression(node):
        return
    if elide and _is_callback_body(node):
        out.append("{...}")  # its statements are separate facts
        return
    kind = node.type
    if kind == "comment" or (kind in NOISE and not keep_types):
        return
    if kind in WRAPPERS and not keep_types:
        inner = _unwrap(node)
        if inner is not None and inner != node:
            _canonical(inner, keep_types, out, elide)
            return
    if kind == "string":  # 'a' and "a" are the same value
        out.append("str:" + "".join(_text(c) for c in node.named_children))
        return
    if kind == "number":  # 10_000 is 10000
        out.append("number:" + _text(node).replace("_", ""))
        return
    if kind == "jsx_text":  # re-wrapping a line of text changes nothing
        words = _text(node).split()
        if before_v5:
            if words:
                out.append("text:" + " ".join(words))
        else:  # one word at a time, so that a comment between two words changes nothing
            out.extend("text:" + word for word in words)
        return
    if kind in ("union_type", "intersection_type"):  # a leading `|` is layout
        out.append(kind + "(")
        stack = list(reversed(_kids(node)))
        while stack:
            child = stack.pop()
            if child.type == kind:
                stack.extend(reversed(_kids(child)))
            else:
                _canonical(child, keep_types, out, elide)
        out.append(")")
        return
    if kind == "formal_parameters" and not keep_types:
        names = _plain_parameters(node)
        if names is not None:
            out.append(f"params:{','.join(names)}")
            return
    if not node.is_named:
        if kind not in PUNCTUATION:
            out.append(kind)
        return
    if node.child_count == 0:
        out.append(f"{kind}:{_text(node)}")
        return
    out.append(kind + "(")
    for index, child in enumerate(node.children):
        field_name = node.field_name_for_child(index)
        if kind == "arrow_function" and field_name == "parameter":  # x => ...
            out.append(f"params:{_text(child)}")
            continue
        if kind == "arrow_function" and field_name == "body":
            value = _only_returns(child)
            child = child if value is None else value
        if kind == "pair" and field_name == "key" and child.type == "string":
            name = _string(child)
            if name.isidentifier():  # { "a": 1 } is { a: 1 }
                out.append(f"property_identifier:{name}")
                continue
        _canonical(child, keep_types, out, elide)
    out.append(")")


def mark(*nodes: Node | None, keep_types: bool = False, elide: bool = False) -> str:
    out: list[str] = []
    for node in nodes:
        if node is not None:
            _canonical(node, keep_types, out, elide)
        out.append("|")
    return "#" + digest(" ".join(out))


def _refs(*nodes: Node | None, elide: bool = False) -> tuple[str, ...]:
    """Names that are read. Only module constants among them end up mattering."""
    names: set[str] = set()
    stack = [n for n in nodes if n is not None]
    while stack:
        node = stack.pop()
        if elide and _is_callback_body(node):
            continue
        if node.type in ("identifier", "shorthand_property_identifier"):
            names.add(_text(node))
        elif node.type == "member_expression":
            owner = node.child_by_field_name("object")
            attr = _text(node.child_by_field_name("property"))
            if (
                owner is not None
                and owner.type in ("this", "identifier")
                and (is_constant_name(attr))
            ):
                names.add(f"{'self' if owner.type == 'this' else _text(owner)}.{attr}")
        if node.type not in NOISE and node.type != "identifier":
            stack.extend(node.named_children)
    return tuple(sorted(names))


def _callback_bodies(node: Node) -> list[Node]:
    found, stack = [], [node]
    while stack:
        current = stack.pop()
        if _is_callback_body(current):
            found.append(current)
        else:
            stack.extend(current.named_children)
    return sorted(found, key=lambda n: n.start_byte)


def _nested_name(body: Node) -> str:
    function = body.parent
    if function is None:
        return "a nested function"
    name = function.child_by_field_name("name")
    parent = function.parent
    if name is None and parent is not None and parent.type == "pair":
        name = parent.child_by_field_name("key")
    return "a nested function" if name is None else _string(name)


def _rethrows(handler: Node) -> bool:
    """`catch (e) { ...; throw e }` does not swallow anything."""
    param = _text(handler.child_by_field_name("parameter"))
    body = handler.child_by_field_name("body")
    last = _kids(body)[-1] if body is not None and _kids(body) else None
    return (
        bool(param)
        and last is not None
        and last.type == "throw_statement"
        and [_text(c) for c in _kids(last)] == [param]
    )


def _exits(node: Node | None) -> bool:
    """Does control always leave? Then `else` after it is only a matter of style."""
    if node is not None and node.type == "statement_block":
        node = _kids(node)[-1] if _kids(node) else None
    leaving = ("return_statement", "throw_statement", "continue_statement", "break_statement")
    return node is not None and node.type in leaving


LEAVING = {
    "return_statement": "return",
    "throw_statement": "throw",
    "break_statement": "break",
    "continue_statement": "continue",
}


def _swallows(handler: Node) -> bool:
    """A `catch` that never throws again: the error stops there."""
    body = handler.child_by_field_name("body")
    stack = [] if body is None else [body]
    while stack:
        node = stack.pop()
        if node.type == "throw_statement":
            return False
        stack += [c for c in node.children if c.type not in FUNCTION_NODES]
    return True


FUNCTION_NODES = {
    "arrow_function",
    "function_expression",
    "function_declaration",
    "generator_function",
    "generator_function_declaration",
    "method_definition",
    "class_declaration",
}


class _Collector:
    def __init__(self, js: bool = False) -> None:
        self.js = js  # a JavaScript file: CommonJS assignments and `require` mean something
        self.units: list[Unit] = []
        self.scopes: dict[str, tuple[int, int]] = {}
        self.guards: tuple[str, ...] = ()
        self.handlers: tuple[str, ...] = ()  # `try` blocks that could catch a throw
        self.exits: tuple[str, ...] = ()  # earlier checks that can leave the function
        self.constants: dict[str, str] = {}
        self.star_imports: list[tuple[int, str]] = []
        self.imports: dict[str, tuple[int, str, str]] = {}
        self.readable: dict[str, str] = {}
        self.layout: dict[tuple[str, str], list[tuple[str, ...]]] = {}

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
        last = (end or node).end_point.row + 1
        guards = self.guards + (self.handlers if node.type == "throw_statement" else ())
        last = max(first, last)
        unit = Unit(scope, first, last, key, refs, guards, show, exits=self.exits)
        self.units.append(unit)

    def scope(self, parent: str, name: str, node: Node) -> str:
        full = f"{parent}.{name}" if parent else name
        first, last = node.start_point.row + 1, node.end_point.row + 1
        if full in self.scopes:  # overloads share a name: widen the span
            a, b = self.scopes[full]
            first, last = min(a, first), max(b, last)
        self.scopes[full] = (first, last)
        return full

    def widen(self, scope: str, decorators: list[Node]) -> None:
        """Citing something by name includes its decorators."""
        if decorators:
            first, last = self.scopes[scope]
            self.scopes[scope] = (min(first, decorators[0].start_point.row + 1), last)

    def header(self, scope: str, node: Node, key: str) -> None:
        row = node.start_point.row + 1
        self.units.append(Unit(scope, row, row, key, show=key))

    def plain(self, scope: str, node: Node, value: Node, prefix: str = "", show: str = "") -> None:
        """An ordinary statement. Callbacks written inside it are read separately,
        so a change in one does not alter the statement around it."""
        key = prefix + mark(value, elide=True)
        self.add(scope, node, key, show or _show(node), refs=_refs(value, elide=True))
        for number, body in enumerate(_callback_bodies(value)):
            # What runs inside a nested function runs later, and in that one only.
            label = f"inside {_nested_name(body)} {number} of {mark(value, elide=True)}"
            self.readable[label] = f"{_nested_name(body)} in `{_show(value)[:60]}`"
            outer, handlers, exits = self.guards, self.handlers, self.exits
            self.guards, self.handlers, self.exits = outer + (label,), (), ()
            self.statements(_kids(body), scope)
            self.guards, self.handlers, self.exits = outer, handlers, exits

    def isolated(self, statements: list[Node], scope: str) -> None:
        outer = self.guards, self.handlers, self.exits
        self.guards, self.handlers, self.exits = (), (), ()  # none cross into a function
        self.statements(statements, scope)
        self.guards, self.handlers, self.exits = outer

    def guarded(self, guard: str, node: Node | None, scope: str) -> None:
        if node is None:
            return
        outer = self.guards
        self.guards = outer + (guard,)
        self.statement(node, scope)
        self.guards = outer

    # -- statements ----------------------------------------------------------

    def statements(self, nodes: list[Node], scope: str) -> None:
        decorators: list[Node] = []
        outer = self.exits
        for node in nodes:
            if node.type == "decorator":
                decorators.append(node)
                continue
            self.statement(node, scope, decorators)
            self.exits += self.leaves(node)
            decorators = []
        self.exits = outer

    def leaves(self, node: Node) -> tuple[str, ...]:
        """Checks that decide whether the statements after this one run at all."""
        word = LEAVING.get(node.type)
        if word is not None:  # not inside an `if`: nothing after it in this block runs
            key = f"~{word}"
            self.readable[key] = (
                f"an unconditional `{word}` now comes before it, so it may never run"
            )
            return (key,)
        if node.type != "if_statement":
            return ()
        found: tuple[str, ...] = ()
        if _exits(node.child_by_field_name("consequence")):
            test = _unwrap(node.child_by_field_name("condition"))
            found = (f"if {mark(test)}",)
        other = node.child_by_field_name("alternative")
        for child in _kids(other) if other is not None else []:
            found += self.leaves(child)
        return found

    def statement(self, node: Node, scope: str, decorators: list[Node] | None = None) -> None:
        kind = node.type
        decorators = list(decorators or [])
        if kind == "export_statement":
            self.export(node, scope, decorators)
        elif kind in (
            "function_declaration",
            "generator_function_declaration",
            "function_signature",
            "method_definition",
            "method_signature",
            "abstract_method_signature",
        ):
            name = _text(node.child_by_field_name("name")) or "default"
            self.function(scope, name, node, node, decorators)
        elif kind in ("class_declaration", "abstract_class_declaration"):
            name = _text(node.child_by_field_name("name")) or "default"
            self.klass(scope, name, node, node, decorators)
        elif kind == "interface_declaration":
            self.interface(node, scope)
        elif kind == "type_alias_declaration":
            self.type_alias(node, scope)
        elif kind == "enum_declaration":
            self.enum(node, scope)
        elif kind in ("lexical_declaration", "variable_declaration"):
            constant = _text(node.children[0]) == "const"
            for declarator in _kids(node):
                if declarator.type == "variable_declarator":
                    self.declarator(declarator, node, scope, constant)
        elif kind in ("public_field_definition", "field_definition"):
            self.field(node, scope, decorators)
        elif kind == "ambient_declaration" or kind in ("internal_module", "module"):
            self.namespace(node, scope)
        elif kind == "statement_block":
            self.statements(_kids(node), scope)
        elif kind == "if_statement":
            self.if_(node, scope)
        elif kind in ("while_statement", "do_statement"):
            test = _unwrap(node.child_by_field_name("condition"))
            key = f"while {mark(test)}"
            self.add(scope, node, key, f"while ({_show(test)})", test, _refs(test))
            self.guarded(key, node.child_by_field_name("body"), scope)
        elif kind in ("for_statement", "for_in_statement"):
            body = node.child_by_field_name("body")
            head = [c for c in node.children if c != body]
            key = f"for {mark(*head)}"
            show = " ".join(_show(c) for c in head if c.is_named)
            last = head[-1] if head else node
            self.add(scope, node, key, f"for ({show})", last, _refs(*head))
            self.readable[key] = f"for ({show})"
            self.guarded(key, body, scope)
        elif kind == "try_statement":
            self.try_(node, scope)
        elif kind == "switch_statement":
            self.switch(node, scope)
        elif kind == "labeled_statement":
            body = node.child_by_field_name("body")
            if body is not None:
                self.statement(body, scope)
        elif kind == "import_statement":
            self.import_(node, scope)
        elif kind not in ("comment", "empty_statement", "hash_bang_line"):
            if kind == "expression_statement" and _kids(node):
                inner = _kids(node)[0]
                if inner.type == "internal_module":
                    self.namespace(inner, scope)
                    return
                if _kids(node)[0].type == "string":  # "use strict" and friends
                    return
                if self.js and scope == MODULE and self.assignment(node, scope):
                    return
            if kind == "return_statement" and _kids(node):  # same fact as `=> value`
                value = _kids(node)[0]
                self.plain(scope, node, value, "return ", _show(node))
                return
            self.plain(scope, node, node)

    def export(self, node: Node, scope: str, decorators: list[Node]) -> None:
        decorators += [c for c in node.named_children if c.type == "decorator"]
        declaration = node.child_by_field_name("declaration")
        if declaration is not None:
            self.statement(declaration, scope, decorators)
            return
        value = node.child_by_field_name("value")
        if value is not None:  # export default <expression>
            inner = _unwrap(value)
            if inner is not None and inner.type in FUNCTION_VALUES:
                self.function(scope, "default", inner, node, decorators)
            elif inner is not None and inner.type == "class":
                self.klass(scope, "default", inner, node, decorators)
            elif self.js and inner is not None and inner.type == "object" and _kids(inner):
                self.object_scope(scope, "default", inner, node)  # like `module.exports = {...}`
            else:
                self.plain(scope, node, value, "default = ")
            return
        source = node.child_by_field_name("source")
        if source is not None and any(c.type == "*" for c in node.children):
            self.star_imports.append((0, _string(source)))  # export * from "./x"
        for clause in _kids(node):
            if clause.type != "export_clause":
                continue
            for spec in _kids(clause):
                name = _text(spec.child_by_field_name("name"))
                alias = _text(spec.child_by_field_name("alias")) or name
                if source is not None:  # a re-export: constants can be followed
                    self.imports[alias] = (0, _string(source), name)
        self.add(scope, node, mark(node), _show(node))

    def import_(self, node: Node, scope: str) -> None:
        source = node.child_by_field_name("source")
        if source is None:
            return
        module = _string(source)
        for clause in _kids(node):
            if clause.type != "import_clause":
                continue
            for part in _kids(clause):
                if part.type == "namespace_import" and _kids(part):
                    self.imports[_text(_kids(part)[0])] = (0, module, "*")
                if part.type == "named_imports":
                    for spec in _kids(part):
                        name = _text(spec.child_by_field_name("name"))
                        alias = _text(spec.child_by_field_name("alias")) or name
                        self.imports[alias] = (0, module, name)
        self.add(scope, node, mark(node), _show(node))

    def namespace(self, node: Node, scope: str) -> None:
        if node.type == "ambient_declaration":
            self.statements(_kids(node), scope)
            return
        name = _string(node.child_by_field_name("name"))
        body = node.child_by_field_name("body")
        inner = self.scope(scope, name, node)
        self.header(inner, node, "namespace")
        if body is not None:
            self.isolated(_kids(body), inner)

    def if_(self, node: Node, scope: str) -> None:
        test = _unwrap(node.child_by_field_name("condition"))
        key = f"if {mark(test)}"
        self.add(scope, node, key, f"if ({_show(test)})", test, _refs(test))
        self.guarded(key, node.child_by_field_name("consequence"), scope)
        other = node.child_by_field_name("alternative")
        if other is not None:  # an else_clause wrapping a block or another if
            for child in _kids(other):
                if _exits(node.child_by_field_name("consequence")):
                    self.statement(child, scope)
                else:
                    self.guarded(f"else of {key}", child, scope)

    def try_(self, node: Node, scope: str) -> None:
        body = node.child_by_field_name("body")
        handler = node.child_by_field_name("handler")
        if body is not None:
            outer = self.handlers
            if handler is not None and not _rethrows(handler):
                self.handlers = outer + ("caught",)
                self.readable["caught"] = "try ... catch"
            outer_exits = self.exits
            if handler is not None and _swallows(handler):
                key = "~swallowed by catch"
                self.readable[key] = (
                    "it now runs inside a `try ... catch` that swallows errors, "
                    "so errors raised here are now caught and may be hidden"
                )
                self.exits += (key,)
            self.statement(body, scope)
            self.exits = outer_exits
            self.handlers = outer
        if handler is not None:
            self.add(scope, handler, "except catch", "catch", handler.child(0))
            self.guarded("except catch", handler.child_by_field_name("body"), scope)
        final = node.child_by_field_name("finalizer")
        if final is not None:
            outer_guards = self.guards
            self.guards = outer_guards + ("finally",)
            self.statements(_kids(final), scope)
            self.guards = outer_guards

    def switch(self, node: Node, scope: str) -> None:
        value = _unwrap(node.child_by_field_name("value"))
        self.add(
            scope, node, f"switch {mark(value)}", f"switch ({_show(value)})", value, _refs(value)
        )
        body = node.child_by_field_name("body")
        falling: list[tuple[str, str]] = []  # empty cases that run into the next one
        for case in _kids(body) if body is not None else []:
            test = case.child_by_field_name("value")
            key = f"case {mark(value, test)}" if test is not None else f"default of {mark(value)}"
            show = f"case {_show(test)}" if test is not None else "default"
            self.add(scope, case, key, show, test or case.child(0), _refs(test))
            self.readable[key] = show
            falling.append((key, show))
            inside = [c for c in _kids(case) if c != test]
            if not inside:
                continue
            labels = sorted(falling)
            guard = " | ".join(k for k, _ in labels)
            self.readable[guard] = " / ".join(shown for _, shown in labels)
            falling = []
            outer = self.guards
            self.guards = outer + (guard,)
            self.statements(inside, scope)
            self.guards = outer

    # -- CommonJS and prototype-style JavaScript -----------------------------

    def assignment(self, node: Node, scope: str) -> bool:
        """A module-level `module.exports = ...`, `exports.x = ...` or `Foo.prototype.m = ...`.

        Functions, classes and object literals assigned this way get a scope of their own,
        named by the assigned path without `.prototype` (`Foo.m`, `exports.render`,
        `module.exports.make`), so parameters and defaults can be cited like those of a
        declared function. Anything else is one statement, keyed by what it assigns. True
        when handled here; False leaves the statement to the general rule."""
        inner: Node | None = _kids(node)[0]
        targets: list[str] = []
        while inner is not None and inner.type == "assignment_expression":
            if not any(c.type == "=" for c in inner.children):  # `||=`, `+=`
                return False
            targets.append(_chain(inner.child_by_field_name("left")))
            inner = _unwrap(inner.child_by_field_name("right"))
        if inner is None or not targets or not all(targets):
            return False
        exported = [t for t in targets if t in ("module.exports", "exports")]
        if len(targets) > 1 and len(exported) != len(targets):
            return False  # `a.b = c.d = value` names two things; keep it one statement
        name = "module.exports" if len(targets) > 1 else _without_prototype(targets[0])
        if inner.type in FUNCTION_VALUES:
            self.function(scope, name, inner, node, [])
        elif inner.type == "class":
            self.klass(scope, name, inner, node, [])
        elif inner.type == "object" and _kids(inner):
            self.object_scope(scope, name, inner, node)
            if name == "module.exports":
                self.exported_properties(inner)
        else:
            self.plain(scope, node, inner, f"{name} = ", f"{name} = {_show(inner)}")
            attribute = name.removeprefix("module.").removeprefix("exports.")
            # Only UPPER_CASE: a lowercase export could share its name with a local variable
            # or parameter of the same file, and a read of that would look like a dependency.
            if attribute != name and "." not in attribute and is_constant_name(attribute):
                # `exports.NAME = 3`. The key is the one `module.exports = { NAME: 3 }` and
                # `const NAME = 3` give, so rewriting one as another is not a change.
                key = f"{attribute} = {mark(inner)}"
                self.readable[key] = f"{name} = {_show(inner)}"
                self.constants.setdefault(attribute, key)
        return True

    def object_scope(self, scope: str, name: str, value: Node, node: Node) -> None:
        """An object literal that is assigned or exported is a scope of its own, so that one
        property can be cited; citing all of it also watches for properties being added."""
        key, show = f"{name} = {mark(value)}", f"{name} = {_show(value)}"
        self.readable[key] = show
        first, last = node.start_point.row + 1, node.end_point.row + 1
        self.units.append(
            Unit(scope, first, last, key, _refs(value), self.guards, show, whole=True)
        )
        inside = self.scope(scope, name, node)
        self.header(inside, node, "object")
        self.properties(value, inside)

    def exported_properties(self, node: Node) -> None:
        """`module.exports = { NAME: 3 }` defines constants that other files may read."""
        for item in _kids(node):
            if item.type != "pair":
                continue
            name = _string(item.child_by_field_name("key"))
            raw = item.child_by_field_name("value")
            value = _unwrap(raw)
            if value is None or value.type in FUNCTION_VALUES | {"class"}:
                continue
            if value.type == "object" and _kids(value):
                continue
            if is_constant_name(name):
                self.constants.setdefault(name, f"{name} = {mark(raw)}")

    def requires(self, target: Node, value: Node) -> None:
        """Remember where `const x = require("m")` and its destructured forms come from, so
        that constants read through `x` can be followed into `m` like ES imports."""
        call: Node | None = value
        member = ""
        if value.type == "member_expression":  # require("m").name
            prop = value.child_by_field_name("property")
            if prop is None or prop.type != "property_identifier":
                return
            member, call = _text(prop), _unwrap(value.child_by_field_name("object"))
        module = _required(call)
        if module is None:
            return
        if target.type == "identifier":
            self.imports[_text(target)] = (0, module, member or "*")
        elif target.type == "object_pattern" and not member:
            for item in _kids(target):
                if item.type == "shorthand_property_identifier_pattern":
                    name = _text(item)
                    self.imports[name] = (0, module, name)
                elif item.type == "object_assignment_pattern":
                    name = _text(item.child_by_field_name("left"))
                    self.imports[name] = (0, module, name)
                elif item.type == "pair_pattern":
                    local = item.child_by_field_name("value")
                    if local is not None and local.type == "assignment_pattern":
                        local = local.child_by_field_name("left")
                    if local is not None and local.type == "identifier":
                        key = _string(item.child_by_field_name("key"))
                        self.imports[_text(local)] = (0, module, key)

    # -- declarations --------------------------------------------------------

    def declarator(self, node: Node, statement: Node, scope: str, constant: bool) -> None:
        target = node.child_by_field_name("name")
        raw = node.child_by_field_name("value")
        value = _unwrap(raw)
        if target is None:
            return
        if target.type != "identifier":  # destructuring
            if self.js and scope == MODULE and value is not None:
                self.requires(target, value)
            self.add(scope, node, mark(target, raw), _show(node), refs=_refs(raw))
            return
        name = _text(target)
        if self.js and scope == MODULE and value is not None:
            self.requires(target, value)
        if constant and raw is not None and not (value is not None and value.type in KINDLESS):
            # `const` is a fact: `let` allows a later assignment. The reverse is not a loss,
            # and nothing is recorded for `let` and `var`, which differ only in scope.
            # An object literal is a scope of its own; keep the fact with its properties, so
            # that citing some of them still lets Cogni follow the object to another file.
            own = value is not None and value.type == "object" and _kids(value)
            where = (f"{scope}.{name}" if scope else name) if own else scope
            self.add(where, statement, f"const {name}", f"const {name}", end=target)
        if value is not None and value.type in FUNCTION_VALUES:
            self.function(scope, name, value, statement, [])
        elif value is not None and value.type == "class":
            self.klass(scope, name, value, statement, [])
        elif raw is None:
            self.add(scope, node, f"let {name}", _show(node))
        else:
            key, show = f"{name} = {mark(raw)}", f"{name} = {_show(raw)}"
            self.readable[key] = show
            # Old JavaScript says `var` where new code says `const`: UPPER_CASE ones are constants.
            fixed = constant or (self.js and is_constant_name(name))
            if scope == MODULE and fixed and (is_constant_name(name) or _is_literal(value)):
                self.constants[name] = key
            if value is not None and value.type == "object" and _kids(value):
                # `const config = { ... }` is a scope, so one property can be cited.
                # Citing all of it also watches for properties being added.
                first, last = statement.start_point.row + 1, statement.end_point.row + 1
                self.units.append(
                    Unit(scope, first, last, key, _refs(raw), self.guards, show, whole=True)
                )
                inner = self.scope(scope, name, statement)
                self.header(inner, node, "object")
                self.properties(value, inner)
            else:
                self.plain(scope, node, raw, f"{name} = ", show)

    def properties(self, node: Node, scope: str) -> None:
        for item in _kids(node):
            if item.type == "pair":
                name = _string(item.child_by_field_name("key"))
                raw = item.child_by_field_name("value")
                value = _unwrap(raw)
                if value is not None and value.type in FUNCTION_VALUES:
                    self.function(scope, name, value, item, [])
                elif value is not None and value.type == "object" and _kids(value):
                    inner = self.scope(scope, name, item)
                    self.header(inner, item, "object")
                    self.properties(value, inner)
                else:
                    self.add(
                        scope,
                        item,
                        f"{name} = {mark(raw)}",
                        f"{name} = {_show(raw)}",
                        refs=_refs(raw),
                    )
            elif item.type == "method_definition":
                self.statement(item, scope)
            else:
                self.add(scope, item, mark(item), _show(item), refs=_refs(item))

    def field(self, node: Node, scope: str, decorators: list[Node]) -> None:
        name = _text(node.child_by_field_name("name"))
        raw = node.child_by_field_name("value")
        value = _unwrap(raw)
        decorators += [c for c in node.named_children if c.type == "decorator"]
        for decorator in decorators:
            self.add(scope, decorator, f"@{name} {mark(decorator)}", _show(decorator))
        if value is not None and value.type in FUNCTION_VALUES:
            self.function(scope, name, value, node, [])
        elif raw is None:
            self.add(scope, node, f"field {name}", f"field {name}")
        else:
            self.add(
                scope, node, f"{name} = {mark(raw)}", f"{name} = {_show(raw)}", refs=_refs(raw)
            )

    def function(
        self, parent: str, name: str, fn: Node, outer: Node, decorators: list[Node]
    ) -> None:
        scope = self.scope(parent, name, outer)
        decorators = decorators + [c for c in fn.named_children if c.type == "decorator"]
        self.widen(scope, decorators)
        for decorator in decorators:
            self.add(scope, decorator, f"@{mark(decorator)}", _show(decorator))
        self.decorated(scope, decorators)
        flags = sorted({c.type for c in fn.children if c.type in ("async", "static", "get", "set")})
        self.header(scope, outer, " ".join(["def", *flags]))
        single = fn.child_by_field_name("parameter")  # x => x
        if single is not None:
            self.add(scope, single, f"param {_text(single)}", f"param {_text(single)}")
        params = fn.child_by_field_name("parameters")
        for param in _kids(params) if params is not None else []:
            self.parameter(scope, param)
        self.order(scope, _kids(params) if params is not None else [])
        body = fn.child_by_field_name("body")
        if body is None:
            return
        if body.type == "statement_block":
            self.isolated(_kids(body), scope)
        else:  # expression-bodied arrow: `=> value` is a return
            saved = self.guards, self.exits
            self.guards, self.exits = (), ()
            self.plain(scope, body, _unwrap(body) or body, "return ", f"return {_show(body)}")
            self.guards, self.exits = saved

    def decorated(self, scope: str, decorators: list[Node]) -> None:
        """The order of decorators matters, and so does what is passed to them."""
        items = []
        for decorator in decorators:
            inner = _kids(decorator)[0] if _kids(decorator) else decorator
            callee = (
                inner.child_by_field_name("function") if inner.type == "call_expression" else inner
            )
            items.append(f"{_show(callee)}\t@{mark(decorator)}")
        self.layout.setdefault((scope, "decorators"), []).append(tuple(items))

    def order(self, scope: str, params: list[Node]) -> None:
        """Positional parameters keep their order (see the Python collector)."""
        named = []
        for param in params:
            pattern = param.child_by_field_name("pattern")
            if pattern is not None and pattern.type == "identifier":
                named.append((param, _text(pattern)))
        for i, (first, a) in enumerate(named[:12]):
            for second, b in named[i + 1 : 12]:
                start, end = first.start_point.row + 1, second.end_point.row + 1
                show = f"{a} comes before {b}"
                self.units.append(Unit(scope, start, end, f"order {a} {b}", show=show, whole=True))

    def parameter(self, scope: str, node: Node) -> None:
        if node.type not in ("required_parameter", "optional_parameter"):
            return
        pattern = node.child_by_field_name("pattern")
        default = node.child_by_field_name("value")
        if pattern is None or pattern.type == "this":
            return
        if pattern.type == "rest_pattern":
            name = _text(_kids(pattern)[0]) if _kids(pattern) else ""
            self.add(scope, node, f"vararg {name}", f"vararg {name}")
        elif pattern.type == "object_pattern":  # ({ a, b = 3 }: Props)
            if self.js and default is not None:  # ({ a, b } = {}): the default of the whole
                self.add(
                    scope,
                    node,
                    f"param {{}}={mark(default)}",
                    f"param {{}}={_show(default)}",
                    refs=_refs(default),
                )
            for item in _kids(pattern):
                self.destructured(scope, item)
        else:
            name = _text(pattern) if pattern.type == "identifier" else mark(pattern)
            key = show = f"param {name}"
            if default is not None:
                key += f"={mark(default)}"
                show += f"={_show(default)}"
            self.add(scope, node, key, show, refs=_refs(default))

    def destructured(self, scope: str, item: Node) -> None:
        default = None
        if item.type == "object_assignment_pattern":
            name = _text(item.child_by_field_name("left"))
            default = item.child_by_field_name("right")
        elif item.type == "pair_pattern":
            name = _string(item.child_by_field_name("key"))
            value = item.child_by_field_name("value")
            if value is not None and value.type == "assignment_pattern":
                default = value.child_by_field_name("right")
            if self.js and value is not None and value.type == "object_pattern":
                for inner in _kids(value):  # { a: { b = 1 } }
                    self.destructured(scope, inner)
        elif item.type == "rest_pattern":
            name = _text(_kids(item)[0]) if _kids(item) else ""
        else:
            name = _text(item)
        key = show = f"param {name}"
        if default is not None:
            key += f"={mark(default)}"
            show += f"={_show(default)}"
        self.add(scope, item, key, show, refs=_refs(default))

    def klass(
        self, parent: str, name: str, node: Node, outer: Node, decorators: list[Node]
    ) -> None:
        scope = self.scope(parent, name, outer)
        decorators = decorators + [c for c in node.named_children if c.type == "decorator"]
        self.widen(scope, decorators)
        for decorator in decorators:
            self.add(scope, decorator, f"@{mark(decorator)}", _show(decorator))
        self.decorated(scope, decorators)
        self.header(scope, outer, "class")
        implements: list[str] = []
        for child in _kids(node):
            if child.type != "class_heritage":
                continue
            for clause in _kids(child):
                if clause.type == "implements_clause":
                    for item in _kids(clause):
                        key = f"implements {mark(item, keep_types=True)}"
                        self.readable[key] = _show(item)
                        implements.append(f"{_show(item)}\t{key}")
                if clause.type == "extends_clause":
                    base = clause.child_by_field_name("value")
                    self.add(
                        scope,
                        clause,
                        f"base {mark(base)}",
                        f"extends {_show(base)}",
                        refs=_refs(base),
                    )
        self.layout.setdefault((scope, "implements"), []).append(tuple(implements))
        body = node.child_by_field_name("body")
        if body is not None:
            self.isolated(_kids(body), scope)

    def members(self, scope: str, body: Node) -> None:
        """Properties of an interface or object type; here types are the content."""
        for item in _kids(body):
            name_node = item.child_by_field_name("name")
            if item.type == "property_signature" and name_node is not None:
                name = _string(name_node)
                self.add(scope, item, f"{name} = {mark(item, keep_types=True)}", _show(item))
            elif item.type == "method_signature" and name_node is not None:
                inner = self.scope(scope, _string(name_node), item)
                self.add(inner, item, f"signature {mark(item, keep_types=True)}", _show(item))
            else:
                self.add(scope, item, mark(item, keep_types=True), _show(item))

    def interface(self, node: Node, parent: str) -> None:
        scope = self.scope(parent, _text(node.child_by_field_name("name")), node)
        self.header(scope, node, "interface")
        for child in _kids(node):
            if child.type == "extends_type_clause":
                for base in _kids(child):
                    self.add(
                        scope, base, f"base {mark(base, keep_types=True)}", f"extends {_show(base)}"
                    )
        body = node.child_by_field_name("body")
        if body is not None:
            self.members(scope, body)

    def type_alias(self, node: Node, parent: str) -> None:
        name = _text(node.child_by_field_name("name"))
        value = node.child_by_field_name("value")
        if value is not None and value.type == "object_type":
            scope = self.scope(parent, name, node)
            self.header(scope, node, "interface")  # an object type is an interface
            self.members(scope, value)
            return
        scope = self.scope(parent, name, node)
        key = f"type = {mark(value, keep_types=True)}"
        self.add(scope, node, key, _show(node))

    def enum(self, node: Node, parent: str) -> None:
        scope = self.scope(parent, _text(node.child_by_field_name("name")), node)
        self.header(scope, node, "enum")
        body = node.child_by_field_name("body")
        base, offset = "", 0  # an unnumbered member is one more than the one before
        for item in _kids(body) if body is not None else []:
            if item.type == "enum_assignment":
                name = _string(item.child_by_field_name("name"))
                raw = item.child_by_field_name("value")
                self.add(
                    scope, item, f"{name} = {mark(raw)}", f"{name} = {_show(raw)}", refs=_refs(raw)
                )
                text = _text(raw)
                base, offset = ("", int(text) + 1) if text.isdigit() else (f"{mark(raw)}+", 1)
            else:
                value = f"{base}{offset}"
                self.add(
                    scope,
                    item,
                    f"{_string(item)} = auto {value}",
                    f"{_string(item)} = {value if not base else 'previous + 1'}",
                )
                offset += 1


def _string(node: Node | None) -> str:
    """The text of a name or a string literal, without quotes."""
    if node is not None and node.type == "string":
        return "".join(_text(c) for c in node.named_children)
    return _text(node)


def _chain(node: Node | None) -> str:
    """`a.b.c` for a chain of plain names, else an empty string."""
    if node is None:
        return ""
    if node.type == "identifier":
        return _text(node)
    if node.type == "member_expression":
        owner = _chain(node.child_by_field_name("object"))
        prop = node.child_by_field_name("property")
        if owner and prop is not None and prop.type == "property_identifier":
            return f"{owner}.{_text(prop)}"
    return ""


def _without_prototype(chain: str) -> str:
    """`Foo.prototype.bar` is the method `Foo.bar`; `Foo.prototype` alone stays as it is."""
    parts = chain.split(".")
    last = len(parts) - 1
    return ".".join(p for i, p in enumerate(parts) if not (p == "prototype" and 0 < i < last))


def _required(call: Node | None) -> str | None:
    """The module named by `require("m")`, if `call` is exactly that."""
    if call is None or call.type != "call_expression":
        return None
    function = call.child_by_field_name("function")
    arguments = call.child_by_field_name("arguments")
    if function is None or _text(function) != "require" or arguments is None:
        return None
    items = _kids(arguments)
    if len(items) != 1 or items[0].type != "string":
        return None
    return _string(items[0])


def _is_literal(node: Node | None) -> bool:
    if node is None:
        return False
    if node.type == "template_string":
        return not any(c.type == "template_substitution" for c in node.named_children)
    if node.type in LITERALS:
        return True
    if node.type == "unary_expression":
        return _is_literal(node.child_by_field_name("argument"))
    if node.type in ("array", "object"):
        return all(
            _is_literal(_unwrap(c.child_by_field_name("value") if c.type == "pair" else c))
            for c in _kids(node)
        )
    return False


# Valid TypeScript that this grammar rejects. All of it is about types, which are
# ignored anyway. Applied only after a failed parse; line numbers do not change.
GRAMMAR_GAPS = (
    (re.compile(r"\bexport type \*"), "export      *"),
    (re.compile(r"(?<=[<,])(\s*)(?:in out|in|out)(?=\s+[A-Za-z_$])"), r"\1"),  # variance
    (  # variance on its own line, possibly after a comment
        re.compile(
            r"^([ \t]*)(?:in out|in|out)(?=\s+[A-Za-z_$][\w$]*(?:\s+extends\b|\s*[=,>]))", re.M
        ),
        r"\1",
    ),
    (re.compile(r"^([ \t]+)(<)(?=\s*$|\s*[A-Z$_]\w*(?:\s+extends\b|\s*[,>=]))", re.M), r"\1;<"),
)


def _tree(source: str, tsx: bool):
    parser = _TSX if tsx else _TS
    clean = source.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    tree = parser.parse(clean.encode("utf-8", "replace"))
    if not tree.root_node.has_error:
        return tree
    for pattern, replacement in GRAMMAR_GAPS:
        clean = pattern.sub(replacement, clean)
        tree = parser.parse(clean.encode("utf-8", "replace"))
        if not tree.root_node.has_error:
            return tree
    return None


@bounded()
def parse(
    source: str, tsx: bool = False, before_v5: bool = False, js: bool = False
) -> Parsed | None:
    """Parse TypeScript (or, with `js`, JavaScript) source; None if the grammar cannot read
    all of it.

    With `before_v5` the JSX is described the way Cogni did before DETECTOR_LEVEL 5, when a
    comment child `{/* x */}` counted as content. An anchor written then is compared with that."""
    tree = _tree(source, tsx)
    if tree is None:
        return None
    collector = _Collector(js)
    token = _BEFORE_V5.set(before_v5)
    try:
        collector.statements(_kids(tree.root_node), MODULE)
    except RecursionError:
        return None
    finally:
        _BEFORE_V5.reset(token)
    parsed = Parsed(
        collector.units,
        collector.scopes,
        constants=collector.constants,
        imports=collector.imports,
        star_imports=collector.star_imports,
    )
    parsed.layout = collector.layout
    parsed.readable = {u.key: u.show for u in collector.units} | collector.readable
    classes = {u.scope for u in collector.units if u.key == "class"}
    for unit in collector.units:
        name = unit.key.split(" = ", 1)[0]
        if unit.scope in classes and " = " in unit.key and is_constant_name(name):
            parsed.class_constants[unit.scope, name] = unit.key
    return parsed
