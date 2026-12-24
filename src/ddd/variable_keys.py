"""What each key of a variable offers the panel of ``ddd gui``.

The panel settles one key of a variable at a time, on every declaration of it at once. What it
may offer for a key is the loader's own knowledge - which kinds carry which key, which of them
have to state it, what is already in play, and what a name may be - so it is worked out here,
once, and the page draws what it is given. No GUI and no HTTP: :mod:`ddd.gui.api` turns these
into the shape ``GET /api/variable`` answers, and offers a scalar type's keys the same way in
``GET /api/type``; :mod:`ddd.declaration_plans` asks the same offer of every key a new
declaration's form shows (:func:`ddd.declaration_plans.form_for`), which
``GET /api/declarable`` answers.

The values are raw json text throughout, as everywhere else in this interface: what the file
says, spelled the way it says it, which is what :func:`ddd.lsp.edits.settle` compares and what
an edit writes back.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from ddd.lsp.edits import DEFERRED_KEYS
from ddd.lsp.navigation import Index
from ddd.models import definition_keys
from ddd.models.common import Datatype
from ddd.models.component import Scope
from ddd.models.objects import ObjectKind, storage_keys
from ddd.value_identity import same_value
from ddd.variables import Declared

KEY_ORDER: Final = (
    "datatype",
    "typename",
    "unit",
    "conversion",
    "limits",
    "dimensions",
    "size",
    "volatile",
    "axis",
    "x_axis",
    "y_axis",
    "input",
)
"""Every key of :data:`ddd.lsp.edits.PROPAGATED_KEYS`, in the order a definition spells them:
what it is made of, what it means, what shape it has, and what it refers to.

An order rather than the frozenset itself, because an answer has to list them somehow and a
page cannot sort what it does not understand. The page groups the rows it draws - what the
declarations disagree about first - and keeps this order inside each group.
"""

DATATYPES: Final = tuple(datatype.value for datatype in Datatype)
"""The eleven names a ``datatype`` may be, from the models rather than a copy of them."""

EDITORS: Final = {
    "datatype": "datatype",
    "typename": "typename",
    "unit": "unit",
    "conversion": "none",
    "limits": "limits",
    "dimensions": "none",
    "size": "size",
    "volatile": "volatile",
    "axis": "name",
    "x_axis": "name",
    "y_axis": "name",
    "input": "name",
}
"""Which field the page offers beside the values already in play, per key.

``none`` is not "nothing may be chosen": a value in play is always offered, and for a
``conversion`` or a ``dimensions`` that is all - five kinds of conversion, an enumeration's
enumerators, a table's points and a list of dimensions are a second loader's worth of form, and
an editor writes them better than a panel would. The rest are one field wide: a name, a number,
a truth value, a range, or the unit picker.
"""


def unit_refusal(raw: str) -> str | None:
    """The sentence a unit settled as ``raw`` - json text the route's query has read already - is
    refused with where it has spaces around it, in the words the Units tab refuses that spelling
    with (``ddd.lsp.units``, ``GET /api/unit-plan``), or ``None``: a slip of the keyboard rather
    than part of a spelling, which written made the project hold two spellings of one unit and no
    finding said so without a units file. What is no unit's spelling - none, or no text - is
    another refusal's, or none."""
    unit = json.loads(raw)
    if isinstance(unit, str) and unit != unit.strip():
        return f"'{unit}' has spaces around it"
    return None


@dataclass(frozen=True, slots=True)
class Carried:
    """What one declaration's kind does with a key."""

    allowed: bool
    """Its kind has this key at all: ``dimensions`` on a measurement, never on a parameter."""

    required: bool
    """It cannot be left without it - so the panel offers no "state nothing"."""


@dataclass(frozen=True, slots=True)
class InPlay:
    """One value a key has among the declarations, and who has it."""

    raw: str
    """The json text, as the file spells it."""

    components: tuple[str, ...]
    """The components stating it, in the order the project lists them."""

    producer: bool
    """The producer is one of them."""


@dataclass(frozen=True, slots=True)
class KeyOffer:
    """What one key offers for one variable."""

    key: str
    carried: tuple[Carried, ...]
    """One per declaration, in the order they were passed in."""

    values: tuple[InPlay, ...]
    """Every distinct value in play, the producer's first."""

    disagrees: bool
    """The declarations do not all say the same thing about the key."""

    editor: str
    """One of :data:`EDITORS`."""

    choices: tuple[str, ...]
    """What that editor names, sorted: datatypes, types, constants or objects."""


SILENCE_IS: Final = {"unit": json.dumps("")}
"""What a declaration stating nothing for a key says, for a key the models default: ``unit`` is
``""`` where it is left out, so a declaration stating that beside one stating nothing says the
same thing twice, as ``definition-mismatch`` reads them."""


def offers(built: Index, declared: Sequence[Declared]) -> tuple[KeyOffer, ...]:
    """What every key offers for these declarations of one variable, in :data:`KEY_ORDER`."""
    return tuple(_offer(built, declared, key) for key in KEY_ORDER)


def offer_for(
    built: Index,
    key: str,
    raw: str | None,
    *,
    required: bool,
    files: AbstractSet[Path] | None = None,
) -> KeyOffer:
    """What one key offers when one value states it, which is a type's whole story.

    A variable's panel builds an offer per key from every declaration; a type has one entry, so
    the offer carries one ``carried`` and at most one value. The editor and the choices are the
    same in both, which is what lets one chooser draw both.
    """
    return KeyOffer(
        key=key,
        carried=(Carried(allowed=True, required=required),),
        values=() if raw is None else (InPlay(raw=raw, components=(), producer=False),),
        disagrees=False,
        editor=EDITORS[key],
        choices=_choices(built, key, files),
    )


def _offer(built: Index, declared: Sequence[Declared], key: str) -> KeyOffer:
    carried = tuple(_carried(entry, key) for entry in declared)
    values = _in_play(declared, key)
    return KeyOffer(
        key=key,
        carried=carried,
        values=values,
        disagrees=_disagrees(declared, carried, values, key),
        editor=EDITORS[key],
        choices=_choices(built, key, {entry.site.path for entry in declared}),
    )


def _disagrees(
    declared: Sequence[Declared],
    carried: Sequence[Carried],
    values: Sequence[InPlay],
    key: str,
) -> bool:
    """Whether the declarations say different things about the key.

    Two values in play are a disagreement, and so is one value beside a declaration that may
    hold the key and states none: silence is a value, which is what ``definition-mismatch``
    reports. Except for a deferred key - a declaration stating no ``limits`` leaves them to
    whoever states them, and the check compares limits only where both sides state them. A
    declaration whose kind cannot hold the key at all is not part of the question, and a key
    nobody states is not a disagreement but an interface nobody has written down yet.

    Two exceptions, both where the checker reads what a declaration means rather than what it
    spells. A ``typename`` disagrees only where two declarations name different types: a
    declaration spelling what a type fixes names no type, and says the same as the declaration
    naming it, which the ``datatype``, ``unit`` and ``conversion`` rows already read through the
    type. And silence is the models' default for a key they default (:data:`SILENCE_IS`), so
    that value alone beside silence is no disagreement.
    """
    if len(values) > 1:
        return True
    if not values or key in DEFERRED_KEYS or key == "typename":
        return False
    if key in SILENCE_IS and same_value(key, values[0].raw) == SILENCE_IS[key]:
        return False
    stating = sum(1 for entry in declared if key in entry.stated or key in entry.fixed)
    return stating < sum(1 for may in carried if may.allowed)


def _carried(entry: Declared, key: str) -> Carried:
    accepted, required = definition_keys(_kind_of(entry))
    return Carried(allowed=key in accepted, required=key in required or key in _storage_of(entry))


def _kind_of(entry: Declared) -> str:
    """The kind the declaration states, or ``""`` when its file states none.

    The index was built from files that loaded; what a declaration states is read again from
    the file as it stands, which may have moved on since. A kind the models do not know means
    "offer nothing", which is what :func:`ddd.models.definition_keys` answers for it.
    """
    raw = entry.stated.get("kind")
    # Raw text of a parsed document: json, always, so there is nothing here to fail on.
    value = None if raw is None else json.loads(raw)
    return value if isinstance(value, str) else ""


def _storage_of(entry: Declared) -> frozenset[str]:
    """The storage keys this declaration cannot be left without.

    :func:`ddd.models.definition_keys` derives what a kind requires from the models' own
    fields, where ``datatype``, ``typename`` and ``conversion`` are each optional: a definition
    states either a datatype with the conversion that goes with it, or the name of a type that
    fixes both, and the models check the pair after the fact. Offering to strip the one a
    declaration actually uses would write a file the loader refuses, so the panel does not
    offer it.

    Which keys those are is :func:`ddd.models.objects.storage_keys`', beside the two checks it
    reads forwards - the same answer :func:`ddd.lsp.edits.settled_at` refuses a removal by, so
    that a fix on a finding cannot offer what this panel withholds.
    """
    return storage_keys(entry.stated)[0]


def _in_play(declared: Sequence[Declared], key: str) -> tuple[InPlay, ...]:
    """Every distinct value the key has, the producer's first, then in the project's own order.

    A declaration naming a type has the value that type fixes, counted with the rest: the
    chooser lists what the variable means today, not what each file happens to spell.

    One value, however it is written - grouped by :func:`~ddd.value_identity.same_value`, so
    that two spellings of one conversion or one range of limits count as one value here exactly
    as they do in :mod:`ddd.analysis`. The spelling carried is the producer's where the producer
    has the value, so that applying what the producer already states leaves its file alone.
    """
    stating: dict[str, list[str]] = {}
    spelling: dict[str, str] = {}
    produced: set[str] = set()
    for entry in declared:
        raw = entry.says(key)
        if raw is None:
            continue
        same = same_value(key, raw)
        stating.setdefault(same, []).append(entry.component)
        if same not in spelling or entry.role == "produces":
            spelling[same] = raw
        if entry.role == "produces":
            produced.add(same)
    # Stable, so the producer's value leads and the others keep the order the project lists them.
    ordered = sorted(stating, key=lambda same: same not in produced)
    return tuple(
        InPlay(raw=spelling[same], components=tuple(stating[same]), producer=same in produced)
        for same in ordered
    )


def _choices(built: Index, key: str, files: AbstractSet[Path] | None) -> tuple[str, ...]:
    """What the key's editor names, for the editors that name something.

    ``files`` are the component files the offer is for: those a variable's declarations are in,
    or the one a new declaration is written into. ``None`` where the offer is for no component's
    declaration at all, which a type's panel is.
    """
    if key == "datatype":
        return DATATYPES
    if key == "typename":
        return tuple(sorted(built.types))
    if key == "size":
        return tuple(sorted(built.constants))
    if key in ("axis", "x_axis", "y_axis"):
        return _objects(built, ObjectKind.AXIS, files)
    if key == "input":
        return _objects(built, ObjectKind.MEASUREMENT, files)
    return ()


def _objects(built: Index, kind: ObjectKind, files: AbstractSet[Path] | None) -> tuple[str, ...]:
    """Every object of that kind the project declares, by name, that a declaration in ``files``
    may name.

    A measurement that is an instance of a declared structure, an array or a string is listed with
    the rest, although an ``input`` may name none of them: what a name may refer to beyond its
    kind is the loader's answer, and it gives it on the next analysis, exactly as it does for a
    file edited by hand.

    A name some component declares ``local`` is that component's alone, so it is left out unless
    every one of ``files`` is the one that keeps it: named from any other, it is a
    ``local-conflict``. Files are compared, not component names, because a file is one
    component: the loader refuses a second file naming a component as ``duplicate-component``
    and loads none of it. The owner is read off the index, as
    :func:`ddd.declaration_plans.scopes_for` reads it, which this module cannot import. With
    ``files`` of ``None`` there is no component to compare, and every name is listed.
    """
    return tuple(
        sorted(
            name
            for name, stated in built.kinds.items()
            if stated == kind.value
            and (files is None or not (owners := _owners(built, name)) or files <= owners)
        )
    )


def _owners(built: Index, name: str) -> set[Path]:
    """The files of the components declaring ``name`` ``local``: none where nothing does."""
    return {
        site.path
        for site in built.declarations.get(name, ())
        if built.scopes[site] == Scope.LOCAL.value
    }
