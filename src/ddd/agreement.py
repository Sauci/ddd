"""What a linked image holds of the symbols it places, held to what the description says.

The image an a2l takes its addresses from is the one place the run sees the C the project was
built from, which is written by templates the project owns and edited by hand. The generator
cannot promise that C is what the description says; the image can show it. Each placed variable
is compared on four things - the size of one element, its encoding, the qualifiers the generated
C gives its kind, and its shape - and the type each member's path ends at on the first, the
second and the last: a qualifier belongs to the whole variable, which carries it. A variable that
differs is one finding, whatever differs in it and however many elements it has.

A type is compared by what it resolves to: a ``UWORD`` declared as ``uint16_t`` agrees with a
``uint16``, and a ``uint32_t`` behind a ``uint16`` does not. Reading the image's debug
information (:mod:`ddd.elf`) and placing the symbols (:mod:`ddd.addresses`) are theirs; this
module only judges what they hand back, and is imported where an image is read, as they are.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from math import prod
from typing import Final

from ddd.addresses import Held, Placed
from ddd.elf import UNTYPED, Base, CType, Enum, Struct, Unsupported, Variable
from ddd.image_types import (
    UNCOMPARED,
    Apart,
    ExternComparison,
    as_c_has_it,
    counted,
    declared_apart,
    kind_of,
    listed,
    peeled,
)
from ddd.ir import DataDictionary, ResolvedInstance, ResolvedLeaf, ResolvedObject
from ddd.models import Datatype, PointCounts, format_shape
from ddd.pointers import BRACKETED_INDEX

_NO_TYPE = Unsupported(UNTYPED)
"""What the reader says of a variable whose debug information gives no type (``-g1``): nothing
to compare, and the description is not at fault."""


@dataclass(frozen=True, slots=True)
class Mismatch:
    """One placed variable the image holds otherwise than its description says."""

    message: str
    notes: tuple[str, ...] = ()


_QUALIFIERS: Final = "qualifiers"
_FROM_THE_IMAGE: Final = frozenset({"size", "width"})
"""What may differ of a bitfield without a calibration tool misreading it: the a2l takes its bits
from the image, and only its limits from the description."""


@dataclass(frozen=True, slots=True)
class _Difference:
    """One thing the image holds otherwise than the description states, and the two in words."""

    what: str
    stated: str
    holds: str

    def said(self, members: Sequence[str] = ()) -> str:
        """The difference as a finding words it: the variable's own, or that of its ``members``."""
        whose = f"its {self.what}"
        if members:
            plural = "s" if len(members) > 1 else ""
            whose = f"the {self.what} of its member{plural} {_quoted(members)}"
        return f"as {whose}, the description states {self.stated} and the image holds {self.holds}"


def _quoted(names: Sequence[str]) -> str:
    """``names`` as prose, each in quotes and none left out: each is one to mend."""
    return listed([f"'{name}'" for name in names])


def _named(core: CType) -> str:
    """A type no typedef names, as the source spells it."""
    if isinstance(core, Base):
        return core.name
    if isinstance(core, Enum):
        return f"enum {core.tag}" if core.tag else "an enumeration"
    if isinstance(core, Struct):
        return f"struct {core.tag}" if core.tag else "a structure"
    assert isinstance(core, Unsupported)
    return core.what


def _declared_kind(datatype: Datatype) -> str:
    if datatype is Datatype.BOOLEAN:
        return "a boolean"
    if datatype.is_float:
        return "a floating point number"
    return "a signed integer" if datatype.info.is_signed else "an unsigned integer"


def _qualifiers(const: bool, volatile: bool) -> str:
    return (
        " ".join(word for word, present in (("const", const), ("volatile", volatile)) if present)
        or "none"
    )


def _shape(dimensions: tuple[int, ...]) -> str:
    return format_shape(dimensions) or "a scalar"


def _differences(
    held: CType,
    *,
    datatype: Datatype | None,
    shape: tuple[int, ...],
    qualifiers: tuple[bool, bool] | None,
    widths: tuple[int, int] | None = None,
) -> list[_Difference]:
    """What ``held`` says differently from the description: ``datatype``, which is None for a
    structure, whose members are compared where they are placed, its ``shape``, and its
    ``qualifiers`` (const and volatile) where the comparison is of the whole variable. A
    bitfield also has its ``widths``, the description's and the image's, in bits."""
    holds = peeled(held)
    core = holds.core
    found: list[_Difference] = []
    if core == _NO_TYPE:
        return found
    if datatype is not None:
        spelled = holds.typedef or _named(core)
        if kind_of(core) is None:
            found.append(_Difference("type", datatype.value, f"{spelled}, which is not a number"))
        else:
            found.extend(_numeric(core, datatype, spelled, bitfield=widths is not None))
    if widths is not None and widths[0] != widths[1]:
        found.append(_Difference("width", *(counted(width, "bit") for width in widths)))
    if holds.dimensions != shape:
        found.append(_Difference("shape", _shape(shape), _shape(holds.dimensions)))
    # The qualifiers of an _Atomic variable are its own on either side of the _Atomic.
    bare = peeled(held, compared=True)
    if qualifiers is not None and qualifiers != (bare.const, bare.volatile):
        carried = _qualifiers(bare.const, bare.volatile)
        found.append(_Difference(_QUALIFIERS, _qualifiers(*qualifiers), carried))
    return found


def _numeric(core: CType, datatype: Datatype, spelled: str, *, bitfield: bool) -> list[_Difference]:
    assert isinstance(core, Base | Enum)
    found: list[_Difference] = []
    if core.size != datatype.size:
        found.append(
            _Difference(
                "size",
                f"{counted(datatype.size, 'byte')} ({datatype.value})",
                f"{counted(core.size, 'byte')} ({spelled})",
            )
        )
    kind = kind_of(as_c_has_it(core))
    wanted = _declared_kind(datatype)
    # A boolean of one byte is as often an unsigned one - AUTOSAR's boolean is - and C's own is
    # a base type of its own: the description's boolean is either.
    one_byte_flag = datatype is Datatype.BOOLEAN and kind == "an unsigned integer"
    # ddd tool from-elf describes a _Bool bitfield as a uint8 one (elf-boolean-bitfield), the
    # description refusing a boolean bitfield: the image's boolean agrees with it, and with no
    # other datatype.
    boolean_field = bitfield and datatype is Datatype.UINT8 and kind == "a boolean"
    if kind != wanted and not one_byte_flag and not boolean_field:
        enumeration = " enumeration" if isinstance(core, Enum) else ""
        found.append(_Difference("encoding", wanted, f"{kind}{enumeration}"))
    return found


def _flat(entry: ResolvedObject) -> tuple[int, ...]:
    """The shape the generated C gives ``entry``: its own, or the single run of a table that
    stores its point counts ahead of its values."""
    if entry.point_counts is PointCounts.LEADING:
        return (len(entry.shape) + prod(entry.shape),)
    return tuple(entry.shape)


def disagreements(dictionary: DataDictionary, placed: Placed) -> list[Mismatch]:
    """Every placed variable the image holds otherwise than the description states, every
    declaration of one that gives it another type than its definition has, and every variable the
    image describes in two ways, in the order of the variables' names.

    A variable the units of the image disagree on is reported as that and compared with
    nothing: its type is two types, and the description cannot be held to the first unit's
    just because it came first. Its members, which the same units describe, wait with it.
    """
    objects = dictionary.by_name
    instances = {entry.name: entry for entry in dictionary.instances}
    leaves = {entry.name: entry for entry in dictionary.leaves}
    by_variable: dict[str, list[tuple[str, Held]]] = {}
    for symbol, held in placed.held.items():
        by_variable.setdefault(held.variable.name, []).append((symbol, held))
    comparison = ExternComparison(_numbers(dictionary))
    found: list[Mismatch] = []
    for name in sorted({*by_variable, *placed.apart}):
        if name in placed.apart:
            found.append(_apart(*placed.apart[name]))
            continue
        symbols = sorted(by_variable[name])
        variable = symbols[0][1].variable
        if name in objects:
            entry = objects[name]
            own = _differences(
                variable.type,
                datatype=entry.datatype,
                shape=_flat(entry),
                qualifiers=(entry.is_calibration, entry.volatile),
            )
            found.extend(_reported(variable, own))
        else:
            instance = instances[name]
            own = _differences(
                variable.type,
                datatype=None,
                shape=tuple(instance.shape),
                qualifiers=(instance.is_calibration, instance.volatile),
            )
            found.extend(_reported(variable, own, _members(symbols, leaves)))
        found.extend(
            Mismatch(
                apart.message,
                (UNCOMPARED, *_declared(apart.by[0]), *_declared(variable, "defines")),
            )
            for apart in declared_apart(variable, symbols[0][1].declarations, comparison)
        )
        found.extend(_declarations(name, symbols[0][1], objects.get(name) or instances[name]))
    return found


def _numbers(dictionary: DataDictionary) -> set[str]:
    """What the description states a number for, and not a flag, by the path C reaches it by. A
    bitfield may be a flag, whose description is a ``uint8``: it refuses a ``boolean`` of a width
    (``elf-boolean-bitfield``)."""
    return {
        entry.name for entry in dictionary.objects if entry.datatype is not Datatype.BOOLEAN
    } | {
        entry.name
        for entry in dictionary.leaves
        if entry.datatype is not Datatype.BOOLEAN and entry.bits is None
    }


def _declarations(
    name: str, held: Held, entry: ResolvedObject | ResolvedInstance
) -> list[Mismatch]:
    """The units whose declaration of ``name`` states other qualifiers than its kind carries. The
    type it states is held to the definition's (:func:`ddd.image_types.declared_apart`).

    A consumer's ``extern`` that leaves out ``volatile`` lets its compiler read the variable once
    where the description says something else writes it, and one that leaves out ``const`` lets
    it write a calibration. A declaration that adds ``const`` is named as well: the definition
    is not ``const``, and a pair of declarations of one object that disagree about it is
    undefined, so a compiler may hand the reader a stale value. Every difference is judged as
    the definition's is.
    """
    stated = (entry.is_calibration, entry.volatile)
    found: list[Mismatch] = []
    for declaration in held.declarations:
        there = peeled(declaration.type, compared=True)
        if there.core == _NO_TYPE or (there.const, there.volatile) == stated:
            continue
        holds = _qualifiers(there.const, there.volatile)
        found.append(
            Mismatch(
                f"'{name}' is declared in '{declaration.unit}' otherwise than its description "
                f"states: as its qualifiers, the description states {_qualifiers(*stated)} and "
                f"the declaration holds {holds}",
                (
                    "a unit that reads the variable through such a declaration is compiled "
                    "without the qualifiers the description gives it",
                    *_declared(declaration),
                ),
            )
        )
    return found


def _members(
    symbols: Iterable[tuple[str, Held]], leaves: dict[str, ResolvedLeaf]
) -> Iterator[tuple[str, bool, list[_Difference]]]:
    """Each member that is placed of a variable, in the order of their paths: its path from the
    variable on, whether it is a bitfield, and what differs of it.

    A path is without its indices, and comes once: the elements of an array are of one type, as the
    image has it and as the description does, so what is said of a member in one is so in each.
    """
    first: dict[str, tuple[str, Held]] = {}
    for symbol, held in symbols:
        first.setdefault(BRACKETED_INDEX.sub("", symbol).partition(".")[2], (symbol, held))
    for path in sorted(first):
        symbol, held = first[path]
        leaf = leaves[symbol]
        yield (
            path,
            held.bits is not None,
            _differences(
                held.ctype,
                datatype=leaf.datatype,
                shape=tuple(leaf.shape),
                qualifiers=None,
                widths=_widths(leaf, held),
            ),
        )


def _widths(leaf: ResolvedLeaf, held: Held) -> tuple[int, int] | None:
    """The width of a bitfield in the description and in the image; None for a value member."""
    if held.bits is None:
        return None
    # Only a symbol the description states as a bitfield is placed as one (Task 1's
    # ``bitfields``), so its leaf states a width.
    assert leaf.bits is not None
    return (leaf.bits, held.bits)


def _reported(
    variable: Variable,
    own: Sequence[_Difference],
    members: Iterable[tuple[str, bool, Sequence[_Difference]]] = (),
) -> list[Mismatch]:
    """The one finding of a variable that differs in itself, its ``own``, or in its ``members``
    (:func:`_members`), and none of one that does not. A difference that several members have is
    said once, of all of them."""
    having: dict[_Difference, list[str]] = {}
    fields: list[str] = []
    misread = any(each.what != _QUALIFIERS for each in own)
    for path, bitfield, found in members:
        for each in found:
            having.setdefault(each, []).append(path)
        if bitfield and found and all(each.what in _FROM_THE_IMAGE for each in found):
            fields.append(path)
        elif found:
            misread = True
    said = [each.said() for each in own] + [each.said(paths) for each, paths in having.items()]
    if not said:
        return []
    return [
        Mismatch(
            f"'{variable.name}' is not held by the image as its description states: "
            f"{'; '.join(said)}",
            (*_consequences(misread=misread, fields=fields), *_declared(variable)),
        )
    ]


def _consequences(*, misread: bool, fields: Sequence[str]) -> list[str]:
    """What follows from the differences, in three cases. The a2l is written from the description,
    so a size, an encoding or a shape the image does not hold is read wrongly by whoever reads
    the a2l. A bitfield's mask is the image's, so one of the ``fields``, which differ in their size
    or their width alone, has only its limits wrong. And a qualifier is no part of the a2l: what
    changes is the code compiled from the C, which is said where nothing else differs."""
    said: list[str] = []
    if misread:
        said.append(
            "the a2l is written from the description, so a calibration tool reads this variable "
            "as the image does not hold it"
        )
    if fields:
        its, it = ("its", "it") if len(fields) == 1 else ("their", "them")
        said.append(
            f"the a2l takes the bits of {_quoted(fields)} from the image and {its} limits from the "
            f"description, so a calibration tool reads {it} as the image holds {it}, against the "
            "description's limits"
        )
    return said or [
        "the a2l carries no qualifier, so what differs is the code compiled from this "
        "definition, which treats the variable as the image holds it"
    ]


def _declared(variable: Variable, states: str = "declares") -> tuple[str, ...]:
    declared = variable.declared_at
    if declared is None:
        return ()
    return (f"the image's debug information {states} it at {declared.path}:{declared.line}",)


def _apart(variable: Variable, apart: Apart) -> Mismatch:
    assert variable.address is not None  # the image places it
    accounts = apart.accounts
    if apart.symbol is not None:
        accounts.setdefault(f"as {counted(apart.symbol, 'byte')}", []).append("the symbol table")
    described = " and ".join(f"{words} by {listed(by)}" for words, by in accounts.items())
    return Mismatch(
        f"'{variable.name}' at {variable.address:#x} is described by the image {described}: "
        "one name at one address is one variable, so the description is held to none of them",
        _declared(variable),
    )
