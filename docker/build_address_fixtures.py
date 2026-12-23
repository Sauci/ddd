#!/usr/bin/env python3
"""Build the address fixtures of ``ddd generate a2l --image``, and the manifest that is their
oracle.

Two steps, each a mode of this script, both run from the repository root:

1. ``python docker/build_address_fixtures.py --generate``, on the host, where DDD is importable,
   writes what ``ddd generate c`` writes for the project in ``tests/fixtures/addresses/project/``
   into ``tests/fixtures/addresses/generated/``; the symbols its a2l carries an ``ECU_ADDRESS``
   for, every bitfield of the project and the ones its a2l carries, into ``symbols.json``; the
   oracle's source, ``oracle.c``; and the C of the :data:`VARIANTS`.
2. ``docker compose run --rm address-fixtures`` compiles and links that C for five rows of the
   toolbox's matrix (``build_elf_fixtures.py``), into ``tests/fixtures/addresses/<row>.elf``
   and, for each variant, ``tests/fixtures/addresses/<variant>/<row>.elf``, and writes
   ``manifest.json``.

A variant is a build the description does not hold to, which ``ddd generate a2l --image`` has to
say so of: ``unqualified`` is what a project's own templates write when they leave out the
qualifiers the description's kinds carry (``const`` on calibration data, ``volatile`` where the
description states it), and ``widened`` is a ``Speed`` the description declares ``uint16``
defined as ``uint32_t``. Each is the project's C as ``ddd generate c`` writes it with the one
change, so that what differs from the description is exactly that.

The images are committed, so that the suite needs neither Docker nor a compiler; and the C they
are built from is committed beside them, so that a test can hold it to what DDD generates today.

The manifest is what each toolchain itself says, never what ddd's reader says, which is what the
tests check against it. A variable's address is what ``nm`` says. A member's offset from its
variable is the compiler's own ``offsetof``, applied to a structure wrapping the variable's type,
so that one spelling serves a structure member, an array element and both at once: ``oracle.c``
compiles one constant per symbol into a section of its own, and ``readelf`` reads them back out
of the image in the row's byte order. A bitfield has no offset, so the oracle asks the compiler
another way: one constant per bitfield, its variable with that one field set to all ones, in a
section of its own, which ``readelf`` reads back the same way. The bits that are set are the
field's, wherever the row's compiler put them. Constants rather than addresses stored in the image,
because a static PIE (the ``x86_64`` row) keeps an absolute address as a dynamic relocation whose
bytes in the file are zero.

The Docker mode needs nothing but the standard library and ``build_elf_fixtures.py``. The suite
imports this module too, and must be able to without running anything.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

import build_elf_fixtures
from build_elf_fixtures import COMMON, DOCKERFILE, Row, digest, macros, run

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "tests" / "fixtures" / "addresses"
PROJECT = OUTPUT / "project" / "project.ddd.json"
GENERATED = OUTPUT / "generated"
SYMBOLS = OUTPUT / "symbols.json"
ORACLE = OUTPUT / "oracle.c"
VARIANTS = ("unqualified", "widened", "lostqualifier", "constinputs")
CONSUMER = OUTPUT / "consumer.c"
CONSUMED = ("lostqualifier", "constinputs")
"""The variants whose image also links ``consumer.c``, a unit reading the variables through the
component header: the one that differs in that header alone."""
MANIFEST = OUTPUT / "manifest.json"
TEMPLATES = ROOT / "examples" / "templates"
TOOLBOX = Path(build_elf_fixtures.__file__).resolve()
SECTION = ".address_oracle"
MASK_SECTION = ".mask_oracle"
ENTRY = "address_oracle_entry"
_TOOLBOX_ROWS = {row.name: row for row in build_elf_fixtures.ROWS}
ROWS = tuple(_TOOLBOX_ROWS[name] for name in ("armv7m", "powerpc", "i686", "x86_64", "aarch64_be"))
"""Little and big endian, 32 and 64 bit, gcc and clang; and ``i686``, whose ``uint64_t`` aligns to
4, the one row of the matrix that lays the project out otherwise, so that an offset predicted by
one target's rules is wrong on some row."""

_STEP = re.compile(r"[.\[]")
_DUMP_OF = re.compile(r"^Hex dump of section '(?P<name>[^']+)':")
_DUMP = re.compile(r"^\s+0x[0-9a-f]+ (?P<bytes>[0-9a-f ]{35})")
_ORACLE_HEAD = f"""\
/* oracle.c - written by docker/build_address_fixtures.py out of symbols.json; do not edit.
 *
 * The offset of every symbol the a2l of tests/fixtures/addresses/project/ carries an
 * ECU_ADDRESS for, from the variable it belongs to, as this unit's compiler lays the variable
 * out: one constant per symbol, in the order symbols.json lists them. The build reads them back
 * out of each image and adds the variable's address, which nm gives.
 *
 * Then one constant per bitfield of the project, in the order symbols.json lists them, each in
 * a section of its own: the variable it belongs to, with that one field set to all ones. The
 * build reads each section back out of each image, and the bits set in it are the field's.
 */
#include <stddef.h>
#include <stdint.h>

#include "ddd_globals.h"

__attribute__((used, section("{SECTION}"))) const uint32_t address_oracle[] = {{
"""
_MASK_HEAD = """\
};

/* One constant per bitfield: its variable with that field set to all ones, in a section of its
 * own, numbered as symbols.json lists the bitfields. */
"""
_ORACLE_TAIL = f"""\
/* The image's entry point: the images are read, never run. */
void {ENTRY}(void) {{}}
"""


def hashed() -> dict[str, str]:
    """What the images are built from, by path relative to the repository, and its digest."""
    paths = [
        *sorted(GENERATED.iterdir()),
        *(path for variant in VARIANTS for path in sorted((OUTPUT / variant).glob("*.[ch]"))),
        *(path for variant in VARIANTS for path in sorted((OUTPUT / variant).glob(".ddd-*"))),
        ORACLE,
        CONSUMER,
        SYMBOLS,
        DOCKERFILE,
        TOOLBOX,
        Path(__file__).resolve(),
    ]
    return {path.relative_to(ROOT).as_posix(): digest(path) for path in paths}


def root_of(symbol: str) -> str:
    """The variable a symbol belongs to: its access path up to the first step."""
    return _STEP.split(symbol, maxsplit=1)[0]


def oracle_source(symbols: Sequence[str], bitfields: Mapping[str, Mapping[str, Any]]) -> str:
    """``oracle.c``: the offset of each symbol from its variable, in the order given, and a
    constant for each bitfield: its variable with that field set to all ones, in a section of
    its own, numbered by the bitfield's place in ``bitfields``."""
    entries = []
    for symbol in symbols:
        root = root_of(symbol)
        steps = symbol[len(root) :]
        entries.append(f"    offsetof(struct {{ __typeof__({root}) r; }}, r{steps}),\n")
    masks = []
    for index, (path, field) in enumerate(bitfields.items()):
        root = root_of(path)
        ones = "-1" if field["signed"] else f"0x{(1 << field['bits']) - 1:X}u"
        masks.append(
            f'__attribute__((used, section("{MASK_SECTION}.{index}"))) '
            f"const __typeof__({root}) mask_oracle_{index} = {{{path[len(root) :]} = {ones}}};\n"
        )
    return _ORACLE_HEAD + "".join(entries) + _MASK_HEAD + "".join(masks) + "\n" + _ORACLE_TAIL


def generate_c(directory: Path, project: Path = PROJECT, templates: Path = TEMPLATES) -> None:
    """Write what ``ddd generate c`` writes for a project, by default this one with the
    repository's templates."""
    from ddd.cli import main

    arguments = ["generate", "c", str(project), "-o", str(directory), "-t", str(templates)]
    if main(arguments) != 0:
        msg = f"ddd {' '.join(arguments)} failed"
        raise SystemExit(msg)


def _replaced(path: Path, old: str, new: str, times: int = 1) -> None:
    """``old`` replaced by ``new`` in ``path``, which must hold it ``times`` times."""
    text = path.read_text(encoding="utf-8")
    if text.count(old) != times:
        msg = f"{path.name} does not hold {old!r} {times} times: the variant is for other files"
        raise SystemExit(msg)
    path.write_text(text.replace(old, new), "utf-8", newline="\n")


_EXTERN = "extern {{ %s.c_type }} {{ %s.name }}{{ %s.array_suffix }};"
"""A declaration written as a house style might, from the documented fields and without
``qualifier``."""

_EXTERN_CONST = (
    "{% with v = entry.variable %}"
    'extern {{ "" if v.constant else "const " }}{{ v.qualifier }}{{ v.c_type }} {{ v.name }}'
    "{{ v.array_suffix }}{% endwith %};"
)
"""A declaration that adds ``const`` to what the kind carries, as a house style might write it
by hand: calibration data already carries one, and c refuses a repeated qualifier."""


def generate_variant(name: str, directory: Path) -> None:
    """Write the C of one of :data:`VARIANTS` into ``directory``."""
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        project, templates = PROJECT, TEMPLATES
        if name == "unqualified":
            templates = work / "templates"
            shutil.copytree(TEMPLATES, templates)
            _replaced(
                templates / "ddd_globals.c.jinja2",
                "{{ variable.qualifier }}{{ variable.c_type }}",
                "{{ variable.c_type }}",
            )
            _replaced(
                templates / "ddd_globals.h.jinja2",
                "{{ variable.declaration() }};",
                _EXTERN % ("variable", "variable", "variable"),
            )
            _replaced(
                templates / "{component}.h.jinja2",
                "{{ entry.line }}",
                _EXTERN % ("entry.variable", "entry.variable", "entry.variable"),
                times=3,
            )
        elif name in CONSUMED:
            templates = work / "templates"
            shutil.copytree(TEMPLATES, templates)
            declaration = (
                _EXTERN % (("entry.variable",) * 3) if name == "lostqualifier" else _EXTERN_CONST
            )
            _replaced(templates / "{component}.h.jinja2", "{{ entry.line }}", declaration, times=3)
        elif name == "widened":
            shutil.copytree(PROJECT.parent, work / "project")
            project = work / "project" / PROJECT.name
            _replaced(
                work / "project" / "engine.ddd.json",
                '"datatype": "uint16",\n          "unit": "rpm",',
                '"datatype": "uint32",\n          "unit": "rpm",',
            )
        else:
            raise SystemExit(f"no variant named {name}")
        generate_c(directory, project, templates)


def listed() -> dict[str, Any]:
    """The symbols the project's a2l carries an ``ECU_ADDRESS`` for, every bitfield of the
    project with its width and its sign, the bitfields its a2l carries, and the DDD that says
    so."""
    from ddd import DiagnosticBag
    from ddd.analysis import analyze
    from ddd.backends import carried_bitfields
    from ddd.backends.a2l.model import addressed_symbols
    from ddd.cli import GENERATOR
    from ddd.loading import load_workspace

    bag = DiagnosticBag()
    workspace = load_workspace(PROJECT, bag)
    if workspace is None or bag.has_errors:
        raise SystemExit("\n".join(finding.render() for finding in bag))
    dictionary = analyze(workspace, bag)
    return {
        "generator": GENERATOR,
        "addressed": list(addressed_symbols(dictionary)),
        "bitfields": {
            leaf.path: {"bits": leaf.bits, "signed": leaf.datatype.info.is_signed}
            for leaf in sorted(dictionary.leaves, key=lambda leaf: leaf.path)
            if leaf.bits is not None
        },
        "carried_bitfields": list(carried_bitfields(dictionary)),
    }


def generate() -> None:
    """The host's half: the C, the symbols and the oracle's source, out of the project."""
    generate_c(GENERATED)
    found = listed()
    SYMBOLS.write_text(json.dumps(found, indent=2) + "\n", "utf-8", newline="\n")
    ORACLE.write_text(oracle_source(found["addressed"], found["bitfields"]), "utf-8", newline="\n")
    for variant in VARIANTS:
        shutil.rmtree(OUTPUT / variant, ignore_errors=True)
        generate_variant(variant, OUTPUT / variant)
    print(
        f"wrote {len(found['addressed'])} symbols, {len(found['bitfields'])} bitfields and the "
        f"{len(found['carried_bitfields'])} of them the a2l carries into "
        f"{SYMBOLS.relative_to(ROOT).as_posix()}, and their oracle"
    )


def build(row: Row, work: Path, variant: str = "generated") -> Path:
    """Compile the generated definitions and the oracle for one row and link them; the image
    lands in ``work``. ``variant`` is the directory of the C that is compiled, ``generated``
    or one of :data:`VARIANTS`."""
    objects: list[str] = []
    sources = [f"{variant}/ddd_globals.c", "oracle.c"]
    if variant in CONSUMED:
        sources.append("consumer.c")
    for source in sources:
        target = work / f"{row.name}-{variant}-{Path(source).stem}.o"
        run(
            [
                *row.compiler,
                *row.target,
                *COMMON,
                *row.dwarf,
                f"-ffile-prefix-map={OUTPUT}=.",
                f"-I{variant}",
                "-c",
                source,
                "-o",
                str(target),
            ],
            cwd=OUTPUT,
        )
        objects.append(str(target))
    image = work / f"{row.name}-{variant}.elf"
    run(
        [
            *row.compiler,
            *row.target,
            *row.dwarf,
            "-nostdlib",
            f"-Wl,-e,{ENTRY}",
            *row.link,
            *objects,
            "-o",
            str(image),
        ],
        cwd=OUTPUT,
    )
    return image


def addresses_of(image: Path) -> dict[str, int]:
    """Every global symbol an image defines, and its address, as ``nm`` reads it."""
    found: dict[str, int] = {}
    for line in run(["nm", "-P", "-g", "--defined-only", str(image)], cwd=OUTPUT).splitlines():
        name, _kind, value, *_size = line.split()
        found[name] = int(value, 16)
    return found


def oracle_of(image: Path, byte_order: Literal["little", "big"]) -> list[int]:
    """The oracle's constants, as ``readelf`` dumps their section out of an image."""
    data = bytearray()
    for line in run(["readelf", "-x", SECTION, str(image)], cwd=OUTPUT).splitlines():
        match = _DUMP.match(line)
        if match is not None:
            data += bytes.fromhex(match["bytes"])
    return [int.from_bytes(data[start : start + 4], byte_order) for start in range(0, len(data), 4)]


def masks_of(image: Path, count: int) -> list[bytes]:
    """The mask oracle's constants, as ``readelf`` dumps the section of each out of an image in
    one run: the bytes of each constant, in the order of its section's number."""
    sections = [f"{MASK_SECTION}.{index}" for index in range(count)]
    command = ["readelf", *(word for name in sections for word in ("-x", name)), str(image)]
    found: dict[str, bytearray] = {}
    data = bytearray()
    for line in run(command, cwd=OUTPUT).splitlines():
        header = _DUMP_OF.match(line)
        if header is not None:
            data = found.setdefault(header["name"], bytearray())
        match = _DUMP.match(line)
        if match is not None:
            data += bytes.fromhex(match["bytes"])
    return [bytes(found[name]) for name in sections]


def main() -> None:
    """Build every row, then the manifest."""
    found = json.loads(SYMBOLS.read_text(encoding="utf-8"))
    rows: dict[str, object] = {}
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        for row in ROWS:
            image = build(row, work)
            shutil.copyfile(image, OUTPUT / f"{row.name}.elf")
            for variant in VARIANTS:
                shutil.copyfile(build(row, work, variant), OUTPUT / variant / f"{row.name}.elf")
            defined = macros(row)
            order: Literal["little", "big"] = (
                "big" if defined["__BYTE_ORDER__"] == "__ORDER_BIG_ENDIAN__" else "little"
            )
            offsets = dict(zip(found["addressed"], oracle_of(image, order), strict=True))
            symbols = addresses_of(image)
            ones_of = masks_of(image, len(found["bitfields"]))
            rows[row.name] = {
                "compiler": run([row.compiler[0], "--version"]).splitlines()[0],
                "flags": [*row.compiler[1:], *row.target, *COMMON, *row.dwarf, *row.link],
                "byte_order": order,
                "pointer_size": int(defined["__SIZEOF_POINTER__"]),
                "offsets": offsets,
                "addresses": {
                    symbol: symbols[root_of(symbol)] + offset for symbol, offset in offsets.items()
                },
                "bitfields": {
                    path: {"variable": symbols[root_of(path)], "ones": ones.hex()}
                    for path, ones in zip(found["bitfields"], ones_of, strict=True)
                },
            }
    manifest = {"hashes": hashed(), "rows": rows}
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", "utf-8")
    print(f"wrote {len(ROWS)} rows into {OUTPUT.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the address fixtures.")
    parser.add_argument(
        "--generate",
        action="store_true",
        help="write the C, the symbols and the oracle's source, on the host, with DDD",
    )
    if parser.parse_args().generate:
        # This checkout's DDD, as the suite's own pythonpath has it, rather than whichever one
        # the interpreter happens to have installed.
        sys.path.insert(0, str(ROOT / "src"))
        generate()
    else:
        main()
