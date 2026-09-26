"""Functions, classes and statements from a tree-sitter tree.

Every callable with a body is a ``Function``: declarations, expressions,
arrows, methods, and class fields holding arrows. See docs/metrics-design.md
for what the names and scopes mean to the metrics.
"""

from __future__ import annotations

from dataclasses import dataclass

from tree_sitter import Node

from antipasta.runners.javascript.structural.parse import (
    child_of_type,
    field,
    line,
    string_value,
    text,
)

FUNCTION_TYPES = frozenset({
    "function_declaration",
    "generator_function_declaration",
    "function_expression",
    "generator_function",
    "arrow_function",
    "method_definition",
})
CLASS_TYPES = frozenset({"class_declaration", "abstract_class_declaration", "class"})
SCOPE_TYPES = FUNCTION_TYPES | CLASS_TYPES
FIELD_TYPES = frozenset({"field_definition", "public_field_definition"})
NESTING_STATEMENTS = frozenset({
    "if_statement",
    "for_statement",
    "for_in_statement",
    "while_statement",
    "do_statement",
    "try_statement",
    "switch_statement",
    "with_statement",
})
_DECLARATIONS = frozenset({
    "lexical_declaration",
    "variable_declaration",
    "function_declaration",
    "generator_function_declaration",
    "class_declaration",
    "abstract_class_declaration",
    "interface_declaration",
    "type_alias_declaration",
    "enum_declaration",
})
# Expressions that wrap a value without changing what it is named after.
WRAPPERS = frozenset({
    "parenthesized_expression",
    "as_expression",
    "satisfies_expression",
    "non_null_expression",
    "type_assertion",
})
_BLOCKS = frozenset({
    "statement_block",
    "else_clause",
    "catch_clause",
    "finally_clause",
    "switch_body",
    "switch_case",
    "switch_default",
})
_TEST_CALLS = frozenset({"it", "test"})
_SUITE_CALLS = frozenset({"describe"})
ANONYMOUS = "(anonymous)"


@dataclass(frozen=True)
class Function:
    """A callable with a body."""

    node: Node
    name: str
    line: int
    params: tuple[Node, ...]
    body: Node  # a statement_block, or the expression of a concise arrow
    class_name: str | None  # set for class members only
    is_test: bool  # the callback of an ``it(...)`` or ``test(...)`` call

    @property
    def is_method(self) -> bool:
        return self.class_name is not None

    @property
    def return_annotation(self) -> str | None:
        annotation = field(self.node, "return_type")
        return text(annotation).lstrip(":").strip() if annotation is not None else None


@dataclass(frozen=True)
class Class:
    node: Node
    name: str
    line: int
    bases: tuple[str, ...]
    abstract: bool
    methods: tuple[Function, ...]


def is_statement(node: Node) -> bool:
    return node.type in _DECLARATIONS or (
        node.type.endswith("_statement") and node.type != "empty_statement"
    )


# ----------------------------------------------------------------------------
# discovery


def functions(root: Node) -> list[Function]:
    """Every callable with a body, in source order; subtrees with parse errors are skipped."""
    found = []
    stack = list(reversed(root.named_children))
    while stack:
        node = stack.pop()
        if node.type in FUNCTION_TYPES and not node.has_error:
            found.append(_function(node))
        stack.extend(reversed(node.named_children))
    return found


def classes(root: Node, all_functions: list[Function]) -> list[Class]:
    by_owner: dict[int, list[Function]] = {}
    for function in all_functions:
        owner = owning_class(function.node)
        if owner is not None:
            by_owner.setdefault(owner.id, []).append(function)
    return [
        _class(node, tuple(by_owner.get(node.id, []))) for node in _walk_types(root, CLASS_TYPES)
    ]


def _walk_types(root: Node, types: frozenset[str]) -> list[Node]:
    found = []
    stack = list(reversed(root.named_children))
    while stack:
        node = stack.pop()
        if node.type in types:
            found.append(node)
        stack.extend(reversed(node.named_children))
    return found


def _function(node: Node) -> Function:
    owner = owning_class(node)
    name, is_test = _name(node)
    body = field(node, "body")
    assert body is not None  # every FUNCTION_TYPES node has one
    return Function(
        node=node,
        name=name,
        line=line(node),
        params=_params(node),
        body=body,
        class_name=class_name(owner) if owner is not None else None,
        is_test=is_test,
    )


def _class(node: Node, methods: tuple[Function, ...]) -> Class:
    return Class(
        node=node,
        name=class_name(node),
        line=line(node),
        bases=_bases(node),
        abstract=node.type == "abstract_class_declaration",
        methods=methods,
    )


def owning_class(node: Node) -> Node | None:
    """The class whose body directly holds ``node`` as a method or a field value."""
    member = node.parent
    if member is not None and member.type in FIELD_TYPES:
        member = member.parent
    elif node.type != "method_definition":
        return None
    if member is None or member.type != "class_body" or member.parent is None:
        return None
    return member.parent


def class_name(node: Node) -> str:
    declared = field(node, "name")
    return text(declared) if declared is not None else _name_from_parent(node)[0]


def _bases(node: Node) -> tuple[str, ...]:
    heritage = child_of_type(node, "class_heritage")
    if heritage is None:
        return ()
    extends = child_of_type(heritage, "extends_clause") or heritage
    base = next((c for c in extends.named_children if c.type != "type_arguments"), None)
    return (text(base),) if base is not None else ()


def _params(node: Node) -> tuple[Node, ...]:
    single = field(node, "parameter")
    if single is not None:
        return (single,)
    parameters = field(node, "parameters")
    if parameters is None:
        return ()
    return tuple(child for child in parameters.named_children if child.type != "comment")


# ----------------------------------------------------------------------------
# names


def _name(node: Node) -> tuple[str, bool]:
    declared = field(node, "name")
    if declared is not None:
        return text(declared), False
    return _name_from_parent(node)


def _name_from_parent(node: Node) -> tuple[str, bool]:
    """Name an anonymous function or class after what holds it."""
    owner = node.parent
    while owner is not None and owner.type in WRAPPERS:
        owner = owner.parent
    if owner is None:
        return ANONYMOUS, False
    if owner.type == "arguments" and owner.parent is not None:
        return _callback_name(owner.parent)
    if owner.type == "export_statement":
        return "default", False
    holder = _holder_name(owner)
    return (holder or ANONYMOUS), False


def _holder_name(owner: Node) -> str | None:
    if owner.type == "variable_declarator":
        return _plain_name(field(owner, "name"))
    if owner.type in ("assignment_expression", "augmented_assignment_expression"):
        return _plain_name(field(owner, "left"))
    if owner.type == "pair":
        return _plain_name(field(owner, "key"))
    if owner.type in FIELD_TYPES:
        return _plain_name(field(owner, "property") or field(owner, "name"))
    return None


def _plain_name(target: Node | None) -> str | None:
    """An identifier, or the last segment of a member chain (``module.exports``)."""
    if target is None:
        return None
    if target.type == "member_expression":
        return _plain_name(field(target, "property"))
    if target.type.endswith("identifier"):
        return text(target)
    return None


def _callback_name(call: Node) -> tuple[str, bool]:
    """A callback passed to ``it``/``test``/``describe`` is named by its title."""
    root = _callee_root(call)
    if root not in _TEST_CALLS | _SUITE_CALLS:
        return ANONYMOUS, False
    arguments = field(call, "arguments")
    first = arguments.named_children[0] if arguments and arguments.named_children else None
    title = string_value(first)
    return (title if title is not None else root), root in _TEST_CALLS


def _callee_root(call: Node) -> str:
    """``it`` for ``it(...)``, ``it.each([...])(...)`` and ``test.only(...)``."""
    current: Node | None = field(call, "function")
    while current is not None and current.type in ("call_expression", "member_expression"):
        current = field(current, "function") or field(current, "object")
    return text(current) if current is not None and current.type == "identifier" else ""


# ----------------------------------------------------------------------------
# statements


def statements_with_depth(function: Function) -> list[tuple[Node, int]]:
    """The function's own statements, each with its control-flow nesting depth.

    Descends through blocks and clauses, never into expressions; stops at
    nested functions and classes, which carry their own rows. A concise
    arrow body counts as one statement.
    """
    if function.body.type != "statement_block":
        return [(function.body, 0)]
    collected: list[tuple[Node, int]] = []
    stack = [(child, 0) for child in reversed(statement_children(function.body))]
    while stack:
        node, depth = stack.pop()
        if is_statement(node):
            collected.append((node, depth))
            if node.type in SCOPE_TYPES:
                continue
            depth += node.type in NESTING_STATEMENTS
        stack.extend((child, depth) for child in reversed(statement_children(node)))
    return collected


def statement_children(node: Node) -> list[Node]:
    """Children that are statements or hold statements. A ``for`` header is
    not a statement of the body, whatever the grammar calls its parts."""
    if node.type == "for_statement":
        body = field(node, "body")
        return [body] if body is not None else []
    return [child for child in node.named_children if is_statement(child) or child.type in _BLOCKS]


def own_statements(function: Function) -> list[Node]:
    return [statement for statement, _ in statements_with_depth(function)]


def max_nesting(function: Function) -> int:
    """Deepest control-flow nesting among the function's own statements."""
    return max((depth for _, depth in statements_with_depth(function)), default=0)
