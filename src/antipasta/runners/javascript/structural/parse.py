"""Parse JavaScript and TypeScript with tree-sitter, plus the node helpers the
other modules share. One parser per grammar, built on first use."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from functools import cache
from pathlib import Path

from tree_sitter import Language, Node, Parser

_GRAMMARS = {
    ".ts": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".tsx": "tsx",
}


def grammar_for(path: Path) -> str:
    """``typescript``, ``tsx`` or ``javascript`` (which also covers JSX)."""
    return _GRAMMARS.get(path.suffix.lower(), "javascript")


@cache
def _parser(grammar: str) -> Parser:
    if grammar == "javascript":
        import tree_sitter_javascript

        pointer = tree_sitter_javascript.language()
    else:
        import tree_sitter_typescript

        pointer = (
            tree_sitter_typescript.language_tsx()
            if grammar == "tsx"
            else tree_sitter_typescript.language_typescript()
        )
    return Parser(Language(pointer))


def parse(content: str, path: Path) -> Node:
    """The root node of ``content`` parsed with the grammar ``path`` implies."""
    return _parser(grammar_for(path)).parse(content.encode("utf-8")).root_node


def text(node: Node | None) -> str:
    return (node.text or b"").decode("utf-8", "replace") if node is not None else ""


def line(node: Node) -> int:
    """1-based line of the node's first character."""
    return node.start_point.row + 1


def field(node: Node, name: str) -> Node | None:
    return node.child_by_field_name(name)


def child_of_type(node: Node, *types: str) -> Node | None:
    """The first named child whose type is one of ``types``."""
    return next((child for child in node.named_children if child.type in types), None)


def has_token(node: Node, token: str) -> bool:
    """Whether an anonymous child (a keyword such as ``abstract``) is present."""
    return any(not child.is_named and child.type == token for child in node.children)


def walk(node: Node, prune: Callable[[Node], bool] = lambda _: False) -> Iterator[Node]:
    """Named descendants of ``node`` in source order.

    A descendant for which ``prune`` is true is yielded but not entered.
    """
    stack = list(reversed(node.named_children))
    while stack:
        current = stack.pop()
        yield current
        if not prune(current):
            stack.extend(reversed(current.named_children))


def string_value(node: Node | None) -> str | None:
    """The contents of a string or template literal, without quotes."""
    if node is None:
        return None
    if node.type == "string":
        return "".join(text(part) for part in node.named_children if part.type != "comment")
    if node.type == "template_string":
        return text(node)[1:-1]
    return None
