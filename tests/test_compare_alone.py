"""Tests for comparing a description that was read without the rest of its project.

A supplier hands over one component file, or a project listing it and the files it shares, and a
run given ``--standalone`` holds back what only the whole project could answer. Two things follow
for a comparison, and each has a class here: what the run was not shown is said to be unknown and
never taken for unchanged, and what the component was never the one to say is no difference.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, ClassVar, Final

import pytest

from conftest import (
    component,
    declare,
    messages,
    project,
    scalar_type,
    struct_type,
    value_member,
    write_tree,
)
from ddd.analysis import analyze
from ddd.cli import EXIT_FINDINGS, EXIT_OK, main
from ddd.compare import compare, renames
from ddd.deliveries import read_baseline, read_dictionary
from ddd.diagnostics import DiagnosticBag, SeverityPolicy
from ddd.ir import DataDictionary
from ddd.loading import Workspace, load_workspace
from ddd.models import ObjectKind
from ddd.unshown import LeftOut, Unshown, unshown

ONE: Final = "aaaaaaaaaaaa"
OTHER: Final = "bbbbbbbbbbbb"
"""Two identities, told apart at a glance."""

type Said = tuple[str, str, str]
"""A finding as its check, its severity and its message."""

N_TEMPS: Final = "the constant 'N_TEMPS'"


def way_out(sides: str = "each side", *, fault: bool = False) -> str:
    """How a finding says that a variable is compared after all: the files that ``sides`` lack,
    once the ``fault`` of the other side is mended where it has one."""
    first = "mend that fault and give" if fault else "give"
    return (
        f"to compare it, {first} 'ddd check --standalone --baseline' a project file for {sides} "
        "that lists the component and the files it needs"
    )


def not_counted(silent: str, sides: str | None = None) -> str:
    """What is said of a table that stores its number of points otherwise on the other side, where
    no file given for the ``silent`` side says where it does."""
    return (
        f"no file given for the {silent} says where it stores its number of points, and DDD takes "
        "it to store none; if that is wrong, give 'ddd check --standalone --baseline' a project "
        f"file for {sides or f'the {silent}'} that lists the component and states 'point_counts'"
    )


NOT_KNOWN: Final = (
    "the baseline was read without the rest of its project, so who read it is not known"
)


def report(capsys: pytest.CaptureFixture[str], *arguments: object) -> tuple[int, list[Any]]:
    """The exit code of a command and its findings, but for the two that no comparison files."""
    quiet = [one for check in ("missing-id", "unused-output") for one in ("-W", f"{check}=ignore")]
    capsys.readouterr()
    code = main([*map(str, arguments), "--format", "json", *quiet])
    return code, json.loads(capsys.readouterr().out)["diagnostics"]


def said(findings: list[Any]) -> list[Said]:
    return [(found["check"], found["severity"], found["message"]) for found in findings]


def gate(
    capsys: pytest.CaptureFixture[str], old: Path, new: Path, *arguments: str
) -> tuple[int, list[Any]]:
    """What a supplier runs before a delivery: ``ddd check --standalone --baseline``."""
    return report(capsys, "check", new, "--standalone", "--baseline", old, *arguments)


def pump(*declarations: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return component("Pump", *declarations, **extra)


def version(tree: Path, name: str, document: dict[str, Any], **shared: Any) -> Path:
    """Version ``name`` of the component's file, in a directory of its own, with the files it
    shares beside it: ``shared`` holds what each lists, by the key of its kind. Where there is one,
    a project listing them all is written too (:func:`small`)."""
    files = {f"{kind}.ddd.json": {kind: entries} for kind, entries in shared.items()}
    written = {"Pump.ddd.json": document, **files}
    write_tree(tree / name, {**written, "small.ddd.json": project("Pump", *written)})
    return tree / name / "Pump.ddd.json"


def small(file: Path) -> Path:
    """The project that lists a version of the component and the files it shares."""
    return file.with_name("small.ddd.json")


def uncompared(name: str, needs: str, side: str = "either side") -> Said:
    """What is said of a variable that a side was not given all it needs of."""
    message = f"'{name}' cannot be compared: no file given for {side} declares {needs}"
    return "uncompared-object", "error", message


def temps(scope: str = "output", name: str = "Temps", **definition: Any) -> dict[str, Any]:
    """The variable most cases are about: an array whose size is a constant the component shares."""
    return declare(scope, name, "uint16", **{"dimensions": ["N_TEMPS"], **definition})


SPEED: Final = declare("output", "Speed")


class TestAVariableThatNeedsWhatNoFileGivenDeclares:
    """A component read alone names constants, types and axes that other files declare. Without
    them a variable has no size or no datatype, so it is in no dictionary, and the two versions of
    it cannot be compared. That is said, once for each such variable and as an error, whether the
    two declarations differ or read the same: what they name may have changed as well."""

    NEEDS: ClassVar[list[Any]] = [
        pytest.param([temps()], {}, N_TEMPS, id="the size of an array"),
        pytest.param(
            [declare("output", "Temps", kind="value_block", dimensions=["N_TEMPS", 2])],
            {},
            N_TEMPS,
            id="one size of a value block",
        ),
        pytest.param(
            [declare("output", "Temps", kind="axis", size="N_TEMPS")],
            {},
            N_TEMPS,
            id="the size of an axis",
        ),
        pytest.param(
            [declare("output", "Temps", typename="Temp_t")], {}, "the type 'Temp_t'", id="a type"
        ),
        pytest.param(
            [declare("output", "Temps", typename="Temp_t", dimensions=["N_TEMPS"])],
            {},
            f"{N_TEMPS}, the type 'Temp_t'",
            id="a size and a type",
        ),
        pytest.param(
            [declare("output", "Temps", typename="Temp_t", dimensions=["N_TEMPS"])],
            {"types": [scalar_type("Temp_t")]},
            N_TEMPS,
            id="a size beside a type that is given",
        ),
        pytest.param(
            [declare("output", "Temps", typename="Temp_t")],
            {"types": [struct_type("Temp_t", value_member("raw", typename="Raw_t"))]},
            "the type 'Raw_t'",
            id="a type that its own type names",
        ),
        pytest.param(
            [declare("output", "Temps", typename="Temp_t")],
            {
                "types": [
                    struct_type("Temp_t", value_member("in", typename="In_t"), value_member("x")),
                    struct_type("In_t", value_member("raw", dimensions=["N_TEMPS", 2])),
                ]
            },
            N_TEMPS,
            id="a size of a member, in a type nested in its own",
        ),
        pytest.param(
            [declare("output", "Temps", kind="curve", axis="Load_ax")],
            {},
            "the axis 'Load_ax'",
            id="the axis of a curve",
        ),
        pytest.param(
            [declare("output", "Temps", kind="map", x_axis="Load_ax", y_axis="Speed_ax")],
            {},
            "the axis 'Load_ax', the axis 'Speed_ax'",
            id="both axes of a map",
        ),
        pytest.param(
            [declare("output", "Temps", kind="axis", size=4, input="Load")],
            {},
            "the measurement 'Load'",
            id="the measurement an axis is indexed by",
        ),
        pytest.param(
            [
                declare("output", "Temps", kind="curve", axis="Load_ax"),
                declare("output", "Load_ax", kind="axis", size=4, input="Load"),
                declare("input", "Load", typename="Load_t"),
            ],
            {},
            "the type 'Load_t'",
            id="what the measurement its axis is indexed by needs",
        ),
        pytest.param(
            [
                declare("output", "Temps", kind="map", x_axis="Load_ax", y_axis="Speed_ax"),
                declare("output", "Load_ax", kind="axis", size="N_TEMPS"),
                declare("output", "Speed_ax", kind="axis", size="N_TEMPS"),
            ],
            {},
            N_TEMPS,
            id="one size that both its axes need",
        ),
    ]
    """The declarations of a component, what else it states, and what ``Temps`` lacks in it."""

    @pytest.mark.parametrize(("declarations", "extra", "needs"), NEEDS)
    def test_two_versions_of_it_are_an_error_that_names_what_is_missing(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        declarations: list[dict[str, Any]],
        extra: dict[str, Any],
        needs: str,
    ) -> None:
        old = version(tree, "1.0", pump(SPEED, *declarations, **extra))
        new = version(tree, "1.1", pump(SPEED, *declarations, **extra))
        code, found = gate(capsys, old, new)
        assert code == EXIT_FINDINGS
        about = [one for one in said(found) if one[2].startswith("'Temps'")]
        assert about == [uncompared("Temps", needs)], found
        assert {one["check"] for one in found} == {"uncompared-object"}, found

    @pytest.mark.parametrize(
        ("was", "now"),
        [
            pytest.param([4], ["N_TEMPS"], id="the candidate"),
            pytest.param(["N_TEMPS"], [4], id="the baseline"),
        ],
    )
    def test_a_version_that_needs_it_against_one_that_does_not(
        self, tree: Path, capsys: pytest.CaptureFixture[str], was: list[Any], now: list[Any]
    ) -> None:
        """The variable is there on both sides, so it is neither gone nor new, and the finding
        says which side lacks what."""
        old = version(tree, "1.0", pump(SPEED, temps(dimensions=was)))
        new = version(tree, "1.1", pump(SPEED, temps(dimensions=now)))
        code, found = gate(capsys, old, new)
        lacking = "the candidate" if now == ["N_TEMPS"] else "the baseline"
        assert (code, said(found)) == (
            EXIT_FINDINGS,
            [uncompared("Temps", N_TEMPS, lacking)],
        )

    def test_two_versions_that_need_different_things(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = version(tree, "1.0", pump(SPEED, temps()))
        new = version(tree, "1.1", pump(SPEED, temps(dimensions=["N_MORE"])))
        _, found = gate(capsys, old, new)
        assert said(found) == [
            (
                "uncompared-object",
                "error",
                "'Temps' cannot be compared: no file given for the baseline declares the constant "
                "'N_TEMPS', and no file given for the candidate declares the constant 'N_MORE'",
            )
        ]

    def test_two_versions_that_need_the_same_in_another_order(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The two axes of a map change places. Both versions lack the same two, which is said once
        and not once for each side."""
        old, new = (
            version(tree, name, pump(declare("output", "Torque", kind="map", x_axis=x, y_axis=y)))
            for name, x, y in (("1.0", "Load_ax", "Speed_ax"), ("1.1", "Speed_ax", "Load_ax"))
        )
        _, found = gate(capsys, old, new)
        assert said(found) == [uncompared("Torque", "the axis 'Load_ax', the axis 'Speed_ax'")]

    def test_each_variable_is_said_once_in_the_order_of_their_names(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        interface = [temps(name=name) for name in ("Zeta", "Alpha", "Mid")]
        old = version(tree, "1.0", pump(*interface))
        new = version(tree, "1.1", pump(*interface))
        _, found = gate(capsys, old, new)
        assert said(found) == [uncompared(name, N_TEMPS) for name in ("Alpha", "Mid", "Zeta")]

    @pytest.mark.parametrize(
        "scopes", [("local", "output"), ("output", "local"), ("input", "input")], ids="-".join
    )
    def test_a_declaration_repeated_is_the_first_one(
        self, tree: Path, scopes: tuple[str, str]
    ) -> None:
        """The analysis ignores the second declaration of a name in one component, and so does
        what is said of the variable: the size of the copy is none of its needs, and a component
        that reads it twice is one reader."""
        first, second = scopes
        document = pump(temps(first), temps(second, dimensions=["N_COPY"]))
        (left,) = lacking(version(tree, "1.0", document))
        assert (left.name, left.local, left.needs) == (
            "Temps",
            first == "local",
            (("constant", "N_TEMPS"),),
        )
        assert left.consumers == (("Pump",) if first == "input" else ())

    def test_what_the_component_declares_itself_is_compared(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A type and a constant that the component declares beside its interface came with its
        file, so nothing is missing and a change behind the declaration is found."""

        def stated(size: int, *members: str) -> dict[str, Any]:
            return pump(
                declare("output", "Temps", typename="Temp_t", dimensions=["N_TEMPS"]),
                types=[struct_type("Temp_t", *map(value_member, members))],
                constants=[{"name": "N_TEMPS", "value": size}],
            )

        old = version(tree, "1.0", stated(4, "a", "b"))
        assert gate(capsys, old, version(tree, "1.1", stated(4, "a", "b"))) == (EXIT_OK, [])
        code, found = gate(capsys, old, version(tree, "1.2", stated(4, "b", "a")))
        assert (code, [one["check"] for one in found]) == (EXIT_FINDINGS, ["changed-interface"])
        code, found = gate(capsys, old, version(tree, "1.3", stated(8, "a", "b")))
        errors = [one["check"] for one in found if one["severity"] == "error"]
        assert (code, errors) == (EXIT_FINDINGS, ["changed-interface"] * 2), "the array, its size"

    def test_what_the_component_declares_as_an_input_is_compared(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The axis is another component's, and one whose points this component looks up is one it
        reads: declared as an input, it is in its file, and so is the shape of the curve over it."""
        curve = declare("output", "Temps", kind="curve", axis="Load_ax")

        def reading(points: int) -> dict[str, Any]:
            return pump(curve, declare("input", "Load_ax", kind="axis", size=points))

        silent = version(tree, "0.9", pump(curve))
        _, found = gate(capsys, silent, silent)
        assert said(found) == [uncompared("Temps", "the axis 'Load_ax'")]
        old = version(tree, "1.0", reading(4))
        assert gate(capsys, old, version(tree, "1.1", reading(4))) == (EXIT_OK, [])
        code, found = gate(capsys, old, version(tree, "1.2", reading(5)))
        assert (code, [one["check"] for one in found]) == (EXIT_FINDINGS, ["changed-interface"] * 2)

    def test_a_constant_that_moved_to_a_shared_file_is_not_gone(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The component declared the size itself and has it from a file it shares now, or the
        other way round. Its own file says that the constant is there, and that no file given
        declares it, so it is neither gone nor new; one that nothing names any more is gone."""
        constants = [{"name": "N_TEMPS", "value": 4}, {"name": "N_MORE", "value": 2}]
        itself = version(tree, "1.0", pump(SPEED, temps(), constants=constants))
        shared = version(tree, "1.1", pump(SPEED, temps(), constants=constants[1:]))
        for old, new, side in ((itself, shared, "candidate"), (shared, itself, "baseline")):
            _, found = gate(capsys, old, new)
            assert said(found) == [uncompared("Temps", N_TEMPS, f"the {side}")]
            assert gate(capsys, old, new, "-W", "uncompared-object=ignore") == (EXIT_OK, [])
        fixed = version(
            tree, "1.2", pump(SPEED, temps(dimensions=["N_MORE"]), constants=constants[1:])
        )
        for old, new, check in (
            (itself, fixed, "removed-constant"),
            (fixed, itself, "added-constant"),
        ):
            _, found = gate(capsys, old, new)
            assert check in {one["check"] for one in found if "'N_TEMPS'" in one["message"]}

    def test_a_constant_that_only_a_new_or_a_gone_variable_names_is_told(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """What is said of such a variable names no constant, so the constant is told as any other:
        it left the file of the component, or came to it."""
        sizes = [{"name": "N_TEMPS", "value": 4}]
        itself = version(tree, "1.0", pump(SPEED, constants=sizes))
        shared = version(tree, "1.1", pump(SPEED, temps()))
        gone = "constant 'N_TEMPS' is gone; a reader that uses it no longer builds"
        code, found = gate(capsys, itself, shared)
        assert (code, said(found)) == (
            EXIT_FINDINGS,
            [
                ("removed-constant", "error", gone),
                ("added-object", "info", "'Temps' is new in Pump (measurement, produced by Pump)"),
            ],
        )
        _, found = gate(capsys, shared, itself)
        assert said(found) == [
            ("removed-object", "error", f"'Temps' is gone; {NOT_KNOWN}"),
            ("added-constant", "info", "constant 'N_TEMPS' is new in Pump (4)"),
        ]

    def test_a_constant_is_gone_whatever_took_its_name(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The curve cannot be compared for want of an axis that has the name now, which is no
        word on the constant: a reader that used the macro no longer builds."""
        named = [{"name": "Load_ax", "value": 4}]
        before, after = (
            declare("output", "Torque", kind="curve", axis=axis) for axis in ("Speed_ax", "Load_ax")
        )
        old = version(tree, "1.0", pump(before, constants=named))
        _, found = gate(capsys, old, version(tree, "1.1", pump(after)))
        gone = "constant 'Load_ax' is gone; a reader that uses it no longer builds"
        assert {one["check"] for one in found} == {"uncompared-object", "removed-constant"}
        assert ("removed-constant", "error", gone) in said(found)

    def test_a_fault_of_its_own_is_no_missing_file(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The constant is given, and its value is no size: that is an error of the file, which
        its analysis reports, and the variable lacks nothing a file could be handed over for."""
        half = [{"name": "N_TEMPS", "value": 2.5}]
        old = version(tree, "1.0", pump(temps(), constants=half))
        new = version(tree, "1.1", pump(temps(), constants=half))
        code, found = gate(capsys, old, new)
        assert (code, {one["check"] for one in found}) == (
            EXIT_FINDINGS,
            {"dimension-value", "uncompared-object"},
        )
        assert [one[2] for one in said(found) if one[0] == "uncompared-object"] == [
            "'Temps' cannot be compared: a fault in the files of both sides leaves it unresolved"
        ]

    def test_a_check_of_the_file_alone_says_nothing_of_it(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Without a second delivery there is nothing to compare, and what a component read alone
        lacks is no fault of it."""
        file = version(tree, "1.0", pump(SPEED, temps()))
        assert report(capsys, "check", file, "--standalone") == (EXIT_OK, [])

    @pytest.mark.parametrize(
        ("option", "code", "severities"),
        [
            ("uncompared-object=warning", EXIT_OK, ["warning"]),
            ("uncompared-object=ignore", EXIT_OK, []),
        ],
    )
    def test_a_supplier_may_live_with_it(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        option: str,
        code: int,
        severities: list[str],
    ) -> None:
        old = version(tree, "1.0", pump(SPEED, temps()))
        new = version(tree, "1.1", pump(SPEED, temps()))
        got, found = gate(capsys, old, new, "-W", option)
        assert (got, [one["severity"] for one in found]) == (code, severities)


class TestAVariableLeftOutIsStillGoneNewAndRenamed:
    """What a declaration states without the missing file is enough to pair a variable: its name,
    its id, and who declares it as what. So one left out of a dictionary is gone, new, renamed or
    another object by the rules every variable has."""

    @pytest.mark.parametrize(
        ("scope", "graded"),
        [
            ("output", ("removed-object", "error", f"'Temps' is gone; {NOT_KNOWN}")),
            (
                "input",
                (
                    "removed-input",
                    "info",
                    "'Temps' is no longer read by Pump; the component stops reading it, which "
                    "harms nobody",
                ),
            ),
            (
                "local",
                (
                    "removed-unused-object",
                    "warning",
                    "'Temps' is gone; no component read it, but a calibration dataset or an "
                    "external tool still might",
                ),
            ),
        ],
    )
    def test_gone(
        self, tree: Path, capsys: pytest.CaptureFixture[str], scope: str, graded: Said
    ) -> None:
        old = version(tree, "1.0", pump(SPEED, temps(scope)))
        code, found = gate(capsys, old, version(tree, "1.1", pump(SPEED)))
        assert said(found) == [graded]
        assert code == (EXIT_FINDINGS if graded[1] == "error" else EXIT_OK)

    @pytest.mark.parametrize(
        ("new", "what"),
        [
            (temps("output"), "measurement, produced by Pump"),
            (temps("input"), "measurement, produced by nobody"),
            (
                declare("output", "Temps", kind="axis", size="N_TEMPS"),
                "axis, produced by Pump",
            ),
        ],
        ids=["output", "input", "axis"],
    )
    def test_new(
        self, tree: Path, capsys: pytest.CaptureFixture[str], new: dict[str, Any], what: str
    ) -> None:
        old = version(tree, "1.0", pump(SPEED))
        code, found = gate(capsys, old, version(tree, "1.1", pump(SPEED, new)))
        assert (code, said(found)) == (
            EXIT_OK,
            [
                (
                    "added-object",
                    "info",
                    f"'Temps' is new in Pump ({what})",
                )
            ],
        )

    @pytest.mark.parametrize("held", ["by neither", "by the baseline", "by the candidate"])
    def test_renamed(self, tree: Path, capsys: pytest.CaptureFixture[str], held: str) -> None:
        """The id says it is the same variable, so the rename is told and is in the migration map
        beside the finding that nothing else of it was compared."""
        was = {"id": ONE, "dimensions": [4] if held == "by the baseline" else ["N_TEMPS"]}
        now = {"id": ONE, "dimensions": [4] if held == "by the candidate" else ["N_TEMPS"]}
        old = version(tree, "1.0", pump(SPEED, temps(**was)))
        new = version(tree, "1.1", pump(SPEED, temps(name="Heat", **now)))
        lacking = {
            "by neither": "either side",
            "by the baseline": "the candidate",
            "by the candidate": "the baseline",
        }[held]
        renamed = (
            "renamed-read-object",
            "error",
            f"'Temps' is now called 'Heat'; {NOT_KNOWN}; every dataset, recording and script "
            "keyed by the old spelling needs migrating",
        )
        code, found = gate(capsys, old, new)
        assert (code, said(found)) == (
            EXIT_FINDINGS,
            [renamed, uncompared("Temps", N_TEMPS, lacking)],
        )
        written = tree / "renames.json"
        report(capsys, "compare", old, new, "--renames", written)
        assert json.loads(written.read_text(encoding="utf-8")) == [
            {"id": ONE, "from": "Temps", "to": "Heat"}
        ]

    @pytest.mark.parametrize("stated", [["N_TEMPS"], [4]], ids=["left out as well", "held"])
    def test_its_name_given_to_another_object(
        self, tree: Path, capsys: pytest.CaptureFixture[str], stated: list[Any]
    ) -> None:
        old = version(tree, "1.0", pump(SPEED, temps(id=ONE)))
        new = version(tree, "1.1", pump(SPEED, temps(id=OTHER, dimensions=stated)))
        code, found = gate(capsys, old, new)
        assert (code, said(found)) == (
            EXIT_FINDINGS,
            [
                (
                    "reused-name",
                    "error",
                    "'Temps' now names a different object; a calibration dataset or a recording "
                    "keyed by that spelling will bind to it",
                ),
                ("removed-object", "error", f"'Temps' is gone; {NOT_KNOWN}"),
                (
                    "added-object",
                    "info",
                    "'Temps' is new in Pump (measurement, produced by Pump)",
                ),
            ],
        )

    def test_the_members_the_other_side_has_are_not_told_as_new_or_gone(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A structure is told by its members where they are known on both sides. Where one side
        knows none, the variable is the same one and its members did not arrive or go."""
        rec = declare("output", "Rec", typename="Rec_t")
        pair = [struct_type("Rec_t", value_member("x"), value_member("y"))]
        alone = version(tree, "1.0", pump(SPEED, rec))
        whole = version(tree, "1.1", pump(SPEED, rec, types=pair))
        for old, new, lacking in (
            (alone, whole, "the baseline"),
            (whole, alone, "the candidate"),
        ):
            _, found = gate(capsys, old, new)
            assert said(found) == [uncompared("Rec", "the type 'Rec_t'", lacking)]

    @pytest.mark.parametrize("side", ["the baseline", "the candidate"])
    def test_an_archived_dictionary_that_does_not_hold_it_cannot_say_which(
        self, tree: Path, capsys: pytest.CaptureFixture[str], side: str
    ) -> None:
        """``ddd dump --standalone`` leaves the variable out as well and keeps no mark of it, so a
        dictionary without it is no word on whether the variable is gone or new. A dictionary
        cannot be given another file, so the note asks for both sides."""
        alone = version(tree, "1.0", pump(SPEED, temps()))
        dump = tree / "1.0.json"
        assert main(["dump", str(alone), "--standalone", "-o", str(dump)]) == EXIT_OK
        if side == "the baseline":
            lacking = "the candidate"
            code, found = gate(capsys, dump, alone)
        else:
            lacking = "the baseline"
            code, found = report(capsys, "compare", alone, dump)
        check, severity, message = uncompared("Temps", N_TEMPS, lacking)
        assert (code, said(found)) == (
            EXIT_FINDINGS,
            [
                (
                    check,
                    severity,
                    f"{message}, and the archived {side.removeprefix('the ')} holds no 'Temps' "
                    "and does not say whether one was left out of it",
                )
            ],
        )
        assert [one["message"] for one in found[0]["notes"]] == [way_out()]

    def test_a_variable_an_edited_dictionary_only_holds_the_members_of(self, tree: Path) -> None:
        """A dictionary edited by hand may hold the members of a variable it does not list. The
        variable is paired by what they state of it, and is not compared either."""
        shared = {"types": [struct_type("Rec_t", value_member("x"), value_member("y"))]}
        rec = declare("output", "Rec", typename="Rec_t", id=ONE)
        _, held = resolved(version(tree, "1.0", pump(rec, **shared)))
        unlisted = held.model_copy(update={"instances": ()})
        nothing = held.model_copy(update={"instances": (), "leaves": ()})
        needs = (("type", "Rec_t"),)
        lacking = Unshown(
            (LeftOut("Rec2", ONE, ObjectKind.MEASUREMENT, "Pump", (), False, needs),), frozenset()
        )
        for sides, unshown_sides, (check, severity, message) in (
            (
                (unlisted, nothing),
                {"candidate_unshown": lacking, "candidate_alone": True},
                uncompared("Rec", "the type 'Rec_t'", "the candidate"),
            ),
            (
                (nothing, unlisted),
                {"baseline_unshown": lacking, "baseline_alone": True},
                uncompared("Rec2", "the type 'Rec_t'", "the baseline"),
            ),
        ):
            bag = DiagnosticBag()
            paired = compare(*sides, bag, **unshown_sides)
            assert [(one.check, one.severity.value, one.message) for one in bag] == [
                (check, severity, message)
            ]
            assert renames(paired) == []


class TestAVariableTheOtherSideDeclaresButDoesNotHold:
    """A whole project leaves a variable out of its dictionary as well, where it forgot a file or
    where one of its files is at fault, and its analysis reports which. The variable is declared
    there all the same, so beside a component read alone it is neither gone nor new: it cannot be
    compared, and the comparison says so whatever the run relaxes."""

    SIZES: ClassVar[dict[str, dict[str, Any]]] = {
        "lacks": {},
        "holds": {"constants": [{"name": "N_TEMPS", "value": 4}]},
        "faulty": {"constants": [{"name": "N_TEMPS", "value": 2.5}]},
    }
    """What a side says of the size of ``Temps``: nothing, a number, and one that is no size."""

    WHY: ClassVar[dict[tuple[str, str], str]] = {
        ("lacks", "lacks"): f"no file given for either side declares {N_TEMPS}",
        ("lacks", "holds"): f"no file given for the baseline declares {N_TEMPS}",
        ("holds", "lacks"): f"no file given for the candidate declares {N_TEMPS}",
        ("lacks", "faulty"): f"no file given for the baseline declares {N_TEMPS}, and a fault in "
        "the candidate's own files leaves it unresolved",
        ("faulty", "lacks"): "a fault in the baseline's own files leaves it unresolved, and no "
        f"file given for the candidate declares {N_TEMPS}",
        ("holds", "faulty"): "a fault in the candidate's own files leaves it unresolved",
        ("faulty", "holds"): "a fault in the baseline's own files leaves it unresolved",
        ("faulty", "faulty"): "a fault in the files of both sides leaves it unresolved",
    }

    WANTING: ClassVar[dict[tuple[str, str], str]] = {
        ("lacks", "lacks"): "each side",
        ("lacks", "holds"): "the baseline",
        ("lacks", "faulty"): "the baseline",
        ("holds", "lacks"): "the candidate",
        ("faulty", "lacks"): "the candidate",
    }
    """The sides a file could be given for, which the note names; none where the files are all
    there and one of them is at fault. A fault beside a file that is wanting is to be mended too."""

    RELAXED: ClassVar[list[str]] = [
        argument
        for check in ("unknown-constant", "dimension-value", "incomplete-project")
        for argument in ("-W", f"{check}=ignore")
    ]
    """What the analysis of a side says of it, which a project may have decided to live with."""

    def sides(self, tree: Path, was: str, now: str) -> tuple[Path, Path]:
        """Two versions of one component file, each with what it says of the size itself."""
        old, new = (
            version(tree, name, pump(SPEED, temps(), **self.SIZES[size]))
            for name, size in (("1.0", was), ("1.1", now))
        )
        return old, new

    @pytest.mark.parametrize(("was", "now"), sorted(WHY))
    def test_it_cannot_be_compared(
        self, tree: Path, capsys: pytest.CaptureFixture[str], was: str, now: str
    ) -> None:
        """Said alike of a component beside a project, whichever is the baseline, and of two
        components."""
        old, new = self.sides(tree, was, now)
        told = ("uncompared-object", "error", f"'Temps' cannot be compared: {self.WHY[was, now]}")
        wanting = self.WANTING.get((was, now))
        noted = [way_out(wanting, fault="faulty" in (was, now))] if wanting else []
        for arguments in (
            ("compare", old, small(new)),
            ("compare", small(old), new),
            ("check", small(new), "--baseline", old),
            ("check", new, "--standalone", "--baseline", old),
        ):
            code, found = report(capsys, *arguments, *self.RELAXED)
            about = [one for one in found if one["message"].startswith("'Temps'")]
            assert (code, said(about)) == (EXIT_FINDINGS, [told]), arguments
            assert [note["message"] for note in about[0]["notes"]] == noted, arguments

    def test_the_analysis_says_what_the_project_lacks_beside_it(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = self.sides(tree, "lacks", "lacks")
        code, found = report(capsys, "compare", old, small(new))
        assert (code, [(one["check"], one["severity"]) for one in found]) == (
            EXIT_FINDINGS,
            [("unknown-constant", "error"), ("uncompared-object", "error")],
        )

    @pytest.mark.parametrize(("was", "now"), sorted(WHY))
    def test_two_whole_projects_are_left_to_their_analysis(
        self, tree: Path, capsys: pytest.CaptureFixture[str], was: str, now: str
    ) -> None:
        """Nothing was kept from a run that was given two whole projects, so what either lacks is
        its own fault, which its analysis reports and the project may relax."""
        old, new = self.sides(tree, was, now)
        _, found = report(capsys, "compare", small(old), small(new), *self.RELAXED)
        assert "uncompared-object" not in {one["check"] for one in found}


class TestTheWaysOutAFindingNames:
    """A finding that says a comparison cannot be made says how to make it, and what it says
    works: each way is walked here to an answer about the variable."""

    TEMP_T: ClassVar[dict[str, Any]] = {
        "types": [struct_type("Temp_t", value_member("a"), value_member("b"))]
    }

    def versions(self, tree: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, Path]:
        """Two releases of one component that read the same in its own file, the type it shares
        being the same in ``same`` and another in ``swapped``."""
        document = pump(SPEED, declare("output", "Temps", typename="Temp_t"))
        swapped = {"types": [struct_type("Temp_t", value_member("b"), value_member("a"))]}
        return {
            "1.0": version(tree, "1.0", document, **self.TEMP_T),
            "same": version(tree, "same", document, **self.TEMP_T),
            "swapped": version(tree, "swapped", document, **swapped),
        }

    def test_a_project_that_lists_the_component_and_the_files_it_needs(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The way of a supplier, whose candidate is read alone."""
        files = self.versions(tree, capsys)
        for name in ("same", "swapped"):
            code, found = gate(capsys, files["1.0"], files[name])
            assert (code, said(found)) == (
                EXIT_FINDINGS,
                [uncompared("Temps", "the type 'Temp_t'")],
            )
            assert [note["message"] for note in found[0]["notes"]] == [way_out()]
        assert gate(capsys, small(files["1.0"]), small(files["same"])) == (EXIT_OK, [])
        code, found = gate(capsys, small(files["1.0"]), small(files["swapped"]))
        assert (code, [one["check"] for one in found]) == (EXIT_FINDINGS, ["changed-interface"])
        assert "members of Temp_t: b, a != a, b" in found[0]["message"]

    def test_the_project_that_takes_the_component_in(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The way of an integrator, whose candidate is the whole project and lacks nothing: the
        project file is wanted for the baseline alone, and the component is the one thing
        compared, whatever else the project it came from held."""
        document = pump(SPEED, declare("output", "Temps", typename="Temp_t"))
        old = version(tree, "car", document, **self.TEMP_T)
        radio = component("Radio", declare("output", "Volume"))
        write_tree(tree / "car", {"r.ddd.json": radio, "p.ddd.json": project("Car", "*.ddd.json")})
        dump = tree / "car.json"
        assert main(["dump", str(tree / "car" / "p.ddd.json"), "-o", str(dump)]) == EXIT_OK
        turned = {"types": [struct_type("Temp_t", value_member("b"), value_member("a"))]}
        for name, shared, told in (
            ("truck", self.TEMP_T, []),
            ("van", turned, ["changed-interface"]),
        ):
            root = small(version(tree, name, document, **shared))
            code, found = report(capsys, "compare", old, root)
            assert (code, said(found)) == (
                EXIT_FINDINGS,
                [uncompared("Temps", "the type 'Temp_t'", "the baseline")],
            )
            assert [note["message"] for note in found[0]["notes"]] == [way_out("the baseline")]
            code, found = gate(capsys, small(old), root)
            assert [one["check"] for one in found] == told
            assert code == (EXIT_FINDINGS if told else EXIT_OK)
            _, found = report(capsys, "compare", dump, root)
            gone = [one[2] for one in said(found) if one[0].startswith("removed")]
            assert len(gone) == 1 and gone[0].startswith("'Volume' is gone")

    @pytest.mark.parametrize("archived", ["baseline", "candidate"])
    def test_a_side_whose_dictionary_was_archived(
        self, tree: Path, capsys: pytest.CaptureFixture[str], archived: str
    ) -> None:
        """The command takes such a dictionary for its baseline and no other, so of a candidate the
        project file is wanted as well, though the dictionary holds the variable."""
        document = pump(SPEED, declare("output", "Temps", typename="Temp_t"))
        old, new = (version(tree, name, document, **self.TEMP_T) for name in ("1.0", "1.1"))
        dump = tree / "archived.json"
        kept = small(old if archived == "baseline" else new)
        assert main(["dump", str(kept), "-o", str(dump)]) == EXIT_OK
        if archived == "baseline":
            code, found = gate(capsys, dump, new)
            lacking, wanted, way = "the candidate", "the candidate", (dump, small(new))
        else:
            code, found = report(capsys, "compare", old, dump)
            lacking, wanted, way = "the baseline", "each side", (small(old), small(new))
        assert (code, said(found)) == (
            EXIT_FINDINGS,
            [uncompared("Temps", "the type 'Temp_t'", lacking)],
        )
        assert [note["message"] for note in found[0]["notes"]] == [way_out(wanted)]
        assert gate(capsys, *way) == (EXIT_OK, [])

    def test_an_archived_candidate_beside_a_fault_of_the_baseline(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The baseline lacks no file, so no more is asked of it than to mend its fault, and the
        project file is wanted in place of the archive alone."""
        old, mended = (
            version(tree, name, pump(temps(), constants=[{"name": "N_TEMPS", "value": size}]))
            for name, size in (("1.0", 2.5), ("1.0.1", 4))
        )
        new = version(tree, "1.1", pump(temps()), constants=[{"name": "N_TEMPS", "value": 4}])
        dump = tree / "1.1.json"
        assert main(["dump", str(new), "--standalone", "-o", str(dump)]) == EXIT_OK
        _, found = report(capsys, "compare", old, dump)
        (about,) = (one for one in found if one["check"] == "uncompared-object")
        assert about["message"] == (
            "'Temps' cannot be compared: a fault in the baseline's own files leaves it unresolved, "
            "and the archived candidate holds no 'Temps' and does not say whether one was left out "
            "of it"
        )
        assert [note["message"] for note in about["notes"]] == [
            way_out("the candidate", fault=True)
        ]
        assert gate(capsys, mended, small(new)) == (EXIT_OK, [])

    def test_a_project_that_still_lacks_one_of_the_files(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A project under ``--standalone`` may lack a file as a component read alone does, on
        either side, and is told so in the same words."""
        document = pump(SPEED, declare("output", "Temps", typename="Temp_t"), temps(name="Other"))
        old = small(version(tree, "1.0", document, **self.TEMP_T))
        new = small(version(tree, "1.1", document, **self.TEMP_T))
        code, found = gate(capsys, old, new, "-W", "incomplete-project=ignore")
        assert (code, said(found)) == (EXIT_FINDINGS, [uncompared("Other", N_TEMPS)])

    def test_both_commands_say_it_alike(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = version(tree, "1.0", pump(SPEED, temps()))
        sizes = [{"name": "N_TEMPS", "value": 4}]
        root = small(version(tree, "2.0", pump(SPEED, temps()), constants=sizes))
        for arguments in (["compare", old, root], ["check", root, "--baseline", old]):
            code, found = report(capsys, *arguments)
            assert (code, said(found)) == (
                EXIT_FINDINGS,
                [uncompared("Temps", N_TEMPS, "the baseline")],
            )


class TestAProjectReadUnderStandaloneIsReadAloneToo:
    """``--standalone`` says the run was not given the whole project, and that is as true of a
    project listing one component and the files it shares as of the component's file. So a
    comparison grades the two alike: who reads an output is not known, and what the component
    reads is its own to stop reading."""

    LIMITS: ClassVar[dict[str, int]] = {"min": 0, "max": 100}
    BEFORE: ClassVar[list[dict[str, Any]]] = [
        declare("output", "Speed", id=ONE, limits=LIMITS),
        declare("input", "Clock"),
        declare("input", "Load", condition="defined(LOAD)"),
        declare("local", "Count"),
    ]

    EDITS: ClassVar[list[Any]] = [
        pytest.param(0, None, "removed-object", id="an output gone"),
        pytest.param(0, {"name": "Rpm"}, "renamed-read-object", id="an output renamed"),
        pytest.param(0, {"volatile": True}, "changed-interface", id="an output turned volatile"),
        pytest.param(
            0,
            {"condition": "defined(FAST)"},
            "narrowed-condition",
            id="an output given a condition",
        ),
        pytest.param(
            0, {"limits": {"min": 0, "max": 200}}, "widened-limits", id="an output's limits widened"
        ),
        pytest.param(
            0,
            {"limits": {"min": 0, "max": 50}},
            "narrowed-read-limits",
            id="an output's limits narrowed",
        ),
        pytest.param(1, None, "removed-input", id="an input gone"),
        pytest.param(
            1, {"condition": "defined(FAST)"}, "removed-input", id="an input given a condition"
        ),
        pytest.param(
            2,
            {"condition": "defined(FAST)"},
            "changed-condition",
            id="an input's condition replaced",
        ),
        pytest.param(
            2, {"condition": None}, "changed-condition", id="an input's condition dropped"
        ),
        pytest.param(3, None, "removed-unused-object", id="a local object gone"),
    ]
    """Which declaration of :data:`BEFORE` an edit is made to, the edit, and the check it is."""

    @classmethod
    def edited(cls, index: int, edit: dict[str, Any] | None) -> list[dict[str, Any]]:
        """:data:`BEFORE` with one declaration taken out, or with ``edit`` made to it."""
        after = [*cls.BEFORE]
        if edit is None:
            del after[index]
            return after
        entry = after[index]
        changes = {key: value for key, value in edit.items() if key != "condition"}
        after[index] = {
            "scope": entry["scope"],
            "definition": {**entry["definition"], **changes},
            **({"condition": edit["condition"]} if edit.get("condition") else {}),
        }
        return after

    @pytest.mark.parametrize(("index", "edit", "check"), EDITS)
    def test_it_is_graded_word_for_word_as_the_file_it_lists(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        index: int,
        edit: dict[str, Any] | None,
        check: str,
    ) -> None:
        old = version(tree, "1.0", pump(*self.BEFORE))
        new = version(tree, "1.1", pump(*self.edited(index, edit)))
        code, found = gate(capsys, old, new)
        assert [one["check"] for one in found] == [check]
        listed_code, listed = gate(capsys, small(old), small(new))
        assert (listed_code, said(listed)) == (code, said(found))

    def test_a_reader_it_does_list_is_named(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The other component of the project reads the output, and that is known whoever else
        may read it."""
        for name, outputs in (("1.0", [SPEED, declare("output", "Rpm")]), ("1.1", [])):
            write_tree(
                tree / name,
                {
                    "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                    "a.ddd.json": component("A", declare("output", "Kept"), *outputs),
                    "b.ddd.json": component("B", declare("input", "Speed")),
                },
            )
        write_tree(tree / "1.1", {"b.ddd.json": component("B", declare("input", "Kept"))})
        _, found = gate(capsys, tree / "1.0" / "p.ddd.json", tree / "1.1" / "p.ddd.json")
        assert said(found) == [
            ("removed-object", "error", f"'Rpm' is gone; {NOT_KNOWN}"),
            ("removed-object", "error", "'Speed' is gone, but was read by B"),
        ]

    def test_an_input_that_several_of_its_components_stop_reading(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        for name, inputs in (("1.0", [declare("input", "Clock")]), ("1.1", [])):
            write_tree(
                tree / name,
                {
                    "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                    "a.ddd.json": component("A", declare("output", "Kept"), *inputs),
                    "b.ddd.json": component("B", declare("input", "Kept"), *inputs),
                },
            )
        code, found = gate(capsys, tree / "1.0" / "p.ddd.json", tree / "1.1" / "p.ddd.json")
        assert (code, said(found)) == (
            EXIT_OK,
            [
                (
                    "removed-input",
                    "info",
                    "'Clock' is no longer read by A, B; the components stop reading it, which "
                    "harms nobody",
                )
            ],
        )

    def test_the_reader_of_an_input_is_named_where_it_is_one_component(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Each side has one reader and its condition is that reader's own, but the two need not
        be one component: the first may have dropped the input while another took it up, or go by
        another name now. Neither is a build that lost the object, and neither is said to read it
        where it does not."""
        slow, fast = (declare("input", "Load", condition=f"defined({one})") for one in ("A", "B"))
        speed = declare("output", "Speed")
        write_tree(
            tree,
            {
                "first.ddd.json": component("A", slow, speed),
                "none.ddd.json": component("A", speed),
                "second.ddd.json": component("B", fast),
                "old.ddd.json": project("P", "first.ddd.json"),
                "new.ddd.json": project("P", "none.ddd.json", "second.ddd.json"),
                "renamed.ddd.json": component("B", fast, speed),
            },
        )
        changed = (
            "'Load': condition 'defined(A)' became 'defined(B)', so the builds its reader reads "
            "it in have changed"
        )
        for old, new in (("old", "new"), ("first", "renamed")):
            code, found = gate(capsys, *(tree / f"{one}.ddd.json" for one in (old, new)))
            about = [one for one in said(found) if one[2].startswith("'Load'")]
            assert (code, about) == (EXIT_OK, [("changed-condition", "warning", changed)])

    def test_the_condition_of_an_input_is_the_objects_where_a_side_shows_its_producer(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A producer puts its own condition there, so the condition says in which builds the
        object is, and the one reader looks for it in the others: it is so whichever side lists
        the producer, and only one does."""
        load = {"name": "Load", "condition": "defined(FAST)"}
        always, fast = declare("input", "Load"), declare("input", **load)
        write_tree(
            tree,
            {
                "reads.ddd.json": component("Panel", always),
                "reads-fast.ddd.json": component("Panel", fast),
                "makes.ddd.json": component("Engine", declare("output", "Load")),
                "makes-fast.ddd.json": component("Engine", declare("output", **load)),
                "reader.ddd.json": project("P", "reads.ddd.json"),
                "reader-fast.ddd.json": project("P", "reads-fast.ddd.json"),
                "both.ddd.json": project("P", "reads.ddd.json", "makes.ddd.json"),
                "both-fast.ddd.json": project("P", "reads.ddd.json", "makes-fast.ddd.json"),
            },
        )
        narrowed = (
            "narrowed-condition",
            "error",
            "'Load': condition none became 'defined(FAST)', so it is now absent from every build "
            "where that condition is false; read by Panel, whose builds do not link there",
        )
        for old, new in (("reader", "both-fast"), ("both", "reader-fast")):
            code, found = gate(capsys, *(tree / f"{one}.ddd.json" for one in (old, new)))
            assert code == EXIT_FINDINGS
            assert narrowed in said(found), (old, new)

    @pytest.mark.parametrize("standalone", [False, True])
    def test_whoever_reads_it_knows_it_by_the_option(self, tree: Path, standalone: bool) -> None:
        root = small(version(tree, "1.0", pump(SPEED)))
        policy = SeverityPolicy(standalone=standalone)
        candidate = read_dictionary(root, DiagnosticBag(policy))
        baseline = read_baseline(root, DiagnosticBag(), standalone)
        assert candidate is not None
        assert baseline is not None
        assert (candidate.alone, baseline.alone) == (standalone, standalone)


class TestWhereATableStoresItsNumberOfPoints:
    """A curve, a map or an axis stores the number of its points ahead of its values where the
    project, or the component defining it, says so. A component read alone that says nothing is
    taken to store none, which its project may contradict: so where the other side stores none as
    well, that nothing changed is not known, and where it stores them the error says what it was
    held against."""

    TORQUE: ClassVar[list[dict[str, Any]]] = [
        declare("output", "Torque", kind="curve", axis="Load"),
        declare("output", "Load", kind="axis", size=4),
    ]

    @staticmethod
    def whole(tree: Path, name: str, document: dict[str, Any], **stated: Any) -> Path:
        """The project that takes the component in, stating what it states of the counts."""
        write_tree(
            tree / name,
            {"p.ddd.json": project("Pump", "c.ddd.json", **stated), "c.ddd.json": document},
        )
        return tree / name / "p.ddd.json"

    @staticmethod
    def unsure(names: str, side: str, *, several: bool) -> Said:
        other = "candidate" if side == "baseline" else "baseline"
        stores = "store their" if several else "stores its"
        held = "they store" if several else "it stores"
        return (
            "uncompared-point-counts",
            "info",
            f"no file given for the {side} says where {names} {stores} number of points, so "
            f"whether that changed is not known; in the {other} {held} none",
        )

    @pytest.mark.parametrize("stated", [{}, {"point_counts": "none"}], ids=["silent", "none"])
    def test_a_project_that_stores_none_is_told_it_is_not_known(
        self, tree: Path, capsys: pytest.CaptureFixture[str], stated: dict[str, str]
    ) -> None:
        """Once for the comparison, naming the tables."""
        old = version(tree, "1.0", pump(SPEED, *self.TORQUE))
        root = self.whole(tree, "2.0", pump(SPEED, *self.TORQUE), **stated)
        said_so = [self.unsure("'Load', 'Torque'", "baseline", several=True)]
        assert said(report(capsys, "compare", old, root)[1]) == said_so
        code, found = report(capsys, "check", root, "--baseline", old, "--strict")
        assert (code, said(found)) == (EXIT_OK, said_so)

    def test_a_table_alone_is_told_in_the_singular(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        load = self.TORQUE[1]
        old = version(tree, "1.0", pump(load))
        _, found = report(capsys, "compare", old, self.whole(tree, "2.0", pump(load)))
        assert said(found) == [self.unsure("'Load'", "baseline", several=False)]

    def test_a_crowd_of_tables_is_counted(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        axes = [declare("output", f"Ax{n}", kind="axis", size=4) for n in range(7)]
        old = version(tree, "1.0", pump(*axes))
        _, found = report(capsys, "compare", old, self.whole(tree, "2.0", pump(*axes)))
        named = "'Ax0', 'Ax1', 'Ax2', 'Ax3', 'Ax4' and 2 others"
        assert said(found) == [self.unsure(named, "baseline", several=True)]

    def test_a_candidate_read_alone_is_told_so_too(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The delivery it is held to is the dictionary of the project, which does say it."""
        dump = tree / "old.json"
        root = self.whole(tree, "1.0", pump(*self.TORQUE))
        assert main(["dump", str(root), "-o", str(dump)]) == EXIT_OK
        code, found = gate(capsys, dump, version(tree, "1.1", pump(*self.TORQUE)))
        assert (code, said(found)) == (
            EXIT_OK,
            [self.unsure("'Load', 'Torque'", "candidate", several=True)],
        )

    @pytest.mark.parametrize(
        ("component_says", "project_says"),
        [("none", None), ("none", "none"), ("leading", "leading")],
    )
    def test_a_component_that_says_it_itself_is_compared(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        component_says: str,
        project_says: str | None,
    ) -> None:
        old = version(tree, "1.0", pump(*self.TORQUE, point_counts=component_says))
        stated = {} if project_says is None else {"point_counts": project_says}
        root = self.whole(tree, "2.0", pump(*self.TORQUE), **stated)
        assert report(capsys, "compare", old, root) == (EXIT_OK, [])

    def test_what_a_reader_says_is_of_its_own_tables(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The component that defines a table says how it is stored, so what one that reads it
        states for its own tables is no word on it."""
        load = declare("input", "Load", kind="axis", size=4)
        old = version(tree, "1.0", pump(load, point_counts="none"))
        write_tree(
            tree / "2.0",
            {
                "p.ddd.json": project("Pump", "pump.ddd.json", "engine.ddd.json"),
                "pump.ddd.json": pump(load, point_counts="none"),
                "engine.ddd.json": component(
                    "Engine", declare("output", "Load", kind="axis", size=4)
                ),
            },
        )
        _, found = report(capsys, "compare", old, tree / "2.0" / "p.ddd.json")
        assert said(found) == [self.unsure("'Load'", "baseline", several=False)]

    def test_two_files_that_say_nothing_have_nothing_to_tell_apart(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Neither version says it, so what is missing is on both sides alike, as it is of every
        table a supplier delivers under its customer's convention."""
        old = version(tree, "1.0", pump(*self.TORQUE))
        assert gate(capsys, old, version(tree, "1.1", pump(*self.TORQUE))) == (EXIT_OK, [])

    @pytest.mark.parametrize(
        ("was", "now", "side"),
        [({}, {"point_counts": "none"}, "baseline"), ({"point_counts": "none"}, {}, "candidate")],
    )
    def test_two_files_of_which_one_says_it(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        was: dict[str, str],
        now: dict[str, str],
        side: str,
    ) -> None:
        old = version(tree, "1.0", pump(*self.TORQUE, **was))
        code, found = gate(capsys, old, version(tree, "1.1", pump(*self.TORQUE, **now)))
        assert (code, said(found)) == (
            EXIT_OK,
            [self.unsure("'Load', 'Torque'", side, several=True)],
        )

    @pytest.mark.parametrize("stated", ["none", "leading"])
    def test_a_project_under_standalone_says_it_for_the_component_it_lists(
        self, tree: Path, capsys: pytest.CaptureFixture[str], stated: str
    ) -> None:
        """The way a supplier says what its customer's project says. A project that says nothing
        leaves it as open as the component does, and is the side a finding names."""
        for name in ("1.0", "1.1"):
            self.whole(tree, name, pump(*self.TORQUE), point_counts=stated)
        old, new = (tree / name / "p.ddd.json" for name in ("1.0", "1.1"))
        assert gate(capsys, old, new) == (EXIT_OK, [])
        write_tree(tree / "1.1", {"p.ddd.json": project("Pump", "c.ddd.json")})
        _, found = gate(capsys, old, new)
        if stated == "none":
            assert said(found) == [self.unsure("'Load', 'Torque'", "candidate", several=True)]
            return
        assert [one["check"] for one in found] == ["changed-interface"] * 2
        for one in found:
            assert [note["message"] for note in one["notes"]] == [not_counted("candidate")]

    STATED: ClassVar[dict[str, str]] = {"point_counts": "leading"}
    UNSTATED: ClassVar[list[Any]] = [
        pytest.param("baseline", "a project", None, id="baseline, against a project"),
        pytest.param("baseline", "a component", None, id="baseline, against a component"),
        pytest.param("baseline", "a dictionary", "each side", id="baseline, against an archive"),
        pytest.param("candidate", "a dictionary", None, id="candidate, against an archive"),
    ]
    """The side that does not say it, what the other one is, and the sides a project file is wanted
    for where that is not the silent one alone: the command takes no archived candidate."""

    @pytest.mark.parametrize(("side", "against", "wanted"), UNSTATED)
    def test_a_convention_that_differs_stays_an_error_that_says_what_was_taken(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        side: str,
        against: str,
        wanted: str | None,
    ) -> None:
        """Whether the project stored the counts all along is not known, and a reader built
        without them reads every value from the wrong place, so nothing here is relaxed."""
        load = self.TORQUE[1]
        silent = version(tree, "1.0", pump(load))
        stating = self.whole(tree, "2.0", pump(load), **self.STATED)
        if against == "a dictionary":
            dump = tree / "whole.json"
            assert main(["dump", str(stating), "-o", str(dump)]) == EXIT_OK
            stating = dump
        elif against == "a component":
            stating = version(tree, "1.1", pump(load, **self.STATED))
        if side == "candidate":
            code, found = gate(capsys, stating, silent)
        else:
            code, found = report(capsys, "compare", silent, stating)
        assert code == EXIT_FINDINGS
        (one,) = found
        assert (one["check"], one["severity"]) == ("changed-interface", "error")
        differs = "none != leading" if side == "candidate" else "leading != none"
        assert f"(point_counts: {differs})" in one["message"]
        assert [note["message"] for note in one["notes"]] == [not_counted(side, wanted)]

    def test_the_way_out_of_that_error_answers_it(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Walked with the project that takes the component in and with its next version, where the
        project it was compiled in stored the counts already, which a project file says for it. The
        archived dictionary of that project says it too, and asks after its other components."""
        load = self.TORQUE[1]
        listing = self.whole(tree, "1.0", pump(load), **self.STATED)
        root = self.whole(tree, "2.0", pump(load), **self.STATED)
        stating = version(tree, "1.1", pump(load, **self.STATED))
        for candidate in (root, stating):
            assert gate(capsys, listing, candidate) == (EXIT_OK, [])
        document = project("Car", "c.ddd.json", "radio.ddd.json", **self.STATED)
        radio = component("Radio", declare("output", "Volume"))
        write_tree(tree / "1.0", {"car.ddd.json": document, "radio.ddd.json": radio})
        dump = tree / "car.json"
        assert main(["dump", str(tree / "1.0" / "car.ddd.json"), "-o", str(dump)]) == EXIT_OK
        _, found = report(capsys, "compare", dump, root)
        assert "removed-unused-object" in {one["check"] for one in found}

    def test_two_sides_that_say_it_themselves_leave_nothing_to_explain(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = (
            version(tree, name, pump(self.TORQUE[1], point_counts=counts))
            for name, counts in (("1.0", "none"), ("1.1", "leading"))
        )
        _, found = gate(capsys, old, new)
        assert [(one["check"], one["notes"]) for one in found] == [("changed-interface", [])]

    @pytest.mark.parametrize("side", ["baseline", "candidate"])
    def test_a_renamed_table_is_named_as_the_side_calls_it(
        self, tree: Path, capsys: pytest.CaptureFixture[str], side: str
    ) -> None:
        """The side that says nothing is the one whose file wants an answer, so the name is the
        one that file has."""
        stated: dict[str, Any] = {"point_counts": "none"}
        was, now = ({}, stated) if side == "baseline" else (stated, {})
        load = {"kind": "axis", "size": 4, "id": ONE}
        old = version(tree, "1.0", pump(declare("output", "Load", **load), **was))
        new = version(tree, "1.1", pump(declare("output", "Lead", **load), **now))
        _, found = gate(capsys, old, new)
        named = "'Load'" if side == "baseline" else "'Lead'"
        assert [one for one in said(found) if one[0] == "uncompared-point-counts"] == [
            self.unsure(named, side, several=False)
        ]

    @pytest.mark.parametrize("side", ["baseline", "candidate"])
    def test_a_renamed_table_that_is_stored_another_way_is_explained_too(
        self, tree: Path, capsys: pytest.CaptureFixture[str], side: str
    ) -> None:
        was, now = ({}, self.STATED) if side == "baseline" else (self.STATED, {})
        load = {"kind": "axis", "size": 4, "id": ONE}
        old = version(tree, "1.0", pump(declare("output", "Load", **load), **was))
        new = version(tree, "1.1", pump(declare("output", "Lead", **load), **now))
        _, found = gate(capsys, old, new)
        told = {one["check"]: [note["message"] for note in one["notes"]] for one in found}
        assert told == {"renamed-read-object": [], "changed-interface": [not_counted(side)]}

    def test_a_table_that_a_side_left_out_is_not_among_them(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """That it cannot be compared is said already, whatever is known of where it stores its
        number of points."""
        tables = [self.TORQUE[0], declare("output", "Load", kind="axis", size="N_TEMPS")]
        size = [{"name": "N_TEMPS", "value": 4}]
        lacks = version(tree, "1.0", pump(*tables))
        holds = version(tree, "1.1", pump(*tables, constants=size))
        for old, new, lacking in (
            (lacks, holds, "the baseline"),
            (holds, lacks, "the candidate"),
        ):
            _, found = gate(capsys, old, new)
            assert said(found) == [
                uncompared(name, N_TEMPS, lacking) for name in ("Load", "Torque")
            ]

    @pytest.mark.parametrize("counts", ["none", "leading"])
    def test_a_table_that_became_something_else_or_was_is_told_as_that(
        self, tree: Path, capsys: pytest.CaptureFixture[str], counts: str
    ) -> None:
        """What is no table has no number of points to store, whoever says nothing of it."""
        table = self.TORQUE[1]
        block = declare("output", "Load", kind="value_block", dimensions=[4])
        for number, (old, new) in enumerate(((table, block), (block, table))):
            alone = version(tree, f"1.{number}", pump(old))
            root = self.whole(tree, f"2.{number}", pump(new), point_counts=counts)
            for sides in ((alone, root), (root, alone)):
                _, found = report(capsys, "compare", *sides)
                assert [(one["check"], one["notes"]) for one in found] == [
                    ("changed-interface", [])
                ]


class TestWhatOnlyTheProducerDecides:
    """An input of a component read alone states no initial value, section or raster, no
    presentation in the a2l that counts, and no producer: each is the producing component's to
    say, whom the baseline did not show. The project the component is taken into does show it, and
    what it says there is no change of the object."""

    PLACED: ClassVar[dict[str, Any]] = {
        "section": ".fast",
        "raster": "10ms",
        "a2l": {"format": "%8.2"},
    }

    def taken_in(self, tree: Path, reader: dict[str, Any], producer: dict[str, Any]) -> Path:
        """The project that lists the component and the producer of what it reads."""
        write_tree(
            tree / "2.0",
            {
                "p.ddd.json": project(
                    "Pump", "pump.ddd.json", "engine.ddd.json", "s.ddd.json", "r.ddd.json"
                ),
                "pump.ddd.json": reader,
                "engine.ddd.json": component("Engine", producer),
                "s.ddd.json": {
                    "sections": [{"section": ".fast", "access": "read-write", "alignment": 4}]
                },
                "r.ddd.json": {"rasters": [{"raster": "10ms", "event": 1, "cycle": "10ms"}]},
            },
        )
        return tree / "2.0" / "p.ddd.json"

    REC_T: ClassVar[list[dict[str, Any]]] = [struct_type("Rec_t", value_member("x"))]
    SHAPES: ClassVar[dict[str, dict[str, Any]]] = {
        "plain": {"init": 7, **PLACED},
        "structured": {"typename": "Rec_t", "section": ".fast", "raster": "10ms"},
    }

    @pytest.mark.parametrize("shape", sorted(SHAPES))
    def test_none_of_it_is_told_of_an_input(
        self, tree: Path, capsys: pytest.CaptureFixture[str], shape: str
    ) -> None:
        decided = self.SHAPES[shape]
        typed = {key: value for key, value in decided.items() if key == "typename"}
        reader = pump(declare("input", "Load", **typed), types=self.REC_T)
        old = version(tree, "1.0", reader)
        root = self.taken_in(tree, reader, declare("output", "Load", **decided))
        for arguments in (
            ["compare", old, root],
            ["check", root, "--baseline", old],
            ["check", root, "--standalone", "--baseline", old],
        ):
            assert report(capsys, *arguments, "--strict") == (EXIT_OK, []), arguments

    @pytest.mark.parametrize("shape", ["plain", "structured"])
    @pytest.mark.parametrize(
        ("asked", "decided", "told"),
        [
            pytest.param({}, {"export": False}, None, id="nobody the baseline shows asked for it"),
            pytest.param({"export": False}, {"export": True}, None, id="another one asks for it"),
            pytest.param({"export": False}, {}, None, id="the component wants it out no more"),
            pytest.param(
                {"export": True}, {"export": False}, "export: true -> false", id="none asks now"
            ),
            pytest.param({"export": True}, {"export": True}, None, id="another one asks as well"),
        ],
    )
    def test_whether_the_a2l_carries_an_input_is_told_where_the_component_asked_for_it(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        shape: str,
        asked: dict[str, Any],
        decided: dict[str, Any],
        told: str | None,
    ) -> None:
        """Any component may ask for an object in the a2l and one is enough, so a component that
        asked had it there whatever the others said, and one that did not cannot tell."""
        typed = {"typename": "Rec_t"} if shape == "structured" else {}
        old = version(
            tree, "1.0", pump(declare("input", "Load", a2l=asked, **typed), types=self.REC_T)
        )
        reader = pump(declare("input", "Load", **typed), types=self.REC_T)
        root = self.taken_in(tree, reader, declare("output", "Load", a2l=decided, **typed))
        name = "Load.x" if shape == "structured" else "Load"
        expected = (
            [("changed-a2l", "warning", f"'{name}': the a2l entry changed ({told})")]
            if told
            else []
        )
        for arguments in (["compare", old, root], ["check", root, "--baseline", old]):
            assert said(report(capsys, *arguments)[1]) == expected

    def test_one_component_that_asked_for_an_input_in_the_a2l_is_enough(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The project a supplier hands over lists two readers, and one of them had asked."""
        load, asking = (declare("input", "Load", a2l=one) for one in ({}, {"export": True}))
        files = {
            "p.ddd.json": project("P", "*.ddd.json"),
            "a.ddd.json": component("A", load),
            "b.ddd.json": component("B", asking),
        }
        write_tree(tree / "1.0", files)
        engine = component("Engine", declare("output", "Load", a2l={"export": False}))
        write_tree(
            tree / "2.0", {**files, "b.ddd.json": component("B", load), "e.ddd.json": engine}
        )
        _, found = gate(capsys, tree / "1.0" / "p.ddd.json", tree / "2.0" / "p.ddd.json")
        assert [one[2] for one in said(found)] == [
            "'Load': the a2l entry changed (export: true -> false)"
        ]

    def test_that_the_a2l_carries_an_input_now_is_no_change(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """One of two readers asked for it, and names a type that the run was not given, so the
        dictionary has the answer of the other alone. The project gives the type, and has both."""
        declined = component("A", declare("input", "Load", a2l={"export": False}))
        asked = component("B", declare("input", "Load", typename="Load_t", a2l={"export": True}))
        readers = {"a.ddd.json": declined, "b.ddd.json": asked}
        write_tree(tree / "1.0", {**readers, "p.ddd.json": project("P", *readers)})
        whole = {
            **readers,
            "e.ddd.json": component("E", declare("output", "Load", a2l={"export": False})),
            "t.ddd.json": {"types": [scalar_type("Load_t", "uint8")]},
        }
        write_tree(tree / "2.0", {**whole, "p.ddd.json": project("P", *whole)})
        old, new = (tree / name / "p.ddd.json" for name in ("1.0", "2.0"))
        assert gate(capsys, old, new, "-W", "incomplete-project=ignore") == (EXIT_OK, [])

    def test_a_reader_that_wants_an_input_out_of_the_a2l_did_not_ask_for_it(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """It names a type that the run was not given, so the dictionary has the word of the other
        reader alone, who says nothing, and carries the input. Nobody asked for it there."""
        silent = component("A", declare("input", "Load"))
        declined = component(
            "B", declare("input", "Load", typename="Load_t", a2l={"export": False})
        )
        readers = {"a.ddd.json": silent, "b.ddd.json": declined}
        write_tree(tree / "1.0", {**readers, "p.ddd.json": project("P", *readers)})
        whole = {
            **readers,
            "e.ddd.json": component("E", declare("output", "Load")),
            "t.ddd.json": {"types": [scalar_type("Load_t", "uint8")]},
        }
        write_tree(tree / "2.0", {**whole, "p.ddd.json": project("P", *whole)})
        old, new = (tree / name / "p.ddd.json" for name in ("1.0", "2.0"))
        assert gate(capsys, old, new, "-W", "incomplete-project=ignore") == (EXIT_OK, [])

    def test_how_the_a2l_shows_a_plain_input_is_never_told(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The format and the name shown are taken from the producer alone, so what the reader
        said of them reached nothing; what it asked of the entry is told without them."""
        shown = {"format": "%8.2", "display_identifier": "Shown"}
        for asked, expected in (
            ({}, []),
            ({"export": True}, ["'Load': the a2l entry changed (export: true -> false)"]),
        ):
            old = version(tree, "1.0", pump(declare("input", "Load", a2l={**shown, **asked})))
            producer = declare("output", "Load", a2l={"format": "%6.1", "export": False})
            root = self.taken_in(tree, pump(declare("input", "Load")), producer)
            _, found = report(capsys, "compare", old, root)
            assert [one[2] for one in said(found)] == expected

    def test_what_the_type_says_of_a_member_is_told(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The entry of a member is its type's to state, which came with the component's file. It
        is told whether or not the producer keeps the variable out of the a2l, and that this takes
        its members out is not."""

        def reader(**entry: Any) -> dict[str, Any]:
            typed = struct_type("Rec_t", value_member("x", a2l=entry), value_member("y"))
            return pump(declare("input", "Load", typename="Rec_t"), types=[typed])

        old = version(tree, "1.0", reader(format="%6.2"))
        for entry, decided, change in (
            ({"format": "%6.2", "export": False}, {}, "export: true -> false"),
            ({"format": "%8.4"}, {}, "format: '%6.2' -> '%8.4'"),
            ({"format": "%8.4"}, {"export": False}, "format: '%6.2' -> '%8.4'"),
            (
                {"format": "%6.2", "display_identifier": "X"},
                {},
                "display_identifier: none -> 'X'",
            ),
        ):
            producer = declare("output", "Load", typename="Rec_t", a2l=decided)
            root = self.taken_in(tree, reader(**entry), producer)
            _, found = report(capsys, "compare", old, root)
            assert said(found) == [
                ("changed-a2l", "warning", f"'Load.x': the a2l entry changed ({change})")
            ]

    def test_the_members_of_a_variable_that_an_edited_dictionary_does_not_list(
        self, tree: Path
    ) -> None:
        """Whether the a2l carries the variable is then said by its members alone, and what they
        say is compared."""
        typed = {"typename": "Rec_t"}
        reader = pump(declare("input", "Load", **typed), types=self.REC_T)
        alone = resolved(version(tree, "1.0", reader))
        for decided, told in (({}, []), ({"export": False}, ["changed-a2l"])):
            producer = declare("output", "Load", a2l=decided, **typed)
            _, held = resolved(self.taken_in(tree, reader, producer))
            bag = DiagnosticBag()
            compare(
                alone[1],
                held.model_copy(update={"instances": ()}),
                bag,
                baseline_alone=True,
                baseline_unshown=unshown(*alone, alone=True),
            )
            assert [found.check for found in bag] == told

    def test_what_every_declaration_states_is_told(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The volatility and the limits are the reader's to state as well, so a change of either
        is one, and beside it nothing is said of what the producer decides."""
        limits = {"min": 0, "max": 100}
        old = version(tree, "1.0", pump(declare("input", "Load", volatile=True, limits=limits)))
        now = {"volatile": False, "limits": {"min": 0, "max": 200}}
        producer = declare("output", "Load", init=7, **self.PLACED, **now)
        root = self.taken_in(tree, pump(declare("input", "Load", **now)), producer)
        _, found = report(capsys, "compare", old, root)
        assert said(found) == [
            ("changed-storage", "warning", "'Load': volatile: false != true"),
            (
                "widened-limits",
                "warning",
                "'Load': limits widened from [0, 100] to [0, 200], read by Pump",
            ),
        ]

    def test_the_entry_of_a_reader_is_told_where_nobody_produces_the_object(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A project that lives with nobody producing it presents the object in the a2l as its
        reader does, so an entry that differs from the one of before did change."""
        old = version(tree, "1.0", pump(declare("input", "Load", a2l={"format": "%8.2"})))
        new = version(tree, "2.0", pump(declare("input", "Load", a2l={"format": "%6.1"})))
        relaxed = ["-W", "missing-producer=ignore"]
        _, found = report(capsys, "compare", old, small(new), *relaxed)
        assert said(found) == [
            (
                "changed-a2l",
                "warning",
                "'Load': the a2l entry changed (format: '%8.2' -> '%6.1')",
            )
        ]

    def test_the_project_shows_it_of_an_input_the_component_stopped_reading_too(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The component is there and does not produce it, so another one does, as before."""
        old = version(tree, "1.0", pump(SPEED, declare("input", "Load")))
        root = self.taken_in(tree, pump(SPEED), declare("output", "Load", init=7))
        for arguments in (
            ["compare", old, root],
            ["check", root, "--baseline", old],
            ["check", root, "--standalone", "--baseline", old],
        ):
            assert report(capsys, *arguments) == (EXIT_OK, []), arguments

    def test_a_producer_that_arrived_in_a_whole_project_is_told(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The baseline shows the whole project, where nobody produced the object and the project
        lived with it, so the producer and what it decides are new."""
        reader = pump(declare("input", "Load"))
        old = small(version(tree, "1.0", reader))
        root = self.taken_in(
            tree, reader, declare("output", "Load", init=7, a2l={"format": "%8.2"})
        )
        _, found = report(capsys, "compare", old, root, "-W", "missing-producer=ignore")
        assert [one["check"] for one in found] == [
            "changed-storage",
            "changed-owner",
            "changed-a2l",
        ]

    def test_an_output_keeps_every_one_of_them(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The component decided these of what it produces, and its file said so."""
        old = version(tree, "1.0", pump(declare("output", "Load", init=5)))
        reader = component("Engine", declare("input", "Load"))
        write_tree(
            tree / "2.0",
            {
                "p.ddd.json": project("Pump", "pump.ddd.json", "engine.ddd.json"),
                "pump.ddd.json": pump(declare("output", "Load", init=7, a2l={"format": "%8.2"})),
                "engine.ddd.json": reader,
            },
        )
        _, found = report(capsys, "compare", old, tree / "2.0" / "p.ddd.json")
        assert [one["check"] for one in found] == ["changed-storage", "changed-a2l"]

    def test_an_output_that_another_component_produces_now_is_told(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The component produced it and its file said what it decided, so that another one does
        now, and decides otherwise, is a change of what was delivered."""
        old = version(tree, "1.0", pump(declare("output", "Load", init=5)))
        root = self.taken_in(
            tree,
            pump(declare("input", "Load")),
            declare("output", "Load", init=7, a2l={"format": "%8.2"}),
        )
        _, found = report(capsys, "compare", old, root)
        assert [one["check"] for one in found] == [
            "changed-storage",
            "changed-owner",
            "changed-a2l",
        ]

    def test_a_component_that_now_produces_what_it_read_is_told(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The baseline shows the component reading the object, so somebody else produced it: that
        the component does so now is a change the supplier made, and so is each thing it now
        decides, in its next file as in the project that takes it in."""
        old = version(tree, "1.0", pump(declare("input", "Load")))
        new = version(tree, "1.1", pump(declare("output", "Load", init=7, a2l={"format": "%8.2"})))
        told = ["changed-storage", "changed-owner", "changed-a2l"]
        _, found = gate(capsys, old, new)
        assert [one["check"] for one in found] == told
        _, found = report(capsys, "compare", old, small(new))
        assert [one["check"] for one in found] == told

    def test_a_component_that_took_another_name_as_well_is_told(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The component that read the object is not there by its name, so the producer may be that
        one under another, in its next file as in the project that takes it in."""
        old = version(tree, "1.0", pump(declare("input", "Load")))
        renamed = component("Pump2", declare("output", "Load", init=7, a2l={"format": "%8.2"}))
        new = version(tree, "1.1", renamed)
        told = ["changed-storage", "changed-owner", "changed-a2l"]
        _, found = gate(capsys, old, new)
        assert [one["check"] for one in found] == ["project-mismatch", *told]
        _, found = report(capsys, "compare", old, small(new))
        assert [one["check"] for one in found] == told

    @pytest.mark.parametrize("name", ["B", "B2"])
    @pytest.mark.parametrize("stated", ["input", "output"])
    def test_a_component_listed_beside_the_reader_that_now_produces_it_is_told(
        self, tree: Path, capsys: pytest.CaptureFixture[str], name: str, stated: str
    ) -> None:
        """The baseline lists the other one, whether it read the object or had nothing to do with
        it, so it shows that this one did not produce it. Under another name it is not there, and
        may be the producer."""
        reads = declare("input", "Load")
        files = {"p.ddd.json": project("P", "a.ddd.json", "b.ddd.json")}
        before = reads if stated == "input" else declare("output", "Volume")
        write_tree(
            tree,
            {
                f"{number}/{file}": document
                for number, second in (
                    ("1", component("B", before)),
                    ("2", component(name, declare("output", "Load", init=7))),
                )
                for file, document in {
                    **files,
                    "a.ddd.json": component("A", reads),
                    "b.ddd.json": second,
                }.items()
            },
        )
        _, found = gate(capsys, tree / "1" / "p.ddd.json", tree / "2" / "p.ddd.json")
        told = [one["check"] for one in found if "'Load'" in one["message"]]
        assert told == ["changed-storage", "changed-owner"]


def resolved(file: Path) -> tuple[Workspace, DataDictionary]:
    """One file read alone: what was loaded, and the dictionary made of it."""
    bag = DiagnosticBag(SeverityPolicy(standalone=True))
    workspace = load_workspace(file, bag)
    assert workspace is not None, messages(bag)
    return workspace, analyze(workspace, bag)


def lacking(file: Path) -> tuple[LeftOut, ...]:
    """The variables that one file read alone declares and its dictionary does not hold."""
    return unshown(*resolved(file), alone=True).left_out


class TestTheWalkOverWhatADeclarationNeeds:
    """What a declaration needs may lie several names away, through types nested in types and
    through an axis to the measurement indexing it. The walk ends whatever the files hold, a chain
    that closes on itself among them."""

    def test_types_that_nest_each_other(self, tree: Path) -> None:
        ring = [
            struct_type("A_t", value_member("b", typename="B_t")),
            struct_type(
                "B_t", value_member("a", typename="A_t"), value_member("c", typename="Gone_t")
            ),
        ]
        file = version(tree, "1.0", pump(declare("output", "X", typename="A_t"), types=ring))
        (left,) = lacking(file)
        assert left.needs == (("type", "Gone_t"),)

    def test_tables_that_name_each_other(self, tree: Path) -> None:
        """Each is refused for naming a curve as its axis, and lacks no file."""
        ring = [
            declare("output", "A", kind="curve", axis="B"),
            declare("output", "B", kind="curve", axis="A"),
        ]
        left = lacking(version(tree, "1.0", pump(*ring)))
        assert [(one.name, one.needs) for one in left] == [("A", ()), ("B", ())]

    def test_a_chain_of_types_as_long_as_a_file_may_write_it(self, tree: Path) -> None:
        chain = [
            struct_type(f"T{n}_t", value_member("next", typename=f"T{n + 1}_t"))
            for n in range(3000)
        ]
        file = version(tree, "1.0", pump(declare("output", "X", typename="T0_t"), types=chain))
        (left,) = lacking(file)
        assert left.needs == (("type", "T3000_t"),)

    def test_a_scalar_and_an_external_type_nest_nothing(self, tree: Path) -> None:
        declared = [scalar_type("Raw_t"), {"type": "external", "name": "Ha_t", "header": "ha.h"}]
        interface = [
            declare("output", "Raw", typename="Raw_t"),
            declare("output", "Bus", typename="Bus_t"),
        ]
        bus = struct_type("Bus_t", value_member("h", typename="Ha_t"), value_member("x"))
        file = version(tree, "1.0", pump(*interface, types=[*declared, bus]))
        assert lacking(file) == ()

    def test_the_declaration_of_the_producer_decides(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The dictionary holds an object as its producer declares it, so the variable is left out
        for what that declaration lacks, whatever its readers name; and it is held where only a
        reader's declaration lacks something."""
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json", "c.ddd.json"),
                "c.ddd.json": {"constants": [{"name": "N", "value": 4}]},
                "a.ddd.json": component(
                    "A",
                    declare("output", "X", dimensions=["N_GONE"]),
                    declare("output", "Y", dimensions=["N"]),
                ),
                "b.ddd.json": component(
                    "B",
                    declare("input", "X", dimensions=["N"]),
                    declare("input", "Y", dimensions=["N_GONE"]),
                ),
            },
        )
        assert lacking(tree / "p.ddd.json") == (
            LeftOut(
                "X", None, ObjectKind.MEASUREMENT, "A", ("B",), False, (("constant", "N_GONE"),)
            ),
        )

    def test_what_only_a_reader_of_its_axis_names_is_no_need_of_a_curve(self, tree: Path) -> None:
        """The axis is its producer's, and that is where the walk goes on from the curve."""
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json", "c.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Torque", kind="curve", axis="Load")
                ),
                "b.ddd.json": component("B", declare("output", "Load", kind="axis", size="N_GONE")),
                "c.ddd.json": component(
                    "C", declare("input", "Load", kind="axis", size=4, typename="Gone_t")
                ),
            },
        )
        needs = (("constant", "N_GONE"),)
        assert {one.name: one.needs for one in lacking(tree / "p.ddd.json")} == {
            "Torque": needs,
            "Load": needs,
        }

    def test_every_reader_decides_where_nobody_produces_it(self, tree: Path) -> None:
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "b.ddd.json", "a.ddd.json"),
                "a.ddd.json": component("A", declare("input", "X", dimensions=["N_A"])),
                "b.ddd.json": component("B", declare("input", "X", dimensions=["N_B"])),
            },
        )
        (left,) = lacking(tree / "p.ddd.json")
        assert (left.owner, left.consumers) == (None, ("A", "B"))
        assert left.needs == (("constant", "N_B"), ("constant", "N_A"))

    def test_a_reader_that_resolves_is_enough(self, tree: Path) -> None:
        """Nobody produces the three variables, and of each one reader's declaration resolves: the
        dictionary holds them, so none is left out, whatever the other reader's lacks. Nor is that
        a need of a map over one of them, which is left out for its other axis."""
        rec = struct_type("Rec_t", value_member("x"))
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("input", "X", dimensions=[4]),
                    declare("input", "Rec", typename="Rec_t"),
                    declare("input", "Load_ax", kind="axis", size=4),
                    declare("output", "Torque", kind="map", x_axis="Load_ax", y_axis="Gone_ax"),
                    types=[rec],
                ),
                "b.ddd.json": component(
                    "B",
                    declare("input", "X", dimensions=["N_GONE"]),
                    declare("input", "Rec", typename="Gone_t"),
                    declare("input", "Load_ax", kind="axis", size="N_GONE"),
                ),
            },
        )
        workspace, dictionary = resolved(tree / "p.ddd.json")
        held = [entry.name for entry in (*dictionary.objects, *dictionary.instances)]
        assert sorted(held) == ["Load_ax", "Rec", "X"]
        (left,) = unshown(workspace, dictionary, alone=True).left_out
        assert (left.name, left.needs) == ("Torque", (("axis", "Gone_ax"),))

    def test_the_local_declaration_owns_it_as_in_the_dictionary(self, tree: Path) -> None:
        """Two components produce the name, which is an error of its own; the one that declares it
        ``local`` owns it, and else the first by name."""
        for name, scopes, owner in (
            ("one", ("output", "local"), "B"),
            ("two", ("output",) * 2, "A"),
        ):
            write_tree(
                tree / name,
                {
                    "p.ddd.json": project("P", "b.ddd.json", "a.ddd.json"),
                    "a.ddd.json": component("A", temps(scopes[0])),
                    "b.ddd.json": component("B", temps(scopes[1])),
                },
            )
            (left,) = lacking(tree / name / "p.ddd.json")
            assert (left.owner, left.local) == (owner, owner == "B")
