"""A build's addresses: the map a build writes after the link, the range the a2l holds the
addresses it states to, and the symbols an image places, over images built by hand."""

from __future__ import annotations

import importlib
import json
import sys
from collections.abc import Collection, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

import pytest
from elftools.elf.elffile import ELFFile

import ddd.addresses
from ddd.addresses import Placed, addresses_from_image, load_address_map
from ddd.backends.a2l.options import weigh_addresses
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
    Image,
    Member,
    Qualified,
    Section,
    Struct,
    Typedef,
    Unsupported,
    Variable,
    open_image,
)
from ddd.image_types import Apart
from test_elf import damaged
from test_image_types import Walked

FIXTURES = Path(__file__).parent / "fixtures" / "elf"


def refusal(path: Path) -> str:
    with pytest.raises(ValueError) as refused:
        load_address_map(path)
    return str(refused.value)


class TestTheMap:
    """The reader of the map, moved here from the a2l backend's tests. Each refusal is the
    sentence the reader printed before the move, read off it then and asserted whole."""

    def test_address_map_accepts_hex_and_decimal(self, tree: Path) -> None:
        path = tree / "addresses.json"
        path.write_text('{"A": "0x1000", "B": 32, "C": "40"}', encoding="utf-8")
        assert load_address_map(path) == {"A": 0x1000, "B": 32, "C": 40}

    @pytest.mark.parametrize(
        ("value", "said"),
        [
            ('"ff"', "is not an integer written in decimal or with a '0x' prefix: 'ff'"),
            ("true", "is not an integer: True"),
            ("null", "is not an integer: None"),
            ("[1]", "is not an integer: [1]"),
        ],
    )
    def test_address_map_rejects_anything_else(self, tree: Path, value: str, said: str) -> None:
        path = tree / "addresses.json"
        path.write_text(f'{{"A": {value}}}', encoding="utf-8")
        assert refusal(path) == f"{path.as_posix()}: address of 'A' {said}"

    def test_address_map_still_ignores_the_space_around_a_value(self, tree: Path) -> None:
        """The grammar holds the stripped text: a map is machine written, and a stray space
        around a number it got right is not what the strictness is for."""
        path = tree / "addresses.json"
        path.write_text('{"A": " 0x10 ", "B": "\\t32"}', encoding="utf-8")
        assert load_address_map(path) == {"A": 0x10, "B": 32}

    @pytest.mark.parametrize("value", ["0x1_0000", "+5", "١٢", "-5", "-0x10", "0b11", "0x"])
    def test_address_map_holds_a_spelled_address_to_the_two_documented_forms(
        self, tree: Path, value: str
    ) -> None:
        """``int()`` took every spelling python accepts, none of which section 6 offers.

        ``0x1_0000`` reached the a2l as ``0x00010000``, ``+5`` as ``0x00000005`` and the
        Arabic-Indic ``١٢`` as ``0x0000000C`` - from a file a linker script or a patch tool
        wrote, which is the argument for a strict grammar rather than a lenient one.
        """
        path = tree / "addresses.json"
        path.write_text(json.dumps({"A": value}), encoding="utf-8")
        assert refusal(path) == (
            f"{path.as_posix()}: address of 'A' is not an integer written in decimal or with a "
            f"'0x' prefix: {value!r}"
        )

    def test_address_map_refuses_a_symbol_stated_twice(self, tree: Path) -> None:
        """Python's json reader keeps the last of two equal keys, so the first address was
        dropped in silence - the loader refuses a repeated key for the same reason."""
        path = tree / "addresses.json"
        path.write_text('{"A": "0x10", "B": "0x20", "A": "0x30"}', encoding="utf-8")
        assert refusal(path) == (
            f"{path.as_posix()}: the address map names 'A' twice, with two addresses"
        )

    def test_address_map_reads_a_byte_order_mark(self, tree: Path) -> None:
        """Every other file the tool reads is read ``utf-8-sig``; a map written by a Windows
        tool or by Notepad was a json syntax error with python's advice to a programmer."""
        path = tree / "addresses.json"
        path.write_text('﻿{"A": "0x10"}', encoding="utf-8")
        assert load_address_map(path) == {"A": 0x10}

    def test_address_map_must_be_an_object(self, tree: Path) -> None:
        path = tree / "addresses.json"
        path.write_text("[1, 2]", encoding="utf-8")
        assert refusal(path) == (
            f"{path.as_posix()}: expected a json object mapping symbol names to addresses"
        )

    def test_an_address_map_that_is_not_json_names_the_file(self, tree: Path) -> None:
        """The words after the colon are json's own, read off it here rather than out of this
        test, as they may change between pythons."""
        path = tree / "addresses.json"
        path.write_text("{ not json", encoding="utf-8")
        with pytest.raises(json.JSONDecodeError) as decoded:
            json.loads("{ not json")
        assert refusal(path) == (
            f"the address map '{path.as_posix()}' is not valid json: {decoded.value}"
        )

    def test_an_address_map_that_cannot_be_read_names_it(self, tree: Path) -> None:
        path = tree / "nosuch.json"
        with pytest.raises(OSError) as refused:
            load_address_map(path)
        assert str(refused.value) == (
            f"cannot read the address map '{path.as_posix()}': No such file or directory"
        )

    def test_a_map_that_is_not_utf_8_names_the_file_and_what_wrote_it(self, tree: Path) -> None:
        """What Windows PowerShell's ``>`` writes: UTF-16 with its byte order mark. Python's
        own words about a byte at a position name no file and no remedy."""
        path = tree / "addresses.json"
        path.write_bytes(b"\xff\xfe" + '{"A": "0x10"}'.encode("utf-16-le"))
        assert refusal(path) == (
            f"the address map '{path.as_posix()}' is not valid json: it is not UTF-8 text, and "
            f"Windows PowerShell's > writes UTF-16; write the map as UTF-8"
        )

    def test_a_map_nested_deeper_than_the_reader_takes_is_refused_naming_the_file(
        self, tree: Path
    ) -> None:
        # The limit is the interpreter's, and a different one on each python: 200,000 is past
        # all of them, and a document that deep is 400 KB.
        depth = 200_000
        path = tree / "addresses.json"
        path.write_text("[" * depth + "]" * depth, encoding="utf-8")
        assert refusal(path) == (
            f"the address map '{path.as_posix()}' is not valid json: it is nested more "
            f"deeply than this tool reads"
        )

    def test_a_number_of_more_digits_than_the_reader_takes_is_refused_naming_the_file(
        self, tree: Path
    ) -> None:
        limit = sys.get_int_max_str_digits()
        assert limit > 0
        path = tree / "addresses.json"
        path.write_text('{"A": ' + "9" * (limit + 1) + "}", encoding="utf-8")
        assert refusal(path) == (
            f"{path.as_posix()}: the address map holds a number of more than {limit} digits, "
            f"which this tool does not read"
        )

    def test_an_address_written_in_more_digits_than_the_reader_takes_names_its_symbol(
        self, tree: Path
    ) -> None:
        limit = sys.get_int_max_str_digits()
        path = tree / "addresses.json"
        path.write_text('{"A": "' + "9" * (limit + 1) + '"}', encoding="utf-8")
        assert refusal(path) == (
            f"{path.as_posix()}: address of 'A' has more than {limit} digits, which this "
            f"tool does not read"
        )

    def test_a_number_of_as_many_digits_as_the_reader_takes_is_read(self, tree: Path) -> None:
        limit = sys.get_int_max_str_digits()
        path = tree / "addresses.json"
        path.write_text('{"A": ' + "9" * limit + "}", encoding="utf-8")
        assert load_address_map(path) == {"A": int("9" * limit)}

    @pytest.mark.parametrize("content", ["[1, 2]", '{"A": "nowhere"}', '{"A": 1, "A": 2}'])
    def test_every_complaint_about_a_map_spells_the_path_forward_slashed(
        self, tree: Path, content: str
    ) -> None:
        """As every other path this tool prints is spelled, and as the same messages about a
        description file already are; on Windows these carried backslashes. The fourth
        complaint, an address no ``ECU_ADDRESS`` holds, is the a2l backend's since the move,
        and ``tests/test_cli.py`` holds its path to the same spelling."""
        path = tree / "sub" / "addresses.json"
        path.parent.mkdir()
        path.write_text(content, encoding="utf-8")
        said = refusal(path)
        assert path.as_posix() in said
        assert "\\" not in said

    def test_every_entry_is_kept_whatever_its_value(self, tree: Path) -> None:
        """The reader checks how an address is written, never what it is; which addresses the a2l
        can state is ``weigh_addresses``' question, for the symbols it carries."""
        path = tree / "addresses.json"
        path.write_text('{"X": -16, "Y": "0x1FFFFFFFF"}', encoding="utf-8")
        assert load_address_map(path) == {"X": -16, "Y": 0x1_FFFF_FFFF}


class TestTheRange:
    """What an ``ECU_ADDRESS`` holds, weighed for the symbols the a2l carries alone."""

    @pytest.mark.parametrize("address", [-16, 0x1_FFFF_FFFF])
    def test_an_address_the_field_cannot_hold_is_refused_naming_the_symbol_and_where(
        self, address: int
    ) -> None:
        """A negative value renders as ``0x-0000010`` and a wider one as a 33 bit literal,
        either of which makes the whole a2l unreadable."""
        with pytest.raises(ValueError) as refused:
            weigh_addresses({"X": address}, ("X",), "build/addresses.json")
        assert str(refused.value) == (
            f"build/addresses.json: address of 'X' is {address}, outside the range "
            f"0 .. 0xFFFFFFFF that an a2l address can hold"
        )

    def test_both_ends_of_the_field_are_addresses(self) -> None:
        weigh_addresses({"Low": 0, "High": 0xFFFF_FFFF}, ("Low", "High"), "addresses.json")

    def test_an_address_the_a2l_never_states_is_not_weighed(self) -> None:
        """The documented recipe extracts every defined symbol of the image, which on a 64 bit
        host puts a hundred entries of the c runtime above 4 GB."""
        weigh_addresses({"X": 0x1000, "___crt_xc_end__": 0x1_4000_9018}, ("X",), "map.json")

    def test_the_first_address_out_of_range_is_named_in_the_order_of_the_map(self) -> None:
        with pytest.raises(ValueError) as refused:
            weigh_addresses({"Z": -1, "A": 0x1_0000_0000}, ("A", "Z"), "map.json")
        assert str(refused.value) == (
            "map.json: address of 'Z' is -1, outside the range 0 .. 0xFFFFFFFF that an a2l "
            "address can hold"
        )


U8 = Base("unsigned char", DW_ATE_UNSIGNED_CHAR, 1)
S8 = Base("signed char", DW_ATE_SIGNED_CHAR, 1)
U16 = Base("short unsigned int", DW_ATE_UNSIGNED, 2)
S16 = Base("short int", DW_ATE_SIGNED, 2)
U32 = Base("unsigned int", DW_ATE_UNSIGNED, 4)
U64 = Base("long long unsigned int", DW_ATE_UNSIGNED, 8)
F32 = Base("float", DW_ATE_FLOAT, 4)
PAIR = Struct("Pair_s", 2, (Member("lo", U8, 0), Member("hi", U8, 8)))
INLET = Struct(
    "Inlet_s",
    16,
    (Member("raw", Array(U16, (4,)), 0), Member("pair", PAIR, 64), Member("Level_2", U32, 96)),
)
CELL = Struct("Cell_s", 4, (Member("raw", U16, 0), Member("v", U16, 16)))
MIXED = Struct(
    "Mixed_s",
    16,
    (
        Member("a", U8, 0, 3),
        Member("b", S8, 3, 4),
        Member("c", U8, 8, 2),
        Member("value", U16, 16),
        Member("d", U32, 32, 20),
        Member("e", S16, 52, 7),
        Member("level", U8, 64),
        Member("count", U32, 96),
    ),
)
"""``uint8_t a:3; int8_t b:4; uint8_t c:2; uint16_t value; uint32_t d:20; int16_t e:7;
uint8_t level; uint32_t count;`` as gcc 15.2 lays it out for x86_64 (measured with its own
``offsetof`` and DWARF): ``c`` would cross a byte and starts the next one, ``e`` shares the
storage unit ``d`` started, and the value members land at bytes 2, 8 and 12."""


EVERYWHERE = Section(".data", 0, 1 << 64, 0)
"""A section holding every address a test names, so that the tests of a path or a name leave
where an address lies to the ones that ask."""


def image(
    *variables: Variable,
    symbols: frozenset[str] = frozenset(),
    objects: frozenset[tuple[str, int]] | None = None,
    sections: tuple[Section, ...] = (EVERYWHERE,),
    split_dwarf: bool = False,
    byte_order: Literal["little", "big"] = "little",
    global_at: Mapping[str, int | None] | None = None,
    hidden_at: Mapping[str, Collection[int]] | None = None,
) -> Image:
    """An image holding ``variables``. Unless ``objects`` says otherwise its symbol table holds
    each global at its address, as a linker that kept the variable leaves it. ``global_at`` is
    where the table has the one global of a name, of a size where ``objects`` holds it there, and
    None where that is no variable at an address; it says it of none where a test does not.
    ``hidden_at`` is where it has a name as a hidden symbol that is local, of a size as well."""
    stated = [(name, at) for name, at in (global_at or {}).items() if at is not None]
    stated += [(name, at) for name, found in (hidden_at or {}).items() for at in found]
    if objects is None:
        objects = frozenset(
            [
                *(
                    (variable.name, variable.address)
                    for variable in variables
                    if variable.external and variable.address is not None
                ),
                *stated,
            ]
        )
    return Image(
        Path("hand.elf"),
        byte_order,
        variables,
        sections,
        symbols,
        b"",
        objects,
        split_dwarf=split_dwarf,
        globals=dict(global_at or {}),
        hidden={name: frozenset(found) for name, found in (hidden_at or {}).items()},
        object_sizes=dict.fromkeys((key for key in stated if key in objects), 4),
    )


def stored(
    name: str,
    ctype: CType = U8,
    *,
    unit: str = "unit.c",
    address: int | None = 0x100,
    missing: str = "",
    external: bool = True,
) -> Variable:
    return Variable(name, unit, ctype, None, address, missing, external)


VALUE_AS_BITFIELD = (
    "the image holds '{}' as a bitfield, where the description states a value member"
)


def placed(img: Image, *symbols: str) -> Placed:
    return addresses_from_image(img, symbols)


def reason(img: Image, symbol: str) -> str:
    """Why ``img`` places ``symbol`` nowhere: the one reason, the symbol placed nowhere."""
    found = addresses_from_image(img, [symbol])
    assert found.addresses == {}
    (said,) = found.reasons.values()
    return said


class TestACplusplusScope:
    """A variable of a namespace is no candidate by its short name, so a DDD object of that name
    is not placed at it."""

    def test_a_variable_of_another_scope_places_nothing_and_says_why(self) -> None:
        img = image(stored("OnlyInNs", address=None, missing=OTHER_SCOPE))
        assert reason(img, "OnlyInNs") == f"'OnlyInNs' is {OTHER_SCOPE}"

    def test_a_c_variable_of_the_same_short_name_is_the_one_placed(self) -> None:
        img = image(stored("Shared", address=0x120))
        assert placed(img, "Shared").addresses == {"Shared": 0x120}

    def test_the_image_of_cplusplus_places_its_c_variable_and_not_the_namespace_s(self) -> None:
        found = placed(open_image(FIXTURES / "cplusplus.elf"), "Cpp_Plain", "OnlyInNs")
        assert sorted(found.addresses) == ["Cpp_Plain"]
        assert found.reasons == {"OnlyInNs": f"'OnlyInNs' is {OTHER_SCOPE}"}


class TestWhatTheImageDoesNotDefine:
    """``Placed.absent`` marks the symbols whose variable the image does not define at all, and
    no other reason: the ones a build without a feature leaves behind."""

    def absent(self, img: Image, *symbols: str) -> frozenset[str]:
        found = placed(img, *symbols)
        assert set(symbols) - set(found.addresses) == set(found.reasons)
        return found.absent

    def test_a_name_the_image_knows_nowhere_is_absent(self) -> None:
        assert self.absent(image(stored("Gain")), "Gian") == {"Gian"}

    def test_a_member_of_a_variable_it_does_not_define_is_absent_too(self) -> None:
        assert self.absent(image(), "Cells[0].raw") == {"Cells[0].raw"}

    def test_a_declaration_alone_with_no_symbol_is_absent(self) -> None:
        """A header's ``extern`` stays where the unit that defined the variable was left out."""
        img = image(stored("Gain", address=None, missing=DECLARED_ONLY))
        assert self.absent(img, "Gain") == {"Gain"}

    def test_a_declaration_alone_beside_a_symbol_of_its_name_is_not(self) -> None:
        img = image(
            stored("Gain", address=None, missing=DECLARED_ONLY), symbols=frozenset({"Gain"})
        )
        assert self.absent(img, "Gain") == frozenset()

    def test_a_name_only_the_symbol_table_holds_is_not(self) -> None:
        assert self.absent(image(symbols=frozenset({"Nodebug"})), "Nodebug") == frozenset()

    def test_a_static_is_not(self) -> None:
        img = image(stored("Gain", address=0x200, external=False))
        assert self.absent(img, "Gain") == frozenset()

    def test_globals_at_two_addresses_are_not(self) -> None:
        img = image(stored("Twice", unit="a.c", address=0x2000), stored("Twice", address=0x1000))
        assert self.absent(img, "Twice") == frozenset()

    def test_a_variable_with_no_storage_is_not(self) -> None:
        for missing in (FOLDED, REMOVED, DROPPED, DISCARDED, THREAD_LOCAL, NOT_AN_ADDRESS):
            img = image(stored("Gain", address=None, missing=missing))
            assert self.absent(img, "Gain") == frozenset(), missing

    def test_a_variable_the_linker_left_with_no_symbol_is_not(self) -> None:
        img = image(stored("Gain", address=0x100), objects=frozenset())
        assert self.absent(img, "Gain") == frozenset()

    def test_a_member_the_c_lacks_is_not(self) -> None:
        img = image(stored("P", PAIR, address=0x100))
        assert self.absent(img, "P.mid") == frozenset()


class TestTheVariable:
    """Which variable of the image a symbol names: the global of that name."""

    def test_an_object_is_placed_at_its_variable_s_address(self) -> None:
        img = image(stored("_Cal_Gain_2", U16, address=0x2000_0100))
        assert placed(img, "_Cal_Gain_2") == Placed({"_Cal_Gain_2": 0x2000_0100}, {})

    def test_a_static_of_a_global_s_name_never_stands_for_it(self) -> None:
        """The static comes first, in a unit of its own, and the global is the one placed."""
        img = image(
            stored("Gain", unit="a.c", address=0x200, external=False),
            stored("Gain", unit="b.c", address=0x100),
        )
        assert placed(img, "Gain") == Placed({"Gain": 0x100}, {})

    def test_a_global_only_a_static_of_its_name_outlives_is_not_placed(self) -> None:
        """A global renamed while a static of its old name lives on is reported missing rather than
        given the static's address."""
        img = image(stored("Gain", unit="a.c", address=0x200, external=False))
        assert reason(img, "Gain") == (
            "the image holds 'Gain' only as a static, and every object a dictionary describes "
            "is a global"
        )

    def test_a_common_pair_is_one_variable(self) -> None:
        """Two units describe one tentative definition at one address, as -fcommon or the
        common attribute make them."""
        img = image(
            stored("Counter", U32, unit="unit_a.c", address=0x300),
            stored("Counter", U32, unit="unit_b.c", address=0x300),
        )
        assert placed(img, "Counter") == Placed({"Counter": 0x300}, {})

    def test_a_name_the_image_does_not_describe_is_not_placed(self) -> None:
        assert reason(image(stored("Gain")), "Gian") == (
            "the image's debug information holds no variable named 'Gian'"
        )

    def test_a_name_only_the_symbol_table_holds_is_not_placed_naming_g(self) -> None:
        img = image(symbols=frozenset({"Nodebug_Counter"}))
        assert reason(img, "Nodebug_Counter") == (
            "the image's debug information holds no variable named 'Nodebug_Counter'; the "
            "symbol table holds it, so the unit defining it was built without debug "
            "information (-g)"
        )

    def test_a_name_only_declared_where_the_symbol_table_holds_it_is_not_placed_naming_g(
        self,
    ) -> None:
        """The definition file built without -g and a unit reading the global built with it:
        gcc writes that unit's ``extern`` declaration into its debug information, and the
        symbol table still holds the global."""
        img = image(
            stored("Gain", address=None, missing=DECLARED_ONLY), symbols=frozenset({"Gain"})
        )
        assert reason(img, "Gain") == (
            "the image's debug information only declares 'Gain'; the symbol table holds it, so "
            "the unit defining it was built without debug information (-g)"
        )

    def test_any_other_reason_of_a_name_the_symbol_table_holds_is_the_reader_s(self) -> None:
        """Only a declaration says that no unit with debug information defines the global."""
        img = image(stored("Gain", address=None, missing=FOLDED), symbols=frozenset({"Gain"}))
        assert reason(img, "Gain") == f"'Gain' has no address in the image: {FOLDED}"

    def test_a_name_only_the_symbol_table_holds_in_a_split_image_is_not_placed_naming_the_dwo(
        self,
    ) -> None:
        """``-gsplit-dwarf`` leaves a skeleton in the image and the debug information in ``.dwo``
        files beside it: the unit was built with ``-g``, and saying it was not sends the reader
        to what the build already did."""
        img = image(symbols=frozenset({"Cal_Gain"}), split_dwarf=True)
        assert reason(img, "Cal_Gain") == (
            "the image's debug information holds no variable named 'Cal_Gain'; the symbol "
            "table holds it, and the debug information of this image is in separate .dwo files "
            "(-gsplit-dwarf), which this tool does not read"
        )

    def test_a_name_only_declared_in_a_split_image_is_not_placed_naming_the_dwo(self) -> None:
        img = image(
            stored("Gain", address=None, missing=DECLARED_ONLY),
            symbols=frozenset({"Gain"}),
            split_dwarf=True,
        )
        assert reason(img, "Gain") == (
            "the image's debug information only declares 'Gain'; the symbol table holds it, and "
            "the debug information of this image is in separate .dwo files (-gsplit-dwarf), "
            "which this tool does not read"
        )

    def test_a_name_the_split_image_does_not_hold_at_all_is_still_absent(self) -> None:
        found = addresses_from_image(image(split_dwarf=True), ["Gone"])
        assert found.absent == frozenset({"Gone"})

    @pytest.mark.parametrize("symbol", ["Notyped.raw[0]", "Notyped[0]"])
    def test_a_path_into_a_variable_the_debug_level_gave_no_type_says_so(self, symbol: str) -> None:
        """``-g1`` keeps the variable and its address and no type: it is not an array or a
        structure that the path was wrong about."""
        img = image(stored("Notyped", Unsupported("void")))
        assert reason(img, symbol) == (
            "the image's debug information gives 'Notyped' no type, as -g1 leaves it, so no "
            "path into it can be followed"
        )

    def test_the_variable_itself_is_placed_where_the_debug_level_gave_it_no_type(self) -> None:
        img = image(stored("Notyped", Unsupported("void"), address=0x40))
        assert placed(img, "Notyped") == Placed({"Notyped": 0x40}, {})

    def test_a_name_that_is_no_array_is_still_said_so_beside_the_untyped_one(self) -> None:
        assert reason(image(stored("Inlet", Unsupported("a pointer"))), "Inlet[2]") == (
            "'Inlet' is not an array, so it has no element [2]"
        )

    @pytest.mark.parametrize(
        "missing",
        [DECLARED_ONLY, FOLDED, REMOVED, DROPPED, DISCARDED, THREAD_LOCAL, NOT_AN_ADDRESS],
    )
    def test_a_global_without_storage_is_not_placed_with_the_reader_s_reason(
        self, missing: str
    ) -> None:
        img = image(stored("Gain", address=None, missing=missing))
        assert reason(img, "Gain") == f"'Gain' has no address in the image: {missing}"


class TestAnotherVariableOfTheName:
    """The symbol table says where the program's own variable of a name is. What the units describe
    elsewhere is another one: a library's, whose symbols were made local before the link so that
    its names clash with nobody's, or a ``static``."""

    WITHOUT_G = (
        "; the symbol table holds it, so the unit defining it was built without debug "
        "information (-g)"
    )

    def only(self, units: str, ending: str = WITHOUT_G, address: int = 0x100) -> str:
        return (
            f"the image's debug information describes only the 'Gain' of {units}, and not the "
            f"global one, at {address:#x}{ending}"
        )

    @pytest.mark.parametrize(
        "other",
        [
            stored("Gain", unit="lib.c", address=0x200),
            stored("Gain", unit="lib.c", address=0),
            stored("Gain", unit="lib.c", address=0x200, external=False),
            stored("Gain", unit="lib.c", address=None, missing=DISCARDED, external=False),
        ],
        ids=[
            "a library's own",
            "a library's own at 0",
            "a static",
            "a static the linker discarded",
        ],
    )
    def test_no_other_one_stands_for_the_program_s(self, other: Variable) -> None:
        """Not absent: the image holds the variable, and only its debug information does not."""
        img = image(other, global_at={"Gain": 0x100})
        assert placed(img, "Gain") == Placed({}, {"Gain": self.only("'lib.c'")})

    def test_nor_for_the_program_s_at_address_0(self) -> None:
        img = image(stored("Gain", unit="lib.c", address=0x200), global_at={"Gain": 0})
        assert reason(img, "Gain") == self.only("'lib.c'", address=0)

    @pytest.mark.parametrize(
        ("units", "said"),
        [
            (["b.c", "a.c", "b.c"], "'b.c' and 'a.c'"),
            (["a.c", "b.c", "c.c", "d.c", "e.c"], "'a.c', 'b.c', 'c.c', 'd.c' and 'e.c'"),
            (
                ["a.c", "b.c", "c.c", "d.c", "e.c", "f.c", "g.c"],
                "'a.c', 'b.c', 'c.c', 'd.c', 'e.c' and 2 others",
            ),
        ],
    )
    def test_the_units_of_the_others_are_named_once_each_and_five_of_them(
        self, units: list[str], said: str
    ) -> None:
        others = [
            stored("Gain", unit=unit, address=0x200 + 0x10 * index, external=False)
            for index, unit in enumerate(units)
        ]
        assert reason(image(*others, global_at={"Gain": 0x100}), "Gain") == self.only(said)

    def test_a_unit_that_only_declares_one_is_not_named(self) -> None:
        img = image(
            stored("Gain", unit="use.c", address=None, missing=DECLARED_ONLY),
            stored("Gain", unit="lib.c", address=0x200),
            stored("Gain", unit="own.c", address=0x300, external=False),
            global_at={"Gain": 0x100},
        )
        assert reason(img, "Gain") == self.only("'lib.c' and 'own.c'")

    def test_where_the_debug_information_is_split_its_files_are_named(self) -> None:
        img = image(
            stored("Gain", unit="lib.c", address=0x200),
            split_dwarf=True,
            global_at={"Gain": 0x100},
        )
        assert reason(img, "Gain") == self.only(
            "'lib.c'",
            "; the symbol table holds it, and the debug information of this image is in separate "
            ".dwo files (-gsplit-dwarf), which this tool does not read",
        )

    def test_a_member_of_it_is_nowhere_for_the_same_reason(self) -> None:
        img = image(stored("Gain", PAIR, unit="lib.c", address=0x200), global_at={"Gain": 0x100})
        found = addresses_from_image(img, ["Gain.hi"], {"Gain.on": 1})
        assert found == Placed({}, dict.fromkeys(["Gain.hi", "Gain.on"], self.only("'lib.c'")))

    @pytest.mark.parametrize(
        "others",
        [
            [],
            [stored("Gain", unit="lib.c", address=0x200)],
            [stored("Gain", unit="lib.c", address=0x200, external=False)],
            [stored("Gain", unit="lib.c", address=None, missing=DISCARDED)],
        ],
        ids=[
            "alone",
            "beside a library's own",
            "beside a static",
            "beside one the linker discarded",
        ],
    )
    @pytest.mark.parametrize("address", [0x100, 0], ids=["at 0x100", "at 0"])
    def test_the_program_s_own_is_placed_where_a_unit_describes_it(
        self, others: list[Variable], address: int
    ) -> None:
        img = image(*others, stored("Gain", address=address), global_at={"Gain": address})
        assert placed(img, "Gain") == Placed({"Gain": address}, {})

    def several(self, described: str) -> str:
        return (
            "more than one 'Gain' may be the program's, and the symbol table does not say which "
            f"is: {described}"
        )

    def test_none_of_two_is_placed_where_the_symbol_table_says_it_of_neither(self) -> None:
        """The program's own may be local as the library's is: which of them is it nothing says."""
        img = image(
            stored("Gain", unit="b.c", address=0x2000),
            stored("Gain", unit="a.c", address=0x1000),
            stored("Gain", unit="c.c", address=0x2000),
        )
        assert placed(img, "Gain") == Placed(
            {},
            {
                "Gain": self.several(
                    "the one of 'b.c' and 'c.c' at 0x2000 and the one of 'a.c' at 0x1000"
                )
            },
        )

    @pytest.mark.parametrize("missing", [DISCARDED, REMOVED, FOLDED, THREAD_LOCAL, NOT_AN_ADDRESS])
    @pytest.mark.parametrize("order", [1, -1], ids=["linked first", "linked last"])
    @pytest.mark.parametrize("address", [0x200, 0], ids=["at 0x200", "at 0"])
    def test_one_at_an_address_is_not_placed_beside_one_without(
        self, address: int, missing: str, order: int
    ) -> None:
        """The program's own may be the one without: a linker told to discards what nothing uses,
        and leaves its debug information. What clang's link-time optimisation removed is of the
        one it kept (:class:`TestWhatTheImageHoldsOfEachSymbol`)."""
        without = stored("Gain", unit="cal.c", address=None, missing=missing)
        others = [without, stored("Gain", unit="lib.c", address=address)]
        assert placed(image(*others[::order]), "Gain") == Placed(
            {},
            {
                "Gain": self.several(
                    f"the one of 'lib.c' at {address:#x} and the one of 'cal.c' without an address "
                    f"({missing})"
                )
            },
        )

    def test_an_address_the_linker_left_meaningless_is_told_as_one(self) -> None:
        """gold leaves the variable of a unit it discarded at its offset in the section it
        dropped."""
        img = image(
            stored("Gain", unit="cal.c", address=0x4),
            stored("Gain", unit="lib.c", address=0x200),
            objects=frozenset({("Gain", 0x200), ("Other", 0x4)}),
        )
        assert reason(img, "Gain") == self.several(
            "the one of 'cal.c' at 0x4 (where the symbol table holds none) and the one of 'lib.c' "
            "at 0x200"
        )

    def test_the_unit_of_a_dropped_definition_is_named_with_the_one_it_was_dropped_for(
        self,
    ) -> None:
        img = image(
            stored("Gain", unit="a.c", address=None, missing=DROPPED),
            stored("Gain", unit="b.c", address=0x200),
            stored("Gain", unit="lib.c", address=None, missing=DISCARDED),
        )
        assert reason(img, "Gain") == self.several(
            "the one of 'a.c' and 'b.c' at 0x200 and the one of 'lib.c' without an address "
            f"({DISCARDED})"
        )

    def test_each_of_several_is_told_with_its_own_reason(self) -> None:
        """How many they are is not said: clang's link-time optimisation may have dropped one for
        any of the others, and gcc describes an alias that another definition replaced."""
        img = image(
            stored("Gain", unit="lib.c", address=0x200),
            stored("Gain", unit="weak.c", address=None, missing=DROPPED),
            stored("Gain", unit="cal.c", address=0x100),
            stored("Gain", unit="alias.c", address=None, missing=REMOVED),
        )
        assert reason(img, "Gain") == self.several(
            "the one of 'lib.c' at 0x200, the one of 'cal.c' at 0x100, the one of 'weak.c' without "
            f"an address ({DROPPED}) and the one of 'alias.c' without an address ({REMOVED})"
        )

    def test_of_several_five_are_named_and_the_rest_are_counted(self) -> None:
        img = image(
            *(stored("Gain", unit=f"{at}.c", address=0x100 * at) for at in range(1, 8)),
        )
        said = ", ".join(f"the one of '{at}.c' at {0x100 * at:#x}" for at in range(1, 6))
        assert reason(img, "Gain") == self.several(f"{said} and 2 others")

    @pytest.mark.parametrize("own", [0x100, 0], ids=["at 0x100", "at 0"])
    @pytest.mark.parametrize("other", [0x200, 0x300], ids=["beside 0x200", "beside 0x300"])
    def test_none_is_placed_beside_a_hidden_one_that_no_unit_describes(
        self, own: int, other: int
    ) -> None:
        """The program's own may be the one no unit describes: gold and lld make a hidden one local,
        and no ``static`` is hidden. Or it is a library's, made local before the link."""
        img = image(stored("Gain", unit="lib.c", address=other), hidden_at={"Gain": [own]})
        assert placed(img, "Gain") == Placed(
            {},
            {
                "Gain": self.several(
                    f"the one of 'lib.c' at {other:#x} and a hidden one at {own:#x} (which no unit "
                    "describes)"
                )
            },
        )

    def test_nor_is_one_the_linker_discarded_told_as_the_program_s(self) -> None:
        img = image(
            stored("Gain", unit="lib.c", address=None, missing=DISCARDED),
            hidden_at={"Gain": [0x100]},
        )
        assert reason(img, "Gain") == self.several(
            f"the one of 'lib.c' without an address ({DISCARDED}) and a hidden one at 0x100 (which "
            "no unit describes)"
        )

    def test_each_hidden_one_that_no_unit_describes_is_told(self) -> None:
        img = image(
            stored("Gain", unit="a.c", address=0x500),
            stored("Gain", unit="b.c", address=0x200),
            hidden_at={"Gain": [0x500, 0x400, 0x100]},
        )
        assert reason(img, "Gain") == self.several(
            "the one of 'a.c' at 0x500, the one of 'b.c' at 0x200, a hidden one at 0x100 (which no "
            "unit describes) and a hidden one at 0x400 (which no unit describes)"
        )

    def test_a_static_does_not_stand_for_a_hidden_one_either(self) -> None:
        """It is of no other variable than a global's, so this one is the program's, if it has
        one: with ``-g`` it is described, and placed."""
        img = image(
            stored("Gain", unit="lib.c", address=0x200, external=False),
            hidden_at={"Gain": [0x100]},
        )
        assert placed(img, "Gain") == Placed(
            {},
            {
                "Gain": "the image's debug information describes only the 'Gain' of 'lib.c', and "
                "not the hidden one, at 0x100" + self.WITHOUT_G
            },
        )

    def test_nor_for_either_of_two(self) -> None:
        img = image(
            stored("Gain", unit="lib.c", address=0x200, external=False),
            hidden_at={"Gain": [0x300, 0x100]},
        )
        assert reason(img, "Gain") == self.several(
            "a hidden one at 0x100 (which no unit describes) and a hidden one at 0x300 (which no "
            "unit describes)"
        )

    @pytest.mark.parametrize(
        "others",
        [[], [stored("Gain", unit="lib.c", address=0x200, external=False)]],
        ids=["alone", "beside a static"],
    )
    @pytest.mark.parametrize("address", [0x100, 0], ids=["at 0x100", "at 0"])
    def test_a_hidden_one_is_placed_where_a_unit_describes_it(
        self, address: int, others: list[Variable]
    ) -> None:
        img = image(*others, stored("Gain", address=address), hidden_at={"Gain": [address]})
        assert placed(img, "Gain") == Placed({"Gain": address}, {})

    def test_a_static_at_its_address_is_not_the_hidden_one(self) -> None:
        """lld folds a constant into another of its content: what lies there is both."""
        img = image(
            stored("Gain", unit="lib.c", address=0x200),
            stored("Gain", unit="own.c", address=0x100, external=False),
            hidden_at={"Gain": [0x100]},
        )
        assert reason(img, "Gain") == self.several(
            "the one of 'lib.c' at 0x200 and a hidden one at 0x100 (which no unit describes)"
        )

    def test_that_one_of_two_is_hidden_does_not_say_whose_it_is(self) -> None:
        img = image(
            stored("Gain", unit="cal.c", address=0x100),
            stored("Gain", unit="lib.c", address=0x200),
            hidden_at={"Gain": [0x100]},
        )
        assert reason(img, "Gain") == self.several(
            "the one of 'cal.c' at 0x100 and the one of 'lib.c' at 0x200"
        )

    def test_the_global_of_the_symbol_table_is_the_program_s_whatever_is_hidden(self) -> None:
        img = image(
            stored("Gain", unit="cal.c", address=0x100),
            global_at={"Gain": 0x100},
            hidden_at={"Gain": [0x300]},
        )
        assert placed(img, "Gain") == Placed({"Gain": 0x100}, {})

    def test_what_is_held_of_it_is_the_program_s_own(self) -> None:
        """The description is compared with that one: a library's own may be of another type."""
        img = image(
            stored("Gain", PAIR, unit="lib.c", address=0x200),
            stored("Gain", U32, unit="cal.c", address=0x100),
            global_at={"Gain": 0x100},
        )
        found = placed(img, "Gain")
        held = found.held["Gain"]
        assert (held.variable.unit, held.ctype, found.apart) == ("cal.c", U32, {})

    @pytest.mark.parametrize(
        "others", [[], [stored("Gain", unit="lib.c", address=0x200)]], ids=["alone", "beside one"]
    )
    def test_a_static_at_the_address_of_the_global_one_is_told_as_a_static(
        self, others: list[Variable]
    ) -> None:
        """``objcopy --globalize-symbol`` makes its symbol that, and lld folds two constants of one
        content into one. A unit does describe what lies there, so none is said to be without
        ``-g``."""
        img = image(
            *others,
            stored("Gain", unit="cal.c", address=0x100, external=False),
            global_at={"Gain": 0x100},
        )
        assert placed(img, "Gain") == Placed(
            {},
            {
                "Gain": "at 0x100, where the symbol table holds the global 'Gain', the image's "
                "debug information describes only the static one of 'cal.c', and every object a "
                "dictionary describes is a global"
            },
        )

    @pytest.mark.parametrize(
        "other",
        [
            stored("Gain", unit="lib.c", address=0x200),
            stored("Gain", unit="lib.c", address=None, missing=DISCARDED),
            stored("Gain", unit="lib.c", address=0x200, external=False),
            stored("Gain", unit="lib.c", address=None, missing=THREAD_LOCAL, external=False),
        ],
        ids=[
            "a library's own",
            "a library's own that the linker discarded",
            "a static",
            "a static of each thread",
        ],
    )
    def test_no_other_one_stands_for_a_global_that_is_no_variable_at_an_address(
        self, other: Variable
    ) -> None:
        """The program's ``Gain`` may be a function, thread-local, or a shared library's."""
        assert placed(image(other, global_at={"Gain": None}), "Gain") == Placed(
            {},
            {
                "Gain": "the image's debug information describes only the 'Gain' of 'lib.c', and "
                "not the global one, which is a function, thread-local or not defined in the image"
            },
        )

    @pytest.mark.parametrize(
        "others",
        [
            [],
            [stored("Gain", unit="lib.c", address=0x200)],
            [stored("Gain", unit="lib.c", address=None, missing=DISCARDED)],
        ],
        ids=["alone", "beside one", "beside one the linker discarded"],
    )
    def test_a_thread_local_one_that_a_unit_describes_is_told_as_one(
        self, others: list[Variable]
    ) -> None:
        """Not absent either: an object with a condition is not left out for it."""
        own = stored("Gain", unit="cal.c", address=None, missing=THREAD_LOCAL)
        assert placed(image(*others, own, global_at={"Gain": None}), "Gain") == Placed(
            {}, {"Gain": f"'Gain' has no address in the image: {THREAD_LOCAL}"}
        )

    @pytest.mark.parametrize(
        "sizes",
        [{}, {("Gain", 0x100): 0}],
        ids=["a label", "a name the linker was given for another"],
    )
    def test_one_without_a_size_is_not_said_to_be_of_a_unit_built_without_g(
        self, sizes: dict[tuple[str, int], int]
    ) -> None:
        """An assembler or a linker script gives a name an address and no size, and so does
        ``--defsym``, whose symbol the linkers write as an object's: that the debug information has
        nothing of it says nothing of how a unit was built."""
        img = image(stored("Gain", unit="lib.c", address=0x200), global_at={"Gain": 0x100})
        assert reason(replace(img, object_sizes=sizes), "Gain") == self.only("'lib.c'", ending="")

    @pytest.mark.parametrize(
        "missing", [DISCARDED, REMOVED, FOLDED, DROPPED, THREAD_LOCAL, NOT_AN_ADDRESS]
    )
    @pytest.mark.parametrize(
        "others", [[], [stored("Gain", unit="lib.c", address=0x200)]], ids=["alone", "beside one"]
    )
    def test_one_without_an_address_may_be_the_program_s(
        self, missing: str, others: list[Variable]
    ) -> None:
        """Its symbol may be the global one: lld folds a constant into another of its content, and
        leaves the debug information of it as that of a variable it discarded, and gcc describes an
        alias of another variable without saying where it is."""
        img = image(
            *others,
            stored("Gain", unit="cal.c", address=None, missing=missing),
            global_at={"Gain": 0x100},
        )
        assert placed(img, "Gain") == Placed(
            {},
            {
                "Gain": "the image's debug information has no address for the 'Gain' of 'cal.c': "
                f"{missing}; the symbol table holds one at 0x100"
            },
        )

    @pytest.mark.parametrize(
        ("first", "second", "said"),
        [
            (
                stored("Gain", unit="cal.c", address=None, missing=FOLDED),
                stored("Gain", unit="lib.c", address=None, missing=DISCARDED),
                "the image's debug information has no address for the 'Gain' of 'cal.c': "
                f"{FOLDED}; the symbol table holds one at 0x100",
            ),
            (
                stored("Gain", unit="cal.c", address=None, missing=FOLDED),
                stored("Gain", unit="lib.c", address=0x4),
                "the image's debug information has no address for the 'Gain' of 'cal.c': "
                f"{FOLDED}; the symbol table holds one at 0x100",
            ),
            (
                stored("Gain", unit="cal.c", address=0x4),
                stored("Gain", unit="lib.c", address=None, missing=DISCARDED),
                "the symbol table holds no object named 'Gain' at 0x4, where the debug "
                "information of 'cal.c' puts it; it holds one at 0x100",
            ),
        ],
        ids=["both without an address", "the first without an address", "the first elsewhere"],
    )
    def test_of_two_that_may_be_the_program_s_the_first_is_told(
        self, first: Variable, second: Variable, said: str
    ) -> None:
        objects = frozenset({("Gain", 0x100)})
        img = image(first, second, objects=objects, global_at={"Gain": 0x100})
        assert reason(img, "Gain") == said

    @pytest.mark.parametrize(
        ("others", "objects"),
        [
            ([], {("Gain", 0x100)}),
            ([stored("Gain", unit="lib.c", address=0x200)], {("Gain", 0x100), ("Gain", 0x200)}),
            ([stored("Gain", unit="lib.c", address=0x200, external=False)], {("Gain", 0x100)}),
        ],
        ids=["alone", "beside one the table holds", "beside a static"],
    )
    def test_one_the_symbol_table_holds_elsewhere_may_be_the_program_s(
        self, others: list[Variable], objects: set[tuple[str, int]]
    ) -> None:
        """A tool that moves an image after the link (``objcopy --change-addresses``) moves its
        symbols, and leaves its debug information as it was."""
        img = image(
            *others,
            stored("Gain", unit="cal.c", address=0x4),
            objects=frozenset({*objects, ("Other", 0x4)}),
            global_at={"Gain": 0x100},
        )
        assert placed(img, "Gain") == Placed(
            {},
            {
                "Gain": "the symbol table holds no object named 'Gain' at 0x4, where the debug "
                "information of 'cal.c' puts it; it holds one at 0x100"
            },
        )

    @pytest.mark.parametrize(
        ("missing", "said"),
        [
            (DECLARED_ONLY, f"the image's debug information only declares 'Gain'{WITHOUT_G}"),
            (OTHER_SCOPE, f"'Gain' is {OTHER_SCOPE}"),
        ],
    )
    @pytest.mark.parametrize(
        "table",
        [
            {"global_at": {"Gain": 0x100}},
            {"global_at": {"Gain": None}},
            {"hidden_at": {"Gain": [0x100]}},
        ],
        ids=["the global at an address", "the global at none", "a hidden one"],
    )
    def test_what_no_unit_defines_as_a_variable_of_c_is_told_as_before(
        self, missing: str, said: str, table: dict[str, Any]
    ) -> None:
        img = image(
            stored("Gain", address=None, missing=missing), symbols=frozenset({"Gain"}), **table
        )
        assert placed(img, "Gain") == Placed({}, {"Gain": said})

    def test_a_project_whose_own_symbols_are_local_is_placed(self) -> None:
        """clang's link-time optimisation makes every symbol of it local: that one is local says
        nothing of whose it is."""
        img = open_image(FIXTURES / "clang-lto.elf")
        assert "Lto_First" not in img.globals
        assert list(placed(img, "Lto_First").addresses) == ["Lto_First"]

    def test_the_application_s_variable_is_not_given_the_module_s_address(self) -> None:
        """module-localized.elf: module_cal.c defines the application's and was built without -g,
        and module_def.c the module's, at 0x40300c."""
        img = open_image(FIXTURES / "module-localized.elf")
        assert placed(img, "Module_Undescribed", "Module_Dropped") == Placed(
            {"Module_Dropped": 0x403000},
            {
                "Module_Undescribed": "the image's debug information describes only the "
                "'Module_Undescribed' of 'module_def.c', and not the global one, at 0x403004"
                + self.WITHOUT_G
            },
        )

    def test_the_application_s_variable_is_placed_beside_the_module_s_where_both_are_described(
        self,
    ) -> None:
        """module-described.elf: the application is built with ``-g`` throughout, and the module's
        ``Module_Undescribed`` is at 0x40300c."""
        found = placed(open_image(FIXTURES / "module-described.elf"), "Module_Undescribed")
        assert found == Placed({"Module_Undescribed": 0x403004}, {})
        assert found.held["Module_Undescribed"].variable.unit == "module_described.c"

    def test_the_module_s_is_not_placed_for_the_application_s_that_the_linker_discarded(
        self,
    ) -> None:
        """module-described.elf: nothing in the application reads its ``Module_Own``."""
        found = placed(open_image(FIXTURES / "module-described.elf"), "Module_Own")
        said = self.several(
            "the one of 'module_def.c' at 0x403008 and the one of 'module_described.c' without "
            f"an address ({DISCARDED})"
        ).replace("Gain", "Module_Own")
        assert found == Placed({}, {"Module_Own": said})

    def test_the_application_s_is_not_given_the_module_s_address_where_lld_made_both_local(
        self,
    ) -> None:
        """module-hidden.elf: the application's variables are hidden, and module_cal.c defines its
        Module_Undescribed and was built without ``-g``. The module's is at 0x202268."""
        found = placed(
            open_image(FIXTURES / "module-hidden.elf"), "Module_Undescribed", "Module_Alone"
        )
        said = self.several(
            "the one of 'module_def.c' at 0x202268 and a hidden one at 0x202260 (which no unit "
            "describes)"
        ).replace("Gain", "Module_Undescribed")
        assert found == Placed({"Module_Alone": 0x202258}, {"Module_Undescribed": said})


class TestWhereTheImageKeepsAVariable:
    """A global is where the symbol table puts it: a linker that discards a unit keeps its debug
    information, and gold leaves each address in it as an offset into the discarded section."""

    def test_a_global_with_no_symbol_of_its_name_at_its_address_is_not_placed(self) -> None:
        """The address is held by a section, so that nothing but the symbol table says the
        variable is gone."""
        img = image(stored("First_Unused", U32, address=0x4), objects=frozenset())
        assert reason(img, "First_Unused") == (
            "the symbol table holds no object named 'First_Unused' at 0x4, where its debug "
            "information puts it, as a linker leaves a variable of a unit it discarded and clang "
            "one of two constants of one content"
        )

    def test_a_symbol_of_its_name_at_another_address_does_not_place_it(self) -> None:
        img = image(
            stored("Gain", address=0x4), objects=frozenset({("Gain", 0x100), ("Other", 0x4)})
        )
        assert reason(img, "Gain") == (
            "the symbol table holds no object named 'Gain' at 0x4, where its debug information "
            "puts it, as a linker leaves a variable of a unit it discarded and clang one of two "
            "constants of one content"
        )

    def test_a_member_of_a_global_the_linker_discarded_is_not_placed_either(self) -> None:
        img = image(stored("Struct_Unused", PAIR, address=0), objects=frozenset())
        assert reason(img, "Struct_Unused.hi") == (
            "the symbol table holds no object named 'Struct_Unused' at 0x0, where its debug "
            "information puts it, as a linker leaves a variable of a unit it discarded and clang "
            "one of two constants of one content"
        )

    def test_a_global_whose_symbol_sits_at_its_address_is_placed(self) -> None:
        img = image(stored("Gain", address=0x4), objects=frozenset({("Gain", 0x4)}))
        assert placed(img, "Gain") == Placed({"Gain": 0x4}, {})

    def test_an_address_no_section_holds_is_not_placed_in_the_words_from_elf_uses(self) -> None:
        """The symbol is there, and so the symbol table has no complaint."""
        img = image(
            stored("Gain", address=0x40),
            sections=(Section(".data", 0x100, 0x10, 0),),
        )
        assert reason(img, "Gain") == (
            "'Gain' has an address, 0x40, that no section of the image holds"
        )

    def test_the_first_byte_past_a_section_is_held_by_none(self) -> None:
        img = image(stored("Gain", address=0x110), sections=(Section(".data", 0x100, 0x10, 0),))
        assert "no section of the image holds" in reason(img, "Gain")

    def test_the_last_byte_of_a_section_is_held(self) -> None:
        img = image(stored("Gain", address=0x10F), sections=(Section(".data", 0x100, 0x10, 0),))
        assert placed(img, "Gain") == Placed({"Gain": 0x10F}, {})

    def test_the_debug_only_companion_places_what_the_image_it_was_split_from_does(self) -> None:
        """--image keeps reading it: objcopy --only-keep-debug leaves every address as it was,
        and its sections have no contents, which placing never needs."""
        linked = open_image(FIXTURES / "x86_64.elf")
        companion = open_image(FIXTURES / "x86_64.debug")
        names = ["Cal_Gain", "Cal_Table", "Meas_U16", "Missing_Name"]
        assert placed(companion, *names) == placed(linked, *names)
        assert len(placed(companion, *names).addresses) == 3

    def test_the_variables_of_a_unit_gold_discarded_are_not_placed(self) -> None:
        """gold-gc-sections.elf: the unit nothing references has debug information and no
        symbol, and its three variables sit at the offsets 0, 4 and 8 of the discarded
        section; the one the entry reads is placed."""
        found = placed(
            open_image(FIXTURES / "gold-gc-sections.elf"),
            "First_Unused",
            "Second_Unused",
            "Struct_Unused.a",
            "Struct_Unused.b",
            "Gold_Kept",
        )
        assert sorted(found.addresses) == ["Gold_Kept"]
        assert sorted(found.reasons) == [
            "First_Unused",
            "Second_Unused",
            "Struct_Unused.a",
            "Struct_Unused.b",
        ]
        assert found.reasons["First_Unused"] == (
            "the symbol table holds no object named 'First_Unused' at 0x8, where its debug "
            "information puts it, as a linker leaves a variable of a unit it discarded and clang "
            "one of two constants of one content"
        )

    def test_the_same_source_linked_by_gnu_ld_places_the_same_one(self) -> None:
        """GNU ld drops the debug information of the unit it discarded, and the reader finds
        no variable of the name."""
        found = placed(open_image(FIXTURES / "bfd-gc-sections.elf"), "First_Unused", "Gold_Kept")
        assert sorted(found.addresses) == ["Gold_Kept"]
        assert found.reasons == {
            "First_Unused": "the image's debug information holds no variable named 'First_Unused'"
        }


class TestTheImagesClangWrites:
    """What clang writes beyond ``-O2``: a block of variables, and link-time optimisation."""

    def test_a_member_of_a_structure_in_a_block_is_placed_past_the_structure_s_symbol(self) -> None:
        image = open_image(FIXTURES / "clang-merged.elf")
        at = {name: address for name, address in image.objects if name.startswith("Merged_")}
        found = placed(image, "Merged_Speed", "Merged_Torque", "Merged_Cell.raw", "Merged_Cell.age")
        assert found == Placed(
            {
                "Merged_Speed": at["Merged_Speed"],
                "Merged_Torque": at["Merged_Torque"],
                "Merged_Cell.raw": at["Merged_Cell"],
                "Merged_Cell.age": at["Merged_Cell"] + 2,
            },
            {},
        )
        assert found.links["Merged_Cell.age"] == ("Merged_Cell", 2)

    def test_a_variable_of_a_block_the_linker_discarded_is_not_placed(self) -> None:
        assert reason(open_image(FIXTURES / "clang-merged.elf"), "Merged_Lost") == (
            f"'Merged_Lost' has no address in the image: {DISCARDED}"
        )

    def test_a_definition_link_time_optimisation_dropped_gives_way_to_the_one_kept(self) -> None:
        """``Lto_Replaced`` is weak in the first unit, whose description has no address left."""
        opened = open_image(FIXTURES / "clang-lto.elf")
        at = dict(opened.objects)
        found = placed(opened, "Lto_Replaced", "Lto_Disputed")
        assert found == Placed({name: at[name] for name in ("Lto_Replaced", "Lto_Disputed")}, {})
        assert found.held["Lto_Replaced"].variable.unit == "clang_lto_b.c"
        assert {name: apart.accounts for name, (_, apart) in found.apart.items()} == {
            "Lto_Disputed": {
                "as an unsigned integer of 4 bytes": ["'clang_lto_a.c'"],
                "as a floating point number of 4 bytes": ["'clang_lto_b.c'"],
            }
        }

    @pytest.mark.parametrize("image", ["clang-lto", "clang-thin"])
    def test_a_global_is_placed_where_its_symbol_is_its_type_in_whichever_unit(
        self, image: str
    ) -> None:
        opened = open_image(FIXTURES / f"{image}.elf")
        at = {name.partition(".")[0]: address for name, address in opened.objects}
        found = placed(opened, "Lto_Box.value", "Lto_Second.mode", "Lto_Second.raw", "Lto_Mode")
        assert found == Placed(
            {
                "Lto_Box.value": at["Lto_Box"],
                "Lto_Second.mode": at["Lto_Second"] + 4,
                "Lto_Second.raw": at["Lto_Second"],
                "Lto_Mode": at["Lto_Mode"],
            },
            {},
        )


class TestThePath:
    """A member by its access path: the variable's address and the offsets its type gives."""

    def test_a_member_is_placed_at_its_offset_through_nested_structures(self) -> None:
        img = image(stored("Inlet", INLET, address=0x400))
        assert placed(img, "Inlet.raw", "Inlet.pair.hi", "Inlet.Level_2") == Placed(
            {"Inlet.raw": 0x400, "Inlet.pair.hi": 0x409, "Inlet.Level_2": 0x40C}, {}
        )

    def test_bitfields_before_value_members_leave_each_value_member_at_its_own_offset(
        self,
    ) -> None:
        """Each value member is where its own offset says, never where the sizes before it add up
        to, and a value member's path that reaches a bitfield is not placed."""
        img = image(stored("Mixed", MIXED, address=0x500))
        symbols = ("Mixed.value", "Mixed.level", "Mixed.count", "Mixed.b", "Mixed.e")
        assert placed(img, *symbols) == Placed(
            {"Mixed.value": 0x502, "Mixed.level": 0x508, "Mixed.count": 0x50C},
            {
                "Mixed.b": VALUE_AS_BITFIELD.format("Mixed.b"),
                "Mixed.e": VALUE_AS_BITFIELD.format("Mixed.e"),
            },
        )

    def test_an_array_of_structures_is_indexed_by_the_size_of_its_element(self) -> None:
        """An index of two digits, as an array of more than ten structures has."""
        img = image(stored("Cells", Array(CELL, (12,)), address=0x700))
        assert placed(img, "Cells[0].raw", "Cells[10].v") == Placed(
            {"Cells[0].raw": 0x700, "Cells[10].v": 0x72A}, {}
        )

    def test_an_array_of_structures_in_two_dimensions_is_indexed_row_major(self) -> None:
        """``Grid[1][2].v`` is ``(1 * 3 + 2) * sizeof(Cell_s) + offsetof(Cell_s, v)``. The
        column-major sum would put ``Grid[0][1]`` and ``Grid[1][0]`` elsewhere."""
        img = image(stored("Grid", Array(CELL, (2, 3)), address=0x600))
        assert placed(img, "Grid[0][1].v", "Grid[1][0].v", "Grid[1][2].v") == Placed(
            {"Grid[0][1].v": 0x606, "Grid[1][0].v": 0x60E, "Grid[1][2].v": 0x616}, {}
        )

    def test_typedefs_and_qualifiers_are_seen_through_before_each_step(self) -> None:
        cell = Typedef("Cell_t", Qualified(CELL, volatile=True))
        rows = Typedef("Row_t", Qualified(Array(cell, (3,)), const=True))
        outer = Struct("Outer_s", 16, (Member("head", U32, 0), Member("rows", rows, 32)))
        img = image(
            stored("Outer", Qualified(Typedef("Outer_t", outer), const=True), address=0x800)
        )
        assert placed(img, "Outer.rows[2].v") == Placed({"Outer.rows[2].v": 0x80E}, {})

    def test_an_atomic_structure_is_seen_through_too(self) -> None:
        """DWARF states ``_Atomic`` from version 5 on, so a member of such a structure has an
        address whichever version the image was built with."""
        cell = Unsupported("an _Atomic type", Typedef("Cell_t", CELL))
        outer = Struct("Outer_s", 8, (Member("head", U32, 0), Member("cell", cell, 32)))
        img = image(
            stored("Cell", Qualified(cell, volatile=True), address=0x700),
            stored("Outer", outer, address=0x800),
        )
        assert placed(img, "Cell.v", "Outer.cell.v") == Placed(
            {"Cell.v": 0x702, "Outer.cell.v": 0x806}, {}
        )

    def test_a_member_the_structure_does_not_have_is_not_placed(self) -> None:
        """The C code and the declaration disagree: a member renamed on one side only."""
        assert reason(image(stored("Inlet", INLET)), "Inlet.pair.mid") == (
            "'Inlet.pair' has no member named 'mid' in the image"
        )

    def test_a_member_of_what_is_no_structure_is_not_placed(self) -> None:
        assert reason(image(stored("Inlet", INLET)), "Inlet.Level_2.bits") == (
            "'Inlet.Level_2' is not a structure, so it has no member named 'bits'"
        )

    def test_an_index_into_what_is_no_array_is_not_placed(self) -> None:
        assert reason(image(stored("Inlet", INLET)), "Inlet[2].raw") == (
            "'Inlet' is not an array, so it has no element [2]"
        )

    @pytest.mark.parametrize(
        ("symbol", "said"),
        [
            ("Grid[2][0].v", "'Grid' has an extent of 2, so it has no element [2]"),
            ("Grid[1][3].v", "'Grid[1]' has an extent of 3, so it has no element [3]"),
        ],
    )
    def test_an_index_out_of_range_is_not_placed(self, symbol: str, said: str) -> None:
        """At the extent itself, the first index past the end, in either dimension."""
        assert reason(image(stored("Grid", Array(CELL, (2, 3)))), symbol) == said

    def test_a_member_whose_offset_the_reader_could_not_read_is_not_placed(self) -> None:
        """DWARF may state a member's offset as an expression the reader does not evaluate,
        which it reads as no bit offset at all."""
        holder = Struct("Holder_s", 4, (Member("odd", U32, None),))
        assert reason(image(stored("Holder", holder)), "Holder.odd") == (
            "where 'Holder.odd' lies cannot be worked out from the image's debug information"
        )

    def test_an_element_of_a_type_the_reader_does_not_size_is_not_placed(self) -> None:
        """An array of what the reader does not describe - unions here - has no element size."""
        unions = Array(Unsupported("a union"), (4,))
        assert reason(image(stored("Unions", unions)), "Unions[1].x") == (
            "where 'Unions[1]' lies cannot be worked out from the image's debug information"
        )


def bits(img: Image, sizes: dict[str, int]) -> Placed:
    return addresses_from_image(img, (), sizes)


class TestABitfieldStep:
    """A bitfield is placed at the word of its datatype that holds its bits, with its mask."""

    FLAGS = Struct(
        "Flags_s",
        2,
        (Member("ready", U8, 0, 1), Member("trim", S8, 1, 4), Member("count", U16, 5, 9)),
    )

    def test_each_bitfield_of_a_structure_lies_in_its_own_word(self) -> None:
        found = bits(
            image(stored("Mixed", MIXED, address=0x500)),
            {"Mixed.a": 1, "Mixed.b": 1, "Mixed.c": 1, "Mixed.d": 4, "Mixed.e": 2},
        )
        assert found == Placed(
            {
                "Mixed.a": 0x500,
                "Mixed.b": 0x500,
                "Mixed.c": 0x501,
                "Mixed.d": 0x504,
                "Mixed.e": 0x506,
            },
            {},
            masks={
                "Mixed.a": 0x07,
                "Mixed.b": 0x78,
                "Mixed.c": 0x03,
                "Mixed.d": 0x000FFFFF,
                "Mixed.e": 0x07F0,
            },
        )
        assert found.links == {
            "Mixed.a": ("Mixed", 0),
            "Mixed.b": ("Mixed", 0),
            "Mixed.c": ("Mixed", 1),
            "Mixed.d": ("Mixed", 4),
            "Mixed.e": ("Mixed", 6),
        }
        assert {symbol: held.bits for symbol, held in found.held.items()} == {
            "Mixed.a": 3,
            "Mixed.b": 4,
            "Mixed.c": 2,
            "Mixed.d": 20,
            "Mixed.e": 7,
        }
        assert {symbol: held.ctype for symbol, held in found.held.items()} == {
            "Mixed.a": U8,
            "Mixed.b": S8,
            "Mixed.c": U8,
            "Mixed.d": U32,
            "Mixed.e": S16,
        }

    @pytest.mark.parametrize(
        ("order", "masks"),
        [
            ("little", {"F.ready": 0x01, "F.trim": 0x1E, "F.count": 0x3FE0}),
            ("big", {"F.ready": 0x80, "F.trim": 0x78, "F.count": 0x07FC}),
        ],
    )
    def test_a_big_endian_image_counts_a_fields_bits_from_the_most_significant(
        self, order: Literal["little", "big"], masks: dict[str, int]
    ) -> None:
        found = bits(
            image(stored("F", self.FLAGS, address=0x600), byte_order=order),
            {"F.ready": 1, "F.trim": 1, "F.count": 2},
        )
        assert (found.addresses, found.masks) == (dict.fromkeys(masks, 0x600), masks)

    @pytest.mark.parametrize(
        ("order", "struct", "size", "offset", "mask"),
        [
            pytest.param(
                "little",
                Struct("V_s", 4, (Member("low", U16, 0, 8), Member("f", U16, 8, 4))),
                2,
                0,
                0x0F00,
                id="the window from byte 0 is more aligned than the one from byte 1",
            ),
            pytest.param(
                "little",
                Struct("V_s", 12, (Member("a", U32, 0), Member("f", U64, 32, 40))),
                8,
                4,
                0x000000FFFFFFFFFF,
                id="i386 aligns a uint64_t to 4: bits 32 to 71 lie in the eight bytes from byte 4",
            ),
            pytest.param(
                "little",
                Struct(
                    "V_s",
                    12,
                    (Member("a", U32, 0), Member("b", U32, 32), Member("f", U64, 64, 8)),
                ),
                8,
                4,
                0x000000FF00000000,
                id="the window from byte 8 would be more aligned, but ends past the variable",
            ),
            pytest.param(
                "little",
                Struct("V_s", 8, (Member("f", U64, 0, 64),)),
                8,
                0,
                0xFFFFFFFFFFFFFFFF,
                id="a field as wide as its datatype takes every bit",
            ),
            pytest.param(
                "little",
                Struct("V_s", 1, (Member("f", S8, 0, 8),)),
                1,
                0,
                0xFF,
                id="the same, signed, of one byte",
            ),
            pytest.param(
                "little",
                Struct("V_s", 2, (Member("low", U16, 0, 6), Member("f", U16, 6, 10))),
                2,
                0,
                0xFFC0,
                id="at the top of its word",
            ),
            pytest.param(
                "big",
                Struct("V_s", 1, (Member("x", U8, 0, 3), Member("f", U8, 3, 5))),
                1,
                0,
                0x1F,
                id="at the bottom of its word, on a big endian image",
            ),
        ],
    )
    def test_the_word_is_the_most_aligned_window_inside_the_variable(
        self,
        order: Literal["little", "big"],
        struct: Struct,
        size: int,
        offset: int,
        mask: int,
    ) -> None:
        found = bits(image(stored("V", struct, address=0x800), byte_order=order), {"V.f": size})
        assert (found.addresses, found.links, found.masks) == (
            {"V.f": 0x800 + offset},
            {"V.f": ("V", offset)},
            {"V.f": mask},
        )

    def test_a_bitfield_of_an_element_lies_in_the_element(self) -> None:
        flagged = Struct(
            "Flagged_s",
            2,
            (Member("raw", U8, 0), Member("valid", U8, 8, 1), Member("bias", S8, 9, 3)),
        )
        found = bits(
            image(stored("Cells", Array(flagged, (3,)), address=0x700)), {"Cells[2].bias": 1}
        )
        assert found == Placed({"Cells[2].bias": 0x705}, {}, masks={"Cells[2].bias": 0x0E})
        assert found.links == {"Cells[2].bias": ("Cells", 5)}

    def test_a_bitfield_of_an_atomic_structure_lies_in_a_word_inside_it(self) -> None:
        """What is known of the structure's size is that of the one it is made from: a compiler
        may add to it, and DWARF does not say so."""
        cell = Struct("Cell_s", 2, (Member("f", U16, 4, 3),))
        img = image(stored("Cell", Unsupported("an _Atomic type", cell), address=0x100))
        found = bits(img, {"Cell.f": 2})
        assert (found.addresses, found.masks) == ({"Cell.f": 0x100}, {"Cell.f": 0b111 << 4})
        assert bits(img, {"Cell.f": 4}).reasons == {
            "Cell.f": "no word of 4 bytes inside 'Cell' holds the bits of 'Cell.f'"
        }

    @pytest.mark.parametrize(
        ("struct", "size", "said"),
        [
            pytest.param(
                Struct("Tiny_s", 1, (Member("f", U16, 0, 4),)),
                2,
                "no word of 2 bytes inside 'V' holds the bits of 'V.f'",
                id="a word wider than the variable",
            ),
            pytest.param(
                Struct("Packed_s", 2, (Member("a", U8, 0, 4), Member("f", U8, 4, 8))),
                1,
                "no word of 1 byte inside 'V' holds the bits of 'V.f'",
                id="bits across two bytes, for a word of one",
            ),
        ],
    )
    def test_a_field_no_word_of_its_datatype_holds_is_not_placed(
        self, struct: Struct, size: int, said: str
    ) -> None:
        found = bits(image(stored("V", struct)), {"V.f": size})
        assert found == Placed({}, {"V.f": said})

    @pytest.mark.parametrize("symbol", ["Mixed.b", "Mixed.b.x"])
    def test_a_value_member_the_image_holds_as_a_bitfield_is_not_placed(self, symbol: str) -> None:
        assert reason(image(stored("Mixed", MIXED)), symbol) == (
            "the image holds 'Mixed.b' as a bitfield, where the description states a value member"
        )

    def test_a_bitfield_the_image_holds_as_a_value_member_is_not_placed(self) -> None:
        assert bits(image(stored("Mixed", MIXED)), {"Mixed.value": 2}) == Placed(
            {},
            {
                "Mixed.value": "the image holds 'Mixed.value' as a value member, where the "
                "description states a bitfield"
            },
        )

    def test_a_bitfield_of_a_variable_the_image_lacks_is_absent(self) -> None:
        assert bits(image(), {"Ghost.f": 1}) == Placed(
            {},
            {"Ghost.f": "the image's debug information holds no variable named 'Ghost'"},
            frozenset({"Ghost.f"}),
        )

    def test_a_bitfield_whose_offset_the_image_does_not_state(self) -> None:
        holder = Struct("V_s", 1, (Member("f", U8, None, 3),))
        assert bits(image(stored("V", holder)), {"V.f": 1}) == Placed(
            {},
            {"V.f": "where 'V.f' lies cannot be worked out from the image's debug information"},
        )

    def test_a_bitfield_holds_the_declarations_and_descriptions_of_its_variable(self) -> None:
        """What a value member of the variable holds, a bitfield of it holds the same."""
        short = Struct("V_s", 2, (Member("f", U8, 0, 3),))
        long = Struct("V_s", 4, (Member("f", U8, 0, 3),))
        first = stored("V", short, unit="a.c", address=0x100)
        second = stored("V", long, unit="b.c", address=0x100)
        declaration = stored("V", short, unit="c.c", address=None, missing=DECLARED_ONLY)
        other = stored("W", short, unit="c.c", address=None, missing=DECLARED_ONLY)
        img = replace(image(first, second), declarations=(declaration, other))
        found = bits(img, {"V.f": 1})
        held = found.held["V.f"]
        assert (held.variable, held.declarations) == (first, (declaration,))
        assert found.apart == {"V": (first, Apart(((first, "as 2 bytes"), (second, "as 4 bytes"))))}

    def test_values_and_bitfields_are_placed_in_one_call(self) -> None:
        found = addresses_from_image(
            image(stored("Mixed", MIXED, address=0x500)), ["Mixed.value"], {"Mixed.d": 4}
        )
        assert found == Placed(
            {"Mixed.value": 0x502, "Mixed.d": 0x504}, {}, masks={"Mixed.d": 0x000FFFFF}
        )
        assert found.held["Mixed.value"].bits is None


class TestWhatTheImageHoldsOfEachSymbol:
    """``Placed.held``: the variable a symbol is, or belongs to, and the type its path ends at,
    which ``ddd.agreement`` holds to the description."""

    def test_an_object_is_held_as_the_type_of_its_variable_qualifiers_and_typedefs_kept(
        self,
    ) -> None:
        ctype = Qualified(Typedef("UWORD", U16), const=True)
        variable = stored("Gain", ctype, address=0x100)
        held = placed(image(variable), "Gain").held["Gain"]
        assert (held.variable, held.ctype) == (variable, ctype)

    def test_a_structure_is_compared_once_for_all_the_variables_of_it(self) -> None:
        """Under ``-fcommon`` each unit that includes a header describes every global of it, so what
        a large program states of its variables is hundreds of times the few structures they are
        of."""
        members = Walked(PAIR.members)
        there = replace(PAIR, members=members)
        names = [f"Var_{index}" for index in range(50)]
        img = image(
            *(
                stored(name, ctype, unit=unit, address=0x100 + 2 * index)
                for ctype, unit in ((PAIR, "a.c"), (there, "b.c"))
                for index, name in enumerate(names)
            )
        )
        assert set(placed(img, *names).held) == set(names)
        assert members.reached == len(members)

    def test_a_member_is_held_as_the_type_its_path_ends_at_of_the_variable_it_belongs_to(
        self,
    ) -> None:
        variable = stored("Cells", Array(CELL, (3,)), address=0x700)
        found = placed(image(variable), "Cells[2].v", "Cells[0].raw")
        assert {symbol: (held.variable, held.ctype) for symbol, held in found.held.items()} == {
            "Cells[2].v": (variable, U16),
            "Cells[0].raw": (variable, U16),
        }

    def test_a_symbol_the_image_does_not_place_is_held_as_nothing(self) -> None:
        found = placed(image(stored("Inlet", INLET)), "Inlet.pair.mid", "Missing")
        assert found.held == {}

    def test_units_stating_one_type_hold_no_two_descriptions(self) -> None:
        first = stored("Gain", U32, unit="a.c", address=0x100)
        second = stored("Gain", Typedef("UDINT", U32), unit="b.c", address=0x100)
        assert placed(image(first, second), "Gain").apart == {}

    def test_units_stating_two_sizes_hold_both_descriptions(self) -> None:
        first = stored("Gain", U16, unit="a.c", address=0x100)
        second = stored("Gain", U32, unit="b.c", address=0x100)
        assert placed(image(first, second), "Gain").apart == {
            "Gain": (first, Apart(((first, "as 2 bytes"), (second, "as 4 bytes"))))
        }

    def test_units_stating_two_types_of_one_size_hold_both_descriptions(self) -> None:
        first = stored("Gain", U32, unit="a.c", address=0x100)
        second = stored("Gain", F32, unit="b.c", address=0x100)
        said = (
            (first, "as an unsigned integer of 4 bytes"),
            (second, "as a floating point number of 4 bytes"),
        )
        assert placed(image(first, second), "Gain").apart == {"Gain": (first, Apart(said))}

    def test_the_enumerators_of_an_enum_are_not_the_image_s_to_say(self) -> None:
        """The a2l takes them from the description, so an enum beside an integer of its size, or
        beside one that numbers them otherwise, says nothing of the variable another way."""
        first = stored("Mode", Enum("Mode_e", 4, False, (("ON", 1),)), unit="a.c", address=0x100)
        second = stored("Mode", U32, unit="b.c", address=0x100)
        third = stored("Mode", Enum("Mode_e", 4, False, (("ON", 2),)), unit="c.c", address=0x100)
        assert placed(image(first, second, third), "Mode").apart == {}

    def test_a_unit_without_types_does_not_stand_for_one_that_states_them(self) -> None:
        """A unit built with ``-g1`` names the variable and gives it no type: the members are
        placed, and the variable compared, by the unit that has one, wherever it is linked."""
        untyped = stored("Cell", Unsupported("void"), unit="a.c", address=0x100)
        typed = stored("Cell", CELL, unit="b.c", address=0x100)
        for units in ((untyped, typed), (typed, untyped)):
            found = placed(image(*units), "Cell.v")
            assert found == Placed({"Cell.v": 0x102}, {})
            assert (found.held["Cell.v"].variable, found.apart) == (typed, {})

    def test_a_unit_that_says_atomic_does_not_stand_for_one_that_does_not(self) -> None:
        """How large an ``_Atomic`` element is DWARF leaves out, and so where the next one lies."""
        atomic, plain = (
            stored("Cells", Array(element, (3,)), unit=unit, address=0x100)
            for element, unit in ((Unsupported("an _Atomic type", CELL), "a.c"), (CELL, "b.c"))
        )
        for units in ((atomic, plain), (plain, atomic)):
            found = placed(image(*units), "Cells[2].v")
            assert found == Placed({"Cells[2].v": 0x10A}, {})
            assert (found.held["Cells[2].v"].variable, found.apart) == (plain, {})

    def test_the_definition_an_optimisation_dropped_is_a_description_of_the_other(self) -> None:
        """Link-time optimisation keeps one definition of two, and the debug information of the
        other states a type and no address."""
        dropped = stored("Gain", U32, unit="a.c", address=None, missing=DROPPED)
        kept = stored("Gain", F32, unit="b.c", address=0x100)
        found = placed(image(dropped, kept), "Gain")
        assert found.held["Gain"].variable == kept
        said = (
            (dropped, "as an unsigned integer of 4 bytes"),
            (kept, "as a floating point number of 4 bytes"),
        )
        assert found.apart == {"Gain": (kept, Apart(said))}

    def test_it_stands_for_the_other_where_that_one_has_no_type(self) -> None:
        dropped = stored("Cell", CELL, unit="a.c", address=None, missing=DROPPED)
        kept = stored("Cell", Unsupported("void"), unit="b.c", address=0x100)
        for units in ((dropped, kept), (kept, dropped)):
            found = placed(image(*units), "Cell.v")
            assert found == Placed({"Cell.v": 0x102}, {})
            assert found.held["Cell.v"].variable == replace(dropped, address=0x100, missing="")

    def test_a_variable_is_placed_where_the_line_table_cannot_be_read(self, tmp_path: Path) -> None:
        """To place a number, nothing asks where it is declared: an image whose line table was
        stripped or is damaged still gives its address."""

        def change(data: bytearray, elf: ELFFile) -> None:
            lines = elf.get_section_by_name(".debug_line")
            start, size = lines["sh_offset"], lines["sh_size"]
            data[start : start + size] = b"\xff" * size

        whole = placed(open_image(FIXTURES / "x86_64.elf"), "Type_Char")
        assert list(whole.addresses) == ["Type_Char"]
        found = placed(open_image(damaged(tmp_path, "x86_64", "damaged.elf", change)), "Type_Char")
        assert found.addresses == whole.addresses

    def test_so_is_one_that_a_dropped_definition_stands_for(self) -> None:
        def unread() -> Declared | None:
            raise ElfReadError("the line table was read")

        dropped = Variable("Cell", "a.c", CELL, Deferred(unread), None, DROPPED)
        kept = stored("Cell", Unsupported("void"), unit="b.c", address=0x100)
        assert placed(image(dropped, kept), "Cell.v") == Placed({"Cell.v": 0x102}, {})

    def test_a_global_the_linker_discarded_is_no_description_of_the_one_it_kept(self) -> None:
        """A tool can make the symbols of a module local before it is linked, and the linker then
        keeps one global of the name and drops another: that one was a variable of its own."""
        discarded = stored("Gain", U32, unit="a.c", address=None, missing=DISCARDED)
        kept = stored("Gain", F32, unit="b.c", address=0x100)
        found = placed(image(discarded, kept, global_at={"Gain": 0x100}), "Gain")
        assert (found.held["Gain"].variable, found.apart) == (kept, {})

    def test_a_description_and_the_symbol_table_disagreeing_are_two_descriptions_too(self) -> None:
        variable = stored("Gain", U16, address=0x100)
        sized = Image(
            Path("hand.elf"),
            "little",
            (variable,),
            (EVERYWHERE,),
            frozenset(),
            b"",
            frozenset({("Gain", 0x100)}),
            object_sizes={("Gain", 0x100): 4},
        )
        assert addresses_from_image(sized, ["Gain"]).apart == {
            "Gain": (variable, Apart(((variable, "as 2 bytes"),), symbol=4))
        }

    def test_a_static_of_the_same_name_at_the_same_address_is_no_second_description(self) -> None:
        stray = stored("Gain", U32, unit="b.c", address=0x100, external=False)
        variable = stored("Gain", U16, unit="a.c", address=0x100)
        assert placed(image(variable, stray), "Gain").apart == {}

    def test_the_declarations_other_units_make_of_the_variable_come_with_it(self) -> None:
        variable = stored("Gain", U16, unit="a.c", address=0x100)
        declaration = stored("Gain", U16, unit="b.c", address=None, missing=DECLARED_ONLY)
        other = stored("Loss", U16, unit="b.c", address=None, missing=DECLARED_ONLY)
        held = placed(replace(image(variable), declarations=(declaration, other)), "Gain")
        assert held.held["Gain"].declarations == (declaration,)

    def test_but_for_one_that_may_be_of_another_variable_of_the_name(self) -> None:
        """Which the symbol table alone holds: here one of the size the declaration states."""
        variable = stored("Gain", U16, unit="a.c", address=0x100)
        declarations = tuple(
            stored("Gain", ctype, unit=unit, address=None, missing=DECLARED_ONLY)
            for unit, ctype in (("b.c", U16), ("c.c", U32))
        )
        img = replace(
            image(variable), declarations=declarations, undescribed={"Gain": frozenset({2})}
        )
        assert placed(img, "Gain").held["Gain"].declarations == declarations[1:]

    def test_a_static_of_the_same_name_elsewhere_is_no_second_description(self) -> None:
        stray = stored("Gain", U32, unit="b.c", address=0x200, external=False)
        variable = stored("Gain", U16, unit="a.c", address=0x100)
        assert placed(image(variable, stray), "Gain").apart == {}


class TestUnitsThatLayTheVariableOutInTwoWays:
    """The variable is where it is, whatever type each unit gives it. A member of it is placed
    where the units that have one put it at one place, and is otherwise at none: no unit's is the
    image's because it was linked first."""

    AGE_RAW = Struct("Cell_s", 4, (Member("age", U16, 0), Member("raw", U16, 16)))
    RAW_AGE = Struct("Cell_s", 4, (Member("raw", U16, 0), Member("age", U16, 16)))
    LONGER = Struct(
        "Cell_s", 8, (*AGE_RAW.members, Member("end", U16, 32), Member("f", U32, 48, 3))
    )

    def found(
        self, *types: CType, symbols: tuple[str, ...], holds: int = 0, **bitfields: int
    ) -> Placed:
        """``Cell`` at 0x100, of the first of ``types`` in ``a.c``, the second in ``b.c``..., its
        symbol of ``holds`` bytes, or of none stated."""
        units = zip(("a.c", "b.c", "c.c", "d.c"), types, strict=False)
        img = image(*(stored("Cell", ctype, unit=unit, address=0x100) for unit, ctype in units))
        img = replace(img, object_sizes={("Cell", 0x100): holds})
        return addresses_from_image(
            img, symbols, {f"Cell.{name}": size for name, size in bitfields.items()}
        )

    def test_a_member_at_two_places_is_at_none(self) -> None:
        found = self.found(self.AGE_RAW, self.RAW_AGE, symbols=("Cell", "Cell.raw"))
        assert found == Placed(
            {"Cell": 0x100},
            {
                "Cell.raw": "the units of the image do not agree on where 'Cell.raw' lies in "
                "'Cell': at byte 2 by 'a.c' and at byte 0 by 'b.c'"
            },
        )

    def test_each_place_is_said_once_by_the_first_unit_that_states_it(self) -> None:
        third = Struct("Cell_s", 4, (Member("raw", S16, 16), Member("age", U16, 0)))
        found = self.found(self.AGE_RAW, self.RAW_AGE, third, symbols=("Cell.raw",))
        assert found.reasons["Cell.raw"].endswith("at byte 2 by 'a.c' and at byte 0 by 'b.c'")

    def test_every_type_the_units_give_it_is_asked(self) -> None:
        """The first two agree on where the member is, though not on the rest."""
        other = Struct("Cell_s", 4, (Member("raw", U16, 0), Member("gap", U16, 16)))
        found = self.found(self.RAW_AGE, other, self.AGE_RAW, symbols=("Cell.raw",))
        assert found.addresses == {}
        assert found.reasons["Cell.raw"].endswith("at byte 0 by 'a.c' and at byte 2 by 'c.c'")

    def test_a_member_at_one_place_is_there_whatever_else_differs(self) -> None:
        """Its type may be what differs: where it lies is not in dispute."""
        other = Struct("Cell_s", 8, (Member("age", S16, 0), Member("raw", U16, 32)))
        found = self.found(self.AGE_RAW, other, symbols=("Cell.age",))
        assert (found.addresses, list(found.apart)) == ({"Cell.age": 0x100}, ["Cell"])

    def test_a_member_one_unit_does_not_have_is_where_the_others_put_it(self) -> None:
        """In either order: the first unit's having none is no reason to have no address."""
        whole = Struct("Cell_s", 4, (Member("word", U32, 0),))
        for types in ((whole, self.AGE_RAW), (self.AGE_RAW, whole), (U32, self.AGE_RAW)):
            found = self.found(*types, symbols=("Cell.raw",))
            assert (found, list(found.apart)) == (Placed({"Cell.raw": 0x102}, {}), ["Cell"])
            assert found.links == {"Cell.raw": ("Cell", 2)}

    def test_a_member_of_an_atomic_structure_is_one_its_unit_has(self) -> None:
        atomic = Unsupported("an _Atomic type", self.AGE_RAW)
        for types in ((atomic, self.RAW_AGE), (self.RAW_AGE, atomic)):
            found = self.found(*types, symbols=("Cell.raw",))
            assert list(found.reasons) == ["Cell.raw"]
            assert "the units of the image do not agree" in found.reasons["Cell.raw"]

    def test_a_member_no_unit_has_is_missing_for_the_reason_of_the_first(self) -> None:
        found = self.found(self.AGE_RAW, U32, symbols=("Cell.old",))
        assert found.reasons == {"Cell.old": "'Cell' has no member named 'old' in the image"}
        assert list(found.apart) == ["Cell"]

    def test_an_element_is_a_place_as_a_member_is(self) -> None:
        """The second element is where the size of the first ends."""
        wide = Struct("Cell_s", 8, (*self.AGE_RAW.members, Member("extra", U32, 32)))
        found = self.found(
            Array(self.AGE_RAW, (2,)),
            Array(wide, (3,)),
            symbols=("Cell[0].raw", "Cell[1].raw", "Cell[2].raw"),
        )
        assert found == Placed(
            {"Cell[0].raw": 0x102, "Cell[2].raw": 0x112},
            {
                "Cell[1].raw": "the units of the image do not agree on where 'Cell[1].raw' lies "
                "in 'Cell': at byte 6 by 'a.c' and at byte 10 by 'b.c'"
            },
        )

    def test_a_path_is_followed_once_in_each_type_however_many_units_state_it(self) -> None:
        """Hundreds of units include one header, and one stale object another."""

        def reached(asked: tuple[str, ...]) -> int:
            ours, theirs = Walked(self.AGE_RAW.members), Walked(self.LONGER.members)
            types = [Struct("Cell_s", 4, ours), Struct("Cell_s", 8, theirs)]
            found = self.found(*types, *reversed(types), symbols=asked)
            assert set(found.addresses) == set(asked)
            return ours.reached + theirs.reached

        assert reached(("Cell.age", "Cell.raw")) - reached(("Cell.raw",)) == 2

    def test_a_bitfield_is_at_the_bits_the_units_agree_on(self) -> None:
        first = Struct("Cell_s", 4, (Member("a", U32, 0, 3), Member("b", U32, 3, 5)))
        second = Struct("Cell_s", 4, (Member("a", U32, 0, 3), Member("b", U32, 4, 5)))
        assert self.found(first, second, symbols=(), a=4, b=4) == Placed(
            {"Cell.a": 0x100},
            {
                "Cell.b": "the units of the image do not agree on where 'Cell.b' lies in 'Cell': "
                "as 5 bits at bit 3 by 'a.c' and as 5 bits at bit 4 by 'b.c'"
            },
            masks={"Cell.a": 0x7},
        )

    @pytest.mark.parametrize("asked", [{"symbols": ("Cell.a",)}, {"symbols": (), "a": 4}])
    def test_a_bitfield_and_a_value_are_two_places(self, asked: dict[str, Any]) -> None:
        first = Struct("Cell_s", 4, (Member("a", U32, 0, 1),))
        second = Struct("Cell_s", 4, (Member("a", U32, 0),))
        assert self.found(first, second, **asked).reasons == {
            "Cell.a": "the units of the image do not agree on where 'Cell.a' lies in 'Cell': as 1 "
            "bit at bit 0 by 'a.c' and at byte 0 by 'b.c'"
        }

    def test_the_word_of_a_bitfield_is_inside_the_variable_as_the_unit_that_has_it_does(
        self,
    ) -> None:
        """A word reaches past the variable of the first unit, which has no such field."""
        field = Struct("Cell_s", 8, (Member("f", U32, 34, 3),))
        found = self.found(U32, field, symbols=(), f=4)
        assert (found.addresses, found.masks) == ({"Cell.f": 0x104}, {"Cell.f": 0b11100})

    @pytest.mark.parametrize(
        "types",
        [(AGE_RAW, LONGER), (LONGER, AGE_RAW), (LONGER,)],
        ids=["the shorter first", "the longer first", "the longer alone"],
    )
    def test_a_member_past_the_end_of_the_symbol_is_at_no_address(
        self, types: tuple[CType, ...]
    ) -> None:
        """A weak definition may be longer than the one the linker kept, whose unit may state no
        type at all: what lies past the end is the next variable."""
        found = self.found(*types, symbols=("Cell", "Cell.raw", "Cell.end"), holds=4, f=2)
        past = "reaches past the end of 'Cell', which the symbol table holds as 4 bytes"
        assert found == Placed(
            {"Cell": 0x100, "Cell.raw": 0x102},
            {"Cell.end": f"'Cell.end' {past}", "Cell.f": f"'Cell.f' {past}"},
        )

    def test_a_member_that_starts_inside_the_symbol_ends_inside_it_too(self) -> None:
        first, second = Member("low", U16, 0), Member("wide", U32, 16)
        packed = Struct("Cell_s", 6, (first, second))
        assert self.found(packed, symbols=("Cell.wide",), holds=6).addresses == {"Cell.wide": 0x102}
        assert self.found(packed, symbols=("Cell.wide",), holds=5).reasons == {
            "Cell.wide": "'Cell.wide' reaches past the end of 'Cell', which the symbol table holds "
            "as 5 bytes"
        }

    @pytest.mark.parametrize("what", ["an _Atomic type", "a union", UNSIZED])
    def test_a_member_whose_type_states_no_size_starts_inside_the_symbol(self, what: str) -> None:
        """How far it reaches is not known, and it starts where the next variable does."""
        longer = Struct("Cell_s", 8, (*self.AGE_RAW.members, Member("last", Unsupported(what), 32)))
        for types in ((self.AGE_RAW, longer), (longer, self.AGE_RAW)):
            assert self.found(*types, symbols=("Cell.last",), holds=4).reasons == {
                "Cell.last": "'Cell.last' reaches past the end of 'Cell', which the symbol table "
                "holds as 4 bytes"
            }
            found = self.found(*types, symbols=("Cell.last",), holds=8)
            assert found.addresses == {"Cell.last": 0x104}

    def test_the_end_of_the_symbol_is_asked_only_where_the_descriptions_do_not_agree(self) -> None:
        """An array without a length, and nothing in it, ends the structure it is the last of."""
        queue = Struct(
            "Cell_s", 2, (Member("count", U16, 0), Member("item", Unsupported(UNSIZED), 16))
        )
        found = self.found(queue, queue, symbols=("Cell.count", "Cell.item"), holds=2)
        assert found == Placed({"Cell.count": 0x100, "Cell.item": 0x102}, {})

    def test_a_member_of_two_sizes_ends_where_the_shorter_does(self) -> None:
        """The two put it at one place, and by the shorter one, which is the variable the linker
        kept, it is inside that: in either order."""
        short, longer = (
            Struct("Cell_s", ctype.size, (Member("raw", ctype, 0),)) for ctype in (U16, U32)
        )
        for types in ((short, longer), (longer, short)):
            found = self.found(*types, symbols=("Cell", "Cell.raw"), holds=2)
            assert found == Placed({"Cell": 0x100, "Cell.raw": 0x100}, {})

    def test_an_element_past_the_end_of_the_symbol_is_at_no_address(self) -> None:
        asked = ("Cell[1].raw", "Cell[2].age")
        found = self.found(
            Array(self.AGE_RAW, (2,)), Array(self.AGE_RAW, (3,)), symbols=asked, holds=8
        )
        assert found == Placed(
            {"Cell[1].raw": 0x106},
            {
                "Cell[2].age": "'Cell[2].age' reaches past the end of 'Cell', which the symbol "
                "table holds as 8 bytes"
            },
        )

    def test_a_symbol_without_a_size_ends_nowhere(self) -> None:
        """As one written in assembly states none."""
        assert self.found(self.LONGER, symbols=("Cell.end",)).addresses == {"Cell.end": 0x104}

    def test_a_variable_clang_renamed_ends_where_the_renamed_symbol_does(self) -> None:
        types = ("a.c", self.LONGER), ("b.c", self.AGE_RAW)
        img = replace(
            image(*(stored("Cell", ctype, unit=unit, address=0x100) for unit, ctype in types)),
            renamed={("Cell", 0x100): "Cell.0"},
            object_sizes={("Cell.0", 0x100): 4},
        )
        found = placed(img, "Cell.raw", "Cell.end")
        assert found.links == {"Cell.raw": ("Cell.0", 2)}
        assert found.reasons == {
            "Cell.end": "'Cell.end' reaches past the end of 'Cell', which the symbol table holds "
            "as 4 bytes"
        }

    def test_the_word_of_a_bitfield_ends_where_the_symbol_does(self) -> None:
        """The most aligned word that holds the field reaches past the symbol of 6 bytes."""
        field = Struct("Cell_s", 8, (Member("f", U32, 36, 3),))
        for holds, address, mask in ((8, 0x104, 0b111 << 4), (6, 0x102, 0b111 << 20)):
            found = self.found(field, symbols=(), holds=holds, f=4)
            assert (found.addresses, found.masks) == ({"Cell.f": address}, {"Cell.f": mask})

    def test_the_word_of_a_bitfield_does_not_depend_on_which_unit_is_first(self) -> None:
        """One packs the structure into 5 bytes: its last word starts at byte 1."""
        packed, padded = (Struct("Cell_s", size, (Member("f", U32, 36, 3),)) for size in (5, 8))
        for types in ((packed, padded), (padded, packed)):
            found = self.found(*types, symbols=(), holds=8, f=4)
            assert (found.addresses, found.masks) == ({"Cell.f": 0x104}, {"Cell.f": 0b111 << 4})


class TestWithoutPyelftools:
    def test_reading_a_map_needs_no_pyelftools(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``generate`` imports this module on every run and only an image needs pyelftools,
        so a broken installation that lacks it still reads a map. Every elftools module an
        earlier test loaded is taken out first, as ``tests/test_cli.py``'s test of a missing
        pyelftools explains, and the package keeps the module it had."""
        for name in [name for name in sys.modules if name.partition(".")[0] == "elftools"]:
            monkeypatch.delitem(sys.modules, name)
        monkeypatch.setitem(sys.modules, "elftools", None)
        monkeypatch.delitem(sys.modules, "ddd.elf")
        monkeypatch.delitem(sys.modules, "ddd.addresses")
        monkeypatch.setattr(ddd, "addresses", ddd.addresses)
        fresh = importlib.import_module("ddd.addresses")
        path = tree / "addresses.json"
        path.write_text('{"A": "0x10"}', encoding="utf-8")
        assert fresh.load_address_map(path) == {"A": 0x10}


class TestTheImagesOfTwoCompilerOptions:
    """Built by ``docker/build_elf_fixtures.py`` from the source of the type unit fixture, which
    holds ``Struct_Inlet`` (a structure with an array) and ``Cal_Gain``."""

    def test_a_split_image_names_the_dwo_files_for_every_symbol(self) -> None:
        img = open_image(FIXTURES / "split-dwarf.elf")
        found = addresses_from_image(img, ["Struct_Inlet.raw[0]", "Cal_Gain"])
        assert found.addresses == {}
        said = (
            "the symbol table holds it, and the debug information of this image is in separate "
            ".dwo files (-gsplit-dwarf), which this tool does not read"
        )
        assert found.reasons == {
            "Struct_Inlet.raw[0]": (
                f"the image's debug information holds no variable named 'Struct_Inlet'; {said}"
            ),
            "Cal_Gain": f"the image's debug information holds no variable named 'Cal_Gain'; {said}",
        }

    def test_a_split_image_of_dwarf_4_is_told_the_same(self) -> None:
        """GNU's DWARF 4 extension names the skeleton's ``.dwo`` another way."""
        img = open_image(FIXTURES / "split-dwarf-4.elf")
        assert img.split_dwarf
        assert "separate .dwo files" in reason(img, "Cal_Gain")

    def test_an_image_of_debug_level_1_places_the_variables_and_not_a_path_into_one(self) -> None:
        img = open_image(FIXTURES / "debug-level-1.elf")
        found = addresses_from_image(img, ["Struct_Inlet", "Cal_Gain", "Struct_Inlet.raw[0]"])
        assert sorted(found.addresses) == ["Cal_Gain", "Struct_Inlet"]
        assert found.reasons == {
            "Struct_Inlet.raw[0]": (
                "the image's debug information gives 'Struct_Inlet' no type, as -g1 leaves it, "
                "so no path into it can be followed"
            )
        }

    def test_an_image_of_full_debug_information_is_neither(self) -> None:
        for name in ("x86_64", "armv7m"):
            assert not open_image(FIXTURES / f"{name}.elf").split_dwarf
        assert open_image(FIXTURES / "split-dwarf.elf").split_dwarf
        assert not open_image(FIXTURES / "debug-level-1.elf").split_dwarf
