"""Turning the data dictionary into the flat structures the a2l template reads.

The mapping follows ASAM MCD-2 MC (ASAP2) 1.6.1:

* a measurement becomes a ``MEASUREMENT``
* a parameter, value block, curve and map become a ``CHARACTERISTIC`` of type ``VALUE``,
  ``VAL_BLK``, ``CURVE`` and ``MAP``; an axis becomes an ``AXIS_PTS``
* a curve or map refers to its axes with an ``AXIS_DESCR`` of attribute ``COM_AXIS`` and an
  ``AXIS_PTS_REF``, so the axis points are stored once and shared
* maps are deposited row wise: the c declaration is ``[y][x]``, the x index runs fastest,
  which ASAM calls ``ROW_DIR``
* a linear conversion becomes a ``COMPU_METHOD`` of type ``RAT_FUNC``.  Its
  ``COEFFS a b c d e f`` describe ``raw = (a*phys^2 + b*phys + c) / (d*phys^2 + e*phys + f)``,
  so ``phys = raw * factor + offset`` is written as ``COEFFS 0 1 -offset 0 0 factor``
* an enum conversion becomes a ``COMPU_METHOD`` of type ``TAB_VERB`` plus a ``COMPU_VTAB``
* a table conversion becomes a ``COMPU_METHOD`` of type ``TAB_INTP`` plus a ``COMPU_TAB`` of
  the same type, both ``TAB_NOINTP`` where the table does not interpolate
* a string parameter - a value block under a string conversion - becomes a ``CHARACTERISTIC``
  of type ``ASCII`` whose length is a ``NUMBER``, over the ordinary value layout of its
  datatype and with no compu method, which is the 1.6.1 form Vector's own files use; a
  string measurement is the byte array it is, with an ``ANNOTATION`` saying so, because no
  version of the format has a string measurement
* a curve, map or axis whose ``point_counts`` is ``leading`` gets a record layout with
  ``NO_AXIS_PTS_X`` (and ``_Y``) ahead of its data
* every component becomes a ``GROUP`` referencing the objects it declares
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from ddd.backends.a2l.options import A2lOptions
from ddd.backends.a2l.types import A2L_TYPE
from ddd.diagnostics import index_order
from ddd.ir import DataDictionary, ResolvedComponent, ResolvedLeaf, ResolvedObject
from ddd.models import (
    IDENTIFIER_MAX_LENGTH,
    IDENTITY_METHOD_PREFIX,
    Conversion,
    Datatype,
    EnumConversion,
    IdentityConversion,
    LinearConversion,
    ObjectKind,
    PointCounts,
    StringConversion,
    TableConversion,
    cannot_sign_extend,
    conversion_identity,
    format_number,
)

NO_COMPU_METHOD = "NO_COMPU_METHOD"
NO_INPUT_QUANTITY = "NO_INPUT_QUANTITY"

A2L_MATRIX_DIM_RANK = 3
"""Number of dimensions ``MATRIX_DIM`` carries in ASAP2 1.6.1."""

_CHARACTERISTIC_TYPE = {
    ObjectKind.PARAMETER: "VALUE",
    ObjectKind.VALUE_BLOCK: "VAL_BLK",
    ObjectKind.CURVE: "CURVE",
    ObjectKind.MAP: "MAP",
}


@dataclass(frozen=True, slots=True)
class CompuVtabView:
    name: str
    description: str
    entries: tuple[tuple[int, str], ...]


@dataclass(frozen=True, slots=True)
class CompuTabView:
    name: str
    description: str
    conversion_type: str
    points: tuple[tuple[str, str], ...]
    """Each raw value and its physical value, spelled as the file writes them."""

    default: str | None
    """What a tool shows for a raw value the points do not cover, or ``None`` for nothing."""


@dataclass(frozen=True, slots=True)
class CompuMethodView:
    name: str
    description: str
    conversion_type: str
    format: str
    unit: str
    coeffs: tuple[str, ...] | None = None
    table: str | None = None
    """The name of the table behind the method, verbal or numeric, and ``None`` for a method that
    has none."""


@dataclass(frozen=True, slots=True)
class RecordLayoutView:
    name: str
    entries: tuple[str, ...]
    """The layout's lines in position order, e.g. ``("FNC_VALUES 1 UBYTE ROW_DIR DIRECT",)``."""


@dataclass(frozen=True, slots=True)
class MeasurementView:
    name: str
    description: str
    datatype: str
    compu_method: str
    lower: str
    upper: str
    address: str
    link: tuple[str, int]
    """The linker symbol the record names and the offset from it (``SYMBOL_LINK``)."""

    matrix_dim: str | None
    format: str | None
    display_identifier: str | None
    event: int | None
    """XCP event channel of the object's raster, or nothing when it named none.

    The number rather than the name: the a2l refers to an event by channel, and the name
    belongs to the module level definition this backend does not write.
    """

    component: str
    condition: str | None
    """Preprocessor condition of the object; a2l cannot express it, so it is a comment."""

    annotation: str | None = None
    """The note a string measurement carries, and ``None`` for every other measurement.

    The format has no string measurement in any version, so the record is the byte array it
    is; ``ANNOTATION`` is the documented place for "an application note which explains the
    function of an identifier for the calibration engineer", which tools show in the
    object's properties, and no finding is raised for what the author cannot change.
    """

    bit_mask: str | None = None
    """The bits of a bitfield in its word (``BIT_MASK``), spelled for the word's size."""

    right_shift: int | None = None
    """How far a signed bitfield's bits are shifted down before they are sign extended
    (``BIT_OPERATION``); ``None`` for every other measurement."""


@dataclass(frozen=True, slots=True)
class AxisDescrView:
    attribute: str
    input_quantity: str
    compu_method: str
    max_points: int
    lower: str
    upper: str
    axis_ref: str


@dataclass(frozen=True, slots=True)
class CharacteristicView:
    name: str
    description: str
    type: str
    address: str
    link: tuple[str, int]
    """The linker symbol the record names and the offset from it (``SYMBOL_LINK``)."""

    deposit: str
    compu_method: str
    lower: str
    upper: str
    matrix_dim: str | None
    format: str | None
    display_identifier: str | None
    axis_descrs: tuple[AxisDescrView, ...]
    condition: str | None
    number: int | None = None
    """The length of an ``ASCII`` characteristic in bytes; ``None`` for every other type.

    ``NUMBER`` rather than ``MATRIX_DIM``: the 1.51 text already prefers the latter, but the
    1.61 demo file and Vector's generator both emit ``NUMBER`` for a string and every reader
    of a 1.6.1 file understands it. The two are never written together.
    """

    bit_mask: str | None = None
    """The bits of a bitfield in its word (``BIT_MASK``), spelled for the word's size."""


@dataclass(frozen=True, slots=True)
class AxisPtsView:
    name: str
    description: str
    address: str
    link: tuple[str, int]
    """The linker symbol the record names and the offset from it (``SYMBOL_LINK``)."""

    input_quantity: str
    deposit: str
    compu_method: str
    max_points: int
    lower: str
    upper: str
    format: str | None
    display_identifier: str | None
    condition: str | None


@dataclass(frozen=True, slots=True)
class SystemConstantView:
    """One ``SYSTEM_CONSTANT`` of the ``MOD_PAR``: a declared constant, value as a string.

    The format quotes both halves, so the value travels as text; every record still spells
    its sizes as resolved numbers, because a ``MATRIX_DIM`` accepts no symbol where it
    expects a count.
    """

    name: str
    value: str


@dataclass(frozen=True, slots=True)
class GroupView:
    name: str
    description: str
    measurements: tuple[str, ...]
    characteristics: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class A2lModel:
    project: str
    description: str
    module: str
    generator: str
    version: str
    byte_order: str
    wide_alignment: int
    """``ALIGNMENT_INT64`` and ``ALIGNMENT_FLOAT64_IEEE``."""
    has_address_source: bool
    """Whether the run had a source of addresses (:attr:`A2lOptions.has_address_source`)."""

    module_fragment: str
    """What the project pastes at the head of the module, without the newline that ends it
    (:attr:`A2lOptions.module_fragment`); empty where there is none."""

    system_constants: tuple[SystemConstantView, ...]
    """One per declared constant, in name order; the ``MOD_PAR`` is written only when the
    project declares any."""

    compu_methods: tuple[CompuMethodView, ...]
    compu_vtabs: tuple[CompuVtabView, ...]
    compu_tabs: tuple[CompuTabView, ...]
    record_layouts: tuple[RecordLayoutView, ...]
    measurements: tuple[MeasurementView, ...]
    characteristics: tuple[CharacteristicView, ...]
    axis_pts: tuple[AxisPtsView, ...]
    groups: tuple[GroupView, ...]


def build_a2l_model(dictionary: DataDictionary, options: A2lOptions, generator: str) -> A2lModel:
    """Turn the dictionary into the flat structures used by the a2l template."""
    return _A2lModelBuilder(dictionary, options).build(generator)


def addressed_symbols(
    dictionary: DataDictionary, left_out: frozenset[str] = frozenset()
) -> tuple[str, ...]:
    """Every symbol this dictionary's a2l carries an ``ECU_ADDRESS`` for, sorted, under the
    ``left_out`` symbols of a run: what the file leaves out is not among them, nor what only
    an axis among them pulled in.

    It lists value members alone. The bitfields are :func:`carried_bitfields`', since only an
    image places them.

    Asked of the builder that renders the file rather than worked out again, because "which
    objects reach the file" is a question with several parts - what asked to be exported, what
    an exported record refers to - and a second answer to it would be a second thing to keep
    in step. It used to be read off a whole model, built and
    thrown away, which is the a2l built twice for every build that has an address map: 1.2
    seconds on top of a 1.7 second render at a thousand components. The selections are the
    same two; only the record views are not built.
    """
    return _A2lModelBuilder(dictionary, A2lOptions(left_out=left_out)).addressed()


def carried_bitfields(
    dictionary: DataDictionary, left_out: frozenset[str] = frozenset()
) -> dict[str, int]:
    """Every bitfield an image is asked about, sorted by path, each with the size in bytes of
    its datatype, which is its word's.

    Asked of the builder for the reason :func:`addressed_symbols` is, under the same
    ``left_out`` symbols. The bitfields are the members that reach the file but for a mask,
    which only an image gives: a signed one of a parameter is not among them, since no record
    of it can be written.
    """
    return _A2lModelBuilder(dictionary, A2lOptions(left_out=left_out)).bitfields()


@dataclass(frozen=True, slots=True)
class ConditionalObject:
    """An object of the a2l that states a condition, and the symbols the file carries for it."""

    name: str
    """The object's name: a plain object's, or a structured one's, whose members are its symbols."""

    condition: str

    symbols: tuple[str, ...]
    """What an image or a map is asked about: the object's name, or one access path per
    member the file carries, bitfields included."""


def conditional_objects(dictionary: DataDictionary) -> tuple[ConditionalObject, ...]:
    """The objects this dictionary's a2l carries that state a condition, in order of name.

    Asked of the builder, as :func:`addressed_symbols` is, for the same reason: the run that
    has just asked an image or a map where the symbols are needs to know which of them
    belong to an object a feature may have compiled out.
    """
    return _A2lModelBuilder(dictionary, A2lOptions()).conditional()


def dragged_with(
    dictionary: DataDictionary, left_out: frozenset[str]
) -> dict[str, tuple[str, ...]]:
    """The objects the a2l would carry that go with ``left_out``, by name and sorted, each with
    the axes among ``left_out`` it refers to: a curve or a map whose axis is among them, which
    the file cannot name once the axis has no record."""
    return _A2lModelBuilder(dictionary, A2lOptions(left_out=left_out)).dragged()


class _A2lModelBuilder:
    """Builds the whole a2l model of one dictionary.

    The compu methods and record layouts are *accumulated* while the objects are walked -
    every object may contribute one, and identical ones are shared - so they are state of
    the run rather than something each record can be handed separately. The set of exported
    names and the options belong to the same run, which is why they live here too.
    """

    def __init__(self, dictionary: DataDictionary, options: A2lOptions) -> None:
        self._dictionary = dictionary
        self._options = options
        self._by_name = dictionary.by_name
        self._exported = self._resolve_exported()
        self._methods = _CompuMethodBuilder()
        self._layouts = _RecordLayoutBuilder()
        self._events = {entry.raster: entry.event for entry in dictionary.rasters}
        self._carried: dict[str, list[ResolvedLeaf]] | None = None
        """The members each structured variable contributes, under the variable's name.

        Indexed once, on the first group that asks, because the alternative is what the
        groups used to do: walk every leaf of the project to find the ones of one component,
        once per component - a thousand components against ten thousand leaves, half of the
        second the a2l model took. Left unbuilt for a caller that only wants the names
        (:meth:`addressed`), which asks nothing about components.
        """

    def _exported_objects(self) -> Iterator[ResolvedObject]:
        """The plain objects that reach the file, in the dictionary's order."""
        return (entry for entry in self._dictionary.objects if entry.name in self._exported)

    def _carried_leaves(self) -> Iterator[ResolvedLeaf]:
        """The structure members that reach the file, in the dictionary's order."""
        return (leaf for leaf in self._dictionary.leaves if self._carries(leaf))

    def _carried_by_instance(self) -> dict[str, list[ResolvedLeaf]]:
        """:attr:`_carried`, indexed on the first ask."""
        if self._carried is None:
            index: dict[str, list[ResolvedLeaf]] = {}
            for leaf in self._carried_leaves():
                index.setdefault(leaf.instance, []).append(leaf)
            self._carried = index
        return self._carried

    def addressed(self) -> tuple[str, ...]:
        """The name of every record the file carries, sorted.

        The two selections :meth:`build` renders, without the record views: what a caller
        does with this is weigh a build's address map against it.
        """
        entries: tuple[ResolvedObject | ResolvedLeaf, ...] = (
            *self._exported_objects(),
            *self._carried_leaves(),
        )
        return tuple(sorted({entry.name for entry in entries}))

    def bitfields(self) -> dict[str, int]:
        """The bitfields that reach the file but for a mask, by path, sorted, each with the size
        of its word."""
        return {
            leaf.name: leaf.datatype.size
            for leaf in sorted(
                (
                    leaf
                    for leaf in self._dictionary.leaves
                    if leaf.bits is not None and self._reaches(leaf)
                ),
                key=lambda leaf: leaf.name,
            )
        }

    def conditional(self) -> tuple[ConditionalObject, ...]:
        """:meth:`addressed`'s objects that state a condition, a structured one gathered from
        its members, a bitfield among them.

        The members are those that reach the file, not those it carries: an object a feature
        compiled out is told by its bitfields as by its values, whether or not the run holds
        their masks.
        """
        symbols: dict[str, list[str]] = {}
        conditions: dict[str, str] = {}
        for entry in self._exported_objects():
            if entry.condition:
                symbols[entry.name] = [entry.name]
                conditions[entry.name] = entry.condition
        for leaf in self._dictionary.leaves:
            if leaf.condition and self._reaches(leaf):
                symbols.setdefault(leaf.instance, []).append(leaf.name)
                conditions[leaf.instance] = leaf.condition
        return tuple(
            ConditionalObject(name, conditions[name], tuple(symbols[name]))
            for name in sorted(symbols)
        )

    def dragged(self) -> dict[str, tuple[str, ...]]:
        """The objects that would reach the file but for an axis among the options' left out,
        by name and sorted, each with the axes it loses."""
        return {name: self._lost_axes(self._by_name[name]) for name in sorted(self._dragged())}

    def _dragged(self) -> set[str]:
        if not self._options.left_out:
            # The common run, and one walk of the project fewer: nothing is left out.
            return set()
        return {
            entry.name
            for entry in self._dictionary.objects
            if entry.a2l.exported
            and entry.name not in self._options.left_out
            and self._lost_axes(entry)
        }

    def _lost_axes(self, entry: ResolvedObject) -> tuple[str, ...]:
        """The axes a curve or a map ``entry`` refers to that the options leave out, in the
        order of its references; its ``AXIS_DESCR`` would name a record the file lacks."""
        return tuple(
            axis
            for key in ("axis", "x_axis", "y_axis")
            if (axis := entry.references.get(key)) is not None and axis in self._options.left_out
        )

    def build(self, generator: str) -> A2lModel:
        dictionary = self._dictionary
        measurements: list[MeasurementView] = []
        characteristics: list[CharacteristicView] = []
        axis_pts: list[AxisPtsView] = []

        # Built in the order the file writes its records - measurements, the axes, then the
        # curves and maps, and the structure members after the plain objects of their kind -
        # because the first record to reach a conversion names its method: in one pass over
        # the dictionary, a curve ahead of a measurement in name order would give its axis's
        # conversion the plain name before the measurement was met.
        objects = tuple(self._exported_objects())
        leaves = tuple(self._carried_leaves())
        for entry in objects:
            if entry.kind is ObjectKind.MEASUREMENT:
                measurements.append(self._measurement(entry))
        for leaf in leaves:
            if leaf.kind is ObjectKind.MEASUREMENT:
                measurements.append(self._measurement(leaf))
        for entry in objects:
            if entry.kind is ObjectKind.AXIS:
                axis_pts.append(self._axis_pts(entry))
        for entry in objects:
            if entry.kind not in (ObjectKind.MEASUREMENT, ObjectKind.AXIS):
                characteristics.append(self._characteristic(entry))
        for leaf in leaves:
            if leaf.kind is not ObjectKind.MEASUREMENT:
                characteristics.append(self._leaf_characteristic(leaf))

        groups = [
            group
            for group in (self._group(component) for component in dictionary.components)
            if group is not None
        ]

        return A2lModel(
            project=dictionary.name,
            description=dictionary.description or dictionary.name,
            module=dictionary.name,
            generator=generator,
            version=self._options.version,
            byte_order=self._options.byte_order.a2l,
            wide_alignment=self._options.wide_alignment,
            has_address_source=self._options.has_address_source,
            module_fragment=(
                self._options.module_fragment.text.removesuffix("\n")
                if self._options.module_fragment
                else ""
            ),
            system_constants=tuple(
                SystemConstantView(name=entry.name, value=str(entry.value))
                for entry in dictionary.constants
            ),
            compu_methods=self._methods.methods(),
            compu_vtabs=self._methods.vtabs(),
            compu_tabs=self._methods.tabs(),
            record_layouts=self._layouts.layouts(),
            measurements=tuple(measurements),
            characteristics=tuple(characteristics),
            axis_pts=tuple(axis_pts),
            groups=tuple(groups),
        )

    def _resolve_exported(self) -> set[str]:
        """Names that end up in the a2l, including what an exported object refers to.

        Every reference an exported record makes has to resolve inside the same file: an
        ``AXIS_PTS_REF`` to an axis that was kept out, or an input quantity naming a
        measurement that was, is a dangling reference and makes the file invalid rather than
        smaller. An object is therefore pulled back in by whoever points at it, transitively -
        a curve pulls its axis, and that axis pulls the measurement it is indexed by.

        What a build left out (:attr:`A2lOptions.left_out`) is neither written nor pulled in,
        and a curve or map over an axis among it goes too (:meth:`_dragged`), taking with it
        what only it pulled in, such as an axis that asked to stay out of the file for itself.
        The axis that stays loses an input that went, and says it is indexed by nothing
        (:meth:`_input_quantity`). Only an unconditional curve over a conditional axis can
        ask for that, the case ``condition-mismatch`` reports.
        """
        by_name = self._by_name
        gone = self._options.left_out
        dragged = self._dragged()
        names = {
            entry.name
            for entry in self._dictionary.objects
            if entry.a2l.exported and entry.name not in gone and entry.name not in dragged
        }
        pending = list(names)
        while pending:
            # Everything in `names` is a key of `by_name`: the initial set comes from the
            # objects themselves, and the only other way in is the membership test below.
            entry = by_name[pending.pop()]
            for referenced in entry.references.values():
                if referenced not in names and referenced not in gone and referenced in by_name:
                    names.add(referenced)
                    pending.append(referenced)
        return names

    def _carries(self, leaf: ResolvedLeaf) -> bool:
        """Whether the file writes a record for this member.

        Two questions. A value member is carried where it :meth:`_reaches` the file. A bitfield
        is carried where it reaches the file and the run holds its mask, which only an image
        gives: ``&s.ready`` does not compile, so no map can report an address for it, and
        ``SYMBOL_LINK`` carries a byte offset with nowhere to put a bit position - leaving the
        mask out means the whole word and writing zero means nothing, so both are wrong
        answers dressed up as output.

        The export question is already answered: the analysis resolves the variable's answer
        and the member's into the one the leaf carries, so this backend and ``ddd compare``
        cannot reach different conclusions about which members reach the file - bar the
        members a run's own :attr:`A2lOptions.left_out` takes out, which no comparison sees.
        """
        if leaf.bits is not None and leaf.name not in self._options.masks:
            return False
        return self._reaches(leaf)

    def _reaches(self, leaf: ResolvedLeaf) -> bool:
        """Whether this member is asked to be exported and can be described: not left out by
        the run, and not a signed bitfield of a ``CHARACTERISTIC``, which nothing in the file
        can sign extend (:func:`~ddd.models.cannot_sign_extend`)."""
        return (
            leaf.a2l.exported
            and leaf.name not in self._options.left_out
            and not cannot_sign_extend(leaf.kind, leaf.datatype, leaf.bits)
        )

    def _leaf_characteristic(self, leaf: ResolvedLeaf) -> CharacteristicView:
        """A calibratable member, which is a ``VALUE`` or a ``VAL_BLK`` and never a curve.

        A member refers to no other object - a structure cannot hold an axis reference - so the
        two table shapes cannot arise here and there is no ``AXIS_DESCR`` to write.
        """
        string = isinstance(leaf.conversion, StringConversion)
        return CharacteristicView(
            name=leaf.path,
            description=leaf.description or leaf.path,
            type="ASCII" if string else ("VAL_BLK" if leaf.shape else "VALUE"),
            address=self._options.address_of(leaf.path),
            link=self._options.link_of(leaf.path),
            deposit=self._layouts.values(leaf.datatype),
            compu_method=self._methods.reference(leaf),
            lower=format_number(leaf.limits.min),
            upper=format_number(leaf.limits.max),
            matrix_dim=_matrix_dim(leaf) if leaf.shape and not string else None,
            format=leaf.a2l.format,
            display_identifier=leaf.a2l.display_identifier,
            axis_descrs=(),
            condition=leaf.condition,
            number=leaf.shape[0] if string else None,
            bit_mask=self._bit_mask(leaf),
        )

    def _bit_mask(self, entry: ResolvedObject | ResolvedLeaf) -> str | None:
        """The ``BIT_MASK`` of a bitfield, spelled for its word; ``None`` for any other member."""
        if entry.bits is None:
            return None
        return self._options.mask_of(entry.name, entry.datatype.size)

    def _measurement(self, entry: ResolvedObject | ResolvedLeaf) -> MeasurementView:
        return MeasurementView(
            name=entry.name,
            description=entry.description or entry.name,
            datatype=A2L_TYPE[entry.datatype],
            compu_method=self._methods.reference(entry),
            lower=format_number(entry.limits.min),
            upper=format_number(entry.limits.max),
            address=self._options.address_of(entry.name),
            link=self._options.link_of(entry.name),
            matrix_dim=_matrix_dim(entry),
            format=entry.a2l.format,
            display_identifier=entry.a2l.display_identifier,
            event=self._events.get(entry.raster) if entry.raster else None,
            component=entry.owner or "",
            condition=entry.condition,
            annotation=_string_note(entry)
            if isinstance(entry.conversion, StringConversion)
            else None,
            bit_mask=self._bit_mask(entry),
            right_shift=self._right_shift(entry),
        )

    def _right_shift(self, entry: ResolvedObject | ResolvedLeaf) -> int | None:
        """How far a signed bitfield's bits sit above its word's bit 0: its mask's lowest bit."""
        if entry.bits is None or not entry.datatype.info.is_signed:
            return None
        mask = self._options.masks[entry.name]
        return (mask & -mask).bit_length() - 1

    def _characteristic(self, entry: ResolvedObject) -> CharacteristicView:
        references = entry.references
        axes = [references[key] for key in ("axis", "x_axis", "y_axis") if key in references]
        string = isinstance(entry.conversion, StringConversion)
        return CharacteristicView(
            name=entry.name,
            description=entry.description or entry.name,
            type="ASCII" if string else _CHARACTERISTIC_TYPE[entry.kind],
            address=self._options.address_of(entry.name),
            link=self._options.link_of(entry.name),
            deposit=(
                self._layouts.counted(entry.kind, entry.datatype)
                if entry.point_counts is PointCounts.LEADING
                else self._layouts.values(entry.datatype)
            ),
            compu_method=self._methods.reference(entry),
            lower=format_number(entry.limits.min),
            upper=format_number(entry.limits.max),
            matrix_dim=_matrix_dim(entry)
            if entry.kind is ObjectKind.VALUE_BLOCK and not string
            else None,
            format=entry.a2l.format,
            display_identifier=entry.a2l.display_identifier,
            axis_descrs=tuple(self._axis_descr(self._by_name[name], name) for name in axes),
            condition=entry.condition,
            number=entry.shape[0] if string else None,
        )

    def _input_quantity(self, entry: ResolvedObject) -> str:
        """The measurement an axis is indexed by, or the format's word for "none".

        A name is written only if this file carries a record for it. Every project this tool
        resolves itself already guarantees that - ``unknown-reference`` and ``reference-kind``
        refuse an input quantity that names nothing, or a structured object, and the export
        closure pulls in the measurement of an axis that reaches the file - but a dictionary
        is also read back from a dump written by an earlier version, handed over by another
        producer, or edited by a plugin's hook, and none of those is checked again here. A
        name with no record behind it makes the whole module invalid, which is worse than an
        axis stating that nothing indexes it.
        """
        name = entry.references.get("input")
        return name if name in self._exported else NO_INPUT_QUANTITY

    def _axis_descr(self, axis: ResolvedObject, name: str) -> AxisDescrView:
        return AxisDescrView(
            attribute="COM_AXIS",
            input_quantity=self._input_quantity(axis),
            compu_method=self._methods.reference(axis),
            max_points=axis.shape[0] if axis.shape else 0,
            lower=format_number(axis.limits.min),
            upper=format_number(axis.limits.max),
            axis_ref=name,
        )

    def _axis_pts(self, entry: ResolvedObject) -> AxisPtsView:
        return AxisPtsView(
            name=entry.name,
            description=entry.description or entry.name,
            address=self._options.address_of(entry.name),
            link=self._options.link_of(entry.name),
            input_quantity=self._input_quantity(entry),
            deposit=(
                self._layouts.counted(entry.kind, entry.datatype)
                if entry.point_counts is PointCounts.LEADING
                else self._layouts.axis(entry.datatype)
            ),
            compu_method=self._methods.reference(entry),
            max_points=entry.shape[0] if entry.shape else 0,
            lower=format_number(entry.limits.min),
            upper=format_number(entry.limits.max),
            format=entry.a2l.format,
            display_identifier=entry.a2l.display_identifier,
            condition=entry.condition,
        )

    def _group(self, component: ResolvedComponent) -> GroupView | None:
        """What one component contributes to the file, by name.

        A structured variable contributes its members rather than itself: there is no record
        called ``Inlet``, so a group naming it would be a reference to nothing - and a
        calibration tool drops one of those without a word.
        """
        by_name = self._by_name
        declared = {entry.name for entry in component.declarations}
        names = [entry.name for entry in component.declarations if entry.name in self._exported]
        measurements = [n for n in names if by_name[n].kind is ObjectKind.MEASUREMENT]
        characteristics = [n for n in names if by_name[n].kind is not ObjectKind.MEASUREMENT]
        # The members of the structured variables this component declares, read out of the
        # index and put back into the order the dictionary carries them in: by path, an index
        # counted as a number (:func:`ddd.diagnostics.index_order`), so ``SA[2]`` comes before
        # ``SA[10]`` here as it does among the records.
        index = self._carried_by_instance()
        carried = sorted(
            (leaf for name in declared for leaf in index.get(name, ())),
            key=lambda leaf: index_order(leaf.path),
        )
        for leaf in carried:
            target = measurements if leaf.kind is ObjectKind.MEASUREMENT else characteristics
            target.append(leaf.path)
        if not measurements and not characteristics:
            return None
        return GroupView(
            name=component.name,
            description=component.description or component.name,
            measurements=tuple(measurements),
            characteristics=tuple(characteristics),
        )


def _matrix_dim(entry: ResolvedObject | ResolvedLeaf) -> str | None:
    """``MATRIX_DIM x y z``, where ``x`` is the index that runs fastest.

    The dictionary carries the shape in c declaration order, in which the *last* index runs
    fastest: ``uint8_t t[2][3]`` is two rows of three. ASAP2 lists the fastest index first,
    so the dimensions are reversed here - emitting them unchanged would describe a
    transposed object and every calibration tool would address the wrong element. 1.6.1
    wants exactly three values, so the unused dimensions are filled with 1; an object with
    more than three dimensions keeps all of them, which only 1.7 can read (the analysis
    reports it as ``a2l-unrepresentable``).
    """
    if not entry.shape:
        return None
    dims = list(reversed(entry.shape))
    dims += [1] * (A2L_MATRIX_DIM_RANK - len(dims))
    return " ".join(str(dim) for dim in dims)


def _string_note(entry: ResolvedObject | ResolvedLeaf) -> str:
    """What the annotation of a string measurement says: the one fact the record cannot."""
    return (
        f"{entry.shape[0]} bytes of text; ASAP2 1.6.1 has no string measurement, "
        f"so the tool shows the bytes"
    )


class _RecordLayoutBuilder:
    """Creates one RECORD_LAYOUT per datatype and storage category."""

    def __init__(self) -> None:
        self._layouts: dict[str, RecordLayoutView] = {}

    def values(self, datatype: Datatype) -> str:
        a2l_type = A2L_TYPE[datatype]
        return self._add(f"RL_VALUES_{a2l_type}", (f"FNC_VALUES 1 {a2l_type} ROW_DIR DIRECT",))

    def axis(self, datatype: Datatype) -> str:
        a2l_type = A2L_TYPE[datatype]
        return self._add(f"RL_AXIS_{a2l_type}", (f"AXIS_PTS_X 1 {a2l_type} INDEX_INCR DIRECT",))

    def counted(self, kind: ObjectKind, datatype: Datatype) -> str:
        """The layout of a table that keeps its point counts ahead of its data.

        One count per axis - x, then y for a map - each in the object's own type, then the data
        at the next position: ASAP2 1.6.1 numbers positions in ascending order without gaps and
        wants the counts in memory before the points and the values. No
        ``STATIC_RECORD_LAYOUT``: a tool removing points then compacts the data behind the new
        count, which is what a routine indexing by the stored count reads. A curve cannot share
        the values layout, because it has one count where a map has two.
        """
        a2l_type = A2L_TYPE[datatype]
        keywords = ("NO_AXIS_PTS_X", "NO_AXIS_PTS_Y")[: 2 if kind is ObjectKind.MAP else 1]
        counts = tuple(
            f"{keyword} {position} {a2l_type}" for position, keyword in enumerate(keywords, 1)
        )
        data = (
            f"AXIS_PTS_X {len(counts) + 1} {a2l_type} INDEX_INCR DIRECT"
            if kind is ObjectKind.AXIS
            else f"FNC_VALUES {len(counts) + 1} {a2l_type} ROW_DIR DIRECT"
        )
        return self._add(f"RL_{kind.name}_COUNTED_{a2l_type}", (*counts, data))

    def _add(self, name: str, entries: tuple[str, ...]) -> str:
        self._layouts.setdefault(name, RecordLayoutView(name, entries))
        return name

    def layouts(self) -> tuple[RecordLayoutView, ...]:
        return tuple(sorted(self._layouts.values(), key=lambda layout: layout.name))


class _CompuMethodBuilder:
    """Creates one COMPU_METHOD per distinct (conversion, unit, display format) combination."""

    def __init__(self) -> None:
        self._methods: dict[object, CompuMethodView] = {}
        self._vtabs: dict[str, CompuVtabView] = {}
        self._tabs: list[CompuTabView] = []
        self._names: set[str] = set()
        self._counted: dict[str, int] = {}
        self._asked: dict[tuple[int, str, Datatype], tuple[Conversion, str]] = {}
        """The name of the method of each conversion asked after, by the object that states it.

        The records of an array of a structure all state one object, and a table costs its every
        point to compare. The object is kept beside the name, so that no other one comes to stand
        at its place in memory.
        """

    def reference(self, entry: ResolvedObject | ResolvedLeaf) -> str:
        conversion = entry.conversion
        unit = entry.unit
        if isinstance(conversion, StringConversion):
            # Text has no method: no unit may be stated, and no rational function or table
            # reads a byte as a character. Answered before any key is built, so that the
            # identity's early return below is not the only way a string could avoid one.
            return NO_COMPU_METHOD
        if isinstance(conversion, IdentityConversion) and not unit:
            return NO_COMPU_METHOD

        asked = (id(conversion), unit, entry.datatype)
        if asked not in self._asked:
            self._asked[asked] = (conversion, self._method(conversion, unit, entry.datatype))
        return self._asked[asked][1]

    def _method(self, conversion: Conversion, unit: str, datatype: Datatype) -> str:
        """The name of the method of that conversion and unit, made on the first ask."""
        # The method's FORMAT is the fallback for every object referencing it, so an integer
        # and a float sharing one unit and conversion get one method each, not one between them.
        key = (_conversion_key(conversion, unit), _default_format(datatype, conversion))
        existing = self._methods.get(key)
        if existing is not None:
            return existing.name

        method = self._create(conversion, unit, datatype)
        self._methods[key] = method
        return method.name

    def _create(self, conversion: Conversion, unit: str, datatype: Datatype) -> CompuMethodView:
        if isinstance(conversion, EnumConversion):
            vtab = self._vtab(conversion)
            return CompuMethodView(
                name=self._unique(f"CM_{conversion.name}"),
                description=f"verbal conversion for {conversion.name}",
                conversion_type="TAB_VERB",
                format="%8.0",
                unit=unit,
                table=vtab.name,
            )
        if isinstance(conversion, TableConversion):
            name = self._unique(f"CM_TAB_{_slug(unit)}")
            count = len(conversion.points)
            read = "interpolated" if conversion.interpolate else "not interpolated"
            tab = self._tab(name, conversion)
            return CompuMethodView(
                name=name,
                description=f"table of {count} point{'' if count == 1 else 's'}, {read}",
                conversion_type=tab.conversion_type,
                format=_default_format(datatype, conversion),
                unit=unit,
                table=tab.name,
            )
        if isinstance(conversion, LinearConversion):
            return CompuMethodView(
                name=self._unique(f"CM_LIN_{_slug(unit)}"),
                description=(
                    f"phys = raw * {format_number(conversion.factor)}"
                    f" + {format_number(conversion.offset)}"
                ),
                conversion_type="RAT_FUNC",
                format=_default_format(datatype, conversion),
                unit=unit,
                coeffs=(
                    "0",
                    "1",
                    format_number(-conversion.offset),
                    "0",
                    "0",
                    format_number(conversion.factor),
                ),
            )
        return CompuMethodView(
            name=self._unique(f"CM_IDENT_{_slug(unit)}"),
            description=f"{IDENTITY_METHOD_PREFIX}{unit}" if unit else "identity",
            conversion_type="IDENTICAL",
            format=_default_format(datatype, conversion),
            unit=unit,
        )

    def _vtab(self, conversion: EnumConversion) -> CompuVtabView:
        name = f"VTAB_{conversion.name}"
        existing = self._vtabs.get(name)
        if existing is not None:
            return existing
        vtab = CompuVtabView(
            name=self._unique(name),
            description=f"values of {conversion.name}",
            entries=tuple((e.value, e.name) for e in conversion.enumerators),
        )
        self._vtabs[name] = vtab
        return vtab

    def _tab(self, method: str, conversion: TableConversion) -> CompuTabView:
        """The table behind ``method``, which no other method leads to and which is named after
        it, its suffix included: ``CTAB_DEGC_2`` stands behind ``CM_TAB_DEGC_2``."""
        default = conversion.default
        tab = CompuTabView(
            name=f"CTAB_{method.removeprefix('CM_TAB_')}",
            description=f"points of {method}",
            conversion_type="TAB_INTP" if conversion.interpolate else "TAB_NOINTP",
            points=tuple(
                (format_number(raw), format_number(physical)) for raw, physical in conversion.points
            ),
            default=None if default is None else format_number(default),
        )
        self._tabs.append(tab)
        return tab

    def _unique(self, base: str) -> str:
        """``base``, cut to what an a2l identifier may be long and told apart from the rest.

        The prefixes are added to names that may already be as long as the cap allows, and a
        unit is not capped at all, so the synthesised name is what has to fit.
        """
        candidate = base[:IDENTIFIER_MAX_LENGTH]
        # A name is never given back, so every suffix below the last one counted for this base
        # is taken: counting resumes there, and the work is the methods and not their square.
        index = self._counted.get(base, 1)
        while candidate in self._names:
            index += 1
            suffix = f"_{index}"
            candidate = f"{base[: IDENTIFIER_MAX_LENGTH - len(suffix)]}{suffix}"
        self._counted[base] = index
        self._names.add(candidate)
        return candidate

    def methods(self) -> tuple[CompuMethodView, ...]:
        return tuple(sorted(self._methods.values(), key=lambda method: method.name))

    def vtabs(self) -> tuple[CompuVtabView, ...]:
        return tuple(sorted(self._vtabs.values(), key=lambda vtab: vtab.name))

    def tabs(self) -> tuple[CompuTabView, ...]:
        return tuple(sorted(self._tabs, key=lambda tab: tab.name))


def _conversion_key(conversion: Conversion, unit: str) -> object:
    if isinstance(conversion, EnumConversion):
        return ("enum", conversion.name, unit)
    if isinstance(conversion, LinearConversion):
        return ("linear", conversion.factor, conversion.offset, unit)
    if isinstance(conversion, TableConversion):
        return ("table", conversion_identity(conversion), unit)
    return ("identity", unit)


def _default_format(datatype: Datatype, conversion: Conversion) -> str:
    """Decimals unless every value shown is whole: the datatype and the numbers of a linear
    conversion say so, and of a table the values it lists, its default among them, where it reads
    no value between two of them."""
    integral = datatype.is_integer or datatype is Datatype.BOOLEAN
    if isinstance(conversion, LinearConversion):
        integral = integral and conversion.factor.is_integer() and conversion.offset.is_integer()
    if isinstance(conversion, TableConversion):
        shown = (*(physical for _, physical in conversion.points), conversion.default or 0)
        integral = not conversion.interpolate and all(value.is_integer() for value in shown)
    return "%8.0" if integral else "%8.3"


_UNIT_WORDS = {
    "%": "PCT",
    "°": "DEG",
    "µ": "MICRO",
    "Ω": "OHM",
    "²": "2",
    "³": "3",
    "/": "_PER_",
    "*": "_",
    ".": "_",
    "^": "",
    "-": "_",
}
"""What a character of a unit contributes to the identifier built from it.

The superscripts are here for the reason the other symbols are: dropped instead, ``m/s²``
and ``m/s`` produce the same name, and whichever is met second is pushed onto ``_2`` - a
number that says nothing about the unit and everything about the order the project happens to
be read in. They spell the digit that ``^2`` already spells."""


def _slug(unit: str) -> str:
    """Turn a unit such as ``m/s^2`` into the identifier fragment ``M_PER_S2``."""
    text = "".join(_UNIT_WORDS.get(character, character) for character in unit)
    text = re.sub(r"[^0-9A-Za-z_]+", "_", text).upper()
    text = re.sub(r"_+", "_", text).strip("_")
    return text or "NONE"


def a2l_string(text: str) -> str:
    """Escape a string for an a2l double quoted literal.

    Backslash and quote are escaped, and every control character - carriage return and tab
    as much as newline - becomes a space: a literal that spans a line makes some parsers
    stop mid-file and others read the rest of the record as text.
    """
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return "".join(
        " " if character < " " or character == "\x7f" else character for character in escaped
    )
