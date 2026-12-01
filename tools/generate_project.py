"""Generate a project of a chosen size and shape, to measure ``ddd gui`` on.

The benchmark of the browser interface (``tools/bench_gui.py``, ``gui/bench/``) runs on projects of
10,000, 35,000 and 100,000 declarations, and real projects mix many small components with a few
large ones (``docs/superpowers/specs/2026-09-30-gui-large-projects-design.md`` §4). Nothing in
``examples/`` comes near those sizes, so this writes them - the same bytes for the same arguments,
on every machine.

Every declaration is written as a finished project writes one: an id on every output, a unit its
vocabulary lists, a reader for every output, each reader stating what its producer states. A
project generated with the defaults therefore has no finding at all, as a real one can;
``--missing-ids`` and ``--unread`` give it the findings of a project half-way through a migration,
at the density asked for. ``--types`` and ``--constants`` give it a vocabulary beside its
declarations - structures of ``--members`` members each, and constants - still with no finding:
the cost of whatever compares them with each other and with the names of the declarations is
quadratic in them, and a project of declarations alone cannot see it.

Not part of the ``ddd`` package: a tool of the repository's own, as ``dev_version.py`` is, run by
hand, by the benchmark and by the journeys, and checked by ``tests/test_generate_project.py``.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from ddd.models.common import OBJECT_ID_ALPHABET, OBJECT_ID_LENGTH

SHAPES: Final = ("many", "large", "mixed", "chain")
"""Many small components; a few large ones sharing every declaration; half of each; or a chain of
components of one output and one input each, every one reading the next one's output and the last
reading the first's - one cycle as long as the project, which the canvas's layout breaks into one
chain as deep as the project is long: the depth no other shape reaches (``LAYER``), and what lays
a project out in ranks only."""

SMALL: Final = 30
"""The declarations of a component of the "many" shape: thirty, as many as the spec's §2
components had outputs - here split evenly, half outputs and half inputs, not §2's own
30-output, 5-input shape."""

LARGE: Final = 30
"""How many components the "large" shape shares its declarations between; the "mixed" shape has
half as many large ones, beside its small ones."""

LAYER: Final = 30
"""How many components on a reader's output sits, in the "many" shape: the canvas then lays the
project out in layers about this many components across, rather than as one chain as deep as the
project is long - measured while planning, ``@dagrejs/dagre`` 3.1.1 overflowed its stack on a
chain of 1,800 components, where one of 1,200 laid out."""

FEWEST: Final = 120
"""The smallest project generated: fewer declarations leave the "many" shape a component or two,
between which no reader can sit ``LAYER`` components away."""

UNITS: Final = ("rpm", "Nm", "kPa", "degC", "V", "A", "ms", "Hz")
"""The vocabulary every generated project lists, and the units its outputs state in turn."""

MEMBERS: Final = 10
"""How many members each generated structure has, unless ``--members`` says otherwise."""

MULTIPLIER: Final = 2_654_435_761
"""Scatters the ids: odd, so multiplying by it is a bijection on the 2**60 ids of
``OBJECT_ID_LENGTH`` characters of the 32-letter ``OBJECT_ID_ALPHABET``, and neighbouring
declarations do not read alike."""


@dataclass(frozen=True, slots=True)
class Generated:
    """What :func:`generate` wrote."""

    project: Path
    components: int
    declarations: int
    unnamed: int
    """Outputs written without an id: a ``missing-id`` each."""

    unread: int
    """Outputs nobody reads: an ``unused-output`` each."""

    types: int = 0
    """Structures written to ``types.ddd.json``, none unless asked for."""

    constants: int = 0
    """Constants written to ``constants.ddd.json``, none unless asked for."""


def generate(
    directory: Path,
    declarations: int,
    shape: str,
    *,
    missing_ids: float = 0.0,
    unread: float = 0.0,
    types: int = 0,
    members: int = MEMBERS,
    constants: int = 0,
) -> Generated:
    """Write a project of ``declarations`` declarations, rounded down to even components, into
    ``directory``, which must not exist yet - and ``types`` structures of ``members`` members
    each and ``constants`` constants beside them, whose names no declaration, member or
    constant shares, so that they add no finding."""
    if min(types, constants) < 0 or members < 1:
        raise ValueError(
            "a generated project has no fewer than 0 types and constants, "
            f"and at least 1 member to a type, not {types}, {constants} and {members}"
        )
    if shape not in SHAPES:
        raise ValueError(f"a shape is one of many, large, mixed or chain, not {shape!r}")
    if declarations < FEWEST:
        raise ValueError(
            f"a generated project has at least {FEWEST} declarations, not {declarations}"
        )
    if directory.exists():
        raise FileExistsError(f"{directory} exists already; generate into a new directory")
    halves = [size // 2 for size in _sizes(declarations, shape)]
    owners = [component for component, half in enumerate(halves) for _ in range(half)]
    starts = [sum(halves[:component]) for component in range(len(halves))]
    total = len(owners)
    widest = max(halves)
    # How many outputs on the one an input reads: a layer away, or in a chain the very next.
    shift = 1 if shape == "chain" else min(max(widest, LAYER * (SMALL // 2)), total - widest)
    interfaces: list[list[dict[str, Any]]] = [[] for _ in halves]
    names: list[str] = []
    unnamed = 0
    for number, owner in enumerate(owners):
        name = f"C{owner:05d}_O{number - starts[owner]:04d}"
        names.append(name)
        entry = _output(name, number, named=not _chosen(number, missing_ids))
        if "id" not in entry["definition"]:
            unnamed += 1
        interfaces[owner].append(entry)
    read = [False] * total
    converted = 0
    for slot, owner in enumerate(owners):
        if _chosen(slot, unread):
            number = total + slot
            name = f"C{owner:05d}_X{slot - starts[owner]:04d}"
            entry = _output(name, number, named=not _chosen(number, missing_ids))
            if "id" not in entry["definition"]:
                unnamed += 1
            interfaces[owner].append(entry)
            converted += 1
            continue
        source = (slot + shift) % total
        read[source] = True
        interfaces[owner].append(
            {"scope": "input", "definition": _definition(names[source], source)}
        )
    _write(directory, interfaces, types=types, members=members, constants=constants)
    return Generated(
        project=directory / "project.ddd.json",
        components=len(halves),
        declarations=2 * total,
        unnamed=unnamed,
        unread=read.count(False) + converted,
        types=types,
        constants=constants,
    )


def _sizes(declarations: int, shape: str) -> list[int]:
    """Each component's declarations, in component order."""
    if shape == "many":
        return _even(declarations, declarations // SMALL)
    if shape == "large":
        return _even(declarations, LARGE)
    if shape == "chain":
        return _even(declarations, declarations // 2)
    half = declarations // 2
    return _even(half, LARGE // 2) + _even(declarations - half, (declarations - half) // SMALL)


def _even(total: int, parts: int) -> list[int]:
    """``total`` over ``parts`` components as evenly as even sizes allow - an even size being as
    many outputs as inputs - the first components taking two more where some are left over."""
    base = total // parts // 2 * 2
    sizes = [base] * parts
    for index in range((total - base * parts) // 2):
        sizes[index] += 2
    return sizes


def _chosen(number: int, density: float) -> bool:
    """Whether the ``number``-th item is among a ``density`` of them, spread evenly: of ``count``
    items, exactly ``floor(count * density)`` are chosen, never bunched at the start."""
    return math.floor((number + 1) * density) > math.floor(number * density)


def _definition(name: str, number: int) -> dict[str, Any]:
    """What a producer states of its output, and what its reader states back."""
    return {
        "name": name,
        "kind": "measurement",
        "description": f"generated measurement {number}",
        "datatype": "uint16",
        "unit": UNITS[number % len(UNITS)],
        "conversion": {"kind": "identity"},
        "volatile": False,
    }


def _output(name: str, number: int, *, named: bool) -> dict[str, Any]:
    definition = _definition(name, number)
    if named:
        definition = {"name": name, "id": _id(number), **definition}
    return {"scope": "output", "definition": definition}


def _id(number: int) -> str:
    """The ``number``-th id: distinct for distinct numbers, spelled in ``OBJECT_ID_ALPHABET``."""
    size = len(OBJECT_ID_ALPHABET)
    value = (number * MULTIPLIER) % size**OBJECT_ID_LENGTH
    digits = []
    for _ in range(OBJECT_ID_LENGTH):
        value, digit = divmod(value, size)
        digits.append(OBJECT_ID_ALPHABET[digit])
    return "".join(digits)


def _write(
    directory: Path,
    interfaces: Sequence[Sequence[dict[str, Any]]],
    *,
    types: int,
    members: int,
    constants: int,
) -> None:
    components = directory / "components"
    components.mkdir(parents=True)
    includes = ["units.ddd.json", "components/*.ddd.json"]
    if types:
        includes.append("types.ddd.json")
        _dump(directory / "types.ddd.json", {"types": _structures(types, members)})
    if constants:
        includes.append("constants.ddd.json")
        _dump(directory / "constants.ddd.json", {"constants": _constants(constants)})
    _dump(
        directory / "project.ddd.json",
        {"project": {"name": "Generated", "includes": includes}},
    )
    _dump(
        directory / "units.ddd.json",
        {"units": [{"unit": unit, "description": f"generated unit {unit}"} for unit in UNITS]},
    )
    for index, interface in enumerate(interfaces):
        _dump(
            components / f"c{index:05d}.ddd.json",
            {"component": {"name": f"C{index:05d}", "interface": list(interface)}},
        )


def _structures(count: int, members: int) -> list[dict[str, Any]]:
    """``count`` structures of ``members`` members each, ``S00000`` with ``m00000_0000``, so that
    no two structures share a member name either - a name ``K00000`` of a constant never
    matches one."""
    return [
        {
            "type": "struct",
            "name": f"S{index:05d}",
            "description": f"generated structure {index}",
            "members": [
                {
                    "name": f"m{index:05d}_{position:04d}",
                    "member": "value",
                    "description": f"generated member {position}",
                    "datatype": "uint8",
                    "unit": UNITS[position % len(UNITS)],
                    "conversion": {"kind": "identity"},
                }
                for position in range(members)
            ],
        }
        for index in range(count)
    ]


def _constants(count: int) -> list[dict[str, Any]]:
    return [
        {"name": f"K{index:05d}", "value": index, "description": f"generated constant {index}"}
        for index in range(count)
    ]


def _dump(path: Path, data: object) -> None:
    # newline="\n": write_text's own default translates every "\n" to os.linesep on write,
    # which is "\r\n" on Windows - the one platform difference the same arguments would
    # otherwise leave in "the same bytes ... on every machine" above.
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def _density(text: str) -> float:
    value = float(text)
    if not 0.0 <= value <= 1.0:
        raise argparse.ArgumentTypeError(f"a density is a fraction from 0 to 1, not {text}")
    return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="generate_project.py",
        description="Write a project of N declarations to measure ddd gui on.",
    )
    parser.add_argument("directory", type=Path, help="where to write it; must not exist yet")
    parser.add_argument("--declarations", type=int, required=True, metavar="N")
    parser.add_argument("--shape", choices=SHAPES, default="many")
    parser.add_argument("--missing-ids", type=_density, default=0.0, metavar="FRACTION")
    parser.add_argument("--unread", type=_density, default=0.0, metavar="FRACTION")
    parser.add_argument("--types", type=int, default=0, metavar="N", help="structures to write")
    parser.add_argument(
        "--members", type=int, default=MEMBERS, metavar="N", help="members of each structure"
    )
    parser.add_argument("--constants", type=int, default=0, metavar="N", help="constants to write")
    arguments = parser.parse_args(argv)
    try:
        made = generate(
            arguments.directory,
            arguments.declarations,
            arguments.shape,
            missing_ids=arguments.missing_ids,
            unread=arguments.unread,
            types=arguments.types,
            members=arguments.members,
            constants=arguments.constants,
        )
    except (ValueError, FileExistsError) as error:
        parser.error(str(error))
    print(
        f"{made.project}: {made.components} components, {made.declarations} declarations, "
        f"{made.unnamed} outputs without an id, {made.unread} outputs nobody reads"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
