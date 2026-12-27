"""Tests for the generated c code."""

from __future__ import annotations

import ast
import contextlib
import errno
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, ClassVar

import pytest

import ddd.backends.base as base
from conftest import (
    DEMO,
    EXAMPLES,
    compiled,
    component,
    created_while_resolved,
    declare,
    directory_link,
    project,
    render_files,
    run_analysis,
)
from ddd import editing
from ddd.backends import (
    MANIFEST_NAME,
    A2lBackend,
    A2lOptions,
    GeneratedFile,
    Manifest,
    RemovalError,
    WriteResult,
    WriteStatus,
    render,
    write,
)
from ddd.backends.c.literals import component_guard
from ddd.ir import DataDictionary
from ddd.models.reserved import is_reserved_identifier
from ddd.paths import Files


def generate(tree: Path, files: dict[str, Any], **options: Any) -> dict[str, str]:
    dictionary, bag = run_analysis(tree, files)
    assert dictionary is not None, [d.render() for d in bag]
    assert not bag.has_errors, [d.render() for d in bag]
    rendered = render_files(dictionary, tree / "gen", **options)
    return {file.path.name: file.content for file in rendered}


def simple(*declarations: dict[str, Any], name: str = "A") -> dict[str, Any]:
    return {
        "project.ddd.json": project("P", "a.ddd.json"),
        "a.ddd.json": component(name, *declarations, description="the component"),
    }


def recorded(artefact: str, content: str) -> dict[str, str]:
    """The manifest's entry of a file holding ``content``, written for ``artefact``: the artefact,
    and a SHA-256 of the file's bytes."""
    return {"artefact": artefact, "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()}


class TestGlobalDefinitionFile:
    def test_scalar_definition(self, tree: Path) -> None:
        files = generate(tree, simple(declare("local", "Speed", "uint16", init=7)))
        assert "uint16_t Speed = 7U;" in files["ddd_globals.c"]
        assert 'include "ddd_globals.h"' in files["ddd_globals.c"]

    def test_without_init_no_initialiser_is_emitted(self, tree: Path) -> None:
        files = generate(tree, simple(declare("local", "Speed", "uint16")))
        assert "uint16_t Speed;" in files["ddd_globals.c"]

    def test_volatile(self, tree: Path) -> None:
        files = generate(tree, simple(declare("local", "Speed", "uint16", volatile=True)))
        assert "volatile uint16_t Speed;" in files["ddd_globals.c"]

    def test_signed_negative_and_float_literals(self, tree: Path) -> None:
        files = generate(
            tree,
            simple(
                declare("local", "A", "sint16", init=-400),
                declare("local", "B", "float32", init=1.5),
                declare("local", "C", "float64", init=2),
                declare("local", "D", "boolean", init=True),
                declare("local", "E", "uint64", init=5),
                declare("local", "F", "sint64", init=-5),
            ),
        )
        source = files["ddd_globals.c"]
        assert "int16_t A = -400;" in source
        assert "float B = 1.5F;" in source
        assert "double C = 2.0;" in source
        # 1 rather than true: the word would need <stdbool.h> before C23, and a project on
        # AUTOSAR's Platform_Types has TRUE instead; the numeral needs no header anywhere.
        assert "bool D = 1;" in source
        assert "uint64_t E = 5ULL;" in source
        assert "int64_t F = -5LL;" in source

    def test_one_dimensional_array(self, tree: Path) -> None:
        declaration = declare("local", "A", "uint8", dimensions=[3], init=[1, 2, 3])
        files = generate(tree, simple(declaration))
        assert "uint8_t A[3] = { 1U, 2U, 3U };" in files["ddd_globals.c"]

    def test_long_array_is_wrapped(self, tree: Path) -> None:
        files = generate(tree, simple(declare("local", "A", "uint8", dimensions=[10], init=1)))
        source = files["ddd_globals.c"]
        assert "uint8_t A[10] = {\n    1U, 1U, 1U, 1U, 1U, 1U, 1U, 1U,\n    1U, 1U\n};" in source

    def test_two_dimensional_array(self, tree: Path) -> None:
        files = generate(
            tree, simple(declare("local", "A", "sint8", dimensions=[2, 2], init=[[1, 2], [3, 4]]))
        )
        assert "int8_t A[2][2] = {\n    { 1, 2 },\n    { 3, 4 }\n};" in files["ddd_globals.c"]

    def test_a_value_written_once_fills_every_element_of_an_array_of_two_dimensions(
        self, tree: Path
    ) -> None:
        """In c the first dimension of ``T[2][3]`` counts its rows and the last the elements of
        each row. Neither array here is square."""
        files = generate(
            tree,
            simple(
                declare("local", "Wide", "uint8", dimensions=[2, 3], init=7),
                declare("local", "Tall", "uint8", dimensions=[3, 2], init=7),
            ),
        )
        source = files["ddd_globals.c"]
        assert "uint8_t Wide[2][3] = {\n    { 7U, 7U, 7U },\n    { 7U, 7U, 7U }\n};" in source
        assert (
            "uint8_t Tall[3][2] = {\n    { 7U, 7U },\n    { 7U, 7U },\n    { 7U, 7U }\n};" in source
        )

    def test_condition_wraps_the_definition(self, tree: Path) -> None:
        files = generate(
            tree, simple(declare("local", "A", condition="defined(FEATURE_X) && VERSION > 2"))
        )
        source = files["ddd_globals.c"]
        assert "#if defined(FEATURE_X) && VERSION > 2\n" in source
        assert "#endif /* defined(FEATURE_X) && VERSION > 2 */" in source
        assert source.index("#if ") < source.index("uint8_t A;") < source.index("#endif /*")

    def test_description_and_unit_become_a_comment(self, tree: Path) -> None:
        files = generate(tree, simple(declare("local", "A", description="Flow rate", unit="l/min")))
        assert "/** Flow rate [l/min] */" in files["ddd_globals.c"]

    def test_comment_end_marker_is_escaped(self, tree: Path) -> None:
        files = generate(tree, simple(declare("local", "A", description="a */ b")))
        assert "/** a * / b */" in files["ddd_globals.c"]

    def test_comment_start_marker_is_escaped(self, tree: Path) -> None:
        """``/*`` inside a comment is an error under the flag set the repository compiles with.

        ``-Wcomment`` is in ``-Wall`` and reports ``"/*" within comment``; with ``-Werror``
        beside it, one description ending up in every header and in the definition file takes
        the whole build down. The end marker was already defused for the other half of the
        same reason.
        """
        files = generate(tree, simple(declare("local", "A", description="opens /* inside")))
        assert "/** opens / * inside */" in files["ddd_globals.c"]
        assert "/*" not in files["ddd_globals.c"].split("/** opens", 1)[1].split("*/", 1)[0]

    def test_overlapping_markers_leave_neither_behind(self, tree: Path) -> None:
        """``/*/`` is both markers over one ``*``; defusing either one alone re-forms the other."""
        files = generate(tree, simple(declare("local", "A", description="a /*/ b")))
        assert "/** a / * / b */" in files["ddd_globals.c"]

    def test_a_unit_is_defused_like_a_description(self, tree: Path) -> None:
        files = generate(tree, simple(declare("local", "A", description="Rate", unit="/*")))
        assert "/** Rate [/ *] */" in files["ddd_globals.c"]

    def test_variables_are_grouped_by_owning_component(self, tree: Path) -> None:
        files = generate(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X")),
                "b.ddd.json": component("B", declare("input", "X"), declare("local", "Y")),
            },
        )
        source = files["ddd_globals.c"]
        assert source.index("uint8_t X;") < source.index("uint8_t Y;")
        assert source.count("uint8_t X;") == 1


class TestTypesHeader:
    def test_enum_typedef(self, tree: Path) -> None:
        files = generate(
            tree,
            simple(
                declare(
                    "local",
                    "Mode",
                    conversion={
                        "kind": "enum",
                        "name": "Mode_t",
                        "enumerators": [
                            {"name": "OFF", "value": 0, "description": "switched off"},
                            {"name": "ON", "value": 1},
                        ],
                    },
                )
            ),
        )
        header = files["ddd_types.h"]
        assert "typedef enum\n{\n    OFF = 0, /**< switched off */\n    ON = 1\n} Mode_t;" in header

    def test_stdbool_is_included_only_when_needed_and_stdint_always(self, tree: Path) -> None:
        """``model.needs_stdint`` still answers whether a datatype of the project asks for
        the header; the example template includes it either way. Every other generated header
        includes the type header and nothing else, so a type header holding nothing leaves
        those headers holding nothing too, and ``-Wpedantic`` refuses an empty translation
        unit - which a project whose objects are all floating point gets from a type header
        that includes ``<stdint.h>`` only when asked. The answers are written out by a types
        header of the test's own, which includes each standard header only where
        ``model.needs_stdint`` or ``model.needs_stdbool`` says the project needs it."""
        assert "#include <stdint.h>" in generate(tree, simple(declare("local", "A")))["ddd_types.h"]
        only_bool = generate(tree, simple(declare("local", "A", "boolean")))["ddd_types.h"]
        assert "#include <stdint.h>" in only_bool
        assert "#include <stdbool.h>" in only_bool
        only_floats = generate(tree, simple(declare("local", "A", "float32")))["ddd_types.h"]
        assert "#include <stdint.h>" in only_floats
        assert "#include <stdbool.h>" not in only_floats

        own = tree / "own"
        own.mkdir()
        (own / "ddd_types.h.jinja2").write_text(
            "{% if model.needs_stdint %}\n#include <stdint.h>\n{% endif %}\n"
            "{% if model.needs_stdbool %}\n#include <stdbool.h>\n{% endif %}\n",
            encoding="utf-8",
        )

        def included(*declarations: dict[str, Any]) -> tuple[bool, bool]:
            files = generate(tree, simple(*declarations), template_dir=own, emit_a2l=False)
            header = files["ddd_types.h"]
            return "#include <stdint.h>" in header, "#include <stdbool.h>" in header

        assert included(declare("local", "A")) == (True, False)
        assert included(declare("local", "A", "boolean")) == (False, True)
        assert included(declare("local", "A", "float32")) == (False, False)
        assert included(declare("local", "A", "float32"), declare("local", "B", "sint64")) == (
            True,
            False,
        )

    def test_include_guard(self, tree: Path) -> None:
        """The template writes its own guard; the model only normalises the spelling."""
        files = generate(tree, simple(declare("local", "A")))
        assert "#ifndef DDD_TYPES_H" in files["ddd_types.h"]
        assert "#endif /* DDD_TYPES_H */" in files["ddd_types.h"]


class TestComponentHeaders:
    def test_only_the_own_interface_is_visible(self, tree: Path) -> None:
        files = generate(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Shared"), declare("local", "Hidden")
                ),
                "b.ddd.json": component("B", declare("input", "Shared")),
            },
        )
        assert "Shared" in files["B.h"]
        assert "Hidden" not in files["B.h"]
        assert "Hidden" in files["A.h"]

    def test_sections(self, tree: Path) -> None:
        files = generate(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Out"), declare("local", "Own")),
                "b.ddd.json": component("B", declare("input", "Out")),
            },
        )
        header = files["A.h"]
        assert "extern uint8_t Out;" in header
        assert "extern uint8_t Own;" in header
        assert "/* outputs - written by A" in header
        assert "/* locals - owned exclusively by A */" in header
        assert "/* inputs" not in header

    def test_input_mentions_the_producer(self, tree: Path) -> None:
        files = generate(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("Producer", declare("output", "X")),
                "b.ddd.json": component("Consumer", declare("input", "X")),
            },
        )
        assert "extern uint8_t X;  /* produced by Producer */" in files["Consumer.h"]

    def test_an_input_is_declared_as_its_producer_defines_it(self, tree: Path) -> None:
        files = generate(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X")),
                "b.ddd.json": component("B", declare("input", "X")),
            },
        )
        assert "extern uint8_t X;" in files["B.h"]
        assert "extern uint8_t X;" in files["A.h"]
        assert "const" not in files["B.h"]
        assert "const" not in files["ddd_globals.c"]

    def test_empty_component_gets_a_header(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            {"project.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": component("A")},
        )
        assert dictionary is not None
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        assert "This component declares no global variable." in files["A.h"]

    def test_header_uses_the_own_condition(self, tree: Path) -> None:
        files = generate(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X", condition="defined(F)")),
                "b.ddd.json": component("B", declare("input", "X", condition="defined(F)")),
            },
        )
        assert "#if defined(F)" in files["B.h"]


class TestWriting:
    def test_create_update_and_unchanged(self, tree: Path) -> None:
        dictionary, _ = run_analysis(tree, simple(declare("local", "A")))
        assert dictionary is not None
        first = write(render_files(dictionary, tree / "gen"))
        assert {result.status for result in first} == {WriteStatus.CREATED}
        assert (tree / "gen" / "ddd_globals.c").is_file()

        # An unchanged file is not rewritten, so its mtime survives a rerun untouched - what
        # lets a build system that watches mtimes tell the ninja module depends on skip work a
        # rerun did not actually change; see test_cmake.py. Stamped to a sentinel well in the
        # past, rather than read straight after the first write, because two writes close
        # enough together can land on the same clock tick and match by coincidence even when
        # the second one did rewrite the file - a rewrite would replace the sentinel with a
        # fresh time, which is what makes this a real check rather than a flaky one.
        generated = tree / "gen" / "ddd_globals.c"
        stamp = generated.stat().st_mtime_ns - 10**10
        os.utime(generated, ns=(stamp, stamp))
        second = write(render_files(dictionary, tree / "gen"))
        assert {result.status for result in second} == {WriteStatus.UNCHANGED}
        assert generated.stat().st_mtime_ns == stamp

        (tree / "gen" / "ddd_globals.c").write_text("stale", encoding="utf-8")
        third = write(render_files(dictionary, tree / "gen"))
        assert any(
            result.status is WriteStatus.UPDATED and result.path.name == "ddd_globals.c"
            for result in third
        )

    def test_dry_run_writes_nothing(self, tree: Path) -> None:
        dictionary, _ = run_analysis(tree, simple(declare("local", "A")))
        assert dictionary is not None
        results = write(render_files(dictionary, tree / "gen"), dry_run=True)
        assert {result.status for result in results} == {WriteStatus.CREATED}
        assert not (tree / "gen").exists()

    def test_a_file_of_the_reader_s_own_beside_a_target_is_left_alone(self, tree: Path) -> None:
        """``.tmp`` is a suffix people give real files; the staging suffix is one nobody else
        picks. A run stages over its own leftovers and deletes them on the way out, so a
        neighbour it staged onto would be silently destroyed - which is why it stages onto a
        name no artefact and no hand-written file carries."""
        dictionary, _ = run_analysis(tree, simple(declare("local", "A")))
        assert dictionary is not None
        out = tree / "gen"
        out.mkdir()
        neighbour = out / "ddd_globals.c.tmp"
        neighbour.write_text("mine\n", encoding="utf-8")
        write(render_files(dictionary, out))
        assert neighbour.read_text(encoding="utf-8") == "mine\n"

    def test_a_failed_replace_undoes_an_earlier_creation_in_the_same_call(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Two files; the second's rename onto its target is refused. The first one's replace had
        already gone through by then - undoing it too is what makes the failure all-or-nothing,
        rather than leaving the caller with one of the two files it asked for and no sign that the
        run, as a whole, did not succeed. The rename is refused by hand here: a directory, which
        refuses it on every system, is written through. It is refused with an error of the disk,
        which the writer does not try again: a refusal of access is tried again on Windows, and the
        run would wait out every try there, a second, before the failure this is about."""
        out = tree / "gen"
        out.mkdir()
        first = GeneratedFile(out / "first.h", "first\n")
        blocked = out / "second.h"
        second = GeneratedFile(blocked, "second\n")
        real = Path.replace

        def refused(path: Path, target: Path) -> Path:
            if target == blocked:
                raise OSError(errno.EIO, "Input/output error", str(path))
            return real(path, target)

        monkeypatch.setattr(Path, "replace", refused)
        with pytest.raises(OSError) as excinfo:
            write([first, second])
        # The path a reader recognises is the target they asked for, not the sibling
        # temporary file the failure actually happened on.
        assert excinfo.value.filename == str(blocked)
        assert not first.path.exists()
        assert not any(out.glob("*.ddd-staging"))

    def test_a_failed_replace_leaves_an_earlier_update_in_its_new_state(self, tree: Path) -> None:
        """Unlike a fresh file, an updated one cannot be undone: its old bytes are already
        gone once its own replace has gone through, so the new content is what a later
        failure leaves behind - the one window write() documents as accepted rather than
        solved."""
        out = tree / "gen"
        out.mkdir()
        (out / "first.h").write_text("old\n", encoding="utf-8")
        first = GeneratedFile(out / "first.h", "new\n")
        blocked = out / "second.h"
        blocked.mkdir()
        second = GeneratedFile(blocked, "second\n")

        with pytest.raises(OSError):
            write([first, second])
        assert (out / "first.h").read_text(encoding="utf-8") == "new\n"
        assert not any(out.glob("*.ddd-staging"))

    def test_a_failed_write_removes_its_own_partial_temporary(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A temporary is recorded for cleanup before it is written, not after: a write that
        fails once the file already exists on disk - a full disk partway through, an I/O
        error - would leave that staging file behind, unrecorded and so never unlinked. The
        stage is made by ``os.open``, where the failure is made here, part of it written."""
        out = tree / "gen"
        out.mkdir()
        first = GeneratedFile(out / "first.h", "first\n")
        second = GeneratedFile(out / "second.h", "second\n")
        real = os.open

        def flaky(path: Any, flags: int, mode: int = 0o777) -> int:
            descriptor = real(path, flags, mode)
            if Path(path).name == "second.h.ddd-staging":
                os.write(descriptor, b"sec")
                os.close(descriptor)
                raise OSError(errno.ENOSPC, "No space left on device")
            return descriptor

        monkeypatch.setattr(base.os, "open", flaky)

        with pytest.raises(OSError) as excinfo:
            write([first, second])
        assert excinfo.value.filename == str(second.path)
        assert not first.path.exists()
        assert not second.path.exists()
        assert not any(out.glob("*.ddd-staging"))

    def test_a_failed_replace_names_only_the_real_target(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A failed ``Path.replace`` sets ``filename`` to the staging file it renamed from and
        ``filename2`` to the target it could not replace - forced here, rather than provoked,
        because which ``OSError`` a blocked rename actually raises reads differently by
        platform. ``write()`` overwrites ``filename`` with the target, so a reader sees the
        path they typed, and drops ``filename2`` rather than leave it naming that same target
        a second time; pinning ``str(error)`` is what would show a regression to either half
        as a diff, rather than only to a ``.filename`` assertion a stray ``.filename2``
        would not affect."""
        out = tree / "gen"
        out.mkdir()
        first = GeneratedFile(out / "first.h", "first\n")
        second = GeneratedFile(out / "second.h", "second\n")
        real_replace = Path.replace

        def refuse(path: Path, target: Path) -> Path:
            if target.name == "second.h":
                error = OSError(errno.EACCES, "Access is denied", str(path))
                error.filename2 = str(target)
                raise error
            return real_replace(path, target)

        monkeypatch.setattr(Path, "replace", refuse)

        with pytest.raises(OSError) as excinfo:
            write([first, second])
        assert str(excinfo.value) == f"[Errno 13] Access is denied: {str(second.path)!r}"

    def test_files_use_unix_line_endings(self, tree: Path) -> None:
        dictionary, _ = run_analysis(tree, simple(declare("local", "A")))
        assert dictionary is not None
        write(render_files(dictionary, tree / "gen"))
        assert b"\r\n" not in (tree / "gen" / "ddd_globals.c").read_bytes()

    def test_a2l_can_be_switched_off(self, tree: Path) -> None:
        files = generate(tree, simple(declare("local", "A")), emit_a2l=False)
        assert not any(name.endswith(".a2l") for name in files)

    def test_a_component_may_not_overwrite_a_shared_file(self, tree: Path) -> None:
        """A component named after a shared file is refused, and the message says who by."""
        with pytest.raises(ValueError, match=r"c backend would write 'ddd_types\.h' twice"):
            generate(tree, simple(declare("local", "A"), name="ddd_types"))


class TestARefusalOfAccessIsTriedAgain:
    """Windows refuses to rename a file over another, or to take one away, while another handle
    holds it, and a file written a moment ago is held so now and then by something else on the
    machine, which lets go within milliseconds. Each rename and each removal of the writer is tried
    again while it is refused access, as the edit engine tries a description's: tried once,
    ``ddd generate`` would fail so on its manifest and on its artefacts, with ``Access is denied``.
    Three tries are made in all here, the pauses between them recorded rather than slept - the
    writer's own, patched where it sleeps, so that no other thread's sleep is taken for one of
    them."""

    @pytest.fixture
    def pauses(self, monkeypatch: pytest.MonkeyPatch) -> list[float]:
        found: list[float] = []
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(base, "REPLACE_TRIES", 3)
        monkeypatch.setattr(base, "time", SimpleNamespace(sleep=found.append))
        return found

    def test_an_artefact_held_twice_is_renamed_into_place_at_the_third_try(
        self, tree: Path, pauses: list[float], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        out = tree / "gen"
        file = GeneratedFile(out / "a.h", "a\n")
        real = Path.replace
        tries: list[Path] = []

        def held_twice(path: Path, target: Path) -> Path:
            tries.append(target)
            if len(tries) < 3:
                raise PermissionError(errno.EACCES, "Access is denied")
            return real(path, target)

        monkeypatch.setattr(Path, "replace", held_twice)
        assert write([file]) == [WriteResult(file.path, WriteStatus.CREATED)]
        assert file.path.read_text(encoding="utf-8") == "a\n"
        assert tries == [file.path] * 3
        assert pauses == [0.02, 0.02]
        assert [entry.name for entry in out.iterdir()] == ["a.h"]

    def test_the_manifest_is_tried_again_as_an_artefact_is(
        self, tree: Path, pauses: list[float], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        out = tree / "gen"
        real = Path.replace
        tries: list[str] = []

        def manifest_held_twice(path: Path, target: Path) -> Path:
            tries.append(target.name)
            if target.name == MANIFEST_NAME and tries.count(MANIFEST_NAME) < 3:
                raise PermissionError(errno.EACCES, "Access is denied")
            return real(path, target)

        monkeypatch.setattr(Path, "replace", manifest_held_twice)
        write([GeneratedFile(out / "a.h", "a\n", "c")], manifest=Manifest(out, ["c"]))
        assert tries == ["a.h", MANIFEST_NAME, MANIFEST_NAME, MANIFEST_NAME]
        assert json.loads((out / MANIFEST_NAME).read_text(encoding="utf-8"))["files"] == {
            "a.h": recorded("c", "a\n")
        }
        assert pauses == [0.02, 0.02]

    def test_a_file_no_longer_generated_is_taken_away_at_the_third_try(
        self, tree: Path, pauses: list[float], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        out = tree / "gen"
        a = GeneratedFile(out / "a.h", "a\n", "c")
        write([a, GeneratedFile(out / "b.h", "b\n", "c")], manifest=Manifest(out, ["c"]))
        real = Path.unlink
        tries: list[Path] = []

        def held_twice(path: Path, missing_ok: bool = False) -> None:
            if path.name == "b.h":
                tries.append(path)
                if len(tries) < 3:
                    raise PermissionError(errno.EACCES, "Access is denied")
            real(path, missing_ok)

        monkeypatch.setattr(Path, "unlink", held_twice)
        results = write([a], manifest=Manifest(out, ["c"]))
        assert WriteResult(out / "b.h", WriteStatus.REMOVED) in results
        assert not (out / "b.h").exists()
        assert tries == [out / "b.h"] * 3
        assert pauses == [0.02, 0.02]

    def test_a_file_held_past_every_try_fails_the_run_and_leaves_nothing_of_it(
        self, tree: Path, pauses: list[float], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        out = tree / "gen"
        first = GeneratedFile(out / "first.h", "first\n")
        second = GeneratedFile(out / "second.h", "second\n")
        real = Path.replace
        tries: list[Path] = []

        def second_held(path: Path, target: Path) -> Path:
            if target.name == "second.h":
                tries.append(target)
                raise PermissionError(errno.EACCES, "Access is denied")
            return real(path, target)

        monkeypatch.setattr(Path, "replace", second_held)
        with pytest.raises(PermissionError) as refused:
            write([first, second])
        assert refused.value.filename == str(second.path)
        assert tries == [second.path] * 3
        assert pauses == [0.02, 0.02]
        assert list(out.iterdir()) == []

    def test_what_a_failed_run_takes_back_is_tried_again(
        self, tree: Path, pauses: list[float], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A run that fails takes away its stages and the targets it created, and a hold on one
        of them must not leave it in the directory for good."""
        out = tree / "gen"
        first = GeneratedFile(out / "first.h", "first\n")
        second = GeneratedFile(out / "second.h", "second\n")
        real_replace = Path.replace
        real_unlink = Path.unlink
        removals: list[str] = []

        def full(path: Path, target: Path) -> Path:
            if target.name == "second.h":
                raise OSError(errno.ENOSPC, "No space left on device")
            return real_replace(path, target)

        def held_once(path: Path, missing_ok: bool = False) -> None:
            removals.append(path.name)
            if removals.count(path.name) == 1:
                raise PermissionError(errno.EACCES, "Access is denied")
            real_unlink(path, missing_ok)

        monkeypatch.setattr(Path, "replace", full)
        monkeypatch.setattr(Path, "unlink", held_once)
        with pytest.raises(OSError, match="No space left on device"):
            write([first, second])
        assert list(out.iterdir()) == []
        assert removals.count("first.h") == 2
        assert removals.count("second.h" + base.STAGING_SUFFIX) == 2

    def test_a_failure_that_is_no_refusal_of_access_is_not_tried_again(
        self, tree: Path, pauses: list[float], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A hold lets go; a full disk does not."""
        file = GeneratedFile(tree / "gen" / "a.h", "a\n")
        tries: list[Path] = []

        def full(path: Path, target: Path) -> Path:
            tries.append(target)
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(Path, "replace", full)
        with pytest.raises(OSError, match="No space left on device"):
            write([file])
        assert tries == [file.path]
        assert pauses == []

    def test_a_directory_at_a_target_refuses_the_write_without_a_wait(
        self, tree: Path, pauses: list[float], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Windows refuses a rename onto a directory as it refuses one onto a file another handle
        holds, so a run that renamed onto one would wait out every try, a second, before the same
        failure. A directory is no regular file, and is written through: the write through it is
        refused at once and not tried again, and the file the run created before it is taken back.
        Windows' refusal of a rename onto a directory is made here on every system, should one be
        tried."""
        out = tree / "gen"
        blocked = out / "second.h"
        blocked.mkdir(parents=True)
        real = Path.replace
        tries: list[Path] = []

        def as_windows_renames(path: Path, target: Path) -> Path:
            if target.is_dir():
                tries.append(target)
                raise PermissionError(errno.EACCES, "Access is denied")
            return real(path, target)

        monkeypatch.setattr(Path, "replace", as_windows_renames)
        with pytest.raises(OSError) as refused:
            write([GeneratedFile(out / "first.h", "first\n"), GeneratedFile(blocked, "second\n")])
        assert refused.value.filename == str(blocked)
        assert tries == []
        assert pauses == []
        assert [entry.name for entry in out.iterdir()] == ["second.h"]

    def test_elsewhere_a_refusal_is_final_at_once(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Posix: a rename or a removal there waits on no reader, so it is made once."""
        pauses: list[float] = []
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setattr(base, "REPLACE_TRIES", 3)
        monkeypatch.setattr(base, "time", SimpleNamespace(sleep=pauses.append))
        file = GeneratedFile(tree / "gen" / "a.h", "a\n")
        tries: list[Path] = []

        def held(path: Path, target: Path) -> Path:
            tries.append(target)
            raise PermissionError(errno.EACCES, "Permission denied")

        monkeypatch.setattr(Path, "replace", held)
        with pytest.raises(PermissionError):
            write([file])
        assert tries == [file.path]
        assert pauses == []

    def test_on_windows_a_file_is_tried_fifty_times_a_fiftieth_of_a_second_apart(self) -> None:
        """The edit engine's count, and its reason: the hold lets go within milliseconds."""
        assert base.REPLACE_TRIES == 50
        assert base.REPLACE_PAUSE == 0.02

    def test_the_count_and_the_pause_are_the_edit_engine_s_own(self) -> None:
        """The writer keeps a copy of the edit engine's loop, which its module may not import,
        and the two copies are one rule: one count of tries on Windows, one pause. The engine's
        count is read off the line that sets it, as Windows reads that line, so that the two
        copies are held together on every system and not on Windows alone."""
        source = ast.parse(Path(editing.__file__).read_text(encoding="utf-8"))
        (count,) = (
            statement.value
            for statement in source.body
            if isinstance(statement, ast.AnnAssign)
            and isinstance(statement.target, ast.Name)
            and statement.target.id == "REPLACE_TRIES"
        )
        assert isinstance(count, ast.IfExp)
        assert ast.unparse(count.test) == "os.name == 'nt'"
        on_windows = ast.literal_eval(count.body)
        assert (on_windows, editing.REPLACE_PAUSE) == (base.REPLACE_TRIES, base.REPLACE_PAUSE)


class TestAnInterruptedWriteTakesBackWhatItMade:
    """An interrupt takes back what a failure takes back - every stage, and every target the run
    created - and goes on as the interrupt it is: taken back by nothing, Ctrl-C between two renames
    would leave the stages of the files not yet renamed beside their targets, where no later run
    takes one away, and keep the targets the run created."""

    MADE: ClassVar[list[Any]] = [
        pytest.param(False, id="before the rename is made"),
        pytest.param(True, id="once the rename is made"),
    ]
    """Ctrl-C pressed while a rename is made is raised after it, the file already in place."""

    @staticmethod
    def interrupted_at(
        monkeypatch: pytest.MonkeyPatch,
        name: str,
        *,
        made: bool,
        raised: BaseException | type[BaseException] = KeyboardInterrupt,
    ) -> None:
        """The rename onto the file called ``name`` interrupted, before it is made or once it
        has been: ``raised`` is raised there, Ctrl-C's unless another is given."""
        real = Path.replace

        def interrupting(path: Path, target: Path) -> Path:
            if target.name != name:
                return real(path, target)
            if made:
                real(path, target)
            raise raised

        monkeypatch.setattr(Path, "replace", interrupting)

    @pytest.mark.parametrize("made", MADE)
    def test_an_interrupt_at_the_second_rename_leaves_a_new_directory_empty(
        self, tree: Path, made: bool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        out = tree / "gen"
        self.interrupted_at(monkeypatch, "b.h", made=made)
        with pytest.raises(KeyboardInterrupt):
            write(
                [GeneratedFile(out / f"{name}.h", f"{name}\n", "c") for name in "abc"],
                manifest=Manifest(out, ["c"]),
            )
        assert list(out.iterdir()) == []

    @pytest.mark.parametrize("made", MADE)
    @pytest.mark.parametrize(
        "raised",
        [
            pytest.param(RuntimeError("a defect"), id="an exception that is no OSError"),
            pytest.param(SystemExit(3), id="an exit"),
        ],
    )
    def test_whatever_is_raised_at_the_second_rename_takes_back_what_the_run_made(
        self, tree: Path, made: bool, raised: BaseException, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Not an interrupt alone, nor a failure of the disk alone: anything raised while the
        write is made - a defect, an exit a hook asked for - takes back the stages and the files
        the run created, and goes on as it was raised."""
        out = tree / "gen"
        self.interrupted_at(monkeypatch, "b.h", made=made, raised=raised)
        with pytest.raises(type(raised)) as caught:
            write(
                [GeneratedFile(out / f"{name}.h", f"{name}\n", "c") for name in "abc"],
                manifest=Manifest(out, ["c"]),
            )
        assert caught.value is raised
        assert list(out.iterdir()) == []

    @pytest.mark.parametrize("made", MADE)
    def test_an_interrupt_leaves_no_stage_beside_the_files_and_the_record_as_it_stood(
        self, tree: Path, made: bool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Files that were there: one already renamed keeps its new bytes, as after a failure,
        its old ones being gone, and the others keep theirs. The next run, writing one of them
        alone, removes those that hold what the record standing says they hold, and leaves
        nothing else behind but the one the interrupted run renamed into place: it no longer holds
        the bytes that record holds for it, so the run leaves it in place, names it, and records
        it no longer, as it does a file edited by hand - the run knows that the bytes differ, and
        not why."""
        out = tree / "gen"
        write(
            [GeneratedFile(out / f"{name}.h", "old\n", "c") for name in "abc"],
            manifest=Manifest(out, ["c"]),
        )
        record = (out / MANIFEST_NAME).read_bytes()
        self.interrupted_at(monkeypatch, "b.h", made=made)
        with pytest.raises(KeyboardInterrupt):
            write(
                [GeneratedFile(out / f"{name}.h", "new\n", "c") for name in "abc"],
                manifest=Manifest(out, ["c"]),
            )
        assert sorted(entry.name for entry in out.iterdir()) == [MANIFEST_NAME, "a.h", "b.h", "c.h"]
        assert [(out / f"{name}.h").read_text(encoding="utf-8") for name in "abc"] == [
            "new\n",
            "new\n" if made else "old\n",
            "old\n",
        ]
        assert (out / MANIFEST_NAME).read_bytes() == record

        monkeypatch.undo()
        results = write([GeneratedFile(out / "a.h", "new\n", "c")], manifest=Manifest(out, ["c"]))
        left = ["b.h"] if made else []
        assert sorted(entry.name for entry in out.iterdir()) == [MANIFEST_NAME, "a.h", *left]
        assert [result.path.name for result in results if result.status is WriteStatus.KEPT] == left
        assert json.loads((out / MANIFEST_NAME).read_text(encoding="utf-8"))["files"] == {
            "a.h": recorded("c", "new\n")
        }

    def test_an_interrupt_while_the_stages_are_written_takes_away_those_written(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The interrupt is raised as the second stage is made, by ``os.open``."""
        out = tree / "gen"
        real = os.open

        def interrupting(path: Any, flags: int, mode: int = 0o777) -> int:
            if Path(path).name == "b.h" + base.STAGING_SUFFIX:
                raise KeyboardInterrupt
            return real(path, flags, mode)

        monkeypatch.setattr(base.os, "open", interrupting)
        with pytest.raises(KeyboardInterrupt):
            write([GeneratedFile(out / f"{name}.h", f"{name}\n") for name in "abc"])
        assert list(out.iterdir()) == []

    def test_an_interrupt_at_a_removal_takes_back_the_created_file_and_keeps_the_record(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        out = tree / "gen"
        write(
            [GeneratedFile(out / "a.h", "a\n", "c"), GeneratedFile(out / "b.h", "b\n", "c")],
            manifest=Manifest(out, ["c"]),
        )
        record = (out / MANIFEST_NAME).read_bytes()
        real = Path.unlink

        def interrupting(path: Path, missing_ok: bool = False) -> None:
            if path.name == "b.h":
                raise KeyboardInterrupt
            real(path, missing_ok)

        monkeypatch.setattr(Path, "unlink", interrupting)
        with pytest.raises(KeyboardInterrupt):
            write(
                [GeneratedFile(out / "a.h", "a\n", "c"), GeneratedFile(out / "c.h", "c\n", "c")],
                manifest=Manifest(out, ["c"]),
            )
        assert sorted(entry.name for entry in out.iterdir()) == [MANIFEST_NAME, "a.h", "b.h"]
        assert (out / MANIFEST_NAME).read_bytes() == record

    @pytest.mark.parametrize("made", MADE)
    def test_an_interrupt_as_the_record_is_renamed_takes_back_what_no_record_names(
        self, tree: Path, made: bool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The record is renamed last of all, so a run whose record is in place is whole: an
        interrupt raised as that rename returns must not take back the files the run created, or it
        would leave a record naming files that are there no more. It takes nothing back, and goes on
        as the interrupt it is; raised before the rename is made, it takes back what the run
        made."""
        out = tree / "gen"
        self.interrupted_at(monkeypatch, MANIFEST_NAME, made=made)
        with pytest.raises(KeyboardInterrupt):
            write(
                [GeneratedFile(out / f"{name}.h", f"{name}\n", "c") for name in "abc"],
                manifest=Manifest(out, ["c"]),
            )
        whole = [MANIFEST_NAME, "a.h", "b.h", "c.h"] if made else []
        assert sorted(entry.name for entry in out.iterdir()) == whole
        if made:
            assert json.loads((out / MANIFEST_NAME).read_text(encoding="utf-8"))["files"] == {
                f"{name}.h": recorded("c", f"{name}\n") for name in "abc"
            }

    @pytest.mark.parametrize(
        "raised",
        [
            pytest.param(KeyboardInterrupt(), id="an interrupt"),
            pytest.param(OSError(errno.ENOSPC, "No space left on device"), id="a failure"),
        ],
    )
    def test_a_file_put_where_a_rename_was_not_made_is_not_this_run_s_to_take_back(
        self, tree: Path, raised: BaseException, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Only what this run renamed into place is taken back: a file something else put at a
        target this run was creating, whose rename was then not made, is left where it is."""
        out = tree / "gen"
        real = Path.replace

        def another_writes_first(path: Path, target: Path) -> Path:
            if target.name == "b.h":
                target.write_text("theirs\n", encoding="utf-8")
                raise raised
            return real(path, target)

        monkeypatch.setattr(Path, "replace", another_writes_first)
        with pytest.raises(type(raised)):
            write([GeneratedFile(out / f"{name}.h", f"{name}\n") for name in "abc"])
        assert [entry.name for entry in out.iterdir()] == ["b.h"]
        assert (out / "b.h").read_text(encoding="utf-8") == "theirs\n"


class TestWhatStandsAtATarget:
    """A writer staging a file beside its target and renaming it onto the target, whatever stood
    there, would leave a regular file in place of a symbolic link - the file the link names keeping
    its old bytes - of a fifo, whose reader would be told nothing, and of a device. A link is
    followed, and the file it names written, staged beside that file and renamed onto it, the link
    kept, as the edit engine writes a description; and what is no regular file is written through,
    with no stage and no rename."""

    def test_the_file_a_link_names_is_written_and_the_link_kept(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Staged beside the file the link names, and renamed onto that file: a stage beside the
        link would cross from one directory to another, and to another file system where the
        link leads to one."""
        real = tree / "shared" / "real.json"
        real.parent.mkdir()
        real.write_text("old\n", encoding="utf-8")
        link = tree / "out" / "link.json"
        link.parent.mkdir()
        link.symlink_to(Path("..") / "shared" / "real.json")
        renamed: list[tuple[Path, Path]] = []
        replace = Path.replace

        def noted(path: Path, onto: Path) -> Path:
            renamed.append((path.parent, onto))
            return replace(path, onto)

        monkeypatch.setattr(Path, "replace", noted)
        assert write([GeneratedFile(link, "new\n")]) == [WriteResult(link, WriteStatus.UPDATED)]
        assert renamed == [(real.parent, real)]
        assert link.is_symlink()
        assert real.read_text(encoding="utf-8") == "new\n"
        assert [entry.name for entry in real.parent.iterdir()] == ["real.json"]
        assert [entry.name for entry in link.parent.iterdir()] == ["link.json"]

    def test_a_link_naming_no_file_yet_creates_the_file_it_names(self, tree: Path) -> None:
        link = tree / "link.json"
        link.symlink_to("named.json")
        assert write([GeneratedFile(link, "new\n")]) == [WriteResult(link, WriteStatus.CREATED)]
        assert link.is_symlink()
        assert (tree / "named.json").read_text(encoding="utf-8") == "new\n"
        assert sorted(entry.name for entry in tree.iterdir()) == ["link.json", "named.json"]

    def test_the_null_device_is_written_through_and_stays_the_device(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``/dev/null``, and ``nul`` on Windows: staged beside, the device was refused, or,
        where the system let a run rename over it, root's, replaced by a regular file."""
        monkeypatch.chdir(tree)
        null = Path(os.devnull)
        assert write([GeneratedFile(null, "new\n")]) == [WriteResult(null, WriteStatus.UPDATED)]
        assert null.exists()
        assert not null.is_file()
        assert list(tree.iterdir()) == []

    def test_a_target_that_can_be_looked_at_is_weighed_as_it_stands(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``/dev/fd/N``, what a shell hands a command for ``>(...)``, is a link the system looks up
        as a fifo, whose resolution leads to a name that is not there: weighed where it leads, it is
        a file to create, and the reader of the pipe gets nothing. Only a target that cannot be
        looked at as typed is weighed where it leads, and one that can is weighed as it stands,
        written through where it is no regular file. A link that a followed look reports as a fifo,
        and a look that does not follow reports as the link it is - the system's two answers for
        ``/dev/fd/N`` - stands for it here, on every system, leading to a regular file, so that a
        stage made beside where it leads and renamed over it would show."""
        real_file = tree / "real.txt"
        real_file.write_bytes(b"old\n")
        link = tree / "fd"
        link.symlink_to(real_file)
        real = Path.stat
        before = real(real_file).st_ino

        def a_fifo(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
            found = real(path, follow_symlinks=follow_symlinks)
            if path != link or not follow_symlinks:
                return found
            return os.stat_result((stat.S_IFIFO | stat.S_IMODE(found.st_mode), *found[1:]))

        monkeypatch.setattr(Path, "stat", a_fifo)
        assert write([GeneratedFile(link, "new\n")]) == [WriteResult(link, WriteStatus.UPDATED)]
        assert real_file.read_bytes() == b"new\n"
        assert real(real_file).st_ino == before
        assert link.is_symlink()
        assert sorted(entry.name for entry in tree.iterdir()) == ["fd", "real.txt"]

    @pytest.mark.parametrize(
        "posix",
        [
            pytest.param(False, id="as the system answers"),
            pytest.param(True, id="as posix answers"),
        ],
    )
    def test_a_target_under_a_file_is_taken_for_no_file_yet(
        self, tree: Path, posix: bool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A path through a regular file - ``a.txt/b.h`` - can be looked at on no system: posix
        answers that a part of its way is no directory, Windows that the path is not there. Taken
        for no file yet, it is reported created by a dry run, and a run fails at the file standing
        where its directory would be, naming the target and leaving that file as it was. The
        second case gives posix's answer on every system, so that each takes the branch posix
        takes."""
        blocker = tree / "a.txt"
        blocker.write_bytes(b"theirs\n")
        target = blocker / "b.h"
        if posix:
            real = Path.stat

            def answering(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
                if path == target:
                    raise NotADirectoryError(errno.ENOTDIR, "Not a directory", str(path))
                return real(path, follow_symlinks=follow_symlinks)

            monkeypatch.setattr(Path, "stat", answering)
        file = GeneratedFile(target, "b\n")
        assert write([file], dry_run=True) == [WriteResult(target, WriteStatus.CREATED)]
        with pytest.raises(OSError) as refused:
            write([file])
        assert refused.value.filename == str(target)
        assert blocker.read_bytes() == b"theirs\n"
        assert [entry.name for entry in tree.iterdir()] == ["a.txt"]

    def test_what_is_no_regular_file_is_written_through_the_file_itself(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A file the system reports as a fifo stands here for one, which every system has a
        file for: its bytes are written into it where it stands - the same file before and after,
        no stage made beside it and nothing renamed onto it - and the run reports it updated,
        the bytes a fifo held being none it could compare. Nothing is read of it: a read of a
        fifo waits for a writer, and the writer would be this run."""
        target = tree / "a.txt"
        target.write_text("old\n", encoding="utf-8")
        real = Path.stat
        before = real(target).st_ino
        read = Path.read_bytes

        def a_fifo(path: Path, *, follow_symlinks: bool = True) -> Any:
            found = real(path, follow_symlinks=follow_symlinks)
            if path != target:
                return found
            return SimpleNamespace(st_mode=stat.S_IFIFO | stat.S_IMODE(found.st_mode))

        def unread(path: Path) -> bytes:
            assert path != target, "a fifo was read, which waits for a writer"
            return read(path)

        monkeypatch.setattr(Path, "stat", a_fifo)
        monkeypatch.setattr(Path, "read_bytes", unread)
        assert write([GeneratedFile(target, "new\n")]) == [WriteResult(target, WriteStatus.UPDATED)]
        assert target.read_text(encoding="utf-8") == "new\n"
        assert real(target).st_ino == before
        assert [entry.name for entry in tree.iterdir()] == ["a.txt"]


class TestATargetKeepsItsAccess:
    """A file written afresh takes this process's umask and user rather than the file's own: a
    target kept readable by its group alone would come back readable by everybody, and one kept
    read-only would come back writable. The stage of a target that is there takes its mode, and its
    owner and group where this process may give them, before it is renamed onto it, as the edit
    engine's stage takes a description's."""

    @pytest.fixture
    def target(self, tree: Path) -> Iterator[Path]:
        """A file the run updates; made writable again as the test ends, so that the directory
        can be taken away on every system."""
        path = tree / "a.txt"
        path.write_text("old\n", encoding="utf-8")
        yield path
        with contextlib.suppress(OSError):
            path.chmod(stat.S_IREAD | stat.S_IWRITE)

    def test_a_target_keeps_its_mode(self, target: Path) -> None:
        target.chmod(0o640)
        before = stat.S_IMODE(target.stat().st_mode)
        assert write([GeneratedFile(target, "new\n")]) == [WriteResult(target, WriteStatus.UPDATED)]
        assert stat.S_IMODE(target.stat().st_mode) == before

    def test_a_read_only_target_stays_read_only(
        self, tree: Path, target: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Posix lets a run rename over a file that nobody may write, its directory being
        writable, and the file stays read-only. Windows refuses the rename onto a read-only file,
        after its tries: the run fails there, the file as it was and nothing left beside it."""
        target.chmod(0o444)
        before = stat.S_IMODE(target.stat().st_mode)
        monkeypatch.setattr(base, "REPLACE_TRIES", 2)
        monkeypatch.setattr(base, "time", SimpleNamespace(sleep=lambda pause: None))
        if os.name == "nt":
            with pytest.raises(PermissionError):
                write([GeneratedFile(target, "new\n")])
            assert target.read_text(encoding="utf-8") == "old\n"
        else:
            write([GeneratedFile(target, "new\n")])
            assert target.read_text(encoding="utf-8") == "new\n"
        assert stat.S_IMODE(target.stat().st_mode) == before
        assert [entry.name for entry in tree.iterdir()] == ["a.txt"]

    def test_a_target_is_given_back_to_its_owner(
        self, target: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Run as another user - root, in a container over a checkout mounted from the host -
        the writer left the file to that user."""
        given: list[tuple[int, int]] = []
        monkeypatch.setattr(
            base.os, "chown", lambda _, uid, gid: given.append((uid, gid)), raising=False
        )
        owner = target.stat()
        write([GeneratedFile(target, "new\n")])
        assert given == [(owner.st_uid, owner.st_gid)]

    def test_an_owner_this_process_may_not_give_it_to_leaves_the_file_written(
        self, target: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(*_: object) -> None:
            raise PermissionError(errno.EPERM, "only root gives a file away")

        monkeypatch.setattr(base.os, "chown", refuse, raising=False)
        write([GeneratedFile(target, "new\n")])
        assert target.read_text(encoding="utf-8") == "new\n"

    def test_a_system_without_owners_writes_the_file_all_the_same(
        self, target: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delattr(base.os, "chown", raising=False)
        write([GeneratedFile(target, "new\n")])
        assert target.read_text(encoding="utf-8") == "new\n"

    def test_the_rule_is_the_edit_engine_s_own(self) -> None:
        """The writer keeps a copy of the edit engine's rule, its module being one that may not
        import that engine: the two copies are held to one another, their docstrings aside, each
        read off the source of its module, so that a change to either fails here until one rule
        serves both."""

        def rule(module: ModuleType) -> list[str]:
            source = ast.parse(Path(str(module.__file__)).read_text(encoding="utf-8"))
            (function,) = (
                statement
                for statement in source.body
                if isinstance(statement, ast.FunctionDef) and statement.name == "_keep_access"
            )
            body = function.body
            if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                body = body[1:]
            return [ast.dump(function.args), *(ast.dump(statement) for statement in body)]

        assert rule(editing) == rule(base)

    def test_a_stage_that_took_a_read_only_mode_is_made_writable_before_it_is_taken_away(
        self, tree: Path, target: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The stage of a read-only target is read-only, and Windows refuses to delete a
        read-only file, so that a refused write would have left that stage beside the file for
        good. Windows' refusal is made here on every system, beside a rename that is refused:
        the stage is writable when it is deleted, and gone."""
        target.chmod(0o444)
        deleted_writable: list[bool] = []
        real = Path.unlink

        def refused(path: Path, onto: Path) -> Path:
            raise PermissionError(errno.EACCES, "Access is denied")

        def as_windows_deletes(path: Path, missing_ok: bool = False) -> None:
            writable = bool(stat.S_IMODE(path.stat().st_mode) & stat.S_IWRITE)
            deleted_writable.append(writable)
            if not writable:
                raise PermissionError(errno.EACCES, "Access is denied")
            real(path, missing_ok)

        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setattr(Path, "replace", refused)
        monkeypatch.setattr(Path, "unlink", as_windows_deletes)
        with pytest.raises(PermissionError):
            write([GeneratedFile(target, "new\n")])
        assert deleted_writable == [True]
        assert [entry.name for entry in tree.iterdir()] == ["a.txt"]
        assert target.read_text(encoding="utf-8") == "old\n"

    def test_a_read_only_stage_a_killed_run_left_is_written_over(
        self, tree: Path, target: Path
    ) -> None:
        """A run killed once a stage took the access of a read-only file, and before it was
        renamed or taken away, leaves that stage read-only beside the file; a later run stages
        there, the name being the writer's own (:data:`~ddd.backends.base.STAGING_SUFFIX`), and
        a read-only file refused to be written over."""
        leftover = tree / ("a.txt" + base.STAGING_SUFFIX)
        leftover.write_text("left\n", encoding="utf-8")
        leftover.chmod(0o444)
        assert write([GeneratedFile(target, "new\n")]) == [WriteResult(target, WriteStatus.UPDATED)]
        assert target.read_text(encoding="utf-8") == "new\n"
        assert [entry.name for entry in tree.iterdir()] == ["a.txt"]


class TestTheStageIsMadeAfresh:
    """A writer writing a stage over whatever stands at its name would follow a link there: a link
    would have the run's bytes written into the file it names, and be itself renamed onto the
    target; a stage a killed run left would keep its mode, which a target the run created then would
    take; and a refusal to write there would be taken for a read-only leftover, so that a link
    naming a read-only file would have its mode changed through it, and on Windows a directory at
    that name would be made writable and wait out every try of a removal. The name is the writer's
    own: a regular file or a link there is taken away, the link never followed, and the stage is
    created where nothing is, as the edit engine creates its own."""

    @pytest.fixture
    def outside(self, tree: Path) -> Iterator[Path]:
        """A file outside the output directory, read-only, made writable again as the test ends,
        so that the directory can be taken away on every system."""
        path = tree / "outside.txt"
        path.write_text("theirs\n", encoding="utf-8")
        path.chmod(0o444)
        yield path
        path.chmod(stat.S_IREAD | stat.S_IWRITE)

    def test_a_target_the_run_creates_takes_the_mode_a_new_file_gets(self, tree: Path) -> None:
        """A stage a killed run left there, ``0600``, is no more the run's to write into than a
        file of anybody's: the target the run creates takes the mode any new file gets here."""
        control = tree / "control.txt"
        control.write_text("control\n", encoding="utf-8")
        target = tree / "gen" / "a.txt"
        target.parent.mkdir()
        leftover = target.with_name("a.txt" + base.STAGING_SUFFIX)
        leftover.write_text("left\n", encoding="utf-8")
        leftover.chmod(0o600)
        assert write([GeneratedFile(target, "new\n")]) == [WriteResult(target, WriteStatus.CREATED)]
        assert stat.S_IMODE(target.stat().st_mode) == stat.S_IMODE(control.stat().st_mode)
        assert [entry.name for entry in target.parent.iterdir()] == ["a.txt"]

    def test_a_link_at_the_stage_s_name_is_taken_away_and_never_followed(
        self, tree: Path, outside: Path
    ) -> None:
        """A link naming a read-only file: refused there, the writer took it for a read-only
        leftover and made it writable, and posix changes the mode of the file a link names."""
        before = stat.S_IMODE(outside.stat().st_mode)
        target = tree / "gen" / "a.txt"
        target.parent.mkdir()
        target.write_text("old\n", encoding="utf-8")
        target.with_name("a.txt" + base.STAGING_SUFFIX).symlink_to(outside)
        assert write([GeneratedFile(target, "new\n")]) == [WriteResult(target, WriteStatus.UPDATED)]
        assert stat.S_IMODE(outside.stat().st_mode) == before
        assert outside.read_text(encoding="utf-8") == "theirs\n"
        assert not target.is_symlink()
        assert target.read_text(encoding="utf-8") == "new\n"
        assert [entry.name for entry in target.parent.iterdir()] == ["a.txt"]

    @pytest.mark.parametrize("name", ["a.txt", MANIFEST_NAME])
    def test_nothing_is_written_through_a_link_at_the_stage_s_name(
        self, tree: Path, name: str
    ) -> None:
        """Beside an artefact or beside the record: the file the link names took the bytes, and
        the link renamed onto the name left a link where a file was to be."""
        elsewhere = tree / "elsewhere.txt"
        elsewhere.write_text("theirs\n", encoding="utf-8")
        out = tree / "gen"
        out.mkdir()
        (out / (name + base.STAGING_SUFFIX)).symlink_to(elsewhere)
        write([GeneratedFile(out / "a.txt", "new\n", "c")], manifest=Manifest(out, ["c"]))
        assert elsewhere.read_text(encoding="utf-8") == "theirs\n"
        assert not (out / name).is_symlink()
        assert sorted(entry.name for entry in out.iterdir()) == [MANIFEST_NAME, "a.txt"]
        assert json.loads((out / MANIFEST_NAME).read_text(encoding="utf-8"))["files"] == {
            "a.txt": recorded("c", "new\n")
        }

    def test_a_directory_at_the_stage_s_name_fails_the_run_at_once_and_is_left(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Windows refuses to take a directory away as it refuses a file another handle holds, so
        a directory at the stage's name, made writable first, cost every try of a removal before
        the run failed. Windows' refusal is made here on every system: the run fails at once,
        naming the target, and the directory stays as it was."""
        pauses: list[float] = []
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(base, "REPLACE_TRIES", 3)
        monkeypatch.setattr(base, "time", SimpleNamespace(sleep=pauses.append))
        real = Path.unlink

        def as_windows_removes(path: Path, missing_ok: bool = False) -> None:
            if path.is_dir():
                raise PermissionError(errno.EACCES, "Access is denied")
            real(path, missing_ok)

        monkeypatch.setattr(Path, "unlink", as_windows_removes)
        target = tree / "a.txt"
        stage = tree / ("a.txt" + base.STAGING_SUFFIX)
        stage.mkdir()
        before = stat.S_IMODE(stage.stat().st_mode)
        with pytest.raises(OSError) as refused:
            write([GeneratedFile(target, "new\n")])
        assert refused.value.filename == str(target)
        assert pauses == []
        assert stage.is_dir()
        assert stat.S_IMODE(stage.stat().st_mode) == before
        assert not target.exists()

    def test_what_else_stands_at_the_stage_s_name_is_never_written_into(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A fifo or a device at the stage's name is no file to take away, nor one to write into:
        the stage is made where nothing is, so the run fails at once, naming the target, and what
        stands there keeps what it held. A file the system reports as a fifo stands for one
        here, which every system has a file for."""
        target = tree / "a.txt"
        stage = tree / ("a.txt" + base.STAGING_SUFFIX)
        stage.write_text("theirs\n", encoding="utf-8")
        real = Path.lstat

        def a_fifo(path: Path) -> os.stat_result:
            found = real(path)
            if path != stage:
                return found
            return os.stat_result((stat.S_IFIFO | stat.S_IMODE(found.st_mode), *found[1:]))

        monkeypatch.setattr(Path, "lstat", a_fifo)
        with pytest.raises(OSError) as refused:
            write([GeneratedFile(target, "new\n")])
        assert refused.value.filename == str(target)
        assert stage.read_text(encoding="utf-8") == "theirs\n"
        assert not target.exists()

    def test_a_stage_holds_the_bytes_rendered_byte_for_byte(self, tree: Path) -> None:
        """Made in binary, as the edit engine makes its own stages: a file opened in text on
        Windows has each ``\\n`` written as ``\\r\\n``. Proven on the Windows legs; posix has one
        mode."""
        content = "one\ntwo\r\nthree\n"
        target = tree / "a.txt"
        write([GeneratedFile(target, content)])
        assert target.read_bytes() == content.encode("utf-8")


class TestAStageAKilledRunLeftIsTakenAway:
    """A run killed outright, where an interrupt would have let it take back what it made, leaves
    the stages it had written beside their targets and beside the record. A later run makes a stage
    afresh only beside a file it writes again, so that, swept by nothing, the stage beside a file it
    finds unchanged, or no longer writes, would stay for good: no record names a stage. A stage's
    name is the writer's own, and a run that writes takes away the stage it finds beside each file
    its last record or its own names, and beside the record, once its own record is in place."""

    @staticmethod
    def killed(out: Path) -> list[Path]:
        """What a run killed between its stages and its renames leaves beside the three files of
        the record standing: a stage beside each, and beside the record."""
        write(
            [GeneratedFile(out / f"{name}.h", "old\n", "c") for name in "abc"],
            manifest=Manifest(out, ["c"]),
        )
        stages = [out / (f"{name}.h" + base.STAGING_SUFFIX) for name in "abc"]
        stages.append(out / (MANIFEST_NAME + base.STAGING_SUFFIX))
        for stage in stages:
            stage.write_text("new\n", encoding="utf-8")
        return stages

    def test_a_run_that_writes_takes_them_away(self, tree: Path) -> None:
        """Beside a file the run writes again, one it finds unchanged, one it takes back, and the
        record; none of them is reported, a stage being no file of the run's."""
        out = tree / "gen"
        self.killed(out)
        results = write(
            [GeneratedFile(out / "a.h", "new\n", "c"), GeneratedFile(out / "b.h", "old\n", "c")],
            manifest=Manifest(out, ["c"]),
        )
        assert sorted(entry.name for entry in out.iterdir()) == [MANIFEST_NAME, "a.h", "b.h"]
        assert [(result.path.name, result.status) for result in results] == [
            ("a.h", WriteStatus.UPDATED),
            ("b.h", WriteStatus.UNCHANGED),
            ("c.h", WriteStatus.REMOVED),
        ]

    def test_a_run_that_changes_nothing_takes_them_away(self, tree: Path) -> None:
        """It rewrites nothing, the record included, and the stages go all the same."""
        out = tree / "gen"
        self.killed(out)
        record = (out / MANIFEST_NAME).read_bytes()
        results = write(
            [GeneratedFile(out / f"{name}.h", "old\n", "c") for name in "abc"],
            manifest=Manifest(out, ["c"]),
        )
        assert {result.status for result in results} == {WriteStatus.UNCHANGED}
        assert sorted(entry.name for entry in out.iterdir()) == [MANIFEST_NAME, "a.h", "b.h", "c.h"]
        assert (out / MANIFEST_NAME).read_bytes() == record

    def test_a_dry_run_takes_none_away(self, tree: Path) -> None:
        out = tree / "gen"
        stages = self.killed(out)
        results = write(
            [GeneratedFile(out / "a.h", "new\n", "c")], manifest=Manifest(out, ["c"]), dry_run=True
        )
        assert all(stage.is_file() for stage in stages)
        assert all(not result.path.name.endswith(base.STAGING_SUFFIX) for result in results)

    def test_a_run_that_fails_leaves_the_stages_beside_the_files_it_did_not_stage(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """It takes back what it made, and nothing else: the stages beside the files it did not
        stage are left for the next run that writes."""
        out = tree / "gen"
        stages = self.killed(out)
        real = Path.replace

        def full(path: Path, target: Path) -> Path:
            if target.name == "a.h":
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(path, target)

        monkeypatch.setattr(Path, "replace", full)
        with pytest.raises(OSError, match="No space left on device"):
            write([GeneratedFile(out / "a.h", "new\n", "c")], manifest=Manifest(out, ["c"]))
        assert [stage.name for stage in stages if stage.is_file()] == [
            "b.h" + base.STAGING_SUFFIX,
            "c.h" + base.STAGING_SUFFIX,
        ]

    def test_a_stage_beside_a_file_found_unchanged_goes_though_no_record_names_the_file(
        self, tree: Path
    ) -> None:
        """The record a run finds may name nothing - none yet, or one it declines. A leftover at the
        stage's name of a file that is found unchanged is still the writer's, by that name, and goes
        as the leftovers beside the files written do."""
        out = tree / "gen"
        file = GeneratedFile(out / "a.h", "a\n", "c")
        write([file], manifest=Manifest(out, ["c"]))
        (out / MANIFEST_NAME).write_text("{ not json", encoding="utf-8")
        stage = out / ("a.h" + base.STAGING_SUFFIX)
        stage.write_text("left\n", encoding="utf-8")
        assert write([file], manifest=Manifest(out, ["c"])) == [
            WriteResult(file.path, WriteStatus.UNCHANGED)
        ]
        assert not stage.exists()
        assert sorted(entry.name for entry in out.iterdir()) == [MANIFEST_NAME, "a.h"]

    def test_a_name_no_system_can_look_up_is_passed_over(self, tree: Path) -> None:
        """A record edited by hand may name a file whose name holds a NUL, which no system looks up:
        what stands beside it cannot be looked at, and is passed over as a stage the run is refused
        is. The run ends whole, its record in place; under an artefact the run does not produce,
        the name is carried over, and the next run meets it again, and ends whole too."""
        out = tree / "gen"
        a = GeneratedFile(out / "a.h", "a\n", "c")
        write([a], manifest=Manifest(out, ["c"]))
        record = out / MANIFEST_NAME
        written = json.loads(record.read_text(encoding="utf-8"))
        written["files"]["b\u0000.h"] = recorded("a2l", "b\n")
        record.write_text(json.dumps(written), encoding="utf-8")
        files = [a, GeneratedFile(out / "c.h", "c\n", "c")]
        assert {result.status for result in write(files, manifest=Manifest(out, ["c"]))} == {
            WriteStatus.UNCHANGED,
            WriteStatus.CREATED,
        }
        assert "b\u0000.h" in json.loads(record.read_text(encoding="utf-8"))["files"]
        results = write(files, manifest=Manifest(out, ["c"]))
        assert {result.status for result in results} == {WriteStatus.UNCHANGED}

    def test_a_record_of_the_first_format_names_stages_too(self, tree: Path) -> None:
        """A record a DDD before format 2 kept names files with no digest, and none of them is
        taken back; the stage beside each is DDD's all the same, by its name."""
        out = tree / "gen"
        files = [GeneratedFile(out / f"{name}.h", "old\n", "c") for name in "ab"]
        write(files, manifest=Manifest(out, ["c"]))
        document = {"format": 1, "files": {"a.h": "c", "b.h": "c"}}
        (out / MANIFEST_NAME).write_text(json.dumps(document), encoding="utf-8")
        stage = out / ("b.h" + base.STAGING_SUFFIX)
        stage.write_text("new\n", encoding="utf-8")
        write([files[0]], manifest=Manifest(out, ["c"]))
        assert not stage.exists()
        assert (out / "b.h").is_file()

    def test_a_name_the_record_gives_outside_the_directory_has_no_stage_taken_away(
        self, tree: Path
    ) -> None:
        """A name that climbs out of the directory, or names the directory itself, comes from a
        hand edit of the record: what stands beside it is no stage of a run's here."""
        out = tree / "gen"
        write([GeneratedFile(out / "a.h", "a\n", "c")], manifest=Manifest(out, ["c"]))
        beside = [tree / ("outside.h" + base.STAGING_SUFFIX), tree / ("gen" + base.STAGING_SUFFIX)]
        for path in beside:
            path.write_text("theirs\n", encoding="utf-8")
        record = out / MANIFEST_NAME
        written = json.loads(record.read_text(encoding="utf-8"))
        written["files"]["../outside.h"] = recorded("c", "mine\n")
        written["files"]["."] = recorded("c", "mine\n")
        record.write_text(json.dumps(written), encoding="utf-8")
        write([GeneratedFile(out / "b.h", "b\n", "c")], manifest=Manifest(out, ["c"]))
        assert all(path.read_text(encoding="utf-8") == "theirs\n" for path in beside)


class TestAnOutputDirectoryCreatedMeanwhileIsTheRunsOwn:
    """Were ``render`` to resolve the output directory before any backend runs and each file after,
    and hold one to the other, on Windows a directory created during the resolution of a file - by
    another process making the output directory the run was about to make - would leave that file a
    prefix the directory does not carry, and the run would refuse its own files as written outside
    it. A record weighing its files the same way would leave one out in silence. The directory and
    each file are resolved alike, through the nearest of their directories that exists, so that no
    resolution looks at a path that is not there; the directory is created here between the
    directory's resolution and the first file's, or while the directory itself is resolved, its own
    directory not there either (``created_while_resolved``)."""

    MEANWHILE: ClassVar[list[Any]] = [
        pytest.param("gen", 2, id="created between the directory's resolution and a file's"),
        pytest.param("build/gen", 1, id="created while the directory is resolved"),
    ]
    """Where the output directory is, and the resolution during which it is created."""

    class Two:
        """A backend writing two files into the directory it is handed."""

        name = "two"

        def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
            return [
                GeneratedFile(output_dir / "a.h", "a\n"),
                GeneratedFile(output_dir / "b.h", "b\n"),
            ]

    @pytest.mark.parametrize(("where", "at"), MEANWHILE)
    def test_the_run_s_files_are_its_own(
        self, tree: Path, where: str, at: int, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        dictionary, _ = run_analysis(tree, simple(declare("local", "A")))
        assert dictionary is not None
        out = tree / where
        expected = tree.resolve() / where
        resolved = created_while_resolved(monkeypatch, out, at=at)
        files = render(dictionary, [self.Two()], out)
        assert len(resolved) >= at
        assert out.is_dir()
        assert [file.path for file in files] == [expected / "a.h", expected / "b.h"]
        assert {result.status for result in write(files, manifest=Manifest(out, ["two"]))} == {
            WriteStatus.CREATED
        }
        assert json.loads((out / MANIFEST_NAME).read_text(encoding="utf-8"))["files"] == {
            "a.h": recorded("two", "a\n"),
            "b.h": recorded("two", "b\n"),
        }

    @pytest.mark.parametrize(("where", "at"), MEANWHILE)
    def test_the_record_names_each_file_the_run_wrote(
        self, tree: Path, where: str, at: int, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        out = tree / where
        resolved = created_while_resolved(monkeypatch, out, at=at)
        manifest = Manifest(out, ["c"])
        document = manifest.record({}, [GeneratedFile(out / "a.h", "a\n", "c")])
        assert len(resolved) >= at
        assert out.is_dir()
        assert json.loads(document)["files"] == {"a.h": recorded("c", "a\n")}

    def test_every_path_a_resolution_is_asked_of_exists(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """What keeps the race shut on every system, whatever its timing: the walk resolves only
        what exists, for the output directory and for each file alike, so that no second look at
        a path can meet a directory the first did not. Here the output directory and the one
        above it are both missing, and a file climbs out of a missing part: each path handed to
        a resolution was on the disk at that moment."""
        dictionary, _ = run_analysis(tree, simple(declare("local", "A")))
        assert dictionary is not None
        out = tree / "build" / "gen"
        asked: list[tuple[Path, bool]] = []
        real = Path.resolve

        def noted(path: Path, strict: bool = False) -> Path:
            asked.append((path, os.path.lexists(path)))
            return real(path, strict)

        monkeypatch.setattr(Path, "resolve", noted)
        files = render(dictionary, [self.Two()], out)
        manifest = Manifest(out, ["two"])
        manifest.record({}, [*files, GeneratedFile(out / "sub" / ".." / "c.h", "c\n", "two")])
        assert asked
        assert [path for path, there in asked if not there] == []

    def test_the_walk_to_what_exists_ends_at_the_start_of_the_path(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Where no part of a path is there to be looked at - a drive that is not, a working
        directory taken away - the walk stops at the start of the path, and resolves that."""
        monkeypatch.chdir(tree)
        monkeypatch.setattr(base.os.path, "lexists", lambda path: False)
        assert base.resolve_from_existing(Path("a") / "b") == tree.resolve() / "a" / "b"

    def test_a_link_naming_a_file_outside_is_followed_though_that_file_is_not_there(
        self, tree: Path
    ) -> None:
        """A link is part of what exists, and is followed to whatever it names: an artefact at a
        link naming a file outside the output directory is refused, as it was, even before that
        file is written."""
        dictionary, _ = run_analysis(tree, simple(declare("local", "A")))
        assert dictionary is not None
        out = tree / "gen"
        out.mkdir()
        (out / "a.h").symlink_to(tree / "outside.h")
        with pytest.raises(ValueError, match="backend 'two' writes outside the output directory"):
            render(dictionary, [self.Two()], out)


class TestAClimbOutOfAMissingDirectoryGoesWhereTheSystemGoes:
    """A path with a part that is not there yet, a ``..`` after it, and a link after that - as
    ``missing/../link/f.h`` - names on posix whatever the link names, the system stepping back out
    of the missing part before it follows the link. Resolved through the nearest of its directories
    that exists and the rest joined on as written, such a path would keep the link as it stands, so
    that what the link names would pass for a file inside the output directory: a backend would
    write outside it, and a record would have a run delete a file outside it, or the dictionary the
    run had just written. What a climb leads back to is resolved as the system resolves it."""

    @staticmethod
    def linked(tree: Path) -> tuple[Path, Path]:
        """An output directory holding a link, ``link``, to a directory beside it."""
        out, elsewhere = tree / "gen", tree / "elsewhere"
        out.mkdir()
        elsewhere.mkdir()
        directory_link(out / "link", elsewhere)
        return out, elsewhere

    def test_a_file_a_backend_names_so_is_refused_as_outside(self, tree: Path) -> None:
        """Refused as the file the link leads to, which the refusal names."""

        class Climbing:
            name = "climbing"

            def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
                return [GeneratedFile(output_dir / "missing" / ".." / "link" / "f.h", "f\n")]

        dictionary, _ = run_analysis(tree, simple(declare("local", "A")))
        assert dictionary is not None
        out, elsewhere = self.linked(tree)
        led_to = (elsewhere.resolve() / "f.h").as_posix()
        refusal = f"backend 'climbing' writes outside the output directory: {led_to}"
        with pytest.raises(ValueError, match=f"^{re.escape(refusal)}$"):
            render(dictionary, [Climbing()], out)

    def test_a_file_a_record_names_so_is_never_removed(self, tree: Path) -> None:
        """Recorded with the digest of the bytes it holds, so that what keeps it is where the climb
        leads, and not that it holds other bytes."""
        out, elsewhere = self.linked(tree)
        theirs = elsewhere / "theirs.h"
        theirs.write_text("theirs\n", encoding="utf-8")
        a = GeneratedFile(out / "a.h", "a\n", "c")
        write([a], manifest=Manifest(out, ["c"]))
        record = out / MANIFEST_NAME
        written = json.loads(record.read_text(encoding="utf-8"))
        written["files"]["missing/../link/theirs.h"] = recorded("c", "theirs\n")
        record.write_text(json.dumps(written), encoding="utf-8")
        results = write([a], manifest=Manifest(out, ["c"]))
        assert all(result.status is not WriteStatus.REMOVED for result in results)
        assert theirs.read_text(encoding="utf-8") == "theirs\n"

    ANSWERS: ClassVar[list[Any]] = [
        pytest.param(False, id="as the system answers"),
        pytest.param(True, id="as posix answers"),
    ]
    """Windows folds a climb before it looks a path up, and finds through the missing part what
    posix cannot look up there: given posix's answer, every system takes the branch posix takes."""

    @staticmethod
    def as_posix_answers(monkeypatch: pytest.MonkeyPatch, climb: Path) -> None:
        """``climb`` not to be looked at as it is typed, as posix answers while a part of its way is
        not there; whatever else is looked at answers as the system does."""
        real = Path.stat

        def answering(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
            if path == climb:
                raise FileNotFoundError(errno.ENOENT, "No such file or directory", str(path))
            return real(path, follow_symlinks=follow_symlinks)

        monkeypatch.setattr(Path, "stat", answering)

    @pytest.mark.parametrize("posix", ANSWERS)
    def test_a_target_a_climb_leads_to_is_weighed_as_the_file_it_leads_to(
        self, tree: Path, posix: bool, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Posix cannot look a path up through a part that is not there, though it steps back out of
        one once it is: weighed by its spelling, ``gen/missing/../link/d.json`` would be taken for a
        file to create, and written by a stage that would make ``gen/missing`` on its way to it - a
        new file renamed over one that holds those bytes already. Weighed where it leads, it is that
        file, found unchanged, and nothing is made. The file is written as the bytes the run
        renders: written as text, Windows would end its line with ``\\r\\n``, and it would hold
        other bytes."""
        out, elsewhere = self.linked(tree)
        there = elsewhere / "d.json"
        there.write_bytes(b"d\n")
        before = there.stat().st_ino
        climb = out / "missing" / ".." / "link" / "d.json"
        if posix:
            self.as_posix_answers(monkeypatch, climb)
        assert write([GeneratedFile(climb, "d\n")]) == [WriteResult(climb, WriteStatus.UNCHANGED)]
        assert there.stat().st_ino == before
        assert not (out / "missing").exists()

    def test_a_climb_that_leads_to_what_is_no_regular_file_is_written_through(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Weighed where it leads, a climb is written as what it leads to is: a file the system
        reports as a fifo stands here for one, written through where it stands, never staged
        beside it and renamed over it."""
        out, elsewhere = self.linked(tree)
        there = elsewhere / "d.json"
        there.write_text("old\n", encoding="utf-8")
        led_to = os.path.realpath(there)
        real = Path.stat
        before = real(there).st_ino

        def a_fifo(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
            found = real(path, follow_symlinks=follow_symlinks)
            if os.path.realpath(path) != led_to:
                return found
            return os.stat_result((stat.S_IFIFO | stat.S_IMODE(found.st_mode), *found[1:]))

        monkeypatch.setattr(Path, "stat", a_fifo)
        climb = out / "missing" / ".." / "link" / "d.json"
        assert write([GeneratedFile(climb, "new\n")]) == [WriteResult(climb, WriteStatus.UPDATED)]
        assert there.read_text(encoding="utf-8") == "new\n"
        assert real(there).st_ino == before
        assert not (out / "missing").exists()

    def test_a_run_that_fails_never_takes_back_the_file_a_climb_leads_to(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Taken for a file the run created, the file the climb leads to was one a run failing on
        a later file took back, though it was there before the run: weighed where it leads, it is
        a file the run updated, which keeps what its rename gave it."""
        out, elsewhere = self.linked(tree)
        there = elsewhere / "d.json"
        there.write_text("old\n", encoding="utf-8")
        climb = out / "missing" / ".." / "link" / "d.json"
        real = Path.replace

        def refused(path: Path, target: Path) -> Path:
            if target.name == "second.h":
                raise OSError(errno.EIO, "Input/output error", str(path))
            return real(path, target)

        monkeypatch.setattr(Path, "replace", refused)
        with pytest.raises(OSError, match="Input/output error"):
            write([GeneratedFile(climb, "new\n"), GeneratedFile(out / "second.h", "second\n")])
        assert there.read_text(encoding="utf-8") == "new\n"
        assert not (out / "missing").exists()


def pair(tree: Path, *components: str) -> dict[str, Any]:
    """A project including one component file per name, each declaring one local of its own."""
    return {
        "project.ddd.json": project("P", *(f"{name.lower()}.ddd.json" for name in components)),
        **{
            f"{name.lower()}.ddd.json": component(name, declare("local", f"{name}Value"))
            for name in components
        },
    }


class TestTheManifest:
    """``generate`` owns its output directory: it records what it wrote and removes the rest.

    A component dropped from a project must not keep its generated header, on every component's
    include path, or a translation unit would go on compiling against the interface of a component
    the image no longer contains.
    """

    def rendered(self, tree: Path, *components: str, **options: Any) -> list[GeneratedFile]:
        dictionary, bag = run_analysis(tree, pair(tree, *components))
        assert dictionary is not None, [entry.render() for entry in bag]
        return render_files(dictionary, tree / "gen", **options)

    def owning(self, tree: Path, *artefacts: str) -> Manifest:
        return Manifest(tree / "gen", artefacts or ("c", "a2l"))

    def entries(self, tree: Path) -> dict[str, str]:
        """The files the record names, each to the artefact that wrote it."""
        text = (tree / "gen" / MANIFEST_NAME).read_text(encoding="utf-8")
        return {name: entry["artefact"] for name, entry in json.loads(text)["files"].items()}

    def first_format(self, tree: Path, files: list[GeneratedFile]) -> None:
        """The record a DDD before format 2 kept of ``files``: each name to its artefact, with no
        digest."""
        names = {file.path.name: file.artefact for file in files}
        document = {"format": 1, "files": names}
        (tree / "gen" / MANIFEST_NAME).write_text(json.dumps(document), encoding="utf-8")

    def test_a_header_of_a_component_that_is_gone_is_removed(self, tree: Path) -> None:
        """Under the writer: B leaves the project and B.h leaves with it."""
        write(self.rendered(tree, "A", "B"), manifest=self.owning(tree))
        assert (tree / "gen" / "B.h").is_file()
        assert "B.h" in self.entries(tree)

        results = write(self.rendered(tree, "A"), manifest=self.owning(tree))
        assert not (tree / "gen" / "B.h").exists()
        assert (tree / "gen" / "A.h").is_file()
        assert "B.h" not in self.entries(tree)
        assert WriteResult(tree / "gen" / "B.h", WriteStatus.REMOVED) in results

    def test_a_file_the_manifest_does_not_name_is_never_removed(self, tree: Path) -> None:
        """Only what this tool wrote: a file of the project's own beside the artefacts - a
        checked-in header, a note, an object file of an earlier build - is not ours to delete."""
        write(self.rendered(tree, "A", "B"), manifest=self.owning(tree))
        foreign = tree / "gen" / "handwritten.h"
        foreign.write_text("mine\n", encoding="utf-8")
        write(self.rendered(tree, "A"), manifest=self.owning(tree))
        assert foreign.read_text(encoding="utf-8") == "mine\n"
        assert "handwritten.h" not in self.entries(tree)

    def test_the_record_holds_a_digest_of_what_each_file_holds(self, tree: Path) -> None:
        """Each file beside the artefact that wrote it and a SHA-256 of the bytes written, by
        which a later run tells a file that still holds them from one that holds others."""
        files = self.rendered(tree, "A")
        write(files, manifest=self.owning(tree))
        document = json.loads((tree / "gen" / MANIFEST_NAME).read_text(encoding="utf-8"))
        assert document["format"] == 2
        assert document["files"] == {
            file.path.name: recorded(file.artefact, file.content) for file in files
        }

    def test_a_file_written_by_hand_at_a_recorded_path_is_left_in_place(self, tree: Path) -> None:
        """B leaves the project, and a header of the project's own stands where the generated
        ``B.h`` was: it holds other bytes than those recorded, so it is no file of DDD's. A run
        leaves it, a dry run first saying it would, reports it kept rather than removed, and
        records it no longer, so that no later run takes it back either."""
        write(self.rendered(tree, "A", "B"), manifest=self.owning(tree))
        header = tree / "gen" / "B.h"
        header.write_text("mine\n", encoding="utf-8")
        for dry_run in (True, False):
            results = write(self.rendered(tree, "A"), manifest=self.owning(tree), dry_run=dry_run)
            assert header.read_text(encoding="utf-8") == "mine\n"
            assert WriteResult(header, WriteStatus.REMOVED) not in results
            assert WriteResult(header, WriteStatus.KEPT) in results
        assert "B.h" not in self.entries(tree)
        results = write(self.rendered(tree, "A"), manifest=self.owning(tree))
        assert header.read_text(encoding="utf-8") == "mine\n"
        assert all(result.path != header for result in results)

    @pytest.mark.parametrize(
        "content",
        [
            pytest.param("s\n", id="found unchanged"),
            pytest.param("renamed\n", id="updated"),
        ],
    )
    def test_a_recorded_file_this_run_writes_under_another_name_is_not_taken_back(
        self, tree: Path, content: str
    ) -> None:
        """A component whose name changed only in its case, on a disk that does not tell case
        apart, read through posix paths: the record names ``Sensor.h``, the run writes
        ``SENSOR.h``, and the two are one file, which the run must not take back as a file it no
        longer writes - the header it has just written. No system of the matrix has such a disk,
        so a hard link stands here for the second spelling, two names of one file. A recorded
        file is weighed by what it is on the disk, and one this run writes or finds unchanged is
        taken back under no name."""
        out = tree / "gen"
        recorded_name = out / "Sensor.h"
        write([GeneratedFile(recorded_name, "s\n", "c")], manifest=Manifest(out, ["c"]))
        written = out / "Spelled.h"
        os.link(recorded_name, written)
        results = write([GeneratedFile(written, content, "c")], manifest=Manifest(out, ["c"]))
        assert WriteResult(recorded_name, WriteStatus.REMOVED) not in results
        assert [result.path for result in results] == [written]
        assert recorded_name.is_file()
        assert written.read_text(encoding="utf-8") == content

    def test_a_file_number_of_none_makes_no_two_files_one(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A file number of 0 is none at all: a system reports it where it has no number to give,
        and two files reading so are not one, so that a recorded file the run no longer writes is
        taken back all the same."""
        out = tree / "gen"
        write(
            [GeneratedFile(out / "a.h", "a\n", "c"), GeneratedFile(out / "b.h", "b\n", "c")],
            manifest=Manifest(out, ["c"]),
        )
        real = Path.stat

        def numberless(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
            found = real(path, follow_symlinks=follow_symlinks)
            return os.stat_result((found.st_mode, 0, 0, *found[3:]))

        monkeypatch.setattr(Path, "stat", numberless)
        results = write([GeneratedFile(out / "a.h", "a\n", "c")], manifest=Manifest(out, ["c"]))
        assert WriteResult(out / "b.h", WriteStatus.REMOVED) in results
        assert not (out / "b.h").exists()

    def test_what_a_run_wrote_through_is_recorded_and_never_read_back(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A fifo in the output directory, as the writer sees one: the record holds the digest of
        the bytes the run wrote through it, and a later run that no longer writes it neither reads
        it - a fifo's bytes are its reader's - nor takes it back."""
        out = tree / "gen"
        out.mkdir()
        fifo = out / "a.txt"
        fifo.write_text("old\n", encoding="utf-8")
        real_stat, real_is_file, real_read = Path.stat, Path.is_file, Path.read_bytes

        def as_a_fifo(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
            found = real_stat(path, follow_symlinks=follow_symlinks)
            if path != fifo:
                return found
            return os.stat_result((stat.S_IFIFO | stat.S_IMODE(found.st_mode), *found[1:]))

        def unread(path: Path) -> bytes:
            assert path != fifo, "a fifo was read, which waits for a writer"
            return real_read(path)

        monkeypatch.setattr(Path, "stat", as_a_fifo)
        monkeypatch.setattr(Path, "is_file", lambda path: path != fifo and real_is_file(path))
        monkeypatch.setattr(Path, "read_bytes", unread)
        write([GeneratedFile(fifo, "new\n", "c")], manifest=Manifest(out, ["c"]))
        record = json.loads((out / MANIFEST_NAME).read_text(encoding="utf-8"))
        assert record["files"] == {"a.txt": recorded("c", "new\n")}
        results = write([GeneratedFile(out / "b.txt", "b\n", "c")], manifest=Manifest(out, ["c"]))
        assert results == [WriteResult(out / "b.txt", WriteStatus.CREATED)]
        assert fifo.exists()

    def test_a_recorded_file_that_is_gone_is_neither_removed_nor_named(self, tree: Path) -> None:
        """Taken away by hand since: nothing to take back, nothing changed to leave, and the
        record names it no longer."""
        write(self.rendered(tree, "A", "B"), manifest=self.owning(tree))
        (tree / "gen" / "B.h").unlink()
        results = write(self.rendered(tree, "A"), manifest=self.owning(tree))
        assert all(result.path.name != "B.h" for result in results)
        assert "B.h" not in self.entries(tree)

    def test_a_recorded_file_that_cannot_be_read_is_left_in_place(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """What cannot be read cannot be shown to hold what DDD wrote: it is left as one changed
        since is, and the run goes on."""
        write(self.rendered(tree, "A", "B"), manifest=self.owning(tree))
        header = tree / "gen" / "B.h"
        real = Path.read_bytes

        def unreadable(path: Path) -> bytes:
            if path == header:
                raise PermissionError(errno.EACCES, "Permission denied", str(path))
            return real(path)

        monkeypatch.setattr(Path, "read_bytes", unreadable)
        results = write(self.rendered(tree, "A"), manifest=self.owning(tree))
        assert header.is_file()
        assert WriteResult(header, WriteStatus.KEPT) in results

    @pytest.mark.parametrize("read_as", ["gen/defs.h", "second"])
    def test_a_recorded_file_the_run_read_is_left_in_place(self, tree: Path, read_as: str) -> None:
        """A header DDD generated once and a template takes since is one of the project's sources:
        taken back, it was gone for the next run, which failed for want of it. The run leaves it, a
        dry run first saying it would, reports it kept, and records it no longer, so that no
        later run takes it back either, one that does not read it included. It is told as any
        file is, by what it is on the disk, so that a second name for it - a hard link, here -
        does as well. What the run did not read goes as before."""
        out = tree / "gen"
        files = [GeneratedFile(out / name, f"{name}\n", "c") for name in ("a.h", "defs.h", "old.h")]
        write(files, manifest=Manifest(out, ["c"]))
        os.link(out / "defs.h", tree / "second")
        for dry_run in (True, False):
            manifest = Manifest(out, ["c"], Files([tree / read_as]))
            assert write(files[:1], manifest=manifest, dry_run=dry_run) == [
                WriteResult(out / "a.h", WriteStatus.UNCHANGED),
                WriteResult(out / "old.h", WriteStatus.REMOVED),
                WriteResult(out / "defs.h", WriteStatus.KEPT),
            ]
            assert (out / "defs.h").read_text(encoding="utf-8") == "defs.h\n"
            assert (out / "old.h").exists() is dry_run
        assert self.entries(tree) == {"a.h": "c"}
        assert write(files[:1], manifest=Manifest(out, ["c"])) == [
            WriteResult(out / "a.h", WriteStatus.UNCHANGED)
        ]
        assert (out / "defs.h").is_file()

    def test_a_record_of_the_first_format_removes_nothing(self, tree: Path) -> None:
        """A record a DDD before format 2 kept names each file with no digest, so a run reading
        it has no bytes to weigh a file against: it removes none, says nothing of
        them, and records what it wrote alone - the leftovers of one run. A file it found
        unchanged is recorded with the digest of what it found, and taken back by the first run
        that no longer writes it."""
        files = self.rendered(tree, "A", "B", "C")
        write(files, manifest=self.owning(tree))
        self.first_format(tree, files)
        results = write(self.rendered(tree, "A", "C"), manifest=self.owning(tree))
        assert (tree / "gen" / "B.h").is_file()
        assert all(result.path.name != "B.h" for result in results)
        assert WriteResult(tree / "gen" / "C.h", WriteStatus.UNCHANGED) in results
        assert "B.h" not in self.entries(tree)
        results = write(self.rendered(tree, "A"), manifest=self.owning(tree))
        assert not (tree / "gen" / "C.h").exists()
        assert WriteResult(tree / "gen" / "C.h", WriteStatus.REMOVED) in results

    def test_an_artefact_this_run_does_not_produce_keeps_its_digests(self, tree: Path) -> None:
        """The entries of another artefact are carried over whole, digest and all, so that the
        run that produces it next still tells its files from changed ones; an entry of the first
        format, which holds none, is carried by no run."""
        files = self.rendered(tree, "A", "B")
        write(files, manifest=self.owning(tree))
        dictionary, _ = run_analysis(tree, pair(tree, "A", "B"))
        assert dictionary is not None
        only_a2l = render(dictionary, [A2lBackend(A2lOptions())], tree / "gen")
        write(only_a2l, manifest=self.owning(tree, "a2l"))
        header = next(file for file in files if file.path.name == "B.h")
        record = json.loads((tree / "gen" / MANIFEST_NAME).read_text(encoding="utf-8"))
        assert record["files"]["B.h"] == recorded("c", header.content)
        self.first_format(tree, files)
        write(only_a2l, manifest=self.owning(tree, "a2l"))
        assert set(self.entries(tree)) == {file.path.name for file in only_a2l}

    def test_an_artefact_this_run_does_not_produce_keeps_its_files(self, tree: Path) -> None:
        """``ddd generate a2l -o <the same directory>`` regenerates the a2l after the link
        "without touching the sources the image was built from" (section 6), so a run removes
        the stale files of the artefacts it produced and of no others."""
        write(self.rendered(tree, "A", "B"), manifest=self.owning(tree))
        dictionary, _ = run_analysis(tree, pair(tree, "A"))
        assert dictionary is not None
        only_a2l = render(dictionary, [A2lBackend(A2lOptions())], tree / "gen")
        write(only_a2l, manifest=self.owning(tree, "a2l"))
        assert (tree / "gen" / "B.h").is_file(), "the c artefact was not produced by that run"
        assert self.entries(tree)["B.h"] == "c"

    def test_a_dry_run_removes_nothing_and_records_nothing(self, tree: Path) -> None:
        write(self.rendered(tree, "A", "B"), manifest=self.owning(tree))
        before = (tree / "gen" / MANIFEST_NAME).read_bytes()
        results = write(self.rendered(tree, "A"), manifest=self.owning(tree), dry_run=True)
        assert (tree / "gen" / "B.h").is_file()
        assert (tree / "gen" / MANIFEST_NAME).read_bytes() == before
        assert WriteResult(tree / "gen" / "B.h", WriteStatus.REMOVED) in results

    def test_a_run_that_changes_nothing_writes_nothing(self, tree: Path) -> None:
        """The mtime promise reaches the record as well: a rerun that removes nothing and
        rewrites no artefact leaves the manifest untouched too."""
        write(self.rendered(tree, "A", "B"), manifest=self.owning(tree))
        record = tree / "gen" / MANIFEST_NAME
        stamp = record.stat().st_mtime_ns - 10**10
        os.utime(record, ns=(stamp, stamp))
        results = write(self.rendered(tree, "A", "B"), manifest=self.owning(tree))
        assert {result.status for result in results} == {WriteStatus.UNCHANGED}
        assert record.stat().st_mtime_ns == stamp

    @pytest.mark.parametrize("artefact", ["c", "a2l"])
    def test_a_run_of_one_artefact_that_changes_nothing_writes_nothing(
        self, tree: Path, artefact: str
    ) -> None:
        """A run that produces one artefact into the directory a run of both filled, and finds
        each of its files unchanged, leaves the record untouched as well: the record it makes,
        of the files it wrote and of the other artefact's it carries over, names the same files
        with the same digests as the one the run of both wrote."""
        files = self.rendered(tree, "A", "B")
        write(files, manifest=self.owning(tree))
        record = tree / "gen" / MANIFEST_NAME
        stamp = record.stat().st_mtime_ns - 10**10
        os.utime(record, ns=(stamp, stamp))
        produced = [file for file in files if file.artefact == artefact]
        results = write(produced, manifest=self.owning(tree, artefact))
        assert {result.status for result in results} == {WriteStatus.UNCHANGED}
        assert record.stat().st_mtime_ns == stamp

    def test_what_a_run_takes_back_is_reported_alike_whatever_order_the_record_lists_it_in(
        self, tree: Path
    ) -> None:
        """B and C leave the project, once with the record a run wrote and once with the same
        record listing its files the other way round, as one edited by hand may: the run takes
        back the same two headers, and reports them in the same order."""
        reported: list[list[WriteResult]] = []
        for edited in (False, True):
            write(self.rendered(tree, "A", "B", "C"), manifest=self.owning(tree))
            if edited:
                record = tree / "gen" / MANIFEST_NAME
                document = json.loads(record.read_text(encoding="utf-8"))
                document["files"] = dict(reversed(document["files"].items()))
                record.write_text(json.dumps(document), encoding="utf-8")
            results = write(self.rendered(tree, "A"), manifest=self.owning(tree))
            reported.append([result for result in results if result.status is WriteStatus.REMOVED])
        assert {result.path.name for result in reported[0]} == {"B.h", "C.h"}
        assert reported[1] == reported[0]

    def test_a_write_that_fails_removes_nothing_and_keeps_the_record(self, tree: Path) -> None:
        """The record is renamed last of all, so a run that could not write its artefacts
        leaves the previous one describing what is still on disk."""
        write(self.rendered(tree, "A", "B"), manifest=self.owning(tree))
        before = (tree / "gen" / MANIFEST_NAME).read_bytes()
        blocked = tree / "gen" / "ddd_globals.c"
        blocked.unlink()
        blocked.mkdir()
        with pytest.raises(OSError):
            write(self.rendered(tree, "A"), manifest=self.owning(tree))
        assert (tree / "gen" / "B.h").is_file()
        assert (tree / "gen" / MANIFEST_NAME).read_bytes() == before

    def test_a_removal_that_fails_is_named_and_keeps_the_record(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A stale file that cannot be deleted - held open, or read only - fails the run and
        stays in the record, so the next run tries again rather than losing track of it."""
        write(self.rendered(tree, "A", "B"), manifest=self.owning(tree))
        before = (tree / "gen" / MANIFEST_NAME).read_bytes()
        real_unlink = Path.unlink

        def refuse(path: Path, **keywords: Any) -> None:
            if path.name == "B.h":
                raise OSError(errno.EACCES, "Access is denied", str(path))
            real_unlink(path, **keywords)

        monkeypatch.setattr(Path, "unlink", refuse)
        with pytest.raises(RemovalError) as excinfo:
            write(self.rendered(tree, "A"), manifest=self.owning(tree))
        assert excinfo.value.filename == str(tree / "gen" / "B.h")
        assert (tree / "gen" / MANIFEST_NAME).read_bytes() == before
        assert not any((tree / "gen").glob("*.ddd-staging"))

    @pytest.mark.parametrize(
        "broken",
        [
            pytest.param("[]", id="not an object"),
            pytest.param('{"format": 99, "files": {}}', id="a format this version has not got"),
            pytest.param('{"format": 1}', id="no files at all"),
            pytest.param('{"format": 1, "files": {"B.h": 7}}', id="a file recorded under no name"),
            pytest.param('{"format": 2}', id="no files at all in the second format"),
            pytest.param('{"format": 2, "files": {"B.h": "c"}}', id="an entry of the first format"),
            pytest.param(
                '{"format": 2, "files": {"B.h": {"artefact": "c"}}}', id="an entry with no digest"
            ),
            pytest.param(
                '{"format": 2, "files": {"B.h": {"artefact": "c", "sha256": 7}}}',
                id="a digest that is no text",
            ),
            pytest.param(
                '{"format": 2, "files": {"B.h": {"artefact": 7, "sha256": "00"}}}',
                id="an entry under no artefact",
            ),
            pytest.param("{ not json", id="not json"),
        ],
    )
    def test_a_record_this_version_cannot_read_removes_nothing(
        self, tree: Path, broken: str
    ) -> None:
        """A manifest a newer DDD wrote, or a hand edit broke, is one this run declines rather
        than misreads - and it is rewritten, so the next run owns the directory again. It is
        read to decide what to *delete*, which is the argument for reading it strictly: nothing
        of it is taken back, left in place as changed, carried into the record written, or
        trusted to name a file whose stage is DDD's to take away."""
        write(self.rendered(tree, "A", "B"), manifest=self.owning(tree))
        (tree / "gen" / MANIFEST_NAME).write_text(broken, encoding="utf-8")
        stage = tree / "gen" / ("B.h" + base.STAGING_SUFFIX)
        stage.write_text("left\n", encoding="utf-8")
        results = write(self.rendered(tree, "A"), manifest=self.owning(tree))
        assert (tree / "gen" / "B.h").is_file()
        assert stage.is_file()
        assert {result.status for result in results} <= {
            WriteStatus.CREATED,
            WriteStatus.UPDATED,
            WriteStatus.UNCHANGED,
        }
        assert set(self.entries(tree)) >= {"A.h", "ddd_globals.c"}
        assert "B.h" not in self.entries(tree)

    def test_a_recorded_path_outside_the_directory_is_never_removed(self, tree: Path) -> None:
        """The record names files under the directory the run owns; anything else in it - a
        hand edit, an absolute path - names something this run has no claim on. Recorded with
        the digest of the bytes it holds, so that what keeps it is where it is."""
        write(self.rendered(tree, "A"), manifest=self.owning(tree))
        outside = tree / "outside.h"
        outside.write_text("mine\n", encoding="utf-8")
        record = tree / "gen" / MANIFEST_NAME
        written = json.loads(record.read_text(encoding="utf-8"))
        written["files"]["../outside.h"] = recorded("c", "mine\n")
        record.write_text(json.dumps(written), encoding="utf-8")
        write(self.rendered(tree, "A"), manifest=self.owning(tree))
        assert outside.read_text(encoding="utf-8") == "mine\n"

    def test_the_record_is_not_reported_as_a_generated_file(self, tree: Path) -> None:
        """It is bookkeeping rather than an artefact: what a run reports is what it generated."""
        results = write(self.rendered(tree, "A"), manifest=self.owning(tree))
        assert (tree / "gen" / MANIFEST_NAME).is_file()
        assert MANIFEST_NAME not in {result.path.name for result in results}


class TestStringInitialisers:
    """A string init is a c string literal; c fills the rest of the array with zero."""

    def string(
        self, init: object, *, datatype: str = "uint8", kind: str = "value_block", size: int = 16
    ) -> dict[str, Any]:
        return simple(
            declare(
                "local",
                "Label",
                datatype,
                kind=kind,
                conversion={"kind": "string"},
                dimensions=[size],
                init=init,
            )
        )

    def test_a_string_init_is_a_string_literal(self, tree: Path) -> None:
        files = generate(tree, self.string("V1.2.3"))
        assert 'const uint8_t Label[16] = "V1.2.3";' in files["ddd_globals.c"]

    def test_the_literal_escapes_what_c_reads_specially(self, tree: Path) -> None:
        """A quote, a backslash, and ``?`` - two of which before ``=`` form a trigraph."""
        files = generate(tree, self.string('a "b" \\ ??=', size=32))
        assert r'const uint8_t Label[32] = "a \"b\" \\ \?\?=";' in files["ddd_globals.c"]

    def test_the_empty_string_is_an_explicit_initialiser(self, tree: Path) -> None:
        files = generate(tree, self.string("", kind="measurement"))
        assert 'uint8_t Label[16] = "";' in files["ddd_globals.c"]

    def test_a_list_init_on_a_string_object_renders_as_bytes(self, tree: Path) -> None:
        files = generate(tree, self.string([86, 49, 0, 0], size=4))
        assert "const uint8_t Label[4] = { 86U, 49U, 0U, 0U };" in files["ddd_globals.c"]

    def test_a_signed_byte_string_takes_the_same_literal(self, tree: Path) -> None:
        files = generate(tree, self.string("abc", datatype="sint8", size=8))
        assert 'const int8_t Label[8] = "abc";' in files["ddd_globals.c"]


class TestRetainingADefinitionAGarbageCollectingLinkWouldDrop:
    """``DDD_RETAIN``, which the example ``ddd_globals.c`` template puts before every definition:
    empty unless the project defines it, and then what keeps the object under ``--gc-sections``."""

    RETAIN = "__attribute__((used, retain))"

    @staticmethod
    def generated(directory: Path) -> Path:
        from ddd.cli import main

        arguments = ["generate", "c", str(DEMO), "-o", str(directory), "-t"]
        assert main([*arguments, str(EXAMPLES / "templates")]) == 0
        return directory / "ddd_globals.c"

    @staticmethod
    def compiler() -> str:
        gcc = shutil.which("gcc")
        assert gcc, "no gcc on the path: the objects a link keeps are counted from its output"
        return gcc

    def run(self, *command: str | Path) -> str:
        done = subprocess.run(
            [str(part) for part in command], capture_output=True, text=True, check=False
        )
        assert done.returncode == 0, done.stderr
        return done.stdout

    def kept(self, tmp_path: Path, *flags: str) -> tuple[set[str], set[str], bytes, str]:
        """Link the generated definitions with ``-fdata-sections`` and ``--gc-sections`` against
        a ``main`` that references none of them: the objects the unit defines, the ones the image
        keeps, the image's first bytes, and its path."""
        source = self.generated(tmp_path / "gen")
        main_c = tmp_path / "main.c"
        main_c.write_text("int main(void) { return 0; }\n", encoding="utf-8")
        include = f"-I{DEMO.parent / 'include'}"
        gcc = self.compiler()
        self.run(gcc, "-g", "-O2", "-fdata-sections", include, f"-I{source.parent}", *flags,
                 "-c", source, "-o", tmp_path / "globals.o")  # fmt: skip
        self.run(gcc, "-g", "-O2", "-c", main_c, "-o", tmp_path / "main.o")
        image = tmp_path / "image.exe"
        self.run(gcc, "-Wl,--gc-sections", tmp_path / "main.o", tmp_path / "globals.o", "-o", image)

        def objects(path: Path) -> set[str]:
            symbols = (line.split() for line in self.run("nm", path).splitlines())
            return {s[2].removeprefix("_") for s in symbols if len(s) == 3 and s[1] in "BbDdRrGgSs"}

        defined = objects(tmp_path / "globals.o")
        return defined, defined & objects(image), image.read_bytes()[:4], str(image)

    def test_the_macro_keeps_every_definition_on_elf_and_no_more_than_the_empty_one_on_pe(
        self, tmp_path: Path
    ) -> None:
        """Measured on ELF with gcc 15.2.0 and binutils 2.46: the empty macro and ``used`` alone
        keep nothing, and ``used, retain`` keeps every object. On PE gcc ignores ``retain``, so the
        macro keeps what the empty one does, whatever the linker leaves of that: no count is held
        there, since it is the linker's."""
        defined, empty, magic, _ = self.kept(tmp_path / "empty")
        _, used, _, _ = self.kept(tmp_path / "used", "-DDDD_RETAIN=__attribute__((used))")
        _, retained, _, _ = self.kept(tmp_path / "retain", f"-DDDD_RETAIN={self.RETAIN}")
        version = self.run(self.compiler(), "--version").splitlines()[0]
        met = f"{version}: the empty macro kept {sorted(empty)}, used {sorted(used)}"
        assert len(defined) >= 20, met
        if magic == b"\x7fELF":
            assert empty == used == set(), met
            assert retained == defined, f"{met}, used and retain {sorted(retained)}"
        else:
            assert magic[:2] == b"MZ", met
            assert used == retained == empty, f"{met}, used and retain {sorted(retained)}"

    def test_the_a2l_of_an_image_without_them_says_the_addresses_are_missing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """On an ELF image the a2l run warns ``address-missing``; the reader reads no other
        format, so what a PE leg holds is that the image it linked is a PE one."""
        from ddd.cli import main

        _, _, magic, image = self.kept(tmp_path / "empty")
        if magic != b"\x7fELF":
            assert magic[:2] == b"MZ", "the linked image is neither an ELF nor a PE one"
            return
        arguments = ["generate", "a2l", str(DEMO), "--image", image, "-o", str(tmp_path / "a2l")]
        main(arguments)
        assert "warning[address-missing]" in capsys.readouterr().err

    def test_the_macro_defaults_to_nothing_and_the_c_compiles_as_it_did(
        self, tmp_path: Path
    ) -> None:
        """Compiled to assembly, the unit with ``DDD_RETAIN`` before each definition is the unit
        without it, byte for byte."""
        source = self.generated(tmp_path / "with")
        text = source.read_text(encoding="utf-8")
        assert text.count("DDD_RETAIN ") >= 20
        without = tmp_path / "without"
        without.mkdir()
        (without / "ddd_globals.c").write_text(
            text.replace("DDD_RETAIN ", ""), encoding="utf-8", newline="\n"
        )
        for directory in (source.parent, without):
            self.run(
                self.compiler(), "-S", "-O2", "-g0", "-fdata-sections", f"-I{source.parent}",
                f"-I{DEMO.parent / 'include'}", directory / "ddd_globals.c",
                "-o", directory / "out.s",
            )  # fmt: skip
        assert (source.parent / "out.s").read_bytes() == (without / "out.s").read_bytes()


class TestOneGuardForOneComponent:
    """Two components must not open one include guard: a file including both headers finds the
    second one preprocessed away, and ``compile.sh`` compiles each header alone."""

    @staticmethod
    def two(tree: Path, first: str, second: str) -> dict[str, str]:
        return generate(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(first, declare("output", "FromFirst")),
                "b.ddd.json": component(second, declare("output", "FromSecond")),
            },
        )

    @staticmethod
    def guard_of(header: str) -> str:
        return header.split("#ifndef ", 1)[1].split("\n", 1)[0]

    def test_a_trailing_underscore_has_a_prefix_of_its_own(self, tree: Path) -> None:
        files = self.two(tree, "Valve", "Valve_")
        assert self.guard_of(files["Valve.h"]) == "DDD_COMPONENT_VALVE_H"
        assert self.guard_of(files["Valve_.h"]) == "DDD_COMPONENTS_TRAILING_VALVE_H"

    def test_a_leading_underscore_has_a_prefix_of_its_own(self, tree: Path) -> None:
        files = self.two(tree, "valve", "_valve")
        assert self.guard_of(files["valve.h"]) == "DDD_COMPONENT_VALVE_H"
        assert self.guard_of(files["_valve.h"]) == "DDD_COMPONENTS_LEADING_VALVE_H"

    def test_both_edges_have_a_prefix_of_their_own(self, tree: Path) -> None:
        files = self.two(tree, "_valve_", "valve")
        assert self.guard_of(files["_valve_.h"]) == "DDD_COMPONENTS_BOTH_VALVE_H"

    def test_no_two_of_these_names_share_a_guard(self, tree: Path) -> None:
        names = ["v", "_v", "v_", "_v_", "v_w", "_v_w", "v_w_", "_v_w_", "leading_v", "both_v"]
        guards = [component_guard(name) for name in names]
        assert len(set(guards)) == len(names)

    def test_a_file_including_both_headers_compiles_under_the_ci_flags(self, tree: Path) -> None:
        files = self.two(tree, "Valve", "Valve_")
        directory = tree / "gen"
        directory.mkdir()
        for name, content in files.items():
            (directory / name).write_text(content, encoding="utf-8")
        done = compiled(
            directory,
            '#include "Valve.h"\n#include "Valve_.h"\n'
            "unsigned char read_both(void) { return (unsigned char)(FromFirst + FromSecond); }\n",
        )
        assert done.returncode == 0, done.stderr

    def test_a_name_with_no_edge_underscore_keeps_the_guard_it_had(self, tree: Path) -> None:
        files = self.two(tree, "ValveHub", "Valve_Hub")
        assert self.guard_of(files["ValveHub.h"]) == "DDD_COMPONENT_VALVEHUB_H"
        assert self.guard_of(files["Valve_Hub.h"]) == "DDD_COMPONENT_VALVE_HUB_H"

    def test_no_guard_is_a_reserved_identifier(self, tree: Path) -> None:
        """The screen the analysis applies to a component's own name: a double underscore
        anywhere, or an underscore and a capital at the start."""
        for name in ("valve", "_valve", "valve_", "_v_", "v_w", "_v_w_"):
            files = self.two(tree / name, name, "Other")
            guard = self.guard_of(files[f"{name}.h"])
            assert not is_reserved_identifier(guard), guard
            assert re.fullmatch(r"[A-Z][A-Z0-9_]*", guard), guard

    def test_the_shared_headers_keep_theirs(self, tree: Path) -> None:
        files = self.two(tree, "Valve", "Valve_")
        assert self.guard_of(files["ddd_types.h"]) == "DDD_TYPES_H"
        assert self.guard_of(files["ddd_globals.h"]) == "DDD_GLOBALS_H"


class TestADescriptionEndingInATrigraph:
    """``??/`` is a backslash to a compiler that reads trigraphs, and at the end of a line it
    splices the next one: ``-Wtrigraphs``, which the CI flags turn into an error, stops it.
    The component's description ends a line in the component header and in the file of
    definitions."""

    @pytest.mark.parametrize("ending", ["=", "(", "/", ")", "'", "<", "!", ">", "-"])
    def test_a_component_description_ending_in_any_trigraph_compiles_under_the_ci_flags(
        self, tree: Path, ending: str
    ) -> None:
        description = f"Reads??{ending}"
        files = generate(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("C", declare("output", "Value"), description=description),
            },
        )
        directory = tree / "gen"
        directory.mkdir()
        for name, content in files.items():
            (directory / name).write_text(content, encoding="utf-8")
        for unit in (
            '#include "C.h"\n',
            '#include "ddd_globals.h"\n',
            '#include "ddd_globals.c"\n',
        ):
            done = compiled(directory, unit)
            assert done.returncode == 0, done.stderr
        assert f"Reads? ?{ending}\n" in files["C.h"]
        assert all(
            description not in content
            for name, content in files.items()
            if name.endswith((".c", ".h"))
        )


_CONDITION = "defined(DDD_WITH_THE_OPTIONAL)"
"""What every conditional object of :class:`TestTheExampleTemplatesCompile` is declared under."""

_CONDITIONAL = ("CalMeasurement", "CalParameter", "CalOutput", "CalLocal")
"""The names declared under :data:`_CONDITION`. Component A has ``CalMeasurement``, a
measurement, ``CalParameter``, a calibration object, and ``CalOutput``, an output. The c file
loops over measurements and over calibration objects apart, each loop with a guard of its own,
which is why A holds both. Component B reads ``CalOutput`` as an input and has the local
``CalLocal``."""


def _the_example_project() -> dict[str, Any]:
    """One project of two components, written to be rendered by the example templates.

    It holds the conditional objects of :data:`_CONDITIONAL`, an axis, a curve, a map, an enum, a
    structure with a description of its own and a described member, and a parameter placed in a
    section. It holds no object with a linear conversion, no constant, no boolean, no external
    type and no description of a component, so none of what the templates write for those is in
    what it renders.
    """
    return {
        "project.ddd.json": project(
            "P", "types.ddd.json", "sections.ddd.json", "a.ddd.json", "b.ddd.json"
        ),
        "sections.ddd.json": {
            "sections": [{"section": ".calib", "access": "read-only", "alignment": 4}]
        },
        "types.ddd.json": {
            "types": [
                {
                    "type": "struct",
                    "name": "Pair_t",
                    "description": "two halves",
                    "members": [
                        {
                            "name": "low",
                            "member": "value",
                            "datatype": "uint16",
                            "conversion": {"kind": "identity"},
                            "description": "the low half",
                        }
                    ],
                }
            ]
        },
        "a.ddd.json": component(
            "A",
            declare("local", "Axis", "uint16", kind="axis", size=3, init=[1, 2, 3]),
            declare("local", "Curve", "uint8", kind="curve", axis="Axis"),
            declare("local", "Map", "uint8", kind="map", x_axis="Axis", y_axis="Axis"),
            declare(
                "local",
                "Mode",
                conversion={
                    "kind": "enum",
                    "name": "Mode_t",
                    "enumerators": [{"name": "OFF", "value": 0}, {"name": "ON", "value": 1}],
                },
            ),
            declare("local", "Pair", typename="Pair_t"),
            declare("local", "Placed", "uint8", kind="parameter", init=1, section=".calib"),
            declare("local", "CalMeasurement", condition=_CONDITION),
            declare("local", "CalParameter", kind="parameter", init=1, condition=_CONDITION),
            declare("output", "CalOutput", condition=_CONDITION),
        ),
        "b.ddd.json": component(
            "B",
            declare("input", "CalOutput", condition=_CONDITION),
            declare("local", "CalLocal", condition=_CONDITION),
        ),
    }


def _written_beside(tree: Path, files: dict[str, str]) -> Path:
    """The c files among ``files`` written into a directory of their own, which a unit compiles
    beside."""
    directory = tree / "gen"
    directory.mkdir()
    for name, content in files.items():
        if name.endswith((".c", ".h")):
            (directory / name).write_text(content, encoding="utf-8")
    return directory


class TestTheExampleTemplatesCompile:
    """What the example templates write is C under the flags CI compiles with, and what they
    guard is guarded: with the condition false, a unit that declares the guarded names as
    something else compiles beside each file only if nothing of them is left outside its
    ``#if``. With the condition true every guard lets its line through, which shows no more than
    that what is guarded is C."""

    @staticmethod
    def written(tree: Path) -> Path:
        return _written_beside(tree, generate(tree, _the_example_project()))

    @staticmethod
    def elsewhere() -> str:
        """The conditional names, each declared as a type no generated line declares them as."""
        return "".join(f"double {name};\n" for name in _CONDITIONAL)

    def test_the_c_file_compiles_with_the_conditions_true(self, tree: Path) -> None:
        directory = self.written(tree)
        done = compiled(
            directory,
            '#define DDD_WITH_THE_OPTIONAL 1\n#include "ddd_globals.c"\n'
            "unsigned char read_all(void)\n{\n"
            "    return (unsigned char)(CalMeasurement + CalParameter + CalOutput + CalLocal);\n"
            "}\n",
        )
        assert done.returncode == 0, done.stderr

    def test_the_c_file_compiles_with_the_conditions_false(self, tree: Path) -> None:
        directory = self.written(tree)
        done = compiled(directory, '#include "ddd_globals.c"\n' + self.elsewhere())
        assert done.returncode == 0, done.stderr

    @pytest.mark.parametrize("header", ["ddd_globals.h", "A.h", "B.h", "ddd_types.h"])
    def test_each_header_compiles_alone_with_the_conditions_false(
        self, tree: Path, header: str
    ) -> None:
        directory = self.written(tree)
        done = compiled(directory, f'#include "{header}"\n' + self.elsewhere())
        assert done.returncode == 0, done.stderr

    @pytest.mark.parametrize("header", ["ddd_globals.h", "A.h", "B.h"])
    def test_each_header_compiles_alone_with_the_conditions_true(
        self, tree: Path, header: str
    ) -> None:
        directory = self.written(tree)
        done = compiled(directory, f'#define DDD_WITH_THE_OPTIONAL 1\n#include "{header}"\n')
        assert done.returncode == 0, done.stderr

    @pytest.mark.parametrize(
        ("header", "declared"),
        [
            ("ddd_globals.h", ("CalMeasurement", "CalParameter", "CalOutput", "CalLocal")),
            ("A.h", ("CalMeasurement", "CalParameter", "CalOutput")),
            ("B.h", ("CalOutput", "CalLocal")),
        ],
    )
    def test_the_unit_that_redeclares_the_names_is_refused_where_they_are_declared(
        self, tree: Path, header: str, declared: tuple[str, ...]
    ) -> None:
        """The control: the unit of the tests above, which compiles with the condition false,
        is refused with it true, once for each name the header declares. A unit that fails for a
        reason that has nothing to do with the guards fails the first state too; a fault inside a
        guard can leave the first state compiling, and then the tests that compile with the
        condition set are what catch it."""
        directory = self.written(tree)
        unit = f'#include "{header}"\n' + self.elsewhere()
        false = compiled(directory, unit)
        assert false.returncode == 0, false.stderr
        done = compiled(directory, "#define DDD_WITH_THE_OPTIONAL 1\n" + unit)
        assert done.returncode != 0
        assert all(name in done.stderr for name in declared), done.stderr


class TestAProjectWithNoVariable:
    """The file of definitions of a project with no object holds one ``typedef``, which keeps it
    from being an empty translation unit. A compile cannot tell: the header it includes declares
    things of its own, so the line is held by its text."""

    @staticmethod
    def written(tree: Path) -> tuple[dict[str, str], Path]:
        files = generate(
            tree,
            {"project.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": component("A")},
        )
        return files, _written_beside(tree, files)

    def test_the_file_of_definitions_holds_the_typedef(self, tree: Path) -> None:
        files, _ = self.written(tree)
        assert "\ntypedef int ddd_no_global_variables_t;\n" in files["ddd_globals.c"]

    def test_a_project_with_an_object_does_not_hold_it(self, tree: Path) -> None:
        files = generate(tree, simple(declare("local", "A")))
        assert "ddd_no_global_variables_t" not in files["ddd_globals.c"]

    def test_the_file_compiles_under_the_ci_flags(self, tree: Path) -> None:
        _, directory = self.written(tree)
        done = compiled(directory, '#include "ddd_globals.c"\n')
        assert done.returncode == 0, done.stderr


class TestWhatADescriptionBecomes:
    """What a description becomes in the generated c, record by record, with the line it is."""

    def test_a_structures_description_follows_its_name_in_the_comment_above_it(
        self, tree: Path
    ) -> None:
        files = generate(tree, _the_example_project())
        assert "\n/* Pair_t - two halves */\ntypedef struct\n" in files["ddd_types.h"]

    def test_a_structure_with_no_description_is_headed_by_its_name_alone(self, tree: Path) -> None:
        project_files = _the_example_project()
        project_files["types.ddd.json"]["types"][0].pop("description")
        files = generate(tree, project_files)
        assert "\n/* Pair_t */\ntypedef struct\n" in files["ddd_types.h"]

    def test_a_members_description_ends_its_line(self, tree: Path) -> None:
        files = generate(tree, _the_example_project())
        assert (
            "typedef struct\n{\n    uint16_t low; /**< the low half */\n} Pair_t;\n"
            in files["ddd_types.h"]
        )

    def test_a_member_with_no_description_has_no_comment(self, tree: Path) -> None:
        project_files = _the_example_project()
        project_files["types.ddd.json"]["types"][0]["members"][0].pop("description")
        files = generate(tree, project_files)
        assert "typedef struct\n{\n    uint16_t low;\n} Pair_t;\n" in files["ddd_types.h"]

    def test_an_axis_comment_is_the_description_the_unit_and_what_the_object_is(
        self, tree: Path
    ) -> None:
        """The line stands directly above the axis's own, in each file that holds it."""
        files = generate(
            tree,
            simple(
                declare(
                    "local",
                    "Rpm",
                    "uint16",
                    kind="axis",
                    size=3,
                    init=[1, 2, 3],
                    description="Engine speed",
                    unit="rpm",
                )
            ),
        )
        comment = "/** Engine speed [rpm] (calibration axis, 3 points) */\n"
        assert (
            f"{comment}DDD_RETAIN const uint16_t Rpm[3] = {{ 1U, 2U, 3U }};"
            in (files["ddd_globals.c"])
        )
        assert f"{comment}extern const uint16_t Rpm[3];" in files["ddd_globals.h"]
        assert f"{comment}extern const uint16_t Rpm[3];" in files["A.h"]

    def test_an_axis_with_nothing_to_say_still_says_what_it_is(self, tree: Path) -> None:
        files = generate(
            tree,
            simple(declare("local", "Rpm", "uint16", kind="axis", size=3, init=[1, 2, 3])),
        )
        assert "/** (calibration axis, 3 points) */\nextern const uint16_t Rpm[3];" in files["A.h"]


class TestWhatAFileLeavesOut:
    @staticmethod
    def rendered(tree: Path, templates: dict[str, str]) -> dict[str, str]:
        directory = tree / "templates"
        for name, text in templates.items():
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="")
        return generate(
            tree,
            simple(declare("local", "A")),
            template_dir=directory,
            emit_a2l=False,
        )

    def test_a_template_in_a_subdirectory_renders_no_file(self, tree: Path) -> None:
        files = self.rendered(tree, {"top.c.jinja2": "top\n", "sub/inner.c.jinja2": "inner\n"})
        assert files == {"top.c": "top\n"}

    def test_a_template_in_a_subdirectory_can_still_be_imported(self, tree: Path) -> None:
        files = self.rendered(
            tree,
            {
                "top.c.jinja2": '{% import "sub/words.jinja2" as words %}{{ words.say() }}\n',
                "sub/words.jinja2": "{% macro say() %}from the subdirectory{% endmacro %}\n",
            },
        )
        assert files == {"top.c": "from the subdirectory\n"}

    def test_the_spaces_before_a_block_tag_are_not_written(self, tree: Path) -> None:
        """A template whose ``{% if %}`` is indented leaves no spaces where the tag stood; the
        text between the tags keeps its own."""
        files = self.rendered(
            tree,
            {
                "t.c.jinja2": (
                    "first\n    {% if true %}\n    kept\n    {% endif %}\n"
                    "  {% for _ in [1] %}\n  looped\n  {% endfor %}\nlast\n"
                )
            },
        )
        assert files == {"t.c": "first\n    kept\n  looped\nlast\n"}

    def test_the_final_newline_of_a_template_is_written_once(self, tree: Path) -> None:
        """A template that ends its last line keeps that newline and gets no second, and keeps a
        blank line it ends with; one that does not end its last line is given one."""
        files = self.rendered(
            tree,
            {"t.c.jinja2": "one line\n", "u.c.jinja2": "no newline", "v.c.jinja2": "kept\n\n"},
        )
        assert files == {"t.c": "one line\n", "u.c": "no newline\n", "v.c": "kept\n\n"}

    def test_a_block_tag_on_a_line_of_its_own_leaves_no_blank_line(self, tree: Path) -> None:
        files = self.rendered(
            tree, {"t.c.jinja2": "{% for n in [1, 2] %}\nrow {{ n }}\n{% endfor %}\nend\n"}
        )
        assert files == {"t.c": "row 1\nrow 2\nend\n"}

    def test_every_file_of_the_example_templates_ends_in_one_newline(self, tree: Path) -> None:
        for name, files in (
            ("full", generate(tree / "full", _the_example_project())),
            (
                "empty",
                generate(
                    tree / "empty",
                    {"project.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": component("A")},
                ),
            ),
        ):
            for filename, content in files.items():
                if filename.endswith((".c", ".h")):
                    assert content.endswith("\n"), (name, filename)
                    assert not content.endswith("\n\n"), (name, filename)

    def test_a_component_that_declares_nothing_says_so_and_no_other_does(self, tree: Path) -> None:
        files = generate(
            tree,
            {
                "project.ddd.json": project(
                    "P", "outputs.ddd.json", "inputs.ddd.json", "locals.ddd.json", "none.ddd.json"
                ),
                "outputs.ddd.json": component("Outputs", declare("output", "Out")),
                "inputs.ddd.json": component("Inputs", declare("input", "Out")),
                "locals.ddd.json": component("Locals", declare("local", "Mine")),
                "none.ddd.json": component("None_"),
            },
        )
        said = "This component declares no global variable."
        assert {
            name for name in ("Outputs", "Inputs", "Locals", "None_") if said in files[f"{name}.h"]
        } == {"None_"}
