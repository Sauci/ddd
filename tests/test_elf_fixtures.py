"""The committed ELF fixtures are the ones their committed sources build, as far as a test can
tell without a compiler, and they span what they are there to span.

The images are built in Docker (``docker compose run --rm elf-fixtures``) and committed, so
the suite runs where Docker cannot. What the suite cannot do is rebuild them; what it can do is
notice that what they were built from has changed since, which is what the hashes are for.
"""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path

import pytest
from build_elf_fixtures import (
    COMPANION,
    COMPANION_ROW,
    EXAMPLE,
    EXAMPLE_ROW,
    NEGATIVES,
    OUTPUT,
    ROWS,
    STRIPPED_ROW,
    hashed,
)
from elftools.dwarf.dwarf_expr import DWARFExprParser
from elftools.elf.elffile import ELFFile

from conftest import placement
from ddd.elf import ElfReadError, open_image

MANIFEST = json.loads((OUTPUT / "manifest.json").read_text(encoding="utf-8"))
TRAITS = {
    "byte_order",
    "char_unsigned",
    "sizeof_long",
    "sizeof_long_double",
    "pointer_size",
    "sizeof_enum",
    "uint64_alignment",
    "alignment_attribute",
}
FACTS = {"elf_type", "machine", "dwarf_versions", "unit_types", "debug_sections", "compressed"}


def test_the_images_are_built_from_what_is_committed() -> None:
    assert MANIFEST["hashes"] == hashed(), (
        "tests/fixtures/elf/ was built from other sources than the ones committed: rebuild it "
        "with 'docker compose run --rm elf-fixtures' and commit what it writes"
    )


def test_every_row_is_built_and_described() -> None:
    assert sorted(MANIFEST["rows"]) == sorted(row.name for row in ROWS)
    for row in ROWS:
        assert (OUTPUT / f"{row.name}.elf").is_file()


@pytest.mark.parametrize("row", sorted(MANIFEST["rows"]))
def test_every_row_states_the_traits_the_tests_read(row: str) -> None:
    assert set(MANIFEST["rows"][row]["traits"]) == TRAITS


@pytest.mark.parametrize(
    ("kind", "name"),
    [
        *(("rows", row) for row in sorted(MANIFEST["rows"])),
        *(("negatives", negative) for negative in sorted(MANIFEST["negatives"])),
    ],
)
def test_every_image_states_what_readelf_says_of_it(kind: str, name: str) -> None:
    assert set(MANIFEST[kind][name]["image"]) == FACTS


def test_the_matrix_spans_both_byte_orders_both_widths_and_both_compilers() -> None:
    rows = MANIFEST["rows"].values()
    assert {row["traits"]["byte_order"] for row in rows} == {"little", "big"}
    assert {row["traits"]["pointer_size"] for row in rows} == {4, 8}
    assert any("clang" in row["compiler"] for row in rows)
    assert any("gcc" in row["compiler"] for row in rows)


def test_the_matrix_spans_dwarf_2_to_5_compressed_sections_and_both_kinds_of_linked_image() -> None:
    images = [row["image"] for row in MANIFEST["rows"].values()]
    assert set().union(*(image["dwarf_versions"] for image in images)) == {2, 3, 4, 5}
    assert {image["compressed"] for image in images} == {True, False}
    assert {image["elf_type"] for image in images} == {"EXEC", "DYN"}


def test_the_example_image_is_the_row_it_copies() -> None:
    assert EXAMPLE.read_bytes() == (OUTPUT / f"{EXAMPLE_ROW}.elf").read_bytes()


def test_the_negative_inputs_are_there() -> None:
    assert (OUTPUT / "stripped.elf").is_file()
    assert (OUTPUT / "main.o").is_file()
    assert STRIPPED_ROW in MANIFEST["rows"]
    assert sorted(MANIFEST["negatives"]) == sorted(negative.name for negative in NEGATIVES)
    for negative in NEGATIVES:
        assert (OUTPUT / f"{negative.name}.elf").is_file()


def test_each_negative_input_carries_what_it_is_named_for() -> None:
    """Type units in a .debug_types section at DWARF 4 and as units of .debug_info at DWARF 5,
    gcc's link-time optimisation, and a variable the linker discarded: readelf's symbol table
    holds the variable it kept and not the other."""
    negatives = MANIFEST["negatives"]
    assert ".debug_types" in negatives["type-units-dwarf4"]["image"]["debug_sections"]
    assert "DW_UT_type" in negatives["type-units-dwarf5"]["image"]["unit_types"]
    assert "-flto" in negatives["gcc-lto"]["flags"]
    assert [record["name"] for record in negatives["gc-sections"]["variables"]] == ["Cal_Kept"]
    for linked in ("gold-gc-sections", "bfd-gc-sections"):
        assert "-Wl,--gc-sections" in negatives[linked]["flags"]
        assert "-fdata-sections" not in negatives[linked]["flags"]
        assert [record["name"] for record in negatives[linked]["variables"]] == [
            "Gold_Kept",
            "Gold_Static",
        ]
    assert "DW_UT_skeleton" in negatives["split-dwarf"]["image"]["unit_types"]
    assert negatives["split-dwarf-4"]["image"]["dwarf_versions"] == [4]
    assert "-gsplit-dwarf" in negatives["split-dwarf-4"]["flags"]
    assert "-g1" in negatives["debug-level-1"]["flags"]
    assert negatives["gold-gc-sections"]["linker"].startswith("GNU gold")
    assert negatives["bfd-gc-sections"]["linker"].startswith("GNU ld")


def entries(image: str) -> list[tuple[str, str, list[str], str]]:
    """The variables at the top of the units of an image, as ``(unit, name, the operations of its
    location, the form its type is named by)``, read with pyelftools and not with DDD's reader."""
    found = []
    with (OUTPUT / f"{image}.elf").open("rb") as stream:
        for unit in ELFFile(stream).get_dwarf_info().iter_CUs():
            top = unit.get_top_DIE()
            parser = DWARFExprParser(unit.structs)
            for entry in top.iter_children():
                if entry.tag != "DW_TAG_variable" or "DW_AT_name" not in entry.attributes:
                    continue
                location = entry.attributes.get("DW_AT_location")
                operations = parser.parse_expr(location.value) if location is not None else []
                found.append(
                    (
                        top.attributes["DW_AT_name"].value.decode(),
                        entry.attributes["DW_AT_name"].value.decode(),
                        [operation.op_name for operation in operations],
                        entry.attributes["DW_AT_type"].form,
                    )
                )
    return found


def bindings(image: str) -> dict[str, tuple[str, str]]:
    """The binding and the visibility of every object symbol of an image, by its name."""
    with (OUTPUT / f"{image}.elf").open("rb") as stream:
        symbols = ELFFile(stream).get_section_by_name(".symtab")
        assert symbols is not None
        return {
            symbol.name: (symbol["st_info"]["bind"], symbol["st_other"]["visibility"])
            for symbol in symbols.iter_symbols()
            if symbol["st_info"]["type"] == "STT_OBJECT"
        }


def test_clang_puts_the_variables_of_a_function_into_one_block() -> None:
    """What clang-merged.elf is there for: a location that is a block's address and an offset."""
    locations = {name: operations for _, name, operations, _ in entries("clang-merged")}
    assert locations["Merged_Speed"] == ["DW_OP_addrx"]
    in_a_block = [name for name, found in locations.items() if "DW_OP_plus_uconst" in found]
    assert sorted(in_a_block) == [
        "Merged_Cell",
        "Merged_Current",
        "Merged_Curve",
        "Merged_Gone",
        "Merged_Torque",
        "Merged_Trace",
    ]
    held = {record["name"] for record in MANIFEST["negatives"]["clang-merged"]["variables"]}
    assert held.isdisjoint({"Merged_Lost", "Merged_Gone"})


def test_clang_leaves_a_type_in_another_unit_and_renames_what_it_moves() -> None:
    """What clang-lto.elf and the thin images are there for."""
    found = {
        (unit, name): (operations, form) for unit, name, operations, form in entries("clang-lto")
    }
    assert found["clang_lto_b.c", "Lto_Count"][1] == "DW_FORM_ref_addr"
    assert found["clang_lto_a.c", "Lto_Shared"][0] == ["DW_OP_addrx", "DW_OP_piece"]
    assert found["clang_lto_a.c", "Lto_Replaced"][0] == []
    assert found["clang_lto_b.c", "Lto_Replaced"][0] == ["DW_OP_addrx"]
    assert {"Lto_Count", "Lto_Count.3", "Lto_Box.0"} <= set(bindings("clang-lto"))


@pytest.mark.parametrize(
    ("image", "binding"), [("clang-thin", "STB_GLOBAL"), ("clang-thin-no-locals", "STB_LOCAL")]
)
def test_a_static_thin_link_time_optimisation_moved_is_hidden(image: str, binding: str) -> None:
    """GNU ld leaves its symbol global and lld makes it local, where ``-Wl,-x`` spares it."""
    held = bindings(image)
    renamed = {name.split(".llvm.")[0]: held[name] for name in held if ".llvm." in name}
    assert renamed == dict.fromkeys(("Lto_Count", "Lto_Only"), (binding, "STV_HIDDEN"))
    assert ("Lto_Apart" in held) == (image == "clang-thin")


def test_two_units_are_compiled_with_a_header_that_is_out_of_date() -> None:
    """What externs-disagree.elf is there for: gcc states at the top of each what it declares and
    uses, neither ``Extern_Unread``, which nothing reads, nor ``Extern_Inner``, which a function
    declares."""
    declared: dict[str, list[str]] = {}
    for unit, name, operations, _ in entries("externs-disagree"):
        if not operations:
            declared.setdefault(unit, []).append(name)
    source = (OUTPUT / "src" / "externs.h").read_text(encoding="utf-8")
    header = re.findall(r"^extern .*?(\w+)(?:\[\d*\])*;$", source, re.MULTILINE)
    assert len(header) == 10
    assert declared == {"externs_a.c": [*header, "Extern_Bound"], "externs_b.c": header}


def each_symbol(image: str) -> list[tuple[str, str, str]]:
    """The binding and the visibility of every object symbol of an image with its name, which two
    may have."""
    with (OUTPUT / f"{image}.elf").open("rb") as stream:
        symbols = ELFFile(stream).get_section_by_name(".symtab")
        assert symbols is not None
        return sorted(
            (symbol.name, symbol["st_info"]["bind"], symbol["st_other"]["visibility"])
            for symbol in symbols.iter_symbols()
            if symbol["st_info"]["type"] == "STT_OBJECT"
        )


def test_the_variables_of_a_module_were_made_local_before_it_was_linked() -> None:
    """What module-localized.elf is there for: the application has two of the module's names too,
    one in a unit built without ``-g``, and one that the linker discarded of the module's."""
    assert each_symbol("module-localized") == [
        ("Module_Dropped", "STB_GLOBAL", "STV_DEFAULT"),
        ("Module_Own", "STB_LOCAL", "STV_DEFAULT"),
        ("Module_Undescribed", "STB_GLOBAL", "STV_DEFAULT"),
        ("Module_Undescribed", "STB_LOCAL", "STV_DEFAULT"),
    ]
    found = entries("module-localized")
    assert [(unit, name) for unit, name, operations, _ in found if operations] == [
        ("module_app.c", "Module_Dropped"),
        ("module_def.c", "Module_Undescribed"),
        ("module_def.c", "Module_Dropped"),
        ("module_def.c", "Module_Own"),
    ]
    assert [(unit, name) for unit, name, operations, _ in found if not operations] == [
        ("module_app.c", "Module_Undescribed"),
        ("module_use.c", "Module_Undescribed"),
        ("module_use.c", "Module_Dropped"),
        ("module_use.c", "Module_Own"),
    ]


def test_the_application_beside_a_module_of_the_same_names_is_described_as_well() -> None:
    """What module-described.elf is there for: the debug information has two globals of each name,
    and the symbol table one, which is the application's; or none, of the one that nothing in the
    application reads."""
    assert each_symbol("module-described") == [
        ("Module_Dropped", "STB_GLOBAL", "STV_DEFAULT"),
        ("Module_Own", "STB_LOCAL", "STV_DEFAULT"),
        ("Module_Undescribed", "STB_GLOBAL", "STV_DEFAULT"),
        ("Module_Undescribed", "STB_LOCAL", "STV_DEFAULT"),
    ]
    found = entries("module-described")
    assert [(unit, name) for unit, name, operations, _ in found if operations] == [
        (unit, name)
        for unit in ("module_described.c", "module_def.c")
        for name in ("Module_Undescribed", "Module_Dropped", "Module_Own")
    ]


def test_the_application_beside_a_module_of_the_same_names_hides_its_own() -> None:
    """What module-hidden.elf is there for: lld made the application's variables local, and what is
    left of their having been global is that their symbols are hidden."""
    assert each_symbol("module-hidden") == [
        ("Module_Alone", "STB_LOCAL", "STV_HIDDEN"),
        ("Module_Dropped", "STB_LOCAL", "STV_HIDDEN"),
        ("Module_Own", "STB_LOCAL", "STV_DEFAULT"),
        ("Module_Undescribed", "STB_LOCAL", "STV_DEFAULT"),
        ("Module_Undescribed", "STB_LOCAL", "STV_HIDDEN"),
    ]
    found = entries("module-hidden")
    assert [(unit, name) for unit, name, operations, _ in found if operations] == [
        ("module_hidden.c", "Module_Dropped"),
        ("module_hidden.c", "Module_Alone"),
        ("module_def.c", "Module_Undescribed"),
        ("module_def.c", "Module_Dropped"),
        ("module_def.c", "Module_Own"),
    ]


LINKERS = (
    (re.compile(r"^GNU ld .* (\d+\.\d+)$"), "GNU ld"),
    (re.compile(r"^GNU gold \(GNU Binutils for Debian (\d+\.\d+)\)"), "gold"),
    (re.compile(r"LLD (\d+)\."), "lld"),
)
"""What a linker says of itself on its first line, and how SPEC names it with its version."""


def named(said: str) -> str:
    for pattern, name in LINKERS:
        found = pattern.search(said)
        if found is not None:
            return f"{name} {found[1]}"
    raise AssertionError(said)


def test_spec_names_the_linkers_the_fixtures_are_linked_by() -> None:
    """The sentence of section 6 naming the linkers holds each one the manifest records, with its
    version, and no other."""
    linked = {
        *(row["linker"] for row in MANIFEST["rows"].values()),
        *(negative["linker"] for negative in MANIFEST["negatives"].values()),
    }
    spec = (OUTPUT.parents[2] / "SPEC.md").read_text(encoding="utf-8")
    match = re.search(r"The linkers this is tested with are (.+?),\s+the ones", spec, re.S)
    assert match is not None
    stated = re.split(r", | and ", " ".join(match[1].split()))
    assert sorted(stated) == sorted({named(said) for said in linked})


def test_spec_says_what_each_linker_leaves_of_a_discarded_unit() -> None:
    """Gold keeps the unit's debug information at offsets, and GNU ld drops it, as the two
    fixtures of the same sources show."""
    spec = " ".join((OUTPUT.parents[2] / "SPEC.md").read_text(encoding="utf-8").split())
    assert (
        "gold keeps the debug information of the unit and leaves each variable at its offset in "
        "the section it dropped; GNU ld drops it, and the reader holds no variable of that name"
    ) in spec


def test_the_debug_only_companion_is_the_row_it_was_split_from() -> None:
    assert (OUTPUT / COMPANION).is_file()
    assert COMPANION_ROW in MANIFEST["rows"]
    assert MANIFEST["companions"][COMPANION] == {
        "from": COMPANION_ROW,
        "command": "objcopy --only-keep-debug",
        "sections": {
            ".bss": "NOBITS",
            ".data": "NOBITS",
            ".rodata": "NOBITS",
            ".text": "NOBITS",
        },
    }


@pytest.mark.parametrize("row", sorted(MANIFEST["rows"]))
def test_a_const_volatile_object_lies_where_the_plain_const_one_of_its_size_does(row: str) -> None:
    """``Cal_Tunable`` is ``const volatile`` and ``Cal_Gain`` is ``const``, both small: they lie
    in the same section on every row, ``.rodata`` and not writable on every row but ``powerpc``,
    where both are in ``.sdata``, which is. The larger ``Cal_Table`` is in ``.rodata`` on all."""
    image = OUTPUT / f"{row}.elf"
    small = (".sdata", True) if row == "powerpc" else (".rodata", False)
    assert placement(image, "Cal_Tunable") == small
    assert placement(image, "Cal_Gain") == small
    assert placement(image, "Cal_Table") == (".rodata", False)


def object_symbols(image: Path) -> set[str] | None:
    """The names of the object symbols of an image's symbol table, read with pyelftools and not
    with DDD's reader; None for an image that has no symbol table."""
    with image.open("rb") as stream:
        symbols = ELFFile(stream).get_section_by_name(".symtab")
        if symbols is None:
            return None
        return {
            symbol.name
            for symbol in symbols.iter_symbols()
            if symbol["st_info"]["type"] == "STT_OBJECT"
        }


def unnamed_by_symbol(image: Path, names: set[str]) -> list[str]:
    """The external variables of ``image`` that the debug information puts at an address and the
    symbol table holds no object symbol of the same name for. A variable the reader gives no
    address - thread-local, or one the linker discarded - is a reason of its own and not here."""
    return sorted(
        variable.name
        for variable in open_image(image).variables
        if variable.external and variable.address is not None and variable.name not in names
    )


# The external variables without a symbol of their own name (SPEC section 6): what gold leaves of
# the units a link discards under --gc-sections, each variable at its offset in the section it
# dropped; what clang's link-time optimisation makes of a structure of one member, whose symbol is
# its name, a dot and a number; and, linked with -Wl,-x as well, the variables no other unit reads,
# which the optimisation makes local.
WITHOUT_A_SYMBOL_OF_ITS_NAME = {
    "gold-gc-sections": ["First_Unused", "Second_Unused"],
    "clang-lto": ["Lto_Box"],
    "clang-thin": ["Lto_Box"],
    "clang-thin-no-locals": ["Lto_Box", "Lto_First"],
}

# A C++ image names its variables as C++ does, and the symbol table spells them mangled.
NOT_C = {"cplusplus"}


def readable(image: Path) -> bool:
    """Whether DDD reads the image at all: the ones it refuses, gcc's link-time optimisation and
    the like, are negative inputs of the reader's own tests and place no variable."""
    try:
        open_image(image)
    except ElfReadError:
        return False
    return True


def fixture_images() -> list[Path]:
    return sorted(
        image
        for image in OUTPUT.parent.glob("*/*.elf")
        if image.stem not in NOT_C and object_symbols(image) is not None and readable(image)
    )


def test_none_of_the_toolchains_the_fixtures_are_built_with_prefixes_c_symbols() -> None:
    """The clause of SPEC section 6 beside the linkers: in every fixture image each external
    variable the debug information places has an object symbol under the very name it gives,
    with no underscore before it. The exceptions are named: the variables the reader gives no
    address, thread-local ones and the ones a linker discarded, and the ones above."""
    images = fixture_images()
    assert len(images) > 20
    checked = 0
    for image in images:
        names = object_symbols(image)
        assert names is not None
        without = WITHOUT_A_SYMBOL_OF_ITS_NAME.get(image.stem, [])
        assert unnamed_by_symbol(image, names) == without, image.name
        checked += sum(
            variable.external and variable.address is not None
            for variable in open_image(image).variables
        )
    assert checked > 500


def test_the_run_sees_an_image_whose_symbol_table_prefixes_one_symbol(tmp_path: Path) -> None:
    image = OUTPUT / "x86_64.elf"
    data = bytearray(image.read_bytes())
    with image.open("rb") as stream:
        elf = ELFFile(stream)
        symbols = elf.get_section_by_name(".symtab")
        assert symbols is not None
        strings = elf.get_section(symbols["sh_link"])
        (symbol,) = symbols.get_symbol_by_name("Aligned_Var")
        index = next(
            at for at, each in enumerate(symbols.iter_symbols()) if each.name == "Aligned_Var"
        )
        entry = symbols["sh_offset"] + index * symbols["sh_entsize"]
        at = strings["sh_offset"] + symbol["st_name"]
    data[at - 1] = ord("_")
    struct.pack_into("<I", data, entry, symbol["st_name"] - 1)
    prefixed = tmp_path / "prefixed.elf"
    prefixed.write_bytes(bytes(data))
    names = object_symbols(prefixed)
    assert names is not None
    assert "_Aligned_Var" in names
    # The byte before the name ended the string ahead of it, which now runs into the new name.
    assert unnamed_by_symbol(prefixed, names) == ["Aligned_Var", "Cal_Declared_First"]
    whole = object_symbols(image)
    assert whole is not None
    assert unnamed_by_symbol(image, whole) == []
