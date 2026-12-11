"""Tests for the generated a2l file."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from conftest import (
    component,
    declare,
    project,
    render_files,
    run_analysis,
    struct_type,
    types,
    value_member,
)
from ddd.backends import (
    A2lBackend,
    A2lOptions,
    ByteOrder,
    ModuleFragment,
    conditional_objects,
    dragged_with,
    load_module_fragment,
    render,
    write,
)
from ddd.backends.a2l.model import a2l_string
from ddd.deliveries import load_dictionary
from ddd.diagnostics import DiagnosticBag


def a2l(tree: Path, *declarations: dict[str, Any], **options: Any) -> str:
    files = {
        "project.ddd.json": project("Device", "a.ddd.json"),
        "a.ddd.json": component("A", *declarations, description="a component"),
    }
    dictionary, bag = run_analysis(tree, files)
    assert dictionary is not None, [d.render() for d in bag]
    rendered = render_files(dictionary, tree / "gen", **options)
    content = next(file.content for file in rendered if file.path.name == "Device.a2l")
    return content


class TestStructure:
    def test_skeleton(self, tree: Path) -> None:
        content = a2l(tree, declare("local", "X"))
        assert "ASAP2_VERSION 1 61" in content
        assert "/begin PROJECT Device" in content
        assert "/begin MODULE Device" in content
        assert content.rstrip().endswith("/end PROJECT")
        assert content.count("/begin") == content.count("/end")

    def test_byte_order(self, tree: Path) -> None:
        assert "BYTE_ORDER MSB_LAST" in a2l(tree, declare("local", "X"))
        assert "BYTE_ORDER MSB_FIRST" in a2l(tree, declare("local", "X"), byte_order=ByteOrder.BIG)

    def test_component_group(self, tree: Path) -> None:
        content = a2l(tree, declare("local", "X"))
        assert '/begin GROUP A "a component"' in content
        assert "ROOT" in content
        assert "/begin REF_MEASUREMENT\n        X\n      /end REF_MEASUREMENT" in content


class TestMeasurements:
    def test_plain_measurement(self, tree: Path) -> None:
        content = a2l(tree, declare("local", "X", "uint16", description="a signal"))
        assert '/begin MEASUREMENT X "a signal"' in content
        assert "UWORD NO_COMPU_METHOD 0 0 0 65535" in content
        assert "ECU_ADDRESS 0x00000000" in content
        assert 'SYMBOL_LINK "X" 0' in content

    def test_matrix_dim_lists_the_fastest_index_first(self, tree: Path) -> None:
        """``uint16_t X[2][3]`` is three columns per row, and a2l names that dimension first.

        Emitting the c order would describe the transposed object, and a calibration tool
        computing ``x + y * xDim`` would then read and write the wrong element.
        """
        content = a2l(tree, declare("local", "X", dimensions=[2, 3]))
        assert "MATRIX_DIM 3 2 1" in content

    def test_matrix_dim_pads_a_one_dimensional_array(self, tree: Path) -> None:
        """ASAP2 1.6.1 always spells out three dimensions; the unused ones are 1."""
        content = a2l(tree, declare("local", "X", dimensions=[4]))
        assert "MATRIX_DIM 4 1 1" in content

    def test_export_can_be_disabled(self, tree: Path) -> None:
        content = a2l(
            tree, declare("local", "Visible"), declare("local", "Hidden", a2l={"export": False})
        )
        assert "MEASUREMENT Visible" in content
        assert "Hidden" not in content

    def test_an_unstated_export_still_reaches_the_a2l(self, tree: Path) -> None:
        """A dictionary that says nothing about exporting is not asking to be left out.

        ``export`` is a tri-state so that several components can be asked whether an object
        belongs in the file. Reading the unstated third state as "no" would empty the a2l of
        every dictionary written before the key existed, and of every one a third party hands
        over without an a2l block at all.
        """
        content = a2l(tree, declare("local", "X", a2l={"format": "%8.2"}))
        assert "MEASUREMENT X" in content

    def test_format_and_display_identifier(self, tree: Path) -> None:
        content = a2l(
            tree,
            declare("local", "X", a2l={"format": "%8.2", "display_identifier": "Xdisp"}),
        )
        assert 'FORMAT "%8.2"' in content
        assert "DISPLAY_IDENTIFIER Xdisp" in content

    def test_condition_is_documented(self, tree: Path) -> None:
        content = a2l(tree, declare("local", "X", condition="defined(F)"))
        assert "/* only present in the build when: defined(F) */" in content

    def test_a_member_the_build_left_out_has_no_record_and_the_others_stay(
        self, tree: Path
    ) -> None:
        member = {"datatype": "uint8", "conversion": {"kind": "identity"}, "member": "value"}
        files = {
            "project.ddd.json": project("Device", "t.ddd.json", "a.ddd.json"),
            "t.ddd.json": {
                "types": [
                    {
                        "name": "Pair_t",
                        "type": "struct",
                        "members": [{"name": "a", **member}, {"name": "b", **member}],
                    }
                ]
            },
            "a.ddd.json": component(
                "A", declare("local", "S", typename="Pair_t", condition="defined(F)")
            ),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        rendered = render_files(dictionary, tree / "gen", left_out=frozenset({"S.a"}))
        content = next(file.content for file in rendered if file.path.name == "Device.a2l")
        assert "MEASUREMENT S.b" in content
        assert "S.a" not in content

    def test_a_map_over_an_x_axis_the_build_left_out_goes_with_it(self, tree: Path) -> None:
        content = a2l(
            tree,
            declare("local", "Speed"),
            declare("local", "Ax", "uint16", kind="axis", size=2, input="Speed", condition="F"),
            declare("local", "Ay", "uint16", kind="axis", size=2, input="Speed"),
            declare("local", "M", "uint8", kind="map", x_axis="Ax", y_axis="Ay"),
            left_out=frozenset({"Ax"}),
        )
        assert "CHARACTERISTIC M" not in content
        assert "AXIS_PTS Ay" in content

    def test_an_axis_only_a_left_out_object_pulled_in_is_not_written(self, tree: Path) -> None:
        """``Ax`` asks to stay out of the file for itself and is written for ``Cv`` alone: with
        ``Cv`` left out nothing refers to it."""
        content = a2l(
            tree,
            declare("local", "Speed"),
            declare(
                "local", "Ax", "uint16", kind="axis", size=2, input="Speed", a2l={"export": False}
            ),
            declare("local", "Cv", "uint8", kind="curve", axis="Ax", condition="F"),
            left_out=frozenset({"Cv"}),
        )
        assert "AXIS_PTS" not in content
        assert "CHARACTERISTIC" not in content

    def test_a_curve_that_goes_with_a_left_out_axis_is_named_by_dragged_with(
        self, tree: Path
    ) -> None:
        files = {
            "project.ddd.json": project("Device", "a.ddd.json"),
            "a.ddd.json": component(
                "A",
                declare("local", "Speed"),
                declare("local", "Ax", "uint16", kind="axis", size=2, input="Speed", condition="F"),
                declare("local", "Cv", "uint8", kind="curve", axis="Ax"),
                description="a component",
            ),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        assert dragged_with(dictionary, frozenset({"Ax"})) == {"Cv": ("Ax",)}
        assert dragged_with(dictionary, frozenset()) == {}
        assert dragged_with(dictionary, frozenset({"Ax", "Cv"})) == {}, "left out in its own right"
        assert [(o.name, o.condition, o.symbols) for o in conditional_objects(dictionary)] == [
            ("Ax", "F", ("Ax",))
        ]

    def test_a_map_over_two_left_out_axes_is_named_with_both_by_dragged_with(
        self, tree: Path
    ) -> None:
        files = {
            "project.ddd.json": project("Device", "a.ddd.json"),
            "a.ddd.json": component(
                "A",
                declare("local", "Speed"),
                declare("local", "Ax", "uint16", kind="axis", size=2, input="Speed", condition="F"),
                declare("local", "Ay", "uint16", kind="axis", size=2, input="Speed", condition="G"),
                declare("local", "Az", "uint16", kind="axis", size=2, input="Speed"),
                declare("local", "M", "uint8", kind="map", x_axis="Ax", y_axis="Ay"),
                declare("local", "N", "uint8", kind="map", x_axis="Az", y_axis="Ay"),
                description="a component",
            ),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        assert dragged_with(dictionary, frozenset({"Ax", "Ay"})) == {
            "M": ("Ax", "Ay"),
            "N": ("Ay",),
        }

    def test_a_curve_that_asked_to_stay_out_of_the_file_is_not_dragged(self, tree: Path) -> None:
        files = {
            "project.ddd.json": project("Device", "a.ddd.json"),
            "a.ddd.json": component(
                "A",
                declare("local", "Speed"),
                declare("local", "Ax", "uint16", kind="axis", size=2, input="Speed"),
                declare("local", "Cv", "uint8", kind="curve", axis="Ax", a2l={"export": False}),
                description="a component",
            ),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        assert dragged_with(dictionary, frozenset({"Ax"})) == {}

    def test_a_map_over_an_axis_the_build_left_out_goes_with_it(self, tree: Path) -> None:
        content = a2l(
            tree,
            declare("local", "Speed"),
            declare("local", "Ax", "uint16", kind="axis", size=2, input="Speed"),
            declare("local", "Ay", "uint16", kind="axis", size=2, input="Speed", condition="F"),
            declare("local", "M", "uint8", kind="map", x_axis="Ax", y_axis="Ay"),
            left_out=frozenset({"Ay"}),
        )
        assert "CHARACTERISTIC M" not in content
        assert "AXIS_PTS Ax" in content

    def test_an_object_the_build_left_out_has_no_record_and_no_group_entry(
        self, tree: Path
    ) -> None:
        """A name in ``left_out`` is not written: no record, no entry of its component's group,
        and an axis indexed by it names no input quantity, as one indexed by nothing."""
        content = a2l(
            tree,
            declare("local", "Kept"),
            declare("local", "Gone", condition="defined(F)"),
            declare("local", "Ax", "uint16", kind="axis", size=2, input="Gone"),
            addresses={"Kept": 0x20000100, "Ax": 0x20000200},
            left_out=frozenset({"Gone"}),
        )
        assert "MEASUREMENT Kept" in content
        assert "Gone" not in content
        assert "REF_MEASUREMENT\n        Kept\n      /end REF_MEASUREMENT" in content
        assert "0x20000200 NO_INPUT_QUANTITY" in content

    def test_a_curve_over_an_axis_the_build_left_out_is_left_out_with_it(self, tree: Path) -> None:
        """A curve naming an ``AXIS_PTS`` that is not in the file would make it invalid."""
        content = a2l(
            tree,
            declare("local", "Speed"),
            declare("local", "Ax", "uint16", kind="axis", size=2, input="Speed", condition="F"),
            declare("local", "Cv", "uint8", kind="curve", axis="Ax"),
            declare("local", "Kept", kind="parameter"),
            left_out=frozenset({"Ax"}),
        )
        assert "AXIS_PTS" not in content
        assert "CHARACTERISTIC Cv" not in content
        assert "CHARACTERISTIC Kept" in content

    def test_address_map(self, tree: Path) -> None:
        content = a2l(tree, declare("local", "X"), addresses={"X": 0x20000100})
        assert "ECU_ADDRESS 0x20000100" in content
        assert "no address source" not in content

    def test_options_naming_no_address_source_say_so_under_the_version(self, tree: Path) -> None:
        """Options naming no source of addresses - the backend's defaults among them - write a
        file whose every address is 0, which says so; options that had one write no such line."""
        files = {
            "project.ddd.json": project("Device", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "X"), description="a component"),
        }
        dictionary, _ = run_analysis(tree, files)
        assert dictionary is not None
        for backend, said in (
            (A2lBackend(), True),
            (A2lBackend(A2lOptions(has_address_source=True)), False),
        ):
            (written,) = render(dictionary, [backend], tree / "gen")
            head = written.content.splitlines()[1:3]
            assert head[0] == "ASAP2_VERSION 1 61"
            assert (
                head[1] == "/* written with no address source: every address below is 0x00000000 */"
            ) is said

    def test_limits_are_physical(self, tree: Path) -> None:
        """And are the decimals the factor implies, not the binary product of the raw end.

        A calibration tool enforces what it reads. ``0.03`` on a ``uint8`` computes as
        ``7.6499999999999995``, so a tool writing the physical value of raw 255 - ``7.65``,
        the number the description implies - was refusing it as out of range, and the
        engineer reading the file saw a limit nobody wrote. The line is matched to its end,
        because ``3276.7`` is a prefix of the number that was wrong.
        """
        content = a2l(tree, declare("local", "X", "sint16", conversion={"factor": 0.1}))
        assert "SWORD CM_LIN_NONE 0 0 -3276.8 3276.7\n" in content
        narrow = a2l(tree, declare("local", "Y", "uint8", conversion={"factor": 0.03}))
        assert "UBYTE CM_LIN_NONE 0 0 0 7.65\n" in narrow


class TestCompuMethods:
    def test_rat_func_coefficients(self, tree: Path) -> None:
        content = a2l(
            tree,
            declare("local", "X", "sint16", unit="degC", conversion={"factor": 0.5, "offset": -40}),
        )
        assert '/begin COMPU_METHOD CM_LIN_DEGC "phys = raw * 0.5 + -40"' in content
        assert 'RAT_FUNC "%8.3" "degC"' in content
        # raw = (phys - offset) / factor  ->  COEFFS 0 1 -offset 0 0 factor
        assert "COEFFS 0 1 40 0 0 0.5" in content

    def test_identity_with_unit(self, tree: Path) -> None:
        content = a2l(tree, declare("local", "X", "float32", unit="V"))
        assert "CM_IDENT_V" in content
        assert 'IDENTICAL "%8.3" "V"' in content

    def test_identity_without_unit_uses_no_compu_method(self, tree: Path) -> None:
        content = a2l(tree, declare("local", "X"))
        assert "NO_COMPU_METHOD" in content
        assert "COMPU_METHOD CM_" not in content

    def test_identical_conversions_are_shared(self, tree: Path) -> None:
        content = a2l(
            tree,
            declare("local", "X", "uint16", unit="Hz", conversion={"factor": 0.25}),
            declare("local", "Y", "uint16", unit="Hz", conversion={"factor": 0.25}),
        )
        assert content.count("/begin COMPU_METHOD") == 1
        assert content.count("CM_LIN_HZ") == 3  # definition plus two references

    def test_different_units_get_different_methods(self, tree: Path) -> None:
        content = a2l(
            tree,
            declare("local", "X", "uint16", unit="Hz", conversion={"factor": 0.25}),
            declare("local", "Y", "uint16", unit="m/s", conversion={"factor": 0.25}),
        )
        assert "CM_LIN_HZ" in content
        assert "CM_LIN_M_PER_S" in content

    def test_unit_symbols_are_transliterated(self, tree: Path) -> None:
        content = a2l(tree, declare("local", "X", "uint8", unit="%", conversion={"factor": 0.5}))
        assert "CM_LIN_PCT" in content
        assert '"%"' in content

    def test_a_superscript_exponent_is_a_digit_of_the_name(self, tree: Path) -> None:
        """``m/s²`` is the spelling most people type, and the superscript carried none of
        its meaning into the identifier: the name it produced was the one ``m/s`` deserves,
        so whichever of the two was met second was pushed onto ``_2`` and neither read as
        what it is."""
        content = a2l(
            tree,
            declare("local", "X", "uint16", unit="m/s²", conversion={"factor": 0.25}),
            declare("local", "Y", "uint16", unit="m/s", conversion={"factor": 0.25}),
            declare("local", "Z", "uint16", unit="m³", conversion={"factor": 0.25}),
        )
        assert "CM_LIN_M_PER_S2" in content
        assert "CM_LIN_M_PER_S " in content
        assert "CM_LIN_M3" in content
        assert "CM_LIN_M_PER_S_2" not in content

    def test_enum_becomes_a_verbal_table(self, tree: Path) -> None:
        content = a2l(
            tree,
            declare(
                "local",
                "X",
                conversion={"kind": "enum", "name": "Mode_t", "enumerators": {"OFF": 0, "ON": 1}},
            ),
        )
        assert '/begin COMPU_VTAB VTAB_Mode_t "values of Mode_t" TAB_VERB 2' in content
        assert '      0 "OFF"\n      1 "ON"' in content
        assert "COMPU_TAB_REF VTAB_Mode_t" in content
        assert "UBYTE CM_Mode_t 0 0 0 1" in content


class TestHelpers:
    def test_string_escaping(self) -> None:
        assert a2l_string('a "b" \\ c\nd') == 'a \\"b\\" \\\\ c d'


class TestMeasurementRasters:
    def a2l_with_rasters(self, tree: Path, *declarations: dict[str, Any], **extra: Any) -> str:
        files = {
            "project.ddd.json": project("Device", "r.ddd.json", "a.ddd.json"),
            "r.ddd.json": {"rasters": [{"raster": "10ms", "event": 1, "cycle": "10ms"}]},
            "a.ddd.json": component("A", *declarations, description="a component", **extra),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        rendered = render_files(dictionary, tree / "gen")
        return next(file.content for file in rendered if file.path.name == "Device.a2l")

    def test_a_measurement_carries_its_event(self, tree: Path) -> None:
        content = self.a2l_with_rasters(tree, declare("local", "X", raster="10ms"))
        assert "/begin IF_DATA XCP" in content
        assert "/begin DAQ_EVENT VARIABLE" in content
        assert "/begin DEFAULT_EVENT_LIST" in content
        assert "EVENT 1" in content
        assert content.count("/begin") == content.count("/end")

    def test_event_channel_zero_still_carries_its_event(self, tree: Path) -> None:
        """Event ``0`` is a channel like any other; a truth test on ``measurement.event``
        would read it as "no event" and silently drop the block."""
        files = {
            "project.ddd.json": project("Device", "r.ddd.json", "a.ddd.json"),
            "r.ddd.json": {"rasters": [{"raster": "10ms", "event": 0, "cycle": "10ms"}]},
            "a.ddd.json": component(
                "A", declare("local", "X", raster="10ms"), description="a component"
            ),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        rendered = render_files(dictionary, tree / "gen")
        content = next(file.content for file in rendered if file.path.name == "Device.a2l")
        assert "/begin IF_DATA XCP" in content
        assert "EVENT 0" in content
        assert content.count("/begin") == content.count("/end")

    def test_a_measurement_without_a_raster_carries_no_if_data(self, tree: Path) -> None:
        assert "IF_DATA" not in self.a2l_with_rasters(tree, declare("local", "X"))

    def test_a_calibration_object_carries_no_if_data(self, tree: Path) -> None:
        content = self.a2l_with_rasters(
            tree, declare("local", "K", kind="parameter", init=1), raster="10ms"
        )
        assert "IF_DATA" not in content

    def test_every_member_of_a_structure_carries_the_event(self, tree: Path) -> None:
        """A structure reaches the a2l as one measurement per member, and the raster belongs
        to the variable - so every one of them names the same event."""
        files = {
            "project.ddd.json": project("Device", "r.ddd.json", "t.ddd.json", "a.ddd.json"),
            "r.ddd.json": {"rasters": [{"raster": "10ms", "event": 1, "cycle": "10ms"}]},
            "t.ddd.json": {
                "types": [
                    {
                        "name": "Pair_t",
                        "type": "struct",
                        "members": [
                            {
                                "name": "a",
                                "member": "value",
                                "datatype": "uint8",
                                "conversion": {"kind": "identity"},
                            },
                            {
                                "name": "b",
                                "member": "value",
                                "datatype": "uint8",
                                "conversion": {"kind": "identity"},
                            },
                        ],
                    }
                ]
            },
            "a.ddd.json": component("A", declare("local", "S", typename="Pair_t", raster="10ms")),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        rendered = render_files(dictionary, tree / "gen")
        content = next(file.content for file in rendered if file.path.name == "Device.a2l")
        assert content.count("/begin DAQ_EVENT VARIABLE") == 2
        assert content.count("/begin") == content.count("/end")

    def test_a_string_measurement_keeps_its_event(self, tree: Path) -> None:
        content = self.a2l_with_rasters(
            tree,
            declare(
                "local",
                "StateName",
                "uint8",
                conversion={"kind": "string"},
                dimensions=[16],
                raster="10ms",
            ),
        )
        assert 'ANNOTATION_LABEL "string"' in content
        assert "/begin IF_DATA XCP" in content
        assert "EVENT 1" in content
        assert content.count("/begin") == content.count("/end")


class TestSharedCompuMethods:
    def test_objects_of_different_datatype_classes_do_not_share_a_display_format(
        self, tree: Path
    ) -> None:
        """A method's FORMAT is the fallback for every object referencing it, so an integer
        and a float sharing one unit and conversion must not share one format."""
        content = a2l(
            tree,
            declare("local", "Acount", "uint8", unit="V"),
            declare("local", "Zvolt", "float32", unit="V"),
        )
        assert 'IDENTICAL "%8.0" "V"' in content
        assert 'IDENTICAL "%8.3" "V"' in content

    def test_synthesised_identifiers_stay_within_the_a2l_cap(self, tree: Path) -> None:
        enum = {"kind": "enum", "name": "E" * 128, "enumerators": {"A": 0}}
        content = a2l(
            tree,
            declare("local", "X", "uint8", conversion=enum),
            declare("local", "Y", "uint16", unit="u" * 200),
        )
        identifiers = [
            token
            for line in content.splitlines()
            for token in line.split()
            if token.startswith(("CM_", "VTAB_"))
        ]
        assert identifiers
        assert all(len(token) <= 128 for token in identifiers)


class TestTheUnsuffixedMethodNameGoesToTheFirstRecord:
    """Two linear conversions in one unit get ``CM_LIN_V`` and ``CM_LIN_V_2``, and the first
    name goes to the object whose record the file writes first: the measurements, then the
    axes, then the curves and maps, each in the dictionary's order."""

    @staticmethod
    def method_of(content: str, kind: str, name: str) -> str:
        block = content.split(f"/begin {kind} {name} ", 1)[1].split(f"/end {kind}", 1)[0]
        found = re.search(r"\bCM_\w+\b", block)
        assert found, block
        return found.group(0)

    @staticmethod
    def declarations() -> list[dict[str, Any]]:
        return [
            declare("local", "C_meas", "uint16", unit="V", conversion={"factor": 0.5}),
            declare(
                "local",
                "Z_axis",
                "uint16",
                kind="axis",
                size=2,
                unit="V",
                conversion={"factor": 0.25},
            ),
            declare("local", "B_curve", "uint8", kind="curve", axis="Z_axis"),
        ]

    def test_a_measurement_keeps_the_plain_name_over_an_axis_a_curve_reaches(
        self, tree: Path
    ) -> None:
        content = a2l(tree, *self.declarations())
        assert self.method_of(content, "MEASUREMENT", "C_meas") == "CM_LIN_V"
        assert self.method_of(content, "AXIS_PTS", "Z_axis") == "CM_LIN_V_2"

    def test_an_axis_keeps_the_plain_name_when_no_measurement_asks(self, tree: Path) -> None:
        content = a2l(tree, *self.declarations()[1:])
        assert self.method_of(content, "AXIS_PTS", "Z_axis") == "CM_LIN_V"
        assert "CM_LIN_V_2" not in content

    def test_an_axis_comes_before_a_curve_with_a_conversion_of_its_own(self, tree: Path) -> None:
        content = a2l(
            tree,
            declare(
                "local",
                "Z_axis",
                "uint16",
                kind="axis",
                size=2,
                unit="V",
                conversion={"factor": 0.25},
            ),
            declare(
                "local",
                "A_curve",
                "uint8",
                kind="curve",
                axis="Z_axis",
                unit="V",
                conversion={"factor": 0.5},
            ),
        )
        assert self.method_of(content, "AXIS_PTS", "Z_axis") == "CM_LIN_V"
        assert self.method_of(content, "CHARACTERISTIC", "A_curve") == "CM_LIN_V_2"

    @staticmethod
    def with_a_structure(tree: Path, kind: str) -> str:
        """``A_inst`` sorts before ``Z_plain``, and its member's record follows the plain one."""
        files = {
            "project.ddd.json": project("Device", "a.ddd.json", "t.ddd.json"),
            "a.ddd.json": component(
                "A",
                declare("local", "A_inst", typename="O_t", kind=kind),
                declare(
                    "local",
                    "Z_plain",
                    "uint16",
                    kind=kind,
                    unit="V",
                    conversion={"factor": 0.25},
                ),
                description="d",
            ),
            "t.ddd.json": types(
                struct_type(
                    "O_t",
                    value_member("v", "uint16", unit="V", conversion={"factor": 0.5}),
                )
            ),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        rendered = render_files(dictionary, tree / "gen")
        return next(file.content for file in rendered if file.path.name == "Device.a2l")

    def test_a_structure_member_comes_after_the_plain_measurements(self, tree: Path) -> None:
        content = self.with_a_structure(tree, "measurement")
        assert self.method_of(content, "MEASUREMENT", "Z_plain") == "CM_LIN_V"
        assert self.method_of(content, "MEASUREMENT", "A_inst.v") == "CM_LIN_V_2"

    def test_a_structure_member_comes_after_the_plain_characteristics(self, tree: Path) -> None:
        content = self.with_a_structure(tree, "parameter")
        assert self.method_of(content, "CHARACTERISTIC", "Z_plain") == "CM_LIN_V"
        assert self.method_of(content, "CHARACTERISTIC", "A_inst.v") == "CM_LIN_V_2"


class TestForcedOutput:
    def test_a_curve_whose_axis_is_unknown_is_dropped_before_the_backend(self, tree: Path) -> None:
        """Dropped at analysis: a CURVE without its AXIS_DESCR would be an invalid file
        rather than a smaller one, so the object never reaches the backend."""
        files = {
            "project.ddd.json": project("Device", "a.ddd.json"),
            "a.ddd.json": component(
                "A",
                declare("local", "Cv", "uint16", kind="curve", axis="NoSuchAxis"),
                description="a component",
            ),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        assert "Cv" not in [entry.name for entry in dictionary.objects]
        rendered = render_files(dictionary, tree / "gen")
        content = next(file.content for file in rendered if file.path.name == "Device.a2l")
        assert "CHARACTERISTIC Cv" not in content

    def test_an_input_quantity_the_dictionary_does_not_carry_is_written_as_none(
        self, tree: Path
    ) -> None:
        """The backend answers for a dictionary it did not resolve itself.

        ``ddd check`` refuses an axis whose ``input`` names no measurement, or one of the
        wrong kind, so no project of this tree reaches here with a dangling name. A dumped
        dictionary can: it is read back for a comparison long after its sources moved on,
        another producer may write one, and a plugin's hook may edit one. A name with no
        record behind it would make the file invalid, which is worse than an axis that says
        it is indexed by nothing, so the backend writes ``NO_INPUT_QUANTITY`` for a name it
        does not carry.
        """
        files = {
            "project.ddd.json": project("Device", "a.ddd.json"),
            "a.ddd.json": component(
                "A",
                declare("local", "Speed", "uint16"),
                declare("local", "Cx", "uint16", kind="axis", size=2, input="Speed"),
                declare("local", "Cv", "uint8", kind="curve", axis="Cx"),
                description="a component",
            ),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        payload = json.loads(dictionary.model_dump_json())
        for entry in payload["objects"]:
            if entry["name"] == "Cx":
                entry["references"]["input"] = "Gone"
        path = tree / "archived.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        archived = load_dictionary(path, DiagnosticBag())
        assert archived is not None
        rendered = render_files(archived, tree / "gen")
        content = next(file.content for file in rendered if file.path.name == "Device.a2l")
        assert "Gone" not in content
        assert "0x00000000 NO_INPUT_QUANTITY RL_AXIS_UWORD" in content
        assert "COM_AXIS NO_INPUT_QUANTITY" in content


class TestStrings:
    """A calibration string is an ASCII characteristic; the format has nothing else for text."""

    def block(self, datatype: str = "uint8", size: int = 16, **extra: Any) -> dict[str, Any]:
        return declare(
            "local",
            "Label",
            datatype,
            kind="value_block",
            conversion={"kind": "string"},
            dimensions=[size],
            description="Software label",
            **extra,
        )

    def test_a_string_parameter_is_an_ascii_characteristic(self, tree: Path) -> None:
        content = a2l(tree, self.block())
        assert '/begin CHARACTERISTIC Label "Software label"' in content
        assert "ASCII 0x00000000 RL_VALUES_UBYTE 0 NO_COMPU_METHOD 0 255" in content
        assert "NUMBER 16" in content
        assert "MATRIX_DIM" not in content
        assert "FORMAT" not in content
        assert "/begin COMPU_METHOD" not in content
        assert "FNC_VALUES 1 UBYTE ROW_DIR DIRECT" in content

    def test_a_signed_string_deposits_as_sbyte(self, tree: Path) -> None:
        content = a2l(tree, self.block(datatype="sint8", size=8))
        assert "ASCII 0x00000000 RL_VALUES_SBYTE 0 NO_COMPU_METHOD -128 127" in content
        assert "NUMBER 8" in content

    def test_a_string_member_of_a_parameter_is_an_ascii_characteristic_at_its_path(
        self, tree: Path
    ) -> None:
        files = {
            "project.ddd.json": project("Device", "t.ddd.json", "a.ddd.json"),
            "t.ddd.json": {
                "types": [
                    {
                        "type": "struct",
                        "name": "Info_t",
                        "members": [
                            {
                                "name": "label",
                                "member": "value",
                                "datatype": "uint8",
                                "conversion": {"kind": "string"},
                                "dimensions": [16],
                            },
                            {
                                "name": "revision",
                                "member": "value",
                                "datatype": "uint16",
                                "conversion": {},
                            },
                        ],
                    }
                ]
            },
            "a.ddd.json": component(
                "A",
                declare("local", "Info", typename="Info_t", kind="parameter"),
                description="a component",
            ),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        rendered = render_files(dictionary, tree / "gen")
        content = next(file.content for file in rendered if file.path.name == "Device.a2l")
        assert '/begin CHARACTERISTIC Info.label "Info.label"' in content
        assert "ASCII 0x00000000 RL_VALUES_UBYTE 0 NO_COMPU_METHOD 0 255" in content
        assert "NUMBER 16" in content
        assert '/begin CHARACTERISTIC Info.revision "Info.revision"' in content
        assert "VALUE 0x00000000 RL_VALUES_UWORD 0 NO_COMPU_METHOD 0 65535" in content

    def test_a_string_measurement_is_a_byte_array_with_a_note(self, tree: Path) -> None:
        content = a2l(
            tree,
            declare(
                "local",
                "StateName",
                "uint8",
                conversion={"kind": "string"},
                dimensions=[16],
                description="Name of the current state",
            ),
        )
        assert '/begin MEASUREMENT StateName "Name of the current state"' in content
        assert "UBYTE NO_COMPU_METHOD 0 0 0 255" in content
        assert "MATRIX_DIM 16 1 1" in content
        assert 'ANNOTATION_LABEL "string"' in content
        assert (
            '"16 bytes of text; ASAP2 1.6.1 has no string measurement, so the tool shows the bytes"'
            in content
        )
        assert content.count("/begin ANNOTATION") == 2  # the block and its ANNOTATION_TEXT
        assert content.count("/begin") == content.count("/end")
        assert "/begin COMPU_METHOD" not in content

    def test_a_numeric_measurement_carries_no_annotation(self, tree: Path) -> None:
        assert "ANNOTATION" not in a2l(tree, declare("local", "X", dimensions=[16]))

    def test_a_string_member_of_a_measurement_carries_the_note_at_every_element(
        self, tree: Path
    ) -> None:
        """A measurement-kind instance, as an array of structures: one annotated byte array
        per element, which is how an array of strings is written."""
        files = {
            "project.ddd.json": project("Device", "t.ddd.json", "a.ddd.json"),
            "t.ddd.json": {
                "types": [
                    {
                        "type": "struct",
                        "name": "Status_t",
                        "members": [
                            {
                                "name": "text",
                                "member": "value",
                                "datatype": "uint8",
                                "conversion": {"kind": "string"},
                                "dimensions": [8],
                            }
                        ],
                    }
                ]
            },
            "a.ddd.json": component(
                "A",
                declare("local", "Status", typename="Status_t", kind="measurement", dimensions=[2]),
                description="a component",
            ),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        rendered = render_files(dictionary, tree / "gen")
        content = next(file.content for file in rendered if file.path.name == "Device.a2l")
        for element in ("Status[0].text", "Status[1].text"):
            assert f'/begin MEASUREMENT {element} "{element}"' in content
        assert content.count("UBYTE NO_COMPU_METHOD 0 0 0 255") == 2
        assert content.count("MATRIX_DIM 8 1 1") == 2
        assert content.count('ANNOTATION_LABEL "string"') == 2
        assert content.count("8 bytes of text; ASAP2 1.6.1 has no string measurement") == 2
        assert "/begin CHARACTERISTIC" not in content
        assert content.count("/begin") == content.count("/end")


class TestEncoding:
    """The a2l says what it is encoded in, the only way ASAP2 1.6.1 has of saying it.

    Section 1.5 of the standard gives a reader one rule: detect the encoding from a byte order
    mark, and fall back to ISO-8859-1 without one. The tool writes utf-8, so a file without the
    mark is read as ISO-8859-1 and every non-ASCII unit - ``°C`` above all - arrives as
    mojibake or stops the parse. The mark belongs to the a2l rather than to the writer, so the
    c and the dictionary keep the plain utf-8 they promise.
    """

    def written(self, tree: Path, *declarations: dict[str, Any]) -> dict[str, bytes]:
        """Every artefact of a one-component project, as the bytes ``write`` puts on disk."""
        files = {
            "project.ddd.json": project("Device", "a.ddd.json"),
            "a.ddd.json": component("A", *declarations, description="a component"),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        rendered = render_files(dictionary, tree / "gen")
        write(rendered)
        return {file.path.name: file.path.read_bytes() for file in rendered}

    def test_the_a2l_starts_with_the_utf_8_byte_order_mark(self, tree: Path) -> None:
        written = self.written(tree, declare("local", "X"))
        assert written["Device.a2l"].startswith(b"\xef\xbb\xbf")
        assert written["Device.a2l"][3:].startswith(b"/* Device.a2l")

    def test_the_c_artefacts_keep_the_plain_utf_8_they_promise(self, tree: Path) -> None:
        written = self.written(tree, declare("local", "X"))
        for name in ("ddd_globals.c", "ddd_globals.h", "ddd_types.h", "A.h"):
            assert not written[name].startswith(b"\xef\xbb\xbf"), name

    def test_a_non_ascii_unit_survives_the_round_trip(self, tree: Path) -> None:
        """``°C`` is written as utf-8 and reads back as itself once the mark is honoured."""
        written = self.written(tree, declare("local", "X", "uint16", unit="°C"))
        text = written["Device.a2l"].decode("utf-8-sig")
        assert 'IDENTICAL "%8.0" "°C"' in text
        assert "CM_IDENT_DEGC" in text
        assert "﻿" not in text


class TestModuleFragment:
    """A project's own text, pasted verbatim at the head of the ``MODULE``.

    What the a2l cannot state itself - the ``A2ML`` describing an ``IF_DATA``, the module's own
    ``IF_DATA``, an ``EPK`` and a ``MEMORY_SEGMENT`` - is the project's to say, as the house
    style of the c is: the fragment is the extension point, and ddd does not model any of it.
    """

    A2ML = (
        "/begin A2ML\n"
        '  block "IF_DATA" taggedunion if_data {\n'
        '    "XCP" struct { uint; };\n'
        "  };\n"
        "/end A2ML\n"
    )

    def named(self, tree: Path, text: str) -> ModuleFragment:
        path = tree / "fragment.a2l"
        path.write_text(text, encoding="utf-8", newline="")
        return load_module_fragment(path)

    def content(self, tree: Path, fragment: ModuleFragment | None, *constants: str) -> str:
        files: dict[str, Any] = {
            "project.ddd.json": project(
                "Device", *(["constants.ddd.json"] if constants else []), "a.ddd.json"
            ),
            "a.ddd.json": component("A", declare("local", "X"), description="a component"),
        }
        if constants:
            files["constants.ddd.json"] = {
                "constants": [{"name": name, "value": 8} for name in constants]
            }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        rendered = render_files(dictionary, tree / "gen", module_fragment=fragment)
        return next(file.content for file in rendered if file.path.name == "Device.a2l")

    def test_the_fragment_is_once_the_head_of_the_module(self, tree: Path) -> None:
        content = self.content(tree, self.named(tree, self.A2ML))
        assert content.count(self.A2ML) == 1
        opening = '/begin MODULE Device "Device"\n'
        assert opening + self.A2ML + "\n    /begin MOD_COMMON" in content
        assert content.index(self.A2ML) < content.index("/end MODULE")

    def test_a_fragment_precedes_every_if_data_the_file_holds(self, tree: Path) -> None:
        """A reader that parses an ``IF_DATA`` by the metalanguage meets the metalanguage first,
        the blocks ddd writes on a measurement included."""
        content = self.content(tree, self.named(tree, self.A2ML))
        assert content.index("/begin A2ML") < content.index("/begin MEASUREMENT")

    def test_the_text_is_the_files_with_a_final_newline_added_where_it_has_none(
        self, tree: Path
    ) -> None:
        bare = "/begin A2ML\n/end A2ML"
        assert 'MODULE Device "Device"\n' + bare + "\n\n    /begin MOD_COMMON" in self.content(
            tree, self.named(tree, bare)
        )

    def test_a_fragment_is_pasted_unindented_and_unchanged(self, tree: Path) -> None:
        odd = '\t/* keep  this   */\n\n\n  EPK  "x"\n'
        assert self.content(tree, self.named(tree, odd)).count(odd + "\n    /begin MOD_COMMON") == 1

    def test_a_byte_order_mark_in_front_of_the_text_is_not_part_of_it(self, tree: Path) -> None:
        content = self.content(tree, self.named(tree, chr(0xFEFF) + self.A2ML))
        assert content.count(chr(0xFEFF)) == 1
        assert self.A2ML in content

    def test_an_empty_fragment_adds_nothing(self, tree: Path) -> None:
        assert self.content(tree, self.named(tree, "")) == self.content(tree, None)

    def test_no_fragment_leaves_the_module_as_it_was(self, tree: Path) -> None:
        content = self.content(tree, None)
        assert 'MODULE Device "Device"\n\n    /begin MOD_COMMON' in content

    def test_a_mod_par_of_the_fragment_is_the_modules_where_no_constant_is_named(
        self, tree: Path
    ) -> None:
        fragment = '/begin MOD_PAR "ecu"\n  EPK "EPROM1"\n  ADDR_EPK 0x1000\n/end MOD_PAR\n'
        content = self.content(tree, self.named(tree, fragment))
        assert content.count("/begin MOD_PAR") == 1
        assert content.count(fragment) == 1

    def test_a_mod_par_of_the_fragment_beside_a_named_constant_is_refused(self, tree: Path) -> None:
        fragment = self.named(tree, '/begin MOD_PAR "ecu"\n  EPK "EPROM1"\n/end MOD_PAR\n')
        with pytest.raises(ValueError, match="MOD_PAR") as refused:
            self.content(tree, fragment, "CELLS")
        assert str(refused.value) == (
            f"the a2l module fragment '{fragment.where}' holds a MOD_PAR, and the named "
            "constants of this project make ddd write one: ASAP2 allows one MOD_PAR in a "
            "MODULE, so a project that declares a named constant cannot carry EPK, ADDR_EPK "
            "or MEMORY_SEGMENT through the fragment"
        )

    def test_the_spelling_of_the_opening_is_what_is_looked_for(self, tree: Path) -> None:
        fragment = self.named(tree, '/begin   MOD_PAR "ecu"\n/end MOD_PAR\n')
        with pytest.raises(ValueError, match="holds a MOD_PAR"):
            self.content(tree, fragment, "CELLS")

    def test_a_mod_par_only_mentioned_is_no_mod_par(self, tree: Path) -> None:
        """A comment, or a string, naming one is the fragment's text and no block of the kind;
        a named constant beside it takes ddd's own."""
        fragment = self.named(
            tree,
            "/* /begin MOD_PAR */\n// /begin MOD_PAR\n/* over\n/begin MOD_PAR\nlines */\n"
            '/begin A2ML\n"/begin MOD_PAR // not a comment"\n'
            '"say \\" /begin MOD_PAR \\" again"\n/end A2ML\n',
        )
        content = self.content(tree, fragment, "CELLS")
        assert content.count('SYSTEM_CONSTANT "CELLS" "8"') == 1
        assert content.count("/begin MOD_PAR") == 6  # five mentions and the modules own

    def test_a_fragment_beside_a_named_constant_comes_before_the_modules_own_mod_par(
        self, tree: Path
    ) -> None:
        content = self.content(tree, self.named(tree, self.A2ML), "CELLS")
        assert content.index("/end A2ML") < content.index("/begin MOD_COMMON")
        assert content.index("/begin MOD_COMMON") < content.index("/begin MOD_PAR")


class TestAMemberNamingAStructure:
    """The ``a2l`` block of a member that names a structure shapes every record under it.

    ``export: false`` keeps the whole subtree out of every instance; ``format`` and
    ``display_identifier`` reach each leaf under the member, and a deeper member's own block
    wins for its subtree.
    """

    @staticmethod
    def build(
        tree: Path, *entries: dict[str, Any], **declaration: Any
    ) -> tuple[str, dict[str, Any], DiagnosticBag]:
        """The a2l text, the dumped leaves by path and the findings of ``V`` of ``O_t``."""
        files = {
            "project.ddd.json": project("Device", "a.ddd.json", "t.ddd.json"),
            "a.ddd.json": component(
                "A", declare("local", "V", typename="O_t", **declaration), description="d"
            ),
            "t.ddd.json": types(*entries),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        rendered = render_files(dictionary, tree / "gen")
        content = next(file.content for file in rendered if file.path.name == "Device.a2l")
        return content, dict(dictionary.comparable), bag

    @staticmethod
    def record(content: str, name: str) -> str:
        head = f"/begin MEASUREMENT {name} "
        assert head in content, name
        return content.split(head, 1)[1].split("/end MEASUREMENT", 1)[0]

    def test_export_false_keeps_the_whole_subtree_out_of_every_instance(self, tree: Path) -> None:
        content, leaves, bag = self.build(
            tree,
            struct_type(
                "O_t",
                {"name": "j", "member": "value", "typename": "Inner_t", "a2l": {"export": False}},
                value_member("k"),
            ),
            struct_type("Inner_t", value_member("a"), value_member("b")),
            dimensions=[2],
        )
        assert [d.render() for d in bag] == []
        for index in (0, 1):
            for leaf in ("a", "b"):
                assert f"V[{index}].j.{leaf}" not in content
                assert leaves[f"V[{index}].j.{leaf}"].a2l.exported is False
            assert f"/begin MEASUREMENT V[{index}].k " in content
            assert leaves[f"V[{index}].k"].a2l.exported is True

    def test_the_dump_states_the_subtree_not_exported(self, tree: Path) -> None:
        from ddd.cli import EXIT_OK, main

        self.build(
            tree,
            struct_type(
                "O_t",
                {"name": "j", "member": "value", "typename": "Inner_t", "a2l": {"export": False}},
            ),
            struct_type("Inner_t", value_member("a")),
        )
        out = tree / "dump.json"
        assert main(["dump", str(tree / "project.ddd.json"), "--output", str(out)]) == EXIT_OK
        payload = json.loads(out.read_text(encoding="utf-8"))
        leaf = next(leaf for leaf in payload["leaves"] if leaf["path"] == "V.j.a")
        assert leaf["a2l"]["export"] is False

    def test_a_deeper_export_true_does_not_bring_a_leaf_back(self, tree: Path) -> None:
        content, leaves, _ = self.build(
            tree,
            struct_type(
                "O_t",
                {"name": "j", "member": "value", "typename": "M_t", "a2l": {"export": False}},
                value_member("k"),
            ),
            struct_type(
                "M_t",
                {"name": "m", "member": "value", "typename": "Inner_t", "a2l": {"export": True}},
            ),
            struct_type("Inner_t", value_member("a", a2l={"export": True})),
        )
        assert "V.j.m.a" not in content
        assert leaves["V.j.m.a"].a2l.exported is False
        assert "/begin MEASUREMENT V.k " in content

    def test_a_member_kept_out_below_one_kept_in_stays_out(self, tree: Path) -> None:
        content, _, _ = self.build(
            tree,
            struct_type(
                "O_t",
                {"name": "j", "member": "value", "typename": "M_t", "a2l": {"export": True}},
            ),
            struct_type(
                "M_t",
                {"name": "m", "member": "value", "typename": "Inner_t", "a2l": {"export": False}},
                value_member("c"),
            ),
            struct_type("Inner_t", value_member("a")),
        )
        assert "V.j.m.a" not in content
        assert "/begin MEASUREMENT V.j.c " in content

    def test_a_format_reaches_every_leaf_and_a_deeper_one_wins_below_it(self, tree: Path) -> None:
        content, leaves, _ = self.build(
            tree,
            struct_type(
                "O_t",
                {"name": "j", "member": "value", "typename": "Inner_t", "a2l": {"format": "%6.1"}},
                value_member("k"),
            ),
            struct_type(
                "Inner_t",
                value_member("a", a2l={"format": "%9.2"}),
                value_member("b"),
                {"name": "n", "member": "value", "typename": "N_t", "a2l": {"format": "%3.0"}},
                {"name": "p", "member": "value", "typename": "N_t"},
            ),
            struct_type("N_t", value_member("x"), value_member("y", a2l={"format": "%4.1"})),
        )
        wanted = {
            "V.j.a": "%9.2",
            "V.j.b": "%6.1",
            "V.j.n.x": "%3.0",
            "V.j.n.y": "%4.1",
            "V.j.p.x": "%6.1",
            "V.j.p.y": "%4.1",
        }
        for path, text in wanted.items():
            assert f'FORMAT "{text}"' in self.record(content, path), path
            assert leaves[path].a2l.format == text, path
        assert "FORMAT" not in self.record(content, "V.k")

    def test_a_format_does_not_reach_a_string_leaf(self, tree: Path) -> None:
        content, leaves, bag = self.build(
            tree,
            struct_type(
                "O_t",
                {"name": "j", "member": "value", "typename": "Inner_t", "a2l": {"format": "%6.1"}},
            ),
            struct_type(
                "Inner_t",
                value_member("a"),
                {
                    "name": "text",
                    "member": "value",
                    "datatype": "uint8",
                    "conversion": {"kind": "string"},
                    "dimensions": [8],
                },
            ),
        )
        assert [d.render() for d in bag] == []
        assert 'FORMAT "%6.1"' in self.record(content, "V.j.a")
        assert leaves["V.j.text"].a2l.format is None

    def test_a_display_identifier_stands_for_its_members_own_segment_of_the_path(
        self, tree: Path
    ) -> None:
        content, leaves, bag = self.build(
            tree,
            struct_type(
                "O_t",
                {
                    "name": "j",
                    "member": "value",
                    "typename": "Inner_t",
                    "dimensions": [2],
                    "a2l": {"display_identifier": "J"},
                },
                value_member("k"),
            ),
            struct_type(
                "Inner_t",
                value_member("a", a2l={"display_identifier": "OwnA"}),
                value_member("b"),
                {
                    "name": "n",
                    "member": "value",
                    "typename": "N_t",
                    "a2l": {"display_identifier": "Inner"},
                },
                {"name": "p", "member": "value", "typename": "N_t"},
            ),
            struct_type("N_t", value_member("x")),
            dimensions=[2],
        )
        assert [d.render() for d in bag] == []
        wanted = {
            "V[1].j[0].a": "OwnA",
            "V[1].j[1].a": "OwnA",
            "V[0].j[0].b": "V[0].J[0].b",
            "V[1].j[1].b": "V[1].J[1].b",
            "V[1].j[1].n.x": "V[1].J[1].Inner.x",
            "V[0].j[0].n.x": "V[0].J[0].Inner.x",
            "V[1].j[1].p.x": "V[1].J[1].p.x",
        }
        for path, text in wanted.items():
            assert f"DISPLAY_IDENTIFIER {text}\n" in self.record(content, path), path
            assert leaves[path].a2l.display_identifier == text, path
        assert "DISPLAY_IDENTIFIER" not in self.record(content, "V[1].k")
        composed = [
            leaf.a2l.display_identifier
            for path, leaf in leaves.items()
            if not path.endswith((".k", ".a"))
        ]
        assert len(composed) == 2 * 2 * 3  # elements of V and of j, then b, n.x and p.x
        assert len(composed) == len(set(composed))  # none of an instance's records share one

    def test_a_deeper_display_identifier_composes_with_the_one_above(self, tree: Path) -> None:
        _, leaves, _ = self.build(
            tree,
            struct_type(
                "O_t",
                {
                    "name": "j",
                    "member": "value",
                    "typename": "Inner_t",
                    "dimensions": [2],
                    "a2l": {"display_identifier": "J"},
                },
            ),
            struct_type(
                "Inner_t",
                {
                    "name": "n",
                    "member": "value",
                    "typename": "N_t",
                    "a2l": {"display_identifier": "Inner"},
                },
            ),
            struct_type("N_t", value_member("x")),
        )
        assert leaves["V.j[0].n.x"].a2l.display_identifier == "V.J[0].Inner.x"

    def test_a_deeper_display_identifier_alone_keeps_the_path_above_as_it_is(
        self, tree: Path
    ) -> None:
        _, leaves, _ = self.build(
            tree,
            struct_type(
                "O_t",
                {"name": "j", "member": "value", "typename": "Inner_t", "dimensions": [2]},
            ),
            struct_type(
                "Inner_t",
                {
                    "name": "n",
                    "member": "value",
                    "typename": "N_t",
                    "a2l": {"display_identifier": "Inner"},
                },
            ),
            struct_type("N_t", value_member("x")),
        )
        assert leaves["V.j[0].n.x"].a2l.display_identifier == "V.j[0].Inner.x"
        assert leaves["V.j[1].n.x"].a2l.display_identifier == "V.j[1].Inner.x"

    def test_siblings_displayed_alike_are_not_warned_of(self, tree: Path) -> None:
        content, leaves, bag = self.build(
            tree,
            struct_type(
                "O_t",
                {
                    "name": "j",
                    "member": "value",
                    "typename": "Inner_t",
                    "a2l": {"display_identifier": "Same"},
                },
                {
                    "name": "m",
                    "member": "value",
                    "typename": "Inner_t",
                    "a2l": {"display_identifier": "Same"},
                },
            ),
            struct_type("Inner_t", value_member("a")),
        )
        assert [d.render() for d in bag] == []
        assert leaves["V.j.a"].a2l.display_identifier == leaves["V.m.a"].a2l.display_identifier
        assert content.count("DISPLAY_IDENTIFIER V.Same.a") == 2

    def test_a_value_members_block_is_unchanged(self, tree: Path) -> None:
        content, _, _ = self.build(
            tree,
            struct_type(
                "O_t",
                value_member("k", a2l={"format": "%5.2", "display_identifier": "K"}),
                value_member("h", a2l={"export": False}),
            ),
        )
        record = self.record(content, "V.k")
        assert 'FORMAT "%5.2"' in record
        assert "DISPLAY_IDENTIFIER K\n" in record
        assert "V.h" not in content

    def test_a_keyword_display_identifier_is_refused_at_the_types_file(self, tree: Path) -> None:
        files = {
            "project.ddd.json": project("Device", "a.ddd.json", "t.ddd.json"),
            "a.ddd.json": component("A", declare("local", "V", typename="O_t")),
            "t.ddd.json": types(
                struct_type(
                    "O_t",
                    {
                        "name": "j",
                        "member": "value",
                        "typename": "Inner_t",
                        "a2l": {"display_identifier": "MAP"},
                    },
                ),
                struct_type("Inner_t", value_member("a"), value_member("b")),
            ),
        }
        found = [d.render().rsplit("/", 1)[-1] for d in run_analysis(tree, files)[1]]
        assert found == [
            "t.ddd.json#types[0].members[0].a2l.display_identifier: error[a2l-keyword]: "
            "'MAP' is a keyword of ASAP2 1.6.1, which an identifier of the a2l may not be"
        ]

    def test_a_display_identifier_past_the_partial_limit_is_warned_at_the_types_file(
        self, tree: Path
    ) -> None:
        long = "D" * 127
        _, _, bag = self.build(
            tree,
            struct_type(
                "O_t",
                {
                    "name": "j",
                    "member": "value",
                    "typename": "Inner_t",
                    "dimensions": [2],
                    "a2l": {"display_identifier": long},
                },
            ),
            struct_type("Inner_t", value_member("a"), value_member("b")),
        )
        found = [d.render().rsplit("/", 1)[-1] for d in bag]
        assert len(found) == 1
        assert found[0].startswith(
            "t.ddd.json#types[0].members[0].a2l.display_identifier: warning[a2l-unrepresentable]: "
            "the display identifier of member 'j' of structure 'O_t' with its index is 130 "
            "characters, but a partial identifier"
        )

    def test_a_display_identifier_made_past_the_identifier_limit_is_warned_once(
        self, tree: Path
    ) -> None:
        names = [f"{letter}" * 120 for letter in "abcdefghi"]
        entries = [struct_type("T0", value_member("v"), value_member("w"))]
        for number, name in enumerate(names, 1):
            entries.append(
                struct_type(
                    f"T{number}",
                    {"name": name, "member": "value", "typename": f"T{number - 1}"},
                )
            )
        entries.append(
            struct_type(
                "O_t",
                {
                    "name": "j",
                    "member": "value",
                    "typename": "T9",
                    "a2l": {"display_identifier": "J"},
                },
            )
        )
        _, _, bag = self.build(tree, *entries)
        found = [d.render().rsplit("/", 1)[-1] for d in bag if "display identifier" in d.render()]
        assert len(found) == 1
        assert found[0].startswith(
            "t.ddd.json#types[10].members[0].a2l.display_identifier: "
            "warning[a2l-unrepresentable]: "
            "the display identifier of member 'j' of structure 'O_t' puts the path of a record "
            "at 1094 characters, but an identifier of the a2l"
        )

    def test_the_composed_identifier_past_the_limit_is_held_at_the_innermost_member(
        self, tree: Path
    ) -> None:
        names = [f"{letter}" * 120 for letter in "abcdefghij"]
        entries = [struct_type("T0", value_member("v"))]
        for number, name in enumerate(names, 1):
            member: dict[str, Any] = {
                "name": name,
                "member": "value",
                "typename": f"T{number - 1}",
            }
            if number == 1:
                member["a2l"] = {"display_identifier": "Z"}
            entries.append(struct_type(f"T{number}", member))
        entries.append(
            struct_type(
                "O_t",
                {
                    "name": "j",
                    "member": "value",
                    "typename": "T10",
                    "a2l": {"display_identifier": "J"},
                },
            )
        )
        _, _, bag = self.build(tree, *entries)
        found = [d.render().rsplit("/", 1)[-1] for d in bag if "display identifier" in d.render()]
        assert len(found) == 1
        assert found[0].startswith("t.ddd.json#types[1].members[0].a2l.display_identifier: ")

    def test_a_display_identifier_a_leaf_overrides_is_not_held(self, tree: Path) -> None:
        _, _, bag = self.build(
            tree,
            struct_type(
                "O_t",
                {
                    "name": "j",
                    "member": "value",
                    "typename": "Inner_t",
                    "a2l": {"display_identifier": "MAP"},
                },
            ),
            struct_type("Inner_t", value_member("a", a2l={"display_identifier": "Own"})),
        )
        assert [d.render() for d in bag] == []

    def test_a_keyword_display_identifier_is_held_at_the_member_that_states_it(
        self, tree: Path
    ) -> None:
        _, _, bag = self.build(
            tree,
            struct_type("O_t", {"name": "j", "member": "value", "typename": "M_t"}),
            struct_type(
                "M_t",
                {
                    "name": "m",
                    "member": "value",
                    "typename": "Inner_t",
                    "a2l": {"display_identifier": "MAP"},
                },
            ),
            struct_type("Inner_t", value_member("a")),
        )
        assert [d.render().rsplit("/", 1)[-1] for d in bag] == [
            "t.ddd.json#types[1].members[0].a2l.display_identifier: error[a2l-keyword]: "
            "'MAP' is a keyword of ASAP2 1.6.1, which an identifier of the a2l may not be"
        ]

    def test_nothing_is_held_below_a_member_kept_out(self, tree: Path) -> None:
        _, _, bag = self.build(
            tree,
            struct_type(
                "O_t",
                {
                    "name": "j",
                    "member": "value",
                    "typename": "Inner_t",
                    "a2l": {"export": False, "display_identifier": "MAP"},
                },
            ),
            struct_type("Inner_t", value_member("MAP")),
        )
        assert [d.render() for d in bag] == []


class TestOneOrderForRecordsAndGroups:
    """``SA[2]`` comes before ``SA[10]`` in the records and in the ``GROUP``: the dictionary's
    order, in which an index is a number."""

    def twelve(self, tree: Path) -> str:
        files = {
            "project.ddd.json": project("Device", "a.ddd.json", "t.ddd.json"),
            "a.ddd.json": component("A", declare("local", "SA", typename="S_t", dimensions=[12])),
            "t.ddd.json": types(struct_type("S_t", value_member("v"))),
        }
        dictionary, bag = run_analysis(tree, files)
        assert dictionary is not None, [d.render() for d in bag]
        rendered = render_files(dictionary, tree / "gen")
        return next(file.content for file in rendered if file.path.name == "Device.a2l")

    @staticmethod
    def order(content: str, keyword: str) -> list[str]:
        return re.findall(rf"{keyword} (SA\[\d+\]\.v)", content)

    def test_the_records_run_in_index_order(self, tree: Path) -> None:
        records = self.order(self.twelve(tree), "/begin MEASUREMENT")
        assert records == [f"SA[{i}].v" for i in range(12)]

    def test_the_group_lists_them_in_the_same_order(self, tree: Path) -> None:
        content = self.twelve(tree)
        group = content[content.index("/begin GROUP") :]
        listed = re.findall(r"(SA\[\d+\]\.v)", group)
        assert listed == [f"SA[{i}].v" for i in range(12)]
