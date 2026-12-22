"""The shared spelling of a pointer: what ``ddd.ranges`` and ``ddd.editing`` both read."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

from ddd import pointers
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
        """A bracketed run longer than any index is text: read as an index, a run of more than 4,300
        digits would go to ``int()``, which refuses it with advice to raise python's limit, and the
        reader of the pointer - the graph of ``ddd gui``, the editor's value at a place - would end
        there."""
        assert segments(f"x[{run}].y") == ["x", run, "y"]


class TestTheBoundOfAnIndex:
    """One bound, which the edit engine reads an index by ahead of the grammar."""

    def test_it_is_as_many_digits_as_an_index_of_a_list_can_need(self):
        assert len(str(sys.maxsize)) == pointers.INDEX_DIGITS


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


SOURCE = Path(__file__).resolve().parents[1] / "src" / "ddd"

EXEMPT = {
    ("models/objects.py", "A2L_PATH_PATTERN"): "the path a leaf's a2l display name is written as, "
    "``V[1].J.b``, not a pointer",
    ("addresses.py", "_STEP"): "a step of an access path into an image, not a pointer of a "
    "description",
}
"""The patterns outside ``ddd.pointers`` that spell bracketed indices without reading a
description's pointer, by module and name, and why."""

POINTER_SHAPE = re.compile(
    "|".join(
        [
            r"\\\[(?:\\d|\[0-9\]|\(|\[1-9\])",  # an index in brackets
            r"(?:types|constants|sections|rasters|units|includes|members|interface|definition)\\\[",
            r"\\\.(?:typename|definition|section|raster|unit|interface|members|dimensions|includes)\b",
            r"\^component|component\\\.",
            r"\[\[\]",  # a bracket in a character class
        ]
    )
)
"""How a regular expression over a pointer reads in its text: a bracketed index, a key that holds
entries or is spelled beneath one, the ``component.`` prefix, or a bracket in a class."""


def _spellings() -> list[tuple[str, str | None, int]]:
    """Every string of ``src/ddd`` outside ``pointers.py`` - text or bytes, or the literal parts of
    an f-string - that reads like a pattern over a pointer: its module, the name it is assigned
    to at the top of the module, and its line. A docstring is no pattern."""
    found = []
    for path in sorted(SOURCE.rglob("*.py")):
        relative = path.relative_to(SOURCE).as_posix()
        if relative == "pointers.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstrings = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
        for statement in tree.body:
            name = None
            if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
                name = statement.target.id
            elif isinstance(statement, ast.Assign) and isinstance(statement.targets[0], ast.Name):
                name = statement.targets[0].id
            for node in ast.walk(statement):
                if id(node) in docstrings:
                    continue
                text = None
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    text = node.value
                elif isinstance(node, ast.Constant) and isinstance(node.value, bytes):
                    text = node.value.decode("latin-1")
                elif isinstance(node, ast.JoinedStr):
                    text = "".join(
                        part.value
                        for part in node.values
                        if isinstance(part, ast.Constant) and isinstance(part.value, str)
                    )
                if text is not None and POINTER_SHAPE.search(text):
                    found.append((relative, name, node.lineno))
    return found


class TestOneOwnerOfTheGrammar:
    def test_no_module_but_pointers_spells_a_pattern_over_a_pointer(self):
        outside = [
            f"{relative}:{line} ({name})"
            for relative, name, line in _spellings()
            if (relative, name) not in EXEMPT
        ]
        assert outside == []

    def test_each_pattern_left_out_still_spells_one(self):
        """The list above goes stale if a pattern on it stops spelling indices."""
        spelt = {(relative, name) for relative, name, _ in _spellings()}
        assert set(EXEMPT) <= spelt

    def test_the_reading_sees_the_spellings_it_is_meant_to(self):
        """Each of the ways a pattern over a pointer may be written, as the walk reads it."""
        for text in (
            r"^component\.interface\[\d+\]",
            r"rasters\[",
            r"units\[",
            r"project\.includes\[",
            r"\.typename$",
            r"\.definition\.section$",
            r"^component\.interface",
            r"(?:\[[0-9]+\])+",
            r"[[]",
        ):
            assert POINTER_SHAPE.search(text), text
        assert not POINTER_SHAPE.search(r"[\r\n]")


MAX = str(sys.maxsize)
POINTERS = [
    "component.interface[0]",
    "component.interface[12]",
    "component.interface[0].definition",
    "component.interface[0].definition.name",
    "component.interface[0].definition.axis",
    "component.interface[0].definition.input",
    "component.interface[0].definition.conversion.name",
    "component.interface[0].definition.dimensions[1]",
    "component.interface[0].definition.size",
    "component.interface[0].definition.typename",
    "component.interface[0].definition.unit",
    "component.interface[0].definition.section",
    "component.interface[12].definition.section",
    "x.component.interface[1].definition.size",
    "component.interface[0].definition.sections",
    "a.types[5]",
    "component.interface[0].definition.section.extra",
    "types[2].members[1].dimensions[0].more",
    "component.interface[3].definition.raster.more",
    "x.project.includes[7]",
    "component.interface[0].definition.size.tail",
    "x.component.raster",
    "component.raster.tail",
    "x.component.interface[2]",
    "component.types[2].members[1].dimensions[0].tail",
    "x.types[1].members[0].dimensions[3]",
    "component.interface[1].definition.dimensions[0].tail",
    "x.component.interface[4].definition.section",
    "x.component.interface[5].definition.raster",
    "component.interface[0].definition.raster",
    "component.interface[0].definition.init",
    "component.interface[0].definition.init[3]",
    "component.interface[0].definition.initial",
    "component.interface[0].condition",
    "component.interface[0].scope",
    "component.interface[x]",
    "component.interface[]",
    "component.interface",
    "component.raster",
    "component.types[2]",
    "component.types[2].name",
    "component.types[2].unit",
    "component.types[2].members[1].typename",
    "component.types[2].members[1].dimensions[0]",
    "component.types[2].members[1].unit",
    "component.types[x]",
    "types[2]",
    "types[2].name",
    "types[2].unit",
    "types[2].members[1].typename",
    "types[2].members[1].dimensions[0]",
    "types[2].members[1].unit",
    "types[",
    "component.constants[3]",
    "component.constants[3].name",
    "constants[3].name",
    "constants[3]",
    "constants[",
    "sections[0]",
    "sections[0].section",
    "sections[0].access",
    "component.sections[0]",
    "rasters[1]",
    "rasters[1].raster",
    "rasters[1].cycle",
    "units[4]",
    "units[4].unit",
    "units[4].name",
    "project.includes[0]",
    "project.includes[7]",
    "project.includes[07]",
    "project.includes[007]",
    "project.includes[7].path",
    "project.includes[٣]",
    f"project.includes[{MAX}]",
    f"project.includes[{MAX}9]",
    "project.includes[x]",
    "[0]",
    "[2][3]",
    "[02]",
    "a[1]",
    "a[1][2]",
    f"a[{MAX}]",
    f"a[{MAX}9]",
    "x[٣]",
    "",
]
"""Pointers and what is not one, spelled the ways the grammars tell apart: the component's own
entries and a file's, a key beside one a pattern names, a leading zero, a digit of another script,
an index at the bound and past it."""

OLD = {
    "WITHIN_DECLARATION": [
        r"^component\.interface\[\d+\]",
        r"^component\.interface\[\d+\]",
        r"component\.interface\[(\d+)\]",
    ],
    "WITHIN_TYPE": [r"^(?:component\.)?types\[\d+\]", r"^(?:component\.)?types\[\d+\]"],
    "PLACEMENT_KEY": [
        r"^component\.interface\[\d+\]\.definition\.section$",
        r"^component\.interface\[\d+\]\.definition\.section$",
        r"^(component\.interface\[\d+\]\.definition)\.section$",
    ],
    "DECLARATION_SHAPE": [
        r"^(component\.interface\[\d+\]\.definition)\.(?:dimensions\[\d+\]|size)$"
    ],
    "MEMBER_SHAPE": [r"^((?:component\.)?types\[\d+\])\.(members\[\d+\])\.dimensions\[\d+\]$"],
    "DIMENSION_KEY": [
        r"^(?:component\.interface\[\d+\]\.definition\.(?:dimensions\[\d+\]|size)"
        r"|(?:component\.)?types\[\d+\]\.members\[\d+\]\.dimensions\[\d+\])$"
    ],
    "RASTER_DEFINITION": [r"^(component\.interface\[\d+\]\.definition)\.raster$"],
    "RASTER_KEY": [r"^(?:component\.raster|component\.interface\[\d+\]\.definition\.raster)$"],
    "BRACKETED_INDEX": [rf"\[(\d{{1,{len(MAX)}}})\]"],
    "LONG_INDEX": [rf"\[\d{{{len(MAX) + 1},}}\]"],
    "CANONICAL_INCLUDE_ENTRY": [rf"project\.includes\[(0|[1-9][0-9]{{0,{len(MAX) - 1}}})\]"],
    "QUERY_ELEMENTS": [r"(?:\[(?:0|[1-9][0-9]{0,8})\])+"],
}
"""Each pattern of ``ddd.pointers`` that stands in for a pattern spelled more than once, or that
now composes what was spelled out, with the spellings it replaced. Each must match the same
strings, from the same place, as every one of them: ``search`` is compared unless the spelling it
replaced is unanchored and the pattern anchors, because a call that asks an unanchored spelling
with ``match`` anchors it there."""


class TestAMergeMatchesWhatEveryOneOfItsSpellingsMatched:
    @pytest.mark.parametrize("name", sorted(OLD))
    def test_the_same_pointers_are_matched(self, name):
        new = getattr(pointers, name)
        for old in OLD[name]:
            old_pattern = re.compile(old)
            hows = ["match", "fullmatch"]
            if old.startswith("^") or not new.pattern.startswith("^"):
                hows.append("search")
            for pointer in POINTERS:
                for how in hows:
                    mine = getattr(new, how)(pointer)
                    theirs = getattr(old_pattern, how)(pointer)
                    assert (mine is None) == (theirs is None), (name, how, pointer, old)
                    if mine is not None and theirs is not None:
                        assert mine.span() == theirs.span(), (name, how, pointer, old)
                        if mine.re.groups == old_pattern.groups:
                            assert mine.groups() == theirs.groups(), (name, how, pointer, old)

    def test_the_table_has_a_pointer_each_pattern_matches_and_one_it_refuses(self):
        for name in OLD:
            new = getattr(pointers, name)
            hits = [pointer for pointer in POINTERS if new.search(pointer)]
            assert hits and len(hits) < len(POINTERS), name


class TestTheGrammarsThatDifferStayApart:
    """A pair that does not match the same strings is two names, and the table shows where."""

    @pytest.mark.parametrize(
        ("pointer", "any_index", "canonical"),
        [
            ("project.includes[7]", True, True),
            ("project.includes[0]", True, True),
            ("project.includes[07]", True, False),
            ("project.includes[007]", True, False),
            (f"project.includes[{MAX}9]", True, False),
            ("project.includes[x]", False, False),
        ],
    )
    def test_an_include_entry_with_leading_zeros_or_past_the_bound(
        self, pointer, any_index, canonical
    ):
        assert bool(pointers.INCLUDE_ENTRY.fullmatch(pointer)) is any_index
        assert bool(pointers.CANONICAL_INCLUDE_ENTRY.fullmatch(pointer)) is canonical

    @pytest.mark.parametrize(
        ("pointer", "of_a_pointer", "of_a_query"),
        [
            ("[2]", True, True),
            ("[1][3]", True, True),
            ("[02]", True, False),
            ("[1234567890]", True, False),
            ("[123456789]", True, True),
            ("[]", False, False),
        ],
    )
    def test_an_element_of_a_stored_value_and_of_a_query(self, pointer, of_a_pointer, of_a_query):
        assert bool(pointers.ELEMENT_INDICES.fullmatch(pointer)) is of_a_pointer
        assert bool(pointers.QUERY_ELEMENTS.fullmatch(pointer)) is of_a_query

    @pytest.mark.parametrize(
        ("pointer", "entry", "inside"),
        [
            ("types[2]", True, True),
            ("component.types[2].name", True, True),
            ("types[x]", False, True),
            ("types[", False, True),
        ],
    )
    def test_a_type_entry_and_what_is_inside_a_type_entry(self, pointer, entry, inside):
        assert bool(pointers.WITHIN_TYPE.match(pointer)) is entry
        assert bool(pointers.TYPE_ENTRIES.match(pointer)) is inside

    def test_the_two_raster_shapes_are_the_one_key(self):
        for pointer in POINTERS:
            union = pointers.RASTER_DEFAULT.match(pointer) or pointers.RASTER_DEFINITION.match(
                pointer
            )
            assert bool(union) == bool(pointers.RASTER_KEY.match(pointer)), pointer

    def test_the_two_shapes_are_the_one_dimension_key(self):
        for pointer in POINTERS:
            union = pointers.DECLARATION_SHAPE.match(pointer) or pointers.MEMBER_SHAPE.match(
                pointer
            )
            assert bool(union) == bool(pointers.DIMENSION_KEY.match(pointer)), pointer

    @pytest.mark.parametrize(
        ("pointer", "of_the_component", "within_a_type"),
        [
            ("component.types[2]", True, True),
            ("component.types[2].name", True, True),
            ("types[2]", False, True),
            ("x.component.types[2]", False, False),
            ("component.types[x]", False, False),
        ],
    )
    def test_a_components_own_type_and_a_type_in_either_home(
        self, pointer, of_the_component, within_a_type
    ):
        assert bool(pointers.COMPONENT_TYPE_INDEX.match(pointer)) is of_the_component
        assert bool(pointers.WITHIN_TYPE.match(pointer)) is within_a_type

    @pytest.mark.parametrize(
        ("pointer", "any_typename", "a_members"),
        [
            ("component.interface[0].definition.typename", True, False),
            ("component.types[2].members[1].typename", True, True),
            ("types[2].members[1].typename", True, True),
            ("types[2].typename", False, False),
            ("types[2].members[1].typename.extra", False, False),
        ],
    )
    def test_a_typename_anywhere_and_a_members(self, pointer, any_typename, a_members):
        assert bool(pointers.TYPENAME_KEY.match(pointer)) is any_typename
        assert bool(pointers.MEMBER_TYPENAME.match(pointer)) is a_members

    @pytest.mark.parametrize(
        ("pointer", "inside", "an_entry"),
        [
            ("constants[3]", True, True),
            ("component.constants[3].name", True, True),
            ("constants[x]", True, False),
            ("constants[", True, False),
            ("component.constants", False, False),
        ],
    )
    def test_what_is_inside_a_constant_entry_and_an_entry_of_one(self, pointer, inside, an_entry):
        assert bool(pointers.CONSTANT_ENTRIES.match(pointer)) is inside
        assert bool(pointers.WITHIN_CONSTANT.match(pointer)) is an_entry

    def test_a_declaration_names_its_index(self):
        match = pointers.WITHIN_DECLARATION.match("component.interface[12].definition.name")
        assert match is not None
        assert match.group() == "component.interface[12]"
        assert match.group(1) == "12"
