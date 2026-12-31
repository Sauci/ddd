"""The layers of ``src/ddd`` as data, and a walk of every module's imports against them.

A layering that only the documentation states rots the first time somebody is in a hurry, so this
file holds it: one row for every module says which layer it belongs to, one row for every layer
says which layers it may import, and the walk below reads every import of every module - at the
top of the file or deferred into a function, spelled absolute or relative, ``from ddd import x``
where ``x`` is a module - and fails on one the table does not allow, leaving out only what sits
under ``if TYPE_CHECKING:``, which nothing runs. Those it keeps in a list of their own, and a test
holds the ones of ``loading``, ``analysis``, ``ir``, ``diagnostics``, ``elf``, ``addresses``,
everything under ``backends/`` and everything under ``toolbox/`` to the same table as what runs;
in the other modules what sits under ``if TYPE_CHECKING:`` is not read.

Two lists record what is wrong today and only ever shrink. :data:`RATCHET` holds the pairs of
modules that import against the table, and :data:`CYCLES` the groups of modules that import one
another round and round; a pair or a group the walk no longer finds fails the test just as a new
one does, so the move that mends one deletes its entry in its own commit.

The edit layer is the engine of ``editing.py`` and what is built on it: the plans, the read
models and the finders of findings. ``lsp`` and ``gui`` sit above it, the two front ends that
turn what it says into a protocol and into pages, and neither may import the other. A module in
``src/ddd`` that has no row fails the test, so whoever adds a module must pick its layer.
"""

from __future__ import annotations

import ast
import functools
import os
import re
import subprocess
import sys
import types
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest

from conftest import source_files

SOURCE: Final = Path(__file__).resolve().parents[1] / "src"
PLUGINS: Final = "ddd.plugins"
"""The one module that may load another by name at run time: it loads what a description file or
an installed distribution names, which no import statement can say."""


LOAD_NAMES: Final = frozenset({"import_module", "__import__"})
"""The functions that load a module by a name computed at run time."""
LOADERS: Final = frozenset({"importlib", "builtins"})
"""The modules that hold them; the rest of ``importlib`` (``util``, ``metadata``, ``resources``)
loads no module of ddd by name."""


def _layer(*layers: str) -> frozenset[str]:
    return frozenset(layers)


_CORE: Final = ("leaf", "scanner", "models", "diagnostics", "ir", "plugins", "loading", "analysis")
"""The layers every layer above them may import, bottom to top."""

LAYERS: Final[Mapping[str, frozenset[str]]] = {
    # Imports nothing of ddd, not even another leaf.
    "leaf": _layer(),
    # The scan of a json text: it reads the grammar of a pointer, which is a leaf's, and nothing
    # else.
    "scanner": _layer("leaf"),
    "models": _layer("leaf", "models"),
    # ir, plugins and loading each import the ones before them in this order, diagnostics
    # included; the loader does not import the ir.
    "diagnostics": _layer("leaf", "models"),
    # The package's own module, a facade over the diagnostics.
    "facade": _layer("diagnostics"),
    "ir": _layer("leaf", "models", "diagnostics"),
    "plugins": _layer("leaf", "models", "diagnostics", "ir"),
    "loading": _layer("leaf", "models", "diagnostics", "plugins"),
    # The comparison, the analysis, the types of an image, their agreement with a description and
    # the deliveries.
    "analysis": _layer(*_CORE),
    # The three parts of the backends, in which the c one never names the a2l one or the other
    # way round, and neither reaches up to the loader, the analysis or the front ends.
    "backend_base": _layer("leaf", "models", "diagnostics", "ir"),
    "backend_c": _layer("leaf", "models", "diagnostics", "ir", "backend_base", "backend_c"),
    "backend_a2l": _layer("leaf", "models", "diagnostics", "ir", "backend_base", "backend_a2l"),
    "backends": _layer(
        "leaf",
        "models",
        "diagnostics",
        "ir",
        "backend_base",
        "backend_c",
        "backend_a2l",
        "backends",
    ),
    # No backend, no edit layer.
    "toolbox": _layer(*_CORE, "toolbox"),
    # No backend, no toolbox.
    "edit": _layer(*_CORE, "edit"),
    # The two front ends: the edit layer and below, the package's facade, and never each other,
    # the command line or a backend.
    "lsp": _layer(*_CORE, "edit", "facade", "lsp"),
    "gui": _layer(*_CORE, "edit", "facade", "gui"),
    # The command line may import anything: it is where the pieces are put together.
    "cli": _layer(
        *_CORE,
        "backend_base",
        "backend_c",
        "backend_a2l",
        "backends",
        "toolbox",
        "edit",
        "lsp",
        "gui",
        "facade",
        "cli",
    ),
    "entry": _layer("cli"),
}

MODULES: Final[Mapping[str, str]] = {
    # leaves
    "ddd.build_info": "leaf",
    "ddd.difflib_lock": "leaf",
    "ddd.elf": "leaf",
    "ddd.file_names": "leaf",
    "ddd.names": "leaf",
    "ddd.paths": "leaf",
    "ddd.pointers": "leaf",
    # the scanner of a json text: what a leaf asks of the pointers' grammar and no more
    "ddd.ranges": "scanner",
    # models
    "ddd.models": "models",
    "ddd.models.a2l_keywords": "models",
    "ddd.models.common": "models",
    "ddd.models.component": "models",
    "ddd.models.constants": "models",
    "ddd.models.conversion": "models",
    "ddd.models.kinds": "models",
    "ddd.models.objects": "models",
    "ddd.models.project": "models",
    "ddd.models.rasters": "models",
    "ddd.models.refusals": "models",
    "ddd.models.reserved": "models",
    "ddd.models.schema": "models",
    "ddd.models.sections": "models",
    "ddd.models.types": "models",
    "ddd.models.units": "models",
    # the pipeline, in the order each imports the ones before it
    "ddd.diagnostics": "diagnostics",
    "ddd.ir": "ir",
    "ddd.plugins": "plugins",
    "ddd.loading": "loading",
    "ddd.addresses": "analysis",
    "ddd.agreement": "analysis",
    "ddd.analysis": "analysis",
    "ddd.compare": "analysis",
    "ddd.deliveries": "analysis",
    "ddd.image_types": "analysis",
    "ddd.unshown": "analysis",
    # the backends
    "ddd.backends": "backends",
    "ddd.backends.base": "backend_base",
    "ddd.backends.a2l": "backend_a2l",
    "ddd.backends.a2l.backend": "backend_a2l",
    "ddd.backends.a2l.model": "backend_a2l",
    "ddd.backends.a2l.options": "backend_a2l",
    "ddd.backends.a2l.types": "backend_a2l",
    "ddd.backends.c": "backend_c",
    "ddd.backends.c.backend": "backend_c",
    "ddd.backends.c.literals": "backend_c",
    "ddd.backends.c.model": "backend_c",
    "ddd.backends.c.options": "backend_c",
    "ddd.backends.c.types": "backend_c",
    # the toolbox
    "ddd.toolbox": "toolbox",
    "ddd.toolbox.checked": "toolbox",
    "ddd.toolbox.findings": "toolbox",
    "ddd.toolbox.from_elf": "toolbox",
    "ddd.toolbox.mapping": "toolbox",
    "ddd.toolbox.selection": "toolbox",
    "ddd.toolbox.values": "toolbox",
    # the edit layer: the engine, the plans, the read models and the finders of findings
    "ddd.editing": "edit",
    "ddd.component_table": "edit",
    "ddd.declaration_plans": "edit",
    "ddd.file_plans": "edit",
    "ddd.finding_fixes": "edit",
    "ddd.finding_routes": "edit",
    "ddd.findings_by_file": "edit",
    "ddd.graph": "edit",
    "ddd.identity": "edit",
    "ddd.object_values": "edit",
    "ddd.plans": "edit",
    "ddd.project_shared": "edit",
    "ddd.project_types": "edit",
    "ddd.project_units": "edit",
    "ddd.shared_plans": "edit",
    "ddd.type_plans": "edit",
    "ddd.variable_keys": "edit",
    "ddd.variables": "edit",
    # The one rule variable_keys and the language server's edits compare values by: it imports
    # only the models, and sits with the edit layer as its first caller does.
    "ddd.value_identity": "edit",
    # the language server
    "ddd.lsp": "lsp",
    "ddd.lsp.diagnostics": "lsp",
    "ddd.lsp.discovery": "lsp",
    "ddd.lsp.edits": "lsp",
    "ddd.lsp.hover": "lsp",
    "ddd.lsp.navigation": "lsp",
    "ddd.lsp.protocol": "lsp",
    "ddd.lsp.server": "lsp",
    "ddd.lsp.units": "lsp",
    # the browser interface
    "ddd.gui": "gui",
    "ddd.gui.api": "gui",
    "ddd.gui.compare": "gui",
    "ddd.gui.contract": "gui",
    "ddd.gui.depth": "gui",
    "ddd.gui.derived": "gui",
    "ddd.gui.queries": "gui",
    "ddd.gui.routes": "gui",
    "ddd.gui.server": "gui",
    "ddd.gui.session": "gui",
    # the package itself, the command line and what runs it
    "ddd": "facade",
    "ddd.cli": "cli",
    "ddd.__main__": "entry",
}

RATCHET: Final[frozenset[tuple[str, str]]] = frozenset(
    {
        ("ddd.declaration_plans", "ddd.lsp.edits"),
        ("ddd.declaration_plans", "ddd.lsp.navigation"),
        ("ddd.file_plans", "ddd.lsp.diagnostics"),
        ("ddd.file_plans", "ddd.lsp.navigation"),
        ("ddd.file_plans", "ddd.lsp.units"),
        ("ddd.finding_fixes", "ddd.lsp.edits"),
        ("ddd.finding_fixes", "ddd.lsp.navigation"),
        ("ddd.graph", "ddd.lsp.navigation"),
        ("ddd.object_values", "ddd.lsp.navigation"),
        ("ddd.project_shared", "ddd.lsp.navigation"),
        ("ddd.project_types", "ddd.lsp.navigation"),
        ("ddd.project_units", "ddd.lsp.navigation"),
        ("ddd.project_units", "ddd.lsp.units"),
        ("ddd.shared_plans", "ddd.lsp.navigation"),
        ("ddd.shared_plans", "ddd.lsp.units"),
        ("ddd.type_plans", "ddd.lsp.navigation"),
        ("ddd.variable_keys", "ddd.lsp.edits"),
        ("ddd.variable_keys", "ddd.lsp.navigation"),
        ("ddd.variables", "ddd.lsp.edits"),
        ("ddd.variables", "ddd.lsp.navigation"),
        ("ddd.gui.api", "ddd.lsp.edits"),
        ("ddd.gui.api", "ddd.lsp.navigation"),
        ("ddd.gui.api", "ddd.lsp.units"),
        ("ddd.gui.compare", "ddd.lsp.diagnostics"),
        ("ddd.gui.queries", "ddd.lsp.edits"),
        ("ddd.gui.session", "ddd.lsp.diagnostics"),
        ("ddd.gui.session", "ddd.lsp.discovery"),
        ("ddd.gui.session", "ddd.lsp.navigation"),
    }
)
"""The pairs ``(importer, imported)`` of modules that import against :data:`LAYERS` today. Every
one is a debt: the list only shrinks, and a pair the walk no longer finds fails the test until its
entry is deleted."""

CYCLES: Final[frozenset[frozenset[str]]] = frozenset()
"""The groups of modules that import one another round and round today, deferred imports
counted: none. A group the walk finds fails the test, and the list does not grow."""


# The walk.


@dataclass(frozen=True)
class Walked:
    """What one module's source imports: the ``ddd`` modules it names, as ``(module, line)``
    pairs; the lines on which it names a ``ddd`` module that does not exist; and the lines on
    which it loads a module by a name computed at run time. ``for_the_checker`` holds the
    ``(module, line)`` pairs of the imports under ``if TYPE_CHECKING:``, which nothing runs and
    which ``imports`` leaves out."""

    imports: tuple[tuple[str, int], ...]
    unknown: tuple[int, ...]
    dynamic: tuple[int, ...]
    for_the_checker: tuple[tuple[str, int], ...] = ()


class _Walker(ast.NodeVisitor):
    """Collects every import outside the body of an ``if TYPE_CHECKING:``, however deep, and
    keeps those inside it in a list of their own."""

    def __init__(self, module: str, is_package: bool, known: Collection[str]) -> None:
        self.package = module if is_package else module.rpartition(".")[0]
        self.known = known
        self.imports: list[tuple[str, int]] = []
        self.unknown: list[int] = []
        self.dynamic: list[int] = []
        self.for_the_checker: list[tuple[str, int]] = []
        self.checking = False

    def visit_If(self, node: ast.If) -> None:
        test = node.test
        if (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
            isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
        ):
            # Only the body is for the type checker: its else branch runs.
            was, self.checking = self.checking, True
            for child in node.body:
                self.visit(child)
            self.checking = was
            for child in node.orelse:
                self.visit(child)
        else:
            self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self._note(alias.name, node.lineno)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level:
            parts = self.package.split(".")
            base = ".".join(parts[: len(parts) - (node.level - 1)])
            origin = f"{base}.{node.module}" if node.module else base
        else:
            origin = node.module or ""
        # Binding a loader under another name hides the call from its spelling, so the
        # binding is the load.
        if (
            not self.checking
            and origin in LOADERS
            and any(alias.name in LOAD_NAMES for alias in node.names)
        ):
            self.dynamic.append(node.lineno)
        for alias in node.names:
            # `from ddd import backends` loads the module `ddd.backends`; a name that is not a
            # module is a name inside `origin`, which is the module that is loaded.
            submodule = f"{origin}.{alias.name}"
            self._note(submodule if submodule in self.known else origin, node.lineno)

    def visit_Call(self, node: ast.Call) -> None:
        function = node.func
        if not self.checking and (
            (isinstance(function, ast.Attribute) and function.attr in LOAD_NAMES)
            or (isinstance(function, ast.Name) and function.id in LOAD_NAMES)
        ):
            self.dynamic.append(node.lineno)
        self.generic_visit(node)

    def _note(self, name: str, line: int) -> None:
        if name != "ddd" and not name.startswith("ddd."):
            return
        if name in self.known:
            (self.for_the_checker if self.checking else self.imports).append((name, line))
        elif not self.checking:
            self.unknown.append(line)


def walk(source: str, module: str, is_package: bool, known: Collection[str]) -> Walked:
    """What ``source``, the text of the module ``module``, imports of the modules in ``known``."""
    walker = _Walker(module, is_package, known)
    walker.visit(ast.parse(source))
    return Walked(
        tuple(walker.imports),
        tuple(walker.unknown),
        tuple(walker.dynamic),
        tuple(walker.for_the_checker),
    )


@functools.cache
def walked_tree() -> dict[str, Walked]:
    """The walk of every module of ``src/ddd``."""
    files = source_files()
    return {
        name: walk(path.read_text(encoding="utf-8"), name, path.name == "__init__.py", files)
        for name, path in files.items()
    }


def breaks_the_table(module: str, imported: str) -> bool:
    """Whether ``module`` importing ``imported`` crosses a line :data:`LAYERS` does not allow."""
    return MODULES[imported] not in LAYERS[MODULES[module]]


def pairs_against_the_table(walked: Mapping[str, Walked]) -> set[tuple[str, str]]:
    """The ``(importer, imported)`` pairs of the walk that :data:`LAYERS` does not allow."""
    return {
        (module, imported)
        for module, found in walked.items()
        for imported, _ in found.imports
        if imported != module and breaks_the_table(module, imported)
    }


HELD_FOR_THE_CHECKER: Final = frozenset(
    {"ddd.loading", "ddd.analysis", "ddd.ir", "ddd.diagnostics", "ddd.elf", "ddd.addresses"}
)
"""The modules whose imports under ``if TYPE_CHECKING:`` keep to the table as well, beside the
ones :func:`held_for_the_checker` names. Their rules say what each of them may know of the
others, and a name an annotation takes from a module is known of it as much as one that runs.
``ddd.plugins`` is not among them: its rule is about what runs, and it names the ``Backend`` it
needs for annotations."""


def held_for_the_checker(module: str) -> bool:
    """Whether the imports of ``module`` under ``if TYPE_CHECKING:`` are held to the table: the
    modules of :data:`HELD_FOR_THE_CHECKER`, every module under ``backends/`` and every module
    under ``toolbox/``."""
    return (
        module in HELD_FOR_THE_CHECKER
        or module == "ddd.backends"
        or module == "ddd.toolbox"
        or module.startswith(("ddd.backends.", "ddd.toolbox."))
    )


def pairs_for_the_checker_against_the_table(walked: Mapping[str, Walked]) -> set[tuple[str, str]]:
    """The ``(importer, imported)`` pairs, under ``if TYPE_CHECKING:``, of the modules
    :func:`held_for_the_checker` names that :data:`LAYERS` does not allow."""
    return {
        (module, imported)
        for module, found in walked.items()
        if held_for_the_checker(module)
        for imported, _ in found.for_the_checker
        if imported != module and breaks_the_table(module, imported)
    }


def cycles_of(walked: Mapping[str, Walked]) -> set[frozenset[str]]:
    """The groups of two or more modules each of which reaches every other through imports:
    the strongly connected components of the import graph."""
    graph = {
        module: {imported for imported, _ in found.imports} for module, found in walked.items()
    }
    index: dict[str, int] = {}
    lowest: dict[str, int] = {}
    stack: list[str] = []
    found: set[frozenset[str]] = set()

    def visit(module: str) -> None:
        index[module] = lowest[module] = len(index)
        stack.append(module)
        for imported in graph[module]:
            if imported not in index:
                visit(imported)
                lowest[module] = min(lowest[module], lowest[imported])
            elif imported in stack:
                lowest[module] = min(lowest[module], index[imported])
        if lowest[module] == index[module]:
            group = {stack.pop()}
            while module not in group:
                group.add(stack.pop())
            if len(group) > 1:
                found.add(frozenset(group))

    for module in graph:
        if module not in index:
            visit(module)
    return found


def layer_loops(layers: Mapping[str, Collection[str]]) -> set[frozenset[str]]:
    """The groups of layers that may import one another round and round, which the table must
    not allow: :func:`cycles_of` over the layers, each as a module that imports the layers it
    may."""
    return cycles_of(
        {
            layer: Walked(tuple((name, 0) for name in sorted(allowed)), (), ())
            for layer, allowed in layers.items()
        }
    )


# The table itself.


class TestTheTable:
    """A module has to choose a layer, and the table has to be one a walk can use."""

    def test_every_module_has_a_row(self) -> None:
        missing = sorted(set(source_files()) - set(MODULES))
        assert not missing, f"choose a layer in MODULES for {missing}"

    def test_no_row_names_a_module_that_is_gone(self) -> None:
        gone = sorted(set(MODULES) - set(source_files()))
        assert not gone, f"MODULES has rows for modules that no longer exist: {gone}"

    def test_every_row_names_a_layer_that_has_a_rule(self) -> None:
        assert sorted(set(MODULES.values()) - set(LAYERS)) == []

    def test_every_layer_has_a_module_and_names_only_layers_that_exist(self) -> None:
        assert sorted(set(LAYERS) - set(MODULES.values())) == []
        named = set().union(*LAYERS.values())
        assert sorted(named - set(LAYERS)) == []

    def test_nothing_in_the_tree_names_a_module_that_does_not_exist(self) -> None:
        """An import of a ``ddd`` module that is not there fails when it runs; here it fails
        before, and cannot be taken for one the table allows."""
        unknown = {name: found.unknown for name, found in walked_tree().items() if found.unknown}
        assert not unknown, unknown

    def test_the_layers_allow_no_loop(self) -> None:
        """A table in which a layer may import one that may import it back, directly or through
        others, states no layering."""
        assert sorted(sorted(loop) for loop in layer_loops(LAYERS)) == []

    def test_a_loop_of_three_layers_is_found(self) -> None:
        table = {
            "a": frozenset({"a", "b"}),
            "b": frozenset({"c"}),
            "c": frozenset({"a"}),
            "d": frozenset({"a"}),
        }
        assert layer_loops(table) == {frozenset("abc")}

    def test_a_layer_importing_itself_is_no_loop(self) -> None:
        assert layer_loops({"a": frozenset({"a"})}) == set()


# What the walk sees.

KNOWN: Final = frozenset(
    {
        "ddd",
        "ddd.names",
        "ddd.backends",
        "ddd.backends.base",
        "ddd.lsp",
        "ddd.lsp.navigation",
        "ddd.sub",
        "ddd.sub.inner",
        "ddd.sub.other",
    }
)
"""The modules the walk's own cases pretend there are."""


class TestTheWalkReadsEverySpelling:
    """Each spelling of an import that Python has, and the ones that are not imports."""

    @staticmethod
    def targets(source: str, module: str = "ddd.sub.inner", is_package: bool = False) -> list[str]:
        return [name for name, _ in walk(source, module, is_package, KNOWN).imports]

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            ("import ddd.names\n", ["ddd.names"]),
            ("import ddd.names as n, ddd.lsp.navigation\n", ["ddd.names", "ddd.lsp.navigation"]),
            ("from ddd.names import ALL\n", ["ddd.names"]),
            ("from ddd.lsp.navigation import locate\n", ["ddd.lsp.navigation"]),
            ("def f():\n    from ddd.names import ALL\n", ["ddd.names"]),
            ("class C:\n    def f(self):\n        import ddd.names\n", ["ddd.names"]),
            ("try:\n    import ddd.names\nexcept ImportError:\n    pass\n", ["ddd.names"]),
            ("from ddd import names\n", ["ddd.names"]),
            ("from ddd import names, backends\n", ["ddd.names", "ddd.backends"]),
            ("from ddd import __version__\n", ["ddd"]),
            ("from ddd.backends import base\n", ["ddd.backends.base"]),
            ("from ddd.backends import Backend\n", ["ddd.backends"]),
            ("from ddd import *\n", ["ddd"]),
            ("from .other import x\n", ["ddd.sub.other"]),
            ("from . import other\n", ["ddd.sub.other"]),
            ("from . import something\n", ["ddd.sub"]),
            ("from .. import names\n", ["ddd.names"]),
            ("from ..names import ALL\n", ["ddd.names"]),
            ("from ..backends import base\n", ["ddd.backends.base"]),
            ("from ... import names\n", []),
            ("import json\nfrom pathlib import Path\nfrom importlib import resources\n", []),
            ("import ddd_not_this\nfrom dddx import y\n", []),
        ],
    )
    def test_a_spelling(self, source: str, expected: list[str]) -> None:
        assert self.targets(source) == expected

    def test_a_package_resolves_relative_spellings_from_itself(self) -> None:
        assert self.targets("from . import inner\n", "ddd.sub", True) == ["ddd.sub.inner"]
        assert self.targets("from .other import x\n", "ddd.sub", True) == ["ddd.sub.other"]
        assert self.targets("from .. import names\n", "ddd.sub", True) == ["ddd.names"]

    def test_a_module_directly_under_the_package(self) -> None:
        assert self.targets("from . import names\n", "ddd.elf") == ["ddd.names"]
        assert self.targets("from .names import ALL\n", "ddd.elf") == ["ddd.names"]

    def test_the_type_checking_block_is_skipped_and_its_else_branch_is_not(self) -> None:
        source = (
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n"
            "    from ddd.names import ALL\n"
            "else:\n"
            "    import ddd.lsp.navigation\n"
        )
        assert self.targets(source) == ["ddd.lsp.navigation"]

    def test_the_type_checking_block_may_be_spelt_through_typing(self) -> None:
        source = (
            "import typing\n"
            "if typing.TYPE_CHECKING:\n"
            "    from ddd.names import ALL\n"
            "    def f():\n"
            "        import ddd.lsp.navigation\n"
        )
        assert self.targets(source) == []

    def test_the_type_checking_block_is_kept_in_a_list_of_its_own(self) -> None:
        source = (
            "import ddd.names\n"
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n"
            "    from ddd.backends import base\n"
            "    import ddd.nowhere\n"
            "    __import__('ddd.lsp')\n"
            "    from importlib import import_module\n"
            "else:\n"
            "    import ddd.lsp.navigation\n"
        )
        walked = walk(source, "ddd.elf", False, KNOWN)
        assert walked.imports == (("ddd.names", 1), ("ddd.lsp.navigation", 9))
        assert walked.for_the_checker == (("ddd.backends.base", 4),)
        assert walked.unknown == ()
        assert walked.dynamic == ()

    def test_another_condition_is_not_the_type_checker(self) -> None:
        assert self.targets("import sys\nif sys.platform:\n    import ddd.names\n") == ["ddd.names"]

    def test_the_lines_are_those_of_the_statements(self) -> None:
        walked = walk("import json\n\ndef f():\n    import ddd.names\n", "ddd.elf", False, KNOWN)
        assert walked.imports == (("ddd.names", 4),)

    def test_a_ddd_module_that_is_not_there_is_reported(self) -> None:
        walked = walk("import ddd.nowhere\nfrom ddd.gone import x\n", "ddd.elf", False, KNOWN)
        assert walked.imports == ()
        assert walked.unknown == (1, 2)

    @pytest.mark.parametrize(
        "source",
        [
            "import importlib\nimportlib.import_module(name)\n",
            "from importlib import import_module\nimport_module(name)\n",
            "import importlib as il\nil.import_module('ddd.names')\n",
            "__import__('ddd.names')\n",
            "from importlib import import_module as load\nload('ddd.names')\n",
            "from importlib import __import__ as load\nload('ddd.names')\n",
            "import importlib\nimportlib.__import__('ddd.names')\n",
            "import builtins\nbuiltins.__import__('ddd.names')\n",
            "from builtins import __import__ as load\nload('ddd.names')\n",
        ],
    )
    def test_a_module_loaded_by_name_is_seen(self, source: str) -> None:
        assert walk(source, "ddd.elf", False, KNOWN).dynamic != ()

    @pytest.mark.parametrize(
        "source",
        [
            "import importlib.util\nimportlib.util.find_spec('x')\n",
            "from importlib import resources, metadata\nresources.files('x')\n",
            "from importlib.metadata import version\nversion('x')\n",
            "import importlib.resources\nimportlib.resources.files('x')\n",
        ],
    )
    def test_the_rest_of_importlib_is_not_a_load_by_name(self, source: str) -> None:
        assert walk(source, "ddd.elf", False, KNOWN).dynamic == ()


# What the table forbids: each case is one import, spelled in a way the walk has to read - plain,
# of a module of a package, relative, deferred into a function - written into a module of the tree
# where the table refuses it.

MUTANTS: Final = [
    pytest.param(
        "ddd.loading", "from ddd.backends.base import Backend\n", "ddd.backends.base", id="loader"
    ),
    pytest.param(
        "ddd.backends.c.model",
        "import ddd.backends.a2l.model\n",
        "ddd.backends.a2l.model",
        id="c-to-a2l",
    ),
    pytest.param(
        "ddd.file_plans", "import ddd.gui.session\n", "ddd.gui.session", id="plans-to-gui"
    ),
    pytest.param(
        "ddd.loading", "from ddd import backends\n", "ddd.backends", id="from-ddd-import-a-module"
    ),
    pytest.param(
        "ddd.plugins", "from .backends import base\n", "ddd.backends.base", id="relative-import"
    ),
    pytest.param("ddd.elf", "from . import names\n", "ddd.names", id="leaf-imports-a-leaf"),
    pytest.param(
        "ddd.loading",
        "from ddd.ir import DataDictionary\n",
        "ddd.ir",
        id="loader-reads-the-dictionary",
    ),
    pytest.param(
        "ddd.models.objects",
        "def late() -> None:\n    import ddd.analysis\n",
        "ddd.analysis",
        id="deferred-analysis",
    ),
    pytest.param(
        "ddd.ir", "def late() -> None:\n    import ddd.cli\n", "ddd.cli", id="deferred-cli"
    ),
    pytest.param(
        "ddd.backends.a2l.backend",
        "def late() -> None:\n    import ddd.lsp.navigation\n",
        "ddd.lsp.navigation",
        id="deferred-language-server",
    ),
    pytest.param(
        "ddd.lsp.hover",
        "def late() -> None:\n    import ddd.backends.c.model\n",
        "ddd.backends.c.model",
        id="deferred-backend",
    ),
    pytest.param(
        "ddd.analysis",
        "def late() -> None:\n    import ddd.gui.api\n",
        "ddd.gui.api",
        id="deferred-gui-api",
    ),
    pytest.param(
        "ddd.file_plans",
        "def late() -> None:\n    import ddd.gui.session\n",
        "ddd.gui.session",
        id="deferred-gui-session",
    ),
    pytest.param(
        "ddd.editing",
        "def late() -> None:\n    import ddd.gui.session\n",
        "ddd.gui.session",
        id="deferred-gui-from-the-engine",
    ),
]


class TestTheTableForbids:
    """Each forbidden import is a pair the table refuses and the ratchet does not list, so that
    the test below it fails when it appears."""

    @pytest.mark.parametrize(("module", "line", "imported"), MUTANTS)
    def test_an_import(self, module: str, line: str, imported: str) -> None:
        walked = walk(line, module, False, source_files())
        assert [name for name, _ in walked.imports] == [imported]
        assert (module, imported) in pairs_against_the_table({module: walked})
        assert (module, imported) not in RATCHET

    def test_an_import_the_table_allows_is_not_a_pair(self) -> None:
        walked = walk("from ddd.models import Datatype\n", "ddd.ir", False, source_files())
        assert pairs_against_the_table({"ddd.ir": walked}) == set()

    def test_a_module_importing_itself_is_not_a_pair(self) -> None:
        walked = walk("import ddd.elf\n", "ddd.elf", False, source_files())
        assert pairs_against_the_table({"ddd.elf": walked}) == set()


class TestTheCyclesAreFound:
    def test_a_cycle_through_a_third_module(self) -> None:
        walked = {
            "a": Walked((("b", 1),), (), ()),
            "b": Walked((("c", 1),), (), ()),
            "c": Walked((("a", 1), ("d", 2)), (), ()),
            "d": Walked((), (), ()),
            "e": Walked((("e", 1), ("a", 2)), (), ()),
        }
        assert cycles_of(walked) == {frozenset("abc")}

    def test_a_chain_is_none(self) -> None:
        walked = {"a": Walked((("b", 1),), (), ()), "b": Walked((), (), ())}
        assert cycles_of(walked) == set()


# The tree.


class TestTheTreeKeepsToTheTable:
    def test_every_import_is_allowed_or_listed(self) -> None:
        new = sorted(pairs_against_the_table(walked_tree()) - RATCHET)
        assert not new, (
            f"these modules import against the table of layers in {Path(__file__).name}: "
            f"{new}. Move the import, or the module to the layer it belongs in; the ratchet "
            "RATCHET is for what is wrong already, and does not grow"
        )

    def test_every_listed_pair_is_still_a_pair(self) -> None:
        mended = sorted(RATCHET - pairs_against_the_table(walked_tree()))
        assert not mended, f"these pairs no longer import against the table: delete {mended}"

    def test_every_cycle_is_listed_and_every_listed_cycle_is_still_one(self) -> None:
        found = cycles_of(walked_tree())
        assert sorted(sorted(group) for group in found - CYCLES) == [], "a new cycle"
        assert sorted(sorted(group) for group in CYCLES - found) == [], "a cycle that is gone"

    def test_the_modules_held_for_the_type_checker_import_under_it_as_the_table_allows(
        self,
    ) -> None:
        against = sorted(pairs_for_the_checker_against_the_table(walked_tree()))
        assert not against, (
            f"these modules import for the type checker against the table of layers in "
            f"{Path(__file__).name}: {against}. What sits under ``if TYPE_CHECKING:`` is held "
            "to the table in these modules as much as what runs"
        )

    def test_the_modules_held_for_the_type_checker_are_there(self) -> None:
        assert set(walked_tree()) >= HELD_FOR_THE_CHECKER
        held = sorted(name for name in walked_tree() if held_for_the_checker(name))
        assert {"ddd.backends", "ddd.backends.base", "ddd.backends.c.model"} <= set(held)
        assert {"ddd.toolbox", "ddd.toolbox.mapping"} <= set(held)
        assert PLUGINS not in held
        assert not held_for_the_checker("ddd.toolboxes")
        assert not held_for_the_checker("ddd.backendsx")

    @pytest.mark.parametrize(
        ("module", "imported", "found"),
        [
            ("ddd.elf", "ddd.ir", True),
            ("ddd.addresses", "ddd.backends.a2l.types", True),
            ("ddd.toolbox.mapping", "ddd.cli", True),
            ("ddd.backends.c.model", "ddd.backends.a2l.model", True),
            ("ddd.loading", "ddd.backends.base", True),
            ("ddd.backends.base", "ddd.loading", True),
            ("ddd.addresses", "ddd.elf", False),
            ("ddd.plugins", "ddd.backends.base", False),
        ],
    )
    def test_an_import_for_the_type_checker_against_the_table_is_found(
        self, module: str, imported: str, found: bool
    ) -> None:
        walked = {module: Walked((), (), (), ((imported, 3),))}
        assert pairs_for_the_checker_against_the_table(walked) == (
            {(module, imported)} if found else set()
        )

    def test_only_the_plugin_loader_loads_a_module_by_name(self) -> None:
        elsewhere = {
            name: found.dynamic
            for name, found in walked_tree().items()
            if found.dynamic and name != PLUGINS
        }
        assert not elsewhere, elsewhere


FRONT_ENDS_TESTS_BORROWED: Final[Mapping[str, str]] = {
    "test_compare_deliveries.py": "it holds the Compare tab to the verdict that ddd compare and "
    "ddd check --baseline give one pair, and asks the tab through the api as the api's own tests "
    "do",
    "test_fix_matrix.py": "it holds what a fix offers the editor over a matrix of declarations, "
    "and applies the language server's answer to the files as the server's own tests do",
    "test_gui_compare.py": "it is the Compare tab's own suite, and opens each project through the "
    "helpers the api's tests open theirs with",
}
"""The test modules that import the tests of the editor or of the page, each with why: each tests
the editor or the page itself, and borrows what that front end's own tests ask it with."""


class _SuiteWalker(_Walker):
    """:class:`_Walker`'s walk, over a module of the suite: it notes every module the module
    imports, whatever its name, and every one it loads by a name written out in the call that
    loads it, as ``importlib.import_module("test_lsp")`` does, the loader called by its own name
    or by one it was imported under."""

    def __init__(self) -> None:
        super().__init__("tests", True, ())
        self.loaders = set(LOAD_NAMES)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module in LOADERS:
            self.loaders.update(
                alias.asname or alias.name for alias in node.names if alias.name in LOAD_NAMES
            )
        super().visit_ImportFrom(node)

    def visit_Call(self, node: ast.Call) -> None:
        function = node.func
        if (isinstance(function, ast.Attribute) and function.attr in LOAD_NAMES) or (
            isinstance(function, ast.Name) and function.id in self.loaders
        ):
            named = node.args[:1] or [word.value for word in node.keywords if word.arg == "name"]
            for name in named:
                if isinstance(name, ast.Constant) and isinstance(name.value, str):
                    self._note(name.value, node.lineno)
        super().visit_Call(node)

    def _note(self, name: str, line: int) -> None:
        if not self.checking:
            self.imports.append((name, line))


def front_ends_tests_imported(source: str) -> set[str]:
    """The tests of a front end that a test module imports or loads by name, wherever it does so
    but under ``if TYPE_CHECKING:``, which runs nothing: the language server's, ``test_lsp``, and
    the page's, each module whose name begins with ``test_gui_``."""
    walker = _SuiteWalker()
    walker.visit(ast.parse(source))
    return {
        name for name, _ in walker.imports if name == "test_lsp" or name.startswith("test_gui_")
    }


class TestTheSuiteHelpersLeaveTheFrontEndsAlone:
    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            ("import test_lsp\n", {"test_lsp"}),
            ("from test_gui_api import Reply\n", {"test_gui_api"}),
            ("def f():\n    from test_lsp import rewritten_by\n", {"test_lsp"}),
            ("import importlib\nimportlib.import_module('test_lsp')\n", {"test_lsp"}),
            ("import importlib\nimportlib.import_module(name='test_lsp')\n", {"test_lsp"}),
            (
                "from importlib import import_module\nimport_module('test_gui_api')\n",
                {"test_gui_api"},
            ),
            ("from importlib import import_module as load\nload('test_lsp')\n", {"test_lsp"}),
            ("__import__('test_gui_api')\n", {"test_gui_api"}),
            ("import importlib\nimportlib.import_module('ddd.addresses')\n", set()),
            ("import importlib\nimportlib.import_module(module)\n", set()),
            ("load('test_lsp')\nsource = 'import test_lsp'\n", set()),
            ("import typing\nif typing.TYPE_CHECKING:\n    import test_lsp\n", set()),
        ],
    )
    def test_each_way_of_loading_one_is_read(self, source: str, expected: set[str]) -> None:
        """An import of a front end's tests, wherever it stands, and a load of them by a name
        written out in the call, are read; a load of another module, a name worked out as the
        module runs, a string that loads nothing and an import only the type checker reads are
        not."""
        assert front_ends_tests_imported(source) == expected

    def test_only_the_tests_of_a_front_end_import_its_tests(self) -> None:
        """Importing a front end's tests runs the whole module, which loads that front end at its
        top, so a test of the core that took a helper from them could not run without the editor
        or the page; loading them by a name handed to ``importlib.import_module`` or
        ``__import__`` is the same import. What the suites share is in ``conftest``. A module that
        tests the editor or the page itself may borrow what that front end's tests ask it with,
        and is written down in :data:`FRONT_ENDS_TESTS_BORROWED` with why; one that no longer
        imports any of them is taken off it."""
        tests = Path(__file__).resolve().parent
        found = {
            path.name: sorted(imported)
            for path in sorted(tests.glob("*.py"))
            if (imported := front_ends_tests_imported(path.read_text(encoding="utf-8")))
        }
        unlisted = {name: found[name] for name in found if name not in FRONT_ENDS_TESTS_BORROWED}
        assert not unlisted, (
            f"these import the tests of a front end: {unlisted}. Take the helper from conftest, "
            f"or, for a module that tests the editor or the page itself, write it down in "
            f"FRONT_ENDS_TESTS_BORROWED with why"
        )
        unneeded = sorted(name for name in FRONT_ENDS_TESTS_BORROWED if name not in found)
        assert not unneeded, f"these import no front end's tests any more: {unneeded}"

    def test_importing_conftest_loads_no_language_server_and_no_gui(self) -> None:
        """``tests/conftest.py`` is imported by every test of the core: what it imports at its top
        is loaded for each of them, and the two front ends are not the core's to have loaded.
        Imported in an interpreter of its own, so that what is counted is what it pulls in and
        not what this suite happens to have loaded already."""
        tests = Path(__file__).resolve().parent
        # What the interpreter of the run was given stays, behind the two directories the import
        # needs: a path a plugin of the suite or the environment sets is not taken away.
        path = [str(SOURCE), str(tests), *filter(None, [os.environ.get("PYTHONPATH")])]
        finished = subprocess.run(
            [sys.executable, "-c", "import sys, conftest; print(' '.join(sorted(sys.modules)))"],
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "PYTHONPATH": os.pathsep.join(path)},
        )
        loaded = finished.stdout.split()
        assert "conftest" in loaded
        assert [
            name
            for name in loaded
            if name in {"ddd.gui", "ddd.lsp"} or name.startswith(("ddd.gui.", "ddd.lsp."))
        ] == []

    @pytest.mark.parametrize("name", ["Gated", "SecondFailsInTheCall"])
    def test_a_session_built_when_asked_for_is_still_there_to_import(self, name: str) -> None:
        import conftest

        built = getattr(conftest, name)
        assert built is getattr(conftest, name)
        assert [base.__name__ for base in built.__mro__[1:2]] == ["Session"]

    def test_the_helpers_module_has_no_other_names_to_give(self) -> None:
        import conftest

        with pytest.raises(AttributeError, match="no attribute 'Nothing'"):
            conftest.Nothing  # noqa: B018


SERVER_MODULES: Final = ("ddd.lsp.server", "ddd.lsp.protocol", "ddd.lsp.hover")
"""The modules of the language server that speak the protocol: what a plan, a read model or the
scanner has no use for, and so must not bring up by being imported."""


class TestTheEditLayerLoadsNoServer:
    @pytest.mark.parametrize(
        "module",
        [
            *sorted(name for name, layer in MODULES.items() if layer == "edit"),
            "ddd.lsp",
            "ddd.ranges",
        ],
    )
    def test_importing_it_leaves_the_protocol_modules_unloaded(self, module: str) -> None:
        """Imported in an interpreter of its own, so that what is counted is what the import
        pulls in and not what this suite happens to have loaded already."""
        finished = subprocess.run(
            [
                sys.executable,
                "-c",
                f"import sys, {module}; print(' '.join(sorted(sys.modules)))",
            ],
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "PYTHONPATH": str(SOURCE)},
        )
        loaded = finished.stdout.split()
        assert module in loaded
        assert [name for name in loaded if name in SERVER_MODULES] == []

    def test_the_package_is_empty_of_names(self) -> None:
        """A submodule that has been imported is an attribute of its package, so only what is not a
        module counts as a name the package gives."""
        import ddd.lsp

        names = [
            name
            for name, value in vars(ddd.lsp).items()
            if not name.startswith("__") and not isinstance(value, types.ModuleType)
        ]
        assert names == []

    @pytest.mark.parametrize("module", ["ddd.editing", "ddd.identity"])
    def test_the_engine_and_the_command_import_the_scanner_at_the_top(self, module: str) -> None:
        source = source_files()[module].read_text(encoding="utf-8")
        tree = ast.parse(source)
        top = [
            node.module
            for node in tree.body
            if isinstance(node, ast.ImportFrom) and node.module == "ddd.ranges"
        ]
        assert top == ["ddd.ranges"]


# The developer page's table.

PAGE: Final = Path(__file__).resolve().parents[1] / "docs" / "developer_documentation.rst"
PAGE_COLUMNS: Final = ("layer", "modules", "may import", "knows about", "does not know about")
"""The header of the page's table of layers, which this file holds equal to :data:`LAYERS`."""


def page_rows(text: str) -> list[list[str]]:
    """The cells of the list-table under the page's "Layers" heading, header row first, each cell
    one line: a cell wrapped over several lines is joined with single spaces."""
    rows: list[list[str]] = []
    for line in text.split("\nLayers\n------\n", 1)[1].splitlines():
        if line.startswith("   * - "):
            rows.append([line[7:].strip()])
        elif rows and line.startswith("     - "):
            rows[-1].append(line[7:].strip())
        elif rows and line.startswith("       "):
            rows[-1][-1] += " " + line.strip()
        elif rows and line and not line.startswith(" "):
            break
    return rows


def literals(cell: str) -> list[str]:
    """What a cell writes in double backquotes, in the order it writes it."""
    return re.findall(r"``([^`]+)``", cell)


def modules_named(cell: str) -> list[str]:
    """The modules a cell names; ``ddd.lsp.*`` stands for every module of the table under
    ``ddd.lsp.``."""
    named: list[str] = []
    for literal in literals(cell):
        if literal.endswith(".*"):
            named += sorted(module for module in MODULES if module.startswith(literal[:-1]))
        else:
            named.append(literal)
    return named


class TestThePageHoldsTheTable:
    """The developer page's table is this file's, so a layer or a module cannot move in one and
    stay put in the other. What the cells say in words is the page's own."""

    def test_the_header_is_the_one_this_file_reads(self) -> None:
        header = page_rows(PAGE.read_text(encoding="utf-8"))[0]
        assert tuple(header) == PAGE_COLUMNS

    def test_the_page_has_one_row_for_each_layer_in_the_order_of_the_table(self) -> None:
        rows = page_rows(PAGE.read_text(encoding="utf-8"))[1:]
        assert [literals(row[0]) for row in rows] == [[layer] for layer in LAYERS]

    def test_every_row_names_the_modules_the_table_places_in_that_layer(self) -> None:
        wrong: dict[str, tuple[list[str], list[str]]] = {}
        for row in page_rows(PAGE.read_text(encoding="utf-8"))[1:]:
            layer = literals(row[0])[0]
            placed = sorted(module for module, home in MODULES.items() if home == layer)
            named = sorted(modules_named(row[1]))
            if named != placed:
                wrong[layer] = (named, placed)
        assert wrong == {}, "layer: (the page's modules, the table's)"

    def test_every_row_names_the_layers_the_table_lets_that_layer_import(self) -> None:
        wrong: dict[str, tuple[list[str], list[str]]] = {}
        for row in page_rows(PAGE.read_text(encoding="utf-8"))[1:]:
            layer = literals(row[0])[0]
            named = sorted(literals(row[2]))
            allowed = sorted(LAYERS.get(layer, ()))
            if named != allowed:
                wrong[layer] = (named, allowed)
        assert wrong == {}, "layer: (the page's layers, the table's)"

    def test_the_page_counts_the_ratchet_as_it_is(self) -> None:
        prose = " ".join(PAGE.read_text(encoding="utf-8").split())
        said = re.search(
            r"holds (\d+) pairs: (\d+) from the edit layer and (\d+) from the browser "
            r"interface, every one into ``ddd\.lsp``",
            prose,
        )
        assert said, "the page does not count the ratchet's pairs"
        edit = sum(MODULES[importer] == "edit" for importer, _ in RATCHET)
        gui = sum(MODULES[importer] == "gui" for importer, _ in RATCHET)
        assert tuple(map(int, said.groups())) == (len(RATCHET), edit, gui)
        assert edit + gui == len(RATCHET)
        assert all(MODULES[imported] == "lsp" for _, imported in RATCHET)
