"""Test-smell analyzers: assertion count, mock-call assertions, big-literal assertions.

Rows are emitted only for test functions in test-looking files. See docs/test-health.md.
"""

from __future__ import annotations

from tree_sitter import Node

from antipasta.runners.javascript.structural.parse import field, text, walk
from antipasta.runners.javascript.structural.structure import Function, own_statements

_ASSERTION_ROOTS = ("expect", "assert")
_ASSERTION_MEMBERS = ("assert", "should")
_MOCK_PREFIXES = (
    "toHaveBeenCalled",
    "toHaveBeenNthCalled",
    "toHaveBeenLastCalled",
    "toBeCalled",
    "nthCalledWith",
    "lastCalledWith",
    "called",
)
_BIG_LITERAL_FLOOR = 8


def is_test_function(function: Function) -> bool:
    return function.is_test or function.name == "test" or function.name.startswith("test_")


def assertions_per_test(function: Function) -> int:
    """Statements that are ``expect(...)`` or ``assert...`` calls."""
    return len(_assertions(function))


def mock_call_assertions(function: Function) -> int:
    """Assertions about whether something was called: implementation pinning."""
    return sum(1 for assertion in _assertions(function) if _mentions_mock_call(assertion))


def big_literal_assertions(function: Function) -> int:
    """Assertions comparing against an inline array or object of 8+ entries."""
    return sum(1 for assertion in _assertions(function) if _has_big_literal(assertion))


def _assertions(function: Function) -> list[Node]:
    found = []
    for statement in own_statements(function):
        call = _assertion_call(statement)
        if call is not None:
            found.append(call)
    return found


def _assertion_call(statement: Node) -> Node | None:
    """The assertion an expression statement makes: ``expect(x).toBe(1)``,
    ``assert.equal(a, b)``, ``sinon.assert.calledOnce(spy)``,
    ``x.should.equal(1)`` or chai's ``expect(x).to.be.true``."""
    if statement.type != "expression_statement" or not statement.named_children:
        return None
    expression = statement.named_children[0]
    if expression.type == "await_expression" and expression.named_children:
        expression = expression.named_children[0]
    if expression.type not in ("call_expression", "member_expression"):
        return None
    root, members = _callee_chain(expression)
    if root.startswith(_ASSERTION_ROOTS) or any(m.startswith(_ASSERTION_MEMBERS) for m in members):
        return expression
    return None


def _callee_chain(expression: Node) -> tuple[str, list[str]]:
    """The identifier a call chain starts from, and the properties along it."""
    members = []
    current: Node | None = expression
    while current is not None and current.type in ("call_expression", "member_expression"):
        if current.type == "member_expression":
            members.append(text(field(current, "property")))
        current = field(current, "function") or field(current, "object")
    root = text(current) if current is not None and current.type == "identifier" else ""
    return root, members


def _mentions_mock_call(call: Node) -> bool:
    return any(
        node.type == "property_identifier" and text(node).startswith(_MOCK_PREFIXES)
        for node in walk(call)
    )


def _has_big_literal(call: Node) -> bool:
    return any(
        node.type in ("array", "object")
        and sum(1 for child in node.named_children if child.type != "comment") >= _BIG_LITERAL_FLOOR
        for node in walk(call)
    )
