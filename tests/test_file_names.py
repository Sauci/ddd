"""The names a file is not created under: each rule, and the sentence it says."""

from __future__ import annotations

from pathlib import Path

import pytest

from ddd import file_names
from ddd.file_names import (
    CREATED_NAME_MAX,
    NAME_MAX,
    STAGING_EXTRA,
    staged_name,
    uncreatable,
)

KEPT_OUT = "which Windows keeps out of a file's name"


@pytest.mark.parametrize("character", list('<>:"/\\|?*'))
def test_a_character_windows_keeps_out_of_a_name_is_refused(character: str) -> None:
    """On every system, as a page's path is: a project is checked out on more than one, and on
    Windows the staged write of such a name failed, answered ``500``, where a colon named a
    stream of another file instead."""
    assert uncreatable(f"a{character}b.ddd.json") == f"its name holds '{character}', {KEPT_OUT}"


@pytest.mark.parametrize("code", range(0x20))
def test_a_control_character_is_refused_by_its_code_point(code: int) -> None:
    """Named by its code point, U+0000 to U+001F, never written into the sentence as itself."""
    assert uncreatable(f"a{chr(code)}b.ddd.json") == (
        f"its name holds the control character U+{code:04X}, {KEPT_OUT}"
    )


def test_the_first_character_kept_out_is_the_one_named() -> None:
    assert uncreatable("a?b\x01c<d.ddd.json") == f"its name holds '?', {KEPT_OUT}"


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("units.ddd.json.", "its name ends in a dot, which Windows drops from a file's name"),
        ("units.ddd.json ", "its name ends in a space, which Windows drops from a file's name"),
        ("..", "its name ends in a dot, which Windows drops from a file's name"),
    ],
    ids=["a-dot", "a-space", "dots-alone"],
)
def test_a_name_ending_in_what_windows_drops_is_refused(name: str, said: str) -> None:
    """Windows drops a dot or a space a name ends in, and would create the file under another
    name than the one the includes give it."""
    assert uncreatable(name) == said


@pytest.mark.parametrize(
    "name",
    [
        "units.ddd.json",
        "a b.ddd.json",
        ".hidden.ddd.json",
        "a..b.ddd.json",
        "\u00e9t\u00e9.ddd.json",
        "a\x7fb.ddd.json",
        "a\u00a0b.ddd.json",
    ],
    ids=[
        "plain",
        "a-space-inside",
        "a-leading-dot",
        "two-dots-inside",
        "letters-beyond-ascii",
        "delete-which-is-no-c0-control",
        "a-no-break-space-inside",
    ],
)
def test_any_other_name_can_be_created(name: str) -> None:
    assert uncreatable(name) is None


def test_a_device_is_named_before_a_character_kept_out() -> None:
    """A name both a device's and holding such a character is refused as the device: the
    graver of the two, and the sentence the page already shows for one."""
    assert uncreatable("con.a<b") == (
        "Windows reads its name as the device CON, which it would open instead of a file"
    )


def test_a_stage_is_named_by_one_function() -> None:
    """The edit engine builds the name of every stage with it, and the room a stage takes is
    measured from what it builds rather than stated again beside it."""
    assert staged_name("a.ddd.json", "0a1b2c3d") == "a.ddd.json.0a1b2c3d.ddd-staging"


def test_the_room_a_stage_takes_is_what_the_function_adds_to_a_name() -> None:
    assert STAGING_EXTRA == len(staged_name("", "0" * 8)) == 21
    assert CREATED_NAME_MAX == NAME_MAX - STAGING_EXTRA


def test_the_stage_of_the_longest_name_created_is_the_longest_a_file_system_takes() -> None:
    assert len(staged_name("n" * CREATED_NAME_MAX, "0" * 8)) == NAME_MAX


def test_a_name_is_created_up_to_the_longest_its_stage_leaves_room_for() -> None:
    """The stage of a name of :data:`CREATED_NAME_MAX` bytes is the 255 a file system takes: the
    name, a dot, eight hexadecimal digits of the write's own and ``.ddd-staging``, 21 bytes
    more."""
    assert CREATED_NAME_MAX == 255 - 21
    assert uncreatable("n" * CREATED_NAME_MAX) is None
    assert uncreatable("n" * (CREATED_NAME_MAX + 1)) == (
        "its name is 235 bytes long, and a name is at most 234 - the file is staged under the "
        "name, a dot, 8 hexadecimal digits of its own and '.ddd-staging' first, and ext4 takes a "
        "name of at most 255 bytes, NTFS one of at most 255 UTF-16 units, which 255 bytes never "
        "exceed"
    )


def test_the_module_says_what_was_measured_of_a_device_s_name() -> None:
    """Windows 11 makes a plain file of a device's name followed by an extension, where an older
    Windows opens the device; the bare name was not measured, and the module says nothing of it
    beyond that, nor that no file can be created under a name "on any system"."""
    text = " ".join(Path(file_names.__file__).read_text(encoding="utf-8").split())
    assert "followed by an extension" in text
    assert "``NUL.h``, ``CON.a2l``" in text
    assert "is a plain file there, where an older Windows opens the device" in text
    assert "which no run measured" in text
    assert "on any system" not in text
    assert "Windows 11 makes a plain file of it" not in text
