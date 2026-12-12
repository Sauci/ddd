"""One object's values, and what changing one of them takes.

Transport-neutral, like :mod:`ddd.type_plans` and :mod:`ddd.declaration_plans` beside it.
Nothing here writes a file: a change answers a plan of edit-engine operations, and
``POST /api/edit`` is what writes it.

Nothing here resolves a shape either. ``revision.dictionary`` already answers, per object, the
fully numeric shape - which for a curve or a map comes from the axes and is only known once the
whole project resolves - together with the producer's merged ``init``, the conversion with its
defaults filled in and the physical limits. Re-deriving any of that would give the project two
answers to what shape an object is, and the second would be wrong first for a dimension spelled
as the name of a constant.

A change answers a :class:`~ddd.plans.Plan` of one edit, on the producer's file. A grid that
cannot be shown, and a change that cannot be made, raise a :class:`~ddd.plans.PlanRefusalError`:
``not-found`` where the project declares no object of that name; ``invalid`` where the grid
cannot be drawn - a shape of more dimensions than rows of cells, an init with a list where a
number belongs or a number where a row belongs - or the change cannot be made: an element
outside the shape, a value the datatype cannot hold, a change leaving the points of an axis that
rise not rising, an object whose init is text, or no one declaration to write into; ``stale``
where the producing declaration's file no longer holds it where the index found it, having
changed since the analysis read it.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, cast

from ddd.analysis import points_not_rising
from ddd.diagnostics import Diagnostic, Severity
from ddd.editing import Operation
from ddd.findings_by_file import FindingsByFile
from ddd.ir import DataDictionary, ResolvedObject
from ddd.lsp.navigation import Index, Site, changed_since, drift
from ddd.models.common import Datatype, InitProblem, first_fall, init_problem
from ddd.models.conversion import Conversion
from ddd.models.objects import InitElement, InitValue, ObjectKind, check_shape
from ddd.plans import Plan, PlannedEdit, PlanRefusalError
from ddd.pointers import ELEMENT_INDEX, ELEMENT_INDICES
from ddd.project_types import kind_of
from ddd.ranges import Document, read
from ddd.variables import declarations_of, located_on

EXACT: Final = 2**53
"""Where a double, the number the page holds, stops holding every whole number.

``2**53 + 1`` reaches the page as ``2**53``, a 64 bit mask loses its low bits, and ``2**64 - 1``,
the most a uint64 holds, arrives as ``2**64``, which none holds. Typed or pasted into an integer
cell, a number past it either side is refused by the page in any spelling, and the page draws no
grid holding one, nor one holding a value at it in a 64 bit integer (:attr:`Grid.unshown`); a
number the page sends at or past it may be another it rounded, which :func:`_acceptable`
refuses a 64 bit integer. Carrying every cell across as exact text instead was weighed and not
taken: from 2^53 on, a 64 bit value is edited in the file."""

WIDE: Final = frozenset({Datatype.UINT64, Datatype.SINT64})
"""The integers whose range runs past :data:`EXACT`: the ones a number the page sends at or past
it may be another the page rounded - narrower ones hold no number that large at all."""

AXIS_REFERENCES: Final = ("axis", "x_axis", "y_axis")
"""The references that name an axis, in the order a grid lays them out.

Measured, not assumed: an axis's own ``references`` names its ``input`` measurement, which is a
reference and is not an axis - ``AxisA`` of examples/demo answers ``{"input": "ValueE"}``. A
grid laid against every reference would draw that measurement as the axis's own breakpoints.
"""


@dataclass(frozen=True, slots=True)
class Axis:
    """One axis a grid is laid against."""

    position: str
    """Which of :data:`AXIS_REFERENCES` names it."""

    name: str
    unit: str
    breakpoints: tuple[float, ...]
    """Raw, as the axis's own producer writes them; the page reads them through
    :attr:`conversion`, which is the axis's and not the object's."""

    conversion: Conversion


@dataclass(frozen=True, slots=True)
class Grid:
    """One object's values, and everything needed to read them."""

    name: str
    kind: str
    datatype: str
    unit: str
    conversion: Conversion
    minimum: float
    """The resolved physical limits. Shown, never enforced: the analysis weighs an init against
    them only to warn (``init-outside-limits``), the storage holding the value, and refusing here
    would leave cells a person wrote by hand that this cannot edit."""

    maximum: float
    minimum_text: str | None
    """:attr:`minimum` in its own digits where the double it reaches the page as would show
    another number (:func:`_limit_text`), and ``None`` where the double shows it as it is."""

    maximum_text: str | None
    """:attr:`maximum` the same way: the default maximum of a uint64, ``18446744073709551615``,
    reaches the page as 2^64 and printed as ``18446744073709552000``, which no uint64 holds."""

    shape: tuple[int, ...]
    rows: tuple[tuple[float, ...], ...]
    """Always rows: a one dimensional object is one row, so one shape serves both. A scalar - a
    number or nothing written for an object of no shape - is one row of one cell, the value its
    own ``init`` states, or the zero the startup code makes of none. Only text, and a list written
    for an object of no shape, leave it empty: neither has a value to show."""

    stated: Literal["array", "scalar", "text", "none"]
    """What the producer writes: the values themselves, one value standing for every element,
    text - which is no grid - or nothing, which the startup code zeroes."""

    axes: tuple[Axis, ...]
    unshown: str | None
    """The object whose numbers this grid cannot draw as they are, or ``None``: this one where its
    rows hold such a number, else the first of :attr:`axes` whose breakpoints hold one. A whole
    number past :data:`EXACT` reaches the page as the double nearest it, and one at it in a 64 bit
    integer is a value its cell cannot be set back to, so drawn, either would be a number nobody
    can keep: the page draws no grid of them and says why. A float in the file is a double
    already and is never one."""

    owner: str | None
    """The component the analysis reads the values from, and ``None`` where nothing produces
    this object at all - which is what tells a read-only grid nothing produces from one that
    more than one declaration does, where an owner is named and :attr:`file` is still ``None``."""

    file: str | None
    """The producing declaration's path, resolved and posix-separated; ``None`` where there is
    not exactly one producing declaration, which is a grid that can be read and not changed."""

    pointer: str | None
    """The producing declaration's own pointer - ``component.interface[N]`` - paired with
    :attr:`file` and ``None`` for the same reason. A finding about this object's ``init`` is
    filed at this pointer with ``.definition.init`` appended. Nothing reads it in production:
    :mod:`ddd.gui.api` takes each producing declaration's place from the index, so that a
    grid several declarations produce lists the findings at every one's ``init``."""


def grid_of(dictionary: DataDictionary, built: Index, name: str) -> Grid:
    """One object's grid, read from the resolved dictionary and the index.

    No document is read: every value here is already resolved, and where the change goes is
    the index's answer. Refused as :func:`_drawable` refuses, and drawn otherwise.
    """
    resolved = _drawable(dictionary.by_name, name)
    shape = tuple(resolved.shape)
    stated, rows = _laid_out(resolved.init, shape)
    axes = tuple(
        Axis(
            position=position,
            name=named,
            unit=dictionary.by_name[named].unit or "",
            breakpoints=_breakpoints(dictionary.by_name[named].init),
            conversion=dictionary.by_name[named].conversion,
        )
        for position in AXIS_REFERENCES
        if (named := resolved.references.get(position)) is not None and named in dictionary.by_name
    )
    sites = built.producers.get(name) or []
    # Exactly one, and a statement rather than a ternary: coverage.py registers no branch at
    # all for a conditional expression, which is exactly how `file`'s own `else None` arm went
    # untested here before - an `if`/`else` leaves both arms visible to the 100 % gate.
    #
    # Measured: the analysis's own producer - which `rows` and `owner` come from - and
    # `Index.producers[0]` need not be the same declaration when two of them produce one name,
    # so a file answered here could be a file whose numbers were never on screen. Nothing
    # produces it, or more than one thing does, comes to the same grid: read it, do not write
    # it. The values and the owner stay, because they are how a reader finds the second one.
    if len(sites) == 1:
        # Resolved, the spelling `ddd.variables` compares by and `_variable` publishes.
        file: str | None = sites[0].path.resolve().as_posix()
        # `Site.pointer` for a producer is always `…interface[N].definition` - `index()` builds
        # every one of them with "definition" as the literal suffix - but a finding's own
        # pointer is the declaration's, with `.definition.init` (or another key) appended to
        # it; stripped here so the two spellings share one convention rather than two.
        pointer: str | None = sites[0].pointer.removesuffix(".definition")
    else:
        file = None
        pointer = None
    return Grid(
        name=name,
        kind=str(resolved.kind),
        datatype=str(resolved.datatype),
        unit=resolved.unit or "",
        conversion=resolved.conversion,
        minimum=resolved.limits.min,
        maximum=resolved.limits.max,
        minimum_text=_limit_text(resolved.limits.min),
        maximum_text=_limit_text(resolved.limits.max),
        shape=shape,
        rows=rows,
        stated=stated,
        axes=axes,
        unshown=_unshown(name, resolved.datatype, rows, axes, dictionary),
        owner=resolved.owner,
        file=file,
        pointer=pointer,
    )


def grids_opening(dictionary: DataDictionary, names: Iterable[str]) -> frozenset[str]:
    """Which of ``names`` :func:`grid_of` draws a grid of, rather than refusing or answering values
    with no cell to draw: each asked what it asks before it draws one (:func:`_drawable`) and
    whether what its producer states has a cell (:func:`_states`), and nothing laid out. One
    mapping of the dictionary's objects by name serves every name, since a component's table asks
    this of each declaration it has a row for (:mod:`ddd.component_table`)."""
    objects = dictionary.by_name
    opening: set[str] = set()
    for name in names:
        try:
            resolved = _drawable(objects, name)
        except PlanRefusalError:
            continue
        if _states(resolved.init, tuple(resolved.shape))[1]:
            opening.add(name)
    return frozenset(opening)


def _drawable(objects: Mapping[str, ResolvedObject], name: str) -> ResolvedObject:
    """The object ``name``'s grid is drawn from, or every refusal of one :func:`grid_of` makes:
    ``not-found`` where ``objects`` - the dictionary's, by name - hold no such object, and
    ``invalid`` where its shape has more dimensions than a grid draws, or its init, or that of
    an axis it is laid against, has a list where a number belongs or a number where a row
    belongs (:func:`_fits`)."""
    resolved = objects.get(name)
    if resolved is None:
        raise PlanRefusalError("not-found", f"the project declares no '{name}'")
    shape = tuple(resolved.shape)
    if len(shape) > 2:
        # `dimensions: [2, 3, 4]` is ordinary DDD - the loader takes it and no check reports
        # it - and a grid is rows of cells and nothing deeper, which :attr:`Grid.rows`,
        # :func:`_laid_out` and :func:`_element` all assume. Refused where the page can draw
        # the sentence, rather than drawn a dimension short.
        raise PlanRefusalError(
            "invalid", f"'{name}' has {len(shape)} dimensions, and a grid draws at most two"
        )
    _fits(name, resolved.init, shape)
    for position in AXIS_REFERENCES:
        axis = objects.get(resolved.references.get(position) or "")
        if axis is not None:
            _fits(axis.name, axis.init, tuple(axis.shape))
    return resolved


def no_grid_because(
    built: Index, name: str, findings: FindingsByFile, cache: dict[Path, Document]
) -> str:
    """Why a name some declaration states has no grid, as a sentence: it is not in the resolved
    dictionary, which ``grid_of`` answers as no such name, and the project does declare it.

    A structured variable has no values of its own - they are its members' - and every other
    name left out is one the analysis dropped, which the finding that dropped it says: its own,
    or the one of a name it refers to, an axis dropped taking the curve over it along. A name
    left out with no finding to say so is told as that. Trusts ``name`` is one of
    ``built.declarations``, as the route checks before it asks.
    """
    declared = declarations_of(built, name, cache)
    for entry in declared:
        if entry.type_name is not None and kind_of(built, entry.type_name, cache) == "struct":
            return (
                f"'{name}' is a structure of type '{entry.type_name}', so its values are its "
                "members' and it has no grid of its own"
            )
    cause = _dropped_by(built, name, findings, cache, {name})
    if cause is None:
        return f"'{name}' is left out of the project's objects, and no finding says why"
    filed_on, finding = cause
    said = f"{finding.message} ({finding.check})"
    if filed_on == name:
        return f"'{name}' is left out of the project's objects by a finding: {said}"
    return (
        f"'{name}' is left out of the project's objects with '{filed_on}', which it refers to: "
        f"{said}"
    )


def _dropped_by(
    built: Index, name: str, findings: FindingsByFile, cache: dict[Path, Document], seen: set[str]
) -> tuple[str, Diagnostic] | None:
    """The first error filed on one of ``name``'s declarations, with the name it is filed on;
    failing that, the same asked of each axis the declarations refer to. ``seen`` keeps a
    reference that leads back to a name from being followed round."""
    declared = declarations_of(built, name, cache)
    for file in dict.fromkeys(entry.site.path for entry in declared):
        for shown, found in findings.on(file):
            if found.severity is Severity.ERROR and located_on(
                declared, shown, found, findings.resolve
            ):
                return name, found
    for entry in declared:
        document = read(entry.site.path, cache)
        for position in AXIS_REFERENCES:
            referred = document.value_at(f"{entry.site.pointer}.{position}")
            if not isinstance(referred, str) or referred in seen:
                continue
            seen.add(referred)
            cause = _dropped_by(built, referred, findings, cache, seen)
            if cause is not None:
                return cause
    return None


def _unshown(
    name: str,
    datatype: Datatype,
    rows: tuple[tuple[float, ...], ...],
    axes: tuple[Axis, ...],
    dictionary: DataDictionary,
) -> str | None:
    """:attr:`Grid.unshown`: the first of the object and its axes whose numbers the grid draws -
    its rows, their breakpoints - hold one it cannot draw (:func:`_unshowable`), each weighed by
    its own datatype."""
    drawn = [(name, datatype, [value for row in rows for value in row])]
    drawn += [
        (axis.name, dictionary.by_name[axis.name].datatype, list(axis.breakpoints)) for axis in axes
    ]
    for named, stored, values in drawn:
        if any(_unshowable(value, stored) for value in values):
            return named
    return None


def _limit_text(limit: float) -> str | None:
    """A limit in its own digits where the page could not print it from its double, a whole
    number past :data:`EXACT`, else ``None``. A float is a double already, and a whole number up
    to 2^53 prints as itself; past it the double is another number, or prints as one -
    ``2**63`` as ``9223372036854776000``."""
    if isinstance(limit, int) and abs(limit) > EXACT:
        return str(limit)
    return None


def _unshowable(value: float, datatype: Datatype) -> bool:
    """Whether the page cannot draw ``value`` as the number it is and have its cell set back to it:
    a whole number past :data:`EXACT`, which reaches the page as the double nearest it, or one at
    it in a 64 bit integer, which :func:`_acceptable` refuses a value at it. A float is a double
    already, and is never one."""
    if not isinstance(value, int):
        return False
    if datatype in WIDE:
        return abs(value) >= EXACT
    return abs(value) > EXACT


def limits_refusal(raw: str, datatypes: Iterable[object]) -> str | None:
    """The sentence ``limits`` stated as ``raw`` are refused with where they would give a 64 bit
    integer among ``datatypes`` a bound at or past :data:`EXACT`, written as a whole number or as a
    float - which the page may have rounded, as it may a value :func:`_acceptable` refuses - or
    ``None``.

    The route refuses what the page sends; a range written in the file holds its bounds exactly,
    and the panel shows them as written. ``raw`` is json text the route's query has read already,
    and ``datatypes`` are the declarations' own, as their files state them: what is no datatype
    is no 64 bit integer either.
    """
    wide = next((d for d in datatypes if isinstance(d, str) and d in WIDE), None)
    limits = json.loads(raw)
    if wide is None or not isinstance(limits, dict):
        return None
    for bound in (limits.get("min"), limits.get("max")):
        # However it is written: a float's spelling, ``1e+21``, is a whole number at or past 2^53
        # as much as its digits are, and was let through where they were refused.
        if isinstance(bound, int | float) and abs(bound) >= EXACT:
            side = "-" if bound < 0 else ""
            return (
                f"{bound} is at or past {side}2^53, where the page cannot hold every whole number "
                f"exactly, so no limit of a {wide} is set to it here"
            )
    return None


def _fits(name: str, init: InitValue | None, shape: tuple[int, ...]) -> None:
    """Refuse an init a grid has no place for: a list where a number belongs, or a number where a
    row belongs - in the object's own rows, or in an axis's breakpoints.

    The loader keeps an init whatever its shape, and the analysis finds one that does not fit
    ``init-invalid`` and still resolves the project. Laid out regardless, an element of either
    kind reached :class:`Grid` where the other belongs, and the answer failed to be built: a
    ``500``. Nothing else is judged. A short or a ragged init is drawn as written: the finding
    says what is wrong with it, and setting cells or pasting a table - the plans this grid is
    read for - is how the page repairs it, which a refusal here would close; the variable
    panel's own settle of ``dimensions`` can leave an init short. A whole scalar fills every
    cell, text is no grid at all, and an object of no shape has no cell to lay any of its init
    out in."""
    if not isinstance(init, tuple):
        return
    if not shape:
        return
    problem = _misplaced(init, shape)
    if problem is not None:
        raise PlanRefusalError(
            "invalid", f"'{name}' is initialised with values that do not fit its shape: {problem}"
        )


def _misplaced(
    values: tuple[InitElement, ...], shape: tuple[int, ...], path: str = ""
) -> str | None:
    """The first element of ``values`` a grid of ``shape`` has no place for, or ``None``: in a
    shape of two dimensions a row belongs at each element, and in a row a number. Said in the
    words :func:`~ddd.models.objects.check_shape` - the analysis's own judge - says it of that
    element, which a kind out of place always gives one. How many elements there are is not
    judged, so a short row is still a row."""
    for index, element in enumerate(values):
        at = f"{path}[{index}]"
        if len(shape) > 1:
            if not isinstance(element, tuple):
                return check_shape(element, shape[1:], at)
            problem = _misplaced(element, shape[1:], at)
            if problem is not None:
                return problem
        elif isinstance(element, tuple):
            return check_shape(element, (), at)
    return None


def _breakpoints(init: InitValue | None) -> tuple[float, ...]:
    """An axis's own raw values, laid out flat: what its breakpoints are.

    An axis's ``init`` is, in practice, always the array of its points - but the type it
    shares with every other object also allows a scalar, text or none of them, none of
    which describes a breakpoint. Only the array arm does, and an axis is always one
    dimensional, so every element of it is a scalar rather than a further nested list -
    which the cast tells mypy, ``InitElement`` allowing nesting only a curve or a map states.

    ``list | tuple``, as :func:`_laid_out` reads the very same value: one guard answering an
    array's breakpoints and the other answering none for it would be two answers to what an
    array is, and this is the side that fails open - an empty header over a grid of no cells.
    """
    return tuple(cast(Iterable[float], init)) if isinstance(init, list | tuple) else ()


def _states(
    init: InitValue | None, shape: tuple[int, ...]
) -> tuple[Literal["array", "scalar", "text", "none"], bool]:
    """What the producer states of an object of ``shape``, and whether the grid has a cell for it.

    Text is no grid of numbers, and a list written for an object of no shape, which
    ``init-invalid`` reports, has no value to show: neither has a cell to draw. Everything else has
    one, an object of no shape being one cell. :func:`_laid_out` lays the values out by this, and
    :func:`grids_opening` asks the same of what a grid would draw, so that the two cannot differ.
    """
    if isinstance(init, str):
        return "text", False
    if not shape:
        if init is None:
            return "none", True
        return "scalar", not isinstance(init, tuple)
    if init is None:
        return "none", True
    if isinstance(init, list | tuple):
        return "array", True
    return "scalar", True


def _laid_out(
    init: InitValue | None, shape: tuple[int, ...]
) -> tuple[Literal["array", "scalar", "text", "none"], tuple[tuple[float, ...], ...]]:
    """What the producer states, and the rows it comes to.

    A shapeless object - a plain measurement or parameter, most of a project - is one cell: its
    value, or the zero the startup code makes of none, as one row of one, which never reaches
    :func:`_filled`, which assumes at least one dimension to index. A boolean's ``true`` is the
    count 1 it is stored as. Text, and a list written for an object of no shape, have no cell
    (:func:`_states`), and no row is drawn for them.
    """
    stated, cells = _states(init, shape)
    if not cells:
        return stated, ()
    if not shape:
        if init is None:
            return stated, ((0,),)
        return stated, ((int(init) if isinstance(init, bool) else cast(float, init),),)
    if stated == "none":
        return stated, _filled(0, shape)
    if stated == "array":
        # A grid is never more than one row of one more level - what Grid.rows itself
        # assumes; InitElement's deeper nesting is for a shape `grid_of` has already refused
        # before anything reaches here.
        if len(shape) == 1:
            return stated, (tuple(cast(Iterable[float], init)),)
        return stated, tuple(tuple(row) for row in cast(Iterable[Iterable[float]], init))
    return stated, _filled(cast(float, init), shape)


def _filled(scalar: float, shape: tuple[int, ...]) -> tuple[tuple[float, ...], ...]:
    if len(shape) == 1:
        return (tuple([scalar] * shape[0]),)
    return tuple(tuple([scalar] * shape[1]) for _ in range(shape[0]))


def set_cell(
    dictionary: DataDictionary,
    built: Index,
    name: str,
    at: str,
    raw: float,
    cache: dict[Path, Document],
) -> Plan:
    """What setting one element takes.

    One ``set`` at the element's own pointer - ``…definition.init[2]`` for a curve,
    ``…init[1][3]`` for a map - so that changing one cell of a sixteen by sixteen map changes
    one line rather than reprinting two hundred and fifty six numbers. Where the array is not
    written yet, because the producer states one value for every element or states none at
    all, the whole ``init`` is written instead and the preview shows the object gaining it. So
    is one the array of which is too short to hold the cell: the cell past its end is set, the
    elements before it that the array lacks being zeros, as the startup code makes them.

    A shapeless object - a plain measurement or a parameter, most of a project - is a grid of
    one cell, taken at no element (``at`` is empty): one ``set`` at the declaration's own
    ``init``, added where it states none, the preview showing the object gaining it. What has no
    value to show - text, and a list written for an object of no shape - has no cell for a value
    to sit in, refused here before ``at`` is checked against the empty shape.

    Refused where the object is an axis whose points rise and the cell would leave them not
    rising (:func:`_rising_kept`), and while the producing declaration's file no longer holds it
    where the index found it (:func:`_in_place`): the cell set there would be another
    declaration's.
    """
    grid = grid_of(dictionary, built, name)
    if not grid.shape and not grid.rows:
        raise PlanRefusalError("invalid", f"'{name}' has no cell for a value to sit in")
    if grid.stated == "text":
        raise PlanRefusalError("invalid", f"'{name}' is initialised with text, not with a grid")
    sites = built.producers.get(name) or []
    if not sites:
        raise PlanRefusalError("invalid", f"nothing produces '{name}', so it has no values to set")
    if len(sites) > 1:
        # The two causes of a read-only grid say different things, because only one of them is
        # true at a time: here two declarations do produce it, and the refusal is that neither
        # of them is *the* file - the analysis reads one of them for the values and the index
        # need not name the same one first.
        raise PlanRefusalError(
            "invalid",
            f"'{name}' is produced in more than one place, so there is no one file to set it in",
        )
    found = _element(at, grid.shape)
    datatype = Datatype(grid.datatype)
    _acceptable(raw, datatype, name)
    raw = _written(raw, datatype)
    if grid.kind == ObjectKind.AXIS:
        _rising_kept(grid, datatype, _points_after(grid, datatype, [(found[0], raw)]))
    site = sites[0]
    _in_place(site, name, cache)
    if not grid.shape:
        # The scalar's own pointer: its value is its ``init``, whether it is stated or not.
        operation = Operation("set", f"{site.pointer}.init", json.dumps(raw))
        return Plan((PlannedEdit(site.path, (operation,)),))
    written = read(site.path, cache).value_at(f"{site.pointer}.init")
    if _has_cell(written, found):
        operation = Operation("set", f"{site.pointer}.init{at}", json.dumps(raw))
    else:
        # The array is not written yet, or is shorter than the shape: written whole, a short
        # one filled out with zeros - what the startup code makes of the elements it lacks.
        rows = _filled_out(grid.rows, grid.shape, datatype)
        whole: list[float] | list[list[float]]
        if len(grid.shape) == 1:
            # A one dimensional object is one row, so its only index is the column.
            row, column = 0, found[0]
            whole = rows[0]
        else:
            row, column = found
            whole = rows
        rows[row][column] = raw
        operation = Operation("set", f"{site.pointer}.init", json.dumps(whole))
    return Plan((PlannedEdit(site.path, (operation,)),))


def set_cells(
    dictionary: DataDictionary,
    built: Index,
    name: str,
    cells: Sequence[tuple[str, float]],
    cache: dict[Path, Document],
) -> Plan:
    """What setting several elements at once takes: the cells typed into the page's grid, each
    given as :func:`set_cell` takes one, its element and its raw count, in the grid's order.

    One edit, a ``set`` at each element's own pointer: what nobody typed stays as the file writes
    it - its spellings, ``3.0`` as ``3.0``, its layout, and a value its datatype cannot hold,
    which the analysis reports and this leaves alone - and a block too long for its table to be
    sent in one request takes its cells all the same. Where the array is not written yet, or is
    too short to hold one of the cells, the whole ``init`` is written instead, as :func:`set_cell`
    writes it for one cell, every cell given set over the values the file states. A cell given
    twice is set to the value given last, as the edit engine makes two sets of one pointer.

    Refused as :func:`set_cell` refuses one cell, and in the same order: no shape, text, no
    producer or more than one; then an element of another number of indices than the shape's,
    which names no element of the object at all (:func:`_indices`); then every cell past the end
    of the shape and every value its datatype cannot hold, each named with its own reason as
    :func:`set_values` names a table's (:func:`_all_of_them`); then the points of an axis that
    rise, left not rising by the cells together (:func:`_rising_kept`); then a producing
    declaration no longer where the index found it (:func:`_in_place`).
    """
    grid = grid_of(dictionary, built, name)
    if not grid.shape:
        raise PlanRefusalError("invalid", f"'{name}' has no cell for a value to sit in")
    if grid.stated == "text":
        raise PlanRefusalError("invalid", f"'{name}' is initialised with text, not with a grid")
    sites = built.producers.get(name) or []
    if len(sites) != 1:
        raise PlanRefusalError("invalid", _no_single_producer(name, sites))
    found = [(_indices(at, grid.shape), at, raw) for at, raw in cells]
    datatype = Datatype(grid.datatype)
    offenders: list[tuple[str, str]] = []
    for element, at, raw in found:
        row, column = (0, element[0]) if len(grid.shape) == 1 else element
        label = _element_label(row, column, grid.shape)
        if _past(element, grid.shape):
            offenders.append((label, f"'{at}' is past the end of this object"))
            continue
        try:
            _acceptable(raw, datatype, name)
        except PlanRefusalError as refused:
            offenders.append((label, refused.message))
    if offenders:
        raise PlanRefusalError("invalid", _all_of_them(offenders, name))
    if grid.kind == ObjectKind.AXIS:
        cells_set = [(element[0], raw) for element, _, raw in found]
        _rising_kept(grid, datatype, _points_after(grid, datatype, cells_set))
    site = sites[0]
    _in_place(site, name, cache)
    written = read(site.path, cache).value_at(f"{site.pointer}.init")
    if all(_has_cell(written, element) for element, _, _ in found):
        operations = tuple(
            Operation(
                "set",
                f"{site.pointer}.init" + "".join(f"[{index}]" for index in element),
                json.dumps(_written(raw, datatype)),
            )
            for element, _, raw in found
        )
        return Plan((PlannedEdit(site.path, operations),))
    rows = _filled_out(grid.rows, grid.shape, datatype)
    for element, _, raw in found:
        row, column = (0, element[0]) if len(grid.shape) == 1 else element
        rows[row][column] = _written(raw, datatype)
    whole: list[float] | list[list[float]] = rows[0] if len(grid.shape) == 1 else rows
    operation = Operation("set", f"{site.pointer}.init", json.dumps(whole))
    return Plan((PlannedEdit(site.path, (operation,)),))


def _element_label(row: int, column: int, shape: tuple[int, ...]) -> str:
    """``element 3``, ``element 2, 4`` - one-based, the spelling the undo strip already uses.

    One-based because the reader is looking at a breakpoint and not at an index, and the same
    words ``valueLabel`` puts in "Undo element 3 of CurveA".
    """
    if len(shape) == 1:
        return f"element {column + 1}"
    return f"element {row + 1}, {column + 1}"


def set_values(
    dictionary: DataDictionary,
    built: Index,
    name: str,
    rows: Sequence[Sequence[float]],
    cache: dict[Path, Document],
) -> Plan:
    """What replacing every value of an object takes: one ``set`` of the whole ``init``.

    The whole table at once, rather than a cell at a time, is what makes a pasted calibration one
    edit and one entry in the undo stack. The shape is checked here as well as on the page,
    because the page is not the only thing that can call this.

    It always writes the whole ``init``, so where :func:`set_cell` reads whether the file already
    holds an array, this reads one thing alone through ``cache``: whether the producing
    declaration is still where the index found it (:func:`_in_place`), the table pasted over
    another declaration's values otherwise. A table that would leave the points of an axis that
    rise not rising is refused before that (:func:`_rising_kept`).
    """
    grid = grid_of(dictionary, built, name)
    # Shape before text, the order :func:`set_cell` asks them in: an object that is both - a
    # scalar whose init is a string - would otherwise be told two different things depending on
    # which way a reader reached it.
    if not grid.shape:
        raise PlanRefusalError("invalid", f"'{name}' has no cell for a value to sit in")
    if grid.stated == "text":
        raise PlanRefusalError("invalid", f"'{name}' is initialised with text, not with a grid")
    sites = built.producers.get(name) or []
    if len(sites) != 1:
        raise PlanRefusalError("invalid", _no_single_producer(name, sites))
    wanted = (1, grid.shape[0]) if len(grid.shape) == 1 else (grid.shape[0], grid.shape[1])
    given = (len(rows), len(rows[0]) if rows else 0)
    # Ragged first, and in a sentence of its own: measured against `wanted` alone, a block of
    # four rows of six with a short row in the middle reads "takes 4 rows of 6, and this is 4
    # rows of 6" - the same shape printed twice, since `given`'s width is the first row's. What
    # is wrong with such a block is not its shape but that it has none.
    if any(len(row) != len(rows[0]) for row in rows):
        raise PlanRefusalError(
            "invalid",
            f"'{name}' takes {_table(wanted)} values, and this block's rows are not all the "
            "same length",
        )
    if given != wanted:
        raise PlanRefusalError(
            "invalid",
            f"'{name}' takes {_table(wanted)} values, and this is {_table(given)}",
        )
    datatype = Datatype(grid.datatype)
    offenders = []
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            try:
                _acceptable(value, datatype, name)
            except PlanRefusalError as refused:
                offenders.append((_element_label(r, c, grid.shape), refused.message))
    if offenders:
        raise PlanRefusalError("invalid", _all_of_them(offenders, name))
    written = [[_written(value, datatype) for value in row] for row in rows]
    if grid.kind == ObjectKind.AXIS:
        _rising_kept(grid, datatype, written[0])
    site = sites[0]
    _in_place(site, name, cache)
    whole: list[float] | list[list[float]] = written[0] if len(grid.shape) == 1 else written
    operation = Operation("set", f"{site.pointer}.init", json.dumps(whole))
    return Plan((PlannedEdit(site.path, (operation,)),))


def _table(shape: tuple[int, int]) -> str:
    """``1 row of 6``, ``4 rows of 6`` - how a block is counted, in both languages.

    The word "values" is left to whichever sentence wants it, so that this reads in the refusal
    and in the page's hint alike; `table` in ``objectValues.ts`` spells it the same way.
    """
    rows, columns = shape
    return f"{rows} row{'' if rows == 1 else 's'} of {columns}"


def _no_single_producer(name: str, sites: Sequence[object]) -> str:
    """Why a read-only grid cannot take a table, in the words part 8 refuses a cell with.

    Both sentences are ``set_cell``'s own, word for word, and the page's ``readOnlyNote``
    spells the same two: one condition said in three places wants one wording, and the
    multi-producer one here was the only one of the three saying it differently.
    """
    if not sites:
        return f"nothing produces '{name}', so it has no values to set"
    return f"'{name}' is produced in more than one place, so there is no one file to set it in"


def _all_of_them(offenders: Sequence[tuple[str, str]], name: str) -> str:
    """Every element that failed, up to five, with its own reason, then how many more.

    ``_acceptable``'s own message is quoted whole rather than reshaped into this sentence:
    reshaping only ever matched one phrasing, "... does not fit into ...", and broke - or for
    ``rounds_to_zero``, inverted - every other refusal ``_acceptable`` raises.

    Quoted once per offender, not once for the block: a table can be wrong in several ways at
    once - a physical column pasted into a grid left in raw gives both out-of-range counts and
    fractional ones - and one reason lent to every element named is false of most of them.
    Repeating the same sentence for elements that do fail the same way is the price of that,
    and the cheaper of the two mistakes: a reader sent to a cell to fix something that cell
    does not have is sent twice.

    Semicolons separate the clauses because a two-dimensional label carries a comma of its own
    ("element 1, 2"), and the one conjunction in the sentence is the last clause's "and N
    more", so the two never compete to be read as the same list's.
    """
    if len(offenders) == 1:
        label, message = offenders[0]
        return f"{label} of '{name}' is refused: {message}"
    clauses = [f"{label} because {message}" for label, message in offenders[:5]]
    if len(offenders) > 5:
        clauses.append(f"and {len(offenders) - 5} more")
    return f"{len(offenders)} elements of '{name}' are refused: {'; '.join(clauses)}"


def _has_cell(written: object, found: tuple[int, ...]) -> bool:
    """Whether the ``init`` a producer writes - a list, or whatever else it is - holds the cell at
    ``found`` (its column alone, for one row): the one place an element is set where it stands."""
    if not isinstance(written, list):
        return False
    if len(found) == 1:
        return found[0] < len(written)
    row = written[found[0]] if found[0] < len(written) else None
    return isinstance(row, list) and found[1] < len(row)


def _filled_out(
    rows: tuple[tuple[float, ...], ...], shape: tuple[int, ...], datatype: Datatype
) -> list[list[float]]:
    """``rows`` as lists, each row and the rows themselves taken to the shape with zeros, written
    as the datatype writes them (:func:`_written`) - a float's as one, a boolean's as ``false``; one
    longer than the shape is left as it is, for its own finding to say so."""
    filled = [list(row) for row in rows]
    width = shape[-1]
    zero = _written(0, datatype)
    for row in filled:
        row.extend([zero] * (width - len(row)))
    while len(filled) < shape[0] and len(shape) > 1:
        filled.append([zero] * width)
    return filled


def _written(raw: float, datatype: Datatype) -> float:
    """``raw`` as its datatype's value is written: a float's as a float, ``3.0`` for the ``3`` the
    page sends - and ``1e+19`` for ``10000000000000000000``, a whole number past :data:`EXACT` that
    :func:`_unshowable` would otherwise mark as one the grid cannot show, though a float holds it
    as it is - and a boolean's as ``true`` or ``false`` for the count 1 or 0 the page sends, so that
    a file's ``false`` set to 1 and back reads ``true`` and then ``false``, where it was written
    ``1`` and then ``0``. Any other datatype's as it was given."""
    if datatype is Datatype.BOOLEAN:
        return bool(raw)
    return float(raw) if datatype.is_float else raw


def _points_after(
    grid: Grid, datatype: Datatype, cells: Sequence[tuple[int, float]]
) -> list[float]:
    """An axis's points as its ``init`` states them once ``cells`` - each a column and the raw
    count given for it - are set the way :func:`set_cell` and :func:`set_cells` set them: each
    where it stands while the init holds every one of them, and otherwise the whole init written
    out to the shape with the zeros the startup code makes (:func:`_filled_out`)."""
    listed = list(grid.rows[0])
    if all(column < len(listed) for column, _ in cells):
        points = listed
    else:
        points = _filled_out(grid.rows, grid.shape, datatype)[0]
    for column, raw in cells:
        points[column] = _written(raw, datatype)
    return points


def _rising_kept(grid: Grid, datatype: Datatype, after: Sequence[float]) -> None:
    """Refuse a change that would leave the points of an axis not rising where they rose before
    it, in the sentence ``init-invalid`` files of such points (1:M4).

    They rose before it where every point the axis has - a cell its init does not state being the
    zero the startup code makes of it (:func:`_filled_out`) - is one its storage holds
    (:func:`~ddd.models.common.init_problem`) and stands above the one before it
    (:func:`~ddd.models.common.first_fall`). ``after`` is the points the init states once the
    change is made, which the check weighs: refused, they are the finding it would file of them
    (:func:`ddd.analysis.points_not_rising`). An axis whose points did not rise - written falling
    or standing still, filled by a scalar, short of points whose zeros do not rise, or holding a
    point its storage does not hold - is mended a cell at a time, whatever each cell leaves.
    """
    before = _filled_out(grid.rows, grid.shape, datatype)[0]
    if any(init_problem(point, datatype) is not None for point in before):
        return
    if first_fall(before) is not None:
        return
    refused = points_not_rising(grid.name, after)
    if refused is not None:
        raise PlanRefusalError("invalid", refused)


def _indices(at: str, shape: tuple[int, ...]) -> tuple[int, ...]:
    """The indices ``at`` names - ``[2]``, or ``[1][3]`` - one for each of the shape's dimensions,
    whether or not they fall inside it. Each is in brackets, as the pointer the edit is made at
    writes them: ``1`` is no element, where read as one it planned a key of its own, ``init1``."""
    parts = ELEMENT_INDEX.findall(at) if ELEMENT_INDICES.fullmatch(at) else []
    if len(parts) != len(shape):
        raise PlanRefusalError("invalid", f"'{at}' is not an element of this object")
    return tuple(int(piece) for piece in parts)


def _past(found: tuple[int, ...], shape: tuple[int, ...]) -> bool:
    """Whether the element at ``found`` lies past the end of the shape in any dimension."""
    return any(index >= size for index, size in zip(found, shape, strict=True))


def _element(at: str, shape: tuple[int, ...]) -> tuple[int, ...]:
    """The indices ``at`` names (:func:`_indices`), checked against the shape."""
    found = _indices(at, shape)
    if _past(found, shape):
        raise PlanRefusalError("invalid", f"'{at}' is past the end of this object")
    return found


def _in_place(site: Site, name: str, cache: dict[Path, Document]) -> None:
    """Refuse a change of ``name``'s values while the declaration the index recorded producing
    it, at ``site``, no longer names it, its file read as it now stands: a declaration put in
    above it or taken out moves it, and an ``init`` set at the recorded place would be another's.
    The question :func:`ddd.variables.declarations_of` asks of a declaration before it reads one.
    ``stale``: the next analysis reads the file again, and the plan asked then is made where the
    declaration now is."""
    moved = drift((Site(site.path, f"{site.pointer}.name"),), name, cache)
    if moved:
        raise PlanRefusalError(
            "stale", changed_since(moved, f"the values of '{name}' cannot be set")
        )


def _acceptable(raw: float, datatype: Datatype, name: str) -> None:
    """What an init value is refused for, in the words the check refuses it with.

    Which way a value is wrong for its storage is :func:`~ddd.models.common.init_problem`'s, the
    rule ``ddd.analysis``'s own init check sorts an ``init`` by: the rule a value is written by is
    the rule it is read back by, and only the words are this module's. The object's limits are
    deliberately not weighed - the analysis weighs an init against them only to warn
    (``init-outside-limits``), the storage holding the value, and a grid stricter than ``ddd
    check`` would leave cells a person wrote by hand that it could not edit.

    One refusal is stricter than the check, and on purpose: a 64 bit integer is refused a whole
    number at or past :data:`EXACT`, which ``ddd check`` takes. The number the page sends there
    may be another it rounded - ``2**53`` stands for ``2**53 + 1`` too - and nothing here can tell
    which was meant. What it costs is the cells it leaves: a value past 2^53 is set in the
    file, and the grid holding one says it cannot show it. Asked after the rule, so that a
    number the datatype cannot hold at all is still refused as not fitting.
    """
    way = init_problem(raw, datatype)
    if way is not None:
        raise PlanRefusalError("invalid", _refused_for(way, raw, datatype, name))
    if datatype.is_integer and abs(raw) >= EXACT:
        # Only a 64 bit integer reaches this: a narrower one holds no number this large, and
        # is refused it above as not fitting.
        raise PlanRefusalError(
            "invalid",
            f"{raw} is at or past {'-' if raw < 0 else ''}2^53, where the page cannot hold every "
            f"whole number exactly, so no {datatype.value} is set to it here",
        )


def _refused_for(way: InitProblem, raw: float, datatype: Datatype, name: str) -> str:
    """What :func:`_acceptable` says of ``raw`` wrong for its storage in ``way``: every way is one
    sentence for a ``boolean``, which holds a truth value and nothing else, as the check says it."""
    if datatype is Datatype.BOOLEAN:
        return f"{raw!r} is not a valid bool"
    if way is InitProblem.TRUTH_VALUE:
        return (
            f"{json.dumps(raw)} is written as a truth value, but '{name}' has the numeric "
            f"datatype {datatype.value}"
        )
    if way is InitProblem.FRACTION:
        return (
            f"{raw!r} is written as a fractional number, but '{name}' has the integer "
            f"datatype {datatype.value}"
        )
    if way is InitProblem.OUT_OF_RANGE:
        info = datatype.info
        return f"{raw} does not fit into {datatype.value} ({info.raw_min} .. {info.raw_max})"
    return f"{raw} rounds to zero in {datatype.value}"
