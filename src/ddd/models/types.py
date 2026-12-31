"""Contract for the type description file.

A ``types`` file declares the types a project names: structures, scalars that fix what a
number means, and external types that a hand written header defines.  It is the home of the
shared ones, because a type with no single owner has no component to live inside: the point
of declaring ``Engine_t`` once is that two components can agree on it without either owning
it.  A component may instead declare the types it publishes in its own description, with
entries of exactly this form; either home puts the name in the same project wide namespace.

**Two keys name the storage, everywhere.**  ``datatype`` is one of the base datatypes and
nothing else; ``typename`` is the name of a type declared here.  Exactly one of the two is
stated, on a structure member and on a component declaration alike, so that the published
schema keeps ``datatype`` at eleven values and a reader tells base from declared at the use
site.

What a structure member may be is deliberately narrow, and the boundary is layout:

* a **value** member is a base ``datatype`` or a declared ``typename``, optionally an array,
* a **bits** member is a base integer datatype and a width in bits, which is a c bitfield.

A member states no storage class.  Whether an object is measured or calibrated qualifies the
whole c object - ``const`` cannot apply to half a structure - so it is the *declaration* that
decides, and a structure mixing the two is not something this file can express rather than
something DDD has to report.

A member says what its number means as well as where its bytes are, because after a structure
is flattened into the a2l each member *is* an object: it needs a unit and limits like any other.
It may say so directly, or name a scalar type that fixes it, and never both - which is the same
rule a declaration follows, one level up.  Which of the two to reach for is a question of
whether the answer is shared: a unit written on a member says it for that member, and a
``Temperature_t`` says it once for everything in the project that names it.

What a member does *not* carry is what belongs to a variable rather than to a type: ``init``,
because two variables of one structure may start at different values, and ``volatile``, because
a qualifier applies to a whole c object and not to a member of one.

The bit positions of a bitfield are not stated, and cannot be: c leaves the allocation order
within a storage unit implementation defined, so the position of ``Ready : 1`` is a property of
the compiler rather than of this file.  The same holds for the offset of every member.  DDD
reads both back out of the build and never predicts them - see the address map, which is keyed
on access paths for exactly this reason.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Annotated, Final, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from ddd.models.common import Datatype, FileRoot, Identifier, Number, TypeName
from ddd.models.conversion import (
    Conversion,
    StringConversion,
    derived_range_is_finite,
    infinite_limits_message,
    physical_range,
)
from ddd.models.objects import (
    A2lObjectOptions,
    Dimension,
    Limits,
    ObjectKind,
    WrittenShape,
    check_conversion_stated,
    check_storage_named_once,
    first_refused,
    refuse_listed_values_on_non_integer,
    refuse_restating,
    refuse_string_misuse,
    stated_keys,
)
from ddd.models.refusals import RefusedAtError

BITS_PER_BYTE = 8


class MemberKind(StrEnum):
    """What shape a structure member has.

    Stated rather than inferred from which keys are present: a file that omits a key by mistake
    should be told which member shape it failed to describe, not silently become another one.
    A forgotten ``bits`` would otherwise turn a one bit flag into a full width member and move
    every offset after it.
    """

    VALUE = "value"
    """A datatype, scalar or array; the datatype may be a declared type."""

    BITS = "bits"
    """An integer datatype and a width in bits: a c bitfield."""


#: Which object kinds may instantiate a structure. A structured variable is a plain value or a
#: calibratable one; a curve, a map or an axis refers to other objects, which a structure
#: cannot do.
MEMBER_OBJECT_KINDS = (ObjectKind.MEASUREMENT, ObjectKind.PARAMETER)


def check_string_member_shape(member: MemberKind, dimensions: WrittenShape) -> None:
    """Refuse a string member that is not a ``value`` member of one dimension.

    The member's spelling of the rule :func:`~ddd.models.objects.check_string_shape` states
    for a definition, raised as ``ValueError`` for the same reason: the contract answers it
    for a member stating the conversion, and the analysis for one naming a scalar type that
    carries it. A bitfield holds no string, and a second dimension would be an array of
    strings, which the a2l format cannot describe.
    """
    if member is MemberKind.BITS:
        msg = "a 'bits' member holds no string; a string is a 'value' member of one dimension"
        raise RefusedAtError(msg, "member")
    if len(dimensions) != 1:
        spelled = "none" if not dimensions else str(len(dimensions))
        msg = (
            f"a string member states exactly one dimension, its length in bytes, got "
            f"{spelled}; an array of strings is written as an array of structures with a "
            f"string member"
        )
        raise RefusedAtError(msg, "dimensions")


class Member(BaseModel):
    """One member of a structure, in the order the structure declares it.

    Order is significant: it is the order the c struct is generated in, and therefore the order
    the compiler lays out.  Reordering members of a released structure moves every address after
    the change, which is why a comparison against a baseline reports it.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    name: Identifier
    """Name of the member, unique within its structure."""

    member: MemberKind
    """Which shape this member has, and with it which other keys the member may carry.

    * ``value`` needs ``datatype`` or ``typename`` and may add ``dimensions``,
    * ``bits`` needs ``datatype`` and ``bits``.

    A key belonging to the other shape is refused rather than ignored: ``bits`` together with
    ``dimensions`` has no single meaning - c has no array of bitfields - and quietly dropping
    one of the two would put a structure in the generated c that this file does not describe.
    """

    description: str = ""
    """Free text describing the member, offered to the c templates."""

    datatype: Datatype | None = None
    """Storage of this member, one of the eleven base datatypes.

    Exactly one of ``datatype`` and ``typename`` is stated, here exactly as on a declaration.
    """

    typename: TypeName | None = None
    """Name of a declared type, stated instead of ``datatype``.

    A ``value`` member may name a structure, which nests it, a scalar type, which fixes what
    its number means, or an external type, which makes it opaque storage a hand written header
    defines.  A ``bits`` member states a base integer ``datatype``: a bitfield has no room for
    a structure, and a scalar type would carry limits the width contradicts.
    """

    dimensions: tuple[Dimension, ...] = ()
    """Array dimensions of a ``value`` member, in c declaration order; empty for a scalar.

    ``[4, 2]`` is declared as ``[4][2]``, the last dimension running fastest in memory.
    Each dimension is an integer of at least 1, or the name of a constant the project
    declares, exactly as on a declaration, and the shape is held to a declaration's caps: at
    most 64 dimensions and 10 000 000 elements, counted over the member alone and not over the
    variables of its structure.

    A whole number written without a decimal point: ``4``, not ``4.0``, which the published
    schema accepts and the loader refuses.
    """

    bits: PositiveInt | None = None
    """Width of a ``bits`` member, in bits; required on one, refused on the other.

    It has to fit the datatype carrying it - at most 16 in a ``uint16`` - and that datatype
    has to be an integer, since c allows a bitfield in nothing else.
    """

    unit: str = ""
    """Physical unit of this member, e.g. ``"degC"``.

    Written here, or fixed by a scalar type this member names, and never both.  Which of the
    two to reach for is a question of whether the answer is shared: a unit written here says it
    for this member of this structure, and a ``Temperature_t`` says it for everything that
    names it, across every component of the project.
    """

    conversion: Conversion | None = None
    """How this member's raw value maps to a physical one: identity, linear, an enumeration, a
    table of points, or text read from the bytes (``string``).

    Required on a member whose storage is a base ``datatype``, exactly as on a definition;
    a member naming a scalar ``typename`` states none, the type fixing it.
    """

    limits: Limits | None = None
    """Physical limits of this member; derived from its storage and conversion if omitted.

    For a ``bits`` member the derivation uses the *width*, not the datatype carrying it: a two
    bit field offered to a calibration tool as ``0 .. 65535`` invites somebody to enter a value
    the field cannot hold and the software then reads back something else.
    """

    a2l: A2lObjectOptions = A2lObjectOptions()
    """What this member asks of the a2l file once the structure is flattened into it.

    Per member rather than per structure, because that is the granularity the a2l ends up with:
    each member becomes an object of its own, so keeping one of them out of the file, or giving
    one of them a display format, is a decision about that member alone.

    On a member that names a structure the block shapes every record below it: ``export: false``
    keeps the whole subtree out of every instance, and nothing deeper brings a leaf back;
    ``format`` reaches each leaf below (not a string); ``display_identifier`` stands for the
    member's own segment of the path of each record below it, ``V.j.b`` with ``j`` displayed ``J``
    being ``V.J.b``. A deeper member's own ``format`` wins for its own subtree; a leaf's own
    ``display_identifier`` is written as stated.
    """

    def physical_limits(self) -> Limits:
        """Stated limits, or the range this member's storage and conversion imply."""
        if self.limits is not None:
            return self.limits
        assert self.datatype is not None
        assert self.conversion is not None
        raw = (
            bitfield_range(self.datatype, self.bits)
            if self.bits is not None
            else (self.datatype.raw_min, self.datatype.raw_max)
        )
        low, high = physical_range(self.conversion, *raw)
        return Limits(min=low, max=high)

    @model_validator(mode="after")
    def _storage_is_named_exactly_once(self) -> Member:
        check_storage_named_once(self.datatype, self.typename)
        return self

    @model_validator(mode="after")
    def _base_storage_states_its_conversion(self) -> Member:
        check_conversion_stated(self.datatype, self.conversion)
        return self

    @model_validator(mode="after")
    def _listed_values_require_integer(self) -> Member:
        refuse_listed_values_on_non_integer(self.datatype, self.conversion)
        return self

    @model_validator(mode="after")
    def _a_named_type_is_not_restated(self) -> Member:
        if self.typename is not None:
            refuse_restating(self.typename, stated_keys(self))
        return self

    @model_validator(mode="after")
    def _a_string_member_is_a_one_dimensional_byte_array(self) -> Member:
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
            check_string_member_shape(self.member, self.dimensions)
        return self

    @model_validator(mode="after")
    def _shape_and_keys_agree(self) -> Member:
        """Each member shape allows exactly the keys it needs.

        Refusing the others matters more here than it looks: ``bits`` on a member that also has
        ``dimensions`` has no single meaning - an array of bitfields is not a thing c can express
        - and quietly ignoring one of the two would put a structure in the generated c that the
        description does not describe.
        """
        if self.member is MemberKind.BITS:
            if self.dimensions:
                msg = "a 'bits' member has no 'dimensions'"
                raise RefusedAtError(msg, "dimensions")
            if self.bits is None:
                msg = "a 'bits' member needs a 'bits'"
                raise RefusedAtError(msg, "bits")
        elif self.bits is not None:
            msg = "a 'value' member has no 'bits'"
            raise RefusedAtError(msg, "bits")
        return self

    @model_validator(mode="after")
    def _a_bitfield_fits_its_storage(self) -> Member:
        """A width no wider than the datatype, and a base integer to put it in.

        A field wider than its storage does not compile, and one in a float, a boolean or a
        declared type is not a bitfield at all - c allows a bitfield only in an integer type.
        """
        if self.bits is None:
            return self
        if self.typename is not None:
            msg = (
                f"a bitfield needs a base integer datatype, got the declared type "
                f"'{self.typename}'; only an integer can carry one in c"
            )
            raise RefusedAtError(msg, "typename")
        assert self.datatype is not None
        if not self.datatype.is_integer:
            msg = (
                f"a bitfield needs an integer datatype, got '{self.datatype.value}'; only an "
                f"integer can carry one in c"
            )
            raise RefusedAtError(msg, "datatype")
        capacity = self.datatype.size * BITS_PER_BYTE
        if self.bits > capacity:
            msg = (
                f"a bitfield of {self.bits} bits does not fit in '{self.datatype.value}', which "
                f"holds {capacity}"
            )
            raise RefusedAtError(msg, "bits")
        return self


class StructType(BaseModel):
    """One structured datatype: a name and the members it lays out, in order."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    type: Literal["struct"]
    """Says this entry describes a structure; stated on every entry of a types file."""

    name: TypeName
    """Name of the structure; every type of a project needs a distinct one.

    Refused if it spells a base datatype, compared without regard to case: a type called
    ``uint16``, or ``UINT16``, wears the name of storage it is not, and every declaration
    naming it would read like a typo.
    """

    description: str = ""
    """Free text describing the structure, offered to the c templates."""

    members: tuple[Member, ...] = Field(min_length=1)
    """The members, in the order they are laid out."""

    @model_validator(mode="after")
    def _member_names_are_distinct(self) -> StructType:
        seen: set[str] = set()
        for index, member in enumerate(self.members):
            if member.name in seen:
                msg = f"structure '{self.name}' declares member '{member.name}' twice"
                raise RefusedAtError(msg, "members", index, "name")
            seen.add(member.name)
        return self


class ScalarType(BaseModel):
    """A name for what a number means, so components agree by naming rather than by copying.

    Three components consuming an engine speed each used to write out the datatype, the unit,
    the scaling and the limits, leaving DDD to notice when one of them was wrong.  If all three
    say ``Speed_t`` instead, there is nothing left to disagree about - which is checking turned
    into construction.

    It fixes exactly the four things that make two declarations interchangeable, and nothing
    else.  ``kind``, ``dimensions``, ``init``, ``volatile`` and ``a2l`` stay on the variable:
    they are properties of one object rather than of the type, and two measurements of the same
    type may well differ in whether an interrupt writes one of them.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    type: Literal["scalar"]
    """Says this entry names a scalar rather than describing a structure."""

    name: TypeName
    """Name of the type; every type of a project needs a distinct one.

    Refused if it reads as a base datatype, for the reason a structure's name is.
    """

    description: str = ""
    """Free text describing what the type is: documentation for the reader of this file.

    The editor's hover shows it. No file that ``generate`` writes carries it, because a
    scalar or external type has no typedef.
    """

    datatype: Datatype
    """Storage of the value: one of the base datatypes.

    A base datatype rather than another declared type, so that a scalar type cannot be defined
    in terms of a second one.  A chain of names would have to be resolved, could form a cycle,
    and buys nothing a reader of the one entry could not already see.
    """

    unit: str = ""
    """Physical unit of the value, e.g. ``"rpm"``."""

    conversion: Conversion
    """How a raw value maps to a physical one: identity, linear scaling, an enumeration, a table
    of points, or text read from the bytes (``string``).

    Required: fixing what a value means is the one job a scalar type has, and the identity
    is part of the answer rather than a silence to interpret.
    """

    limits: Limits | None = None
    """Physical limits, in the unit above; derived from datatype and conversion if omitted."""

    @model_validator(mode="after")
    def _listed_values_require_integer(self) -> ScalarType:
        refuse_listed_values_on_non_integer(self.datatype, self.conversion)
        return self

    @model_validator(mode="after")
    def _a_string_type_is_bytes(self) -> ScalarType:
        refuse_string_misuse(
            self.datatype, self.conversion, unit=self.unit, limits=self.limits, display_format=None
        )
        return self


def _valid_include_spelling(value: str) -> str:
    """Refuse a header spelling that cannot survive the trip into the generated inclusion.

    The value is written out exactly as stated - ``my_driver.h`` in the quoted form,
    ``<os_types.h>`` in the angle form, a subdirectory path in either - so a spelling that
    would unbalance the line is refused where it is written rather than handed to a compiler
    as somebody else's problem: whitespace, a quote of its own, an angle form that never
    closes, or angle brackets in the middle of a quoted name.
    """
    if any(character.isspace() for character in value):
        msg = "a header spelling cannot contain whitespace"
        raise ValueError(msg)
    if '"' in value:
        msg = (
            "a header spelling carries no quotes of its own; write the name bare for the "
            "quoted form, or wrap it in '<' and '>' for the angle form"
        )
        raise ValueError(msg)
    if value.startswith("<"):
        inner = value[1:-1] if value.endswith(">") else ""
        if not inner or "<" in inner or ">" in inner:
            msg = (
                f"'{value}' is not a valid angle form header; it is spelled '<name>' with "
                f"the name between exactly one pair of angle brackets"
            )
            raise ValueError(msg)
        return value
    if "<" in value or ">" in value:
        msg = f"'{value}' mixes the quoted and the angle form; angle brackets wrap the whole name"
        raise ValueError(msg)
    return value


IncludeSpelling = Annotated[
    str,
    StringConstraints(min_length=1),
    AfterValidator(_valid_include_spelling),
]
"""A header name spelled the way the generated inclusion writes it.

``my_driver.h`` for the quoted form and ``<os_types.h>`` for the angle form, subdirectory
paths allowed in both.  The spelling is data about the project's own headers, carried through
verbatim; which form to use is the project's convention, exactly as it is in hand written c.
"""


class ExternalType(BaseModel):
    """A name for a c type that DDD does not declare: a hand written header defines it.

    DDD generates no typedef for it and knows neither its layout nor its meaning - which is
    the point: a driver's status word or an operating system's handle already has one
    authoritative definition, and a copy of it in the description would drift.  Only a
    structure member may name one, as opaque storage that reaches the generated structure
    verbatim; such a member states no unit, conversion or limits, because DDD does not check
    meaning it cannot see.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    type: Literal["external"]
    """Says this entry names an external type rather than declaring one of DDD's own."""

    name: TypeName
    """The type's c identifier, as the defining header spells it.

    Every type of a project needs a distinct name, and the rules are those of the declared
    types: it cannot read as a base datatype, and it shares the project wide namespace with
    the structures and the scalars.
    """

    description: str = ""
    """Free text describing what the type is: documentation for the reader of this file.

    The editor's hover shows it. No file that ``generate`` writes carries it, because a
    scalar or external type has no typedef.
    """

    header: IncludeSpelling
    """The header that defines the type, spelled the way the generated inclusion writes it.

    ``my_driver.h`` for the quoted form, ``<os_types.h>`` for the angle form; a subdirectory
    path such as ``drivers/status.h`` is allowed in either. The spelling is written out
    exactly as it stands, so one that would unbalance the line is refused here rather than
    handed to a compiler: no whitespace, no quote of its own - the quoted form is written
    bare - and, for the angle form, exactly one pair of angle brackets wrapping the whole
    name.
    """


AnyType = Annotated[StructType | ScalarType | ExternalType, Field(discriminator="type")]
"""Any entry of a types file, told apart by its required ``type``.

Discriminated on a stated key rather than inferred from which other keys are present, for the
reason the member shapes already give: a file that omits a key by mistake should be told which
shape it failed to describe, not silently become another one.
"""

_TYPE: Final[TypeAdapter[AnyType]] = TypeAdapter(AnyType)
"""The union an entry validates against, built once: compiling a discriminated union's schema is
not free, and every question about a type asks it."""


def scalar_conversion(entry: object) -> Conversion | None:
    """The conversion the type written as ``entry`` fixes for what names it, or ``None``.

    ``None`` for a structure, which fixes none, for an external type, which fixes nothing DDD
    can see, and for an entry the loader would not take: whether a type loads is its own file's
    finding, and what a declaration names is not told anything by it. Read through the model of
    the entry rather than by the key it is written under, so that what a question about a
    declaration is told of its type is what the analysis is told of it.
    """
    try:
        parsed = _TYPE.validate_python(entry)
    except ValidationError:
        return None
    return parsed.conversion if isinstance(parsed, ScalarType) else None


def type_problem(entry: Mapping[str, object]) -> str | None:
    """The first thing the project would refuse of a type's entry written like this, in one
    sentence, or ``None`` where it takes it: the model of its ``type`` first, and then, for a
    scalar type stating no limits, the rule of the analysis that asks nothing beyond the entry -
    the limits its datatype and conversion derive held finite, which the models take because they
    derive none. Stated limits are what the type fixes, and are finite.

    The question a change of a type has to ask of the entry *as it would leave it*, before it is
    planned, as :func:`~ddd.models.objects.definition_problem` is asked of a definition, which
    cannot be asked of an entry: it is discriminated by a ``kind`` no entry states. Either answer
    is a ``schema`` error, which no severity turns down, and a types file the loader refuses takes
    every type it declares with it. Said in the words ``ddd check`` files it in
    (:func:`~ddd.models.objects.first_refused`). What needs more of the project - a ``typename`` a
    member names that nobody declares, a structure nesting itself - stays a finding the analysis
    reports, and so does a structure member's own derived limits, held finite by the analysis as a
    scalar type's are: a structure's members are nothing a change of a type is planned for. The
    caller's mapping is read and not changed.

    :func:`ddd.type_plans.set_key` asks it of the entry as it stands as well as of the entry as the
    change would leave it, and refuses only an answer after that is not the one before: a type the
    analysis refuses already - a derived range past the largest float leaves its file loading -
    can still be changed, and mended, its refusal being its own and not the change's.
    """
    try:
        accepted = _TYPE.validate_python(entry)
    except ValidationError as error:
        return first_refused(error)
    if not isinstance(accepted, ScalarType):
        return None
    datatype = accepted.datatype
    if accepted.limits is not None or derived_range_is_finite(
        accepted.conversion, datatype.raw_min, datatype.raw_max
    ):
        return None
    return infinite_limits_message(datatype)


def check_distinct_type_names(entries: tuple[StructType | ScalarType | ExternalType, ...]) -> None:
    """Two entries of one list must not share a name.

    One rule for the two places a list of type entries can be written - a types file, and the
    ``types`` a component declares inline - so the second spelling of a name is refused where
    it is written, in either home. The same name declared by two *lists* is not this rule's
    business: that is ``duplicate-type``, reported with a note at the declaration kept.
    """
    seen: set[str] = set()
    for index, entry in enumerate(entries):
        if entry.name in seen:
            msg = f"type '{entry.name}' is already declared in this file"
            raise RefusedAtError(msg, index, "name")
        seen.add(entry.name)


class TypesFile(FileRoot):
    """Root object of a ``*.ddd.json`` type description.

    ``types`` is the top level key that makes this a types file rather than a project or a
    component file; DDD decides what a file is from that key alone, so exactly one of them
    appears here.
    """

    model_config = ConfigDict(title="DDD type description")

    types: tuple[AnyType, ...]
    """The types this file declares, and possibly none.

    A file declaring none loads, and is reported as ``empty-vocabulary``. A structure needs a
    member all the same: an empty structure is not c.
    """

    @field_validator("types")
    @classmethod
    def _type_names_are_distinct(cls, types: tuple[AnyType, ...]) -> tuple[AnyType, ...]:
        check_distinct_type_names(types)
        return types


def bitfield_range(datatype: Datatype, bits: int) -> tuple[Number, Number]:
    """The raw values a bitfield of that width holds, for deriving its limits.

    A two bit ``mode`` offered to a calibration tool as ``0 .. 65535`` is worse than no limits
    at all: the tool lets somebody enter a value the field cannot store, and the software reads
    back something else. The width is the only thing that says otherwise, and the description
    states it.

    A signed field spends one bit on the sign, so ``sint8 : 4`` runs ``-8 .. 7``. No clamp
    against the storage is needed: a member may not be wider than the datatype carrying it, and
    at exactly that width the two answers are the same one.
    """
    if datatype.info.is_signed:
        top = (1 << (bits - 1)) - 1
        return (-top - 1, top)
    return (0, (1 << bits) - 1)


def cannot_sign_extend(kind: ObjectKind, datatype: Datatype, bits: int | None) -> bool:
    """A signed bitfield of a variable the a2l describes as a ``CHARACTERISTIC``.

    A field of ``bits`` bits holds a signed number only once the bits read from its word are
    shifted down and sign extended, and the format has one place to say so: the
    ``BIT_OPERATION`` of a ``MEASUREMENT`` (the design's section 5). A ``CHARACTERISTIC`` has
    no such block, so nothing in the file could tell a tool the field is signed, and a record
    that reads it as unsigned would be a wrong answer dressed as output; the member is left
    out instead. A field of an unsigned datatype, a value member and a measurement are not
    affected.
    """
    return bits is not None and datatype.info.is_signed and kind is not ObjectKind.MEASUREMENT
