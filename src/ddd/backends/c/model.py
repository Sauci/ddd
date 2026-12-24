"""Turning the data dictionary into the flat structures the c templates read."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ddd.backends.c.literals import (
    c_constant_literal,
    c_type,
    component_guard,
    doc_comment,
    guard_name,
    initializer_of,
    sanitize_comment,
    storage_suffix,
)
from ddd.backends.c.options import COptions
from ddd.backends.c.types import C_TYPE, needs_stdbool, needs_stdint
from ddd.ir import (
    DataDictionary,
    ResolvedComponent,
    ResolvedInstance,
    ResolvedMember,
    ResolvedObject,
    ResolvedStruct,
)
from ddd.models import (
    Conversion,
    Datatype,
    EnumConversion,
    Enumerator,
    LinearConversion,
    ObjectKind,
    PointCounts,
    Scope,
    TableConversion,
    format_shape,
    stored_counts,
)

UNRESOLVED_GROUP = "<unresolved>"

REMOVED_ENTRY_CONST = (
    "'.const' of a header entry was removed in 0.12.0 with --const-inputs: it said whether the "
    "option had added a const to the declaration, and the option is gone because a header that "
    "declares an input const while its definition is not leaves C's two declarations "
    "undefined. Use entry.line."
)
"""What a template that still reads ``.const`` of a header entry is told."""

REMOVED_DECLARATION_CONST = (
    "'declaration(const=...)' was removed in 0.12.0 with --const-inputs: the option is gone "
    "because a header that declares an input const while its definition is not leaves C's two "
    "declarations undefined. Call declaration() without it."
)
"""What a template that still passes ``const`` to ``declaration()`` is told."""


@dataclass(frozen=True, slots=True)
class ConversionView:
    """What turns an object's raw value into its physical one, as the a2l states it.

    ``kind`` is ``identity``, ``linear``, ``enum``, ``table`` or ``string``. The other fields say
    what the kind has and are empty or ``None`` for a kind that has not: a ``linear`` conversion
    has a ``factor`` and an ``offset`` (physical = raw * factor + offset), an ``enum`` its
    ``name`` and ``enumerators``, which are its entry's in ``model.enums``, the copy the types
    header declares, and a ``table`` its ``points``, each a raw value and its physical one, the
    ``interpolate`` that says whether a value between two of them reads along the line through
    them, and a ``default`` where the description states one.
    """

    kind: str
    factor: float | None = None
    offset: float | None = None
    name: str = ""
    enumerators: tuple[EnumeratorView, ...] = ()
    interpolate: bool | None = None
    points: tuple[tuple[float, float], ...] = ()
    default: float | None = None

    @property
    def factor_literal(self) -> str:
        """The factor as a c literal: ``0.1``. Empty for a conversion that has none."""
        return "" if self.factor is None else c_constant_literal(self.factor)

    @property
    def offset_literal(self) -> str:
        """The offset as a c literal: ``-40.0``. Empty for a conversion that has none."""
        return "" if self.offset is None else c_constant_literal(self.offset)

    @property
    def coefficients(self) -> tuple[float, ...]:
        """The six coefficients of the a2l's rational function ``(a*x^2 + b*x + c) / (d*x^2 +
        e*x + f)``, in the order its ``COEFFS`` record lists them; ``()`` for a conversion
        that is not linear. A linear one is ``0 1 -offset 0 0 factor``."""
        if self.factor is None or self.offset is None:
            return ()
        return (0.0, 1.0, -self.offset, 0.0, 0.0, self.factor)

    @property
    def coefficient_literals(self) -> tuple[str, ...]:
        """:attr:`coefficients`, each spelled as a c literal."""
        return tuple(c_constant_literal(value) for value in self.coefficients)


@dataclass(frozen=True, slots=True)
class LimitsView:
    """The range the a2l states for an object: the explicit limits, or what its datatype and
    conversion imply."""

    min: float
    max: float

    @property
    def min_literal(self) -> str:
        """The lower limit as a c literal."""
        return c_constant_literal(self.min)

    @property
    def max_literal(self) -> str:
        """The upper limit as a c literal."""
        return c_constant_literal(self.max)


@dataclass(frozen=True, slots=True)
class ObjectView:
    """One data object, prepared for the c templates."""

    name: str
    kind: ObjectKind
    c_type: str
    """The ISO spelling of the object's type: ``uint16_t``, or the declared type of a
    structured variable. The example templates render this one."""

    datatype: str
    """The type as the description spells it: ``uint16``, ``boolean``, or the declared type
    of a structured variable. A project whose platform header already provides these names -
    AUTOSAR's ``Platform_Types.h`` spells them exactly like the dictionary - renders this
    field where the example templates render ``c_type``, and needs no mapping at all."""

    array_suffix: str
    constant: bool
    """Whether the object is calibration data, which is generated ``const``."""

    volatile: bool
    """Whether the declaration carries ``volatile``, which the object states for itself."""

    initializer: str | None
    comment: str | None
    condition: str | None
    owner: str
    consumers: tuple[str, ...]

    section: str | None = None
    """Linker section the producing declaration placed the object in, or ``None``.

    The name alone: how a section attribute is spelled - ``__attribute__``, a pragma - is
    the toolchain's business and therefore the templates', exactly like the rest of the
    house style.
    """

    dimensions: tuple[int | str, ...] = ()
    """The object's shape as the description spells it, in declaration order: ``(11, 8)`` or
    ``("NY", "NX")`` for a map, ``()`` for a scalar. What ``array_suffix`` was rendered from,
    so a template computing anything from the shape does not parse the suffix back apart."""

    point_counts: tuple[int | str, ...] = ()
    """The counts a table stores ahead of its values, in storage order - x, then y - spelled
    like ``dimensions``; ``()`` for every object that stores none. When it is not empty,
    ``array_suffix`` and ``initializer`` already describe the flat storage."""

    extensions: dict[str, dict[str, Any]] = field(default_factory=dict)
    """The blocks of the project's plugins, keyed by plugin name, exactly as the dictionary
    carries them - a project whose c carries a table derived from a block renders it here."""

    unit: str = ""
    """The physical unit, as the a2l states it; empty when the object states none, and for a
    structured variable, whose members state their own."""

    conversion: ConversionView | None = None
    """What turns the raw value into the physical one, as the a2l states it, so that a project
    generating a scale macro, a table or a header of its own from it cannot disagree with the
    a2l. ``None`` for a structured variable."""

    limits: LimitsView | None = None
    """The range the a2l states: the explicit limits or the derived ones. ``None`` for a
    structured variable."""

    @property
    def qualifier(self) -> str:
        """``"const volatile "``, ``"const "``, ``"volatile "`` or the empty string.

        The two are independent and both are ordinary for calibration data: ``const`` says the
        software never writes it, ``volatile`` says something outside the software does. Built
        from the two answers rather than chosen between them, because a chain of ``elif`` is
        how ``const`` used to silently swallow the ``volatile`` a parameter asked for.
        """
        return ("const " if self.constant else "") + ("volatile " if self.volatile else "")

    @property
    def definition(self) -> str:
        """``volatile uint16_t Speed[4] = { ... }``, without the trailing semicolon."""
        text = f"{self.qualifier}{self.c_type} {self.name}{self.array_suffix}"
        if self.initializer is not None:
            text += f" = {self.initializer}"
        return text

    def declaration(self, *, const: object = None) -> str:
        """``extern const volatile uint16_t Speed[4]``, without the trailing semicolon.

        ``const`` is the keyword ``--const-inputs`` needed, and is refused in a sentence naming
        its removal rather than as python's own ``unexpected keyword argument``.
        """
        if const is not None:
            raise ValueError(REMOVED_DECLARATION_CONST)
        return f"extern {self.qualifier}{self.c_type} {self.name}{self.array_suffix}"


@dataclass(frozen=True, slots=True)
class MemberView:
    """One member of a structure, prepared for the c templates."""

    name: str
    c_type: str
    """The ISO spelling of the member's type: ``uint16_t``, or the name of another structure
    or external type."""

    datatype: str
    """The member's type as the description spells it: a base datatype name like ``uint16``,
    or - identically to ``c_type`` - the name of another structure or external type, whose
    spelling was the project's own to begin with."""

    array_suffix: str
    bits: int | None
    comment: str | None

    @property
    def declaration(self) -> str:
        """``uint16_t history[8]`` or ``uint16_t ready : 1``, without the semicolon.

        Composed here rather than in the template because the width of a bitfield goes after
        the declarator and not after the type, which is a rule about c rather than about house
        style - and getting it wrong produces a header that does not compile.
        """
        text = f"{self.c_type} {self.name}{self.array_suffix}"
        return f"{text} : {self.bits}" if self.bits is not None else text


@dataclass(frozen=True, slots=True)
class StructView:
    """One structure, prepared for the c templates."""

    name: str
    comment: str | None
    members: tuple[MemberView, ...]


@dataclass(frozen=True, slots=True)
class ComponentGroup:
    """The data objects owned by one component, split into ram and calibration data."""

    name: str
    description: str
    measurements: tuple[ObjectView, ...]
    calibration: tuple[ObjectView, ...]

    @property
    def variables(self) -> tuple[ObjectView, ...]:
        return self.measurements + self.calibration


@dataclass(frozen=True, slots=True)
class DeclarationView:
    """One entry of a component header."""

    variable: ObjectView
    condition: str | None

    @property
    def line(self) -> str:
        return self.variable.declaration() + ";"

    @property
    def const(self) -> bool:
        """Removed with ``--const-inputs``, and refused in a sentence naming the removal rather
        than as jinja's own ``has no attribute``."""
        raise ValueError(REMOVED_ENTRY_CONST)


@dataclass(frozen=True, slots=True)
class ComponentHeaderView:
    """The interface header generated for one component."""

    name: str
    description: str
    guard: str
    """A normalised include guard offered to the template, which may ignore it."""

    outputs: tuple[DeclarationView, ...]
    inputs: tuple[DeclarationView, ...]
    locals: tuple[DeclarationView, ...]

    @property
    def is_empty(self) -> bool:
        return not (self.outputs or self.inputs or self.locals)


@dataclass(frozen=True, slots=True)
class ConstantView:
    """One declared constant, for the templates to emit however the house style spells one.

    The shipped example templates write each as a ``#define`` in the types header, so that
    the arrays the generated code dimensions by the name compile against the same header
    that declares them.
    """

    name: str
    value: int | float
    """The number the description wrote, as a whole number of either sign or as a float.

    The value, not the spelling: ``2.50`` arrives here as ``2.5`` and ``1e3`` as ``1000.0``,
    since what a description states is a number and what jinja renders is its shortest
    spelling that reads back as the same one. What the spelling did settle is the type, a
    point or an exponent making the value fractional.

    Rendered with ``{{ constant.value }}`` it is the number and nothing else - ``8``,
    ``-40``, ``1.5`` - which is what a template wants that does its own formatting, a
    suffix of the project's own or a cast. It is not always a c literal of the value it
    spells: past the range of a signed ``long long`` there is no such literal to write out,
    so ``{{ constant.literal }}`` beside it is the one to render where the value is simply
    to be emitted.
    """

    description: str
    """Already safe to put in a comment; empty when the constant states none."""

    @property
    def literal(self) -> str:
        """The value as a c literal, chosen by its range alone.

        ``8`` and ``-40`` and ``1.5`` come back as themselves; the two ends of the 64 bit
        range do not, because bare they are not the values they read as. C has no negative
        literal, so ``-9223372036854775808`` is a unary minus over a literal too large for
        any signed type - which is a constraint violation, and the reason every
        ``<stdint.h>`` spells ``INT64_MIN`` as ``(-9223372036854775807LL - 1)`` - and
        ``18446744073709551615`` has no signed type at all, so a compiler reads it as
        unsigned and says so. This is the same spelling an ``init`` of that value reaches
        the generated c with.
        """
        return c_constant_literal(self.value)


@dataclass(frozen=True, slots=True)
class EnumeratorView:
    """One enumerator, with its documentation already safe to put in a comment."""

    name: str
    value: int
    description: str


@dataclass(frozen=True, slots=True)
class EnumView:
    """One ``typedef enum`` of the generated types header."""

    name: str
    enumerators: tuple[EnumeratorView, ...]


@dataclass(frozen=True, slots=True)
class CodeModel:
    """Everything the c templates need."""

    project: str
    source: str
    generator: str
    options: COptions
    constants: tuple[ConstantView, ...]
    """The declared constants, in name order; empty when the project declares none.

    Offered so the templates can emit them - an object dimensioned by a constant spells the
    constant's name in its definition and every declaration, and that name has to be
    declared before the first array that uses it.
    """

    enums: tuple[EnumView, ...]
    structures: tuple[StructView, ...]
    """The structures the project declares, each after every structure it nests.

    A template may loop over them and write each one out as it comes: c needs a nested
    structure to be complete first, and the order here already guarantees it.
    """

    groups: tuple[ComponentGroup, ...]
    sections: tuple[SectionGroup, ...]
    """Placed objects grouped per linker section, strictest alignment first; empty when the
    project places nothing."""

    headers: tuple[ComponentHeaderView, ...]
    needs_stdint: bool
    needs_stdbool: bool
    external_includes: tuple[str, ...] = ()
    """The headers of the external types in use, deduplicated and ready to emit.

    One entry per distinct header named by an external member of any structure of the
    project, spelled the way the ``#include`` line wants it: ``"my_driver.h"`` with the
    quotes for the quoted form, ``<os_types.h>`` as written for the angle form. Sorted by
    the authored spelling, so the output is deterministic; empty when no structure has an
    external member. The example templates emit them in the types header, after the
    standard includes and before the first structure that needs them.
    """

    def guard(self, *parts: str) -> str:
        """An include guard built out of ``parts``, e.g. ``model.guard('ddd', 'globals')``.

        Offered rather than imposed: a template that wants a guard of its own writes one, and
        this only spares it the normalisation - upper casing, replacing a run of what is not a
        letter or a digit with one underscore, dropping the underscores at either end, and
        keeping a leading digit out of the macro name.
        """
        return guard_name(*parts)


@dataclass(frozen=True, slots=True)
class SectionGroup:
    """Every placed object of one linker section, strictest alignment first.

    The order is the point: data of one section emitted strictest first packs without
    padding, and names break ties so that the output is deterministic. Objects without a
    section are not here - they stay in their component's group and the toolchain's default
    placement.
    """

    name: str
    objects: tuple[ObjectView, ...]


def _section_groups(
    dictionary: DataDictionary, views: dict[str, ObjectView]
) -> tuple[SectionGroup, ...]:
    structures = {entry.name: entry for entry in dictionary.types}
    # One answer per type name, kept: the walk below meets a type once per route to it, and a
    # structure holding two of the next one has two routes to every level under it - a project
    # of twenty such levels cost a million visits, and each level after that twice the one
    # before. The types are acyclic by construction, so an answer, once had, is the answer.
    weighed: dict[str, int] = {}

    def alignment(name: str) -> int:
        # The dictionary's types are dependency ordered and acyclic by construction, and a
        # placed instance names a structure the analysis resolved: the lookup cannot miss.
        known = weighed.get(name)
        if known is not None:
            return known
        entry = structures[name]
        strictest = 1
        for member in entry.members:
            if member.datatype is not None:
                strictest = max(strictest, member.datatype.size)
            elif member.type is not None:
                strictest = max(strictest, alignment(member.type))
            # An external member's alignment is unknown, so it contributes nothing to this
            # ordering; the order stays deterministic, which is all the packing heuristic
            # promises - the compiler's word on the real layout is final either way.
        weighed[name] = strictest
        return strictest

    def needed(entry: ResolvedObject | ResolvedInstance) -> int:
        if isinstance(entry, ResolvedInstance):
            return alignment(entry.type)
        return entry.datatype.size

    placed: dict[str, list[tuple[int, str]]] = {}
    entries: tuple[ResolvedObject | ResolvedInstance, ...] = (
        *dictionary.objects,
        *dictionary.instances,
    )
    for entry in entries:
        if entry.section is not None:
            placed.setdefault(entry.section, []).append((needed(entry), entry.name))
    return tuple(
        SectionGroup(
            name=name,
            objects=tuple(
                views[object_name]
                for _, object_name in sorted(placed[name], key=lambda pair: (-pair[0], pair[1]))
            ),
        )
        for name in sorted(placed)
    )


def _by_owner(dictionary: DataDictionary) -> dict[str, list[ResolvedObject | ResolvedInstance]]:
    """Every owned variable of the project under the component that owns it.

    One walk over the project rather than one per component. Asking the dictionary for the
    objects of a component scans every object there is, and asking it once per component made
    the largest phase of a generation quadratic: a thousand components of fifty objects was
    forty-four million comparisons, four seconds where a hundred components took a twentieth
    of one. The order inside each bucket is the dictionary's own, objects before instances,
    which is what asking twice used to produce - and a group sorts by name anyway.
    """
    owned: dict[str, list[ResolvedObject | ResolvedInstance]] = {}
    entries: tuple[ResolvedObject | ResolvedInstance, ...] = (
        *dictionary.objects,
        *dictionary.instances,
    )
    for entry in entries:
        if entry.owner is not None:
            owned.setdefault(entry.owner, []).append(entry)
    return owned


def build_code_model(dictionary: DataDictionary, options: COptions, generator: str) -> CodeModel:
    """Turn the dictionary into the flat structures used by the templates."""
    enums = tuple(_enum_view(enum) for enum in dictionary.enums)
    # One tuple of views per enum, shared by every object it converts and by the types header:
    # built once per object, the views of a project of 5,000 objects naming an enum of 200
    # values took a million calls, and four times as long as the rest of the generation.
    enumerators = {enum.name: enum.enumerators for enum in enums}
    views: dict[str, ObjectView] = {
        entry.name: _object_view(entry, enumerators) for entry in dictionary.objects
    }
    views.update({entry.name: _instance_view(entry) for entry in dictionary.instances})

    owned = _by_owner(dictionary)
    groups = [
        group
        for group in (
            _group(
                component.name,
                component.description,
                tuple(owned.get(component.name, ())),
                views,
            )
            for component in dictionary.components
        )
        if group is not None
    ]
    unresolved = _group(
        UNRESOLVED_GROUP,
        "objects that no component declares as output",
        dictionary.unowned(),
        views,
    )
    if unresolved is not None:
        groups.append(unresolved)

    return CodeModel(
        project=dictionary.name,
        source=dictionary.source,
        generator=generator,
        options=options,
        constants=tuple(
            ConstantView(
                name=entry.name,
                value=entry.value,
                description=sanitize_comment(entry.description),
            )
            for entry in dictionary.constants
        ),
        enums=enums,
        structures=tuple(_struct_view(entry) for entry in dictionary.types),
        groups=tuple(groups),
        sections=_section_groups(dictionary, views),
        headers=tuple(_header(component, views) for component in dictionary.components),
        needs_stdint=needs_stdint(dictionary.datatypes),
        needs_stdbool=needs_stdbool(dictionary.datatypes),
        external_includes=_external_includes(dictionary),
    )


def _external_includes(dictionary: DataDictionary) -> tuple[str, ...]:
    """The distinct external-type headers of the project, in the emitted spelling.

    Deduplicated by the authored spelling and sorted by it, so that two external types
    sharing one header cost one include line and the order never depends on which structure
    happened to name one first. The quoted form gains its quotes here - the description
    spells the name bare - and the angle form passes through as written.
    """
    spellings = sorted(
        {
            member.header
            for structure in dictionary.types
            for member in structure.members
            if member.header is not None
        }
    )
    return tuple(
        spelling if spelling.startswith("<") else f'"{spelling}"' for spelling in spellings
    )


def _enum_view(enum: EnumConversion) -> EnumView:
    return EnumView(
        name=enum.name,
        enumerators=tuple(_enumerator_view(enumerator) for enumerator in enum.enumerators),
    )


def _enumerator_view(enumerator: Enumerator) -> EnumeratorView:
    return EnumeratorView(
        name=enumerator.name,
        value=enumerator.value,
        # Every text that reaches a comment is defused here rather than in the template: a
        # '*/' in a description would otherwise end the comment and leave the rest of it as
        # code.
        description=sanitize_comment(enumerator.description),
    )


def _struct_view(entry: ResolvedStruct) -> StructView:
    return StructView(
        name=entry.name,
        comment=sanitize_comment(entry.description) or None,
        members=tuple(
            MemberView(
                name=member.name,
                c_type=_member_type(member, C_TYPE.__getitem__),
                datatype=_member_type(member, lambda datatype: datatype.value),
                array_suffix=format_shape(member.dimensions),
                bits=member.bits,
                comment=sanitize_comment(member.description) or None,
            )
            for member in entry.members
        ),
    )


def _member_type(member: ResolvedMember, spell: Callable[[Datatype], str]) -> str:
    """The spelling of a member's type: a base datatype, a structure, or an external name.

    ``spell`` decides how a base datatype is written - the ISO table for ``c_type``, the
    datatype's own name for ``datatype``. An external one is spelled verbatim either way -
    the header the types header includes is what defines it, and so is the name of a
    structure: under ``--force`` that name may be one nothing declares, which the run has
    already reported as ``unknown-type`` and which the compiler will ask for in its turn.
    """
    if member.datatype is not None:
        return spell(member.datatype)
    if member.external is not None:
        return member.external
    assert member.type is not None  # the contract states exactly one of the three
    return member.type


def _group(
    name: str,
    description: str,
    owned: tuple[ResolvedObject | ResolvedInstance, ...],
    views: dict[str, ObjectView],
) -> ComponentGroup | None:
    if not owned:
        return None
    ordered = sorted(owned, key=lambda entry: entry.name)
    return ComponentGroup(
        name=name,
        description=sanitize_comment(description),
        measurements=tuple(
            views[entry.name] for entry in ordered if entry.kind is ObjectKind.MEASUREMENT
        ),
        calibration=tuple(views[entry.name] for entry in ordered if entry.is_calibration),
    )


def _instance_view(entry: ResolvedInstance) -> ObjectView:
    """A structured variable, which declares exactly like any other - with a longer type name.

    It has no initialiser: what a structure starts as is written by the code that starts it,
    which is why the contract refuses ``init`` on one.
    """
    return _view(
        entry,
        c_type=entry.type,
        datatype=entry.type,
        initializer=None,
        comment=sanitize_comment(entry.description) or None,
    )


def _object_view(
    entry: ResolvedObject, enumerators: dict[str, tuple[EnumeratorView, ...]]
) -> ObjectView:
    # The initialiser lays its braces out over the numeric shape, whatever the spelling.
    return _view(
        entry,
        c_type=c_type(entry),
        datatype=entry.datatype.value,
        initializer=initializer_of(entry),
        comment=doc_comment(entry),
        conversion=_conversion_view(entry.conversion, enumerators),
    )


def _view(
    entry: ResolvedObject | ResolvedInstance,
    *,
    c_type: str,
    datatype: str,
    initializer: str | None,
    comment: str | None,
    conversion: ConversionView | None = None,
) -> ObjectView:
    """What a plain object and a structured variable share, which is everything but the four
    values that say what the thing is, and the conversion a structured variable has none of."""
    return ObjectView(
        name=entry.name,
        kind=entry.kind,
        c_type=c_type,
        datatype=datatype,
        # The spelled shape, so an array dimensioned by a constant is declared by its name; a
        # table keeping its counts in front is declared flat.
        array_suffix=storage_suffix(entry),
        constant=entry.is_calibration,
        volatile=entry.volatile,
        initializer=initializer,
        comment=comment,
        condition=entry.condition,
        owner=entry.owner or UNRESOLVED_GROUP,
        consumers=entry.consumers,
        section=entry.section,
        dimensions=tuple(entry.spelled_shape),
        point_counts=(
            stored_counts(entry.kind, entry.spelled_shape)
            if isinstance(entry, ResolvedObject) and entry.point_counts is PointCounts.LEADING
            else ()
        ),
        extensions=entry.extensions,
        unit=entry.unit if isinstance(entry, ResolvedObject) else "",
        conversion=conversion,
        limits=(
            LimitsView(min=entry.limits.min, max=entry.limits.max)
            if isinstance(entry, ResolvedObject)
            else None
        ),
    )


def _conversion_view(
    conversion: Conversion, enumerators: dict[str, tuple[EnumeratorView, ...]]
) -> ConversionView:
    """The view of one object's conversion; an enum's enumerators are its entry's in
    ``model.enums``, the very tuple, so an object states the copy the types header declares,
    the better documented one where two copies differ in nothing else.

    An enum the dictionary does not list, which only a dictionary another producer wrote can
    leave out, has its views built the first time an object names it, and shared from then on.
    """
    if isinstance(conversion, LinearConversion):
        return ConversionView(kind="linear", factor=conversion.factor, offset=conversion.offset)
    if isinstance(conversion, EnumConversion):
        known = enumerators.get(conversion.name)
        if known is None:
            known = tuple(_enumerator_view(e) for e in conversion.enumerators)
            enumerators[conversion.name] = known
        return ConversionView(kind="enum", name=conversion.name, enumerators=known)
    if isinstance(conversion, TableConversion):
        return ConversionView(
            kind="table",
            interpolate=conversion.interpolate,
            points=conversion.points,
            default=conversion.default,
        )
    return ConversionView(kind=conversion.kind)


def _header(component: ResolvedComponent, views: dict[str, ObjectView]) -> ComponentHeaderView:
    buckets: dict[Scope, list[DeclarationView]] = {scope: [] for scope in Scope}
    for declaration in component.declarations:
        # Every name here has a view: the analysis keeps a declaration out of the component's
        # list whenever it keeps the object out of the dictionary - duplicates and
        # unresolvable declarations alike - so the interface never names what did not resolve.
        buckets[declaration.scope].append(
            DeclarationView(
                variable=views[declaration.name],
                condition=declaration.condition,
            )
        )
    return ComponentHeaderView(
        name=component.name,
        description=sanitize_comment(component.description),
        # 'component' keeps this guard out of the space of the shared headers: without it a
        # component named 'types' would define DDD_TYPES_H before including ddd_types.h,
        # and the whole types header would preprocess away.
        guard=component_guard(component.name),
        outputs=tuple(buckets[Scope.OUTPUT]),
        inputs=tuple(buckets[Scope.INPUT]),
        locals=tuple(buckets[Scope.LOCAL]),
    )
