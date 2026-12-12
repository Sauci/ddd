"""One object's values, as the grid shows them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import component, declare, first_revision, project, write_tree
from ddd import object_values as object_values_module
from ddd.diagnostics import DiagnosticBag
from ddd.editing import edit_text
from ddd.findings_by_file import FindingsByFile
from ddd.gui.session import Revision, Session
from ddd.loading import load_workspace
from ddd.lsp.navigation import Index, index
from ddd.models import Datatype
from ddd.models.common import InitProblem
from ddd.object_values import (
    AXIS_REFERENCES,
    grid_of,
    grids_opening,
    limits_refusal,
    no_grid_because,
    set_cell,
    set_cells,
    set_values,
)
from ddd.plans import Plan, PlanRefusalError

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


@pytest.fixture
def demo() -> tuple[object, Index]:
    """The demo's resolved dictionary and its index: what a grid is read from."""
    session = Session(EXAMPLES / "demo")
    session.open(EXAMPLES / "demo" / "demo.ddd.json")
    revision = session.revision
    assert revision is not None and revision.dictionary is not None
    built = index(load_workspace(EXAMPLES / "demo" / "demo.ddd.json", DiagnosticBag()))
    try:
        yield revision.dictionary, built
    finally:
        session.stop()


class TestWhatTheGridShows:
    def test_a_curve_is_one_row_against_one_axis(self, demo) -> None:
        dictionary, built = demo
        grid = grid_of(dictionary, built, "CurveA")
        assert (grid.kind, grid.datatype, grid.unit) == ("curve", "uint16", "ms")
        assert grid.shape == (6,)
        assert grid.stated == "array"
        assert grid.rows == ((1200, 900, 800, 750, 700, 650),)
        assert [(a.position, a.name, a.unit) for a in grid.axes] == [("axis", "AxisA", "Hz")]
        assert grid.axes[0].breakpoints == (0, 3200, 6400, 12800, 19200, 32000)
        assert grid.owner == "Controller"
        assert grid.file is not None and grid.file.endswith("controller.ddd.json")
        assert grid.pointer == "component.interface[12]"

    def test_a_map_is_rows_of_its_y_axis_and_columns_of_its_x(self, demo) -> None:
        # The order the file already uses: MapA's shape is (4, 6), which is AxisB by AxisA.
        dictionary, built = demo
        grid = grid_of(dictionary, built, "MapA")
        assert grid.shape == (4, 6)
        assert len(grid.rows) == 4 and all(len(row) == 6 for row in grid.rows)
        assert grid.rows[1] == (18, 22, 26, 28, 30, 28)
        assert [(a.position, a.name) for a in grid.axes] == [
            ("x_axis", "AxisA"),
            ("y_axis", "AxisB"),
        ]

    def test_an_axis_lays_against_no_axis_of_its_own(self, demo) -> None:
        # AxisA's references are {"input": "ValueE"} - a reference that is not an axis. A grid
        # laid against every reference would draw ValueE as AxisA's own breakpoints.
        dictionary, built = demo
        grid = grid_of(dictionary, built, "AxisA")
        assert grid.axes == ()
        assert grid.rows == ((0, 3200, 6400, 12800, 19200, 32000),)

    def test_a_value_block_has_a_shape_and_no_axes(self, demo) -> None:
        dictionary, built = demo
        grid = grid_of(dictionary, built, "BlockA")
        assert (grid.kind, grid.shape, grid.axes) == ("value_block", (8,), ())
        assert grid.rows == ((0, 12, 28, 52, 84, 124, 180, 255),)
        assert grid.file is not None and grid.file.endswith("user_interface.ddd.json")

    def test_a_scalar_init_is_that_value_in_every_element(self, demo) -> None:
        dictionary, built = demo
        grid = grid_of(dictionary, built, "CurveB")
        assert grid.stated == "scalar"
        assert grid.rows == ((200, 200, 200, 200, 200, 200),)

    def test_a_text_init_is_no_grid_at_all(self, demo) -> None:
        dictionary, built = demo
        grid = grid_of(dictionary, built, "SoftwareLabel")
        assert (grid.stated, grid.rows) == ("text", ())

    def test_an_absent_init_is_zeros_and_says_so(self, tmp_path) -> None:
        # Every shaped object of examples/demo states an init, so this writes its own project:
        # a value block whose producer states none, which the startup code zeroes.
        from conftest import component, declare, project, write_tree

        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output", "Spare", kind="value_block", datatype="uint8", dimensions=[4]
                    ),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        grid = grid_of(revision.dictionary, built, "Spare")
        session.stop()
        assert (grid.stated, grid.rows) == ("none", ((0, 0, 0, 0),))

    def test_a_two_dimensional_object_with_no_init_is_a_grid_of_zeros(self, tmp_path) -> None:
        # The other arm of the same filling: a shape with two dimensions, which nothing in
        # examples/demo pairs with a scalar or an absent init.
        from conftest import component, declare, project, write_tree

        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output", "Plane", kind="value_block", datatype="uint8", dimensions=[2, 3]
                    ),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            grid = grid_of(revision.dictionary, built, "Plane")
        finally:
            session.stop()
        assert (grid.stated, grid.shape) == ("none", (2, 3))
        assert grid.rows == ((0, 0, 0), (0, 0, 0))

    def test_the_resolved_limits_travel_with_it(self, demo) -> None:
        dictionary, built = demo
        grid = grid_of(dictionary, built, "CurveA")
        assert (grid.minimum, grid.maximum) == (0.0, 655.35)

    def test_a_scalar_is_one_cell(self, demo) -> None:
        # ParameterA, a plain calibration parameter: no dimensions, uint16, init 3200 and a
        # conversion of 0.25. Its one value sits in a grid of one cell, in raw counts as every
        # grid holds them: 3200 raw reads 800 physical.
        dictionary, built = demo
        grid = grid_of(dictionary, built, "ParameterA")
        assert (grid.kind, grid.datatype, grid.unit) == ("parameter", "uint16", "Hz")
        assert grid.shape == ()
        assert grid.rows == ((3200,),)
        assert grid.stated == "scalar"
        assert grid.conversion.factor == 0.25  # type: ignore[attr-defined]
        assert grid.rows[0][0] * grid.conversion.factor == 800  # type: ignore[attr-defined]
        assert grid.file is not None and grid.file.endswith("controller.ddd.json")
        assert grid.pointer is not None

    def test_a_scalar_stating_nothing_is_one_cell_of_zero(self, demo) -> None:
        # The other way its producer can leave init: ValueC states none, so the startup code
        # zeroes it - the one cell reads 0, and `stated` still says nothing is written.
        dictionary, built = demo
        grid = grid_of(dictionary, built, "ValueC")
        assert (grid.shape, grid.rows, grid.stated) == ((), ((0,),), "none")

    def test_a_scalar_that_is_a_boolean_reads_as_a_count(self, tmp_path) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Flag", datatype="boolean", init=True)
                ),
            },
        )
        revision = first_revision(tmp_path, tmp_path / "p.ddd.json")
        assert revision.dictionary is not None and revision.index is not None
        grid = grid_of(revision.dictionary, revision.index, "Flag")
        assert grid.rows == ((1,),)
        assert type(grid.rows[0][0]) is int

    def test_a_scalar_initialised_with_a_list_has_no_cell(self, tmp_path) -> None:
        # A list on an object of no shape is a finding of its own (`init-invalid`) and no value to
        # show: the grid holds no cell for it.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Odd", init=[1, 2])),
            },
        )
        revision = first_revision(tmp_path, tmp_path / "p.ddd.json")
        assert revision.dictionary is not None and revision.index is not None
        grid = grid_of(revision.dictionary, revision.index, "Odd")
        assert (grid.shape, grid.rows) == ((), ())

    def test_an_axis_with_no_init_gives_no_breakpoints(self, tmp_path) -> None:
        # An axis's own producer may state no init at all, legal like any other object's -
        # and the curve over it still reads: the grid degrades to indices, not a crash.
        from conftest import component, declare, project, write_tree

        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "AxisX", kind="axis", size=3),
                    declare("local", "CurveX", kind="curve", axis="AxisX", init=[1, 2, 3]),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            grid = grid_of(revision.dictionary, built, "CurveX")
        finally:
            session.stop()
        assert [(a.position, a.name) for a in grid.axes] == [("axis", "AxisX")]
        assert grid.axes[0].breakpoints == ()

    def test_a_name_the_project_has_not_is_not_found(self, demo) -> None:
        from ddd.plans import PlanRefusalError

        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            grid_of(dictionary, built, "Nope")
        assert (refused.value.code, refused.value.message) == (
            "not-found",
            "the project declares no 'Nope'",
        )

    def test_a_shape_of_more_than_two_dimensions_is_refused(self, tmp_path) -> None:
        # `dimensions: [2, 3, 4]` is ordinary DDD: the loader takes it and the analysis says
        # nothing about it. A grid is rows of cells and nothing deeper, so drawing it would
        # drop a dimension silently - measured, before this refusal: rows of 2 x 3 for a
        # 2 x 3 x 4 object, a ValidationError out of the contract for a written nested init,
        # and three indices unpacked into two names in set_cell.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output", "Cube", kind="value_block", datatype="uint8", dimensions=[2, 3, 4]
                    ),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            assert revision.dictionary.by_name["Cube"].shape == (2, 3, 4)
            with pytest.raises(PlanRefusalError) as refused:
                grid_of(revision.dictionary, built, "Cube")
        finally:
            session.stop()
        assert (refused.value.code, refused.value.message) == (
            "invalid",
            "'Cube' has 3 dimensions, and a grid draws at most two",
        )

    def test_two_declarations_producing_one_name_leave_the_grid_read_only(self, tmp_path) -> None:
        # Measured: the analysis's own producer and `Index.producers[0]` need not be the same
        # declaration. With the project listing b first, `built.producers["Twin"]` is
        # [b, a] while `rows` and `owner` are A's - so answering b's file here would send an
        # edit into numbers the reader was never shown. There is no one file to write into, so
        # the grid is read-only, exactly as it is for a name nothing produces; the values and
        # the owner stay, because they are how a reader finds the second producer.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "b.ddd.json", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "Twin",
                        kind="value_block",
                        datatype="uint8",
                        dimensions=[3],
                        init=[1, 2, 3],
                    ),
                ),
                "b.ddd.json": component(
                    "B",
                    declare(
                        "output",
                        "Twin",
                        kind="value_block",
                        datatype="uint8",
                        dimensions=[3],
                        init=[7, 8, 9],
                    ),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            grid = grid_of(revision.dictionary, built, "Twin")
        finally:
            session.stop()
        assert [site.path.name for site in built.producers["Twin"]] == ["b.ddd.json", "a.ddd.json"]
        assert (grid.rows, grid.owner) == (((1, 2, 3),), "A")
        assert (grid.file, grid.pointer) == (None, None)

    def test_an_object_nothing_produces_has_no_file_or_pointer(self, tmp_path) -> None:
        # `file=sites[0]... if sites else None` used to be a ternary whose `else None` arm no
        # test reached - invisible to the gate the same way as everywhere else on this branch.
        # Ghost is declared as an input only, produced by nobody, and still resolves: reading
        # it is a grid that can be shown, and `file`/`pointer` say there is nothing to write.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("input", "Ghost", kind="value_block", dimensions=[2])
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        assert "Ghost" in revision.dictionary.by_name
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            grid = grid_of(revision.dictionary, built, "Ghost")
        finally:
            session.stop()
        assert (grid.file, grid.pointer) == (None, None)
        assert (grid.shape, grid.stated) == ((2,), "none")
        # Measured, and read by the page: the analysis names no owner for a name nothing
        # produces, which is what tells that read-only grid from the one a second producer
        # leaves - where `owner` is named and `file` is still None.
        assert grid.owner is None

    def test_only_the_three_axis_references_are_axes(self) -> None:
        assert AXIS_REFERENCES == ("axis", "x_axis", "y_axis")


class TestWhichGridsOpen:
    """What a component's table asks of every declaration it has a row for: whether the values page
    has a grid to draw of it, asked once for all of them."""

    def test_a_name_is_among_them_exactly_where_its_grid_is_drawn(self, tmp_path) -> None:
        """Each of the grid's refusals met, a name the project does not declare among them, and the
        values it answers without a cell - a text init's, which the values page draws as text, and
        a list for a declaration of no shape - and a grid drawn beside them."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("output", "Speed", unit="rpm"),
                    declare("output", "Label", init="OFF"),
                    declare("output", "Listed", init=[1, 2]),
                    declare("output", "Cube", kind="value_block", dimensions=[2, 3, 4]),
                    declare("output", "Deep", dimensions=[2], init=[[1], [2]]),
                    declare("output", "Ax", kind="axis", size=2, init=[[1], 2]),
                    declare("output", "OverAx", kind="curve", axis="Ax"),
                ),
            },
        )
        revision = first_revision(tmp_path, tmp_path / "p.ddd.json")
        assert revision.dictionary is not None and revision.index is not None
        names = ("Speed", "Label", "Listed", "Cube", "Deep", "Ax", "OverAx", "Nope")
        drawn: set[str] = set()
        for name in names:
            try:
                grid = grid_of(revision.dictionary, revision.index, name)
            except PlanRefusalError:
                continue
            if grid.stated != "text" and (grid.shape or grid.rows):
                drawn.add(name)
        assert grids_opening(revision.dictionary, names) == drawn == {"Speed"}
        assert grids_opening(revision.dictionary, ()) == frozenset()


class TestChangingOne:
    def test_a_curve_cell_is_one_operation_at_its_index(self, demo) -> None:
        dictionary, built = demo
        plan = set_cell(dictionary, built, "CurveA", "[2]", 750, {})
        (edit,) = plan.edits
        (operation,) = edit.operations
        assert operation.op == "set"
        assert operation.pointer.endswith(".definition.init[2]")
        assert operation.raw == "750"
        after = edit_text(edit.path.read_text(encoding="utf-8"), edit.operations)
        written = _definition_of(after, "CurveA")["init"]
        assert written == [1200, 900, 750, 750, 700, 650]

    @staticmethod
    def _producing(tmp_path: Path, **definition: object) -> tuple[Session, Index, Path]:
        """A project of one component stating ``Grid``, a ``value_block`` of ``uint8`` given
        ``definition``: its session, its index, and the file stating it."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("output", "Grid", kind="value_block", datatype="uint8", **definition),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        return session, built, tmp_path / "a.ddd.json"

    def test_an_element_is_named_with_its_brackets_or_not_at_all(self, tmp_path) -> None:
        # `1` was read as `[1]`: the plan's pointer was then `...definition.init1`, a key of its
        # own, which the model refuses ("Extra inputs are not permitted") once it is written.
        session, built, _ = self._producing(tmp_path, dimensions=[3], init=[1, 2, 3])
        try:
            revision = session.revision
            assert revision is not None and revision.dictionary is not None
            for at in ("1", "[1", "1]", "[1]x", "x[1]", "[1]]", "[]", "[1][1]"):
                with pytest.raises(PlanRefusalError) as refused:
                    set_cell(revision.dictionary, built, "Grid", at, 9, {})
                assert refused.value.message == f"'{at}' is not an element of this object", at
            plan = set_cell(revision.dictionary, built, "Grid", "[1]", 9, {})
        finally:
            session.stop()
        assert plan.edits[0].operations[0].pointer.endswith(".definition.init[1]")

    def test_a_cell_past_the_end_of_a_short_init_is_set_and_the_rest_filled_with_zeros(
        self, tmp_path
    ) -> None:
        # A short init is drawn as written because "setting a cell or pasting a table is how the
        # page repairs it"; the engine refused the cell as one that "is written nowhere".
        session, built, file = self._producing(tmp_path, dimensions=[4], init=[1, 2])
        try:
            revision = session.revision
            assert revision is not None and revision.dictionary is not None
            inside = set_cell(revision.dictionary, built, "Grid", "[1]", 9, {})
            past = set_cell(revision.dictionary, built, "Grid", "[3]", 7, {})
        finally:
            session.stop()
        # A cell the init holds is still one line changed.
        assert inside.edits[0].operations[0].pointer.endswith(".definition.init[1]")
        (edit,) = past.edits
        after = edit_text(file.read_text(encoding="utf-8"), edit.operations)
        assert _definition_of(after, "Grid")["init"] == [1, 2, 0, 7]

    def test_a_cell_of_a_short_map_is_set_whichever_row_or_column_is_missing(
        self, tmp_path
    ) -> None:
        session, built, file = self._producing(tmp_path, dimensions=[3, 2], init=[[1, 2], [3]])
        try:
            revision = session.revision
            assert revision is not None and revision.dictionary is not None
            held = set_cell(revision.dictionary, built, "Grid", "[1][0]", 9, {})
            column = set_cell(revision.dictionary, built, "Grid", "[1][1]", 8, {})
            row = set_cell(revision.dictionary, built, "Grid", "[2][1]", 7, {})
        finally:
            session.stop()
        assert held.edits[0].operations[0].pointer.endswith(".definition.init[1][0]")
        for plan, wanted in ((column, [[1, 2], [3, 8], [0, 0]]), (row, [[1, 2], [3, 0], [0, 7]])):
            (edit,) = plan.edits
            after = edit_text(file.read_text(encoding="utf-8"), edit.operations)
            assert _definition_of(after, "Grid")["init"] == wanted

    def test_a_map_cell_names_its_row_and_its_column(self, demo) -> None:
        dictionary, built = demo
        plan = set_cell(dictionary, built, "MapA", "[1][3]", 99, {})
        (edit,) = plan.edits
        assert edit.operations[0].pointer.endswith(".definition.init[1][3]")
        after = edit_text(edit.path.read_text(encoding="utf-8"), edit.operations)
        rows = _definition_of(after, "MapA")["init"]
        assert rows[1] == [18, 22, 26, 99, 30, 28]
        assert rows[0] == [20, 24, 28, 30, 32, 30]

    def test_a_scalar_init_is_written_out_whole_on_the_first_change(self, demo) -> None:
        # CurveB states `init: 200`, which stands for every element. Changing one means the
        # object gains an explicit array, and the preview has to show that rather than let a
        # reader discover it later.
        dictionary, built = demo
        plan = set_cell(dictionary, built, "CurveB", "[4]", 111, {})
        (operation,) = plan.edits[0].operations
        assert operation.pointer.endswith(".definition.init")
        assert json.loads(operation.raw or "") == [200, 200, 200, 200, 111, 200]

    def test_a_two_dimensional_cell_is_written_into_the_whole_array(self, tmp_path) -> None:
        # The whole-array branch's two dimensional arm needs an object that is both two
        # dimensional and not yet a written array - nothing in examples/demo is both: MapA is
        # two dimensional but its init is already an array, and CurveB's init is a scalar but
        # it is one dimensional. Plane, the same fixture
        # test_a_two_dimensional_object_with_no_init_is_a_grid_of_zeros already builds, is both.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output", "Plane", kind="value_block", datatype="uint8", dimensions=[2, 3]
                    ),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            plan = set_cell(revision.dictionary, built, "Plane", "[1][2]", 7, {})
        finally:
            session.stop()
        (operation,) = plan.edits[0].operations
        assert operation.pointer.endswith(".definition.init")
        assert json.loads(operation.raw or "") == [[0, 0, 0], [0, 0, 7]]

    def test_the_change_goes_to_the_producer_s_own_file(self, demo) -> None:
        # BlockA is produced by UserInterface, and that is where its values live, whichever
        # component's page the reader came from.
        dictionary, built = demo
        plan = set_cell(dictionary, built, "BlockA", "[0]", 5, {})
        assert plan.edits[0].path.name == "user_interface.ddd.json"

    @pytest.mark.parametrize(
        ("name", "at", "raw", "says"),
        [
            (
                "SoftwareLabel",
                "[0]",
                1,
                "'SoftwareLabel' is initialised with text, not with a grid",
            ),
            ("CurveA", "[9]", 1, "'[9]' is past the end of this object"),
            ("CurveA", "[1][2]", 1, "'[1][2]' is not an element of this object"),
            ("CurveA", "two", 1, "'two' is not an element of this object"),
            (
                "CurveA",
                "[2]",
                70000,
                "70000 does not fit into uint16 (0 .. 65535)",
            ),
            (
                "CurveA",
                "[2]",
                7.5,
                "7.5 is written as a fractional number, but 'CurveA' has the integer "
                "datatype uint16",
            ),
        ],
    )
    def test_what_is_refused_and_in_which_words(self, demo, name, at, raw, says) -> None:
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_cell(dictionary, built, name, at, raw, {})
        assert (refused.value.code, refused.value.message) == ("invalid", says)

    def test_a_name_the_project_has_not_is_not_found(self, demo) -> None:
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_cell(dictionary, built, "Nope", "[0]", 1, {})
        assert refused.value.code == "not-found"

    def test_a_value_outside_the_limits_is_stored_rather_than_refused(self, tmp_path) -> None:
        # The rule the global constraints name, and the one place this module is deliberately
        # more permissive than a reader might expect: the analysis weighs an init against the
        # object's limits only to warn (`init-outside-limits`), the storage holding the value,
        # so a grid stricter than `ddd check` would leave cells a person wrote by hand that it
        # could not edit. Its own project, because every shaped object of examples/demo has
        # limits as wide as its datatype.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "Narrow",
                        kind="value_block",
                        datatype="uint8",
                        dimensions=[2],
                        limits={"min": 0, "max": 10},
                        init=[1, 2],
                    ),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            grid = grid_of(revision.dictionary, built, "Narrow")
            # Far outside the declared range, and stored all the same.
            plan = set_cell(revision.dictionary, built, "Narrow", "[0]", 200, {})
            # Outside the datatype, and refused.
            with pytest.raises(PlanRefusalError) as refused:
                set_cell(revision.dictionary, built, "Narrow", "[0]", 300, {})
        finally:
            session.stop()
        assert (grid.minimum, grid.maximum) == (0, 10)
        assert plan.edits[0].operations[0].raw == "200"
        assert refused.value.message == "300 does not fit into uint8 (0 .. 255)"

    def test_a_value_nothing_produces_cannot_be_set(self, tmp_path) -> None:
        # A name only read, so the dictionary has no producer to write into.
        from conftest import component, declare, project, write_tree

        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("input", "Orphan", kind="value_block", dimensions=[2])
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            with pytest.raises(PlanRefusalError) as refused:
                set_cell(revision.dictionary, built, "Orphan", "[0]", 1, {})
        finally:
            session.stop()
        assert refused.value.message == "nothing produces 'Orphan', so it has no values to set"

    def test_a_value_two_declarations_produce_cannot_be_set_either(self, tmp_path) -> None:
        # The other half of the read-only grid above, and the reason its sentence cannot be
        # the one beside it: two things do produce 'Twin', so "nothing produces" would be
        # false. What is true is that neither of them is *the* file to write into.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "b.ddd.json", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "Twin",
                        kind="value_block",
                        datatype="uint8",
                        dimensions=[3],
                        init=[1, 2, 3],
                    ),
                ),
                "b.ddd.json": component(
                    "B",
                    declare(
                        "output",
                        "Twin",
                        kind="value_block",
                        datatype="uint8",
                        dimensions=[3],
                        init=[7, 8, 9],
                    ),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            with pytest.raises(PlanRefusalError) as refused:
                set_cell(revision.dictionary, built, "Twin", "[0]", 5, {})
        finally:
            session.stop()
        assert (refused.value.code, refused.value.message) == (
            "invalid",
            "'Twin' is produced in more than one place, so there is no one file to set it in",
        )

    def test_a_cell_of_a_three_dimensional_object_is_refused_before_it_is_unpacked(
        self, tmp_path
    ) -> None:
        # `at=[1][2][3]` used to reach `row, column = found` and raise ValueError - a 500 out
        # of the endpoint. grid_of refuses the shape first, so the refusal is the one the page
        # renders and it says the same thing the grid itself says.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output", "Cube", kind="value_block", datatype="uint8", dimensions=[2, 3, 4]
                    ),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            with pytest.raises(PlanRefusalError) as refused:
                set_cell(revision.dictionary, built, "Cube", "[1][2][3]", 7, {})
        finally:
            session.stop()
        assert refused.value.message == "'Cube' has 3 dimensions, and a grid draws at most two"

    def test_an_object_with_no_cell_has_none_to_change(self, tmp_path) -> None:
        # A list written for an object of no shape, and text written for one, have no cell for a
        # value to sit in; set_cell refuses either outright, in the words it always has,
        # checked before `at` is ever weighed against the empty shape.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("output", "Odd", init=[1, 2]),
                    declare("output", "Label", init="OFF"),
                ),
            },
        )
        revision = first_revision(tmp_path, tmp_path / "p.ddd.json")
        assert revision.dictionary is not None and revision.index is not None
        for name in ("Odd", "Label"):
            with pytest.raises(PlanRefusalError) as refused:
                set_cell(revision.dictionary, revision.index, name, "", 1, {})
            assert (refused.value.code, refused.value.message) == (
                "invalid",
                f"'{name}' has no cell for a value to sit in",
            )

    def test_a_boolean_cell_takes_0_or_1_and_nothing_else(self, tmp_path) -> None:
        # analysis._check_init's own boolean arm, mirrored: a bool or a literal 0/1 passes,
        # anything else is refused in the same words - a datatype none of this module's other
        # tests reach.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "FlagsA",
                        kind="value_block",
                        datatype="boolean",
                        dimensions=[2],
                        init=[False, True],
                    ),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            plan = set_cell(revision.dictionary, built, "FlagsA", "[0]", 1, {})
            with pytest.raises(PlanRefusalError) as refused:
                set_cell(revision.dictionary, built, "FlagsA", "[0]", 2, {})
        finally:
            session.stop()
        assert isinstance(plan, Plan)
        assert plan.edits[0].operations[0].raw == "true"
        assert refused.value.message == "2 is not a valid bool"

    def test_a_number_with_a_fraction_is_refused_a_boolean_as_the_check_refuses_it(
        self, demo
    ) -> None:
        """``1.0`` on a ``boolean`` is ``init-invalid``, and the plan asks the check's own rule; the
        page itself sends a boolean's count as 1 or 0."""
        dictionary, built = demo
        for raw in (1.0, 0.0):
            with pytest.raises(PlanRefusalError) as refused:
                set_cell(dictionary, built, "FlagA", "", raw, {})
            assert refused.value.message == f"{raw!r} is not a valid bool"

    def test_a_truth_value_is_refused_a_number_as_the_check_refuses_it(self, demo) -> None:
        """The routes read ``?raw=`` as a number, which ``true`` is not; a caller of the plan in
        python is held to the rule ``ddd check`` reads the file back by."""
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_cell(dictionary, built, "CurveA", "[2]", True, {})
        assert refused.value.message == (
            "true is written as a truth value, but 'CurveA' has the numeric datatype uint16"
        )

    def test_a_value_is_refused_the_way_the_rule_names_and_only_then(
        self, demo, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """2:M5: which way a value is wrong for its storage is ``init_problem``'s, the rule the
        init check asks too; the grid's words for each way are its own, and nothing else is
        refused but the page's own 2^53."""
        dictionary, built = demo
        asked: list[tuple[object, Datatype]] = []

        def rule(value: float | int | bool, datatype: Datatype) -> InitProblem | None:
            asked.append((value, datatype))
            return InitProblem.OUT_OF_RANGE if value == 750 else None

        monkeypatch.setattr(object_values_module, "init_problem", rule)
        with pytest.raises(PlanRefusalError) as refused:
            set_cell(dictionary, built, "CurveA", "[2]", 750, {})
        assert refused.value.message == "750 does not fit into uint16 (0 .. 65535)"
        plan = set_cell(dictionary, built, "CurveA", "[2]", 70000, {})
        assert plan.edits[0].operations[0].raw == "70000"
        assert asked[:2] == [(750, Datatype.UINT16), (70000, Datatype.UINT16)]

    def test_a_float_past_its_precision_rounds_to_zero_and_is_refused(self, tmp_path) -> None:
        # Inside float32's magnitude and past its precision: the storage would hold zero, not
        # the value written, and analysis._check_init refuses it in the same words.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "Tiny",
                        kind="value_block",
                        datatype="float32",
                        dimensions=[2],
                        init=[0.1, 0.2],
                    ),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            with pytest.raises(PlanRefusalError) as refused:
                set_cell(revision.dictionary, built, "Tiny", "[0]", 1e-50, {})
        finally:
            session.stop()
        assert refused.value.message == "1e-50 rounds to zero in float32"


class TestAScalarIsSetAsOneCell:
    """A scalar's value is the one cell of a grid of one: ``set_cell`` takes it at no element, as
    one ``set`` at the declaration's own ``init``."""

    def test_a_value_set_is_one_set_at_the_init(self, demo) -> None:
        dictionary, built = demo
        plan = set_cell(dictionary, built, "ParameterA", "", 4000, {})
        (edit,) = plan.edits
        assert edit.path.name == "controller.ddd.json"
        (operation,) = edit.operations
        assert (operation.op, operation.raw) == ("set", "4000")
        assert operation.pointer.endswith(".definition.init")
        text = edit.path.read_text(encoding="utf-8")
        after = edit_text(text, edit.operations)
        assert _definition_of(after, "ParameterA")["init"] == 4000
        # The rest of the declaration is as it was.
        before = _definition_of(text, "ParameterA")
        assert {k: v for k, v in _definition_of(after, "ParameterA").items() if k != "init"} == {
            k: v for k, v in before.items() if k != "init"
        }

    def test_a_scalar_stating_no_init_gains_one(self, demo) -> None:
        dictionary, built = demo
        plan = set_cell(dictionary, built, "ValueC", "", 21.5, {})
        (edit,) = plan.edits
        (operation,) = edit.operations
        assert operation.pointer.endswith(".definition.init")
        text = edit.path.read_text(encoding="utf-8")
        assert "init" not in _definition_of(text, "ValueC")
        after = edit_text(text, edit.operations)
        assert _definition_of(after, "ValueC")["init"] == 21.5

    def test_the_value_is_weighed_by_its_datatype(self, demo) -> None:
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_cell(dictionary, built, "ParameterA", "", 70000, {})
        assert refused.value.message == "70000 does not fit into uint16 (0 .. 65535)"

    def test_an_element_of_a_scalar_is_no_element(self, demo) -> None:
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_cell(dictionary, built, "ParameterA", "[0]", 1, {})
        assert refused.value.message == "'[0]' is not an element of this object"

    def test_a_scalar_is_no_table_to_paste_into_nor_cells_to_pick(self, demo) -> None:
        # One value needs no table and no list of elements: the plans of those keep refusing it
        # in the words they always have.
        dictionary, built = demo
        scalar = "ParameterA"
        with pytest.raises(PlanRefusalError) as by_table:
            set_values(dictionary, built, scalar, [[1]], {})
        with pytest.raises(PlanRefusalError) as by_cells:
            set_cells(dictionary, built, scalar, [("[0]", 1)], {})
        refused = "has no cell for a value to sit in"
        assert by_table.value.message == f"'{scalar}' {refused}"
        assert by_cells.value.message == by_table.value.message

    def test_a_scalar_nothing_produces_has_no_value_to_set(self, tmp_path) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("input", "Lonely")),
            },
        )
        revision = first_revision(tmp_path, tmp_path / "p.ddd.json")
        assert revision.dictionary is not None and revision.index is not None
        with pytest.raises(PlanRefusalError) as refused:
            set_cell(revision.dictionary, revision.index, "Lonely", "", 1, {})
        assert refused.value.message == "nothing produces 'Lonely', so it has no values to set"

    def test_a_scalar_produced_twice_has_no_one_file_to_set_it_in(self, tmp_path) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Twice", init=1)),
                "b.ddd.json": component("B", declare("output", "Twice", init=2)),
            },
        )
        revision = first_revision(tmp_path, tmp_path / "p.ddd.json")
        assert revision.dictionary is not None and revision.index is not None
        with pytest.raises(PlanRefusalError) as refused:
            set_cell(revision.dictionary, revision.index, "Twice", "", 3, {})
        assert refused.value.message == (
            "'Twice' is produced in more than one place, so there is no one file to set it in"
        )

    def test_a_read_only_grid_says_why_in_the_words_a_cell_and_a_table_are_refused_with(
        self, tmp_path
    ) -> None:
        """One sentence, said once: the grid's own field is what ``set_cell`` and ``set_values``
        refuse with, for each of the two causes, and is ``None`` where one declaration produces
        the grid."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("input", "Orphan", kind="value_block", dimensions=[2]),
                    declare("output", "Twin", kind="value_block", dimensions=[2], init=[1, 2]),
                    declare("output", "Solo", kind="value_block", dimensions=[2], init=[1, 2]),
                ),
                "b.ddd.json": component(
                    "B", declare("output", "Twin", kind="value_block", dimensions=[2], init=[3, 4])
                ),
            },
        )
        revision = first_revision(tmp_path, tmp_path / "p.ddd.json")
        assert revision.dictionary is not None and revision.index is not None
        dictionary, built = revision.dictionary, revision.index
        assert grid_of(dictionary, built, "Solo").read_only is None
        for name, says in (
            ("Orphan", "nothing produces 'Orphan', so it has no values to set"),
            (
                "Twin",
                "'Twin' is produced in more than one place, so there is no one file to set it in",
            ),
        ):
            grid = grid_of(dictionary, built, name)
            assert (grid.file, grid.read_only) == (None, says)
            with pytest.raises(PlanRefusalError) as cell:
                set_cell(dictionary, built, name, "[0]", 1, {})
            with pytest.raises(PlanRefusalError) as table:
                set_values(dictionary, built, name, [[1, 2]], {})
            assert cell.value.message == table.value.message == grid.read_only

    def test_a_scalar_whose_declaration_moved_is_refused_stale(self, tmp_path) -> None:
        one = declare("output", "One", init=1)
        other = declare("output", "Other", init=7)
        write_tree(
            tmp_path, {"p.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": component("A", one)}
        )
        revision = first_revision(tmp_path, tmp_path / "p.ddd.json")
        write_tree(tmp_path, {"a.ddd.json": component("A", other, one)})
        assert revision.dictionary is not None and revision.index is not None
        with pytest.raises(PlanRefusalError) as refused:
            set_cell(revision.dictionary, revision.index, "One", "", 5, {})
        assert refused.value.code == "stale"


class TestSetValues:
    def test_a_curve_is_written_whole_in_one_operation(self, demo) -> None:
        dictionary, built = demo
        plan = set_values(dictionary, built, "CurveA", [[1300, 950, 850, 800, 750, 700]], {})
        (operation,) = plan.edits[0].operations
        assert operation.pointer.endswith(".definition.init")
        assert json.loads(operation.raw or "") == [1300, 950, 850, 800, 750, 700]
        assert plan.edits[0].path.name == "controller.ddd.json"

    def test_a_map_is_written_as_rows(self, demo) -> None:
        # Nested, as MapA's own file holds it - a row to a line, which is why one `set` moves
        # four lines there and one here.
        dictionary, built = demo
        rows = [
            [1, 2, 3, 4, 5, 6],
            [7, 8, 9, 10, 11, 12],
            [13, 14, 15, 16, 17, 18],
            [19, 20, 21, 22, 23, 24],
        ]
        plan = set_values(dictionary, built, "MapA", rows, {})
        (operation,) = plan.edits[0].operations
        assert json.loads(operation.raw or "") == rows

    def test_a_block_of_the_wrong_shape_says_what_it_wanted(self, demo) -> None:
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_values(dictionary, built, "CurveA", [[1, 2, 3]], {})
        assert refused.value.code == "invalid"
        assert refused.value.message == "'CurveA' takes 1 row of 6 values, and this is 1 row of 3"

    def test_every_value_the_datatype_cannot_hold_is_named(self, demo) -> None:
        # sint8 is -128 … 127, so three of MapA's six are out of range, and a reader fixing a
        # pasted row wants the list rather than one round trip per number. Three offenders
        # failing the same way, so the same sentence is said three times - the shape that
        # repeats, and the price of the one below, where it would be false said once.
        dictionary, built = demo
        rows = [
            [200, 24, 300, 30, 32, 400],
            [18, 22, 26, 28, 30, 28],
            [12, 16, 20, 22, 24, 22],
            [6, 10, 14, 16, 18, 16],
        ]
        with pytest.raises(PlanRefusalError) as refused:
            set_values(dictionary, built, "MapA", rows, {})
        assert refused.value.message == (
            "3 elements of 'MapA' are refused: "
            "element 1, 1 because 200 does not fit into sint8 (-128 .. 127); "
            "element 1, 3 because 300 does not fit into sint8 (-128 .. 127); "
            "element 1, 6 because 400 does not fit into sint8 (-128 .. 127)"
        )

    def test_each_offender_is_given_its_own_reason_not_the_first_s(self, demo) -> None:
        # A physical column pasted into a grid left in raw: 200 is out of sint8's range and 1.5
        # is in it and fractional, two different checks in one block. Lending the first's reason
        # to both named 1.5 and then said something false about it - the reader fixes the one
        # number that is not wrong, pastes again, and meets the other refusal.
        dictionary, built = demo
        rows = [
            [200, 1.5, 1, 1, 1, 1],
            [18, 22, 26, 28, 30, 28],
            [12, 16, 20, 22, 24, 22],
            [6, 10, 14, 16, 18, 16],
        ]
        with pytest.raises(PlanRefusalError) as refused:
            set_values(dictionary, built, "MapA", rows, {})
        assert refused.value.message == (
            "2 elements of 'MapA' are refused: "
            "element 1, 1 because 200 does not fit into sint8 (-128 .. 127); "
            "element 1, 2 because 1.5 is written as a fractional number, but 'MapA' has the "
            "integer datatype sint8"
        )

    def test_a_name_the_project_has_not_is_not_found(self, demo) -> None:
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_values(dictionary, built, "Nope", [[1]], {})
        assert refused.value.code == "not-found"

    def test_an_object_no_single_declaration_produces_is_refused(self, tmp_path) -> None:
        # The read-only grid of part 8: two producers, so no one file holds these numbers.
        from conftest import component, declare, project, write_tree

        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "Twice",
                        kind="value_block",
                        datatype="uint8",
                        dimensions=[3],
                        init=[1, 2, 3],
                    ),
                ),
                "b.ddd.json": component(
                    "B",
                    declare(
                        "output",
                        "Twice",
                        kind="value_block",
                        datatype="uint8",
                        dimensions=[3],
                        init=[7, 8, 9],
                    ),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            with pytest.raises(PlanRefusalError) as refused:
                set_values(revision.dictionary, built, "Twice", [[1, 2, 3]], {})
            with pytest.raises(PlanRefusalError) as cell:
                set_cell(revision.dictionary, built, "Twice", "[0]", 1, {})
        finally:
            session.stop()
        # Word for word what set_cell refuses the same grid with, which is what
        # `read_only_note` says and what the page draws of `ValuesReply.read_only`:
        # one condition, one sentence, wherever a reader meets it.
        assert refused.value.message == (
            "'Twice' is produced in more than one place, so there is no one file to set it in"
        )
        assert cell.value.message == refused.value.message

    def test_text_is_no_grid_to_paste_into_either(self, demo) -> None:
        # set_cell's own text refusal, checked first here too - a table has nowhere to land on
        # an object whose producer writes text.
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_values(dictionary, built, "SoftwareLabel", [[1]], {})
        assert refused.value.message == "'SoftwareLabel' is initialised with text, not with a grid"

    def test_a_shapeless_object_has_no_table_to_paste_into(self, demo) -> None:
        # ValueA again, as TestChangingOne's own shapeless test pins for set_cell: no cell for
        # a value, so no table of them either.
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_values(dictionary, built, "ValueA", [[1]], {})
        assert refused.value.message == "'ValueA' has no cell for a value to sit in"

    def test_a_value_nothing_produces_cannot_take_a_pasted_table(self, tmp_path) -> None:
        # The other half of the read-only grid, beside the two-producer test above: no
        # declaration at all to write the table into.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("input", "Orphan", kind="value_block", dimensions=[2])
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            with pytest.raises(PlanRefusalError) as refused:
                set_values(revision.dictionary, built, "Orphan", [[1, 2]], {})
        finally:
            session.stop()
        assert refused.value.message == "nothing produces 'Orphan', so it has no values to set"

    def test_a_one_dimensional_offender_is_named_by_element_alone(self, demo) -> None:
        # _element_label's other arm: the map test above names a row and a column, and a
        # curve - one dimensional - is named by element alone, the word set_cell's own undo
        # strip already uses for it. One offender only, so this also pins _all_of_them's
        # singular verb - "is refused", not "are".
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_values(dictionary, built, "CurveA", [[1200, 900, 800, 750, 700, 70000]], {})
        assert refused.value.message == (
            "element 6 of 'CurveA' is refused: 70000 does not fit into uint16 (0 .. 65535)"
        )

    def test_more_than_five_offenders_says_how_many_more(self, demo) -> None:
        # Five named, then how many more - MapA's own six columns are exactly one past the five
        # _all_of_them shows by name. "and 1 more" is the sentence's only conjunction and sits
        # at its end, where nothing else is joining a list: the labels' own commas are inside
        # clauses the semicolons keep apart.
        dictionary, built = demo
        rows = [
            [200, 200, 200, 200, 200, 200],
            [18, 22, 26, 28, 30, 28],
            [12, 16, 20, 22, 24, 22],
            [6, 10, 14, 16, 18, 16],
        ]
        with pytest.raises(PlanRefusalError) as refused:
            set_values(dictionary, built, "MapA", rows, {})
        says = "200 does not fit into sint8 (-128 .. 127)"
        assert refused.value.message == (
            f"6 elements of 'MapA' are refused: element 1, 1 because {says}; "
            f"element 1, 2 because {says}; element 1, 3 because {says}; "
            f"element 1, 4 because {says}; element 1, 5 because {says}; and 1 more"
        )

    def test_every_refusal_kind_is_quoted_whole_not_reshaped(self, tmp_path) -> None:
        # _all_of_them used to reshape _acceptable's own message by stripping "does not " -
        # which only ever matched the "does not fit into ..." phrasing. Every other refusal
        # either broke ("do not is written as a fractional number...") or, for rounds_to_zero,
        # inverted its own meaning ("do not rounds to zero" says the opposite of why float32
        # refused it). Quoting the message whole reads for all of them; examples/demo has
        # neither an integer object fed a fraction nor a boolean one, so both are built here,
        # the same way the zero-producer test above builds its own project.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "Ints",
                        kind="value_block",
                        datatype="uint8",
                        dimensions=[2],
                        init=[1, 2],
                    ),
                    declare(
                        "output",
                        "Flags",
                        kind="value_block",
                        datatype="boolean",
                        dimensions=[1],
                        init=[False],
                    ),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            with pytest.raises(PlanRefusalError) as fractional:
                set_values(revision.dictionary, built, "Ints", [[1.5, 2.5]], {})
            with pytest.raises(PlanRefusalError) as boolean:
                set_values(revision.dictionary, built, "Flags", [[2]], {})
        finally:
            session.stop()
        assert fractional.value.message == (
            "2 elements of 'Ints' are refused: element 1 because 1.5 is written as a fractional "
            "number, but 'Ints' has the integer datatype uint8; element 2 because 2.5 is "
            "written as a fractional number, but 'Ints' has the integer datatype uint8"
        )
        assert boolean.value.message == "element 1 of 'Flags' is refused: 2 is not a valid bool"

    def test_a_shape_mismatch_of_more_than_one_row_reads_in_the_plural(self, demo) -> None:
        # _table's own 's' arm: every shape-mismatch test above names a one-row object
        # (CurveA), so "row" never had to become "rows" - a conditional expression, so the
        # coverage gate could not see the gap either.
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_values(dictionary, built, "MapA", [[1, 2, 3, 4, 5, 6], [7, 8, 9, 10, 11, 12]], {})
        assert refused.value.message == "'MapA' takes 4 rows of 6 values, and this is 2 rows of 6"

    def test_a_ragged_block_is_told_that_its_rows_differ(self, demo) -> None:
        # Measured against `wanted` alone this used to read "'MapA' takes 4 rows of 6 values,
        # and this is 4 rows of 6" - the same shape twice, since `given`'s width is the first
        # row's and the short row is further down. The page refuses a ragged block before it
        # ever asks, and `_folded` cannot answer one, so this is what the third caller the
        # docstring invites would be told.
        dictionary, built = demo
        rows = [[1, 2, 3, 4, 5, 6], [1, 2, 3], [1, 2, 3, 4, 5, 6], [1, 2, 3, 4, 5, 6]]
        with pytest.raises(PlanRefusalError) as refused:
            set_values(dictionary, built, "MapA", rows, {})
        assert refused.value.message == (
            "'MapA' takes 4 rows of 6 values, and this block's rows are not all the same length"
        )

    def test_no_rows_at_all_is_a_shape_mismatch_too(self, demo) -> None:
        # `given`'s own ternary: an empty `rows` is falsy, so `len(rows[0]) if rows else 0`
        # takes its other arm - untested until now, since the endpoint's own `_folded` never
        # answers an empty list of rows.
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_values(dictionary, built, "CurveA", [], {})
        assert refused.value.message == "'CurveA' takes 1 row of 6 values, and this is 0 rows of 0"

    def test_an_object_that_is_both_shapeless_and_text_is_told_one_thing(self, tmp_path) -> None:
        # A measurement whose init is a string and whose dimensions are absent is both, and the
        # two functions used to ask their two questions in opposite orders - so a reader reached
        # the same object by two paths and was told two different things about it. Nothing in
        # `examples/demo` is both, which is why the orders could differ unnoticed.
        from conftest import component, declare, project, write_tree

        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("output", "Label", kind="measurement", datatype="uint8", init="OFF"),
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.dictionary is not None
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        try:
            with pytest.raises(PlanRefusalError) as by_cell:
                set_cell(revision.dictionary, built, "Label", "[0]", 1, {})
            with pytest.raises(PlanRefusalError) as by_table:
                set_values(revision.dictionary, built, "Label", [[1]], {})
        finally:
            session.stop()
        assert by_cell.value.message == "'Label' has no cell for a value to sit in"
        assert by_table.value.message == by_cell.value.message


class TestSettingSeveral:
    """Several cells typed into the page's grid, planned as one change: a ``set`` at each one's own
    element, so that what nobody typed is written as it was."""

    @staticmethod
    def _producing(tmp_path: Path, datatype: str, **definition: object) -> tuple[Revision, Path]:
        """A project of one component stating ``Grid``, a ``value_block`` of ``datatype`` given
        ``definition``: its first revision, and the file stating it."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("output", "Grid", kind="value_block", datatype=datatype, **definition),
                ),
            },
        )
        return first_revision(tmp_path, tmp_path / "p.ddd.json"), tmp_path / "a.ddd.json"

    @staticmethod
    def _plan(revision: Revision, name: str, cells: list[tuple[str, float]]) -> Plan:
        assert revision.dictionary is not None and revision.index is not None
        return set_cells(revision.dictionary, revision.index, name, cells, {})

    @staticmethod
    def _changed(plan: Plan) -> list[tuple[str, str]]:
        """The lines the plan's one edit changes, each as it was and as it would be, stripped."""
        (edit,) = plan.edits
        text = edit.path.read_text(encoding="utf-8")
        before, after = text.splitlines(), edit_text(text, edit.operations).splitlines()
        assert len(after) == len(before)
        return [
            (old.strip(), new.strip()) for old, new in zip(before, after, strict=True) if old != new
        ]

    def test_two_cells_of_a_curve_are_two_sets_at_their_own_elements(self, demo) -> None:
        dictionary, built = demo
        plan = set_cells(dictionary, built, "CurveA", [("[0]", 1300), ("[2]", 750)], {})
        (edit,) = plan.edits
        assert [(o.op, o.pointer.rsplit(".", 1)[1], o.raw) for o in edit.operations] == [
            ("set", "init[0]", "1300"),
            ("set", "init[2]", "750"),
        ]
        # The init's line alone changes, and in it the two numbers given alone.
        assert self._changed(plan) == [
            ('"init": [1200, 900, 800, 750, 700, 650],', '"init": [1300, 900, 750, 750, 700, 650],')
        ]

    def test_two_cells_on_one_line_of_a_map_change_that_line_alone(self, demo) -> None:
        dictionary, built = demo
        plan = set_cells(dictionary, built, "MapA", [("[1][1]", 99), ("[1][3]", 77)], {})
        (edit,) = plan.edits
        assert [o.pointer.rsplit(".", 1)[1] for o in edit.operations] == [
            "init[1][1]",
            "init[1][3]",
        ]
        assert self._changed(plan) == [("[18, 22, 26, 28, 30, 28],", "[18, 99, 26, 77, 30, 28],")]

    def test_a_number_nobody_typed_keeps_its_spelling(self, tmp_path) -> None:
        # The table the page held came back as 3 for the file's 3.0, and a whole init written a
        # number to a line went back as one line. The cells typed are a float's, written as one.
        revision, _ = self._producing(tmp_path, "float64", dimensions=[3], init=[1.0, 2.5, 3.0])
        plan = self._plan(revision, "Grid", [("[0]", 9), ("[1]", 8)])
        assert self._changed(plan) == [("1.0,", "9.0,"), ("2.5,", "8.0,")]

    def test_a_value_nobody_typed_is_left_as_it_is_whatever_it_holds(self, tmp_path) -> None:
        # 9999 is no uint8, and the analysis says so of the init; it refused the whole table the
        # page sent, naming an element nobody had typed into.
        revision, file = self._producing(tmp_path, "uint8", dimensions=[3], init=[1, 2, 9999])
        plan = self._plan(revision, "Grid", [("[0]", 5), ("[1]", 6)])
        (edit,) = plan.edits
        after = edit_text(file.read_text(encoding="utf-8"), edit.operations)
        assert _definition_of(after, "Grid")["init"] == [5, 6, 9999]

    @pytest.mark.parametrize(
        ("cells", "says"),
        [
            (
                [("[0]", 1300), ("[9]", 5)],
                "element 10 of 'CurveA' is refused: '[9]' is past the end of this object",
            ),
            (
                [("[0]", 7.5)],
                "element 1 of 'CurveA' is refused: 7.5 is written as a fractional number, but "
                "'CurveA' has the integer datatype uint16",
            ),
            (
                [("[1]", 70000), ("[3]", 750), ("[9]", 5)],
                "2 elements of 'CurveA' are refused: element 2 because 70000 does not fit into "
                "uint16 (0 .. 65535); element 10 because '[9]' is past the end of this object",
            ),
        ],
    )
    def test_every_cell_past_the_shape_or_holding_what_the_datatype_cannot_is_named(
        self, demo, cells: list[tuple[str, float]], says: str
    ) -> None:
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_cells(dictionary, built, "CurveA", cells, {})
        assert (refused.value.code, refused.value.message) == ("invalid", says)

    def test_an_element_of_another_shape_is_no_element_whatever_else_is_refused(self, demo) -> None:
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_cells(dictionary, built, "CurveA", [("[0]", 70000), ("[1][2]", 5)], {})
        assert refused.value.message == "'[1][2]' is not an element of this object"

    def test_an_init_stated_once_or_not_at_all_is_written_whole_with_the_cells_given(
        self, demo, tmp_path
    ) -> None:
        dictionary, built = demo
        once = set_cells(dictionary, built, "CurveB", [("[1]", 111), ("[4]", 112)], {})
        (operation,) = once.edits[0].operations
        assert operation.pointer.endswith(".definition.init")
        assert json.loads(operation.raw or "") == [200, 111, 200, 200, 112, 200]
        revision, _ = self._producing(tmp_path, "uint8", dimensions=[2, 3])
        none = self._plan(revision, "Grid", [("[0][1]", 5), ("[1][2]", 7)])
        (operation,) = none.edits[0].operations
        assert json.loads(operation.raw or "") == [[0, 5, 0], [0, 0, 7]]

    def test_an_array_too_short_for_one_of_the_cells_is_written_whole(self, tmp_path) -> None:
        # [1] is held, [3] is past the array's end: the whole init, filled with the zeros the
        # startup code makes, as set_cell writes one cell past the end.
        revision, file = self._producing(tmp_path, "uint8", dimensions=[4], init=[1, 2])
        plan = self._plan(revision, "Grid", [("[1]", 9), ("[3]", 7)])
        (edit,) = plan.edits
        (operation,) = edit.operations
        assert operation.pointer.endswith(".definition.init")
        after = edit_text(file.read_text(encoding="utf-8"), edit.operations)
        assert _definition_of(after, "Grid")["init"] == [1, 9, 0, 7]

    def test_a_cell_given_twice_is_set_to_the_value_given_last(self, demo) -> None:
        dictionary, built = demo
        plan = set_cells(dictionary, built, "CurveA", [("[2]", 750), ("[2]", 760)], {})
        (edit,) = plan.edits
        after = edit_text(edit.path.read_text(encoding="utf-8"), edit.operations)
        assert _definition_of(after, "CurveA")["init"] == [1200, 900, 760, 750, 700, 650]

    @pytest.mark.parametrize(
        ("name", "cells", "code", "says"),
        [
            ("Nope", [("[0]", 70000)], "not-found", "the project declares no 'Nope'"),
            ("ValueA", [("[0]", 70000)], "invalid", "'ValueA' has no cell for a value to sit in"),
            (
                "SoftwareLabel",
                [("[99]", 70000)],
                "invalid",
                "'SoftwareLabel' is initialised with text, not with a grid",
            ),
        ],
    )
    def test_what_has_no_cells_is_refused_before_any_cell_is_weighed(
        self, demo, name: str, cells: list[tuple[str, float]], code: str, says: str
    ) -> None:
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_cells(dictionary, built, name, cells, {})
        assert (refused.value.code, refused.value.message) == (code, says)

    def test_a_value_nothing_produces_or_two_declarations_produce_is_refused_first(
        self, tmp_path
    ) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "b.ddd.json", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("input", "Orphan", kind="value_block", dimensions=[2]),
                    declare("output", "Twin", kind="value_block", dimensions=[3], init=[1, 2, 3]),
                ),
                "b.ddd.json": component(
                    "B",
                    declare("output", "Twin", kind="value_block", dimensions=[3], init=[7, 8, 9]),
                ),
            },
        )
        revision = first_revision(tmp_path, tmp_path / "p.ddd.json")
        for name, says in (
            ("Orphan", "nothing produces 'Orphan', so it has no values to set"),
            (
                "Twin",
                "'Twin' is produced in more than one place, so there is no one file to set it in",
            ),
        ):
            with pytest.raises(PlanRefusalError) as refused:
                self._plan(revision, name, [("[0]", 300), ("[9]", 5)])
            assert (refused.value.code, refused.value.message) == ("invalid", says)


class TestAnAxisKeepsItsPointsRising:
    """1:M4: a cell set, the cells typed together or a table pasted that would leave the points of
    an axis not rising, where they rose before it, are refused, in the sentence ``init-invalid``
    reports such points in; an axis whose points do not rise is mended a cell at a time, whatever
    each cell leaves. AxisB of examples/demo is a ``uint8`` axis of four points, 0, 60, 140 and
    200."""

    FALLS = "the points of axis 'AxisB' do not rise strictly: [1] is 60 and [2] is 50"

    @staticmethod
    def _revision(tmp_path: Path, init: object = None, datatype: str = "uint8") -> Revision:
        """A project of one component stating ``Ax``, an axis of four points of ``datatype``
        initialised with ``init``, or stating none: its first revision."""
        stated = {} if init is None else {"init": init}
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Ax", datatype, kind="axis", size=4, **stated)
                ),
            },
        )
        return first_revision(tmp_path, tmp_path / "p.ddd.json")

    @staticmethod
    def _set(revision: Revision, at: str, raw: float) -> Plan:
        assert revision.dictionary is not None and revision.index is not None
        return set_cell(revision.dictionary, revision.index, "Ax", at, raw, {})

    @staticmethod
    def _init(plan: Plan) -> list[object]:
        """The ``init`` the plan's one edit leaves its file stating."""
        (edit,) = plan.edits
        text = edit_text(edit.path.read_text(encoding="utf-8"), edit.operations)
        init = _definition_of(text, "Ax")["init"]
        assert isinstance(init, list)
        return init

    def test_a_cell_that_would_leave_the_points_falling_is_refused(self, demo) -> None:
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_cell(dictionary, built, "AxisB", "[2]", 50, {})
        assert (refused.value.code, refused.value.message) == ("invalid", self.FALLS)

    def test_a_cell_that_would_leave_two_points_standing_still_is_refused(self, demo) -> None:
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_cell(dictionary, built, "AxisB", "[2]", 60, {})
        assert refused.value.message == (
            "the points of axis 'AxisB' do not rise strictly: [1] is 60 and [2] is 60"
        )

    def test_a_cell_that_keeps_them_rising_is_planned(self, demo) -> None:
        dictionary, built = demo
        plan = set_cell(dictionary, built, "AxisB", "[2]", 100, {})
        assert [operation.raw for operation in plan.edits[0].operations] == ["100"]

    def test_the_cells_typed_together_are_weighed_together(self, demo) -> None:
        """Each would leave the points falling alone; set together, they rise."""
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_cells(dictionary, built, "AxisB", [("[1]", 150)], {})
        assert refused.value.message == (
            "the points of axis 'AxisB' do not rise strictly: [1] is 150 and [2] is 140"
        )
        plan = set_cells(dictionary, built, "AxisB", [("[1]", 150), ("[2]", 170)], {})
        assert [operation.raw for operation in plan.edits[0].operations] == ["150", "170"]

    def test_a_table_pasted_is_weighed_whole(self, demo) -> None:
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_values(dictionary, built, "AxisB", [[0, 60, 50, 200]], {})
        assert (refused.value.code, refused.value.message) == ("invalid", self.FALLS)
        plan = set_values(dictionary, built, "AxisB", [[0, 10, 20, 30]], {})
        assert [operation.raw for operation in plan.edits[0].operations] == ["[0, 10, 20, 30]"]

    def test_a_value_the_datatype_cannot_hold_is_refused_for_that_first(self, demo) -> None:
        dictionary, built = demo
        with pytest.raises(PlanRefusalError) as refused:
            set_cell(dictionary, built, "AxisB", "[2]", 300, {})
        assert refused.value.message == "300 does not fit into uint8 (0 .. 255)"

    def test_the_points_are_weighed_before_the_declaration_is_looked_for(self, tmp_path) -> None:
        """The order the plans ask in: the values, then the declaration's place - here moved by
        a declaration put in above it since the analysis."""
        revision = self._revision(tmp_path, [0, 60, 140, 200])
        other = declare(
            "output", "Other", kind="value_block", datatype="uint8", dimensions=[3], init=[7, 8, 9]
        )
        axis = declare("output", "Ax", "uint8", kind="axis", size=4, init=[0, 60, 140, 200])
        write_tree(tmp_path, {"a.ddd.json": component("A", other, axis)})
        dictionary, built = revision.dictionary, revision.index
        assert dictionary is not None and built is not None
        falls = ("invalid", "the points of axis 'Ax' do not rise strictly: [1] is 60 and [2] is 50")
        with pytest.raises(PlanRefusalError) as by_cell:
            set_cell(dictionary, built, "Ax", "[2]", 50, {})
        with pytest.raises(PlanRefusalError) as by_cells:
            set_cells(dictionary, built, "Ax", [("[2]", 50)], {})
        with pytest.raises(PlanRefusalError) as by_table:
            set_values(dictionary, built, "Ax", [[0, 60, 50, 200]], {})
        for refused in (by_cell, by_cells, by_table):
            assert (refused.value.code, refused.value.message) == falls
        with pytest.raises(PlanRefusalError) as rising:
            set_cell(dictionary, built, "Ax", "[2]", 100, {})
        assert rising.value.code == "stale"

    @pytest.mark.parametrize(
        ("init", "at", "raw", "written"),
        [
            ([0, 60, 140, 200], "[2]", 50, [0, 60, 50, 200]),
            ([-30, -20, -10], "[3]", -15, [-30, -20, -10, -15]),
        ],
        ids=["a-cell-set-where-it-stands", "the-init-written-whole"],
    )
    def test_the_refusal_is_the_finding_the_check_files_of_the_points_refused(
        self, tmp_path, init: list[int], at: str, raw: int, written: list[int]
    ) -> None:
        """The points refused, written into the file by hand, are reported in that very
        sentence."""
        with pytest.raises(PlanRefusalError) as refused:
            self._set(self._revision(tmp_path, init, "sint16"), at, raw)
        checked = self._revision(tmp_path, written, "sint16")
        filed = [
            one.diagnostic.message
            for one in checked.findings
            if one.diagnostic.check == "init-invalid"
        ]
        assert filed == [refused.value.message]

    def test_a_cell_the_init_does_not_state_counts_as_the_zero_the_startup_code_makes(
        self, tmp_path
    ) -> None:
        """Three points of four, below zero and rising, rise with the zero the startup code makes
        of the fourth: one set where it stands is planned as the check weighs the three, and the
        fourth written below the third is refused."""
        revision = self._revision(tmp_path, [-30, -20, -10], "sint8")
        assert self._init(self._set(revision, "[2]", 5)) == [-30, -20, 5]
        assert self._init(self._set(revision, "[3]", -5)) == [-30, -20, -10, -5]
        with pytest.raises(PlanRefusalError) as refused:
            self._set(revision, "[3]", -15)
        assert refused.value.message == (
            "the points of axis 'Ax' do not rise strictly: [2] is -10 and [3] is -15"
        )

    @pytest.mark.parametrize(
        ("init", "at", "raw", "left"),
        [
            ([0, 140, 60, 200], "[3]", 100, [0, 140, 60, 100]),
            ([0, 140, 60, 200], "[2]", 150, [0, 140, 150, 200]),
            ([0, 60], "[3]", 10, [0, 60, 0, 10]),
            ([0, 60, 140, 300], "[1]", 150, [0, 150, 140, 300]),
            (5, "[0]", 10, [10, 5, 5, 5]),
            (None, "[3]", 10, [0, 0, 0, 10]),
        ],
        ids=[
            "falling-as-written",
            "falling-as-written-mended",
            "short-of-two-points",
            "a-point-its-storage-does-not-hold",
            "a-scalar-filling-them",
            "stating-no-init",
        ],
    )
    def test_an_axis_whose_points_do_not_rise_is_mended_a_cell_at_a_time(
        self, tmp_path, init: object, at: str, raw: int, left: list[int]
    ) -> None:
        """Every point it has weighed, a cell its init does not state as a zero: where they do
        not rise, or one is a value its storage does not hold, each cell is planned whatever it
        leaves."""
        assert self._init(self._set(self._revision(tmp_path, init), at, raw)) == left

    def test_only_an_axis_is_kept_rising(self, demo) -> None:
        """A value block's values go up and down as they please: BlockA's rise, 0, 12, 28 and on,
        and a third of 5 is planned whichever way it is set."""
        dictionary, built = demo
        by_cell = set_cell(dictionary, built, "BlockA", "[2]", 5, {})
        assert [operation.raw for operation in by_cell.edits[0].operations] == ["5"]
        by_cells = set_cells(dictionary, built, "BlockA", [("[2]", 5)], {})
        assert [operation.raw for operation in by_cells.edits[0].operations] == ["5"]
        table = [[0, 12, 5, 52, 84, 124, 180, 255]]
        by_table = set_values(dictionary, built, "BlockA", table, {})
        assert [operation.raw for operation in by_table.edits[0].operations] == [
            "[0, 12, 5, 52, 84, 124, 180, 255]"
        ]


class TestAProducerMovedSinceTheAnalysis:
    """A cell set, or a table pasted, after a declaration was put in above the one producing the
    object and before an analysis reads the file again: the place the index recorded holds the
    declaration that was put in, whose ``init`` it would be, so both are refused ``stale``."""

    TABLE = declare(
        "output", "Table", kind="value_block", datatype="uint8", dimensions=[3], init=[1, 2, 3]
    )
    OTHER = declare(
        "output", "Other", kind="value_block", datatype="uint8", dimensions=[3], init=[7, 8, 9]
    )
    REFUSED = (
        "stale",
        "a.ddd.json changed since the project was analysed, so the values of 'Table' cannot be "
        "set until the project is analysed again",
    )

    @pytest.fixture
    def moved(self, tmp_path: Path) -> Revision:
        """A revision of a project producing ``Table``, its file given ``Other`` above it since."""
        write_tree(
            tmp_path,
            {"p.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": component("A", self.TABLE)},
        )
        revision = first_revision(tmp_path, tmp_path / "p.ddd.json")
        write_tree(tmp_path, {"a.ddd.json": component("A", self.OTHER, self.TABLE)})
        return revision

    def test_a_cell_is_refused(self, moved: Revision) -> None:
        assert moved.dictionary is not None and moved.index is not None
        with pytest.raises(PlanRefusalError) as refused:
            set_cell(moved.dictionary, moved.index, "Table", "[1]", 5, {})
        assert (refused.value.code, refused.value.message) == self.REFUSED

    def test_a_table_is_refused(self, moved: Revision) -> None:
        assert moved.dictionary is not None and moved.index is not None
        with pytest.raises(PlanRefusalError) as refused:
            set_values(moved.dictionary, moved.index, "Table", [[4, 5, 6]], {})
        assert (refused.value.code, refused.value.message) == self.REFUSED

    def test_several_cells_are_refused(self, moved: Revision) -> None:
        assert moved.dictionary is not None and moved.index is not None
        with pytest.raises(PlanRefusalError) as refused:
            set_cells(moved.dictionary, moved.index, "Table", [("[0]", 4), ("[2]", 6)], {})
        assert (refused.value.code, refused.value.message) == self.REFUSED

    def test_a_cell_its_datatype_cannot_hold_is_named_before_the_declaration_is_looked_for(
        self, moved: Revision
    ) -> None:
        """The order :func:`set_cell` asks in: the cells, then the declaration's place."""
        assert moved.dictionary is not None and moved.index is not None
        with pytest.raises(PlanRefusalError) as refused:
            set_cells(moved.dictionary, moved.index, "Table", [("[0]", 4), ("[2]", 300)], {})
        assert (refused.value.code, refused.value.message) == (
            "invalid",
            "element 3 of 'Table' is refused: 300 does not fit into uint8 (0 .. 255)",
        )


class TestAFloatIsWrittenAsAFloat:
    """Task 1's n2: a float's value given as a whole number was written as one - 1e19 as
    ``10000000000000000000``, a whole number past 2^53, which the grid then marked as one it cannot
    show (:func:`~ddd.object_values._unshowable`), though a float holds 1e19 as it is."""

    @staticmethod
    def _revision(
        tmp_path: Path, datatype: str, kind: str = "value_block", **definition: object
    ) -> Revision:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Grid", kind=kind, datatype=datatype, **definition)
                ),
            },
        )
        return first_revision(tmp_path, tmp_path / "p.ddd.json")

    @staticmethod
    def _raws(plan: Plan) -> list[str]:
        (edit,) = plan.edits
        return [operation.raw or "" for operation in edit.operations]

    def test_one_cell(self, tmp_path) -> None:
        revision = self._revision(tmp_path, "float64", dimensions=[2], init=[0.5, 1.5])
        assert revision.dictionary is not None and revision.index is not None
        made = [
            set_cell(revision.dictionary, revision.index, "Grid", "[0]", raw, {})
            for raw in (10**19, 3, 2.5)
        ]
        assert [self._raws(plan) for plan in made] == [["1e+19"], ["3.0"], ["2.5"]]

    def test_several_cells(self, tmp_path) -> None:
        revision = self._revision(tmp_path, "float32", dimensions=[2], init=[0.5, 1.5])
        assert revision.dictionary is not None and revision.index is not None
        plan = set_cells(revision.dictionary, revision.index, "Grid", [("[0]", 3), ("[1]", 7)], {})
        assert self._raws(plan) == ["3.0", "7.0"]

    def test_several_cells_written_whole_into_a_short_array(self, tmp_path) -> None:
        revision = self._revision(tmp_path, "float64", dimensions=[3], init=[1.5])
        assert revision.dictionary is not None and revision.index is not None
        plan = set_cells(revision.dictionary, revision.index, "Grid", [("[2]", 4), ("[0]", 2)], {})
        assert self._raws(plan) == ["[2.0, 0.0, 4.0]"]

    def test_a_table(self, tmp_path) -> None:
        revision = self._revision(tmp_path, "float64", dimensions=[2], init=[0.5, 1.5])
        assert revision.dictionary is not None and revision.index is not None
        plan = set_values(revision.dictionary, revision.index, "Grid", [[1, 2.5]], {})
        assert self._raws(plan) == ["[1.0, 2.5]"]

    def test_the_zeros_a_whole_init_is_filled_out_with_are_a_floats_too(self, tmp_path) -> None:
        revision = self._revision(tmp_path, "float64", dimensions=[3], init=[1.5])
        assert revision.dictionary is not None and revision.index is not None
        plan = set_cell(revision.dictionary, revision.index, "Grid", "[2]", 4, {})
        assert self._raws(plan) == ["[1.5, 0.0, 4.0]"]

    def test_a_scalar(self, tmp_path) -> None:
        revision = self._revision(tmp_path, "float32", kind="parameter", init=1.5)
        assert revision.dictionary is not None and revision.index is not None
        plan = set_cell(revision.dictionary, revision.index, "Grid", "", 21, {})
        assert self._raws(plan) == ["21.0"]

    def test_any_other_datatypes_whole_number_stays_one(self, tmp_path) -> None:
        revision = self._revision(tmp_path, "uint8", dimensions=[2], init=[1, 2])
        assert revision.dictionary is not None and revision.index is not None
        plan = set_cell(revision.dictionary, revision.index, "Grid", "[0]", 3, {})
        assert self._raws(plan) == ["3"]


class TestABooleanIsWrittenAsABoolean:
    """A boolean's value is written as ``true`` or ``false``, as a float's is written as a float:
    the page sends the count, 0 or 1, and writing it as sent turned a file's ``false`` into ``0``
    and its ``true`` into ``1``, which ``ddd check`` takes but no file of booleans spells."""

    @staticmethod
    def _raws(plan: Plan) -> list[str]:
        (edit,) = plan.edits
        return [operation.raw or "" for operation in edit.operations]

    def test_a_scalar_keeps_its_spelling(self, demo) -> None:
        # The demo's FlagA states `"init": false`: set to 1 it reads `true`, and set back to 0 it
        # reads `false` again, where it was written `1` and then `0`.
        dictionary, built = demo
        made = [set_cell(dictionary, built, "FlagA", "", raw, {}) for raw in (1, 0)]
        assert [self._raws(plan) for plan in made] == [["true"], ["false"]]
        (edit,) = made[0].edits
        after = edit_text(edit.path.read_text(encoding="utf-8"), edit.operations)
        assert _definition_of(after, "FlagA")["init"] is True

    def test_cells_a_table_and_the_zeros_a_whole_init_is_filled_out_with(self, tmp_path) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "Flags",
                        kind="value_block",
                        datatype="boolean",
                        dimensions=[3],
                        init=[True],
                    ),
                ),
            },
        )
        revision = first_revision(tmp_path, tmp_path / "p.ddd.json")
        assert revision.dictionary is not None and revision.index is not None
        dictionary, built = revision.dictionary, revision.index
        assert self._raws(set_cell(dictionary, built, "Flags", "[0]", 0, {})) == ["false"]
        assert self._raws(set_cell(dictionary, built, "Flags", "[2]", 1, {})) == [
            "[true, false, true]"
        ]
        assert self._raws(set_cells(dictionary, built, "Flags", [("[0]", 0)], {})) == ["false"]
        assert self._raws(set_cells(dictionary, built, "Flags", [("[1]", 1)], {})) == [
            "[true, true, false]"
        ]
        assert self._raws(set_values(dictionary, built, "Flags", [[1, 0, 1]], {})) == [
            "[true, false, true]"
        ]


class TestLimitsRefusal:
    """What a range the page sends is refused for: a bound at or past 2^53 where a 64 bit integer is
    among the declarations' datatypes, however the bound is written (task 1's n4) - a float's
    spelling among them, which 1e21 sent from the page is, where only a whole number's was
    weighed."""

    SAID = (
        "{bound} is at or past {side}2^53, where the page cannot hold every whole number exactly, "
        "so no limit of a {datatype} is set to it here"
    )

    @pytest.mark.parametrize(
        ("raw", "datatype", "bound", "side"),
        [
            pytest.param('{ "min": 0, "max": 1e+21 }', "uint64", "1e+21", "", id="an-exponent"),
            pytest.param(
                '{ "min": -9007199254740992.0, "max": 0 }',
                "sint64",
                "-9007199254740992.0",
                "-",
                id="a-point",
            ),
            pytest.param(
                '{ "min": 0, "max": 9007199254740992 }',
                "uint64",
                "9007199254740992",
                "",
                id="digits",
            ),
        ],
    )
    def test_a_bound_at_or_past_2_53_is_refused_a_64_bit_integer_however_it_is_written(
        self, raw: str, datatype: str, bound: str, side: str
    ) -> None:
        assert limits_refusal(raw, [None, datatype]) == self.SAID.format(
            bound=bound, side=side, datatype=datatype
        )

    @pytest.mark.parametrize(
        ("raw", "datatypes"),
        [
            pytest.param('{ "min": 0, "max": 1.5e15 }', ["uint64"], id="short-of-it"),
            pytest.param('{ "min": 0, "max": 1e+21 }', ["float64"], id="a-float"),
            pytest.param('{ "min": 0, "max": 1e+21 }', ["uint32"], id="a-narrower-integer"),
            pytest.param('{ "min": false, "max": true }', ["uint64"], id="no-number-at-all"),
            pytest.param("[1e+21]", ["uint64"], id="no-range-at-all"),
        ],
    )
    def test_nothing_else_is(self, raw: str, datatypes: list[object]) -> None:
        assert limits_refusal(raw, datatypes) is None


def _definition_of(text: str, name: str) -> dict[str, object]:
    """One declaration's definition out of a component's json text."""
    interface = json.loads(text)["component"]["interface"]
    return next(e["definition"] for e in interface if e["definition"]["name"] == name)


class TestWhyAnObjectHasNoGrid:
    def test_a_name_left_out_with_no_finding_to_say_so_is_told_as_that(self, tmp_path) -> None:
        """Two curves each naming the other as its axis: with no finding filed anywhere, the
        references are followed once each and the answer is the plain one, not a loop."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("output", "One", kind="curve", datatype="uint8", axis="Two"),
                    declare("output", "Two", kind="curve", datatype="uint8", axis="One"),
                    declare("output", "Three", kind="curve", datatype="uint8", axis="Gone"),
                ),
            },
        )
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        for name in ("One", "Three"):
            assert no_grid_because(built, name, FindingsByFile(()), {}) == (
                f"'{name}' is left out of the project's objects, and no finding says why"
            )
