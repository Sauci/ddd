"""Which declarations of one variable a change of one key reaches, and which of them refuse it.

:func:`ddd.lsp.edits.settle` is the rule behind both the language server's "Apply this unit to N
other declarations" and the unit panel of ``ddd gui``, so each case here is a sentence about what
either of them may write.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from conftest import (
    FLOAT_BESIDE_ENUM,
    MODE_T,
    component,
    declare,
    project,
    scalar_type,
    struct_type,
    types,
    write_tree,
)
from ddd.analysis import analyze
from ddd.diagnostics import DiagnosticBag
from ddd.editing import edit_text
from ddd.loading import load_workspace
from ddd.lsp.edits import Settled, Settlement, Unsettled, settle
from ddd.lsp.navigation import Index, Site, index
from ddd.ranges import Document, read
from ddd.variables import operations_for

DEFINITION = "component.interface[0].definition"


def built(tmp_path: Path, **files: Any) -> Index:
    """The index of a project including every file given, as the language server builds it."""
    write_tree(tmp_path, {"p.ddd.json": project("P", *files), **files})
    workspace = load_workspace(tmp_path / "p.ddd.json", DiagnosticBag())
    assert workspace is not None
    return index(workspace)


def site_in(built_index: Index, file: str, name: str = "Speed") -> Site:
    """The site the index records for ``name`` in ``file``."""
    return next(site for site in built_index.declarations[name] if site.path.name == file)


def settled(built_index: Index, key: str, raw: str | None, name: str = "Speed") -> Settlement:
    cache: dict[Path, Document] = {}
    return settle(built_index, name, key, raw, cache)


def analysed(root: Path) -> list[str]:
    """The checks ``ddd check`` files of the project under ``root``, sorted."""
    bag = DiagnosticBag()
    workspace = load_workspace(root / "p.ddd.json", bag)
    assert workspace is not None
    analyze(workspace, bag)
    return sorted(diagnostic.check for diagnostic in bag)


class TestWhatChanges:
    def test_a_declaration_stating_another_value_is_given_this_one(self, tmp_path: Path) -> None:
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="1/min")),
                "c.ddd.json": component("C", declare("input", "Speed", unit="rpm")),
            },
        )
        assert settled(idx, "unit", '"rpm"') == Settlement(
            (Settled(site_in(idx, "b.ddd.json"), '"rpm"'),), ()
        )

    def test_a_declaration_stating_nothing_is_given_the_value(self, tmp_path: Path) -> None:
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed")),
            },
        )
        assert settled(idx, "unit", '"rpm"').changes == (
            Settled(site_in(idx, "b.ddd.json"), '"rpm"'),
        )

    def test_no_value_takes_the_key_out_where_it_is_stated(self, tmp_path: Path) -> None:
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed")),
            },
        )
        assert settled(idx, "unit", None) == Settlement(
            (Settled(site_in(idx, "a.ddd.json"), None),), ()
        )

    def test_when_every_declaration_agrees_nothing_changes(self, tmp_path: Path) -> None:
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="rpm")),
            },
        )
        assert settled(idx, "unit", '"rpm"') == Settlement((), ())

    def test_a_local_variable_is_given_the_value_where_it_is_kept(self, tmp_path: Path) -> None:
        """One component keeps it to itself, so its one declaration is the whole variable."""
        idx = built(
            tmp_path, **{"a.ddd.json": component("A", declare("local", "Speed", unit="rpm"))}
        )
        assert settled(idx, "unit", '"%"') == Settlement(
            (Settled(site_in(idx, "a.ddd.json"), '"%"'),), ()
        )

    def test_a_variable_no_one_produces_is_settled_among_its_readers(self, tmp_path: Path) -> None:
        """Settling asks nothing of a producer: without one, the readers are every declaration
        there is, and each that states another value is given this one."""
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("input", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="1/min")),
            },
        )
        assert settled(idx, "unit", '"rpm"') == Settlement(
            (Settled(site_in(idx, "b.ddd.json"), '"rpm"'),), ()
        )

    def test_a_name_nothing_declares_settles_nothing(self, tmp_path: Path) -> None:
        idx = built(
            tmp_path, **{"a.ddd.json": component("A", declare("output", "Speed", unit="rpm"))}
        )
        assert settled(idx, "unit", '"rpm"', name="Torque") == Settlement((), ())

    def test_a_reader_leaving_its_limits_to_the_producer_is_left_alone(
        self, tmp_path: Path
    ) -> None:
        """Limits are the one key silence agrees with: the checker counts a consumer that states
        none as deferring to its producer, so spreading a range into it settles nothing."""
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component(
                    "A", declare("output", "Speed", limits={"min": 0, "max": 10})
                ),
                "b.ddd.json": component("B", declare("input", "Speed")),
            },
        )
        raw = json.dumps({"min": 0, "max": 20})
        assert settled(idx, "limits", raw).changes == (Settled(site_in(idx, "a.ddd.json"), raw),)


class TestLimitsNobodyStates:
    """3:I2. A reader may leave its limits to whoever states them, which the checker counts as
    agreement - and where nobody states any, every declaration left them, so a range settled on the
    variable reached none of them and the panel said there was nothing to change. The producer
    states them then, every declaration of a producing scope, and the readers go on leaving them to
    it; with nobody producing the variable, nobody is the one to state them (decision 3.3)."""

    RANGE = json.dumps({"min": 0, "max": 100})

    def test_a_variable_of_one_declaration_takes_them(self, tmp_path: Path) -> None:
        idx = built(tmp_path, **{"a.ddd.json": component("A", declare("output", "Speed"))})
        assert settled(idx, "limits", self.RANGE) == Settlement(
            (Settled(site_in(idx, "a.ddd.json"), self.RANGE),), ()
        )

    def test_a_local_takes_them_where_it_is_kept(self, tmp_path: Path) -> None:
        idx = built(tmp_path, **{"a.ddd.json": component("A", declare("local", "Speed"))})
        assert settled(idx, "limits", self.RANGE).changes == (
            Settled(site_in(idx, "a.ddd.json"), self.RANGE),
        )

    def test_the_producer_takes_them_and_its_readers_go_on_leaving_them_to_it(
        self, tmp_path: Path
    ) -> None:
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed")),
                "c.ddd.json": component("C", declare("input", "Speed")),
            },
        )
        assert settled(idx, "limits", self.RANGE) == Settlement(
            (Settled(site_in(idx, "a.ddd.json"), self.RANGE),), ()
        )

    def test_two_producers_take_them_both(self, tmp_path: Path) -> None:
        """Two components writing one variable is a finding of its own, and neither is *the*
        producer: each states the range, so that whichever the project keeps has it."""
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed")),
                "c.ddd.json": component("C", declare("output", "Speed")),
            },
        )
        assert settled(idx, "limits", self.RANGE) == Settlement(
            (
                Settled(site_in(idx, "a.ddd.json"), self.RANGE),
                Settled(site_in(idx, "c.ddd.json"), self.RANGE),
            ),
            (),
        )

    def test_with_nobody_producing_the_variable_nobody_takes_them(self, tmp_path: Path) -> None:
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("input", "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed")),
            },
        )
        assert settled(idx, "limits", self.RANGE) == Settlement(
            (),
            (
                Unsettled(site_in(idx, "a.ddd.json"), "unproduced"),
                Unsettled(site_in(idx, "b.ddd.json"), "unproduced"),
            ),
        )

    def test_a_producer_whose_type_fixes_them_refuses_them_as_before(self, tmp_path: Path) -> None:
        idx = built(
            tmp_path,
            **{
                "types.ddd.json": types(scalar_type("Speed_t")),
                "a.ddd.json": component("A", declare("output", "Speed", typename="Speed_t")),
                "b.ddd.json": component("B", declare("input", "Speed")),
            },
        )
        assert settled(idx, "limits", self.RANGE) == Settlement(
            (), (Unsettled(site_in(idx, "a.ddd.json"), "type", "Speed_t"),)
        )

    def test_a_reader_whose_type_states_none_goes_on_leaving_them(self, tmp_path: Path) -> None:
        """A reader naming a scalar type that states no limits leaves them, as the checks read
        it - the analysis folds the type's ``limits``, none, into the reader - and was asked all
        the same, answering that its type fixes them: the settlement was refused whole. Only the
        producer is asked, and once its range is written ``ddd check`` files nothing new."""
        idx = built(
            tmp_path,
            **{
                "types.ddd.json": types(scalar_type("Speed_t", "uint8")),
                "a.ddd.json": component("A", declare("output", "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed", typename="Speed_t")),
            },
        )
        before = analysed(tmp_path)
        settlement = settled(idx, "limits", self.RANGE)
        assert settlement == Settlement((Settled(site_in(idx, "a.ddd.json"), self.RANGE),), ())
        for path, operations in operations_for(settlement, "limits"):
            text = edit_text(path.read_text(encoding="utf-8"), operations)
            path.write_text(text, encoding="utf-8", newline="")
        assert '"limits"' in (tmp_path / "a.ddd.json").read_text(encoding="utf-8")
        assert analysed(tmp_path) == before

    def test_a_reader_whose_type_states_them_states_them(self, tmp_path: Path) -> None:
        """Read as the checks read it, through the type: the variable's limits are the type's, so
        settling them on what the type states changes nothing, and the producer is not given a
        range of its own."""
        idx = built(
            tmp_path,
            **{
                "types.ddd.json": types(scalar_type("Speed_t", limits={"min": 0, "max": 100})),
                "a.ddd.json": component("A", declare("output", "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed", typename="Speed_t")),
            },
        )
        raw = read(tmp_path / "types.ddd.json", {}).raw_at("types[0].limits")
        assert raw is not None
        assert settled(idx, "limits", raw) == Settlement((), ())

    def test_a_declaration_whose_file_moved_is_not_known_to_state_none(
        self, tmp_path: Path
    ) -> None:
        """A declaration its file no longer holds where the index found it may state them now: the
        producer is not given a range on the strength of a silence nobody read, and the moved one
        is refused as unreachable, as for any key."""
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed")),
            },
        )
        write_tree(tmp_path, {"b.ddd.json": component("B", declare("input", "Torque"))})
        assert settled(idx, "limits", self.RANGE) == Settlement(
            (), (Unsettled(site_in(idx, "b.ddd.json"), "unreachable"),)
        )

    @pytest.mark.parametrize("scope", ["output", "input"], ids=["produced", "nobody-producing"])
    def test_taking_them_out_where_nobody_states_them_is_nothing_to_do(
        self, tmp_path: Path, scope: str
    ) -> None:
        """Nothing is there to take out, and nobody need state a silence: a variable nobody
        produces is not refused one."""
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare(scope, "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed")),
            },
        )
        assert settled(idx, "limits", None) == Settlement((), ())

    def test_a_key_no_reader_leaves_to_the_producer_is_given_to_every_reader(
        self, tmp_path: Path
    ) -> None:
        """Only a key a reader may leave to whoever states it waits for a producer: a unit nobody
        states is given to every declaration of a variable nobody produces, as ever."""
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("input", "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed")),
            },
        )
        assert settled(idx, "unit", '"rpm"') == Settlement(
            (
                Settled(site_in(idx, "a.ddd.json"), '"rpm"'),
                Settled(site_in(idx, "b.ddd.json"), '"rpm"'),
            ),
            (),
        )

    def test_a_variable_with_one_reader_and_no_producer_is_settled_for_what_a_reader_states(
        self, tmp_path: Path
    ) -> None:
        """The reader alone is every declaration there is: a unit nobody states is given to it,
        and its limits, which a reader leaves to the producer, are refused, no declaration being the
        one to state them."""
        idx = built(tmp_path, **{"a.ddd.json": component("A", declare("input", "Speed"))})
        assert settled(idx, "unit", '"rpm"') == Settlement(
            (Settled(site_in(idx, "a.ddd.json"), '"rpm"'),), ()
        )
        assert settled(idx, "limits", '{"min": 0, "max": 100}') == Settlement(
            (), (Unsettled(site_in(idx, "a.ddd.json"), "unproduced"),)
        )


class TestWhatRefuses:
    def test_a_declaration_whose_type_fixes_another_unit_refuses(self, tmp_path: Path) -> None:
        idx = built(
            tmp_path,
            **{
                "types.ddd.json": types(scalar_type("Speed_t", unit="rpm")),
                "a.ddd.json": component("A", declare("output", "Speed", typename="Speed_t")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="%")),
            },
        )
        assert settled(idx, "unit", '"%"') == Settlement(
            (), (Unsettled(site_in(idx, "a.ddd.json"), "type", "Speed_t"),)
        )

    def test_a_declaration_whose_type_fixes_the_same_unit_agrees(self, tmp_path: Path) -> None:
        idx = built(
            tmp_path,
            **{
                "types.ddd.json": types(scalar_type("Speed_t", unit="rpm")),
                "a.ddd.json": component("A", declare("output", "Speed", typename="Speed_t")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="%")),
            },
        )
        assert settled(idx, "unit", '"rpm"') == Settlement(
            (Settled(site_in(idx, "b.ddd.json"), '"rpm"'),), ()
        )

    def test_a_structure_has_no_unit_to_agree_with(self, tmp_path: Path) -> None:
        idx = built(
            tmp_path,
            **{
                "types.ddd.json": types(struct_type("Sample_t")),
                "a.ddd.json": component("A", declare("output", "Speed", typename="Sample_t")),
                "b.ddd.json": component("B", declare("input", "Speed", typename="Sample_t")),
            },
        )
        assert settled(idx, "unit", None) == Settlement((), ())
        assert [refused.reason for refused in settled(idx, "unit", '"%"').unsettled] == [
            "type",
            "type",
        ]

    def test_a_kind_without_the_key_refuses_it(self, tmp_path: Path) -> None:
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed")),
            },
        )
        # Only an axis has a size.
        assert [refused.reason for refused in settled(idx, "size", "4").unsettled] == [
            "kind",
            "kind",
        ]

    def test_a_key_the_kind_requires_is_not_taken_out(self, tmp_path: Path) -> None:
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed")),
            },
        )
        # Every definition states volatile: without it the file would not load.
        assert [refused.reason for refused in settled(idx, "volatile", None).unsettled] == [
            "kind",
            "kind",
        ]

    def test_a_declaration_its_file_no_longer_holds_is_unreachable(self, tmp_path: Path) -> None:
        idx = built(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="%")),
            },
        )
        write_tree(tmp_path, {"b.ddd.json": component("B", declare("input", "Torque"))})
        assert settled(idx, "unit", '"rpm"') == Settlement(
            (), (Unsettled(site_in(idx, "b.ddd.json"), "unreachable"),)
        )


class TestWhatTheModelsRefuse:
    """A declaration whose definition would not load with the value written cannot take it, as
    one whose type fixes the key cannot: the reader of an enumeration is not given a float."""

    def test_a_declaration_the_value_would_leave_unloadable_refuses_it(
        self, tmp_path: Path
    ) -> None:
        idx = built(tmp_path, **FLOAT_BESIDE_ENUM)
        assert settled(idx, "datatype", '"float32"', name="V") == Settlement(
            (),
            (
                Unsettled(
                    site_in(idx, "r.ddd.json", "V"),
                    "load",
                    problem="enum conversion 'Mode_t' requires an integer datatype, got 'float32'",
                ),
            ),
        )

    def test_the_declarations_that_load_are_still_settled(self, tmp_path: Path) -> None:
        """Of two readers one cannot take the writer's datatype: the other still changes, and the
        one that cannot is named, so that the page can refuse the whole as it refuses any partial
        settlement and the editor can offer the part."""
        files = {
            "w.ddd.json": component("W", declare("output", "V", "float32")),
            "r1.ddd.json": component("R1", declare("input", "V", "uint8", conversion=MODE_T)),
            "r2.ddd.json": component("R2", declare("input", "V", "uint16")),
        }
        idx = built(tmp_path, **files)
        decided = settled(idx, "datatype", '"float32"', name="V")
        assert [change.site.path.name for change in decided.changes] == ["r2.ddd.json"]
        assert [(refused.site.path.name, refused.reason) for refused in decided.unsettled] == [
            ("r1.ddd.json", "load")
        ]

    def test_the_panel_asks_without_withholding_and_writes_what_it_is_given(
        self, tmp_path: Path
    ) -> None:
        idx = built(tmp_path, **FLOAT_BESIDE_ENUM)
        decided = settle(idx, "V", "datatype", '"float32"', {}, withholding=False)
        assert decided == Settlement((Settled(site_in(idx, "r.ddd.json", "V"), '"float32"'),), ())


def test_a_declaration_spelling_the_value_differently_is_nothing_to_change(
    tmp_path: Path,
) -> None:
    # An edit writes a value in the target file's own layout, so the producer's four-line
    # conversion and a reader's one-line spelling of the same conversion are one value: a
    # settlement that asked for the change anyway would ask for it again after every apply.
    idx = built(
        tmp_path,
        **{
            "a.ddd.json": component(
                "A", declare("output", "Speed", conversion={"kind": "linear", "factor": 2})
            ),
            "b.ddd.json": component(
                "B", declare("input", "Speed", conversion={"factor": 2, "offset": 0})
            ),
        },
    )
    raw = read(tmp_path / "a.ddd.json", {}).raw_at(f"{DEFINITION}.conversion")
    assert raw is not None
    assert settle(idx, "Speed", "conversion", raw, {}).changes == ()


def test_two_limits_one_double_holds_are_two_values(tmp_path: Path) -> None:
    """3:M9. ``ddd check`` compares limits as the numbers they are and files the two maxima apart;
    read as the double nearest each, they were one, and settling on the producer's range said
    there was nothing to change in the reader stating the other."""
    idx = built(
        tmp_path,
        **{
            "a.ddd.json": component(
                "A", declare("output", "Speed", "uint64", limits={"min": 0, "max": 2**53 + 1})
            ),
            "b.ddd.json": component(
                "B", declare("input", "Speed", "uint64", limits={"min": 0, "max": 2**53})
            ),
        },
    )
    raw = read(tmp_path / "a.ddd.json", {}).raw_at(f"{DEFINITION}.limits")
    assert raw is not None
    assert settle(idx, "Speed", "limits", raw, {}) == Settlement(
        (Settled(site_in(idx, "b.ddd.json"), raw),), ()
    )


def test_a_declaration_meaning_something_else_still_changes(tmp_path: Path) -> None:
    idx = built(
        tmp_path,
        **{
            "a.ddd.json": component(
                "A", declare("output", "Speed", conversion={"kind": "linear", "factor": 2})
            ),
            "b.ddd.json": component(
                "B", declare("input", "Speed", conversion={"kind": "linear", "factor": 4})
            ),
        },
    )
    raw = read(tmp_path / "a.ddd.json", {}).raw_at(f"{DEFINITION}.conversion")
    assert raw is not None
    changed = settle(idx, "Speed", "conversion", raw, {}).changes
    assert [change.site.path.name for change in changed] == ["b.ddd.json"]
