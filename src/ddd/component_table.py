"""The rows ``GET /api/component`` answers for the table of a component in ``ddd gui``, one for
each declaration of its interface.

Transport-neutral, like :mod:`ddd.project_types` beside it: nothing here knows about http or the
session. Each row is read from the component's file as it stands, each declaration as the
variable's panel reads one (:func:`ddd.variables.declared_at`).

One field is put together here: the shape text (:attr:`DeclarationRow.shape`). Its rule moved
here from the page's table, and this module is its one home. Every other field is asked of the
code that already answers it: the unit a declaration means, of that same reading
(:meth:`ddd.variables.Declared.says`); how its dimensions are spelled, and whether the type it
names is a scalar one, of the Types tab's (:func:`ddd.project_types.dimension_texts`,
:func:`ddd.project_types.listed_kind`); and whether its values page draws a grid, of what the code
drawing one makes of it (:func:`ddd.object_values.grids_opening`, as
:func:`~ddd.object_values.grid_of` answers ``GET /api/values``).

That flag says ``GET /api/values`` answers with a grid that has a cell to draw: not a refusal,
not text, and with a shape or a row to lay cells in. So a row has none while the project has no
dictionary, where an init does not fit its shape or the analysis dropped the declaration, for a
text init or a list for a declaration of no shape, and for a curve over a structure; and it has
none without the shape text that is the button's label. A grid holding a whole number the page
cannot show exactly (at or past 2^53) is still a grid with cells, so it opens and says why it
draws none (``Grid.unshown``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

from ddd.declaration_plans import INTERFACE
from ddd.models.objects import COUNTED_KINDS, STORAGE_NAMES
from ddd.object_values import grids_opening
from ddd.project_types import dimension_texts, listed_kind
from ddd.ranges import Document, read
from ddd.variables import Declared, declared_at

if TYPE_CHECKING:
    from ddd.ir import DataDictionary
    from ddd.lsp.navigation import Index

_TIMES: Final = " \N{MULTIPLICATION SIGN} "
"""What joins the dimensions of a shape spelled as text: a multiplication sign between two
spaces, as the page spells the shape of a type's member."""


@dataclass(frozen=True, slots=True)
class DeclarationRow:
    """One row of a component's table: a declaration of its interface, as its file states it."""

    pointer: str
    """Where it is in its file, ``component.interface[N]``: the place a finding on it is filed
    under."""

    scope: str | None
    """The ``scope`` the entry states - ``input``, ``output`` or ``local`` in a file that loads;
    ``None`` where it states no text there."""

    name: str | None
    """The ``name`` its definition states; ``None`` where that is no text, which no grid is
    asked of."""

    kind: str | None
    """The ``kind`` its definition states; ``None`` where it states no text there."""

    type: str | None
    """What its storage is named: the ``datatype`` it states, or the ``typename``, a definition
    stating one of the two (:data:`~ddd.models.objects.STORAGE_NAMES`); ``None`` for neither."""

    unit: str
    """The unit it means: its own, or the one the type it names fixes, as the variable's panel
    reads it (:meth:`~ddd.variables.Declared.says`); ``""`` for none."""

    shape: str | None
    """Its shape as text. Its ``dimensions``, each spelled as the Types tab spells a member's
    (:func:`~ddd.project_types.dimension_texts`) and joined by :data:`_TIMES`; for a kind with
    axis points, which states none (:data:`~ddd.models.objects.COUNTED_KINDS`), the kind's own
    word; ``scalar`` for a number of no dimensions, its storage a ``datatype`` or a type the Types
    tab lists as a scalar one (:func:`~ddd.project_types.listed_kind`); and ``None`` otherwise: a
    structure, an external type, a type no longer where the index recorded it, or no storage at
    all."""

    grid: bool
    """Whether ``GET /api/values`` answers with a grid that has a cell to draw of it (not a
    refusal, not text, with a shape or a row: :func:`~ddd.object_values.grids_opening`); never
    where the project did not resolve, nor where :attr:`shape` is ``None``, a button having no
    label then. A whole number the page cannot show exactly does not take it away: the grid
    still opens and says why it draws none."""

    description: str
    """What the declaration says it is; ``""`` where it says nothing."""


@dataclass(frozen=True, slots=True)
class ComponentTable:
    """What ``GET /api/component`` answers of a component's file: its name and its rows."""

    name: str | None
    """The name the component states; ``None`` where it states none."""

    rows: tuple[DeclarationRow, ...]
    """One for each entry of its interface, in the file's order."""


def component_table(
    built: Index, dictionary: DataDictionary | None, file: Path, cache: dict[Path, Document]
) -> ComponentTable:
    """The table of the component ``file`` holds, read through ``cache``: of the document it
    holds of ``file`` where it holds one, else of the file as it stands now. ``dictionary`` is the
    project's resolved one, or ``None`` where it did not resolve, which draws no grid at all, as
    ``GET /api/values`` then draws none."""
    document = read(file, cache)
    entries = document.value_at(INTERFACE)
    count = len(entries) if isinstance(entries, list) else 0
    pointers = [f"{INTERFACE}[{index}]" for index in range(count)]
    named = [
        name
        for pointer in pointers
        if (name := _text(document.value_at(f"{pointer}.definition.name"))) is not None
    ]
    opening = frozenset() if dictionary is None else grids_opening(dictionary, named)
    return ComponentTable(
        name=_text(document.value_at("component.name")),
        rows=tuple(_row(built, file, pointer, opening, cache) for pointer in pointers),
    )


def _row(
    built: Index, file: Path, pointer: str, opening: frozenset[str], cache: dict[Path, Document]
) -> DeclarationRow:
    """The entry of the interface at ``pointer``, as its row shows it."""
    document = read(file, cache)
    definition = f"{pointer}.definition"

    def stated(key: str) -> str | None:
        return _text(document.value_at(f"{definition}.{key}"))

    declared = declared_at(built, file, definition, cache)
    name = stated("name")
    kind = stated("kind")
    numeric = stated("datatype") is not None or (
        declared.type_name is not None and listed_kind(built, declared.type_name, cache) == "scalar"
    )
    shape = _shape(document.value_at(f"{definition}.dimensions"), kind, numeric=numeric)
    return DeclarationRow(
        pointer=pointer,
        scope=_text(document.value_at(f"{pointer}.scope")),
        name=name,
        kind=kind,
        type=next((text for key in STORAGE_NAMES if (text := stated(key)) is not None), None),
        unit=_unit(declared),
        shape=shape,
        # A button needs its label: a row with no shape text opens nothing.
        grid=shape is not None and name in opening,
        description=stated("description") or "",
    )


def _unit(declared: Declared) -> str:
    """The unit ``declared`` means, its own or its type's, as text: ``""`` for none."""
    raw = declared.says("unit")
    # A value's text in a document that parsed, so json that reads back.
    unit = None if raw is None else json.loads(raw)
    return unit if isinstance(unit, str) else ""


def _shape(dimensions: object, kind: str | None, *, numeric: bool) -> str | None:
    """:attr:`DeclarationRow.shape`, of a declaration stating ``dimensions`` and ``kind`` as they
    are written, its storage a number or not (``numeric``)."""
    spelled = dimension_texts(dimensions)
    if spelled:
        return _TIMES.join(spelled)
    if kind in COUNTED_KINDS:
        return kind
    if numeric:
        return "scalar"
    return None


def _text(value: object) -> str | None:
    """``value`` where it is text, else ``None``."""
    return value if isinstance(value, str) else None
