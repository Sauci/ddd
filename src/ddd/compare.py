"""Comparing data objects, and comparing whole dictionaries across two deliveries.

Two questions are asked with the same machinery but are not the same question:

* :mod:`ddd.analysis` compares two *declarations of one object inside one project* - they
  have to agree, full stop.
* :func:`compare` compares *one object in two versions of a project* - the question is
  directional ("can the candidate replace the baseline?") and graded, because growing a
  limit is harmless while rescaling a conversion silently falsifies every reading.

The mechanism is shared - :class:`ComparedField`, :func:`differing` and :func:`spell_out`
live here and :mod:`ddd.analysis` imports them - but each module keeps its own table,
because the same property lands in different places. ``limits`` is a field there but a
directional branch here; ``a2l`` is a table field there but its own check here; ``local``
exists only here. Those differences are decisions, and
``TestComparisonTables`` in ``tests/test_comparison_tables.py`` records each one, next to the
guard that stops either table from silently falling behind its models. Both tables read a
conversion through :func:`~ddd.models.conversion.conversion_identity`, and an enum is the one
place they part: :mod:`ddd.analysis` narrows it to its name, because ``enum-conflict`` already
owns the enumerators inside a project and a second finding about them said nothing, while a
comparison has no ``enum-conflict`` of its own and so compares them here. That is a decision
like the others, not a drift.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, NamedTuple

from ddd.diagnostics import DiagnosticBag, Location, Severity, index_order, listed
from ddd.ir import (
    Comparable,
    DataDictionary,
    ResolvedInstance,
    ResolvedLeaf,
    ResolvedMember,
    ResolvedObject,
    ResolvedRaster,
)
from ddd.models import (
    COUNTED_KINDS,
    ConstantDeclaration,
    Conversion,
    EnumConversion,
    ObjectKind,
    PointCounts,
    TableConversion,
    conversion_identity,
    format_number,
    format_shape,
    is_above,
    is_below,
    largest_term,
)
from ddd.models.component import same_condition
from ddd.models.conversion import TablePoint
from ddd.unshown import NOTHING, LeftOut, Unshown


@dataclass(frozen=True, slots=True)
class ComparedField[T]:
    """One property two things are compared on.

    ``value`` is what has to match, ``describe`` is how the finding phrases it. Keeping the
    two together is the point: a field cannot be compared without being explainable, and
    adding one is a single entry instead of an edit in three places.
    """

    name: str
    value: Callable[[T], object]
    describe: Callable[[T], str]
    optional: bool = False
    """When set, a side that omits the property agrees with whatever the other says.

    Used for properties that have a derived default: a consumer that simply does not repeat
    the producer's limits is not disagreeing with them. Only the in-project table sets it -
    between two deliveries there is no producer to defer to.
    """

    detail: Callable[[T, T], str | None] | None = None
    """What else the finding says about this field, when the two values do not say it alone.

    ``spell_out`` renders a difference as ``name: after != before``, which is the whole story
    for a datatype and not for an init: a hundred thousand element block with one element
    changed spelled both sides whole - 600 kB in one warning, in the text report and in the
    json - and the reader still had to find the element that moved. Spelling the head of each
    instead would print two lists that look identical on a finding whose entire content is
    that they differ, so the index they part at is the rest of the sentence. Handed both
    sides, because where two values part is not a property of either one.
    """


def differing[T](
    fields: Sequence[ComparedField[T]], reference: T, other: T
) -> list[ComparedField[T]]:
    """The fields on which the two disagree."""
    found = []
    for field in fields:
        mine, theirs = field.value(reference), field.value(other)
        if field.optional and (mine is None or theirs is None):
            continue
        if mine != theirs:
            found.append(field)
    return found


def spell_out[T](fields: Sequence[ComparedField[T]], reference: T, other: T) -> str:
    """``datatype: uint16 != uint8, unit: 'V' != 'Hz'``, for a diagnostic message."""
    return ", ".join(_spell_field(field, reference, other) for field in fields)


def _spell_field[T](field: ComparedField[T], reference: T, other: T) -> str:
    """One field's half of that message, with whatever :attr:`ComparedField.detail` adds.

    Parenthesised rather than appended behind a semicolon, so that the clause stays inside
    the one field it belongs to when several fields differ at once and the message joins them
    with commas.
    """
    spelled = f"{field.name}: {field.describe(other)} != {field.describe(reference)}"
    detail = None if field.detail is None else field.detail(reference, other)
    return spelled if detail is None else f"{spelled} ({detail})"


def describe_references(references: Mapping[str, str]) -> str:
    """``axis=Speed, input=Raw``, or ``none``: what an object refers to, for a finding.

    Here rather than in each of the two tables that compare the field, because it is one
    rule about one field of one model: :mod:`ddd.analysis` asks whether two components
    describing an object agree about its references and this module whether a delivery kept
    them, and a reader meeting both answers in one report reads one spelling.
    """
    if not references:
        return "none"
    return ", ".join(f"{key}={value}" for key, value in sorted(references.items()))


def describe_condition(condition: str | None) -> str:
    """``'defined(FEATURE_X)'``, or ``none``: the condition a declaration is written under.

    Shared for the reason :func:`describe_references` is: two findings mention a condition -
    that two components disagree about one, and that a delivery changed one - and an absent
    condition is the same absence in both. ``none``, as every unstated value a finding of
    this module spells is ``none``.
    """
    return f"'{condition}'" if condition else "none"


def _describe_conversion(conversion: Conversion) -> str:
    """The conversion as a finding spells it: an enum with its enumerators.

    ``describe()`` names an enum and nothing else, which is what the in-project table wants -
    there ``enum-conflict`` owns the enumerators - but a delivery comparison has no such
    finding to leave them to, and ``enum(Mode_t) != enum(Mode_t)`` told the reader nothing
    about what had changed.
    """
    if isinstance(conversion, EnumConversion):
        return f"enum({conversion.name}: {conversion.spell_enumerators()})"
    return conversion.describe()


def where_the_tables_part(reference: Conversion | None, other: Conversion | None) -> str | None:
    """``first differs at points[2]: [2048, 61] != [2048, 60]``, ``other``'s point first as in the
    message beside it, or nothing when the spellings already say it.

    A table spells its count of points and no point, so that a finding stays a line however many
    it has, and two tables of one length then read alike on a finding whose content is that they
    differ. Silent where one side is no table, and where the points agree as far as the shorter
    table goes: the counts, ``interpolate`` and the default are spelled. Shared by the two tables
    that compare a conversion, this module's and :mod:`ddd.analysis`'s, as
    :func:`describe_references` is.
    """
    if not isinstance(reference, TableConversion) or not isinstance(other, TableConversion):
        return None
    for index, (mine, theirs) in enumerate(zip(reference.points, other.points, strict=False)):
        if mine != theirs:
            return f"first differs at points[{index}]: {_point(theirs)} != {_point(mine)}"
    return None


def _point(point: TablePoint) -> str:
    """One point as the file writes it, ``[1024, 25]``."""
    raw, physical = point
    return f"[{format_number(raw)}, {format_number(physical)}]"


_MOST_INIT_ELEMENTS = 4
"""How many elements of a list a finding spells before it says how many there are."""


def _describe_shape(written: tuple[tuple[int | str, int], ...]) -> str:
    """``[N=4][2]``, or ``scalar``: a shape as a finding spells it, each dimension a constant
    names with the size the constant gives.

    The spelling alone read the same on both sides of a size that changed behind it - a
    constant's new value was told as ``[N] != [N]`` - and the number alone loses the name the
    reader has to look for, which is why a layout spells a constant the same way
    (:func:`_spell_held`).
    """
    spelled = format_shape(
        tuple(
            f"{spelling}={size}" if isinstance(spelling, str) else size
            for spelling, size in written
        )
    )
    return spelled or "scalar"


_MOST_INIT_CHARACTERS = 32
"""How much of a text init a finding spells before it says how long the text is."""


def _describe_init(value: object) -> str:
    """The init as the file spells it, cut short where spelling it whole says nothing.

    json throughout, because that is what a description file, ``ddd list`` and the hover all
    write: ``repr`` gave a list python's tuple - ``(7, 7, 7, 8)`` where every other reading of
    the same value is ``[7, 7, 7, 8]`` - a bool python's ``True``, and a string python's
    single quotes.

    Cut short because an init is as large as the array it fills, and a finding is a sentence:
    a ``uint8[100000]`` block spelled both sides of one warning at 600 017 characters, and a
    16 x 16 map about 1.6 kB per changed table. What a reader needs from a long one is enough
    of the head to recognise it and the count; where two of them part is
    :func:`_where_the_inits_part`'s half of the message.
    """
    if value is None:
        return "none"
    if isinstance(value, _NegativeZero):
        return "-0.0"
    if isinstance(value, str):
        if len(value) <= _MOST_INIT_CHARACTERS:
            return json.dumps(value)
        return f"{json.dumps(value[:_MOST_INIT_CHARACTERS] + '...')} ({len(value)} characters)"
    if isinstance(value, tuple):
        head = ", ".join(_describe_init(element) for element in value[:_MOST_INIT_ELEMENTS])
        if len(value) > _MOST_INIT_ELEMENTS:
            return f"[{head}, ... {len(value)} values]"
        return f"[{head}]"
    return json.dumps(value)


def _where_the_inits_part(old: Comparable, new: Comparable) -> str | None:
    """``first differs at [3][7]: 8 != 7``, or nothing when the spellings already say it.

    Asked of the *stored* inits, which is what the comparison decided on: a scalar stands for
    every element of the array it fills, so ``7`` against ``[7, 7, 7, 8]`` parts at ``[3]``
    and not at the top. Silent when neither side is a list - two scalars, or one side with no
    init at all, are both spelled whole beside this - and silent when two lists agree as far
    as the shorter one goes, where the difference is the length and the two counts state it.
    """
    found = _first_difference(_stored_init(old), _stored_init(new))
    if found is None:
        return None
    path, spelled = found
    return f"first differs at {path}: {spelled}"


def _first_difference(before: object, after: object) -> tuple[str, str] | None:
    """The access path of the first element two stored inits disagree on, and the two values.

    A string never reaches here as text: :func:`_stored_init` has already turned it into the
    character codes it stores, so every value below is a number, a bool or a list of them.
    A scalar stands for every element of whatever it is held against, so the walk goes down
    the list side and the scalar is met again at each element; elements are visited in the
    order c lays them out.
    """
    if not isinstance(before, tuple) and not isinstance(after, tuple):
        return None
    return _walk(before, after)


def _walk(before: object, after: object) -> tuple[str, str] | None:
    """:func:`_first_difference` below the top, where a scalar against a scalar is a value."""
    pairs: Iterable[tuple[object, object]]
    if isinstance(before, tuple) and isinstance(after, tuple):
        pairs = zip(before, after, strict=False)
    elif isinstance(before, tuple):
        pairs = ((element, after) for element in before)
    elif isinstance(after, tuple):
        pairs = ((before, element) for element in after)
    else:
        if before == after:
            return None
        return "", f"{_describe_init(after)} != {_describe_init(before)}"
    for index, (mine, theirs) in enumerate(pairs):
        deeper = _walk(mine, theirs)
        if deeper is not None:
            path, spelled = deeper
            return f"[{index}]{path}", spelled
    return None


def _stored_init(entry: Comparable) -> object:
    """The init as the bytes it stores, which is what two deliveries compare.

    An init has more than one spelling for one piece of storage, and the tool offers both:
    a scalar init fills every element of an array - the c backend broadcasts it to render
    the initialiser, and the dictionary deliberately keeps it as the description wrote it
    (``ddd.analysis``) so that an archive says what was stated - and a string object takes
    either its text or the character codes of it. Compared as written, ``7`` on a
    ``uint8[4]`` and ``[7, 7, 7, 7]`` were a ``changed-storage`` warning and, under the
    ``--strict`` gate the comparison page recommends, a delivery that "cannot replace" its
    predecessor over generated code that is byte for byte the same file.

    So both spellings are reduced to one before they are compared, by collapsing the
    repetition rather than by expanding it - ``[7, 7, 7, 7]`` reads as ``7`` where ``7``
    would have had to become ``(7, 7, 7, 7)``. Only a whole init of one value collapses
    (:func:`_uniform`), so that a table is never read as another. Same equality, and the
    collapse needs no shape, which is what keeps two things from going wrong. A delivery that
    resized the array - already a ``changed-interface`` for its shape - would otherwise compare four
    sevens against eight and report a second finding reading ``init: 7 != 7``, true of the
    bytes and nonsense on the page. And expanding a scalar means building one element per
    element of the array to compare it, ten million of them at the cap a shape may reach,
    every time the object is compared.

    A string is the one case that does need the shape: its bytes are its characters and
    then the zeros c writes after them, up to the length of the array. The analysis has
    already refused a string that is not one dimensional and refused text that leaves no
    room for the terminator, so the padding here only fills what the array has left.

    A negative zero is its own value: it is a different float from zero, a sign bit that
    ``0.0F`` and ``-0.0F`` do not share, and python's ``==`` calls them equal.

    An object stating no init stores zeros, which is what c gives an object with static storage
    that nobody initialised, so it reads as ``0`` here: adding ``0``, ``[0, 0]`` or ``""`` to an
    object that had none moves no byte, and was a ``changed-storage`` warning - and, under the
    ``--strict`` gate, a delivery that cannot replace its predecessor - over identical storage.
    """
    init = entry.init
    if init is None:
        return 0
    if isinstance(init, str):
        codes = tuple(ord(character) for character in init)
        width = entry.shape[0] if entry.shape else len(codes)
        return _uniform(codes + (0,) * (width - len(codes)))
    return _uniform(_signed(init))


class _NegativeZero:
    """The float ``-0.0`` as a stored value, which is equal to itself and to nothing else."""

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _NegativeZero)

    def __hash__(self) -> int:
        return hash("-0.0")


def _signed(value: object) -> object:
    """The init with each ``-0.0`` in it told from ``0.0``, which python's equality cannot."""
    if isinstance(value, tuple):
        return tuple(_signed(element) for element in value)
    if isinstance(value, float) and value == 0.0 and math.copysign(1.0, value) < 0:
        return _NegativeZero()
    return value


def _leaves(value: object) -> Iterator[object]:
    """Every element of a nested init, in the order c lays them out."""
    if isinstance(value, tuple):
        for element in value:
            yield from _leaves(element)
    else:
        yield value


def _uniform(value: object) -> object:
    """An init reduced to the one value it repeats when it repeats one value, else left as it is.

    The whole init may be written as a single scalar, and that is the only abbreviation the
    file format offers - a scalar inside a nested list is refused - so what is the long
    spelling of a scalar is a list of which *every* element, at every depth, is that one
    value. Collapsing level by level was wrong: rows that are each one value collapse to a
    column, and ``[[1, 1], [2, 2]]`` and its transpose are the same column, though they
    are two tables.
    """
    if not isinstance(value, tuple):
        return value
    leaves = set(_leaves(value))
    return leaves.pop() if len(leaves) == 1 else value


type _Variable = ResolvedObject | ResolvedInstance
"""What a declaration names and a linker places, in one of its two forms: a plain object, or a
structured one."""

type _Joined = Comparable | ResolvedInstance
"""What two deliveries are compared on: a variable, or a member of a structured one."""

type _Named = _Joined | LeftOut
"""What a finding may be about without comparing it, that it is gone, new or renamed: also a
variable that the run left out of a dictionary for want of a file."""


def _point_counts(entry: Comparable) -> str:
    """The convention of a plain object; a structure member is never a table, so ``none``."""
    return entry.point_counts.value if isinstance(entry, ResolvedObject) else PointCounts.NONE.value


# What a variable states whatever its form, and what a leaf carries because its variable states
# it: one entry each, in every table below that holds it.
_KIND: ComparedField[_Joined] = ComparedField(
    "kind", lambda o: o.kind.value, lambda o: o.kind.value
)
# A dimension compares as its (spelling, value) pair: a name and its value are different
# spellings of one size, and the spelling is what the generated code carries, so a
# dimension that changes either half is a changed interface. Against a baseline dumped
# before format 4, which recorded no spellings, the comparison defers to the values
# alone - see :data:`_SHAPE_BY_VALUE`.
_SHAPE: ComparedField[_Joined] = ComparedField(
    "shape", lambda o: o.written_shape, lambda o: _describe_shape(o.written_shape)
)
_SHAPE_BY_VALUE: ComparedField[_Joined] = ComparedField(
    "shape", lambda o: tuple(o.shape), lambda o: _describe_shape(o.written_shape)
)
"""The shape comparison a baseline without spellings falls back to: values only.

A dictionary dumped before format 4 recorded no ``dimensions``, so its spellings are not
"the numbers" - they are unknown. Against such a baseline only the values can disagree:
adopting a constant for a dimension that keeps its size is silent, while a changed size is
still a changed interface. Two format 4 dictionaries keep comparing spelling and value.
"""
_LOCAL: ComparedField[_Joined] = ComparedField(
    "local", lambda o: o.local, lambda o: str(o.local).lower()
)
_VOLATILE: ComparedField[_Joined] = ComparedField(
    "volatile", lambda o: o.volatile, lambda o: str(o.volatile).lower()
)
_SECTION: ComparedField[_Joined] = ComparedField(
    "section", lambda o: o.section, lambda o: o.section if o.section is not None else "none"
)
_RASTER: ComparedField[_Joined] = ComparedField(
    "raster", lambda o: o.raster, lambda o: o.raster if o.raster is not None else "none"
)


def _by_value[T: _Joined](
    fields: tuple[ComparedField[T], ...],
) -> tuple[ComparedField[T], ...]:
    """A table as it compares against a baseline that recorded no spellings of its shapes."""
    return tuple(_SHAPE_BY_VALUE if field.name == "shape" else field for field in fields)


# Change any of these and the consumers of the object are wrong, whether or not they still
# compile: a widened datatype breaks the abi, a rescaled conversion falsifies every value,
# and an object turning local takes itself out of reach.
_INTERFACE_FIELDS: tuple[ComparedField[Comparable], ...] = (
    _KIND,
    ComparedField("datatype", lambda o: o.datatype.value, lambda o: o.datatype.value),
    # The width of a bitfield is part of the layout, which is why it is interface and not
    # storage: narrowing one changes the value every reader gets out of the word, widening one
    # moves every member after it, and the c the consumers compile against is a different
    # structure either way. ``None`` on a plain object, which is never a bitfield.
    ComparedField(
        "bits", lambda o: o.bits, lambda o: str(o.bits) if o.bits is not None else "none"
    ),
    ComparedField("unit", lambda o: o.unit, lambda o: f"'{o.unit}'"),
    # Compared through the same description free identity the in-project comparison reads,
    # because descriptions are not compared anywhere: a delivery that only documents an
    # enumerator changes no interface, while reordering or revaluing one changes every reader.
    ComparedField(
        "conversion",
        lambda o: conversion_identity(o.conversion),
        lambda o: _describe_conversion(o.conversion),
        detail=lambda old, new: where_the_tables_part(old.conversion, new.conversion),
    ),
    _SHAPE,
    # Where a table keeps its point counts is layout, for the reason a bitfield's width is:
    # the size every reader declares changes, and the data moves behind the counts, so every
    # reader and every interpolation over it reads the wrong element whether or not it compiles.
    ComparedField("point_counts", _point_counts, _point_counts),
    # ``references`` is compared by hand below rather than from this table, for the reason
    # ``limits`` is: the answer is not a property of the entry alone. A referent is named, and
    # two deliveries name it differently the moment it is renamed - so the comparison asks the
    # pairing which object each name is, which no lambda over one entry can do.
    _LOCAL,
)

_DEFERRED_INTERFACE_FIELDS = _by_value(_INTERFACE_FIELDS)


# Changing these alters behaviour or the generated files, but no consumer becomes wrong.
_STORAGE_FIELDS: tuple[ComparedField[Comparable], ...] = (
    # Compared as the storage it produces and described as it was written: the value the two
    # deliveries have to agree on is the bytes, while a reader of the finding is looking for
    # the line to edit, which is the spelling in front of them.
    ComparedField(
        "init", _stored_init, lambda o: _describe_init(o.init), detail=_where_the_inits_part
    ),
    _VOLATILE,
    _SECTION,
    _RASTER,
)

_OF_THE_PRODUCER = frozenset({"init", "section", "raster"})
"""The storage that only the declaration producing an object states: a reader stating one of these
is refused, where ``volatile`` is every declaration's (:func:`_storage_changes`)."""

_OF_THE_VARIABLE = frozenset({"kind", "local", "volatile", "section", "raster"})
"""The fields a leaf only carries because its variable does, compared at the variable instead.

``ddd.analysis`` copies these onto every leaf of a structured variable from the instance, so
a project that flips one of them flips it on every member at once: comparing them per leaf
turned one edit into one finding per member - three for a three member structure, and one for
every element of an array of them - each saying the same thing about the same declaration.
:func:`_compare_structured` compares them once, where they are written. What is left on a leaf
is what the *member* states: its storage, its meaning, its shape, its width in bits and the
a2l entry it asks for.

The ``kind`` is one of them, and the one a structure with no leaf shows the reason for: a
variable turned from a measurement into a parameter changes the declaration every reader's
header carries, which gains a ``const``, and a structure of external members has no leaf to say
so.
"""

_LEAF_INTERFACE_FIELDS: tuple[ComparedField[Comparable], ...] = tuple(
    field for field in _INTERFACE_FIELDS if field.name not in _OF_THE_VARIABLE
)
_DEFERRED_LEAF_INTERFACE_FIELDS: tuple[ComparedField[Comparable], ...] = tuple(
    field for field in _DEFERRED_INTERFACE_FIELDS if field.name not in _OF_THE_VARIABLE
)
_LEAF_STORAGE_FIELDS: tuple[ComparedField[Comparable], ...] = tuple(
    field for field in _STORAGE_FIELDS if field.name not in _OF_THE_VARIABLE
)


def _spells_dimensions(entry: Comparable | ResolvedInstance) -> bool:
    """Whether the entry records how its dimensions are spelled; a format 3 one does not."""
    return bool(entry.dimensions) or not entry.shape


def _interface_fields(old: Comparable, new: Comparable) -> tuple[ComparedField[Comparable], ...]:
    """The interface table for this pair: spelling aware only when both sides spell.

    A leaf is compared with the same table minus what belongs to its variable, which
    :func:`_compare_structured` answers for once instead of once per member.
    """
    spelled = _spells_dimensions(old) and _spells_dimensions(new)
    if isinstance(old, ResolvedLeaf):
        return _LEAF_INTERFACE_FIELDS if spelled else _DEFERRED_LEAF_INTERFACE_FIELDS
    return _INTERFACE_FIELDS if spelled else _DEFERRED_INTERFACE_FIELDS


def _storage_fields(old: Comparable) -> tuple[ComparedField[Comparable], ...]:
    """The storage table for this entry, for the reason :func:`_interface_fields` has two."""
    return _LEAF_STORAGE_FIELDS if isinstance(old, ResolvedLeaf) else _STORAGE_FIELDS


# What a structured variable is, as against what each of its members is. ``type`` is the whole
# of it: a variable of a renamed structure declares a different c type in every consumer's
# header - the in-project table calls two declarations disagreeing about it
# ``definition-mismatch`` - while the members underneath it can be identical to the byte, so
# no leaf of it has anything to report.
_INSTANCE_INTERFACE_FIELDS: tuple[ComparedField[ResolvedInstance], ...] = (
    _KIND,
    ComparedField("type", lambda o: o.type, lambda o: f"'{o.type}'"),
    _SHAPE,
    _LOCAL,
)

_DEFERRED_INSTANCE_INTERFACE_FIELDS = _by_value(_INSTANCE_INTERFACE_FIELDS)

_INSTANCE_STORAGE_FIELDS: tuple[ComparedField[_Variable], ...] = (_VOLATILE, _SECTION, _RASTER)
"""The storage a structured variable states, each of which a plain object states as well: a pair
of one form and the other is compared with the same table."""


def _instance_interface_fields(
    old: ResolvedInstance, new: ResolvedInstance
) -> tuple[ComparedField[ResolvedInstance], ...]:
    """The instance interface table for this pair, deferring as the object one does."""
    if _spells_dimensions(old) and _spells_dimensions(new):
        return _INSTANCE_INTERFACE_FIELDS
    return _DEFERRED_INSTANCE_INTERFACE_FIELDS


def _form(entry: _Variable) -> str:
    """``plain uint8``, or ``structure 'Flags_t'``: what a reader's header declares it as."""
    if isinstance(entry, ResolvedInstance):
        return f"structure '{entry.type}'"
    return f"plain {entry.datatype.value}"


# What a variable is where one side has it plain and the other structured. ``form`` differs for
# every such pair and is the finding: every reader's header declares another type, as it does where
# a ``uint8`` becomes a ``uint16``. It stands for all that only one of the two forms states -
# datatype, unit, conversion, references and point counts of the one, the type and the layout of
# the other - and beside it stands what both state.
_FORM_INTERFACE_FIELDS: tuple[ComparedField[_Variable], ...] = (
    ComparedField("form", _form, _form),
    _KIND,
    _SHAPE,
    _LOCAL,
)

_DEFERRED_FORM_INTERFACE_FIELDS = _by_value(_FORM_INTERFACE_FIELDS)


def _form_interface_fields(old: _Variable, new: _Variable) -> tuple[ComparedField[_Variable], ...]:
    """The table of the two forms for this pair, deferring as the object one does."""
    if _spells_dimensions(old) and _spells_dimensions(new):
        return _FORM_INTERFACE_FIELDS
    return _DEFERRED_FORM_INTERFACE_FIELDS


type Pairing = list[tuple[_Named, _Named]]
"""What :func:`compare` hands back: each object and each member the two sides agree is one, and each
variable no member speaks for or one side left out, as the baseline had it and as the candidate has
it."""


def _below(leaf: ResolvedLeaf) -> str:
    """The part of a leaf's path below its variable, ``.latest`` or ``[2].raw``."""
    return leaf.path[len(leaf.instance) :]


def _identity(entry: _Named) -> str | None:
    """What names this entry across deliveries, or nothing when it carries no id.

    A variable is its id. A leaf is its variable's id followed by its path below the variable,
    ``k7m2q9xr4t8w.latest``, because a member has no declaration of its own to carry one.
    """
    if isinstance(entry, ResolvedLeaf):
        return None if entry.instance_id is None else entry.instance_id + _below(entry)
    return entry.id


def _joinable(side: Mapping[str, str | None]) -> dict[str, str]:
    """The name each id of one side stands for - excluding any id claimed more than once.

    ``duplicate-id`` refuses two objects sharing an identity, but a *baseline* is read back
    rather than re-checked, so an archived dictionary written with that check relaxed, or
    edited by hand, can carry a collision anyway. Indexed naively the later entry would win
    and the earlier one would fall through to a removal - an object vanishing from the report
    because of a defect in the file it was read from, with nothing said about it.

    A colliding identity is therefore no identity at all here: both entries are left out of
    the index and pair on their names in the second pass, which is what they would have done
    before ids existed. Degrading to the older behaviour is the safe direction; silently
    dropping one of them is not.
    """
    claims = Counter(side.values())
    return {
        identity: name
        for name, identity in side.items()
        if identity is not None and claims[identity] == 1
    }


def _pair(was: Mapping[str, str | None], now: Mapping[str, str | None]) -> dict[str, str]:
    """What the candidate calls each variable of the baseline that it still has, each side given
    as the names of its variables and the id each of them states.

    Two passes rather than one so that both regimes coexist while a project migrates. The
    first pairs on identity: a variable that carries one pairs on it whatever it is called,
    which is what makes a rename a rename rather than a removal and an addition.

    The second pairs by name whatever the first left over, exactly as this worked before ids
    existed - and it is the pass that carries the half-migrated project, where one side of a
    delivery states an id and the other does not yet. It refuses one case: two variables whose
    ids *both* exist and differ are not paired, because the ids say outright that they are
    different objects, and running the whole interface comparison between two unrelated
    things would bury the ``reused-name`` that is the real finding.
    """
    was_by_id, now_by_id = _joinable(was), _joinable(now)
    called = {was_by_id[one]: now_by_id[one] for one in was_by_id.keys() & now_by_id.keys()}
    taken = set(called.values())
    for name, before in was.items():
        if name in called or name in taken or name not in now:
            continue
        after = now[name]
        if before is not None and after is not None and before != after:
            continue  # two different objects that happen to share a spelling
        called[name] = name
    return called


class _Side:
    """The variables of one delivery by name: the entry of each, the id it states, its members; the
    names of its components; and what its dictionary does not say, among it the variables that are
    left out of it: all of them where the side was ``analysed`` in this run, and none that it knows
    of where it is an archived dictionary."""

    def __init__(self, dictionary: DataDictionary, not_shown: Unshown, *, analysed: bool) -> None:
        self.components = {component.name for component in dictionary.components}
        variables: tuple[_Variable, ...] = (*dictionary.objects, *dictionary.instances)
        self.entries: dict[str, _Variable] = {entry.name: entry for entry in variables}
        self._members: dict[str, dict[str, ResolvedLeaf]] = {}
        for leaf in dictionary.leaves:
            self._members.setdefault(leaf.instance, {})[_below(leaf)] = leaf
        self.analysed = analysed
        self.left_out = {entry.name: entry for entry in not_shown.left_out}
        self.uncounted = not_shown.point_counts
        self.unasked = not_shown.exports
        # A dictionary edited by hand may hold the members of a variable it does not list, and each
        # of them states what the pairing asks of one: its name and its id. So does the declaration
        # of a variable left out.
        self.ids: dict[str, str | None] = {
            **{leaf.instance: leaf.instance_id for leaf in dictionary.leaves},
            **{entry.name: entry.id for entry in self.entries.values()},
            **{entry.name: entry.id for entry in not_shown.left_out},
        }

    def members(self, name: str) -> Mapping[str, ResolvedLeaf]:
        """The members of a variable, by the path of each below it; none for a plain object."""
        return self._members.get(name, {})

    def carries(self, name: str) -> bool:
        """Whether the a2l carries the variable of that name, which a dictionary that holds its
        members alone does not say, and is then taken to."""
        entry = self.entries.get(name)
        return entry is None or entry.a2l.exported

    def itself(self, name: str) -> _Named | None:
        """The variable of that name, nothing where the dictionary holds its members alone."""
        return self.left_out.get(name) or self.entries.get(name)

    def speaking_for(self, name: str) -> list[_Named]:
        """What says of a variable that it is gone or new: its members, and itself where it has
        none, or none that the run was shown."""
        if name in self.left_out:
            return [self.left_out[name]]
        return [*self.members(name).values()] or [self.entries[name]]


class _Uncompared(NamedTuple):
    """A variable that one side declares and did not resolve, or both."""

    name: str
    was: LeftOut | None
    now: LeftOut | None
    """What each side left out of it: nothing for a side whose dictionary holds the variable, and
    for :attr:`archived`."""

    archived: str | None = None
    """The side, ``baseline`` or ``candidate``, that is an archived dictionary and does not hold
    the variable: it was not there, or was left out of that one too, and nothing says which."""


class _Variables:
    """Which variable of the one delivery is which of the other, and which member of it.

    The variables are paired first (:func:`_pair`), a plain object and a structured one alike: they
    are two forms of one thing, which share one space of names and one of ids. A member is looked
    for only inside the variable its own is paired with, at the same path below it. Its whole path
    is no identity, since it begins with the variable's name: where that name passed to another
    variable in the same delivery, two members read alike and lie in two objects. Paired by their
    spelling, a variable renamed onto the name of a deleted one took over the members the two had
    in common, and a reader of the deleted one was told nothing while it read the storage of the
    other.

    A variable that a side left out of its dictionary (:class:`~ddd.unshown.LeftOut`) is paired as
    any other, by the name and the id its declaration states: it is there, and nothing more is known
    of it, so there is nothing to compare it on. Where the other side does not declare it, it is
    gone or new, unless that side is an archived dictionary, which may lack it for the same reason
    and carries no mark of it.

    Every question of what is there on both sides is answered here, once: ``matched``, each variable
    the two have; ``pairs``, what a rename and the migration map are said of, which is each member
    two variables share, or the variables themselves where they share none; ``uncompared``, each
    variable that a side left out; ``removed`` and ``added``, what one side has alone; the names
    another object has now (:func:`_report_reused_names`); and whether two references name one
    object (:meth:`same`). Each list is in the order ``ddd list`` gives, the pairs by the names of
    the baseline.
    """

    def __init__(self, was: _Side, now: _Side) -> None:
        self.was, self.now = was, now
        self.called = _pair(was.ids, now.ids)
        self.matched: list[tuple[_Variable, _Variable]] = []
        self.pairs: Pairing = []
        self.uncompared: list[_Uncompared] = []
        self.removed: list[_Named] = []
        self.added: list[_Named] = []
        for name in was.ids:
            called = self.called.get(name)
            if called is None:
                if name in was.left_out and not now.analysed:
                    self.uncompared.append(_Uncompared(name, was.left_out[name], None, "candidate"))
                else:
                    self.removed += was.speaking_for(name)
                continue
            if name in was.left_out or called in now.left_out:
                self.uncompared.append(
                    _Uncompared(name, was.left_out.get(name), now.left_out.get(called))
                )
                old, new = was.itself(name), now.itself(called)
                if old is not None and new is not None:
                    self.pairs.append((old, new))
                continue
            before, after = was.members(name), now.members(called)
            shared = [(leaf, after[path]) for path, leaf in before.items() if path in after]
            self.pairs += shared
            if name in was.entries and called in now.entries:
                pair = (was.entries[name], now.entries[called])
                self.matched.append(pair)
                if not shared:
                    self.pairs.append(pair)
            self.removed += [leaf for path, leaf in before.items() if path not in after]
            self.added += [leaf for path, leaf in after.items() if path not in before]
        for name in now.ids.keys() - self.called.values():
            if name in now.left_out and not was.analysed:
                self.uncompared.append(_Uncompared(name, None, now.left_out[name], "baseline"))
            else:
                self.added += now.speaking_for(name)
        self.matched.sort(key=lambda pair: index_order(pair[0].name))
        self.pairs.sort(key=lambda pair: index_order(pair[0].name))
        self.uncompared.sort(key=lambda one: index_order(one.name))
        self.removed.sort(key=lambda entry: index_order(entry.name))
        self.added.sort(key=lambda entry: index_order(entry.name))

    def same(self, before: str, after: str) -> bool:
        """Whether a reference naming ``before`` in the baseline and one naming ``after`` in the
        candidate name one object.

        What the pairing says of the two names, and not what the two ids say: where one of the
        objects states none, the ids are silent, and a name that passed to another object read as
        the same reference. An object one side does not hold is in no pair, and the two are then
        compared as they are written.
        """
        if before not in self.was.ids or after not in self.now.ids:
            return before == after
        return self.called.get(before) == after


def renames(paired: Sequence[tuple[_Named, _Named]]) -> list[dict[str, str]]:
    """The old-to-new name pairs of a comparison, for migrating what DDD cannot see.

    Takes the pairing :func:`compare` returns rather than the two dictionaries, so the map is
    a second reading of one comparison instead of a second comparison.

    Sorted by the new name, so two runs of one comparison produce the same file and a diff of
    two such files means something.
    """
    # A member of a structured variable is its instance's id followed by its member path,
    # ``k7m2q9xr4t8w.value``: one id per row, so a tool keying on it keeps every member.
    moved = [
        {"id": key, "from": old.name, "to": new.name}
        for old, new in paired
        if old.name != new.name and (key := _identity(old)) is not None
    ]
    return sorted(moved, key=lambda entry: index_order(entry["to"]))


def compare(
    baseline: DataDictionary,
    candidate: DataDictionary,
    bag: DiagnosticBag,
    *,
    location: Location | None = None,
    baseline_alone: bool = False,
    candidate_alone: bool = False,
    baseline_analysed: bool = False,
    candidate_analysed: bool = False,
    baseline_unshown: Unshown = NOTHING,
    candidate_unshown: Unshown = NOTHING,
) -> Pairing:
    """Report how far ``candidate`` can stand in for ``baseline``, and hand back the pairing.

    The pairing is returned because it is a genuine product of comparing and the migration map
    is a second view of it: ``renames`` reading it back costs nothing, where re-deriving it
    would pair the variables a second time over identical input. It holds the objects and the
    leaves, and each variable that no leaf on both sides speaks for, which nothing else of the
    migration map would hold (:class:`_Variables`).

    The comparison is directional: everything the baseline offered has to still be there and
    still mean the same thing, while anything the candidate adds is its own business.

    ``baseline_alone`` is the caller saying the baseline was read without the rest of its
    project - a component file read on its own, or anything read under ``--standalone`` - which
    the dictionary cannot say of itself. The readers it records are then those of the components
    it lists and nobody else's: an output none of them reads is taken as read by every grade that
    waits on a reader, with no claim about who read it - gone it is ``removed-object``, renamed
    ``renamed-read-object`` - and an input they stopped reading is ``removed-input``, an
    information (:func:`_readers_not_known`). Nor does it hold what only a producer states of an
    input: the project that takes the component in shows that for the first time, which is no change
    (:func:`_producer_shown`).

    ``candidate_alone`` is the caller saying the same of the candidate. The condition of an input
    waits on it, which between two sides read alone is the reader's own, and in a project is the
    object's (:func:`_condition_change`). The readers a whole baseline records are known either
    way, and are the ones named.

    ``baseline_unshown`` and ``candidate_unshown`` are what the dictionary of either does not say
    of its description (:class:`~ddd.unshown.Unshown`). A variable a side left out of it is there
    and cannot be compared, which is ``uncompared-object``, an error, since what is not known cannot
    replace anything; and where nothing given says how a table stores its number of points, that
    neither side stores it is no word on whether that changed, which is
    ``uncompared-point-counts``, an information. Neither is asked where no side was read alone: of
    two projects read whole, what one left out is a fault of its own, which its analysis reports.

    ``candidate_analysed`` is the caller saying the candidate was analysed in this very run, so
    that the analysis has said ``missing-producer`` of an object that lost its producer while
    somebody still reads it, under this run's own policy - unless the floor of ``--standalone``
    alone silenced it there, and the comparison says it itself. An archived dictionary was not
    analysed, and a dump of a project that failed holds such an object
    (:func:`_compare_declaration`). ``baseline_analysed`` says it of the baseline, and one thing
    waits on it as on the other: what an archived dictionary does not hold may have been left out
    of it (:class:`_Uncompared`), where an analysed side says all it left out.
    """
    if baseline.name != candidate.name:
        # Two deliveries of one project share its name, so a mismatch usually means the
        # wrong archived dump was picked up - and the report that follows would otherwise be
        # a confident, fully formed list of hundreds of removals that means nothing.
        bag.add(
            "project-mismatch",
            f"the baseline describes project '{baseline.name}' and the candidate describes "
            f"'{candidate.name}'; the comparison below only makes sense if that rename was "
            f"intended",
            location,
        )

    if not (baseline_alone or candidate_alone):
        baseline_unshown = candidate_unshown = NOTHING
    variables = _Variables(
        _Side(baseline, baseline_unshown, analysed=baseline_analysed),
        _Side(candidate, candidate_unshown, analysed=candidate_analysed),
    )
    changed = _compare_structured(
        baseline,
        candidate,
        variables,
        bag,
        location,
        baseline_alone=baseline_alone,
        candidate_alone=candidate_alone,
        candidate_analysed=candidate_analysed,
    )
    _compare_constants(baseline, candidate, bag, location, variables)
    _compare_rasters(baseline, candidate, bag, location)

    for old, new in variables.pairs:
        if old.name != new.name:
            _report_rename(old, new, bag, location, baseline_alone=baseline_alone)
        if isinstance(old, _WITHOUT_A_LEAF) or isinstance(new, _WITHOUT_A_LEAF):
            continue  # compared as the variable it is above, or not at all
        _compare_object(
            old,
            new,
            bag,
            location,
            variables,
            baseline_alone=baseline_alone,
            candidate_alone=candidate_alone,
            candidate_analysed=candidate_analysed,
            variable_changed=isinstance(old, ResolvedLeaf) and old.instance in changed,
        )

    for one in variables.uncompared:
        _report_uncompared(one, variables, bag, location)
    _report_uncounted(variables, bag, location)
    _report_reused_names(variables, bag, location)

    candidates = _by_discriminators(variables.added)
    for old in variables.removed:
        _report_removal(old, bag, location, candidates, variables, baseline_alone=baseline_alone)

    for new in variables.added:
        _report_addition(new, candidate, bag, location)

    return variables.pairs


_WITHOUT_A_LEAF = (ResolvedInstance, LeftOut)
"""The two entries of a pairing that are a whole variable and no object: a structured one whose
members speak for nothing the two sides share, and one that a side left out."""

_READERS_NOT_KNOWN = (
    "the baseline was read without the rest of its project, so who read it is not known"
)
"""What a finding about an output of a component read alone says in place of its readers."""


def _readers_not_known(entry: _Named, *, baseline_alone: bool) -> bool:
    """Whether the baseline's ``entry`` is an output of which the run was not shown who reads it.

    The readers a baseline read alone records are those of the components it lists, so an object
    one of them produces and none of them reads may be read by any component of the project the
    run was not shown: every grade that waits on a reader takes it as read - gone, renamed, given
    a condition, turned ``volatile``, its limits moved - and its finding says the readers are not
    known rather than naming none, which would be a claim about the rest. A reader the baseline
    does list is one whoever else there is, and is named. A ``local`` object is private to its
    component, so its readers are known even where the rest of the project is not, and an input is
    there because a component the baseline lists reads it: both keep the grades a whole comparison
    gives.
    """
    return baseline_alone and not entry.local and not entry.consumers


def _is_read(entry: _Named, *, baseline_alone: bool) -> bool:
    """Whether a grade that waits on a reader takes the baseline's ``entry`` as read: one
    question, asked by every such grade."""
    return bool(entry.consumers) or _readers_not_known(entry, baseline_alone=baseline_alone)


def _read_by(entry: _Named, *, baseline_alone: bool) -> str:
    """``, read by B``, the clause saying the readers are not known, or nothing: who reads the
    baseline's ``entry``, as the end of a finding about it says it."""
    if _readers_not_known(entry, baseline_alone=baseline_alone):
        return f"; {_READERS_NOT_KNOWN}"
    return f", read by {', '.join(entry.consumers)}" if entry.consumers else ""


def _producer_shown(
    old: _Joined, new: _Joined, variables: _Variables, *, baseline_alone: bool
) -> bool:
    """Whether the baseline was read without the producer of an object that its component reads,
    and the candidate shows it, which the project that takes the component in does.

    What only a producer states - the initial value, the section and the raster, its part of the
    entry in the a2l, and that it produces the object - such a baseline holds nothing of, so none of
    it changed where the candidate shows it: a component taken into its project was a warning for
    each. A component that the baseline lists, whether or not it read the object, did not produce
    it: where it does now, each of them is a change. It may go by another name now, so the producer
    is another component only where every one the baseline lists is there by the name it had.
    """
    return (
        baseline_alone
        and old.owner is None
        and new.owner is not None
        and new.owner not in variables.was.components
        and variables.now.components.issuperset(variables.was.components)
    )


def _storage_changes[T: _Joined](
    fields: Sequence[ComparedField[T]], old: T, new: T, *, producer_shown: bool
) -> list[ComparedField[Any]]:
    """The storage in which the two differ, but for what only a producer states where the baseline
    was read without it (:func:`_producer_shown`): ``volatile`` is every declaration's."""
    return [
        field
        for field in differing(fields, old, new)
        if not (producer_shown and field.name in _OF_THE_PRODUCER)
    ]


def _report_uncompared(
    one: _Uncompared, variables: _Variables, bag: DiagnosticBag, location: Location | None
) -> None:
    """Say of a variable that a side did not resolve that it cannot be compared, and how it can.

    Said whatever the two declarations state, two that read the same among them: what the type or
    the size they name was and is now is not known, so a verdict passing over the variable is one
    nothing here gives a ground for. A side whose files are all there and at fault says so in its
    analysis, which a project may have relaxed, and the variable is no more compared for that.

    The way out is the files that a side lacks (:func:`_a_project_file_for`): of a side whose
    dictionary was archived as well, since that one can be given nothing.
    """
    sides = (("baseline", one.was), ("candidate", one.now))
    if one.was is not None and one.now is not None and set(one.was.needs) == set(one.now.needs):
        why = (
            f"no file given for either side declares {_spell_needs(one.was)}"
            if one.was.needs
            else "a fault in the files of both sides leaves it unresolved"
        )
    else:
        why = ", and ".join(
            f"no file given for the {side} declares {_spell_needs(left_out)}"
            if left_out.needs
            else f"a fault in the {side}'s own files leaves it unresolved"
            for side, left_out in sides
            if left_out is not None
        )
    if one.archived is not None:
        why += (
            f", and the archived {one.archived} holds no '{one.name}' and does not say whether "
            f"one was left out of it"
        )
    wanting = [
        side
        for side, left_out in sides
        if side == one.archived or (left_out is not None and left_out.needs)
    ]
    notes: list[tuple[str, Location | None]] = []
    if wanting:
        faulty = any(left_out is not None and not left_out.needs for _, left_out in sides)
        given = _a_project_file_for(wanting, variables, "the files it needs")
        notes.append((f"to compare it, {'mend that fault and ' if faulty else ''}{given}", None))
    bag.add("uncompared-object", f"'{one.name}' cannot be compared: {why}", location, notes=notes)


def _a_project_file_for(sides: Sequence[str], variables: _Variables, what: str) -> str:
    """What to give where the files of ``sides`` leave a question open: for each of them a project
    file that lists the component and ``what`` the question wants, under the one command that reads
    such a project for what it is. That command takes an archived dictionary for its baseline alone,
    so in place of an archived candidate a project file is wanted too, whatever it holds."""
    both = sides[1:] or (sides[0] == "baseline" and not variables.now.analysed)
    return (
        f"give 'ddd check --standalone --baseline' a project file for "
        f"{'each side' if both else f'the {sides[0]}'} that lists the component and {what}"
    )


def _spell_needs(left_out: LeftOut) -> str:
    return listed([f"the {noun} '{name}'" for noun, name in left_out.needs], quoted=False)


def _constants_lacked(of_one_side: Iterable[LeftOut | None]) -> set[str]:
    """The constants that no file given for a side declares and that its part of the variables
    which cannot be compared needs: each is told with its variable (:func:`_spell_needs`)."""
    return {
        name
        for left_out in of_one_side
        if left_out is not None
        for noun, name in left_out.needs
        if noun == "constant"
    }


def _counts_not_known(old: _Joined, new: _Joined, variables: _Variables) -> str | None:
    """The side of which no file given says where this table stores its number of points, where the
    other side does say it: nothing where both do, and where neither does, which is every table of
    two component files delivered to a project that says it for them."""
    before, after = old.name in variables.was.uncounted, new.name in variables.now.uncounted
    if before == after:
        return None
    return "baseline" if before else "candidate"


def _report_uncounted(variables: _Variables, bag: DiagnosticBag, location: Location | None) -> None:
    """Say once, for each side, which tables both sides hold as storing no number of points where
    nothing given for that side says so.

    A project that stores the counts now is a ``changed-interface`` at each table, whatever it did
    before, and :func:`_counts_note` says what that one was held against. Where it stores none, two
    tables read alike, and that the convention was the same is what nobody said.
    """
    for side, other in (("baseline", "candidate"), ("candidate", "baseline")):
        names = [
            (old if side == "baseline" else new).name
            for old, new in variables.pairs
            if isinstance(old, ResolvedObject)
            and isinstance(new, ResolvedObject)
            and old.kind in COUNTED_KINDS
            and new.kind in COUNTED_KINDS
            and old.point_counts is new.point_counts is PointCounts.NONE
            and _counts_not_known(old, new, variables) == side
        ]
        if names:
            stores, held = (
                ("store their", "they store") if names[1:] else ("stores its", "it stores")
            )
            bag.add(
                "uncompared-point-counts",
                f"no file given for the {side} says where {listed(names)} {stores} number of "
                f"points, so whether that changed is not known; in the {other} {held} none",
                location,
            )


def _counts_note(
    old: Comparable,
    new: Comparable,
    changed: Sequence[ComparedField[Any]],
    variables: _Variables,
) -> list[tuple[str, Location | None]]:
    """What a table that stores its number of points somewhere else was held against, where that
    is what a description saying nothing means rather than what the side said, and what to give
    where the side stores them too."""
    side = _counts_not_known(old, new, variables)
    if side is None or not any(field.name == "point_counts" for field in changed):
        return []
    given = _a_project_file_for([side], variables, "states 'point_counts'")
    return [
        (
            f"no file given for the {side} says where it stores its number of points, and DDD "
            f"takes it to store none; if that is wrong, {given}",
            None,
        )
    ]


def _report_rename(
    old: _Named,
    new: _Named,
    bag: DiagnosticBag,
    location: Location | None,
    *,
    baseline_alone: bool,
) -> None:
    """One object, one member, or one variable no member speaks for, under another name."""
    bag.add(
        "renamed-read-object" if _is_read(old, baseline_alone=baseline_alone) else "renamed-object",
        f"'{old.name}' is now called '{new.name}'{_read_by(old, baseline_alone=baseline_alone)}; "
        f"every dataset, recording and script keyed by the old spelling needs migrating",
        location,
    )


def _report_reused_names(
    variables: _Variables, bag: DiagnosticBag, location: Location | None
) -> None:
    """Say ``reused-name`` of each name both deliveries use for two variables, in the order
    ``ddd list`` gives.

    A name is reused where the two variables under it are not each other's, and three things keep
    them apart: two ids that differ, which :func:`_pair` refuses; the baseline's having been
    paired, by its id, under another name; and the candidate's having been paired, by its id, with
    one the baseline called something else. In the last two the variable that states no id is the
    one nobody has to read, the pairing having settled it.

    Said at the path of each member the two variables both have, since that is the spelling a
    dataset is keyed by, and at the variable where they have none in common: a structure that took
    another's name with other members, and the two forms, of which one has no member at all.
    """
    was, now, called = variables.was, variables.now, variables.called
    taken = {after: before for before, after in called.items()}
    reused = [
        (name, path)
        for name in was.ids.keys() & now.ids.keys()
        if called.get(name) != name
        for path in (was.members(name).keys() & now.members(name).keys()) or {""}
    ]
    for name, path in sorted(reused, key=lambda one: index_order(one[0] + one[1])):
        # The failure that compiles, links, runs and reads the wrong storage: a dataset or a
        # recording keyed by this spelling binds to the new object as readily as to the old. The
        # notes follow the member where the other variable has one at this path, and name the
        # two variables where it has none.
        notes: list[tuple[str, Location | None]] = []
        if name in called:
            there = path if path in now.members(called[name]) else ""
            notes.append((f"'{name}{there}' is now called '{called[name]}{there}'", None))
        if name in taken:
            there = path if path in was.members(taken[name]) else ""
            notes.append(
                (f"the object now under it is the baseline's '{taken[name]}{there}'", None)
            )
        bag.add(
            "reused-name",
            f"'{name}{path}' now names a different object; a calibration dataset or a recording "
            f"keyed by that spelling will bind to it",
            location,
            notes=notes,
        )


def _report_addition(
    new: _Named, candidate: DataDictionary, bag: DiagnosticBag, location: Location | None
) -> None:
    """One object, one member, or one variable no member speaks for, that the candidate
    introduces."""
    bag.add(
        "added-object",
        f"'{new.name}' is new in {candidate.name} "
        f"({new.kind.value}, produced by {new.owner or 'nobody'})",
        location,
    )


_FORMAT_SPELLING_DIMENSIONS = 4
"""The first dictionary format that records how a dimension is spelled.

An object, an instance and a leaf say it themselves, carrying ``dimensions`` beside ``shape``
or not. A member of a structure carries its dimensions and nothing beside them, so whether its
dictionary recorded spellings at all is said by the document, through its ``format``.
"""

type _Dimension = tuple[int | float | str | None, int | float | None]
"""One dimension as a layout holds it: its spelling and the size it gives.

A constant's size is the value the dictionary's ``constants`` give it, and nothing where they
declare none, which only a dump written past ``unknown-constant``, or edited by hand, holds.
Against a baseline that records no spellings both halves are the size, so that only the size
can differ.
"""

_NO_MEMBERS = 0
"""The id of the layout holding no members, given to every structure the dictionary does not
lay out (see :class:`_Layouts`)."""


class _Held(NamedTuple):
    """One member as the layout of its structure holds it: what decides where those after it are.

    ``holds`` is ``None`` for a member holding a value, whose datatype, width in bits and
    dimensions are its leaf's, compared there and told there as the leaf's changed interface;
    the id :class:`_Layouts` gave the layout of the structure a nested member is, so that the
    structure's name drops out; or the name of an external type, the one thing DDD knows of
    storage it cannot see into. ``shape`` is the dimensions of a nested or an external member,
    which no leaf carries, and ``header`` is the header defining an external type, which the
    generated header includes: a member of the same type from another header is another
    definition to a reader compiled against the first.
    """

    name: str
    holds: int | str | None
    shape: tuple[_Dimension, ...] = ()
    header: str | None = None


type _Layout = tuple[_Held, ...]
"""The members of one structure, in the order the compiler lays them out."""


class _Layouts:
    """The layout of every structure of both sides of one comparison, each one held once.

    A structured variable is read by a reader that may be a binary compiled against the
    baseline's headers, and such a reader takes each member out of the offset that header gave
    it. Every leaf of a variable can compare identical to the byte while those offsets moved: a
    member inserted ahead of the others, or removed, or reordered, a nested structure that grew
    or was rearranged, a nested array that changed size, an external member of another type or
    shape - and, in an array of structures, a member added at the end, which moves every element
    after the first. What a leaf cannot say is said here, once, at the variable whose members a
    reader of the baseline finds somewhere else.

    Each layout gets one id, shared by both sides, and a structure nested in another is held by
    the id of its layout rather than by its name. So two variables compare by one integer each,
    a nested structure renamed with its members kept is the same layout, and nothing is expanded,
    which a structure nesting another twice at each of its levels would make exponential. A
    structure is laid out on its first need, after every structure it nests, so the order the
    dictionary lists them in decides nothing: DDD's own dumps list a structure after the ones it
    nests, and a dictionary edited by hand, or written by another tool, need not. A member naming
    a structure no entry declares holds no members, since the document says nothing of what it
    holds, and so does the member that closes a cycle, which a dump written under ``--force``
    lists although no variable's layout can hold one; so does the structure of a variable that
    its dictionary, edited by hand, does not list at all.
    """

    def __init__(self, baseline: DataDictionary, candidate: DataDictionary) -> None:
        self._ids: dict[_Layout, int] = {(): _NO_MEMBERS}
        self.layouts: dict[int, _Layout] = {_NO_MEMBERS: ()}
        spelled = min(baseline.format, candidate.format) >= _FORMAT_SPELLING_DIMENSIONS
        self.was = self._lay_out(baseline, spelled=spelled)
        self.now = self._lay_out(candidate, spelled=spelled)

    def _lay_out(self, dictionary: DataDictionary, *, spelled: bool) -> dict[str, int]:
        """The id of every structure of one side, by name, each laid out on its first need.

        A depth first walk in name order, as the analysis orders the structures it dumps
        (``_ordered_structures``), and with a stack of its own rather than by recursion for the
        reason it gives: a dictionary lists every structure declared, one nested deeper than the
        analysis reads included. The walk carries the names it is still following and does not
        follow one of them a second time, so the member closing a cycle finds nothing laid out.
        """
        sizes = {constant.name: constant.value for constant in dictionary.constants}
        declared = {structure.name: structure for structure in dictionary.types}
        laid: dict[str, int] = {}
        walking: set[str] = set()
        for start in sorted(declared):
            if start in laid:
                continue
            walking.add(start)
            stack = [(start, iter(declared[start].members))]
            while stack:
                name, pending = stack[-1]
                member = next(pending, None)
                if member is None:
                    stack.pop()
                    walking.discard(name)
                    layout = tuple(
                        _held(held, laid, sizes, spelled=spelled) for held in declared[name].members
                    )
                    laid[name] = self._ids.setdefault(layout, len(self._ids))
                    self.layouts[laid[name]] = layout
                    continue
                nested = member.type
                if (
                    nested is not None
                    and nested in declared
                    and nested not in laid
                    and nested not in walking
                ):
                    walking.add(nested)
                    stack.append((nested, iter(declared[nested].members)))
        return laid

    def moved(self, old: ResolvedInstance, new: ResolvedInstance) -> str | None:
        """Where the layout of a variable parts from its baseline's, or nothing when it holds.

        A member added after every member of the structure of a single variable moves nothing a
        reader of the baseline reads, which is the one change of a layout that leaves it whole:
        the member is the addition of its leaves, if it has any, and no more. Added to the
        structure of an array, it moves every element after the first, and added to a structure
        nested in another it moves what follows, so neither is an addition alone.
        """
        was, now = self.was.get(old.type, _NO_MEMBERS), self.now.get(new.type, _NO_MEMBERS)
        before, after = self.layouts[was], self.layouts[now]
        if was == now or (not old.shape and after[: len(before)] == before):
            return None
        return _where_layouts_part(before, after, self.layouts, new.type)


def _held(
    member: ResolvedMember,
    laid: Mapping[str, int],
    sizes: Mapping[str, int | float],
    *,
    spelled: bool,
) -> _Held:
    """One member as its structure's layout holds it, against the structures laid out already:
    every one it nests, but the one closing a cycle."""
    holds: int | str
    if member.external is not None:
        holds = member.external
    elif member.type is not None:
        holds = laid.get(member.type, _NO_MEMBERS)
    else:
        return _Held(member.name, None)
    shape: tuple[_Dimension, ...] = tuple(
        (spelling, sizes.get(spelling) if isinstance(spelling, str) else spelling)
        for spelling in member.dimensions
    )
    if not spelled:
        shape = tuple((size, size) for _, size in shape)
    return _Held(member.name, holds, shape, member.header)


def _where_layouts_part(
    before: _Layout, after: _Layout, layouts: Mapping[int, _Layout], at: str
) -> str:
    """Where two layouts that differ first part, as a finding spells it, candidate first.

    The members of the structure they part in, where those differ in name or in order, and
    otherwise the first member they part at - followed down into a structure nested on both
    sides at one shape, where the difference is inside it. ``at`` names the structure the walk
    is in, from the candidate's structure down: ``Rec_t``, then ``Rec_t.inner``.
    """
    while _names(before) == _names(after):
        old, new = next(pair for pair in zip(before, after, strict=True) if pair[0] != pair[1])
        at = f"{at}.{old.name}"
        if isinstance(old.holds, int) and isinstance(new.holds, int) and old.shape == new.shape:
            before, after = layouts[old.holds], layouts[new.holds]
            continue
        return f"member {at}: {_spell_held(new)} != {_spell_held(old)}"
    return f"members of {at}: {_spell_names(after)} != {_spell_names(before)}"


def _names(layout: _Layout) -> tuple[str, ...]:
    return tuple(held.name for held in layout)


def _spell_names(layout: _Layout) -> str:
    return ", ".join(_names(layout)) or "none"


def _spell_held(held: _Held) -> str:
    """``value``, ``structure[3]`` or ``Ha_t[4] from ha.h``: what a member holds, its shape, header.

    A dimension a constant names is spelled with the size it gives, ``N=3``, because the
    spelling alone would read the same on both sides of a size that changed behind it.
    """
    if held.holds is None:
        return "value"
    what = "structure" if isinstance(held.holds, int) else held.holds
    spelled = what + format_shape(
        tuple(
            f"{spelling}={size}" if isinstance(spelling, str) else f"{spelling}"
            for spelling, size in held.shape
        )
    )
    return spelled if held.header is None else f"{spelled} from {held.header}"


_MOST_CANDIDATES = 8
"""How many additions one bucket may hold before :func:`_lost_identity_note` gives up on it.

The note names a candidate only when exactly one addition is identical to the removal, so a
bucket - whose entries already agree on every hashable field the note compares - holding a
crowd of them was almost never going to produce one. What the bound actually buys is the
guarantee the key alone cannot give: whatever a delivery does, the work per removal is
bounded, so the note can no longer cost more than the comparison it annotates. Small enough
that a bucket at the limit is a handful of comparisons, large enough that the couple of
plausible candidates a real rename produces are all still weighed.
"""


def _hashable(value: object) -> object:
    """A compared value as something a dict key can hold, without changing what equals what.

    Every value a field table yields is hashable except the conversion, which
    :func:`~ddd.models.conversion.conversion_identity` renders as a dumped mapping for
    everything but an enum. Turned into its sorted items rather than into text, because the
    key has to agree with ``!=`` exactly: ``{"factor": 1}`` and ``{"factor": 1.0}`` are one
    conversion, and any spelling that told them apart would file a removal and its candidate
    in different buckets and lose the note with nothing said.
    """
    if isinstance(value, dict):
        return tuple(sorted(value.items()))
    return value


def _bucket_key(entry: Comparable, *, of_a_leaf: bool) -> tuple[object, ...]:
    """Everything hashable :func:`_lost_identity_note` compares, as one key.

    Read out of the field tables themselves rather than listed again, so that a field added to
    a table is in the key the day it is added - a key that had fallen behind its table would
    not fail anything, it would quietly stop offering notes that are still earned.

    The *deferred* interface table is the one to key on: it compares a dimension by its value
    where the other compares the (spelling, value) pair, and which of the two a pair gets
    depends on whether both sides record spellings. Equal pairs imply equal values, so the
    value is the half that is necessary under either table, and keying on the pair would
    separate a format 3 baseline from the candidate it is deferring to.

    ``references`` is not in either table - a referent is not a property of the entry alone,
    which is why the note compares it through :func:`_compare_references` - but the *names* of
    the reference fields are, and two entries whose keys differ can never be the same object.

    ``of_a_leaf`` is asked rather than read off the entry because it is the *removal* that
    decides which table the note runs (a leaf is compared without the fields it carries only
    because its variable does), and an addition has to be filed under both readings so that a
    removal of either sort finds it.
    """
    interface = _DEFERRED_LEAF_INTERFACE_FIELDS if of_a_leaf else _DEFERRED_INTERFACE_FIELDS
    storage = _LEAF_STORAGE_FIELDS if of_a_leaf else _STORAGE_FIELDS
    return (
        of_a_leaf,
        *(_hashable(field.value(entry)) for field in (*interface, *storage)),
        tuple(sorted(entry.references)),
    )


def _by_discriminators(added: Sequence[_Named]) -> dict[tuple[object, ...], list[Comparable]]:
    """The additions grouped by everything hashable a candidate must agree on.

    :func:`_lost_identity_note` asks of every removal which additions are identical to it, and
    answering that by walking every addition for every removal is quadratic - each step running
    two field tables and a referent comparison. Grouping on three cheap fields was a filter and
    not a complexity fix: a naming-convention sweep over a project that has no ids yet, which is
    the migration ``--renames`` exists for, renames every object at once and puts every
    measurement of one datatype in one bucket. 5 300 objects took ten seconds and 53 000 took
    longer than anybody waits.

    Keying on the whole of what is comparable without resolving a referent leaves a bucket
    holding genuine candidates, and :data:`_MOST_CANDIDATES` bounds what is left. Each addition
    is filed twice, once under each reading of the tables, because whether the member fields
    count is the removal's question and not the addition's. A structured variable with no leaf,
    and one left out, have no interface to be identical on, and are offered to nobody.
    """
    buckets: dict[tuple[object, ...], list[Comparable]] = {}
    for new in added:
        if isinstance(new, _WITHOUT_A_LEAF):
            continue
        for of_a_leaf in (False, True):
            buckets.setdefault(_bucket_key(new, of_a_leaf=of_a_leaf), []).append(new)
    return buckets


def _lost_identity_note(
    old: Comparable, candidates: Sequence[Comparable], variables: _Variables
) -> list[tuple[str, Location | None]]:
    """A note naming an addition identical to this removal, if there is exactly one.

    It asserts nothing and pairs nothing - the two really may be different objects. What it
    catches is the case no check can: an id edited by hand or mangled by a merge, after which
    the object is two unrelated objects again and every finding about it is technically true
    and completely unhelpful. Exactly one candidate, because naming several would be a guess
    dressed as a list.

    Referents are compared too, through :func:`_compare_references` rather than the fields
    table: ``references`` left that table (see its comment above) because a referent is not a
    property of the entry alone, and the same reasoning applies here - a curve over axis A and
    one over axis B would otherwise read as identical. Asking the pairing rather than the
    written names keeps this correct whether or not either side has adopted ids yet, exactly
    like the comparison it borrows it from.

    A same-named candidate is excluded too. A removal and an addition share a name only where the
    name passed to another variable, and there it never changed at all, so there is no rename to
    hypothesise: ``reused-name`` already says exactly what happened, and this note would only
    contradict it right beside the highest-severity finding the whole feature produces.

    A crowded bucket is given up on rather than worked through: see :data:`_MOST_CANDIDATES`.
    """
    if len(candidates) > _MOST_CANDIDATES:
        return []
    same = [
        new
        for new in candidates
        if new.name != old.name
        and not differing(_interface_fields(old, new), old, new)
        and not differing(_storage_fields(old), old, new)
        and _compare_references(old, new, variables) is None
    ]
    if len(same) != 1:
        return []
    return [
        (
            f"'{same[0].name}' was added with an identical interface; if that was a rename, "
            f"the id did not travel with it",
            None,
        )
    ]


def _report_removal(
    old: _Named,
    bag: DiagnosticBag,
    location: Location | None,
    candidates: Mapping[tuple[object, ...], Sequence[Comparable]],
    variables: _Variables,
    *,
    baseline_alone: bool,
) -> None:
    # What a structured variable might have been renamed to is told by its interface, which a
    # leaf and an object have and a variable does not: it has no lost identity to point at. Nor
    # has a variable left out, whose interface nobody was shown.
    if isinstance(old, _WITHOUT_A_LEAF):
        notes: list[tuple[str, Location | None]] = []
    else:
        bucket = candidates.get(_bucket_key(old, of_a_leaf=isinstance(old, ResolvedLeaf)), ())
        notes = _lost_identity_note(old, bucket, variables)
    if _readers_not_known(old, baseline_alone=baseline_alone):
        bag.add(
            "removed-object", f"'{old.name}' is gone; {_READERS_NOT_KNOWN}", location, notes=notes
        )
    elif baseline_alone and old.owner is None:
        # What a side read alone does not produce is an input, and its readers are the components
        # it lists: they stop reading something, which harms nobody downstream.
        stop = "components stop" if old.consumers[1:] else "component stops"
        bag.add(
            "removed-input",
            f"'{old.name}' is no longer read by {', '.join(old.consumers)}; the {stop} reading "
            f"it, which harms nobody",
            location,
            notes=notes,
        )
    elif old.consumers:
        bag.add(
            "removed-object",
            f"'{old.name}' is gone, but was read by {', '.join(old.consumers)}",
            location,
            notes=notes,
        )
    else:
        bag.add(
            "removed-unused-object",
            f"'{old.name}' is gone; no component read it, but a calibration dataset or an "
            f"external tool still might",
            location,
            notes=notes,
        )


def _compare_references(old: Comparable, new: Comparable, variables: _Variables) -> str | None:
    """How the referents differ, or nothing when they are the same objects.

    Compared as the objects the names stand for (:meth:`_Variables.same`), so that renaming one
    axis reports the axis and not every curve and map over it: a reference that follows a rename
    is the same reference. And one that stays behind while its name passes to another object is
    another reference, however it is spelled.
    """
    if old.references.keys() != new.references.keys():
        return _describe_reference_change(old, new, variables)
    for field, before in old.references.items():
        if not variables.same(before, new.references[field]):
            return _describe_reference_change(old, new, variables)
    return None


def _describe_reference_change(old: Comparable, new: Comparable, variables: _Variables) -> str:
    """Phrase how the referents differ.

    A field whose written name is unchanged but whose referent is not - a name freed by a
    rename and claimed by something else in the same delivery - says so explicitly, rather than
    printing that one name on both sides of ``!=``. That would read as nothing having changed,
    which is exactly backwards: it is the line telling the reader their object is now silently
    bound to the wrong one, in the one check this whole feature exists to get right.
    """
    if old.references.keys() != new.references.keys():
        return (
            f"references: {describe_references(new.references)} != "
            f"{describe_references(old.references)}"
        )
    news: list[str] = []
    olds: list[str] = []
    for field in sorted(old.references):
        before, after = old.references[field], new.references[field]
        if before == after and not variables.same(before, after):
            news.append(f"{field}={after} (now names a different object)")
        else:
            news.append(f"{field}={after}")
        olds.append(f"{field}={before}")
    return f"references: {', '.join(news)} != {', '.join(olds)}"


def _volatile_read(
    old: Comparable | ResolvedInstance,
    new: Comparable | ResolvedInstance,
    storage: list[ComparedField[Any]],
    *,
    baseline_alone: bool,
) -> tuple[list[ComparedField[Any]], list[ComparedField[Any]]]:
    """Split ``volatile`` turned on out of the storage differences, when somebody reads it.

    A reader may be a binary compiled against the previous headers, and one that never saw the
    qualifier now reaches the object through an lvalue that has it, which C leaves undefined.
    That is the interface of the object and not its storage, said under ``changed-interface``
    and not a second time under ``changed-storage``. Turned off it is only storage, as it is
    for an object nobody reads. Returns the fields to say as interface and the storage left.
    """
    if not new.volatile or not _is_read(old, baseline_alone=baseline_alone):
        return [], storage
    return (
        [field for field in storage if field.name == "volatile"],
        [field for field in storage if field.name != "volatile"],
    )


def _compare_object(
    old: Comparable,
    new: Comparable,
    bag: DiagnosticBag,
    location: Location | None,
    variables: _Variables,
    *,
    baseline_alone: bool,
    candidate_alone: bool,
    candidate_analysed: bool,
    variable_changed: bool,
) -> None:
    interface = differing(_interface_fields(old, new), old, new)
    references = _compare_references(old, new, variables)
    producer_shown = _producer_shown(old, new, variables, baseline_alone=baseline_alone)
    volatile, storage = _volatile_read(
        old,
        new,
        _storage_changes(_storage_fields(old), old, new, producer_shown=producer_shown),
        baseline_alone=baseline_alone,
    )
    if interface or references or volatile:
        spelled = spell_out([*interface, *volatile], old, new) if interface or volatile else ""
        both = ", ".join(part for part in (spelled, references or "") if part)
        bag.add(
            "changed-interface",
            f"'{old.name}' is not the same object any more ({both})"
            f"{_read_by(old, baseline_alone=baseline_alone)}",
            location,
            notes=_counts_note(old, new, interface, variables),
        )

    if storage:
        bag.add(
            "changed-storage",
            f"'{old.name}': {spell_out(storage, old, new)}",
            location,
        )

    # Limits are the one field where the direction decides, and which direction is the
    # dangerous one depends on which way the data flows. Calibration data flows into the
    # software: a wider range still accepts every value the baseline allowed, a narrower one
    # can invalidate data that was calibrated. A measurement somebody reads flows out of it,
    # and its limits are what the producer states for those readers - a table indexed by the
    # value, a clamp sized for it - so there it is the wider range that can break
    # them, and a narrower one only hands them values inside what they were written for.
    # An id carries one severity, so the grade that depends on the object is carried by the
    # id: ``widened-limits``, ``narrowed-read-limits`` and ``narrowed-limits``. A measurement
    # nobody reads has no reader to promise anything to and is graded like calibration data.
    # When the interface already changed - references included - a different range is a
    # consequence of it - reporting both would bury the cause under its own symptom. What a
    # member's variable states - its kind, whether it is local, its type, its shape and where
    # its members lie - is compared at the variable rather than in its leaf's interface, and
    # holds the limits of its members back as an object's own interface does.
    #
    # Weighed with the tolerance the analysis weighs a derived limit with, because most
    # limits are derived and deriving one goes through a float: a baseline archived before
    # the derived ends were rounded carries 3276.7000000000003 where a candidate that states
    # the limits its datatype implies writes 3276.7, and an exact comparison called that a
    # narrowing of 3e-13 on every rescaled object of every old delivery. The tolerance is also
    # taken, as the analysis takes it, of the larger of the two terms the conversion adds up to an
    # end, a stated end included, and of the larger of the two sides' terms: a ``uint16`` under
    # factor 0.1 and offset -6553.499 computes a top of 0.0010000000002037268, and a candidate
    # stating the 0.001 that conversion means is not narrowing it. One spelling of the
    # tolerance keeps this check and ``limits-out-of-range`` agreeing about which two computed
    # numbers are the same number; that check holds an integer's raw end exactly, the identity
    # computing nothing.
    low = max(
        largest_term(old.conversion, old.limits.min), largest_term(new.conversion, new.limits.min)
    )
    high = max(
        largest_term(old.conversion, old.limits.max), largest_term(new.conversion, new.limits.max)
    )
    narrowed = is_above(new.limits.min, old.limits.min, scale=low) or is_below(
        new.limits.max, old.limits.max, scale=high
    )
    widened = is_below(new.limits.min, old.limits.min, scale=low) or is_above(
        new.limits.max, old.limits.max, scale=high
    )
    held = bool(interface) or references is not None or variable_changed
    if (narrowed or widened) and not held:
        # Graded by the kind the candidate states, which is the baseline's too wherever a grade
        # is given, a changed kind holding the limits back: the plain object's in its own
        # interface, a member's in its variable's.
        was_read = new.kind is ObjectKind.MEASUREMENT and _is_read(
            old, baseline_alone=baseline_alone
        )
        change = (
            f"[{format_number(old.limits.min)}, {format_number(old.limits.max)}] to "
            f"[{format_number(new.limits.min)}, {format_number(new.limits.max)}]"
        )
        readers = _read_by(old, baseline_alone=baseline_alone)
        if was_read and widened:
            bag.add(
                "widened-limits", f"'{old.name}': limits widened from {change}{readers}", location
            )
        elif was_read:
            bag.add(
                "narrowed-read-limits",
                f"'{old.name}': limits tightened from {change}{readers}",
                location,
            )
        elif narrowed:
            bag.add("narrowed-limits", f"'{old.name}': limits tightened from {change}", location)

    if not isinstance(old, ResolvedLeaf):
        # A member has no producer and no condition of its own: both are the variable's, and
        # are compared there once rather than repeated under every member's path.
        _compare_declaration(
            old,
            new,
            bag,
            location,
            variables,
            baseline_alone=baseline_alone,
            candidate_alone=candidate_alone,
            candidate_analysed=candidate_analysed,
        )

    # Compared as it will actually be rather than as it was written: a baseline that
    # simply omits the block is not asking for the object to be dropped from the a2l.
    entry = _a2l_difference(
        old, new, _a2l_of_the_producer(old, new, variables) if producer_shown else ()
    )
    if entry:
        bag.add("changed-a2l", f"'{old.name}': the a2l entry changed ({entry})", location)


def _compare_declaration(
    old: _Joined,
    new: _Joined,
    bag: DiagnosticBag,
    location: Location | None,
    variables: _Variables,
    *,
    baseline_alone: bool,
    candidate_alone: bool,
    candidate_analysed: bool,
) -> None:
    """Who produces the thing, and under which condition: two findings of their own.

    Graded apart from the interface and the storage - ``changed-owner`` and the condition's
    two ids - and phrased by hand, which is why none is a table entry. Shared between a plain
    object and a structured variable because a structure's members carry the producer and the
    condition of the variable and have nothing to add to either.

    A condition that narrows what somebody reads is ``narrowed-condition``, an error, and any
    other change of one is ``changed-condition``, a warning: an id carries one severity, so
    the grade that depends on the readers is carried by the id. An output of a component read
    alone is one somebody reads (:func:`_readers_not_known`), and the condition of an input of one
    is the reader's own (:func:`_condition_change`).

    A producer that went while somebody still reads the object is not a change of owner: it is
    ``missing-producer``, the id ``ddd check`` gives the same fault, with its one severity and
    under the run's own ``-W``, said in place of ``changed-owner`` because it is the one fact. A
    dictionary dumped from a project that failed holds such an object and nothing in this run
    analysed it; a candidate analysed in this run has it said by the analysis, which is why it
    is not said twice, and a relaxed check is silent on both paths. The one exception is the
    floor of ``--standalone``: it silences ``missing-producer`` for what a component read alone
    was never shown, which is not a producer the baseline had, so where the policy says the
    check is silenced by the floor alone (:attr:`~ddd.diagnostics.SeverityPolicy.floored`) the
    comparison says it, as an error the floor does not reach - the grade an output gone from a
    component read alone has - and a project's own ``-W missing-producer=ignore`` still
    silences it. An object with no producer on both sides is no change at all - the only thing
    a component dumped on its own holds of every input - and the dictionary cannot say which of
    the two a dump is. Nor is a producer that the project shows of what a component read alone
    only reads (:func:`_producer_shown`).
    """
    if old.owner != new.owner:
        if new.owner is None and new.consumers:
            floored = "missing-producer" in bag.policy.floored
            if floored or not candidate_analysed:
                bag.add(
                    "missing-producer",
                    f"'{old.name}' is read by {', '.join(new.consumers)} and nothing in the "
                    f"candidate produces it any more; {old.owner} produced it in the baseline",
                    location,
                    # An error whatever the floor says: it silences what a component read alone
                    # was never shown, and this is a producer the baseline had.
                    severity=Severity.ERROR if floored else None,
                )
        elif not _producer_shown(old, new, variables, baseline_alone=baseline_alone):
            bag.add(
                "changed-owner",
                f"'{old.name}' is now produced by {new.owner or 'nobody'} "
                f"instead of {old.owner or 'nobody'}",
                location,
            )

    if not same_condition(old.condition, new.condition):
        check, consequence = _condition_change(
            old, new, baseline_alone=baseline_alone, candidate_alone=candidate_alone
        )
        bag.add(
            check,
            f"'{old.name}': condition {describe_condition(old.condition)} became "
            f"{describe_condition(new.condition)}, so {consequence}",
            location,
        )


def _compare_structured(
    baseline: DataDictionary,
    candidate: DataDictionary,
    variables: _Variables,
    bag: DiagnosticBag,
    location: Location | None,
    *,
    baseline_alone: bool,
    candidate_alone: bool,
    candidate_analysed: bool,
) -> set[str]:
    """Compare the variables that are structured on a side, as the variables they are.

    A structured variable compared only through its members lets three things fall between them.

    What no member carries at all: the ``type``. Renaming ``Sensor_t`` to ``Sensor2_t`` with
    the members untouched changes what every consumer's header declares - ``extern Sensor2_t
    Inlet`` - which the in-project table already calls ``definition-mismatch``, while every
    leaf compares clean to the byte.

    What no member can say: where the members are. That is the variable's layout, and
    :class:`_Layouts` reads it out of the dictionary's ``types``; a layout that moved is said
    in the same finding as the type, once, at the variable whose readers find their members
    somewhere else - not at the structure, because whether an edit of a structure moved
    anything is the variable's question: a member added at its end moves every element after
    the first of an array of it and nothing of a single one. A structure in no variable's
    layout has no reader to move anything for.

    What every member carries because the variable does: ``volatile``, ``section``,
    ``raster``, the producer and the condition. One flip of the variable's ``volatile`` was
    one ``changed-storage`` per member, three lines for a three member structure and one per
    element of an array of them, each naming a member for an edit that is on the variable.
    They are compared here once and left out of the leaf tables.

    A variable that is a plain object on the other side has no member there to be compared
    through, and is compared here too, on what the two forms both state
    (:data:`_FORM_INTERFACE_FIELDS`). What one of them states and the other leaves to its
    members - limits, an initial value, an entry in the a2l - has nothing to be held against.

    What a variable is called, and whether it went or arrived, is no question of this function:
    :class:`_Variables` says who speaks for it. What comes back is the variables, by their
    baseline names, whose interface the comparison said changed - kind, locality, type, shape
    or layout - which a member's limits are held back beside, as a plain object's are beside its
    own interface.
    """
    layouts = _Layouts(baseline, candidate)
    changed: set[str] = set()
    for old, new in variables.matched:
        interface: list[ComparedField[Any]]
        moved: str | None = None
        if isinstance(old, ResolvedInstance) and isinstance(new, ResolvedInstance):
            interface = differing(_instance_interface_fields(old, new), old, new)
            moved = layouts.moved(old, new)
        elif isinstance(old, ResolvedInstance) or isinstance(new, ResolvedInstance):
            interface = differing(_form_interface_fields(old, new), old, new)
        else:
            continue
        if interface or moved is not None:
            changed.add(old.name)
        producer_shown = _producer_shown(old, new, variables, baseline_alone=baseline_alone)
        volatile, storage = _volatile_read(
            old,
            new,
            _storage_changes(_INSTANCE_STORAGE_FIELDS, old, new, producer_shown=producer_shown),
            baseline_alone=baseline_alone,
        )
        if interface or volatile or moved is not None:
            readers = _read_by(old, baseline_alone=baseline_alone)
            spelled = spell_out([*interface, *volatile], old, new) if interface or volatile else ""
            both = ", ".join(part for part in (spelled, moved or "") if part)
            bag.add(
                "changed-interface",
                f"'{old.name}' is not the same object any more ({both}){readers}",
                location,
            )

        if storage:
            bag.add(
                "changed-storage",
                f"'{old.name}': {spell_out(storage, old, new)}",
                location,
            )

        _compare_declaration(
            old,
            new,
            bag,
            location,
            variables,
            baseline_alone=baseline_alone,
            candidate_alone=candidate_alone,
            candidate_analysed=candidate_analysed,
        )
    return changed


def _constant_value(constant: ConstantDeclaration) -> str:
    """The value as the outputs carry it: ``2`` for a whole number, ``2.0`` for a fractional one.

    The number alone is not the value. A macro that expands to ``2.0`` where it expanded to ``2``
    is no operand of an ``#if``, no index and no divisor of an integer division, and ``-0.0`` has
    a sign that ``0.0`` has not, while python calls the two numbers of either pair equal. How the
    description spelled the number is lost by the time it is one: ``2.00`` is ``2.0`` here, as it
    is in the header.
    """
    return str(constant.value)


_CONSTANT_FIELDS: tuple[ComparedField[ConstantDeclaration], ...] = (
    ComparedField("value", _constant_value, _constant_value),
)
"""What a constant is compared on: its value, which is the whole of what it states to a reader.

The description is a note for a human and reaches no output a reader is compiled against.
"""

_RASTER_FIELDS: tuple[ComparedField[ResolvedRaster], ...] = (
    ComparedField("event", lambda r: r.event, lambda r: str(r.event)),
    ComparedField(
        "cycle",
        lambda r: r.cycle_ns,
        lambda r: "none" if r.cycle is None else f"'{r.cycle}'",
    ),
)
"""What a raster is compared on: the event number and the period.

The period is compared as the nanoseconds it resolves to, so ``10ms`` respelled ``0.01s`` is no
change, and spelled as the project wrote it. The description is the long name of the ``EVENT``
and a note for a human.
"""


def _compare_constants(
    baseline: DataDictionary,
    candidate: DataDictionary,
    bag: DiagnosticBag,
    location: Location | None,
    variables: _Variables,
) -> None:
    """Compare the constants as entries, by name, at the constant.

    A constant reaches every reader as a macro of the generated header and the a2l as a
    ``SYSTEM_CONSTANT``, whether or not an object is dimensioned by it, so a constant that
    changed is a changed interface where its readers are not shown. An object it dimensions
    says its own shape at the object, and neither fact stands for the other: the macro is one,
    the size another.

    A constant gone is its own id, an error, because a reader that uses the macro no longer
    builds; a constant that arrived is information, as an object that arrived is. One that a side
    lacks for a variable that cannot be compared is neither, and is told with the variable
    (:func:`_constants_lacked`): it may be there in a file the run was not shown, as where a
    component declared it itself and has it from a shared file now. Where a variable that is new,
    or gone, is all that names it, what is said of that one names no constant, and it is told here.

    A dictionary of format 3 or older recorded no constants, so against one every constant of
    the candidate would arrive and none could have changed: nothing is compared, as shapes are
    compared by value alone against such a baseline.
    """
    if min(baseline.format, candidate.format) < _FORMAT_SPELLING_DIMENSIONS:
        return
    was = {constant.name: constant for constant in baseline.constants}
    now = {constant.name: constant for constant in candidate.constants}
    for name in sorted(was.keys() & now.keys()):
        changed = differing(_CONSTANT_FIELDS, was[name], now[name])
        if changed:
            bag.add(
                "changed-interface",
                f"constant '{name}' is not the same any more "
                f"({spell_out(changed, was[name], now[name])})",
                location,
            )
    for name in sorted(
        was.keys() - now.keys() - _constants_lacked(one.now for one in variables.uncompared)
    ):
        bag.add(
            "removed-constant",
            f"constant '{name}' is gone; a reader that uses it no longer builds",
            location,
        )
    for name in sorted(
        now.keys() - was.keys() - _constants_lacked(one.was for one in variables.uncompared)
    ):
        bag.add(
            "added-constant",
            f"constant '{name}' is new in {candidate.name} ({_constant_value(now[name])})",
            location,
        )


def _compare_rasters(
    baseline: DataDictionary,
    candidate: DataDictionary,
    bag: DiagnosticBag,
    location: Location | None,
) -> None:
    """Compare the rasters as entries, by name, at the raster.

    The event is what the ``IF_DATA`` of every object that names the raster carries, and the
    cycle is how often the event fires: both are which event a measuring tool receives a value
    in, which is what ``changed-storage`` says of an object's raster.

    A raster that came or went is not said here. An object that names it says its own change
    of raster, and a raster nothing names reaches no output.
    """
    was = {raster.raster: raster for raster in baseline.rasters}
    now = {raster.raster: raster for raster in candidate.rasters}
    for name in sorted(was.keys() & now.keys()):
        changed = differing(_RASTER_FIELDS, was[name], now[name])
        if changed:
            bag.add(
                "changed-storage",
                f"raster '{name}' is not the same any more "
                f"({spell_out(changed, was[name], now[name])})",
                location,
            )


def _condition_change(
    old: _Joined, new: _Joined, *, baseline_alone: bool, candidate_alone: bool
) -> tuple[str, str]:
    """The check the change of a condition is, and what the change costs, which depends on its
    direction and on whose condition it is.

    Wrapping an object that was always there is the damaging direction and has to say so:
    every build where the new condition is false loses the object and a calibration dataset
    loses the label. The message used to describe every direction as a widening, which read
    as reassurance exactly when it was least warranted. Where somebody reads the object, the
    readers are named, because their builds are the ones that no longer link, and an output of
    a component read alone says they are not known.

    A component read alone holds no producer of what it reads, so the condition recorded on an
    input of it is the one the component reads the object under, and says nothing of where the
    object is. Added, the component reads less, as one that dropped the input does; replaced or
    dropped, it may read the object in a build where it did not. That takes both sides read
    alone, neither producing the object and one component reading it in each: a producer puts its
    own condition there, and a project defines every object it holds, one that nobody in it
    produces too, under the condition of its first declaration, which another component may have
    stated. Either way the condition recorded says where the object is, and a reader does look
    for one that is not there. The reader is named where it is the same one: the first may have
    dropped the input and another taken it up, or may go by another name now.
    """
    if (
        baseline_alone
        and candidate_alone
        and old.owner is None
        and new.owner is None
        and len(old.consumers) == len(new.consumers) == 1
    ):
        reader = old.consumers[0] if old.consumers == new.consumers else "its reader"
        if old.condition is None:
            return "removed-input", (
                f"{reader} no longer reads it in a build where that condition is false, which "
                f"harms nobody"
            )
        if new.condition is None:
            return "changed-condition", f"{reader} now reads it in every build"
        return "changed-condition", f"the builds {reader} reads it in have changed"
    if new.condition is None:
        return "changed-condition", "it is now present in every build"
    if _readers_not_known(old, baseline_alone=baseline_alone):
        check, readers = "narrowed-condition", f"; {_READERS_NOT_KNOWN}"
    elif old.consumers:
        check = "narrowed-condition"
        readers = f"; read by {', '.join(old.consumers)}, whose builds do not link there"
    else:
        check, readers = "changed-condition", ""
    if old.condition is None:
        return check, f"it is now absent from every build where that condition is false{readers}"
    return check, f"the builds it is present in have changed{readers}"


_A2L_PROPERTIES = ("export", "format", "display_identifier")


def _a2l_before(old: Comparable, new: Comparable) -> tuple[bool, str | None, str | None]:
    """The baseline's a2l entry, read as the candidate's instance would have it.

    A display identifier a member above a leaf composes starts with the instance's own name,
    ``V.J.b`` or ``V[1].J.b``, so renaming an instance the id keeps changes the head of every
    leaf below it: the leaf's ``renamed-object`` told a second time, which is a consequence
    told beside its cause. Read with the new name at its head, the identifier differs only
    where something else changed it. A leaf's own stated identifier is one plain identifier
    with no instance name in it, which has no such head, and is compared as it stands.
    """
    exported, format_, shown = old.a2l.effective
    if (
        shown is not None
        and isinstance(old, ResolvedLeaf)
        and isinstance(new, ResolvedLeaf)
        and old.instance != new.instance
    ):
        rest = shown.removeprefix(old.instance)
        if rest != shown and rest[:1] in (".", "["):
            shown = new.instance + rest
    return exported, format_, shown


def _a2l_of_the_producer(
    old: Comparable, new: Comparable, variables: _Variables
) -> Collection[str]:
    """What of an a2l entry is no change where the baseline was read without the producer of the
    variable (:func:`_producer_shown`), since the component it shows did not decide it.

    The format and the name shown of a plain object are its producer's alone; those of a member are
    its type's, which both sides were given. Whether the a2l carries a variable is every
    component's to say, and one that asks for it is enough: where the baseline shows one that did,
    that no component does now is a change, and else what the others said is not known
    (:attr:`~ddd.unshown.Unshown.exports`). That one does now is no change whoever did: the
    dictionary has no word of one whose declaration did not resolve. A member goes with its
    variable, so its own ``export`` speaks for its type only while its variable's is the same.
    """
    decided = [] if isinstance(old, ResolvedLeaf) else ["format", "display_identifier"]
    before, after = (
        entry.instance if isinstance(entry, ResolvedLeaf) else entry.name for entry in (old, new)
    )
    carried = variables.now.carries(after)
    if variables.was.carries(before) is not carried and (
        carried or before in variables.was.unasked
    ):
        decided.append("export")
    return decided


def _a2l_difference(old: Comparable, new: Comparable, passing_over: Collection[str]) -> str:
    """Name only the a2l properties that actually differ, but for those of ``passing_over``;
    nothing where none does.

    Rendering the whole record on both sides made a change to one property read as a change
    to all of them: adding a display identifier reported ``export=true -> export=true,
    display_identifier='FiltGain'``, which invites the reader to go looking for what happened
    to ``export``.
    """
    # Named as they are written in the file, compared as they will act: an ``export`` that
    # went from unstated to ``true`` changed nothing and has no business in the message.
    # Weighed as :func:`_a2l_before` reads the baseline, and shown as the baseline wrote it.
    return ", ".join(
        f"{name}: {_a2l_value(was)} -> {_a2l_value(after)}"
        for name, was, before, after in zip(
            _A2L_PROPERTIES,
            old.a2l.effective,
            _a2l_before(old, new),
            new.a2l.effective,
            strict=True,
        )
        if before != after and name not in passing_over
    )


def _a2l_value(value: object) -> str:
    if value is None:
        return "none"
    if isinstance(value, bool):
        return str(value).lower()
    return f"'{value}'"
