"""The shared spelling of a pointer: what ``ddd.lsp.ranges`` and ``ddd.editing`` both read."""

from __future__ import annotations

import sys

import pytest

from ddd import editing, pointers
from ddd.pointers import parent_pointer, segments

LONGEST_INDEX = "9" * len(str(sys.maxsize))
"""An index of as many digits as one of a list can need: no list holds more than ``sys.maxsize``
elements."""


class TestSegments:
    @pytest.mark.parametrize(
        ("pointer", "parts"),
        [
            ("a.b[2].c", ["a", "b", 2, "c"]),
            ("[0]", [0]),
            ("", []),
            (f"a[{LONGEST_INDEX}]", ["a", int(LONGEST_INDEX)]),
        ],
    )
    def test_a_pointer_is_taken_apart_into_its_keys_and_indices(self, pointer, parts):
        assert segments(pointer) == parts

    @pytest.mark.parametrize(
        "run", [f"{LONGEST_INDEX}9", "1" * 4301], ids=["one digit more", "more than int() reads"]
    )
    def test_a_bracketed_run_longer_than_any_index_is_text(self, run):
        """17:M2. Read as an index, a run of more than 4,300 digits went to ``int()``, which
        refuses it with advice to raise python's limit, and the reader of the pointer - the
        graph of ``ddd gui``, the editor's value at a place - ended there."""
        assert segments(f"x[{run}].y") == ["x", run, "y"]


class TestTheBoundOfAnIndex:
    """17:M2. One bound, which the edit engine read an index by before the grammar did."""

    def test_it_is_as_many_digits_as_an_index_of_a_list_can_need(self):
        assert len(str(sys.maxsize)) == pointers.INDEX_DIGITS

    def test_the_edit_engine_reads_an_index_by_the_same_bound(self):
        assert editing._INDEX_DIGITS == pointers.INDEX_DIGITS


class TestParentPointer:
    @pytest.mark.parametrize(
        ("pointer", "parents"),
        [
            ("a.b[2].c", ["a.b[2]", "a.b", "a", ""]),
            ("[0]", [""]),
            ("", [""]),
        ],
    )
    def test_a_pointer_walks_up_to_the_top_of_the_file(self, pointer, parents):
        walked = []
        current = pointer
        for _ in parents:
            current = parent_pointer(current)
            walked.append(current)
        assert walked == parents
