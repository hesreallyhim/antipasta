"""Line-shaped rows: logical lines, comment lines, blank lines, debt markers."""

from __future__ import annotations

import re

from tree_sitter import Node

from antipasta.runners.javascript.structural.parse import field, text, walk
from antipasta.runners.javascript.structural.structure import FIELD_TYPES, is_statement

_MARKER_PATTERN = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b")
_MEMBERS = FIELD_TYPES | {"method_definition"}


def comment_lines_and_markers(root: Node) -> tuple[int, int]:
    """Distinct lines holding a comment, and TODO/FIXME/HACK/XXX markers."""
    lines: set[int] = set()
    markers = 0
    for node in walk(root):
        if node.type == "comment":
            lines.update(range(node.start_point.row, node.end_point.row + 1))
            markers += len(_MARKER_PATTERN.findall(text(node)))
    return len(lines), markers


def blank_lines(content: str) -> int:
    return sum(1 for line in content.splitlines() if not line.strip())


def logical_lines(root: Node) -> int:
    """Statements, declarations and class members, wherever they sit."""
    return sum(1 for node in walk(root) if _is_logical_line(node))


def _is_logical_line(node: Node) -> bool:
    parent = node.parent
    if parent is not None and parent.type == "for_statement" and field(parent, "body") != node:
        return False  # the header of a for loop
    if node.type == "export_statement":  # a wrapped declaration counts itself
        return field(node, "declaration") is None
    return node.type in _MEMBERS or is_statement(node)
