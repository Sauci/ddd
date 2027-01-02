"""Contract for the software component description file."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterator, Mapping, Sequence
from enum import StrEnum
from functools import lru_cache
from itertools import pairwise
from typing import Annotated, Final, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ddd.models.common import FileRoot, Identifier, RasterName
from ddd.models.constants import ConstantDeclaration
from ddd.models.objects import AnyDataObject, PointCounts
from ddd.models.refusals import printable
from ddd.models.types import AnyType, check_distinct_type_names


class Scope(StrEnum):
    """Direction of a variable with respect to the declaring component."""

    INPUT = "input"
    """The component reads the variable; another component has to produce it."""

    OUTPUT = "output"
    """The component owns the variable, and for a measurement writes it; exactly one may own it."""

    LOCAL = "local"
    """The component owns the variable exclusively; no other component may use it."""

    @property
    def is_producer(self) -> bool:
        return self is Scope.OUTPUT or self is Scope.LOCAL


_TRIGRAPHS: Final = {
    "=": "#",
    "(": "[",
    "/": "\\",
    ")": "]",
    "'": "^",
    "<": "{",
    "!": "|",
    ">": "}",
    "-": "~",
}
"""C11's nine trigraphs: what a compiler reading them puts for ``??`` and each of these, before it
joins any lines."""

_TRIGRAPH: Final = re.compile(r"\?\?([=(/)'<!>-])")

_UNIVERSAL_CHARACTER_NAME: Final = re.compile(
    r"\\(?:u|U0000)(?:00(?:24|40|60)|(?!00[0-9]|[Dd][89A-Fa-f])[0-9A-Fa-f]{4})"
    r"|\\U(?:000[1-9A-Fa-f]|0010)[0-9A-Fa-f]{4}"
)
"""A character written by its number, ``\\u`` and four digits or ``\\U`` and eight: ``\\u00e9`` is
``é``. C11 has none for a character below U+00A0, but for ``$``, ``@`` and the backquote, nor for
half a surrogate pair."""

_PAST_ASCII: Final = (
    "00A8 00AA 00AD 00AF 00B2-00B5 00B7-00BA 00BC-00BE 00C0-00D6 00D8-00F6 00F8-00FF "
    "0100-167F 1681-180D 180F-1FFF "
    "200B-200D 202A-202E 203F-2040 2054 2060-206F "
    "2070-218F 2460-24FF 2776-2793 2C00-2DFF 2E80-2FFF "
    "3004-3007 3021-302F 3031-303F 3040-D7FF "
    "F900-FD3D FD40-FDCF FDF0-FE44 FE47-FFFD "
    "10000-1FFFD 20000-2FFFD 30000-3FFFD 40000-4FFFD 50000-5FFFD 60000-6FFFD 70000-7FFFD "
    "80000-8FFFD 90000-9FFFD A0000-AFFFD B0000-BFFFD C0000-CFFFD D0000-DFFFD E0000-EFFFD"
)
"""The characters past ASCII C11 has in an identifier, as its Annex D lists them (D.1). C99's list
and C23's are parts of this one."""

_PAST_ASCII_NOT_FIRST: Final = "0300-036F 1DC0-1DFF 20D0-20FF FE20-FE2F"
"""Those of :data:`_PAST_ASCII` no identifier starts with (D.2): marks that combine with the
character before them."""


def _characters(listed: str) -> str:
    """The characters of ``listed``, :data:`_PAST_ASCII` or a part of it, as a set of a regular
    expression spells them."""
    spelled = re.sub(r"[0-9A-F]+", lambda number: rf"\U{number[0]:0>8}", listed)
    return spelled.replace(" ", "")


_IDENTIFIER_CHARACTER: Final = rf"[0-9A-Za-z_${_characters(_PAST_ASCII)}]"
"""A character of an identifier: a letter, a digit, an underscore, the dollar sign gcc takes, or a
character past ASCII that C11 has in one."""

_STRAY: Final = re.compile(
    rf"[^\x00-\x7F{_characters(_PAST_ASCII)}]"
    rf"|(?<!{_IDENTIFIER_CHARACTER})[{_characters(_PAST_ASCII_NOT_FIRST)}]"
)
"""A character past ASCII that C11 has in no identifier, or in none where it stands: a mark that
would start one."""

_NUMBERS: Final = {
    True: rf"[0-9](?:'[0-9A-Za-z_]|{_IDENTIFIER_CHARACTER})*",
    False: rf"[0-9](?:{_IDENTIFIER_CHARACTER})*",
}
"""A number, keyed by whether it runs on through C23's digit separators or, as C11 reads one,
ends at a quote, which then opens a character constant."""

_TOKENS: Final = {
    separators: re.compile(
        r"(?P<space>[ \t\v\f]+)"
        rf"|(?P<number>{number})"
        r"|(?P<character>(?:u8|[LuU])?'(?:\\.|[^'\\])*')"
        r'|(?P<string>(?:u8|[LuU])?"(?:\\.|[^"\\])*")'
        rf"|(?P<identifier>(?![{_characters(_PAST_ASCII_NOT_FIRST)}]){_IDENTIFIER_CHARACTER}+)"
        r"|(?P<punctuator>\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||.)",
        re.DOTALL,
    )
    for separators, number in _NUMBERS.items()
}
"""One token of a condition, or the spaces between two, keyed as :data:`_NUMBERS` is. A number
runs through the letters and digits after its first; a quote nothing closes is a punctuator of
its own, as is any other character."""

_HEADER_OPERATORS: Final = frozenset({"__has_include", "__has_include_next", "__has_embed"})
"""The operators whose parenthesis holds a header name, which runs to its ``>`` or its closing
``"`` whatever it holds between."""

_OPERATORS: Final = _HEADER_OPERATORS | {"defined"}
"""The identifiers whose parenthesis opens no macro's arguments, to every build."""

_ISO646: Final = {
    "and": "&&",
    "and_eq": "&=",
    "bitand": "&",
    "bitor": "|",
    "compl": "~",
    "not": "!",
    "not_eq": "!=",
    "or": "||",
    "or_eq": "|=",
    "xor": "^",
    "xor_eq": "^=",
}
"""The operator ``<iso646.h>`` defines each of these words to, which a build including it reads in
its place - the three assignments among them operators no ``#if`` takes."""

_UNARY: Final = frozenset({"+", "-", "~", "!"})
_BINARY: Final = frozenset(
    {"*", "/", "%", "+", "-", "<<", ">>", "<", ">", "<=", ">=", "==", "!=", "&", "^", "|"}
    | {"&&", "||", "?", ":", ","}
)
_OPERANDS: Final = frozenset({"number", "character", "identifier"})
_OPERAND_STARTS: Final = frozenset({"(", "!", "~"})
"""The punctuators that can only start an operand: before one, an operator is missing."""


class _Token(NamedTuple):
    kind: str
    spelling: str


_OPEN: Final = _Token("punctuator", "(")
_CLOSE: Final = _Token("punctuator", ")")


def _named(character: str) -> str:
    """``character``, one past ASCII, as a problem names it: by its number and Unicode's name for
    it, after the character itself where it prints. Nobody sees a no-break space, and a dash looks
    like the minus sign."""
    named = f"U+{ord(character):04X} {unicodedata.name(character, '')}".rstrip()
    return f"'{character}' ({named})" if character.isprintable() else named


def _tokens(
    text: str, *, iso646: bool, separators: bool, copied: bool = False
) -> tuple[list[_Token], str | None]:
    """The tokens of ``text``, up to a quote or a header name nothing closes, which no
    preprocessor reads past, or a character past ASCII that C has in no identifier there: the
    problem then, beside the tokens before it.

    Such a character is a token of its own, which only a macro's arguments hold. ``CFG_A≥3`` stops
    gcc at the sign, and clang, which reads one identifier there, compiles it as the name of a
    macro nobody defines; and a no-break space stops gcc, where clang reads a space, with a
    warning.

    A header name is read where a preprocessor reads one, in the parenthesis of
    ``__has_include`` and its kin, but not in a macro's arguments - any other identifier's
    parenthesis but ``defined``'s - which are read as the rest of the line is. With ``iso646``, a
    word ``<iso646.h>`` defines opens no macro's arguments, a build including the header reading
    an operator there; with ``separators``, a number runs on through C23's digit separators. With
    ``copied``, a space past ASCII between two tokens, but not in a macro's arguments, is the space
    it was in the document the condition was copied from, as clang reads it.
    """
    tokens: list[_Token] = []
    arguments = 0
    position = 0
    while position < len(text):
        if (
            not arguments
            and text[position] in '<"'
            and len(tokens) > 1
            and tokens[-1] == _OPEN
            and tokens[-2].spelling in _HEADER_OPERATORS
        ):
            end = text.find(">" if text[position] == "<" else '"', position + 1)
            if end < 0:
                return tokens, "a header name is never closed"
            tokens.append(_Token("header", text[position : end + 1]))
            position = end + 1
            continue
        match = _TOKENS[separators].match(text, position)
        assert match is not None
        assert match.lastgroup is not None
        token = _Token(match.lastgroup, match.group())
        position = match.end()
        between = copied and not arguments and unicodedata.category(token.spelling[0]) == "Zs"
        if token.kind == "space" or between:
            continue
        if token.kind == "punctuator" and token.spelling in {"'", '"'}:
            literal = "a character constant" if token.spelling == "'" else "a string literal"
            return tokens, f"{literal} is never closed"
        if token.kind == "punctuator" and not arguments and not token.spelling.isascii():
            return tokens, f"{_named(token.spelling)} is not valid in an '#if' expression"
        if token == _OPEN and (
            arguments
            or (
                tokens
                and tokens[-1].kind == "identifier"
                and tokens[-1].spelling not in _OPERATORS
                and not (iso646 and tokens[-1].spelling in _ISO646)
            )
        ):
            arguments += 1
        elif token == _CLOSE and arguments:
            arguments -= 1
        tokens.append(token)
    return tokens, None


def _after_defined(tokens: list[_Token], at: int) -> int | None:
    """Where the operand ``defined`` at ``at`` opens ends: after its identifier, bare or in
    parentheses, or nowhere."""
    after = tokens[at + 1 : at + 4]
    if after[:1] and after[0].kind == "identifier":
        return at + 2
    if len(after) == 3 and after[0] == _OPEN and after[1].kind == "identifier":
        return at + 4 if after[2] == _CLOSE else None
    return None


def _after_call(tokens: list[_Token], at: int) -> int | None:
    """Where the arguments the parenthesis at ``at`` opens end, or nowhere: a macro takes any
    tokens that balance their parentheses."""
    depth = 0
    for index in range(at, len(tokens)):
        if tokens[index] == _OPEN:
            depth += 1
        elif tokens[index] == _CLOSE:
            depth -= 1
            if not depth:
                return index + 1
    return None


def _expression_problem(text: str, *, iso646: bool, separators: bool) -> str | None:
    """What a preprocessor refuses in ``text``, read as written, or ``None``.

    A small reading rather than a grammar: the parentheses balance, an operand stands at either
    end and on either side of every binary operator, ``defined`` takes one identifier, no two
    operands stand side by side, every token outside a macro's arguments is one an ``#if``
    expression holds, and nothing is left open. No macro is expanded - but, with ``iso646``, the
    words of ``<iso646.h>``, each the operator it stands for wherever the walk meets it, which is
    never as the identifier ``defined`` takes - so an identifier is an operand, as it is to a
    preprocessor that defines no macro of its name, and one followed by ``(`` is a
    function-like macro's call.
    What it does not weigh - an unmatched ``?`` or ``:``, a number no integer constant spells,
    as ``1e5`` or ``08``, an empty character constant, the call of a name no build defines - a
    compiler still stops on.
    """
    tokens, problem = _tokens(text, iso646=iso646, separators=separators)
    if problem is not None:
        return problem
    opened = 0
    awaited = True
    previous: str | None = None
    index = 0
    while index < len(tokens):
        token = tokens[index]
        # A problem names a word of <iso646.h> as it is written, and not the operator it is.
        written = token.spelling
        if iso646 and token.spelling in _ISO646:
            token = _Token("punctuator", _ISO646[token.spelling])
        punctuator = token.kind == "punctuator"
        if token == _CLOSE and not opened:
            return "')' closes no '('"
        if awaited:
            if token.kind == "identifier" and token.spelling == "defined":
                after = _after_defined(tokens, index)
                if after is None:
                    return "'defined' takes one identifier, bare or in parentheses"
                index, awaited = after, False
                continue
            if token.kind == "identifier" and tokens[index + 1 : index + 2] == [_OPEN]:
                after = _after_call(tokens, index + 1)
                if after is None:
                    return "'(' is never closed"
                index, awaited = after, False
                continue
            if token.kind in _OPERANDS:
                awaited = False
            elif token == _OPEN:
                opened += 1
            elif token == _CLOSE or (punctuator and token.spelling in _BINARY - _UNARY):
                if previous is None:
                    return f"'{written}' has no operand before it"
                return f"'{previous}' has no operand after it"
            elif not (punctuator and token.spelling in _UNARY):
                return f"'{written}' is not valid in an '#if' expression"
        elif punctuator and token.spelling in _BINARY:
            awaited = True
        elif token == _CLOSE:
            opened -= 1
        elif token.kind in _OPERANDS or (punctuator and token.spelling in _OPERAND_STARTS):
            return f"an operator is missing before '{written}'"
        else:
            return f"'{written}' is not valid in an '#if' expression"
        previous = written
        index += 1
    if awaited:
        return f"'{tokens[-1].spelling}' has no operand after it"
    if opened:
        return "'(' is never closed"
    return None


class _Reading(NamedTuple):
    """One of the ways a build may read a condition."""

    text: str
    """The condition with its universal character names replaced, and its trigraphs or not."""
    written_at: Sequence[int]
    """Where in the condition each character of :attr:`text` is written, and where the last ends."""
    iso646: bool
    """Whether the build includes ``<iso646.h>``."""
    separators: bool
    """Whether it reads C23's digit separators."""

    def problem(self) -> str | None:
        """What it refuses in the condition, or ``None`` if it is an expression to it."""
        return _expression_problem(self.text, iso646=self.iso646, separators=self.separators)


def _replaced(
    text: str,
    written_at: Sequence[int],
    pattern: re.Pattern[str],
    character: Callable[[re.Match[str]], str],
) -> tuple[str, Sequence[int]]:
    """``text``, whose characters are written at ``written_at``, with one ``character`` in the place
    of each match of ``pattern``, and where the characters of that are written."""
    pieces: list[str] = []
    places: list[int] = []
    end = 0
    for match in pattern.finditer(text):
        pieces.extend((text[end : match.start()], character(match)))
        places.extend(written_at[end : match.start() + 1])
        end = match.end()
    return "".join((*pieces, text[end:])), [*places, *written_at[end:]]


def _texts(condition: str) -> Iterator[tuple[str, Sequence[int]]]:
    """``condition`` as written, then with its trigraphs replaced, and where the characters of each
    are written. A universal character name is the character it names in both."""
    text = condition
    written_at: Sequence[int] = range(len(condition) + 1)
    for trigraphs in (False, True):
        if trigraphs:
            text, written_at = _replaced(
                text, written_at, _TRIGRAPH, lambda match: _TRIGRAPHS[match[1]]
            )
        yield _replaced(
            text, written_at, _UNIVERSAL_CHARACTER_NAME, lambda match: chr(int(match[0][2:], 16))
        )


def _readings(condition: str) -> Iterator[_Reading]:
    """The eight ways a build may read ``condition``, in the order they are tried: as written, then
    with its trigraphs replaced (:func:`_texts`), which few conditions are asked for; without
    ``<iso646.h>``, then with it; and with C23's digit separators, then without, which takes the
    text between two of them for a character constant.

    One that holds a character past ASCII that C has in no identifier is read with the header and
    with the digit separators only, since whoever writes ``not (CFG_A≥3)`` or ``1'000`` means the
    operator and the number. Read another way, the character could stand in the arguments of a
    macro named ``not``, or in a character constant that reaches from one number to the next: the
    condition would load, and clang would compile it without a word."""
    for read, read_at in _texts(condition):
        if not read.isascii() and _STRAY.search(read):
            yield _Reading(read, read_at, iso646=True, separators=True)
            continue
        for iso646 in (False, True):
            for separators in (True, False):
                yield _Reading(read, read_at, iso646, separators)


def _condition_problem(condition: str) -> str | None:
    """What a preprocessor refuses in ``condition``, or ``None`` if it is an expression.

    A build reads trigraphs or does not - C11 does, its GNU dialects and C23 do not -, reads
    C23's digit separators or does not, and includes ``<iso646.h>`` or does not, so the
    condition is read in all eight ways and refused only where no reading is an expression:
    ``A ??! B`` is ``A | B`` to a build reading trigraphs, ``'??/'`` a character constant to
    one reading none, ``F(1'a')`` the call of a number and a character constant to one reading
    no digit separators, and ``A and B`` is ``A && B`` to one including the header. The problem
    said is the one of the condition as written, its numbers read as C23 reads them; a condition
    that reading takes is read no further. One that holds a character C has in no identifier, as
    ``not (CFG_A≥3)`` does, is read with the header and the digit separators only
    (:func:`_readings`).
    """
    problems = (read.problem() for read in _readings(condition))
    problem = next(problems)
    if problem is not None and None in problems:
        return None
    return problem


@lru_cache(maxsize=65536)
def macro_names(condition: str) -> Mapping[str, Sequence[tuple[int, int]]]:
    """The names a preprocessor looks up as macros' in ``condition``, in the order each is first
    spelled, and the offsets between which it is, each time.

    What a use of a constant in a condition is, and what a rename of the constant rewrites there:
    the shipped templates define each constant as a macro. ``N`` is one in ``N > 2`` and in
    ``defined(N)``, and in a macro's arguments. It is none in ``N_MAX``, nor in the character
    constant ``'N'``, in a string literal or in ``__has_include(<N.h>)``, which asks for ``N.h``
    whatever ``N`` is - but in a macro's arguments, where a preprocessor reads no header name.

    Read as one build that takes the condition reads it: the first (:func:`_readings`) of those
    that include ``<iso646.h>``, to which a word of the header opens no macro's arguments, as in
    ``not (__has_include(<N.h>))``, or else the first of all. Where a build without the header
    takes the condition too, the word is a name all the same, as in ``defined(not)``: a project
    that gives the name to a constant does not include it. A condition that no build takes, as one
    somebody is in the middle of typing, holds no name.

    Read once and kept, as every index of a project asks for each of its conditions, and a project
    says the same few again and again.
    """
    names: dict[str, list[tuple[int, int]]] = {}
    stripped = condition.strip()
    if not stripped:
        return names
    first = next((read for read in _readings(stripped) if read.problem() is None), None)
    if first is None:
        return names
    including = (read for read in _readings(stripped) if read.iso646 and read.problem() is None)
    read = next(including, first)
    header_needed = first.iso646 and first._replace(iso646=False).problem() is not None
    operators = {"defined", *_ISO646} if header_needed else {"defined"}
    tokens, _ = _tokens(read.text, iso646=read.iso646, separators=read.separators)
    margin = condition.index(stripped)
    end = 0
    for token in tokens:
        # Only spaces stand between two tokens, so each is the next time it is spelled.
        start = read.text.index(token.spelling, end)
        end = start + len(token.spelling)
        if token.kind == "identifier" and token.spelling not in operators:
            names.setdefault(token.spelling, []).append(
                (margin + read.written_at[start], margin + read.written_at[end])
            )
    return names


def _spaces_may_count(tokens: list[_Token]) -> bool:
    """Whether a space between two of ``tokens`` may be more than that.

    In the name of a header that a macro is given, as in ``HAS(<a b.h>)`` and ``HAS(a/b.h)``: it is
    read as any other argument is, so no token holds it. Nothing else of a condition has a ``.``, or
    a ``<`` at the start of an argument. And between ``0xE`` and a sign: C reads ``0xE+1`` as one
    number, and a wrong one, where ``0xE + 1`` is a sum."""
    return any(
        after.spelling == "."
        or (after.spelling == "<" and token.spelling in {"(", ","})
        or (after.spelling in {"+", "-"} and token.kind == "number" and token.spelling[-1] in "Ee")
        for token, after in pairwise(tokens)
    )


@lru_cache(maxsize=65536)
def compared_as(condition: str) -> tuple[str, ...]:
    """What ``condition`` is compared by, which it shares with one that differs from it in the
    spaces between its parts alone, as ``CFG_A>1`` and ``CFG_A > 1`` do.

    That is its text without a space, beside the tokens a preprocessor reads in it, with and without
    trigraphs and C23's digit separators: a space in a character constant, in a string or in a
    header's name is part of the token, one that parts two words or two signs makes two tokens of
    one, and one beside a digit separator is in a character constant to C11. The words of
    ``<iso646.h>`` are read as its operators alone, since a macro named like one has a header's name
    in its arguments read in parts. That ``A && B`` holds in the builds that ``B && A`` does would
    take a preprocessor to say, and is not said.

    Where a space may mean what no token shows (:func:`_spaces_may_count`), it is the text itself: a
    change told for nothing costs less than one that nobody is told of. So it is where no build
    reads the condition to its end, which only a dictionary of an earlier version can hold. A space
    past ASCII between two tokens, which such a dictionary may hold as well, is a space
    (:func:`_tokens`).

    Kept, as :func:`macro_names` is.
    """
    read = [
        _tokens(text, iso646=True, separators=separators, copied=True)
        for text, _ in _texts(condition)
        for separators in (False, True)
    ]
    if all(problem is not None for _, problem in read) or any(
        _spaces_may_count(tokens) for tokens, _ in read
    ):
        return (condition,)
    spelled = ("\n".join(token.spelling for token in tokens) for tokens, _ in read)
    return ("".join(condition.split()), *spelled)


def same_condition(one: str | None, other: str | None) -> bool:
    """Whether two conditions are one but for the spaces between their parts
    (:func:`compared_as`), or both are none."""
    if one is None or other is None or one == other:
        return one == other
    return compared_as(one) == compared_as(other)


class Declaration(BaseModel):
    """One entry of the ``interface`` list of a component."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    scope: Scope
    """Direction of the declaration, which is what makes the interfaces check each other.

    Exactly one component may produce a name - declare it ``output`` or ``local`` - and that
    component's definition is the one the project uses. Every ``input`` declaring the same
    name has to agree with it on datatype, unit, conversion, limits and shape.
    """

    condition: str | None = None
    """C preprocessor expression wrapping the generated declaration, e.g. ``defined(FEAT_X)``.

    One expression, written as it would appear after ``#if``. It is emitted verbatim into the
    generated files, so it cannot span lines, cannot end in ``\\`` or in ``??/``, a backslash to
    a compiler that reads trigraphs, and cannot contain ``#``, ``//``, ``/*`` or ``*/`` - each
    of which would let a description file put arbitrary directives, or live code, into
    somebody else's build. It has to be an expression a preprocessor takes, as well: its
    parentheses balance, an operand stands on either side of every binary operator,
    ``defined`` takes one identifier and no two operands stand side by side. No macro is
    expanded, so an identifier is an operand and one followed by ``(`` the call of a
    function-like macro, and a character constant and ``__has_include(<x.h>)`` are taken as
    written; ``and``, ``or``, ``not`` and the other words ``<iso646.h>`` defines as operators
    are read as words and as those operators, as a build may include it or not. An identifier
    may hold the characters past ASCII that C11 has in one, a letter of any script among them;
    any other, as the no-break space or the long dash of a condition copied from a document, is
    refused, but in a macro's arguments, a character constant or a header's name. Where a
    condition holds one, the words of ``<iso646.h>`` are read as the operators only.
    """

    definition: AnyDataObject
    """The data object being declared; its ``kind`` decides which keys it carries."""

    @field_validator("condition")
    @classmethod
    def _condition_is_a_single_expression(cls, value: str | None) -> str | None:
        """One preprocessor expression, and nothing that could end or start something else.

        The text is emitted verbatim into ``#if <condition>`` and into the trailing
        ``#endif /* <condition> */`` of every generated file, and into a comment in the a2l.
        A line break would put arbitrary directives inside the guarded region, a comment
        marker would close the trailer early and leave whatever follows as live code, and a
        trailing backslash splices the line after the ``#if`` into the directive - and so does a
        trailing ``??/``, the trigraph C11 reads as a backslash before anything else - none of
        which the author of a description file should be able to do to somebody else's build.

        What is left has to be an expression a preprocessor takes, as :func:`_condition_problem`
        reads one, or the compiler stops on it in a generated header, at a line nobody wrote.
        """
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            return None
        if "\n" in stripped or "\r" in stripped:
            msg = "a condition is a single expression and cannot contain a line break"
            raise ValueError(msg)
        for token in ("/*", "*/", "//", "#"):
            if token in stripped:
                msg = f"a condition cannot contain '{token}'"
                raise ValueError(msg)
        if stripped.endswith("\\"):
            msg = (
                "a condition cannot end in a backslash, which would splice the line after "
                "the '#if' into it"
            )
            raise ValueError(msg)
        if stripped.endswith("??/"):
            msg = (
                "a condition cannot end in '??/', a backslash to a compiler that reads "
                "trigraphs, which would splice the line after the '#if' into it"
            )
            raise ValueError(msg)
        problem = _condition_problem(stripped)
        if problem is not None:
            msg = f"a preprocessor refuses this condition: {printable(problem)}"
            raise ValueError(msg)
        return stripped


class Component(BaseModel):
    """The interface specification of one software component."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    name: Identifier
    """Name of the component; every component of a project needs a distinct one."""

    description: str = ""
    """Free text describing the component, offered to the c templates."""

    raster: RasterName | None = None
    """Default measurement raster for every variable this component produces.

    The common case stated once: a component updates nearly all of its measurements in one
    task, and repeating that on several hundred definitions would bury the handful of
    exceptions, which state their own ``raster``. It applies to what this component
    produces and to nothing it reads - the raster follows the producer - and it reaches no
    calibration object, since no daq list carries one.
    """

    point_counts: PointCounts | None = None
    """Where the curves, maps and axes this component defines store their point counts,
    overriding the project's default.

    It follows the producer, as ``raster`` does: the component that defines a table is the one
    whose routines interpolate over it. It reaches nothing this component reads, and nothing
    that is not a curve, a map or an axis.
    """

    interface: tuple[Declaration, ...]
    """The data interface: everything the component produces, consumes or keeps to itself.

    Required with no default, so that a component with nothing to declare says so with an
    empty list rather than by a key that might merely have been forgotten - the same
    reasoning that makes ``volatile`` and ``kind`` required on a definition.
    """

    types: Annotated[tuple[AnyType, ...], Field(min_length=1)] | None = None
    """Declared types this component publishes, each entry exactly as a types file writes it.

    Declaring them here co-locates a library's contract in one file; it does not scope it.
    The names join the same project wide namespace as the types of the standalone files,
    every consistency check applies to them unchanged, and any component of the project may
    name them. Types shared between several components, with no single owner to live inside,
    stay in a standalone types file.
    """

    constants: Annotated[tuple[ConstantDeclaration, ...], Field(min_length=1)] | None = None
    """Declared constants this component publishes, each entry exactly as a constants file
    writes it.

    Co-located for the reason ``types`` may be, and no more scoped than they are: the names
    join the same project wide namespace as the constants of a constants file, and any
    shape of any component names one where it would state a number. ``units``, ``sections``
    and ``rasters`` remain project wide vocabularies and have no place inside a component.
    """

    @field_validator("types")
    @classmethod
    def _type_names_are_distinct(
        cls, types: tuple[AnyType, ...] | None
    ) -> tuple[AnyType, ...] | None:
        if types is not None:
            check_distinct_type_names(types)
        return types


class ComponentFile(FileRoot):
    """Root object of a ``*.ddd.json`` software component description.

    ``component`` is the top level key that makes this a component file rather than a project
    or a types file; DDD decides what a file is from that key alone, so exactly one of them
    appears here.
    """

    model_config = ConfigDict(title="DDD component description")

    component: Component
    """The component this file describes; the key that identifies the file as a component."""
