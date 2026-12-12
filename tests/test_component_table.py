"""The rows ``GET /api/component`` answers for a component's table (3:I3)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Final

import pytest

from conftest import (
    NAMED_BY_NO_TEXT,
    TABLED,
    component,
    declare,
    first_revision,
    project,
    scalar_type,
    struct_type,
    types,
    write_tree,
)
from ddd.component_table import ComponentTable, DeclarationRow, component_table
from ddd.gui.session import Revision
from ddd.object_values import grid_of, grids_opening
from ddd.plans import PlanRefusalError

TIMES: Final = " \N{MULTIPLICATION SIGN} "


def _revision(root: Path, files: dict[str, Any]) -> Revision:
    write_tree(root, files)
    return first_revision(root, root / "p.ddd.json")


def _table(revision: Revision, root: Path, name: str) -> ComponentTable:
    assert revision.index is not None
    return component_table(revision.index, revision.dictionary, (root / name).resolve(), {})


def _rows(table: ComponentTable) -> dict[str | None, DeclarationRow]:
    return {row.name: row for row in table.rows}


def _draws(revision: Revision, name: str) -> bool:
    """Whether the values page has a grid to draw of ``name``: :func:`grid_of` answers without
    refusing, its answer not text and with a shape or a row for cells."""
    assert revision.index is not None and revision.dictionary is not None
    try:
        grid = grid_of(revision.dictionary, revision.index, name)
    except PlanRefusalError:
        return False
    return grid.stated != "text" and bool(grid.shape or grid.rows)


@pytest.fixture
def tabled(tmp_path: Path) -> tuple[Revision, Path]:
    return _revision(tmp_path, TABLED), tmp_path


class TestTheRowsOfAComponent:
    def test_each_entry_of_the_interface_is_a_row_in_the_file_s_order(self, tabled) -> None:
        revision, root = tabled
        table = _table(revision, root, "a.ddd.json")
        assert table.name == "A"
        assert [(row.pointer, row.scope, row.name, row.kind, row.type) for row in table.rows] == [
            ("component.interface[0]", "output", "Block", "value_block", "Speed_t"),
            ("component.interface[1]", "output", "Meas", "measurement", "Speed_t"),
            ("component.interface[2]", "output", "Ax", "axis", "uint8"),
            ("component.interface[3]", "output", "OverStruct", "curve", "Sample_t"),
            ("component.interface[4]", "output", "Sampled", "measurement", "Sample_t"),
            ("component.interface[5]", "output", "Cube", "value_block", "uint8"),
            ("component.interface[6]", "output", "Own", "measurement", "uint8"),
            ("component.interface[7]", "local", "Driven", "measurement", "Driver_t"),
            ("component.interface[8]", "output", "Label", "measurement", "uint8"),
        ]

    def test_a_value_block_naming_a_scalar_type_with_dimensions_opens_its_grid(
        self, tabled
    ) -> None:
        revision, root = tabled
        block = _rows(_table(revision, root, "a.ddd.json"))["Block"]
        assert (block.shape, block.grid, block.unit) == ("4", True, "rpm")

    def test_a_measurement_naming_a_scalar_type_means_the_type_s_unit(self, tabled) -> None:
        revision, root = tabled
        meas = _rows(_table(revision, root, "a.ddd.json"))["Meas"]
        assert (meas.unit, meas.shape, meas.grid) == ("rpm", "scalar", True)

    def test_a_curve_naming_a_structure_opens_no_grid(self, tabled) -> None:
        revision, root = tabled
        curve = _rows(_table(revision, root, "a.ddd.json"))["OverStruct"]
        assert (curve.shape, curve.grid) == ("curve", False)

    def test_a_reader_means_the_unit_its_own_type_fixes(self, tabled) -> None:
        """The unit of each declaration, as the variable's panel lists it: the producer's own
        ``1/min`` on its row, and on the reader's the ``rpm`` the type it names fixes, which is
        what ``definition-mismatch`` holds against the producer's."""
        revision, root = tabled
        assert _rows(_table(revision, root, "a.ddd.json"))["Own"].unit == "1/min"
        reader = _rows(_table(revision, root, "b.ddd.json"))["Own"]
        assert (reader.unit, reader.grid) == ("rpm", True)

    def test_a_grid_opens_where_the_code_that_draws_it_draws_it(self, tabled) -> None:
        """Every row's flag is what :func:`~ddd.object_values.grid_of` does with its name: draw
        a grid - not text, and with a shape or a row to lay cells in - or refuse one, or answer
        values with no cell to draw. Each answer is met."""
        revision, root = tabled
        assert revision.index is not None and revision.dictionary is not None
        flags: dict[str | None, bool] = {}
        for name in ("a.ddd.json", "b.ddd.json"):
            for row in _table(revision, root, name).rows:
                assert row.name is not None
                drawn = _draws(revision, row.name)
                assert row.grid is drawn, row.name
                flags[row.name] = drawn
        assert flags == {
            "Block": True,
            "Meas": True,
            "Ax": True,
            "OverStruct": False,
            "Sampled": False,
            "Cube": False,
            "Own": True,
            "Driven": False,
            "Label": False,
        }

    def test_the_shape_is_the_page_s_words_for_it(self, tabled) -> None:
        """Dimensions as the file spells each, a constant's name among them; the kind's own word
        for an axis, a curve or a map; ``scalar`` for a number of no dimensions, whether its own
        datatype or a scalar type stores it; and nothing for a structure or an external type."""
        revision, root = tabled
        rows = _rows(_table(revision, root, "a.ddd.json"))
        assert {name: row.shape for name, row in rows.items()} == {
            "Block": "4",
            "Meas": "scalar",
            "Ax": "axis",
            "OverStruct": "curve",
            "Sampled": None,
            "Cube": f"2{TIMES}2{TIMES}N",
            "Own": "scalar",
            "Driven": None,
            "Label": "scalar",
        }

    def test_a_description_is_the_declaration_s_own_and_none_is_empty(self, tabled) -> None:
        revision, root = tabled
        rows = _rows(_table(revision, root, "a.ddd.json"))
        assert rows["Own"].description == "the engine's own speed"
        assert rows["Meas"].description == ""

    def test_a_declaration_of_no_unit_naming_no_type_has_none(self, tabled) -> None:
        revision, root = tabled
        rows = _rows(_table(revision, root, "a.ddd.json"))
        assert (rows["Ax"].unit, rows["Sampled"].unit, rows["Driven"].unit) == ("", "", "")


class TestAProjectThatDidNotResolve:
    def test_no_row_opens_a_grid(self, tmp_path: Path) -> None:
        """A file of the project that does not parse leaves the project unresolved, and the
        values page then draws no grid of anything: no row says one opens."""
        revision = _revision(tmp_path, {**TABLED, "b.ddd.json": '{"component": {"name": "B"'})
        assert revision.dictionary is None
        table = _table(revision, tmp_path, "a.ddd.json")
        assert [row.grid for row in table.rows] == [False] * 9
        assert _rows(table)["Meas"].unit == "rpm"

    def test_a_datatype_the_schema_refuses_leaves_the_project_unresolved_too(
        self, tmp_path: Path
    ) -> None:
        """Not only a file that does not parse: any file keeping the project from resolving,
        here a declaration of a datatype the schema has none of, leaves no row a grid."""
        revision = _revision(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "X", "uint7"), declare("output", "Y")
                ),
            },
        )
        assert revision.dictionary is None
        rows = _table(revision, tmp_path, "a.ddd.json").rows
        assert [(row.name, row.grid) for row in rows] == [("X", False), ("Y", False)]


class TestAFileThatDoesNotLoad:
    """A component whose file parses and does not load is still read row by row, as its text
    states it: what is not text where text belongs reads as nothing, and a definition naming
    its storage twice is read by its ``datatype``, the first of the two."""

    def test_an_entry_states_what_it_states_and_nothing_else(self, tmp_path: Path) -> None:
        odd = {
            "component": {
                "name": "B",
                "interface": [
                    {"scope": 1, "definition": {"kind": "measurement", "description": 7}},
                    7,
                    {"scope": "input", "definition": {"name": "Torque", "datatype": 3}},
                    {
                        "scope": "input",
                        "definition": {"name": "Gone", "typename": "Nope_t", "unit": 5},
                    },
                    {"definition": {"name": "Both", "typename": "Speed_t", "datatype": "uint8"}},
                ],
            }
        }
        revision = _revision(tmp_path, {**TABLED, "b.ddd.json": odd})
        table = _table(revision, tmp_path, "b.ddd.json")
        assert table == ComponentTable(
            name="B",
            rows=(
                DeclarationRow(
                    pointer="component.interface[0]",
                    scope=None,
                    name=None,
                    kind="measurement",
                    type=None,
                    unit="",
                    shape=None,
                    grid=False,
                    description="",
                ),
                DeclarationRow(
                    pointer="component.interface[1]",
                    scope=None,
                    name=None,
                    kind=None,
                    type=None,
                    unit="",
                    shape=None,
                    grid=False,
                    description="",
                ),
                DeclarationRow(
                    pointer="component.interface[2]",
                    scope="input",
                    name="Torque",
                    kind=None,
                    type=None,
                    unit="",
                    shape=None,
                    grid=False,
                    description="",
                ),
                DeclarationRow(
                    pointer="component.interface[3]",
                    scope="input",
                    name="Gone",
                    kind=None,
                    type="Nope_t",
                    unit="",
                    shape=None,
                    grid=False,
                    description="",
                ),
                DeclarationRow(
                    pointer="component.interface[4]",
                    scope=None,
                    name="Both",
                    kind=None,
                    type="uint8",
                    unit="rpm",
                    shape="scalar",
                    grid=False,
                    description="",
                ),
            ),
        )

    def test_a_name_that_is_no_text_is_asked_of_no_grid(self, tmp_path: Path) -> None:
        """Saved since the analysis, while the project's dictionary still resolves and is asked
        which grids open: a name that is a list or an object reads as no name, which no grid is
        asked of, and a kind that is a list as no kind."""
        revision = _revision(tmp_path, TABLED)
        assert revision.dictionary is not None
        write_tree(tmp_path, {"b.ddd.json": NAMED_BY_NO_TEXT})
        rows = _table(revision, tmp_path, "b.ddd.json").rows
        assert [(row.scope, row.name, row.kind, row.grid) for row in rows] == [
            ("input", None, None, False),
            ("input", None, "measurement", False),
        ]

    @pytest.mark.parametrize(
        ("content", "name"),
        [
            ({"component": {"name": "B", "interface": {"x": 1}}}, "B"),
            ({"component": {"name": 2, "interface": []}}, None),
            ({"component": 3}, None),
            ([], None),
        ],
        ids=[
            "an-interface-that-is-no-list",
            "a-name-that-is-no-text",
            "a-component-that-is-no-object",
            "no-object",
        ],
    )
    def test_a_file_stating_no_list_of_declarations_has_no_rows(
        self, tmp_path: Path, content: object, name: str | None
    ) -> None:
        revision = _revision(tmp_path, {**TABLED, "b.ddd.json": json.dumps(content)})
        assert _table(revision, tmp_path, "b.ddd.json") == ComponentTable(name=name, rows=())


TEXT_AND_LISTS: Final = {
    "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
    "a.ddd.json": component(
        "A",
        declare("output", "Word", dimensions=[16], init="OFF"),
        declare("output", "Tag", init="X"),
        declare("output", "Listed", init=[1, 2]),
        declare("output", "Number", init=3),
        declare("output", "Plain"),
    ),
    "b.ddd.json": component(
        "B",
        declare("input", "Word", dimensions=[16]),
        declare("input", "Tag"),
        declare("input", "Listed"),
        declare("input", "Number"),
    ),
}
"""Declarations whose values the page cannot draw as cells: a text init, of a block or of a number
of no dimensions, and a list written for a declaration of no shape, which has no cell for it;
beside them a number and a declaration stating none. ``B`` reads the first three, stating no init
of its own, and a number."""


class TestAGridNeedsACellToDraw:
    def test_a_text_or_a_list_init_opens_no_grid_whichever_declaration_reads_it(
        self, tmp_path: Path
    ) -> None:
        """The producer's init decides, for a reader's row as for its own: the values page draws
        text as text and a list for no shape as nothing, so none of these rows offers a grid."""
        revision = _revision(tmp_path, TEXT_AND_LISTS)
        own = _rows(_table(revision, tmp_path, "a.ddd.json"))
        reads = _rows(_table(revision, tmp_path, "b.ddd.json"))
        assert {name: row.grid for name, row in own.items()} == {
            "Word": False,
            "Tag": False,
            "Listed": False,
            "Number": True,
            "Plain": True,
        }
        assert {name: row.grid for name, row in reads.items()} == {
            "Word": False,
            "Tag": False,
            "Listed": False,
            "Number": True,
        }
        for rows in (own, reads):
            for name, row in rows.items():
                assert _draws(revision, name) is row.grid, (name, row.scope)

    def test_a_row_with_no_shape_text_opens_no_grid_though_its_name_still_would(
        self, tmp_path: Path
    ) -> None:
        """A component saved since the analysis, its ``Meas`` no longer naming a type: the
        project's dictionary still holds the object and draws its grid, but the row has no shape
        to be the button's label, so it offers none."""
        revision = _revision(tmp_path, TABLED)
        saved = json.loads((tmp_path / "a.ddd.json").read_text(encoding="utf-8"))
        for entry in saved["component"]["interface"]:
            if entry["definition"]["name"] == "Meas":
                del entry["definition"]["typename"]
        (tmp_path / "a.ddd.json").write_text(json.dumps(saved), encoding="utf-8")
        assert revision.dictionary is not None
        assert "Meas" in grids_opening(revision.dictionary, ["Meas"])
        meas = _rows(_table(revision, tmp_path, "a.ddd.json"))["Meas"]
        assert (meas.shape, meas.grid) == (None, False)


MISFIT_DROPPED_AND_BIG: Final = {
    "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
    "a.ddd.json": component(
        "A",
        declare("output", "Misfit", dimensions=[2], init=[[1], [2]]),
        declare("output", "Gone", kind="value_block", dimensions=["NOPE"]),
        declare("output", "Big", "uint64", init=2**60 + 1),
    ),
    "b.ddd.json": component(
        "B",
        declare("input", "Misfit", dimensions=[2]),
        declare("input", "Gone", kind="value_block", dimensions=["NOPE"]),
        declare("input", "Big", "uint64"),
    ),
}
"""A block whose init does not fit its shape, a block whose dimension names a constant nothing
declares (so the analysis dropped it), and a whole number the page cannot show exactly, each
beside a reader of it."""


class TestWhereTheValuesPageRefusesOrDrawsNothing:
    @pytest.mark.parametrize("name", ["Misfit", "Gone"])
    def test_a_declaration_the_values_route_refuses_has_no_button_for_it_or_a_reader(
        self, tmp_path: Path, name: str
    ) -> None:
        """An init that does not fit its shape and a declaration the analysis dropped are
        refused by ``GET /api/values``, so neither the producer's row nor a reader's opens a
        grid, though each states a shape."""
        revision = _revision(tmp_path, MISFIT_DROPPED_AND_BIG)
        for file in ("a.ddd.json", "b.ddd.json"):
            row = _rows(_table(revision, tmp_path, file))[name]
            assert row.shape is not None, (file, name)
            assert row.grid is False, (file, name)
            assert _draws(revision, name) is False, (file, name)

    def test_a_whole_number_the_page_cannot_show_exactly_still_opens_its_page(
        self, tmp_path: Path
    ) -> None:
        """Past 2^53 the grid says why it draws none: the values page is still asked, so the
        row still offers it, for the producer and for a reader."""
        revision = _revision(tmp_path, MISFIT_DROPPED_AND_BIG)
        assert revision.index is not None and revision.dictionary is not None
        for file in ("a.ddd.json", "b.ddd.json"):
            assert _rows(_table(revision, tmp_path, file))["Big"].grid is True
        assert _draws(revision, "Big") is True
        assert grid_of(revision.dictionary, revision.index, "Big").unshown == "Big"


MULTIPLY_PRODUCED: Final = {
    "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json", "c.ddd.json"),
    "a.ddd.json": component("A", declare("output", "Twin")),
    "b.ddd.json": component("B", declare("output", "Twin")),
    "c.ddd.json": component("C", declare("input", "Twin")),
}


class TestAVariableProducedInMoreThanOnePlace:
    def test_each_producer_and_a_reader_keeps_its_button(self, tmp_path: Path) -> None:
        """Only an edit of it is refused (``test_gui_api`` pins the refusal): the values page
        still draws its grid, so both producers and the reader offer it."""
        revision = _revision(tmp_path, MULTIPLY_PRODUCED)
        for file in ("a.ddd.json", "b.ddd.json", "c.ddd.json"):
            row = _rows(_table(revision, tmp_path, file))["Twin"]
            assert (row.shape, row.grid) == ("scalar", True), file
        assert _draws(revision, "Twin") is True


TYPED_DIMENSIONS: Final = {
    "p.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
    "t.ddd.json": types(
        scalar_type("Speed_t", unit="rpm"),
        struct_type("Sample_t"),
        {"type": "external", "name": "Driver_t", "header": "driver.h"},
    ),
    "a.ddd.json": component(
        "A",
        declare("output", "Ax", kind="axis", size=3, init=[1, 2, 3]),
        declare("output", "OfStruct", kind="value_block", typename="Sample_t", dimensions=[4]),
        declare("output", "OfExternal", kind="value_block", typename="Driver_t", dimensions=[4]),
        declare("output", "Cv", kind="curve", typename="Speed_t", axis="Ax"),
    ),
}


class TestDimensionsBesideAStorageThatIsNoNumber:
    def test_a_block_of_a_structure_or_an_external_type_states_its_dimension_with_no_grid(
        self, tmp_path: Path
    ) -> None:
        revision = _revision(tmp_path, TYPED_DIMENSIONS)
        rows = _rows(_table(revision, tmp_path, "a.ddd.json"))
        for name in ("OfStruct", "OfExternal"):
            assert (rows[name].shape, rows[name].grid) == ("4", False), name
            assert _draws(revision, name) is False, name

    def test_a_curve_naming_a_scalar_type_states_curve_and_opens_its_grid(
        self, tmp_path: Path
    ) -> None:
        revision = _revision(tmp_path, TYPED_DIMENSIONS)
        cv = _rows(_table(revision, tmp_path, "a.ddd.json"))["Cv"]
        assert (cv.shape, cv.grid) == ("curve", True)
        assert _draws(revision, "Cv") is True
