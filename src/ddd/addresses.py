"""A build's address information: where each symbol of a dictionary sits in the target.

Reading it is core rather than a backend's business: the a2l only consumes the result, and
``SPEC.md`` gives address information a section of its own. Two sources answer the one
question: the map a build writes after the link, ``{"Symbol": "0x20000100"}``, which
:func:`load_address_map` reads, and the linked image itself, whose DWARF
:func:`addresses_from_image` reads through ``ddd.elf`` - objects by name, structure members by
access path. Whether an address fits the field it is written into is the a2l's own question,
which ``ddd.backends.a2l.options.weigh_addresses`` answers for both.

``ddd.elf``, and ``ddd.image_types`` with it, are imported where an image is read and nowhere
else: ``generate`` imports this module on every run, and a broken installation that lacks
pyelftools, which the reader needs, still reads a map.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from ddd.elf import CType, Image, Variable
    from ddd.image_types import Apart, Comparison

ADDRESS_PATTERN: Final = re.compile(r"^(?:0[xX][0-9A-Fa-f]+|[0-9]+)$")
"""The two spellings an address may be written in: ``0x20000100`` or ``536871168``.

The grammar of ``SPEC.md`` section 6, rather than python's ``int()``, which the reader used to
hand the text to: that accepts a digit separator (``0x1_0000`` became ``0x00010000``), a leading
``+``, and any Unicode decimal digit at all - the Arabic-Indic ``١٢`` became ``0x0000000C``.
None of those is a spelling anything writes on purpose, and a map is written by a linker
script or a patch tool nobody is looking at, which is the argument for reading exactly what
is documented and refusing the rest.
"""


def load_address_map(path: Path) -> dict[str, int]:
    """Read a ``{"Symbol": "0x20000100"}`` json file produced by the build.

    Read ``utf-8-sig`` for the reason every other file this tool reads is: a build step on
    Windows, or somebody's editor, writes a byte order mark in front of the text, and read as
    plain utf-8 that mark was a json syntax error carrying python's advice to a programmer.

    A symbol stated twice is refused rather than resolved to the last of the two, which is
    what json readers do and what the description loader already refuses: the two addresses
    of one symbol cannot both be right, and the map that carries them was merged from two
    sources or written twice by the same one.

    Every entry is kept as it is written, whatever its value: the documented recipe extracts
    *every* defined symbol of the image (``docs/build_integration.rst``), most of which the a2l
    never states, and those are counted among the entries the a2l does not carry and named in
    the ``address-missing`` note rather than dropped in silence. Which addresses an
    ``ECU_ADDRESS`` must hold is weighed by the a2l backend, for the symbols it carries.

    Every complaint spells the path forward-slashed, as every path this tool prints is: the
    same message about a description file has always been an ``as_posix()`` one, and a map
    named on the command line of a Windows build came back in the other spelling.
    """
    where = path.as_posix()
    try:
        data = json.loads(
            path.read_text(encoding="utf-8-sig"),
            object_pairs_hook=_no_repeats,
            parse_int=_whole,
        )
    except UnicodeDecodeError:
        # What Windows PowerShell's `>` writes is UTF-16, which is where a map written by a
        # build step on Windows most often comes from; python's own words name a byte.
        msg = (
            f"the address map '{where}' is not valid json: it is not UTF-8 text, and Windows "
            "PowerShell's > writes UTF-16; write the map as UTF-8"
        )
        raise ValueError(msg) from None
    except RecursionError:
        msg = (
            f"the address map '{where}' is not valid json: it is nested more deeply than this "
            "tool reads"
        )
        raise ValueError(msg) from None
    except _TooManyDigitsError:
        msg = (
            f"{where}: the address map holds a number of more than "
            f"{sys.get_int_max_str_digits()} digits, which this tool does not read"
        )
        raise ValueError(msg) from None
    except json.JSONDecodeError as error:
        # The bare json message names neither file nor purpose, and this one is typically
        # written by a linker script or a patch tool nobody is looking at.
        msg = f"the address map '{where}' is not valid json: {error}"
        raise ValueError(msg) from None
    except OSError as error:
        # The same reasoning one step earlier: `--address-map nosuch.json` answered
        # `[Errno 2] No such file or directory: 'nosuch.json'`, which names neither the
        # option that asked for the file nor what the run wanted it for.
        msg = f"cannot read the address map '{where}': {error.strerror or error}"
        raise OSError(msg) from None
    except _RepeatedSymbolError as error:
        msg = f"{where}: the address map names '{error.symbol}' twice, with two addresses"
        raise ValueError(msg) from None
    if not isinstance(data, dict):
        msg = f"{where}: expected a json object mapping symbol names to addresses"
        raise ValueError(msg)
    addresses: dict[str, int] = {}
    for symbol, value in data.items():
        addresses[symbol] = _address(where, symbol, value)
    return addresses


class _TooManyDigitsError(ValueError):
    """A number of the map document has more digits than python converts to an integer."""


def _whole(text: str) -> int:
    """The ``parse_int`` of the reader: ``int(text)``, with python's digit limit as an error of
    this module's, which its caller words."""
    try:
        return int(text)
    except ValueError:
        raise _TooManyDigitsError from None


class _RepeatedSymbolError(ValueError):
    """One key of the map document appears twice; raised from inside the json reader."""

    def __init__(self, symbol: str) -> None:
        super().__init__(symbol)
        self.symbol = symbol


def _no_repeats(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """The ``object_pairs_hook`` of the reader: every object of the document, keys unique."""
    seen: dict[str, object] = {}
    for key, value in pairs:
        if key in seen:
            raise _RepeatedSymbolError(key)
        seen[key] = value
    return seen


def _address(where: str, symbol: str, value: object) -> int:
    # "integer" rather than "number" every time: 12.5 is a perfectly good number, and telling
    # its author so would leave the actual rule - an address is a whole number - unsaid.
    if isinstance(value, bool) or not isinstance(value, int | str):
        msg = f"{where}: address of '{symbol}' is not an integer: {value!r}"
        raise ValueError(msg)
    if isinstance(value, int):
        return value
    # Stripped first: the grammar is about how the number is written, and a space around
    # one a machine got right is not what it is there to catch.
    text = value.strip()
    if not ADDRESS_PATTERN.match(text):
        msg = (
            f"{where}: address of '{symbol}' is not an integer written in decimal or "
            f"with a '0x' prefix: {value!r}"
        )
        raise ValueError(msg)
    try:
        return int(text, 16 if text.lower().startswith("0x") else 10)
    except ValueError:
        # The grammar above was met, so only python's digit limit refuses a decimal number.
        msg = (
            f"{where}: address of '{symbol}' has more than {sys.get_int_max_str_digits()} "
            "digits, which this tool does not read"
        )
        raise ValueError(msg) from None


_ROOT: Final = re.compile(r"\w+")
"""The name an access path starts with, the variable's."""
_STEP: Final = re.compile(r"\.(\w+)|\[(\d+)\]")
"""One step of an access path after its name: ``.member``, or ``[index]`` per dimension."""

_UNKNOWN: Final = "where '{}' lies cannot be worked out from the image's debug information"

_UNTYPED: Final = (
    "the image's debug information gives '{}' no type, as -g1 leaves it, so no path into it can "
    "be followed"
)

_BITFIELD: Final = "the image holds '{}' as a bitfield, where the description states a value member"


@dataclass(frozen=True, slots=True)
class _Absent:
    """The reason a variable has no address when the image holds no definition of it at all."""

    reason: str


@dataclass(frozen=True, slots=True)
class Held:
    """What the image holds of one symbol it places: the variable it is or belongs to, and the
    type its path ends at, which the description is held to."""

    variable: Variable
    """The variable of the image the symbol is, or belongs to."""

    ctype: CType
    """The type the symbol's path ends at: the variable's own for an object, a member's or an
    element's for a path."""

    link: str
    """The variable's symbol, as the image's symbol table names it: the variable's name, but
    where clang renamed it (:attr:`Image.renamed`)."""

    declarations: tuple[Variable, ...] = ()
    """The declarations of the variable other units make without defining it: a consumer's
    ``extern``, as its header spells it (:attr:`Image.declarations`), where it can be of no other
    one of its name (:meth:`Image.may_be_of_another`)."""

    offset: int = 0
    """Where the symbol lies from the variable's own address, in bytes: ``0`` for the variable
    itself, a member's or an element's offset for a path. What an a2l's ``SYMBOL_LINK`` states
    after :attr:`link`; taken from the walk that placed the symbol, never worked out again."""

    bits: int | None = None
    """The width the image gives the bitfield the symbol is, which the description is held to;
    ``None`` for anything else."""


@dataclass(frozen=True, slots=True)
class Placed:
    """Where an image puts each symbol it places, and why it places none of the others."""

    addresses: dict[str, int]
    """Every symbol placed, at its address."""

    reasons: dict[str, str]
    """Every symbol not placed, and why, in one sentence naming the part of it that failed."""

    absent: frozenset[str] = frozenset()
    """The symbols of ``reasons`` whose variable the image does not define: no variable of the
    name, no symbol of it, or a declaration alone, as a header's ``extern`` stays where the
    unit that defines the variable removed it. What a build without a feature looks like; the
    other reasons say the image holds the variable, or something of its name."""

    held: dict[str, Held] = field(default_factory=dict, compare=False)
    """What the image holds of every symbol of ``addresses``, for the comparison with the
    description (:mod:`ddd.agreement`). Left out of an equality: it says what the image states,
    where the rest says where, and ``addresses`` are what a caller compares."""

    masks: dict[str, int] = field(default_factory=dict)
    """Every bitfield placed, with its bits in its word, read as an integer of the word's size
    in the image's byte order. :attr:`addresses` and :attr:`links` give the word."""

    apart: dict[str, tuple[Variable, Apart]] = field(default_factory=dict, compare=False)
    """The variables on whose type the units of the image do not agree, by their names, each with
    the description that stands for it and what the units say. They are here whether or not a symbol
    of theirs is placed, and are left out of an equality as :attr:`held` is."""

    @property
    def links(self) -> dict[str, tuple[str, int]]:
        """Every symbol placed, with the linker symbol it lies in and its offset from it: the
        variable's name as the image's symbol table holds it, and the bytes from that symbol's
        address to the symbol's own. What a map cannot state of a member, and an a2l's
        ``SYMBOL_LINK`` carries."""
        return {symbol: (held.link, held.offset) for symbol, held in self.held.items()}


def addresses_from_image(
    image: Image, symbols: Collection[str], bitfields: Mapping[str, int] | None = None
) -> Placed:
    """Place each symbol in ``image``: an object by its name, a member by its access path.

    The variable is the one of that name with external linkage, since every object a dictionary
    describes is a global: a ``static`` of the name never stands for it, nor does one that a
    library keeps to itself, where the image shows that there is another (:func:`_elsewhere`,
    :func:`_hidden`), and the units that describe one variable at one address, as ``-fcommon``
    makes them, describe one variable.
    Each step of the path sees through typedefs and qualifiers first; ``.member`` adds the
    member's offset within its structure, and ``[index]``, one per dimension, the index times
    the size of the element, in C's row-major order. The type the path ends at comes back with
    the address, in :attr:`Placed.held`, for the caller to hold to the description. Where the
    units give the variable two types, the path is followed in each: a member is placed where the
    ones that have it agree on its place, inside the variable the linker kept, and nowhere
    otherwise (:func:`_spot`).

    ``bitfields`` are the symbols the description states as bitfields, each with the size in
    bytes of its datatype, and are placed after ``symbols``, which are value members. A
    bitfield has no address of its own: it lies in a word of that size, the most aligned window
    of the variable's bytes that holds its bits, which is what a System V or AAPCS compiler
    reads the field through (:func:`_word`). Its entry in :attr:`Placed.addresses` is the
    word's, and its entry in :attr:`Placed.masks` the field's bits in it, counted from the
    least significant bit of the word on a little endian image and from the most significant
    on a big endian one. A bitfield whose variable the image does not define is absent, as a
    value's is.
    """
    from ddd.image_types import Comparison

    named: dict[str, list[Variable]] = {}
    for variable in image.variables:
        named.setdefault(variable.name, []).append(variable)
    declared: dict[str, list[Variable]] = {}
    for variable in image.declarations:
        declared.setdefault(variable.name, []).append(variable)
    addresses: dict[str, int] = {}
    reasons: dict[str, str] = {}
    absent: set[str] = set()
    held: dict[str, Held] = {}
    masks: dict[str, int] = {}
    apart: dict[str, tuple[Variable, Apart]] = {}
    # A variable is looked up once, however many of its members are asked for: what its units say
    # of it is compared member by member there.
    roots: dict[str, _Root | str | _Absent] = {}
    comparison = Comparison(enumerators=False)
    asked = [(symbol, None) for symbol in symbols] + list((bitfields or {}).items())
    for symbol, size in asked:
        found = _ROOT.match(symbol)
        # The symbols of an a2l are those addressed_symbols lists: an object's identifier, or a
        # member's path, which ddd.analysis writes starting with the variable's identifier.
        assert found is not None
        name = found.group()
        if name not in roots:
            roots[name] = _root(
                name, image, named.get(name, ()), declared.get(name, ()), comparison
            )
        root = roots[name]
        if isinstance(root, _Root) and root.apart is not None:
            apart[name] = root.held.variable, root.apart
        placed = _placed(symbol, size, image, root) if isinstance(root, _Root) else root
        if isinstance(placed, tuple):
            addresses[symbol], held[symbol], mask = placed
            if mask is not None:
                masks[symbol] = mask
        elif isinstance(placed, _Absent):
            reasons[symbol] = placed.reason
            absent.add(symbol)
        else:
            reasons[symbol] = placed
    return Placed(addresses, reasons, frozenset(absent), held, masks=masks, apart=apart)


@dataclass(frozen=True, slots=True)
class _Root:
    """The variable a symbol is, or belongs to, where the image places it."""

    address: int
    size: int | None
    """How large the symbol table says the variable is, where the descriptions of it do not agree:
    what lies past that is another one's. None where they agree, or the table does not say."""

    held: Held
    """What the image holds of the variable itself, which each of its members starts from."""

    kinds: tuple[Variable, ...]
    """One description of each type the units give the variable, the one that stands for it
    first: that one alone where they agree."""

    apart: Apart | None
    """What the units say of the variable where they do not agree on its type."""


def _placed(
    symbol: str, size: int | None, image: Image, root: _Root
) -> tuple[int, Held, int | None] | str:
    """The address of ``symbol`` and what the image holds there, with its mask where it is a
    bitfield of ``size`` bytes, or why it gives none."""
    from ddd.elf import core_of, size_of
    from ddd.image_types import counted

    variable = root.held.variable.name
    if symbol == variable:
        return root.address, root.held, None
    spot = _spot(symbol, root)
    if isinstance(spot, str):
        return spot
    if size is None:
        if spot.width is not None:
            return _BITFIELD.format(symbol)
        # What the walk added up is the symbol's offset from the variable: the one it found, not
        # a second look in the image.
        offset = spot.bit // 8
        return root.address + offset, replace(root.held, ctype=spot.ctype, offset=offset), None
    if spot.width is None:
        return (
            f"the image holds '{symbol}' as a value member, where the description states a bitfield"
        )
    bound = root.size or size_of(core_of(spot.by.type))
    # Every step reached a member through a structure, or an element whose size the index step
    # checked, so the size of the variable's type is known where its symbol states none.
    assert bound is not None
    start = _word(spot.bit, spot.width, size, bound)
    if start is None:
        return (
            f"no word of {counted(size, 'byte')} inside '{variable}' holds the bits of '{symbol}'"
        )
    shift = spot.bit - 8 * start
    if image.byte_order == "big":
        shift = 8 * size - spot.width - shift
    held = replace(root.held, ctype=spot.ctype, offset=start, bits=spot.width)
    return root.address + start, held, ((1 << spot.width) - 1) << shift


def _root(
    name: str,
    image: Image,
    named: Sequence[Variable],
    declared: Sequence[Variable],
    comparison: Comparison,
) -> _Root | str | _Absent:
    """The global ``name``, out of the variables ``named`` so and the declarations of it, or why
    the image holds none."""
    from ddd.elf import DECLARED_ONLY, without_address, without_symbol
    from ddd.image_types import described_apart, fullest, globals_of

    if name in image.globals:
        elsewhere = _elsewhere(name, image, named, image.globals[name])
    else:
        elsewhere = _hidden(name, image, named)
    if elsewhere is not None:
        return elsewhere
    external = [variable for variable in named if variable.external]
    if not external:
        if named:
            return (
                f"the image holds '{name}' only as a static, and every object a dictionary "
                "describes is a global"
            )
        missing = f"the image's debug information holds no variable named '{name}'"
        if name in image.symbols:
            return missing + _ending(image)
        return _Absent(missing)
    each_global = globals_of(external)
    located = {
        variable.address: described
        for described in each_global
        for variable in described
        if variable.address is not None
    }
    if not located:
        # A unit compiled with -g and reading the global declares it, where the one defining
        # it, compiled without, describes nothing: the reader keeps the declaration alone.
        if external[0].missing == DECLARED_ONLY and name in image.symbols:
            return f"the image's debug information only declares '{name}'{_ending(image)}"
        reason = without_address(name, external[0].missing)
        # Declared and not defined, with no symbol of the name either: the unit that defines
        # it is not in the image.
        return _Absent(reason) if external[0].missing == DECLARED_ONLY else reason
    address = image.globals.get(name)
    if address not in located:
        if len(each_global) > 1:
            return _several(name, image, each_global)
        (address,) = located
    described = located[address]
    if not image.has_object(name, address):
        return without_symbol(name, address)
    if image.section_of(address) is None:
        return image.unheld(name, address)
    # A description without the address is of a definition that was dropped for the one that has it.
    stands = fullest(sorted(described, key=lambda each: each.address is None))
    variable = stands.at(address)
    kinds = [variable]
    apart = described_apart(described, image, comparison)
    if apart is not None:
        for each in described:
            if all(comparison.of(kind, each) is not None for kind in kinds):
                kinds.append(each)
    of_it = tuple(each for each in declared if not image.may_be_of_another(each))
    held = Held(variable, variable.type, image.symbol_of(name, address), of_it)
    size = None if apart is None else image.symbol_size(name, address)
    return _Root(address, size, held, tuple(kinds), apart)


def _elsewhere(
    name: str, image: Image, named: Sequence[Variable], address: int | None
) -> str | None:
    """Why the global ``name``, which the symbol table has at ``address``, or has as no variable at
    one, is none of the variables ``named`` so; None where a unit describes it there, or no unit
    defines a variable of the name.

    A library may be delivered with its symbols made local (``objcopy --localize-symbol``), so that
    its names clash with nobody's, and its debug information calls its variables globals all the
    same. Only one that the table holds where a unit describes it, or a ``static``, is certainly not
    the global. lld folds a constant into another of its content, and leaves the debug information
    of it as that of a variable it discarded. gcc describes an alias of a variable without saying
    where it is. And a tool that moves an image after the link (``objcopy --change-addresses``)
    moves its symbols alone.
    """
    from ddd.elf import THREAD_LOCAL, without_address

    defined = _defined(named)
    external = [each for each in defined if each.external]
    if not defined or (address is not None and any(each.address == address for each in external)):
        return None
    if address is None:
        if any(each.missing == THREAD_LOCAL for each in external):
            return without_address(name, THREAD_LOCAL)
        where = "which is a function, thread-local or not defined in the image"
        return _only(name, defined, f"the global one, {where}")
    for each in external:
        if each.address is None:
            return (
                f"the image's debug information has no address for the '{name}' of "
                f"'{each.unit}': {each.missing}; the symbol table holds one at {address:#x}"
            )
        if not image.has_object(name, each.address):
            return (
                f"the symbol table holds no object named '{name}' at {each.address:#x}, where "
                f"the debug information of '{each.unit}' puts it; it holds one at {address:#x}"
            )
    there = [each for each in defined if each.address == address]
    if there:
        return (
            f"at {address:#x}, where the symbol table holds the global '{name}', the image's "
            f"debug information describes only the static one of {_units(there)}, and every "
            "object a dictionary describes is a global"
        )
    return _only(name, defined, f"the global one, {_undescribed(name, image, address)}")


def _hidden(name: str, image: Image, named: Sequence[Variable]) -> str | None:
    """Why the object ``name``, of which the symbol table has no global, is none of the variables
    ``named`` so: a hidden symbol of the name that no unit describes may be the program's. None
    where there is none, or no unit defines a variable of the name.

    A compiler makes no ``static`` hidden, so that one was a global of some unit. gold and lld make
    each hidden one of a program local, and a tool may have done it to a library's before the link
    (``objcopy --localize-hidden``): of which of the two it is, nothing says.
    """
    from ddd.image_types import globals_of

    defined = _defined(named)
    external = [each for each in defined if each.external]
    described = {each.address for each in external if each.address is not None}
    hidden = sorted(image.hidden.get(name, frozenset()) - described)
    if not defined or not hidden:
        return None
    if external or len(hidden) > 1:
        return _several(name, image, globals_of(external), hidden)
    return _only(name, defined, f"the hidden one, {_undescribed(name, image, hidden[0])}")


def _several(
    name: str,
    image: Image,
    each_global: Sequence[Sequence[Variable]],
    hidden: Iterable[int] = (),
) -> str:
    """Why the object ``name`` is placed at none of ``each_global``, the globals of the name by what
    the units describe of each, nor where the symbol table has the ``hidden`` ones that no unit
    describes: it does not say which is the program's.

    That a single one has an address says nothing: the linker can leave the debug information of one
    that nothing uses and that it discards, and the one it keeps may be a library's own. Nor is each
    a variable of the program or of a library: one may be a weak definition, or a weak alias, that
    another replaced.
    """
    from ddd.image_types import some

    said = []
    for described in each_global:
        at = next((each.address for each in described if each.address is not None), None)
        if at is None:
            where = f"without an address ({described[0].missing})"
        elif image.has_object(name, at):
            where = f"at {at:#x}"
        else:
            where = f"at {at:#x} (where the symbol table holds none)"
        said.append(f"the one of {_units(described)} {where}")
    said += [f"a hidden one at {at:#x} (which no unit describes)" for at in hidden]
    return (
        f"more than one '{name}' may be the program's, and the symbol table does not say which is: "
        f"{some(said)}"
    )


def _defined(named: Iterable[Variable]) -> list[Variable]:
    """Those of ``named`` that a unit defines, as a variable of C."""
    from ddd.elf import DECLARED_ONLY, OTHER_SCOPE

    return [each for each in named if each.missing not in (DECLARED_ONLY, OTHER_SCOPE)]


def _only(name: str, defined: Iterable[Variable], other: str) -> str:
    """The sentence for the ``other`` variable ``name``, the program's, where the units describe
    none but ``defined``."""
    return (
        f"the image's debug information describes only the '{name}' of {_units(defined)}, and not "
        f"{other}"
    )


def _undescribed(name: str, image: Image, address: int) -> str:
    """Where the symbol table holds a ``name`` that no unit describes, and why none does.

    A label has no size, nor has a name the linker was given for another (``--defsym``): neither is
    of a unit that the debug information left out.
    """
    ending = "" if image.symbol_size(name, address) is None else _ending(image)
    return f"at {address:#x}{ending}"


def _units(variables: Iterable[Variable]) -> str:
    """The units that describe ``variables`` as prose, each once."""
    from ddd.image_types import some_units

    return some_units(list(dict.fromkeys(variable.unit for variable in variables)))


def _ending(image: Image) -> str:
    """Why the symbol table holds a name the debug information does not describe."""
    from ddd.elf import SPLIT, WITHOUT_G

    return SPLIT if image.split_dwarf else WITHOUT_G


@dataclass(frozen=True, slots=True)
class _Spot:
    """Where a path into a variable ends, as one description of the variable has it."""

    by: Variable
    bit: int
    """How far from the variable's own address, in bits."""

    ctype: CType
    width: int | None
    """The width of the bitfield the path ends at; ``None`` for anything else."""

    @property
    def place(self) -> str:
        """In words, which are the same for two that a tool would read at the same place."""
        from ddd.image_types import counted

        if self.width is None:
            return f"at byte {self.bit // 8}"
        return f"as {counted(self.width, 'bit')} at bit {self.bit}"

    @property
    def end(self) -> int:
        """Where it ends, counted as ``bit`` is; a byte after its start, for a type of no stated
        size, which is inside a variable where it starts inside."""
        from ddd.elf import size_of

        return self.bit + (self.width or 8 * (size_of(self.ctype) or 1))


def _word(bit: int, width: int, size: int, bound: int) -> int | None:
    """The byte of the variable that starts the word holding bits ``bit`` to ``bit + width - 1``:
    of the windows of ``size`` bytes inside the ``bound`` bytes of the variable that hold them,
    the most aligned one, ``0`` counting as aligned to ``size``. None where no window holds them."""
    first = max(0, -(-(bit + width) // 8) - size)
    last = min(bit // 8, bound - size)
    if first > last:
        return None
    return max(range(first, last + 1), key=lambda k: size if k == 0 else min(k & -k, size))


def _spot(symbol: str, root: _Root) -> _Spot | str:
    """Where the member ``symbol`` lies in its variable, or why it cannot be said.

    The types that have no such member say nothing of where it lies, and the others have to agree:
    the units share the variable, and no one of them is right about the place because it comes
    first. By one of those it has to end inside the variable the linker kept, which may be shorter
    than another unit has it: what lies past that is the next variable.
    """
    from ddd.image_types import counted, listed

    walked = [_walk(symbol, kind) for kind in root.kinds]
    spots = [reached for reached in walked if not isinstance(reached, str)]
    if not spots:
        return walked[0]
    variable = root.held.variable.name
    units: dict[str, str] = {}
    for spot in spots:
        units.setdefault(spot.place, spot.by.unit)
    if len(units) > 1:
        return (
            f"the units of the image do not agree on where '{symbol}' lies in '{variable}': "
            + listed([f"{place} by '{unit}'" for place, unit in units.items()])
        )
    if root.size is None:
        return spots[0]
    return next((spot for spot in spots if spot.end <= 8 * root.size), None) or (
        f"'{symbol}' reaches past the end of '{variable}', which the symbol table holds as "
        f"{counted(root.size, 'byte')}"
    )


def _walk(symbol: str, variable: Variable) -> _Spot | str:
    """Where the steps of ``symbol`` lead in ``variable``, one description of it, or why they
    lead nowhere. No step leads into a bitfield: where one does, the description states a value
    member in its place."""
    from ddd.elf import UNTYPED, Array, Struct, Unsupported, core_of, size_of

    at, bit = len(variable.name), 0
    ctype: CType = variable.type
    width: int | None = None
    while at < len(symbol):
        step = _STEP.match(symbol, at)
        # ddd.analysis writes a member's path as identifiers joined by dots, an index per
        # dimension after an array of structures (_element_paths), and nothing else.
        assert step is not None
        reached = symbol[:at]
        at = step.end()
        core = core_of(ctype)
        if width is not None:
            return _BITFIELD.format(reached)
        if core == Unsupported(UNTYPED):
            return _UNTYPED.format(reached)
        member, index = step.groups()
        if member is not None:
            if not isinstance(core, Struct):
                return f"'{reached}' is not a structure, so it has no member named '{member}'"
            found = next((entry for entry in core.members if entry.name == member), None)
            if found is None:
                return f"'{reached}' has no member named '{member}' in the image"
            if found.bit_offset is None:
                return _UNKNOWN.format(symbol[:at])
            bit += found.bit_offset
            ctype, width = found.type, found.bit_size
            continue
        position = int(index)
        if not isinstance(core, Array):
            return f"'{reached}' is not an array, so it has no element [{position}]"
        extent, *rest = core.dimensions
        if position >= extent:
            return f"'{reached}' has an extent of {extent}, so it has no element [{position}]"
        element = Array(core.element, tuple(rest)) if rest else core.element
        size = size_of(element)
        if size is None:
            return _UNKNOWN.format(symbol[:at])
        bit += 8 * position * size
        ctype = element
    return _Spot(variable, bit, ctype, width)
