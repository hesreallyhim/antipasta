"""Module-level mutable state and which functions reach it.

The rules match the Python structural runner: a top-level binding is state by
evidence, not by spelling. See docs/supported_metrics.md.
"""

from __future__ import annotations

from collections import Counter

from tree_sitter import Node

from antipasta.runners.javascript.structural.expressions import names_in
from antipasta.runners.javascript.structural.parameters import parameters
from antipasta.runners.javascript.structural.parse import field, text, walk
from antipasta.runners.javascript.structural.structure import (
    FUNCTION_TYPES,
    Function,
    own_statements,
)

_DECLARATIONS = frozenset({"lexical_declaration", "variable_declaration"})
_CONTAINER_LITERALS = frozenset({"array", "object"})
_CONTAINER_CONSTRUCTORS = frozenset({"Map", "Set", "Array", "Object", "WeakMap", "WeakSet"})
_MUTATING_METHODS = frozenset({
    "push",
    "pop",
    "shift",
    "unshift",
    "splice",
    "sort",
    "reverse",
    "fill",
    "copyWithin",
    "set",
    "delete",
    "clear",
    "add",
})
_ASSIGNMENTS = frozenset({"assignment_expression", "augmented_assignment_expression"})
_NAME_TYPES = frozenset({"identifier", "shorthand_property_identifier_pattern"})


def module_mutable_names(root: Node) -> frozenset[str]:
    """Top-level bindings the module treats as state: written from inside a
    function, rebound at module level, or bound to a container (an array or
    object literal, or a ``Map``/``Set``/``Array``/``Object`` instance)."""
    bound: Counter[str] = Counter()
    containers: set[str] = set()
    for statement in root.named_children:
        for name, value in _module_bindings(field(statement, "declaration") or statement):
            bound[name] += 1
            if _is_container(value):
                containers.add(name)
    written = _names_written_in_functions(root)
    rebound = {name for name, count in bound.items() if count > 1}
    return frozenset((written | rebound | containers) & set(bound))


def _module_bindings(statement: Node) -> list[tuple[str, Node | None]]:
    """``(name, value)`` for each declarator or plain assignment in a top-level statement."""
    if statement.type in _DECLARATIONS:
        return [
            (text(name), field(declarator, "value"))
            for declarator in statement.named_children
            for name in _fields(declarator, "name")
            if name.type == "identifier" and not _is_dunder(text(name))
        ]
    if statement.type == "expression_statement" and statement.named_children:
        return _assigned_binding(statement.named_children[0])
    return []


def _assigned_binding(expression: Node) -> list[tuple[str, Node | None]]:
    left = field(expression, "left")
    if expression.type != "assignment_expression" or left is None or left.type != "identifier":
        return []
    return [(text(left), field(expression, "right"))]


def _is_dunder(name: str) -> bool:
    return name.startswith("__") and name.endswith("__")


def _is_container(value: Node | None) -> bool:
    if value is None:
        return False
    if value.type in _CONTAINER_LITERALS:
        return True
    if value.type in ("new_expression", "call_expression"):
        callee = field(value, "constructor") or field(value, "function")
        return callee is not None and text(callee) in _CONTAINER_CONSTRUCTORS
    return False


def _names_written_in_functions(root: Node) -> set[str]:
    """Names some function assigns, stores into, or mutates in place."""
    written: set[str] = set()
    for function in walk(root):
        if function.type in FUNCTION_TYPES:
            written.update(_written_by(function))
    return written


def _written_by(function: Node) -> set[str]:
    written: set[str] = set()
    declared: set[str] = set()
    plain: set[str] = set()
    for node in walk(function):
        if node.type == "variable_declarator":
            declared.update(_pattern_names(field(node, "name")))
        if _is_plain_assignment(node):
            plain.add(text(node))
        target = _write_target(node)
        if target is not None:
            written.add(target)
    # A plain assignment to a name the function declares itself is local.
    return (written - plain) | (plain - declared)


def _write_target(node: Node) -> str | None:
    """The root name behind ``name = v``, ``name.x = v``, ``name[k] = v``, ``name++``
    or ``name.push(v)``."""
    if node.type in _ASSIGNMENTS:
        return _root_name(field(node, "left"))
    if node.type == "update_expression":
        return _root_name(field(node, "argument"))
    if node.type == "call_expression":
        return _mutated_receiver(field(node, "function"))
    return None


def _mutated_receiver(callee: Node | None) -> str | None:
    """``name`` for ``name.items.push(v)`` and the other in-place mutators."""
    if callee is None or callee.type != "member_expression":
        return None
    if text(field(callee, "property")) not in _MUTATING_METHODS:
        return None
    return _root_name(field(callee, "object"))


def _is_plain_assignment(node: Node) -> bool:
    parent = node.parent
    if node.type != "identifier" or parent is None:
        return False
    if parent.type in _ASSIGNMENTS:
        return field(parent, "left") == node
    return parent.type == "update_expression"


def _root_name(node: Node | None) -> str | None:
    current = node
    while current is not None and current.type in ("member_expression", "subscript_expression"):
        current = field(current, "object")
    return text(current) if current is not None and current.type == "identifier" else None


def global_state_reach(function: Function, mutable_names: frozenset[str]) -> int:
    """Distinct module-level mutable names the function reads or writes."""
    if not mutable_names:
        return 0
    touched: set[str] = set()
    for statement in own_statements(function):
        touched.update(names_in(statement))
    return len((touched & mutable_names) - local_names(function))


def local_names(function: Function) -> set[str]:
    """Parameter names and names the function's own declarations, loops and
    catch clauses bind."""
    names = {parameter.name for parameter in parameters(function) if parameter.name}
    for parameter in function.params:
        names.update(_pattern_names(field(parameter, "pattern") or parameter))
    for statement in own_statements(function):
        for binder in _binders(statement):
            names.update(_pattern_names(binder))
    return names


def _binders(statement: Node) -> list[Node]:
    """The binding patterns a statement introduces."""
    if statement.type in _DECLARATIONS:
        return _declared_patterns(statement)
    if statement.type == "for_statement":
        initializer = field(statement, "initializer")
        return _declared_patterns(initializer) if initializer is not None else []
    if statement.type == "for_in_statement":
        return _fields(statement, "left")
    if statement.type == "try_statement":
        clauses = [c for c in statement.named_children if c.type == "catch_clause"]
        return [p for clause in clauses for p in _fields(clause, "parameter")]
    return []


def _declared_patterns(declaration: Node) -> list[Node]:
    if declaration.type not in _DECLARATIONS:
        return []
    return [p for d in declaration.named_children for p in _fields(d, "name")]


def _fields(node: Node, name: str) -> list[Node]:
    value = field(node, name)
    return [value] if value is not None else []


def _pattern_names(pattern: Node | None) -> set[str]:
    """Every name a binding pattern introduces (``x``, ``{ a, b: c }``, ``[d, ...e]``)."""
    if pattern is None:
        return set()
    if pattern.type in _NAME_TYPES:
        return {text(pattern)}
    return {
        text(node) for node in walk(pattern) if node.type in _NAME_TYPES and not _is_pair_key(node)
    }


def _is_pair_key(node: Node) -> bool:
    parent = node.parent
    return parent is not None and parent.type == "pair_pattern" and field(parent, "key") == node
