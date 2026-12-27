"""Tests of the boundary itself: the contract, the backend protocol, and who knows what."""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path
from typing import Any, NamedTuple

import pytest

from conftest import (
    DEMO,
    TEMPLATES,
    component,
    declare,
    directory_link,
    project,
    render_files,
    run_analysis,
    source_names,
)
from ddd.backends import (
    MANIFEST_NAME,
    A2lBackend,
    A2lOptions,
    Backend,
    CBackend,
    COptions,
    GeneratedFile,
    render,
)
from ddd.backends.a2l.types import A2L_TYPE
from ddd.backends.base import make_environment, render_template, templates_opened
from ddd.backends.c.types import C_TYPE, LITERAL_SUFFIX
from ddd.ir import DataDictionary
from ddd.models import Datatype, ObjectKind

SOURCE = Path(__file__).resolve().parents[1] / "src" / "ddd"


class Spelling(NamedTuple):
    """What the formats and the model say of one datatype, written out from their rules.

    Nothing here is read from the tables under test. ``init`` is the raw value a parameter is
    given and ``literal`` the c an initialiser spells it as; ``limits`` are the two numbers an
    a2l states for an object that has no limits of its own, a float's in the shortest text that
    reads back as it. Every datatype can be written as a measurement and as a parameter alike."""

    datatype: str
    c_type: str
    init: Any
    literal: str
    a2l_type: str
    limits: str
    size: int
    is_float: bool
    is_signed: bool
    raw_min: float
    raw_max: float


_FLOAT32_MAX = float.fromhex("0x1.fffffep127")
"""The largest finite IEEE 754 single, from its bit pattern: all ones in the significand, the
largest exponent below infinity."""

SPELLINGS = (
    Spelling("boolean", "bool", True, "1", "UBYTE", "0 1", 1, False, False, 0, 1),
    Spelling("uint8", "uint8_t", 200, "200U", "UBYTE", "0 255", 1, False, False, 0, 2**8 - 1),
    Spelling(
        "sint8", "int8_t", -100, "-100", "SBYTE", "-128 127", 1, False, True, -(2**7), 2**7 - 1
    ),
    Spelling(
        "uint16", "uint16_t", 60000, "60000U", "UWORD", "0 65535", 2, False, False, 0, 2**16 - 1
    ),
    Spelling(
        "sint16",
        "int16_t",
        -30000,
        "-30000",
        "SWORD",
        "-32768 32767",
        2,
        False,
        True,
        -(2**15),
        2**15 - 1,
    ),
    Spelling(
        "uint32",
        "uint32_t",
        4000000000,
        "4000000000U",
        "ULONG",
        "0 4294967295",
        4,
        False,
        False,
        0,
        2**32 - 1,
    ),
    Spelling(
        "sint32",
        "int32_t",
        -2000000000,
        "-2000000000",
        "SLONG",
        "-2147483648 2147483647",
        4,
        False,
        True,
        -(2**31),
        2**31 - 1,
    ),
    Spelling(
        "uint64",
        "uint64_t",
        2**64 - 1,
        "18446744073709551615ULL",
        "A_UINT64",
        "0 18446744073709551615",
        8,
        False,
        False,
        0,
        2**64 - 1,
    ),
    Spelling(
        "sint64",
        "int64_t",
        -9000000000,
        "-9000000000LL",
        "A_INT64",
        "-9223372036854775808 9223372036854775807",
        8,
        False,
        True,
        -(2**63),
        2**63 - 1,
    ),
    Spelling(
        "float32",
        "float",
        -1.5,
        "-1.5F",
        "FLOAT32_IEEE",
        "-3.4028234663852886e+38 3.4028234663852886e+38",
        4,
        True,
        True,
        -_FLOAT32_MAX,
        _FLOAT32_MAX,
    ),
    Spelling(
        "float64",
        "double",
        -2.5,
        "-2.5",
        "FLOAT64_IEEE",
        "-1.7976931348623157e+308 1.7976931348623157e+308",
        8,
        True,
        True,
        -sys.float_info.max,
        sys.float_info.max,
    ),
)


def _private(name: str) -> bool:
    """Whether ``name`` is one its module keeps to itself: one leading underscore, not a
    dunder."""
    return name.startswith("_") and not name.startswith("__")


def _dotted(node: ast.expr) -> str | None:
    """``a.b.c`` for the names and attributes spelling it, ``None`` for anything else."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        head = _dotted(node.value)
        return None if head is None else f"{head}.{node.attr}"
    return None


def _private_names_reached(tree: ast.Module, where: str) -> list[str]:
    """Every private name of a module of the package that ``tree`` reaches: imported by name,
    read as an attribute off a module an import binds - ``a._c``; ``a.b._c``, where ``a`` is a
    module that holds ``b``, as ``from ddd import gui`` binds ``gui.session``; or ``ddd.a.b._c``
    through a plain ``import ddd.a.b`` - or asked of one by ``getattr(a, "_c")``."""
    reached: list[str] = []
    bound: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("ddd"):
            for alias in node.names:
                if _private(alias.name):
                    reached.append(f"{where}:{node.lineno} {node.module}.{alias.name}")
                elif _a_module(f"{node.module}.{alias.name}"):
                    bound[alias.asname or alias.name] = f"{node.module}.{alias.name}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "ddd" or alias.name.startswith("ddd."):
                    if alias.asname is None:
                        bound["ddd"] = "ddd"
                    else:
                        bound[alias.asname] = alias.name

    def a_module(node: ast.expr) -> bool:
        spelled = _dotted(node)
        if spelled is None:
            return False
        head, *rest = spelled.split(".")
        return head in bound and _a_module(".".join([bound[head], *rest]))

    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and a_module(node.value) and _private(node.attr):
            reached.append(f"{where}:{node.lineno} {_dotted(node.value)}.{node.attr}")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and len(node.args) >= 2
            and a_module(node.args[0])
            and isinstance(node.args[1], ast.Constant)
            and isinstance(node.args[1].value, str)
            and _private(node.args[1].value)
        ):
            reached.append(f"{where}:{node.lineno} {_dotted(node.args[0])}.{node.args[1].value}")
    return reached


def _a_module(dotted: str) -> bool:
    """Whether ``dotted`` names a module or a package of ``ddd`` rather than a name inside one."""
    return dotted in source_names()


class TestLayering:
    """Rules beside the table of ``tests/test_layers.py``, which says which module may import
    which: both backends meet the protocol; each datatype has a spelling in both, and a row of
    ``SPELLINGS`` that the two writers and the model are held to; ``ddd.models`` holds none of
    seven words that belong to one output format alone, outside ``reserved.py`` and
    ``a2l_keywords.py``, which list the names C and the a2l format keep for themselves; the
    loader's tags come from the unions; ``src/ddd/models/objects.py`` holds none of three names of
    a finding's phrasing; and no module reaches a private name of another."""

    def test_the_core_contracts_know_no_output_format(self) -> None:
        # reserved.py is the documented exception: which names a c compiler claims is a
        # property of the input contract, because generating c is not optional. It is a file
        # of its own precisely so that this guard stays strict about everything else.
        # a2l_keywords.py is the second, for the same reason: which names the a2l format keeps
        # for itself is a property of the names a project gives, refused before any backend runs.
        text = "\n".join(
            path.read_text(encoding="utf-8")
            for path in (SOURCE / "models").glob("*.py")
            if path.name not in {"reserved.py", "a2l_keywords.py"}
        )
        # Spellings that belong to one output format only. "measurement" is not among them:
        # that is DDD's own word for an online value and part of the input file format - the
        # a2l keyword MEASUREMENT just happens to coincide with it.
        for word in ("uint16_t", "int8_t", "UWORD", "SBYTE", "COMPU_", "AXIS_PTS", "stdint"):
            assert word not in text, f"{word} leaked into ddd.models"

    def test_both_backends_satisfy_the_protocol(self) -> None:
        assert isinstance(CBackend(TEMPLATES), Backend)
        assert isinstance(A2lBackend(), Backend)

    def test_every_datatype_is_spelled_by_every_backend(self) -> None:
        assert set(C_TYPE) == set(Datatype)
        assert set(A2L_TYPE) == set(Datatype)
        # A datatype added to the model has to be given its row in SPELLINGS, which is what the
        # test below checks the two writers against.
        assert {spelling.datatype for spelling in SPELLINGS} == {kind.value for kind in Datatype}

    @pytest.mark.parametrize("spelling", SPELLINGS, ids=lambda spelling: spelling.datatype)
    def test_each_datatype_is_written_as_its_formats_and_the_model_say(
        self, spelling: Spelling, tree: Path
    ) -> None:
        """One object of the datatype, a measurement and a parameter, goes through both writers.

        The c declaration and the initialiser carry the type word and the literal suffix of the
        datatype, the a2l its type word, its record layout and the limits a calibration tool
        is told when the object states none, and the model its size, its kind and its range.
        Each expectation is written in the row, so that a spelling exchanged with a neighbour's
        fails here, where a table compared with itself would not."""
        datatype = Datatype(spelling.datatype)
        files = {
            "project.ddd.json": project("Device", "a.ddd.json"),
            "a.ddd.json": component(
                "A",
                declare("local", "M", spelling.datatype),
                declare("local", "P", spelling.datatype, kind="parameter", init=spelling.init),
                description="the component",
            ),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [diagnostic.render() for diagnostic in bag]
        rendered = {
            file.path.name: [line.strip() for line in file.content.splitlines()]
            for file in render_files(dictionary, tree / "gen")
        }

        assert f"DDD_RETAIN {spelling.c_type} M;" in rendered["ddd_globals.c"]
        assert (
            f"DDD_RETAIN const {spelling.c_type} P = {spelling.literal};"
            in rendered["ddd_globals.c"]
        )
        # The suffix is the letters a literal ends in; a boolean's literal is a numeral with none,
        # so its entry is read from the table itself: the writer never asks it.
        suffix = re.search(r"[A-Z]*$", spelling.literal)
        assert suffix is not None
        assert LITERAL_SUFFIX[datatype] == suffix.group()
        assert f"extern {spelling.c_type} M;" in rendered["ddd_globals.h"]
        assert f"extern const {spelling.c_type} P;" in rendered["ddd_globals.h"]

        a2l = rendered["Device.a2l"]
        layout = f"RL_VALUES_{spelling.a2l_type}"
        assert f"/begin RECORD_LAYOUT {layout}" in a2l
        assert f"FNC_VALUES 1 {spelling.a2l_type} ROW_DIR DIRECT" in a2l
        assert f"{spelling.a2l_type} NO_COMPU_METHOD 0 0 {spelling.limits}" in a2l
        assert f"VALUE 0x00000000 {layout} 0 NO_COMPU_METHOD {spelling.limits}" in a2l

        info = datatype.info
        assert info.size == spelling.size
        assert info.is_float is spelling.is_float
        assert info.is_signed is spelling.is_signed
        assert info.raw_min == spelling.raw_min
        assert info.raw_max == spelling.raw_max

    def test_the_discriminator_tags_are_derived_from_the_unions(self) -> None:
        """The loader hides these from diagnostics; a new variant must not be forgotten."""
        from ddd.loading import _UNION_TAGS

        assert {kind.value for kind in ObjectKind} <= _UNION_TAGS
        # A floor of the kinds known today rather than a derivation: derived from the same
        # union, the assertion could not notice a kind dropping out of it.
        assert {"identity", "linear", "enum", "string"} <= _UNION_TAGS
        assert all(isinstance(tag, str) for tag in _UNION_TAGS)

    def test_the_contract_carries_no_presentation_logic(self) -> None:
        """How a finding is phrased belongs to the checker, not to the file format."""
        text = (SOURCE / "models" / "objects.py").read_text(encoding="utf-8")
        for word in ("describe_field", "interface_signature", "storage_signature"):
            assert word not in text

    def test_no_module_reaches_a_private_name_of_another(self) -> None:
        """A name a module keeps private is one it may change without asking anyone, and reached
        from another module it would be a rule two modules share and neither has named. Every import
        of the package is read, and every attribute read off a module of it that an import binds."""
        reached: list[str] = []
        for path in sorted(SOURCE.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            reached += _private_names_reached(tree, path.relative_to(SOURCE.parent).as_posix())
        assert not reached, f"private names reached from another module: {reached}"

    @pytest.mark.parametrize(
        ("source", "reached"),
        [
            ("from ddd import analysis\nanalysis._c", ["m.py:2 analysis._c"]),
            ("from ddd.analysis import _c", ["m.py:1 ddd.analysis._c"]),
            ("import ddd.analysis\nddd.analysis._c", ["m.py:2 ddd.analysis._c"]),
            ("from ddd import gui\ngui.session._x", ["m.py:2 gui.session._x"]),
            ("import ddd.gui.session\nddd.gui.session._x", ["m.py:2 ddd.gui.session._x"]),
            ("from ddd import gui\ngetattr(gui.session, '_x')", ["m.py:2 gui.session._x"]),
            ("from ddd import gui\ngui.Session._x", []),
            ("import ddd.analysis as a\na._c", ["m.py:2 a._c"]),
            ("from ddd import analysis\ngetattr(analysis, '_c')", ["m.py:2 analysis._c"]),
            ("import ddd.analysis\ngetattr(ddd.analysis, '_c', None)", ["m.py:2 ddd.analysis._c"]),
            ("from ddd import analysis\nanalysis.public\ngetattr(analysis, 'public')", []),
            ("from ddd import analysis\nanalysis.__doc__", []),
            ("class A:\n    _c = 1\nA._c\nself._c\ngetattr(A, '_c')", []),
        ],
        ids=[
            "an-attribute",
            "an-import-by-name",
            "an-attribute-of-a-dotted-import",
            "a-submodule-of-a-bound-module",
            "a-submodule-of-a-dotted-import",
            "a-getattr-of-a-submodule",
            "a-name-in-a-submodule-is-no-module",
            "an-attribute-of-an-alias",
            "a-getattr",
            "a-getattr-of-a-dotted-import",
            "a-public-name",
            "a-dunder",
            "a-name-of-no-module",
        ],
    )
    def test_the_guard_of_private_names_sees_each_way_of_reaching_one(
        self, source: str, reached: list[str]
    ) -> None:
        assert _private_names_reached(ast.parse(source), "m.py") == reached


class TestContract:
    def test_the_dictionary_round_trips_through_json(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size=3, input="M"),
                    declare("local", "M", "uint16", unit="Hz", conversion={"factor": 0.5}),
                    declare("local", "C", "uint8", kind="curve", axis="Ax", init=[1, 2, 3]),
                ),
            },
        )
        assert dictionary is not None
        again = DataDictionary.model_validate_json(dictionary.model_dump_json())
        assert again == dictionary

    def test_a_backend_generates_the_same_from_a_reloaded_dictionary(self, tree: Path) -> None:
        """A third party feeding `ddd dump` output back in must get identical output."""
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", "uint16", init=7)),
            },
        )
        assert dictionary is not None
        reloaded = DataDictionary.model_validate(json.loads(dictionary.model_dump_json()))
        direct = _contents(render(dictionary, [CBackend(TEMPLATES), A2lBackend()], tree / "a"))
        indirect = _contents(render(reloaded, [CBackend(TEMPLATES), A2lBackend()], tree / "b"))
        assert direct == indirect

    def test_everything_is_resolved_for_the_backends(self, tree: Path) -> None:
        """A backend never has to derive anything: limits and shapes are already there."""
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size=4),
                    declare("local", "C", "uint8", kind="curve", axis="Ax"),
                ),
            },
        )
        assert dictionary is not None
        curve = dictionary.by_name["C"]
        assert curve.shape == (4,)  # taken from the axis, not left to the backend
        assert curve.limits.min == 0  # filled in from datatype and conversion
        assert curve.limits.max == 255

    def test_the_contract_publishes_a_schema(self) -> None:
        schema = DataDictionary.model_json_schema()
        assert schema["additionalProperties"] is False
        assert set(schema["properties"]) == {
            "format",
            "name",
            "description",
            "source",
            "components",
            "objects",
            "enums",
            "constants",
            "rasters",
            "types",
            "instances",
            "leaves",
            "plugins",
            "extensions",
        }


class TestDriver:
    def test_backends_can_be_selected_one_by_one(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        c_only = _names(render(dictionary, [CBackend(TEMPLATES)], tree / "gen"))
        a2l_only = _names(render(dictionary, [A2lBackend()], tree / "gen"))
        assert not [name for name in c_only if name.endswith(".a2l")]
        assert a2l_only == {"P.a2l"}

    def test_a_third_backend_needs_no_change_anywhere(self, tree: Path) -> None:
        """The point of the split: a new output format is a new object, nothing else."""

        class CsvBackend:
            name = "csv"

            def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
                rows = "\n".join(
                    f"{e.name},{e.datatype.value},{e.owner}" for e in dictionary.objects
                )
                return [GeneratedFile(output_dir / "dictionary.csv", rows + "\n")]

        assert isinstance(CsvBackend(), Backend)
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", "uint16")),
            },
        )
        assert dictionary is not None
        files = render(dictionary, [CsvBackend()], tree / "gen")
        assert files[0].content == "X,uint16,A\n"

    def test_two_backends_claiming_one_path_is_refused(self, tree: Path) -> None:
        class Greedy:
            name = "greedy"

            def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
                return [GeneratedFile(output_dir / "ddd_types.h", "")]

        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        with pytest.raises(ValueError, match="would both write"):
            render(dictionary, [CBackend(TEMPLATES), Greedy()], tree / "gen")

    def test_a_backend_writing_the_manifest_is_refused(self, tree: Path) -> None:
        """The record of what a run wrote cannot also be one of the files it wrote: overwritten
        by a backend, it would name whatever that backend rendered, and the next run would
        delete the directory's real contents for want of them."""

        class Bookkeeper:
            name = "bookkeeper"

            def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
                return [GeneratedFile(output_dir / MANIFEST_NAME, "{}")]

        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        with pytest.raises(
            ValueError, match=re.escape(f"backend 'bookkeeper' would write '{MANIFEST_NAME}'")
        ):
            render(dictionary, [CBackend(TEMPLATES), Bookkeeper()], tree / "gen")

    def test_a_dotdot_alias_of_a_claimed_path_is_the_same_clash(self, tree: Path) -> None:
        class Sneaky:
            name = "sneaky"

            def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
                return [GeneratedFile(output_dir / "sub" / ".." / "ddd_globals.h", "")]

        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        with pytest.raises(
            ValueError,
            match=re.escape("the sneaky and c backends would both write 'ddd_globals.h'"),
        ):
            render(dictionary, [CBackend(TEMPLATES), Sneaky()], tree / "gen")

    def test_a_bare_relative_path_is_anchored_to_the_output_directory(self, tree: Path) -> None:
        class Sneaky:
            name = "sneaky"

            def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
                return [GeneratedFile(Path("ddd_globals.c"), "")]

        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        with pytest.raises(
            ValueError,
            match=re.escape("the sneaky and c backends would both write 'ddd_globals.c'"),
        ):
            render(dictionary, [CBackend(TEMPLATES), Sneaky()], tree / "gen")

    def test_a_backend_escaping_the_output_directory_is_refused(self, tree: Path) -> None:
        class Escapee:
            name = "escapee"

            def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
                return [GeneratedFile(output_dir.parent / "escape.h", "")]

        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        out = tree / "gen"
        with pytest.raises(ValueError) as error:
            render(dictionary, [Escapee()], out)
        assert str(error.value) == (
            "backend 'escapee' writes outside the output directory: "
            f"{(tree / 'escape.h').resolve().as_posix()}"
        )

    def test_a_file_in_a_subdirectory_is_resolved_and_kept(self, tree: Path) -> None:
        class Nested:
            name = "nested"

            def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
                # The extra "." and the climb through "other" are here on purpose: tmp_path is
                # already a resolved, symlink-free path, so a plain "sub" / "x.h" would compare
                # equal to its own .resolve() whether or not render() resolved anything at all.
                # A non-canonical spelling is what actually pins render() doing the resolving.
                return [GeneratedFile(output_dir / "other" / ".." / "sub" / "." / "x.h", "hi\n")]

        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        out = tree / "gen"
        files = render(dictionary, [Nested()], out)
        assert files[0].path == (out / "sub" / "x.h").resolve()


def _contents(files: list[GeneratedFile]) -> dict[str, str]:
    return {file.path.name: file.content for file in files}


def _names(files: list[GeneratedFile]) -> set[str]:
    return {file.path.name for file in files}


def test_the_demo_dictionary_round_trips(tmp_path: Path) -> None:
    """The dictionary of the real example survives a write and a read."""
    from ddd.analysis import analyze
    from ddd.diagnostics import DiagnosticBag
    from ddd.loading import load_workspace

    bag = DiagnosticBag()
    workspace = load_workspace(DEMO, bag)
    assert workspace is not None
    dictionary = analyze(workspace, bag)
    target = tmp_path / "dump.json"
    target.write_text(dictionary.model_dump_json(indent=2), encoding="utf-8")
    assert DataDictionary.model_validate_json(target.read_text(encoding="utf-8")) == dictionary


class TestTemplateErrorReporting:
    """What jinja says, turned into the one line a template author can act on."""

    def test_an_error_without_a_traceback_still_names_the_template(self) -> None:
        """No frame to read a line off; the message goes out without one rather than not at
        all. The lined variants are covered end to end through the cli."""
        from jinja2 import TemplateError

        from ddd.backends.base import describe_template_error

        described = describe_template_error("x.c.jinja2", TemplateError("boom"))
        assert described == "cannot render template 'x.c.jinja2': boom"

    def test_a_per_component_render_names_its_component(self) -> None:
        """One template, many renders: without the component the author cannot tell which
        of them tripped over data only that component has."""
        from jinja2 import TemplateError

        from ddd.backends.base import describe_template_error

        described = describe_template_error(
            "{component}.h.jinja2", TemplateError("boom"), component="Beta"
        )
        assert described == (
            "cannot render template '{component}.h.jinja2' for component 'Beta': boom"
        )

    def helpers(self, tree: Path, helper: str, main: str) -> Path:
        """A template directory whose rendered template leans on ``_helper.jinja2``."""
        templates = tree / "templates"
        templates.mkdir()
        (templates / "_helper.jinja2").write_text(helper, encoding="utf-8")
        (templates / "main.c.jinja2").write_text(main, encoding="utf-8")
        return templates

    def test_a_runtime_error_inside_a_helper_names_the_helper(self, tree: Path) -> None:
        """The line is the helper's, so the file has to be the helper's too: reported under
        the importing template's name it points at whatever that file's line 4 happens to
        be, which is nothing to do with the mistake."""
        from ddd.backends.base import make_environment, render_template

        templates = self.helpers(
            tree,
            "{% macro emit() %}\n/* two */\n/* three */\n{{ none.x }}\n{% endmacro %}\n",
            '{% import "_helper.jinja2" as helper %}\n/* two */\n{{ helper.emit() }}\n',
        )
        with pytest.raises(ValueError) as caught:
            render_template(make_environment(templates), "main.c.jinja2", tree / "out.c")
        assert str(caught.value) == (
            "cannot render template 'main.c.jinja2', line 4 of '_helper.jinja2': "
            "'None' has no attribute 'x'"
        )

    def test_a_syntax_error_inside_a_helper_names_the_helper(self, tree: Path) -> None:
        """The other half of the same gap: a helper that does not parse is reported with its
        own line under the name of the template that imported it."""
        from ddd.backends.base import make_environment, render_template

        templates = self.helpers(
            tree,
            "{# one #}\n{# two #}\n{% if %}\n",
            '{% import "_helper.jinja2" as helper %}\n',
        )
        with pytest.raises(ValueError) as caught:
            render_template(make_environment(templates), "main.c.jinja2", tree / "out.c")
        assert "cannot render template 'main.c.jinja2', line 3 of '_helper.jinja2': " in str(
            caught.value
        )

    def test_a_failure_in_the_rendered_template_itself_names_it_once(self, tree: Path) -> None:
        """Nothing is appended when the failing frame is the template being rendered - the
        name is already the first thing the line says."""
        from ddd.backends.base import make_environment, render_template

        templates = self.helpers(tree, "{# unused #}\n", "/* one */\n{{ none.x }}\n")
        with pytest.raises(ValueError) as caught:
            render_template(make_environment(templates), "main.c.jinja2", tree / "out.c")
        assert str(caught.value) == (
            "cannot render template 'main.c.jinja2', line 2: 'None' has no attribute 'x'"
        )


class TestTheTemplatesARunOpens:
    """Which files a run reads as templates: :func:`ddd.backends.base.templates_opened`.

    A template reaches another by a name written in it, whatever the file is called and wherever
    a linked folder leads, so nothing but the loader can say which files a run read, and it says
    so as it opens them.
    """

    def made(self, tree: Path, files: dict[str, str]) -> Path:
        """A template directory holding these files, and a shared one it reaches by a link."""
        templates = tree / "tpl"
        shared = tree / "shared"
        for directory in (templates / "parts", shared):
            directory.mkdir(parents=True)
        directory_link(templates / "linked", shared)
        for name, text in files.items():
            (templates / name).write_text(text, encoding="utf-8")
        return templates

    def opened(self, templates: Path, name: str = "a.c.jinja2") -> tuple[str, list[Path]]:
        """What ``name`` renders, and the files opened meanwhile."""
        opened: list[Path] = []
        with templates_opened(opened):
            made = render_template(make_environment(templates), name, templates / "out.c")
        return made.content, opened

    @pytest.mark.parametrize(
        ("helper", "names"),
        [
            pytest.param("macros.txt", "{% import 'macros.txt' as m %}{{ m.hi() }}", id="import"),
            pytest.param("m", "{% from 'm' import hi %}{{ hi() }}", id="from-import"),
            pytest.param("parts/x.h", "{% include 'parts/x.h' %}", id="include"),
            pytest.param("x.h", "{% include '/x.h' %}", id="a-leading-slash"),
            pytest.param("x.h", "{% include ['gone.h', 'x.h'] %}", id="the-one-there-of-two"),
            pytest.param("base.inc", "{% extends 'base.inc' %}", id="extends"),
            pytest.param("linked/x.h", "{% include 'linked/x.h' %}", id="a-linked-folder"),
        ],
    )
    def test_a_file_a_template_reaches_is_opened(self, helper: str, names: str, tree: Path) -> None:
        """Whatever it is called, and by its path as the disk has it once it is resolved."""
        text = "{% macro hi() %}hi{% endmacro %}\n"
        templates = self.made(tree, {"a.c.jinja2": names, helper: text, "unnamed.txt": text})
        read = [templates / "a.c.jinja2", templates / helper]
        assert self.opened(templates)[1] == read
        assert (templates / helper).resolve().parent.name == (
            "shared" if helper.startswith("linked/") else (templates / helper).parent.name
        )

    @pytest.mark.parametrize(
        "names",
        [
            pytest.param("{% include 'gone.h' ignore missing %}", id="one-that-is-not-there"),
            pytest.param("{% if false %}{% include 'x.h' %}{% endif %}", id="a-branch-not-taken"),
            pytest.param("{# {% include 'x.h' %} #}", id="a-comment"),
        ],
    )
    def test_a_file_a_template_only_names_is_not_opened(self, names: str, tree: Path) -> None:
        templates = self.made(tree, {"a.c.jinja2": names, "x.h": "x\n"})
        assert self.opened(templates)[1] == [templates / "a.c.jinja2"]

    def test_the_file_is_the_one_that_was_opened(self, tree: Path) -> None:
        """A directory spelled through ``..`` after a link is the linked folder's parent where the
        system walks the path, and the link's own where it shortens the text first, as Windows
        does. Either way the file named is the one whose text was rendered."""
        for directory in ("tpl", "far/tpl", "far/deep"):
            (tree / directory).mkdir(parents=True)
        for directory in ("tpl", "far/tpl"):
            (tree / directory / "a.c.jinja2").write_text(f"{directory}\n", encoding="utf-8")
        directory_link(tree / "link", tree / "far" / "deep")
        content, opened = self.opened(tree / "link" / ".." / "tpl")
        assert [path.read_text(encoding="utf-8") for path in opened] == [content]

    def test_what_is_opened_outside_the_block_is_not_kept(self, tree: Path) -> None:
        """Before it, after it, and after one that ended in an error: a run asks for its own."""
        templates = self.made(tree, {"a.c.jinja2": "x\n", "b.c.jinja2": "{{ none.x }}\n"})
        opened: list[Path] = []
        environment = make_environment(templates)
        environment.get_template("a.c.jinja2")
        with (
            pytest.raises(ValueError, match="'None' has no attribute 'x'"),
            templates_opened(opened),
        ):
            render_template(environment, "b.c.jinja2", tree / "out.c")
        make_environment(templates).get_template("a.c.jinja2")
        assert opened == [templates / "b.c.jinja2"]


class TestObjectViewComposition:
    """``.definition`` is documented template api, kept whole for templates that want the
    one-liner; the shipped example composes from the parts instead, to put a section
    attribute between the declarator and the initialiser."""

    def view(self, **overrides: object) -> object:
        from ddd.backends.c.model import ObjectView
        from ddd.models import ObjectKind

        parts: dict[str, object] = {
            "name": "Gain",
            "kind": ObjectKind.PARAMETER,
            "c_type": "uint16_t",
            "datatype": "uint16",
            "array_suffix": "[4]",
            "constant": True,
            "volatile": False,
            "initializer": "{ 1U, 2U, 3U, 4U }",
            "comment": None,
            "condition": None,
            "owner": "A",
            "consumers": (),
        }
        parts.update(overrides)
        return ObjectView(**parts)  # type: ignore[arg-type]

    def test_the_one_liner_carries_the_initializer(self) -> None:
        assert self.view().definition == "const uint16_t Gain[4] = { 1U, 2U, 3U, 4U }"

    def test_the_one_liner_without_an_initializer_stops_at_the_declarator(self) -> None:
        assert self.view(initializer=None).definition == "const uint16_t Gain[4]"


class Walked(tuple):  # type: ignore[type-arg]
    """A tuple that counts how often something walked it from the beginning.

    The repetitions below were measured in seconds on a project of a thousand components, and
    seconds are no way to hold them: a test that fails when the machine is busy is a test
    somebody deletes. What is counted instead is how many times the model builders walk the
    project, which is a property of the code and of nothing else. The dictionary is frozen,
    so the counting tuples are put in with ``model_copy``, which replaces a field without
    validating it.
    """

    walks: int

    def __new__(cls, items: Any) -> Walked:
        walked: Walked = super().__new__(cls, items)
        walked.walks = 0
        return walked

    def __iter__(self) -> Any:
        self.walks += 1
        return super().__iter__()


def counting(dictionary: DataDictionary, *fields: str) -> tuple[DataDictionary, list[Walked]]:
    """The same dictionary, with each named field counting the walks over it."""
    counters = [Walked(getattr(dictionary, field)) for field in fields]
    return dictionary.model_copy(update=dict(zip(fields, counters, strict=True))), counters


def walks(counters: list[Walked]) -> int:
    return sum(counter.walks for counter in counters)


class TestTheWorkGrowsWithTheProject:
    """What the model builders do per component, counted rather than timed.

    A model built out of a project of N components walked the whole project N times over: the
    c model asked the dictionary for the objects of each component, which scans every object
    there is, and the a2l walked every leaf once per component to find the ones that
    component's structured variables contribute. At a thousand components of fifty objects
    the first alone was 44 000 000 comparisons. Nothing about the answers changes here; the
    project is bucketed once and read out of the bucket.
    """

    def project_of(self, tree: Path, components: int) -> DataDictionary:
        """N components, each with a plain object, a structured variable and a reader."""
        files: dict[str, Any] = {
            "project.ddd.json": project("P", "*.ddd.json", "types/t.ddd.json"),
            "types/t.ddd.json": {
                "types": [
                    {
                        "type": "struct",
                        "name": "Block_t",
                        "description": "two members",
                        "members": [
                            {
                                "name": "value",
                                "member": "value",
                                "description": "a member",
                                "datatype": "uint16",
                                "conversion": {},
                            },
                            {
                                "name": "ready",
                                "member": "value",
                                "description": "another",
                                "datatype": "uint8",
                                "conversion": {},
                            },
                        ],
                    }
                ]
            },
        }
        for index in range(components):
            files[f"c{index}.ddd.json"] = component(
                f"C{index}",
                declare("output", f"Plain{index}", "uint16"),
                declare("output", f"Block{index}", typename="Block_t"),
                declare("input", f"Plain{(index + 1) % components}", "uint16"),
                description=f"component {index}",
            )
        dictionary, bag = run_analysis(tree, files, severities=("unused-output=ignore",))
        assert dictionary is not None, [finding.render() for finding in bag]
        return dictionary

    def test_the_c_model_walks_the_objects_a_fixed_number_of_times(self, tree: Path) -> None:
        """``dictionary.owned_by(component.name)`` scans every object of the project, and was
        asked once per component - the largest single phase of a generation."""
        from ddd.backends.c.model import build_code_model

        few, counted_few = counting(self.project_of(tree / "few", 2), "objects", "instances")
        many, counted_many = counting(self.project_of(tree / "many", 20), "objects", "instances")
        build_code_model(few, COptions(), "ddd")
        build_code_model(many, COptions(), "ddd")
        assert walks(counted_many) == walks(counted_few), (
            f"the c model walks the project {walks(counted_many)} times at twenty components "
            f"and {walks(counted_few)} at two, so the work is quadratic in the components"
        )

    def test_the_a2l_model_walks_the_leaves_a_fixed_number_of_times(self, tree: Path) -> None:
        """The ``GROUP`` of a component names the members of the structured variables it
        declares, which were looked for by walking every leaf of the project, per group."""
        from ddd.backends.a2l.model import build_a2l_model

        few, counted_few = counting(self.project_of(tree / "few", 2), "leaves")
        many, counted_many = counting(self.project_of(tree / "many", 20), "leaves")
        build_a2l_model(few, A2lOptions(), "ddd")
        build_a2l_model(many, A2lOptions(), "ddd")
        assert walks(counted_many) == walks(counted_few), (
            f"the a2l model walks the leaves {walks(counted_many)} times at twenty components "
            f"and {walks(counted_few)} at two"
        )

    def test_the_names_the_a2l_addresses_are_not_a_second_model(self, tree: Path) -> None:
        """Which symbols a build's address map is weighed against comes off the same two selections
        the file is rendered from. It comes off no second model, built and thrown away - which would
        build the a2l twice for every build that has a map."""
        from ddd.backends.a2l.model import addressed_symbols

        dictionary, counted = counting(self.project_of(tree, 4), "objects", "leaves")
        names = addressed_symbols(dictionary)
        assert "Plain0" in names and "Block0.value" in names, names
        assert walks(counted) <= 4, (
            f"reading the addressed names walks the project {walks(counted)} times, which is "
            f"more than the two selections it is"
        )


class TestADiamondOfStructures:
    """The alignment of a placed structure is a walk over the types, and it met each twice.

    ``L0_t`` holding two ``L1_t``, down to a type whose members are external - which
    contribute no leaf, so the cap on the leaves of a variable never weighs the tree - is a
    walk that doubles per level: 23 seconds of c model at twenty-four levels against 1.7 at
    twenty. Contrived, and cheap to settle: the types of a dictionary are acyclic by
    construction, so an answer per type name is an answer for good.
    """

    def diamond(self, tree: Path, depth: int) -> DataDictionary:
        types: list[dict[str, Any]] = [
            {"type": "external", "name": "Ext_t", "description": "opaque", "header": "ext.h"}
        ]
        for level in reversed(range(depth)):
            inner = "Ext_t" if level == depth - 1 else f"L{level + 1}_t"
            types.append(
                {
                    "type": "struct",
                    "name": f"L{level}_t",
                    "description": f"level {level}",
                    "members": [
                        {"name": part, "member": "value", "description": "d", "typename": inner}
                        for part in ("a", "b")
                    ],
                }
            )
        files: dict[str, Any] = {
            "project.ddd.json": project("P", "types.ddd.json", "s.ddd.json", "c.ddd.json"),
            "types.ddd.json": {"types": types},
            "s.ddd.json": {
                "sections": [{"section": ".fast", "access": "read-write", "alignment": 8}]
            },
            "c.ddd.json": component(
                "C", declare("output", "Inst", typename="L0_t", section=".fast")
            ),
        }
        dictionary, bag = run_analysis(tree, files, severities=("unused-output=ignore",))
        assert dictionary is not None, [finding.render() for finding in bag]
        assert dictionary.instances, "the placed structured variable is what walks the types"
        return dictionary

    def walked(self, tree: Path, depth: int) -> int:
        """How often the c model walks the members of a type, at this depth."""
        from ddd.backends.c.model import build_code_model

        dictionary = self.diamond(tree, depth)
        counters = [Walked(entry.members) for entry in dictionary.types]
        types = tuple(
            entry.model_copy(update={"members": counter})
            for entry, counter in zip(dictionary.types, counters, strict=True)
        )
        build_code_model(dictionary.model_copy(update={"types": types}), COptions(), "ddd")
        return walks(counters)

    def test_each_type_is_weighed_once_however_deep_the_diamond(self, tree: Path) -> None:
        shallow = self.walked(tree / "shallow", 8)
        deep = self.walked(tree / "deep", 16)
        assert deep <= 3 * shallow, (
            f"twice the levels is {deep} walks against {shallow}, so each level still costs "
            f"twice what the one above it does"
        )
