"""Expression-shape analyzers: chain depth, flatness, pipeline linearity,
call names. The weights match the Python structural runner; see docs/metrics-design.md."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator

from tree_sitter import Node

from antipasta.runners.javascript.structural.parse import field, text, walk
from antipasta.runners.javascript.structural.structure import (
    SCOPE_TYPES,
    WRAPPERS,
    Function,
    is_statement,
    own_statements,
)

# Raw computation weighs 2; a call reads as prose and weighs 1; negation,
# awaiting, spreading and literals are free.
_OPERATIONS = frozenset({
    "binary_expression",
    "ternary_expression",
    "subscript_expression",
    "arrow_function",
    "function_expression",
    "generator_function",
})
_CALLS = frozenset({"call_expression", "new_expression"})
_BLOCKS = frozenset({
    "statement_block",
    "else_clause",
    "catch_clause",
    "finally_clause",
    "switch_body",
    "class_body",
})
_FREE_CHAIN_ROOTS = frozenset({"this", "super"})
_PATTERNS = frozenset({"object_pattern", "array_pattern", "rest_pattern"})
_LOADS = frozenset({"identifier", "shorthand_property_identifier"})
_ASSIGNMENTS = frozenset({
    "assignment_expression",
    "augmented_assignment_expression",
    "assignment_pattern",
})


def own_expressions(statement: Node) -> list[Node]:
    """Expression nodes belonging to ``statement``: not those of nested
    statements, blocks, or scopes (a nested function is itself included, as
    one lambda-shaped operation, but not entered)."""
    nodes: list[Node] = []
    stack = [statement] if not is_statement(statement) else _expression_roots(statement)
    while stack:
        node = stack.pop()
        if is_statement(node) or node.type in _BLOCKS or node.type == "comment":
            continue
        nodes.append(node)
        if node.type not in SCOPE_TYPES:
            stack.extend(node.named_children)
    return nodes


def _expression_roots(statement: Node) -> list[Node]:
    """A statement's direct children; a ``for`` header's declaration and
    condition are unwrapped, since the grammar types them as statements."""
    if statement.type != "for_statement":
        return list(statement.named_children)
    roots = []
    for child in statement.named_children:
        if child == field(statement, "body"):
            continue
        roots.extend(child.named_children if is_statement(child) else [child])
    return roots


def identifiers(node: Node | None) -> set[str]:
    """Every identifier read or written under ``node``."""
    if node is None:
        return set()
    found = {text(n) for n in walk(node) if n.type in _LOADS}
    if node.type in _LOADS:
        found.add(text(node))
    return found


def names_in(statement: Node) -> set[str]:
    """Identifiers among the statement's own expressions, loaded or stored."""
    return {text(node) for node in own_expressions(statement) if _is_name(node)}


def _is_name(node: Node) -> bool:
    return node.type in _LOADS or node.type == "shorthand_property_identifier_pattern"


def is_store(node: Node) -> bool:
    """Whether a name node is being bound or assigned rather than read."""
    parent = node.parent
    if parent is None:
        return False
    if node.type == "shorthand_property_identifier_pattern" or parent.type in _PATTERNS:
        return True
    if parent.type in ("variable_declarator", "for_in_statement"):
        return field(parent, "name" if parent.type == "variable_declarator" else "left") == node
    if parent.type in _ASSIGNMENTS:
        return field(parent, "left") == node
    if parent.type == "pair_pattern":
        return field(parent, "value") == node
    return parent.type == "update_expression"


def _operation_weight(statement: Node) -> int:
    weight = 0
    for node in own_expressions(statement):
        if node.type in _CALLS:
            weight += 1
        elif node.type in _OPERATIONS:
            weight += 2
    return weight


def expression_flatness(function: Function) -> float:
    """Fraction of own statements within the one-idea budget (weight at most 1)."""
    statements = own_statements(function)
    if not statements:
        return 1.0
    flat = sum(1 for statement in statements if _operation_weight(statement) <= 1)
    return flat / len(statements)


def total_computation_weight(function: Function) -> int:
    """Raw computation over the function's own statements, calls excluded."""
    return sum(
        2
        for statement in own_statements(function)
        for node in own_expressions(statement)
        if node.type in _OPERATIONS
    )


def max_chain_depth(function: Function) -> int:
    """Deepest member chain: ``a.b()`` is 1, ``a.b.c.d()`` is 3; ``this`` and
    ``super`` give the first hop free."""
    return max(
        (
            _chain_depth(node)
            for statement in own_statements(function)
            for node in own_expressions(statement)
            if node.type == "member_expression"
        ),
        default=0,
    )


def _chain_depth(member: Node) -> int:
    depth = 0
    current: Node | None = member
    while current is not None:
        if current.type == "member_expression":
            depth += 1
            current = field(current, "object")
        elif current.type == "call_expression":
            current = field(current, "function")
        elif current.type in WRAPPERS and current.named_children:
            current = current.named_children[0]
        else:
            break
    if current is not None and current.type in _FREE_CHAIN_ROOTS:
        depth -= 1
    return depth


def pipeline_linearity(function: Function) -> float:
    """Fraction of assigned local names assigned once and read once."""
    assigned: Counter[str] = Counter()
    loaded: Counter[str] = Counter()
    for node in _name_nodes(function):
        (assigned if is_store(node) else loaded)[text(node)] += 1
    if not assigned:
        return 1.0
    linear = sum(1 for name, count in assigned.items() if count == 1 and loaded[name] == 1)
    return linear / len(assigned)


def _name_nodes(function: Function) -> Iterator[Node]:
    for statement in own_statements(function):
        yield from (node for node in own_expressions(statement) if _is_name(node))


def call_names(function: Function) -> list[str]:
    """Plain calls and constructor calls by name, plus ``this``/``super`` method calls."""
    names: set[str] = set()
    for statement in own_statements(function):
        for node in own_expressions(statement):
            if node.type in _CALLS:
                called = _called_name(field(node, "function") or field(node, "constructor"))
                if called:
                    names.add(called)
    return sorted(names)


def _called_name(callee: Node | None) -> str | None:
    if callee is None:
        return None
    if callee.type == "identifier":
        return text(callee)
    receiver = field(callee, "object")
    if callee.type == "member_expression" and receiver and receiver.type in _FREE_CHAIN_ROOTS:
        return text(field(callee, "property"))
    return None


def returns_value(function: Function) -> bool:
    if function.body.type != "statement_block":
        return True
    return any(
        statement.type == "return_statement"
        and any(child.type != "comment" for child in statement.named_children)
        for statement in own_statements(function)
    )
