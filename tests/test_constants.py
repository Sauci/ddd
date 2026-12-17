"""Tests for the constant vocabulary: the file, the checks, and the spelling it carries.

A shape names a constant where it would state a number, so a size lives in one place. The
name is a spelling of the size - declarations compare as written, the generated c declares
the array by the name, the a2l records the constant - and the number is what everything
downstream computes with.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from a2l_reader import a2l_lines
from conftest import (
    checks,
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
from ddd.analysis import _Analysis
from ddd.deliveries import load_dictionary
from ddd.diagnostics import DiagnosticBag, Severity
from ddd.ir import (
    DICTIONARY_FORMAT,
    DataDictionary,
    ResolvedInstance,
    ResolvedLeaf,
    ResolvedObject,
)
from ddd.loading import LoadedType, load_workspace
from ddd.models import Axis, ConstantsFile, Measurement


def constants(*entries: dict[str, Any]) -> dict[str, Any]:
    return {"constants": list(entries)}


def constant(name: str, value: int | float, description: str = "") -> dict[str, Any]:
    declared: dict[str, Any] = {"name": name, "value": value}
    if description:
        declared["description"] = description
    return declared


class TestTheFile:
    def test_a_constant_carries_its_properties(self) -> None:
        model = ConstantsFile.model_validate(
            constants(constant("PRESSURE_CELLS", 8, "cells of the manifold"))
        )
        declared = model.constants[0]
        assert declared.name == "PRESSURE_CELLS"
        assert declared.value == 8
        assert declared.description == "cells of the manifold"

    @pytest.mark.parametrize("value", [0, -40, 2**64 - 1, -(2**63)])
    def test_a_whole_number_of_any_sign_is_carried(self, value: int) -> None:
        """A constant is a named number, not only a size: zero and negative values reach
        the outputs like any other, and the dimension rule is checked where a shape names
        the constant rather than where it is declared."""
        model = ConstantsFile.model_validate(constants(constant("N", value)))
        declared = model.constants[0].value
        assert declared == value
        assert isinstance(declared, int)

    @pytest.mark.parametrize("value", [1.5, -0.25, 0.0, 2.0])
    def test_a_fractional_value_is_carried_as_written(self, value: float) -> None:
        """A gain or an offset is as much a named number as a count; written with a point it
        stays a float, so the literal a template emits keeps the type its author meant."""
        model = ConstantsFile.model_validate(constants(constant("N", value)))
        declared = model.constants[0].value
        assert declared == value
        assert isinstance(declared, float)

    @pytest.mark.parametrize("value", [2**64, -(2**63) - 1])
    def test_a_whole_number_beyond_what_a_target_holds_is_refused(self, value: int) -> None:
        """The bound is what a 64 bit target can express, signed or unsigned; past it the
        value is a literal no generated code could hold."""
        with pytest.raises(ValidationError):
            ConstantsFile.model_validate(constants(constant("N", value)))

    @pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
    def test_a_value_that_is_not_finite_is_refused(self, value: float) -> None:
        """``inf`` and ``nan`` are not numbers a description can state: they would reach a
        template as those words and land in the generated code as identifiers."""
        with pytest.raises(ValidationError):
            ConstantsFile.model_validate(constants(constant("N", value)))

    def test_a_quoted_value_is_refused(self) -> None:
        """A value is written as a number; ``"8"`` is neither a number nor a name."""
        with pytest.raises(ValidationError):
            ConstantsFile.model_validate({"constants": [{"name": "N", "value": "8"}]})

    def test_an_empty_vocabulary_loads_and_is_reported_at_info(self, tree: Path) -> None:
        """A constants file may declare nothing: it loads, and the analysis says so.

        This test used to pin the opposite - "declaring nothing is done by not writing the
        file, not by an empty list" - and that rule is reversed on purpose: the page cannot
        delete a file, so under it a reader could never take a project from one constant to
        none. A component's own ``constants`` keeps it: there, leaving the key out is how "none"
        is written (``test_embedded.py``).
        """
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
                "constants.ddd.json": constants(),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        assert [(found.check, found.severity, found.message) for found in bag] == [
            (
                "empty-vocabulary",
                Severity.INFO,
                "constants file 'constants.ddd.json' declares no constant",
            )
        ]

    def test_a_constants_file_is_not_analysed_on_its_own(self, tree: Path) -> None:
        write_tree(tree, {"constants.ddd.json": constants(constant("N", 4))})
        bag = DiagnosticBag()
        assert load_workspace(tree / "constants.ddd.json", bag) is None
        assert checks(bag) == ["file-kind"]
        assert "list it in the 'includes'" in messages(bag)

    def test_a_malformed_constants_file_is_reported_against_its_keys(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json"),
                "constants.ddd.json": {"constants": [{"name": "N"}]},
            },
        )
        assert checks(bag) == ["schema"]
        assert "constants[0]" in messages(bag)

    def test_two_files_cannot_declare_the_same_constant(self, tree: Path) -> None:
        """A size that depends on which file loads first is what the vocabulary prevents."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "one.ddd.json", "two.ddd.json"),
                "one.ddd.json": constants(constant("N", 8)),
                "two.ddd.json": constants(constant("N", 12)),
            },
        )
        assert checks(bag) == ["duplicate-constant"]
        rendered = messages(bag)
        assert "constant 'N' is already declared" in rendered
        assert "one.ddd.json#constants[0]: the declaration kept" in rendered


class TestTheSpelling:
    """A dimension is an integer or the name of a declared constant, never a third thing."""

    def test_a_dimension_may_name_a_constant(self) -> None:
        model = Measurement.model_validate(
            {
                "name": "X",
                "kind": "measurement",
                "datatype": "uint8",
                "conversion": {},
                "volatile": False,
                "dimensions": ["PRESSURE_CELLS", 4],
            }
        )
        assert model.dimensions == ("PRESSURE_CELLS", 4)
        assert model.declared_shape == ("PRESSURE_CELLS", 4)

    def test_an_axis_size_may_name_a_constant(self) -> None:
        model = Axis.model_validate(
            {
                "name": "Ax",
                "kind": "axis",
                "datatype": "uint8",
                "conversion": {},
                "volatile": False,
                "size": "AXIS_POINTS",
            }
        )
        assert model.size == "AXIS_POINTS"
        assert model.declared_shape == ("AXIS_POINTS",)

    @pytest.mark.parametrize("dimension", ["8", 0, 4.0, ""])
    def test_what_is_neither_a_number_nor_a_name_is_refused(self, dimension: Any) -> None:
        """``"8"`` is a quoted number, not a constant name; reading it as 8 would make the
        file say something its author did not write."""
        with pytest.raises(ValidationError):
            Measurement.model_validate(
                {
                    "name": "X",
                    "kind": "measurement",
                    "datatype": "uint8",
                    "conversion": {},
                    "volatile": False,
                    "dimensions": [dimension],
                }
            )


class TestTheCheck:
    def files(self, *declarations: dict[str, Any], **extra: Any) -> dict[str, Any]:
        vocabulary = extra.pop("vocabulary", [constant("PRESSURE_CELLS", 8)])
        assert not extra
        return {
            "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
            "constants.ddd.json": constants(*vocabulary),
            "a.ddd.json": component("A", *declarations),
        }

    def test_a_declared_name_resolves(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree, self.files(declare("local", "X", dimensions=["PRESSURE_CELLS", 2]))
        )
        assert checks(bag) == []
        assert dictionary is not None
        assert dictionary.by_name["X"].shape == (8, 2)
        assert dictionary.by_name["X"].dimensions == ("PRESSURE_CELLS", 2)

    def test_an_undeclared_name_is_reported_where_it_is_written(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree, self.files(declare("local", "X", dimensions=[2, "PRESURE_CELLS"]))
        )
        assert checks(bag) == ["unknown-constant"]
        rendered = messages(bag)
        assert "a.ddd.json#component.interface[0].definition.dimensions[1]" in rendered
        assert "'X' is dimensioned by 'PRESURE_CELLS'" in rendered
        assert "did you mean 'PRESSURE_CELLS'" in rendered

    def test_an_undeclared_axis_size_is_reported_at_the_size(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            self.files(declare("local", "Ax", kind="axis", size="NOWHERE_NEAR", datatype="uint16")),
        )
        assert checks(bag) == ["unknown-constant"]
        rendered = messages(bag)
        assert "a.ddd.json#component.interface[0].definition.size" in rendered
        assert "did you mean" not in rendered  # nothing close enough to suggest

    def test_a_constant_is_a_reference_even_without_a_constants_file(self, tree: Path) -> None:
        """Like a section: a name without a value is a dimension nothing can resolve."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", dimensions=["N"])),
            },
        )
        assert checks(bag) == ["unknown-constant"]

    def test_the_declaration_is_dropped_from_resolution(self, tree: Path) -> None:
        """The poisoning pattern of an unknown type: the axis is dropped, and the curve over
        it is dropped along with it, quietly - saying that nobody declares the axis would be
        false, and the finding at the unknown constant is the one to act on."""
        dictionary, bag = run_analysis(
            tree,
            self.files(
                declare("local", "Ax", kind="axis", size="MISSING", datatype="uint16"),
                declare("local", "C", kind="curve", axis="Ax", datatype="uint16"),
            ),
        )
        assert checks(bag) == ["unknown-constant"]
        assert dictionary is not None
        assert dictionary.objects == ()

    def test_the_drop_carries_through_a_chain_of_references(self, tree: Path) -> None:
        """An axis indexed by a dropped measurement is dropped, and the curve over that
        axis with it: any link kept would leave a dangling name in the a2l, and the one
        finding at the root already names the cause."""
        dictionary, bag = run_analysis(
            tree,
            self.files(
                declare("local", "Meas", dimensions=["MISSING"]),
                declare("local", "Ax", kind="axis", size=4, datatype="uint16", input="Meas"),
                declare("local", "C", kind="curve", axis="Ax", datatype="uint16"),
            ),
        )
        assert checks(bag) == ["unknown-constant"]
        assert dictionary is not None
        assert dictionary.objects == ()

    def test_the_dropped_declarations_leave_the_component_interface(self, tree: Path) -> None:
        """The dictionary's interfaces name only what its objects carry, so a generator
        walking a component's declarations never meets a name that resolves to nothing."""
        dictionary, _ = run_analysis(
            tree,
            self.files(
                declare("local", "Ax", kind="axis", size="MISSING", datatype="uint16"),
                declare("local", "C", kind="curve", axis="Ax", datatype="uint16"),
                declare("local", "Kept", dimensions=["PRESSURE_CELLS"]),
            ),
        )
        assert dictionary is not None
        (component_a,) = dictionary.components
        assert [entry.name for entry in component_a.declarations] == ["Kept"]

    def test_a_member_dimension_is_checked_and_poisons_the_type(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "constants.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "constants.ddd.json": constants(constant("PRESSURE_CELLS", 8)),
                "types.ddd.json": types(
                    struct_type("S_t", value_member("raw", dimensions=["PRESURE_CELLS"]))
                ),
                "a.ddd.json": component("A", declare("local", "X", typename="S_t")),
            },
        )
        assert checks(bag) == ["unknown-constant"]
        rendered = messages(bag)
        assert "types.ddd.json#types[0].members[0].dimensions[0]" in rendered
        assert "member 'raw' of structure 'S_t'" in rendered

    def test_a_constant_no_shape_names_may_be_any_number(self, tree: Path) -> None:
        """The dimension rule is a rule about dimensions.  A constant declared to be emitted
        - a gain, an offset, a count that happens to be none - dimensions nothing, so nothing
        about it has to be a size."""
        _, bag = run_analysis(
            tree,
            self.files(
                declare("local", "X", dimensions=["PRESSURE_CELLS"]),
                vocabulary=[
                    constant("PRESSURE_CELLS", 8),
                    constant("SPARE_CELLS", 0),
                    constant("ZERO_OFFSET", -40),
                    constant("CELL_GAIN", 1.5),
                ],
            ),
        )
        assert checks(bag) == []

    @pytest.mark.parametrize("value", [0, -8, 1.5, 1e1])
    def test_a_constant_that_is_no_size_cannot_dimension_a_declaration(
        self, tree: Path, value: int | float
    ) -> None:
        """Reported where the name is written, the way an undeclared one is: the value is a
        number, but not one an array can be that long.

        ``1e1`` is ten and is refused all the same: the spelling settles the type, and a
        literal carrying a point or an exponent is a fractional number, which is what the
        specification and the constant's own published description say.
        """
        _, bag = run_analysis(
            tree,
            self.files(
                declare("local", "X", dimensions=[2, "SPARE_CELLS"]),
                vocabulary=[constant("SPARE_CELLS", value)],
            ),
        )
        assert checks(bag) == ["dimension-value"]
        rendered = messages(bag)
        assert "a.ddd.json#component.interface[0].definition.dimensions[1]" in rendered
        assert f"'X' is dimensioned by 'SPARE_CELLS', whose value is {value}" in rendered
        assert "a dimension is a whole number of at least 1" in rendered

    def test_an_axis_sized_by_such_a_constant_is_reported_at_the_size(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            self.files(
                declare("local", "Ax", kind="axis", size="SPARE_CELLS", datatype="uint16"),
                vocabulary=[constant("SPARE_CELLS", 0)],
            ),
        )
        assert checks(bag) == ["dimension-value"]
        assert "a.ddd.json#component.interface[0].definition.size" in messages(bag)

    def test_the_declaration_is_dropped_like_one_naming_no_constant(self, tree: Path) -> None:
        """A dimension of zero is an array of no known length as surely as a dimension of
        nothing is, so the declaration goes the same way and takes what references it along."""
        dictionary, bag = run_analysis(
            tree,
            self.files(
                declare("local", "Ax", kind="axis", size="SPARE_CELLS", datatype="uint16"),
                declare("local", "C", kind="curve", axis="Ax", datatype="uint16"),
                vocabulary=[constant("SPARE_CELLS", 0)],
            ),
        )
        assert checks(bag) == ["dimension-value"]
        assert dictionary is not None
        assert dictionary.objects == ()

    def test_a_member_dimensioned_by_such_a_constant_poisons_the_type(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "constants.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "constants.ddd.json": constants(constant("CELL_GAIN", 1.5)),
                "types.ddd.json": types(
                    struct_type("S_t", value_member("raw", dimensions=["CELL_GAIN"]))
                ),
                "a.ddd.json": component("A", declare("local", "X", typename="S_t")),
            },
        )
        assert checks(bag) == ["dimension-value"]
        rendered = messages(bag)
        assert "types.ddd.json#types[0].members[0].dimensions[0]" in rendered
        assert "member 'raw' of structure 'S_t' is dimensioned by 'CELL_GAIN'" in rendered

    def test_silenced_at_a_member_it_is_the_type_that_goes(self, tree: Path) -> None:
        """A member of no known length leaves the structure without a size, so the type is
        unusable and every declaration naming it is dropped - which the specification says of
        ``dimension-value`` at a member and ``incomplete-project`` names among its causes."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "constants.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "constants.ddd.json": constants(constant("CELL_GAIN", 1.5)),
                "types.ddd.json": types(
                    struct_type("S_t", value_member("raw", dimensions=["CELL_GAIN"]))
                ),
                "a.ddd.json": component("A", declare("local", "X", typename="S_t")),
            },
            severities=["dimension-value=ignore"],
        )
        assert checks(bag) == ["incomplete-project"]
        assert "the dimension-value that says why the type is unusable" in messages(bag)
        assert dictionary is not None
        assert dictionary.objects == () and dictionary.instances == ()

    def test_silencing_it_says_what_the_silence_costs(self, tree: Path) -> None:
        """Relaxed like every shape finding, and the dropped declaration is reported anyway -
        a dictionary quietly one variable short is the one way this tool can be wrong without
        anybody being told."""
        dictionary, bag = run_analysis(
            tree,
            self.files(
                declare("local", "X", dimensions=["SPARE_CELLS"]),
                vocabulary=[constant("SPARE_CELLS", 0)],
            ),
            severities=["dimension-value=ignore"],
        )
        assert checks(bag) == ["incomplete-project"]
        assert dictionary is not None and dictionary.objects == ()

    def test_a_component_read_alone_still_reports_it(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Unlike ``unknown-constant`` this check concludes nothing from what is absent: the
        constant is declared and its value is in front of it. So a component carrying its own
        constants is held to it under ``--standalone``, and so by the language server."""
        from ddd.cli import EXIT_FINDINGS, main

        solo = component("Solo", declare("local", "X", dimensions=["SPARE_CELLS"]))
        solo["component"]["constants"] = [constant("SPARE_CELLS", 0)]
        write_tree(tree, {"solo.ddd.json": solo})
        code = main(
            ["check", str(tree / "solo.ddd.json"), "--standalone", "-W", "missing-id=ignore"]
        )
        assert code == EXIT_FINDINGS
        assert "error[dimension-value]" in capsys.readouterr().err

    def test_the_check_is_relaxable(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            self.files(declare("local", "X", dimensions=["MISSING"])),
            severities=["unknown-constant=warning"],
        )
        assert checks(bag) == ["unknown-constant"]
        assert not bag.has_errors

    def test_silencing_the_finding_says_what_the_silence_costs(self, tree: Path) -> None:
        """Relaxing the check does not put the variable back; it only hides why it went.

        The declaration is still dropped - a dimension without a value is an array of no
        known length, whatever severity the finding is given - so with nothing said, ``ddd
        list`` prints a table one row short and exits zero, and ``ddd dump`` archives a
        dictionary a variable is missing from. That is the one way this tool can be wrong
        without anybody being told, so the consequence is reported even when its cause is not.
        """
        dictionary, bag = run_analysis(
            tree,
            self.files(declare("local", "X", dimensions=["MISSING"])),
            severities=["unknown-constant=ignore"],
        )
        assert checks(bag) == ["incomplete-project"]
        assert "the declaration of 'X' by component 'A' is not in the data dictionary" in messages(
            bag
        )
        assert dictionary is not None and dictionary.objects == ()

    def test_a_reported_finding_needs_no_second_one(self, tree: Path) -> None:
        """The error already says the variable could not resolve; saying it twice is noise."""
        _, bag = run_analysis(tree, self.files(declare("local", "X", dimensions=["MISSING"])))
        assert checks(bag) == ["unknown-constant"]

    def test_an_ignored_unknown_constant_keeps_the_shape_free_findings(self, tree: Path) -> None:
        """Silencing the shape finding must not silence what the shape never decided: the
        declaration stays out of the dictionary, but an init outside the datatype is wrong
        whatever the shape turns out to be."""
        dictionary, bag = run_analysis(
            tree,
            self.files(declare("local", "X", dimensions=["MISSING"], init=999)),
            severities=["unknown-constant=ignore"],
        )
        assert sorted(checks(bag)) == ["incomplete-project", "init-invalid"]
        assert "does not fit into uint8" in messages(bag)
        assert dictionary is not None
        assert dictionary.objects == ()

    def test_a_declaration_of_a_poisoned_type_keeps_its_name_checks(self, tree: Path) -> None:
        """The poisoned type makes the declaration unresolvable, but the checks that need
        neither its storage nor its shape still run - here, a consumer claiming the initial
        value of a variable it only reads.

        The dropped declaration counts for ownership too, and nobody produces 'X': saying so
        is not the noise the missing producer of a *dropped producer* would have been, it is
        the second thing this file has to fix.

        The silenced ``unknown-constant`` sits on the type, so the variable itself is where
        the run says the declaration went missing from the dictionary.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "constants.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "constants.ddd.json": constants(constant("PRESSURE_CELLS", 8)),
                "types.ddd.json": types(
                    struct_type("S_t", value_member("raw", dimensions=["MISSING"]))
                ),
                "a.ddd.json": component("A", declare("input", "X", typename="S_t", init=1)),
            },
            severities=["unknown-constant=ignore"],
        )
        assert sorted(checks(bag)) == ["consumer-storage", "incomplete-project", "missing-producer"]
        assert "the initial value is decided by the component that produces" in messages(bag)


class TestSpellingIsInterface:
    """A name and its value are different spellings of one size, like conversions."""

    def files(self, mine: Any, theirs: Any) -> dict[str, Any]:
        return {
            "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json", "b.ddd.json"),
            "constants.ddd.json": constants(constant("N", 8)),
            "a.ddd.json": component("A", declare("output", "X", dimensions=mine)),
            "b.ddd.json": component("B", declare("input", "X", dimensions=theirs)),
        }

    def test_the_name_and_its_value_disagree(self, tree: Path) -> None:
        _, bag = run_analysis(tree, self.files(["N"], [8]))
        assert checks(bag) == ["definition-mismatch"]
        assert "shape: [8] != [N]" in messages(bag)

    def test_the_same_spelling_agrees(self, tree: Path) -> None:
        _, bag = run_analysis(tree, self.files(["N"], ["N"]))
        assert checks(bag) == []

    def test_axis_sizes_compare_as_written_too(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json", "b.ddd.json"),
                "constants.ddd.json": constants(constant("N", 8)),
                "a.ddd.json": component(
                    "A", declare("output", "Ax", kind="axis", size="N", datatype="uint16")
                ),
                "b.ddd.json": component(
                    "B", declare("input", "Ax", kind="axis", size=8, datatype="uint16")
                ),
            },
        )
        assert checks(bag) == ["definition-mismatch"]
        assert "shape: [8] != [N]" in messages(bag)


class TestResolution:
    def test_a_curve_and_a_map_inherit_the_spelling_of_their_axes(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
                "constants.ddd.json": constants(constant("N_X", 3), constant("N_Y", 2)),
                "a.ddd.json": component(
                    "A",
                    declare("local", "AxX", kind="axis", size="N_X", datatype="uint16"),
                    declare("local", "AxY", kind="axis", size="N_Y", datatype="uint16"),
                    declare("local", "C", kind="curve", axis="AxX", datatype="uint16"),
                    declare(
                        "local", "M", kind="map", x_axis="AxX", y_axis="AxY", datatype="uint16"
                    ),
                ),
            },
        )
        assert checks(bag) == []
        assert dictionary is not None
        assert dictionary.by_name["C"].shape == (3,)
        assert dictionary.by_name["C"].dimensions == ("N_X",)
        assert dictionary.by_name["M"].shape == (2, 3)
        assert dictionary.by_name["M"].dimensions == ("N_Y", "N_X")

    def test_an_init_is_counted_against_the_value(self, tree: Path) -> None:
        files = {
            "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
            "constants.ddd.json": constants(constant("N", 3)),
            "a.ddd.json": component(
                "A", declare("local", "X", dimensions=["N"], init=[1, 2, 3, 4])
            ),
        }
        _, bag = run_analysis(tree, files)
        assert checks(bag) == ["init-invalid"]
        assert "init has 4 elements, expected 3" in messages(bag)

    def test_an_init_of_the_right_length_passes(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
                "constants.ddd.json": constants(constant("N", 3)),
                "a.ddd.json": component(
                    "A", declare("local", "X", dimensions=["N"], init=[1, 2, 3])
                ),
            },
        )
        assert checks(bag) == []

    def test_a_structured_array_expands_over_the_value(self, tree: Path) -> None:
        """The instance carries both spellings, and its leaves sit at numeric paths."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "constants.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "constants.ddd.json": constants(constant("CELLS", 2), constant("TAPS", 4)),
                "types.ddd.json": types(
                    struct_type("Cell_t", value_member("raw", dimensions=["TAPS"]))
                ),
                "a.ddd.json": component(
                    "A", declare("local", "Inlet", typename="Cell_t", dimensions=["CELLS"])
                ),
            },
        )
        assert checks(bag) == []
        assert dictionary is not None
        (instance,) = dictionary.instances
        assert instance.shape == (2,)
        assert instance.dimensions == ("CELLS",)
        assert [leaf.path for leaf in dictionary.leaves] == [
            "Inlet[0].raw",
            "Inlet[1].raw",
        ]
        leaf = dictionary.leaves[0]
        assert leaf.shape == (4,)
        assert leaf.dimensions == ("TAPS",)
        (declared_type,) = dictionary.types
        assert declared_type.members[0].dimensions == ("TAPS",)

    def test_the_a2l_dimension_count_uses_the_values(self, tree: Path) -> None:
        """Four dimensions are four however they are spelled."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
                "constants.ddd.json": constants(constant("N", 2)),
                "a.ddd.json": component(
                    "A", declare("local", "X", dimensions=["N", "N", "N", "N"])
                ),
            },
        )
        assert checks(bag) == ["a2l-unrepresentable"]


class TestNameChecks:
    def test_a_reserved_constant_name_is_reported(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json"),
                "constants.ddd.json": constants(constant("__CELLS", 8)),
            },
        )
        assert checks(bag) == ["reserved-identifier"]
        assert "constants.ddd.json#constants[0].name" in messages(bag)

    def test_a_constant_cannot_share_a_name_with_a_variable(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
                "constants.ddd.json": constants(constant("Speed", 8)),
                "a.ddd.json": component("A", declare("local", "Speed")),
            },
        )
        assert checks(bag) == ["name-collision"]
        rendered = messages(bag)
        assert "declared as a variable and is also a declared constant" in rendered
        assert "constant declared here" in rendered

    def test_a_constant_cannot_share_a_name_with_an_enum_or_enumerator(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
                "constants.ddd.json": constants(constant("Mode_t", 8), constant("MODE_OFF", 2)),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "local",
                        "X",
                        conversion={"name": "Mode_t", "enumerators": {"MODE_OFF": 0}},
                    ),
                ),
            },
        )
        assert checks(bag) == ["name-collision", "name-collision"]
        rendered = messages(bag)
        assert "'MODE_OFF' is a declared constant and also an enumerator of enum" in rendered
        assert "'Mode_t' is a declared constant and also the name of an enum" in rendered
        assert (
            "a.ddd.json#component.interface[0].definition.conversion: enumerator declared here"
        ) in rendered

    def test_a_constant_cannot_share_a_name_with_a_declared_type(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json", "types.ddd.json"),
                "constants.ddd.json": constants(constant("Temp_t", 8)),
                "types.ddd.json": {
                    "types": [
                        {
                            "type": "scalar",
                            "name": "Temp_t",
                            "datatype": "uint16",
                            "conversion": {},
                        }
                    ]
                },
            },
        )
        assert checks(bag) == ["name-collision"]
        assert "'Temp_t' is a declared constant and also the name of a scalar type" in (
            messages(bag)
        )

    def test_a_constant_cannot_share_a_name_with_a_structure_member(self, tree: Path) -> None:
        """Both are declared in the types header, and one of them is a macro.

        The example templates emit every constant as a preprocessor definition above the
        structures, so ``#define raw 4`` replaces the member's name a few lines below it and
        the header stops being c: ``uint16_t 4;``. A member is the one identifier of that
        header the pair list used to leave out.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json", "types.ddd.json"),
                "constants.ddd.json": constants(constant("raw", 4, "cells")),
                "types.ddd.json": types(struct_type("Sensor_t", value_member("raw"))),
            },
        )
        assert checks(bag) == ["name-collision"]
        rendered = messages(bag)
        assert "'raw' is a declared constant and also a member of structure 'Sensor_t'" in rendered
        assert "member declared here" in rendered
        assert "types.ddd.json#types[0].members[0].name" in rendered

    def test_the_members_are_indexed_once_whatever_the_constants(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The members are indexed once per analysis, not walked again for each constant.

        A constant against the members of every structure was constants times members: with
        thousands of each, a clean project paid seconds for no finding. Counted rather than
        timed: the index is built once, and so a type's structure is read as often for thirty
        constants as for three. A name two structures share still names both, in type name
        order.
        """
        builds = 0
        reads = 0
        build = _Analysis._members_by_name
        structure = LoadedType.structure

        def counting_build(self: _Analysis) -> object:
            nonlocal builds
            builds += 1
            return build(self)

        def counting(self: LoadedType) -> object:
            nonlocal reads
            reads += 1
            return structure.fget(self)  # type: ignore[attr-defined]

        monkeypatch.setattr(_Analysis, "_members_by_name", counting_build)
        monkeypatch.setattr(LoadedType, "structure", property(counting))
        shared = [struct_type(f"S{n}", value_member("raw"), value_member(f"m{n}")) for n in (1, 0)]

        def analysed(count: int) -> tuple[int, int, list[str]]:
            nonlocal builds, reads
            builds = reads = 0
            _, bag = run_analysis(
                tree / str(count),
                {
                    "project.ddd.json": project("P", "constants.ddd.json", "types.ddd.json"),
                    "constants.ddd.json": constants(
                        constant("raw", 4), *(constant(f"K{n}", n) for n in range(count))
                    ),
                    "types.ddd.json": types(*shared),
                },
            )
            found = [m for m in messages(bag).splitlines() if "member of structure" in m]
            return builds, reads, found

        one, few, found = analysed(3)
        thirty, many, _ = analysed(30)
        assert (one, thirty) == (1, 1)
        assert many == few
        assert [m.split("structure ")[1].split(";")[0] for m in found] == ["'S0'", "'S1'"]


def _vocabulary_project(*declarations: dict[str, Any]) -> dict[str, Any]:
    return {
        "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
        "constants.ddd.json": constants(
            constant("PRESSURE_CELLS", 8, "cells of the manifold"), constant("TAPS", 2)
        ),
        "a.ddd.json": component("A", *declarations),
    }


class TestGeneratedC:
    def test_an_array_is_declared_by_the_constant_name(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            _vocabulary_project(declare("local", "Cells", dimensions=["PRESSURE_CELLS"], init=7)),
        )
        assert dictionary is not None
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        # The definition and the declaration both spell the name; the initialiser is laid
        # out over the resolved value, eight elements of it.
        assert (
            "uint8_t Cells[PRESSURE_CELLS] = { 7U, 7U, 7U, 7U, 7U, 7U, 7U, 7U };"
            in (files["ddd_globals.c"])
        )
        assert "extern uint8_t Cells[PRESSURE_CELLS];" in files["A.h"]

    def test_the_example_templates_emit_the_constants(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            _vocabulary_project(declare("local", "Cells", dimensions=["PRESSURE_CELLS"])),
        )
        assert dictionary is not None
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        header = files["ddd_types.h"]
        assert "#define PRESSURE_CELLS 8 /**< cells of the manifold */" in header
        assert "#define TAPS 2\n" in header  # no description, no comment

    def test_a_constant_no_shape_names_is_emitted_as_the_number_it_is(self, tree: Path) -> None:
        """What the vocabulary is for beyond sizes: the value reaches the header as the
        number the author wrote, so a fractional constant stays a double literal and a
        negative one keeps its sign."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
                "constants.ddd.json": constants(
                    constant("CELL_GAIN", 1.5, "counts per bar"),
                    constant("SPARE_CELLS", 0),
                    constant("ZERO_OFFSET", -40),
                ),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None, [d.render() for d in bag]
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        header = files["ddd_types.h"]
        assert "#define CELL_GAIN 1.5 /**< counts per bar */" in header
        assert "#define SPARE_CELLS 0\n" in header
        assert "#define ZERO_OFFSET -40\n" in header

    def test_the_spelling_settles_the_type_and_the_output_writes_the_shortest_one(
        self, tree: Path
    ) -> None:
        """What survives the trip is the number and its type, not how it was typed.

        A description states a number; what a template renders is its shortest spelling that
        reads back as the same number, which is why ``2.50`` arrives as ``2.5`` and ``1e3``
        as ``1000.0``. The type does survive - a point or an exponent makes the value
        fractional, and a fractional one is emitted with a point - which is the part an
        author is choosing, and what the pages and the published description now say.
        """
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
                "constants.ddd.json": constants(
                    constant("C_TRAILING", 2.50),
                    constant("C_EXPONENT", 1e3),
                    constant("C_WHOLE", 2),
                ),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None, [d.render() for d in bag]
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        header = files["ddd_types.h"]
        assert "#define C_TRAILING 2.5\n" in header
        assert "#define C_EXPONENT 1000.0\n" in header
        assert "#define C_WHOLE 2\n" in header

    def test_a_constant_at_the_edge_of_64_bits_is_the_literal_its_author_meant(
        self, tree: Path
    ) -> None:
        """A whole number outside the range of an ``int`` is not the literal it looks like.
        ``18446744073709551615`` has no signed type to be, so c reads it as unsigned and
        says so; ``-9223372036854775808`` is the unary minus applied to a literal one past
        every signed type, which is the same warning and the wrong value besides. Both are
        values a constant may hold, and the template renders each as the literal that means
        it."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
                "constants.ddd.json": constants(
                    constant("C_I64MIN", -9223372036854775808),
                    constant("C_U64MAX", 18446744073709551615),
                    constant("C_BILLION", 3000000000),
                ),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None, [d.render() for d in bag]
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        header = files["ddd_types.h"]
        assert "#define C_I64MIN (-9223372036854775807LL - 1)\n" in header
        assert "#define C_U64MAX 18446744073709551615ULL\n" in header
        assert "#define C_BILLION 3000000000LL\n" in header

    def test_without_constants_no_block_is_emitted(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        assert "named constants" not in files["ddd_types.h"]

    def test_a_structured_array_and_its_members_spell_their_constants(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "constants.ddd.json", "types.ddd.json", "a.ddd.json"
                ),
                "constants.ddd.json": constants(constant("CELLS", 2), constant("TAPS", 4)),
                "types.ddd.json": types(
                    struct_type("Cell_t", value_member("raw", dimensions=["TAPS"]))
                ),
                "a.ddd.json": component(
                    "A", declare("local", "Inlet", typename="Cell_t", dimensions=["CELLS"])
                ),
            },
        )
        assert dictionary is not None, [d.render() for d in bag]
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        assert "uint16_t raw[TAPS];" in files["ddd_types.h"]
        assert "Cell_t Inlet[CELLS];" in files["ddd_globals.c"]


class TestA2l:
    def test_one_system_constant_per_declared_constant_in_name_order(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            _vocabulary_project(declare("local", "Cells", dimensions=["PRESSURE_CELLS"], unit="")),
        )
        assert dictionary is not None
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        a2l = files["P.a2l"]
        block = a2l[a2l.index("/begin MOD_PAR") : a2l.index("/end MOD_PAR")]
        assert '"named constants of P"' in block
        assert block.index('SYSTEM_CONSTANT "PRESSURE_CELLS" "8"') < block.index(
            'SYSTEM_CONSTANT "TAPS" "2"'
        )
        # The MOD_PAR follows the MOD_COMMON, and every record keeps resolved numbers.
        assert a2l.index("/end MOD_COMMON") < a2l.index("/begin MOD_PAR")
        assert "MATRIX_DIM 8 1 1" in a2l_lines(a2l)

    def test_a_constant_of_any_value_becomes_a_system_constant(self, tree: Path) -> None:
        """The a2l writes the value as a quoted string, so it carries whatever was written."""
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
                "constants.ddd.json": constants(
                    constant("CELL_GAIN", 1.5), constant("ZERO_OFFSET", -40)
                ),
                "a.ddd.json": component("A", declare("local", "X", unit="")),
            },
        )
        assert dictionary is not None
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        a2l = files["P.a2l"]
        assert 'SYSTEM_CONSTANT "CELL_GAIN" "1.5"' in a2l
        assert 'SYSTEM_CONSTANT "ZERO_OFFSET" "-40"' in a2l

    def test_without_constants_no_mod_par_is_written(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        assert "MOD_PAR" not in files["P.a2l"]


class TestTheDictionary:
    def test_the_dump_carries_the_constants_and_the_format(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            _vocabulary_project(declare("local", "Cells", dimensions=["PRESSURE_CELLS"])),
        )
        assert dictionary is not None
        assert dictionary.format == DICTIONARY_FORMAT == 10
        assert [(c.name, c.value, c.description) for c in dictionary.constants] == [
            ("PRESSURE_CELLS", 8, "cells of the manifold"),
            ("TAPS", 2, ""),
        ]

    def test_the_dictionary_round_trips(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            _vocabulary_project(declare("local", "Cells", dimensions=["PRESSURE_CELLS"])),
        )
        assert dictionary is not None
        target = tree / "dump.json"
        target.write_text(dictionary.model_dump_json(indent=2), encoding="utf-8")
        again = load_dictionary(target, DiagnosticBag())
        assert again == dictionary

    def test_an_older_dictionary_spells_its_dimensions_as_numbers(self) -> None:
        """A format 3 dump carries no ``dimensions``; the numbers are the spelling."""
        entry = ResolvedObject.model_validate(
            {
                "name": "X",
                "kind": "measurement",
                "datatype": "uint8",
                "conversion": {"kind": "identity"},
                "limits": {"min": 0, "max": 255},
                "shape": [8],
            }
        )
        assert entry.spelled_shape == (8,)
        assert entry.written_shape == ((8, 8),)

    def test_a_spelled_dictionary_reads_back_with_both_halves(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            _vocabulary_project(declare("local", "Cells", dimensions=["PRESSURE_CELLS"])),
        )
        assert dictionary is not None
        entry = dictionary.by_name["Cells"]
        assert entry.spelled_shape == ("PRESSURE_CELLS",)
        assert entry.written_shape == (("PRESSURE_CELLS", 8),)

    @pytest.mark.parametrize("model", [ResolvedObject, ResolvedInstance, ResolvedLeaf])
    def test_a_spelling_that_contradicts_the_shape_is_refused(self, model: Any) -> None:
        parts: dict[str, Any] = {
            "name": "X",
            "kind": "measurement",
            "shape": [8],
            "dimensions": ["A", "B"],
        }
        if model is ResolvedObject:
            parts |= {
                "datatype": "uint8",
                "conversion": {"kind": "identity"},
                "limits": {"min": 0, "max": 255},
            }
        elif model is ResolvedInstance:
            parts |= {"type": "S_t"}
        else:
            parts = {
                "path": "X.raw",
                "instance": "X",
                "kind": "measurement",
                "datatype": "uint8",
                "conversion": {"kind": "identity"},
                "limits": {"min": 0, "max": 255},
                "shape": [8],
                "dimensions": ["A", "B"],
            }
        with pytest.raises(ValidationError, match="must agree"):
            model.model_validate(parts)


class TestComparingDeliveries:
    def deliveries(
        self, tree: Path, before: Any, after: Any, value: int = 8
    ) -> tuple[DataDictionary, DataDictionary]:
        baseline, _ = run_analysis(
            tree / "old",
            {
                "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
                "constants.ddd.json": constants(constant("N", 8)),
                "a.ddd.json": component("A", declare("local", "X", dimensions=before)),
            },
        )
        candidate, _ = run_analysis(
            tree / "new",
            {
                "project.ddd.json": project("P", "constants.ddd.json", "a.ddd.json"),
                "constants.ddd.json": constants(constant("N", value)),
                "a.ddd.json": component("A", declare("local", "X", dimensions=after)),
            },
        )
        assert baseline is not None and candidate is not None
        return baseline, candidate

    def test_a_respelled_dimension_is_a_changed_interface(self, tree: Path) -> None:
        """The spelling is what the generated code carries, so it is interface even while
        the number stands."""
        from ddd.compare import compare

        baseline, candidate = self.deliveries(tree, [8], ["N"])
        bag = DiagnosticBag()
        compare(baseline, candidate, bag)
        assert checks(bag) == ["changed-interface"]
        assert "shape: [N=8] != [8]" in messages(bag)

    def test_a_revalued_constant_is_a_changed_interface(self, tree: Path) -> None:
        from ddd.compare import compare

        baseline, candidate = self.deliveries(tree, ["N"], ["N"], value=12)
        bag = DiagnosticBag()
        compare(baseline, candidate, bag)
        assert "changed-interface" in checks(bag)

    def test_the_same_spelling_and_value_compare_clean(self, tree: Path) -> None:
        from ddd.compare import compare

        baseline, candidate = self.deliveries(tree, ["N"], ["N"])
        bag = DiagnosticBag()
        compare(baseline, candidate, bag)
        assert checks(bag) == []

    def archived(self, dictionary: DataDictionary) -> DataDictionary:
        """The dictionary as a format 3 dump carried it: no spellings, no constants."""
        stripped = json.loads(dictionary.model_dump_json())
        stripped["format"] = 3
        for entry in stripped["objects"]:
            del entry["dimensions"]
        del stripped["constants"]
        return DataDictionary.model_validate(stripped)

    def test_an_older_baseline_compares_its_dimensions_by_value(self, tree: Path) -> None:
        """A format 3 baseline recorded no spellings, so only the values can disagree:
        adopting a constant for a dimension whose size stands is a clean migration, not a
        changed interface."""
        from ddd.compare import compare

        baseline, candidate = self.deliveries(tree, [8], ["N"])
        bag = DiagnosticBag()
        compare(self.archived(baseline), candidate, bag)
        assert checks(bag) == []

    def test_a_value_change_against_an_older_baseline_still_reports(self, tree: Path) -> None:
        """The deference is about the spelling only; a dimension of another size is a
        changed interface whichever format the baseline was dumped in."""
        from ddd.compare import compare

        baseline, candidate = self.deliveries(tree, [8], ["N"], value=12)
        bag = DiagnosticBag()
        compare(self.archived(baseline), candidate, bag)
        assert checks(bag) == ["changed-interface"]
        assert "shape: [N=12] != [8]" in messages(bag)


class TestTheListTable:
    def test_the_shape_column_shows_the_spelling(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from ddd.cli import main

        write_tree(
            tree,
            _vocabulary_project(declare("local", "Cells", dimensions=["PRESSURE_CELLS"])),
        )
        assert main(["list", str(tree / "project.ddd.json")]) == 0
        out = capsys.readouterr().out
        assert "[PRESSURE_CELLS]" in out

    def test_the_schema_command_offers_the_constants_kind(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from ddd.cli import main

        assert main(["schema", "constants"]) == 0
        schema = json.loads(capsys.readouterr().out)
        assert "constants" in schema["properties"]


class TestTheEditor:
    """Navigation, hover and rename around the constants, plus the standalone leniency."""

    def workspace(self, tmp_path: Path) -> Path:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "constants.ddd.json", "types.ddd.json", "a.ddd.json"),
                "constants.ddd.json": constants(
                    constant("PRESSURE_CELLS", 8, "cells of the manifold")
                ),
                "types.ddd.json": types(
                    struct_type(
                        "S_t",
                        value_member("raw", dimensions=["PRESSURE_CELLS"]),
                        value_member("plain", "uint8", dimensions=[2]),
                    )
                ),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Cells", dimensions=["PRESSURE_CELLS", 2]),
                    declare("local", "Ax", kind="axis", size="PRESSURE_CELLS", datatype="uint16"),
                ),
            },
        )
        return tmp_path / "p.ddd.json"

    def index_of(self, root: Path) -> Any:
        from ddd.lsp.navigation import index

        return index(load_workspace(root, DiagnosticBag()))

    def test_a_dimension_jumps_to_the_constant_that_states_it(self, tmp_path: Path) -> None:
        from ddd.lsp.navigation import definition
        from ddd.ranges import read

        built = self.index_of(self.workspace(tmp_path))
        path = tmp_path / "a.ddd.json"
        (site,) = definition(
            built, read(path, {}), path, "component.interface[0].definition.dimensions[0]"
        )
        assert site.path == tmp_path / "constants.ddd.json"
        assert site.pointer == "constants[0]"

    def test_an_axis_size_and_a_member_dimension_jump_too(self, tmp_path: Path) -> None:
        from ddd.lsp.navigation import definition
        from ddd.ranges import read

        built = self.index_of(self.workspace(tmp_path))
        path = tmp_path / "a.ddd.json"
        (site,) = definition(built, read(path, {}), path, "component.interface[1].definition.size")
        assert site.pointer == "constants[0]"
        types = tmp_path / "types.ddd.json"
        (site,) = definition(built, read(types, {}), types, "types[0].members[0].dimensions[0]")
        assert site.pointer == "constants[0]"

    def test_inside_the_constants_file_the_name_answers_for_itself(self, tmp_path: Path) -> None:
        from ddd.lsp.navigation import definition
        from ddd.ranges import read

        built = self.index_of(self.workspace(tmp_path))
        path = tmp_path / "constants.ddd.json"
        (site,) = definition(built, read(path, {}), path, "constants[0].name")
        assert site.pointer == "constants[0]"

    def test_a_name_nobody_declares_jumps_nowhere(self, tmp_path: Path) -> None:
        from ddd.lsp.navigation import definition
        from ddd.ranges import read

        root = self.workspace(tmp_path)
        path = tmp_path / "a.ddd.json"
        rewritten = json.loads(path.read_text(encoding="utf-8"))
        rewritten["component"]["interface"][0]["definition"]["dimensions"][0] = "MISSING"
        path.write_text(json.dumps(rewritten, indent=2), encoding="utf-8")
        built = self.index_of(root)
        found = definition(
            built, read(path, {}), path, "component.interface[0].definition.dimensions[0]"
        )
        assert found == []

    def test_an_integer_dimension_still_jumps_to_the_declaration(self, tmp_path: Path) -> None:
        """A number names no constant, so the wide rule answers: the object's producer."""
        from ddd.lsp.navigation import definition
        from ddd.ranges import read

        built = self.index_of(self.workspace(tmp_path))
        path = tmp_path / "a.ddd.json"
        (site,) = definition(
            built, read(path, {}), path, "component.interface[0].definition.dimensions[1]"
        )
        assert site.pointer == "component.interface[0].definition"

    def test_references_list_the_declaration_and_every_use(self, tmp_path: Path) -> None:
        from ddd.lsp.navigation import references
        from ddd.ranges import read

        built = self.index_of(self.workspace(tmp_path))
        path = tmp_path / "constants.ddd.json"
        found = references(built, read(path, {}), "constants[0].name")
        assert {(site.path.name, site.pointer) for site in found} == {
            ("constants.ddd.json", "constants[0]"),
            ("a.ddd.json", "component.interface[0].definition.dimensions[0]"),
            ("a.ddd.json", "component.interface[1].definition.size"),
            ("types.ddd.json", "types[0].members[0].dimensions[0]"),
        }

    def test_a_reference_from_an_undeclared_spelling_answers_nothing(self, tmp_path: Path) -> None:
        from ddd.lsp.navigation import references
        from ddd.ranges import read

        built = self.index_of(self.workspace(tmp_path))
        path = tmp_path / "a.ddd.json"
        rewritten = json.loads(path.read_text(encoding="utf-8"))
        rewritten["component"]["interface"][0]["definition"]["dimensions"][0] = "MISSING"
        path.write_text(json.dumps(rewritten, indent=2), encoding="utf-8")
        assert (
            references(
                built,
                read(path, {}),
                "component.interface[0].definition.dimensions[0]",
            )
            == []
        )

    def test_renaming_an_object_to_a_constant_name_is_refused(self, tmp_path: Path) -> None:
        """A rename that lands on a constant merges two identifiers in the generated c."""
        from ddd.lsp.navigation import rename_problem

        built = self.index_of(self.workspace(tmp_path))
        refused = rename_problem(built, "PRESSURE_CELLS")
        assert refused is not None
        assert "declared constant 'PRESSURE_CELLS'" in refused

    def hovered(self, tmp_path: Path, path: Path, pointer: str) -> Any:
        import io

        from ddd.lsp.server import Server
        from ddd.ranges import Document
        from test_lsp import answered, build_record, session

        build_record(tmp_path, tmp_path / "p.ddd.json")
        position = Document(path.read_text(encoding="utf-8")).range_of(pointer)["start"]
        writer = io.BytesIO()
        request = {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "textDocument/hover",
            "params": {"textDocument": {"uri": path.as_uri()}, "position": position},
        }
        Server(session(request), writer, root=tmp_path).run()
        (answer,) = answered(writer)
        return answer["result"]

    def test_hover_on_a_use_site_shows_the_constant(self, tmp_path: Path) -> None:
        self.workspace(tmp_path)
        result = self.hovered(
            tmp_path,
            tmp_path / "a.ddd.json",
            "component.interface[0].definition.dimensions[0]",
        )
        value = result["contents"]["value"]
        assert "**PRESSURE_CELLS** = 8" in value
        assert "cells of the manifold" in value

    def test_hover_in_the_constants_file_shows_the_entry(self, tmp_path: Path) -> None:
        self.workspace(tmp_path)
        result = self.hovered(tmp_path, tmp_path / "constants.ddd.json", "constants[0].name")
        assert "**PRESSURE_CELLS** = 8" in result["contents"]["value"]

    def test_hover_on_a_description_of_a_constant_says_nothing(self, tmp_path: Path) -> None:
        """Free text names no constant, and a constants file declares no data object."""
        self.workspace(tmp_path)
        assert (
            self.hovered(tmp_path, tmp_path / "constants.ddd.json", "constants[0].description")
            is None
        )

    def test_a_constants_file_alone_resolves_to_no_hover(self, tmp_path: Path) -> None:
        """No build and no project claim the file, so there is nothing to resolve against."""
        import io

        from ddd.lsp.server import Server
        from ddd.ranges import Document
        from test_lsp import answered, session

        write_tree(tmp_path, {"constants.ddd.json": constants(constant("PRESSURE_CELLS", 8))})
        path = tmp_path / "constants.ddd.json"
        position = Document(path.read_text(encoding="utf-8")).range_of("constants[0].name")["start"]
        writer = io.BytesIO()
        request = {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "textDocument/hover",
            "params": {"textDocument": {"uri": path.as_uri()}, "position": position},
        }
        Server(session(request), writer, root=tmp_path).run()
        (answer,) = answered(writer)
        assert answer["result"] is None

    def test_a_constant_without_a_description_hovers_without_one(self, tmp_path: Path) -> None:
        from ddd.lsp.hover import describe_constant

        dictionary, _ = run_analysis(
            tmp_path,
            {
                "project.ddd.json": project("P", "constants.ddd.json"),
                "constants.ddd.json": constants(constant("N", 4)),
            },
        )
        assert dictionary is not None
        assert describe_constant(dictionary, "N") == "**N** = 4 — declared constant"
        assert describe_constant(dictionary, "MISSING") is None

    def test_a_lonely_file_holds_the_unknown_constant_back(self, tmp_path: Path) -> None:
        """The seventh of the checks that need every component of a project."""
        from ddd.lsp import diagnostics as service

        write_tree(
            tmp_path,
            {
                "lonely.ddd.json": component(
                    "Lonely", declare("local", "X", dimensions=["ELSEWHERE"])
                )
            },
        )
        reports = service.collect([], [tmp_path / "lonely.ddd.json"])
        # 'X' is a producing declaration with no 'id', and that finding needs no other
        # component to be right either, so it is the one thing standalone mode still says.
        assert {entry["code"] for findings in reports.values() for entry in findings} == {
            "missing-id"
        }

    def test_a_lonely_file_still_reports_what_no_constant_is_needed_for(
        self, tmp_path: Path
    ) -> None:
        """The held back unknown-constant drops the declaration, not the whole file's
        checks: an init outside the datatype needs no other component to be wrong."""
        from ddd.lsp import diagnostics as service

        write_tree(
            tmp_path,
            {
                "lonely.ddd.json": component(
                    "Lonely", declare("local", "X", dimensions=["ELSEWHERE"], init=999)
                )
            },
        )
        reports = service.collect([], [tmp_path / "lonely.ddd.json"])
        assert {entry["code"] for findings in reports.values() for entry in findings} == {
            "init-invalid",
            "missing-id",
        }

    def test_exactly_nine_checks_need_every_component(self) -> None:
        """``incomplete-project`` is not one of them, and must not be.

        Every one of the nine can be its cause, and a declaration dropped for one of those in
        a file read on its own is not an omission: the constant, the raster or the type is
        declared, in a file only the project lists. So the analysis weighs the cause instead
        and says nothing when the run is itself the reason nobody reported it. What is left is
        a declaration a caller's own ``-W`` took out of the dictionary, which is as true of a
        component read alone as of a whole project - and silencing that with the nine left the
        listing a row short with nothing said at all.
        """
        from ddd.diagnostics import CHECKS

        assert {name for name, check in CHECKS.items() if check.needs_every_component} == {
            "unknown-type",
            "unknown-unit",
            "unknown-section",
            "unknown-constant",
            "unknown-raster",
            "missing-producer",
            "unknown-reference",
            "unused-output",
            "unknown-extension",
        }
