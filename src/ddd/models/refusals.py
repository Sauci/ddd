"""What a model refuses, in DDD's words, at the place of the document it refuses it.

A validation error is pydantic's account of a refusal: a location in the model's own terms - the
variant of a tagged union it chose, the branch of a plain one it tried, an index into a list it
built out of a mapping the file wrote - and a message written for a programmer, quoting python's
spelling of what it was handed. Here each becomes what the reader of the file is told: the place
the file has, and one sentence in DDD's words, the value quoted as the file spells it.

One reading for every reader of a refusal: the loader, which files each as ``schema`` where it is
(``ddd.loading``), and the questions an edit asks the models of what it would leave
(:func:`ddd.models.objects.first_refused`), which say the first - so that no two of them say one
refusal in two ways. Imports of DDD's only :mod:`ddd.models.kinds`, which imports nothing of it, so
that a model can speak through it as well.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, NamedTuple

from pydantic import BaseModel, ValidationError
from pydantic_core import ErrorDetails

from ddd.models.kinds import Kind, Tried, Way, with_kinds

type Place = tuple[int | str, ...]
"""Where in the document a refusal is: the keys and the indexes down to it."""


@dataclass(frozen=True, slots=True)
class _Made:
    """A step to one of the values that the model made of a single one of the document: the text
    ``"PA7"`` has no ``port`` and no ``bit``, which a plugin reads in it."""

    step: int | str


_ITSELF: Final = _Made("[key]")
"""The step to a key that is refused for itself, and not for what it holds, as pydantic has it."""

type _Within = tuple[int | str | Kind | _Made, ...]
"""A place of the document, with what is no step of it marked: the kinds on the way, and the steps
to what the model made of the value there."""

type _Placed = tuple[_Within, ErrorDetails]
"""One validation error beside the place of the document it is about.

The place is computed once, where the document that was validated is still at hand, and both
filters below then work in it: what counts as one place, and what counts as a deeper finding, are
the same question asked twice.
"""


class RefusedAtError(ValueError):
    """What a rule over several keys of an object refuses, and the key it is about.

    pydantic locates the refusal of a whole object at the object, and the reader of the file was
    sent there: to a declaration, for the ``unit`` a string does not have. ``at`` is the way from
    the value the rule was handed down to the key, which the object may lack - the ``conversion``
    a ``datatype`` comes with. A rule over one key is a validator of that key, which pydantic
    locates itself.

    A ``ValueError`` to whoever asks a rule outside a model: the analysis asks the ones about a
    string of a declaration and the type it names, and files the sentence at the declaration.
    """

    def __init__(self, message: str, *at: int | str) -> None:
        super().__init__(message)
        self.at: Place = at


TOO_LARGE: Final = (
    "a number of a magnitude no float64 holds, which reads as infinity; DDD has no "
    "representation for it"
)
"""What DDD says of a number too large for any datatype to hold, such as ``1e400``, wherever a
model wants a number: the json reader takes it for infinity, and pydantic then refused infinity in
the words of whichever arm of a union it tried first - a constant and an ``init`` were told it
should be an integer, quoting python's ``inf``, where a limit was told it should be a finite
number. A key that wants no number is told what it does want (:func:`said`). The loader says it
too of a number in an ``extensions`` block, which no model of DDD reads, at the number."""

TOO_DEEP: Final = "this value is nested too deeply to read"
"""What DDD says of a value nested deeper than pydantic validates a model that holds itself, which
pydantic-core 2.46 words as a cyclic reference, though nothing is cyclic, and 2.50 as a maximum
validation depth exceeded (:data:`_RECURSION`): an ``init`` is held to a depth of DDD's own before
it is validated (:data:`ddd.models.common.MAX_VALUE_DEPTH`), and never reaches this."""

_RECURSION: Final = "Recursion error"
"""How pydantic-core begins its message of a value nested past its guard against recursion,
whatever type it files the refusal under: 2.46 files it as ``recursion_loop``, and 2.50 says
``Recursion error - maximum validation depth exceeded`` under a type of another name. A refusal of
a type :data:`_SAID` does not know whose message begins so is said as ``recursion_loop``'s is, so
that a pydantic the table was not written against says the nesting in DDD's sentence too."""

_KIND_OF: Final = {
    "int_type": "a whole number",
    "int_parsing": "a whole number",
    "float_type": "a number",
    "float_parsing": "a number",
    "bool_type": "a boolean",
    "string_type": "a string",
    "tuple_type": "an array",
}
"""What the arm of a union refusing a value for its kind takes, by the error it refuses it with:
what a sentence naming every arm of a union says each takes (:func:`said`)."""

_OF_NO_USE: Final = ("_type", "int_parsing", "float_parsing", "bool_parsing", "extra_forbidden")
"""How the errors end that say no more of a value than that a type takes none such, or that its key
is unknown: where another type has made more of it, and refused that, there is nothing in them for
the reader (:func:`_meaningful`). What a type says that takes texts, such as a date, is not among
them."""

_NUMBER: Final = frozenset({"int_type", "finite_number"})
"""The errors an infinity meets in a branch that wants a number: a whole one, strict, or one that
is finite."""

_REQUIRED: Final = "Field required"
"""What is said of a key that is missing."""

_TAGGED: Final = frozenset({"union_tag_invalid", "union_tag_not_found"})
"""The errors of a tagged union, about the key it is tagged by."""

_QUOTE: Final = re.compile(r"'((?:[^'\\]|\\.)*)'")
"""A value as python quotes it in a message of pydantic's: the tags a tagged union expects, and
the key it is tagged by."""


def refusals(
    error: ValidationError,
    document: Any = None,
    tags: Collection[str] = frozenset(),
    *,
    model: type[BaseModel] | None = None,
    quoting: bool = True,
) -> list[tuple[Place, str]]:
    """Each place of ``document`` the validation of it refused something at, and what was refused
    there, in one sentence: in the order pydantic met them, one per place however many ways the
    value failed to be what was wanted, and none that is only the consequence of a deeper one.
    Where the model made several values of the one at a place, each of them is told there.

    ``document`` is the data that was validated, that object and no copy of it, so that the place
    can tell a key of it from the name of a union's branch (:func:`place`); without it the shape of
    each segment decides. Only where the validation has changed that object is it a copy, from
    before.
    ``tags`` are the discriminator values of the tagged unions the model holds, which pydantic
    names in a location as the variant it chose. ``model`` is the model that refused, where its
    unions are not DDD's own: its variants are told by its schema then
    (:func:`~ddd.models.kinds.with_kinds`), and by ``document``. Where the value may be of another
    type as well, what that type refuses at a place is told beside what the variant refuses there.
    ``quoting`` adds what the value was, as the file spells it (:func:`written`), which a finding
    about a file carries and a question about a value just written has no need of.
    """
    errors = error.errors(include_url=False)
    locations = [item["loc"] for item in errors]
    ways: Sequence[Way] = (
        [tuple(map(_tried, location)) for location in locations]
        if model is None
        else with_kinds(locations, model, _is_branch_tag)
    )
    met = [(_with_keys(way, item, document), item) for way, item in zip(ways, errors, strict=True)]
    leftover = {
        way[:-1]: item["input"]
        for way, item in met
        if item["type"] == "extra_forbidden" and way[-2:-1] == way[-1:]
    }
    placed = [(place(item, way, document, tags, leftover), item) for way, item in met]
    told = [_told(way, items, quoting=quoting) for way, items in _per_place(placed)]
    # Two types may refuse one key in the same words, which are one finding.
    return list(dict.fromkeys(told))


def _told(way: _Within, items: Sequence[ErrorDetails], *, quoting: bool) -> tuple[Place, str]:
    """What ``items`` refuse, at the place of the document that ``way`` comes to. A key that is
    missing from what the model made of a value is named, since the place has the value alone."""
    sentence = said(items, quoting=quoting)
    made = way[-1] if way else None
    # An object of no kind that a function knows has no key to name, and is there itself.
    lacks = any(item["type"] == "missing" or _tagged_by(item) for item in items)
    if sentence == _REQUIRED and lacks and isinstance(made, _Made) and isinstance(made.step, str):
        sentence = f"the key {written(made.step)}: {sentence}"
    return tuple(step for step in way if not isinstance(step, Kind | _Made)), sentence


def _tried(step: int | str | Kind) -> int | str | Kind:
    """``step`` as :class:`~ddd.models.kinds.Tried` where it is the name of a type, as far as its
    shape tells. The document may have a key that is spelled so all the same (:func:`place`)."""
    return Tried(step) if isinstance(step, str) and _is_branch_tag(step) else step


def place(
    item: ErrorDetails,
    way: Way,
    document: Any,
    tags: Collection[str],
    leftover: Mapping[Way, Any],
) -> _Within:
    """The segments of a validation error's location that name a place in the document, and the
    kinds among them: ``way`` is that location, in which a plugin's kinds are told already.

    Walked against the document where one is given: a segment that is a key of the object reached
    so far, or an index into the list reached so far, is part of the path however it is spelled -
    ``my-plugin`` is a key, not a branch tag - but for the two names below, and only a segment the
    document does not have is judged by its shape.

    The variant of an object may be spelled as a key the object has. An axis with no ``size`` and
    an ``axis`` left over is refused at ``definition.axis.size`` and at ``definition.axis.axis``,
    and the first ``axis`` of each is the variant. ``leftover`` holds the value of each key its own
    model does not have that is refused right after a step of its name, by the location of that
    step. Where the object has that very value at that name, the step is the variant and the key
    comes after it; where it has another, as at the first of ``limits.limits``, it is a key too.

    So may the branch that refused an object for being one: an ``init`` written as ``{"bool": 1}``
    is refused at ``init.bool`` by the branch that takes a boolean, which hands back the object and
    says that it is no boolean. A key is refused for its own value. A plugin refusing one by itself
    may hand back the object too, and that key is taken for the branch only where it is named like
    a type and refused as pydantic refuses that type.

    The walk stays where it was on a segment the document does not have, rather than following it
    into nothing: a tag is not a step down the document, and a definition is a tagged union, so
    dropping the document on the first one left every key below it judged by shape alone - a
    punctuated plugin name under ``extensions``, or one spelled like another variant of that
    union, was taken for a tag of its own and the finding lost the key it was about.

    It stops where the file holds a scalar and the model read more under it: a unit written as
    ``""`` is read as ``{"unit": ""}``, and its finding was located at ``units[0].unit``, a key the
    file does not have, where it has the string at ``units[0]``. The rest of the way is marked
    (:class:`_Made`), so that what is refused of one such value is told beside what is refused of
    another.

    A key the document lacks is the place of a refusal of it: the last segment of a ``missing``
    error is the key that is missing, whatever it is spelled like. It was judged by its shape, and
    ``axis`` is a tag as well - a variant of the definition - so a curve with no ``axis`` was told
    ``Field required`` of the whole definition, where a map with no ``x_axis`` was told it at the
    key. A tagged union refused for the key it is tagged by - written as no variant's tag, or not
    written - is refused at that key, as the file has it or lacks it; and so is an object at the
    key a rule of its model names (:class:`RefusedAtError`).
    """
    if item["type"] in _AT_A_KEY and isinstance(way[-1], Tried):
        way = (*way[:-1], str(way[-1]))
    key = _tagged_by(item)
    at = _named_by(item) if key is None else (key,)
    location = (*way, *at)
    keyed = item["type"] == "missing" or bool(at)
    walking = document is not None
    parts: list[int | str | Kind] = []
    node, found = document, True
    for position, segment in enumerate(location):
        if node is item["input"] and item["type"] == _BARE_TYPE_TAGS.get(str(_key(segment))):
            # The branch that refused this value for its kind, and no key of it.
            continue
        present, child = _child(node, segment)
        if segment == _ITSELF.step and not present:
            # What a plugin's model holds is followed from key to key, and not into what a key may
            # be: a type of it is told by its shape.
            return (*parts, *_made(_tried(step) for step in location[position:]))
        if present and leftover:
            here = location[: position + 1]
            if here in leftover and leftover[here] is child:
                # The variant of this object, spelled as a key of it that its model does not have.
                continue
        if present:
            node = child
        elif walking and not isinstance(node, dict | list):
            # The file holds a scalar here, and the model read it as more than one: what was
            # refused under it is refused here, where the file has it.
            return (*parts, *_made(location[position:]))
        elif not (keyed and position == len(location) - 1):
            # An index is into what the last key has come to, not into an object that lacks that.
            mapped = _mapping_key(node, segment) if found else None
            if mapped is not None:
                # The file holds a mapping where the model holds a list, so everything below
                # this belongs to the shape the model built and none of it to the document.
                return (*parts, mapped, *_made(location[position + 1 :]))
            if isinstance(segment, str) and (segment in tags or _is_branch_tag(segment)):
                # pydantic reports the selected variant of a tagged union as a path segment,
                # and the tried branch of a plain one the same way;
                # 'definition.measurement.datatype' and 'datatype.str-enum[Datatype]' would
                # both only confuse the reader. An index is never one of those, and asking
                # here rather than inside the test is what keeps that from being a branch
                # nothing can reach.
                continue
        parts.append(segment)
        found = present or (found and isinstance(segment, Kind | Tried))
    return tuple(parts)


def _made(steps: Iterable[int | str | Kind]) -> Iterator[_Made]:
    """``steps`` to a value that the model made of another one, each marked as that. What pydantic
    calls a type or a kind is no step to another value. :data:`_ITSELF` is one, though it is spelled
    like a type."""
    return (
        _Made(step) for step in steps if step == _ITSELF.step or not isinstance(step, Kind | Tried)
    )


def _with_keys(way: Way, item: ErrorDetails, document: Any) -> Way:
    """``way``, to what ``item`` refuses in ``document``, with the key for each kind on it that is
    one in the file all the same.

    A validator of the plugin's own may make an object of what is under the name of its kind, as in
    ``{"adc": {"size": 12}}``, or refuse something under such a key by itself. So where the file has
    a key of that name the way is read both ways, and the reading is taken that comes to the very
    value refused. Else the validator has made that of another one, or has given its key another
    name, and the reading is taken with the least against it, the likelier one of two
    (:func:`_read_on`). The last step to what is ``missing`` is the key that is.
    """
    if not any(isinstance(step, Kind) for step in way):
        return way
    refused, lacking = item["input"], item["type"] in _MISSING
    steps, missing = (way[:-1], way[-1:]) if lacking else (way, ())
    readings = [_Reading((), document)]
    for at, step in enumerate(steps):
        last = all(isinstance(each, Kind) for each in steps[at:])
        # By what they have come to, from where the rest of the way is read alike.
        further: dict[int, _Reading] = {}
        for reading in readings:
            for each in _read_on(reading, step, refused, last=last):
                if each.lacks < further.setdefault(id(each.node), each).lacks:
                    further[id(each.node)] = each
        readings = [*further.values()]
    # The kind of the object that the last step is a key of, where that is of one.
    kinds = [step for step in steps[-2:-1] if isinstance(step, Kind)]

    def doubts(reading: _Reading) -> tuple[int, ...]:
        """What speaks against ``reading``, the most telling first."""
        node = reading.node
        return (
            node is not refused,
            # Or the object has the very value, under a key its model was not given by that name.
            not any(each is refused for kind in kinds for each in _not_given(node, kind)),
            reading.lacks,
            reading.made_of_other,
            # The type of a number says nothing where the model is likely to have read it itself.
            reading.unlikely and isinstance(node, int | float),
            type(node) is not type(refused),
            reading.there and not _members(node).keys() <= _members(refused).keys(),
        )

    return (*min(readings, key=doubts).way, *map(_key, missing))


class _Reading(NamedTuple):
    """A way as far as it is read in the document, in which each kind is told from a key."""

    way: Way
    node: Any
    """What the document has there."""
    lacks: int = 0
    """How many keys of it the document lacks."""
    there: bool = True
    """Whether the last step of it is a key that the document has, and may not be a kind. Of what is
    under one that may a validator makes another object, and can leave something out."""
    made_of_other: bool = False
    """Whether what the document lacks of it was made, by a plugin, of what the other reading of a
    step has: as long as the document lacks whatever comes after that step."""
    unlikely: bool = False
    """Whether a step of it is read as a key that is likely to be a kind."""


def _read_on(
    reading: _Reading, step: int | str | Kind, refused: Any, *, last: bool
) -> list[_Reading]:
    """``reading`` with ``step`` after it, or both readings of a step that may be a key and a kind,
    the likelier one first.

    That is the kind where the object says of itself that it is of that kind, and the model of the
    kind was given a key of that name. Else a validator has read the key, or another type that the
    value may be of, and what is refused is in it. Where the step is the ``last``, or only kinds
    come after it, what was ``refused`` tells the one from the other.
    """
    node, key = reading.node, _key(step)
    present, child = _child(node, key)
    as_key = reading._replace(
        way=(*reading.way, key),
        node=child,
        there=not isinstance(step, Kind),
        made_of_other=False,
    )
    as_kind = reading._replace(way=(*reading.way, step))
    if not isinstance(step, Kind):
        # What is under an index that the document lacks is nothing of it (:func:`place`).
        inside = object() if isinstance(key, int) else node
        lacking = as_kind._replace(node=inside, lacks=reading.lacks + 1, there=False)
        return [as_key if present else lacking]
    if not present or any(each is child for each in _members(refused).values()):
        # It is no key, or what was refused has the same: that is ``node`` then, or made of it.
        return [as_kind]
    if last:
        return [as_kind if _is_whole(refused, key, node) else as_key]
    # What the document lacks after the step is made of what is under the key, as of the short form
    # in ``{"gpio": "PC7"}``, unless the plugin has left that there for the model to refuse.
    left = step.was_given(key) and not step.knows(key)
    as_key = as_key._replace(made_of_other=left)
    as_kind = as_kind._replace(made_of_other=not left)
    if step.was_given(key) and key in _members(node).values():
        return [as_kind, as_key._replace(unlikely=True)]
    return [as_key, as_kind]


def _not_given(node: Any, kind: Kind) -> list[Any]:
    """What ``node`` has under the keys that the model of ``kind`` was not given: a validator of the
    plugin's own has given them other names, or has left them out."""
    return [held for key, held in _members(node).items() if not kind.was_given(key)]


def _is_whole(value: Any, key: int | str, node: Any) -> bool:
    """Whether ``value`` is ``node`` or was made of it, and not of what ``node`` has under ``key``.

    An object was, where there is none under ``key``. Else what was made of ``node`` has ``key`` as
    often as that, one under the other, and what was made of the object under ``key`` has it once
    less, whatever other key a plugin changed in either.
    """
    present, child = _child(node, key)
    members = _members(value)
    if members and not isinstance(child, dict):
        return True
    while present:
        if key not in members:
            return False
        members = _members(members[key])
        present, child = _child(child, key)
    return True


def _members(value: Any) -> Mapping[Any, Any]:
    """What ``value`` has by name: an object of the file has its keys, and one of python's own its
    attributes. A plugin may hand on whatever it likes, and what does not say has none."""
    try:
        return value if isinstance(value, dict) else vars(value)
    except Exception:
        return {}


_MISSING: Final = frozenset({"missing", "missing_argument"})
"""The refusals of an object for a key that it lacks: of a model, and of a named tuple by releases
of pydantic before 2.14."""

_AT_A_KEY: Final = _MISSING | {"extra_forbidden", "unexpected_keyword_argument"}
"""The refusals whose last step is a key, whatever it looks like: one that the object lacks, and one
that it has and its model does not know."""


def _key(step: int | str | Kind) -> int | str:
    """``step`` as a key of the file, or an index into a list of it."""
    return step.name if isinstance(step, Kind) else step


def _tagged_by(item: ErrorDetails) -> str | None:
    """The key a tagged union is tagged by, where ``item`` refuses one for it, or ``None``.

    Of a key with an alias, pydantic names both and reads either: the name the model's code has
    for it, and then the alias, which is the file's. It is the one the object has, then, and the
    alias where it has none.
    """
    if item["type"] not in _TAGGED:
        return None
    keys = _QUOTE.findall(str(item.get("ctx", {}).get("discriminator", "")))
    held = item.get("input")
    stated = [key for key in keys if isinstance(held, dict) and key in held]
    return next(iter([*stated, *reversed(keys)]), None)


def _named_by(item: ErrorDetails) -> Place:
    """The way from the value ``item`` refuses down to the key a rule refuses it for
    (:class:`RefusedAtError`), or ``()``: a rule of a plugin's names none, whatever its error
    holds, unless it asks one of DDD's."""
    raised = item.get("ctx", {}).get("error")
    return raised.at if isinstance(raised, RefusedAtError) else ()


def _child(node: Any, item: int | str | Kind) -> tuple[bool, Any]:
    """The child ``item`` names in ``node`` - a key of an object or an index into a list - and
    whether there is one; nothing is a child of a node that is neither, and a kind names none."""
    if isinstance(node, dict) and isinstance(item, str) and item in node:
        return True, node[item]
    if isinstance(node, list) and isinstance(item, int) and 0 <= item < len(node):
        return True, node[item]
    return False, None


def _mapping_key(node: Any, item: int | str | Kind) -> str | None:
    """The key an index names, where the document holds a mapping and the model read a list.

    ``enumerators`` accepts ``{"MODE_OFF": 0}`` and rewrites it into the list of objects the model
    holds before pydantic ever sees it, so a mistake inside it arrives located in that list -
    ``enumerators, 0, value`` - and the file has neither an ``[0]`` nor a ``value``. A mapping
    keeps the order it was written in, so the i-th key is the entry the index means and the file
    does have that.
    """
    if isinstance(node, dict) and isinstance(item, int) and item < len(node):
        return str(list(node)[item])
    return None


_BARE_TYPE_TAGS: Final = {
    "bool": "bool_type",
    "int": "int_type",
    "float": "float_type",
    "str": "string_type",
    "none": "none_required",
    "bytes": "bytes_type",
}
"""How pydantic names the branch of a union that is a plain python type, and the type of the error
that branch refuses an object with.

Two branches of an ``init`` value are spelled ``bool`` and ``str``, which look like keys and are
not: no key of any file format is called that, while a finding located at ``init.bool`` names a
place the document does not have. The others are those a plugin's model may have.
"""


def _is_branch_tag(item: str) -> bool:
    """Whether a path segment names a union branch rather than a key of the document.

    pydantic spells most of those as ``str-enum[Datatype]`` or ``constrained-str``, neither of
    which can be a key: a key is an identifier, and these are not. Recognised by shape rather than
    by a list of names, so a new branch needs nothing added here - except a branch that is a bare
    python type, which is spelled as one word and listed above.
    """
    return item in _BARE_TYPE_TAGS or not item.replace("_", "").replace("$", "").isalnum()


def _per_place(items: list[_Placed]) -> list[tuple[_Within, list[ErrorDetails]]]:
    """The errors of each place, in the order pydantic met the places, every way the value at one
    failed to be what was wanted together: a union that is not discriminated fails once per
    branch, and its branches are one place. Two values that the model made of a single one are two
    (:class:`_Made`). What is only the consequence of another finding is left out first
    (:func:`_meaningful`)."""
    kept: dict[_Within, list[ErrorDetails]] = {}
    for where, item in _meaningful(items):
        kept.setdefault(where, []).append(item)
    return list(kept.items())


def _meaningful(items: list[_Placed]) -> list[_Placed]:
    """Drop the findings that are only consequences of another finding in the same run.

    Two shapes of that, and one rule. A list whose single entry fails validation is dropped by
    pydantic and then reported as too short as well, so one mistake arrives as two errors: the
    useful one about the entry, and one about the list holding it, as if the list had been
    written empty. And a value nested inside lists fails again at every level above it, because a
    list is not a number either: ``[[1, 2], [3, null]]`` on a map said three times that something
    should be a valid integer, twice about a list nobody had asked to be one, and the count told
    the reader to go looking for two more problems that are not there. Reporting either invites
    that.

    So a place that holds something - a list or an object, or a list pydantic emptied - is dropped
    as soon as a finding sits strictly under it: whatever is wrong down there is what is wrong
    here. A ``missing`` key is kept whatever its input holds, because the key that is not there is
    the mistake itself and nothing can be reported under it - and a refusal of a whole object is
    dropped for one that sits at a key of it.

    Under a text there is something only where the model made more of it. Another type that takes no
    text has nothing to add then: of a pin that is a number or a text such as ``"PZ99"``, what is
    told is what is wrong with the port and the bit, and not that it is no number. Nor is a key
    unknown that the model has read something in (:data:`_OF_NO_USE`). Anything else that is refused
    of the whole stands beside them, a rule over what the model made as well: that is no object of
    the document.
    """
    # The prefixes of the places, each gathered once: a place has something under it exactly
    # when it is among them. Gathered from the longest down, so that the first one met already
    # holds every shorter one - where places share their keys, as they do when each definition
    # of a file breaks a rule of the model's own, a place adds a prefix or two rather than all.
    # What is under those in ``read`` was made by the model, of the value there.
    under: set[_Within] = set()
    read: set[_Within] = set()
    for where, _ in items:
        for length in range(len(where) - 1, -1, -1):
            prefix, step = where[:length], where[length]
            if step == _ITSELF:
                # A key that is refused for itself is nothing under that key.
                continue
            if isinstance(step, _Made):
                read.add(prefix)
            if prefix in under:
                break
            under.add(prefix)

    def is_only_a_consequence(where: _Within, item: ErrorDetails) -> bool:
        if item["type"] == "missing" or where not in under:
            return False
        if item["type"] == "too_short" or item["type"].endswith(_OF_NO_USE):
            return True
        return where not in read and isinstance(item.get("input"), list | dict)

    return [(where, item) for where, item in items if not is_only_a_consequence(where, item)]


def said(items: Sequence[ErrorDetails], *, quoting: bool = True) -> str:
    """What the errors pydantic reported of one place refuse, in one sentence of DDD's words.

    A number no double holds, read as infinity, is said to be one (:data:`TOO_LARGE`) wherever a
    branch wanted a number of it: a dimension's, a whole number or a name, as much as a limit's.
    Where none did - a ``name``, a ``volatile`` - the key's own refusal is said, which names what
    it wants, and the number is not quoted (:func:`written`).

    One error is said as its own (:func:`_said_one`). Several are the branches of a union that is
    not discriminated, each refusing the one value. Where a branch refused it for something else
    than its kind - a whole number below a dimension's bound of 1, a name the pattern of an
    identifier refuses - the value was of that branch's kind, and that branch's refusal is what the
    reader acts on: a dimension written as ``"a b"`` was told it should be a valid integer, by the
    first branch, with no word of the constant it may also name. Where every branch refused it for
    its kind, one sentence names what each takes: a limit written as text was told the same, though
    it may be a fractional number.
    """
    value = items[0].get("input")
    if isinstance(value, float) and math.isinf(value) and any(i["type"] in _NUMBER for i in items):
        return TOO_LARGE
    if len(items) > 1:
        particular = next((item for item in items if item["type"] not in _KIND_OF), None)
        if particular is not None:
            return _said_one(particular, quoting=quoting)
        kinds = [_KIND_OF[item["type"]] for item in items]
        if "a number" in kinds:
            # A whole number is a number: the branch taking any number takes it too.
            kinds = ["a number" if kind == "a whole number" else kind for kind in kinds]
        sentence = f"Input should be {_either(list(dict.fromkeys(kinds)))}"
        return _quoted(sentence, value, quoting=quoting)
    return _said_one(items[0], quoting=quoting)


def _said_one(item: ErrorDetails, *, quoting: bool) -> str:
    """What one error refuses, in DDD's words: pydantic's own where a reader can act on them as
    they stand - a key that is required, a key no model has, a string the pattern of a name
    refuses - and DDD's where pydantic's name a python type, quote python's spelling or say how
    pydantic went about it (:data:`_SAID`), and where they say a value was nested past pydantic's
    guard against recursion under a type the table does not know (:data:`_RECURSION`).

    The value comes after the sentence as the file spells it - that of the key a rule names, where
    it names one - but for a key that is missing, which has none, and for one showing a number no
    double holds, which json has no spelling of (:func:`written`)."""
    kind = item["type"]
    if kind in {"missing", "union_tag_not_found"}:
        return _REQUIRED
    value = item.get("input")
    say = _SAID.get(kind)
    if say is None and item["msg"].startswith(_RECURSION):
        say = _SAID["recursion_loop"]
    sentence = item["msg"] if say is None else say(item)
    key = _tagged_by(item)
    if isinstance(value, dict) and key in value:
        # Refused at the key it is tagged by (:func:`place`), and so quoted as that key holds it.
        value = value[key]
    for segment in _named_by(item):
        present, value = _child(value, segment)
        if not present:
            return sentence
    return _quoted(sentence, value, quoting=quoting)


def _quoted(sentence: str, value: Any, *, quoting: bool) -> str:
    """``sentence``, and after it what the value was, as the file spells it, where asked and where
    json has a spelling of it."""
    shown = written(value) if quoting else None
    return sentence if shown is None else f"{sentence} (got: {shown})"


def quoted(sentence: str, value: Any) -> str:
    """``sentence``, and after it ``value`` as the file spells it, as a finding of the models
    quotes what it refuses: for a refusal the loader makes beside the models, of a value no model
    reads, so that it reads as theirs do."""
    return _quoted(sentence, value, quoting=True)


def _expected(item: ErrorDetails) -> str:
    """The tags a tagged union expects, listed as the ``enum`` of a key lists its values - where
    pydantic lists python's spelling of each, an enumeration's member and its value."""
    expected = str(item.get("ctx", {}).get("expected_tags", ""))
    tags = [f"'{tag}'" for tag in _QUOTE.findall(expected)] or [expected]
    return f"Input should be {_either(tags)}"


def _length(item: ErrorDetails, bound: str) -> str:
    """The bound on the length of an array or an object, and the length the value has: pydantic
    names the python type that holds it, and says the bound was checked once its items were."""
    context = item.get("ctx", {})
    count = context.get(f"{bound}_length")
    items = "item" if count == 1 else "items"
    least = "least" if bound == "min" else "most"
    return f"Input should have at {least} {count} {items}, not {context.get('actual_length')}"


def _raised(item: ErrorDetails) -> str:
    """The sentence a rule of the model raised, which pydantic prefixes with ``Value error, ``."""
    return str(item.get("ctx", {}).get("error", item["msg"]))


_SAID: Final[dict[str, Callable[[ErrorDetails], str]]] = {
    "union_tag_invalid": _expected,
    "model_type": lambda _: "Input should be an object",
    "model_attributes_type": lambda _: "Input should be an object",
    "dict_type": lambda _: "Input should be an object",
    "tuple_type": lambda _: "Input should be an array",
    "list_type": lambda _: "Input should be an array",
    "too_short": lambda item: _length(item, "min"),
    "too_long": lambda item: _length(item, "max"),
    "value_error": _raised,
    "recursion_loop": lambda _: TOO_DEEP,
}
"""DDD's words for an error, by its type, where pydantic's are not words for the reader of a file:
an object it calls a dictionary or an instance of a class, an array it calls a tuple or a list,
the tags of a union it lists as python spells an enumeration, a bound it says it checked "after
validation", a rule's own sentence it prefixes with ``Value error, ``, and a nesting it calls a
cyclic reference. Keyed by the type, which pydantic keeps from one release to the next where it
rewords its messages - but for a nesting's, which pydantic-core 2.50 files under another type as
well, and which is known by its message too (:data:`_RECURSION`)."""


def _either(words: Sequence[str]) -> str:
    """``a``, ``a or b``, ``a, b or c``."""
    *first, last = words
    return f"{', '.join(first)} or {last}" if first else last


def printable(text: str) -> str:
    """``text`` with each character that does not print escaped, as json escapes it."""
    return "".join(
        character if character.isprintable() else json.dumps(character)[1:-1] for character in text
    )


def written(value: Any, limit: int = 60) -> str | None:
    """``value`` as json spells it, as the file holds it, cut to ``limit`` characters: ``null``,
    ``true``, ``"a b"``, ``{"name": "V"}``, where python's spelling is ``None``, ``True``,
    ``'a b'`` and ``{'name': 'V'}``. ``None`` where what is shown of it holds a number no double
    holds: the file wrote ``1e400``, or another literal past a double, and python's reader kept only
    that it is infinite, which json has no spelling of - python's own, ``Infinity``, is what DDD's
    reader refuses as no json.

    Every character a string holds that does not print is escaped, as python's spelling escapes
    it: a line feed in a quoted value would otherwise end a finding's line in the middle, and an
    escape code reach the terminal. Written with a stack of its own and no further than the limit,
    so that neither the depth of a value nor its length costs more than what is shown of it: an
    ``init`` nested fifty thousand levels deep ended ``ddd check`` in python's ``RecursionError``,
    spelling the whole of it to quote sixty characters."""
    shown: list[str] = []
    length = 0
    try:
        for piece in _pieces(value, limit):
            shown.append(piece)
            length += len(piece)
            if length > limit:
                return "".join(shown)[: limit - 3] + "..."
    except _InfiniteError:
        return None
    return "".join(shown)


class _InfiniteError(Exception):
    """What :func:`_scalar` raises of a number no double holds, which json has no spelling of."""


@dataclass(slots=True)
class _Frame:
    """An object or an array :func:`_pieces` is in the middle of writing: its members or its
    elements still to write, the bracket that closes it, and how many it has written."""

    entries: Iterator[Any]
    closing: str
    members: bool
    count: int = 0


def _pieces(value: Any, limit: int) -> Iterator[str]:
    """The json text of ``value``, piece by piece, walked with a stack of its own."""
    frames: list[_Frame] = []
    pending = value
    while True:
        if isinstance(pending, dict):
            yield "{"
            frames.append(_Frame(iter(pending.items()), "}", members=True))
        elif isinstance(pending, list | tuple):
            yield "["
            frames.append(_Frame(iter(pending), "]", members=False))
        else:
            yield _scalar(pending, limit)
        while frames:
            frame = frames[-1]
            entry: Any = next(frame.entries, _END)
            if entry is _END:
                yield frame.closing
                frames.pop()
                continue
            if frame.count:
                yield ", "
            frame.count += 1
            if frame.members:
                key, pending = entry
                yield f"{_scalar(str(key), limit)}: "
            else:
                pending = entry
            break
        else:
            return


_END: Final = object()
"""What an exhausted frame of :func:`_pieces` hands back in place of an entry."""


def _scalar(value: Any, limit: int) -> str:
    """A value that holds no other, as json spells it: a string no longer than is shown, every
    character of it that does not print escaped; a number, ``true``, ``false`` or ``null``; and
    anything else - which no json document holds - as python spells it, quoted."""
    if isinstance(value, str):
        return printable(json.dumps(value[: limit + 1], ensure_ascii=False))
    if isinstance(value, float) and math.isinf(value):
        raise _InfiniteError
    if value is None or isinstance(value, bool | int | float):
        return json.dumps(value)
    return _scalar(repr(value), limit)
