"""A project's types as the Types tab shows them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import (
    component,
    declare,
    project,
    scalar_type,
    struct_type,
    types,
    value_member,
    write_tree,
)
from ddd.diagnostics import CHECKS, Diagnostic, DiagnosticBag, Location, Severity
from ddd.findings_by_file import FindingsByFile
from ddd.loading import load_workspace
from ddd.lsp.navigation import Index, Site, index
from ddd.project_types import (
    REPEATED,
    dimension_texts,
    fixed_by,
    kind_of,
    listed_kind,
    located_in_type,
    members_of,
    row_of,
    type_findings,
    type_rows,
    uses_of,
)
from ddd.ranges import Document

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def _finding(check: str, pointer: str) -> Diagnostic:
    return Diagnostic(check, Severity.ERROR, "message", Location(Path(), pointer))


class Unwalked(FindingsByFile):
    """Findings a table may ask file by file and never walk whole."""

    def __iter__(self):
        raise AssertionError("every finding was walked, where a row asks only its own file's")


@pytest.fixture
def built() -> Index:
    return index(load_workspace(EXAMPLES / "structures" / "project.ddd.json", DiagnosticBag()))


@pytest.fixture
def demo() -> Index:
    return index(load_workspace(EXAMPLES / "demo" / "demo.ddd.json", DiagnosticBag()))


@pytest.fixture
def cache() -> dict[Path, Document]:
    return {}


class TestRows:
    def test_every_type_is_a_row_with_its_kind_and_description(self, built, cache) -> None:
        rows = {row.name: row for row in type_rows(built, FindingsByFile(()), cache)}
        assert [row.name for row in type_rows(built, FindingsByFile(()), cache)] == sorted(rows)
        assert (rows["Temperature_t"].kind, rows["Temperature_t"].uses) == ("scalar", 3)
        assert rows["Temperature_t"].description.startswith("A temperature as every component")
        assert rows["DriverStatus_t"].kind == "external"
        assert rows["Sample_t"].kind == "struct"

    def test_the_uses_are_counted_as_the_index_recorded_them(self, built, cache) -> None:
        # Measured against examples/structures as it stands: every type there is named at least
        # once, and Sensor_t twice - by the component that produces Inlet and the one that reads
        # it. A test asserting a type nothing names belongs to a project built for it, below.
        rows = {row.name: row.uses for row in type_rows(built, FindingsByFile(()), cache)}
        assert rows == {
            "DriverStatus_t": 1,
            "Sample_t": 1,
            "SensorCal_t": 1,
            "Sensor_t": 2,
            "Status_t": 1,
            "Temperature_t": 3,
        }

    def test_a_findings_count_is_the_type_s_own(self, built, cache, tmp_path) -> None:
        # A unit no vocabulary lists, stated by the scalar type: one finding, inside its entry.
        findings = [
            (site.path, _finding("unknown-unit", site.pointer + ".unit"))
            for name, site in built.types.items()
            if name == "Temperature_t"
        ]
        rows = {row.name: row for row in type_rows(built, FindingsByFile(findings), cache)}
        assert rows["Temperature_t"].findings == 1
        assert rows["Sample_t"].findings == 0

    def test_row_of_answers_the_one_row_type_rows_would(self, built, cache) -> None:
        # `_type` pulls a single row through `row_of` rather than `type_rows`' whole table; the
        # two must still agree; a type the finding is inside and one it is not, so both of
        # `located_in_type`'s outcomes are exercised on this path too.
        findings = [
            (site.path, _finding("unknown-unit", site.pointer + ".unit"))
            for name, site in built.types.items()
            if name == "Temperature_t"
        ]
        rows = {row.name: row for row in type_rows(built, FindingsByFile(findings), cache)}
        assert (
            row_of(built, "Temperature_t", FindingsByFile(findings), cache) == rows["Temperature_t"]
        )
        assert row_of(built, "Sample_t", FindingsByFile(findings), cache) == rows["Sample_t"]

    def test_a_finding_on_a_file_two_types_share_counts_on_its_own_row_only(
        self, built, cache
    ) -> None:
        # examples/structures declares every type in one file, so each row's candidates are the
        # findings of that file - both of these - and only its own entry's count.
        temperature, sample = built.types["Temperature_t"], built.types["Sample_t"]
        assert temperature.path == sample.path
        findings = FindingsByFile(
            [
                (sample.path, _finding("type-kind", f"{sample.pointer}.members[1]")),
                (temperature.path, _finding("unknown-unit", f"{temperature.pointer}.unit")),
            ]
        )
        rows = {row.name: row.findings for row in type_rows(built, findings, cache)}
        assert rows == {name: int(name in ("Temperature_t", "Sample_t")) for name in built.types}
        assert row_of(built, "Temperature_t", findings, cache).findings == 1
        assert row_of(built, "Sample_t", findings, cache).findings == 1
        assert row_of(built, "Sensor_t", findings, cache).findings == 0

    def test_a_row_asks_its_own_file_and_never_walks_every_finding(self, built, cache) -> None:
        # A row asks the findings of its own entry's file, and walks none of the others: a
        # finding shown on another file cannot be filed inside the type's entry.
        temperature = built.types["Temperature_t"]
        findings = Unwalked(
            [(temperature.path, _finding("unknown-unit", f"{temperature.pointer}.unit"))]
        )
        rows = {row.name: row.findings for row in type_rows(built, findings, cache)}
        assert rows["Temperature_t"] == 1
        assert row_of(built, "Temperature_t", findings, cache).findings == 1

    def test_a_finding_elsewhere_or_on_no_type_locates_nothing(self, built) -> None:
        # `type_rows` only ever asks about a finding already paired with the type's own file,
        # so a mismatch is exercised directly here rather than through it.
        temperature = built.types["Temperature_t"]
        elsewhere = EXAMPLES / "structures" / "sensing.ddd.json"
        finding = _finding("unknown-unit", f"{temperature.pointer}.unit")
        assert not located_in_type(built, "Temperature_t", elsewhere, finding)
        assert not located_in_type(built, "Nothing_t", temperature.path, finding)

    def test_a_finding_under_an_element_belongs_to_the_type_that_holds_it_and_to_no_other(
        self, tmp_path
    ) -> None:
        # Types one and ten of a file share a prefix, and a finding filed under an element of
        # what one of them holds - a member, an enumerator - is that type's alone.
        file = tmp_path / "types.ddd.json"
        built = Index()
        built.types["First_t"] = Site(file, "types[1]")
        built.types["Tenth_t"] = Site(file, "types[10]")

        def owners(pointer: str) -> list[str]:
            return [
                name
                for name in built.types
                if located_in_type(built, name, file, _finding("type-kind", pointer))
            ]

        assert owners("types[10].members[2].name") == ["Tenth_t"]
        assert owners("types[1].members[2].name") == ["First_t"]
        assert owners("types[10].members[2]") == ["Tenth_t"]
        # A type is an object, so DDD files nothing under one by `[`: only this pointer holds it.
        assert owners("types[10][3]") == ["Tenth_t"]
        assert owners("types[1]") == ["First_t"]
        assert owners("types[10]") == ["Tenth_t"]

    def test_a_finding_with_no_location_locates_nothing(self, built) -> None:
        # A check about the project rather than a place in a file files no location at all - a
        # real input, unlike the mismatches above, and one this suite otherwise never hands
        # `located_in_type`, so its `location is None` arm goes untested by everything else here.
        temperature = built.types["Temperature_t"]
        finding = Diagnostic("missing-producer", Severity.ERROR, "message")
        assert not located_in_type(built, "Temperature_t", temperature.path, finding)


def _repeating(
    file: Path, pointer: str, first: Path, there: str, check: str = REPEATED
) -> Diagnostic:
    """The loader's refusal of a later entry repeating a type's name: at that entry, with a note
    naming the first, as ``ddd.loading`` files ``duplicate-type``."""
    return Diagnostic(
        check,
        Severity.ERROR,
        "is already declared",
        Location(file, pointer),
        notes=(("first declared here", Location(first, there)),),
    )


class TestTheKindATypeIsListedWith:
    """What a component's table asks of the type a declaration names, to tell a number from a
    structure: the Types tab's own word for it."""

    def test_it_is_the_kind_its_row_lists(self, built, cache) -> None:
        rows = {row.name: row.kind for row in type_rows(built, FindingsByFile(()), cache)}
        assert {name: listed_kind(built, name, cache) for name in rows} == rows
        assert set(rows.values()) == {"scalar", "external", "struct"}

    def test_a_name_no_type_holds_is_listed_with_none(self, built, cache) -> None:
        assert listed_kind(built, "Nothing_t", cache) == ""

    def test_a_type_whose_place_holds_another_now_is_listed_with_none(
        self, tmp_path, cache
    ) -> None:
        """The structure taken out from above the scalar type: the place recorded for the
        structure holds the scalar type until the analysis reads the file again, whose kind is
        not the structure's, and the scalar type's own place holds nothing."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "types.ddd.json"),
                "types.ddd.json": types(struct_type("S_t"), scalar_type("Speed_t")),
            },
        )
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        write_tree(tmp_path, {"types.ddd.json": types(scalar_type("Speed_t"))})
        assert kind_of(built, "S_t", cache) == "scalar"
        assert (listed_kind(built, "S_t", cache), listed_kind(built, "Speed_t", cache)) == ("", "")

    def test_a_dimension_is_spelled_as_text_and_what_is_no_list_as_none(self) -> None:
        assert dimension_texts([4, "N"]) == ("4", "N")
        assert dimension_texts("4") == dimension_texts(None) == ()


class TestATypeDeclaredTwice:
    """14:M8. A type repeated in a second file is refused at the later entry, of which the
    analysis keeps nothing, with a note naming the first, and the finding is filed at both: the
    later entry and the first's own record. The later copy led to the type's panel, which listed
    the other alone, and its row counted one of the two."""

    def test_the_later_entry_s_copy_is_the_first_entry_s_by_its_note(self, built) -> None:
        temperature = built.types["Temperature_t"]
        elsewhere = EXAMPLES / "structures" / "sensing.ddd.json"
        for pointer in ("types[0]", "component.types[0]"):
            later = _repeating(elsewhere, pointer, temperature.path, temperature.pointer)
            assert located_in_type(built, "Temperature_t", elsewhere, later)
            assert not located_in_type(built, "Sample_t", elsewhere, later)

    def test_a_note_naming_the_type_makes_no_other_finding_its_own(self, built) -> None:
        """The repetition alone, naming that type's record: another check pointing at it by a
        note is the finding of where it is filed, and a repetition naming another place, or the
        same place of another file, names another type."""
        temperature = built.types["Temperature_t"]
        elsewhere = EXAMPLES / "structures" / "sensing.ddd.json"
        pointing = _repeating(
            elsewhere, "types[0]", temperature.path, temperature.pointer, "type-kind"
        )
        assert not located_in_type(built, "Temperature_t", elsewhere, pointing)
        another_place = _repeating(elsewhere, "types[0]", temperature.path, "types[99]")
        assert not located_in_type(built, "Temperature_t", elsewhere, another_place)
        another_file = _repeating(temperature.path, "types[99]", elsewhere, temperature.pointer)
        assert not located_in_type(built, "Temperature_t", temperature.path, another_file)

    def test_a_row_counts_both_copies_asking_only_the_files_they_are_on(self, built, cache) -> None:
        """In the order given, the later copy found by the record its note names rather than by
        walking every finding (:meth:`FindingsByFile.noting`), and the table's row and the one
        row alike."""
        temperature = built.types["Temperature_t"]
        elsewhere = EXAMPLES / "structures" / "sensing.ddd.json"
        mirror = Diagnostic(
            REPEATED,
            Severity.ERROR,
            "is already declared",
            Location(temperature.path, temperature.pointer),
        )
        later = _repeating(elsewhere, "types[0]", temperature.path, temperature.pointer)
        findings = Unwalked([(temperature.path, mirror), (elsewhere, later)])
        assert type_findings(built, "Temperature_t", findings) == [
            (temperature.path, mirror),
            (elsewhere, later),
        ]
        rows = {row.name: row.findings for row in type_rows(built, findings, cache)}
        assert (rows["Temperature_t"], rows["Sample_t"]) == (2, 0)
        assert row_of(built, "Temperature_t", findings, cache).findings == 2

    def test_the_check_is_the_one_the_loader_files_a_repeated_type_under(self) -> None:
        assert (REPEATED, REPEATED in CHECKS) == ("duplicate-type", True)


class TestUses:
    def test_a_declaration_naming_a_type_comes_with_its_component_and_role(self, built, cache):
        # Both declarations of one variable name Sensor_t, so the panel lists two uses of the
        # same name: keyed by name alone, one would swallow the other.
        assert [
            (use.kind, use.name, use.component, use.role)
            for use in uses_of(built, "Sensor_t", cache)
        ] == [
            ("variable", "Inlet", "Sensing", "produces"),
            ("variable", "Inlet", "Monitoring", "reads"),
        ]

    def test_a_member_nesting_a_type_is_named_by_its_structure_and_member(self, built, cache):
        assert [
            (use.kind, use.name, use.component, use.role)
            for use in uses_of(built, "Temperature_t", cache)
        ] == [
            ("member", "Sample_t.value", None, None),
            ("member", "SensorCal_t.warnLimit", None, None),
            ("member", "Sensor_t.history", None, None),
        ]

    def test_a_member_of_a_component_s_own_type_is_named_too(self, demo, cache) -> None:
        # A component may declare its own types inline, at `component.types[i]` rather than a
        # types file's `types[i]`; examples/demo's SensorHub nests DriverState_t inside the
        # struct it declares alongside its interface, so the member-use address has that prefix.
        # Measured, not guessed: the actual site is
        # `component.types[1].members[0].typename` in sensor_hub.ddd.json.
        uses = uses_of(demo, "DriverState_t", cache)
        assert [(use.kind, use.name, use.component, use.role) for use in uses] == [
            ("member", "SensorDiagnosis_t.driver", None, None)
        ]
        # The row's own count is read straight from the index and must agree with what this
        # lists, or the panel shows one place and lists none.
        rows = {row.name: row for row in type_rows(demo, FindingsByFile(()), cache)}
        assert rows["DriverState_t"].uses == len(uses)

    def test_a_name_no_type_holds_has_no_uses_and_states_nothing(self, built, cache) -> None:
        assert uses_of(built, "Nothing_t", cache) == ()
        assert fixed_by(built, "Nothing_t", cache) == {}
        assert members_of(built, "Nothing_t", cache) == ()
        assert kind_of(built, "Nothing_t", cache) == ""

    def test_a_type_s_kind_is_what_its_own_entry_says(self, built, cache) -> None:
        assert kind_of(built, "Temperature_t", cache) == "scalar"
        assert kind_of(built, "DriverStatus_t", cache) == "external"
        assert kind_of(built, "Sensor_t", cache) == "struct"

    def test_a_type_nothing_names_counts_no_uses(self, tmp_path, cache) -> None:
        # Its own project, because every type of examples/structures is named by something.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "types.ddd.json"),
                "types.ddd.json": types(scalar_type("Spare_t", unit="rpm")),
            },
        )
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        assert [(row.name, row.uses) for row in type_rows(built, FindingsByFile(()), cache)] == [
            ("Spare_t", 0)
        ]

    def test_a_member_whose_own_name_has_drifted_is_not_a_use(self, tmp_path, cache) -> None:
        # A member whose `name` a later edit dropped and a structure whose `name` a later edit
        # dropped are two different drifts; this is the member's own, so it writes its json by
        # hand rather than asking a builder to omit a key it always fills in.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "types.ddd.json"),
                "types.ddd.json": types(
                    scalar_type("Leaf_t"),
                    struct_type("Holder_t", value_member("field", typename="Leaf_t")),
                ),
            },
        )
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        write_tree(
            tmp_path,
            {
                "types.ddd.json": types(
                    scalar_type("Leaf_t"),
                    {
                        "type": "struct",
                        "name": "Holder_t",
                        "members": [{"member": "value", "typename": "Leaf_t"}],
                    },
                )
            },
        )
        assert uses_of(built, "Leaf_t", cache) == ()

    def test_a_structure_whose_own_name_has_drifted_is_not_a_use(self, tmp_path, cache) -> None:
        # The structure's own drift, as distinct from the member's above.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "types.ddd.json"),
                "types.ddd.json": types(
                    scalar_type("Leaf_t"),
                    struct_type("Holder_t", value_member("field", typename="Leaf_t")),
                ),
            },
        )
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        write_tree(
            tmp_path,
            {
                "types.ddd.json": types(
                    scalar_type("Leaf_t"),
                    {"type": "struct", "members": [value_member("field", typename="Leaf_t")]},
                )
            },
        )
        assert uses_of(built, "Leaf_t", cache) == ()

    def test_a_declaration_whose_own_name_has_drifted_is_not_a_use(self, tmp_path, cache) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "types.ddd.json", "c.ddd.json"),
                "types.ddd.json": types(scalar_type("Leaf_t")),
                "c.ddd.json": component("C", declare("output", "Var", typename="Leaf_t")),
            },
        )
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        write_tree(
            tmp_path,
            {
                "c.ddd.json": {
                    "component": {
                        "name": "C",
                        "interface": [{"scope": "output", "definition": {"typename": "Leaf_t"}}],
                    }
                }
            },
        )
        assert uses_of(built, "Leaf_t", cache) == ()

    def test_a_declaration_renamed_since_is_not_a_use(self, tmp_path, cache) -> None:
        # The name at the recorded site now belongs to nobody the index ever declared, rather
        # than to nobody at all: a different drift than the declaration losing its name above.
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "types.ddd.json", "c.ddd.json"),
                "types.ddd.json": types(scalar_type("Leaf_t")),
                "c.ddd.json": component("C", declare("output", "Var", typename="Leaf_t")),
            },
        )
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        write_tree(
            tmp_path,
            {"c.ddd.json": component("C", declare("output", "Renamed", typename="Leaf_t"))},
        )
        assert uses_of(built, "Leaf_t", cache) == ()


class TestWhatATypeStates:
    def test_a_scalar_states_its_datatype_unit_conversion_and_limits(self, built, cache) -> None:
        stated = fixed_by(built, "Temperature_t", cache)
        assert stated["datatype"] == '"uint16"'
        assert stated["unit"] == '"degC"'
        assert json.loads(stated["conversion"]) == {"factor": 0.1, "offset": -40}
        assert json.loads(stated["limits"]) == {"min": -40, "max": 150}

    def test_a_scalar_states_its_keys_as_its_author_wrote_them(self, tmp_path, cache) -> None:
        """The json text of each key is the text of the file: the unit's characters and the
        numbers' spellings arrive as written."""
        (tmp_path / "p.ddd.json").write_text(
            json.dumps({"project": {"name": "P", "includes": ["t.ddd.json"]}}), encoding="utf-8"
        )
        (tmp_path / "t.ddd.json").write_text(
            '{"types": [{"type": "scalar", "name": "Temp_t", "datatype": "sint16", '
            '"unit": "\N{DEGREE SIGN}C", '
            '"conversion": {"kind": "linear", "factor": 1e-1, "offset": 0}, '
            '"limits": {"min": -4.0e1, "max": 1.5e2}}]}',
            encoding="utf-8",
        )
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        assert fixed_by(built, "Temp_t", cache) == {
            "datatype": '"sint16"',
            "unit": '"\N{DEGREE SIGN}C"',
            "conversion": '{"kind": "linear", "factor": 1e-1, "offset": 0}',
            "limits": '{"min": -4.0e1, "max": 1.5e2}',
        }

    def test_an_external_states_its_header_and_no_datatype(self, built, cache) -> None:
        stated = fixed_by(built, "DriverStatus_t", cache)
        assert stated["header"] == '"driver_status.h"'
        assert "datatype" not in stated

    def test_a_structure_states_only_its_description(self, built, cache) -> None:
        assert set(fixed_by(built, "Sample_t", cache)) == {"description"}

    def test_a_structure_s_members_are_listed_in_the_file_s_order(self, built, cache) -> None:
        members = members_of(built, "Sensor_t", cache)
        assert [member["name"] for member in members] == ["latest", "status", "driver", "history"]
        assert members[0]["typename"] == "Sample_t"
        assert members[3]["dimensions"] == ("8",)
        assert members_of(built, "Temperature_t", cache) == ()


class TestAMemberAsSaved:
    def test_a_member_is_read_by_what_each_key_is_answered_as(self, tmp_path: Path) -> None:
        """Every key of a member is answered, its own where it holds what the reply wants and
        otherwise the empty reading: no key raises, and none is left out. The file is saved after
        the analysis read it, as a person typing into it saves it."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "types.ddd.json"),
                "types.ddd.json": types(struct_type("S_t", value_member("a", unit="rpm"))),
            },
        )
        built = index(load_workspace(tmp_path / "p.ddd.json", DiagnosticBag()))
        saved = json.loads((tmp_path / "types.ddd.json").read_text(encoding="utf-8"))
        saved["types"][0]["members"] = [
            {"member": True, "bits": True, "dimensions": "2"},
            {"name": "a", "member": "bits", "bits": 3, "dimensions": [2, "N"]},
            {"name": "b", "typename": "T_t", "datatype": "uint8", "unit": "rpm"},
            7,
        ]
        (tmp_path / "types.ddd.json").write_text(json.dumps(saved), encoding="utf-8")
        assert members_of(built, "S_t", {}) == (
            {
                "name": "",
                "member": "value",
                "typename": None,
                "datatype": None,
                "unit": None,
                "bits": None,
                "dimensions": (),
            },
            {
                "name": "a",
                "member": "bits",
                "typename": None,
                "datatype": None,
                "unit": None,
                "bits": 3,
                "dimensions": ("2", "N"),
            },
            {
                "name": "b",
                "member": "value",
                "typename": "T_t",
                "datatype": "uint8",
                "unit": "rpm",
                "bits": None,
                "dimensions": (),
            },
        )
