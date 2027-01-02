"""One test per consistency check."""

from __future__ import annotations

import ast
import re
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar, Final

import pytest

from conftest import (
    bits_member,
    checks,
    compiled,
    component,
    declare,
    messages,
    project,
    render_files,
    run_analysis,
    scalar_type,
    struct_type,
    types,
    value_member,
)
from ddd import analysis
from ddd.diagnostics import CHECKS, DiagnosticBag, Location, Severity
from ddd.models import Datatype
from ddd.models import conversion as conversion_module
from ddd.models import types as types_module
from ddd.models.common import InitProblem


def identifiers_added_under(root: Path) -> dict[str, list[str]]:
    """Every string literal handed to a ``.add(`` as its first argument, by where it is.

    Read as syntax rather than as text so that a spelling split over two lines, or one inside
    a comment, is counted the way python counts it. Nothing else in the package calls ``add``
    with a string literal - a set of paths takes a ``Path`` - so no filter on the receiver is
    needed, and an identifier built rather than written is simply invisible here, which is
    the honest answer for a walk over the source.
    """
    found: dict[str, list[str]] = {}
    for path in sorted(root.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            if not isinstance(node.func, ast.Attribute) or node.func.attr != "add":
                continue
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                where = f"{path.relative_to(root.parents[1]).as_posix()}:{node.lineno}"
                found.setdefault(first.value, []).append(where)
    return found


def two_components(*, a: list[dict], b: list[dict]) -> dict[str, object]:
    return {
        "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
        "a.ddd.json": component("A", *a),
        "b.ddd.json": component("B", *b),
    }


class TestProducersAndConsumers:
    def test_consistent_project_has_no_findings(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            two_components(a=[declare("output", "X")], b=[declare("input", "X")]),
        )
        assert dictionary is not None
        assert checks(bag) == []
        entry = dictionary.by_name["X"]
        assert entry.owner == "A"
        assert entry.consumers == ("B",)

    def test_multiple_producers(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(a=[declare("output", "X")], b=[declare("output", "X")]),
        )
        assert "multiple-producers" in checks(bag)
        assert "exactly one writer" in messages(bag)

    def test_missing_producer(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree, two_components(a=[declare("input", "X")], b=[declare("input", "X")])
        )
        assert checks(bag).count("missing-producer") == 2

    def test_unused_output_is_a_warning(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree, two_components(a=[declare("output", "X")], b=[declare("local", "Y")])
        )
        assert checks(bag) == ["unused-output"]
        assert next(iter(bag)).severity is Severity.WARNING

    def test_an_output_only_referred_to_is_said_to_be_declared_as_input_by_nobody(
        self, tree: Path
    ) -> None:
        """A reference is not a use, and the message says what the check counts. B's curve is over
        A's axis, which no ``input`` declaration names: B reads the curve, and the axis it is bound
        to is said to be declared as input by nobody, never to be read by nobody."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "Ax", "uint16", kind="axis", size=4)],
                b=[declare("local", "Gain", "uint16", kind="curve", axis="Ax")],
            ),
        )
        (finding,) = bag
        assert finding.check == "unused-output"
        assert finding.message == (
            "'Ax' is written by component 'A' but declared as input by nobody"
        )
        assert "read by nobody" not in finding.message

    def test_unused_local_is_fine(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree, two_components(a=[declare("local", "X")], b=[declare("local", "Y")])
        )
        assert checks(bag) == []

    def test_local_conflict(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree, two_components(a=[declare("local", "X")], b=[declare("input", "X")])
        )
        assert checks(bag) == ["local-conflict"]

    @pytest.mark.parametrize(
        ("scope", "check", "message", "note"),
        [
            (
                "output",
                "multiple-producers",
                "'X' is written by component 'A' and by component 'B'; exactly one writer is "
                "allowed",
                "also written here",
            ),
            (
                "local",
                "local-conflict",
                "'X' is local to component 'B' but is also declared as local by component 'A'",
                "declared local here",
            ),
        ],
        ids=["output", "local"],
    )
    def test_a_clash_stands_at_the_declaration_loaded_second_and_notes_the_first(
        self, tree: Path, scope: str, check: str, message: str, note: str
    ) -> None:
        """The finding stands at the declaration the project loads second, and its note at the
        one it loads first: the checks page tells it of the two writers of
        ``examples/inconsistent``, and it holds of two ``local`` declarations alike. The project
        includes ``b.ddd.json`` before ``a.ddd.json``, so that the order of loading is not the
        order of the components' names, and the two declarations are alike, so that no
        difference between them adds a finding. That nobody reads the output is a finding of
        its own, set aside here."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "b.ddd.json", "a.ddd.json"),
                "a.ddd.json": component("A", declare(scope, "X")),
                "b.ddd.json": component("B", declare(scope, "X")),
            },
            severities=["unused-output=ignore"],
        )
        found = [
            (
                finding.check,
                finding.location and finding.location.path.name,
                finding.message,
                [(text, where and where.path.name) for text, where in finding.notes],
            )
            for finding in bag
        ]
        assert found == [(check, "a.ddd.json", message, [(note, "b.ddd.json")])]

    @pytest.mark.parametrize("order", [("a.ddd.json", "b.ddd.json"), ("b.ddd.json", "a.ddd.json")])
    @pytest.mark.parametrize("local", ["A", "B"])
    def test_a_silenced_clash_leaves_the_local_declaration_owning_the_object(
        self, tree: Path, local: str, order: tuple[str, str]
    ) -> None:
        """With the finding relaxed, whose definition is generated is still a decision.

        Two producing declarations of one name, one of them ``local``: the ``local`` one owns
        the object, whichever of the two files the project includes first, so the same two
        files generate the same header whatever order a third file lists them in. It is
        declared by the component first by name, and by the one last by name, so that it owns
        by its scope and not by its name.
        """

        def declaring(name: str) -> dict[str, Any]:
            if name == local:
                return component(name, declare("local", "X", unit="rpm"))
            return component(name, declare("output", "X", unit="Hz"))

        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", *order),
                "a.ddd.json": declaring("A"),
                "b.ddd.json": declaring("B"),
            },
            severities=["local-conflict=ignore", "definition-mismatch=ignore"],
        )
        assert dictionary is not None
        entry = dictionary.by_name["X"]
        assert (entry.owner, entry.local, entry.unit) == (local, True, "rpm")

    @pytest.mark.parametrize("order", [("a.ddd.json", "b.ddd.json"), ("b.ddd.json", "a.ddd.json")])
    def test_two_locals_of_one_name_are_owned_by_the_first_component_in_name_order(
        self, tree: Path, order: tuple[str, str]
    ) -> None:
        """Two locals are the same clash, with nothing to prefer between them but a name."""
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", *order),
                "a.ddd.json": component("A", declare("local", "X", unit="rpm")),
                "b.ddd.json": component("B", declare("local", "X", unit="Hz")),
            },
            severities=["local-conflict=ignore", "definition-mismatch=ignore"],
        )
        assert dictionary is not None
        assert dictionary.by_name["X"].owner == "A"

    def test_duplicate_declaration_in_one_component(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X"), declare("input", "X")], b=[declare("input", "X")]
            ),
        )
        assert "duplicate-declaration" in checks(bag)
        assert "declares 'X' twice (as output and as input)" in messages(bag)

    def test_the_second_declaration_is_ignored_by_every_check(self, tree: Path) -> None:
        """ "Ignored for the rest of the run" was only mostly true.

        The three checks that walk a component's interface of their own - its units, its
        sections and its rasters - walked the repeat as well, so a copied declaration was
        answered with a list of mistakes in a declaration the run does not read, none of
        which the reader can fix other than by deleting the copy the first finding names.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "units.ddd.json", "a.ddd.json", "b.ddd.json"),
                "units.ddd.json": {"units": [{"unit": "rpm"}]},
                "a.ddd.json": component(
                    "A",
                    declare("output", "X", unit="rpm"),
                    declare("input", "X", unit="nope", section=".nowhere", raster="never"),
                ),
                "b.ddd.json": component("B", declare("input", "X", unit="rpm")),
            },
        )
        assert checks(bag) == ["duplicate-declaration"], messages(bag)


class TestDefinitionAgreement:
    def test_datatype_mismatch(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", datatype="uint8")],
                b=[declare("input", "X", datatype="uint16")],
            ),
        )
        assert "definition-mismatch" in checks(bag)
        assert "datatype: uint16 != uint8" in messages(bag)
        (finding,) = bag
        assert (finding.location.path.name, finding.location.pointer) == (
            "b.ddd.json",
            "component.interface[0].definition",
        )

    def test_unit_mismatch(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", unit="Hz")], b=[declare("input", "X", unit="1/s")]
            ),
        )
        assert "unit: '1/s' != 'Hz'" in messages(bag)

    def test_scaling_mismatch(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", conversion={"factor": 0.5})],
                b=[declare("input", "X", conversion={"factor": 0.25})],
            ),
        )
        assert "conversion: linear(factor=0.25, offset=0) != linear(factor=0.5" in messages(bag)

    def test_dimension_mismatch(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(a=[declare("output", "X", dimensions=[4])], b=[declare("input", "X")]),
        )
        assert "shape: scalar != [4]" in messages(bag)

    def test_the_producer_is_the_reference(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("input", "X", datatype="uint16")),
                "b.ddd.json": component("B", declare("output", "X", datatype="uint8")),
            },
        )
        assert "'X' is declared differently by component 'A' than by 'B'" in messages(bag)

    def test_description_may_differ(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", description="one")],
                b=[declare("input", "X", description="another")],
            ),
        )
        assert checks(bag) == []

    def test_a_consumer_may_not_state_an_initial_value(self, tree: Path) -> None:
        """Not a disagreement to be settled, but a claim over somebody else's storage.

        Which component a variable starts out belonging to is not a matter of opinion: the one
        that writes it decides, and a reader saying otherwise is wrong rather than outvoted.
        """
        dictionary, bag = run_analysis(
            tree,
            two_components(a=[declare("output", "X", init=1)], b=[declare("input", "X", init=2)]),
        )
        assert checks(bag) == ["consumer-storage"]
        assert dictionary is not None
        assert dictionary.by_name["X"].init == 1

    def test_a_producer_states_its_initial_value_freely(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(a=[declare("output", "X", init=1)], b=[declare("input", "X")]),
        )
        assert checks(bag) == []

    def test_condition_mismatch_is_only_a_warning(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", condition="defined(A)")],
                b=[declare("input", "X", condition="defined(B)")],
            ),
        )
        assert checks(bag) == ["condition-mismatch"]

    def test_conditions_that_differ_in_their_spaces_alone_are_no_mismatch(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", condition="defined(A)&&B>1")],
                b=[declare("input", "X", condition="defined(A) && B > 1")],
            ),
        )
        assert checks(bag) == []

    def test_a_condition_nobody_wrote_is_spelled_as_the_comparison_spells_one(
        self, tree: Path
    ) -> None:
        """One rule, one spelling: ``none``, as every absent value in a finding is spelled.

        The two reports that mention a condition - this one and ``changed-condition``, which
        says that one became another - each had a helper of their own, and one of them wrote
        "no condition" into a sentence that already says the word: "uses condition no
        condition while 'A' uses 'defined(A)'".
        """
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", condition="defined(A)")], b=[declare("input", "X")]
            ),
        )
        assert checks(bag) == ["condition-mismatch"]
        assert "component 'B' uses condition none while 'A' uses 'defined(A)'" in messages(bag)

    @staticmethod
    def referring(
        tree: Path, curve: str | None, axis: str | None, speed: str | None = None
    ) -> DiagnosticBag:
        """A curve over an axis indexed by a measurement, each under the condition it is given."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Speed", condition=speed),
                    declare(
                        "local", "Ax", "uint16", condition=axis, kind="axis", size=2, input="Speed"
                    ),
                    declare("local", "Cv", "uint8", condition=curve, kind="curve", axis="Ax"),
                ),
            },
        )
        return bag

    def test_an_unconditional_curve_over_a_conditional_axis_is_a_condition_mismatch(
        self, tree: Path
    ) -> None:
        """A build lacking ``F`` holds ``Cv`` but not ``Ax``, and names it from the a2l."""
        bag = self.referring(tree, None, "defined(F)", "defined(F)")
        assert checks(bag) == ["condition-mismatch"]
        assert (
            "'Cv' under none refers to 'Ax' under 'defined(F)'; where the build holds 'Cv' and "
            "not 'Ax', the a2l leaves out 'Cv', or its reference to 'Ax'"
        ) in messages(bag)
        assert [diagnostic.severity for diagnostic in bag] == [Severity.WARNING]

    def test_an_axis_over_a_conditional_input_is_a_condition_mismatch(self, tree: Path) -> None:
        bag = self.referring(tree, None, None, "defined(F)")
        assert checks(bag) == ["condition-mismatch"]
        assert "'Ax' under none refers to 'Speed' under 'defined(F)'" in messages(bag)

    def test_a_curve_under_another_condition_than_its_axis_is_a_condition_mismatch(
        self, tree: Path
    ) -> None:
        bag = self.referring(tree, "defined(G)", "defined(F)", "defined(F)")
        assert checks(bag) == ["condition-mismatch"]
        assert "'Cv' under 'defined(G)' refers to 'Ax' under 'defined(F)'" in messages(bag)

    def test_references_that_share_a_condition_or_point_at_an_unconditional_are_fine(
        self, tree: Path
    ) -> None:
        assert checks(self.referring(tree, "defined(F)", "defined(F)", "defined(F)")) == []
        assert checks(self.referring(tree, "defined(F)", None, None)) == []
        assert checks(self.referring(tree, None, None, None)) == []
        assert checks(self.referring(tree, "F>1", "F > 1", "F >1")) == []

    def test_a_reference_mismatch_is_filed_on_the_referring_declaration(self, tree: Path) -> None:
        bag = self.referring(tree, None, "defined(F)", "defined(F)")
        (finding,) = bag
        assert finding.location.pointer == "component.interface[2].definition"


class TestInputUnits:
    """An axis and the measurement indexing it are one quantity, so they state one unit."""

    @staticmethod
    def indexed(
        tree: Path,
        measurement: dict[str, Any],
        axis: dict[str, Any],
        severities: tuple[str, ...] = (),
        *,
        strict: bool = False,
    ) -> DiagnosticBag:
        """An axis over a measurement, each declared with the keys it is given."""
        axis = {"datatype": "uint16", **axis}
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Speed", **measurement),
                    declare(
                        "local",
                        "Ax",
                        axis.pop("datatype"),
                        kind="axis",
                        size=2,
                        input="Speed",
                        **axis,
                    ),
                ),
            },
            severities=severities,
            strict=strict,
        )
        return bag

    def test_an_axis_and_its_input_in_different_units_is_a_warning(self, tree: Path) -> None:
        """The trigger of the finding: rpm counted by a ``uint8``, over an axis in Hz."""
        bag = self.indexed(
            tree,
            {"unit": "rpm", "conversion": {"kind": "linear", "factor": 100}},
            {"unit": "Hz", "datatype": "float32"},
        )
        assert checks(bag) == ["input-mismatch"]
        (finding,) = bag
        assert finding.severity is Severity.WARNING
        assert finding.message == (
            "the axis 'Ax' is in 'Hz' but its input 'Speed' is in 'rpm'; the a2l writes "
            "both, and ASAP2 expects the two conversions to lead to the same result"
        )
        assert finding.location.pointer == "component.interface[1].definition.input"

    def test_the_conversions_differing_too_is_a_note_of_the_warning(self, tree: Path) -> None:
        bag = self.indexed(
            tree,
            {"unit": "rpm", "conversion": {"kind": "linear", "factor": 100}},
            {"unit": "Hz"},
        )
        (finding,) = bag
        assert [text for text, _ in finding.notes] == [
            "the input is declared here",
            "the conversions differ too: 'Ax' is identity, 'Speed' is linear(factor=100, offset=0)",
        ]
        assert finding.notes[0][1] is not None
        assert finding.notes[1][1] is None

    def test_the_conversion_of_an_enum_is_named_in_the_note_beside_an_identity(
        self, tree: Path
    ) -> None:
        """An enum is a conversion of its own, which differs from the identity of the axis and
        is told by its name."""
        enum = {"kind": "enum", "name": "Mode_t", "enumerators": {"OFF": 0, "ON": 1}}
        bag = self.indexed(
            tree, {"unit": "rpm", "datatype": "uint8", "conversion": enum}, {"unit": "Hz"}
        )
        (finding,) = bag
        assert [text for text, _ in finding.notes][1:] == [
            "the conversions differ too: 'Ax' is identity, 'Speed' is enum(Mode_t)"
        ]

    def test_an_axis_and_the_input_of_another_component_are_compared_too(self, tree: Path) -> None:
        """The two are one quantity wherever each is declared: the finding is filed on the
        axis's declaration, and the note leads to the declaration of the input, which is in the
        other file."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("output", "Speed", "uint8", unit="rpm"),
                ),
                "b.ddd.json": component(
                    "B",
                    declare("input", "Speed", "uint8", unit="rpm"),
                    declare("local", "Ax", "uint16", kind="axis", size=2, input="Speed", unit="Hz"),
                ),
            },
        )
        assert checks(bag) == ["input-mismatch"]
        (finding,) = bag
        assert finding.location.path == tree / "b.ddd.json"
        assert finding.location.pointer == "component.interface[1].definition.input"
        (_, input_location), *_ = finding.notes
        assert input_location is not None
        assert input_location.path == tree / "a.ddd.json"

    def test_the_same_conversion_leaves_one_note_only(self, tree: Path) -> None:
        bag = self.indexed(tree, {"unit": "rpm"}, {"unit": "Hz"})
        (finding,) = bag
        assert [text for text, _ in finding.notes] == ["the input is declared here"]

    def test_the_same_unit_under_other_conversions_is_no_finding(self, tree: Path) -> None:
        """A different datatype and scaling on one unit is legitimate, and says nothing."""
        bag = self.indexed(
            tree,
            {"unit": "rpm", "conversion": {"kind": "linear", "factor": 100}},
            {"unit": "rpm", "datatype": "float32"},
        )
        assert checks(bag) == []

    def test_a_side_stating_no_unit_defers_to_the_other(self, tree: Path) -> None:
        assert checks(self.indexed(tree, {"unit": "rpm"}, {})) == []
        assert checks(self.indexed(tree, {}, {"unit": "Hz"})) == []
        assert checks(self.indexed(tree, {}, {})) == []

    def test_the_units_a_type_fixes_are_compared_too(self, tree: Path) -> None:
        """A unit and a conversion come from the scalar type a declaration names."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": types(
                    scalar_type(
                        "Rpm_t", "uint8", unit="rpm", conversion={"kind": "linear", "factor": 100}
                    ),
                    scalar_type("Hz_t", "uint16", unit="Hz"),
                ),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Speed", typename="Rpm_t"),
                    declare("local", "Ax", typename="Hz_t", kind="axis", size=2, input="Speed"),
                ),
            },
        )
        assert checks(bag) == ["input-mismatch"]
        (finding,) = bag
        assert "the axis 'Ax' is in 'Hz' but its input 'Speed' is in 'rpm'" in finding.message
        assert "'Ax' is identity, 'Speed' is linear(factor=100, offset=0)" in finding.notes[1][0]

    def test_an_axis_without_an_input_is_no_finding(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "Ax", "uint16", kind="axis", size=2, unit="Hz")
                ),
            },
        )
        assert checks(bag) == []

    def test_the_warning_stops_a_strict_run_and_can_be_relaxed(self, tree: Path) -> None:
        assert CHECKS["input-mismatch"].default_severity is Severity.WARNING
        assert CHECKS["input-mismatch"].overridable
        axis = {"unit": "Hz"}
        strict = self.indexed(tree, {"unit": "rpm"}, axis, strict=True)
        assert [diagnostic.severity for diagnostic in strict] == [Severity.ERROR]
        relaxed = self.indexed(tree, {"unit": "rpm"}, axis, ("input-mismatch=ignore",), strict=True)
        assert checks(relaxed) == []


class TestAReadersPresentationUnderASilentProducer:
    """The a2l takes how it presents an object from the producer alone, so a reader's ``format`` or
    ``display_identifier`` that the producer leaves unstated reaches nothing:
    ``presentation-ignored`` says so, an info, at the key the reader wrote."""

    @staticmethod
    def shared(
        tree: Path,
        producer: dict[str, Any],
        reader: dict[str, Any],
        severities: tuple[str, ...] = (),
        *,
        strict: bool = False,
    ) -> tuple[Any, DiagnosticBag]:
        """A writes 'X' with the keys ``producer`` gives it, B reads it with ``reader``'s."""
        return run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X", **producer)),
                "b.ddd.json": component("B", declare("input", "X", **reader)),
            },
            severities=severities,
            strict=strict,
        )

    def test_a_readers_format_under_a_silent_producer_is_an_info_at_the_key(
        self, tree: Path
    ) -> None:
        dictionary, bag = self.shared(tree, {}, {"a2l": {"format": "%8.3"}})
        (finding,) = bag
        assert finding.check == "presentation-ignored"
        assert finding.severity is Severity.INFO
        assert finding.message == (
            "'X': component 'B' specifies a2l format '%8.3', which the a2l does not use: the "
            "producer 'A' specifies none"
        )
        assert finding.location.path.name == "b.ddd.json"
        assert finding.location.pointer == "component.interface[0].definition.a2l.format"
        ((note, place),) = finding.notes
        assert note == "reference declaration"
        assert place is not None
        assert place.path.name == "a.ddd.json"
        assert place.pointer == "component.interface[0].definition"
        assert dictionary is not None
        assert dictionary.by_name["X"].a2l.format is None

    def test_a_readers_display_identifier_under_a_silent_producer_likewise(
        self, tree: Path
    ) -> None:
        dictionary, bag = self.shared(tree, {}, {"a2l": {"display_identifier": "Xd"}})
        (finding,) = bag
        assert finding.check == "presentation-ignored"
        assert finding.message == (
            "'X': component 'B' specifies a2l display_identifier 'Xd', which the a2l does not "
            "use: the producer 'A' specifies none"
        )
        assert finding.location.pointer == (
            "component.interface[0].definition.a2l.display_identifier"
        )
        assert dictionary is not None
        assert dictionary.by_name["X"].a2l.display_identifier is None

    def test_each_key_ignored_is_a_finding_of_its_own(self, tree: Path) -> None:
        _, bag = self.shared(tree, {}, {"a2l": {"format": "%8.3", "display_identifier": "Xd"}})
        assert checks(bag) == ["presentation-ignored", "presentation-ignored"]
        assert sorted(finding.location.pointer.rsplit(".", 1)[1] for finding in bag) == [
            "display_identifier",
            "format",
        ]

    def test_a_key_the_producer_states_is_storage_mismatchs_and_not_this(self, tree: Path) -> None:
        """Two stated answers disagree, and the producer's is used: ``storage-mismatch`` says so,
        and only the key the producer leaves unstated is this check's."""
        _, bag = self.shared(
            tree,
            {"a2l": {"format": "%4.1"}},
            {"a2l": {"format": "%8.3", "display_identifier": "Xd"}},
        )
        assert sorted(checks(bag)) == ["presentation-ignored", "storage-mismatch"]
        (ignored,) = (finding for finding in bag if finding.check == "presentation-ignored")
        assert ignored.location.pointer.endswith(".definition.a2l.display_identifier")

    def test_a_reader_agreeing_with_the_producer_is_no_finding(self, tree: Path) -> None:
        _, bag = self.shared(tree, {"a2l": {"format": "%8.3"}}, {"a2l": {"format": "%8.3"}})
        assert checks(bag) == []

    def test_a_reader_stating_only_export_is_no_finding(self, tree: Path) -> None:
        """``export`` is everybody's answer, combined rather than taken from the producer."""
        _, bag = self.shared(tree, {}, {"a2l": {"export": True}})
        assert checks(bag) == []

    def test_a_second_writer_is_no_reader(self, tree: Path) -> None:
        """Two writers are ``multiple-producers``, an error whatever else they state: what the
        second states of the a2l is that finding's, and this check is a reader's."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X")], b=[declare("output", "X", a2l={"format": "%8.3"})]
            ),
            severities=["multiple-producers=warning"],
        )
        assert sorted(checks(bag)) == ["multiple-producers", "unused-output"]

    def test_with_no_producer_there_is_no_silence_to_be_ignored_under(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("input", "X", a2l={"format": "%8.3"})], b=[declare("input", "X")]
            ),
        )
        assert checks(bag) == ["missing-producer", "missing-producer"]

    def test_a_structured_objects_reader_is_not_told(self, tree: Path) -> None:
        """The a2l writes a structured object's members, and the presentation a declaration of
        the object states is used by none of them, the producer's included: the reason the info
        gives would not be the reason."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json", "b.ddd.json"),
                "t.ddd.json": types(struct_type("S_t", value_member("v"))),
                "a.ddd.json": component("A", declare("output", "S", typename="S_t")),
                "b.ddd.json": component(
                    "B",
                    declare(
                        "input",
                        "S",
                        typename="S_t",
                        a2l={"format": "%8.3", "display_identifier": "Sd"},
                    ),
                ),
            },
        )
        assert checks(bag) == []

    def test_a_structured_objects_two_answers_are_not_compared(self, tree: Path) -> None:
        """Nor is ``storage-mismatch`` told of a structured object, whose message would say the
        producer's value is used, though the a2l describes the members and presents the object by
        none of its declarations: a producer's ``%5.1`` against a reader's ``%8.3``, and two display
        identifiers, are no finding."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json", "b.ddd.json"),
                "t.ddd.json": types(struct_type("S_t", value_member("v"))),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "S",
                        typename="S_t",
                        a2l={"format": "%5.1", "display_identifier": "Sa"},
                    ),
                ),
                "b.ddd.json": component(
                    "B",
                    declare(
                        "input",
                        "S",
                        typename="S_t",
                        a2l={"format": "%8.3", "display_identifier": "Sb"},
                    ),
                ),
            },
        )
        assert checks(bag) == []

    def test_the_info_can_be_relaxed_and_strict_leaves_it_an_info(self, tree: Path) -> None:
        info = CHECKS["presentation-ignored"]
        assert info.default_severity is Severity.INFO
        assert info.overridable
        assert not info.needs_every_component
        reader = {"a2l": {"format": "%8.3"}}
        _, strict = self.shared(tree / "strict", {}, reader, strict=True)
        assert [finding.severity for finding in strict] == [Severity.INFO]
        _, relaxed = self.shared(tree / "relaxed", {}, reader, ("presentation-ignored=ignore",))
        assert checks(relaxed) == []


class TestValueChecks:
    def test_init_out_of_range(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree, two_components(a=[declare("local", "X", init=300)], b=[declare("local", "Y")])
        )
        assert checks(bag) == ["init-invalid"]
        assert "does not fit into uint8 (0 .. 255)" in messages(bag)

    def test_fractional_init_for_an_integer(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree, two_components(a=[declare("local", "X", init=1.5)], b=[declare("local", "Y")])
        )
        assert "written as a fractional number" in messages(bag)

    def test_float_init_is_accepted_for_a_float(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype="float32", init=1.5)],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == []

    def test_a_float32_init_that_rounds_to_zero_is_refused(self, tree: Path) -> None:
        """Inside the magnitude the datatype states, and past the precision it has: the
        literal reaches the generated c as ``1e-50F``, which gcc refuses with ``floating
        constant truncated to zero`` under the warning set the artefacts page verifies with.
        The number the storage would hold is not the number the description states."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype="float32", init=1e-50)],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["init-invalid"]
        assert "init value 1e-50 rounds to zero in float32" in messages(bag)
        assert "definition.init" in messages(bag)

    def test_a_float32_init_in_the_subnormal_range_is_kept(self, tree: Path) -> None:
        """A denormal is a number float32 holds, not a number it loses: 1e-40 compiles."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype="float32", init=1e-40)],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == []

    def _table(self, tree: Path, datatype: str, init: list[Any]) -> DiagnosticBag:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[
                    declare(
                        "local",
                        "T",
                        datatype,
                        kind="value_block",
                        dimensions=[len(init)],
                        init=init,
                    )
                ],
                b=[declare("local", "Y")],
            ),
        )
        return bag

    def test_a_table_typed_one_datatype_too_narrow_is_one_finding(self, tree: Path) -> None:
        """Every element is the same mistake, made once: the datatype of the declaration.
        Reported per element, a ``uint8[4096]`` of 300s was 4096 identical lines at one
        pointer, half a megabyte of text, and 4096 diagnostics on one range in the editor."""
        bag = self._table(tree, "uint8", [300] * 8)
        assert checks(bag) == ["init-invalid"]
        assert (
            "definition.init: error[init-invalid]: init value 300 does not fit into uint8 "
            "(0 .. 255); 8 of the 8 init values are wrong this way" in messages(bag)
        ), messages(bag)

    def test_the_folded_finding_names_the_values_that_differ(self, tree: Path) -> None:
        bag = self._table(tree, "uint8", [300, 4, 301, 302, 303, 5])
        assert checks(bag) == ["init-invalid"]
        assert (
            "init value 300 does not fit into uint8 (0 .. 255); 4 of the 6 init values are "
            "wrong this way, the others: 301, 302, 303" in messages(bag)
        ), messages(bag)

    def test_the_folded_finding_names_three_of_the_others_and_no_more(self, tree: Path) -> None:
        bag = self._table(tree, "uint8", [300, 301, 302, 303, 304])
        assert checks(bag) == ["init-invalid"]
        assert (
            "init value 300 does not fit into uint8 (0 .. 255); 5 of the 5 init values are "
            "wrong this way, the others: 301, 302, 303" in messages(bag)
        ), messages(bag)
        assert "304" not in messages(bag), messages(bag)

    def test_one_offending_value_still_reads_as_one(self, tree: Path) -> None:
        bag = self._table(tree, "uint8", [1, 300, 3])
        assert checks(bag) == ["init-invalid"]
        assert "init value 300 does not fit into uint8 (0 .. 255)" in messages(bag)
        assert "init values" not in messages(bag), messages(bag)

    def test_two_ways_of_being_wrong_are_still_two_findings(self, tree: Path) -> None:
        """The fold is per way of being wrong, not per declaration: a value the storage
        cannot reach and a value it rounds away are two different answers."""
        bag = self._table(tree, "float32", [1e39, 1e39, 1e-50])
        assert checks(bag) == ["init-invalid", "init-invalid"]
        assert "does not fit into float32" in messages(bag), messages(bag)
        assert "2 of the 3 init values are wrong this way" in messages(bag), messages(bag)
        assert "init value 1e-50 rounds to zero in float32" in messages(bag), messages(bag)

    def test_a_fractional_table_on_an_integer_datatype_is_one_finding(self, tree: Path) -> None:
        bag = self._table(tree, "uint8", [1.5] * 8)
        assert checks(bag) == ["init-invalid"]
        assert (
            "init value 1.5 is written as a fractional number, but 'T' has the integer "
            "datatype uint8; 8 of the 8 init values are wrong this way" in messages(bag)
        ), messages(bag)

    def test_a_table_of_values_that_are_no_truth_values_is_one_finding(self, tree: Path) -> None:
        bag = self._table(tree, "boolean", [2.0, 3.0])
        assert checks(bag) == ["init-invalid"]
        assert (
            "init value 2.0 is not a valid bool; 2 of the 2 init values are wrong this way, "
            "the others: 3.0" in messages(bag)
        ), messages(bag)

    def test_a_float32_init_of_zero_is_kept(self, tree: Path) -> None:
        """Zero rounds to zero and is meant to: only a value the author wrote as something
        else and the storage turns into nothing is a mistake."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype="float32", init=0.0)],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == []

    def test_a_float64_init_of_the_same_magnitude_is_kept(self, tree: Path) -> None:
        """The rule is the storage's, not the number's: float64 holds 1e-50 exactly as the
        description wrote it."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype="float64", init=1e-50)],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == []

    def test_array_element_out_of_range(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", dimensions=[3], init=[1, 2, 999])],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["init-invalid"]

    def test_init_shape_against_the_declared_dimensions(self, tree: Path) -> None:
        """The wrong shape is init-invalid at the init, like the curve and map path."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", dimensions=[2], init=[1, 2, 3])],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["init-invalid"]
        assert "init has 3 elements, expected 2" in messages(bag)
        assert "definition.init" in messages(bag)

    def test_init_list_for_a_scalar(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(a=[declare("local", "X", init=[1, 2])], b=[declare("local", "Y")]),
        )
        assert checks(bag) == ["init-invalid"]
        assert "init is a list but the object is a scalar" in messages(bag)

    def test_a_list_nested_one_level_too_deep_names_the_element(self, tree: Path) -> None:
        """The object here is an array; it is its *element* that has no further dimension.

        Reported as "the object is a scalar" it was a plain untruth about a declaration that
        states ``"dimensions": [2]`` two lines above, and left the author looking for the
        scalar they had not written.
        """
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", dimensions=[2], init=[[1], [2]])],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["init-invalid"]
        assert "element [0] is a list but the shape has no further dimension" in messages(bag)

    def test_a_row_of_the_wrong_length_is_counted_at_that_row(self, tree: Path) -> None:
        """The same reading one dimension up: the init has two rows as the shape asks, and
        the row named is the one holding three values where the shape allows two."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", dimensions=[2, 2], init=[[1, 2], [3, 4, 5]])],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["init-invalid"]
        assert "element [1] has 3 elements, expected 2" in messages(bag)

    @pytest.mark.parametrize(
        ("dimensions", "init", "said"),
        [
            ([2, 3], [[1, 2], [3, 4], [5, 6]], "init has 3 elements, expected 2"),
            ([3, 2], [[1, 2, 3], [4, 5, 6]], "init has 2 elements, expected 3"),
            (
                [2, 3, 4],
                [1, 2],
                "element [0] must be a list of 3 elements; only the whole init may be a single "
                "scalar",
            ),
        ],
    )
    def test_an_init_is_counted_against_the_first_dimension_left_at_each_level(
        self, tree: Path, dimensions: list[int], init: list[Any], said: str
    ) -> None:
        """An init is a list of the first dimension's count, each element of it a list of the
        next one's, and so on. The first two inits hold their rows the other way round from
        their shapes, and neither shape is square, so the count the top is held to is the first
        dimension and not the last. In the third, a number stands where a list of three rows
        of four belongs, and it is asked to be a list of the three, the dimension next in line,
        and not of the last one's four."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", dimensions=dimensions, init=init)],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["init-invalid"]
        assert said in messages(bag)

    def test_a_conversion_whose_derived_limits_overflow_is_refused(self, tree: Path) -> None:
        """float64 under a factor of 1.8 runs past the largest float there is.

        Resolving it would construct limits of infinity, which would abort the whole run with
        a validation error; the pair is refused where it is written and the run reports
        everything else.
        """
        dictionary, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype="float64", conversion={"factor": 1.8})],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["schema"]
        (refused,) = bag
        # The remedy named: stated limits take the pair.
        assert refused.message == (
            "the limits derived from 'float64' and this conversion are not finite; state finite "
            "limits beside it"
        )
        assert "definition.conversion" in messages(bag)
        assert dictionary is not None
        assert [entry.name for entry in dictionary.objects] == ["Y"]

    def test_limits_stated_beside_a_conversion_that_overflows_are_taken(self, tree: Path) -> None:
        """A ``float64`` in degF derives limits past the largest float, and stated limits are what
        the object resolves to: nothing infinite reaches the dictionary or the a2l, so the
        declaration that states them is taken."""
        degf = {"factor": 1.8, "offset": 32}
        dictionary, bag = run_analysis(
            tree,
            two_components(
                a=[
                    declare(
                        "local",
                        "X",
                        datatype="float64",
                        unit="degF",
                        conversion=degf,
                        limits={"min": -100, "max": 500},
                    )
                ],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == [], messages(bag)
        assert dictionary is not None
        (resolved,) = [entry for entry in dictionary.objects if entry.name == "X"]
        assert resolved.limits.as_tuple() == (-100, 500)
        a2l = next(
            file.content
            for file in render_files(dictionary, tree / "gen")
            if file.path.suffix == ".a2l"
        )
        record = a2l.split("/begin MEASUREMENT X ")[1].split("/end MEASUREMENT")[0]
        assert re.search(r"FLOAT64_IEEE \S+ 0 0 -100 500\n", record), record

    def test_a_declaration_leaving_the_limits_to_another_is_still_refused(self, tree: Path) -> None:
        """Asked where the pair is written, of that declaration alone, as the models ask it of a
        definition (``definition_problem``): a reader that leaves its limits to the writer derives
        them past the largest float, and states the writer's to be taken."""
        degf = {"factor": 1.8, "offset": 32}
        _, bag = run_analysis(
            tree,
            two_components(
                a=[
                    declare(
                        "output",
                        "X",
                        datatype="float64",
                        conversion=degf,
                        limits={"min": -100, "max": 500},
                    )
                ],
                b=[declare("input", "X", datatype="float64", conversion=degf)],
            ),
        )
        assert checks(bag) == ["schema"]
        (refused,) = bag
        assert refused.location is not None
        assert refused.location.path.name == "b.ddd.json"
        assert refused.location.pointer == "component.interface[0].definition.conversion"
        assert "this conversion are not finite" in refused.message

    def test_limits_outside_the_datatype_range(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", limits={"min": 0, "max": 1000})],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["limits-out-of-range"]

    def test_limits_exactly_on_the_range_are_fine(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", limits={"min": 0, "max": 255})],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == []

    def test_a_limit_stated_as_the_unrounded_product_is_still_on_the_range(
        self, tree: Path
    ) -> None:
        """A limit stated as the unrounded product is on the range the rounded end bounds.

        ``7.6499999999999995`` is what 255 counts of 0.03 compute to, so it is what an a2l and a
        dumped dictionary hold wherever that product was written unrounded, and what an author
        copies from there into a ``limits``. The derived end is ``7.65``, a hair above it, so a
        limit stated as the product is on the range, and a file stating it has no finding.
        """
        _, bag = run_analysis(
            tree,
            two_components(
                a=[
                    declare(
                        "local",
                        "X",
                        conversion={"factor": 0.03},
                        limits={"min": 0, "max": 7.6499999999999995},
                    )
                ],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == []

    def test_reserved_variable_name(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree, two_components(a=[declare("local", "volatile")], b=[declare("local", "Y")])
        )
        assert checks(bag) == ["reserved-identifier"]

    def test_reserved_component_name(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("_Bad", declare("local", "X")),
            },
        )
        assert "reserved-identifier" in checks(bag)

    def test_reserved_project_name(self, tree: Path) -> None:
        """The project name becomes the a2l PROJECT and MODULE, so it is screened too."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("register", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert checks(bag) == ["reserved-identifier"]
        assert "project name 'register' is reserved by the c language" in messages(bag)
        finding = next(iter(bag))
        assert finding.location is not None
        assert finding.location.pointer == "project.name"
        assert finding.location.path.name == "project.ddd.json"

    def test_names_differing_only_in_case(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree, two_components(a=[declare("local", "Speed")], b=[declare("local", "speed")])
        )
        assert checks(bag) == ["name-similar"]

    def test_empty_component_is_an_info(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {"project.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": component("A")},
        )
        assert checks(bag) == ["empty-component"]
        assert next(iter(bag)).severity is Severity.INFO


class TestTheRawEndsOfAnIntegerAreExact:
    """Under the identity an integer datatype's derived ends are its raw ends, which nothing
    computes or rounds, so a stated limit is held to them exactly: the relative tolerance a computed
    end is weighed with is 1.8e8 counts wide at the top of a ``uint64``, and the a2l writes such a
    limit as it is stated."""

    @staticmethod
    def stated(tree: Path, datatype: str, limits: dict[str, Any]) -> DiagnosticBag:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype, limits=limits)], b=[declare("local", "Y")]
            ),
        )
        return bag

    @pytest.mark.parametrize(
        ("datatype", "limits", "said"),
        [
            (
                "uint32",
                {"min": 0, "max": 4294967299},
                "[0, 4294967299] exceed the range [0, 4294967295]",
            ),
            (
                "uint32",
                {"min": 0, "max": 4294967296},
                "[0, 4294967296] exceed the range [0, 4294967295]",
            ),
            (
                "sint64",
                {"min": 0, "max": 9223372036904775807},
                "[0, 9223372036904775807] exceed the range "
                "[-9223372036854775808, 9223372036854775807]",
            ),
            (
                "sint32",
                {"min": -2147483649, "max": 0},
                "[-2147483649, 0] exceed the range [-2147483648, 2147483647]",
            ),
            (
                "uint64",
                {"min": 0, "max": 1.8446744073709552e19},
                "[0, 1.8446744073709552e+19] exceed the range [0, 18446744073709551615]",
            ),
            (
                "sint64",
                {"min": -9.223372036854778e18, "max": 1},
                "[-9.223372036854778e+18, 1] exceed the range "
                "[-9223372036854775808, 9223372036854775807]",
            ),
            (
                "sint32",
                {"min": -2147483648.01, "max": 0},
                "[-2147483648.01, 0] exceed the range [-2147483648, 2147483647]",
            ),
        ],
        ids=[
            "uint32-four-past",
            "uint32-one-past",
            "sint64-5e7-past",
            "sint32-one-under",
            "uint64-as-a-float",
            "sint64-min-as-a-float",
            "sint32-a-fraction-under",
        ],
    )
    def test_a_limit_a_count_past_the_raw_end_is_out_of_range(
        self, tree: Path, datatype: str, limits: dict[str, Any], said: str
    ) -> None:
        """A whole end is held exactly at either end: ``sint64-5e7-past``, ``uint64-as-a-float``,
        ``sint64-min-as-a-float`` and ``sint32-a-fraction-under`` lie inside the relative
        tolerance of 1e-11 a computed end is weighed with (5.4e-12, 5.4e-20, 2.2e-16 and 4.7e-12
        of the end), so only the exact comparison of a whole end reports them."""
        bag = self.stated(tree, datatype, limits)
        assert checks(bag) == ["limits-out-of-range"]
        assert f"limits {said} that {datatype} can represent" in messages(bag), messages(bag)

    @pytest.mark.parametrize(
        ("datatype", "limits"),
        [
            ("uint32", {"min": 0, "max": 4294967295}),
            ("sint64", {"min": -9223372036854775808, "max": 9223372036854775807}),
            ("uint64", {"min": 0, "max": 18446744073709551615}),
            ("uint8", {"min": 0.0, "max": 255.0}),
        ],
        ids=["uint32", "sint64", "uint64", "uint8-written-as-floats"],
    )
    def test_a_limit_at_the_raw_end_is_on_the_range(
        self, tree: Path, datatype: str, limits: dict[str, Any]
    ) -> None:
        assert checks(self.stated(tree, datatype, limits)) == []

    def test_a_scalar_type_and_a_member_are_held_to_their_raw_ends_as_well(
        self, tree: Path
    ) -> None:
        """The two other places a datatype, a conversion and limits are written side by side: a
        bitfield's ends are the raw ends of its width."""
        past = {"min": 0, "max": 4294967299}
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": types(
                    scalar_type("Wide_t", "uint32", limits=past),
                    struct_type(
                        "S_t",
                        value_member("wide", "uint32", limits=past),
                        bits_member("low", "uint32", bits=31, limits={"min": 0, "max": 2147483649}),
                    ),
                ),
                "a.ddd.json": component(
                    "A",
                    declare("local", "X", typename="Wide_t"),
                    declare("local", "S", typename="S_t"),
                ),
            },
        )
        assert checks(bag) == ["limits-out-of-range"] * 3, messages(bag)
        rendered = messages(bag)
        assert "t.ddd.json#types[0].limits: warning[limits-out-of-range]" in rendered
        assert "t.ddd.json#types[1].members[0].limits: warning[limits-out-of-range]" in rendered
        assert "t.ddd.json#types[1].members[1].limits: warning[limits-out-of-range]" in rendered

    @pytest.mark.parametrize(
        ("datatype", "enumerators", "limits", "said"),
        [
            (
                "uint32",
                {"LOW": 0, "HIGH": 2147483647},
                {"min": 0, "max": 2147483649},
                "[0, 2147483649] exceed the range [0, 2147483647]",
            ),
            (
                "uint8",
                {"OFF": 0, "ON": 3},
                {"min": 0, "max": 3.000000000001},
                "[0, 3.000000000001] exceed the range [0, 3]",
            ),
            (
                "uint8",
                {"OFF": 1, "ON": 3},
                {"min": 0.999999999999, "max": 3},
                "[0.999999999999, 3] exceed the range [1, 3]",
            ),
        ],
        ids=["two-past-2**31", "a-fraction-past-3", "a-fraction-under-1"],
    )
    def test_a_limit_past_the_span_of_an_enumeration_is_out_of_range(
        self,
        tree: Path,
        datatype: str,
        enumerators: dict[str, int],
        limits: dict[str, Any],
        said: str,
    ) -> None:
        """An enumeration's span runs between two enumerators' values, whole numbers that
        nothing computed, so a limit is held to it as to an integer's raw end: the fractions
        past 3 and under 1 lie inside the relative tolerance of 1e-11 (3.3e-13 and 1e-12 of the
        end), so only the exact comparison reports them, at either end."""
        enum = {"kind": "enum", "name": "Mode_t", "enumerators": enumerators}
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype, conversion=enum, limits=limits)],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["limits-out-of-range"]
        assert f"limits {said} that {datatype} can represent" in messages(bag), messages(bag)

    def test_a_limit_on_the_span_of_an_enumeration_is_on_the_range(self, tree: Path) -> None:
        enum = {"kind": "enum", "name": "Mode_t", "enumerators": {"OFF": 1, "ON": 3}}
        for limits in ({"min": 1, "max": 3}, {"min": 1.0, "max": 3.0}):
            _, bag = run_analysis(
                tree,
                two_components(
                    a=[declare("local", "X", conversion=enum, limits=limits)],
                    b=[declare("local", "Y")],
                ),
            )
            assert checks(bag) == [], messages(bag)

    def test_a_scalar_type_and_a_member_are_held_to_an_enumerations_span(self, tree: Path) -> None:
        enum = {"kind": "enum", "name": "Mode_t", "enumerators": {"OFF": 0, "ON": 3}}
        past = {"min": 0, "max": 3.000000001}
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": types(
                    scalar_type("Mode_s", "uint8", conversion=enum, limits=past),
                    struct_type("S_t", value_member("mode", "uint8", conversion=enum, limits=past)),
                ),
                "a.ddd.json": component(
                    "A",
                    declare("local", "X", typename="Mode_s"),
                    declare("local", "S", typename="S_t"),
                ),
            },
        )
        assert checks(bag) == ["limits-out-of-range"] * 2, messages(bag)
        rendered = messages(bag)
        assert "t.ddd.json#types[0].limits: warning[limits-out-of-range]" in rendered
        assert "t.ddd.json#types[1].members[0].limits: warning[limits-out-of-range]" in rendered

    def test_a_scaled_end_keeps_the_tolerance(self, tree: Path) -> None:
        """A linear conversion computes its ends through a float, so a limit a hair past the end
        its arithmetic reached is the same number: ``sint16`` under 0.1 ends at ``3276.7``, and
        the product it was rounded from, ``3276.7000000000003``, is on the range."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[
                    declare(
                        "local",
                        "X",
                        "sint16",
                        conversion={"factor": 0.1},
                        limits={"min": -3276.8, "max": 3276.7000000000003},
                    )
                ],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == []


class TestADerivedEndIsWeighedOnTheTermsThatComputedIt:
    """A derived end that a raw end and an offset cancel to is weighed with the tolerance taken of
    the larger of the two, as an init's reading is: ``sint8`` under factor 0.7 and offset -88.9
    computes a top of ``-1.4210854715202004e-14``, the tail of terms near 88.9, and a tolerance
    taken of the end alone would refuse a ``max`` of 0, at 1e-9 as at 1e-11."""

    CANCELLING: ClassVar[dict[str, float]] = {"factor": 0.7, "offset": -88.9}
    SWAPPED: ClassVar[dict[str, float]] = {"factor": -0.7, "offset": 88.9}
    """A negative factor swaps the ends: the bottom is 127 counts of -0.7 and 88.9, 1.4e-14."""

    @staticmethod
    def stated(tree: Path, conversion: dict[str, float], limits: dict[str, float]) -> DiagnosticBag:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", "sint8", conversion=conversion, limits=limits)],
                b=[declare("local", "Y")],
            ),
        )
        return bag

    def test_a_limit_of_zero_the_top_cancels_to_is_on_the_range(self, tree: Path) -> None:
        bag = self.stated(tree, self.CANCELLING, {"min": -178.5, "max": 0})
        assert checks(bag) == [], messages(bag)

    def test_a_limit_of_zero_the_bottom_cancels_to_is_on_the_range(self, tree: Path) -> None:
        bag = self.stated(tree, self.SWAPPED, {"min": 0, "max": 178.5})
        assert checks(bag) == [], messages(bag)

    def test_a_limit_past_the_tail_is_out_of_range(self, tree: Path) -> None:
        """1e-9 past either end is more than 1e-11 of 88.9, and is reported."""
        bag = self.stated(tree, self.CANCELLING, {"min": -178.5, "max": 1e-9})
        assert checks(bag) == ["limits-out-of-range"]
        assert (
            "limits [-178.5, 1e-09] exceed the range [-178.5, -1.4210854715202004e-14] that sint8 "
            "can represent with this conversion" in messages(bag)
        ), messages(bag)
        bag = self.stated(tree, self.SWAPPED, {"min": -1e-9, "max": 178.5})
        assert checks(bag) == ["limits-out-of-range"]
        assert "exceed the range [1.4210854715202004e-14, 178.5]" in messages(bag), messages(bag)

    def test_a_scalar_type_and_a_member_weigh_it_alike(self, tree: Path) -> None:
        on_it = {"min": -178.5, "max": 0}
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": types(
                    scalar_type("Cancel_t", "sint8", conversion=self.CANCELLING, limits=on_it),
                    struct_type(
                        "S_t",
                        value_member("x", "sint8", conversion=self.CANCELLING, limits=on_it),
                    ),
                ),
                "a.ddd.json": component(
                    "A",
                    declare("local", "X", typename="Cancel_t"),
                    declare("local", "S", typename="S_t"),
                ),
            },
        )
        assert checks(bag) == [], messages(bag)


class TestATruthValueAndANumberAreTwoSpellings:
    """A ``boolean`` is written ``true``, ``false``, ``1`` or ``0``, and every other datatype as a
    number: ``true`` on a ``uint8`` and ``1.0`` on a ``boolean`` are refused. Taken, ``true`` on a
    ``uint8`` would reach the c as ``1U`` and the dictionary as ``true``."""

    @staticmethod
    def initialised(tree: Path, datatype: str, init: Any, **definition: Any) -> DiagnosticBag:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype, init=init, **definition)],
                b=[declare("local", "Y")],
            ),
        )
        return bag

    @pytest.mark.parametrize(
        ("datatype", "init"),
        [("uint8", True), ("float32", True), ("sint16", False), ("float64", False)],
    )
    def test_a_truth_value_on_a_number_is_refused(
        self, tree: Path, datatype: str, init: bool
    ) -> None:
        bag = self.initialised(tree, datatype, init)
        assert checks(bag) == ["init-invalid"]
        said = "true" if init else "false"
        assert (
            f"definition.init: error[init-invalid]: init value {said} is written as a truth "
            f"value, but 'X' has the numeric datatype {datatype}" in messages(bag)
        ), messages(bag)

    def test_the_truth_values_of_a_table_are_one_finding(self, tree: Path) -> None:
        bag = self.initialised(tree, "uint8", [True, 2, False], kind="value_block", dimensions=[3])
        assert checks(bag) == ["init-invalid"]
        assert (
            "init value true is written as a truth value, but 'X' has the numeric datatype "
            "uint8; 2 of the 3 init values are wrong this way, the others: false" in messages(bag)
        ), messages(bag)

    def test_a_truth_value_beside_a_count_out_of_range_is_two_findings(self, tree: Path) -> None:
        """One finding per way of being wrong: the spelling of the truth value, and the count the
        storage cannot reach, each folded on its own."""
        bag = self.initialised(tree, "uint8", [True, 300], kind="value_block", dimensions=[2])
        assert checks(bag) == ["init-invalid", "init-invalid"]
        assert "init value true is written as a truth value" in messages(bag)
        assert "init value 300 does not fit into uint8 (0 .. 255)\n" in f"{messages(bag)}\n"

    def test_a_truth_value_on_an_enumeration_is_refused(self, tree: Path) -> None:
        mode = {"kind": "enum", "name": "Mode_t", "enumerators": {"MODE_OFF": 0, "MODE_ON": 1}}
        bag = self.initialised(tree, "uint8", True, conversion=mode)
        assert checks(bag) == ["init-invalid"]
        assert "has the numeric datatype uint8" in messages(bag)

    @pytest.mark.parametrize(("init", "said"), [(1.0, "1.0"), (0.0, "0.0"), (-0.0, "-0.0")])
    def test_a_number_written_with_a_fraction_on_a_boolean_is_refused(
        self, tree: Path, init: float, said: str
    ) -> None:
        bag = self.initialised(tree, "boolean", init)
        assert checks(bag) == ["init-invalid"]
        assert f"init value {said} is not a valid bool" in messages(bag), messages(bag)

    @pytest.mark.parametrize("init", [True, False, 1, 0])
    def test_a_boolean_takes_true_false_one_and_zero(self, tree: Path, init: Any) -> None:
        assert checks(self.initialised(tree, "boolean", init)) == []

    def test_a_number_takes_a_whole_number_or_a_fraction(self, tree: Path) -> None:
        assert checks(self.initialised(tree, "uint8", 1)) == []
        assert checks(self.initialised(tree, "float32", 1.0)) == []
        assert checks(self.initialised(tree, "float32", 1)) == []


class TestTheInitCheckAsksTheOneRule:
    """Which way an init value is wrong for its storage is ``init_problem``'s, the rule the
    values grid asks too; what ``init-invalid`` says of each way is the check's own."""

    def test_a_value_is_refused_the_way_the_rule_names_and_only_then(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[tuple[object, Datatype]] = []

        def rule(value: float | int | bool, datatype: Datatype) -> InitProblem | None:
            asked.append((value, datatype))
            return InitProblem.FRACTION if value == 7 else None

        monkeypatch.setattr(analysis, "init_problem", rule)
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", kind="value_block", dimensions=[2], init=[7, 300])],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["init-invalid"]
        assert (
            "init value 7 is written as a fractional number, but 'X' has the integer datatype "
            "uint8" in messages(bag)
        ), messages(bag)
        assert (300, Datatype.UINT8) in asked


class TestTheInitOfAnAxisRises:
    """The points an axis's init states rise strictly, as ASAP2 describes an axis by rising points:
    an axis ``[5, 1, 1]`` or ``[40, 30, 20, 10]`` is refused."""

    @staticmethod
    def axis(
        tree: Path, init: Any, size: Any = 3, datatype: str = "uint8", **definition: Any
    ) -> DiagnosticBag:
        stated = {} if init is None else {"init": init}
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "c.ddd.json", "a.ddd.json"),
                "c.ddd.json": {"constants": [{"name": "POINTS", "value": 3}]},
                "a.ddd.json": component(
                    "A",
                    declare(
                        "local", "Ax", datatype, kind="axis", size=size, **stated, **definition
                    ),
                ),
            },
        )
        return bag

    @pytest.mark.parametrize(
        ("init", "said"),
        [
            ([5, 1, 1], "[0] is 5 and [1] is 1"),
            ([40, 30, 20, 10], "[0] is 40 and [1] is 30"),
            ([1, 1, 2], "[0] is 1 and [1] is 1"),
            ([0, 2, 1], "[1] is 2 and [2] is 1"),
        ],
        ids=["the-trigger", "falling", "standing-still", "falling-at-the-end"],
    )
    def test_points_that_do_not_rise_are_refused(
        self, tree: Path, init: list[int], said: str
    ) -> None:
        bag = self.axis(tree, init, size=len(init))
        assert checks(bag) == ["init-invalid"]
        assert (
            "a.ddd.json#component.interface[0].definition.init: error[init-invalid]: the points "
            f"of axis 'Ax' do not rise strictly: {said}" in messages(bag)
        ), messages(bag)

    def test_a_scalar_filling_two_points_or_more_is_refused(self, tree: Path) -> None:
        bag = self.axis(tree, 0, size=4)
        assert checks(bag) == ["init-invalid"]
        assert "the points of axis 'Ax' do not rise strictly: the init 0 fills all 4 of them" in (
            messages(bag)
        )

    def test_a_scalar_filling_two_points_is_refused_and_one_point_is_kept(self, tree: Path) -> None:
        """Two points are the least that can fail to rise, so the same init is refused over two
        and kept over one."""
        refused = self.axis(tree, 5, size=2)
        assert checks(refused) == ["init-invalid"]
        assert "do not rise strictly: the init 5 fills all 2 of them" in messages(refused)
        assert checks(self.axis(tree, 5, size=1)) == []

    def test_the_size_a_constant_names_is_counted(self, tree: Path) -> None:
        bag = self.axis(tree, 7, size="POINTS")
        assert "the init 7 fills all 3 of them" in messages(bag), messages(bag)

    def test_a_scalar_filling_one_point_is_kept(self, tree: Path) -> None:
        assert checks(self.axis(tree, 7, size=1)) == []

    def test_an_axis_stating_no_init_states_no_points(self, tree: Path) -> None:
        """The startup code zeroes it, as it zeroes every object that states no init."""
        assert checks(self.axis(tree, None, size=4)) == []

    @pytest.mark.parametrize(
        ("datatype", "init"),
        [("uint8", [0, 1, 2]), ("sint8", [-5, 0, 5]), ("float32", [0.0, 0.5, 0.75])],
    )
    def test_rising_points_are_kept(self, tree: Path, datatype: str, init: list[Any]) -> None:
        assert checks(self.axis(tree, init, datatype=datatype)) == []

    def test_a_float_axis_standing_still_is_refused(self, tree: Path) -> None:
        bag = self.axis(tree, [0.0, 0.5, 0.5], datatype="float32")
        assert "do not rise strictly: [1] is 0.5 and [2] is 0.5" in messages(bag), messages(bag)

    def test_the_points_are_weighed_raw_as_written(self, tree: Path) -> None:
        """Under a negative factor rising counts read as falling values: the init is raw, and
        the software's interpolation searches the counts."""
        assert checks(self.axis(tree, [0, 10, 20], conversion={"factor": -0.5})) == []

    def test_a_truth_value_among_the_points_is_spelled_as_written(self, tree: Path) -> None:
        """On a ``boolean`` axis, which holds a truth value and a count alike."""
        bag = self.axis(tree, [1, True], size=2, datatype="boolean")
        assert checks(bag) == ["init-invalid"]
        assert "do not rise strictly: [0] is 1 and [1] is true" in messages(bag), messages(bag)

    @pytest.mark.parametrize(
        ("init", "said"),
        [
            ([1, 300, 2], "init value 300 does not fit into uint8 (0 .. 255)"),
            (
                [True, False],
                "init value true is written as a truth value, but 'Ax' has the numeric datatype "
                "uint8; 2 of the 2 init values are wrong this way, the others: false",
            ),
        ],
        ids=["a-point-past-the-storage", "truth-values-on-a-number"],
    )
    def test_points_the_storage_does_not_hold_are_not_compared(
        self, tree: Path, init: list[Any], said: str
    ) -> None:
        """One mistake, one finding: a point the storage does not hold is ``init-invalid``'s
        alone, as an init is weighed against its limits only where the storage holds it, and the
        points are not compared beside it."""
        bag = self.axis(tree, init, size=len(init))
        assert checks(bag) == ["init-invalid"]
        assert f"error[init-invalid]: {said}" in messages(bag), messages(bag)
        assert "do not rise" not in messages(bag)

    def test_a_scalar_the_storage_does_not_hold_is_told_it_fills_every_point_too(
        self, tree: Path
    ) -> None:
        """The fill compares no point with another: a scalar for an axis is a second mistake
        beside its value, and each is told."""
        bag = self.axis(tree, 300, size=4)
        assert checks(bag) == ["init-invalid", "init-invalid"]
        assert "init value 300 does not fit into uint8 (0 .. 255)" in messages(bag)
        assert "do not rise strictly: the init 300 fills all 4 of them" in messages(bag)

    def test_the_a2l_states_no_monotony_for_an_axis(self, tree: Path) -> None:
        """What the rule's homes say: the record of an axis carries no ``MONOTONY``, so the rule
        is DDD's own and not a reading of what a tool assumes."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", kind="axis", size=3, init=[0, 1, 2]),
                    declare("local", "C", kind="curve", axis="Ax", init=[3, 2, 1]),
                ),
            },
        )
        assert dictionary is not None, messages(bag)
        a2l = next(
            file.content
            for file in render_files(dictionary, tree / "gen")
            if file.path.suffix == ".a2l"
        )
        assert "/begin AXIS_PTS Ax " in a2l
        assert "MONOTONY" not in a2l

    def test_a_text_init_on_an_axis_is_one_finding_and_weighs_no_points(self, tree: Path) -> None:
        """Only a string object takes text, which no axis is: the one ``init-invalid`` says so,
        and the points are not weighed, text stating none."""
        bag = self.axis(tree, "abc")
        assert checks(bag) == ["init-invalid"]
        assert (
            "'Ax' is initialised with text, but its conversion is identity; only a string object "
            "takes a string init" in messages(bag)
        ), messages(bag)

    def test_only_an_axis_is_held_to_rising_points(self, tree: Path) -> None:
        """A value block, a curve and a map hold values, which go up and down as they please."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", kind="axis", size=3, init=[0, 1, 2]),
                    declare("local", "C", kind="curve", axis="Ax", init=[3, 2, 1]),
                    declare("local", "B", kind="value_block", dimensions=[3], init=[3, 2, 1]),
                ),
            },
        )
        assert checks(bag) == []

    def test_the_point_that_fails_to_rise_is_the_rule_s_and_the_sentence_the_check_s(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Which point first fails to rise is ``first_fall``'s, the rule the values grid of ``ddd
        gui`` keeps an axis rising by too; what ``init-invalid`` says of it is the check's own."""
        asked: list[list[object]] = []

        def rule(points: list[object]) -> int | None:
            asked.append(list(points))
            return 2 if points[0] == 5 else None

        monkeypatch.setattr(analysis, "first_fall", rule)
        assert "the points of axis 'Ax' do not rise strictly: [1] is 6 and [2] is 7" in (
            messages(self.axis(tree, [5, 6, 7]))
        )
        assert checks(self.axis(tree, [4, 2, 1])) == []
        assert asked == [[5, 6, 7], [4, 2, 1]]


def _zero_readings() -> list[tuple[float, float, int]]:
    """Common factors and offsets, each with the ``uint16`` count whose decimal reading is 0.

    Worked out in decimal, as the description is written, so the count is the one whose reading
    is exactly 0 however the float sum comes out: 3 counts of 0.7 less 2.1 are 0, and compute
    -4.440892098500626e-16. At most half the counts a ``uint16`` holds, so that the opposite of
    the offset is a limit the storage reaches.
    """
    factors = (0.1, 0.2, 0.3, 0.7, 0.01, 0.02, 0.03, 0.05, 0.001, 0.003, 0.25, 0.5, 0.125, 0.4)
    offsets = (-0.3, -0.6, -0.7, -0.9, -2.1, -1.5, -3.3, -6.3, -12.3, -40, -50, -273.15)
    found = []
    for factor in factors:
        for offset in offsets:
            count = -Decimal(str(offset)) / Decimal(str(factor))
            if count == count.to_integral_value() and count <= 32767:
                found.append((factor, offset, int(count)))
    return found


ZERO_READINGS: Final = _zero_readings()
ZERO_READING_IDS: Final = [f"{count}x{factor}{offset:+}" for factor, offset, count in ZERO_READINGS]


class TestAnInitAgainstTheLimitsOfItsObject:
    """An init the storage holds, whose reading lies outside the limits its object states, is
    ``init-outside-limits``, a warning, weighed on the reading that ``ddd list`` and the hover
    state: an init of 250 under limits of 10 .. 20 is told at the init."""

    @staticmethod
    def initialised(
        tree: Path, datatype: str, init: Any, limits: dict[str, Any], **definition: Any
    ) -> DiagnosticBag:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype, init=init, limits=limits, **definition)],
                b=[declare("local", "Y")],
            ),
        )
        return bag

    def test_an_init_outside_the_limits_is_a_warning_at_the_init(self, tree: Path) -> None:
        bag = self.initialised(tree, "uint8", 250, {"min": 10, "max": 20})
        assert checks(bag) == ["init-outside-limits"]
        (finding,) = bag
        assert finding.severity is Severity.WARNING
        assert finding.message == (
            "init value 250 is outside the limits [10, 20] of 'X', the range a calibration tool "
            "offers"
        )
        assert finding.location is not None
        assert finding.location.pointer == "component.interface[0].definition.init"
        assert finding.notes == ()

    def test_the_reading_is_weighed_and_not_the_count(self, tree: Path) -> None:
        """60000 counts of 0.25 Hz read 15000 Hz, past limits of 0 .. 100; 400 counts read 100."""
        scaled = {"unit": "Hz", "conversion": {"factor": 0.25}}
        bag = self.initialised(tree, "uint16", 60000, {"min": 0, "max": 100}, **scaled)
        assert checks(bag) == ["init-outside-limits"]
        assert "init value 60000 (= 15000 Hz) is outside the limits [0, 100] of 'X'" in (
            messages(bag)
        )
        assert checks(self.initialised(tree, "uint16", 400, {"min": 0, "max": 100}, **scaled)) == []

    @pytest.mark.parametrize(
        ("datatype", "factor", "init", "limits"),
        [
            ("sint16", 0.1, 32767, {"min": 0, "max": 3276.7}),
            ("uint8", 0.03, 255, {"min": 0, "max": 7.65}),
            ("sint16", 0.1, -400, {"min": -40, "max": 150}),
        ],
        ids=["3276.7000000000003", "7.6499999999999995", "-40.00000000000001"],
    )
    def test_a_reading_at_a_limit_is_no_finding_for_rounding(
        self, tree: Path, datatype: str, factor: float, init: int, limits: dict[str, Any]
    ) -> None:
        bag = self.initialised(tree, datatype, init, limits, conversion={"factor": factor})
        assert checks(bag) == []

    @pytest.mark.parametrize(
        ("datatype", "conversion", "init", "limits"),
        [
            ("uint8", {"factor": 0.7, "offset": -2.1}, 3, {"min": 0, "max": 10}),
            ("uint16", {"factor": 0.01, "offset": -273.15}, 27315, {"min": -273.15, "max": 0}),
            ("uint8", {"factor": 0.1, "offset": -0.3}, 3, {"min": -0.3, "max": 0}),
        ],
        ids=["-4.440892098500626e-16", "5.684341886080802e-14", "5.551115123125783e-17"],
    )
    def test_a_reading_that_cancels_to_a_limit_of_0_is_no_finding_for_rounding(
        self,
        tree: Path,
        datatype: str,
        conversion: dict[str, float],
        init: int,
        limits: dict[str, Any],
    ) -> None:
        """A reading that cancels to zero carries the tail of the terms that cancelled, which a
        tolerance taken of the zero it lands near absorbs none of: 3 counts of 0.7 less 2.1
        compute -4.440892098500626e-16, exactly 0 in decimal and on a limit of 0."""
        bag = self.initialised(tree, datatype, init, limits, conversion=conversion)
        assert checks(bag) == [], messages(bag)

    @pytest.mark.parametrize(("factor", "offset", "count"), ZERO_READINGS, ids=ZERO_READING_IDS)
    def test_a_count_reading_zero_is_on_a_limit_of_zero(
        self, tree: Path, factor: float, offset: float, count: int
    ) -> None:
        """A sweep of common factors and offsets, with the count whose decimal reading is 0: on
        a limit of 0 from below and from above, it is no finding, whatever float the sum came to.
        The other ends are the offset, the reading of count 0, and its opposite."""
        conversion = {"factor": factor, "offset": offset}
        for limits in ({"min": offset, "max": 0}, {"min": 0, "max": -offset}):
            bag = self.initialised(tree, "uint16", count, limits, conversion=conversion)
            assert checks(bag) == [], messages(bag)

    @pytest.mark.parametrize(
        ("datatype", "conversion", "init", "limits", "said"),
        [
            (
                "float64",
                {"factor": 1.8, "offset": 32},
                1e308,
                {"min": -100, "max": 500},
                "init value 1e+308 (which reads past the largest float) is outside the limits "
                "[-100, 500] of 'X'",
            ),
            (
                "float64",
                {"factor": 1.8, "offset": 32},
                -1e308,
                {"min": -100, "max": 500},
                "init value -1e+308 (which reads below the lowest float) is outside the limits "
                "[-100, 500] of 'X'",
            ),
            (
                "float32",
                {"factor": 1e300},
                1e10,
                {"min": 0, "max": 1},
                "init value 10000000000 (which reads past the largest float) is outside the "
                "limits [0, 1] of 'X'",
            ),
        ],
        ids=["float64-1e308", "float64-minus-1e308", "float32-under-1e300"],
    )
    def test_a_reading_that_overflows_is_outside_any_limits(
        self,
        tree: Path,
        datatype: str,
        conversion: dict[str, float],
        init: float,
        limits: dict[str, Any],
        said: str,
    ) -> None:
        """Stated limits take a pair whose derived limits are infinite, so an init whose product
        with the factor runs past the largest float reads as infinity: outside any limits, every one
        of them finite. The reading is said in words, never python's ``inf``."""
        bag = self.initialised(tree, datatype, init, limits, unit="degF", conversion=conversion)
        assert checks(bag) == ["init-outside-limits"], messages(bag)
        assert said in messages(bag), messages(bag)
        (finding,) = bag
        assert "inf" not in finding.message

    def test_a_reading_past_a_limit_of_zero_is_still_outside_it(self, tree: Path) -> None:
        """The tolerance is the arithmetic's, not a margin: 2 counts of 0.7 less 2.1 read -0.7,
        and an identity reads a value as written, 1e-12 past a limit of 0."""
        scaled = {"unit": "bar", "conversion": {"factor": 0.7, "offset": -2.1}}
        bag = self.initialised(tree, "uint8", 2, {"min": 0, "max": 10}, **scaled)
        assert "init value 2 (= -0.7 bar) is outside the limits [0, 10] of 'X'" in messages(bag)
        exact = self.initialised(tree, "float64", 1e-12, {"min": -1, "max": 0})
        assert checks(exact) == ["init-outside-limits"], messages(exact)

    def test_a_reading_under_a_negative_factor_is_weighed_as_any_other(self, tree: Path) -> None:
        """-128 counts of -0.25 above 10 read 42, and 127 read -21.75: inside limits of exactly
        those ends, and past both of a narrower range."""
        swapped = {
            "kind": "value_block",
            "dimensions": [2],
            "conversion": {"factor": -0.25, "offset": 10},
        }
        inside = self.initialised(tree, "sint8", [-128, 127], {"min": -21.75, "max": 42}, **swapped)
        assert checks(inside) == [], messages(inside)
        past = self.initialised(tree, "sint8", [-128, 127], {"min": -20, "max": 40}, **swapped)
        assert checks(past) == ["init-outside-limits"]
        assert (
            "init value -128 (= 42) is outside the limits [-20, 40] of 'X', the range a "
            "calibration tool offers; 2 of the 2 init values are wrong this way, the others: "
            "127 (= -21.75)" in messages(past)
        ), messages(past)

    def test_the_variable_pages_example_reads_outside_its_limits(self, tree: Path) -> None:
        """The note of the variable page: under 0.1 degC per count and limits of -40 .. 150, an
        init of -400 is -40 degC and -500 is -50, past the lowest."""
        scaled = {"unit": "degC", "conversion": {"factor": 0.1}}
        bag = self.initialised(tree, "sint16", -500, {"min": -40, "max": 150}, **scaled)
        assert checks(bag) == ["init-outside-limits"]
        assert "init value -500 (= -50 degC) is outside the limits [-40, 150]" in messages(bag)
        assert (
            checks(self.initialised(tree, "sint16", -400, {"min": -40, "max": 150}, **scaled)) == []
        )

    def test_a_whole_reading_is_weighed_exactly(self, tree: Path) -> None:
        """A uint32 under the identity reads as its count, and the tolerance a computed reading
        is weighed with would let four of them through at the top of its range."""
        past = self.initialised(tree, "uint32", 4294967295, {"min": 0, "max": 4294967291})
        assert checks(past) == ["init-outside-limits"]
        assert (
            checks(self.initialised(tree, "uint32", 4294967291, {"min": 0, "max": 4294967291}))
            == []
        )

    def test_the_values_outside_a_table_are_one_finding(self, tree: Path) -> None:
        bag = self.initialised(
            tree,
            "uint8",
            [5, 25, 15, 30],
            {"min": 10, "max": 20},
            kind="value_block",
            dimensions=[4],
        )
        assert checks(bag) == ["init-outside-limits"]
        assert (
            "init value 5 is outside the limits [10, 20] of 'X', the range a calibration tool "
            "offers; 3 of the 4 init values are wrong this way, the others: 25, 30" in messages(bag)
        ), messages(bag)

    @pytest.mark.parametrize(
        ("datatype", "init"),
        [("uint8", 300), ("uint8", 1.5), ("uint8", True), ("float32", 1e-50), ("boolean", 1.0)],
        ids=["out-of-range", "a-fraction", "a-truth-value", "rounded-to-zero", "no-truth-value"],
    )
    def test_a_value_the_storage_does_not_hold_is_init_invalid_alone(
        self, tree: Path, datatype: str, init: Any
    ) -> None:
        """One finding per mistake: what the storage cannot hold has no reading to weigh."""
        bag = self.initialised(tree, datatype, init, {"min": 0.5, "max": 0.75})
        assert checks(bag) == ["init-invalid"], messages(bag)

    def test_the_limits_a_reader_states_are_the_objects(self, tree: Path) -> None:
        """The limits the object resolves to, whoever states them: the a2l carries a reader's
        where the writer states none."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", init=50)],
                b=[declare("input", "X", limits={"min": 0, "max": 10})],
            ),
        )
        assert checks(bag) == ["init-outside-limits"]
        (finding,) = bag
        assert finding.location is not None
        assert finding.location.path.name == "a.ddd.json"
        assert [(text, f"{where.path.name}#{where.pointer}") for text, where in finding.notes] == [
            ("the limits are stated here", "b.ddd.json#component.interface[0].definition.limits")
        ]

    def test_the_limits_a_scalar_type_fixes_are_the_objects(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": types(scalar_type("Pct_t", "uint8", limits={"min": 0, "max": 100})),
                "a.ddd.json": component("A", declare("local", "X", typename="Pct_t", init=150)),
            },
        )
        assert checks(bag) == ["init-outside-limits"]
        (finding,) = bag
        assert "init value 150 is outside the limits [0, 100] of 'X'" in finding.message
        assert [(text, f"{where.path.name}#{where.pointer}") for text, where in finding.notes] == [
            ("the limits are fixed here, by the type 'Pct_t'", "t.ddd.json#types[0].limits")
        ]

    def test_derived_limits_are_not_weighed(self, tree: Path) -> None:
        """A value the storage holds reads inside the range its datatype derives: an object that
        states no limits, or names a type stating none, has nothing to weigh an init against."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": types(scalar_type("Raw_t", "uint8")),
                "a.ddd.json": component(
                    "A",
                    declare("local", "X", init=255, conversion={"factor": 0.03}),
                    declare("local", "Z", typename="Raw_t", init=255),
                ),
            },
        )
        assert checks(bag) == []

    def test_an_enumeration_is_weighed_as_its_value(self, tree: Path) -> None:
        mode = {"kind": "enum", "name": "Mode_t", "enumerators": {"OFF": 0, "ON": 1, "TEST": 3}}
        bag = self.initialised(tree, "uint8", 3, {"min": 0, "max": 1}, conversion=mode)
        assert checks(bag) == ["init-outside-limits"]
        assert "init value 3 (= TEST) is outside the limits [0, 1] of 'X'" in messages(bag)

    MODE: ClassVar[dict[str, Any]] = {
        "kind": "enum",
        "name": "Mode_t",
        "enumerators": {"OFF": 0, "ON": 1, "TEST": 3},
    }

    def test_an_enumeration_stating_no_limits_is_weighed_against_its_span(self, tree: Path) -> None:
        """An enumeration's derived limits are the span of its enumerators, which the a2l gives
        a calibration tool as it gives stated ones, and not the range of its storage: 200 on a
        ``uint8`` whose enumerators run 0 .. 3 starts where the tool offers nothing."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", init=200, conversion=self.MODE)],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["init-outside-limits"]
        (finding,) = bag
        assert finding.message == (
            "init value 200 is outside the limits [0, 3] of 'X', the range a calibration tool "
            "offers"
        )
        assert [(text, f"{where.path.name}#{where.pointer}") for text, where in finding.notes] == [
            (
                "the limits are the span of the enumerators of 'Mode_t'",
                "a.ddd.json#component.interface[0].definition.conversion",
            )
        ]

    def test_the_span_runs_from_the_least_enumerator_to_the_greatest(self, tree: Path) -> None:
        """Neither end is the storage's: 2 .. 4 on a ``uint8`` takes 3, and neither 1 nor 5."""
        gears = {"kind": "enum", "name": "Gear_t", "enumerators": {"SECOND": 2, "FOURTH": 4}}
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", init=[1, 3, 5], conversion=gears, dimensions=[3])],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["init-outside-limits"]
        assert (
            "init value 1 is outside the limits [2, 4] of 'X', the range a calibration tool "
            "offers; 2 of the 3 init values are wrong this way, the others: 5" in messages(bag)
        ), messages(bag)

    def test_a_value_between_two_enumerators_is_inside_the_span(self, tree: Path) -> None:
        """The span is weighed, not the enumerators one by one: 2 names no enumerator."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", init=[0, 2, 3], conversion=self.MODE, dimensions=[3])],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == []

    def test_the_span_of_an_enumeration_a_scalar_type_fixes_is_weighed_too(
        self, tree: Path
    ) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": types(scalar_type("Selector_t", "uint8", conversion=self.MODE)),
                "a.ddd.json": component("A", declare("local", "X", typename="Selector_t", init=4)),
            },
        )
        assert checks(bag) == ["init-outside-limits"]
        (finding,) = bag
        assert "init value 4 is outside the limits [0, 3] of 'X'" in finding.message
        assert [(text, f"{where.path.name}#{where.pointer}") for text, where in finding.notes] == [
            (
                "the limits are the span of the enumerators of 'Mode_t'",
                "t.ddd.json#types[0].conversion",
            )
        ]

    def test_a_truth_value_is_spelled_as_written(self, tree: Path) -> None:
        bag = self.initialised(tree, "boolean", True, {"min": 0, "max": 0})
        assert "init value true is outside the limits [0, 0] of 'X'" in messages(bag), messages(bag)

    def test_an_object_stating_no_init_has_nothing_to_weigh(self, tree: Path) -> None:
        """The startup code zeroes it, which the description does not state: nothing is weighed."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", limits={"min": 10, "max": 20})], b=[declare("local", "Y")]
            ),
        )
        assert checks(bag) == []

    def test_the_warning_stops_a_strict_run_and_can_be_relaxed(self, tree: Path) -> None:
        assert CHECKS["init-outside-limits"].default_severity is Severity.WARNING
        assert CHECKS["init-outside-limits"].overridable
        files = two_components(
            a=[declare("local", "X", init=250, limits={"min": 10, "max": 20})],
            b=[declare("local", "Y")],
        )
        _, strict = run_analysis(tree, files, strict=True)
        assert [diagnostic.severity for diagnostic in strict] == [Severity.ERROR]
        _, relaxed = run_analysis(
            tree, files, severities=("init-outside-limits=ignore",), strict=True
        )
        assert checks(relaxed) == []


def found(bag: DiagnosticBag) -> list[tuple[str, str, str, list[tuple[str, str]]]]:
    """Every finding whole: its severity and check, what it says, where, and its notes."""

    def place(location: Location | None) -> str:
        assert location is not None
        return f"{location.path.name}#{location.pointer}"

    return [
        (
            f"{one.severity.value}[{one.check}]",
            one.message,
            place(one.location),
            [(text, place(where)) for text, where in one.notes],
        )
        for one in bag
    ]


class TestATable:
    """What the analysis asks of a table of points: that its storage holds each raw value it lists,
    that stated limits stay within what it reads, that an init is a raw value it covers, and that
    a calibration tool can read the table of a calibration object backwards."""

    POINTS: ClassVar[list[list[float]]] = [[0, -40], [1024, 25], [2048, 60], [4095, 150]]
    HERE: Final = "a.ddd.json#component.interface[0].definition"

    def table(self, *points: list[float], **stated: Any) -> dict[str, Any]:
        return {"interpolate": True, "points": list(points) or self.POINTS, **stated}

    def analysed(self, tree: Path, *declarations: dict[str, Any], **files: Any) -> DiagnosticBag:
        """The findings of a project of one component, and of the files given beside it."""
        named = {f"{name}.ddd.json": content for name, content in files.items()}
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", *named, "a.ddd.json"),
                **named,
                "a.ddd.json": component("A", *declarations),
            },
        )
        return bag

    @pytest.mark.parametrize(
        ("datatype", "raws", "named", "said"),
        [
            ("uint16", [0, 70000], "70000", "do not fit into uint16"),
            ("uint16", [-1, 0, 65535, 65536], "-1, 65536", "do not fit into uint16"),
            (
                "uint16",
                [0, 1024.0, 2048.5],
                "1024.0, 2048.5",
                "are written as fractional numbers, but uint16 holds whole ones",
            ),
            (
                "uint16",
                [0, 70000.5],
                "70000.5",
                "are written as fractional numbers, but uint16 holds whole ones",
            ),
            ("float32", [0, 1e-50], "1e-50", "round to zero in float32"),
            ("float32", [0, 1e39], "1e+39", "do not fit into float32"),
            ("boolean", [0, 1, 2], "2", "do not fit into boolean"),
            (
                "uint8",
                [0, 300, 301, 302, 303, 304, 305],
                "300, 301, 302, 303, 304 and 1 other",
                "do not fit into uint8",
            ),
            (
                "uint8",
                list(range(250, 266)),
                "256, 257, 258, 259, 260 and 5 others",
                "do not fit into uint8",
            ),
        ],
    )
    def test_a_raw_value_the_storage_cannot_hold_is_refused(
        self, tree: Path, datatype: str, raws: list[float], named: str, said: str
    ) -> None:
        """At the conversion, in the way an init of that value is wrong, and in one alone."""
        points = [[raw, at] for at, raw in enumerate(raws)]
        bag = self.analysed(tree, declare("local", "X", datatype, conversion=self.table(*points)))
        assert found(bag) == [
            (
                "error[init-invalid]",
                f"raw value(s) {named} of the conversion table {said}",
                f"{self.HERE}.conversion",
                [],
            )
        ]

    @pytest.mark.parametrize(
        ("datatype", "raws"),
        [
            ("uint16", [0, 65535]),
            ("sint8", [-128, 127]),
            ("uint64", [0, 2**64 - 1]),
            ("boolean", [0, 1]),
            ("float32", [0, 0.5, 1e-40]),
            ("float64", [0, 1e-50]),
        ],
    )
    def test_the_ends_of_the_storage_are_held(
        self, tree: Path, datatype: str, raws: list[float]
    ) -> None:
        points = [[raw, at] for at, raw in enumerate(sorted(raws))]
        bag = self.analysed(tree, declare("local", "X", datatype, conversion=self.table(*points)))
        assert found(bag) == []

    def test_each_way_of_being_wrong_is_a_finding_of_its_own(self, tree: Path) -> None:
        points = [[0, 0], [1.5, 1], [2, 2], [300, 3]]
        bag = self.analysed(tree, declare("local", "X", "uint8", conversion=self.table(*points)))
        assert [message for _, message, _, _ in found(bag)] == [
            "raw value(s) 1.5 of the conversion table are written as fractional numbers, but uint8 "
            "holds whole ones",
            "raw value(s) 300 of the conversion table do not fit into uint8",
        ]

    @pytest.mark.parametrize(
        ("member", "raws", "said"),
        [
            (
                bits_member("mode", "uint8", 2),
                [0, 3, 4, 5],
                "4, 5 of the conversion table do not fit into the 2-bit field of uint8",
            ),
            (
                bits_member("mode", "uint8", 2),
                [0, 1.0],
                "1.0 of the conversion table are written as fractional numbers, but the 2-bit "
                "field of uint8 holds whole ones",
            ),
            (
                value_member("mode", "sint8"),
                [0, 127, 200],
                "200 of the conversion table do not fit into sint8",
            ),
        ],
        ids=["bits", "a-fraction-of-bits", "value"],
    )
    def test_a_member_s_table_is_held_to_the_member_s_storage(
        self, tree: Path, member: dict[str, Any], raws: list[float], said: str
    ) -> None:
        conversion = self.table(*([raw, raw] for raw in raws))
        bag = self.analysed(
            tree,
            declare("local", "X", typename="S_t"),
            t=types(struct_type("S_t", {**member, "conversion": conversion})),
        )
        assert found(bag) == [
            (
                "error[init-invalid]",
                f"raw value(s) {said}",
                "t.ddd.json#types[0].members[0].conversion",
                [],
            )
        ]

    @pytest.mark.parametrize("named", [0, 2], ids=["nobody", "two-declarations"])
    def test_the_table_of_a_scalar_type_is_answered_at_the_type_once(
        self, tree: Path, named: int
    ) -> None:
        bag = self.analysed(
            tree,
            declare("local", "Y"),
            *(declare("local", f"X{index}", typename="Temp_t") for index in range(named)),
            t=types(scalar_type("Temp_t", "uint8", conversion=self.table([0, 0], [256, 1]))),
        )
        assert found(bag) == [
            (
                "error[init-invalid]",
                "raw value(s) 256 of the conversion table do not fit into uint8",
                "t.ddd.json#types[0].conversion",
                [],
            )
        ]

    @pytest.mark.parametrize(
        ("points", "limits", "said"),
        [
            (POINTS, {"min": -40, "max": 150}, None),
            (POINTS, {"min": -40, "max": 150.0000000001}, "[-40, 150.0000000001] exceed"),
            (POINTS, {"min": -40.0000000001, "max": 150}, "[-40.0000000001, 150] exceed"),
            ([[0, 0.5], [9, 99.5]], {"min": 0.5, "max": 99.5000000001}, "[0.5, 99.5000000001]"),
            ([[0, 0.5], [9, 99.5]], {"min": 0.4999999999999, "max": 99.5}, "[0.4999999999999"),
            ([[0, 0.5], [9, 99.5]], {"min": 0.5, "max": 99.5}, None),
        ],
        ids=["the-ends", "above", "below", "above-a-fraction", "below-a-fraction", "fractions"],
    )
    def test_limits_are_held_to_the_points_exactly(
        self,
        tree: Path,
        points: list[list[float]],
        limits: dict[str, float],
        said: str | None,
    ) -> None:
        """Every end is a number the file states, so nothing computed asks for a tolerance."""
        bag = self.analysed(
            tree,
            declare("local", "X", "uint16", conversion=self.table(*points), limits=limits),
        )
        if said is None:
            assert found(bag) == []
            return
        ((severity, message, where, _),) = found(bag)
        assert severity == "warning[limits-out-of-range]"
        assert said in message
        assert message.endswith("that uint16 can represent with this conversion")
        assert where == f"{self.HERE}.limits"

    TOLD: ClassVar[list[tuple[str, str]]] = [
        ("the table is stated here", "a.ddd.json#component.interface[0].definition.conversion")
    ]

    @pytest.mark.parametrize(
        ("stated", "init", "beyond", "shown"),
        [
            ({}, 5000, "outside the points of its conversion table, 0 to 4095", None),
            (
                {"default": -40},
                5000,
                "outside the points of its conversion table, 0 to 4095",
                "-40",
            ),
            (
                {"points": [[8, 0], [16, 1.5]]},
                7,
                "outside the points of its conversion table, 8 to 16",
                None,
            ),
            ({"interpolate": False}, 3, "no point of its conversion table", None),
            (
                {"interpolate": False, "default": 0.5},
                5000,
                "no point of its conversion table",
                "0.5",
            ),
            (
                {"default": 0},
                5000,
                "outside the points of its conversion table, 0 to 4095",
                "0",
            ),
        ],
        ids=[
            "above",
            "above-with-a-default",
            "below",
            "between-two-points",
            "past-the-points",
            "above-with-a-default-of-zero",
        ],
    )
    def test_an_init_the_table_does_not_cover_is_told(
        self, tree: Path, stated: dict[str, Any], init: int, beyond: str, shown: str | None
    ) -> None:
        """With a default or without: the default is what a tool shows for a value it cannot
        read, and not what the value means."""
        conversion = {**self.table(), **stated}
        bag = self.analysed(tree, declare("local", "X", "uint16", conversion=conversion, init=init))
        rest = (
            "and the table states no default for it"
            if shown is None
            else f"so a calibration tool shows the default {shown} for it"
        )
        assert found(bag) == [
            (
                "warning[init-outside-limits]",
                f"init value {init} is {beyond}, {rest}",
                f"{self.HERE}.init",
                self.TOLD,
            )
        ]

    @pytest.mark.parametrize(
        ("interpolate", "init"), [(True, [0, 1, 4095]), (False, [0, 1024, 4095])]
    )
    def test_an_init_the_table_covers_is_no_finding(
        self, tree: Path, interpolate: bool, init: list[int]
    ) -> None:
        conversion = self.table(interpolate=interpolate)
        bag = self.analysed(
            tree, declare("local", "X", "uint16", conversion=conversion, init=init, dimensions=[3])
        )
        assert found(bag) == []

    def test_an_init_covered_and_past_stated_limits_is_told_with_its_reading(
        self, tree: Path
    ) -> None:
        bag = self.analysed(
            tree,
            declare(
                "local",
                "X",
                "uint16",
                unit="degC",
                conversion=self.table(),
                limits={"min": -40, "max": 100},
                init=4095,
            ),
        )
        assert found(bag) == [
            (
                "warning[init-outside-limits]",
                "init value 4095 (= 150 degC) is outside the limits [-40, 100] of 'X', the range "
                "a calibration tool offers",
                f"{self.HERE}.init",
                [],
            )
        ]

    def test_each_value_of_an_init_is_told_once(self, tree: Path) -> None:
        """One the storage does not hold, two the table does not cover - whose default is past the
        limits as well - and one past the limits: three mistakes, each value in one of them."""
        bag = self.analysed(
            tree,
            declare(
                "local",
                "X",
                "uint16",
                conversion=self.table(default=-40),
                limits={"min": 0, "max": 100},
                init=[2048, 5000, 70000, 4095, 6000],
                dimensions=[5],
            ),
        )
        assert [(check, message) for check, message, _, _ in found(bag)] == [
            ("error[init-invalid]", "init value 70000 does not fit into uint16 (0 .. 65535)"),
            (
                "warning[init-outside-limits]",
                "init value 5000 is outside the points of its conversion table, 0 to 4095, so a "
                "calibration tool shows the default -40 for it; 2 of the 5 init values are wrong "
                "this way, the others: 6000",
            ),
            (
                "warning[init-outside-limits]",
                "init value 4095 (= 150) is outside the limits [0, 100] of 'X', the range a "
                "calibration tool offers",
            ),
        ]

    def test_the_table_a_scalar_type_fixes_is_where_the_note_leads(self, tree: Path) -> None:
        bag = self.analysed(
            tree,
            declare("local", "X", typename="Temp_t", init=5000),
            t=types(scalar_type("Temp_t", "uint16", conversion=self.table())),
        )
        assert found(bag) == [
            (
                "warning[init-outside-limits]",
                "init value 5000 is outside the points of its conversion table, 0 to 4095, and "
                "the table states no default for it",
                f"{self.HERE}.init",
                [
                    (
                        "the table is fixed here, by the type 'Temp_t'",
                        "t.ddd.json#types[0].conversion",
                    )
                ],
            )
        ]

    TURNS: ClassVar[list[list[float]]] = [[0, -40], [1024, 25], [2048, 60], [4095, 50]]

    @staticmethod
    def backwards(named: str, why: str) -> str:
        return (
            f"a calibration tool cannot turn a value entered for {named} back into one raw value: "
            f"the physical values of {why}"
        )

    RISES: Final = (
        "its conversion table must rise or fall throughout, and points[2] states 60 before "
    )

    @pytest.mark.parametrize(
        ("stated", "why"),
        [
            ({"points": TURNS}, f"{RISES}points[3] states 50"),
            (
                {"points": [[0, 9], [1, 4.5], [2, 4.5], [3, 1]]},
                "its conversion table must rise or fall throughout, and points[1] states 4.5 "
                "before points[2] states 4.5",
            ),
            (
                {"interpolate": False, "points": [[0, 5], [1, 60], [2, 4], [3, 60.0], [4, 5]]},
                "its conversion table must differ, and points[1] and points[3] both state 60",
            ),
        ],
        ids=["turns", "stands-still", "repeats"],
    )
    def test_a_parameter_s_table_that_does_not_read_backwards_is_refused(
        self, tree: Path, stated: dict[str, Any], why: str
    ) -> None:
        conversion = {**self.table(), **stated}
        bag = self.analysed(
            tree, declare("local", "TempA", "uint16", kind="parameter", conversion=conversion)
        )
        assert found(bag) == [
            (
                "error[table-not-invertible]",
                self.backwards("'TempA'", why),
                f"{self.HERE}.conversion",
                [],
            )
        ]

    @pytest.mark.parametrize(
        "stated",
        [
            {},
            {"points": [[0, 9], [1, 4.5], [2, 1]]},
            {"interpolate": False, "points": [[0, 5], [1, 60], [2, 4]]},
            {"interpolate": False, "points": [[0, 5]]},
        ],
        ids=["rises", "falls", "differs", "one-point"],
    )
    def test_a_table_that_reads_backwards_is_no_finding(
        self, tree: Path, stated: dict[str, Any]
    ) -> None:
        conversion = {**self.table(), **stated}
        bag = self.analysed(
            tree, declare("local", "TempA", "uint16", kind="parameter", conversion=conversion)
        )
        assert found(bag) == []

    @pytest.mark.parametrize(
        ("definition", "told"),
        [
            ({"kind": "parameter"}, True),
            ({"kind": "value_block", "dimensions": [2]}, True),
            ({"kind": "axis", "size": 2}, True),
            ({"kind": "curve", "axis": "Ax"}, True),
            ({"kind": "map", "x_axis": "Ax", "y_axis": "Ax"}, True),
            ({"kind": "measurement"}, False),
            ({"kind": "parameter", "a2l": {"export": False}}, False),
        ],
        ids=["parameter", "value-block", "axis", "curve", "map", "measurement", "not-in-the-a2l"],
    )
    def test_every_kind_a_tool_writes_is_asked(
        self, tree: Path, definition: dict[str, Any], told: bool
    ) -> None:
        """A measurement is only read, so any table does; and nothing writes an object the a2l
        does not carry."""
        bag = self.analysed(
            tree,
            declare("local", "X", "uint16", conversion=self.table(*self.TURNS), **definition),
            declare("local", "Ax", "uint16", kind="axis", size=2),
        )
        assert checks(bag) == (["table-not-invertible"] if told else [])

    def test_an_axis_an_exported_curve_brings_into_the_a2l_is_asked(self, tree: Path) -> None:
        kept = {"a2l": {"export": False}}
        bag = self.analysed(
            tree,
            declare(
                "local",
                "Ax",
                "uint16",
                kind="axis",
                size=2,
                conversion=self.table(*self.TURNS),
                **kept,
            ),
            declare("local", "Gain", "uint16", kind="curve", axis="Ax"),
        )
        assert [(check, where) for check, _, where, _ in found(bag)] == [
            ("error[table-not-invertible]", f"{self.HERE}.conversion")
        ]

    def test_an_object_two_components_declare_is_told_once_at_its_producer(
        self, tree: Path
    ) -> None:
        shared = {"kind": "parameter", "conversion": self.table(*self.TURNS)}
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("input", "X", "uint16", **shared)],
                b=[declare("output", "X", "uint16", **shared)],
            ),
        )
        assert [(check, where) for check, _, where, _ in found(bag)] == [
            (
                "error[table-not-invertible]",
                "b.ddd.json#component.interface[0].definition.conversion",
            )
        ]

    def test_a_type_s_table_is_told_where_a_parameter_names_the_type(self, tree: Path) -> None:
        """Not at the type, which serves the measurement beside it well."""
        bag = self.analysed(
            tree,
            declare("local", "TempA", typename="Temp_t", kind="parameter"),
            declare("local", "TempB", typename="Temp_t"),
            t=types(scalar_type("Temp_t", "uint16", conversion=self.table(*self.TURNS))),
        )
        assert found(bag) == [
            (
                "error[table-not-invertible]",
                self.backwards("'TempA'", f"{self.RISES}points[3] states 50"),
                f"{self.HERE}.typename",
                [
                    (
                        "the table is fixed here, by the type 'Temp_t'",
                        "t.ddd.json#types[0].conversion",
                    )
                ],
            )
        ]

    def test_a_project_may_relax_the_question(self, tree: Path) -> None:
        assert CHECKS["table-not-invertible"].default_severity is Severity.ERROR
        assert CHECKS["table-not-invertible"].overridable
        files = two_components(
            a=[
                declare(
                    "local",
                    "X",
                    "uint16",
                    kind="parameter",
                    conversion=self.table(*self.TURNS),
                )
            ],
            b=[declare("local", "Y")],
        )
        _, bag = run_analysis(tree, files, severities=("table-not-invertible=ignore",))
        assert checks(bag) == []

    def structured(self, tree: Path, *entries: dict[str, Any], **definition: Any) -> DiagnosticBag:
        """The findings of a variable of the structure ``S_t`` that ``entries`` declare."""
        variable = {"kind": "parameter", **definition}
        return self.analysed(
            tree, declare("local", "X", typename="S_t", **variable), t=types(*entries)
        )

    @pytest.mark.parametrize(
        "member",
        [value_member("t", "uint16"), bits_member("t", "uint16", 12)],
        ids=["a-value", "a-bitfield"],
    )
    def test_a_member_of_a_parameter_is_asked_as_a_parameter_is(
        self, tree: Path, member: dict[str, Any]
    ) -> None:
        turns = {**member, "conversion": self.table(*self.TURNS)}
        bag = self.structured(tree, struct_type("S_t", value_member("v"), turns))
        assert found(bag) == [
            (
                "error[table-not-invertible]",
                self.backwards("'X.t'", f"{self.RISES}points[3] states 50"),
                self.HERE,
                [("the table is stated here", "t.ddd.json#types[0].members[1].conversion")],
            )
        ]

    def test_a_member_s_table_that_reads_backwards_is_no_finding(self, tree: Path) -> None:
        """Its own, and the one the scalar type it names fixes."""
        bag = self.structured(
            tree,
            struct_type(
                "S_t",
                value_member("t", "uint16", conversion=self.table()),
                value_member("u", typename="Temp_t"),
            ),
            scalar_type("Temp_t", "uint16", conversion=self.table()),
        )
        assert found(bag) == []

    def test_the_records_of_one_member_are_one_finding(self, tree: Path) -> None:
        """An array of structures under a parameter is a member's, and each member under a table a
        tool cannot read backwards is one finding, however many records it makes."""
        cell = struct_type(
            "Cell_t",
            value_member("t", typename="Temp_t"),
            value_member("u", "uint16", conversion=self.table(*self.TURNS)),
        )
        bag = self.structured(
            tree,
            struct_type("S_t", value_member("cells", typename="Cell_t", dimensions=[7])),
            cell,
            scalar_type(
                "Temp_t",
                "uint8",
                conversion={"interpolate": False, "points": [[0, 5], [1, 5]]},
            ),
        )

        def records(member: str) -> str:
            named = ", ".join(f"'X.cells[{index}].{member}'" for index in range(5))
            return f"{named} and 2 others"

        assert found(bag) == [
            (
                "error[table-not-invertible]",
                self.backwards(
                    records("t"),
                    "their conversion table must differ, and points[0] and points[1] both state 5",
                ),
                self.HERE,
                [
                    (
                        "the table is fixed here, by the type 'Temp_t'",
                        "t.ddd.json#types[2].conversion",
                    )
                ],
            ),
            (
                "error[table-not-invertible]",
                self.backwards(
                    records("u"),
                    "their conversion table must rise or fall throughout, and points[2] states 60 "
                    "before points[3] states 50",
                ),
                self.HERE,
                [("the table is stated here", "t.ddd.json#types[1].members[1].conversion")],
            ),
        ]

    @pytest.mark.parametrize(
        ("member", "definition"),
        [
            (value_member("t", "uint16"), {"kind": "measurement"}),
            (value_member("t", "uint16"), {"a2l": {"export": False}}),
            (value_member("t", "uint16", a2l={"export": False}), {}),
        ],
        ids=["a-measurement", "an-object-not-in-the-a2l", "a-member-not-in-the-a2l"],
    )
    def test_a_member_no_tool_writes_is_not_asked(
        self, tree: Path, member: dict[str, Any], definition: dict[str, Any]
    ) -> None:
        conversion = self.table(*self.TURNS)
        bag = self.structured(
            tree, struct_type("S_t", {**member, "conversion": conversion}), **definition
        )
        assert found(bag) == []

    def test_a_member_the_a2l_leaves_out_is_told_for_that_alone(self, tree: Path) -> None:
        """A signed bitfield of a parameter has no record, so no tool writes it."""
        conversion = self.table([-4, 0], [0, 1], [3, 0])
        bag = self.structured(
            tree, struct_type("S_t", bits_member("bias", "sint8", 3, conversion=conversion))
        )
        assert checks(bag) == ["a2l-unrepresentable"]

    @pytest.mark.parametrize(
        ("other", "said"),
        [
            (
                {"points": [[0, -40], [1024, 25], [2048, 61], [4095, 150]]},
                "table(4 points, interpolate=true) != table(4 points, interpolate=true) (first "
                "differs at points[2]: [2048, 61] != [2048, 60])",
            ),
            (
                {"points": [[0, -40], [1024.5, 25], [2048, 60], [4095, 150]]},
                "table(4 points, interpolate=true) != table(4 points, interpolate=true) (first "
                "differs at points[1]: [1024.5, 25] != [1024, 25])",
            ),
            (
                {"points": [[0, -40], [1024, 25], [2048, 60]]},
                "table(3 points, interpolate=true) != table(4 points, interpolate=true)",
            ),
            (
                {"default": 0},
                "table(4 points, interpolate=true, default=0) != table(4 points, interpolate=true)",
            ),
            (
                {"interpolate": False},
                "table(4 points, interpolate=false) != table(4 points, interpolate=true)",
            ),
        ],
        ids=["an-output", "an-input", "a-shorter-table", "a-default", "interpolate"],
    )
    def test_two_declarations_say_where_their_tables_part(
        self, tree: Path, other: dict[str, Any], said: str
    ) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", "float32", conversion=self.table())]
                if other.get("interpolate", True)
                else [declare("output", "X", "uint16", conversion=self.table())],
                b=[
                    declare(
                        "input",
                        "X",
                        "float32" if other.get("interpolate", True) else "uint16",
                        conversion={**self.table(), **other},
                    )
                ],
            ),
        )
        assert [(check, message) for check, message, _, _ in found(bag)] == [
            (
                "error[definition-mismatch]",
                f"'X' is declared differently by component 'B' than by 'A' (conversion: {said})",
            )
        ]

    def test_a_table_against_another_kind_is_told_by_their_spellings(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", "uint16", conversion={"factor": 0.1})],
                b=[declare("input", "X", "uint16", conversion=self.table())],
            ),
        )
        assert (
            "(conversion: table(4 points, interpolate=true) != linear(factor=0.1, offset=0))"
            in (messages(bag))
        ), messages(bag)

    def test_one_table_spelled_two_ways_is_one_table(self, tree: Path) -> None:
        spelled = [[0, -40.0], [1024, 25.0], [2048, 6e1], [4095, 150]]
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", "uint16", conversion=self.table(default=0))],
                b=[declare("input", "X", "uint16", conversion=self.table(*spelled, default=0.0))],
            ),
        )
        assert found(bag) == []

    def test_an_axis_and_its_input_under_two_tables_say_where_they_part(self, tree: Path) -> None:
        """Beside a unit that differs: two tables of one length read alike otherwise."""
        bag = self.analysed(
            tree,
            declare(
                "local",
                "Ax",
                "uint16",
                kind="axis",
                size=2,
                unit="degC",
                input="Temp",
                conversion=self.table(),
            ),
            declare(
                "local",
                "Temp",
                "uint16",
                unit="K",
                conversion=self.table([0, 233], [1024, 298], [2048, 333], [4095, 423]),
            ),
        )
        (finding,) = bag
        assert finding.check == "input-mismatch"
        assert [text for text, _ in finding.notes] == [
            "the input is declared here",
            "the conversions differ too: 'Ax' is table(4 points, interpolate=true), 'Temp' is "
            "table(4 points, interpolate=true) (first differs at points[0]: [0, -40] != [0, 233])",
        ]

    @pytest.mark.parametrize("typed", [False, True], ids=["by-the-member", "by-a-type"])
    def test_the_ends_of_a_member_s_table_are_looked_for_once_for_all_its_records(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, typed: bool
    ) -> None:
        """They are looked for among all of its points, so the walk is counted: 100,000 records
        under a table of 65,535 points took over two minutes, each looking for them again."""
        looked: list[Any] = []
        ends = conversion_module.physical_range

        def counted(conversion: Any, raw_min: float, raw_max: float) -> tuple[float, float]:
            looked.append(conversion)
            return ends(conversion, raw_min, raw_max)

        monkeypatch.setattr(conversion_module, "physical_range", counted)
        monkeypatch.setattr(types_module, "physical_range", counted)
        entries = [scalar_type("Temp_t", "uint16", conversion=self.table())] if typed else []
        member = (
            value_member("temp", typename="Temp_t")
            if typed
            else value_member("temp", "uint16", conversion=self.table())
        )

        def walks(records: int) -> int:
            looked.clear()
            bag = self.analysed(
                tree,
                declare("local", "X", typename="S_t", dimensions=[records]),
                t=types(*entries, struct_type("S_t", member)),
            )
            assert found(bag) == []
            return len(looked)

        assert walks(1) > 0
        assert walks(50) == walks(1)


def _named(place: str, name: str) -> dict[str, Any]:
    """A project that passes but for ``name``, written as the name of ``place``."""
    enum = {"kind": "enum", "name": "Mode_e", "enumerators": [{"name": "MODE_OFF", "value": 0}]}
    holder = component("A", declare("local", "X"))
    files: dict[str, Any] = {"project.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": holder}
    if place == "project":
        files["project.ddd.json"] = project(name, "a.ddd.json")
    elif place == "component":
        files["a.ddd.json"] = component(name, declare("local", "X"))
    elif place == "variable":
        files["a.ddd.json"] = component("A", declare("local", name))
    elif place == "constant":
        files["a.ddd.json"] = component(
            "A", declare("local", "X"), constants=[{"name": name, "value": 1}]
        )
    elif place in ("enum", "enumerator"):
        named = (
            {**enum, "name": name}
            if place == "enum"
            else {**enum, "enumerators": [{"name": name, "value": 0}]}
        )
        files["a.ddd.json"] = component("A", declare("local", "X", conversion=named))
    else:
        entry = {
            "scalar type": scalar_type(name),
            "structure": struct_type(name),
            "member": struct_type("S_t", value_member(name)),
            "external type": {"type": "external", "name": name, "header": "<stddef.h>"},
        }[place]
        files["project.ddd.json"] = project("P", "t.ddd.json", "a.ddd.json")
        files["t.ddd.json"] = types(entry)
    return files


_FILE_SCOPE: Final = ("variable", "structure", "enum", "enumerator", "constant")
"""What shares the file scope of the generated c, where C11 7.1.3 reserves the most."""

_OWN_SCOPE: Final = ("member", "scalar type", "component", "project")
"""A member is declared inside its structure, a scalar type's name reaches no generated c, and a
component's and a project's name name files and the a2l: none of them is at file scope."""

_SAID: Final = {
    "variable": "variable name '{}'",
    "scalar type": "type name '{}'",
    "structure": "type name '{}'",
    "external type": "type name '{}'",
    "enum": "enum name '{}'",
    "enumerator": "enumerator '{}' of enum 'Mode_e'",
    "constant": "constant name '{}'",
    "member": "member '{}' of structure 'S_t'",
    "component": "component name '{}'",
    "project": "project name '{}'",
}
"""How the finding names the name, before it says who keeps it."""

_BY_C: Final = "is reserved by the c language"
_BY_DDD: Final = "holds a double underscore, which DDD keeps for the names it generates"

_KEPT: Final = {
    "int": {"file": _BY_C, "own": _BY_C, "external": _BY_C},
    "size_t": {"file": _BY_C, "own": _BY_C, "external": None},
    "__speed": {"file": _BY_C, "own": _BY_C, "external": None},
    "_Speed": {"file": _BY_C, "own": _BY_C, "external": None},
    "_speed": {"file": _BY_C, "own": None, "external": None},
    "time": {"file": _BY_C, "own": None, "external": None},
    "log": {"file": _BY_C, "own": None, "external": None},
    "round": {"file": _BY_C, "own": None, "external": None},
    "errno": {"file": _BY_C, "own": _BY_C, "external": None},
    "Speed__raw": {"file": _BY_DDD, "own": _BY_DDD, "external": None},
    "Speed_raw": {"file": None, "own": None, "external": None},
}
"""Who keeps each name from a project, by where it is written: c, DDD, or nobody."""


def _scope(place: str) -> str:
    return "file" if place in _FILE_SCOPE else "own" if place in _OWN_SCOPE else "external"


class TestWhoKeepsANameByWhereItIsWritten:
    """``reserved-identifier`` follows C11 7.1.3 by scope. A name of the C library, ``time`` or
    ``log``, and a leading underscore, ``_speed``, are refused at file scope alone; a double
    underscore further in, ``Speed__raw``, is refused everywhere as DDD's own rule, in words that
    say so; an external type's name is refused only as a keyword, its header declaring it."""

    @pytest.mark.parametrize(
        ("place", "name"),
        [(place, name) for name in _KEPT for place in _SAID],
    )
    def test_the_finding_says_who_keeps_the_name(self, tree: Path, place: str, name: str) -> None:
        _, bag = run_analysis(tree, _named(place, name))
        found = [d.message for d in bag if d.check == "reserved-identifier"]
        why = _KEPT[name][_scope(place)]
        assert found == ([] if why is None else [f"{_SAID[place].format(name)} {why}"])


C11_KEYWORDS: Final = [
        "auto", "break", "case", "char", "const", "continue", "default", "do", "double", "else",
        "enum", "extern", "float", "for", "goto", "if", "inline", "int", "long", "register",
        "restrict", "return", "short", "signed", "sizeof", "static", "struct", "switch",
        "typedef", "union", "unsigned", "void", "volatile", "while", "_Alignas", "_Alignof",
        "_Atomic", "_Bool", "_Complex", "_Generic", "_Imaginary", "_Noreturn", "_Static_assert",
        "_Thread_local",
]  # fmt: skip
"""The 44 keywords of C11, clause 6.4.1, written out."""

C23_KEYWORDS: Final = [
        "alignas", "alignof", "auto", "bool", "break", "case", "char", "const", "constexpr",
        "continue", "default", "do", "double", "else", "enum", "extern", "false", "float",
        "for", "goto", "if", "inline", "int", "long", "nullptr", "register", "restrict",
        "return", "short", "signed", "sizeof", "static", "static_assert", "struct", "switch",
        "thread_local", "true", "typedef", "typeof", "typeof_unqual", "union", "unsigned",
        "void", "volatile", "while", "_Alignas", "_Alignof", "_Atomic", "_BitInt", "_Bool",
        "_Complex", "_Decimal128", "_Decimal32", "_Decimal64", "_Generic", "_Imaginary",
        "_Noreturn", "_Static_assert", "_Thread_local",
]  # fmt: skip
"""The keywords of C23, clause 6.4.1 of ISO/IEC 9899:2024, written out: it spells ``alignas``,
``alignof``, ``bool``, ``static_assert`` and ``thread_local`` as plain words, keeps C11's
underscore-and-capital spellings of them as alternatives, and adds ``constexpr``, ``false``,
``nullptr``, ``true``, ``typeof``, ``typeof_unqual``, ``_BitInt`` and the three ``_Decimal``
ones."""


class TestEveryKeywordOfCIsRefusedAsAName:
    """A keyword of C11 or of C23 may not be used as a name: the finding says which word.

    The words are those of the two standards, written out here: they are what the table in
    :mod:`ddd.models.reserved` has to hold, not something read back from it. Each is tried
    twice. A name that starts with an underscore and an upper-case letter is reserved for any
    use, which is why a variable is refused the 14 words spelled so whatever the table holds.
    The name of an external type meets the table and no such rule, its header declaring it: there
    each word's entry in the table is the only thing that refuses it. The last test holds what
    neither can see, a word in the table that neither standard has.
    """

    WORDS = sorted({*C11_KEYWORDS, *C23_KEYWORDS})

    @pytest.mark.parametrize("word", WORDS)
    def test_a_variable_of_that_name_is_refused(self, tree: Path, word: str) -> None:
        _, bag = run_analysis(tree, _named("variable", word))
        found = [(d.check, d.message) for d in bag]
        assert found == [
            ("reserved-identifier", f"variable name '{word}' is reserved by the c language")
        ]

    @pytest.mark.parametrize("word", WORDS)
    def test_an_external_type_of_that_name_is_refused(self, tree: Path, word: str) -> None:
        _, bag = run_analysis(tree, _named("external type", word))
        found = [(d.check, d.message) for d in bag]
        assert found == [
            ("reserved-identifier", f"type name '{word}' is reserved by the c language")
        ]

    def test_the_table_holds_no_word_that_neither_standard_has(self) -> None:
        from ddd.models.reserved import C_KEYWORDS

        assert {*C11_KEYWORDS, *C23_KEYWORDS} == C_KEYWORDS


class TestEnums:
    def enum(self, *pairs: tuple[str, int]) -> dict[str, object]:
        return {
            "kind": "enum",
            "name": "Mode",
            "enumerators": [{"name": name, "value": value} for name, value in pairs],
        }

    def test_same_enum_twice_is_fine(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", conversion=self.enum(("A", 0), ("B", 1)))],
                b=[declare("input", "X", conversion=self.enum(("A", 0), ("B", 1)))],
            ),
        )
        assert checks(bag) == []
        assert dictionary is not None
        assert [enum.name for enum in dictionary.enums] == ["Mode"]

    def test_conflicting_enum(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", conversion=self.enum(("A", 0)))],
                b=[declare("local", "Y", conversion=self.enum(("A", 1)))],
            ),
        )
        assert checks(bag) == ["enum-conflict"]
        assert "first defined as: A=0" in messages(bag)

    def test_reordered_enumerators_are_one_finding(self, tree: Path) -> None:
        """A reordering is ``enum-conflict``'s mistake alone, not ``definition-mismatch``'s too.

        ``_conversion_value`` folds no enumerators into the compared value, or this same reordering
        would also fail the interface table's ``conversion`` field - reported a second time, and
        uselessly: that field explains itself with ``EnumConversion.describe``, which names only the
        enum, so the second message would print identical text (``enum(Mode)``) on both sides.
        """
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", conversion=self.enum(("A", 0), ("B", 1)))],
                b=[declare("input", "X", conversion=self.enum(("B", 1), ("A", 0)))],
            ),
        )
        assert checks(bag) == ["enum-conflict"]

    def test_revalued_enumerators_are_one_finding(self, tree: Path) -> None:
        """Same shape as the reordering above, but the enumerators keep their order and one
        changes value instead - ``enum-conflict`` alone owns that disagreement too."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", conversion=self.enum(("A", 0), ("B", 1)))],
                b=[declare("input", "X", conversion=self.enum(("A", 0), ("B", 2)))],
            ),
        )
        assert checks(bag) == ["enum-conflict"]

    def test_enum_against_linear_is_a_definition_mismatch(self, tree: Path) -> None:
        """The kinds differ, so this is ``_conversion_value``'s finding, not
        ``enum-conflict``'s: a linear conversion is never an ``EnumConversion``, so
        ``_register_enum`` never runs for it and there is nothing there to compare against."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", conversion=self.enum(("A", 0), ("B", 1)))],
                b=[declare("input", "X", conversion={"factor": 2.0})],
            ),
        )
        assert checks(bag) == ["definition-mismatch"]

    def test_differently_named_enums_are_a_definition_mismatch_not_a_conflict(
        self, tree: Path
    ) -> None:
        """The enum registry keys by name, so two differently named enums never meet inside
        ``_register_enum`` and there is no ``enum-conflict`` to report - but the generated
        ``typedef enum`` names still differ, which is exactly what ``definition-mismatch`` is
        for, even with the same values behind the name.

        The second enum's enumerators are named ``P``/``Q`` rather than ``A``/``B``: enums
        share one c enumerator namespace, and naming this one ``A``/``B`` too would raise the
        unrelated ``name-collision`` alongside the finding this test pins.
        """
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", conversion=self.enum(("A", 0), ("B", 1)))],
                b=[
                    declare(
                        "input",
                        "X",
                        conversion={
                            "kind": "enum",
                            "name": "OtherMode",
                            "enumerators": [
                                {"name": "P", "value": 0},
                                {"name": "Q", "value": 1},
                            ],
                        },
                    )
                ],
            ),
        )
        assert checks(bag) == ["definition-mismatch"]
        assert "conversion: enum(OtherMode) != enum(Mode)" in messages(bag)

    def test_duplicate_enumerator_value(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", conversion=self.enum(("A", 0), ("B", 0)))],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["enum-duplicate-value"]

    def test_enumerator_does_not_fit_the_datatype(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", conversion=self.enum(("A", 300)))],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["init-invalid"]
        assert "do not fit into uint8" in messages(bag)

    def test_an_enumerator_out_of_range_sits_at_the_enum_that_states_it(self, tree: Path) -> None:
        """Where the enum is written, as it is on a type - not on the whole declaration.

        An editor underlines what a finding points at, and pointing at ``definition``
        underlined the name, the datatype and the limits as well as the enumerator nobody
        can hold.
        """
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", conversion=self.enum(("A", 300)))],
                b=[declare("local", "Y")],
            ),
        )
        finding = next(iter(bag))
        assert finding.location is not None
        assert finding.location.pointer == "component.interface[0].definition.conversion"

    def test_the_conflict_note_points_at_the_first_definition(self, tree: Path) -> None:
        """The note's "first defined as" is the first one, whoever documents the enum best.

        A better documented copy replaces the registered conversion, because that is the
        spelling the types header takes; the place it was first written stays, or the note
        sends the reader to a file that agrees with the one in front of them.
        """
        documented = self.enum(("A", 0))
        documented["enumerators"] = [{"name": "A", "value": 0, "description": "idle"}]
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json", "c.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", conversion=self.enum(("A", 0)))),
                "b.ddd.json": component("B", declare("local", "Y", conversion=documented)),
                "c.ddd.json": component("C", declare("local", "Z", conversion=self.enum(("A", 1)))),
            },
        )
        assert checks(bag) == ["enum-conflict"]
        _, where = next(iter(bag)).notes[1]
        assert where is not None
        assert where.path.name == "a.ddd.json"

    def test_a_conflicting_copy_screens_the_enumerators_it_adds(self, tree: Path) -> None:
        """Every registration screens its enumerators, a conflicting copy's as well as the first.

        The names of a second copy reach the same header, so an enumerator only that copy introduces
        takes a c identifier like any other: ``EXTRA``, which only ``B``'s copy holds, collides with
        the variable of that name. A screening that stopped at the conflict would let it take the
        identifier in silence.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json", "c.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "X", conversion=self.enum(("OFF", 0), ("ON", 1)))
                ),
                "b.ddd.json": component(
                    "B",
                    declare(
                        "local", "Y", conversion=self.enum(("OFF", 0), ("ON", 1), ("EXTRA", 2))
                    ),
                ),
                "c.ddd.json": component("C", declare("local", "EXTRA")),
            },
        )
        assert sorted(checks(bag)) == ["enum-conflict", "name-collision"], messages(bag)
        assert (
            "'EXTRA' is declared as a variable and is also an enumerator of enum 'Mode'; "
            "both become the same c identifier"
        ) in messages(bag)
        collision = next(finding for finding in bag if finding.check == "name-collision")
        ((note, place),) = collision.notes
        assert note == "enumerator declared here"
        assert place is not None
        assert (place.path.name, place.pointer) == (
            "b.ddd.json",
            "component.interface[0].definition.conversion",
        )

    def test_an_identical_copy_collides_with_nothing(self, tree: Path) -> None:
        """Screening the second copy must not report its enumerators against its own."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", conversion=self.enum(("OFF", 0)))],
                b=[declare("input", "X", conversion=self.enum(("OFF", 0)))],
            ),
        )
        assert checks(bag) == []

    def test_a_value_outside_the_datatype_and_the_c_int_is_reported_once(self, tree: Path) -> None:
        """The c int bound only covers values the datatype holds; one bad value, one finding."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype="sint32", conversion=self.enum(("BIG", 2**31)))],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["init-invalid"]
        assert "do not fit into sint32" in messages(bag)
        assert "c 'int'" not in messages(bag)

    @pytest.mark.parametrize(
        ("datatype", "value"),
        [
            ("sint64", -(2**63)),
            ("sint64", 2**63 - 1),
            ("uint32", 2**32 - 1),
            ("uint64", 2**64 - 1),
        ],
    )
    def test_an_enumerator_at_an_end_of_its_datatype_is_held_to_the_c_int_alone(
        self, tree: Path, datatype: str, value: int
    ) -> None:
        """The datatype holds it, so the one finding is that a c ``int`` does not."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype=datatype, conversion=self.enum(("EDGE", value)))],
                b=[declare("local", "Y")],
            ),
        )
        assert checks(bag) == ["init-invalid"]
        assert "do not fit into a c 'int'" in messages(bag)
        assert datatype not in messages(bag)

    @pytest.mark.parametrize(
        ("datatype", "value"),
        [("uint32", 2**32), ("sint32", -(2**31) - 1), ("sint32", 2**31), ("uint8", 256)],
    )
    def test_an_enumerator_one_past_its_datatype_is_held_to_the_datatype_alone(
        self, tree: Path, datatype: str, value: int
    ) -> None:
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype=datatype, conversion=self.enum(("EDGE", value)))],
                b=[declare("local", "Y")],
            ),
        )
        where = (tree / "a.ddd.json").resolve().as_posix()
        assert messages(bag) == (
            f"{where}#component.interface[0].definition.conversion: "
            f"error[init-invalid]: enumerator(s) EDGE={value} of enum 'Mode' "
            f"do not fit into {datatype}"
        )

    @pytest.mark.parametrize(
        ("value", "taken"),
        [(-(2**31), True), (2**31 - 1, True), (-(2**31) - 1, False), (2**31, False)],
    )
    def test_an_enumerator_is_taken_from_the_lowest_to_the_highest_c_int_holds(
        self, tree: Path, value: int, taken: bool
    ) -> None:
        """A 64 bit datatype holds all four, so only the c ``int`` every enumerator has to be
        one of decides."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", datatype="sint64", conversion=self.enum(("EDGE", value)))],
                b=[declare("local", "Y")],
            ),
        )
        if taken:
            assert checks(bag) == []
        else:
            where = (tree / "a.ddd.json").resolve().as_posix()
            assert messages(bag) == (
                f"{where}#component.interface[0].definition.conversion: "
                f"error[init-invalid]: enumerator(s) EDGE={value} of enum 'Mode' "
                "do not fit into a c 'int', which every enumerator has to"
            )


class TestOneEnumOneList:
    """An enum has one list of enumerators, the first: a declared type's copy before a
    component's, the types by their names, the components in load order.

    ``enum-conflict`` reports every copy that differs from it. Where a run relaxes the check, the
    types header still holds one ``typedef enum``, so what an object of the dictionary states of its
    enum is that list too, whatever its own declaration says.
    """

    @staticmethod
    def mode(**enumerators: int) -> dict[str, Any]:
        return {"kind": "enum", "name": "Mode_e", "enumerators": enumerators}

    @staticmethod
    def spelled(conversion: Any) -> str:
        assert conversion.name == "Mode_e"
        return conversion.spell_enumerators()

    def test_every_object_and_member_states_the_list_of_the_enum(self, tree: Path) -> None:
        """``Mode_t``'s list is the first of four. An object and a member stating another, and those
        naming a type that states it or another, state it with the limits it spans."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "types.ddd.json"),
                "types.ddd.json": types(
                    scalar_type("Mode_t", "uint8", conversion=self.mode(M_OFF=0, M_ON=2)),
                    scalar_type("Other_t", "uint8", conversion=self.mode(M_OFF=0, M_ON=4)),
                    struct_type(
                        "Zone_t",
                        value_member("own", "uint8", conversion=self.mode(M_OFF=0, M_ON=1)),
                        value_member("typed", typename="Mode_t"),
                        value_member("typed_otherwise", typename="Other_t"),
                    ),
                ),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Own", conversion=self.mode(M_OFF=0, M_ON=3)),
                    declare("local", "Typed", typename="Mode_t"),
                    declare("local", "TypedOtherwise", typename="Other_t"),
                    declare("local", "Zone", typename="Zone_t"),
                ),
            },
        )
        assert checks(bag) == ["enum-conflict"] * 3, messages(bag)
        assert dictionary is not None
        (enum,) = dictionary.enums
        assert self.spelled(enum) == "M_OFF=0, M_ON=2"
        stated = dictionary.comparable
        assert sorted(stated) == [
            "Own",
            "Typed",
            "TypedOtherwise",
            "Zone.own",
            "Zone.typed",
            "Zone.typed_otherwise",
        ]
        for name, entry in stated.items():
            assert entry.conversion == enum, name
            assert (entry.limits.min, entry.limits.max) == (0, 2), name

    def test_limits_an_object_states_stay_its_own(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", conversion=self.mode(M_OFF=0, M_ON=2))],
                b=[
                    declare(
                        "local",
                        "Y",
                        conversion=self.mode(M_OFF=0, M_ON=1),
                        limits={"min": 0, "max": 1},
                    )
                ],
            ),
        )
        assert dictionary is not None
        entry = dictionary.by_name["Y"]
        assert self.spelled(entry.conversion) == "M_OFF=0, M_ON=2"
        assert (entry.limits.min, entry.limits.max) == (0, 1)

    TYPES_BY_NAME: ClassVar[dict[str, Any]] = {
        "z.ddd.json": types(scalar_type("Zulu_t", "uint8", conversion=mode(M_ON=1))),
        "a.ddd.json": types(scalar_type("Alpha_t", "uint8", conversion=mode(M_ON=2))),
    }
    A_TYPE_AFTER_A_COMPONENT: ClassVar[dict[str, Any]] = {
        "c.ddd.json": component("C", declare("local", "X", conversion=mode(M_ON=1))),
        "t.ddd.json": types(scalar_type("Mode_t", "uint8", conversion=mode(M_ON=2))),
    }
    COMPONENTS_AS_INCLUDED: ClassVar[dict[str, Any]] = {
        "z.ddd.json": component("Z", declare("local", "X", conversion=mode(M_ON=2))),
        "a.ddd.json": component("A", declare("local", "Y", conversion=mode(M_ON=1))),
    }

    @pytest.mark.parametrize(
        ("files", "first", "differs"),
        [
            pytest.param(TYPES_BY_NAME, "a.ddd.json", "z.ddd.json", id="the types by name"),
            pytest.param(
                A_TYPE_AFTER_A_COMPONENT, "t.ddd.json", "c.ddd.json", id="a type before a component"
            ),
            pytest.param(
                COMPONENTS_AS_INCLUDED, "z.ddd.json", "a.ddd.json", id="the components as included"
            ),
        ],
    )
    def test_which_copy_is_the_first(
        self, tree: Path, files: dict[str, Any], first: str, differs: str
    ) -> None:
        """The files are included in the order they are written in, which only the components
        follow."""
        dictionary, bag = run_analysis(tree, {"project.ddd.json": project("P", *files), **files})
        (finding,) = bag
        assert finding.check == "enum-conflict"
        assert finding.location is not None
        assert finding.location.path.name == differs
        (here, _), (there, place) = finding.notes
        assert (here, there) == ("here: M_ON=1", "first defined as: M_ON=2")
        assert place is not None
        assert place.path.name == first
        assert dictionary is not None
        (enum,) = dictionary.enums
        assert self.spelled(enum) == "M_ON=2"

    def test_copies_that_agree_state_the_best_documented_one(self, tree: Path) -> None:
        """Two copies of one list differ in their texts alone: nothing is reported, and both
        objects state the texts the types header carries."""
        documented = self.mode()
        documented["enumerators"] = [{"name": "M_OFF", "value": 0, "description": "at rest"}]
        dictionary, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "X", conversion=self.mode(M_OFF=0))],
                b=[declare("local", "Y", conversion=documented)],
            ),
        )
        assert checks(bag) == []
        assert dictionary is not None
        (enum,) = dictionary.enums
        assert [entry.description for entry in enum.enumerators] == ["at rest"]
        assert [dictionary.by_name[name].conversion for name in ("X", "Y")] == [enum, enum]

    def test_an_axis_and_its_input_under_one_enum_have_one_conversion(self, tree: Path) -> None:
        """Their units differ, which is told; their two copies of ``Mode_e`` are one enum's, so the
        finding does not add that ``enum(Mode_e)`` is not ``enum(Mode_e)``."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("local", "N", unit="rpm", conversion=self.mode(M_OFF=0, M_ON=2))],
                b=[
                    declare(
                        "local",
                        "N_ax",
                        kind="axis",
                        size=2,
                        input="N",
                        unit="1/s",
                        conversion=self.mode(M_OFF=0, M_ON=1),
                    )
                ],
            ),
            severities=["enum-conflict=ignore", "local-conflict=ignore"],
        )
        (finding,) = bag
        assert finding.check == "input-mismatch"
        assert [text for text, _ in finding.notes] == ["the input is declared here"]


class TestWhatAnObjectAsksOfItsEnum:
    """The storage, the stated limits and the init of an object are held to the enum's one list.

    Where a declaration states another copy of ``Mode_e``, the header, the a2l and the dictionary
    still hand its object the first one. ``enum-conflict`` is relaxed here, and is tested with the
    copies themselves; a finding about the first list says where that list is.
    """

    mode = staticmethod(TestOneEnumOneList.mode)

    def told(self, tree: Path, files: dict[str, Any]) -> list[str]:
        """Every finding and note, a line each, with the files named without their folder."""
        _, bag = run_analysis(
            tree,
            {"project.ddd.json": project("P", *files), **files},
            severities=["enum-conflict=ignore"],
        )
        where = tree.resolve().as_posix()
        return [line.replace(f"{where}/", "") for line in messages(bag).splitlines()]

    def first_as(self, storage: str = "uint16", /, **enumerators: int) -> dict[str, Any]:
        """The file every project here takes the enum's list from: a type sorting first, in a
        storage that holds all of them."""
        conversion = self.mode(**enumerators)
        return {"first.ddd.json": types(scalar_type("A_t", storage, conversion=conversion))}

    FIRST = "first.ddd.json#types[0].conversion"

    def stated_by(self, owner: str, own: dict[str, Any], **more: Any) -> dict[str, Any]:
        """A file whose ``owner`` states ``own``, in a ``uint8`` or in three bits of one."""
        if owner == "declaration":
            return {"b.ddd.json": component("B", declare("local", "Y", conversion=own, **more))}
        if owner == "type":
            return {"b.ddd.json": types(scalar_type("B_t", "uint8", conversion=own, **more))}
        member = bits_member("m", "uint8", 3) if owner == "bitfield" else value_member("m", "uint8")
        return {"b.ddd.json": types(struct_type("B_t", {**member, "conversion": own, **more}))}

    OWNERS: ClassVar[dict[str, tuple[str, str, str]]] = {
        "declaration": ("component.interface[0].definition", "uint8", "'Y'"),
        "type": ("types[0]", "uint8", "type 'B_t'"),
        "member": ("types[0].members[0]", "uint8", "member 'm' of structure 'B_t'"),
        "bitfield": (
            "types[0].members[0]",
            "the 3-bit field of uint8",
            "member 'm' of structure 'B_t'",
        ),
    }
    """Where each states its conversion, its storage, and how a finding names it: an editor repeats
    the finding at the first list, whose reader has another object in front of them."""

    @pytest.mark.parametrize("owner", OWNERS)
    def test_a_value_of_the_first_list_has_to_fit_the_storage(self, tree: Path, owner: str) -> None:
        """300 is nothing ``owner`` wrote, and the header gives it to its object all the same."""
        files = self.first_as(M_OFF=0, M_ON=300)
        files |= self.stated_by(owner, self.mode(M_OFF=0, M_ON=1))
        pointer, storage, named = self.OWNERS[owner]
        assert self.told(tree, files) == [
            f"b.ddd.json#{pointer}.conversion: error[init-invalid]: enumerator(s) M_ON=300 of enum "
            f"'Mode_e', as first defined, do not fit into {storage}, the storage of {named}",
            f"    note: {self.FIRST}: first defined here",
        ]

    def test_the_storage_is_asked_at_both_of_its_ends(self, tree: Path) -> None:
        """A ``uint8`` holds 0 and 255, and neither the value below the one nor that above."""
        files = self.first_as("sint16", M_UNDER=-1, M_LOWEST=0, M_HIGHEST=255, M_OVER=256)
        files |= self.stated_by("declaration", self.mode(M_ON=1))
        assert self.told(tree, files) == [
            "b.ddd.json#component.interface[0].definition.conversion: error[init-invalid]: "
            "enumerator(s) M_UNDER=-1, M_OVER=256 of enum 'Mode_e', as first defined, do not fit "
            "into uint8, the storage of 'Y'",
            f"    note: {self.FIRST}: first defined here",
        ]

    def test_an_enumerator_wrong_in_both_lists_is_one_finding(self, tree: Path) -> None:
        """``M_ON`` is 300 in both, which is told of the list written there. ``M_MAX`` is in the
        first one alone, though the other has a name of its own for 400."""
        files = self.first_as(M_OFF=0, M_ON=300, M_MAX=400)
        files |= self.stated_by("declaration", self.mode(M_OFF=1, M_ON=300, M_TOP=400))
        at = "b.ddd.json#component.interface[0].definition.conversion: error[init-invalid]"
        assert self.told(tree, files) == [
            f"{at}: enumerator(s) M_ON=300, M_TOP=400 of enum 'Mode_e' do not fit into uint8",
            f"{at}: enumerator(s) M_MAX=400 of enum 'Mode_e', as first defined, do not fit into "
            "uint8, the storage of 'Y'",
            f"    note: {self.FIRST}: first defined here",
        ]

    @pytest.mark.parametrize("owner", OWNERS)
    def test_stated_limits_lie_within_the_span_of_the_first_list(
        self, tree: Path, owner: str
    ) -> None:
        files = self.first_as(M_OFF=0, M_ON=2)
        files |= self.stated_by(owner, self.mode(M_OFF=0, M_ON=3), limits={"min": 0, "max": 3})
        pointer, _, named = self.OWNERS[owner]
        assert self.told(tree, files) == [
            f"b.ddd.json#{pointer}.limits: warning[limits-out-of-range]: limits [0, 3] of {named} "
            "exceed the range [0, 2] of the enumerators of 'Mode_e', as first defined",
            f"    note: {self.FIRST}: first defined here",
        ]

    @pytest.mark.parametrize("owner", OWNERS)
    def test_limits_past_the_list_written_there_alone_are_no_finding(
        self, tree: Path, owner: str
    ) -> None:
        files = self.first_as(M_OFF=0, M_ON=2)
        files |= self.stated_by(owner, self.mode(M_OFF=0, M_ON=1), limits={"min": 0, "max": 2})
        assert self.told(tree, files) == []

    def test_an_init_lies_within_the_span_of_the_first_list(self, tree: Path) -> None:
        """3 is the ``M_ON`` of the copy written there, and names nothing in the one carried."""
        files = self.first_as(M_OFF=0, M_ON=2)
        files |= self.stated_by("declaration", self.mode(M_OFF=0, M_ON=3), init=3)
        assert self.told(tree, files) == [
            "b.ddd.json#component.interface[0].definition.init: warning[init-outside-limits]: init "
            "value 3 is outside the limits [0, 2] of 'Y', the range a calibration tool offers",
            f"    note: {self.FIRST}: the limits are the span of the enumerators of 'Mode_e', "
            "first defined here",
        ]

    def test_an_init_past_the_list_written_there_alone_is_no_finding(self, tree: Path) -> None:
        files = self.first_as(M_OFF=0, M_ON=2)
        files |= self.stated_by("declaration", self.mode(M_OFF=0, M_ON=1), init=2)
        assert self.told(tree, files) == []

    def test_an_init_of_a_type_whose_copy_differs_is_held_to_the_first_list(
        self, tree: Path
    ) -> None:
        """The note passes by ``B_t``, whose conversion is not the list that is carried."""
        files = self.first_as(M_OFF=0, M_ON=2)
        files |= self.stated_by("type", self.mode(M_OFF=0, M_ON=3))
        files["c.ddd.json"] = component("C", declare("local", "Y", typename="B_t", init=3))
        assert self.told(tree, files) == [
            "c.ddd.json#component.interface[0].definition.init: warning[init-outside-limits]: init "
            "value 3 is outside the limits [0, 2] of 'Y', the range a calibration tool offers",
            f"    note: {self.FIRST}: the limits are the span of the enumerators of 'Mode_e', "
            "first defined here",
        ]

    def test_an_init_outside_stated_limits_is_read_by_the_first_list(self, tree: Path) -> None:
        """2 is ``M_ON`` in the header, whatever the copy written there calls it."""
        files = self.first_as(M_OFF=0, M_ON=2)
        files |= self.stated_by(
            "declaration", self.mode(M_OFF=0, M_IDLE=2), init=2, limits={"min": 0, "max": 1}
        )
        assert self.told(tree, files) == [
            "b.ddd.json#component.interface[0].definition.init: warning[init-outside-limits]: init "
            "value 2 (= M_ON) is outside the limits [0, 1] of 'Y', the range a calibration tool "
            "offers"
        ]

    def test_a_copy_that_agrees_is_told_of_the_list_written_there(self, tree: Path) -> None:
        """The two lists are one, whatever the first says of an enumerator beside its value, so the
        reader is kept in the file in front of them."""
        documented = self.mode()
        documented["enumerators"] = [
            {"name": "M_OFF", "value": 0, "description": "at rest"},
            {"name": "M_ON", "value": 2},
        ]
        files = {"first.ddd.json": types(scalar_type("A_t", "uint16", conversion=documented))}
        own = self.mode(M_OFF=0, M_ON=2)
        files |= self.stated_by("declaration", own, init=3)
        wide = declare("local", "Z", conversion=own, limits={"min": 0, "max": 3})
        files["c.ddd.json"] = component("C", wide)
        assert self.told(tree, files) == [
            "c.ddd.json#component.interface[0].definition.limits: warning[limits-out-of-range]: "
            "limits [0, 3] exceed the range [0, 2] that uint8 can represent with this conversion",
            "b.ddd.json#component.interface[0].definition.init: warning[init-outside-limits]: init "
            "value 3 is outside the limits [0, 2] of 'Y', the range a calibration tool offers",
            "    note: b.ddd.json#component.interface[0].definition.conversion: the limits are the "
            "span of the enumerators of 'Mode_e'",
        ]


class TestEveryListOfAnEnumAnswersForItsValues:
    """A copy that differs from the first is a list somebody wrote, and has to be corrected or to
    become the first: two enumerators of one value and a value past a c ``int`` are told of it as
    of the first. A copy that agrees with the first is that list again, and is not told twice.
    """

    WRONG: ClassVar[dict[str, int]] = {"M_OFF": 0, "M_IDLE": 0, "M_BIG": 2**31}

    @staticmethod
    def told(tree: Path, *copies: tuple[str, dict[str, int]]) -> list[tuple[str, str, str]]:
        """The file, the check and the message of every finding, over a component for each copy,
        declaring one object of that datatype."""
        files = {
            f"{index}.ddd.json": component(
                f"C{index}",
                declare("local", f"X{index}", datatype, conversion=TestOneEnumOneList.mode(**own)),
            )
            for index, (datatype, own) in enumerate(copies)
        }
        _, bag = run_analysis(tree, {"project.ddd.json": project("P", *files), **files})
        return [(d.location.path.name, d.check, d.message) for d in bag if d.location is not None]

    CONFLICT = ("enum-conflict", "enum 'Mode_e' is defined with different enumerators")
    TWICE = ("enum-duplicate-value", "enum 'Mode_e': M_OFF, M_IDLE all have the value 0")
    PAST_INT = (
        "init-invalid",
        "enumerator(s) M_BIG=2147483648 of enum 'Mode_e' do not fit into a c 'int', which every "
        "enumerator has to",
    )
    PAST_STORAGE = (
        "init-invalid",
        "enumerator(s) M_BIG=2147483648 of enum 'Mode_e' do not fit into uint8",
    )

    def test_a_copy_that_differs_is_told_of_what_is_wrong_in_it(self, tree: Path) -> None:
        """In each file that states it, as the conflict is, and each has to be corrected."""
        wide = ("uint32", self.WRONG)
        assert self.told(tree, ("uint8", {"M_OFF": 0}), wide, wide) == [
            (name, *finding)
            for name in ("1.ddd.json", "2.ddd.json")
            for finding in (self.CONFLICT, self.TWICE, self.PAST_INT)
        ]

    def test_a_value_its_own_storage_cannot_hold_is_told_of_the_storage_alone(
        self, tree: Path
    ) -> None:
        assert self.told(tree, ("uint8", {"M_OFF": 0}), ("uint8", self.WRONG)) == [
            ("1.ddd.json", *finding) for finding in (self.CONFLICT, self.TWICE, self.PAST_STORAGE)
        ]

    def test_a_copy_that_agrees_with_the_first_is_not_told_again(self, tree: Path) -> None:
        wide = ("uint32", self.WRONG)
        assert self.told(tree, wide, wide) == [
            ("0.ddd.json", *finding) for finding in (self.TWICE, self.PAST_INT)
        ]


class TestATypesNameBesideAVariablesOrAConstants:
    """A variable or a constant named like a declared type is ``name-collision``, and the finding
    names the kind of the type and the reason that holds of it: c's for a structure, whose name the
    shipped types header makes a typedef name, and for an external type, whose header declares it;
    DDD's own for a scalar type, whose name no generated file holds."""

    KINDS: ClassVar[dict[str, dict[str, Any]]] = {
        "structure": struct_type("V"),
        "external type": {"type": "external", "name": "V", "header": "drv.h"},
        "scalar type": scalar_type("V"),
    }
    REASONS: ClassVar[dict[str, str]] = {
        "structure": "the shipped types header makes that a typedef name",
        "external type": "its header declares that name",
    }
    DDDS_OWN: ClassVar[str] = (
        "no generated file holds a scalar type's name, and DDD keeps a project's types in one "
        "namespace with its variables and its constants, a rule of its own"
    )

    def collided(self, tree: Path, kind: str, *, constant: bool) -> DiagnosticBag:
        named = (
            {"c.ddd.json": {"constants": [{"name": "V", "value": 4}]}}
            if constant
            else {"a.ddd.json": component("A", declare("local", "V"))}
        )
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", *named),
                "t.ddd.json": types(self.KINDS[kind]),
                **named,
            },
        )
        return bag

    @pytest.mark.parametrize("kind", ["structure", "external type", "scalar type"])
    def test_a_variable_is_told_the_reason_of_its_kind(self, tree: Path, kind: str) -> None:
        (finding,) = self.collided(tree, kind, constant=False)
        why = (
            f"{self.REASONS[kind]}, which c keeps in the same namespace as the variable"
            if kind in self.REASONS
            else self.DDDS_OWN
        )
        assert (finding.check, finding.message) == (
            "name-collision",
            f"'V' is declared as a variable and is also the name of {_a(kind)}; {why}",
        )
        assert finding.location.pointer == "component.interface[0].definition.name"
        ((note, place),) = finding.notes
        assert note == "type declared here"
        assert place is not None
        assert place.path.name == "t.ddd.json"

    @pytest.mark.parametrize("kind", ["structure", "external type", "scalar type"])
    def test_a_constant_is_told_the_reason_of_its_kind(self, tree: Path, kind: str) -> None:
        (finding,) = self.collided(tree, kind, constant=True)
        why = (
            f"{self.REASONS[kind]}, and both become the same c identifier"
            if kind in self.REASONS
            else self.DDDS_OWN
        )
        assert (finding.check, finding.message) == (
            "name-collision",
            f"'V' is a declared constant and also the name of {_a(kind)}; {why}",
        )
        assert finding.location.path.name == "c.ddd.json"

    def test_no_finding_says_a_template_renders_a_scalar_types_name(self, tree: Path) -> None:
        """A scalar type's name is given to no template and to no backend: the generated c of a
        variable beside a scalar type, read relaxed, holds the name only as the variable's."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": types(scalar_type("Speed_t")),
                "a.ddd.json": component("A", declare("local", "Speed_t")),
            },
            severities=["name-collision=warning"],
        )
        assert "template" not in messages(bag)
        assert dictionary is not None, messages(bag)
        held = [
            line.strip()
            for file in render_files(dictionary, tree / "gen")
            if file.path.suffix in {".c", ".h"}
            for line in file.content.splitlines()
            if "Speed_t" in line
        ]
        assert held, "the variable is declared somewhere"
        assert all(line.endswith("uint8_t Speed_t;") for line in held), held


def _a(kind: str) -> str:
    """A kind of type with its article, as a finding names it."""
    return f"an {kind}" if kind[0] in "aeiou" else f"a {kind}"


class TestAnEnumNamedLikeAnEnumerator:
    """An enum's name and an enumerator's are one c namespace's: the types header makes the enum a
    typedef name beside the enumerators, so an enumerator spelling an enum's name, of that enum or
    another, is a header gcc refuses ("redeclared as different kind of symbol"). Filed as
    ``name-collision`` at the enum stating the enumerator, with a note at the enum it names."""

    @staticmethod
    def enum(name: str, *enumerators: str) -> dict[str, object]:
        return {
            "kind": "enum",
            "name": name,
            "enumerators": [
                {"name": each, "value": value} for value, each in enumerate(enumerators)
            ],
        }

    def files(self, *declarations: dict[str, Any]) -> dict[str, Any]:
        return {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", *declarations),
        }

    def test_an_enumerator_of_the_enum_s_own_name_is_a_collision(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            self.files(declare("local", "G", conversion=self.enum("Gear_t", "Gear_t", "GEAR_ONE"))),
        )
        assert checks(bag) == ["name-collision"]
        # The loader resolves a file's path, which a location renders in the posix form on every
        # system: so is the path expected here.
        where = (tree / "a.ddd.json").resolve().as_posix()
        assert messages(bag).splitlines() == [
            f"{where}#component.interface[0].definition.conversion: "
            "error[name-collision]: enumerator 'Gear_t' of enum 'Gear_t' is also the name of an "
            "enum; the types header makes that a typedef name, which c keeps in the same "
            "namespace as the enumerator",
            f"    note: {where}#component.interface[0].definition.conversion: enum declared here",
        ]

    def test_an_enumerator_named_like_another_enum_is_a_collision(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            self.files(
                declare("local", "H", conversion=self.enum("Mode_t", "MODE_OFF")),
                declare("local", "K", conversion=self.enum("Other_t", "Mode_t")),
            ),
        )
        assert checks(bag) == ["name-collision"]
        rendered = messages(bag)
        assert (
            "interface[1].definition.conversion: error[name-collision]: enumerator 'Mode_t' of"
            in (rendered)
        )
        assert "enum 'Other_t' is also the name of an enum" in rendered
        assert "interface[0].definition.conversion: enum declared here" in rendered

    def test_the_enum_of_a_type_meets_the_enumerator_of_a_declaration(self, tree: Path) -> None:
        """Every home of an enum puts it in the one types header: a scalar type's included."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": {
                    "types": [
                        scalar_type("Level_t", "uint8", conversion=self.enum("Level_e", "LOW"))
                    ]
                },
                "a.ddd.json": component(
                    "A", declare("local", "K", conversion=self.enum("Other_t", "Level_e"))
                ),
            },
        )
        assert checks(bag) == ["name-collision"]
        rendered = messages(bag)
        assert "enumerator 'Level_e' of enum 'Other_t' is also the name of an enum" in rendered
        assert "t.ddd.json#types[0].conversion: enum declared here" in rendered

    def test_two_copies_of_the_enum_are_one_finding(self, tree: Path) -> None:
        """A writer and a reader stating the one enum declare one typedef: one finding."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "G", conversion=self.enum("Gear_t", "Gear_t"))],
                b=[declare("input", "G", conversion=self.enum("Gear_t", "Gear_t"))],
            ),
        )
        assert checks(bag) == ["name-collision"]

    def test_the_findings_come_in_the_order_of_the_enums_names(self, tree: Path) -> None:
        """Filed in name order, not in the order the enums were read in."""
        _, bag = run_analysis(
            tree,
            self.files(
                declare("local", "Z", conversion=self.enum("Zeta_t", "Zeta_t")),
                declare("local", "A", conversion=self.enum("Alpha_t", "Alpha_t")),
            ),
        )
        assert [finding.message.split("'")[1] for finding in bag] == ["Alpha_t", "Zeta_t"]

    def test_distinct_names_are_clean(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            self.files(
                declare("local", "H", conversion=self.enum("Mode_t", "MODE_OFF")),
                declare("local", "K", conversion=self.enum("Other_t", "OTHER_OFF")),
            ),
        )
        assert checks(bag) == []

    @pytest.mark.parametrize(
        ("enums", "refused"),
        [
            ([("Gear_t", "Gear_t")], True),
            ([("Mode_t", "MODE_OFF"), ("Other_t", "Mode_t")], True),
            ([("Gear_t", "GEAR_ONE")], False),
        ],
        ids=["its-own", "another-s", "distinct"],
    )
    def test_the_compiler_refuses_what_the_check_refuses(
        self, tree: Path, enums: list[tuple[str, str]], refused: bool
    ) -> None:
        """The rule's premise, held by the compiler the suite builds with: the types header of a
        run relaxing the check does not compile, and one of distinct names does."""
        files = self.files(
            *(
                declare("local", f"V{index}", conversion=self.enum(name, enumerator))
                for index, (name, enumerator) in enumerate(enums)
            )
        )
        dictionary, bag = run_analysis(tree, files, severities=["name-collision=ignore"])
        assert dictionary is not None, messages(bag)
        directory = tree / "gen"
        directory.mkdir()
        for generated in render_files(dictionary, directory):
            (directory / generated.path.name).write_text(generated.content, encoding="utf-8")
        done = compiled(directory, '#include "ddd_types.h"\n')
        assert ("redeclared as different kind of symbol" in done.stderr) is refused, done.stderr
        assert (done.returncode != 0) is refused


class TestLimitsDeference:
    """Omitting limits defers to whoever states them (SPEC 3.3.1.1).

    The resolved limits are the producer's stated ones, else the first stated set in load
    order, else derived from the datatype and the conversion - and only two *stated* sets of
    limits can disagree.
    """

    def test_limits_stated_only_by_a_consumer_reach_the_dictionary(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", "uint16")],
                b=[declare("input", "X", "uint16", limits={"min": 0, "max": 10})],
            ),
        )
        assert checks(bag) == []
        assert dictionary is not None
        assert dictionary.by_name["X"].limits.as_tuple() == (0.0, 10.0)

    def test_two_consumers_stating_different_limits_disagree(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json", "c.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X", "uint16")),
                "b.ddd.json": component(
                    "B", declare("input", "X", "uint16", limits={"min": 0, "max": 10})
                ),
                "c.ddd.json": component(
                    "C", declare("input", "X", "uint16", limits={"min": 0, "max": 20})
                ),
            },
        )
        assert checks(bag) == ["definition-mismatch"]
        assert "limits: [0, 20] != [0, 10]" in messages(bag)
        # On the deviating declaration, with a note at the stated reference.
        finding = next(iter(bag))
        assert finding.location is not None
        assert finding.location.path.name == "c.ddd.json"
        note_text, note_location = finding.notes[0]
        assert note_text == "reference declaration"
        assert note_location is not None
        assert note_location.path.name == "b.ddd.json"

    def test_two_consumers_stating_the_same_limits_agree(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json", "c.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X", "uint16")),
                "b.ddd.json": component(
                    "B", declare("input", "X", "uint16", limits={"min": 0, "max": 10})
                ),
                "c.ddd.json": component(
                    "C", declare("input", "X", "uint16", limits={"min": 0, "max": 10})
                ),
            },
        )
        assert checks(bag) == []
        assert dictionary is not None
        assert dictionary.by_name["X"].limits.as_tuple() == (0.0, 10.0)

    def test_the_producers_stated_limits_win(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", "uint16", limits={"min": 0, "max": 100})],
                b=[declare("input", "X", "uint16", limits={"min": 0, "max": 10})],
            ),
        )
        assert checks(bag) == ["definition-mismatch"]
        assert "limits: [0, 10] != [0, 100]" in messages(bag)
        assert dictionary is not None
        assert dictionary.by_name["X"].limits.as_tuple() == (0.0, 100.0)

    def test_limits_omitted_everywhere_are_derived(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            two_components(
                a=[declare("output", "X", "uint16")], b=[declare("input", "X", "uint16")]
            ),
        )
        assert checks(bag) == []
        assert dictionary is not None
        assert dictionary.by_name["X"].limits.as_tuple() == (0.0, 65535.0)


class TestSeverityPolicy:
    def test_check_can_be_ignored(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(a=[declare("output", "X")], b=[declare("local", "Y")]),
            severities=["unused-output=ignore"],
        )
        assert checks(bag) == []

    def test_check_can_be_promoted(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(a=[declare("output", "X")], b=[declare("local", "Y")]),
            severities=["unused-output=error"],
        )
        assert bag.has_errors

    def test_strict_turns_warnings_into_errors(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            two_components(a=[declare("output", "X")], b=[declare("local", "Y")]),
            strict=True,
        )
        assert bag.has_errors

    def test_every_check_the_code_files_is_registered(self) -> None:
        """Every identifier handed to a bag, read out of the source rather than listed here.

        An unregistered identifier is not refused: the bag reports it at `error`
        (`diagnostics.py`), so a typo becomes a finding nobody can silence, under a name no
        page documents and no `-W` accepts. Four literals were named here before, which
        guarded those four and left the other sixty-odd sites to whichever test happened to
        assert that exact spelling.

        A plugin's checks carry a `/` and are registered by the plugin at load time, so they
        are not in `CHECKS` and are left to `tests/test_plugins.py`.
        """
        added = identifiers_added_under(Path(__file__).resolve().parents[1] / "src" / "ddd")
        assert len(added) > 40, "the walk found almost nothing, so it is weighing nothing"
        unregistered = sorted(
            f"{identifier} ({', '.join(sites)})"
            for identifier, sites in added.items()
            if "/" not in identifier and identifier not in CHECKS
        )
        assert not unregistered, (
            f"these identifiers reach a bag but are in no CHECKS entry: {unregistered}. An "
            f"unregistered check is reported at error under a name nothing documents and "
            f"-W does not accept"
        )


class TestArraysTooLarge:
    """An array of more elements than the outputs could carry is refused where it is written.

    The generated code writes one literal per element of an ``init`` a scalar fills: a scalar
    ``init`` on a billion element array is a billion initialisers to render, which is what
    ``ddd generate c`` would sit down and try to do - no output, no finding, no end. The array is
    refused at its dimensions instead, and the declaration is dropped like any other that cannot
    resolve, so nothing downstream ever sees the shape. A map states no ``dimensions`` of its own -
    its shape is the product of the two axes it is interpolated over, only known once both have
    resolved - so it is weighed then, and refused at its whole declaration instead.
    """

    def declaring(self, **definition: object) -> dict[str, object]:
        return {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "V", **definition)),
        }

    def test_an_array_of_a_billion_elements_is_refused_at_its_dimensions(self, tree: Path) -> None:
        """The ``init`` is the danger and is never broadcast: the refusal comes first."""
        dictionary, bag = run_analysis(tree, self.declaring(dimensions=[1000000000], init=0))
        assert checks(bag) == ["schema"]
        rendered = messages(bag)
        assert "a.ddd.json#component.interface[0].definition.dimensions" in rendered
        assert "'V' has 1000000000 elements; DDD carries at most 10000000" in rendered
        assert dictionary is not None
        assert dictionary.objects == ()

    def test_an_array_of_too_many_dimensions_is_refused_at_its_dimensions(self, tree: Path) -> None:
        """Six hundred dimensions of one element each multiply out to one, so the element cap
        never sees them; the walks that expand a shape descend once per dimension, and a
        scalar ``init`` over that many would end ``ddd generate c`` in a ``RecursionError``
        - a traceback where a finding is owed."""
        dictionary, bag = run_analysis(tree, self.declaring(dimensions=[1] * 600, init=0))
        assert checks(bag) == ["schema"]
        rendered = messages(bag)
        assert "a.ddd.json#component.interface[0].definition.dimensions" in rendered
        assert "'V' has 600 dimensions; DDD carries at most 64" in rendered
        assert dictionary is not None
        assert dictionary.objects == ()

    def test_an_array_at_the_dimension_limit_is_kept(self, tree: Path) -> None:
        """Sixty-four of them, still one element, and the object is built. The a2l says what
        it always says past three dimensions, and nothing here is refused."""
        dictionary, bag = run_analysis(tree, self.declaring(dimensions=[1] * 64, init=0))
        assert checks(bag) == ["a2l-unrepresentable"]
        assert dictionary is not None
        assert dictionary.by_name["V"].shape == (1,) * 64

    def test_an_array_at_the_limit_is_kept(self, tree: Path) -> None:
        dictionary, bag = run_analysis(tree, self.declaring(dimensions=[10000000]))
        # Kept, and said once for the two bytes a MATRIX_DIM holds (tests/test_a2l_sizes.py).
        assert checks(bag) == ["a2l-unrepresentable"]
        assert dictionary is not None
        assert dictionary.by_name["V"].shape == (10000000,)

    def test_an_axis_is_refused_where_its_size_is_written(self, tree: Path) -> None:
        """An axis spells its one dimension as ``size``, so that is where the finding goes."""
        _, bag = run_analysis(tree, self.declaring(kind="axis", size=20000000, init=1))
        assert checks(bag) == ["schema"]
        rendered = messages(bag)
        assert "a.ddd.json#component.interface[0].definition.size" in rendered
        assert "'V' has 20000000 elements; DDD carries at most 10000000" in rendered

    def test_a_curve_over_a_refused_axis_goes_with_it(self, tree: Path) -> None:
        """The drop is recorded like any other, so what refers to the object follows it out."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "V", kind="axis", size=20000000),
                    declare("local", "C", kind="curve", axis="V"),
                ),
            },
        )
        assert checks(bag) == ["schema"]
        assert dictionary is not None
        assert dictionary.objects == ()

    def test_a_map_over_two_axes_whose_product_is_too_large_is_refused(self, tree: Path) -> None:
        """Neither axis alone is over the cap; a map states no `dimensions` of its own for
        their product to be refused at, so the whole declaration is the finding's location."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size=5000),
                    declare("local", "Ay", "uint16", kind="axis", size=5000),
                    declare("local", "M", "uint16", kind="map", x_axis="Ax", y_axis="Ay"),
                ),
            },
        )
        assert checks(bag) == ["schema"]
        rendered = messages(bag)
        assert "a.ddd.json#component.interface[2].definition" in rendered
        assert (
            "map 'M' would hold 25000000 elements over its axes; DDD carries at most 10000000"
            in rendered
        )
        # Only the map is dropped: each axis is within the cap on its own, and neither is a
        # referrer of the map - a map is never a reference target - so both are kept.
        assert dictionary is not None
        assert "M" not in dictionary.by_name
        assert set(dictionary.by_name) == {"Ax", "Ay"}

    def test_a_map_under_the_product_cap_is_kept(self, tree: Path) -> None:
        """Three thousand by three thousand is nine million elements: under the cap, kept whole."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size=3000),
                    declare("local", "Ay", "uint16", kind="axis", size=3000),
                    declare("local", "M", "uint16", kind="map", x_axis="Ax", y_axis="Ay"),
                ),
            },
        )
        assert checks(bag) == []
        assert dictionary is not None
        assert dictionary.by_name["M"].shape == (3000, 3000)

    def test_a_curve_over_an_axis_at_the_element_cap_is_kept(self, tree: Path) -> None:
        """A curve's shape is its one axis, already weighed by `_shape_fits` on its own
        account; the map check has nothing further to say, even at the exact boundary the
        two share."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size=10000000),
                    declare("local", "C", "uint16", kind="curve", axis="Ax"),
                ),
            },
        )
        # Kept: only the axis is named, for the two bytes a MaxAxisPoints holds.
        assert checks(bag) == ["a2l-unrepresentable"]
        assert dictionary is not None
        assert dictionary.by_name["C"].shape == (10000000,)


class TestDroppedDeclarations:
    """A declaration that cannot resolve is still a declaration.

    Dropping one erases it from no census, or the ownership checks would reason about a project in
    which it had never been written: a producer of an unknown type would make every consumer a
    `missing-producer`, pointing at a file another team owns and telling them to add a producer that
    exists.
    """

    def test_a_dropped_producer_is_not_a_missing_producer(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "x", typename="Nope_t")),
                "b.ddd.json": component("B", declare("input", "x")),
            },
        )
        assert checks(bag) == ["unknown-type"], messages(bag)

    def test_a_dropped_consumer_is_not_an_unused_output(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "x", dimensions=[2])),
                "b.ddd.json": component("B", declare("input", "x", dimensions=["NOPE"])),
            },
        )
        assert checks(bag) == ["unknown-constant"], messages(bag)

    def test_an_object_whose_producer_was_dropped_is_left_out_whole(self, tree: Path) -> None:
        """The producer's declaration is the one that says what the object is; without it
        the consumers' copies describe nothing that has storage."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "x", typename="Nope_t")),
                "b.ddd.json": component("B", declare("input", "x")),
            },
            severities=["unknown-type=warning"],
        )
        assert dictionary is not None, messages(bag)
        assert dictionary.objects == ()
        assert [d.name for c in dictionary.components for d in c.declarations] == []

    def test_two_dropped_producers_are_still_two_producers(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "x", typename="Nope_t")),
                "b.ddd.json": component("B", declare("output", "x", typename="Nope_t")),
            },
        )
        assert sorted(checks(bag)) == ["multiple-producers", "unknown-type", "unknown-type"]

    def test_a_second_declaration_of_a_dropped_name_is_a_duplicate(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "X", typename="Nope_t"), declare("local", "X", "uint16")
                ),
            },
        )
        assert sorted(checks(bag)) == ["duplicate-declaration", "unknown-type"]

    @pytest.mark.parametrize("dropped_first", [True, False])
    def test_a_surviving_producer_owns_the_object_whatever_the_include_order(
        self, tree: Path, dropped_first: bool
    ) -> None:
        """Two producers, one of them dropped: the object is built from the one that
        resolved, and which file the project lists first does not decide whether the
        object exists."""
        includes = ("a.ddd.json", "b.ddd.json") if dropped_first else ("b.ddd.json", "a.ddd.json")
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", *includes),
                "a.ddd.json": component("A", declare("output", "x", typename="Nope_t")),
                "b.ddd.json": component("B", declare("output", "x", "uint16")),
            },
            severities=["unknown-type=warning", "multiple-producers=warning"],
        )
        assert dictionary is not None, messages(bag)
        assert sorted(checks(bag)) == ["multiple-producers", "unknown-type", "unused-output"]
        assert [entry.name for entry in dictionary.objects] == ["x"]
        assert dictionary.objects[0].owner == "B"

    @pytest.mark.parametrize(
        ("types", "cause"),
        [
            (
                [
                    {
                        "type": "struct",
                        "name": "Loop_t",
                        "members": [{"name": "self", "member": "value", "typename": "Loop_t"}],
                    }
                ],
                "type-cycle",
            ),
            (
                [
                    {
                        "type": "struct",
                        "name": "Loop_t",
                        "members": [{"name": "m", "member": "value", "typename": "Nope_t"}],
                    }
                ],
                "unknown-type",
            ),
            (
                [
                    {
                        "type": "struct",
                        "name": "Loop_t",
                        "members": [
                            {
                                "name": "m",
                                "member": "value",
                                "datatype": "uint8",
                                "conversion": {"kind": "identity"},
                                "dimensions": ["NOPE"],
                            }
                        ],
                    }
                ],
                "unknown-constant",
            ),
        ],
    )
    def test_silencing_what_poisoned_a_type_is_said_at_the_variable(
        self, tree: Path, types: list, cause: str
    ) -> None:
        """The cause sits at the type; a variable of the type is dropped. With the cause
        silenced nothing said the variable had gone."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "types.ddd.json", "a.ddd.json"),
                "types.ddd.json": {"types": types},
                "a.ddd.json": component("A", declare("local", "V", typename="Loop_t")),
            },
            severities=[f"{cause}=ignore"],
        )
        assert dictionary is not None and dictionary.instances == ()
        assert checks(bag) == ["incomplete-project"], messages(bag)
        rendered = messages(bag)
        assert "the declaration of 'V' by component 'A' is not in the data dictionary" in rendered
        assert f"the {cause}" in rendered
        assert "a.ddd.json#component.interface[0].definition.typename" in rendered

    def test_a_reported_poisoning_needs_no_second_finding(self, tree: Path) -> None:
        """The type-cycle already says the variable could not resolve; saying it twice is noise."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "types.ddd.json", "a.ddd.json"),
                "types.ddd.json": {
                    "types": [
                        {
                            "type": "struct",
                            "name": "Loop_t",
                            "members": [{"name": "self", "member": "value", "typename": "Loop_t"}],
                        }
                    ]
                },
                "a.ddd.json": component("A", declare("local", "V", typename="Loop_t")),
            },
        )
        assert checks(bag) == ["type-cycle"]

    def test_a_structure_nesting_a_poisoned_one_inherits_its_cause(self, tree: Path) -> None:
        """The cause travels outwards: a sound structure nesting a broken one has the same
        unresolvable leaves, so a variable of it is dropped and says what nobody reported."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "types.ddd.json", "a.ddd.json"),
                "types.ddd.json": {
                    "types": [
                        {
                            "type": "struct",
                            "name": "Inner_t",
                            "members": [{"name": "m", "member": "value", "typename": "Nope_t"}],
                        },
                        {
                            "type": "struct",
                            "name": "Outer_t",
                            "members": [{"name": "i", "member": "value", "typename": "Inner_t"}],
                        },
                    ]
                },
                "a.ddd.json": component("A", declare("local", "V", typename="Outer_t")),
            },
            severities=["unknown-type=ignore"],
        )
        assert dictionary is not None and dictionary.instances == ()
        assert checks(bag) == ["incomplete-project"]
        assert "the unknown-type" in messages(bag)

    def test_a_curve_over_a_silently_dropped_axis_is_said_to_be_missing(self, tree: Path) -> None:
        """The axis got its own incomplete-project; the curve over it vanished without one."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size="MISSING"),
                    declare("local", "Gain", "uint16", kind="curve", axis="Ax"),
                ),
            },
            severities=["unknown-constant=ignore"],
        )
        assert dictionary is not None and dictionary.objects == ()
        assert checks(bag) == ["incomplete-project", "incomplete-project"]
        rendered = messages(bag)
        assert "'Gain' is not in the data dictionary: its axis 'Ax' did not resolve" in rendered
        assert "a.ddd.json#component.interface[1].definition.axis" in rendered

    def test_a_reported_refusal_of_its_own_needs_no_second_finding(self, tree: Path) -> None:
        """An object refused for its own reference is not one that went in silence.

        Its own refusal was folded in with the targets': ``Az`` names a curve as its input,
        which is reported, and the curve was absent for a silenced reason, so the name was
        judged half explained and earned the trace as well - an error and an info at one key,
        the second saying that the cause is not reported while the first one is it.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size="MISSING"),
                    declare("local", "Cv", "uint16", kind="curve", axis="Ax"),
                    declare("local", "Az", "uint16", kind="axis", size=4, input="Cv"),
                ),
            },
            severities=["unknown-constant=ignore"],
        )
        assert sorted(checks(bag)) == ["incomplete-project", "incomplete-project", "reference-kind"]
        rendered = messages(bag)
        assert "the input of axis 'Az' must be of kind 'measurement'" in rendered
        assert "'Az' is not in the data dictionary" not in rendered

    def test_a_reported_cause_drops_the_referring_object_silently(self, tree: Path) -> None:
        """The unknown-constant already says the axis went; the curve needs no second finding."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size="MISSING"),
                    declare("local", "Gain", "uint16", kind="curve", axis="Ax"),
                ),
            },
        )
        assert checks(bag) == ["unknown-constant"]

    def test_a_consumer_of_a_silently_dropped_producer_is_said_to_be_missing(
        self, tree: Path
    ) -> None:
        """The producer says it went; the consumer is a second declaration leaving in silence."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "x", typename="Nope_t")),
                "b.ddd.json": component("B", declare("input", "x")),
            },
            severities=["unknown-type=ignore"],
        )
        assert checks(bag) == ["incomplete-project", "incomplete-project"]
        rendered = messages(bag)
        assert "the declaration of 'x' by component 'A' is not in the data dictionary" in rendered
        assert "'x' is declared by component 'B' but is not in the data dictionary" in rendered
        assert "b.ddd.json#component.interface[0].definition" in rendered
        # The consumer's own declaration is sound, so the finding names the one that is not.
        assert (
            "a.ddd.json#component.interface[0]: the declaration that produces it did not resolve"
            in rendered
        )

    def test_an_axis_over_a_silently_dropped_input_measurement_is_said_to_be_missing(
        self, tree: Path
    ) -> None:
        """An axis indexed by a measurement that went would leave a dangling name in the a2l."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "M", "uint16", typename="Nope_t"),
                    declare("local", "Ax", "uint16", kind="axis", size=4, input="M"),
                ),
            },
            severities=["unknown-type=ignore"],
        )
        assert checks(bag) == ["incomplete-project", "incomplete-project"]
        assert "'Ax' is not in the data dictionary: its input 'M' did not resolve" in messages(bag)

    @pytest.mark.parametrize("silenced_axis", ["x_axis", "y_axis"])
    def test_a_map_over_two_absent_axes_is_reported_when_either_cause_was_silenced(
        self, tree: Path, silenced_axis: str
    ) -> None:
        """Which of the two axes went for a silenced reason must not decide whether the map's
        absence is said, and the finding points at the silenced one."""
        axes = {
            "x_axis": declare("local", "Ax", "uint16", kind="axis", size="MISSING"),
            "y_axis": declare("local", "Ay", "uint16", typename="Nope_t"),
        }
        silenced = "unknown-constant" if silenced_axis == "x_axis" else "unknown-type"
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    axes["x_axis"],
                    axes["y_axis"],
                    declare("local", "M", "uint8", kind="map", x_axis="Ax", y_axis="Ay"),
                ),
            },
            severities=[f"{silenced}=ignore"],
        )
        rendered = messages(bag)
        assert "'M' is not in the data dictionary: its " + silenced_axis in rendered, rendered
        assert f"definition.{silenced_axis}" in rendered

    def test_an_axis_that_goes_in_a_later_pass_still_counts_against_the_map(
        self, tree: Path
    ) -> None:
        """A map over one axis dropped for a reported reason and one that goes only because
        its input measurement was dropped for a silenced reason: the map's absence is half
        silenced, whichever order the names are visited in, so it is reported at the axis
        that went silently."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax1", "uint16", kind="axis", size="MISSING"),
                    declare("local", "M", "uint16", typename="Nope_t"),
                    declare("local", "Zx", "uint16", kind="axis", size=4, input="M"),
                    declare("local", "Amap", "uint8", kind="map", x_axis="Ax1", y_axis="Zx"),
                ),
            },
            severities=["unknown-type=ignore"],
        )
        rendered = messages(bag)
        assert "'Amap' is not in the data dictionary: its y_axis 'Zx'" in rendered, rendered
        assert "'Zx' is not in the data dictionary: its input 'M'" in rendered


class TestDanglingReferences:
    """A reference nobody resolves takes the referring object down with it.

    A curve without its axis has no shape - it was generated as a scalar - and an axis
    naming an absent measurement would leave a dangling name in the a2l, which a calibration
    tool refuses whole. Both were kept, with an empty shape, whenever the finding was relaxed.
    """

    def test_a_curve_over_an_unknown_axis_is_dropped(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "Gain", "uint16", kind="curve", axis="NoAxis")
                ),
            },
            severities=["unknown-reference=warning"],
        )
        assert dictionary is not None
        assert checks(bag) == ["unknown-reference"]
        assert dictionary.objects == ()
        assert [d.name for c in dictionary.components for d in c.declarations] == []

    def test_an_axis_over_an_unknown_input_is_dropped(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "Ax", "uint16", kind="axis", size=4, input="NoInput")
                ),
            },
            severities=["unknown-reference=warning"],
        )
        assert dictionary is not None
        assert checks(bag) == ["unknown-reference"]
        assert dictionary.objects == ()

    def test_a_reference_of_the_wrong_kind_is_dropped(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "NotAnAxis", "uint16"),
                    declare("local", "Gain", "uint16", kind="curve", axis="NotAnAxis"),
                ),
            },
            severities=["reference-kind=warning"],
        )
        assert dictionary is not None
        assert checks(bag) == ["reference-kind"]
        assert [entry.name for entry in dictionary.objects] == ["NotAnAxis"]

    def test_silencing_the_finding_says_what_went(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "Gain", "uint16", kind="curve", axis="NoAxis")
                ),
            },
            severities=["unknown-reference=ignore"],
        )
        assert dictionary is not None and dictionary.objects == ()
        assert checks(bag) == ["incomplete-project"]
        rendered = messages(bag)
        assert "'Gain' is not in the data dictionary" in rendered
        assert "unknown-reference" in rendered
        assert "a.ddd.json#component.interface[0].definition.axis" in rendered

    def test_a_map_over_one_known_and_one_unknown_axis_is_dropped(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Nx", "uint16", kind="axis", size=4),
                    declare("local", "M", "uint8", kind="map", x_axis="Nx", y_axis="Ny"),
                ),
            },
            severities=["unknown-reference=warning"],
        )
        assert dictionary is not None
        assert checks(bag) == ["unknown-reference"]
        assert [entry.name for entry in dictionary.objects] == ["Nx"]

    def test_a_curve_over_a_dropped_referrer_goes_with_it(self, tree: Path) -> None:
        """Transitive, like a dropped declaration: an axis whose input is unknown goes, and
        the curve over that axis goes with it, silently while the root is reported."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size=4, input="NoInput"),
                    declare("local", "Gain", "uint16", kind="curve", axis="Ax"),
                ),
            },
            severities=["unknown-reference=warning"],
        )
        assert dictionary is not None and dictionary.objects == ()
        assert checks(bag) == ["unknown-reference"]

    def test_a_map_whose_own_reference_is_reported_needs_nothing_further(self, tree: Path) -> None:
        """Absent twice over: its x_axis names nothing, which is reported, and its y_axis
        went silently.

        The reported refusal names the map itself, so the map is not a variable that went
        without a word - and the trace beside it read as one, an info saying that the cause
        is not reported filed at a declaration whose cause is an error two keys away. The
        axis that did go in silence keeps its own trace, which is where the silence is.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ay", "uint16", kind="axis", size="MISSING"),
                    declare("local", "M", "uint8", kind="map", x_axis="NoAxis", y_axis="Ay"),
                ),
            },
            severities=["unknown-constant=ignore"],
        )
        rendered = messages(bag)
        assert "unknown-reference" in rendered
        assert "the declaration of 'Ay' by component 'A' is not in the data dictionary" in rendered
        assert "'M' is not in the data dictionary" not in rendered

    def test_a_silenced_dangling_reference_outweighs_a_reported_absence(self, tree: Path) -> None:
        """The same map the other way round: what nobody reported is the reference that names
        nothing, so the finding sits there and says which check was silenced."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ay", "uint16", kind="axis", size="MISSING"),
                    declare("local", "M", "uint8", kind="map", x_axis="NoAxis", y_axis="Ay"),
                ),
            },
            severities=["unknown-reference=ignore"],
        )
        rendered = messages(bag)
        assert "unknown-constant" in rendered
        assert (
            "'M' is not in the data dictionary: its x_axis 'NoAxis' does not resolve, and the "
            "unknown-reference that says why is not reported" in rendered
        )
        assert "a.ddd.json#component.interface[1].definition.x_axis" in rendered

    def test_silencing_reference_kind_names_that_check(self, tree: Path) -> None:
        """The same silencing as above, but the silenced check is ``reference-kind`` rather
        than ``unknown-reference``: the axis names something, just not an axis."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Blk", "uint16", kind="value_block", dimensions=[4]),
                    declare("local", "Gain", "uint16", kind="curve", axis="Blk"),
                ),
            },
            severities=["reference-kind=ignore"],
        )
        assert checks(bag) == ["incomplete-project"]
        rendered = messages(bag)
        assert "does not resolve, and the reference-kind that says why is not reported" in rendered
        assert "a.ddd.json#component.interface[1].definition.axis" in rendered


class TestReferenceKeyRegistry:
    """``_refuse_reference`` trusts every reference key it meets to be in ``_EXPECTED_KIND``,
    resolved or not - see the ``elif`` that indexes it unconditionally. A model with a
    reference key that map does not carry would raise ``KeyError`` there the first time a
    project actually used it, rather than in a test.
    """

    def test_every_reference_key_a_model_can_carry_is_known_to_the_analysis(self) -> None:
        from typing import get_args

        # Private: nothing public names the kinds a reference has to resolve to, and this
        # is the one place that has to stay in step with every model's own reference keys.
        from ddd.analysis import _EXPECTED_KIND
        from ddd.models import AnyDataObject

        base = {
            "name": "Target",
            "datatype": "uint8",
            "conversion": {"kind": "identity"},
            "volatile": False,
        }
        # Every field named by some variant's ``references``, plus ``dimensions`` so a
        # measurement or a value block - neither of which refers to anything - still
        # validates. Filled in for whichever variant declares it, required or not: an
        # axis's ``input`` is optional, and only a non-empty one is a reference at all.
        placeholder = {
            "dimensions": [1],
            "size": 4,
            "input": "Target",
            "axis": "Target",
            "x_axis": "Target",
            "y_axis": "Target",
        }
        keys: set[str] = set()
        for variant in get_args(get_args(AnyDataObject)[0]):
            values = {
                **base,
                **{
                    field: value
                    for field, value in placeholder.items()
                    if field in variant.model_fields
                },
            }
            values["kind"] = get_args(variant.model_fields["kind"].annotation)[0]
            keys.update(variant.model_validate(values).references)
        assert keys == {"axis", "x_axis", "y_axis", "input"}
        assert keys <= _EXPECTED_KIND.keys()


class TestConsumerOrder:
    def test_the_consumers_of_a_plain_object_are_sorted_whatever_the_include_order(
        self, tree: Path
    ) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "p.ddd.json", "z.ddd.json", "a.ddd.json"),
                "p.ddd.json": component("Prod", declare("output", "S")),
                "z.ddd.json": component("Zeta", declare("input", "S")),
                "a.ddd.json": component("Alpha", declare("input", "S")),
            },
        )
        assert dictionary is not None, messages(bag)
        assert dictionary.by_name["S"].consumers == ("Alpha", "Zeta")

    def test_the_consumers_of_a_structured_variable_are_sorted_whatever_the_include_order(
        self, tree: Path
    ) -> None:
        """The dictionary's format lists the readers of a variable of a structure sorted too,
        and ``Zeta`` is included before ``Alpha``."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "types.ddd.json", "p.ddd.json", "z.ddd.json", "a.ddd.json"
                ),
                "types.ddd.json": types(struct_type("S_t", value_member("v"))),
                "p.ddd.json": component("Prod", declare("output", "S", typename="S_t")),
                "z.ddd.json": component("Zeta", declare("input", "S", typename="S_t")),
                "a.ddd.json": component("Alpha", declare("input", "S", typename="S_t")),
            },
        )
        assert dictionary is not None, messages(bag)
        (instance,) = dictionary.instances
        assert instance.consumers == ("Alpha", "Zeta")


class TestLocalReferences:
    """A local object may not be used by another component, and a reference is a use.

    A curve of B bound to an axis A declared local compiles, links and reaches the a2l bound
    to A's private axis; nothing said so, because only declarations were compared.
    """

    def test_a_curve_over_another_components_local_axis_is_a_conflict(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("local", "Ax", "uint16", kind="axis", size=4)),
                "b.ddd.json": component(
                    "B", declare("output", "Gain", "uint16", kind="curve", axis="Ax")
                ),
            },
            severities=["local-conflict=warning"],
        )
        assert dictionary is not None
        assert sorted(checks(bag)) == ["local-conflict", "unused-output"]
        rendered = messages(bag)
        assert (
            "'Ax' is local to component 'A' but is also used as the axis of 'Gain' by component 'B'"
            in rendered
        )
        assert "b.ddd.json#component.interface[0].definition.axis" in rendered
        assert "declared local here" in rendered
        assert [entry.name for entry in dictionary.objects] == ["Ax", "Gain"]

    def test_a_curve_over_its_own_components_local_axis_is_fine(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size=4),
                    declare("local", "Gain", "uint16", kind="curve", axis="Ax"),
                ),
            },
        )
        assert checks(bag) == []

    def test_an_axis_over_another_components_local_measurement_is_a_conflict(
        self, tree: Path
    ) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("local", "M", "uint16")),
                "b.ddd.json": component(
                    "B", declare("local", "Ax", "uint16", kind="axis", size=4, input="M")
                ),
            },
        )
        assert checks(bag) == ["local-conflict"]
        assert (
            "'M' is local to component 'A' but is also used as the input of 'Ax' by component 'B'"
            in messages(bag)
        )

    def test_a_reference_to_another_components_output_is_still_fine(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Ax", "uint16", kind="axis", size=4)
                ),
                "b.ddd.json": component(
                    "B", declare("local", "Gain", "uint16", kind="curve", axis="Ax")
                ),
            },
        )
        assert checks(bag) == ["unused-output"]

    def test_a_curve_another_component_only_reads_over_a_local_axis_is_fine(
        self, tree: Path
    ) -> None:
        """Referred to by a curve another component *produces* is the conflict; a curve it reads,
        which names the axis of the component that produces it, is not, or such a curve could have
        no reader."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size=4),
                    declare("output", "Cv", "uint16", kind="curve", axis="Ax"),
                ),
                "b.ddd.json": component(
                    "B", declare("input", "Cv", "uint16", kind="curve", axis="Ax")
                ),
            },
        )
        assert checks(bag) == []

    def test_a_curve_another_component_produces_over_a_local_axis_is_the_conflict(
        self, tree: Path
    ) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("local", "Ax", "uint16", kind="axis", size=4)),
                "b.ddd.json": component(
                    "B", declare("local", "Cv", "uint16", kind="curve", axis="Ax")
                ),
            },
        )
        assert checks(bag) == ["local-conflict"]

    def test_declaring_and_referring_are_two_uses(self, tree: Path) -> None:
        # B declares A's local object as its input and binds a curve to it: the declaration
        # is one use and the reference another, each reported where it is written, as
        # unknown-reference reports every reference rather than the first.
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("local", "Ax", "uint16", kind="axis", size=4)),
                "b.ddd.json": component(
                    "B",
                    declare("input", "Ax", "uint16", kind="axis", size=4),
                    declare("local", "Gain", "uint16", kind="curve", axis="Ax"),
                ),
            },
        )
        assert checks(bag) == ["local-conflict", "local-conflict"]
        rendered = messages(bag)
        assert "b.ddd.json#component.interface[0]" in rendered
        assert "b.ddd.json#component.interface[1].definition.axis" in rendered

    def test_which_declaration_is_selected_as_producer_does_not_decide_the_finding(
        self, tree: Path
    ) -> None:
        """A's local declaration of 'Ax' and B's conflicting output declaration are themselves
        a declaration-form local-conflict, and _select_producer picks whichever of the two the
        project lists first as 'Ax's owner. C's reference has to be caught either way: the
        local declaration it is checked against comes from the census, not from that choice,
        so which file the project lists first must not decide whether the reference is
        reported.
        """
        files = {
            "a.ddd.json": component("A", declare("local", "Ax", "uint16", kind="axis", size=4)),
            "b.ddd.json": component("B", declare("output", "Ax", "uint16", kind="axis", size=4)),
            "c.ddd.json": component(
                "C", declare("local", "Gain", "uint16", kind="curve", axis="Ax")
            ),
        }
        for suffix, includes in (
            ("a_first", ("a.ddd.json", "b.ddd.json", "c.ddd.json")),
            ("b_first", ("b.ddd.json", "a.ddd.json", "c.ddd.json")),
        ):
            _, bag = run_analysis(
                tree / suffix, {"project.ddd.json": project("P", *includes), **files}
            )
            rendered = messages(bag)
            assert "c.ddd.json#component.interface[0].definition.axis" in rendered, rendered
            assert checks(bag).count("local-conflict") == 2

    @staticmethod
    def two_locals(tree: Path, includes: tuple[str, ...]) -> DiagnosticBag:
        """A and B both declare 'X' local, one declaration-form local-conflict already, and A's
        curve is over 'X'."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", *includes),
                "a.ddd.json": component(
                    "A",
                    declare("local", "X", "uint16", kind="axis", size=4),
                    declare("local", "Cv", "uint16", kind="curve", axis="X"),
                ),
                "b.ddd.json": component("B", declare("local", "X", "uint16", kind="axis", size=4)),
            },
        )
        return bag

    @pytest.mark.parametrize(
        "includes", [("a.ddd.json", "b.ddd.json"), ("b.ddd.json", "a.ddd.json")], ids=str
    )
    def test_a_reference_into_another_components_local_is_reported_whatever_the_order(
        self, tree: Path, includes: tuple[str, ...]
    ) -> None:
        """The local declarations of 'X' were asked through the first the project lists: A first,
        A's curve read as over A's own 'X' and went unsaid; B first, it was B's, and said. 'X' is
        local to B either way, and a curve A produces refers to it, so the reference is reported
        in both orders, its note at B's declaration."""
        bag = self.two_locals(tree, includes)
        assert checks(bag) == ["local-conflict", "local-conflict"], messages(bag)
        (reference,) = (
            finding for finding in bag if finding.location.pointer.endswith(".definition.axis")
        )
        assert reference.location.path.name == "a.ddd.json"
        assert reference.location.pointer == "component.interface[1].definition.axis"
        assert reference.message == (
            "'X' is local to component 'B' but is also used as the axis of 'Cv' by component 'A'"
        )
        ((note, place),) = reference.notes
        assert note == "declared local here"
        assert place is not None
        assert place.path.name == "b.ddd.json"
        assert place.pointer == "component.interface[0]"

    @pytest.mark.parametrize(
        ("includes", "named"),
        [
            (("a.ddd.json", "b.ddd.json", "c.ddd.json"), "A"),
            (("b.ddd.json", "a.ddd.json", "c.ddd.json"), "B"),
        ],
        ids=["a_first", "b_first"],
    )
    def test_a_reference_names_the_first_local_another_component_declares(
        self, tree: Path, includes: tuple[str, ...], named: str
    ) -> None:
        """C's curve is over 'X', which A and B both declare local: reported in either order, as
        the declaration-form finding is, and named after the first of them in load order."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", *includes),
                "a.ddd.json": component("A", declare("local", "X", "uint16", kind="axis", size=4)),
                "b.ddd.json": component("B", declare("local", "X", "uint16", kind="axis", size=4)),
                "c.ddd.json": component(
                    "C", declare("local", "Cv", "uint16", kind="curve", axis="X")
                ),
            },
        )
        (reference,) = (
            finding for finding in bag if finding.location.pointer.endswith(".definition.axis")
        )
        assert reference.message.startswith(f"'X' is local to component '{named}' but")
        ((_, place),) = reference.notes
        assert place is not None
        assert place.path.name == f"{named.lower()}.ddd.json"

    def test_a_map_key_naming_a_local_axis_conflicts_the_other_key_may_not(
        self, tree: Path
    ) -> None:
        """Each reference key of a map is judged on its own: 'Ax' is local to A and 'Ay' is
        A's output, so B's map binds one key legitimately and the other into a private object.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size=4),
                    declare("output", "Ay", "uint16", kind="axis", size=4),
                ),
                "b.ddd.json": component(
                    "B",
                    declare("local", "M", kind="map", x_axis="Ax", y_axis="Ay", datatype="uint16"),
                ),
            },
        )
        # 'unused-output' is the honest second finding: 'Ay' is read only through the map's
        # y_axis key, and that is not a consumer declaration - the check nobody reads the
        # object itself, only refers to it.
        assert sorted(checks(bag)) == ["local-conflict", "unused-output"]
        rendered = messages(bag)
        assert "b.ddd.json#component.interface[0].definition.x_axis" in rendered
        assert "definition.y_axis" not in rendered


class TestStringInit:
    """A string init is the text of a string object, printable, with room for the terminator."""

    def string_object(self, **extra: object) -> dict[str, object]:
        return declare(
            "local",
            "Label",
            "uint8",
            kind="value_block",
            conversion={"kind": "string"},
            dimensions=[8],
            **extra,
        )

    def one(self, tree: Path, declaration: dict[str, object]) -> tuple[object, list[str], str]:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declaration),
            },
        )
        return dictionary, checks(bag), messages(bag)

    def test_a_string_init_that_fits_is_no_finding(self, tree: Path) -> None:
        dictionary, found, _ = self.one(tree, self.string_object(init="V1.2.3"))
        assert found == []
        assert dictionary is not None
        assert dictionary.by_name["Label"].init == "V1.2.3"

    def test_the_empty_string_is_an_initialiser(self, tree: Path) -> None:
        _, found, _ = self.one(tree, self.string_object(init=""))
        assert found == []

    def test_a_string_init_leaves_room_for_the_terminator(self, tree: Path) -> None:
        _, found, text = self.one(tree, self.string_object(init="12345678"))
        assert found == ["init-invalid"]
        assert "8 characters long, but the string holds 8 bytes" in text
        assert "at most 7 fit" in text

    def test_a_string_init_is_printable_ascii(self, tree: Path) -> None:
        _, found, text = self.one(tree, self.string_object(init="V1\t2é"))
        assert found == ["init-invalid"]
        assert "U+0009, U+00E9" in text

    def test_the_space_and_the_tilde_are_the_ends_of_the_printable_range(self, tree: Path) -> None:
        dictionary, found, _ = self.one(tree, self.string_object(init=" ~"))
        assert found == []
        assert dictionary is not None
        assert dictionary.by_name["Label"].init == " ~"

    @pytest.mark.parametrize(("character", "spelled"), [("\x1f", "U+001F"), ("\x7f", "U+007F")])
    def test_the_characters_beside_the_printable_range_are_refused(
        self, tree: Path, character: str, spelled: str
    ) -> None:
        _, found, text = self.one(tree, self.string_object(init=f"a{character}"))
        assert found == ["init-invalid"]
        assert f"the init of 'Label' contains {spelled}, which is not printable ASCII" in text

    def test_a_string_init_on_a_number_is_refused(self, tree: Path) -> None:
        _, found, text = self.one(
            tree,
            declare("local", "Speed", "uint16", unit="Hz", conversion={"factor": 0.25}, init="12"),
        )
        assert found == ["init-invalid"]
        assert "initialised with text, but its conversion is linear(factor=0.25, offset=0)" in text

    def test_a_text_init_on_a_number_is_refused_whatever_the_shape_turns_out_to_be(
        self, tree: Path
    ) -> None:
        """The rule is about the conversion, so it is answered where the conversion is read.

        Asked only of a declaration that resolved, it was silenced along with the constant
        nobody declares: the shape decided whether the tool said anything about an init that
        is wrong however many elements there are.
        """
        _, found, text = self.one(
            tree, declare("local", "Trend", "uint8", dimensions=["NOPE"], init="text")
        )
        assert found == ["unknown-constant", "init-invalid"], text
        assert "'Trend' is initialised with text, but its conversion is identity" in text

    def test_silencing_the_unknown_constant_does_not_silence_the_text_init(
        self, tree: Path
    ) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "Trend", "uint8", dimensions=["NOPE"], init="text")
                ),
            },
            severities=["unknown-constant=ignore"],
        )
        assert dictionary is not None and dictionary.objects == ()
        assert sorted(checks(bag)) == ["incomplete-project", "init-invalid"], messages(bag)

    def test_bytes_and_text_disagree(self, tree: Path) -> None:
        """A byte array in one component and a string in another is a mismatch, as written."""
        _, bag = run_analysis(
            tree,
            two_components(
                a=[
                    declare(
                        "output",
                        "Label",
                        "uint8",
                        kind="value_block",
                        dimensions=[8],
                        conversion={"kind": "string"},
                    )
                ],
                b=[
                    declare(
                        "input",
                        "Label",
                        "uint8",
                        kind="value_block",
                        dimensions=[8],
                        conversion={"kind": "identity"},
                    )
                ],
            ),
        )
        assert checks(bag) == ["definition-mismatch"]
        assert "conversion: identity != string" in messages(bag)


STRING_TYPE: dict[str, object] = {
    "type": "scalar",
    "name": "Label_t",
    "datatype": "uint8",
    "conversion": {"kind": "string"},
}


class TestStringTypes:
    """A scalar type fixes that bytes are text; what names it states how many."""

    def typed(
        self,
        tree: Path,
        *declarations: dict[str, object],
        types: list[dict[str, object]] | None = None,
    ) -> tuple[object, list[str], str]:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": {"types": [STRING_TYPE, *(types or [])]},
                "a.ddd.json": component("A", *declarations),
            },
        )
        return dictionary, checks(bag), messages(bag)

    def test_a_declaration_naming_a_string_type_states_its_length(self, tree: Path) -> None:
        dictionary, found, _ = self.typed(
            tree,
            declare(
                "local",
                "Label",
                typename="Label_t",
                kind="value_block",
                dimensions=[16],
                init="V1.2",
            ),
        )
        assert found == []
        assert dictionary is not None
        entry = dictionary.by_name["Label"]
        assert entry.conversion.describe() == "string"
        assert entry.datatype.value == "uint8"
        assert entry.shape == (16,)
        assert entry.limits.as_tuple() == (0, 255)
        assert entry.init == "V1.2"

    @pytest.mark.parametrize(
        ("definition", "expected"),
        [
            ({"kind": "parameter"}, "one dimensional array of bytes"),
            ({"kind": "measurement"}, "exactly one dimension"),
            ({"kind": "value_block", "dimensions": [2, 8]}, "exactly one dimension"),
            (
                {"kind": "value_block", "dimensions": [8], "a2l": {"format": "%8.3"}},
                "has no display format",
            ),
        ],
    )
    def test_a_declaration_naming_a_string_type_is_held_to_the_string_rules(
        self, tree: Path, definition: dict[str, object], expected: str
    ) -> None:
        dictionary, found, text = self.typed(
            tree, declare("local", "Label", typename="Label_t", **definition)
        )
        assert found == ["schema"]
        assert expected in text
        assert "declared here" in text
        assert dictionary is not None
        assert "Label" not in dictionary.by_name

    def structure(self, member: dict[str, object]) -> dict[str, object]:
        return {"type": "struct", "name": "Info_t", "members": [member]}

    def test_a_member_naming_a_string_type_states_its_length(self, tree: Path) -> None:
        dictionary, found, _ = self.typed(
            tree,
            declare("local", "Info", typename="Info_t", kind="parameter"),
            types=[
                self.structure(
                    {"name": "label", "member": "value", "typename": "Label_t", "dimensions": [16]}
                )
            ],
        )
        assert found == []
        assert dictionary is not None
        leaf = dictionary.comparable["Info.label"]
        assert leaf.conversion.describe() == "string"
        assert leaf.shape == (16,)

    @pytest.mark.parametrize(
        ("member", "expected"),
        [
            ({"name": "label", "member": "value", "typename": "Label_t"}, "exactly one dimension"),
            (
                {
                    "name": "label",
                    "member": "value",
                    "typename": "Label_t",
                    "dimensions": [16],
                    "a2l": {"format": "%8.3"},
                },
                "has no display format",
            ),
        ],
    )
    def test_a_member_naming_a_string_type_without_a_length_poisons_the_structure(
        self, tree: Path, member: dict[str, object], expected: str
    ) -> None:
        dictionary, found, text = self.typed(
            tree,
            declare("local", "Info", typename="Info_t", kind="parameter"),
            types=[self.structure(member)],
        )
        assert found == ["schema"]
        assert expected in text
        assert "declared here" in text
        assert dictionary is not None
        assert "Info.label" not in dictionary.comparable
        assert not dictionary.instances

    def test_a_string_member_of_a_measurement_instance_and_of_an_array_of_structures(
        self, tree: Path
    ) -> None:
        """Every element of an array of structures contributes its own string leaf, and a
        leaf takes the storage class of the instance: these are measurement leaves."""
        dictionary, found, _ = self.typed(
            tree,
            declare("local", "Info", typename="Info_t", kind="measurement", dimensions=[2]),
            types=[
                self.structure(
                    {"name": "label", "member": "value", "typename": "Label_t", "dimensions": [16]}
                )
            ],
        )
        assert found == []
        assert dictionary is not None
        for path in ("Info[0].label", "Info[1].label"):
            leaf = dictionary.comparable[path]
            assert leaf.kind.value == "measurement"
            assert leaf.conversion.describe() == "string"
            assert leaf.shape == (16,)
            assert leaf.limits.as_tuple() == (0, 255)


def sections_file(*entries: dict[str, Any]) -> dict[str, Any]:
    return {"sections": list(entries)}


def rasters_file(*entries: dict[str, Any]) -> dict[str, Any]:
    return {"rasters": list(entries)}


# One project per check, and where the finding it produces is anchored. The key of each entry
# names the case, because two of them are one check added from two different places.
DRAWN_AT: dict[str, tuple[str, dict[str, Any], str]] = {
    "unused-output": (
        "unused-output",
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("output", "X")),
        },
        "a.ddd.json#component.interface[0]",
    ),
    "missing-producer": (
        "missing-producer",
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("input", "X")),
        },
        "a.ddd.json#component.interface[0]",
    ),
    "multiple-producers": (
        "multiple-producers",
        {
            "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json", "c.ddd.json"),
            "a.ddd.json": component("A", declare("output", "X")),
            "b.ddd.json": component("B", declare("output", "X")),
            "c.ddd.json": component("C", declare("input", "X")),
        },
        "b.ddd.json#component.interface[0]",
    ),
    "empty-component": (
        "empty-component",
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A"),
        },
        "a.ddd.json#component",
    ),
    # At the list that is empty, which is the key making the file one of its kind, rather than at
    # the whole file, which an editor would underline from its first line to its last.
    "empty-vocabulary": (
        "empty-vocabulary",
        {
            "project.ddd.json": project("P", "u.ddd.json", "a.ddd.json"),
            "u.ddd.json": {"units": []},
            "a.ddd.json": component("A", declare("local", "X")),
        },
        "u.ddd.json#units",
    ),
    "duplicate-declaration": (
        "duplicate-declaration",
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "X"), declare("local", "X")),
        },
        "a.ddd.json#component.interface[1]",
    ),
    "local-conflict": (
        "local-conflict",
        {
            "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
            "a.ddd.json": component("A", declare("local", "X")),
            "b.ddd.json": component("B", declare("local", "X")),
        },
        "b.ddd.json#component.interface[0]",
    ),
    "name-similar": (
        "name-similar",
        {
            "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
            "a.ddd.json": component("A", declare("local", "FilterGain")),
            "b.ddd.json": component("B", declare("local", "Filtergain")),
        },
        "b.ddd.json#component.interface[0].definition.name",
    ),
    "name-collision": (
        "name-collision",
        {
            "project.ddd.json": project("P", "c.ddd.json", "a.ddd.json"),
            "c.ddd.json": {"constants": [{"name": "LIMIT", "value": 4}]},
            "a.ddd.json": component("A", declare("local", "LIMIT")),
        },
        "a.ddd.json#component.interface[0].definition.name",
    ),
    "storage-mismatch": (
        "storage-mismatch",
        {
            "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
            "a.ddd.json": component("A", declare("output", "X", a2l={"format": "%8.2"})),
            "b.ddd.json": component("B", declare("input", "X", a2l={"format": "%8.3"})),
        },
        "b.ddd.json#component.interface[0].definition",
    ),
    # At the key the reader wrote, which is what it would edit; storage-mismatch's place is the
    # definition, which holds the two answers' disagreement rather than one key.
    "presentation-ignored": (
        "presentation-ignored",
        {
            "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
            "a.ddd.json": component("A", declare("output", "X")),
            "b.ddd.json": component("B", declare("input", "X", a2l={"display_identifier": "Xd"})),
        },
        "b.ddd.json#component.interface[0].definition.a2l.display_identifier",
    ),
    "condition-mismatch": (
        "condition-mismatch",
        {
            "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
            "a.ddd.json": component("A", declare("output", "X", condition="FEATURE_A")),
            "b.ddd.json": component("B", declare("input", "X", condition="FEATURE_B")),
        },
        "b.ddd.json#component.interface[0].condition",
    ),
    "consumer-storage": (
        "consumer-storage",
        {
            "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
            "a.ddd.json": component("A", declare("output", "X")),
            "b.ddd.json": component("B", declare("input", "X", init=3)),
        },
        "b.ddd.json#component.interface[0].definition.init",
    ),
    "consumer-identity": (
        "consumer-identity",
        {
            "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
            "a.ddd.json": component("A", declare("output", "X")),
            "b.ddd.json": component("B", declare("input", "X", id="k7m2q9xr4t8w")),
        },
        "b.ddd.json#component.interface[0].definition.id",
    ),
    "consumer-raster": (
        "consumer-raster",
        {
            "project.ddd.json": project("P", "r.ddd.json", "a.ddd.json", "b.ddd.json"),
            "r.ddd.json": rasters_file({"raster": "R10", "event": 1}),
            "a.ddd.json": component("A", declare("output", "X")),
            "b.ddd.json": component("B", declare("input", "X", raster="R10")),
        },
        "b.ddd.json#component.interface[0].definition.raster",
    ),
    "unknown-reference": (
        "unknown-reference",
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "C", kind="curve", axis="Nope")),
        },
        "a.ddd.json#component.interface[0].definition.axis",
    ),
    "enum-duplicate-value": (
        "enum-duplicate-value",
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component(
                "A",
                declare(
                    "local",
                    "X",
                    conversion={"kind": "enum", "name": "E_t", "enumerators": {"A": 1, "B": 1}},
                ),
            ),
        },
        "a.ddd.json#component.interface[0].definition.conversion",
    ),
    "type-kind": (
        "type-kind",
        {
            "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
            "t.ddd.json": types(struct_type("S_t", value_member("raw"))),
            "a.ddd.json": component(
                "A", declare("local", "X", typename="S_t", kind="curve", axis="Ax")
            ),
        },
        "a.ddd.json#component.interface[0].definition",
    ),
    "limits-out-of-range": (
        "limits-out-of-range",
        {
            "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
            "t.ddd.json": types(scalar_type("S_t", "uint8", limits={"min": 0, "max": 300})),
            "a.ddd.json": component("A", declare("local", "X", typename="S_t")),
        },
        "t.ddd.json#types[0].limits",
    ),
    "section-access": (
        "section-access",
        {
            "project.ddd.json": project("P", "s.ddd.json", "a.ddd.json"),
            "s.ddd.json": sections_file({"section": ".ro", "access": "read-only", "alignment": 4}),
            "a.ddd.json": component("A", declare("local", "X", section=".ro")),
        },
        "a.ddd.json#component.interface[0].definition.section",
    ),
    "section-alignment": (
        "section-alignment",
        {
            "project.ddd.json": project("P", "s.ddd.json", "a.ddd.json"),
            "s.ddd.json": sections_file(
                {"section": ".small", "access": "read-write", "alignment": 2}
            ),
            "a.ddd.json": component("A", declare("local", "X", "uint64", section=".small")),
        },
        "a.ddd.json#component.interface[0].definition.section",
    ),
    "raster-kind": (
        "raster-kind",
        {
            "project.ddd.json": project("P", "r.ddd.json", "a.ddd.json"),
            "r.ddd.json": rasters_file({"raster": "R10", "event": 1}),
            "a.ddd.json": component("A", declare("local", "X", kind="parameter", raster="R10")),
        },
        "a.ddd.json#component.interface[0].definition.raster",
    ),
    "unknown-raster on a declaration": (
        "unknown-raster",
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "X", raster="Nope")),
        },
        "a.ddd.json#component.interface[0].definition.raster",
    ),
    "unknown-raster on a component": (
        "unknown-raster",
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "X"), raster="Nope"),
        },
        "a.ddd.json#component.raster",
    ),
    "duplicate-event": (
        "duplicate-event",
        {
            "project.ddd.json": project("P", "r.ddd.json", "a.ddd.json"),
            "r.ddd.json": rasters_file(
                {"raster": "R10", "event": 1}, {"raster": "R20", "event": 1}
            ),
            "a.ddd.json": component("A", declare("local", "X")),
        },
        "r.ddd.json#rasters[1]",
    ),
}


class TestWhereEachFindingIsDrawn:
    """The half of a finding an editor uses, and the half this suite pinned least.

    A check identifier and a message phrase are pinned all over the suite; the location
    mostly was not, and the location is what an editor underlines. A pointer at the whole
    file where the mistake is one key, or at the wrong one of two declarations, is a finding
    a reader cannot act on - and neither shape fails a test that reads the identifier and the
    words. The cases below are the checks whose anchor nothing else pinned.
    """

    @pytest.mark.parametrize(("check", "files", "anchor"), DRAWN_AT.values(), ids=list(DRAWN_AT))
    def test_the_finding_is_anchored_where_the_mistake_is(
        self, tree: Path, check: str, files: dict[str, Any], anchor: str
    ) -> None:
        _, bag = run_analysis(tree, files)
        drawn = [
            f"{diagnostic.location.path.name}#{diagnostic.location.pointer}"
            for diagnostic in bag
            if diagnostic.check == check and diagnostic.location
        ]
        assert drawn == [anchor], f"{check} was drawn at {drawn}"


class TestEachSuggestionIsMadeOncePerSpelling:
    """A project-wide mistake names one spelling at every use, and a use that swept the whole
    vocabulary of its own - sorted again, and compared again - would take ten seconds to say so
    for 5,000 uses of one missing typename among 3,000 types. The answer for a spelling does not
    change within a run: it is asked once, and the vocabulary is sorted once. Counted in calls,
    never in seconds."""

    USES = 30

    @staticmethod
    def seen(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
        """Each ask of difflib's did-you-mean and of the units' - the spelling, and which
        vocabulary object it was asked of."""
        asked: list[tuple[str, Any]] = []
        did_you_mean = analysis._did_you_mean
        close_units = analysis.close_units

        def recording_did_you_mean(name: str, candidates: Any, **keywords: Any) -> str:
            asked.append((name, candidates))
            return did_you_mean(name, candidates, **keywords)

        def recording_close_units(unit: str, vocabulary: Any) -> tuple[str, ...]:
            asked.append((unit, vocabulary))
            return close_units(unit, vocabulary)

        monkeypatch.setattr(analysis, "_did_you_mean", recording_did_you_mean)
        monkeypatch.setattr(analysis, "close_units", recording_close_units)
        return asked

    @staticmethod
    def use(kind: str, spelling: str) -> dict[str, Any]:
        """The keys of a declaration that write the spelling where ``kind`` is looked up."""
        return {
            "type": {"typename": spelling},
            "unit": {"unit": spelling},
            "constant": {"dimensions": [spelling, 2]},
            "section": {"section": spelling},
            "raster": {"raster": spelling},
        }[kind]

    def project_of(self, kind: str, spellings: list[str]) -> dict[str, Any]:
        """Every spelling written ``USES`` times, each use a declaration of its own."""
        files: dict[str, Any] = {"project.ddd.json": project("P", "a.ddd.json")}
        if kind == "type":
            files["project.ddd.json"] = project("P", "types.ddd.json", "a.ddd.json")
            files["types.ddd.json"] = types(scalar_type("Speed_t", "uint16"))
        elif kind == "unit":
            files["project.ddd.json"] = project("P", "units.ddd.json", "a.ddd.json")
            files["units.ddd.json"] = {"units": ["Nm", "rpm", "rps"]}
        elif kind == "constant":
            files["project.ddd.json"] = project("P", "constants.ddd.json", "a.ddd.json")
            files["constants.ddd.json"] = {"constants": [{"name": "PRESSURE_CELLS", "value": 8}]}
        elif kind == "section":
            files["project.ddd.json"] = project("P", "sections.ddd.json", "a.ddd.json")
            files["sections.ddd.json"] = sections_file(
                {"section": ".fast_ram", "access": "read-write", "alignment": 4}
            )
        else:
            files["project.ddd.json"] = project("P", "r.ddd.json", "a.ddd.json")
            files["r.ddd.json"] = rasters_file({"raster": "10ms", "event": 1})
        declarations = [
            declare("local", f"X{number}_{index}", **self.use(kind, spelling))
            for number, spelling in enumerate(spellings)
            for index in range(self.USES)
        ]
        files["a.ddd.json"] = component("A", *declarations)
        return files

    SPELLINGS: ClassVar = {
        "type": ("Sped_t", "Speeed_t"),
        "unit": ("rpms", "nm"),
        "constant": ("PRESURE_CELLS", "PRESSURE_CELS"),
        "section": (".fast_rams", ".fastram"),
        "raster": ("10m", "10mss"),
    }
    CHECK: ClassVar = {
        "type": "unknown-type",
        "unit": "unknown-unit",
        "constant": "unknown-constant",
        "section": "unknown-section",
        "raster": "unknown-raster",
    }

    @pytest.mark.parametrize("kind", list(SPELLINGS))
    def test_a_spelling_written_at_every_use_is_looked_up_once(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, kind: str
    ) -> None:
        asked = self.seen(monkeypatch)
        first, _ = self.SPELLINGS[kind]
        _, bag = run_analysis(tree, self.project_of(kind, [first]))
        assert checks(bag) == [self.CHECK[kind]] * self.USES
        assert [name for name, _ in asked].count(first.lower() if kind == "type" else first) == 1

    @pytest.mark.parametrize("kind", list(SPELLINGS))
    def test_the_vocabulary_is_sorted_once_whatever_the_spellings(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, kind: str
    ) -> None:
        asked = self.seen(monkeypatch)
        _, bag = run_analysis(tree, self.project_of(kind, list(self.SPELLINGS[kind])))
        assert checks(bag) == [self.CHECK[kind]] * (2 * self.USES)
        assert len(asked) == 2
        assert asked[0][1] is asked[1][1]

    def test_a_memoised_answer_is_the_answer_every_use_is_given(self, tree: Path) -> None:
        _, bag = run_analysis(tree, self.project_of("type", ["Sped_t"]))
        assert all(diagnostic.message.endswith(" - did you mean 'Speed_t'?") for diagnostic in bag)

    def test_the_nearest_types_are_three_at_most(self, tree: Path) -> None:
        """Four types are close to the one misspelt, and a reader is given three."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "types.ddd.json", "a.ddd.json"),
                "types.ddd.json": types(
                    *(
                        scalar_type(name, "uint16")
                        for name in ("Speed_t", "Speed_u", "Speed_v", "Speed_w")
                    )
                ),
                "a.ddd.json": component("A", declare("local", "X", typename="Sped_t")),
            },
        )
        where = (tree / "a.ddd.json").resolve().as_posix()
        assert messages(bag) == (
            f"{where}#component.interface[0].definition.typename: "
            "error[unknown-type]: 'X' is declared as 'Sped_t', which is neither a base datatype "
            "nor a type any file of this project declares - did you mean 'Speed_t' or 'Speed_w' "
            "or 'Speed_v'?"
        )

    def test_a_vocabulary_nobody_is_asked_about_is_not_sorted(self) -> None:
        sorted_how_often = 0

        def vocabulary() -> list[str]:
            nonlocal sorted_how_often
            sorted_how_often += 1
            return ["Nm"]

        suggest = analysis._Suggestions(vocabulary, lambda named, spellings: f"{named}{spellings}")
        assert sorted_how_often == 0
        assert suggest("a") == "a['Nm']"
        assert suggest("b") == "b['Nm']"
        assert sorted_how_often == 1

    def test_an_answer_of_nothing_is_an_answer_too(self) -> None:
        """Nothing close is said as the empty string, which is no reason to ask again."""
        asked: list[str] = []

        def nothing(named: str, spellings: Any) -> str:
            asked.append(named)
            return ""

        suggest = analysis._Suggestions(lambda: ["Nm"], nothing)
        assert [suggest("far"), suggest("far"), suggest("far")] == ["", "", ""]
        assert asked == ["far"]
