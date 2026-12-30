"""Shared helpers for the DDD test suite."""

from __future__ import annotations

import ast
import contextlib
import errno
import functools
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import pytest

from a2l_reader import faults, line_of
from ddd.analysis import analyze
from ddd.backends import (
    A2lBackend,
    A2lOptions,
    Backend,
    ByteOrder,
    CBackend,
    COptions,
    GeneratedFile,
    render,
)
from ddd.build_info import BUILD_INFO_FILENAME, BuildInfo, build_info_text
from ddd.diagnostics import DiagnosticBag, SeverityPolicy
from ddd.ir import DataDictionary
from ddd.loading import load_workspace
from ddd.models.common import OBJECT_ID_ALPHABET, OBJECT_ID_LENGTH

if TYPE_CHECKING:
    # The editors' modules, named for annotations only. Importing them here would load the
    # language server and the browser interface into every test of the core, which is what
    # tests/test_layers.py holds the core's own modules to never doing; each helper below that
    # needs one imports it where it uses it.
    from ddd.gui.session import Revision, Session, Snapshot
    from ddd.lsp.navigation import Index

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = EXAMPLES / "demo" / "demo.ddd.json"
INCONSISTENT = EXAMPLES / "inconsistent" / "project.ddd.json"
SOURCE_ROOT = Path(__file__).resolve().parents[1] / "src"

DESCRIPTION_NAMES: Final[Mapping[str, bool]] = {
    "components/controller.ddd.json": True,
    "components/Controller.DDD.JSON": True,
    "components/logger.Ddd.Json": True,
    "a.dDd.JsOn": True,
    "v1.3.ddd.json": True,
    "components/controller.json": False,
    "package.json": False,
    "ddd.json": False,
    "a.ddd.json.bak": False,
    "a.DDD.JSON~": False,
    "a.ddd.jsonc": False,
    "a_ddd.json": False,
    "a.ddd-json": False,
    "src/main.c": False,
}
"""Paths named as a description, in every case, and paths named as nothing of the sort, each with
whether it is one: the table the tool's test of a description's name
(:func:`ddd.loading.named_as_a_description`), the CMake module's and the pre-commit hook's are held
to."""


def source_files() -> dict[str, Path]:
    """Every module of ``src/ddd`` by its dotted name, and the file that holds it.

    The names are spelled as the tree's own files spell them, letter case included, whatever the
    file system does with case; it reads the names of files alone and loads no module."""
    files: dict[str, Path] = {}
    for path in sorted((SOURCE_ROOT / "ddd").rglob("*.py")):
        parts = list(path.relative_to(SOURCE_ROOT).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        files[".".join(parts)] = path
    return files


@functools.cache
def source_names() -> frozenset[str]:
    """The names of :func:`source_files`, read once: nothing a caller does changes what another
    reads."""
    return frozenset(source_files())


def placement(image: Path, name: str) -> tuple[str, bool]:
    """The section the symbol table puts the variable ``name`` of an ELF image in, and whether
    that section is writable: what the toolchain that linked it decided, read with pyelftools
    and not with DDD's reader."""
    from elftools.elf.constants import SH_FLAGS
    from elftools.elf.elffile import ELFFile

    with image.open("rb") as stream:
        elf = ELFFile(stream)
        symbols = elf.get_section_by_name(".symtab")
        assert symbols is not None, f"{image.name} has no symbol table"
        (symbol,) = symbols.get_symbol_by_name(name)
        section = elf.get_section(symbol["st_shndx"])
        return section.name, bool(section["sh_flags"] & SH_FLAGS.SHF_WRITE)


A2L_WORD: Final = re.compile(r"\b[A-Z][A-Z0-9_]*\b")
"""What counts as a word of the a2l format in a line of the writer: capitals, digits and
underscores."""

A2L_WORDS_NOT_ASAP2S: Final = frozenset(
    {
        "ASAP2", "UTF", "NONE", "DEG", "MICRO", "OHM", "PCT",
        "CM_", "CM_IDENT_", "CM_LIN_", "CM_TAB_", "CTAB_", "RL_", "RL_AXIS_", "RL_VALUES_",
        "VTAB_",
        "NO_COMPU_METHOD", "NO_INPUT_QUANTITY",
    }
)  # fmt: skip
"""What the writer's code spells in capitals that is not a keyword of ASAP2 1.6.1: the prefixes of
the names it makes, the units' words, and the two placeholders it writes in a name's place."""


def a2l_template_words(*, xcp: bool = False) -> set[str]:
    """The words the a2l template spells, outside its substitutions, strings and comments.

    The block of ``IF_DATA XCP`` is the metalanguage's and not ASAP2's, so it is left out
    unless ``xcp`` asks for the words of that block alone."""
    from ddd.backends import a2l as a2l_package

    source = (Path(a2l_package.__file__).parent / "templates" / "project.a2l.jinja").read_text(
        encoding="utf-8"
    )
    source = re.sub(r"\{\{.*?\}\}|\{%.*?%\}", " ", source)
    source = re.sub(r'"[^"]*"', " ", source)
    source = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    block = re.search(r"/begin IF_DATA.*?/end IF_DATA", source, flags=re.DOTALL)
    assert block is not None
    if xcp:
        return set(A2L_WORD.findall(block.group(0)))
    return set(A2L_WORD.findall(source.replace(block.group(0), " ")))


def a2l_template_blocks(depth: int) -> list[str]:
    """The blocks the template opens at the top and down to ``depth`` levels below it, in order.

    ``PROJECT`` is at depth 0, ``HEADER`` and ``MODULE`` at 1, and what the module holds at 2."""
    from ddd.backends import a2l as a2l_package

    source = (Path(a2l_package.__file__).parent / "templates" / "project.a2l.jinja").read_text(
        encoding="utf-8"
    )
    source = re.sub(r"\{\{.*?\}\}|\{%.*?%\}", " ", source)
    source = re.sub(r'"[^"]*"', " ", source)
    source = re.sub(r"/\*.*?\*/", " ", source, flags=re.DOTALL)
    blocks: list[str] = []
    level = 0
    for kind, name in re.findall(r"/(begin|end) ([A-Z][A-Z0-9_]*)", source):
        if kind == "end":
            level -= 1
        else:
            if level <= depth and name not in blocks:
                blocks.append(name)
            level += 1
    return blocks


def a2l_writer_words() -> set[str]:
    """The words in the string literals of the writer's own code (its docstrings left out): the
    datatypes, the byte orders, the object and conversion types and the layouts' words."""
    from ddd.backends import a2l as a2l_package

    words: set[str] = set()
    for name in ("model", "types", "options", "backend"):
        path = Path(a2l_package.__file__).parent / f"{name}.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstrings = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docstrings
            ):
                words.update(A2L_WORD.findall(node.value))
    return words


def a2l_layout_words() -> set[str]:
    """The words of every record layout the writer can make, one of each datatype and kind."""
    from ddd.backends.a2l.model import _RecordLayoutBuilder
    from ddd.models import Datatype, ObjectKind

    builder = _RecordLayoutBuilder()
    for datatype in Datatype:
        if datatype is Datatype.BOOLEAN:
            continue
        builder.values(datatype)
        builder.axis(datatype)
        for kind in (ObjectKind.CURVE, ObjectKind.MAP, ObjectKind.AXIS):
            builder.counted(kind, datatype)
    return {
        word
        for layout in builder.layouts()
        for entry in layout.entries
        for word in A2L_WORD.findall(entry)
    }


def project(name: str = "TestProject", *includes: str, **extra: Any) -> dict[str, Any]:
    return {"project": {"name": name, "includes": list(includes), **extra}}


def component(name: str, *declarations: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"component": {"name": name, "interface": list(declarations), **extra}}


def declare(
    scope: str, name: str, datatype: str = "uint8", condition: str | None = None, **definition: Any
) -> dict[str, Any]:
    # kind and volatile are required on a definition; a test that does not care is declaring a
    # non-volatile measurement, so both are filled in here and overridden by whatever the
    # caller passes in **definition. A test *about* a missing key writes its json by hand.
    storage: dict[str, Any] = (
        {}
        if "typename" in definition
        else {"datatype": datatype, "conversion": {"kind": "identity"}}
    )
    entry: dict[str, Any] = {
        "scope": scope,
        "definition": {
            "name": name,
            **storage,
            "kind": "measurement",
            "volatile": False,
            **definition,
        },
    }
    if condition is not None:
        entry["condition"] = condition
    return entry


LONG_WHOLE: Final = "1" * 5000
"""A whole number of more digits than python converts to an integer by default, 4,300."""

TOO_MANY_DIGITS: Final = (
    f"a whole number of more than {sys.get_int_max_str_digits()} digits, which DDD does not "
    "read; no datatype holds more than 64 bits"
)
"""What every reader of a description says of :data:`LONG_WHOLE`: the loader at the number, and
every other reader of ``parse_json_text`` in its refusal - never python's advice to raise its
bound."""

MARK: Final = "\N{BYTE ORDER MARK}"
"""A byte order mark, as a text holds it once decoded."""

MARK_SAID: Final = (
    "the json begins with a byte order mark, and DDD reads past only the one a file may start "
    "with: delete this one"
)
"""What every reader of a description says of a text that begins with :data:`MARK`: a file of two,
one read past, and a value typed with one - never python's advice on the codec to decode with."""

LONE: Final = chr(0xD800)
"""One half of a surrogate pair standing alone, as python's reader keeps it where json escapes it
with no other half after it: no utf-8 text holds it."""

LONE_SAID: Final = (
    f"'{json.dumps(LONE)[1:-1]}' is a lone surrogate, which no utf-8 text holds; DDD has no "
    "representation for it"
)
"""What every reader of a description says of a string holding :data:`LONE`, the surrogate named
by its escape: the loader at the string, and every other reader of ``parse_json_text`` in its
refusal."""

BLOCK_TOO_DEEP: Final = (
    "an extensions block nests at most 64 levels of arrays and objects, its own among them; this "
    "one nests deeper"
)
"""What the loader says of an ``extensions`` block nested deeper than DDD reads a value, at the
block."""


MODE_T: Final = {
    "kind": "enum",
    "name": "Mode_t",
    "enumerators": [{"name": "MODE_OFF", "value": 0}, {"name": "MODE_ON", "value": 1}],
}
"""An enumeration, which storage that is not an integer cannot hold exactly: a float32 that is
given it stops loading."""

TEXT: Final = {"kind": "string"}
"""Bytes read as text: stated on a byte datatype and one dimension, and with no unit and no limits -
anything else a declaration is given beside it stops loading."""


FLOAT_BESIDE_ENUM: Final = {
    "w.ddd.json": component("W", declare("output", "V", "float32")),
    "r.ddd.json": component("R", declare("input", "V", "uint8", conversion=MODE_T)),
}
"""A writer storing a float and a reader whose enumeration needs an integer to hold it: of the
fixes the two of them are offered, one writes the float under the enumeration, another the
enumeration into the float writer, and the rest leave both files loading."""

UNIT_BESIDE_TEXT: Final = {
    "w.ddd.json": component("W", declare("output", "V", "uint8", unit="rpm", dimensions=[8])),
    "r.ddd.json": component("R", declare("input", "V", "uint8", conversion=TEXT, dimensions=[8])),
}
"""A writer stating a unit and a reader that reads text, which has none to state: the unit written
into the reader, and the text into the writer, stop a file loading."""

DOUBLE_BESIDE_SCALED: Final = {
    "w.ddd.json": component("W", declare("output", "V", "float64")),
    "r.ddd.json": component(
        "R", declare("input", "V", "uint16", conversion={"kind": "linear", "factor": 2})
    ),
}
"""A writer storing a double and a reader that doubles a 16 bit integer: each loads, and the
double under the reader's factor - or the factor over the double - has limits past the largest
float there is. The models take either file; the analysis refuses it (``schema``, which no
severity turns down), and only a rule it applies to the definition alone tells the fix that
writes it from one that loads."""


# One family for the other half of a description - the types a declaration names - spelled here
# once: a module spelling these builders its own way would differ only in the names it defaults to,
# a change to what a member or a type entry needs would then be made in every such module, and a
# reader moving between two files would learn both. Every name defaults, so a test that does not
# care about it says nothing; a test that asserts on a name passes it.


def value_member(name: str = "value", datatype: str = "uint16", **extra: Any) -> dict[str, Any]:
    """A member holding one value, with the storage keys a ``typename`` would supply itself."""
    storage: dict[str, Any] = (
        {} if "typename" in extra else {"datatype": datatype, "conversion": {"kind": "identity"}}
    )
    return {"name": name, "member": "value", **storage, **extra}


def bits_member(
    name: str = "flag", datatype: str = "uint16", bits: int = 1, **extra: Any
) -> dict[str, Any]:
    """A bitfield member: the same, plus the width in bits."""
    storage: dict[str, Any] = (
        {} if "typename" in extra else {"datatype": datatype, "conversion": {"kind": "identity"}}
    )
    return {"name": name, "member": "bits", **storage, "bits": bits, **extra}


def struct_type(name: str = "Sample_t", *members: dict[str, Any], **extra: Any) -> dict[str, Any]:
    """One ``struct`` entry of a types file; with no members it holds a single value."""
    return {
        "type": "struct",
        "name": name,
        "members": list(members) or [value_member()],
        **extra,
    }


def scalar_type(name: str = "Sample_t", datatype: str = "uint16", **extra: Any) -> dict[str, Any]:
    """One ``scalar`` entry: a name for what a number means."""
    meaning: dict[str, Any] = {} if "conversion" in extra else {"conversion": {"kind": "identity"}}
    return {"type": "scalar", "name": name, "datatype": datatype, **meaning, **extra}


def types(*entries: dict[str, Any]) -> dict[str, Any]:
    """A types file holding these entries."""
    return {"types": list(entries)}


TEXT_TYPE: Final = scalar_type("Text_t", "uint8", conversion=TEXT)
"""A type that says its bytes are text. What a declaration naming it has to state - exactly one
dimension, and no display format - is the analysis's to say, with the type beside the declaration:
no definition holds it."""

STRING_TYPE_BESIDE_SCALAR: Final = {
    "t.ddd.json": types(TEXT_TYPE),
    "w.ddd.json": component("W", declare("output", "V", "uint8")),
    "r.ddd.json": component("R", declare("input", "V", typename="Text_t", dimensions=[8])),
}
"""A writer storing one byte and a reader naming a string type, with the one dimension it states.
Each loads. Taking that dimension out of the reader, which the writer does not state, leaves a
string of none: the models take it, for the type is nobody's but the project's, and the analysis
files ``schema`` once the file is written."""

STRING_TYPE_BESIDE_GRID: Final = {
    "t.ddd.json": types(TEXT_TYPE),
    "w.ddd.json": component("W", declare("output", "V", "uint8", dimensions=[2, 4])),
    "r.ddd.json": component("R", declare("input", "V", typename="Text_t", dimensions=[8])),
}
"""The same reader beside a writer that states two dimensions: giving the reader the writer's
dimensions leaves a string of two, which an array of strings is not allowed to be."""

LOCAL_BESIDE_OUTPUT: Final = {
    "w.ddd.json": component(
        "W",
        declare("local", "Loc", id="aaaaaaaaaaaa"),
        declare("output", "Out", id="bbbbbbbbbbbb"),
    ),
    "x.ddd.json": component("X", declare("input", "Out")),
    "r.ddd.json": component("R", declare("local", "Mine", id="cccccccccccc")),
}
"""A writer that keeps ``Loc`` to itself and writes ``Out``, which a second component reads, and a
reader that keeps one object of its own: the project reports nothing, and ``Out`` is all ``R`` may
read of it. ``Loc`` declared in ``R``, in any scope, is a ``local-conflict``."""

TABLED: Final = {
    "p.ddd.json": project("P", "types.ddd.json", "c.ddd.json", "a.ddd.json", "b.ddd.json"),
    "types.ddd.json": types(
        scalar_type("Speed_t", unit="rpm"),
        struct_type("Sample_t"),
        {"type": "external", "name": "Driver_t", "header": "driver.h"},
    ),
    "c.ddd.json": {"constants": [{"name": "N", "value": 3}]},
    "a.ddd.json": component(
        "A",
        declare("output", "Block", kind="value_block", typename="Speed_t", dimensions=[4]),
        declare("output", "Meas", typename="Speed_t"),
        declare("output", "Ax", kind="axis", datatype="uint8", size=3, init=[1, 2, 3]),
        declare("output", "OverStruct", kind="curve", typename="Sample_t", axis="Ax"),
        declare("output", "Sampled", typename="Sample_t"),
        declare("output", "Cube", kind="value_block", dimensions=[2, 2, "N"]),
        declare("output", "Own", unit="1/min", description="the engine's own speed"),
        declare("local", "Driven", typename="Driver_t"),
        declare("output", "Label", init="OFF"),
    ),
    "b.ddd.json": component(
        "B",
        declare("input", "Own", typename="Speed_t"),
        declare("input", "Block", kind="value_block", typename="Speed_t", dimensions=[4]),
    ),
}
"""Two components whose tables hold these cases: a value block naming a scalar type with
dimensions, whose grid opens; a measurement naming that type, which means the type's unit; and a
curve naming a structure, whose grid is refused. Beside them an axis; a measurement of a
structure; a block of three dimensions, one a constant's name; a measurement of its own unit and
description; a local naming an external type; and a measurement whose init is text, which the
values page draws as text. ``B`` reads ``Own`` naming the scalar type, whose unit is not the
producer's, and ``Block`` as it is written."""

NAMED_BY_NO_TEXT: Final = {
    "component": {
        "name": "B",
        "interface": [
            {"scope": "input", "definition": {"name": ["Own"], "kind": ["measurement"]}},
            {"scope": "input", "definition": {"name": {"Own": 1}, "kind": "measurement"}},
        ],
    }
}
"""A component whose two declarations are named by no text - a list, its kind a list too, and an
object - which the tests save over :data:`TABLED`'s ``b.ddd.json`` once the project is analysed,
so that its dictionary still resolves."""


def write_tree(base: Path, files: Mapping[str, Any]) -> Path:
    """Write a mapping of relative path -> json document (or raw string).

    ``newline=""`` so a fixture ends its lines the way this file spells them, rather than the
    way the platform would. Without it ``write_text`` translates every line ending to
    ``os.linesep``, so on Windows every fixture arrives as crlf - which silently weakens a
    test that means to write an lf file and check something preserves it, because the file was
    never lf to begin with.
    """
    for relative, content in files.items():
        path = base / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        written = content if isinstance(content, str) else json.dumps(content, indent=2)
        path.write_text(written, encoding="utf-8", newline="")
    return base


def without_ids(text: str) -> str:
    """A description with every id it states, twelve characters, spelled as one placeholder.

    What two writers made of one file differs in nothing but the ids they minted, when each put
    its id in the same place: the text of the one is the text of the other once those are
    taken out.
    """
    return re.sub(rf'"id": "[{OBJECT_ID_ALPHABET}]{{{OBJECT_ID_LENGTH}}}"', '"id": "<id>"', text)


def built_of(tmp_path: Path, **files: Any) -> tuple[Index, Path]:
    """The index of a project including every file given, and the root they were written under."""
    from ddd.lsp.navigation import index

    write_tree(tmp_path, {"p.ddd.json": project("P", *files), **files})
    workspace = load_workspace(tmp_path / "p.ddd.json", DiagnosticBag())
    assert workspace is not None
    return index(workspace), tmp_path


def directory_link(link: Path, target: Path) -> None:
    """A second spelling of a directory, made the way the platform allows unprivileged.

    What a test about two spellings of one path needs is a path whose ``resolve()`` is a
    different path, and every platform has one; only the word for it differs. ``symlink_to``
    needs ``SeCreateSymbolicLinkPrivilege`` on Windows, which an ordinary account does not
    hold, so a junction is made there - any account may make one, and ``mklink /J`` is a
    ``cmd`` builtin nothing else needs.

    Here rather than in one suite because the alternative is a test that skips: the case a
    junction was written for was exercised on the windows cells of the matrix and reported
    skipped on the ubuntu ones, which is success without having run.
    """
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


@contextlib.contextmanager
def directory_drive(target: Path) -> Iterator[Path]:
    """The root of a drive that stands for a directory, as ``subst`` makes one on Windows, where a
    tree is given a drive of its own to keep its paths short.

    One more spelling of a directory that ``resolve()`` sees through, and one that cmake does not,
    whatever its release. No other platform has drives, and a link stands for one there.
    """
    if os.name == "nt":
        taken = {root[0] for root in os.listdrives()}
        drive = next(letter for letter in "ZYXWVUTSRQPONMLKJIHG" if letter not in taken) + ":"
        subprocess.run(["subst", drive, str(target)], check=True)
        try:
            yield Path(f"{drive}/")
        finally:
            subprocess.run(["subst", drive, "/D"], check=True)
    else:
        link = target.with_name(f"{target.name}-drive")
        directory_link(link, target)
        try:
            yield link
        finally:
            link.unlink()


def looped(first: Path, second: Path) -> None:
    """Two links naming each other, so that nothing is ever found through either. Made with
    :func:`directory_link`, which is a junction on Windows - where no link can name itself, a
    junction's target having to exist when it is made, and its own name not to.

    A path through them is one python 3.12's ``Path.resolve`` raises ``RuntimeError`` on, on
    POSIX and on Windows alike, where 3.13's walks past it: the loop a local user can make
    anywhere they can write, and hand to ``ddd gui`` or ``ddd check`` as a path."""
    second.mkdir()
    directory_link(first, second)
    second.rmdir()
    directory_link(second, first)


def created_while_resolved(
    monkeypatch: pytest.MonkeyPatch, directory: Path, *, at: int
) -> list[Path]:
    """``Path.resolve`` as Windows answers it, with ``directory`` created by a second actor
    during the ``at``-th resolution from now on; the paths resolved, in order, are handed back.

    Windows' realpath looks twice at a path that is not there, and takes the ``\\\\?\\`` prefix off
    its answer only where both looks failed alike: a directory on the way created between them turns
    "no such directory" into "no such file", and the prefix stays. So, on every system here, a path
    that is not there, whose directory is not there at the first look and is at the second, answers
    with that prefix, spelled ``//?/``."""
    real = Path.resolve
    resolved: list[Path] = []

    def looked_at_twice(path: Path, strict: bool = False) -> Path:
        resolved.append(path)
        missing = not path.exists(follow_symlinks=False)
        held = path.parent.exists()
        if len(resolved) == at:
            directory.mkdir(parents=True, exist_ok=True)
        answer = real(path, strict)
        if missing and not held and path.parent.exists():
            return Path("//?/" + answer.as_posix())
        return answer

    monkeypatch.setattr(Path, "resolve", looked_at_twice)
    return resolved


@contextlib.contextmanager
def read_refused(path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """``path`` refused to every read while the block runs, its bytes left as they are: its mode
    taken away on POSIX, which stops a read by anyone but root; on Windows, where a mode does not
    stop a read, ``Path.read_bytes`` refusing it as the system refuses a file another program holds
    open without sharing it for reading."""
    if os.name == "nt":
        target = path.resolve()
        real = Path.read_bytes

        def refusing(self: Path) -> bytes:
            if self.resolve() == target:
                raise PermissionError(13, "Permission denied", str(self))
            return real(self)

        with monkeypatch.context() as patched:
            patched.setattr(Path, "read_bytes", refusing)
            yield
    else:
        mode = stat.S_IMODE(path.stat().st_mode)
        path.chmod(0)
        try:
            yield
        finally:
            path.chmod(mode)


WINDOWS_LONGEST_PATH: Final = 259
"""The most characters Windows lets a path have as it is installed, unless long paths are switched
on: ``MAX_PATH``, 260, counts the null that ends the path."""


def longest_name(directory: Path) -> int:
    """The length of the longest name this host lets a file be created under in ``directory``, up
    to 255, asked of it: a file named ``n`` that many times is created where none is, by
    ``os.open`` as an edit creates its stage, and taken away again; a file already there under
    that name is one the host took. 255 wherever a name is held to the most ext4 takes, 255
    bytes, or NTFS, 255 UTF-16 units; less, the deeper the directory, on a Windows that holds a
    whole path to :data:`WINDOWS_LONGEST_PATH` characters."""
    shortest, longest = 0, 255
    while shortest < longest:
        length = (shortest + longest + 1) // 2
        path = directory / ("n" * length)
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        except FileExistsError:
            shortest = length
        except OSError:
            longest = length - 1
        else:
            os.close(descriptor)
            path.unlink()
            shortest = length
    return shortest


LONGEST_NAME: Final = 234
"""The longest name, in bytes, that a file can be created under where a name of 255 bytes is
taken: its stage's name is the file's with a dot, eight hexadecimal digits and ``.ddd-staging``
after it, 21 bytes more, and 255 bytes is the most ext4 takes, and never more than the 255 UTF-16
units NTFS takes."""


def longest_name_in(directory: Path) -> int:
    """The longest name, in bytes, that a file can be created under in ``directory`` on this
    host: :data:`LONGEST_NAME`, or the longest name the host takes there (:func:`longest_name`)
    less the 21 bytes of a stage, where that is shorter - as it is under pytest's own directory on
    a Windows that holds a whole path to :data:`WINDOWS_LONGEST_PATH` characters, unless long
    paths are switched on. On Linux the host is held to take 255 there."""
    taken = longest_name(directory)
    if sys.platform == "linux":
        assert taken == 255, (
            f"the file system under {directory.as_posix()} takes names of {taken} bytes at most, "
            "and the stage of a file created under the longest name has one of 255: where the "
            "temporary directory takes less, run these tests with pytest's --basetemp naming a "
            "directory, which pytest empties first, on a file system that takes names of 255 bytes"
        )
    return min(LONGEST_NAME, taken - 21)


class OsOpening:
    """The ``os`` module as one module of the package sees it, with ``open`` answered by
    ``opening``: every other name is the module's own. Put where the code under test asks
    (:func:`os_opening`), so that no other module of the process, nor the test runner itself,
    meets the stand-in."""

    def __init__(self, opening: Callable[..., int]) -> None:
        self.open = opening

    def __getattr__(self, name: str) -> Any:
        return getattr(os, name)


def os_opening(monkeypatch: pytest.MonkeyPatch, module: str, opening: Callable[..., int]) -> None:
    """``os.open`` answered by ``opening`` in the module named ``module`` alone, from now on."""
    monkeypatch.setattr(f"{module}.os", OsOpening(opening))


def long_paths_refused(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """``os.open`` as Windows answers it unless long paths are switched on, from now on, where
    the edit engine opens a stage: a path of more characters than :data:`WINDOWS_LONGEST_PATH` is
    refused as python raises it there, ``FileNotFoundError``, errno 2, and any other is opened.
    The paths refused are handed back, in the order refused."""
    real = os.open
    refused: list[str] = []

    def opened(path: Any, flags: int, mode: int = 0o777, *, dir_fd: int | None = None) -> int:
        spelled = os.fsdecode(path)
        if len(spelled) > WINDOWS_LONGEST_PATH:
            refused.append(spelled)
            raise FileNotFoundError(errno.ENOENT, "No such file or directory", spelled)
        return real(path, flags, mode, dir_fd=dir_fd)

    os_opening(monkeypatch, "ddd.editing", opened)
    return refused


def run_analysis(
    base: Path,
    files: Mapping[str, Any],
    root: str = "project.ddd.json",
    severities: Iterable[str] = (),
    *,
    strict: bool = False,
) -> tuple[DataDictionary | None, DiagnosticBag]:
    write_tree(base, files)
    # `missing-id` is an adoption nudge: it fires on every producing declaration with no `id`,
    # and no fixture in this suite has adopted one, so left at its default it would fire on
    # nearly every test in the suite and couple all of them to this one feature. Silenced here
    # instead; a test exercising the check itself passes its own `missing-id=...` override,
    # which sits after this default in the tuple and so wins - `from_strings` keeps the last
    # entry it sees for a repeated check.
    bag = DiagnosticBag(
        SeverityPolicy.from_strings(("missing-id=ignore", *severities), strict=strict)
    )
    workspace = load_workspace(base / root, bag)
    if workspace is None or bag.has_errors:
        return None, bag
    return analyze(workspace, bag), bag


def checks(bag: DiagnosticBag) -> list[str]:
    return [diagnostic.check for diagnostic in bag]


def messages(bag: DiagnosticBag) -> str:
    return "\n".join(diagnostic.render() for diagnostic in bag)


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    return tmp_path


@pytest.fixture
def importable(tree: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """The directory of the test, where python finds the modules in it for as long as the test
    lasts, as it finds those beside a plugin under ``PYTHONPATH``, or under ``python -m ddd`` run
    from there. A module is imported once per process, so what was imported from it is forgotten
    with it, by a relative path as well: the next test may have another module of the same name."""
    monkeypatch.syspath_prepend(str(tree))
    yield tree
    for name, module in list(sys.modules.items()):
        file = getattr(module, "__file__", None)
        if file is not None and (tree / file).is_relative_to(tree):
            del sys.modules[name]


@pytest.fixture
def no_file_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    """A system that numbers no file, and reports 0 for each, as some network disks have it."""
    real = Path.stat

    def numberless(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
        found = real(path, follow_symlinks=follow_symlinks)
        return os.stat_result((found.st_mode, 0, *found[2:]))

    monkeypatch.setattr(Path, "stat", numberless)


@pytest.fixture(autouse=True)
def _no_traceback_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test runs with ``DDD_TRACEBACK`` unset, whatever the shell that started the suite
    has set: under it a run prints the traceback of a plugin's failure, which a test that reads
    stderr asks for itself."""
    monkeypatch.delenv("DDD_TRACEBACK", raising=False)


_UNSOUND: Final[list[str]] = []
"""What the reader of ``tests/a2l_reader.py`` found wrong in the a2l files made in this process
since a test last ended: each fault with the words of the line it names, and the stamp of its file,
the test, and its stage, that was running when the file was made, or none. A file made off the main
thread is stamped with that thread as well, since the test that was running need not be the one
that started it."""


def pytest_configure(config: pytest.Config) -> None:
    """Before any test is collected, have every a2l that this process makes read as it is made,
    which holds for the whole session; and have a run that only collects report no coverage: it
    runs no test, and of the code only what importing the modules it collects runs, which the
    coverage that the ``addopts`` of ``pyproject.toml`` ask of every run would print a table of,
    and the gate on it fail. The coverage plugin starts before any conftest is loaded, and clears
    the data file of the last run as it starts: ``--no-cov`` on the command line keeps that file,
    and no conftest comes early enough to."""
    _read_every_a2l()
    if config.getoption("collectonly"):
        # The coverage plugin asks this again as the session starts, of the options it was
        # built with: those pytest read from the command line before any conftest was loaded.
        # Told so, it prints no table, holds the run to no gate, and writes no data file.
        config.known_args_namespace.no_cov = True


def _read_every_a2l() -> None:
    """Have every a2l that this process makes read as it is made.

    Whether a test renders one itself or runs ``ddd generate`` through ``ddd.cli.main``, the file
    comes out of :meth:`A2lBackend.generate`. What is wrong with it is kept for the end of the test
    rather than raised inside the run: ``main`` answers what a run raises with a message and an
    exit status, which the test may be asking for. A file that another process writes is read
    with ``a2l_reader.read_a2l``, where the docstring of ``tests/a2l_reader.py`` says.
    """
    generate = A2lBackend.generate

    @functools.wraps(generate)
    def reading(
        backend: A2lBackend, dictionary: DataDictionary, output_dir: Path
    ) -> list[GeneratedFile]:
        made = generate(backend, dictionary, output_dir)
        # The test, and its stage, running now: a thread may outlive the test that started it.
        stamp = os.environ.get("PYTEST_CURRENT_TEST", "no test")
        thread = threading.current_thread()
        if thread is not threading.main_thread():
            stamp += f", in the thread {thread.name}"
        for file in made:
            for fault in faults(file.content):
                _UNSOUND.append(
                    f"{file.path.name}, {fault}\n"
                    f"    the line: {line_of(file.content, fault)}\n"
                    f"    made in: {stamp}"
                )
        return made

    A2lBackend.generate = reading


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown() -> Iterator[None]:
    """A test that made an a2l with a fault in it ends in an error that names the reader, the file
    and the fault, quotes the words of the line the fault names, and gives the stamp of the file:
    the test, and its stage, that was running when the file was made. The words are quoted because
    a file that the tests render without writing it has no path a person can open.

    The faults are weighed once the test's fixtures are torn down, so that a file that a fixture
    of any scope makes is weighed with the first test that ends after it, and one that a thread
    renders after its test has ended, with the next. Such a file is stamped with the test that was
    running then, or with none between two tests, and never with the one that started the thread:
    a file made off the main thread is stamped with that thread as well, whose name tells what it
    runs unless it was given another. They are taken out one at a time, so that one added in the
    meantime is weighed with the next test rather than lost. The error stands beside the test's
    own outcome and hides nothing of it.
    """
    try:
        return (yield)
    finally:
        unsound: list[str] = []
        while _UNSOUND:
            unsound.append(_UNSOUND.pop(0))
        assert not unsound, "\n".join(
            ["the reader of tests/a2l_reader.py finds a fault in an a2l:", *unsound]
        )


TEMPLATES = EXAMPLES / "templates"
"""The example c templates, which the tests render with unless one says otherwise.

The tool ships no default templates - a project provides its own - so the suite has to name
a directory the same way a project does. Using the shipped examples means the tests also
keep those examples working.
"""


def build_backends(**options: Any) -> list[Backend]:
    """The backend list a `ddd generate` run with these options would use."""
    template_dir = options.pop("template_dir", TEMPLATES)
    emit_a2l = options.pop("emit_a2l", True)
    byte_order = options.pop("byte_order", ByteOrder.LITTLE)
    addresses = options.pop("addresses", None)
    links = options.pop("links", None)
    masks = options.pop("masks", None)
    left_out = options.pop("left_out", frozenset())
    module_fragment = options.pop("module_fragment", None)
    if options:
        msg = f"unknown backend option(s): {sorted(options)}"
        raise TypeError(msg)
    backends: list[Backend] = [CBackend(template_dir, COptions())]
    if emit_a2l:
        backends.append(
            A2lBackend(
                A2lOptions(
                    byte_order=byte_order,
                    addresses=addresses or {},
                    links=links or {},
                    masks=masks or {},
                    has_address_source=bool(addresses),
                    left_out=left_out,
                    module_fragment=module_fragment,
                )
            )
        )
    return backends


def render_files(
    dictionary: DataDictionary, output_dir: Path, **options: Any
) -> list[GeneratedFile]:
    return render(dictionary, build_backends(**options), output_dir)


CI_C_FLAGS = [
    "-std=c11",
    "-Wall",
    "-Wextra",
    "-Wpedantic",
    "-Werror",
    "-Wconversion",
    "-Wshadow",
    "-Wcast-qual",
    "-Wstrict-prototypes",
]
"""The warning set ``docker/compile.sh`` verifies the generated c with."""


def compiled(directory: Path, source: str) -> subprocess.CompletedProcess[str]:
    """Compile ``source`` as a translation unit beside the generated files, under the CI flags."""
    gcc = shutil.which("gcc")
    assert gcc, "no gcc on the path: the generated c is proved by compiling it"
    unit = directory / "unit.c"
    unit.write_text(source, encoding="utf-8")
    return subprocess.run(
        [gcc, *CI_C_FLAGS, f"-I{directory}", "-c", str(unit), "-o", os.devnull],
        capture_output=True,
        text=True,
        check=False,
    )


def child_environment(**extra: str) -> dict[str, str]:
    """The environment of a process of its own that runs ddd, by ``python -m ddd`` or by a
    call of ``ddd.cli.main``, in whatever directory it runs: this one's, with the sources this
    suite tests first on the path, whatever else is installed, and ``extra`` over it."""
    sources = str(EXAMPLES.parent / "src")
    path = os.pathsep.join(filter(None, [sources, os.environ.get("PYTHONPATH")]))
    return {**os.environ, "PYTHONPATH": path, **extra}


# The language-server side of a fixture. Three test modules besides tests/test_lsp.py ask a
# server a question - a constant's hover, an external type's, a project's findings - and each
# imported these from that module, which meant importing its 5 000 lines and its fixtures to
# frame one message. They describe the wire and the build record, neither of which belongs to
# the server tests in particular.


def framed(*messages: dict[str, Any]) -> io.BytesIO:
    """The messages as a client would put them on the wire."""
    from ddd.lsp.protocol import write_message

    stream = io.BytesIO()
    for message in messages:
        write_message(stream, message)
    stream.seek(0)
    return stream


def session(*messages: dict[str, Any]) -> io.BytesIO:
    """A whole conversation: the handshake a client opens with, then these messages.

    The server refuses anything that arrives before ``initialize`` - the protocol reserves a
    code for exactly that - so a test that means to exercise a request says hello first, as
    every client does. Empty ``params`` leaves the workspace folder the server was constructed
    with in place, which is the one these tests set up.
    """
    return framed({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}, *messages)


def sent(stream: io.BytesIO) -> list[dict[str, Any]]:
    """Everything the server wrote, read back off the wire."""
    from ddd.lsp.protocol import read_message

    stream.seek(0)
    received = []
    while (message := read_message(stream)) is not None:
        received.append(message)
    return received


def answered(stream: io.BytesIO) -> list[dict[str, Any]]:
    """What the server said in answer to everything after the handshake."""
    return sent(stream)[1:]


def build_record(base: Path, project_file: Path, image: str = "firmware.elf", **extra: Any) -> Path:
    """A ``ddd-build.json`` where a build would have left one, one directory per image."""
    path = base / "build" / "ddd" / image / BUILD_INFO_FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"format": 1, "project": project_file.as_posix(), "image": image, **extra}
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def collected_project(
    root: Path,
    *descriptions: Path,
    image: str = "fw",
    name: str = "Fw",
    plugins: Sequence[Path] = (),
    build: str = "b",
    source: Path | None = None,
    cache: bool = True,
) -> Path:
    """The project description ``ddd_generate`` collects out of ``image``'s link closure when no
    ``PROJECT`` is given, and the build record beside it, both where a build tree configured in
    ``root / build`` leaves them: ``<build>/ddd/<image>/``, the default output directory, ``build``
    being ``.`` for an in-source build. Written as the module writes them - the description in the
    layout ``file(GENERATE)`` renders, naming each of ``descriptions`` by its absolute path as
    ``ddd_add_component`` registered it, and each of ``plugins`` as ``PLUGINS`` names one, and the
    record as ``ddd build-info`` writes it: both files byte for byte what CMake 4.4.3 and Ninja
    wrote, configuring two components registered on what ``fw`` links and
    ``ddd_generate(fw NAME Fw)``, which is ``b/ddd/fw/Fw.ddd.json``, the default here.

    Unless ``cache`` is false, the tree's ``CMakeCache.txt`` too, reduced to the two entries
    naming its trees, spelled as CMake spells them: ``CMAKE_CACHEFILE_DIR``, the build tree, and
    ``CMAKE_HOME_DIRECTORY``, the source tree it was configured from - ``source``, ``root`` by
    default. Returns the project description."""
    tree = root / build
    directory = tree / "ddd" / image
    directory.mkdir(parents=True, exist_ok=True)
    if cache:
        configured = root if source is None else source
        (tree / "CMakeCache.txt").write_text(
            "# This is the CMakeCache file.\n"
            f"CMAKE_CACHEFILE_DIR:INTERNAL={tree.as_posix()}\n"
            f"CMAKE_HOME_DIRECTORY:INTERNAL={configured.as_posix()}\n",
            encoding="utf-8",
            newline="",
        )
    described = directory / f"{name}.ddd.json"
    listed = ""
    if descriptions:
        joined = '",\n      "'.join(path.as_posix() for path in descriptions)
        listed = f'\n      "{joined}"\n    '
    named = ""
    if plugins:
        joined = '", "'.join(path.as_posix() for path in plugins)
        named = f'"{joined}"'
    described.write_text(
        "{\n"
        '  "project": {\n'
        f'    "name": "{name}",\n'
        f'    "description": "Collected from the link closure of {image} by ddd_generate()",\n'
        f'    "plugins": [{named}],\n'
        f'    "includes": [{listed}]\n'
        "  }\n"
        "}\n",
        encoding="utf-8",
        newline="",
    )
    record = BuildInfo(project=described.as_posix(), image=image)
    (directory / BUILD_INFO_FILENAME).write_text(
        build_info_text(record), encoding="utf-8", newline=""
    )
    return described


def membership(root: Path, tree: str = "b", build: str = "the build of fw") -> str:
    """What a change writing under the build tree of :func:`collected_project`'s project is
    refused with, ``tree`` being where nothing is written, relative to ``root``: which files
    belong to the project is the build's, and decided by ``ddd_add_component``."""
    under = (root / tree).resolve().as_posix()
    return (
        f"Fw.ddd.json is generated by {build} at every configure, so which files belong to it is "
        f"ddd_add_component's to say, and nothing under {under} is written from here"
    )


def lying_under(root: Path, name: str, tree: str = "b") -> str:
    """The refusal of a change of the file ``name`` alone, lying under the build tree of
    :func:`collected_project`'s project: the file named, and the tree."""
    under = (root / tree).resolve().as_posix()
    return (
        f"{name} lies under {under}, where Fw.ddd.json is generated by the build of fw at every "
        "configure: which files belong to it is ddd_add_component's to say, and nothing there is "
        "written from here"
    )


def offered_beside(root: Path, name: str, beside: str, tree: str = "b") -> str:
    """The refusal of a new file ``name`` in :func:`collected_project`'s project, offering it
    beside ``beside`` - the posix path of a description the build collects from the source tree -
    with the line registering it there, its placeholder for the reader to fill."""
    return (
        f"{membership(root, tree)}; create {name} beside {beside} instead, and add "
        f"ddd_add_component(<target> JSON {name}) to the CMakeLists.txt there, replacing <target> "
        "with your component's target"
    )


def registered_beside(root: Path, added: str, tree: str = "b") -> str:
    """The refusal of an existing description added to :func:`collected_project`'s project, the
    posix path ``added`` its own: the line that registers it in the CMakeLists.txt beside it
    offered instead, named as that call reads it, its placeholder for the reader to fill."""
    name = added.rsplit("/", 1)[-1]
    return (
        f"{membership(root, tree)}; add ddd_add_component(<target> JSON {name}) to the "
        f"CMakeLists.txt beside {added} instead, replacing <target> with your component's target"
    )


# The session of `ddd gui`, for the suites that open a project in one: the api's, the server's
# and the session's own, and the plans' that apply an edit through it.


def first_revision(root: Path, project_file: Path) -> Revision:
    """The newest revision once opening ``project_file`` is done, in a session on ``root`` that
    nobody started: such a session makes every analysis opening asks for before
    :meth:`~ddd.gui.session.Session.open` returns, which answers nothing of its own. One for a flat
    project, so revision 1; two where the first read a file opening does not stamp - a
    sub-project's, as on examples/demo, or a plugin - and its revision asked for the second, so
    revision 2."""
    from ddd.gui.session import Session

    session = Session(root)
    session.open(project_file)
    revision = session.revision
    assert revision is not None
    return revision


@functools.cache
def _gated() -> type[Session]:
    """The class :data:`Gated` names, built on the first ask: it derives from the session of
    ``ddd gui``, which loading this module must not import: the tests of the core load it too."""
    from ddd.gui.session import Session

    class Gated(Session):
        """A session whose analyses are counted, announce that they have begun, and wait at a
        gate the test opens: what lets a test land an edit while an analysis runs without
        sleeping."""

        def __init__(self, root: Path, build_directories: Sequence[Path] = ()) -> None:
            # Polling an hour apart: the poller start() starts never polls while a test runs.
            super().__init__(root, build_directories, poll_interval=3600)
            self.begun = threading.Semaphore(0)
            self.gate = threading.Event()
            self.analyses = 0

        def _analysed(self, project: Path) -> Revision:
            self.analyses += 1
            self.begun.release()
            assert self.gate.wait(timeout=10), "the test never opened the gate"
            return super()._analysed(project)

    return Gated


@functools.cache
def _second_fails_in_the_call() -> type[Session]:
    """The class :data:`SecondFailsInTheCall` names, built on the first ask, for the reason
    :func:`_gated` is."""
    from ddd.gui.session import Session

    class SecondFailsInTheCall(Session):
        """A session whose second analysis raises ``words``, as a plugin's hook does that raises
        in the middle of one: the first, which opening the project asks for, succeeds. Nothing
        starts it, so the analysis is made in the call that asks for it. ``words`` empty, what is
        raised says nothing."""

        words = "boom"
        analyses = 0

        def _analysed(self, project: Path) -> Revision:
            self.analyses += 1
            if self.analyses == 2:
                raise RuntimeError(self.words) if self.words else RuntimeError()
            return super()._analysed(project)

    return SecondFailsInTheCall


_BUILT_WHEN_ASKED: Final = {"Gated": _gated, "SecondFailsInTheCall": _second_fails_in_the_call}
"""The sessions of ``ddd gui`` these helpers hand out: each is built by the function named here
when a test first imports it, and not before."""


def __getattr__(name: str) -> Any:
    """``Gated`` and ``SecondFailsInTheCall``, built when a test first imports one (PEP 562): the
    suites of ``ddd gui`` that name them keep their ``from conftest import Gated``."""
    if name in _BUILT_WHEN_ASKED:
        return _BUILT_WHEN_ASKED[name]()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class Unwritable(io.StringIO):
    """A standard error nothing can be written to, as a closed one or a pipe nobody reads any
    more: what a line the tool prints there is lost to."""

    def write(self, text: str) -> int:
        raise OSError("standard error is closed")


SAYING_PLUGIN = """
from ddd.diagnostics import CheckInfo, Severity
from ddd.plugins import CheckContext, Plugin


def check(context: CheckContext) -> None:
    context.bag.add("plug/say", "{words}")


PLUGIN = Plugin(
    name="plug",
    checks=(CheckInfo("plug/say", Severity.WARNING, "says the words its file holds"),),
    check=check,
)
"""
"""A plugin filing ``plug/say`` in the words its file holds, ``{words}`` filled in: what a revision
says of it tells which bytes of it the analysis ran."""


def begun(session: Any) -> None:
    """Wait until one more analysis has begun."""
    assert session.begun.acquire(timeout=10), "no analysis began"


def landed(session: Session) -> Snapshot:
    """What the session says once no analysis is asked for or running, failing the test where ten
    seconds pass first: :meth:`~ddd.gui.session.Session.settled` answers the newest revision on a
    timeout too, so a revision being there says nothing of whether the analysis landed."""
    session.settled(timeout=10)
    snapshot = session.snapshot()
    assert not snapshot.analysing, "the analysis never landed"
    return snapshot


def stopped(session: Session) -> None:
    """Stop the session, failing the test rather than hanging the suite where its threads do not
    end: :meth:`~ddd.gui.session.Session.stop` joins them without a timeout."""
    stopping = threading.Thread(target=session.stop, name="stopping", daemon=True)
    stopping.start()
    stopping.join(timeout=10)
    assert not stopping.is_alive(), "the session did not stop"


SERVER_POLL: Final = 0.01
"""How often, in seconds, a server of ``ddd gui`` that a test serves looks for its stop: what
:meth:`~ddd.gui.server.GuiServer.serve_forever` takes as its ``poll_interval``. Shutting a server
down waits for its next look, so each test that serves one waits up to this long as it ends, and
would wait up to half a second at the method's own default."""
