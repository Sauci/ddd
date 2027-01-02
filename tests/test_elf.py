"""The reader of ``ddd tool from-elf``: DWARF entries to the C model (with doubles here), and
linked images to it (over the fixture matrix)."""

from __future__ import annotations

import itertools
import json
import re
import struct
import zlib
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import elftools
import pytest
from build_elf_fixtures import UNITS
from elftools.elf.elffile import ELFFile
from elftools.elf.enums import (
    ENUM_ST_INFO_BIND,
    ENUM_ST_INFO_TYPE,
    ENUM_ST_SHNDX,
    ENUM_ST_VISIBILITY,
)

import ddd.elf as ddd_elf
from ddd.cli import EXIT_OK, main
from ddd.diagnostics import DiagnosticBag
from ddd.elf import (
    DECLARED_ONLY,
    DISCARDED,
    DROPPED,
    DW_ATE_FLOAT,
    DW_ATE_SIGNED,
    DW_ATE_SIGNED_CHAR,
    DW_ATE_UNSIGNED,
    DW_ATE_UNSIGNED_CHAR,
    FOLDED,
    NOT_AN_ADDRESS,
    OTHER_SCOPE,
    REMOVED,
    THREAD_LOCAL,
    UNSIZED,
    Array,
    Base,
    CType,
    Declared,
    Deferred,
    ElfReadError,
    Enum,
    FileTable,
    Image,
    Member,
    Qualified,
    Section,
    Struct,
    Typedef,
    Unsupported,
    Variable,
    _guarded,
    _Node,
    _PyelftoolsUnit,
    _require_line_entries_fit,
    _symbol_table,
    _Types,
    _undescribed,
    core_of,
    file_path,
    file_table,
    open_image,
    read_variables,
    size_of,
)
from ddd.elf import (
    _children as walk_children,
)
from ddd.toolbox.from_elf import describe
from ddd.toolbox.mapping import ALIGNMENT_CAPS

_OFFSETS = itertools.count(1)


@dataclass(frozen=True)
class Attr:
    """A double of pyelftools' ``AttributeValue``: the reader reads its value and its form."""

    value: Any
    form: str = "DW_FORM_data1"


@dataclass(eq=False)
class Die:
    """A double of pyelftools' ``DIE``, as :class:`ddd.elf.Entry` asks for one."""

    tag: str | int | None
    attributes: dict[str, Attr] = field(default_factory=dict)
    children: list[Die] = field(default_factory=list)
    references: dict[str, Die] = field(default_factory=dict)
    offset: int = field(default_factory=lambda: next(_OFFSETS))

    def iter_children(self) -> Iterator[Die]:
        return iter(self.children)

    def get_DIE_from_attribute(self, name: str) -> Die:  # noqa: N802 - pyelftools' name
        return self.references[name]


@dataclass
class FakeUnit:
    """A double of a compilation unit: its expressions are already ``(operation, arguments)``
    pairs, and its ``.debug_addr`` and file table are plain mappings."""

    top: Die
    name: str = "unit.c"
    producer: str = "GNU C17 14.2.0"
    files: dict[int, str] = field(default_factory=lambda: {1: "unit.c"})
    addresses: dict[int, int] = field(default_factory=dict)
    directory: str = "/build"
    elsewhere: dict[int, FakeUnit] = field(default_factory=dict)
    """The entries that lie in another unit, by offset, each with the unit that holds it. This
    one cannot walk them, as a pyelftools unit finds no entry outside its own range."""

    def children(self, entry: Die) -> Iterator[Die]:
        assert entry.offset not in self.elsewhere, "the entry lies in another unit"
        return entry.iter_children()

    def holding(self, entry: Die) -> FakeUnit:
        return self.elsewhere.get(entry.offset, self)

    def operations(self, expression: Any) -> list[tuple[str, list[Any]]]:
        return list(expression)

    def indexed_address(self, index: int) -> int:
        return self.addresses[index]

    def file(self, index: int) -> str | None:
        return self.files.get(index)


def die(
    tag: str | int,
    *children: Die,
    of: Die | None = None,
    specification: Die | None = None,
    **attributes: Any,
) -> Die:
    """A DWARF entry: ``of`` is its ``DW_AT_type``, ``specification`` its declaration."""
    made = Die(
        tag,
        {
            name: value if isinstance(value, Attr) else Attr(value)
            for name, value in attributes.items()
        },
        list(children),
    )
    for name, target in (("DW_AT_type", of), ("DW_AT_specification", specification)):
        if target is not None:
            made.attributes[name] = Attr(target.offset, "DW_FORM_ref4")
            made.references[name] = target
    return made


U8 = die(
    "DW_TAG_base_type",
    DW_AT_name=b"unsigned char",
    DW_AT_encoding=DW_ATE_UNSIGNED_CHAR,
    DW_AT_byte_size=1,
)
U8_TYPE = Base("unsigned char", DW_ATE_UNSIGNED_CHAR, 1)
U16_TYPE = Base("unsigned short", DW_ATE_UNSIGNED, 2)
UNKNOWN_LENGTH = Unsupported(UNSIZED, element=U16_TYPE)
"""``uint16_t Table[];``"""
AT = [("DW_OP_addr", [0x100])]
DECLARATION = Attr(True, "DW_FORM_flag_present")
EXTERNAL = Attr(True, "DW_FORM_flag_present")


def variable(
    name: bytes | str = b"v", *, of: Die | None = None, located: bool = True, **attributes: Any
) -> Die:
    attributes["DW_AT_name"] = name
    if located:
        attributes.setdefault("DW_AT_location", Attr(AT, "DW_FORM_exprloc"))
    return die("DW_TAG_variable", of=U8 if of is None else of, **attributes)


def read(*entries: Die, big_endian: bool = False, **unit: Any) -> tuple[Variable, ...]:
    return read_variables(
        [FakeUnit(die("DW_TAG_compile_unit", *entries), **unit)], big_endian=big_endian
    )


def type_of(entry: Die, *, big_endian: bool = False) -> CType:
    (found,) = read(variable(of=entry), big_endian=big_endian)
    return found.type


def subrange(**attributes: Any) -> Die:
    return die("DW_TAG_subrange_type", **attributes)


def enumerator(name: bytes, value: int, form: str = "DW_FORM_data1") -> Die:
    return die("DW_TAG_enumerator", DW_AT_name=name, DW_AT_const_value=Attr(value, form))


def member(name: bytes | None, of: Die, **attributes: Any) -> Die:
    if name is not None:
        attributes["DW_AT_name"] = name
    return die("DW_TAG_member", of=of, **attributes)


class TestTypes:
    def test_a_base_type_is_its_name_encoding_and_size(self) -> None:
        entry = die(
            "DW_TAG_base_type",
            DW_AT_name=b"unsigned int",
            DW_AT_encoding=DW_ATE_UNSIGNED,
            DW_AT_byte_size=4,
        )
        assert type_of(entry) == Base("unsigned int", DW_ATE_UNSIGNED, 4)

    def test_a_typedef_keeps_its_name_over_what_it_stands_for(self) -> None:
        assert type_of(die("DW_TAG_typedef", of=U8, DW_AT_name=b"uint8_t")) == Typedef(
            "uint8_t", U8_TYPE
        )

    def test_const_and_volatile_are_one_qualifier_each(self) -> None:
        entry = die("DW_TAG_const_type", of=die("DW_TAG_volatile_type", of=U8))
        assert type_of(entry) == Qualified(Qualified(U8_TYPE, volatile=True), const=True)

    def test_restrict_is_passed_through(self) -> None:
        assert type_of(die("DW_TAG_restrict_type", of=U8)) == U8_TYPE

    def test_a_qualifier_of_nothing_qualifies_void(self) -> None:
        assert type_of(die("DW_TAG_const_type")) == Qualified(Unsupported("void"), const=True)

    @pytest.mark.parametrize(
        ("tag", "what"),
        [
            ("DW_TAG_pointer_type", "a pointer"),
            ("DW_TAG_union_type", "a union"),
            ("DW_TAG_class_type", "a class"),
            ("DW_TAG_reference_type", "a reference"),
            ("DW_TAG_rvalue_reference_type", "a reference"),
            ("DW_TAG_subroutine_type", "a function"),
            ("DW_TAG_ptr_to_member_type", "a pointer to member"),
            ("DW_TAG_unspecified_type", "an unspecified type"),
        ],
    )
    def test_a_type_ddd_has_no_word_for_is_unsupported_by_name(self, tag: str, what: str) -> None:
        assert type_of(die(tag, of=U8)) == Unsupported(what)

    def test_an_atomic_type_is_unsupported_and_says_what_it_is_of(self) -> None:
        """Which is all a unit of DWARF 4 states of the same type."""
        entry = die("DW_TAG_atomic_type", of=die("DW_TAG_volatile_type", of=U8))
        assert type_of(entry) == Unsupported("an _Atomic type", Qualified(U8_TYPE, volatile=True))

    def test_a_tag_nobody_named_is_unsupported_by_its_number(self) -> None:
        assert type_of(die(0x4109)) == Unsupported("a type DWARF tags 16649")

    def test_an_array_states_its_extents_in_c_order(self) -> None:
        entry = die(
            "DW_TAG_array_type", subrange(DW_AT_upper_bound=1), subrange(DW_AT_count=3), of=U8
        )
        assert type_of(entry) == Array(U8_TYPE, (2, 3))

    def test_a_lower_bound_counts(self) -> None:
        entry = die("DW_TAG_array_type", subrange(DW_AT_lower_bound=1, DW_AT_upper_bound=4), of=U8)
        assert type_of(entry) == Array(U8_TYPE, (4,))

    def test_a_child_that_is_no_subrange_is_passed_over(self) -> None:
        entry = die(
            "DW_TAG_array_type", die("DW_TAG_enumeration_type"), subrange(DW_AT_count=2), of=U8
        )
        assert type_of(entry) == Array(U8_TYPE, (2,))

    @pytest.mark.parametrize(
        "bounds",
        [
            {},
            {"DW_AT_upper_bound": Attr([0x91, 0x00], "DW_FORM_exprloc")},
            {"DW_AT_lower_bound": Attr([0x91, 0x00], "DW_FORM_exprloc"), "DW_AT_upper_bound": 3},
            {"DW_AT_count": 0},
            {"DW_AT_count": -1},
            {"DW_AT_lower_bound": 5, "DW_AT_upper_bound": 3},
        ],
        ids=[
            "flexible",
            "variable length",
            "variable lower bound",
            "zero length",
            "a count below zero",
            "an end before the start",
        ],
    )
    def test_an_array_without_a_fixed_positive_size_is_unsupported_and_says_what_it_is_of(
        self, bounds: dict[str, Any]
    ) -> None:
        """Which is what an ``extern uint8_t Table[];`` states of the table another unit defines."""
        assert type_of(die("DW_TAG_array_type", subrange(**bounds), of=U8)) == Unsupported(
            "an array without a fixed size of at least one element", element=U8_TYPE
        )

    def test_with_further_dimensions_it_is_one_of_arrays(self) -> None:
        """``extern uint8_t Table[][3][4];``: C lets a declaration leave out the first alone."""
        entry = die(
            "DW_TAG_array_type",
            subrange(),
            subrange(DW_AT_upper_bound=2),
            subrange(DW_AT_count=4),
            of=U8,
        )
        assert type_of(entry) == Unsupported(
            "an array without a fixed size of at least one element", element=Array(U8_TYPE, (3, 4))
        )

    def test_an_array_that_leaves_out_another_dimension_says_nothing_of_its_elements(self) -> None:
        entry = die("DW_TAG_array_type", subrange(DW_AT_count=2), subrange(), of=U8)
        assert type_of(entry) == Unsupported(
            "an array without a fixed size of at least one element"
        )

    def test_an_array_without_any_subrange_is_unsupported(self) -> None:
        assert type_of(die("DW_TAG_array_type", of=U8)) == Unsupported(
            "an array without a fixed size of at least one element"
        )

    def test_an_enum_takes_its_sign_from_its_underlying_type(self) -> None:
        signed_char = die(
            "DW_TAG_base_type",
            DW_AT_name=b"signed char",
            DW_AT_encoding=DW_ATE_SIGNED_CHAR,
            DW_AT_byte_size=1,
        )
        entry = die(
            "DW_TAG_enumeration_type",
            enumerator(b"LOW", 0xFE),
            of=die("DW_TAG_typedef", of=signed_char, DW_AT_name=b"int8_t"),
            DW_AT_name=b"Level_e",
            DW_AT_byte_size=1,
        )
        assert type_of(entry) == Enum("Level_e", 1, True, (("LOW", -2),))

    def test_an_underlying_type_that_is_no_base_type_leaves_the_encoding_to_decide(
        self,
    ) -> None:
        entry = die(
            "DW_TAG_enumeration_type",
            enumerator(b"A", 200),
            of=die("DW_TAG_pointer_type"),
            DW_AT_encoding=DW_ATE_UNSIGNED,
            DW_AT_byte_size=1,
        )
        assert type_of(entry) == Enum(None, 1, False, (("A", 200),))

    def test_without_an_underlying_type_the_encoding_decides(self) -> None:
        entry = die(
            "DW_TAG_enumeration_type",
            enumerator(b"A", 0xFF),
            DW_AT_encoding=DW_ATE_SIGNED,
            DW_AT_byte_size=1,
        )
        assert type_of(entry) == Enum(None, 1, True, (("A", -1),))

    def test_with_neither_a_negative_enumerator_makes_an_enum_signed(self) -> None:
        """What strict DWARF 2 leaves to go on: the armv7m-dwarf2 row's Enum_Signed."""
        entry = die(
            "DW_TAG_enumeration_type",
            enumerator(b"NEG", -2, "DW_FORM_sdata"),
            enumerator(b"POS", 3),
            DW_AT_byte_size=4,
        )
        assert type_of(entry) == Enum(None, 4, True, (("NEG", -2), ("POS", 3)))

    def test_with_neither_and_no_negative_enumerator_an_enum_is_unsigned(self) -> None:
        entry = die(
            "DW_TAG_enumeration_type",
            enumerator(b"BIG", 0xFF),
            enumerator(b"NONE", 0, "DW_FORM_sdata"),
            DW_AT_byte_size=1,
        )
        assert type_of(entry) == Enum(None, 1, False, (("BIG", 255), ("NONE", 0)))

    def test_an_enumerator_in_a_form_of_its_own_sign_is_read_as_it_is(self) -> None:
        entry = die(
            "DW_TAG_enumeration_type",
            enumerator(b"WIDE", 255, "DW_FORM_udata"),
            DW_AT_encoding=DW_ATE_SIGNED,
            DW_AT_byte_size=2,
        )
        assert type_of(entry) == Enum(None, 2, True, (("WIDE", 255),))

    @pytest.mark.parametrize(
        ("size", "form", "raw", "expected"),
        [
            (1, "DW_FORM_data1", 0xFF, -1),
            (1, "DW_FORM_data1", 0x80, -128),
            (1, "DW_FORM_data1", 0x7F, 127),
            (2, "DW_FORM_data2", 0xFFFF, -1),
            (2, "DW_FORM_data2", 0x8000, -32768),
            (4, "DW_FORM_data4", 0xFFFF_FFFF, -1),
            (4, "DW_FORM_data4", 0x8000_0000, -(2**31)),
            (8, "DW_FORM_data8", 0xFFFF_FFFF_FFFF_FFFF, -1),
            (8, "DW_FORM_data8", 1 << 63, -(2**63)),
        ],
    )
    def test_an_enumerator_at_the_full_width_of_its_enum_is_sign_extended(
        self, size: int, form: str, raw: int, expected: int
    ) -> None:
        """A constant as wide as its enum cannot hold a value above the signed maximum, so its top
        bit says negative - all ones is -1, the top bit alone the minimum."""
        entry = die(
            "DW_TAG_enumeration_type",
            enumerator(b"EDGE", raw, form),
            DW_AT_encoding=DW_ATE_SIGNED,
            DW_AT_byte_size=size,
        )
        assert type_of(entry) == Enum(None, size, True, (("EDGE", expected),))

    @pytest.mark.parametrize(
        ("size", "form", "raw"),
        [
            (4, "DW_FORM_data1", 0xFF),
            (4, "DW_FORM_data1", 200),
            (4, "DW_FORM_data1", 128),
            (4, "DW_FORM_data2", 40000),
            (4, "DW_FORM_data2", 32768),
            (4, "DW_FORM_data2", 0xFFFF),
            (8, "DW_FORM_data4", 2**31),
            (8, "DW_FORM_data4", 0xFFFF_FFFF),
            (2, "DW_FORM_data1", 0xFF),
            (4, "DW_FORM_data8", 0xFFFF_FFFF_FFFF_FFFF),
        ],
    )
    def test_an_enumerator_below_the_full_width_of_its_enum_is_zero_extended(
        self, size: int, form: str, raw: int
    ) -> None:
        """A negative enumerator is ``DW_FORM_sdata`` in gcc's output and a positive one is the
        ``DW_FORM_dataN`` that holds it, so a ``dataN`` not as wide as its enum is positive,
        whatever the enum's sign: 200 is not -56 and 40000 is not -25536."""
        entry = die(
            "DW_TAG_enumeration_type",
            enumerator(b"EDGE", raw, form),
            DW_AT_encoding=DW_ATE_SIGNED,
            DW_AT_byte_size=size,
        )
        assert type_of(entry) == Enum(None, size, True, (("EDGE", raw),))

    def test_an_enum_declared_but_never_defined_is_unsupported(self) -> None:
        entry = die("DW_TAG_enumeration_type", DW_AT_declaration=DECLARATION)
        assert type_of(entry) == Unsupported("an enum declared but never defined")

    def test_an_enum_knows_where_it_is_declared(self) -> None:
        entry = die(
            "DW_TAG_enumeration_type",
            enumerator(b"A", 1),
            DW_AT_byte_size=4,
            DW_AT_decl_file=1,
            DW_AT_decl_line=7,
        )
        assert type_of(entry) == Enum(None, 4, False, (("A", 1),), Declared("unit.c", 7))

    def test_a_child_that_is_no_enumerator_is_passed_over(self) -> None:
        entry = die(
            "DW_TAG_enumeration_type",
            die("DW_TAG_subprogram"),
            enumerator(b"A", 1),
            DW_AT_byte_size=1,
        )
        assert type_of(entry) == Enum(None, 1, False, (("A", 1),))

    def test_a_structure_lists_its_members_where_they_start(self) -> None:
        entry = die(
            "DW_TAG_structure_type",
            member(b"a", U8, DW_AT_data_member_location=0),
            member(b"b", U8, DW_AT_data_member_location=1),
            DW_AT_name=b"Pair_s",
            DW_AT_byte_size=2,
        )
        assert type_of(entry) == Struct(
            "Pair_s", 2, (Member("a", U8_TYPE, 0), Member("b", U8_TYPE, 8))
        )

    def test_a_member_offset_given_as_an_expression_is_read(self) -> None:
        """DW_OP_plus_uconst 300, its operand two bytes of ULEB128, as DWARF 2 spells it."""
        entry = die(
            "DW_TAG_structure_type",
            member(
                b"far", U8, DW_AT_data_member_location=Attr([0x23, 0xAC, 0x02], "DW_FORM_block1")
            ),
            DW_AT_byte_size=301,
        )
        assert type_of(entry) == Struct(None, 301, (Member("far", U8_TYPE, 2400),))

    def test_a_member_offset_given_as_another_expression_is_unknown(self) -> None:
        entry = die(
            "DW_TAG_structure_type",
            member(b"odd", U8, DW_AT_data_member_location=Attr([0x10, 0x01], "DW_FORM_block1")),
            DW_AT_byte_size=1,
        )
        assert type_of(entry) == Struct(None, 1, (Member("odd", U8_TYPE, None),))

    def test_an_operand_cut_short_is_read_as_far_as_it_goes(self) -> None:
        """0x81 announces a second byte that never comes: the loop runs out of data rather
        than reaching a last byte, which is the one arc of it the other tests do not take."""
        entry = die(
            "DW_TAG_structure_type",
            member(b"cut", U8, DW_AT_data_member_location=Attr([0x23, 0x81], "DW_FORM_block1")),
            DW_AT_byte_size=2,
        )
        assert type_of(entry) == Struct(None, 2, (Member("cut", U8_TYPE, 8),))

    def test_a_member_without_an_offset_starts_the_structure(self) -> None:
        entry = die("DW_TAG_structure_type", member(b"only", U8), DW_AT_byte_size=1)
        assert type_of(entry) == Struct(None, 1, (Member("only", U8_TYPE, 0),))

    def test_dwarf_4_and_later_may_state_a_bitfield_s_offset_outright(self) -> None:
        entry = die(
            "DW_TAG_structure_type",
            member(b"b", U8, DW_AT_bit_size=2, DW_AT_data_bit_offset=5),
            DW_AT_byte_size=1,
        )
        assert type_of(entry) == Struct(None, 1, (Member("b", U8_TYPE, 5, 2),))

    @pytest.mark.parametrize(("big_endian", "bit_offset"), [(False, 1), (True, 5)])
    def test_older_dwarf_counts_a_bitfield_from_its_unit_s_most_significant_bit(
        self, big_endian: bool, bit_offset: int
    ) -> None:
        """``b`` of ``uint8_t a:2; uint8_t :3; uint8_t b:2`` starts at bit 5 on every target.
        gcc states it as DW_AT_bit_offset 1 in a one byte unit on a little endian one
        (measured, gcc 15 at DWARF 2), counting from the unit's most significant bit, which is
        its last; and as 5 on a big endian one, where that bit is the unit's first."""
        entry = die(
            "DW_TAG_structure_type",
            member(
                b"b",
                U8,
                DW_AT_bit_size=2,
                DW_AT_bit_offset=bit_offset,
                DW_AT_byte_size=1,
                DW_AT_data_member_location=0,
            ),
            DW_AT_byte_size=1,
        )
        assert type_of(entry, big_endian=big_endian) == Struct(
            None, 1, (Member("b", U8_TYPE, 5, 2),)
        )

    def test_a_bitfield_without_a_unit_size_takes_its_type_s(self) -> None:
        u16 = die(
            "DW_TAG_base_type",
            DW_AT_name=b"short unsigned int",
            DW_AT_encoding=DW_ATE_UNSIGNED,
            DW_AT_byte_size=2,
        )
        entry = die(
            "DW_TAG_structure_type",
            member(b"c", u16, DW_AT_bit_size=9, DW_AT_bit_offset=0, DW_AT_data_member_location=0),
            DW_AT_byte_size=2,
        )
        assert type_of(entry) == Struct(
            None, 2, (Member("c", Base("short unsigned int", DW_ATE_UNSIGNED, 2), 7, 9),)
        )

    def test_a_bit_offset_without_a_width_leaves_the_byte_offset(self) -> None:
        entry = die(
            "DW_TAG_structure_type",
            member(b"x", U8, DW_AT_bit_offset=3, DW_AT_data_member_location=2),
            DW_AT_byte_size=3,
        )
        assert type_of(entry) == Struct(None, 3, (Member("x", U8_TYPE, 16),))

    def test_a_member_without_a_name_is_kept_anonymous(self) -> None:
        entry = die(
            "DW_TAG_structure_type",
            member(None, U8, DW_AT_data_member_location=0),
            DW_AT_byte_size=1,
        )
        assert type_of(entry) == Struct(None, 1, (Member(None, U8_TYPE, 0),))

    def test_alignment_is_kept_where_dwarf_states_it(self) -> None:
        entry = die(
            "DW_TAG_structure_type",
            member(b"x", U8, DW_AT_data_member_location=0, DW_AT_alignment=8),
            DW_AT_byte_size=8,
            DW_AT_alignment=8,
        )
        assert type_of(entry) == Struct(
            None, 8, (Member("x", U8_TYPE, 0, alignment=8),), alignment=8
        )

    def test_a_child_that_is_no_member_is_passed_over(self) -> None:
        entry = die(
            "DW_TAG_structure_type",
            die("DW_TAG_subprogram"),
            member(b"x", U8, DW_AT_data_member_location=0),
            DW_AT_byte_size=1,
        )
        assert type_of(entry) == Struct(None, 1, (Member("x", U8_TYPE, 0),))

    def test_a_structure_declared_but_never_defined_is_unsupported(self) -> None:
        entry = die("DW_TAG_structure_type", DW_AT_declaration=DECLARATION)
        assert type_of(entry) == Unsupported("a structure declared but never defined")

    def test_a_structure_and_its_members_know_where_they_are_declared(self) -> None:
        entry = die(
            "DW_TAG_structure_type",
            member(b"x", U8, DW_AT_data_member_location=0, DW_AT_decl_file=1, DW_AT_decl_line=4),
            DW_AT_byte_size=1,
            DW_AT_decl_file=1,
            DW_AT_decl_line=3,
        )
        assert type_of(entry) == Struct(
            None,
            1,
            (Member("x", U8_TYPE, 0, declared_at=Declared("unit.c", 4)),),
            declared_at=Declared("unit.c", 3),
        )

    def test_a_type_reached_twice_is_built_once(self) -> None:
        shared = die(
            "DW_TAG_structure_type",
            member(b"x", U8, DW_AT_data_member_location=0),
            DW_AT_byte_size=1,
        )
        first, second = read(variable(b"a", of=shared), variable(b"b", of=shared))
        assert first.type is second.type


class TestTypesOfAnotherUnit:
    """A type two units use, which clang's link-time optimisation writes in one of them: the other
    refers to it there, and its children and its file are for the unit that holds it to read."""

    HEADER = "types.h"

    def read(self, entry: Die, *others: Die) -> Variable:
        """The variable ``v`` of ``entry``, a type that lies in another unit with ``others``."""
        first = FakeUnit(die("DW_TAG_compile_unit"), "first.c", files={7: self.HEADER})
        second = FakeUnit(
            die("DW_TAG_compile_unit", variable(of=entry, DW_AT_decl_file=1, DW_AT_decl_line=2)),
            "second.c",
            files={1: "second.c", 7: "another.h"},
            elsewhere={found.offset: first for found in (entry, *others)},
        )
        (found,) = read_variables([first, second], big_endian=False)
        return found

    def test_an_array_takes_its_extents_from_the_unit_that_holds_it(self) -> None:
        entry = die("DW_TAG_array_type", subrange(DW_AT_count=2), of=U8)
        assert self.read(entry).type == Array(U8_TYPE, (2,))

    def test_an_enum_takes_its_enumerators_and_its_file_from_the_unit_that_holds_it(self) -> None:
        entry = die(
            "DW_TAG_enumeration_type",
            enumerator(b"ON", 1),
            DW_AT_name=b"Mode_e",
            DW_AT_encoding=DW_ATE_UNSIGNED,
            DW_AT_byte_size=1,
            DW_AT_decl_file=7,
            DW_AT_decl_line=3,
        )
        found = self.read(entry)
        assert found.type == Enum(
            "Mode_e", 1, False, (("ON", 1),), declared_at=Declared(self.HEADER, 3)
        )
        assert found.declared_at == Declared("second.c", 2)

    def test_what_a_structure_holds_is_read_through_the_unit_that_holds_it(self) -> None:
        pair = die("DW_TAG_array_type", subrange(DW_AT_count=2), of=U8)
        entry = die(
            "DW_TAG_structure_type",
            member(b"raw", pair, DW_AT_decl_file=7, DW_AT_decl_line=5),
            DW_AT_byte_size=2,
            DW_AT_decl_file=7,
            DW_AT_decl_line=4,
        )
        raw = Member("raw", Array(U8_TYPE, (2,)), 0, declared_at=Declared(self.HEADER, 5))
        assert self.read(entry, pair).type == Struct(
            None, 2, (raw,), declared_at=Declared(self.HEADER, 4)
        )

    def test_a_typedef_s_own_type_may_lie_in_another_unit_again(self) -> None:
        pair = die("DW_TAG_array_type", subrange(DW_AT_count=2), of=U8)
        assert self.read(die("DW_TAG_typedef", of=pair, DW_AT_name=b"Pair_t"), pair).type == (
            Typedef("Pair_t", Array(U8_TYPE, (2,)))
        )

    def test_a_declaration_of_another_unit_names_a_file_of_that_unit(self) -> None:
        """The declaration a definition completes, where the definition states the line alone."""
        declaration = variable(located=False, DW_AT_declaration=DECLARATION, DW_AT_decl_file=7)
        first = FakeUnit(
            die("DW_TAG_compile_unit"), "first.c", files={7: self.HEADER}, directory="/first"
        )
        definition = die("DW_TAG_variable", specification=declaration, DW_AT_decl_line=9)
        second = FakeUnit(
            die("DW_TAG_compile_unit", definition),
            files={7: "another.h"},
            directory="/second",
            elsewhere={declaration.offset: first},
        )
        (found,) = read_variables([first, second], big_endian=False)
        assert found.declared_at == Declared(self.HEADER, 9)
        assert found.declared_at.place == (f"/first/{self.HEADER}", 9)


class TestDeclared:
    """The line a unit names, which another unit may name by another path."""

    @pytest.mark.parametrize(
        ("path", "directory", "file"),
        [
            ("old.h", "/build", "/build/old.h"),
            ("./old.h", "/build", "/build/old.h"),
            ("../inc/old.h", "/build/a", "/build/inc/old.h"),
            ("../../inc/old.h", "/build/a/b", "/build/inc/old.h"),
            ("/inc/old.h", "/build", "/inc/old.h"),
            ("/build/a/../old.h", "", "/build/old.h"),
            ("../inc/old.h", "C:\\build\\a", "C:/build/inc/old.h"),
            ("D:/inc/old.h", "C:/build", "D:/inc/old.h"),
            ("../old.h", "./a", "old.h"),
            ("old.h", ".", "old.h"),
            ("old.h", "", "old.h"),
        ],
    )
    def test_its_place_is_the_file_from_the_directory_of_the_unit(
        self, path: str, directory: str, file: str
    ) -> None:
        assert Declared(path, 3, directory).place == (file, 3)

    def test_the_directory_is_no_part_of_what_it_is_compared_by(self) -> None:
        """What a finding shows is the path the image recorded."""
        assert Declared("old.h", 3, "/build") == Declared("old.h", 3)


class TestVariables:
    def test_a_variable_has_its_name_unit_type_declaration_and_address(self) -> None:
        (found,) = read(
            variable(b"Gain", DW_AT_decl_file=1, DW_AT_decl_line=12, DW_AT_external=EXTERNAL)
        )
        assert found == Variable("Gain", "unit.c", U8_TYPE, Declared("unit.c", 12), 0x100)

    def test_an_indexed_address_is_resolved_through_the_unit(self) -> None:
        location = Attr([("DW_OP_addrx", [3])], "DW_FORM_exprloc")
        (found,) = read(variable(DW_AT_location=location), addresses={3: 0x2000})
        assert found.address == 0x2000

    @pytest.mark.parametrize("operation", ["DW_OP_form_tls_address", "DW_OP_GNU_push_tls_address"])
    def test_a_thread_local_variable_has_no_address(self, operation: str) -> None:
        location = Attr([("DW_OP_const8u", [0]), (operation, [])], "DW_FORM_exprloc")
        (found,) = read(variable(DW_AT_location=location))
        assert (found.address, found.missing) == (None, THREAD_LOCAL)

    @pytest.mark.parametrize(
        "location",
        [
            Attr(0x40, "DW_FORM_sec_offset"),
            Attr([("DW_OP_fbreg", [-8])], "DW_FORM_exprloc"),
            Attr([], "DW_FORM_exprloc"),
            Attr([("DW_OP_addr", [0x100]), ("DW_OP_piece", [1])], "DW_FORM_exprloc"),
            Attr(
                [("DW_OP_addr", [0x100]), ("DW_OP_plus_uconst", [4]), ("DW_OP_piece", [1])],
                "DW_FORM_exprloc",
            ),
            Attr(
                [("DW_OP_addr", [0x100]), ("DW_OP_deref", []), ("DW_OP_plus_uconst", [4])],
                "DW_FORM_exprloc",
            ),
            Attr([("DW_OP_plus_uconst", [4])], "DW_FORM_exprloc"),
        ],
        ids=[
            "location list",
            "frame relative",
            "empty",
            "a piece of the variable",
            "a piece in a block",
            "behind a pointer",
            "an offset from nothing",
        ],
    )
    def test_a_location_that_is_not_one_address_is_no_address(self, location: Attr) -> None:
        (found,) = read(variable(DW_AT_location=location))
        assert (found.address, found.missing) == (None, NOT_AN_ADDRESS)

    @pytest.mark.parametrize(
        "block", [("DW_OP_addr", [0x100]), ("DW_OP_addrx", [7])], ids=["stated", "indexed"]
    )
    def test_a_variable_in_a_block_is_at_the_block_s_address_and_its_offset(
        self, block: tuple[str, list[int]]
    ) -> None:
        """How clang states a variable it put into a block with others (-Oz and -O3 on arm)."""
        location = Attr([block, ("DW_OP_plus_uconst", [4])], "DW_FORM_exprloc")
        (found,) = read(variable(DW_AT_location=location), addresses={7: 0x100})
        assert (found.address, found.missing) == (0x104, "")

    @pytest.mark.parametrize("address", [0, 0xFFFF_FFFF])
    @pytest.mark.parametrize(
        "objects",
        [set(), {("Gone", 0)}, {("Gone", 0xFFFF_FFFF)}, {("Vectors", 4)}],
        ids=["no symbol", "its name at 0", "its name at all ones", "another name there"],
    )
    def test_a_variable_of_a_block_the_linker_discarded_was_discarded_with_it(
        self, address: int, objects: set[tuple[str, int]]
    ) -> None:
        """The linker resolves the block's address, so it is that one which says so: the second
        variable of a discarded block lies at 4, where nothing else tells it from a kept one."""
        location = Attr([("DW_OP_addr", [address]), ("DW_OP_plus_uconst", [4])], "DW_FORM_exprloc")
        (found,) = read_variables(
            [FakeUnit(die("DW_TAG_compile_unit", variable(b"Gone", DW_AT_location=location)))],
            big_endian=False,
            objects=frozenset(objects),
        )
        assert (found.address, found.missing) == (None, DISCARDED)

    def test_a_variable_of_a_block_really_at_0_is_where_its_symbol_says(self) -> None:
        location = Attr([("DW_OP_addr", [0]), ("DW_OP_plus_uconst", [4])], "DW_FORM_exprloc")
        (found,) = read_variables(
            [FakeUnit(die("DW_TAG_compile_unit", variable(b"Second", DW_AT_location=location)))],
            big_endian=False,
            objects=frozenset({("Second", 4)}),
        )
        assert (found.address, found.missing) == (4, "")

    @pytest.mark.parametrize(
        ("address", "size"), [(0, 4), (0, 8), (0xFFFF_FFFF, 4), (0xFFFF_FFFF_FFFF_FFFF, 8)]
    )
    def test_a_variable_at_the_address_a_linker_gives_what_it_discarded_was_discarded(
        self, address: int, size: int
    ) -> None:
        """GNU ld resolves a discarded variable's DW_OP_addr to 0 and keeps its entry; lld
        writes 0 too (measured, lld 19), or all ones at the image's address size."""
        location = Attr([("DW_OP_addr", [address])], "DW_FORM_exprloc")
        (found,) = read_variables(
            [FakeUnit(die("DW_TAG_compile_unit", variable(b"Gone", DW_AT_location=location)))],
            big_endian=False,
            address_size=size,
        )
        assert (found.address, found.missing) == (None, DISCARDED)

    def test_an_indexed_address_the_linker_discarded_was_discarded_too(self) -> None:
        """clang at DWARF 5 reaches the address through .debug_addr, where lld writes 0."""
        location = Attr([("DW_OP_addrx", [1])], "DW_FORM_exprloc")
        (found,) = read(variable(b"Gone", DW_AT_location=location), addresses={1: 0})
        assert (found.address, found.missing) == (None, DISCARDED)

    def test_all_ones_is_an_address_where_the_image_s_addresses_are_wider(self) -> None:
        location = Attr([("DW_OP_addr", [0xFFFF_FFFF])], "DW_FORM_exprloc")
        (found,) = read_variables(
            [FakeUnit(die("DW_TAG_compile_unit", variable(b"High", DW_AT_location=location)))],
            big_endian=False,
            address_size=8,
        )
        assert (found.address, found.missing) == (0xFFFF_FFFF, "")

    def test_a_symbol_of_its_name_at_that_address_is_a_variable_really_there(self) -> None:
        """A microcontroller's flash starts at 0, and so may its first variable."""
        location = Attr([("DW_OP_addr", [0])], "DW_FORM_exprloc")
        (found,) = read_variables(
            [FakeUnit(die("DW_TAG_compile_unit", variable(b"Vectors", DW_AT_location=location)))],
            big_endian=False,
            objects=frozenset({("Vectors", 0)}),
        )
        assert (found.address, found.missing) == (0, "")

    @pytest.mark.parametrize(
        "objects",
        [frozenset({("Gone", 0x100)}), frozenset({("Vectors", 0)})],
        ids=["its name elsewhere", "another name there"],
    )
    def test_a_symbol_of_another_name_or_at_another_address_keeps_nothing(
        self, objects: frozenset[tuple[str, int]]
    ) -> None:
        location = Attr([("DW_OP_addr", [0])], "DW_FORM_exprloc")
        (found,) = read_variables(
            [FakeUnit(die("DW_TAG_compile_unit", variable(b"Gone", DW_AT_location=location)))],
            big_endian=False,
            objects=objects,
        )
        assert (found.address, found.missing) == (None, DISCARDED)

    def test_a_variable_the_compiler_folded_has_no_address(self) -> None:
        (found,) = read(variable(located=False, DW_AT_const_value=7))
        assert (found.address, found.missing) == (None, FOLDED)

    def test_a_variable_without_location_or_value_was_removed(self) -> None:
        (found,) = read(variable(located=False))
        assert (found.address, found.missing) == (None, REMOVED)

    @pytest.mark.parametrize("producer", ["clang version 19.1.7", ""])
    def test_a_global_without_one_was_dropped_by_link_time_optimisation(
        self, producer: str
    ) -> None:
        """A compiler that sees one unit keeps every global, which another unit may name."""
        entry = variable(located=False, DW_AT_external=EXTERNAL)
        (found,) = read(entry, producer=producer)
        assert (found.address, found.missing) == (None, DROPPED)

    def test_in_a_unit_of_gcc_s_the_compiler_removed_it(self) -> None:
        """``-fwhole-program`` makes the globals of a unit its own; the link-time optimisation of
        gcc is not read."""
        entry = variable(located=False, DW_AT_external=EXTERNAL)
        (found,) = read(entry, producer="GNU C17 14.2.0 -O2 -fwhole-program")
        assert (found.address, found.missing) == (None, REMOVED)

    def test_a_static_was_removed_by_its_compiler_whichever_that_is(self) -> None:
        (found,) = read(variable(located=False), producer="clang version 19.1.7")
        assert (found.address, found.missing) == (None, REMOVED)

    def test_a_variable_without_a_location_the_symbol_table_calls_thread_local_is(self) -> None:
        """What aarch64's DWARF leaves for a thread-local variable: no location at all."""
        units = [FakeUnit(die("DW_TAG_compile_unit", variable(b"Counter", located=False)))]
        (found,) = read_variables(units, big_endian=False, thread_local=frozenset({"Counter"}))
        assert (found.address, found.missing) == (None, THREAD_LOCAL)

    def test_a_declaration_is_dropped_where_something_defines_its_name(self) -> None:
        declared = variable(b"Elsewhere", located=False, DW_AT_declaration=DECLARATION)
        (found,) = read(declared, variable(b"Elsewhere"))
        assert found.address == 0x100

    def test_a_declaration_is_kept_where_nothing_defines_its_name(self) -> None:
        (found,) = read(variable(b"Nowhere", located=False, DW_AT_declaration=DECLARATION))
        assert (found.address, found.missing) == (None, DECLARED_ONLY)

    def test_the_declarations_of_other_units_are_handed_to_a_caller_who_asks(self) -> None:
        """What a consumer's header says of a variable another unit defines: each unit's own
        declaration, with the name defined, and neither the defining unit's own header's nor
        that of a name nobody defines."""

        def declared(name: bytes) -> Die:
            return variable(name, located=False, DW_AT_declaration=DECLARATION)

        units = [
            FakeUnit(
                die(
                    "DW_TAG_compile_unit",
                    declared(b"Shared"),
                    variable(b"Shared", DW_AT_external=EXTERNAL),
                ),
                "def.c",
            ),
            FakeUnit(die("DW_TAG_compile_unit", declared(b"Shared"), declared(b"Nowhere")), "a.c"),
            FakeUnit(die("DW_TAG_compile_unit", declared(b"Shared")), "b.c"),
        ]
        found: list[Variable] = []
        read_variables(units, big_endian=False, declarations=found)
        assert [(entry.name, entry.unit, entry.missing) for entry in found] == [
            ("Shared", "a.c", DECLARED_ONLY),
            ("Shared", "b.c", DECLARED_ONLY),
        ]

    def test_two_units_of_one_name_are_two(self) -> None:
        """``config.c`` of two directories, each compiled in its own: what one defines the other
        declares, and the unit's name says nothing of which is which."""
        declared = variable(b"Shared", located=False, DW_AT_declaration=DECLARATION)
        defined = variable(b"Shared", DW_AT_external=EXTERNAL)
        units = [
            FakeUnit(die("DW_TAG_compile_unit", defined), "config.c"),
            FakeUnit(die("DW_TAG_compile_unit", declared), "config.c"),
        ]
        found: list[Variable] = []
        read_variables(units, big_endian=False, declarations=found)
        assert [(entry.name, entry.unit, entry.missing) for entry in found] == [
            ("Shared", "config.c", DECLARED_ONLY)
        ]

    def test_a_variable_of_a_namespace_declares_none_of_its_short_name(self) -> None:
        """``float Scope::Shared;``, which completes a declaration inside the namespace, beside the
        ``Shared`` of a unit in C: it is no declaration of that one, and the unit of C++ does not
        define that one with it, so an ``extern`` of that one in the unit is handed out."""
        inside = variable(b"Shared", located=False, DW_AT_declaration=DECLARATION)
        scoped = die(
            "DW_TAG_variable", specification=inside, DW_AT_location=Attr(AT, "DW_FORM_exprloc")
        )
        outside = variable(b"Shared", located=False, DW_AT_declaration=DECLARATION)
        defined = variable(b"Shared", DW_AT_external=EXTERNAL)

        def of_other_units(*entries: Die) -> list[str]:
            units = [
                FakeUnit(die("DW_TAG_compile_unit", defined), "def.c"),
                FakeUnit(die("DW_TAG_compile_unit", *entries), "scope.cc"),
            ]
            found: list[Variable] = []
            read_variables(units, big_endian=False, declarations=found)
            return [entry.missing for entry in found]

        assert of_other_units(scoped) == []
        assert of_other_units(scoped, outside) == [DECLARED_ONLY]

    @pytest.mark.parametrize("attribute", ["DW_AT_linkage_name", "DW_AT_MIPS_linkage_name"])
    @pytest.mark.parametrize(("symbol", "listed"), [(b"Raw_Shared", []), (b"Shared", ["Shared"])])
    def test_a_declaration_of_another_symbol_is_none_of_the_variable_of_its_name(
        self, attribute: str, symbol: bytes, listed: list[str]
    ) -> None:
        """``extern float Shared __asm__("Raw_Shared");`` names a variable of its own, which has
        nothing but its name in C in common with the ``Shared`` another unit defines. gcc states
        the symbol by the second attribute below DWARF 4 (measured)."""
        entry = variable(
            b"Shared", located=False, DW_AT_declaration=DECLARATION, **{attribute: symbol}
        )
        defined = variable(b"Shared", DW_AT_external=EXTERNAL)
        units = [
            FakeUnit(die("DW_TAG_compile_unit", defined), "def.c"),
            FakeUnit(die("DW_TAG_compile_unit", entry), "use.c"),
        ]
        found: list[Variable] = []
        read_variables(units, big_endian=False, declarations=found)
        assert [entry.name for entry in found] == listed

    def test_a_name_declared_by_two_units_is_kept_once(self) -> None:
        units = [
            FakeUnit(
                die(
                    "DW_TAG_compile_unit",
                    variable(b"Nowhere", located=False, DW_AT_declaration=DECLARATION),
                )
            )
            for _ in range(2)
        ]
        assert len(read_variables(units, big_endian=False)) == 1

    def test_a_definition_completing_a_declaration_takes_its_name_type_and_file_from_it(
        self,
    ) -> None:
        declaration = variable(
            b"Spec",
            located=False,
            DW_AT_declaration=DECLARATION,
            DW_AT_external=EXTERNAL,
            DW_AT_decl_file=1,
            DW_AT_decl_line=4,
        )
        definition = die(
            "DW_TAG_variable",
            specification=declaration,
            DW_AT_decl_line=5,
            DW_AT_location=Attr(AT, "DW_FORM_exprloc"),
        )
        (found,) = read(declaration, definition)
        assert found == Variable("Spec", "unit.c", U8_TYPE, Declared("unit.c", 5), 0x100)

    def test_a_definition_completing_an_array_of_no_size_takes_its_own_type(self) -> None:
        """``extern const uint16_t Cal_Curve[];`` then ``const uint16_t Cal_Curve[4] = ...``:
        gcc 15.2 states the completed type on the definition, beside DW_AT_specification, and
        the declaration's array has no extent (measured)."""
        declaration = variable(
            b"Curve",
            of=die("DW_TAG_array_type", subrange(), of=U8),
            located=False,
            DW_AT_declaration=DECLARATION,
        )
        definition = die(
            "DW_TAG_variable",
            specification=declaration,
            of=die("DW_TAG_array_type", subrange(DW_AT_upper_bound=3), of=U8),
            DW_AT_location=Attr(AT, "DW_FORM_exprloc"),
        )
        (found,) = read(declaration, definition)
        assert (found.name, found.type) == ("Curve", Array(U8_TYPE, (4,)))

    def test_an_entry_without_a_name_is_passed_over(self) -> None:
        assert read(die("DW_TAG_variable", of=U8, DW_AT_location=Attr(AT, "DW_FORM_exprloc"))) == ()

    def test_only_the_top_of_a_unit_is_read(self) -> None:
        assert read(die("DW_TAG_subprogram", variable(b"Local"), DW_AT_name=b"f")) == ()

    def test_a_variable_without_a_type_is_void(self) -> None:
        (found,) = read(
            die("DW_TAG_variable", DW_AT_name=b"v", DW_AT_location=Attr(AT, "DW_FORM_exprloc"))
        )
        assert found.type == Unsupported("void")

    def test_a_declaration_the_file_table_does_not_hold_is_none(self) -> None:
        (found,) = read(variable(DW_AT_decl_file=9, DW_AT_decl_line=3))
        assert found.declared_at is None

    def test_a_declaration_without_a_line_is_none(self) -> None:
        (found,) = read(variable(DW_AT_decl_file=1))
        assert found.declared_at is None

    def test_a_name_may_arrive_as_text(self) -> None:
        (found,) = read(variable("Text"))
        assert found.name == "Text"


class TestWhichVariableADeclarationMeans:
    """A linker gives every unit that declares a name the one global of it. A tool that makes the
    symbols of a module local before it is linked leaves the module's units the module's own, and
    nothing in the image says which of the two a unit was given. So a declaration is handed out
    where the units define the name as one global."""

    THERE = Attr([("DW_OP_addr", [0x104])], "DW_FORM_exprloc")

    def stated(self, **attributes: Any) -> Die:
        return variable(b"Gain", DW_AT_external=EXTERNAL, **attributes)

    def handed(self, *defined: Die, producer: str = "GNU C17 14.2.0") -> list[str]:
        """The units whose declaration of ``Gain`` is handed out, each of ``defined`` being in a
        unit of its own."""
        declared = self.stated(located=False, DW_AT_declaration=DECLARATION)
        units = [
            FakeUnit(die("DW_TAG_compile_unit", entry), unit, producer)
            for entry, unit in ((declared, "use.c"), *zip(defined, ("a.c", "b.c"), strict=False))
        ]
        found: list[Variable] = []
        read_variables(units, big_endian=False, declarations=found)
        return [entry.unit for entry in found]

    def test_the_one_global_of_the_name(self) -> None:
        assert self.handed(self.stated()) == ["use.c"]

    def test_the_one_that_two_units_describe(self) -> None:
        """As ``-fcommon`` makes one of the tentative definitions of several."""
        assert self.handed(self.stated(), self.stated()) == ["use.c"]

    @pytest.mark.parametrize(
        ("producer", "value"),
        [
            ("clang version 19.1.7", {}),
            ("GNU C17 14.2.0 -O2", {}),
            ("GNU C17 14.2.0 -O2 -fwhole-program", {"DW_AT_const_value": 3}),
        ],
        ids=["dropped for this one", "a weak alias", "folded into its value"],
    )
    def test_the_one_beside_what_a_compiler_left_out_of_its_unit(
        self, producer: str, value: dict[str, int]
    ) -> None:
        """No other unit was given that one. gcc describes an alias as a variable without a
        location, and a strong definition elsewhere takes the place of a weak one (measured)."""
        left_out = self.stated(located=False, **value)
        for entries in ((self.stated(), left_out), (left_out, self.stated())):
            assert self.handed(*entries, producer=producer) == ["use.c"]

    def test_not_a_static(self) -> None:
        assert self.handed(variable(b"Gain")) == []
        assert self.handed(variable(b"Gain"), self.stated(DW_AT_location=self.THERE)) == ["use.c"]

    def test_neither_of_two_globals(self) -> None:
        assert self.handed(self.stated(), self.stated(DW_AT_location=self.THERE)) == []

    @pytest.mark.parametrize(
        "location",
        [
            Attr([("DW_OP_addr", [0])], "DW_FORM_exprloc"),
            Attr([("DW_OP_const4u", [0]), ("DW_OP_form_tls_address", [])], "DW_FORM_exprloc"),
            Attr(0x40, "DW_FORM_sec_offset"),
        ],
        ids=["discarded by the linker", "of each thread", "of no fixed address"],
    )
    def test_nor_the_one_at_an_address_where_the_other_has_none(self, location: Attr) -> None:
        """What nothing of a module uses, the linker drops, and a declaration of it is still
        there."""
        assert self.handed(self.stated(), self.stated(DW_AT_location=location)) == []

    def test_nor_one_that_no_unit_defines(self) -> None:
        assert self.handed() == []


class TestAnotherVariableOfTheName:
    """``Image.may_be_of_another``: a unit's ``extern`` where the image has a symbol of the name
    that no unit describes, its variable being defined without ``-g`` or in assembly. It says
    nothing of the type of that one but the size."""

    LOG = Struct("Log_s", 4, (Member("count", U16_TYPE, 0), Member("held", UNKNOWN_LENGTH, 32)))

    def may(self, ctype: CType | Deferred[CType], *sizes: int, name: str = "Gain") -> bool:
        """Whether a declaration of ``Gain`` as ``ctype`` may be of another variable, where the
        image has undescribed symbols of ``name``, each of one of ``sizes``."""
        undescribed = {name: frozenset(sizes)} if sizes else {}
        held = Image(Path("hand.elf"), "little", (), (), frozenset(), b"", undescribed=undescribed)
        return held.may_be_of_another(Variable("Gain", "use.c", ctype, None, None, DECLARED_ONLY))

    @pytest.mark.parametrize(
        ("ctype", "size", "may"),
        [
            (U16_TYPE, 2, True),
            (U16_TYPE, 4, False),
            (Array(U16_TYPE, (4,)), 8, True),
            (Array(U16_TYPE, (4,)), 2, False),
            (Struct("Pair_s", 2, (Member("a", U8_TYPE, 0), Member("b", U8_TYPE, 8))), 2, True),
            (Struct("Pair_s", 2, (Member("a", U8_TYPE, 0), Member("b", U8_TYPE, 8))), 4, False),
            (Struct("Empty_s", 0, ()), 4, False),
            (Struct("At_s", 8, (Member("at", Unsupported("a pointer"), 0),)), 8, True),
            (Struct("At_s", 8, (Member("at", Unsupported("a pointer"), 0),)), 4, False),
        ],
        ids=[
            "a number",
            "a number of another size",
            "an array",
            "an array of another size",
            "a structure",
            "a structure of another size",
            "a structure of no member",
            "a structure that ends in a pointer",
            "a structure that ends in a pointer, of another size",
        ],
    )
    def test_the_symbol_may_be_of_a_variable_of_its_size(
        self, ctype: CType, size: int, may: bool
    ) -> None:
        assert self.may(ctype, size) is may

    def test_one_that_states_no_size_may_be_of_any(self) -> None:
        """A label of assembly, whose source states none, and a symbol the image only asks for."""
        assert self.may(U16_TYPE, 0) is True

    @pytest.mark.parametrize(
        "ctype",
        [
            UNKNOWN_LENGTH,
            Unsupported("a pointer"),
            Unsupported("an _Atomic type", U16_TYPE),
            LOG,
            Typedef("Log_t", Qualified(LOG, const=True)),
            Struct("Row_s", 2, (Member("row", Typedef("Row_t", UNKNOWN_LENGTH), 0),)),
        ],
        ids=[
            "an array without its length",
            "a type the reader does not describe",
            "an _Atomic one",
            "a structure that ends in an array without its length",
            "another name of that",
            "a structure that ends in another name of such an array",
        ],
    )
    def test_one_of_any_size_may_be_of_a_type_that_leaves_it_open(self, ctype: CType) -> None:
        """A structure's last array has as much room as the initial value of the variable asks."""
        assert self.may(ctype, 20) is True

    def test_one_of_several_is_enough(self) -> None:
        assert self.may(U16_TYPE, 4, 2) is True
        assert self.may(U16_TYPE, 4, 8) is False

    def test_the_type_is_built_only_where_the_image_has_another(self) -> None:
        """A type that cannot be read refuses the image where it is asked for."""

        def damaged() -> CType:
            raise ElfReadError("damaged")

        assert self.may(Deferred(damaged)) is False
        assert self.may(Deferred(damaged), 2, name="Loss") is False
        with pytest.raises(ElfReadError, match="damaged"):
            self.may(Deferred(damaged), 2)

    def test_what_a_unit_describes_is_no_other(self) -> None:
        """A ``static`` has a symbol of its own, and is never what another unit declares."""
        described = (
            Variable("Gain", "def.c", U16_TYPE, None, 0x100),
            Variable("Gain", "own.c", U16_TYPE, None, 0x104, external=False),
            Variable("Loss", "own.c", U16_TYPE, None, None, FOLDED, external=False),
            Variable("Other", "own.c", U16_TYPE, None, 0x108),
        )
        symbols = {("Gain", 0x100, 2), ("Gain", 0x104, 2)}
        assert _undescribed(described, {"Gain", "Loss"}, symbols) == {}
        symbols |= {("Gain", 0x108, 4), ("Gain", None, 0), ("Loss", None, 0), ("Other", 0x10C, 2)}
        assert _undescribed(described, {"Gain", "Loss"}, symbols) == {"Gain": {4, 0}, "Loss": {0}}


class TestLinkage:
    """``DW_AT_external``, which tells a global from a ``static`` of the same name."""

    def test_a_variable_stating_dw_at_external_is_a_global(self) -> None:
        (found,) = read(variable(b"Global", DW_AT_external=EXTERNAL))
        assert found.external is True

    def test_a_variable_stating_nothing_is_a_static(self) -> None:
        (found,) = read(variable(b"Local"))
        assert found.external is False

    def test_a_flag_of_zero_says_the_attribute_is_absent(self) -> None:
        """DWARF 2 and 3 spell the flag as DW_FORM_flag, a byte whose 0 means absent; pyelftools
        reads that byte as a bool."""
        (found,) = read(variable(b"Local", DW_AT_external=Attr(False, "DW_FORM_flag")))
        assert found.external is False

    def test_a_definition_completing_a_declaration_takes_its_linkage_from_it(self) -> None:
        """gcc's way: DW_AT_external on the declaration, and none on the definition that
        completes it (measured on every gcc row of the matrix)."""
        declaration = variable(
            b"Spec", located=False, DW_AT_declaration=DECLARATION, DW_AT_external=EXTERNAL
        )
        definition = die(
            "DW_TAG_variable",
            specification=declaration,
            DW_AT_location=Attr(AT, "DW_FORM_exprloc"),
        )
        (found,) = read(declaration, definition)
        assert (found.name, found.address, found.external) == ("Spec", 0x100, True)

    def test_a_definition_takes_its_alignment_from_the_declaration_unless_it_states_one(
        self,
    ) -> None:
        declaration = variable(
            b"Spec", located=False, DW_AT_declaration=DECLARATION, DW_AT_alignment=32
        )
        completes = die(
            "DW_TAG_variable",
            specification=declaration,
            DW_AT_location=Attr(AT, "DW_FORM_exprloc"),
        )
        own = variable(b"Own", located=False, DW_AT_declaration=DECLARATION)
        states = die(
            "DW_TAG_variable",
            specification=own,
            DW_AT_location=Attr(AT, "DW_FORM_exprloc"),
            DW_AT_alignment=64,
        )
        found = read(declaration, completes, own, states)
        assert {v.name: v.alignment for v in found} == {"Spec": 32, "Own": 64}

    def test_a_variable_built_by_hand_stands_for_a_global(self) -> None:
        """Every hand-built variable of the toolbox's tests stands for a global."""
        assert Variable("v", "unit.c", U8_TYPE).external is True


class TestUntrustedText:
    """An image's strings reach standard error - a name in every finding, a path in its
    location - and an image is untrusted: a crafted name or path must not drive the terminal
    that shows it."""

    def test_an_escape_sequence_in_a_name_is_written_out(self) -> None:
        (found,) = read(variable(b"Evil\x1b]0;title\x07\x1b[2K"))
        assert found.name == "Evil\\x1b]0;title\\x07\\x1b[2K"

    def test_delete_and_the_c1_controls_are_written_out_too(self) -> None:
        """U+009B is the one-character CSI of the C1 set: in text, it opens a sequence alone."""
        (found,) = read(variable("A\x7fB\x9bC\x1fD\x80E"))
        assert found.name == "A\\x7fB\\x9bC\\x1fD\\x80E"

    def test_a_name_that_is_no_utf_8_is_read_with_the_replacement_character(self) -> None:
        """Each byte no character starts is one replacement, and so is a character cut short at
        the end of the name; the variables after it are read as they would be, the image being
        read to its end."""
        sign = "\N{REPLACEMENT CHARACTER}"
        found = read(variable(b"Bad\xff\xfeName"), variable(b"Next"), variable(b"Caf\xc3"))
        assert [one.name for one in found] == [f"Bad{sign}{sign}Name", "Next", f"Caf{sign}"]

    def test_printable_text_is_left_as_it_is(self) -> None:
        (found,) = read(variable("Température_°C ü ~ \xa0 \x20".encode()))
        assert found.name == "Température_°C ü ~ \xa0  "

    def test_a_file_table_s_names_and_directories_are_written_out(self) -> None:
        program = {
            "version": 5,
            "file_entry": [SimpleNamespace(name=b"ma\x1bin.c", dir_index=0)],
            "include_directory": [b"/w\x07ork"],
        }
        assert file_table(program, ".") == FileTable(5, (("ma\\x1bin.c", 0),), ("/w\\x07ork",), ".")


class TestFileTable:
    def test_no_table_names_no_file(self) -> None:
        assert file_path(None, 1) is None

    def test_dwarf_5_counts_from_zero_with_directory_zero_the_compilation_directory(self) -> None:
        table = FileTable(5, (("main.c", 0), ("shared.h", 1)), ("/work/src", "include"), "/x")
        assert (file_path(table, 0), file_path(table, 1)) == (
            "/work/src/main.c",
            "include/shared.h",
        )

    def test_older_dwarf_counts_from_one_and_takes_directory_zero_from_the_unit(self) -> None:
        table = FileTable(4, (("main.c", 0), ("shared.h", 1)), ("include",), ".")
        assert (file_path(table, 0), file_path(table, 1), file_path(table, 2)) == (
            None,
            "main.c",
            "include/shared.h",
        )

    def test_an_index_past_the_table_names_no_file(self) -> None:
        assert file_path(FileTable(5, (("main.c", 0),), (".",), "."), 1) is None

    def test_a_directory_index_past_the_table_is_left_out(self) -> None:
        assert file_path(FileTable(5, (("main.c", 7),), (".",), "."), 0) == "main.c"

    @pytest.mark.parametrize(
        "name", ["/abs/main.c", "/abs//main.c", "C:/proj/main.c", "C:\\proj\\main.c"]
    )
    def test_an_absolute_name_ignores_its_directory(self, name: str) -> None:
        """And is given as the unit states it."""
        table = FileTable(5, ((name, 0),), ("/elsewhere",), ".")
        assert file_path(table, 0) == name.replace("\\", "/")

    def test_backslashes_become_slashes(self) -> None:
        table = FileTable(5, (("src\\main.c", 0),), ("C:\\proj",), ".")
        assert file_path(table, 0) == "C:/proj/src/main.c"


class TestSizes:
    def test_a_size_follows_qualifiers_typedefs_and_arrays(self) -> None:
        assert size_of(Qualified(Typedef("t", Array(U8_TYPE, (2, 3))), const=True)) == 6

    def test_an_enum_and_a_structure_have_their_own(self) -> None:
        assert (size_of(Enum(None, 1, False, ())), size_of(Struct(None, 12, ()))) == (1, 12)

    def test_what_the_model_does_not_describe_has_none(self) -> None:
        assert size_of(Unsupported("a pointer")) is None
        assert size_of(Array(Unsupported("a pointer"), (2,))) is None


IMAGE = Image(
    Path("hand.elf"),
    "little",
    (),
    (Section(".data", 0x100, 4, 0x10), Section(".bss", 0x200, 4, None)),
    frozenset(),
    bytes(range(32)),
)


class TestImage:
    def test_a_read_takes_bytes_out_of_the_section_s_contents(self) -> None:
        assert IMAGE.read(0x101, 2) == bytes([0x11, 0x12])

    def test_a_section_without_contents_holds_no_bytes(self) -> None:
        assert IMAGE.read(0x200, 4) is None

    def test_a_read_past_the_end_of_a_section_is_none(self) -> None:
        assert IMAGE.read(0x102, 4) is None

    def test_an_address_outside_every_section_is_none(self) -> None:
        assert IMAGE.read(0x300, 1) is None
        assert IMAGE.section_of(0x300) is None

    def test_the_section_holding_an_address_is_the_one_that_spans_it(self) -> None:
        found = IMAGE.section_of(0x103)
        assert found is not None
        assert found.name == ".data"
        assert IMAGE.section_of(0x104) is None


def node(
    offset: int,
    size: int = 4,
    *,
    is_null: bool = False,
    children: bool = False,
    sibling: int | None = None,
) -> _Node:
    """A stand-in entry for the forward-only cursor: it navigates by these fields alone, so a
    test drives it without any image, damaged or not. ``entry`` is the offset itself, so a
    walk's result reads as the offsets it visited."""
    return _Node(offset, size, is_null, children, sibling, offset)


def reader(*nodes: _Node) -> Callable[[int], _Node]:
    """A cursor's ``fetch``: the entry at a byte offset, out of ``nodes`` keyed by offset."""
    by_offset = {entry.offset: entry for entry in nodes}
    return lambda offset: by_offset[offset]


class TestTheForwardCursor:
    """Children are walked by a cursor of the reader's own, which only moves forward, so a sibling
    pointer cannot send it in a circle. The cursor navigates plain stand-ins here; the committed
    fixtures exercise it over real DWARF in every other test that opens one."""

    def test_the_children_are_yielded_in_order(self) -> None:
        parent = node(0, children=True)
        a, b = node(4), node(8)
        fetch = reader(parent, a, b, node(12, 1, is_null=True))
        assert [entry.entry for entry in walk_children(parent, fetch, "img.elf")] == [4, 8]

    def test_an_entry_without_children_yields_nothing(self) -> None:
        assert list(walk_children(node(0, children=False), reader(), "img.elf")) == []

    def test_a_sibling_pointer_skips_the_subtree_between_it_and_the_next(self) -> None:
        parent = node(0, children=True)
        first = node(4, children=True, sibling=20)  # its subtree, 8..19, is never fetched
        second = node(20)
        fetch = reader(parent, first, second, node(24, 1, is_null=True))
        assert [entry.entry for entry in walk_children(parent, fetch, "img.elf")] == [4, 20]

    def test_an_entry_with_children_and_no_sibling_is_walked_to_its_terminator(self) -> None:
        parent = node(0, children=True)
        first = node(4, children=True)  # no sibling: its subtree is walked to find the next
        grandchild = node(8)
        first_end = node(12, 1, is_null=True)
        second = node(13)
        fetch = reader(parent, first, grandchild, first_end, second, node(17, 1, is_null=True))
        assert [entry.entry for entry in walk_children(parent, fetch, "img.elf")] == [4, 13]

    def test_a_sibling_that_points_at_its_own_entry_is_a_damaged_image(self) -> None:
        parent = node(0, children=True)
        loop = node(4, children=True, sibling=4)
        with pytest.raises(ElfReadError) as refused:
            list(walk_children(parent, reader(parent, loop), "img.elf"))
        assert str(refused.value) == (
            "'img.elf' is not an ELF image this tool can read: the entry at 0x4 points to a "
            "next sibling at 0x4, which does not lie past it, so its debug information cannot "
            "be walked"
        )

    def test_a_sibling_that_points_back_before_the_entry_is_refused_too(self) -> None:
        parent = node(0, children=True)
        first = node(4)
        back = node(8, children=True, sibling=4)
        with pytest.raises(ElfReadError) as refused:
            list(walk_children(parent, reader(parent, first, back), "img.elf"))
        assert "the entry at 0x8 points to a next sibling at 0x4" in str(refused.value)


class TestTheLineHeaderBound:
    """A line program's header names how many directory and file entries follow it; a count past the
    bytes left for them is a damaged header, refused before the array is allocated. The committed
    fixtures drive the surrounding extraction; this pins the rule on the two numbers it comes down
    to."""

    def test_more_entries_than_bytes_is_refused_naming_both(self) -> None:
        with pytest.raises(ElfReadError) as refused:
            _require_line_entries_fit(5, 4, "img.elf")
        assert str(refused.value) == (
            "'img.elf' is not an ELF image this tool can read: a line program's header names 5 "
            "directory or file entries, more than the 4 bytes after it can hold"
        )

    def test_as_many_entries_as_bytes_is_allowed(self) -> None:
        assert _require_line_entries_fit(4, 4, "img.elf") is None

    def test_fewer_entries_than_bytes_is_allowed(self) -> None:
        assert _require_line_entries_fit(0, 0, "img.elf") is None


class TestTheReadersNet:
    """Any exception a build runs into becomes the usage error a damaged image is, wherever
    the reader meets it: in open_image, or in a type or declaration built later."""

    def test_a_build_that_returns_is_handed_back(self) -> None:
        assert _guarded("img.elf", lambda: 7) == 7

    def test_an_exception_becomes_a_refusal_naming_the_image(self) -> None:
        def boom() -> int:
            raise KeyError(3)

        with pytest.raises(ElfReadError) as refused:
            _guarded("img.elf", boom)
        assert str(refused.value) == (
            "'img.elf' is not an ELF image this tool can read: KeyError: 3"
        )

    def test_a_refusal_already_named_is_passed_through_unchanged(self) -> None:
        def already() -> int:
            raise ElfReadError("stated once")

        with pytest.raises(ElfReadError, match=r"^stated once$"):
            _guarded("img.elf", already)

    def test_a_deferred_type_that_fails_to_build_refuses_the_image(self) -> None:
        """The net wraps each deferred build, so a value pyelftools hands back that the reader
        cannot turn into a type is the usage error open_image would have raised, not a traceback
        escaping from a caller that touched the variable's type."""
        unbuildable = die(
            "DW_TAG_base_type",
            DW_AT_name=b"x",
            DW_AT_encoding=Attr(object(), "DW_FORM_data1"),
            DW_AT_byte_size=1,
        )
        units = [FakeUnit(die("DW_TAG_compile_unit", variable(b"v", of=unbuildable)))]
        (found,) = read_variables(units, big_endian=False, shown="img.elf")
        with pytest.raises(ElfReadError) as refused:
            _ = found.type
        assert str(refused.value).startswith(
            "'img.elf' is not an ELF image this tool can read: TypeError"
        )


class TestLaziness:
    """A variable's type is built, and the line table read for its declaration, only where a caller
    asks: a run over an image of many variables pays for the few it is asked about."""

    def test_opening_an_image_builds_no_type_and_asking_builds_only_what_is_reached(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        built: list[str | int | None] = []
        original = _Types._build

        def counting(self: _Types, entry: Any, unit: Any) -> CType:
            built.append(entry.tag)
            return original(self, entry, unit)

        monkeypatch.setattr(_Types, "_build", counting)
        image = open_image(FIXTURES / "x86_64.elf")
        assert built == []
        assert by_name(image, "Type_Char").type == Base("char", DW_ATE_SIGNED_CHAR, 1)
        assert built == ["DW_TAG_base_type"]
        assert "DW_TAG_structure_type" not in built

    def test_the_line_table_is_read_only_when_a_declaration_is_asked_for(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reads: list[str] = []
        original = ddd_elf.file_table

        def counting(program: Any, directory: str) -> FileTable | None:
            reads.append(directory)
            return original(program, directory)

        monkeypatch.setattr(ddd_elf, "file_table", counting)
        image = open_image(FIXTURES / "x86_64.elf")
        assert reads == []
        assert isinstance(by_name(image, "Type_Char").type, Base)
        assert reads == []
        assert by_name(image, "Cal_Gain").declared_at is not None
        assert len(reads) == 1

    def test_a_unit_reads_its_line_table_once_and_puts_each_path_together_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Every member of a structure states the header it is written in, in every unit that
        reads the header. The units of this image count their files from 0, as clang does."""
        read: list[str] = []
        table, path = ddd_elf.file_table, ddd_elf.file_path

        def reading(program: Any, directory: str) -> FileTable | None:
            read.append("the table")
            return table(program, directory)

        def putting(files: FileTable | None, index: int) -> str | None:
            found = path(files, index)
            read.append(str(found))
            return found

        monkeypatch.setattr(ddd_elf, "file_table", reading)
        monkeypatch.setattr(ddd_elf, "file_path", putting)
        shared = by_name(open_image(FIXTURES / "riscv32.elf"), "Shared_A")
        assert isinstance(shared.type, Typedef)
        assert isinstance(shared.type.inner, Struct)
        one, other = (member.declared_at for member in shared.type.inner.members)
        for declared, file in ((one, "shared.h"), (other, "shared.h"), (shared, "unit_a.c")):
            place = declared.declared_at if isinstance(declared, Variable) else declared
            assert place is not None
            assert place.path == file
        assert read == ["the table", "shared.h", "unit_a.c"]

    def test_the_files_a_unit_counts_are_its_own(self) -> None:
        """Each unit's first is its source."""
        image = open_image(FIXTURES / "x86_64.elf")
        declared = [
            by_name(image, name).declared_at for name in ("Cal_Gain", "Shared_A", "Shared_B")
        ]
        assert [place and place.path for place in declared] == ["main.c", "unit_a.c", "unit_b.c"]

    def test_a_variable_stated_at_another_address_is_read_no_sooner(self) -> None:
        read: list[str] = []

        def ctype() -> CType:
            read.append("type")
            return Base("float", DW_ATE_FLOAT, 4)

        def declared() -> Declared:
            read.append("declaration")
            return Declared("a.c", 3)

        there = Variable("Gain", "a.c", Deferred(ctype), Deferred(declared), None, DROPPED).at(0x10)
        assert (there.address, there.missing, read) == (0x10, "", [])
        assert (there.type, read) == (Base("float", DW_ATE_FLOAT, 4), ["type"])
        assert (there.declared_at, read) == (Declared("a.c", 3), ["type", "declaration"])

    def test_a_unit_that_says_nothing_of_itself_has_empty_names(self) -> None:
        with (FIXTURES / "externs-disagree.elf").open("rb") as stream:
            dwarf = ELFFile(stream).get_dwarf_info()
            unit = next(dwarf.iter_CUs())
            for attribute in ("DW_AT_name", "DW_AT_producer", "DW_AT_comp_dir"):
                del unit.get_top_DIE().attributes[attribute]
            found = _PyelftoolsUnit(unit, dwarf, "img.elf", {})
        assert (found.name, found.producer, found.directory) == ("", "", "")

    def test_a_unit_without_a_line_program_reads_no_file_table(self) -> None:
        unit = _PyelftoolsUnit.__new__(_PyelftoolsUnit)
        unit.top = SimpleNamespace(attributes={})
        unit._dwarf = SimpleNamespace(line_program_for_CU=lambda cu: None)
        unit._cu = None
        unit.directory = "."
        unit._shown = "img.elf"
        unit._files = None
        unit._files_read = False
        unit._paths = {}
        assert unit.file(3) is None


FIXTURES = Path(__file__).parent / "fixtures" / "elf"
MANIFEST = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
MAIN = (FIXTURES / "src" / "main.c").read_text(encoding="utf-8").splitlines()


def line_of(text: str) -> int:
    """The line of main.c holding ``text``: the oracle for where a variable is declared."""
    (found,) = [number for number, line in enumerate(MAIN, start=1) if text in line]
    return found


_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_BLOCK = re.compile(r"\{[^{}]*\}")
_DECLARATOR = re.compile(r"(\w+)\s*(?:\[\w*\]\s*)*$")


def linkage_in_the_source(cases: list[str]) -> list[tuple[str, str, bool]]:
    """Every variable the units of a row state at file scope, as ``(unit, name, external)``:
    the oracle for linkage, read off ``tests/fixtures/elf/src/`` as the row's compiler saw it.

    Comments are dropped, and the lines of an ``#ifdef`` the row does not build; every braced
    block - a structure's members, an initializer, a function's body - is folded away, so that
    what is left splits at ``;`` into the declarations of the file's top level. Each one but a
    typedef and a function names a variable, ``static`` or not; ``USED`` is the fixture's
    ``__attribute__((used))``, which says nothing of linkage."""
    found: dict[tuple[str, str], bool] = {}
    for unit in UNITS:
        text = _COMMENT.sub(" ", (FIXTURES / "src" / f"{unit}.c").read_text(encoding="utf-8"))
        kept: list[str] = []
        skipping = False
        for line in text.splitlines():
            if line.startswith("#ifdef"):
                skipping = line.split()[1] not in cases
            elif line.startswith("#else"):
                skipping = not skipping
            elif line.startswith("#endif"):
                skipping = False
            elif not line.startswith("#") and not skipping:
                kept.append(line)
        text = re.sub(r"\bUSED\b", "", "\n".join(kept))
        while "{" in text:
            text = _BLOCK.sub("@", text)
        for statement in re.sub(r"\)\s*@", ");", text).split(";"):
            words = statement.split()
            declarator = _DECLARATOR.search(statement.split("=")[0])
            if declarator is None or words[0] == "typedef":
                continue
            found[(f"{unit}.c", declarator[1])] = "static" not in words
    return sorted((unit, name, external) for (unit, name), external in found.items())


def by_name(image: Image, name: str) -> Variable:
    (found,) = [variable for variable in image.variables if variable.name == name]
    return found


def core(ctype: CType) -> CType:
    while isinstance(ctype, Qualified | Typedef | Array):
        ctype = ctype.element if isinstance(ctype, Array) else ctype.inner
    return ctype


@pytest.fixture(scope="module", params=sorted(MANIFEST["rows"]))
def row(request: pytest.FixtureRequest) -> tuple[Image, dict[str, Any]]:
    """One row of the matrix, opened once for every test that reads it."""
    return open_image(FIXTURES / f"{request.param}.elf"), MANIFEST["rows"][request.param]


MACHINES = {
    "Intel 80386": 3,
    "PowerPC": 20,
    "IBM S/390": 22,
    "ARM": 40,
    "Advanced Micro Devices X86-64": 62,
    "AArch64": 183,
    "RISC-V": 243,
}
"""readelf's name for each machine the matrix builds for, and its ``e_machine``."""


class TestTheMatrix:
    """Every row read against what its own toolchain said about it (the manifest)."""

    def test_the_machine_is_the_headers(self, row: tuple[Image, dict[str, Any]]) -> None:
        image, entry = row
        assert image.machine == MACHINES[entry["image"]["machine"]]

    def test_a_machine_the_reader_has_no_name_for_is_its_number(self, tmp_path: Path) -> None:
        patched = bytearray((FIXTURES / "x86_64.elf").read_bytes())
        patched[18:20] = (0x1234).to_bytes(2, "little")
        path = tmp_path / "odd.elf"
        path.write_bytes(patched)
        assert open_image(path).machine == 0x1234

    @pytest.mark.parametrize(
        ("row", "flags", "checked"),
        [
            ("armv7m", 0x600, False),
            ("armv7m", 0x5000200, True),
            ("riscv32", 0x9, False),
            ("riscv32", 0x1, True),
        ],
    )
    def test_the_abi_an_image_names_in_e_flags_decides_whether_its_layouts_are_checked(
        self, tmp_path: Path, row: str, flags: int, checked: bool
    ) -> None:
        """An ARM image built for the older ABIs names no EABI version, and aligns a 64 bit
        scalar to 4: its cap is not AAPCS's. An RV32E image is left out as well."""
        patched = bytearray((FIXTURES / f"{row}.elf").read_bytes())
        order = "little"
        patched[36:40] = flags.to_bytes(4, order)
        path = tmp_path / "abi.elf"
        path.write_bytes(patched)
        image = open_image(path)
        assert image.flags == flags
        bag = DiagnosticBag()
        describe(image, ["Laid_Packed"], scope="output", component=None, bag=bag)
        assert [d.check for d in bag.sorted if d.check.startswith("elf-layout")] == [
            "elf-layout" if checked else "elf-layout-unchecked"
        ]

    def test_the_alignment_cap_of_the_machine_is_what_its_toolchain_measured(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """A 64 bit integer is aligned to its size, held to the machine's cap: i386 is the row
        where the two differ, and the measurement is the manifest's, not the table's."""
        image, entry = row
        assert image.machine in ALIGNMENT_CAPS
        assert min(8, ALIGNMENT_CAPS[image.machine]) == entry["traits"]["uint64_alignment"]

    def test_a_layout_the_generated_c_would_not_reproduce_is_warned_and_a_natural_one_is_not(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """Packing, ``#pragma pack(2)``, a packed member, an unnamed bitfield and a zero width
        one are each warned ``elf-layout``, named at the structure; the structures the target
        lays out by its own alignment, among them one holding bitfields and a 64 bit member, are
        not."""
        image, _ = row
        natural = (
            "Laid_Natural",
            "Layout_Padded",
            "Layout_Gapped",
            "Struct_Inlet",
            "Nested_Frame",
        )
        departing = {
            "Laid_Packed": "Packed_s",
            "Laid_Pack2": "Pack2_s",
            "Laid_Packed_Member": "Packed_Member_s",
            "Laid_Unnamed": "Unnamed_s",
            "Laid_Zero_Width": "Zero_Width_s",
        }
        said: dict[str, list[str]] = {}
        for name in (*natural, *departing):
            bag = DiagnosticBag()
            describe(image, [name], scope="output", component=None, bag=bag)
            said[name] = [d.message for d in bag.sorted if d.check == "elf-layout"]
        assert {name: said[name] for name in natural} == {name: [] for name in natural}
        for name, structure in departing.items():
            assert len(said[name]) == 1, name
            assert said[name][0].startswith(f"'{structure}"), name

    def test_one_name_packed_by_one_unit_and_not_by_the_other_is_a_conflict(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        image, _ = row
        bag = DiagnosticBag()
        described = describe(image, ["Pair_A", "Pair_B"], scope="output", component=None, bag=bag)
        assert described.interface == ()
        assert [d.check for d in bag.sorted if d.check == "elf-type-conflict"] == [
            "elf-type-conflict",
            "elf-type-conflict",
        ]

    def test_the_byte_order_is_the_toolchain_s(self, row: tuple[Image, dict[str, Any]]) -> None:
        image, entry = row
        assert image.byte_order == entry["traits"]["byte_order"]

    def test_every_variable_is_in_the_section_the_symbol_table_puts_it_in(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        image, entry = row
        found: dict[str, set[tuple[str, bool]]] = {}
        for variable in image.variables:
            if variable.address is None:
                continue
            section = image.section_of(variable.address)
            assert section is not None, variable.name
            found.setdefault(variable.name, set()).add((section.name, section.offset is not None))
        expected: dict[str, set[tuple[str, bool]]] = {}
        for record in entry["variables"]:
            if record["name"] in found:
                expected.setdefault(record["name"], set()).add(
                    (record["section"], record["contents"])
                )
        assert found == expected

    def test_every_sized_variable_is_the_size_the_symbol_table_gives_it(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        image, entry = row
        sizes = {record["name"]: record["size"] for record in entry["variables"]}
        stored = [variable for variable in image.variables if variable.address is not None]
        unsized = {variable.name for variable in stored if size_of(variable.type) is None}
        assert unsized == {"Type_Pointer", "Type_Union"}
        for variable in stored:
            if variable.name not in unsized:
                assert size_of(variable.type) == sizes[variable.name], variable.name

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("Meas_U16", 0x1234),
            ("Meas_Volatile", 0x12345678),
            ("Cal_Gain", 300),
            ("Type_U64", 0x0102030405060708),
            ("Static_Used", 0x0102),
        ],
    )
    def test_an_initial_value_reads_back_in_the_image_s_byte_order(
        self, row: tuple[Image, dict[str, Any]], name: str, value: int
    ) -> None:
        image, _ = row
        variable = by_name(image, name)
        assert variable.address is not None
        size = size_of(variable.type)
        assert size is not None
        raw = image.read(variable.address, size)
        assert raw is not None
        assert int.from_bytes(raw, image.byte_order) == value

    def test_char_long_and_long_double_are_what_the_target_makes_them(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        image, entry = row
        traits = entry["traits"]
        char = core(by_name(image, "Type_Char").type)
        assert isinstance(char, Base)
        unsigned = traits["char_unsigned"]
        assert char.encoding == (DW_ATE_UNSIGNED_CHAR if unsigned else DW_ATE_SIGNED_CHAR)
        assert size_of(by_name(image, "Type_Long").type) == traits["sizeof_long"]
        assert size_of(by_name(image, "Type_Long_Double").type) == traits["sizeof_long_double"]

    def test_an_enum_is_as_wide_as_the_target_makes_it_and_signed_where_its_values_are(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """On strict DWARF 2 an enum states no underlying type and no encoding, and only its
        negative enumerator says it is signed. ``Signed_e`` holds 40000 and -32768, so it is 32 bits
        wide even on a target whose other enums are one byte."""
        image, entry = row
        state = core(by_name(image, "Enum_State").type)
        signed = core(by_name(image, "Enum_Signed").type)
        assert isinstance(state, Enum)
        assert isinstance(signed, Enum)
        width = entry["traits"]["sizeof_enum"]
        assert (state.size, state.signed) == (width, False)
        assert (signed.size, signed.signed) == (4, True)
        assert signed.enumerators == (
            ("SIGNED_NEG", -2),
            ("SIGNED_POS", 3),
            ("SIGNED_BIG", 200),
            ("SIGNED_WIDE", 40000),
            ("SIGNED_MIN8", -128),
            ("SIGNED_MIN16", -32768),
        )

    def test_bitfields_start_at_the_same_bits_whatever_the_byte_order_or_the_dwarf(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """DWARF 2 and 3 count DW_AT_bit_offset from the storage unit's most significant bit, so the
        conversion differs by byte order; the offsets must not."""
        image, _ = row
        gapped = core(by_name(image, "Layout_Gapped").type)
        padded = core(by_name(image, "Layout_Padded").type)
        assert isinstance(gapped, Struct)
        assert isinstance(padded, Struct)
        assert [(m.name, m.bit_offset, m.bit_size) for m in gapped.members] == [
            ("a", 0, 2),
            ("b", 5, 2),
            ("c", 7, 9),
        ]
        assert [(m.name, m.bit_offset, m.bit_size) for m in padded.members] == [
            ("a", 0, 7),
            ("b", 8, 2),
        ]

    def test_structures_of_structures_arrays_and_signed_bitfields_read_the_same_everywhere(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """An array of structures inside a structure, a two dimensional array member and signed
        bitfields: the member shapes of the fixture. DWARF 2 to 4 state a bitfield from its storage
        unit's most significant bit, so on big endian rows the conversion runs the other way; the
        offsets must not move."""
        image, _ = row
        frame = core(by_name(image, "Nested_Frame").type)
        assert isinstance(frame, Struct)
        samples, grid, trim = frame.members
        assert isinstance(samples.type, Array)
        assert (samples.name, samples.bit_offset, samples.type.dimensions) == ("samples", 0, (3,))
        assert isinstance(grid.type, Array)
        assert (grid.name, grid.bit_offset, grid.type.dimensions) == ("grid", 48, (2, 3))
        assert (trim.name, trim.bit_offset, trim.bit_size) == ("trim", 144, 4)
        sample = core(samples.type)
        assert isinstance(sample, Struct)
        assert [(m.name, m.bit_offset, m.bit_size) for m in sample.members] == [
            ("low", 0, 3),
            ("high", 3, 5),
            ("level", 8, None),
        ]
        signed = [core(member.type) for member in (*sample.members[:2], trim)]
        assert [(base.encoding, base.size) for base in signed if isinstance(base, Base)] == [
            (DW_ATE_SIGNED_CHAR, 1),
            (DW_ATE_SIGNED, 2),
            (DW_ATE_SIGNED_CHAR, 1),
        ]

    def test_an_explicit_alignment_is_read_where_the_dwarf_states_it(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """gcc on the Linux targets states it on the structure and on the member, gcc for
        arm-none-eabi and clang on the member alone (the trial build): the member is held to
        the trait, the structure may carry it or not."""
        image, entry = row
        aligned = core(by_name(image, "Layout_Aligned").type)
        assert isinstance(aligned, Struct)
        expected = 8 if entry["traits"]["alignment_attribute"] else None
        assert aligned.members[0].alignment == expected
        assert aligned.alignment in (expected, None)

    def test_an_alignment_stated_on_a_variable_is_read_where_the_dwarf_states_it(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """``_Alignas(64)`` on a variable is ``DW_AT_alignment`` on its entry at DWARF 5, and
        in the trial build at every row but the strict DWARF 2 one: the trait says which. A
        variable of natural alignment states none."""
        image, entry = row
        expected = 64 if entry["traits"]["alignment_attribute"] else None
        assert by_name(image, "Aligned_Var").alignment == expected
        assert by_name(image, "Aligned_Natural").alignment is None

    def test_a_gnu_vector_is_read_as_the_array_it_holds_and_marked(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """``vector_size`` is ``DW_AT_GNU_vector`` on the array type, on every row, the strict
        DWARF 2 one too; an ordinary array is not marked."""
        image, _ = row
        lanes = core_of(by_name(image, "Vector_Var").type)
        assert isinstance(lanes, Array)
        assert (core(lanes.element), lanes.dimensions, lanes.vector) == (
            Base("float", DW_ATE_FLOAT, 4),
            (4,),
            True,
        )
        plain = core_of(by_name(image, "Meas_Array").type)
        assert isinstance(plain, Array)
        assert not plain.vector
        holder = core_of(by_name(image, "Vector_Holder").type)
        assert isinstance(holder, Struct)
        member = core_of(holder.members[1].type)
        assert isinstance(member, Array)
        assert member.vector

    def test_an_alignment_the_source_states_on_a_variable_or_a_vector_is_warned_per_row(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """The variable and the vector are warned where their DWARF states them, the member
        wherever the vector is stated; the variable the row's DWARF cannot state, and those
        of natural alignment, are not."""
        image, entry = row
        said: dict[str, list[str]] = {}
        for name in ("Aligned_Var", "Aligned_Natural", "Vector_Var", "Vector_Holder", "Meas_Array"):
            bag = DiagnosticBag()
            describe(image, [name], scope="output", component=None, bag=bag)
            said[name] = [d.message for d in bag.sorted if d.check == "elf-alignment"]
        stated = entry["traits"]["alignment_attribute"]
        assert len(said["Aligned_Var"]) == (1 if stated else 0)
        assert all(
            m.startswith("'Aligned_Var' is aligned to 64 bytes") for m in said["Aligned_Var"]
        )
        assert said["Aligned_Natural"] == []
        assert len(said["Vector_Var"]) == 1
        assert said["Vector_Var"][0].startswith("'Vector_Var' is a GNU vector of 16 bytes")
        assert len(said["Vector_Holder"]) == 1
        assert said["Vector_Holder"][0].startswith("'Vector_Holder_s.lanes' is a GNU vector")
        assert said["Meas_Array"] == []

    def test_thread_local_storage_has_no_address_and_its_sections_are_left_out(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """.tbss shares its addresses with the section after it."""
        image, entry = row
        assert "FIXTURE_TLS" in entry["cases"], "every row builds the thread-local case"
        assert by_name(image, "Tls_Counter").missing == THREAD_LOCAL
        placed = {r["section"] for r in entry["variables"] if r["name"] == "Tls_Counter"}
        assert placed
        assert not placed & {section.name for section in image.sections}

    def test_an_unallocated_section_is_left_out_of_the_image(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """The other half of _sections' filter: .symtab and .debug_info are in every file but
        never loaded into the target's memory and state no real address - unfiltered, either
        could shadow a real section that happens to start at address zero."""
        image, _ = row
        with image.path.open("rb") as stream:
            names = {section.name for section in ELFFile(stream).iter_sections()}
        assert {".symtab", ".debug_info"} <= names
        assert not {".symtab", ".debug_info"} & {section.name for section in image.sections}

    def test_a_folded_static_has_no_address_where_the_row_builds_one(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        image, entry = row
        names = {variable.name for variable in image.variables}
        assert ("Static_Folded" in names) == ("FIXTURE_FOLDED" in entry["cases"])
        if "Static_Folded" in names:
            assert by_name(image, "Static_Folded").missing == FOLDED

    def test_a_variable_of_a_unit_without_dwarf_is_in_the_symbol_table_only(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        image, _ = row
        assert "Nodebug_Counter" in image.symbols
        assert "Nodebug_Counter" not in {variable.name for variable in image.variables}

    def test_a_function_and_a_thread_local_variable_are_left_out_of_the_symbols(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """The other half of _symbols' filter: a function is STT_FUNC and a thread-local
        variable is STT_TLS, neither of which the STT_OBJECT-only image.symbols keeps."""
        image, entry = row
        with image.path.open("rb") as stream:
            symtab = ELFFile(stream).get_section_by_name(".symtab")
            names = {symbol.name for symbol in symtab.iter_symbols()}
        assert "fixture_entry" in names
        assert any(record["name"] == "Tls_Counter" for record in entry["variables"])
        assert not {"fixture_entry", "Tls_Counter"} & image.symbols

    def test_every_symbol_table_of_an_image_is_read(self) -> None:
        """A program linked dynamically has one of what it exports before the one of everything."""
        paths = FIXTURES / "armv7m.elf", FIXTURES / "clang-merged.elf"
        with paths[0].open("rb") as first, paths[1].open("rb") as second:
            tables = [ELFFile(stream).get_section_by_name(".symtab") for stream in (first, second)]
            found = _symbol_table(SimpleNamespace(iter_sections=lambda: tables))
        one, other = (open_image(path).symbols for path in paths)
        assert found.names == one | other
        assert one - other
        assert other - one

    def test_every_variable_has_the_linkage_its_source_gives_it(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """In the reader: a static is told from a global on every row, the source being the oracle.
        gcc states DW_AT_external on the declaration a definition completes (``Cal_Declared_First``,
        ``Cal_Curve``) and clang on the definition, its only entry; ``Twin`` is a static in two
        units, ``Common_Counter`` a global in two."""
        image, entry = row
        found = sorted((v.unit, v.name, v.external) for v in image.variables)
        assert found == linkage_in_the_source(entry["cases"])

    def test_a_definition_completing_a_declaration_is_declared_at_its_own_line(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        image, _ = row
        assert by_name(image, "Cal_Declared_First").declared_at == Declared(
            "main.c", line_of("const uint16_t Cal_Declared_First = 0x1234;")
        )

    def test_a_static_two_units_define_is_two_variables(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        image, _ = row
        twins = sorted(variable.unit for variable in image.variables if variable.name == "Twin")
        assert twins == ["unit_a.c", "unit_b.c"]

    def test_a_tentative_definition_two_units_share_is_described_by_both_at_one_address(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """The common pair: the linker makes the two one variable, and each unit's DWARF still
        describes it; the selection, not the reader, makes them one again."""
        image, _ = row
        found = [variable for variable in image.variables if variable.name == "Common_Counter"]
        assert sorted(variable.unit for variable in found) == ["unit_a.c", "unit_b.c"]
        assert len({variable.address for variable in found}) == 1
        assert None not in {variable.address for variable in found}

    def test_an_array_a_definition_completes_has_the_definition_s_size_and_values(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        """``extern const uint16_t Cal_Curve[];`` completed by ``Cal_Curve[4]``, as a header
        and its source usually declare a table."""
        image, _ = row
        curve = by_name(image, "Cal_Curve")
        node = curve.type
        while not isinstance(node, Array):
            assert isinstance(node, Qualified | Typedef)
            node = node.inner
        assert node.dimensions == (4,)
        assert curve.declared_at == Declared("main.c", line_of("const uint16_t Cal_Curve[4]"))
        assert curve.address is not None
        raw = image.read(curve.address, 8)
        assert raw is not None
        values = [int.from_bytes(raw[at : at + 2], image.byte_order) for at in range(0, 8, 2)]
        assert values == [0x1234, 0x5678, 0x9ABC, 0xDEF0]

    @pytest.mark.parametrize(
        ("name", "member"), [("Member_Flexible", "data"), ("Member_Zero", "none")]
    )
    def test_a_flexible_or_zero_length_array_member_is_unsupported_where_it_sits(
        self, row: tuple[Image, dict[str, Any]], name: str, member: str
    ) -> None:
        image, _ = row
        structure = core(by_name(image, name).type)
        assert isinstance(structure, Struct)
        count, array = structure.members
        assert (count.name, array.name) == ("count", member)
        assert isinstance(array.type, Unsupported)
        assert array.type.what == "an array without a fixed size of at least one element"
        assert array.type.element == count.type  # both are uint8_t

    def test_an_anonymous_structure_member_is_a_member_without_a_name(
        self, row: tuple[Image, dict[str, Any]]
    ) -> None:
        image, _ = row
        structure = core(by_name(image, "Member_Anonymous").type)
        assert isinstance(structure, Struct)
        before, anonymous = structure.members
        assert (before.name, anonymous.name) == ("before", None)
        inner = core(anonymous.type)
        assert isinstance(inner, Struct)
        assert [member.name for member in inner.members] == ["inner"]


class TestDiscarded:
    """gc-sections.elf: text at address 0, as flash is on many microcontrollers, linked with
    --gc-sections, which discards Cal_Discarded and keeps its entry at address 0, where the
    code sits (the manifest's symbols hold Cal_Kept alone)."""

    def test_the_variable_the_linker_discarded_has_no_address(self) -> None:
        image = open_image(FIXTURES / "gc-sections.elf")
        assert (
            by_name(image, "Cal_Discarded").address,
            by_name(image, "Cal_Discarded").missing,
        ) == (
            None,
            DISCARDED,
        )

    @pytest.mark.parametrize(
        ("row", "address", "missing"),
        [
            ("x86_64", 0xFFFF_FFFF_FFFF_FFFF, DISCARDED),
            ("armv7m", 0xFFFF_FFFF, DISCARDED),
            ("x86_64", 0xFFFF_FFFF, ""),
        ],
        ids=["all ones at 64 bits", "all ones at 32 bits", "32 bits of ones at 64"],
    )
    def test_all_ones_is_a_linker_s_tombstone_at_the_image_s_own_width(
        self, tmp_path: Path, row: str, address: int, missing: str
    ) -> None:
        """lld writes all ones for what it discarded when told to (-z dead-reloc-in-nonalloc,
        measured with lld 19): at the width of the image's addresses, which the copy of a row
        whose DWARF moves Meas_U16 there, where no symbol of its name sits, holds the reader
        to."""
        path = relocated(tmp_path, row, "Meas_U16", address)
        found = by_name(open_image(path), "Meas_U16")
        assert (found.address, found.missing) == (None if missing else address, missing)

    def test_a_symbol_of_its_name_at_another_address_keeps_no_variable_at_0(
        self, tmp_path: Path
    ) -> None:
        """The pairs are read off the symbol table, address and all: Meas_U16's symbol still
        sits where the row put it when a copy's DWARF moves the variable to 0."""
        path = relocated(tmp_path, "x86_64", "Meas_U16", 0)
        found = by_name(open_image(path), "Meas_U16")
        assert (found.address, found.missing) == (None, DISCARDED)

    def test_the_variable_it_kept_is_where_its_symbol_says(self) -> None:
        image = open_image(FIXTURES / "gc-sections.elf")
        kept = by_name(image, "Cal_Kept")
        assert kept.address is not None
        section = image.section_of(kept.address)
        assert section is not None
        (record,) = MANIFEST["negatives"]["gc-sections"]["variables"]
        assert (record["name"], section.name) == ("Cal_Kept", record["section"])


class TestGoldDiscarded:
    """gold-gc-sections.elf: gold keeps the debug information of a unit it discarded and
    leaves each address in it as an offset into the section it dropped, which no symbol of the
    name marks; the same sources linked by GNU ld drop that debug information."""

    def test_the_reader_keeps_an_offset_for_each_variable_of_the_unit_gold_dropped(self) -> None:
        image = open_image(FIXTURES / "gold-gc-sections.elf")
        assert {
            name: by_name(image, name).address
            for name in ("First_Unused", "Second_Unused", "Struct_Unused")
        } == {"First_Unused": 8, "Second_Unused": 4, "Struct_Unused": None}
        assert by_name(image, "Struct_Unused").missing == DISCARDED
        assert [name for name, _ in image.objects if name.endswith("_Unused")] == []

    def test_the_symbol_table_holds_the_variables_it_kept_where_the_reader_puts_them(self) -> None:
        image = open_image(FIXTURES / "gold-gc-sections.elf")
        for name in ("Gold_Kept", "Gold_Static"):
            address = by_name(image, name).address
            assert address is not None
            assert image.has_object(name, address)
            assert not image.has_object(name, address + 4)

    def test_the_local_symbols_of_the_image_hold_its_static_and_none_of_the_dropped_unit(
        self,
    ) -> None:
        image = open_image(FIXTURES / "gold-gc-sections.elf")
        static = by_name(image, "Gold_Static").address
        assert static is not None
        assert ("Gold_Static", static) in image.local_objects
        assert not any(name in {"Gold_Kept", "First_Unused"} for name, _ in image.local_objects)

    def test_gnu_ld_leaves_no_variable_of_the_unit_it_dropped(self) -> None:
        image = open_image(FIXTURES / "bfd-gc-sections.elf")
        assert [variable.name for variable in image.variables if "_Unused" in variable.name] == []


class TestRefusals:
    """What open_image refuses, each in a sentence naming the file. Where the end of the
    sentence is pyelftools' own words about a damaged file, the test pins ours and leaves
    theirs to them."""

    def test_a_pyelftools_older_than_the_floor_is_named_rather_than_the_image(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """0.31's ``has_dwarf_info`` takes no ``strict``, so every image read with it would raise a
        ``TypeError``: the refusal names the pyelftools installed, the version an image needs and
        the command that upgrades it, where a refusal of a damaged image would blame the image."""
        monkeypatch.setattr(elftools, "__version__", "0.31")
        with pytest.raises(ElfReadError) as refused:
            open_image(FIXTURES / "x86_64.elf")
        assert str(refused.value) == (
            "pyelftools 0.31 is installed, and reading an ELF image needs 0.32 or newer: "
            "pip install --upgrade 'pyelftools>=0.32'"
        )

    def test_the_floor_itself_reads(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(elftools, "__version__", "0.32")
        assert open_image(FIXTURES / "x86_64.elf").variables

    def test_a_file_that_cannot_be_read_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "missing.elf"
        with pytest.raises(ElfReadError) as refused:
            open_image(path)
        assert str(refused.value) == (f"cannot read '{path.as_posix()}': No such file or directory")

    def test_a_file_that_is_not_elf_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "notes.txt"
        path.write_bytes(b"not an image")
        with pytest.raises(ElfReadError) as refused:
            open_image(path)
        assert str(refused.value) == (
            f"'{path.as_posix()}' is not an ELF image this tool can read: "
            f"Magic number does not match"
        )

    def test_a_truncated_image_is_refused(self, tmp_path: Path) -> None:
        data = (FIXTURES / "x86_64.elf").read_bytes()
        path = tmp_path / "truncated.elf"
        path.write_bytes(data[: len(data) // 2])
        with pytest.raises(ElfReadError) as refused:
            open_image(path)
        assert str(refused.value).startswith(
            f"'{path.as_posix()}' is not an ELF image this tool can read: "
        )

    def test_debug_information_of_a_version_pyelftools_does_not_read_is_refused(
        self, tmp_path: Path
    ) -> None:
        data = bytearray((FIXTURES / "x86_64.elf").read_bytes())
        with (FIXTURES / "x86_64.elf").open("rb") as stream:
            offset = ELFFile(stream).get_section_by_name(".debug_info")["sh_offset"]
        # A unit's header: a four byte length, then its two byte version.
        data[offset + 4 : offset + 6] = (9).to_bytes(2, "little")
        path = tmp_path / "future.elf"
        path.write_bytes(bytes(data))
        with pytest.raises(ElfReadError) as refused:
            open_image(path)
        assert str(refused.value) == (
            f"'{path.as_posix()}' is not an ELF image this tool can read: "
            f"Expected supported DWARF version. Got '9'"
        )

    def test_an_image_without_dwarf_is_refused_naming_g(self) -> None:
        path = FIXTURES / "stripped.elf"
        with pytest.raises(ElfReadError) as refused:
            open_image(path)
        assert str(refused.value) == (
            f"'{path.as_posix()}' carries no DWARF debug information: build it with -g"
        )

    def test_the_debug_only_companion_of_an_image_is_read_and_holds_no_contents(self) -> None:
        """The reader keeps reading it, since its addresses are the image's: what it states is
        that no section of the program has contents, which ``from-elf`` refuses it for. Its
        build id is a note with contents, and does not count."""
        companion = open_image(FIXTURES / "x86_64.debug")
        linked = open_image(FIXTURES / "x86_64.elf")
        assert companion.variables
        assert companion.without_contents
        assert not linked.without_contents
        notes = {
            section.name: section.offset is not None
            for section in companion.sections
            if section.note
        }
        assert notes == {".note.gnu.build-id": True}

    def test_a_relocatable_object_is_refused(self) -> None:
        path = FIXTURES / "main.o"
        with pytest.raises(ElfReadError) as refused:
            open_image(path)
        assert str(refused.value) == (
            f"'{path.as_posix()}' is a relocatable object, not a linked image: its addresses "
            f"and its initial values are not final until it is linked"
        )

    def test_an_elf_file_of_another_kind_is_refused(self, tmp_path: Path) -> None:
        data = bytearray((FIXTURES / "x86_64.elf").read_bytes())
        data[16:18] = (4).to_bytes(2, "little")  # e_type ET_CORE; the row is little endian
        path = tmp_path / "core.elf"
        path.write_bytes(bytes(data))
        with pytest.raises(ElfReadError) as refused:
            open_image(path)
        assert str(refused.value) == (
            f"'{path.as_posix()}' is an ELF file of type ET_CORE, not a linked image"
        )

    def test_an_image_whose_section_runs_past_the_end_of_its_file_is_refused(
        self, tmp_path: Path
    ) -> None:
        data = bytearray((FIXTURES / "armv7m.elf").read_bytes())
        with (FIXTURES / "armv7m.elf").open("rb") as stream:
            elf = ELFFile(stream)
            index = elf.get_section_index(".data")
            entry = elf.header["e_shoff"] + index * elf.header["e_shentsize"]
        struct.pack_into("<I", data, entry + 16, len(data) - 2)
        path = tmp_path / "overrun.elf"
        path.write_bytes(bytes(data))
        with pytest.raises(ElfReadError) as refused:
            open_image(path)
        assert str(refused.value) == (
            f"'{path.as_posix()}' is not an ELF image this tool can read: its section "
            f"'.data' runs past the end of the file"
        )

    def test_a_section_name_with_control_characters_is_escaped_in_the_refusal(
        self, tmp_path: Path
    ) -> None:
        """A section's name comes from ``.shstrtab``, not DWARF, and reaches this refusal by a
        different path than the strings ``TestUntrustedText`` pins: ``.calib`` renamed in place
        to the same six bytes, ``.c\\x1b[2K``, with its ``sh_size`` enlarged so it runs past the
        end of the file."""
        data = bytearray((FIXTURES / "x86_64.elf").read_bytes())
        with (FIXTURES / "x86_64.elf").open("rb") as stream:
            elf = ELFFile(stream)
            index = elf.get_section_index(".calib")
            calib = elf.get_section(index)
            shstrtab = elf.get_section(elf.header["e_shstrndx"])
            name_at = shstrtab["sh_offset"] + calib.header["sh_name"]
            entry = elf.header["e_shoff"] + index * elf.header["e_shentsize"]
        assert bytes(data[name_at : name_at + 6]) == b".calib"
        data[name_at : name_at + 6] = b".c\x1b[2K"
        struct.pack_into("<Q", data, entry + 32, len(data))  # sh_size, past the file's end
        path = tmp_path / "overrun.elf"
        path.write_bytes(bytes(data))
        with pytest.raises(ElfReadError) as refused:
            open_image(path)
        assert str(refused.value) == (
            f"'{path.as_posix()}' is not an ELF image this tool can read: its section "
            f"'.c\\x1b[2K' runs past the end of the file"
        )

    @pytest.mark.parametrize("name", ["type-units-dwarf4", "type-units-dwarf5"])
    def test_an_image_whose_types_are_in_type_units_is_refused_naming_the_option(
        self, name: str
    ) -> None:
        """At DWARF 4 in a .debug_types section of their own, at 5 as DW_UT_type units of
        .debug_info: a DWARF 4 unit's offsets count from .debug_types's own start, colliding
        with .debug_info's, and pyelftools resolves no DWARF 5 signature at all (measured with
        gcc 15.2: wrong types at 4, a KeyError at 5)."""
        path = FIXTURES / f"{name}.elf"
        assert refusal(path) == (
            f"'{path.as_posix()}' is not an ELF image this tool can read: its DWARF holds type "
            f"units, which -fdebug-types-section writes and this tool does not read; build it "
            f"without -fdebug-types-section"
        )

    def test_an_image_gcc_optimised_at_link_time_is_refused_naming_the_option(self) -> None:
        """gcc -flto locates every variable in an <artificial> unit, produced by GNU GIMPLE,
        whose entries have no names, and names them in the early unit without a location: read
        as it is, every variable would be one the compiler removed."""
        path = FIXTURES / "gcc-lto.elf"
        assert refusal(path) == (
            f"'{path.as_posix()}' is not an ELF image this tool can read: its DWARF comes from "
            f"gcc's link-time optimisation, which this tool does not read; build it without -flto"
        )

    def test_a_unit_without_a_line_program_has_no_file_table(self) -> None:
        assert file_table(None, ".") is None


def damaged(tmp_path: Path, row: str, name: str, change: Any) -> Path:
    """A copy of a row whose bytes ``change(data, elf)`` altered, written as ``name``."""
    source = FIXTURES / f"{row}.elf"
    data = bytearray(source.read_bytes())
    with source.open("rb") as stream:
        change(data, ELFFile(stream))
    path = tmp_path / name
    path.write_bytes(bytes(data))
    return path


def relocated(tmp_path: Path, row: str, name: str, address: int) -> Path:
    """A copy of a row whose DWARF places ``name`` at ``address``: the operand of its one
    DW_OP_addr in .debug_info rewritten, at the image's width and in its byte order."""
    old = by_name(open_image(FIXTURES / f"{row}.elf"), name).address
    assert old is not None

    def change(data: bytearray, elf: ELFFile) -> None:
        size = elf.elfclass // 8
        order = "little" if elf.little_endian else "big"
        section = elf.get_section_by_name(".debug_info")
        start = section["sh_offset"]
        info = bytes(data[start : start + section["sh_size"]])
        operation = bytes([0x03]) + old.to_bytes(size, order)  # DW_OP_addr, then its operand
        assert info.count(operation) == 1
        at = start + info.index(operation) + 1
        data[at : at + size] = address.to_bytes(size, order)

    return damaged(tmp_path, row, f"{name}.elf", change)


def in_the_old_form(tmp_path: Path, row: str, *left: str) -> Path:
    """A copy of a row, one little endian and of 64 bits, whose debug sections but those ``left``
    are compressed as GNU's tools did it before ELF had a flag for it: each is named ``.zdebug``
    and not ``.debug``, and holds the word ``ZLIB`` and its size before what zlib made of it. What
    it holds now is written past the end of the file, and so are the names."""

    def change(data: bytearray, elf: ELFFile) -> None:
        names = bytearray(elf.get_section(elf.header["e_shstrndx"]).data())

        def restate(index: int, contents: bytes, name: bytes | None = None) -> None:
            header = elf.header["e_shoff"] + index * elf.header["e_shentsize"]
            if name is not None:
                data[header : header + 4] = len(names).to_bytes(4, "little")
                names.extend(name + b"\0")
            data[header + 24 : header + 32] = len(data).to_bytes(8, "little")
            data[header + 32 : header + 40] = len(contents).to_bytes(8, "little")
            data.extend(contents)

        for index, section in enumerate(elf.iter_sections()):
            if section.name.startswith(".debug_") and section.name not in left:
                held = section.data()
                packed = b"ZLIB" + len(held).to_bytes(8, "big") + zlib.compress(held)
                restate(index, packed, f".z{section.name[1:]}".encode())
        restate(elf.header["e_shstrndx"], bytes(names))

    return damaged(tmp_path, row, f"{row}-old.elf", change)


def refusal(path: Path) -> str:
    with pytest.raises(ElfReadError) as refused:
        open_image(path)
    return str(refused.value)


class TestDamagedImages:
    """An image is untrusted input, and pyelftools answers a damaged one with whatever its parse
    runs into: any exception while reading refuses the image, naming the exception, rather than
    escaping as a traceback (a seeded fuzz of the rows' debug sections found KeyError,
    zlib.error, TypeError, AssertionError, OverflowError and AttributeError)."""

    def test_a_compressed_section_that_does_not_decompress_names_zlib_s_error(
        self, tmp_path: Path
    ) -> None:
        def change(data: bytearray, elf: ELFFile) -> None:
            section = elf.get_section_by_name(".debug_info")
            assert section.compressed
            # The zlib stream starts right after the compression header, with its CMF byte.
            data[section["sh_offset"] + elf.structs.Elf_Chdr.sizeof()] = 0

        path = damaged(tmp_path, "s390x", "inflated.elf", change)
        assert refusal(path) == (
            f"'{path.as_posix()}' is not an ELF image this tool can read: zlib.error: Error -3 "
            f"while decompressing data: incorrect header check"
        )

    def test_an_entry_pyelftools_cannot_parse_names_its_exception(self, tmp_path: Path) -> None:
        def change(data: bytearray, elf: ELFFile) -> None:
            # A DWARF 5 unit's header is twelve bytes; its first entry starts with the code
            # of its abbreviation, which no table of the row reaches as far as 0x7f.
            data[elf.get_section_by_name(".debug_info")["sh_offset"] + 12] = 0x7F

        path = damaged(tmp_path, "x86_64", "abbreviated.elf", change)
        assert refusal(path) == (
            f"'{path.as_posix()}' is not an ELF image this tool can read: KeyError: 127"
        )

    def test_an_exception_without_a_message_is_named_alone(self, tmp_path: Path) -> None:
        """clang's strings go through .debug_str_offsets; renamed, it is missing, and pyelftools
        fails an assertion of its own that carries no message."""

        def change(data: bytearray, elf: ELFFile) -> None:
            names = elf.get_section(elf.header["e_shstrndx"])
            start = names["sh_offset"] + data[names["sh_offset"] :].index(b".debug_str_offsets")
            data[start : start + 18] = b".debug_str_offsetz"

        path = damaged(tmp_path, "riscv32", "unindexed.elf", change)
        assert refusal(path) == (
            f"'{path.as_posix()}' is not an ELF image this tool can read: AssertionError"
        )

    def test_debug_information_compressed_with_zstd_names_gz_zlib(self, tmp_path: Path) -> None:
        """pyelftools reads zlib alone, and answers zstd - gcc's -gz=zstd, measured with gcc 15.2
        - with "Unknown compression type: 0x2"."""

        def change(data: bytearray, elf: ELFFile) -> None:
            for section in elf.iter_sections():
                if section.compressed:
                    # ch_type, the compression header's first word: ELFCOMPRESS_ZSTD.
                    data[section["sh_offset"] : section["sh_offset"] + 4] = (2).to_bytes(4, "big")

        path = damaged(tmp_path, "s390x", "zstd.elf", change)
        assert refusal(path) == (
            f"'{path.as_posix()}' is not an ELF image this tool can read: its debug information "
            f"is compressed with zstd, which this tool does not read; build it with -gz=zlib"
        )

    @pytest.mark.parametrize(
        ("row", "left"),
        [
            ("x86_64", []),
            ("x86_64", [".debug_aranges"]),
            ("gc-sections", [".debug_aranges", ".debug_rnglists"]),
            ("clang-thin", [".debug_frame"]),
        ],
    )
    def test_debug_information_compressed_in_the_old_form_is_read(
        self, tmp_path: Path, row: str, left: list[str]
    ) -> None:
        """What a linker makes of a program of some size under
        ``--compress-debug-sections=zlib-gnu``. It leaves a section that does not get smaller as it
        is, and one that nothing read points into stops nothing."""
        path = in_the_old_form(tmp_path, row, *left)
        assert open_image(path).variables == open_image(FIXTURES / f"{row}.elf").variables

    @pytest.mark.parametrize(
        "left",
        [
            ".debug_abbrev",
            ".debug_addr",
            ".debug_info",
            ".debug_line",
            ".debug_line_str",
            ".debug_loclists",
            ".debug_rnglists",
            ".debug_str",
            ".debug_str_offsets",
        ],
    )
    def test_debug_information_compressed_in_part_names_the_tool_that_undoes_it(
        self, tmp_path: Path, left: str
    ) -> None:
        """As a small program's is: pyelftools looks for every section under the name of the old
        form, or for none, and one that it did not find was an exception that says nothing of it."""
        path = in_the_old_form(tmp_path, "clang-thin", left)
        with pytest.raises(ElfReadError) as refused:
            _ = [(variable.type, variable.declared_at) for variable in open_image(path).variables]
        assert str(refused.value) == (
            f"'{path.as_posix()}' is not an ELF image this tool can read: its debug information "
            f"is compressed in part, in the old form of .zdebug_info, which this tool does not "
            f"read; undo it with objcopy --decompress-debug-sections"
        )

    def test_type_units_compressed_in_the_old_form_are_type_units(self, tmp_path: Path) -> None:
        path = in_the_old_form(tmp_path, "type-units-dwarf4")
        assert "its DWARF holds type units, which -fdebug-types-section writes" in refusal(path)

    def test_a_section_that_is_not_compressed_is_never_read_as_compressed(
        self, tmp_path: Path
    ) -> None:
        """.comment is read by nothing; its first word reading as zstd's compression type must
        not make the image one compressed with zstd."""

        def change(data: bytearray, elf: ELFFile) -> None:
            section = elf.get_section_by_name(".comment")
            assert not section.compressed
            data[section["sh_offset"] : section["sh_offset"] + 4] = (2).to_bytes(4, "little")

        path = damaged(tmp_path, "x86_64", "commented.elf", change)
        assert by_name(open_image(path), "Cal_Gain").address is not None


class TestCplusplus:
    """The reader is for C. A C++ shape it would describe wrongly is refused where it occurs."""

    BASE = die(
        "DW_TAG_structure_type",
        member(b"base_member", U8, DW_AT_data_member_location=0),
        DW_AT_name=b"Base",
        DW_AT_byte_size=1,
    )

    def test_a_structure_with_a_base_class_is_unsupported(self) -> None:
        derived = die(
            "DW_TAG_structure_type",
            die("DW_TAG_inheritance", of=self.BASE, DW_AT_data_member_location=0),
            member(b"own", U8, DW_AT_data_member_location=1),
            DW_AT_name=b"Derived",
            DW_AT_byte_size=2,
        )
        assert type_of(derived) == Unsupported("a structure with a base class")

    def test_a_static_member_is_unsupported(self) -> None:
        """At DWARF 4 gcc writes it as a member that is only declared, with no location."""
        with_static = die(
            "DW_TAG_structure_type",
            member(b"value", U8, DW_AT_data_member_location=0),
            member(b"counted", U8, DW_AT_external=EXTERNAL, DW_AT_declaration=DECLARATION),
            DW_AT_name=b"WithStatic",
            DW_AT_byte_size=1,
        )
        assert type_of(with_static) == Unsupported("a structure with a static member")

    @pytest.mark.parametrize(
        "marks",
        [{"DW_AT_external": EXTERNAL}, {"DW_AT_declaration": DECLARATION}],
        ids=["external", "declared"],
    )
    def test_either_mark_of_a_static_member_is_enough(self, marks: dict[str, Any]) -> None:
        with_static = die(
            "DW_TAG_structure_type",
            member(b"counted", U8, **marks),
            DW_AT_name=b"WithStatic",
            DW_AT_byte_size=1,
        )
        assert type_of(with_static) == Unsupported("a structure with a static member")

    @pytest.mark.parametrize(
        "location",
        [
            {"DW_AT_data_member_location": 0},
            {"DW_AT_data_bit_offset": 3, "DW_AT_bit_size": 2},
        ],
        ids=["a byte offset", "a bit offset"],
    )
    def test_a_member_with_a_location_of_its_own_is_described(
        self, location: dict[str, Any]
    ) -> None:
        plain = die(
            "DW_TAG_structure_type",
            member(b"x", U8, **location),
            DW_AT_name=b"Plain",
            DW_AT_byte_size=1,
        )
        found = type_of(plain)
        assert isinstance(found, Struct)
        assert [m.name for m in found.members] == ["x"]

    def test_at_dwarf_5_a_static_member_is_written_apart_and_the_structure_is_its_storage(
        self,
    ) -> None:
        """gcc writes the static as a ``DW_TAG_variable`` child of the structure, which is no
        member of the object: the structure is described by what it stores."""
        with_static = die(
            "DW_TAG_structure_type",
            member(b"value", U8, DW_AT_data_member_location=0),
            die("DW_TAG_variable", of=U8, DW_AT_name=b"counted", DW_AT_external=EXTERNAL),
            DW_AT_name=b"WithStatic",
            DW_AT_byte_size=1,
        )
        found = type_of(with_static)
        assert isinstance(found, Struct)
        assert [m.name for m in found.members] == ["value"]

    def test_a_variable_of_a_namespace_is_one_whose_definition_belongs_to_another_scope(
        self,
    ) -> None:
        """gcc writes ``ns::OnlyInNs`` at the unit's top with a reference to its declaration,
        which sits inside the namespace."""
        declaration = variable(
            b"OnlyInNs", located=False, DW_AT_declaration=DECLARATION, DW_AT_external=EXTERNAL
        )
        namespace = die("DW_TAG_namespace", declaration, DW_AT_name=b"ns")
        definition = die(
            "DW_TAG_variable",
            specification=declaration,
            DW_AT_location=Attr(AT, "DW_FORM_exprloc"),
        )
        (found,) = read(namespace, definition)
        assert (found.name, found.address, found.missing) == ("OnlyInNs", None, OTHER_SCOPE)
        assert found.external

    def test_a_definition_beside_its_declaration_at_the_top_is_a_variable_of_c(self) -> None:
        declaration = variable(b"Spec", located=False, DW_AT_declaration=DECLARATION)
        definition = die(
            "DW_TAG_variable",
            specification=declaration,
            DW_AT_location=Attr(AT, "DW_FORM_exprloc"),
        )
        (found,) = read(declaration, definition)
        assert (found.name, found.address, found.missing) == ("Spec", 0x100, "")

    def test_a_c_variable_of_the_same_short_name_is_the_one_a_name_asks_for(self) -> None:
        declaration = variable(b"Shared", located=False, DW_AT_declaration=DECLARATION)
        namespace = die("DW_TAG_namespace", declaration, DW_AT_name=b"ns")
        scoped = die(
            "DW_TAG_variable",
            specification=declaration,
            DW_AT_location=Attr(AT, "DW_FORM_exprloc"),
        )
        (found,) = read(namespace, scoped, variable(b"Shared"))
        assert (found.name, found.address, found.missing) == ("Shared", 0x100, "")


class TestTheImageOfCplusplus:
    """cplusplus.elf: arm-none-eabi-g++ at DWARF 4, a structure with a base class, one with a
    static member, a namespace's variable and a plain one."""

    def run(self, *names: str) -> tuple[list[str], list[tuple[str, str]]]:
        bag = DiagnosticBag()
        description = describe(
            open_image(FIXTURES / "cplusplus.elf"),
            list(names),
            scope="output",
            component=None,
            bag=bag,
        )
        described = [entry["definition"]["name"] for entry in description.interface]
        return described, [
            (d.check, d.message) for d in bag.sorted if d.check != "elf-not-inferred"
        ]

    def test_a_structure_with_a_base_class_is_refused_and_says_so(self) -> None:
        described, said = self.run("Cpp_Derived")
        assert described == []
        assert said == [
            (
                "elf-type-unsupported",
                "'Cpp_Derived' is a structure with a base class, which DDD cannot state",
            )
        ]

    def test_a_structure_with_a_static_member_is_refused_and_says_so(self) -> None:
        described, said = self.run("Cpp_Static")
        assert described == []
        assert said == [
            (
                "elf-type-unsupported",
                "'Cpp_Static' is a structure with a static member, which DDD cannot state",
            )
        ]

    @pytest.mark.parametrize("name", ["OnlyInNs", "counted"])
    def test_a_variable_defined_in_another_scope_is_no_candidate_by_its_short_name(
        self, name: str
    ) -> None:
        described, said = self.run(name)
        assert described == []
        assert said == [
            (
                "elf-no-storage",
                f"'{name}' is a variable of a C++ namespace or class, which DDD does not "
                f"read: it reads C, and a short name does not say which one it is",
            )
        ]

    def test_a_plain_variable_beside_them_is_described(self) -> None:
        described, said = self.run("Cpp_Plain")
        assert (described, said) == (["Cpp_Plain"], [])


class TestUnitsThatDisagreeInTheImage:
    """units-disagree.elf and units-undescribed.elf: what an ordinary linker makes of two units
    that state one name two ways."""

    TAIL = ": one name at one address is one variable, so no one description of it is right"

    def run(self, image: str, *names: str) -> tuple[list[str], list[tuple[str, str]]]:
        bag = DiagnosticBag()
        opened = open_image(FIXTURES / f"{image}.elf")
        description = describe(opened, list(names), scope="output", component=None, bag=bag)
        described = [entry["definition"]["name"] for entry in description.interface]
        return described, [
            (d.check, d.message) for d in bag.sorted if d.check != "elf-not-inferred"
        ]

    def address(self, image: str, name: str) -> int:
        (address,) = {
            variable.address
            for variable in open_image(FIXTURES / f"{image}.elf").variables
            if variable.name == name and variable.address is not None
        }
        return address

    @pytest.mark.parametrize(
        ("name", "first", "second"),
        [
            ("Disagree_Cal", 2, 4),
            ("Disagree_Shared", 8, 16),
            ("Disagree_Weak", 2, 4),
        ],
        ids=["a common symbol", "an array", "a weak definition over a strong one"],
    )
    def test_two_units_stating_two_sizes_are_named(
        self, name: str, first: int, second: int
    ) -> None:
        described, said = self.run("units-disagree", name)
        at = self.address("units-disagree", name)
        assert described == []
        assert said == [
            (
                "elf-type-conflict",
                f"'{name}' at {at:#x} is described as {first} bytes by 'disagree_a.c' and as "
                f"{second} bytes by 'disagree_b.c', and the symbol table holds it as {second} "
                f"bytes{self.TAIL}",
            )
        ]

    @pytest.mark.parametrize(
        ("image", "name", "first", "second"),
        [
            (
                "units-disagree",
                "Disagree_Kind",
                "as an unsigned integer of 4 bytes",
                "as a floating point number of 4 bytes",
            ),
            (
                "units-disagree",
                "Disagree_Order",
                "with 'Disagree_Order.raw' as an unsigned integer of 2 bytes at byte 0 of its "
                "structure",
                "with 'Disagree_Order.age' as an unsigned integer of 2 bytes at byte 0 of its "
                "structure",
            ),
            (
                "units-disagree",
                "Disagree_Mode",
                "with the enumerator 'DISAGREE_ON' of 'Disagree_Mode' as 1",
                "with the enumerator 'DISAGREE_ON' of 'Disagree_Mode' as 2",
            ),
            (
                "units-disagree",
                "Disagree_Number",
                "as an unsigned integer enumeration of 4 bytes and 2 enumerators",
                "as an unsigned integer of 4 bytes",
            ),
            (
                "units-disagree",
                "Disagree_Access",
                "as a volatile unsigned integer of 4 bytes",
                "as an unsigned integer of 4 bytes",
            ),
            (
                "clang-lto",
                "Lto_Disputed",
                "as an unsigned integer of 4 bytes",
                "as a floating point number of 4 bytes",
            ),
            (
                "clang-thin",
                "Lto_Disputed",
                "as an unsigned integer of 4 bytes",
                "as a floating point number of 4 bytes",
            ),
        ],
    )
    def test_two_units_stating_two_types_of_one_size_are_named(
        self, image: str, name: str, first: str, second: str
    ) -> None:
        described, said = self.run(image, name)
        units = ("disagree_a.c", "disagree_b.c")
        if image != "units-disagree":
            units = ("clang_lto_a.c", "clang_lto_b.c")
        assert described == []
        assert said == [
            (
                "elf-type-conflict",
                f"'{name}' at {self.address(image, name):#x} is described {first} by '{units[0]}' "
                f"and {second} by '{units[1]}'{self.TAIL}",
            )
        ]

    @pytest.mark.parametrize("name", ["Disagree_Agreed", "Disagree_Spelt"])
    def test_units_stating_one_type_are_one_variable(self, name: str) -> None:
        """In one spelling, and in two: a typedef of a row in one unit."""
        described, said = self.run("units-disagree", name)
        assert (described, said) == ([name], [])

    @pytest.mark.parametrize("image", ["clang-lto", "clang-thin"])
    def test_a_definition_link_time_optimisation_dropped_asks_for_no_prefix(
        self, image: str
    ) -> None:
        """``Lto_Replaced`` is weak in the first unit, whose description has no address left, and
        is taken by a prefix that names that unit still, as where nothing was optimised."""
        assert self.run(image, "Lto_Replaced") == (["Lto_Replaced"], [])
        assert self.run(image, "clang_lto_a.c:Lto_Replaced") == (["Lto_Replaced"], [])

    def test_statics_of_two_types_at_one_address_are_chosen_by_their_unit(self) -> None:
        """``Merged_Map`` is two constants of one content, which lld put at one address."""
        assert self.address("clang-merged", "Merged_Map")
        described, said = self.run("clang-merged", "Merged_Map")
        assert (described, [check for check, _ in said]) == ([], ["elf-symbol-ambiguous"])
        found = {
            unit: from_elf("clang-merged", f"{unit}:Merged_Map")
            for unit in ("clang_merged_a.c", "clang_merged_b.c")
        }
        assert [(d["Merged_Map"]["datatype"], said) for d, said in found.values()] == [
            ("uint8", []),
            ("sint8", []),
        ]

    def test_a_unit_prefix_does_not_hide_the_other_unit_s_description(self) -> None:
        described, said = self.run("units-disagree", "disagree_b.c:Disagree_Cal")
        at = self.address("units-disagree", "Disagree_Cal")
        assert described == []
        assert said == [
            (
                "elf-type-conflict",
                f"'Disagree_Cal' at {at:#x} is described as 2 bytes by 'disagree_a.c' and as "
                f"4 bytes by 'disagree_b.c', and the symbol table holds it as 4 bytes{self.TAIL}",
            )
        ]

    @pytest.mark.parametrize("name", ["Undescribed_Common", "Undescribed_Weak"])
    def test_a_description_is_held_against_the_symbol_s_size(self, name: str) -> None:
        described, said = self.run("units-undescribed", name)
        at = self.address("units-undescribed", name)
        assert described == []
        assert said == [
            (
                "elf-type-conflict",
                f"'{name}' at {at:#x} is described as 2 bytes by 'undescribed_a.c', and the "
                f"symbol table holds it as 4 bytes{self.TAIL}",
            )
        ]


def from_elf(image: str, *names: str) -> tuple[dict[str, dict[str, Any]], list[tuple[str, str]]]:
    """What ``ddd tool from-elf`` describes of ``image``, by name, and what it reports of it, but
    for the note every description ends with."""
    bag = DiagnosticBag()
    opened = open_image(FIXTURES / f"{image}.elf")
    description = describe(opened, list(names), scope="output", component=None, bag=bag)
    described = {
        entry["definition"]["name"]: entry["definition"] for entry in description.interface
    }
    return described, [(d.check, d.message) for d in bag.sorted if d.check != "elf-not-inferred"]


def declared_in(source: str, text: str) -> Declared:
    """Where ``source`` holds ``text``, as the debug information of its image names the place."""
    lines = (FIXTURES / "src" / source).read_text(encoding="utf-8").splitlines()
    (line,) = [number for number, held in enumerate(lines, start=1) if text in held]
    return Declared(source, line)


EXTERNS_H = {
    "Extern_Gain": "",
    "Extern_Row": "[4]",
    "Extern_Table": "[]",
    "Extern_Grid": "[][3]",
    "Extern_Order": "",
    "Extern_Mode": "",
    "Extern_Open": "[]",
    "Extern_Spelt": "",
    "Extern_View": "",
    "Extern_Poll": "",
}
"""What tests/fixtures/elf/src/externs.h declares, each with the dimensions it states."""


class TestUnitsThatDeclareOtherwiseInTheImage:
    """externs-disagree.elf: externs_a.c and externs_b.c declare what externs_def.c defines, by the
    header externs.h, which is out of date."""

    def test_each_declaration_says_which_directory_its_unit_was_compiled_in(self) -> None:
        """Which the fixture's build maps to the current one, as ``-ffile-prefix-map`` does."""
        image = open_image(FIXTURES / "externs-disagree.elf")
        assert {entry.declared_at.directory for entry in image.declarations} == {"."}

    def test_what_the_header_declares_is_of_each_unit_that_reads_it(self) -> None:
        """``Extern_Bound`` is not among it, which externs_a.c gives the symbol ``Extern_Raw``."""
        image = open_image(FIXTURES / "externs-disagree.elf")
        assert [(entry.name, entry.unit, entry.declared_at) for entry in image.declarations] == [
            (name, unit, declared_in("externs.h", f" {name}{dimensions};"))
            for unit in ("externs_a.c", "externs_b.c")
            for name, dimensions in EXTERNS_H.items()
        ]

    def test_each_line_that_is_out_of_date_is_warned_about_and_the_definitions_described(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Every variable of the image is asked for, the ones it holds beside the header's
        among them, and the command finds no error."""
        image = FIXTURES / "externs-disagree.elf"
        assert main(["tool", "from-elf", str(image), "Extern_*", "--component", "C"]) == EXIT_OK
        captured = capsys.readouterr()
        described = {
            entry["definition"]["name"]: entry["definition"]
            for entry in json.loads(captured.out)["component"]["interface"]
        }
        assert {name: found.get("datatype") for name, found in described.items()} == {
            "Extern_Bound": "uint32",
            "Extern_Gain": "uint32",
            "Extern_Grid": "sint16",
            "Extern_Inner": "uint32",
            "Extern_Mode": "uint32",
            "Extern_Open": "uint16",
            "Extern_Order": None,
            "Extern_Poll": "uint32",
            "Extern_Raw": "uint32",
            "Extern_Row": "uint16",
            "Extern_Spelt": "uint16",
            "Extern_Table": "uint16",
            "Extern_Unread": "uint32",
            "Extern_View": "uint32",
        }
        array = "as an array {} whose element is {}"
        member = "with 'Extern_Order.age' as {} integer of 2 bytes at byte 2 of its structure"
        short, signed = "an unsigned integer of 2 bytes", "a signed integer of 2 bytes"
        number = "a floating point number of 4 bytes"
        warned = "".join(
            f"externs.h:{declared_in('externs.h', f' {name}{EXTERNS_H[name]};').line}: "
            f"warning[elf-extern-conflict]: '{name}' is declared {declared} by 'externs_a.c' and "
            f"'externs_b.c', and defined {defined} by 'externs_def.c': the linker does not compare "
            f"the two, so code compiled with that declaration uses the variable as what it is not\n"
            f"    note: externs_def.c:{declared_in('externs_def.c', f'{name}{text}').line}: "
            f"defined here\n"
            for name, declared, defined, text in (
                ("Extern_Gain", f"as {number}", "as an unsigned integer of 4 bytes", " = 1;"),
                (
                    "Extern_Grid",
                    array.format("[][3]", signed),
                    array.format("[2][4]", signed),
                    "[2][4];",
                ),
                ("Extern_Order", member.format("a signed"), member.format("an unsigned"), ";"),
                ("Extern_Row", array.format("[4]", short), array.format("[8]", short), "[8];"),
                ("Extern_Table", array.format("[]", number), array.format("[8]", short), "[8];"),
            )
        )
        assert captured.err.startswith(warned)
        assert "5 warnings, 1 info\n" in captured.err


class TestAModuleThatKeepsItsNamesInTheImage:
    """module-localized.elf: a module whose variables were made local before it was linked, beside
    an application that has two of their names as well. What module_use.c declares is right for
    those two, and of another type than the application's."""

    def declared(self, path: str = "module-localized") -> list[tuple[str, str]]:
        """Each declaration that can be of no other variable than the one described."""
        image = open_image(FIXTURES / f"{path}.elf")
        return [
            (entry.name, entry.unit)
            for entry in image.declarations
            if not image.may_be_of_another(entry)
        ]

    def test_only_the_one_whose_name_nothing_else_has_is_known_to_be_meant(self) -> None:
        assert self.declared() == [("Module_Own", "module_use.c")]

    @pytest.mark.parametrize(
        ("stated", "may"),
        [
            ({"type": "STT_NOTYPE", "size": 0}, True),
            ({"bind": "STB_LOCAL"}, True),
            ({"type": "STT_TLS"}, True),
            ({"type": "STT_COMMON"}, True),
            ({"shndx": "SHN_ABS"}, True),
            ({"shndx": "SHN_UNDEF", "value": 0, "size": 0}, True),
            ({"size": 2}, False),
            ({"type": "STT_FUNC"}, False),
            ({"type": "STT_FILE", "bind": "STB_LOCAL"}, False),
            ({"value": 0x40300C}, False),
        ],
        ids=[
            "a label",
            "made local",
            "of each thread",
            "common to several units",
            "absolute, as a linker script states one",
            "undefined, as of another image",
            "of another size than the declarations",
            "a function",
            "a source file",
            "at the variable described",
        ],
    )
    def test_the_symbol_of_a_variable_no_unit_describes_may_be_what_a_unit_was_given(
        self, tmp_path: Path, stated: dict[str, Any], may: bool
    ) -> None:
        """An assembler gives a label neither a type nor a size, and the module's own may be the
        one that no unit describes, whose symbol is local as a ``static``'s is. A function is no
        variable, though it may have the name of one."""
        held = [("Module_Undescribed", "module_app.c"), ("Module_Undescribed", "module_use.c")]
        edited = restated("Module_Undescribed", "STB_GLOBAL", stated)
        image = with_symbols(tmp_path, "module-localized", edited)
        assert self.declared(image) == [*([] if may else held), ("Module_Own", "module_use.c")]

    def test_a_symbol_the_image_only_asks_for_has_no_address(self, tmp_path: Path) -> None:
        """Its entry states 0, where a variable may be on a target whose memory starts there."""

        def undefined(symbol: Any, entry: bytearray) -> None:
            if symbol.name == "Module_Own":
                entry[6:24] = bytes(18)  # st_shndx, st_value and st_size

        path = FIXTURES / f"{with_symbols(tmp_path, 'module-localized', undefined)}.elf"
        with path.open("rb") as stream:
            found = _symbol_table(ELFFile(stream)).of_variables
        assert {each for each in found if each[0] == "Module_Own"} == {("Module_Own", None, 0)}

    def test_only_that_one_is_warned_about(self) -> None:
        _, said = from_elf(
            "module-localized", "module_app.c:Module_Dropped", "Module_Undescribed", "Module_Own"
        )
        assert said == [
            (
                "elf-extern-conflict",
                "'Module_Own' is declared as a floating point number of 4 bytes by "
                "'module_use.c', and defined as an unsigned integer of 4 bytes by "
                "'module_def.c': the linker does not compare the two, so code compiled with that "
                "declaration uses the variable as what it is not",
            )
        ]


class TestTheOneGlobalOfAName:
    """``Image.globals``: where the program's own variable of each name is, of which a linker
    leaves one. Read off module-localized.elf, whose application has a ``Module_Undescribed`` at
    0x403004 and whose module has one of its own, made local, at 0x40300c."""

    def edited(self, tmp_path: Path, bind: str, stated: Mapping[str, Any]) -> list[int | None]:
        """Where the global ``Module_Undescribed`` is, the symbol of binding ``bind`` edited; empty
        where the image has none."""
        change = restated("Module_Undescribed", bind, stated)
        path = with_symbols(tmp_path, "module-localized", change)
        found = open_image(Path(f"{path}.elf")).globals
        return [at for name, at in found.items() if name == "Module_Undescribed"]

    def test_it_is_the_application_s_and_no_local_one(self) -> None:
        found = open_image(FIXTURES / "module-localized.elf").globals
        assert {name: at for name, at in found.items() if name.startswith("Module_")} == {
            "Module_Dropped": 0x403000,
            "Module_Undescribed": 0x403004,
        }

    @pytest.mark.parametrize(
        "stated",
        [
            {"bind": "STB_WEAK"},
            {"type": "STT_NOTYPE", "size": 0},
            {"type": "STT_COMMON"},
            {"shndx": "SHN_ABS"},
            {"visibility": "STV_HIDDEN"},
        ],
        ids=[
            "weak",
            "a label",
            "common to several units",
            "absolute, as a linker script states one",
            "hidden, as GNU ld leaves it in a program",
        ],
    )
    def test_every_global_symbol_that_may_be_of_a_variable_is_one(
        self, tmp_path: Path, stated: dict[str, Any]
    ) -> None:
        assert self.edited(tmp_path, "STB_GLOBAL", stated) == [0x403004]

    def test_one_at_address_0_is_one(self, tmp_path: Path) -> None:
        assert self.edited(tmp_path, "STB_GLOBAL", {"value": 0}) == [0]

    @pytest.mark.parametrize(
        "stated",
        [
            {"type": "STT_TLS"},
            {"type": "STT_FUNC"},
            {"shndx": "SHN_UNDEF", "value": 0, "size": 0},
            {"bind": "STB_WEAK", "shndx": "SHN_UNDEF", "value": 0, "size": 0},
        ],
        ids=[
            "of each thread",
            "a function",
            "undefined, as of another image",
            "weak and undefined, as of none",
        ],
    )
    def test_one_that_is_no_variable_at_an_address_is_at_none(
        self, tmp_path: Path, stated: dict[str, Any]
    ) -> None:
        """It is what the program means by the name all the same."""
        assert self.edited(tmp_path, "STB_GLOBAL", stated) == [None]

    @pytest.mark.parametrize(
        "stated",
        [{"bind": "STB_LOCAL"}, {"bind": "STB_LOCAL", "visibility": "STV_HIDDEN"}],
        ids=["local", "local and hidden"],
    )
    def test_a_local_symbol_is_of_none(self, tmp_path: Path, stated: dict[str, Any]) -> None:
        assert self.edited(tmp_path, "STB_GLOBAL", stated) == []

    @pytest.mark.parametrize(
        "stated", [{}, {"type": "STT_FUNC"}], ids=["two variables", "a function beside one"]
    )
    def test_two_of_one_name_are_not_one(self, tmp_path: Path, stated: dict[str, Any]) -> None:
        """No linker writes them, and a tool that puts two programs into one file may."""
        assert self.edited(tmp_path, "STB_LOCAL", {"bind": "STB_GLOBAL", **stated}) == []

    def test_one_that_two_tables_hold_is_one(self) -> None:
        """A program linked dynamically has a table of what it exports beside the whole one."""
        with (FIXTURES / "module-localized.elf").open("rb") as stream:
            table = ELFFile(stream).get_section_by_name(".symtab")
            once, twice = (
                _symbol_table(SimpleNamespace(iter_sections=lambda tables=tables: tables)).globals
                for tables in ([table], [table, table])
            )
        assert once == twice
        assert once["Module_Undescribed"] == 0x403004

    @pytest.mark.parametrize("turned", [False, True], ids=["first", "last"])
    def test_one_that_a_single_table_holds_is_one(self, turned: bool) -> None:
        """Be it the one of what a program exports, or the whole one, which alone has the hidden
        ones."""
        paths = FIXTURES / "module-localized.elf", FIXTURES / "module-hidden.elf"
        with paths[0].open("rb") as first, paths[1].open("rb") as second:
            tables = [ELFFile(stream).get_section_by_name(".symtab") for stream in (first, second)]
            tables[0].name = ".dynsym"
            if turned:
                tables.reverse()
            found = _symbol_table(SimpleNamespace(iter_sections=lambda: tables))
        assert found.globals["Module_Undescribed"] == 0x403004
        assert found.hidden == open_image(paths[1]).hidden


class TestTheHiddenSymbolsThatAreLocal:
    """``Image.hidden``: where a global of some unit is whose symbol was made local since. gold and
    lld do it with each hidden one of a program, and ``objcopy --localize-hidden`` with those of a
    module before the link: of which of the two a symbol is, it does not say."""

    def edited(self, tmp_path: Path, bind: str, stated: Mapping[str, Any]) -> dict[str, list[int]]:
        change = restated("Module_Undescribed", bind, stated)
        path = with_symbols(tmp_path, "module-localized", change)
        found = open_image(Path(f"{path}.elf")).hidden
        return {name: sorted(at) for name, at in found.items()}

    def test_lld_leaves_every_hidden_one_of_the_program_so(self) -> None:
        """module-hidden.elf: the ones of the module, made local before, were not hidden."""
        assert open_image(FIXTURES / "module-hidden.elf").hidden == {
            "Module_Dropped": {0x20225C},
            "Module_Alone": {0x202258},
            "Module_Undescribed": {0x202260},
        }

    @pytest.mark.parametrize("visibility", ["STV_HIDDEN", "STV_INTERNAL"])
    @pytest.mark.parametrize(
        "stated",
        [{}, {"type": "STT_NOTYPE", "size": 0}, {"shndx": "SHN_ABS"}],
        ids=["a variable", "a label", "absolute, as a linker script states one"],
    )
    def test_every_one_that_may_be_of_a_variable_is_one(
        self, tmp_path: Path, stated: dict[str, Any], visibility: str
    ) -> None:
        given = {"bind": "STB_LOCAL", "visibility": visibility, **stated}
        assert self.edited(tmp_path, "STB_GLOBAL", given) == {"Module_Undescribed": [0x403004]}

    def test_one_at_address_0_is_one(self, tmp_path: Path) -> None:
        given = {"bind": "STB_LOCAL", "visibility": "STV_HIDDEN", "value": 0}
        assert self.edited(tmp_path, "STB_GLOBAL", given) == {"Module_Undescribed": [0]}

    @pytest.mark.parametrize(
        "stated",
        [
            {"bind": "STB_LOCAL"},
            {"bind": "STB_LOCAL", "visibility": "STV_PROTECTED"},
            {"visibility": "STV_HIDDEN"},
            {"bind": "STB_LOCAL", "visibility": "STV_HIDDEN", "type": "STT_FUNC"},
            {"bind": "STB_LOCAL", "visibility": "STV_HIDDEN", "type": "STT_TLS"},
        ],
        ids=[
            "local alone, as a static's",
            "protected, which no linker makes local",
            "still the global, as GNU ld leaves one in a program",
            "a function's",
            "of each thread",
        ],
    )
    def test_no_other_symbol_is_one(self, tmp_path: Path, stated: dict[str, Any]) -> None:
        assert self.edited(tmp_path, "STB_GLOBAL", stated) == {}

    def test_one_beside_the_global_of_its_name_is_one(self, tmp_path: Path) -> None:
        """The module's own, hidden, beside the application's."""
        found = self.edited(tmp_path, "STB_LOCAL", {"visibility": "STV_HIDDEN"})
        assert found == {"Module_Undescribed": [0x40300C]}

    def test_two_of_one_name_are_both(self, tmp_path: Path) -> None:
        """The program's own and a module's, both hidden."""
        made = {"bind": "STB_LOCAL", "visibility": "STV_HIDDEN"}
        own = restated("Module_Undescribed", "STB_GLOBAL", made)
        module = restated("Module_Undescribed", "STB_LOCAL", made)

        def change(symbol: Any, entry: bytearray) -> None:
            own(symbol, entry)
            module(symbol, entry)

        path = with_symbols(tmp_path, "module-localized", change)
        assert open_image(Path(f"{path}.elf")).hidden == {
            "Module_Undescribed": {0x403004, 0x40300C}
        }


class TestTypesClangLeavesInAnotherUnit:
    """clang-lto.elf: clang_lto_b.c refers to the enum and the array type of clang_lto_a.c."""

    NAMES = ("Lto_First", "Lto_Second", "Lto_Mode", "Lto_Pair")

    def test_they_are_read_whichever_variable_is_asked_for_first(self) -> None:
        described, _ = from_elf("clang-lto", *self.NAMES)
        assert list(described) == list(self.NAMES)
        assert from_elf("clang-lto", *reversed(self.NAMES))[0] == described
        assert described["Lto_Mode"] == {
            "name": "Lto_Mode",
            "kind": "measurement",
            "datatype": "uint32",
            "conversion": {
                "kind": "enum",
                "name": "Lto_Mode_t",
                "enumerators": {"LTO_OFF": 0, "LTO_ON": 1, "LTO_FAULT": 200},
            },
            "init": 200,
            "volatile": True,
        }
        assert described["Lto_Pair"]["dimensions"] == [2]
        assert described["Lto_Pair"]["init"] == [0x0506, 0x0708]

    def test_each_is_declared_where_the_unit_holding_it_says(self) -> None:
        """clang_lto.h is file 3 of the first unit, and the second one has no file 3."""
        image = open_image(FIXTURES / "clang-lto.elf")
        mode = core(by_name(image, "Lto_Mode").type)
        assert isinstance(mode, Enum)
        assert mode.declared_at == declared_in("clang_lto.h", "LTO_FAULT = 200")
        assert by_name(image, "Lto_Mode").declared_at == declared_in(
            "clang_lto_b.c", "Lto_Mode_t Lto_Mode"
        )


class TestVariablesClangPutsIntoOneBlock:
    """clang-merged.elf: a block the linker kept, and one it discarded."""

    KEPT = (
        "Merged_Speed",
        "Merged_Torque",
        "Merged_Current",
        "Merged_Cell",
        "Merged_Curve",
        "Merged_Trace",
    )

    def test_each_is_where_its_symbol_is(self) -> None:
        image = open_image(FIXTURES / "clang-merged.elf")
        found = {name: by_name(image, name).address for name in self.KEPT}
        assert set(found.items()) <= image.objects
        assert len(set(found.values())) == len(self.KEPT)

    def test_each_is_described_with_the_value_its_source_gives_it(self) -> None:
        described, said = from_elf("clang-merged", *self.KEPT)
        assert {name: found.get("init") for name, found in described.items()} == {
            "Merged_Speed": 0x01020304,
            "Merged_Torque": 0x05060708,
            "Merged_Current": 0x090A0B0C,
            "Merged_Cell": None,
            "Merged_Curve": [1, 2, 3, *(0 for _ in range(10))],
            "Merged_Trace": [4, 5, 6, *(0 for _ in range(10))],
        }
        assert described["Merged_Cell"]["typename"] == "Merged_Cell_t"
        assert {check for check, _ in said} == {"elf-types-omitted", "elf-init-dropped"}

    @pytest.mark.parametrize("name", ["Merged_Lost", "Merged_Gone"], ids=["first", "second"])
    def test_a_variable_of_the_discarded_block_says_so(self, name: str) -> None:
        described, said = from_elf("clang-merged", name)
        assert (described, said) == (
            {},
            [("elf-no-storage", f"'{name}' has no address in the image: {DISCARDED}")],
        )


def with_symbols(tmp_path: Path, image: str, change: Callable[[Any, bytearray], None]) -> str:
    """A copy of ``image`` whose symbol table ``change`` edited: it is given each symbol, and the
    bytes of its entry to write to. Its path, as :func:`from_elf` takes one."""
    source = FIXTURES / f"{image}.elf"
    data = bytearray(source.read_bytes())
    with source.open("rb") as stream:
        table = ELFFile(stream).get_section_by_name(".symtab")
        assert table is not None
        size = table["sh_entsize"]
        for index, symbol in enumerate(table.iter_symbols()):
            at = table["sh_offset"] + index * size
            entry = bytearray(data[at : at + size])
            change(symbol, entry)
            data[at : at + size] = entry
    path = tmp_path / f"{image}.elf"
    path.write_bytes(bytes(data))
    return str(path.with_suffix(""))


def restated(name: str, bind: str, stated: Mapping[str, Any]) -> Callable[[Any, bytearray], None]:
    """A change for :func:`with_symbols`, of a little endian image of 64 bits: the symbol ``name``
    of binding ``bind`` states what ``stated`` has, and what it stated of the rest."""

    def change(symbol: Any, entry: bytearray) -> None:
        if (symbol.name, symbol["st_info"]["bind"]) != (name, bind):
            return
        info = {**symbol["st_info"], **stated}
        entry[4] = ENUM_ST_INFO_BIND[info["bind"]] << 4 | ENUM_ST_INFO_TYPE[info["type"]]
        if "visibility" in stated:
            entry[5] = ENUM_ST_VISIBILITY[stated["visibility"]]
        if "shndx" in stated:
            entry[6:8] = ENUM_ST_SHNDX[stated["shndx"]].to_bytes(2, "little")
        entry[8:16] = stated.get("value", symbol["st_value"]).to_bytes(8, "little")
        entry[16:24] = stated.get("size", symbol["st_size"]).to_bytes(8, "little")

    return change


class TestVariablesAnOptimisationRenames:
    """clang-lto.elf and clang-thin.elf: the symbol of a static that moved, or whose name another
    unit has too, is its name, a dot and more, and so is the one of a structure that was reduced
    to its one member. No name of C holds a dot, so what stands before it is the variable's."""

    IMAGES = ("clang-lto", "clang-thin", "clang-thin-no-locals")

    @pytest.mark.parametrize("image", IMAGES)
    @pytest.mark.parametrize(
        ("asked", "init"),
        [
            ("clang_lto_a.c:Lto_Count", 0x11121314),
            ("clang_lto_b.c:Lto_Count", 0x21222324),
            ("Lto_Only", 0x3132),
            ("Lto_Apart", 0x4142),
        ],
    )
    def test_a_static_is_described_with_the_value_its_source_gives_it(
        self, image: str, asked: str, init: int
    ) -> None:
        described, said = from_elf(image, asked)
        assert ([found["init"] for found in described.values()], said) == ([init], [])

    @pytest.mark.parametrize("image", ["clang-lto", "clang-thin"])
    def test_a_global_reduced_to_its_one_member_is_described(self, image: str) -> None:
        assert ("Lto_Box", by_name(open_image(FIXTURES / f"{image}.elf"), "Lto_Box").address) in (
            open_image(FIXTURES / f"{image}.elf").objects
        )
        described, _ = from_elf(image, "Lto_Box")
        assert described["Lto_Box"]["typename"] == "Lto_Box_t"

    def test_what_is_left_of_a_global_without_one_of_its_members_has_no_address(self) -> None:
        described, said = from_elf("clang-lto", "Lto_Shared")
        assert (described, said) == (
            {},
            [("elf-no-storage", f"'Lto_Shared' has no address in the image: {NOT_AN_ADDRESS}")],
        )

    def test_a_static_whose_symbol_is_another_s_was_discarded(self, tmp_path: Path) -> None:
        """The name before the dot is what is held to the variable's, whole."""

        def moved(symbol: Any, entry: bytearray) -> None:
            if symbol.name == "Lto_Count.3":
                entry[0:4] = struct.pack("<I", symbol["st_name"] + 1)  # its name from the "t" on

        described, said = from_elf(
            with_symbols(tmp_path, "clang-lto", moved), "clang_lto_b.c:Lto_Count"
        )
        assert described == {}
        assert [check for check, _ in said] == ["elf-no-storage"]
        assert "the symbol table holds no object named 'Lto_Count' at" in said[0][1]

    def test_the_names_of_the_symbols_stay_what_the_symbol_table_holds(self) -> None:
        """They answer whether a name nothing describes is in the image, and none is renamed."""
        image = open_image(FIXTURES / "clang-lto.elf")
        assert {"Lto_Box.0", "Lto_Count", "Lto_Count.3"} <= image.symbols
        assert "Lto_Box" not in image.symbols


class TestImagesWithoutTheSymbolsOfTheirStatics:
    """``-Wl,-x`` drops the local symbols of the units, and with them what tells a static the
    linker kept from one it discarded. A symbol of local binding does not say that they are there:
    a linker writes its own, and makes the hidden ones of the units local. A file symbol does,
    which every unit of C has one of, and which goes with the others."""

    def test_a_static_is_described_beside_the_linker_s_own_local_symbol(self) -> None:
        with (FIXTURES / "no-local-symbols.elf").open("rb") as stream:
            table = ELFFile(stream).get_section_by_name(".symtab")
            assert table is not None
            assert [
                (symbol.name, symbol["st_info"]["type"])
                for symbol in table.iter_symbols()
                if symbol.name and symbol["st_info"]["bind"] == "STB_LOCAL"
            ] == [("_GLOBAL_OFFSET_TABLE_", "STT_OBJECT")]
        described, said = from_elf("no-local-symbols", "Gold_Static")
        assert (list(described), said) == (["Gold_Static"], [])

    def test_a_static_is_described_beside_hidden_symbols_made_local(self) -> None:
        described, said = from_elf("clang-thin-no-locals", "Lto_Apart")
        assert (list(described), said) == (["Lto_Apart"], [])

    def test_the_file_symbols_alone_say_nothing_of_the_statics(self, tmp_path: Path) -> None:
        """A tool can drop the local objects and spare the file symbols. The renamed statics,
        whose symbols GNU ld leaves global, do not speak for the others then."""

        def dropped(symbol: Any, entry: bytearray) -> None:
            kind = symbol["st_info"]
            if kind["type"] == "STT_OBJECT" and kind["bind"] == "STB_LOCAL":
                entry[:] = bytes(len(entry))  # as the one entry that names no symbol

        image = with_symbols(tmp_path, "clang-thin", dropped)
        described, said = from_elf(image, "Lto_Apart")
        assert (list(described), said) == (["Lto_Apart"], [])

    def test_a_static_the_linker_discarded_is_told_where_the_symbols_are_kept(
        self, tmp_path: Path
    ) -> None:
        def renamed(symbol: Any, entry: bytearray) -> None:
            if symbol.name == "Gold_Static":
                entry[0:4] = struct.pack("<I", symbol["st_name"] + 1)

        image = with_symbols(tmp_path, "gold-gc-sections", renamed)
        assert [check for check, _ in from_elf(image, "Gold_Static")[1]] == ["elf-no-storage"]


class TestSymbolsWithoutAType:
    """gcc for Arm writes a size and no type for the symbol of a ``static`` that starts at zero, at
    ``-O0`` for one (14.2, measured): the image has the variable all the same. A label has neither,
    and is no variable's, whatever its name and its address."""

    def untyped(self, tmp_path: Path, *, sized: bool) -> str:
        def changed(symbol: Any, entry: bytearray) -> None:
            if symbol.name == "Static_Used":
                entry[12] &= 0xF0  # st_info: its binding alone
                if not sized:
                    entry[8:12] = bytes(4)  # st_size

        return with_symbols(tmp_path, "armv7m", changed)

    def test_one_that_states_a_size_is_a_variable_s(self, tmp_path: Path) -> None:
        described, said = from_elf(self.untyped(tmp_path, sized=True), "Static_Used")
        assert (described, said) == from_elf("armv7m", "Static_Used")
        assert list(described) == ["Static_Used"]

    def test_one_that_states_none_is_a_label(self, tmp_path: Path) -> None:
        described, said = from_elf(self.untyped(tmp_path, sized=False), "Static_Used")
        assert (described, [check for check, _ in said]) == ({}, ["elf-no-storage"])


class TestSectionsOverlaidInTheImage:
    """sections-overlaid.elf: a linker script overlays .page1 and .page2 at 0x20000."""

    def described(self, *names: str) -> dict[str, dict[str, Any]]:
        bag = DiagnosticBag()
        description = describe(
            open_image(FIXTURES / "sections-overlaid.elf"),
            list(names),
            scope="output",
            component=None,
            bag=bag,
        )
        assert not bag.has_errors
        return {entry["definition"]["name"]: entry["definition"] for entry in description.interface}

    def test_two_sections_hold_the_one_address(self) -> None:
        image = open_image(FIXTURES / "sections-overlaid.elf")
        assert [s.name for s in image.sections if s.address == 0x20000] == [".page1", ".page2"]

    @pytest.mark.parametrize("size", [4, 8], ids=["one size", "two sizes"])
    def test_two_symbols_of_one_name_at_the_address_say_neither_size_nor_section(
        self, tmp_path: Path, size: int
    ) -> None:
        """Two statics of one name, one on each page: what the last symbol says is not the first
        variable's, whose section and whose initial value would be the other's."""

        def named(symbol: Any, entry: bytearray) -> None:
            if symbol.name == "Page1_Var":
                names["Page1_Var"] = symbol["st_name"]
            if symbol.name == "Page2_Var":
                entry[0:4] = struct.pack("<I", names["Page1_Var"])
                entry[16:24] = struct.pack("<Q", size)

        names: dict[str, int] = {}
        image = with_symbols(tmp_path, "sections-overlaid", named)
        assert len(names) == 1
        described, said = from_elf(image, "Page1_Var")
        assert (described, [check for check, _ in said]) == ({}, ["elf-section-ambiguous"])

    def test_each_variable_is_in_the_section_its_symbol_names_with_its_values(self) -> None:
        found = self.described("Page1_Var", "Page2_Var")
        assert {name: (d["section"], d["init"]) for name, d in found.items()} == {
            "Page1_Var": (".page1", 0x11111111),
            "Page2_Var": (".page2", 0x22222222),
        }

    @pytest.mark.parametrize(
        ("asked", "symbols", "strings", "init"),
        [
            ("Page2", {b"Page2_Var": b"Page2.Var"}, {b"Page2_Var": b"Page2\0Var"}, 0x22222222),
            (
                "Page",
                {b"Page1_Var": b"Page\0_Var", b"Page2_Var": b"Page._Var"},
                {b"Page1_Var": b"Page\0_Var"},
                0x11111111,
            ),
        ],
        ids=["a renamed symbol", "beside one of its own name"],
    )
    def test_a_renamed_symbol_names_the_section_of_its_variable(
        self,
        tmp_path: Path,
        asked: str,
        symbols: dict[bytes, bytes],
        strings: dict[bytes, bytes],
        init: int,
    ) -> None:
        """A copy whose symbols and variables are named otherwise, at the length they have: the
        symbol of a name of its own decides, and one that goes on after a dot where there is
        none."""
        data = bytearray((FIXTURES / "sections-overlaid.elf").read_bytes())
        with (FIXTURES / "sections-overlaid.elf").open("rb") as stream:
            elf = ELFFile(stream)
            for name, changes in ((".strtab", symbols), (".debug_str", strings)):
                section = elf.get_section_by_name(name)
                assert section is not None
                begin, size = section["sh_offset"], section["sh_size"]
                held = bytes(data[begin : begin + size])
                for old, new in changes.items():
                    assert held.count(old) == 1
                    held = held.replace(old, new)
                data[begin : begin + size] = held
        path = tmp_path / "renamed.elf"
        path.write_bytes(bytes(data))
        described, _ = from_elf(str(path.with_suffix("")), asked)
        assert described[asked]["init"] == init

    def test_the_manifest_states_the_sections_the_toolchain_gave_them(self) -> None:
        records = MANIFEST["negatives"]["sections-overlaid"]["variables"]
        assert {record["name"]: record["section"] for record in records} == {
            "Page1_Var": ".page1",
            "Page2_Var": ".page2",
        }


class TestWhereAnImageLoads:
    """``ET_DYN`` is what a position independent link writes: its addresses are offsets."""

    @pytest.mark.parametrize(("row", "relative"), [("x86_64", True), ("armv7m", False)])
    def test_an_image_is_load_relative_when_it_is_a_shared_object_type(
        self, row: str, relative: bool
    ) -> None:
        image = open_image(FIXTURES / f"{row}.elf")
        assert image.load_relative is relative
        assert MANIFEST["rows"][row]["image"]["elf_type"] == ("DYN" if relative else "EXEC")

    def test_the_debug_only_companion_of_a_pie_is_one_too(self) -> None:
        assert open_image(FIXTURES / "x86_64.debug").load_relative
