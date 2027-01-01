"""Resolving the data objects of a workspace and checking the interfaces for consistency.

This is the front end: it turns what the loader read into a :class:`~ddd.ir.DataDictionary`
and reports every disagreement on the way. It writes neither c nor a2l, but knows what each can
hold and what a description asks of each - the only thing it hands to the backends is the
dictionary.
"""

from __future__ import annotations

import dataclasses
import difflib
import math
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Final

from ddd.compare import (
    ComparedField,
    describe_condition,
    describe_references,
    differing,
    spell_out,
    where_the_tables_part,
)
from ddd.diagnostics import CHECKS, DiagnosticBag, Location, index_order, listed
from ddd.difflib_lock import ONE_THREAD_IN_DIFFLIB
from ddd.file_names import device_named
from ddd.ir import (
    ComponentDeclaration,
    DataDictionary,
    ResolvedComponent,
    ResolvedInstance,
    ResolvedLeaf,
    ResolvedMember,
    ResolvedObject,
    ResolvedRaster,
    ResolvedStruct,
)
from ddd.loading import LoadedComponent, LoadedRaster, LoadedType, Workspace
from ddd.models import (
    COUNTED_KINDS,
    IDENTITY_METHOD_PREFIX,
    MAX_ELEMENTS,
    MEMBER_OBJECT_KINDS,
    Axis,
    Conversion,
    Curve,
    DataObject,
    Datatype,
    Declaration,
    EnumConversion,
    ExternalType,
    IdentityConversion,
    LeafA2lOptions,
    Limits,
    Map,
    Member,
    ObjectKind,
    PointCounts,
    ScalarType,
    Scope,
    Shape,
    StringConversion,
    StructType,
    TableConversion,
    WrittenShape,
    bitfield_range,
    cannot_sign_extend,
    check_shape,
    check_string_member_shape,
    conversion_identity,
    conversion_interface_value,
    conversion_range,
    derived_range_is_finite,
    dimensions_problem,
    elements_problem,
    format_number,
    format_shape,
    infinite_limits_message,
    is_a2l_keyword,
    is_above,
    is_below,
    is_reserved_identifier,
    largest_term,
    physical_range,
    raw_reading,
    reads_outside,
    refuse_string_misuse,
    resolve_export,
    spelled_dimensions,
    stored_counts,
    string_type_problem,
    written_elements_problem,
)
from ddd.models.common import InitProblem, first_fall, init_problem
from ddd.models.component import same_condition
from ddd.models.reserved import (
    C_KEYWORDS,
    external_header_key,
    names_a_c_library_header,
    reserved_by_c,
)
from ddd.plugins import resolve_blocks, run_check_hooks

_A2L_MAX_DIMENSIONS = 3
"""Dimensions ``MATRIX_DIM`` can carry in the a2l version DDD writes (ASAP2 1.6.1)."""
_A2L_MAX_COUNT = 65535
"""The largest number of elements ``MATRIX_DIM``, ``NUMBER`` and ``MaxAxisPoints`` can state: each
is a ``uint`` in ASAP2 1.6.1 (table 5), two bytes."""
_MEMBER_STRING_SIZE_FIELDS = "MATRIX_DIM of a measurement or the NUMBER of a characteristic"
"""The fields a string member's size reaches: its record is a measurement in a measurement
variable and a characteristic in a calibrated one, and the member is named once for both."""
_A2L_MAX_STRING = 255
"""``MAX_STRING`` of ASAP2 1.6.1, table 5: the longest ``string``, a ``LongIdentifier`` and a
``SYMBOL_LINK``'s symbol name included."""
_A2L_MAX_IDENT = 1024
"""``MAX_IDENT``: the longest ``ident``, which a record's name is."""
_A2L_MAX_PARTIAL_IDENT = 128
"""``MAX_PARTIAL_IDENT``: the longest part of an ``ident`` between its dots, an index counted
within the part."""

_MAX_TYPE_NESTING = 64
"""How many levels of structure DDD reads.

A level is one structure: a structure whose members all hold values is one level deep, and
one nesting an *n* level structure is *n* + 1 - a scalar, an external type and a name nobody
declares are not structures and add no level. The limit exists because the walks over a
structure descend one call per level, so a chain a few hundred deep ends the run in python's
``RecursionError`` - a traceback rather than a finding - and no c compiler would accept the
generated header anyway.
"""

_LENGTH_RULE = "a dimension is a whole number of at least 1"
"""What a constant has to be to dimension anything, said the same way at every site.

A constant is a named number and the vocabulary constrains it no further, because most of
what a project names - a gain, an offset, a count that happens to be none - is emitted and
never dimensions anything. So the size rule lives here, at the only use that needs it, and
is applied where the shape names the constant rather than where it is declared.
"""


def _is_length(value: int | float) -> bool:
    """Whether a constant's value is a length an array can have.

    The same rule :data:`~ddd.models.objects.Dimension` applies to a dimension written as a
    literal, asked of one written as a name: whole, because storage is counted in elements,
    and at least 1, because an array of no elements is no array.
    """
    return isinstance(value, int) and value >= 1


_MAX_LEAVES = 100_000
"""How many leaves an array of structures contributes.

A leaf is one value member of one element, and it reaches the dictionary as an object of its
own, the a2l as a record of its own and ``ddd list`` as a row of its own, because no single
address describes ``cell[0].raw`` and ``cell[1].raw`` at once. Far below
:data:`~ddd.models.MAX_ELEMENTS`, and for the reason the two differ in the outputs: an array
of values is one declaration and one ``MATRIX_DIM`` however long it is, where an array of
structures costs the outputs one entry per member per element.
"""

_INT_MIN, _INT_MAX = -(2**31), 2**31 - 1
"""Range of a c ``int`` on the 32 bit targets DDD generates for; bounds every enumerator."""


@dataclass(frozen=True, slots=True)
class _Storage:
    """The raw values a value's storage holds, and how a finding names that storage.

    A bitfield is why this is not simply a :class:`~ddd.models.Datatype`: two bits of a
    ``uint8`` hold 0 to 3, and a finding phrased as the datatype told the reader that 5 does
    not fit into a byte - a claim they know to be false, about a member whose real bound is
    written two keys away. The c ``int`` every enumerator has to be representable in is the
    third of these, and is a bound with no datatype at all.
    """

    phrase: str
    raw_min: float
    raw_max: float

    @classmethod
    def of(cls, datatype: Datatype) -> _Storage:
        """What a whole datatype holds, named by the datatype."""
        return cls(datatype.value, datatype.raw_min, datatype.raw_max)

    @classmethod
    def of_member(cls, member: Member) -> _Storage:
        """What a member holds: its bitfield's range, or its datatype's."""
        assert member.datatype is not None
        if member.bits is None:
            return cls.of(member.datatype)
        raw_min, raw_max = bitfield_range(member.datatype, member.bits)
        return cls(f"the {member.bits}-bit field of {member.datatype.value}", raw_min, raw_max)


_C_INT: Final = _Storage("a c 'int', which every enumerator has to", _INT_MIN, _INT_MAX)
"""The bound C11 6.7.2.2 puts on every enumerator, phrased for the finding that reports it."""

_INIT_VALUES_NAMED: Final = 3
"""How many further init values a folded ``init-invalid`` spells beside the first.

Enough to show that a table holds more than one wrong number and what kind of numbers they
are; the count beside them says how many there are in all. A table is initialised with
thousands of values and the finding has to stay a line."""

_EXPECTED_KIND: Final = {
    "axis": ObjectKind.AXIS,
    "x_axis": ObjectKind.AXIS,
    "y_axis": ObjectKind.AXIS,
    "input": ObjectKind.MEASUREMENT,
}
"""What each reference key of :attr:`~ddd.models.objects.DataObject.references` must name.

Every key a definition can carry is in here, because a reference whose kind nothing checks
would reach the a2l as an ``AXIS_PTS_REF`` pointing at a table, which a calibration tool
accepts and then misreads."""


def _describe_shape(definition: DataObject) -> str:
    shape = definition.declared_shape
    if shape is None:
        return "from the axes"
    return format_shape(shape) or "scalar"


def _describe_limits(definition: DataObject) -> str:
    low, high = definition.physical_limits().as_tuple()
    return f"[{format_number(low)}, {format_number(high)}]"


def _range_held(conversion: Conversion, raw_min: float, raw_max: float) -> tuple[float, float]:
    """The range stated limits are held to under ``conversion``, from the raw ends of the storage.

    An enumeration's span in the whole numbers its least and greatest enumerators are, which
    nothing computed, so that ``limits-out-of-range`` holds a limit to it exactly, as to an
    integer's raw end under the identity; any other conversion's derived range, a table's the
    least and the greatest of its physical values as they are written.
    :func:`~ddd.models.physical_range` gives an enumeration's span as floats, the limits a
    dictionary carries.
    """
    if isinstance(conversion, EnumConversion):
        return min(conversion.values), max(conversion.values)
    return physical_range(conversion, raw_min, raw_max)


_DDDS_OWN_NAMESPACE: Final = (
    "no generated file holds a scalar type's name, and DDD keeps a project's types in one "
    "namespace with its variables and its constants, a rule of its own"
)
"""Why ``name-collision`` refuses a variable or a constant named like a scalar type: no c is
written of the type, so the reason is DDD's, as a double underscore's is."""


def _type_held(entry: LoadedType) -> tuple[str, str | None]:
    """A declared type's kind, as ``name-collision`` names it, and what declares its name in the
    generated c: the shipped types header a structure's, as a typedef, and its own header an
    external type's; ``None`` for a scalar type, whose name no generated file holds
    (:data:`_DDDS_OWN_NAMESPACE`)."""
    if entry.structure is not None:
        return "a structure", "the shipped types header makes that a typedef name"
    if entry.external is not None:
        return "an external type", "its header declares that name"
    return "a scalar type", None


def _named_type(ref: DeclarationRef) -> str:
    """The scalar type a declaration names, whose datatype, unit, conversion and limits it was
    resolved with: a declaration only has :attr:`DeclarationRef.resolved` by naming one."""
    named = ref.declaration.definition.declared_type
    assert named is not None
    return named


def _as_written(value: float | int | bool) -> str:
    """An init value spelled as the file wrote it: a truth value as json spells one, ``true`` or
    ``false``, where :func:`format_number` spells the count it stands for."""
    if isinstance(value, bool):
        return "true" if value else "false"
    return format_number(value)


def points_not_rising(name: str, points: Sequence[float | int | bool]) -> str | None:
    """What ``init-invalid`` says of the points of axis ``name`` where they do not rise strictly,
    naming the first that is not above the one before it, and that one; ``None`` where each is.

    Which point that is is :func:`~ddd.models.common.first_fall`'s. ``ddd gui``'s values grid
    refuses in this sentence a change that would leave the points of an axis not rising where they
    rose before it: the sentence the check files of the points once they are written.
    """
    fall = first_fall(points)
    if fall is None:
        return None
    return _not_rising(
        name,
        f"[{fall - 1}] is {_as_written(points[fall - 1])} and [{fall}] is "
        f"{_as_written(points[fall])}",
    )


def _not_rising(name: str, said: str) -> str:
    """The sentence ``init-invalid`` files of the points of axis ``name`` that do not rise,
    ``said`` saying where."""
    return f"the points of axis '{name}' do not rise strictly: {said}"


def _not_invertible(names: Sequence[str], conversion: TableConversion) -> str | None:
    """What ``table-not-invertible`` says of ``names``, the object or the records of a member that
    read their values by ``conversion``, or ``None`` where each physical value of the table comes
    from one raw value alone (:meth:`~ddd.models.TableConversion.ambiguous_points`)."""
    ambiguous = conversion.ambiguous_points()
    if ambiguous is None:
        return None
    first, second = ambiguous
    before, after = (format_number(conversion.points[at][1]) for at in ambiguous)
    if conversion.interpolate:
        why = (
            f"must rise or fall throughout, and points[{first}] states {before} before "
            f"points[{second}] states {after}"
        )
    else:
        why = f"must differ, and points[{first}] and points[{second}] both state {after}"
    return (
        f"a calibration tool cannot turn a value entered for {listed(names)} back into one raw "
        f"value: the physical values of {'their' if len(names) > 1 else 'its'} conversion "
        f"table {why}"
    )


type _InitFault = tuple[list[float | int | bool], Callable[[Any], str], str]
"""The values of an init wrong in one way, how they are spelled, and what is said of them."""


def _init_by_fault(
    definition: DataObject, values: Sequence[float | int | bool]
) -> tuple[list[_InitFault], list[float | int | bool]]:
    """The values of a numeric init sorted by the way each is wrong for its storage, in the
    order ``init-invalid`` reports them, and the values the storage holds as they are written.

    One reading of what the storage holds, for the check that refuses the rest and for
    ``init-outside-limits``, which weighs only the values held: a value is wrong in the first
    way that holds of it, and one finding rather than two. The way is
    :func:`~ddd.models.common.init_problem`'s, the rule ``ddd gui``'s values grid refuses a value
    by too; what is said of each way, and how its values are spelled, is the check's own.
    """
    datatype = definition.storage
    # One pass, each list in the order the init writes its values.
    held: list[float | int | bool] = []
    refused: list[float | int | bool] = []
    wrong: dict[InitProblem, list[float | int | bool]] = {way: [] for way in InitProblem}
    for value in values:
        way = init_problem(value, datatype)
        if way is None:
            held.append(value)
        else:
            refused.append(value)
            wrong[way].append(value)
    if datatype is Datatype.BOOLEAN:
        # Spelled the way it was written, for the reason the integer case below is:
        # format_number renders 2.0 as "2", so the refusal read as a complaint about a
        # whole number nobody had written - and 1.0 as "1", the spelling it is refused for.
        # Every way a value is wrong for a boolean is one finding: it is no truth value.
        return [(refused, repr, "is not a valid bool")], held
    faults: list[_InitFault] = [
        (
            wrong[InitProblem.TRUTH_VALUE],
            _as_written,
            f"is written as a truth value, "
            f"but '{definition.name}' has the numeric datatype {datatype.value}",
        )
    ]
    if datatype.is_integer:
        # format_number renders 2.0 as "2", which would read as a contradiction, so the
        # value is spelled the way it was written in the file.
        faults.append(
            (
                wrong[InitProblem.FRACTION],
                repr,
                f"is written as a fractional number, "
                f"but '{definition.name}' has the integer datatype {datatype.value}",
            )
        )
    low, high = datatype.raw_min, datatype.raw_max
    faults.append(
        (
            wrong[InitProblem.OUT_OF_RANGE],
            format_number,
            f"does not fit into {datatype.value} ({format_number(low)} .. {format_number(high)})",
        )
    )
    # Inside the magnitude the datatype states and past the precision it has, so a check of the
    # range cannot see it: the value the storage would hold is zero, which is not the value the
    # description states, and the generated c says so out loud - a float32 literal that rounds
    # to zero is `-Werror=overflow`, the warning set the artefacts page verifies with.
    faults.append(
        (
            wrong[InitProblem.ROUNDS_TO_ZERO],
            format_number,
            f"rounds to zero in {datatype.value}, which holds no magnitude that small",
        )
    )
    return faults, held


def _conversion_value(definition: DataObject) -> object:
    """What two declarations of one object have to agree on in their conversion.

    ``None`` for a structured declaration: the type carries the meaning, so there is no
    conversion here to disagree about, and every declaration of the object says the same
    nothing. Otherwise :func:`~ddd.models.conversion.conversion_interface_value`, which
    :mod:`ddd.variable_keys` groups the panel of ``ddd gui``'s values by too, so the checker
    and the panel cannot disagree about what counts as one conversion.
    """
    conversion = definition.conversion
    if conversion is None:
        return None
    return conversion_interface_value(conversion)


# What every component sharing an object has to agree on: a disagreement is an error.
_INTERFACE_FIELDS: tuple[ComparedField[DataObject], ...] = (
    ComparedField("kind", lambda d: d.kind.value, lambda d: d.kind.value),
    ComparedField(
        "datatype",
        lambda d: str(d.datatype if d.datatype is not None else d.typename),
        lambda d: str(d.datatype if d.datatype is not None else d.typename),
    ),
    ComparedField("unit", lambda d: d.unit, lambda d: f"'{d.unit}'"),
    ComparedField("shape", lambda d: d.declared_shape, _describe_shape),
    ComparedField(
        "conversion",
        _conversion_value,
        lambda d: d.conversion.describe() if d.conversion is not None else "none",
        detail=lambda mine, theirs: where_the_tables_part(mine.conversion, theirs.conversion),
    ),
    # ``limits`` are not in the table: a declaration may omit them, so the resolved answer is
    # not always the reference declaration's - see :meth:`_Analysis._limits_reference`, which
    # settles whose stated limits count and compares every other stated set against those.
    ComparedField(
        "references", lambda d: d.references, lambda d: describe_references(d.references)
    ),
    # Not optional, unlike limits, and it cannot be: the key is required on every definition,
    # so there is no silence to interpret. Every component that reads the object gets the
    # qualifier in its own header, which means every description of it has to agree.
    ComparedField("volatile", lambda d: d.volatile, lambda d: str(d.volatile).lower()),
)

# What only shapes the generated a2l entry: the producer wins, the others get a warning that
# says so. Two fields are left, and the two that used to sit here left for opposite reasons.
#
# ``init`` is a claim over somebody else's storage rather than a losing opinion, so stating one
# in a consumer is refused outright as ``consumer-storage``. ``volatile`` went the other way:
# it reaches every consumer's header as a type qualifier and tells their code whether the value
# can change under it, which makes it interface, and a disagreement an error.
#
# What is left of the a2l block is presentation - a format string, a display name - where two
# values genuinely cannot both be used and there is no reason to stop a build over it.
# ``export`` is not among them: any component may ask for an object to reach the a2l, so two
# declarations differing about it are not disagreeing - see
# :func:`~ddd.models.objects.resolve_export`. Both fields are optional, and only two *stated*
# answers can disagree. Unlike ``limits``, which take a reader's stated set where the producer
# states none, they take the producer's silence for its answer: the a2l's presentation is the
# producer's alone, so a reader stating a field the producer leaves unstated reaches nothing,
# which ``presentation-ignored`` tells it.
_STORAGE_FIELDS: tuple[ComparedField[DataObject], ...] = (
    ComparedField(
        "a2l format",
        lambda d: d.a2l.format,
        lambda d: f"'{d.a2l.format}'",
        optional=True,
    ),
    ComparedField(
        "a2l display_identifier",
        lambda d: d.a2l.display_identifier,
        lambda d: f"'{d.a2l.display_identifier}'",
        optional=True,
    ),
)


@dataclass(slots=True)
class _EnumRegistry:
    """Every enum of the project, and the c identifiers its enumerators occupy.

    The enumerators matter beyond their own enum: they are emitted into one shared header
    and live in c's ordinary identifier namespace, so two enums contributing the same
    enumerator - or an enumerator with the same name as a variable - produce a header that
    does not compile.
    """

    by_name: dict[str, tuple[EnumConversion, Location]] = dataclasses.field(default_factory=dict)
    """The copy of each enum every output carries, and where its enumerators were first stated.

    An enum has one list of enumerators, the one it is first met with: a declared type's before a
    component's, the types by their names, the components in load order. A later copy stating the
    same list takes the place of the one kept where it documents more of it, and one stating
    another is ``enum-conflict``, which a project may relax: the header still declares the enum
    once, so everything an output says of it is taken from here (:meth:`_Analysis._carrying`).
    """
    enumerators: dict[str, tuple[str, Location]] = dataclasses.field(default_factory=dict)
    """Enumerator name -> (name of the enum that introduced it, where it was declared)."""

    def first(self, conversion: Conversion) -> tuple[EnumConversion, Location] | None:
        """The enumerators an object under ``conversion`` is described by where they are not the
        ones ``conversion`` states, and the place that states them.

        ``None`` for a copy that states the enum's one list itself, the first to state it among
        them, and for a conversion that is no enum. The first copy of an enum is registered before
        a later one is asked about, so what is weighed against its list while the declarations are
        still being read is weighed against the list the outputs carry in the end.
        """
        if not isinstance(conversion, EnumConversion):
            return None
        known = self.by_name.get(conversion.name)
        if known is None or conversion_identity(known[0]) == conversion_identity(conversion):
            return None
        return known


@dataclass(frozen=True, slots=True)
class _A2lScope:
    """What the members a walk came down through ask of the a2l for everything below them.

    The innermost member that states a thing wins for its own subtree. ``export`` is the
    exception: a member kept out keeps its whole subtree out, and nothing below it brings a
    leaf back.
    """

    exported: bool = True
    format: str | None = None
    shown: str | None = None
    """The path walked so far as the a2l displays it: each member naming a structure that states
    a ``display_identifier`` stands in it by that identifier; none when no member above does."""
    display_source: int = -1
    """Where the innermost member stating a display identifier sits in the chain."""


type _MemberPaths = dict[tuple[str, int], list[str]]
"""For a member declaration - the name of its structure and its position there - the paths of the
records it makes, in the order the walk meets them."""


@dataclass(frozen=True, slots=True)
class _MembersTold:
    """The members of a structured variable a finding is made of, once per member declaration and
    not once per record, as the walk gathers them beside its leaves (:meth:`_Analysis._flatten`).
    """

    unsigned: _MemberPaths = field(default_factory=dict)
    """The signed bitfields of a parameter, which the a2l leaves out because a ``CHARACTERISTIC``
    cannot sign-extend them (:func:`~ddd.models.cannot_sign_extend`)."""

    tables: _MemberPaths = field(default_factory=dict)
    """The members of a parameter the a2l carries under a table of points: a calibration tool turns
    a value entered for one back into a raw value, which the table has to allow."""


@dataclass(frozen=True, slots=True)
class _Cause:
    """Why a type is unusable: the check that says so, whether it was reported, and where."""

    check: str
    reported: bool
    location: Location


@dataclass(frozen=True, slots=True)
class DeclarationRef:
    """One declaration, together with the component it belongs to."""

    owner: LoadedComponent
    index: int
    declaration: Declaration
    resolved: DataObject | None = None
    """The definition with the type it names filled in, once that has been worked out.

    Everything downstream reads :attr:`definition` and never learns that a type was involved,
    which is what keeps the comparison tables, the backends and ``compare`` untouched by the
    feature.
    """

    @property
    def component_name(self) -> str:
        return self.owner.name

    @property
    def scope(self) -> Scope:
        return self.declaration.scope

    @property
    def definition(self) -> DataObject:
        return self.declaration.definition if self.resolved is None else self.resolved

    @property
    def name(self) -> str:
        return self.declaration.definition.name

    @property
    def condition(self) -> str | None:
        return self.declaration.condition

    @property
    def key(self) -> tuple[str, int]:
        """What identifies the declaration across the run: its component and its index."""
        return (self.component_name, self.index)

    def location(self, suffix: str = "") -> Location:
        return self.owner.declaration_location(self.index, suffix)


def _size_field(kind: ObjectKind, conversion: Conversion | None) -> str:
    """The field of ASAP2 1.6.1 the record of a plain object states its size in.

    ``MaxAxisPoints`` for an axis. A string is a ``CHARACTERISTIC`` of type ``ASCII`` with a
    ``NUMBER`` where it is calibration data, and a measurement stays the byte array it is, with
    the ``MATRIX_DIM`` every other array has.
    """
    if kind is ObjectKind.AXIS:
        return "MaxAxisPoints"
    if isinstance(conversion, StringConversion) and kind is not ObjectKind.MEASUREMENT:
        return "NUMBER"
    return "MATRIX_DIM"


def _is_local(producer: DeclarationRef | None) -> bool:
    """Whether the object is one component's alone: its producing declaration says so.

    One question, one answer, for the two shapes a variable comes in: a plain one resolves
    through :class:`Variable` and a structured one is built without it, and the two spelled
    it out apart - so a rule stated once about what ``local`` means was a rule to keep in
    step twice. It is what the generated header hides from every other component, and what
    ``local-conflict`` is about.
    """
    return producer is not None and producer.scope is Scope.LOCAL


def _resolved_raster(producer: DeclarationRef | None, definition: DataObject) -> str | None:
    """The raster of a variable: the producing declaration's own key, else its component's.

    Two authored levels and no third: the producer's own key wins, the producing component's
    default answers for everything it did not single out, and a variable nobody gave a raster
    keeps none. A consumer's default is not consulted at all - the raster follows the
    producer, because it is the producing task that updates the value - and a calibration
    object takes no default, since no daq list carries one.

    A plain variable resolves through :class:`Variable` and a structured one does not go
    through it at all, so the rule lives here rather than in either: it is the central claim
    of the feature and has one edit site.
    """
    if definition.raster is not None:
        return definition.raster
    if producer is None or definition.is_calibration:
        return None
    return producer.owner.component.raster


def _resolved_point_counts(
    producer: DeclarationRef | None, definition: DataObject, default: PointCounts
) -> PointCounts:
    """Where a table keeps its point counts: its producing component's say, else the project's.

    Only a curve, a map or an axis has counts to keep. The reader's component is not consulted,
    for the reason it is not for a raster: the convention follows the code that defines the
    table, and every reader of it is handed the same bytes.
    """
    if definition.kind not in COUNTED_KINDS:
        return PointCounts.NONE
    stated = producer.owner.component.point_counts if producer is not None else None
    return stated if stated is not None else default


@dataclass(frozen=True, slots=True)
class Variable:
    """A resolved data object: one storage location plus all its users."""

    name: str
    definition: DataObject
    """The effective definition, taken from the producing component."""

    shape: Shape
    """The resolved array shape, fully numeric; for a curve or map it comes from the axes."""

    dimensions: WrittenShape
    """The same shape as the producer spells it: numbers, or names of declared constants.

    For a curve or a map the spelling of the axis's ``size`` carries over, because the axis
    is where that dimension is written down.
    """

    limits: Limits
    """The resolved physical limits: the producer's stated ones, else the first stated set
    in load order, else the range the datatype and the conversion imply."""

    producer: DeclarationRef | None
    declarations: tuple[DeclarationRef, ...]
    condition: str | None
    extensions: dict[str, dict[str, Any]]
    point_counts: PointCounts
    """Where this table keeps its point counts; ``none`` for a kind that keeps none."""

    @property
    def is_local(self) -> bool:
        return _is_local(self.producer)

    @property
    def consumers(self) -> tuple[str, ...]:
        return tuple(
            sorted(ref.component_name for ref in self.declarations if ref.scope is Scope.INPUT)
        )

    @property
    def exported(self) -> bool:
        """Whether the a2l carries this object, asked of every component that declares it."""
        return resolve_export(ref.definition.a2l.export for ref in self.declarations)

    @property
    def raster(self) -> str | None:
        """The raster of the producing declaration, else its component's default."""
        return _resolved_raster(self.producer, self.definition)

    def resolve(self) -> ResolvedObject:
        """The public form of this variable, as the backends receive it."""
        definition = self.definition
        return ResolvedObject(
            name=self.name,
            id=definition.id,
            extensions=self.extensions,
            kind=definition.kind,
            datatype=definition.datatype,
            description=definition.description,
            unit=definition.unit,
            conversion=definition.conversion,
            limits=self.limits,
            shape=self.shape,
            dimensions=self.dimensions,
            init=definition.init,
            volatile=definition.volatile,
            section=definition.section,
            raster=self.raster,
            point_counts=self.point_counts,
            condition=self.condition,
            references=definition.references,
            owner=self.producer.component_name if self.producer else None,
            consumers=self.consumers,
            local=self.is_local,
            # The producer's presentation, but everybody's answer on whether to export: the
            # resolved block therefore states export outright, so a backend never has to know
            # that "unstated" once meant "yes".
            a2l=definition.a2l.model_copy(update={"export": self.exported}),
        )


def analyze(workspace: Workspace, bag: DiagnosticBag) -> DataDictionary:
    """Run every consistency check and resolve the data objects of the project."""
    return _Analysis(workspace, bag).run()


def _element_paths(dimensions: Shape) -> list[str]:
    """``()`` -> ``['']``; ``(2,)`` -> ``['[0]', '[1]']``; ``(2, 2)`` -> the four in c order.

    Only an array *of structures* is spread out this way. An array of values keeps one leaf and
    is described by a ``MATRIX_DIM``, but the members of ``cell[0]`` and ``cell[1]`` sit a whole
    structure apart, so no single record can describe both.
    """
    paths = [""]
    for size in dimensions:
        paths = [f"{prefix}[{index}]" for prefix in paths for index in range(size)]
    return paths


def _ordered_structures(declared: dict[str, LoadedType]) -> list[LoadedType]:
    """The structures, each after every structure it nests.

    c needs a nested structure to be complete before the one containing it, and a template that
    loops over the list has to be able to write them out as they come - jinja cannot sort them.
    Alphabetical order does not do it: ``Sensor_t`` sorts before ``Status_t`` and nests it.

    A depth first walk in name order, so the result is stable whichever way the includes
    happened to expand. A cycle is reported by :meth:`_Analysis._check_types` and the
    structures on it are still listed here, as every declared structure is: the walk carries
    the names it is still following and does not follow one of them a second time, so a cycle
    costs it nothing, and ``type-cycle`` is an error, which is what stops a template from
    looping over a dictionary nothing can be generated from. A ``--force`` run that writes the
    header anyway writes a structure that names the one holding it, and the compiler says so.

    Walked with an explicit stack rather than by recursion, because this one runs over every
    declared type - the ones :data:`_MAX_TYPE_NESTING` refused included, since they still
    reach the dictionary as declarations - and so cannot lean on that cap the way the walks
    inside the analysis do.
    """
    ordered: list[LoadedType] = []
    placed: set[str] = set()
    walking: set[str] = set()
    stack: list[tuple[str, Iterator[str]]] = []

    for start in sorted(declared):
        if start in placed:
            continue
        walking.add(start)
        stack.append((start, iter(_nested_names(declared[start]))))
        while stack:
            name, pending = stack[-1]
            nested = next(pending, None)
            if nested is None:
                stack.pop()
                walking.discard(name)
                entry = declared[name]
                if entry.structure is not None:
                    ordered.append(entry)
                placed.add(name)
            elif nested in declared and nested not in placed and nested not in walking:
                walking.add(nested)
                stack.append((nested, iter(_nested_names(declared[nested]))))
    return ordered


def _nested_types(entry: LoadedType) -> list[tuple[int, Member, str]]:
    """The members of a structure that name a type, with their position.

    A member whose datatype is one of the base ones names nothing, and a scalar type nests
    nothing either - only a structure has members of its own. Both are told apart by the caller,
    which has the declared types to hand; here the question is only which members name a name.
    """
    structure = entry.structure
    if structure is None:
        return []
    return [
        (index, member, member.typename)
        for index, member in enumerate(structure.members)
        if member.typename is not None
    ]


def _nested_names(entry: LoadedType) -> list[str]:
    """The names the members of a structure nest, in the order the members are written."""
    return [nested for _, _, nested in _nested_types(entry)]


def _nesting_cycle(
    start: str,
    declared: dict[str, LoadedType],
    settled: set[str],
    reaching: dict[str, tuple[str, ...]] | None = None,
) -> tuple[str, ...]:
    """The chain of nested structures leading from ``start`` back to a name already on it.

    Returns the cycle itself rather than a bare yes, because the chain is the only useful part
    of the finding: ``A -> B -> C -> A`` says which member to remove, where "A is recursive"
    leaves the reader to work out how. An undeclared name met on the way has no members to
    follow and is not one; it is reported as ``unknown-type``.

    ``start`` is a declared name - the walk is run once per declared type, and each name is
    walked once between them. Walked with an explicit stack, because the chain leading *into* a
    cycle is as long as somebody wrote it:
    a type that nests itself has no depth at all, so :data:`_MAX_TYPE_NESTING` refuses nothing
    here and a recursive walk would run out of stack before it found the cycle to report.

    Nesting is not a tree, though: two members of one structure can nest the same name, which
    doubles as a route to whatever *it* nests, and so on - so sharing a few levels deep costs
    as much again as walking it out in full would for each route, and enough levels of it is
    exponential. ``settled`` is what stops that: the classic three-colour walk's black, a name
    added to it only once every name it nests, however deep, has been walked without meeting
    the chain that was open at the time. A settled name can never be *on* a cycle - reaching
    one from it would mean that walk had met the chain first, rather than running out of names
    to try - so it is skipped wherever it is met rather than walked again. It is the caller's
    to keep, and shared rather than made fresh here, because the sharing this guards against is
    not only within one ``start``'s own walk: :meth:`_Analysis._check_types` keeps one
    ``settled`` across every ``start`` in its pass, so a name one type's search has already
    cleared is not walked again from the next. A cycle only reachable from that next type is
    still found regardless - reaching it at all means walking its members, and a name only
    joins ``settled`` once its own walk found none, so nothing on an unreported cycle ever is.
    ``on_chain`` mirrors ``chain`` for the plainer reason that a long chain with nothing shared
    to remember still walks every name on it once: searching the list for each of those cost
    the square of the chain's length, where a set costs one.

    What ``settled`` cannot hold is a name that is on a cycle, or runs into one: it is not clean,
    and a walk that reaches it has a cycle to report, not a name to skip. Each of those was walked
    again by every start that reached it - a ring of N structures was N walks of N, and a chain of
    N into a ring the same - so a caller that passes ``reaching`` has every name on the chain
    noted there when a cycle is returned: the names on the cycle and those leading into it, each
    mapped to that cycle, the one tuple for all of them. A walk that meets such a name returns
    its cycle at once, and a start that is one does so at the member that led it there, after
    skipping any it had settled or that nobody declares. The names walked before the chain
    turned toward the cycle have been walked clean, so the cycle a name reaches is the one a
    walk from it would have met first.
    """
    chain: list[str] = [start]
    on_chain: set[str] = {start}
    stack: list[Iterator[str]] = [iter(_nested_names(declared[start]))]
    while stack:
        nested = next(stack[-1], None)
        if nested is None:
            stack.pop()
            name = chain.pop()
            on_chain.discard(name)
            settled.add(name)
        elif nested in on_chain:
            cycle = (*chain[chain.index(nested) :], nested)
            return _reaching(cycle, chain, reaching)
        elif nested in settled:
            continue
        elif reaching is not None and nested in reaching:
            return _reaching(reaching[nested], chain, reaching)
        elif nested in declared:
            chain.append(nested)
            on_chain.add(nested)
            stack.append(iter(_nested_names(declared[nested])))
    return ()


def _reaching(
    cycle: tuple[str, ...], chain: list[str], reaching: dict[str, tuple[str, ...]] | None
) -> tuple[str, ...]:
    """``cycle``, noted as what each name of ``chain`` reaches, where a caller keeps the notes."""
    if reaching is not None:
        for name in chain:
            reaching.setdefault(name, cycle)
    return cycle


def _nesting_depths(declared: dict[str, LoadedType]) -> tuple[dict[str, int], set[str]]:
    """How many levels deep each declared type nests, and separately, which never bottom out.

    Levels as :data:`_MAX_TYPE_NESTING` counts them: a structure whose members all hold values
    is one level, a structure nesting an *n* level structure is *n* + 1, and anything that is
    not a structure - a scalar, an external type, a name no file declares - is no level at
    all. A type that nests itself, however far down, is left out of the depths rather than
    given a number: it has no bottom, it is reported as ``type-cycle``, and a second finding
    about it would say the same mistake twice under another identifier. It is put in the
    second set instead, together with every type that nests it - the mark travels outwards as
    each name on the path is popped - because that fact matters beyond the finding: a walk
    that does not know to stop at a cyclic type has as little a bottom to reach as the type
    does. Returned rather than resolved into a finding here, because that is
    :meth:`_Analysis._refuse_deep_nesting`'s to make - this function only answers the question
    its name asks.

    Walked with an explicit stack, for the very reason the answer is wanted: a recursive walk
    over a chain deep enough to be worth reporting is the traceback this exists to prevent.
    """
    depths: dict[str, int] = {}
    cyclic: set[str] = set()
    stack: list[tuple[str, Iterator[str]]] = []

    for start in sorted(declared):
        if start in depths or start in cyclic:
            continue
        chain: set[str] = {start}
        stack.append((start, iter(_nested_names(declared[start]))))
        while stack:
            name, pending = stack[-1]
            nested = next(pending, None)
            if nested is None:
                stack.pop()
                chain.discard(name)
                names = _nested_names(declared[name])
                if any(found in cyclic for found in names):
                    # Whatever reaches a cycle has no bottom either, so the mark travels up
                    # the chain as each name on it is popped.
                    cyclic.add(name)
                elif declared[name].structure is None:
                    depths[name] = 0
                else:
                    depths[name] = 1 + max((depths.get(n, 0) for n in names), default=0)
            elif nested in chain:
                cyclic.add(nested)
            elif nested in declared and nested not in depths and nested not in cyclic:
                chain.add(nested)
                stack.append((nested, iter(_nested_names(declared[nested]))))
    return depths, cyclic


def _repeats(loaded: LoadedComponent) -> dict[int, int]:
    """Where a repeated declaration's name was first declared, by the repeat's own index.

    A component declaring one name twice is ``duplicate-declaration``, and the second copy
    is ignored for the rest of the run - by every check, which is what this answers for.
    Decided on the name alone, before anything resolves: a second copy of a name whose first
    copy could not resolve is still a second copy. Read by the checks that walk a component's
    interface of their own - its units, its sections, its rasters - so that a copy nothing
    reads is not answered with a list of mistakes in it, none of which the reader can fix
    other than by deleting the copy the first finding already names.
    """
    first: dict[str, int] = {}
    repeats: dict[int, int] = {}
    for index, declaration in enumerate(loaded.component.interface):
        name = declaration.definition.name
        if name in first:
            repeats[index] = first[name]
        else:
            first[name] = index
    return repeats


def _resolve_component(loaded: LoadedComponent, kept: set[tuple[str, int]]) -> ResolvedComponent:
    """The component and its interface, in the order the author wrote it.

    Only the declarations the analysis kept. One that was dropped - a duplicate of an
    earlier one, an unknown type or constant, a poisoned structure, a curve over a dropped
    axis - is left out here exactly as it was left out of resolution, so a consumer of
    ``declarations`` never meets a name that no ``objects`` or ``instances`` entry answers.
    """
    declarations = []
    for index, declaration in enumerate(loaded.component.interface):
        if (loaded.name, index) not in kept:
            continue
        declarations.append(
            ComponentDeclaration(
                name=declaration.definition.name,
                scope=declaration.scope,
                condition=declaration.condition,
            )
        )
    return ResolvedComponent(
        name=loaded.name,
        description=loaded.component.description,
        source=loaded.path.name,
        declarations=tuple(declarations),
    )


class _Analysis:
    """One run of the checks over one workspace.

    The findings, the enums and the declarations of every component are state that nearly
    every check reads or adds to. Held here rather than handed from parameter to parameter,
    which is also what :class:`ddd.loading._Loader` does with the same problem: adding a
    check then means adding a method, not threading another argument through a call chain.
    """

    def __init__(self, workspace: Workspace, bag: DiagnosticBag) -> None:
        self._workspace = workspace
        self._bag = bag
        self._plugins = {plugin.name: plugin for plugin in workspace.plugins}
        """The plugins in play, by name; what resolves a block."""
        self._enums = _EnumRegistry()
        self._a2l_said: set[tuple[object, ...]] = set()
        """The findings about the a2l's names and limits already made, so that a member the
        analysis reaches once per instance is reported once."""
        self._types = {entry.name: entry for entry in workspace.types}
        """Every type the project declares, by name - structures and scalars alike."""
        self._constants = {entry.name: entry for entry in workspace.constants}
        """Every constant the project declares, by name; a shape names one of them."""
        self._nearest_type = _Suggestions(
            lambda: (*(datatype.value for datatype in Datatype), *sorted(self._types)),
            lambda named, candidates: _did_you_mean(named.lower(), candidates, cutoff=0.6),
        )
        """`` - did you mean 'uint16'?``, or nothing when nothing is close, for a type name
        written where none is declared.

        A mistyped base datatype dies in the contract - under ``datatype`` it is not one of
        the eleven, under ``typename`` a bare base name is refused - so what reaches here is
        the rest: a transposition like ``unit16`` written as a ``typename``, or a type name
        somebody misremembered. Both are answered by the same question, asked once for each
        spelling in a run, and of one sorted vocabulary."""
        self._nearest_constant = _Suggestions(
            lambda: sorted(self._constants),
            lambda named, candidates: _did_you_mean(named, candidates, cutoff=0.6),
        )
        """`` - did you mean 'PRESSURE_CELLS'?``, or nothing when nothing is close, for a
        constant written where none is declared.

        The cutoff is the type one: a constant is a full identifier rather than a short
        spelling like a unit, so a loose match would suggest names that share little more than
        a prefix."""
        self._poisoned_types: dict[str, _Cause] = {}
        """Types no variable can resolve as: they nest each other recursively, or a member
        of theirs, however deeply nested, names a type nobody declares or carries a
        conversion that was refused. The finding sits at the member or at the type; a
        declaration naming such a type is dropped, so nothing downstream reasons about a
        leaf it cannot have. Each carries the cause that poisoned it, so that a variable of
        the type can say, when the cause was silenced, what nobody reported."""
        self._unwalkable_types: set[str] = set()
        """A type no walk may descend into: it nests deeper than :data:`_MAX_TYPE_NESTING`,
        or it never bottoms out at all, which is what nesting a cycle means.

        Kept apart from the poison because it says a second thing about them that poison does
        not. Everything else that is unusable is unusable about its leaves - a walk over it
        terminates, and the alignment estimate for one still answers from the members it does
        understand - while these are the ones a walk cannot reach the bottom of at all: the
        over-deep ones because :data:`_MAX_TYPE_NESTING` is where DDD stops reading, the
        cyclic ones because there is no bottom to reach. Both are computed once, by
        :func:`_nesting_depths`, and every type nesting one of them is added here too, in
        :meth:`_refuse_deep_nesting` - the same walk-safety invariant a poisoned type gives
        the rest of the analysis, stated over "unwalkable" instead of "unusable"."""
        self._meanings: dict[tuple[str, int], tuple[Datatype, str, Conversion, Limits]] = {}
        """What each value member holds and how to read it, by its structure's name and its
        position there; filled as :meth:`_member_meaning` is asked."""
        self._type_leaves: dict[str, int] = {}
        """How many leaves one variable of each declared type contributes, by name.

        Filled by :meth:`_check_types`, and holding an entry for every type a variable can
        still be declared as: a type left out of it - one poisoned before the count, or one
        nesting such a type - is one no declaration resolves as, so :meth:`_shape_fits` never
        asks about a name that is missing here."""
        self._external_reach: dict[str, bool] = {}
        """Whether a variable of a type contains an external member, for each name walked so far.

        Filled by :meth:`_reaches_external` as the placement checks ask it, and never
        invalidated: the answer is a property of the declared nesting, which nothing changes
        after the types are read. What keeps the alignment estimate linear - see that method
        for why one walk answers for every type under the one it starts at."""
        self._census: dict[str, list[DeclarationRef]] = defaultdict(list)
        """Every declaration that is not a duplicate, in load order, whether or not it resolved.

        What ownership is decided over. A declaration the analysis could not resolve is still
        a declaration: a consumer of an object whose producer names an unknown type is not
        reading something nobody produces, and an output whose only reader was dropped is
        not unread. Erasing dropped declarations from the census made both findings fire,
        each pointing at the file the mistake was not in."""
        self._dropped: dict[tuple[str, int], bool] = {}
        """The declarations that were dropped as unresolvable, and whether the drop is explained.

        ``True`` when the cause was reported at whatever severity - or when this run is
        itself the reason nobody reported it, which is what
        :meth:`_silenced_by_construction` answers - and ``False`` when it was silenced; a
        silenced cause is what :meth:`_refuse` and :meth:`_drop_for_type` turn into
        ``incomplete-project``, because an absence nothing mentions is the one way this tool
        is wrong without anybody being told."""
        self._refs: dict[str, list[DeclarationRef]] = defaultdict(list)
        self._effective: dict[str, DataObject] = {}
        """The definition that counts for each name: the producer's, once known."""
        self._via: dict[str, tuple[str, str]] = {}
        """For a name absent because of what it refers to, the reference key and its target.

        The absence is discovered in a fixpoint over references and reported after it, so
        which reference took the name down has to be carried between the two: it is what
        lets the finding sit at the ``axis`` or the ``input`` key rather than at the whole
        declaration, which by itself says nothing about why the object went."""
        self._dangling: dict[str, str] = {}
        """For a name absent because its own reference was refused and the refusal silenced,
        the check that was silenced.

        What tells the two absences apart in the report: a target that *did not* resolve was
        declared and dropped, and its own declaration is where to look, while one that *does
        not* resolve names nothing at all, and the check nobody reported is the whole story.
        Set only for a silenced refusal, and always beside the :attr:`_via` entry that names
        it, so it is also what says that entry is the one the report wants."""

    def run(self) -> DataDictionary:
        workspace = self._workspace
        self._check_constant_names()
        self._check_types()
        self._check_units()
        self._check_sections()
        self._check_rasters()
        self._check_project_names()
        self._check_component_names()
        for loaded in workspace.components:
            self._collect_component(loaded)

        ordered = sorted(self._refs.items())
        self._check_enumerator_collisions(ordered)
        self._check_type_name_collisions(ordered)
        self._check_constant_collisions(ordered)
        # Over the census, dropped declarations included: an id is claimed by the declaration
        # that writes it down, whether or not the object it names could be resolved.
        self._check_identity_collisions(sorted(self._census.items()))

        # Ownership is decided over every declaration, dropped ones included, because the
        # producer owns the definition and a dropped producer is still the one that claimed
        # it. It has to be settled before anything that reads a definition - in particular
        # before curves and maps look up their axes.
        owners = {
            name: self._select_producer(name, refs) for name, refs in sorted(self._census.items())
        }
        absent = self._absent(ordered, owners)
        self._report_absences(absent, owners)
        resolved = [(name, refs) for name, refs in ordered if name not in absent]
        shapes = {name: self._resolve_shape(self._effective[name]) for name, _ in resolved}
        resolved = self._refuse_wide_maps(resolved, shapes, owners)

        structured = [(name, refs) for name, refs in resolved if self._is_structured(name)]
        plain = [(name, refs) for name, refs in resolved if not self._is_structured(name)]
        reaching_a2l = self._a2l_closure(resolved)
        variables = [
            self._build_variable(
                name,
                refs,
                owners[name],
                self._effective[name],
                shapes[name],
                reaches_a2l=name in reaching_a2l,
            )
            for name, refs in plain
        ]
        self._check_point_counts(variables)
        self._check_reference_conditions(variables)
        self._check_input_units(variables)
        instances = [
            self._build_instance(name, refs, owners[name], self._effective[name])
            for name, refs in structured
        ]
        self._check_similar_names(ordered)
        # A structured variable is in the closure whatever its members do; the group has a
        # record to name only when one of them is carried.
        self._check_a2l_groups(
            reaching_a2l.difference(name for name, _ in structured)
            | {
                instance.name
                for instance, leaves in instances
                if any(
                    leaf.a2l.exported
                    and not cannot_sign_extend(leaf.kind, leaf.datatype, leaf.bits)
                    for leaf in leaves
                )
            }
        )

        # Only the declarations whose object resolved: the dictionary's component interfaces
        # must never name an object its `objects` and `instances` lists do not carry.
        kept = {(ref.component_name, ref.index) for _, refs in resolved for ref in refs}
        known = self._enums.by_name

        extensions = resolve_blocks(
            self._plugins,
            workspace.project_extensions,
            on_project=True,
            validated=workspace.project_settings,
        )
        dictionary = DataDictionary(
            name=workspace.name,
            description=workspace.description,
            source=workspace.root.name,
            components=tuple(_resolve_component(loaded, kept) for loaded in workspace.components),
            objects=tuple(variable.resolve() for variable in variables),
            enums=tuple(enum for enum, _ in (known[key] for key in sorted(known))),
            constants=tuple(entry.declared for entry in workspace.constants),
            rasters=tuple(
                ResolvedRaster(
                    raster=loaded.declared.raster,
                    event=loaded.declared.event,
                    cycle=loaded.declared.cycle,
                    cycle_ns=loaded.declared.cycle_ns,
                    description=loaded.declared.description,
                )
                for loaded in self._workspace.rasters
            ),
            types=tuple(self._resolve_struct(entry) for entry in _ordered_structures(self._types)),
            instances=tuple(instance for instance, _ in instances),
            leaves=tuple(
                sorted(
                    (leaf for _, leaves in instances for leaf in leaves),
                    key=lambda leaf: index_order(leaf.path),
                )
            ),
            plugins=tuple(sorted(self._plugins)),
            extensions=extensions,
        )
        # Inside the analysis rather than beside it, so that nothing that analyses a project -
        # the cli, the language server, a test - can forget to run them. A hook sees the whole
        # dictionary, and every built-in finding is already in the bag. Its settings are a copy
        # of the instance the loader validated the project's block into, which the dump above
        # was written from, and not the dictionary's dump of them read back.
        run_check_hooks(
            workspace.plugins, dictionary, workspace.settings, self._bag, workspace.locate
        )
        return dictionary

    def _a2l_closure(self, resolved: list[tuple[str, list[DeclarationRef]]]) -> set[str]:
        """The objects the a2l carries: the exported ones and, transitively, what they refer to.

        The closure the a2l backend takes over the dictionary - an exported curve pulls its
        axis in, and the axis the measurement it is indexed by, whatever their own ``export``
        says, because a reference to an absent object would be an invalid file rather than a
        smaller one - computed here so that a finding about reaching the file asks the question
        the backend answers.

        Every reference met here resolves: a name whose target is absent, or names nothing at
        all, is itself absent and is not among the resolved names this walks.
        """
        reached = {
            name
            for name, refs in resolved
            if resolve_export(ref.definition.a2l.export for ref in refs)
        }
        pending = list(reached)
        while pending:
            for referenced in self._effective[pending.pop()].references.values():
                if referenced not in reached:
                    reached.add(referenced)
                    pending.append(referenced)
        return reached

    def _check_conversion(
        self,
        conversion: Conversion,
        datatype: Datatype,
        storage: _Storage,
        named: str,
        location: Location,
    ) -> None:
        """What a conversion lists, answered where it is written beside a base ``datatype``: a
        declaration, a structure member or a scalar type, which a finding calls ``named``.

        An enumeration is one the types header has to declare, so its name and its enumerators
        are screened against the names everything else takes, and the values an enumeration or a
        table lists are held to ``storage``: the datatype, or the bits a member narrows it to. So
        are the values the header gives the enumeration where another declaration's are those.
        """
        if isinstance(conversion, EnumConversion):
            first = self._register_enum(conversion, location, storage)
            self._check_enum_fits(conversion, storage, location)
            if first is not None:
                self._check_first_enum_fits(conversion, first, storage, named, location)
        elif isinstance(conversion, TableConversion):
            self._check_table_fits(conversion, datatype, storage, location)

    def _check_member_conversions(self, entry: LoadedType) -> None:
        """What each member's own conversion lists, as a declaration's is asked.

        A member's enumeration reaches the a2l as a ``COMPU_VTAB``, and its enumerators are c
        identifiers like any others: they need the same typedef.
        """
        structure = entry.structure
        if structure is None:
            return
        for index, member in enumerate(structure.members):
            if member.conversion is None:
                continue
            assert member.datatype is not None  # a member naming a type states no conversion
            self._check_conversion(
                member.conversion,
                member.datatype,
                _Storage.of_member(member),
                f"member '{member.name}' of structure '{entry.name}'",
                entry.location(f"members[{index}].conversion"),
            )

    def _check_member_limits(self, entry: LoadedType) -> None:
        """A member's stated limits are held to its storage, as a declaration's are.

        The same finding ``_check_limits`` reports on a definition: limits wider than the
        datatype and the conversion can represent reach the a2l as a range the calibration
        tool offers and the storage cannot hold.
        """
        structure = entry.structure
        if structure is None:
            return
        for index, member in enumerate(structure.members):
            if member.limits is None or member.datatype is None:
                continue
            assert member.conversion is not None
            self._check_limits_fit(
                member.limits,
                member.conversion,
                _Storage.of_member(member),
                f"member '{member.name}' of structure '{entry.name}'",
                entry.location(f"members[{index}].limits"),
            )

    def _check_scalar_type(self, entry: LoadedType) -> None:
        """A scalar type's own limits and what its conversion lists, answered where the type is
        declared.

        Once, and whether or not a declaration names it. What a type fixes is the type's to
        answer: asking every declaration instead reported one mistake once per component, at
        files whose authors cannot fix it - the limits are not written there and may not be -
        and said nothing at all about a type the project has declared and nobody names yet.
        The members of a structure are already checked here for the same reason, by
        :meth:`_check_member_conversions` and :meth:`_check_member_limits`.
        """
        declared = entry.declared
        if not isinstance(declared, ScalarType):
            return
        datatype = declared.datatype
        conversion = declared.conversion
        storage = _Storage.of(datatype)
        named = f"type '{entry.name}'"
        self._check_conversion(conversion, datatype, storage, named, entry.location("conversion"))
        if declared.limits is not None:
            self._check_limits_fit(
                declared.limits, conversion, storage, named, entry.location("limits")
            )

    def _check_string_members(self, entry: LoadedType) -> None:
        """A member naming a string type is a ``value`` member of one dimension.

        The rule a member stating the conversion itself answers in the contract, answered
        here for the member that names the type, and the structure is poisoned the way one
        of unknown size is: a string member with no length has no size, so no variable can
        resolve as the structure.
        """
        structure = entry.structure
        if structure is None:
            return
        for index, member in enumerate(structure.members):
            declared = self._declared_of(member)
            if not isinstance(declared, ScalarType) or not isinstance(
                declared.conversion, StringConversion
            ):
                continue
            try:
                check_string_member_shape(member.member, member.dimensions)
                refuse_string_misuse(
                    None,
                    declared.conversion,
                    unit="",
                    limits=None,
                    display_format=member.a2l.format,
                )
            except ValueError as error:
                assert member.typename is not None  # it named the scalar type found above
                location = entry.location(f"members[{index}]")
                reported = (
                    self._bag.add(
                        "schema",
                        f"member '{member.name}' of structure '{entry.name}' names "
                        f"'{member.typename}', which is a string: {error}",
                        location,
                        notes=[("declared here", self._types[member.typename].location())],
                    )
                    is not None
                )
                self._poisoned_types.setdefault(entry.name, _Cause("schema", reported, location))

    def _is_structure(self, named: str) -> bool:
        """Whether that type name is a structure; false for a scalar and for one nobody declared."""
        declared = self._types.get(named)
        return declared is not None and isinstance(declared.declared, StructType)

    def _is_structured(self, name: str) -> bool:
        """Whether the object of that name is a structure rather than a value."""
        named = self._effective[name].declared_type
        return named is not None and self._is_structure(named)

    def _resolve_struct(self, entry: LoadedType) -> ResolvedStruct:
        """One declared structure, in the form the c templates declare it from."""
        structure = entry.declared
        assert isinstance(structure, StructType)
        return ResolvedStruct(
            name=structure.name,
            description=structure.description,
            members=tuple(self._resolve_member(member) for member in structure.members),
        )

    def _resolve_member(self, member: Member) -> ResolvedMember:
        """One member as the dictionary records it, its storage worked out from the registry.

        A member naming a type nobody declares is the one case the registry answers nothing
        about, and the structure still reaches the dictionary - ``unknown-type`` is an error,
        and ``--force`` writes the artefacts around it. So the name it names is what it
        records, under ``type``: the contract asks every member to hold something, and a name
        the project does not declare is what this file says it holds.
        """
        external = self._member_external(member)
        return ResolvedMember(
            name=member.name,
            description=member.description,
            datatype=self._member_storage(member),
            type=self._member_structure(member) or self._unresolved_type(member),
            external=member.typename if external is not None else None,
            header=external.header if external is not None else None,
            dimensions=member.dimensions,
            bits=member.bits,
        )

    def _declared_of(self, member: Member) -> StructType | ScalarType | ExternalType | None:
        """The declared type a member names, or nothing - it names none, or an unknown one.

        The lookup only; each caller narrows the answer to the kind of type it is after.
        """
        if member.typename is None:
            return None
        declared = self._types.get(member.typename)
        return declared.declared if declared is not None else None

    def _member_storage(self, member: Member) -> Datatype | None:
        """The base datatype a member is spelled with, or nothing when it is a structure."""
        if member.typename is None:
            return member.datatype
        entry = self._declared_of(member)
        return entry.datatype if isinstance(entry, ScalarType) else None

    def _member_structure(self, member: Member) -> str | None:
        """The structure a member is, or nothing when it is spelled with a datatype."""
        entry = self._declared_of(member)
        return member.typename if isinstance(entry, StructType) else None

    def _member_external(self, member: Member) -> ExternalType | None:
        """The external type a member names, or nothing when DDD declares its storage itself."""
        entry = self._declared_of(member)
        return entry if isinstance(entry, ExternalType) else None

    def _unresolved_type(self, member: Member) -> str | None:
        """The name of a member's type when no file declares it; nothing when one does.

        Read by :meth:`_resolve_member` alone, and only once the registry has answered
        nothing about the name: a member states either a datatype or a typename, so a member
        the registry cannot place is one naming a type this project has not got - which
        ``_check_types`` has already reported as ``unknown-type`` on the structure holding it.
        """
        return member.typename if self._declared_of(member) is None else None

    def _check_units(self) -> None:
        """Every stated unit is in the vocabulary, where the project has a units file.

        Without one, units stay free text and nothing here runs: the vocabulary is an opt-in, and
        a units file is what opts in - one declaring nothing included, against which every stated
        unit is unknown. With one, every spelling is checked where it is written - on a
        declaration, on a structure member, on a scalar type - because one quantity spelled
        two ways is invisible per object: each object agrees with itself, the a2l grows one
        ``COMPU_METHOD`` per spelling, and the calibration tool shows two units for one
        quantity. The empty unit is always allowed; a dimensionless value states no unit
        rather than a spelling of one.

        The files decide, not the units they declare. Were a declared unit to switch it on,
        taking the last unit nothing states out of the vocabulary would switch the check off for
        the whole project, and every ``unknown-unit`` it reported would go with it - a run that
        should fail, passing. A units file that does not match its schema counts as one too, and
        cannot change a finding: it fails the run with its own error, and nothing that reports
        findings analyses a project whose loading filed one
        (:attr:`ddd.loading.Workspace.units_files`).
        """
        if not self._workspace.units_files:
            return
        vocabulary = {entry.unit for entry in self._workspace.units}
        suggest = _Suggestions(
            lambda: sorted(vocabulary),
            lambda unit, spellings: _suggesting(close_units(unit, spellings)),
        )

        def check(unit: str, where: Location) -> None:
            if unit and unit not in vocabulary:
                nearest = suggest(unit)
                self._bag.add(
                    "unknown-unit",
                    f"'{unit}' is not a unit this project declares{nearest}",
                    where,
                )

        for loaded in self._workspace.components:
            repeats = _repeats(loaded)
            for index, declaration in enumerate(loaded.component.interface):
                if index in repeats:
                    continue
                check(
                    declaration.definition.unit,
                    loaded.declaration_location(index, "definition.unit"),
                )
        for entry in self._workspace.types:
            scalar = entry.declared
            if isinstance(scalar, ScalarType):
                check(scalar.unit, entry.location("unit"))
                continue
            structure = entry.structure
            if structure is None:
                # An external type: DDD does not see its meaning, so it states no unit.
                continue
            for position, member in enumerate(structure.members):
                check(member.unit, entry.location(f"members[{position}].unit"))

    def _check_sections(self) -> None:
        """Every stated section is declared, writable enough, and aligned enough.

        A section is a reference rather than a spelling: naming one no file declares is
        ``unknown-section`` whether or not any sections file exists, because a section
        without declared properties would be a name the two checks below can say nothing
        about. The authority rule is not here - a consumer stating a section is refused as
        ``consumer-storage`` where the claim is written.

        A ``read-write`` section takes calibration data - ``const`` data in RAM is a mirrored
        calibration - and measurements, but not the two together: the example templates define
        calibration data ``const`` and a measurement without it, and gcc and clang refuse a
        ``const`` and a writable object in one section, a section type conflict in a generated
        file. So each calibration object placed beside a measurement is ``section-access``, at
        its ``section``, naming the measurement there that is first by name, so that the order
        the files are read in decides nothing, with a note at its placement. A project whose
        templates spell the qualifier otherwise relaxes the check. A reader's ``section`` places
        nothing - ``consumer-storage`` refuses the claim, and the object lies where its producer
        puts it - so it is not weighed in the pair.
        """
        declared = {entry.section: entry.declared for entry in self._workspace.sections}
        suggest = _Suggestions(
            lambda: sorted(declared),
            lambda named, sections: _did_you_mean(named, sections, cutoff=0.5),
        )
        measured: dict[str, dict[str, Location]] = defaultdict(dict)
        calibrated: list[tuple[str, str, Location]] = []
        for loaded in self._workspace.components:
            repeats = _repeats(loaded)
            for index, declaration in enumerate(loaded.component.interface):
                definition = declaration.definition
                named = definition.section
                if named is None or index in repeats:
                    continue
                where = loaded.declaration_location(index, "definition.section")
                entry = declared.get(named)
                if entry is None:
                    nearest = suggest(named)
                    self._bag.add(
                        "unknown-section",
                        f"'{definition.name}' is placed in '{named}', which is not a section "
                        f"any file of this project declares{nearest}",
                        where,
                    )
                    continue
                if definition.kind is ObjectKind.MEASUREMENT and not entry.writable:
                    self._bag.add(
                        "section-access",
                        f"'{definition.name}' is a measurement, which the software writes, "
                        f"but '{named}' is read-only",
                        where,
                    )
                elif declaration.scope is not Scope.INPUT:
                    # Weighed below, the measurements of a read-write section against its
                    # calibration data: a read-only section is calibration data's.
                    if definition.kind is ObjectKind.MEASUREMENT:
                        measured[named].setdefault(definition.name, where)
                    else:
                        calibrated.append((definition.name, named, where))
                needed = self._alignment_of(definition)
                if needed is not None and needed > entry.alignment:
                    self._bag.add(
                        "section-alignment",
                        f"'{definition.name}' needs an alignment of {needed}, but '{named}' "
                        f"guarantees {entry.alignment}",
                        where,
                    )
        for name, named, where in calibrated:
            beside = sorted(other for other in measured[named] if other != name)
            if not beside:
                continue
            self._bag.add(
                "section-access",
                f"'{name}' is calibration data, which the example templates define 'const', but "
                f"'{named}' also holds the measurement '{beside[0]}', which they do not; gcc and "
                f"clang refuse a const and a writable object in one section",
                where,
                notes=[("the measurement is placed here", measured[named][beside[0]])],
            )

    def _check_rasters(self) -> None:
        """Every named raster is declared, and every declared one has an event of its own.

        A raster is a reference rather than a spelling, so naming one no file declares is
        ``unknown-raster`` whether or not any rasters file exists: an event nothing describes
        is a name the a2l could only write as a number nobody chose. The authority rule is
        not here - a consumer naming one is refused as ``consumer-raster`` where the claim is
        written.
        """
        declared = {entry.raster: entry for entry in self._workspace.rasters}
        suggest = _Suggestions(
            lambda: sorted(declared),
            lambda named, rasters: _did_you_mean(named, rasters, cutoff=0.5),
        )
        seen: dict[int, LoadedRaster] = {}
        for entry in self._workspace.rasters:
            first = seen.setdefault(entry.declared.event, entry)
            if first is not entry:
                self._bag.add(
                    "duplicate-event",
                    f"raster '{entry.raster}' and raster '{first.raster}' both claim event "
                    f"{entry.declared.event}; one event carries one raster",
                    entry.location(),
                    notes=[("also claims this event", first.location())],
                )

        for loaded in self._workspace.components:
            default = loaded.component.raster
            if default is not None and default not in declared:
                nearest = suggest(default)
                self._bag.add(
                    "unknown-raster",
                    f"component '{loaded.name}' measures in '{default}', which is not a "
                    f"raster any file of this project declares{nearest}",
                    loaded.location("component.raster"),
                )
            repeats = _repeats(loaded)
            for index, declaration in enumerate(loaded.component.interface):
                definition = declaration.definition
                named = definition.raster
                if named is None or named in declared or index in repeats:
                    continue
                nearest = suggest(named)
                self._bag.add(
                    "unknown-raster",
                    f"'{definition.name}' is measured in '{named}', which is not a raster "
                    f"any file of this project declares{nearest}",
                    loaded.declaration_location(index, "definition.raster"),
                )

    def _alignment_of(self, definition: DataObject) -> int | None:
        """The alignment an object needs, as far as the description can tell.

        A base datatype needs its own size. A structure needs the strictest of its members,
        walked through nested structures; the compiler's word on the real layout is final,
        which is why the finding this feeds is a warning rather than an error. An object
        whose type resolves to nothing has been reported already and needs no second finding.
        """
        if definition.datatype is not None:
            return definition.datatype.size
        assert definition.typename is not None
        return self._type_alignment(definition.typename, seen=set())

    def _type_alignment(self, name: str, seen: set[str]) -> int | None:
        if name in seen:  # a cycle is reported as type-cycle; no alignment to give
            return None
        if name in self._unwalkable_types:
            # The placement checks ask this of every declaration that states a section,
            # dropped ones included, which is the one walk that still starts at a type the
            # nesting cap refused, or one that nests a cycle without crossing the cap itself
            # - and the chain under either is what no walk here may follow. Met at the start
            # of a walk and never below it: a type nesting an unwalkable one is unwalkable as
            # well, so nothing that gets past this line meets one further down.
            return None
        seen.add(name)
        loaded = self._types.get(name)
        if loaded is None:
            return None
        entry = loaded.declared
        if isinstance(entry, ExternalType):
            # DDD does not see the layout, so there is nothing to estimate - and a structure
            # containing such a member gets no estimate either, which _reaches_external says.
            return None
        if isinstance(entry, ScalarType):
            return entry.datatype.size
        if self._reaches_external(name, set()):
            # One unknown member unknowns the whole: the strictest of the others is not an
            # estimate of the structure's need, only of part of it, and a warning built on
            # that would blame a section for a number the description never stated.
            return None
        strictest = 1
        for member in entry.members:
            if member.datatype is not None:
                strictest = max(strictest, member.datatype.size)
                continue
            assert member.typename is not None
            nested = self._type_alignment(member.typename, seen)
            if nested is not None:
                strictest = max(strictest, nested)
        return strictest

    def _reaches_external(self, name: str, seen: set[str]) -> bool:
        """Whether a variable of that type contains an external member, however deeply.

        Memoised in :attr:`_external_reach`, because the answer closes upwards: a type reaches
        an external member exactly when one of the types its members name does, so the one
        walk that answers for a type has answered for every type under it as well. That is
        what makes the estimate linear. :meth:`_type_alignment` asks this at every type it
        visits and the placement checks start it again for every declaration that states a
        section, so answered afresh each time it was a walk of the whole graph per type per
        declaration - seconds of it on a project of a few hundred deeply nested structures.

        A name already on ``seen`` is one this walk reached by a second route: a diamond,
        which the ``any`` below has already got past, so the answer for it was no. It is not
        followed again, exactly as in :meth:`_poison_of`, and a cycle is not this walk's
        business either way - it is reported as ``type-cycle``.

        Unguarded by :attr:`_unwalkable_types`, and safe without it: the walk is entered from
        :meth:`_type_alignment` and nowhere else, straight after that guard, so it always
        starts at a walkable name, and the recursion below never leaves that set - a walkable
        name has no unwalkable name under it, because :meth:`_refuse_deep_nesting` and the
        cyclic union it makes mark every type that nests an unwalkable one as unwalkable too.
        """
        if name in seen:
            return False
        cached = self._external_reach.get(name)
        if cached is not None:
            return cached
        seen.add(name)
        entry = self._types.get(name)
        if entry is None:
            return False
        if entry.external is not None:
            answer = True
        else:
            answer = any(
                self._reaches_external(nested, seen) for _, _, nested in _nested_types(entry)
            )
        self._external_reach[name] = answer
        return answer

    def _check_types(self) -> None:
        """Every nested structure is declared, nests no more than DDD reads, and not itself.

        All three are refused rather than resolved as far as possible. A member whose structure
        is unknown has no size, so every offset after it in the enclosing structure would be
        wrong and the generated addresses would silently point at the wrong bytes; a structure
        that contains itself has no size at all; and one nesting deeper than
        :data:`_MAX_TYPE_NESTING` is more than the walks below can follow.
        """
        declared = self._types
        for entry in self._workspace.types:
            if entry.external is None:
                # A structure is a typedef at file scope. No generated file holds a scalar
                # type's name, so it is held, as a member's is, to what c reserves wherever a
                # name is written.
                self._reserved_name(
                    f"type name '{entry.name}'",
                    entry.name,
                    entry.location("name"),
                    file_scope=entry.structure is not None,
                )
            elif entry.name in C_KEYWORDS:
                # An external type's name is the one its header declares, and DDD declares nothing
                # of it: a keyword, which is no name at all, is all that is kept from it.
                self._bag.add(
                    "reserved-identifier",
                    f"type name '{entry.name}' is reserved by the c language",
                    entry.location("name"),
                )
            self._check_member_names(entry)
            self._check_member_dimensions(entry)
            self._check_opaque_members(entry)
            self._check_member_conversions(entry)
            self._check_member_limits(entry)
            self._check_scalar_type(entry)
            self._check_string_members(entry)
            for index, member, nested in _nested_types(entry):
                target = declared.get(nested)
                if target is None:
                    location = entry.location(f"members[{index}]")
                    reported = (
                        self._bag.add(
                            "unknown-type",
                            f"member '{member.name}' names datatype '{nested}', which is neither "
                            f"a base datatype nor a type any file of this project declares"
                            f"{self._nearest_type(nested)}",
                            location,
                        )
                        is not None
                    )
                    self._poisoned_types.setdefault(
                        entry.name, _Cause("unknown-type", reported, location)
                    )

        # Before the cycle walk and everything after it: what those walk into is what the cap
        # bounds, so a type too deep to follow has to be poisoned before anybody follows it.
        depths, cyclic = _nesting_depths(declared)
        self._refuse_deep_nesting(depths, cyclic)

        # After the depth refusal, because the count walks the nesting graph and so may only
        # start at a type a walk can reach the bottom of; the depths it reports in are that
        # walk's answer as well.
        self._type_leaves = self._leaves_of_types()
        self._refuse_wide_types(depths)

        # Keyed on the cycle rather than on the structure the walk started from. Those differ: a
        # sound structure nesting a recursive one reaches the same cycle, and keying on the
        # start would report it once per route into it - so the cause is made when the cycle is
        # first met and reused by every later type that reaches it. What each name that reaches
        # a cycle reaches is kept by the walk (`reaching`), as the one tuple of that cycle for
        # all of them, so that its first name is the cycle's alone and is the key: a set of the
        # names, made again for each of them, was the square of a ring's length.
        caused: dict[str, _Cause] = {}
        reaching: dict[str, tuple[str, ...]] = {}
        # One `settled` for the whole pass, not one per start: it is what keeps a name shared
        # between types from being walked again for every type that shares it - see
        # `_nesting_cycle`.
        settled: set[str] = set()
        for entry in self._workspace.types:
            cycle = _nesting_cycle(entry.name, declared, settled, reaching)
            if not cycle:
                continue
            cause = caused.get(cycle[0])
            if cause is None:
                # At the structure the cycle closes on rather than the one the walk started
                # from, for the same reason.
                location = declared[cycle[0]].location()
                cause = _Cause(
                    "type-cycle",
                    self._bag.add(
                        "type-cycle",
                        f"structured datatypes nest each other: {' -> '.join(cycle)}",
                        location,
                    )
                    is not None,
                    location,
                )
                caused[cycle[0]] = cause
            # Every type whose walk reaches the cycle is unusable: it has no size, so a
            # variable of it cannot be flattened. Poisoned here, refused at resolution.
            self._poisoned_types.setdefault(entry.name, cause)

        for entry in self._workspace.types:
            self._refuse_infinite_type_limits(entry)
        # Propagated the way the cycles are: a sound structure nesting a broken one has the
        # same unresolvable leaves, and a variable of either is dropped at resolution, saying
        # what poisoned the inner one.
        for entry in self._workspace.types:
            cause = self._poison_of(entry.name, set())
            if cause is not None:
                self._poisoned_types.setdefault(entry.name, cause)

    def _refuse_deep_nesting(self, depths: dict[str, int], cyclic: set[str]) -> None:
        """A structure nesting deeper than DDD reads is refused, and so is every one over it.

        Reported once, at the innermost type that is already too deep - the one whose own
        nesting crosses the limit - because every type nesting that one is too deep for
        exactly the same reason, and a finding per level would answer one mistake with
        hundreds. All of them are poisoned with that one cause, so a variable of any of them
        is dropped the way a variable of a recursive structure is, and so that no walk after
        this one descends a chain the stack cannot take: a type this leaves alone nests at
        most :data:`_MAX_TYPE_NESTING` levels, and following it to the bottom is safe.

        ``cyclic`` is folded into :attr:`_unwalkable_types` here too, without a cause of its
        own: a type that nests a cycle has no depth, so the loop below never meets it, and it
        is reported as ``type-cycle`` a few lines below this method's caller rather than as
        ``schema`` here. What it needs from this method is only the same walk-safety mark the
        over-deep types get, not a second finding - the invariant a later walk relies on is
        "unwalkable", not "why".
        """
        self._unwalkable_types.update(cyclic)
        deep: dict[str, _Cause] = {}
        # In depth order, so that a type over the limit meets the cause of the nested type
        # that is over it as well before it would make one of its own.
        for entry in sorted(self._workspace.types, key=lambda item: depths.get(item.name, 0)):
            depth = depths.get(entry.name, 0)
            if depth <= _MAX_TYPE_NESTING:
                # A type with no depth at all is one that nests itself, or nests a cycle -
                # folded into the guard set above already, and left to the cycle walk below
                # for its finding; it is not this one's to answer.
                continue
            cause = next((deep[name] for name in _nested_names(entry) if name in deep), None)
            if cause is None:
                location = entry.location()
                # What the bag made of the finding rather than what this check's severity is
                # today, exactly as :meth:`_refuse_infinite_type_limits` asks it.
                reported = (
                    self._bag.add(
                        "schema",
                        f"structure '{entry.name}' nests {depth} levels deep; DDD reads at "
                        f"most {_MAX_TYPE_NESTING}",
                        location,
                    )
                    is not None
                )
                cause = _Cause("schema", reported, location)
            deep[entry.name] = cause
            self._unwalkable_types.add(entry.name)
            self._poisoned_types.setdefault(entry.name, cause)

    def _leaves_of_types(self) -> dict[str, int]:
        """How many leaves one variable of each declared type would contribute, by name.

        Counted over the nesting graph and never by spreading an instance out, which is the
        whole point of counting at all: two members of one structure may nest the same type,
        so the routes an instance takes double at every level that shares a name, and a
        ladder of twenty such levels is a million leaves that a walk over the *instance*
        would visit one at a time. Here every type is counted once, from the bottom up, and
        the answer for a member is multiplied by the elements of that member rather than
        walked once per element.

        A type already refused when this runs - poisoned, or one of the ones no walk may
        descend into - is skipped rather than counted: no variable resolves as it, so it has
        no leaves to contribute, and the two sets are also where the cyclic types are, which
        have no bottom to count from. A type nesting one of those has no count either, and
        that answer is recorded like any other so a shared name is not re-walked for every
        route into it; it is left out of the result, which is sound because every such type
        is poisoned by the end of :meth:`_check_types` - by :meth:`_poison_of`, which walks
        the same graph - so nothing declares a variable of one.

        Walked with an explicit stack, like the depths and for the same reason: the graph is
        as deep as :data:`_MAX_TYPE_NESTING` allows, and this walk is what a run has instead
        of the traceback.
        """
        # A snapshot, and nothing below poisons anything, so it stays the answer throughout.
        refused = self._poisoned_types.keys() | self._unwalkable_types
        walked: dict[str, int | None] = {}
        stack: list[tuple[str, Iterator[str]]] = []
        for start in sorted(self._types):
            if start in walked or start in refused:
                continue
            stack.append((start, iter(_nested_names(self._types[start]))))
            while stack:
                name, pending = stack[-1]
                nested = next(pending, None)
                if nested is None:
                    stack.pop()
                    walked[name] = self._leaves_of(self._types[name], walked)
                elif nested not in walked and nested not in refused:
                    stack.append((nested, iter(_nested_names(self._types[nested]))))
        return {name: count for name, count in walked.items() if count is not None}

    def _leaves_of(self, entry: LoadedType, walked: dict[str, int | None]) -> int | None:
        """The leaves one variable of this type contributes, from the answers for what it nests.

        Counted the way :meth:`_flatten` spreads a variable out, which is what the number has
        to describe: a member naming an external type is opaque storage and contributes no
        leaf at all, a member holding a value contributes exactly one however many dimensions
        it has - an array of values is one record with a ``MATRIX_DIM`` - and only a member
        nesting a structure multiplies, contributing that structure's leaves once per element.
        A scalar type is one leaf and an external type is none, which is what a member naming
        either is worth to the structure above it.

        ``None`` when a name it nests has no answer, which is what a name refused before the
        count leaves behind; the caller records that as the answer for this type too. Every
        dimension resolves here, because a member dimensioned by a constant nobody declares
        poisons its structure before this runs, and a poisoned type is not counted.
        """
        structure = entry.structure
        if structure is None:
            return 0 if entry.external is not None else 1
        total = 0
        for member in structure.members:
            if self._member_external(member) is not None:
                continue
            nested = self._member_structure(member)
            if nested is None:
                total += 1
                continue
            count = walked.get(nested)
            if count is None:
                return None
            total += count * math.prod(self._numeric_shape(member.dimensions))
        return total

    def _refuse_wide_types(self, depths: dict[str, int]) -> None:
        """A structure of more leaves than the outputs carry, and every one over it, is refused.

        Refused at the type rather than at each variable of it, for the reason the nesting cap
        is: the type is unusable, and saying so once where it is declared beats saying it at
        every declaration that names it. Reported at the innermost type that is already too
        wide - a type nesting it has at least as many leaves for exactly the same reason -
        and all of them are poisoned with that one cause, so a variable of any of them is
        dropped the way a variable of a recursive structure is.

        A type with no count is one that was refused before the count and is poisoned
        already; the limit has nothing to add about it.
        """
        wide: dict[str, _Cause] = {}
        # In depth order, so that a type over the limit meets the cause of the nested type
        # that is over it as well before it would make one of its own.
        for entry in sorted(self._workspace.types, key=lambda item: depths.get(item.name, 0)):
            leaves = self._type_leaves.get(entry.name, 0)
            if leaves <= _MAX_LEAVES:
                continue
            cause = next((wide[name] for name in _nested_names(entry) if name in wide), None)
            if cause is None:
                location = entry.location()
                # What the bag made of the finding rather than what this check's severity is
                # today, exactly as :meth:`_refuse_infinite_type_limits` asks it.
                reported = (
                    self._bag.add(
                        "schema",
                        f"structure '{entry.name}' has {leaves} leaves; DDD carries at most "
                        f"{_MAX_LEAVES}",
                        location,
                    )
                    is not None
                )
                cause = _Cause("schema", reported, location)
            wide[entry.name] = cause
            self._poisoned_types.setdefault(entry.name, cause)

    def _poison_of(self, name: str, seen: set[str]) -> _Cause | None:
        """What makes a variable of that type unresolvable, if anything does.

        The type's own cause when it has one; else the first cause found walking its nested
        structures. A cycle is not this walk's business - it is reported and recorded as
        ``type-cycle`` before this runs - so a name already seen is not followed again. A
        nested name nobody declares was recorded as ``unknown-type`` on the type naming it, so
        the walk only ever gets past a name this project declares.

        Still recursive, and bounded by the cap rather than by an explicit stack: it stops at
        the first poisoned name, and by the time it runs a name that is not poisoned nests at
        most :data:`_MAX_TYPE_NESTING` levels - one deeper, or one on a cycle, was poisoned by
        the two walks above.
        """
        if name in seen:
            return None
        seen.add(name)
        cause = self._poisoned_types.get(name)
        if cause is not None:
            return cause
        for _, _, nested in _nested_types(self._types[name]):
            found = self._poison_of(nested, seen)
            if found is not None:
                return found
        return None

    def _refuse_infinite_type_limits(self, entry: LoadedType) -> None:
        """A type whose derived limits are not finite is refused at its ``conversion``.

        The refusal a definition gets - see :meth:`_limits_stay_finite` - at the two places a
        types file writes a datatype and conversion pair: on a scalar type, and on a structure
        member, each taken where it states limits of its own, which are what it resolves to. A
        refused type poisons itself, so no variable resolves as it.
        """
        declared = entry.declared
        if isinstance(declared, ScalarType):
            datatype = declared.datatype
            if declared.limits is None and not derived_range_is_finite(
                declared.conversion, datatype.raw_min, datatype.raw_max
            ):
                location = entry.location("conversion")
                # What the bag made of the finding, rather than what this check's severity is
                # today: a variable of the type is to say what nobody said, and whether
                # anybody did is the bag's answer to give.
                reported = (
                    self._bag.add("schema", infinite_limits_message(datatype), location) is not None
                )
                self._poisoned_types.setdefault(entry.name, _Cause("schema", reported, location))
            return
        if not isinstance(declared, StructType):
            # An external type states no datatype and no conversion: nothing to derive.
            return
        for index, member in enumerate(declared.members):
            if member.datatype is None:
                continue
            assert member.conversion is not None
            storage = _Storage.of_member(member)
            if member.limits is None and not derived_range_is_finite(
                member.conversion, storage.raw_min, storage.raw_max
            ):
                location = entry.location(f"members[{index}].conversion")
                reported = (
                    self._bag.add("schema", infinite_limits_message(member.datatype), location)
                    is not None
                )
                self._poisoned_types.setdefault(entry.name, _Cause("schema", reported, location))

    def _check_member_dimensions(self, entry: LoadedType) -> None:
        """Every constant a member's shape names is declared, and the shape is one DDD carries,
        or the type is unusable.

        Reported at the dimension entry that names it, exactly as on a declaration, and the
        structure is poisoned the way one nesting an unknown type is: a member of no known
        length leaves the structure without a size, so no variable can resolve as it.

        A shape that resolves is held to the caps a declaration's is
        (:func:`~ddd.models.dimensions_problem`, :func:`~ddd.models.elements_problem`), over the
        member alone and not times the variables of the structure, which their own shapes and
        the leaves bound: ``schema`` at the member's ``dimensions``, and the structure poisoned
        as for a constant nobody declares. Weighed here, before the leaves are counted, since the
        count multiplies the member's elements, and a member of three hundred dimensions of the
        largest count was a number of leaves python refuses to print.
        """
        structure = entry.structure
        if structure is None:
            return
        for position, member in enumerate(structure.members):
            resolves = True
            for index, dimension in enumerate(member.dimensions):
                if not isinstance(dimension, str):
                    continue
                named = f"member '{member.name}' of structure '{entry.name}' is dimensioned"
                if dimension not in self._constants:
                    check = "unknown-constant"
                    message = (
                        f"{named} by '{dimension}', which is not a constant any file of this "
                        f"project declares{self._nearest_constant(dimension)}"
                    )
                elif not _is_length(self._constants[dimension].value):
                    check = "dimension-value"
                    message = (
                        f"{named} by '{dimension}', whose value is "
                        f"{self._constants[dimension].value}; {_LENGTH_RULE}"
                    )
                else:
                    continue
                resolves = False
                location = entry.location(f"members[{position}].dimensions[{index}]")
                reported = self._bag.add(check, message, location) is not None
                self._poisoned_types.setdefault(entry.name, _Cause(check, reported, location))
            if not resolves:
                continue
            named = f"member '{member.name}' of structure '{entry.name}'"
            problem = dimensions_problem(named, member.dimensions) or elements_problem(
                named, math.prod(self._numeric_shape(member.dimensions))
            )
            if problem is None:
                continue
            location = entry.location(f"members[{position}].dimensions")
            reported = self._bag.add("schema", problem, location) is not None
            self._poisoned_types.setdefault(entry.name, _Cause("schema", reported, location))

    def _check_opaque_members(self, entry: LoadedType) -> None:
        """A member naming an external type is opaque storage, so its ``a2l`` block is refused.

        The contract already refuses ``unit``, ``conversion`` and ``limits`` beside any
        ``typename``; the ``a2l`` block is legal beside a scalar type - presentation stays
        the member's own - which is why the refusal has to live here, where the registry says
        which kind of type the name refers to. No record exists for the block to shape: an
        opaque member reaches no a2l at all, because the format cannot describe storage
        whose layout DDD does not know.
        """
        structure = entry.structure
        if structure is None:
            return
        for position, member in enumerate(structure.members):
            named = self._member_external(member)
            if named is None or "a2l" not in member.model_fields_set:
                continue
            self._bag.add(
                "schema",
                f"member '{member.name}' of structure '{entry.name}' names the external type "
                f"'{named.name}', which DDD cannot see into: the member reaches no a2l, so "
                f"there is no record for the 'a2l' block to shape",
                entry.location(f"members[{position}].a2l"),
            )

    def _check_member_names(self, entry: LoadedType) -> None:
        """Every member of a structure becomes a c identifier in the generated types header.

        Screened as the enumerators are, for the same reason, but away from file scope: a member
        named ``int`` or ``__x`` puts a declaration in the struct that a compiler refuses or the
        implementation owns, which would otherwise surface as a message about a generated file,
        while ``_speed`` and ``time`` are a member's to take, c reserving them at file scope
        alone. A macro of the C library, ``EOF`` say, c reserves in every scope once its header is
        included, which DDD cannot see: as a member's name it is left to the project. ``errno`` is
        refused all the same, a macro in glibc and in MinGW alike that MinGW's own includes of the
        generated header define (:data:`~ddd.models.reserved.STDDEF_NAMES`).
        """
        structure = entry.structure
        if structure is None:
            return
        for position, member in enumerate(structure.members):
            self._reserved_name(
                f"member '{member.name}' of structure '{entry.name}'",
                member.name,
                entry.location(f"members[{position}].name"),
                file_scope=False,
            )

    def _reserved_name(self, what: str, name: str, location: Location, *, file_scope: bool) -> None:
        """``reserved-identifier`` for ``name``, at file scope or away from it
        (:func:`~ddd.models.reserved.is_reserved_identifier`), in the words of whoever keeps it
        from a project: c, or DDD, whose own rule a double underscore further in breaks. ``what``
        is how the finding names the name."""
        if not is_reserved_identifier(name, file_scope=file_scope):
            return
        why = (
            "is reserved by the c language"
            if reserved_by_c(name, file_scope=file_scope)
            else "holds a double underscore, which DDD keeps for the names it generates"
        )
        self._bag.add("reserved-identifier", f"{what} {why}", location)

    def _check_constant_names(self) -> None:
        """A declared constant becomes an identifier of the generated code, so it is
        screened like one.

        The templates receive every declared constant to emit - the shipped examples spell
        each as a preprocessor definition - and an array dimensioned by one carries the name
        in every declaration, so a constant called ``int`` or ``__N`` breaks every file that
        spells it.
        """
        for entry in self._workspace.constants:
            self._reserved_name(
                f"constant name '{entry.name}'", entry.name, entry.location("name"), file_scope=True
            )

    def _check_project_names(self) -> None:
        """The project name is an identifier the outputs carry, so it is screened like one.

        It names the a2l ``PROJECT`` and ``MODULE`` and reaches the generated banners, exactly
        as a component name names a header; a project called ``register`` deserves the same
        located finding.
        """
        for loaded in self._workspace.projects:
            self._reserved_name(
                f"project name '{loaded.name}'",
                loaded.name,
                Location(loaded.path, "project.name"),
                file_scope=False,
            )
            self._device_name("project", loaded.name, Location(loaded.path, "project.name"))
        # The a2l is written for the root: its name is the file's PROJECT and MODULE, and its
        # description their text. A project it includes reaches no a2l.
        if self._workspace.projects:
            root = self._workspace.projects[0]
            self._a2l_keyword(root.name, Location(root.path, "project.name"))
            self._a2l_text(
                f"description of project '{root.name}'",
                root.project.description,
                Location(root.path, "project.description"),
                " on PROJECT, HEADER and MODULE",
            )

    def _check_component_names(self) -> None:
        """What a component's name asks of the files DDD writes, which must not be another's.

        Each component gets a header named after it, ``<name>.h``, written into the directory the
        components' compiles put on the include path ahead of the system's. So the name cannot be:

        * one of another component, apart from its case: 'Sensor' and 'SENSOR' ask for two files
          that are the same file on a case insensitive filesystem and for the same include guard
          everywhere;
        * the name of a header of the C library (:data:`~ddd.models.reserved.C11_HEADER_NAMES`),
          nor of one an external type is included from, a bare name (one with no directory, a
          leading ``./`` ignored), both apart from the case too: the generated header would be
          found where the other was meant, and ``Signal`` takes ``<signal.h>``'s place on a disk
          that compares without regard to case;
        * the name of a Windows device (:func:`~ddd.file_names.device_named`), which a system
          reading it as one opens in place of the file.

        Reporting it here gives the author a located finding instead of letting the generator
        fail late with a message about a path, or the compiler with one about a type.
        """
        by_lowercase: dict[str, list[LoadedComponent]] = defaultdict(list)
        for loaded in self._workspace.components:
            by_lowercase[loaded.name.lower()].append(loaded)
        for group in by_lowercase.values():
            first, *rest = group
            for other in rest:
                self._bag.add(
                    "name-collision",
                    f"components '{other.name}' and '{first.name}' differ only in upper/lower "
                    f"case, so they ask for the same generated header",
                    other.location("component.name"),
                    notes=[("other component", first.location("component.name"))],
                )
        included_from: dict[str, tuple[LoadedType, str]] = {}
        for entry in self._types.values():
            external = entry.external
            if external is not None:
                spelling = external.header
                included_from.setdefault(external_header_key(spelling), (entry, spelling))
        for loaded in self._workspace.components:
            lowercase = loaded.name.lower()
            location = loaded.location("component.name")
            header = f"{loaded.name}.h"
            if names_a_c_library_header(loaded.name):
                self._bag.add(
                    "name-collision",
                    f"component '{loaded.name}' generates the header '{header}', which an "
                    f"include of the C library's <{lowercase}.h> would find first: the "
                    f"generated headers' directory is on the include path ahead of the "
                    f"system's, and a case insensitive file system takes either case for the "
                    f"other",
                    location,
                )
            holder = included_from.get(f"{lowercase}.h")
            if holder is not None:
                entry, spelling = holder
                self._bag.add(
                    "name-collision",
                    f"component '{loaded.name}' generates the header '{header}', which is also "
                    f"the header external type '{entry.name}' is included from ({spelling}): "
                    f"the generated one is found first by an include beside the types header, "
                    f"and the generated headers' directory is on the include path ahead of the "
                    f"system's",
                    location,
                    notes=[("external type declared here", entry.location("header"))],
                )
            self._device_name("component", loaded.name, location)

    def _device_name(self, kind: str, name: str, location: Location) -> None:
        """Refuses the ``name`` of a component or a project that Windows keeps for a device.

        The header of a component, and the a2l of a project, are files named after the name, and
        a system that reads the name as the device opens that rather than the file: the file is
        lost and the include reads nothing. Windows 11 makes a plain file of it, and an older
        Windows does not, so a project checked out on both is refused on both
        (:mod:`ddd.file_names`).
        """
        device = device_named(name)
        if device is not None:
            self._bag.add(
                "name-collision",
                f"{kind} '{name}' is named after the Windows device {device}, so a Windows that "
                f"opens the device for a file of that name loses the file the {kind}'s name "
                f"gives it",
                location,
            )

    def _check_type_name_collisions(self, ordered: list[tuple[str, list[DeclarationRef]]]) -> None:
        """A type name and a variable name cannot both be had.

        The shipped types header makes a structure's name a typedef name, and an external
        type's header declares its own, either of them in the namespace c keeps the variables
        in at file scope: the argument the enum names already go through. No generated file
        holds a scalar type's name, and a variable sharing it is refused by a rule of DDD's own,
        which keeps a project's types in one namespace with its variables and its constants.
        The finding names the kind of the type and the reason that holds of it
        (:func:`_type_held`).
        """
        for name, refs in ordered:
            declared = self._types.get(name)
            if declared is None:
                continue
            kind, declared_by = _type_held(declared)
            why = (
                f"{declared_by}, which c keeps in the same namespace as the variable"
                if declared_by is not None
                else _DDDS_OWN_NAMESPACE
            )
            self._bag.add(
                "name-collision",
                f"'{name}' is declared as a variable and is also the name of {kind}; {why}",
                refs[0].location("definition.name"),
                notes=[("type declared here", declared.location())],
            )

    def _check_enumerator_collisions(self, ordered: list[tuple[str, list[DeclarationRef]]]) -> None:
        """A variable cannot share a name with anything else the generated headers declare, and
        an enum cannot share one with an enumerator.

        At file scope c keeps variables, enumerators and typedef names in one namespace, and
        both of the others come out of the types header the globals header includes. Either
        clash produces a translation unit that does not compile, which is a message about a
        generated file somebody then has to trace back to the description that caused it.

        The types header makes an enum's name a typedef name beside the enumerators, so an
        enumerator spelling it, of that enum or of another, is the same clash inside the header
        itself, which gcc refuses as a symbol redeclared as another kind. Filed at the enum that
        states the enumerator, with a note at the enum it names; an enum stated twice is one
        typedef, and one finding.
        """
        for name, refs in ordered:
            where = refs[0].location("definition.name")
            known = self._enums.enumerators.get(name)
            if known is not None:
                enum_name, location = known
                self._bag.add(
                    "name-collision",
                    f"'{name}' is declared as a variable and is also an enumerator of enum "
                    f"'{enum_name}'; both become the same c identifier",
                    where,
                    notes=[("enumerator declared here", location)],
                )
            declared = self._enums.by_name.get(name)
            if declared is not None:
                self._bag.add(
                    "name-collision",
                    f"'{name}' is declared as a variable and is also the name of an enum; the "
                    f"types header makes that a typedef name, which c keeps in the same "
                    f"namespace as the variable",
                    where,
                    notes=[("enum declared here", declared[1])],
                )
        for name in sorted(self._enums.by_name):
            known = self._enums.enumerators.get(name)
            if known is None:
                continue
            enum_name, location = known
            self._bag.add(
                "name-collision",
                f"enumerator '{name}' of enum '{enum_name}' is also the name of an enum; the "
                f"types header makes that a typedef name, which c keeps in the same namespace as "
                f"the enumerator",
                location,
                notes=[("enum declared here", self._enums.by_name[name][1])],
            )

    def _check_constant_collisions(self, ordered: list[tuple[str, list[DeclarationRef]]]) -> None:
        """A declared constant cannot share a name with anything else the headers declare, nor
        with a scalar type.

        The constant reaches the generated code as an identifier of its own, in the same
        file scope namespace as the variables, the typedef names and the enumerators - and
        the example templates emit it as a preprocessor definition, which replaces the other
        occupant textually wherever it appears. Exactly the pairs of the specification are
        compared: a constant against a data object, an enum, an enumerator, a declared type
        and the member of a structure. Of the types, a scalar type is the one no header
        declares, and it is kept from a constant by DDD's own rule, as from a variable
        (:data:`_DDDS_OWN_NAMESPACE`). A member has a namespace of its own in c, so it is the
        one pair that is not a clash of identifiers but of the macro with the text it
        replaces: ``#define raw 4`` a few lines above ``uint16_t raw;`` leaves ``uint16_t 4;``
        in the same header, which no compiler accepts.
        """
        by_name = dict(ordered)
        members = self._members_by_name()
        for name in sorted(self._constants):
            entry = self._constants[name]
            refs = by_name.get(name)
            if refs:
                self._bag.add(
                    "name-collision",
                    f"'{name}' is declared as a variable and is also a declared constant; "
                    f"both become the same c identifier",
                    refs[0].location("definition.name"),
                    notes=[("constant declared here", entry.location())],
                )
            known = self._enums.enumerators.get(name)
            if known is not None:
                enum_name, location = known
                self._bag.add(
                    "name-collision",
                    f"'{name}' is a declared constant and also an enumerator of enum "
                    f"'{enum_name}'; both become the same c identifier",
                    entry.location(),
                    notes=[("enumerator declared here", location)],
                )
            declared_enum = self._enums.by_name.get(name)
            if declared_enum is not None:
                self._bag.add(
                    "name-collision",
                    f"'{name}' is a declared constant and also the name of an enum; both "
                    f"become the same c identifier",
                    entry.location(),
                    notes=[("enum declared here", declared_enum[1])],
                )
            declared_type = self._types.get(name)
            if declared_type is not None:
                kind, declared_by = _type_held(declared_type)
                why = (
                    f"{declared_by}, and both become the same c identifier"
                    if declared_by is not None
                    else _DDDS_OWN_NAMESPACE
                )
                self._bag.add(
                    "name-collision",
                    f"'{name}' is a declared constant and also the name of {kind}; {why}",
                    entry.location(),
                    notes=[("type declared here", declared_type.location())],
                )
            # All of the holders rather than the first: two structures may each have a ``raw``,
            # and the constant breaks the declaration of both, in one header, so naming one of
            # them would send the reader back for the next after the first edit.
            for holder, position in members.get(name, ()):
                self._bag.add(
                    "name-collision",
                    f"'{name}' is a declared constant and also a member of structure "
                    f"'{holder.name}'; a constant is a preprocessor definition in the same "
                    f"header, and it replaces the member's name where the structure declares "
                    f"it",
                    entry.location(),
                    notes=[("member declared here", holder.location(f"members[{position}].name"))],
                )

    def _members_by_name(self) -> dict[str, list[tuple[LoadedType, int]]]:
        """Every structure member's name, with the structure and the position holding it.

        Built once for the constants' check, in one walk over the structures in type name
        order, so that a name's holders are listed in that order and a constant is answered by
        a lookup: asked of every structure for every constant, the check cost constants times
        members on a project with no finding at all.
        """
        index: dict[str, list[tuple[LoadedType, int]]] = {}
        for type_name in sorted(self._types):
            holder = self._types[type_name]
            if holder.structure is None:
                continue
            for position, member in enumerate(holder.structure.members):
                index.setdefault(member.name, []).append((holder, position))
        return index

    def _check_identity_collisions(
        self, ordered: Sequence[tuple[str, list[DeclarationRef]]]
    ) -> None:
        """Two objects claiming one identity, which is a copied declaration nine times in ten.

        Reported on the second one in name order rather than on both, so the finding names a
        place to edit; the first is named in the message. The one that keeps the id is the
        one the comparison of a later delivery would pair, and choosing that by file order
        would make the report depend on the order of the includes.

        Walked over the census, as ownership is: a declaration that was dropped still wrote
        the id down. Read over the surviving declarations only, a copied declaration whose
        type nobody declares hid the copied id along with itself, and the reader met it as a
        second wave once the first cause was fixed - two mistakes made in one edit, reported
        one release apart.
        """
        seen: dict[str, DeclarationRef] = {}
        for name, refs in ordered:
            for ref in refs:
                identity = ref.definition.id
                if identity is None or not ref.scope.is_producer:
                    continue
                first_ref = seen.setdefault(identity, ref)
                if first_ref.name != name:
                    self._bag.add(
                        "duplicate-id",
                        f"'{name}' carries the id '{identity}', which '{first_ref.name}' "
                        f"already carries; an id is one object's alone, and two objects "
                        f"sharing one make a later comparison pair the wrong pair",
                        ref.location("definition.id"),
                        notes=[
                            ("first carries the id here", first_ref.location("definition.id")),
                        ],
                    )

    def _refuse(
        self,
        check: str,
        message: str,
        location: Location,
        ref: DeclarationRef,
        notes: Sequence[tuple[str, Location | None]] = (),
    ) -> None:
        """Report why a declaration cannot resolve, and what the silence costs when it is not.

        Every finding routed through here drops the declaration: an array of no known length,
        a variable of a type nobody declares, a structure used where its shape does not fit -
        none of them is something anything downstream can reason about. Dropping is right, and
        it does not depend on the severity the finding is given, which is where relaxing one
        turns into a hazard: with the cause silenced, ``ddd list`` prints a table one row short
        and exits zero, and ``ddd dump`` archives a dictionary the variable is missing from.

        So the consequence is reported even when the cause is not - and only then, because a
        finding that already says the declaration could not resolve does not want it twice.

        The drop is recorded against the declaration rather than the name, because a name may
        be declared by several components and only some of those declarations dropped.
        """
        explained = self._bag.add(check, message, location, notes) is not None or (
            self._silenced_by_construction(check)
        )
        self._dropped[ref.key] = self._dropped.get(ref.key, False) or explained
        if explained:
            return
        self._bag.add(
            "incomplete-project",
            f"the declaration of '{ref.name}' by component '{ref.component_name}' is not in "
            f"the data dictionary: the {check} that says why is not reported, so nothing "
            f"reading the dictionary - the listing, the dump, every backend - carries it either",
            location,
        )

    def _silenced_by_construction(self, check: str) -> bool:
        """Whether this run is itself the reason nobody reported that check.

        A component read on its own - ``ddd check --standalone``, a build's per-component
        target, a file in an editor that no build claims - is not shown the files its
        constants, types, sections and axes are declared in, so the checks about them are
        silenced by :data:`~ddd.diagnostics.STANDALONE_POLICY` rather than by anybody's
        opinion of them. A declaration dropped for one of those is not an omission: what it
        names is there, in a file this run was not handed.

        Every other silence is a caller's own ``-W``, and a declaration dropped for one of
        those leaves the listing, the dump and every backend a row short - which is exactly
        what ``incomplete-project`` exists to say, whether the run was given one component or
        a whole project.

        A project root read under the same floor is another case: ``--standalone`` holds the
        checks back for the whole project, and the run was handed every file the project lists,
        so what a declaration names and no file declares is missing from the project rather than
        from the run. A declaration dropped for it is an omission there, and is said.
        """
        return (
            self._bag.policy.standalone
            # A component root reads no project, and a project root is the first it reads.
            and not self._workspace.projects
            and CHECKS[check].needs_every_component
        )

    def _shape_resolves(self, ref: DeclarationRef) -> bool:
        """Whether every constant this declaration's shape names is declared.

        Reported where the name is written - the dimension entry, or the ``size`` key - and
        a declaration whose shape does not resolve is dropped the way one naming an unknown
        type is: a dimension without a value is storage without a size, and everything
        downstream would be reasoning about an array of no known length.
        """
        resolves = True
        for named, key in spelled_dimensions(ref.definition):
            location = ref.location(f"definition.{key}")
            if named not in self._constants:
                self._refuse(
                    "unknown-constant",
                    f"'{ref.name}' is dimensioned by '{named}', which is not a constant any "
                    f"file of this project declares{self._nearest_constant(named)}",
                    location,
                    ref,
                )
                resolves = False
            elif not _is_length(self._constants[named].value):
                self._refuse(
                    "dimension-value",
                    f"'{ref.name}' is dimensioned by '{named}', whose value is "
                    f"{self._constants[named].value}; {_LENGTH_RULE}",
                    location,
                    ref,
                )
                resolves = False
        return resolves

    def _shape_fits(self, ref: DeclarationRef) -> bool:
        """Whether the array this declaration describes is one the outputs could carry.

        Asked once the shape has resolved to numbers and the type it names is known, which is
        the earliest either limit can be applied, and before anything expands the shape: the
        c backend broadcasts a scalar ``init`` into one literal per element, and a structured
        variable is flattened into one leaf per member per element. Both used to be reached
        with whatever the file said, so an array of a billion was a run with no output and no
        end rather than a finding.

        Three limits, because an array costs the outputs three ways. An array of values is one
        declaration and one ``MATRIX_DIM`` however long it is, so only
        :data:`~ddd.models.MAX_ELEMENTS` speaks about it; an array of structures is spread out,
        so it is weighed in leaves first - the tighter and the more telling of the two answers -
        and by its elements after, the cap every array has, which alone answers for a structure
        whose members are every one of them opaque and so contributes no leaf at all.
        :data:`~ddd.models.MAX_DIMENSIONS` is about neither: it bounds how far the walks that
        expand a shape descend, and it comes first because a shape of a thousand dimensions of
        one element is under both of the other two.

        Reported where the shape is written, which is ``size`` on an axis and ``dimensions``
        everywhere else, and routed through :meth:`_refuse` so that the declaration is
        dropped and the objects referring to it follow it out. The two limits that need only
        the definition - the dimensions it states, and the elements its numbers come to, each
        constant it names counted as one - are the models' to say as well
        (:func:`ddd.models.definition_problem`), in these sentences, so that nothing writing a
        definition offers one that is refused here: an array of values whose numbers alone pass
        the cap is said in the models' sentence whatever its constants come to, and only one within
        it by its numbers is weighed as its constants resolve. An array of structures is weighed
        in leaves first, which the models cannot do, the structure being another entry: they
        refuse it too, where its numbers pass the cap, in the sentence of its elements.
        """
        definition = ref.definition
        spelled = definition.declared_shape
        if spelled is None:
            # A curve or a map is shaped by its axes, and each axis is an array of its own,
            # weighed here when its own declaration is collected. That bounds a curve, whose
            # shape is one axis, but not a map, whose shape is the product of two - only
            # known once every axis has resolved, which `_refuse_wide_maps` weighs once `run`
            # has turned axes into numbers.
            return True
        location = ref.location(
            "definition.size" if isinstance(definition, Axis) else "definition.dimensions"
        )
        problem = dimensions_problem(f"'{ref.name}'", spelled)
        if problem is not None:
            self._refuse("schema", problem, location, ref)
            return False
        elements = math.prod(self._numeric_shape(spelled))
        named = definition.declared_type
        if named is not None and self._is_structure(named):
            # Present for every structure a declaration can still resolve as: one refused
            # before the count was poisoned, and this declaration was dropped at its type.
            leaves = elements * self._type_leaves[named]
            if leaves > _MAX_LEAVES:
                self._refuse(
                    "schema",
                    f"'{ref.name}' would contribute {leaves} leaves; DDD carries at most "
                    f"{_MAX_LEAVES}",
                    location,
                    ref,
                )
                return False
        problem = written_elements_problem(f"'{ref.name}'", spelled) or elements_problem(
            f"'{ref.name}'", elements
        )
        if problem is not None:
            self._refuse("schema", problem, location, ref)
            return False
        return True

    def _refuse_wide_maps(
        self,
        resolved: list[tuple[str, list[DeclarationRef]]],
        shapes: dict[str, tuple[Shape, WrittenShape]],
        owners: dict[str, DeclarationRef | None],
    ) -> list[tuple[str, list[DeclarationRef]]]:
        """Drop a map whose two axes multiply past `MAX_ELEMENTS`, keeping everything else.

        `_shape_fits` weighs every other shape while a declaration is still being collected,
        but a curve and a map write no `declared_shape` of their own and pass through it
        unweighed. A curve is safe left that way: its one axis already passed `_shape_fits`
        at the cap on its own account, so the curve's shape can never exceed it either. A map
        is not - each axis is bounded, but their product is not, and the product is only a
        number once `_resolve_shape` has turned both axes into one, which `run` does after
        ownership and `_effective` are settled. So this runs as a second pass over
        `resolved`, the earliest point a map's shape is known, rather than moving
        `_shape_fits` itself to after axis resolution and reworking how a drop there reaches
        referrers.

        Refused at the owning declaration's whole `definition`: a map states no field a
        finding could sit at the way `dimensions` or an axis's `size` can. The name is
        dropped from what is returned exactly as one absent for any other reason is, so
        nothing after this builds a variable, an a2l record or a generated literal for it -
        and nothing needs re-running, because a map is never a reference target and `schema`
        is a fixed error, always reported.
        """
        oversized: set[str] = set()
        for name, refs in resolved:
            definition = self._effective[name]
            if definition.declared_shape is not None:
                continue
            elements = math.prod(shapes[name][0])
            if elements <= MAX_ELEMENTS:
                continue
            oversized.add(name)
            owner = owners[name] or refs[0]
            self._refuse(
                "schema",
                f"{definition.kind.value} '{name}' would hold {elements} elements over its "
                f"axes; DDD carries at most {MAX_ELEMENTS}",
                owner.location("definition"),
                owner,
            )
        return [(name, refs) for name, refs in resolved if name not in oversized]

    def _dimension_value(self, dimension: int | str) -> int:
        """The number a dimension resolves to; a name looks its constant up.

        Only ever asked once the spelling has resolved: a declaration or a type whose shape
        names an unknown constant, or one whose value is no length, was reported and dropped
        before anything got this far.
        """
        if isinstance(dimension, int):
            return dimension
        value = self._constants[dimension].value
        assert isinstance(value, int)  # _is_length held where the shape named it
        return value

    def _numeric_shape(self, shape: WrittenShape) -> Shape:
        """The shape with every named dimension resolved to its number."""
        return tuple(self._dimension_value(dimension) for dimension in shape)

    def _resolve_type(self, ref: DeclarationRef) -> DeclarationRef | None:
        """Fill in the type a declaration names, or report that it names nothing.

        Done before anything else looks at the declaration, because a definition whose type is
        unknown has no datatype: every later check on it would be reasoning about nothing. What
        comes out the other side is an ordinary definition with its storage and its meaning
        spelled out, so nothing downstream needs to know a type was ever involved.
        """
        definition = ref.declaration.definition
        named = definition.declared_type
        if named is None:
            return ref if self._limits_stay_finite(ref) else None
        declared = self._types.get(named)
        if declared is None:
            self._refuse(
                "unknown-type",
                f"'{ref.name}' is declared as '{named}', which is neither a base datatype nor a "
                f"type any file of this project declares{self._nearest_type(named)}",
                ref.location("definition.typename"),
                ref,
            )
            return None
        entry = declared.declared
        if isinstance(entry, ExternalType):
            # The same family of refusal a structure gets for a kind that does not fit: the
            # type is perfectly good, and the use made of it is not. DDD knows neither the
            # layout nor the meaning of an external type, so a whole variable of one is a
            # definition the checks could say nothing about.
            self._refuse(
                "type-kind",
                f"'{ref.name}' is declared as '{named}', but that is an external type, whose "
                f"layout and meaning DDD does not know; only a structure member may name one",
                ref.location("definition"),
                ref,
                notes=[("declared here", declared.location())],
            )
            return None
        if isinstance(entry, StructType):
            if named in self._poisoned_types:
                # A variable of a structure whose leaves cannot be resolved cannot be resolved
                # either; what poisoned the structure decides whether anything says so.
                self._drop_for_type(ref, named)
                return None
            # Kept as it was written. A structured variable has no single datatype, no limits
            # and no initial value, so it takes a road of its own from here on; what it shares
            # with every other declaration - who owns it, who reads it, what it is called - is
            # settled on the way by exactly the same checks.
            return ref if self._structure_fits(ref, named, declared) else None
        if named in self._poisoned_types:
            # The refused conversion sits at the scalar type; a variable of it has no limits
            # to resolve, so it goes the same way a structured one does.
            self._drop_for_type(ref, named)
            return None
        if isinstance(entry.conversion, StringConversion) and not self._string_type_fits(
            ref, named, declared, entry
        ):
            return None
        # A scalar type fixes what the value means and nothing about the variable, so only the
        # four it fixes are filled in. The definition already refused to restate any of them.
        return replace(
            ref,
            resolved=definition.model_copy(
                update={
                    "datatype": entry.datatype,
                    "unit": entry.unit,
                    "conversion": entry.conversion,
                    "limits": entry.limits,
                }
            ),
        )

    def _string_type_fits(
        self, ref: DeclarationRef, named: str, declared: LoadedType, entry: ScalarType
    ) -> bool:
        """A declaration naming a string type is a one dimensional measurement or value block.

        The type fixes that the bytes are text and the declaration states how many there
        are, so the shape rule a definition stating the conversion itself answers in the
        contract - :func:`check_string_shape` - is answered here, where the declaration is,
        with the type it names beside it; a display format is refused for the same reason
        the contract refuses one. Refused rather than resolved: a string with no dimension
        or on a table kind is nothing the a2l backend has a record for.

        The rule needs the declaration and the type it names, so it is the models' to say as well
        (:func:`ddd.models.string_type_problem`), in this sentence, to whatever writes a
        definition with the project's types beside it.
        """
        problem = string_type_problem(ref.declaration.definition, named, entry.conversion)
        if problem is None:
            return True
        self._refuse(
            "schema",
            problem,
            ref.location("definition"),
            ref,
            notes=[("declared here", declared.location())],
        )
        return False

    def _drop_for_type(self, ref: DeclarationRef, named: str) -> None:
        """Drop a declaration of a poisoned type, and say so when nothing else did.

        The cycle, the unknown member type or the refused conversion is reported at the type,
        and a second finding here would only repeat it with a worse location. Unless the
        first was silenced: then the variable would simply be gone, from the listing, the
        dump and every backend, and the one place that can say so is this declaration.
        """
        cause = self._poisoned_types[named]
        explained = cause.reported or self._silenced_by_construction(cause.check)
        self._dropped[ref.key] = explained
        if explained:
            return
        self._bag.add(
            "incomplete-project",
            f"the declaration of '{ref.name}' by component '{ref.component_name}' is not in "
            f"the data dictionary: it names the type '{named}', and the {cause.check} that "
            f"says why the type is unusable is not reported, so nothing reading the "
            f"dictionary - the listing, the dump, every backend - carries it either",
            ref.location("definition.typename"),
            notes=[("the type is unusable from here", cause.location)],
        )

    def _structure_fits(self, ref: DeclarationRef, named: str, declared: LoadedType) -> bool:
        """Whether this declaration can be the structure it names.

        Two of the keys a definition may carry are refused on a structured one rather than
        ignored. ``init``, because what a structure starts as is written by the code that starts
        it and the contract has no form for stating it per member; and ``kind``, every kind but
        the two, because a curve, a map, an axis or a value block refers to other objects or is
        an array of one datatype, and a structure is neither.

        ``dimensions`` is *not* refused: an array of structures contributes its elements, each
        at its own path, which is the same thing an array of them inside a structure does.
        """
        definition = ref.declaration.definition
        problem: str | None = None
        if definition.kind not in MEMBER_OBJECT_KINDS:
            offered = " or ".join(f"'{kind.value}'" for kind in MEMBER_OBJECT_KINDS)
            problem = (
                f"the kind '{definition.kind.value}' refers to other objects or is an array "
                f"of one datatype, and a structure is neither; a structured object is "
                f"{offered}"
            )
        elif definition.init is not None:
            problem = "the initial value of a structure is written by the code that starts it"
        if problem is None:
            return True
        self._refuse(
            "type-kind",
            f"'{ref.name}' is declared as the structure '{named}', but {problem}",
            ref.location("definition"),
            ref,
            notes=[("declared here", declared.location())],
        )
        return False

    def _limits_stay_finite(self, ref: DeclarationRef) -> bool:
        """Refuse a datatype and conversion pair whose derived limits are not finite, where the
        declaration states no limits of its own.

        ``float64`` under a factor of 1.8 runs past the largest float there is. Limits of
        infinity are not a range the dictionary, the a2l or a calibration tool can carry, so
        the pair is refused where it is written rather than resolved into an object every
        output would choke on; the declaration is dropped and the run reports the rest. Stated
        limits are what the object resolves to instead, so a declaration stating them is taken:
        nothing infinite reaches an output, and a ``float64`` in degF can be described. A
        declaration leaving them to another is still asked, as the models ask a definition alone.

        The question needs nothing of the project, so whatever writes a definition asks it first
        (:func:`ddd.models.definition_problem`), with the same predicate and the same sentence.
        """
        definition = ref.declaration.definition
        datatype = definition.datatype
        assert datatype is not None
        assert definition.conversion is not None
        if definition.limits is not None or derived_range_is_finite(
            definition.conversion, datatype.raw_min, datatype.raw_max
        ):
            return True
        # Not routed through _refuse: schema cannot be overridden, so the second finding
        # _refuse writes when a cause is silenced would describe what cannot happen here.
        # Whether the drop is explained is still read off the call rather than assumed.
        self._dropped[ref.key] = (
            self._bag.add(
                "schema", infinite_limits_message(datatype), ref.location("definition.conversion")
            )
            is not None
        )
        return False

    def _collect_component(self, loaded: LoadedComponent) -> None:
        component = loaded.component
        self._reserved_name(
            f"component name '{component.name}'",
            component.name,
            loaded.location("component.name"),
            file_scope=False,
        )
        if not component.interface:
            self._bag.add(
                "empty-component",
                f"component '{component.name}' declares no variable",
                loaded.location(),
            )

        repeats = _repeats(loaded)
        for index, declaration in enumerate(component.interface):
            original = DeclarationRef(loaded, index, declaration)
            if index in repeats:
                previous = DeclarationRef(
                    loaded, repeats[index], component.interface[repeats[index]]
                )
                self._bag.add(
                    "duplicate-declaration",
                    f"component '{component.name}' declares '{original.name}' twice "
                    f"(as {previous.scope.value} and as {original.scope.value})",
                    original.location(),
                    notes=[("first declared here", previous.location())],
                )
                continue
            ref = self._resolve_type(original)
            # The resolved form goes into the census when there is one: ownership is decided
            # over the census, and what the owning declaration says the object is has to be
            # the definition with the type it names filled in.
            self._census[original.name].append(original if ref is None else ref)
            if ref is None:
                # Its datatype names nothing this project declares, or a type that was
                # refused, and the finding sits there. The declaration is dropped - every
                # later check would be reasoning about a value with no storage - but what
                # needs neither storage nor shape still runs: the name it takes, and the
                # claims a consumer may not make.
                assert original.key in self._dropped
                self._check_declared_name(original)
                continue
            if not self._shape_resolves(ref):
                # A dimension names a constant nobody declares, which is now reported. The
                # declaration is dropped the way one naming an unknown type is - an array
                # of no known length is storage nothing downstream can reason about - but
                # every check that does not need the resolved shape still runs: an init
                # outside the datatype is wrong whatever the shape turns out to be, and
                # silencing unknown-constant must not silence that.
                self._check_declaration(ref)
                continue
            if not self._shape_fits(ref):
                # More elements, or more leaves, than anything downstream could carry. The
                # declaration is dropped for the same reason as above and the checks that do
                # not need the shape still run, which is also what keeps the refusal ahead of
                # every expansion: what an init says is read here, and never broadcast.
                self._check_declaration(ref)
                continue
            self._refs[ref.name].append(ref)
            self._check_declaration(ref)

    def _check_declared_name(self, ref: DeclarationRef) -> None:
        """The checks that need neither the storage nor the shape of the declaration.

        Split out so a declaration that is dropped because its type resolves to nothing
        still gets them: whether the name is reserved, whether a consumer claims something it
        does not own, and whether a raster sits on a kind no daq list carries are questions
        about the declaration alone, and silencing the finding that dropped it must not
        silence these.
        """
        definition = ref.definition

        self._reserved_name(
            f"variable name '{definition.name}'",
            definition.name,
            ref.location("definition.name"),
            file_scope=True,
        )

        if not ref.scope.is_producer:
            # Reported where the claim is written rather than where it is overruled: the
            # producer may be in a file this author has never opened, and the fix is here.
            for key, check, what in PRODUCER_KEYS:
                if getattr(definition, key) not in (None, {}):
                    self._bag.add(
                        check,
                        f"'{definition.name}': {what} is decided by the component that "
                        f"produces the variable, not by '{ref.component_name}', which reads it",
                        ref.location(f"definition.{key}"),
                    )

        if ref.scope.is_producer and definition.id is None:
            # Info, and optional, because the key is an adoption: a project that has migrated
            # turns this into its gate with -W missing-id=error, and one that has not is not
            # stopped by a run that reports something it has not started doing.
            self._bag.add(
                "missing-id",
                f"'{definition.name}' has no 'id', so a later delivery that renames it "
                f"reports a removal and an unrelated addition; 'ddd id --assign' writes one",
                ref.location("definition.name"),
            )

        if definition.raster is not None and definition.is_calibration:
            self._bag.add(
                "raster-kind",
                f"'{definition.name}' ({definition.kind.value}) states the raster "
                f"'{definition.raster}', but no daq list carries a calibration object",
                ref.location("definition.raster"),
            )

    def _check_declaration(self, ref: DeclarationRef) -> None:
        definition = ref.definition

        self._check_declared_name(ref)

        if definition.declared_type is not None and self._is_structure(definition.declared_type):
            # A structured object has no single storage, so there is nothing here to check it
            # against: its members carry the datatype, the conversion and the limits, and are
            # checked as the leaves they become. Its own keys were checked when it resolved.
            return

        self._check_init(definition, ref.location("definition.init"))

        if ref.resolved is not None:
            # The limits and the conversion were filled in from the scalar type this names,
            # and the type has already answered for both where it is declared - once, at the
            # file that would have to be edited. Repeating them here would report one mistake
            # once per component and point every copy at a key nobody wrote. What is the
            # declaration's own is its ``init``, checked above.
            return

        self._check_limits(definition, ref.location("definition.limits"))

        assert definition.conversion is not None  # it names a base datatype, which states one
        # At the conversion, where the enum or the table is written, as it is on a declared type:
        # the whole definition is what an editor underlines for a finding located there, and the
        # name, the datatype and the limits have nothing to do with this one.
        self._check_conversion(
            definition.conversion,
            definition.storage,
            _Storage.of(definition.storage),
            f"'{definition.name}'",
            ref.location("definition.conversion"),
        )

    def _check_init(self, definition: DataObject, location: Location) -> None:
        """What an init holds that its storage cannot: one finding per way of being wrong.

        The ways are counted, not the elements. A table typed one datatype too narrow is one
        mistake - the datatype of the declaration - made once and true of every element, and
        reported per element it buried the reader: a ``uint8[4096]`` initialised with 300 was
        4096 identical lines at one pointer, half a megabyte of text, and 4096 diagnostics on
        one range in the editor. No per-element pointer exists to lose, so the count and the
        values that differ say everything the list of them said.

        Text is the one init this weighs without a number to weigh: only a string object
        takes one, and that is a question about the conversion, which every declaration
        answers whether or not its shape resolved. Left to :meth:`_check_string_init`, which
        is reached only once the object is built, silencing the constant a dimension names
        silenced this as well - and what an init says is wrong outside the datatype whatever
        the shape turns out to be.

        A truth value and a number are two spellings, each its own datatype's: a ``boolean`` is
        written ``true``, ``false``, ``1`` or ``0``, and every other datatype as a number. Taken
        across, ``true`` reached the generated c of a ``uint8`` as ``1U`` and of a ``float32`` as
        ``1.0F``, and the dictionary as ``true``, a number the description never wrote; and
        ``1.0`` passed on a ``boolean`` where it is refused on a ``uint8``.
        """
        if isinstance(definition.init, str):
            conversion = definition.conversion
            assert conversion is not None  # a structured declaration refuses an init outright
            if not isinstance(conversion, StringConversion):
                self._bag.add(
                    "init-invalid",
                    f"'{definition.name}' is initialised with text, but its conversion is "
                    f"{conversion.describe()}; only a string object takes a string init",
                    location,
                )
            # The printable and terminator rules need the resolved length, so they stay with
            # the shape, in :meth:`_check_string_init`.
            return
        values = definition.scalar_values()
        faults, _ = _init_by_fault(definition, values)
        for offending, spell, predicate in faults:
            self._report_init(offending, values, spell, predicate, location)

    def _the_table_of(self, ref: DeclarationRef) -> tuple[str, Location]:
        """The note leading to the table a declaration reads its values by: its own, or the one the
        scalar type it names fixes."""
        if ref.resolved is None:
            return ("the table is stated here", ref.location("definition.conversion"))
        return self._table_of_type(_named_type(ref))

    def _table_of_type(self, named: str) -> tuple[str, Location]:
        """The note leading to the table the scalar type of that name fixes."""
        return (
            f"the table is fixed here, by the type '{named}'",
            self._types[named].location("conversion"),
        )

    def _check_init_is_covered(self, ref: DeclarationRef) -> None:
        """An init its table gives no reading: a raw value outside the points or, where the table
        does not interpolate, one that is no point.

        ``init-outside-limits``, a warning as for a value past them: the storage holds the value,
        and a calibration tool shows nothing for what the object starts as. Told where the table
        states a ``default`` as well, which is what a tool shows for a value it cannot read and
        not what the value means. Such a value is not weighed against the limits
        (:func:`~ddd.models.reads_outside`): one mistake is one finding.
        """
        definition = ref.definition
        conversion = definition.conversion
        if definition.init is None or not isinstance(conversion, TableConversion):
            return
        values = definition.scalar_values()
        _, held = _init_by_fault(definition, values)
        first, last = (format_number(conversion.points[at][0]) for at in (0, -1))
        beyond = (
            f"is outside the points of its conversion table, {first} to {last}"
            if conversion.interpolate
            else "is no point of its conversion table"
        )
        default = conversion.default
        shown = (
            "and the table states no default for it"
            if default is None
            else f"so a calibration tool shows the default {format_number(default)} for it"
        )
        self._report_init(
            [value for value in held if not conversion.covers(value)],
            values,
            _as_written,
            f"{beyond}, {shown}",
            ref.location("definition.init"),
            check="init-outside-limits",
            notes=[self._the_table_of(ref)],
        )

    def _check_init_within_limits(
        self, ref: DeclarationRef, limits_reference: DeclarationRef | None
    ) -> None:
        """An init whose reading lies outside the limits the object resolves to: a warning.

        ``init-outside-limits``. The storage holds the value, so it is no ``init-invalid``, and
        the limits are the range the a2l gives a calibration tool, which then refuses to set the
        object to what it starts as. They are the limits the object resolves to, whoever states
        them: the declaration, another declaration of the object, or the scalar type it names.
        Where nobody states any they are derived, and a derived range holds every value the
        storage does but an enumeration's, which is the span of its enumerators: an init is
        weighed against that span as against stated limits, and not against the enumerators one
        by one, so a value between two of them is no finding. They are the enumerators of its one
        list, which is what a calibration tool reads the init by, whichever this declaration
        states. A table's derived range holds every value its points cover, and one they do not is
        :meth:`_check_init_is_covered`'s.
        Each value is weighed on its reading, the physical value ``ddd list`` and the hover state
        beside the raw one, by :func:`~ddd.models.reads_outside`: a reading that is a whole number,
        an integer's count under a conversion that computes nothing, is compared exactly, and a
        computed one with the relative tolerance taken of the magnitudes that produced it and of
        the limit, so that a reading at a limit is no finding for rounding, a limit of 0 that the
        count and the offset cancel to among them. Only the values the storage holds are weighed;
        one it does not is ``init-invalid``'s alone.
        """
        definition = ref.definition
        if definition.init is None:
            return
        conversion = definition.conversion
        assert conversion is not None  # every plain definition has one once its type resolved
        first = self._enums.first(conversion)
        if first is not None:
            conversion = first[0]
        notes: list[tuple[str, Location | None]] = []
        if limits_reference is not None:
            limits = limits_reference.definition.limits
            assert limits is not None  # stating limits is what made it the reference
            low, high = limits.min, limits.max
            if limits_reference.resolved is not None:
                # The limits are written where the scalar type the declaration names is declared.
                named = _named_type(limits_reference)
                notes.append(
                    (
                        f"the limits are fixed here, by the type '{named}'",
                        self._types[named].location("limits"),
                    )
                )
            elif limits_reference is not ref:
                notes.append(
                    ("the limits are stated here", limits_reference.location("definition.limits"))
                )
        elif isinstance(conversion, EnumConversion):
            low, high = min(conversion.values), max(conversion.values)
            span = f"the limits are the span of the enumerators of '{conversion.name}'"
            if first is not None:
                notes.append((f"{span}, first defined here", first[1]))
            elif ref.resolved is not None:
                notes.append((span, self._types[_named_type(ref)].location("conversion")))
            else:
                notes.append((span, ref.location("definition.conversion")))
        else:
            return
        values = definition.scalar_values()
        _, held = _init_by_fault(definition, values)
        outside = [value for value in held if reads_outside(conversion, value, low, high)]

        def spell(value: float | int | bool) -> str:
            reading = raw_reading(conversion, value, definition.unit)
            return _as_written(value) if reading is None else f"{_as_written(value)} ({reading})"

        self._report_init(
            outside,
            values,
            spell,
            f"is outside the limits [{format_number(low)}, {format_number(high)}] "
            f"of '{ref.name}', the range a calibration tool offers",
            ref.location("definition.init"),
            check="init-outside-limits",
            notes=notes,
        )

    def _report_init(
        self,
        offending: Sequence[float | int | bool],
        values: Sequence[float | int | bool],
        spell: Callable[[Any], str],
        predicate: str,
        location: Location,
        *,
        check: str = "init-invalid",
        notes: Sequence[tuple[str, Location | None]] = (),
    ) -> None:
        """One finding for every init value wrong in the same way: ``init-invalid``, unless
        ``check`` names another.

        The first value is named as it always was, so that a declaration with one mistake
        reads exactly as it did. Where there are more, the count says how much of the init
        the mistake covers and the further spellings - at most three, and only the ones that
        differ from the first - say what else is in there. Shaped like
        :meth:`_check_enum_fits`, which already names an offending subset in one finding.
        """
        if not offending:
            return
        spelled = [spell(value) for value in offending]
        tail = ""
        if len(spelled) > 1:
            others = [text for text in dict.fromkeys(spelled) if text != spelled[0]]
            named = f", the others: {', '.join(others[:_INIT_VALUES_NAMED])}" if others else ""
            tail = f"; {len(spelled)} of the {len(values)} init values are wrong this way{named}"
        self._bag.add(check, f"init value {spelled[0]} {predicate}{tail}", location, notes)

    def _check_limits(self, definition: DataObject, location: Location) -> None:
        if definition.limits is None:
            return
        assert definition.conversion is not None
        self._check_limits_fit(
            definition.limits,
            definition.conversion,
            _Storage.of(definition.storage),
            f"'{definition.name}'",
            location,
        )

    def _check_limits_fit(
        self,
        limits: Limits,
        conversion: Conversion,
        storage: _Storage,
        named: str,
        location: Location,
    ) -> None:
        """Report limits the storage cannot hold, in one spelling wherever they are written.

        Three places write a datatype, a conversion and limits side by side - a declaration, a
        structure member and a scalar type - and the mistake is the same one in all three: the
        a2l carries a range the calibration tool offers and the storage cannot take. Shaped
        like :meth:`_check_enum_fits`, whose callers vary the bounds the same way, and phrased
        the way they phrase theirs: a member's two bits are not the ``uint8`` they sit in.

        An end that is a whole number - an integer's raw end under the identity, or an
        enumerator's value at an end of an enumeration's span (:func:`_range_held`) - computed
        nothing and rounded nothing, so a limit is held to it exactly: a relative tolerance is
        1.8e8 counts wide at the top of a ``uint64``. So is a table's end, whole or not, which is
        a physical value one of its points states. Only an end the conversion computed went
        through a float, and is weighed with the tolerance the arithmetic needs, taken of the
        largest term of the sum that computed it as well (:func:`~ddd.models.largest_term`), as
        an init's reading is: ``sint8`` under factor 0.7 and offset -88.9 derives a top of
        ``-1.4210854715202004e-14``, and a ``max`` of 0 is on it.

        An enumeration's span is that of its one list, which a note leads to where another
        declaration states it: what the calibration tool offers beside the limits is that list.
        An editor repeats that finding at the list, so its words say whose limits they are.
        """
        whose, held_by = "", f"that {storage.phrase} can represent with this conversion"
        notes: list[tuple[str, Location | None]] = []
        first = self._enums.first(conversion)
        if first is not None:
            conversion, stated_at = first
            whose = f" of {named}"
            held_by = f"of the enumerators of '{conversion.name}', as first defined"
            notes.append(("first defined here", stated_at))
        low, high = _range_held(conversion, storage.raw_min, storage.raw_max)
        stated = isinstance(conversion, TableConversion)
        below = (
            limits.min < low
            if stated or isinstance(low, int)
            else is_below(limits.min, low, scale=largest_term(conversion, low))
        )
        above = (
            limits.max > high
            if stated or isinstance(high, int)
            else is_above(limits.max, high, scale=largest_term(conversion, high))
        )
        if below or above:
            self._bag.add(
                "limits-out-of-range",
                f"limits [{format_number(limits.min)}, {format_number(limits.max)}]{whose} exceed "
                f"the range [{format_number(low)}, {format_number(high)}] {held_by}",
                location,
                notes=notes,
            )

    def _carrying[Stated: (DataObject, Member, ScalarType)](self, stated: Stated) -> Stated:
        """``stated`` as every output describes it: under an enum, with the enum's one list.

        That is the copy :attr:`_EnumRegistry.by_name` keeps, the one the types header declares,
        and not the one written beside the object. An object left with its own gave the a2l a
        table and limits the header contradicts, and hid from a comparison that the header had
        changed. Asked once every declaration is read, which is what settles the texts the kept
        copy documents its enumerators with.
        """
        conversion = stated.conversion
        if not isinstance(conversion, EnumConversion):
            return stated
        return stated.model_copy(update={"conversion": self._enums.by_name[conversion.name][0]})

    def _register_enum(
        self, conversion: EnumConversion, location: Location, storage: _Storage | None = None
    ) -> tuple[EnumConversion, Location] | None:
        """Keep the first copy of an enum, and hold every later one to it.

        Returns the enum's one list, with the place that states it, where ``conversion`` states
        another (:meth:`_EnumRegistry.first`).
        """
        known = self._enums.by_name.get(conversion.name)
        if known is None:
            self._enums.by_name[conversion.name] = (conversion, location)
            self._reserved_name(
                f"enum name '{conversion.name}'", conversion.name, location, file_scope=True
            )
            self._check_enum_names(conversion, location)
            self._check_enum_values(conversion, location, storage)
            return None
        # The header declares the names of the first copy alone. Those a conflicting copy adds are
        # screened all the same, since the project may keep that copy instead: an enumerator the
        # first has not got used to take its c identifier without anybody looking.
        self._check_enum_names(conversion, location)
        previous, previous_location = known
        first = self._enums.first(conversion)
        if first is not None:
            self._bag.add(
                "enum-conflict",
                f"enum '{conversion.name}' is defined with different enumerators",
                location,
                notes=[
                    (f"here: {conversion.spell_enumerators()}", None),
                    (f"first defined as: {previous.spell_enumerators()}", previous_location),
                ],
            )
            # Another list, whose own faults the first one's answers do not cover: whichever of
            # the two the project keeps, this is where they are put right.
            self._check_enum_values(conversion, location, storage)
        elif _documentation_rank(conversion) > _documentation_rank(previous):
            # Same enumerators, but this declaration documents more of them. Picking the
            # better documented variant rather than the first one keeps the generated types
            # header independent of the order the project happens to include its components in.
            # The place stays the first one: "first defined as" is what the note says, and a
            # reader sent to a file that agrees with the one in front of them learns nothing.
            self._enums.by_name[conversion.name] = (conversion, previous_location)
        return first

    def _check_enum_names(self, conversion: EnumConversion, location: Location) -> None:
        """The enumerators of one copy of an enum become c identifiers in the types header.

        Run for every copy, and for the names each of them introduces: a name this enum has
        already registered is this enum's, however many components spell it out, so it is
        passed over rather than reported as colliding with itself.
        """
        for enumerator in conversion.enumerators:
            previous = self._enums.enumerators.get(enumerator.name)
            if previous is not None and previous[0] == conversion.name:
                continue
            self._reserved_name(
                f"enumerator '{enumerator.name}' of enum '{conversion.name}'",
                enumerator.name,
                location,
                file_scope=True,
            )
            if previous is not None:
                enum_name, previous_location = previous
                self._bag.add(
                    "name-collision",
                    f"enumerator '{enumerator.name}' is defined by enum '{conversion.name}' "
                    f"and by enum '{enum_name}'; enumerators of different enums share one c "
                    f"namespace",
                    location,
                    notes=[("first defined here", previous_location)],
                )
                continue
            self._enums.enumerators[enumerator.name] = (conversion.name, location)

    def _check_enum_values(
        self, conversion: EnumConversion, location: Location, storage: _Storage | None
    ) -> None:
        by_value: dict[int, list[str]] = defaultdict(list)
        for enumerator in conversion.enumerators:
            by_value[enumerator.value].append(enumerator.name)
        for value, names in sorted(by_value.items()):
            if len(names) > 1:
                self._bag.add(
                    "enum-duplicate-value",
                    f"enum '{conversion.name}': {', '.join(names)} all have the value {value}",
                    location,
                )

        # C requires every enumerator to be representable as an 'int' (C11 6.7.2.2), which on
        # an embedded target is 32 bits wide. A larger value only compiles as a vendor
        # extension, so it is caught here rather than in the customer's build. A value that
        # does not even fit the declared storage already earns its finding against that
        # storage, so it is skipped here: one bad value, one finding.
        self._check_enum_fits(conversion, _C_INT, location, except_outside=storage)

    def _check_enum_fits(
        self,
        conversion: EnumConversion,
        storage: _Storage,
        location: Location,
        *,
        except_outside: _Storage | None = None,
    ) -> None:
        """Report the enumerators that storage cannot hold, phrased the way it names itself.

        One shape for three bounds: the c ``int`` every enumerator has to be representable
        in, the declared storage of the one object naming the enum, and the bitfield a member
        narrows that storage to. A value outside ``except_outside`` is reported against that
        bound instead and skipped here.
        """
        outside = [
            e for e in conversion.enumerators if not (storage.raw_min <= e.value <= storage.raw_max)
        ]
        if except_outside is not None:
            outside = [
                e for e in outside if except_outside.raw_min <= e.value <= except_outside.raw_max
            ]
        if outside:
            spelled = conversion.spell_enumerators(outside)
            self._bag.add(
                "init-invalid",
                f"enumerator(s) {spelled} of enum '{conversion.name}' do not fit into "
                f"{storage.phrase}",
                location,
            )

    def _check_first_enum_fits(
        self,
        conversion: EnumConversion,
        first: tuple[EnumConversion, Location],
        storage: _Storage,
        named: str,
        location: Location,
    ) -> None:
        """Report what the enum's one list holds that the storage of a copy that differs cannot.

        The header declares the first list and not the one written here, so its values are the
        ones the object is handed. An enumerator both lists give the same value is left to
        :meth:`_check_enum_fits`, which says it of the list in front of the reader. The finding has
        words of its own, for the note leads to the first list, where an editor repeats it: they
        say whose storage it is, and in those of the other check the repeat would be that list's own
        finding (``ddd.file_plans``).
        """
        carried, stated_at = first
        own = {(e.name, e.value) for e in conversion.enumerators}
        outside = [
            e
            for e in carried.enumerators
            if not (storage.raw_min <= e.value <= storage.raw_max) and (e.name, e.value) not in own
        ]
        if outside:
            spelled = carried.spell_enumerators(outside)
            self._bag.add(
                "init-invalid",
                f"enumerator(s) {spelled} of enum '{carried.name}', as first defined, do not fit "
                f"into {storage.phrase}, the storage of {named}",
                location,
                notes=[("first defined here", stated_at)],
            )

    def _check_table_fits(
        self,
        conversion: TableConversion,
        datatype: Datatype,
        storage: _Storage,
        location: Location,
    ) -> None:
        """Report the raw values of a table its storage cannot hold, one finding per way of being
        wrong, as :meth:`_check_init` reports an init's and by the same rule
        (:func:`~ddd.models.common.init_problem`), a bitfield's narrower range asked after it.

        A point the storage never holds is one the table was not made for: the raw value of
        another datatype, or a physical value written first.
        """
        wrong: dict[InitProblem, list[float]] = {way: [] for way in InitProblem}
        for raw, _ in conversion.points:
            way = init_problem(raw, datatype)
            if way is None and not storage.raw_min <= raw <= storage.raw_max:
                way = InitProblem.OUT_OF_RANGE
            if way is not None:
                wrong[way].append(raw)
        # A truth value is no point: the models refuse one.
        for way, spell, said in (
            (
                InitProblem.FRACTION,
                repr,
                f"are written as fractional numbers, but {storage.phrase} holds whole ones",
            ),
            (InitProblem.OUT_OF_RANGE, format_number, f"do not fit into {storage.phrase}"),
            (InitProblem.ROUNDS_TO_ZERO, format_number, f"round to zero in {storage.phrase}"),
        ):
            if wrong[way]:
                named = listed([spell(raw) for raw in wrong[way]], quoted=False)
                self._bag.add(
                    "init-invalid", f"raw value(s) {named} of the conversion table {said}", location
                )

    def _select_producer(self, name: str, refs: list[DeclarationRef]) -> DeclarationRef | None:
        """Determine the owning declaration and report every ownership violation.

        The owner is the first producer that resolved, not simply the first producer. The
        census carries dropped declarations, and the owner is the one the object is built
        from: taking the first in load order would let a dropped producer stand in for one
        beside it that resolved, :meth:`_absent` would read that owner as dropped, and the
        object would be left out whole. Whether it reaches the dictionary at all would then
        turn on which file the project lists first, which says nothing about either
        declaration. Only when every producer was dropped is the owner the first of them,
        and the name is absent - the true answer, because no declaration is left saying what
        the object is.

        The findings above are read over the whole census either way, dropped declarations
        included, and ``multiple-producers`` and ``local-conflict`` still name the first
        declaration in load order: they are about what the project declares, and which of
        those declarations the tool can then build from is a separate question.

        Among the producers that resolved, the ``local`` one owns the object and the rest go
        by component name. Both findings above are errors, so this only decides anything once
        one of them is relaxed - and then it decides what the generated files say: taking the
        first in load order let the order a project lists its components in choose whose unit,
        whose conversion and whose ``init`` every consumer's header carries. A ``local``
        declaration is preferred because it is the one that claims the object exclusively, and
        the name of a component is the same on every machine.
        """
        producers = [ref for ref in refs if ref.scope.is_producer]
        locals_ = [ref for ref in refs if ref.scope is Scope.LOCAL]
        consumers = [ref for ref in refs if ref.scope is Scope.INPUT]

        if locals_ and len(refs) > 1:
            for other in refs:
                if other is locals_[0]:
                    continue
                self._bag.add(
                    "local-conflict",
                    f"'{name}' is local to component '{locals_[0].component_name}' but is also "
                    f"declared as {other.scope.value} by component '{other.component_name}'",
                    other.location(),
                    notes=[("declared local here", locals_[0].location())],
                )
        elif len(producers) > 1:
            first, *rest = producers
            for other in rest:
                self._bag.add(
                    "multiple-producers",
                    f"'{name}' is written by component '{other.component_name}' and by "
                    f"component '{first.component_name}'; exactly one writer is allowed",
                    other.location(),
                    notes=[("also written here", first.location())],
                )
        elif not producers:
            for consumer in consumers:
                self._bag.add(
                    "missing-producer",
                    f"'{name}' is read by component '{consumer.component_name}' but no "
                    f"component declares it as output",
                    consumer.location(),
                )

        owning = [ref for ref in producers if ref.key not in self._dropped] or producers
        if not owning:
            return None
        return min(
            [ref for ref in owning if ref.scope is Scope.LOCAL] or owning,
            key=lambda ref: ref.component_name,
        )

    def _absent(
        self,
        ordered: list[tuple[str, list[DeclarationRef]]],
        owners: dict[str, DeclarationRef | None],
    ) -> dict[str, bool]:
        """The names that resolve to no object, each with whether a finding says why.

        Four ways in: every declaration of the name was dropped; the declaration that owns
        it was, in which case the consumers' copies describe storage nothing defines; a
        reference of its own names nothing, or names an object of the wrong kind; or,
        transitively, it refers to an absent name - a curve over a dropped axis cannot
        resolve its shape, and an axis whose ``input`` is a dropped measurement would leave a
        dangling name in the a2l. The finding for the root sits at the root cause, and a name
        that goes transitively is dropped without one of its own - ``unknown-reference``
        would claim that nobody declares the target, which is false. What every entry carries
        is whether that root finding was reported: an absence whose cause was silenced is the
        one this tool has to say out loud.

        Two phases, because a flag is only sound over the finished set. The set grows pass by
        pass, and a name met in an early pass can refer to one that goes only in a later one:
        a map over an axis dropped for a reported reason and an axis that goes because its
        ``input`` went silently reads as explained if it is judged while that second axis
        still looks present, and it is never judged again. So the first phase settles which
        names are absent and decides nothing else, and the second weighs every reference of
        each name once the set is whole. That second phase iterates as well, because the
        flags follow the references too - the map's answer needs the axis's, which needs the
        measurement's - and no order over the names walks every chain forwards.

        Fills ``_effective`` on the way, for exactly the names that have a definition to
        offer: the owner's, else the first surviving declaration's.
        """
        absent: dict[str, bool] = {}
        for name, refs in self._census.items():
            if name not in self._refs:
                # Not one declaration of it survived - a surviving one is in ``_refs`` - so the
                # drops are the whole story, and one explained drop explains the name.
                absent[name] = any(self._dropped[ref.key] for ref in refs)
        for name, refs in ordered:
            owner = owners[name]
            if owner is not None and owner.key in self._dropped:
                absent[name] = self._dropped[owner.key]
                continue
            self._effective[name] = (owner or refs[0]).definition

        # A reference nobody resolves drops the referrer, for the reason a dropped referent
        # does: a curve without its axis has no shape, and an axis naming an absent
        # measurement would leave a dangling name in the a2l. Decided here, over every name
        # with an effective definition - a name without one was already dropped, and
        # declared but dropped gets no second finding here - so that the drop propagates
        # like any other, and every reference of a name is weighed rather than only the
        # first bad one, because two unknown axes are two mistakes to fix. What the name
        # keeps is whether any of its refusals was reported.
        own: dict[str, bool] = {}
        for name, refs in ordered:
            definition = self._effective.get(name)
            if definition is None:
                continue  # dropped: it is a seed above, with the flag its drop gave it
            reference = owners[name] or refs[0]
            for key, target in definition.references.items():
                refused = self._refuse_reference(definition, key, target, reference)
                if refused is not None:
                    absent[name] = own[name] = own.get(name, False) or refused
                else:
                    # ``reference`` is the owner when there is one, else the first surviving
                    # declaration - a referrer with no producer of its own is judged by
                    # whichever component declared it first.
                    self._check_local_reference(definition, key, target, reference)

        # The seeds above carry their own flag, decided by what was dropped or refused. What
        # follows settles the names that go transitively: one reference to an absent name is
        # enough, and the flag each is entered with - explained, until the second phase says
        # otherwise - is never read here, only the membership is.
        transitive: list[str] = []
        settled = False
        while not settled:
            settled = True
            for name, definition in self._effective.items():
                if name in absent:
                    continue
                if any(target in absent for target in definition.references.values()):
                    absent[name] = True
                    transitive.append(name)
                    settled = False
        # Both absences the references decide are weighed here: a name that went with a target
        # of its own, and one whose own reference was refused. A map with a reported x_axis
        # and a y_axis that went silently is absent twice over, and half explained is not
        # explained, so the two answers have to meet.
        weighed = sorted({*transitive, *own})
        settled = False
        while not settled:
            settled = True
            for name in weighed:
                gone = [
                    (key, target)
                    for key, target in self._effective[name].references.items()
                    if target in absent
                ]
                # Kept for the report: which of the names this definition refers to took it
                # down, so the absence can be said at the key that names it. The silenced one,
                # because that is the absence nothing else mentions - unless a refusal of its
                # own was silenced, which is already in ``_via`` and outranks these: an absent
                # target at least leaves a declaration to look at, where a refused reference
                # leaves nothing but the check nobody reported.
                silenced = next(((key, target) for key, target in gone if not absent[target]), None)
                if silenced is not None and name not in self._dangling:
                    self._via[name] = silenced
                # A name with a refusal of its own is answered by that refusal alone: it
                # names the object itself, so the object is never silently absent, and a
                # finding saying that the cause is not reported, filed beside the one that
                # is, sends the reader looking for a silence that is not there.
                #
                # Without one, every absent target is weighed, not the first one met: a map
                # over two absent axes is explained only if both of them were, or the key
                # order of a definition would decide whether the map's own absence is ever
                # said. Half explained is not explained.
                explained = own[name] if name in own else all(absent[target] for _, target in gone)
                if explained != absent[name]:
                    absent[name] = explained
                    settled = False
        return absent

    def _refuse_reference(
        self, definition: DataObject, key: str, target: str, reference: DeclarationRef
    ) -> bool | None:
        """Refuse a reference that names no object, or one of the wrong kind.

        ``None`` when there is nothing to say: the target is there and is what the key
        requires, or some component does declare it and it was dropped - the fixpoint takes
        the referrer with it, and ``unknown-reference`` would claim that nobody declares the
        target, which is false. Otherwise the finding is written where the name is, and what
        comes back is whether the refusal is explained: reported by the bag, or silenced by
        this run rather than by anybody's opinion of the check
        (:meth:`_silenced_by_construction`). A silenced refusal is the one the absence report
        has to say out loud, so the reference and the check are kept for it - the first
        silenced one, because a name is absent once however many of its references are wrong,
        while each of those references is a mistake of its own and is reported.

        The measurement an axis names as its ``input`` is held to one value besides, the
        quantity the axis is indexed by: a structured object, an array and a string are each
        the wrong kind for it. A structure has no a2l record of its own, the input quantity of
        the a2l names an array whole and never one of its elements, and a string holds text.
        Refused before the units of the two are compared, so a refused input is one finding.
        """
        found = self._effective.get(target)
        if found is None:
            if target in self._census:
                return None
            check = "unknown-reference"
            message = (
                f"{definition.kind.value} '{definition.name}' refers to '{target}' as its "
                f"{key}, but no component declares '{target}'"
            )
        elif found.kind is not _EXPECTED_KIND[key]:
            check = "reference-kind"
            message = (
                f"the {key} of {definition.kind.value} '{definition.name}' must be of kind "
                f"'{_EXPECTED_KIND[key].value}', but '{target}' is of kind '{found.kind.value}'"
            )
        elif self._is_structured(target):
            # The kind is right and the object is still the wrong one: an instance of a
            # structure is of kind `measurement`, and only its declared type says that it is
            # not one quantity. It has no record of its own in the a2l - one per
            # value-holding member instead - so an axis indexed by it would carry a name
            # nothing in the file declares, which is the dangling reference the closure over
            # references exists to prevent. Refused as any other wrong kind is, and dropped
            # with it.
            check = "reference-kind"
            message = (
                f"the {key} of {definition.kind.value} '{definition.name}' must be a plain "
                f"{_EXPECTED_KIND[key].value}, but '{target}' is a structured object, which "
                f"reaches the a2l as one record per member and none of its own"
            )
        elif isinstance(found.conversion, StringConversion):
            # Only an input meets this: a string is a measurement or a value block, never the
            # axis the other keys name. An axis is an array, so the next test asks the key.
            check = "reference-kind"
            message = (
                f"the {key} of {definition.kind.value} '{definition.name}' must be a scalar "
                f"{_EXPECTED_KIND[key].value}, but '{target}' is a string, text rather than a "
                f"number an axis is indexed by"
            )
        elif key == "input" and (shape := found.declared_shape):
            check = "reference-kind"
            message = (
                f"the {key} of {definition.kind.value} '{definition.name}' must be a scalar "
                f"{_EXPECTED_KIND[key].value}, but '{target}' is an array, {format_shape(shape)}, "
                f"and the input quantity of the a2l names a measurement whole, never one of its "
                f"elements"
            )
        else:
            return None
        location = reference.location(f"definition.{key}")
        explained = self._bag.add(check, message, location) is not None or (
            self._silenced_by_construction(check)
        )
        if not explained:
            self._via.setdefault(definition.name, (key, target))
            self._dangling.setdefault(definition.name, check)
        return explained

    def _check_local_reference(
        self,
        definition: DataObject,
        key: str,
        target: str,
        reference: DeclarationRef,
    ) -> None:
        """A reference into another component's local object is a use, and is refused as one.

        ``SPEC.md`` section 2.1 promises that a local object is used by nobody else; comparing
        declarations alone kept that promise only for declarations. A curve of one component
        bound to an axis another declared local compiles, links and reaches the a2l bound to
        that private axis, which is exactly the coupling the scope forbids. Reported where the
        reference is written, with a note at the local declaration, and nothing is dropped:
        as between two declarations, the finding is the ownership violation, not a missing
        object. The local declarations are read from the census, in load order, the way the
        declaration-form finding reads them, and every one of them is asked: the reference is
        reported where any of them is another component's, with a note at the first such, so
        that which file the project lists first cannot decide whether the reference is reported.
        Asked of the first alone, two components declaring one name ``local`` - a
        ``local-conflict`` already - let the order decide: the referrer's own declaration listed
        first, its reference into the other's went unsaid.
        """
        others = (
            ref
            for ref in self._census.get(target, [])
            if ref.scope is Scope.LOCAL and ref.component_name != reference.component_name
        )
        owner = next(others, None)
        if owner is None:
            return
        self._bag.add(
            "local-conflict",
            f"'{target}' is local to component '{owner.component_name}' but is also used "
            f"as the {key} of '{definition.name}' by component '{reference.component_name}'",
            reference.location(f"definition.{key}"),
            notes=[("declared local here", owner.location())],
        )

    def _report_absences(
        self, absent: dict[str, bool], owners: dict[str, DeclarationRef | None]
    ) -> None:
        """One ``incomplete-project`` per declaration the dictionary omits for a silenced cause.

        The root of each absence already said so where it was dropped, if anything said so at
        all. What nothing said yet is the rest: a curve over an axis that went, the consumers
        of an object whose producer went. Each surviving declaration of such a name is named,
        at the reference that pulled the object down where there is one, at the declaration
        otherwise, so that no declaration leaves the dictionary in silence. A name that went
        with its producer carries a note at that producing declaration: the finding sits in a
        file whose author wrote nothing wrong, and the file to look at is the other one.

        Only the declarations that survived: a dropped one is not in ``_refs``, and its own
        finding was written where it was dropped, so reading the census here would report it
        a second time.
        """
        for name in sorted(absent):
            if absent[name]:
                continue
            refs = self._refs.get(name, [])
            owner = owners[name]
            # By identity, not by equality: two declarations of one name can carry the same
            # fields, and the reference that pulled the object down belongs to the owning
            # declaration alone.
            first = next((ref for ref in refs if ref is owner), refs[0] if refs else None)
            via = self._via.get(name)
            dangling = self._dangling.get(name)
            # Where the object went, when it went with its producer: this declaration is
            # sound, and the file to look at is the one that owns the object.
            notes = (
                [("the declaration that produces it did not resolve", owner.location())]
                if owner is not None and owner.key in self._dropped
                else []
            )
            for ref in refs:
                if ref is first and via is not None:
                    key, target = via
                    # Two absences with two different things to do about them: a target that
                    # was declared and dropped leaves a declaration to look at, while one
                    # this reference cannot resolve at all leaves only the silenced check.
                    cause = (
                        f"does not resolve, and the {dangling} that says why is not reported"
                        if dangling is not None
                        else "did not resolve, and the finding that says why is not reported"
                    )
                    self._bag.add(
                        "incomplete-project",
                        f"'{name}' is not in the data dictionary: its {key} '{target}' {cause}",
                        ref.location(f"definition.{key}"),
                    )
                else:
                    self._bag.add(
                        "incomplete-project",
                        f"'{name}' is declared by component '{ref.component_name}' but is not "
                        f"in the data dictionary: it did not resolve, and the finding that "
                        f"says why is not reported",
                        ref.location("definition"),
                        notes=notes,
                    )

    def _resolve_shape(self, definition: DataObject) -> tuple[Shape, WrittenShape]:
        """The storage shape of an object, as numbers and as the project spells it.

        For a curve or map both follow from its axes, the spelling included: the axis is
        where that dimension is written down, so an axis sized by a constant carries the
        constant's name into every curve and map interpolated over it. Every named
        dimension resolves here, because a declaration or type whose shape does not was
        dropped before ownership was settled, and so is every axis: one that nobody
        declares, or that is not an axis, was refused in :meth:`_absent` and took the object
        being shaped here with it.
        """
        if isinstance(definition, Curve):
            axis = self._effective[definition.axis]
            assert isinstance(axis, Axis)
            return ((self._dimension_value(axis.size),), (axis.size,))

        if isinstance(definition, Map):
            x_axis = self._effective[definition.x_axis]
            y_axis = self._effective[definition.y_axis]
            assert isinstance(x_axis, Axis)
            assert isinstance(y_axis, Axis)
            # A map is stored row wise: the x index runs fastest, so it is the last one.
            return (
                (self._dimension_value(y_axis.size), self._dimension_value(x_axis.size)),
                (y_axis.size, x_axis.size),
            )

        shape = definition.declared_shape
        # Only a curve or a map defers to its axes, and both returned above.
        assert shape is not None
        return (self._numeric_shape(shape), shape)

    def _consumers(self, name: str) -> list[DeclarationRef]:
        """Who reads the object, over the census: a reader that was dropped still reads it."""
        return [ref for ref in self._census.get(name, []) if ref.scope is Scope.INPUT]

    def _check_unused(
        self, name: str, producer: DeclarationRef | None, consumers: list[DeclarationRef]
    ) -> None:
        """An output no component declares as an input, which a reference to it is not: legal, and
        said out loud rather than left to linger."""
        if producer is not None and producer.scope is Scope.OUTPUT and not consumers:
            self._bag.add(
                "unused-output",
                f"'{name}' is written by component '{producer.component_name}' but declared as "
                "input by nobody",
                producer.location(),
            )

    def _build_instance(
        self,
        name: str,
        refs: list[DeclarationRef],
        producer: DeclarationRef | None,
        definition: DataObject,
    ) -> tuple[ResolvedInstance, list[ResolvedLeaf]]:
        """One structured variable, plus the members it reaches the a2l as.

        The cross component checks are the ones every other object gets, and they run before
        this: who produces it, who reads it, whether the declarations agree. What is left here
        is the shape of the answer, which is two answers - the c declares one variable, and the
        a2l describes one object per member.

        A structure that counts no leaf, every member below it opaque, is not spread out, as a
        member nesting one is not (:meth:`_flatten`): it has no member the a2l describes, and
        walking its elements, as many as the element cap lets an array hold, was the whole cost.
        """
        reference = producer or refs[0]
        for ref in refs:
            if ref is not reference:
                self._compare(reference, ref, presented=False)

        # The surviving declarations, where the census answers the finding below: the
        # dictionary lists the readers it carries, and a dropped one is not among them.
        consumers = [ref for ref in refs if ref.scope is Scope.INPUT]
        self._check_unused(name, producer, self._consumers(name))

        named = definition.declared_type
        assert named is not None
        structure = self._types[named].declared
        assert isinstance(structure, StructType)

        spelled = definition.declared_shape or ()
        instance = ResolvedInstance(
            name=name,
            id=definition.id,
            extensions=resolve_blocks(self._plugins, definition.extensions, on_project=False),
            type=named,
            kind=definition.kind,
            description=definition.description,
            shape=self._numeric_shape(spelled),
            dimensions=spelled,
            volatile=definition.volatile,
            section=definition.section,
            raster=_resolved_raster(producer, definition),
            condition=reference.condition,
            owner=producer.component_name if producer else None,
            consumers=tuple(sorted(ref.component_name for ref in consumers)),
            local=_is_local(producer),
            a2l=definition.a2l.model_copy(
                update={"export": resolve_export(ref.definition.a2l.export for ref in refs)}
            ),
        )
        leaves: list[ResolvedLeaf] = []
        told = _MembersTold()
        if self._type_leaves[named]:
            for suffix in _element_paths(instance.shape):
                self._flatten(instance, self._types[named], f"{name}{suffix}", leaves, told)
        self._check_a2l_instance(instance, leaves, told, reference)
        return instance, leaves

    def _flatten(
        self,
        instance: ResolvedInstance,
        entry: LoadedType,
        path: str,
        out: list[ResolvedLeaf],
        told: _MembersTold,
        chain: tuple[tuple[LoadedType, int, Member], ...] = (),
        scope: _A2lScope | None = None,
    ) -> None:
        """Walk one structure, adding a leaf for every member that holds a value.

        A member that is itself a structure contributes its own members instead, at a longer
        path; an *array* of structures contributes them once per element, because there is no
        one address that describes ``cell[0].raw`` and ``cell[1].raw`` at the same time. An
        array of values is left whole: the a2l describes that with a ``MATRIX_DIM``.

        ``told`` gathers the paths of the records two findings are made of, for
        :meth:`_check_a2l_instance` to say each member declaration once.

        ``chain`` is the members the walk came down through, each with the structure that
        declares it: what the a2l's name of a leaf is made of, and so where a finding about a
        part of that name is written. ``scope`` is what those members' ``a2l`` blocks ask for
        everything below them.

        A member nesting a structure that counts no leaf, every member below it opaque, is
        passed over: it adds nothing at any of its elements, and walking them was the whole cost,
        since neither leaf cap weighs a structure of none - two such members a level doubled the
        walk at every level, and arrays of them at three levels were billions of paths.
        """
        structure = entry.structure
        assert structure is not None
        scope = scope or _A2lScope()
        for position, member in enumerate(structure.members):
            if self._member_external(member) is not None:
                # Opaque storage: the member reaches the generated structure verbatim and
                # nothing else. DDD knows neither its layout nor its meaning, so there is no
                # leaf to resolve and nothing for the a2l to describe.
                continue
            here = f"{path}.{member.name}"
            nested = self._member_nested_structure(member)
            if nested is None:
                datatype, unit, conversion, limits = self._member_meaning(entry, position)
                carried = instance.a2l.exported and scope.exported and member.a2l.exported
                if carried:
                    if cannot_sign_extend(instance.kind, datatype, member.bits):
                        told.unsigned.setdefault((entry.name, position), []).append(here)
                    else:
                        self._check_a2l_member(entry, position, member, chain, scope)
                        if instance.is_calibration and isinstance(conversion, TableConversion):
                            told.tables.setdefault((entry.name, position), []).append(here)
                out.append(
                    ResolvedLeaf(
                        path=here,
                        instance=instance.name,
                        instance_id=instance.id,
                        kind=instance.kind,
                        datatype=datatype,
                        description=member.description,
                        unit=unit,
                        conversion=conversion,
                        limits=limits,
                        shape=self._numeric_shape(member.dimensions),
                        dimensions=member.dimensions,
                        bits=member.bits,
                        volatile=instance.volatile,
                        section=instance.section,
                        raster=instance.raster,
                        condition=instance.condition,
                        owner=instance.owner,
                        consumers=instance.consumers,
                        local=instance.local,
                        # Every answer, resolved into the one the leaf is published under.
                        # The whole object's export reaches its members the way its storage
                        # class does: an instance kept out of the a2l takes every member
                        # with it, and so does a member that names a structure; a leaf
                        # carrying only its own member's opinion left the halves for the a2l
                        # backend to put back together - so everything else, ``ddd compare``
                        # included, read one half and believed it.
                        a2l=self._leaf_a2l(instance, member, conversion, scope),
                    )
                )
                continue
            assert member.typename is not None  # it names the structure found above
            if not self._type_leaves[member.typename]:
                continue
            below = self._scope_below(member, path, len(chain), scope)
            for suffix in _element_paths(self._numeric_shape(member.dimensions)):
                self._flatten(
                    instance,
                    self._types[member.typename],
                    f"{here}{suffix}",
                    out,
                    told,
                    (*chain, (entry, position, member)),
                    below
                    if below.shown is None
                    else replace(below, shown=f"{below.shown}{suffix}"),
                )

    @staticmethod
    def _scope_below(member: Member, path: str, depth: int, scope: _A2lScope) -> _A2lScope:
        """What a member naming a structure asks of the a2l for everything below it.

        ``path`` is the path the walk is at, above the member.
        """
        block = member.a2l
        scope = replace(
            scope,
            exported=scope.exported and block.exported,
            format=block.format if block.format is not None else scope.format,
        )
        stated = block.display_identifier
        if stated is None and scope.shown is None:
            return scope
        return replace(
            scope,
            shown=f"{scope.shown or path}.{stated or member.name}",
            display_source=depth if stated is not None else scope.display_source,
        )

    @staticmethod
    def _leaf_a2l(
        instance: ResolvedInstance,
        member: Member,
        conversion: Conversion,
        scope: _A2lScope,
    ) -> LeafA2lOptions:
        """The a2l block a leaf is published under: its member's, over what is above it.

        A display identifier stated by a member above the leaf stands for that member's own
        segment of the path, so ``V[1].j.b`` with ``j`` displayed ``J`` is ``V[1].J.b``, and
        the records of one instance stay as distinct as their paths. A leaf's own display
        identifier is written as stated. A format is not carried to a string, which has no
        decimals to display.

        Built through the leaf's own model, and validated as it is built: a copy of the
        member's block validated nothing, and the dump wrote a path its reader refused.
        """
        block = member.a2l
        display = block.display_identifier
        if display is None and scope.shown is not None:
            display = f"{scope.shown}.{member.name}"
        shown = block.format
        if shown is None and not isinstance(conversion, StringConversion):
            shown = scope.format
        return LeafA2lOptions(
            export=instance.a2l.exported and scope.exported and block.exported,
            format=shown,
            display_identifier=display,
        )

    def _a2l_first(self, *key: object) -> bool:
        """Whether this is the first time a finding of the a2l's names and limits is asked for.

        A type's member is reached once per instance, and once per element of an array of
        structures; the cause is the type file's, so it is said once.
        """
        if key in self._a2l_said:
            return False
        self._a2l_said.add(key)
        return True

    def _a2l_keyword(self, name: str, location: Location) -> None:
        """``a2l-keyword``: a name the a2l writes as an identifier, or as part of one."""
        if is_a2l_keyword(name) and self._a2l_first("keyword", name, location):
            self._bag.add(
                "a2l-keyword",
                f"'{name}' is a keyword of ASAP2 1.6.1, which an identifier of the a2l may not be",
                location,
            )

    def _a2l_text(self, what: str, text: str, location: Location, written: str = "") -> None:
        """``a2l-unrepresentable``: a string the a2l carries past ``MAX_STRING``."""
        if len(text) > _A2L_MAX_STRING and self._a2l_first("string", what, location):
            self._bag.add(
                "a2l-unrepresentable",
                f"the {what} is a string of {len(text)} characters, but the a2l of ASAP2 1.6.1 "
                f"carries {_A2L_MAX_STRING} (MAX_STRING); it is written whole{written}",
                location,
            )

    def _a2l_count(self, name: str, shape: Shape, location: Location, field: str) -> None:
        """``a2l-unrepresentable``: a size past what a ``uint`` of two bytes holds.

        ``field`` is the one the record writes the size in: ``MaxAxisPoints`` for an axis,
        ``NUMBER`` for a string characteristic, ``MATRIX_DIM`` for anything else, a string
        measurement among it, which stays the byte array it is (:func:`_size_field`). A curve
        or a map is not weighed here: its points are its axes', and the axis states the size.
        The largest dimension is the one named, once for the object, and the number is given
        whole. A member's size is its type's, so it is named once at the type file, however
        many instances and elements reach it.
        """
        largest = max(shape, default=0)
        if largest <= _A2L_MAX_COUNT or not self._a2l_first("count", name, location):
            return
        self._bag.add(
            "a2l-unrepresentable",
            f"{name} has a dimension of {largest} elements, but the {field} of ASAP2 1.6.1 "
            f"is a uint of two bytes and carries at most {_A2L_MAX_COUNT}; the size is "
            f"written whole",
            location,
        )

    def _a2l_dimensions(self, name: str, shape: Shape, location: Location) -> None:
        """``a2l-unrepresentable``: more dimensions than the ``MATRIX_DIM`` of ASAP2 1.6.1 carries.

        Asked of a member, whose dimensions are its type's: it is named once at the type file,
        however many instances and elements reach it. A declaration's own dimensions are asked
        where its variable is built.
        """
        if len(shape) <= _A2L_MAX_DIMENSIONS or not self._a2l_first("dimensions", name, location):
            return
        self._bag.add(
            "a2l-unrepresentable",
            f"{name} has {len(shape)} dimensions, but the MATRIX_DIM of ASAP2 1.6.1 "
            f"carries {_A2L_MAX_DIMENSIONS}; the extra dimensions are written out and only a "
            f"1.7 reader understands them",
            location,
        )

    def _a2l_unit(
        self, what: str, unit: str, conversion: Conversion | None, location: Location
    ) -> None:
        """A unit, which the a2l writes twice: as the method's unit and, under an identity
        conversion, after the words its description opens with - a string of its own."""
        derived = len(IDENTITY_METHOD_PREFIX) + len(unit)
        if (
            isinstance(conversion, IdentityConversion)
            and len(unit) <= _A2L_MAX_STRING < derived
            and self._a2l_first("string", what, location)
        ):
            self._bag.add(
                "a2l-unrepresentable",
                f"the {what} is a string of {len(unit)} characters, and the description of the "
                f"conversion the a2l builds from it, which opens with "
                f"'{IDENTITY_METHOD_PREFIX}', is {derived}, but the a2l of ASAP2 1.6.1 carries "
                f"{_A2L_MAX_STRING} (MAX_STRING); both are written whole",
                location,
            )
            return
        self._a2l_text(what, unit, location)

    def _a2l_partial(self, what: str, name: str, shape: Shape, location: Location) -> None:
        """``a2l-unrepresentable``: a part of a record's name past ``MAX_PARTIAL_IDENT``.

        An array of structures puts its index in the part, ``name[11]``, and the one that
        counts is the last: the longest.
        """
        counted = name + "".join(f"[{size - 1}]" for size in shape)
        if len(counted) > _A2L_MAX_PARTIAL_IDENT and self._a2l_first("partial", what, location):
            self._bag.add(
                "a2l-unrepresentable",
                f"the {what} with its index is {len(counted)} characters, but a partial "
                f"identifier of the a2l of ASAP2 1.6.1 carries {_A2L_MAX_PARTIAL_IDENT} "
                f"(MAX_PARTIAL_IDENT), an index counted within it",
                location,
            )

    def _check_a2l_object(
        self, name: str, definition: DataObject, reference: DeclarationRef
    ) -> None:
        """What the a2l writes of an object it carries, asked of the declaration that states it."""
        self._a2l_keyword(name, reference.location("definition.name"))
        if definition.a2l.display_identifier is not None:
            self._a2l_keyword(
                definition.a2l.display_identifier,
                reference.location("definition.a2l.display_identifier"),
            )
        self._a2l_text(
            f"description of '{name}'",
            definition.description,
            reference.location("definition.description"),
        )
        named = reference.declaration.definition.typename
        if named is not None:
            # The unit came from a scalar type: the type's to fix.
            self._a2l_unit(
                f"unit of type '{named}'",
                definition.unit,
                definition.conversion,
                self._types[named].location("unit"),
            )
            return
        self._a2l_unit(
            f"unit of '{name}'",
            definition.unit,
            definition.conversion,
            reference.location("definition.unit"),
        )

    def _check_reads_backwards(
        self, name: str, definition: DataObject, reference: DeclarationRef
    ) -> None:
        """``table-not-invertible``: a calibration object the a2l carries, under a table that gives
        one physical value for several raw ones.

        A calibration tool shows the physical value and turns the one entered back into a raw one,
        which it writes: under a table that rises and then falls, or that repeats a value, there are
        several to choose from, and the format does not say which it writes. ASAM MCD-2 MC asks
        the same of a ``RAT_FUNC`` (section 4.7.42) and nothing of a ``COMPU_TAB``, so an error a
        project may turn down. A measurement is only read.

        Filed at the declaration, where it states its conversion or names the type that fixes it:
        the same type serves a measurement well, so the type is not what is wrong.
        """
        conversion = definition.conversion
        if not definition.is_calibration or not isinstance(conversion, TableConversion):
            return
        problem = _not_invertible([name], conversion)
        if problem is None:
            return
        fixed = reference.resolved is not None
        self._bag.add(
            "table-not-invertible",
            problem,
            reference.location("definition.typename" if fixed else "definition.conversion"),
            notes=[self._the_table_of(reference)] if fixed else [],
        )

    def _check_a2l_member(
        self,
        entry: LoadedType,
        position: int,
        member: Member,
        chain: tuple[tuple[LoadedType, int, Member], ...],
        scope: _A2lScope,
    ) -> None:
        """What the a2l writes of a member it carries, at the type file that declares it.

        The parts of the name above it, the members it is reached through, are held as well:
        the record's name is built from them, and each is a part of an identifier. So is each
        display identifier stated by one of them, which stands in the leaf's own when the leaf
        states none: held at the member that states it.
        """
        for above, above_position, nested in chain:
            where = above.location(f"members[{above_position}].name")
            self._a2l_keyword(nested.name, where)
            self._a2l_partial(
                f"name of member '{nested.name}' of structure '{above.name}'",
                nested.name,
                self._numeric_shape(nested.dimensions),
                where,
            )
        self._a2l_keyword(member.name, entry.location(f"members[{position}].name"))
        display = member.a2l.display_identifier
        if display is not None:
            self._a2l_keyword(
                display, entry.location(f"members[{position}].a2l.display_identifier")
            )
        if display is None and scope.shown is not None:
            self._check_a2l_display_above(chain, scope, f"{scope.shown}.{member.name}")
        about = f"member '{member.name}' of structure '{entry.name}'"
        self._a2l_text(
            f"description of {about}",
            member.description,
            entry.location(f"members[{position}].description"),
        )
        self._a2l_dimensions(
            about,
            self._numeric_shape(member.dimensions),
            entry.location(f"members[{position}].dimensions"),
        )
        declared = self._declared_of(member)
        conversion = declared.conversion if isinstance(declared, ScalarType) else member.conversion
        # Named once at the type, while the record is the instance's kind's: a string member
        # is a measurement's MATRIX_DIM in one variable and a characteristic's NUMBER in the
        # next, so its finding names both.
        self._a2l_count(
            about,
            self._numeric_shape(member.dimensions),
            entry.location(f"members[{position}].dimensions"),
            _MEMBER_STRING_SIZE_FIELDS
            if isinstance(conversion, StringConversion)
            else "MATRIX_DIM",
        )
        if isinstance(declared, ScalarType):
            self._a2l_unit(
                f"unit of type '{declared.name}'",
                declared.unit,
                declared.conversion,
                self._types[declared.name].location("unit"),
            )
        else:
            assert member.conversion is not None  # a member naming no type states its own
            self._a2l_unit(
                f"unit of {about}",
                member.unit,
                member.conversion,
                entry.location(f"members[{position}].unit"),
            )

    def _check_a2l_display_above(
        self,
        chain: tuple[tuple[LoadedType, int, Member], ...],
        scope: _A2lScope,
        shown: str,
    ) -> None:
        """The display identifiers members naming a structure state, as they reach one leaf.

        Each is held at the member that states it: a keyword, and the part it is on its own.
        The whole identifier the leaf is shown under, which carries the path, is held to
        ``MAX_IDENT`` at the innermost of them.
        """
        for above, position, stated in chain:
            display = stated.a2l.display_identifier
            if display is None:
                continue
            where = above.location(f"members[{position}].a2l.display_identifier")
            self._a2l_keyword(display, where)
            self._a2l_partial(
                f"display identifier of member '{stated.name}' of structure '{above.name}'",
                display,
                self._numeric_shape(stated.dimensions),
                where,
            )
        above, position, stated = chain[scope.display_source]
        where = above.location(f"members[{position}].a2l.display_identifier")
        if len(shown) > _A2L_MAX_IDENT and self._a2l_first("display-ident", where):
            self._bag.add(
                "a2l-unrepresentable",
                f"the display identifier of member '{stated.name}' of structure "
                f"'{above.name}' puts the path of a record at {len(shown)} characters, but "
                f"an identifier of the a2l of ASAP2 1.6.1 carries {_A2L_MAX_IDENT} "
                f"(MAX_IDENT)",
                where,
            )

    def _check_a2l_instance(
        self,
        instance: ResolvedInstance,
        leaves: list[ResolvedLeaf],
        told: _MembersTold,
        reference: DeclarationRef,
    ) -> None:
        """What the a2l writes of a structured variable, which it carries as its members.

        The variable's own name is the first part of every record's, and the longest record
        name is the one that can pass what the format holds. A signed bitfield of a parameter
        has no record, the design's section 5, and is told once per member declaration
        (``told``, :meth:`_flatten`), naming the records it would have been. So is a member of a
        parameter whose table a tool cannot read backwards, as an object of its own would be
        (:meth:`_check_reads_backwards`), with a note leading to the table: the type is sound, and
        may be a measurement's elsewhere.

        The leaves held are the ones the file carries: those it exports, and not those a
        ``CHARACTERISTIC`` cannot sign-extend. The ``MAX_IDENT`` length is the longest of their
        paths, a bitfield's among them, since a record's name is an identifier whatever it
        holds. The ``MAX_STRING`` one is the longest of their value members' alone: a value
        member's ``SYMBOL_LINK`` is the path until an image names the variable, and a bitfield
        reaches the file only with an image.
        """
        for (structure, position), paths in told.tables.items():
            self._check_member_reads_backwards(structure, position, paths, reference)
        for paths in told.unsigned.values():
            plural = len(paths) > 1
            self._bag.add(
                "a2l-unrepresentable",
                f"{listed(paths)} {'are signed bitfields' if plural else 'is a signed bitfield'} "
                f"of a parameter, and a CHARACTERISTIC cannot sign-extend "
                f"{'them' if plural else 'it'}, so the a2l leaves {'them' if plural else 'it'} out",
                reference.location("definition"),
            )
        carried = [
            leaf
            for leaf in leaves
            if leaf.a2l.exported and not cannot_sign_extend(leaf.kind, leaf.datatype, leaf.bits)
        ]
        if not carried:
            return
        where = reference.location("definition.name")
        self._a2l_keyword(instance.name, where)
        self._a2l_partial(f"name '{instance.name}'", instance.name, instance.shape, where)
        longest = max(len(leaf.path) for leaf in carried)
        linked = max((len(leaf.path) for leaf in carried if leaf.bits is None), default=0)
        if longest > _A2L_MAX_IDENT:
            self._bag.add(
                "a2l-unrepresentable",
                f"'{instance.name}' reaches the a2l under a path of {longest} characters, but "
                f"an identifier of the a2l of ASAP2 1.6.1 carries {_A2L_MAX_IDENT} (MAX_IDENT)",
                reference.location("definition"),
            )
        elif linked > _A2L_MAX_STRING:
            self._bag.add(
                "a2l-unrepresentable",
                f"'{instance.name}' reaches the a2l under a path of {linked} characters, but "
                f"a string of the a2l of ASAP2 1.6.1 carries {_A2L_MAX_STRING} (MAX_STRING), "
                f"which is what the SYMBOL_LINK of a record holds until the image names the "
                f"variable",
                reference.location("definition"),
            )

    def _check_member_reads_backwards(
        self, structure: str, position: int, paths: list[str], reference: DeclarationRef
    ) -> None:
        """``table-not-invertible``, of the records one member declaration makes of a parameter."""
        entry = self._types[structure]
        _, _, conversion, _ = self._member_meaning(entry, position)
        assert isinstance(conversion, TableConversion)
        problem = _not_invertible(paths, conversion)
        if problem is None:
            return
        assert entry.structure is not None  # it has the member
        member = entry.structure.members[position]
        self._bag.add(
            "table-not-invertible",
            problem,
            reference.location("definition"),
            notes=[
                ("the table is stated here", entry.location(f"members[{position}].conversion"))
                if member.typename is None
                else self._table_of_type(member.typename)
            ],
        )

    def _check_a2l_groups(self, carried: set[str]) -> None:
        """A component the a2l writes a group for: its name, and its description."""
        for loaded in self._workspace.components:
            declared = {declaration.definition.name for declaration in loaded.component.interface}
            if not declared & carried:
                continue
            component = loaded.component
            self._a2l_keyword(component.name, loaded.location("component.name"))
            self._a2l_text(
                f"description of component '{component.name}'",
                component.description,
                loaded.location("component.description"),
            )

    def _member_nested_structure(self, member: Member) -> StructType | None:
        """The structure a member is, or nothing when it holds a value of its own."""
        entry = self._declared_of(member)
        return entry if isinstance(entry, StructType) else None

    def _member_meaning(
        self, entry: LoadedType, position: int
    ) -> tuple[Datatype, str, Conversion, Limits]:
        """What a value member holds and how to read it, from the member or from its type.

        Worked out once for a member, whatever the records it makes: the limits of a member
        stating none are looked for among every point of its table.
        """
        meaning = self._meanings.get((entry.name, position))
        if meaning is None:
            assert entry.structure is not None
            meaning = self._meaning_of(entry.structure.members[position])
            self._meanings[entry.name, position] = meaning
        return meaning

    def _meaning_of(self, member: Member) -> tuple[Datatype, str, Conversion, Limits]:
        if member.typename is None:
            member = self._carrying(member)
            assert member.datatype is not None
            assert member.conversion is not None
            return (member.datatype, member.unit, member.conversion, member.physical_limits())
        entry = self._types[member.typename].declared
        assert isinstance(entry, ScalarType)
        entry = self._carrying(entry)
        limits = entry.limits
        if limits is None:
            low, high = conversion_range(entry.conversion, entry.datatype)
            limits = Limits(min=low, max=high)
        return (entry.datatype, entry.unit, entry.conversion, limits)

    def _build_variable(
        self,
        name: str,
        refs: list[DeclarationRef],
        producer: DeclarationRef | None,
        definition: DataObject,
        shapes: tuple[Shape, WrittenShape],
        *,
        reaches_a2l: bool,
    ) -> Variable:
        shape, dimensions = shapes
        reference = producer or refs[0]
        limits_reference = self._limits_reference(refs, producer)
        definition = self._carrying(definition)

        for ref in refs:
            self._check_init_shape(ref, shape)
            self._check_axis_points(ref)
            if ref is not reference:
                self._compare(reference, ref, presented=True)
                self._check_ignored_presentation(producer, ref)
            if limits_reference is not None and ref is not limits_reference:
                self._compare_limits(limits_reference, ref)
            self._check_init_is_covered(ref)
            self._check_init_within_limits(ref, limits_reference)

        self._check_unused(name, producer, self._consumers(name))

        # Asked of the a2l's own closure rather than of this object's export, as the size below
        # is: an object kept out of the file is still in it when an exported curve or axis
        # refers to it. What one refers to is an axis or an axis's input, a scalar, so an object
        # of more dimensions than a MATRIX_DIM carries reaches the file by its own export.
        if len(shape) > _A2L_MAX_DIMENSIONS and reaches_a2l:
            self._bag.add(
                "a2l-unrepresentable",
                f"'{name}' has {len(shape)} dimensions, but the MATRIX_DIM of ASAP2 1.6.1 "
                f"carries {_A2L_MAX_DIMENSIONS}; the extra dimensions are written out and only "
                f"a 1.7 reader understands them",
                reference.location("definition"),
            )

        if reaches_a2l:
            self._check_a2l_object(name, definition, reference)
            self._check_reads_backwards(name, definition, reference)
            if definition.kind not in (ObjectKind.CURVE, ObjectKind.MAP):
                self._a2l_count(
                    f"'{name}'",
                    shape,
                    reference.location("definition"),
                    _size_field(definition.kind, definition.conversion),
                )

        return Variable(
            name=name,
            definition=definition,
            shape=shape,
            dimensions=dimensions,
            limits=(
                limits_reference.definition.physical_limits()
                if limits_reference is not None
                else definition.physical_limits()
            ),
            producer=producer,
            declarations=tuple(refs),
            condition=reference.condition,
            extensions=resolve_blocks(self._plugins, definition.extensions, on_project=False),
            point_counts=_resolved_point_counts(producer, definition, self._workspace.point_counts),
        )

    def _limits_reference(
        self, refs: list[DeclarationRef], producer: DeclarationRef | None
    ) -> DeclarationRef | None:
        """The declaration whose stated limits the object resolves to; none states any.

        Omitting limits defers to whoever states them, so the resolved answer is the
        producer's when it states limits, else the first stated set in load order - and every
        other declaration that states limits is compared against that reference by
        :meth:`_compare_limits`. Only when nobody states any are the limits derived from the
        datatype and the conversion.
        """
        if producer is not None and producer.definition.limits is not None:
            return producer
        return next((ref for ref in refs if ref.definition.limits is not None), None)

    def _compare_limits(self, reference: DeclarationRef, other: DeclarationRef) -> None:
        """One declaration's stated limits against the stated set the object resolves to."""
        resolved = reference.definition.limits
        assert resolved is not None  # stating limits is what made it the reference
        stated = other.definition.limits
        if stated is None or stated.as_tuple() == resolved.as_tuple():
            return
        self._bag.add(
            "definition-mismatch",
            f"'{other.name}' is declared differently by component '{other.component_name}' "
            f"than by '{reference.component_name}' "
            f"(limits: {_describe_limits(other.definition)} != "
            f"{_describe_limits(reference.definition)})",
            other.location("definition"),
            notes=[("reference declaration", reference.location("definition"))],
        )

    def _check_init_shape(self, ref: DeclarationRef, resolved: Shape) -> None:
        """The shape of a stated init against the shape of the object.

        Checked here rather than in the contract, because only one of the two shapes is
        written in the file: a measurement or a value block declares its dimensions, while a
        curve or a map takes its shape from axes that are only known once the whole project
        is resolved. One check for both keeps the finding one identifier, ``init-invalid``.

        Only ever asked of an object that resolved, so the shape from the axes is a real
        shape: a curve whose axis nobody declares is not here to be asked.
        """
        init = ref.definition.init
        if not isinstance(init, tuple | str):
            # A scalar init fills every element of whatever the shape is; nothing to check.
            return
        declared = ref.definition.declared_shape
        # The declaration's own shape, resolved to numbers: an init is counted against the
        # value of a dimension, however that dimension happens to be spelled.
        shape = self._numeric_shape(declared) if declared is not None else resolved
        if isinstance(init, str):
            self._check_string_init(ref, init, shape)
            return
        problem = check_shape(init, shape)
        if problem is None:
            return
        described = (
            f" has the shape {format_shape(shape)} given by its axes" if declared is None else ""
        )
        self._bag.add(
            "init-invalid",
            f"'{ref.name}'{described}: {problem}",
            ref.location("definition.init"),
        )

    def _check_axis_points(self, ref: DeclarationRef) -> None:
        """The points an axis's init states rise strictly, each above the one before it.

        The rule is DDD's own, for the interpolation that searches an axis's points in rising
        order, so points that fall, or that stand still, are refused: ``init-invalid``, as a
        value the storage cannot hold is. The a2l DDD writes states no ``MONOTONY`` for an axis,
        and the rule claims nothing about what a calibration tool assumes without one. They are
        weighed raw, as the init writes them and the software reads them; under a negative
        factor rising counts read as falling values, which is the conversion's doing. Listed
        points are compared only where the storage holds every one of them, as an init is
        weighed against its limits only where the storage holds it: a point it does not hold is
        ``init-invalid``'s alone, one mistake and one finding. A scalar fills every point with
        one value, which does not rise once there are two, while an axis stating no init states
        no points to weigh: the startup code zeroes it, as it zeroes every object that states
        none. The fill compares no point with another, and is told beside a scalar the storage
        does not hold: a second mistake, not the first seen again. Which point first fails to rise
        is :func:`~ddd.models.common.first_fall`'s, the rule ``ddd gui``'s values grid keeps the
        points of an axis rising by, and the sentence :func:`points_not_rising`'s, which the grid
        refuses a change in.
        """
        definition = ref.definition
        init = definition.init
        if definition.kind is not ObjectKind.AXIS or init is None or isinstance(init, str):
            return
        if isinstance(init, tuple):
            points = definition.scalar_values()
            faults, _ = _init_by_fault(definition, points)
            if any(offending for offending, _, _ in faults):
                return
            problem = points_not_rising(ref.name, points)
            if problem is None:
                return
        else:
            declared = definition.declared_shape
            # An axis states its size, which its own init is counted against, as its shape is.
            assert declared is not None
            (count,) = self._numeric_shape(declared)
            if count < 2:
                return
            problem = _not_rising(
                ref.name, f"the init {_as_written(init)} fills all {count} of them"
            )
        self._bag.add("init-invalid", problem, ref.location("definition.init"))

    def _check_string_init(self, ref: DeclarationRef, init: str, shape: Shape) -> None:
        """A string init is printable, with room for its terminating zero.

        Two ways to be wrong, one identifier - ``init-invalid``, as every wrong init is - and
        both need the resolved length, which is why they are here rather than in the contract:
        a length spelled as a constant name is resolved first. The content is printable ASCII,
        0x20 to 0x7E, because neither the c literal nor the a2l could carry anything else
        unambiguously; and the text is shorter than the array so that the terminating zero
        fits - a string that exactly fills its array is legal c, refused by C++, and
        indistinguishable in the generated file from one that was meant to be terminated.

        That the object takes a string init at all is :meth:`_check_init`'s: it is a question
        about the conversion, and one this is in no position to ask, because a declaration
        whose shape did not resolve never gets here.
        """
        conversion = ref.definition.conversion
        location = ref.location("definition.init")
        if not isinstance(conversion, StringConversion):
            return  # reported where the conversion is read, whatever the shape came to
        unprintable = sorted({character for character in init if not " " <= character <= "~"})
        if unprintable:
            spelled = ", ".join(f"U+{ord(character):04X}" for character in unprintable)
            self._bag.add(
                "init-invalid",
                f"the init of '{ref.name}' contains {spelled}, which is not printable ASCII; "
                f"a string init is written in the characters 0x20 to 0x7E",
                location,
            )
        # One dimension is what the string rules guarantee by the time an object resolves.
        if len(init) >= shape[0]:
            self._bag.add(
                "init-invalid",
                f"the init of '{ref.name}' is {len(init)} characters long, but the string "
                f"holds {shape[0]} bytes and needs one for the terminator; at most "
                f"{shape[0] - 1} fit",
                location,
            )

    def _compare(
        self, reference: DeclarationRef, other: DeclarationRef, *, presented: bool
    ) -> None:
        """Compare two declarations of the same data object.

        Their presentation, ``storage-mismatch``'s, is compared only where the a2l presents the
        object by a declaration's (``presented``): of a structured object it describes the
        members, and uses the presentation of no declaration of the object, the producer's
        included, so two answers there differ about nothing the a2l writes, as
        :meth:`_check_ignored_presentation` already leaves such an object untold.
        """
        note = [("reference declaration", reference.location("definition"))]

        interface = differing(_INTERFACE_FIELDS, reference.definition, other.definition)
        if interface:
            self._bag.add(
                "definition-mismatch",
                f"'{other.name}' is declared differently by component '{other.component_name}' "
                f"than by '{reference.component_name}' "
                f"({spell_out(interface, reference.definition, other.definition)})",
                other.location("definition"),
                notes=note,
            )

        storage = (
            differing(_STORAGE_FIELDS, reference.definition, other.definition) if presented else []
        )
        if storage:
            named = " and ".join(field.name for field in storage)
            self._bag.add(
                "storage-mismatch",
                f"'{other.name}': component '{other.component_name}' specifies a different "
                f"{named} than '{reference.component_name}' "
                f"({spell_out(storage, reference.definition, other.definition)}); "
                f"the value of '{reference.component_name}' is used",
                other.location("definition"),
                notes=note,
            )

        if not same_condition(reference.condition, other.condition):
            self._bag.add(
                "condition-mismatch",
                f"'{other.name}': component '{other.component_name}' uses condition "
                f"{describe_condition(other.condition)} while "
                f"'{reference.component_name}' uses {describe_condition(reference.condition)}",
                other.location("condition") if other.condition else other.location(),
                notes=[("reference declaration", reference.location())],
            )

    def _check_ignored_presentation(
        self, producer: DeclarationRef | None, ref: DeclarationRef
    ) -> None:
        """A reader's ``format`` or ``display_identifier`` that its producer leaves unstated.

        The a2l takes how it presents an object from the producer alone, a silence included, so
        what a reader states there reaches nothing: where the producer states the key too,
        ``storage-mismatch`` says whose answer is used, and where it states none, nothing said
        so, and a reader met its format missing from the a2l. An info, one per key, at the key
        the reader wrote, since the build is no worse for it; a project that wants the reader's
        answer writes it on the producer.

        Asked of a plain object alone, by :meth:`_build_variable`: of a structured object the a2l
        describes the members, and the presentation a declaration of the object states is used
        by none of them, the producer's included, so this reason would not be the reason.

        Nothing is said of an object no component produces: :meth:`_select_producer` files
        ``missing-producer`` at each of its readers instead.
        """
        if producer is None or ref.scope is not Scope.INPUT:
            return
        stated = ref.definition.a2l
        produced = producer.definition.a2l
        for key, said, answered in (
            ("format", stated.format, produced.format),
            ("display_identifier", stated.display_identifier, produced.display_identifier),
        ):
            if said is None or answered is not None:
                continue
            self._bag.add(
                "presentation-ignored",
                f"'{ref.name}': component '{ref.component_name}' specifies a2l {key} '{said}', "
                f"which the a2l does not use: the producer '{producer.component_name}' "
                f"specifies none",
                ref.location(f"definition.a2l.{key}"),
                notes=[("reference declaration", producer.location("definition"))],
            )

    def _check_similar_names(self, ordered: list[tuple[str, list[DeclarationRef]]]) -> None:
        """Two object names differing only in case, plain and structured objects alike.

        Compared over every resolved object rather than over the plain variables only: a
        measurement ``sensor`` beside a structured object ``Sensor`` is exactly the confusion
        the check exists for, and the reader tripping over it does not care which of the two
        happens to name a structure.
        """
        groups: dict[str, list[str]] = defaultdict(list)
        for name, _ in ordered:
            groups[name.lower()].append(name)
        by_name = dict(ordered)
        for names in groups.values():
            if len(names) < 2:
                continue
            first, *rest = names
            for name in rest:
                self._bag.add(
                    "name-similar",
                    f"'{name}' and '{first}' differ only in upper/lower case",
                    by_name[name][0].location("definition.name"),
                    notes=[("other variable", by_name[first][0].location("definition"))],
                )

    def _check_reference_conditions(self, variables: list[Variable]) -> None:
        """A reference holds only where the object it names is built whenever the referrer is.

        An unconditional curve over an axis written under ``defined(F)``: a build without ``F``
        holds the curve and not the axis, and the a2l of that build cannot name the axis: it
        leaves the curve out with it, as it leaves an axis indexed by an object that went
        without its input quantity. The same for an axis over a conditional input, or two
        different conditions (:func:`~ddd.models.component.same_condition`). A referrer under
        a condition over an unconditional object is fine, and so are two objects under the
        same one. A warning, as ``point-counts-mismatch`` beside it is, for the same standing:
        the project generates and a build with the condition holding is right; it is the one
        without that is not.
        """
        by_name = {variable.name: variable for variable in variables}
        for variable in variables:
            reference = variable.producer or variable.declarations[0]
            for name in variable.definition.references.values():
                target = by_name.get(name)
                if (
                    target is None
                    or not target.condition
                    or same_condition(target.condition, variable.condition)
                ):
                    continue
                self._bag.add(
                    "condition-mismatch",
                    f"'{variable.name}' under {describe_condition(variable.condition)} refers to "
                    f"'{name}' under {describe_condition(target.condition)}; where the build holds "
                    f"'{variable.name}' and not '{name}', the a2l leaves out '{variable.name}', or "
                    f"its reference to '{name}'",
                    reference.location("definition"),
                )

    def _check_input_units(self, variables: list[Variable]) -> None:
        """An axis states the unit of its input measurement: the two are one quantity.

        ASAP2 1.6.1 expects the two conversions of an axis and its input quantity to lead to the
        same result, and the a2l writes both: a measurement in rpm under an axis in Hz is a
        file that contradicts itself, and the operating point lands in the wrong cell. The units
        are compared to the letter, as every comparison of units in DDD is, and only where both
        sides state one - a side stating none defers, as an optional field does. The conversions
        are no finding of their own: a different datatype or scale on one unit is legitimate. They
        are a note of this one, where the units differ and the conversions do too, because the
        reader then has both halves of the disagreement in front of them. A warning, as the
        other findings about a reference are: the project generates, and a project that means
        the two to differ can relax it.
        """
        by_name = {variable.name: variable for variable in variables}
        for variable in variables:
            name = variable.definition.references.get("input")
            measurement = by_name.get(name) if name is not None else None
            if measurement is None:
                continue
            unit, input_unit = variable.definition.unit, measurement.definition.unit
            if not unit or not input_unit or unit == input_unit:
                continue
            reference = variable.producer or variable.declarations[0]
            input_reference = measurement.producer or measurement.declarations[0]
            notes: list[tuple[str, Location | None]] = [
                ("the input is declared here", input_reference.location("definition"))
            ]
            conversion, input_conversion = (
                variable.definition.conversion,
                measurement.definition.conversion,
            )
            assert conversion is not None
            assert input_conversion is not None
            if conversion_identity(conversion) != conversion_identity(input_conversion):
                part = where_the_tables_part(input_conversion, conversion)
                notes.append(
                    (
                        f"the conversions differ too: '{variable.name}' is "
                        f"{conversion.describe()}, '{measurement.name}' is "
                        f"{input_conversion.describe()}{f' ({part})' if part else ''}",
                        None,
                    )
                )
            self._bag.add(
                "input-mismatch",
                f"the axis '{variable.name}' is in '{unit}' but its input '{measurement.name}' "
                f"is in '{input_unit}'; the a2l writes both, and ASAP2 expects the two "
                f"conversions to lead to the same result",
                reference.location("definition.input"),
                notes=notes,
            )

    def _check_point_counts(self, variables: list[Variable]) -> None:
        """A counted table's type holds its counts, and a table agrees with its axes.

        The first is an error because the c initialiser would otherwise overflow in silence:
        a ``boolean`` has no room for a count, and a ``uint8`` axis of 300 points writes 44.
        A float holds any count a shape can have. The second is a warning: ASAP2 describes a
        mix, one record layout per object, but an interpolation routine reads one convention.

        Only a table and an axis that both have a producer in this run are compared. One that
        has none resolves to the default because nothing in the run states another, not because
        anybody chose it: a component read alone, reading an axis or a curve another component
        produces, would otherwise be told that the producer it was not shown disagrees with it.
        """
        by_name = {variable.name: variable for variable in variables}
        for variable in variables:
            reference = variable.producer or variable.declarations[0]
            if variable.point_counts is PointCounts.LEADING:
                datatype = variable.definition.datatype
                assert datatype is not None
                for count in stored_counts(variable.definition.kind, variable.shape):
                    if datatype is Datatype.BOOLEAN or (
                        datatype.is_integer and count > datatype.raw_max
                    ):
                        self._bag.add(
                            "point-counts-unrepresentable",
                            f"'{variable.name}' stores its point count {count} as "
                            f"{datatype.value}, which cannot hold it",
                            reference.location("definition"),
                        )
                        break
            if variable.producer is None:
                continue
            for key, axis_name in variable.definition.references.items():
                if key == "input":
                    continue
                axis = by_name.get(axis_name)
                if (
                    axis is not None
                    and axis.producer is not None
                    and axis.point_counts is not variable.point_counts
                ):
                    self._bag.add(
                        "point-counts-mismatch",
                        f"'{variable.name}' stores its point counts "
                        f"'{variable.point_counts.value}', but its axis '{axis_name}' stores "
                        f"them '{axis.point_counts.value}'",
                        reference.location("definition"),
                    )


PRODUCER_KEYS: Final = (
    ("init", "consumer-storage", "the initial value"),
    ("section", "consumer-storage", "the memory section"),
    ("raster", "consumer-raster", "the measurement raster"),
    ("id", "consumer-identity", "the identity"),
    ("extensions", "consumer-extension", "what a plugin knows about the variable"),
)
"""The keys only a producing declaration may state, with the check a consumer stating one
earns and how the finding names the key. One rule, five keys: what an object starts as,
where it lives, which event updates it, which earlier delivery it continues, and what a
plugin knows about it are all decided by the component that produces it.

Public because the writer of an interface derives from it: ``ddd gui`` writes a reader by
carrying the producer's definition, and what it must leave behind is exactly this set
(:data:`ddd.declaration_plans.CARRIED_BY_A_READER`). Stated once here rather than twice, so
that the rule a declaration is written by and the check it is read back by cannot drift apart
- a sixth key added to this tuple is one the writer drops the moment it exists."""


def close_units(unit: str, vocabulary: Sequence[str]) -> tuple[str, ...]:
    """The spellings of ``vocabulary`` closest to ``unit``, whatever their case: at most three,
    closest first, then by spelling.

    One rule for the two places a unit is suggested: the did-you-mean of ``unknown-unit``, and
    the language server's "Rename 'RPM' to 'rpm' everywhere", which offers exactly the spellings
    the finding names. The spellings are compared lowercased, because a unit written in the
    wrong case is the likeliest near miss of all - and scored as written, ``RPM`` and ``rpm``
    share no character. Case still counts in the vocabulary, so every spelling of a close unit
    is answered: ``mV`` and ``MV`` alike. A unit is a short spelling and matches loosely, at
    0.5; ``unit`` itself is never answered. Each spelling is compared in a call into difflib
    of its own (:func:`_closeness`), never the whole vocabulary in one.
    """
    wanted = unit.lower()
    scores = {
        spelling: _closeness(spelling.lower(), wanted)
        for spelling in vocabulary
        if spelling != unit
    }
    close = sorted(
        (spelling for spelling, score in scores.items() if score >= 0.5),
        key=lambda spelling: (-scores[spelling], spelling),
    )
    return tuple(close[:3])


def _closeness(spelling: str, wanted: str) -> float:
    """How close two spellings are, as difflib scores them: one comparison, holding
    :data:`ddd.difflib_lock.ONE_THREAD_IN_DIFFLIB` for itself alone."""
    with ONE_THREAD_IN_DIFFLIB:
        return difflib.SequenceMatcher(None, spelling, wanted).ratio()


class _Suggestions:
    """The did-you-mean of one vocabulary, said once for each spelling that is asked about it.

    A project-wide mistake - a type nobody declares, a unit left out of the file - is written at
    every use, and the answer for a spelling cannot differ from one use to the next: the
    vocabulary is the project's, and it does not change while a run is going. So the first ask
    of a spelling compares it with the vocabulary, and every later one is the answer it was given
    (a spelling costs one sweep of the vocabulary rather than one per use: 5,000 uses of one
    missing typename among 3,000 types took ten seconds of difflib to say so). The vocabulary is
    sorted once as well, on the first ask, and not at all where nothing is asked.
    """

    def __init__(
        self,
        vocabulary: Callable[[], Sequence[str]],
        ask: Callable[[str, Sequence[str]], str],
    ) -> None:
        self._vocabulary = vocabulary
        self._ask = ask
        self._sorted: Sequence[str] | None = None
        self._said: dict[str, str] = {}

    def __call__(self, named: str) -> str:
        said = self._said.get(named)
        if said is None:
            if self._sorted is None:
                self._sorted = self._vocabulary()
            said = self._said[named] = self._ask(named, self._sorted)
        return said


def _did_you_mean(name: str, candidates: Sequence[str], *, cutoff: float) -> str:
    """The suggestion suffix for ``name``, from the candidates at least ``cutoff`` close to it.

    The cutoff stays with the caller: a unit or section is a short spelling and matches
    loosely at 0.5, a type name is longer and wants the stricter 0.6. The candidates are
    compared in one call into difflib, holding :data:`ddd.difflib_lock.ONE_THREAD_IN_DIFFLIB`
    for that call alone.
    """
    with ONE_THREAD_IN_DIFFLIB:
        matches = difflib.get_close_matches(name, candidates, n=3, cutoff=cutoff)
    return _suggesting(tuple(matches))


def _suggesting(matches: tuple[str, ...]) -> str:
    """`` - did you mean 'Nm'?``: the suggestion suffix, empty when nothing is close enough."""
    return f" - did you mean {_or_list(matches)}?" if matches else ""


def _or_list(values: tuple[str, ...]) -> str:
    """``'Nm' or 'rpm'``: how a did-you-mean suggestion spells its candidates."""
    return " or ".join(f"'{value}'" for value in values)


def _documentation_rank(conversion: EnumConversion) -> tuple[int, tuple[str, ...]]:
    """How well an enum is documented, as a totally ordered, order independent key."""
    descriptions = tuple(e.description for e in conversion.enumerators)
    return (sum(1 for text in descriptions if text), descriptions)
