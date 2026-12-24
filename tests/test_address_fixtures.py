"""The committed address fixtures are built from what DDD generates today, as far as a test can
tell without a compiler, and they span what they are there to span.

The images are built in Docker (``docker compose run --rm address-fixtures``) out of C that DDD
generated on the host (``python docker/build_address_fixtures.py --generate``), and all of it is
committed, so the suite runs where Docker cannot. Two things can leave the images stale, and each
has its tests: DDD can come to generate other C, or to carry other symbols, for the project, which
a fresh generation here notices; and what the images were built from can change after they were,
which the hashes notice.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from build_address_fixtures import (
    CONSUMED,
    GENERATED,
    MANIFEST,
    ORACLE,
    OUTPUT,
    ROWS,
    SYMBOLS,
    VARIANTS,
    generate_c,
    generate_variant,
    hashed,
    listed,
    oracle_source,
    root_of,
)

from conftest import placement
from ddd import cli

FIXTURES = json.loads(MANIFEST.read_text(encoding="utf-8"))
LISTED = json.loads(SYMBOLS.read_text(encoding="utf-8"))
ROW_NAMES = [row.name for row in ROWS]


def test_the_images_are_built_from_what_is_committed() -> None:
    assert FIXTURES["hashes"] == hashed(), (
        "tests/fixtures/addresses/ was built from other sources than the ones committed: rebuild "
        "it with 'docker compose run --rm address-fixtures' and commit what it writes"
    )


def test_the_committed_c_is_what_ddd_generates_for_the_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every file, the output directory's manifest included, generated as the DDD that
    ``symbols.json`` records generated it. The banner names the DDD that wrote a file, and a
    release changes that line in every file - nothing a compiler reads - and the digest of every
    file the manifest records, which is of the bytes, banner and all."""
    monkeypatch.setattr(cli, "GENERATOR", LISTED["generator"])
    generate_c(tmp_path)
    fresh = {path.name: path.read_text(encoding="utf-8") for path in tmp_path.iterdir()}
    committed = {path.name: path.read_text(encoding="utf-8") for path in GENERATED.iterdir()}
    assert fresh == committed, (
        "DDD no longer generates what tests/fixtures/addresses/generated/ holds: rewrite it with "
        "'python docker/build_address_fixtures.py --generate', then rebuild the images"
    )


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_committed_c_of_a_variant_is_what_ddd_generates_with_the_one_change(
    tmp_path: Path, variant: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The templates of ``unqualified`` and the project of ``widened`` are made out of the
    repository's own by one edit each, so that this holds them to today's: a change of the
    shipped templates that moved a line the edit stands on fails the build of the variant.
    Generated as the DDD that ``symbols.json`` records, as the project's own C is."""
    monkeypatch.setattr(cli, "GENERATOR", LISTED["generator"])
    generate_variant(variant, tmp_path)
    fresh = {path.name: path.read_text(encoding="utf-8") for path in tmp_path.iterdir()}
    committed = {
        path.name: path.read_text(encoding="utf-8")
        for path in (OUTPUT / variant).iterdir()
        if path.suffix != ".elf"
    }
    assert fresh == committed, (
        f"DDD no longer generates what tests/fixtures/addresses/{variant}/ holds: rewrite it with "
        "'python docker/build_address_fixtures.py --generate', then rebuild the images"
    )


def test_a_variant_differs_from_the_generated_c_in_what_it_is_there_to_differ_in() -> None:
    """``unqualified`` has no ``const`` and no ``volatile`` in a line of C that defines or
    declares a variable, and ``widened`` changes the type of ``Speed`` and nothing else."""
    generated = (GENERATED / "ddd_globals.c").read_text(encoding="utf-8").splitlines()
    plain = (OUTPUT / "unqualified" / "ddd_globals.c").read_text(encoding="utf-8").splitlines()
    wide = (OUTPUT / "widened" / "ddd_globals.c").read_text(encoding="utf-8").splitlines()
    assert [line.replace("const ", "").replace("volatile ", "") for line in generated] == plain
    changed = [(a, b) for a, b in zip(generated, wide, strict=True) if a != b]
    assert changed == [
        ("DDD_RETAIN volatile uint16_t Speed;", "DDD_RETAIN volatile uint32_t Speed;")
    ]


@pytest.mark.parametrize("variant", CONSUMED)
def test_a_consumed_variant_differs_from_the_generated_c_in_the_component_header_alone(
    variant: str,
) -> None:
    """The definitions are the project's own: what differs is the ``extern`` of the header the
    consumer reads the variables through."""
    for name in ("ddd_globals.c", "ddd_globals.h", "ddd_types.h"):
        assert (OUTPUT / variant / name).read_bytes() == (GENERATED / name).read_bytes()
    assert (OUTPUT / variant / "Engine.h").read_bytes() != (GENERATED / "Engine.h").read_bytes()
    assert OUTPUT.joinpath("consumer.c").is_file()


def test_the_symbols_are_what_the_a2l_carries(monkeypatch: pytest.MonkeyPatch) -> None:
    """As the DDD that ``symbols.json`` records: a release changes its version and nothing the
    a2l carries."""
    monkeypatch.setattr(cli, "GENERATOR", LISTED["generator"])
    assert listed() == LISTED, (
        "DDD no longer carries the symbols tests/fixtures/addresses/symbols.json lists: rewrite it "
        "with 'python docker/build_address_fixtures.py --generate', then rebuild the images"
    )


def test_the_oracle_is_written_from_the_symbols() -> None:
    assert ORACLE.read_text(encoding="utf-8") == oracle_source(
        LISTED["addressed"], LISTED["bitfields"]
    ), (
        "tests/fixtures/addresses/oracle.c is not the oracle of symbols.json: rewrite it with "
        "'python docker/build_address_fixtures.py --generate', then rebuild the images"
    )


def test_the_parameters_signed_bitfield_is_the_one_the_a2l_does_not_carry() -> None:
    """``Tuning.bias`` is a signed bitfield of a parameter, which a CHARACTERISTIC cannot
    sign-extend: every other bitfield of the project is carried."""
    assert sorted(set(LISTED["bitfields"]) - set(LISTED["carried_bitfields"])) == ["Tuning.bias"]


def test_every_row_is_built_and_described() -> None:
    assert list(FIXTURES["rows"]) == ROW_NAMES
    for row in ROW_NAMES:
        assert (OUTPUT / f"{row}.elf").is_file()
        for variant in VARIANTS:
            assert (OUTPUT / variant / f"{row}.elf").is_file()


def test_the_rows_span_both_byte_orders_both_widths_and_both_compilers() -> None:
    rows = FIXTURES["rows"].values()
    assert {row["byte_order"] for row in rows} == {"little", "big"}
    assert {row["pointer_size"] for row in rows} == {4, 8}
    assert any("clang" in row["compiler"] for row in rows)
    assert any("gcc" in row["compiler"] for row in rows)


def test_the_rows_lay_the_project_out_in_more_than_one_way() -> None:
    """``i686`` aligns a ``uint64_t`` to 4 where the other rows align it to 8, so ``Mixed.last``
    is at 12 there and at 16 elsewhere. Rows that all agreed could not tell an offset read out of
    the image from one predicted by a single target's rules."""
    layouts = {tuple(sorted(row["offsets"].items())) for row in FIXTURES["rows"].values()}
    assert len(layouts) > 1


@pytest.mark.parametrize("row", ROW_NAMES)
def test_every_carried_symbol_has_an_address_on_every_row(row: str) -> None:
    assert sorted(FIXTURES["rows"][row]["offsets"]) == LISTED["addressed"]
    assert sorted(FIXTURES["rows"][row]["addresses"]) == LISTED["addressed"]


@pytest.mark.parametrize("row", ROW_NAMES)
def test_every_bitfield_is_read_back_with_as_many_bits_set_as_its_width(row: str) -> None:
    """The compiler's own constant for each bitfield: its variable with that one field set to
    all ones, so that the bits set are the field's, however the row lays it out."""
    bitfields = FIXTURES["rows"][row]["bitfields"]
    assert sorted(bitfields) == sorted(LISTED["bitfields"])
    for path, read in bitfields.items():
        ones = int.from_bytes(bytes.fromhex(read["ones"]), "little")
        assert ones.bit_count() == LISTED["bitfields"][path]["bits"], path


@pytest.mark.parametrize("row", ROW_NAMES)
def test_a_bitfields_variable_is_where_its_value_members_say(row: str) -> None:
    """Two oracles, one address: ``nm``'s address of a variable is what the offsets oracle's
    value members are added to, and what the mask oracle's bitfields are read from."""
    fixtures = FIXTURES["rows"][row]
    for path, read in fixtures["bitfields"].items():
        for member, address in fixtures["addresses"].items():
            if root_of(member) == root_of(path):
                assert read["variable"] == address - fixtures["offsets"][member], (path, member)


@pytest.mark.parametrize("row", ROW_NAMES)
def test_the_two_dimensional_array_of_structures_is_laid_out_row_major(row: str) -> None:
    """``Grid[i][j]`` is element ``i * 3 + j`` of the six: ``Grid[1][0]`` is three elements on
    from ``Grid[0][0]``, where a column-major layout would put it one on."""
    offsets = FIXTURES["rows"][row]["offsets"]
    size = offsets["Grid[0][1].raw"] - offsets["Grid[0][0].raw"]
    for i in range(2):
        for j in range(3):
            for member in ("raw", "v"):
                start = offsets[f"Grid[0][0].{member}"]
                assert offsets[f"Grid[{i}][{j}].{member}"] == start + (i * 3 + j) * size


SMALL_DATA = {"powerpc": ".sdata"}
"""The one row whose toolchain keeps a small object in a section of its own, writable, whatever
the object's qualifiers: where a ``const`` one lies as well as a ``const volatile`` one."""


@pytest.mark.parametrize("row", ROW_NAMES)
def test_a_const_volatile_object_lies_in_read_only_data_where_the_row_has_any_for_its_size(
    row: str,
) -> None:
    """``volatile`` does not move a calibration value to RAM on any row: ``Gain`` and ``Tuning``,
    ``const volatile``, lie in ``.rodata``, which is not writable, on every row but ``powerpc``,
    whose small ``Gain`` lies in the small data section ``.sdata`` - with the plain ``const``
    ``Enabled``, ``Limit`` and ``Table``, which are as small - and whose larger ``Tuning`` lies
    in ``.rodata``."""
    image = OUTPUT / f"{row}.elf"
    small = SMALL_DATA.get(row)
    expected = {"Gain": (small or ".rodata", small is not None), "Tuning": (".rodata", False)}
    assert {name: placement(image, name) for name in expected} == expected
    for plain in ("Enabled", "Limit", "Table"):
        assert placement(image, plain) == (small or ".rodata", small is not None)
