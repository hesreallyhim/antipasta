"""Fact extraction: imports, callables, classes.

Facts are path- and configuration-independent, and imports are stored
unresolved; see docs/architecture.md.
"""

from __future__ import annotations

from typing import Any

from tree_sitter import Node

from antipasta.core.model.metrics import FactRow
from antipasta.runners.javascript.structural.classes import class_payload
from antipasta.runners.javascript.structural.expressions import (
    call_names,
    returns_value,
    total_computation_weight,
)
from antipasta.runners.javascript.structural.parse import (
    child_of_type,
    field,
    has_token,
    string_value,
    text,
    walk,
)
from antipasta.runners.javascript.structural.structure import (
    FUNCTION_TYPES,
    Class,
    Function,
    max_nesting,
    own_statements,
)

_SOURCE_EXTENSIONS = (
    ".d.ts",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".cjs",
    ".mts",
    ".cts",
    ".json",
)


def extract_facts(root: Node, functions: list[Function], classes: list[Class]) -> list[FactRow]:
    return [
        *import_facts(root),
        *[FactRow(kind="callable", payload=_callable_payload(f)) for f in functions],
        *[FactRow(kind="class", payload=class_payload(c)) for c in classes],
    ]


# ----------------------------------------------------------------------------
# imports


def import_facts(root: Node) -> list[FactRow]:
    """``import``, ``export ... from``, ``require(...)`` and ``import(...)``.

    ``scope`` is ``module`` for imports that run at load time, ``function``
    for those inside a function body, and ``type_checking`` for
    ``import type``; only module-scope imports are dependency edges.
    """
    facts = []
    for node in walk(root):
        source, names = _import_source(node)
        if source is not None:
            facts.append(_import_fact(source, names, _scope(node)))
    return facts


def _import_source(node: Node) -> tuple[str | None, list[str]]:
    if node.type in ("import_statement", "export_statement"):
        return string_value(field(node, "source")), _clause_names(node)
    if node.type == "call_expression" and _is_dynamic_import(node):
        arguments = field(node, "arguments")
        first = arguments.named_children[0] if arguments and arguments.named_children else None
        return string_value(first), _required_names(node)
    return None, []


def _is_dynamic_import(call: Node) -> bool:
    callee = field(call, "function")
    return callee is not None and (callee.type == "import" or text(callee) == "require")


def _clause_names(statement: Node) -> list[str]:
    """Imported names as written in the source module (aliases are local)."""
    names = []
    for node in walk(statement, prune=lambda n: n.type == "string"):
        if node.type in ("import_specifier", "export_specifier"):
            names.append(text(field(node, "name")))
        elif node.type == "namespace_import" or _is_default_import(node):
            names.append(text(child_of_type(node, "identifier") or node))
    return names


def _is_default_import(node: Node) -> bool:
    parent = node.parent
    return node.type == "identifier" and parent is not None and parent.type == "import_clause"


def _required_names(call: Node) -> list[str]:
    """``const { a, b: c } = require("m")`` binds a and c."""
    pattern = _declared_as(call)
    if pattern is None or pattern.type != "object_pattern":
        return []
    names = []
    for child in pattern.named_children:
        bound = field(child, "value") if child.type == "pair_pattern" else child
        if bound is not None and bound.type.endswith(("identifier", "identifier_pattern")):
            names.append(text(bound))
    return names


def _declared_as(value: Node) -> Node | None:
    """The binding pattern of ``const <pattern> = <value>``."""
    holder = value.parent
    if holder is None or holder.type != "variable_declarator":
        return None
    return field(holder, "name")


def _scope(node: Node) -> str:
    if node.type in ("import_statement", "export_statement") and has_token(node, "type"):
        return "type_checking"
    parent = node.parent
    while parent is not None:
        if parent.type in FUNCTION_TYPES:
            return "function"
        parent = parent.parent
    return "module"


def _import_fact(specifier: str, names: list[str], scope: str) -> FactRow:
    level, module = module_parts(specifier)
    return FactRow(
        kind="import", payload={"module": module, "names": names, "level": level, "scope": scope}
    )


def module_parts(specifier: str) -> tuple[int, str]:
    """``./a/b.js`` is level 1 module ``a.b``; ``../x`` is level 2; a bare
    package is level 0. A source extension and a trailing ``index`` are
    dropped, matching how ``core/derive/paths.module_name`` names the files."""
    segments = [segment for segment in specifier.split("/") if segment not in {".", "..", ""}]
    level = 1 + specifier.count("..") if specifier.startswith(".") else 0
    if segments:
        segments[-1] = _strip_extension(segments[-1])
    if segments and segments[-1] == "index":
        segments.pop()
    return level, ".".join(segments)


def _strip_extension(segment: str) -> str:
    for extension in _SOURCE_EXTENSIONS:
        if segment.endswith(extension) and len(segment) > len(extension):
            return segment[: -len(extension)]
    return segment


def imported_local_names(root: Node) -> set[str]:
    """Names an import binds locally: aliases, defaults, namespaces, and
    ``require`` bindings."""
    names: set[str] = set()
    for node in walk(root):
        if node.type in ("import_specifier", "export_specifier"):
            names.add(text(field(node, "alias") or field(node, "name")))
        elif node.type == "namespace_import" or _is_default_import(node):
            names.add(text(child_of_type(node, "identifier") or node))
        elif node.type == "call_expression" and _is_dynamic_import(node):
            names.update(_bound_names(node))
    return names


def _bound_names(value: Node) -> list[str]:
    """``const x = value`` binds x; ``const { a, b } = value`` binds a and b."""
    declared = _declared_as(value)
    if declared is not None and declared.type == "identifier":
        return [text(declared)]
    return _required_names(value)


# ----------------------------------------------------------------------------
# callables


def _callable_payload(function: Function) -> dict[str, Any]:
    return {
        "name": function.name,
        "lineno": function.line,
        "is_method": function.is_method,
        "class_name": function.class_name,
        "call_names": call_names(function),
        "computation_weight": total_computation_weight(function),
        "statements": len(own_statements(function)),
        "nesting": max_nesting(function),
        "returns_value": returns_value(function),
        "return_annotation": function.return_annotation,
        "stub": stub_kind(function),
    }


def stub_kind(function: Function) -> str | None:
    """``empty`` for a body with no statements; ``None`` when the body does something."""
    return "empty" if not own_statements(function) else None
