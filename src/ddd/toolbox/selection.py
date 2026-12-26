"""Which variables of an image the command line asks for."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Final

from ddd.diagnostics import DiagnosticBag, where
from ddd.elf import DECLARED_ONLY, SPLIT, WITHOUT_G, Image, Variable, without_address
from ddd.image_types import (
    UNCOMPARED,
    Apart,
    Comparison,
    alike,
    counted,
    declared_apart,
    described_apart,
    fullest,
    globals_of,
    listed,
)
from ddd.toolbox.findings import place, report

_GLOB: Final = frozenset("*?[")

_UNDESCRIBED: Final = (
    "defined where the debug information does not describe it, in assembly or in a unit built "
    "without -g"
)


@dataclass(frozen=True, slots=True)
class Wanted:
    """One ``SYMBOL`` argument: a name or a glob, and the unit it is narrowed to, if any."""

    text: str
    unit: str | None
    pattern: str
    glob: bool


def wanted(text: str) -> Wanted:
    """Read one ``[UNIT:]PATTERN`` argument; a malformed one is a usage error.

    The argument is split at its last colon, which neither a C identifier nor a glob holds, so
    a unit spelled with a drive letter keeps it.
    """
    unit, colon, pattern = text.rpartition(":")
    if not pattern:
        msg = f"'{text}' names no variable: give a name or a pattern after the unit"
        raise ValueError(msg)
    if colon and not unit:
        msg = f"'{text}' names no unit before its colon"
        raise ValueError(msg)
    return Wanted(text, unit or None, pattern, not _GLOB.isdisjoint(pattern))


def select(image: Image, arguments: Sequence[Wanted], bag: DiagnosticBag) -> list[Variable]:
    """The variables the arguments name, in their order, each once; a glob's in name order.

    An argument naming nothing, a name several units define and a variable without storage
    are findings rather than usage errors, so that one run reports every one of them, and
    each name is reported once however many arguments reach it. Which descriptions of a name
    are of one variable is :func:`_variables`'s to say. What other units declare of a variable
    chosen, with an ``extern``, is held to its definition by :func:`_report_declarations`.
    """
    # Every unit's description of each name, gathered once: a variable is judged over all of
    # them, and a scan of the image for each name a glob matched cost the square of the names.
    named = _by_name(image.variables)
    declared = _by_name(image.declarations)
    names = sorted(named)
    comparison = Comparison(read_alike=False)
    # An integer is right C for an enum, and AUTOSAR's boolean for C's: neither misreads a byte.
    of_externs = Comparison(read_alike=True)
    described: dict[str, list[_Described]] = {}
    chosen: list[tuple[Variable, str]] = []
    taken: set[_Described] = set()
    judged: set[str] = set()
    disagreed: set[_Described] = set()
    for argument in arguments:
        matched = [
            name
            for name in names
            if _matches(name, argument)
            and any(_in_unit(variable, argument.unit) for variable in named[name])
        ]
        if not matched:
            report(bag, "elf-symbol-missing", _missing(argument, image), where(image.path))
            continue
        for name in matched:
            if name not in described:
                described[name] = _variables(named[name], image, comparison)
            reached = _reached(described[name], argument.unit)
            for one, variable in reached:
                if one.apart is not None and one not in disagreed:
                    disagreed.add(one)
                    _report_disagreement(variable, one.apart, image, bag)
            ((one, variable), *others) = reached
            if not others and variable.address is not None:
                # A variable the units disagree on is reported above and chosen by no argument; it
                # is left out of what is chosen only, so that it still counts toward an ambiguity.
                if one.apart is None and one not in taken:
                    taken.add(one)
                    chosen.append((variable, argument.text))
                    if one is _only_global(described[name]):
                        _report_declarations(one, declared.get(name, ()), of_externs, image, bag)
                continue
            if name in judged:
                continue
            judged.add(name)
            group = [variable for _, variable in reached]
            if others and any(member.address is not None for member in group):
                _report_ambiguous(name, group, image, bag)
                continue
            report(
                bag,
                "elf-no-storage",
                _without_storage(name, group, image),
                place(image, variable.declared_at),
            )
    return _once_each(chosen, image, bag)


@dataclass(frozen=True, slots=True, eq=False)
class _Described:
    """One variable of the image, as its units describe it. Compared by identity: two variables
    of one name are two, however alike their descriptions."""

    by: list[Variable]
    """Every description of it, in the order the units are linked."""

    address: int | None
    """Where the image has it, as its units state; None where it has it nowhere."""

    apart: Apart | None
    """What the units say of it where they do not agree, so that no one of them is right."""


def _by_name(variables: Sequence[Variable]) -> dict[str, list[Variable]]:
    named: dict[str, list[Variable]] = {}
    for variable in variables:
        named.setdefault(variable.name, []).append(variable)
    return named


def _described(by: list[Variable], image: Image, comparison: Comparison) -> _Described:
    address = next((each.address for each in by if each.address is not None), None)
    apart = None if address is None else described_apart(by, image, comparison)
    return _Described(by, address, apart)


def _variables(
    descriptions: Sequence[Variable], image: Image, comparison: Comparison
) -> list[_Described]:
    """The variables that ``descriptions``, all the ones of one name, are of.

    A global is one variable, however many units describe it: ``-fcommon`` makes one of the
    tentative definitions of several. A ``static`` is its unit's own, but a linker may put two at
    one address, as constants of one content. Where they are described alike it does not matter
    which is asked for, and they are taken for one; where they are not, each unit is right about
    its own.
    """
    found = [
        _described(group, image, comparison)
        for group in globals_of([each for each in descriptions if each.external])
    ]
    at: dict[int, list[list[Variable]]] = {}
    for one in found:
        # A global its units do not agree on is no match for a static, which has no part in that.
        if one.address is not None and one.apart is None:
            at[one.address] = [one.by]
    statics: list[list[Variable]] = []
    for static in descriptions:
        if static.external:
            continue
        there = [] if static.address is None else at.setdefault(static.address, [])
        twin = next((group for group in there if alike(fullest(group), static, comparison)), None)
        if twin is None:
            twin = []
            there.append(twin)
            statics.append(twin)
        twin.append(static)
    found.extend(_described(group, image, comparison) for group in statics)
    return found


def _only_global(variables: Sequence[_Described]) -> _Described | None:
    """The one variable of a name that an ``extern`` of another unit can mean: the global the image
    has at an address, or None where it has none, or two, which a tool leaves that makes the
    symbols of a module local before it is linked."""
    found = [
        one
        for one in variables
        if one.address is not None and any(each.external for each in one.by)
    ]
    return found[0] if len(found) == 1 else None


def _reached(
    variables: Sequence[_Described], unit: str | None
) -> list[tuple[_Described, Variable]]:
    """The variables described in ``unit``, or in any where it is None, each with the description
    that stands for it, at the variable's address: the fullest one of the units asked for, by
    their names, the ones that state the address first. One that states none is of a definition
    that was dropped for another's, and describes the one that was kept all the same."""
    reached: list[tuple[_Described, Variable]] = []
    for one in variables:
        within = [each for each in one.by if _in_unit(each, unit)]
        if within:
            stands = fullest(sorted(within, key=lambda each: (each.address is None, each.unit)))
            if one.address is not None:
                stands = stands.at(one.address)
            reached.append((one, stands))
    return sorted(reached, key=lambda pair: pair[1].unit)


def _without_storage(name: str, group: Sequence[Variable], image: Image) -> str:
    """The sentence for a name none of whose variables has an address. Where several units
    describe it, as a header's ``static const`` each unit folded, no unit's prefix would take
    it, so the sentence names the units and the reasons instead of asking for a prefix."""
    if len(group) == 1 and group[0].missing == DECLARED_ONLY and name in image.symbols:
        return (
            f"'{name}' has no address in the image: its debug information only declares "
            f"it, and the symbol table holds it, {_UNDESCRIBED}"
        )
    # Link-time optimisation in partitions describes one unit in each of them.
    units = list(dict.fromkeys(f"'{member.unit}'" for member in group))
    reasons = "; ".join(dict.fromkeys(member.missing for member in group))
    if len(units) == 1:
        return without_address(name, reasons)
    return (
        f"'{name}' has no address in the image, in any of its {len(units)} units, "
        f"{', '.join(units)}: {reasons}"
    )


def _once_each(
    chosen: Sequence[tuple[Variable, str]], image: Image, bag: DiagnosticBag
) -> list[Variable]:
    """The chosen variables with every name two of them share refused, in the reader's terms:
    DDD names an object once, and a check of its own would say so in the words of a component
    the tool made up, where here the reader is told which arguments reached which variables."""
    by_name: dict[str, list[tuple[Variable, str]]] = {}
    for variable, text in chosen:
        by_name.setdefault(variable.name, []).append((variable, text))
    twice = {name for name, found in by_name.items() if len(found) > 1}
    for name in sorted(twice):
        found = by_name[name]
        spelt = [f"as '{text}' (in '{variable.unit}')" for variable, text in found]
        times = "twice" if len(found) == 2 else f"{len(found)} times"
        report(
            bag,
            "elf-symbol-ambiguous",
            f"'{name}' is asked for {times}, {listed(spelt)}: DDD names an object once, so two "
            f"variables of one name cannot both be described",
            place(image, found[-1][0].declared_at),
            [
                (f"asked for as '{text}'", place(image, variable.declared_at))
                for variable, text in found
            ],
        )
    return [variable for variable, _ in chosen if variable.name not in twice]


def _report_disagreement(
    variable: Variable, apart: Apart, image: Image, bag: DiagnosticBag
) -> None:
    assert variable.address is not None  # the units are held against each other at one address
    accounts = [f"{words} by {listed(units)}" for words, units in apart.accounts.items()]
    message = f"'{variable.name}' at {variable.address:#x} is described {listed(accounts)}"
    if apart.symbol is not None:
        message += f", and the symbol table holds it as {counted(apart.symbol, 'byte')}"
    message += ": one name at one address is one variable, so no one description of it is right"
    report(
        bag,
        "elf-type-conflict",
        message,
        place(image, apart.said[0][0].declared_at),
        [
            (f"described {words} here", place(image, variable.declared_at))
            for variable, words in apart.said
        ],
    )


def _report_declarations(
    one: _Described,
    declarations: Sequence[Variable],
    comparison: Comparison,
    image: Image,
    bag: DiagnosticBag,
) -> None:
    """Warn of each line of the source that declares a global with another type than its definition
    has. The definition is right, so the variable is described as it is defined."""
    definitions = [each for each in one.by if each.external]
    definition = fullest(sorted(definitions, key=lambda each: each.address is None))
    for apart in declared_apart(definition, declarations, comparison):
        report(
            bag,
            "elf-extern-conflict",
            f"{apart.message}: {UNCOMPARED}",
            place(image, apart.by[0].declared_at),
            [("defined here, which is what is described", place(image, definition.declared_at))],
        )


def _in_unit(variable: Variable, unit: str | None) -> bool:
    """Whether ``variable`` is of ``unit``, whole or by its trailing components, the separators
    of both spelled as forward slashes - a Windows build records its units with backslashes,
    and the argument repeats them, as the ambiguity's own hint does."""
    if unit is None:
        return True
    spelled = variable.unit.replace("\\", "/")
    asked = unit.replace("\\", "/")
    return spelled == asked or spelled.endswith(f"/{asked}")


def _matches(name: str, argument: Wanted) -> bool:
    if argument.glob:
        return fnmatchcase(name, argument.pattern)
    return name == argument.pattern


def _missing(argument: Wanted, image: Image) -> str:
    within = ""
    if argument.unit is not None:
        within = f" in unit '{argument.unit}'"
    if argument.glob:
        return f"no variable of the image's debug information matches '{argument.pattern}'{within}"
    message = f"the image's debug information holds no variable named '{argument.pattern}'{within}"
    # The hint is true only where no unit's DWARF holds the name: asked for in the wrong unit,
    # a variable is missing there, and its own unit has debug information.
    described = any(variable.name == argument.pattern for variable in image.variables)
    if argument.pattern in image.symbols and not described:
        message += SPLIT if image.split_dwarf else WITHOUT_G
    return message


def _report_ambiguous(
    name: str, group: Sequence[Variable], image: Image, bag: DiagnosticBag
) -> None:
    units = ", ".join(f"'{variable.unit}'" for variable in group)
    # A unit without storage would earn elf-no-storage, so the offered prefix is one that has some.
    offered = next(variable for variable in group if variable.address is not None)
    report(
        bag,
        "elf-symbol-ambiguous",
        f"'{name}' names a variable in {len(group)} units, {units}: prefix it with one, "
        f"as '{offered.unit}:{name}'",
        place(image, group[0].declared_at),
        [
            (f"defined in '{variable.unit}'", place(image, variable.declared_at))
            for variable in group
        ],
    )
