"""JavaScript and TypeScript structural rows and facts from the tree-sitter runner."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from antipasta.core.model.metrics import FileMetrics, MetricType
from antipasta.runners.javascript.structural import StructuralRunner
from antipasta.runners.javascript.structural.facts import module_parts

TS_SOURCE = """\
import { Helper } from "./helper";
let cache = [];
// TODO: tighten this later
const normalize = () => {
  return cache.length;
};

abstract class Account extends Base {
  constructor(name, active = true) {
    this.name = name;
  }

  save(flag: boolean = false, items = []) {
    if (flag) {
      this.writer.persist(this.name);
    }
    cache.push(items.length);
    return items.map(item => item + 1);
  }
}
"""

TEST_SOURCE = """\
test("renders", () => {
  expect(result).toEqual([1, 2, 3, 4, 5, 6, 7, 8]);
  expect(save).toHaveBeenCalledWith(1);
});
"""


def analyze(name: str, source: str) -> FileMetrics:
    return StructuralRunner().analyze(Path(name), content=source)


def values(result: FileMetrics, metric: MetricType) -> dict[str | None, float]:
    """Row values keyed by function (or class) name."""
    return {row.function_name: row.value for row in result.metrics if row.metric_type is metric}


def row(result: FileMetrics, metric: MetricType, name: str | None = None) -> Any:
    return next(
        r
        for r in result.metrics
        if r.metric_type is metric and (name is None or r.function_name == name)
    )


def payloads(result: FileMetrics, kind: str) -> list[dict[str, Any]]:
    return [fact.payload for fact in result.facts if fact.kind == kind]


# ---------------------------------------------------------------------------
# functions and classes


def test_supported_metrics_include_ported_rows() -> None:
    supported = StructuralRunner().supported_metrics
    assert MetricType.FUNCTION_ARITY.value in supported
    assert MetricType.COMMENT_LINES.value in supported
    assert MetricType.LACK_OF_COHESION.value in supported


def test_typescript_functions_classes_and_facts() -> None:
    result = analyze("account.ts", TS_SOURCE)
    assert result.error is None
    assert result.language == "typescript"

    assert row(result, MetricType.COMMENT_LINES).value == 1
    assert row(result, MetricType.MARKER_DENSITY).value > 0
    assert values(result, MetricType.FUNCTION_ARITY)["save"] == 2
    assert values(result, MetricType.BOOLEAN_FLAG_PARAMETERS)["save"] == 1
    assert values(result, MetricType.GLOBAL_STATE_REACH)["save"] == 1
    assert values(result, MetricType.MESSAGE_CHAIN_DEPTH)["save"] >= 1
    assert values(result, MetricType.LACK_OF_COHESION)["Account"] >= 1
    coupling = row(result, MetricType.COUPLING_BETWEEN_OBJECTS, "Account")
    assert coupling.details["approximate"] is True

    (import_fact,) = payloads(result, "import")
    assert import_fact == {"module": "helper", "names": ["Helper"], "level": 1, "scope": "module"}
    (class_fact,) = payloads(result, "class")
    assert class_fact["name"] == "Account"
    assert class_fact["bases"] == ["Base"]
    assert class_fact["decorators"] == ["abstract"]
    callables = {fact["name"]: fact for fact in payloads(result, "callable")}
    assert callables["normalize"]["class_name"] is None
    assert callables["save"]["class_name"] == "Account"
    assert callables["save"]["returns_value"] is True
    assert callables["(anonymous)"]["statements"] == 1  # the map callback


def test_no_row_carries_the_approximate_label_except_coupling() -> None:
    result = analyze("account.ts", TS_SOURCE)
    approximate = {
        r.metric_type for r in result.metrics if r.details and r.details.get("approximate")
    }
    assert approximate == {MetricType.COUPLING_BETWEEN_OBJECTS}


def test_anonymous_functions_are_named_by_what_holds_them() -> None:
    result = analyze(
        "names.js",
        """\
const api = { save() { return 1; }, load: () => 2, ["key"]: function () {} };
module.exports = function () {};
export default () => 3;
class Widget { render = () => this.html; get size() { return 1; } static build() {} }
describe("widgets", () => { it("draws", () => {}); test.each([1])("counts %s", (n) => n); });
""",
    )
    names = set(values(result, MetricType.FUNCTION_STATEMENTS))
    assert {"save", "load", "exports", "default", "render", "size", "build"} <= names
    assert {"widgets", "draws", "counts %s"} <= names
    assert not names & {"describe", "it", "test"}
    (widget,) = payloads(result, "class")
    assert [m["name"] for m in widget["methods"]] == ["render", "size", "build"]


def test_jsx_and_tsx_parse_through_their_own_grammars() -> None:
    component = """\
export const List = ({ items }: Props) => (
  <ul className="list">{items.map((item) => <li key={item.id}>{item.name}</li>)}</ul>
);
"""
    for name in ("list.tsx", "list.jsx"):
        result = analyze(
            name, component if name.endswith(".tsx") else component.replace(": Props", "")
        )
        assert result.error is None
        assert values(result, MetricType.FUNCTION_ARITY)["List"] == 1
        assert values(result, MetricType.FUNCTION_STATEMENTS)["List"] == 1


def test_generators_async_functions_and_decorators() -> None:
    result = analyze(
        "modern.ts",
        """\
async function* stream(source, limit = 10) { yield* source; }
@Component({ selector: "app" })
export class App extends Base implements Runnable {
  @Input() title: string;
  @HostListener("click") onClick(): void { this.clicks++; }
}
""",
    )
    assert values(result, MetricType.FUNCTION_ARITY)["stream"] == 2
    assert row(result, MetricType.FUNCTION_ARITY, "stream").details["defaulted"] == 1
    (app,) = payloads(result, "class")
    assert app["bases"] == ["Base"]
    assert app["decorators"] == ['Component({ selector: "app" })']
    (on_click,) = app["methods"]
    assert on_click["decorators"] == ['HostListener("click")']
    assert on_click["fields_written"] == ["clicks"]
    stream = next(f for f in payloads(result, "callable") if f["name"] == "stream")
    assert stream["returns_value"] is False


def test_abstract_methods_are_declared_stubs_and_cohesion_ignores_them() -> None:
    result = analyze(
        "shape.ts",
        """\
abstract class Shape {
  abstract area(): number;
  describe() { return this.label; }
  move(dx) { this.x += dx; this.y += dx; }
  static unit() { return 1; }
}
""",
    )
    (shape,) = payloads(result, "class")
    stubs = {m["name"]: m["stub"] for m in shape["methods"]}
    assert stubs["area"] == "not_implemented"
    assert stubs["describe"] is None
    cohesion = row(result, MetricType.LACK_OF_COHESION, "Shape")
    assert cohesion.value == 2  # describe (label) and move (x, y) share nothing
    assert cohesion.details["stateless_methods"] == 1  # unit


def test_a_parse_error_costs_only_the_broken_function() -> None:
    result = analyze(
        "broken.js",
        """\
function good() { return 2; }
function bad(a, { return a; }
""",
    )
    assert result.error is None
    assert values(result, MetricType.FUNCTION_STATEMENTS)["good"] == 1
    assert "bad" not in values(result, MetricType.FUNCTION_STATEMENTS)


# ---------------------------------------------------------------------------
# imports


def test_import_forms_and_scopes() -> None:
    result = analyze(
        "imports.ts",
        """\
import React, { useState as useS, useEffect } from "react";
import * as path from "node:path";
import type { Props } from "./types";
export { helper } from "../lib/helper.js";
export * from "./index";
function load() { const { readFile } = require("fs"); return import("./lazy"); }
""",
    )
    imports = {(f["module"], f["level"]): f for f in payloads(result, "import")}
    assert imports[("react", 0)]["names"] == ["React", "useState", "useEffect"]
    assert imports[("node:path", 0)]["names"] == ["path"]
    assert imports[("types", 1)]["scope"] == "type_checking"
    assert imports[("lib.helper", 2)] == {
        "module": "lib.helper",
        "names": ["helper"],
        "level": 2,
        "scope": "module",
    }
    assert imports[("", 1)]["names"] == []  # export * from "./index"
    assert imports[("fs", 0)] == {
        "module": "fs",
        "names": ["readFile"],
        "level": 0,
        "scope": "function",
    }
    assert imports[("lazy", 1)]["scope"] == "function"


def test_module_parts_name_files_the_way_the_import_graph_does() -> None:
    assert module_parts("./a/b.js") == (1, "a.b")
    assert module_parts("../../x/index") == (3, "x")
    assert module_parts("./a/index.ts") == (1, "a")
    assert module_parts("./a/user.service") == (1, "a.user.service")  # a dot is not an extension
    assert module_parts("@scope/pkg/sub") == (0, "@scope.pkg.sub")
    assert module_parts(".") == (1, "")


def test_coupling_counts_imported_names_the_class_mentions() -> None:
    result = analyze(
        "service.ts",
        """\
import { Repo, Clock as Time } from "./infra";
import Logger from "./log";
const fs = require("fs");
class Service { constructor(private repo: Repo) {} run() { Time.now(); new Logger(); } }
""",
    )
    coupling = row(result, MetricType.COUPLING_BETWEEN_OBJECTS, "Service")
    assert coupling.value == 3
    assert coupling.details["classes"] == ["Logger", "Repo", "Time"]
    (service,) = payloads(result, "class")
    assert {"Repo", "Time", "Logger"} <= set(service["referenced_names"])


# ---------------------------------------------------------------------------
# per-function metrics


def test_global_state_reach_counts_mutable_module_bindings_only() -> None:
    result = analyze(
        "state.js",
        """\
let counter = 0;
const registry = new Map();
const LIMIT = 3;
const pattern = /x/;
function touch(n) { counter += n; registry.set(n, LIMIT); return pattern; }
function shadow() { let counter = 1; return counter; }
""",
    )
    reach = values(result, MetricType.GLOBAL_STATE_REACH)
    assert reach["touch"] == 2
    assert reach["shadow"] == 0


def test_boolean_flags_count_only_when_the_body_branches_on_them() -> None:
    result = analyze(
        "flags.ts",
        """\
function stored(verbose = false) { this.verbose = verbose; }
function branched(verbose: boolean, mode) { return verbose ? "a" : mode; }
function looped(again: boolean) { while (again) { again = step(); } }
""",
    )
    flags = values(result, MetricType.BOOLEAN_FLAG_PARAMETERS)
    assert flags == {"stored": 0, "branched": 1, "looped": 1}


def test_chain_depth_flatness_and_linearity() -> None:
    result = analyze(
        "shape.js",
        """\
function chains() { this.a.b.c(); return x.y.z; }
function flat() { const a = load(); const b = save(a); return b; }
function dense() { const t = a * b + c[0]; const u = t; const v = t; return u + v; }
""",
    )
    assert values(result, MetricType.MESSAGE_CHAIN_DEPTH) == {"chains": 2, "flat": 0, "dense": 0}
    assert values(result, MetricType.EXPRESSION_FLATNESS)["flat"] == 1.0
    assert values(result, MetricType.EXPRESSION_FLATNESS)["dense"] < 1.0
    assert values(result, MetricType.PIPELINE_LINEARITY)["flat"] == 1.0
    assert values(result, MetricType.PIPELINE_LINEARITY)["dense"] == 2 / 3  # t is read twice


def test_line_rows() -> None:
    result = analyze(
        "lines.js",
        """\
/* header
   comment */
import a from "a";

export function f(x) {
  if (x) { return 1; } // trailing
  return 2;
}
""",
    )
    assert row(result, MetricType.COMMENT_LINES).value == 3
    assert row(result, MetricType.BLANK_LINES).value == 1
    assert row(result, MetricType.LOGICAL_LINES_OF_CODE).value == 5  # import, f, if, return, return
    assert row(result, MetricType.COMMENT_DENSITY).details == {"comment_lines": 3, "lines": 8}


# ---------------------------------------------------------------------------
# test smells


def test_javascript_test_smell_rows_are_named_by_the_test_title() -> None:
    result = analyze("widget.test.js", TEST_SOURCE)
    assert values(result, MetricType.ASSERTIONS_PER_TEST) == {"renders": 2}
    assert values(result, MetricType.MOCK_CALL_ASSERTIONS) == {"renders": 1}
    assert values(result, MetricType.BIG_LITERAL_ASSERTIONS) == {"renders": 1}


def test_test_smells_need_a_test_path_and_a_test_function() -> None:
    assert values(analyze("widget.js", TEST_SOURCE), MetricType.ASSERTIONS_PER_TEST) == {}
    result = analyze(
        "spec/widget.spec.ts",
        """\
describe("widget", () => {
  beforeEach(() => { expect(setup()).toBeTruthy(); });
  it.each([1, 2])("handles %s", async (n) => {
    await expect(run(n)).resolves.toBe(n);
    assert.equal(spy.callCount, 1);
    sinon.assert.calledOnce(spy);
  });
});
""",
    )
    assert values(result, MetricType.ASSERTIONS_PER_TEST) == {"handles %s": 3}
    assert values(result, MetricType.MOCK_CALL_ASSERTIONS) == {"handles %s": 1}  # calledOnce


# ---------------------------------------------------------------------------
# cases from the review of the tree-sitter port


def test_deeply_nested_expressions_and_statements_do_not_overflow() -> None:
    concatenation = " + ".join(['"a"'] * 1500)
    branches = "".join(f"if (x === {i}) {{ y(); }} else " for i in range(600)) + "{ z(); }"
    nested = "if (a) { " * 400 + "b();" + " }" * 400
    result = analyze("big.js", f"function s() {{ return {concatenation}; }}\n")
    assert values(result, MetricType.FUNCTION_STATEMENTS)["s"] == 1
    result = analyze("chain.js", f"function c(x) {{ {branches} }}\nfunction n(a) {{ {nested} }}\n")
    assert values(result, MetricType.FUNCTION_STATEMENTS)["c"] == 1201
    assert next(f for f in payloads(result, "callable") if f["name"] == "n")["nesting"] == 400


def test_a_for_header_is_not_a_statement_of_the_body() -> None:
    result = analyze(
        "loop.js", "function f(xs) { for (let i = 0; i < xs.length; i++) { use(xs[i]); } }\n"
    )
    assert values(result, MetricType.FUNCTION_STATEMENTS)["f"] == 2  # the loop and the call
    assert values(result, MetricType.GLOBAL_STATE_REACH)["f"] == 0
    assert row(result, MetricType.LOGICAL_LINES_OF_CODE).value == 3


def test_type_only_re_exports_are_not_runtime_edges() -> None:
    result = analyze("index.ts", 'export type { T } from "./t";\nexport { u } from "./u";\n')
    scopes = {f["module"]: f["scope"] for f in payloads(result, "import")}
    assert scopes == {"t": "type_checking", "u": "module"}


def test_module_state_is_decided_by_evidence() -> None:
    result = analyze(
        "evidence.js",
        """\
let config = load();
const logger = new Logger();
const settings = load();
const seen = new Set();
let count = 0;
function read() { return config.name + logger.level; }
function write() { settings.debug = true; seen.add(1); count += 1; }
function shadow() { let count = 5; count += 1; for (const config of []) { use(config); } }
""",
    )
    reach = values(result, MetricType.GLOBAL_STATE_REACH)
    assert reach == {"read": 0, "write": 3, "shadow": 0}


def test_parameter_properties_are_fields_the_constructor_writes() -> None:
    result = analyze(
        "svc.ts",
        """\
class Svc {
  constructor(private repo: Repo, public readonly clock: Clock, plain: number) {}
  find(id) { return this.repo.get(id); }
  now() { return this.clock.now(); }
}
""",
    )
    (svc,) = payloads(result, "class")
    constructor = next(m for m in svc["methods"] if m["name"] == "constructor")
    assert constructor["fields_written"] == ["clock", "repo"]
    assert values(result, MetricType.LACK_OF_COHESION)["Svc"] == 1  # joined through the constructor


def test_a_constructor_alone_is_setup_not_a_responsibility() -> None:
    result = analyze("box.js", "class Box { constructor(v) { this.v = v; } }\n")
    assert values(result, MetricType.LACK_OF_COHESION)["Box"] == 0


def test_a_class_with_one_broken_method_keeps_its_fact() -> None:
    result = analyze("half.js", "class Half { good() { return 1; } bad( { return 2; } }\n")
    (half,) = payloads(result, "class")
    assert half["name"] == "Half"
    assert "good" in [m["name"] for m in half["methods"]]


def test_jest_layouts_and_module_extensions_count_as_test_paths() -> None:
    for name in ("__tests__/widget.js", "src/__tests__/a.mts", "test/x.cjs", "a.spec.mjs"):
        assert values(analyze(name, TEST_SOURCE), MetricType.ASSERTIONS_PER_TEST) == {"renders": 2}


def test_renamed_require_bindings_and_non_null_chains() -> None:
    result = analyze(
        "misc.ts",
        """\
const { Repo: Store } = require("./repo");
class User { save() { Store.put(this); this.a!.b.c(); } }
""",
    )
    assert row(result, MetricType.COUPLING_BETWEEN_OBJECTS, "User").details["classes"] == ["Store"]
    assert values(result, MetricType.MESSAGE_CHAIN_DEPTH)["save"] == 2  # this discount, ! unwrapped
