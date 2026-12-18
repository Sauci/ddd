"""Tests for memory sections: the file, the checks, and the placement they carry.

Placement is a property of one object - one address, one section - so a definition names a
section the way it names a declared type: a reference to something declared once. The two
properties a section declares are exactly what the checks consume: whether the software can
write it, and the alignment it guarantees.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, ClassVar

import pytest
from pydantic import ValidationError

from conftest import (
    checks,
    compiled,
    component,
    declare,
    messages,
    project,
    render_files,
    run_analysis,
    struct_type,
    types,
    value_member,
    write_tree,
)
from ddd.diagnostics import DiagnosticBag, Severity
from ddd.loading import LoadedType, load_workspace
from ddd.models import SectionsFile


def sections(*entries: dict[str, Any]) -> dict[str, Any]:
    return {"sections": list(entries)}


def section(name: str, access: str = "read-write", alignment: int = 4) -> dict[str, Any]:
    return {"section": name, "access": access, "alignment": alignment}


def wide_ladder(levels: int, wide: int) -> list[dict[str, Any]]:
    """``levels`` rungs of ``wide`` structures, each nesting every structure of the rung below.

    The last rung holds a value instead, so the ladder bottoms out on its own. Every type of
    a rung is reached by ``wide`` routes from the rung above, which is what tells a walk done
    once for the declaration from one restarted at every type it visits: the first is linear
    in the ladder, the second is a walk of the whole ladder for every type in it.
    """
    entries: list[dict[str, Any]] = []
    for level in range(levels):
        if level + 1 == levels:
            members = [
                {
                    "name": "value",
                    "member": "value",
                    "datatype": "uint16",
                    "conversion": {"kind": "identity"},
                }
            ]
        else:
            members = [
                {"name": f"n{index}", "member": "value", "typename": f"T{level + 1}_{index}_t"}
                for index in range(wide)
            ]
        entries.extend(
            {"type": "struct", "name": f"T{level}_{index}_t", "members": members}
            for index in range(wide)
        )
    return entries


class TestTheFile:
    def test_a_section_carries_its_properties(self) -> None:
        model = SectionsFile.model_validate(sections(section(".calib", "read-only", 2)))
        declared = model.sections[0]
        assert declared.section == ".calib"
        assert not declared.writable
        assert declared.alignment == 2

    def test_an_alignment_that_is_not_a_power_of_two_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="not a power of two"):
            SectionsFile.model_validate(sections(section(".x", alignment=3)))

    def test_a_name_with_whitespace_is_refused(self) -> None:
        """No linker accepts one either, and a finding would quote it confusingly."""
        with pytest.raises(ValidationError):
            SectionsFile.model_validate(sections(section("two words")))

    def test_a_file_declaring_no_section_loads_and_is_reported_at_info(self, tree: Path) -> None:
        """A sections file may declare nothing: it loads, and the analysis says so.

        Before, ``sections`` was ``min_length=1`` and the empty list a schema error, so the page
        refused to remove the last section a file declared, having no way to delete the file.
        """
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "sections.ddd.json", "a.ddd.json"),
                "sections.ddd.json": sections(),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        assert [(found.check, found.severity, found.message) for found in bag] == [
            (
                "empty-vocabulary",
                Severity.INFO,
                "sections file 'sections.ddd.json' declares no section",
            )
        ]

    def test_a_sections_file_is_not_analysed_on_its_own(self, tree: Path) -> None:
        write_tree(tree, {"sections.ddd.json": sections(section(".data"))})
        bag = DiagnosticBag()
        assert load_workspace(tree / "sections.ddd.json", bag) is None
        assert checks(bag) == ["file-kind"]
        assert "list it in the 'includes'" in messages(bag)

    def test_two_files_cannot_declare_the_same_section(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "one.ddd.json", "two.ddd.json"),
                "one.ddd.json": sections(section(".calib")),
                "two.ddd.json": sections(section(".calib", "read-only", 8)),
            },
        )
        assert checks(bag) == ["duplicate-section"]
        assert "is already declared" in messages(bag)


class TestTheChecks:
    def files(self, *declarations: dict[str, Any], **declared: Any) -> dict[str, Any]:
        vocabulary = declared.pop(
            "vocabulary", [section(".fast_ram"), section(".calib", "read-only", 2)]
        )
        assert not declared
        return {
            "project.ddd.json": project("P", "sections.ddd.json", "a.ddd.json"),
            "sections.ddd.json": sections(*vocabulary),
            "a.ddd.json": component("A", *declarations),
        }

    def test_a_declared_section_passes(self, tree: Path) -> None:
        _, bag = run_analysis(tree, self.files(declare("local", "X", section=".fast_ram")))
        assert checks(bag) == []

    def test_an_undeclared_section_is_reported_with_the_nearest_name(self, tree: Path) -> None:
        _, bag = run_analysis(tree, self.files(declare("local", "X", section=".fast_rams")))
        assert checks(bag) == ["unknown-section"]
        rendered = messages(bag)
        assert "a.ddd.json#component.interface[0].definition.section" in rendered
        assert "did you mean '.fast_ram'" in rendered

    def test_the_nearest_names_are_three_at_most(self, tree: Path) -> None:
        """Four sections are close to the one misspelt, and a reader is given three."""
        vocabulary = [
            section(name) for name in (".fast_ram", ".fast_ram1", ".fast_ram2", ".fast_ram3")
        ]
        _, bag = run_analysis(
            tree, self.files(declare("local", "X", section=".fast_rams"), vocabulary=vocabulary)
        )
        where = (tree / "a.ddd.json").resolve().as_posix()
        assert messages(bag) == (
            f"{where}#component.interface[0].definition.section: "
            "error[unknown-section]: 'X' is placed in '.fast_rams', which is not a section any "
            "file of this project declares - did you mean '.fast_ram' or '.fast_ram3' or "
            "'.fast_ram2'?"
        )

    def test_a_section_is_a_reference_even_without_a_sections_file(self, tree: Path) -> None:
        """Unlike a unit: a section without declared properties tells the checks nothing."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", section=".data")),
            },
        )
        assert checks(bag) == ["unknown-section"]

    def test_a_measurement_cannot_live_in_a_read_only_section(self, tree: Path) -> None:
        _, bag = run_analysis(tree, self.files(declare("local", "X", section=".calib")))
        assert checks(bag) == ["section-access"]
        assert "the software writes" in messages(bag)

    def test_a_parameter_may_live_in_a_writable_section(self, tree: Path) -> None:
        """A mirrored calibration: const data in RAM is a normal arrangement."""
        _, bag = run_analysis(
            tree,
            self.files(
                declare(
                    "local", "X", kind="parameter", init=0, section=".fast_ram", datatype="uint8"
                )
            ),
        )
        assert checks(bag) == []

    def test_an_object_needing_stricter_alignment_is_reported(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            self.files(
                declare("local", "X", kind="parameter", init=0, section=".calib", datatype="uint32")
            ),
        )
        assert checks(bag) == ["section-alignment"]
        assert "needs an alignment of 4, but '.calib' guarantees 2" in messages(bag)

    def test_a_scalar_typed_object_needs_its_type_storage(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "sections.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "sections.ddd.json": sections(section(".small", "read-write", 4)),
                "types.ddd.json": {
                    "types": [
                        {
                            "type": "scalar",
                            "name": "Stamp_t",
                            "datatype": "uint64",
                            "conversion": {},
                        }
                    ]
                },
                "a.ddd.json": component(
                    "A", declare("local", "X", typename="Stamp_t", section=".small")
                ),
            },
        )
        assert checks(bag) == ["section-alignment"]
        assert "needs an alignment of 8" in messages(bag)

    def test_a_structure_needs_its_strictest_member(self, tree: Path) -> None:
        """Walked through nested structures; the estimate is the description's best."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "sections.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "sections.ddd.json": sections(section(".small", "read-write", 2)),
                "types.ddd.json": {
                    "types": [
                        {
                            "type": "struct",
                            "name": "Inner_t",
                            "members": [
                                {
                                    "name": "wide",
                                    "member": "value",
                                    "datatype": "uint64",
                                    "conversion": {},
                                }
                            ],
                        },
                        {
                            "type": "struct",
                            "name": "Outer_t",
                            "members": [
                                {"name": "inner", "member": "value", "typename": "Inner_t"}
                            ],
                        },
                    ]
                },
                "a.ddd.json": component(
                    "A", declare("local", "X", typename="Outer_t", section=".small")
                ),
            },
        )
        assert checks(bag) == ["section-alignment"]
        assert "needs an alignment of 8" in messages(bag)

    @pytest.mark.parametrize(
        ("datatypes", "needed"),
        [
            (("uint8", "sint8"), None),
            (("boolean",), None),
            (("uint8", "uint16"), 2),
            (("sint8", "uint32", "uint8"), 4),
        ],
    )
    def test_a_structure_of_bytes_needs_no_more_than_a_section_of_one_guarantees(
        self, tree: Path, datatypes: tuple[str, ...], needed: int | None
    ) -> None:
        """A structure needs the strictest of its members and never less than a byte, so one
        made of single bytes fits where nothing is guaranteed beyond one, and one with a wider
        member is told what it needs of the section."""
        members = [
            value_member(f"m{number}", datatype) for number, datatype in enumerate(datatypes)
        ]
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "sections.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "sections.ddd.json": sections(section(".packed", "read-write", 1)),
                "types.ddd.json": types(struct_type("Bytes_t", *members)),
                "a.ddd.json": component(
                    "A", declare("local", "X", typename="Bytes_t", section=".packed")
                ),
            },
        )
        if needed is None:
            assert checks(bag) == [], messages(bag)
        else:
            assert checks(bag) == ["section-alignment"], messages(bag)
            assert f"needs an alignment of {needed}, but '.packed' guarantees 1" in messages(bag)

    def test_a_malformed_sections_file_is_reported_against_its_keys(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "sections.ddd.json"),
                "sections.ddd.json": {"sections": [{"section": ".x", "alignment": 4}]},
            },
        )
        assert checks(bag) == ["schema"]
        assert "sections[0]" in messages(bag)

    def test_a_placed_object_of_an_unknown_type_gets_no_second_finding(self, tree: Path) -> None:
        """The unknown type is the finding; an alignment guess on top would be noise."""
        _, bag = run_analysis(
            tree,
            self.files(declare("local", "X", typename="Nowhere_t", section=".fast_ram")),
        )
        assert checks(bag) == ["unknown-type"]

    def test_a_cyclic_structure_gets_no_alignment_finding(self, tree: Path) -> None:
        """The cycle is the finding: a structure without a size has no alignment either."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "sections.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "sections.ddd.json": sections(section(".small", "read-write", 1)),
                "types.ddd.json": {
                    "types": [
                        {
                            "type": "struct",
                            "name": "A_t",
                            "members": [{"name": "b", "member": "value", "typename": "B_t"}],
                        },
                        {
                            "type": "struct",
                            "name": "B_t",
                            "members": [{"name": "a", "member": "value", "typename": "A_t"}],
                        },
                    ]
                },
                "a.ddd.json": component(
                    "A", declare("local", "X", typename="A_t", section=".small")
                ),
            },
        )
        assert checks(bag) == ["type-cycle"]

    def test_a_diamond_shaped_structure_still_gets_an_alignment_estimate(self, tree: Path) -> None:
        """Two members naming the same type are not the type nesting itself.

        The walk meets ``Inner_t`` a second time already seen on this path and simply does
        not follow it again - the way the type graph walks treat a diamond everywhere else -
        so the estimate still comes through, from the member DDD did look at. The section
        guarantees less than the ``uint64`` inside needs, so the estimate that came through
        is what the finding below says: an estimate the walk lost would report nothing.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "sections.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "sections.ddd.json": sections(section(".small", "read-write", 4)),
                "types.ddd.json": {
                    "types": [
                        {
                            "type": "struct",
                            "name": "Inner_t",
                            "members": [
                                {
                                    "name": "wide",
                                    "member": "value",
                                    "datatype": "uint64",
                                    "conversion": {},
                                }
                            ],
                        },
                        {
                            "type": "struct",
                            "name": "Outer_t",
                            "members": [
                                {"name": "first", "member": "value", "typename": "Inner_t"},
                                {"name": "second", "member": "value", "typename": "Inner_t"},
                            ],
                        },
                    ]
                },
                "a.ddd.json": component(
                    "A", declare("local", "X", typename="Outer_t", section=".small")
                ),
            },
        )
        assert checks(bag) == ["section-alignment"]
        assert "needs an alignment of 8" in messages(bag)

    @staticmethod
    def counting(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
        """The types the estimate is asked about, the types asked whether an external member lies
        under them, and the structures whose nested names are read through ``_nested_names``,
        each by name and in the order asked, from now on."""
        from ddd import analysis
        from ddd.analysis import _Analysis

        asked: dict[str, list[str]] = {"estimate": [], "external": [], "nesting": []}
        estimate = _Analysis._type_alignment
        external = _Analysis._reaches_external
        names = analysis._nested_names

        def estimated(self: Any, name: str, seen: set[str]) -> int | None:
            asked["estimate"].append(name)
            return estimate(self, name, seen)

        def reached(self: Any, name: str, seen: set[str]) -> bool:
            asked["external"].append(name)
            return external(self, name, seen)

        def read(entry: LoadedType) -> list[str]:
            asked["nesting"].append(entry.name)
            return names(entry)

        monkeypatch.setattr(_Analysis, "_type_alignment", estimated)
        monkeypatch.setattr(_Analysis, "_reaches_external", reached)
        monkeypatch.setattr(analysis, "_nested_names", read)
        return asked

    def test_a_placed_object_settles_its_type_graph_once(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A shared type is asked once whether it reaches an external member, not once a route.

        The estimate refuses to guess for a structure that reaches an external type, and asks that
        at every type it visits; the walk that answers keeps the answer of each type it walks.
        Three walks are counted, on ladders of two structures a rung, of three rungs, six and
        twelve: the estimate, in the types it visits; the question of whether an external type
        lies beneath a type, in the types it is asked of; and the walks that read a structure's
        nested names through ``_nested_names``, in the reads. For each, what the six rungs from
        six to twelve add is at most twice what the three from three to six add, and two more,
        as ``tests/test_structures.py`` has it of its diamond ladders: what a walk that remembers
        adds doubles exactly when the rungs added do, and the two are room for a question that
        one length asks and another does not. A walk that answers afresh each time, or an
        estimate that forgets where it has been, adds more with each rung than with the one
        before. No other walk is counted.

        The findings pinned below are the leaf cap refusing a ladder of thirty rungs of twenty,
        which the estimate still walks for the declaration the cap drops, so the test belongs
        with the placement checks that ask for the estimate.
        """
        asked = self.counting(monkeypatch)
        counted: dict[str, list[int]] = {walk: [] for walk in asked}
        for rungs in (3, 6, 12):
            for names in asked.values():
                names.clear()
            run_analysis(
                tree / f"ladder-{rungs}",
                {
                    "project.ddd.json": project(
                        "P", "sections.ddd.json", "types.ddd.json", "a.ddd.json"
                    ),
                    "sections.ddd.json": sections(section(".small", "read-write", 4)),
                    "types.ddd.json": {"types": wide_ladder(rungs, 2)},
                    "a.ddd.json": component(
                        "A", declare("local", "X", typename="T0_0_t", section=".small")
                    ),
                },
            )
            for walk, names in asked.items():
                counted[walk].append(len(names))
        for walk, (three, six, twelve) in counted.items():
            # Two more, for a question one length asks and another does not.
            assert twelve - six <= 2 * (six - three) + 2, f"{walk}: {counted[walk]}"

        _, bag = run_analysis(
            tree / "wide",
            {
                "project.ddd.json": project(
                    "P", "sections.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "sections.ddd.json": sections(section(".small", "read-write", 4)),
                "types.ddd.json": {"types": wide_ladder(30, 20)},
                "a.ddd.json": component(
                    "A", declare("local", "X", typename="T0_0_t", section=".small")
                ),
            },
        )
        # One per type of the innermost rung that crosses the cap; everything above it is
        # poisoned with that cause and says nothing more, the declaration included.
        assert checks(bag) == ["schema"] * 20
        assert "has 160000 leaves" in messages(bag)

    def test_a_consumer_stating_a_section_claims_storage_it_does_not_own(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "sections.ddd.json", "a.ddd.json", "b.ddd.json"),
                "sections.ddd.json": sections(section(".fast_ram")),
                "a.ddd.json": component("A", declare("output", "X", section=".fast_ram")),
                "b.ddd.json": component("B", declare("input", "X", section=".fast_ram")),
            },
        )
        assert checks(bag) == ["consumer-storage"]
        assert "the memory section is decided by the component that produces" in messages(bag)


class TestCalibrationDataBesideAMeasurement:
    """1:M8. A ``read-write`` section takes calibration data, or a measurement, and not both.

    The example templates define calibration data ``const`` and a measurement without it, and a
    compiler gives one section one kind of storage: gcc and clang refuse the two definitions in
    one section, a section type conflict, which the check used to leave to the compile of a
    generated file. The calibration object is refused at its ``section``, naming a measurement
    placed there, with a note at that placement.
    """

    RAM: ClassVar[dict[str, Any]] = section(".ram")
    FLASH: ClassVar[dict[str, Any]] = section(".flash", "read-only")

    def files(self, *declarations: dict[str, Any]) -> dict[str, Any]:
        return {
            "project.ddd.json": project("P", "sections.ddd.json", "a.ddd.json"),
            "sections.ddd.json": sections(self.RAM, self.FLASH),
            "a.ddd.json": component("A", *declarations),
        }

    def test_a_parameter_beside_a_measurement_is_refused_at_its_section(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            self.files(
                declare("local", "Count", "uint16", section=".ram"),
                declare("local", "Learned", "uint16", kind="parameter", init=1, section=".ram"),
            ),
        )
        assert checks(bag) == ["section-access"]
        # The loader resolves a file's path, which a location renders in the posix form on every
        # system: so is the path expected here.
        where = (tree / "a.ddd.json").resolve().as_posix()
        assert messages(bag).splitlines() == [
            f"{where}#component.interface[1].definition.section: "
            "error[section-access]: 'Learned' is calibration data, which the example templates "
            "define 'const', but '.ram' also holds the measurement 'Count', which they do not; "
            "gcc and clang refuse a const and a writable object in one section",
            f"    note: {where}#component.interface[0].definition.section: the measurement is "
            "placed here",
        ]

    @pytest.mark.parametrize(
        ("kind", "shape"),
        [
            ("parameter", {}),
            ("value_block", {"dimensions": [4]}),
            ("axis", {"size": 3, "init": [1, 2, 3]}),
        ],
    )
    def test_every_kind_of_calibration_data_is_refused(
        self, tree: Path, kind: str, shape: dict[str, Any]
    ) -> None:
        """Every kind but a measurement is generated ``const``, a table as much as a value."""
        _, bag = run_analysis(
            tree,
            self.files(
                declare("local", "Count", "uint16", section=".ram"),
                declare("local", "Cal", "uint16", kind=kind, section=".ram", **shape),
            ),
        )
        assert checks(bag) == ["section-access"]
        assert "'Cal' is calibration data" in messages(bag)

    def test_a_structured_parameter_is_calibration_data_too(self, tree: Path) -> None:
        """A structure is placed whole, and a structured parameter is one ``const`` object."""
        _, bag = run_analysis(
            tree,
            {
                **self.files(
                    declare("local", "Count", "uint16", section=".ram"),
                    declare("local", "Gains", typename="Gains_t", kind="parameter", section=".ram"),
                ),
                "project.ddd.json": project("P", "sections.ddd.json", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": {"types": [struct_type("Gains_t")]},
            },
        )
        assert checks(bag) == ["section-access"]
        assert "'Gains' is calibration data" in messages(bag)

    def test_it_is_the_calibration_object_whichever_is_declared_first(self, tree: Path) -> None:
        """Placed by two components, the parameter's first: the finding stays at the parameter."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "sections.ddd.json", "a.ddd.json", "b.ddd.json"),
                "sections.ddd.json": sections(self.RAM),
                "a.ddd.json": component(
                    "A", declare("local", "Learned", kind="parameter", init=1, section=".ram")
                ),
                "b.ddd.json": component("B", declare("local", "Count", section=".ram")),
            },
        )
        assert checks(bag) == ["section-access"]
        rendered = messages(bag)
        assert "a.ddd.json#component.interface[0].definition.section: error" in rendered
        assert "note: " in rendered
        assert "b.ddd.json#component.interface[0].definition.section: the measurement" in rendered

    def test_each_calibration_object_is_refused_naming_the_first_measurement_by_name(
        self, tree: Path
    ) -> None:
        """One finding a calibration object, each naming the measurement first by name, so that
        the order the files are read in decides nothing."""
        _, bag = run_analysis(
            tree,
            self.files(
                declare("local", "Zeta", section=".ram"),
                declare("local", "First", kind="parameter", init=1, section=".ram"),
                declare("local", "Alpha", section=".ram"),
                declare("local", "Second", kind="parameter", init=1, section=".ram"),
            ),
        )
        assert checks(bag) == ["section-access", "section-access"]
        rendered = messages(bag)
        assert "'First' is calibration data" in rendered
        assert "'Second' is calibration data" in rendered
        assert rendered.count("also holds the measurement 'Alpha'") == 2
        assert rendered.count("interface[2].definition.section: the measurement is placed") == 2

    @pytest.mark.parametrize("first", ["a.ddd.json", "b.ddd.json"])
    def test_the_note_is_at_the_writer_s_placement_whichever_file_is_read_first(
        self, tree: Path, first: str
    ) -> None:
        """A reader restating the writer's ``section`` is ``consumer-storage``, a claim that places
        nothing: the note is at the writer's placement, whichever of the two is read first."""
        files = (
            ["a.ddd.json", "b.ddd.json"] if first == "a.ddd.json" else ["b.ddd.json", "a.ddd.json"]
        )
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "sections.ddd.json", *files),
                "sections.ddd.json": sections(self.RAM),
                "a.ddd.json": component(
                    "A",
                    declare("output", "Count", section=".ram"),
                    declare("local", "Learned", kind="parameter", init=1, section=".ram"),
                ),
                "b.ddd.json": component("B", declare("input", "Count", section=".ram")),
            },
        )
        assert sorted(checks(bag)) == ["consumer-storage", "section-access"]
        rendered = messages(bag)
        assert "a.ddd.json#component.interface[0].definition.section: the measurement" in rendered
        assert "b.ddd.json#component.interface[0].definition.section: the measurement" not in (
            rendered
        )

    def test_a_reader_s_claim_alone_places_nothing(self, tree: Path) -> None:
        """The writer places its measurement nowhere and a reader states ``.ram`` for it: the
        claim is ``consumer-storage``, the object is not in ``.ram``, and the parameter there is
        alone in it - the generated c holds no conflict to refuse."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "sections.ddd.json", "a.ddd.json", "b.ddd.json"),
                "sections.ddd.json": sections(self.RAM),
                "a.ddd.json": component(
                    "A",
                    declare("output", "Count"),
                    declare("local", "Learned", kind="parameter", init=1, section=".ram"),
                ),
                "b.ddd.json": component("B", declare("input", "Count", section=".ram")),
            },
        )
        assert checks(bag) == ["consumer-storage"]

    def test_a_reader_restating_a_parameter_s_section_is_not_filed_again(self, tree: Path) -> None:
        """The parameter's writer places it beside a measurement, and its reader restates the
        claim: one ``section-access``, at the writer's, and the reader's ``consumer-storage``."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "sections.ddd.json", "a.ddd.json", "b.ddd.json"),
                "sections.ddd.json": sections(self.RAM),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Count", section=".ram"),
                    declare("output", "Learned", kind="parameter", init=1, section=".ram"),
                ),
                "b.ddd.json": component(
                    "B", declare("input", "Learned", kind="parameter", section=".ram")
                ),
            },
        )
        assert sorted(checks(bag)) == ["consumer-storage", "section-access"]
        assert "a.ddd.json#component.interface[1].definition.section: error[section-access]" in (
            messages(bag)
        )

    def test_two_writers_of_one_measurement_are_noted_at_the_first_read(self, tree: Path) -> None:
        """Two producers of one object are ``multiple-producers``; the note goes to the placement
        read first, a measurement being noted once."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "sections.ddd.json", "a.ddd.json", "b.ddd.json", "c.ddd.json"
                ),
                "sections.ddd.json": sections(self.RAM),
                "a.ddd.json": component(
                    "A",
                    declare("output", "Count", section=".ram"),
                    declare("local", "Learned", kind="parameter", init=1, section=".ram"),
                ),
                "b.ddd.json": component("B", declare("output", "Count", section=".ram")),
                "c.ddd.json": component("C", declare("input", "Count")),
            },
        )
        assert sorted(checks(bag)) == ["multiple-producers", "section-access"]
        rendered = messages(bag)
        assert "a.ddd.json#component.interface[0].definition.section: the measurement" in rendered
        assert "b.ddd.json#component.interface[0].definition.section: the measurement" not in (
            rendered
        )

    @pytest.mark.parametrize(
        "declarations",
        [
            [("Count", "measurement"), ("Speed", "measurement")],
            [("Learned", "parameter"), ("Gain", "parameter")],
        ],
        ids=["measurements", "calibration data"],
    )
    def test_a_section_holding_one_of_the_two_is_clean(
        self, tree: Path, declarations: list[tuple[str, str]]
    ) -> None:
        """A mirrored calibration - ``const`` data in RAM - and RAM of measurements alike."""
        stated = [
            declare("local", name, kind=kind, section=".ram")
            if kind == "measurement"
            else declare("local", name, kind=kind, init=1, section=".ram")
            for name, kind in declarations
        ]
        _, bag = run_analysis(tree, self.files(*stated))
        assert checks(bag) == []

    def test_the_two_in_two_sections_are_clean(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                **self.files(
                    declare("local", "Count", section=".ram"),
                    declare("local", "Learned", kind="parameter", init=1, section=".cal_ram"),
                ),
                "sections.ddd.json": sections(self.RAM, section(".cal_ram")),
            },
        )
        assert checks(bag) == []

    def test_in_a_read_only_section_the_measurement_is_the_finding(self, tree: Path) -> None:
        """A read-only section is the calibration object's to take, and the measurement there is
        refused for the section it is in, as ever; the parameter is not refused beside it."""
        _, bag = run_analysis(
            tree,
            self.files(
                declare("local", "Count", section=".flash"),
                declare("local", "Learned", kind="parameter", init=1, section=".flash"),
            ),
        )
        assert checks(bag) == ["section-access"]
        assert "'Count' is a measurement, which the software writes, but '.flash' is read-only" in (
            messages(bag)
        )

    def test_an_object_declared_as_both_kinds_is_not_named_against_itself(self, tree: Path) -> None:
        """A writer's measurement and a reader's parameter of one name are other findings'; the
        reader's copy is no calibration object beside a measurement of its own name."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "sections.ddd.json", "a.ddd.json", "b.ddd.json"),
                "sections.ddd.json": sections(self.RAM),
                "a.ddd.json": component("A", declare("output", "X", section=".ram")),
                "b.ddd.json": component(
                    "B", declare("input", "X", kind="parameter", section=".ram")
                ),
            },
        )
        assert "section-access" not in checks(bag)
        assert "definition-mismatch" in checks(bag)

    def test_the_compiler_refuses_what_the_check_refuses(self, tree: Path) -> None:
        """The rule's premise, held by the compiler the suite builds with: a run relaxing the check
        generates a ``ddd_globals.c`` that gcc refuses, and the two in two sections compile."""
        files = self.files(
            declare("local", "Count", "uint16", section=".ram"),
            declare("local", "Learned", "uint16", kind="parameter", init=1, section=".ram"),
        )
        for placed, refused in ((".ram", True), (".cal_ram", False)):
            files["a.ddd.json"]["component"]["interface"][1]["definition"]["section"] = placed
            files["sections.ddd.json"] = sections(self.RAM, section(".cal_ram"))
            dictionary, bag = run_analysis(
                tree / placed, files, severities=["section-access=ignore"]
            )
            assert dictionary is not None, messages(bag)
            directory = tree / placed / "gen"
            directory.mkdir()
            for generated in render_files(dictionary, directory):
                (directory / generated.path.name).write_text(generated.content, encoding="utf-8")
            done = compiled(directory, '#include "ddd_globals.c"\n')
            assert ("section type conflict" in done.stderr) is refused, done.stderr
            assert (done.returncode != 0) is refused


class TestPlacementReachesTheOutputs:
    def project_files(self) -> dict[str, Any]:
        return {
            "project.ddd.json": project("P", "sections.ddd.json", "a.ddd.json"),
            "sections.ddd.json": sections(section(".fast_ram", "read-write", 8)),
            "a.ddd.json": component(
                "A",
                declare("local", "Wide", datatype="uint64", section=".fast_ram"),
                declare("local", "Narrow", datatype="uint8", section=".fast_ram"),
                declare("local", "Unplaced", datatype="uint8"),
            ),
        }

    def test_the_dictionary_records_the_section(self, tree: Path) -> None:
        dictionary, bag = run_analysis(tree, self.project_files())
        assert dictionary is not None, [d.render() for d in bag]
        by_name = {entry.name: entry.section for entry in dictionary.objects}
        assert by_name == {"Wide": ".fast_ram", "Narrow": ".fast_ram", "Unplaced": None}

    def test_the_generated_definition_carries_the_attribute(self, tree: Path) -> None:
        dictionary, _ = run_analysis(tree, self.project_files())
        assert dictionary is not None
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        source = files["ddd_globals.c"]
        assert 'uint64_t Wide __attribute__((section(".fast_ram")));' in source
        assert "uint8_t Unplaced;" in source

    def test_the_template_model_groups_per_section_strictest_first(self, tree: Path) -> None:
        from ddd.backends import COptions
        from ddd.backends.c.model import build_code_model

        dictionary, _ = run_analysis(tree, self.project_files())
        assert dictionary is not None
        model = build_code_model(dictionary, COptions(), "test")
        (group,) = model.sections
        assert group.name == ".fast_ram"
        assert [view.name for view in group.objects] == ["Wide", "Narrow"]

    def test_a_placed_object_is_in_its_component_group_as_well(self, tree: Path) -> None:
        """What the templates page says: a template that defined every object of both lists
        would define a placed one twice, and an unplaced one only once."""
        from ddd.backends import COptions
        from ddd.backends.c.model import build_code_model

        dictionary, _ = run_analysis(tree, self.project_files())
        assert dictionary is not None
        model = build_code_model(dictionary, COptions(), "test")
        (group,) = model.sections
        defined = [view.name for owner in model.groups for view in owner.variables]
        assert {view.name for view in group.objects} <= set(defined)
        assert "Unplaced" in defined
        assert "Unplaced" not in {view.name for view in group.objects}

    @pytest.mark.parametrize(
        ("members", "datatype", "order"),
        [
            pytest.param("bytes", "uint16", ["Beta", "Alpha"], id="bytes-and-two"),
            pytest.param("external", "uint8", ["Alpha", "Beta"], id="external-and-a-byte"),
            pytest.param("external", "uint16", ["Beta", "Alpha"], id="external-and-two"),
        ],
    )
    def test_a_structure_with_nothing_to_align_is_placed_as_a_byte_would_be(
        self, tree: Path, members: str, datatype: str, order: list[str]
    ) -> None:
        """A structure of single bytes, and one whose members are all external, are placed by
        an alignment of one: after an object of two bytes, and by name beside one of one."""
        from ddd.backends import COptions
        from ddd.backends.c.model import build_code_model

        member = (
            value_member("byte", "uint8")
            if members == "bytes"
            else value_member("handle", typename="Handle_t")
        )
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "sections.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "sections.ddd.json": sections(section(".fast_ram", "read-write", 8)),
                "types.ddd.json": types(
                    {"type": "external", "name": "Handle_t", "header": "drv.h"},
                    struct_type("Packed_t", member),
                ),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Alpha", typename="Packed_t", section=".fast_ram"),
                    declare("local", "Beta", datatype=datatype, section=".fast_ram"),
                ),
            },
        )
        assert dictionary is not None, [d.render() for d in bag]
        (group,) = build_code_model(dictionary, COptions(), "test").sections
        assert [view.name for view in group.objects] == order

    def test_a_placed_structure_joins_its_section_group(self, tree: Path) -> None:
        """Where an object stands in its group is its alignment, the strictest first, and a
        structure's is its strictest member's. In ``Mixed_t`` that member holds a value and in
        ``Nest_t`` it is itself a structure, in each neither the first member nor the last,
        which tells it from either. The members of ``Quad_t`` add up to more than those of
        ``Mixed_t``, at a lesser alignment, which tells the alignment from the sum of the
        members' sizes. The names run against the alignments, but for ``Atlas`` and ``Bravo``,
        of one alignment, which stand by name: ``Atlas`` is declared after ``Bravo`` and, an
        instance of a structure, reaches the sort after every object that is not one, so that
        only the name puts it first."""
        from ddd.backends import COptions
        from ddd.backends.c.model import build_code_model

        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "sections.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "sections.ddd.json": sections(section(".fast_ram", "read-write", 8)),
                "types.ddd.json": types(
                    struct_type("Byte_t", value_member("byte", "uint8")),
                    struct_type("Wide_t", value_member("wide", "uint64")),
                    struct_type(
                        "Mixed_t",
                        value_member("tag", "uint8"),
                        value_member("count", "uint32"),
                        value_member("level", "uint16"),
                    ),
                    struct_type(
                        "Nest_t",
                        value_member("first", typename="Byte_t"),
                        value_member("wide", typename="Wide_t"),
                        value_member("last", typename="Byte_t"),
                    ),
                    struct_type(
                        "Quad_t",
                        value_member("a", "uint16"),
                        value_member("b", "uint16"),
                        value_member("c", "uint16"),
                        value_member("d", "uint16"),
                    ),
                ),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Alpha", datatype="uint8", section=".fast_ram"),
                    declare("local", "Bravo", datatype="uint16", section=".fast_ram"),
                    declare("local", "Charlie", typename="Mixed_t", section=".fast_ram"),
                    declare("local", "Delta", typename="Nest_t", section=".fast_ram"),
                    declare("local", "Atlas", typename="Quad_t", section=".fast_ram"),
                ),
            },
        )
        assert dictionary is not None, [d.render() for d in bag]
        assert checks(bag) == []
        model = build_code_model(dictionary, COptions(), "test")
        (group,) = model.sections
        assert [view.name for view in group.objects] == [
            "Delta",
            "Charlie",
            "Atlas",
            "Bravo",
            "Alpha",
        ]

    def test_the_sections_follow_their_names(self, tree: Path) -> None:
        """A template walking ``model.sections`` meets them in the order of their names. The
        sections file declares them in another order, and the objects, taken by their names,
        reach them in a third."""
        from ddd.backends import COptions
        from ddd.backends.c.model import build_code_model

        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "sections.ddd.json", "a.ddd.json"),
                "sections.ddd.json": sections(
                    section(".gamma_ram"), section(".alpha_ram"), section(".beta_ram")
                ),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Able", datatype="uint8", section=".beta_ram"),
                    declare("local", "Baker", datatype="uint8", section=".gamma_ram"),
                    declare("local", "Charlie", datatype="uint8", section=".alpha_ram"),
                ),
            },
        )
        assert dictionary is not None, [d.render() for d in bag]
        assert checks(bag) == []
        model = build_code_model(dictionary, COptions(), "test")
        assert [group.name for group in model.sections] == [".alpha_ram", ".beta_ram", ".gamma_ram"]

    def test_a_moved_object_is_a_storage_change_between_deliveries(self, tree: Path) -> None:
        from ddd.compare import compare

        before, _ = run_analysis(tree, self.project_files())
        files = self.project_files()
        del files["a.ddd.json"]["component"]["interface"][1]["definition"]["section"]
        after, _ = run_analysis(tree, files, root="project.ddd.json")
        assert before is not None and after is not None
        bag = DiagnosticBag()
        compare(before, after, bag)
        assert "changed-storage" in checks(bag)
        assert "section" in messages(bag)


class TestSectionSpelling:
    def test_a_name_that_would_end_a_c_string_literal_is_refused(self) -> None:
        """The name is spliced into ``__attribute__((section("...")))`` by the templates."""
        with pytest.raises(ValidationError):
            SectionsFile.model_validate(sections(section('.calib")x')))

    def test_a_name_with_a_dollar_or_a_dot_is_a_section_name(self) -> None:
        parsed = SectionsFile.model_validate(sections(section(".CRT$XCU")))
        assert [entry.section for entry in parsed.sections] == [".CRT$XCU"]

    def test_a_definition_naming_a_section_is_held_to_the_same_spelling(self) -> None:
        from ddd.models import ComponentFile

        with pytest.raises(ValidationError):
            ComponentFile.model_validate(component("A", declare("local", "X", section='.x"')))
