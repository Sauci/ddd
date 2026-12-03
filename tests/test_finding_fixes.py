"""The fixes a finding of ``ddd gui`` carries."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, ClassVar

import pytest

from conftest import (
    DOUBLE_BESIDE_SCALED,
    FLOAT_BESIDE_ENUM,
    STRING_TYPE_BESIDE_GRID,
    STRING_TYPE_BESIDE_SCALAR,
    TEXT,
    UNIT_BESIDE_TEXT,
    built_of,
    checks,
    component,
    declare,
    messages,
    scalar_type,
    types,
    without_ids,
)
from ddd.analysis import analyze
from ddd.cli import EXIT_OK, main
from ddd.diagnostics import DiagnosticBag
from ddd.editing import edit_text
from ddd.finding_fixes import CODE_NOT_TOUCHED, Fix, fixes_for
from ddd.loading import load_workspace
from ddd.lsp.edits import reconciliations, settle
from ddd.lsp.ranges import read

DEFINITION = "component.interface[0].definition"


def titles(offered: tuple[Fix, ...]) -> list[str]:
    """What each reconcile fix changes, after pinning that every one says the code is not."""
    for fix in offered:
        assert fix.title.endswith(CODE_NOT_TOUCHED)
    return [fix.title.removesuffix(CODE_NOT_TOUCHED) for fix in offered]


class TestTheCodeIsNotTouched:
    def test_a_reconcile_fix_says_the_readers_code_is_not_touched(self, tmp_path: Path) -> None:
        # The check goes green once the descriptions agree, and the readers keep the scale they
        # were written with: the title of the button the finding carries says so.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="Hz")),
            },
        )
        (fix,) = fixes_for("definition-mismatch", root / "b.ddd.json", DEFINITION, {}, built)
        assert fix.title == ("Use the unit declared in a (the code of the readers is not touched)")

    def test_the_editor_s_titles_end_in_the_same_words(self) -> None:
        # The language server's quick fixes for a mismatch are the same decisions, and their titles
        # say the same of the readers' code, from a constant of the editor's own.
        from ddd.lsp.edits import CODE_NOT_TOUCHED as THE_EDITOR_S

        assert THE_EDITOR_S == CODE_NOT_TOUCHED


class TestAnIdentity:
    def test_a_producing_declaration_without_one_is_offered_an_id(self, tmp_path: Path) -> None:
        built, root = built_of(
            tmp_path, **{"a.ddd.json": component("A", declare("output", "Speed", unit="rpm"))}
        )
        offered = fixes_for("missing-id", root / "a.ddd.json", DEFINITION, {}, built)
        assert [fix.title for fix in offered] == ["Give 'Speed' an id"]
        (edit,) = offered[0].changes
        (operation,) = edit.operations
        assert (operation.op, operation.pointer) == ("set", f"{DEFINITION}.id")
        assert len(json.loads(operation.raw or '""')) == 12

    def test_two_asks_propose_two_ids(self, tmp_path: Path) -> None:
        # `ddd.identity` generates a fresh id per call, which is why a caller applies the
        # answer it was given rather than asking again.
        built, root = built_of(
            tmp_path, **{"a.ddd.json": component("A", declare("output", "Speed", unit="rpm"))}
        )
        first = fixes_for("missing-id", root / "a.ddd.json", DEFINITION, {}, built)[0]
        second = fixes_for("missing-id", root / "a.ddd.json", DEFINITION, {}, built)[0]
        assert first.changes[0].operations[0].raw != second.changes[0].operations[0].raw

    def test_a_declaration_that_has_an_id_is_offered_nothing(self, tmp_path: Path) -> None:
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component(
                    "A", declare("output", "Speed", unit="rpm", id="abc123def456")
                )
            },
        )
        assert fixes_for("missing-id", root / "a.ddd.json", DEFINITION, {}, built) == ()

    def test_a_declaration_that_reads_the_variable_is_offered_nothing(self, tmp_path: Path) -> None:
        # An identity belongs to whoever produces the object; a reader states none.
        built, root = built_of(
            tmp_path, **{"a.ddd.json": component("A", declare("input", "Speed", unit="rpm"))}
        )
        assert fixes_for("missing-id", root / "a.ddd.json", DEFINITION, {}, built) == ()

    def test_an_id_stated_as_null_is_replaced_rather_than_added(self, tmp_path: Path) -> None:
        # What `ddd dump` writes for an unstamped object, and what `missing-id` reports too.
        built, root = built_of(
            tmp_path,
            **{"a.ddd.json": component("A", declare("output", "Speed", unit="rpm", id=None))},
        )
        (fix,) = fixes_for("missing-id", root / "a.ddd.json", DEFINITION, {}, built)
        assert fix.changes[0].operations[0].pointer == f"{DEFINITION}.id"

    @pytest.mark.parametrize(
        "description",
        [
            pytest.param(
                json.dumps(component("A", declare("output", "Speed", unit="rpm")), indent=2),
                id="indented-two-spaces",
            ),
            pytest.param(
                json.dumps(component("A", declare("output", "Speed", unit="rpm")), indent="\t"),
                id="indented-with-tabs",
            ),
            pytest.param(
                json.dumps(
                    component("A", declare("output", "Speed", unit="rpm")), indent=2
                ).replace("\n", "\r\n"),
                id="crlf",
            ),
            pytest.param(
                json.dumps(
                    component("A", declare("output", "Speed", unit="rpm", id=None)), indent=2
                ),
                id="stated-as-null",
            ),
            pytest.param(
                '{"component": {"name": "A", "interface": [{"scope": "output", "definition": '
                '{ "name": "Speed", "kind": "measurement", "datatype": "uint8", '
                '"conversion": {"kind": "identity"}, "volatile": false }}]}}',
                id="written-on-one-line",
            ),
            pytest.param(
                json.dumps(
                    {
                        "component": {
                            "name": "A",
                            "interface": [
                                {
                                    "scope": "output",
                                    "definition": {
                                        "kind": "measurement",
                                        "name": "Speed",
                                        "unit": "rpm",
                                        "datatype": "uint8",
                                        "conversion": {"kind": "identity"},
                                        "volatile": False,
                                    },
                                }
                            ],
                        }
                    },
                    indent=2,
                ),
                id="name-not-first",
            ),
        ],
    )
    def test_the_fix_writes_what_ddd_id_writes(self, tmp_path: Path, description: str) -> None:
        """Which declarations want an id is decided once, and so is where it goes: the page's fix
        and the command leave one description in one text, the id after the name it identifies
        whatever the file's layout - or, stated as ``null``, in place of it."""
        built, root = built_of(tmp_path / "page", **{"a.ddd.json": description})
        page = root / "a.ddd.json"
        (fix,) = fixes_for("missing-id", page, DEFINITION, {}, built)
        (edit,) = fix.changes
        by_the_fix = edit_text(page.read_bytes().decode("utf-8"), edit.operations)
        command = tmp_path / "command" / "a.ddd.json"
        command.parent.mkdir()
        command.write_bytes(description.encode("utf-8"))
        assert main(["id", "--assign", str(command)]) == EXIT_OK
        by_the_command = command.read_bytes().decode("utf-8")
        assert by_the_fix != description
        assert '"id": "' in by_the_fix
        assert without_ids(by_the_fix) == without_ids(by_the_command)

    def test_a_lone_declaration_has_nothing_to_reconcile(self, tmp_path: Path) -> None:
        # A variable one component declares has no mismatch and no fix: there is nobody to
        # disagree with.
        built, root = built_of(
            tmp_path, **{"a.ddd.json": component("A", declare("output", "Speed", unit="rpm"))}
        )
        # Pinned first, like every `== ()` case below it: empty because there is nothing to
        # reconcile at all, not because a settlement failed or an owner could not be found.
        document = read(root / "a.ddd.json", {})
        assert reconciliations(built, root / "a.ddd.json", document, DEFINITION, {}) == []
        assert fixes_for("definition-mismatch", root / "a.ddd.json", DEFINITION, {}, built) == ()

    def test_a_pointer_naming_no_declaration_carries_no_fix(self, tmp_path: Path) -> None:
        built, root = built_of(
            tmp_path, **{"a.ddd.json": component("A", declare("output", "Speed", unit="rpm"))}
        )
        assert fixes_for("missing-id", root / "a.ddd.json", "component.name", {}, built) == ()

    def test_a_declaration_whose_name_is_not_a_name_carries_no_fix(self, tmp_path: Path) -> None:
        # The file moved on since the analysis: the fix's own title would have nothing to say.
        built, root = built_of(
            tmp_path, **{"a.ddd.json": component("A", declare("output", "Speed", unit="rpm"))}
        )
        path = root / "a.ddd.json"
        path.write_text(
            path.read_text(encoding="utf-8").replace('"name": "Speed"', '"name": 3', 1),
            encoding="utf-8",
            newline="",
        )
        assert fixes_for("missing-id", path, DEFINITION, {}, built) == ()


class TestAMismatch:
    def test_a_consumer_is_offered_the_producer_s_value(self, tmp_path: Path) -> None:
        # One consumer: the count pinned at this end of the pair with
        # `test_a_consumer_s_fix_reaches_every_other_declaration_too` below - `(edit,) =
        # ...changes` would itself raise if this ever widened to more than one file.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="Hz")),
            },
        )
        offered = fixes_for("definition-mismatch", root / "b.ddd.json", DEFINITION, {}, built)
        assert titles(offered) == ["Use the unit declared in a"]
        (edit,) = offered[0].changes
        assert edit.path == root / "b.ddd.json"
        assert [(o.op, o.pointer, o.raw) for o in edit.operations] == [
            ("set", f"{DEFINITION}.unit", '"rpm"')
        ]

    def test_a_consumer_s_fix_reaches_every_other_declaration_too(self, tmp_path: Path) -> None:
        # The reach is the whole variable, not the declaration the finding happened to be filed
        # on. `b` and `c` both disagree with the producer `a`; pressing the button on `b`'s own
        # finding must also clear `c`'s, or the page would leave a sibling finding behind the
        # spec says one press should settle. `_from_producer` (the editor's own, untouched)
        # changes only the declaration under the cursor - right for a cursor, wrong for a
        # finding - so `reconciliations` widens the kept `taken` action across the variable
        # before handing it back.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="Hz")),
                "c.ddd.json": component("C", declare("input", "Speed", unit="kPa")),
            },
        )
        offered = fixes_for("definition-mismatch", root / "b.ddd.json", DEFINITION, {}, built)
        assert titles(offered) == ["Use the unit declared in a"]
        # An exact set, not a superset check: this is what pins the producer *out*.
        assert {edit.path.name for edit in offered[0].changes} == {"b.ddd.json", "c.ddd.json"}

    def test_a_consumer_is_offered_the_producer_s_silence_across_both_consumers(
        self, tmp_path: Path
    ) -> None:
        # Silence is the producer's value too, and this is the shape that reaches for it: `a`
        # writes `Speed` and states no unit, `b` and `c` read it and both state one. The
        # producer's own row offers to take the unit out of the two of them; each consumer's row
        # has to offer the same thing, or the reader sees an unexplained blank where the identical
        # finding on the other file has a button. It vanished because `_remove_here` asked
        # "does any other declaration state this key" - `c` does, from `b`'s row - which is the
        # right question for the editor's reach of one declaration and the wrong one here, where
        # the press reaches `c` as well.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="Hz")),
                "c.ddd.json": component("C", declare("input", "Speed", unit="Hz")),
            },
        )
        for name in ("b.ddd.json", "c.ddd.json"):
            offered = fixes_for("definition-mismatch", root / name, DEFINITION, {}, built)
            assert titles(offered) == ["Remove this unit, which a does not declare"]
            assert {edit.path.name for edit in offered[0].changes} == {"b.ddd.json", "c.ddd.json"}
        # The same reach as the producer's own row, which is what makes the two rows one fix.
        producer = fixes_for("definition-mismatch", root / "a.ddd.json", DEFINITION, {}, built)
        assert titles(producer) == ["Remove the unit from 2 other declarations of 'Speed'"]

    def test_a_key_the_producer_states_is_never_taken_out_of_the_variable(
        self, tmp_path: Path
    ) -> None:
        # The other side of the widened reach, and the reason it is not simply unguarded: `b`
        # agrees with the producer about the unit and disagrees about the datatype, so the unit
        # is a key `reconciliations` still walks and `_from_producer` still declines - `b` already
        # means "rpm". Offering to remove it would take an agreed value out of the producer's own
        # file to settle a disagreement about something else, under a title saying `a` does not
        # declare it.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component(
                    "A", declare("output", "Speed", unit="rpm", datatype="uint16")
                ),
                "b.ddd.json": component(
                    "B", declare("input", "Speed", unit="rpm", datatype="uint8")
                ),
            },
        )
        offered = fixes_for("definition-mismatch", root / "b.ddd.json", DEFINITION, {}, built)
        assert titles(offered) == ["Use the datatype declared in a"]

    def test_a_datatype_beside_an_explicit_null_typename_is_offered_and_loads(
        self, tmp_path: Path
    ) -> None:
        # `b` states a real `datatype` and an explicit `"typename": null` beside it - a plain
        # declaration, since pydantic reads the explicit null the same as leaving the key out
        # (`check_storage_named_once` never sees the two as stated together). Read by the json
        # text rather than by value, the null still has text, so a declaration naming no type
        # was read as naming one, and the only fix that settles this shape was withheld with a
        # refusal claiming the file "would not load" - false for exactly this shape. Applying
        # the button is asserted too, not just its presence: a fix a regression withholds is one
        # thing, one that would have broken the file if it had not been withheld is another, and
        # this one only stayed missing because it would not have.
        b = declare("input", "Speed", datatype="uint8")
        b["definition"]["typename"] = None
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", datatype="uint16")),
                "b.ddd.json": component("B", b),
            },
        )
        offered = fixes_for("definition-mismatch", root / "b.ddd.json", DEFINITION, {}, built)
        # The null `typename` is a key of its own besides, stated where `a` states none at all -
        # its own, unrelated fix, offered alongside the one this test is about.
        assert titles(offered) == [
            "Use the datatype declared in a",
            "Remove this typename, which a does not declare",
        ]
        (edit,) = offered[0].changes
        assert edit.path == root / "b.ddd.json"
        text = edit.path.read_text(encoding="utf-8")
        edit.path.write_text(edit_text(text, edit.operations), encoding="utf-8", newline="")

        bag = DiagnosticBag()
        workspace = load_workspace(root / "p.ddd.json", bag)
        assert workspace is not None, messages(bag)
        analyze(workspace, bag)
        assert "definition-mismatch" not in checks(bag), messages(bag)

    def test_the_producer_is_offered_its_own_value_outward(self, tmp_path: Path) -> None:
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="Hz")),
                "c.ddd.json": component("C", declare("input", "Speed", unit="Hz")),
            },
        )
        offered = fixes_for("definition-mismatch", root / "a.ddd.json", DEFINITION, {}, built)
        assert titles(offered) == ["Apply this unit to 2 other declarations of 'Speed'"]
        assert {edit.path.name for edit in offered[0].changes} == {"b.ddd.json", "c.ddd.json"}

    def test_two_keys_disagreeing_are_two_fixes(self, tmp_path: Path) -> None:
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component(
                    "A", declare("output", "Speed", unit="rpm", datatype="uint16")
                ),
                "b.ddd.json": component(
                    "B", declare("input", "Speed", unit="Hz", datatype="uint8")
                ),
            },
        )
        offered = fixes_for("definition-mismatch", root / "b.ddd.json", DEFINITION, {}, built)
        assert titles(offered) == [
            "Use the datatype declared in a",
            "Use the unit declared in a",
        ]

    def test_a_variable_with_two_producers_is_offered_nothing(self, tmp_path: Path) -> None:
        # The case `examples/inconsistent` is: `SharedValue` written by two components. `a` and
        # `b` agree the way silence agrees - neither states `unit` at all - so `c`, the one
        # declaration that does state it, is where the mismatch shows and where `_from_producer`
        # refuses: there is no producer whose value is *the* producer's. Unowned, `c` is still
        # offered *both* other directions: `_remove_here` (nobody else states it, so match their
        # silence) and `_propagate` (spread `c`'s own value to both of them) - each as dangerous
        # as the other, since neither producer is *the* one to defer to. Note what this is not:
        # a fixture where `a`/`b` explicitly state the *same* value as each other would leave
        # `_from_producer`'s own producer-count check as the only thing blocking `taken` here,
        # which holds with or without `owned`'s own guard and would not prove this guard does
        # anything - checked by deleting the guard and re-running this exact fixture before
        # writing the assertion below, not by reasoning about it.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed")),
                "b.ddd.json": component("B", declare("output", "Speed")),
                "c.ddd.json": component("C", declare("input", "Speed", unit="rpm")),
            },
        )
        # Asserted first, so this cannot pass because the fixture quietly has nothing to offer
        # at all: unowned, `reconciliations` really does offer the dangerous directions here -
        # the editor still shows them, letting a reader who understands it decide for themselves.
        document = read(root / "c.ddd.json", {})
        unowned = reconciliations(built, root / "c.ddd.json", document, DEFINITION, {})
        assert [decision.title for decision in unowned] == [
            "Remove this unit, which no other declaration of 'Speed' has",
            "Apply this unit to 2 other declarations of 'Speed'",
        ]
        assert fixes_for("definition-mismatch", root / "c.ddd.json", DEFINITION, {}, built) == ()

    def test_a_producer_with_only_the_taking_direction_offers_nothing(self, tmp_path: Path) -> None:
        # The mirror image of the case above, on the giving side instead of the taking side.
        # `w` is the sole producer, so the no-single-producer guard does not apply here - this
        # isolates the other guard, the one inside the per-key loop. `r` reads `V` as text, which
        # has no unit, so `w`'s own unit cannot be sent to `r` at all (`given` is blocked: the
        # file would not load) - but nobody else states a unit, so `w` *could* adopt that silence
        # (`taken` exists, via `_remove_here`). A producer's finding owns the giving direction,
        # not the taking one; asked unowned, `w` is still offered that button - asked the way the
        # page asks, nothing is, rather than quietly falling through to the direction it does
        # not own.
        built, root = built_of(tmp_path, **UNIT_BESIDE_TEXT)
        unit = f"{DEFINITION}.unit"
        document = read(root / "w.ddd.json", {})
        unowned = reconciliations(built, root / "w.ddd.json", document, unit, {})
        assert [decision.title for decision in unowned] == [
            "Remove this unit, which no other declaration of 'V' has"
        ]
        assert fixes_for("definition-mismatch", root / "w.ddd.json", unit, {}, built) == ()

    def test_a_producer_keeps_a_key_its_reader_s_type_states(self, tmp_path: Path) -> None:
        # The fixture the test above was built on, until a reader's type counted as stating the
        # unit: `b` reads `Speed` naming `Speed_t`, which states kPa, so `a` stating none would
        # not be a silence `b` shares. Taking `a`'s unit out leaves the two disagreeing still, kPa
        # against none, and it is offered to nobody - not to the editor, asked unowned, any more
        # than to the page, which owns no taking direction at `a`.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", typename="Speed_t")),
                "t.ddd.json": types(scalar_type("Speed_t", unit="kPa")),
            },
        )
        unit = f"{DEFINITION}.unit"
        document = read(root / "a.ddd.json", {})
        assert reconciliations(built, root / "a.ddd.json", document, unit, {}) == []
        assert fixes_for("definition-mismatch", root / "a.ddd.json", unit, {}, built) == ()

    def test_two_producers_disagreeing_with_each_other_are_offered_nothing(
        self, tmp_path: Path
    ) -> None:
        # No consumer at all, just the dispute the ownership rule has no standing to settle:
        # `a` and `b` both produce `Speed` and state different units. Queried at either, `given`
        # succeeds (each can push its own value onto the other) and, with exactly one *other*
        # producer to source from, so does `taken` - unowned, both directions are offered, each
        # a button that overwrites the other file. `owned=True` now refuses before the per-key
        # loop even starts, because `built.producers.get("Speed")` has two entries, not one.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("output", "Speed", unit="Hz")),
            },
        )
        document = read(root / "b.ddd.json", {})
        unowned = reconciliations(built, root / "b.ddd.json", document, DEFINITION, {})
        assert [decision.title for decision in unowned] == [
            "Apply this unit to 1 other declaration of 'Speed'",
            "Use the unit declared in a",
        ]
        assert fixes_for("definition-mismatch", root / "b.ddd.json", DEFINITION, {}, built) == ()

    def test_no_producer_at_all_is_offered_nothing(self, tmp_path: Path) -> None:
        # The other half of "no single producer": nobody, not several. `missing-producer` is
        # `examples/inconsistent`'s own name for a variable with no producer at all, filed on
        # `MissingValue` there, and it does not stop `definition-mismatch` from also being filed
        # between readers who disagree. `b` states nothing, so `a` (the one that does state it)
        # is where `_remove_here` fires - "nobody else has it" is true whether that is because
        # nobody produces the variable or because everyone who could differs some other way, and
        # this fixture is built to isolate the first. A fixture where `b` states a *conflicting*
        # value instead of nothing would leave `_remove_here` blocked on its own terms (somebody
        # else *does* state the key) and `_adopt` blocked on its own (`a` already states one) -
        # neither reaching this guard at all, which is exactly the shape the reviewer's re-review
        # found this test's comment claiming a pin it did not make. Checked by deleting the guard
        # and re-running both shapes, not by reasoning about which one would go red.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("input", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed")),
            },
        )
        assert built.producers.get("Speed") is None
        document = read(root / "a.ddd.json", {})
        unowned = reconciliations(built, root / "a.ddd.json", document, DEFINITION, {})
        assert [decision.title for decision in unowned] == [
            "Remove this unit, which no other declaration of 'Speed' has",
            "Apply this unit to 1 other declaration of 'Speed'",
        ]
        assert fixes_for("definition-mismatch", root / "a.ddd.json", DEFINITION, {}, built) == ()

    def test_adopting_the_readers_consensus_is_not_offered_under_ownership(
        self, tmp_path: Path
    ) -> None:
        # `a` is the sole producer and states no `unit`; `b` disagrees with `c` about `datatype`,
        # which is what files the mismatch here - on `datatype`, not `unit` - but a finding's
        # pointer names the whole definition, so `reconciliations` walks every reconcilable key
        # of `b`, not only the one the finding is about. For `unit`, `_from_producer` refuses (the
        # producer states nothing to take), and unowned the editor would still offer `_adopt`:
        # `b` and `c` (the other declarations) do not actually agree with each other here - only
        # `c` states a unit at all - but `_adopt` only requires the ones that *do* state something
        # to agree, and one is trivially one. Widening that adopted value would write `unit` into
        # `a`, the producer, which never asked for one: a reader taking what *readers* agree on
        # over a silent owner, exactly what the ownership rule exists to refuse. Unowned still
        # offers it, because the editor is not making this specific finding's request - a human
        # reading the lightbulb decides; the page, asked for this one finding, must not.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed", datatype="uint16")),
                "c.ddd.json": component("C", declare("input", "Speed", unit="rpm")),
            },
        )
        document = read(root / "b.ddd.json", {})
        unowned = reconciliations(built, root / "b.ddd.json", document, DEFINITION, {})
        assert "Take the unit the other declarations of 'Speed' state" in [
            decision.title for decision in unowned
        ]
        offered = fixes_for("definition-mismatch", root / "b.ddd.json", DEFINITION, {}, built)
        assert titles(offered) == ["Use the datatype declared in a"]
        assert "a.ddd.json" not in {edit.path.name for fix in offered for edit in fix.changes}

    def test_a_reader_is_offered_the_unit_its_writer_s_type_states(self, tmp_path: Path) -> None:
        # One component has adopted the project's scalar type and the other has not, which is
        # the shape in which what a declaration states and what it resolves to part company: `a`
        # is silent in its file about the datatype, the conversion and the unit, and means all
        # three through `Speed_t`, the unit being the one `b` disagrees about. Read as silence,
        # every button across the two mirrored rows either wrote a file the loader then refused -
        # a `typename` beside a `datatype`, either storage key taken away, the conversion a
        # datatype comes with taken away - or took `b`'s unit out and left the mismatch standing,
        # and `settled_at`, reading both rules, withheld them all. Read through the type, the
        # producer's unit is there to take: `b` takes rpm and the two agree. `a`'s own row sends
        # its type's rpm out, the same edit from the producer's side, where it offered nothing
        # while its file was read alone; taking `b`'s out would leave `a`'s type stating rpm
        # against none, and is offered to nobody.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", typename="Speed_t")),
                "b.ddd.json": component(
                    "B", declare("input", "Speed", datatype="uint16", unit="Hz")
                ),
                "t.ddd.json": types(scalar_type("Speed_t", datatype="uint16", unit="rpm")),
            },
        )
        sent_out = fixes_for("definition-mismatch", root / "a.ddd.json", DEFINITION, {}, built)
        assert titles(sent_out) == ["Apply this unit to 1 other declaration of 'Speed'"]
        offered = fixes_for("definition-mismatch", root / "b.ddd.json", DEFINITION, {}, built)
        assert titles(offered) == ["Use the unit declared in a"]
        assert offered[0].changes == sent_out[0].changes
        (edit,) = offered[0].changes
        assert [(o.op, o.pointer, o.raw) for o in edit.operations] == [
            ("set", f"{DEFINITION}.unit", '"rpm"')
        ]
        text = edit.path.read_text(encoding="utf-8")
        edit.path.write_text(edit_text(text, edit.operations), encoding="utf-8", newline="")

        bag = DiagnosticBag()
        workspace = load_workspace(root / "p.ddd.json", bag)
        assert workspace is not None, messages(bag)
        analyze(workspace, bag)
        assert "definition-mismatch" not in checks(bag), messages(bag)

    @pytest.mark.parametrize("source", ["a.ddd.json", "b.ddd.json"])
    def test_nothing_is_removed_beside_a_type_moved_on_disk_since_the_analysis(
        self, tmp_path: Path, source: str
    ) -> None:
        # The page asks the index of the revision it analysed, and reads the files as they stand:
        # the types file now holds another type where the index found `Speed_t`. What `Speed_t`
        # states is not known there, which is neither rpm nor silence. Read as silence, `b`'s row
        # was offered to take its unit out "which a does not declare", and `a`'s to take it out of
        # `b`; either leaves `Speed_t` stating rpm against none.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", typename="Speed_t")),
                "b.ddd.json": component("B", declare("input", "Speed", "uint8", unit="kPa")),
                "t.ddd.json": types(scalar_type("Speed_t", "uint8", unit="rpm")),
            },
        )
        moved = types(
            scalar_type("Other_t", "uint8", unit="kPa"), scalar_type("Speed_t", "uint8", unit="rpm")
        )
        (root / "t.ddd.json").write_text(json.dumps(moved, indent=2), encoding="utf-8", newline="")
        assert fixes_for("definition-mismatch", root / source, DEFINITION, {}, built) == ()

    def test_a_declaration_that_cannot_take_the_value_stops_the_fix_being_offered(
        self, tmp_path: Path
    ) -> None:
        # The natural way to block a key is a declared type that fixes it - which the test above
        # now does, since `settled_at` learnt that a type fixes the storage as well as what it
        # means. What this test isolates instead is the guarantee `_reconciled` itself owns: a
        # settlement that cannot reach every declaration is dropped rather than offered - shown
        # here the way a file can genuinely go out of reach, by drifting after the index was
        # built, the same as a concurrent edit would leave it.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="Hz")),
                "c.ddd.json": component("C", declare("input", "Speed", unit="Hz")),
            },
        )
        path_c = root / "c.ddd.json"
        path_c.write_text(
            path_c.read_text(encoding="utf-8").replace('"Speed"', '"Other"', 1),
            encoding="utf-8",
            newline="",
        )
        # Asserted first, so this cannot pass by the fixture quietly having no mismatch at all:
        # `c` really is the declaration that cannot move, and `b` really is the one that would.
        settlement = settle(built, "Speed", "unit", '"rpm"', {})
        assert [change.site.path.name for change in settlement.changes] == ["b.ddd.json"]
        assert [(u.site.path.name, u.reason) for u in settlement.unsettled] == [
            ("c.ddd.json", "unreachable")
        ]
        # Queried at `a`, the sole producer: with nobody else producing, the only candidate for
        # `unit` is sending its own value out to both other declarations - and that is exactly
        # the settlement just shown above cannot reach `c`.
        assert fixes_for("definition-mismatch", root / "a.ddd.json", DEFINITION, {}, built) == ()

    def test_a_fix_that_would_change_nothing_at_all_is_not_offered(self, tmp_path: Path) -> None:
        # The window this function reads files for, taken to its end: the index recorded `b` as a
        # declaration of `Speed`, and the file now declares `Other` at that pointer - the variable
        # `d` produces and `e` reads, both already stating "bar". `_from_producer` reads the file
        # as it stands, decides `b` should take "bar", and the widening recomputes that over the
        # declarations of `Other` the index knows - `d` and `e`, neither of which changes, and not
        # `b`, which was not one of them when the index was built. The result is a settlement with
        # nothing in it: `Api._fix` answered 200 with an empty change list, and the panel drew the
        # button, printed "Nothing to change" under it and offered no apply control.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="Hz")),
                "d.ddd.json": component("D", declare("output", "Other", unit="bar")),
                "e.ddd.json": component("E", declare("input", "Other", unit="bar")),
            },
        )
        path = root / "b.ddd.json"
        path.write_text(
            path.read_text(encoding="utf-8")
            .replace('"name": "Speed"', '"name": "Other"', 1)
            .replace('"unit": "Hz"', '"unit": "kPa"', 1),
            encoding="utf-8",
            newline="",
        )
        # Asserted first, so this cannot pass by the decision simply not being made: it is made,
        # titled, and comes back with neither a change nor a reason it could not be made.
        document = read(path, {})
        (decision,) = reconciliations(built, path, document, DEFINITION, {}, owned=True)
        assert decision.title == "Use the unit declared in d"
        assert (decision.settlement.changes, decision.settlement.unsettled) == ((), ())
        assert fixes_for("definition-mismatch", path, DEFINITION, {}, built) == ()

    def test_a_check_with_no_fix_at_all_carries_nothing(self, tmp_path: Path) -> None:
        # Neither of the two checks this module knows: not `missing-id`'s pointer-and-cache
        # walk, not `definition-mismatch`'s reconciliations - the plain fallthrough every other
        # check answers with.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="Hz")),
            },
        )
        assert fixes_for("unknown-unit", root / "a.ddd.json", DEFINITION, {}, built) == ()


class TestLimitsPastWhatADoubleHolds:
    """3:M9. Two ranges whose maxima differ past 2^53 are two to ``ddd check``, which files the
    ``definition-mismatch``, and were one to the rule every fix is built by, which read each bound
    as the double nearest it: the finding carried no fix, in the page or in the editor."""

    FILES: ClassVar[dict[str, Any]] = {
        "a.ddd.json": component(
            "A", declare("output", "Speed", "uint64", limits={"min": 0, "max": 2**53 + 1})
        ),
        "b.ddd.json": component(
            "B", declare("input", "Speed", "uint64", limits={"min": 0, "max": 2**53})
        ),
    }

    def test_the_reader_s_finding_takes_the_producer_s_range_and_the_check_goes_green(
        self, tmp_path: Path
    ) -> None:
        built, root = built_of(tmp_path, **self.FILES)
        assert "definition-mismatch" in analysed(root)
        reader = root / "b.ddd.json"
        offered = fixes_for("definition-mismatch", reader, DEFINITION, {}, built)
        assert titles(offered) == ["Use the limits declared in a"]
        (edit,) = offered[0].changes
        assert edit.path == reader
        assert [(o.op, o.pointer) for o in edit.operations] == [("set", f"{DEFINITION}.limits")]
        assert json.loads(edit.operations[0].raw or "") == {"min": 0, "max": 2**53 + 1}
        reader.write_text(
            edit_text(reader.read_text(encoding="utf-8"), edit.operations),
            encoding="utf-8",
            newline="",
        )
        assert "definition-mismatch" not in analysed(root)

    def test_the_editor_offers_both_ways(self, tmp_path: Path) -> None:
        built, root = built_of(tmp_path, **self.FILES)
        reader = root / "b.ddd.json"
        decisions = reconciliations(built, reader, read(reader, {}), f"{DEFINITION}.limits", {})
        assert [decision.title for decision in decisions] == [
            "Use the limits declared in a",
            "Apply this limits to 1 other declaration of 'Speed'",
        ]


def analysed(root: Path) -> list[str]:
    """The checks ``ddd check`` files of the project under ``root``."""
    bag = DiagnosticBag()
    workspace = load_workspace(root / "p.ddd.json", bag)
    assert workspace is not None
    analyze(workspace, bag)
    return checks(bag)


class TestAMismatchThatWouldNotLoad:
    """A button whose result would leave a file unable to load is not offered at all.

    The page offers what the editor's quick fixes decide (``reconciliations``), so the two share
    the rule: asking the models what a definition would be once the key is written. Where the
    reader may still choose the value - the variable's own panel - it is planned with a sentence
    saying so instead (``tests/test_gui_api.py``).
    """

    def titles(self, tmp_path: Path, source: str, **files: Any) -> list[str]:
        built, root = built_of(tmp_path, **files)
        offered = fixes_for("definition-mismatch", root / source, DEFINITION, {}, built)
        return titles(offered)

    def test_a_datatype_is_not_taken_from_a_float_writer_beside_an_enumeration(
        self, tmp_path: Path
    ) -> None:
        # The first button of the reader, until the loader refused the file it wrote: 'enum
        # conversion 'Mode_t' requires an integer datatype, got 'float32''. What is left is the
        # other key, which settles the same disagreement by the writer's conversion.
        assert self.titles(tmp_path, "r.ddd.json", **FLOAT_BESIDE_ENUM) == [
            "Use the conversion declared in w"
        ]

    def test_a_float_is_not_sent_to_the_reader_of_an_enumeration(self, tmp_path: Path) -> None:
        assert self.titles(tmp_path, "w.ddd.json", **FLOAT_BESIDE_ENUM) == [
            "Apply this conversion to 1 other declaration of 'V'"
        ]

    def test_a_unit_is_not_taken_by_a_string(self, tmp_path: Path) -> None:
        assert self.titles(tmp_path, "r.ddd.json", **UNIT_BESIDE_TEXT) == [
            "Use the conversion declared in w"
        ]

    def test_a_unit_is_not_sent_to_a_string(self, tmp_path: Path) -> None:
        assert self.titles(tmp_path, "w.ddd.json", **UNIT_BESIDE_TEXT) == [
            "Apply this conversion to 1 other declaration of 'V'"
        ]

    def test_a_dimension_is_not_taken_out_of_a_string(self, tmp_path: Path) -> None:
        files = {
            "w.ddd.json": component("W", declare("output", "V", "uint8")),
            "r.ddd.json": component(
                "R", declare("input", "V", "uint8", conversion=TEXT, dimensions=[8])
            ),
        }
        # The reader is the only declaration stating a dimension, and "Remove this dimensions,
        # which w does not declare" would leave a string of none; the writer's silence about the
        # conversion is settled the other way.
        assert self.titles(tmp_path, "r.ddd.json", **files) == ["Use the conversion declared in w"]

    def test_a_fix_that_would_leave_one_of_its_declarations_unloadable_is_dropped_whole(
        self, tmp_path: Path
    ) -> None:
        # One press settles every declaration of the variable or none: a datatype the string
        # reader cannot take is a settlement that reaches the other reader alone, which the page
        # refuses as it refuses any partial one, so no button is drawn for it - where the editor
        # offers what it can (`tests/test_lsp.py`). The conversion still settles both, by the
        # identity the writer states.
        files = {
            "w.ddd.json": component("W", declare("output", "V", "uint16")),
            "r1.ddd.json": component(
                "R1", declare("input", "V", "uint8", conversion=TEXT, dimensions=[8])
            ),
            "r2.ddd.json": component("R2", declare("input", "V", "uint32")),
        }
        assert self.titles(tmp_path, "w.ddd.json", **files) == [
            "Apply this conversion to 1 other declaration of 'V'"
        ]

    def test_a_fix_widened_across_the_variable_is_dropped_when_another_reader_would_not_load(
        self, tmp_path: Path
    ) -> None:
        # A consumer's one press reaches every declaration of the variable, not the one the
        # finding is filed on (`_across`): the writer's datatype is what the second reader holds
        # on its own, and the first reader reads text, which only a byte can hold. The press
        # would stop that file loading, so it is not offered.
        files = {
            "w.ddd.json": component("W", declare("output", "V", "uint16")),
            "r1.ddd.json": component(
                "R1", declare("input", "V", "uint8", conversion=TEXT, dimensions=[8])
            ),
            "r2.ddd.json": component("R2", declare("input", "V", "uint32")),
        }
        assert self.titles(tmp_path / "second", "r2.ddd.json", **files) == []

    def test_a_datatype_is_not_taken_from_a_double_by_a_scaled_reader(self, tmp_path: Path) -> None:
        # The first button of the reader, until the analysis refused what it wrote: the writer's
        # float64 under a factor of two has limits past the largest float, 'the limits derived
        # from 'float64' and this conversion are not finite; state finite limits beside it' - a
        # ``schema`` the models do not say, because it is the analysis that derives the limits.
        # What is left settles the same disagreement by the writer's conversion.
        assert self.titles(tmp_path, "r.ddd.json", **DOUBLE_BESIDE_SCALED) == [
            "Use the conversion declared in w"
        ]

    def test_a_double_is_not_sent_to_a_scaled_reader(self, tmp_path: Path) -> None:
        assert self.titles(tmp_path, "w.ddd.json", **DOUBLE_BESIDE_SCALED) == [
            "Apply this conversion to 1 other declaration of 'V'"
        ]

    def test_what_is_offered_for_that_pair_leaves_the_project_analysable(
        self, tmp_path: Path
    ) -> None:
        # What is offered is applied, and the project is analysed again: either button above,
        # taken, would file the ``schema`` the models did not say, and what stays files none.
        built, root = built_of(tmp_path, **DOUBLE_BESIDE_SCALED)
        offered = fixes_for("definition-mismatch", root / "r.ddd.json", DEFINITION, {}, built)
        for fix in offered:
            for edit in fix.changes:
                text = edit.path.read_text(encoding="utf-8")
                edit.path.write_text(edit_text(text, edit.operations), encoding="utf-8", newline="")
        bag = DiagnosticBag()
        workspace = load_workspace(root / "p.ddd.json", bag)
        assert workspace is not None, messages(bag)
        analyze(workspace, bag)
        assert "schema" not in checks(bag), messages(bag)

    def test_a_dimension_is_not_taken_out_of_a_declaration_naming_a_string_type(
        self, tmp_path: Path
    ) -> None:
        # The reader's one fix, "Remove this dimensions, which w does not declare", leaves a
        # string of none; the writer's, "Remove the dimensions from 1 other declaration", the
        # same. The type is the project's, so the models take both and the analysis refuses the
        # file once it is written (`schema`): there is no button left to press.
        assert self.titles(tmp_path / "reader", "r.ddd.json", **STRING_TYPE_BESIDE_SCALAR) == []
        assert self.titles(tmp_path / "writer", "w.ddd.json", **STRING_TYPE_BESIDE_SCALAR) == []

    def test_the_dimensions_of_a_grid_are_not_taken_by_a_declaration_naming_a_string_type(
        self, tmp_path: Path
    ) -> None:
        assert self.titles(tmp_path / "reader", "r.ddd.json", **STRING_TYPE_BESIDE_GRID) == []
        assert self.titles(tmp_path / "writer", "w.ddd.json", **STRING_TYPE_BESIDE_GRID) == []

    def test_a_key_written_twice_since_the_index_was_built_leaves_the_fix_out(
        self, tmp_path: Path
    ) -> None:
        # The files are read as they stand now, as python reads json, which takes a key typed
        # twice and keeps the last; the loader refuses the text that would be spread as
        # ``json-syntax``, and the fix that spreads it is dropped rather than raised.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component(
                    "A", declare("output", "Speed", "float32", limits={"min": 0, "max": 100})
                ),
                "b.ddd.json": component(
                    "B", declare("input", "Speed", "float32", limits={"min": 0, "max": 50})
                ),
            },
        )
        producer = root / "a.ddd.json"
        typed = producer.read_text(encoding="utf-8").replace('"max": 100', '"max": 100, "max": 200')
        producer.write_text(typed, encoding="utf-8", newline="")
        assert fixes_for("definition-mismatch", root / "b.ddd.json", DEFINITION, {}, built) == ()

    def test_what_is_wrong_only_in_context_is_still_offered_and_is_reported(
        self, tmp_path: Path
    ) -> None:
        # The models say what a definition holds on its own; what the project makes of it is the
        # analysis's. The writer's limits are out of range for a reader storing a byte, which the
        # file does not say: it loads, the fix settles the disagreement it was offered for, and
        # `limits-out-of-range` is a finding of the next analysis, as it is for an edit by hand.
        built, root = built_of(
            tmp_path,
            **{
                "a.ddd.json": component(
                    "A", declare("output", "Speed", "uint16", limits={"min": 0, "max": 300})
                ),
                "b.ddd.json": component(
                    "B", declare("input", "Speed", "uint8", limits={"min": 0, "max": 100})
                ),
            },
        )
        offered = fixes_for("definition-mismatch", root / "b.ddd.json", DEFINITION, {}, built)
        (fix,) = [fix for fix in offered if fix.title.startswith("Use the limits declared in a")]
        for edit in fix.changes:
            text = edit.path.read_text(encoding="utf-8")
            edit.path.write_text(edit_text(text, edit.operations), encoding="utf-8", newline="")

        bag = DiagnosticBag()
        workspace = load_workspace(root / "p.ddd.json", bag)
        assert workspace is not None, messages(bag)
        analyze(workspace, bag)
        assert "schema" not in checks(bag), messages(bag)
        assert "limits-out-of-range" in checks(bag), messages(bag)
