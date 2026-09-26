"""Tests for the import-graph deriver (adoption plan, Phase 3)."""

from __future__ import annotations

from pathlib import Path

from antipasta.core.derive.import_graph import derive_import_graph
from antipasta.core.model.config import AntipastaConfig, ImportGraphConfig
from antipasta.core.model.derivation import DerivationInput
from antipasta.core.model.violations import ProjectReport
from antipasta.runners.python.structural import StructuralRunner


def _derive(
    root: Path, sources: dict[str, str], config: AntipastaConfig | None = None
) -> list[ProjectReport]:
    runner = StructuralRunner()
    facts_by_file = {}
    for rel, source in sources.items():
        path = root / rel
        facts_by_file[path] = runner.analyze(path, content=source).facts
    return derive_import_graph(
        DerivationInput(
            file_reports=[],
            facts_by_file=facts_by_file,
            root=root,
            config=config or AntipastaConfig(),
        )
    )


def _module_rows(reports: list[ProjectReport], subject: str) -> dict[str, float]:
    report = next(r for r in reports if r.subject == subject)
    return {m.metric_type.value: m.value for m in report.metrics}


CHAIN = {
    "cli.py": "import core\n\ndef main():\n    return core.run()\n",
    "core.py": "from util import helper\n\ndef run():\n    return helper()\n",
    "util.py": "def helper():\n    return 1\n",
}


class TestCouplingMetrics:
    def test_efferent_afferent_instability(self, tmp_path: Path) -> None:
        reports = _derive(tmp_path, CHAIN)

        cli = _module_rows(reports, "cli")
        core = _module_rows(reports, "core")
        util = _module_rows(reports, "util")
        assert (cli["efferent_coupling"], cli["afferent_coupling"]) == (1.0, 0.0)
        assert (core["efferent_coupling"], core["afferent_coupling"]) == (1.0, 1.0)
        assert (util["efferent_coupling"], util["afferent_coupling"]) == (0.0, 1.0)
        assert cli["instability"] == 1.0  # depends, nothing depends on it
        assert util["instability"] == 0.0  # depended upon, depends on nothing
        assert core["instability"] == 0.5

    def test_stable_dependencies_count(self, tmp_path: Path) -> None:
        # util (stable, I=0) imports cli (unstable, I=1): the wrong direction.
        sources = {
            "cli.py": "def main():\n    return 1\n",
            "util.py": "import cli\n\ndef helper():\n    return cli.main()\n",
        }
        reports = _derive(tmp_path, sources)

        util = _module_rows(reports, "util")
        assert util["stable_dependencies_violations"] == 0.0  # util IS the unstable one here

    def test_relative_import_resolution(self, tmp_path: Path) -> None:
        sources = {
            "pkg/__init__.py": "",
            "pkg/alpha.py": "from . import beta\n\ndef go():\n    return beta.run()\n",
            "pkg/beta.py": "def run():\n    return 1\n",
        }
        reports = _derive(tmp_path, sources)

        alpha = _module_rows(reports, "pkg.alpha")
        assert alpha["efferent_coupling"] == 1.0
        beta = _module_rows(reports, "pkg.beta")
        assert beta["afferent_coupling"] == 1.0

    def test_prefix_stripping_for_src_layout(self, tmp_path: Path) -> None:
        # Analyzed root IS the package (src/myproj): absolute imports carry a
        # leading package name the module table lacks. Stripping applies ONLY
        # to that package's own name — pydry.model must stay external.
        root = tmp_path / "myproj"
        root.mkdir()
        sources = {
            "core/engine.py": (
                "from myproj.core import model\nimport pydry.model\n\n"
                "def go():\n    return model.M\n"
            ),
            "core/model.py": "M = 1\n",
        }
        reports = _derive(root, sources)

        engine = _module_rows(reports, "core.engine")
        assert engine["efferent_coupling"] == 1.0


class TestCycles:
    CYCLE = {
        "alpha.py": "import beta\n\ndef a():\n    return beta.b\n",
        "beta.py": "import alpha\n\ndef b():\n    return alpha.a\n",
        "loner.py": "def c():\n    return 1\n",
    }

    def test_cycle_reported_informationally(self, tmp_path: Path) -> None:
        reports = _derive(tmp_path, self.CYCLE)

        cycles = [r for r in reports if r.subject.startswith("cycle:")]
        assert len(cycles) == 1
        assert cycles[0].subject == "cycle: alpha <-> beta"
        assert cycles[0].metrics[0].value == 2.0
        assert cycles[0].violations == []  # no config -> observation only

    def test_cycle_violates_with_config(self, tmp_path: Path) -> None:
        config = AntipastaConfig(import_graph=ImportGraphConfig())
        reports = _derive(tmp_path, self.CYCLE, config)

        cycle = next(r for r in reports if r.subject.startswith("cycle:"))
        assert cycle.has_violations

    def test_acyclic_graph_reports_no_cycles(self, tmp_path: Path) -> None:
        reports = _derive(tmp_path, CHAIN)

        assert not [r for r in reports if r.subject.startswith("cycle:")]


class TestPackageRollup:
    def test_package_coupling(self, tmp_path: Path) -> None:
        sources = {
            "app/cli.py": "from lib import util\n\ndef main():\n    return util.go()\n",
            "lib/util.py": "def go():\n    return 1\n",
        }
        reports = _derive(tmp_path, sources)

        app = _module_rows(reports, "package app")
        lib = _module_rows(reports, "package lib")
        assert app["efferent_coupling"] == 1.0
        assert lib["afferent_coupling"] == 1.0


class TestAncestorEdges:
    def test_child_importing_ancestor_is_not_an_edge(self, tmp_path: Path) -> None:
        # The classic package re-export loop: pkg/__init__ imports its child,
        # the child imports the parent namespace back. Vicious? No — plumbing.
        sources = {
            "pkg/__init__.py": "from pkg import main\n",
            "pkg/main.py": "import pkg\n\ndef go():\n    return pkg\n",
        }
        reports = _derive(tmp_path, sources)

        assert not [r for r in reports if r.subject.startswith("cycle:")]
        main = _module_rows(reports, "pkg.main")
        assert main["efferent_coupling"] == 0.0  # ancestor edge dropped

    def test_sibling_cycles_still_detected(self, tmp_path: Path) -> None:
        sources = {
            "pkg/__init__.py": "",
            "pkg/alpha.py": "from pkg import beta\n",
            "pkg/beta.py": "from pkg import alpha\n",
        }
        reports = _derive(tmp_path, sources)

        cycles = [r for r in reports if r.subject.startswith("cycle:")]
        assert len(cycles) == 1  # genuinely mutual siblings still report


class TestGraphHygiene:
    def test_self_imports_dropped_and_empty_ok(self, tmp_path: Path) -> None:
        sources = {"only.py": "import only\n\ndef go():\n    return 1\n"}
        reports = _derive(tmp_path, sources)

        only = _module_rows(reports, "only")
        assert only["efferent_coupling"] == 0.0

    def test_external_imports_ignored(self, tmp_path: Path) -> None:
        sources = {"user.py": "import json\nfrom django import Model\n\ndef go():\n    return 1\n"}
        reports = _derive(tmp_path, sources)

        user = _module_rows(reports, "user")
        assert user["efferent_coupling"] == 0.0


class TestResolutionScope:
    def test_stdlib_name_does_not_collide_inside_a_package_root(self, tmp_path: Path) -> None:
        # asyncio has subprocess.py and events.py does ``import subprocess``
        # (the standard library one). Inside a package root, a bare absolute
        # import is never the sibling module.
        root = tmp_path / "pkg"
        root.mkdir()
        sources = {
            "__init__.py": "",
            "subprocess.py": "def run():\n    return 1\n",
            "events.py": "import subprocess\nfrom pkg import subprocess as own\n",
        }
        reports = _derive(root, sources)

        events = _module_rows(reports, "events")
        assert events["efferent_coupling"] == 1.0  # only the ``from pkg`` form
        assert _module_rows(reports, "subprocess")["afferent_coupling"] == 1.0

    def test_bare_absolute_import_resolves_outside_a_package_root(self, tmp_path: Path) -> None:
        # A plain directory root (src layout, or a loose collection of modules)
        # addresses its modules by their bare names.
        sources = {"a.py": "import b\n", "b.py": "x = 1\n"}
        reports = _derive(tmp_path, sources)

        assert _module_rows(reports, "a")["efferent_coupling"] == 1.0

    def test_deferred_imports_are_not_edges(self, tmp_path: Path) -> None:
        sources = {
            "a.py": (
                "from typing import TYPE_CHECKING\n"
                "if TYPE_CHECKING:\n    import b\n\n"
                "def go():\n    import c\n    return c.run()\n"
            ),
            "b.py": "import a\n",
            "c.py": "def run():\n    return 1\n",
        }
        reports = _derive(tmp_path, sources)

        a = _module_rows(reports, "a")
        assert a["efferent_coupling"] == 0.0
        assert a["deferred_imports"] == 2.0
        assert not [r for r in reports if r.subject.startswith("cycle:")]
        row = next(
            m
            for r in reports
            if r.subject == "a"
            for m in r.metrics
            if m.metric_type.value == "deferred_imports"
        )
        assert row.details == {"targets": ["b", "c"]}

    def test_conditional_module_level_imports_are_edges(self, tmp_path: Path) -> None:
        sources = {
            "a.py": "try:\n    import b\nexcept ImportError:\n    b = None\n",
            "b.py": "x = 1\n",
        }
        reports = _derive(tmp_path, sources)

        assert _module_rows(reports, "a")["efferent_coupling"] == 1.0

    def test_stable_dependencies_row_names_offending_targets(self, tmp_path: Path) -> None:
        # core (stable: imported by two) depends on leaf (unstable: imports two,
        # imported by core only).
        sources = {
            "x.py": "import core\n",
            "y.py": "import core\n",
            "core.py": "import leaf\n",
            "leaf.py": "import p\nimport q\n",
            "p.py": "",
            "q.py": "",
        }
        reports = _derive(tmp_path, sources)

        row = next(
            m
            for r in reports
            if r.subject == "core"
            for m in r.metrics
            if m.metric_type.value == "stable_dependencies_violations"
        )
        assert row.value == 1.0
        assert row.details == {"tolerance": 0.2, "targets": ["leaf"]}


class TestJavaScriptModules:
    """JavaScript files are named the way their imports spell them."""

    def test_directory_imports_and_dotted_file_names_resolve(self, tmp_path: Path) -> None:
        from antipasta.runners.javascript.structural import StructuralRunner as JavaScriptRunner

        sources = {
            "main.ts": 'import { A } from "./a";\nimport { S } from "./a/user.service";\n'
            'import { u } from "./lib/util.js";\nexport const run = () => A(S(u()));\n',
            "a/index.ts": "export function A(x) { return x; }\n",
            "a/user.service.ts": "export function S(x) { return x; }\n",
            "lib/util.ts": "export function u() { return 1; }\n",
        }
        runner = JavaScriptRunner()
        facts_by_file = {
            tmp_path / rel: runner.analyze(tmp_path / rel, content=src).facts
            for rel, src in sources.items()
        }
        reports = derive_import_graph(
            DerivationInput(
                file_reports=[],
                facts_by_file=facts_by_file,
                root=tmp_path,
                config=AntipastaConfig(),
            )
        )
        assert _module_rows(reports, "main")["efferent_coupling"] == 3
        for target in ("a", "a.user.service", "lib.util"):
            assert _module_rows(reports, target)["afferent_coupling"] == 1, target
