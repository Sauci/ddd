"""The types a linked image states, in words, and whether its units agree on a variable's.

One name at one address is one variable, however many units describe it: ``-fcommon`` merges the
tentative definitions of several units, and a strong definition takes the place of a weak one.
Each unit's debug information describes it as that unit's source declares it, and nothing makes
the sources agree - the linker looks at no type - so whoever describes the variable, or holds it
to a description, asks here first (:func:`described_apart`). Nor does anything make a unit that
only declares the variable, with an ``extern``, agree with the one that defines it
(:func:`declared_apart`).

Two descriptions are of one type where DDD would state the same declaration from either, names
aside. A typedef, a tag, the spelling of a base type, ``_Atomic``, how an array of arrays is nested
and the qualifiers of a member are seen through; the encoding and the size of an element, the
shape, ``const`` and ``volatile`` on the variable, and the name, the place, the width and the type
of every member count. What a unit leaves out of its debug information, as ``-g1`` leaves every
type and a header the length of a table, contradicts nobody. An ``extern`` may be right in more
ways than another definition is (:class:`ExternComparison`).

Reading the debug information (:mod:`ddd.elf`) is another module's; this one is imported where an
image is read, as that one is.
"""

from __future__ import annotations

from collections.abc import Container, Iterator, Sequence
from dataclasses import dataclass, replace
from typing import Final

from ddd.diagnostics import LISTED_LIMIT
from ddd.elf import (
    DROPPED,
    DW_ATE_BOOLEAN,
    DW_ATE_FLOAT,
    DW_ATE_SIGNED,
    DW_ATE_SIGNED_CHAR,
    DW_ATE_UNSIGNED,
    DW_ATE_UNSIGNED_CHAR,
    DW_ATE_UTF,
    UNREAD,
    UNSTATED,
    Array,
    Base,
    CType,
    Enum,
    Image,
    Member,
    Qualified,
    Struct,
    Typedef,
    Unsupported,
    Variable,
    size_of,
)

_SIGNED = frozenset({DW_ATE_SIGNED, DW_ATE_SIGNED_CHAR})
_UNSIGNED = frozenset({DW_ATE_UNSIGNED, DW_ATE_UNSIGNED_CHAR})


@dataclass(frozen=True, slots=True)
class Peeled:
    """A type of the image, taken apart: what is left of it with the qualifiers, the typedefs
    and the dimensions of its arrays peeled off."""

    core: CType
    dimensions: tuple[int, ...]
    """The extent of each dimension, 0 for a length the source leaves out."""

    const: bool
    volatile: bool
    typedef: str | None
    """The outermost typedef: the name the source gives the type, where it gives it one."""

    @property
    def stated(self) -> bool:
        """Whether the unit says what the type is, and does not leave it out."""
        return not (isinstance(self.core, Unsupported) and self.core.what in UNSTATED)


def peeled(ctype: CType, *, compared: bool = False) -> Peeled:
    """``ctype``, taken apart. ``compared`` peels off as well what one unit may leave out of a type
    that another states: ``_Atomic``, on either side of which gcc may state a qualifier, and the
    dimensions of an array whose length the source does not give."""
    const = volatile = False
    dimensions: list[int] = []
    typedef: str | None = None
    while True:
        if isinstance(ctype, Qualified):
            const |= ctype.const
            volatile |= ctype.volatile
            ctype = ctype.inner
        elif isinstance(ctype, Typedef):
            typedef = typedef or ctype.name
            ctype = ctype.inner
        elif isinstance(ctype, Array):
            dimensions.extend(ctype.dimensions)
            ctype = ctype.element
        elif compared and isinstance(ctype, Unsupported) and ctype.of is not None:
            ctype = ctype.of
        elif compared and isinstance(ctype, Unsupported) and ctype.element is not None:
            dimensions.append(0)
            ctype = ctype.element
        else:
            return Peeled(ctype, tuple(dimensions), const, volatile, typedef)


def kind_of(core: CType) -> str | None:
    """How the image encodes ``core``, in the words the datatypes of a description are held to;
    None for what is no number."""
    if isinstance(core, Base):
        if core.encoding == DW_ATE_BOOLEAN:
            return "a boolean"
        if core.encoding == DW_ATE_FLOAT:
            return "a floating point number"
        if core.encoding in _SIGNED:
            return "a signed integer"
        if core.encoding in _UNSIGNED:
            return "an unsigned integer"
        return f"a base type of DWARF encoding {core.encoding:#x}"
    if isinstance(core, Enum):
        return "a signed integer" if core.signed else "an unsigned integer"
    return None


def as_c_has_it(core: CType) -> CType:
    """``core``, a ``char16_t`` of C++ or the like, which is a type of its own there, as the
    unsigned integer that it is in C; any other as it is."""
    if isinstance(core, Base) and core.encoding == DW_ATE_UTF:
        return replace(core, encoding=DW_ATE_UNSIGNED)
    return core


def counted(count: int, what: str) -> str:
    """``1 byte``, ``2 bytes``."""
    return f"{count} {what}" if count == 1 else f"{count} {what}s"


def listed(parts: Sequence[str]) -> str:
    """``parts`` as prose: joined by commas, the last by ``and``."""
    if len(parts) == 1:
        return parts[0]
    return f"{', '.join(parts[:-1])} and {parts[-1]}"


def some(parts: Sequence[str]) -> str:
    """``parts`` as prose: five of them, and how many more there are."""
    shown = list(parts[:LISTED_LIMIT])
    if len(parts) > LISTED_LIMIT:
        shown.append(counted(len(parts) - LISTED_LIMIT, "other"))
    return listed(shown)


def some_units(names: Sequence[str]) -> str:
    """The units ``names`` as prose, each in quotes: five of them, and how many more there are."""
    return some([f"'{name}'" for name in names])


@dataclass(frozen=True, slots=True)
class Apart:
    """What the units of an image say of one variable they do not agree on."""

    said: tuple[tuple[Variable, str], ...]
    """Each unit's description, in the order the units are linked, with what it says where it
    differs, in words that follow "is described". A description that says nothing there is left
    out, as one without a type is."""

    symbol: int | None = None
    """The size the symbol table states for the variable, where sizes are what is told."""

    @property
    def accounts(self) -> dict[str, list[str]]:
        """The units, each in quotes, by what they say."""
        units: dict[str, list[str]] = {}
        for variable, words in self.said:
            units.setdefault(words, []).append(f"'{variable.unit}'")
        return units


def globals_of(external: Sequence[Variable]) -> list[list[Variable]]:
    """``external``, the globals of one name as the units describe them, by the variable each is
    of; the ones at an address first.

    The units that state one address describe one variable. A definition that link-time
    optimisation dropped for another's leaves its unit a description without a location, which is
    of the variable the image does hold, where it holds one. Two at two addresses are two, as a
    tool leaves them that makes the symbols of a module local before it is linked: what was
    dropped for one of them does not say for which, so it is a variable of its own. So is what the
    linker discarded, or gcc removed from a program it was given whole, which was for none.
    """
    addresses = {variable.address for variable in external if variable.address is not None}
    (kept,) = addresses if len(addresses) == 1 else (None,)
    at: dict[int, list[Variable]] = {}
    alone: list[list[Variable]] = []
    for variable in external:
        address = kept if variable.missing == DROPPED else variable.address
        if address is None:
            alone.append([variable])
        else:
            at.setdefault(address, []).append(variable)
    return [*at.values(), *alone]


def fullest(variables: Sequence[Variable]) -> Variable:
    """The one of ``variables``, descriptions of one variable, that stands for it: the first whose
    unit leaves nothing of the type out, else the first whose unit gives it a type, else the
    first."""
    whole = (variable for variable in variables if _whole(variable.type))
    typed = (variable for variable in variables if peeled(variable.type).stated)
    return next(whole, None) or next(typed, variables[0])


def _whole(ctype: CType) -> bool:
    """Whether a unit states the type and the type of every member, at any depth, and of each how
    large it is: DWARF does not say it of an ``_Atomic`` one, which a compiler may make larger than
    the type it is of."""
    waiting = [ctype]
    seen: set[int] = set()
    while waiting:
        found = peeled(waiting.pop())
        if not found.stated or (isinstance(found.core, Unsupported) and found.core.of is not None):
            return False
        if isinstance(found.core, Struct) and id(found.core) not in seen:
            seen.add(id(found.core))
            waiting.extend(member.type for member in found.core.members)
    return True


def described_apart(
    variables: Sequence[Variable], image: Image, comparison: Comparison
) -> Apart | None:
    """What the units say of one variable where they do not agree; None where they do.

    ``variables`` are the descriptions of the one variable (:func:`globals_of`), in the order the
    units are linked: of every unit of the image that describes it, and not only the ones a
    caller chose. One at least has an address. ``comparison`` is one for all the variables a
    caller asks for.

    Sizes come first, and with them the one the symbol table states (a symbol of size 0 states
    none): two sizes are told as such, whatever else differs.
    """
    name = variables[0].name
    address = next(variable.address for variable in variables if variable.address is not None)
    sized = [
        (variable, size) for variable in variables if (size := size_of(variable.type)) is not None
    ]
    sizes = {size for _, size in sized}
    symbol = image.symbol_size(name, address)
    if symbol is not None:
        sizes.add(symbol)
    if len(sizes) > 1:
        return Apart(
            tuple((variable, f"as {counted(size, 'byte')}") for variable, size in sized), symbol
        )
    if len(variables) == 1:
        return None
    first = fullest(variables)
    compared = [(variable, comparison.of(first, variable)) for variable in variables]
    differing = [(variable, words) for variable, words in compared if words is not None]
    if not differing:
        return None
    other, (ours, _) = differing[0]
    said: list[tuple[Variable, str]] = []
    for variable, words in compared:
        if words is not None:
            said.append((variable, words[1]))
        elif (there := comparison.of(variable, other)) is not None and there[0] == ours:
            said.append((variable, ours))
    return Apart(tuple(said))


def alike(first: Variable, second: Variable, comparison: Comparison) -> bool:
    """Whether one declaration would be made of either description: whether they are of one type,
    and leave as much of it out."""
    return _whole(first.type) == _whole(second.type) and comparison.of(first, second) is None


type _Trail = tuple[_Trail | None, str]
"""The way to a part of a variable, read up from it: the trail to what holds the part, and the
step from there as C writes it. A step down costs one pair, however deep it is."""

type _Walk = Iterator[tuple[str, str] | _Walk]
"""A walk over two parts of a variable side by side: the places where they differ, in their order
and each in the words of the two, and the walks over the parts within them."""


class Comparison:
    """Descriptions of one variable, two at a time, walked side by side to the first place where
    they differ.

    ``enumerators`` says whether an enum's count, as they do for whoever takes them from the
    image: an enum beside an integer of its size is two types then, and one otherwise.

    One serves a whole image, and walks the members of a pair of structures once, however many
    variables and members lead to it: the units of a large program describe each of its many
    globals under ``-fcommon``, all of the few structures of its headers.
    """

    _qualified = True
    """Whether the ``const`` and the ``volatile`` of the variable count."""

    def __init__(self, *, enumerators: bool) -> None:
        self._enumerators = enumerators
        self._walked: dict[tuple[int, int], tuple[Struct, Struct, int]] = {}
        """The pairs of structures walked, by the ids of the two, each with how many of their
        members are alike, from the first on: where the next walk of the pair starts. The two are
        held here so that no other type is ever given the id of one."""

    def of(self, first: Variable, second: Variable) -> tuple[str, str] | None:
        """What each says there; None where they agree."""
        one, other = peeled(first.type, compared=True), peeled(second.type, compared=True)
        if not (self._stated(one) and self._stated(other)):
            return None
        root: _Trail = (None, first.name)
        apart = self._apart(one, other, root, qualified=self._qualified)
        if apart is not None:
            ours, theirs = apart
            return f"as {ours}", f"as {theirs}"
        # The walks under way, the innermost last, and no call within a call for them: an image
        # may nest its structures deeper than calls go.
        walks = [self._inside(one, other, root)]
        while walks:
            found = next(walks[-1], None)
            if found is None:
                walks.pop()
            elif isinstance(found, tuple):
                return found
            else:
                walks.append(found)
        return None

    def _inside(self, one: Peeled, other: Peeled, trail: _Trail) -> _Walk:
        """The walk over two parts of the variable that are said in the same words."""
        if one.dimensions:
            trail = trail, "[0]" * len(one.dimensions)
        if isinstance(one.core, Enum) and isinstance(other.core, Enum) and self._enumerators:
            yield from _enumerators(one.core, other.core, trail)
        if isinstance(one.core, Struct) and isinstance(other.core, Struct):
            ours, theirs = one.core, other.core
            pair = id(ours), id(theirs)
            *_, first = self._walked.get(pair, (ours, theirs, 0))
            # Each has as many members: their count is in the words the two are said in.
            for index in range(first, len(ours.members)):
                self._walked[pair] = ours, theirs, index
                yield self._member(ours.members[index], theirs.members[index], trail)
            self._walked[pair] = ours, theirs, len(ours.members)

    def _member(self, one: Member, other: Member, trail: _Trail) -> tuple[str, str] | _Walk:
        """The place of a member where the two differ on it, else the walk within it."""
        ours, theirs = peeled(one.type, compared=True), peeled(other.type, compared=True)
        # C reaches the members of an unnamed structure as those of the one holding it.
        within: _Trail = trail if one.name is None else (trail, f".{one.name}")
        placed = one.bit_offset is not None and other.bit_offset is not None
        if (
            one.name != other.name
            or one.bit_size != other.bit_size
            or (placed and one.bit_offset != other.bit_offset)
            or (
                self._stated(ours)
                and self._stated(theirs)
                and self._apart(ours, theirs, within) is not None
            )
        ):
            return self._member_words(one, ours, trail), self._member_words(other, theirs, trail)
        return self._inside(ours, theirs, within)

    def _member_words(self, member: Member, found: Peeled, trail: _Trail) -> str:
        """A member of the structure at ``trail``: its name, its type and its place."""
        if member.name is None:
            words = f"with an unnamed member of '{_spelled(trail)}' as "
        else:
            words = f"with '{_spelled(trail)}.{member.name}' as "
        if member.bit_size is not None:
            words += f"{counted(member.bit_size, 'bit')} of "
        words += self._words(found)
        if member.bit_offset is None:
            return words
        at = (
            f"byte {member.bit_offset // 8}"
            if member.bit_size is None
            else f"bit {member.bit_offset}"
        )
        return f"{words} at {at} of its structure"

    def _stated(self, found: Peeled) -> bool:
        """Whether another type can contradict this one."""
        return found.stated

    def _apart(
        self, one: Peeled, other: Peeled, trail: _Trail, *, qualified: bool = False
    ) -> tuple[str, str] | None:
        """The two types at ``trail`` in words, down to the members of a structure and the
        enumerators of an enum, which are walked one by one; None where nothing tells them apart
        so far."""
        if (
            self._one_kind(one.core, other.core, trail)
            and _one_shape(one.dimensions, other.dimensions)
            and not (qualified and (one.const, one.volatile) != (other.const, other.volatile))
        ):
            return None
        return self._words(one, qualified=qualified), self._words(other, qualified=qualified)

    def _one_kind(self, one: CType, other: CType, trail: _Trail) -> bool:
        """Whether the two at ``trail`` are one thing, but for the parts of it."""
        return self._kind(one) == self._kind(other)

    def _kind(self, core: CType) -> tuple[str | None, int, int]:
        """What tells ``core`` from another type: what it is, its size, and of how many parts."""
        if isinstance(core, Struct):
            return "a structure", core.size, len(core.members)
        if isinstance(core, Enum) and self._enumerators:
            return f"{kind_of(core)} enumeration", core.size, len(core.enumerators)
        if isinstance(core, Base | Enum):
            return kind_of(core), core.size, 0
        assert isinstance(core, Unsupported)
        return core.what, 0, 0

    def _words(self, found: Peeled, *, qualified: bool = False) -> str:
        words = self._core(found.core)
        if qualified:
            stated = (("const", found.const), ("volatile", found.volatile))
            qualifiers = "".join(f"{word} " for word, present in stated if present)
            if qualifiers:
                words = f"a {qualifiers}{words.partition(' ')[2]}"
        if found.dimensions:
            shape = "".join(f"[{extent or ''}]" for extent in found.dimensions)
            return f"an array {shape} whose element is {words}"
        return words

    def _core(self, core: CType) -> str:
        if isinstance(core, Struct):
            size = counted(core.size, "byte")
            return f"a structure of {size} and {counted(len(core.members), 'member')}"
        if isinstance(core, Enum) and self._enumerators:
            size = counted(core.size, "byte")
            count = counted(len(core.enumerators), "enumerator")
            return f"{kind_of(core)} enumeration of {size} and {count}"
        if isinstance(core, Base | Enum):
            return f"{kind_of(core)} of {counted(core.size, 'byte')}"
        assert isinstance(core, Unsupported)
        return core.what


_FLAG: Final = frozenset({("a boolean", 1, 0), ("an unsigned integer", 1, 0)})
"""What a flag of one byte is, in the code of one project: C's own boolean, and AUTOSAR's."""


class ExternComparison(Comparison):
    """A definition and an ``extern`` of another unit, which is right wherever it reads the bytes as
    what they are, and may say what that is in other words than a second definition could.

    Its ``const`` and ``volatile`` are the unit's view of the variable, an enum is an integer in C,
    and AUTOSAR's boolean an unsigned one of one byte. A unit of C++ may be given a class by the
    header that gives one of C a plain structure, or a number, as ``std::atomic`` beside
    ``_Atomic`` is written, and a ``char16_t`` where that has an unsigned integer.

    An image does not say of an unsigned byte whether it is a flag, as AUTOSAR's boolean is, or a
    number. A description does: ``numbers`` are the parts of the variables it states a number for,
    each by the path that C reaches it by. It is taken to say one thing of a member in every
    variable of a structure, whose members are walked once.
    """

    _qualified = False

    def __init__(self, numbers: Container[str] = ()) -> None:
        super().__init__(enumerators=False)
        self._numbers = numbers

    def _stated(self, found: Peeled) -> bool:
        unread = isinstance(found.core, Unsupported) and found.core.what in UNREAD
        return super()._stated(found) and not unread

    def _one_kind(self, one: CType, other: CType, trail: _Trail) -> bool:
        ours, theirs = self._kind(one), self._kind(other)
        return ours == theirs or ({ours, theirs} == _FLAG and _spelled(trail) not in self._numbers)

    def _kind(self, core: CType) -> tuple[str | None, int, int]:
        return super()._kind(as_c_has_it(core))


def _one_shape(ours: tuple[int, ...], theirs: tuple[int, ...]) -> bool:
    """Whether two shapes are of one array: as many dimensions, each of one extent, where neither
    leaves it out."""
    return len(ours) == len(theirs) and all(
        one == other or 0 in (one, other) for one, other in zip(ours, theirs, strict=True)
    )


def _spelled(trail: _Trail) -> str:
    """The way to a part of a variable, as C writes it."""
    steps: list[str] = []
    above: _Trail | None = trail
    while above is not None:
        above, step = above
        steps.append(step)
    return "".join(reversed(steps))


def _enumerators(one: Enum, other: Enum, trail: _Trail) -> _Walk:
    """The enumerators that two enums of as many do not share, in whichever order each lists
    them."""
    ours, theirs = (
        sorted((value, name) for name, value in enum.enumerators) for enum in (one, other)
    )
    for pair in zip(ours, theirs, strict=True):
        if pair[0] != pair[1]:
            first, second = (
                f"with the enumerator '{name}' of '{_spelled(trail)}' as {value}"
                for value, name in pair
            )
            yield first, second


UNCOMPARED: Final = (
    "the linker does not compare the two, so code compiled with that declaration uses the variable "
    "as what it is not"
)
"""What follows from a declaration of another type, as every command that names one says it."""


@dataclass(frozen=True, slots=True)
class DeclaredApart:
    """A declaration that gives a variable another type than its definition has: one line of the
    source, and the units that are compiled with it."""

    definition: Variable
    by: tuple[Variable, ...]
    """The declaration as each of its units states it, in the order they are linked."""

    declared: str
    defined: str
    """What each of the two is where they first differ, in words that follow "is declared" and
    "defined"."""

    @property
    def message(self) -> str:
        units = some_units([variable.unit for variable in self.by])
        return (
            f"'{self.definition.name}' is declared {self.declared} by {units}, and defined "
            f"{self.defined} by '{self.definition.unit}'"
        )


def declared_apart(
    definition: Variable, declarations: Sequence[Variable], comparison: ExternComparison
) -> list[DeclaredApart]:
    """The declarations other units make of a variable (:attr:`Image.declarations`) that give it
    another type than ``definition``, the description that stands for it, does: one for each line
    of the source, in the order the units are linked."""
    found: dict[tuple[str, str, tuple[str, int] | None], list[Variable]] = {}
    for declaration in declarations:
        words = comparison.of(definition, declaration)
        if words is not None:
            at = declaration.declared_at
            line = None if at is None else at.place
            found.setdefault((*words, line), []).append(declaration)
    return [
        DeclaredApart(definition, tuple(by), declared, defined)
        for (defined, declared, _), by in found.items()
    ]
