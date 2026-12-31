"""What a model refuses, in DDD's words, at the place of the document it refuses it.

A validation error is pydantic's account of a refusal: a location in the model's own terms - the
variant of a tagged union it chose, the branch of a plain one it tried, an index into a list it
built out of a mapping the file wrote - and a message written for a programmer, quoting python's
spelling of what it was handed. Here each becomes what the reader of the file is told: the place
the file has, and one sentence in DDD's words, the value quoted as the file spells it.

One reading for every reader of a refusal: the loader, which files each as ``schema`` where it is
(``ddd.loading``), and the questions an edit asks the models of what it would leave
(:func:`ddd.models.objects.first_refused`), which say the first - so that no two of them say one
refusal in two ways. Imports nothing else of DDD's, so that a model can speak through it as well.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from pydantic import ValidationError
from pydantic_core import ErrorDetails

type Place = tuple[int | str, ...]
"""Where in the document a refusal is: the keys and the indexes down to it."""

type _Placed = tuple[Place, ErrorDetails]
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

_NUMBER: Final = frozenset({"int_type", "finite_number"})
"""The errors an infinity meets in a branch that wants a number: a whole one, strict, or one that
is finite."""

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
    quoting: bool = True,
) -> list[tuple[Place, str]]:
    """Each place of ``document`` the validation of it refused something at, and what was refused
    there, in one sentence: in the order pydantic met them, one per place however many ways the
    value failed to be what was wanted, and none that is only the consequence of a deeper one.

    ``document`` is the data that was validated, that object and no copy of it, so that the place
    can tell a key of it from the name of a union's branch (:func:`place`); without it the shape of
    each segment decides.
    ``tags`` are the discriminator values of the tagged unions the model holds, which pydantic
    names in a location as the variant it chose. ``quoting`` adds what the value was, as the file
    spells it (:func:`written`), which a finding about a file carries and a question about a value
    just written has no need of.
    """
    errors = error.errors(include_url=False)
    leftover = {
        item["loc"][:-1]: item["input"]
        for item in errors
        if item["type"] == "extra_forbidden" and item["loc"][-2:-1] == item["loc"][-1:]
    }
    placed = [(place(item, document, tags, leftover), item) for item in errors]
    return [(where, said(items, quoting=quoting)) for where, items in _per_place(placed)]


def place(
    item: ErrorDetails,
    document: Any,
    tags: Collection[str],
    leftover: Mapping[tuple[int | str, ...], Any],
) -> Place:
    """The segments of a validation error's location that name a place in the document.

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
    file does not have, where it has the string at ``units[0]``.

    A key the document lacks is the place of a refusal of it: the last segment of a ``missing``
    error is the key that is missing, whatever it is spelled like. It was judged by its shape, and
    ``axis`` is a tag as well - a variant of the definition - so a curve with no ``axis`` was told
    ``Field required`` of the whole definition, where a map with no ``x_axis`` was told it at the
    key. A tagged union refused for the key it is tagged by - written as no variant's tag, or not
    written - is refused at that key, as the file has it or lacks it; and so is an object at the
    key a rule of its model names (:class:`RefusedAtError`).
    """
    key = _tagged_by(item)
    at = _named_by(item) if key is None else (key,)
    location = (*item["loc"], *at)
    keyed = item["type"] == "missing" or bool(at)
    walking = document is not None
    parts: list[int | str] = []
    node = document
    for position, segment in enumerate(location):
        if node is item["input"] and item["type"] == _BARE_TYPE_TAGS.get(str(segment)):
            # The branch that refused this value for its kind, and no key of it.
            continue
        present, child = _child(node, segment)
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
            return tuple(parts)
        elif not (keyed and position == len(location) - 1):
            mapped = _mapping_key(node, segment)
            if mapped is not None:
                # The file holds a mapping where the model holds a list, so everything below
                # this belongs to the shape the model built and none of it to the document.
                parts.append(mapped)
                return tuple(parts)
            if isinstance(segment, str) and (segment in tags or _is_branch_tag(segment)):
                # pydantic reports the selected variant of a tagged union as a path segment,
                # and the tried branch of a plain one the same way;
                # 'definition.measurement.datatype' and 'datatype.str-enum[Datatype]' would
                # both only confuse the reader. An index is never one of those, and asking
                # here rather than inside the test is what keeps that from being a branch
                # nothing can reach.
                continue
        parts.append(segment)
    return tuple(parts)


def _tagged_by(item: ErrorDetails) -> str | None:
    """The key a tagged union is tagged by, where ``item`` refuses one for it, or ``None``."""
    if item["type"] not in _TAGGED:
        return None
    return next(iter(_QUOTE.findall(str(item.get("ctx", {}).get("discriminator", "")))), None)


def _named_by(item: ErrorDetails) -> Place:
    """The way from the value ``item`` refuses down to the key a rule refuses it for
    (:class:`RefusedAtError`), or ``()``: a rule of a plugin's names none, whatever its error
    holds, unless it asks one of DDD's."""
    raised = item.get("ctx", {}).get("error")
    return raised.at if isinstance(raised, RefusedAtError) else ()


def _child(node: Any, item: int | str) -> tuple[bool, Any]:
    """The child ``item`` names in ``node`` - a key of an object or an index into a list - and
    whether there is one; nothing is a child of a node that is neither."""
    if isinstance(node, dict) and isinstance(item, str) and item in node:
        return True, node[item]
    if isinstance(node, list) and isinstance(item, int) and 0 <= item < len(node):
        return True, node[item]
    return False, None


def _mapping_key(node: Any, item: int | str) -> str | None:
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


def _per_place(items: list[_Placed]) -> list[tuple[Place, list[ErrorDetails]]]:
    """The errors of each place, in the order pydantic met the places, every way the value at one
    failed to be what was wanted together: a union that is not discriminated fails once per
    branch, and its branches are one place. What is only the consequence of another finding is
    left out first (:func:`_meaningful`)."""
    kept: dict[Place, list[ErrorDetails]] = {}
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
    """
    # The prefixes of the places, each gathered once: a place has something under it exactly
    # when it is among them. Gathered from the longest down, so that the first one met already
    # holds every shorter one - where places share their keys, as they do when each definition
    # of a file breaks a rule of the model's own, a place adds a prefix or two rather than all.
    under: set[Place] = set()
    for where, _ in items:
        for length in range(len(where) - 1, -1, -1):
            prefix = where[:length]
            if prefix in under:
                break
            under.add(prefix)

    def is_only_a_consequence(where: Place, item: ErrorDetails) -> bool:
        if item["type"] == "missing":
            return False
        holds_something = item["type"] == "too_short" or isinstance(item.get("input"), list | dict)
        return holds_something and where in under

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
        return "Field required"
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
