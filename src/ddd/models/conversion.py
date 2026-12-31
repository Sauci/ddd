"""Conversions between the raw (implementation) and the physical value of a data object.

The five variants form a tagged union discriminated on ``kind``, and each one answers two
questions: ``to_physical``, the physical value a raw value stands for, and ``describe``, a
short phrase naming the rule. A table alone may answer the first with ``None``: it gives no
reading to a raw value its points do not cover. They share no base class, because the variants
are pydantic models whose only shared state is their tag: inheritance would put a ``kind``
field where each variant needs its own literal.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from fractions import Fraction
from math import isclose, isfinite, ulp
from operator import itemgetter
from typing import Annotated, Any, Final, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from ddd.models.common import (
    C_IDENTIFIER_PATTERN,
    IDENTIFIER_MAX_LENGTH,
    Datatype,
    Identifier,
    Real,
    StatedNumber,
    first_fall,
    format_number,
)
from ddd.models.refusals import RefusedAtError


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)


ENUMERATOR_VALUE_MIN: Final = -(2**63)
ENUMERATOR_VALUE_MAX: Final = 2**64 - 1
"""What an enumerator's value is bounded to: what 64 bits hold, signed or unsigned.

Named rather than written twice because the mapping shorthand publishes its own value
schema (:func:`_publish_mapping_form`), and a bound the two forms disagreed about would be
exactly the drift that finding was about.
"""


class Enumerator(_Frozen):
    """One named value of an enum conversion, and what that value means."""

    name: Identifier
    """C identifier of the enumerator; enumerators of all enums share one c namespace."""

    value: Annotated[int, Field(strict=True, ge=ENUMERATOR_VALUE_MIN, le=ENUMERATOR_VALUE_MAX)]
    """The raw value; two enumerators of one enum sharing one is reported as a warning.

    ``enum-duplicate-value``, a warning rather than a refusal, because it is legal c and
    occasionally meant as an alias - but the a2l table then offers a calibration tool two
    names for one reading.

    Bounded to what 64 bits can hold - no datatype DDD offers stores more - so a value no
    storage could ever represent is refused here rather than overflowing a comparison once
    it is checked against the c ``int`` every enumerator has to fit, or against the
    datatype carrying it.

    A whole number written without a decimal point: ``4``, not ``4.0``, which the published
    schema accepts and the loader refuses.
    """

    description: str = ""
    """What the value means; documentation, not interface."""


class IdentityConversion(_Frozen):
    """``physical == raw``; stated like any other conversion, ``{}`` its shortest spelling.

    Not a default: a definition naming storage by ``datatype`` states this one where raw and
    physical are the same number, so that the claim is written down rather than left to
    silence.
    """

    kind: Literal["identity"] = "identity"
    """The tag of this kind, which may be left out: an empty block is the identity."""

    def to_physical(self, raw: float) -> float:
        return raw

    def describe(self) -> str:
        return "identity"


class LinearConversion(_Frozen):
    """``physical = raw * factor + offset``, the scaling of a fixed point value."""

    kind: Literal["linear"] = "linear"
    """The tag of this kind, which may be left out: a block stating ``factor`` or ``offset``
    is linear."""

    factor: Real = 1.0
    """Scaling; must not be zero, or nothing could be converted back."""

    offset: Real = 0.0
    """What raw zero stands for, in the physical unit."""

    @field_validator("factor")
    @classmethod
    def _factor_not_zero(cls, factor: float) -> float:
        if factor == 0.0:
            msg = "factor must not be zero"
            raise ValueError(msg)
        return factor

    def to_physical(self, raw: float) -> float:
        return raw * self.factor + self.offset

    def describe(self) -> str:
        return f"linear(factor={format_number(self.factor)}, offset={format_number(self.offset)})"


def _publish_mapping_form(schema: dict[str, Any]) -> None:
    """Let the schema accept the mapping ``_expand_mapping`` turns into the list.

    The list is what the model holds, so it is what pydantic publishes; the shorthand is what
    the loader accepts, so an editor validating a file has to accept it as well.

    With the rules each half of an entry is held to, which the list form publishes through
    :class:`Enumerator` and this one used to leave out: a key is a c identifier and a value
    is a number 64 bits hold, so ``{"1bad": 0}`` and a value past the bound were accepted by
    an editor bound to the schema and refused by ``ddd check``.
    """
    listed = {key: schema.pop(key) for key in ("type", "items", "minItems") if key in schema}
    schema["anyOf"] = [
        listed,
        {
            "type": "object",
            "propertyNames": {
                "pattern": C_IDENTIFIER_PATTERN,
                "minLength": 1,
                "maxLength": IDENTIFIER_MAX_LENGTH,
            },
            "additionalProperties": {
                "type": "integer",
                "minimum": ENUMERATOR_VALUE_MIN,
                "maximum": ENUMERATOR_VALUE_MAX,
            },
            "minProperties": 1,
            "description": 'The enumerators as a ``{"NAME": value}`` mapping.',
        },
    ]


class EnumConversion(_Frozen):
    """A verbal conversion table; the raw value *is* the physical value.

    Accepts both the explicit form::

        {"kind": "enum", "name": "StateA",
         "enumerators": [{"name": "STATE_OFF", "value": 0}]}

    and the mapping shorthand::

        {"kind": "enum", "name": "StateA", "enumerators": {"STATE_OFF": 0}}
    """

    kind: Literal["enum"] = "enum"
    """The tag of this kind, which may be left out: a block stating ``enumerators`` or a
    ``name`` is an enum."""

    name: Identifier
    """C identifier of the generated ``typedef enum``; shared enums must agree everywhere."""

    enumerators: Annotated[
        tuple[Enumerator, ...], Field(min_length=1, json_schema_extra=_publish_mapping_form)
    ]
    """The named values, either as objects or as a ``{"NAME": value}`` mapping.

    Two of them may not carry the same name, which the mapping form cannot express twice and
    the list form can: the generated enumeration would not compile, and a calibration tool
    reading the generated table of labels would have two answers for one. Two names sharing a
    *value* is a different matter - it is the C idiom for an alias, reported as
    ``enum-duplicate-value`` rather than refused.
    """

    @model_validator(mode="before")
    @classmethod
    def _expand_mapping(cls, data: Any) -> Any:
        if isinstance(data, dict):
            enumerators = data.get("enumerators")
            if isinstance(enumerators, dict):
                data = dict(data)
                data["enumerators"] = [
                    {"name": name, "value": value} for name, value in enumerators.items()
                ]
        return data

    @field_validator("enumerators")
    @classmethod
    def _unique_names(cls, enumerators: tuple[Enumerator, ...]) -> tuple[Enumerator, ...]:
        seen: set[str] = set()
        for index, enumerator in enumerate(enumerators):
            if enumerator.name in seen:
                msg = f"duplicate enumerator name '{enumerator.name}'"
                raise RefusedAtError(msg, index, "name")
            seen.add(enumerator.name)
        return enumerators

    @property
    def values(self) -> tuple[int, ...]:
        return tuple(enumerator.value for enumerator in self.enumerators)

    def spell_enumerators(self, entries: Iterable[Enumerator] | None = None) -> str:
        """``NAME=value`` pairs in written order: every enumerator, or the ones handed in.

        The one spelling of the three findings that quote enumerators - ``enum-conflict``
        inside a project, the delivery comparison across two, and the ``init-invalid`` that
        names the enumerators outside a datatype, which passes the subset - so that a reader
        meets the same list wherever an enumeration is quoted.
        """
        listed = self.enumerators if entries is None else entries
        return ", ".join(f"{entry.name}={entry.value}" for entry in listed)

    def to_physical(self, raw: float) -> float:
        return raw

    def describe(self) -> str:
        return f"enum({self.name})"


class StringConversion(_Frozen):
    """Bytes read as text: each element of the array holds one character code.

    Stated on a ``uint8`` or ``sint8`` array of one dimension; the rules sit beside the
    datatype because the same pair is written in three places. ``kind`` is required here,
    unlike on the other kinds: a string has no key of its own to be inferred from, and ``{}``
    is the identity.

    The two mappings are the identity on one byte, so that the derived limits of a string
    are the raw range of its datatype - which is what the a2l record states - and nothing
    that ranges a conversion has to know that a string exists. A byte has no reading of its
    own, so no reading is produced for it, as for the identity.
    """

    kind: Literal["string"]
    """The tag of this kind, which is required: a string has no key of its own to be
    recognised by, so nothing else would tell it from the identity."""

    def to_physical(self, raw: float) -> float:
        return raw

    def describe(self) -> str:
        return "string"


MAX_TABLE_POINTS: Final = 65535
"""How many points a table may hold: what the count at the head of the a2l's table, a whole number
of two bytes, can say. A table DDD cannot put into the a2l is of no use to a project that generates
one, as an identifier longer than :data:`IDENTIFIER_MAX_LENGTH` is not."""

type TablePoint = Annotated[
    tuple[StatedNumber, StatedNumber],
    Field(description="A raw value, and the physical value it stands for: ``[1024, 25]``."),
]
"""One point of a table: a raw value, and the physical value it stands for."""


def _raw_values_rise(points: tuple[TablePoint, ...]) -> tuple[TablePoint, ...]:
    """Refuse points whose raw values do not each lie above the one before, naming the first."""
    raws = [raw for raw, _ in points]
    fall = first_fall(raws)
    if fall is not None:
        msg = (
            f"the raw values of a conversion table must rise strictly: "
            f"[{fall - 1}] is {format_number(raws[fall - 1])} "
            f"and [{fall}] is {format_number(raws[fall])}"
        )
        raise ValueError(msg)
    return points


class TableConversion(_Frozen):
    """Raw values listed beside the physical ones they stand for.

    For a curve no factor and offset describe, a thermistor's or a flow sensor's::

        {"interpolate": true, "points": [[0, -40], [1024, 25], [2048, 60]]}

    An enum lists raw values as well, but names them and leaves raw equal to physical. A table
    gives numbers in a unit, which a calibration tool plots, limits and, where the table
    interpolates, reads between the points.
    """

    kind: Literal["table"] = "table"
    """The tag of this kind, which may be left out: a block stating ``points`` or ``interpolate``
    is a table."""

    interpolate: Annotated[bool, Field(strict=True)]
    """Whether a raw value between two points reads as the value of the line through them.

    ``true`` for a curve sampled at its points, which takes two points at least. ``false`` where
    the raw values listed are the only ones that mean anything, which takes an integer datatype,
    as an enum does. Required, since a table says neither by itself.
    """

    points: Annotated[
        tuple[TablePoint, ...],
        Field(min_length=1, max_length=MAX_TABLE_POINTS),
        AfterValidator(_raw_values_rise),
    ]
    """The points of the table, each a raw value and the physical value it stands for.

    The raw values rise strictly from one point to the next, and each fits the storage
    (``init-invalid``). The least and the greatest physical value are the limits of an object
    that states none. A calibration tool turns a value entered for a parameter, a value block, an
    axis, a curve or a map back into a raw one, so the physical values of such an object's table
    rise or fall throughout, or, where the table does not interpolate, differ from each other
    (``table-not-invertible``).
    """

    default: StatedNumber | None = None
    """The physical value a calibration tool shows for a raw value the table does not cover: one
    outside its points or, where the table does not interpolate, one that is no point.

    Only shown, never written, so the limits leave it out. Omitted, such a raw value has no
    reading.
    """

    @model_validator(mode="after")
    def _two_points_to_read_between(self) -> TableConversion:
        if self.interpolate and len(self.points) < 2:
            msg = "a conversion table that interpolates needs at least two points"
            raise RefusedAtError(msg, "points")
        return self

    def covers(self, raw: float) -> bool:
        """Whether the points give ``raw`` a reading of its own, where the ``default`` stands in
        for one: from the first point to the last where the table interpolates, and otherwise at
        a point alone."""
        if self.interpolate:
            return self.points[0][0] <= raw <= self.points[-1][0]
        at = bisect_left(self.points, raw, key=itemgetter(0))
        return at < len(self.points) and self.points[at][0] == raw

    def to_physical(self, raw: float) -> float | None:
        """The physical value of ``raw``: by the points where they cover it, else the ``default``,
        else none."""
        if not self.covers(raw):
            return self.default
        above = bisect_right(self.points, raw, key=itemgetter(0))
        below = self.points[above - 1]
        return below[1] if below[0] == raw else _on_the_line(below, self.points[above], raw)

    def ambiguous_points(self) -> tuple[int, int] | None:
        """Two points that keep a physical value from naming one raw value, or ``None`` where every
        physical value the table reads comes from one raw value alone.

        The first two that do, in the order of the points: neighbours where the table
        interpolates, whose physical values are equal or run the other way than those before
        them, and otherwise any two that state one physical value.
        """
        outputs = [physical for _, physical in self.points]
        if not self.interpolate:
            stated: dict[float, int] = {}
            for at, physical in enumerate(outputs):
                if physical in stated:
                    return stated[physical], at
                stated[physical] = at
            return None
        rises = outputs[0] < outputs[1]
        for at in range(1, len(outputs)):
            before, here = outputs[at - 1], outputs[at]
            if before == here or (before < here) is not rises:
                return at - 1, at
        return None

    def describe(self) -> str:
        """The table in a length that does not grow with it, each key as the file spells it."""
        count = f"{len(self.points)} point{'' if len(self.points) == 1 else 's'}"
        interpolate = "true" if self.interpolate else "false"
        default = "" if self.default is None else f", default={format_number(self.default)}"
        return f"table({count}, interpolate={interpolate}{default})"


def _on_the_line(below: TablePoint, above: TablePoint, raw: float) -> float:
    """The physical value ``raw``, between two points, has on the line through them.

    Worked out exactly on the numbers as they are written, and rounded once. In floats the line
    from ``[0, -0.1]`` to ``[8, 0.7]`` reads -1.3877787807814457e-17 at 1, where it crosses zero: a
    limit of 0 would report it, and no tolerance taken of the reading absorbs such a tail.
    """
    raw_below, low, raw_above, high, at = (_as_a_ratio(n) for n in (*below, *above, raw))
    return float(low + (at - raw_below) * (high - low) / (raw_above - raw_below))


def _as_a_ratio(number: float) -> Fraction:
    """``number`` exactly: a float as the decimal it is written as, ``0.1`` a tenth and not the
    binary fraction nearest it."""
    return Fraction(repr(number)) if isinstance(number, float) else Fraction(number)


def _infer_kind(data: Any) -> Any:
    """Allow ``kind`` to be omitted when the shape of the object is unambiguous."""
    if isinstance(data, dict) and "kind" not in data:
        data = dict(data)
        if "points" in data or "interpolate" in data:
            data["kind"] = "table"
        elif "enumerators" in data or "name" in data:
            data["kind"] = "enum"
        elif "factor" in data or "offset" in data:
            data["kind"] = "linear"
        else:
            data["kind"] = "identity"
    return data


Conversion = Annotated[
    IdentityConversion | LinearConversion | EnumConversion | StringConversion | TableConversion,
    Field(discriminator="kind"),
    BeforeValidator(_infer_kind),
]
"""Raw to physical conversion; ``kind`` may be omitted when the shape is unambiguous, which
a string never is."""


def conversion_identity(conversion: Conversion) -> object:
    """What two spellings of one conversion have to agree on to be the same conversion.

    An enumerator's ``description`` is documentation, not interface: the two spellings the
    file format offers - the mapping shorthand and the list of objects - cannot even carry
    the same text, and two conversions differing only in it mean the same mapping. The
    ordered name and value pairs do count, exactly as ``enum-conflict`` counts them, and so
    does every number of a table, by its value: ``60`` and ``60.0`` are one point, as python
    compares them. Everything else compares as written, because ``linear`` with factor 1 is
    deliberately not the identity. This is what a delivery comparison compares and what
    ``enum-conflict`` holds two declarations of one enum to; the in-project interface table
    narrows an enum to its name instead (:func:`conversion_interface_value`), the enumerators
    being ``enum-conflict``'s there.
    """
    if isinstance(conversion, EnumConversion):
        return (
            "enum",
            conversion.name,
            tuple((entry.name, entry.value) for entry in conversion.enumerators),
        )
    if isinstance(conversion, TableConversion):
        return ("table", conversion.interpolate, conversion.default, conversion.points)
    return conversion.model_dump(mode="json")


def conversion_interface_value(conversion: Conversion) -> object:
    """What two declarations of one object, within a project, have to agree on about a conversion.

    Every kind but an enum is compared in full, by :func:`conversion_identity` - kind and
    parameters both, completed the way the models complete them: ``{"factor": 2}``
    and ``{"kind": "linear", "factor": 2, "offset": 0}`` agree. An enum narrows to its name
    alone: the enumerators, descriptions included, are ``enum-conflict``'s to agree on, and
    folding them in here as well would turn one mistake into two findings - the second of
    which cannot even say what it means, because a definition explains itself by calling
    :meth:`EnumConversion.describe`, which names the enum and nothing else, so a reordered or
    revalued enumerator used to print identical text on both sides of the mismatch.

    Used by :func:`ddd.analysis._conversion_value` for ``definition-mismatch``, and by
    :mod:`ddd.variable_keys` to decide which declarations of a variable already agree about a
    conversion before the panel of ``ddd gui`` offers to settle it - the checker and the panel
    must not disagree about what counts as one conversion.
    """
    if isinstance(conversion, EnumConversion):
        return ("enum", conversion.name)
    return conversion_identity(conversion)


SIGNIFICANT_DIGITS: Final = 12
"""How many digits of a computed physical value are the value rather than the arithmetic.

A decimal factor has no exact binary float, so the product of a raw end and a factor carries a
tail that belongs to the arithmetic and not to the number anybody wrote: 255 counts of 0.03
compute as ``7.6499999999999995``, and 32767 of 0.1 as ``3276.7000000000003``. Twelve digits
erase that tail while a genuinely long value still shows itself as approximate - the width
:func:`raw_reading` has always spelled a reading at, used here so that a limit and a reading
of the same raw count are the same number."""


def round_physical(value: float) -> float:
    """One computed physical value, with the tail of the arithmetic taken off it.

    A whole number passes through untouched, because there is no tail to take off one and
    making it a float would cost digits rather than save them: the identity hands back the raw
    count it was given, and the largest ``uint64`` count is exact as an ``int`` and wrong by
    one as a ``float``. Only a linear conversion and the line between two points of a table
    compute a value, and both answer a float, so everything this has to round arrives as one.

    Infinities and NaN pass through as well: ``f"{inf:.12g}"`` is ``inf``, which reads back as
    itself, so the callers that ask whether a derived range stayed finite still get an answer.
    """
    if isinstance(value, int):
        return value
    return float(f"{value:.{SIGNIFICANT_DIGITS}g}")


RELATIVE_TOLERANCE: Final = 10.0 ** (1 - SIGNIFICANT_DIGITS)
"""How close two physical values have to be before the difference is the arithmetic's: 1e-11 of
the larger, which one unit in its twelfth significant digit never exceeds.

At least twice the gap between an end whose digits run past :data:`SIGNIFICANT_DIGITS`, which
this version keeps whole (:func:`_derived_end`), and the same end as a dictionary archived
before holds it, rounded to the nearest twelve digit decimal, half a unit of that digit away at
most: such a baseline still compares clean. Decision 8.3 has an end round outward, a unit at
most; this version keeps it whole (R84). The tail of the arithmetic and the float a decimal
literal parses to are far less. Narrow enough that a limit narrowed by 9.3e-10 of it, a
``uint32``'s top of 4294967295 lowered to 4294967291, or by 5e-10, a ``float64``'s 1000000
lowered to 999999.9995, is a different number, which neither was at the 1e-9 this was."""


def is_below(value: float, limit: float, *, scale: float = 0.0) -> bool:
    """Whether ``value`` is under ``limit`` by more than the arithmetic could account for.

    The one tolerance the tool weighs a derived limit with, in the two places that weigh one:
    :mod:`ddd.analysis`, deciding whether stated limits exceed what a datatype and conversion
    can represent, and :mod:`ddd.compare`, deciding whether a candidate narrowed them. Each
    compares a number somebody wrote against a number a conversion computed, and computing it
    goes through a float: ``7.65`` typed by hand is not bit for bit the ``7.65`` that 255
    counts of 0.03 produce, however each of them is rounded. A relative tolerance is what makes
    the two the same number, and having one spelling of it is what keeps the check that reports
    narrowing and the check that reports an impossible limit from disagreeing about which
    computed values are equal. An integer's raw end under the identity computed nothing, and nor
    did an enumeration's span or a table's, and the analysis holds a limit to them exactly.
    :func:`reads_outside` takes the same tolerance of the magnitudes that produce an init's
    reading, which a sum that cancels needs.

    ``scale`` is the largest term of the sum a conversion computes one of the two numbers as,
    whether it computed that number or somebody stated it (:func:`largest_term`), which the
    tolerance is taken of as well as of the two: a sum that cancels keeps the rounding of its
    terms, which a tolerance taken of the sum, near zero, absorbs none of.
    ``limits-out-of-range`` gives a derived end's, :func:`reads_outside` an init reading's, and
    a comparison of two deliveries the larger of the two ends' it weighs, stated or derived.
    """
    return value < limit and not isclose(
        value, limit, rel_tol=RELATIVE_TOLERANCE, abs_tol=RELATIVE_TOLERANCE * scale
    )


def is_above(value: float, limit: float, *, scale: float = 0.0) -> bool:
    """Whether ``value`` is over ``limit`` by more than the arithmetic could account for, the
    tolerance taken of ``scale`` as well, as :func:`is_below` takes it."""
    return value > limit and not isclose(
        value, limit, rel_tol=RELATIVE_TOLERANCE, abs_tol=RELATIVE_TOLERANCE * scale
    )


def largest_term(conversion: Conversion, value: float) -> float:
    """The magnitude of the largest term of the sum ``conversion`` computes ``value`` as: under a
    linear conversion the count times the factor, which is ``value`` less the offset, or the
    offset; under any other, which sums nothing, ``value`` itself.

    A table between two points is no sum either: its line is worked out exactly and rounded
    once (:meth:`TableConversion.to_physical`), which leaves no tail.

    What a tolerance taken of ``value`` alone misses where the sum cancels (:func:`is_below`):
    ``sint8`` under factor 0.7 and offset -88.9 derives a top of ``-1.4210854715202004e-14``, the
    tail of terms near 88.9, and 3 counts under factor 0.7 and offset -2.1 read
    ``-4.440892098500626e-16``. Taken of the largest term, the tolerance stays under one raw step,
    the factor, while the count, the value and the offset, each in steps of the factor, stay under
    1e11 in magnitude, and spans a whole step past that.
    """
    if isinstance(conversion, LinearConversion):
        return max(abs(value - conversion.offset), abs(conversion.offset))
    return abs(value)


def reads_outside(conversion: Conversion, raw: float, low: float, high: float) -> bool:
    """Whether the reading of the raw value ``raw`` lies outside ``low .. high`` by more than the
    arithmetic that produced it could account for: what ``init-outside-limits`` asks of an init.

    Weighed by :func:`is_below` and :func:`is_above`, with :data:`RELATIVE_TOLERANCE` taken of
    the magnitudes that produce the reading - the count times the factor, the offset - and of the
    limit, not of the reading alone (:func:`largest_term`), as ``limits-out-of-range`` weighs a
    derived end. A reading that cancels is why: 3 counts of 0.7 less 2.1 compute
    ``-4.440892098500626e-16``, the tail of terms near 2.1, and a tolerance taken of a sum near
    zero absorbs none of it, so a reading exactly on a limit of 0 was reported for rounding. A
    reading that is a whole number - an integer's count under the identity or an enumeration,
    which nothing computed - is compared exactly, as ``limits-out-of-range`` compares a whole
    end; a value the identity reads as written is weighed on its own magnitude and the limit's,
    nothing larger being in play.

    A reading that is not finite is outside, every limit being finite: a count whose product
    with the factor runs past the largest float reads as infinity, which a conversion with
    derived limits that are not finite comes to once limits are stated beside it
    (:func:`derived_range_is_finite`). No infinity is close to a finite number, however wide the
    tolerance taken of the product, which is infinite as well (:func:`math.isclose`).

    A raw value a table does not cover is outside no range, whatever ``default`` stands in for
    its reading: the check says of it that the table does not cover it, which is what is wrong.
    """
    reading = conversion.to_physical(raw)
    if reading is None or (isinstance(conversion, TableConversion) and not conversion.covers(raw)):
        return False
    if isinstance(reading, int):
        return reading < low or reading > high
    scale = largest_term(conversion, reading)
    return is_below(reading, low, scale=scale) or is_above(reading, high, scale=scale)


TAIL_ULPS: Final = 4
"""How many units in the last place the tail of the arithmetic can come to: a factor that is not
exact, a product and a sum each round, and none of the three adds more than one or two."""


def _derived_end(value: float) -> float:
    """One end of a derived range: the number its raw count reads as, or its short decimal.

    Twelve digits take the tail of the arithmetic off an end - 255 counts of 0.03 are 7.65, and
    the tail is within :data:`TAIL_ULPS` units in the last place of that. That reading is kept
    as the short decimal it is, so the end may be taken *inward* of the float by up to that
    many units: 32767 counts of 0.1 state ``3276.7`` where the product is
    ``3276.7000000000003``. It is the tolerance :func:`is_above` already grants, and the number
    anybody who wrote the factor expects. An end whose true digits run past twelve is not a
    tail: the largest ``uint64`` count under a factor of 1 is 18446744073709551616 as a float,
    and twelve digits state it 9.6e6 short, so a tool holding data to the range it reads
    refuses the description's own largest value. Such an end is kept as the float it is, which
    the file writes in the shortest form that reads back as itself and which never passes the
    largest value the type holds, as a rounding up of ``FLT_MAX`` or ``DBL_MAX`` would.
    """
    if isinstance(value, int) or not isfinite(value):
        return value
    nearest = float(f"{value:.{SIGNIFICANT_DIGITS}g}")
    return nearest if abs(value - nearest) <= TAIL_ULPS * ulp(value) else value


def physical_range(conversion: Conversion, raw_min: float, raw_max: float) -> tuple[float, float]:
    """The physical range a raw range covers, in the order a reader expects.

    Takes the raw ends rather than a datatype, because they do not always come from one: a
    bitfield's ends come from its width, and offering a two bit field over the whole range of
    the ``uint16`` carrying it would be an invitation to enter a value it cannot hold.

    The range is written into the A2L and into the dumped dictionary, where a calibration tool
    enforces it and an engineer reads it, so it holds every raw count's physical value: the tail
    of the arithmetic comes off a short decimal, as it always did -
    ``uint8`` under ``{"factor": 0.03}`` states ``7.65``, not ``7.6499999999999995`` - and an
    end that really has more digits keeps them (:func:`_derived_end`). The identity states the
    raw ends themselves, which are kept as they are: ``float32`` stops at ``FLT_MAX``. An enum
    and a table state the least and the greatest of the values they list, whatever the raw ends
    are; a table's as they are written, its ``default`` left out, which is shown for a raw value
    and never written for one.
    """
    if isinstance(conversion, EnumConversion):
        values = conversion.values
        return float(min(values)), float(max(values))
    if isinstance(conversion, TableConversion):
        outputs = [physical for _, physical in conversion.points]
        return min(outputs), max(outputs)
    low = _derived_end(conversion.to_physical(raw_min))
    high = _derived_end(conversion.to_physical(raw_max))
    return (low, high) if low <= high else (high, low)


def conversion_range(conversion: Conversion, datatype: Datatype) -> tuple[float, float]:
    """The physical range covered by the full raw range of ``datatype``."""
    return physical_range(conversion, datatype.raw_min, datatype.raw_max)


def derived_range_is_finite(conversion: Conversion, raw_min: float, raw_max: float) -> bool:
    """Whether the physical range of that raw range under that conversion stays finite.

    ``float64`` under a factor of 1.8 runs past the largest float there is. Limits of infinity
    are not a range the dictionary, the a2l or a calibration tool can carry, so the analysis
    refuses the pair where it is written - ``schema``, which no severity turns down - and so does
    whatever writes one (:func:`ddd.models.definition_problem`), unless the place writing it
    states limits: those are what the object resolves to, and the derived ones reach nothing.
    """
    low, high = physical_range(conversion, raw_min, raw_max)
    return isfinite(low) and isfinite(high)


def infinite_limits_message(datatype: Datatype) -> str:
    """One spelling for the three places a datatype and conversion pair can be written - a
    declaration, a scalar type, a member of a structure - and for whatever says it beforehand.

    It names the remedy, since there is one: limits stated beside the pair are what the object
    resolves to, and take it (:func:`derived_range_is_finite`)."""
    return (
        f"the limits derived from '{datatype.value}' and this conversion are not finite; "
        f"state finite limits beside it"
    )


def raw_reading(conversion: Conversion, raw: float, unit: str = "") -> str | None:
    """What one raw value reads as, or ``None`` where the raw value already says it.

    The forward direction only, which is always defined: every raw value has exactly one
    physical image under a linear conversion, while most physical values are the image of no
    raw count at all. Under the identity the physical value *is* the raw one, and an enum
    names only the values of its table - both answer ``None`` rather than repeat the number
    they were given. A table of points reads a raw value it covers by its points and any other
    by its ``default``, and answers ``None`` where it states none, there being nothing to say.
    The unit rides along on a linear reading, and on a table's, because the physical value is
    the one it belongs to; an enumerator name carries no unit.

    The reading is rounded the way a derived limit is, to :data:`SIGNIFICANT_DIGITS` digits.
    A decimal factor has no exact binary float, so 3 raw counts of 0.1 compute as
    0.30000000000000004 - an artifact of the arithmetic, not part of the reading. Twelve
    digits erase it while a genuinely long value still shows itself as approximate.

    It is said with the words that lead to it from the raw value: a number or a name after an
    ``=``, ``= 40 degC`` or ``= STATE_OK``. A count whose product with the factor runs past the
    largest float, which a ``float64`` under a factor above 1 holds where limits are stated
    beside the pair, reads as no number, and is said in words: ``which reads past the largest
    float``, or ``which reads below the lowest float`` on the other side, where python's ``inf``
    was. The ``init-outside-limits`` finding, ``ddd list``'s init column and the editor's hover
    each put it after the raw value as it comes.
    """
    if isinstance(conversion, LinearConversion | TableConversion):
        reading = conversion.to_physical(raw)
        if reading is None:
            return None
        if not isfinite(reading):
            side = "past the largest" if reading > 0 else "below the lowest"
            return f"which reads {side} float"
        return f"= {format_number(round_physical(reading))} {unit}".rstrip()
    if isinstance(conversion, EnumConversion):
        named = next((item.name for item in conversion.enumerators if item.value == raw), None)
        return None if named is None else f"= {named}"
    return None
