"""``elf-mismatch``: the image an a2l takes its addresses from, held to the description.

The C a build compiles is written by templates the project owns and edited by hand, so what the
generator promises of it holds only of the shipped templates. The run that reads the image sees the
C that was compiled: each placed variable is compared on the size and encoding of an element, the
qualifiers its kind carries and its shape, as a warning, and a variable that agrees is not said a
word of.

Three layers, each asking what the others cannot. Images written by hand state every type a
compiler can make of one declaration, and the exact sentence of each difference; the address
fixtures' images, five toolchains each, hold the project as DDD generated it and twice as a
build could have gone wrong (``tests/fixtures/addresses/unqualified`` and ``.../widened``); and
``units-disagree.elf``, an image one name of which two units describe in two ways.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from conftest import (
    bits_member,
    component,
    declare,
    messages,
    project,
    run_analysis,
    struct_type,
    types,
)
from conftest import value_member as member_of
from ddd.addresses import addresses_from_image
from ddd.agreement import disagreements
from ddd.cli import EXIT_FINDINGS, EXIT_OK, main
from ddd.elf import (
    DECLARED_ONLY,
    DW_ATE_BOOLEAN,
    DW_ATE_COMPLEX_FLOAT,
    DW_ATE_FLOAT,
    DW_ATE_SIGNED,
    DW_ATE_UTF,
    UNDEFINED_ENUM,
    UNSIZED,
    Array,
    Base,
    CType,
    Declared,
    Enum,
    Image,
    Member,
    Qualified,
    Struct,
    Typedef,
    Unsupported,
    Variable,
)
from ddd.ir import DataDictionary
from test_addresses import S8, S16, U8, U16, U32, image, stored
from test_cli import (
    ADDRESS_FIXTURES,
    ADDRESS_PROJECT,
    ADDRESS_ROWS,
    BIAS_IGNORED,
    bias_warning,
)

FIXTURES = Path(__file__).parent / "fixtures" / "elf"

BOOL = Base("_Bool", DW_ATE_BOOLEAN, 1)
F32 = Base("float", DW_ATE_FLOAT, 4)
F64 = Base("double", DW_ATE_FLOAT, 8)
S32 = Base("int", DW_ATE_SIGNED, 4)
ENUM_U16 = Enum("Mode_e", 2, False, (("OFF", 0), ("ON", 1)))
ENUM_S16 = Enum("Mode_e", 2, True, (("OFF", 0), ("ON", -1)))
POINTER = Unsupported("a pointer")

UWORD = Typedef("UWORD", Typedef("uint16_t", U16))
"""What a platform header makes of ``unsigned short``: a name of the project's over the ISO one."""


def const(inner: CType) -> CType:
    return Qualified(inner, const=True)


def volatile(inner: CType) -> CType:
    return Qualified(inner, volatile=True)


def atomic(inner: CType) -> CType:
    return Unsupported("an _Atomic type", inner)


def described(*declarations: dict[str, Any], tmp_path: Path, **files: Any) -> DataDictionary:
    """The dictionary of one component declaring ``declarations``."""
    dictionary, bag = run_analysis(
        tmp_path,
        {
            "project.ddd.json": project("P", "c.ddd.json", *files),
            "c.ddd.json": component("C", *declarations),
            **files,
        },
    )
    assert dictionary is not None, messages(bag)
    return dictionary


def judged(
    dictionary: DataDictionary,
    held: Image,
    *symbols: str,
    bitfields: dict[str, int] | None = None,
) -> tuple[list[str], list[tuple[str, ...]]]:
    """What the comparison says of ``symbols`` as ``held`` holds them, and of ``bitfields``, each
    with the size of its datatype: the sentences, and the notes of each."""
    placed = addresses_from_image(held, symbols, bitfields)
    assert placed.reasons == {}
    found = disagreements(dictionary, placed)
    return [entry.message for entry in found], [entry.notes for entry in found]


def says(name: str, *differences: str) -> str:
    return f"'{name}' is not held by the image as its description states: " + "; ".join(differences)


def differs(what: str, stated: str, holds: str) -> str:
    return f"as its {what}, the description states {stated} and the image holds {holds}"


def differ(what: str, members: str, stated: str, holds: str) -> str:
    """The same of ``members`` of the variable, spelled as the finding names them."""
    return (
        f"as the {what} of its {members}, the description states {stated} and the image holds "
        f"{holds}"
    )


KIND = {
    "measurement": {},
    "volatile": {"volatile": True},
    "parameter": {"kind": "parameter"},
    "calibration that something else writes": {"kind": "parameter", "volatile": True},
    "block": {"kind": "value_block", "dimensions": [4]},
    "grid": {"dimensions": [2, 3]},
}


class TestAVariableTheImageHoldsAsDescribed:
    """The agreeing control, row by row: what a build of the generated C holds, in every
    spelling a compiler gives it. Each is silent."""

    @pytest.mark.parametrize(
        ("datatype", "definition", "held"),
        [
            ("uint16", {}, U16),
            ("uint16", {}, UWORD),
            ("uint16", {"volatile": True}, volatile(UWORD)),
            ("uint16", {"kind": "parameter"}, const(UWORD)),
            ("uint16", {"kind": "parameter"}, Typedef("CalWord", const(U16))),
            ("uint16", {"kind": "parameter", "volatile": True}, const(volatile(UWORD))),
            ("uint16", {"kind": "parameter", "volatile": True}, volatile(const(UWORD))),
            ("uint16", {"kind": "value_block", "dimensions": [4]}, Array(const(U16), (4,))),
            ("uint16", {"kind": "value_block", "dimensions": [4]}, const(Array(U16, (4,)))),
            ("uint16", {"dimensions": [2, 3]}, Array(U16, (2, 3))),
            ("uint16", {"dimensions": [2, 3]}, Array(Array(U16, (3,)), (2,))),
            ("uint16", {"dimensions": [2, 3]}, Array(Typedef("Row", Array(U16, (3,))), (2,))),
            ("uint8", {}, U8),
            ("sint8", {}, S8),
            ("sint16", {}, S16),
            ("sint32", {}, S32),
            ("uint32", {}, U32),
            ("boolean", {}, BOOL),
            ("boolean", {}, U8),
            ("float32", {}, F32),
            ("float64", {}, F64),
            ("uint16", {}, ENUM_U16),
            ("sint16", {}, ENUM_S16),
            ("uint16", {}, Unsupported("void")),
        ],
        ids=lambda value: value if isinstance(value, str) else "",
    )
    def test_it_is_not_said_a_word_of(
        self, tmp_path: Path, datatype: str, definition: dict[str, Any], held: CType
    ) -> None:
        dictionary = described(declare("local", "V", datatype, **definition), tmp_path=tmp_path)
        assert judged(dictionary, image(stored("V", held)), "V") == ([], [])

    def test_a_table_storing_its_counts_is_the_one_run_of_them_and_its_values(
        self, tmp_path: Path
    ) -> None:
        """``[1 + 4]`` for a curve of four points, as the generated C declares it."""
        dictionary, bag = run_analysis(
            tmp_path,
            {
                "project.ddd.json": project("P", "c.ddd.json", point_counts="leading"),
                "c.ddd.json": component(
                    "C",
                    declare("local", "AX", "uint16", kind="axis", size=4),
                    declare("local", "Cu", "uint16", kind="curve", axis="AX"),
                ),
            },
        )
        assert dictionary is not None, messages(bag)
        flat = image(
            stored("AX", const(Array(U16, (5,))), address=0x100),
            stored("Cu", const(Array(U16, (5,))), address=0x200),
        )
        assert judged(dictionary, flat, "AX", "Cu") == ([], [])
        nested = image(
            stored("AX", const(Array(U16, (4,))), address=0x100),
            stored("Cu", const(Array(U16, (5,))), address=0x200),
        )
        assert judged(dictionary, nested, "AX", "Cu")[0] == [
            says("AX", differs("shape", "[5]", "[4]"))
        ]

    def test_a_structure_and_each_member_it_places(self, tmp_path: Path) -> None:
        dictionary = described(
            declare("local", "S", typename="Sample_t", volatile=True, dimensions=[2]),
            tmp_path=tmp_path,
            **{"t.ddd.json": types(struct_type("Sample_t", member_of("raw", "uint16")))},
        )
        struct = Struct("Sample_t", 2, (Member("raw", U16, 0),))
        held = image(stored("S", volatile(Array(Typedef("Sample_t", struct), (2,)))))
        assert judged(dictionary, held, "S[0].raw", "S[1].raw") == ([], [])


class TestAVariableTheImageHoldsOtherwise:
    """What a template that leaves a qualifier out, a hand edit that widens a type or one that
    reshapes an array makes of the image, one sentence each."""

    def test_a_uint32_defined_for_a_uint16_declaration_differs_in_its_size(
        self, tmp_path: Path
    ) -> None:
        dictionary = described(declare("local", "ValueE", "uint16"), tmp_path=tmp_path)
        held = image(stored("ValueE", Typedef("uint32_t", U32), address=0x2000_0100))
        assert judged(dictionary, held, "ValueE") == (
            [says("ValueE", differs("size", "2 bytes (uint16)", "4 bytes (uint32_t)"))],
            [
                (
                    "the a2l is written from the description, so a calibration tool reads this "
                    "variable as the image does not hold it",
                )
            ],
        )

    @pytest.mark.parametrize(
        ("datatype", "held", "differences"),
        [
            (
                "uint16",
                S16,
                [differs("encoding", "an unsigned integer", "a signed integer")],
            ),
            (
                "sint16",
                U16,
                [differs("encoding", "a signed integer", "an unsigned integer")],
            ),
            (
                "float32",
                U32,
                [differs("encoding", "a floating point number", "an unsigned integer")],
            ),
            (
                "uint32",
                F32,
                [differs("encoding", "an unsigned integer", "a floating point number")],
            ),
            (
                "boolean",
                S8,
                [differs("encoding", "a boolean", "a signed integer")],
            ),
            (
                "uint8",
                BOOL,
                [differs("encoding", "an unsigned integer", "a boolean")],
            ),
            (
                "uint16",
                ENUM_S16,
                [differs("encoding", "an unsigned integer", "a signed integer enumeration")],
            ),
            (
                "float64",
                U32,
                [
                    differs("size", "8 bytes (float64)", "4 bytes (unsigned int)"),
                    differs("encoding", "a floating point number", "an unsigned integer"),
                ],
            ),
        ],
        ids=[
            "unsigned declared signed",
            "signed declared unsigned",
            "float declared an integer",
            "integer declared a float",
            "boolean declared a signed byte",
            "unsigned byte declared a boolean",
            "an enumeration of the other sign",
            "size and encoding at once",
        ],
    )
    def test_an_encoding_or_both_it_and_the_size(
        self, tmp_path: Path, datatype: str, held: CType, differences: list[str]
    ) -> None:
        dictionary = described(declare("local", "V", datatype), tmp_path=tmp_path)
        assert judged(dictionary, image(stored("V", held)), "V")[0] == [says("V", *differences)]

    @pytest.mark.parametrize(
        ("name", "size"), [("char8_t", 1), ("char16_t", 2), ("char32_t", 4)], ids=["8", "16", "32"]
    )
    def test_a_character_of_cplusplus_is_the_unsigned_integer_that_it_is_in_c(
        self, tmp_path: Path, name: str, size: int
    ) -> None:
        """Each is a type of its own there, with an encoding of its own."""
        held = image(stored("V", Base(name, DW_ATE_UTF, size)))
        dictionary = described(declare("local", "V", f"uint{8 * size}"), tmp_path=tmp_path)
        assert judged(dictionary, held, "V") == ([], [])
        dictionary = described(declare("local", "V", f"sint{8 * size}"), tmp_path=tmp_path)
        assert judged(dictionary, held, "V")[0] == [
            says("V", differs("encoding", "a signed integer", "an unsigned integer"))
        ]

    @pytest.mark.parametrize(
        ("definition", "held", "stated", "holds"),
        [
            ({"kind": "parameter"}, U16, "const", "none"),
            ({"volatile": True}, U16, "volatile", "none"),
            ({"kind": "parameter", "volatile": True}, const(U16), "const volatile", "const"),
            ({"kind": "parameter", "volatile": True}, volatile(U16), "const volatile", "volatile"),
            ({}, const(U16), "none", "const"),
            ({}, volatile(U16), "none", "volatile"),
            ({"kind": "parameter"}, volatile(Typedef("T", U16)), "const", "volatile"),
            ({"kind": "value_block", "dimensions": [4]}, Array(U16, (4,)), "const", "none"),
        ],
        ids=[
            "calibration without const",
            "volatile dropped",
            "const volatile without volatile",
            "const volatile without const",
            "a measurement made const",
            "a measurement made volatile",
            "the other one of the two",
            "the elements of an array",
        ],
    )
    def test_the_qualifiers_of_the_kind(
        self,
        tmp_path: Path,
        definition: dict[str, Any],
        held: CType,
        stated: str,
        holds: str,
    ) -> None:
        dictionary = described(declare("local", "V", "uint16", **definition), tmp_path=tmp_path)
        said, _ = judged(dictionary, image(stored("V", held)), "V")
        assert said == [says("V", differs("qualifiers", stated, holds))]

    @pytest.mark.parametrize(
        ("held", "holds"),
        [
            (volatile(atomic(U16)), "volatile"),
            (atomic(volatile(U16)), "volatile"),
            (const(volatile(atomic(U16))), "const volatile"),
            (atomic(const(volatile(U16))), "const volatile"),
        ],
        ids=["around", "within", "both-around", "both-within"],
    )
    def test_a_qualifier_on_either_side_of_atomic_is_the_variable_s(
        self, tmp_path: Path, held: CType, holds: str
    ) -> None:
        """gcc writes that of a ``volatile _Atomic`` variable inside the ``_Atomic``, and clang
        around it: the variable was said to lack what its description and its source both state,
        and one that is ``volatile`` by its source alone was not told."""
        what = differs("type", "uint16", "an _Atomic type, which is not a number")
        for stated in ("none", "volatile"):
            dictionary = described(
                declare("local", "V", "uint16", volatile=stated == "volatile"), tmp_path=tmp_path
            )
            more = [differs("qualifiers", stated, holds)] if stated != holds else []
            assert judged(dictionary, image(stored("V", held)), "V")[0] == [says("V", what, *more)]

    @pytest.mark.parametrize(
        ("definition", "held", "stated", "holds"),
        [
            ({"dimensions": [4]}, U16, "[4]", "a scalar"),
            ({}, Array(U16, (4,)), "a scalar", "[4]"),
            ({"dimensions": [4]}, Array(U16, (5,)), "[4]", "[5]"),
            ({"dimensions": [4]}, Array(U16, (2, 2)), "[4]", "[2][2]"),
            ({"dimensions": [2, 3]}, Array(U16, (6,)), "[2][3]", "[6]"),
            ({"dimensions": [2, 3]}, Array(U16, (3, 2)), "[2][3]", "[3][2]"),
        ],
        ids=[
            "an array that is a scalar",
            "a scalar that is an array",
            "one extent longer",
            "one dimension that is two",
            "two dimensions that are one",
            "the extents the other way round",
        ],
    )
    def test_the_shape(
        self,
        tmp_path: Path,
        definition: dict[str, Any],
        held: CType,
        stated: str,
        holds: str,
    ) -> None:
        dictionary = described(declare("local", "V", "uint16", **definition), tmp_path=tmp_path)
        said, _ = judged(dictionary, image(stored("V", held)), "V")
        assert said == [says("V", differs("shape", stated, holds))]

    def test_every_difference_of_a_variable_is_one_sentence_in_a_fixed_order(
        self, tmp_path: Path
    ) -> None:
        dictionary = described(
            declare("local", "V", "uint16", kind="value_block", dimensions=[4]), tmp_path=tmp_path
        )
        held = image(stored("V", Array(volatile(S32), (2,))))
        assert judged(dictionary, held, "V")[0] == [
            says(
                "V",
                differs("size", "2 bytes (uint16)", "4 bytes (int)"),
                differs("encoding", "an unsigned integer", "a signed integer"),
                differs("shape", "[4]", "[2]"),
                differs("qualifiers", "const", "volatile"),
            )
        ]

    @pytest.mark.parametrize(
        ("datatype", "held", "what"),
        [
            ("uint32", POINTER, "a pointer"),
            ("uint32", Unsupported("an _Atomic type", U32), "an _Atomic type"),
            ("uint32", Struct("Pair_s", 4, ()), "struct Pair_s"),
            ("uint32", Typedef("Pair_t", Struct(None, 4, ())), "Pair_t"),
        ],
        ids=["a pointer", "atomic", "a structure", "a typedef of an anonymous structure"],
    )
    def test_a_type_that_is_no_number(
        self, tmp_path: Path, datatype: str, held: CType, what: str
    ) -> None:
        dictionary = described(declare("local", "V", datatype), tmp_path=tmp_path)
        said, _ = judged(dictionary, image(stored("V", held)), "V")
        assert said == [says("V", differs("type", "uint32", f"{what}, which is not a number"))]

    def test_the_type_is_spelled_as_the_source_names_it_outermost_typedef_first(
        self, tmp_path: Path
    ) -> None:
        dictionary = described(declare("local", "V", "uint16"), tmp_path=tmp_path)
        wide = Typedef("UWORD", Typedef("uint32_t", U32))
        said, _ = judged(dictionary, image(stored("V", wide)), "V")
        assert said == [says("V", differs("size", "2 bytes (uint16)", "4 bytes (UWORD)"))]

    def test_the_variables_come_in_the_order_of_their_names_whatever_the_order_asked(
        self, tmp_path: Path
    ) -> None:
        dictionary = described(
            declare("local", "B", "uint16"), declare("local", "A", "uint16"), tmp_path=tmp_path
        )
        held = image(stored("A", U32, address=0x100), stored("B", U32, address=0x200))
        said, _ = judged(dictionary, held, "B", "A")
        assert [text.split("'")[1] for text in said] == ["A", "B"]

    @pytest.mark.parametrize(
        ("definition", "held", "differences", "note"),
        [
            ({"volatile": True}, U16, [differs("qualifiers", "volatile", "none")], "qualifier"),
            (
                {"volatile": True},
                U32,
                [
                    differs("size", "2 bytes (uint16)", "4 bytes (unsigned int)"),
                    differs("qualifiers", "volatile", "none"),
                ],
                "a2l",
            ),
            ({}, Array(U16, (2,)), [differs("shape", "a scalar", "[2]")], "a2l"),
        ],
        ids=["a qualifier alone", "a qualifier beside a size", "a shape alone"],
    )
    def test_the_note_says_what_follows_from_what_differs(
        self,
        tmp_path: Path,
        definition: dict[str, Any],
        held: CType,
        differences: list[str],
        note: str,
    ) -> None:
        """No reader of the a2l misreads a qualifier, which the a2l does not carry: the code is
        what changes. A size, an encoding or a shape is read wrongly from the a2l."""
        dictionary = described(declare("local", "V", "uint16", **definition), tmp_path=tmp_path)
        said, notes = judged(dictionary, image(stored("V", held)), "V")
        assert said == [says("V", *differences)]
        assert notes == [
            (
                {
                    "qualifier": "the a2l carries no qualifier, so what differs is the code "
                    "compiled from this definition, which treats the variable as the image "
                    "holds it",
                    "a2l": "the a2l is written from the description, so a calibration tool "
                    "reads this variable as the image does not hold it",
                }[note],
            )
        ]

    @pytest.mark.parametrize(
        ("datatype", "held", "stated", "holds"),
        [
            ("uint8", U16, "1 byte (uint8)", "2 bytes (short unsigned int)"),
            ("uint16", U8, "2 bytes (uint16)", "1 byte (unsigned char)"),
            ("uint16", Enum("Mode_e", 4, False, ()), "2 bytes (uint16)", "4 bytes (enum Mode_e)"),
            ("uint16", Enum(None, 4, False, ()), "2 bytes (uint16)", "4 bytes (an enumeration)"),
        ],
        ids=[
            "one byte declared",
            "one byte held",
            "a tagged enumeration",
            "an anonymous enumeration",
        ],
    )
    def test_a_size_is_spelled_in_the_singular_for_one_and_a_type_as_the_source_names_it(
        self, tmp_path: Path, datatype: str, held: CType, stated: str, holds: str
    ) -> None:
        dictionary = described(declare("local", "V", datatype), tmp_path=tmp_path)
        said, _ = judged(dictionary, image(stored("V", held)), "V")
        assert said == [says("V", differs("size", stated, holds))]

    def test_a_structure_without_a_tag_or_a_typedef_is_a_structure(self, tmp_path: Path) -> None:
        dictionary = described(declare("local", "V", "uint32"), tmp_path=tmp_path)
        said, _ = judged(dictionary, image(stored("V", Struct(None, 4, ()))), "V")
        assert said == [says("V", differs("type", "uint32", "a structure, which is not a number"))]

    def test_a_base_type_that_is_no_integer_nor_float_is_named_by_its_encoding(
        self, tmp_path: Path
    ) -> None:
        dictionary = described(declare("local", "V", "float64"), tmp_path=tmp_path)
        complex_float = Base("complex double", DW_ATE_COMPLEX_FLOAT, 8)
        said, _ = judged(dictionary, image(stored("V", complex_float)), "V")
        assert said == [
            says(
                "V",
                differs("encoding", "a floating point number", "a base type of DWARF encoding 0x3"),
            )
        ]

    def test_the_declaration_the_image_names_is_a_note(self, tmp_path: Path) -> None:
        from ddd.elf import Declared

        dictionary = described(declare("local", "V", "uint16"), tmp_path=tmp_path)
        variable = Variable(
            "V", "u.c", U32, Declared("src/ddd_globals.c", 12), address=0x100, external=True
        )
        _, notes = judged(dictionary, image(variable), "V")
        assert notes[0][1:] == (
            "the image's debug information declares it at src/ddd_globals.c:12",
        )


class TestAStructuredVariable:
    """It is held to the qualifiers and the shape of the whole variable, and each member it
    places to the datatype and the shape the member states: one finding, whatever differs."""

    SAMPLE = Struct("Sample_t", 4, (Member("raw", U16, 0), Member("seen", Array(U8, (2,)), 16)))

    def dictionary(self, tmp_path: Path, **definition: Any) -> DataDictionary:
        sample = struct_type(
            "Sample_t", member_of("raw", "uint16"), member_of("seen", "uint8", dimensions=[2])
        )
        return described(
            declare("local", "S", typename="Sample_t", **definition),
            tmp_path=tmp_path,
            **{"t.ddd.json": types(sample)},
        )

    def test_a_member_of_another_size_is_named_by_its_path(self, tmp_path: Path) -> None:
        wide = Struct("Sample_t", 8, (Member("raw", U32, 0), Member("seen", Array(U8, (2,)), 32)))
        said, _ = judged(self.dictionary(tmp_path), image(stored("S", wide)), "S.raw", "S.seen")
        assert said == [
            says("S", differ("size", "member 'raw'", "2 bytes (uint16)", "4 bytes (unsigned int)"))
        ]

    def test_a_member_of_another_shape_is_named_by_its_path(self, tmp_path: Path) -> None:
        longer = Struct("Sample_t", 6, (Member("raw", U16, 0), Member("seen", Array(U8, (4,)), 16)))
        said, _ = judged(self.dictionary(tmp_path), image(stored("S", longer)), "S.raw", "S.seen")
        assert said == [says("S", differ("shape", "member 'seen'", "[2]", "[4]"))]

    def test_the_variable_is_held_to_its_qualifiers_and_shape(self, tmp_path: Path) -> None:
        dictionary = self.dictionary(tmp_path, volatile=True, dimensions=[2])
        held = image(stored("S", Array(self.SAMPLE, (3,))))
        said, _ = judged(dictionary, held, "S[0].raw")
        assert said == [
            says(
                "S",
                differs("shape", "[2]", "[3]"),
                differs("qualifiers", "volatile", "none"),
            )
        ]

    def test_the_variable_and_its_members_are_one_finding(self, tmp_path: Path) -> None:
        """The variable's own differences come first."""
        dictionary = self.dictionary(tmp_path, volatile=True, dimensions=[2])
        wide = Struct("Sample_t", 8, (Member("raw", U32, 0), Member("seen", Array(U8, (4,)), 32)))
        held = image(stored("S", Array(wide, (3,))))
        said, _ = judged(dictionary, held, "S[0].raw", "S[0].seen", "S[1].raw", "S[1].seen")
        assert said == [
            says(
                "S",
                differs("shape", "[2]", "[3]"),
                differs("qualifiers", "volatile", "none"),
                differ("size", "member 'raw'", "2 bytes (uint16)", "4 bytes (unsigned int)"),
                differ("shape", "member 'seen'", "[2]", "[4]"),
            )
        ]

    def test_an_array_of_eight_names_a_member_once(self, tmp_path: Path) -> None:
        """An array's elements are of one type, so what differs in one differs in all."""
        cell = struct_type(
            "Cell_t",
            member_of("volt", "uint16"),
            member_of("temp", "uint16"),
            member_of("state", "uint8"),
        )
        dictionary = described(
            declare("local", "Cells", typename="Cell_t", dimensions=[8]),
            tmp_path=tmp_path,
            **{"t.ddd.json": types(cell)},
        )
        layout = Struct(
            "Cell_t", 8, (Member("volt", U32, 0), Member("temp", S16, 32), Member("state", U8, 48))
        )
        held = image(stored("Cells", const(Array(Typedef("Cell_t", layout), (8,)))))
        members = ("volt", "temp", "state")
        asked = [f"Cells[{index}].{member}" for index in range(8) for member in members]
        assert judged(dictionary, held, *asked) == (
            [
                says(
                    "Cells",
                    differs("qualifiers", "none", "const"),
                    differ("encoding", "member 'temp'", "an unsigned integer", "a signed integer"),
                    differ("size", "member 'volt'", "2 bytes (uint16)", "4 bytes (unsigned int)"),
                )
            ],
            [(TODAY,)],
        )

    def test_a_member_of_a_member_is_named_by_its_path_without_the_indices(
        self, tmp_path: Path
    ) -> None:
        """In the order of what is read, whichever way the symbols sort: ``S[0][0].cell2`` comes
        before ``S[0][0].cell[0]``."""
        dictionary = described(
            declare("local", "S", typename="Outer_t", dimensions=[2, 3]),
            tmp_path=tmp_path,
            **{
                "t.ddd.json": types(
                    struct_type("Inner_t", member_of("raw", "uint16"), member_of("ok", "uint8")),
                    struct_type(
                        "Outer_t",
                        member_of("cell", typename="Inner_t", dimensions=[2]),
                        member_of("cell2", typename="Inner_t"),
                    ),
                )
            },
        )
        inner = Struct("Inner_t", 4, (Member("raw", S16, 0), Member("ok", U8, 16)))
        other = Struct("Other_t", 8, (Member("raw", U32, 0), Member("ok", U8, 32)))
        outer = Struct(
            "Outer_t", 16, (Member("cell", Array(inner, (2,)), 0), Member("cell2", other, 64))
        )
        held = image(stored("S", Array(outer, (2, 3))))
        asked = [
            f"S[{row}][{column}].{part}.{member}"
            for row in range(2)
            for column in range(3)
            for part in ("cell2", "cell[0]", "cell[1]")
            for member in ("raw", "ok")
        ]
        assert judged(dictionary, held, *asked)[0] == [
            says(
                "S",
                differ("encoding", "member 'cell.raw'", "an unsigned integer", "a signed integer"),
                differ("size", "member 'cell2.raw'", "2 bytes (uint16)", "4 bytes (unsigned int)"),
            )
        ]

    def test_the_members_with_one_difference_are_named_together_and_each_of_them(
        self, tmp_path: Path
    ) -> None:
        """A ``typedef`` that changed under a structure is one difference of many members, and no
        member is only counted: each is one to mend. ``e`` has a difference of its own as well."""
        names = [*"abcdefg"]
        dictionary = described(
            declare("local", "S", typename="Wide_t"),
            tmp_path=tmp_path,
            **{
                "t.ddd.json": types(
                    struct_type("Wide_t", *(member_of(name, "uint16") for name in names))
                )
            },
        )
        held = Struct(
            "Wide_t",
            28,
            tuple(
                Member(name, S32 if name == "e" else U32, 32 * index)
                for index, name in enumerate(names)
            ),
        )
        said, _ = judged(dictionary, image(stored("S", held)), *(f"S.{name}" for name in names))
        assert said == [
            says(
                "S",
                differ(
                    "size",
                    "members 'a', 'b', 'c', 'd', 'f' and 'g'",
                    "2 bytes (uint16)",
                    "4 bytes (unsigned int)",
                ),
                differ("size", "member 'e'", "2 bytes (uint16)", "4 bytes (int)"),
                differ("encoding", "member 'e'", "an unsigned integer", "a signed integer"),
            )
        ]

    def test_a_member_with_two_differences_is_named_in_each(self, tmp_path: Path) -> None:
        names = ("a", "b", "c")
        dictionary = described(
            declare("local", "S", typename="Three_t"),
            tmp_path=tmp_path,
            **{
                "t.ddd.json": types(
                    struct_type("Three_t", *(member_of(name, "uint16") for name in names))
                )
            },
        )
        held = Struct(
            "Three_t",
            10,
            (
                Member("a", U32, 0),
                Member("b", Array(U32, (1,)), 32),
                Member("c", Array(U16, (1,)), 64),
            ),
        )
        said, _ = judged(dictionary, image(stored("S", held)), "S.a", "S.b", "S.c")
        assert said == [
            says(
                "S",
                differ("size", "members 'a' and 'b'", "2 bytes (uint16)", "4 bytes (unsigned int)"),
                differ("shape", "members 'b' and 'c'", "a scalar", "[1]"),
            )
        ]

    def test_members_held_alike_and_described_otherwise_have_two_differences(
        self, tmp_path: Path
    ) -> None:
        dictionary = described(
            declare("local", "S", typename="Two_t"),
            tmp_path=tmp_path,
            **{
                "t.ddd.json": types(
                    struct_type("Two_t", member_of("a", "uint16"), member_of("b", "uint8"))
                )
            },
        )
        held = Struct("Two_t", 8, (Member("a", U32, 0), Member("b", U32, 32)))
        said, _ = judged(dictionary, image(stored("S", held)), "S.a", "S.b")
        assert said == [
            says(
                "S",
                differ("size", "member 'a'", "2 bytes (uint16)", "4 bytes (unsigned int)"),
                differ("size", "member 'b'", "1 byte (uint8)", "4 bytes (unsigned int)"),
            )
        ]

    def test_an_element_the_image_does_not_have_is_no_part_of_it(self, tmp_path: Path) -> None:
        """``address-missing`` names it. The member is told by the elements that are there."""
        wide = Struct("Sample_t", 8, (Member("raw", U32, 0), Member("seen", Array(U8, (2,)), 32)))
        asked = [f"S[{index}].raw" for index in range(3)]
        placed = addresses_from_image(image(stored("S", Array(wide, (1,)))), asked)
        assert sorted(placed.reasons) == ["S[1].raw", "S[2].raw"]
        found = disagreements(self.dictionary(tmp_path, dimensions=[3]), placed)
        assert [entry.message for entry in found] == [
            says(
                "S",
                differs("shape", "[3]", "[1]"),
                differ("size", "member 'raw'", "2 bytes (uint16)", "4 bytes (unsigned int)"),
            )
        ]

    def test_the_members_come_in_the_order_of_their_paths_whatever_the_order_asked(
        self, tmp_path: Path
    ) -> None:
        wide = Struct("Sample_t", 8, (Member("raw", U32, 0), Member("seen", Array(U8, (4,)), 32)))
        said, _ = judged(self.dictionary(tmp_path), image(stored("S", wide)), "S.seen", "S.raw")
        assert [text.split("'")[1::2] for text in said] == [["S", "raw", "seen"]]


def bits_of(member: str) -> str:
    return (
        f"the a2l takes the bits of '{member}' from the image and its limits from the description, "
        "so a calibration tool reads it as the image holds it, against the description's limits"
    )


BITS = bits_of("f")
TODAY = (
    "the a2l is written from the description, so a calibration tool reads this variable as "
    "the image does not hold it"
)


class TestABitfieldMember:
    """``S`` of ``Flags_t`` holds a value ``raw`` and a bitfield ``f``: the field is held to the
    width its description states as well, and the note names it and says what the a2l then does."""

    def judged(
        self, tmp_path: Path, stated: dict[str, Any], held: CType, width: int | None, size: int
    ) -> tuple[list[str], list[tuple[str, ...]]]:
        flags = struct_type("Flags_t", member_of("raw", "uint8"), stated)
        dictionary = described(
            declare("local", "S", typename="Flags_t"),
            tmp_path=tmp_path,
            **{"t.ddd.json": types(flags)},
        )
        layout = Struct("Flags_t", 4, (Member("raw", U8, 0), Member("f", held, 8, width)))
        return judged(dictionary, image(stored("S", layout)), bitfields={"S.f": size})

    def test_a_bitfield_of_another_width_says_both(self, tmp_path: Path) -> None:
        said, notes = self.judged(tmp_path, bits_member("f", "uint8", 4), U8, 5, 1)
        assert said == [says("S", differ("width", "member 'f'", "4 bits", "5 bits"))]
        assert notes == [(BITS,)]

    def test_a_width_of_one_bit_is_spelled_in_the_singular(self, tmp_path: Path) -> None:
        said, _ = self.judged(tmp_path, bits_member("f", "uint8", 1), U8, 2, 1)
        assert said == [says("S", differ("width", "member 'f'", "1 bit", "2 bits"))]

    def test_a_bitfield_of_another_size_has_the_note_of_its_bits(self, tmp_path: Path) -> None:
        said, notes = self.judged(tmp_path, bits_member("f", "uint16", 4), U8, 4, 2)
        assert said == [
            says("S", differ("size", "member 'f'", "2 bytes (uint16)", "1 byte (unsigned char)"))
        ]
        assert notes == [(BITS,)]

    def test_a_bitfield_of_another_encoding_keeps_todays_note(self, tmp_path: Path) -> None:
        said, notes = self.judged(tmp_path, bits_member("f", "sint8", 4), U8, 4, 1)
        assert said == [
            says("S", differ("encoding", "member 'f'", "a signed integer", "an unsigned integer"))
        ]
        assert notes == [(TODAY,)]

    def test_and_so_does_one_whose_encoding_the_image_does_not_say(self, tmp_path: Path) -> None:
        """An enum that the unit only declares, ``enum E : unsigned char;``, is what a compiler
        writes as the type of such a bitfield, in C++ and in C23."""
        held = Unsupported(UNDEFINED_ENUM)
        said, notes = self.judged(tmp_path, bits_member("f", "uint8", 4), held, 5, 1)
        assert said == [
            says(
                "S",
                differ("type", "member 'f'", "uint8", f"{UNDEFINED_ENUM}, which is not a number"),
                differ("width", "member 'f'", "4 bits", "5 bits"),
            )
        ]
        assert notes == [(TODAY,)]

    def test_the_width_follows_the_size(self, tmp_path: Path) -> None:
        said, notes = self.judged(tmp_path, bits_member("f", "uint16", 4), U8, 5, 2)
        assert said == [
            says(
                "S",
                differ("size", "member 'f'", "2 bytes (uint16)", "1 byte (unsigned char)"),
                differ("width", "member 'f'", "4 bits", "5 bits"),
            )
        ]
        assert notes == [(BITS,)]

    def test_a_bool_bitfield_agrees_with_a_uint8_one(self, tmp_path: Path) -> None:
        said, notes = self.judged(tmp_path, bits_member("f", "uint8", 1), BOOL, 1, 1)
        assert (said, notes) == ([], [])

    def test_a_bool_bitfield_is_held_to_a_uint16_one(self, tmp_path: Path) -> None:
        said, notes = self.judged(tmp_path, bits_member("f", "uint16", 1), BOOL, 1, 2)
        assert said == [
            says(
                "S",
                differ("size", "member 'f'", "2 bytes (uint16)", "1 byte (_Bool)"),
                differ("encoding", "member 'f'", "an unsigned integer", "a boolean"),
            )
        ]
        assert notes == [(TODAY,)]

    def test_a_bool_value_member_is_still_held_to_a_uint8_one(self, tmp_path: Path) -> None:
        flags = struct_type("Flags_t", member_of("raw", "uint8"), member_of("f", "uint8"))
        dictionary = described(
            declare("local", "S", typename="Flags_t"),
            tmp_path=tmp_path,
            **{"t.ddd.json": types(flags)},
        )
        layout = Struct("Flags_t", 2, (Member("raw", U8, 0), Member("f", BOOL, 8)))
        said, notes = judged(dictionary, image(stored("S", layout)), "S.f")
        assert said == [
            says("S", differ("encoding", "member 'f'", "an unsigned integer", "a boolean"))
        ]
        assert notes == [(TODAY,)]


class TestWhatFollowsFromSeveralDifferences:
    """``Set`` is two structures of a value ``raw`` and two bitfields, ``f`` and ``g``. A finding
    says each consequence that one of its differences has, once: a calibration tool reads what the
    a2l takes from the description as the image does not hold it, and a bitfield that differs in
    nothing but its size or width as it does hold it. What follows from the qualifiers is said
    where nothing else differs, as it is of a variable without members."""

    BOTH = (
        "the a2l takes the bits of 'f' and 'g' from the image and their limits from the "
        "description, so a calibration tool reads them as the image holds them, against the "
        "description's limits"
    )
    COMPILED = (
        "the a2l carries no qualifier, so what differs is the code compiled from this "
        "definition, which treats the variable as the image holds it"
    )
    AT = "the image's debug information declares it at src/ddd_globals.c:12"

    @pytest.mark.parametrize(
        ("raw", "f", "g", "qualified", "extent", "notes"),
        [
            (U8, (U8, 3), (S8, 4), True, 2, ()),
            (U16, (U8, 2), (S8, 4), True, 2, (TODAY, BITS)),
            (U8, (U8, 2), (S8, 5), True, 2, (BOTH,)),
            (U8, (U16, 3), (S8, 5), True, 2, (BOTH,)),
            (U8, (U8, 2), (U8, 4), True, 2, (TODAY, BITS)),
            (U8, (U8, 2), (U8, 5), True, 2, (TODAY, BITS)),
            (U8, (U8, 2), (S8, 4), False, 2, (BITS,)),
            (U16, (U8, 3), (S8, 4), False, 2, (TODAY,)),
            (U8, (U8, 3), (U8, 4), False, 2, (TODAY,)),
            (U8, (U8, 2), (S8, 4), True, 3, (TODAY, BITS)),
            (U8, (U8, 3), (S8, 4), False, 3, (TODAY,)),
            (U8, (U8, 3), (S8, 4), False, 2, (COMPILED,)),
            (U16, (U8, 2), (S8, 5), False, 3, (TODAY, BOTH)),
        ],
        ids=[
            "nothing differs",
            "a value and a bitfield's width",
            "two bitfields' widths",
            "the size of one and the width of the other",
            "a width and the other's encoding",
            "a width and the other's width and encoding",
            "the qualifiers and a width",
            "the qualifiers and a value",
            "the qualifiers and a bitfield's encoding",
            "the shape and a width",
            "the shape and the qualifiers",
            "the qualifiers alone",
            "all of it",
        ],
    )
    def test_each_is_said_once(
        self,
        tmp_path: Path,
        raw: CType,
        f: tuple[CType, int],
        g: tuple[CType, int],
        qualified: bool,
        extent: int,
        notes: tuple[str, ...],
    ) -> None:
        members = (
            member_of("raw", "uint8"),
            bits_member("f", "uint8", 3),
            bits_member("g", "sint8", 4),
        )
        dictionary = described(
            declare("local", "Set", typename="Flags_t", dimensions=[2], volatile=True),
            tmp_path=tmp_path,
            **{"t.ddd.json": types(struct_type("Flags_t", *members))},
        )
        layout = Struct(
            "Flags_t",
            4,
            (Member("raw", raw, 0), Member("f", f[0], 16, f[1]), Member("g", g[0], 24, g[1])),
        )
        held = Array(layout, (extent,))
        variable = Variable(
            "Set",
            "u.c",
            volatile(held) if qualified else held,
            Declared("src/ddd_globals.c", 12),
            address=0x100,
            external=True,
        )
        said = judged(
            dictionary,
            image(variable),
            "Set[0].raw",
            "Set[1].raw",
            bitfields={f"Set[{index}].{name}": 1 for index in range(2) for name in ("f", "g")},
        )
        assert said[1] == ([(*notes, self.AT)] if notes else [])


class TestUnitsOfHandBuiltImages:
    """The same account where the image states fewer things than a linked one does."""

    def said(self, tmp_path: Path, *variables: Variable, sizes: dict[tuple[str, int], int]) -> str:
        dictionary = described(declare("local", "V", "uint16"), tmp_path=tmp_path)
        held = image(*variables)
        with_sizes = Image(
            held.path,
            held.byte_order,
            held.variables,
            held.sections,
            held.symbols,
            b"",
            held.objects,
            object_sizes=sizes,
        )
        (said,), _ = judged(dictionary, with_sizes, "V")
        return said

    def test_two_units_with_no_symbol_size_are_two_descriptions(self, tmp_path: Path) -> None:
        said = self.said(
            tmp_path,
            stored("V", U16, unit="a.c"),
            stored("V", U32, unit="b.c"),
            sizes={},
        )
        assert said == (
            "'V' at 0x100 is described by the image as 2 bytes by 'a.c' and as 4 bytes by "
            "'b.c': one name at one address is one variable, so the description is held to none "
            "of them"
        )

    def test_a_single_byte_is_one_byte_in_the_account_too(self, tmp_path: Path) -> None:
        said = self.said(
            tmp_path, stored("V", U8, unit="a.c"), stored("V", U16, unit="b.c"), sizes={}
        )
        assert "as 1 byte by 'a.c' and as 2 bytes by 'b.c'" in said

    def test_a_unit_whose_description_has_no_size_says_nothing_of_one(self, tmp_path: Path) -> None:
        said = self.said(
            tmp_path,
            stored("V", U32, unit="a.c"),
            stored("V", Unsupported("a union"), unit="b.c"),
            sizes={("V", 0x100): 8},
        )
        assert said == (
            "'V' at 0x100 is described by the image as 4 bytes by 'a.c' and as 8 bytes by the "
            "symbol table: one name at one address is one variable, so the description is held "
            "to none of them"
        )

    def test_two_types_of_one_size_are_two_descriptions_and_held_to_neither(
        self, tmp_path: Path
    ) -> None:
        """Declared as the first unit has it: it is not said to agree with that one, nor to
        disagree with the other."""
        dictionary = described(declare("local", "V", "uint32"), tmp_path=tmp_path)
        first = Variable("V", "a.c", U32, Declared("src/a.c", 7), address=0x100)
        said, notes = judged(dictionary, image(first, stored("V", F32, unit="b.c")), "V")
        assert said == [
            "'V' at 0x100 is described by the image as an unsigned integer of 4 bytes by 'a.c' "
            "and as a floating point number of 4 bytes by 'b.c': one name at one address is one "
            "variable, so the description is held to none of them"
        ]
        assert notes == [("the image's debug information declares it at src/a.c:7",)]

    @pytest.mark.parametrize(
        ("others", "theirs", "at"),
        [
            (
                (Member("flag", S16, 0), Member("value", U16, 16)),
                "'S.flag' as a signed integer",
                {"S.flag": 0x100, "S.value": 0x102},
            ),
            (
                (Member("value", U16, 0), Member("flag", U16, 16)),
                "'S.value' as an unsigned integer",
                {},
            ),
        ],
        ids=["its members placed", "none of them placed"],
    )
    def test_a_structure_of_two_types_is_said_once_and_its_members_not(
        self, tmp_path: Path, others: tuple[Member, ...], theirs: str, at: dict[str, int]
    ) -> None:
        """``value`` is no ``sint8`` in either. Two units that put a member at two places leave it
        without an address, and what they say of the variable is said all the same."""
        dictionary = described(
            declare("local", "S", typename="Sample_t"),
            tmp_path=tmp_path,
            **{
                "t.ddd.json": types(
                    struct_type(
                        "Sample_t", member_of("flag", "uint16"), member_of("value", "sint8")
                    )
                )
            },
        )
        first = Struct("Sample_t", 4, (Member("flag", U16, 0), Member("value", U16, 16)))
        second = Struct("Sample_t", 4, others)
        held = image(stored("S", first, unit="a.c"), stored("S", second, unit="b.c"))
        placed = addresses_from_image(held, ["S.flag", "S.value"])
        assert placed.addresses == at
        assert [found.message for found in disagreements(dictionary, placed)] == [
            "'S' at 0x100 is described by the image with 'S.flag' as an unsigned integer of 2 "
            f"bytes at byte 0 of its structure by 'a.c' and with {theirs} of 2 bytes at byte 0 "
            "of its structure by 'b.c': one name at one address is one variable, so the "
            "description is held to none of them"
        ]

    @pytest.mark.parametrize(
        ("ctype", "difference"),
        [
            (U32, ("size", "2 bytes (uint16)", "4 bytes (unsigned int)")),
            (
                Struct("Queue_s", 2, (Member("item", Unsupported(UNSIZED), 16),)),
                ("type", "uint16", "struct Queue_s, which is not a number"),
            ),
        ],
        ids=["whole", "but for the length of its last array"],
    )
    def test_a_variable_is_compared_by_the_unit_that_states_its_type(
        self, tmp_path: Path, ctype: CType, difference: tuple[str, str, str]
    ) -> None:
        """The first unit was built with ``-g1``: it names the variable, and gives it no type."""
        dictionary = described(declare("local", "V", "uint16"), tmp_path=tmp_path)
        held = image(stored("V", Unsupported("void"), unit="a.c"), stored("V", ctype, unit="b.c"))
        assert judged(dictionary, held, "V")[0] == [says("V", differs(*difference))]


UNITS = FIXTURES / "units-disagree.elf"


def run_generate(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, image_path: Path, *extra: str
) -> tuple[int, str]:
    """``ddd generate a2l`` of the address fixtures' project, or the one a test wrote, out of
    ``image_path``: the exit code and what it said."""
    project_file = tmp_path / "project" / "project.ddd.json"
    if not project_file.is_file():
        project_file = ADDRESS_PROJECT
    arguments = ["generate", "a2l", str(project_file), "-o", str(tmp_path / "gen")]
    code = main([*arguments, "--image", str(image_path), *extra])
    return code, capsys.readouterr().err


def write_project(tmp_path: Path, *declarations: dict[str, Any], **extra: Any) -> None:
    (tmp_path / "project").mkdir()
    files = {
        "project.ddd.json": project("P", "c.ddd.json"),
        "c.ddd.json": component("C", *declarations, **extra),
    }
    for name, content in files.items():
        (tmp_path / "project" / name).write_text(json.dumps(content), encoding="utf-8")


class TestUnitsThatDescribeOneVariableInTwoWays:
    """The ``--image`` half of the check of one name stated two ways, over ``units-disagree.elf``:
    two units stating one name at one address in two sizes, or in two types of one size, which the
    run says rather than compare against whichever unit came first."""

    def address(self, name: str) -> int:
        from ddd.elf import open_image

        (address,) = {
            variable.address for variable in open_image(UNITS).variables if variable.name == name
        }
        assert address is not None
        return address

    def test_each_name_the_units_disagree_on_is_said_once_and_held_to_no_description(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Declared as the first unit has it (``Disagree_Cal`` two bytes), as the second has it
        (``Disagree_Shared`` four elements, a weak definition of two bytes overridden by a strong
        one of four) and as neither does: each is said, and none is held to a unit."""
        write_project(
            tmp_path,
            declare("local", "Disagree_Cal", "uint16"),
            declare("local", "Disagree_Shared", "uint32", dimensions=[4]),
            declare("local", "Disagree_Weak", "uint32"),
        )
        code, said = run_generate(capsys, tmp_path, UNITS)
        assert code == EXIT_OK, said
        shown = re.findall(r"warning\[elf-mismatch\]: (.*)", said)
        tail = (
            ": one name at one address is one variable, so the description is held to none of them"
        )
        assert shown == [
            f"'Disagree_Cal' at {self.address('Disagree_Cal'):#x} is described by the image as 2 "
            f"bytes by 'disagree_a.c' and as 4 bytes by 'disagree_b.c' and the symbol table{tail}",
            f"'Disagree_Shared' at {self.address('Disagree_Shared'):#x} is described by the "
            f"image as 8 bytes by 'disagree_a.c' and as 16 bytes by 'disagree_b.c' and the "
            f"symbol table{tail}",
            f"'Disagree_Weak' at {self.address('Disagree_Weak'):#x} is described by the image "
            f"as 2 bytes by 'disagree_a.c' and as 4 bytes by 'disagree_b.c' and the symbol "
            f"table{tail}",
        ]
        assert "3 warnings" in said

    def test_two_types_of_one_size_are_said_as_two_sizes_are(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """An encoding, two members the other way round and a qualifier: each unit is quoted at
        the first place where the two differ. The two members have no address."""
        write_project(
            tmp_path,
            declare("local", "Disagree_Kind", "uint32"),
            declare("local", "Disagree_Order", typename="Disagree_Order_t"),
            declare("local", "Disagree_Access", "uint32", volatile=True),
            types=[
                struct_type(
                    "Disagree_Order_t", member_of("raw", "uint16"), member_of("age", "uint16")
                )
            ],
        )
        code, said = run_generate(capsys, tmp_path, UNITS)
        assert code == EXIT_OK, said
        shown = re.findall(r"warning\[elf-mismatch\]: (.*)", said)
        tail = (
            ": one name at one address is one variable, so the description is held to none of them"
        )
        integer = "an unsigned integer of 2 bytes at byte 0 of its structure"
        assert shown == [
            f"'Disagree_Access' at {self.address('Disagree_Access'):#x} is described by the image "
            f"as a volatile unsigned integer of 4 bytes by 'disagree_a.c' and as an unsigned "
            f"integer of 4 bytes by 'disagree_b.c'{tail}",
            f"'Disagree_Kind' at {self.address('Disagree_Kind'):#x} is described by the image as "
            f"an unsigned integer of 4 bytes by 'disagree_a.c' and as a floating point number of "
            f"4 bytes by 'disagree_b.c'{tail}",
            f"'Disagree_Order' at {self.address('Disagree_Order'):#x} is described by the image "
            f"with 'Disagree_Order.raw' as {integer} by 'disagree_a.c' and with "
            f"'Disagree_Order.age' as {integer} by 'disagree_b.c'{tail}",
        ]
        assert re.findall(r"warning\[address-missing\]: .*\n((?:    note: .*\n)*)", said) == [
            "".join(
                "    note: the units of the image do not agree on where "
                f"'Disagree_Order.{member}' lies in 'Disagree_Order': at byte {first} by "
                f"'disagree_a.c' and at byte {second} by 'disagree_b.c'\n"
                for member, first, second in (("age", 2, 0), ("raw", 0, 2))
            )
        ]
        assert "4 warnings" in said

    def test_what_the_a2l_takes_from_the_description_is_not_theirs_to_dispute(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """An enumerator of another value, an enum beside an integer, and one array of arrays
        spelt in two ways."""
        write_project(
            tmp_path,
            declare("local", "Disagree_Mode", "uint32"),
            declare("local", "Disagree_Number", "uint32"),
            declare("local", "Disagree_Spelt", "uint8", dimensions=[2, 3]),
        )
        code, said = run_generate(capsys, tmp_path, UNITS, "--strict")
        assert (code, "elf-mismatch" in said) == (EXIT_OK, False), said

    @pytest.mark.parametrize(("datatype", "said_of"), [("uint32", False), ("uint16", True)])
    def test_the_name_they_agree_on_is_compared_as_any_other(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], datatype: str, said_of: bool
    ) -> None:
        """``Disagree_Agreed`` is four bytes in both units: a uint32 agrees, a uint16 does not."""
        write_project(tmp_path, declare("local", "Disagree_Agreed", datatype))
        code, said = run_generate(capsys, tmp_path, UNITS)
        assert code == EXIT_OK
        mismatch = differs("size", "2 bytes (uint16)", "4 bytes (uint32_t)")
        assert (mismatch in said, "described by the image" in said) == (said_of, False)


def definition_line(variant: str, name: str) -> int:
    """The line of ``name``'s definition in the generated C a variant's images were built from."""
    lines = (ADDRESS_FIXTURES / variant / "ddd_globals.c").read_text(encoding="utf-8").splitlines()
    (line,) = [
        number
        for number, text in enumerate(lines, start=1)
        if re.search(rf"\b{name}\b(\[.*\])?( = .*)?;$", text)
    ]
    return line


QUALIFIERS = {
    "Enabled": "const",
    "Gain": "const volatile",
    "Inlet": "volatile",
    "Limit": "const",
    "Speed": "volatile",
    "Status": "volatile",
    "Table": "const",
    "Ticks": "volatile",
    "Tuning": "const volatile",
}
"""What the project's descriptions give a variable of the address fixtures that carries a
qualifier, as its kind and its ``volatile`` say; the other fourteen carry none."""

QUALIFIER_NOTE = (
    "    note: the a2l carries no qualifier, so what differs is the code compiled from this "
    "definition, which treats the variable as the image holds it\n"
)
NOTE = (
    "    note: the a2l is written from the description, so a calibration tool reads this "
    "variable as the image does not hold it\n"
)


class TestTheImagesOfTheAddressFixtures:
    """Five toolchains' images of the project: as DDD generated it, and twice as a build could
    have gone wrong."""

    @pytest.mark.parametrize("row", sorted(ADDRESS_ROWS))
    def test_the_project_as_it_was_generated_is_not_said_a_word_of(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], row: str
    ) -> None:
        """The agreeing control, strict: every placed variable and member, bitfields' units and
        two dimensions of structures among them."""
        code, said = run_generate(
            capsys, tmp_path, ADDRESS_FIXTURES / f"{row}.elf", "--strict", *BIAS_IGNORED
        )
        assert code == EXIT_OK, said
        assert "elf-mismatch" not in said

    def said(self, tmp_path: Path, row: str, image_path: Path, findings: str, warnings: int) -> str:
        """What the run says of a variant's image: its warnings, then the one finding of a
        position independent image where the row is one, the count, and the a2l it writes.
        ``findings`` is the image's own, which stand after the project's ``Tuning.bias`` as the
        images of the variants lie after the project in the sorted path; ``warnings`` counts them
        and that one."""
        shown = where_of(image_path)
        noted = LOAD_RELATIVE.format(shown) if row == "x86_64" else ""
        findings = bias_warning() + findings
        warnings += 1
        count = f"{warnings} warning{'s' if warnings != 1 else ''}"
        count += ", 1 info" if row == "x86_64" else ""
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        return f"{findings}{noted}{count}\nwrote       {a2l.as_posix()} (created)\n"

    @pytest.mark.parametrize("row", sorted(ADDRESS_ROWS))
    def test_a_template_leaving_out_the_qualifiers_of_the_kinds_is_said_for_each_variable(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], row: str
    ) -> None:
        image_path = ADDRESS_FIXTURES / "unqualified" / f"{row}.elf"
        code, said = run_generate(capsys, tmp_path, image_path)
        assert code == EXIT_OK, "a warning: the a2l is written, with the addresses it was asked"
        findings = "".join(
            f"{where_of(image_path)}: warning[elf-mismatch]: '{name}' is not held by the image as "
            f"its description states: as its qualifiers, the description states {stated} and the "
            f"image holds none\n{QUALIFIER_NOTE}"
            f"    note: the image's debug information declares it at "
            f"unqualified/ddd_globals.c:{definition_line('unqualified', name)}\n"
            for name, stated in QUALIFIERS.items()
        )
        assert said == self.said(tmp_path, row, image_path, findings, len(QUALIFIERS))

    @pytest.mark.parametrize("row", sorted(ADDRESS_ROWS))
    def test_a_uint32_defined_for_a_uint16_is_said_with_both_sizes(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], row: str
    ) -> None:
        image_path = ADDRESS_FIXTURES / "widened" / f"{row}.elf"
        code, said = run_generate(capsys, tmp_path, image_path)
        assert code == EXIT_OK
        finding = (
            f"{where_of(image_path)}: warning[elf-mismatch]: 'Speed' is not held by the image as "
            "its description states: as its size, the description states 2 bytes (uint16) and "
            f"the image holds 4 bytes (uint32_t)\n{NOTE}"
            f"    note: the image's debug information declares it at "
            f"widened/ddd_globals.c:{definition_line('widened', 'Speed')}\n"
        )
        assert said == self.said(tmp_path, row, image_path, finding, 1)

    @pytest.mark.parametrize("row", sorted(ADDRESS_ROWS))
    def test_a_structure_that_changed_is_one_warning_for_each_variable_of_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], row: str
    ) -> None:
        """Eleven elements are of ``Cell_t``: three of ``Cells``, two by three of ``Grid`` and the
        two ``cells`` of ``Inlet``. It is the description that changed here, in three members."""
        changed = {
            "raw": {"datatype": "uint32"},
            "bias": {"bits": 2},
            "v": {"datatype": "uint16"},
        }
        (tmp_path / "project").mkdir()
        for source in ADDRESS_PROJECT.parent.glob("*.ddd.json"):
            content = json.loads(source.read_text(encoding="utf-8"))
            for entry in content.get("types", []):
                if entry["name"] == "Cell_t":
                    for member in entry["members"]:
                        member.update(changed.get(member["name"], {}))
            (tmp_path / "project" / source.name).write_text(json.dumps(content), encoding="utf-8")
        image_path = ADDRESS_FIXTURES / f"{row}.elf"
        code, said = run_generate(capsys, tmp_path, image_path)
        assert code == EXIT_OK, said
        unsigned, signed = "an unsigned integer", "a signed integer"
        assert re.findall(r"^\S+ warning\[elf-mismatch\]: .*\n(?: +note: .*\n)*", said, re.M) == [
            f"{where_of(image_path)}: warning[elf-mismatch]: "
            + says(
                name,
                differ("width", f"member '{above}bias'", "2 bits", "3 bits"),
                differ("size", f"member '{above}raw'", "4 bytes (uint32)", "2 bytes (uint16_t)"),
                differ("encoding", f"member '{above}v'", unsigned, signed),
            )
            + f"\n{NOTE}    note: {bits_of(f'{above}bias')}\n"
            f"    note: the image's debug information declares it at "
            f"generated/ddd_globals.c:{definition_line('generated', name)}\n"
            for name, above in (("Cells", ""), ("Grid", ""), ("Inlet", "cells."))
        ]

    def test_a_strict_build_stops_at_it_and_writes_no_a2l(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        image_path = ADDRESS_FIXTURES / "widened" / "armv7m.elf"
        code, said = run_generate(capsys, tmp_path, image_path, "--strict", *BIAS_IGNORED)
        assert code == EXIT_FINDINGS
        assert "error[elf-mismatch]: 'Speed'" in said
        assert not (tmp_path / "gen" / "AddressFixture.a2l").exists()

    def test_the_finding_is_one_a_severity_override_may_state_or_silence(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        image_path = ADDRESS_FIXTURES / "widened" / "armv7m.elf"
        code, said = run_generate(
            capsys, tmp_path, image_path, "--strict", *BIAS_IGNORED, "-W", "elf-mismatch=ignore"
        )
        assert (code, said.startswith("wrote")) == (EXIT_OK, True)
        code, said = run_generate(capsys, tmp_path, image_path, "-W", "elf-mismatch=info")
        assert "info[elf-mismatch]: 'Speed'" in said

    def test_the_json_report_carries_the_check_and_its_notes(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        image_path = ADDRESS_FIXTURES / "widened" / "armv7m.elf"
        project_file = str(ADDRESS_PROJECT)
        output = str(tmp_path / "gen")
        arguments = ["generate", "a2l", project_file, "-o", output, "--image", str(image_path)]
        assert main([*arguments, "--format", "json"]) == EXIT_OK
        report = json.loads(capsys.readouterr().out)
        (found,) = [entry for entry in report["diagnostics"] if entry["check"] == "elf-mismatch"]
        assert found["severity"] == "warning"
        assert found["notes"][0]["message"].startswith("the a2l is written from the description")


CONSUMED = {
    "Enabled": "const",
    "Gain": "const volatile",
    "Inlet": "volatile",
    "Limit": "const",
    "Speed": "volatile",
    "Table": "const",
    "Tuning": "const volatile",
}
"""What the description says of each variable ``consumer.c`` reads, as its kind and ``volatile``
say; the finding's trigger is the ones that carry ``volatile``."""

GCC_ROWS = ["armv7m", "i686", "powerpc", "x86_64"]
"""The rows whose compiler states a unit's declaration of a variable another unit defines in its
debug information. clang's, on ``aarch64_be``, leaves it out, so what a consumer's header says
cannot be seen there."""


def declaration_line(variant: str, name: str) -> int:
    lines = (ADDRESS_FIXTURES / variant / "Engine.h").read_text(encoding="utf-8").splitlines()
    (line,) = [
        number
        for number, text in enumerate(lines, start=1)
        if re.match(rf"extern .*\b{name}\b(\[.*\])?;", text)
    ]
    return line


EXTERNS = FIXTURES / "externs-disagree.elf"

UNCOMPARED = (
    "the linker does not compare the two, so code compiled with that declaration uses the variable "
    "as what it is not"
)


class TestUnitsThatDeclareWhatAnotherDefines:
    """``externs-disagree.elf``: two units compiled with a header that is out of date for five of
    the ten variables it declares."""

    def test_each_line_of_the_header_that_is_out_of_date_is_said_once(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The description states what the definitions do, so that nothing else is said. The last
        three are declared by one unit in ways the reader does not take for theirs."""
        write_project(
            tmp_path,
            declare("local", "Extern_Gain", "uint32"),
            declare("local", "Extern_Row", "uint16", dimensions=[8]),
            declare("local", "Extern_Table", "uint16", dimensions=[8]),
            declare("local", "Extern_Grid", "sint16", dimensions=[2, 4]),
            declare("local", "Extern_Order", typename="Extern_Order_t"),
            declare("local", "Extern_Bound", "uint32"),
            declare("local", "Extern_Inner", "uint32"),
            declare("local", "Extern_Unread", "uint32"),
            types=[
                struct_type(
                    "Extern_Order_t", member_of("raw", "uint16"), member_of("age", "uint16")
                )
            ],
        )
        code, said = run_generate(capsys, tmp_path, EXTERNS)
        assert code == EXIT_OK, said
        units, defining = "'externs_a.c' and 'externs_b.c'", "'externs_def.c'"
        member = "with 'Extern_Order.age' as {} integer of 2 bytes at byte 2 of its structure"
        array = "as an array {} whose element is {}"
        assert re.findall(r"^\S+ warning\[elf-mismatch\]: .*\n(?: +note: .*\n)*", said, re.M) == [
            f"{where_of(EXTERNS)}: warning[elf-mismatch]: 'Extern_{name}' is declared {declared} "
            f"by {units}, and defined {defined} by {defining}\n"
            f"    note: {UNCOMPARED}\n"
            f"    note: the image's debug information declares it at externs.h:{line}\n"
            f"    note: the image's debug information defines it at externs_def.c:{there}\n"
            for name, declared, defined, line, there in (
                (
                    "Gain",
                    "as a floating point number of 4 bytes",
                    "as an unsigned integer of 4 bytes",
                    extern_line("Extern_Gain;"),
                    extern_line("Extern_Gain = 1;", "externs_def.c"),
                ),
                (
                    "Grid",
                    array.format("[][3]", "a signed integer of 2 bytes"),
                    array.format("[2][4]", "a signed integer of 2 bytes"),
                    extern_line("Extern_Grid[][3];"),
                    extern_line("Extern_Grid[2][4];", "externs_def.c"),
                ),
                (
                    "Order",
                    member.format("a signed"),
                    member.format("an unsigned"),
                    extern_line("Extern_Order;"),
                    extern_line("Extern_Order;", "externs_def.c"),
                ),
                (
                    "Row",
                    array.format("[4]", "an unsigned integer of 2 bytes"),
                    array.format("[8]", "an unsigned integer of 2 bytes"),
                    extern_line("Extern_Row[4];"),
                    extern_line("Extern_Row[8];", "externs_def.c"),
                ),
                (
                    "Table",
                    array.format("[]", "a floating point number of 4 bytes"),
                    array.format("[8]", "an unsigned integer of 2 bytes"),
                    extern_line("Extern_Table[];"),
                    extern_line("Extern_Table[8];", "externs_def.c"),
                ),
            )
        ]

    def test_a_line_that_two_units_spell_in_two_ways_is_shown_as_the_first_spells_it(
        self, tmp_path: Path
    ) -> None:
        dictionary = described(declare("local", "V", "uint16"), tmp_path=tmp_path)
        definition = stored("V", U16)
        declarations = tuple(
            Variable("V", unit, F32, Declared(path, 3, directory), None, DECLARED_ONLY, True)
            for unit, path, directory in (
                ("a.c", "../inc/old.h", "/build/a"),
                ("b.c", "../../inc/old.h", "/build/b/c"),
            )
        )
        _, notes = judged(dictionary, replace(image(definition), declarations=declarations), "V")
        assert notes == [
            (UNCOMPARED, "the image's debug information declares it at ../inc/old.h:3")
        ]

    def test_what_the_image_places_nowhere_is_left_out_of_the_notes(self, tmp_path: Path) -> None:
        """A unit without a line table names the variable, and no line of a source."""
        dictionary = described(declare("local", "V", "uint16"), tmp_path=tmp_path)
        definition = stored("V", U16)
        declaration = Variable("V", "c.c", F32, None, None, DECLARED_ONLY, True)
        _, notes = judged(dictionary, replace(image(definition), declarations=(declaration,)), "V")
        assert notes == [(UNCOMPARED,)]

    def test_one_that_c_takes_for_the_definition_s_passes_a_strict_run(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """An integer over an enum, a length left out and another name of the type."""
        write_project(
            tmp_path,
            declare("local", "Extern_Mode", "uint32"),
            declare("local", "Extern_Open", "uint16", dimensions=[8]),
            declare("local", "Extern_Spelt", "uint16"),
        )
        code, said = run_generate(capsys, tmp_path, EXTERNS, "--strict")
        assert (code, "elf-mismatch" in said) == (EXIT_OK, False), said

    def test_another_type_stops_a_strict_run(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_project(tmp_path, declare("local", "Extern_Gain", "uint32"))
        code, said = run_generate(capsys, tmp_path, EXTERNS, "--strict")
        assert (code, said.count("elf-mismatch")) == (EXIT_FINDINGS, 1), said
        assert not (tmp_path / "gen" / "P.a2l").exists()

    def test_the_qualifiers_a_line_leaves_out_or_adds_are_said_as_before(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Held to the description, and of each unit on its own."""
        write_project(
            tmp_path,
            declare("local", "Extern_Poll", "uint32", volatile=True),
            declare("local", "Extern_View", "uint32"),
        )
        code, said = run_generate(capsys, tmp_path, EXTERNS)
        assert code == EXIT_OK, said
        assert re.findall(r"warning\[elf-mismatch\]: (.*)", said) == [
            f"'{name}' is declared in '{unit}' otherwise than its description states: as its "
            f"qualifiers, the description states {stated} and the declaration holds {holds}"
            for name, stated, holds in (
                ("Extern_Poll", "volatile", "none"),
                ("Extern_View", "none", "const"),
            )
            for unit in ("externs_a.c", "externs_b.c")
        ]

    def test_a_module_that_keeps_its_names_is_not_held_to_the_application_s(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``module-localized.elf``: the module's ``Module_Dropped`` was a variable of its own, and
        its unit declares it as that was; what it declares of ``Module_Own`` is wrong."""
        write_project(
            tmp_path,
            declare("local", "Module_Dropped", "uint32"),
            declare("local", "Module_Own", "uint32"),
        )
        code, said = run_generate(capsys, tmp_path, FIXTURES / "module-localized.elf")
        assert code == EXIT_OK, said
        assert re.findall(r"warning\[elf-mismatch\]: (.*)", said) == [
            "'Module_Own' is declared as a floating point number of 4 bytes by 'module_use.c', "
            "and defined as an unsigned integer of 4 bytes by 'module_def.c'"
        ]


class TestAnotherVariableOfTheName:
    """``module-localized.elf``: the application's ``Module_Undescribed`` is in a unit built without
    ``-g``. The one that the debug information describes is a ``uint32_t`` of the module's own,
    whose symbol was made local before the link: held to a description of that type, it is all that
    is described."""

    IMAGE = FIXTURES / "module-localized.elf"
    NOTED = (
        "it reaches the a2l at address 0\n"
        "    note: the image's debug information describes only the 'Module_Undescribed' of "
        "'module_def.c', and not the global one, at 0x403004; the symbol table holds it, so the "
        "unit defining it was built without debug information (-g)\n"
    )

    def run(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path, *extra: str, **stated: Any
    ) -> tuple[int, str]:
        write_project(tmp_path, declare("local", "Module_Undescribed", "uint32", **stated))
        return run_generate(capsys, tmp_path, self.IMAGE, *extra)

    @pytest.mark.parametrize(
        "stated", [{}, {"condition": "defined(FEATURE)"}], ids=["always there", "conditional"]
    )
    def test_the_a2l_does_not_state_its_address(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], stated: dict[str, Any]
    ) -> None:
        """An object that states a condition is one the build holds, and is not left out."""
        code, said = self.run(capsys, tmp_path, **stated)
        assert code == EXIT_OK, said
        assert said.startswith(
            f"{where_of(self.IMAGE)}: warning[address-missing]: the image has no address for "
            f"'Module_Undescribed'; {self.NOTED}"
        )
        assert "1 warning," in said
        text = (tmp_path / "gen" / "P.a2l").read_text(encoding="utf-8")
        assert re.findall(r"MEASUREMENT (\w+)|ECU_ADDRESS (\w+)", text)[:2] == [
            ("Module_Undescribed", ""),
            ("", "0x00000000"),
        ]

    def test_it_stops_a_strict_run(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, said = self.run(capsys, tmp_path, "--strict")
        assert (code, said.count("error[address-missing]")) == (EXIT_FINDINGS, 1), said
        assert not (tmp_path / "gen" / "P.a2l").exists()


class TestTwoGlobalsOfAName:
    """``module-described.elf``: the same module, beside an application that is built with ``-g``
    throughout, so that the debug information describes two globals of each name."""

    IMAGE = FIXTURES / "module-described.elf"

    def run(
        self,
        capsys: pytest.CaptureFixture[str],
        tmp_path: Path,
        name: str,
        datatype: str,
        image_path: Path = IMAGE,
    ) -> tuple[int, str, list[str]]:
        """What a strict run says of a measurement of ``name``, and the addresses its a2l states;
        none where it writes none."""
        write_project(tmp_path, declare("local", name, datatype))
        code, said = run_generate(capsys, tmp_path, image_path, "--strict")
        a2l = tmp_path / "gen" / "P.a2l"
        text = a2l.read_text(encoding="utf-8") if a2l.is_file() else ""
        return code, said, re.findall(r"ECU_ADDRESS (\w+)", text)

    def test_building_the_unit_with_g_gives_the_object_its_address(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """What the note of module-localized.elf asks for."""
        code, said, stated = self.run(capsys, tmp_path, "Module_Undescribed", "float32")
        assert (code, stated) == (EXIT_OK, ["0x00403004"]), said

    def test_the_object_is_compared_with_the_application_s_variable(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The module's is a ``uint32_t``, and declared elsewhere."""
        code, said, stated = self.run(capsys, tmp_path, "Module_Undescribed", "uint32")
        assert (code, stated) == (EXIT_FINDINGS, [])
        assert said.startswith(
            f"{where_of(self.IMAGE)}: error[elf-mismatch]: 'Module_Undescribed' is not held by the "
            "image as its description states: as its encoding, the description states an unsigned "
            "integer and the image holds a floating point number\n"
        )
        line = extern_line("Module_Undescribed = 1;", "module_described.c")
        assert f"debug information declares it at module_described.c:{line}\n" in said

    def test_the_module_s_is_not_taken_for_one_that_the_linker_discarded(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Nothing in the application reads its ``Module_Own``, and the module's is of the type that
        is described here."""
        code, said, stated = self.run(capsys, tmp_path, "Module_Own", "uint32")
        assert (code, stated) == (EXIT_FINDINGS, [])
        assert said.startswith(
            f"{where_of(self.IMAGE)}: error[address-missing]: the image has no address for "
            "'Module_Own'; it reaches the a2l at address 0\n"
            "    note: more than one 'Module_Own' may be the program's, and the symbol table does "
            "not say which is: the one of 'module_def.c' at 0x403008 and the one of "
            "'module_described.c' without an address (the linker discarded its storage)\n"
        )

    def test_nor_for_a_hidden_one_that_was_built_without_g(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``module-hidden.elf``: lld made the application's local too. The type described here is
        the module's, so nothing else says that this address is not the application's."""
        image_path = FIXTURES / "module-hidden.elf"
        code, said, stated = self.run(capsys, tmp_path, "Module_Undescribed", "uint32", image_path)
        assert (code, stated) == (EXIT_FINDINGS, [])
        assert said.startswith(
            f"{where_of(image_path)}: error[address-missing]: the image has no address for "
            "'Module_Undescribed'; it reaches the a2l at address 0\n"
            "    note: more than one 'Module_Undescribed' may be the program's, and the symbol "
            "table does not say which is: the one of 'module_def.c' at 0x202268 and a hidden one "
            "at 0x202260 (which no unit describes)\n"
        )


def extern_line(text: str, source: str = "externs.h") -> int:
    """The line of ``source`` that ends in ``text``."""
    lines = (FIXTURES / "src" / source).read_text(encoding="utf-8").splitlines()
    (line,) = [number for number, held in enumerate(lines, start=1) if held.endswith(f" {text}")]
    return line


class TestAConsumersDeclaration:
    """The finding's own trigger: a component header whose ``extern`` leaves out the qualifiers of
    the kind, compiled into a unit that reads the variable (``tests/fixtures/addresses/
    consumer.c``). The definition is right; what a poll on ``Speed`` compiles to is decided by the
    declaration the consumer sees."""

    @pytest.mark.parametrize("row", GCC_ROWS)
    def test_a_header_leaving_out_the_qualifiers_is_said_for_each_variable_the_unit_reads(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], row: str
    ) -> None:
        image_path = ADDRESS_FIXTURES / "lostqualifier" / f"{row}.elf"
        code, said = run_generate(capsys, tmp_path, image_path)
        assert code == EXIT_OK
        findings = "".join(
            f"{where_of(image_path)}: warning[elf-mismatch]: '{name}' is declared in "
            f"'consumer.c' otherwise than its description states: as its qualifiers, the "
            f"description states {stated} and the declaration holds none\n"
            "    note: a unit that reads the variable through such a declaration is compiled "
            "without the qualifiers the description gives it\n"
            f"    note: the image's debug information declares it at "
            f"lostqualifier/Engine.h:{declaration_line('lostqualifier', name)}\n"
            for name, stated in CONSUMED.items()
        )
        count = f"{len(CONSUMED) + 1} warnings" + (", 1 info" if row == "x86_64" else "")
        noted = LOAD_RELATIVE.format(where_of(image_path)) if row == "x86_64" else ""
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        assert said == (
            f"{findings}{bias_warning()}{noted}{count}\nwrote       {a2l.as_posix()} (created)\n"
        )

    @pytest.mark.parametrize("row", GCC_ROWS)
    def test_a_header_that_adds_const_is_said_for_each_variable_it_adds_it_to(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], row: str
    ) -> None:
        """A header that declares an input ``const`` where its definition is not leaves the two
        declarations undefined, so the variables the unit reads that the kind leaves writable
        are named: a calibration already carries ``const``, so the header adds nothing there."""
        image_path = ADDRESS_FIXTURES / "constinputs" / f"{row}.elf"
        code, said = run_generate(capsys, tmp_path, image_path)
        assert code == EXIT_OK, said
        findings = "".join(
            f"{where_of(image_path)}: warning[elf-mismatch]: '{name}' is declared in "
            f"'consumer.c' otherwise than its description states: as its qualifiers, the "
            f"description states volatile and the declaration holds const volatile\n"
            "    note: a unit that reads the variable through such a declaration is compiled "
            "without the qualifiers the description gives it\n"
            f"    note: the image's debug information declares it at "
            f"constinputs/Engine.h:{declaration_line('constinputs', name)}\n"
            for name in ("Inlet", "Speed")
        )
        assert said.startswith(findings), said
        assert said.count("elf-mismatch") == 2
        assert bias_warning() in said
        assert "3 warnings" in said

    def test_the_clang_row_states_no_declaration_of_a_const_either(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        image_path = ADDRESS_FIXTURES / "constinputs" / "aarch64_be.elf"
        code, said = run_generate(capsys, tmp_path, image_path, "--strict", *BIAS_IGNORED)
        assert code == EXIT_OK, said
        assert "elf-mismatch" not in said

    def test_the_clang_row_states_no_declaration_so_it_is_silent(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        image_path = ADDRESS_FIXTURES / "lostqualifier" / "aarch64_be.elf"
        code, said = run_generate(capsys, tmp_path, image_path)
        assert (code, "elf-mismatch" in said) == (EXIT_OK, False)

    def declared(self, tmp_path: Path, stated: dict[str, Any], seen: CType) -> list[str]:
        """What is said of ``V`` defined as the description states and declared by ``c.c`` as
        ``seen``."""
        dictionary = described(declare("local", "V", "uint16", **stated), tmp_path=tmp_path)
        defined: CType = U16
        if stated.get("kind") == "parameter":
            defined = const(defined)
        if stated.get("volatile"):
            defined = volatile(defined)
        definition = stored("V", defined)
        declaration = Variable("V", "c.c", seen, None, None, DECLARED_ONLY, True)
        held = replace(image(definition), declarations=(declaration,))
        return judged(dictionary, held, "V")[0]

    @pytest.mark.parametrize(
        ("stated", "seen", "says_held"),
        [
            ({"volatile": True}, U16, "none"),
            ({"volatile": True}, const(U16), "const"),
            ({}, const(U16), "const"),
            ({"volatile": True}, const(volatile(UWORD)), "const volatile"),
            ({}, volatile(U16), "volatile"),
            ({"kind": "parameter"}, U16, "none"),
            ({"kind": "parameter"}, volatile(U16), "volatile"),
            ({"kind": "parameter", "volatile": True}, const(U16), "const"),
            ({}, atomic(volatile(U16)), "volatile"),
        ],
        ids=[
            "volatile lost",
            "volatile lost beside const added",
            "const added",
            "const added to volatile",
            "volatile added",
            "const lost",
            "const lost beside volatile added",
            "const volatile losing volatile",
            "volatile added inside _Atomic",
        ],
    )
    def test_every_difference_is_said(
        self, tmp_path: Path, stated: dict[str, Any], seen: CType, says_held: str
    ) -> None:
        wanted = (
            ("const " if stated.get("kind") == "parameter" else "")
            + ("volatile" if stated.get("volatile") else "")
        ).strip() or "none"
        assert self.declared(tmp_path, stated, seen) == [
            f"'V' is declared in 'c.c' otherwise than its description states: as its "
            f"qualifiers, the description states {wanted} and the declaration holds {says_held}"
        ]

    @pytest.mark.parametrize(
        ("stated", "seen"),
        [
            ({}, U16),
            ({"volatile": True}, volatile(U16)),
            ({"kind": "parameter"}, const(U16)),
            ({"volatile": True}, Unsupported("void")),
            ({"volatile": True}, volatile(atomic(U16))),
            ({"volatile": True}, atomic(volatile(U16))),
            ({"kind": "parameter", "volatile": True}, volatile(atomic(const(U16)))),
        ],
        ids=[
            "same",
            "volatile kept",
            "const kept",
            "untyped",
            "volatile kept around _Atomic",
            "volatile kept inside _Atomic",
            "one kept on either side of _Atomic",
        ],
    )
    def test_what_agrees_is_not_said(
        self, tmp_path: Path, stated: dict[str, Any], seen: CType
    ) -> None:
        """gcc states a qualifier on either side of ``_Atomic``, by what else the unit uses: beside
        a ``volatile uint16_t`` it takes that one, and makes it atomic."""
        assert self.declared(tmp_path, stated, seen) == []

    WRONG = (
        "'V' is declared as a floating point number of 4 bytes by 'c.c', and defined as an "
        "unsigned integer of 2 bytes by 'unit.c'"
    )

    def test_another_type_is_held_to_the_definition_s(self, tmp_path: Path) -> None:
        assert self.declared(tmp_path, {}, F32) == [self.WRONG]

    def test_the_qualifiers_beside_it_are_held_to_the_description_s(self, tmp_path: Path) -> None:
        """In a finding of their own, since the one is wrong without the other."""
        assert self.declared(tmp_path, {"volatile": True}, F32) == [
            self.WRONG,
            "'V' is declared in 'c.c' otherwise than its description states: as its qualifiers, "
            "the description states volatile and the declaration holds none",
        ]

    def test_a_definition_that_is_not_as_described_is_what_a_declaration_is_held_to(
        self, tmp_path: Path
    ) -> None:
        """The description says float, and so does the consumer: the definition is the odd one,
        which both findings name."""
        dictionary = described(declare("local", "V", "float32"), tmp_path=tmp_path)
        declaration = Variable("V", "c.c", F32, None, None, DECLARED_ONLY, True)
        held = replace(image(stored("V", U16)), declarations=(declaration,))
        said, _ = judged(dictionary, held, "V")
        assert said == [
            says(
                "V",
                differs("size", "4 bytes (float32)", "2 bytes (short unsigned int)"),
                differs("encoding", "a floating point number", "an unsigned integer"),
            ),
            self.WRONG,
        ]

    @pytest.mark.parametrize(
        ("datatype", "defined", "seen", "words"),
        [
            ("boolean", U8, BOOL, None),
            ("boolean", BOOL, U8, None),
            ("uint8", U8, BOOL, ("a boolean", "an unsigned integer")),
        ],
        ids=["AUTOSAR's boolean", "the generated c's", "a number"],
    )
    def test_the_description_tells_a_number_from_a_flag(
        self,
        tmp_path: Path,
        datatype: str,
        defined: CType,
        seen: CType,
        words: tuple[str, str] | None,
    ) -> None:
        dictionary = described(declare("local", "V", datatype), tmp_path=tmp_path)
        declaration = Variable("V", "c.c", seen, None, None, DECLARED_ONLY, True)
        held = replace(image(stored("V", defined)), declarations=(declaration,))
        assert judged(dictionary, held, "V")[0] == [
            f"'V' is declared as {declares} of 1 byte by 'c.c', and defined as {defines} of 1 byte "
            "by 'unit.c'"
            for declares, defines in ([] if words is None else [words])
        ]

    def test_and_of_a_structure_member_by_member(self, tmp_path: Path) -> None:
        """A ``uint8`` bitfield may be a flag, since the description refuses a ``boolean`` one, and
        of a member of an external type it says nothing."""
        dictionary = described(
            declare("local", "S", typename="Sample_t"),
            tmp_path=tmp_path,
            **{
                "t.ddd.json": types(
                    {"type": "external", "name": "Driver_t", "header": "driver.h"},
                    struct_type(
                        "Sample_t",
                        member_of("on", "boolean"),
                        bits_member("ready", "uint8", 1),
                        member_of("driver", typename="Driver_t"),
                        member_of("level", "uint8"),
                    ),
                )
            },
        )

        def layout(byte: CType, level: CType) -> Struct:
            driver = Struct("Driver_t", 1, (Member("up", byte, 0),))
            return Struct(
                "Sample_t",
                4,
                (
                    Member("on", byte, 0),
                    Member("ready", byte, 8, 1),
                    Member("driver", driver, 16),
                    Member("level", level, 24),
                ),
            )

        def said(level: CType) -> list[str]:
            seen = layout(BOOL, level)
            declaration = Variable("S", "c.c", seen, None, None, DECLARED_ONLY, True)
            held = replace(image(stored("S", layout(U8, U8))), declarations=(declaration,))
            return judged(dictionary, held, "S.on", "S.level")[0]

        assert said(U8) == []
        assert said(BOOL) == [
            "'S' is declared with 'S.level' as a boolean of 1 byte at byte 3 of its structure by "
            "'c.c', and defined with 'S.level' as an unsigned integer of 1 byte at byte 3 of its "
            "structure by 'unit.c'"
        ]

    def test_what_an_enum_lists_is_the_description_s_to_say(self, tmp_path: Path) -> None:
        dictionary = described(declare("local", "V", "uint16"), tmp_path=tmp_path)
        older = replace(ENUM_U16, enumerators=(("OFF", 0),))
        declaration = Variable("V", "c.c", older, None, None, DECLARED_ONLY, True)
        held = replace(image(stored("V", ENUM_U16)), declarations=(declaration,))
        assert judged(dictionary, held, "V")[0] == []

    @pytest.mark.parametrize("seen", [U16, F32])
    def test_a_variable_the_units_disagree_on_is_not_held_through_its_declarations(
        self, tmp_path: Path, seen: CType
    ) -> None:
        dictionary = described(declare("local", "V", "uint16", volatile=True), tmp_path=tmp_path)
        declaration = Variable("V", "c.c", seen, None, None, DECLARED_ONLY, True)
        held = replace(
            image(stored("V", U16, unit="a.c"), stored("V", U32, unit="b.c")),
            declarations=(declaration,),
        )
        said, _ = judged(dictionary, held, "V")
        assert len(said) == 1
        assert "described by the image" in said[0]

    def test_a_structured_variable_is_held_through_its_declarations_as_well(
        self, tmp_path: Path
    ) -> None:
        sample = struct_type("Sample_t", member_of("raw", "uint16"))
        dictionary = described(
            declare("local", "S", typename="Sample_t", volatile=True),
            tmp_path=tmp_path,
            **{"t.ddd.json": types(sample)},
        )
        struct = Struct("Sample_t", 2, (Member("raw", U16, 0),))
        declaration = Variable("S", "c.c", struct, None, None, DECLARED_ONLY, True)
        held = replace(image(stored("S", volatile(struct))), declarations=(declaration,))
        said, _ = judged(dictionary, held, "S.raw")
        assert said == [
            "'S' is declared in 'c.c' otherwise than its description states: as its "
            "qualifiers, the description states volatile and the declaration holds none"
        ]


LOAD_RELATIVE = (
    "{}: info[image-load-relative]: the image is position independent, so the addresses the "
    "a2l states are offsets from where it loads\n"
    "    note: a project that adds its load base when it reads the a2l is right, and one that "
    "does not finds every address wrong\n"
)


def where_of(image_path: Path) -> str:
    from ddd.diagnostics import where

    return where(image_path).render(Path.cwd())
