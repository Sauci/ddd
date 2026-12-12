"""Where in the text a json pointer points.

DDD locates a finding at ``component.interface[2].definition.unit`` rather than at a line,
and the reason is written down in the file formats documentation: a line number in a file that
is often generated or reformatted means very little, while the pointer is exactly where the
key sits whatever the formatting. An editor, though, draws on lines and columns, so somebody
has to bridge the two and it is this module.

The bridge is a second pass over the raw text, because the loader deliberately throws the
positions away: it hands the document to pydantic, which reports paths and not offsets. Rather
than thread offsets through the loader for the sake of one consumer, the text is scanned again
here, where the cost is one editor keystroke rather than every ``ddd check`` in every build.

Two behaviours are deliberate:

* **A member's span covers its key as well as its value.** Underlining ``"unit": "Hz"`` says
  which key is wrong; underlining ``"Hz"`` alone leaves the reader to look left.
* **A pointer that does not resolve falls back to its parent**, and so on up to the whole
  document. A finding shown slightly too high up is still a finding somebody can act on,
  where one dropped for lack of a span is a check that silently stopped running.

The module is a leaf: the plans, the edit engine and the two front ends all read a document
through it, so it imports the grammar of a pointer (:mod:`ddd.pointers`) and nothing else of
the package, and loads no protocol module when it is imported.
"""

from __future__ import annotations

import bisect
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final, cast

from ddd.pointers import parent_pointer, segments

_SPACE: Final = "[ \t\n\r]*"
"""Whitespace: any run of space, tab, line feed and carriage return, the four characters json
allows between its tokens - or none at all."""

_CHARACTERS: Final = r'[^"\\]*(?:\\.[^"\\]*)*'
"""A string's characters, up to its closing quote and not including it: runs of anything but a
quote or a backslash, a backslash taking the character after it along, so that an escaped quote
does not end the string. That character is never a line feed, which ``.`` would not take: json
escapes one as ``\\n``, and the scan reads only text that has parsed."""


def _matcher(pattern: str) -> Callable[[str, int], re.Match[str]]:
    """``pattern`` matched at a position of a text, typed as finding a match there.

    It does wherever the scan asks: every text it walks has parsed already, and each pattern
    takes what json allows at the place it is asked about. ``None`` is not looked for, because
    a document that has parsed cannot surprise the scanner (``Document.__init__``).
    """
    return cast(Callable[[str, int], re.Match[str]], re.compile(pattern).match)


_WHITESPACE: Final = _matcher(_SPACE)
"""Consumes whitespace (:data:`_SPACE`), possibly none."""

_STRING: Final = _matcher(_CHARACTERS)
"""Consumes a string's characters (:data:`_CHARACTERS`), from just past its opening quote to its
closing one, which it leaves."""

_LITERAL: Final = _matcher(r"[^,}\] \t\n\r]*")
"""Consumes a number, ``true``, ``false`` or ``null``: everything up to what can follow one - a
comma, a closing bracket or whitespace - or up to the end of the text."""

_KEY: Final = _matcher(f'("({_CHARACTERS})"){_SPACE}:{_SPACE}')
"""Consumes a member's key from its opening quote, then the colon and the whitespace around it,
up to the member's value. Group 1 is the key in its quotes, group 2 its characters as written."""

_AFTER_MEMBER: Final = _matcher(f'{_SPACE}(?:,{_SPACE}("({_CHARACTERS})"){_SPACE}:{_SPACE}|}})')
"""Consumes what follows a member's value: whitespace, then either a comma, the whitespace after
it and the next member's key as :data:`_KEY` consumes it, in the same two groups, or the closing
brace, with no group."""

_AFTER_ELEMENT: Final = _matcher(f"{_SPACE}(?:(,){_SPACE}|\\])")
"""Consumes what follows an element of an array: whitespace, then either a comma, group 1, and
the whitespace before the next element, or the closing bracket, with no group."""

_LINE_ENDING: Final = re.compile(r"\r\n|\r|\n")
"""One line ending, of any of the three spellings: what universal newlines make a line feed of."""

_LINE_FEED: Final = re.compile("\n")
"""Consumes one line feed: a line ends at each, and the next starts just past it."""


class Document:
    """One json document, and everything an editor needs to point into it.

    Built once per file per refresh: the scan and the line index are shared by every finding
    reported against that file, which is the difference between a linear pass and one per
    diagnostic.
    """

    def __init__(self, text: str) -> None:
        # The text alone, as ``tests/test_lsp.py``'s copy of the walk is built: how deep a
        # document the scan below reads depends on how this is called too, and on python 3.13 a
        # class whose ``__init__`` has a parameter the call leaves out is entered another way,
        # one frame of the recursion limit cheaper, which read one level deeper than the copy.
        self.text = text
        ending = _LINE_ENDING.search(text)
        self.newline = "\n" if ending is None else ending.group()
        """How the file this document stands for ends its lines, which a client applies an edit to
        as it stands, so an edit's line endings are spelled so (:meth:`spelled`). A buffer a client
        sent holds its own, the first its text uses; a closed file is read as python reads a file,
        every ending a line feed, and :func:`read` gives it the one it was read with."""
        self._line_starts = _line_starts(text)
        try:
            self.data: Any = json.loads(text)
            # Scanned without a single defensive branch: a document that has already parsed
            # cannot surprise the scanner - except by being deeper than the stack it has left.
            # The scan is under the same guard as the parse because the two give up at
            # different depths: this walk spends two frames per level where ``json.loads``
            # spends less, so a document deeper than about five hundred levels parses and then
            # dies here, which ended ``ddd id --assign`` in a traceback and the editor's server
            # on the first didOpen. Measured with arrays on a main thread of the Linux
            # development PC: the scan gave up past 495 to 497 levels on python 3.12 and 3.14
            # alike, the parse past 9,994 to 9,997 on 3.12 and past about 58,000 on 3.14, whose
            # parse only the thread's 8 MB stack bounds.
            scanner = _Scanner(text)
            scanner.value("")
        except (ValueError, RecursionError):
            # Caught mid edit, or nested too deeply for python to read. Either way there are
            # no spans to offer and no values to read, which every caller reads as "nothing
            # here" rather than as an error of its own.
            self.data = None
            self._spans: dict[str, tuple[int, int]] = {}
            self._texts: dict[str, tuple[int, int]] = {}
            self._values: dict[str, tuple[int, int]] = {}
        else:
            self._spans = scanner.spans
            self._texts = scanner.texts
            self._values = scanner.values

    def spelled(self, text: str) -> str:
        """``text``, an edit's, with every line ending the one this document ends its lines with.
        The engine wrote line feeds over a closed file's text, and a value copied from a buffer
        holds that buffer's endings, so each of the three is rewritten: one rewritten only where
        it was a line feed made ``\\r\\r\\n`` of ``\\r\\n``. Nothing else in a json text is a line
        ending - a string spells a line feed ``\\n`` - so nothing else is changed."""
        return _LINE_ENDING.sub(lambda _: self.newline, text)

    def range_of(self, pointer: str) -> dict[str, Any]:
        """The range to underline for a finding located at ``pointer``."""
        span = self._resolve(pointer)
        if span is None:
            # Nothing resolved, which means the text is not json at all - a file caught mid
            # edit. The finding belongs to the file, so it goes at the top of it.
            return _range(_POSITION_ZERO, _POSITION_ZERO)
        start, end = span
        return _range(self.position(start), self.position(end))

    def pointer_at(self, position: dict[str, int]) -> str:
        """Which value the cursor is in, as the pointer DDD would name it.

        The inverse of :meth:`range_of`, and what turns "go to definition here" into a
        question about the document rather than about a column. The innermost span wins: a
        cursor inside ``"axis": "EngSpdAxis"`` is on the axis reference, not on the
        declaration that contains it.
        """
        offset = self._offset(position)
        containing = [
            (end - start, pointer)
            for pointer, (start, end) in self._spans.items()
            if start <= offset < end
        ]
        return min(containing)[1] if containing else ""

    def value_at(self, pointer: str) -> Any:
        """What is written at that pointer, already parsed, or ``None`` if nothing is.

        Indexing works the same way into an object and into an array, so one loop covers
        both. The guard is for pointers that were *built* rather than scanned - asking a
        declaration for its ``definition.name`` when the file is halfway through being
        written, and there is no definition yet.
        """
        value = self.data
        try:
            for segment in segments(pointer):
                value = value[segment]
        except (KeyError, IndexError, TypeError):
            return None
        return value

    def _offset(self, position: dict[str, int]) -> int:
        """Where a protocol position lands in the text, counting as the protocol counts."""
        line = min(position["line"], len(self._line_starts) - 1)
        offset = self._line_starts[line]
        remaining = position["character"]
        while remaining > 0 and offset < len(self.text) and self.text[offset] != "\n":
            remaining -= 1 if ord(self.text[offset]) < 0x10000 else 2
            offset += 1
        return offset

    def text_range_of(self, pointer: str) -> dict[str, Any] | None:
        """The range of a string's *contents*, inside the quotes, or nothing if it is not one.

        What an edit replaces. :meth:`range_of` covers the key as well, which is right for
        underlining a finding and wrong for rewriting a name: it would quote the quotes.
        """
        span = self._texts.get(pointer)
        if span is None:
            return None
        return _range(self.position(span[0]), self.position(span[1]))

    def text_span_of(self, pointer: str) -> tuple[int, int] | None:
        """Where a string's *contents* sit in the text, inside the quotes, as offsets into it, or
        nothing if it is not one: :meth:`text_range_of` in the offsets a scan of those characters
        reads them at."""
        return self._texts.get(pointer)

    def raw_at(self, pointer: str) -> str | None:
        """The source text of a value, exactly as the author wrote it.

        Copied rather than re-serialised when a value is propagated to another declaration:
        ``{ "kind": "linear", "factor": 0.5 }`` arrives in the other file looking the way its
        author typed it, where ``json.dumps`` would arrive as a different four lines.
        """
        span = self._values.get(pointer)
        return None if span is None else self.text[span[0] : span[1]]

    def value_range_of(self, pointer: str) -> dict[str, Any] | None:
        """The range of a value alone, without the key in front of it."""
        span = self._values.get(pointer)
        if span is None:
            return None
        return _range(self.position(span[0]), self.position(span[1]))

    def value_span_of(self, pointer: str) -> tuple[int, int] | None:
        """Where a value's characters sit in the text, as offsets into it.

        :meth:`value_range_of` answers the same question in the line and character terms the
        protocol counts in, which is what an editor wants. A command rewriting the file wants
        the offsets it slices with, and converting one back into the other would recompute
        what the scan already recorded.
        """
        return self._values.get(pointer)

    def span_of(self, pointer: str) -> tuple[int, int] | None:
        """Where an entry sits in the text, as offsets: a member's key and value together, or an
        element's value.

        What an edit that removes or moves an entry cuts along. :meth:`value_span_of` leaves a
        member's key out, which is right for replacing its value and wrong for taking the member
        away.
        """
        return self._spans.get(pointer)

    def _resolve(self, pointer: str) -> tuple[int, int] | None:
        """The span of the pointer, of its nearest documented ancestor, or nothing."""
        current = pointer
        while True:
            found = self._spans.get(current)
            if found is not None:
                return found
            if not current:
                return None
            current = parent_pointer(current)

    def position(self, offset: int) -> dict[str, int]:
        """Where an offset into the text is, as the protocol counts: a line, and a character
        counted in utf-16 code units.

        Public for the quick fixes, which compute their edits as offsets through
        :mod:`ddd.editing` and send them as ranges.
        """
        line = bisect.bisect_right(self._line_starts, offset) - 1
        # Characters are counted in utf-16 code units, which is what the protocol means by
        # "character" unless a client negotiates otherwise. A degree sign in a unit costs one
        # and an emoji in a description costs two, and getting it wrong shifts every
        # underline on the line.
        prefix = self.text[self._line_starts[line] : offset]
        return {"line": line, "character": len(prefix.encode("utf-16-le")) // 2}


_POSITION_ZERO: Final = {"line": 0, "character": 0}


def _range(start: dict[str, int], end: dict[str, int]) -> dict[str, Any]:
    return {"start": start, "end": end}


def _line_starts(text: str) -> list[int]:
    """Where each line of ``text`` starts: at the text's start, and just past each line feed."""
    return [0, *(feed.end() for feed in _LINE_FEED.finditer(text))]


def read(path: Path, cache: dict[Path, Document]) -> Document:
    """The text of a file, read once however many times it is pointed into.

    A file that cannot be read is not an error here: it still has findings against it - "does
    not exist" is one of them - and an empty document answers every question with nothing.

    ``utf-8-sig`` for the reason the loader reads with it: several Windows editors and
    PowerShell redirection put a byte order mark in front of a file, ``ddd check`` accepts one,
    and the editor has to agree with the command line about a file both are looking at. Read as
    plain utf-8 the mark stops the document parsing at all, and an unparsed document has no
    spans - so every finding collapses onto the first character and hover, go to definition,
    rename and the code actions all answer nothing, silently.
    """
    found = cache.get(path)
    if found is None:
        try:
            raw = path.read_bytes().decode("utf-8-sig")
        except (OSError, UnicodeDecodeError):
            raw = ""
        found = document_of(raw)
        cache[path] = found
    return found


def document_of(text: str) -> Document:
    """The document of a file whose decoded text is ``text``, built as :func:`read` builds one:
    what a caller that has read the file already puts in the cache it gives :func:`read`, so
    that the file is read once - as ``ddd gui`` reads a component's file once for its verdict and
    its rows.

    Through universal newlines, as ``read_text`` reads: a client counts a line at each of the
    three endings, so positions are of the text with each one a line feed. The file's own
    spelling, the first it uses, goes with the document for the edits made in it, set once the
    document is built from its text alone (``Document.__init__``).
    """
    found = Document(_LINE_ENDING.sub("\n", text))
    ending = _LINE_ENDING.search(text)
    if ending is not None:
        found.newline = ending.group()
    return found


def _parsed(text: str) -> str | None:
    """What a json text says, as one canonical string, or nothing when it does not parse.

    Dumped again rather than compared as loaded: python's ``True == 1`` and ``1 == 1.0``
    would call a document that swapped them unchanged, and a dumped object keeps its members'
    order, which is the order an index reads them in.
    """
    try:
        return json.dumps(json.loads(text))
    except (ValueError, RecursionError):
        return None


def differs_from_disk(path: Path, text: str) -> bool:
    """Whether a buffer holds what the file it is open on does not.

    The file is read from the disk apart from any buffer cache, and the two are compared by
    what they parse to, never as text: a file with CRLF line ends reads back through universal
    newlines as LF, and an editor that sent the buffer as the file holds it would differ from
    its own file at every line. A buffer that does not parse differs, and so does a file that
    is not there or cannot be read: what the buffer holds is then on no disk.
    """
    typed = _parsed(text)
    if typed is None:
        return True
    try:
        saved = _parsed(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError):
        return True
    return typed != saved


def lines_differ(path: Path, text: str) -> bool:
    """Whether a buffer open on ``path`` holds other lines than the file on disk, each line ending
    read as a line feed, as a client counts lines: where it does, a finding drawn over its key in
    the buffer may sit at another line, or column, than the key has in the file.

    Compared as text, where :func:`differs_from_disk` compares what the two parse to: blank lines
    typed above a key parse to the document the file holds, and move the key down all the same.
    A file that cannot be read holds no lines, so any buffer differs from it but an empty one.
    """
    return _LINE_ENDING.sub("\n", text) != read(path, {}).text


def _decoded(key: str) -> str:
    """A member's key as json means it, from the source text that spells it.

    ``"na\\u006de"`` is ``name``, and every pointer this module is asked about was built from
    the parsed document, where it already is. Taken as written, the key named nothing: a
    finding about it fell back to the enclosing object's range, and ``ddd id --assign``
    skipped such a declaration in silence, having computed an insertion for a pointer the
    document has not got.

    The parse is skipped where there is no escape to decode, which is every key of every
    description anybody writes: json's own parser has already accepted this text, so what
    comes back here is the same string it put in the document.
    """
    return str(json.loads(f'"{key}"')) if "\\" in key else key


class _Scanner:
    """A recursive descent walk over known-good json, recording where each value sits.

    Each step matches one of the regular expressions above at the walk's position, consuming in
    one call what the walk once consumed in one python step per character. The plans and edits of
    ``ddd gui`` change a file through ``ddd.editing.edit_text``, which reads it once and then
    again after each operation it makes - or, for a batch of sets none of which can depend on
    another, once after all of them.

    A level of nesting costs the stack what it cost the character walk: a frame for ``value`` and
    one for ``_object`` or ``_array``, each making, one frame further down, calls the walk made in
    the same place - ``_skip_whitespace`` first in a container, ``_string`` or ``_literal`` for a
    value, ``_decoded`` for a key. The stack runs deepest where it ran deepest for the walk, and a
    document too deep for the scan is one that was too deep for the walk (``tests/test_lsp.py``
    compares the two).
    """

    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0
        self.spans: dict[str, tuple[int, int]] = {}
        self.texts: dict[str, tuple[int, int]] = {}
        """Where the characters of a string value sit, without the quotes around them."""
        self.values: dict[str, tuple[int, int]] = {}
        """Where a value sits, of whatever shape, without the key in front of it."""
        self._skip_whitespace()

    def value(self, pointer: str, start: int | None = None) -> None:
        begin = self.pos
        character = self.text[self.pos]
        if character == "{":
            self._object(pointer)
        elif character == "[":
            self._array(pointer)
        elif character == '"':
            self._string()
            # Between the quotes: begin is the opening one, pos is just past the closing one.
            self.texts[pointer] = (begin + 1, self.pos - 1)
        else:
            self._literal()
        self.spans[pointer] = (begin if start is None else start, self.pos)
        self.values[pointer] = (begin, self.pos)

    def _object(self, pointer: str) -> None:
        self.pos += 1
        self._skip_whitespace()
        text = self.text
        if text[self.pos] == "}":
            self.pos += 1
            return
        prefix = f"{pointer}." if pointer else ""
        member = _KEY(text, self.pos)
        while True:
            # The key is part of the span, from its opening quote, so that the underline says
            # which key is meant. Taken as written and decoded here, which builds a pointer out
            # of it rather than a span.
            key = _decoded(member.group(2))
            self.pos = member.end()
            self.value(prefix + key, member.start(1))
            member = _AFTER_MEMBER(text, self.pos)
            if member.lastindex is None:  # the '}'
                self.pos = member.end()
                return

    def _array(self, pointer: str) -> None:
        self.pos += 1
        self._skip_whitespace()
        text = self.text
        if text[self.pos] == "]":
            self.pos += 1
            return
        index = 0
        while True:
            self.value(f"{pointer}[{index}]")
            index += 1
            after = _AFTER_ELEMENT(text, self.pos)
            self.pos = after.end()
            if after.lastindex is None:  # the ']'
                return

    def _string(self) -> None:
        """A string, from its opening quote to just past its closing one."""
        self.pos = _STRING(self.text, self.pos + 1).end() + 1

    def _literal(self) -> None:
        """A number, ``true``, ``false`` or ``null``: everything up to what can follow one.

        The end of the text ends it too. Inside an object or an array a literal is always
        followed by a comma or a bracket, but a document that *is* a literal - ``7`` is legal
        json, if not a legal description - has nothing after it, and walking off the end took
        the whole server down with it.
        """
        self.pos = _LITERAL(self.text, self.pos).end()

    def _skip_whitespace(self) -> None:
        self.pos = _WHITESPACE(self.text, self.pos).end()


WORD: Final = re.compile(r"[\w$\u0300-\u036f\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]+")
"""One word of a condition: a run of the characters an identifier holds there, as long as it goes -
a letter or a digit of any script, the underscore, the dollar sign gcc and clang take in an
identifier, and the combining marks C11's Annex D allows in one after its first character, from
U+0300 to U+036F, U+1DC0 to U+1DFF, U+20D0 to U+20FF and U+FE20 to U+FE2F. ``CELLS`` is a word of
``CELLS > 2`` and of ``defined(CELLS)``, and no word of ``MAX_CELLS``, ``CELLS2``, ``CELLS$1`` or
``CELLS`` and a combining accent, each of which is a longer identifier holding it."""

_JSON_CHARACTER: Final = re.compile(
    r"\\u[dD][89abAB][0-9a-fA-F]{2}\\u[dD][c-fC-F][0-9a-fA-F]{2}|\\u[0-9a-fA-F]{4}|\\.|[^\\]"
)
"""One character of a json string as it is written between the quotes: an escape - the two of a
surrogate pair, which json writes for a character beyond the basic plane, four hex digits, or the
one character after the backslash - or the character itself. The pair is tried first: read half
by half, a letter beyond the basic plane was two characters no identifier holds, and ``CELLS``
after one read as a word."""


def word_spans(document: Document, pointer: str, word: str) -> list[tuple[int, int]]:
    """Where the string at ``pointer`` spells ``word`` as a word (:data:`WORD`), as offsets into
    the document's text: each time it does, in order, and none where no string is written there.

    Found in the string as json reads it and placed in the text as it is written. An escape is one
    character of the string and several of the text, so ``CELLS`` after a ``\\t`` or a ``\\"`` sits
    further along in the file than in the condition, and ``C\\u0045LLS`` is the word too, its span
    taking the escape with it.
    """
    span = document.text_span_of(pointer)
    if span is None:
        return []
    written = list(_JSON_CHARACTER.finditer(document.text, *span))
    read_as = "".join(_character(found.group()) for found in written)
    return [
        (written[found.start()].start(), written[found.end() - 1].end())
        for found in WORD.finditer(read_as)
        if found.group() == word
    ]


def _character(written: str) -> str:
    """The character one :data:`_JSON_CHARACTER` reads as: the escape decoded, as json reads it,
    or the character itself."""
    if written.startswith("\\"):
        decoded: str = json.loads(f'"{written}"')
        return decoded
    return written
