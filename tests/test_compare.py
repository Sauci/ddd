"""Tests for comparing two deliveries: can the candidate replace the baseline?"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path
from typing import Any, ClassVar, Final

import pytest

from conftest import (
    DEMO,
    bits_member,
    checks,
    component,
    declare,
    messages,
    project,
    render_files,
    scalar_type,
    struct_type,
    types,
    value_member,
    write_tree,
)
from ddd.analysis import analyze
from ddd.cli import EXIT_FINDINGS, EXIT_OK, _build_parser, main
from ddd.compare import compare, renames
from ddd.diagnostics import DiagnosticBag, Severity, SeverityPolicy
from ddd.ir import (
    DataDictionary,
    ResolvedInstance,
    ResolvedLeaf,
    ResolvedMember,
    ResolvedObject,
    ResolvedStruct,
)
from ddd.loading import load_workspace
from ddd.models import Datatype, IdentityConversion, Limits, ObjectKind


def resolve(base: Path, root: str) -> DataDictionary:
    bag = DiagnosticBag()
    workspace = load_workspace(base / root, bag)
    assert workspace is not None, messages(bag)
    return analyze(workspace, bag)


def one_component(base: Path, name: str, *declarations: dict[str, Any]) -> DataDictionary:
    """Resolve a single component project into a dictionary."""
    write_tree(
        base,
        {
            f"{name}.ddd.json": project("P", f"{name}-a.ddd.json"),
            f"{name}-a.ddd.json": component("A", *declarations),
        },
    )
    return resolve(base, f"{name}.ddd.json")


def delivered(
    base: Path,
    name: str,
    *structures: dict[str, Any],
    vocabulary: dict[str, Any] | None = None,
    **interfaces: list[dict[str, Any]],
) -> DataDictionary:
    """One delivery of project ``P``: these structures, a file for each key of ``vocabulary``
    holding what is declared under it, and a component for each further keyword, holding the
    declarations given for it."""
    files: dict[str, Any] = {
        f"{name}-{owner}.ddd.json": component(owner, *declarations)
        for owner, declarations in interfaces.items()
    }
    if structures:
        files[f"{name}-types.ddd.json"] = types(*structures)
    for kind, entries in (vocabulary or {}).items():
        files[f"{name}-{kind}.ddd.json"] = {kind: entries}
    write_tree(base, {f"{name}.ddd.json": project("P", *files), **files})
    return resolve(base, f"{name}.ddd.json")


def one_component_measuring(base: Path, name: str, raster: str) -> DataDictionary:
    """A single component project whose one measurement names a raster."""
    write_tree(
        base,
        {
            f"{name}.ddd.json": project("P", f"{name}-r.ddd.json", f"{name}-a.ddd.json"),
            f"{name}-r.ddd.json": {
                "rasters": [
                    {"raster": "1ms", "event": 0, "cycle": "1ms"},
                    {"raster": "10ms", "event": 1, "cycle": "10ms"},
                ]
            },
            f"{name}-a.ddd.json": component("A", declare("local", "X", raster=raster)),
        },
    )
    return resolve(base, f"{name}.ddd.json")


def verdict(baseline: DataDictionary, candidate: DataDictionary, *severities: str) -> DiagnosticBag:
    bag = DiagnosticBag(SeverityPolicy.from_strings(severities))
    compare(baseline, candidate, bag)
    return bag


def said(
    baseline: DataDictionary, candidate: DataDictionary, *severities: str, alone: bool = False
) -> list[str]:
    """Everything a comparison says, a line at a time and in the order it says it: each finding
    with its severity and its whole message, and its notes below it. ``alone`` is the baseline
    being a component file read on its own. The place each finding names is left out, being the
    same one for all."""
    bag = DiagnosticBag(SeverityPolicy.from_strings(severities))
    compare(baseline, candidate, bag, baseline_alone=alone)
    return [line.removeprefix("<project>: ") for line in messages(bag).splitlines()]


def ruling(base: Path, capsys: pytest.CaptureFixture[str], *arguments: str) -> tuple[int, str]:
    """Run ``ddd compare`` over the two deliveries ``one_component`` writes as ``old``/``new``.

    What a comparison is *for* is the verdict line and the exit code, and a check that only
    counts the findings cannot see either: a delivery whose findings are all warnings is a
    replacement, and the same run under ``--strict`` is not. The tests of this file that
    decide whether one delivery can stand in for another therefore go through the command.
    """
    capsys.readouterr()
    code = main(["compare", str(base / "old.ddd.json"), str(base / "new.ddd.json"), *arguments])
    return code, capsys.readouterr().err


def without_spellings(dictionary: DataDictionary) -> DataDictionary:
    """The dictionary as a format 3 dump carried it: no dimension spellings anywhere."""
    stripped = json.loads(dictionary.model_dump_json())
    stripped["format"] = 3
    for group in ("objects", "instances", "leaves"):
        for entry in stripped[group]:
            del entry["dimensions"]
    return DataDictionary.model_validate(stripped)


def dumped_at(dictionary: DataDictionary, recorded: int) -> DataDictionary:
    """The dictionary as a dump of format ``recorded`` holds it.

    A dump of format 3 spelled every dimension as its number, those of the members of a
    structure's type among them, and held no constant: each member's dimension is the number
    its constant names, and the constants and the spellings are gone. A later format keeps the
    dictionary as it is, with its number."""
    if recorded >= 4:
        return dictionary.model_copy(update={"format": recorded})
    values = {constant.name: constant.value for constant in dictionary.constants}
    older = json.loads(without_spellings(dictionary).model_dump_json())
    older["constants"] = []
    for structure in older["types"]:
        for member in structure["members"]:
            member["dimensions"] = [values.get(size, size) for size in member["dimensions"]]
    return DataDictionary.model_validate(older)


MIGRATE: Final = "; every dataset, recording and script keyed by the old spelling needs migrating"
BINDS: Final = "; a calibration dataset or a recording keyed by that spelling will bind to it"
UNREAD: Final = "; no component read it, but a calibration dataset or an external tool still might"
"""How three findings end, said once here so that a test holds a report to every word of it."""

ONE: Final = "aaaaaaaaaaaa"
OTHER: Final = "bbbbbbbbbbbb"
"""Two identities, told apart at a glance."""


class TestBreakingChanges:
    def test_an_identical_delivery_is_a_drop_in_replacement(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "X", "uint16", init=1))
        new = one_component(tree, "new", declare("local", "X", "uint16", init=1))
        bag = verdict(old, new)
        assert checks(bag) == []
        assert not bag.has_errors

    def test_a_rescaled_conversion_is_breaking(self, tree: Path) -> None:
        """The failure that compiles, links, runs and reports wrong numbers."""
        old = one_component(
            tree, "old", declare("local", "X", "uint16", unit="Hz", conversion={"factor": 0.25})
        )
        new = one_component(
            tree, "new", declare("local", "X", "uint16", unit="Hz", conversion={"factor": 0.5})
        )
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"]
        assert "conversion: linear(factor=0.5" in messages(bag)
        assert bag.has_errors

    def test_an_enumerator_description_edit_is_no_finding_at_all(self, tree: Path) -> None:
        """Descriptions are not compared, an enumerator's free text included.

        The live checks already ignore it - ``enum-conflict`` compares the ordered name and
        value pairs - so a delivery that only documents an enumerator has to compare clean
        as well, instead of failing as ``changed-interface`` over identical generated code.
        """
        old = one_component(
            tree, "old", declare("local", "X", "uint8", conversion=self.enum(("M_OFF", 0, "")))
        )
        new = one_component(
            tree,
            "new",
            declare("local", "X", "uint8", conversion=self.enum(("M_OFF", 0, "switched off"))),
        )
        assert checks(verdict(old, new)) == []

    @pytest.mark.parametrize(
        ("was", "now", "spelled"),
        [
            # A reordering moves every enumerator of the generated typedef.
            (
                [("M_OFF", 0, ""), ("M_ON", 1, "")],
                [("M_ON", 1, ""), ("M_OFF", 0, "")],
                "enum(Mode_t: M_ON=1, M_OFF=0) != enum(Mode_t: M_OFF=0, M_ON=1)",
            ),
            # A revalued enumerator falsifies every archived reading of the state.
            (
                [("M_OFF", 0, "")],
                [("M_OFF", 1, "")],
                "enum(Mode_t: M_OFF=1) != enum(Mode_t: M_OFF=0)",
            ),
        ],
    )
    def test_enumerator_order_and_values_still_break(
        self,
        tree: Path,
        was: list[tuple[str, int, str]],
        now: list[tuple[str, int, str]],
        spelled: str,
    ) -> None:
        """The finding spells the enumerators out: a delivery comparison has no
        ``enum-conflict`` to leave them to, and ``enum(Mode_t) != enum(Mode_t)`` said nothing."""
        old = one_component(tree, "old", declare("local", "X", "uint8", conversion=self.enum(*was)))
        new = one_component(tree, "new", declare("local", "X", "uint8", conversion=self.enum(*now)))
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"]
        assert f"conversion: {spelled}" in messages(bag)

    def test_the_order_of_the_includes_can_change_an_enum_under_every_reader(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``Pump`` and ``Panel`` state ``Mode_t`` differently and the project relaxes the check, so
        the types header carries the copy of the one included first. Included the other way round,
        ``M_ON`` goes from 2 to 1 under every reader, with no declaration touched."""
        write_tree(
            tree,
            {
                "old.ddd.json": project("P", "pump.ddd.json", "panel.ddd.json"),
                "new.ddd.json": project("P", "panel.ddd.json", "pump.ddd.json"),
                "pump.ddd.json": component(
                    "Pump", declare("local", "Zmode", conversion=self.enum(("M_ON", 2, "")))
                ),
                "panel.ddd.json": component(
                    "Panel", declare("local", "Amode", conversion=self.enum(("M_ON", 1, "")))
                ),
            },
        )
        code, report = ruling(tree, capsys, "-W", "enum-conflict=ignore")
        assert (code, "cannot replace" in report) == (EXIT_FINDINGS, True), report
        old, new = (resolve(tree, f"{name}.ddd.json") for name in ("old", "new"))
        assert said(old, new) == [
            f"error[changed-interface]: '{name}' is not the same object any more (conversion: "
            f"enum(Mode_t: M_ON=1) != enum(Mode_t: M_ON=2))"
            for name in ("Amode", "Zmode")
        ]

    @staticmethod
    def enum(*enumerators: tuple[str, int, str]) -> dict[str, Any]:
        return {
            "kind": "enum",
            "name": "Mode_t",
            "enumerators": [
                {"name": name, "value": value, "description": description}
                for name, value, description in enumerators
            ],
        }

    @pytest.mark.parametrize(
        ("field", "was", "now"),
        [
            ("datatype", "uint16", "uint32"),
            ("datatype", "sint32", "sint16"),
            ("unit", "Hz", "V"),
        ],
    )
    def test_widening_and_narrowing_are_both_breaking(
        self, tree: Path, field: str, was: str, now: str
    ) -> None:
        old = one_component(tree, "old", declare("local", "X", **{field: was}))
        new = one_component(tree, "new", declare("local", "X", **{field: now}))
        assert checks(verdict(old, new)) == ["changed-interface"]

    def test_a_removed_object_nobody_read_is_a_warning(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "X"), declare("local", "Y"))
        new = one_component(tree, "new", declare("local", "Y"))
        bag = verdict(old, new)
        assert checks(bag) == ["removed-unused-object"]
        assert "no component read it" in messages(bag)
        assert not bag.has_errors

    def test_a_removed_object_with_consumers_is_an_error(self, tree: Path) -> None:
        write_tree(
            tree,
            {
                "old.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X")),
                "b.ddd.json": component("B", declare("input", "X")),
                "new.ddd.json": project("P", "c.ddd.json"),
                "c.ddd.json": component("C", declare("local", "Z")),
            },
        )
        report = verdict(resolve(tree, "old.ddd.json"), resolve(tree, "new.ddd.json"))
        (removed,) = (finding for finding in report if finding.check == "removed-object")
        assert removed.severity is Severity.ERROR
        assert "was read by B" in removed.message

    def test_an_object_turning_local_is_breaking(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("output", "X"))
        new = one_component(tree, "new", declare("local", "X"))
        bag = verdict(old, new)
        assert "changed-interface" in checks(bag)
        assert "local: true != false" in messages(bag)

    def test_a_curve_pointed_at_another_axis_is_breaking(self, tree: Path) -> None:
        """The values stay, the break points move: every interpolated result changes."""
        old = one_component(
            tree,
            "old",
            declare("local", "Ax", "uint16", kind="axis", size=3),
            declare("local", "Ay", "uint16", kind="axis", size=3),
            declare("local", "C", "uint8", kind="curve", axis="Ax"),
        )
        new = one_component(
            tree,
            "new",
            declare("local", "Ax", "uint16", kind="axis", size=3),
            declare("local", "Ay", "uint16", kind="axis", size=3),
            declare("local", "C", "uint8", kind="curve", axis="Ay"),
        )
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"]
        assert "references: axis=Ay != axis=Ax" in messages(bag)

    def test_gaining_a_reference_is_reported_against_none(self, tree: Path) -> None:
        old = one_component(
            tree,
            "old",
            declare("local", "In", "uint16"),
            declare("local", "Ax", "uint16", kind="axis", size=3),
        )
        new = one_component(
            tree,
            "new",
            declare("local", "In", "uint16"),
            declare("local", "Ax", "uint16", kind="axis", size=3, input="In"),
        )
        assert "references: input=In != none" in messages(verdict(old, new))

    def test_a_kind_change_is_breaking(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "X", "uint16"))
        new = one_component(tree, "new", declare("local", "X", "uint16", kind="parameter"))
        assert "changed-interface" in checks(verdict(old, new))

    def test_bytes_becoming_text_is_breaking(self, tree: Path) -> None:
        """A consumer reading numbers is handed characters: a changed conversion, as written."""
        old = one_component(
            tree,
            "old",
            declare("local", "Label", "uint8", kind="value_block", dimensions=[16], conversion={}),
        )
        new = one_component(
            tree,
            "new",
            declare(
                "local",
                "Label",
                "uint8",
                kind="value_block",
                dimensions=[16],
                conversion={"kind": "string"},
            ),
        )
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"]
        assert "conversion: string != identity" in messages(bag)
        assert bag.has_errors

    def test_two_deliveries_of_one_string_compare_clean(self, tree: Path) -> None:
        string = declare(
            "local",
            "Label",
            "uint8",
            kind="value_block",
            dimensions=[16],
            conversion={"kind": "string"},
            init="V1.2",
        )
        assert (
            checks(verdict(one_component(tree, "old", string), one_component(tree, "new", string)))
            == []
        )


class TestAnArchiveRecordingAnObjectsOwnEnumerators:
    """Up to format 10 an object under an enum was recorded with the enumerators its own declaration
    states, where the types header of that delivery, and the dictionary's ``enums``, had those of
    the enum's first declaration.

    A reader was built with the header, so such an archive is read by its ``enums``. Read by what
    stands at the object, a value the header changed was no finding where the object's declaration
    had stated the new one all along, and a delivery that changed nothing was refused.
    """

    def delivery(self, base: Path, name: str, *, first: int, own: int) -> None:
        """``Mode_t``, which nobody names, states ``M_ON`` as ``first``, and is the enum's first
        declaration. ``Vb``, which ``R`` reads, and the member of ``Zone`` state it as ``own``."""
        conversion = self.mode(own)
        write_tree(
            base,
            {
                f"{name}.ddd.json": project("P", *(f"{name}-{part}.ddd.json" for part in "tbr")),
                f"{name}-t.ddd.json": types(
                    scalar_type("Mode_t", "uint8", conversion=self.mode(first)),
                    struct_type("Zone_t", value_member("mode", "uint8", conversion=conversion)),
                ),
                f"{name}-b.ddd.json": component(
                    "B",
                    declare("output", "Vb", conversion=conversion),
                    declare("local", "Zone", typename="Zone_t"),
                ),
                f"{name}-r.ddd.json": component("R", declare("input", "Vb", conversion=conversion)),
            },
        )

    @staticmethod
    def mode(on: int) -> dict[str, Any]:
        return {"kind": "enum", "name": "Mode_e", "enumerators": {"M_OFF": 0, "M_ON": on}}

    def archive(self, base: Path, *, first: int, own: int) -> dict[str, Any]:
        """That delivery as 0.11.0 dumped it, in format 9."""
        self.delivery(base, "old", first=first, own=own)
        root, dump = str(base / "old.ddd.json"), base / "old.json"
        assert main(["dump", root, "-o", str(dump), "-W", "enum-conflict=ignore"]) == EXIT_OK
        recorded: dict[str, Any] = json.loads(dump.read_text(encoding="utf-8"))
        recorded["format"] = 9
        (enum,) = recorded["enums"]
        assert [entry["value"] for entry in enum["enumerators"]] == [0, first]
        for entry in (*recorded["objects"], *recorded["leaves"]):
            entry["conversion"]["enumerators"][1]["value"] = own
            entry["limits"] = {"min": 0, "max": own}
        return recorded

    def compared(
        self, base: Path, archive: dict[str, Any], capsys: pytest.CaptureFixture[str]
    ) -> tuple[int, list[str]]:
        """The exit code and every line of ``ddd compare`` between the archive and ``new``."""
        (base / "old.json").write_text(json.dumps(archive), encoding="utf-8")
        capsys.readouterr()
        sides = [str(base / "old.json"), str(base / "new.ddd.json")]
        relaxed = ["-W", "enum-conflict=ignore", "-W", "missing-id=ignore"]
        code = main(["compare", *sides, *relaxed])
        report = capsys.readouterr().err.replace(f"{base.resolve().as_posix()}/", "")
        return code, report.splitlines()

    def test_a_value_the_header_changed_is_told(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The copies are made to agree on what ``B`` had stated all along, which moves ``M_ON``
        from 1 to 2 under ``R``."""
        archive = self.archive(tree, first=1, own=2)
        self.delivery(tree, "new", first=2, own=2)
        now, was = "enum(Mode_e: M_OFF=0, M_ON=2)", "enum(Mode_e: M_OFF=0, M_ON=1)"
        told = "new.ddd.json: error[changed-interface]"
        assert self.compared(tree, archive, capsys) == (
            EXIT_FINDINGS,
            [
                f"{told}: 'Vb' is not the same object any more (conversion: {now} != {was}), read "
                "by R",
                f"{told}: 'Zone.mode' is not the same object any more (conversion: {now} != {was})",
                "2 errors",
                "new.ddd.json cannot replace old.json",
            ],
        )

    def test_a_delivery_that_changed_nothing_is_told_of_the_limits_alone(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The a2l of the archived delivery offered the span of the object's own enumerators, and
        offers that of the enum's now, which is a change."""
        archive = self.archive(tree, first=1, own=2)
        self.delivery(tree, "new", first=1, own=2)
        assert self.compared(tree, archive, capsys) == (
            EXIT_OK,
            [
                "new.ddd.json: warning[narrowed-limits]: 'Zone.mode': limits tightened from [0, 2] "
                "to [0, 1]",
                "new.ddd.json: info[narrowed-read-limits]: 'Vb': limits tightened from [0, 2] to "
                "[0, 1], read by R",
                "1 warning, 1 info",
                "new.ddd.json can replace old.json",
            ],
        )

    def test_an_enum_the_archive_does_not_list_is_the_objects_own(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """An enum stated by a scalar type alone, and that type named by a member alone. Up to
        0.8.0 the dictionary did not list it, nor did the header declare it."""

        def deliver(name: str, on: int) -> None:
            write_tree(
                tree,
                {
                    f"{name}.ddd.json": project("P", f"{name}-t.ddd.json", f"{name}-b.ddd.json"),
                    f"{name}-t.ddd.json": types(
                        scalar_type("Mode_t", "uint8", conversion=self.mode(on)),
                        struct_type("Zone_t", value_member("mode", typename="Mode_t")),
                    ),
                    f"{name}-b.ddd.json": component(
                        "B", declare("local", "Zone", typename="Zone_t")
                    ),
                },
            )

        deliver("old", 1)
        archive = json.loads(resolve(tree, "old.ddd.json").model_dump_json())
        archive |= {"format": 7, "enums": []}
        deliver("new", 1)
        assert self.compared(tree, archive, capsys) == (
            EXIT_OK,
            ["new.ddd.json can replace old.json"],
        )
        deliver("new", 2)
        now, was = "enum(Mode_e: M_OFF=0, M_ON=2)", "enum(Mode_e: M_OFF=0, M_ON=1)"
        assert self.compared(tree, archive, capsys) == (
            EXIT_FINDINGS,
            [
                "new.ddd.json: error[changed-interface]: 'Zone.mode' is not the same object any "
                f"more (conversion: {now} != {was})",
                "1 error",
                "new.ddd.json cannot replace old.json",
            ],
        )


def table(*points: tuple[float, float], interpolate: bool = True, **rest: Any) -> dict[str, Any]:
    """A table conversion as a description states it."""
    return {"interpolate": interpolate, "points": [list(point) for point in points], **rest}


class TestATableIsComparedPointByPoint:
    """A table is the numbers of its points, and each of them is what a reader of the object relies
    on. The spelling counts the points and lists none, so that a finding stays a line however many
    there are, and names the first one that moved."""

    WAS = table((0, -40), (1024, 25), (2048, 60), (4095, 150))
    SPELLED = "table(4 points, interpolate=true)"

    @pytest.mark.parametrize(
        ("now", "said"),
        [
            pytest.param(
                table((0, -40), (1024, 25), (2048, 61), (4095, 150)),
                f"{SPELLED} != {SPELLED} (first differs at points[2]: [2048, 61] != [2048, 60])",
                id="a physical value",
            ),
            pytest.param(
                table((0, -40), (1000, 25), (2048, 61), (4095, 150)),
                f"{SPELLED} != {SPELLED} (first differs at points[1]: [1000, 25] != [1024, 25])",
                id="a raw value, before another change",
            ),
            pytest.param(
                table((0, -40), (1024, 25), (2048, 60), (4095, 150), (5000, 151)),
                f"table(5 points, interpolate=true) != {SPELLED}",
                id="a point more at the end",
            ),
            pytest.param(
                table((0, -40), (512, 0.5), (1024, 25), (2048, 60), (4095, 150)),
                f"table(5 points, interpolate=true) != {SPELLED} "
                "(first differs at points[1]: [512, 0.5] != [1024, 25])",
                id="a point more among the others",
            ),
            pytest.param(
                table((0, -40), (1024, 25), (2048, 60), (4095, 150), interpolate=False),
                f"table(4 points, interpolate=false) != {SPELLED}",
                id="what lies between two points",
            ),
            pytest.param(
                table((0, -40), (1024, 25), (2048, 60), (4095, 150), default=-40),
                f"table(4 points, interpolate=true, default=-40) != {SPELLED}",
                id="a default",
            ),
            pytest.param(
                {"factor": 0.5, "offset": -40},
                f"linear(factor=0.5, offset=-40) != {SPELLED}",
                id="another kind",
            ),
        ],
    )
    def test_a_changed_table_is_breaking(self, tree: Path, now: dict[str, Any], said: str) -> None:
        old = one_component(tree, "old", declare("local", "X", "uint16", conversion=self.WAS))
        new = one_component(tree, "new", declare("local", "X", "uint16", conversion=now))
        [finding] = verdict(old, new)
        assert (finding.check, finding.severity) == ("changed-interface", Severity.ERROR)
        assert finding.message == f"'X' is not the same object any more (conversion: {said})"

    def test_the_table_of_a_member_is_told_at_the_member(self, tree: Path) -> None:
        def structured(name: str, conversion: dict[str, Any]) -> DataDictionary:
            write_tree(
                tree,
                {
                    f"{name}.ddd.json": project("P", f"{name}-t.ddd.json", f"{name}-a.ddd.json"),
                    f"{name}-t.ddd.json": types(
                        struct_type("Pair_t", value_member("v", "uint16", conversion=conversion))
                    ),
                    f"{name}-a.ddd.json": component(
                        "A", declare("local", "V", typename="Pair_t", dimensions=[2])
                    ),
                },
            )
            return resolve(tree, f"{name}.ddd.json")

        now = table((0, -40), (1024, 25), (2048, 60), (4095, 149.5))
        found = [f.message for f in verdict(structured("old", self.WAS), structured("new", now))]
        assert found == [
            f"'V[{record}].v' is not the same object any more (conversion: {self.SPELLED} != "
            f"{self.SPELLED} (first differs at points[3]: [4095, 149.5] != [4095, 150]))"
            for record in (0, 1)
        ]

    def test_a_number_spelled_otherwise_is_the_same_point(self, tree: Path) -> None:
        """``60`` and ``60.0`` are one number, as they are for two declarations of one object."""
        spelled = table((0.0, -40.0), (1024, 25.0), (2.048e3, 60), (4095, 150), default=1e2)
        stated = table((0, -40), (1024, 25), (2048, 60), (4095, 150), default=100)
        old = one_component(tree, "old", declare("local", "X", "float32", conversion=stated))
        new = one_component(tree, "new", declare("local", "X", "float32", conversion=spelled))
        assert checks(verdict(old, new)) == []

    def test_a_renamed_object_under_a_table_is_still_recognised(self, tree: Path) -> None:
        """The note about an identity that did not travel looks for the object by everything it
        states, its table among it, whichever way the table's numbers are spelled."""
        old = one_component(tree, "old", declare("local", "Was", "float32", conversion=self.WAS))
        same = table((0, -40.0), (1024, 25), (2048.0, 60), (4095, 150))
        new = one_component(tree, "new", declare("local", "Is", "float32", conversion=same))
        [removed] = (f for f in verdict(old, new) if f.check == "removed-unused-object")
        assert [note for note, _ in removed.notes] == [
            "'Is' was added with an identical interface; if that was a rename, the id did not "
            "travel with it"
        ]


class TestGradedChanges:
    def test_an_added_object_is_only_information(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "X"))
        new = one_component(tree, "new", declare("local", "X"), declare("local", "Y"))
        bag = verdict(old, new)
        assert checks(bag) == ["added-object"]
        assert not bag.has_errors

    def test_widened_limits_are_silent(self, tree: Path) -> None:
        """Every value the baseline allowed still fits, so there is nothing to report."""
        old = one_component(tree, "old", declare("local", "X", limits={"min": 10, "max": 20}))
        new = one_component(tree, "new", declare("local", "X", limits={"min": 0, "max": 30}))
        assert checks(verdict(old, new)) == []

    def test_narrowed_limits_are_a_warning(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "X", limits={"min": 0, "max": 30}))
        new = one_component(tree, "new", declare("local", "X", limits={"min": 10, "max": 20}))
        bag = verdict(old, new)
        assert checks(bag) == ["narrowed-limits"]
        assert "tightened from [0, 30] to [10, 20]" in messages(bag)
        assert not bag.has_errors

    def test_a_changed_initial_value_is_a_warning(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "X", init=1))
        new = one_component(tree, "new", declare("local", "X", init=2))
        bag = verdict(old, new)
        assert checks(bag) == ["changed-storage"]
        assert "init: 2 != 1" in messages(bag)
        assert "first differs" not in messages(bag), "two scalars name no index"

    def test_gaining_an_initial_value_is_a_warning(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "X"))
        new = one_component(tree, "new", declare("local", "X", init=1))
        bag = verdict(old, new)
        assert checks(bag) == ["changed-storage"]
        assert "init: 1 != none" in messages(bag)

    def test_a_changed_string_initial_value_is_a_warning(self, tree: Path) -> None:
        """A string init is spelled the way the file spells it, not as ``repr`` would."""
        string_block = {
            "datatype": "uint8",
            "kind": "value_block",
            "dimensions": [16],
            "conversion": {"kind": "string"},
        }
        old = one_component(tree, "old", declare("local", "X", init="V1.2", **string_block))
        new = one_component(tree, "new", declare("local", "X", init="V1.3", **string_block))
        bag = verdict(old, new)
        assert checks(bag) == ["changed-storage"]
        assert 'init: "V1.3" != "V1.2"' in messages(bag)

    def test_a_changed_raster_is_a_warning(self, tree: Path) -> None:
        """A signal moving from the 10 ms to the 1 ms event changes the a2l a calibration
        engineer works with, and invalidates nobody's code."""
        old = one_component_measuring(tree, "old", "10ms")
        new = one_component_measuring(tree, "new", "1ms")
        bag = verdict(old, new)
        assert checks(bag) == ["changed-storage"]
        assert "raster: 1ms != 10ms" in messages(bag)

    def test_a_new_producer_is_a_warning(self, tree: Path) -> None:
        write_tree(
            tree,
            {
                "old.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X")),
                "b.ddd.json": component("B", declare("input", "X")),
                "new.ddd.json": project("P", "c.ddd.json", "b.ddd.json"),
                "c.ddd.json": component("C", declare("output", "X")),
            },
        )
        report = verdict(resolve(tree, "old.ddd.json"), resolve(tree, "new.ddd.json"))
        assert checks(report) == ["changed-owner"]
        assert "produced by C instead of A" in messages(report)

    def test_a_changed_condition_is_a_warning(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "X", condition="defined(A)"))
        new = one_component(tree, "new", declare("local", "X", condition="defined(B)"))
        assert checks(verdict(old, new)) == ["changed-condition"]

    def test_a_changed_a2l_entry_is_a_warning(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "X"))
        new = one_component(tree, "new", declare("local", "X", a2l={"export": False}))
        assert checks(verdict(old, new)) == ["changed-a2l"]

    def test_stating_an_export_that_was_already_in_force_is_no_change(self, tree: Path) -> None:
        """An a2l entry is compared as it will be, not as it happens to be written.

        A baseline that leaves ``export`` out exports the object, so a delivery that spells
        out ``true`` delivers the same a2l. Comparing the records raw made that a warning, and
        one nobody can act on: the fix is to write the key the baseline did not have.
        """
        old = one_component(tree, "old", declare("local", "X"))
        new = one_component(tree, "new", declare("local", "X", a2l={"export": True}))
        assert checks(verdict(old, new)) == []

    def test_a_changed_a2l_entry_names_only_what_changed(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "X"))
        new = one_component(
            tree, "new", declare("local", "X", a2l={"export": True, "format": "%8.2"})
        )
        report = verdict(old, new)
        assert checks(report) == ["changed-a2l"]
        assert "format: none -> '%8.2'" in messages(report)
        assert "export" not in messages(report)

    def test_a_team_can_relax_any_of_it(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "X", "uint16"))
        new = one_component(tree, "new", declare("local", "X", "uint32"))
        assert checks(verdict(old, new, "changed-interface=ignore")) == []


class TestAStructuredVariableIsComparedAsAVariable:
    """A structured variable is compared as a variable, not only through its members.

    ``DataDictionary.comparable`` offers the plain objects and the leaves and never the instances,
    and two things fall between the two. What no member carries at all - the ``type``: renaming
    ``Sensor_t`` to ``Sensor2_t`` with the members untouched changes what every consumer's header
    declares and leaves every leaf identical to the byte, so a comparison of the leaves alone would
    say nothing whatsoever. And what every member carries only because the variable does -
    ``volatile``, ``section``, ``raster``, the producer, the condition: one flip of the variable's
    ``volatile`` would be one ``changed-storage`` per member.
    """

    MEMBERS: ClassVar[tuple[str, ...]] = ("count", "flags", "value")

    def delivery(
        self,
        tree: Path,
        name: str,
        *,
        type_name: str = "Sensor_t",
        owner: str = "A",
        constants: str | None = None,
        **declaration: Any,
    ) -> DataDictionary:
        members = [
            {
                "name": member,
                "member": "value",
                "datatype": "uint8",
                "conversion": {"kind": "identity"},
            }
            for member in self.MEMBERS
        ]
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project(
                    "P",
                    *([constants] if constants else []),
                    f"{name}-t.ddd.json",
                    f"{name}-s.ddd.json",
                    f"{name}-r.ddd.json",
                    f"{name}-a.ddd.json",
                ),
                f"{name}-t.ddd.json": {
                    "types": [{"type": "struct", "name": type_name, "members": members}]
                },
                f"{name}-s.ddd.json": {
                    "sections": [{"section": ".fast", "access": "read-write", "alignment": 4}]
                },
                f"{name}-r.ddd.json": {
                    "rasters": [{"raster": "10ms", "event": 0, "cycle": "10ms"}]
                },
                f"{name}-a.ddd.json": component(
                    owner, declare("local", "Inlet", typename=type_name, **declaration)
                ),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    def test_a_type_renamed_with_identical_members_is_a_changed_interface(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old", type_name="Sensor_t")
        new = self.delivery(tree, "new", type_name="Sensor2_t")
        assert [leaf.path for leaf in old.leaves] == ["Inlet.count", "Inlet.flags", "Inlet.value"]
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"]
        assert "'Inlet' is not the same object any more (type: 'Sensor2_t' != 'Sensor_t')" in (
            messages(bag)
        )
        code, report = ruling(tree, capsys)
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    @pytest.mark.parametrize(
        ("changed", "check", "spelled"),
        [
            ({"volatile": True}, "changed-storage", "'Inlet': volatile: true != false"),
            ({"section": ".fast"}, "changed-storage", "'Inlet': section: .fast != none"),
            ({"raster": "10ms"}, "changed-storage", "'Inlet': raster: 10ms != none"),
            (
                {"condition": "defined(FAST)"},
                "changed-condition",
                "'Inlet': condition none became 'defined(FAST)'",
            ),
            ({"dimensions": [2]}, "changed-interface", "'Inlet' is not the same object any more"),
        ],
    )
    def test_a_change_to_the_variable_is_reported_once_and_not_once_per_member(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        changed: dict[str, Any],
        check: str,
        spelled: str,
    ) -> None:
        """Three members, and one edit on the declaration above them: one finding."""
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", **changed)
        bag = verdict(old, new)
        assert len(self.MEMBERS) == 3
        assert [entry for entry in checks(bag) if entry == check] == [check]
        assert spelled in messages(bag)
        for member in self.MEMBERS:
            assert f"'Inlet.{member}': {check.removeprefix('changed-')}" not in messages(bag)
        # Graded as the same change on a plain object is: only a changed interface refuses.
        breaking = check == "changed-interface"
        code, report = ruling(tree, capsys)
        assert code == (EXIT_FINDINGS if breaking else EXIT_OK), report
        assert ("cannot replace" if breaking else "can replace") in report

    def test_a_kind_change_is_one_finding_at_the_variable_and_none_per_member(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """One edit of one declaration, and the declaration in every reader's header gains a
        ``const``."""
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", kind="parameter")
        assert len(self.MEMBERS) == 3
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"], messages(bag)
        assert "'Inlet' is not the same object any more (kind: parameter != measurement)" in (
            messages(bag)
        )
        for member in self.MEMBERS:
            assert f"'Inlet.{member}'" not in messages(bag)
        code, report = ruling(tree, capsys)
        assert code == EXIT_FINDINGS, report
        assert "cannot replace" in report

    @staticmethod
    def limited(
        tree: Path,
        name: str,
        top: int,
        *,
        scope: str = "output",
        type_name: str = "S_t",
        leading: tuple[dict[str, Any], ...] = (),
        **declaration: Any,
    ) -> Any:
        """``X``, of a structure whose member ``v`` is limited to 0 .. ``top``, written by ``A``
        and read by ``B``; ``scope``, ``type_name``, ``leading`` (members ahead of ``v``) and the
        rest of the declaration, which both components state, are what a test changes."""
        member = value_member("v", "uint8", limits={"min": 0, "max": top})
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project(
                    "P", f"{name}-t.ddd.json", f"{name}-a.ddd.json", f"{name}-b.ddd.json"
                ),
                f"{name}-t.ddd.json": types(struct_type(type_name, *leading, member)),
                f"{name}-a.ddd.json": component(
                    "A", declare(scope, "X", typename=type_name, **declaration)
                ),
                f"{name}-b.ddd.json": component(
                    "B", declare("input", "X", typename=type_name, **declaration)
                ),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    @pytest.mark.parametrize(
        "top", [pytest.param(200, id="widened"), pytest.param(50, id="narrowed")]
    )
    @pytest.mark.parametrize(
        ("before", "changed", "spelled"),
        [
            pytest.param({}, {"kind": "parameter"}, "kind: parameter != measurement", id="kind"),
            pytest.param(
                {"kind": "parameter"},
                {"kind": "measurement"},
                "kind: measurement != parameter",
                id="kind-to-measurement",
            ),
            pytest.param({}, {"scope": "local"}, "local: true != false", id="locality"),
            pytest.param({}, {"type_name": "T_t"}, "type: 'T_t' != 'S_t'", id="type"),
            pytest.param({"dimensions": [2]}, {"dimensions": [3]}, "shape: [3] != [2]", id="shape"),
            pytest.param(
                {},
                {"leading": (value_member("w", "uint8"),)},
                "members of S_t: w, v != v",
                id="layout",
            ),
        ],
    )
    def test_a_members_limits_are_held_back_beside_every_change_to_its_variables_interface(
        self, tree: Path, top: int, before: dict[str, Any], changed: dict[str, Any], spelled: str
    ) -> None:
        """What the variable states is compared at the variable, and the limits of its member
        that moved beside a change to its kind, whether it is local, its type, its shape or
        where its members lie are not said, as a plain object's are not beside its own changed
        interface: the interface change is the finding to act on, and graded by the kind the
        variable had, a measurement turned into calibration data would be told as a
        measurement's limits."""
        old = self.limited(tree, "old", 100, **before)
        new = self.limited(tree, "new", top, **changed)
        bag = verdict(old, new)
        assert "changed-interface" in checks(bag), messages(bag)
        assert f"'X' is not the same object any more ({spelled}), read by B" in messages(bag)
        assert not {"widened-limits", "narrowed-read-limits", "narrowed-limits"} & set(
            checks(bag)
        ), messages(bag)

    @pytest.mark.parametrize(
        "top", [pytest.param(200, id="widened"), pytest.param(50, id="narrowed")]
    )
    def test_a_members_limits_are_told_beside_a_change_to_its_variable_that_is_not_interface(
        self, tree: Path, top: int
    ) -> None:
        """A variable turned off ``volatile`` is storage, and a member's limits are said beside
        it: only an interface change takes them in."""
        old = self.limited(tree, "old", 100, volatile=True)
        new = self.limited(tree, "new", top, volatile=False)
        bag = verdict(old, new)
        assert checks(bag) == [
            "changed-storage",
            "widened-limits" if top > 100 else "narrowed-read-limits",
        ], messages(bag)

    def test_a_variable_produced_by_another_component_is_reported_once(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old", owner="A")
        new = self.delivery(tree, "new", owner="B")
        bag = verdict(old, new)
        assert checks(bag) == ["changed-owner"]
        assert "'Inlet' is now produced by B instead of A" in messages(bag)
        code, report = ruling(tree, capsys)
        assert code == EXIT_OK, report
        assert "can replace" in report

    def test_a_member_of_its_own_is_still_reported_at_the_member(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """What the variable now answers for is taken off the leaves and nothing else is."""
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new")
        wider = new.leaves[0].model_copy(update={"datatype": old.leaves[0].datatype.SINT16})
        bag = verdict(old, new.model_copy(update={"leaves": (wider, *new.leaves[1:])}))
        assert checks(bag) == ["changed-interface"]
        assert "'Inlet.count' is not the same object any more (datatype: sint16 != uint8)" in (
            messages(bag)
        )

    def test_an_older_baseline_compares_the_array_dimension_by_value(self, tree: Path) -> None:
        """An array of structures defers exactly as an array of plain objects does.

        A format 3 dump recorded no spellings at all, so against one only the values can
        disagree: adopting a declared constant for an array of two structures whose size
        stands is a clean migration, not a changed interface.
        """
        old = self.delivery(tree, "old", dimensions=[2])
        write_tree(tree, {"new-c.ddd.json": {"constants": [{"name": "N", "value": 2}]}})
        new = self.delivery(tree, "new", dimensions=["N"], constants="new-c.ddd.json")
        assert new.instances[0].spelled_shape == ("N",)
        assert checks(verdict(without_spellings(old), new)) == []

    def test_a_resized_array_against_an_older_baseline_still_reports(self, tree: Path) -> None:
        """The deference is about the spelling only; another size is a changed interface."""
        old = self.delivery(tree, "old", dimensions=[2])
        write_tree(tree, {"new-c.ddd.json": {"constants": [{"name": "N", "value": 3}]}})
        new = self.delivery(tree, "new", dimensions=["N"], constants="new-c.ddd.json")
        bag = verdict(without_spellings(old), new)
        assert "changed-interface" in checks(bag)
        assert "'Inlet' is not the same object any more (shape: [N=3] != [2])" in messages(bag)

    def test_two_identical_deliveries_of_a_structured_variable_compare_clean(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old", volatile=True, section=".fast", raster="10ms")
        new = self.delivery(tree, "new", volatile=True, section=".fast", raster="10ms")
        assert checks(verdict(old, new)) == []
        code, report = ruling(tree, capsys)
        assert code == EXIT_OK, report
        assert "can replace" in report


class TestTheLayoutOfAStructureIsInterface:
    """A structure's layout is part of what its consumers compiled against.

    Two edits move every address after them, and each is a ``changed-interface``. A member whose bit
    width changed carries the new width on its leaf, and ``bits`` is compared there: left out of
    both comparison tables, narrowing one from four to two would be reported as nothing worse than
    tightened limits, and widening it as nothing at all. A reordering touches no leaf whatsoever -
    same paths, same datatypes, same conversions, same limits - so the members themselves compare
    clean however far they have moved, and the reordering is reported once, at the variable, as the
    ``Member`` docstring published in ``ddd_types.schema.json`` and ``ddd_component.schema.json``
    says a comparison against a baseline reports it.
    """

    def member(self, name: str, **extra: Any) -> dict[str, Any]:
        return {
            "name": name,
            "member": "bits" if "bits" in extra else "value",
            "datatype": "uint16",
            "conversion": {"kind": "identity"},
            **extra,
        }

    def delivery(self, tree: Path, name: str, *members: dict[str, Any]) -> DataDictionary:
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project("P", f"{name}-t.ddd.json", f"{name}-a.ddd.json"),
                f"{name}-t.ddd.json": {
                    "types": [{"type": "struct", "name": "S_t", "members": list(members)}]
                },
                f"{name}-a.ddd.json": component("A", declare("local", "Inst", typename="S_t")),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    @pytest.mark.parametrize(
        ("was", "now", "spelled"),
        [
            # Widening moves every member after it, and was silent: the derived limits of a
            # wider field only grow, and growing limits are deliberately not reported.
            (2, 4, "bits: 4 != 2"),
            # Narrowing changes the value every reader gets out of the word, and was reported
            # as tightened limits alone - the layout change itself unmentioned.
            (4, 2, "bits: 2 != 4"),
        ],
    )
    def test_a_bitfield_of_another_width_is_a_changed_interface(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        was: int,
        now: int,
        spelled: str,
    ) -> None:
        old = self.delivery(tree, "old", self.member("a"), self.member("f", bits=was))
        new = self.delivery(tree, "new", self.member("a"), self.member("f", bits=now))
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"]
        assert spelled in messages(bag)
        assert "'Inst.f'" in messages(bag)
        code, report = ruling(tree, capsys)
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    @pytest.mark.parametrize(
        ("was", "now", "spelled"),
        [(None, 3, "bits: 3 != none"), (3, None, "bits: none != 3")],
    )
    def test_a_member_that_becomes_a_bitfield_or_stops_being_one_has_no_width_on_one_side(
        self, tree: Path, was: int | None, now: int | None, spelled: str
    ) -> None:
        """A plain member has no width, and the finding says ``none`` where it would say one."""

        def side(name: str, bits: int | None) -> DataDictionary:
            member = self.member("f") if bits is None else self.member("f", bits=bits)
            return self.delivery(tree, name, self.member("a"), member)

        bag = verdict(side("old", was), side("new", now))
        assert checks(bag) == ["changed-interface"]
        assert messages(bag) == (
            f"<project>: error[changed-interface]: 'Inst.f' is not the same object any more "
            f"({spelled})"
        )

    def test_two_members_swapped_are_reported_once_at_the_variable(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Nothing about either leaf changed, and every offset of the variable moved."""
        first, second = self.member("a", datatype="uint8"), self.member("b")
        old = self.delivery(tree, "old", first, second)
        new = self.delivery(tree, "new", second, first)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"]
        assert "'Inst' is not the same object any more (members of S_t: b, a != a, b)" in (
            messages(bag)
        )
        code, report = ruling(tree, capsys)
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    def test_a_member_appended_is_an_addition_and_not_a_reordering(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The members that stayed are where they were, so there is one thing to say."""
        old = self.delivery(tree, "old", self.member("a"))
        new = self.delivery(tree, "new", self.member("a"), self.member("b"))
        bag = verdict(old, new)
        assert checks(bag) == ["added-object"]
        assert "'Inst.b' is new" in messages(bag)
        code, report = ruling(tree, capsys)
        assert code == EXIT_OK, report
        assert "can replace" in report

    def test_an_identical_structure_compares_clean(self, tree: Path) -> None:
        members = (self.member("a", datatype="uint8"), self.member("f", bits=3))
        old = self.delivery(tree, "old", *members)
        new = self.delivery(tree, "new", *members)
        assert checks(verdict(old, new)) == []


def members_named(*names: str) -> list[dict[str, Any]]:
    """A ``value`` member of each name, all of one datatype, so that only their names and their
    order tell them apart."""
    return [value_member(name) for name in names]


def rec_t(*members: dict[str, Any]) -> dict[str, Any]:
    """``Rec_t``, the structure the variable ``Rec`` of a delivery below is."""
    return struct_type("Rec_t", *members)


IN_V = struct_type("In_t", *members_named("v"))
"""A structure of one member, for nesting."""

WITH_H = rec_t(value_member("speed"), value_member("h", typename="Ha_t"), value_member("torque"))
"""``Rec_t`` with an external member between two that hold values."""

LAYOUTS_THAT_MOVED = [
    pytest.param(
        [rec_t(*members_named("a", "b"))],
        [rec_t(*members_named("a", "b", "c"))],
        [2],
        "members of Rec_t: a, b, c != a, b",
        2,
        id="the structure of an array gained a member at its end",
    ),
    pytest.param(
        [IN_V, rec_t(value_member("inner", typename="In_t"), value_member("tail"))],
        [
            struct_type("In_t", *members_named("v", "w")),
            rec_t(value_member("inner", typename="In_t"), value_member("tail")),
        ],
        None,
        "members of Rec_t.inner: v, w != v",
        1,
        id="a nested structure gained a member",
    ),
    pytest.param(
        [IN_V, rec_t(value_member("cell", typename="In_t", dimensions=[2]), value_member("tail"))],
        [IN_V, rec_t(value_member("cell", typename="In_t", dimensions=[3]), value_member("tail"))],
        None,
        "member Rec_t.cell: structure[3] != structure[2]",
        1,
        id="a nested array of structures grew",
    ),
    pytest.param(
        [
            struct_type("In_t", *members_named("v", "w")),
            rec_t(value_member("inner", typename="In_t"), value_member("tail")),
        ],
        [
            struct_type("In2_t", *members_named("w", "v")),
            rec_t(value_member("inner", typename="In2_t"), value_member("tail")),
        ],
        None,
        "members of Rec_t.inner: w, v != v, w",
        0,
        id="a nested structure renamed and its members swapped",
    ),
    pytest.param(
        [rec_t(*members_named("speed", "torque"))],
        [rec_t(*members_named("status", "speed", "torque"))],
        None,
        "members of Rec_t: status, speed, torque != speed, torque",
        1,
        id="a member inserted ahead of the others",
    ),
    pytest.param(
        [WITH_H],
        [rec_t(value_member("speed"), value_member("h", typename="Hb_t"), value_member("torque"))],
        None,
        "member Rec_t.h: Hb_t from hb.h != Ha_t from ha.h",
        0,
        id="an external member of another type",
    ),
    pytest.param(
        [WITH_H],
        [rec_t(*members_named("speed", "torque"))],
        None,
        "members of Rec_t: speed, torque != speed, h, torque",
        0,
        id="an external member removed",
    ),
    pytest.param(
        [WITH_H],
        [
            rec_t(
                value_member("speed"),
                value_member("h", typename="Ha_t", dimensions=[4]),
                value_member("torque"),
            )
        ],
        None,
        "member Rec_t.h: Ha_t[4] from ha.h != Ha_t from ha.h",
        0,
        id="an external member given a dimension",
    ),
]
"""Each structure before and after, the dimensions of the variable, where the two layouts part
as the finding spells it, and how many leaves the candidate adds."""


class TestTheLayoutOfAStructuredVariableIsInterface:
    """What a reader compiled against the baseline finds where it looks in a structured variable.

    The comparison does not stop at the members that a structure of the same name declares on both
    sides, leaving everything else to the leaves: left to them, a member inserted ahead of the
    others would be the addition of its leaf, an ``info``, and an external member, which contributes
    no leaf, would be compared by nothing at all. Either moves every member after it. So does a
    structure nested in the variable that grew or was rearranged, a nested array of structures that
    grew, and a member added at the end of the structure of an array, which moves every element
    after the first - while every leaf still compares identical to the byte, and the delivery would
    replace its predecessor under ``--strict``.

    A structured variable has one layout, read from the dictionary's ``types``: the members of its
    structure in order, a nested structure expanded into its own whatever it is called, an external
    member by its type's name and its dimensions, and a dimension by its spelling and its value. A
    difference is a changed interface of the variable, said once there. A member added after every
    member of the structure of a single variable moves nothing such a reader reads, and stays the
    addition of its leaves.
    """

    EXTERNAL: ClassVar[tuple[dict[str, Any], ...]] = (
        {"type": "external", "name": "Ha_t", "header": "ha.h"},
        {"type": "external", "name": "Hb_t", "header": "hb.h"},
    )

    def delivery(
        self,
        tree: Path,
        name: str,
        *structures: dict[str, Any],
        typename: str = "Rec_t",
        dimensions: list[int | str] | None = None,
        constants: dict[str, int] | None = None,
        externals: tuple[dict[str, Any], ...] | None = None,
    ) -> DataDictionary:
        """``Rec``, written by ``A`` and read by ``B``, beside these structures and constants."""
        shape = {} if dimensions is None else {"dimensions": dimensions}
        named = [] if constants is None else [f"{name}-c.ddd.json"]
        declared = [{"name": key, "value": value} for key, value in (constants or {}).items()]
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project(
                    "P", *named, f"{name}-t.ddd.json", f"{name}-a.ddd.json", f"{name}-b.ddd.json"
                ),
                f"{name}-c.ddd.json": {"constants": declared},
                f"{name}-t.ddd.json": types(*(externals or self.EXTERNAL), *structures),
                f"{name}-a.ddd.json": component(
                    "A", declare("output", "Rec", typename=typename, **shape)
                ),
                f"{name}-b.ddd.json": component(
                    "B", declare("input", "Rec", typename=typename, **shape)
                ),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    def against_a_dump(
        self, tree: Path, capsys: pytest.CaptureFixture[str], *arguments: str
    ) -> tuple[int, str]:
        """``ddd compare`` with the baseline archived first, the way a release keeps it."""
        assert main(["dump", str(tree / "old.ddd.json"), "-o", str(tree / "old.json")]) == EXIT_OK
        capsys.readouterr()
        code = main(["compare", str(tree / "old.json"), str(tree / "new.ddd.json"), *arguments])
        return code, capsys.readouterr().err

    def verdicts(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> tuple[tuple[int, str], tuple[int, str]]:
        """Both sides as descriptions, and the baseline as a dump, each under ``--strict``."""
        return ruling(tree, capsys, "--strict"), self.against_a_dump(tree, capsys, "--strict")

    @pytest.mark.parametrize(
        ("before", "after", "dimensions", "spelled", "additions"), LAYOUTS_THAT_MOVED
    )
    def test_a_layout_that_moved_cannot_replace_its_predecessor(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        before: list[dict[str, Any]],
        after: list[dict[str, Any]],
        dimensions: list[int | str] | None,
        spelled: str,
        additions: int,
    ) -> None:
        """Each leaf the two share compares identical to the byte, and a reader of the baseline
        reads another member, or another element, than the one it was built to read."""
        old = self.delivery(tree, "old", *before, dimensions=dimensions)
        new = self.delivery(tree, "new", *after, dimensions=dimensions)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"] + ["added-object"] * additions, messages(bag)
        assert f"'Rec' is not the same object any more ({spelled}), read by B" in messages(bag)
        for code, report in self.verdicts(tree, capsys):
            assert code == EXIT_FINDINGS, report
            assert "cannot replace" in report

    def test_a_member_appended_to_a_single_structure_is_its_addition_alone(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Every member a reader of the baseline reads is where it was, so this alone of the
        layout's changes replaces its predecessor; under an array it moved every element after
        the first, which the first case above holds."""
        old = self.delivery(tree, "old", rec_t(*members_named("a", "b")))
        new = self.delivery(tree, "new", rec_t(*members_named("a", "b", "c")))
        bag = verdict(old, new)
        assert checks(bag) == ["added-object"], messages(bag)
        assert "'Rec.c' is new" in messages(bag)
        for code, report in self.verdicts(tree, capsys):
            assert code == EXIT_OK, report
            assert "can replace" in report and "cannot replace" not in report

    def test_a_nested_structure_renamed_with_its_layout_kept_is_no_change(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A reader reaches a nested structure through the member that holds it, so the name it
        has moves nothing that reader reads; the structure the variable itself names is what
        every consumer's header declares it as, and that one stays an interface."""
        held = members_named("v", "w")
        holder = rec_t(value_member("inner", typename="In_t"), value_member("tail"))
        renamed = rec_t(value_member("inner", typename="In2_t"), value_member("tail"))
        old = self.delivery(tree, "old", struct_type("In_t", *held), holder)
        new = self.delivery(tree, "new", struct_type("In2_t", *held), renamed)
        assert checks(verdict(old, new)) == []
        for code, report in self.verdicts(tree, capsys):
            assert code == EXIT_OK, report
            assert "can replace" in report and "cannot replace" not in report

    def test_the_variables_own_structure_renamed_and_rearranged_is_one_finding(
        self, tree: Path
    ) -> None:
        old = self.delivery(tree, "old", rec_t(*members_named("a", "b")))
        new = self.delivery(
            tree, "new", struct_type("Rec2_t", *members_named("b", "a")), typename="Rec2_t"
        )
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"], messages(bag)
        assert (
            "'Rec' is not the same object any more (type: 'Rec2_t' != 'Rec_t', members of "
            "Rec2_t: b, a != a, b), read by B"
        ) in messages(bag)

    def test_one_edit_of_a_structure_is_said_at_each_variable_it_moved(self, tree: Path) -> None:
        """At the variable, where its readers look, and never a second time at the structure.
        The same edit moves an array of the structure and not a single one of it, so whether it
        moved anything is the variable's question."""
        for name, order in (("old", ("a", "b")), ("new", ("b", "a")), ("grown", ("a", "b", "c"))):
            write_tree(
                tree,
                {
                    f"{name}.ddd.json": project("P", f"{name}-t.ddd.json", f"{name}-a.ddd.json"),
                    f"{name}-t.ddd.json": types(struct_type("S_t", *members_named(*order))),
                    f"{name}-a.ddd.json": component(
                        "A",
                        declare("local", "Many", typename="S_t", dimensions=[2]),
                        declare("local", "Single", typename="S_t"),
                    ),
                },
            )
        old = resolve(tree, "old.ddd.json")
        bag = verdict(old, resolve(tree, "new.ddd.json"))
        assert checks(bag) == ["changed-interface"] * 2, messages(bag)
        for variable in ("Many", "Single"):
            spelled = f"'{variable}' is not the same object any more (members of S_t: b, a != a, b)"
            assert spelled in messages(bag)
        bag = verdict(old, resolve(tree, "grown.ddd.json"))
        assert checks(bag) == ["changed-interface"] + ["added-object"] * 3, messages(bag)
        assert "'Many' is not the same object any more (members of S_t: a, b, c != a, b)" in (
            messages(bag)
        )

    def test_a_nested_structure_that_grew_at_the_end_of_a_single_structure_is_a_changed_interface(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A nested structure is laid out whole, so a member it gained is a change of the
        layout of the structure that holds it, though nothing follows it there; one gained by
        the structure itself, at its end, is its addition alone."""
        holder = rec_t(value_member("head"), value_member("inner", typename="In_t"))
        old = self.delivery(tree, "old", IN_V, holder)
        new = self.delivery(tree, "new", struct_type("In_t", *members_named("v", "w")), holder)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface", "added-object"], messages(bag)
        assert (
            "'Rec' is not the same object any more (members of Rec_t.inner: v, w != v), read by B"
        ) in messages(bag)
        for code, report in self.verdicts(tree, capsys):
            assert code == EXIT_FINDINGS, report
            assert "cannot replace" in report

    def test_a_structure_no_variable_declares_has_no_layout_to_compare(self, tree: Path) -> None:
        """Reordered or removed, it moved nothing anybody reads."""
        rec = rec_t(*members_named("a"))
        old = self.delivery(tree, "old", rec, struct_type("Lone_t", *members_named("x", "y")))
        reordered = self.delivery(tree, "new", rec, struct_type("Lone_t", *members_named("y", "x")))
        removed = self.delivery(tree, "gone", rec)
        assert checks(verdict(old, reordered)) == []
        assert checks(verdict(old, removed)) == []

    def test_a_nested_array_respelled_with_an_equal_size_is_a_changed_interface(
        self, tree: Path
    ) -> None:
        """The generated structure declares the member by the spelling, as it does an array
        that holds values, so a nested array's dimension compares as its spelling and its
        value, exactly as every other dimension does."""
        old = self.delivery(
            tree,
            "old",
            IN_V,
            rec_t(value_member("cell", typename="In_t", dimensions=[4]), value_member("tail")),
        )
        new = self.delivery(
            tree,
            "new",
            IN_V,
            rec_t(
                value_member("cell", typename="In_t", dimensions=["N_CELLS"]),
                value_member("tail"),
            ),
            constants={"N_CELLS": 4},
        )
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface", "added-constant"], messages(bag)
        assert "(member Rec_t.cell: structure[N_CELLS=4] != structure[4])" in messages(bag)

    def test_a_nested_array_respelled_is_told_against_a_baseline_archived_as_a_dump(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """What ``ddd dump`` writes keeps each dimension's spelling and the constants, so the
        comparison of a nested array respelled at its size reads the same against the file."""
        cell = value_member("cell", typename="In_t", dimensions=[4])
        spelled = value_member("cell", typename="In_t", dimensions=["N_CELLS"])
        self.delivery(tree, "old", IN_V, rec_t(cell, value_member("tail")))
        self.delivery(
            tree, "new", IN_V, rec_t(spelled, value_member("tail")), constants={"N_CELLS": 4}
        )
        code, report = self.against_a_dump(tree, capsys, "--strict")
        assert code == EXIT_FINDINGS, report
        assert "(member Rec_t.cell: structure[N_CELLS=4] != structure[4])" in report
        assert "cannot replace" in report

    @pytest.mark.parametrize(("recorded", "told"), [(3, False), (4, True), (10, True)])
    def test_a_baseline_records_how_a_nested_dimension_is_spelled_from_format_4(
        self, tree: Path, recorded: int, told: bool
    ) -> None:
        """Format 3 is the last that held none: against it the same size under another
        spelling is no change, and against format 4 it is."""
        old = self.delivery(
            tree,
            "old",
            IN_V,
            rec_t(value_member("cell", typename="In_t", dimensions=[4]), value_member("tail")),
        )
        new = self.delivery(
            tree,
            "new",
            IN_V,
            rec_t(
                value_member("cell", typename="In_t", dimensions=["N_CELLS"]),
                value_member("tail"),
            ),
            constants={"N_CELLS": 4},
        )
        bag = verdict(dumped_at(old, recorded), new)
        spelled = "(member Rec_t.cell: structure[N_CELLS=4] != structure[4])"
        assert (spelled in messages(bag)) is told, messages(bag)

    @pytest.mark.parametrize(("recorded", "told"), [(3, False), (4, True), (10, True)])
    def test_a_baseline_records_the_constants_from_format_4(
        self, tree: Path, recorded: int, told: bool
    ) -> None:
        """Format 3 is the last that held none, so against it no constant has changed or arrived."""
        cell = rec_t(value_member("cell", typename="In_t", dimensions=["N"]), value_member("tail"))
        old = self.delivery(tree, "old", IN_V, cell, constants={"N": 2})
        new = self.delivery(tree, "new", IN_V, cell, constants={"N": 3})
        bag = verdict(dumped_at(old, recorded), new)
        said = "constant 'N' is not the same any more (value: 3 != 2)"
        assert (said in messages(bag)) is told, messages(bag)
        assert "added-constant" not in checks(bag), messages(bag)

    def test_a_size_changed_behind_one_spelling_is_read_at_its_value(self, tree: Path) -> None:
        cell = rec_t(value_member("cell", typename="In_t", dimensions=["N"]), value_member("tail"))
        old = self.delivery(tree, "old", IN_V, cell, constants={"N": 2})
        new = self.delivery(tree, "new", IN_V, cell, constants={"N": 3})
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"] * 2 + ["added-object"], messages(bag)
        assert "(member Rec_t.cell: structure[N=3] != structure[N=2])" in messages(bag)
        assert "constant 'N' is not the same any more (value: 3 != 2)" in messages(bag)

    def test_against_a_baseline_without_spellings_only_the_sizes_count(self, tree: Path) -> None:
        """A dictionary of format 3 or older records no spelling of a dimension, so against one
        a nested array compares by its size, as every other dimension does."""
        old = self.delivery(
            tree,
            "old",
            IN_V,
            rec_t(value_member("cell", typename="In_t", dimensions=[4]), value_member("tail")),
        )
        named = rec_t(
            value_member("cell", typename="In_t", dimensions=["N_CELLS"]), value_member("tail")
        )
        same = self.delivery(tree, "same", IN_V, named, constants={"N_CELLS": 4})
        grown = self.delivery(tree, "grown", IN_V, named, constants={"N_CELLS": 5})
        assert checks(verdict(without_spellings(old), same)) == []
        bag = verdict(without_spellings(old), grown)
        assert checks(bag) == ["changed-interface", "added-object"], messages(bag)
        assert "(member Rec_t.cell: structure[5] != structure[4])" in messages(bag)

    def test_a_member_of_another_datatype_is_told_once_at_its_leaf(self, tree: Path) -> None:
        """Widened, it moves every member after it, as a wider bitfield does; its leaf says so,
        and the variable does not say it a second time."""
        old = self.delivery(tree, "old", rec_t(value_member("a", "uint8"), value_member("b")))
        new = self.delivery(tree, "new", rec_t(value_member("a", "uint16"), value_member("b")))
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"], messages(bag)
        assert (
            "'Rec.a' is not the same object any more (datatype: uint16 != uint8), read by B"
        ) in messages(bag)

    def test_a_member_turned_from_a_value_into_an_external_type_moved_the_layout(
        self, tree: Path
    ) -> None:
        """Its leaf is gone, which is a finding of its own, and what follows it may be somewhere
        else, which no leaf says."""
        old = self.delivery(
            tree,
            "old",
            rec_t(value_member("speed"), value_member("h", "uint32"), value_member("torque")),
        )
        new = self.delivery(tree, "new", WITH_H)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface", "removed-object"], messages(bag)
        assert (
            "'Rec' is not the same object any more "
            "(member Rec_t.h: Ha_t from ha.h != value), read by B"
        ) in messages(bag)

    def test_an_external_member_whose_header_was_renamed_is_one_changed_interface(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The generated header includes the file that defines the external type, so a reader
        compiled against the baseline's headers is built against another definition. It is
        the variable's one finding, and the member's name and shape are what they were."""
        old = self.delivery(tree, "old", WITH_H)
        new = self.delivery(
            tree,
            "new",
            WITH_H,
            externals=(
                {"type": "external", "name": "Ha_t", "header": "<other.h>"},
                self.EXTERNAL[1],
            ),
        )
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"], messages(bag)
        assert (
            "'Rec' is not the same object any more "
            "(member Rec_t.h: Ha_t from <other.h> != Ha_t from ha.h), read by B"
        ) in messages(bag)
        for code, report in self.verdicts(tree, capsys):
            assert code == EXIT_FINDINGS, report
            assert "cannot replace" in report

    def test_a_structure_the_dictionary_does_not_lay_out_holds_nothing(self, tree: Path) -> None:
        """A dump written under ``--force`` lists every structure declared, so it may hold one
        naming a type nobody declares and two that nest each other, none of which a variable can
        be; one edited by hand may leave out the very structure its variable is, on either side.
        Each is read as holding no members rather than ending the comparison in a traceback."""
        unusable = (
            struct_type("Lost_t", value_member("x", typename="Missing_t")),
            struct_type("Loop_t", value_member("y", typename="Back_t")),
            struct_type("Back_t", value_member("z", typename="Loop_t")),
        )
        rec = rec_t(*members_named("a"))
        old = self.delivery(tree, "old", rec, *unusable, dimensions=[2])
        new = self.delivery(tree, "new", rec, *unusable, dimensions=[2])
        assert {"Lost_t", "Loop_t", "Back_t"} <= {structure.name for structure in new.types}
        assert checks(verdict(old, new)) == []
        for baseline, candidate, spelled in (
            (old, new.model_copy(update={"types": ()}), "none != a"),
            (old.model_copy(update={"types": ()}), new, "a != none"),
        ):
            bag = verdict(baseline, candidate)
            assert checks(bag) == ["changed-interface"], messages(bag)
            assert (
                f"'Rec' is not the same object any more (members of Rec_t: {spelled}), read by B"
            ) in messages(bag)

    @staticmethod
    def listed_backwards(dictionary: DataDictionary) -> DataDictionary:
        """The dictionary with its structures listed the other way round, each before the ones
        it nests, as a dictionary edited by hand or written by another tool may list them."""
        return dictionary.model_copy(update={"types": dictionary.types[::-1]})

    @pytest.mark.parametrize(
        "nested",
        [
            pytest.param("In_t", id="the nested structure named before its holder"),
            pytest.param("Sub_t", id="the nested structure named after its holder"),
        ],
    )
    def test_the_order_the_dictionary_lists_its_structures_in_decides_nothing(
        self, tree: Path, capsys: pytest.CaptureFixture[str], nested: str
    ) -> None:
        """DDD's own dump lists a structure after every one it nests, and the layout of a
        variable is the same whichever order a dictionary lists them in, and whichever way its
        structures' names sort: a nested structure grown is still the variable's changed
        interface with both sides listed backwards, and two deliveries alike still compare clean
        with one of them listed so."""
        holder = rec_t(value_member("inner", typename=nested), value_member("tail"))
        held = struct_type(nested, *members_named("v"))
        old = self.delivery(tree, "old", held, holder)
        new = self.delivery(tree, "new", struct_type(nested, *members_named("v", "w")), holder)
        same = self.delivery(tree, "same", held, holder)
        assert [structure.name for structure in old.types] == [nested, "Rec_t"]
        bag = verdict(self.listed_backwards(old), self.listed_backwards(new))
        assert checks(bag) == ["changed-interface", "added-object"], messages(bag)
        assert (
            "'Rec' is not the same object any more (members of Rec_t.inner: v, w != v), read by B"
        ) in messages(bag)
        assert checks(verdict(self.listed_backwards(old), same)) == []
        assert checks(verdict(old, self.listed_backwards(same))) == []
        # A dump listed backwards on disk, as a dictionary edited by hand reaches `ddd compare`.
        assert main(["dump", str(tree / "old.ddd.json"), "-o", str(tree / "old.json")]) == EXIT_OK
        dumped = json.loads((tree / "old.json").read_text(encoding="utf-8"))
        dumped["types"].reverse()
        (tree / "old.json").write_text(json.dumps(dumped), encoding="utf-8")
        capsys.readouterr()
        assert main(["compare", str(tree / "old.json"), str(tree / "new.ddd.json")]) == (
            EXIT_FINDINGS
        )
        assert "(members of Rec_t.inner: v, w != v)" in capsys.readouterr().err

    def test_a_structure_nested_deeper_than_python_recurses_is_laid_out(self, tree: Path) -> None:
        """A dictionary lists every structure declared, one nested deeper than the analysis
        reads included, so a variable's layout is walked with a stack of its own rather than by
        recursion, which a chain of a few thousand would end in a traceback."""
        depth = sys.getrecursionlimit() + 100
        # Listed as DDD dumps them, each after the ones it nests: the deepest first.
        chain = (
            ResolvedStruct(
                name=f"Level{depth}_t",
                members=(ResolvedMember(name="v", datatype=Datatype.UINT16),),
            ),
            *(
                ResolvedStruct(
                    name=f"Level{level}_t",
                    members=(ResolvedMember(name="inner", type=f"Level{level + 1}_t"),),
                )
                for level in reversed(range(depth))
            ),
            ResolvedStruct(name="Rec_t", members=(ResolvedMember(name="inner", type="Level0_t"),)),
        )
        deep = self.delivery(tree, "old", rec_t(*members_named("a"))).model_copy(
            update={"types": chain}
        )
        assert checks(verdict(deep, deep)) == []
        assert checks(verdict(self.listed_backwards(deep), deep)) == []

    @staticmethod
    def holding(name: str, *types: str) -> ResolvedStruct:
        """A structure whose members each hold one of ``types``, named after it in turn."""
        return ResolvedStruct(
            name=name,
            members=tuple(
                ResolvedMember(name=f"m{index}", type=held) for index, held in enumerate(types)
            ),
        )

    def test_a_cycle_a_hand_edited_dictionary_holds_is_laid_out_alike_in_either_order(
        self, tree: Path
    ) -> None:
        """Where a cycle is closed depends on where its walk starts, which is the first of its
        structures by name that enters it on either side, and never the order they are listed
        in."""
        cycle = (
            self.holding("Rec_t", "A_t"),
            self.holding("A_t", "B_t"),
            self.holding("B_t", "A_t"),
        )
        looped = self.delivery(tree, "old", rec_t(*members_named("a"))).model_copy(
            update={"types": cycle}
        )
        assert checks(verdict(looped, looped)) == []
        assert checks(verdict(self.listed_backwards(looped), looped)) == []

    def test_a_cycle_entered_from_a_structure_another_walk_laid_out_closes_where_it_began(
        self, tree: Path
    ) -> None:
        """The walk starts at each structure in name order and skips one an earlier walk laid
        out, so a cycle is closed where the first structure of it by name closes it, even when
        the structure that holds the variable reaches it by another way in. Walking ``B_t`` again
        for ``Rec_t``'s sake would close the cycle at ``A_t`` instead, and a member added to
        ``A_t`` would be told as the variable's changed interface, which the member closing a
        cycle never holds."""
        cycle = (
            self.holding("Rec_t", "B_t"),
            self.holding("A_t", "B_t"),
            self.holding("B_t", "A_t"),
        )
        grown = (
            cycle[0],
            ResolvedStruct(
                name="A_t",
                members=(
                    ResolvedMember(name="m0", type="B_t"),
                    ResolvedMember(name="w", datatype=Datatype.UINT16),
                ),
            ),
            cycle[2],
        )
        base = self.delivery(tree, "old", rec_t(*members_named("a")))
        old = base.model_copy(update={"types": cycle})
        new = base.model_copy(update={"types": grown})
        assert checks(verdict(old, old)) == []
        assert checks(verdict(old, new)) == [], messages(verdict(old, new))

    def test_a_structure_nesting_another_twice_at_each_level_is_laid_out_once(
        self, tree: Path
    ) -> None:
        """Each structure is laid out once and held by its id, so twenty-four levels of a
        structure nesting the next twice is twenty-five layouts, where walking one again at each
        member it is nested by would be two to the twenty-fourth. The bound is generous: the walk
        is a millisecond here."""
        levels = 24
        doubled = (
            ResolvedStruct(
                name=f"Level{levels}_t",
                members=(ResolvedMember(name="v", datatype=Datatype.UINT16),),
            ),
            *(
                self.holding(f"Level{level}_t", f"Level{level + 1}_t", f"Level{level + 1}_t")
                for level in reversed(range(levels))
            ),
            self.holding("Rec_t", "Level0_t"),
        )
        wide = self.delivery(tree, "old", rec_t(*members_named("a"))).model_copy(
            update={"types": doubled}
        )
        started = time.perf_counter()
        assert checks(verdict(wide, wide)) == []
        elapsed = time.perf_counter() - started
        assert elapsed < 5.0, f"the layouts took {elapsed:.1f} s"


class TestAStructureWithNoLeafIsComparedAsAnObjectIs:
    """A variable's removal, rename and reuse are said by its leaves, and some have none.

    A structure holding only members of external types holds nothing DDD can see into, so its
    variable reaches the a2l as no record at all, and a comparison that dropped what the pairing
    leaves over would let every reader of such a variable lose it, or find another object under its
    name, with the delivery replacing its predecessor under ``--strict``. The variable is then
    graded as an object is. One that has leaves is said by its leaves alone, never a second time.
    """

    ID: ClassVar[str] = "k7m2q9xr4t8w"
    OTHER: ClassVar[str] = "w9x8y7z6q5r4"
    EXTERNAL: ClassVar[tuple[dict[str, Any], ...]] = (
        {"type": "external", "name": "Ha_t", "header": "ha.h"},
        {"type": "external", "name": "Hb_t", "header": "hb.h"},
    )
    BUS: ClassVar[dict[str, Any]] = struct_type(
        "Bus_t", value_member("h", typename="Ha_t"), value_member("g", typename="Hb_t")
    )
    BUS_AND_A_VALUE: ClassVar[dict[str, Any]] = struct_type(
        "Bus_t",
        value_member("h", typename="Ha_t"),
        value_member("g", typename="Hb_t"),
        value_member("count"),
    )

    def delivery(
        self,
        tree: Path,
        name: str,
        *,
        variable: str | None = "I",
        reader: bool = True,
        structure: dict[str, Any] | None = None,
        **declaration: Any,
    ) -> DataDictionary:
        """``A`` writes the variable and ``B`` reads it; ``variable=None`` drops both."""
        # The identity is the producer's to state: a reader that states one is refused.
        made = [declare("output", variable, typename="Bus_t", **{"id": self.ID, **declaration})]
        read = [declare("input", variable, typename="Bus_t", **declaration)]
        made, read = (made, read) if variable else ([], [])
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project(
                    "P", f"{name}-t.ddd.json", f"{name}-a.ddd.json", f"{name}-b.ddd.json"
                ),
                f"{name}-t.ddd.json": types(*self.EXTERNAL, structure or self.BUS),
                f"{name}-a.ddd.json": component("A", *made),
                f"{name}-b.ddd.json": component("B", *(read if reader else [])),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    def archived(
        self, tree: Path, capsys: pytest.CaptureFixture[str], *arguments: str
    ) -> tuple[int, str]:
        """``ddd compare`` with the baseline archived first, the way a release keeps it."""
        assert main(["dump", str(tree / "old.ddd.json"), "-o", str(tree / "old.json")]) == EXIT_OK
        capsys.readouterr()
        code = main(["compare", str(tree / "old.json"), str(tree / "new.ddd.json"), *arguments])
        return code, capsys.readouterr().err

    def refused(self, tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """Both ways of running the comparison refuse the candidate under ``--strict``."""
        for code, report in (
            ruling(tree, capsys, "--strict"),
            self.archived(tree, capsys, "--strict"),
        ):
            assert code == EXIT_FINDINGS, report
            assert "cannot replace" in report

    def test_the_structure_has_no_leaf(self, tree: Path) -> None:
        old = self.delivery(tree, "old")
        assert old.leaves == ()
        assert [entry.name for entry in old.instances] == ["I"]

    def test_both_declarations_dropped_is_a_removal_somebody_read(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", variable=None)
        bag = verdict(old, new)
        assert checks(bag) == ["removed-object"], messages(bag)
        assert "'I' is gone, but was read by B" in messages(bag)
        self.refused(tree, capsys)

    def test_a_variable_nobody_reads_that_is_gone_is_the_warning_an_object_gets(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old", reader=False)
        new = self.delivery(tree, "new", variable=None)
        bag = verdict(old, new)
        assert checks(bag) == ["removed-unused-object"], messages(bag)
        assert "'I' is gone; no component read it" in messages(bag)
        self.refused(tree, capsys)

    def test_a_rename_under_the_same_id_is_a_rename_somebody_read(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", variable="K")
        bag = verdict(old, new)
        assert checks(bag) == ["renamed-read-object"], messages(bag)
        assert "'I' is now called 'K', read by B" in messages(bag)
        self.refused(tree, capsys)

    def test_a_rename_nobody_read_is_the_object_rename(self, tree: Path) -> None:
        old = self.delivery(tree, "old", reader=False)
        new = self.delivery(tree, "new", variable="K", reader=False)
        bag = verdict(old, new)
        assert checks(bag) == ["renamed-object"], messages(bag)
        assert "'I' is now called 'K'; every dataset" in messages(bag)

    def test_the_migration_map_holds_the_rename(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.delivery(tree, "old")
        self.delivery(tree, "new", variable="K")
        out = tree / "renames.json"
        ruling(tree, capsys, "--renames", str(out))
        assert json.loads(out.read_text(encoding="utf-8")) == [
            {"id": self.ID, "from": "I", "to": "K"}
        ]
        self.archived(tree, capsys, "--renames", str(out))
        assert json.loads(out.read_text(encoding="utf-8")) == [
            {"id": self.ID, "from": "I", "to": "K"}
        ]

    def test_another_id_under_the_name_is_a_reused_name(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", id=self.OTHER)
        bag = verdict(old, new)
        # As for an object: the name is now another object, so the old one is gone and the new
        # one is new, beside the finding that says why the spelling no longer means the same.
        assert sorted(checks(bag)) == ["added-object", "removed-object", "reused-name"], messages(
            bag
        )
        assert (
            "'I' now names a different object; a calibration dataset or a recording keyed by "
            "that spelling will bind to it"
        ) in messages(bag)
        assert "'I' is gone, but was read by B" in messages(bag)
        self.refused(tree, capsys)

    def test_a_kind_change_is_one_changed_interface_at_the_variable(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The declaration in every reader's header gains a ``const``, and no leaf says so."""
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", kind="parameter")
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"], messages(bag)
        assert (
            "'I' is not the same object any more (kind: parameter != measurement), read by B"
        ) in messages(bag)
        self.refused(tree, capsys)

    def test_a_variable_that_arrived_is_information(self, tree: Path) -> None:
        old = self.delivery(tree, "old", variable=None)
        new = self.delivery(tree, "new")
        bag = verdict(old, new)
        assert checks(bag) == ["added-object"], messages(bag)
        assert "'I' is new in P (measurement, produced by A)" in messages(bag)

    def test_an_identical_delivery_compares_clean(self, tree: Path) -> None:
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new")
        assert checks(verdict(old, new)) == []

    def test_a_variable_with_a_leaf_is_not_said_a_second_time_at_the_variable(
        self, tree: Path
    ) -> None:
        """The control: a value member added, and the leaf says it all."""
        old = self.delivery(tree, "old", structure=self.BUS_AND_A_VALUE)
        gone = self.delivery(tree, "new", variable=None, structure=self.BUS_AND_A_VALUE)
        bag = verdict(old, gone)
        assert checks(bag) == ["removed-object"], messages(bag)
        assert "'I.count' is gone, but was read by B" in messages(bag)
        renamed = self.delivery(tree, "new", variable="K", structure=self.BUS_AND_A_VALUE)
        bag = verdict(old, renamed)
        assert checks(bag) == ["renamed-read-object"], messages(bag)
        assert "'I.count' is now called 'K.count'" in messages(bag)
        reused = self.delivery(tree, "new", id=self.OTHER, structure=self.BUS_AND_A_VALUE)
        bag = verdict(old, reused)
        assert sorted(checks(bag)) == ["added-object", "removed-object", "reused-name"], messages(
            bag
        )
        assert "'I.count' now names" in messages(bag)
        assert "'I' " not in messages(bag).replace("'I.count'", "")
        arrived = verdict(gone, old)
        assert checks(arrived) == ["added-object"], messages(arrived)
        assert "'I.count' is new" in messages(arrived)

    def test_a_variable_that_gained_a_leaf_is_not_said_gone(self, tree: Path) -> None:
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", structure=self.BUS_AND_A_VALUE)
        bag = verdict(old, new)
        assert "removed-object" not in checks(bag), messages(bag)
        assert "removed-unused-object" not in checks(bag), messages(bag)


class TestAStructureWithNoLeafReadAlone:
    """A component read alone grades a gone leafless variable as it grades an object."""

    def delivery(self, tree: Path, name: str, scope: str | None) -> DataDictionary:
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project("P", f"{name}-t.ddd.json", f"{name}-a.ddd.json"),
                f"{name}-t.ddd.json": types(
                    {"type": "external", "name": "Ha_t", "header": "ha.h"},
                    struct_type("Bus_t", value_member("h", typename="Ha_t")),
                ),
                f"{name}-a.ddd.json": component(
                    "A",
                    declare("output", "Kept"),
                    *([declare(scope, "Gone", typename="Bus_t")] if scope else []),
                ),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    @pytest.mark.parametrize(
        ("scope", "check", "severity"),
        [
            ("output", "removed-object", "error"),
            ("local", "removed-unused-object", "warning"),
            ("input", "removed-input", "info"),
        ],
    )
    def test_each_scope_is_graded_as_it_is_for_an_object(
        self, tree: Path, scope: str, check: str, severity: str
    ) -> None:
        old = self.delivery(tree, "old", scope)
        new = self.delivery(tree, "new", None)
        assert old.leaves == ()
        bag = DiagnosticBag(SeverityPolicy.from_strings(()))
        compare(old, new, bag, baseline_alone=True)
        assert checks(bag) == [check], messages(bag)
        assert [found.severity.value for found in bag] == [severity]


class TestDerivedLimitsCarryTheAnalysisTolerance:
    """A limit nobody wrote is computed, and computing it goes through a float.

    ``sint16`` under ``{"factor": 0.1}`` implies [-3276.8, 3276.7], and the binary arithmetic that
    derives the upper end would write it out as ``3276.7000000000003``. Rounding it where it is
    derived is not enough on its own: a dictionary archived with the unrounded number still carries
    it, and a candidate that makes the implicit limits explicit - or adopts a scalar type that
    states them - would then narrow the range by 3e-13. That would be a ``narrowed-limits`` warning
    and, under the ``--strict`` gate the comparison page recommends, "cannot replace" and exit 1
    over nothing at all.

    The analysis weighs a derived limit with a relative tolerance; the comparison weighs one with
    the same one, so the check that reports an impossible limit and the check that reports a
    narrowed one cannot disagree about which two numbers are the same number.
    """

    SCALED: ClassVar[dict[str, float]] = {"factor": 0.1}

    def archived(self, tree: Path, dictionary: DataDictionary, **ends: float) -> Path:
        """The baseline as an older DDD dumped it: the derived limits, unrounded."""
        entry = dictionary.objects[0].model_copy(update={"limits": Limits(**ends)})
        path = tree / "baseline.json"
        older = dictionary.model_copy(update={"objects": (entry,)})
        path.write_text(older.model_dump_json(indent=2), encoding="utf-8")
        return path

    def against(
        self, tree: Path, capsys: pytest.CaptureFixture[str], baseline: Path
    ) -> tuple[int, str]:
        capsys.readouterr()
        code = main(["compare", str(baseline), str(tree / "new.ddd.json"), "--strict"])
        return code, capsys.readouterr().err

    @pytest.mark.parametrize(
        ("conversion", "implied", "unrounded"),
        [
            # The upper end, where 32767 counts of 0.1 overshoot the range they cover.
            ({"factor": 0.1}, {"min": -3276.8, "max": 3276.7}, 3276.7000000000003),
            # The lower one, which the same arithmetic overshoots as soon as an offset moves
            # the raw zero: -32768 counts of 0.1 plus 0.1 is -3276.7000000000003.
            (
                {"factor": 0.1, "offset": 0.1},
                {"min": -3276.7, "max": 3276.8},
                -3276.7000000000003,
            ),
        ],
    )
    def test_a_candidate_stating_the_limits_its_datatype_implies_compares_clean(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        conversion: dict[str, float],
        implied: dict[str, float],
        unrounded: float,
    ) -> None:
        scaled = {"conversion": conversion}
        old = one_component(tree, "old", declare("local", "T", "sint16", **scaled))
        assert old.by_name["T"].limits == Limits(**implied), "derived, and rounded where derived"

        end = "min" if unrounded < 0 else "max"
        baseline = self.archived(tree, old, **{**implied, end: unrounded})
        assert repr(unrounded) in baseline.read_text(encoding="utf-8"), "the archive is unrounded"

        one_component(tree, "new", declare("local", "T", "sint16", limits=implied, **scaled))
        code, report = self.against(tree, capsys, baseline)
        assert code == EXIT_OK, report
        assert "narrowed-limits" not in report
        assert "can replace" in report and "cannot replace" not in report

    def test_a_narrowing_anybody_wrote_on_purpose_is_still_reported(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The tolerance absorbs the arithmetic, not a range somebody actually tightened."""
        scaled = {"conversion": self.SCALED}
        old = one_component(tree, "old", declare("local", "T", "sint16", **scaled))
        baseline = self.archived(tree, old, min=-3276.8, max=3276.7000000000003)
        one_component(
            tree,
            "new",
            declare("local", "T", "sint16", limits={"min": -3276.8, "max": 3000}, **scaled),
        )
        code, report = self.against(tree, capsys, baseline)
        assert code == EXIT_FINDINGS
        assert "narrowed-limits" in report
        assert "cannot replace" in report

    def writing(
        self,
        tree: Path,
        name: str,
        datatype: str,
        conversion: dict[str, float],
        *,
        read: bool,
        limits: dict[str, float] | None = None,
    ) -> DataDictionary:
        """A project whose ``T`` is a ``datatype`` under ``conversion``, stating ``limits`` where
        given and deriving them otherwise: a parameter, or a measurement ``B`` reads."""
        scaled: dict[str, Any] = {"conversion": conversion}
        stated = {} if limits is None else {"limits": limits}
        if read:
            producer = declare("output", "T", datatype, **scaled, **stated)
            files = {
                f"{name}.ddd.json": project("P", f"{name}-a.ddd.json", f"{name}-b.ddd.json"),
                f"{name}-a.ddd.json": component("A", producer),
                f"{name}-b.ddd.json": component("B", declare("input", "T", datatype, **scaled)),
            }
        else:
            parameter = declare("local", "T", datatype, kind="parameter", **scaled, **stated)
            files = {
                f"{name}.ddd.json": project("P", f"{name}-a.ddd.json"),
                f"{name}-a.ddd.json": component("A", parameter),
            }
        write_tree(tree, files)
        return resolve(tree, f"{name}.ddd.json")

    @pytest.mark.parametrize(
        ("factor", "read", "end", "nearest"),
        [
            pytest.param(2.0**-12, False, 1048575.9997558594, 1048575.99976, id="nearest-above"),
            pytest.param(2.0**-15, True, 131071.99996948242, 131071.999969, id="nearest-below"),
        ],
    )
    def test_an_end_kept_whole_compares_clean_against_the_nearest_an_archive_holds(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        factor: float,
        read: bool,
        end: float,
        nearest: float,
    ) -> None:
        """An end whose digits run past twelve is kept whole where it is derived, and an archive may
        hold it rounded to the nearest twelve digit decimal: above the end, the archive's range is
        the wider, and the parameter derived from the description narrows it by 3.9e-12 of it;
        below, the measurement ``B`` reads is widened by 3.7e-12. Neither is a change: rounded
        rather than kept whole, an end moves one unit in its twelfth digit at most, which 1e-11
        spans, where a tolerance of 1e-12 would take either for a change."""
        old = self.writing(tree, "old", "uint32", {"factor": factor}, read=read)
        assert old.by_name["T"].limits == Limits(min=0, max=end), "kept whole where derived"
        baseline = self.archived(tree, old, min=0, max=nearest)
        self.writing(tree, "new", "uint32", {"factor": factor}, read=read)
        code, report = self.against(tree, capsys, baseline)
        assert code == EXIT_OK, report
        assert "limits" not in report, report
        assert "can replace" in report

    TOP: ClassVar[tuple[dict[str, float], dict[str, float], dict[str, float]]] = (
        {"factor": 0.1, "offset": -6553.499},
        {"min": -6553.499, "max": 0.0010000000002037268},
        {"min": -6553.499, "max": 0.001},
    )
    """A ``uint16`` whose top count cancels near 0.001: the conversion, the range it derives and
    the round one it means."""

    BOTTOM: ClassVar[tuple[dict[str, float], dict[str, float], dict[str, float]]] = (
        {"factor": -0.1, "offset": 6553.499},
        {"min": -0.0010000000002037268, "max": 6553.499},
        {"min": -0.001, "max": 6553.499},
    )
    """The same under a negative factor, which takes the cancelling count to the bottom."""

    @pytest.mark.parametrize(
        ("end", "the_baseline_states_it", "read"),
        [
            pytest.param(TOP, False, False, id="the-top-stated-on-a-parameter"),
            pytest.param(TOP, False, True, id="the-top-stated-on-a-measurement-read"),
            pytest.param(TOP, True, True, id="the-top-left-out-on-a-measurement-read"),
            pytest.param(BOTTOM, False, False, id="the-bottom-stated-on-a-parameter"),
            pytest.param(BOTTOM, True, True, id="the-bottom-left-out-on-a-measurement-read"),
        ],
    )
    def test_the_round_number_an_end_a_sum_cancels_near_stands_for_is_that_end(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        end: tuple[dict[str, float], dict[str, float], dict[str, float]],
        the_baseline_states_it: bool,
        read: bool,
    ) -> None:
        """A ``uint16`` under factor 0.1 and offset -6553.499 computes a top of
        0.0010000000002037268, 2e-10 of it over the 0.001 the conversion means: the tail of terms
        near 6553.5. Weighed on the two ends alone, 1e-11 would take a candidate stating 0.001 for
        a narrowing, "cannot replace" under ``--strict``, and a candidate leaving it out, against a
        baseline stating it, for a widening of a measurement somebody reads. The tolerance is
        taken of the largest term of the sums that computed either end as well, as
        ``limits-out-of-range`` takes it: at the top, and at the bottom a negative factor takes
        the same count to."""
        conversion, derived, stated = end
        old = self.writing(
            tree,
            "old",
            "uint16",
            conversion,
            read=read,
            limits=stated if the_baseline_states_it else None,
        )
        new = self.writing(
            tree,
            "new",
            "uint16",
            conversion,
            read=read,
            limits=None if the_baseline_states_it else stated,
        )
        held = new if the_baseline_states_it else old
        assert held.by_name["T"].limits == Limits(**derived), "derived, and kept whole"
        code, report = ruling(tree, capsys, "--strict")
        assert code == EXIT_OK, report
        assert "limits" not in report, report
        assert "can replace" in report

    @pytest.mark.parametrize("end", [0.0010000655350000003, 0.0010000655350000005])
    @pytest.mark.parametrize("the_baseline_states_it", [True, False], ids=["narrowing", "widening"])
    def test_the_scale_is_the_larger_of_the_two_sides(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        end: float,
        the_baseline_states_it: bool,
    ) -> None:
        """Under the conversion of :attr:`TOP`, one side states a ``max`` of 0.001 and the other
        ``end``, 6.5535e-8 over it: within 1e-11 of the larger side's largest term,
        6553.500000065535, and past 1e-11 of the smaller side's, 6553.5. Weighed on the
        candidate's alone, the baseline stating ``end`` was narrowed; on the baseline's alone, the
        candidate stating it widened a measurement somebody reads. The larger of the two is taken,
        so neither is."""
        conversion = self.TOP[0]
        wider = {"min": -6553.499, "max": end}
        nearer = {"min": -6553.499, "max": 0.001}
        read = not the_baseline_states_it
        self.writing(
            tree,
            "old",
            "uint16",
            conversion,
            read=read,
            limits=wider if the_baseline_states_it else nearer,
        )
        self.writing(
            tree,
            "new",
            "uint16",
            conversion,
            read=read,
            limits=nearer if the_baseline_states_it else wider,
        )
        code, report = ruling(tree, capsys, "--strict")
        assert code == EXIT_OK, report
        assert "limits" not in report, report
        assert "can replace" in report

    @pytest.mark.parametrize(
        ("datatype", "stated", "narrowed"),
        [
            pytest.param("uint32", None, 4294967291, id="a-uint32-top-lowered-by-4"),
            pytest.param("float64", 1000000, 999999.9995, id="a-float64-lowered-by-5e-4"),
            pytest.param(
                "uint64", None, 18446744073709551615 - 13700000000, id="a-uint64-top-by-1.37e10"
            ),
        ],
    )
    def test_a_narrowing_stated_on_purpose_is_narrowed_limits(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        datatype: str,
        stated: float | None,
        narrowed: float,
    ) -> None:
        """9.3e-10, 5e-10 and 7.4e-10 of the limit, each a narrowing stated on purpose:
        ``compare --strict`` refuses the candidate, where a tolerance of 1e-9 would take each for
        the arithmetic and say the candidate can replace."""
        was = {} if stated is None else {"limits": {"min": 0, "max": stated}}
        one_component(tree, "old", declare("local", "X", datatype, kind="parameter", **was))
        now = {"min": 0, "max": narrowed}
        one_component(tree, "new", declare("local", "X", datatype, kind="parameter", limits=now))
        code, report = ruling(tree, capsys, "--strict")
        assert code == EXIT_FINDINGS, report
        assert "error[narrowed-limits]: 'X': limits tightened from [0, " in report
        assert "cannot replace" in report


class TestAnInitComparesAsBytes:
    """An init is compared as the storage it produces, not as the way it was spelled.

    A delivery whose bytes are identical can replace the one before it, so a respelling is not a
    change: ``7`` on a ``uint8[4]`` is the array it fills, and a string's text is its bytes padded
    with zeros to the dimension, which is what c writes after the characters. Both respellings are
    ones the tool itself invites - the strings feature offers the text form for an array of
    character codes - and neither is a ``changed-storage`` warning or, under the ``--strict`` gate
    the comparison page recommends, a "cannot replace".

    The dumped dictionary is not touched: it carries the init as the description wrote it,
    so an archive still says what was stated. Only the comparison normalises.
    """

    ARRAY: ClassVar[dict[str, Any]] = {"kind": "value_block", "dimensions": [4]}
    TEXT: ClassVar[dict[str, Any]] = {
        "kind": "value_block",
        "dimensions": [4],
        "conversion": {"kind": "string"},
    }

    def deliveries(
        self, tree: Path, before: object, after: object
    ) -> tuple[DataDictionary, DataDictionary]:
        return (
            one_component(tree, "old", declare("local", "V", "uint8", init=before, **self.ARRAY)),
            one_component(tree, "new", declare("local", "V", "uint8", init=after, **self.ARRAY)),
        )

    def text_deliveries(
        self, tree: Path, before: object, after: object
    ) -> tuple[DataDictionary, DataDictionary]:
        return (
            one_component(tree, "old", declare("local", "V", "uint8", init=before, **self.TEXT)),
            one_component(tree, "new", declare("local", "V", "uint8", init=after, **self.TEXT)),
        )

    def test_a_scalar_init_is_the_array_it_fills(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = self.deliveries(tree, 7, [7, 7, 7, 7])
        assert checks(verdict(old, new)) == []
        code, report = ruling(tree, capsys, "--strict")
        assert code == EXIT_OK, report
        assert "can replace" in report and "cannot replace" not in report

    def test_a_scalar_init_is_the_array_it_fills_the_other_way_round(self, tree: Path) -> None:
        """The rule is symmetric, and the baseline is as likely to be the expanded side."""
        old, new = self.deliveries(tree, [7, 7, 7, 7], 7)
        assert checks(verdict(old, new)) == []

    def test_a_strings_text_is_the_bytes_it_stores(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = self.text_deliveries(tree, [72, 105, 0, 0], "Hi")
        assert checks(verdict(old, new)) == []
        code, report = ruling(tree, capsys, "--strict")
        assert code == EXIT_OK, report
        assert "can replace" in report and "cannot replace" not in report

    def test_a_different_value_in_the_array_is_still_reported(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The normalisation must not swallow the finding it exists to stop over-reporting."""
        old, new = self.deliveries(tree, 7, [7, 7, 7, 8])
        bag = verdict(old, new)
        assert checks(bag) == ["changed-storage"]
        assert "'V': init:" in messages(bag)
        code, report = ruling(tree, capsys, "--strict")
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    def test_a_different_character_in_the_text_is_still_reported(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = self.text_deliveries(tree, [72, 105, 0, 0], "Ho")
        assert checks(verdict(old, new)) == ["changed-storage"]
        code, report = ruling(tree, capsys, "--strict")
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    def test_a_resized_array_does_not_invent_an_initial_value_change(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The array got longer and what it is filled with did not: one finding, not two.

        The shape is a changed interface and says so; a ``changed-storage`` beside it saying
        ``init: 7 != 7`` would be true of the bytes and nonsense on the page.
        """
        one_component(tree, "old", declare("local", "V", "uint8", init=7, **self.ARRAY))
        new = declare("local", "V", "uint8", init=7, kind="value_block", dimensions=[8])
        one_component(tree, "new", new)
        bag = verdict(resolve(tree, "old.ddd.json"), resolve(tree, "new.ddd.json"))
        assert checks(bag) == ["changed-interface"]
        assert "shape: [8] != [4]" in messages(bag)
        code, report = ruling(tree, capsys)
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    def test_the_dictionary_still_carries_the_init_as_it_was_written(self, tree: Path) -> None:
        """Only the comparison normalises; the archive says what the description said."""
        old, new = self.deliveries(tree, 7, [7, 7, 7, 7])
        assert old.by_name["V"].init == 7
        assert new.by_name["V"].init == (7, 7, 7, 7)


class TestTwoDifferentInitsAreTwoDifferentInits:
    """An init is collapsed to a scalar only when every element of the whole of it is one value.

    The collapse does not run level by level, or ``[[4, 4, 4], [5, 5, 5], [6, 6, 6]]`` would read as
    ``(4, 5, 6)`` and so would its transpose: two tables that generate different initialisers would
    compare equal, ``--strict`` would exit 0, and the index named for a real difference would be
    another one. Each pair below is stored differently and each is a ``changed-storage``.
    """

    TABLE: ClassVar[list[list[int]]] = [[4, 5, 6], [4, 5, 6], [4, 5, 6]]
    LAST_ROW_CHANGED: ClassVar[list[list[int]]] = [[4, 5, 6], [4, 5, 6], [4, 5, 7]]

    EDGES: ClassVar[list[Any]] = [
        pytest.param(
            [2, 2], [[10, 10], [20, 20]], [[10, 20], [10, 20]], "[0][1]: 20 != 10", id="2x2"
        ),
        pytest.param(
            [3, 3],
            [[4, 4, 4], [5, 5, 5], [6, 6, 6]],
            [[4, 5, 6], [4, 5, 6], [4, 5, 6]],
            "[0][1]: 5 != 4",
            id="3x3",
        ),
        pytest.param(
            [2, 2, 2],
            [[[3, 3], [3, 3]], [[4, 4], [4, 4]]],
            [[[3, 4], [3, 4]], [[3, 4], [3, 4]]],
            "[0][0][1]: 4 != 3",
            id="2x2x2",
        ),
        pytest.param([3, 3], TABLE, LAST_ROW_CHANGED, "[2][2]: 7 != 6", id="the index of the part"),
        pytest.param([2, 2], 7, [[7, 7], [7, 8]], "[1][1]: 8 != 7", id="a scalar against a table"),
    ]

    def deliveries(
        self, tree: Path, datatype: str, dimensions: list[int], before: object, after: object
    ) -> tuple[DataDictionary, DataDictionary]:
        block = {"kind": "value_block", "dimensions": dimensions}
        return (
            one_component(tree, "old", declare("local", "V", datatype, init=before, **block)),
            one_component(tree, "new", declare("local", "V", datatype, init=after, **block)),
        )

    def rulings(self, tree: Path, capsys: pytest.CaptureFixture[str]) -> list[tuple[int, str]]:
        """``--strict`` over both descriptions, and over a baseline archived as a dump."""
        both = [ruling(tree, capsys, "--strict")]
        assert main(["dump", str(tree / "old.ddd.json"), "-o", str(tree / "old.json")]) == EXIT_OK
        capsys.readouterr()
        code = main(["compare", str(tree / "old.json"), str(tree / "new.ddd.json"), "--strict"])
        both.append((code, capsys.readouterr().err))
        return both

    @pytest.mark.parametrize(("dimensions", "before", "after", "where"), EDGES)
    def test_two_tables_that_store_differently_are_a_finding(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        dimensions: list[int],
        before: object,
        after: object,
        where: str,
    ) -> None:
        old, new = self.deliveries(tree, "uint8", dimensions, before, after)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-storage"], messages(bag)
        assert f"first differs at {where}" in messages(bag)
        for code, report in self.rulings(tree, capsys):
            assert code == EXIT_FINDINGS, report
            assert "cannot replace" in report

    def test_a_scalar_is_still_the_long_spelling_of_itself(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        for before, after in ((7, [[7, 7], [7, 7]]), ([[7, 7], [7, 7]], 7)):
            old, new = self.deliveries(tree, "uint8", [2, 2], before, after)
            assert checks(verdict(old, new)) == []
            for code, report in self.rulings(tree, capsys):
                assert code == EXIT_OK, report

    @pytest.mark.parametrize("datatype", ["float32", "float64"])
    def test_a_negative_zero_is_not_a_zero(
        self, tree: Path, capsys: pytest.CaptureFixture[str], datatype: str
    ) -> None:
        """The sign bit is a byte of the initialiser: ``0.0F`` and ``-0.0F`` are two floats."""
        old = one_component(tree, "old", declare("local", "F", datatype, init=0.0))
        new = one_component(tree, "new", declare("local", "F", datatype, init=-0.0))
        bag = verdict(old, new)
        assert checks(bag) == ["changed-storage"], messages(bag)
        assert "'F': init: -0.0 != 0.0" in messages(bag)
        for code, report in self.rulings(tree, capsys):
            assert code == EXIT_FINDINGS, report
            assert "cannot replace" in report

    def test_a_negative_zero_in_a_table_is_told_at_its_index(self, tree: Path) -> None:
        old, new = self.deliveries(
            tree, "float32", [2, 2], [[0.0, 0.0], [0.0, 0.0]], [[0.0, 0.0], [0.0, -0.0]]
        )
        bag = verdict(old, new)
        assert checks(bag) == ["changed-storage"], messages(bag)
        assert "first differs at [1][1]: -0.0 != 0.0" in messages(bag)

    def test_a_negative_zero_against_itself_is_no_finding(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "F", "float32", init=-0.0))
        new = one_component(tree, "new", declare("local", "F", "float32", init=-0.0))
        assert checks(verdict(old, new)) == []

    @pytest.mark.parametrize(
        ("candidate", "held", "spelled"),
        [(-0.0, True, None), (0.0, False, "'F': init: 0.0 != -0.0")],
        ids=["the same negative zero", "a zero without its sign"],
    )
    def test_a_negative_zero_archived_in_a_dump_is_what_the_next_delivery_is_held_to(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        candidate: float,
        held: bool,
        spelled: str | None,
    ) -> None:
        """The baseline's zero keeps its sign in the dump, and the next delivery is held to it:
        a zero without its sign is a finding that spells both, and the same zero is none."""
        old = one_component(tree, "old", declare("local", "F", "float32", init=-0.0))
        new = one_component(tree, "new", declare("local", "F", "float32", init=candidate))
        assert (checks(verdict(old, new)) == []) is held, messages(verdict(old, new))
        for code, report in self.rulings(tree, capsys):
            assert (code == EXIT_OK) is held, report
            assert ("cannot replace" not in report) is held, report
            if spelled is not None:
                assert spelled in report
        archived = json.loads((tree / "old.json").read_text(encoding="utf-8"))
        (stored,) = archived["objects"]
        assert stored["init"] == 0.0
        assert math.copysign(1.0, stored["init"]) == -1.0

    def test_an_integers_minus_zero_is_zero(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """json reads ``-0`` as the integer 0: no sign survives in an integer datatype."""
        old = one_component(tree, "old", declare("local", "I", "sint16", init=0))
        text = json.dumps(component("A", declare("local", "I", "sint16", init=0)))
        (tree / "new-a.ddd.json").write_text(text.replace('"init": 0', '"init": -0'), "utf-8")
        write_tree(tree, {"new.ddd.json": project("P", "new-a.ddd.json")})
        new = resolve(tree, "new.ddd.json")
        assert '"init": -0' in (tree / "new-a.ddd.json").read_text("utf-8")
        assert checks(verdict(old, new)) == []
        for code, report in self.rulings(tree, capsys):
            assert code == EXIT_OK, report

    def test_a_literal_no_double_holds_is_refused_where_it_is_written(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``1e-400`` read as 0 before anything looked at it, so a comparison against ``0`` was
        clean and ``ddd list`` showed 0: it is refused by name instead, as NaN is."""
        one_component(tree, "old", declare("local", "F", "float64", init=0))
        text = json.dumps(component("A", declare("local", "F", "float64", init="@@")))
        (tree / "new-a.ddd.json").write_text(text.replace('"@@"', "1e-400"), "utf-8")
        write_tree(tree, {"new.ddd.json": project("P", "new-a.ddd.json")})
        code, report = ruling(tree, capsys, "--strict")
        assert code != EXIT_OK, report
        assert "1e-400" in report

    def test_the_dump_of_a_zero_is_what_it_stores(self, tree: Path) -> None:
        """A dump holds what the loader read, so there is nothing for the literal to be."""
        old = one_component(tree, "old", declare("local", "F", "float64", init=0))
        new = one_component(tree, "new", declare("local", "F", "float64", init=0.0))
        assert checks(verdict(old, new)) == []


class TestAnInitIsSpelledForAReader:
    """``changed-storage`` names the element that changed, not the whole of both inits in python's
    spelling.

    Printed whole, a ``uint8[100000]`` block with one element changed would be one warning
    of 600 017 characters, in the text report and in the json, and the reader would still have to
    find the element that moved; a 16 x 16 map would cost about 1.6 kB per changed table. And a list
    is spelled ``[7, 7, 7, 8]``, as the description file, ``ddd list`` and the hover spell it, not
    as a python tuple, ``(7, 7, 7, 8)``.
    """

    def block(self, init: tuple[object, ...]) -> DataDictionary:
        return DataDictionary(
            name="P",
            objects=(
                ResolvedObject(
                    name="Table",
                    kind=ObjectKind.VALUE_BLOCK,
                    datatype=Datatype.UINT8,
                    conversion=IdentityConversion(),
                    limits=Limits(min=0, max=255),
                    shape=(len(init),),
                    init=init,
                ),
            ),
        )

    def test_a_long_init_is_abbreviated_and_the_difference_is_named(self) -> None:
        """Abbreviating alone would be worse than saying nothing: two truncated heads that
        read identical, on a finding whose whole content is that they differ. The index the
        two part at is what makes the short spelling safe to print.
        """
        changed = [7] * 100000
        changed[51234] = 8
        bag = verdict(self.block((7,) * 100000), self.block(tuple(changed)))
        assert checks(bag) == ["changed-storage"], messages(bag)
        spelled = messages(bag)
        assert len(spelled) < 200, f"{len(spelled)} characters"
        assert "100000 values" in spelled
        assert "first differs at [51234]: 8 != 7" in spelled

    def test_a_list_init_is_spelled_as_the_file_spells_it(self, tree: Path) -> None:
        old = one_component(
            tree, "old", declare("local", "V", "uint8", kind="value_block", dimensions=[4], init=7)
        )
        new = one_component(
            tree,
            "new",
            declare("local", "V", "uint8", kind="value_block", dimensions=[4], init=[7, 7, 7, 8]),
        )
        bag = verdict(old, new)
        assert "'V': init: [7, 7, 7, 8] != 7" in messages(bag), messages(bag)

    def test_a_nested_init_is_spelled_as_the_file_spells_it(self, tree: Path) -> None:
        old = one_component(
            tree,
            "old",
            declare(
                "local", "M", "uint8", kind="value_block", dimensions=[2, 2], init=[[1, 2], [3, 4]]
            ),
        )
        new = one_component(
            tree,
            "new",
            declare(
                "local", "M", "uint8", kind="value_block", dimensions=[2, 2], init=[[1, 2], [3, 5]]
            ),
        )
        bag = verdict(old, new)
        assert "'M': init: [[1, 2], [3, 5]] != [[1, 2], [3, 4]]" in messages(bag), messages(bag)

    def test_a_text_init_longer_than_a_finding_carries_is_abbreviated(self, tree: Path) -> None:
        """A string's init is its text, and its array is capped by the shape cap and nothing
        else, so the same warning printed whatever a description happened to write there."""
        text = {"kind": "value_block", "dimensions": [200], "conversion": {"kind": "string"}}
        old = one_component(tree, "old", declare("local", "S", "uint8", init="a" * 150, **text))
        new = one_component(tree, "new", declare("local", "S", "uint8", init="b" * 150, **text))
        bag = verdict(old, new)
        spelled = messages(bag)
        assert checks(bag) == ["changed-storage"], spelled
        assert len(spelled) < 200, f"{len(spelled)} characters"
        assert "150 characters" in spelled

    @pytest.mark.parametrize(
        ("length", "spelled"),
        [(32, '"{}"'), (33, '"{}..." (33 characters)')],
    )
    def test_a_text_init_is_printed_whole_to_thirty_two_characters(
        self, tree: Path, length: int, spelled: str
    ) -> None:
        """Thirty-two characters are shown as they are; a thirty-third cuts the text to its
        first thirty-two and says how long it is."""
        text = {"kind": "value_block", "dimensions": [64], "conversion": {"kind": "string"}}
        old = one_component(tree, "old", declare("local", "S", "uint8", init="a" * length, **text))
        new = one_component(tree, "new", declare("local", "S", "uint8", init="b" * length, **text))
        bag = verdict(old, new)
        new_spelled = spelled.format("b" * 32)
        old_spelled = spelled.format("a" * 32)
        assert f"'S': init: {new_spelled} != {old_spelled}" in messages(bag), messages(bag)

    @pytest.mark.parametrize(
        ("init", "spelled"),
        [
            ([7, 7, 7, 8], "[7, 7, 7, 8]"),
            ([7, 7, 7, 7, 8], "[7, 7, 7, 7, ... 5 values]"),
        ],
    )
    def test_a_list_init_is_printed_whole_to_four_elements(
        self, tree: Path, init: list[int], spelled: str
    ) -> None:
        """Four elements are shown as they are; a fifth cuts the list to its first four and
        says how many there are."""
        block: dict[str, Any] = {"kind": "value_block", "dimensions": [len(init)]}
        old = one_component(tree, "old", declare("local", "V", "uint8", init=7, **block))
        new = one_component(tree, "new", declare("local", "V", "uint8", init=init, **block))
        assert f"'V': init: {spelled} != 7" in messages(verdict(old, new))

    def test_the_index_is_read_off_the_bytes_whichever_side_was_abbreviated(
        self, tree: Path
    ) -> None:
        """A scalar stands for every element of the array it fills, so the two part inside
        the array and not at the top - from whichever side the scalar was written on."""
        block: dict[str, Any] = {"kind": "value_block", "dimensions": [4]}
        old = one_component(tree, "old", declare("local", "V", "uint8", init=[7, 7, 7, 8], **block))
        new = one_component(tree, "new", declare("local", "V", "uint8", init=7, **block))
        assert "first differs at [3]: 7 != 8" in messages(verdict(old, new))

    def test_a_resized_array_is_not_given_an_index_it_has_no_element_at(self, tree: Path) -> None:
        """Two lists that agree as far as the shorter one goes have no first differing
        element: what differs is how many there are, and both counts are printed already."""
        old = one_component(
            tree,
            "old",
            declare("local", "V", "uint8", kind="value_block", dimensions=[3], init=[1, 2, 3]),
        )
        new = one_component(
            tree,
            "new",
            declare("local", "V", "uint8", kind="value_block", dimensions=[2], init=[1, 2]),
        )
        bag = verdict(old, new)
        assert "'V': init: [1, 2] != [1, 2, 3]" in messages(bag), messages(bag)
        assert "first differs" not in messages(bag)

    def test_a_short_init_is_still_printed_whole(self, tree: Path) -> None:
        """The abbreviation must not reach the inits a reader can simply be shown."""
        old = one_component(tree, "old", declare("local", "V", "uint8", init=1))
        new = one_component(tree, "new", declare("local", "V", "uint8", init=2))
        assert "'V': init: 2 != 1" in messages(verdict(old, new))

    def test_gaining_an_init_still_reads_against_none(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "V", "uint8"))
        new = one_component(tree, "new", declare("local", "V", "uint8", init=3))
        assert "'V': init: 3 != none" in messages(verdict(old, new))

    def test_a_boolean_init_is_spelled_as_json_spells_it(self, tree: Path) -> None:
        """``True`` is python's spelling of what every file, listing and hover writes
        ``true``, and the storage table beside it already renders ``volatile`` that way."""
        boolean: dict[str, Any] = {"datatype": "boolean", "conversion": {"kind": "identity"}}
        old = one_component(tree, "old", declare("local", "V", init=False, **boolean))
        new = one_component(tree, "new", declare("local", "V", init=True, **boolean))
        assert "'V': init: true != false" in messages(verdict(old, new))


class TestCommandLine:
    def dump_to(self, path: Path, source: Path, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["dump", str(source)]) == EXIT_OK
        path.write_text(capsys.readouterr().out, encoding="utf-8")

    def test_comparing_a_dump_with_a_project(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        baseline = tmp_path / "baseline.json"
        self.dump_to(baseline, DEMO, capsys)
        assert main(["compare", str(baseline), str(DEMO)]) == EXIT_OK
        assert "can replace baseline.json" in capsys.readouterr().err

    def test_the_verdict_spells_the_paths_out_when_the_two_names_coincide(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The line names files rather than projects because two deliveries of one project
        share a project name - and, kept in a directory each, they share the file name too,
        so ``pressure.ddd.json can replace pressure.ddd.json`` answered nothing at all."""
        for release in ("v1.3", "release"):
            write_tree(
                tmp_path / release,
                {
                    "p.ddd.json": project("P", "a.ddd.json"),
                    "a.ddd.json": component("A", declare("local", "X", "uint16")),
                },
            )
        old = tmp_path / "v1.3" / "p.ddd.json"
        new = tmp_path / "release" / "p.ddd.json"
        arguments = ["compare", str(old), str(new), "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_OK
        assert capsys.readouterr().err.splitlines()[-1] == (
            f"{new.as_posix()} can replace {old.as_posix()}"
        )

    def test_a_project_can_be_checked_against_a_baseline(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The ci shape: one command, one exit code, for both questions."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", "uint16")),
            },
        )
        self.dump_to(tmp_path / "baseline.json", tmp_path / "p.ddd.json", capsys)

        write_tree(tmp_path, {"a.ddd.json": component("A", declare("local", "X", "uint32"))})
        arguments = [
            "check",
            str(tmp_path / "p.ddd.json"),
            "--baseline",
            str(tmp_path / "baseline.json"),
        ]
        assert main(arguments) == EXIT_FINDINGS
        assert "changed-interface" in capsys.readouterr().err

    def test_a_check_without_a_baseline_compares_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["check", str(DEMO)]) == EXIT_OK
        assert "changed-" not in capsys.readouterr().err

    def test_an_unreadable_baseline_is_reported(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["compare", "nope.json", str(DEMO)]) == EXIT_FINDINGS
        assert "does not exist" in capsys.readouterr().err

    def test_a_baseline_that_is_not_a_dictionary_is_reported(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        broken = tmp_path / "broken.json"
        broken.write_text('{"objects": "not a list"}', encoding="utf-8")
        assert main(["compare", str(broken), str(DEMO)]) == EXIT_FINDINGS
        assert "schema" in capsys.readouterr().err

    def test_an_inconsistent_candidate_project_is_reported(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("input", "Missing")),
            },
        )
        self.dump_to(tmp_path / "baseline.json", DEMO, capsys)
        arguments = ["compare", str(tmp_path / "baseline.json"), str(tmp_path / "p.ddd.json")]
        assert main(arguments) == EXIT_FINDINGS
        assert "missing-producer" in capsys.readouterr().err

    def test_a_check_whose_baseline_cannot_be_read_still_reports(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["check", str(DEMO), "--baseline", "absent.json"]) == EXIT_FINDINGS
        assert "does not exist" in capsys.readouterr().err

    def test_json_output_carries_the_findings(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        baseline = tmp_path / "baseline.json"
        self.dump_to(baseline, DEMO, capsys)
        # The candidate side is analysed fresh from its description, so the demo's own
        # missing-id nudges would otherwise land in this bag alongside the comparison; they
        # are not a finding of the comparison this test is about.
        arguments = [
            "compare",
            str(baseline),
            str(DEMO),
            "--format",
            "json",
            "-W",
            "missing-id=ignore",
        ]
        assert main(arguments) == EXIT_OK
        payload = json.loads(capsys.readouterr().out)
        assert payload["summary"] == {"error": 0, "warning": 0, "info": 0}


def test_a_renamed_object_is_one_finding_not_two(tree):
    before = one_component(tree, "before", declare("local", "FiltGain", id="k7m2q9xr4t8w"))
    after = one_component(tree, "after", declare("local", "FilterGain", id="k7m2q9xr4t8w"))
    bag = verdict(before, after)
    assert checks(bag) == ["renamed-object"], messages(bag)
    assert "'FiltGain'" in messages(bag) and "'FilterGain'" in messages(bag)


def test_a_rename_that_also_changed_the_interface_reports_both(tree):
    before = one_component(tree, "before", declare("local", "FiltGain", "uint8", id="k7m2q9xr4t8w"))
    after = one_component(
        tree, "after", declare("local", "FilterGain", "uint16", id="k7m2q9xr4t8w")
    )
    bag = verdict(before, after)
    assert set(checks(bag)) == {"renamed-object", "changed-interface"}, messages(bag)


def test_a_swap_is_two_renames_and_two_reused_names(tree):
    """The case no name-matching heuristic can get right.

    A swap is also the most damaging reuse there is: each name genuinely does come to mean
    a different object, so `reused-name` firing here alongside the renames is correct - not
    a false positive to suppress.
    """
    before = one_component(
        tree,
        "before",
        declare("local", "A", id="k7m2q9xr4t8w"),
        declare("local", "B", id="p3rt5vwx9z2q"),
    )
    after = one_component(
        tree,
        "after",
        declare("local", "B", id="k7m2q9xr4t8w"),
        declare("local", "A", id="p3rt5vwx9z2q"),
    )
    bag = verdict(before, after)
    assert sorted(checks(bag)) == [
        "renamed-object",
        "renamed-object",
        "reused-name",
        "reused-name",
    ], messages(bag)


def test_objects_without_an_identity_still_pair_by_name(tree):
    before = one_component(tree, "before", declare("local", "X"))
    after = one_component(tree, "after", declare("local", "X"))
    report = verdict(before, after)
    assert checks(report) == [], messages(report)


def test_a_baseline_without_identities_infers_no_rename(tree):
    """A format 5 baseline recorded none, so a rename against it is still two findings."""
    before = one_component(tree, "before", declare("local", "FiltGain"))
    after = one_component(tree, "after", declare("local", "FilterGain", id="k7m2q9xr4t8w"))
    bag = verdict(before, after)
    assert "renamed-object" not in checks(bag), messages(bag)
    assert "removed-unused-object" in checks(bag)


def test_two_different_objects_that_share_a_name_are_not_paired(tree):
    """When both sides carry an id for this name and the ids differ, that says outright that these
    are two different objects. Pairing them by name anyway would run the whole interface comparison
    between two unrelated things and report nothing at all here, since only the id differs and an id
    is never a compared field - silently hiding the fact that the name now means something else.
    Leaving them unpaired is what lets `reused-name` say so explicitly instead, alongside the
    removal and the addition it accompanies.
    """
    before = one_component(tree, "before", declare("local", "A", id="k7m2q9xr4t8w"))
    after = one_component(tree, "after", declare("local", "A", id="p3rt5vwx9z2q"))
    bag = verdict(before, after)
    assert "renamed-object" not in checks(bag), messages(bag)
    assert set(checks(bag)) == {
        "reused-name",
        "removed-unused-object",
        "added-object",
    }, messages(bag)


def test_a_name_freed_by_a_rename_and_claimed_again_is_an_error(tree):
    before = one_component(tree, "before", declare("local", "FiltGain", id="k7m2q9xr4t8w"))
    after = one_component(
        tree,
        "after",
        declare("local", "FilterGain", id="k7m2q9xr4t8w"),
        declare("local", "FiltGain", id="p3rt5vwx9z2q"),
    )
    bag = verdict(before, after)
    assert "reused-name" in checks(bag), messages(bag)
    findings = [diagnostic for diagnostic in bag if diagnostic.check == "reused-name"]
    assert len(findings) == 1, messages(bag)
    assert findings[0].notes, "the note says where it went"
    note_text, _ = findings[0].notes[0]
    assert note_text == "'FiltGain' is now called 'FilterGain'"


def test_a_reused_name_is_caught_even_when_the_claimant_has_no_id_yet(tree):
    """Pairing has already proved, by id, that the baseline's 'FiltGain' is now called
    'FilterGain', so whatever still answers to 'FiltGain' in the candidate provably is not it -
    whether or not that entry has adopted an id of its own yet. Requiring both sides to state
    one would stay silent on exactly this asymmetry, which is not a corner case: it is a project
    migrating one component at a time, caught mid-migration.
    """
    before = one_component(tree, "before", declare("local", "FiltGain", id="k7m2q9xr4t8w"))
    after = one_component(
        tree,
        "after",
        declare("local", "FilterGain", id="k7m2q9xr4t8w"),
        declare("local", "FiltGain"),
    )
    bag = verdict(before, after)
    assert set(checks(bag)) == {"renamed-object", "reused-name", "added-object"}, messages(bag)
    findings = [diagnostic for diagnostic in bag if diagnostic.check == "reused-name"]
    assert len(findings) == 1, messages(bag)
    assert findings[0].notes, "the note says where the old object went"
    note_text, _ = findings[0].notes[0]
    assert note_text == "'FiltGain' is now called 'FilterGain'"


def test_a_name_freed_by_a_removal_and_taken_by_a_rename_is_an_error(tree, capsys):
    """The mirror of the two above: an error, not two warnings and "can replace".

    The baseline's 'A' never adopted an id, so nothing about *it* can be proved from one; but
    'B' carries one and the candidate's 'A' carries the same one, which proves the candidate's
    'A' is the baseline's 'B' and not the 'A' that went. A calibration dataset or a recording
    keyed by 'A' binds to what the baseline called 'B' - the hazard reused-name is an error
    for - and two warnings would say only that something was renamed and something else removed.
    """
    one_component(tree, "old", declare("local", "A"), declare("local", "B", id="k7m2q9xr4t8w"))
    one_component(tree, "new", declare("local", "A", id="k7m2q9xr4t8w"))
    bag = verdict(resolve(tree, "old.ddd.json"), resolve(tree, "new.ddd.json"))
    assert sorted(checks(bag)) == ["removed-unused-object", "renamed-object", "reused-name"], (
        messages(bag)
    )
    reused = next(diagnostic for diagnostic in bag if diagnostic.check == "reused-name")
    assert list(reused.notes) == [("the object now under it is the baseline's 'B'", None)]
    code, report = ruling(tree, capsys)
    assert code == EXIT_FINDINGS
    assert "cannot replace" in report


def test_a_swap_notes_both_halves_of_each_reuse(tree, capsys):
    """Each name is the old side of one rename and the new side of the other, so each
    finding says where the object that had the name went *and* what answers to it now."""
    one_component(
        tree,
        "old",
        declare("local", "A", id="k7m2q9xr4t8w"),
        declare("local", "B", id="p3rt5vwx9z2q"),
    )
    one_component(
        tree,
        "new",
        declare("local", "B", id="k7m2q9xr4t8w"),
        declare("local", "A", id="p3rt5vwx9z2q"),
    )
    bag = verdict(resolve(tree, "old.ddd.json"), resolve(tree, "new.ddd.json"))
    reused = [diagnostic for diagnostic in bag if diagnostic.check == "reused-name"]
    assert [note for note, _ in reused[0].notes] == [
        "'A' is now called 'B'",
        "the object now under it is the baseline's 'B'",
    ]
    code, report = ruling(tree, capsys)
    assert code == EXIT_FINDINGS
    assert "cannot replace" in report


def test_a_rename_whose_old_name_nobody_claims_is_no_reuse(tree, capsys):
    """The new side of a rename only proves a reuse when the baseline used that name too."""
    one_component(tree, "old", declare("local", "A", id="k7m2q9xr4t8w"))
    one_component(tree, "new", declare("local", "B", id="k7m2q9xr4t8w"))
    bag = verdict(resolve(tree, "old.ddd.json"), resolve(tree, "new.ddd.json"))
    assert checks(bag) == ["renamed-object"], messages(bag)
    code, report = ruling(tree, capsys)
    assert code == EXIT_OK, report
    assert "can replace" in report


def test_a_name_reused_after_a_deletion_is_an_error(tree):
    before = one_component(tree, "before", declare("local", "X", id="k7m2q9xr4t8w"))
    after = one_component(tree, "after", declare("local", "X", id="p3rt5vwx9z2q"))
    report = verdict(before, after)
    assert "reused-name" in checks(report), messages(report)


def test_a_name_kept_by_the_same_object_is_not_a_reuse(tree):
    before = one_component(tree, "before", declare("local", "X", id="k7m2q9xr4t8w"))
    after = one_component(tree, "after", declare("local", "X", id="k7m2q9xr4t8w"))
    report = verdict(before, after)
    assert checks(report) == [], messages(report)


def _curve_over(axis: str, axis_id: str, curve_id: str) -> list[dict[str, Any]]:
    return [
        declare("local", axis, kind="axis", size=8, id=axis_id),
        declare("local", "Curve", kind="curve", axis=axis, id=curve_id),
    ]


def test_renaming_an_axis_does_not_report_its_curve(tree):
    before = one_component(tree, "before", *_curve_over("A", "k7m2q9xr4t8w", "p3rt5vwx9z2q"))
    after = one_component(tree, "after", *_curve_over("B", "k7m2q9xr4t8w", "p3rt5vwx9z2q"))
    bag = verdict(before, after)
    assert checks(bag) == ["renamed-object"], messages(bag)


def test_pointing_a_curve_at_a_different_axis_is_still_an_interface_change(tree):
    before = one_component(tree, "before", *_curve_over("A", "k7m2q9xr4t8w", "p3rt5vwx9z2q"))
    after = one_component(
        tree,
        "after",
        declare("local", "A", kind="axis", size=8, id="k7m2q9xr4t8w"),
        declare("local", "Other", kind="axis", size=8, id="w9x8y7z6q5r4"),
        declare("local", "Curve", kind="curve", axis="Other", id="p3rt5vwx9z2q"),
    )
    report = verdict(before, after)
    assert "changed-interface" in checks(report), messages(report)


def test_a_format_5_style_baseline_against_a_stamped_candidate_has_no_false_change(tree):
    """The exact first step ``docs/comparing_deliveries.rst`` teaches: archive a baseline
    before adopting ids, then run ``ddd id --assign`` on the working tree and compare against
    it. Resolving each side's referent on its own made a tuple and a bare name compare unequal,
    so this reported a phantom ``changed-interface`` on the curve the moment the candidate
    alone had adopted ids - on every project taking this exact first migration step.
    """
    before = one_component(
        tree,
        "before",
        declare("local", "A", kind="axis", size=8),
        declare("local", "Curve", kind="curve", axis="A"),
    )
    after = one_component(
        tree,
        "after",
        declare("local", "A", kind="axis", size=8, id="k7m2q9xr4t8w"),
        declare("local", "Curve", kind="curve", axis="A", id="p3rt5vwx9z2q"),
    )
    report = verdict(before, after)
    assert checks(report) == [], messages(report)


def test_a_candidate_without_the_ids_of_its_baseline_has_no_false_change(tree):
    """The other way round: a branch cut before the ids were assigned, compared with the trunk that
    has them. One side states an id and the other none, so nothing says that the two are different
    objects, and they pair by name."""
    before, after = (
        one_component(
            tree,
            name,
            declare("local", "A", kind="axis", size=8, **axis),
            declare("local", "Curve", kind="curve", axis="A", **curve),
        )
        for name, axis, curve in (
            ("before", {"id": "k7m2q9xr4t8w"}, {"id": "p3rt5vwx9z2q"}),
            ("after", {}, {}),
        )
    )
    report = verdict(before, after)
    assert checks(report) == [], messages(report)


def test_only_the_axis_gaining_an_id_this_delivery_has_no_false_change(tree):
    """Partial adoption within format 6: the curve already carries a stable id from an earlier
    delivery and pairs on it, while the axis it refers to is only gaining one now. The fallback
    to comparing written names has to hold regardless of how the *referring* object itself
    happened to be paired.
    """
    before = one_component(
        tree,
        "before",
        declare("local", "A", kind="axis", size=8),
        declare("local", "Curve", kind="curve", axis="A", id="p3rt5vwx9z2q"),
    )
    after = one_component(
        tree,
        "after",
        declare("local", "A", kind="axis", size=8, id="k7m2q9xr4t8w"),
        declare("local", "Curve", kind="curve", axis="A", id="p3rt5vwx9z2q"),
    )
    report = verdict(before, after)
    assert checks(report) == [], messages(report)


def test_a_reference_change_still_suppresses_its_own_limits_narrowing(tree):
    """The gate that suppresses a limits narrowing which is a consequence of an interface
    change - ``narrowed and not interface and references is None`` in ``_compare_object`` -
    reads ``_compare_references``'s return value directly. A genuine reference change, an axis
    actually swapped for another rather than the asymmetric false positive above, still has to
    suppress it: fixing the false positive must not detach the gate from a real one.
    """
    before = one_component(
        tree,
        "before",
        declare("local", "A", kind="axis", size=8, id="k7m2q9xr4t8w"),
        declare("local", "B", kind="axis", size=8, id="w9x8y7z6q5r4"),
        declare(
            "local",
            "Curve",
            kind="curve",
            axis="A",
            id="p3rt5vwx9z2q",
            limits={"min": 0, "max": 30},
        ),
    )
    after = one_component(
        tree,
        "after",
        declare("local", "A", kind="axis", size=8, id="k7m2q9xr4t8w"),
        declare("local", "B", kind="axis", size=8, id="w9x8y7z6q5r4"),
        declare(
            "local",
            "Curve",
            kind="curve",
            axis="B",
            id="p3rt5vwx9z2q",
            limits={"min": 10, "max": 20},
        ),
    )
    bag = verdict(before, after)
    assert checks(bag) == ["changed-interface"], messages(bag)


def test_a_stale_reference_through_a_reused_name_says_so(tree):
    """The discriminating case a same-text comparison cannot tell apart from no change at all.

    The curve's own declaration is untouched - it still spells ``"axis": "A"`` on both sides -
    but 'A' was freed by a rename (old 'A' became 'R') and immediately reused by a different
    axis (old 'Q' became 'A'), so the curve is silently rebound to an object it never named.
    Printing ``axis=A != axis=A`` would read as nothing having changed; the message has to
    name what actually happened instead.
    """
    before = one_component(
        tree,
        "before",
        declare("local", "A", kind="axis", size=8, id="k7m2q9xr4t8w"),
        declare("local", "Q", kind="axis", size=8, id="b4n6p8qs2v4w"),
        declare("local", "C", kind="curve", axis="A", id="p3rt5vwx9z2q"),
    )
    after = one_component(
        tree,
        "after",
        declare("local", "R", kind="axis", size=8, id="k7m2q9xr4t8w"),
        declare("local", "A", kind="axis", size=8, id="b4n6p8qs2v4w"),
        declare("local", "C", kind="curve", axis="A", id="p3rt5vwx9z2q"),
    )
    bag = verdict(before, after)
    findings = [diagnostic for diagnostic in bag if diagnostic.check == "changed-interface"]
    assert len(findings) == 1, messages(bag)
    assert "axis=A (now names a different object) != axis=A" in findings[0].render(), messages(bag)


def test_a_renamed_instance_keeps_its_array_elements_paired(tree):
    """A leaf's identity is its instance's id together with the part of its path below the
    instance, so ``Inlet[2].value`` stays paired with itself - not with a neighbouring
    element - when the instance, not the member, is renamed.
    """
    cell_type = {
        "types": [
            {
                "type": "struct",
                "name": "Cell_t",
                "members": [
                    {
                        "name": "value",
                        "member": "value",
                        "datatype": "uint16",
                        "conversion": {"kind": "identity"},
                    }
                ],
            }
        ]
    }
    write_tree(
        tree,
        {
            "before.ddd.json": project("P", "t.ddd.json", "before-a.ddd.json"),
            "after.ddd.json": project("P", "t.ddd.json", "after-a.ddd.json"),
            "t.ddd.json": cell_type,
            "before-a.ddd.json": component(
                "A",
                declare("local", "Inlet", typename="Cell_t", dimensions=[3], id="k7m2q9xr4t8w"),
            ),
            "after-a.ddd.json": component(
                "A",
                declare("local", "Sensor", typename="Cell_t", dimensions=[3], id="k7m2q9xr4t8w"),
            ),
        },
    )
    bag = verdict(resolve(tree, "before.ddd.json"), resolve(tree, "after.ddd.json"))
    assert checks(bag) == ["renamed-object"] * 3, messages(bag)
    assert "'Inlet[2].value'" in messages(bag) and "'Sensor[2].value'" in messages(bag)


def test_a_baseline_whose_identities_collide_drops_no_object(tree):
    """``duplicate-id`` refuses this inside a project, but a baseline is read back rather than
    re-checked, so an archive written with that check relaxed - or edited by hand - can carry a
    collision anyway.

    Indexed naively the later entry wins: ``B`` would pair with the candidate's ``A`` and be
    reported as a rename, and ``A`` - present in both deliveries - would fall through to a
    removal. Two wrong findings about objects that did not move, caused by a defect in the file
    the baseline was read from. Excluding the collided identity leaves both entries to pair on
    their names, and only ``B``, which really is gone, is reported.
    """
    before = one_component(
        tree,
        "before",
        declare("local", "A", id="k7m2q9xr4t8w"),
        declare("local", "B", id="k7m2q9xr4t8w"),
    )
    after = one_component(tree, "after", declare("local", "A", id="k7m2q9xr4t8w"))
    bag = verdict(before, after)
    assert checks(bag) == ["removed-unused-object"], messages(bag)
    assert "'B' is gone" in messages(bag)


def test_a_mixed_regime_pairs_each_object_by_what_it_carries(tree):
    """The half-migrated delivery, which is what most of a migration actually looks like.

    One object has adopted an id and its neighbour has not. The first pairs on its identity and
    reports the rename; the second pairs by name exactly as it did before ids existed, and
    reports its own change. Neither regime disturbs the other.
    """
    before = one_component(
        tree,
        "before",
        declare("local", "FiltGain", id="k7m2q9xr4t8w"),
        declare("local", "Untouched", "uint8"),
    )
    after = one_component(
        tree,
        "after",
        declare("local", "FilterGain", id="k7m2q9xr4t8w"),
        declare("local", "Untouched", "uint16"),
    )
    bag = verdict(before, after)
    assert sorted(checks(bag)) == ["changed-interface", "renamed-object"], messages(bag)


def test_two_instances_sharing_a_name_under_different_ids_are_not_paired(tree):
    """The same-name-different-id refusal reaches a leaf as it does a plain object.

    ``Inlet`` names a different variable in the two deliveries, so its members are not the same
    places either. The pairing refuses them rather than comparing one against the other, and
    ``reused-name`` says why the spelling no longer means what a dataset thinks it means.
    """
    cell_type = {
        "types": [
            {
                "type": "struct",
                "name": "Cell_t",
                "members": [
                    {
                        "name": "value",
                        "member": "value",
                        "datatype": "uint16",
                        "conversion": {"kind": "identity"},
                    }
                ],
            }
        ]
    }
    write_tree(
        tree,
        {
            "before.ddd.json": project("P", "t.ddd.json", "before-a.ddd.json"),
            "after.ddd.json": project("P", "t.ddd.json", "after-a.ddd.json"),
            "t.ddd.json": cell_type,
            "before-a.ddd.json": component(
                "A", declare("local", "Inlet", typename="Cell_t", id="k7m2q9xr4t8w")
            ),
            "after-a.ddd.json": component(
                "A", declare("local", "Inlet", typename="Cell_t", id="p3rt5vwx9z2q")
            ),
        },
    )
    bag = verdict(resolve(tree, "before.ddd.json"), resolve(tree, "after.ddd.json"))
    assert sorted(checks(bag)) == ["added-object", "removed-unused-object", "reused-name"], (
        messages(bag)
    )
    assert "'Inlet.value'" in messages(bag)


def test_an_identical_removal_and_addition_suggest_a_lost_identity(tree):
    """Nothing in one version can see a hand-edited id; this is the only net under it."""
    before = one_component(tree, "before", declare("local", "FiltGain"))
    after = one_component(tree, "after", declare("local", "FilterGain"))
    bag = verdict(before, after)
    assert "removed-unused-object" in checks(bag), messages(bag)
    assert "the id did not travel with it" in messages(bag)


def test_no_such_note_when_the_two_differ(tree):
    before = one_component(tree, "before", declare("local", "FiltGain", "uint8"))
    after = one_component(tree, "after", declare("local", "FilterGain", "uint16"))
    assert "did not travel" not in messages(verdict(before, after))


def test_two_equally_identical_additions_name_neither(tree):
    """Naming either candidate would be a guess dressed as a suggestion, so the note stays
    silent once more than one addition matches equally well - the ``len(same) != 1`` guard
    is the point of the note, not an accident of its implementation.
    """
    before = one_component(tree, "before", declare("local", "FiltGain"))
    after = one_component(
        tree,
        "after",
        declare("local", "FilterGainA"),
        declare("local", "FilterGainB"),
    )
    bag = verdict(before, after)
    findings = [diagnostic for diagnostic in bag if diagnostic.check == "removed-unused-object"]
    assert len(findings) == 1, messages(bag)
    assert findings[0].notes == (), messages(bag)


def test_a_curve_over_a_different_axis_is_not_offered_as_a_lost_identity(tree):
    """``references`` is no field of the interface table, so the note's own filter looks at
    referents by hand - otherwise a curve over axis A and one over axis B, alike in every field the
    table checks, would be offered as the same curve under a new name.
    """
    before = one_component(
        tree,
        "before",
        declare("local", "Ax", "uint16", kind="axis", size=3),
        declare("local", "Ay", "uint16", kind="axis", size=3),
        declare("local", "C", "uint8", kind="curve", axis="Ax"),
    )
    after = one_component(
        tree,
        "after",
        declare("local", "Ax", "uint16", kind="axis", size=3),
        declare("local", "Ay", "uint16", kind="axis", size=3),
        declare("local", "D", "uint8", kind="curve", axis="Ay"),
    )
    bag = verdict(before, after)
    findings = [diagnostic for diagnostic in bag if diagnostic.check == "removed-unused-object"]
    assert len(findings) == 1, messages(bag)
    assert findings[0].notes == (), messages(bag)


def test_the_note_still_fires_when_the_shared_axis_was_only_renamed(tree):
    """Referents are compared through ``_compare_references``, which resolves an identity before
    falling back to a name. A curve that follows its axis through a rename is still offered as a
    possible lost identity of its own - which a raw comparison of the written reference names would
    have missed, since 'Ax' and 'Bx' do not read equal.
    """
    before = one_component(
        tree,
        "before",
        declare("local", "Ax", "uint16", kind="axis", size=3, id="k7m2q9xr4t8w"),
        declare("local", "C", "uint8", kind="curve", axis="Ax"),
    )
    after = one_component(
        tree,
        "after",
        declare("local", "Bx", "uint16", kind="axis", size=3, id="k7m2q9xr4t8w"),
        declare("local", "D", "uint8", kind="curve", axis="Bx"),
    )
    bag = verdict(before, after)
    findings = [diagnostic for diagnostic in bag if diagnostic.check == "removed-unused-object"]
    assert len(findings) == 1, messages(bag)
    assert findings[0].notes, "the note names the identical addition"
    note_text, _ = findings[0].notes[0]
    assert note_text == (
        "'D' was added with an identical interface; if that was a rename, "
        "the id did not travel with it"
    )


def test_a_shared_name_under_different_ids_gets_no_lost_identity_note(tree):
    """A pairing skip is the only way an unpaired removal and an unpaired addition still share a
    name: both sides already agree on what the name is, so there is no rename to hypothesise.
    `reused-name` already says exactly what happened here, at the highest severity this feature
    produces - the note must not contradict it right beside it.
    """
    before = one_component(tree, "before", declare("local", "A", id="k7m2q9xr4t8w"))
    after = one_component(tree, "after", declare("local", "A", id="p3rt5vwx9z2q"))
    bag = verdict(before, after)
    assert set(checks(bag)) == {
        "reused-name",
        "removed-unused-object",
        "added-object",
    }, messages(bag)
    findings = [diagnostic for diagnostic in bag if diagnostic.check == "removed-unused-object"]
    assert len(findings) == 1, messages(bag)
    assert findings[0].notes == (), messages(bag)


def test_a_storage_only_difference_is_not_offered_as_a_lost_identity(tree):
    """Isolates the guard's storage clause: interface and referents agree (there are none),
    only a storage field differs, so this must not be offered as a possible rename either.
    """
    before = one_component(tree, "before", declare("local", "FiltGain", init=1))
    after = one_component(tree, "after", declare("local", "FilterGain", init=2))
    bag = verdict(before, after)
    findings = [diagnostic for diagnostic in bag if diagnostic.check == "removed-unused-object"]
    assert len(findings) == 1, messages(bag)
    assert findings[0].notes == (), messages(bag)


class TestAMemberIsLookedForInItsOwnVariable:
    """A member is the same member only inside the same variable.

    A member has no declaration of its own to carry an id, so its path is all it has to go by, and
    a path begins with the variable's name. Where the name passed to another variable in the same
    delivery the two paths read alike and lie in two objects, and a reader compiled against the
    baseline links to the storage of the other one, which nothing about the build shows.
    """

    LISTED: ClassVar[tuple[dict[str, Any], ...]] = (
        struct_type("Inlet_t", value_member("raw"), value_member("level", "uint8")),
    )
    INLET: ClassVar[dict[str, Any]] = declare("output", "Inlet", typename="Inlet_t", id=ONE)

    def test_a_variable_renamed_onto_a_deleted_ones_name_does_not_inherit_its_members(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``Panel`` reads ``Outlet.level``, at the head of ``Outlet``. The next delivery deletes
        ``Outlet`` and calls ``Inlet`` by its name, with a ``level`` of its own behind ``raw``: the
        old binary links, and reads ``raw``."""
        old = delivered(
            tree,
            "old",
            struct_type("Inlet_t", value_member("raw")),
            struct_type("Outlet_t", value_member("level")),
            Pump=[
                declare("output", "Inlet", typename="Inlet_t", id=ONE),
                declare("output", "Outlet", typename="Outlet_t"),
            ],
            Panel=[declare("input", "Outlet", typename="Outlet_t")],
        )
        new = delivered(
            tree,
            "new",
            struct_type("Inlet_t", value_member("raw"), value_member("level")),
            Pump=[declare("output", "Outlet", typename="Inlet_t", id=ONE)],
            Panel=[declare("input", "Outlet", typename="Inlet_t")],
        )
        assert said(old, new) == [
            f"warning[renamed-object]: 'Inlet.raw' is now called 'Outlet.raw'{MIGRATE}",
            f"error[reused-name]: 'Outlet.level' now names a different object{BINDS}",
            "    note: the object now under it is the baseline's 'Inlet'",
            "error[removed-object]: 'Outlet.level' is gone, but was read by Panel",
            "info[added-object]: 'Outlet.level' is new in P (measurement, produced by Pump)",
        ]
        code, report = ruling(tree, capsys)
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    def test_a_member_a_rename_left_behind_is_gone_whoever_has_its_path_now(
        self, tree: Path
    ) -> None:
        """The same from the other end: ``Outlet`` goes on as ``Exhaust`` without its ``level``,
        and a new ``Outlet`` that has one is not where it went."""
        both = struct_type("Outlet_t", value_member("raw"), value_member("level", "uint8"))
        old = delivered(
            tree,
            "old",
            both,
            Pump=[declare("output", "Outlet", typename="Outlet_t", id=ONE)],
            Panel=[declare("input", "Outlet", typename="Outlet_t")],
        )
        new = delivered(
            tree,
            "new",
            both,
            struct_type("Exhaust_t", value_member("raw")),
            Pump=[
                declare("output", "Exhaust", typename="Exhaust_t", id=ONE),
                declare("output", "Outlet", typename="Outlet_t"),
            ],
            Panel=[declare("input", "Outlet", typename="Outlet_t")],
        )
        assert said(old, new) == [
            "error[changed-interface]: 'Outlet' is not the same object any more (type: 'Exhaust_t' "
            "!= 'Outlet_t', members of Exhaust_t: raw != raw, level), read by Panel",
            "error[renamed-read-object]: 'Outlet.raw' is now called 'Exhaust.raw', read by "
            f"Panel{MIGRATE}",
            f"error[reused-name]: 'Outlet.level' now names a different object{BINDS}",
            "    note: 'Outlet' is now called 'Exhaust'",
            f"error[reused-name]: 'Outlet.raw' now names a different object{BINDS}",
            "    note: 'Outlet.raw' is now called 'Exhaust.raw'",
            "error[removed-object]: 'Outlet.level' is gone, but was read by Panel",
            "info[added-object]: 'Outlet.level' is new in P (measurement, produced by Pump)",
            "info[added-object]: 'Outlet.raw' is new in P (measurement, produced by Pump)",
        ]

    def test_two_variables_that_swap_names_say_where_each_member_went_and_what_is_there(
        self, tree: Path
    ) -> None:
        """Both have a member at the path, so each note names the member and not the variable."""

        def holding(name: str, **ids: str) -> DataDictionary:
            return delivered(
                tree,
                name,
                struct_type("Level_t", value_member("level", "uint8")),
                Pump=[declare("output", v, typename="Level_t", id=one) for v, one in ids.items()],
            )

        old = holding("old", Inlet=ONE, Outlet=OTHER)
        assert said(old, holding("new", Inlet=OTHER, Outlet=ONE)) == [
            f"warning[renamed-object]: 'Inlet.level' is now called 'Outlet.level'{MIGRATE}",
            f"warning[renamed-object]: 'Outlet.level' is now called 'Inlet.level'{MIGRATE}",
            f"error[reused-name]: 'Inlet.level' now names a different object{BINDS}",
            "    note: 'Inlet.level' is now called 'Outlet.level'",
            "    note: the object now under it is the baseline's 'Outlet.level'",
            f"error[reused-name]: 'Outlet.level' now names a different object{BINDS}",
            "    note: 'Outlet.level' is now called 'Inlet.level'",
            "    note: the object now under it is the baseline's 'Inlet.level'",
        ]

    def test_the_variables_that_come_and_go_are_told_in_the_order_of_their_names(
        self, tree: Path
    ) -> None:
        """Twelve at once, listed backwards and every other one a structure, which a dictionary
        keeps apart, so that no order they are found in is this one."""
        names = [f"V{letter}" for letter in "abcdefghijkl"]
        structured = names[1::2]
        one = struct_type("One_t", value_member("x"))
        none = delivered(tree, "none", one, Pump=[])
        twelve = delivered(
            tree,
            "twelve",
            one,
            Pump=[
                declare("output", name, **({"typename": "One_t"} if name in structured else {}))
                for name in reversed(names)
            ],
        )
        told = [f"{name}.x" if name in structured else name for name in names]
        assert said(none, twelve) == [
            f"info[added-object]: '{name}' is new in P (measurement, produced by Pump)"
            for name in told
        ]
        assert said(twelve, none) == [
            f"warning[removed-unused-object]: '{name}' is gone{UNREAD}" for name in told
        ]

    def unlisted(self, tree: Path, name: str, variable: str, **identity: str) -> DataDictionary:
        """A dictionary edited by hand: the members are there, and the variable they are of is
        not. DDD writes no such file, and compares one all the same."""
        dictionary = delivered(
            tree,
            name,
            *self.LISTED,
            Pump=[declare("output", variable, typename="Inlet_t", **identity)],
        )
        assert [leaf.instance for leaf in dictionary.leaves] == [variable, variable]
        return dictionary.model_copy(update={"instances": ()})

    def test_members_of_a_variable_no_entry_lists_are_compared_by_what_they_state(
        self, tree: Path
    ) -> None:
        """Each member names its variable and states its id, which is what the pairing asks of
        one: the same variable, renamed under its id, gone, and replaced by another."""
        old = self.unlisted(tree, "old", "Inlet", id=ONE)
        assert said(old, old) == []
        assert said(old, delivered(tree, "kept", *self.LISTED, Pump=[self.INLET])) == []
        assert said(delivered(tree, "kept", *self.LISTED, Pump=[self.INLET]), old) == []
        assert said(old, self.unlisted(tree, "new", "Sensor", id=ONE)) == [
            f"warning[renamed-object]: 'Inlet.level' is now called 'Sensor.level'{MIGRATE}",
            f"warning[renamed-object]: 'Inlet.raw' is now called 'Sensor.raw'{MIGRATE}",
        ]
        assert said(old, self.unlisted(tree, "new", "Inlet", id=OTHER), "reused-name=ignore") == [
            f"warning[removed-unused-object]: 'Inlet.level' is gone{UNREAD}",
            f"warning[removed-unused-object]: 'Inlet.raw' is gone{UNREAD}",
            "info[added-object]: 'Inlet.level' is new in P (measurement, produced by Pump)",
            "info[added-object]: 'Inlet.raw' is new in P (measurement, produced by Pump)",
        ]

    def test_a_naming_sweep_over_structured_variables_compares_in_seconds(self) -> None:
        """Twelve thousand structured variables of two members, every one renamed under its id:
        the work is a pass over the members, a quarter of a second here and a second where coverage
        follows every line. Looking through all of them for each variable takes a quarter of a
        minute, and the bound is between the two. It is on the processor's time, which a machine
        busy with something else adds little to."""

        def side(prefix: str) -> DataDictionary:
            instances = tuple(
                ResolvedInstance(
                    name=f"{prefix}V{number}",
                    id=f"{number:012d}",
                    type="Inlet_t",
                    kind=ObjectKind.MEASUREMENT,
                )
                for number in range(12000)
            )
            leaves = tuple(
                ResolvedLeaf(
                    path=f"{entry.name}.{member}",
                    instance=entry.name,
                    instance_id=entry.id,
                    kind=ObjectKind.MEASUREMENT,
                    datatype=Datatype.UINT8,
                    conversion=IdentityConversion(),
                    limits=Limits(min=0, max=255),
                )
                for entry in instances
                for member in ("level", "raw")
            )
            return DataDictionary(name="P", instances=instances, leaves=leaves)

        baseline, candidate = side(""), side("x_")
        bag = DiagnosticBag()
        start = time.process_time()
        compare(baseline, candidate, bag)
        elapsed = time.process_time() - start
        assert elapsed < 10.0, f"the sweep took {elapsed:.1f} s"
        assert checks(bag) == ["renamed-object"] * 24000


class TestAReferenceFollowsThePairing:
    """Whether two references name one object is what the pairing says of the two names.

    Asked of the two ids alone, a name that passed to another object read as the same reference
    wherever either of the two objects states no id, which is where most projects stand: the
    curve is interpolated over another axis, and nothing at the curve says so.
    """

    @staticmethod
    def axis(name: str, first: int, **identity: str) -> dict[str, Any]:
        points = [first, first + 1, first + 2]
        return declare("output", name, kind="axis", size=3, init=points, **identity)

    @staticmethod
    def torque(scope: str, axis: str) -> dict[str, Any]:
        return declare(scope, "Torque", kind="curve", axis=axis)

    def delivery(self, tree: Path, name: str, *axes: dict[str, Any]) -> DataDictionary:
        """``Torque`` runs over ``Speed_ax``, whatever that names, and ``Panel`` reads it."""
        return delivered(
            tree,
            name,
            Pump=[*axes, self.torque("output", "Speed_ax")],
            Panel=[self.torque("input", "Speed_ax")],
        )

    @pytest.mark.parametrize("newcomer", [{}, {"id": OTHER}], ids=["silent", "identified"])
    @pytest.mark.parametrize("policy", [(), ("reused-name=warning",)], ids=["default", "relaxed"])
    def test_a_name_freed_by_a_rename_is_another_axis_whatever_the_newcomer_states(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        newcomer: dict[str, str],
        policy: tuple[str, ...],
    ) -> None:
        old = self.delivery(tree, "old", self.axis("Speed_ax", 1, id=ONE))
        new = self.delivery(
            tree, "new", self.axis("Old_ax", 1, id=ONE), self.axis("Speed_ax", 7, **newcomer)
        )
        reused = "warning" if policy else "error"
        assert said(old, new, *policy) == [
            f"warning[renamed-object]: 'Speed_ax' is now called 'Old_ax'{MIGRATE}",
            "error[changed-interface]: 'Torque' is not the same object any more (references: "
            "axis=Speed_ax (now names a different object) != axis=Speed_ax), read by Panel",
            f"{reused}[reused-name]: 'Speed_ax' now names a different object{BINDS}",
            "    note: 'Speed_ax' is now called 'Old_ax'",
            "info[added-object]: 'Speed_ax' is new in P (axis, produced by Pump)",
        ]
        code, report = ruling(tree, capsys, *(f"-W{relaxed}" for relaxed in policy))
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    def test_a_name_taken_by_a_rename_is_another_axis_whatever_the_one_gone_stated(
        self, tree: Path
    ) -> None:
        """The other end: the axis that went stated no id, and the one that took its name does."""
        old = self.delivery(
            tree, "old", self.axis("Speed_ax", 1), self.axis("Load_ax", 7, id=OTHER)
        )
        new = self.delivery(tree, "new", self.axis("Speed_ax", 7, id=OTHER))
        assert said(old, new, "reused-name=warning") == [
            f"warning[renamed-object]: 'Load_ax' is now called 'Speed_ax'{MIGRATE}",
            "error[changed-interface]: 'Torque' is not the same object any more (references: "
            "axis=Speed_ax (now names a different object) != axis=Speed_ax), read by Panel",
            f"warning[reused-name]: 'Speed_ax' now names a different object{BINDS}",
            "    note: the object now under it is the baseline's 'Load_ax'",
            f"warning[removed-unused-object]: 'Speed_ax' is gone{UNREAD}",
        ]

    def test_a_curve_moved_between_two_axes_of_one_id_is_a_changed_interface(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """An id two objects claim is no identity, so the two pair by their names - and a curve
        moved from the one to the other is over another axis, though the two ids read alike."""
        axes = [self.axis("Ax", 1, id=ONE), self.axis("Bx", 5, id=ONE)]
        old = delivered(tree, "old", Pump=[*axes, self.torque("output", "Ax")])
        new = delivered(tree, "new", Pump=[*axes, self.torque("output", "Bx")])
        assert said(old, new) == [
            "error[changed-interface]: 'Torque' is not the same object any more "
            "(references: axis=Bx != axis=Ax)"
        ]
        code, report = ruling(tree, capsys, "-W", "duplicate-id=ignore")
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    def test_a_reference_to_an_object_one_side_does_not_hold_compares_by_its_spelling(
        self, tree: Path
    ) -> None:
        """A dictionary edited by hand, and the axis is all it lost: the curve says nothing of
        it, the axis being its own finding on the side that knows it."""
        whole = self.delivery(tree, "old", self.axis("Speed_ax", 1))
        without = whole.model_copy(
            update={"objects": tuple(o for o in whole.objects if o.name != "Speed_ax")}
        )
        assert said(whole, without) == [
            f"warning[removed-unused-object]: 'Speed_ax' is gone{UNREAD}"
        ]
        assert said(without, whole) == [
            "info[added-object]: 'Speed_ax' is new in P (axis, produced by Pump)"
        ]


class TestAVariableThatSharesNoMemberPathIsSaidAtTheVariable:
    """What the members say of a variable is said by nobody where no member is on both sides.

    A rename and a reused name are said at the path of each member the two variables share, since
    that is the spelling a dataset is keyed by. Two structures with no path in common left both
    unsaid: a name handed to another object replaced the one before it, and a variable renamed
    together with its members was missing from the migration map.
    """

    INLET: ClassVar[dict[str, Any]] = struct_type(
        "Inlet_t", value_member("latest"), value_member("raw", "sint32")
    )
    FAN: ClassVar[dict[str, Any]] = struct_type("Fan_t", value_member("duty", "uint8"))
    BUS: ClassVar[tuple[dict[str, Any], ...]] = (
        {"type": "external", "name": "Ha_t", "header": "ha.h"},
        struct_type("Bus_t", value_member("h", typename="Ha_t")),
    )

    def state(
        self, tree: Path, name: str, typename: str, *, variable: str = "State", **identity: str
    ) -> DataDictionary:
        """One variable of one of the three structures, which ``Panel`` reads."""
        return delivered(
            tree,
            name,
            self.INLET,
            self.FAN,
            *self.BUS,
            Pump=[declare("output", variable, typename=typename, **identity)],
            Panel=[declare("input", variable, typename=typename)],
        )

    def test_a_name_taken_by_a_structure_of_other_members_is_a_reused_name(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = delivered(
            tree,
            "old",
            self.INLET,
            Pump=[declare("output", "State", typename="Inlet_t", id=ONE)],
        )
        new = delivered(
            tree,
            "new",
            self.FAN,
            Pump=[declare("output", "State", typename="Fan_t", id=OTHER)],
        )
        assert said(old, new) == [
            f"error[reused-name]: 'State' now names a different object{BINDS}",
            f"warning[removed-unused-object]: 'State.latest' is gone{UNREAD}",
            f"warning[removed-unused-object]: 'State.raw' is gone{UNREAD}",
            "info[added-object]: 'State.duty' is new in P (measurement, produced by Pump)",
        ]
        code, report = ruling(tree, capsys)
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    @pytest.mark.parametrize(
        ("before", "after", "gone", "new"),
        [
            ("Bus_t", "Fan_t", "State", "State.duty"),
            ("Fan_t", "Bus_t", "State.duty", "State"),
        ],
    )
    def test_a_name_passing_to_or_from_a_variable_without_a_leaf_is_said_once(
        self, tree: Path, before: str, after: str, gone: str, new: str
    ) -> None:
        assert said(
            self.state(tree, "old", before, id=ONE), self.state(tree, "new", after, id=OTHER)
        ) == [
            f"error[reused-name]: 'State' now names a different object{BINDS}",
            f"error[removed-object]: '{gone}' is gone, but was read by Panel",
            f"info[added-object]: '{new}' is new in P (measurement, produced by Pump)",
        ]

    def test_a_name_is_said_at_the_paths_the_two_share_and_not_at_the_variable(
        self, tree: Path
    ) -> None:
        """The control: one path in common of three, and that path says it."""
        old = self.state(tree, "old", "Inlet_t", id=ONE)
        new = delivered(
            tree,
            "new",
            struct_type("Fan_t", value_member("duty", "uint8"), value_member("raw", "uint8")),
            Pump=[declare("output", "State", typename="Fan_t", id=OTHER)],
        )
        assert [line for line in said(old, new) if "[reused-name]" in line] == [
            f"error[reused-name]: 'State.raw' now names a different object{BINDS}"
        ]

    @pytest.mark.parametrize("read", [False, True], ids=["unread", "read"])
    def test_a_variable_renamed_with_every_member_of_it_is_a_rename_at_the_variable(
        self, tree: Path, capsys: pytest.CaptureFixture[str], read: bool
    ) -> None:
        def delivery(name: str, variable: str, member: dict[str, Any]) -> DataDictionary:
            panel = [declare("input", variable, typename="Inlet_t")] if read else []
            return delivered(
                tree,
                name,
                struct_type("Inlet_t", member),
                Pump=[declare("output", variable, typename="Inlet_t", id=ONE)],
                Panel=panel,
            )

        old = delivery("old", "State", value_member("latest"))
        new = delivery("new", "Status", value_member("newest", "uint8"))
        by = ", read by Panel" if read else ""
        renamed = "error[renamed-read-object]" if read else "warning[renamed-object]"
        gone = (
            "error[removed-object]: 'State.latest' is gone, but was read by Panel"
            if read
            else f"warning[removed-unused-object]: 'State.latest' is gone{UNREAD}"
        )
        assert said(old, new) == [
            "error[changed-interface]: 'State' is not the same object any more (members of "
            f"Inlet_t: newest != latest){by}",
            f"{renamed}: 'State' is now called 'Status'{by}{MIGRATE}",
            gone,
            "info[added-object]: 'Status.newest' is new in P (measurement, produced by Pump)",
        ]
        out = tree / "renames.json"
        ruling(tree, capsys, "--renames", str(out))
        assert json.loads(out.read_text(encoding="utf-8")) == [
            {"id": ONE, "from": "State", "to": "Status"}
        ]


class TestAVariableThatChangesFormIsOneVariable:
    """A plain object and a structured one are two forms of one thing, a variable.

    A ``uint8`` of flags that becomes a structure of bits is what every reader's header declares
    under the same name with another type, as a ``uint8`` that becomes a ``uint16`` is. Compared
    in two maps, one for each form, it read as an object gone and some members new, and where
    nobody had declared an input of it that was a replacement.
    """

    FLAGS: ClassVar[dict[str, Any]] = struct_type(
        "Flags_t", bits_member("ready", "uint8"), bits_member("fault", "uint8", bits=2)
    )
    PLAIN: ClassVar[dict[str, Any]] = {"datatype": "uint8"}
    STRUCTURED: ClassVar[dict[str, Any]] = {"typename": "Flags_t"}
    LEAVES: ClassVar[tuple[str, str]] = ("fault", "ready")
    PLACES: ClassVar[dict[str, Any]] = {
        "rasters": [{"raster": "10ms", "event": 1, "cycle": "10ms"}],
        "sections": [
            {"section": name, "access": "read-write", "alignment": 4} for name in (".fast", ".slow")
        ],
    }

    def delivery(
        self,
        tree: Path,
        name: str,
        form: dict[str, Any],
        *,
        variable: str = "Flags",
        read: bool = True,
        condition: str | None = None,
        producer: str = "Pump",
        **definition: Any,
    ) -> DataDictionary:
        """``Pump`` writes the one variable and ``Panel`` reads it. What only a producer may state
        reaches the reader's declaration nowhere."""
        theirs = {"id", "section", "raster", "init", "limits", "a2l"}
        shared = {key: value for key, value in definition.items() if key not in theirs}
        output = declare("output", variable, condition=condition, **form, **definition)
        return delivered(
            tree,
            name,
            self.FLAGS,
            vocabulary=self.PLACES,
            **{producer: [output]},
            Panel=[declare("input", variable, condition=condition, **form, **shared)]
            if read
            else [],
        )

    def brought(self, variable: str = "Flags") -> list[str]:
        """The leaves the structure brings."""
        return [
            f"info[added-object]: '{variable}.{leaf}' is new in P (measurement, produced by Pump)"
            for leaf in self.LEAVES
        ]

    def taken(self, variable: str = "Flags") -> list[str]:
        """The leaves it takes away with it, each read by ``Panel``."""
        return [
            f"error[removed-object]: '{variable}.{leaf}' is gone, but was read by Panel"
            for leaf in self.LEAVES
        ]

    @pytest.mark.parametrize("identity", [{}, {"id": ONE}], ids=["by name", "by id"])
    def test_a_plain_object_that_becomes_a_structure_is_a_changed_interface(
        self, tree: Path, capsys: pytest.CaptureFixture[str], identity: dict[str, str]
    ) -> None:
        old = self.delivery(tree, "old", self.PLAIN, **identity)
        new = self.delivery(tree, "new", self.STRUCTURED, **identity)
        assert said(old, new) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: structure 'Flags_t' != plain uint8), read by Panel",
            *self.brought(),
        ]
        code, report = ruling(tree, capsys)
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    @pytest.mark.parametrize("identity", [{}, {"id": ONE}], ids=["by name", "by id"])
    def test_a_structure_that_becomes_a_plain_object_is_one_too(
        self, tree: Path, identity: dict[str, str]
    ) -> None:
        old = self.delivery(tree, "old", self.STRUCTURED, **identity)
        new = self.delivery(tree, "new", self.PLAIN, **identity)
        assert said(old, new) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: plain uint8 != structure 'Flags_t'), read by Panel",
            *self.taken(),
        ]

    def test_an_object_nobody_reads_is_refused_as_well(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """What was a replacement: a declaration nobody states an input of, which every header
        that declares it still carries."""
        old = self.delivery(tree, "old", self.PLAIN, read=False, id=ONE)
        new = self.delivery(tree, "new", self.STRUCTURED, read=False, id=ONE)
        assert said(old, new) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: structure 'Flags_t' != plain uint8)",
            *self.brought(),
        ]
        code, report = ruling(tree, capsys)
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    def test_another_id_under_the_name_is_a_reused_name_whichever_form_it_has(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Two forms under two ids are two variables, and the name is what a dataset binds to: said
        once at the variable, since no member of the one answers to anything in the other."""
        old = self.delivery(tree, "old", self.PLAIN, id=ONE)
        new = self.delivery(tree, "new", self.STRUCTURED, id=OTHER)
        assert said(old, new) == [
            f"error[reused-name]: 'Flags' now names a different object{BINDS}",
            "error[removed-object]: 'Flags' is gone, but was read by Panel",
            *self.brought(),
        ]
        assert said(new, old) == [
            f"error[reused-name]: 'Flags' now names a different object{BINDS}",
            *self.taken(),
            "info[added-object]: 'Flags' is new in P (measurement, produced by Pump)",
        ]
        code, report = ruling(tree, capsys, "-W", "removed-object=ignore")
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    @pytest.mark.parametrize("read", [False, True], ids=["unread", "read"])
    def test_a_rename_with_the_change_of_form_is_one_rename_at_the_variable(
        self, tree: Path, capsys: pytest.CaptureFixture[str], read: bool
    ) -> None:
        old = self.delivery(tree, "old", self.PLAIN, read=read, id=ONE)
        new = self.delivery(tree, "new", self.STRUCTURED, variable="Status", read=read, id=ONE)
        by = ", read by Panel" if read else ""
        check = "error[renamed-read-object]" if read else "warning[renamed-object]"
        assert said(old, new) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            f"(form: structure 'Flags_t' != plain uint8){by}",
            f"{check}: 'Flags' is now called 'Status'{by}{MIGRATE}",
            *self.brought("Status"),
        ]
        back = said(new, old)
        assert f"{check}: 'Status' is now called 'Flags'{by}{MIGRATE}" in back
        assert len([line for line in back if "is now called" in line]) == 1
        out = tree / "renames.json"
        ruling(tree, capsys, "--renames", str(out))
        assert json.loads(out.read_text(encoding="utf-8")) == [
            {"id": ONE, "from": "Flags", "to": "Status"}
        ]

    @pytest.mark.parametrize(
        ("before", "after", "within", "beside"),
        [
            # Turned on for an object somebody reads, it is how that reader may reach it.
            ({}, {"volatile": True}, ", volatile: true != false", None),
            ({"volatile": True}, {}, "", "volatile: false != true"),
            ({}, {"section": ".fast"}, "", "section: .fast != none"),
            ({"raster": "10ms"}, {}, "", "raster: none != 10ms"),
            (
                {"section": ".fast", "raster": "10ms"},
                {"section": ".slow", "volatile": True},
                ", volatile: true != false",
                "section: .slow != .fast, raster: none != 10ms",
            ),
            ({}, {"kind": "parameter"}, ", kind: parameter != measurement", None),
        ],
    )
    @pytest.mark.parametrize("reverse", [False, True], ids=["to a structure", "to an object"])
    def test_what_both_forms_state_at_the_variable_is_compared_as_ever(
        self,
        tree: Path,
        before: dict[str, Any],
        after: dict[str, Any],
        within: str,
        beside: str | None,
        reverse: bool,
    ) -> None:
        one, other = (self.STRUCTURED, self.PLAIN) if reverse else (self.PLAIN, self.STRUCTURED)
        old = self.delivery(tree, "old", one, **before)
        new = self.delivery(tree, "new", other, **after)
        form = (
            "form: plain uint8 != structure 'Flags_t'"
            if reverse
            else "form: structure 'Flags_t' != plain uint8"
        )
        lines = said(old, new)
        assert lines[0] == (
            f"error[changed-interface]: 'Flags' is not the same object any more ({form}{within}), "
            "read by Panel"
        )
        stored = [f"warning[changed-storage]: 'Flags': {beside}"] if beside else []
        assert lines[1 : 1 + len(stored)] == stored
        assert len(lines) == 1 + len(stored) + len(self.LEAVES)

    def test_volatile_turned_on_for_a_variable_nobody_reads_is_storage(self, tree: Path) -> None:
        old = self.delivery(tree, "old", self.PLAIN, read=False)
        new = self.delivery(tree, "new", self.STRUCTURED, read=False, volatile=True)
        assert said(old, new) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: structure 'Flags_t' != plain uint8)",
            "warning[changed-storage]: 'Flags': volatile: true != false",
            *self.brought(),
        ]

    def test_a_shape_that_goes_or_stays_with_the_form(self, tree: Path) -> None:
        """An array of flags folded into one structure loses its shape, which the one finding
        says; an array of four that becomes four structures keeps it."""
        old = self.delivery(tree, "old", self.PLAIN, dimensions=[4])
        assert said(old, self.delivery(tree, "new", self.STRUCTURED)) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: structure 'Flags_t' != plain uint8, shape: scalar != [4]), read by Panel",
            *self.brought(),
        ]
        four = said(old, self.delivery(tree, "new", self.STRUCTURED, dimensions=[4]))
        assert four[0] == (
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: structure 'Flags_t' != plain uint8), read by Panel"
        )
        assert len(four) == 1 + 4 * len(self.LEAVES)

    def test_the_changes_are_told_in_the_order_of_the_names_and_not_of_the_forms(
        self, tree: Path
    ) -> None:
        """A dictionary lists its plain objects and its structured variables apart."""
        forms = {"A": self.PLAIN, "B": self.STRUCTURED, "C": self.PLAIN, "D": self.STRUCTURED}
        others = {"A": self.STRUCTURED, "B": self.PLAIN, "C": self.STRUCTURED, "D": self.PLAIN}
        old, new = (
            delivered(
                tree,
                name,
                self.FLAGS,
                Pump=[declare("output", variable, **form) for variable, form in held.items()],
            )
            for name, held in (("old", forms), ("new", others))
        )
        changed = [line for line in said(old, new) if line.startswith("error[changed-interface]")]
        assert [line.split("'")[1] for line in changed] == ["A", "B", "C", "D"]

    def test_a_shape_a_constant_spells_now_is_told_with_the_form(self, tree: Path) -> None:
        """Both sides record how the dimension is spelled, so the same size under another spelling
        is a change of the shape, as it is of an object that keeps its form."""
        old = delivered(tree, "old", Pump=[declare("output", "Flags", dimensions=[4])])
        new = delivered(
            tree,
            "new",
            self.FLAGS,
            vocabulary={"constants": [{"name": "N", "value": 4}]},
            Pump=[declare("output", "Flags", dimensions=["N"], **self.STRUCTURED)],
        )
        assert said(old, new)[0] == (
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: structure 'Flags_t' != plain uint8, shape: [N=4] != [4])"
        )

    def test_a_shape_no_baseline_spelled_is_compared_by_its_size(self, tree: Path) -> None:
        """A dictionary at format 3 recorded no spelling of a dimension, so a constant that
        names the same size is no change of the shape, and another size is one."""
        four = declare("output", "Flags", dimensions=[4], **self.PLAIN)
        old = without_spellings(delivered(tree, "old", Pump=[four]))
        for size, shape in ((4, ""), (2, ", shape: [N=2] != [4]")):
            new = delivered(
                tree,
                "new",
                self.FLAGS,
                vocabulary={"constants": [{"name": "N", "value": size}]},
                Pump=[declare("output", "Flags", dimensions=["N"], **self.STRUCTURED)],
            )
            assert said(old, new)[0] == (
                "error[changed-interface]: 'Flags' is not the same object any more "
                f"(form: structure 'Flags_t' != plain uint8{shape})"
            )

    def test_a_local_object_that_changes_form_and_is_shared_says_both_in_one(
        self, tree: Path
    ) -> None:
        local = delivered(tree, "old", self.FLAGS, Pump=[declare("local", "Flags", **self.PLAIN)])
        assert said(local, self.delivery(tree, "new", self.STRUCTURED, read=False)) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: structure 'Flags_t' != plain uint8, local: false != true)",
            *self.brought(),
        ]

    def test_the_producer_and_the_condition_are_findings_of_their_own(self, tree: Path) -> None:
        old = self.delivery(tree, "old", self.PLAIN)
        moved = self.delivery(
            tree, "new", self.STRUCTURED, producer="Fan", condition="defined(TURBO)"
        )
        assert said(old, moved) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: structure 'Flags_t' != plain uint8), read by Panel",
            "warning[changed-owner]: 'Flags' is now produced by Fan instead of Pump",
            "error[narrowed-condition]: 'Flags': condition none became 'defined(TURBO)', so it is "
            "now absent from every build where that condition is false; read by Panel, whose "
            "builds do not link there",
            *[line.replace("Pump", "Fan") for line in self.brought()],
        ]
        assert said(moved, old)[1:3] == [
            "warning[changed-owner]: 'Flags' is now produced by Pump instead of Fan",
            "warning[changed-condition]: 'Flags': condition 'defined(TURBO)' became none, so it "
            "is now present in every build",
        ]

    def test_what_a_structure_leaves_to_its_members_is_not_compared(self, tree: Path) -> None:
        """Limits, an initial value and an entry in the a2l are what a plain object states and a
        structure does not, so there is nothing to hold them against."""
        old = self.delivery(
            tree,
            "old",
            self.PLAIN,
            init=3,
            limits={"min": 0, "max": 3},
            a2l={"export": False, "format": "%8.2"},
        )
        new = self.delivery(tree, "new", self.STRUCTURED)
        assert said(old, new) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: structure 'Flags_t' != plain uint8), read by Panel",
            *self.brought(),
        ]
        assert said(new, old) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: plain uint8 != structure 'Flags_t'), read by Panel",
            *self.taken(),
        ]

    def test_a_baseline_from_before_ids_pairs_the_two_forms_by_name(self, tree: Path) -> None:
        old = dumped_at(self.delivery(tree, "old", self.PLAIN), 5)
        new = self.delivery(tree, "new", self.STRUCTURED, id=ONE)
        assert said(old, new) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: structure 'Flags_t' != plain uint8), read by Panel",
            *self.brought(),
        ]

    def test_a_structure_without_a_leaf_changes_form_as_any_other(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Nothing it holds is in the dictionary, so nothing is brought and nothing taken."""
        bus = (
            {"type": "external", "name": "Ha_t", "header": "ha.h"},
            struct_type("Bus_t", value_member("h", typename="Ha_t")),
        )
        old = delivered(tree, "old", *bus, Pump=[declare("output", "Bus", id=ONE)])
        new = delivered(
            tree, "new", *bus, Pump=[declare("output", "Can", typename="Bus_t", id=ONE)]
        )
        assert said(old, new) == [
            "error[changed-interface]: 'Bus' is not the same object any more "
            "(form: structure 'Bus_t' != plain uint8)",
            f"warning[renamed-object]: 'Bus' is now called 'Can'{MIGRATE}",
        ]
        assert said(new, old) == [
            "error[changed-interface]: 'Can' is not the same object any more "
            "(form: plain uint8 != structure 'Bus_t')",
            f"warning[renamed-object]: 'Can' is now called 'Bus'{MIGRATE}",
        ]

    def test_a_component_read_alone_says_whom_it_knows(self, tree: Path) -> None:
        """An input that changed form names its one reader; an output says that its readers are
        not known, and the leaves a structure took away with it are graded each by its side."""
        old_panel = delivered(tree, "old", Panel=[declare("input", "Flags", **self.PLAIN)])
        new_panel = delivered(
            tree, "new", self.FLAGS, Panel=[declare("input", "Flags", **self.STRUCTURED)]
        )
        assert said(old_panel, new_panel, alone=True) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: structure 'Flags_t' != plain uint8), read by Panel",
            *[line.replace("by Pump", "by nobody") for line in self.brought()],
        ]
        assert said(new_panel, old_panel, alone=True) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            "(form: plain uint8 != structure 'Flags_t'), read by Panel",
            *[
                f"info[removed-input]: 'Flags.{leaf}' is no longer read by Panel; the component "
                "stops reading it, which harms nobody"
                for leaf in self.LEAVES
            ],
        ]
        old_pump = delivered(
            tree, "old", self.FLAGS, Pump=[declare("output", "Flags", **self.STRUCTURED)]
        )
        new_pump = delivered(tree, "new", Pump=[declare("output", "Flags", **self.PLAIN)])
        unknown = f"; {NOT_KNOWN}"
        assert said(old_pump, new_pump, alone=True) == [
            "error[changed-interface]: 'Flags' is not the same object any more "
            f"(form: plain uint8 != structure 'Flags_t'){unknown}",
            *[f"error[removed-object]: 'Flags.{leaf}' is gone{unknown}" for leaf in self.LEAVES],
        ]

    def swapped(self, tree: Path, name: str, **forms: tuple[dict[str, Any], str]) -> DataDictionary:
        """``Pump`` writes each of these variables, in its form and under its id."""
        return delivered(
            tree,
            name,
            self.FLAGS,
            Pump=[
                declare("output", variable, id=identity, **form)
                for variable, (form, identity) in forms.items()
            ],
        )

    def test_an_id_that_a_variable_of_each_form_claims_is_no_identity(self, tree: Path) -> None:
        """The two forms share one space of ids, so two entries that claim one id pair by their
        names, as two plain objects do. Were the later one to win it, ``B`` would have gone on as
        ``A``, under another name and in another form, and the ``A`` nobody touched would be gone.
        """
        old = self.swapped(tree, "old", A=(self.PLAIN, ONE), B=(self.STRUCTURED, ONE))
        new = self.swapped(tree, "new", A=(self.PLAIN, ONE))
        assert said(old, new) == [
            f"warning[removed-unused-object]: 'B.fault' is gone{UNREAD}",
            f"warning[removed-unused-object]: 'B.ready' is gone{UNREAD}",
        ]
        assert said(new, old) == [
            "info[added-object]: 'B.fault' is new in P (measurement, produced by Pump)",
            "info[added-object]: 'B.ready' is new in P (measurement, produced by Pump)",
        ]

    def test_two_variables_that_swap_names_are_each_followed(self, tree: Path) -> None:
        """Each goes on in its own form under the other's name. ``B`` is said at its members, which
        are where it went, and each name at the variable, which is all the two forms have."""
        old = self.swapped(tree, "old", A=(self.PLAIN, ONE), B=(self.STRUCTURED, OTHER))
        new = self.swapped(tree, "new", A=(self.STRUCTURED, OTHER), B=(self.PLAIN, ONE))
        assert said(old, new) == [
            f"warning[renamed-object]: 'A' is now called 'B'{MIGRATE}",
            f"warning[renamed-object]: 'B.fault' is now called 'A.fault'{MIGRATE}",
            f"warning[renamed-object]: 'B.ready' is now called 'A.ready'{MIGRATE}",
            f"error[reused-name]: 'A' now names a different object{BINDS}",
            "    note: 'A' is now called 'B'",
            "    note: the object now under it is the baseline's 'B'",
            f"error[reused-name]: 'B' now names a different object{BINDS}",
            "    note: 'B' is now called 'A'",
            "    note: the object now under it is the baseline's 'A'",
        ]

    def test_two_variables_that_swap_names_and_forms_are_each_followed(self, tree: Path) -> None:
        """``B`` is a structure in both deliveries, and not the same one: its members read alike
        and are each other's in nothing."""
        old = self.swapped(tree, "old", A=(self.PLAIN, ONE), B=(self.STRUCTURED, OTHER))
        new = self.swapped(tree, "new", A=(self.PLAIN, OTHER), B=(self.STRUCTURED, ONE))
        assert said(old, new) == [
            "error[changed-interface]: 'A' is not the same object any more "
            "(form: structure 'Flags_t' != plain uint8)",
            "error[changed-interface]: 'B' is not the same object any more "
            "(form: plain uint8 != structure 'Flags_t')",
            f"warning[renamed-object]: 'A' is now called 'B'{MIGRATE}",
            f"warning[renamed-object]: 'B' is now called 'A'{MIGRATE}",
            f"error[reused-name]: 'A' now names a different object{BINDS}",
            "    note: 'A' is now called 'B'",
            "    note: the object now under it is the baseline's 'B'",
            f"error[reused-name]: 'B.fault' now names a different object{BINDS}",
            "    note: 'B' is now called 'A'",
            "    note: the object now under it is the baseline's 'A'",
            f"error[reused-name]: 'B.ready' now names a different object{BINDS}",
            "    note: 'B' is now called 'A'",
            "    note: the object now under it is the baseline's 'A'",
            f"warning[removed-unused-object]: 'B.fault' is gone{UNREAD}",
            f"warning[removed-unused-object]: 'B.ready' is gone{UNREAD}",
            "info[added-object]: 'B.fault' is new in P (measurement, produced by Pump)",
            "info[added-object]: 'B.ready' is new in P (measurement, produced by Pump)",
        ]


class TestTheLostIdentityNoteIsBounded:
    """The note is advisory, and it costs less than the comparison it annotates.

    It asks of every removal which additions are identical to it, and the additions are grouped on
    everything hashable the note compares, not on ``kind``, ``datatype`` and ``unit`` alone - or a
    naming-convention sweep on a project that has no ids yet, which is exactly what ``--renames``
    exists for, would put every object in one bucket and run the whole field comparison between
    every removal and every addition: ten seconds at 5 300 objects, and no answer at all at 53 000.

    Two halves, and both are load bearing: the bucket keys on everything hashable the note compares,
    so a bucket holds genuine candidates rather than everything of one datatype; and a bucket past a
    small bound is given up on, because the note names a candidate only when there is exactly one
    and a crowd of identical additions is never going to produce one.
    """

    def sweep(self, count: int) -> tuple[DataDictionary, DataDictionary]:
        """Two deliveries of ``count`` objects, every one of them renamed and none of them
        carrying an id - the project that has not adopted ids renaming everything at once."""

        def objects(prefix: str) -> tuple[ResolvedObject, ...]:
            return tuple(
                ResolvedObject(
                    name=f"{prefix}V{number}",
                    kind=ObjectKind.MEASUREMENT,
                    datatype=Datatype.UINT8,
                    conversion=IdentityConversion(),
                    limits=Limits(min=0, max=255),
                )
                for number in range(count)
            )

        return (
            DataDictionary(name="P", objects=objects("")),
            DataDictionary(name="P", objects=objects("x_")),
        )

    def test_a_sweep_of_five_thousand_renamed_objects_compares_in_seconds(self) -> None:
        """Five thousand objects, every one renamed, compare within five seconds: the quadratic work
        this bounds would take minutes at this size.

        The bound is generous - the comparison is a tenth of a second here - because what is being
        asserted is that the work is not quadratic, and a slower machine may take several times as
        long without that having changed.
        """
        baseline, candidate = self.sweep(5000)
        bag = DiagnosticBag()
        start = time.perf_counter()
        compare(baseline, candidate, bag)
        elapsed = time.perf_counter() - start
        assert elapsed < 5.0, f"the sweep took {elapsed:.1f} s"
        assert len(list(bag)) == 10000, "every object removed and every object added"

    def test_a_removal_with_one_candidate_is_still_offered_it(self, tree: Path) -> None:
        """The note has to survive the bucketing on an object that fills every keyed field:
        an enum conversion (whose identity is not a plain value), an array shape, an init, a
        section, a raster and a reference. Keying on any of them wrongly - spelling one of
        them into the key in a form that does not compare the way the field does - would file
        the removal and its one candidate in different buckets and lose the note silently.
        """
        for delivery, name in (("before", "FiltGain"), ("after", "FilterGain")):
            write_tree(
                tree,
                {
                    f"{delivery}.ddd.json": project(
                        "P", f"{delivery}-r.ddd.json", f"{delivery}-a.ddd.json"
                    ),
                    f"{delivery}-r.ddd.json": {
                        "rasters": [{"raster": "10ms", "event": 0, "cycle": "10ms"}]
                    },
                    f"{delivery}-a.ddd.json": component(
                        "A",
                        declare("local", "Ax", "uint16", kind="axis", size=3),
                        declare(
                            "local",
                            name,
                            "uint8",
                            kind="curve",
                            axis="Ax",
                            raster="10ms",
                            init=[1, 2, 3],
                            conversion={"kind": "enum", "name": "Mode_t", "enumerators": {"A": 1}},
                        ),
                    ),
                },
            )
        bag = verdict(resolve(tree, "before.ddd.json"), resolve(tree, "after.ddd.json"))
        findings = [entry for entry in bag if entry.check == "removed-unused-object"]
        assert len(findings) == 1, messages(bag)
        assert findings[0].notes, messages(bag)
        note_text, _ = findings[0].notes[0]
        assert note_text.startswith("'FilterGain' was added with an identical interface")

    def test_a_member_is_offered_a_candidate_under_a_differently_stored_variable(
        self, tree: Path
    ) -> None:
        """A leaf is compared without the fields it only carries because its variable does,
        so the bucket it is looked up in must leave them out too. ``Outlet`` is volatile where
        ``Inlet`` was not, which is a property of the variable and nothing the member states:
        the members themselves are identical, and ``Outlet.a`` is the candidate for the lost
        identity of ``Inlet.a``.
        """
        for delivery, variable, volatile in (("before", "Inlet", False), ("after", "Outlet", True)):
            write_tree(
                tree,
                {
                    f"{delivery}.ddd.json": project(
                        "P", f"{delivery}-t.ddd.json", f"{delivery}-a.ddd.json"
                    ),
                    f"{delivery}-t.ddd.json": {
                        "types": [
                            {
                                "type": "struct",
                                "name": "S_t",
                                "members": [
                                    {
                                        "name": "a",
                                        "member": "value",
                                        "datatype": "uint8",
                                        "conversion": {"kind": "identity"},
                                    }
                                ],
                            }
                        ]
                    },
                    f"{delivery}-a.ddd.json": component(
                        "A",
                        declare("local", variable, typename="S_t", volatile=volatile),
                    ),
                },
            )
        bag = verdict(resolve(tree, "before.ddd.json"), resolve(tree, "after.ddd.json"))
        findings = [entry for entry in bag if entry.check == "removed-unused-object"]
        assert len(findings) == 1, messages(bag)
        assert findings[0].notes, messages(bag)
        note_text, _ = findings[0].notes[0]
        assert note_text.startswith("'Outlet.a' was added with an identical interface")

    @pytest.mark.parametrize(
        ("additions", "offered"), [(7, True), (8, True), (9, False), (10, False)]
    )
    def test_a_bucket_is_worked_through_up_to_eight_additions(
        self, tree: Path, additions: int, offered: bool
    ) -> None:
        """Curves added that agree on every field a key can hold are told apart only by the axis
        each resolves to, and one of them, ``D0``, is over the axis of the curve removed. Up to
        eight are worked through and ``D0`` is named; naming it means comparing the removed
        curve in full with each curve added, which is why a ninth is more than the note takes
        on, and none is named."""
        before = one_component(
            tree,
            "before",
            declare("local", "Ax", "uint16", kind="axis", size=3),
            declare("local", "Ay", "uint16", kind="axis", size=3),
            declare("local", "C", "uint8", kind="curve", axis="Ax"),
        )
        after = one_component(
            tree,
            "after",
            declare("local", "Ax", "uint16", kind="axis", size=3),
            declare("local", "Ay", "uint16", kind="axis", size=3),
            *[
                declare(
                    "local",
                    f"D{number}",
                    "uint8",
                    kind="curve",
                    axis="Ax" if number == 0 else "Ay",
                )
                for number in range(additions)
            ],
        )
        bag = verdict(before, after)
        findings = [entry for entry in bag if entry.check == "removed-unused-object"]
        assert len(findings) == 1, messages(bag)
        if offered:
            (note_text, _), *rest = findings[0].notes
            assert note_text.startswith("'D0' was added with an identical interface")
            assert rest == []
        else:
            assert findings[0].notes == (), messages(bag)


def test_the_renames_file_lists_the_pairs_a_dataset_needs(tree, tmp_path):
    write_tree(
        tree,
        {
            "before.ddd.json": project("P", "before-a.ddd.json"),
            "before-a.ddd.json": component("A", declare("local", "FiltGain", id="k7m2q9xr4t8w")),
            "after.ddd.json": project("P", "after-a.ddd.json"),
            "after-a.ddd.json": component("A", declare("local", "FilterGain", id="k7m2q9xr4t8w")),
        },
    )
    out = tmp_path / "renames.json"
    main(
        [
            "compare",
            str(tree / "before.ddd.json"),
            str(tree / "after.ddd.json"),
            "--renames",
            str(out),
        ]
    )
    assert json.loads(out.read_text(encoding="utf-8")) == [
        {"id": "k7m2q9xr4t8w", "from": "FiltGain", "to": "FilterGain"}
    ]


def test_a_comparison_with_no_renames_writes_an_empty_list(tree, tmp_path):
    """So a build step can tell 'no renames' from 'compare never ran'."""
    write_tree(
        tree,
        {
            "before.ddd.json": project("P", "before-a.ddd.json"),
            "before-a.ddd.json": component("A", declare("local", "X", id="k7m2q9xr4t8w")),
            "after.ddd.json": project("P", "after-a.ddd.json"),
            "after-a.ddd.json": component("A", declare("local", "X", id="k7m2q9xr4t8w")),
        },
    )
    out = tmp_path / "renames.json"
    main(
        [
            "compare",
            str(tree / "before.ddd.json"),
            str(tree / "after.ddd.json"),
            "--renames",
            str(out),
        ]
    )
    assert json.loads(out.read_text(encoding="utf-8")) == []


def test_the_renames_file_is_sorted_by_the_new_name(tree, tmp_path):
    """Neither test above can tell a sort by ``to`` from no sort at all: one has a single
    entry and the other has none, so either order - or none - reads the same. Pairing is
    itself ordered by the *old* name, so two renames whose old and new names fall in opposite
    orders are what it takes to tell the two apart.
    """
    write_tree(
        tree,
        {
            "before.ddd.json": project("P", "before-a.ddd.json"),
            "before-a.ddd.json": component(
                "A",
                declare("local", "Zeta", id="k7m2q9xr4t8w"),
                declare("local", "Beta", id="p3rt5vwx9z2q"),
            ),
            "after.ddd.json": project("P", "after-a.ddd.json"),
            "after-a.ddd.json": component(
                "A",
                declare("local", "Alpha", id="k7m2q9xr4t8w"),
                declare("local", "Omega", id="p3rt5vwx9z2q"),
            ),
        },
    )
    out = tmp_path / "renames.json"
    main(
        [
            "compare",
            str(tree / "before.ddd.json"),
            str(tree / "after.ddd.json"),
            "--renames",
            str(out),
        ]
    )
    # By old name this would be Beta->Omega then Zeta->Alpha; sorted by new name it is the
    # other way round.
    assert json.loads(out.read_text(encoding="utf-8")) == [
        {"id": "k7m2q9xr4t8w", "from": "Zeta", "to": "Alpha"},
        {"id": "p3rt5vwx9z2q", "from": "Beta", "to": "Omega"},
    ]


def test_a_comparison_without_the_flag_writes_no_renames_file(tree):
    """``--renames`` is opt-in, and the parser must not quietly acquire a default for it.

    An *unconditional* write already fails loudly, since ``None.write_text`` raises and every
    other comparison in this file runs without the flag. A *defaulted* one would not: the file
    would simply appear where nobody asked for it. So the assertion is on the parser's default,
    which is where such a change would be made; the run below is here to show the comparison
    still does its work without the flag, not to prove a negative about the filesystem.
    """
    assert _build_parser().parse_args(["compare", "a.json", "b.json"]).renames is None

    write_tree(
        tree,
        {
            "before.ddd.json": project("P", "before-a.ddd.json"),
            "before-a.ddd.json": component("A", declare("local", "FiltGain", id="k7m2q9xr4t8w")),
            "after.ddd.json": project("P", "after-a.ddd.json"),
            "after-a.ddd.json": component("A", declare("local", "FilterGain", id="k7m2q9xr4t8w")),
        },
    )
    assert main(["compare", str(tree / "before.ddd.json"), str(tree / "after.ddd.json")]) == EXIT_OK


def test_a_failing_comparison_still_writes_the_renames_file(tree, tmp_path):
    """None of the tests above ever fail the comparison, so a write silently skipped whenever
    ``bag.has_errors`` would pass every one of them. A delivery that cannot be accepted still
    needs its renames listed, so this pairs the rename with a breaking datatype change and
    checks both: the run reports failure, and the file is there anyway.
    """
    write_tree(
        tree,
        {
            "before.ddd.json": project("P", "before-a.ddd.json"),
            "before-a.ddd.json": component(
                "A", declare("local", "FiltGain", "uint8", id="k7m2q9xr4t8w")
            ),
            "after.ddd.json": project("P", "after-a.ddd.json"),
            "after-a.ddd.json": component(
                "A", declare("local", "FilterGain", "uint16", id="k7m2q9xr4t8w")
            ),
        },
    )
    out = tmp_path / "renames.json"
    exit_code = main(
        [
            "compare",
            str(tree / "before.ddd.json"),
            str(tree / "after.ddd.json"),
            "--renames",
            str(out),
        ]
    )
    assert exit_code == EXIT_FINDINGS
    assert json.loads(out.read_text(encoding="utf-8")) == [
        {"id": "k7m2q9xr4t8w", "from": "FiltGain", "to": "FilterGain"}
    ]


def test_a_dumped_baseline_survives_a_rename_end_to_end(tree, capsys):
    """Every other identity test builds its dictionaries in memory through ``resolve()``; none
    of them go through the path a project actually runs in production: ``ddd dump`` to a real
    file, archived, and ``ddd compare`` reading it back through
    :func:`ddd.deliveries.load_dictionary` rather than the project loader, against a candidate
    resolved fresh from a later working tree.

    It is also a shape in which the two sides resolve a reference differently: the curve's own
    rename is tracked by a stable id carried on both sides, but the axis it points at has only
    just adopted one, so the reference field is the unchanged spelling ``'A'`` on both sides
    while what it resolves to is a bare name on one and an id on the other. The rename is told,
    and no ``changed-interface`` on the curve, which a fallback taken per side would report.
    """
    write_tree(
        tree,
        {
            "before.ddd.json": project("P", "before-a.ddd.json"),
            "before-a.ddd.json": component(
                "A",
                declare("local", "A", kind="axis", size=8),
                declare("local", "Curve", kind="curve", axis="A", id="p3rt5vwx9z2q"),
            ),
        },
    )
    baseline = tree / "baseline.json"
    assert main(["dump", str(tree / "before.ddd.json")]) == EXIT_OK
    baseline.write_text(capsys.readouterr().out, encoding="utf-8")
    assert json.loads(baseline.read_text(encoding="utf-8"))["format"] == 11

    write_tree(
        tree,
        {
            "after.ddd.json": project("P", "after-a.ddd.json"),
            "after-a.ddd.json": component(
                "A",
                declare("local", "A", kind="axis", size=8, id="k7m2q9xr4t8w"),
                declare("local", "CurveX", kind="curve", axis="A", id="p3rt5vwx9z2q"),
            ),
        },
    )
    exit_code = main(["compare", str(baseline), str(tree / "after.ddd.json")])
    err = capsys.readouterr().err
    assert exit_code == EXIT_OK, err
    assert "renamed-object" in err and "'Curve'" in err and "'CurveX'" in err
    assert "changed-interface" not in err


class TestReportOrder:
    def test_reused_name_is_reported_above_the_removal_it_accompanies(self, tree: Path) -> None:
        """SPEC 4.1: the finding that explains the removal and the addition comes first."""
        for name, identity in (("old", "aaaaaaaaaaaa"), ("new", "bbbbbbbbbbbb")):
            write_tree(
                tree,
                {
                    f"{name}.ddd.json": project("P", f"{name}-a.ddd.json", f"{name}-b.ddd.json"),
                    f"{name}-a.ddd.json": component("A", declare("output", "Foo", id=identity)),
                    f"{name}-b.ddd.json": component("B", declare("input", "Foo")),
                },
            )
        bag = verdict(resolve(tree, "old.ddd.json"), resolve(tree, "new.ddd.json"))
        listed = [diagnostic.check for diagnostic in bag.sorted]
        assert listed.index("reused-name") < listed.index("removed-object")


class TestTheDictionaryContract:
    def test_a_spelled_dimension_has_to_agree_with_the_numeric_one(self) -> None:
        from pydantic import ValidationError

        from ddd.ir import ResolvedObject
        from ddd.models import Datatype, IdentityConversion, Limits, ObjectKind

        with pytest.raises(ValidationError, match="agree"):
            ResolvedObject(
                name="X",
                kind=ObjectKind.MEASUREMENT,
                datatype=Datatype.UINT8,
                conversion=IdentityConversion(),
                limits=Limits(min=0, max=255),
                shape=(4,),
                dimensions=(5,),
            )


class TestRenamesOfStructuredVariables:
    def test_each_member_of_a_renamed_structure_gets_an_id_of_its_own(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """One id per row, or a migration tool keying on it keeps one member and drops the rest."""
        types = {
            "types": [
                {
                    "type": "struct",
                    "name": "Pair_t",
                    "members": [
                        {
                            "name": member,
                            "member": "value",
                            "datatype": "uint8",
                            "conversion": {"kind": "identity"},
                        }
                        for member in ("x", "y")
                    ],
                }
            ]
        }
        for delivery, name in (("old", "Old"), ("new", "New")):
            write_tree(
                tree,
                {
                    f"{delivery}.ddd.json": project(
                        "P", f"{delivery}-t.ddd.json", f"{delivery}-a.ddd.json"
                    ),
                    f"{delivery}-t.ddd.json": types,
                    f"{delivery}-a.ddd.json": component(
                        "A", declare("local", name, typename="Pair_t", id="abcdefghjkmn")
                    ),
                },
            )
        renamed = tree / "renames.json"
        arguments = [
            "compare",
            str(tree / "old.ddd.json"),
            str(tree / "new.ddd.json"),
            "--renames",
            str(renamed),
        ]
        main(arguments)
        rows = json.loads(renamed.read_text(encoding="utf-8"))
        assert [row["to"] for row in rows] == ["New.x", "New.y"]
        assert [row["id"] for row in rows] == ["abcdefghjkmn.x", "abcdefghjkmn.y"]


class TestARenamedInstanceKeepsItsComposedDisplayIdentifier:
    """A member's display identifier stands for its own segment of each leaf's path, so the
    identifier a leaf is shown under starts with the instance's own name: ``V.J.b``, or
    ``V[1].J.b`` in an array. Renaming an instance the id keeps changes that head on every
    leaf, which is the leaf's ``renamed-object`` told a second time as ``changed-a2l``, as a
    narrowing of limits is not told beside the interface change that caused it."""

    def delivery(
        self,
        tree: Path,
        name: str,
        instance: str,
        *,
        shown: str = "J",
        own: str | None = None,
        **declaration: Any,
    ) -> DataDictionary:
        own_block = {"a2l": {"display_identifier": own}} if own else {}
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project("P", "t.ddd.json", f"{name}-a.ddd.json"),
                "t.ddd.json": types(
                    struct_type(
                        "In_t",
                        {"name": "b", "member": "value", "datatype": "uint8", "conversion": {}},
                        {"name": "c", "member": "value", "datatype": "uint8", "conversion": {}},
                    ),
                    struct_type(
                        "Out_t",
                        {
                            "name": "v",
                            "member": "value",
                            "datatype": "uint8",
                            "conversion": {},
                            **own_block,
                        },
                        {
                            "name": "j",
                            "member": "value",
                            "typename": "In_t",
                            "a2l": {"display_identifier": shown},
                        },
                    ),
                ),
                f"{name}-a.ddd.json": component(
                    "A",
                    declare("local", instance, typename="Out_t", id="abcdefghjkmn", **declaration),
                ),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    def test_the_rename_alone_is_each_leafs_renamed_object_and_nothing_more(
        self, tree: Path
    ) -> None:
        old = self.delivery(tree, "old", "V")
        new = self.delivery(tree, "new", "W")
        shown = {leaf.path: leaf.a2l.display_identifier for leaf in new.leaves}
        assert shown == {"W.v": None, "W.j.b": "W.J.b", "W.j.c": "W.J.c"}
        bag = verdict(old, new)
        assert checks(bag) == ["renamed-object"] * 3, messages(bag)

    def test_an_element_of_an_array_of_structures_is_read_the_same_way(self, tree: Path) -> None:
        old = self.delivery(tree, "old", "V", dimensions=[2])
        new = self.delivery(tree, "new", "W", dimensions=[2])
        assert "W[1].J.b" in [leaf.a2l.display_identifier for leaf in new.leaves]
        bag = verdict(old, new)
        assert checks(bag) == ["renamed-object"] * 6, messages(bag)

    def test_a_display_identifier_that_changed_besides_the_head_is_still_a_change(
        self, tree: Path
    ) -> None:
        old = self.delivery(tree, "old", "V")
        new = self.delivery(tree, "new", "W", shown="K")
        bag = verdict(old, new)
        assert sorted(checks(bag)) == ["changed-a2l"] * 2 + ["renamed-object"] * 3, messages(bag)
        assert "display_identifier: 'V.J.b' -> 'W.K.b'" in messages(bag)

    def test_the_same_change_without_a_rename_is_a_change(self, tree: Path) -> None:
        old = self.delivery(tree, "old", "V")
        new = self.delivery(tree, "new", "V", shown="K")
        assert checks(verdict(old, new)) == ["changed-a2l"] * 2

    def test_a_leafs_own_identifier_carries_no_instance_name(self, tree: Path) -> None:
        """One stated on the leaf's own member is written as stated, so a rename leaves it as
        it was, and a change of it, one that merely spells the new instance's name included,
        is a change."""
        old = self.delivery(tree, "old", "V", own="V")
        same = self.delivery(tree, "same", "W", own="V")
        assert checks(verdict(old, same)) == ["renamed-object"] * 3
        spelled = self.delivery(tree, "spelled", "W", own="W")
        bag = verdict(old, spelled)
        assert sorted(checks(bag)) == ["changed-a2l"] + ["renamed-object"] * 3, messages(bag)
        assert "display_identifier: 'V' -> 'W'" in messages(bag)

    def test_a_plain_object_has_no_instance_name_to_read_at_its_head(self, tree: Path) -> None:
        old = one_component(tree, "old", declare("local", "X", a2l={"display_identifier": "Shown"}))
        same = one_component(
            tree, "same", declare("local", "X", a2l={"display_identifier": "Shown"})
        )
        other = one_component(
            tree, "other", declare("local", "X", a2l={"display_identifier": "Other"})
        )
        assert checks(verdict(old, same)) == []
        assert checks(verdict(old, other)) == ["changed-a2l"]


class TestWhatAReaderPrecompiledAgainstTheBaselineCannotAbsorb:
    """Two edits whose grade depends on whether anybody reads the object.

    A reader may be a binary compiled against the previous headers. One that never saw the qualifier
    now reaches a ``volatile`` object through a lvalue that is not, which C leaves undefined, and
    one that looks for the old spelling finds nothing. So turning ``volatile`` on is a
    ``changed-interface`` and a rename is a ``renamed-read-object``, each an error, for an object a
    component reads; for one nobody reads they are ``changed-storage`` and ``renamed-object``,
    warnings. One id carries one severity, so the grade that depends on readers is carried by the id
    the finding goes under.
    """

    ID: ClassVar[str] = "k7m2q9xr4t8w"

    def delivery(
        self,
        tree: Path,
        name: str,
        *,
        read: bool,
        variable: str = "X",
        structured: bool = False,
        **definition: Any,
    ) -> DataDictionary:
        typed: dict[str, Any] = {"typename": "Pair_t"} if structured else {}
        files: dict[str, Any] = {
            f"{name}.ddd.json": project(
                "P", f"{name}-t.ddd.json", f"{name}-a.ddd.json", f"{name}-b.ddd.json"
            ),
            f"{name}-t.ddd.json": types(
                struct_type("Pair_t", value_member("x"), value_member("y"))
            ),
            f"{name}-a.ddd.json": component(
                "A", declare("output", variable, id=self.ID, **typed, **definition)
            ),
            f"{name}-b.ddd.json": component(
                "B", *([declare("input", variable, **typed)] if read else [])
            ),
        }
        write_tree(tree, files)
        return resolve(tree, f"{name}.ddd.json")

    def test_volatile_turned_on_under_a_reader_cannot_replace(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old", read=True)
        new = self.delivery(tree, "new", read=True, volatile=True)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"], messages(bag)
        assert "'X' is not the same object any more (volatile: true != false), read by B" in (
            messages(bag)
        )
        code, report = ruling(tree, capsys)
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    def test_volatile_turned_on_that_nobody_reads_is_changed_storage(self, tree: Path) -> None:
        old = self.delivery(tree, "old", read=False)
        new = self.delivery(tree, "new", read=False, volatile=True)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-storage"], messages(bag)
        assert not bag.has_errors

    def test_volatile_turned_off_stays_changed_storage_under_a_reader(self, tree: Path) -> None:
        old = self.delivery(tree, "old", read=True, volatile=True)
        new = self.delivery(tree, "new", read=True)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-storage"], messages(bag)
        assert not bag.has_errors

    def test_the_storage_finding_keeps_what_is_left_of_storage(self, tree: Path) -> None:
        """``volatile`` is said once, in the interface finding, and the initial value that
        changed beside it stays the storage finding's."""
        old = self.delivery(tree, "old", read=True)
        new = self.delivery(tree, "new", read=True, volatile=True, init=3)
        bag = verdict(old, new)
        assert sorted(checks(bag)) == ["changed-interface", "changed-storage"], messages(bag)
        for diagnostic in bag:
            volatile = "volatile: true != false" in diagnostic.render()
            assert volatile == (diagnostic.check == "changed-interface"), messages(bag)

    def test_a_structured_variable_turned_volatile_is_one_finding_at_the_variable(
        self, tree: Path
    ) -> None:
        old = self.delivery(tree, "old", read=True, structured=True, variable="Rec")
        new = self.delivery(tree, "new", read=True, structured=True, variable="Rec", volatile=True)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"], messages(bag)
        assert "'Rec' is not the same object any more (volatile: true != false), read by B" in (
            messages(bag)
        )

    def test_a_structured_variable_nobody_reads_turned_volatile_is_changed_storage(
        self, tree: Path
    ) -> None:
        old = self.delivery(tree, "old", read=False, structured=True, variable="Rec")
        new = self.delivery(tree, "new", read=False, structured=True, variable="Rec", volatile=True)
        assert checks(verdict(old, new)) == ["changed-storage"]

    def test_a_rename_under_a_reader_is_an_error_naming_the_readers(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old", read=True, variable="Old")
        new = self.delivery(tree, "new", read=True, variable="New")
        bag = verdict(old, new)
        assert checks(bag) == ["renamed-read-object"], messages(bag)
        assert "'Old' is now called 'New', read by B" in messages(bag)
        assert bag.has_errors
        code, report = ruling(tree, capsys)
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report

    def test_a_rename_nobody_reads_is_a_warning(self, tree: Path) -> None:
        old = self.delivery(tree, "old", read=False, variable="Old")
        new = self.delivery(tree, "new", read=False, variable="New")
        bag = verdict(old, new)
        assert checks(bag) == ["renamed-object"], messages(bag)
        assert not bag.has_errors

    def test_a_relaxed_renamed_object_leaves_the_rename_of_a_read_one_standing(
        self, tree: Path
    ) -> None:
        old = self.delivery(tree, "old", read=True, variable="Old")
        new = self.delivery(tree, "new", read=True, variable="New")
        bag = verdict(old, new, "renamed-object=ignore")
        assert checks(bag) == ["renamed-read-object"], messages(bag)
        assert bag.has_errors

    def test_a_structured_variable_renamed_under_a_reader_is_each_leafs_error(
        self, tree: Path
    ) -> None:
        old = self.delivery(tree, "old", read=True, structured=True, variable="Old")
        new = self.delivery(tree, "new", read=True, structured=True, variable="New")
        bag = verdict(old, new)
        assert checks(bag) == ["renamed-read-object"] * 2, messages(bag)
        assert "'Old.x' is now called 'New.x', read by B" in messages(bag)


class TestNarrowingAnObjectSomebodyReadsByAConditionCannotReplace:
    """Wrapping a read object in a condition takes it from every build where that is false.

    A reader compiled against the baseline looks for the object in every build, and in one
    where the condition is false it links against nothing. So narrowing an object a component
    reads - from no condition to one, or from one to another, which DDD cannot weigh and takes
    as the builds it is present in changing - is a ``narrowed-condition``, an error. A
    condition going away, and any change of one on an object nobody reads, stay the
    ``changed-condition`` warning: an id carries one severity, so the grade that depends on
    readers is carried by the id the finding goes under.
    """

    ID: ClassVar[str] = "w3n8c5hq2d6y"

    def delivery(
        self,
        tree: Path,
        name: str,
        *,
        read: bool,
        condition: str | None = None,
        variable: str = "Speed",
        structured: bool = False,
    ) -> DataDictionary:
        typed: dict[str, Any] = {"typename": "Pair_t"} if structured else {}
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project(
                    "P", f"{name}-t.ddd.json", f"{name}-a.ddd.json", f"{name}-b.ddd.json"
                ),
                f"{name}-t.ddd.json": types(
                    struct_type("Pair_t", value_member("x"), value_member("y"))
                ),
                f"{name}-a.ddd.json": component(
                    "A",
                    declare("output", variable, condition=condition, id=self.ID, **typed),
                ),
                f"{name}-b.ddd.json": component(
                    "B",
                    *([declare("input", variable, condition=condition, **typed)] if read else []),
                ),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    def against_a_dump(self, tree: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
        assert main(["dump", str(tree / "old.ddd.json"), "-o", str(tree / "old.json")]) == EXIT_OK
        capsys.readouterr()
        code = main(["compare", str(tree / "old.json"), str(tree / "new.ddd.json")])
        return code, capsys.readouterr().err

    def test_a_read_object_gaining_a_condition_is_an_error_naming_the_readers(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old", read=True)
        new = self.delivery(tree, "new", read=True, condition="defined(FEATURE_X)")
        bag = verdict(old, new)
        assert checks(bag) == ["narrowed-condition"], messages(bag)
        assert bag.has_errors
        text = messages(bag)
        assert "'Speed': condition none became 'defined(FEATURE_X)'" in text
        assert "read by B" in text
        assert "read by B, whose builds do not link there" in text
        code, report = ruling(tree, capsys)
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report
        code, report = self.against_a_dump(tree, capsys)
        assert code == EXIT_FINDINGS
        assert "narrowed-condition" in report
        assert "cannot replace" in report

    def test_one_condition_for_another_under_a_reader_is_an_error(self, tree: Path) -> None:
        old = self.delivery(tree, "old", read=True, condition="defined(A)")
        new = self.delivery(tree, "new", read=True, condition="defined(B)")
        bag = verdict(old, new)
        assert checks(bag) == ["narrowed-condition"], messages(bag)
        assert bag.has_errors
        assert "read by B" in messages(bag)

    @pytest.mark.parametrize("read", [True, False], ids=["read", "unread"])
    def test_a_condition_that_changes_its_spaces_alone_is_no_change(
        self, tree: Path, capsys: pytest.CaptureFixture[str], read: bool
    ) -> None:
        """It stopped a delivery whose builds are the very ones of before."""
        old = self.delivery(tree, "old", read=read, condition="CFG_A>1")
        new = self.delivery(tree, "new", read=read, condition="CFG_A > 1")
        bag = verdict(old, new)
        assert checks(bag) == [], messages(bag)
        code, report = self.against_a_dump(tree, capsys)
        assert code == EXIT_OK, report
        assert "-condition" not in report

    def test_a_no_break_space_an_archive_holds_is_a_space(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Release 0.11.0 let a condition hold one, as a document leaves it there and clang reads
        it, and this one has the project mend it: the finding showed one text twice, and no mend
        of the project took it away."""
        self.delivery(tree, "old", read=True, condition="CFG_A > 1")
        self.delivery(tree, "new", read=True, condition="CFG_A > 1")
        assert self.against_a_dump(tree, capsys)[0] == EXIT_OK
        archive = tree / "old.json"
        dumped = archive.read_text(encoding="utf-8")
        assert "CFG_A > 1" in dumped
        archive.write_text(
            dumped.replace("CFG_A > 1", "CFG_A\N{NO-BREAK SPACE}> 1"), encoding="utf-8"
        )
        code = main(["compare", str(tree / "old.json"), str(tree / "new.ddd.json")])
        report = capsys.readouterr().err
        assert code == EXIT_OK, report
        assert "-condition" not in report

    def test_a_condition_going_away_under_a_reader_is_a_warning(self, tree: Path) -> None:
        old = self.delivery(tree, "old", read=True, condition="defined(A)")
        new = self.delivery(tree, "new", read=True)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-condition"], messages(bag)
        assert "now present in every build" in messages(bag)
        assert not bag.has_errors

    def test_the_same_narrowing_on_an_object_nobody_reads_is_a_warning(self, tree: Path) -> None:
        old = self.delivery(tree, "old", read=False)
        new = self.delivery(tree, "new", read=False, condition="defined(FEATURE_X)")
        bag = verdict(old, new)
        assert checks(bag) == ["changed-condition"], messages(bag)
        assert "absent from every build" in messages(bag)
        assert not bag.has_errors

    def test_a_structured_variable_narrowed_under_a_reader_is_one_error(self, tree: Path) -> None:
        old = self.delivery(tree, "old", read=True, structured=True, variable="Rec")
        new = self.delivery(
            tree, "new", read=True, structured=True, variable="Rec", condition="defined(X)"
        )
        bag = verdict(old, new)
        assert checks(bag) == ["narrowed-condition"], messages(bag)
        assert "'Rec': condition none became 'defined(X)'" in messages(bag)
        assert "read by B" in messages(bag)

    def test_relaxing_the_warning_leaves_the_error_standing(self, tree: Path) -> None:
        old = self.delivery(tree, "old", read=True)
        new = self.delivery(tree, "new", read=True, condition="defined(FEATURE_X)")
        bag = verdict(old, new, "changed-condition=ignore")
        assert checks(bag) == ["narrowed-condition"], messages(bag)
        assert bag.has_errors


class TestLimitsAreGradedByTheDirectionDataFlows:
    """A measurement's limits are what the producer states for its readers.

    Widening one is what can break a reader - a lookup indexed by the value, a clamp sized for
    it - so on a measurement somebody reads it is ``widened-limits``, a warning, and narrowing
    it is ``narrowed-read-limits``, an information: a reader still gets values
    inside the range it was written for. Calibration data is written *into* the software, so
    it keeps its grades: narrowing is ``narrowed-limits``, widening is silent. A measurement
    nobody reads has no reader to promise anything to and keeps them as well. An id carries
    one severity, so the grade that depends on the object is carried by the id.
    """

    ID: ClassVar[str] = "m4r7k2xv9c3q"
    WIDE: ClassVar[dict[str, int]] = {"min": 0, "max": 60000}
    NARROW: ClassVar[dict[str, int]] = {"min": 0, "max": 50}
    BASE: ClassVar[dict[str, int]] = {"min": 0, "max": 100}

    def delivery(
        self,
        tree: Path,
        name: str,
        limits: dict[str, int],
        *,
        read: bool = True,
        kind: str = "measurement",
        structured: bool = False,
        datatype: str = "uint16",
        conversion: dict[str, Any] | None = None,
    ) -> DataDictionary:
        """``A`` produces ``Speed`` and ``B`` reads it, omitting the limits as the FAQ advises."""
        if structured:
            shaped: dict[str, Any] = {"typename": "Pair_t"}
            entries = types(
                struct_type("Pair_t", value_member("x", limits=limits), value_member("y"))
            )
            producer = declare("output", "Speed", id=self.ID, **shaped)
            reader = declare("input", "Speed", **shaped)
        else:
            entries = types()
            changed: dict[str, Any] = {} if conversion is None else {"conversion": conversion}
            producer = declare(
                "output", "Speed", datatype, id=self.ID, kind=kind, limits=limits, **changed
            )
            reader = declare("input", "Speed", datatype, kind=kind, **changed)
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project(
                    "P", f"{name}-t.ddd.json", f"{name}-a.ddd.json", f"{name}-b.ddd.json"
                ),
                f"{name}-t.ddd.json": entries,
                f"{name}-a.ddd.json": component("A", producer),
                f"{name}-b.ddd.json": component("B", *([reader] if read else [])),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    def against_a_dump(
        self, tree: Path, capsys: pytest.CaptureFixture[str], *arguments: str
    ) -> tuple[int, str]:
        assert main(["dump", str(tree / "old.ddd.json"), "-o", str(tree / "old.json")]) == EXIT_OK
        capsys.readouterr()
        code = main(["compare", str(tree / "old.json"), str(tree / "new.ddd.json"), *arguments])
        return code, capsys.readouterr().err

    def test_a_read_measurement_widened_is_a_warning_that_stops_a_strict_run(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old", self.BASE, structured=False)
        new = self.delivery(tree, "new", self.WIDE)
        bag = verdict(old, new)
        assert checks(bag) == ["widened-limits"], messages(bag)
        assert "'Speed': limits widened from [0, 100] to [0, 60000], read by B" in messages(bag)
        assert not bag.has_errors
        code, report = ruling(tree, capsys)
        assert code == EXIT_OK
        assert "can replace" in report
        code, report = ruling(tree, capsys, "--strict")
        assert code == EXIT_FINDINGS
        assert "cannot replace" in report
        code, report = self.against_a_dump(tree, capsys, "--strict")
        assert code == EXIT_FINDINGS
        assert "widened-limits" in report
        assert "cannot replace" in report

    def test_a_read_measurement_narrowed_is_an_information(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old", self.BASE)
        new = self.delivery(tree, "new", self.NARROW)
        bag = verdict(old, new)
        assert checks(bag) == ["narrowed-read-limits"], messages(bag)
        assert "'Speed': limits tightened from [0, 100] to [0, 50], read by B" in messages(bag)
        code, report = ruling(tree, capsys, "--strict")
        assert code == EXIT_OK
        assert "can replace" in report
        code, report = self.against_a_dump(tree, capsys, "--strict")
        assert code == EXIT_OK
        assert "narrowed-read-limits" in report

    def test_a_parameter_keeps_its_grades_whoever_reads_it(self, tree: Path) -> None:
        old = self.delivery(tree, "old", self.BASE, kind="parameter")
        wider = self.delivery(tree, "new", self.WIDE, kind="parameter")
        assert checks(verdict(old, wider)) == []
        narrower = self.delivery(tree, "narrower", self.NARROW, kind="parameter")
        bag = verdict(old, narrower)
        assert checks(bag) == ["narrowed-limits"], messages(bag)
        assert "limits tightened from [0, 100] to [0, 50]" in messages(bag)

    def test_a_measurement_nobody_reads_keeps_its_grades(self, tree: Path) -> None:
        old = self.delivery(tree, "old", self.BASE, read=False)
        wider = self.delivery(tree, "new", self.WIDE, read=False)
        assert checks(verdict(old, wider)) == []
        narrower = self.delivery(tree, "narrower", self.NARROW, read=False)
        assert checks(verdict(old, narrower)) == ["narrowed-limits"]

    def test_a_measurement_leaf_of_a_structure_somebody_reads_takes_the_grade(
        self, tree: Path
    ) -> None:
        old = self.delivery(tree, "old", self.BASE, structured=True)
        new = self.delivery(tree, "new", self.WIDE, structured=True)
        bag = verdict(old, new)
        assert checks(bag) == ["widened-limits"], messages(bag)
        assert "widened from [0, 100] to [0, 60000]" in messages(bag)
        narrower = self.delivery(tree, "narrower", self.NARROW, structured=True)
        assert checks(verdict(old, narrower)) == ["narrowed-read-limits"]

    def test_a_widening_beside_a_changed_interface_is_said_once(self, tree: Path) -> None:
        old = self.delivery(tree, "old", self.BASE, datatype="uint16")
        new = self.delivery(tree, "new", self.WIDE, datatype="uint32")
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"], messages(bag)

    def test_a_narrowing_beside_a_changed_interface_is_said_once(self, tree: Path) -> None:
        old = self.delivery(tree, "old", self.BASE, datatype="uint16")
        new = self.delivery(tree, "new", self.NARROW, datatype="uint32")
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"], messages(bag)

    def test_a_derived_end_archived_with_float_noise_is_no_change(self, tree: Path) -> None:
        old = self.delivery(tree, "old", {"min": 0, "max": 3276.7000000000003})
        new = self.delivery(tree, "new", {"min": 0, "max": 3276.7})
        assert checks(verdict(old, new)) == []
        assert checks(verdict(new, old)) == []

    def test_a_range_moved_both_ways_is_a_widening(self, tree: Path) -> None:
        """One end out and the other in: a reader can meet a value it was not sized for."""
        old = self.delivery(tree, "old", {"min": 10, "max": 100})
        new = self.delivery(tree, "new", {"min": 0, "max": 50})
        bag = verdict(old, new)
        assert checks(bag) == ["widened-limits"], messages(bag)


class TestAComponentFileReadAloneIsGradedByWhatOneFileCanKnow:
    """A supplier's gate compares one component with its predecessor, and that run was not shown
    who reads what: the readers of a component alone are, by construction, itself.

    So an output gone cannot be said to have been read by nobody - that is what the run was not
    shown - and an input dropped harms nobody, a component that stops reading something being
    no reason to hold the delivery back.
    """

    @staticmethod
    def sensor(*declarations: dict[str, Any]) -> dict[str, Any]:
        return component("Sensor", *declarations)

    PRESSURE = declare("output", "Pressure")
    CLOCK = declare("input", "Clock")
    TEMPERATURE = declare("output", "Temperature")

    def run(
        self, tree: Path, capsys: pytest.CaptureFixture[str], command: str, *arguments: str
    ) -> tuple[int, list[dict[str, Any]]]:
        capsys.readouterr()
        code = main([command, *arguments, "--format", "json", "-W", "missing-id=ignore"])
        payload = json.loads(capsys.readouterr().out)
        return code, payload["diagnostics"]

    def gate(
        self, tree: Path, capsys: pytest.CaptureFixture[str], baseline: dict[str, Any], new: Any
    ) -> tuple[int, list[dict[str, Any]]]:
        write_tree(tree, {"base.ddd.json": baseline, "s.ddd.json": new})
        return self.run(
            tree,
            capsys,
            "check",
            str(tree / "s.ddd.json"),
            "--standalone",
            "--baseline",
            str(tree / "base.ddd.json"),
        )

    def test_an_output_gone_is_an_error_that_does_not_claim_to_know_the_readers(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, found = self.gate(
            tree,
            capsys,
            self.sensor(self.PRESSURE, self.CLOCK),
            self.sensor(self.CLOCK),
        )
        assert code == EXIT_FINDINGS
        removed = [entry for entry in found if entry["check"].startswith("removed")]
        assert [(entry["check"], entry["severity"]) for entry in removed] == [
            ("removed-object", "error")
        ], found
        assert removed[0]["message"] == f"'Pressure' is gone; {NOT_KNOWN}"

    def test_an_input_dropped_harms_nobody(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, found = self.gate(
            tree,
            capsys,
            self.sensor(self.PRESSURE, self.CLOCK),
            self.sensor(self.PRESSURE),
        )
        assert code == EXIT_OK
        removed = [entry for entry in found if entry["check"].startswith("removed")]
        assert [(entry["check"], entry["severity"]) for entry in removed] == [
            ("removed-input", "info")
        ], found
        assert removed[0]["message"] == (
            "'Clock' is no longer read by Sensor; the component stops reading it, which "
            "harms nobody"
        )

    def test_an_input_dropped_stays_an_info_under_strict(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tree,
            {
                "base.ddd.json": self.sensor(self.PRESSURE, self.CLOCK),
                "s.ddd.json": self.sensor(self.PRESSURE),
            },
        )
        code, _ = self.run(
            tree,
            capsys,
            "check",
            str(tree / "s.ddd.json"),
            "--standalone",
            "--strict",
            "--baseline",
            str(tree / "base.ddd.json"),
        )
        assert code == EXIT_OK

    def test_the_same_output_gone_from_a_whole_project_names_its_reader(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "a.ddd.json", "r.ddd.json"),
                "a.ddd.json": self.sensor(self.PRESSURE),
                "r.ddd.json": component("R", declare("input", "Pressure")),
            },
        )
        assert main(["dump", str(tree / "p.ddd.json"), "-o", str(tree / "base.json")]) == EXIT_OK
        write_tree(
            tree,
            {
                "a.ddd.json": self.sensor(declare("output", "Other")),
                "r.ddd.json": component("R", declare("input", "Other")),
            },
        )
        code, found = self.run(
            tree, capsys, "compare", str(tree / "base.json"), str(tree / "p.ddd.json")
        )
        assert code == EXIT_FINDINGS
        removed = [entry for entry in found if entry["check"].startswith("removed")]
        assert [(entry["check"], entry["message"]) for entry in removed] == [
            ("removed-object", "'Pressure' is gone, but was read by R")
        ], found

    def test_compare_grades_a_component_file_on_the_baseline_side_the_same_way(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Both are component files, which ``ddd compare`` reads without ``--standalone``, so
        neither has an input: nothing it reads is left without a producer."""
        write_tree(
            tree,
            {
                "base.ddd.json": self.sensor(self.PRESSURE, self.TEMPERATURE),
                "new.ddd.json": self.sensor(self.TEMPERATURE),
            },
        )
        code, found = self.run(
            tree, capsys, "compare", str(tree / "base.ddd.json"), str(tree / "new.ddd.json")
        )
        assert code == EXIT_FINDINGS
        removed = [entry for entry in found if entry["check"].startswith("removed")]
        assert [(entry["check"], entry["severity"]) for entry in removed] == [
            ("removed-object", "error")
        ], found
        assert "who read it is not known" in removed[0]["message"]

    def test_a_component_file_against_a_whole_project_is_graded_by_scope_too(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The baseline is the component read alone, the candidate the project that took it in:
        the output the project no longer offers is an error whose readers nobody knows."""
        write_tree(
            tree,
            {
                "base.ddd.json": self.sensor(self.PRESSURE, self.TEMPERATURE),
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": self.sensor(self.TEMPERATURE),
            },
        )
        code, found = self.run(
            tree, capsys, "compare", str(tree / "base.ddd.json"), str(tree / "p.ddd.json")
        )
        assert code == EXIT_FINDINGS
        removed = [entry for entry in found if entry["check"].startswith("removed")]
        assert [entry["check"] for entry in removed] == ["removed-object"], found
        assert "who read it is not known" in removed[0]["message"]

    def test_a_whole_project_against_a_component_file_keeps_the_readers_it_knows(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The baseline here is a whole project, so its readers are known and are named; only a
        baseline read alone does not know them."""
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "a.ddd.json", "r.ddd.json"),
                "a.ddd.json": self.sensor(self.PRESSURE),
                "r.ddd.json": component("R", declare("input", "Pressure")),
                "s.ddd.json": self.sensor(declare("output", "Other")),
            },
        )
        code, found = self.run(
            tree, capsys, "compare", str(tree / "p.ddd.json"), str(tree / "s.ddd.json")
        )
        assert code == EXIT_FINDINGS
        removed = [entry for entry in found if entry["check"].startswith("removed")]
        assert [entry["message"] for entry in removed] == [
            "'Pressure' is gone, but was read by R"
        ], found

    def test_an_input_gone_from_a_whole_baseline_keeps_the_grade_of_one_somebody_read(
        self, tree: Path
    ) -> None:
        """Only a component read alone is its inputs' one reader. In a baseline compared as a
        whole project, a dump of a component included, an input nobody produces is read by the
        components that declare it, and they are named."""
        tick = declare("input", "Tick")
        old = self.resolved(tree, "old", component("Probe", self.PRESSURE, tick))
        new = self.resolved(tree, "new", component("Probe", self.PRESSURE))
        bag = DiagnosticBag(SeverityPolicy.from_strings(()))
        compare(old, new, bag)
        assert [(found.check, found.message) for found in bag] == [
            ("removed-object", "'Tick' is gone, but was read by Probe")
        ], messages(bag)

    def test_compare_takes_the_baseline_as_read_alone_from_its_caller(self, tree: Path) -> None:
        """The dictionary carries no mark of how it was read, so the caller says."""
        old = self.resolved(tree, "old", self.sensor(self.PRESSURE, self.CLOCK))
        new = self.resolved(tree, "new", self.sensor(self.CLOCK))
        whole = DiagnosticBag(SeverityPolicy.from_strings(()))
        compare(old, new, whole)
        alone = DiagnosticBag(SeverityPolicy.from_strings(()))
        compare(old, new, alone, baseline_alone=True)
        assert checks(alone) == ["removed-object"], messages(alone)
        assert checks(whole) == ["removed-unused-object"], messages(whole)
        assert "Pressure" in messages(whole)

    @staticmethod
    def resolved(tree: Path, name: str, document: dict[str, Any]) -> DataDictionary:
        write_tree(tree, {f"{name}.ddd.json": document})
        bag = DiagnosticBag()
        workspace = load_workspace(tree / f"{name}.ddd.json", bag)
        assert workspace is not None, messages(bag)
        return analyze(workspace, bag)


class TestWhatAComponentReadAloneKeepsToItself:
    """Nobody outside a component can read what it declares ``local``, so a baseline read alone
    does know its readers, and a private object that is gone keeps the grade it always had.

    Held for a structured variable as well, whose members answer for the scope of the variable.
    """

    PAIR: ClassVar[dict[str, Any]] = {
        "t.ddd.json": types(struct_type("Pair_t", value_member("x"), value_member("y")))
    }

    def delivery(self, tree: Path, name: str, scope: str | None, *, structured: bool) -> Any:
        typed: dict[str, Any] = {"typename": "Pair_t"} if structured else {}
        kept = declare("output", "Kept")
        files = {
            f"{name}.ddd.json": project("P", f"{name}-t.ddd.json", f"{name}-a.ddd.json"),
            f"{name}-t.ddd.json": self.PAIR["t.ddd.json"],
            f"{name}-a.ddd.json": component(
                "A", kept, *([declare(scope, "Gone", **typed)] if scope else [])
            ),
        }
        write_tree(tree, files)
        return resolve(tree, f"{name}.ddd.json")

    def grade(self, tree: Path, scope: str, *, structured: bool) -> DiagnosticBag:
        old = self.delivery(tree, "old", scope, structured=structured)
        new = self.delivery(tree, "new", None, structured=structured)
        bag = DiagnosticBag(SeverityPolicy.from_strings(()))
        compare(old, new, bag, baseline_alone=True)
        return bag

    def test_a_local_object_gone_keeps_its_warning(self, tree: Path) -> None:
        bag = self.grade(tree, "local", structured=False)
        assert checks(bag) == ["removed-unused-object"], messages(bag)
        assert not bag.has_errors

    def test_a_local_structured_variable_gone_keeps_its_warning_under_every_member(
        self, tree: Path
    ) -> None:
        bag = self.grade(tree, "local", structured=True)
        assert set(checks(bag)) == {"removed-unused-object"}, messages(bag)
        assert not bag.has_errors

    def test_an_output_structured_variable_gone_is_an_error_under_every_member(
        self, tree: Path
    ) -> None:
        bag = self.grade(tree, "output", structured=True)
        assert set(checks(bag)) == {"removed-object"}, messages(bag)
        assert all("who read it is not known" in found.message for found in bag)

    def test_an_input_structured_variable_gone_is_information_under_every_member(
        self, tree: Path
    ) -> None:
        bag = self.grade(tree, "input", structured=True)
        assert set(checks(bag)) == {"removed-input"}, messages(bag)
        assert not bag.has_errors


NOT_KNOWN = "the baseline was read without the rest of its project, so who read it is not known"
"""What a finding about an output of a component read alone says in place of its readers."""

WRAPPED = "condition none became 'defined(FAST)', so"
"""The head of what a finding says of ``Speed`` or ``Rec`` given the condition ``FAST``."""

ABSENT = "it is now absent from every build where that condition is false"
"""What it says such a condition costs, before it says who reads the object."""

OUTPUT_EDITS = [
    pytest.param(
        {"name": "Velocity"},
        "renamed-read-object",
        "error",
        f"'Speed' is now called 'Velocity'; {NOT_KNOWN}; every dataset, recording and script "
        "keyed by the old spelling needs migrating",
        id="renamed with its id kept",
    ),
    pytest.param(
        {"condition": "defined(FAST)"},
        "narrowed-condition",
        "error",
        f"'Speed': {WRAPPED} {ABSENT}; {NOT_KNOWN}",
        id="given a condition",
    ),
    pytest.param(
        {"volatile": True},
        "changed-interface",
        "error",
        f"'Speed' is not the same object any more (volatile: true != false); {NOT_KNOWN}",
        id="turned volatile",
    ),
    pytest.param(
        {"limits": {"min": 0, "max": 200}},
        "widened-limits",
        "warning",
        f"'Speed': limits widened from [0, 100] to [0, 200]; {NOT_KNOWN}",
        id="its limits widened",
    ),
    pytest.param(
        {"limits": {"min": 0, "max": 50}},
        "narrowed-read-limits",
        "info",
        f"'Speed': limits tightened from [0, 100] to [0, 50]; {NOT_KNOWN}",
        id="its limits narrowed",
    ),
]
"""Each edit of the output ``Speed`` of a component read alone, the check it is, its severity and
its message."""


class TestAnOutputOfAComponentReadAloneIsGradedAsRead:
    """A supplier's gate is shown one component, and whoever reads its outputs is in the rest of
    the project, which the run never saw. So an output is graded as an object somebody reads by
    every grade that waits on a reader - renamed, given a condition, turned ``volatile``, its
    limits moved - as its removal already was, and each finding says the readers are not known
    rather than naming none. What the component keeps ``local`` no other component can read, and
    what it reads it reads itself, so both keep the grades they had."""

    ID: ClassVar[str] = "k7m2q9xr4t8w"
    LIMITS: ClassVar[dict[str, int]] = {"min": 0, "max": 100}

    @classmethod
    def speed(cls, scope: str, name: str = "Speed", **edit: Any) -> dict[str, Any]:
        """``Speed`` as ``Sup`` declares it, a measurement of 0 .. 100, with ``edit`` made to it;
        an input states no id, since a reader does not own the object."""
        own: dict[str, Any] = {} if scope == "input" else {"id": cls.ID}
        return declare(scope, name, **own, **{"limits": cls.LIMITS, **edit})

    @staticmethod
    def found(capsys: pytest.CaptureFixture[str]) -> list[tuple[str, str, str]]:
        report = json.loads(capsys.readouterr().out)
        return [
            (entry["check"], entry["severity"], entry["message"]) for entry in report["diagnostics"]
        ]

    def gate(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        scope: str,
        edit: dict[str, Any],
        *options: str,
    ) -> tuple[int, list[tuple[str, str, str]]]:
        """``ddd check --standalone --baseline`` of the component's next version against this
        one, both files alone, as a supplier runs it."""
        write_tree(
            tree,
            {
                "v1/sup.ddd.json": component("Sup", self.speed(scope)),
                "v2/sup.ddd.json": component("Sup", self.speed(scope, **edit)),
            },
        )
        capsys.readouterr()
        code = main(
            [
                "check",
                str(tree / "v2" / "sup.ddd.json"),
                "--standalone",
                "--baseline",
                str(tree / "v1" / "sup.ddd.json"),
                "--format",
                "json",
                "-W",
                "missing-id=ignore",
                *options,
            ]
        )
        return code, self.found(capsys)

    @pytest.mark.parametrize(("edit", "check", "severity", "message"), OUTPUT_EDITS)
    def test_the_supplier_gate_grades_the_output_as_one_somebody_reads(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        edit: dict[str, Any],
        check: str,
        severity: str,
        message: str,
    ) -> None:
        code, found = self.gate(tree, capsys, "output", edit)
        assert found == [(check, severity, message)], found
        assert code == (EXIT_FINDINGS if severity == "error" else EXIT_OK)

    def test_a_widened_output_stops_a_strict_gate(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, found = self.gate(tree, capsys, "output", {"limits": {"min": 0, "max": 200}})
        assert code == EXIT_OK and [entry[0] for entry in found] == ["widened-limits"]
        code, found = self.gate(
            tree, capsys, "output", {"limits": {"min": 0, "max": 200}}, "--strict"
        )
        assert code == EXIT_FINDINGS
        assert [entry[:2] for entry in found] == [("widened-limits", "error")]

    @pytest.mark.parametrize(("edit", "check", "severity", "message"), OUTPUT_EDITS)
    def test_compare_grades_it_so_against_the_project_that_took_the_component_in(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        edit: dict[str, Any],
        check: str,
        severity: str,
        message: str,
    ) -> None:
        """The candidate is the project, with a reader of the output; the baseline, one component
        file, was never shown it, and is graded as it is by the gate."""
        new = self.speed("output", **edit)
        reader = declare(
            "input",
            new["definition"]["name"],
            condition=new.get("condition"),
            volatile=new["definition"]["volatile"],
        )
        write_tree(
            tree,
            {
                "v1/sup.ddd.json": component("Sup", self.speed("output")),
                "p/p.ddd.json": project("Sup", "sup.ddd.json", "rdr.ddd.json"),
                "p/sup.ddd.json": component("Sup", new),
                "p/rdr.ddd.json": component("Rdr", reader),
            },
        )
        arguments = ["compare", str(tree / "v1" / "sup.ddd.json"), str(tree / "p" / "p.ddd.json")]
        capsys.readouterr()
        code = main([*arguments, "--format", "json", "-W", "missing-id=ignore"])
        assert self.found(capsys) == [(check, severity, message)]
        assert code == (EXIT_FINDINGS if severity == "error" else EXIT_OK)

    def test_a_renamed_output_the_project_reads_under_its_new_name_cannot_replace(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Its reader in the project reads the new name, and a reader of the baseline built
        elsewhere looks for the old one, which the component file cannot rule out."""
        write_tree(
            tree,
            {
                "v1/sup.ddd.json": component("Sup", self.speed("output")),
                "p/p.ddd.json": project("Sup", "sup.ddd.json", "rdr.ddd.json"),
                "p/sup.ddd.json": component("Sup", self.speed("output", "Velocity")),
                "p/rdr.ddd.json": component("Rdr", declare("input", "Velocity")),
            },
        )
        capsys.readouterr()
        code = main(
            [
                "compare",
                str(tree / "v1" / "sup.ddd.json"),
                str(tree / "p" / "p.ddd.json"),
                "-W",
                "missing-id=ignore",
            ]
        )
        report = capsys.readouterr().err
        assert code == EXIT_FINDINGS
        assert "error[renamed-read-object]" in report
        assert "p.ddd.json cannot replace sup.ddd.json" in report

    @pytest.mark.parametrize(
        ("edit", "graded"),
        [
            pytest.param(
                {"name": "Velocity"},
                [
                    (
                        "renamed-object",
                        "warning",
                        "'Speed' is now called 'Velocity'; every dataset, recording and script "
                        "keyed by the old spelling needs migrating",
                    )
                ],
                id="renamed with its id kept",
            ),
            pytest.param(
                {"condition": "defined(FAST)"},
                [
                    (
                        "changed-condition",
                        "warning",
                        f"'Speed': {WRAPPED} {ABSENT}",
                    )
                ],
                id="given a condition",
            ),
            pytest.param(
                {"volatile": True},
                [("changed-storage", "warning", "'Speed': volatile: true != false")],
                id="turned volatile",
            ),
            pytest.param({"limits": {"min": 0, "max": 200}}, [], id="its limits widened"),
            pytest.param(
                {"limits": {"min": 0, "max": 50}},
                [
                    (
                        "narrowed-limits",
                        "warning",
                        "'Speed': limits tightened from [0, 100] to [0, 50]",
                    )
                ],
                id="its limits narrowed",
            ),
        ],
    )
    def test_a_local_object_keeps_the_grades_of_one_nobody_reads(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        edit: dict[str, Any],
        graded: list[tuple[str, str, str]],
    ) -> None:
        code, found = self.gate(tree, capsys, "local", edit)
        assert found == graded, found
        assert code == EXIT_OK

    @pytest.mark.parametrize(
        ("edit", "graded"),
        [
            pytest.param(
                {"condition": "defined(FAST)"},
                (
                    "removed-input",
                    "info",
                    f"'Speed': {WRAPPED} Sup no longer reads it in a build where that condition is "
                    "false, which harms nobody",
                ),
                id="given a condition",
            ),
            pytest.param(
                {"volatile": True},
                (
                    "changed-interface",
                    "error",
                    "'Speed' is not the same object any more (volatile: true != false), read by "
                    "Sup",
                ),
                id="turned volatile",
            ),
            pytest.param(
                {"limits": {"min": 0, "max": 200}},
                (
                    "widened-limits",
                    "warning",
                    "'Speed': limits widened from [0, 100] to [0, 200], read by Sup",
                ),
                id="its limits widened",
            ),
            pytest.param(
                {"limits": {"min": 0, "max": 50}},
                (
                    "narrowed-read-limits",
                    "info",
                    "'Speed': limits tightened from [0, 100] to [0, 50], read by Sup",
                ),
                id="its limits narrowed",
            ),
        ],
    )
    def test_an_input_keeps_the_grades_of_its_reader_the_component(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        edit: dict[str, Any],
        graded: tuple[str, str, str],
    ) -> None:
        """The one reader of an input in a component read alone is the component, and it is
        named; an input states no id, so it has no rename to grade."""
        _, found = self.gate(tree, capsys, "input", edit)
        assert found == [graded], found

    PAIR: ClassVar[dict[str, Any]] = types(
        {"type": "external", "name": "Ha_t", "header": "ha.h"},
        struct_type("Pair_t", value_member("x", limits={"min": 0, "max": 100}), value_member("y")),
        struct_type("Bus_t", value_member("h", typename="Ha_t")),
    )

    def structured(
        self,
        tree: Path,
        name: str,
        variable: str = "Rec",
        typename: str = "Pair_t",
        condition: str | None = None,
        **definition: Any,
    ) -> DataDictionary:
        """``Sup`` writing one structured output, its types beside it in a project, which
        :func:`compare` is told is a component read alone."""
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project("Sup", f"{name}-t.ddd.json", f"{name}-a.ddd.json"),
                f"{name}-t.ddd.json": self.PAIR,
                f"{name}-a.ddd.json": component(
                    "Sup",
                    declare(
                        "output",
                        variable,
                        condition=condition,
                        id=self.ID,
                        typename=typename,
                        **definition,
                    ),
                ),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    @pytest.mark.parametrize(
        ("before", "after", "graded"),
        [
            pytest.param(
                {},
                {"variable": "Velocity"},
                [
                    (
                        "renamed-read-object",
                        f"'Rec.{member}' is now called 'Velocity.{member}'; {NOT_KNOWN}; every "
                        "dataset, recording and script keyed by the old spelling needs migrating",
                    )
                    for member in ("x", "y")
                ],
                id="a variable renamed is each leaf's rename",
            ),
            pytest.param(
                {},
                {"condition": "defined(FAST)"},
                [
                    (
                        "narrowed-condition",
                        f"'Rec': {WRAPPED} {ABSENT}; {NOT_KNOWN}",
                    )
                ],
                id="a condition at the variable",
            ),
            pytest.param(
                {},
                {"volatile": True},
                [
                    (
                        "changed-interface",
                        f"'Rec' is not the same object any more (volatile: true != false); "
                        f"{NOT_KNOWN}",
                    )
                ],
                id="volatile at the variable",
            ),
            pytest.param(
                {"typename": "Bus_t"},
                {"typename": "Bus_t", "variable": "Velocity"},
                [
                    (
                        "renamed-read-object",
                        f"'Rec' is now called 'Velocity'; {NOT_KNOWN}; every dataset, recording "
                        "and script keyed by the old spelling needs migrating",
                    )
                ],
                id="a variable with no leaf renamed at the variable",
            ),
        ],
    )
    def test_a_structured_output_is_graded_so_at_the_variable_and_at_each_leaf(
        self,
        tree: Path,
        before: dict[str, Any],
        after: dict[str, Any],
        graded: list[tuple[str, str]],
    ) -> None:
        old = self.structured(tree, "old", **before)
        new = self.structured(tree, "new", **after)
        bag = DiagnosticBag(SeverityPolicy.from_strings(()))
        compare(old, new, bag, baseline_alone=True)
        assert [(found.check, found.message) for found in bag] == graded, messages(bag)

    def test_a_leaf_of_a_structured_output_widened_is_graded_as_read(self, tree: Path) -> None:
        old = self.structured(tree, "old")
        write_tree(
            tree,
            {
                "new-t.ddd.json": types(
                    struct_type(
                        "Pair_t",
                        value_member("x", limits={"min": 0, "max": 200}),
                        value_member("y"),
                    )
                ),
                "new.ddd.json": project("Sup", "new-t.ddd.json", "new-a.ddd.json"),
                "new-a.ddd.json": component(
                    "Sup", declare("output", "Rec", id=self.ID, typename="Pair_t")
                ),
            },
        )
        new = resolve(tree, "new.ddd.json")
        bag = DiagnosticBag(SeverityPolicy.from_strings(()))
        compare(old, new, bag, baseline_alone=True)
        assert [(found.check, found.message) for found in bag] == [
            ("widened-limits", f"'Rec.x': limits widened from [0, 100] to [0, 200]; {NOT_KNOWN}")
        ], messages(bag)


class TestTheConditionOfAnInputReadAloneIsItsReaders:
    """A component read alone holds no producer of what it reads, so the condition recorded on an
    input of it is the component's own: the builds it reads the object in, and not those the object
    is there in, which is its producer's to say. A condition added is therefore the component
    reading less, an information as an input dropped is, and one replaced or dropped a warning,
    since the component may then read the object where it did not.

    That takes a component file on both sides, neither of them producing the object. A producer in
    the candidate puts its own condition there, and a project defines every object it holds, one
    that nobody in it produces too, under the condition of its first declaration, whoever's that
    is: there a reader looks for an object that is not there, and both keep
    ``narrowed-condition``. An archived dictionary carries no mark of how it was read, and is taken
    for a project's.
    """

    REC: ClassVar[dict[str, Any]] = struct_type("Rec_t", value_member("x"), value_member("y"))
    TURBO: ClassVar[str] = "defined(TURBO)"

    SHAPES: ClassVar[dict[str, tuple[dict[str, Any], dict[str, Any]]]] = {
        "plain": ({}, {}),
        "structured": ({"typename": "Rec_t"}, {"typename": "Rec_t"}),
        "a plain one turned structured": ({}, {"typename": "Rec_t"}),
        "a structured one turned plain": ({"typename": "Rec_t"}, {}),
    }

    CHANGES: ClassVar[list[Any]] = [
        pytest.param(
            None,
            TURBO,
            "removed-input",
            "info",
            "'Speed': condition none became 'defined(TURBO)', so Panel no longer reads it in a "
            "build where that condition is false, which harms nobody",
            id="added",
        ),
        pytest.param(
            TURBO,
            "defined(SPORT)",
            "changed-condition",
            "warning",
            "'Speed': condition 'defined(TURBO)' became 'defined(SPORT)', so the builds Panel "
            "reads it in have changed",
            id="replaced",
        ),
        pytest.param(
            TURBO,
            None,
            "changed-condition",
            "warning",
            "'Speed': condition 'defined(TURBO)' became none, so Panel now reads it in every build",
            id="dropped",
        ),
    ]
    """What each change of the condition is as the reader's own."""

    OBJECTS: ClassVar[list[Any]] = [
        pytest.param(
            None,
            TURBO,
            "narrowed-condition",
            "error",
            f"'Speed': condition none became 'defined(TURBO)', so {ABSENT}; read by Panel, whose "
            "builds do not link there",
            id="added",
        ),
        pytest.param(
            TURBO,
            "defined(SPORT)",
            "narrowed-condition",
            "error",
            "'Speed': condition 'defined(TURBO)' became 'defined(SPORT)', so the builds it is "
            "present in have changed; read by Panel, whose builds do not link there",
            id="replaced",
        ),
        pytest.param(
            TURBO,
            None,
            "changed-condition",
            "warning",
            "'Speed': condition 'defined(TURBO)' became none, so it is now present in every build",
            id="dropped",
        ),
    ]
    """What each is as the object's, which any object a component reads has."""

    @classmethod
    def panel(
        cls, condition: str | None, scope: str = "input", **definition: Any
    ) -> dict[str, Any]:
        """``Panel`` with the one object ``Speed``, and the structure it may be of."""
        speed = declare(scope, "Speed", condition=condition, **definition)
        return component("Panel", speed, types=[cls.REC])

    @staticmethod
    def asked(
        capsys: pytest.CaptureFixture[str], *arguments: object
    ) -> tuple[int, list[tuple[str, str, str]]]:
        """The exit code of a command and what it says of the comparison, but for the leaves a
        change of form brings and takes, and the notice of what no component of a file reads."""
        capsys.readouterr()
        relaxed = [
            one for check in ("missing-id", "unused-output") for one in ("-W", f"{check}=ignore")
        ]
        code = main([*map(str, arguments), "--format", "json", *relaxed])
        report = json.loads(capsys.readouterr().out)
        return code, [
            (entry["check"], entry["severity"], entry["message"]) for entry in report["diagnostics"]
        ]

    def versions(self, tree: Path, was: dict[str, Any], now: dict[str, Any]) -> tuple[Path, Path]:
        write_tree(tree, {"v1/panel.ddd.json": was, "v2/panel.ddd.json": now})
        return tree / "v1" / "panel.ddd.json", tree / "v2" / "panel.ddd.json"

    @pytest.mark.parametrize("shape", sorted(SHAPES))
    @pytest.mark.parametrize(("was", "now", "check", "severity", "message"), CHANGES)
    def test_the_gate_of_the_component_grades_it_as_the_readers_own(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        shape: str,
        was: str | None,
        now: str | None,
        check: str,
        severity: str,
        message: str,
    ) -> None:
        """``ddd check --standalone --baseline``, one version of the file against the next: said
        once, at the variable, whichever form it has, and beside the change of form where it
        changes that as well."""
        before, after = self.SHAPES[shape]
        old, new = self.versions(tree, self.panel(was, **before), self.panel(now, **after))
        code, found = self.asked(capsys, "check", new, "--standalone", "--baseline", old)
        assert [entry for entry in found if ": condition " in entry[2]] == [
            (check, severity, message)
        ], found
        if before == after:
            assert (code, len(found)) == (EXIT_OK, 1), found
        else:
            assert (code, found[0][0]) == (EXIT_FINDINGS, "changed-interface"), found

    @pytest.mark.parametrize(("was", "now", "check", "severity", "message"), CHANGES)
    def test_compare_grades_the_two_files_alike(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        was: str | None,
        now: str | None,
        check: str,
        severity: str,
        message: str,
    ) -> None:
        """``ddd compare`` reads the candidate as a project's file, so the producer nobody showed
        it is a finding of the candidate, and the condition is the reader's all the same."""
        old, new = self.versions(tree, self.panel(was), self.panel(now))
        code, found = self.asked(capsys, "compare", old, new)
        assert code == EXIT_FINDINGS
        assert {entry[0] for entry in found} == {"missing-producer", check}, found
        assert (check, severity, message) in found
        code, found = self.asked(capsys, "compare", old, new, "-W", "missing-producer=ignore")
        assert (code, found) == (EXIT_OK, [(check, severity, message)])

    def test_a_strict_gate_lets_the_component_read_less_and_stops_it_reading_elsewhere(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = self.versions(tree, self.panel(None), self.panel(self.TURBO))
        gate = ["--standalone", "--strict", "--baseline"]
        code, found = self.asked(capsys, "check", new, *gate, old)
        assert (code, [entry[:2] for entry in found]) == (EXIT_OK, [("removed-input", "info")])
        code, found = self.asked(capsys, "check", old, *gate, new)
        assert (code, [entry[:2] for entry in found]) == (
            EXIT_FINDINGS,
            [("changed-condition", "error")],
        )

    @pytest.mark.parametrize(("was", "now", "check", "severity", "message"), OBJECTS)
    def test_a_producer_in_the_candidate_puts_its_own_condition_there(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        was: str | None,
        now: str | None,
        check: str,
        severity: str,
        message: str,
    ) -> None:
        """The project the component is taken into, which has the producer, and the component
        itself producing the object now: the condition says in which builds the object is
        there. The producer the project shows is no change, and the component turned producer is
        one."""
        old, new = self.versions(tree, self.panel(was), self.panel(now, scope="output"))
        write_tree(
            tree,
            {
                "p/p.ddd.json": project("Panel", "motor.ddd.json", "panel.ddd.json"),
                "p/motor.ddd.json": component("Motor", declare("output", "Speed", condition=now)),
                "p/panel.ddd.json": self.panel(now),
            },
        )
        code, found = self.asked(capsys, "compare", old, tree / "p" / "p.ddd.json")
        assert found == [(check, severity, message)]
        assert code == (EXIT_FINDINGS if severity == "error" else EXIT_OK)
        code, found = self.asked(capsys, "check", new, "--standalone", "--baseline", old)
        assert (check, severity, message) in found
        assert {entry[0] for entry in found} == {check, "changed-owner"}, found

    @pytest.mark.parametrize("declared", ["by the component itself", "by another before it"])
    @pytest.mark.parametrize(("was", "now", "check", "severity", "message"), OBJECTS)
    def test_a_project_is_held_to_the_builds_it_defines_the_object_in(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        declared: str,
        was: str | None,
        now: str | None,
        check: str,
        severity: str,
        message: str,
    ) -> None:
        """The project the component is taken into lives with nobody producing the object, so DDD
        defines it there, under the condition of its first declaration. That is the component's
        own, or the one of another reader listed before it, the component's file being the very
        one that was handed over: read in every build, and there in some."""
        another = declared == "by another before it"
        old, new = self.versions(tree, self.panel(was), self.panel(was if another else now))
        first = {"dash.ddd.json": component("Dash", declare("input", "Speed", condition=now))}
        files = first if another else {}
        write_tree(new.parent, {**files, "p.ddd.json": project("Panel", *files, new.name)})
        root = new.with_name("p.ddd.json")
        relaxed = ["-W", "missing-producer=ignore"]
        for arguments in (["compare", old, root], ["check", root, "--baseline", old]):
            code, found = self.asked(capsys, *arguments, *relaxed)
            assert (check, severity, message) in found, (arguments, found)
            assert {entry[0] for entry in found} - {"condition-mismatch"} == {check}, found
            assert code == (EXIT_FINDINGS if severity == "error" else EXIT_OK), arguments

    @pytest.mark.parametrize(
        ("was", "now", "alone", "beside_another"),
        [
            pytest.param(*own.values[:2], own.values[2:], objects.values[2:], id=own.id)
            for own, objects in zip(CHANGES, OBJECTS, strict=True)
        ],
    )
    def test_a_project_read_alone_holds_the_condition_of_its_one_reader(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        was: str | None,
        now: str | None,
        alone: tuple[str, str, str],
        beside_another: tuple[str, str, str],
    ) -> None:
        """A project under ``--standalone`` shows no producer either, so where the component is
        the one that reads the object there, the condition recorded is the component's own. Where
        another component of the project reads it as well, on either side, the one recorded may be
        the other's, and says where the object is."""
        old, new = self.versions(tree, self.panel(was), self.panel(now))
        for file, condition in ((old, was), (new, now)):
            write_tree(
                file.parent,
                {
                    "dash.ddd.json": component(
                        "Dash", declare("input", "Speed", condition=condition)
                    ),
                    "one.ddd.json": project("Panel", file.name),
                    "two.ddd.json": project("Panel", "dash.ddd.json", file.name),
                },
            )
        gate = ["--standalone", "--baseline"]
        for baseline in (old, old.with_name("one.ddd.json")):
            code, found = self.asked(
                capsys, "check", new.with_name("one.ddd.json"), *gate, baseline
            )
            assert (code, found) == (EXIT_OK, [alone]), baseline
        check, severity, message = beside_another
        both = message.replace("read by Panel", "read by Dash, Panel")
        for candidate, baseline, expected in (
            (new.with_name("two.ddd.json"), old, message),
            (new.with_name("one.ddd.json"), old.with_name("two.ddd.json"), both),
        ):
            code, found = self.asked(capsys, "check", candidate, *gate, baseline)
            assert found == [(check, severity, expected)]
            assert code == (EXIT_FINDINGS if severity == "error" else EXIT_OK)

    @pytest.mark.parametrize(("was", "now", "check", "severity", "message"), OBJECTS)
    def test_an_archived_candidate_is_taken_for_a_projects(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        was: str | None,
        now: str | None,
        check: str,
        severity: str,
        message: str,
    ) -> None:
        """``ddd dump --standalone`` of the component's next version carries no mark of how it was
        read, as one of the baseline does not."""
        old, new = self.versions(tree, self.panel(was), self.panel(now))
        dump = tree / "v2.json"
        assert main(["dump", str(new), "--standalone", "-o", str(dump)]) == EXIT_OK
        code, found = self.asked(capsys, "compare", old, dump)
        assert found == [(check, severity, message)]
        assert code == (EXIT_FINDINGS if severity == "error" else EXIT_OK)

    def test_an_output_the_component_only_reads_now_is_no_input_of_the_baselines(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The baseline produces the object, so the condition recorded there is the object's and
        so is the change of it: whoever read the output finds it in no build the component's next
        version leaves out, if in any."""
        old, new = self.versions(tree, self.panel(None, scope="output"), self.panel(self.TURBO))
        code, found = self.asked(capsys, "compare", old, new, "-W", "missing-producer=ignore")
        assert (code, found) == (
            EXIT_FINDINGS,
            [
                (
                    "narrowed-condition",
                    "error",
                    f"'Speed': condition none became 'defined(TURBO)', so {ABSENT}; {NOT_KNOWN}",
                )
            ],
        )

    def test_a_project_that_lives_with_a_missing_producer_keeps_its_error(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """DDD defines an object nobody in the project produces, under the condition recorded on
        it, so a reader built against the baseline does not link where that one is false. An
        archived dump of the component read alone is one of these: it carries no mark of how it
        was read."""
        old, new = self.versions(tree, self.panel(None), self.panel(self.TURBO))
        for root in (old, new):
            write_tree(root.parent, {"p.ddd.json": project("Panel", root.name)})
        said = (
            "narrowed-condition",
            "error",
            f"'Speed': condition none became 'defined(TURBO)', so {ABSENT}; read by Panel, whose "
            "builds do not link there",
        )
        projects = [new.with_name("p.ddd.json"), "--baseline", old.with_name("p.ddd.json")]
        relaxed = ["-W", "missing-producer=ignore"]
        code, found = self.asked(capsys, "check", *projects, *relaxed)
        assert (code, found) == (EXIT_FINDINGS, [said])
        dump = tree / "v1.json"
        assert main(["dump", str(old), "--standalone", "-o", str(dump)]) == EXIT_OK
        code, found = self.asked(capsys, "check", new, "--standalone", "--baseline", dump)
        assert (code, found) == (EXIT_FINDINGS, [said])


class TestConstantsAndRastersAreComparedAsEntries:
    """The vocabularies an object reaches the outputs through.

    Every constant reaches the generated header as a macro and the a2l as a ``SYSTEM_CONSTANT``, and
    every raster is an ``EVENT`` the ``IF_DATA`` of each object that names it points at. A constant
    no object is dimensioned by, or a raster renumbered, changes nothing the objects compare on:
    compared by its objects alone, a delivery whose outputs differ would replace its predecessor
    under ``--strict``.
    """

    def delivery(
        self,
        tree: Path,
        name: str,
        *,
        gain: int | float | None = 2,
        gain_name: str = "GAIN",
        cells: int = 4,
        event: int = 1,
        cycle: str = "10ms",
        extra_raster: bool = False,
    ) -> DataDictionary:
        """``Arr`` sized by the constant ``N``, ``X`` measured in the raster ``10ms``, and a
        ``GAIN`` that no object uses."""
        constants = [{"name": "N", "value": cells}]
        if gain is not None:
            constants.append({"name": gain_name, "value": gain})
        rasters = [
            {"raster": "1ms", "event": 0, "cycle": "1ms"},
            {"raster": "10ms", "event": event, "cycle": cycle},
        ]
        if extra_raster:
            rasters.append({"raster": "100ms", "event": 5, "cycle": "100ms"})
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project(
                    "P", f"{name}-c.ddd.json", f"{name}-r.ddd.json", f"{name}-a.ddd.json"
                ),
                f"{name}-c.ddd.json": {"constants": constants},
                f"{name}-r.ddd.json": {"rasters": rasters},
                f"{name}-a.ddd.json": component(
                    "A",
                    declare("local", "Arr", dimensions=["N"]),
                    declare("local", "X", raster="10ms"),
                ),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    def written(self, tree: Path, name: str, number: str) -> DataDictionary:
        """A delivery whose ``GAIN`` is this text in the file: what a json writer makes of a
        number is one spelling of it, and the author picks the spelling."""
        self.delivery(tree, name, gain=12345)
        vocabulary = tree / f"{name}-c.ddd.json"
        text = vocabulary.read_text(encoding="utf-8")
        assert text.count("12345") == 1
        write_tree(tree, {vocabulary.name: text.replace("12345", number)})
        return resolve(tree, f"{name}.ddd.json")

    def strict(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> tuple[tuple[int, str], tuple[int, str]]:
        """Both sides as descriptions, and the baseline as a dump, each under ``--strict``."""
        described = ruling(tree, capsys, "--strict")
        assert main(["dump", str(tree / "old.ddd.json"), "-o", str(tree / "old.json")]) == EXIT_OK
        capsys.readouterr()
        code = main(["compare", str(tree / "old.json"), str(tree / "new.ddd.json"), "--strict"])
        return described, (code, capsys.readouterr().err)

    def cannot_replace(self, tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
        for code, report in self.strict(tree, capsys):
            assert code == EXIT_FINDINGS, report
            assert "cannot replace" in report

    def can_replace(self, tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
        for code, report in self.strict(tree, capsys):
            assert code == EXIT_OK, report
            assert "can replace" in report and "cannot replace" not in report

    def test_two_identical_deliveries_compare_clean(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new")
        assert checks(verdict(old, new)) == []
        self.can_replace(tree, capsys)

    def test_a_constant_no_object_uses_changing_its_value_is_a_changed_interface(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Every reader's header holds the macro, whatever the objects hold."""
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", gain=3)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"], messages(bag)
        assert "constant 'GAIN' is not the same any more (value: 3 != 2)" in messages(bag)
        self.cannot_replace(tree, capsys)

    def test_a_constant_gone_is_an_error_of_its_own(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A reader that uses the macro no longer builds."""
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", gain=None)
        bag = verdict(old, new)
        assert checks(bag) == ["removed-constant"], messages(bag)
        assert "constant 'GAIN' is gone; a reader that uses it no longer builds" in messages(bag)
        self.cannot_replace(tree, capsys)

    def test_a_constant_renamed_is_one_removal_and_one_addition(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A constant has no id to pair a rename by, so the old name is gone and the new one
        arrived; the removal is the error, since a reader names the old macro."""
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", gain_name="AMPLIFICATION")
        bag = verdict(old, new)
        assert sorted(checks(bag)) == ["added-constant", "removed-constant"], messages(bag)
        assert "constant 'GAIN' is gone" in messages(bag)
        assert "constant 'AMPLIFICATION' is new in P (2)" in messages(bag)
        self.cannot_replace(tree, capsys)

    def test_a_constant_added_is_information(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old", gain=None)
        new = self.delivery(tree, "new")
        bag = verdict(old, new)
        assert checks(bag) == ["added-constant"], messages(bag)
        assert "constant 'GAIN' is new in P (2)" in messages(bag)
        self.can_replace(tree, capsys)

    def test_the_constants_gone_and_the_new_ones_are_told_by_name(self, tree: Path) -> None:
        """Whatever the order their files list them in, and the same in every run."""
        for side, names in (("old", "ZYXCBA"), ("new", "WVUFED")):
            constants = [{"name": name, "value": 1} for name in names]
            write_tree(
                tree,
                {
                    f"{side}.ddd.json": project("P", f"{side}-c.ddd.json"),
                    f"{side}-c.ddd.json": {"constants": constants},
                },
            )
        bag = verdict(resolve(tree, "old.ddd.json"), resolve(tree, "new.ddd.json"))
        assert [(found.check, found.message.split("'")[1]) for found in bag] == [
            *(("removed-constant", name) for name in "ABCXYZ"),
            *(("added-constant", name) for name in "DEFUVW"),
        ]

    @pytest.mark.parametrize(
        ("was", "now", "said"),
        [
            ("2", "2.0", "2.0 != 2"),
            ("2.0", "2", "2 != 2.0"),
            ("1000", "1e3", "1000.0 != 1000"),
            ("0", "0.0", "0.0 != 0"),
            ("0.0", "-0.0", "-0.0 != 0.0"),
            ("-0.0", "0.0", "0.0 != -0.0"),
        ],
    )
    def test_a_constant_that_reaches_the_outputs_as_another_literal_is_a_changed_interface(
        self, tree: Path, capsys: pytest.CaptureFixture[str], was: str, now: str, said: str
    ) -> None:
        """The number stands and the macro does not: a reader's ``#if GAIN == 2`` or ``x[GAIN]``
        no longer compiles under ``2.0``, and its ``a / GAIN`` is another division. The sign of a
        zero reaches the macro too, as it reaches the bytes of an initial value."""
        old, new = self.written(tree, "old", was), self.written(tree, "new", now)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"], messages(bag)
        assert f"constant 'GAIN' is not the same any more (value: {said})" in messages(bag)
        self.cannot_replace(tree, capsys)

    @pytest.mark.parametrize(
        ("was", "now"),
        [("2.0", "2.00"), ("1000.0", "1e3"), ("0", "-0"), ("2.5", "25e-1")],
    )
    def test_a_constant_respelled_that_reaches_the_outputs_as_it_did_is_no_change(
        self, tree: Path, capsys: pytest.CaptureFixture[str], was: str, now: str
    ) -> None:
        old, new = self.written(tree, "old", was), self.written(tree, "new", now)
        assert checks(verdict(old, new)) == []
        self.can_replace(tree, capsys)

    def test_a_constant_is_changed_exactly_where_an_output_carries_it_otherwise(
        self, tree: Path
    ) -> None:
        """Judged by the files a reader and a measuring tool are given, and not by the rule."""
        numbers = ["2", "2.0", "2.00", "20e-1", "0", "-0", "0.0", "-0.0", "-0e5", "1000", "1e3"]
        numbers += [
            "10000000000000000",
            "1e16",
            "0.1",
            "0.10000000000000001",
            "1e-7",
            "-2147483649",
        ]
        sides = {number: self.written(tree, f"s{at}", number) for at, number in enumerate(numbers)}
        carried = {
            number: [
                line
                for file in render_files(side, tree / "gen")
                for line in file.content.splitlines()
                if "GAIN" in line
            ]
            for number, side in sides.items()
        }
        assert carried["2"] == ["#define GAIN 2", '      SYSTEM_CONSTANT "GAIN" "2"']
        for was, old in sides.items():
            for now, new in sides.items():
                expected = ["changed-interface"] if carried[was] != carried[now] else []
                assert checks(verdict(old, new)) == expected, (was, now)

    def test_a_constant_that_arrived_is_told_as_the_outputs_carry_it(self, tree: Path) -> None:
        old = self.delivery(tree, "old", gain=None)
        assert "constant 'GAIN' is new in P (2.0)" in messages(
            verdict(old, self.written(tree, "new", "2.00"))
        )
        assert "constant 'GAIN' is new in P (-0.0)" in messages(
            verdict(old, self.written(tree, "new", "-0.0"))
        )

    def test_a_constant_that_dimensions_an_object_is_said_at_both(self, tree: Path) -> None:
        """The macro and the size are two facts, and the object's shape is still said at the
        object, as the layout says it at each variable."""
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", cells=5)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-interface"] * 2, messages(bag)
        assert "constant 'N' is not the same any more (value: 5 != 4)" in messages(bag)
        assert "'Arr' is not the same object any more (shape: [N=5] != [N=4])" in messages(bag)

    def test_a_raster_given_another_event_is_a_changed_storage(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Every ``IF_DATA`` that names it carries the event."""
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", event=7)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-storage"], messages(bag)
        assert "raster '10ms' is not the same any more (event: 7 != 1)" in messages(bag)
        self.cannot_replace(tree, capsys)

    def test_a_raster_given_another_cycle_is_a_changed_storage(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", cycle="20ms")
        bag = verdict(old, new)
        assert checks(bag) == ["changed-storage"], messages(bag)
        assert "raster '10ms' is not the same any more (cycle: '20ms' != '10ms')" in messages(bag)
        self.cannot_replace(tree, capsys)

    def test_a_raster_respelled_with_the_same_period_is_no_change(self, tree: Path) -> None:
        old = self.delivery(tree, "old")
        new = self.delivery(tree, "new", cycle="10000us")
        assert checks(verdict(old, new)) == []

    def test_a_raster_no_object_names_coming_or_going_says_nothing(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """An object that names a raster says its own change, and one that names none has
        nothing the raster reaches."""
        bare = self.delivery(tree, "old")
        more = self.delivery(tree, "new", extra_raster=True)
        assert checks(verdict(bare, more)) == []
        assert checks(verdict(more, bare)) == []
        self.can_replace(tree, capsys)

    def test_a_baseline_of_format_3_recorded_no_constants_to_compare(self, tree: Path) -> None:
        """Against a dump that predates the vocabulary every constant of the candidate would
        arrive, and none could have changed or gone."""
        old = without_spellings(self.delivery(tree, "old", gain=None))
        new = self.delivery(tree, "new", gain=3)
        assert checks(verdict(old, new)) == []
        assert checks(verdict(old, new.model_copy(update={"constants": ()}))) == []


class TestAShapeIsToldWithTheSizesItsConstantsGive:
    """A dimension a constant names is spelled with the size, ``N=4``: the spelling alone read
    the same on both sides of a size that changed behind it, ``[N] != [N]``."""

    @staticmethod
    def sized(tree: Path, name: str, size: int, *dimensions: object) -> DataDictionary:
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project("P", f"{name}-c.ddd.json", f"{name}-a.ddd.json"),
                f"{name}-c.ddd.json": {"constants": [{"name": "N", "value": size}]},
                f"{name}-a.ddd.json": component(
                    "A",
                    declare(
                        "local", "Arr", "uint8", kind="value_block", dimensions=list(dimensions)
                    ),
                ),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    def test_a_constants_changed_value_shows_both_sizes(self, tree: Path) -> None:
        old = self.sized(tree, "old", 4, "N")
        new = self.sized(tree, "new", 8, "N")
        bag = verdict(old, new)
        assert "(shape: [N=8] != [N=4])" in messages(bag)
        assert "[N] != [N]" not in messages(bag)

    def test_a_constant_that_arrived_for_a_number_is_told_beside_it(self, tree: Path) -> None:
        old = self.sized(tree, "old", 4, 4)
        new = self.sized(tree, "new", 8, "N")
        assert "(shape: [N=8] != [4])" in messages(verdict(old, new))

    def test_a_number_that_replaced_a_constant_is_told_beside_it(self, tree: Path) -> None:
        old = self.sized(tree, "old", 4, "N")
        new = self.sized(tree, "new", 8, 8)
        assert "(shape: [8] != [N=4])" in messages(verdict(old, new))

    def test_a_second_dimension_is_spelled_beside_the_first(self, tree: Path) -> None:
        old = self.sized(tree, "old", 4, "N", 2)
        new = self.sized(tree, "new", 8, "N", 2)
        assert "(shape: [N=8][2] != [N=4][2])" in messages(verdict(old, new))

    def test_a_baseline_without_spellings_is_told_the_candidates_size(self, tree: Path) -> None:
        old = without_spellings(self.sized(tree, "old", 4, 4))
        new = self.sized(tree, "new", 8, "N")
        assert "(shape: [N=8] != [4])" in messages(verdict(old, new))

    def test_a_structured_variables_array_is_told_the_same_way(self, tree: Path) -> None:
        def delivery(name: str, size: int) -> DataDictionary:
            write_tree(
                tree,
                {
                    f"{name}.ddd.json": project(
                        "P", f"{name}-c.ddd.json", f"{name}-t.ddd.json", f"{name}-a.ddd.json"
                    ),
                    f"{name}-c.ddd.json": {"constants": [{"name": "N", "value": size}]},
                    f"{name}-t.ddd.json": {
                        "types": [struct_type("Rec_t", value_member("v"))],
                    },
                    f"{name}-a.ddd.json": component(
                        "A",
                        declare("local", "Rec", typename="Rec_t", dimensions=["N"]),
                    ),
                },
            )
            return resolve(tree, f"{name}.ddd.json")

        bag = verdict(delivery("old", 2), delivery("new", 3))
        assert "'Rec' is not the same object any more (shape: [N=3] != [N=2])" in messages(bag)


class TestAMembersChangeIsToldPerPathInNumericOrder:
    """One edit of a structure's member is told at every path it reaches, and the paths are in
    the order ``ddd list`` gives them: ``[2]`` before ``[10]``, which a plain sort of the names
    put the other way round."""

    @staticmethod
    def delivery(
        tree: Path, name: str, *, unit: str = "rpm", id_of_cells: str | None = None, cells: str
    ) -> DataDictionary:
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project("P", f"{name}-t.ddd.json", f"{name}-a.ddd.json"),
                f"{name}-t.ddd.json": {
                    "types": [struct_type("Cell_t", value_member("raw", "uint16", unit=unit))]
                },
                f"{name}-a.ddd.json": component(
                    "A",
                    declare(
                        "local",
                        cells,
                        typename="Cell_t",
                        dimensions=[12],
                        **({} if id_of_cells is None else {"id": id_of_cells}),
                    ),
                ),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    @staticmethod
    def paths(bag: DiagnosticBag) -> list[str]:
        return [
            diagnostic.message.split("'")[1]
            for diagnostic in bag
            if diagnostic.check == "changed-interface"
        ]

    def test_an_edit_of_a_member_is_told_at_every_path_in_numeric_order(self, tree: Path) -> None:
        old = self.delivery(tree, "old", cells="Cells")
        new = self.delivery(tree, "new", unit="km/h", cells="Cells")
        listed = [leaf.path for leaf in old.leaves]
        assert listed[:3] == ["Cells[0].raw", "Cells[1].raw", "Cells[2].raw"]
        bag = verdict(old, new)
        assert self.paths(bag) == listed
        first = next(diagnostic for diagnostic in bag if diagnostic.check == "changed-interface")
        assert first.message == (
            "'Cells[0].raw' is not the same object any more (unit: 'km/h' != 'rpm')"
        )

    def test_what_went_is_told_in_numeric_order(self, tree: Path) -> None:
        old = self.delivery(tree, "old", cells="Cells")
        new = self.delivery(tree, "new", cells="Others")
        bag = verdict(old, new)
        gone = [d.message.split("'")[1] for d in bag if d.check == "removed-unused-object"]
        assert gone == [leaf.path for leaf in old.leaves]
        arrived = [d.message.split("'")[1] for d in bag if d.check == "added-object"]
        assert arrived == [leaf.path for leaf in new.leaves]

    def test_a_reused_name_is_told_in_numeric_order(self, tree: Path) -> None:
        old = self.delivery(tree, "old", id_of_cells="k7m2q9xr4t8w", cells="Cells")
        new = self.delivery(tree, "new", id_of_cells="p3rt5vwx9z2q", cells="Cells")
        bag = verdict(old, new)
        told = [d.message.split("'")[1] for d in bag if d.check == "reused-name"]
        assert told == [leaf.path for leaf in old.leaves]

    def test_a_rename_is_told_in_numeric_order(self, tree: Path) -> None:
        old = self.delivery(tree, "old", id_of_cells="k7m2q9xr4t8w", cells="Cells")
        new = self.delivery(tree, "new", id_of_cells="k7m2q9xr4t8w", cells="Others")
        bag = DiagnosticBag()
        paired = compare(old, new, bag)
        assert [row["to"] for row in renames(paired)] == [leaf.path for leaf in new.leaves]
        told = [d.message.split("'")[1] for d in bag if d.check == "renamed-object"]
        assert told == [leaf.path for leaf in old.leaves]


class TestNoInitAndExplicitZerosAreOneStorage:
    """An object stating no init and one stating zeros produce the same bytes: ``null`` is
    equal to an init of explicit zeros, as it is to the array they fill."""

    ARRAY: ClassVar[dict[str, Any]] = {"kind": "value_block", "dimensions": [2]}
    TEXT: ClassVar[dict[str, Any]] = {
        "kind": "value_block",
        "dimensions": [4],
        "conversion": {"kind": "string"},
    }

    def pair(
        self,
        tree: Path,
        before: object,
        after: object,
        datatype: str = "uint8",
        **shape: Any,
    ) -> tuple[DataDictionary, DataDictionary]:
        shape = shape or {"kind": "measurement"}
        stated = {} if before is None else {"init": before}
        then = {} if after is None else {"init": after}
        return (
            one_component(tree, "old", declare("local", "S", datatype, **shape, **stated)),
            one_component(tree, "new", declare("local", "S", datatype, **shape, **then)),
        )

    @pytest.mark.parametrize(
        ("shape", "zeros"),
        [
            ({"kind": "measurement"}, 0),
            (ARRAY, [0, 0]),
            (ARRAY, 0),
            (TEXT, ""),
        ],
        ids=["a scalar zero", "a list of zeros", "a scalar zero for an array", "an empty text"],
    )
    @pytest.mark.parametrize("flip", [False, True], ids=["added", "dropped"])
    def test_stating_zeros_where_none_was_stated_is_no_change(
        self, tree: Path, shape: dict[str, Any], zeros: object, flip: bool
    ) -> None:
        old, new = self.pair(tree, None, zeros, **shape)
        if flip:
            old, new = new, old
        assert checks(verdict(old, new)) == []

    def test_it_holds_under_strict_for_the_verdict(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.pair(tree, None, 0)
        code, report = ruling(tree, capsys, "--strict")
        assert code == EXIT_OK, report
        assert "can replace" in report and "cannot replace" not in report

    def test_zeros_against_no_init_are_equal_for_a_float_too(self, tree: Path) -> None:
        old, new = self.pair(tree, None, 0.0, "float32")
        assert checks(verdict(old, new)) == []

    def test_a_negative_zero_is_not_the_zeros_none_stores(self, tree: Path) -> None:
        old, new = self.pair(tree, None, -0.0, "float32")
        assert checks(verdict(old, new)) == ["changed-storage"]

    @pytest.mark.parametrize("stated", [1, [0, 1]], ids=["a one", "one element"])
    def test_an_init_that_is_not_all_zeros_is_still_a_change(
        self, tree: Path, stated: object
    ) -> None:
        old, new = self.pair(tree, None, stated, **self.ARRAY)
        bag = verdict(old, new)
        assert checks(bag) == ["changed-storage"]
        assert "init:" in messages(bag)

    def test_zeros_against_a_different_zero_spelling_stay_silent(self, tree: Path) -> None:
        """What was already silent: ``0`` against the empty text, over the same four bytes."""
        old = one_component(tree, "old", declare("local", "S", "uint8", init=0, **self.TEXT))
        new = one_component(tree, "new", declare("local", "S", "uint8", init="", **self.TEXT))
        assert checks(verdict(old, new)) == []

    def test_the_first_difference_names_the_zeros_none_stands_for(self, tree: Path) -> None:
        old, new = self.pair(tree, None, [0, 7], **self.ARRAY)
        assert "first differs at [1]: 7 != 0" in messages(verdict(old, new))


class TestAnObjectThatLostItsProducerWhileSomebodyReadsItIsAnError:
    """A candidate dictionary dumped from a project that failed holds an object a component reads
    and that nobody produces any more: compared as ``changed-owner`` alone, it would pass as a
    replacement. It is ``missing-producer``, the id ``ddd check`` gives the same fault, with that
    id's one severity and under the run's own ``-W`` - said once, in place of the ``changed-owner``
    of that pair. An object with no producer on both sides is no change the comparison makes, which
    is what a component dumped on its own holds of every input."""

    @staticmethod
    def delivery(
        tree: Path, name: str, *, produced: bool, extra_input: bool = False
    ) -> DataDictionary:
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project("P", f"{name}-a.ddd.json", f"{name}-b.ddd.json"),
                f"{name}-a.ddd.json": component(
                    "A",
                    *([declare("output", "Speed", unit="rpm")] if produced else []),
                    declare("output", "Other", unit="rpm"),
                ),
                f"{name}-b.ddd.json": component(
                    "B",
                    declare("input", "Speed", unit="rpm"),
                    declare("input", "Other"),
                    *([declare("input", "Torque")] if extra_input else []),
                ),
            },
        )
        return resolve(tree, f"{name}.ddd.json")

    def test_the_candidate_of_a_failed_dump_cannot_replace_and_says_it_once(
        self, tree: Path
    ) -> None:
        old = self.delivery(tree, "old", produced=True)
        new = self.delivery(tree, "new", produced=False)
        bag = verdict(old, new)
        assert checks(bag) == ["missing-producer"]
        assert (
            "error[missing-producer]: 'Speed' is read by B and nothing in the candidate "
            "produces it any more; A produced it in the baseline"
        ) in messages(bag)
        assert bag.has_errors

    def test_the_run_can_relax_it_as_it_relaxes_the_check(self, tree: Path) -> None:
        old = self.delivery(tree, "old", produced=True)
        new = self.delivery(tree, "new", produced=False)
        bag = verdict(old, new, "missing-producer=ignore")
        assert checks(bag) == []
        assert not bag.has_errors

    def test_an_object_without_a_producer_on_both_sides_is_no_change(self, tree: Path) -> None:
        """Two dumps of a project that fails alike, or of a component read alone: nothing moved."""
        old = self.delivery(tree, "old", produced=False)
        new = self.delivery(tree, "new", produced=False)
        assert checks(verdict(old, new)) == []

    def test_an_input_that_arrived_without_a_producer_is_an_addition_and_no_more(
        self, tree: Path
    ) -> None:
        old = self.delivery(tree, "old", produced=False)
        new = self.delivery(tree, "new", produced=False, extra_input=True)
        assert checks(verdict(old, new)) == ["added-object"]

    def test_the_owner_that_changed_to_another_is_still_changed_owner(self, tree: Path) -> None:
        old = self.delivery(tree, "old", produced=True)
        new = self.delivery(tree, "new", produced=True)
        moved = new.by_name["Speed"].model_copy(update={"owner": "C"})
        bag = verdict(
            old,
            new.model_copy(
                update={"objects": tuple(moved if o.name == "Speed" else o for o in new.objects)}
            ),
        )
        assert checks(bag) == ["changed-owner"]

    def test_a_producer_gone_from_an_object_nobody_reads_is_still_changed_owner(
        self, tree: Path
    ) -> None:
        old = self.delivery(tree, "old", produced=True)
        new = self.delivery(tree, "new", produced=True)
        loose = new.by_name["Speed"].model_copy(update={"owner": None, "consumers": ()})
        bag = verdict(
            old,
            new.model_copy(
                update={"objects": tuple(loose if o.name == "Speed" else o for o in new.objects)}
            ),
        )
        assert checks(bag) == ["changed-owner"]

    def test_a_candidate_analysed_in_this_run_has_it_said_by_the_analysis_alone(
        self, tree: Path
    ) -> None:
        old = self.delivery(tree, "old", produced=True)
        new = self.delivery(tree, "new", produced=False)
        bag = DiagnosticBag()
        compare(old, new, bag, candidate_analysed=True)
        assert checks(bag) == []

    def test_a_structured_variable_is_one_too(self, tree: Path) -> None:
        def delivery(name: str, *, produced: bool) -> DataDictionary:
            write_tree(
                tree,
                {
                    f"{name}.ddd.json": project(
                        "P", f"{name}-t.ddd.json", f"{name}-a.ddd.json", f"{name}-b.ddd.json"
                    ),
                    f"{name}-t.ddd.json": {"types": [struct_type("Rec_t", value_member("v"))]},
                    f"{name}-a.ddd.json": component(
                        "A",
                        *(
                            [declare("output", "Rec", typename="Rec_t")]
                            if produced
                            else [declare("output", "Rec2", typename="Rec_t")]
                        ),
                    ),
                    f"{name}-b.ddd.json": component("B", declare("input", "Rec", typename="Rec_t")),
                },
            )
            return resolve(tree, f"{name}.ddd.json")

        bag = verdict(delivery("old", produced=True), delivery("new", produced=False))
        assert "'Rec' is read by B and nothing in the candidate produces it any more" in (
            messages(bag)
        )
        assert "changed-owner" not in checks(bag)
        analysed = DiagnosticBag()
        compare(
            delivery("old", produced=True),
            delivery("new", produced=False),
            analysed,
            candidate_analysed=True,
        )
        assert "missing-producer" not in checks(analysed)
