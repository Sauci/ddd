"""The data objects a component can declare: measurements and calibration data."""

from __future__ import annotations

import math
from collections.abc import Callable, Container, Iterable, Mapping
from enum import StrEnum
from typing import Annotated, Any, Final, Literal, cast, get_args

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from ddd.models.common import (
    EXTENSION_KEYS_SCHEMA,
    MAX_VALUE_DEPTH,
    SECTION_NAME_PATTERN,
    A2lFormat,
    Datatype,
    Identifier,
    Number,
    ObjectId,
    PluginName,
    RasterName,
    Real,
    TypeName,
    format_number,
    hash_excluding_mappings,
    nested_deeper_than,
    within_64_bits,
)
from ddd.models.conversion import (
    Conversion,
    EnumConversion,
    StringConversion,
    TableConversion,
    conversion_range,
    derived_range_is_finite,
    infinite_limits_message,
)
from ddd.models.refusals import RefusedAtError, refusals

type InitScalar = (
    Annotated[int, Field(strict=True, ge=-(2**63), le=2**64 - 1)]
    | Annotated[bool, Field(strict=True)]
    | Annotated[Real, Field(strict=True)]
)
"""One raw number of an init: exact for whole values, and bounded to what 64 bits can hold.

Every arm is strict, so each spelling stays what it was written as. Strictness is about the
spelling and not about the arm: a whole number keeps matching the integer arm wherever it is
written, including on a float object, and a json ``true`` keeps matching the boolean one.
What it refuses is text - ``"1"``, ``" 1 "``, ``"1_0"``, ``"1e2"``, and the words ``"on"``,
``"off"``, ``"yes"`` and ``"true"`` that a lax boolean arm reads as truth values. Without it,
this union is reached one level inside a list, where no ``str`` arm stands in front of it to
claim a quoted value, and pydantic's lax pass parsed all of them into numbers: the file then
said something its author did not write, and ``["on", "off"]`` on a ``uint8[2]`` reached the
generated c as ``{ 1U, 0U }``.
"""

type InitElement = Annotated[InitScalar | tuple[InitElement, ...], BeforeValidator(within_64_bits)]
"""What a list init holds: numbers, or lists of them, never text.

Text is the whole init or nothing - a string object's init is its text, and no other object
has a use for characters inside a list of numbers - so a string nested in a list is refused
here, by the contract, exactly as it was before strings existed.
"""


def _within_depth(value: Any) -> Any:
    """Refuse an ``init`` nested deeper than :data:`~ddd.models.common.MAX_VALUE_DEPTH`, before
    the union it guards recurses into it: in DDD's sentence, at the ``init``, where pydantic's
    guard against recursion stopped at a depth of its own and called the value a cyclic
    reference."""
    if nested_deeper_than(value, MAX_VALUE_DEPTH):
        msg = (
            f"an init is nested at most {MAX_VALUE_DEPTH} levels deep, one array for each "
            f"dimension, and a shape states at most {MAX_DIMENSIONS} of them; this one is "
            f"nested deeper"
        )
        raise ValueError(msg)
    return value


type InitValue = Annotated[
    InitScalar | str | tuple[InitElement, ...],
    BeforeValidator(within_64_bits),
    BeforeValidator(_within_depth),
]
"""A scalar, or a (nested) sequence of scalars matching the shape of the object.

The integer arm is bounded to what 64 bits can hold, the same bound every other integer a
description states carries: no datatype DDD offers stores more, so a value past that is
refused here rather than compared against a raw range it could never fit once the object's
own datatype is known - by :func:`~ddd.models.common.within_64_bits`, before any arm is tried,
so that it is told it does not fit 64 bits whatever the object's datatype. The order of the arms
decides nothing a reader is told: each arm takes a value of its own kind alone, a json ``true``
the boolean's and a ``1`` the integer's, and a value no arm takes is told what each arm takes
(:func:`ddd.models.refusals.said`).

The ``str`` arm is for a string object, whose init is its text; the analysis refuses it on
any other object (``init-invalid``), because only there is the conversion known - a
declaration naming a scalar type learns its conversion from the type. A quoted number
``"12"`` is text here, refused where a number was meant, because the ``str`` arm claims it
before any other arm is asked to coerce it. That is this level's answer only: one level
down there is no ``str`` arm, which is why every arm of :data:`InitScalar` is strict. Only
the whole init may be text: a list holds numbers, see ``InitElement``.
"""

type Shape = tuple[int, ...]
"""A fully numeric array shape, as the analysis resolves it."""

Dimension = Annotated[int, Field(strict=True, ge=1, le=2**64 - 1)] | Identifier
"""One array dimension as a definition writes it: a number, or the name of a constant.

An integer of at least 1, or the name of a constant the project declares.  Strict on the
integer side so that the two spellings stay two: without it, a quoted
``"8"`` - which is neither a number nor an identifier - would be quietly read as the number,
and the file would say something its author did not write.  At most what 64 bits can hold,
because no datatype DDD offers counts higher, and an array that size would exhaust any real
target's memory long before it exhausted this bound.
"""

type WrittenShape = tuple[int | str, ...]
"""An array shape as it is written: each dimension a number or the name of a constant."""

type TypeConversions = Callable[[str], Conversion | None]
"""What a project says of the types a declaration may name: the conversion the scalar type of
that name fixes, or ``None`` for a name that is no scalar type the project declares.

A definition does not hold it - the type is somebody else's entry - so whatever asks a question
of a definition that names one (:func:`definition_problem`) is handed this, by whoever has the
project in front of it."""

MAX_ELEMENTS: Final = 10_000_000
"""How many elements one array holds, a structure member's as well as a declaration's.

A shape is not a number DDD can hold at arm's length, although an array of values is one
record and one ``MATRIX_DIM`` however long it is: the c backend broadcasts a scalar ``init``
into one literal per element, and every element of an array of structures is spread out into
leaves of its own. An array of a billion is a run that writes no file and reports no finding for as
long as anybody cares to wait, so the shape is refused where it is written instead. The limit
sits well past any array a description means to state, and already past what a build would
enjoy - ten million literals is a generated file no compiler is happy with - because a shape
larger than this is a constant that resolved to the wrong number rather than storage anybody
planned. A member's shape is held to it over the member alone: a variable of its structure is
weighed by its own shape, and in the leaves it contributes.
"""

MAX_DIMENSIONS: Final = 64
"""How many dimensions one shape states, a structure member's as well as a declaration's.

Nothing about the storage: sixty-four dimensions of one element each are one element, so
:data:`MAX_ELEMENTS` never sees them. What the number bounds is the descent - the walks that
expand a shape take one call per dimension, so a scalar ``init`` over a few hundred of them
ended ``ddd generate c`` in python's ``RecursionError``, a traceback where the conventions
ask for a finding. The same limit the analysis puts on a chain of structures, for the same
reason, and as far past any array a description means to state: the a2l already says out loud
that it carries three.
"""


def dimensions_problem(named: str, shape: WrittenShape) -> str | None:
    """Why a shape states more dimensions than DDD carries, or ``None`` where it does not.

    Said of the shape as it is written - a name counts as one dimension, whatever it comes to -
    so that it is the definition's to say, before anything is known of the project. ``named`` is
    how the sentence names the array: ``'V'`` for a declaration, ``member 'm' of structure 'T'``
    for a structure member, whose shape is held to the same caps.
    """
    if len(shape) <= MAX_DIMENSIONS:
        return None
    return f"{named} has {len(shape)} dimensions; DDD carries at most {MAX_DIMENSIONS}"


def elements_problem(named: str, elements: int) -> str | None:
    """Why an array of that many elements is more than DDD carries, or ``None`` where it is
    not: one spelling for a shape the definition spells in numbers and one the analysis has
    resolved, of a declaration or of a member, ``named`` as :func:`dimensions_problem` names
    it."""
    if elements <= MAX_ELEMENTS:
        return None
    return f"{named} has {elements} elements; DDD carries at most {MAX_ELEMENTS}"


def written_elements_problem(named: str, shape: WrittenShape) -> str | None:
    """Why the elements a shape is written to hold are more than DDD carries, each constant it
    names counted as one, or ``None`` where they are not.

    A constant that dimensions anything is a whole number of at least 1, so it can only multiply
    what the numbers of a shape come to: a shape whose numbers alone pass the cap is past it
    whatever the constant is, and is the definition's to refuse before the project says what the
    constant is. A shape of numbers alone is said in :func:`elements_problem`'s sentence, and one
    naming a constant in a sentence of the least it comes to, ``named`` as
    :func:`dimensions_problem` names it.
    """
    numbers = [dimension for dimension in shape if isinstance(dimension, int)]
    elements = math.prod(numbers)
    if len(numbers) == len(shape):
        return elements_problem(named, elements)
    if elements <= MAX_ELEMENTS:
        return None
    return (
        f"{named} has at least {elements} elements, each constant of its shape counted as one; "
        f"DDD carries at most {MAX_ELEMENTS}"
    )


class ObjectKind(StrEnum):
    """What sort of data object a definition describes."""

    MEASUREMENT = "measurement"
    """An online value the software writes; a calibration tool measures it and may write it."""

    PARAMETER = "parameter"
    """A single calibratable constant."""

    VALUE_BLOCK = "value_block"
    """An array of calibratable constants."""

    CURVE = "curve"
    """A one dimensional calibratable table over one axis."""

    MAP = "map"
    """A two dimensional calibratable table over two axes."""

    AXIS = "axis"
    """Shared axis points a curve or map is interpolated over."""

    @property
    def is_calibration(self) -> bool:
        """Everything but a measurement is calibration data and therefore ``const``."""
        return self is not ObjectKind.MEASUREMENT


class PointCounts(StrEnum):
    """Where an interpolation object stores its number of axis points, if anywhere."""

    NONE = "none"
    """Nowhere: the object is its data and nothing else. What every project had before."""

    LEADING = "leading"
    """Ahead of the data, in the object's own datatype: x first, then y for a map.

    What firmware whose interpolation routines learn a table's shape from the table itself
    stores, and what ASAP2 describes by placing each axis's point count ahead of a curve or
    map's values, or ahead of a shared axis's own points. An enumeration rather than a flag
    so that another placement the format allows can join it without renaming the key.
    """


COUNTED_KINDS: Final = frozenset({ObjectKind.AXIS, ObjectKind.CURVE, ObjectKind.MAP})
"""The kinds a point count describes: the ones with axis points."""


def stored_counts[T](kind: ObjectKind, shape: tuple[T, ...]) -> tuple[T, ...]:
    """The counts a counted object stores, in storage order, taken from its own shape.

    Generic over the element so the same rule answers the numbers and the spellings: a map
    is declared ``[y][x]`` and stores x first, so its counts are its shape reversed; an axis
    and a curve have one dimension, which reversing leaves alone. Empty for every other kind.
    """
    return tuple(reversed(shape)) if kind in COUNTED_KINDS else ()


class _Frozen(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        use_attribute_docstrings=True,
    )


class Limits(_Frozen):
    """Physical lower/upper limit of a data object."""

    min: Number
    """Smallest physical value the object may take."""

    max: Number
    """Largest physical value the object may take; at least ``min``."""

    @model_validator(mode="after")
    def _ordered(self) -> Limits:
        if self.min > self.max:
            msg = f"min ({format_number(self.min)}) is greater than max ({format_number(self.max)})"
            raise ValueError(msg)
        return self

    def as_tuple(self) -> tuple[float, float]:
        return (self.min, self.max)


class A2lObjectOptions(_Frozen):
    """What a declaration asks of the a2l, read by the checks as well as by the a2l backend.

    Nothing here changes the generated c or the meaning of the object; a project that
    generates no a2l can leave the whole block out.
    """

    export: bool | None = None
    """Whether the object belongs in the a2l file; omitted, it does.

    The one a2l option any component may state, not only the producer. Which signals a
    calibration engineer needs to see is not a property of whoever happens to write the
    variable: a component reading a value from a library it does not own has as good a claim
    to measuring it.

    Stated by several, the answer is yes if any of them says so, and an object nobody
    mentions is exported: see "Who asks for an export" on the definition page.
    """

    format: A2lFormat | None = None
    """a2l ``FORMAT`` string, e.g. ``"%8.3"``: total width, then decimal places.

    Refused beside a ``string`` conversion, which has no decimals to display.
    """

    display_identifier: Identifier | None = None
    """Alternative name shown by the calibration tool."""

    @property
    def exported(self) -> bool:
        """Whether the object reaches the a2l, with an unstated ``export`` read as yes.

        The tri-state belongs to the *authored* side, where "not stated" is what lets several
        components be asked - see :func:`resolve_export`. Everything downstream wants a plain
        answer, and reading ``None`` as ``False`` is the wrong one: a dictionary that omits the
        a2l block altogether is a perfectly good dictionary, and one a generator DDD does not
        ship is allowed to hand over. It used to export such an object and has to keep doing so.
        """
        return self.export is not False

    @property
    def effective(self) -> tuple[bool, str | None, str | None]:
        """The a2l entry as it will actually be, for comparing two of them."""
        return (self.exported, self.format, self.display_identifier)


A2L_PATH_PATTERN = (
    r"^[A-Za-z_][A-Za-z0-9_]*(?:\[[0-9]+\])*(?:\.[A-Za-z_][A-Za-z0-9_]*(?:\[[0-9]+\])*)*$"
)
"""Identifiers joined by dots, each with the indices of its element: ``V[1].J.b``, as a leaf's
own path is written. One plain identifier is such a path too."""


class LeafA2lOptions(A2lObjectOptions):
    """The ``a2l`` block a leaf is published under, which the analysis resolves.

    The block a member states, with ``export`` folded over the variable and every member above
    the leaf, ``format`` the innermost stated one, and ``display_identifier`` a path where a
    member above the leaf states one: that member's identifier stands for its own segment of
    the leaf's path, so ``V[1].j.b`` with ``j`` displayed ``J`` is ``V[1].J.b``. The block a
    project writes keeps one plain identifier; this one is written by the analysis alone.
    """

    display_identifier: Annotated[str, StringConstraints(pattern=A2L_PATH_PATTERN)] | None = None
    """The name the calibration tool shows the leaf under: the member's own identifier, or the
    path a member above composes; nothing where neither states one.

    Not held to a length. The a2l's checks hold what reaches the file, and a leaf of a variable
    kept out of it is composed all the same, so a dictionary can carry a path past
    ``MAX_IDENT`` or a part past ``MAX_PARTIAL_IDENT`` that nothing reported, and has to read
    back."""


MEANING_KEYS: Final = ("unit", "conversion", "limits")
"""What says how a raw number is read: the keys a scalar type exists to fix once.

Written directly on the thing that has them, or fixed by a named type - never both. Which of
the two an author picks is a matter of whether the answer is shared: a unit written on one
member of one structure says it once, and a ``Speed_t`` says it for every component that names
it. The rule against restating is what keeps "where is this object's unit written down" a
question with one answer.
"""

FIXED_BY_A_TYPE: Final = ("datatype", *MEANING_KEYS)
"""What a scalar type states once, for every declaration naming it.

:data:`MEANING_KEYS` and the storage they sit on. A named type is the whole answer to what a
number is and what it means, which is why a declaration that names one states none of these -
so anything asking what a declaration says about one of these keys has to ask the type, and
anything offering to write one beside a ``typename`` is offering a file the loader refuses.
"""

STORAGE_NAMES: Final = ("datatype", "typename")
"""The two ways a definition may name its storage, of which it states exactly one.

Named here because :func:`check_storage_named_once` is a rule about the pair rather than about
either key, and a caller working out which of the two a definition used - to keep from taking it
away, or from adding the other beside it - is asking about the pair too.
"""


def stated_keys(definition: BaseModel) -> frozenset[str]:
    """The keys ``definition`` states: those its file writes, less the ones it writes ``null``.

    ``null`` counts as not written, whichever key it is, but ``model_fields_set`` holds a key
    written so like any other. Read off that set, a ``conversion`` written ``null`` beside a
    ``typename`` restated what the type fixes.
    """
    written = definition.model_fields_set
    return frozenset(key for key in written if getattr(definition, key) is not None)


def refuse_restating(typename: str, stated: Container[str]) -> None:
    """Refuse stating what a named type already fixes; an error rather than an override.

    The same rule wherever a type can be named - on a declaration and on a structure member
    alike - because the confusion it prevents is the same one. An override rule would make the
    answer to "where is this unit written down" be "in one of two places, and you have to know
    which of them wins".

    Only the meaning keys are refused here. The rest of the difference between a scalar type and
    a structure - a structure has no room for a unit at all - needs to know which kind of type
    the name refers to, and that is a check rather than a contract rule.

    One sentence for all of them, at the first it names.
    """
    restated = [key for key in MEANING_KEYS if key in stated]
    if restated:
        listed = ", ".join(f"'{key}'" for key in restated)
        msg = (
            f"'{typename}' is a declared type and already fixes what this value means, so "
            f"{listed} may not be stated here as well"
        )
        raise RefusedAtError(msg, restated[0])


def refuse_listed_values_on_non_integer(
    datatype: Datatype | None, conversion: Conversion | None
) -> None:
    """Refuse a conversion that reads only the raw values it lists on storage that cannot hold
    one exactly: an enum, and a table that does not interpolate.

    The same rule wherever a ``datatype`` and a ``conversion`` are stated side by side - on a
    definition, on a structure member and on a scalar type - shared the way
    :func:`refuse_restating` is, because letting one of the three accept what the others
    refuse would make the verdict depend on where the same pair happens to be written.
    ``boolean`` does not count as an integer datatype: an enumerator is an exact integer,
    which a float cannot promise to hold and a truth value has no room for, and so is a point
    nothing is read around.
    """
    if not isinstance(datatype, Datatype) or datatype.is_integer:
        return
    if isinstance(conversion, EnumConversion):
        listing = f"enum conversion '{conversion.name}'"
    elif isinstance(conversion, TableConversion) and not conversion.interpolate:
        listing = "a conversion table without interpolation"
    else:
        return
    msg = f"{listing} requires an integer datatype, got '{datatype.value}'"
    raise RefusedAtError(msg, "datatype")


STRING_DATATYPES: Final = frozenset({Datatype.UINT8, Datatype.SINT8})
"""What a string may be stored in: one byte per character, of either signedness.

Vector's checker accepts an unsigned or a signed byte record layout for an ASCII string and
nothing else, and c lets a string literal initialise an array of either character type.
"""

STRING_OBJECT_KINDS: Final = frozenset({ObjectKind.MEASUREMENT, ObjectKind.VALUE_BLOCK})
"""The kinds a string may be: the two that state their own dimensions.

A ``parameter`` has no dimensions to hold characters in, and an ``axis``, a ``curve`` and a
``map`` are tables of numbers.
"""


def refuse_string_misuse(
    datatype: Datatype | None,
    conversion: Conversion | None,
    *,
    unit: str,
    limits: Limits | None,
    display_format: str | None,
) -> None:
    """Refuse what a string cannot sit on or carry, wherever a datatype and a conversion meet.

    Shared between a definition, a structure member and a scalar type the way
    :func:`refuse_listed_values_on_non_integer` is, so that the verdict cannot depend on where the
    same pair happens to be written. The shape rule is not here: what "one dimension" is
    spelled as differs between a definition and a member, and a scalar type has no shape,
    so each states it in its own words - :func:`check_string_shape` for a definition.

    Text has no unit, no physical range and no display format, which is why all three are
    refused rather than ignored: a unit would reach the a2l as the unit of a method that
    cannot exist, limits would offer a calibration tool a range over character codes, and
    a format would claim decimals of a string.
    """
    if not isinstance(conversion, StringConversion):
        return
    if isinstance(datatype, Datatype) and datatype not in STRING_DATATYPES:
        msg = f"a string conversion needs a byte datatype, uint8 or sint8, got '{datatype.value}'"
        raise RefusedAtError(msg, "datatype")
    if unit:
        msg = f"a string has no unit, got '{unit}'"
        raise RefusedAtError(msg, "unit")
    if limits is not None:
        msg = "a string has no limits; its range is the byte range of its datatype"
        raise RefusedAtError(msg, "limits")
    if display_format is not None:
        msg = f"a string has no display format, got a2l.format '{display_format}'"
        raise RefusedAtError(msg, "a2l", "format")


def check_string_shape(kind: ObjectKind, shape: WrittenShape | None) -> None:
    """Refuse a string that is not a one dimensional measurement or value block.

    A function raising ``ValueError`` rather than a validator, because the rule is answered
    twice: by the contract for a definition that states the conversion itself, and by the
    analysis for a declaration naming a scalar type that carries it, once the type is known.
    A second dimension would be an array of strings, which the a2l format cannot describe -
    Vector's generator splits one into single string objects for that reason - and an array
    of structures with a string member is how DDD writes it.
    """
    if kind not in STRING_OBJECT_KINDS:
        msg = (
            f"a string is a one dimensional array of bytes, which a '{kind.value}' is not; "
            f"declare it as a 'measurement' or a 'value_block'"
        )
        raise RefusedAtError(msg, "kind")
    # Only a curve or a map has no shape of its own, and the kind check above refused both.
    assert shape is not None
    if len(shape) != 1:
        spelled = "none" if not shape else str(len(shape))
        msg = (
            f"a string states exactly one dimension, its length in bytes, got {spelled}; an "
            f"array of strings is written as an array of structures with a string member"
        )
        raise RefusedAtError(msg, "dimensions")


def check_storage_named_once(datatype: Datatype | None, typename: str | None) -> None:
    """Refuse a definition that names its storage twice, or not at all.

    The same rule wherever storage is named - on a definition and on a structure member
    alike - shared the way :func:`refuse_restating` is: two keys stating one storage leaves
    a reader guessing which of them counts, and neither stating it leaves nothing to
    allocate.

    Told at the ``datatype`` either way: beside a ``typename`` it restates what the type fixes, as
    a ``unit`` there does, and where neither is stated it is the one most definitions need.
    """
    if (datatype is None) == (typename is None):
        msg = (
            "storage is named exactly once: 'datatype' for a base datatype, 'typename' "
            "for a type the project declares"
        )
        raise RefusedAtError(msg, "datatype")


def check_conversion_stated(datatype: Datatype | None, conversion: Conversion | None) -> None:
    """Refuse base storage that states no conversion; the identity is an answer, not a default.

    The same rule wherever a base ``datatype`` is stated - on a definition and on a structure
    member alike - because the forgotten scaling it prevents is the same one: a fixed point
    value silently displayed as raw counts, with nothing looking broken.
    """
    if datatype is not None and conversion is None:
        msg = (
            "a 'datatype' comes with a 'conversion': the identity "
            '({"kind": "identity"}) is an answer to state, not a default to fall into'
        )
        raise RefusedAtError(msg, "conversion")


def storage_keys(stated: Container[str]) -> tuple[frozenset[str], frozenset[str]]:
    """What a definition stating these keys may not be left without, and may not be given.

    The two rules above, read forwards: :func:`check_storage_named_once` says a definition names
    its storage exactly once, so the key it used may not be taken away and the other one may not
    be added beside it; :func:`check_conversion_stated` says a base ``datatype`` comes with its
    ``conversion``, so that one goes with it.

    Read forwards because the callers are not the loader: a panel offering values for a key, and
    the decision behind a quick fix, each have to know which changes would write a file the
    loader then refuses - before writing it, and without a model to validate. Derived from the
    same two rules rather than restated beside them, so a change to either reaches all three.
    """
    if "typename" in stated:
        return frozenset({"typename"}), frozenset({"datatype"})
    if "datatype" in stated:
        return frozenset({"datatype", "conversion"}), frozenset({"typename"})
    # A definition naming no storage at all does not load, so there is nothing to keep and
    # nothing that would be a second naming.
    return frozenset(), frozenset()


def resolve_export(stated: Iterable[bool | None]) -> bool:
    """Whether an object reaches the a2l, given what every component said about it.

    Anyone may ask for it and nobody may veto, which is the safe direction rather than the
    tidy one: an object in the a2l that nobody looks at costs a longer file, while one missing
    from it costs somebody a measurement they cannot take and a delivery to wait for.

    Order independent on purpose. Two consumers can then never conflict, so there is no
    finding to invent for a disagreement between them and no dependence on which components a
    given image happens to link.
    """
    values = [value for value in stated if value is not None]
    # Nothing stated at all is the default, which is to export.
    return any(values) if values else True


class DataObject(_Frozen):
    """Attributes shared by every kind of data object."""

    name: Identifier
    """C identifier of the object; also its name in the a2l."""

    id: ObjectId | None = None
    """Identity of this object, which survives its name.

    Written by the component that produces the object and by nothing else: a consumer stating
    one is refused as ``consumer-identity``, on the reasoning that makes ``section`` and
    ``init`` producer keys. It links this object to itself in an earlier delivery, so that
    ``ddd compare`` reports a rename as a rename rather than as a removal and an unrelated
    addition, and so that a name freed by a rename cannot be quietly claimed by something
    else.

    Nothing inside a project reads it: the producer and its consumers go on binding by name,
    and the generated c and a2l never mention it. Optional, so that a project adopts it one
    component at a time; ``missing-id`` says where it has not.
    """

    extensions: dict[PluginName, dict[str, Any]] = Field(
        default_factory=dict, json_schema_extra=EXTENSION_KEYS_SCHEMA
    )
    """Blocks owned by the project's plugins, keyed by plugin name.

    ``{"layout": {"key": 12, "version": 3}}``: what a plugin the project names needs to know
    about this object and DDD does not. Each block is validated against the model of the
    plugin that owns it and carried into the dictionary in resolved form; a block naming no
    loaded plugin is ``unknown-extension``. Only the producing declaration states one - a
    consumer stating one is ``consumer-extension``, on the reasoning that makes ``section``
    and ``id`` producer keys: a block says what the object *is*.
    """

    datatype: Datatype | None = None
    """Storage of one element, one of the eleven base datatypes.

    Exactly one of ``datatype`` and ``typename`` is stated. Two keys rather than one union,
    so that the published schema says ``datatype`` is one of eleven values - an editor
    completes and documents exactly them, and a mistyped one is refused as it is typed - and
    so that a declaration tells its reader at a glance whether storage is base or declared.
    """

    typename: TypeName | None = None
    """Name of a type the project declares, stated instead of ``datatype``.

    Naming a structure is what makes this object a structured one; naming a scalar type is
    what lets several components agree about a value by naming it rather than by each copying
    out its unit, its scaling and its limits - and a declaration that names a type may not
    restate any of them.
    """

    description: str = ""
    """What the object is, offered to the c templates and used as the a2l long identifier."""

    unit: str = ""
    """Physical unit, e.g. ``"Hz"``.

    Free text, so DDD does not know by itself that ``rpm`` and ``1/min`` are the same thing:
    every component declaring this object has to spell it the same way, and where the project
    has a units file the spelling is checked against the unit vocabulary too (``unknown-unit``).
    Refused beside a ``string`` conversion: text has no unit, and one stated there would
    reach the a2l as the unit of a computation method that cannot exist.
    """

    section: Annotated[str, StringConstraints(pattern=SECTION_NAME_PATTERN)] | None = None
    """Linker section the object is placed in, named in the project's sections file.

    A storage key like ``init``: the producer states it, a consumer stating one claims
    storage it does not own (``consumer-storage``), and a structured object is placed whole.
    Left out, the object goes wherever the toolchain's defaults put it.
    """

    raster: RasterName | None = None
    """Measurement raster the object is updated in, named in the project's rasters file.

    A producer key like ``section``: the producing component's task is what updates the
    value, so a consumer stating one is refused as ``consumer-raster``, and a structured
    variable carries one raster for all of its members. Left out, the producing component's
    default applies; left out there too, the a2l describes the object without saying which
    daq event carries it, and the calibration tool decides.

    At the top level rather than inside ``a2l``, although of the two outputs only the a2l
    states it: which task updates a value is an engineering claim about the data, the way
    ``section`` is, and not a presentation choice.

    Spelled the way a declaration spells it - printable ASCII, no space, at most eight
    characters - so a name no rasters file could ever declare is refused where it is
    written rather than reported as ``unknown-raster``, which sends the reader looking for
    a declaration that could not exist. The same rule a ``section`` reference has always
    been held to.
    """

    init: InitValue | None = None
    """Raw initial value, in the stored domain rather than the physical one.

    ``null`` leaves the object zero initialised by the startup code. For an array shaped
    object, either a nested list matching the shape exactly, or a single scalar, which
    initialises every element with that value. A string object may state its init as text
    instead: printable ASCII, shorter than the dimension so that the terminating zero fits.
    Nested at most 64 levels deep, one list per dimension of the most a shape states: a deeper
    one is refused at the ``init``.
    """

    conversion: Conversion | None = None
    """How a raw value maps to a physical one: identity, linear scaling, an enumeration, a table
    of points, or text read from the bytes (``string``).

    Required wherever storage is named by ``datatype``, although the identity would be
    derivable: raw equalling physical is an engineering claim about the data, not a
    formatting accident, and a forgotten scaling on a fixed point value displays raw counts
    without anything looking broken. A definition naming a ``typename`` states no conversion
    - the type fixes it. ``kind`` may be left out when the keys make it unambiguous:
    ``factor`` or ``offset`` means ``linear``, ``enumerators`` or ``name`` means ``enum``,
    ``points`` or ``interpolate`` means ``table``, and ``{}`` means ``identity``. A ``string``
    always states its ``kind``, having no key of its own to be recognised by.
    """

    limits: Limits | None = None
    """Physical limits of the object, in the unit given by ``unit``.

    Omitted, they are derived from ``datatype`` and ``conversion``: the whole range the
    storage can hold, converted, or what the enumerators of an ``enum`` or the points of a
    ``table`` span. State them to say that the software handles less than that, which is what
    stops a calibration tool offering a value the software cannot take.
    Refused beside a ``string`` conversion: the range of text is the byte range of its
    datatype, and stated limits would offer a tool a range over character codes.
    """

    a2l: A2lObjectOptions = A2lObjectOptions()
    """What this object asks of the a2l file: whether to export it, how to display it.

    No generated c depends on it, so a project that generates no a2l can leave it out
    entirely.
    """

    volatile: bool
    """Whether the c declaration carries ``volatile``; stated on every definition.

    Required, with no default, and on every kind rather than on measurements alone. Both
    follow from what the qualifier does, which is to forbid the compiler to assume it already
    knows the value.

    A measurement needs it when something outside the reading component's control writes the
    variable - an interrupt, a second core, a peripheral, or a calibration tool writing
    through its address. A calibration object needs it when the calibration tool is to change
    the value in a running ecu: without it the compiler is entitled to use the initialiser in
    place of a read wherever it can see it - within one translation unit at every optimisation
    level, ``-O0`` included, and across them under link time optimisation - and, where the
    load does survive, to serve two reads from one of them. Either way the tool writes a new
    value the software does not pick up.

    Interface rather than storage, because it reaches every component that reads the object:
    their header declares it ``extern volatile``, which is what tells their code not to cache
    the value and not to expect two reads to agree. Every declaration of one object therefore
    has to say the same thing, and a disagreement is an error.

    There is no default because there is no answer DDD could derive - unlike ``limits``, which
    follow from the datatype and the conversion. The two answers have different costs and only
    the project knows which it is paying: ``true`` keeps a value tunable while the software
    runs, at the price of a load for every read, and ``false`` lets the compiler keep what it
    has read, or fold the initialiser into the code. Saying nothing would pick one of them
    silently, and the one it picked would be wrong roughly as often as not. Neither answer
    places the object: where a calibration object lives is the project's to decide, by its
    ``section`` and by the linker script.
    """

    kind: ObjectKind
    """Which sort of object this is; stated on every definition.

    It also decides which further keys the definition may carry: ``dimensions`` on a
    measurement or a value block, ``size`` and ``input`` on an axis, ``axis`` on a curve,
    ``x_axis`` and ``y_axis`` on a map, and none of them on a parameter.
    """

    @property
    def is_calibration(self) -> bool:
        return self.kind.is_calibration

    @property
    def declared_shape(self) -> WrittenShape | None:
        """The shape as far as the definition itself writes it, spelling and all.

        ``None`` for curves and maps, whose shape follows from the axes they refer to
        and is therefore only known once the whole project is resolved.  A dimension stated
        as the name of a constant stays that name here: declarations compare as written,
        and the numeric value is the analysis's to resolve.
        """
        return ()

    @property
    def references(self) -> dict[str, str]:
        """Names of other data objects this one refers to, keyed by the field name."""
        return {}

    @property
    def declared_type(self) -> str | None:
        """The type this definition names, or nothing if its storage is a base datatype."""
        return self.typename

    @property
    def storage(self) -> Datatype:
        """The base datatype this object is stored as.

        Only ever asked of a definition the analysis has already resolved: one that named a
        type has had it filled in, and one that named a type nobody declares was reported and
        dropped before anything got this far. The assertion is what says so to a reader and to
        a type checker, rather than each caller quietly narrowing the union again.
        """
        assert isinstance(self.datatype, Datatype)
        return self.datatype

    @model_validator(mode="after")
    def _listed_values_require_integer(self) -> DataObject:
        refuse_listed_values_on_non_integer(self.datatype, self.conversion)
        return self

    @model_validator(mode="after")
    def _storage_is_named_exactly_once(self) -> DataObject:
        check_storage_named_once(self.datatype, self.typename)
        return self

    @model_validator(mode="after")
    def _base_storage_states_its_conversion(self) -> DataObject:
        check_conversion_stated(self.datatype, self.conversion)
        return self

    @model_validator(mode="after")
    def _a_named_type_is_not_restated(self) -> DataObject:
        if self.typename is not None:
            refuse_restating(self.typename, stated_keys(self))
        return self

    @model_validator(mode="after")
    def _a_string_is_a_one_dimensional_byte_array(self) -> DataObject:
        """Asked after :meth:`_a_named_type_is_not_restated`: a string stated beside a ``typename``
        has to go, and is not told of the dimension it would need."""
        refuse_string_misuse(
            self.datatype,
            self.conversion,
            unit=self.unit,
            limits=self.limits,
            display_format=self.a2l.format,
        )
        if isinstance(self.conversion, StringConversion):
            check_string_shape(self.kind, self.declared_shape)
        return self

    def __hash__(self) -> int:
        return hash_excluding_mappings(self)

    # The shape of a stated ``init`` is deliberately not validated here. Only part of the
    # answer is written in the file - a curve or a map takes its shape from axes another
    # declaration owns - so the analysis checks every kind in one place and reports every
    # wrong shape as ``init-invalid``, one identifier instead of two severities.

    def physical_limits(self) -> Limits:
        """Explicit limits, or the full range implied by datatype and conversion.

        Only ever asked of a definition whose datatype is a base one: a definition naming a type
        has its datatype, unit, conversion and limits filled in from that type by the analysis
        before anything reads them.
        """
        if self.limits is not None:
            return self.limits
        assert self.conversion is not None
        low, high = conversion_range(self.conversion, self.storage)
        return Limits(min=low, max=high)

    def scalar_values(self) -> tuple[float | int | bool, ...]:
        """All raw init values, flattened; empty when no init is given, or when it is text."""
        if self.init is None:
            return ()
        return tuple(flatten(self.init))


class Measurement(DataObject):
    """An online value: the software writes it, a calibration tool measures it and may write it.

    A tool writing one through its address is one of the reasons to declare a measurement
    ``volatile``, alongside an interrupt, a second core and a peripheral.
    """

    kind: Literal[ObjectKind.MEASUREMENT]
    dimensions: tuple[Dimension, ...] = ()
    """Array dimensions; empty for a scalar.

    Each an integer of at least 1, or the name of a constant the project declares, in a
    constants file or in a component - ``[3, 4]`` and ``["PRESSURE_CELLS", 4]`` are both
    shapes.

    A whole number written without a decimal point: ``4``, not ``4.0``, which the published
    schema accepts and the loader refuses.
    """

    @property
    def declared_shape(self) -> WrittenShape:
        return self.dimensions


class Parameter(DataObject):
    """A single calibratable constant."""

    kind: Literal[ObjectKind.PARAMETER]


class ValueBlock(DataObject):
    """An array of calibratable constants."""

    kind: Literal[ObjectKind.VALUE_BLOCK]
    dimensions: Annotated[tuple[Dimension, ...], Field(min_length=1)]
    """Array dimensions in c declaration order; a value block is never a scalar.

    Each an integer of at least 1, or the name of a constant the project declares, mixed
    freely.

    A whole number written without a decimal point: ``4``, not ``4.0``, which the published
    schema accepts and the loader refuses.
    """

    @property
    def declared_shape(self) -> WrittenShape:
        return self.dimensions


class Axis(DataObject):
    """Shared axis points; several curves and maps may be interpolated over one axis."""

    kind: Literal[ObjectKind.AXIS]
    size: Dimension
    """Number of axis points: an integer of at least 1, or the name of a declared constant.

    A whole number written without a decimal point: ``4``, not ``4.0``, which the published
    schema accepts and the loader refuses.
    """

    input: Identifier | None = None
    """Measurement that indexes the axis; the a2l input quantity.

    A plain one: an instance of a declared structure is of kind ``measurement`` and is
    refused here as any other wrong kind is, because it reaches the a2l as one record per
    value-holding member and none of its own. And a scalar one: an array is refused the same
    way, the input quantity naming a measurement whole and never one of its elements, and so
    is a string, which holds text rather than a number."""

    @property
    def declared_shape(self) -> WrittenShape:
        return (self.size,)

    @property
    def references(self) -> dict[str, str]:
        return {"input": self.input} if self.input else {}


class Curve(DataObject):
    """A one dimensional calibratable table."""

    kind: Literal[ObjectKind.CURVE]
    axis: Identifier
    """Name of the axis object the curve is interpolated over."""

    @property
    def declared_shape(self) -> None:
        return None

    @property
    def references(self) -> dict[str, str]:
        return {"axis": self.axis}


class Map(DataObject):
    """A two dimensional calibratable table, stored as ``[y][x]``."""

    kind: Literal[ObjectKind.MAP]
    x_axis: Identifier
    """Name of the axis whose index runs fastest; the last dimension of the c array."""

    y_axis: Identifier
    """Name of the axis selecting the row; the first dimension of the c array."""

    @property
    def declared_shape(self) -> None:
        return None

    @property
    def references(self) -> dict[str, str]:
        return {"x_axis": self.x_axis, "y_axis": self.y_axis}


AnyDataObject = Annotated[
    Measurement | Parameter | ValueBlock | Curve | Map | Axis,
    Field(discriminator="kind"),
]
"""Any data object, told apart by its required ``kind``.

``kind`` is stated on every definition rather than defaulting to ``measurement``: the default
made a bare ``{"name", "datatype"}`` match two variants at once, which a strict json schema
validator - the editor binding a file to ``ddd schema`` - reports as an ambiguity. Requiring
it keeps the published schema and the loader in agreement, at the cost of one more line on a
measurement.
"""

_VARIANTS: Final[dict[str, type[DataObject]]] = {
    str(get_args(variant.model_fields["kind"].annotation)[0]): variant
    for variant in get_args(get_args(AnyDataObject)[0])
}
"""Each ``kind`` value and the model that describes it - see :func:`definition_keys`."""


def spelled_dimensions(definition: DataObject) -> list[tuple[str, str]]:
    """Every dimension a definition spells as a constant name, with the key it is under.

    ``(name, pointer suffix)`` pairs, so that a finding or a jump about the constant lands
    on the entry that names it rather than on the definition as a whole. A measurement or a
    value block spells its ``dimensions``, an axis its ``size``, and a curve or a map
    spells no dimension of its own - its shape is the axes' business. One walk for the
    analysis and the editor alike, so the two can never disagree about where a name is
    spelled.
    """
    found: list[tuple[str, str]] = []
    if isinstance(definition, Measurement | ValueBlock):
        found.extend(
            (dimension, f"dimensions[{index}]")
            for index, dimension in enumerate(definition.dimensions)
            if isinstance(dimension, str)
        )
    elif isinstance(definition, Axis) and isinstance(definition.size, str):
        found.append((definition.size, "size"))
    return found


def format_shape(shape: WrittenShape) -> str:
    """``"[4][2]"`` for a 4x2 array, ``""`` for a scalar; for diagnostics and listings.

    A dimension spelled as the name of a constant renders as that name -
    ``"[PRESSURE_CELLS]"`` - because the spelling is what the reader wrote and what the
    generated code carries.
    """
    return "".join(f"[{dimension}]" for dimension in shape)


def check_shape(value: InitValue, shape: Shape, path: str = "") -> str | None:
    """Validate a nested init value against an array shape.

    A string is not judged here: whether it fits is a question about the object's
    conversion as much as its shape, and the analysis answers both at once.

    ``path`` is the access path of the element being judged, empty at the top. A nested init
    is wrong at one element of it, and saying so about the whole declaration made the message
    a plain untruth: ``[[1], [2]]`` on a ``uint8[2]`` read "init is a list but the object is
    a scalar" of an object whose ``"dimensions": [2]`` is two lines above, and it is the
    *element* that has no further dimension. The top level keeps its wording, where "init"
    and "the object" are the same thing.
    """
    if isinstance(value, str):
        return None
    what = f"element {path}" if path else "init"
    if not shape:
        if isinstance(value, tuple):
            if path:
                return f"{what} is a list but the shape has no further dimension"
            return "init is a list but the object is a scalar"
        return None
    if not isinstance(value, tuple):
        # Only the init as a whole may be a scalar, which then fills every element; a scalar
        # inside a nested list describes no shape, so it is refused rather than broadcast.
        return (
            f"{what} must be a list of {shape[0]} elements; only the whole init may be a "
            f"single scalar"
        )
    if len(value) != shape[0]:
        return f"{what} has {len(value)} elements, expected {shape[0]}"
    for index, element in enumerate(value):
        problem = check_shape(element, shape[1:], f"{path}[{index}]")
        if problem is not None:
            return problem
    return None


def flatten(value: InitValue) -> list[float | int | bool]:
    """Every raw scalar of an init, in storage order; a string contributes none.

    A string's bytes are its characters, which the string rules check and the c literal
    spells; nothing that converts or draws raw numbers has any business with them.
    """
    if isinstance(value, str):
        return []
    if isinstance(value, tuple):
        return [scalar for element in value for scalar in flatten(element)]
    return [value]


def broadcast(value: InitValue, shape: Shape) -> InitValue:
    """Expand a scalar init over ``shape``; a nested value or a string is returned unchanged."""
    if isinstance(value, tuple | str):
        return value
    if not shape:
        return value
    # value is a scalar here - str and tuple both returned above - so every recursive call
    # below walks only the scalar and nested-tuple arms of InitValue, never str, which is
    # exactly InitElement; the cast tells mypy what the isinstance checks already guarantee.
    return tuple(cast(InitElement, broadcast(value, shape[1:])) for _ in range(shape[0]))


def definition_keys(kind: str) -> tuple[frozenset[str], frozenset[str]]:
    """Which keys a definition of that kind accepts, and which of them it must state.

    Derived from the variants rather than listed, for the reason every list in this file is
    derived: a key added to a model is covered here the moment it exists, and one that moves
    between models cannot be left behind in a copy of the answer.

    The caller is an editor offering to change one key of one definition. Both halves are what
    stops it offering an edit that removes a key the kind requires, or writes one the kind does
    not have: the keys one at a time, which is the cheap half of what keeps it from offering an
    edit that produces a file the loader then refuses. The other half is the rules between keys,
    which no list of keys can express and :func:`definition_problem` asks the models.
    """
    variant = _VARIANTS.get(kind)
    if variant is None:
        # A kind the file states and DDD does not know. The loader has its own opinion about
        # that; here it simply means nothing can be said, which every caller reads as "offer
        # nothing" rather than as an error of its own.
        return (frozenset(), frozenset())
    fields = variant.model_fields
    return (
        frozenset(fields),
        frozenset(name for name, field in fields.items() if field.is_required()),
    )


_DEFINITION: Final[TypeAdapter[AnyDataObject]] = TypeAdapter(AnyDataObject)
"""The union :class:`~ddd.models.component.Declaration` validates a ``definition`` against, built
once: compiling a discriminated union's schema is not free, and every plan asks it."""


def definition_problem(
    definition: Mapping[str, object], types: TypeConversions | None = None
) -> str | None:
    """The first thing the project would refuse of a definition written like this, in one
    sentence, or ``None`` where it takes it: the model of its ``kind`` first, and then the rules
    of the analysis that ask nothing of the project beyond the declaration and its type.

    The question an edit has to ask of the definition *as it would leave it*, before it is
    offered or made: a key written against another - an enumeration beside a float, a string
    beside a unit - is a ``schema`` error, which no severity setting turns down and which stops
    the project being analysed at all. So is what the analysis files as ``schema`` from the
    definition alone: a datatype and conversion whose derived limits run past the largest float
    where the definition states none, and a shape past the caps by its numbers alone, each
    constant it names counted as one (:func:`dimensions_problem`,
    :func:`written_elements_problem`) - which the models take, because they derive no limit and
    count no element. And so is what
    the type a declaration names asks of it, when that type is a string: exactly one dimension,
    no display format (:func:`string_type_problem`) - which no definition holds, the type being
    another entry. ``types`` is how it is told (:data:`TypeConversions`); a caller that does not
    have the project in front of it passes none, and nothing is asked of a type. And ``ddd gui``
    counts a file with one of them as a file that did not load, and settles nothing further
    until it is mended. What these do not hold, because they need more of the project than the
    declaration and the type it names - a ``typename`` naming a type nobody declares, an axis
    that is not there, the number a constant a shape names comes to, the leaves of a structure -
    is no answer of theirs, and stays a finding the analysis reports.

    A rule crossing keys raises one english sentence, which pydantic wraps as ``"Value error,
    <that sentence>"``: unwrapped here, rather than shown wrapped, since it is what a person can
    act on. A key of the wrong shape has no such sentence to unwrap, and is said as pydantic
    says it - the first of what ``ddd check`` files, in the order it files them. A rule of the
    analysis is said in the sentence ``ddd check`` files it in. The caller's mapping is read and
    not changed.
    """
    try:
        accepted = _DEFINITION.validate_python(definition)
    except ValidationError as error:
        return first_refused(error)
    return _refused_by_the_analysis(accepted, types)


def first_refused(error: ValidationError) -> str:
    """The first thing a validation error refuses, in one sentence, as :func:`definition_problem`
    says it: in the words ``ddd check`` files it in (:func:`ddd.models.refusals.refusals`) - a rule
    crossing keys in the english sentence it raised, and a key of the wrong shape in DDD's words
    rather than pydantic's - less the value it was, which the question has just been handed.

    One reading for every question an edit asks the models of what it would leave - a definition,
    and a type's entry (:func:`ddd.models.types.type_problem`) - so that the two cannot come to say
    one refusal in two ways."""
    _, sentence = refusals(error, quoting=False)[0]
    return sentence


def string_type_problem(
    definition: DataObject, named: str, conversion: Conversion | None
) -> str | None:
    """Why a declaration naming the string type ``named`` is refused, or ``None``.

    A string is a one dimensional array of bytes, which a ``parameter``, an axis, a curve and a
    map are not, and it has no display format - what the contract answers of a definition that
    states the conversion itself (:func:`check_string_shape`, :func:`refuse_string_misuse`),
    answered here of one that names a scalar type carrying it, which is only known once the type
    is. ``conversion`` is the type's: anything but a string is no business of this rule, and
    nothing is said of it. The unit and the limits the type fixes are the type's own and are
    refused where it is written, so none is asked here.

    The analysis files the sentence as ``schema`` at the declaration, and whatever writes a
    definition says it first, in the same words.
    """
    if not isinstance(conversion, StringConversion):
        return None
    try:
        check_string_shape(definition.kind, definition.declared_shape)
        refuse_string_misuse(
            None, conversion, unit="", limits=None, display_format=definition.a2l.format
        )
    except ValueError as error:
        return f"'{definition.name}' is declared as '{named}', which is a string: {error}"
    return None


def _refused_by_the_analysis(definition: DataObject, types: TypeConversions | None) -> str | None:
    """The first ``schema`` the analysis files of a definition the models took, from the
    definition and the type it names, or ``None``.

    In the order the analysis files them: the limits of a declaration that states its own
    datatype and conversion and no limits, or what the type a declaration names asks of it when
    that type is a string - either resolves the declaration, and one that is refused is dropped
    and its shape never weighed - and then the dimensions its shape states and the elements its
    numbers come to, each constant counted as one, which a constant of any value can only
    multiply.

    What the analysis weighs with more of the project beside it is left out, because neither the
    definition nor its type holds it: the number a constant comes to, the leaves of a structure,
    the elements a map's two axes come to. ``ddd check`` reports those, and nothing that writes a
    definition can say them first.
    """
    datatype, conversion = definition.datatype, definition.conversion
    if (
        datatype is not None
        and conversion is not None
        and definition.limits is None
        and not derived_range_is_finite(conversion, datatype.raw_min, datatype.raw_max)
    ):
        return infinite_limits_message(datatype)
    named = definition.declared_type
    if named is not None and types is not None:
        problem = string_type_problem(definition, named, types(named))
        if problem is not None:
            return problem
    shape = definition.declared_shape
    if shape is None:
        return None
    named = f"'{definition.name}'"
    return dimensions_problem(named, shape) or written_elements_problem(named, shape)


def discriminator_tags(*unions: Any) -> frozenset[str]:
    """The discriminator values of every variant of the given tagged unions.

    pydantic names the selected variant in the location of a validation error
    (``definition.measurement.datatype``, ``types[0].scalar.limits``). Deriving the set from
    the unions themselves means a new variant is covered without anyone remembering to add
    its tag somewhere else - and the discriminating field is read from each union's own
    ``Field(discriminator=...)``, because the unions do not agree on its name: the data
    objects and the conversions discriminate on ``kind``, the declared types on ``type``.
    """
    tags: set[str] = set()
    for union in unions:
        annotated, *metadata = get_args(union)
        discriminator = next(
            entry.discriminator for entry in metadata if getattr(entry, "discriminator", None)
        )
        for variant in get_args(annotated):
            # The tag is the single value of the variant's ``Literal[...]`` discriminator,
            # read from the annotation rather than a default so it does not depend on the
            # field carrying one - the data object kinds are required, the conversion kinds
            # default.
            (literal,) = get_args(variant.model_fields[discriminator].annotation)
            tags.add(str(literal))
    return frozenset(tags)
