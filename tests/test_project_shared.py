"""A project's constants, its memory sections and its rasters as the Shared files tab shows
them."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from conftest import built_of, component, declare, write_tree
from ddd.diagnostics import CHECKS, Diagnostic, Location, Severity
from ddd.findings_by_file import FindingsByFile
from ddd.pointers import CONDITION_SHAPE as _CONDITION_SHAPE
from ddd.pointers import DECLARATION_SHAPE as _DECLARATION_SHAPE
from ddd.pointers import DIMENSION_KEY as _DIMENSION_KEY
from ddd.pointers import MEMBER_SHAPE as _MEMBER_SHAPE
from ddd.pointers import PLACEMENT_KEY as _PLACEMENT_SHAPE
from ddd.pointers import PLACEMENT_KEY as _SECTION_KEY
from ddd.pointers import RASTER_DEFAULT as _RASTER_DEFAULT_SHAPE
from ddd.pointers import RASTER_DEFINITION as _RASTER_DEFINITION_SHAPE
from ddd.pointers import RASTER_KEY as _RASTER_KEY
from ddd.project_shared import (
    CONSTANTS,
    HELD,
    RASTERS,
    SECTIONS,
    _raster_uses,
    entry_findings,
    located_on,
    row_of,
    shared_rows,
    shown,
    string_of,
    text_of,
    uses_of,
)
from ddd.ranges import Document

# `p.ddd.json` is deliberately absent from every tree below: `conftest.built_of` writes it
# itself, from the other files it is handed, so a tree naming its own would fight the helper
# over the one file that matters least to the test reading it.
TWO_HOMES = {
    "c.ddd.json": {
        "constants": [
            {"name": "TREND_SAMPLES", "value": 16, "description": "slots of a trend buffer"}
        ]
    },
    "a.ddd.json": {
        "component": {
            "name": "A",
            "constants": [{"name": "CELLS", "value": 2.0}],
            "interface": [
                {
                    "scope": "output",
                    "definition": {
                        "kind": "measurement",
                        "name": "Trend",
                        "datatype": "uint16",
                        "unit": "rpm",
                        "conversion": {"kind": "identity"},
                        "volatile": False,
                        "dimensions": ["TREND_SAMPLES"],
                    },
                }
            ],
        }
    },
}

# The second of the three places a shape is written: a curve's shared axis states its length as
# `size` rather than as a `dimensions` entry. No file under examples/ happens to declare one
# whose size names a constant, so this is written by hand rather than copied - see the
# implementation report for the measurement that shows examples/vocabulary/pump.ddd.json holds
# neither this nor `_WITH_A_STRUCTURE` below.
_WITH_AN_AXIS = {
    "c.ddd.json": {
        "constants": [
            {"name": "TREND_SAMPLES", "value": 16, "description": "slots of a trend buffer"}
        ]
    },
    "a.ddd.json": {
        "component": {
            "name": "A",
            "interface": [
                {
                    "scope": "output",
                    "definition": {
                        "kind": "axis",
                        "name": "TrendAxis",
                        "datatype": "uint16",
                        "unit": "rpm",
                        "conversion": {"kind": "identity"},
                        "volatile": False,
                        "size": "TREND_SAMPLES",
                    },
                }
            ],
        }
    },
}

# The third place: a structure member's `dimensions`. A member carries no component of its own,
# so this structure is declared in a types file no component owns - the shape
# `test_a_structure_members_dimension_is_a_use_naming_its_structure` is written to see.
_WITH_A_STRUCTURE = {
    "c.ddd.json": {
        "constants": [
            {"name": "TREND_SAMPLES", "value": 16, "description": "slots of a trend buffer"}
        ]
    },
    "t.ddd.json": {
        "types": [
            {
                "type": "struct",
                "name": "Sample_t",
                "members": [
                    {
                        "name": "history",
                        "member": "value",
                        "datatype": "uint16",
                        "conversion": {"kind": "identity"},
                        "dimensions": ["TREND_SAMPLES"],
                    }
                ],
            }
        ]
    },
}

# Two components declaring the same variable name - one producing it, one reading it - each
# restating `dimensions`. `declarations_of` returns one `Declared` per component under the one
# name "Trend", and `_constant_uses` has to tell them apart by site rather than take whichever it
# finds first, or a use in "B" would be reported as one in "A".
_TWO_DECLARATIONS = {
    "c.ddd.json": {
        "constants": [
            {"name": "TREND_SAMPLES", "value": 16, "description": "slots of a trend buffer"}
        ]
    },
    "a.ddd.json": {
        "component": {
            "name": "A",
            "interface": [
                {
                    "scope": "output",
                    "definition": {
                        "kind": "measurement",
                        "name": "Trend",
                        "datatype": "uint16",
                        "unit": "rpm",
                        "conversion": {"kind": "identity"},
                        "volatile": False,
                        "dimensions": ["TREND_SAMPLES"],
                    },
                }
            ],
        }
    },
    "b.ddd.json": {
        "component": {
            "name": "B",
            "interface": [
                {
                    "scope": "input",
                    "definition": {
                        "kind": "measurement",
                        "name": "Trend",
                        "datatype": "uint16",
                        "unit": "rpm",
                        "conversion": {"kind": "identity"},
                        "volatile": False,
                        "dimensions": ["TREND_SAMPLES"],
                    },
                }
            ],
        }
    },
}


# The second vocabulary, spelled as `tests/test_lsp.py` spells its own `PLACED` - a sections file
# and one definition placing data in it - with the access and the name this module asserts on. Held
# here rather than imported from that module for the reason `conftest` gives for the fixtures it
# took out of it: reaching into a 5 000 line suite for a four line tree couples every reader of
# this file to it. `TWO_HOMES` is copied by hand into `tests/test_shared_plans.py` for the same
# reason.
PLACED = {
    "s.ddd.json": {"sections": [{"section": ".calib", "access": "read-only", "alignment": 4}]},
    "a.ddd.json": component("A", declare("output", "Gain", section=".calib")),
}

# Both vocabularies at once, which is the only tree that can say the table holds them in one
# order: a constant naming the size of the variable the section holds.
PLACED_AND_SIZED = {
    "s.ddd.json": {"sections": [{"section": ".calib", "access": "read-only", "alignment": 4}]},
    "c.ddd.json": {"constants": [{"name": "TREND_SAMPLES", "value": 16}]},
    "a.ddd.json": component(
        "A", declare("output", "Gain", section=".calib", dimensions=["TREND_SAMPLES"])
    ),
}

# The third vocabulary, copied by hand from `tests/test_lsp.py`'s own `TIMED` for the reason
# `PLACED` above gives: a rasters file declaring `10ms`, a component naming it as its own default,
# and a definition naming it too - the one tree that shows `_raster_uses`'s two shapes at once, in
# the order the index records them, the component's own first.
TIMED = {
    "r.ddd.json": {"rasters": [{"raster": "10ms", "event": 1, "cycle": "10ms"}]},
    "a.ddd.json": component("A", declare("output", "X", raster="10ms"), raster="10ms"),
}

# Two components each declaring a variable called `X`, each naming `10ms` on its own definition
# rather than as a component-wide default - the raster's own version of `_TWO_DECLARATIONS` above,
# needed for the identical reason: `declarations_of(built, "X", cache)` returns one `Declared` per
# component under the one name, and the first found would swallow the second unless `_raster_uses`
# matches each use back to its own site rather than taking whichever declaration comes first.
TWO_RASTER_DECLARATIONS = {
    "r.ddd.json": {"rasters": [{"raster": "10ms", "event": 1, "cycle": "10ms"}]},
    "a.ddd.json": component("A", declare("output", "X", raster="10ms")),
    "b.ddd.json": component("B", declare("input", "X", raster="10ms")),
}

# A raster with no `cycle` key at all, which the model permits and gives no derived default: the
# event is not cyclic - crank synchronous, on change, on demand - and `RasterDeclaration.cycle`
# says that is a real kind of raster rather than an omission. `cycle` is the first key of any
# vocabulary that may simply not be there, and this is the tree where it is absent outright;
# `NULL_CYCLE` below reaches the same arm of `_raster_states` by the other route, an explicit
# `null`, which is why both are here.
UNTIMED = {
    "r.ddd.json": {"rasters": [{"raster": "20ms", "event": 2}]},
    "a.ddd.json": component("A", declare("output", "X", raster="20ms")),
}

# The same raster writing its absent cycle out as `null`, which the model permits too: `cycle` is
# `str | None`. `cycle` is one of `RASTERS.strings`, so `string_of` answers `""` for a value that
# is not a string - the reason `_raster_states` can index rather than default.
NULL_CYCLE = {
    "r.ddd.json": {"rasters": [{"raster": "20ms", "event": 2, "cycle": None}]},
    "a.ddd.json": component("A", declare("output", "X", raster="20ms")),
}

# One entry of each of the three vocabularies, which is the only tree that can say the table holds
# all of them in one order - `PLACED_AND_SIZED` above says it for two. One definition names all
# three, so the project is a whole one rather than three files that never meet.
ONE_OF_EACH = {
    "c.ddd.json": {"constants": [{"name": "TREND_SAMPLES", "value": 16}]},
    "s.ddd.json": {"sections": [{"section": ".calib", "access": "read-only", "alignment": 4}]},
    "r.ddd.json": {"rasters": [{"raster": "10ms", "event": 1, "cycle": "10ms"}]},
    "a.ddd.json": component(
        "A",
        declare("output", "Gain", section=".calib", raster="10ms", dimensions=["TREND_SAMPLES"]),
    ),
}


# A constant only a condition spells: `UNUSED`, which no shape names and one condition spells,
# beside `CELLS`, which a shape names and a condition spells twice, which is one use - the shapes
# come first in the uses, then the conditions. The shipped templates define each constant as a macro
# in the types header, so `#if` reads the word as it.
_UNDER_CONDITIONS = {
    "c.ddd.json": {"constants": [{"name": "CELLS", "value": 4}, {"name": "UNUSED", "value": 3}]},
    "w.ddd.json": component(
        "W",
        declare("output", "Big", dimensions=["CELLS"], condition="defined(CELLS) && CELLS > 2"),
        declare("output", "V", condition="UNUSED > 3"),
    ),
}


def _at(path: Path, check: str, pointer: str) -> Diagnostic:
    """A finding of ``check`` filed at ``pointer`` of ``path``."""
    return Diagnostic(check, Severity.ERROR, "a finding", Location(path, pointer))


class Unwalked(FindingsByFile):
    """Findings a table may ask file by file and never walk whole."""

    def __iter__(self):
        raise AssertionError("every finding was walked, where a row asks only its places' files")


class TestTheRows:
    def test_every_constant_of_both_homes_is_a_row(self, tmp_path: Path) -> None:
        """A reader looking for CELLS does not know whether a constants file or a component's own
        list declares it, so one table holds both."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        rows = shared_rows(built, FindingsByFile(()), cache)
        assert [(row.kind, row.name, row.states) for row in rows] == [
            ("constant", "CELLS", "2.0"),
            ("constant", "TREND_SAMPLES", "16"),
        ]

    def test_a_fractional_value_keeps_the_spelling_its_author_wrote(self, tmp_path: Path) -> None:
        """`2.0` is a fractional constant and `2` a whole one - `ConstantValue` refuses a whole
        number in its fractional arm - so a row showing `2` would name a different constant, and
        an edit built from that row would retype it."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        assert row_of(CONSTANTS, built, "CELLS", FindingsByFile(()), cache).states == "2.0"

    def test_a_row_counts_the_shapes_that_name_it(self, tmp_path: Path) -> None:
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        assert {row.name: row.uses for row in shared_rows(built, FindingsByFile(()), cache)} == {
            "CELLS": 0,
            "TREND_SAMPLES": 1,
        }

    def test_a_row_counts_the_conditions_that_spell_it(self, tmp_path: Path) -> None:
        """A row counts the conditions that spell its constant: counted by its shapes alone, a
        constant only a condition spells would read as used by nothing, and its removal would go
        through, the condition then reading a name nothing defines, which compiles its object
        out."""
        built, _ = built_of(tmp_path, **_UNDER_CONDITIONS)
        cache: dict[Path, Document] = {}
        assert {row.name: row.uses for row in shared_rows(built, FindingsByFile(()), cache)} == {
            "CELLS": 2,
            "UNUSED": 1,
        }

    def test_a_row_does_not_count_the_constant_s_letter_alone(self, tmp_path: Path) -> None:
        """In a character constant, or in the name of a header, the letters are no name of the
        constant's: counted, they would keep a constant nothing uses from being removed."""
        built, _ = built_of(
            tmp_path,
            **{
                "c.ddd.json": {"constants": [{"name": "N", "value": 3}]},
                "w.ddd.json": component(
                    "W",
                    declare("output", "Table", condition="KIND == 'N'"),
                    declare("output", "Lamp", condition="__has_include(<N.h>)"),
                ),
            },
        )
        assert row_of(CONSTANTS, built, "N", FindingsByFile(()), {}).uses == 0
        assert uses_of(CONSTANTS, built, "N", {}) == ()

    def test_a_finding_filed_at_a_condition_is_not_the_constant_s(self, tmp_path: Path) -> None:
        """A condition is counted among a constant's uses, and not among the places its findings
        are filed: ``condition-mismatch`` sits at a condition and is about the declaration, which
        two components put under different conditions, whatever constant the condition spells."""
        built, _ = built_of(tmp_path, **_UNDER_CONDITIONS)
        w = tmp_path / "w.ddd.json"
        findings = FindingsByFile(
            [(w, _at(w, "condition-mismatch", "component.interface[1].condition"))]
        )
        assert row_of(CONSTANTS, built, "UNUSED", findings, {}).findings == 0

    def test_a_row_counts_a_finding_filed_at_a_shape_that_names_it(self, tmp_path: Path) -> None:
        """`dimension-value` is filed at the shape, never at the entry, and is about nothing but
        the constant's value: a table counting only the entry's own findings would show nothing
        for the one finding a reader of this tab came to act on."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        at_the_shape = Diagnostic(
            check="dimension-value",
            severity=Severity.ERROR,
            message="whose value is no array length",
            location=Location(
                tmp_path / "a.ddd.json", "component.interface[0].definition.dimensions[0]"
            ),
        )
        rows = {
            row.name: row.findings
            for row in shared_rows(
                built, FindingsByFile([(tmp_path / "a.ddd.json", at_the_shape)]), cache
            )
        }
        assert rows == {"CELLS": 0, "TREND_SAMPLES": 1}

    def test_a_row_counts_a_finding_filed_inside_its_own_entry(self, tmp_path: Path) -> None:
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        at_the_entry = Diagnostic(
            check="duplicate-constant",
            severity=Severity.ERROR,
            message="declared more than once",
            location=Location(tmp_path / "c.ddd.json", "constants[0].name"),
        )
        rows = {
            row.name: row.findings
            for row in shared_rows(
                built, FindingsByFile([(tmp_path / "c.ddd.json", at_the_entry)]), cache
            )
        }
        assert rows["TREND_SAMPLES"] == 1

    def test_findings_are_read_once_however_many_rows_there_are(self, tmp_path: Path) -> None:
        """A generator is read once, into the findings by file. Walked once per row, every row
        after the first would count nothing."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        at_the_entry = Diagnostic(
            check="duplicate-constant",
            severity=Severity.ERROR,
            message="declared more than once",
            location=Location(tmp_path / "c.ddd.json", "constants[0].name"),
        )
        given = iter([(tmp_path / "c.ddd.json", at_the_entry)])
        rows = {row.name: row.findings for row in shared_rows(built, FindingsByFile(given), cache)}
        assert rows["TREND_SAMPLES"] == 1

    def test_a_finding_on_a_file_two_entries_share_counts_on_its_own_row_only(
        self, tmp_path: Path
    ) -> None:
        """`a.ddd.json` declares CELLS and names TREND_SAMPLES in a shape, so both rows ask its
        findings, and each counts its own: one inside CELLS' entry, one at the shape."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        a = tmp_path / "a.ddd.json"
        findings = FindingsByFile(
            [
                (a, _at(a, "dimension-value", "component.interface[0].definition.dimensions[0]")),
                (a, _at(a, "duplicate-constant", "component.constants[0].value")),
            ]
        )
        rows = {row.name: row.findings for row in shared_rows(built, findings, cache)}
        assert rows == {"CELLS": 1, "TREND_SAMPLES": 1}
        assert row_of(CONSTANTS, built, "CELLS", findings, cache).findings == 1
        assert row_of(CONSTANTS, built, "TREND_SAMPLES", findings, cache).findings == 1

    def test_a_row_asks_its_own_places_files_and_never_walks_every_finding(
        self, tmp_path: Path
    ) -> None:
        """Every entry asked every finding is O(entries x findings); a row asks the files its
        entry and the shapes naming it are in, and no other."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        a = tmp_path / "a.ddd.json"
        findings = Unwalked(
            [(a, _at(a, "dimension-value", "component.interface[0].definition.dimensions[0]"))]
        )
        rows = {row.name: row.findings for row in shared_rows(built, findings, cache)}
        assert rows == {"CELLS": 0, "TREND_SAMPLES": 1}

    def test_a_finding_under_an_element_belongs_to_the_entry_that_holds_it_and_to_no_other(
        self, tmp_path: Path
    ) -> None:
        """Entries one and ten of a file share a prefix, and a finding filed under an element of
        what one of them holds is that entry's alone."""
        names = [f"K{number}" for number in range(11)]
        built, _ = built_of(
            tmp_path,
            **{"c.ddd.json": {"constants": [{"name": name, "value": 1} for name in names]}},
        )
        file = tmp_path / "c.ddd.json"

        def owners(pointer: str) -> list[str]:
            found = Diagnostic("duplicate-constant", Severity.ERROR, "x", Location(file, pointer))
            return [name for name in names if located_on(CONSTANTS, built, name, file, found)]

        assert owners("constants[10].value") == ["K10"]
        assert owners("constants[1].value") == ["K1"]
        assert owners("constants[10]") == ["K10"]
        # Entries are objects and uses are strings, so only this pointer holds the `[` form.
        assert owners("constants[10][3]") == ["K10"]
        assert owners("constants[1].name") == ["K1"]

    def test_a_finding_with_no_place_belongs_to_no_constant(self, tmp_path: Path) -> None:
        built, _ = built_of(tmp_path, **TWO_HOMES)
        about_the_project = Diagnostic(
            check="no-components", severity=Severity.ERROR, message="none", location=None
        )
        assert not located_on(
            CONSTANTS, built, "TREND_SAMPLES", tmp_path / "p.ddd.json", about_the_project
        )

    def test_a_finding_in_another_file_belongs_to_no_constant(self, tmp_path: Path) -> None:
        """The pointer can match while the file does not: two components number their
        declarations from zero."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        elsewhere = Diagnostic(
            check="dimension-value",
            severity=Severity.ERROR,
            message="whose value is no array length",
            location=Location(
                tmp_path / "c.ddd.json", "component.interface[0].definition.dimensions[0]"
            ),
        )
        assert not located_on(CONSTANTS, built, "TREND_SAMPLES", tmp_path / "c.ddd.json", elsewhere)

    def test_a_finding_about_a_name_with_no_entry_and_no_use_belongs_to_no_constant(
        self, tmp_path: Path
    ) -> None:
        """Most findings a run reports are not about any given constant at all - an
        `unknown-type` here, a `duplicate-component` there. A name neither declared nor named by
        any shape leaves nothing in `places` to walk, which is the loop's other arm: every other
        test in this class hands it at least one place to check."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        unrelated = Diagnostic(
            check="unknown-type",
            severity=Severity.ERROR,
            message="names no type any file declares",
            location=Location(
                tmp_path / "a.ddd.json", "component.interface[0].definition.typename"
            ),
        )
        assert not located_on(CONSTANTS, built, "SPARE_CELLS", tmp_path / "a.ddd.json", unrelated)

    def test_a_finding_on_a_name_nothing_declares_still_belongs_to_it(self, tmp_path: Path) -> None:
        """`unknown-constant` is filed at a shape naming a constant that does not exist. The
        question is still whether the finding is about that name, and the answer is still yes -
        it is what sends the reader to the pre-filled add form."""
        files = {
            **TWO_HOMES,
            "a.ddd.json": {
                "component": {
                    "name": "A",
                    "interface": [
                        {
                            "scope": "output",
                            "definition": {
                                "kind": "measurement",
                                "name": "Trend",
                                "datatype": "uint16",
                                "unit": "rpm",
                                "conversion": {"kind": "identity"},
                                "volatile": False,
                                "dimensions": ["MISSING_CELLS"],
                            },
                        }
                    ],
                }
            },
        }
        built, _ = built_of(tmp_path, **files)
        undeclared = Diagnostic(
            check="unknown-constant",
            severity=Severity.ERROR,
            message="which is not a constant any file of this project declares",
            location=Location(
                tmp_path / "a.ddd.json", "component.interface[0].definition.dimensions[0]"
            ),
        )
        assert located_on(CONSTANTS, built, "MISSING_CELLS", tmp_path / "a.ddd.json", undeclared)


def _repeating(
    file: Path, pointer: str, first: Path, there: str, check: str = "duplicate-constant"
) -> Diagnostic:
    """The loader's refusal of a later entry repeating a name, as ``ddd.loading`` files every
    ``duplicate-<noun>``: at that entry, with a note naming the first."""
    return Diagnostic(
        check,
        Severity.ERROR,
        "is already declared",
        Location(file, pointer),
        notes=(("first declared here", Location(first, there)),),
    )


class TestALaterEntryRepeatingAName:
    """A name declared twice is refused at the later entry, of which the analysis reads no more,
    with a note naming the first, and the finding is filed at both: the later entry, and the first's
    own record, where its note points. The later entry's copy is the first's by its note, so both
    copies lead to the first's panel, and its row counts both."""

    def test_the_later_entry_s_copy_is_the_first_entry_s_by_its_note(self, tmp_path: Path) -> None:
        """In the first's own file or in another: no place the index records is the later
        entry, the loader having kept nothing of it, and its note is what names the first."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        c, w = tmp_path / "c.ddd.json", tmp_path / "w.ddd.json"
        for file, pointer in ((c, "constants[1]"), (w, "constants[0]")):
            later = _repeating(file, pointer, c, "constants[0]")
            assert located_on(CONSTANTS, built, "TREND_SAMPLES", file, later)
            assert not located_on(CONSTANTS, built, "CELLS", file, later)

    def test_a_note_naming_the_entry_makes_no_other_finding_its_own(self, tmp_path: Path) -> None:
        """The vocabulary's own repetition alone, naming that entry: another check pointing at it
        by a note - another vocabulary's repetition, or a finding of its own - is the finding of
        where it is filed, and a repetition naming another place names another entry. A name no
        file declares has no record to be repeated."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        c, w = tmp_path / "c.ddd.json", tmp_path / "w.ddd.json"
        for check in ("duplicate-section", "dimension-value"):
            pointing = _repeating(w, "constants[0]", c, "constants[0]", check)
            assert not located_on(CONSTANTS, built, "TREND_SAMPLES", w, pointing)
        elsewhere = _repeating(w, "constants[0]", c, "constants[1]")
        assert not located_on(CONSTANTS, built, "TREND_SAMPLES", w, elsewhere)
        another_file = _repeating(c, "constants[1]", w, "constants[0]")
        assert not located_on(CONSTANTS, built, "TREND_SAMPLES", c, another_file)
        nowhere = _repeating(w, "constants[0]", c, "constants[0]")
        assert not located_on(CONSTANTS, built, "SPARE_CELLS", w, nowhere)

    def test_a_row_counts_both_copies_asking_only_the_files_they_are_on(
        self, tmp_path: Path
    ) -> None:
        """Both copies, in the order given, the later entry's found by the record its note names
        rather than by walking every finding (:meth:`FindingsByFile.noting`)."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        c, w = tmp_path / "c.ddd.json", tmp_path / "w.ddd.json"
        mirror = Diagnostic(
            "duplicate-constant", Severity.ERROR, "is already declared", Location(c, "constants[0]")
        )
        later = _repeating(w, "constants[0]", c, "constants[0]")
        findings = Unwalked([(c, mirror), (w, later)])
        assert entry_findings(CONSTANTS, built, "TREND_SAMPLES", findings) == [
            (c, mirror),
            (w, later),
        ]
        assert row_of(CONSTANTS, built, "TREND_SAMPLES", findings, {}).findings == 2
        assert row_of(CONSTANTS, built, "CELLS", findings, {}).findings == 0

    def test_a_name_no_file_declares_has_no_record_a_repetition_could_name(
        self, tmp_path: Path
    ) -> None:
        """Its findings are those at the shapes naming it alone, which the api asks only of a name
        the index holds: no note is asked about where there is no record to name."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        c, w = tmp_path / "c.ddd.json", tmp_path / "w.ddd.json"
        findings = Unwalked([(w, _repeating(w, "constants[0]", c, "constants[0]"))])
        assert entry_findings(CONSTANTS, built, "SPARE_CELLS", findings) == []

    def test_each_vocabulary_names_the_check_the_loader_files_a_repetition_under(self) -> None:
        assert [vocabulary.repeated for vocabulary in HELD] == [
            "duplicate-constant",
            "duplicate-section",
            "duplicate-raster",
        ]
        assert all(vocabulary.repeated in CHECKS for vocabulary in HELD)


class TestOneConstantsPanel:
    def test_its_value_and_description_are_read_from_its_entry(self, tmp_path: Path) -> None:
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        assert text_of(CONSTANTS, built, "TREND_SAMPLES", "value", cache) == "16"
        assert (
            string_of(CONSTANTS, built, "TREND_SAMPLES", "description", cache)
            == "slots of a trend buffer"
        )

    def test_a_value_is_read_as_written_and_not_reprinted(self, tmp_path: Path) -> None:
        """`text_of` promises "the text and not the value, so that an edit built from what the page
        was shown writes back what was written", and no fixture above holds it to that: `16` and
        `2.0` both survive a trip through json unchanged, so `raw_at` and a re-serialised `value_at`
        answer the same for every value this module reads elsewhere, and `text_of` rewritten to
        `json.dumps(value_at(...))` would pass each of those tests.

        `1e3` is the discriminator `tests/test_shared_plans.py` already uses for the write side of
        the same promise: it parses to `1000.0` and reprints as `"1000.0"`, so a panel that showed
        it would put a number its author never wrote into the field an edit is built from.
        """
        # Written as text rather than as a dict: `write_tree` dumps a dict with json's own
        # printer, which would turn `1e3` into `1000.0` before this test could read it back.
        built, _ = built_of(
            tmp_path, **{"c.ddd.json": '{"constants": [{"name": "GAIN", "value": 1e3}]}'}
        )
        cache: dict[Path, Document] = {}
        assert text_of(CONSTANTS, built, "GAIN", "value", cache) == "1e3"

    def test_a_key_the_entry_has_not_reads_empty(self, tmp_path: Path) -> None:
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        assert string_of(CONSTANTS, built, "CELLS", "description", cache) == ""

    def test_a_key_the_entry_has_not_reads_empty_as_text_too(self, tmp_path: Path) -> None:
        """The same absent `description` `string_of` reads above, read through
        `text_of` instead: the two call different `Document` methods - `value_at` against
        `raw_at` - so each needs its own case to reach its own `None`."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        assert text_of(CONSTANTS, built, "CELLS", "description", cache) == ""

    def test_a_key_holding_something_other_than_a_string_reads_empty_as_a_string(
        self, tmp_path: Path
    ) -> None:
        """A file that changed since the analysis can have anything at that key; the panel draws
        prose there, and a number would arrive as one."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        assert string_of(CONSTANTS, built, "TREND_SAMPLES", "value", cache) == ""

    def test_a_name_the_index_does_not_hold_reads_empty(self, tmp_path: Path) -> None:
        """The api looks a name up before it asks, so this arm is only reachable from a test -
        which is where `ddd.project_types` covers its own."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        assert text_of(CONSTANTS, built, "NOTHING", "value", cache) == ""
        assert string_of(CONSTANTS, built, "NOTHING", "description", cache) == ""
        assert uses_of(CONSTANTS, built, "NOTHING", cache) == ()

    def test_a_use_names_the_variable_and_the_component_it_is_in(self, tmp_path: Path) -> None:
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        used = uses_of(CONSTANTS, built, "TREND_SAMPLES", cache)
        assert [(use.kind, use.name, use.component) for use in used] == [("variable", "Trend", "A")]
        assert used[0].site.pointer == "component.interface[0].definition.dimensions[0]"

    def test_an_axis_size_is_a_use_like_a_dimension(self, tmp_path: Path) -> None:
        """A curve's axis states its length as `size`, which is the second of the three places a
        shape is written."""
        built, _ = built_of(tmp_path, **_WITH_AN_AXIS)
        cache: dict[Path, Document] = {}
        used = uses_of(CONSTANTS, built, "TREND_SAMPLES", cache)
        assert [(use.kind, use.name) for use in used] == [("variable", "TrendAxis")]
        assert used[0].site.pointer.endswith(".size")

    def test_a_structure_members_dimension_is_a_use_naming_its_structure(
        self, tmp_path: Path
    ) -> None:
        """The third place. A member carries no component: its structure may be declared in a
        types file no component owns, so the structure's name is what locates it."""
        built, _ = built_of(tmp_path, **_WITH_A_STRUCTURE)
        cache: dict[Path, Document] = {}
        used = uses_of(CONSTANTS, built, "TREND_SAMPLES", cache)
        assert [(use.kind, use.name, use.component) for use in used] == [
            ("member", "Sample_t.history", None)
        ]

    def test_a_member_whose_own_name_has_drifted_is_not_a_use(self, tmp_path: Path) -> None:
        """A different drift than the declaration's below: `_MEMBER_SHAPE` still matches the
        pointer - the structure and the member are both still there - but the member's own `name`
        is gone, so there is nothing left to call the member `history` of `Sample_t`."""
        built, _ = built_of(tmp_path, **_WITH_A_STRUCTURE)
        write_tree(
            tmp_path,
            {
                "t.ddd.json": {
                    "types": [
                        {
                            "type": "struct",
                            "name": "Sample_t",
                            "members": [
                                {
                                    "member": "value",
                                    "datatype": "uint16",
                                    "conversion": {"kind": "identity"},
                                    "dimensions": ["TREND_SAMPLES"],
                                }
                            ],
                        }
                    ]
                }
            },
        )
        cache: dict[Path, Document] = {}
        assert uses_of(CONSTANTS, built, "TREND_SAMPLES", cache) == ()

    def test_two_declarations_of_one_variable_keep_their_own_components(
        self, tmp_path: Path
    ) -> None:
        """Two components may each declare a variable of the same name - one producing it, one
        reading it - and both may restate its `dimensions`. Keyed by name alone,
        `declarations_of` returns both, and the first found would swallow the second: this pins
        the site filter that tells them apart, the one `ddd.project_types.uses_of` needed the
        identical test for - `test_project_types.py`'s own
        `test_a_declaration_naming_a_type_comes_with_its_component_and_role`."""
        built, _ = built_of(tmp_path, **_TWO_DECLARATIONS)
        cache: dict[Path, Document] = {}
        used = uses_of(CONSTANTS, built, "TREND_SAMPLES", cache)
        assert [(use.kind, use.name, use.component) for use in used] == [
            ("variable", "Trend", "A"),
            ("variable", "Trend", "B"),
        ]

    def test_a_condition_spelling_it_is_a_use_of_the_variable_it_guards(
        self, tmp_path: Path
    ) -> None:
        """The panel's Used by list reads the conditions as well as the shapes: a condition's use is
        the variable's whose declaration it guards, and comes after the shapes. Read off the shapes
        alone, a constant only a condition spells would list nothing."""
        built, _ = built_of(tmp_path, **_UNDER_CONDITIONS)
        cache: dict[Path, Document] = {}
        assert [
            (use.site.pointer, use.kind, use.name, use.component)
            for use in uses_of(CONSTANTS, built, "CELLS", cache)
        ] == [
            ("component.interface[0].definition.dimensions[0]", "variable", "Big", "W"),
            ("component.interface[0].condition", "variable", "Big", "W"),
        ]
        assert [
            (use.site.pointer, use.kind, use.name, use.component)
            for use in uses_of(CONSTANTS, built, "UNUSED", cache)
        ] == [("component.interface[1].condition", "variable", "V", "W")]

    def test_a_condition_whose_declaration_has_moved_is_left_out(self, tmp_path: Path) -> None:
        """As a shape's use is: the declaration the index recorded the condition of is no longer
        at that place, and the next revision lists it where it went."""
        built, _ = built_of(tmp_path, **_UNDER_CONDITIONS)
        write_tree(tmp_path, {"w.ddd.json": component("W", declare("output", "Big"))})
        cache: dict[Path, Document] = {}
        assert uses_of(CONSTANTS, built, "UNUSED", cache) == ()

    def test_a_use_whose_declaration_has_moved_is_left_out(self, tmp_path: Path) -> None:
        """The index recorded where the analysis read it; the file has changed since. The next
        revision lists it where it went, and a panel naming a declaration that is not there is
        worse than one row short."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        (tmp_path / "a.ddd.json").write_text(
            '{"component": {"name": "A", "interface": []}}', encoding="utf-8"
        )
        cache: dict[Path, Document] = {}
        assert uses_of(CONSTANTS, built, "TREND_SAMPLES", cache) == ()

    def test_a_declaration_renamed_since_is_not_a_use(self, tmp_path: Path) -> None:
        """A different drift than the declaration losing its name above: the name at the
        recorded site now belongs to nobody the index ever declared, rather than to nobody at
        all, so `declarations_of` is asked about a name it never indexed and `next` falls
        through to `None` instead of finding a site to compare."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        write_tree(
            tmp_path,
            {
                "a.ddd.json": {
                    "component": {
                        "name": "A",
                        "interface": [
                            {
                                "scope": "output",
                                "definition": {
                                    "kind": "measurement",
                                    "name": "Renamed",
                                    "datatype": "uint16",
                                    "unit": "rpm",
                                    "conversion": {"kind": "identity"},
                                    "volatile": False,
                                    "dimensions": ["TREND_SAMPLES"],
                                },
                            }
                        ],
                    }
                }
            },
        )
        cache: dict[Path, Document] = {}
        assert uses_of(CONSTANTS, built, "TREND_SAMPLES", cache) == ()


def test_the_two_shape_patterns_match_what_the_index_calls_a_shape() -> None:
    """One authority, two readings of it: `_DIMENSION_KEY` decides where a constant may be named,
    and a pointer this module fails to recognise is a use the panel silently drops."""
    pointers = [
        "component.interface[0].definition.dimensions[0]",
        "component.interface[3].definition.size",
        "types[0].members[1].dimensions[0]",
        "component.types[2].members[0].dimensions[4]",
        "component.interface[0].definition.unit",
        "constants[0].value",
        "component.interface[0].definition.dimensions[0].extra",
    ]
    for pointer in pointers:
        mine = _DECLARATION_SHAPE.match(pointer) or _MEMBER_SHAPE.match(pointer)
        assert bool(mine) == bool(_DIMENSION_KEY.match(pointer)), pointer


def test_the_condition_pattern_matches_what_the_index_records_of_a_condition(
    tmp_path: Path,
) -> None:
    """The index writes a condition's place itself, as every declaration's own ``condition``,
    and no pattern of the editor starts from one: the grammar's owner (:mod:`ddd.pointers`) holds
    ``CONDITION_SHAPE``, what the index records is the authority, and ``_constant_uses`` asserts
    on that reading rather than skip a condition it does not know."""
    built, _ = built_of(tmp_path, **_UNDER_CONDITIONS)
    recorded = [site.pointer for sites in built.condition_uses.values() for site in sites]
    assert recorded == ["component.interface[0].condition", "component.interface[1].condition"]
    for pointer in recorded:
        assert _CONDITION_SHAPE.match(pointer), pointer
    for pointer in (
        "component.interface[0].definition.condition",
        "component.interface[0].condition.extra",
        "component.condition",
    ):
        assert not _CONDITION_SHAPE.match(pointer), pointer


def test_the_placement_pattern_matches_what_the_index_calls_a_placement() -> None:
    """The same authority, for the one shape that names a section: ``PLACEMENT_KEY`` decides where
    a section may be named, and since the merge the two names here are the one pattern, so the
    comparison holds what it did and the strings past the anchors are in the table of
    ``tests/test_pointers.py``. A pointer the grammar fails to recognise is a use the panel
    silently drops - which is why `_section_uses` asserts rather than skipping what it does not
    know."""
    pointers = [
        "component.interface[0].definition.section",
        "component.interface[12].definition.section",
        "sections[0].section",
        "component.interface[0].definition.sections",
        "component.interface[0].definition.section.extra",
        "component.interface[0].definition.dimensions[0]",
    ]
    for pointer in pointers:
        assert bool(_PLACEMENT_SHAPE.match(pointer)) == bool(_SECTION_KEY.match(pointer)), pointer


def test_the_two_raster_patterns_match_what_the_index_calls_a_raster_key() -> None:
    """The same authority again, for the two shapes that name a raster: `_RASTER_KEY` decides
    where a raster may be named - a component's own default, or a definition's - and a pointer
    the grammar fails to recognise is a use the panel silently drops, which is why `_raster_uses`
    asserts rather than skipping what it does not know."""
    pointers = [
        "component.raster",
        "component.interface[0].definition.raster",
        "component.interface[12].definition.raster",
        "rasters[0].raster",
        "component.rasters",
        "component.interface[0].definition.raster.extra",
        "component.interface[0].definition.section",
    ]
    for pointer in pointers:
        mine = _RASTER_DEFAULT_SHAPE.match(pointer) or _RASTER_DEFINITION_SHAPE.match(pointer)
        assert bool(mine) == bool(_RASTER_KEY.match(pointer)), pointer


class TestTheDescriptor:
    def test_a_string_key_is_shown_without_its_quotes_and_a_literal_as_written(
        self, tmp_path: Path
    ) -> None:
        # Both arms of the display branch, which no single vocabulary would exercise if
        # `description` sat outside the editable keys.
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        assert shown(CONSTANTS, built, "TREND_SAMPLES", cache) == {
            "value": "16",
            "description": "slots of a trend buffer",
        }

    def test_every_key_is_filled_even_where_the_entry_states_none(self, tmp_path: Path) -> None:
        """The premise `_raster_states` indexes `texts["cycle"]` against rather than defaulting it:
        `shown` fills every key of `keys` for every entry, `""` where the entry states none.

        No *production* input distinguishes `texts["cycle"]` from `texts.get("cycle", "")` while
        this holds - `vocabulary.states(...)` has one call site and is always handed `shown(...)` -
        so the whole suite passes with either, measured under four hash seeds. This pins the
        premise, and the test below pins what happens when a descriptor breaks it."""
        built, _ = built_of(tmp_path, **UNTIMED)
        cache: dict[Path, Document] = {}
        assert shown(RASTERS, built, "20ms", cache) == {
            "event": "2",
            "cycle": "",
            "description": "",
        }

    def test_a_states_rule_is_owed_every_key_its_descriptor_names(self, tmp_path: Path) -> None:
        """A descriptor whose `keys` drops one its `states` rule reads is one `_raster_states`
        cannot serve, and it says so loudly rather than quietly showing an event alone.

        The other half of the test above, and what a `.get("cycle", "")` default would swallow:
        `shown` would then fill `event` and `description` only, and the cell would read `event 1`
        for a raster that states `10ms` - a row silently missing what its author wrote, which is
        worse than a raised `KeyError` naming the key that fell out. Reached through
        `dataclasses.replace` the way `TestTheDescriptorsInvariants` below reaches what the shipped
        descriptors cannot: `RASTERS` names all three keys, so nothing else exercises this.

        `strings` is narrowed with `keys`, so the descriptor stays coherent and this is about the
        one omission it is named for; all six of `__post_init__`'s checks pass, and `row_of` is the
        real path a row is built by."""
        built, _ = built_of(tmp_path, **TIMED)
        cache: dict[Path, Document] = {}
        short = dataclasses.replace(
            RASTERS, keys=("event", "description"), strings=frozenset({"description"})
        )
        with pytest.raises(KeyError, match="cycle"):
            row_of(short, built, "10ms", FindingsByFile(()), cache)


class TestTheDescriptorsInvariants:
    """`CONSTANTS` itself exercises the arm of each check in `Vocabulary.__post_init__` that
    finds nothing wrong, every time this module loads - it is one of the two, three and one
    values these three tests move away from. The arm that finds something wrong is unreachable
    through `CONSTANTS`, since it was written by hand to satisfy all three; these tests reach it
    the way `Vocabulary.__post_init__`'s own docstring measures the hole, with `dataclasses.
    replace`."""

    def test_a_key_without_a_judge_is_refused_at_construction(self) -> None:
        with pytest.raises(ValueError, match="judge"):
            dataclasses.replace(CONSTANTS, keys=("value", "description", "comment"))

    def test_a_required_key_outside_keys_is_refused_at_construction(self) -> None:
        with pytest.raises(ValueError, match="required"):
            dataclasses.replace(CONSTANTS, required=frozenset({"value", "comment"}))

    def test_a_name_key_that_is_also_a_settable_key_is_refused_at_construction(self) -> None:
        """A vocabulary's name is renamed, not set: `rename_entry` reaches every place spelling it
        while `set_entry` writes one key of one entry. A descriptor listing its `name_key` among
        `keys` would offer the name through `?action=set`, which writes the entry's own name and
        leaves every use pointing at the old one - a half-rename the api has no way to refuse.
        Unreachable through the two shipped descriptors; the third is written by hand."""
        with pytest.raises(ValueError, match="name_key"):
            dataclasses.replace(SECTIONS, name_key="access")

    def test_a_nested_first_container_is_refused_at_construction(self) -> None:
        with pytest.raises(ValueError, match="containers"):
            dataclasses.replace(CONSTANTS, containers=("component.constants", "constants"))


class TestSections:
    def test_a_section_reads_its_access_and_its_alignment_into_one_cell(
        self, tmp_path: Path
    ) -> None:
        built, _root = built_of(tmp_path, **PLACED)
        cache: dict[Path, Document] = {}
        row = row_of(SECTIONS, built, ".calib", FindingsByFile(()), cache)
        assert (row.kind, row.name, row.states) == ("section", ".calib", "read-only, align 4")

    def test_a_definition_placing_data_in_it_is_a_use_naming_its_variable(
        self, tmp_path: Path
    ) -> None:
        built, _root = built_of(tmp_path, **PLACED)
        cache: dict[Path, Document] = {}
        used = uses_of(SECTIONS, built, ".calib", cache)
        assert [(use.kind, use.name, use.component) for use in used] == [("variable", "Gain", "A")]

    def test_both_vocabularies_share_the_table_sorted_by_kind_then_name(
        self, tmp_path: Path
    ) -> None:
        # The whole point of one tab: a reader looking for a name does not first choose which
        # vocabulary it is in.
        built, _root = built_of(tmp_path, **PLACED_AND_SIZED)
        cache: dict[Path, Document] = {}
        assert [(row.kind, row.name) for row in shared_rows(built, FindingsByFile(()), cache)] == [
            ("constant", "TREND_SAMPLES"),
            ("section", ".calib"),
        ]

    def test_a_consumer_s_stray_section_key_is_not_the_sections_finding(
        self, tmp_path: Path
    ) -> None:
        """Where a finding sits is not whose it is. `consumer-storage` is filed at a definition's
        `section` key - the very pointer this function walks to decide what belongs to a section -
        and it is about the declaration having a key only a producer may state, not about the
        section, which may well be the right one. `finding_routes.route_of` already left it to the
        declaration; counting it here anyway put a `1` in the tab's Findings column that the
        section's own panel could do nothing about.

        Both halves asserted, and the second is the one that matters: a `section-access` at the
        *same pointer in the same file* is still the section's. So the exclusion has to be by check
        id, and an implementation that simply stopped matching this pointer fails here."""
        built, _root = built_of(tmp_path, **PLACED)
        at_the_placement = Diagnostic(
            check="consumer-storage",
            severity=Severity.ERROR,
            message="'Gain': the memory section is decided by the component that produces it",
            location=Location(tmp_path / "a.ddd.json", "component.interface[0].definition.section"),
        )
        assert not located_on(SECTIONS, built, ".calib", tmp_path / "a.ddd.json", at_the_placement)
        assert located_on(
            SECTIONS,
            built,
            ".calib",
            tmp_path / "a.ddd.json",
            dataclasses.replace(at_the_placement, check="section-access"),
        )

    def test_a_definition_that_has_lost_its_name_is_no_use(self, tmp_path: Path) -> None:
        """The index recorded where the analysis read it; the file has changed since. A definition
        with no `name` left at that pointer names no variable, and a panel saying a section holds
        one it cannot name is worse than one row short - the drift
        `test_a_use_whose_declaration_has_moved_is_left_out` sees for a constant."""
        built, _ = built_of(tmp_path, **PLACED)
        write_tree(
            tmp_path,
            {
                "a.ddd.json": {
                    "component": {
                        "name": "A",
                        "interface": [
                            {
                                "scope": "output",
                                "definition": {
                                    "kind": "measurement",
                                    "datatype": "uint8",
                                    "conversion": {"kind": "identity"},
                                    "volatile": False,
                                    "section": ".calib",
                                },
                            }
                        ],
                    }
                }
            },
        )
        cache: dict[Path, Document] = {}
        assert uses_of(SECTIONS, built, ".calib", cache) == ()

    def test_a_definition_whose_name_has_drifted_to_something_unhashable_is_no_use(
        self, tmp_path: Path
    ) -> None:
        """The drop test above tests nothing about the `isinstance` guard it sits beside: with the
        key merely missing, `variable` is `None`, and `declarations_of`'s own
        `built.declarations.get(None, ())` (`variables.py`) already answers `()` with no help from
        the guard - so it passes whether or not the guard is there. A json array is what the guard
        actually stops: unlike `None`, a `list` is unhashable, and
        `built.declarations.get([], ())` raises `TypeError` where only the guard's `continue`
        catches it first - pinned here alongside the drop test it sits beside."""
        built, _ = built_of(tmp_path, **PLACED)
        write_tree(
            tmp_path,
            {
                "a.ddd.json": {
                    "component": {
                        "name": "A",
                        "interface": [
                            {
                                "scope": "output",
                                "definition": {
                                    "name": [],
                                    "kind": "measurement",
                                    "datatype": "uint8",
                                    "conversion": {"kind": "identity"},
                                    "volatile": False,
                                    "section": ".calib",
                                },
                            }
                        ],
                    }
                }
            },
        )
        cache: dict[Path, Document] = {}
        assert uses_of(SECTIONS, built, ".calib", cache) == ()

    def test_a_definition_renamed_since_is_no_use(self, tmp_path: Path) -> None:
        """A different drift than the definition losing its name above: a name is still written
        there, and it belongs to nobody the index ever declared - so `declarations_of` is asked
        about a name it never indexed and there is no declaration to take the component from."""
        built, _ = built_of(tmp_path, **PLACED)
        write_tree(
            tmp_path,
            {"a.ddd.json": component("A", declare("output", "Renamed", section=".calib"))},
        )
        cache: dict[Path, Document] = {}
        assert uses_of(SECTIONS, built, ".calib", cache) == ()

    def test_a_name_the_index_does_not_hold_names_no_use(self, tmp_path: Path) -> None:
        """The api looks a name up before it asks, so this arm is only reachable from a test -
        which is where the constants side covers its own."""
        built, _ = built_of(tmp_path, **PLACED)
        cache: dict[Path, Document] = {}
        assert uses_of(SECTIONS, built, ".nvm", cache) == ()


class TestRasters:
    def test_a_raster_states_its_event_and_its_cycle(self, tmp_path: Path) -> None:
        built, _ = built_of(tmp_path, **TIMED)
        cache: dict[Path, Document] = {}
        row = row_of(RASTERS, built, "10ms", FindingsByFile(()), cache)
        assert (row.kind, row.name, row.states) == ("raster", "10ms", "event 1, 10ms")

    def test_a_raster_with_no_cycle_states_its_event_alone(self, tmp_path: Path) -> None:
        """`cycle` is `str | None`, where a section's two keys are both required. This is the
        first row cell composed from a key that may not be there."""
        built, _ = built_of(tmp_path, **UNTIMED)
        cache: dict[Path, Document] = {}
        assert row_of(RASTERS, built, "20ms", FindingsByFile(()), cache).states == "event 2"

    def test_a_raster_writing_its_absent_cycle_out_as_null_states_its_event_alone(
        self, tmp_path: Path
    ) -> None:
        """The same cell by the other route, and what lets `_raster_states` index `texts["cycle"]`
        instead of defaulting it: `shown` fills every key of `keys` for every entry, and `cycle`
        being one of `RASTERS.strings` means `string_of` answers `""` for the `null` rather than
        the four characters `text_of` would have read. Dropped from `strings`, this row would read
        `event 2, null` and the row above `event 1, "10ms"`."""
        built, _ = built_of(tmp_path, **NULL_CYCLE)
        cache: dict[Path, Document] = {}
        assert row_of(RASTERS, built, "20ms", FindingsByFile(()), cache).states == "event 2"

    def test_all_three_vocabularies_share_the_table(self, tmp_path: Path) -> None:
        # The whole point of one tab, said for each of the three vocabularies: a reader looking for
        # a name does not first choose which of the three it is in.
        built, _ = built_of(tmp_path, **ONE_OF_EACH)
        cache: dict[Path, Document] = {}
        assert [(row.kind, row.name) for row in shared_rows(built, FindingsByFile(()), cache)] == [
            ("constant", "TREND_SAMPLES"),
            ("raster", "10ms"),
            ("section", ".calib"),
        ]

    def test_a_rasters_row_counts_both_shapes_that_name_it(self, tmp_path: Path) -> None:
        """What `RASTERS.used` is for: a component naming the raster as its own default and a
        definition naming it directly are two shapes, and the tab's Uses column counts both."""
        built, _ = built_of(tmp_path, **TIMED)
        cache: dict[Path, Document] = {}
        assert row_of(RASTERS, built, "10ms", FindingsByFile(()), cache).uses == 2

    def test_the_uses_a_panel_lists_come_through_the_descriptors_own_reader(
        self, tmp_path: Path
    ) -> None:
        """What `RASTERS.uses` is for, and the only test that asks `uses_of` for a raster rather
        than `_raster_uses` directly: bound to `_section_uses`, the descriptor would answer `()`
        here, since a raster's uses are recorded in `raster_uses` and a section's reader looks in
        `section_uses`."""
        built, _ = built_of(tmp_path, **TIMED)
        cache: dict[Path, Document] = {}
        used = uses_of(RASTERS, built, "10ms", cache)
        assert [(use.kind, use.name, use.component) for use in used] == [
            ("component", "A", "A"),
            ("variable", "X", "A"),
        ]

    def test_a_component_naming_a_raster_is_a_use_of_its_own_kind(self, tmp_path: Path) -> None:
        """`Component.raster` is the default for everything the component produces - a use inside
        no definition at all, which neither of the other two vocabularies has."""
        built, _root = built_of(tmp_path, **TIMED)
        cache: dict[Path, Document] = {}
        used = _raster_uses(built, "10ms", cache)
        assert [(use.kind, use.name, use.component) for use in used] == [
            ("component", "A", "A"),
            ("variable", "X", "A"),
        ]

    def test_a_definition_whose_name_has_drifted_to_something_unhashable_is_no_use(
        self, tmp_path: Path
    ) -> None:
        """Not the drift a dropped `name` would show: with the key merely missing, `variable` is
        `None`, and `declarations_of`'s own `built.declarations.get(None, ())` (`variables.py`)
        already answers `()` with no help from the `isinstance` guard - so a fixture that only
        drops the key passes whether or not the guard is there, and defends nothing. A json array
        is what the guard actually stops: unlike `None`, a `list` is unhashable, and
        `built.declarations.get([], ())` raises `TypeError` where only the guard's `continue`
        catches it first. The component's own default is read fresh from the same document rather
        than carried from the index, so it is untouched and stays a use."""
        built, _ = built_of(tmp_path, **TIMED)
        write_tree(
            tmp_path,
            {
                "a.ddd.json": {
                    "component": {
                        "name": "A",
                        "raster": "10ms",
                        "interface": [
                            {
                                "scope": "output",
                                "definition": {
                                    "name": [],
                                    "kind": "measurement",
                                    "datatype": "uint8",
                                    "conversion": {"kind": "identity"},
                                    "volatile": False,
                                    "raster": "10ms",
                                },
                            }
                        ],
                    }
                }
            },
        )
        cache: dict[Path, Document] = {}
        used = _raster_uses(built, "10ms", cache)
        assert [(use.kind, use.name, use.component) for use in used] == [("component", "A", "A")]

    def test_a_component_that_has_dropped_its_own_name_is_named_by_its_file(
        self, tmp_path: Path
    ) -> None:
        """`component_of`'s own fallback, which no other test of this class reaches: every other
        test here states a `component.name`, so a bare `value_at("component.name")` in its place
        would answer exactly the same `"A"` they all expect and none of them would notice the swap.
        Drop the component's own `name` here instead - correct code still names the use, by the
        file, `component_of`'s documented fallback; the bare read would answer `None` for both
        `Use.name` and `Use.component`."""
        built, _ = built_of(tmp_path, **TIMED)
        write_tree(tmp_path, {"a.ddd.json": {"component": {"raster": "10ms", "interface": []}}})
        cache: dict[Path, Document] = {}
        used = _raster_uses(built, "10ms", cache)
        assert [(use.kind, use.name, use.component) for use in used] == [("component", "a", "a")]

    def test_two_declarations_of_one_variable_keep_their_own_components(
        self, tmp_path: Path
    ) -> None:
        """The raster's own version of `TestOneConstantsPanel`'s identical test: two components
        may each declare a variable of the same name, each naming `10ms` on its own definition.
        Keyed by name alone, `declarations_of` returns both, and the first found would swallow the
        second - this pins the site filter that tells them apart."""
        built, _ = built_of(tmp_path, **TWO_RASTER_DECLARATIONS)
        cache: dict[Path, Document] = {}
        used = _raster_uses(built, "10ms", cache)
        assert [(use.kind, use.name, use.component) for use in used] == [
            ("variable", "X", "A"),
            ("variable", "X", "B"),
        ]

    def test_a_definition_renamed_since_is_no_use(self, tmp_path: Path) -> None:
        """A different drift than the definition losing its name above, mirrored from
        `TestSections`: a name is still written there, and it belongs to nobody the index ever
        declared, so `declarations_of` is asked about a name it never indexed and there is no
        declaration to take the component from. The component's own default is unaffected, for
        the same reason as above."""
        built, _ = built_of(tmp_path, **TIMED)
        write_tree(
            tmp_path,
            {
                "a.ddd.json": component(
                    "A", declare("output", "Renamed", raster="10ms"), raster="10ms"
                )
            },
        )
        cache: dict[Path, Document] = {}
        used = _raster_uses(built, "10ms", cache)
        assert [(use.kind, use.name, use.component) for use in used] == [("component", "A", "A")]

    def test_a_name_the_index_does_not_hold_names_no_use(self, tmp_path: Path) -> None:
        """The api looks a name up before it asks, so this arm is only reachable from a test -
        which is where the other two vocabularies cover their own."""
        built, _ = built_of(tmp_path, **TIMED)
        cache: dict[Path, Document] = {}
        assert _raster_uses(built, "20ms", cache) == ()


class TestTakenReplacesTheNameJudge:
    def test_a_name_is_judged_through_the_map_it_now_lives_in(self, tmp_path: Path) -> None:
        """One judge, reached through the vocabulary's `taken` map and keyed by its own `name_key`:
        a name the project already holds is refused and a fresh one is not, in `rename_problem`'s
        words. The entry and the cache are handed over because the signature takes them and a name
        judge reads neither - a name is in the index."""
        built, _ = built_of(tmp_path, **TWO_HOMES)
        cache: dict[Path, Document] = {}
        judge = CONSTANTS.taken[CONSTANTS.name_key]
        assert judge(built, None, "TREND_SAMPLES", cache) is not None
        assert judge(built, None, "FRESH", cache) is None

    def test_a_taken_key_that_is_neither_the_name_nor_settable_is_refused(self) -> None:
        """The fifth invariant. A third descriptor is written by hand, and a `taken` naming a key
        the vocabulary does not have would judge nothing while reading as though it did. The judge
        is taken from the map it is already in rather than imported: which function sits under the
        key is beside the point, and the key is the whole of it.

        Matched on the clause rather than on the word `taken`, because the check below raises about
        `taken` too and a descriptor with a stray key usually lacks the name's as well - `match=
        "taken"` would pass here on the other check's message."""
        with pytest.raises(ValueError, match="neither the name key nor settable"):
            dataclasses.replace(SECTIONS, taken={"nowhere": SECTIONS.taken["section"]})

    def test_a_taken_without_a_judge_for_the_name_key_is_refused(self) -> None:
        """The invariant's other direction, and the omission the check above cannot see: every key
        in `{"access": ...}` is one the vocabulary settles, so nothing there is stray, and the one
        key both call sites index is simply absent. `rename_entry` and `add_entry` reach
        `taken[name_key]` with no guard, so such a descriptor imports clean and raises `KeyError`
        at the first rename or add - which is precisely what `__post_init__`'s own docstring says
        it exists to turn into a refusal. A settable key rather than the empty map, so that the
        check above is demonstrably not the thing catching it."""
        with pytest.raises(ValueError, match="no judge for the name key"):
            dataclasses.replace(SECTIONS, taken={"access": SECTIONS.taken["section"]})

    def test_a_taken_key_a_reader_may_also_set_is_accepted(self) -> None:
        """The invariant's other arm, and the shape the rasters descriptor is written to have: an
        `event` is both a key a reader sets and a value the project alone owns, so a settable key
        in `taken` is legal where a key in neither table is not. Both shipped descriptors take
        exactly their name key, so nothing else reaches this arm - and a check written without it
        would refuse the descriptor it exists to allow while the test above passed unchanged."""
        widened = dataclasses.replace(
            SECTIONS, taken={**SECTIONS.taken, "access": SECTIONS.taken["section"]}
        )
        assert sorted(widened.taken) == ["access", "section"]
