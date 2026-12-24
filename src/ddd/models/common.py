"""Primitive building blocks shared by all DDD contracts.

This module is deliberately free of any output format: a datatype knows how many bytes it
occupies and which values it can hold, not what a c compiler or a calibration tool calls it.
Those mappings belong to the backend that needs them (:mod:`ddd.backends.c.types`,
:mod:`ddd.backends.a2l.types`), and the names c reserves live in :mod:`ddd.models.reserved`.
"""

from __future__ import annotations

import struct
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum, StrEnum, auto
from typing import Annotated, Any, Final

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
)
from pydantic.config import JsonDict

from ddd.names import PLUGIN_NAME_PATTERN


class FileRoot(BaseModel):
    """Base of the seven hand-written file roots, one per top level key a description may have.

    The one thing they share is the ``$schema`` key. Editors use it to bind a json file to
    its schema, and that binding is what turns the published contract into completion,
    hover documentation and as-you-type validation - so the key has to be *allowed*, even
    though ``extra="forbid"`` rightly rejects everything else it does not know. DDD itself
    ignores the value: which schema file a team points at, and where they keep it, is their
    editor setup, not project data.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    schema_reference: str | None = Field(default=None, alias="$schema")
    """Editor binding to a schema written by ``ddd schema -o``; not interpreted by DDD."""


C_IDENTIFIER_PATTERN: Final = r"^[A-Za-z_][A-Za-z0-9_]*$"

IDENTIFIER_MAX_LENGTH: Final = 128
"""Longest identifier DDD accepts.

ASAP2 1.6.1 limits an identifier to 128 characters, and a name DDD cannot put into the a2l
is of no use in a project that generates one.  C compilers are more generous, so this is the
tighter of the two rules.
"""

Identifier = Annotated[
    str,
    StringConstraints(pattern=C_IDENTIFIER_PATTERN, min_length=1, max_length=IDENTIFIER_MAX_LENGTH),
]
"""A string that is usable as a c identifier and as an a2l identifier."""

PluginName = Annotated[str, StringConstraints(pattern=PLUGIN_NAME_PATTERN)]
"""The key of an ``extensions`` block: the name of the plugin that owns it.

The same spelling :mod:`ddd.plugins` holds a plugin's own name to: a key no plugin could be
called is a block no plugin will ever claim, and saying so where it is written beats an
``unknown-extension`` the reader goes looking for a declaration of. A key it refuses is no step of
a pointer either - ``definition.extensions.a.b`` reads as two keys and ``c[1]`` as an index - so
the finding refusing one is located at the ``extensions`` holding it, and names the key in its
message.
"""

EXTENSION_KEYS_SCHEMA: Final[JsonDict] = {"propertyNames": {"pattern": PLUGIN_NAME_PATTERN}}
"""What the published schema says of the keys of an ``extensions`` block.

``patternProperties`` alone only describes the keys it matches and lets any other through, so
a key no plugin could be called, ``Bad-Name``, validated in an editor and was ``schema`` to the
loader. ``propertyNames`` refuses it where the editor shows it.
"""

OBJECT_ID_ALPHABET: Final = "abcdefghjkmnpqrstvwxyz0123456789"
"""The characters an object id is drawn from: lowercase base32 without ``i``, ``l``, ``o``
or ``u``.

Those four are excluded so that an id read off a screen, a printout or a review comment can
be typed back without ambiguity. Lowercase alone rather than both cases, because an id that
differs from another only in case is one somebody will eventually mistype into a duplicate.
"""

OBJECT_ID_LENGTH: Final = 12
"""Twelve characters, about sixty bits: a collision inside one project does not happen, and
``duplicate-id`` catches it if it does."""

OBJECT_ID_PATTERN: Final = rf"^[{OBJECT_ID_ALPHABET}]{{{OBJECT_ID_LENGTH}}}$"

ObjectId = Annotated[str, StringConstraints(pattern=OBJECT_ID_PATTERN)]
"""The identity of a data object, which survives every rename of it.

Constrained rather than free text so that a hand-typed value is refused by the schema, where
an editor reports it as it is typed, rather than by a check that only a run of the tool
reaches. ``ddd id --assign`` is what writes one.
"""


def hash_excluding_mappings(model: BaseModel) -> int:
    """The hash of a frozen model, its mapping fields left out.

    A frozen model hashes by default from all its fields, and a ``dict`` cannot be hashed: an
    ``extensions`` block holds whatever a plugin put there, and a resolved object's
    ``references`` is a mapping too. Leaving them out costs nothing a caller would notice: two
    models equal in every field, mappings included, still hash equal, since equality is finer
    than this - the only thing a hash has to promise.
    """
    return hash((type(model), *(v for v in model.__dict__.values() if not isinstance(v, dict))))


SECTION_NAME_PATTERN: Final = r"^[A-Za-z0-9_.$]+$"
"""What a linker section name is spelled with: ``.calib``, ``.fast_ram``, ``.CRT$XCU``.

Tighter than what a linker accepts, because the name is spliced verbatim into the generated
c - ``__attribute__((section(".calib")))`` - where a quote would end the string literal and
whatever follows would become live code in somebody else's build.
"""

RASTER_NAME_LENGTH: Final = 8
"""Longest raster name: the width of the short name an a2l ``EVENT`` carries.

Not a protocol limit. The protocol layer length-prefixes an event channel name with a byte and
forbids a terminator, so it carries far more than eight. The eight is from the a2l, whose
``EVENT`` block declares ``EVENT_CHANNEL_SHORT_NAME`` as ``char[9]`` - eight characters and a
terminator - beside the ``char[101]`` long name that ``description`` supplies. That is where a
raster name goes once the module level ``DAQ`` block is written. Nothing writes one yet, and
the limit is enforced anyway, so that a rasters file which loads today still loads then - the
reason the cycle rule of :mod:`ddd.models.rasters` is enforced ahead of its use as well.

Counted in characters, which is the same as counting the bytes because
:data:`RASTER_NAME_PATTERN` admits only the printable ASCII ones.
"""

RASTER_NAME_PATTERN: Final = r"^[\x21-\x7e]+$"
"""What a raster name is spelled with: printable ASCII, and no space.

That ``char[9]`` is nine bytes rather than nine characters, so eight letters outside ASCII -
two utf-8 bytes each for a Cyrillic or a Greek name, three for a CJK one - would not fit the
field the length above is there to protect. The rule is on the spelling rather than on the
encoded length so that what the file may say does not depend on how the a2l is encoded.
"""

RasterName = Annotated[
    str,
    StringConstraints(min_length=1, max_length=RASTER_NAME_LENGTH, pattern=RASTER_NAME_PATTERN),
]
"""A measurement raster name, where it is declared and where a definition refers to it.

Here rather than in :mod:`ddd.models.rasters` for the reason :data:`SECTION_NAME_PATTERN` is
here: a reference is held to the spelling of the declaration, and the two saying it in one
place is what keeps them from drifting. Unpatterned, the reference accepted ``""``, which
``unknown-raster`` then answered for - sending the reader to look for a declaration a rasters
file could not have carried.
"""

A2L_FORMAT_PATTERN: Final = r"^%[0-9]*\.[0-9]+$"

A2lFormat = Annotated[str, StringConstraints(pattern=A2L_FORMAT_PATTERN)]
"""An a2l ``FORMAT`` string: ``%`` then the total width, a dot, and the decimal places.

Constrained rather than passed through, because the value is written into a quoted a2l
literal: a quote or a backslash in it would unbalance the string and no calibration tool
would parse the file at all - a whole delivery lost to one typo in one description.

The digits are spelled ``[0-9]`` rather than ``\\d`` because the engine that compiles this
pattern reads ``\\d`` as every decimal digit Unicode has: ``%٣.٢`` in Arabic-Indic
digits was accepted and written into the a2l, where no calibration tool reads it as a format
at all. The same text is published in the schemas, where ``\\d`` is ``[0-9]``, so spelling it
out also makes the two agree.
"""


def within_64_bits(value: Any) -> Any:
    """Refuse a whole number outside 64 bits before the union it guards can try its float arm.

    Sitting ahead of the union rather than left as a bound on the int arm alone: an integer
    just past that bound fails only the int arm, and a union tries every arm in turn, so it
    goes on to the float arm next - which most such values are still small enough to
    survive. Without this check, a value the int arm refused would quietly be accepted a few
    bits later, as a ``float`` rather than the whole number its author wrote. Checking here,
    before either arm runs, closes that gap instead of leaving it to whichever arm happens
    to try the value first. ``bool`` is excluded because ``isinstance(value, int)`` is true
    for it as well, and a plain truth value is never out of range. A float that stands alone,
    with no int arm before it, is guarded the same way (:data:`Real`), and so is a whole number
    of an ``extensions`` block, which no model of DDD reads: the loader asks this of it.
    """
    if (
        isinstance(value, int)
        and not isinstance(value, bool)
        and not (-(2**63) <= value <= 2**64 - 1)
    ):
        msg = "does not fit 64 bits"
        raise ValueError(msg)
    return value


Real = Annotated[float, Field(allow_inf_nan=False), BeforeValidator(within_64_bits)]
"""A finite number, and a whole one written for it held to 64 bits.

Infinity and NaN are refused wherever a number is read. Neither survives the trip to an
output - there is no c literal and no a2l number for them - and NaN is worse than useless
on the way there, because every comparison against it is false: a NaN limit passes every
range check in silence instead of failing one.

A whole number past 64 bits is refused as every integer a description states is
(:func:`within_64_bits`): a float takes one as the float nearest it, so an ``offset`` of
``18446744073709551617`` was read as ``1.8446744073709552e+19``, a number its author did not
write, which the dump and the a2l then carried.
"""


MAX_VALUE_DEPTH: Final = 64
"""How deep a value a description states may nest, counted from the value: each array or object in
it is a level, so ``[[1]]`` is two. An ``init`` is held to it (:data:`~ddd.models.InitValue`), and
so is an ``extensions`` block, which the loader holds to it before any plugin's model reads it.

Sixty-four is at least as deep as the ``init`` of an array of the most dimensions DDD carries
(:data:`~ddd.models.MAX_DIMENSIONS`) is written out in full, one array per dimension, and as deep
as a value ``ddd gui`` writes in an edit (:data:`ddd.gui.depth.MAX_DEPTH`). An ``init`` nested
deeper is refused where it is written, in DDD's sentence, before pydantic validates it: pydantic
validates a value that holds itself as deep as its guard against recursion lets it, which is set
per platform - 99 levels on Windows and 255 elsewhere (``recursion_guard.rs``) - and calls one
deeper a cyclic reference, or in pydantic-core 2.50 a value past its maximum validation depth, at a
pointer as deep as it went. The same file had two answers on two
systems, and neither named its mistake. A test measures the running validator against this bound
on each system the suite runs on.
"""


def nested_deeper_than(value: Any, levels: int) -> bool:
    """Whether ``value`` nests arrays and objects more than ``levels`` deep, counted as
    :data:`MAX_VALUE_DEPTH` counts them.

    Walked with a stack of its own, so that no value is too deep to ask about however far down the
    question looks, and no further down than one level past ``levels``. A level holding nothing
    but numbers and text is looked at in one pass over its kinds rather than item by item, so that
    an ``init`` of ten million numbers costs little more than the kinds of its elements.
    """
    if not isinstance(value, _NESTING):
        return False
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        node, level = stack.pop()
        if level > levels:
            return True
        children = node.values() if isinstance(node, dict) else node
        if any(issubclass(kind, _NESTING) for kind in set(map(type, children))):
            stack.extend((child, level + 1) for child in children if isinstance(child, _NESTING))
    return False


_NESTING: Final = (dict, list, tuple)
"""The kinds of value a level of nesting is: an object, and an array as json reads it or as a
caller writes it."""


Number = Annotated[
    Annotated[int, Field(ge=-(2**63), le=2**64 - 1)] | Real, BeforeValidator(within_64_bits)
]
"""A finite number that keeps whole values exact, bounded to what 64 bits can hold.

``int`` first on purpose: the range of a 64 bit datatype does not survive a float, and a
limit rendered as 18446744073709551616 - one more than uint64 can hold - is a value the
calibration tool would refuse. Bounded for the same reason every other integer a
description states is bounded: no datatype DDD offers holds more than 64 bits, so a whole
number past that is refused here, at the key that states it, rather than overflowing an
arithmetic comparison several passes downstream. Not ``strict``: whether a quoted or
fractional spelling should also be refused here is a separate question, left for its own
change.
"""


StatedNumber = Annotated[
    Annotated[int, Field(strict=True, ge=-(2**63), le=2**64 - 1)]
    | Annotated[Real, Field(strict=True)],
    BeforeValidator(within_64_bits),
]
"""A :data:`Number` that nothing but a number spells: ``"0"`` and ``true`` are refused, where a
:data:`Number` reads them as 0 and 1.

What the points of a table hold. Nothing downstream could tell such a point from one somebody
meant, a table being a list of numbers and nothing else.
"""


FLOAT32_MAX: Final = 3.4028234663852886e38
FLOAT64_MAX: Final = 1.7976931348623157e308


@dataclass(frozen=True, slots=True)
class DatatypeInfo:
    """Format independent properties of a base datatype."""

    size: int
    is_float: bool
    is_signed: bool
    raw_min: float
    raw_max: float


class Datatype(StrEnum):
    """The base datatypes DDD can allocate storage for."""

    BOOLEAN = "boolean"
    """A truth value.

    Spelled ``boolean`` rather than ``bool`` because this module names datatypes without
    reference to any output format: ``bool`` is what c calls it, and the c backend is where
    that spelling belongs.
    """

    UINT8 = "uint8"
    SINT8 = "sint8"
    UINT16 = "uint16"
    SINT16 = "sint16"
    UINT32 = "uint32"
    SINT32 = "sint32"
    UINT64 = "uint64"
    SINT64 = "sint64"
    FLOAT32 = "float32"
    FLOAT64 = "float64"

    @property
    def info(self) -> DatatypeInfo:
        return _DATATYPE_INFO[self]

    @property
    def size(self) -> int:
        """Size of one element in bytes."""
        return self.info.size

    @property
    def is_float(self) -> bool:
        return self.info.is_float

    @property
    def is_integer(self) -> bool:
        return not self.info.is_float and self is not Datatype.BOOLEAN

    @property
    def raw_min(self) -> float:
        """Smallest value representable in the raw (implementation) domain."""
        return self.info.raw_min

    @property
    def raw_max(self) -> float:
        """Largest value representable in the raw (implementation) domain."""
        return self.info.raw_max

    def rounds_to_zero(self, value: float | int | bool) -> bool:
        """Whether this storage turns a value that is not zero into zero.

        :attr:`raw_min` and :attr:`raw_max` bound the magnitude a datatype can hold from
        above; a floating point one is bounded from below as well, and nothing above says so.
        ``float32`` runs out at about 1.4e-45 - the smallest subnormal - so ``1e-50`` is a
        value inside the stated range that the storage has no bits for, and the generated c
        carries it as ``1e-50F``, which a compiler rejects rather than silently zeroes:
        ``floating constant truncated to zero``. An integer datatype answers ``False`` here
        whatever it is handed, because a whole number outside its range is out of range and
        is reported as that.

        Asked of the packed bytes rather than of a threshold, because the threshold is the
        rounding rule as much as the format: the magnitude exactly half way to the smallest
        subnormal rounds to zero too, ties going to the even significand. ``float64`` answers
        ``False`` for every value that is not zero, because a python float is one.
        """
        if value == 0 or not self.info.is_float:
            return False
        packed = "<f" if self.size == 4 else "<d"
        return bool(struct.unpack(packed, struct.pack(packed, value))[0] == 0.0)

    @property
    def schema_description(self) -> str:
        """One line of hover documentation for the published json schema.

        Derived from the table below rather than written out under each member, because what
        an author needs to know about ``uint16`` is exactly what the table already states -
        how much storage it costs and which values fit in it. A docstring repeating that
        would be a second copy of eleven ranges, and the copy that goes wrong is the one
        somebody reads.
        """
        info = self.info
        storage = f"{info.size} byte{'' if info.size == 1 else 's'}"
        if self is Datatype.BOOLEAN:
            return f"A truth value, 0 or 1; {storage} of storage."
        if info.is_float:
            precision = "single" if info.size == 4 else "double"
            return (
                f"IEEE 754 {precision} precision floating point; {storage} of storage, "
                f"magnitude up to {format_number(info.raw_max)}."
            )
        sign = "Signed" if info.is_signed else "Unsigned"
        return (
            f"{sign} integer; {storage} of storage, "
            f"{format_number(info.raw_min)} to {format_number(info.raw_max)}."
        )


_DATATYPE_INFO: Final[dict[Datatype, DatatypeInfo]] = {
    Datatype.BOOLEAN: DatatypeInfo(1, False, False, 0, 1),
    Datatype.UINT8: DatatypeInfo(1, False, False, 0, 255),
    Datatype.SINT8: DatatypeInfo(1, False, True, -128, 127),
    Datatype.UINT16: DatatypeInfo(2, False, False, 0, 65535),
    Datatype.SINT16: DatatypeInfo(2, False, True, -32768, 32767),
    Datatype.UINT32: DatatypeInfo(4, False, False, 0, 4294967295),
    Datatype.SINT32: DatatypeInfo(4, False, True, -2147483648, 2147483647),
    Datatype.UINT64: DatatypeInfo(8, False, False, 0, 18446744073709551615),
    Datatype.SINT64: DatatypeInfo(8, False, True, -9223372036854775808, 9223372036854775807),
    Datatype.FLOAT32: DatatypeInfo(4, True, True, -FLOAT32_MAX, FLOAT32_MAX),
    Datatype.FLOAT64: DatatypeInfo(8, True, True, -FLOAT64_MAX, FLOAT64_MAX),
}


class InitProblem(Enum):
    """A way a value can be wrong for the storage it is written into (:func:`init_problem`).

    In the order they are asked: a value is wrong in the first of them that holds of it, and in
    that one alone."""

    TRUTH_VALUE = auto()
    """``true`` or ``false`` written for a number. A ``boolean`` holds a truth value and every
    other datatype a number, which a truth value is not, whatever count it stands for."""

    FRACTION = auto()
    """A number written with a fraction where the storage holds whole counts: ``2.5`` on a
    ``uint8``, and ``1.0`` too, which is spelled as a fraction, and either on a ``boolean``, whose
    counts are 0 and 1. It is not weighed against the range as well: it is wrong about the
    datatype, not about what the datatype can reach."""

    OUT_OF_RANGE = auto()
    """Below the storage's :attr:`~Datatype.raw_min` or above its :attr:`~Datatype.raw_max`."""

    ROUNDS_TO_ZERO = auto()
    """Inside a float's range and too small for it, so that what it stores is zero
    (:meth:`Datatype.rounds_to_zero`), which is not the value written."""


def init_problem(value: float | int | bool, datatype: Datatype) -> InitProblem | None:
    """Which way ``value`` is wrong for the storage ``datatype`` gives it, or ``None`` where that
    storage holds it as it is written.

    A ``boolean`` holds a truth value as it is spelled: ``true``, ``false``, ``1`` or ``0``, a
    whole number and not a float, ``1.0`` being a number written as a fraction, which a truth
    value is not, as ``1.0`` on a ``uint8`` is no integer. Every other datatype holds a number of
    its range, a whole one where it is an integer, and one a float stores as itself, not as zero.

    The one reading of what a storage holds. ``ddd check`` sorts the values of an ``init`` by it -
    ``init-invalid`` refuses the ones it finds wrong, and ``init-outside-limits`` weighs only the
    others - and ``ddd gui``'s values grid refuses a value it is asked to write by it, so that a
    value the grid writes is one the check reads back. What each of them says of a way is its own.

    The loader's bound of 64 bits on a whole number (:func:`within_64_bits`) is not one of the
    ways: it holds of every number a description states, before any storage is known, and a float
    holds a whole number past it as the float nearest it, which is how the grid writes one.
    """
    info = datatype.info
    if isinstance(value, bool):
        return None if datatype is Datatype.BOOLEAN else InitProblem.TRUTH_VALUE
    if isinstance(value, float) and not info.is_float:
        return InitProblem.FRACTION
    if not info.raw_min <= value <= info.raw_max:
        return InitProblem.OUT_OF_RANGE
    if datatype.rounds_to_zero(value):
        return InitProblem.ROUNDS_TO_ZERO
    return None


def first_fall(points: Sequence[float | int | bool]) -> int | None:
    """The index of the first of ``points`` that is not above the one before it - below it or
    equal to it - or ``None`` where each is above the one before it: where points first fail to
    rise strictly.

    The rule the points of an axis are held to, weighed raw, as they are written and read.
    ``ddd check`` reports the points of an axis by it (``init-invalid``), and ``ddd gui``'s values
    grid keeps the points of an axis rising by it, refusing in the check's own sentence a change
    that would leave them not rising where they rose before it.
    """
    return next((at for at in range(1, len(points)) if not points[at - 1] < points[at]), None)


_BASE_DATATYPE_NAMES: Final = frozenset(member.value for member in Datatype)


def _in_either_case(name: str) -> str:
    """One datatype name spelled so that a pattern matches it whatever case it is written in.

    ``uint16`` becomes ``[Uu][Ii][Nn][Tt]16``. Written out as character classes rather than
    asked for with a flag, because a json schema pattern carries no flags and the inline form
    ``(?i:...)`` is recent enough that an editor's regular expression engine may not have it.
    """
    return "".join(f"[{letter.upper()}{letter}]" if letter.isalpha() else letter for letter in name)


TYPE_NAME_PATTERN: Final = (
    rf"^(?!(?:{'|'.join(_in_either_case(name) for name in sorted(_BASE_DATATYPE_NAMES))})$)"
    r"[A-Za-z_][A-Za-z0-9_]*$"
)
"""The rule for a declared type's name as a regular expression, for the published schema.

Spelled twice, in two dialects, because the two consumers cannot share one: json schema
patterns are ECMA-262, where a negative lookahead is ordinary, and the validator pydantic
compiles has none. So the rule is enforced in python and *published* as this pattern, which an
editor applies as the file is typed - which is the whole point of having it. Both spellings
ignore case, the pattern by writing each letter as a two-letter class, so that a schema bound
in an editor refuses exactly what the loader refuses and ``UINT16`` is underlined as it is
typed rather than accepted and then rejected by ``ddd check``.
"""


def _not_a_base_datatype(value: str) -> str:
    """Refuse a declared type named after a base datatype, in any case.

    ``typename`` and ``datatype`` are separate keys, so the tool would not be confused - but a
    reader would: a type called ``uint16``, or ``UINT16``, wears the name of storage it is
    not, and every declaration naming it reads like a typo. Anything else is a legal name;
    what a project *should* call its types belongs to the project.
    """
    if value.lower() in _BASE_DATATYPE_NAMES:
        msg = (
            f"'{value}' spells a base datatype; a declared type carries a name of its own, so "
            f"that reading a declaration tells the two apart"
        )
        raise ValueError(msg)
    return value


TypeName = Annotated[
    str,
    StringConstraints(pattern=C_IDENTIFIER_PATTERN, min_length=1, max_length=IDENTIFIER_MAX_LENGTH),
    AfterValidator(_not_a_base_datatype),
    Field(json_schema_extra={"pattern": TYPE_NAME_PATTERN}),
]
"""The name of a type the project declares, as written where something refers to it.

The rule lives in python rather than in the constraint so that it survives being taken apart: a
tool that rebuilds one field on its own - the api documentation generator does exactly that -
gets a model it can still build, and the published pattern goes along for the ride.
"""


def format_number(value: float | int) -> str:
    """Render a number in the shortest form that round-trips.

    Used wherever a number reaches a human or a text format, so that ``0.25`` does not
    turn into ``0.25000000000000001``.
    """
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if value == 0:  # also normalises -0.0
        return "0"
    if value.is_integer() and abs(value) < 1e16:
        return str(int(value))
    return repr(value)
