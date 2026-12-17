"""A reader of the a2l, for the tests: what stands in a file, and what is wrong with it.

:func:`faults` knows as much of ASAP2 1.6.1 as the writer's template spells, and answers these
faults:

* **Balance.** Each ``/end`` names the block it closes, and closes one: before the project or
  after it there is none. No block is left open, and the file ends with its project.
* **Names.** Two records that share a space have two names. Measurements, characteristics and axes
  share one space; conversions, conversion tables, record layouts and groups have one each.
* **References.** What a record names is there, as a record of the right kind: a conversion, a
  record layout, the measurement an axis is indexed by, the axis under a curve or a map, the table
  behind a conversion. A group lists measurements under ``REF_MEASUREMENT``, and parameters, axes
  among them, under ``REF_CHARACTERISTIC``.
* **Counts.** ``MATRIX_DIM`` has three numbers at least. ASAP2 1.6.1 has room for three, and an
  object of more dimensions has every one of them written, which a 1.7 reader reads and which
  the run warns of as ``a2l-unrepresentable`` (``docs/a2l.rst``).

A string is read with its escapes and a comment is passed over, so a keyword in either is text.
What an ``IF_DATA`` holds is its vendor's: its blocks have to balance, and nothing more of it is
read.

A project's module fragment (``--a2l-module-fragment``) stands at the head of the module, before
the ``MOD_COMMON`` that ddd writes, and is the project's to answer for: its blocks have to balance,
and what its records refer to is not read. But what it defines is part of the module like any
record of ddd's: a reference of ddd's may find its record there, and a name that both give in one
space is given twice.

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

_BY_KEYWORD: Final = {
    ("AXIS_DESCR", "AXIS_PTS_REF"): _Role("its axis", ("AXIS_PTS",)),
    ("COMPU_METHOD", "COMPU_TAB_REF"): _Role("its table", ("COMPU_VTAB",)),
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
    ("COMPU_VTAB",),
    ("RECORD_LAYOUT",),
    ("GROUP",),
)
"""The kinds of record that share a space of names."""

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
    for module in modules:
        found += [*_given_twice(module), *_not_there(module), *_miscounted(module)]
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
    :func:`read_a2l`."""
    return [read_a2l(path) for path in sorted(directory.rglob("*.a2l"))]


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
    """The file as a block that holds the others, and what is wrong with their balance."""
    file = Block("the file", 1)
    unclosed = [file]
    found: list[str] = []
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
            keyword = next(words, word).text
            if block is file:
                # Before the project or after it, no block is open for it to close.
                found.append(f"line {word.line}: /end {keyword} closes no block")
                continue
            if keyword != block.keyword:
                found.append(
                    f"line {word.line}: /end {keyword} closes the {block.keyword} opened at line "
                    f"{block.line}"
                )
            unclosed.pop()
        else:
            block.items.append(word)
    found += [f"line {block.line}: {block.keyword} is never closed" for block in unclosed[1:]]
    return file, found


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


def _of_ddd(module: Block) -> list[Block]:
    """The blocks of ``module`` that ddd writes: a fragment's stand before its ``MOD_COMMON``."""
    written: list[Block] = []
    for block in module.blocks:
        if block.keyword == "MOD_COMMON":
            written.clear()
        written.append(block)
    return written


def _not_there(module: Block) -> Iterator[str]:
    defined = {(block.keyword, block.name) for block in module.blocks}
    for record in _of_ddd(module):
        for role, word in _referred(record):
            if word.text != role.none and defined.isdisjoint((k, word.text) for k in role.kinds):
                yield (
                    f"line {word.line}: {record.keyword} {record.name} names {word.text!r} as "
                    f"{role.said}, and no {' or '.join(role.kinds)} has that name"
                )


def _referred(block: Block) -> Iterator[tuple[_Role, Word]]:
    """The names that ``block`` and the blocks inside it refer to, an ``IF_DATA`` left unread."""
    words = block.words
    for place, role in _BY_PLACE.get(block.keyword, {}).items():
        # A record cut short has an empty name there, which nothing defines.
        yield role, words[place] if place < len(words) else Word("", block.line)
    for word, name in pairwise(words):
        if (block.keyword, word.text) in _BY_KEYWORD:
            yield _BY_KEYWORD[block.keyword, word.text], name
    if block.keyword in _LISTED:
        for word in words:
            yield _LISTED[block.keyword], word
    for inner in block.blocks:
        if inner.keyword != "IF_DATA":
            yield from _referred(inner)


def _miscounted(module: Block) -> Iterator[str]:
    for record in _of_ddd(module):
        words = record.words[1:]
        for place, word in enumerate(words):
            if word.text == "MATRIX_DIM":
                numbers = list(takewhile(str.isdigit, (after.text for after in words[place + 1 :])))
                if len(numbers) < _DIMENSIONS:
                    counted = f"{len(numbers)} number{'' if len(numbers) == 1 else 's'}"
                    yield (
                        f"line {word.line}: the MATRIX_DIM of {record.keyword} {record.name} has "
                        f"{counted}, fewer than {_DIMENSIONS}"
                    )
