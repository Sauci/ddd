"""Reading a project/component tree from disk into the pydantic contracts."""

from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, field, fields
from io import BytesIO, TextIOWrapper
from pathlib import Path, PurePath
from typing import Any, Final, Protocol

from pydantic import BaseModel, ValidationError

from ddd.diagnostics import DiagnosticBag, Location, index_order
from ddd.ir import DICTIONARY_FORMAT, DataDictionary
from ddd.models import (
    AnyDataObject,
    AnyType,
    Component,
    ComponentFile,
    ConstantDeclaration,
    ConstantsFile,
    Conversion,
    ExternalType,
    PointCounts,
    Project,
    ProjectFile,
    RasterDeclaration,
    RastersFile,
    SectionDeclaration,
    SectionsFile,
    StructType,
    TypesFile,
    UnitDeclaration,
    UnitsFile,
    discriminator_tags,
)
from ddd.models.common import MAX_VALUE_DEPTH, nested_deeper_than, within_64_bits
from ddd.models.refusals import TOO_LARGE, Place, quoted, refusals, written
from ddd.plugins import (
    Plugin,
    PluginError,
    PluginInvalidError,
    PluginNotFoundError,
    guarding_plugin_model,
    load_plugin,
    plugin_files,
)
from ddd.pointers import segments

DDD_SUFFIX = ".ddd.json"
"""Every project and component description file carries this extension.

In a large repository a plain ``*.json`` says nothing about who owns the file; the
double extension makes a DDD description recognisable at a glance and lets build
scripts and editors match them with a single pattern.
"""

_GLOB_CHARACTERS = frozenset("*?[")

_MAX_INCLUDE_DEPTH = 64
"""How many levels deep a run follows the ``includes`` of a project: the root is the first, and
a file of any kind is a level.

The loader walks the tree by recursion, one pair of frames per level, so a chain a few
hundred long ends the run in python's ``RecursionError`` - a traceback, at whatever file the
stack happened to run out on, rather than a finding at the entry that went too far. The limit
is written into the specification instead of being left to the interpreter: a tree this deep
is a mistake, and a mistake deserves an answer that names it. Only a chain of that many
distinct files reaches it: a file is known by its resolved path, so a project included back by
a file it includes, under whatever spelling of its path, is ``include-cycle`` the first time
round.
"""

FILE_KINDS = ("project", "component", "types", "units", "sections", "constants", "rasters")
"""Top level keys that identify a description file, in the order they are offered."""

_INCLUDE_ONLY_KINDS = {
    "types": "this is a structured datatype description; list it in the 'includes' of the "
    "project that uses it instead of analysing it on its own",
    "units": "this is a unit vocabulary; list it in the 'includes' of the project whose "
    "units it declares instead of analysing it on its own",
    "sections": "this is a memory section description; list it in the 'includes' of the "
    "project that places data in them instead of analysing it on its own",
    "constants": "this is a constant vocabulary; list it in the 'includes' of the project "
    "whose sizes it names instead of analysing it on its own",
    "rasters": "this is a measurement raster description; list it in the 'includes' of the "
    "project whose measurements name them instead of analysing it on its own",
}
"""Why a vocabulary file is refused as the root, by kind.

None of these is a project, so there is nothing to resolve or generate from one on its
own. Validating one against the published schema is what an editor is for.
"""

NESTED_TOO_DEEPLY = "the json is nested too deeply to read"
"""Why a json text nested deeper than it can be read is refused: deeper than python's own parser
goes, than the edit engine lays a value out (:func:`ddd.editing.lay_out`), or than the deepest
json ``ddd gui`` takes in a query or writes in an edit (:data:`ddd.gui.depth.MAX_DEPTH`)."""

_UNION_TAGS = discriminator_tags(AnyDataObject, Conversion, AnyType)
"""Discriminator values pydantic inserts into the error location of a tagged union."""


def _reject_constant(name: str) -> float:
    """Refuse ``NaN``, ``Infinity`` and ``-Infinity``, which python's json reader accepts.

    They are not json, and none of them is a value DDD can carry through to its outputs: a
    limit of NaN compares false against everything, so every range check silently passes,
    and the a2l would end up with a token no calibration tool can parse.
    """
    msg = f"'{name}' is not valid json; DDD has no representation for it"
    raise ValueError(msg)


def _read_float(literal: str) -> float:
    """A json number with a fraction or an exponent, refused where it is a magnitude no double has.

    ``1e-400`` is a number, and a double has no bits for it: python's reader gives ``0.0``,
    silently, so ``init`` ``1e-400`` read as ``0`` before anything looked at it - ``check`` was
    clean and ``list`` showed zero, though the rule is that a value the storage rounds to zero
    is ``init-invalid``. Refused here, as ``NaN`` and ``Infinity`` are and for the same reason:
    the literal is only in the text, and past this point it is a zero and nothing says what was
    written. A zero in any spelling is kept, and so is every magnitude a double holds,
    subnormals included. The other end is read as ever: ``1e400`` is infinity, and the schema
    refuses it where it is written.
    """
    value = float(literal)
    if value == 0.0:
        # Only a literal that reads as zero has anything to tell apart, and every other float of
        # a document goes through here: its mantissa is not taken.
        mantissa = literal.lower().partition("e")[0]
        if any(digit in mantissa for digit in "123456789"):
            msg = f"'{literal}' is not a number a float holds; DDD has no representation for it"
            raise ValueError(msg)
    return value


class _TooManyDigitsError(ValueError):
    """The refusal of a whole number of more digits than python converts (:func:`_read_whole`):
    told apart from the reading's other refusals by the loader, since SPEC 3 has such a number
    ``schema`` where it is written (:func:`_refused_where`)."""


def _read_whole(literal: str) -> int:
    """A json number with neither a fraction nor an exponent, refused where it has more digits
    than python converts to an integer (:func:`sys.get_int_max_str_digits`): counted here, its
    sign apart as python counts them, before ``int()`` is asked, which refuses such a number with
    advice to raise the bound. Refused in DDD's sentence (:func:`_too_many_digits`) instead.
    Asked of a text alone where it holds a run of that many digits
    (:func:`_holds_too_many_digits`)."""
    bound = sys.get_int_max_str_digits()
    if bound and len(literal) - literal.startswith("-") > bound:
        raise _TooManyDigitsError(_too_many_digits())
    return int(literal)


_DIGITS_AS_ZEROS: Final = bytes(
    ord("0") if ord("0") <= byte <= ord("9") else ord(" ") for byte in range(256)
)
"""Every byte as :func:`_holds_too_many_digits` reads it: an ascii digit as ``0``, and every
other byte as a space."""


def _holds_too_many_digits(text: str) -> bool:
    """Whether ``text`` holds a run of more ascii digits than python converts to an integer
    (:func:`sys.get_int_max_str_digits`): the only text in which :func:`_read_whole` can refuse a
    whole number, so that every other text's whole numbers are read by python's own reader, with
    no call each, where the hook asked of every one read a document of a million of them in
    nearly three times the time.

    One look at the whole text, as for a lone surrogate (:func:`_spells_a_surrogate`): encoded,
    every byte but an ascii digit read as a space (:data:`_DIGITS_AS_ZEROS`), and the run looked
    for as one string of zeros, which a byte of a character beyond ascii, a lone surrogate's
    among them, always breaks. Under no bound there is no run to look for.
    """
    bound = sys.get_int_max_str_digits()
    if not bound:
        return False
    zeros = text.encode("utf-8", "surrogatepass").translate(_DIGITS_AS_ZEROS)
    return b"0" * (bound + 1) in zeros


def parse_json_text(text: str) -> Any:
    """The value a json text holds, read the way DDD reads every document.

    Stricter than python's own reader four times over: ``NaN`` and ``Infinity`` are refused, so
    is a magnitude no double has (``1e-400``), so is an object spelling one key twice, and so is a
    string holding a lone surrogate (the hooks say why). Public so that whatever else
    reads a description file - ``ddd gui`` showing one, its engine editing one - reads it by the
    same rule, and a file ``ddd check`` refuses is never shown as data or edited as json.

    Every refusal is a ``ValueError``: a ``json.JSONDecodeError``, which carries the line and
    column, for text that is not json at all, and one saying why for the rest. Two refusals python's
    reader words for a programmer are said in DDD's sentences, the loader's, so every reader says of
    them what ``ddd check`` says: a whole number of more digits than python converts
    (:func:`_read_whole`), and a byte order mark the text begins with (:data:`_BYTE_ORDER_MARK`).
    """
    # One look at the whole text says whether a string of it can hold a lone surrogate, and only
    # then do the hooks look string by string. Bytes, which json decodes passing a surrogate
    # through, are looked through every time.
    looking = not isinstance(text, str) or _spells_a_surrogate(text)
    # One more says whether a whole number of it can have more digits than python converts, and
    # only then is each counted by the hook; bytes, which json may decode from another encoding,
    # every time.
    counting = not isinstance(text, str) or _holds_too_many_digits(text)
    try:
        data = json.loads(
            text,
            parse_constant=_reject_constant,
            parse_float=_read_float,
            parse_int=_read_whole if counting else None,
            object_pairs_hook=_read_members if looking else _reject_duplicate_keys,
        )
    except RecursionError:
        # A document nested thousands of levels deep. Python gives up on it, and it has to
        # give up as a refusal like any other rather than as a traceback.
        raise ValueError(NESTED_TOO_DEEPLY) from None
    except json.JSONDecodeError as error:
        # Python's reader refuses a text beginning with a byte order mark before reading any of
        # it, in words naming the codec to decode with: said in DDD's, at the same place.
        if error.doc.startswith("\N{BYTE ORDER MARK}"):
            raise json.JSONDecodeError(_BYTE_ORDER_MARK, error.doc, 0) from None
        raise
    # Every object's strings were looked at by its hook as it closed: what is left is the document
    # itself, where it is a string or an array, which no hook meets.
    lone = _first_lone(data) if looking else None
    if lone is not None:
        raise ValueError(_a_lone_surrogate(lone[1]))
    return data


def _parse_json(text: str, path: Path, bag: DiagnosticBag) -> dict[str, Any] | None:
    """One json object out of one file's text, or a finding saying why there is none.

    Every document DDD reads goes through here - a description file and an archived
    dictionary alike - so that the two hooks below apply to both: a dump is as much a file
    somebody may have edited by hand as a description is, and there is no reading under which
    the same duplicated key is a finding in one and the last spelling wins in the other.

    Text that is no json is refused at the line and the column the parser stopped at. What
    python's reader takes and this reading refuses - a key spelled twice, ``NaN``, a number no
    double holds, a lone surrogate - is refused where it is written, which a second parse finds
    (:func:`_first_refusal`), in the words every reader of :func:`parse_json_text` is given; at
    the file, where there is no document past it to point into. So is a whole number of more
    digits than python converts, as ``schema`` and in the loader's own words: no datatype holds
    it, as SPEC 3 refuses a number past 64 bits, and none of its digits is read to say so. Where
    there is no document past it to point into, the text is refused as it stands, never the
    number at the file (:func:`_refused_where`).
    """
    try:
        data = parse_json_text(text)
    except json.JSONDecodeError as error:
        bag.add("json-syntax", error.msg, Location(path, line=error.lineno, column=error.colno))
        return None
    except ValueError as error:
        bag.add(*_refused_where(text, error, path))
        return None

    if not isinstance(data, dict):
        bag.add(
            "file-kind",
            f"expected a json object at the top level, found {_JSON_KINDS[type(data)]}",
            Location(path),
        )
        return None
    return data


_JSON_KINDS: dict[type, str] = {
    list: "an array",
    str: "a string",
    int: "a number",
    float: "a number",
    bool: "true or false",
    type(None): "null",
}
"""What json calls each kind of value a document's top level can be that is no object, which python
names by its own type: ``list``, ``str``, ``NoneType``."""


def _refused_where(text: str, error: ValueError, path: Path) -> tuple[str, str, Location]:
    """The check, the words and the place of ``error``, :func:`parse_json_text`'s refusal of the
    text of the file ``path``: where it is written, which a second parse finds
    (:func:`_first_refusal`).

    Where that parse ends before the document does, there is no document to point into, and the
    refusal is said at the file. Not a whole number of more digits than python converts, which
    SPEC 3 has ``schema`` where it is written: what ended the second parse is said instead - the
    text past the number, which is no json, at the line and the column it stops being json, or
    its nesting, deeper than the parse goes. So is a refusal of a hook the second parse cannot
    hold, a ``ValueError`` naming no place for it, which would otherwise end the run in a
    traceback: said at the file, in the words of the refusal the reading raised.

    A refusal at or under a key no pointer spells is located at the object holding the key, and
    names it, as a refusal of the models is (:func:`_located`).
    """
    try:
        first = _first_refusal(text)
    except json.JSONDecodeError as stopped:
        if isinstance(error, _TooManyDigitsError):
            where = Location(path, line=stopped.lineno, column=stopped.colno)
            return "json-syntax", stopped.msg, where
        first = None
    except RecursionError:
        if isinstance(error, _TooManyDigitsError):
            return "json-syntax", NESTED_TOO_DEEPLY, Location(path)
        first = None
    except ValueError as stopped:
        if isinstance(error, _TooManyDigitsError):
            return "json-syntax", str(stopped), Location(path)
        first = None
    if first is None:
        return "json-syntax", str(error), Location(path)
    refused, trail = first
    pointer, key = _located(_unwound(trail), said_last=refused.of_key)
    return refused.check, f"{key}{refused.reason}", Location(path, pointer)


def _is_a_dumped_dictionary(data: dict[str, Any]) -> bool:
    """Whether this document is what ``ddd dump`` writes rather than a description.

    The pair that only a dump has: a ``format`` version, which no description file carries,
    beside the ``objects`` list that is the dictionary's own shape. Enough to recognise a
    dump this version wrote and one a later version will, which is the point - what a reader
    needs to be told about a file it is holding does not depend on the format being one
    this DDD could read.
    """
    return "format" in data and isinstance(data.get("objects"), list)


class _RefusedKeyError(ValueError):
    """A key of an object the reading refuses: a ``ValueError`` to every reader of
    :func:`parse_json_text`, and the key it is about to the loader's second parse, which places
    the refusal at that key (:func:`_first_refusal`), or at the object holding it where no pointer
    spells the key (:func:`_located`). Or a string the key's value holds, at the indexes ``under``
    it - the value itself where there are none - which is no refusal of the key: its reason does
    not name the key (``of_key``)."""

    def __init__(
        self, key: str, reason: str, under: tuple[int, ...] = (), *, of_key: bool = True
    ) -> None:
        super().__init__(reason)
        self.place: tuple[int | str, ...] = (key, *under)
        self.of_key = of_key


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Refuse an object that spells the same key twice, which json itself allows.

    Parsers resolve the duplication silently - the last spelling wins - so the value the
    author reads first is not the value the tool would use, and in a grown description
    file that is a debugging session. Refusing it turns the guess into a finding.
    """
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _spelled_twice(key)
        result[key] = value
    return result


def _spelled_twice(key: str) -> _RefusedKeyError:
    """The refusal of an object spelling ``key`` twice (:func:`_reject_duplicate_keys`)."""
    msg = (
        f"key '{key}' appears twice in one object; json would silently keep the last spelling, "
        "so decide which one stays"
    )
    return _RefusedKeyError(key, msg)


def _read_members(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """An object, as :func:`_reject_duplicate_keys` reads it, member by member, and refused
    besides where a key, or a string its value holds, holds a lone surrogate: the hook of a text
    that spells one (:func:`_spells_a_surrogate`), and of the loader's second parse.

    A lone surrogate is one half of the pair of escapes json writes for a character beyond the
    basic plane, written without the other: python's reader keeps it, and no utf-8 text holds it,
    so no file DDD writes, no line of its report and no answer of ``ddd gui`` could carry it - a
    description holding one checked clean, and every command writing it then ended at 2 on
    python's codec error. Python's reader calls no hook for an array, so a string in one is looked
    for by the hook of the object holding the array (:func:`_first_lone`); the document's own,
    where it is a string or an array, by :func:`parse_json_text` once the parse is done. A key
    holding one is refused before it is weighed as a key spelled twice, so that no refusal quotes
    it.
    """
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _spelled_twice(key)
        escape = _lone_surrogate(key)
        if escape is not None:
            raise _RefusedKeyError(key, _a_lone_surrogate(escape), of_key=False)
        lone = _first_lone(value) if isinstance(value, str | list) else None
        if lone is not None:
            under, escape = lone
            raise _RefusedKeyError(key, _a_lone_surrogate(escape), under, of_key=False)
        result[key] = value
    return result


_SURROGATE_ESCAPE = re.compile(r"\\u[dD][89a-fA-F]")
"""json's escape of one half of a surrogate pair, ``\\ud800`` to ``\\udfff``, which python's
reader makes a lone surrogate of where the other half does not follow it."""


def _spells_a_surrogate(text: str) -> bool:
    """Whether ``text`` spells its way to a lone surrogate: by its escape
    (:data:`_SURROGATE_ESCAPE`), or by the character itself, which utf-8 cannot encode. A text
    that spells neither has no string holding one, and is read with no hook looking for one: one
    look at the whole text, where a look at each of its strings doubled the reading of a large
    description."""
    if _SURROGATE_ESCAPE.search(text) is not None:
        return True
    if text.isascii():
        return False
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False


def _lone_surrogate(text: str) -> str | None:
    """The first lone surrogate ``text`` holds, as the escape json writes for it, or ``None``:
    the one kind of character utf-8 cannot encode."""
    if text.isascii():
        return None
    try:
        text.encode("utf-8")
    except UnicodeEncodeError as refused:
        return f"\\u{ord(text[refused.start]):04x}"
    return None


def _first_lone(value: Any) -> tuple[tuple[int, ...], str] | None:
    """Where in ``value`` - a string, or an array as python's reader builds one - the first string
    holding a lone surrogate is, as it is written, and the surrogate (:func:`_lone_surrogate`);
    ``None`` where there is none, and for anything else.

    An object in an array is passed over: its hook looked at it as it closed. An array holding
    neither a string nor an array is passed over whole, in one look at the kinds of its elements,
    so that an ``init`` of a million numbers costs little more than that look."""
    stack: list[tuple[Any, tuple[int, ...]]] = [(value, ())]
    while stack:
        node, under = stack.pop()
        if isinstance(node, str):
            escape = _lone_surrogate(node)
            if escape is not None:
                return under, escape
        elif isinstance(node, list) and not _TEXT_OR_ARRAY.isdisjoint(map(type, node)):
            stack.extend((node[index], (*under, index)) for index in reversed(range(len(node))))
    return None


_TEXT_OR_ARRAY = frozenset({str, list})
"""The kinds of element :func:`_first_lone` looks into: a string, and an array, which may hold one.
A number, a truth value and ``null`` hold none, and an object's strings were looked at by its
hook."""


def _a_lone_surrogate(escape: str) -> str:
    """What every reader of a description says of a string holding the lone surrogate ``escape``:
    the loader where it is written, and :func:`parse_json_text` to every other reader."""
    return (
        f"'{escape}' is a lone surrogate, which no utf-8 text holds; DDD has no representation "
        "for it"
    )


_BYTE_ORDER_MARK = (
    "the json begins with a byte order mark, and DDD reads past only the one a file may start "
    "with: delete this one"
)
"""What every reader of a description says of a text that begins with a byte order mark, once
the one a file may begin with is read past (:func:`_text_of`): a file that begins with two, and a
value typed with one, which no reader reads past. Python's reader names the codec a programmer
would decode it with."""


def _too_many_digits() -> str:
    """What DDD says of a whole number of more digits than python converts to an integer, a bound
    the interpreter is run with (:func:`sys.get_int_max_str_digits`, 4300 by default): the loader
    at the number, and :func:`parse_json_text` to every other reader (:func:`_read_whole`).
    Python's reader refuses one with advice to raise the bound, for a number no datatype holds."""
    return (
        f"a whole number of more than {sys.get_int_max_str_digits()} digits, which DDD does "
        "not read; no datatype holds more than 64 bits"
    )


@dataclass(frozen=True, slots=True)
class _Refused:
    """What the second parse holds in place of a value the reading refuses: the check it is
    refused under, why, and where it came in the order the parse met the refusals - and whether
    it refuses a key, whose reason names it."""

    order: int
    check: str
    reason: str
    of_key: bool


@dataclass(frozen=True, slots=True)
class _Members:
    """An object as the second parse holds it: every member it spells, in order - one key
    spelled twice kept twice, so that nothing under the spelling json would drop is dropped -
    and the refusal of one of its keys, at that key, where the reading refused one: or of a string
    a key's value holds, at its place under the key (:class:`_RefusedKeyError`)."""

    pairs: list[tuple[str, Any]]
    refused: tuple[tuple[int | str, ...], _Refused] | None = None


class _Holding:
    """The hooks of the second parse: each wraps the hook the reading itself is made with, and
    holds the refusal it raises where the value would go, in the order the parse meets them,
    rather than raising it. So the second parse refuses what the first refused, in its words,
    and the first refusal it holds is the one the first raised: what :func:`_reject_constant`,
    :func:`_read_float` and :func:`_read_whole` raise is held in place of the value - a whole
    number's as ``schema``, which SPEC 3 has for it - and a :class:`_RefusedKeyError` of
    :func:`_read_members` at the place it names. A string of the document's own, where it is a
    string or an array, is looked at once the parse is done, as :func:`parse_json_text` looks at
    it (:meth:`document`): after every hook."""

    def __init__(self) -> None:
        self._met = 0

    def _held(self, check: str, reason: str, *, of_key: bool = False) -> _Refused:
        self._met += 1
        return _Refused(self._met, check, reason, of_key)

    def _read[Read](
        self, hook: Callable[[str], Read], literal: str, check: str = "json-syntax"
    ) -> Read | _Refused:
        try:
            return hook(literal)
        except ValueError as refusal:
            return self._held(check, str(refusal))

    def constant(self, name: str) -> float | _Refused:
        """``NaN``, ``Infinity`` or ``-Infinity``, as :func:`_reject_constant` reads it."""
        return self._read(_reject_constant, name)

    def number(self, literal: str) -> float | _Refused:
        """A number with a fraction or an exponent, as :func:`_read_float` reads it."""
        return self._read(_read_float, literal)

    def whole(self, literal: str) -> int | _Refused:
        """A whole number, as :func:`_read_whole` reads it."""
        return self._read(_read_whole, literal, "schema")

    def members(self, pairs: list[tuple[str, Any]]) -> _Members:
        """An object, as :func:`_read_members` reads it, every spelling kept."""
        try:
            _read_members(pairs)
        except _RefusedKeyError as refusal:
            held = self._held("json-syntax", str(refusal), of_key=refusal.of_key)
            return _Members(pairs, (refusal.place, held))
        return _Members(pairs)

    def document(self, document: Any) -> Iterator[tuple[_Refused, _Trail]]:
        """The document's own string, or the first of its own array, holding a lone surrogate, as
        :func:`parse_json_text` refuses it (:func:`_first_lone`), with the way down to it."""
        lone = _first_lone(document)
        if lone is not None:
            under, escape = lone
            yield self._held("json-syntax", _a_lone_surrogate(escape)), _down(None, under)


type _Trail = tuple[int | str, _Trail] | None
"""The way down to a value, read up from it: its own key or index, then its parent's trail.
Shared by every value under one place, so that a step down costs one pair however deep it is."""


def _refusals(document: Any) -> Iterator[tuple[_Refused, _Trail]]:
    """Every refusal the second parse held in ``document``, with the way down to it.

    Walked with a stack of its own, not by recursion: the document is as deep as the parse went,
    which is deeper than python's own stack lets a recursive walk go."""
    stack: list[tuple[Any, _Trail]] = [(document, None)]
    while stack:
        node, trail = stack.pop()
        if isinstance(node, _Refused):
            yield node, trail
        elif isinstance(node, _Members):
            if node.refused is not None:
                place, refused = node.refused
                yield refused, _down(trail, place)
            stack.extend((value, (key, trail)) for key, value in node.pairs)
        elif isinstance(node, list):
            stack.extend((value, (index, trail)) for index, value in enumerate(node))


def _first_refusal(text: str) -> tuple[_Refused, _Trail] | None:
    """The first thing the reading refuses in ``text``, which :func:`parse_json_text` refused,
    and the way down to where it is written: found by a second parse that holds each refusal
    where it meets it rather than raising it (:class:`_Holding`).

    What ends that parse before the document does is raised, there being no document to point
    into: a ``json.JSONDecodeError`` where the text past the refusal is no json, and
    ``RecursionError`` where it nests deeper than the parse goes (:func:`_refused_where`)."""
    holding = _Holding()
    document = json.loads(
        text,
        parse_constant=holding.constant,
        parse_float=holding.number,
        parse_int=holding.whole,
        object_pairs_hook=holding.members,
    )
    held = [*_refusals(document), *holding.document(document)]
    return min(held, key=lambda found: found[0].order, default=None)


def _down(trail: _Trail, place: tuple[int | str, ...]) -> _Trail:
    """The trail down to ``place``, read from the value ``trail`` leads down to."""
    for step in place:
        trail = (step, trail)
    return trail


def _unwound(trail: _Trail) -> tuple[int | str, ...]:
    """The place a trail leads down to, read from the top of the document."""
    place: list[int | str] = []
    while trail is not None:
        step, trail = trail
        place.append(step)
    return tuple(reversed(place))


def fingerprint(data: bytes) -> str:
    """What says whether a file changed since it was read: the SHA-256 of its bytes, in hex.

    Here beside :func:`parse_json_text`, and public for the same reason: the loader records it of
    every file it reads (:class:`FileRead`) and the edit engine checks an edit against it
    (:mod:`ddd.editing`), so that the fingerprint ``ddd gui`` publishes of a file and the one an
    edit of that file is checked against are one rule.
    """
    return hashlib.sha256(data).hexdigest()


def top_level_kind(data: Any) -> str | None:
    """The first of :data:`FILE_KINDS` at the top level of a document as :func:`parse_json_text`
    reads one, or ``None`` where it is no object or holds none of them.

    Tolerant where the loader's own reading of a kind is not: a file stating two kinds is refused
    with a ``file-kind`` finding, and still named by the first of them here. What ``ddd gui``
    shows a file as (:func:`ddd.gui.session.kind_of`), by this one rule whether the file is one an
    analysis read (:class:`FileRead`) or one a reader would add to the project.
    """
    if isinstance(data, dict):
        return next((key for key in FILE_KINDS if key in data), None)
    return None


@dataclass(frozen=True, slots=True)
class FileRead:
    """One file as the loader read it: the fingerprint of its bytes and what its top level says
    it is.

    What ``ddd gui`` describes each file of a revision by, so that a revision says of a file what
    its own analysis parsed rather than what the disk holds once that analysis is over. Read again
    afterwards, a file saved in between was fingerprinted as saved, beside an index of the bytes
    read before the save, and a plan pointing by that index carried the new fingerprint: it passed
    the edit's stale check and changed whatever the save had moved into the place the index
    recorded.
    """

    fingerprint: str
    """:func:`fingerprint` of the bytes read: of none at all, for a file that could not be read."""

    kind: str | None
    """:func:`top_level_kind` of the document the bytes parsed to; ``None`` where they parsed to
    none."""

    name: str | None
    """The string ``name`` of the block :attr:`kind` names, where it has one."""

    @classmethod
    def of(cls, data: bytes, parsed: Any) -> FileRead:
        """What a file holding ``data`` is read as, ``parsed`` being the document those bytes
        parsed to, or ``None`` where they parsed to none."""
        kind = top_level_kind(parsed)
        block = parsed[kind] if kind is not None else None
        named = block.get("name") if isinstance(block, dict) else None
        return cls(fingerprint(data), kind, named if isinstance(named, str) else None)


@dataclass(frozen=True, slots=True)
class LoadedComponent:
    """A component description together with where it came from."""

    path: Path
    component: Component

    @property
    def name(self) -> str:
        return self.component.name

    def location(self, pointer: str = "component") -> Location:
        return Location(self.path, pointer)

    def declaration_location(self, index: int, suffix: str = "") -> Location:
        pointer = f"component.interface[{index}]"
        if suffix:
            pointer = f"{pointer}.{suffix}"
        return Location(self.path, pointer)


@dataclass(frozen=True, slots=True)
class LoadedProject:
    """A project description together with where it came from."""

    path: Path
    project: Project

    @property
    def name(self) -> str:
        return self.project.name


@dataclass(frozen=True, slots=True)
class LoadedType:
    """One declared type together with where it was declared.

    One per type rather than one per file, because everything downstream refers to a type by
    name and a finding about it has to point at the entry that declared it.
    """

    path: Path
    index: int
    """Position in the list of its file, which is what the location points at."""

    declared: AnyType
    """The entry itself: a structure or a scalar type."""

    container: str = "types"
    """Pointer of the list holding the entry: ``types`` in a types file, ``component.types``
    for a type a component declares inline. Only the location differs; a declared type is
    the same thing in either home."""

    @property
    def name(self) -> str:
        return self.declared.name

    @property
    def structure(self) -> StructType | None:
        """The entry as a structure, or nothing if it names a scalar or an external type."""
        return self.declared if isinstance(self.declared, StructType) else None

    @property
    def external(self) -> ExternalType | None:
        """The entry as an external type, or nothing if DDD declares this type itself."""
        return self.declared if isinstance(self.declared, ExternalType) else None

    def location(self, suffix: str = "") -> Location:
        pointer = f"{self.container}[{self.index}]"
        if suffix:
            pointer = f"{pointer}.{suffix}"
        return Location(self.path, pointer)


@dataclass(frozen=True, slots=True)
class LoadedUnit:
    """One declared unit together with where it was declared.

    One per unit rather than one per file, for the reason :class:`LoadedType` gives: a
    finding about a unit has to point at the entry that declared it.
    """

    path: Path
    index: int
    """Position in the ``units`` list of its file, which is what the location points at."""

    declared: UnitDeclaration

    @property
    def unit(self) -> str:
        return self.declared.unit

    def location(self) -> Location:
        return Location(self.path, f"units[{self.index}]")


@dataclass(frozen=True, slots=True)
class LoadedSection:
    """One declared section together with where it was declared."""

    path: Path
    index: int
    """Position in the ``sections`` list of its file, which is what the location points at."""

    declared: SectionDeclaration

    @property
    def section(self) -> str:
        return self.declared.section

    def location(self) -> Location:
        return Location(self.path, f"sections[{self.index}]")


@dataclass(frozen=True, slots=True)
class LoadedRaster:
    """One declared raster together with where it was declared."""

    path: Path
    index: int
    """Position in the ``rasters`` list of its file, which is what the location points at."""

    declared: RasterDeclaration

    @property
    def raster(self) -> str:
        return self.declared.raster

    def location(self) -> Location:
        return Location(self.path, f"rasters[{self.index}]")


@dataclass(frozen=True, slots=True)
class LoadedConstant:
    """One declared constant together with where it was declared.

    One per constant rather than one per file, for the reason :class:`LoadedType` gives: a
    finding about a constant has to point at the entry that declared it.
    """

    path: Path
    index: int
    """Position in the list of its file, which is what the location points at."""

    declared: ConstantDeclaration

    container: str = "constants"
    """Pointer of the list holding the entry: ``constants`` in a constants file,
    ``component.constants`` for a constant a component declares inline."""

    @property
    def name(self) -> str:
        return self.declared.name

    @property
    def value(self) -> int | float:
        return self.declared.value

    def location(self, suffix: str = "") -> Location:
        pointer = f"{self.container}[{self.index}]"
        if suffix:
            pointer = f"{pointer}.{suffix}"
        return Location(self.path, pointer)


class _Located(Protocol):
    """A loaded entry that knows where it was declared."""

    def location(self) -> Location: ...


@dataclass(frozen=True, slots=True)
class LoadedPlugin:
    """A plugin together with where the project named it, for the note on a clash."""

    plugin: Plugin
    spelling: str
    origin: Location


@dataclass(frozen=True, slots=True)
class Workspace:
    """Everything DDD knows after reading the file tree."""

    root: Path
    name: str
    description: str
    components: tuple[LoadedComponent, ...]
    projects: tuple[LoadedProject, ...]
    types: tuple[LoadedType, ...] = ()
    """The declared types of the project, from its types files and its components alike,
    sorted by name.

    One registry whichever home declared an entry: a type a component declares inline is the
    same project wide name a types file would have given it. Sorted rather than in include
    order so that a project produces the same output whichever way its ``includes`` happen
    to expand; the order of *members* inside a structure is the author's and is preserved,
    because that one decides the layout.
    """

    units: tuple[LoadedUnit, ...] = ()
    """The unit vocabulary the project declares, sorted by spelling: the union of what every
    units file declares.

    Whether units are checked at all is for :attr:`units_files` to say, not for this tuple: a
    units file declaring nothing leaves this empty and still opts the project in, so that every
    stated unit is checked against nothing.
    """

    units_files: tuple[Path, ...] = ()
    """The units files the loader read, in the order it read them, whatever they declare.

    What opts a project into the unit check: with any of them, every stated unit is checked
    against :attr:`units`. The files decide it rather than the units they declare, so that taking
    a unit nothing states out of the vocabulary - the last one included - never changes what is
    checked.

    A units file that does not match its schema is one of them as well, and it cannot change a
    finding: the file fails the run with its own ``schema`` error, which cannot be relaxed, and
    nothing that reports findings analyses a project whose loading filed an error - the hover
    resolving one anyway throws its findings away.

    Not the list :attr:`ddd.lsp.units.VocabularyProject.files` holds: a plan reads that one out
    of the description's own ``includes`` alone, telling a units file by the ``units`` key at its
    top whether it loads or not, where this one holds every units file of the tree, a
    sub-project's included.
    """

    unit_entries: tuple[LoadedUnit, ...] = ()
    """Every entry of the units files that loaded, in the order they were read.

    ``units`` keeps one declaration of a spelling, the one the duplicate rule keeps, which is
    all the check against the vocabulary needs; a unit listed twice is a ``duplicate-unit``
    finding and is here twice.
    Renaming a unit needs both: an entry left out of the rename would still list the old
    spelling, in a file the rename said it had rewritten.
    """

    sections: tuple[LoadedSection, ...] = ()
    """The memory sections the project declares, sorted by name.

    Unlike a unit, a section is a reference rather than a spelling: a definition naming one
    that no file declares is ``unknown-section``, whether or not any sections file exists -
    a section without declared properties would be a name the checks can say nothing about.
    """

    rasters: tuple[LoadedRaster, ...] = ()
    """The measurement rasters the project declares, sorted by name.

    A reference the way a section is: a definition naming one that no file declares is
    ``unknown-raster``, whether or not any rasters file exists, because an event nothing
    describes is a name the a2l could only write as a number nobody chose.
    """

    constants: tuple[LoadedConstant, ...] = ()
    """The named constants the project declares, from its constants files and its
    components alike, sorted by name.

    A constant is a reference the way a section is: a shape naming one that nothing declares
    is ``unknown-constant``, whether or not any constants file exists, because a name
    without a value is a dimension nothing can resolve.
    """

    read_paths: tuple[Path, ...] = ()
    """Every file the loader opened, whatever came of it.

    Deliberately not derived from ``components`` and ``projects``: a file that was read and
    then rejected - a duplicate component name, a schema error - is still a file this project
    is built out of, and editing it has to make the build run DDD again. Leaving it out is how
    a build system ends up never noticing the fix.
    """

    plugin_paths: tuple[Path, ...] = ()
    """The files of the plugins the project names, in project order, each once.

    A plugin decides what the generated artefacts say as much as a component does, so a
    build has to run DDD again when one changes; ``sources()`` lists them for that reason.
    Those a project names and could not load are here too, a ``.py`` spelling being a file
    whether or not it imports, as a missing include is a source: the edit that repairs one is
    what the build has to notice. A package is every ``.py`` file of it, and a module spelling
    that failed to import is the file the finder locates for it. A module with no file - one
    planted into ``sys.modules`` - or one the finder cannot locate either, is not here, and
    neither is a dotted module name a read that runs no plugin skipped, which the finder would
    import packages to locate (:func:`~ddd.plugins.plugin_files`).
    """

    plugins: tuple[Plugin, ...] = ()
    """The plugins the project files name, in project order, each once; none in a read that runs
    no plugin (``plugin-skipped``).

    Empty for a component read on its own: only a project names plugins, which is why a
    block in such a run is reported by ``unknown-extension``, a check the editor's
    standalone mode holds back for exactly that reason.
    """

    skipped: tuple[str, ...] = field(kw_only=True)
    """The plugins the project files name that this read did not run, as ``--no-plugins`` asks,
    by the spelling of each entry, once for each entry, in the order they were read: empty where
    every plugin ran, and for a component read on its own. This read's alone, where the bag it
    reported through may hold another's (:attr:`~ddd.diagnostics.DiagnosticBag.skipped`)."""

    project_extensions: dict[str, dict[str, Any]] = field(default_factory=dict)
    """The settings block of each plugin, as the project files wrote it, by plugin name."""

    project_settings: dict[str, BaseModel] = field(default_factory=dict)
    """The settings of each plugin that declares a project model, by plugin name: the instance
    its block - as the project files wrote it, or ``{}`` where none states it - was validated
    into, once, while the files were read.

    The one the dictionary's dump of the settings is written from, and of which every hook of
    a run over the project is handed a shallow copy (:meth:`settings`), so that the dump and
    the hooks hold one value: a default drawn afresh at each validation, a time or a uuid, is
    drawn once. A block that did not validate has none."""

    point_counts: PointCounts = PointCounts.NONE
    """The project's default for where tables store their point counts, as the one project
    file stating it wrote it; ``none`` when no file does, and for a component read alone."""

    locations: dict[str, Location] = field(default_factory=dict)
    """Where each declared name is written: its producing declaration, else the first one
    naming it, since a consumer's declaration is still where a reader looks for the object."""

    def sources(self) -> tuple[Path, ...]:
        """Every file this workspace is built out of, sorted and without duplicates: those that
        were read, and the files of the plugins the project names, read or not
        (:attr:`plugin_paths`).

        What a build system needs in order to know when to run DDD again: the root file
        alone is not enough, because a project pulls its components in through ``includes``.
        Sorted by code point of the POSIX spelling, as the matches of an include are, rather than
        as the platform compares a path.
        """
        return tuple(sorted({self.root, *self.read_paths, *self.plugin_paths}, key=Path.as_posix))

    def __hash__(self) -> int:
        """Every field but the three mappings, which cannot be hashed."""
        return hash(
            tuple(
                getattr(self, entry.name)
                for entry in fields(self)
                if entry.name not in ("project_extensions", "project_settings", "locations")
            )
        )

    def locate(self, name: str) -> Location | None:
        """Where a plugin's finding about the object ``name`` belongs, or ``None`` when no
        component names it - a leaf, or a name the plugin made up."""
        return self.locations.get(name)

    def settings(self, plugin: Plugin) -> BaseModel | None:
        """What a hook of ``plugin`` is handed as its settings: a shallow copy (``model_copy()``)
        of the instance its project block was validated into (:attr:`project_settings`), or
        ``None`` for a plugin that declares no project model - and for one whose block did not
        validate, which no run hands a hook.

        Copying validates nothing and draws nothing, so the copy holds the value the dump was
        written from; a field a hook assigns is the copy's alone, so the next hook, and the next
        comparison ``ddd gui`` runs over a revision, is handed the validated value. A nested
        value changed in place is the instance's still. Shallow rather than deep: a deep copy
        fails on a value that cannot be copied, a lock held in a private attribute, where
        nothing failed before. Guarded as the model's own code, as every other call of it is.
        """
        validated = self.project_settings.get(plugin.name)
        if validated is None:
            return None
        with guarding_plugin_model(plugin.name, "copying its settings"):
            return validated.model_copy()


def read_json_document(path: Path) -> dict[str, Any] | None:
    """The json object a file holds, or nothing, without saying a word about why not.

    What a caller deciding *which reader* a file belongs to needs: whichever reader it then
    reaches is the one with something to say about it, and a failure here is one that reader
    meets again and reports properly. Read through the same hooks as everything else - a
    duplicate key is refused here too - so that a document this accepts is one the reader
    would accept, and may therefore be handed straight back to it rather than read a second
    time. A 45 MB dump costs about a third of a second per pass.
    """
    quiet = DiagnosticBag()
    text = _read_text(path, quiet, None)
    if text is None:
        return None
    return _parse_json(text, path, quiet)


def load_dictionary(
    path: Path, bag: DiagnosticBag, document: dict[str, Any] | None = None
) -> DataDictionary | None:
    """Read a data dictionary that ``ddd dump`` wrote earlier.

    The counterpart of :func:`load_workspace`: it takes the resolved form rather than the
    description files, which is what makes a published dictionary usable as a baseline long
    after the sources of that delivery have moved on.

    The path is resolved first, as the root of a workspace is: everything reported about
    this file - that it does not exist, that its json is malformed, that its format is one
    this version cannot read, that a field does not validate - is located at it, and the
    ``location`` of a finding is an absolute path whether the caller typed one or not.

    ``document`` is what :func:`read_json_document` already read out of that same file, so a
    caller that had to look inside it to decide whose file it is does not pay for the read
    and the parse twice. Left out - or ``None``, which is what that function answers for a
    file it could not read at all - the file is read here, and the failure is reported.
    """
    path = resolve_path(path)
    data = document
    if data is None:
        text = _read_text(path, bag, None)
        if text is None:
            return None

        # Read through the same hooks a description file goes through, rather than handed to
        # pydantic's own parser: that one has no ``object_pairs_hook``, so a dump spelling one
        # key twice - ``"name": "P", "name": "Q"`` - kept the last spelling silently and came
        # back as a delivery of a project the file says twice it is not. What a description
        # may not do, an archived dictionary of the same project may not do either.
        data = _parse_json(text, path, bag)
        if data is None:
            return None

    # The version is read before the document is validated, not after. A dictionary from a
    # later DDD is precisely one that carries fields this version does not know, and the
    # contract forbids unknown fields - so validating first would answer "extra inputs are
    # not permitted", which tells the reader nothing about what actually happened. Reading it
    # anyway is not an option either: the parts this version does understand would compare
    # clean and the rest would silently count as unchanged.
    if not _dictionary_format_is_supported(data, path, bag):
        return None

    try:
        return DataDictionary.model_validate(data)
    except ValidationError as error:
        # The document goes with the error, as it does for a description: without it every
        # segment below the first is judged by its spelling alone, so a punctuated key under
        # ``extensions`` was dropped from the pointer and two malformed blocks counted as
        # one finding about the whole block.
        _report_validation_error(path, error, bag, document=data)
        return None


def _dictionary_format_is_supported(data: dict[str, Any], path: Path, bag: DiagnosticBag) -> bool:
    """Whether the ``format`` of a dumped dictionary is one this version can read.

    Tolerant about everything except the version itself: a document carrying no ``format``, or
    spelling it as something that is not a version at all, is left to the real validation to
    report properly - the field is a strict whole number of at least 1, so a spelling this
    cannot compare is refused there, with a pointer at the key.
    """
    found = data.get("format", DICTIONARY_FORMAT)
    if not isinstance(found, int) or isinstance(found, bool) or found <= DICTIONARY_FORMAT:
        return True
    bag.add(
        "schema",
        f"this dictionary is in format {found}, and this DDD understands up to "
        f"{DICTIONARY_FORMAT}; use a newer DDD to read it",
        Location(path, "format"),
    )
    return False


def load_workspace(
    path: Path,
    bag: DiagnosticBag,
    *,
    includes: Sequence[str] | None = None,
    files_read: dict[Path, FileRead] | None = None,
    plugin_defects_are_findings: bool = False,
    run_plugins: bool = True,
) -> Workspace | None:
    """Load ``path`` (a project or a single component file) and everything it includes.

    Returns ``None`` only when the root file itself is unusable; every other problem but a
    plugin's own model that raises (below) is reported through ``bag``, so that as many
    findings as possible are collected in one run.

    ``includes`` replaces the root project's own list for this one read, and the root's only:
    what the Files tab judges a removal by is the project exactly as it would be, every file
    read from disk and one list differing. Never taken from a request - the server computes it.

    ``files_read``, where given, is filled with what each file the loader opened was read as
    (:class:`FileRead`), whatever came of it - the root's too, where no workspace comes back. What
    ``ddd gui`` describes the files of a revision by; a caller that does not ask fingerprints
    nothing.

    A plugin's own model that raises while a block is validated against it is a usage error
    (:class:`~ddd.plugins.PluginError`) ending the load, which is what ``ddd check`` and the
    commands over the analysis answer to. ``plugin_defects_are_findings`` has the load go on
    instead and report each as ``plugin-invalid`` at the block: for a caller that wants what
    the project names - ``ddd sources`` and ``ddd artefacts`` - whatever a plugin's defect.

    ``run_plugins`` false is a read that runs no plugin, as ``--no-plugins`` asks: no module a
    description names is imported, and each entry naming one is ``plugin-skipped`` where it is
    written and noted on ``bag`` (:meth:`~ddd.diagnostics.DiagnosticBag.skip`), its files those
    found without running anything (:func:`~ddd.plugins.plugin_files`). Once one was skipped, a
    block naming no loaded plugin is carried as written rather than ``unknown-extension``: which
    plugin owns a block is known only once the plugins ran.
    """
    return _Loader(
        bag,
        includes=includes,
        files_read=files_read,
        plugin_defects_are_findings=plugin_defects_are_findings,
        run_plugins=run_plugins,
    ).load(path)


@dataclass(slots=True)
class _Walked:
    """A project whose entries the walk followed, kept so that a shallower route can walk it
    again (:meth:`_Loader._revisit`)."""

    depth: int
    """How many files lay above it on the shallowest route the walk has met it by, the route its
    entries were last followed from: its level, less one."""

    named: list[tuple[Path, Location]] = field(default_factory=list)
    """Each file its entries name, with the entry naming it, in the order they are written: an
    entry's pattern expanded once, so that walking the project again reports nothing of it
    again."""


def keeping_order(path: Path, pointer: str) -> tuple[str, tuple[tuple[bool, int | str], ...]]:
    """Where a declaration written at ``pointer`` of the file ``path`` stands among those of its
    name, the first being the one the loader keeps: by the path as text, in code point order,
    then by the pointer, an index read as the number it is
    (:func:`~ddd.diagnostics.index_order`).

    Public so that what describes a name by one of its declarations - the Units tab of ``ddd gui``
    (:func:`ddd.project_units.description_of`) - names the one the loader kept."""
    return path.as_posix(), index_order(pointer)


def _written_order(entry: _Located) -> tuple[str, tuple[tuple[bool, int | str], ...]]:
    """Where a declaration stands among those of its name, by where it is written
    (:func:`keeping_order`)."""
    where = entry.location()
    return keeping_order(where.path, where.pointer)


@dataclass(frozen=True, slots=True)
class _Held:
    """A declaration a component's file holds, which goes where the component is dropped."""

    kind: str
    """``declaration``, ``type`` or ``constant``: the list of the component holding it."""

    name: str
    location: Location


def _held(loaded: LoadedComponent) -> list[_Held]:
    """What a component's file declares, as the file writes it: its declarations, then the
    types and the constants it declares inline."""
    component = loaded.component
    return [
        *(
            _Held("declaration", declaration.definition.name, loaded.declaration_location(index))
            for index, declaration in enumerate(component.interface)
        ),
        *(
            _Held("type", entry.name, loaded.location(f"component.types[{index}]"))
            for index, entry in enumerate(component.types or ())
        ),
        *(
            _Held("constant", entry.name, loaded.location(f"component.constants[{index}]"))
            for index, entry in enumerate(component.constants or ())
        ),
    ]


def _traced(entry: _Held, component: str, check: str, *, kept_too: bool) -> str:
    """What ``incomplete-project`` says of a declaration ``entry`` dropped with ``component``,
    the duplicate's ``check`` relaxed to ``ignore``: only what holds of it.

    One the component kept declares too is dropped for that one, which the data dictionary
    carries; only a declaration the component kept lacks is not in the data dictionary; and a
    type or a constant it lacks goes with its component, which says nothing of a file of the
    project declaring it as well. "A declaration", not "this", where the component kept declares
    it too: the language server shows the finding at that one as well (``_mirrors``).
    """
    why = f"and the {check} that says why is not reported"
    if kept_too:
        named = "" if entry.kind == "declaration" else f"{entry.kind} "
        return (
            f"a declaration of {named}'{entry.name}' by {component} is dropped for the kept "
            f"component's own, {why}"
        )
    if entry.kind == "declaration":
        return (
            f"the declaration of '{entry.name}' by {component} is not in the data dictionary: "
            f"its component is dropped for the one kept, {why}"
        )
    return (
        f"the {entry.kind} '{entry.name}' of {component} is dropped with its component, for the "
        f"one kept, {why}"
    )


_HELD_NOUNS: Final = {
    "declaration": ("the declaration of", "the declarations of"),
    "type": ("the type", "the types"),
    "constant": ("the constant", "the constants"),
}
"""How :func:`_listed` names one, and more than one, of each kind of :class:`_Held`."""


def _listed(held: Sequence[_Held]) -> str:
    """``the declarations of 'Y' and 'Z', the type 'Speed_t' and the constant 'N'``."""
    quoted: dict[str, list[str]] = {}
    for entry in held:
        quoted.setdefault(entry.kind, []).append(f"'{entry.name}'")
    groups = [
        f"{_HELD_NOUNS[kind][len(names) > 1]} {_and(names)}" for kind, names in quoted.items()
    ]
    return _and(groups)


def _and(parts: Sequence[str]) -> str:
    """``A``, ``A and B``, ``A, B and C``."""
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


class _Loader:
    def __init__(
        self,
        bag: DiagnosticBag,
        *,
        includes: Sequence[str] | None = None,
        files_read: dict[Path, FileRead] | None = None,
        plugin_defects_are_findings: bool = False,
        run_plugins: bool,
    ) -> None:
        self._bag = bag
        self._plugin_defects_are_findings = plugin_defects_are_findings
        self._run_plugins = run_plugins
        self._skipped: list[str] = []
        """The plugins this read skipped, by the spelling of each entry (:attr:`Workspace.skipped`):
        the read's own, never read off ``bag``, which another read may have noted skips on as
        well."""
        self._root_includes = includes
        self._files_read = files_read
        self._components: list[LoadedComponent] = []
        """Every component read, in the order read; once the tree is read, the ones kept
        (:meth:`_settle`)."""
        self._projects: list[LoadedProject] = []
        # Every entry each vocabulary is declared with, in the order read, a name declared twice
        # among them twice: once the tree is read, :meth:`_settle` keeps one of each name in the
        # registries below.
        self._types: list[LoadedType] = []
        self._unit_entries: list[LoadedUnit] = []
        self._sections: list[LoadedSection] = []
        self._rasters: list[LoadedRaster] = []
        self._constants: list[LoadedConstant] = []
        self._units_files: list[Path] = []
        self._types_by_name: dict[str, LoadedType] = {}
        self._units_by_name: dict[str, LoadedUnit] = {}
        self._sections_by_name: dict[str, LoadedSection] = {}
        self._rasters_by_name: dict[str, LoadedRaster] = {}
        self._constants_by_name: dict[str, LoadedConstant] = {}
        self._seen_paths: set[Path] = set()
        self._read_paths: set[Path] = set()
        self._walked: dict[Path, _Walked] = {}
        """Every project whose entries the walk followed, by its path."""
        self._deep_includes: dict[tuple[Path, Location], int] = {}
        """The entries the depth cap held back, by the file each names and the entry, with the
        level that file would have been at. One leaves when a shallower route follows it
        (:meth:`_revisit`); what is left once the tree is read is reported where no route read
        its file (:meth:`_report_deep_includes`)."""
        self._plugins_by_name: dict[str, LoadedPlugin] = {}
        self._plugin_files: dict[Path, None] = {}
        self._project_blocks: dict[str, tuple[dict[str, Any], Location]] = {}
        self._project_settings: dict[str, BaseModel] = {}
        self._point_counts: tuple[PointCounts, Location] | None = None

    def load(self, path: Path) -> Workspace | None:
        root = resolve_path(path)
        data = self._read_json(root, origin=None)
        if data is None:
            return None
        self._check_extension(root)
        kind = self._detect_kind(root, data)
        if kind is None:
            return None

        refusal = _INCLUDE_ONLY_KINDS.get(kind)
        if refusal is not None:
            self._bag.add("file-kind", refusal, Location(root))
            return None

        if kind == "component":
            component = self._load_component(root, data)
            if component is None:
                return None
            # The types and constants the component declares inline resolve in a run on the
            # component alone, which is what makes a self-contained library file listable
            # and checkable by itself. Standalone vocabularies cannot reach such a run - only
            # a project lists them - so those registries are left at their empty defaults.
            self._settle()
            self._validate_blocks(root)
            return Workspace(
                root=root,
                name=component.name,
                description=component.component.description,
                components=tuple(self._components),
                projects=(),
                types=tuple(sorted(self._types_by_name.values(), key=lambda entry: entry.name)),
                constants=tuple(
                    sorted(self._constants_by_name.values(), key=lambda entry: entry.name)
                ),
                read_paths=tuple(sorted(self._read_paths)),
                plugins=self._loaded_plugins,
                skipped=tuple(self._skipped),
                plugin_paths=self._plugin_paths,
                project_extensions={
                    name: block for name, (block, _) in self._project_blocks.items()
                },
                project_settings=dict(self._project_settings),
                locations=self._locations(),
            )

        project = self._load_project(root, data, stack=())
        if project is None:
            return None
        self._report_deep_includes()
        self._settle()
        self._validate_blocks(root)
        return Workspace(
            root=root,
            name=project.name,
            description=project.project.description,
            components=tuple(self._components),
            projects=tuple(self._projects),
            types=tuple(sorted(self._types_by_name.values(), key=lambda entry: entry.name)),
            units=tuple(sorted(self._units_by_name.values(), key=lambda entry: entry.unit)),
            unit_entries=tuple(self._unit_entries),
            units_files=tuple(self._units_files),
            sections=tuple(
                sorted(self._sections_by_name.values(), key=lambda entry: entry.section)
            ),
            rasters=tuple(sorted(self._rasters_by_name.values(), key=lambda entry: entry.raster)),
            constants=tuple(sorted(self._constants_by_name.values(), key=lambda entry: entry.name)),
            read_paths=tuple(sorted(self._read_paths)),
            plugins=self._loaded_plugins,
            skipped=tuple(self._skipped),
            plugin_paths=self._plugin_paths,
            project_extensions={name: block for name, (block, _) in self._project_blocks.items()},
            project_settings=dict(self._project_settings),
            point_counts=self._point_counts[0] if self._point_counts else PointCounts.NONE,
            locations=self._locations(),
        )

    def _read_json(self, path: Path, origin: Location | None) -> dict[str, Any] | None:
        # Recorded before anything can go wrong with it: a file that turns out to be
        # unreadable, malformed or rejected is still one this project is built out of, and a
        # build system has to run DDD again when it changes - especially then.
        self._read_paths.add(path)
        # Read as bytes first, so that what is noted of the file is of the very bytes parsed: a
        # file that could not be read as read empty, as ddd gui has always described one, and
        # one whose bytes are no text by those bytes.
        data = _read_bytes(path, self._bag, origin)
        if data is None:
            self._noted(path, b"", None)
            return None
        text = _text_of(data, path, self._bag, origin)
        if text is None:
            self._noted(path, data, None)
            return None
        parsed = _parse_json(text, path, self._bag)
        self._noted(path, data, parsed)
        return parsed

    def _noted(self, path: Path, data: bytes, parsed: dict[str, Any] | None) -> None:
        """What ``path`` was read as, kept where the caller asked for each file's
        :class:`FileRead`."""
        if self._files_read is not None:
            self._files_read[path] = FileRead.of(data, parsed)

    def _check_extension(self, path: Path) -> None:
        if not path.name.lower().endswith(DDD_SUFFIX):
            self._bag.add(
                "file-extension",
                f"'{path.name}' is a DDD description file and has to be named '*{DDD_SUFFIX}'",
                Location(path),
            )

    def _detect_kind(self, path: Path, data: dict[str, Any]) -> str | None:
        if _is_a_dumped_dictionary(data):
            # Said before the count below, which would otherwise describe this file as a
            # vocabulary stating three kinds at once - "file has 'types' and 'constants' and
            # 'rasters' at the top level" - a file nobody wrote. A dump is the one json a
            # user of DDD has at hand beside a description, and the two are easy to confuse
            # at a prompt; what it needs is the command that does take it.
            self._bag.add(
                "file-kind",
                "this is a dumped data dictionary, not a description; hand it to "
                "'ddd compare' as a baseline or a candidate",
                Location(path),
            )
            return None
        present = [key for key in FILE_KINDS if key in data]
        if len(present) > 1:
            listed = " and ".join(f"'{key}'" for key in present)
            self._bag.add(
                "file-kind",
                f"file has {listed} at the top level; it must have exactly one",
                Location(path),
            )
            return None
        if present:
            return present[0]
        keys = ", ".join(sorted(data)) or "none"
        offered = ", ".join(f"'{kind}'" for kind in FILE_KINDS)
        self._bag.add(
            "file-kind",
            f"missing top level key, one of {offered} (found: {keys})",
            Location(path),
        )
        return None

    def _load_component(self, path: Path, data: dict[str, Any]) -> LoadedComponent | None:
        try:
            model = ComponentFile.model_validate(data)
        except ValidationError as error:
            self._report_validation_error(path, error, data)
            return None

        loaded = LoadedComponent(path=path, component=model.component)
        self._components.append(loaded)
        return loaded

    def _settle(self) -> None:
        """Keep one declaration of each name declared more than once, and report every other.

        Once the tree is read rather than as each file is, so that the one kept is a property of
        the files and not of the order the includes are read in: of the declarations of a name,
        it is the one in the file whose resolved path sorts first by code point, and of two in
        one file the one written first (:func:`_written_order`). Each other is dropped, whatever
        its ``duplicate-<noun>`` is reported as (:meth:`_drop`).

        The components go first: one dropped takes the types and constants it declares with it,
        and only those of the components kept join the vocabularies (:meth:`_register_embedded`).
        """
        kept = self._kept(
            self._components, key=lambda loaded: loaded.name, noun="component", held=_held
        )
        self._components = [loaded for loaded in self._components if kept[loaded.name] is loaded]
        for loaded in self._components:
            self._register_embedded(loaded)
        self._types_by_name = self._kept(self._types, key=lambda entry: entry.name, noun="type")
        self._units_by_name = self._kept(
            self._unit_entries, key=lambda entry: entry.unit, noun="unit"
        )
        self._sections_by_name = self._kept(
            self._sections, key=lambda entry: entry.section, noun="section"
        )
        self._rasters_by_name = self._kept(
            self._rasters, key=lambda entry: entry.raster, noun="raster"
        )
        self._constants_by_name = self._kept(
            self._constants, key=lambda entry: entry.name, noun="constant"
        )

    def _kept[LoadedT: _Located](
        self,
        declared: Sequence[LoadedT],
        *,
        key: Callable[[LoadedT], str],
        noun: str,
        held: Callable[[LoadedT], list[_Held]] | None = None,
    ) -> dict[str, LoadedT]:
        """The declaration kept of each name, by name, each other dropped (:meth:`_drop`).

        ``held`` names what a declaration's file holds that goes with it, a component's
        declarations; an entry of a vocabulary holds nothing more. The names are weighed in
        sorted order, so that the findings are filed alike whichever order the files were read
        in.
        """
        by_name: dict[str, list[LoadedT]] = {}
        for entry in declared:
            by_name.setdefault(key(entry), []).append(entry)
        kept: dict[str, LoadedT] = {}
        for name in sorted(by_name):
            first, *dropped = by_name[name]
            if dropped:
                first, *dropped = sorted(by_name[name], key=_written_order)
            kept[name] = first
            for entry in dropped:
                gone = None if held is None else (held(entry), held(first))
                self._drop(entry, first, f"{noun} '{name}'", f"duplicate-{noun}", gone)
        return kept

    def _drop(
        self,
        dropped: _Located,
        kept: _Located,
        what: str,
        check: str,
        held: tuple[list[_Held], list[_Held]] | None,
    ) -> None:
        """Report a declaration dropped for the one kept of its name, and what went with it.

        At the declaration dropped, with a note at the one kept and a note naming what goes: the
        declaration itself, and with a component everything its file declares (the first of
        ``held``, the second being what the component kept declares).
        Relaxed to ``ignore``, that finding is not seen, so what it would have named is
        ``incomplete-project`` instead, as a declaration the analysis drops for a cause relaxed
        to ``ignore`` is: the entry itself, or each declaration the component's file holds, each
        worded by what holds of it (:func:`_traced`) and noted at what the component kept
        declares of its name, else at the component kept.
        """
        kept_here = ("the declaration kept", kept.location())
        gone = "this declaration is dropped"
        if held is not None and held[0]:
            gone = f"{gone}, and with it {_listed(held[0])}"
        notes = [kept_here, (gone, None)]
        reported = self._bag.add(check, f"{what} is already declared", dropped.location(), notes)
        if reported is not None:
            return
        if held is None:
            self._bag.add(
                "incomplete-project",
                f"a declaration of {what} is dropped for the one kept, and the {check} that says "
                f"why is not reported",
                dropped.location(),
                notes=[kept_here],
            )
            return
        gone_with, kept_with = held
        also: dict[tuple[str, str], Location] = {}
        for entry in kept_with:
            also.setdefault((entry.kind, entry.name), entry.location)
        for entry in gone_with:
            there = also.get((entry.kind, entry.name))
            self._bag.add(
                "incomplete-project",
                _traced(entry, what, check, kept_too=there is not None),
                entry.location,
                notes=[("the declaration kept", kept.location() if there is None else there)],
            )

    def _register_embedded(self, loaded: LoadedComponent) -> None:
        """Declare the types and constants a component kept declares inline.

        Beside the entries of the vocabulary files, so that a name declared twice is weighed by
        the one duplicate rule wherever each declaration lives - embedded against embedded,
        embedded against a vocabulary file, either way round (:meth:`_settle`). Only the
        location differs: ``component.types[0]`` instead of ``types[0]``.
        """
        component = loaded.component
        self._types.extend(
            LoadedType(loaded.path, index, declared, container="component.types")
            for index, declared in enumerate(component.types or ())
        )
        self._constants.extend(
            LoadedConstant(loaded.path, index, declared, container="component.constants")
            for index, declared in enumerate(component.constants or ())
        )

    def _load_vocabulary[ModelT: BaseModel, EntryT, LoadedT: _Located](
        self,
        path: Path,
        data: dict[str, Any],
        *,
        kind: str,
        file_model: type[ModelT],
        entries: Callable[[ModelT], tuple[EntryT, ...]],
        wrap: Callable[[Path, int, EntryT], LoadedT],
        declared: list[LoadedT],
        noun: str,
    ) -> None:
        """Read one vocabulary file and add each entry it declares to ``declared``.

        The one shape behind the vocabulary loaders below: validate the file and wrap every
        entry together with where it was declared. A name two entries declare is weighed once
        the tree is read (:meth:`_settle`), so that which of them stands does not depend on the
        order the files are read in.

        A file whose list is empty loads, and is filed here as ``empty-vocabulary``: once, for
        all five kinds, rather than by each loader. ``kind`` is the top level key that made the
        file one of its kind, and so the pointer of that list - the finding is drawn at what
        declares nothing, where an editor underlines the empty list and not the whole file.
        """
        try:
            model = file_model.model_validate(data)
        except ValidationError as error:
            self._report_validation_error(path, error, data)
            return

        listed = entries(model)
        if not listed:
            self._bag.add(
                "empty-vocabulary",
                f"{kind} file '{path.name}' declares no {noun}",
                Location(path, kind),
            )
        declared.extend(wrap(path, index, entry) for index, entry in enumerate(listed))

    def _load_types(self, path: Path, data: dict[str, Any]) -> None:
        """Read a type description and declare what it holds.

        A type is declared under its name, and of two files declaring ``Engine_t`` the one whose
        path sorts first keeps it, the other refused rather than quietly winning or losing:
        which of two layouts the generated c gets is not something an include order should
        decide.
        """
        self._load_vocabulary(
            path,
            data,
            kind="types",
            file_model=TypesFile,
            entries=lambda model: model.types,
            wrap=LoadedType,
            declared=self._types,
            noun="type",
        )

    def _load_units(self, path: Path, data: dict[str, Any]) -> None:
        """Read a unit vocabulary and declare what it holds.

        A unit is declared under its spelling, and a second declaration of ``Nm`` is refused
        rather than merged: two files declaring one unit is either a copy that will drift or a
        disagreement about its description, and neither is worth keeping quiet. Each entry is
        kept among :attr:`Workspace.unit_entries`, the one refused too, since a rename rewrites
        it, and the file among :attr:`Workspace.units_files`, whatever it declares.
        """
        self._units_files.append(path)
        self._load_vocabulary(
            path,
            data,
            kind="units",
            file_model=UnitsFile,
            entries=lambda model: model.units,
            wrap=LoadedUnit,
            declared=self._unit_entries,
            noun="unit",
        )

    def _load_sections(self, path: Path, data: dict[str, Any]) -> None:
        """Read a section description and declare what it holds.

        A section is declared under its name, and a second declaration of ``.calib`` is refused
        rather than merged: two files declaring one section is either a copy that will drift or
        a disagreement about its properties, and neither is worth keeping quiet.
        """
        self._load_vocabulary(
            path,
            data,
            kind="sections",
            file_model=SectionsFile,
            entries=lambda model: model.sections,
            wrap=LoadedSection,
            declared=self._sections,
            noun="section",
        )

    def _load_rasters(self, path: Path, data: dict[str, Any]) -> None:
        """Read a raster description and declare what it holds.

        A raster is declared under its name, and a second declaration of ``10ms`` is refused
        rather than merged, because the two would carry different event numbers; the one kept
        is the one whose file's path sorts first, never the one that loaded first.
        """
        self._load_vocabulary(
            path,
            data,
            kind="rasters",
            file_model=RastersFile,
            entries=lambda model: model.rasters,
            wrap=LoadedRaster,
            declared=self._rasters,
            noun="raster",
        )

    def _load_constants(self, path: Path, data: dict[str, Any]) -> None:
        """Read a constant vocabulary and declare what it holds.

        A constant is declared under its name, and a second declaration of ``PRESSURE_CELLS``
        is refused rather than merged: two files declaring one constant is either a copy that
        will drift or a disagreement about its value, and a size that depends on which file
        loads first is exactly what the vocabulary exists to prevent.
        """
        self._load_vocabulary(
            path,
            data,
            kind="constants",
            file_model=ConstantsFile,
            entries=lambda model: model.constants,
            wrap=LoadedConstant,
            declared=self._constants,
            noun="constant",
        )

    def _load_project(
        self,
        path: Path,
        data: dict[str, Any],
        stack: tuple[Path, ...],
    ) -> LoadedProject | None:
        try:
            model = ProjectFile.model_validate(data)
        except ValidationError as error:
            self._report_validation_error(path, error, data)
            return None

        loaded = LoadedProject(path=path, project=model.project)
        self._projects.append(loaded)

        for index, spelling in enumerate(model.project.plugins):
            self._load_plugin(spelling, Location(path, f"project.plugins[{index}]"), path.parent)
        for name, block in model.project.extensions.items():
            self._register_settings(name, block, Location(path, f"project.extensions.{name}"))
        if model.project.point_counts is not None:
            self._register_point_counts(
                model.project.point_counts, Location(path, "project.point_counts")
            )

        walked = _Walked(len(stack))
        self._walked[path] = walked
        child_stack = (*stack, path)
        entries: Sequence[str] = model.project.includes
        if not stack and self._root_includes is not None:
            # The root alone: it is the one project loaded with an empty stack, and a
            # sub-project keeps the list its own file gives it.
            entries = tuple(self._root_includes)
        for index, pattern in enumerate(entries):
            origin = Location(path, f"project.includes[{index}]")
            for included in self._expand(path, pattern, origin, {path}):
                walked.named.append((included, origin))
                self._load_include(included, origin, child_stack)
        return loaded

    def _locations(self) -> dict[str, Location]:
        """Where each declared name is written, a producer's declaration winning over a
        consumer's, and the first of either otherwise."""
        found: dict[str, Location] = {}
        produced: set[str] = set()
        for loaded in self._components:
            for index, declaration in enumerate(loaded.component.interface):
                name = declaration.definition.name
                if declaration.scope.is_producer and name not in produced:
                    produced.add(name)
                    found[name] = loaded.declaration_location(index)
                elif name not in found:
                    found[name] = loaded.declaration_location(index)
        return found

    @property
    def _loaded_plugins(self) -> tuple[Plugin, ...]:
        """The plugins in the order the project files named them, each once."""
        return tuple(loaded.plugin for loaded in self._plugins_by_name.values())

    @property
    def _plugin_paths(self) -> tuple[Path, ...]:
        """The files of the plugins the project names, in the order it named them, each once -
        the ones that failed to load among them, and every file of a package."""
        return tuple(self._plugin_files)

    def _load_plugin(self, spelling: str, origin: Location, base: Path) -> None:
        """Import one plugin the project names and note its files, whether or not it loaded.

        A plugin that stopped importing is the file a build has to go on watching: its repair
        is what runs the generation again. A read that runs no plugin skips it instead, and notes
        what of it can be found without running anything.
        """
        if self._run_plugins:
            self._import_plugin(spelling, origin, base)
        else:
            self._skip_plugin(spelling, origin)
        for path in plugin_files(spelling, base, run_plugins=self._run_plugins):
            self._plugin_files.setdefault(path)

    def _skip_plugin(self, spelling: str, origin: Location) -> None:
        """Report a plugin the project names as not run, as ``--no-plugins`` asks, where it is
        named: once for each entry, since nothing says which of them name one module."""
        self._skipped.append(spelling)
        self._bag.skip(spelling)
        self._bag.add(
            "plugin-skipped",
            f"plugin '{spelling}' did not run, as --no-plugins asks: its checks did not run and "
            f"its blocks were not validated",
            origin,
        )

    def _import_plugin(self, spelling: str, origin: Location, base: Path) -> None:
        """Import one plugin the project names, or report why it could not be.

        Both failures have a fixed severity, like ``file-not-found`` and ``schema``: a project
        cannot be interpreted without the plugins it names, so there is nothing to relax.
        """
        try:
            plugin = load_plugin(spelling, base)
        except PluginNotFoundError as error:
            self._bag.add("plugin-not-found", str(error), origin)
            return
        except PluginInvalidError as error:
            self._bag.add("plugin-invalid", str(error), origin)
            return
        previous = self._plugins_by_name.get(plugin.name)
        if previous is not None:
            # The same module named twice loads to one object and is nothing; a different
            # module claiming a name in use is the second of two plugins, refused.
            if previous.plugin is not plugin:
                self._bag.add(
                    "plugin-invalid",
                    f"plugin '{plugin.name}' is already provided by '{previous.spelling}'",
                    origin,
                    notes=[("first named here", previous.origin)],
                )
            return
        self._plugins_by_name[plugin.name] = LoadedPlugin(plugin, spelling, origin)
        self._bag.register(plugin.checks)

    def _register_settings(self, name: str, block: dict[str, Any], location: Location) -> None:
        previous = self._project_blocks.get(name)
        if previous is not None:
            self._bag.add(
                "schema",
                f"the settings of plugin '{name}' are already stated",
                location,
                notes=[("first stated here", previous[1])],
            )
            return
        self._project_blocks[name] = (block, location)

    def _register_point_counts(self, value: PointCounts, location: Location) -> None:
        """One default per tree. A second file restating it agrees and is accepted; one stating
        another value is refused like a second plugin settings block, since two files cannot
        both decide how the image is laid out."""
        previous = self._point_counts
        if previous is None:
            self._point_counts = (value, location)
        elif previous[0] is not value:
            self._bag.add(
                "schema",
                f"point_counts is already stated as '{previous[0].value}'",
                location,
                notes=[("first stated here", previous[1])],
            )

    def _validate_blocks(self, root: Path) -> None:
        """Every extension block against the model of the plugin that owns it.

        One pass at the end rather than at each file, because a component included before
        the sub-project that names its plugin would otherwise be refused for a block that is
        about to become valid. A block on a consumer is validated too: whose claim it is comes
        later, in the analysis, and a typo is a typo either way.

        The instance each project block is validated into is kept (``project_settings``): the
        dictionary's dump of the settings is written from it, and every hook is handed a copy of
        it, so that nothing validates a project's settings again.
        """
        plugins = {name: loaded.plugin for name, loaded in self._plugins_by_name.items()}
        for name, (block, location) in sorted(self._project_blocks.items()):
            settings = self._validate_block(
                plugins.get(name), name, block, location, on_project=True
            )
            if settings is not None:
                self._project_settings[name] = settings
        for plugin in self._loaded_plugins:
            # A plugin whose settings have a required field, in a project stating none: the
            # finding belongs where the block would be written.
            if plugin.project_model is not None and plugin.name not in self._project_blocks:
                location = Location(root, f"project.extensions.{plugin.name}")
                settings = self._validate_block(plugin, plugin.name, {}, location, on_project=True)
                if settings is not None:
                    self._project_settings[plugin.name] = settings
        for loaded in self._components:
            for index, declaration in enumerate(loaded.component.interface):
                for name, block in declaration.definition.extensions.items():
                    suffix = f"definition.extensions.{name}"
                    location = loaded.declaration_location(index, suffix)
                    self._validate_block(plugins.get(name), name, block, location, on_project=False)

    def _validate_block(
        self,
        plugin: Plugin | None,
        name: str,
        block: dict[str, Any],
        location: Location,
        *,
        on_project: bool,
    ) -> BaseModel | None:
        """The instance ``block`` validates into against the model of the plugin that owns it,
        or ``None`` where it does not - the reason reported. A block no loaded plugin owns, in a
        read that skipped a plugin, may be that plugin's: it is carried as written, and the skip
        is what was reported (``plugin-skipped``).

        A block holding what no writer carries is refused for that first, whoever owns it
        (:func:`_uncarried`), and nothing else is asked of it: neither who owns it, nor its
        plugin's model, which would take ``1e400`` for infinity, and a whole number past 64 bits
        as it is."""
        uncarried = list(_uncarried(block))
        for place, sentence in uncarried:
            self._bag.add(*_schema_at(location.path, location.pointer, place, sentence))
        if uncarried:
            return None
        if plugin is None:
            if self._skipped:
                return None
            self._bag.add(
                "unknown-extension",
                f"'{name}' names no plugin this project loads; a block only means something "
                f"to the plugin that owns it",
                location,
            )
            return None
        model = plugin.project_model if on_project else plugin.object_model
        if model is None:
            where = "the project" if on_project else "a definition"
            self._bag.add(
                "schema", f"plugin '{name}' takes no 'extensions' block on {where}", location
            )
            return None
        try:
            with guarding_plugin_model(name, "validating an 'extensions' block"):
                return model.model_validate(block)
        except ValidationError as error:
            _report_validation_error(
                location.path, error, self._bag, prefix=location.pointer, document=block
            )
        except PluginError as error:
            if not self._plugin_defects_are_findings:
                raise
            self._bag.add("plugin-invalid", str(error), location)
        return None

    def _expand(
        self, source: Path, pattern: str, origin: Location, excluded: set[Path]
    ) -> list[Path]:
        """Resolve one include entry into a list of existing files, by :func:`expand_include`,
        reporting an entry that reaches none as ``include-empty``."""
        try:
            matches = expand_include(source, pattern, excluded)
        except (OSError, ValueError, NotImplementedError) as error:
            self._bag.add("include-empty", f"cannot expand pattern '{pattern}': {error}", origin)
            return []
        if not matches:
            self._bag.add("include-empty", f"pattern '{pattern}' matches no file", origin)
        return matches

    def _load_include(
        self,
        path: Path,
        origin: Location,
        stack: tuple[Path, ...],
    ) -> None:
        if path in stack:
            chain = " -> ".join(item.name for item in (*stack, path))
            self._bag.add("include-cycle", f"include cycle: {chain}", origin)
            return
        if path in self._seen_paths:
            # Diamond shaped include graphs are fine, the file is simply used once. Kept ahead
            # of the depth cap below as the cheap half of the same rule: a file already read is
            # in the workspace whatever route reaches for it next, so it is never held back as
            # too deep and _report_deep_includes has one crossing fewer to weigh. A project
            # this route meets at a shallower level than the walk followed it from is walked
            # again from here, so that what it includes is too.
            self._revisit(path, stack)
            return
        if len(stack) >= _MAX_INCLUDE_DEPTH:
            # Not reported here: this entry is not followed either way, but some other, shallower
            # entry may still read the file, and then nothing is left out and the finding would
            # be false. Recorded and answered by _report_deep_includes once the tree is read.
            self._deep_includes[path, origin] = len(stack) + 1
            return
        self._seen_paths.add(path)

        data = self._read_json(path, origin)
        if data is None:
            return
        self._check_extension(path)
        kind = self._detect_kind(path, data)
        if kind == "component":
            self._load_component(path, data)
        elif kind == "project":
            self._load_project(path, data, stack)
        elif kind == "types":
            self._load_types(path, data)
        elif kind == "units":
            self._load_units(path, data)
        elif kind == "sections":
            self._load_sections(path, data)
        elif kind == "rasters":
            self._load_rasters(path, data)
        elif kind == "constants":
            self._load_constants(path, data)

    def _revisit(self, path: Path, stack: tuple[Path, ...]) -> None:
        """Walk a project again where a route meets it at a shallower level than the walk
        followed its entries from, so that they are followed from there: an entry the depth cap
        held back is followed now, as any entry is the first time, and every other carries the
        shallower level on to the project it names, walked again in turn where that is
        shallower for it too.

        The walk goes depth first, in the order the entries are written, so the first route it
        meets a project by is the first written rather than the shallowest, and an entry that
        crossed the cap on that route may be within the cap on another. Walked again from each
        shallower route it is met by, a project has its entries followed from the shallowest
        route there is in the end, whichever entry is written first: a file some route reaches
        within the cap is read, and an entry left to :meth:`_report_deep_includes` crosses the
        cap on every route.

        Nothing is read a second time: not the project's file, its plugins or its settings, not
        a file it includes, and no entry it followed before is followed again but to carry the
        level on - so a cycle, an empty pattern or a file that cannot be read is reported once,
        where the walk met it first.
        """
        walked = self._walked.get(path)
        if walked is None or walked.depth <= len(stack):
            return
        walked.depth = len(stack)
        child_stack = (*stack, path)
        for included, origin in walked.named:
            if self._deep_includes.pop((included, origin), None) is None:
                self._revisit(included, child_stack)
            else:
                self._load_include(included, origin, child_stack)

    def _report_deep_includes(self) -> None:
        """Report the entries that crossed the depth cap on a file nothing else read.

        Held back until the whole tree is read because the loader walks the entries in the
        order they are written, and a file refused at the cap on one route is often read
        within the cap on another - so reporting at the crossing makes the finding depend on
        which of two includes the author happened to write first, and says a file was left
        out while it sits in the workspace. A file in ``_seen_paths`` by the end was read,
        wherever from, so its crossings are dropped. A project a route met at a shallower
        level than the walk followed it from was walked again from there (:meth:`_revisit`),
        so an entry still held back crosses the cap on every route that reaches it.

        One finding per crossing entry rather than per file left out: an entry is a line
        someone wrote and can shorten, and two over-deep routes onto the same file are two
        of them. Reporting the file once would have to pick one of the two entries to point
        at, and the one it picks is whichever route was walked first - which is the ordering
        this holding back is here to make invisible.
        """
        for (path, origin), depth in self._deep_includes.items():
            if path in self._seen_paths:
                continue
            self._bag.add(
                "include-depth",
                f"'{path.name}' is included {depth} levels deep; DDD reads at most "
                f"{_MAX_INCLUDE_DEPTH}, so this entry and everything under it is left out",
                origin,
            )

    def _report_validation_error(
        self, path: Path, error: ValidationError, document: Any = None
    ) -> None:
        _report_validation_error(path, error, self._bag, document=document)


def _read_text(path: Path, bag: DiagnosticBag, origin: Location | None) -> str | None:
    """Read a file's text, reporting anything that stops it instead of raising: its bytes, by
    :func:`_read_bytes`, and the text they hold, by :func:`_text_of`."""
    data = _read_bytes(path, bag, origin)
    if data is None:
        return None
    return _text_of(data, path, bag, origin)


def _text_of(data: bytes, path: Path, bag: DiagnosticBag, origin: Location | None) -> str | None:
    """The text a file's bytes hold, or a finding saying why they hold none.

    ``utf-8-sig`` rather than ``utf-8``: a byte order mark is what several Windows editors put
    in front of a file, and refusing those would be pedantry about a file that is otherwise
    perfectly good json. Windows PowerShell 5.1's redirection puts UTF-16's mark there and
    writes UTF-16, which is no utf-8: it is refused, as any file that is not utf-8 is.

    Decoded by :class:`io.TextIOWrapper`, as reading the file as text decodes it, rather than by
    ``bytes.decode``: the wrapper reads a line ended by a carriage return, alone or before a line
    feed, as ended by a line feed, and the start of a byte order mark with nothing after it as no
    text at all, where ``bytes.decode`` keeps the one and refuses the other. So the text parsed
    is the text parsed before the loader came to read the bytes first, and every finding of the
    read stands where it stood. Whatever stops it is a finding, as every failure of the read is
    (:func:`_read_bytes`): a file whose text is too large to be held, too.
    """
    where = origin or Location(path)
    try:
        with TextIOWrapper(BytesIO(data), encoding="utf-8-sig") as text:
            return text.read()
    except UnicodeDecodeError as error:
        bag.add(
            "json-syntax",
            f"'{path.as_posix()}' is not valid utf-8 (byte {error.start}): DDD description "
            f"files are utf-8, so save it in that encoding",
            where,
        )
    except MemoryError:
        bag.add("file-not-found", f"'{path.as_posix()}' is too large to read into memory", where)
    return None


def _read_bytes(path: Path, bag: DiagnosticBag, origin: Location | None) -> bytes | None:
    """Read a file's bytes, reporting anything that stops it instead of raising.

    Every failure has to come back as a located finding: the loader's promise is that one
    run reports as much as it can, and an exception escaping from here would end the run
    with a bare python message and throw away everything already collected.
    """
    where = origin or Location(path)
    try:
        if path.is_dir():
            bag.add(
                "file-not-found",
                f"'{path.as_posix()}' is a directory, not a description file",
                where,
            )
            return None
        return path.read_bytes()
    except FileNotFoundError:
        bag.add("file-not-found", f"file '{path.as_posix()}' does not exist", where)
    except OSError as error:
        bag.add(
            "file-not-found",
            f"cannot read '{path.as_posix()}': {error.strerror or error}",
            where,
        )
    except ValueError as error:
        # A path the operating system cannot even represent, e.g. one with a NUL byte in it.
        bag.add("file-not-found", f"cannot read '{path.as_posix()}': {error}", where)
    except MemoryError:
        # A file larger than the memory left to this run - a log a careless include pattern
        # matched, most likely. The one way the read could fail that used to reach the caller
        # as a traceback, where every other is a located finding and the rest of the tree is
        # still read. Nothing of the file was kept, so the memory is back by the time this
        # line runs.
        bag.add(
            "file-not-found",
            f"'{path.as_posix()}' is too large to read into memory",
            where,
        )
    return None


def _report_validation_error(
    path: Path,
    error: ValidationError,
    bag: DiagnosticBag,
    prefix: str = "",
    document: Any = None,
) -> None:
    """One ``schema`` finding per place, in DDD's words (:func:`ddd.models.refusals.refusals`);
    ``prefix`` is the pointer of a nested document.

    ``document`` is the data that was validated, so that the pointer can tell a key of it from the
    name of a union branch; without it the shape of each segment decides.
    """
    for place, sentence in refusals(error, document, _UNION_TAGS):
        bag.add(*_schema_at(path, prefix, place, sentence))


def _schema_at(path: Path, prefix: str, place: Place, sentence: str) -> tuple[str, str, Location]:
    """The ``schema`` finding saying ``sentence`` of ``place``, a place of the document at the
    pointer ``prefix`` of the file ``path`` (:func:`_located`)."""
    pointer, key = _located(place)
    located = ".".join(part for part in (prefix, pointer) if part)
    return "schema", f"{key}{sentence}", Location(path, located)


def _uncarried(block: dict[str, Any]) -> Iterator[tuple[Place, str]]:
    """Each place of the ``extensions`` block ``block`` no writer carries, and why: the block
    itself where it nests deeper than DDD reads a value (:data:`_BLOCK_TOO_DEEP`), and otherwise
    each number in it no writer carries (:func:`_not_carried`).

    No model of DDD reads a block - its plugin's does, which may take what it likes, or none does
    and the block is carried as written - so this walk is what holds every block to what the
    dictionary, and a plugin's backend reading it, can write. ``ddd dump`` wrote a number python's
    reader took for infinity as ``null``, and a whole number past 64 bits as its digits, which no
    datatype holds; and its serializer gave up on a block nested past its own depth, 96 levels for
    an object's on Windows. The check was clean each time. Held first to the depth of DDD's own an
    ``init`` is held to, so that the walk after it goes no deeper."""
    if nested_deeper_than(block, MAX_VALUE_DEPTH):
        yield (), _BLOCK_TOO_DEEP
        return
    stack: list[tuple[Any, Place]] = [(block, ())]
    while stack:
        node, place = stack.pop()
        if isinstance(node, dict):
            stack.extend((value, (*place, key)) for key, value in node.items())
        elif isinstance(node, list):
            if not _carried_as_a_whole(node):
                stack.extend((value, (*place, index)) for index, value in enumerate(node))
        else:
            refused = _not_carried(node)
            if refused is not None:
                yield place, refused


def _not_carried(value: Any) -> str | None:
    """Why no writer carries ``value``, a value of a block that holds no other, in the words the
    models refuse it with where they read it: a number python's reader took for infinity
    (:data:`~ddd.models.refusals.TOO_LARGE`), and a whole number past 64 bits
    (:func:`~ddd.models.common.within_64_bits`), quoted as they quote it; ``None`` where every
    writer carries it."""
    if isinstance(value, float) and math.isinf(value):
        return TOO_LARGE
    try:
        within_64_bits(value)
    except ValueError as refused:
        return quoted(str(refused), value)
    return None


def _carried_as_a_whole(array: list[Any]) -> bool:
    """Whether every element of ``array``, an array of a block, is one every writer carries as it
    is, told without a look at each: an array of nothing but strings, truth values and ``null``,
    or of numbers alone whose least and greatest a writer carries, every other lying between
    them. An array of a million numbers costs a pass over its kinds, and one for each end."""
    kinds = set(map(type, array))
    if kinds <= _PLAIN:
        return True
    return kinds <= _NUMBERS and all(_not_carried(end) is None for end in (min(array), max(array)))


_PLAIN = frozenset({str, bool, type(None)})
"""The kinds of element of an array of a block that no writer refuses: text, the two truth values
and ``null``."""

_NUMBERS = frozenset({int, float, bool})
"""The kinds of element of an array of a block that compare as numbers, a truth value among
them."""

_BLOCK_TOO_DEEP = (
    f"an extensions block nests at most {MAX_VALUE_DEPTH} levels of arrays and objects, its own "
    "among them; this one nests deeper"
)
"""What the loader says of an ``extensions`` block nested deeper than DDD reads a value
(:data:`~ddd.models.common.MAX_VALUE_DEPTH`), at the block. That depth is DDD's own, and sits below
the two that gave up on such a block: the dictionary's serializer, which writes an object's block 96
levels deep on Windows, and pydantic's guard against recursion, which validates a plugin's model
that holds itself 99 levels deep on Windows and 255 elsewhere."""


def expand_include(
    source: Path, pattern: str, excluded: Collection[Path] = frozenset()
) -> list[Path]:
    """The files one ``includes`` entry of the project description ``source`` names, resolved.

    An entry that names a file is that file, tried before it is read as a pattern. The two
    readings only ever collide over the three characters a pattern is made of, and a directory
    carrying one of them is not a thing a project chooses: the cmake module writes every
    include of a collected project as a literal absolute path, so a checkout under
    ``C:/work/proj [v2]`` - a copy Windows or a user names that way - turned every one of them
    into a character class that matched nothing, and the whole build failed on a project whose
    files were all there. Where a file of that name exists, it is what the entry meant; where
    none does, the entry is expanded as it always was, so ``a[12].ddd.json`` still reaches
    ``a1`` and ``a2``. A project that wants the class where a file of its own spelling exists
    renames one of the two.

    Public so that what else has to know which files a project includes - the unit plans
    finding the units file a new unit goes into - reads an entry by the loader's own rule, and
    cannot come to another answer than the run that checks the project. A pattern pathlib
    refuses to expand raises what pathlib raised: ``OSError``, ``ValueError`` or
    ``NotImplementedError``. A ``**`` is a whole path component and names directories, so an
    entry ending in one names no file, and one that holds it among other characters is refused
    with ``ValueError``, on every python.
    """
    raw = Path(pattern)
    candidate = raw if raw.is_absolute() else source.parent / raw
    # `is_file()` rather than `exists()` for the second half: a directory of that name is no
    # more includable than a missing one, and reading it as a pattern is the better of the two
    # answers, a pattern being what it looks like. It answers False rather than raising for a
    # name the platform refuses outright, as every other reading here does.
    if not any(character in pattern for character in _GLOB_CHARACTERS) or candidate.is_file():
        return [resolve_path(candidate)]

    # The anchor decides where a pattern starts, not is_absolute(): on Windows both the rooted
    # '/shared/*.ddd.json' and the drive relative 'C:*.ddd.json' carry an anchor while
    # reporting is_absolute() as false, and handing either to Path.glob unchanged makes
    # pathlib refuse a non-relative pattern.
    anchor = raw.anchor
    base = _pattern_anchor(source.parent, raw)
    relative = raw.relative_to(anchor) if anchor else raw
    # A `**` is a whole path component naming directories, whichever python reads it: pathlib
    # answers a trailing one with directories alone up to 3.12 and with files too from 3.13, and
    # refuses a partial one (`**.ddd.json`) before 3.13 where 3.13 reads it as `*`. Decided here,
    # before pathlib is asked, so that one project is one project on every python.
    if any("**" in part and part != "**" for part in relative.parts):
        raise ValueError("a '**' is a whole path component, never a part of a name")
    if relative.parts and relative.parts[-1] == "**":
        return []
    found = list(dict.fromkeys(base.glob(relative.as_posix())))
    # Sorted by the POSIX spelling rather than by the Path, which compares as the platform
    # compares a path: case insensitively on Windows and by code point on Linux, so one project
    # loaded 'alpha' before 'Zeta' here and the other way round there, and the definition file
    # and the a2l of that project differed between two builds of the same sources. Names are
    # already ordered by code point, and so are these.
    return sorted(
        (
            resolved
            for match in found
            if match.is_file() and (resolved := resolve_path(match)) not in excluded
        ),
        key=Path.as_posix,
    )


def included_files(source: Path, entry: Any) -> list[Path]:
    """The files one ``includes`` entry names, or none for an entry the loader cannot expand -
    one that is not a string, or a pattern the loader or pathlib refuses - which the run has
    reported already.

    Beside :func:`expand_include` and public for the same reason it is: whatever asks which files
    a project includes - the unit plans, the vocabulary a shared files tab adds to and the rows
    of the Files tab among them - must not come to a different answer than the run that checks
    the project, and each client swallowing the three exceptions its own way is how they would
    drift apart.
    """
    if not isinstance(entry, str):
        return []
    try:
        return expand_include(source, entry, {source})
    except (OSError, ValueError, NotImplementedError):
        return []


def _pattern_anchor[Directory: PurePath](directory: Directory, pattern: PurePath) -> Directory:
    """Where a wildcard include starts walking: its own anchor, joined onto the project's.

    The same join the literal reading of the entry makes, so that the two agree. An anchor
    is not the whole story on Windows, where a spelling can carry one and still not be
    absolute: ``/shared/*.ddd.json`` is rooted on whichever drive the process happens to be
    on, and ``C:*.ddd.json`` means "on drive C, in whatever directory I am". Taken as the
    base, either expanded wherever ``ddd`` was run from, while the same spelling without a
    wildcard - ``C:inproject.ddd.json`` - was joined onto the project's own directory.
    Nobody writes the second spelling on purpose; the two answering differently is what
    there was to fix.
    """
    return directory / pattern.anchor if pattern.anchor else directory


def resolve_path(path: Path) -> Path:
    """Absolute, symlink free path; works for files that do not exist yet.

    A path the operating system refuses to even look at - one with a NUL byte in it, say -
    is handed back unresolved rather than raising. Where that refusal surfaces is otherwise
    a property of the platform: linux rejects such a path in ``resolve()`` while Windows
    carries it as far as the read. Degrading here puts every one of them through the same
    handler in :func:`_read_text`, so the run ends with one located finding on both. So is a
    path ``resolve()`` cannot resolve for any other reason it raises: on Windows an error its
    walk does not list, and on python 3.12 a loop of links, ``RuntimeError``, or a chain of
    about a thousand, ``RecursionError``, both of which 3.13's walks past. On 3.12 an include
    through such a loop ended ``ddd check`` in a traceback, and a request of ``ddd gui`` naming
    a path through one was answered ``500``; every route of it resolves a path a request names
    through here, but compare's baseline, which ``ddd.gui.compare`` resolves under a guard of its
    own as wide, and a page's path, which is never resolved.

    A leading ``~`` is left where it stands: expansion is the shell's, and a root named
    ``~x.ddd.json`` was being looked for in user ``x``'s home directory, a path its author
    never wrote.
    """
    try:
        return Path(path).resolve()
    except (OSError, ValueError, RuntimeError, RecursionError):
        # One clause, so that every python's NUL test enters it; RecursionError is a
        # RuntimeError already, and named for the chain of links 3.12 raises it on.
        return Path(path)


def _located(place: Place, *, said_last: bool = False) -> tuple[str, str]:
    """The pointer of a place, and the key it stops short of: a key the grammar of a pointer
    cannot spell (:func:`ddd.pointers.segments`) - one holding a ``.`` or a bracket, or none at
    all - is no step of a pointer, which would read ``a.b`` as two keys and ``c[1]`` as an index
    into ``c``. Nor is one holding a lone surrogate, which no report, answer or file carries
    (:func:`_lone_surrogate`). The finding is then at the object holding the key, and says which
    key it means, by its escape - but where that is the place's last key and the finding's own
    words name it already (``said_last``): a key spelled twice is named by its refusal.
    """
    for position, segment in enumerate(place):
        if isinstance(segment, str) and (
            segments(segment) != [segment] or _lone_surrogate(segment) is not None
        ):
            named = said_last and position == len(place) - 1
            return _pointer(place[:position]), "" if named else f"the key {written(segment)}: "
    return _pointer(place), ""


def _pointer(place: tuple[int | str, ...]) -> str:
    """The dotted pointer of a place: ``interface[0].definition.name``."""
    parts: list[str] = []
    for item in place:
        if isinstance(item, int):
            parts.append(f"[{item}]")
        elif parts:
            parts.append(f".{item}")
        else:
            parts.append(str(item))
    return "".join(parts)
