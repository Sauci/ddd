"""The reader that every a2l of the suite goes through, ``tests/a2l_reader.py``, held to the texts
it has to answer.

A rule that finds a fault in a sound file stops the whole suite, and one that finds none anywhere
holds nothing. So each rule has the smallest text that breaks it, which it answers with one
sentence and the others with none, and one text that holds what a file may hold breaks none.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from a2l_reader import a2l_blocks, a2l_lines, faults, line_of, read_a2l

SOUND = r"""/* Device.a2l: a comment may say /begin GROUP, and hold one " */
ASAP2_VERSION 1 61 // and so may this one: /end PROJECT "

/begin PROJECT Device "a \"quoted\" word, a \\ and /end PROJECT"
  /begin HEADER "of // and /*"
    PROJECT_NO Device
  /end HEADER

  /begin MODULE Device ""
/begin A2ML
  block "IF_DATA" taggedunion if_data { "XCP" struct { uint; }; };
/end A2ML
/begin COMPU_METHOD CM_Theirs "" RAT_FUNC "%8.3" "V" COEFFS 0 1 0 0 0 1 /end COMPU_METHOD
/begin MEASUREMENT Theirs "" UWORD CM_Elsewhere 0 0 0 1 MATRIX_DIM 2 /end MEASUREMENT
EPK "1.0"

    /begin MOD_COMMON ""
      BYTE_ORDER MSB_LAST
    /end MOD_COMMON

    /begin IF_DATA XCP
      MATRIX_DIM 1
      /begin AXIS_DESCR COM_AXIS Nowhere NoMethod
      /end AXIS_DESCR
    /end IF_DATA

    /begin RECORD_LAYOUT RL
      FNC_VALUES 1 UWORD ROW_DIR DIRECT
    /end RECORD_LAYOUT

    /begin COMPU_VTAB Mode "" TAB_VERB 1
      0 "OFF"
    /end COMPU_VTAB

    /begin COMPU_METHOD Mode ""
      TAB_VERB "%8.0" ""
      COMPU_TAB_REF Mode
    /end COMPU_METHOD

    /begin MEASUREMENT Speed "" UWORD CM_Theirs 0 0 0 1
      ECU_ADDRESS 0x00000000
      MATRIX_DIM 4 1 1
      /begin IF_DATA XCP
        MATRIX_DIM 1
        /begin AXIS_DESCR COM_AXIS Nowhere NoMethod
        /end AXIS_DESCR
      /end IF_DATA
    /end MEASUREMENT

    /begin MEASUREMENT Cells[1].raw "" UWORD NO_COMPU_METHOD 0 0 0 1
    /end MEASUREMENT

    /begin AXIS_PTS Ax ""
      0x00000000 Speed RL 0 Mode 2 0 1
    /end AXIS_PTS

    /begin AXIS_PTS Ay ""
      0x00000000 NO_INPUT_QUANTITY RL 0 NO_COMPU_METHOD 2 0 1
    /end AXIS_PTS

    /begin CHARACTERISTIC Table ""
      MAP 0x00000000 RL 0 NO_COMPU_METHOD 0 1
      /begin AXIS_DESCR
        COM_AXIS Speed Mode 2 0 1
        AXIS_PTS_REF Ax
      /end AXIS_DESCR
      /begin AXIS_DESCR
        COM_AXIS NO_INPUT_QUANTITY NO_COMPU_METHOD 2 0 1
        AXIS_PTS_REF Ay
      /end AXIS_DESCR
    /end CHARACTERISTIC

    /begin GROUP Speed ""
      ROOT
      /begin REF_MEASUREMENT
        Speed Cells[1].raw
      /end REF_MEASUREMENT
      /begin REF_CHARACTERISTIC
        Ax Ay Table
      /end REF_CHARACTERISTIC
    /end GROUP

  /end MODULE

/end PROJECT
"""
"""An a2l holding what the reader passes over or lets pass: comments of both kinds and a string's
escapes, each with a keyword in it; a fragment before the ``MOD_COMMON``, with a word outside its
blocks, a measurement that names a conversion that the file does not define, and a conversion that
a measurement of ddd's takes; an ``IF_DATA`` that two rules would refuse, among the records and in
one; the two words that stand for no name; and one name for a measurement and a group, another for
a conversion and its table, each pair in two spaces."""


def module(*lines: str) -> str:
    """The smallest a2l with ``lines`` in its module, the first of them on line 3."""
    return "\n".join(
        ['/begin PROJECT P ""', '/begin MODULE P ""', *lines, "/end MODULE /end PROJECT"]
    )


LAYOUT = "/begin RECORD_LAYOUT RL /end RECORD_LAYOUT"

COMMON = '/begin MOD_COMMON "" /end MOD_COMMON'

RANGES = '/begin COMPU_VTAB_RANGE V "" 1 0 1 "LOW" /end COMPU_VTAB_RANGE'

NUMBERS = '/begin COMPU_TAB V "" TAB_INTP 1 0 0 /end COMPU_TAB'


def measurement(name: str = "X", conversion: str = "NO_COMPU_METHOD", *more: str) -> str:
    return (
        f'/begin MEASUREMENT {name} "" UWORD {conversion} 0 0 0 1 {" ".join(more)} /end MEASUREMENT'
    )


def parameter(name: str = "P", *, layout: str = "RL", conversion: str = "NO_COMPU_METHOD") -> str:
    return (
        f'/begin CHARACTERISTIC {name} "" VALUE 0x0 {layout} 0 {conversion} 0 1 /end CHARACTERISTIC'
    )


def axis(
    name: str = "Ax", given: str = "NO_INPUT_QUANTITY", layout: str = "RL", conversion: str = ""
) -> str:
    conversion = conversion or "NO_COMPU_METHOD"
    return f'/begin AXIS_PTS {name} "" 0x0 {given} {layout} 0 {conversion} 2 0 1 /end AXIS_PTS'


def curve(
    given: str = "NO_INPUT_QUANTITY", conversion: str = "NO_COMPU_METHOD", over: str = "Ax"
) -> str:
    descr = (
        f"/begin AXIS_DESCR COM_AXIS {given} {conversion} 2 0 1 AXIS_PTS_REF {over} /end AXIS_DESCR"
    )
    return (
        f'/begin CHARACTERISTIC C "" CURVE 0x0 RL 0 NO_COMPU_METHOD 0 1 {descr} /end CHARACTERISTIC'
    )


def conversion(table: str) -> str:
    """The conversion ``CM`` through the table that ``table`` names, which may name none."""
    return f'/begin COMPU_METHOD CM "" TAB_VERB "%8.0" "" COMPU_TAB_REF {table} /end COMPU_METHOD'


def group(measured: str = "", adjusted: str = "") -> str:
    lists = f"/begin REF_MEASUREMENT {measured} /end REF_MEASUREMENT" if measured else ""
    if adjusted:
        lists += f" /begin REF_CHARACTERISTIC {adjusted} /end REF_CHARACTERISTIC"
    return f'/begin GROUP G "" ROOT {lists} /end GROUP'


class TestASoundFile:
    def test_has_no_fault(self) -> None:
        assert faults(SOUND) == []

    def test_has_none_behind_the_mark_that_says_how_it_is_encoded(self) -> None:
        assert faults("\N{BYTE ORDER MARK}" + SOUND) == []

    def test_reads_its_strings_back_as_they_were_before_they_were_escaped(self) -> None:
        (project,) = a2l_blocks(SOUND, "PROJECT")
        assert project.strings == ['a "quoted" word, a \\ and /end PROJECT']
        assert [block.name for block in a2l_blocks(SOUND, "MEASUREMENT")] == [
            "Theirs",
            "Speed",
            "Cells[1].raw",
        ]

    def test_has_its_lines_compared_whole(self) -> None:
        assert "PROJECT_NO Device" in a2l_lines(SOUND)
        assert "PROJECT_NO Dev" not in a2l_lines(SOUND)


class TestEachFaultIsOneSentence:
    """The smallest text with the fault, and the one sentence it is answered with; and where a
    rule draws a line, the text on the other side of it, answered with none."""

    @pytest.mark.parametrize(
        ("text", "said"),
        [
            pytest.param(
                module('/begin GROUP A ""', "/end MEASUREMENT"),
                "line 4: /end MEASUREMENT closes the GROUP opened at line 3",
                id="closed-by-another-keyword",
            ),
            pytest.param('/begin PROJECT P ""', "line 1: PROJECT is never closed", id="left-open"),
            pytest.param(
                '/begin PROJECT P "',
                "line 1: a string opened in PROJECT is never closed",
                id="a-string-left-open",
            ),
            pytest.param(
                "/* P.a2l",
                "line 1: a comment opened in the file is never closed",
                id="a-comment-left-open",
            ),
            pytest.param(
                module() + "\nEPK",
                "line 4: the file goes on after the end of PROJECT",
                id="a-word-after-the-end",
            ),
            pytest.param(
                "/end MODULE\n" + module(),
                "line 1: /end MODULE closes no block",
                id="an-end-before-the-project",
            ),
            pytest.param(
                module() + "\n/end PROJECT",
                "line 4: /end PROJECT closes no block",
                id="an-end-after-the-end",
            ),
            pytest.param(
                module('/begin GROUP A ""'),
                "line 4: /end MODULE closes the GROUP opened at line 3",
                id="an-end-missing",
            ),
            pytest.param(
                '/begin PROJECT P ""\n/begin MODULE P ""',
                "line 2: MODULE is never closed",
                id="two-left-open",
            ),
            pytest.param(
                '/begin PROJECT P ""\n/end',
                "line 2: /end names no block",
                id="an-end-as-the-last-word",
            ),
            pytest.param(
                "ASAP2_VERSION 1 61",
                "line 1: the file holds no PROJECT with a MODULE in it",
                id="no-project",
            ),
        ],
    )
    def test_of_the_blocks(self, text: str, said: str) -> None:
        assert faults(text) == [said]

    @pytest.mark.parametrize(
        ("text", "said"),
        [
            pytest.param(
                module(COMMON, group(), "ROOT"),
                "line 5: MODULE P holds 'ROOT' outside every block",
                id="a-word-after-a-record",
            ),
            pytest.param(
                module("ROOT"),
                "line 3: MODULE P holds 'ROOT' outside every block",
                id="a-word-in-a-module-with-no-mod-common",
            ),
            pytest.param(
                '/begin PROJECT P ""\n/begin MODULE P "" /end MODULE\nROOT\n/end PROJECT',
                "line 3: PROJECT P holds 'ROOT' outside every block",
                id="a-word-in-the-project",
            ),
            pytest.param(
                '/begin PROJECT P\n/begin HEADER "" /end HEADER\nROOT\n'
                '/begin MODULE P "" /end MODULE\n/end PROJECT',
                "line 3: PROJECT P holds 'ROOT' outside every block",
                id="a-word-after-a-block-in-a-project-that-lacks-its-text",
            ),
        ],
    )
    def test_of_the_words_outside_every_block(self, text: str, said: str) -> None:
        assert faults(text) == [said]

    @pytest.mark.parametrize(
        ("text", "said"),
        [
            pytest.param(
                module(COMMON, measurement(), "ECU_ADDRESS 0x00000000"),
                ["line 5: MODULE P holds 'ECU_ADDRESS' outside every block"],
                id="two-words-in-one-run",
            ),
            pytest.param(
                module(COMMON, group(), "ROOT", measurement(), "ECU_ADDRESS 0x00000000"),
                [
                    "line 5: MODULE P holds 'ROOT' outside every block",
                    "line 7: MODULE P holds 'ECU_ADDRESS' outside every block",
                ],
                id="two-runs-with-a-block-between",
            ),
            pytest.param(
                module(COMMON, '/BEGIN GROUP G "" ROOT', "/END GROUP"),
                ["line 4: MODULE P holds '/BEGIN' outside every block"],
                id="a-record-opened-in-capitals-over-two-lines",
            ),
        ],
    )
    def test_of_the_words_once_for_each_run(self, text: str, said: list[str]) -> None:
        """Words with no block between them, on one line or over several, are answered once, by the
        first of them."""
        assert faults(text) == said

    def test_of_the_words_none_for_the_fragments(self) -> None:
        """What stands before the ``MOD_COMMON`` is the fragment's, which a project writes."""
        assert faults(module('EPK "1.0"', COMMON)) == []

    def test_of_the_words_none_for_a_fragment_that_holds_a_mod_common(self) -> None:
        """The part that ddd writes starts at the last ``MOD_COMMON``, its own, which follows the
        fragment: what stands after a ``MOD_COMMON`` that the fragment holds is still the
        fragment's."""
        assert faults(module(COMMON, 'EPK "1.0"', COMMON)) == []

    @pytest.mark.parametrize(
        ("lines", "said"),
        [
            pytest.param(
                [LAYOUT, measurement(), parameter("X")],
                "line 5: CHARACTERISTIC X has the name of the MEASUREMENT at line 4",
                id="a-measurement-and-a-characteristic",
            ),
            pytest.param(
                [LAYOUT, axis("X"), measurement()],
                "line 5: MEASUREMENT X has the name of the AXIS_PTS at line 4",
                id="an-axis-and-a-measurement",
            ),
            pytest.param(
                [measurement(), measurement()],
                "line 4: MEASUREMENT X has the name of the MEASUREMENT at line 3",
                id="two-measurements",
            ),
            pytest.param(
                ['/begin COMPU_METHOD CM "" IDENTICAL "%8.0" "" /end COMPU_METHOD'] * 2,
                "line 4: COMPU_METHOD CM has the name of the COMPU_METHOD at line 3",
                id="two-conversions",
            ),
            pytest.param(
                ['/begin COMPU_VTAB V "" TAB_VERB 1 0 "OFF" /end COMPU_VTAB'] * 2,
                "line 4: COMPU_VTAB V has the name of the COMPU_VTAB at line 3",
                id="two-tables",
            ),
            pytest.param(
                [RANGES, '/begin COMPU_VTAB V "" TAB_VERB 1 0 "OFF" /end COMPU_VTAB'],
                "line 4: COMPU_VTAB V has the name of the COMPU_VTAB_RANGE at line 3",
                id="a-table-of-ranges-and-a-table-of-words",
            ),
            pytest.param(
                [RANGES, NUMBERS],
                "line 4: COMPU_TAB V has the name of the COMPU_VTAB_RANGE at line 3",
                id="a-table-of-ranges-and-a-table-of-numbers",
            ),
            pytest.param(
                [LAYOUT, LAYOUT],
                "line 4: RECORD_LAYOUT RL has the name of the RECORD_LAYOUT at line 3",
                id="two-layouts",
            ),
            pytest.param(
                [group(), group()],
                "line 4: GROUP G has the name of the GROUP at line 3",
                id="two-groups",
            ),
            pytest.param(
                [measurement(), '/begin MOD_COMMON "" /end MOD_COMMON', measurement()],
                "line 5: MEASUREMENT X has the name of the MEASUREMENT at line 3",
                id="one-of-the-fragment-and-one-of-ddd",
            ),
        ],
    )
    def test_of_the_names(self, lines: list[str], said: str) -> None:
        assert faults(module(*lines)) == [said]

    @pytest.mark.parametrize(
        ("lines", "said"),
        [
            pytest.param(
                [measurement(conversion="CM")],
                "line 3: MEASUREMENT X names 'CM' as its conversion, and no COMPU_METHOD has "
                "that name",
                id="a-conversion",
            ),
            pytest.param(
                [measurement(conversion="NO_INPUT_QUANTITY")],
                "line 3: MEASUREMENT X names 'NO_INPUT_QUANTITY' as its conversion, and no "
                "COMPU_METHOD has that name",
                id="no-input-for-a-conversion",
            ),
            pytest.param(
                [LAYOUT, parameter(conversion="CM")],
                "line 4: CHARACTERISTIC P names 'CM' as its conversion, and no COMPU_METHOD has "
                "that name",
                id="the-conversion-of-a-characteristic",
            ),
            pytest.param(
                [LAYOUT, axis(conversion="CM")],
                "line 4: AXIS_PTS Ax names 'CM' as its conversion, and no COMPU_METHOD has that "
                "name",
                id="the-conversion-of-an-axis",
            ),
            pytest.param(
                [parameter(layout="Nowhere")],
                "line 3: CHARACTERISTIC P names 'Nowhere' as its record layout, and no "
                "RECORD_LAYOUT has that name",
                id="a-record-layout",
            ),
            pytest.param(
                [axis(layout="Nowhere")],
                "line 3: AXIS_PTS Ax names 'Nowhere' as its record layout, and no RECORD_LAYOUT "
                "has that name",
                id="the-record-layout-of-an-axis",
            ),
            pytest.param(
                [LAYOUT, axis(given="Speed")],
                "line 4: AXIS_PTS Ax names 'Speed' as its input, and no MEASUREMENT has that name",
                id="an-input",
            ),
            pytest.param(
                [LAYOUT, parameter("Speed"), axis(given="Speed")],
                "line 5: AXIS_PTS Ax names 'Speed' as its input, and no MEASUREMENT has that name",
                id="a-characteristic-for-an-input",
            ),
            pytest.param(
                [LAYOUT, axis(given="NO_COMPU_METHOD")],
                "line 4: AXIS_PTS Ax names 'NO_COMPU_METHOD' as its input, and no MEASUREMENT has "
                "that name",
                id="no-conversion-for-an-input",
            ),
            pytest.param(
                [LAYOUT, axis(), curve(given="Speed")],
                "line 5: CHARACTERISTIC C names 'Speed' as its input, and no MEASUREMENT has that "
                "name",
                id="the-input-of-an-axis-description",
            ),
            pytest.param(
                [LAYOUT, axis(), curve(conversion="CM")],
                "line 5: CHARACTERISTIC C names 'CM' as its conversion, and no COMPU_METHOD has "
                "that name",
                id="the-conversion-of-an-axis-description",
            ),
            pytest.param(
                [LAYOUT, measurement("Ax"), curve()],
                "line 5: CHARACTERISTIC C names 'Ax' as its axis, and no AXIS_PTS has that name",
                id="an-axis",
            ),
            pytest.param(
                [conversion("V")],
                "line 3: COMPU_METHOD CM names 'V' as its table, and no COMPU_VTAB, "
                "COMPU_VTAB_RANGE or COMPU_TAB has that name",
                id="a-table",
            ),
            pytest.param(
                [conversion("")],
                "line 3: COMPU_METHOD CM names '' as its table, and no COMPU_VTAB, "
                "COMPU_VTAB_RANGE or COMPU_TAB has that name",
                id="a-table-reference-that-ends-its-block",
            ),
            pytest.param(
                [LAYOUT, curve(over="")],
                "line 4: CHARACTERISTIC C names '' as its axis, and no AXIS_PTS has that name",
                id="an-axis-reference-that-ends-its-block",
            ),
            pytest.param(
                [LAYOUT, parameter(), group(measured="P")],
                "line 5: GROUP G names 'P' as one of its measurements, and no MEASUREMENT has "
                "that name",
                id="a-parameter-among-the-measurements",
            ),
            pytest.param(
                [measurement(), group(adjusted="X")],
                "line 4: GROUP G names 'X' as one of its parameters, and no CHARACTERISTIC or "
                "AXIS_PTS has that name",
                id="a-measurement-among-the-parameters",
            ),
            pytest.param(
                ['/begin MEASUREMENT X "" UWORD /end MEASUREMENT'],
                "line 3: MEASUREMENT X names '' as its conversion, and no COMPU_METHOD has that "
                "name",
                id="a-record-cut-short",
            ),
        ],
    )
    def test_of_the_references(self, lines: list[str], said: str) -> None:
        assert faults(module(*lines)) == [said]

    @pytest.mark.parametrize("table", [RANGES, NUMBERS], ids=["of-ranges", "of-numbers"])
    def test_of_the_references_none_for_a_table_of_another_kind(self, table: str) -> None:
        """A conversion's table may be any of three kinds."""
        assert faults(module(table, conversion("V"))) == []

    @pytest.mark.parametrize(
        ("dimensions", "said"),
        [
            pytest.param("4 1", "2 numbers", id="two"),
            pytest.param("4", "1 number", id="one"),
            pytest.param("0x4 1", "2 numbers", id="two-one-of-them-in-hex"),
        ],
    )
    def test_of_the_counts(self, dimensions: str, said: str) -> None:
        text = module(measurement("X", "NO_COMPU_METHOD", "MATRIX_DIM", dimensions))
        assert faults(text) == [f"line 3: the MATRIX_DIM of MEASUREMENT X has {said}, fewer than 3"]

    def test_of_the_counts_none_for_more_numbers_than_three(self) -> None:
        """An object of more dimensions than the three that ASAP2 1.6.1 has room for has every
        one of them written, for a 1.7 reader, as ``docs/a2l.rst`` shows of ``Cube``."""
        text = module(measurement("X", "NO_COMPU_METHOD", "MATRIX_DIM", "5 4 3 2"))
        assert faults(text) == []

    def test_of_the_counts_none_for_a_number_in_hex(self) -> None:
        """The format writes a number in decimal or in hexadecimal."""
        text = module(measurement("X", "NO_COMPU_METHOD", "MATRIX_DIM", "0x4 1 1"))
        assert faults(text) == []


class TestTheLineAFaultNames:
    @pytest.mark.parametrize(
        ("text", "said"),
        [
            pytest.param(
                "\N{BYTE ORDER MARK}" + '/begin PROJECT P "" ROOT\n'
                '/begin MODULE P "" /end MODULE /end PROJECT',
                '/begin PROJECT P "" ROOT',
                id="the-first-behind-the-mark-that-says-how-the-text-is-encoded",
            ),
            pytest.param(
                module(COMMON, "ROOT").replace("\n", "\r\n"),
                "ROOT",
                id="one-that-ends-in-a-carriage-return",
            ),
            pytest.param("", "", id="the-first-of-a-text-that-holds-nothing"),
        ],
    )
    def test_is_quoted_as_a_person_reads_it(self, text: str, said: str) -> None:
        """The words of the line that a fault names, as a person reads them in the file: the mark
        that says how a text is encoded and a carriage return are no words of it, and a text that
        holds nothing has a first line that holds nothing."""
        (fault,) = faults(text)
        assert line_of(text, fault) == said


class TestAFileAnotherProcessWrote:
    def test_is_read_as_its_text(self, tmp_path: Path) -> None:
        path = tmp_path / "Device.a2l"
        path.write_text("\N{BYTE ORDER MARK}" + SOUND, encoding="utf-8")
        assert read_a2l(path) == "\N{BYTE ORDER MARK}" + SOUND

    def test_with_a_fault_fails_the_test_naming_the_file(self, tmp_path: Path) -> None:
        path = tmp_path / "Device.a2l"
        path.write_text(module(measurement(conversion="CM")), encoding="utf-8")
        with pytest.raises(AssertionError) as failed:
            read_a2l(path)
        assert str(failed.value).splitlines()[:2] == [
            "Device.a2l:",
            "line 3: MEASUREMENT X names 'CM' as its conversion, and no COMPU_METHOD has that name",
        ]


INNER = """
import threading
from unittest import mock

from conftest import DEMO
from ddd.cli import EXIT_OK, main


def test_one_that_writes_a_conversion_no_file_defines(monkeypatch, tmp_path):
    monkeypatch.setattr("ddd.backends.a2l.model.NO_COMPU_METHOD", "CM_Nowhere")
    assert main(["generate", "a2l", str(DEMO), "-o", str(tmp_path)]) == EXIT_OK


def test_one_after_it_that_writes_a_sound_file(tmp_path):
    assert main(["generate", "a2l", str(DEMO), "-o", str(tmp_path)]) == EXIT_OK


LET_GO = threading.Event()
STARTED = []
ENDED_WITH = []


def render(into):
    LET_GO.wait()
    with mock.patch("ddd.backends.a2l.model.NO_COMPU_METHOD", "CM_Nowhere"):
        ENDED_WITH.append(main(["generate", "a2l", str(DEMO), "-o", str(into)]))


def test_one_that_starts_a_thread_that_renders_once_let_go(tmp_path):
    STARTED.append(threading.Thread(target=render, args=(tmp_path,), daemon=True))
    STARTED[0].start()


def test_one_that_lets_the_thread_go_and_waits_for_it():
    LET_GO.set()
    STARTED[0].join()
    assert ENDED_WITH == [EXIT_OK]
"""
"""Tests of a pytest of their own. The first breaks the a2l that a run of ``ddd`` writes, and the
run is asked to succeed all the same, which it does; the next writes a sound one. Then one starts a
thread that waits to be let go before it breaks the a2l of a run in the same way, and the test
after it lets the thread go and waits for it to end; that run is asked to succeed too."""


class TestEveryA2lMadeInTheProcessOfATest:
    def test_is_read_and_its_fault_ends_in_an_error_the_test_running_as_it_is_made(
        self, tmp_path: Path
    ) -> None:
        """Run in a pytest of its own with this suite's ``conftest`` as a plugin: what is held is
        the order of what pytest does, which no test can see from inside its own run. Its
        temporary directories are under this test's own, where no other run numbers or clears
        them. The error names the reader, quotes the line that a fault names as the file holds
        it, and names the test, and its stage, that was running when the file was made. A thread
        may make the file while a test other than the one that started it runs, so a file made off
        the main thread names that thread as well."""
        tests = Path(__file__).resolve().parent
        (tmp_path / "test_inner.py").write_text(INNER, encoding="utf-8")
        source = tests.parent / "src"
        own = ["-p", "conftest", "-p", "no:cacheprovider", "--basetemp", str(tmp_path / "inner")]
        finished = subprocess.run(
            [sys.executable, "-m", "pytest", *own, "-rE", "test_inner.py"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "PYTHONPATH": os.pathsep.join([str(source), str(tests)])},
        )
        printed = finished.stdout
        assert finished.returncode == 1, printed + finished.stderr
        *_, summary = printed.splitlines()
        assert summary.strip("= ").startswith("4 passed, 2 errors in "), printed
        assert "ERROR test_inner.py::test_one_that_writes_a_conversion_no_file_defines" in printed
        assert "ERROR test_inner.py::test_one_that_lets_the_thread_go_and_waits_for_it" in printed
        assert "the reader of tests/a2l_reader.py finds a fault in an a2l:" in printed
        said = re.search(
            r"DemoDevice\.a2l, line (\d+): MEASUREMENT \S+ names 'CM_Nowhere' as its conversion, "
            r"and no COMPU_METHOD has that name",
            printed,
        )
        assert said, printed
        # pytest gives each test's directory a second name, a link that ends in "current".
        made = (tmp_path / "inner").glob("test_one_that_writes_a_conv*/DemoDevice.a2l")
        (written,) = {path.resolve() for path in made}
        lines = written.read_text(encoding="utf-8").removeprefix("\N{BYTE ORDER MARK}").split("\n")
        shown = [line.removeprefix("E").strip() for line in printed.splitlines()]
        at = next(place for place, line in enumerate(shown) if said[0] in line)
        assert shown[at + 1 : at + 3] == [
            f"the line: {lines[int(said[1]) - 1].strip()}",
            "made in: test_inner.py::test_one_that_writes_a_conversion_no_file_defines (call)",
        ], printed
        # Python numbers the threads it names itself, in the order they are made.
        stamps = dict.fromkeys(
            re.sub(r"Thread-\d+", "Thread-N", line) for line in shown if line.startswith("made in:")
        )
        assert list(stamps) == [
            "made in: test_inner.py::test_one_that_writes_a_conversion_no_file_defines (call)",
            "made in: test_inner.py::test_one_that_lets_the_thread_go_and_waits_for_it (call), "
            "in the thread Thread-N (render)",
        ], printed
