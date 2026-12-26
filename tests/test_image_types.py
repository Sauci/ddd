"""``ddd.image_types``: whether the units of an image agree on what one variable is.

The types here are built by hand, a pair at a time; the pairs real compilers write are in
``units-disagree.elf`` and the clang images, which the tests of the reader, of the placement and
of the toolbox read.
"""

from __future__ import annotations

from collections.abc import Callable, Container, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ddd.elf import (
    DECLARED_ONLY,
    DISCARDED,
    DROPPED,
    DW_ATE_BOOLEAN,
    DW_ATE_COMPLEX_FLOAT,
    DW_ATE_FLOAT,
    DW_ATE_SIGNED,
    DW_ATE_SIGNED_CHAR,
    DW_ATE_UNSIGNED,
    DW_ATE_UNSIGNED_CHAR,
    DW_ATE_UTF,
    REMOVED,
    UNDEFINED_ENUM,
    UNDEFINED_STRUCT,
    UNSIZED,
    UNTYPED,
    Array,
    Base,
    CType,
    Declared,
    Deferred,
    Enum,
    Image,
    Member,
    Qualified,
    Struct,
    Typedef,
    Unsupported,
    Variable,
)
from ddd.image_types import (
    Comparison,
    ExternComparison,
    alike,
    declared_apart,
    described_apart,
    fullest,
    globals_of,
)

U8 = Base("unsigned char", DW_ATE_UNSIGNED_CHAR, 1)
S8 = Base("signed char", DW_ATE_SIGNED_CHAR, 1)
U16 = Base("unsigned short", DW_ATE_UNSIGNED, 2)
U32 = Base("unsigned int", DW_ATE_UNSIGNED, 4)
S32 = Base("int", DW_ATE_SIGNED, 4)
F32 = Base("float", DW_ATE_FLOAT, 4)
BOOL = Base("_Bool", DW_ATE_BOOLEAN, 1)
POINTER = Unsupported("a pointer")
ATOMIC = "an _Atomic type"

PAIR = Struct("Pair_s", 4, (Member("raw", U16, 0), Member("age", U16, 16)))
MODE = Enum("Mode_e", 4, False, (("OFF", 0), ("ON", 1)))


def unsized(element: CType) -> CType:
    """``element Table[];``, whose length the source leaves out."""
    return Unsupported(UNSIZED, element=element)


class Walked(tuple[Member, ...]):
    """The members of a structure, counting every one a walk over them reaches."""

    reached = 0

    def __iter__(self) -> Iterator[Member]:
        for member in super().__iter__():
            self.reached += 1
            yield member

    def __getitem__(self, index: Any) -> Any:
        self.reached += 1
        return super().__getitem__(index)


def at(ctype: CType, unit: str = "a.c", address: int | None = 0x100) -> Variable:
    missing = DROPPED if address is None else ""
    return Variable("V", unit, ctype, None, address, missing)


def image(sizes: dict[tuple[str, int], int] | None = None) -> Image:
    return Image(Path("hand.elf"), "little", (), (), frozenset(), b"", object_sizes=sizes or {})


def said(*types: CType, enumerators: bool = True, size: int = 0) -> list[tuple[str, str]]:
    """What the units ``a.c``, ``b.c`` and so on say of ``V``, each of one of ``types``, where they
    do not agree: the unit and its words, in the order the units are linked."""
    variables = [at(ctype, f"{unit}.c") for unit, ctype in zip("abcde", types, strict=False)]
    apart = described_apart(
        variables, image({("V", 0x100): size}), Comparison(enumerators=enumerators)
    )
    return [] if apart is None else [(variable.unit, words) for variable, words in apart.said]


def nested(inner: CType, *, name: str | None = "inner", bit_offset: int | None = 32) -> Struct:
    """A structure of 8 bytes with ``inner`` as its last member, at byte 4."""
    return Struct("Outer_s", 8, (Member("count", U32, 0), Member(name, inner, bit_offset)))


SAME: dict[str, tuple[CType, CType]] = {
    "a typedef and what it stands for": (Typedef("UWORD", U16), U16),
    "two spellings of one base type": (U32, Base("long unsigned int", DW_ATE_UNSIGNED, 4)),
    "signed char and an integer of one byte": (S8, Base("int8", DW_ATE_SIGNED, 1)),
    "unsigned char and an integer of one byte": (U8, Base("uint8", DW_ATE_UNSIGNED, 1)),
    "an array of a typedef'd array": (
        Array(Typedef("Row_t", Array(U8, (3,))), (2,)),
        Array(U8, (2, 3)),
    ),
    "const on an array or on its element": (
        Qualified(Array(U8, (3,)), const=True),
        Array(Qualified(U8, const=True), (3,)),
    ),
    "the vector mark": (Array(F32, (4,), vector=True), Array(F32, (4,))),
    "the tag and the alignment of a structure": (
        PAIR,
        Struct("Other_s", 4, PAIR.members, alignment=8, declared_at=Declared("other.h", 1)),
    ),
    "a member's qualifiers and alignment": (
        PAIR,
        replace(
            PAIR,
            members=(
                Member("raw", Qualified(U16, volatile=True), 0, alignment=4),
                Member("age", U16, 16, declared_at=Declared("other.h", 1)),
            ),
        ),
    ),
    "the tag of an enum and the order of its enumerators": (
        MODE,
        Enum("Other_e", 4, False, (("ON", 1), ("OFF", 0))),
    ),
    "one structure twice": (nested(PAIR), nested(PAIR)),
    "a length left out": (unsized(U16), Array(Typedef("UWORD", U16), (4,))),
    "a length left out by both": (unsized(U16), unsized(U16)),
    "a length left out before another": (unsized(Array(U16, (3,))), Array(U16, (2, 3))),
    "a length left out of an array of structures": (unsized(PAIR), Array(PAIR, (2,))),
    "a length left out at the end of a structure": (nested(unsized(U8)), nested(Array(U8, (4,)))),
}


class TestWhichDescriptionsAreOfOneGlobal:
    """``globals_of``: the units' descriptions of the globals of one name, by the variable."""

    def grouped(self, *variables: Variable) -> list[str]:
        """The units of each variable, in a word."""
        return ["".join(v.unit[0] for v in group) for group in globals_of(variables)]

    def test_the_units_that_state_one_address_describe_one(self) -> None:
        assert self.grouped(at(U32, "a.c"), at(F32, "b.c"), at(U32, "c.c", 0x200)) == ["ab", "c"]

    def test_a_definition_dropped_for_another_is_of_the_one_the_image_holds(self) -> None:
        dropped = at(U32, "a.c", None)
        assert self.grouped(dropped, at(U32, "b.c"), at(U32, "c.c")) == ["abc"]

    def test_beside_two_or_none_that_the_image_holds_it_is_one_of_its_own(self) -> None:
        dropped = at(U32, "a.c", None)
        assert self.grouped(dropped, at(U32, "b.c"), at(U32, "c.c", 0x200)) == ["b", "c", "a"]
        assert self.grouped(dropped, at(U32, "b.c", None)) == ["a", "b"]

    @pytest.mark.parametrize("missing", [DISCARDED, REMOVED])
    def test_one_that_was_dropped_for_none_is_one_of_its_own(self, missing: str) -> None:
        """The linker discarded it, or gcc removed it from the program it saw as a whole."""
        gone = replace(at(U32, "a.c", None), missing=missing)
        assert self.grouped(gone, at(U32, "b.c")) == ["b", "a"]


class TestWhatIsSeenThrough:
    @pytest.mark.parametrize("pair", SAME.values(), ids=SAME)
    def test_two_descriptions_of_one_type_agree(self, pair: tuple[CType, CType]) -> None:
        assert said(*pair) == []
        assert said(*reversed(pair)) == []


NUMBER = "an unsigned integer of 4 bytes"

DIFFERENT: dict[str, tuple[CType, CType, str, str]] = {
    "the encoding": (U32, F32, f"as {NUMBER}", "as a floating point number of 4 bytes"),
    "the sign": (U32, S32, f"as {NUMBER}", "as a signed integer of 4 bytes"),
    "a boolean and a signed integer": (
        BOOL,
        S8,
        "as a boolean of 1 byte",
        "as a signed integer of 1 byte",
    ),
    "a boolean of four bytes and an integer": (
        Base("bool", DW_ATE_BOOLEAN, 4),
        U32,
        "as a boolean of 4 bytes",
        f"as {NUMBER}",
    ),
    "how many booleans or integers": (
        nested(Array(BOOL, (2,))),
        nested(Array(U8, (3,))),
        "with 'V.inner' as an array [2] whose element is a boolean of 1 byte at byte 4 of its "
        "structure",
        "with 'V.inner' as an array [3] whose element is an unsigned integer of 1 byte at byte 4 "
        "of its structure",
    ),
    "the width of a boolean bitfield": (
        Struct("F", 1, (Member("on", BOOL, 0, 1),)),
        Struct("F", 1, (Member("on", U8, 0, 2),)),
        "with 'V.on' as 1 bit of a boolean of 1 byte at bit 0 of its structure",
        "with 'V.on' as 2 bits of an unsigned integer of 1 byte at bit 0 of its structure",
    ),
    "an encoding C has no name for": (
        Base("complex half", DW_ATE_COMPLEX_FLOAT, 4),
        U32,
        "as a base type of DWARF encoding 0x3 of 4 bytes",
        f"as {NUMBER}",
    ),
    "a pointer and an integer": (POINTER, U32, "as a pointer", f"as {NUMBER}"),
    "a pointer and a union": (POINTER, Unsupported("a union"), "as a pointer", "as a union"),
    "a scalar and an array": (
        U32,
        Array(U8, (4,)),
        f"as {NUMBER}",
        "as an array [4] whose element is an unsigned integer of 1 byte",
    ),
    "the shape": (
        Array(U8, (2, 3)),
        Array(U8, (3, 2)),
        "as an array [2][3] whose element is an unsigned integer of 1 byte",
        "as an array [3][2] whose element is an unsigned integer of 1 byte",
    ),
    "the elements of an array whose length is left out": (
        unsized(F32),
        Array(U16, (8,)),
        "as an array [] whose element is a floating point number of 4 bytes",
        "as an array [8] whose element is an unsigned integer of 2 bytes",
    ),
    "what follows a length that is left out": (
        unsized(Array(U8, (3,))),
        Array(U8, (2, 4)),
        "as an array [][3] whose element is an unsigned integer of 1 byte",
        "as an array [2][4] whose element is an unsigned integer of 1 byte",
    ),
    "an array whose length is left out and a scalar": (
        unsized(U8),
        U32,
        "as an array [] whose element is an unsigned integer of 1 byte",
        f"as {NUMBER}",
    ),
    "an array whose length is left out and one of more dimensions": (
        unsized(U8),
        Array(U8, (2, 3)),
        "as an array [] whose element is an unsigned integer of 1 byte",
        "as an array [2][3] whose element is an unsigned integer of 1 byte",
    ),
    "a member of an element of an array whose length is left out": (
        unsized(PAIR),
        Array(replace(PAIR, members=(PAIR.members[0], Member("old", U16, 16))), (2,)),
        "with 'V[0].age' as an unsigned integer of 2 bytes at byte 2 of its structure",
        "with 'V[0].old' as an unsigned integer of 2 bytes at byte 2 of its structure",
    ),
    "the elements at the end of a structure": (
        nested(unsized(U8)),
        nested(unsized(U16)),
        "with 'V.inner' as an array [] whose element is an unsigned integer of 1 byte at byte 4 "
        "of its structure",
        "with 'V.inner' as an array [] whose element is an unsigned integer of 2 bytes at byte 4 "
        "of its structure",
    ),
    "a structure and an array": (
        PAIR,
        Array(U16, (2,)),
        "as a structure of 4 bytes and 2 members",
        "as an array [2] whose element is an unsigned integer of 2 bytes",
    ),
    "the size of a structure of the same members": (
        nested(PAIR),
        nested(replace(PAIR, size=8)),
        "with 'V.inner' as a structure of 4 bytes and 2 members at byte 4 of its structure",
        "with 'V.inner' as a structure of 8 bytes and 2 members at byte 4 of its structure",
    ),
    "how many members": (
        PAIR,
        Struct("Pair_s", 4, (Member("raw", U32, 0),)),
        "as a structure of 4 bytes and 2 members",
        "as a structure of 4 bytes and 1 member",
    ),
    "the names of the members": (
        PAIR,
        Struct("Pair_s", 4, (Member("age", U16, 0), Member("raw", U16, 16))),
        "with 'V.raw' as an unsigned integer of 2 bytes at byte 0 of its structure",
        "with 'V.age' as an unsigned integer of 2 bytes at byte 0 of its structure",
    ),
    "the place of a member": (
        Struct("S", 8, (Member("a", U8, 0), Member("b", U32, 32))),
        Struct("S", 8, (Member("a", U8, 0), Member("b", U32, 8))),
        f"with 'V.b' as {NUMBER} at byte 4 of its structure",
        f"with 'V.b' as {NUMBER} at byte 1 of its structure",
    ),
    "the type of a member": (
        PAIR,
        Struct("Pair_s", 4, (Member("raw", U16, 0), Member("age", Array(U8, (2,)), 16))),
        "with 'V.age' as an unsigned integer of 2 bytes at byte 2 of its structure",
        "with 'V.age' as an array [2] whose element is an unsigned integer of 1 byte at byte 2 of "
        "its structure",
    ),
    "the width of a bitfield": (
        Struct("F", 4, (Member("mode", U32, 3, 4),)),
        Struct("F", 4, (Member("mode", U32, 3, 1),)),
        "with 'V.mode' as 4 bits of an unsigned integer of 4 bytes at bit 3 of its structure",
        "with 'V.mode' as 1 bit of an unsigned integer of 4 bytes at bit 3 of its structure",
    ),
    "a bitfield and a value": (
        Struct("F", 4, (Member("mode", U32, 0, 4),)),
        Struct("F", 4, (Member("mode", U32, 0),)),
        "with 'V.mode' as 4 bits of an unsigned integer of 4 bytes at bit 0 of its structure",
        f"with 'V.mode' as {NUMBER} at byte 0 of its structure",
    ),
    "a member of a member of an element": (
        Array(nested(Struct("I", 4, (Member("a", U16, 0), Member("b", U16, 16)))), (2, 2)),
        Array(nested(Struct("I", 4, (Member("a", U16, 0), Member("c", U16, 16)))), (2, 2)),
        "with 'V[0][0].inner.b' as an unsigned integer of 2 bytes at byte 2 of its structure",
        "with 'V[0][0].inner.c' as an unsigned integer of 2 bytes at byte 2 of its structure",
    ),
    "a member of an unnamed structure": (
        nested(PAIR, name=None),
        nested(replace(PAIR, members=(PAIR.members[0], Member("old", U16, 16))), name=None),
        "with 'V.age' as an unsigned integer of 2 bytes at byte 2 of its structure",
        "with 'V.old' as an unsigned integer of 2 bytes at byte 2 of its structure",
    ),
    "an unnamed member": (
        nested(Unsupported("a union"), name=None),
        nested(PAIR, name=None),
        "with an unnamed member of 'V' as a union at byte 4 of its structure",
        "with an unnamed member of 'V' as a structure of 4 bytes and 2 members at byte 4 of its "
        "structure",
    ),
    "a member the image does not place": (
        nested(U32, bit_offset=None),
        nested(F32, bit_offset=None),
        f"with 'V.inner' as {NUMBER}",
        "with 'V.inner' as a floating point number of 4 bytes",
    ),
    "a member beneath one the image does not place": (
        nested(PAIR, bit_offset=None),
        nested(replace(PAIR, members=(PAIR.members[0], Member("age", U16, 24))), bit_offset=None),
        "with 'V.inner.age' as an unsigned integer of 2 bytes at byte 2 of its structure",
        "with 'V.inner.age' as an unsigned integer of 2 bytes at byte 3 of its structure",
    ),
}


IN_OTHER_WORDS: dict[str, tuple[CType, CType, str, str]] = {
    "volatile": (
        Qualified(U32, volatile=True),
        U32,
        "as a volatile unsigned integer of 4 bytes",
        f"as {NUMBER}",
    ),
    "const": (
        U32,
        Qualified(U32, const=True),
        f"as {NUMBER}",
        "as a const unsigned integer of 4 bytes",
    ),
    "volatile, on an array": (
        Qualified(Array(Qualified(U16, volatile=True), (2,)), const=True),
        Qualified(Array(U16, (2,)), const=True),
        "as an array [2] whose element is a const volatile unsigned integer of 2 bytes",
        "as an array [2] whose element is a const unsigned integer of 2 bytes",
    ),
    "a boolean and an unsigned integer of one byte": (
        BOOL,
        U8,
        "as a boolean of 1 byte",
        "as an unsigned integer of 1 byte",
    ),
    "the elements of a member, booleans and unsigned integers of one byte": (
        nested(Array(BOOL, (4,))),
        nested(Array(U8, (4,))),
        "with 'V.inner' as an array [4] whose element is a boolean of 1 byte at byte 4 of its "
        "structure",
        "with 'V.inner' as an array [4] whose element is an unsigned integer of 1 byte at byte 4 "
        "of its structure",
    ),
    "a boolean bitfield and an unsigned one of one byte": (
        Struct("F", 1, (Member("on", BOOL, 3, 1),)),
        Struct("F", 1, (Member("on", U8, 3, 1),)),
        "with 'V.on' as 1 bit of a boolean of 1 byte at bit 3 of its structure",
        "with 'V.on' as 1 bit of an unsigned integer of 1 byte at bit 3 of its structure",
    ),
    "a character of C++ and the integer C has for it": (
        Base("char16_t", DW_ATE_UTF, 2),
        U16,
        "as a base type of DWARF encoding 0x10 of 2 bytes",
        "as an unsigned integer of 2 bytes",
    ),
    "a class of C++ and a number": (Unsupported("a class"), U32, "as a class", f"as {NUMBER}"),
    "a structure with a base class and one without": (
        Unsupported("a structure with a base class"),
        PAIR,
        "as a structure with a base class",
        "as a structure of 4 bytes and 2 members",
    ),
    "a member with a static member and one without": (
        nested(Unsupported("a structure with a static member")),
        nested(PAIR),
        "with 'V.inner' as a structure with a static member at byte 4 of its structure",
        "with 'V.inner' as a structure of 4 bytes and 2 members at byte 4 of its structure",
    ),
}
"""What tells two definitions of one variable apart, though one of the two may be a right
``extern`` of the other: a view that only reads, and what AUTOSAR or C++ calls the same bytes."""


class TestWhatCounts:
    @pytest.mark.parametrize(
        ("first", "second", "ours", "theirs"),
        (DIFFERENT | IN_OTHER_WORDS).values(),
        ids=DIFFERENT | IN_OTHER_WORDS,
    )
    @pytest.mark.parametrize("enumerators", [True, False])
    def test_each_unit_is_quoted_at_the_first_place_they_differ(
        self, first: CType, second: CType, ours: str, theirs: str, enumerators: bool
    ) -> None:
        assert said(first, second, enumerators=enumerators) == [("a.c", ours), ("b.c", theirs)]
        assert said(second, first, enumerators=enumerators) == [("a.c", theirs), ("b.c", ours)]


ENUMS: dict[str, tuple[CType, CType, str, str]] = {
    "an enum and an integer": (
        MODE,
        U32,
        "as an unsigned integer enumeration of 4 bytes and 2 enumerators",
        f"as {NUMBER}",
    ),
    "an enum that lists nothing and an integer": (
        Enum("byte", 1, False, ()),
        U8,
        "as an unsigned integer enumeration of 1 byte and 0 enumerators",
        "as an unsigned integer of 1 byte",
    ),
    "how many enumerators": (
        MODE,
        Enum("Mode_e", 4, False, (("OFF", 0),)),
        "as an unsigned integer enumeration of 4 bytes and 2 enumerators",
        "as an unsigned integer enumeration of 4 bytes and 1 enumerator",
    ),
    "the value of an enumerator": (
        MODE,
        Enum("Mode_e", 4, False, (("OFF", 0), ("ON", 2))),
        "with the enumerator 'ON' of 'V' as 1",
        "with the enumerator 'ON' of 'V' as 2",
    ),
    "the name of an enumerator of a member": (
        nested(Array(MODE, (2,))),
        nested(Array(Enum("Mode_e", 4, False, (("OFF", 0), ("RUN", 1))), (2,))),
        "with the enumerator 'ON' of 'V.inner[0]' as 1",
        "with the enumerator 'RUN' of 'V.inner[0]' as 1",
    ),
}


class TestEnums:
    """An enum's enumerators are what the toolbox prints of it, and what the A2L takes from the
    description: the first caller asks for them, the second does not."""

    @pytest.mark.parametrize(("first", "second", "ours", "theirs"), ENUMS.values(), ids=ENUMS)
    def test_the_enumerators_count_where_they_are_asked_for(
        self, first: CType, second: CType, ours: str, theirs: str
    ) -> None:
        assert said(first, second) == [("a.c", ours), ("b.c", theirs)]
        assert said(first, second, enumerators=False) == []

    def test_two_descriptions_are_alike_where_their_enumerators_are(self) -> None:
        renumbered = Enum("Mode_e", 4, False, (("OFF", 0), ("ON", 2)))
        comparison = Comparison(enumerators=True)
        assert alike(at(MODE), at(Typedef("Mode_t", MODE), "b.c"), comparison)
        assert not alike(at(MODE), at(renumbered, "b.c"), comparison)

    def test_the_size_and_the_sign_of_an_enum_count_either_way(self) -> None:
        """``-fshort-enums``, which one unit is compiled with and another is not, changes the
        size of a member that may be the last of its structure."""
        short = nested(replace(MODE, size=1))
        assert said(nested(MODE), short) == [
            (
                "a.c",
                "with 'V.inner' as an unsigned integer enumeration of 4 bytes and 2 enumerators at "
                "byte 4 of its structure",
            ),
            (
                "b.c",
                "with 'V.inner' as an unsigned integer enumeration of 1 byte and 2 enumerators at "
                "byte 4 of its structure",
            ),
        ]
        assert said(nested(MODE), short, enumerators=False) == [
            ("a.c", f"with 'V.inner' as {NUMBER} at byte 4 of its structure"),
            ("b.c", "with 'V.inner' as an unsigned integer of 1 byte at byte 4 of its structure"),
        ]
        signed = replace(MODE, signed=True)
        assert said(MODE, signed) == [
            ("a.c", "as an unsigned integer enumeration of 4 bytes and 2 enumerators"),
            ("b.c", "as a signed integer enumeration of 4 bytes and 2 enumerators"),
        ]
        assert said(MODE, signed, enumerators=False) == [
            ("a.c", f"as {NUMBER}"),
            ("b.c", "as a signed integer of 4 bytes"),
        ]


LEFT_OUT = [UNTYPED, UNSIZED, UNDEFINED_STRUCT, UNDEFINED_ENUM]


class TestWhatAUnitLeavesOut:
    """Debug information that leaves a type out says nothing another unit can contradict."""

    @pytest.mark.parametrize("what", LEFT_OUT)
    @pytest.mark.parametrize("wrap", [lambda ctype: ctype, nested], ids=["whole", "a member"])
    def test_a_type_left_out_agrees_with_any(self, what: str, wrap: object) -> None:
        assert callable(wrap)
        left_out, whole = wrap(Unsupported(what)), wrap(PAIR)
        assert said(left_out, whole) == []
        assert said(whole, left_out) == []
        for one, other in ((left_out, whole), (whole, left_out)):
            assert Comparison(enumerators=True).of(at(one), at(other)) is None

    def test_each_unit_may_leave_out_another_part(self) -> None:
        def pair(first: CType, second: CType) -> Struct:
            return Struct("Two_s", 8, (Member("one", first, 0), Member("two", second, 32)))

        left_out = Unsupported(UNDEFINED_STRUCT)
        assert said(pair(left_out, U32), pair(F32, left_out)) == []
        assert said(pair(left_out, U32), pair(left_out, F32)) == [
            ("a.c", f"with 'V.two' as {NUMBER} at byte 4 of its structure"),
            (
                "b.c",
                "with 'V.two' as a floating point number of 4 bytes at byte 4 of its structure",
            ),
        ]

    @pytest.mark.parametrize("wrap", [lambda ctype: ctype, nested], ids=["whole", "a member"])
    def test_a_type_that_one_unit_alone_calls_atomic_agrees_with_any(self, wrap: object) -> None:
        """DWARF states ``_Atomic`` from version 5 on, and a unit of an earlier one states the same
        type without it."""
        assert callable(wrap)
        atomic, plain = wrap(Unsupported(ATOMIC, Typedef("uint32_t", U32))), wrap(U32)
        assert said(atomic, plain) == []
        assert said(plain, atomic) == []
        assert said(atomic, atomic) == []

    @pytest.mark.parametrize("other", [F32, Unsupported(ATOMIC, F32)], ids=["plain", "atomic"])
    def test_an_atomic_type_is_held_to_what_it_is_of(self, other: CType) -> None:
        """A floating point number under the name of an atomic integer is another variable's."""
        words = "a floating point number of 4 bytes"
        assert said(Unsupported(ATOMIC, U32), other) == [
            ("a.c", f"as {NUMBER}"),
            ("b.c", f"as {words}"),
        ]
        assert said(nested(other), nested(Unsupported(ATOMIC, U32))) == [
            ("a.c", f"with 'V.inner' as {words} at byte 4 of its structure"),
            ("b.c", f"with 'V.inner' as {NUMBER} at byte 4 of its structure"),
        ]

    def test_a_qualifier_counts_on_either_side_of_atomic(self) -> None:
        """gcc nests the two in either order, by what else the unit declares: one declaration of
        a header is stated in both ways in one image."""
        around = Qualified(Unsupported(ATOMIC, U32), volatile=True)
        within = Unsupported(ATOMIC, Qualified(U32, volatile=True))
        assert said(around, within) == []
        assert said(within, Unsupported(ATOMIC, U32)) == [
            ("a.c", "as a volatile unsigned integer of 4 bytes"),
            ("b.c", f"as {NUMBER}"),
        ]

    def test_a_place_the_image_does_not_state_agrees_with_any(self) -> None:
        assert said(nested(U32, bit_offset=None), nested(U32)) == []

    def test_a_unit_that_leaves_out_what_the_others_differ_in_is_not_quoted(self) -> None:
        first, second = nested(U32), nested(F32)
        words = f"with 'V.inner' as {NUMBER} at byte 4 of its structure"
        other = "with 'V.inner' as a floating point number of 4 bytes at byte 4 of its structure"
        assert said(Unsupported(UNTYPED), first, second) == [("b.c", words), ("c.c", other)]
        assert said(first, nested(Unsupported(UNDEFINED_STRUCT)), second) == [
            ("a.c", words),
            ("c.c", other),
        ]

    def test_nor_is_one_that_differs_from_the_other_further_on(self) -> None:
        """It says nothing of the place that is quoted, whatever it says of another."""

        def pair(first: CType, second: CType) -> Struct:
            return Struct("Two_s", 8, (Member("one", first, 0), Member("two", second, 32)))

        words = f"with 'V.one' as {NUMBER} at byte 0 of its structure"
        other = "with 'V.one' as a floating point number of 4 bytes at byte 0 of its structure"
        left_out = Unsupported(UNDEFINED_STRUCT)
        assert said(pair(U32, U32), pair(F32, F32), pair(left_out, U32)) == [
            ("a.c", words),
            ("b.c", other),
        ]

    def test_none_that_states_everything_is_needed_to_tell_two_apart(self) -> None:
        """The length of a structure's last array is left out by every unit that declares it so,
        and a unit built with ``-g1`` before them says nothing at all."""
        first, second = (
            Struct(
                "Queue_s", 4, (Member("count", ctype, 0), Member("item", Unsupported(UNSIZED), 32))
            )
            for ctype in (U32, F32)
        )
        words = f"with 'V.count' as {NUMBER} at byte 0 of its structure"
        other = "with 'V.count' as a floating point number of 4 bytes at byte 0 of its structure"
        assert said(Unsupported(UNTYPED), first, second, first) == [
            ("b.c", words),
            ("c.c", other),
            ("d.c", words),
        ]

    def test_one_that_differs_elsewhere_is(self) -> None:
        """A member's type is left out, and its name is not."""
        left_out = nested(Unsupported(UNDEFINED_STRUCT), name="other")
        assert said(left_out, nested(U32)) == [
            (
                "a.c",
                "with 'V.other' as a structure declared but never defined at byte 4 of its "
                "structure",
            ),
            ("b.c", f"with 'V.inner' as {NUMBER} at byte 4 of its structure"),
        ]

    def test_two_that_both_leave_something_out_are_both_quoted(self) -> None:
        left_out = Unsupported(UNDEFINED_STRUCT)
        assert said(nested(left_out), nested(left_out, name="other")) == [
            (
                unit,
                f"with 'V.{name}' as a structure declared but never defined at byte 4 of its "
                "structure",
            )
            for unit, name in (("a.c", "inner"), ("b.c", "other"))
        ]

    def test_the_first_that_leaves_nothing_out_stands_for_the_variable(self) -> None:
        untyped = at(Unsupported(UNTYPED), "a.c")
        partly = at(nested(Unsupported(UNDEFINED_STRUCT)), "b.c")
        whole = at(nested(PAIR), "c.c")
        assert fullest([untyped, partly, whole, at(nested(PAIR), "d.c")]) is whole
        assert fullest([untyped, partly, at(U16, "d.c", None)]).unit == "d.c"
        assert fullest([untyped, partly]) is partly
        assert fullest([untyped, at(Unsupported(UNTYPED), "b.c")]) is untyped
        assert fullest([at(POINTER, "a.c"), whole]).unit == "a.c"

    @pytest.mark.parametrize("wrap", [lambda ctype: ctype, nested], ids=["whole", "a member"])
    def test_one_that_leaves_a_length_out_does_not_where_another_states_it(
        self, wrap: Callable[[CType], CType]
    ) -> None:
        open_ended, whole = at(wrap(unsized(U16)), "a.c"), at(wrap(Array(U16, (4,))), "b.c")
        assert fullest([open_ended, whole]) is whole
        assert fullest([open_ended, at(Unsupported(UNTYPED), "c.c")]) is open_ended

    def test_one_that_says_atomic_leaves_out_how_large_the_type_is(self) -> None:
        """A compiler may make it larger than the type it is of, and DWARF does not say so."""
        atomic, plain = at(nested(Unsupported(ATOMIC, U32)), "a.c"), at(nested(U32), "b.c")
        assert fullest([atomic, plain]) is plain
        assert fullest([plain, atomic]) is plain
        assert fullest([at(Unsupported(UNTYPED), "c.c"), atomic]) is atomic


class TestSeveralUnits:
    def test_units_that_say_the_same_are_quoted_alike_in_the_order_they_are_linked(self) -> None:
        assert said(U32, F32, Typedef("UDINT", U32), F32) == [
            ("a.c", f"as {NUMBER}"),
            ("b.c", "as a floating point number of 4 bytes"),
            ("c.c", f"as {NUMBER}"),
            ("d.c", "as a floating point number of 4 bytes"),
        ]

    def test_every_one_that_differs_from_the_first_is_quoted_where_it_does(self) -> None:
        third = Struct("Pair_s", 4, (Member("raw", U16, 0), Member("age", Array(U8, (2,)), 16)))
        assert said(PAIR, F32, third) == [
            ("a.c", "as a structure of 4 bytes and 2 members"),
            ("b.c", "as a floating point number of 4 bytes"),
            (
                "c.c",
                "with 'V.age' as an array [2] whose element is an unsigned integer of 1 byte at "
                "byte 2 of its structure",
            ),
        ]

    def test_the_units_of_each_account_are_listed_together(self) -> None:
        variables = [at(U32, "a.c"), at(F32, "b.c"), at(U32, "c.c")]
        apart = described_apart(variables, image(), Comparison(enumerators=True))
        assert apart is not None
        assert apart.accounts == {
            f"as {NUMBER}": ["'a.c'", "'c.c'"],
            "as a floating point number of 4 bytes": ["'b.c'"],
        }

    def test_a_definition_without_an_address_is_one_of_them(self) -> None:
        """Link-time optimisation keeps one of two definitions, and the other's debug information
        has no place any more: it is the same variable still."""
        variables = [at(U32, "a.c", None), at(F32, "b.c")]
        apart = described_apart(variables, image({("V", 0x100): 4}), Comparison(enumerators=True))
        assert apart is not None
        assert list(apart.accounts) == [f"as {NUMBER}", "as a floating point number of 4 bytes"]

    def test_a_structure_met_twice_is_compared_with_each_that_stands_beside_it(self) -> None:
        """What is compared once is a pair: the same structure beside another one is another."""
        other = replace(PAIR, members=(PAIR.members[0], Member("old", U16, 16)))
        twice = Struct("Both_s", 8, (Member("one", PAIR, 0), Member("two", PAIR, 32)))
        mixed = Struct("Both_s", 8, (Member("one", PAIR, 0), Member("two", other, 32)))
        words = "with 'V.two.{}' as an unsigned integer of 2 bytes at byte 2 of its structure"
        age, old = words.format("age"), words.format("old")
        assert said(twice, mixed) == [("a.c", age), ("b.c", old)]
        assert said(mixed, twice) == [("a.c", old), ("b.c", age)]

    def test_structures_reached_by_many_ways_are_compared_once(self) -> None:
        """An untrusted image can nest a structure in the next twice, sixty times over: each pair
        is compared once, and the last one is found."""

        def doubled(last: CType) -> CType:
            size = 4
            for _ in range(60):
                last = Struct(None, 2 * size, (Member("a", last, 0), Member("b", last, 8 * size)))
                size *= 2
            return last

        assert said(doubled(U32), doubled(U32)) == []
        ((_, ours), (_, theirs)) = said(doubled(U32), doubled(F32))
        deepest = f"with 'V{'.a' * 60}' as"
        assert ours == f"{deepest} {NUMBER} at byte 0 of its structure"
        assert theirs == f"{deepest} a floating point number of 4 bytes at byte 0 of its structure"

    def test_structures_nested_deeper_than_calls_go_are_compared(self) -> None:
        """Those of an untrusted image may be."""

        def deep(last: CType) -> CType:
            for _ in range(5000):
                last = Struct(None, 4, (Member("a", last, 0),))
            return last

        assert said(deep(U32), deep(U32)) == []
        ((_, ours), (_, theirs)) = said(deep(U32), deep(F32))
        deepest = f"with 'V{'.a' * 5000}' as"
        assert ours == f"{deepest} {NUMBER} at byte 0 of its structure"
        assert theirs == f"{deepest} a floating point number of 4 bytes at byte 0 of its structure"

    @pytest.mark.parametrize("last", [Member("last", F32, 64), Member("other", U32, 64)])
    def test_two_structures_that_differ_are_walked_to_that_place_once(self, last: Member) -> None:
        """Whatever variables are of them, and whatever members come before the difference: each
        variable is said to differ there, by its own name."""
        members = Walked((Member("one", PAIR, 0), Member("two", U32, 32), Member("last", U32, 64)))
        ours = Struct("S", 12, members)
        theirs = Struct("S", 12, (*tuple(members)[:2], last))
        comparison = Comparison(enumerators=True)
        before = members.reached
        for index in range(50):
            one, other = (
                Variable(f"V{index}", "a.c", ctype, None, 0x100) for ctype in (ours, theirs)
            )
            apart = comparison.of(one, other)
            assert apart is not None
            assert apart[0] == f"with 'V{index}.last' as {NUMBER} at byte 8 of its structure"
        assert members.reached - before == 3 + 49


class TestSizes:
    """Two sizes are said as sizes: they are what a user looks for first, and the symbol table
    states one too."""

    def test_two_sizes_are_said_before_two_types(self) -> None:
        assert said(U16, F32, U8) == [
            ("a.c", "as 2 bytes"),
            ("b.c", "as 4 bytes"),
            ("c.c", "as 1 byte"),
        ]

    def test_the_symbol_s_size_is_held_against_a_description(self) -> None:
        apart = described_apart([at(U16)], image({("V", 0x100): 4}), Comparison(enumerators=True))
        assert apart is not None
        assert (apart.accounts, apart.symbol) == ({"as 2 bytes": ["'a.c'"]}, 4)

    def test_so_is_the_size_of_one_that_clang_renamed(self) -> None:
        renamed = replace(image({("V.0", 0x100): 4}), renamed={("V", 0x100): "V.0"})
        apart = described_apart([at(U16)], renamed, Comparison(enumerators=True))
        assert apart is not None
        assert (apart.accounts, apart.symbol) == ({"as 2 bytes": ["'a.c'"]}, 4)

    def test_a_symbol_beside_two_sizes_is_told(self) -> None:
        apart = described_apart(
            [at(U16), at(U32)], image({("V", 0x100): 4}), Comparison(enumerators=True)
        )
        assert apart is not None
        assert apart.symbol == 4

    def test_a_symbol_of_the_size_or_of_none_agrees(self) -> None:
        for size in (0, 2):
            assert said(U16, size=size) == []

    def test_a_symbol_of_no_size_is_not_told_beside_two(self) -> None:
        apart = described_apart(
            [at(U16), at(U32)], image({("V", 0x100): 0}), Comparison(enumerators=True)
        )
        assert apart is not None
        assert apart.symbol is None

    def test_a_symbol_is_not_told_where_the_types_differ(self) -> None:
        variables = [at(U32, "a.c"), at(F32, "b.c")]
        apart = described_apart(variables, image({("V", 0x100): 4}), Comparison(enumerators=True))
        assert apart is not None
        assert apart.symbol is None

    def test_a_type_without_a_size_is_compared_with_no_size(self) -> None:
        apart = described_apart(
            [at(POINTER, "a.c"), at(U16, "b.c")],
            image({("V", 0x100): 4}),
            Comparison(enumerators=True),
        )
        assert apart is not None
        assert (apart.accounts, apart.symbol) == ({"as 2 bytes": ["'b.c'"]}, 4)
        assert said(POINTER, size=4) == []

    def test_one_description_is_compared_with_nothing_but_the_symbol(self) -> None:
        assert said(PAIR, size=4) == []


def declared(
    ctype: CType, unit: str, line: int | None = None, source: str = "old.h", within: str = "/build"
) -> Variable:
    """``V`` as ``unit``, compiled in the directory ``within``, declares it at ``line`` of
    ``source``."""
    where = None if line is None else Declared(source, line, within)
    return Variable("V", unit, ctype, where, None, DECLARED_ONLY)


def told(definition: CType, *declarations: Variable, numbers: Container[str] = ()) -> list[str]:
    """What is said of the units that declare ``V`` otherwise than ``def.c`` defines it, beside a
    description that states a number for each of ``numbers``."""
    found = declared_apart(at(definition, "def.c"), declarations, ExternComparison(numbers))
    return [apart.message for apart in found]


class TestADeclarationOfAnotherType:
    """``declared_apart``: a unit's ``extern`` beside the definition another unit has."""

    WRONG = (
        "'V' is declared as a floating point number of 4 bytes by {}, and defined as an unsigned "
        "integer of 4 bytes by 'def.c'"
    )

    def test_it_is_said_what_each_of_the_two_is(self) -> None:
        assert told(U32, declared(F32, "use.c")) == [self.WRONG.format("'use.c'")]

    def test_of_a_structure_the_first_place_they_differ_is_quoted(self) -> None:
        old = replace(PAIR, members=(PAIR.members[0], Member("age", Array(U8, (2,)), 16)))
        assert told(PAIR, declared(old, "use.c")) == [
            "'V' is declared with 'V.age' as an array [2] whose element is an unsigned integer of "
            "1 byte at byte 2 of its structure by 'use.c', and defined with 'V.age' as an unsigned "
            "integer of 2 bytes at byte 2 of its structure by 'def.c'"
        ]

    @pytest.mark.parametrize(
        ("first", "second", "ours", "theirs"), DIFFERENT.values(), ids=DIFFERENT
    )
    def test_what_tells_two_definitions_apart_tells_an_extern_from_one(
        self, first: CType, second: CType, ours: str, theirs: str
    ) -> None:
        said = "'V' is declared {} by 'use.c', and defined {} by 'def.c'"
        assert told(first, declared(second, "use.c")) == [said.format(theirs, ours)]
        assert told(second, declared(first, "use.c")) == [said.format(ours, theirs)]

    @pytest.mark.parametrize("pair", SAME.values(), ids=SAME)
    def test_nothing_is_said_of_one_of_the_same_type(self, pair: tuple[CType, CType]) -> None:
        for definition, seen in (pair, reversed(pair)):
            assert told(definition, declared(seen, "use.c")) == []

    @pytest.mark.parametrize("what", LEFT_OUT)
    @pytest.mark.parametrize("wrap", [lambda ctype: ctype, nested], ids=["whole", "a member"])
    def test_nor_of_one_that_leaves_the_type_out(
        self, what: str, wrap: Callable[[CType], CType]
    ) -> None:
        left_out, whole = wrap(Unsupported(what)), wrap(PAIR)
        assert told(whole, declared(left_out, "use.c")) == []
        assert told(left_out, declared(whole, "use.c")) == []

    @pytest.mark.parametrize(
        ("first", "second", "_ours", "_theirs"),
        (IN_OTHER_WORDS | ENUMS).values(),
        ids=IN_OTHER_WORDS | ENUMS,
    )
    def test_nor_of_one_that_says_in_other_words_what_is_defined(
        self, first: CType, second: CType, _ours: str, _theirs: str
    ) -> None:
        """An integer is right C for an enum, whose list may have grown since. And one header may
        give a unit of C++ a class and one of C the number or the structure that it holds:
        ``std::atomic<unsigned>`` has a base class beside an ``atomic_uint``."""
        assert told(first, declared(second, "use.c")) == []
        assert told(second, declared(first, "use.c")) == []

    @pytest.mark.parametrize(
        ("old", "new"),
        [
            (Typedef("boolean", U8), BOOL),
            (
                Struct("status_t", 2, (Member("code", U8, 0), Member("on", BOOL, 8, 1))),
                Struct("status_t", 2, (Member("code", U8, 0), Member("on", U8, 8, 1))),
            ),
        ],
        ids=["AUTOSAR's boolean", "a boolean bitfield"],
    )
    def test_a_boolean_is_the_unsigned_byte_it_is_described_as(
        self, old: CType, new: CType
    ) -> None:
        """DDD's own C beside the code it was described from, whichever of the two defines the
        variable: a ``boolean`` of the description is AUTOSAR's ``unsigned char`` there and C's
        ``bool`` here, and a ``_Bool`` bitfield there a ``uint8`` one here."""
        assert told(old, declared(new, "use.c")) == []
        assert told(new, declared(old, "use.c")) == []

    def test_a_byte_that_is_described_as_a_number_is_no_boolean(self) -> None:
        """A compiler takes what a ``bool`` holds for 0 or 1, so that a 5 may be found neither true
        nor false through one."""
        byte, flag = "an unsigned integer of 1 byte", "a boolean of 1 byte"
        for definition, seen, defined, declares in (
            (U8, BOOL, byte, flag),
            (BOOL, U8, flag, byte),
            (Enum("Gear_e", 1, False, (("PARK", 0), ("DRIVE", 5))), BOOL, byte, flag),
        ):
            assert told(definition, declared(seen, "use.c"), numbers={"V"}) == [
                f"'V' is declared as {declares} by 'use.c', and defined as {defined} by 'def.c'"
            ]
            assert told(definition, declared(seen, "use.c")) == []

    @pytest.mark.parametrize(
        ("place", "holding"),
        [
            ("V", lambda byte: Array(byte, (4,))),
            ("V.on", lambda byte: Struct("One_s", 1, (Member("on", byte, 0),))),
            ("V[0].on", lambda byte: Array(Struct("One_s", 1, (Member("on", byte, 0),)), (2,))),
            (
                "V.cell[0][0].on",
                lambda byte: Struct(
                    "Cells_s",
                    6,
                    (Member("cell", Array(Struct(None, 1, (Member("on", byte, 0),)), (2, 3)), 0),),
                ),
            ),
            (
                "V.on",
                lambda byte: Struct(
                    "Outer_s", 1, (Member(None, Struct(None, 1, (Member("on", byte, 0),)), 0),)
                ),
            ),
        ],
        ids=["an array", "a member", "of an array", "of an array in one", "of an unnamed one"],
    )
    def test_that_goes_by_what_is_described_at_the_place(
        self, place: str, holding: Callable[[CType], CType]
    ) -> None:
        """Written as the a2l names it."""
        definition, seen = holding(U8), declared(holding(BOOL), "use.c")
        assert len(told(definition, seen, numbers={place})) == 1
        assert told(definition, seen, numbers={"W", "W.on", f"{place}.on"}) == []

    def test_a_boolean_is_passed_by_on_the_way_to_a_number(self) -> None:
        def order(byte: CType) -> Struct:
            return Struct("Order_s", 2, (Member("on", byte, 0), Member("level", byte, 8)))

        (message,) = told(order(U8), declared(order(BOOL), "use.c"), numbers={"V.level"})
        assert message.startswith(
            "'V' is declared with 'V.level' as a boolean of 1 byte at byte 1 of its structure by"
        )

    def test_each_variable_of_a_structure_is_held_to_what_is_described_of_it(self) -> None:
        """The members of a pair of structures are walked once, and not past where they differ."""
        old, new = (Struct("Order_s", 1, (Member("on", byte, 0),)) for byte in (BOOL, U8))
        comparison = ExternComparison({"V.on", "W.on"})
        for name in ("V", "W"):
            definition = replace(at(new, "def.c"), name=name)
            assert len(declared_apart(definition, [declared(old, "use.c")], comparison)) == 1

    def test_the_qualifiers_of_the_variable_are_no_part_of_its_type(self) -> None:
        """``extern const`` gives a unit a view that only reads, and is meant."""
        definition = Qualified(U32, volatile=True)
        assert told(definition, declared(Qualified(U32, const=True), "use.c")) == []
        assert told(definition, declared(Qualified(F32, const=True), "use.c")) == [
            self.WRONG.format("'use.c'")
        ]

    def test_nor_are_they_where_the_length_is_left_out_as_well(self) -> None:
        """``extern const uint32_t Table[];``, the header's way to hand out a table to read."""
        view = declared(unsized(Qualified(U32, const=True)), "use.c")
        assert told(Array(U32, (4,)), view) == []

    def test_the_units_one_line_is_compiled_into_are_told_at_once(self) -> None:
        """One header is one mistake to mend, however many units include it."""
        units = [declared(F32, unit, 3) for unit in ("a.c", "b.c")]
        assert told(U32, *units) == [self.WRONG.format("'a.c' and 'b.c'")]
        assert told(U32, *units, declared(F32, "c.c", 3)) == [
            self.WRONG.format("'a.c', 'b.c' and 'c.c'")
        ]

    def test_each_line_is_told_on_its_own_in_the_order_the_units_are_linked(self) -> None:
        found = declared_apart(
            at(U32, "def.c"),
            [
                declared(F32, "a.c", 7, "a.c"),
                declared(F32, "b.c", 3),
                declared(U32, "c.c", 4),
                declared(F32, "d.c", 3),
                declared(F32, "e.c", 5),
            ],
            ExternComparison(),
        )
        assert [[variable.unit for variable in apart.by] for apart in found] == [
            ["a.c"],
            ["b.c", "d.c"],
            ["e.c"],
        ]
        assert [apart.by[0].declared_at for apart in found] == [
            Declared("a.c", 7),
            Declared("old.h", 3),
            Declared("old.h", 5),
        ]

    def test_one_line_that_two_units_are_compiled_with_differently_is_told_twice(self) -> None:
        """As where a macro chooses the type."""
        assert told(U32, declared(F32, "a.c", 3), declared(S32, "b.c", 3)) == [
            self.WRONG.format("'a.c'"),
            "'V' is declared as a signed integer of 4 bytes by 'b.c', and defined as an unsigned "
            "integer of 4 bytes by 'def.c'",
        ]

    def test_one_line_is_one_however_the_directory_of_a_unit_makes_it_spell_the_file(self) -> None:
        """As a make that compiles each directory from within it leaves them."""
        found = declared_apart(
            at(U32, "def.c"),
            [
                declared(F32, "a.c", 3, "../inc/old.h", "/build/a"),
                declared(F32, "b.c", 3, "../../inc/old.h", "/build/b/c"),
            ],
            ExternComparison(),
        )
        assert [apart.message for apart in found] == [self.WRONG.format("'a.c' and 'b.c'")]

    def test_two_files_are_two_however_alike_their_units_spell_them(self) -> None:
        """Each of two directories with a header of its own of one name."""
        assert told(
            U32,
            declared(F32, "a.c", 3, "decl.h", "/build/a"),
            declared(F32, "b.c", 3, "decl.h", "/build/b"),
        ) == [self.WRONG.format("'a.c'"), self.WRONG.format("'b.c'")]

    def test_units_that_state_no_line_are_told_at_once(self) -> None:
        assert told(U32, declared(F32, "a.c"), declared(F32, "b.c")) == [
            self.WRONG.format("'a.c' and 'b.c'")
        ]

    @pytest.mark.parametrize(("more", "rest"), [(0, " and 'e.c'"), (1, ""), (2, "")])
    def test_five_units_are_named_and_the_others_counted(self, more: int, rest: str) -> None:
        units = [declared(F32, f"{unit}.c", 3) for unit in "abcdefg"[: 5 + more]]
        named = "'a.c', 'b.c', 'c.c', 'd.c'" + (rest or ", 'e.c'")
        others = {0: "", 1: " and 1 other", 2: " and 2 others"}[more]
        assert told(U32, *units) == [self.WRONG.format(named + others)]

    def test_where_a_line_is_is_read_of_what_is_told_alone(self) -> None:
        """A line table may be damaged, and is read for a unit whose declaration is wrong."""

        def unread() -> Declared:
            raise AssertionError("the place of a declaration nothing is said of")

        right = Variable("V", "a.c", U32, Deferred(unread), None, DECLARED_ONLY)
        assert told(U32, right, declared(F32, "b.c", 3)) == [self.WRONG.format("'b.c'")]
