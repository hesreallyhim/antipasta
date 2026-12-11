"""Parameter shape: arity and boolean flags."""

from __future__ import annotations

from dataclasses import dataclass

from tree_sitter import Node

from antipasta.runners.javascript.structural.expressions import identifiers, own_expressions
from antipasta.runners.javascript.structural.parse import child_of_type, field, text
from antipasta.runners.javascript.structural.structure import Function, own_statements

_CONDITIONED = frozenset({"if_statement", "while_statement", "do_statement", "for_statement"})


@dataclass(frozen=True)
class Parameter:
    name: str | None  # None for a destructuring pattern
    boolean: bool  # annotated ``boolean`` or defaulted to a boolean literal
    defaulted: bool
    rest: bool


def parameters(function: Function) -> list[Parameter]:
    return [_parameter(node) for node in function.params]


def _parameter(node: Node) -> Parameter:
    if node.type in ("required_parameter", "optional_parameter"):  # TypeScript
        pattern = field(node, "pattern") or node
        default = field(node, "value")
        annotation = field(node, "type")
        return Parameter(
            name=_pattern_name(pattern),
            boolean=_is_boolean_literal(default) or _is_boolean_annotation(annotation),
            defaulted=default is not None or node.type == "optional_parameter",
            rest=pattern.type == "rest_pattern",
        )
    if node.type == "assignment_pattern":
        name = _pattern_name(field(node, "left"))
        return Parameter(name, _is_boolean_literal(field(node, "right")), True, False)
    return Parameter(_pattern_name(node), False, False, node.type == "rest_pattern")


def _pattern_name(pattern: Node | None) -> str | None:
    if pattern is None:
        return None
    if pattern.type == "rest_pattern":
        return _pattern_name(pattern.named_children[0] if pattern.named_children else None)
    return text(pattern) if pattern.type in ("identifier", "this") else None


def _is_boolean_literal(node: Node | None) -> bool:
    return node is not None and node.type in ("true", "false")


def _is_boolean_annotation(annotation: Node | None) -> bool:
    if annotation is None:
        return False
    predefined = child_of_type(annotation, "predefined_type")
    return predefined is not None and text(predefined) == "boolean"


def function_arity(params: list[Parameter]) -> int:
    """Parameters the caller supplies in order; TypeScript's ``this`` parameter is not one."""
    return sum(1 for parameter in params if parameter.name != "this")


def arity_details(params: list[Parameter]) -> dict[str, int | bool]:
    return {
        "defaulted": sum(1 for parameter in params if parameter.defaulted),
        "variadic": any(parameter.rest for parameter in params),
    }


def boolean_flag_parameters(function: Function, params: list[Parameter]) -> int:
    """Boolean parameters the body branches on: control coupling, a function hiding two."""
    flags = {parameter.name for parameter in params if parameter.boolean and parameter.name}
    return len(flags & _condition_names(function)) if flags else 0


def _condition_names(function: Function) -> set[str]:
    """Names read in the tests of the function's own conditionals."""
    names: set[str] = set()
    for statement in own_statements(function):
        if statement.type in _CONDITIONED:
            names.update(identifiers(field(statement, "condition")))
        if statement.type == "switch_statement":
            names.update(identifiers(field(statement, "value")))
        for node in own_expressions(statement):
            if node.type == "ternary_expression":
                names.update(identifiers(field(node, "condition")))
    return names
