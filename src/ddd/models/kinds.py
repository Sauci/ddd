"""Which steps of a refusal's location name a kind of object, and no key of the document.

Where a model holds an object of one of several kinds, told apart by a key of the object, pydantic
names the kind it chose on the way to whatever it refuses of the object: a ``size`` missing from a
``pin`` of the kind ``adc`` is refused at ``pin.adc.size``. The document has no such step, and may
have a key that is spelled alike.

DDD knows the kinds of its own models by name (:func:`ddd.models.objects.discriminator_tags`). A
plugin's models have theirs, and build them in any of the ways pydantic has. They are read where
pydantic reads them, in the schema it made of the model (:mod:`pydantic_core.core_schema`).
Imports nothing of DDD's, for :mod:`ddd.models.refusals` to ask it.
"""

from __future__ import annotations

import collections
import dataclasses
import functools
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from typing import Any, Final, NamedTuple

from pydantic import BaseModel


@dataclasses.dataclass(frozen=True, slots=True)
class Kind:
    """A step that names the kind of the object the way has come to, and no key of it."""

    name: int | str
    knows: Callable[[int | str], bool] = dataclasses.field(
        default=lambda _: False, compare=False, repr=False
    )
    """Whether the model of the kind has a key."""
    refused: Collection[int | str] = dataclasses.field(default=(), compare=False, repr=False)
    """The keys of the object that something was refused at."""

    def was_given(self, key: int | str) -> bool:
        """Whether the model was given ``key`` by that name, as far as it says: it knows the key, or
        has refused it as one that it does not know."""
        return key in self.refused or self.knows(key)


class Tried(str):
    """A step that is what pydantic calls the one of several types it tried, and no key either."""

    __slots__ = ()


type Way = tuple[int | str | Kind, ...]
"""The way to what a model refuses, as pydantic says it: a step for each key and index, for each
kind it chose and for each type it tried."""

_WRAPPED: Final = ("schema", "python_schema", "lax_schema", "arguments_schema")
"""The keys under which a node of a schema has the one it is made round: a default, a validator, a
model round its keys, what reads python data beside what reads json text, what reads a value of
another type as well beside what is strict, and a named tuple round what it is called with."""


class _Place(NamedTuple):
    """What a way has come to in the schema."""

    nodes: list[Any]
    """The nodes that are there: several, where the value may be of several types."""
    under: dict[int | str, tuple[int | str | Kind, _Place]]
    """What each step from here is told as and comes to, by the step as pydantic writes it."""


def with_kinds(
    locations: Collection[tuple[int | str, ...]],
    model: type[BaseModel],
    like_a_type: Callable[[str], bool] = lambda _: False,
) -> list[Way]:
    """``locations``, all that ``model`` refused of one value, with each step that may name a kind
    as a :class:`Kind`, and each that names a type as :class:`Tried`. Where the schema does not
    tell the name of a type from a key, it is the former if it looks ``like_a_type``: in a value
    that may also be an object with keys of any name, and in one that a validator of the plugin's
    own hands to another model.

    They are followed through the schema of the model, step by step, each place of it once. Where a
    value may be of several types, pydantic puts what it calls the one it tried on the way, and all
    of them are followed, since each release has words of its own for them. So a step can be a key
    for the one and a kind for the other: it is marked, and the document tells which it is
    (:func:`ddd.models.refusals.refusals`). A step the schema has nothing for is no kind, which a
    validator of the plugin's own may put there, and neither is any that comes after it.
    """
    schema: Any = model.__pydantic_core_schema__
    named = {node["ref"]: [node] for node in schema.get("definitions", ())}
    first = _Place(_come_to([schema], named), {})
    places: dict[tuple[int, ...], _Place] = {}
    refused = collections.defaultdict[tuple[int | str, ...], set[int | str]](set)
    for location in locations:
        refused[location[:-1]].update(location[-1:])
    ways = []
    for location in locations:
        way, place = list[int | str | Kind](), first
        for at, step in enumerate(location, 1):
            if step not in place.under:
                held = [each for node in place.nodes for each in _held(node, step)]
                nodes = _come_to([node for _, node in held], named)
                sorts = {sort for sort, _ in held}
                told: int | str | Kind = step
                if Kind in sorts:
                    objects = _come_to(nodes, named, of_any_kind=True)
                    told = Kind(step, functools.cache(functools.partial(_knows, objects)))
                elif isinstance(step, str) and sorts != {None}:
                    told = Tried(step) if sorts == {Tried} or like_a_type(step) else step
                # The elements of an array are one place of the schema, whichever their indexes.
                below = places.setdefault(tuple(map(id, nodes)), _Place(nodes, {}))
                place.under[step] = told, below
            told, place = place.under[step]
            if isinstance(told, Kind):
                told = dataclasses.replace(told, refused=refused.get(location[:at], ()))
            way.append(told)
        ways.append(tuple(way))
    return ways


def _come_to(
    nodes: Iterable[Any], named: Mapping[str, list[Any]], *, of_any_kind: bool = False
) -> list[Any]:
    """The nodes that hold something at a step, among ``nodes`` and in what they are made round,
    and ``of_any_kind`` in each that a value may be read by, in place of what names them.

    ``named`` are the nodes the schema has once and refers to by name, as it does the kinds of an
    object that holds such objects again. Each node is followed once: a second time adds nothing,
    a model made round itself has no end, and a field whose alias is its name is held twice.
    """
    waiting, met, holding = list(nodes), set[int](), list[Any]()
    while waiting:
        node = waiting.pop()
        if id(node) in met:
            continue
        met.add(id(node))
        inner = [node[key] for key in _WRAPPED if isinstance(node.get(key), dict)]
        inner += node.get("steps", ())
        inner += named.get(node.get("schema_ref"), ())
        inner += _choices(node) if of_any_kind else ()
        if inner:
            waiting += inner
        else:
            holding.append(node)
    return holding


def _choices(node: Any) -> list[Any]:
    """What ``node`` may read a value by, if that may be of one of several kinds or types."""
    choices = node.get("choices", ())
    if isinstance(choices, dict):
        return [*choices.values()]
    return [each[0] if isinstance(each, tuple) else each for each in choices]


def _knows(nodes: Iterable[Any], key: int | str) -> bool:
    """Whether one of ``nodes`` holds something at ``key``."""
    return any(_held(node, key) for node in nodes)


def _held(node: Any, step: int | str) -> list[tuple[type[Kind | Tried] | None, Any]]:
    """What ``node`` holds at ``step``, each after the sort of step that is to it, if it is no key
    and no index."""
    choices = node.get("choices")
    if isinstance(choices, dict):
        # An object of one of several kinds, by the value of the key they are told apart by. A null
        # is written in a location as python has it.
        kind = None if step == "None" and None in choices else step
        return [(Kind, choices[kind])] if kind in choices else []
    if choices is not None:
        # A value of one of several types, whatever pydantic calls the one it tried.
        return [(Tried, each) for each in _choices(node)]
    fields = node.get("fields", node.get("arguments_schema"))
    if fields is not None:
        below = [*_read(fields, step)] or [node.get("extras_schema")]
    elif isinstance(step, str):
        below = [node.get("values_schema")]
    else:
        items = node.get("items_schema")
        below = items if isinstance(items, list) else [items]
        if len(below) > 1:
            # Each element of the array has a type of its own.
            below = below[step : step + 1]
    return [(None, each) for each in below if each]


def _read(fields: Any, step: int | str) -> Iterator[Any]:
    """What ``fields`` hold that is read from ``step``, or along a way that begins with it: those
    of a model by name, and those of a dataclass or a named tuple in turn.

    A field is read from its name, and from its alias, which may be a way of several steps, or one
    of several. That of a named tuple is read from its index as well.
    """
    for key, field in fields.items() if isinstance(fields, dict) else enumerate(fields):
        alias = field.get("validation_alias", field.get("alias", []))
        for way in [key], [field.get("name")], *_ways(alias):
            if way[:1] == [step]:
                held = field["schema"]
                for further in reversed(way[1:]):
                    held = {"fields": {further: {"schema": held}}}
                yield held


def _ways(stated: Any) -> list[list[int | str]]:
    """The ways that a schema has for where to read a value, any of which will do, each a list of
    steps: it states a key, one way or several."""
    way = stated if isinstance(stated, list) else [stated]
    return way if all(isinstance(each, list) for each in way) else [way]
