"""Class facts and the class-scope rows: cohesion input and coupling."""

from __future__ import annotations

from typing import Any

from tree_sitter import Node

from antipasta.runners.javascript.structural.parse import (
    child_of_type,
    field,
    has_token,
    text,
    walk,
)
from antipasta.runners.javascript.structural.structure import Class, Function

_RECEIVERS = frozenset({"this", "super"})
_REFERENCE_TYPES = frozenset({"identifier", "type_identifier"})


def class_payload(cls: Class) -> dict[str, Any]:
    return {
        "name": cls.name,
        "lineno": cls.line,
        "bases": list(cls.bases),
        "decorators": (["abstract"] if cls.abstract else []) + _decorators(cls.node),
        "keywords": [],
        "methods": [method_payload(m) for m in cls.methods] + _abstract_signatures(cls.node),
        # Every name the class body reads; the class registry resolves these
        # to analyzed classes for coupling.
        "referenced_names": sorted(referenced_names(cls.node)),
    }


def _decorators(node: Node) -> list[str]:
    """Decorators on the node, on the ``export`` wrapping it, or written
    before it in a class body (where the grammar keeps them as siblings)."""
    holders = [node]
    if node.parent is not None and node.parent.type == "export_statement":
        holders.append(node.parent)
    own = [
        text(child).lstrip("@")
        for holder in holders
        for child in holder.named_children
        if child.type == "decorator"
    ]
    return _preceding_decorators(node) + own


def _preceding_decorators(member: Node) -> list[str]:
    if member.parent is None or member.parent.type != "class_body":
        return []
    found: list[str] = []
    sibling = member.prev_named_sibling
    while sibling is not None and sibling.type == "decorator":
        found.insert(0, text(sibling).lstrip("@"))
        sibling = sibling.prev_named_sibling
    return found


def _abstract_signatures(node: Node) -> list[dict[str, Any]]:
    """TypeScript ``abstract`` methods: declared, no behavior."""
    body = field(node, "body")
    if body is None:
        return []
    return [
        {
            "name": text(field(member, "name")),
            "decorators": ["abstract"],
            "fields_read": [],
            "fields_written": [],
            "calls_local": [],
            "stub": "not_implemented",
        }
        for member in body.named_children
        if member.type == "abstract_method_signature"
    ]


def method_payload(method: Function) -> dict[str, Any]:
    """What a method reads, writes and calls through ``this``; the cohesion input."""
    fields_read: set[str] = set()
    fields_written: set[str] = set()
    calls_local: set[str] = set()
    for node in walk(method.node):
        if not _is_receiver_member(node):
            continue
        name = text(field(node, "property"))
        if _is_called(node):
            calls_local.add(name)
        elif _is_written(node):
            fields_written.add(name)
        else:
            fields_read.add(name)
    properties = _parameter_properties(method) if method.name == "constructor" else []
    fields_written.update(properties)
    fields_read -= calls_local
    return {
        "name": method.name,
        "decorators": _decorators(_member(method)),
        "fields_read": sorted(fields_read),
        "fields_written": sorted(fields_written),
        "calls_local": sorted(calls_local),
        "stub": "empty" if _is_empty_body(method) and not properties else None,
    }


def _parameter_properties(constructor: Function) -> list[str]:
    """TypeScript ``constructor(private repo: Repo)`` declares and assigns ``repo``."""
    names = []
    for parameter in constructor.params:
        modified = child_of_type(parameter, "accessibility_modifier") or has_token(
            parameter, "readonly"
        )
        pattern = field(parameter, "pattern")
        if modified and pattern is not None and pattern.type == "identifier":
            names.append(text(pattern))
    return names


def _member(method: Function) -> Node:
    """The class member: the method itself, or the field holding an arrow."""
    holder = method.node.parent
    return holder if method.node.type != "method_definition" and holder is not None else method.node


def _is_receiver_member(node: Node) -> bool:
    receiver = field(node, "object")
    return node.type == "member_expression" and receiver is not None and receiver.type in _RECEIVERS


def _is_called(node: Node) -> bool:
    parent = node.parent
    if parent is None or parent.type != "call_expression":
        return False
    return field(parent, "function") == node


def _is_written(node: Node) -> bool:
    parent = node.parent
    if parent is None:
        return False
    if parent.type in ("assignment_expression", "augmented_assignment_expression"):
        return field(parent, "left") == node
    return parent.type == "update_expression"


def _is_empty_body(method: Function) -> bool:
    body = method.body
    return body.type == "statement_block" and not any(
        child.type != "comment" for child in body.named_children
    )


def referenced_names(node: Node) -> set[str]:
    """Identifiers and type names read anywhere in the class."""
    return {text(n) for n in walk(node) if n.type in _REFERENCE_TYPES}


def coupling_between_objects(cls: Class, imported: set[str]) -> tuple[int, list[str]]:
    """Imported names the class body mentions; approximate, no type inference."""
    coupled = sorted(referenced_names(cls.node) & imported)
    return len(coupled), coupled[:10]
