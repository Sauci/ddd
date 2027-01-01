"""Tests for reading the file tree."""

from __future__ import annotations

import ast
import codecs
import copy
import itertools
import json
import math
import sys
import time
from dataclasses import replace
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Annotated, Any, ClassVar, Final, NamedTuple

import pytest
from pydantic import AfterValidator, BaseModel, TypeAdapter, ValidationError
from pydantic_core import SchemaValidator, core_schema

from conftest import (
    BLOCK_TOO_DEEP,
    DESCRIPTION_NAMES,
    EXAMPLES,
    LONE,
    LONE_SAID,
    LONG_WHOLE,
    MARK,
    MARK_SAID,
    TOO_MANY_DIGITS,
    checks,
    component,
    declare,
    messages,
    project,
    run_analysis,
    scalar_type,
    struct_type,
    types,
    value_member,
    write_tree,
)
from ddd import loading as loading_module
from ddd.analysis import analyze
from ddd.cli import EXIT_FINDINGS, EXIT_OK, main
from ddd.deliveries import load_dictionary
from ddd.diagnostics import Diagnostic, DiagnosticBag, Location, Severity, SeverityPolicy
from ddd.identity import NOWHERE_TO_POINT
from ddd.loading import (
    FILE_KINDS,
    NESTED_TOO_DEEPLY,
    FileRead,
    IncludePattern,
    Workspace,
    _Loader,
    _pattern_anchor,
    _read_float,
    description_stem,
    expand_include,
    file_kind,
    fingerprint,
    included_files,
    load_workspace,
    named_as_a_description,
    parse_json_text,
    read_include,
    report_validation_error,
    top_level_kind,
)
from ddd.lsp.diagnostics import _mirrors
from ddd.models import (
    AnyDataObject,
    AnyType,
    ComponentFile,
    ConstantsFile,
    Conversion,
    ProjectFile,
    RastersFile,
    SectionsFile,
    TypesFile,
    UnitsFile,
    definition_problem,
    discriminator_tags,
)
from ddd.models.refusals import _BARE_TYPE_TAGS, RefusedAtError, refusals
from ddd.paths import resolve_path
from ddd.pointers import parent_pointer, segments
from test_plugins import naming_the_marker, ran, write_plugin


def test_project_with_components(tree: Path) -> None:
    dictionary, bag = run_analysis(
        tree,
        {
            "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
            "a.ddd.json": component("A", declare("output", "X")),
            "b.ddd.json": component("B", declare("input", "X")),
        },
    )
    assert dictionary is not None
    assert [loaded.name for loaded in dictionary.components] == ["A", "B"]
    assert dictionary.name == "P"
    assert checks(bag) == []


def test_nested_sub_project(tree: Path) -> None:
    write_tree(
        tree,
        {
            "project.ddd.json": project("Top", "a.ddd.json", "sub/sub.ddd.json"),
            "a.ddd.json": component("A", declare("output", "X")),
            "sub/sub.ddd.json": project("Sub", "b.ddd.json"),
            "sub/b.ddd.json": component("B", declare("input", "X")),
        },
    )
    bag = DiagnosticBag()
    workspace = load_workspace(tree / "project.ddd.json", bag)
    assert workspace is not None
    assert [loaded.name for loaded in workspace.components] == ["A", "B"]


def test_glob_include(tree: Path) -> None:
    dictionary, _ = run_analysis(
        tree,
        {
            "project.ddd.json": project("P", "components/*.ddd.json"),
            "components/a.ddd.json": component("A", declare("output", "X")),
            "components/b.ddd.json": component("B", declare("input", "X")),
        },
    )
    assert dictionary is not None
    assert [loaded.name for loaded in dictionary.components] == ["A", "B"]


def test_glob_matching_nothing_is_reported(tree: Path) -> None:
    _, bag = run_analysis(tree, {"project.ddd.json": project("P", "components/*.ddd.json")})
    assert checks(bag) == ["include-empty"]


def test_glob_does_not_include_the_project_itself(tree: Path) -> None:
    dictionary, bag = run_analysis(
        tree,
        {
            "project.ddd.json": project("P", "*.ddd.json"),
            "a.ddd.json": component("A", declare("local", "X")),
        },
    )
    assert dictionary is not None
    assert checks(bag) == []


def test_an_entry_naming_an_existing_file_is_that_file(tree: Path) -> None:
    """A checkout under a directory whose name carries a bracket - ``C:/work/proj [v2]``, a copy
    Windows or a user names that way - must not make every include of the collected project file
    match nothing and every build fail: the cmake module writes its includes as literal absolute
    paths, and a path carrying one of ``*``, ``?`` or ``[`` is no pattern. A name that is a file is
    that file, whatever characters are in it."""
    write_tree(
        tree,
        {
            "proj [v2]/a.ddd.json": component("A", declare("local", "X")),
            "project.ddd.json": project("P", str(tree / "proj [v2]" / "a.ddd.json")),
        },
    )
    bag = DiagnosticBag()
    workspace = load_workspace(tree / "project.ddd.json", bag)
    assert workspace is not None
    assert checks(bag) == []
    assert [loaded.name for loaded in workspace.components] == ["A"]


def test_a_pattern_is_still_a_pattern_where_no_such_file_exists(tree: Path) -> None:
    """The literal reading is tried first and falls through: nothing is named ``a[12].ddd.json``
    here, so the class still matches ``a1.ddd.json`` and ``a2.ddd.json``."""
    dictionary, bag = run_analysis(
        tree,
        {
            "project.ddd.json": project("P", "a[12].ddd.json"),
            "a1.ddd.json": component("A1", declare("local", "X")),
            "a2.ddd.json": component("A2", declare("local", "Y")),
        },
    )
    assert checks(bag) == []
    assert dictionary is not None
    assert [loaded.name for loaded in dictionary.components] == ["A1", "A2"]


def test_a_pattern_naming_a_file_of_its_own_name_reads_that_file(tree: Path) -> None:
    """Where both readings are possible the file wins, which is what makes a literal path
    safe to write; a project wanting the class renames the file it collides with."""
    dictionary, bag = run_analysis(
        tree,
        {
            "project.ddd.json": project("P", "a[12].ddd.json"),
            "a[12].ddd.json": component("Literal", declare("local", "X")),
            "a1.ddd.json": component("A1", declare("local", "Y")),
        },
    )
    assert checks(bag) == []
    assert dictionary is not None
    assert [loaded.name for loaded in dictionary.components] == ["Literal"]


def test_a_pattern_that_matches_nothing_and_names_nothing_is_still_empty(tree: Path) -> None:
    """The finding of an entry with a wildcard character stays ``include-empty``: a pattern
    may legitimately match nothing, where a named file must not be missing."""
    _, bag = run_analysis(tree, {"project.ddd.json": project("P", "a[12].ddd.json")})
    assert checks(bag) == ["include-empty"]
    assert "matches no file" in messages(bag)


def test_the_matches_of_a_pattern_are_ordered_by_code_point(tree: Path) -> None:
    """The order of the matches is the order of the components, and it reaches the artefacts.

    Sorting the resolved paths as the platform compares them put ``alpha`` before ``Zeta`` on
    Windows and ``Zeta`` before ``alpha`` on Linux, so one project generated two different
    definition files and two different a2l files depending on the machine that built it -
    against the promise that the same project generates the same bytes on any machine. The
    key is the POSIX spelling, which is what names are already ordered by.
    """
    dictionary, bag = run_analysis(
        tree,
        {
            "project.ddd.json": project("P", "components/*.ddd.json"),
            "components/Zeta.ddd.json": component("Zeta", declare("local", "X")),
            "components/alpha.ddd.json": component("alpha", declare("local", "Y")),
            "components/_under.ddd.json": component("Under", declare("local", "Z")),
        },
    )
    assert checks(bag) == []
    assert dictionary is not None
    assert [loaded.name for loaded in dictionary.components] == ["Zeta", "Under", "alpha"]


def test_missing_file(tree: Path) -> None:
    _, bag = run_analysis(tree, {"project.ddd.json": project("P", "nope.ddd.json")})
    assert checks(bag) == ["file-not-found"]


def test_missing_root_file(tree: Path) -> None:
    bag = DiagnosticBag()
    assert load_workspace(tree / "absent.ddd.json", bag) is None
    assert checks(bag) == ["file-not-found"]


def test_broken_json(tree: Path) -> None:
    _, bag = run_analysis(tree, {"project.ddd.json": "{ not json"})
    assert checks(bag) == ["json-syntax"]
    assert next(iter(bag)).location is not None
    assert next(iter(bag)).location.line == 1


def test_a_repeated_key_is_refused(tree: Path) -> None:
    """json lets one object spell a key twice, and parsers silently keep the last spelling.

    The author reads the first one, the tool would use the second, and in a grown file
    that is a debugging session; refused at the parser, it is a finding instead.
    """
    _, bag = run_analysis(
        tree, {"project.ddd.json": '{"project": {"name": "P", "name": "Q", "includes": []}}'}
    )
    assert checks(bag) == ["json-syntax"]
    assert "key 'name' appears twice" in next(iter(bag)).message


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("{ not json", "Expecting property name"),
        ('{"limit": NaN}', "'NaN' is not valid json"),
        ('{"init": 1e-400}', "'1e-400' is not a number a float holds"),
        ('{"init": [0.0, -2.5E-999]}', "'-2.5E-999' is not a number a float holds"),
        ('{"name": "P", "name": "Q"}', "key 'name' appears twice"),
    ],
)
def test_the_loaders_parse_is_the_one_other_readers_are_given(text: str, reason: str) -> None:
    """``ddd gui`` shows and edits the files the loader reads, and has to refuse what it refuses:
    read by python's own parser, a file holding ``NaN`` was served as json no browser reads."""
    assert parse_json_text('{"a": [1.0, true, null]}') == {"a": [1.0, True, None]}
    # What a double holds is kept, whatever it looks like: zero in any spelling, and the
    # smallest subnormal.
    assert parse_json_text("[0.0, -0.0, 0e5, 0.000e-400, 5e-324, 1e308]") == [
        0.0,
        -0.0,
        0.0,
        0.0,
        5e-324,
        1e308,
    ]
    with pytest.raises(ValueError, match=reason):
        parse_json_text(text)


class Spelled(str):
    """A literal that counts each time its mantissa is taken (``lower`` is how the hook starts)."""

    taken = 0

    def lower(self) -> str:
        Spelled.taken += 1
        return super().lower()


@pytest.mark.parametrize(
    ("literal", "taken"),
    [("1.5", 0), ("-2.5e10", 0), ("1e308", 0), ("5e-324", 0), ("0.0", 1), ("-0e5", 1)],
)
def test_the_mantissa_of_a_float_is_taken_only_where_the_literal_reads_as_zero(
    literal: str, taken: int
) -> None:
    """Every float of a document goes through the hook, so what it does for a literal that is
    not zero is paid once for each: the mantissa is what tells a zero from a magnitude no double
    has, and a value that is not zero needs no telling."""
    Spelled.taken = 0
    assert _read_float(Spelled(literal)) == float(literal)
    assert Spelled.taken == taken
    Spelled.taken = 0
    with pytest.raises(ValueError, match="not a number a float holds"):
        _read_float(Spelled("1e-400"))
    assert Spelled.taken == 1


@pytest.mark.parametrize("datatype", ["float32", "float64"])
def test_an_init_no_double_holds_is_a_finding_and_fails_strict_check(
    tree: Path, capsys: pytest.CaptureFixture[str], datatype: str
) -> None:
    """``1e-400`` is not zero, and python's reader made it zero before the rule that a value
    the storage rounds to zero is ``init-invalid`` could look at it: ``check`` was clean."""
    text = json.dumps(component("A", declare("local", "X", datatype, init="@@")))
    files = {
        "project.ddd.json": project("P", "a.ddd.json"),
        "a.ddd.json": text.replace('"@@"', "1e-400"),
    }
    dictionary, bag = run_analysis(tree, files)
    assert dictionary is None
    assert checks(bag) == ["json-syntax"]
    assert "'1e-400' is not a number a float holds" in messages(bag)
    capsys.readouterr()
    assert main(["check", str(tree / "project.ddd.json"), "--strict"]) == EXIT_FINDINGS
    assert "'1e-400'" in capsys.readouterr().err


def test_a_document_too_deep_for_the_parse_is_refused_like_any_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A ``ValueError`` like every other refusal, so a reader needs one ``except`` for all."""

    def giving_up(*args: Any, **kwargs: Any) -> Any:
        raise RecursionError

    monkeypatch.setattr(json, "loads", giving_up)
    with pytest.raises(ValueError, match="nested too deeply"):
        parse_json_text("[]")


def refused_alone(path: Path, text: str) -> Diagnostic:
    """The one finding the root file ``path`` earns holding ``text``, which it does not load."""
    path.write_text(text, encoding="utf-8", newline="")
    bag = DiagnosticBag()
    assert load_workspace(path, bag) is None
    (found,) = bag.sorted
    assert found.location is not None
    return found


class TestARefusalOfTheReaderIsWhereItIsWritten:
    """What python's reader takes and DDD's refuses - a key spelled twice, ``NaN``, ``Infinity``, a
    number no double holds - is located where it is written: a second parse that holds each refusal
    where it meets it, rather than raising, finds the place, and the finding points at it. Reported
    at the file alone, a key spelled twice in a file of a thousand declarations, each with a
    ``name``, would leave the reader to find the one spelling it twice, which is the very cost the
    refusal exists to spare."""

    def test_a_key_spelled_twice_is_refused_at_that_key(self, tree: Path) -> None:
        declarations = [declare("local", f"X{index}") for index in range(1000)]
        text = json.dumps(component("A", *declarations), indent=2)
        twice = text.replace('"name": "X636",', '"name": "X636",\n"name": "Y636",')
        assert twice != text
        found = refused_alone(tree / "a.ddd.json", twice)
        assert (found.check, found.location.pointer) == (
            "json-syntax",
            "component.interface[636].definition.name",
        )
        assert found.message == (
            "key 'name' appears twice in one object; json would silently keep the last "
            "spelling, so decide which one stays"
        )
        # A place inside the document, and no line: the pointer is what a reader follows.
        assert (found.location.line, found.location.column) == (None, None)

    @pytest.mark.parametrize(
        ("written", "pointer", "reason"),
        [
            ('"init": NaN', "init", "'NaN' is not valid json"),
            ('"limits": {"min": 0, "max": Infinity}', "limits.max", "'Infinity' is not valid json"),
            (
                '"limits": {"min": -Infinity, "max": 0}',
                "limits.min",
                "'-Infinity' is not valid json",
            ),
            ('"init": [0.5, 1e-400]', "init[1]", "'1e-400' is not a number a float holds"),
        ],
        ids=["NaN", "Infinity", "-Infinity", "1e-400"],
    )
    def test_a_value_the_reader_refuses_is_refused_where_it_is_written(
        self, tree: Path, written: str, pointer: str, reason: str
    ) -> None:
        text = json.dumps(component("B", declare("local", "X", "float32")), indent=2).replace(
            '"volatile": false', f'"volatile": false, {written}'
        )
        found = refused_alone(tree / "b.ddd.json", text)
        assert (found.check, found.location.pointer) == (
            "json-syntax",
            f"component.interface[0].definition.{pointer}",
        )
        assert found.message.startswith(reason)

    @pytest.mark.parametrize(
        ("text", "pointer"),
        [
            ('{"component": {"a": {"b": 1, "b": 2}, "c": NaN}}', "component.a.b"),
            ('{"component": {"a": [NaN], "a": 1}}', "component.a[0]"),
            ('{"component": {"a": [1], "a": [2, NaN]}}', "component.a[1]"),
            ('{"component": {"a": 1, "b": 1, "b": 2, "a": 2}}', "component.b"),
            ("NaN", ""),
            (json.dumps(LONE), ""),
            ('["a", [' + json.dumps(LONE) + "]]", "[1][0]"),
            ('{"component": {"a": ' + json.dumps(LONE) + ', "b": NaN}}', "component.b"),
            ('{"component": {"a": {"b": ' + json.dumps(LONE) + '}, "c": NaN}}', "component.a.b"),
            ("[" + json.dumps(LONE) + ', {"a": NaN}]', "[1].a"),
            (
                '{"component": {"a": [["x", '
                + json.dumps(LONE)
                + "], "
                + json.dumps(chr(0xDC00))
                + "]}}",
                "component.a[0][1]",
            ),
        ],
        ids=[
            "an object closes before the value after it is read",
            "a value read before its object closes, in the spelling json drops",
            "a value in the spelling json keeps",
            "the first key to come back, not the first written",
            "the whole text",
            "a lone surrogate that is the whole text",
            "a lone surrogate in the document's own array",
            "a value read before the object holding a lone surrogate closes",
            "a lone surrogate in an object closed before the value after it is read",
            "a value read before the document's own array is looked at",
            "the first lone surrogate an array holds, as it is written",
        ],
    )
    def test_the_refusal_placed_is_the_one_the_reader_meets_first(
        self, tree: Path, text: str, pointer: str
    ) -> None:
        """Placed, and worded, as every other reader of the file words it: the second parse
        meets the refusals in the order the first met the one it raised, so the finding says
        what ``ddd gui`` and ``ddd id`` say of that file, at the place of the thing it says."""
        found = refused_alone(tree / "c.ddd.json", text)
        with pytest.raises(ValueError) as refused:
            parse_json_text(text)
        assert (found.check, found.message, found.location.pointer) == (
            "json-syntax",
            str(refused.value),
            pointer,
        )

    def test_a_refusal_deeper_than_a_walk_by_recursion_goes_is_placed(self, tree: Path) -> None:
        """Python's reader reads deeper than a python function can recurse - past the thousand
        levels its stack allows, on every interpreter the suite runs on, as ``test_lsp.py`` has it
        read a thousand - so the walk down to the refusal keeps a stack of its own."""
        depth = 1100
        assert depth > sys.getrecursionlimit()
        found = refused_alone(tree / "e.ddd.json", "[" * depth + "NaN" + "]" * depth)
        assert (found.check, found.location.pointer) == ("json-syntax", "[0]" * depth)

    def test_a_refusal_the_second_parse_cannot_place_stays_at_the_file(self, tree: Path) -> None:
        """Nothing past the refusal was read the first time, and the second parse goes on past
        it into whatever follows: where that is no json document, there is no place to point at,
        and the finding is the one it always was."""
        found = refused_alone(tree / "d.ddd.json", '{"component": {"name": NaN, }}')
        assert (found.check, found.message) == (
            "json-syntax",
            "'NaN' is not valid json; DDD has no representation for it",
        )
        assert (found.location.pointer, found.location.line) == ("", None)

    def test_a_refusal_whose_second_parse_gives_up_on_depth_stays_at_the_file(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Past the refusal the text may nest deeper than the parse goes, which is the
        interpreter's to say: asked for here, on the second parse alone, rather than waited for.
        The finding is the first parse's, at the file, and no traceback."""
        reads = []
        loads = json.loads

        def deeper_the_second_time(*args: Any, **kwargs: Any) -> Any:
            reads.append(args)
            if len(reads) > 1:
                raise RecursionError
            return loads(*args, **kwargs)

        monkeypatch.setattr(json, "loads", deeper_the_second_time)
        found = refused_alone(tree / "d.ddd.json", '{"component": {"name": "A", "init": NaN}}')
        assert len(reads) == 2
        assert (found.check, found.message) == (
            "json-syntax",
            "'NaN' is not valid json; DDD has no representation for it",
        )
        assert (found.location.pointer, found.location.line) == ("", None)

    PLANTED = "a refusal of an object that names none of its members"
    """What :meth:`planted` refuses an object holding the key ``c`` with."""

    @staticmethod
    def planted(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        """An object's hook refusing as no hook of the reading does: a plain ``ValueError``, which
        names no member for the second parse to hold it at."""
        if any(key == "c" for key, _ in pairs):
            raise ValueError(TestARefusalOfTheReaderIsWhereItIsWritten.PLANTED)
        return dict(pairs)

    @classmethod
    def plant(cls, monkeypatch: pytest.MonkeyPatch) -> None:
        """:meth:`planted` as both of the reading's hooks of an object: the one a text spelling no
        lone surrogate is read with, and the one the second parse reads every text with."""
        monkeypatch.setattr("ddd.loading._reject_duplicate_keys", cls.planted)
        monkeypatch.setattr("ddd.loading._read_members", cls.planted)

    @pytest.mark.parametrize(
        "text",
        [
            '{"component": {"name": "A", "x": {"c": 1}}}',
            '{"component": {"name": "A", "init": NaN, "x": {"c": 1}}}',
        ],
        ids=["the first refusal", "after a refusal the second parse holds"],
    )
    def test_a_refusal_the_second_parse_cannot_hold_is_said_of_the_file(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, text: str
    ) -> None:
        """The second parse holds each hook's refusal where the hook meets it, where it can place
        it: one of an object's hook that names no member escaped it, and ended the run in a
        traceback. The file's refusal instead, in the words the reading refused it with."""
        self.plant(monkeypatch)
        with pytest.raises(ValueError) as refused:
            parse_json_text(text)
        found = refused_alone(tree / "a.ddd.json", text)
        assert (found.check, found.message, found.location) == (
            "json-syntax",
            str(refused.value),
            Location(resolve_path(tree / "a.ddd.json")),
        )

    def test_one_after_a_number_past_pythons_digits_is_said_and_never_the_number(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The number is ``schema`` where it is written, which the second parse could not reach:
        the text is refused as it stands, as it is past text that is no json, and never the
        number at the file."""
        self.plant(monkeypatch)
        text = '{"component": {"name": "A", "init": ' + LONG_WHOLE + ', "x": {"c": 1}}}'
        found = refused_alone(tree / "a.ddd.json", text)
        assert (found.check, found.message, found.location) == (
            "json-syntax",
            self.PLANTED,
            Location(resolve_path(tree / "a.ddd.json")),
        )

    def test_a_key_spelled_twice_in_a_dump_is_refused_at_that_key(self, tree: Path) -> None:
        """An archived dictionary is read by the same parse, and refused at the same place."""
        path = tree / "baseline.json"
        path.write_text('{"format": 1, "name": "P", "name": "Q"}', encoding="utf-8")
        bag = DiagnosticBag()
        assert load_dictionary(path, bag) is None
        (found,) = bag.sorted
        assert found.location is not None
        assert (found.check, found.location.pointer) == ("json-syntax", "name")
        assert found.message.startswith("key 'name' appears twice in one object")


class TestARefusalOfTheReaderUnderAKeyNoPointerSpells:
    """A key holding a ``.`` or a bracket is no step of a pointer, which reads ``a.b`` as two keys
    and ``c[1]`` as an index into ``c``, so a refusal at or under such a key is located at the
    object holding it, and its message names the key."""

    @pytest.mark.parametrize(
        ("text", "pointer", "message"),
        [
            (
                '{"component": {"name": "A", "interface": [], "a.b": 1, "a.b": 2}}',
                "component",
                "key 'a.b' appears twice in one object; json would silently keep the last "
                "spelling, so decide which one stays",
            ),
            (
                '{"component": {"name": "A", "interface": [], "a.b": {"x": 1, "x": 2}}}',
                "component",
                "the key \"a.b\": key 'x' appears twice in one object; json would silently "
                "keep the last spelling, so decide which one stays",
            ),
            (
                '{"component": {"name": "A", "interface": [], "c[1]": {"d": NaN}}}',
                "component",
                "the key \"c[1]\": 'NaN' is not valid json; DDD has no representation for it",
            ),
            (
                '{"component": {"name": "A", "interface": [], "x": {"": 1e-400}}}',
                "component.x",
                "the key \"\": '1e-400' is not a number a float holds; DDD has no "
                "representation for it",
            ),
        ],
        ids=["a-key-twice", "a-key-twice-under-it", "a-value-under-it", "a-key-of-nothing"],
    )
    def test_a_refusal_under_such_a_key_is_located_at_the_object_holding_it(
        self, tree: Path, text: str, pointer: str, message: str
    ) -> None:
        """Named once: a key spelled twice is named by its own refusal, which is not prefixed with
        it again; one under it is named by the prefix."""
        found = refused_alone(tree / "a.ddd.json", text)
        assert (found.check, found.location.pointer, found.message) == (
            "json-syntax",
            pointer,
            message,
        )

    def test_a_number_past_python_s_digits_under_such_a_key_is_located_the_same_way(
        self, tree: Path
    ) -> None:
        text = '{"component": {"name": "A", "interface": [], "y.z": [' + LONG_WHOLE + "]}}"
        found = refused_alone(tree / "a.ddd.json", text)
        assert (found.check, found.location.pointer, found.message) == (
            "schema",
            "component",
            f'the key "y.z": {TOO_MANY_DIGITS}',
        )


def lone_said(half: str) -> str:
    """:data:`LONE_SAID` of another half of a surrogate pair, named by its own escape."""
    return LONE_SAID.replace(json.dumps(LONE)[1:-1], json.dumps(half)[1:-1])


class TestALoneSurrogateIsRefusedWhereItIsWritten:
    """Json escapes a character past the basic plane as the two halves of a surrogate pair, and
    spells one half alone as readily: python's reader keeps that half, and no utf-8 text holds it.
    Taken, such a file would check clean, and ``ddd list``, ``dump`` and ``generate`` would then end
    at 2 on python's codec error, with no location. It is refused by the parser, as ``json-syntax``
    where it is written, for every reader of a description alike, the half named by its escape: no
    report, answer or file DDD writes could carry the character itself."""

    DEFINITION = "component.interface[0].definition"

    @pytest.mark.parametrize(
        ("written", "pointer", "half"),
        [
            (f'"description": {json.dumps(LONE)}', "description", LONE),
            (f'"unit": {json.dumps(LONE + "x")}', "unit", LONE),
            (f'"description": {json.dumps("a" + chr(0xDC00))}', "description", chr(0xDC00)),
            (f'"x": [["a", {json.dumps(LONE)}]]', "x[0][1]", LONE),
            (
                f'"extensions": {{"pl": {{"s": [{json.dumps(LONE)}]}}}}',
                "extensions.pl.s[0]",
                LONE,
            ),
        ],
        ids=["a description", "a unit", "the other half", "in an array of an array", "in a block"],
    )
    def test_a_string_holding_one_is_refused_where_it_is_written(
        self, tree: Path, written: str, pointer: str, half: str
    ) -> None:
        text = json.dumps(component("A", declare("local", "X")), indent=2).replace(
            '"volatile": false', f'"volatile": false, {written}'
        )
        found = refused_alone(tree / "a.ddd.json", text)
        assert (found.check, found.location.pointer, found.message) == (
            "json-syntax",
            f"{self.DEFINITION}.{pointer}",
            lone_said(half),
        )
        # Said by its escape, which a report, an answer and a file can each carry.
        assert found.render().isascii()

    def test_a_key_holding_one_is_named_at_the_object_holding_it(self, tree: Path) -> None:
        """No pointer a report writes can carry such a key, as none can spell one holding a
        ``.``: the finding is at the object holding it, and names the key by its escape."""
        key = json.dumps(LONE + "k")
        text = '{"component": {"name": "A", "interface": [], ' + key + ": 1}}"
        found = refused_alone(tree / "a.ddd.json", text)
        assert (found.check, found.location.pointer, found.message) == (
            "json-syntax",
            "component",
            f"the key {key}: {LONE_SAID}",
        )

    def test_both_halves_of_a_pair_are_the_one_character_they_spell(self, tree: Path) -> None:
        """Written as json writes a character past the basic plane, one escape for each half."""
        face = "\N{GRINNING FACE}"
        text = json.dumps(component("A", declare("local", "X", description=face)), indent=2)
        assert json.dumps(face)[1:-1] in text
        path = tree / "a.ddd.json"
        path.write_text(text, encoding="utf-8")
        bag = DiagnosticBag(SeverityPolicy.from_strings(["missing-id=ignore"]))
        workspace = load_workspace(path, bag)
        assert workspace is not None
        assert checks(bag) == []
        assert workspace.components[0].component.interface[0].definition.description == face

    def test_an_include_holding_one_is_refused_where_it_is_written(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The most ordinary such string, a ``file-not-found`` of a name no utf-8 spells before:
        the project itself is refused, at the entry, and the run ends at 1 as at any finding."""
        write_tree(tree, {"p.ddd.json": project("P", LONE + ".ddd.json")})
        assert main(["check", str(tree / "p.ddd.json")]) == EXIT_FINDINGS
        said = capsys.readouterr().err.splitlines()
        assert said[0].endswith(f"#project.includes[0]: error[json-syntax]: {LONE_SAID}")
        assert said[1:] == ["1 error"]

    def test_a_dump_holding_one_is_refused_where_it_holds_it(self, tree: Path) -> None:
        """An archived dictionary is read by the same parse, and refused at the same place."""
        path = tree / "baseline.json"
        path.write_text('{"format": 1, "name": ' + json.dumps(LONE) + "}", encoding="utf-8")
        bag = DiagnosticBag()
        assert load_dictionary(path, bag) is None
        (found,) = bag.sorted
        assert found.location is not None
        assert (found.check, found.location.pointer, found.message) == (
            "json-syntax",
            "name",
            LONE_SAID,
        )

    @pytest.mark.parametrize(
        "text",
        [json.dumps({"a": [LONE]}), '{"a": ["' + LONE + '"]}'],
        ids=["escaped", "as a value typed holds it"],
    )
    def test_every_reader_of_the_text_is_refused_in_the_loaders_sentence(self, text: str) -> None:
        """``ddd id``, ``ddd gui`` and its edit engine, the language server's edits and the type
        plans read a description through ``parse_json_text``, which kept the half. A value typed
        into a page holds the character itself, which the request's own json made of the escape."""
        with pytest.raises(ValueError) as refused:
            parse_json_text(text)
        assert str(refused.value) == LONE_SAID
        assert not isinstance(refused.value, json.JSONDecodeError)

    def test_bytes_are_looked_through_as_json_decodes_them(self) -> None:
        """json decodes bytes passing a surrogate through, the three bytes utf-8 refuses for one
        among them: no reader of a description hands it bytes, and they are looked through all
        the same."""
        encoded = b'{"a": "' + LONE.encode("utf-8", "surrogatepass") + b'"}'
        with pytest.raises(ValueError) as refused:
            parse_json_text(encoded)  # type: ignore[arg-type]
        assert str(refused.value) == LONE_SAID

    @pytest.mark.parametrize(
        "text",
        [
            '{"a": ["x", {"b": "y"}], "c": 1}',
            '{"a": "' + "\N{DEGREE SIGN}" + '"}',
            '{"a": ' + json.dumps("\N{DEGREE SIGN}") + "}",
        ],
        ids=["ascii", "a character past ascii", "its escape"],
    )
    def test_a_text_that_spells_none_is_read_with_no_hook_looking_for_one(
        self, text: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """One look at the whole text tells that no string of it holds one, which is nearly every
        description: a look at each of its strings doubled the reading of a large one."""

        def looking(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            raise AssertionError("a hook looked for a lone surrogate")

        monkeypatch.setattr("ddd.loading._read_members", looking)
        assert parse_json_text(text) == json.loads(text)

    def test_a_text_that_spells_one_is_looked_through_though_it_holds_none(self) -> None:
        """Both halves of a pair spell a surrogate each, and read as the one character they
        spell; an escaped backslash before a ``u`` spells one as well, and is a backslash."""
        face = json.dumps("\N{GRINNING FACE}")
        backslash = '"' + chr(92) * 2 + 'ud800"'
        assert parse_json_text("[" + face + ", " + backslash + "]") == [
            "\N{GRINNING FACE}",
            chr(92) + "ud800",
        ]


class TestASecondByteOrderMark:
    """One byte order mark is read past, as Windows editors write one; a second is left at the head
    of the text, and refused in the tool's words, not with python's advice on which codec to decode
    with, which a reader of a description can do nothing with."""

    def test_two_marks_are_refused_in_the_tools_words(self, tree: Path) -> None:
        path = tree / "a.ddd.json"
        document = json.dumps(component("A", declare("local", "X"))).encode()
        path.write_bytes(codecs.BOM_UTF8 * 2 + document)
        bag = DiagnosticBag()
        assert load_workspace(path, bag) is None
        (found,) = bag.sorted
        assert found.location is not None
        assert (found.check, found.location.line, found.location.column) == ("json-syntax", 1, 1)
        assert found.message == MARK_SAID

    def test_every_reader_of_the_text_is_refused_in_the_loaders_words(self) -> None:
        """``ddd id``, ``ddd gui`` and the editor read past the one mark a file may begin with,
        and a value typed with one is read as it is typed: each hands ``parse_json_text`` a text
        beginning with a mark, which python's reader refused in advice on the codec to decode
        with. Said as the loader says it, at the start of the text."""
        with pytest.raises(json.JSONDecodeError) as refused:
            parse_json_text(MARK + "{}")
        assert (refused.value.msg, refused.value.lineno, refused.value.colno) == (MARK_SAID, 1, 1)

    def test_one_mark_is_read_past(self, tree: Path) -> None:
        path = tree / "a.ddd.json"
        document = json.dumps(component("A", declare("local", "X"))).encode()
        path.write_bytes(codecs.BOM_UTF8 + document)
        bag = DiagnosticBag(SeverityPolicy.from_strings(["missing-id=ignore"]))
        assert load_workspace(path, bag) is not None
        assert checks(bag) == []


class TestAWholeNumberOfMoreDigitsThanPythonReads:
    """Python converts at most 4,300 digits to an integer by default, and its reader refuses a
    longer whole number with advice for a programmer, which would be ``json-syntax`` at the file
    alone. Such a number is past 64 bits, which SPEC 3 refuses as ``schema`` where it is written. It
    is refused there by the loader, quoting none of its digits, and the file is read no further: no
    stand-in for the number reaches a model, a block, a plugin or a dump."""

    @pytest.mark.parametrize(
        ("written", "pointer"),
        [
            ('"init": ' + "1" * 5000, "component.interface[0].definition.init"),
            ('"init": -' + "9" * 5000, "component.interface[0].definition.init"),
            ('"init": [1, ' + "2" * 5000 + "]", "component.interface[0].definition.init[1]"),
            (
                '"extensions": {"pl": {"n": ' + "3" * 5000 + "}}",
                "component.interface[0].definition.extensions.pl.n",
            ),
        ],
        ids=["an init", "a negative init", "in a list", "in a block"],
    )
    def test_it_is_schema_where_it_is_written(self, tree: Path, written: str, pointer: str) -> None:
        text = json.dumps(component("A", declare("local", "X")), indent=2).replace(
            '"volatile": false', f'"volatile": false, {written}'
        )
        found = refused_alone(tree / "a.ddd.json", text)
        assert (found.check, found.message, found.location.pointer) == (
            "schema",
            TOO_MANY_DIGITS,
            pointer,
        )

    def test_every_reader_of_the_text_is_refused_in_the_loaders_sentence(self) -> None:
        """``ddd id``, ``ddd gui`` and the editor read a description through ``parse_json_text``,
        and each says of such a number what the loader says: python's own refusal would be its
        advice to raise the interpreter's bound."""
        with pytest.raises(ValueError) as refused:
            parse_json_text('{"init": [0, ' + LONG_WHOLE + "]}")
        assert str(refused.value) == TOO_MANY_DIGITS
        assert not isinstance(refused.value, json.JSONDecodeError)

    def test_a_foreign_refusal_of_the_reader_keeps_its_words(self) -> None:
        """A refusal the reading did not make is never said to be one of a long number: the bytes
        of no utf-8 text, which python's reader refuses in its own words."""
        with pytest.raises(ValueError) as refused:
            parse_json_text(b'{"a": "\xff"}')  # type: ignore[arg-type]
        assert "can't decode byte 0xff" in str(refused.value)
        assert TOO_MANY_DIGITS not in str(refused.value)

    @pytest.mark.parametrize("sign", ["", "-"], ids=["positive", "negative"])
    def test_its_digits_are_counted_and_its_sign_is_not(self, sign: str) -> None:
        """As python counts them, before ``int()`` is asked: as many as it converts are read."""
        bound = sys.get_int_max_str_digits()
        assert parse_json_text(sign + "7" * bound) == int(sign + "7" * bound)
        with pytest.raises(ValueError) as refused:
            parse_json_text(sign + "7" * (bound + 1))
        assert str(refused.value) == TOO_MANY_DIGITS

    def test_no_bound_is_none_counted(self) -> None:
        """A bound of 0 is python's for none: every number is read, however long, as ``int()``
        reads it, and the model that reads one past 64 bits refuses it as such."""
        bound = sys.get_int_max_str_digits()
        sys.set_int_max_str_digits(0)
        try:
            assert parse_json_text(LONG_WHOLE) == int(LONG_WHOLE)
        finally:
            sys.set_int_max_str_digits(bound)

    def test_a_text_holding_no_run_past_the_bound_is_read_with_no_call_a_number(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Only a text holding a run of more digits than python converts has its whole numbers
        counted, a call each; python's own reader reads every other text's, the longest number it
        converts among them."""

        def asked(literal: str) -> int:
            raise AssertionError(f"the hook was asked of {literal}")

        monkeypatch.setattr(loading_module, "_read_whole", asked)
        longest = int("7" * sys.get_int_max_str_digits())
        text = json.dumps({"init": list(range(1000)), "n": -longest})
        assert parse_json_text(text) == {"init": list(range(1000)), "n": -longest}

    def test_a_run_past_the_bound_anywhere_has_the_numbers_counted(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The look reads the text, not its values: a run in a string is enough, and the numbers
        beside it are counted, each read as python reads it."""
        asked: list[str] = []
        counted = loading_module._read_whole

        def counting(literal: str) -> int:
            asked.append(literal)
            return counted(literal)

        monkeypatch.setattr(loading_module, "_read_whole", counting)
        run = "1" * (sys.get_int_max_str_digits() + 1)
        assert parse_json_text('{"a": "' + run + '", "b": 12}') == {"a": run, "b": 12}
        assert asked == ["12"]

    @pytest.mark.parametrize("sign", ["", "-"], ids=["positive", "negative"])
    def test_a_counted_number_is_read_to_the_bound_and_refused_one_digit_past_it(
        self, sign: str
    ) -> None:
        """Beside a longer run every whole number of the text is counted: one of as many digits
        as python converts is read, its sign apart, and one more digit is refused."""
        bound = sys.get_int_max_str_digits()
        run = "1" * (bound + 1)
        last = sign + "7" * bound
        assert parse_json_text('{"a": "' + run + '", "b": ' + last + "}") == {
            "a": run,
            "b": int(last),
        }
        with pytest.raises(ValueError) as refused:
            parse_json_text('{"a": "' + run + '", "b": ' + sign + "7" * (bound + 1) + "}")
        assert str(refused.value) == TOO_MANY_DIGITS

    @pytest.mark.parametrize(
        ("text", "held"),
        [
            (lambda bound: "1" * (bound + 1), True),
            (lambda bound: "[" + "1" * bound + ", " + "2" * bound + "]", False),
            (lambda bound: "-" + "1" * bound, False),
            (lambda bound: "1" * bound + chr(0x0661) + "1", False),
            (lambda bound: '{"' + chr(0xE9) + '": ' + "1" * (bound + 1) + "}", True),
            (lambda bound: '"' + chr(0xD800) + '"' + "1" * (bound + 1), True),
        ],
        ids=[
            "a-run-one-past",
            "two-runs-at-the-bound",
            "a-sign-and-the-bound",
            "a-digit-that-is-no-ascii-digit",
            "beside-a-character-that-is-no-ascii",
            "beside-a-lone-surrogate",
        ],
    )
    def test_the_look_finds_a_run_of_ascii_digits_alone(self, text: Any, held: bool) -> None:
        """Every character but an ascii digit stands between two runs, one that is no ascii in
        utf-8 among them, a lone surrogate included."""
        assert loading_module._holds_too_many_digits(text(sys.get_int_max_str_digits())) is held

    @pytest.mark.parametrize(
        "digits",
        [
            lambda bound: "1" + "0" * bound,
            lambda bound: "9" * (bound + 1),
            lambda bound: "1234567890" * (bound // 10 + 1),
        ],
        ids=["ending-in-zeros", "nines", "every-digit"],
    )
    def test_a_number_of_one_digit_too_many_is_refused_whichever_digits_it_holds(
        self, digits: Any
    ) -> None:
        """The number is refused in the loader's sentence, and never in the interpreter's advice
        to raise its limit, whichever of the ten digits make up its run."""
        text = "[" + digits(sys.get_int_max_str_digits()) + "]"
        with pytest.raises(ValueError) as refused:
            parse_json_text(text)
        assert str(refused.value) == TOO_MANY_DIGITS

    def test_bytes_have_their_whole_numbers_counted_every_time(self) -> None:
        """Bytes are read as json decodes them, perhaps from an encoding other than utf-8, where a
        run of digits is no run of bytes: their whole numbers are counted every time, so that a
        number past the limit is refused in the loader's words, as in a text."""
        text = "[" + "1" * (sys.get_int_max_str_digits() + 1) + "]"
        with pytest.raises(ValueError) as refused:
            parse_json_text(text.encode("utf-16"))  # type: ignore[arg-type]
        assert str(refused.value) == TOO_MANY_DIGITS

    def test_the_look_finds_nothing_under_no_bound(self) -> None:
        bound = sys.get_int_max_str_digits()
        sys.set_int_max_str_digits(0)
        try:
            assert not loading_module._holds_too_many_digits(LONG_WHOLE)
        finally:
            sys.set_int_max_str_digits(bound)

    def test_a_number_before_text_that_is_no_json_leaves_the_text_refused(self, tree: Path) -> None:
        """Text after the number that is no json leaves the second parse nothing to point into:
        the text is refused where it stops being json, never the number as ``json-syntax`` at the
        file, which SPEC 3 has ``schema`` where it is written."""
        text = '{"component": {"name": "A", "interface": [], "init": ' + LONG_WHOLE + ", }}"
        found = refused_alone(tree / "a.ddd.json", text)
        # Python's own words and place for the comma, which are the interpreter's to choose: 3.14
        # names the comma itself, at the comma.
        with pytest.raises(json.JSONDecodeError) as stopped:
            json.loads(text, parse_int=str)
        line, column = stopped.value.lineno, stopped.value.colno
        assert (found.check, found.message, found.location) == (
            "json-syntax",
            stopped.value.msg,
            Location(resolve_path(tree / "a.ddd.json"), line=line, column=column),
        )

    def test_a_number_before_nesting_deeper_than_the_parse_goes(self, tree: Path) -> None:
        """Which the interpreter decides: past its depth the text is refused for its nesting, and
        where it reads it, the number is placed. Never the number at the file."""
        nested = "[" * 200_000 + "]" * 200_000
        text = '{"component": {"name": "A", "x": ' + LONG_WHOLE + ', "y": ' + nested + "}}"
        found = refused_alone(tree / "a.ddd.json", text)
        assert (found.check, found.message, found.location.pointer) in (
            ("json-syntax", NESTED_TOO_DEEPLY, ""),
            ("schema", TOO_MANY_DIGITS, "component.x"),
        )

    def test_a_number_whose_second_parse_gives_up_on_depth_leaves_the_nesting_refused(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The case above asked for rather than waited for: the second parse gives up."""
        reads = []
        loads = json.loads

        def deeper_the_second_time(*args: Any, **kwargs: Any) -> Any:
            reads.append(args)
            if len(reads) > 1:
                raise RecursionError
            return loads(*args, **kwargs)

        monkeypatch.setattr(json, "loads", deeper_the_second_time)
        text = '{"component": {"name": "A", "init": ' + LONG_WHOLE + "}}"
        found = refused_alone(tree / "a.ddd.json", text)
        assert len(reads) == 2
        assert (found.check, found.message, found.location) == (
            "json-syntax",
            NESTED_TOO_DEEPLY,
            Location(resolve_path(tree / "a.ddd.json")),
        )

    def test_its_digits_are_not_quoted(self, tree: Path) -> None:
        text = json.dumps(component("A", declare("local", "X"))).replace(
            '"volatile": false', '"volatile": false, "init": 7' + "1" * 4999
        )
        found = refused_alone(tree / "a.ddd.json", text)
        assert "71111" not in found.render()
        assert "set_int_max_str_digits" not in found.render()

    def test_the_bound_it_names_is_the_one_python_runs_with(self, tree: Path) -> None:
        """The bound is the interpreter's to set - ``PYTHONINTMAXSTRDIGITS`` lowers it to as few
        as 640 digits - and the sentence names the one the run was refused by."""
        bound = sys.get_int_max_str_digits()
        sys.set_int_max_str_digits(640)
        try:
            text = json.dumps(component("A", declare("local", "X"))).replace(
                '"volatile": false', '"volatile": false, "init": ' + "1" * 641
            )
            found = refused_alone(tree / "a.ddd.json", text)
        finally:
            sys.set_int_max_str_digits(bound)
        assert found.message.startswith("a whole number of more than 640 digits, ")

    def test_the_file_is_read_no_further(self, tree: Path) -> None:
        """The cost of refusing it at the parse: another mistake of the same file waits for the
        next run, as it does behind any refusal of the reader."""
        text = json.dumps(component("A", declare("local", "X")), indent=2).replace(
            '"volatile": false', '"volatile": "maybe", "init": ' + "1" * 5000
        )
        found = refused_alone(tree / "a.ddd.json", text)
        assert found.message == TOO_MANY_DIGITS

    def test_an_included_file_holding_one_is_refused_and_the_rest_read(self, tree: Path) -> None:
        text = json.dumps(component("B", declare("input", "X")), indent=2).replace(
            '"volatile": false', '"volatile": false, "init": ' + "1" * 5000
        )
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X")),
                "b.ddd.json": text,
            },
        )
        bag = DiagnosticBag(SeverityPolicy.from_strings(["missing-id=ignore"]))
        workspace = load_workspace(tree / "project.ddd.json", bag)
        assert workspace is not None
        assert [loaded.name for loaded in workspace.components] == ["A"]
        where = "component.interface[0].definition.init"
        assert [(found.check, found.location) for found in bag.sorted] == [
            ("schema", Location(resolve_path(tree / "b.ddd.json"), where))
        ]

    def test_one_of_as_many_digits_as_python_reads_is_left_to_the_models(self, tree: Path) -> None:
        """At the limit the number is read, and the model that reads it refuses it as past 64
        bits, as it refuses any such number: the loader's own sentence is for what python will
        not read."""
        limit = sys.get_int_max_str_digits()
        text = json.dumps(component("A", declare("local", "X"))).replace(
            '"volatile": false', '"volatile": false, "init": ' + "1" * limit
        )
        found = refused_alone(tree / "a.ddd.json", text)
        assert (found.check, found.location.pointer) == (
            "schema",
            "component.interface[0].definition.init",
        )
        assert "does not fit 64 bits" in found.message

    def test_a_dump_holding_one_is_refused_where_it_holds_it(self, tree: Path) -> None:
        """An archived dictionary shares the description's parse, and so its rule: refused at
        the number, rather than loaded with any stand-in for it."""
        path = tree / "baseline.json"
        path.write_text('{"format": 1, "objects": [{"bits": ' + "1" * 5000 + "}]}")
        bag = DiagnosticBag()
        assert load_dictionary(path, bag) is None
        (found,) = bag.sorted
        assert found.location is not None
        assert (found.check, found.message, found.location.pointer) == (
            "schema",
            TOO_MANY_DIGITS,
            "objects[0].bits",
        )


def test_unknown_top_level_key(tree: Path) -> None:
    _, bag = run_analysis(tree, {"project.ddd.json": {"components": []}})
    assert checks(bag) == ["file-kind"]
    assert "missing top level key" in next(iter(bag)).message


def test_both_top_level_keys(tree: Path) -> None:
    _, bag = run_analysis(tree, {"project.ddd.json": {"project": {}, "component": {}}})
    assert checks(bag) == ["file-kind"]


def test_top_level_array(tree: Path) -> None:
    _, bag = run_analysis(tree, {"project.ddd.json": [1, 2]})
    assert checks(bag) == ["file-kind"]


DUMPED: Final = {"format": 1, "name": "P", "objects": [], "types": [], "constants": []}
"""The top level of what ``ddd dump`` writes, as far as a reader of kinds looks: a ``format``, the
``objects`` list, and keys a vocabulary states too."""


class TestADescriptionsName:
    """:func:`~ddd.loading.named_as_a_description`, the one test of a description's name that the
    loader, ``ddd gui``, the language server and the command line ask, and the CMake module's and
    the pre-commit hook's are held to (``test_cmake.py``, ``test_documentation.py``)."""

    @pytest.mark.parametrize(("path", "named"), DESCRIPTION_NAMES.items())
    def test_a_description_is_told_by_its_name_in_any_case(self, path: str, named: bool) -> None:
        assert named_as_a_description(PurePosixPath(path).name) is named

    @pytest.mark.parametrize(
        ("name", "stem"),
        [
            ("controller.ddd.json", "controller"),
            ("Controller.DDD.JSON", "Controller"),
            ("logger.Ddd.Json", "logger"),
            ("v1.3.ddd.json", "v1.3"),
            ("package.json", "package.json"),
        ],
    )
    def test_its_stem_is_its_name_without_the_suffix_in_any_case(
        self, name: str, stem: str
    ) -> None:
        assert description_stem(name) == stem


class TestWhatKindAFileIs:
    """:func:`~ddd.loading.file_kind`, the loader's reading of a kind, which the loader, the
    comparison of deliveries and the language server ask: one kind, or none for a file the loader
    refuses with ``file-kind``."""

    @pytest.mark.parametrize("kind", FILE_KINDS)
    def test_a_file_stating_one_kind_is_of_that_kind(self, kind: str) -> None:
        assert file_kind({kind: {}, "$schema": "x"}) == kind

    @pytest.mark.parametrize(
        "data",
        [
            {"project": {}, "component": {}},
            {"component": {}, "types": []},
            DUMPED,
            {"format": 1, "objects": [], "component": {}},
            {"components": []},
            {},
            [1, 2],
            "text",
            None,
        ],
        ids=[
            "a project and a component",
            "a component and its types",
            "a dumped dictionary",
            "a dumped dictionary stating a component",
            "no kind",
            "an empty object",
            "an array",
            "a string",
            "nothing",
        ],
    )
    def test_a_file_the_loader_refuses_for_its_kind_is_of_none(self, data: Any, tree: Path) -> None:
        assert file_kind(data) is None
        _, bag = run_analysis(tree, {"x.ddd.json": json.dumps(data)}, root="x.ddd.json")
        assert checks(bag) == ["file-kind"]

    def test_the_tolerant_reading_still_names_a_file_by_its_first_kind(self) -> None:
        """What ``ddd gui`` names a file by: the two readings differ for the files above alone."""
        assert top_level_kind({"project": {}, "component": {}}) == "project"
        assert top_level_kind({"component": {}, "types": []}) == "component"
        assert top_level_kind(DUMPED) == "types"


def test_schema_error_points_at_the_offending_value(tree: Path) -> None:
    _, bag = run_analysis(
        tree,
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("output", "X", datatype="uint7")),
        },
    )
    # ``datatype`` also accepts the name of a declared type, so a typo in a base datatype is a
    # perfectly well formed name and would slip past the contract - except that a name reading
    # as a storage stem with the digits wrong is refused outright. See TYPE_NAME_PATTERN.
    assert checks(bag) == ["schema"]
    location = next(iter(bag)).location
    assert location is not None
    assert location.pointer == "component.interface[0].definition.datatype"
    assert location.path.name == "a.ddd.json"


def test_include_cycle(tree: Path) -> None:
    _, bag = run_analysis(
        tree,
        {
            "project.ddd.json": project("P", "sub.ddd.json"),
            "sub.ddd.json": project("Sub", "project.ddd.json"),
        },
    )
    assert checks(bag) == ["include-cycle"]


def _include_chain(depth: int) -> dict[str, Any]:
    """A root project over ``depth`` sub-projects, each including the next one.

    Two components hang off it: ``Top`` beside the chain and ``Deep`` under its last project,
    so which of them the workspace carries says how far down the loader read.
    """
    files: dict[str, Any] = {
        "project.ddd.json": project("P0", "p1.ddd.json", "top.ddd.json"),
        "top.ddd.json": component("Top", declare("local", "X")),
        f"p{depth}.ddd.json": project(f"P{depth}", "deep.ddd.json"),
        "deep.ddd.json": component("Deep", declare("local", "Y")),
    }
    for index in range(1, depth):
        files[f"p{index}.ddd.json"] = project(f"P{index}", f"p{index + 1}.ddd.json")
    return files


def test_an_include_tree_deeper_than_the_cap_stops_where_it_crosses(tree: Path) -> None:
    """Sixty five projects deep: the entry naming the sixty fifth is refused, and that is all.

    The rest of the run stands - ``Top``, included beside the chain, is loaded - because a
    tree DDD will not follow says nothing about the files it can read.
    """
    write_tree(tree, _include_chain(64))
    bag = DiagnosticBag()
    workspace = load_workspace(tree / "project.ddd.json", bag)
    assert checks(bag) == ["include-depth"]
    rendered = messages(bag)
    assert "p63.ddd.json#project.includes[0]" in rendered
    assert "'p64.ddd.json' is included 65 levels deep; DDD reads at most 64" in rendered
    assert workspace is not None
    assert [loaded.name for loaded in workspace.components] == ["Top"]


def test_five_hundred_nested_projects_are_a_finding_rather_than_a_traceback(tree: Path) -> None:
    """The loader walks the include tree by recursion, and python gives up long before 500."""
    write_tree(tree, _include_chain(500))
    bag = DiagnosticBag()
    workspace = load_workspace(tree / "project.ddd.json", bag)
    assert checks(bag) == ["include-depth"]
    assert workspace is not None
    assert [loaded.name for loaded in workspace.components] == ["Top"]


def test_the_deepest_tree_there_is_gets_read_whole(tree: Path) -> None:
    """The root counts as the first level, so this one is exactly 64 levels deep.

    Sixty two sub-projects under the root, and ``Deep`` included by the last of them; nothing
    is refused, and a level of any kind counts, not only a level of projects.
    """
    write_tree(tree, _include_chain(62))
    bag = DiagnosticBag()
    workspace = load_workspace(tree / "project.ddd.json", bag)
    assert checks(bag) == []
    assert workspace is not None
    assert len(workspace.projects) == 63
    assert [loaded.name for loaded in workspace.components] == ["Deep", "Top"]


def test_a_file_already_seen_through_a_shallow_route_is_not_reported_for_depth(
    tree: Path,
) -> None:
    """A diamond that closes on an over-deep route is still a diamond, not a depth refusal.

    ``leaf.ddd.json`` is read once, directly, at level two. A second, sixty three project
    chain reaches for the same file again from a project at level sixty four - the deepest a
    project loads - so naming ``leaf.ddd.json`` there sits at level sixty five, one past the
    cap; no other file on that chain is over the limit, so the leaf is the only over-deep
    entry. Testing ``_seen_paths`` before the depth cap means that second attempt finds the
    file already in the workspace and reuses it in silence, rather than reporting
    ``include-depth`` and saying everything under it was left out - false, since it was
    already read whole through the shallow route.
    """
    files: dict[str, Any] = {
        "project.ddd.json": project("P", "leaf.ddd.json", "p1.ddd.json"),
        "leaf.ddd.json": component("Leaf", declare("local", "X")),
    }
    for index in range(1, 63):
        files[f"p{index}.ddd.json"] = project(f"P{index}", f"p{index + 1}.ddd.json")
    files["p63.ddd.json"] = project("P63", "leaf.ddd.json")
    write_tree(tree, files)
    bag = DiagnosticBag()
    workspace = load_workspace(tree / "project.ddd.json", bag)
    assert checks(bag) == []
    assert workspace is not None
    assert [loaded.name for loaded in workspace.components] == ["Leaf"]


def test_a_file_reached_deep_before_shallow_is_not_reported_for_depth_either(
    tree: Path,
) -> None:
    """The same tree as above with the two entries of the root written the other way round.

    The over-deep route is walked first now, so ``leaf.ddd.json`` is not in ``_seen_paths``
    yet when the entry at level sixty five names it, and the diamond test cannot excuse it.
    Held back rather than reported, that crossing is answered once the whole tree is read -
    by which time the root's own entry has read the file - so the run is as silent as it is
    the other way round. Which of two includes an author happened to write first is not a
    fact about the tree, and cannot be what decides whether the tree has a finding.
    """
    files: dict[str, Any] = {
        "project.ddd.json": project("P", "p1.ddd.json", "leaf.ddd.json"),
        "leaf.ddd.json": component("Leaf", declare("local", "X")),
    }
    for index in range(1, 63):
        files[f"p{index}.ddd.json"] = project(f"P{index}", f"p{index + 1}.ddd.json")
    files["p63.ddd.json"] = project("P63", "leaf.ddd.json")
    write_tree(tree, files)
    bag = DiagnosticBag()
    workspace = load_workspace(tree / "project.ddd.json", bag)
    assert checks(bag) == []
    assert workspace is not None
    assert [loaded.name for loaded in workspace.components] == ["Leaf"]


def test_two_over_deep_entries_naming_the_same_unread_file_are_two_findings(
    tree: Path,
) -> None:
    """One finding per entry that crosses the cap, not one per file left out.

    ``left.ddd.json`` and ``right.ddd.json`` sit at level sixty four, the deepest DDD reads,
    and both name ``deep.ddd.json``; no shallower entry does, so the file really is left out
    and both entries are lines someone wrote and can shorten. Reporting the file once would
    have to pick one of the two, and the one it picks is whichever route the loader walked
    first - which is the ordering holding the finding back is here to make invisible.
    """
    files: dict[str, Any] = {"project.ddd.json": project("P", "p1.ddd.json")}
    for index in range(1, 62):
        files[f"p{index}.ddd.json"] = project(f"P{index}", f"p{index + 1}.ddd.json")
    files["p62.ddd.json"] = project("P62", "left.ddd.json", "right.ddd.json")
    files["left.ddd.json"] = project("Left", "deep.ddd.json")
    files["right.ddd.json"] = project("Right", "deep.ddd.json")
    files["deep.ddd.json"] = component("Deep", declare("local", "X"))
    write_tree(tree, files)
    bag = DiagnosticBag()
    workspace = load_workspace(tree / "project.ddd.json", bag)
    assert checks(bag) == ["include-depth", "include-depth"]
    rendered = messages(bag)
    assert "left.ddd.json#project.includes[0]" in rendered
    assert "right.ddd.json#project.includes[0]" in rendered
    assert "'deep.ddd.json' is included 65 levels deep" in rendered
    assert workspace is not None
    assert workspace.components == ()


def test_an_entry_whose_pattern_reaches_one_file_twice_reads_it_once(tree: Path) -> None:
    """``*/../a.ddd.json`` names ``a.ddd.json`` once through each directory beside it: the file
    is one, read once, and no ``duplicate-component`` says it is two."""
    files = {
        "project.ddd.json": project("P", "*/../a.ddd.json"),
        "a.ddd.json": component("A", declare("local", "X")),
        "one/kept.txt": "",
        "two/kept.txt": "",
    }
    write_tree(tree, files)
    bag = DiagnosticBag()
    workspace = load_workspace(tree / "project.ddd.json", bag)
    assert checks(bag) == []
    assert workspace is not None
    assert [loaded.name for loaded in workspace.components] == ["A"]


def test_an_over_deep_entry_whose_pattern_reaches_one_file_twice_is_one_finding(
    tree: Path,
) -> None:
    """The entry is one line someone wrote and can shorten, however many ways its pattern names
    the file it leaves out: ``include-depth`` once, at the entry."""
    files: dict[str, Any] = {"project.ddd.json": project("P", "p1.ddd.json")}
    for index in range(1, 63):
        files[f"p{index}.ddd.json"] = project(f"P{index}", f"p{index + 1}.ddd.json")
    files["p63.ddd.json"] = project("P63", "*/../deep.ddd.json")
    files["deep.ddd.json"] = component("Deep", declare("local", "X"))
    files["one/kept.txt"] = ""
    files["two/kept.txt"] = ""
    write_tree(tree, files)
    bag = DiagnosticBag()
    workspace = load_workspace(tree / "project.ddd.json", bag)
    assert checks(bag) == ["include-depth"]
    assert "p63.ddd.json#project.includes[0]" in messages(bag)
    assert workspace is not None
    assert workspace.components == ()


def _chain(prefix: str, length: int, end: str) -> dict[str, Any]:
    """``length`` projects from ``<prefix>1.ddd.json`` on, each including the next and the last
    including ``end``: included by the root, the chain puts ``end`` at level ``length + 2``."""
    files: dict[str, Any] = {
        f"{prefix}{index}.ddd.json": project(
            f"{prefix.upper()}{index}", f"{prefix}{index + 1}.ddd.json"
        )
        for index in range(1, length)
    }
    files[f"{prefix}{length}.ddd.json"] = project(f"{prefix.upper()}{length}", end)
    return files


class _Read(NamedTuple):
    """What one read of a tree reported, each place written from the tree's own directory, and
    the components and the projects it read, by name: each sorted, so that two reads of one tree
    compare whatever order either came to them in."""

    findings: list[str]
    components: list[str]
    projects: list[str]


def _read_in_both_orders(tree: Path, files: dict[str, Any], *entries: str) -> tuple[_Read, _Read]:
    """``files`` under a root including ``entries``, read twice, each in a directory of its own:
    with the root's entries as written, and the other way round."""
    reads: list[_Read] = []
    for directory, order in (("as-written", entries), ("swapped", entries[::-1])):
        base = tree / directory
        write_tree(base, {**files, "project.ddd.json": project("P", *order)})
        bag = DiagnosticBag()
        workspace = load_workspace(base / "project.ddd.json", bag)
        assert workspace is not None
        root = base.resolve()
        reads.append(
            _Read(
                sorted(diagnostic.render(root) for diagnostic in bag),
                sorted(loaded.name for loaded in workspace.components),
                sorted(loaded.name for loaded in workspace.projects),
            )
        )
    return reads[0], reads[1]


def test_a_file_met_first_on_an_over_deep_route_is_read_through_the_shallow_one(
    tree: Path,
) -> None:
    """The root reaches ``shared.ddd.json`` twice - directly, at level two, and through a chain of
    sixty two projects, at level sixty four, the deepest DDD reads - and ``shared`` includes
    ``leaf.ddd.json``. Written chain first, ``shared`` is read at sixty four, its entry naming
    ``leaf`` crosses the cap, and the root's own entry finds ``shared`` read already: were ``leaf``
    left out, that entry would report ``include-depth``, which nothing relaxes, where the other
    order is clean. A project the walk meets at a shallower level than it walked it at is walked
    again from there, so either way ``leaf`` is read, at level three, and nothing is reported."""
    files = {
        "shared.ddd.json": project("Shared", "leaf.ddd.json"),
        "leaf.ddd.json": component("Leaf", declare("local", "X")),
        **_chain("d", 62, "shared.ddd.json"),
    }
    as_written, swapped = _read_in_both_orders(tree, files, "d1.ddd.json", "shared.ddd.json")
    assert as_written == swapped
    assert as_written.findings == []
    assert as_written.components == ["Leaf"]


def test_an_entry_is_reported_for_depth_only_where_it_crosses_on_every_route(
    tree: Path,
) -> None:
    """Two chains the root includes reach ``shared.ddd.json``, at level sixty four and at sixty
    three, and ``shared`` includes ``middle.ddd.json``, which includes ``bottom.ddd.json``. On the
    deeper chain the entry that crosses the cap is ``shared``'s, on the other ``middle``'s:
    ``bottom`` is the one file no route reaches within the cap, and ``middle``'s entry the one
    crossing it on every route. An entry is reported for depth only where it crosses the cap on
    every route, so ``middle``'s alone is, whichever chain is read first: reported where the first
    route read crosses the cap, it would be ``shared``'s entry, ``middle`` left out with it, with
    the deeper chain read first, and ``middle``'s with the other."""
    files = {
        "shared.ddd.json": project("Shared", "middle.ddd.json"),
        "middle.ddd.json": project("Middle", "bottom.ddd.json"),
        "bottom.ddd.json": component("Bottom", declare("local", "X")),
        **_chain("d", 62, "shared.ddd.json"),
        **_chain("e", 61, "shared.ddd.json"),
    }
    as_written, swapped = _read_in_both_orders(tree, files, "d1.ddd.json", "e1.ddd.json")
    assert as_written == swapped
    assert as_written.findings == [
        "middle.ddd.json#project.includes[0]: error[include-depth]: 'bottom.ddd.json' is "
        "included 65 levels deep; DDD reads at most 64, so this entry and everything under it "
        "is left out"
    ]
    assert as_written.components == []
    assert "Middle" in as_written.projects


def test_a_project_walked_again_carries_its_level_down_and_reads_nothing_twice(
    tree: Path,
) -> None:
    """``shared.ddd.json`` is at level sixty three at the end of a chain of sixty one projects,
    and at level two under the root. It includes a component and ``sub.ddd.json``, a project
    whose own entry crosses the cap on the chain. Walked again from level two, ``shared`` walks
    ``sub`` again from level three, which reads ``leaf.ddd.json`` at four: the shallower level
    reaches the projects below the one met again, and not only its own entries. Nothing is read
    a second time for it: the component read at sixty four is no ``duplicate-component``, and
    each project is in the workspace once."""
    files = {
        "shared.ddd.json": project("Shared", "part.ddd.json", "sub.ddd.json"),
        "part.ddd.json": component("Part", declare("local", "X")),
        "sub.ddd.json": project("Sub", "leaf.ddd.json"),
        "leaf.ddd.json": component("Leaf", declare("local", "Y")),
        **_chain("d", 61, "shared.ddd.json"),
    }
    as_written, swapped = _read_in_both_orders(tree, files, "d1.ddd.json", "shared.ddd.json")
    assert as_written == swapped
    assert as_written.findings == []
    assert as_written.components == ["Leaf", "Part"]
    assert len(as_written.projects) == len(set(as_written.projects)) == 64


def _places(read: _Read) -> list[list[str]]:
    """Each finding of ``read`` by its place and its severity and check alone: what a cycle's
    message names is the route the walk first met it by, which the order of the entries
    decides."""
    return [finding.split(": ", 2)[:2] for finding in read.findings]


def test_a_project_walked_again_reports_nothing_a_second_time(tree: Path) -> None:
    """``shared.ddd.json`` includes ``other.ddd.json``, which includes it back, a pattern that
    matches no file, and a file that is no json; the root reaches ``shared`` at the end of a
    chain of three projects and directly. Walking ``shared`` again from the root's own entry
    reads no file again, expands no pattern again, and follows no entry it followed before but
    to carry the shallower level on: the cycle, the empty pattern and the broken file are each
    one finding, whichever order the root's entries are in."""
    files = {
        "shared.ddd.json": project(
            "Shared", "other.ddd.json", "absent/*.ddd.json", "broken.ddd.json"
        ),
        "other.ddd.json": project("Other", "shared.ddd.json"),
        "broken.ddd.json": "{",
        **_chain("d", 3, "shared.ddd.json"),
    }
    for read in _read_in_both_orders(tree, files, "d1.ddd.json", "shared.ddd.json"):
        assert _places(read) == [
            ["broken.ddd.json:1:2", "error[json-syntax]"],
            ["other.ddd.json#project.includes[0]", "error[include-cycle]"],
            ["shared.ddd.json#project.includes[1]", "error[include-empty]"],
        ]


def test_an_entry_the_cap_held_back_is_followed_once(tree: Path) -> None:
    """``a.ddd.json``, ``b.ddd.json`` and ``c.ddd.json`` include one another in a ring, which the
    root reaches at the end of a chain of sixty one projects, through ``m.ddd.json``, and
    directly. Chain first, ``b``'s entry naming ``c`` is held back by the cap; ``m``'s route
    then walks ``a`` and ``b`` again from ``c``, following that entry, which closes the ring, and
    the root's own entry walks them again from shallower still and finds it followed already.
    One finding at it, either way."""
    files = {
        "m.ddd.json": project("M", "c.ddd.json"),
        "a.ddd.json": project("A", "b.ddd.json"),
        "b.ddd.json": project("B", "c.ddd.json"),
        "c.ddd.json": project("C", "a.ddd.json"),
        **_chain("d", 61, "a.ddd.json"),
    }
    for read in _read_in_both_orders(tree, files, "d1.ddd.json", "m.ddd.json", "c.ddd.json"):
        assert _places(read) == [["b.ddd.json#project.includes[0]", "error[include-cycle]"]]


def test_a_cycle_past_the_cap_on_one_route_is_reported_through_the_other(tree: Path) -> None:
    """``a.ddd.json``, ``b.ddd.json`` and ``c.ddd.json`` include one another in a ring. The root
    reaches ``a`` at level sixty three, at the end of a chain of sixty one projects, and ``c`` at
    level three, through ``m.ddd.json``. Chain first, ``b``'s entry naming ``c`` crossed the cap,
    ``c`` was read through ``m`` all the same, and the ring was never followed round: no finding
    at all, where the other order reported the cycle. ``a`` and ``b`` are walked again from ``c``
    on, and the entry the cap held back is followed from there: the cycle is reported at it,
    either way."""
    files = {
        "m.ddd.json": project("M", "c.ddd.json"),
        "a.ddd.json": project("A", "b.ddd.json"),
        "b.ddd.json": project("B", "c.ddd.json"),
        "c.ddd.json": project("C", "a.ddd.json"),
        **_chain("d", 61, "a.ddd.json"),
    }
    as_written, swapped = _read_in_both_orders(tree, files, "d1.ddd.json", "m.ddd.json")
    assert as_written == swapped
    assert as_written.findings == [
        "b.ddd.json#project.includes[0]: error[include-cycle]: include cycle: project.ddd.json "
        "-> m.ddd.json -> c.ddd.json -> a.ddd.json -> b.ddd.json -> c.ddd.json"
    ]


def test_a_project_is_walked_again_once_a_level_it_rises_and_not_once_a_route(
    tree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ten layers of two projects, each including both projects of the next layer, under
    ``x.ddd.json``, which the root includes first, and under the root itself, after it. Two to the
    tenth routes reach the last layer, and the root's own entries put every project a level higher
    than ``x`` did. A project is walked again only from a route shallower than any it was walked
    from, so each is walked again once here, and no entry is met more than twice - on its
    project's first walk and on that walk again - where walking again on every route met the last
    layer's entries once a route."""
    files: dict[str, Any] = {"x.ddd.json": project("X", "l1a.ddd.json", "l1b.ddd.json")}
    for layer in range(1, 11):
        below = [f"l{layer + 1}{side}.ddd.json" for side in "ab"] if layer < 10 else []
        for side in "ab":
            files[f"l{layer}{side}.ddd.json"] = project(f"L{layer}{side.upper()}", *below)
    files["project.ddd.json"] = project("P", "x.ddd.json", "l1a.ddd.json", "l1b.ddd.json")
    write_tree(tree, files)
    met: list[str] = []
    revisit = _Loader._revisit

    def counted(loader: _Loader, path: Path, stack: tuple[Path, ...]) -> None:
        met.append(path.name)
        revisit(loader, path, stack)

    monkeypatch.setattr(_Loader, "_revisit", counted)
    bag = DiagnosticBag()
    workspace = load_workspace(tree / "project.ddd.json", bag)
    assert checks(bag) == []
    assert workspace is not None
    assert len(workspace.projects) == 22
    entries = sum(len(document["project"]["includes"]) for document in files.values())
    assert len(met) <= 2 * entries


def test_a_project_included_back_under_a_second_spelling_is_a_cycle_at_once(
    tree: Path,
) -> None:
    """A file is known by its resolved path, so a project including a sibling that includes it back
    under another spelling of its path is ``include-cycle`` the first time round, and never a tree
    that grows a level a spelling until the depth cap stops it."""
    write_tree(
        tree,
        {
            "project.ddd.json": project("P", "q.ddd.json"),
            "q.ddd.json": project("Q", "./sub/../project.ddd.json"),
            "sub/notes.txt": "the directory the second spelling passes through",
        },
    )
    bag = DiagnosticBag()
    load_workspace(tree / "project.ddd.json", bag)
    assert checks(bag) == ["include-cycle"]
    location = next(iter(bag)).location
    assert location is not None
    assert (location.path.name, location.pointer) == ("q.ddd.json", "project.includes[0]")


def test_diamond_include_loads_the_component_once(tree: Path) -> None:
    dictionary, bag = run_analysis(
        tree,
        {
            "project.ddd.json": project("P", "left.ddd.json", "right.ddd.json"),
            "left.ddd.json": project("Left", "shared.ddd.json"),
            "right.ddd.json": project("Right", "shared.ddd.json"),
            "shared.ddd.json": component("Shared", declare("local", "X")),
        },
    )
    assert dictionary is not None
    assert [loaded.name for loaded in dictionary.components] == ["Shared"]
    assert checks(bag) == []


def test_duplicate_component_name(tree: Path) -> None:
    _, bag = run_analysis(
        tree,
        {
            "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
            "a.ddd.json": component("Same", declare("local", "X")),
            "b.ddd.json": component("Same", declare("local", "Y")),
        },
    )
    assert checks(bag) == ["duplicate-component"]


def test_component_file_as_root(tree: Path) -> None:
    write_tree(tree, {"a.ddd.json": component("A", declare("local", "X"))})
    bag = DiagnosticBag()
    workspace = load_workspace(tree / "a.ddd.json", bag)
    assert workspace is not None
    assert workspace.name == "A"
    assert len(workspace.components) == 1


def test_absolute_include(tree: Path) -> None:
    write_tree(tree, {"other/a.ddd.json": component("A", declare("local", "X"))})
    dictionary, bag = run_analysis(
        tree,
        {"project.ddd.json": project("P", (tree / "other" / "a.ddd.json").as_posix())},
    )
    assert dictionary is not None
    assert checks(bag) == []


def test_a_description_file_must_use_the_ddd_extension(tree: Path) -> None:
    write_tree(tree, {"plain.json": component("A", declare("local", "X"))})
    bag = DiagnosticBag()
    workspace = load_workspace(tree / "plain.json", bag)
    assert workspace is not None  # the file is still loaded, only its name is wrong
    assert checks(bag) == ["file-extension"]
    assert "has to be named '*.ddd.json'" in messages(bag)


def test_an_included_file_must_use_the_ddd_extension(tree: Path) -> None:
    _, bag = run_analysis(
        tree,
        {
            "project.ddd.json": project("P", "plain.json"),
            "plain.json": component("A", declare("local", "X")),
        },
    )
    assert checks(bag) == ["file-extension"]


def test_the_extension_check_can_be_relaxed(tree: Path) -> None:
    dictionary, bag = run_analysis(
        tree,
        {
            "project.ddd.json": project("P", "plain.json"),
            "plain.json": component("A", declare("local", "X")),
        },
        severities=["file-extension=ignore"],
    )
    assert dictionary is not None
    assert checks(bag) == []


def test_the_extension_is_matched_case_insensitively(tree: Path) -> None:
    write_tree(tree, {"Shouty.DDD.JSON": component("A", declare("local", "X"))})
    bag = DiagnosticBag()
    assert load_workspace(tree / "Shouty.DDD.JSON", bag) is not None
    assert checks(bag) == []


def test_a_missing_file_is_not_also_reported_as_badly_named(tree: Path) -> None:
    bag = DiagnosticBag()
    assert load_workspace(tree / "absent.json", bag) is None
    assert checks(bag) == ["file-not-found"]


ONE_ENTRY_EACH: dict[str, Any] = {
    "types": {
        "type": "scalar",
        "name": "T_t",
        "datatype": "uint8",
        "conversion": {"kind": "identity"},
    },
    "units": "rpm",
    "constants": {"name": "N", "value": 1},
    "sections": {"section": ".data", "access": "read-write", "alignment": 4},
    "rasters": {"raster": "10ms", "event": 1},
}
"""One entry of each vocabulary, the smallest a file of that kind declares and still loads."""


class TestAVocabularyFileDeclaringNothing:
    """``empty-vocabulary``, which the loader files for a file of any of the five kinds whose own
    list is empty. The five cases that file it are pinned beside each kind's model, in
    ``test_types.py``, ``test_units.py``, ``test_constants.py``, ``test_sections.py`` and
    ``test_rasters.py``; these are the two halves that belong to the check itself."""

    @pytest.mark.parametrize("kind", sorted(ONE_ENTRY_EACH))
    def test_a_file_declaring_something_is_not_reported(self, tree: Path, kind: str) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "v.ddd.json", "a.ddd.json"),
                "v.ddd.json": {kind: [ONE_ENTRY_EACH[kind]]},
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        assert "empty-vocabulary" not in checks(bag)

    def test_the_finding_can_be_silenced(self, tree: Path) -> None:
        """Overridable, as its sibling ``empty-component`` is: a project keeping a file that
        declares nothing on purpose can say so once rather than read the finding on every run."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "v.ddd.json", "a.ddd.json"),
                "v.ddd.json": {"units": []},
                "a.ddd.json": component("A", declare("local", "X")),
            },
            severities=["empty-vocabulary=ignore"],
        )
        assert dictionary is not None
        assert checks(bag) == []


KEPT_FILE = "Zeta.ddd.json"
"""The file the duplicate rule keeps a declaration of: ``Z`` is 0x5A and ``a`` 0x61, so it sorts
first by code point, where a comparison that folds case, as Windows compares a path, would put it
second."""

DROPPED_FILE = "alpha.ddd.json"
"""The file the duplicate rule drops a declaration of."""

INCLUDE_ORDERS = [
    pytest.param((KEPT_FILE, DROPPED_FILE), id="kept-read-first"),
    pytest.param((DROPPED_FILE, KEPT_FILE), id="dropped-read-first"),
]
"""The two orders a project can include the two files in, neither of which decides anything."""


class TestARelaxedDuplicateKeepsTheSameDeclarationInEitherOrder:
    """Of a name declared twice the loader keeps one declaration, whatever its duplicate's severity,
    and it is the one in the file whose resolved path sorts first by code point, the one written
    first of two in one file - never the one read first. The one dropped is the finding, with a note
    at the one kept and a note naming what went with it; relaxed to ``ignore``, each declaration
    dropped is ``incomplete-project`` instead."""

    @staticmethod
    def read(
        tree: Path, files: dict[str, Any], order: tuple[str, ...], *severities: str
    ) -> tuple[Workspace, DiagnosticBag]:
        write_tree(tree, {"project.ddd.json": project("P", *order), **files})
        bag = DiagnosticBag(SeverityPolicy.from_strings(severities))
        workspace = load_workspace(tree / "project.ddd.json", bag)
        assert workspace is not None
        return workspace, bag

    @staticmethod
    def at(tree: Path, name: str, pointer: str) -> Location:
        return Location(resolve_path(tree / name), pointer)

    @pytest.mark.parametrize("order", INCLUDE_ORDERS)
    @pytest.mark.parametrize("kind", sorted(ONE_ENTRY_EACH))
    def test_each_vocabulary_keeps_the_entry_whose_path_sorts_first(
        self, tree: Path, kind: str, order: tuple[str, ...]
    ) -> None:
        noun = kind.removesuffix("s")
        entry = {kind: [ONE_ENTRY_EACH[kind]]}
        workspace, bag = self.read(
            tree, {KEPT_FILE: entry, DROPPED_FILE: entry}, order, f"duplicate-{noun}=warning"
        )
        assert [kept.path.name for kept in getattr(workspace, kind)] == [KEPT_FILE]
        assert [(found.check, found.location, found.notes) for found in bag] == [
            (
                f"duplicate-{noun}",
                self.at(tree, DROPPED_FILE, f"{kind}[0]"),
                (
                    ("the declaration kept", self.at(tree, KEPT_FILE, f"{kind}[0]")),
                    ("this declaration is dropped", None),
                ),
            )
        ]

    @pytest.mark.parametrize(
        "order", list(itertools.permutations(("a.ddd.json", "b.ddd.json", "c.ddd.json")))
    )
    def test_every_declaration_dropped_names_the_one_kept(
        self, tree: Path, order: tuple[str, ...]
    ) -> None:
        """Three declarations of one constant: the findings are written once the tree is read, so
        each declaration dropped names the one kept, never one that stood when it was read."""
        files = {
            name: {"constants": [{"name": "N", "value": value}]}
            for value, name in enumerate(("a.ddd.json", "b.ddd.json", "c.ddd.json"), start=1)
        }
        workspace, bag = self.read(tree, files, order, "duplicate-constant=warning")
        assert [kept.value for kept in workspace.constants] == [1]
        kept = ("the declaration kept", self.at(tree, "a.ddd.json", "constants[0]"))
        assert [(found.location, found.notes[0]) for found in bag] == [
            (self.at(tree, "b.ddd.json", "constants[0]"), kept),
            (self.at(tree, "c.ddd.json", "constants[0]"), kept),
        ]

    @pytest.mark.parametrize("order", [("a.ddd.json", "b.ddd.json"), ("b.ddd.json", "a.ddd.json")])
    def test_the_findings_are_filed_alike_whichever_file_is_read_first(
        self, tree: Path, order: tuple[str, ...]
    ) -> None:
        """Two names repeated, written in opposite orders by the two files: the names are weighed
        in sorted order, not in the order the walk met them."""
        files = {
            "a.ddd.json": {"constants": [{"name": "M", "value": 1}, {"name": "N", "value": 2}]},
            "b.ddd.json": {"constants": [{"name": "N", "value": 3}, {"name": "M", "value": 4}]},
        }
        _, bag = self.read(tree, files, order, "duplicate-constant=warning")
        assert [found.location for found in bag] == [
            self.at(tree, "b.ddd.json", "constants[1]"),
            self.at(tree, "b.ddd.json", "constants[0]"),
        ]

    @pytest.mark.parametrize(
        "order", [("sub/x.ddd.json", "sub-x.ddd.json"), ("sub-x.ddd.json", "sub/x.ddd.json")]
    )
    def test_the_path_is_weighed_as_the_text_it_spells(
        self, tree: Path, order: tuple[str, ...]
    ) -> None:
        """By code point over the whole path, separators included: ``-`` is 0x2D and ``/`` 0x2F,
        so ``sub-x.ddd.json`` is kept over ``sub/x.ddd.json``, which a comparison of the two paths
        part by part, as pathlib compares them, would put first."""
        entry = {"constants": [{"name": "N", "value": 1}]}
        workspace, bag = self.read(
            tree,
            {"sub/x.ddd.json": entry, "sub-x.ddd.json": entry},
            order,
            "duplicate-constant=warning",
        )
        assert [kept.path for kept in workspace.constants] == [
            resolve_path(tree / "sub-x.ddd.json")
        ]
        assert [found.location for found in bag] == [
            self.at(tree, "sub/x.ddd.json", "constants[0]")
        ]

    def test_of_two_in_one_file_the_one_written_first_is_kept(self, tree: Path) -> None:
        """By position, read as the number it is: the entry at 2 is kept over the one at 10, which
        sorts first as text."""
        units = [f"u{position}" for position in range(11)]
        units[2] = units[10] = "Nm"
        workspace, bag = self.read(
            tree, {"u.ddd.json": {"units": units}}, ("u.ddd.json",), "duplicate-unit=warning"
        )
        assert [kept.index for kept in workspace.units if kept.unit == "Nm"] == [2]
        assert [(found.location, found.notes[0]) for found in bag] == [
            (
                self.at(tree, "u.ddd.json", "units[10]"),
                ("the declaration kept", self.at(tree, "u.ddd.json", "units[2]")),
            )
        ]

    DUPLICATED: ClassVar[dict[str, Any]] = {
        KEPT_FILE: component("Comp", declare("local", "X"), constants=[{"name": "N", "value": 1}]),
        DROPPED_FILE: component(
            "Comp",
            declare("local", "X", "uint32"),
            declare("local", "Y"),
            types=[scalar_type("Speed_t")],
            constants=[{"name": "N", "value": 2}],
        ),
    }
    """One component declared by two files. The one dropped declares an object and a constant the
    one kept declares too, each another way (``X`` a word, ``N`` 2), and an object and a type the
    one kept lacks."""

    @pytest.mark.parametrize("order", INCLUDE_ORDERS)
    def test_the_component_kept_is_the_one_whose_path_sorts_first(
        self, tree: Path, order: tuple[str, ...]
    ) -> None:
        """And the declaration dropped names everything its file declares, which goes with it."""
        dictionary, bag = run_analysis(
            tree,
            {"project.ddd.json": project("P", *order), **self.DUPLICATED},
            severities=["duplicate-component=warning"],
        )
        assert dictionary is not None
        assert [(kept.name, kept.datatype) for kept in dictionary.objects] == [("X", "uint8")]
        assert [(kept.name, kept.value) for kept in dictionary.constants] == [("N", 1)]
        assert [(found.check, found.message, found.location, found.notes) for found in bag] == [
            (
                "duplicate-component",
                "component 'Comp' is already declared",
                self.at(tree, DROPPED_FILE, "component"),
                (
                    ("the declaration kept", self.at(tree, KEPT_FILE, "component")),
                    (
                        "this declaration is dropped, and with it the declarations of 'X' and "
                        "'Y', the type 'Speed_t' and the constant 'N'",
                        None,
                    ),
                ),
            )
        ]

    @pytest.mark.parametrize("order", INCLUDE_ORDERS)
    def test_relaxed_to_ignore_each_declaration_the_dropped_file_holds_is_said(
        self, tree: Path, order: tuple[str, ...]
    ) -> None:
        """The first case: each object of the file dropped is said, where it would otherwise be gone
        with nothing said, and only for what holds of it: what the component kept declares too is
        dropped for that one, noted where it is, the object the component kept lacks is not in the
        data dictionary, and the type it lacks goes with its component, which no file of the project
        may declare but another may."""
        dictionary, bag = run_analysis(
            tree,
            {"project.ddd.json": project("P", *order), **self.DUPLICATED},
            severities=["duplicate-component=ignore"],
        )
        assert dictionary is not None
        assert [(kept.name, kept.datatype) for kept in dictionary.objects] == [("X", "uint8")]
        why = "and the duplicate-component that says why is not reported"
        kept = ("the declaration kept", self.at(tree, KEPT_FILE, "component"))
        dropped = resolve_path(tree / DROPPED_FILE)
        assert [(found.check, found.location, found.message, found.notes) for found in bag] == [
            (
                "incomplete-project",
                Location(dropped, "component.interface[0]"),
                f"a declaration of 'X' by component 'Comp' is dropped for the kept component's "
                f"own, {why}",
                (("the declaration kept", self.at(tree, KEPT_FILE, "component.interface[0]")),),
            ),
            (
                "incomplete-project",
                Location(dropped, "component.interface[1]"),
                f"the declaration of 'Y' by component 'Comp' is not in the data dictionary: its "
                f"component is dropped for the one kept, {why}",
                (kept,),
            ),
            (
                "incomplete-project",
                Location(dropped, "component.types[0]"),
                f"the type 'Speed_t' of component 'Comp' is dropped with its component, for the "
                f"one kept, {why}",
                (kept,),
            ),
            (
                "incomplete-project",
                Location(dropped, "component.constants[0]"),
                f"a declaration of constant 'N' by component 'Comp' is dropped for the kept "
                f"component's own, {why}",
                (("the declaration kept", self.at(tree, KEPT_FILE, "component.constants[0]")),),
            ),
        ]

    SHARED: ClassVar[dict[str, Any]] = {
        KEPT_FILE: component(
            "Comp", declare("local", "X", typename="T_t"), types=[scalar_type("T_t", "uint8")]
        ),
        DROPPED_FILE: component(
            "Comp",
            declare("local", "X", typename="T_t"),
            types=[scalar_type("T_t", "uint32")],
            constants=[{"name": "M", "value": 3}],
        ),
    }
    """One component declared by two files: a type both declare, one way each, and a constant
    only the one dropped declares."""

    @pytest.mark.parametrize("order", INCLUDE_ORDERS)
    def test_relaxed_to_ignore_a_type_both_copies_declare_and_a_constant_only_the_dropped_one_has(
        self, tree: Path, order: tuple[str, ...]
    ) -> None:
        """The type both declare is dropped for the kept component's own, noted where it is, and
        the constant the component kept lacks goes with its component, as a type it lacks does."""
        dictionary, bag = run_analysis(
            tree,
            {"project.ddd.json": project("P", *order), **self.SHARED},
            severities=["duplicate-component=ignore"],
        )
        assert dictionary is not None
        assert [constant.name for constant in dictionary.constants] == []
        why = "and the duplicate-component that says why is not reported"
        dropped = resolve_path(tree / DROPPED_FILE)
        assert [(found.check, found.location, found.message, found.notes) for found in bag] == [
            (
                "incomplete-project",
                Location(dropped, "component.interface[0]"),
                f"a declaration of 'X' by component 'Comp' is dropped for the kept component's "
                f"own, {why}",
                (("the declaration kept", self.at(tree, KEPT_FILE, "component.interface[0]")),),
            ),
            (
                "incomplete-project",
                Location(dropped, "component.types[0]"),
                f"a declaration of type 'T_t' by component 'Comp' is dropped for the kept "
                f"component's own, {why}",
                (("the declaration kept", self.at(tree, KEPT_FILE, "component.types[0]")),),
            ),
            (
                "incomplete-project",
                Location(dropped, "component.constants[0]"),
                f"the constant 'M' of component 'Comp' is dropped with its component, for the "
                f"one kept, {why}",
                (("the declaration kept", self.at(tree, KEPT_FILE, "component")),),
            ),
        ]
        assert [(kept.name, kept.datatype) for kept in dictionary.objects] == [("X", "uint8")]

    @pytest.mark.parametrize("order", INCLUDE_ORDERS)
    @pytest.mark.parametrize("kind", sorted(ONE_ENTRY_EACH))
    def test_relaxed_to_ignore_the_entry_dropped_is_said(
        self, tree: Path, kind: str, order: tuple[str, ...]
    ) -> None:
        noun = kind.removesuffix("s")
        entry = {kind: [ONE_ENTRY_EACH[kind]]}
        _, bag = self.read(
            tree, {KEPT_FILE: entry, DROPPED_FILE: entry}, order, f"duplicate-{noun}=ignore"
        )
        (found,) = bag
        assert (found.check, found.location, found.notes) == (
            "incomplete-project",
            self.at(tree, DROPPED_FILE, f"{kind}[0]"),
            (("the declaration kept", self.at(tree, KEPT_FILE, f"{kind}[0]")),),
        )
        # The language server shows the finding at the entry kept too, its message as it is: a
        # declaration of the name, not "this" one, is dropped.
        (copy,) = _mirrors(found)
        assert (copy.location, copy.message) == (
            self.at(tree, KEPT_FILE, f"{kind}[0]"),
            found.message,
        )
        assert found.message.startswith(f"a declaration of {noun} '")
        assert found.message.endswith(
            f"' is dropped for the one kept, and the duplicate-{noun} that says why is not reported"
        )

    @pytest.mark.parametrize("order", INCLUDE_ORDERS)
    def test_a_type_declared_twice_lays_out_its_objects_one_way_in_either_order(
        self, tree: Path, order: tuple[str, ...]
    ) -> None:
        """The second case: an object of the type is laid out as the declaration kept says, in
        either order, where it would otherwise be a byte or a word by the order of the two
        includes."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", *order, "c.ddd.json"),
                KEPT_FILE: types(scalar_type("T_t", "uint8")),
                DROPPED_FILE: types(scalar_type("T_t", "uint32")),
                "c.ddd.json": component("C", declare("local", "X", typename="T_t")),
            },
            severities=["duplicate-type=warning"],
        )
        assert dictionary is not None
        assert [(kept.name, kept.datatype) for kept in dictionary.objects] == [("X", "uint8")]
        assert checks(bag) == ["duplicate-type"]


class TestSchemaBinding:
    """The one unknown-looking key that has to be allowed: the editor's schema binding."""

    def test_every_hand_written_file_kind_accepts_a_schema_key(self, tree: Path) -> None:
        """`$schema` is how an editor binds a file to `ddd schema -o` output.

        Rejecting it would block completion and as-you-type validation - the cheap version
        of every authoring aid - while accepting any other unknown key would let typos
        through. So exactly this key is modelled, and DDD ignores its value.
        """
        write_tree(
            tree,
            {
                "project.ddd.json": {
                    "$schema": "./schemas/project.schema.json",
                    "project": {"name": "P", "includes": ["a.ddd.json"]},
                },
                "a.ddd.json": {
                    "$schema": "./schemas/component.schema.json",
                    **component("A", declare("local", "val")),
                },
            },
        )
        bag = DiagnosticBag()
        workspace = load_workspace(tree / "project.ddd.json", bag)
        assert workspace is not None
        assert not bag.has_errors, [d.render() for d in bag]

    def test_any_other_unknown_key_is_still_a_typo(self, tree: Path) -> None:
        write_tree(
            tree,
            {"a.ddd.json": {"schema": "./x.json", **component("A", declare("local", "X"))}},
        )
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        assert "Extra inputs are not permitted" in messages(bag)


class TestPointersWithPunctuation:
    def test_a_key_with_a_hyphen_is_named_in_the_pointer(self, tree: Path) -> None:
        """A branch of a union is recognised as one; a key of the document, however spelled,
        is not mistaken for one and dropped from the place a finding names."""
        write_tree(
            tree,
            {
                "project.ddd.json": {
                    "project": {"name": "P", "extensions": {"my-plugin": "not an object"}}
                }
            },
        )
        bag = DiagnosticBag()
        load_workspace(tree / "project.ddd.json", bag)
        assert "project.ddd.json#project.extensions.my-plugin: error[schema]" in messages(bag)

    @staticmethod
    def _under_a_definition(tree: Path, extensions: dict[str, Any]) -> DiagnosticBag:
        write_tree(
            tree,
            {"a.ddd.json": component("A", declare("local", "X", extensions=extensions))},
        )
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        return bag

    @pytest.mark.parametrize("name", ["my-plugin", "map", "axis", "enum", "string", "linear"])
    def test_a_key_below_a_union_tag_is_named_in_the_pointer(self, tree: Path, name: str) -> None:
        """A definition is a tagged union and pydantic reports the tag it chose as a path
        segment. The walk steps over the tag; losing the document with it left every key
        below judged by shape alone, so a punctuated one - or one spelled like another
        variant, all of them legal plugin names - was dropped and the editor underlined the
        whole block."""
        bag = self._under_a_definition(tree, {name: 1})
        assert f"definition.extensions.{name}: error[schema]" in messages(bag), messages(bag)

    def test_two_malformed_blocks_in_one_definition_are_each_told(self, tree: Path) -> None:
        """By their names and by what they hold: the reader who fixes the first must not run again
        to meet the next."""
        bag = self._under_a_definition(tree, {"a-b": 1, "c-d": 2})
        assert len(bag) == 4, messages(bag)
        for name in ("a-b", "c-d"):
            at = f"definition.extensions.{name}: error[schema]: "
            assert f"{at}String should match pattern" in messages(bag), messages(bag)
            assert f"{at}Input should be an object" in messages(bag), messages(bag)

    def test_two_blocks_named_after_variants_are_two_findings(self, tree: Path) -> None:
        bag = self._under_a_definition(tree, {"map": [1], "axis": [2]})
        assert len(bag) == 2, messages(bag)
        assert "definition.extensions.map: error[schema]" in messages(bag), messages(bag)
        assert "definition.extensions.axis: error[schema]" in messages(bag), messages(bag)

    def test_two_plainly_named_blocks_are_still_two_findings(self, tree: Path) -> None:
        """The control: a key nothing mistakes for a tag was reported twice all along."""
        bag = self._under_a_definition(tree, {"aa": 1, "bb": 2})
        assert len(bag) == 2, messages(bag)

    def test_two_malformed_blocks_on_the_project_are_each_told(self, tree: Path) -> None:
        write_tree(
            tree,
            {"project.ddd.json": {"project": {"name": "P", "extensions": {"a-b": 1, "c-d": 2}}}},
        )
        bag = DiagnosticBag()
        load_workspace(tree / "project.ddd.json", bag)
        assert len(bag) == 4, messages(bag)
        for name in ("a-b", "c-d"):
            at = f"project.extensions.{name}: error[schema]: "
            assert f"{at}String should match pattern" in messages(bag), messages(bag)
            assert f"{at}Input should be an object" in messages(bag), messages(bag)


SHAPED_PLUGIN = '''
"""A plugin whose object model requires keys spelled like the tags of DDD's unions, takes a list
of at most two numbers, and holds itself as deep as a block nests."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from ddd.plugins import Plugin


class Nested(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inner: Nested | None = None


class First(BaseModel):
    model_config = ConfigDict(extra="forbid")
    map: Literal["first"]


class Second(BaseModel):
    model_config = ConfigDict(extra="forbid")
    map: Literal["second"]


class Shaped(BaseModel):
    model_config = ConfigDict(extra="forbid")
    axis: int
    string: int
    map: int
    int_: int = Field(alias="int")
    other: int
    listed: list[int] = Field(default_factory=list, max_length=2)
    nested: Nested | None = None
    picked: Annotated[First | Second, Field(discriminator="map")] | None = None


PLUGIN = Plugin(name="pl", object_model=Shaped)
'''
"""A plugin of one object model, :class:`Shaped`, whose required keys are spelled as ``axis`` and
``map`` are, variants of a definition, as ``string`` is, a kind of conversion, and as ``int`` is,
the branch pydantic names a whole number by; and a tagged union of its own, tagged by a key
spelled ``map``."""

SHAPED = {"axis": 1, "string": 2, "map": 3, "int": 4, "other": 5}
"""A block :data:`SHAPED_PLUGIN` takes."""


def refused(tree: Path, files: dict[str, Any], root: str = "project.ddd.json") -> list[str]:
    """Each finding loading ``root`` of ``files`` reports, as ``pointer: message``."""
    write_tree(tree, files)
    bag = DiagnosticBag(SeverityPolicy.from_strings(["missing-id=ignore"]))
    load_workspace(tree / root, bag)
    return [f"{finding.location.pointer}: {finding.message}" for finding in bag if finding.location]


def declared(tree: Path, definition: dict[str, Any], **component_keys: Any) -> list[str]:
    """What loading a project of one component, declaring ``definition`` alone, reports."""
    files = {
        "project.ddd.json": project("P", "a.ddd.json"),
        "a.ddd.json": {
            "component": {
                "name": "A",
                "interface": [{"scope": "local", "definition": definition}],
                **component_keys,
            }
        },
    }
    return refused(tree, files)


def written_out(**definition: Any) -> dict[str, Any]:
    """A measurement's definition as :func:`declare` writes it, each key in ``definition`` written
    over it, and each given as ``...`` left out."""
    written = {**declare("local", "X")["definition"], **definition}
    return {key: value for key, value in written.items() if value is not ...}


def has(document: Any, pointer: str) -> bool:
    """Whether ``document`` holds a value at ``pointer``, read by the grammar every reader of a
    pointer reads it with (:func:`ddd.pointers.segments`)."""
    node = document
    for segment in segments(pointer):
        keyed = isinstance(node, dict) and isinstance(segment, str) and segment in node
        if not keyed and not (isinstance(node, list) and isinstance(segment, int)):
            return False
        if not keyed and segment >= len(node):
            return False
        node = node[segment]
    return True


DEFINITION = "component.interface[0].definition"


class TestARefusalOfTheModelsIsWhereTheFileHasIt:
    """A finding of the models is located at a place of the document, the key it is about: not at
    the object above it because the key that is missing is spelled like the variant of a union, not
    under a string the model read as an object, and not at a pointer that cannot spell the key."""

    @pytest.mark.parametrize(
        ("kind", "missing", "stated"),
        [
            ("curve", "axis", {"dimensions": ..., "axis": ...}),
            ("map", "x_axis", {"dimensions": ..., "y_axis": "Y"}),
            ("axis", "size", {"dimensions": ...}),
            ("value_block", "dimensions", {}),
            ("measurement", "volatile", {"volatile": ...}),
        ],
    )
    def test_a_missing_key_is_refused_at_that_key_however_it_is_spelled(
        self, tree: Path, kind: str, missing: str, stated: dict[str, Any]
    ) -> None:
        """``axis`` is a key of a curve and the tag of a variant of the definition as well, and a
        missing key was judged by its spelling: a curve with no ``axis`` was told ``Field
        required`` of the whole definition, where a map was told it at its ``x_axis``."""
        said = declared(tree, written_out(kind=kind, **stated))
        assert said == [f"{DEFINITION}.{missing}: Field required"], said

    def test_every_key_a_plugin_requires_is_refused_at_its_key(self, tree: Path) -> None:
        """Keys spelled like the tags of a union, and like the branch pydantic names a whole number
        by, arrived as one finding at the block, the others kept by the one per place."""
        write_plugin(tree / "tools", "shaped.py", SHAPED_PLUGIN)
        files = {
            "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/shaped.py"]),
            "a.ddd.json": component("A", declare("local", "X", extensions={"pl": {}})),
        }
        said = refused(tree, files)
        block = f"{DEFINITION}.extensions.pl"
        assert sorted(said) == sorted(f"{block}.{key}: Field required" for key in SHAPED), said

    def test_a_tag_spelled_like_a_variant_is_missing_at_its_key(self, tree: Path) -> None:
        """A plugin's tagged union, tagged by a key spelled as a variant of DDD's own unions is."""
        write_plugin(tree / "tools", "shaped.py", SHAPED_PLUGIN)
        files = {
            "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/shaped.py"]),
            "a.ddd.json": component(
                "A", declare("local", "X", extensions={"pl": {**SHAPED, "picked": {}}})
            ),
        }
        assert refused(tree, files) == [f"{DEFINITION}.extensions.pl.picked.map: Field required"]

    def test_a_kind_missing_is_refused_at_its_key(self, tree: Path) -> None:
        said = declared(tree, written_out(kind=...))
        assert said == [f"{DEFINITION}.kind: Field required"], said

    def test_a_type_stating_no_type_is_refused_at_its_key(self, tree: Path) -> None:
        files = {
            "project.ddd.json": project("P", "t.ddd.json"),
            "t.ddd.json": {"types": [{"name": "S_t", "members": [value_member()]}]},
        }
        assert refused(tree, files) == ["types[0].type: Field required"]

    def test_a_kind_nobody_declares_is_refused_at_its_key(self, tree: Path) -> None:
        said = declared(tree, written_out(kind="signal"))
        assert said == [
            f"{DEFINITION}.kind: Input should be 'measurement', 'parameter', 'value_block', "
            "'curve', 'map' or 'axis' (got: \"signal\")"
        ], said

    def test_a_unit_written_as_a_string_is_refused_where_the_string_is(self, tree: Path) -> None:
        """The spelling on its own is read as ``{"unit": ...}``, and its finding was located at a
        ``unit`` the file does not have."""
        files = {"project.ddd.json": project("P", "u.ddd.json"), "u.ddd.json": {"units": [""]}}
        assert refused(tree, files) == [
            'units[0]: String should have at least 1 character (got: "")'
        ]

    def test_a_unit_written_as_an_object_is_refused_at_its_key(self, tree: Path) -> None:
        """The control: written as an object, the file has the key to point at."""
        files = {
            "project.ddd.json": project("P", "u.ddd.json"),
            "u.ddd.json": {"units": [{"unit": ""}]},
        }
        assert refused(tree, files) == [
            'units[0].unit: String should have at least 1 character (got: "")'
        ]

    @pytest.mark.parametrize(
        ("definition", "holding", "key"),
        [
            ({"extensions": {"c[1]": {}}}, "extensions", "c[1]"),
            ({"extensions": {"a.b": {}}}, "extensions", "a.b"),
            ({"extensions": {"": {}}}, "extensions", ""),
            ({"x[0]": 1}, "", "x[0]"),
            ({"y.z": 2}, "", "y.z"),
        ],
        ids=["an-index", "a-dot", "nothing", "an-unknown-index", "an-unknown-dot"],
    )
    def test_a_key_a_pointer_cannot_spell_is_refused_at_the_object_holding_it(
        self, tree: Path, definition: dict[str, Any], holding: str, key: str
    ) -> None:
        """``extensions.a.b`` is two keys to every reader of a pointer, and ``extensions.c[1]`` an
        index into ``c``: both named what the file does not have, so an editor underlined the
        object above them, and nothing said which key of it was meant."""
        (said,) = declared(tree, written_out(**definition))
        at = ".".join(part for part in (DEFINITION, holding) if part)
        assert said.startswith(f'{at}: the key "{key}": '), said

    def test_two_keys_a_pointer_cannot_spell_are_two_findings(self, tree: Path) -> None:
        """Both at the object holding them, and each naming its own."""
        said = declared(tree, written_out(extensions={"c[1]": {}, "a.b": {}}))
        assert [line.split(": ")[1] for line in said] == ['the key "c[1]"', 'the key "a.b"']

    def test_a_project_block_a_pointer_cannot_spell_is_refused_on_the_project(
        self, tree: Path
    ) -> None:
        files = {"project.ddd.json": {"project": {"name": "P", "extensions": {"a.b": {}}}}}
        (said,) = refused(tree, files)
        assert said.startswith('project.extensions: the key "a.b": String should match'), said

    @pytest.mark.parametrize(
        "definition",
        [
            written_out(kind="curve", dimensions=..., axis=...),
            written_out(extensions={"c[1]": {}, "a.b": {}, "": {}}),
            written_out(**{"x[0]": 1, "y.z": 2}),
            written_out(kind="signal"),
            written_out(kind=...),
        ],
        ids=["a-curve-with-no-axis", "block-keys", "unknown-keys", "an-unknown-kind", "no-kind"],
    )
    def test_every_finding_points_at_what_the_file_has(
        self, tree: Path, definition: dict[str, Any]
    ) -> None:
        """Read by the grammar every reader of a pointer reads it with: a missing key is had by
        the object it is missing from, which is as far as a pointer to it resolves."""
        document = component("A", {"scope": "local", "definition": definition})
        for line in declared(tree, definition):
            pointer = line.split(": ")[0]
            assert has(document, pointer) or (
                line.endswith("Field required") and has(document, parent_pointer(pointer))
            ), line


MODE: Final = {"kind": "enum", "name": "Mode_t", "enumerators": {"M_OFF": 0}}
LISTED: Final = {"kind": "table", "interpolate": False, "points": [[0, 1], [1, 2]]}
TEXT_KIND: Final = {"kind": "string"}
"""Three conversions that ask something of the keys beside them."""

ARRAY_OF_STRINGS = "an array of strings is written as an array of structures with a string member"
"""How the refusal of a string's shape ends."""


def stating(where: str, **stated: Any) -> tuple[str, dict[str, Any]]:
    """The pointer to an object, ``a definition``, ``a member`` or ``a type``, and a description
    of that object alone: what the format asks of one, with each key in ``stated`` written over it
    and each given as ``...`` left out."""
    member, scalar = value_member("v", "uint8"), scalar_type("S_t", "uint8")
    base = {"a definition": written_out(), "a member": member, "a type": scalar}[where]
    written = {key: value for key, value in {**base, **stated}.items() if value is not ...}
    return {
        "a definition": (DEFINITION, component("A", {"scope": "local", "definition": written})),
        "a member": ("types[0].members[0]", types(struct_type("S_t", written))),
        "a type": ("types[0]", types(written)),
    }[where]


RULED_PLUGIN = '''
"""A plugin whose block has a rule over two of its keys, refused by an error of its own."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, model_validator

from ddd.plugins import Plugin


class LateError(ValueError):
    at = (12, 0)


class Ruled(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: int
    end: int

    @model_validator(mode="after")
    def _in_order(self) -> Ruled:
        if self.start > self.end:
            raise LateError("the start is after the end")
        return self


PLUGIN = Plugin(name="pl", object_model=Ruled)
'''
"""A plugin whose error names no key, though it has an ``at``: a time of day."""


def rules_naming_no_key() -> set[str]:
    """The functions that refuse an object of a model as a whole and name no key: of each validator
    of a whole model of DDD's, itself and what it calls, that raise something else than a
    ``RefusedAtError`` or assert something with a message, which pydantic takes for a refusal too.
    """
    functions: dict[str, list[ast.FunctionDef]] = {}
    asking: list[str] = []
    package = Path(str(loading_module.__file__)).parent
    for path in [*(package / "models").glob("*.py"), package / "ir.py"]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef):
                functions.setdefault(node.name, []).append(node)
                if any("model_validator" in ast.unparse(by) for by in node.decorator_list):
                    asking.append(node.name)
    found: set[str] = set()
    asked: set[str] = set()
    while asking:
        name = asking.pop()
        if name in functions and name not in asked:
            asked.add(name)
            for node in [part for function in functions[name] for part in ast.walk(function)]:
                if isinstance(node, ast.Call):
                    asking.append(ast.unparse(node.func).rpartition(".")[2])
                elif isinstance(node, ast.Raise):
                    if not ast.unparse(node).startswith("raise RefusedAtError("):
                        found.add(name)
                elif isinstance(node, ast.Assert) and node.msg is not None:
                    found.add(name)
    return found


class TestARuleIsToldAtTheKeyItIsAbout:
    """A rule the models hold of what a key says, or of keys together, is told at the key it is
    about, a missing one included, and quotes what that key holds. pydantic locates the refusal of
    a validator of the whole object at the object: a ``factor`` of zero was told of the
    ``conversion``, a ``unit`` beside a string of the whole declaration, and a type declared twice
    of the file."""

    @pytest.mark.parametrize("where", ["a definition", "a member", "a type"])
    @pytest.mark.parametrize(
        ("stated", "said"),
        [
            (
                {"conversion": {"kind": "linear", "factor": 0}},
                "conversion.factor: factor must not be zero (got: 0)",
            ),
            (
                {"conversion": {"factor": -0.0, "offset": 3}},
                "conversion.factor: factor must not be zero (got: -0.0)",
            ),
            (
                {"conversion": {"factor": "0"}},
                'conversion.factor: factor must not be zero (got: "0")',
            ),
            (
                {
                    "conversion": {
                        "name": "E_t",
                        "enumerators": [{"name": x, "value": i} for i, x in enumerate("ABA")],
                    }
                },
                "conversion.enumerators[2].name: duplicate enumerator name 'A' (got: \"A\")",
            ),
            (
                {"conversion": {"interpolate": True, "points": [[0, 1]]}},
                "conversion.points: a conversion table that interpolates needs at least two "
                "points (got: [[0, 1]])",
            ),
            (
                {"limits": {"min": 10, "max": 5}},
                'limits: min (10) is greater than max (5) (got: {"min": 10, "max": 5})',
            ),
            (
                {"datatype": "float32", "conversion": MODE},
                "datatype: enum conversion 'Mode_t' requires an integer datatype, got 'float32' "
                '(got: "float32")',
            ),
            (
                {"datatype": "boolean", "conversion": LISTED},
                "datatype: a conversion table without interpolation requires an integer datatype, "
                "got 'boolean' (got: \"boolean\")",
            ),
            (
                {"datatype": "uint16", "conversion": TEXT_KIND},
                "datatype: a string conversion needs a byte datatype, uint8 or sint8, got "
                "'uint16' (got: \"uint16\")",
            ),
            (
                {"conversion": TEXT_KIND, "unit": "rpm"},
                "unit: a string has no unit, got 'rpm' (got: \"rpm\")",
            ),
            (
                {"conversion": TEXT_KIND, "limits": {"min": 0, "max": 9}},
                "limits: a string has no limits; its range is the byte range of its datatype "
                '(got: {"min": 0, "max": 9})',
            ),
        ],
        ids=[
            "factor",
            "factor-of-a-kind-left-out",
            "factor-as-text",
            "enumerator",
            "points",
            "limits-the-wrong-way-round",
            "enum",
            "table",
            "string",
            "unit",
            "limits",
        ],
    )
    def test_wherever_a_value_has_a_meaning(
        self, tree: Path, where: str, stated: dict[str, Any], said: str
    ) -> None:
        """``limits`` the wrong way round belong to neither of their two keys, and are told of as
        ever."""
        at, description = stating(where, **stated)
        files = {"project.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": description}
        assert refused(tree, files) == [f"{at}.{said}"]

    @pytest.mark.parametrize("where", ["a definition", "a member"])
    @pytest.mark.parametrize(
        ("stated", "said"),
        [
            (
                {"conversion": TEXT_KIND, "dimensions": [4], "a2l": {"format": "%5.2"}},
                "a2l.format: a string has no display format, got a2l.format '%5.2' (got: \"%5.2\")",
            ),
            (
                {"typename": "Speed_t"},
                "datatype: storage is named exactly once: 'datatype' for a base datatype, "
                "'typename' for a type the project declares (got: \"uint8\")",
            ),
            (
                {"datatype": ..., "conversion": ...},
                "datatype: storage is named exactly once: 'datatype' for a base datatype, "
                "'typename' for a type the project declares",
            ),
            (
                {"conversion": ...},
                "conversion: a 'datatype' comes with a 'conversion': the identity "
                '({"kind": "identity"}) is an answer to state, not a default to fall into',
            ),
            (
                {"conversion": None},
                "conversion: a 'datatype' comes with a 'conversion': the identity "
                '({"kind": "identity"}) is an answer to state, not a default to fall into '
                "(got: null)",
            ),
            (
                {"datatype": ..., "conversion": ..., "typename": "Speed_t", "unit": ""},
                "unit: 'Speed_t' is a declared type and already fixes what this value means, so "
                "'unit' may not be stated here as well (got: \"\")",
            ),
            (
                {"datatype": ..., "typename": "Speed_t", "limits": {"min": 0, "max": 1}},
                "conversion: 'Speed_t' is a declared type and already fixes what this value "
                "means, so 'conversion', 'limits' may not be stated here as well "
                '(got: {"kind": "identity"})',
            ),
            (
                {"datatype": ..., "typename": "Speed_t", "conversion": TEXT_KIND},
                "conversion: 'Speed_t' is a declared type and already fixes what this value "
                'means, so \'conversion\' may not be stated here as well (got: {"kind": "string"})',
            ),
        ],
        ids=[
            "format",
            "a-datatype-beside-a-type",
            "neither",
            "no-conversion",
            "conversion-null",
            "a-unit-restated",
            "two-keys-restated",
            "a-string-restated",
        ],
    )
    def test_wherever_a_type_may_be_named(
        self, tree: Path, where: str, stated: dict[str, Any], said: str
    ) -> None:
        """A key left out has nothing to quote. Of several keys restated, the first the sentence
        names has the finding. A string restated is told to go, and not of the dimension it would
        need."""
        at, description = stating(where, **stated)
        files = {"project.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": description}
        assert refused(tree, files) == [f"{at}.{said}"]

    @pytest.mark.parametrize(
        ("stated", "said"),
        [
            (
                {},
                "dimensions: a string states exactly one dimension, its length in bytes, got "
                f"none; {ARRAY_OF_STRINGS}",
            ),
            (
                {"dimensions": []},
                "dimensions: a string states exactly one dimension, its length in bytes, got "
                f"none; {ARRAY_OF_STRINGS} (got: [])",
            ),
            (
                {"dimensions": [2, "LENGTH"]},
                "dimensions: a string states exactly one dimension, its length in bytes, got 2; "
                f'{ARRAY_OF_STRINGS} (got: [2, "LENGTH"])',
            ),
            (
                {"kind": "parameter"},
                "kind: a string is a one dimensional array of bytes, which a 'parameter' is not; "
                "declare it as a 'measurement' or a 'value_block' (got: \"parameter\")",
            ),
            (
                {"kind": "axis", "size": 4},
                "kind: a string is a one dimensional array of bytes, which a 'axis' is not; "
                "declare it as a 'measurement' or a 'value_block' (got: \"axis\")",
            ),
        ],
        ids=["no-dimensions", "none", "two", "a-parameter", "an-axis"],
    )
    def test_the_shape_of_a_string(self, tree: Path, stated: dict[str, Any], said: str) -> None:
        assert declared(tree, written_out(conversion=TEXT_KIND, **stated)) == [
            f"{DEFINITION}.{said}"
        ]

    @pytest.mark.parametrize(
        ("stated", "said"),
        [
            (
                {"conversion": TEXT_KIND},
                "dimensions: a string member states exactly one dimension, its length in bytes, "
                f"got none; {ARRAY_OF_STRINGS}",
            ),
            (
                {"conversion": TEXT_KIND, "dimensions": [2, 4]},
                "dimensions: a string member states exactly one dimension, its length in bytes, "
                f"got 2; {ARRAY_OF_STRINGS} (got: [2, 4])",
            ),
            (
                {"member": "bits", "bits": 4, "conversion": TEXT_KIND},
                "member: a 'bits' member holds no string; a string is a 'value' member of one "
                'dimension (got: "bits")',
            ),
            (
                {"member": "bits", "bits": 4, "dimensions": [2]},
                "dimensions: a 'bits' member has no 'dimensions' (got: [2])",
            ),
            ({"member": "bits"}, "bits: a 'bits' member needs a 'bits'"),
            ({"bits": 4}, "bits: a 'value' member has no 'bits' (got: 4)"),
            (
                {
                    "member": "bits",
                    "bits": 4,
                    "datatype": ...,
                    "conversion": ...,
                    "typename": "Speed_t",
                },
                "typename: a bitfield needs a base integer datatype, got the declared type "
                "'Speed_t'; only an integer can carry one in c (got: \"Speed_t\")",
            ),
            (
                {"member": "bits", "bits": 4, "datatype": "float32"},
                "datatype: a bitfield needs an integer datatype, got 'float32'; only an integer "
                'can carry one in c (got: "float32")',
            ),
            (
                {"member": "bits", "bits": 9},
                "bits: a bitfield of 9 bits does not fit in 'uint8', which holds 8 (got: 9)",
            ),
        ],
        ids=[
            "no-dimensions",
            "two",
            "a-string-of-bits",
            "an-array-of-bits",
            "no-width",
            "a-width-of-a-value",
            "bits-of-a-type",
            "bits-of-a-float",
            "too-wide",
        ],
    )
    def test_what_a_member_is(self, tree: Path, stated: dict[str, Any], said: str) -> None:
        at, description = stating("a member", **stated)
        files = {"project.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": description}
        assert refused(tree, files) == [f"{at}.{said}"]

    @pytest.mark.parametrize(
        ("description", "said"),
        [
            (
                types(struct_type("S_t", *(value_member(name) for name in "aba"))),
                "types[0].members[2].name: structure 'S_t' declares member 'a' twice (got: \"a\")",
            ),
            (
                types(*(scalar_type(name) for name in ("S_t", "T_t", "S_t"))),
                "types[2].name: type 'S_t' is already declared in this file (got: \"S_t\")",
            ),
            (
                component("A", types=[scalar_type(name) for name in ("S_t", "T_t", "T_t")]),
                "component.types[2].name: type 'T_t' is already declared in this file "
                '(got: "T_t")',
            ),
            (
                {"sections": [{"section": ".a", "access": "read-write", "alignment": 3}]},
                "sections[0].alignment: alignment 3 is not a power of two (got: 3)",
            ),
            (
                {"rasters": [{"raster": "a", "event": 0, "cycle": "10 ms"}]},
                "rasters[0].cycle: '10 ms' is not a period: write a whole number and a unit, one "
                "of 'ns', 'us', 'ms' or 's', for example '10ms' (got: \"10 ms\")",
            ),
            (
                {"rasters": [{"raster": "a", "event": 0, "cycle": "1234ms"}]},
                "rasters[0].cycle: '1234ms' is no xcp event period: one is a count of 1 to 255 "
                "times a decade from 1ns to 1s, so '1500us' is one and '1234ms' is not "
                '(got: "1234ms")',
            ),
        ],
        ids=["a-member", "a-type", "a-type-of-a-component", "alignment", "no-period", "no-cycle"],
    )
    def test_an_entry_of_a_list(self, tree: Path, description: dict[str, Any], said: str) -> None:
        """A name is told of where it is given the second time."""
        files = {"project.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": description}
        assert refused(tree, files) == [said]

    @pytest.mark.parametrize(
        ("description", "keys"),
        [
            (
                component("A", declare("local", "X", conversion={"factor": 0, "offset": "x"})),
                [f"{DEFINITION}.conversion.factor", f"{DEFINITION}.conversion.offset"],
            ),
            (
                component(
                    "A",
                    declare(
                        "local",
                        "X",
                        conversion={
                            "name": "1bad",
                            "enumerators": [{"name": "A", "value": 0}, {"name": "A", "value": 1}],
                        },
                    ),
                ),
                [f"{DEFINITION}.conversion.name", f"{DEFINITION}.conversion.enumerators[1].name"],
            ),
            (
                component("A", declare("local", "X", "uint7"), types=[scalar_type()] * 2),
                [f"{DEFINITION}.datatype", "component.types[1].name"],
            ),
            ({**types(scalar_type(), scalar_type()), "odd": 1}, ["types[1].name", "odd"]),
            (
                {"sections": [{"section": ".a", "access": "rw", "alignment": 3}]},
                ["sections[0].access", "sections[0].alignment"],
            ),
            (
                {"rasters": [{"raster": "a", "event": "x", "cycle": "1234ms"}]},
                ["rasters[0].event", "rasters[0].cycle"],
            ),
        ],
        ids=["factor", "enumerator", "type-of-a-component", "type", "alignment", "cycle"],
    )
    def test_what_one_key_says_is_told_beside_the_other_mistakes_of_its_object(
        self, tree: Path, description: dict[str, Any], keys: list[str]
    ) -> None:
        """Where a rule reads one key, the others need not be right for it to be asked: a second
        mistake of the object kept it for the next run."""
        files = {"project.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": description}
        assert [line.split(": ")[0] for line in refused(tree, files)] == keys

    def test_of_two_rules_across_the_keys_of_an_object_the_first_is_told(self, tree: Path) -> None:
        """The other waits for the next run: pydantic stops at the first that refuses."""
        stated = {"conversion": TEXT_KIND, "dimensions": [4], "limits": {"min": 0, "max": 9}}
        lines = declared(tree, written_out(unit="rpm", **stated))
        assert [line.split(": ")[0] for line in lines] == [f"{DEFINITION}.unit"]

    def test_a_missing_key_a_rule_names_is_a_key_though_a_kind_is_spelled_so(self) -> None:
        """No step of the document is called ``axis`` here, and as the name of a kind it would be
        left out of the place."""

        def needing_an_axis(_: dict[str, Any]) -> dict[str, Any]:
            raise RefusedAtError("a curve is read over an axis", "axis")

        curve = {"kind": "curve"}
        with pytest.raises(ValidationError) as refused_by:
            TypeAdapter(Annotated[dict[str, Any], AfterValidator(needing_an_axis)]).validate_python(
                curve
            )
        assert refusals(refused_by.value, curve, {"axis", "curve"}) == [
            (("axis",), "a curve is read over an axis")
        ]

    def test_a_rule_given_to_a_model_later_names_its_key_too(self) -> None:
        """``limits`` the wrong way round belong to no one key, and are the one exception."""
        assert rules_naming_no_key() == {"_ordered"}

    def test_a_rule_of_a_plugin_s_own_is_told_at_the_object_it_holds_of(self, tree: Path) -> None:
        """Which key it is about is the plugin's to say, and pydantic gives it no way to."""
        write_plugin(tree / "tools", "ruled.py", RULED_PLUGIN)
        block = {"start": 2, "end": 1}
        files = {
            "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/ruled.py"]),
            "a.ddd.json": component("A", declare("local", "X", extensions={"pl": block})),
        }
        assert refused(tree, files) == [
            f"{DEFINITION}.extensions.pl: the start is after the end (got: "
            '{"start": 2, "end": 1})'
        ]


TOLD_APART: Final = {
    "a definition": ("kind", AnyDataObject),
    "a definition's conversion": ("kind", Conversion),
    "a type": ("type", AnyType),
    "a type of a component": ("type", AnyType),
    "a type's conversion": ("kind", Conversion),
    "a member's conversion": ("kind", Conversion),
}
"""Each place of a description that holds one of several kinds of object: the key the object is
told apart by, and the union of its kinds."""


def holding(place: str, held: dict[str, Any]) -> dict[str, Any]:
    """A description with ``held`` at ``place``, one of :data:`TOLD_APART`, and nothing else a
    model refuses."""
    return {
        "a definition": component("A", {"scope": "local", "definition": held}),
        "a definition's conversion": component("A", declare("local", "X", conversion=held)),
        "a type": types(held),
        "a type of a component": component("A", types=[held]),
        "a type's conversion": types(scalar_type("S_t", conversion=held)),
        "a member's conversion": types(struct_type("S_t", value_member(conversion=held))),
    }[place]


def told_of_a_key(tree: Path, place: str, held: dict[str, Any], key: str) -> list[str]:
    """What loading a description with ``held`` at ``place`` and in it ``key``, which no kind of
    object has, reports - the key's own finding with its name taken out."""
    files = {
        "project.ddd.json": project("P", "a.ddd.json"),
        "a.ddd.json": holding(place, {key: {"size": 3}, **held}),
    }
    return [
        line.replace(f".{key}: Extra inputs", ".KEY: Extra inputs") for line in refused(tree, files)
    ]


NAMED_PLUGIN = '''
"""A plugin whose block has kinds of its own, a value of either of two types, keys named like the
ones that hold them or like a type, and a part whose keys it refuses by itself, handing back the
whole part."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from pydantic_core import InitErrorDetails

from ddd.plugins import Plugin


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")


class First(Closed):
    map: Literal["first"]
    size: int


class Second(Closed):
    map: Literal["second"]


class Yes(Closed):
    bool: Literal["yes"]


class No(Closed):
    bool: Literal["no"]


class Held(Closed):
    held: int
    flag: bool = Field(default=False, alias="bool")


class Window(Closed):
    low: int
    high: int = Field(alias="bool")

    @model_validator(mode="before")
    @classmethod
    def _whole_numbers(cls, data: Any) -> Any:
        refused = [
            InitErrorDetails(type="int_type", loc=(key,), input=data)
            for key in ("low", "bool")
            if not isinstance(data[key], int)
        ]
        if refused:
            raise ValidationError.from_exception_data(cls.__name__, refused)
        return data


class Named(Closed):
    picked: Annotated[First | Second, Field(discriminator="map")] | None = None
    told: Annotated[Yes | No, Field(discriminator="bool")] | None = None
    either: int | str | None = None
    held: Held | None = None
    window: Window | None = None


PLUGIN = Plugin(name="pl", object_model=Named)
'''
"""A plugin of one object model, :class:`Named`, whose blocks have names of pydantic's and keys of
their own that are spelled alike."""


class TestAKeySpelledAsAKindOrABranch:
    """A definition, a conversion and a type are each one of several kinds, and pydantic names the
    kind on the way to whatever it refuses of one: an axis with no ``size`` is refused at
    ``definition.axis.size``. Where the object holds a key of that very name - an ``axis`` left
    over in an axis - that step is the kind all the same: the key is refused where it is, as any
    other its kind does not have, and what else is wrong is told of where that is. So is the
    branch it names after a value that may be a number, a boolean or a string."""

    @pytest.mark.parametrize(
        "left",
        ["X", 3, None, [1], {}, {"size": 3}, {"axis": {"axis": 1}}],
        ids=["a-name", "a-number", "null", "an-array", "an-object", "a-size", "itself"],
    )
    def test_an_axis_left_over_in_an_axis_hides_no_missing_size(
        self, tree: Path, left: Any
    ) -> None:
        said = declared(tree, written_out(kind="axis", dimensions=..., axis=left))
        assert said == [
            f"{DEFINITION}.size: Field required",
            f"{DEFINITION}.axis: Extra inputs are not permitted (got: {json.dumps(left)})",
        ], said

    @pytest.mark.parametrize(
        ("place", "kind"),
        [
            pytest.param(place, kind, id=f"{place}-{kind}".replace(" ", "-"))
            for place, (_, union) in TOLD_APART.items()
            for kind in sorted(discriminator_tags(union))
        ],
    )
    def test_every_kind_is_told_of_it_as_of_any_other_key(
        self, tree: Path, place: str, kind: str
    ) -> None:
        """Beside a second key that no kind has, so that a kind requiring nothing has two findings
        as well."""
        held = {TOLD_APART[place][0]: kind, "odd": 2}
        said = told_of_a_key(tree, place, held, kind)
        assert said == told_of_a_key(tree, place, held, "other")
        assert sum("Extra inputs are not permitted" in line for line in said) == 2, said

    @pytest.mark.parametrize(
        ("held", "kind"),
        [
            ({"offset": "x"}, "linear"),
            ({"name": 1}, "enum"),
            ({"interpolate": 1}, "table"),
            ({"odd": 2}, "identity"),
        ],
        ids=["linear", "enum", "table", "identity"],
    )
    def test_a_conversion_leaving_its_kind_out_is_told_of_it_too(
        self, tree: Path, held: dict[str, Any], kind: str
    ) -> None:
        """The kind its other keys come to, which the file does not state."""
        said = told_of_a_key(tree, "a definition's conversion", held, kind)
        assert said == told_of_a_key(tree, "a definition's conversion", held, "other")
        assert len(said) > 1, said

    @pytest.mark.parametrize(
        ("place", "held", "pointer"),
        [
            (
                "a definition",
                written_out(limits={"min": 0, "max": 1, "limits": 2}),
                f"{DEFINITION}.limits.limits",
            ),
            (
                "a type",
                struct_type("S_t", value_member(struct=1)),
                "types[0].members[0].struct",
            ),
            (
                "a type",
                struct_type("S_t", {**value_member(), "kind": "axis", "axis": 1}),
                "types[0].members[0].axis",
            ),
        ],
        ids=["the-key-holding-it", "the-kind-of-its-type", "a-kind-it-may-not-state"],
    )
    def test_where_no_kinds_are_told_apart_it_is_a_key_and_nothing_else(
        self, tree: Path, place: str, held: dict[str, Any], pointer: str
    ) -> None:
        """Spelled as the key that holds its object, or as a kind in an object that has none."""
        files = {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": holding(place, held),
        }
        said = refused(tree, files)
        assert any(line.startswith(f"{pointer}: Extra inputs are not") for line in said), said

    def test_three_axes_in_one_file_may_each_have_one(self, tree: Path) -> None:
        axes = [written_out(name=name, kind="axis", dimensions=..., axis=name) for name in "XYZ"]
        files = {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", *({"scope": "local", "definition": x} for x in axes)),
        }
        said = refused(tree, files)
        assert said == [
            line
            for i, name in enumerate("XYZ")
            for line in (
                f"component.interface[{i}].definition.size: Field required",
                f"component.interface[{i}].definition.axis: Extra inputs are not permitted "
                f'(got: "{name}")',
            )
        ], said

    def test_an_axis_and_its_conversion_may_each_have_one(self, tree: Path) -> None:
        converted = {"kind": "linear", "linear": [1], "offset": []}
        axis = written_out(kind="axis", dimensions=..., axis="X", conversion=converted)
        said = declared(tree, axis)
        assert said == [
            f"{DEFINITION}.conversion.offset: Input should be a valid number (got: [])",
            f"{DEFINITION}.conversion.linear: Extra inputs are not permitted (got: [1])",
            f"{DEFINITION}.size: Field required",
            f'{DEFINITION}.axis: Extra inputs are not permitted (got: "X")',
        ], said

    def test_a_kind_nobody_declares_is_told_of_beside_it(self, tree: Path) -> None:
        """Refused at the key that tells the kinds of a conversion apart, a step further down."""
        axis = written_out(kind="axis", dimensions=..., size=3, axis=1)
        said = declared(tree, {**axis, "conversion": {"kind": "cubic"}})
        assert said == [
            f"{DEFINITION}.conversion.kind: Input should be 'identity', 'linear', 'enum', "
            "'string' or 'table' (got: \"cubic\")",
            f"{DEFINITION}.axis: Extra inputs are not permitted (got: 1)",
        ], said

    @pytest.mark.parametrize("key", ["bool", "str"])
    def test_an_init_written_as_an_object_is_refused_whole(self, tree: Path, key: str) -> None:
        """Refused by the branch that takes a boolean and the one that takes a string, and not at a
        key of the object that is spelled as either."""
        held = {key: 1}
        said = declared(tree, written_out(kind="value_block", dimensions=[2], init=held))
        assert said == [
            f"{DEFINITION}.init: Input should be a number, a boolean, a string or an array "
            f"(got: {json.dumps(held)})"
        ], said

    def test_an_element_of_an_init_written_as_an_object_is_refused_whole(self, tree: Path) -> None:
        said = declared(
            tree, written_out(kind="value_block", dimensions=[2], init=[0, {"bool": 1}])
        )
        assert said == [
            f"{DEFINITION}.init[1]: Input should be a number, a boolean or an array "
            '(got: {"bool": 1})'
        ], said

    @pytest.mark.parametrize("name", ["bool", "int", "float", "str", "none", "bytes"])
    def test_a_branch_is_named_and_refuses_an_object_as_pydantic_has_it(self, name: str) -> None:
        """Those of an ``init`` and those a plugin's model may have; a release of pydantic is free
        to change the name and the refusal."""
        branch = getattr(core_schema, f"{name}_schema")()
        either = SchemaValidator(core_schema.union_schema([branch, core_schema.date_schema()]))
        with pytest.raises(ValidationError) as refused_by:
            either.validate_python({name: 1})
        first = refused_by.value.errors()[0]
        assert first["loc"] == (name,)
        assert first["type"] == _BARE_TYPE_TAGS[name]

    @pytest.mark.parametrize(
        ("block", "said"),
        [
            (
                {"picked": {"map": "first", "first": {"size": 3}}},
                [
                    "picked.size: Field required",
                    'picked.first: Extra inputs are not permitted (got: {"size": 3})',
                ],
            ),
            (
                {"told": {"bool": "maybe"}},
                ["told.bool: Input should be 'yes' or 'no' (got: \"maybe\")"],
            ),
            (
                {"either": {"int": 1}},
                ['either: Input should be a whole number or a string (got: {"int": 1})'],
            ),
            ({"held": {}}, ["held.held: Field required"]),
            (
                {"held": {"held": 1, "bool": []}},
                ["held.bool: Input should be a valid boolean (got: [])"],
            ),
            (
                {"window": {"low": [], "bool": []}},
                [
                    f"window.{key}: Input should be a valid integer "
                    '(got: {"low": [], "bool": []})'
                    for key in ("low", "bool")
                ],
            ),
        ],
        ids=[
            "a-kind",
            "the-key-of-a-kind",
            "a-type",
            "the-key-holding-it",
            "a-value",
            "a-key-the-plugin-refuses",
        ],
    )
    def test_a_plugin_s_names_and_its_keys_are_told_apart(
        self, tree: Path, block: dict[str, Any], said: list[str]
    ) -> None:
        write_plugin(tree / "tools", "named.py", NAMED_PLUGIN)
        files = {
            "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/named.py"]),
            "a.ddd.json": component("A", declare("local", "X", extensions={"pl": block})),
        }
        placed = [f"{DEFINITION}.extensions.pl.{line}" for line in said]
        assert refused(tree, files) == placed


KINDS_PLUGIN = '''
"""A plugin whose block holds a pin of one of several kinds, under each of its keys in another of
the ways in which a model builds its kinds, tells them apart and holds one."""

from collections import defaultdict
from collections.abc import Sequence
from copy import deepcopy
from types import SimpleNamespace
from typing import Annotated, Any, Literal, NamedTuple, TypedDict

from pydantic import (
    AliasChoices,
    AliasPath,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    RootModel,
    Tag,
    model_validator,
)
from pydantic.dataclasses import dataclass

from ddd.plugins import Plugin

CLOSED = ConfigDict(extra="forbid")


class Closed(BaseModel):
    model_config = CLOSED


class Adc(Closed):
    type: Literal["adc"]
    adc: int
    size: int


class Pwm(Closed):
    type: Literal["pwm"]
    size: int


class Checked(Closed):
    type: Literal["checked"]
    checked: int

    @model_validator(mode="after")
    def _refused(self) -> "Checked":
        raise ValueError("a checked pin is no pin")


class Wide(Closed):
    type: Literal["wide"]
    wide: dict[str, Any]
    size: int = Field(validation_alias=AliasPath("size", "bits"))


class Group(Closed):
    type: Literal["group"]
    below: list["Pin"]
    folded: Annotated["Pin", BeforeValidator(lambda pin: unfolded(pin))] | None = None


Pin = Annotated[Adc | Pwm | Checked | Wide | Group, Field(discriminator="type")]


class Chain(Closed):
    type: Literal["chain"]
    size: int = Field(ge=1)
    chain: Annotated["Chain | Pwm", Field(discriminator="type")] | None = None

    @model_validator(mode="after")
    def _known(self) -> "Chain":
        return self


class Link(Closed):
    """A pin written under its kind, and in it another one that is."""

    type: Literal["link"]
    link: Annotated[
        "Link | Pwm", Field(discriminator="type"), BeforeValidator(lambda pin: unfolded(pin))
    ]


class WideInIt(Closed):
    type: Literal["wide"]
    wide: Wide


class Mux(Closed):
    """A pin written under its kind, and in it another one that is."""

    type: Literal["mux"]
    size: int
    mux: (
        Annotated[
            "Mux | Pwm",
            Field(discriminator="type"),
            BeforeValidator(lambda pin: of_a_mux(pin)),
        ]
        | None
    ) = None


class Gpio(Closed):
    type: Literal["gpio"]
    gpio: int
    bit: int = Field(le=7)


class Ranges(RootModel[list[int]]):
    @model_validator(mode="before")
    @classmethod
    def _each_by_name(cls, ranges: Any) -> Any:
        return values(ranges)


OneOrMore = Annotated[
    Annotated[list[int], BeforeValidator(lambda sizes: values(sizes)), Tag("more")]
    | Annotated[int, Tag("one")],
    Discriminator(lambda sizes: "one" if isinstance(sizes, int) else "more"),
]


class Bank(Closed):
    type: Literal["bank"]
    name: str = ""
    sizes: Annotated[list[int], BeforeValidator(lambda sizes: values(sizes))] = []
    ranges: Ranges | int | None = None
    gains: OneOrMore | None = None


@dataclass(config=CLOSED)
class AdcRecord:
    type: Literal["adc"]
    adc: int
    size: int


@dataclass(config=CLOSED)
class PwmRecord:
    type: Literal["pwm"]
    size: int


class AdcKeys(TypedDict):
    type: Literal["adc"]
    adc: int
    size: int


class PwmKeys(TypedDict):
    type: Literal["pwm"]
    size: int


class OpenAdc(BaseModel):
    type: Literal["adc"]
    adc: int
    size: int


class OpenPwm(BaseModel):
    type: Literal["pwm"]
    size: int


class CopiedAdc(Adc):
    @model_validator(mode="before")
    @classmethod
    def _copied(cls, data: Any) -> Any:
        return dict(data)


class CopiedPwm(Pwm):
    @model_validator(mode="before")
    @classmethod
    def _copied(cls, data: Any) -> Any:
        return dict(data)


class First(Closed):
    type: Literal[1]
    adc: int
    size: int


class Second(Closed):
    type: Literal[2]
    size: int


Numbered = Annotated[First | Second, Field(discriminator="type")]


class Unknown(Closed):
    type: Literal[None]
    size: int


class Unnamed(Closed):
    type: Literal["None"]
    size: int


class Wet(Closed):
    wet: Literal[True]
    size: int


class Dry(Closed):
    wet: Literal[False]
    size: int


class AdcOfAKind(Closed):
    kind: Literal["adc"] = Field(alias="type")
    adc: int
    size: int


class PwmOfAKind(Closed):
    kind: Literal["pwm"] = Field(alias="type")
    size: int


PinOfAKind = Annotated[AdcOfAKind | PwmOfAKind, Field(discriminator="kind")]


class SlowAdc(Adc):
    mode: Literal["slow"]


class FastAdc(Adc):
    mode: Literal["fast"]


def kind_of(pin: Any) -> str:
    return "a_" + pin["type"]


class Size(Closed):
    size: int


class Board(Closed):
    adc: Size


@dataclass(config=CLOSED)
class BoardRecord:
    adc: Size


class Row(Closed):
    pins: list[Board]


class RowOfPins(Closed):
    pins: list[Pin]


class Old:
    class Rack(Closed):
        pins: list[Board] = []


class New:
    class Rack(Closed):
        pins: list[Pin] = []


class In(Closed):
    way: Literal["in"]


class Out(Closed):
    way: Literal["out"]


Port = Annotated[In | Out, Field(discriminator="way")]


class ByAnyName(BaseModel):
    model_config = ConfigDict(extra="allow")
    __pydantic_extra__: dict[str, Pin]


class BesideBoards(BaseModel):
    model_config = ConfigDict(extra="allow")
    __pydantic_extra__: dict[str, Board]
    pin: Pin


class Wired(BaseModel):
    wires: dict[str, Size] = {}
    cords: dict[str, Size] = {}


def wired(value: Any) -> Any:
    Wired.model_validate(value)
    return value


def of_a_number(pin: Any) -> Any:
    """``{"adc": 3}`` is short for an adc of 12 bits."""
    if "type" not in pin:
        Number.model_validate(pin)
        return {"type": "adc", "size": 12, **pin}
    return pin


class Number(BaseModel):
    adc: int


def of_a_copy(pin: Any) -> Any:
    return of_a_number(deepcopy(pin))


def of_a_text(pin: Any) -> Any:
    """``{"adc": "AN3"}`` is short for the adc of that name."""
    return of_a_number({**pin, "adc": pin["adc"].removeprefix("AN")})


def of_bits(pin: Any) -> Any:
    """The size of a pin was called its bits."""
    return {"size" if key == "bits" else key: value for key, value in pin.items()}


def of_bits_in_place(pin: Any) -> Any:
    pin["size"] = pin.pop("bits")
    return pin


def of_a_bank(pin: Any) -> Any:
    """What a bank has more than one of had another name, and a size may be there alone."""
    for old, new in [("widths", "sizes"), ("spans", "ranges"), ("ratios", "gains")]:
        if old in pin:
            pin[new] = pin.pop(old)
    if "size" in pin:
        pin["sizes"] = [pin.pop("size")]
    return pin


def values(sizes: Any) -> Any:
    """Each of several sizes may have a name."""
    return [*sizes.values()] if isinstance(sizes, dict) else sizes


def of_a_port(pin: Any) -> Any:
    """A bit of a port in one: ``"3.9"``, ``[3, 9]``, 39, or an object whose first bit is 1."""
    pin = {key: held for key, held in pin.items() if key != "note"}
    match pin["gpio"]:
        case str(text):
            port, bit = map(int, text.split("."))
        case [port, bit]:
            pass
        case {"gpio": port, "bit": bit}:
            bit -= 1
        case number:
            port, bit = divmod(number, 10)
    return {**pin, "gpio": port, "bit": bit}


def in_bytes(pin: Any) -> Any:
    """The size of a pin was a number of bytes."""
    return {**pin, "size": 8 * pin["size"]}


def of_a_size(pin: Any) -> Any:
    """``{"adc": 12}`` is short for an adc of that size."""
    ((kind, size),) = pin.items()
    return {"type": kind, "adc": 0, "size": size}


def of_bytes(pin: Any) -> Any:
    """``{"pwm": 2}`` is short for a pwm of that many bytes, whether it says its type or not."""
    kind = pin.get("type", next(iter(pin)))
    return {"type": kind, "size": 8 * pin[kind]}


def of_a_board(pin: Any) -> Any:
    """A board is short for the adc on it."""
    if "type" not in pin:
        return {"type": "adc", "adc": 0, "size": Board.model_validate(pin).adc.size}
    return pin


def unfolded(pin: Any) -> Any:
    """``{"adc": {"size": 12}}`` is an adc too, with its keys under its kind."""
    ((kind, keys),) = pin.items()
    return {"type": kind, **keys}


def of_a_mux(pin: Any) -> Any:
    """Each pin in a mux has its bits, and may have a note, which the plugin leaves out."""
    return of_bits({key: held for key, held in unfolded(pin).items() if key != "note"})


def flattened(pin: Any) -> Any:
    """``{"type": "adc", "adc": {"size": 12}}`` is one as well, and a copy is made of it."""
    pin = deepcopy(pin)
    return {**pin.pop(pin["type"]), **pin}


type Endless = Annotated[Endless | None, BeforeValidator(wired)]


class Pair(NamedTuple):
    left: Pin
    right: Pin


class Ends(NamedTuple):
    left: Annotated[Pin, Field(alias="first")]
    right: Annotated[Pin, Field(alias="last")]


class Channels(NamedTuple):
    adc: int
    pwm: int


class FloatRange(Closed):
    type: Literal["float"]
    low: float


class IntRange(Closed):
    type: Literal["int"]
    low: int


class Sized(Closed):
    axis: Size = Field(default={}, validate_default=True)


class Pins(Closed):
    models: Pin | None = None
    dataclasses: Annotated[AdcRecord | PwmRecord, Field(discriminator="type")] | None = None
    typed_dicts: Annotated[AdcKeys | PwmKeys, Field(discriminator="type")] | None = None
    letting_keys_pass: Annotated[OpenAdc | OpenPwm, Field(discriminator="type")] | None = None
    copied: Annotated[CopiedAdc | CopiedPwm, Field(discriminator="type")] | None = None
    numbered: Numbered | None = None
    told_by_null: Annotated[Unknown | Group, Field(discriminator="type")] | None = None
    told_by_a_none: Annotated[Unnamed | Pwm, Field(discriminator="type")] | None = None
    told_by_a_truth: Annotated[Wet | Dry, Field(discriminator="wet")] | None = None
    told_by_an_alias: PinOfAKind | None = None
    read_as_python: (
        Annotated[PinOfAKind, BeforeValidator(lambda pin: SimpleNamespace(**pin))] | None
    ) = None
    told_by_a_function: (
        Annotated[
            Annotated[Adc, Tag("a_adc")] | Annotated[Pwm, Tag("a_pwm")], Discriminator(kind_of)
        ]
        | None
    ) = None
    kinds_in_a_kind: (
        Annotated[
            Annotated[SlowAdc | FastAdc, Field(discriminator="mode")] | Pwm,
            Field(discriminator="type"),
        ]
        | None
    ) = None
    kinds_in_a_kind_of_bits: (
        Annotated[
            Annotated[SlowAdc | FastAdc, Field(discriminator="mode")] | Pwm,
            Field(discriminator="type"),
            BeforeValidator(of_bits),
        ]
        | None
    ) = None
    listed: list[Pin] = []
    in_a_row: Sequence[Pin] = ()
    in_a_tuple: tuple[Pin, ...] = ()
    paired: tuple[int, Pin] | None = None
    paired_first: tuple[Pin, int] | None = None
    a_pair: Pair | None = None
    ends: Ends | None = None
    named: dict[str, Pin] = {}
    grouped: defaultdict[str, list[Pin]] = defaultdict(list)
    by_any_name: ByAnyName | None = None
    beside_boards: BesideBoards | None = None
    renamed: Pin | None = Field(default=None, alias="under-another-name")
    renamed_twice: Pin | None = Field(
        default=None, validation_alias=AliasChoices("new-name", "old-name", AliasPath("old", "at"))
    )
    first_of_many: Pin | None = Field(default=None, validation_alias=AliasPath("many", 0))
    second_of_many: Pin | None = Field(default=None, validation_alias=AliasPath("many", 1))
    far: Pin | None = Field(default=None, validation_alias=AliasPath("so", "far", 0))
    or_a_number: int | Pin | None = None
    or_several: Pin | list[Pin] | None = None
    or_several_numbered: Numbered | list[Numbered] | None = None
    or_by_name: Pin | dict[str, Pin] | None = None
    or_boards: list[Pin] | list[Board] | list[BoardRecord] | None = None
    or_tagged: int | Annotated[list[Pin], Tag("several pins")] | None = None
    any_but_two: (
        Annotated[list[Pin], Field(max_length=1)] | Annotated[list[Pin], Field(min_length=3)]
    ) = []
    or_a_port: Pin | Port | None = None
    or_a_group: int | Group | None = None
    or_a_row: Row | RowOfPins | None = None
    or_channels: list[Pin] | list[Channels] | None = None
    or_the_board: Pin | Board | None = None
    new_or_old: New.Rack | Old.Rack | int | None = None
    asked_of_another: Annotated[Pin, BeforeValidator(wired)] | None = None
    or_range: (
        Annotated[int | float, Field(ge=0)]
        | Annotated[FloatRange | IntRange, Field(discriminator="type")]
        | None
    ) = None
    or_short: Annotated[Pin, BeforeValidator(of_a_number)] | None = None
    or_a_copy: Annotated[Pin, BeforeValidator(of_a_copy)] | None = None
    or_a_text: Annotated[Pin, BeforeValidator(of_a_text)] | None = None
    or_of_bits: Annotated[Pin, BeforeValidator(of_bits)] | None = None
    or_of_bits_in_place: Annotated[Pin, BeforeValidator(of_bits_in_place)] | None = None
    or_a_number_or_of_bits: int | Annotated[Pin, BeforeValidator(of_bits)] | None = None
    or_of_a_size: Annotated[Pin, BeforeValidator(of_a_size)] | None = None
    or_of_bytes: Annotated[Pin, BeforeValidator(of_bytes)] | None = None
    or_wide: Annotated[Pin, BeforeValidator(lambda pin: {"type": "wide", **pin})] | None = None
    or_a_board: Annotated[Pin, BeforeValidator(of_a_board)] | None = None
    or_a_copied_board: (
        Annotated[Pin, BeforeValidator(lambda pin: of_a_board(deepcopy(pin)))] | None
    ) = None
    folded: Annotated[Pin, BeforeValidator(unfolded)] | None = None
    folded_and_copied: (
        Annotated[Pin, BeforeValidator(lambda pin: unfolded(deepcopy(pin)))] | None
    ) = None
    folded_in_bytes: (
        Annotated[Pin, BeforeValidator(lambda pin: in_bytes(unfolded(pin)))] | None
    ) = None
    flat: Annotated[Pin, BeforeValidator(flattened)] | None = None
    links: Annotated[Link | Pwm, Field(discriminator="type"), BeforeValidator(unfolded)] | None = (
        None
    )
    muxes: Annotated[Mux | Pwm, Field(discriminator="type"), BeforeValidator(of_a_mux)] | None = (
        None
    )
    gpios: (
        Annotated[Gpio | Pwm, Field(discriminator="type"), BeforeValidator(of_a_port)] | None
    ) = None
    banks: (
        Annotated[Bank | Pwm, Field(discriminator="type"), BeforeValidator(of_a_bank)]
        | None
    ) = None
    or_a_bank: (
        Annotated[int | bool, Field(union_mode="left_to_right")]
        | Annotated[Bank, BeforeValidator(of_a_bank)]
        | None
    ) = None
    or_one: OneOrMore | None = None
    or_ranges: Ranges | int | None = None
    or_ranges_or_sizes: (
        Annotated[Ranges | int, Field(union_mode="left_to_right")] | list[Size] | None
    ) = None
    sized: Sized | None = None
    chained: Annotated[Chain | Pwm, Field(discriminator="type")] | None = None
    chained_and_copied: (
        Annotated[Chain | Pwm, Field(discriminator="type"), BeforeValidator(deepcopy)] | None
    ) = None
    wide_or_not: Annotated[WideInIt | Pwm, Field(discriminator="type")] | None = None
    endless: Endless | None = None


PLUGIN = Plugin(name="hw", object_model=Pins)
'''
"""A plugin of one object model, ``Pins``: the kinds of a pin are ``adc``, which has a key of that
very name, and ``pwm``, which has none, and in one place two more."""

DEEP_PLUGIN = '''
"""A plugin whose block holds a pin under twenty keys, one below the other, each of which has its
own name for an alias as well."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from ddd.plugins import Plugin


class Adc(BaseModel):
    type: Literal["adc"]
    size: int


class Pwm(BaseModel):
    type: Literal["pwm"]
    size: int


Held = Annotated[Adc | Pwm, Field(discriminator="type")]
for _ in range(20):
    Held = create_model("Held", __config__=ConfigDict(alias_generator=str), below=(Held, ...))

PLUGIN = Plugin(name="hw", object_model=Held)
'''

MENDING_PLUGIN = '''
"""A plugin that reads a pin in several forms, each under a key of its own: what it refuses is of
the pin it made, and no value that the file has."""

import json
from types import SimpleNamespace
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    model_validator,
)

from ddd.plugins import Plugin


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True, populate_by_name=True)


class Adc(Closed):
    kind: Literal["adc"] = Field(alias="type")
    channel: int = Field(le=15)
    sample_time: int = 1
    name: str = ""
    adc: int | list[int] | dict[str, int] | None = None


class Pwm(Closed):
    kind: Literal["pwm"] = Field(alias="type")
    channel: int = Field(le=15)
    duty_cycle: int = 50
    name: str = ""
    adc: Any = None


Pin = Annotated[Adc | Pwm, Field(discriminator="kind")]


def mended(value: Any) -> Any:
    """As an older file may have it: ``sample-time`` for ``sample_time``, ``3 us`` for 3, ``ADC``
    for ``adc``, ``none`` for ``null``, and a comment anywhere."""
    if isinstance(value, dict):
        kept = {key: held for key, held in value.items() if key != "comment"}
        return {key.replace("-", "_"): mended(held) for key, held in kept.items()}
    if isinstance(value, list):
        return [mended(held) for held in value]
    if isinstance(value, str):
        text = value.lower().replace("none", "null").removesuffix(" us")
        return json.loads(text) if text != value.lower() else text
    return value


def unfolded(pin: Any) -> Any:
    """``{"adc": {"channel": 3}}``, or ``{"adc": "AN3"}`` for short. A number is the time alone."""
    ((kind, held),) = pin.items()
    if isinstance(held, str):
        return {"type": kind, "channel": int(held.removeprefix("AN"))}
    if isinstance(held, int):
        return {"type": kind, "sample_time": held}
    return {"type": kind, **mended(held or {})}


def flattened(pin: Any) -> Any:
    """``{"type": "adc", "adc": {"channel": 3}}``: what only one of the kind has is under it."""
    pin = mended(pin)
    return {**pin.pop(pin["type"]), **pin}


def from_one(pin: Any) -> Any:
    """The first channel is 1 in the file."""
    return {**pin, "channel": pin["channel"] - 1}


def read_back(pin: Any) -> Any:
    """What a pwm is read back by, its ``adc``, was under the name of its kind. An array is handed
    on as python has those that nobody changes."""
    return {
        "adc" if key == pin["type"] else key: tuple(held) if isinstance(held, list) else held
        for key, held in pin.items()
    }


class FlatAdc(Adc):
    """One that flattens its own pins."""

    _flat = model_validator(mode="before")(flattened)


class FlatPwm(Pwm):
    _flat = model_validator(mode="before")(flattened)


class SlowAdc(FlatAdc):
    mode: Literal["slow"]


class FastAdc(FlatAdc):
    mode: Literal["fast"]


FlatPin = Annotated[
    Annotated[SlowAdc | FastAdc, Field(discriminator="mode")] | FlatPwm,
    Field(discriminator="kind"),
]


def flattened_in_place(pin: Any) -> Any:
    """The very pin that it was given, in which nothing is left under its kind."""
    pin.update(pin.pop(pin["type"], {}))
    return pin


class Listed(list):
    """As the arrays of a library are, which answer neither yes nor no when they are compared."""

    def __eq__(self, other: object) -> bool:
        raise ValueError("equal in some places")


def listed(pin: Any) -> Any:
    pin["adc"] = Listed(pin["adc"])
    return pin


def gathered(pin: Any) -> Any:
    """What every pin has beside its kind, and under it what one of the kind has."""
    pin = mended(pin)
    kind = next(key for key, held in pin.items() if isinstance(held, dict))
    return {"type": kind, **pin.pop(kind), **pin}


def with_a_kind(pin: Any) -> Any:
    """A pin with an ``adc`` is one."""
    return {"type": "adc" if "adc" in pin else "pwm", **pin}


class OldInput(BaseModel):
    channel: int


class OldAdc(BaseModel):
    type: str = "slow"
    channel: int
    input: OldInput | None = None

    @model_validator(mode="after")
    def _slow(self) -> "OldAdc":
        if self.type != "slow":
            raise ValueError("an old adc is slow")
        return self


class Spare(Closed):
    kind: Literal["spare"] = Field(alias="type")
    channel: int

    @model_validator(mode="after")
    def _without_a_pin(self) -> "Spare":
        raise ValueError("a spare channel has no pin")


class CheckedAdc(Closed):
    kind: Literal["adc"] = Field(alias="type")
    adc: dict[str, Any]

    @model_validator(mode="after")
    def _known(self) -> "CheckedAdc":
        OldInput.model_validate(self.adc)
        return self


class Old(BaseModel):
    adc: OldAdc


def known_before(pin: Any) -> Any:
    """An older model is asked about the pin first."""
    Old.model_validate(mended(pin))
    return pin


class AnAdc(Closed):
    adc: Any
    channel: int
    sample_time: int = 1

    @model_validator(mode="before")
    @classmethod
    def _mended(cls, pin: Any) -> Any:
        return mended(pin)


class APwm(Closed):
    pwm: Any
    channel: int


class Input(Closed):
    channel: int
    gain: int = Field(ge=1)
    note: str = ""


class Net(Closed):
    adc: Input
    gain: int = 1


class Rc(Closed):
    type: Literal["rc"]
    gain: int = Field(ge=1)


class Group(Closed):
    type: Literal["group"]
    gain: int = 1
    pins: list[Annotated["Rc | Group", Field(discriminator="type"), BeforeValidator(gathered)]]


class Pins(Closed):
    folded: Annotated[Pin, BeforeValidator(unfolded)] | None = None
    folded_and_told_by_a_function: (
        Annotated[
            Annotated[Adc, Tag("adc")] | Annotated[Pwm, Tag("pwm")],
            Discriminator(lambda pin: pin["type"]),
            BeforeValidator(unfolded),
        ]
        | None
    ) = None
    flat: Annotated[Pin, BeforeValidator(flattened)] | None = None
    flat_from_one: (
        Annotated[Pin, BeforeValidator(lambda pin: from_one(flattened(pin)))] | None
    ) = None
    flat_by_itself: Annotated[FlatAdc | FlatPwm, Field(discriminator="kind")] | None = None
    flat_by_the_kind_in_it: FlatPin | None = None
    flat_in_place: Annotated[Pin, BeforeValidator(flattened_in_place)] | None = None
    listed_in_place: Annotated[Pin, BeforeValidator(listed)] | None = None
    from_under_it: (
        Annotated[
            Annotated[Input, BeforeValidator(lambda pin: pin["adc"]), Tag("adc")]
            | Annotated[Input, BeforeValidator(lambda pin: pin["pwm"]), Tag("pwm")],
            Discriminator(lambda pin: next(iter(pin))),
        ]
        | None
    ) = None
    or_spare: (
        Annotated[Adc | Spare, Field(discriminator="kind"), BeforeValidator(unfolded)] | None
    ) = None
    checked: Annotated[CheckedAdc | Pwm, Field(discriminator="kind")] | None = None
    as_python: (
        Annotated[Pin, BeforeValidator(lambda pin: SimpleNamespace(**unfolded(pin)))] | None
    ) = None
    flat_as_python: (
        Annotated[Pin, BeforeValidator(lambda pin: SimpleNamespace(**flattened(pin)))] | None
    ) = None
    inferred_as_python: (
        Annotated[Pin, BeforeValidator(lambda pin: SimpleNamespace(**with_a_kind(pin)))] | None
    ) = None
    or_a_number: int | Annotated[Pin, BeforeValidator(unfolded)] | None = None
    or_a_number_or_flat: int | Annotated[Pin, BeforeValidator(flattened)] | None = None
    or_a_number_or_flat_by_the_kind_in_it: int | FlatPin | None = None
    or_a_number_or_from_one: (
        int | Annotated[Pin, BeforeValidator(lambda pin: from_one(with_a_kind(pin)))] | None
    ) = None
    beside: Annotated[Pin, BeforeValidator(gathered)] | None = None
    stated: Annotated[Pin, BeforeValidator(mended)] | None = None
    renamed: Annotated[Pin, BeforeValidator(read_back)] | None = None
    inferred: Annotated[Pin, BeforeValidator(with_a_kind)] | None = None
    inferred_from_one: (
        Annotated[Pin, BeforeValidator(lambda pin: from_one(with_a_kind(pin)))] | None
    ) = None
    inferred_and_mended: (
        Annotated[Pin, BeforeValidator(lambda pin: with_a_kind(mended(pin)))] | None
    ) = None
    asked: Annotated[Pin, BeforeValidator(known_before)] | None = None
    by_a_function: (
        Annotated[
            Annotated[AnAdc, Tag("adc")] | Annotated[APwm, Tag("pwm")],
            Discriminator(lambda pin: "adc" if "adc" in pin else "pwm"),
        ]
        | None
    ) = None
    or_nets: list[Pin] | list[Net] | None = None
    nested: (
        Annotated[Rc | Group, Field(discriminator="type"), BeforeValidator(gathered)] | None
    ) = None


PLUGIN = Plugin(name="hw", object_model=Pins)
'''

ADC: Final = {"type": "adc", "adc": "three", "size": "big"}
"""A pin of the kind ``adc`` with a mistake in the key of that name and one in another."""

PWM: Final = {"type": "pwm", "size": "big"}
"""A pin of the kind ``pwm``, which has no key of that name, with a mistake in one."""

RIGHT: Final = {"type": "pwm", "size": 1}
"""A pin with no mistake."""

NO_WHOLE_NUMBER: Final = "Input should be a valid integer, unable to parse string as an integer"
"""What is said of a text where a whole number is wanted."""

NO_FRACTION: Final = "Input should be a valid integer, got a number with a fractional part"
"""What is said of a number that is none."""

ONE_OF_SEVERAL: Final[dict[str, tuple[dict[str, Any], dict[str, Any], str]]] = {
    **{
        key: ({key: ADC}, {key: PWM}, key)
        for key in (
            "models",
            "dataclasses",
            "typed_dicts",
            "letting_keys_pass",
            "copied",
            "told_by_an_alias",
            "told_by_a_function",
            "or_a_number",
            "or_several",
            "under-another-name",
            "new-name",
            "old-name",
        )
    },
    **{
        key: ({key: {**ADC, "type": 1}}, {key: {**PWM, "type": 2}}, key)
        for key in ("numbered", "or_several_numbered")
    },
    "kinds_in_a_kind": (
        {"kinds_in_a_kind": {**ADC, "mode": "fast"}},
        {"kinds_in_a_kind": PWM},
        "kinds_in_a_kind",
    ),
    "listed": ({"listed": [ADC]}, {"listed": [PWM]}, "listed[0]"),
    "in_a_row": ({"in_a_row": [ADC]}, {"in_a_row": [PWM]}, "in_a_row[0]"),
    "in_a_tuple": ({"in_a_tuple": [RIGHT, ADC]}, {"in_a_tuple": [RIGHT, PWM]}, "in_a_tuple[1]"),
    "one_of_several": ({"or_several": [ADC]}, {"or_several": [PWM]}, "or_several[0]"),
    "or_tagged": ({"or_tagged": [ADC]}, {"or_tagged": [PWM]}, "or_tagged[0]"),
    "paired": ({"paired": [7, ADC]}, {"paired": [7, PWM]}, "paired[1]"),
    "paired_first": ({"paired_first": [ADC, 7]}, {"paired_first": [PWM, 7]}, "paired_first[0]"),
    "a_pair": ({"a_pair": [RIGHT, ADC]}, {"a_pair": [RIGHT, PWM]}, "a_pair[1]"),
    "a_pair_by_name": (
        {"a_pair": {"left": RIGHT, "right": ADC}},
        {"a_pair": {"left": RIGHT, "right": PWM}},
        "a_pair.right",
    ),
    "a_pair_by_alias": (
        {"ends": {"first": RIGHT, "last": ADC}},
        {"ends": {"first": RIGHT, "last": PWM}},
        "ends.last",
    ),
    "first_of_many": ({"many": [ADC]}, {"many": [PWM]}, "many[0]"),
    "second_of_many": ({"many": [RIGHT, ADC]}, {"many": [RIGHT, PWM]}, "many[1]"),
    "a_long_way": ({"so": {"far": [ADC]}}, {"so": {"far": [PWM]}}, "so.far[0]"),
    "one_way_of_several": ({"old": {"at": ADC}}, {"old": {"at": PWM}}, "old.at"),
    "named": ({"named": {"adc": ADC}}, {"named": {"pwm": PWM}}, "named.{}"),
    "grouped": ({"grouped": {"adc": [ADC]}}, {"grouped": {"pwm": [PWM]}}, "grouped.{}[0]"),
    "by_any_name": (
        {"by_any_name": {"adc": ADC}},
        {"by_any_name": {"pwm": PWM}},
        "by_any_name.{}",
    ),
    "beside_boards": (
        {"beside_boards": {"pin": ADC, "a": {"adc": {"size": 1}}}},
        {"beside_boards": {"pin": PWM}},
        "beside_boards.pin",
    ),
    "in_itself": (
        {"models": {"type": "group", "below": [{"type": "group", "below": [ADC]}]}},
        {"models": {"type": "group", "below": [{"type": "group", "below": [PWM]}]}},
        "models.below[0].below[0]",
    ),
}
"""A block of :data:`KINDS_PLUGIN` with :data:`ADC` in it and one with :data:`PWM`, by the way the
kinds are built, told apart or held, and where in the block the pin is: the name ``named`` holds
it under is that of its kind."""


class TestThePlaceHasNoKindOfAPluginS:
    """Where a plugin's model holds an object of one of several kinds, pydantic names the kind on
    the way to whatever it refuses of the object, as it does of a kind of DDD's own. The finding is
    at the key of the file, which has no such step: not under the kind's name, and not at a key of
    the object that is spelled alike, where the object's findings fell together as one."""

    @staticmethod
    def refused(tree: Path, block: dict[str, Any], plugin: str = KINDS_PLUGIN) -> list[str]:
        """What loading a project whose one variable states ``block`` of the plugin reports, each
        finding by its place in the block."""
        write_plugin(tree / "tools", "pins.py", plugin)
        files = {
            "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/pins.py"]),
            "a.ddd.json": component("A", declare("local", "X", extensions={"hw": block})),
        }
        return [line.removeprefix(f"{DEFINITION}.extensions.hw.") for line in refused(tree, files)]

    @pytest.mark.parametrize("way", ONE_OF_SEVERAL)
    def test_two_mistakes_beside_a_key_named_like_the_kind_are_two(
        self, tree: Path, way: str
    ) -> None:
        block, _, at = ONE_OF_SEVERAL[way]
        said = self.refused(tree, block)
        assert said == [
            f'{at.format("adc")}.adc: {NO_WHOLE_NUMBER} (got: "three")',
            f'{at.format("adc")}.size: {NO_WHOLE_NUMBER} (got: "big")',
        ], said

    @pytest.mark.parametrize("way", ONE_OF_SEVERAL)
    def test_a_mistake_is_at_its_key_and_not_under_the_kind(self, tree: Path, way: str) -> None:
        _, block, at = ONE_OF_SEVERAL[way]
        said = self.refused(tree, block)
        assert said == [f'{at.format("pwm")}.size: {NO_WHOLE_NUMBER} (got: "big")'], said

    @pytest.mark.parametrize(
        ("way", "unknown"),
        [
            ("models", "Extra inputs are not permitted"),
            ("dataclasses", "Unexpected keyword argument"),
        ],
    )
    def test_a_key_that_is_right_is_told_of_nothing(
        self, tree: Path, way: str, unknown: str
    ) -> None:
        """An ``adc`` that holds what it should, beside a missing key and an unknown one."""
        said = self.refused(tree, {way: {"type": "adc", "adc": 3, "odd": 1}})
        assert sorted(said) == [f"{way}.odd: {unknown} (got: 1)", f"{way}.size: Field required"]

    @pytest.mark.parametrize(
        ("block", "said"),
        [
            ({"told_by_an_alias": {}}, "told_by_an_alias.type: Field required"),
            ({"read_as_python": {}}, "read_as_python.type: Field required"),
            (
                {"told_by_an_alias": {"type": "dac"}},
                "told_by_an_alias.type: Input should be 'adc' or 'pwm' (got: \"dac\")",
            ),
            (
                {"told_by_an_alias": {"kind": "dac"}},
                "told_by_an_alias.kind: Input should be 'adc' or 'pwm' (got: \"dac\")",
            ),
        ],
        ids=["none", "none-of-an-object-of-python", "one-there-is-not", "by-the-name-in-the-code"],
    )
    def test_a_kind_is_refused_at_the_key_of_the_file(
        self, tree: Path, block: dict[str, Any], said: str
    ) -> None:
        """And not at the name that the plugin's code has for the key, unless the pin has that."""
        assert self.refused(tree, block) == [said]

    @pytest.mark.parametrize(
        ("block", "at"),
        [
            ({"told_by_null": {"type": None, "size": "big"}}, "told_by_null"),
            (
                {"told_by_null": {"type": "group", "below": [{"type": "pwm", "size": "big"}]}},
                "told_by_null.below[0]",
            ),
            ({"told_by_a_none": {"type": "None", "size": "big"}}, "told_by_a_none"),
            ({"told_by_a_truth": {"wet": False, "size": "big"}}, "told_by_a_truth"),
        ],
        ids=["null", "one-beside-it", "a-text-that-reads-like-it", "false"],
    )
    def test_a_kind_that_is_no_name_is_no_step_either(
        self, tree: Path, block: dict[str, Any], at: str
    ) -> None:
        """pydantic writes a ``null`` as python has it, and a ``false`` as the index 0."""
        assert self.refused(tree, block) == [f'{at}.size: {NO_WHOLE_NUMBER} (got: "big")']

    def test_a_rule_over_a_whole_pin_is_told_of_the_pin(self, tree: Path) -> None:
        """And not of the key in it that is named like its kind."""
        said = self.refused(tree, {"models": {"type": "checked", "checked": 3}})
        assert said == [
            'models: a checked pin is no pin (got: {"type": "checked", "checked": 3})'
        ], said

    def test_a_rule_over_a_whole_pin_is_told_beside_what_another_type_refuses(
        self, tree: Path
    ) -> None:
        """A pin whose keys are all right, where there may be pins by name as well: what refuses
        its keys is that they are no pins, and that is not what the rule says."""
        said = self.refused(tree, {"or_by_name": {"type": "checked", "checked": 3}})
        assert said == [
            'or_by_name: a checked pin is no pin (got: {"type": "checked", "checked": 3})',
            'or_by_name.type: Input should be an object (got: "checked")',
            "or_by_name.checked: Input should be an object (got: 3)",
        ], said

    @pytest.mark.parametrize(
        ("pin", "said"),
        [
            (
                PWM,
                [
                    f'or_by_name.size: {NO_WHOLE_NUMBER} (got: "big")',
                    'or_by_name.type: Input should be an object (got: "pwm")',
                    'or_by_name.size: Input should be an object (got: "big")',
                ],
            ),
            (
                {**RIGHT, "odd": 1},
                [
                    "or_by_name.odd: Extra inputs are not permitted (got: 1)",
                    'or_by_name.type: Input should be an object (got: "pwm")',
                    "or_by_name.size: Input should be an object (got: 1)",
                    "or_by_name.odd: Input should be an object (got: 1)",
                ],
            ),
            (
                {"type": "pwm", "size": {"bits": 12}},
                [
                    'or_by_name.size: Input should be a valid integer (got: {"bits": 12})',
                    'or_by_name.type: Input should be an object (got: "pwm")',
                    "or_by_name.size.type: Field required",
                ],
            ),
        ],
        ids=["a-value", "a-key-it-has-not", "an-object"],
    )
    def test_what_a_pin_is_refused_for_is_told_beside_what_another_type_refuses(
        self, tree: Path, pin: dict[str, Any], said: list[str]
    ) -> None:
        """One pin, or pins by name: what is wrong with the pin is told, whatever is wrong with the
        same keys as pins of that name."""
        assert self.refused(tree, {"or_by_name": pin}) == said

    @pytest.mark.parametrize(
        ("block", "said"),
        [
            (
                {"or_a_port": ADC},
                [
                    f'or_a_port.adc: {NO_WHOLE_NUMBER} (got: "three")',
                    f'or_a_port.size: {NO_WHOLE_NUMBER} (got: "big")',
                    "or_a_port.way: Field required",
                ],
            ),
            (
                {"or_boards": [PWM]},
                [
                    f'or_boards[0].size: {NO_WHOLE_NUMBER} (got: "big")',
                    "or_boards[0].adc: Field required",
                    'or_boards[0].type: Extra inputs are not permitted (got: "pwm")',
                    'or_boards[0].size: Extra inputs are not permitted (got: "big")',
                ],
            ),
            (
                {"or_boards": [ADC]},
                [
                    f'or_boards[0].adc: {NO_WHOLE_NUMBER} (got: "three")',
                    f'or_boards[0].size: {NO_WHOLE_NUMBER} (got: "big")',
                    'or_boards[0].adc: Input should be an object (got: "three")',
                    'or_boards[0].type: Extra inputs are not permitted (got: "adc")',
                    'or_boards[0].size: Extra inputs are not permitted (got: "big")',
                ],
            ),
            (
                {"or_a_group": {"type": "group", "below": [PWM]}},
                [f'or_a_group.Group.below[0].size: {NO_WHOLE_NUMBER} (got: "big")'],
            ),
            (
                {"or_a_row": {"pins": [{"type": "adc", "adc": {"size": 1}}]}},
                [
                    'or_a_row.Row.pins[0].type: Extra inputs are not permitted (got: "adc")',
                    "or_a_row.RowOfPins.pins[0].adc: "
                    'Input should be a valid integer (got: {"size": 1})',
                    "or_a_row.RowOfPins.pins[0].size: Field required",
                ],
            ),
        ],
        ids=[
            "of-other-kinds",
            "of-no-kind",
            "of-no-kind-with-a-key-named-like-one",
            "under-the-name-of-a-class",
            "under-a-name-that-begins-with-another",
        ],
    )
    def test_a_kind_goes_where_the_value_may_be_of_another_type(
        self, tree: Path, block: dict[str, Any], said: list[str]
    ) -> None:
        """What each type refuses is told, as it was at two places. The name of a class stays, as it
        does wherever a value may be of several types."""
        assert self.refused(tree, block) == said

    def test_what_two_types_refuse_in_the_same_words_is_told_once(self, tree: Path) -> None:
        """The ``odd`` that neither a pin nor a port has."""
        said = self.refused(tree, {"or_a_port": {**RIGHT, "way": "in", "odd": 1}})
        assert said == [
            'or_a_port.way: Extra inputs are not permitted (got: "in")',
            "or_a_port.odd: Extra inputs are not permitted (got: 1)",
            'or_a_port.type: Extra inputs are not permitted (got: "pwm")',
            "or_a_port.size: Extra inputs are not permitted (got: 1)",
        ], said

    @pytest.mark.parametrize(
        ("block", "said"),
        [
            ({"or_short": {"adc": "three"}}, f'or_short.adc: {NO_WHOLE_NUMBER} (got: "three")'),
            (
                {"or_short": {"adc": None}},
                "or_short.adc: Input should be a valid integer (got: null)",
            ),
            ({"or_short": {"size": 1}}, "or_short.adc: Field required"),
            (
                {"or_a_board": {"adc": {"size": "big"}}},
                f'or_a_board.adc.size: {NO_WHOLE_NUMBER} (got: "big")',
            ),
            ({"or_a_board": {"adc": {}}}, "or_a_board.adc.size: Field required"),
            (
                {"or_a_copy": {"adc": [3]}},
                "or_a_copy.adc: Input should be a valid integer (got: [3])",
            ),
            ({"or_a_text": {"adc": "ANx"}}, f'or_a_text.adc: {NO_WHOLE_NUMBER} (got: "x")'),
        ],
        ids=[
            "wrong",
            "null",
            "missing",
            "wrong-under-it",
            "missing-under-it",
            "of-a-copy",
            "of-a-part-of-it",
        ],
    )
    def test_a_key_that_a_validator_refuses_by_itself_is_no_kind(
        self, tree: Path, block: dict[str, Any], said: str
    ) -> None:
        """What makes a pin of a short form has refused the ``adc`` in it, before there is a pin of
        any kind."""
        assert self.refused(tree, block) == [said]

    @pytest.mark.parametrize(
        ("pin", "said"),
        [
            (
                {"adc": {"adc": "three", "size": "big"}},
                [
                    f'folded.adc.adc: {NO_WHOLE_NUMBER} (got: "three")',
                    f'folded.adc.size: {NO_WHOLE_NUMBER} (got: "big")',
                ],
            ),
            (
                {"pwm": {"size": 1, "odd": None}},
                ["folded.pwm.odd: Extra inputs are not permitted (got: null)"],
            ),
            ({"pwm": {}}, ["folded.pwm.size: Field required"]),
            ({"adc": {"size": 1}}, ["folded.adc.adc: Field required"]),
            (
                {"checked": {"checked": 1}},
                [
                    "folded.checked: a checked pin is no pin "
                    '(got: {"type": "checked", "checked": 1})'
                ],
            ),
            (
                {"group": {"below": [{"type": "pwm", "size": "big"}]}},
                [f'folded.group.below[0].size: {NO_WHOLE_NUMBER} (got: "big")'],
            ),
            (
                {"group": {"below": [], "folded": {"pwm": {}}}},
                ["folded.group.folded.pwm.size: Field required"],
            ),
        ],
        ids=["wrong", "unknown", "missing", "missing-too", "rule", "pin-in-it", "folded-in-it"],
    )
    def test_a_kind_that_the_file_has_for_a_key_stays(
        self, tree: Path, pin: dict[str, Any], said: list[str]
    ) -> None:
        """The plugin makes a pin of what is under the name of its kind, and that is where the file
        has what is wrong with it."""
        assert self.refused(tree, {"folded": pin}) == said

    @pytest.mark.parametrize(
        ("block", "said"),
        [
            ({"folded": {"adc": {"sample-time": 3}}}, "folded.adc.channel: Field required"),
            (
                {"folded": {"adc": {"channel": 3, "sample-time": []}}},
                "folded.adc.sample_time: Input should be a valid integer (got: [])",
            ),
            (
                {"folded": {"adc": "AN99"}},
                "folded.adc: Input should be less than or equal to 15 (got: 99)",
            ),
            ({"folded": {"adc": {"adc": {"channel": 3}}}}, "folded.adc.channel: Field required"),
            (
                {"folded_and_told_by_a_function": {"adc": {"sample_time": 3}}},
                "folded_and_told_by_a_function.adc.channel: Field required",
            ),
            (
                {"flat": {"type": "adc", "name": "fan", "adc": {"sample_time": 3}}},
                "flat.adc.channel: Field required",
            ),
            (
                {"flat": {"type": "adc", "adc": {"adc": {"channel": 3}}}},
                "flat.adc.channel: Field required",
            ),
            (
                {"flat": {"type": "adc", "adc": {"channel": 99}}},
                "flat.adc.channel: Input should be less than or equal to 15 (got: 99)",
            ),
            (
                {"flat": {"type": "adc", "adc": {"channel": [3]}}},
                "flat.adc.channel: Input should be a valid integer (got: [3])",
            ),
            (
                {"flat": {"type": "adc", "adc": {"channel": {"low": 3}}}},
                'flat.adc.channel: Input should be a valid integer (got: {"low": 3})',
            ),
            (
                {"flat": {"type": "adc", "adc": {"channel": {"low": 3, "comment": "spare"}}}},
                'flat.adc.channel: Input should be a valid integer (got: {"low": 3})',
            ),
            (
                {"flat": {"type": "pwm", "pwm": {"channel": 3, "pwm": "3 us"}}},
                "flat.pwm.pwm: Extra inputs are not permitted (got: 3)",
            ),
            (
                {"or_a_number_or_flat": {"type": "pwm", "pwm": {"channel": 3, "pwm": "3 us"}}},
                "or_a_number_or_flat.pwm.pwm: Extra inputs are not permitted (got: 3)",
            ),
            (
                {"or_a_number_or_flat": {"type": "adc", "adc": {"comment": "spare"}}},
                "or_a_number_or_flat.adc.channel: Field required",
            ),
            (
                {
                    "or_a_number_or_flat_by_the_kind_in_it": {
                        "type": "adc",
                        "mode": "slow",
                        "adc": {},
                    }
                },
                "or_a_number_or_flat_by_the_kind_in_it.adc.channel: Field required",
            ),
            ({"as_python": {"adc": {"sample_time": 3}}}, "as_python.adc.channel: Field required"),
            (
                {"flat_as_python": {"type": "adc", "adc": {"sample_time": 3}}},
                "flat_as_python.adc.channel: Field required",
            ),
            (
                {"or_a_number": {"adc": {"channel": "X"}}},
                f'or_a_number.adc.channel: {NO_WHOLE_NUMBER} (got: "x")',
            ),
            (
                {"beside": {"name": "adc", "adc": {"comment": "spare"}}},
                "beside.adc.channel: Field required",
            ),
            (
                {"flat": {"type": "adc", "sample_time": 20, "adc": {"channel": "20 us"}}},
                "flat.adc.channel: Input should be less than or equal to 15 (got: 20)",
            ),
            (
                {"flat": {"type": "adc", "name": "fan", "adc": {"channel": "FAN"}}},
                f'flat.adc.channel: {NO_WHOLE_NUMBER} (got: "fan")',
            ),
            (
                {"flat_from_one": {"type": "pwm", "duty_cycle": 98, "pwm": {"channel": 99}}},
                "flat_from_one.pwm.channel: Input should be less than or equal to 15 (got: 98)",
            ),
            (
                {"flat_by_itself": {"type": "adc", "adc": {"sample_time": 3}}},
                "flat_by_itself.adc.channel: Field required",
            ),
            (
                {"flat_by_the_kind_in_it": {"type": "adc", "mode": "slow", "adc": {}}},
                "flat_by_the_kind_in_it.adc.channel: Field required",
            ),
            (
                {
                    "flat_by_the_kind_in_it": {
                        "type": "adc",
                        "mode": "slow",
                        "adc": {"channel": 3, "slow": "3 us"},
                    }
                },
                "flat_by_the_kind_in_it.adc.slow: Extra inputs are not permitted (got: 3)",
            ),
            (
                {"flat_by_the_kind_in_it": {"type": "adc", "mode": "slow", "adc": {"adc": 3}}},
                "flat_by_the_kind_in_it.adc.channel: Field required",
            ),
            (
                {"from_under_it": {"adc": {"channel": "X", "gain": 1}}},
                f'from_under_it.adc.channel: {NO_WHOLE_NUMBER} (got: "X")',
            ),
            (
                {"checked": {"type": "adc", "adc": {"channel": "X"}}},
                f'checked.adc.channel: {NO_WHOLE_NUMBER} (got: "X")',
            ),
            (
                {"flat_in_place": {"type": "adc", "adc": {"sample_time": 3}}},
                "flat_in_place.adc.channel: Field required",
            ),
            (
                {"flat_in_place": {"type": "adc", "adc": {"channel": "X"}}},
                f'flat_in_place.adc.channel: {NO_WHOLE_NUMBER} (got: "X")',
            ),
        ],
        ids=[
            "missing",
            "wrong",
            "short",
            "with-a-key-of-its-name-in-it",
            "told-by-a-function",
            "beside-the-kind",
            "beside-the-kind-with-a-key-of-its-name-in-it",
            "as-it-is-beside-the-kind",
            "an-array-beside-the-kind",
            "an-object-beside-the-kind",
            "an-object-with-a-comment-beside-the-kind",
            "an-unknown-key-of-its-name-beside-the-kind",
            "an-unknown-key-of-its-name-of-a-pin-or-a-number",
            "a-comment-alone-in-a-pin-or-a-number",
            "nothing-in-a-pin-of-two-kinds-or-a-number",
            "of-python",
            "of-python-beside-the-kind",
            "or-a-number",
            "beside-a-name-like-it",
            "beside-the-same-number",
            "beside-a-text-like-it",
            "worked-out-beside-the-same-number",
            "read-by-the-kind",
            "read-by-a-kind-of-the-kind",
            "an-unknown-key-of-the-name-of-the-kind-of-the-kind",
            "read-by-a-kind-of-the-kind-with-a-key-of-its-name-in-it",
            "read-from-under-the-kind",
            "asked-of-another-model-by-the-kind",
            "taken-out-of-the-pin",
            "taken-out-of-the-pin-and-wrong",
        ],
    )
    def test_a_kind_that_the_file_has_for_a_key_stays_whatever_the_plugin_mends_in_the_pin(
        self, tree: Path, block: dict[str, Any], said: str
    ) -> None:
        """No object that the plugin hands on is one of the file's, and few values in it are."""
        assert self.refused(tree, block, MENDING_PLUGIN) == [said]

    @pytest.mark.parametrize(
        ("way", "pin"),
        [
            ("folded", {"adc": 3}),
            ("folded", {"adc": None}),
            ("stated", {"type": "adc", "adc": [3]}),
            ("renamed", {"type": "pwm", "pwm": 3}),
            ("renamed", {"type": "pwm", "pwm": [3]}),
            ("renamed", {"type": "pwm", "pwm": {"channel": 3}}),
        ],
        ids=[
            "a-number-for-short",
            "a-null-for-short",
            "an-array",
            "a-number-under-another-name",
            "an-array-under-another-name",
            "an-object-under-another-name",
        ],
    )
    def test_a_key_is_missing_from_the_pin_where_no_pin_is_under_its_kind(
        self, tree: Path, way: str, pin: dict[str, Any]
    ) -> None:
        """What is there is another thing than a pin, or is itself in the pin that lacks the key."""
        said = self.refused(tree, {way: pin}, MENDING_PLUGIN)
        assert said == [f"{way}.channel: Field required"], said

    def test_a_rule_over_a_pin_is_told_of_the_pin_where_no_pin_is_under_its_kind(
        self, tree: Path
    ) -> None:
        """As a key is that the pin lacks."""
        said = self.refused(tree, {"or_spare": {"spare": "AN3"}}, MENDING_PLUGIN)
        assert said == [
            'or_spare: a spare channel has no pin (got: {"type": "spare", "channel": 3})'
        ], said

    def test_a_block_is_told_as_the_file_has_it_whatever_the_plugin_puts_into_it(
        self, tree: Path
    ) -> None:
        """Such as an object that is not to be compared with what the file has there."""
        block = {
            "listed_in_place": {"type": "adc", "adc": [3]},
            "flat_in_place": {"type": "adc", "adc": {"sample_time": 3}},
        }
        said = self.refused(tree, block, MENDING_PLUGIN)
        assert said == [
            "flat_in_place.adc.channel: Field required",
            "listed_in_place.channel: Field required",
        ]

    @pytest.mark.parametrize(
        ("way", "pin"),
        [
            ("stated", {"type": "adc", "adc": {"channel": 3}}),
            ("stated", {"type": "ADC", "adc": {"channel": 3}}),
            ("stated", {"kind": "ADC", "adc": {"channel": 3}}),
            ("inferred", {"adc": {"channel": 3}}),
            ("inferred_and_mended", {"adc": [3]}),
            ("inferred_and_mended", {"adc": {"adc": 3}}),
            ("inferred", {"name": "fan"}),
            ("inferred_as_python", {"adc": {"channel": 3}}),
            ("by_a_function", {"adc": {"channel": 3}}),
        ],
        ids=[
            "by-its-name",
            "by-a-name-that-is-mended",
            "by-the-name-of-the-key-in-the-code",
            "by-the-key-that-is-named-like-it",
            "by-that-key-in-a-copy",
            "by-that-key-with-another-in-it",
            "for-want-of-that-key",
            "by-that-key-of-an-object-of-python",
            "to-a-function",
        ],
    )
    def test_a_kind_that_a_pin_has_is_no_key_whatever_the_plugin_mends_in_the_pin(
        self, tree: Path, way: str, pin: dict[str, Any]
    ) -> None:
        """What lacks a key is the pin, and not what its ``adc`` holds."""
        said = self.refused(tree, {way: pin}, MENDING_PLUGIN)
        assert said == [f"{way}.channel: Field required"], said

    def test_a_key_that_the_plugin_renames_is_one_of_the_pin_that_it_is_in(
        self, tree: Path
    ) -> None:
        """The file has neither the key by that name nor one named like the kind."""
        pin = {"channel": 3, "duty-cycle": "X"}
        said = self.refused(tree, {"inferred_and_mended": pin}, MENDING_PLUGIN)
        assert said == [f'inferred_and_mended.duty_cycle: {NO_WHOLE_NUMBER} (got: "x")'], said

    def test_a_key_that_the_plugin_renames_is_none_of_a_text_that_it_has_left(
        self, tree: Path
    ) -> None:
        """Under the name of the kind, whose model refuses that as a key it does not know."""
        pin = {"type": "pwm", "channel": 3, "pwm": "fast", "duty-cycle": "X"}
        said = self.refused(tree, {"stated": pin}, MENDING_PLUGIN)
        assert said == [
            f'stated.duty_cycle: {NO_WHOLE_NUMBER} (got: "x")',
            'stated.pwm: Extra inputs are not permitted (got: "fast")',
        ], said

    def test_a_key_that_is_the_kind_as_well_is_there_once(self, tree: Path) -> None:
        """The plugin has the kind from the key, so that both are on the way to what is under it."""
        pin = {"channel": 3, "adc": {"channel": "big"}}
        said = self.refused(tree, {"inferred": pin}, MENDING_PLUGIN)
        assert said == [f'inferred.adc.channel: {NO_WHOLE_NUMBER} (got: "big")'], said

    @pytest.mark.parametrize(
        ("way", "pin", "said"),
        [
            ("stated", {"type": "ADC", "channel": "X"}, f'{NO_WHOLE_NUMBER} (got: "x")'),
            (
                "stated",
                {"type": "adc", "channel": "99 us"},
                "Input should be less than or equal to 15 (got: 99)",
            ),
            ("by_a_function", {"channel": "X"}, f'{NO_WHOLE_NUMBER} (got: "x")'),
        ],
        ids=["stated", "a-number-in-a-text", "by-a-function"],
    )
    def test_a_key_at_both_places_is_the_one_of_a_pin_that_has_its_kind(
        self, tree: Path, way: str, pin: dict[str, Any], said: str
    ) -> None:
        """Where the plugin has mended the value, so that it is at neither. There is a number at the
        other."""
        told = self.refused(tree, {way: {**pin, "adc": {"channel": 3}}}, MENDING_PLUGIN)
        assert told == [f"{way}.channel: {said}"], told

    @pytest.mark.parametrize(
        ("own", "other", "said"),
        [
            ("2.5 us", 1.5, [f"{NO_FRACTION} (got: 2.5)", f"{NO_FRACTION} (got: 1.5)"]),
            (
                {"least": 3, "comment": "free"},
                "AN3",
                [
                    'Input should be a valid integer (got: {"least": 3})',
                    f'{NO_WHOLE_NUMBER} (got: "an3")',
                ],
            ),
        ],
        ids=["a-fraction-in-a-text", "an-object-with-a-comment"],
    )
    def test_a_key_that_is_wrong_at_both_places_is_refused_at_each(
        self, tree: Path, own: Any, other: Any, said: list[str]
    ) -> None:
        """The first is the pin's own, which the plugin has mended, so that the file has it at
        neither."""
        pin = {"type": "adc", "channel": own, "adc": {"channel": other}}
        told = self.refused(tree, {"stated": pin}, MENDING_PLUGIN)
        assert told == [f"stated.channel: {said[0]}", f"stated.adc.channel: {said[1]}"], told

    @pytest.mark.parametrize("kind", ["adc", "pwm"])
    @pytest.mark.parametrize(
        ("held", "said"),
        [
            ({"channel": "X"}, f'asked.adc.channel: {NO_WHOLE_NUMBER} (got: "x")'),
            ({}, "asked.adc.channel: Field required"),
            (
                {"type": "FAST", "channel": 3},
                'asked.adc: an old adc is slow (got: {"type": "fast", "channel": 3})',
            ),
            ([3], "asked.adc: Input should be an object (got: [3])"),
            ("X", 'asked.adc: Input should be an object (got: "x")'),
            ("2000 us", "asked.adc: Input should be an object (got: 2000)"),
            ("2.5 us", "asked.adc: Input should be an object (got: 2.5)"),
            ("none", "asked.adc: Input should be an object (got: null)"),
        ],
        ids=["wrong", "missing", "rule", "list", "text", "number", "fraction", "null"],
    )
    def test_a_key_that_another_model_refuses_is_no_kind_of_a_pin_that_states_one(
        self, tree: Path, held: Any, said: str, kind: str
    ) -> None:
        """The plugin asks that model about the pin that it has mended."""
        block = {"asked": {"type": kind, "adc": held}}
        assert self.refused(tree, block, MENDING_PLUGIN) == [said]

    def test_a_value_of_two_places_is_refused_where_the_file_has_one_like_it(
        self, tree: Path
    ) -> None:
        """The plugin has mended the text, so that it is at neither. The pin has a number there."""
        pin = {"type": "adc", "channel": 3, "adc": {"channel": "X"}}
        said = self.refused(tree, {"asked": pin}, MENDING_PLUGIN)
        assert said == [f'asked.adc.channel: {NO_WHOLE_NUMBER} (got: "x")'], said

    @pytest.mark.parametrize(
        ("adc", "also"),
        [
            (3, []),
            ({"channel": "AN3"}, [f'adc.channel: {NO_WHOLE_NUMBER} (got: "AN3")']),
            ({"channel": True}, []),
        ],
        ids=["beside-a-number", "and-a-text-in-the-other-place", "and-a-truth-in-the-other-place"],
    )
    @pytest.mark.parametrize("way", ["inferred_from_one", "or_a_number_or_from_one"])
    def test_a_number_that_the_plugin_works_out_is_refused_where_the_file_has_one(
        self, tree: Path, way: str, adc: Any, also: list[str]
    ) -> None:
        """Which is under neither. The pin has its kind from its ``adc``, and a channel beside."""
        said = self.refused(tree, {way: {"adc": adc, "channel": 99}}, MENDING_PLUGIN)
        refused = "channel: Input should be less than or equal to 15 (got: 98)"
        assert said == [f"{way}.{line}" for line in (refused, *also)], said

    @pytest.mark.parametrize(
        ("own", "held", "said"),
        [
            ("Y", "X", f'{NO_WHOLE_NUMBER} (got: "x")'),
            (
                1.5,
                "2.5 us",
                "Input should be a valid integer, got a number with a fractional part (got: 2.5)",
            ),
        ],
        ids=["of-the-same-sort", "of-the-sort-that-is-refused"],
    )
    def test_a_kind_is_a_key_where_the_pin_lacks_what_comes_after_it(
        self, tree: Path, own: Any, held: Any, said: str
    ) -> None:
        """It has a ``channel`` as the ``input`` of its ``adc`` does, but no ``input``."""
        pin = {"type": "adc", "channel": own, "adc": {"channel": 3, "input": {"channel": held}}}
        assert self.refused(tree, {"asked": pin}, MENDING_PLUGIN) == [
            f"asked.adc.input.channel: {said}"
        ]

    @pytest.mark.parametrize(
        ("block", "said"),
        [
            (
                {"or_nets": [{"adc": {"channel": 3, "gain": 0}, "gain": 0}]},
                [
                    "or_nets[0].type: Field required",
                    "or_nets[0].adc.gain: Input should be greater than or equal to 1 (got: 0)",
                ],
            ),
            (
                {"nested": {"gain": 0, "group": {"pins": [{"rc": {"gain": 0}}]}}},
                [
                    "nested.group.pins[0].rc.gain: Input should be greater than or equal to 1 "
                    "(got: 0)",
                ],
            ),
        ],
        ids=["of-one-of-two-types", "of-a-pin-in-a-pin"],
    )
    def test_a_value_that_is_at_two_places_is_refused_at_its_own(
        self, tree: Path, block: dict[str, Any], said: list[str]
    ) -> None:
        """python has every small number once, so that the two are the same to it."""
        assert self.refused(tree, block, MENDING_PLUGIN) == said

    def test_a_key_of_a_type_among_several_is_no_kind_of_a_pin_that_states_one(
        self, tree: Path
    ) -> None:
        """The ``adc`` is a key of a net, which the pin may be as well: where the refused value is
        tells the two apart."""
        pin = {"type": "adc", "channel": "large", "adc": {"channel": "big"}}
        said = self.refused(tree, {"or_nets": [pin]}, MENDING_PLUGIN)
        assert said == [
            f'or_nets[0].channel: {NO_WHOLE_NUMBER} (got: "large")',
            f'or_nets[0].adc.channel: {NO_WHOLE_NUMBER} (got: "big")',
            "or_nets[0].adc.gain: Field required",
            'or_nets[0].type: Extra inputs are not permitted (got: "adc")',
            'or_nets[0].channel: Extra inputs are not permitted (got: "large")',
        ], said

    def test_a_pin_deep_in_pins_under_their_kinds_is_found_without_trying_every_way(
        self, tree: Path
    ) -> None:
        """Each of the pins may be read as what its key holds and as itself, and twenty of them in
        a million ways."""
        pin: dict[str, Any] = {"rc": {"gain": 0}}
        for _ in range(20):
            pin = {"group": {"pins": [pin]}}
        start = time.process_time()
        said = self.refused(tree, {"nested": pin}, MENDING_PLUGIN)
        elapsed = time.process_time() - start
        assert said == [
            f"nested{'.group.pins[0]' * 20}.rc.gain: "
            "Input should be greater than or equal to 1 (got: 0)"
        ], said
        assert elapsed < 2.0, f"the place took {elapsed:.1f} s"

    @pytest.mark.parametrize(
        ("key", "size", "beside", "said"),
        [
            ("or_a_board", "big", "big", f'{NO_WHOLE_NUMBER} (got: "big")'),
            ("or_a_board", {"bits": 1}, {}, 'Input should be a valid integer (got: {"bits": 1})'),
            ("or_a_board", [3], [3], "Input should be a valid integer (got: [3])"),
            ("or_a_copied_board", [3, 1], [1, 1], "Input should be a valid integer (got: [3, 1])"),
            ("or_a_copied_board", [3], [3, 1], "Input should be a valid integer (got: [3])"),
        ],
        ids=["the-same", "an-empty-one", "the-same-list", "another-list", "a-longer-list"],
    )
    def test_a_key_that_a_validator_refuses_is_told_from_one_beside_it(
        self, tree: Path, key: str, size: Any, beside: Any, said: str
    ) -> None:
        """The ``size`` of the ``adc`` on a board is refused for what it is, and that of the board
        for being there. A pin of the kind ``adc`` has its size where that is."""
        assert self.refused(tree, {key: {"adc": {"size": size}, "size": beside}}) == [
            f"{key}.adc.size: {said}",
            f"{key}.size: Extra inputs are not permitted (got: {json.dumps(beside)})",
        ]

    def test_an_object_of_python_made_of_a_pin_is_refused_where_the_pin_is(
        self, tree: Path
    ) -> None:
        """Which is no value of a file, and so none that is under a key of the pin."""
        said = self.refused(tree, {"read_as_python": {"type": "adc", "adc": 3}})
        assert said == [
            "read_as_python: Input should be an object (got: \"namespace(type='adc', adc=3)\")"
        ], said

    @pytest.mark.parametrize(
        ("limit", "said"),
        [
            ({"low": 3}, "or_range.type: Field required"),
            ({"type": "int", "low": "big"}, f'or_range.low: {NO_WHOLE_NUMBER} (got: "big")'),
        ],
        ids=["of-none", "of-one"],
    )
    def test_a_kind_named_like_a_plain_type_is_not_that_type(
        self, tree: Path, limit: dict[str, Any], said: str
    ) -> None:
        """Which the value may be of as well. That an object is no number goes without saying, where
        something in it is refused."""
        assert self.refused(tree, {"or_range": limit}) == [said]

    @pytest.mark.parametrize("kind", ["adc", "pwm"])
    @pytest.mark.parametrize(
        "held",
        [3, {"size": 1}, {"size": 2.5}],
        ids=["a-number", "a-size-of-its-own", "a-fraction-of-its-own"],
    )
    @pytest.mark.parametrize(
        ("bits", "said"),
        [
            ("big", f'{NO_WHOLE_NUMBER} (got: "big")'),
            ("b", f'{NO_WHOLE_NUMBER} (got: "b")'),
            (1.5, f"{NO_FRACTION} (got: 1.5)"),
            (None, "Input should be a valid integer (got: null)"),
            ([8], "Input should be a valid integer (got: [8])"),
            ({"low": 8}, 'Input should be a valid integer (got: {"low": 8})'),
        ],
        ids=["a-text", "a-letter", "a-fraction", "a-null", "an-array", "an-object"],
    )
    def test_a_value_that_the_file_has_under_another_name_is_refused_in_the_object_it_is_in(
        self, tree: Path, kind: str, held: Any, bits: Any, said: str
    ) -> None:
        """The plugin reads ``bits`` as the size, whatever the key holds that is named like the
        kind. An ``adc`` has such a key, and a ``pwm`` is refused it, as one that it does not
        know."""
        told = self.refused(tree, {"or_of_bits": {"type": kind, kind: held, "bits": bits}})
        assert f"or_of_bits.size: {said}" in told, told

    @pytest.mark.parametrize(
        ("way", "pin", "said"),
        [
            (
                "or_of_bits",
                {"adc": "three", "bits": "big"},
                f'size: {NO_WHOLE_NUMBER} (got: "big")',
            ),
            ("or_of_bits_in_place", {"adc": 3, "bits": 1.5}, f"size: {NO_FRACTION} (got: 1.5)"),
            (
                "or_a_number_or_of_bits",
                {"adc": "three", "bits": 1.5},
                f"size: {NO_FRACTION} (got: 1.5)",
            ),
            (
                "kinds_in_a_kind_of_bits",
                {"mode": "fast", "adc": 3, "bits": 1.5},
                f"size: {NO_FRACTION} (got: 1.5)",
            ),
            (
                "kinds_in_a_kind_of_bits",
                {"mode": "fast", "adc": {"size": 3}, "bits": 1.5},
                f"size: {NO_FRACTION} (got: 1.5)",
            ),
        ],
        ids=[
            "beside-a-text",
            "in-place",
            "of-a-pin-or-a-number",
            "of-a-kind-of-a-kind",
            "of-a-kind-of-a-kind-beside-a-size",
        ],
    )
    def test_a_key_that_the_plugin_gives_another_name_is_one_of_the_pin(
        self, tree: Path, way: str, pin: dict[str, Any], said: str
    ) -> None:
        """Whatever the key holds that is named like the kind."""
        told = self.refused(tree, {way: {"type": "adc", **pin}})
        assert told[-1] == f"{way}.{said}", told

    @pytest.mark.parametrize(
        ("pin", "said"),
        [
            (
                {"size": 2, "mux": {"pwm": {"bits": "big"}}},
                [f'mux.mux.pwm.size: {NO_WHOLE_NUMBER} (got: "big")'],
            ),
            (
                {"size": 2, "mux": {"mux": {"bits": 1.5}}},
                [f"mux.mux.mux.size: {NO_FRACTION} (got: 1.5)"],
            ),
            (
                {"size": "large", "mux": {"pwm": {"bits": "big"}}},
                [
                    f'mux.size: {NO_WHOLE_NUMBER} (got: "large")',
                    f'mux.mux.pwm.size: {NO_WHOLE_NUMBER} (got: "big")',
                ],
            ),
        ],
        ids=["of-another-kind", "of-the-same-kind", "both-wrong"],
    )
    def test_a_key_that_the_plugin_gives_another_name_is_one_of_the_pin_in_a_pin(
        self, tree: Path, pin: dict[str, Any], said: list[str]
    ) -> None:
        """Each of the two is under its kind, and the first has a key by the new name."""
        told = self.refused(tree, {"muxes": {"mux": pin}})
        assert told == [f"muxes.{line}" for line in said], told

    def test_a_key_is_missing_from_the_pin_in_a_pin_that_has_one_which_the_plugin_leaves_out(
        self, tree: Path
    ) -> None:
        """And not from the object round it, which has nothing that is not in the pin refused."""
        noted = {"note": "spare", "mux": {"pwm": {"size": 1}}}
        said = self.refused(tree, {"muxes": {"mux": {"size": 2, "mux": {"mux": noted}}}})
        assert said == ["muxes.mux.mux.mux.size: Field required"], said

    @pytest.mark.parametrize(
        "beside",
        [{}, {"odd": 1}, {"note": "spare"}],
        ids=["alone", "beside-an-unknown-key", "beside-one-that-the-plugin-leaves-out"],
    )
    @pytest.mark.parametrize(
        ("held", "at"),
        [("3.9", "gpio"), ([3, 9], "gpio.bit"), ({"gpio": 3, "bit": 10}, "gpio.bit"), (39, "gpio")],
        ids=["a-text", "an-array", "an-object", "a-number"],
    )
    def test_a_key_that_the_plugin_makes_is_told_where_the_file_has_what_it_is_made_of(
        self, tree: Path, held: Any, at: str, beside: dict[str, Any]
    ) -> None:
        """Which is the key that is named like the kind."""
        said = self.refused(tree, {"gpios": {"type": "gpio", "gpio": held, **beside}})
        odd = ["gpios.odd: Extra inputs are not permitted (got: 1)"] if "odd" in beside else []
        most = f"gpios.{at}: Input should be less than or equal to 7 (got: 9)"
        assert said == [most, *odd], said

    def test_a_key_that_the_plugin_makes_is_one_of_the_pin_where_its_kind_is_no_key(
        self, tree: Path
    ) -> None:
        """The model of a ``pwm`` knows none of that name, and refuses the one that is there."""
        said = self.refused(tree, {"gpios": {"type": "pwm", "size": 1, "gpio": 39, "pwm": 1}})
        assert said == [
            f"gpios.{key}: Extra inputs are not permitted (got: {held})"
            for key, held in [("gpio", 3), ("pwm", 1), ("bit", 9)]
        ], said

    @pytest.mark.parametrize("way", ["banks", "or_a_bank"])
    @pytest.mark.parametrize(
        ("pin", "at"),
        [
            ({"widths": [1, "x"]}, "sizes[1]"),
            ({"size": "x"}, "sizes[0]"),
            ({"spans": [1, "x"]}, "ranges.Ranges[1]"),
            ({"ratios": [1, "x"]}, "gains[1]"),
        ],
        ids=["renamed", "made-of-one", "of-one-of-several-types", "of-one-of-several-kinds"],
    )
    def test_an_array_that_the_file_has_not_keeps_its_indexes(
        self, tree: Path, pin: dict[str, Any], at: str, way: str
    ) -> None:
        """They are none of the keys of the object that lacks it."""
        said = self.refused(tree, {way: {"type": "bank", "name": "a", **pin}})
        assert said == [f'{way}.{at}: {NO_WHOLE_NUMBER} (got: "x")'], said

    @pytest.mark.parametrize(
        ("block", "at"),
        [
            ({"banks": {"type": "bank", "sizes": {"low": 1, "high": "x"}}}, "banks.sizes.high"),
            ({"or_one": {"low": 1, "high": "x"}}, "or_one.high"),
            ({"or_ranges": {"low": 1, "high": "x"}}, "or_ranges.Ranges.high"),
            ({"or_ranges_or_sizes": {"low": 1, "high": "x"}}, "or_ranges_or_sizes.Ranges.high"),
        ],
        ids=[
            "in-a-pin",
            "that-is-of-one-of-several-kinds",
            "that-is-of-one-of-several-types",
            "that-is-of-one-of-several-types-again",
        ],
    )
    def test_an_object_that_the_plugin_reads_as_an_array_is_refused_at_its_key(
        self, tree: Path, block: dict[str, Any], at: str
    ) -> None:
        assert self.refused(tree, block) == [f'{at}: {NO_WHOLE_NUMBER} (got: "x")']

    def test_an_index_is_none_of_the_types_that_a_value_may_be_of(self, tree: Path) -> None:
        """Where one of them is one of several again, whose names may come at that step too."""
        said = self.refused(tree, {"or_ranges_or_sizes": [{"size": 1}, {"size": "x"}]})
        assert said == [
            'or_ranges_or_sizes.Ranges[0]: Input should be a valid integer (got: {"size": 1})',
            'or_ranges_or_sizes.Ranges[1]: Input should be a valid integer (got: {"size": "x"})',
            f'or_ranges_or_sizes[1].size: {NO_WHOLE_NUMBER} (got: "x")',
        ], said

    @pytest.mark.parametrize(
        ("block", "said"),
        [
            ({"or_of_a_size": {"adc": 1.5}}, f"or_of_a_size.adc: {NO_FRACTION} (got: 1.5)"),
            ({"or_of_bytes": {"pwm": 1.3}}, f"or_of_bytes.pwm: {NO_FRACTION} (got: 10.4)"),
            (
                {"or_of_bytes": {"type": "pwm", "pwm": 1.3}},
                f"or_of_bytes.pwm: {NO_FRACTION} (got: 10.4)",
            ),
            (
                {"folded_in_bytes": {"adc": {"adc": 1, "size": 1.3}}},
                f"folded_in_bytes.adc.size: {NO_FRACTION} (got: 10.4)",
            ),
            (
                {"wide_or_not": {"type": "wide", "wide": {"type": "wide", "wide": {}, "size": 3}}},
                'wide_or_not.wide.size: the key "bits": Field required',
            ),
        ],
        ids=[
            "the-value-itself",
            "the-value-worked-out",
            "the-value-worked-out-beside-its-kind",
            "a-key-worked-out",
            "a-key-of-a-path",
        ],
    )
    def test_a_key_that_is_named_like_the_kind_stays_where_a_number_is_in_question(
        self, tree: Path, block: dict[str, Any], said: str
    ) -> None:
        assert self.refused(tree, block) == [said]

    @pytest.mark.parametrize("way", ["chained", "chained_and_copied"])
    def test_two_pins_of_one_kind_one_in_the_other_are_refused_each_for_itself(
        self, tree: Path, way: str
    ) -> None:
        """For the same number, which python has once, a copy of it included."""
        pin = {"type": "chain", "size": 0, "chain": {"type": "chain", "size": 0}}
        said = self.refused(tree, {way: pin})
        refused = "Input should be greater than or equal to 1 (got: 0)"
        assert said == [f"{way}.size: {refused}", f"{way}.chain.size: {refused}"], said

    @pytest.mark.parametrize(
        ("block", "said"),
        [
            (
                {"models": {"type": "wide", "wide": {}, "size": 3}},
                'models.size: the key "bits": Field required',
            ),
            (
                {"or_wide": {"wide": {"size": {"adc": 1}}}},
                "or_wide.size.bits: Field required",
            ),
        ],
        ids=["of-the-file", "that-the-plugin-made"],
    )
    def test_a_key_that_is_read_along_a_path_is_missing_from_the_pin(
        self, tree: Path, block: dict[str, Any], said: str
    ) -> None:
        """And not from what is under the key that is named like its kind."""
        assert self.refused(tree, block) == [said]

    @pytest.mark.parametrize(
        ("way", "pin", "said"),
        [
            (
                "folded_and_copied",
                {"group": {"folded": {"pwm": RIGHT}}},
                "group.below: Field required",
            ),
            (
                "folded_and_copied",
                {"adc": {"adc": [3], "size": 1}},
                "adc.adc: Input should be a valid integer (got: [3])",
            ),
            (
                "flat",
                {"type": "adc", "adc": {"adc": {}, "size": 1}},
                "adc.adc: Input should be a valid integer (got: {})",
            ),
            (
                "flat",
                {"type": "adc", "adc": {"adc": [3], "size": 1}},
                "adc.adc: Input should be a valid integer (got: [3])",
            ),
        ],
        ids=[
            "that-lacks-a-key",
            "with-an-array-in-it",
            "with-an-object-in-it-beside-its-kind",
            "with-an-array-in-it-beside-its-kind",
        ],
    )
    def test_a_kind_that_the_file_has_for_a_key_stays_where_the_plugin_copies_the_pin(
        self, tree: Path, way: str, pin: dict[str, Any], said: str
    ) -> None:
        """What is refused is an object the plugin made of what is in the copy, or a part of one."""
        told = self.refused(tree, {way: pin})
        assert told[0] == f"{way}.{said}", told

    def test_what_is_missing_from_a_pin_in_pins_is_missing_where_that_one_is(
        self, tree: Path
    ) -> None:
        """Each is under its kind in the one before, and the last is empty."""
        pin: dict[str, Any] = {"link": {"link": {"pwm": {}}}}
        assert self.refused(tree, {"links": pin}) == ["links.link.link.pwm.size: Field required"]

    def test_a_kind_is_a_key_in_a_pin_of_which_it_is_none(self, tree: Path) -> None:
        """Of the two kinds on the way, the file has the second for a key."""
        said = self.refused(
            tree, {"models": {"type": "group", "below": [], "folded": {"pwm": {"size": "big"}}}}
        )
        assert said == [f'models.folded.pwm.size: {NO_WHOLE_NUMBER} (got: "big")'], said

    @pytest.mark.parametrize("way", ["models", "or_a_number"])
    def test_a_value_that_is_under_a_key_named_like_the_kind_as_well_changes_nothing(
        self, tree: Path, way: str
    ) -> None:
        """python has every text of one letter once, so that the two are the same to it."""
        said = self.refused(tree, {way: {"type": "adc", "adc": {"size": "b"}, "size": "b"}})
        assert said == [
            f'{way}.adc: Input should be a valid integer (got: {{"size": "b"}})',
            f'{way}.size: {NO_WHOLE_NUMBER} (got: "b")',
        ], said

    def test_a_key_named_like_a_kind_of_ddd_s_stays(self, tree: Path) -> None:
        """An ``axis`` the block does not have, and its default is refused: the kinds of DDD's own
        formats are none of a plugin's."""
        assert self.refused(tree, {"sized": {}}) == ["sized.axis.size: Field required"]

    def test_a_kind_goes_where_two_types_are_called_alike(self, tree: Path) -> None:
        """One pin, or three and more: pydantic calls both types a list of the same kinds, and what
        both refuse is told once."""
        said = self.refused(tree, {"any_but_two": [ADC]})
        assert said == [
            'any_but_two[0].adc: Input should be a whole number (got: "three")',
            'any_but_two[0].size: Input should be a whole number (got: "big")',
        ], said

    @pytest.mark.parametrize(
        ("pin", "said"),
        [
            (
                {"adc": {"size": "big"}},
                [
                    "new_or_old.Rack.pins[0].type: Field required",
                    f'new_or_old.Rack.pins[0].adc.size: {NO_WHOLE_NUMBER} (got: "big")',
                ],
            ),
            (
                {"type": "adc", "adc": 3, "size": "big"},
                [
                    f'new_or_old.Rack.pins[0].size: {NO_WHOLE_NUMBER} (got: "big")',
                    "new_or_old.Rack.pins[0].adc: Input should be an object (got: 3)",
                    'new_or_old.Rack.pins[0].type: Extra inputs are not permitted (got: "adc")',
                    'new_or_old.Rack.pins[0].size: Extra inputs are not permitted (got: "big")',
                ],
            ),
        ],
        ids=["a-key", "a-kind"],
    )
    def test_a_step_that_may_be_a_key_is_one_where_the_file_has_what_is_refused_under_it(
        self, tree: Path, pin: dict[str, Any], said: list[str]
    ) -> None:
        """Of two classes of one name, ``adc`` is a key in the one and a kind in the other, and
        pydantic's words for both are the same."""
        assert self.refused(tree, {"new_or_old": {"pins": [pin]}}) == said

    def test_a_key_of_one_type_is_no_kind_of_another(self, tree: Path) -> None:
        """The ``adc`` on a board, where there may be a pin of that kind, with one ``null`` under it
        and one beside it, which are the same to python."""
        said = self.refused(tree, {"or_the_board": {"adc": {"size": None}, "size": None}})
        assert said == [
            "or_the_board.type: Field required",
            "or_the_board.Board.adc.size: Input should be a valid integer (got: null)",
            "or_the_board.Board.size: Extra inputs are not permitted (got: null)",
        ], said

    def test_a_key_that_is_missing_is_no_kind(self, tree: Path) -> None:
        """An ``adc`` that a named tuple has to have, where there may be a pin of that kind. What
        is said of it depends on the release of pydantic."""
        said = self.refused(tree, {"or_channels": [{"pwm": 3}]})
        assert [line.partition(": ")[0] for line in said] == [
            "or_channels[0].type",
            "or_channels[0].adc",
        ], said

    @pytest.mark.parametrize(
        ("second", "said"),
        [
            (None, "or_several_numbered[1]: Input should be an object (got: null)"),
            ({"size": 3}, "or_several_numbered[1].type: Field required"),
        ],
        ids=["no-object", "one-of-no-kind"],
    )
    def test_an_index_is_no_kind_that_is_a_number(self, tree: Path, second: Any, said: str) -> None:
        """The second of several pins, whose kinds are 1 and 2, where there may be one alone."""
        pins = [{**RIGHT, "type": 2}, second]
        assert self.refused(tree, {"or_several_numbered": pins}) == [said]

    @pytest.mark.parametrize("key", ["asked_of_another", "endless"])
    def test_the_place_that_a_validator_gives_by_another_model_is_kept(
        self, tree: Path, key: str
    ) -> None:
        """The way to what that model refuses is its own, and ``adc`` is a key on it: beside a pin,
        and a type made round itself, whose schema has no end."""
        wrong = {"adc": {"size": "big"}}
        said = self.refused(tree, {key: {**RIGHT, "wires": wrong, "cords": wrong}})
        assert said == [
            f'{key}.wires.adc.size: {NO_WHOLE_NUMBER} (got: "big")',
            f'{key}.cords.adc.size: {NO_WHOLE_NUMBER} (got: "big")',
        ], said

    def test_a_key_whose_alias_is_its_name_is_followed_once(self, tree: Path) -> None:
        """As an alias generator leaves a key of one word. Followed by its name and by its alias,
        the pin under twenty of them is come to a million times."""
        block: dict[str, Any] = {"type": "pwm", "size": "big"}
        for _ in range(20):
            block = {"below": block}
        start = time.process_time()
        said = self.refused(tree, block, DEEP_PLUGIN)
        elapsed = time.process_time() - start
        assert said == [f'{".".join(["below"] * 20)}.size: {NO_WHOLE_NUMBER} (got: "big")'], said
        assert elapsed < 2.0, f"the place took {elapsed:.1f} s"

    @pytest.mark.parametrize(
        ("board", "said"),
        [
            (
                {"adc": {"size": "big"}},
                'or_boards[0].adc.size: Input should be a whole number (got: "big")',
            ),
            (
                {"adc": {"size": 1}, "pwm": 3},
                "or_boards[0].pwm: Extra inputs are not permitted (got: 3)",
            ),
        ],
        ids=["one-that-it-has", "one-that-it-has-not"],
    )
    def test_a_key_named_like_a_kind_of_another_type_stays(
        self, tree: Path, board: dict[str, Any], said: str
    ) -> None:
        """The key of a board, among pins or boards, that is named like a kind of pin. There are
        two sorts of board, and what both refuse is told once."""
        assert self.refused(tree, {"or_boards": [board]}) == [
            "or_boards[0].type: Field required",
            said,
        ]


PYTHON_SPELLINGS = (
    "Value error",
    "valid tuple",
    "valid list",
    "valid dictionary",
    "instance of",
    "object to extract",
    "Input tag",
    "Unable to extract",
    "discriminator",
    "after validation",
    "Recursion error",
    "cyclic",
    "NoneType",
    "<ObjectKind",
    "(got: None",
    "(got: True",
    "(got: False",
    "(got: inf",
    "(got: -inf",
    "(got: '",
    "(got: {'",
    "(got: ['",
    ": None",
    ": True",
    ": False",
)
"""What python and pydantic say that a reader of a json file was told: the name of a python type,
python's spelling of ``null``, ``true``, ``false``, a string and an infinity, an enumeration's
``repr``, and how pydantic went about refusing."""


class TestARefusalOfTheModelsIsSaidInDDDsWords:
    """What a model refuses is said in words for the reader of a json file, the value quoted as the
    file spells it: not python's names for an object and an array, its spelling of ``null`` and
    ``true``, an enumeration's ``repr``, a rule's sentence behind ``Value error,``, or whichever
    branch of a union pydantic tried first."""

    @pytest.mark.parametrize(
        ("definition", "said"),
        [
            (
                written_out(dimensions=4),
                f"{DEFINITION}.dimensions: Input should be an array (got: 4)",
            ),
            (
                written_out(kind="value_block", dimensions=[]),
                f"{DEFINITION}.dimensions: Input should have at least 1 item, not 0 (got: [])",
            ),
            (
                written_out(extensions=5),
                f"{DEFINITION}.extensions: Input should be an object (got: 5)",
            ),
            (
                written_out(limits=[0, 1]),
                f"{DEFINITION}.limits: Input should be an object (got: [0, 1])",
            ),
            (
                written_out(volatile=None),
                f"{DEFINITION}.volatile: Input should be a valid boolean (got: null)",
            ),
            (
                written_out(name=True),
                f"{DEFINITION}.name: Input should be a valid string (got: true)",
            ),
            (
                written_out(unit=["rpm", None, False]),
                f'{DEFINITION}.unit: Input should be a valid string (got: ["rpm", null, false])',
            ),
        ],
        ids=["an-array", "too-short", "an-object", "a-model", "null", "true", "inside-a-list"],
    )
    def test_a_value_of_the_wrong_kind_is_named_as_json_names_it(
        self, tree: Path, definition: dict[str, Any], said: str
    ) -> None:
        assert declared(tree, definition) == [said]

    def test_a_definition_that_is_no_object_is_told_so(self, tree: Path) -> None:
        files = {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", {"scope": "local", "definition": None}),
        }
        assert refused(tree, files) == [f"{DEFINITION}: Input should be an object (got: null)"]

    @pytest.mark.parametrize(
        ("document", "said"),
        [
            ({"project": []}, "project: Input should be an object (got: [])"),
            ({"component": None}, "component: Input should be an object (got: null)"),
            (
                {"component": {"name": "A", "interface": {}}},
                "component.interface: Input should be an array (got: {})",
            ),
            (
                {"component": {"name": "A", "interface": [], "constants": []}},
                "component.constants: Input should have at least 1 item, not 0 (got: [])",
            ),
        ],
        ids=["a-project", "a-component", "an-interface", "constants"],
    )
    def test_a_file_s_own_keys_are_named_as_json_names_them(
        self, tree: Path, document: dict[str, Any], said: str
    ) -> None:
        assert refused(tree, {"a.ddd.json": document}, "a.ddd.json") == [said]

    @pytest.mark.parametrize(
        ("definition", "said"),
        [
            (
                written_out(limits={"min": "x", "max": 1}),
                f'{DEFINITION}.limits.min: Input should be a number (got: "x")',
            ),
            (
                written_out(limits={"min": None, "max": 1}),
                f"{DEFINITION}.limits.min: Input should be a number (got: null)",
            ),
            (
                written_out(kind="value_block", dimensions=[1.5]),
                f"{DEFINITION}.dimensions[0]: Input should be a whole number or a string "
                "(got: 1.5)",
            ),
            (
                written_out(kind="value_block", dimensions=[2], init=[1, "x"]),
                f'{DEFINITION}.init[1]: Input should be a number, a boolean or an array (got: "x")',
            ),
            (
                written_out(kind="value_block", dimensions=[2], init={}),
                f"{DEFINITION}.init: Input should be a number, a boolean, a string or an array "
                "(got: {})",
            ),
        ],
        ids=["text-limit", "null-limit", "fractional-dimension", "text-in-an-init", "an-object"],
    )
    def test_a_union_refusing_a_value_of_no_branch_s_kind_names_every_branch(
        self, tree: Path, definition: dict[str, Any], said: str
    ) -> None:
        """A limit may be a fractional number, and was told it should be a valid integer: the
        first branch's words, kept as one per place."""
        assert declared(tree, definition) == [said]

    @pytest.mark.parametrize(
        ("definition", "said"),
        [
            (
                written_out(kind="value_block", dimensions=["a b"]),
                f"{DEFINITION}.dimensions[0]: String should match pattern "
                "'^[A-Za-z_][A-Za-z0-9_]*$' (got: \"a b\")",
            ),
            (
                written_out(kind="value_block", dimensions=[0]),
                f"{DEFINITION}.dimensions[0]: Input should be greater than or equal to 1 (got: 0)",
            ),
            (
                written_out(kind="value_block", dimensions=["N" * 129]),
                f"{DEFINITION}.dimensions[0]: String should have at most 128 characters "
                f'(got: "{"N" * 56}...)',
            ),
        ],
        ids=["a-name-misspelt", "a-zero", "a-name-too-long"],
    )
    def test_a_union_refusing_a_value_of_one_branch_s_kind_says_that_branch(
        self, tree: Path, definition: dict[str, Any], said: str
    ) -> None:
        """A dimension misspelling a constant's name was told it should be a valid integer, with
        no word of the name it may also be."""
        assert declared(tree, definition) == [said]

    @pytest.mark.parametrize("written", [True, False])
    def test_a_constant_written_as_true_or_false_is_told_it_should_be_a_number(
        self, tree: Path, written: bool
    ) -> None:
        """Whole or fractional, as a constant may be: the fractional branch refused a json
        ``true`` as the whole number python's ``bool`` is, in a sentence of its own, and the first
        branch was left to say it should be a valid integer."""
        said = declared(tree, written_out(), constants=[{"name": "K", "value": written}])
        assert said == [
            f"component.constants[0].value: Input should be a number (got: {json.dumps(written)})"
        ]

    def test_a_constant_too_large_says_its_bound(self, tree: Path) -> None:
        said = declared(tree, written_out(), constants=[{"name": "K", "value": 2**64}])
        assert said == [
            "component.constants[0].value: Input should be less than or equal to "
            "18446744073709551615 (got: 18446744073709551616)"
        ]

    def test_a_rule_of_the_model_is_said_in_its_own_sentence(self, tree: Path) -> None:
        assert declared(tree, written_out(conversion=...)) == [
            f"{DEFINITION}.conversion: a 'datatype' comes with a 'conversion': the identity "
            '({"kind": "identity"}) is an answer to state, not a default to fall into'
        ]

    @pytest.mark.parametrize(
        ("where", "definition", "constants"),
        [
            ("component.constants[0].value", {}, [{"name": "K", "value": "@@"}]),
            (f"{DEFINITION}.init", {"init": "@@"}, None),
            (f"{DEFINITION}.init[1]", {"init": [1, "-@@"]}, None),
            (f"{DEFINITION}.limits.max", {"limits": {"min": 0, "max": "@@"}}, None),
            (f"{DEFINITION}.conversion.factor", {"conversion": {"factor": "@@"}}, None),
        ],
        ids=["a-constant", "an-init", "in-an-init", "a-limit", "a-factor"],
    )
    def test_a_number_no_double_holds_is_said_so_where_it_is_written(
        self,
        tree: Path,
        where: str,
        definition: dict[str, Any],
        constants: list[dict[str, Any]] | None,
    ) -> None:
        """A number of a magnitude no float64 holds is refused as such, where it is written: read as
        infinity, it would be refused in the words of the first branch of a union - a valid integer,
        of a constant and of an ``init`` - quoting python's ``inf``."""
        stated = written_out(kind="value_block", dimensions=[2], **definition)
        extra = {} if constants is None else {"constants": constants}
        text = json.dumps(component("A", {"scope": "local", "definition": stated}, **extra))
        files = {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": text.replace('"-@@"', "-1e400").replace('"@@"', "1e400"),
        }
        assert refused(tree, files) == [
            f"{where}: a number of a magnitude no float64 holds, which reads as infinity; DDD has "
            "no representation for it"
        ]

    @pytest.mark.parametrize(
        ("where", "definition"),
        [
            (f"{DEFINITION}.dimensions[0]", {"dimensions": ["@@"]}),
            (f"{DEFINITION}.dimensions[1]", {"dimensions": [1, "-@@"]}),
            (f"{DEFINITION}.size", {"kind": "axis", "dimensions": ..., "size": "@@"}),
        ],
        ids=["a-dimension", "a-negative-one", "an-axis-size"],
    )
    def test_a_number_no_double_holds_is_said_so_where_a_name_may_stand_too(
        self, tree: Path, where: str, definition: dict[str, Any]
    ) -> None:
        """A dimension is a whole number or the name of a constant, and each branch refused an
        infinity for its kind: the sentence naming both quoted python's spelling of it, which DDD's
        own reader refuses as no json."""
        stated = written_out(**{"kind": "value_block", "dimensions": [2], **definition})
        text = json.dumps(component("A", {"scope": "local", "definition": stated}))
        files = {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": text.replace('"-@@"', "-1e400").replace('"@@"', "1e400"),
        }
        assert refused(tree, files) == [
            f"{where}: a number of a magnitude no float64 holds, which reads as infinity; DDD has "
            "no representation for it"
        ]

    @pytest.mark.parametrize(
        ("key", "said"),
        [
            ("name", "Input should be a valid string"),
            ("volatile", "Input should be a valid boolean"),
            (
                "datatype",
                "Input should be 'boolean', 'uint8', 'sint8', 'uint16', 'sint16', 'uint32', "
                "'sint32', 'uint64', 'sint64', 'float32' or 'float64'",
            ),
            (
                "kind",
                "Input should be 'measurement', 'parameter', 'value_block', 'curve', 'map' or "
                "'axis'",
            ),
        ],
    )
    def test_a_key_taking_no_number_is_told_what_it_takes(
        self, tree: Path, key: str, said: str
    ) -> None:
        """Not that the number is too large: the key wants something else, and the number is not
        quoted, since json has no spelling of it to quote."""
        definition = written_out(**{key: "@@"})
        text = json.dumps(component("A", {"scope": "local", "definition": definition}))
        files = {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": text.replace('"@@"', "1e400"),
        }
        assert refused(tree, files) == [f"{DEFINITION}.{key}: {said}"]

    @pytest.mark.parametrize("holding", ["1e400", '{"a": [1, -1e400]}'])
    def test_an_unknown_key_holding_one_is_unknown_first(self, tree: Path, holding: str) -> None:
        """The key is the mistake, whatever it holds, and what it holds is not quoted where the
        quotation would show a number json has no spelling of."""
        text = json.dumps(component("A", {"scope": "local", "definition": written_out()}))
        files = {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": text.replace(
                '"volatile": false', f'"volatile": false, "colour": {holding}'
            ),
        }
        assert refused(tree, files) == [f"{DEFINITION}.colour: Extra inputs are not permitted"]

    @pytest.mark.parametrize(
        ("text", "found"),
        [
            ("[]", "an array"),
            ('"x"', "a string"),
            ("1", "a number"),
            ("1.5", "a number"),
            ("true", "true or false"),
            ("null", "null"),
        ],
    )
    def test_a_top_level_that_is_no_object_is_named_as_json_names_it(
        self, tree: Path, text: str, found: str
    ) -> None:
        """python's own type was named: ``found list``, ``found NoneType``."""
        (tree / "a.ddd.json").write_text(text, encoding="utf-8")
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        assert [(finding.check, finding.message) for finding in bag] == [
            ("file-kind", f"expected a json object at the top level, found {found}")
        ]

    def test_a_plugin_s_list_is_an_array(self, tree: Path) -> None:
        write_plugin(tree / "tools", "shaped.py", SHAPED_PLUGIN)
        files = {
            "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/shaped.py"]),
            "a.ddd.json": component(
                "A",
                declare("local", "X", extensions={"pl": {**SHAPED, "listed": "x"}}),
                declare("local", "Y", extensions={"pl": {**SHAPED, "listed": [1, 2, 3]}}),
            ),
        }
        assert refused(tree, files) == [
            f'{DEFINITION}.extensions.pl.listed: Input should be an array (got: "x")',
            "component.interface[1].definition.extensions.pl.listed: Input should have at most "
            "2 items, not 3 (got: [1, 2, 3])",
        ]

    def test_a_block_nested_deeper_than_a_model_reads_is_refused_before_it_is_read(
        self, tree: Path
    ) -> None:
        """pydantic gives up on a model holding itself as deep as its guard against recursion lets
        it, which is set per platform, and said it found a cycle - or, in pydantic-core 2.50, that
        it went past its maximum validation depth, under another type - at a pointer as deep as it
        went. The block is held to DDD's own depth first, and refused at the block in DDD's
        sentence: the plugin's model is not asked."""
        write_plugin(tree / "tools", "shaped.py", SHAPED_PLUGIN)
        nested: dict[str, Any] = {}
        for _ in range(300):
            nested = {"inner": nested}
        files = {
            "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/shaped.py"]),
            "a.ddd.json": component(
                "A", declare("local", "X", extensions={"pl": {**SHAPED, "nested": nested}})
            ),
        }
        assert refused(tree, files) == [f"{DEFINITION}.extensions.pl: {BLOCK_TOO_DEEP}"]

    def test_no_finding_speaks_python(self) -> None:
        """Every key of the demo's files, and of the vocabularies the examples ship, written as
        each kind of value json has, and as a number no double holds, or left out."""
        files = [
            *sorted((EXAMPLES / "demo").rglob("*.ddd.json")),
            *sorted((EXAMPLES / "vocabulary").glob("*.ddd.json")),
            EXAMPLES / "structures" / "types.ddd.json",
        ]
        wrong: list[Any] = [None, True, False, -1, 1.5, "x", "a b", [], {}, [1], math.inf]
        told: list[str] = []
        for file in files:
            original = json.loads(file.read_text(encoding="utf-8"))
            (kind,) = [key for key in FILE_KINDS if key in original]
            for path in keys_of(original):
                for value in [..., *wrong]:
                    told.extend(told_of(file, kind, replaced(original, path, value)))
        assert len(told) > 1000
        spoken = [line for line in told if any(word in line for word in PYTHON_SPELLINGS)]
        assert spoken == []


def keys_of(node: Any, here: tuple[int | str, ...] = ()) -> list[tuple[int | str, ...]]:
    """The way to every value ``node`` holds, but the third and later entries of a list."""
    found = [here] if here else []
    if isinstance(node, dict):
        for key, value in node.items():
            found += keys_of(value, (*here, key))
    elif isinstance(node, list):
        for index, value in enumerate(node[:2]):
            found += keys_of(value, (*here, index))
    return found


def replaced(document: Any, path: tuple[int | str, ...], value: Any) -> Any:
    """``document`` with ``value`` at ``path``, or what is there left out where ``value`` is
    ``...``."""
    copied = copy.deepcopy(document)
    node = copied
    for step in path[:-1]:
        node = node[step]
    if value is ...:
        del node[path[-1]]
    else:
        node[path[-1]] = value
    return copied


MODELS: dict[str, type[BaseModel]] = {
    "project": ProjectFile,
    "component": ComponentFile,
    "types": TypesFile,
    "units": UnitsFile,
    "sections": SectionsFile,
    "constants": ConstantsFile,
    "rasters": RastersFile,
}
"""The model of each kind of description file, by the key that makes a file one of the kind."""


def told_of(file: Path, kind: str, document: Any) -> list[str]:
    """What the loader tells of ``document``, read as the description ``file`` of ``kind`` is."""
    bag = DiagnosticBag()
    try:
        MODELS[kind].model_validate(document)
    except ValidationError as error:
        report_validation_error(file, error, bag, document=document)
    return [finding.message for finding in bag]


def lists(depth: int, leaf: Any = 1) -> Any:
    """``depth`` levels of lists around ``leaf``: ``lists(2) == [[1]]``."""
    value = leaf
    for _ in range(depth):
        value = [value]
    return value


DEEPER = (
    "an init is nested at most 64 levels deep, one array for each dimension, and a shape states "
    "at most 64 of them; this one is nested deeper"
)
"""What an ``init`` nested deeper than DDD reads one is told."""


class TestAnInitNestedDeeperThanAnyShapeIsRefusedWhereItIsWritten:
    """An ``init`` nested past what pydantic validates a value that holds itself to - a depth of its
    own, set per platform - would be told of a cyclic reference, at a pointer as deep as the guard
    goes: no cycle, and another answer on another system. It is held to a depth of DDD's own before
    pydantic recurses into it, and told so at the ``init``."""

    @staticmethod
    def _initialised(tree: Path, depth: int) -> list[str]:
        """What loading a value block of 64 dimensions of one element, its ``init`` nested
        ``depth`` levels deep, reports: the file written as text, since python's own writer of
        json gives up before python's reader does."""
        definition = written_out(kind="value_block", dimensions=[1] * 64, init="@@")
        text = json.dumps(component("A", {"scope": "local", "definition": definition}))
        files = {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": text.replace('"@@"', "[" * depth + "1" + "]" * depth),
        }
        return refused(tree, files)

    def test_an_init_as_deep_as_the_most_dimensions_is_read(self, tree: Path) -> None:
        """Sixty-four lists, one per dimension, written out in full."""
        assert self._initialised(tree, 64) == []

    @pytest.mark.parametrize("depth", [65, 300, 1_000])
    def test_an_init_nested_deeper_is_refused_at_the_init(self, tree: Path, depth: int) -> None:
        """Past pydantic's guard on every system as well - 99 levels on Windows and 255
        elsewhere."""
        assert self._initialised(tree, depth) == [
            f"{DEFINITION}.init: {DEEPER} (got: {'[' * 57}...)"
        ]

    def test_a_question_about_such_an_init_is_answered_in_the_same_sentence(self) -> None:
        """What an edit is told of a definition it would leave so."""
        definition = written_out(kind="value_block", dimensions=[1], init=lists(65))
        assert definition_problem(definition) == DEEPER


TOO_LARGE = (
    "a number of a magnitude no float64 holds, which reads as infinity; DDD has no representation "
    "for it"
)
"""What a number no double holds is told, where it is written."""

CARRIED_PLUGIN = '''
"""A plugin whose models take a number as pydantic takes a float, infinity among them, and any
json under ``nested``, however deep."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from ddd.plugins import Plugin


class Carried(BaseModel):
    model_config = ConfigDict(extra="forbid")
    weight: float = 0.0
    nested: Any = None


PLUGIN = Plugin(name="pl", object_model=Carried, project_model=Carried)
'''
"""A plugin whose model would carry what no writer can: :class:`Carried` takes ``1e400`` as
infinity, which a dump writes as ``null``, and a block of any depth under ``nested``."""


def deep_block(depth: int) -> dict[str, Any]:
    """A block ``depth`` levels deep as DDD counts them, itself the first: arrays under ``v``."""
    return {"v": lists(depth - 1, 0)}


class TestABlockHoldsOnlyWhatItsWritersCarry:
    """No model of DDD reads an ``extensions`` block: its plugin's model reads it, or nothing does,
    and it is carried as written. A number no double holds, and a block nested past the serializer's
    depth, are each ``schema`` before any model is asked: the number where it is written, and the
    nesting at the block, held to the depth of DDD's own an ``init`` is held to. Carried as written,
    the number would be read as infinity, which ``ddd dump`` writes as ``null``, and the nesting
    would check clean and end ``ddd dump`` at 2."""

    RELAXED = ("missing-id=ignore", "unknown-extension=ignore")
    """The run a block no plugin owns is carried in: as a project relaxing the check asks for."""

    @classmethod
    def findings(
        cls, tree: Path, files: dict[str, Any], *, run_plugins: bool = True
    ) -> list[tuple[str, str, str]]:
        """Each finding loading ``files``' project reports, as its check, pointer and message."""
        write_tree(tree, files)
        bag = DiagnosticBag(SeverityPolicy.from_strings(list(cls.RELAXED)))
        load_workspace(tree / "project.ddd.json", bag, run_plugins=run_plugins)
        return [
            (found.check, found.location.pointer, found.message)
            for found in bag.sorted
            if found.location is not None and found.check != "plugin-skipped"
        ]

    @staticmethod
    def infinite(files: dict[str, Any]) -> dict[str, Any]:
        """``files`` with ``"@@"`` written as ``1e400`` and ``"-@@"`` as ``-1e400``."""
        return {
            name: json.dumps(document).replace('"-@@"', "-1e400").replace('"@@"', "1e400")
            for name, document in files.items()
        }

    @pytest.mark.parametrize(
        ("block", "where", "key"),
        [
            ({"n": "@@"}, ".n", ""),
            ({"n": [1, "-@@"]}, ".n[1]", ""),
            ({"n": [{"m": "@@"}]}, ".n[0].m", ""),
            ({"a.b": "@@"}, "", 'the key "a.b": '),
        ],
        ids=["a-number", "a-negative-one-in-an-array", "in-an-object-in-an-array", "a-key-of-dots"],
    )
    def test_a_number_no_double_holds_is_refused_where_it_is_written(
        self, tree: Path, block: dict[str, Any], where: str, key: str
    ) -> None:
        files = {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "X", extensions={"pl": block})),
        }
        assert self.findings(tree, self.infinite(files)) == [
            ("schema", f"{DEFINITION}.extensions.pl{where}", f"{key}{TOO_LARGE}")
        ]

    def test_one_among_the_project_s_settings_is_refused_where_it_is_written(
        self, tree: Path
    ) -> None:
        files = {
            "project.ddd.json": project("P", "a.ddd.json", extensions={"pl": {"n": "@@"}}),
            "a.ddd.json": component("A", declare("local", "X")),
        }
        assert self.findings(tree, self.infinite(files)) == [
            ("schema", "project.extensions.pl.n", TOO_LARGE)
        ]

    @pytest.mark.parametrize("run_plugins", [True, False], ids=["read", "skipped"])
    def test_a_plugin_s_model_taking_it_is_not_asked(self, tree: Path, run_plugins: bool) -> None:
        """Its model would take it as pydantic takes a float, and the dictionary dumped it as
        ``null``; a read that runs no plugin carries the block as written."""
        write_plugin(tree / "tools", "carried.py", CARRIED_PLUGIN)
        files = {
            "project.ddd.json": project(
                "P", "a.ddd.json", plugins=["tools/carried.py"], extensions={"pl": {"weight": "@@"}}
            ),
            "a.ddd.json": component(
                "A", declare("local", "X", extensions={"pl": {"weight": "@@"}})
            ),
        }
        assert self.findings(tree, self.infinite(files), run_plugins=run_plugins) == [
            ("schema", f"{DEFINITION}.extensions.pl.weight", TOO_LARGE),
            ("schema", "project.extensions.pl.weight", TOO_LARGE),
        ]

    def test_every_number_a_writer_carries_is_carried(self, tree: Path) -> None:
        """The largest double and the smallest, and the two ends of 64 bits."""
        block = {"n": [1.7976931348623157e308, -5e-324, 2**64 - 1, -(2**63)]}
        files = {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "X", extensions={"pl": block})),
        }
        assert self.findings(tree, files) == []

    PAST: ClassVar[list[tuple[int, str]]] = [
        (10**400, "1" + "0" * 56 + "..."),
        (int("9" * 4300), "9" * 57 + "..."),
        (2**64, "18446744073709551616"),
        (-(2**63) - 1, "-9223372036854775809"),
    ]
    """Whole numbers past 64 bits, and how a finding quotes each: the first 57 characters of one
    longer than 60, as a finding of the models quotes a value."""

    @pytest.mark.parametrize(
        ("number", "quoted"),
        PAST,
        ids=["401 digits", "as many digits as python reads", "one past", "one below"],
    )
    def test_a_whole_number_past_64_bits_is_refused_where_it_is_written(
        self, tree: Path, number: int, quoted: str
    ) -> None:
        """Every integer a description states fits 64 bits, a block's as much as any other: one past
        them is refused where it is written, in the sentence the models refuse every other such
        integer with, and quoted as they quote it. Carried as its digits, it would be a number no
        datatype holds and no consumer reading 64 bits reads, and would check clean."""
        files = {
            "project.ddd.json": project("P", "a.ddd.json", extensions={"pl": {"top": number}}),
            "a.ddd.json": component(
                "A", declare("local", "X", extensions={"pl": {"n": [1, number, 2]}})
            ),
        }
        said = f"does not fit 64 bits (got: {quoted})"
        assert self.findings(tree, files) == [
            ("schema", f"{DEFINITION}.extensions.pl.n[1]", said),
            ("schema", "project.extensions.pl.top", said),
        ]

    def test_a_block_s_whole_numbers_at_the_ends_of_64_bits_are_written_as_themselves(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The check clean and the dump writing each as its own digits, which a reader of 64 bits
        reads back as the number written: the largest signed whole number, the least, and the
        largest unsigned one."""
        numbers = [2**63 - 1, -(2**63), 2**64 - 1]
        files = {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("output", "X", extensions={"pl": {"n": numbers}})),
        }
        write_tree(tree, files)
        relaxed = [part for override in self.RELAXED for part in ("-W", override)]
        root = str(tree / "project.ddd.json")
        assert main(["check", root, *relaxed]) == EXIT_OK
        capsys.readouterr()
        assert main(["dump", root, *relaxed]) == EXIT_OK
        (dumped,) = json.loads(capsys.readouterr().out)["objects"]
        assert dumped["extensions"] == {"pl": {"n": numbers}}

    @pytest.mark.parametrize("holder", ["definition", "project"])
    def test_a_block_deeper_than_ddd_reads_a_value_is_refused_at_the_block(
        self, tree: Path, holder: str
    ) -> None:
        """Past it, the dictionary's serializer gives up writing the block on Windows, 99 levels
        down, where it had checked clean."""
        stated = {"pl": deep_block(65)}
        files = {
            "project.ddd.json": project(
                "P", "a.ddd.json", **({"extensions": stated} if holder == "project" else {})
            ),
            "a.ddd.json": component(
                "A",
                declare("local", "X", **({"extensions": stated} if holder != "project" else {})),
            ),
        }
        where = "project.extensions.pl" if holder == "project" else f"{DEFINITION}.extensions.pl"
        assert self.findings(tree, files) == [("schema", where, BLOCK_TOO_DEEP)]

    def test_a_block_as_deep_as_ddd_reads_a_value_is_carried(self, tree: Path) -> None:
        files = {
            "project.ddd.json": project("P", "a.ddd.json", extensions={"pl": deep_block(64)}),
            "a.ddd.json": component("A", declare("local", "X", extensions={"pl": deep_block(64)})),
        }
        assert self.findings(tree, files) == []

    def test_a_block_too_deep_is_refused_for_its_depth_alone(self, tree: Path) -> None:
        """Before its numbers are looked at, or its plugin's model asked, however deep it goes:
        the walk goes no deeper than the bound."""
        write_plugin(tree / "tools", "carried.py", CARRIED_PLUGIN)
        block = {"weight": "@@", "nested": lists(520, "@@")}
        files = {
            "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/carried.py"]),
            "a.ddd.json": component("A", declare("local", "X", extensions={"pl": block})),
        }
        assert self.findings(tree, self.infinite(files)) == [
            ("schema", f"{DEFINITION}.extensions.pl", BLOCK_TOO_DEEP)
        ]

    def test_the_check_and_ddd_id_each_refuse_a_block_nested_520_levels(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Under a plugin whose model takes any json, each refuses the file in its own words:
        ``ddd check`` at the block, with a ``schema`` error, and ``ddd id`` for having nowhere to
        point in it. Read clean, the file would end the check's analysis at 2, dumping the block."""
        write_plugin(tree / "tools", "carried.py", CARRIED_PLUGIN)
        block = {"nested": lists(520, 0)}
        files = {
            "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/carried.py"]),
            "a.ddd.json": component("A", declare("output", "X", extensions={"pl": block})),
        }
        write_tree(tree, files)
        root = str(tree / "project.ddd.json")
        assert main(["check", root, "-W", "missing-id=ignore"]) == EXIT_FINDINGS
        block_pointer = f"{DEFINITION}.extensions.pl"
        assert f"#{block_pointer}: error[schema]: {BLOCK_TOO_DEEP}" in capsys.readouterr().err
        assert main(["id", "--assign", str(tree / "a.ddd.json")]) == EXIT_FINDINGS
        assert f"not readable as json ({NOWHERE_TO_POINT}), skipped" in capsys.readouterr().err

    def test_a_clean_check_hands_the_dump_only_what_it_writes(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The check and the dump of one project agree: where the check refuses the block, the
        dump writes nothing of it."""
        files = {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "X", extensions={"pl": {"n": "@@"}})),
        }
        write_tree(tree, self.infinite(files))
        relaxed = [part for override in self.RELAXED for part in ("-W", override)]
        root = str(tree / "project.ddd.json")
        assert main(["check", root, *relaxed]) == EXIT_FINDINGS
        assert f"error[schema]: {TOO_LARGE}" in capsys.readouterr().err
        assert main(["dump", root, *relaxed]) == EXIT_FINDINGS
        assert capsys.readouterr().out == ""

    @pytest.mark.parametrize(
        ("array", "asked"),
        [
            (["a", True, None, "b"], 0),
            ([1, 2.5, True, 3, -4], 2),
            ([1, "a"], 2),
        ],
        ids=["text-truth-values-and-null", "numbers", "numbers-beside-text"],
    )
    def test_an_array_of_a_kind_every_writer_carries_is_not_looked_at_element_by_element(
        self, monkeypatch: pytest.MonkeyPatch, array: list[Any], asked: int
    ) -> None:
        """What an array of a million elements costs is a pass over their kinds, and a look at
        the least and the greatest where they are numbers: none for text, truth values and
        ``null``, two for numbers alone, and one for each element where text is among numbers."""
        looked: list[Any] = []
        real = loading_module._not_carried

        def counting(value: Any) -> str | None:
            looked.append(value)
            return real(value)

        monkeypatch.setattr(loading_module, "_not_carried", counting)
        assert list(loading_module._uncarried({"n": array})) == []
        assert len(looked) == asked


class TestPathsAsWritten:
    """A path is read as the author wrote it; expansion is the shell's business."""

    def test_a_name_beginning_with_a_tilde_names_a_file(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``~x.ddd.json`` is not looked for in user ``x``'s home directory."""
        write_tree(tree, {"~x.ddd.json": component("A", declare("local", "X"))})
        monkeypatch.chdir(tree)
        bag = DiagnosticBag()
        assert load_workspace(Path("~x.ddd.json"), bag) is not None, messages(bag)
        assert checks(bag) == []

    def test_resolve_path_leaves_a_tilde_where_it_stands(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tree)
        assert resolve_path(Path("~x.ddd.json")) == resolve_path(tree) / "~x.ddd.json"

    @pytest.mark.parametrize(
        "error",
        [
            OSError(40, "Too many levels of symbolic links"),
            ValueError("embedded null byte"),
            RuntimeError("Symlink loop from 'loop/a.ddd.json'"),
            RecursionError("maximum recursion depth exceeded"),
        ],
        ids=["an-os-error", "a-nul", "a-loop-on-python-3.12", "a-chain-of-links-on-python-3.12"],
    )
    def test_a_path_resolve_raises_on_is_handed_back_as_written(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
    ) -> None:
        """Each exception ``Path.resolve`` raises for a path the system will not resolve, one
        test each, so that none drops out of the one ``except`` unseen: an error its walk does
        not list, on Windows; a NUL, on POSIX; and on python 3.12 a loop of links, which raises
        ``RuntimeError``, and a chain of a thousand, ``RecursionError``."""

        def refuse(self: Path, *args: object, **kwargs: object) -> Path:
            raise error

        monkeypatch.setattr(Path, "resolve", refuse)
        assert resolve_path(tree / "a.ddd.json") == tree / "a.ddd.json"


class TestTheMappingFormOfEnumerators:
    """The shorthand is rewritten into the list the model holds, and the file is not."""

    @staticmethod
    def _with(tree: Path, enumerators: Any) -> DiagnosticBag:
        write_tree(
            tree,
            {
                "a.ddd.json": component(
                    "A",
                    declare(
                        "local",
                        "X",
                        conversion={"kind": "enum", "name": "E", "enumerators": enumerators},
                    ),
                )
            },
        )
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        return bag

    def test_a_bad_value_is_located_at_the_key_that_holds_it(self, tree: Path) -> None:
        """``enumerators[0].value`` named neither a key nor an index the file has."""
        bag = self._with(tree, {"A": "x"})
        assert "definition.conversion.enumerators.A: error[schema]" in messages(bag), messages(bag)

    def test_a_bad_name_is_located_at_the_entry_that_spells_it(self, tree: Path) -> None:
        bag = self._with(tree, {"1bad": 0})
        assert "definition.conversion.enumerators.1bad: error[schema]" in messages(bag), messages(
            bag
        )

    def test_a_bad_name_and_a_bad_value_of_one_entry_are_two_findings(self, tree: Path) -> None:
        """As they are in the list form, where each has a key of its own. The name was told alone,
        and the value once the name was right."""
        found = messages(self._with(tree, {"1bad": "x"})).splitlines()
        at = "definition.conversion.enumerators.1bad: error[schema]: "
        assert [line.partition(at)[2].partition(" (got: ")[2] for line in found] == [
            '"1bad")',
            '"x")',
        ]

    def test_the_second_entry_is_located_at_the_second_key(self, tree: Path) -> None:
        """The i-th key, not the first: a mapping keeps the order it was written in."""
        bag = self._with(tree, {"A": 0, "B": "x"})
        assert "definition.conversion.enumerators.B: error[schema]" in messages(bag), messages(bag)

    def test_the_list_form_is_still_indexed(self, tree: Path) -> None:
        """The control: written as a list, the file does have an ``[1]`` to point at."""
        bag = self._with(tree, [{"name": "A", "value": 0}, {"name": "B", "value": "x"}])
        assert "definition.conversion.enumerators[1].value: error[schema]" in messages(bag), (
            messages(bag)
        )


def test_a_bad_name_of_an_extension_and_a_bad_block_are_two_findings(tree: Path) -> None:
    """Both are at the name, where the file has them. The name was told alone, and the block once
    the name was right."""
    write_tree(tree, {"a.ddd.json": component("A", declare("local", "X", extensions={"Bad": 1}))})
    bag = DiagnosticBag()
    assert load_workspace(tree / "a.ddd.json", bag) is None
    at = "definition.extensions.Bad: error[schema]: "
    assert [line.partition(at)[2] for line in messages(bag).splitlines()] == [
        "String should match pattern '^[a-z][a-z0-9_]*$' (got: \"Bad\")",
        "Input should be an object (got: 1)",
    ]


class TestWhereAWildcardIncludeStartsWalking:
    """A pattern starts where the literal reading of the same entry would join it.

    On Windows a spelling can carry an anchor and still not be absolute: ``/shared/*.json``
    is rooted on whatever drive the process is on, and ``C:*.json`` means "on drive C, in
    whatever directory I am". Taken as the whole base, either made the expansion depend on
    where ``ddd`` was run from, while the same spelling written without a wildcard was
    joined onto the project's own directory - two answers to one question.
    """

    def test_a_relative_pattern_starts_at_the_file_that_names_it(self) -> None:
        assert _pattern_anchor(PurePosixPath("/proj"), PurePosixPath("sub/*.json")) == (
            PurePosixPath("/proj")
        )

    def test_a_posix_rooted_pattern_starts_at_the_root(self) -> None:
        assert _pattern_anchor(PurePosixPath("/proj"), PurePosixPath("/shared/*.json")) == (
            PurePosixPath("/")
        )

    def test_a_windows_rooted_pattern_starts_on_the_project_s_own_drive(self) -> None:
        assert _pattern_anchor(PureWindowsPath("D:/proj"), PureWindowsPath("/shared/*.json")) == (
            PureWindowsPath("D:/")
        )

    def test_a_drive_relative_pattern_starts_where_the_literal_would(self) -> None:
        assert _pattern_anchor(PureWindowsPath("C:/proj"), PureWindowsPath("C:*.json")) == (
            PureWindowsPath("C:/proj")
        )

    def test_a_pattern_on_another_drive_starts_there(self) -> None:
        assert _pattern_anchor(PureWindowsPath("C:/proj"), PureWindowsPath("D:/lib/*.json")) == (
            PureWindowsPath("D:/")
        )


class TestADoubleStarNamesDirectoriesAlone:
    """A ``**`` is a whole path component naming directories, on every python.

    ``Path.glob`` answers a trailing ``**`` with directories alone up to python 3.12 and with
    files too from 3.13, and refuses ``components/**.ddd.json`` before 3.13 where 3.13 reads it
    as ``*.ddd.json``, so one project was ``include-empty`` on one leg and loaded on the next.
    The loader answers before it asks pathlib, so the tests below hold on each leg of the run.
    """

    FILES: ClassVar[dict[str, Any]] = {
        "components/a.ddd.json": component("A", declare("output", "X")),
        "components/deeper/b.ddd.json": component("B", declare("input", "X")),
    }

    def _included(self, tree: Path, pattern: str) -> tuple[list[str], str]:
        dictionary, bag = run_analysis(
            tree, {"project.ddd.json": project("P", pattern), **self.FILES}
        )
        names = [] if dictionary is None else [loaded.name for loaded in dictionary.components]
        return names, messages(bag)

    @pytest.mark.parametrize("pattern", ["components/**", "**", "components/**/**"])
    def test_a_trailing_double_star_matches_no_file(self, tree: Path, pattern: str) -> None:
        names, said = self._included(tree, pattern)
        assert names == []
        assert f"error[include-empty]: pattern '{pattern}' matches no file" in said

    @pytest.mark.parametrize("pattern", ["components/**.ddd.json", "components/a**", "**a.json"])
    def test_a_double_star_among_other_characters_is_refused(
        self, tree: Path, pattern: str
    ) -> None:
        names, said = self._included(tree, pattern)
        assert names == []
        assert (
            f"error[include-empty]: cannot expand pattern '{pattern}': a '**' is a whole "
            "path component, never a part of a name"
        ) in said

    def test_a_double_star_before_a_name_reaches_every_depth(self, tree: Path) -> None:
        names, said = self._included(tree, "components/**/*.ddd.json")
        assert names == ["A", "B"], said

    def test_a_file_two_double_stars_reach_twice_is_one_match(self, tree: Path) -> None:
        """Python 3.13 and later walk ``**/x/**`` once per way into the directory, so the same
        file came back twice there and once before."""
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "x"),
                "components/x/x/z.ddd.json": component("Z"),
            },
        )
        source = tree / "project.ddd.json"
        assert expand_include(source, "components/**/x/**/*.ddd.json") == [
            resolve_path(tree / "components/x/x/z.ddd.json")
        ]
        assert included_files(source, "components/**/x/**/*.ddd.json") == [
            resolve_path(tree / "components/x/x/z.ddd.json")
        ]

    def test_a_double_star_reads_the_same_in_the_entry_a_command_expands(self, tree: Path) -> None:
        write_tree(tree, {"project.ddd.json": project("P", "x"), **self.FILES})
        source = tree / "project.ddd.json"
        assert expand_include(source, "components/**/*.ddd.json") == [
            resolve_path(tree / "components/a.ddd.json"),
            resolve_path(tree / "components/deeper/b.ddd.json"),
        ]
        assert expand_include(source, "components/**") == []
        with pytest.raises(ValueError, match=r"a '\*\*' is a whole path component"):
            expand_include(source, "components/**.ddd.json")


class TestHowAnIncludeEntryIsRead:
    """:func:`~ddd.loading.read_include`, the loader's one reading of an ``includes`` entry, which
    its expansion and ``ddd gui``'s watch both ask: the file it names, tried first, and otherwise a
    pattern walked from its own anchor."""

    def test_an_entry_holding_no_wildcard_names_a_file_there_or_not(self, tree: Path) -> None:
        source = tree / "p.ddd.json"
        elsewhere = tree / "elsewhere" / "a.ddd.json"
        assert read_include(source, "sub/a.ddd.json") == tree / "sub" / "a.ddd.json"
        assert read_include(source, str(elsewhere)) == elsewhere

    def test_an_entry_spelling_a_file_that_is_there_names_it_wildcards_and_all(
        self, tree: Path
    ) -> None:
        write_tree(tree, {"v[2].ddd.json": component("V")})
        assert read_include(tree / "p.ddd.json", "v[2].ddd.json") == tree / "v[2].ddd.json"

    def test_a_pattern_is_walked_from_the_directory_of_the_description_naming_it(
        self, tree: Path
    ) -> None:
        read = read_include(tree / "sub" / "p.ddd.json", "comps/**/*.ddd.json")
        assert isinstance(read, IncludePattern)
        assert (read.base, read.relative.parts) == (tree / "sub", ("comps", "**", "*.ddd.json"))

    def test_an_absolute_pattern_is_walked_from_its_own_anchor(self, tree: Path) -> None:
        pattern = tree / "lib" / "*.ddd.json"
        read = read_include(tree / "sub" / "p.ddd.json", str(pattern))
        assert isinstance(read, IncludePattern)
        assert (read.base, read.relative.parts) == (Path(pattern.anchor), pattern.parts[1:])

    def test_a_trailing_double_star_is_a_pattern(self, tree: Path) -> None:
        """Read as one, naming directories alone, so that its expansion names no file."""
        read = read_include(tree / "p.ddd.json", "comps/**")
        assert isinstance(read, IncludePattern)
        assert read.relative.parts == ("comps", "**")

    @pytest.mark.parametrize("entry", ["comps/**.ddd.json", "a**", "**a/*.ddd.json"])
    def test_a_double_star_among_other_characters_is_refused(self, tree: Path, entry: str) -> None:
        with pytest.raises(ValueError, match=r"a '\*\*' is a whole path component"):
            read_include(tree / "p.ddd.json", entry)


class TestTheSourcesAreListedByCodePoint:
    """``ddd sources`` lists as the loader loads: by the POSIX spelling, whichever platform
    compares paths another way (a ``PureWindowsPath`` compares without regard to case)."""

    def test_a_workspace_of_windows_paths_is_sorted_by_code_point(self, tree: Path) -> None:
        _, bag = run_analysis(tree, {"project.ddd.json": project("P", "*.ddd.json")})
        workspace = load_workspace(tree / "project.ddd.json", bag)
        assert workspace is not None
        names = ["_under", "alpha", "Beta", "p", "Zeta"]
        windows = replace(
            workspace,
            root=PureWindowsPath("C:/proj/p.ddd.json"),
            read_paths=tuple(PureWindowsPath(f"C:/proj/{name}.ddd.json") for name in names),
            plugin_paths=(),
        )
        assert [path.as_posix() for path in windows.sources()] == [
            f"C:/proj/{name}.ddd.json" for name in ("Beta", "Zeta", "_under", "alpha", "p")
        ]


DUMPED_VALUE: dict[str, Any] = {
    "kind": "value_block",
    "datatype": "uint8",
    "conversion": {"kind": "identity"},
    "limits": {"min": 0, "max": 255},
    "shape": [2, 8],
}
"""What a dumped dictionary says of an array of values, but for its name."""


class TestWhatADumpedDictionaryIsToldAboutItself:
    """A dump is read by the same reader a description is, and located the same way.

    The document was not handed to the reporter, so every pointer below the first place was
    judged by its spelling alone - which is how a punctuated key vanished from a finding
    about a description, and the fix for that one did not reach this path.
    """

    @staticmethod
    def _dumped(tree: Path, **extra: Any) -> DiagnosticBag:
        write_tree(tree, {"d.json": {"format": 1, "name": "P", "objects": [], **extra}})
        bag = DiagnosticBag()
        assert load_dictionary(tree / "d.json", bag) is None
        return bag

    def _told(self, tree: Path, **extra: Any) -> list[str]:
        """Each finding, as ``pointer: message``."""
        found = self._dumped(tree, **extra)
        return [f"{finding.location.pointer}: {finding.message}" for finding in found]

    def test_two_malformed_blocks_are_two_findings_naming_their_keys(self, tree: Path) -> None:
        bag = self._dumped(tree, extensions={"a-b": 1, "c-d": 2})
        assert len(bag) == 2, messages(bag)
        assert "d.json#extensions.a-b: error[schema]" in messages(bag), messages(bag)
        assert "d.json#extensions.c-d: error[schema]" in messages(bag), messages(bag)

    def test_a_key_spelled_as_the_kind_of_its_conversion_hides_nothing(self, tree: Path) -> None:
        held = {"conversion": {"kind": "linear", "linear": {"offset": 1}, "offset": []}}
        said = messages(self._dumped(tree, objects=[held]))
        assert "#objects[0].conversion.linear: error[schema]: Extra inputs are not" in said, said
        assert "#objects[0].conversion.offset: error[schema]: Input should be a valid" in said, said

    def test_a_key_spelled_as_a_kind_of_type_is_a_key_of_a_dumped_type(self, tree: Path) -> None:
        """A dictionary lists its structures alone, and its ``types`` are of one kind."""
        said = messages(self._dumped(tree, types=[{"struct": 1, "scalar": 2}]))
        for key in ("struct", "scalar"):
            assert f"#types[0].{key}: error[schema]: Extra inputs are not" in said, said

    @pytest.mark.parametrize(
        ("held", "said"),
        [
            (
                {"objects": [{**DUMPED_VALUE, "name": "X", "conversion": {"factor": 0}}]},
                "objects[0].conversion.factor: factor must not be zero (got: 0)",
            ),
            (
                {"objects": [{**DUMPED_VALUE, "name": "X", "dimensions": ["A"]}]},
                "objects[0].dimensions: 'dimensions' spells 1 dimension(s) but 'shape' has 2; the "
                'two describe the same shape and must agree (got: ["A"])',
            ),
            (
                {"objects": [{**DUMPED_VALUE, "name": "X", "dimensions": ["A", 4]}]},
                "objects[0].dimensions[1]: 'dimensions' spells 4 where 'shape' has 8; the two "
                "describe the same shape and must agree (got: 4)",
            ),
            (
                {"objects": [{**DUMPED_VALUE, "name": "X", "point_counts": "leading"}]},
                "objects[0].point_counts: point_counts is 'leading', but 'value_block' has no axis "
                "points to count; only an axis, a curve or a map can hold one "
                '(got: "leading")',
            ),
            (
                {
                    "instances": [
                        {
                            "name": "V",
                            "type": "S_t",
                            "kind": "measurement",
                            "shape": [2],
                            "dimensions": [3],
                        }
                    ]
                },
                "instances[0].dimensions[0]: 'dimensions' spells 3 where 'shape' has 2; the two "
                "describe the same shape and must agree (got: 3)",
            ),
            (
                {"leaves": [{**DUMPED_VALUE, "path": "V.x", "instance": "V", "dimensions": ["A"]}]},
                "leaves[0].dimensions: 'dimensions' spells 1 dimension(s) but 'shape' has 2; the "
                'two describe the same shape and must agree (got: ["A"])',
            ),
        ],
        ids=["factor", "dimensions", "a-dimension", "point-counts", "an-instance", "a-leaf"],
    )
    def test_a_rule_is_told_at_the_key_it_is_about(
        self, tree: Path, held: dict[str, Any], said: str
    ) -> None:
        assert self._told(tree, **held) == [said]

    @pytest.mark.parametrize(
        ("stated", "said"),
        [
            (
                {"external": "Drv_t"},
                "header: 'external' and 'header' are stated together: the header defines the type",
            ),
            (
                {"external": None, "header": "drv.h"},
                "external: 'external' and 'header' are stated together: the header defines the "
                "type (got: null)",
            ),
            (
                {"external": "Drv_t", "header": "drv.h", "datatype": "uint8", "type": "S_t"},
                "datatype: an external member names no 'datatype' and no 'type'; it is opaque "
                'storage (got: "uint8")',
            ),
            (
                {"external": "Drv_t", "header": "drv.h", "type": "S_t"},
                "type: an external member names no 'datatype' and no 'type'; it is opaque storage "
                '(got: "S_t")',
            ),
            (
                {"datatype": "uint8", "type": "S_t"},
                "datatype: a member states a 'datatype' or a 'type', not both: a value or a "
                'structure (got: "uint8")',
            ),
            (
                {},
                "datatype: a member states one of 'datatype', 'type' and 'external': it holds "
                "something",
            ),
        ],
        ids=[
            "no-header",
            "no-external",
            "a-datatype-of-an-external",
            "a-type-of-an-external",
            "a-datatype-beside-a-type",
            "nothing",
        ],
    )
    def test_what_a_member_holds_is_told_at_the_key_it_is_about(
        self, tree: Path, stated: dict[str, Any], said: str
    ) -> None:
        """A member holds one of three. Of two stated, the finding is at the ``datatype``, which
        the name beside it fixes, and of none at the ``datatype`` too."""
        held = [{"name": "S_t", "members": [{"name": "m", **stated}]}]
        assert self._told(tree, types=held) == [f"types[0].members[0].{said}"]


class TestTheRootsIncludesReplaced:
    def test_the_override_is_what_the_root_includes(self, tmp_path: Path) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A"),
                "b.ddd.json": component("B"),
            },
        )
        workspace = load_workspace(
            tmp_path / "p.ddd.json", DiagnosticBag(), includes=["a.ddd.json"]
        )
        assert workspace is not None
        assert [loaded.name for loaded in workspace.components] == ["A"]

    def test_a_sub_project_keeps_its_own(self, tmp_path: Path) -> None:
        """Applied to every project rather than the root, the override would hand `sub` the
        root's list - `sub.ddd.json` itself - and neither `X` nor `Y` would load."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "sub.ddd.json"),
                "sub.ddd.json": project("Sub", "x.ddd.json", "y.ddd.json"),
                "x.ddd.json": component("X"),
                "y.ddd.json": component("Y"),
            },
        )
        workspace = load_workspace(
            tmp_path / "p.ddd.json", DiagnosticBag(), includes=["sub.ddd.json"]
        )
        assert workspace is not None
        assert sorted(loaded.name for loaded in workspace.components) == ["X", "Y"]

    def test_no_override_reads_the_file(self, tmp_path: Path) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A"),
            },
        )
        workspace = load_workspace(tmp_path / "p.ddd.json", DiagnosticBag())
        assert workspace is not None
        assert [loaded.name for loaded in workspace.components] == ["A"]


class TestWhatEachFileIsReadAs:
    """What the loader keeps of each file it opens, for a caller that asks (``files_read``): the
    fingerprint of the very bytes it parsed, and what their top level says the file is - what
    ``ddd gui`` describes the files of a revision by, rather than reading them again once the
    analysis is over, by when a save may have landed."""

    def test_each_file_opened_is_recorded_whatever_came_of_it(self, tree: Path) -> None:
        latin = b'{"component": {"name": "\xe9"}}'
        write_tree(
            tree,
            {
                "p.ddd.json": project(
                    "P", "a.ddd.json", "missing.ddd.json", "broken.ddd.json", "latin.ddd.json"
                ),
                "a.ddd.json": component("A"),
                "broken.ddd.json": "{ not json",
            },
        )
        (tree / "latin.ddd.json").write_bytes(latin)
        files_read: dict[Path, FileRead] = {}
        assert load_workspace(tree / "p.ddd.json", DiagnosticBag(), files_read=files_read)

        def read(name: str) -> bytes:
            return (tree / name).read_bytes()

        assert files_read == {
            resolve_path(tree / "p.ddd.json"): FileRead(
                fingerprint(read("p.ddd.json")), "project", "P"
            ),
            resolve_path(tree / "a.ddd.json"): FileRead(
                fingerprint(read("a.ddd.json")), "component", "A"
            ),
            resolve_path(tree / "missing.ddd.json"): FileRead(fingerprint(b""), None, None),
            resolve_path(tree / "broken.ddd.json"): FileRead(
                fingerprint(b"{ not json"), None, None
            ),
            resolve_path(tree / "latin.ddd.json"): FileRead(fingerprint(latin), None, None),
        }

    def test_the_root_is_recorded_where_no_workspace_comes_back(self, tree: Path) -> None:
        write_tree(tree, {"t.ddd.json": {"types": []}})
        files_read: dict[Path, FileRead] = {}
        assert load_workspace(tree / "t.ddd.json", DiagnosticBag(), files_read=files_read) is None
        root = resolve_path(tree / "t.ddd.json")
        assert files_read == {root: FileRead(fingerprint(root.read_bytes()), "types", None)}

    @pytest.mark.parametrize(
        ("document", "kind", "name"),
        [
            ({"component": {"name": "A"}}, "component", "A"),
            ({"types": [], "component": {"name": "A"}}, "component", "A"),
            ({"component": {"name": 7}}, "component", None),
            ({"component": 7}, "component", None),
            ({"other": {"name": "A"}}, None, None),
            ([{"component": {"name": "A"}}], None, None),
            (None, None, None),
        ],
        ids=[
            "a kind and its name",
            "the first kind the loader offers, not the first the file spells",
            "a name that is no string",
            "a block that is no object",
            "no kind at all",
            "no object at all",
            "nothing parsed",
        ],
    )
    def test_what_a_document_says_it_is(self, document: Any, kind: str | None, name: str | None):
        assert FileRead.of(b"{}", document) == FileRead(fingerprint(b"{}"), kind, name)

    @pytest.mark.parametrize(
        ("data", "line"),
        [(b'{\r"component": \r}', 3), (b"\xef\xbb", 1)],
        ids=["lines each ended by a carriage return alone", "the start of a byte order mark"],
    )
    def test_the_text_parsed_is_what_reading_the_file_as_text_gives(
        self, tree: Path, data: bytes, line: int
    ) -> None:
        """Read as bytes, to be fingerprinted, and decoded as reading the file as text decodes
        it: a carriage return alone ends a line, and the start of a byte order mark with nothing
        after it is no text at all rather than text that is not utf-8 - so every finding of the
        read stands where it stood."""
        path = tree / "a.ddd.json"
        path.write_bytes(data)
        bag = DiagnosticBag()
        assert load_workspace(path, bag) is None
        (found,) = bag.sorted
        assert found.location is not None
        assert (found.check, found.message, found.location.line, found.location.column) == (
            "json-syntax",
            "Expecting value",
            line,
            1,
        )


class TestAReadThatRunsNoPlugin:
    """``load_workspace(..., run_plugins=False)``, which ``--no-plugins`` reads with: no module a
    description names is imported, each entry naming one is ``plugin-skipped`` where it is written,
    and a block is carried as written."""

    def test_no_module_a_description_names_is_imported(self, tree: Path) -> None:
        root = naming_the_marker(tree)
        bag = DiagnosticBag(SeverityPolicy.from_strings(["missing-id=ignore"]))
        workspace = load_workspace(root, bag, run_plugins=False)
        assert workspace is not None
        assert not ran(tree)
        assert workspace.plugins == ()
        assert workspace.skipped == ("tools/mark.py",)
        assert workspace.project_settings == {}
        assert bag.skipped == ("tools/mark.py",)
        assert bag.registered == {}
        assert [(found.check, found.severity, found.location) for found in bag] == [
            ("plugin-skipped", Severity.WARNING, Location(root.resolve(), "project.plugins[0]"))
        ]
        assert workspace.plugin_paths == ((tree / "tools" / "mark.py").resolve(),)

    def test_each_entry_naming_a_plugin_is_reported_where_it_is_written(self, tree: Path) -> None:
        """Nothing is looked for: a file that is not there is skipped as one that is."""
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "sub/s.ddd.json", plugins=["tools/mark.py"]),
                "sub/s.ddd.json": project(
                    "S", "a.ddd.json", plugins=["../tools/mark.py", "nowhere.py"]
                ),
                "sub/a.ddd.json": component("A", declare("local", "X")),
            },
        )
        bag = DiagnosticBag(SeverityPolicy.from_strings(["missing-id=ignore"]))
        workspace = load_workspace(tree / "p.ddd.json", bag, run_plugins=False)
        assert workspace is not None
        assert [(found.check, found.location) for found in bag.sorted] == [
            ("plugin-skipped", Location(tree / "p.ddd.json", "project.plugins[0]")),
            ("plugin-skipped", Location(tree / "sub" / "s.ddd.json", "project.plugins[0]")),
            ("plugin-skipped", Location(tree / "sub" / "s.ddd.json", "project.plugins[1]")),
        ]
        assert bag.skipped == ("tools/mark.py", "../tools/mark.py", "nowhere.py")
        assert workspace.skipped == bag.skipped
        ran_too = load_workspace(tree / "p.ddd.json", DiagnosticBag())
        assert ran_too is not None and ran_too.skipped == ()

    def test_a_skipped_plugin_s_blocks_reach_the_dictionary_as_written(self, tree: Path) -> None:
        """Neither block is one the plugin's models take, which only the plugin says."""
        root = naming_the_marker(tree, key="one", level="two")
        bag = DiagnosticBag(SeverityPolicy.from_strings(["missing-id=ignore"]))
        workspace = load_workspace(root, bag, run_plugins=False)
        assert workspace is not None
        assert checks(bag) == ["plugin-skipped"]
        dictionary = analyze(workspace, bag)
        assert checks(bag) == ["plugin-skipped"]
        assert dictionary.plugins == ()
        assert dictionary.extensions == {"mark": {"level": "two"}}
        assert [entry.extensions for entry in dictionary.objects] == [{"mark": {"key": "one"}}]
        loaded = DiagnosticBag(SeverityPolicy.from_strings(["missing-id=ignore"]))
        load_workspace(root, loaded)
        assert checks(loaded) == ["schema", "schema"]

    def test_a_block_no_plugin_named_could_own_is_still_unknown(self, tree: Path) -> None:
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "a.ddd.json", extensions={"mark": {}}),
                "a.ddd.json": component("A", declare("local", "X", extensions={"mark": {}})),
            },
        )
        bag = DiagnosticBag(SeverityPolicy.from_strings(["missing-id=ignore"]))
        load_workspace(tree / "p.ddd.json", bag, run_plugins=False)
        assert checks(bag) == ["unknown-extension", "unknown-extension"]
        assert bag.skipped == ()


def enumerated(enumerators: list[dict[str, Any]] | dict[str, int]) -> dict[str, Any]:
    """An enum conversion with these enumerators, in either form the file may write them."""
    return {"kind": "enum", "name": "E", "enumerators": enumerators}


ENUMERATORS = f"{DEFINITION}.conversion.enumerators"
AT_LEAST_ONE = "Input should have at least 1 item, not 0 (got: [])"
LOWEST_ENUMERATOR = -(2**63)
HIGHEST_ENUMERATOR = 2**64 - 1
BELOW_THE_LOWEST = (
    "Input should be greater than or equal to -9223372036854775808 (got: -9223372036854775809)"
)
ABOVE_THE_HIGHEST = (
    "Input should be less than or equal to 18446744073709551615 (got: 18446744073709551616)"
)


class TestTheEdgesOfTheRangesAFileIsHeldTo:
    """Each range the models hold a description to is tried on both of its edges: the last value
    it takes loads with nothing said, and the first it refuses is refused at the key that wrote
    it, in the words a reader gets."""

    @pytest.mark.parametrize(
        ("name", "said"),
        [
            ("a", []),
            ("a" * 128, []),
            ("", [f'{DEFINITION}.name: String should have at least 1 character (got: "")']),
        ],
        ids=["one-character", "128-characters", "none"],
    )
    def test_a_name_is_one_to_128_characters(self, tree: Path, name: str, said: list[str]) -> None:
        assert declared(tree, written_out(name=name)) == said

    @pytest.mark.parametrize(
        ("enumerators", "said"),
        [
            ([{"name": "A", "value": 0}], []),
            ({"A": 0}, []),
            ([], [f"{ENUMERATORS}: {AT_LEAST_ONE}"]),
        ],
        ids=["listed", "mapped", "none-listed"],
    )
    def test_an_enum_names_at_least_one_enumerator(
        self, tree: Path, enumerators: list[dict[str, Any]] | dict[str, int], said: list[str]
    ) -> None:
        assert declared(tree, written_out(conversion=enumerated(enumerators))) == said

    @pytest.mark.parametrize(
        ("section", "said"),
        [
            (".", None),
            ("", 'String should have at least 1 character (got: "")'),
        ],
        ids=["one-character", "none"],
    )
    def test_a_section_is_named_by_at_least_one_character(
        self, tree: Path, section: str, said: str | None
    ) -> None:
        sections = {"sections": [{"section": section, "access": "read-write", "alignment": 1}]}
        files = {"project.ddd.json": project("P", "s.ddd.json"), "s.ddd.json": sections}
        assert refused(tree, files) == ([] if said is None else [f"sections[0].section: {said}"])

    @pytest.mark.parametrize(
        ("alignment", "pointer", "said"),
        [
            (1, "", None),
            (2**63, "", None),
            (0, ".alignment", "Input should be greater than or equal to 1 (got: 0)"),
            (
                2**64 - 1,
                ".alignment",
                "alignment 18446744073709551615 is not a power of two (got: 18446744073709551615)",
            ),
            (
                2**64,
                ".alignment",
                "Input should be less than or equal to 18446744073709551615 "
                "(got: 18446744073709551616)",
            ),
        ],
        ids=["one", "highest-power-of-two", "zero", "highest-number", "one-past-it"],
    )
    def test_an_alignment_is_a_power_of_two_inside_the_64_bits(
        self, tree: Path, alignment: int, pointer: str, said: str | None
    ) -> None:
        """One is the lowest alignment and 2**63 the highest power of two; the highest number
        64 bits hold is read to the end and said not to be a power of two, and one more is said
        to be past what 64 bits hold."""
        sections = {"sections": [{"section": ".a", "access": "read-write", "alignment": alignment}]}
        files = {"project.ddd.json": project("P", "s.ddd.json"), "s.ddd.json": sections}
        assert refused(tree, files) == ([] if said is None else [f"sections[0]{pointer}: {said}"])

    def test_a_header_of_one_character_is_a_spelling(self, tree: Path) -> None:
        external = {"types": [{"type": "external", "name": "Handle_t", "header": "a"}]}
        files = {"project.ddd.json": project("P", "t.ddd.json"), "t.ddd.json": external}
        assert refused(tree, files) == []

    def test_a_plugin_is_looked_for_as_a_module_by_one_character(self, tree: Path) -> None:
        files = {"project.ddd.json": project("P", plugins=["p"])}
        assert refused(tree, files) == [
            "project.plugins[0]: plugin 'p' is not an importable module"
        ]

    @pytest.mark.parametrize(
        ("raster", "said"),
        [
            ("r", []),
            ("a" * 8, []),
            ("", [f'{DEFINITION}.raster: String should have at least 1 character (got: "")']),
            (
                "a" * 9,
                [
                    f"{DEFINITION}.raster: String should have at most 8 characters "
                    '(got: "aaaaaaaaa")'
                ],
            ),
        ],
        ids=["one-character", "eight-characters", "none", "nine-characters"],
    )
    def test_a_raster_is_named_by_one_to_eight_characters(
        self, tree: Path, raster: str, said: list[str]
    ) -> None:
        assert declared(tree, written_out(raster=raster)) == said

    @pytest.mark.parametrize(
        ("name", "said"),
        [
            ("T", []),
            ("", ['types[0].name: String should have at least 1 character (got: "")']),
        ],
        ids=["one-character", "none"],
    )
    def test_a_type_is_named_by_at_least_one_character(
        self, tree: Path, name: str, said: list[str]
    ) -> None:
        scalar = {
            "types": [{"type": "scalar", "name": name, "datatype": "uint8", "conversion": {}}]
        }
        files = {"project.ddd.json": project("P", "t.ddd.json"), "t.ddd.json": scalar}
        assert refused(tree, files) == said

    @pytest.mark.parametrize(
        ("size", "said"),
        [
            (1, None),
            (2**64 - 1, None),
            (0, "Input should be greater than or equal to 1 (got: 0)"),
            (-1, "Input should be greater than or equal to 1 (got: -1)"),
            (
                2**64,
                "Input should be less than or equal to 18446744073709551615 "
                "(got: 18446744073709551616)",
            ),
        ],
        ids=["one", "highest", "zero", "negative", "one-past-the-highest"],
    )
    def test_a_dimension_is_a_number_from_one_to_the_highest_64_bits_hold(
        self, tree: Path, size: int, said: str | None
    ) -> None:
        """The same range for the dimension of an array, of a member and of an axis, which the
        analysis weighs against what DDD carries only once it has loaded."""
        wanted = [] if said is None else [f"{DEFINITION}.dimensions[0]: {said}"]
        assert declared(tree, written_out(kind="value_block", dimensions=[size])) == wanted
        wanted = [] if said is None else [f"{DEFINITION}.size: {said}"]
        assert declared(tree, written_out(kind="axis", size=size)) == wanted

    @pytest.mark.parametrize(
        ("value", "said"),
        [
            (LOWEST_ENUMERATOR, None),
            (HIGHEST_ENUMERATOR, None),
            (LOWEST_ENUMERATOR - 1, BELOW_THE_LOWEST),
            (HIGHEST_ENUMERATOR + 1, ABOVE_THE_HIGHEST),
        ],
        ids=["lowest", "highest", "one-below", "one-above"],
    )
    def test_an_enumerator_is_a_value_of_64_bits_either_way_round(
        self, tree: Path, value: int, said: str | None
    ) -> None:
        """From the lowest ``sint64`` to the highest ``uint64``, whichever form lists it."""
        listed = declared(tree, written_out(conversion=enumerated([{"name": "A", "value": value}])))
        mapped = declared(tree, written_out(conversion=enumerated({"A": value})))
        if said is None:
            assert (listed, mapped) == ([], [])
        else:
            assert listed == [f"{ENUMERATORS}[0].value: {said}"]
            assert mapped == [f"{ENUMERATORS}.A: {said}"]
