"""Tests for reading the file tree."""

from __future__ import annotations

import codecs
import json
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

import pytest

from conftest import (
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
    write_tree,
)
from ddd.analysis import analyze
from ddd.cli import EXIT_FINDINGS, main
from ddd.diagnostics import Diagnostic, DiagnosticBag, Location, Severity, SeverityPolicy
from ddd.loading import (
    NESTED_TOO_DEEPLY,
    FileRead,
    _pattern_anchor,
    fingerprint,
    load_dictionary,
    load_workspace,
    parse_json_text,
    resolve_path,
)
from test_plugins import naming_the_marker, ran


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
    assert workspace.components[1].parents == ("Top", "Sub")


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
    """A checkout under a directory whose name carries a bracket - ``C:/work/proj [v2]``, a
    copy Windows or a user names that way - made every include of the collected project file
    match nothing and every build fail: the cmake module writes its includes as literal
    absolute paths, and a path carrying one of ``*``, ``?`` or ``[`` was read as a pattern.
    A name that is a file is that file, whatever characters are in it."""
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
    """6:M4. What python's reader takes and DDD's refuses - a key spelled twice, ``NaN``,
    ``Infinity``, a number no double holds - was reported at the file alone: a file of a thousand
    declarations, each with a ``name``, left the reader to find the one spelling it twice, which is
    the very cost the refusal exists to spare. A second parse that holds each refusal where it
    meets it, rather than raising, finds the place, and the finding points at it."""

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
        ],
        ids=[
            "an object closes before the value after it is read",
            "a value read before its object closes, in the spelling json drops",
            "a value in the spelling json keeps",
            "the first key to come back, not the first written",
            "the whole text",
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


class TestASecondByteOrderMark:
    """6:M3. One byte order mark is read past, as Windows editors write one; a second is left at
    the head of the text, where python's reader refused it with advice on which codec to decode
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
    """6:M3. python converts at most 4,300 digits to an integer by default, and its reader refused
    a longer whole number with advice for a programmer: ``json-syntax`` at the file alone. Such a
    number is past 64 bits, which SPEC 3 refuses as ``schema`` where it is written. It is refused
    there by the loader, quoting none of its digits, and the file is read no further: no stand-in
    for the number reaches a model, a block, a plugin or a dump."""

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
        whose refusal of such a number was python's advice to raise the interpreter's bound: each
        now says what the loader says of it."""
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

    def test_two_malformed_blocks_in_one_definition_are_two_findings(self, tree: Path) -> None:
        """One finding per place, and these are two places: the reader who fixes the first
        used to run again to meet the second."""
        bag = self._under_a_definition(tree, {"a-b": 1, "c-d": 2})
        assert len(bag) == 2, messages(bag)
        assert "definition.extensions.a-b: error[schema]" in messages(bag), messages(bag)
        assert "definition.extensions.c-d: error[schema]" in messages(bag), messages(bag)

    def test_two_blocks_named_after_variants_are_two_findings(self, tree: Path) -> None:
        bag = self._under_a_definition(tree, {"map": [1], "axis": [2]})
        assert len(bag) == 2, messages(bag)
        assert "definition.extensions.map: error[schema]" in messages(bag), messages(bag)
        assert "definition.extensions.axis: error[schema]" in messages(bag), messages(bag)

    def test_two_plainly_named_blocks_are_still_two_findings(self, tree: Path) -> None:
        """The control: a key nothing mistakes for a tag was reported twice all along."""
        bag = self._under_a_definition(tree, {"aa": 1, "bb": 2})
        assert len(bag) == 2, messages(bag)

    def test_two_malformed_blocks_on_the_project_are_two_findings(self, tree: Path) -> None:
        write_tree(
            tree,
            {"project.ddd.json": {"project": {"name": "P", "extensions": {"a-b": 1, "c-d": 2}}}},
        )
        bag = DiagnosticBag()
        load_workspace(tree / "project.ddd.json", bag)
        assert len(bag) == 2, messages(bag)
        assert "project.extensions.a-b: error[schema]" in messages(bag), messages(bag)
        assert "project.extensions.c-d: error[schema]" in messages(bag), messages(bag)


class TestPathsAsWritten:
    """A path is read as the author wrote it; expansion is the shell's business."""

    def test_a_name_beginning_with_a_tilde_names_a_file(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``~x.ddd.json`` used to be looked for in user ``x``'s home directory."""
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

    def test_two_malformed_blocks_are_two_findings_naming_their_keys(self, tree: Path) -> None:
        bag = self._dumped(tree, extensions={"a-b": 1, "c-d": 2})
        assert len(bag) == 2, messages(bag)
        assert "d.json#extensions.a-b: error[schema]" in messages(bag), messages(bag)
        assert "d.json#extensions.c-d: error[schema]" in messages(bag), messages(bag)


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
    """1:I15. ``load_workspace(..., run_plugins=False)``, which ``--no-plugins`` reads with: no
    module a description names is imported, each entry naming one is ``plugin-skipped`` where it
    is written, and a block is carried as written."""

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
