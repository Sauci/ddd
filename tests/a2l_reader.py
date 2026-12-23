"""A reader of the a2l, for the tests: what stands in a file, and what is wrong with it.

:func:`faults` knows as much of ASAP2 1.6.1 as the writer's template spells, and answers these
faults:

* **Balance.** Each ``/end`` names the block it closes, and closes one: before the project or
  after it there is none. No block is left open, and the file ends with its project. Only the
  first fault of balance is answered, since the rest follow from it; and with one, none of the
  faults below is, since which record stands in which block is not known.
* **Words outside every block.** A ``PROJECT`` opens with two words, its name and the text that
  says what it is, and then holds only blocks; so does a ``MODULE``. A word at the level of either
  past the words that open it, two at most, and in a module from its ``MOD_COMMON`` on, slipped
  past the ``/end`` it belongs before; a record opened ``/BEGIN`` reads as such words too. A run of
  such words with no block between them is answered once, by its first word.
* **Names.** Two records that share a space have two names. Measurements, characteristics and axes
  share one space; the tables a conversion may lead to, ``COMPU_VTAB``, ``COMPU_VTAB_RANGE`` and
  ``COMPU_TAB``, share another; conversions, record layouts and groups have one each.
* **References.** What a record names is there, as a record of the right kind: a conversion, a
  record layout, the measurement an axis is indexed by, the axis under a curve or a map, the table
  behind a conversion, of any of its three kinds. A keyword that ends its block names nothing,
  which no record defines. A group lists measurements under ``REF_MEASUREMENT``, and parameters,
  axes among them, under ``REF_CHARACTERISTIC``.
* **Counts.** ``MATRIX_DIM`` has three numbers at least, each in decimal or in hexadecimal. ASAP2
  1.6.1 has room for three, and an object of more dimensions has every one of them written, which
  a 1.7 reader reads and which the run warns of as ``a2l-unrepresentable`` (``docs/a2l.rst``).

A string is read with its escapes and a comment is passed over, so a keyword in either is text.
What an ``IF_DATA`` holds is its vendor's, wherever it stands, in a record or among the records:
its blocks have to balance, and nothing more of it is read.

A project's module fragment (``--a2l-module-fragment``) stands at the head of the module, before
the ``MOD_COMMON`` that ddd writes, and is the project's to answer for: its blocks have to balance,
and what its records refer to, and what stands between them, is not read. But what it defines is
part of the module like any record of ddd's: a reference of ddd's may find its record there, and a
name that both give in one space is given twice.

An a2l made in the process of the tests is read as it is made (``tests/conftest.py``). One that
another process writes is read with :func:`read_a2l`: where a test opens it; each that a build
or a ``ddd generate all`` of ``tests/test_cmake.py`` leaves in the directory it writes into, once
it succeeds (:func:`read_every_a2l`); and each that a page's runs leave
(``tests/test_transcripts.py``).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import pairwise, takewhile
from pathlib import Path
from typing import Final, NamedTuple

_PIECE: Final = re.compile(
    r"""
      \s+ | /\*.*?\*/ | //[^\n]*            # what stands between two words, comments included
    | (?P<word> "(?:[^"\\]|\\.)*"           # a string, with its quotes
              | (?:[^\s"/]+ | /(?![*/]))+   # a word, /begin and /end among them
              | /\* | " )                   # what opens a comment or a string that nothing closes
    """,
    re.DOTALL | re.VERBOSE,
)

_LEFT_OPEN: Final = {"/*": "a comment", '"': "a string"}


class Word(NamedTuple):
    """One word of the file as it is written there, a string with its quotes."""

    text: str
    line: int


@dataclass(slots=True)
class Block:
    """What stands between a ``/begin`` and its ``/end``."""

    keyword: str
    line: int
    items: list[Word | Block] = field(default_factory=list)

    @property
    def words(self) -> list[Word]:
        """The words of the block itself, without those of the blocks inside it."""
        return [item for item in self.items if isinstance(item, Word)]

    @property
    def blocks(self) -> list[Block]:
        """The blocks directly inside this one."""
        return [item for item in self.items if isinstance(item, Block)]

    @property
    def strings(self) -> list[str]:
        """The strings among :attr:`words`, as they were before they were quoted and escaped."""
        return [
            re.sub(r"\\(.)", r"\1", word.text[1:-1], flags=re.DOTALL)
            for word in self.words
            if word.text.startswith('"')
        ]

    @property
    def name(self) -> str:
        """The first word of the block, which is the name of one that is a record."""
        return self.words[0].text if self.words else ""


class _Role(NamedTuple):
    """What a record takes a name for, and the kinds of record that may define it."""

    said: str
    kinds: tuple[str, ...]
    none: str | None = None
    """The word that stands where a record has no such name."""


_CONVERSION: Final = _Role("its conversion", ("COMPU_METHOD",), "NO_COMPU_METHOD")
_LAYOUT: Final = _Role("its record layout", ("RECORD_LAYOUT",))
_INPUT: Final = _Role("its input", ("MEASUREMENT",), "NO_INPUT_QUANTITY")

_BY_PLACE: Final[dict[str, dict[int, _Role]]] = {
    "MEASUREMENT": {3: _CONVERSION},
    "AXIS_PTS": {3: _INPUT, 4: _LAYOUT, 6: _CONVERSION},
    "CHARACTERISTIC": {4: _LAYOUT, 6: _CONVERSION},
    "AXIS_DESCR": {1: _INPUT, 2: _CONVERSION},
}
"""The names a block states without a keyword, by their place among its words counted from 0."""

_TABLES: Final = ("COMPU_VTAB", "COMPU_VTAB_RANGE", "COMPU_TAB")
"""The kinds of table a ``COMPU_TAB_REF`` may lead to, whose names share one space."""

_BY_KEYWORD: Final = {
    ("AXIS_DESCR", "AXIS_PTS_REF"): _Role("its axis", ("AXIS_PTS",)),
    ("COMPU_METHOD", "COMPU_TAB_REF"): _Role("its table", _TABLES),
}
"""The names a block states after a keyword."""

_LISTED: Final = {
    "REF_MEASUREMENT": _Role("one of its measurements", ("MEASUREMENT",)),
    "REF_CHARACTERISTIC": _Role("one of its parameters", ("CHARACTERISTIC", "AXIS_PTS")),
}
"""The blocks that are a list of names."""

_SPACES: Final = (
    ("MEASUREMENT", "CHARACTERISTIC", "AXIS_PTS"),
    ("COMPU_METHOD",),
    _TABLES,
    ("RECORD_LAYOUT",),
    ("GROUP",),
)
"""The kinds of record that share a space of names."""

_NUMBER: Final = re.compile(r"[0-9]+|0[xX][0-9a-fA-F]+")
"""A number as the format writes one, in decimal or in hexadecimal."""

_DIMENSIONS: Final = 3
"""The fewest numbers a ``MATRIX_DIM`` has: the three of ASAP2 1.6.1, where a dimension that an
object has not is a 1. An object of more dimensions has every one of them written, for a 1.7
reader, and the run warns ``a2l-unrepresentable`` of it (``docs/a2l.rst``): more numbers than
three are no fault."""


def faults(text: str) -> list[str]:
    """What is wrong with the a2l ``text``, a sentence for each fault with its block and line."""
    file, found = _nested(text)
    if found:
        # Which record stands in which block is not known, so the rest cannot be weighed.
        return found
    projects = [block for block in file.blocks if block.keyword == "PROJECT"]
    modules = [inner for block in projects for inner in block.blocks if inner.keyword == "MODULE"]
    if not modules:
        return ["line 1: the file holds no PROJECT with a MODULE in it"]
    for project in projects:
        found += _outside(project, _past_its_name_and_text(project))
    for module in modules:
        found += [*_outside(module, _of_ddd(module)), *_given_twice(module)]
        found += [*_not_there(module), *_miscounted(module)]
    for item in file.items[file.items.index(projects[0]) + 1 :][:1]:
        found.append(f"line {item.line}: the file goes on after the end of PROJECT")
    return found


def read_a2l(path: Path) -> str:
    """The text of the a2l at ``path``, which another process wrote, with no fault in it."""
    text = path.read_text(encoding="utf-8")
    found = faults(text)
    assert not found, "\n".join([f"{path.name}:", *found])
    return text


def read_every_a2l(directory: Path) -> list[str]:
    """The text of each a2l under ``directory``, in the order of their paths, each read with
    :func:`read_a2l`. Every ``*.a2l`` there is taken for a whole file: a test that puts a module
    fragment there names it otherwise."""
    return [read_a2l(path) for path in sorted(directory.rglob("*.a2l"))]


def line_of(text: str, fault: str) -> str:
    """The words of the line of the a2l ``text`` that ``fault``, a sentence of :func:`faults`,
    names, as they stand there."""
    number = int(fault.removeprefix("line ").split(":", 1)[0])
    return text.removeprefix("\N{BYTE ORDER MARK}").split("\n")[number - 1].strip()


def a2l_blocks(text: str, keyword: str) -> list[Block]:
    """Each block of the a2l ``text`` that ``keyword`` opens, at any depth, in the file's order."""

    def inside(block: Block) -> Iterator[Block]:
        for inner in block.blocks:
            if inner.keyword == keyword:
                yield inner
            yield from inside(inner)

    return list(inside(_nested(text)[0]))


def a2l_lines(text: str) -> list[str]:
    """The lines of the a2l ``text``, or of a piece of one, without their indentation: a line looked
    for among them is compared to its end, where a piece of text is found in a longer line too."""
    return [line.strip() for line in text.splitlines()]


def _words(text: str) -> Iterator[Word]:
    line = 1
    for piece in _PIECE.finditer(text.removeprefix("\N{BYTE ORDER MARK}")):
        if piece["word"] is not None:
            yield Word(piece["word"], line)
        line += piece[0].count("\n")


def _nested(text: str) -> tuple[Block, list[str]]:
    """The file as a block that holds the others, and the first fault of their balance: one
    ``/end`` missing or misnamed puts every later one out of step, so the rest follow from it."""
    file = Block("the file", 1)
    unclosed = [file]
    words = _words(text)
    for word in words:
        block = unclosed[-1]
        if word.text in _LEFT_OPEN:
            opened = _LEFT_OPEN[word.text]
            return file, [f"line {word.line}: {opened} opened in {block.keyword} is never closed"]
        if word.text == "/begin":
            inner = Block(next(words, word).text, word.line)
            block.items.append(inner)
            unclosed.append(inner)
        elif word.text == "/end":
            named = next(words, None)
            if named is None:
                return file, [f"line {word.line}: /end names no block"]
            if block is file:
                # Before the project or after it, no block is open for it to close.
                return file, [f"line {word.line}: /end {named.text} closes no block"]
            if named.text != block.keyword:
                return file, [
                    f"line {word.line}: /end {named.text} closes the {block.keyword} opened at "
                    f"line {block.line}"
                ]
            unclosed.pop()
        else:
            block.items.append(word)
    # Blocks close from the innermost out, so the first /end missing is the innermost block's.
    innermost = unclosed[-1]
    if innermost is file:
        return file, []
    return file, [f"line {innermost.line}: {innermost.keyword} is never closed"]


def _given_twice(module: Block) -> Iterator[str]:
    for space in _SPACES:
        given: dict[str, Block] = {}
        for record in module.blocks:
            if record.keyword in space:
                first = given.setdefault(record.name, record)
                if first is not record:
                    yield (
                        f"line {record.line}: {record.keyword} {record.name} has the name of the "
                        f"{first.keyword} at line {first.line}"
                    )


def _past_its_name_and_text(block: Block) -> list[Word | Block]:
    """What ``block`` holds past the words that lead it, two at most: its name and the text that
    says what it is, which the format puts before any block."""
    leading = takewhile(lambda item: isinstance(item, Word), block.items[:2])
    return block.items[len(list(leading)) :]


def _of_ddd(module: Block) -> list[Word | Block]:
    """What ``module`` holds that ddd writes, from its last ``MOD_COMMON`` on, ddd's own: a
    project's fragment stands before it, with any ``MOD_COMMON`` the fragment holds. A module with
    no ``MOD_COMMON`` is ddd's past its name and its text."""
    common = [
        place
        for place, item in enumerate(module.items)
        if isinstance(item, Block) and item.keyword == "MOD_COMMON"
    ]
    return module.items[common[-1] :] if common else _past_its_name_and_text(module)


def _records(module: Block) -> list[Block]:
    """The blocks of ``module`` that ddd writes and the reader reads: an ``IF_DATA`` is its
    vendor's."""
    return [
        item for item in _of_ddd(module) if isinstance(item, Block) and item.keyword != "IF_DATA"
    ]


def _outside(block: Block, held: list[Word | Block]) -> Iterator[str]:
    """Each run of words that ``block`` holds among ``held``, by its first word."""
    for before, item in pairwise([None, *held]):
        if isinstance(item, Word) and not isinstance(before, Word):
            yield (
                f"line {item.line}: {block.keyword} {block.name} holds {item.text!r} outside "
                "every block"
            )


def _not_there(module: Block) -> Iterator[str]:
    defined = {(block.keyword, block.name) for block in module.blocks}
    for record in _records(module):
        for role, word in _referred(record):
            if word.text != role.none and defined.isdisjoint((k, word.text) for k in role.kinds):
                *others, last = role.kinds
                kinds = f"{', '.join(others)} or {last}" if others else last
                yield (
                    f"line {word.line}: {record.keyword} {record.name} names {word.text!r} as "
                    f"{role.said}, and no {kinds} has that name"
                )


def _referred(block: Block) -> Iterator[tuple[_Role, Word]]:
    """The names that ``block`` and the blocks inside it refer to, an ``IF_DATA`` left unread."""
    words = block.words
    for place, role in _BY_PLACE.get(block.keyword, {}).items():
        # A record cut short has an empty name there, which nothing defines.
        yield role, words[place] if place < len(words) else Word("", block.line)
    for place, word in enumerate(words):
        if (block.keyword, word.text) in _BY_KEYWORD:
            # A keyword that ends its block is followed by no name, an empty one.
            name = words[place + 1] if place + 1 < len(words) else Word("", word.line)
            yield _BY_KEYWORD[block.keyword, word.text], name
    if block.keyword in _LISTED:
        for word in words:
            yield _LISTED[block.keyword], word
    for inner in block.blocks:
        if inner.keyword != "IF_DATA":
            yield from _referred(inner)


def _miscounted(module: Block) -> Iterator[str]:
    for record in _records(module):
        words = record.words[1:]
        for place, word in enumerate(words):
            if word.text == "MATRIX_DIM":
                after = (later.text for later in words[place + 1 :])
                numbers = list(takewhile(_NUMBER.fullmatch, after))
                if len(numbers) < _DIMENSIONS:
                    counted = f"{len(numbers)} number{'' if len(numbers) == 1 else 's'}"
                    yield (
                        f"line {word.line}: the MATRIX_DIM of {record.keyword} {record.name} has "
                        f"{counted}, fewer than {_DIMENSIONS}"
                    )
