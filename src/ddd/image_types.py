"""The types a linked image states, in words, and whether its units agree on a variable's.

One name at one address is one variable, however many units describe it: ``-fcommon`` merges the
tentative definitions of several units, and a strong definition takes the place of a weak one.
Each unit's debug information describes it as that unit's source declares it, and nothing makes
the sources agree - the linker looks at no type - so whoever describes the variable, or holds it
to a description, asks here first (:func:`described_apart`).

Two descriptions are of one type where DDD would state the same declaration from either, names
aside. A typedef, a tag, the spelling of a base type, how an array of arrays is nested and the
qualifiers of a member are seen through; the encoding and the size of an element, the shape,
``const`` and ``volatile`` on the variable, and the name, the place, the width and the type of
every member count. What a unit leaves out of its debug information, as ``-g1`` leaves every type,
contradicts nobody.

Reading the debug information (:mod:`ddd.elf`) is another module's; this one is imported where an
image is read, as that one is.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ddd.elf import (
    ATOMIC,
    DROPPED,
    DW_ATE_BOOLEAN,
    DW_ATE_FLOAT,
    DW_ATE_SIGNED,
    DW_ATE_SIGNED_CHAR,
    DW_ATE_UNSIGNED,
    DW_ATE_UNSIGNED_CHAR,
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
from ddd.models import format_shape

_SIGNED = frozenset({DW_ATE_SIGNED, DW_ATE_SIGNED_CHAR})
_UNSIGNED = frozenset({DW_ATE_UNSIGNED, DW_ATE_UNSIGNED_CHAR})
_ATOMIC = Unsupported(ATOMIC)


@dataclass(frozen=True, slots=True)
class Peeled:
    """A type of the image, taken apart: what is left of it with the qualifiers, the typedefs
    and the dimensions of its arrays peeled off."""

    core: CType
    dimensions: tuple[int, ...]
    const: bool
    volatile: bool
    typedef: str | None
    """The outermost typedef: the name the source gives the type, where it gives it one."""

    @property
    def stated(self) -> bool:
        """Whether the unit says what the type is, and does not leave it out."""
        return not (isinstance(self.core, Unsupported) and self.core.what in UNSTATED)


def peeled(ctype: CType) -> Peeled:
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


def counted(count: int, what: str) -> str:
    """``1 byte``, ``2 bytes``."""
    return f"{count} {what}" if count == 1 else f"{count} {what}s"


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
    """Whether a unit states the type and the type of every member, at any depth."""
    waiting = [ctype]
    seen: set[int] = set()
    while waiting:
        found = peeled(waiting.pop())
        if not found.stated:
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
    symbol = image.object_sizes.get((image.symbol_of(name, address), address))
    if symbol:
        sizes.add(symbol)
    if len(sizes) > 1:
        return Apart(
            tuple((variable, f"as {counted(size, 'byte')}") for variable, size in sized),
            symbol or None,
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


class Comparison:
    """Descriptions of one variable, two at a time, walked side by side to the first place where
    they differ.

    ``enumerators`` says whether an enum's count, as they do for whoever takes them from the
    image: an enum beside an integer of its size is two types then, and one otherwise.

    One serves a whole image, and walks a pair of structures it found alike once, however many
    variables and members lead to it: the units of a large program describe each of its many
    globals under ``-fcommon``, all of the few structures of its headers.
    """

    def __init__(self, *, enumerators: bool) -> None:
        self._enumerators = enumerators
        self._alike: dict[tuple[int, int], tuple[Struct, Struct]] = {}
        """The pairs found alike, by the ids of the two. They are held here so that no other type
        is ever given the id of one."""

    def of(self, first: Variable, second: Variable) -> tuple[str, str] | None:
        """What each says there; None where they agree."""
        one, other = peeled(first.type), peeled(second.type)
        if not _comparable(one, other):
            return None
        ours, theirs = self._words(one, qualified=True), self._words(other, qualified=True)
        if ours != theirs:
            return f"as {ours}", f"as {theirs}"
        return self._inside(one, other, first.name)

    def _inside(self, one: Peeled, other: Peeled, path: str) -> tuple[str, str] | None:
        """The first difference within two parts of the variable that are said in the same words,
        at ``path`` as C reaches them."""
        path += "[0]" * len(one.dimensions)
        if isinstance(one.core, Enum) and isinstance(other.core, Enum) and self._enumerators:
            return _enumerators(one.core, other.core, path)
        if isinstance(one.core, Struct) and isinstance(other.core, Struct):
            pair = id(one.core), id(other.core)
            if pair not in self._alike:
                # Each has as many members: their count is in the words the two are said in.
                for ours, theirs in zip(one.core.members, other.core.members, strict=True):
                    found = self._member(ours, theirs, path)
                    if found is not None:
                        return found
                self._alike[pair] = one.core, other.core
        return None

    def _member(self, one: Member, other: Member, path: str) -> tuple[str, str] | None:
        ours, theirs = peeled(one.type), peeled(other.type)
        placed = one.bit_offset is not None and other.bit_offset is not None
        if (
            one.name != other.name
            or one.bit_size != other.bit_size
            or (placed and one.bit_offset != other.bit_offset)
            or (_comparable(ours, theirs) and self._words(ours) != self._words(theirs))
        ):
            return self._member_words(one, ours, path), self._member_words(other, theirs, path)
        # C reaches the members of an unnamed structure as those of the one holding it.
        return self._inside(ours, theirs, path if one.name is None else f"{path}.{one.name}")

    def _member_words(self, member: Member, found: Peeled, path: str) -> str:
        """A member of the structure at ``path``: its name, its type and its place."""
        if member.name is None:
            words = f"with an unnamed member of '{path}' as "
        else:
            words = f"with '{path}.{member.name}' as "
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

    def _words(self, found: Peeled, *, qualified: bool = False) -> str:
        """A type in words, down to the members of a structure, which are walked one by one."""
        words = self._core(found.core)
        if qualified:
            stated = (("const", found.const), ("volatile", found.volatile))
            qualifiers = "".join(f"{word} " for word, present in stated if present)
            if qualifiers:
                words = f"a {qualifiers}{words.partition(' ')[2]}"
        if found.dimensions:
            return f"an array {format_shape(found.dimensions)} whose element is {words}"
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


def _comparable(one: Peeled, other: Peeled) -> bool:
    """Whether two units say of a type what can be held against each other: neither leaves it out,
    and not one of them alone calls it ``_Atomic``, which the other may have no word for."""
    return one.stated and other.stated and (one.core == _ATOMIC) == (other.core == _ATOMIC)


def _enumerators(one: Enum, other: Enum, path: str) -> tuple[str, str] | None:
    """The first enumerator that two enums of as many do not share, in whichever order each lists
    them."""
    ours, theirs = (
        sorted((value, name) for name, value in enum.enumerators) for enum in (one, other)
    )
    for pair in zip(ours, theirs, strict=True):
        if pair[0] != pair[1]:
            first, second = (
                f"with the enumerator '{name}' of '{path}' as {value}" for value, name in pair
            )
            return first, second
    return None
