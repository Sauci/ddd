"""A dictionary this version dumps reads back, a leaf's composed display identifier included.

A display identifier stated on a structure member stands for that member's own segment of the
path of every leaf below it, so ``V[1].j.b`` with ``j`` displayed ``J`` is published as
``V[1].J.b``. The leaf's ``a2l`` block carried that path in the field of the block a project
writes, one plain identifier, and built it without validation: the dump wrote what its own reader
refused, and a project stating such an identifier could not archive a baseline. The leaf's block
has a model of its own, whose display identifier is a path, which format 10 of the dictionary lets
it be. The block a project writes keeps its one plain identifier.

Format 11 carries a conversion that is a table of points, as the description states it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, ClassVar

import pytest
from pydantic import ValidationError

from conftest import checks, component, declare, project, run_analysis, struct_type, types
from ddd.cli import EXIT_OK, main
from ddd.deliveries import load_dictionary
from ddd.diagnostics import DiagnosticBag
from ddd.ir import DICTIONARY_FORMAT, DataDictionary
from ddd.models import A2lObjectOptions, LeafA2lOptions

FINDING = re.compile(r"\b(?:error|warning|info)\[")

MEMBERS_STATING_A_BLOCK: dict[str, Any] = {
    "project.ddd.json": project("P", "types.ddd.json", "a.ddd.json"),
    "a.ddd.json": component("A", declare("local", "V", typename="Out_t", id="abcdefghjkmn")),
    "types.ddd.json": types(
        struct_type(
            "In_t",
            {"name": "b", "member": "value", "datatype": "uint8", "conversion": {}},
            {"name": "c", "member": "value", "datatype": "uint8", "conversion": {}},
        ),
        struct_type(
            "Out_t",
            {"name": "v", "member": "value", "datatype": "uint8", "conversion": {}},
            {
                "name": "j",
                "member": "value",
                "typename": "In_t",
                "a2l": {"format": "%6.2", "display_identifier": "J"},
            },
            {"name": "k", "member": "value", "typename": "In_t", "a2l": {"export": False}},
        ),
    ),
}
"""A structure whose member ``j``, over two leaves, gives them its format and display
identifier, while its member ``k``, over two, leaves them out of the a2l: the project of the
release note's entry."""


BYTE: dict[str, Any] = {"min": 0, "max": 255}

STATING_THE_LEAST: dict[str, Any] = {
    "format": 7,
    "name": "P",
    "components": [
        {"name": "A", "declarations": [{"name": "Speed", "scope": "output"}]},
        {"name": "B"},
    ],
    "objects": [
        {
            "name": "Speed",
            "kind": "measurement",
            "datatype": "uint8",
            "conversion": {"kind": "linear"},
            "limits": BYTE,
        }
    ],
    "enums": [{"name": "Mode_t", "enumerators": [{"name": "OFF", "value": 0}]}],
    "constants": [{"name": "N", "value": 4}],
    "rasters": [{"raster": "10ms", "event": 1}],
    "types": [
        {"name": "E_t"},
        {
            "name": "S_t",
            "members": [{"name": "v", "datatype": "uint8"}, {"name": "e", "type": "E_t"}],
        },
    ],
    "instances": [{"name": "V", "type": "S_t", "kind": "measurement"}],
    "leaves": [
        {
            "path": "V.v",
            "instance": "V",
            "kind": "measurement",
            "datatype": "uint8",
            "conversion": {"kind": "identity"},
            "limits": BYTE,
        }
    ],
    "plugins": ["tag"],
}
"""A dictionary written by hand, each record stating the keys its model asks for and no other.

Format 7 is the oldest that has every list it states: ``rasters`` came with format 5, and
``plugins`` with format 7. Component ``A`` states its ``declarations`` and ``B`` leaves them out;
structure ``S_t`` states its ``members`` and ``E_t``, which comes first because ``S_t`` nests it,
leaves them out. No project has such a structure, since each states a member at least: it is here
for the key alone."""

READ_AS: dict[str, Any] = {
    "format": 7,
    "name": "P",
    "description": "",
    "source": "",
    "components": [
        {
            "name": "A",
            "description": "",
            "source": "",
            "declarations": [{"name": "Speed", "scope": "output", "condition": None}],
        },
        {"name": "B", "description": "", "source": "", "declarations": []},
    ],
    "objects": [
        {
            "name": "Speed",
            "id": None,
            "extensions": {},
            "kind": "measurement",
            "datatype": "uint8",
            "description": "",
            "unit": "",
            "conversion": {"kind": "linear", "factor": 1.0, "offset": 0.0},
            "limits": {"min": 0, "max": 255},
            "shape": [],
            "dimensions": [],
            "init": None,
            "section": None,
            "raster": None,
            "point_counts": "none",
            "volatile": False,
            "condition": None,
            "references": {},
            "owner": None,
            "consumers": [],
            "local": False,
            "a2l": {"export": None, "format": None, "display_identifier": None},
        }
    ],
    "enums": [
        {
            "kind": "enum",
            "name": "Mode_t",
            "enumerators": [{"name": "OFF", "value": 0, "description": ""}],
        }
    ],
    "constants": [{"name": "N", "value": 4, "description": ""}],
    "rasters": [{"raster": "10ms", "event": 1, "cycle": None, "cycle_ns": None, "description": ""}],
    "types": [
        {"name": "E_t", "description": "", "members": []},
        {
            "name": "S_t",
            "description": "",
            "members": [
                {
                    "name": "v",
                    "description": "",
                    "datatype": "uint8",
                    "type": None,
                    "external": None,
                    "header": None,
                    "dimensions": [],
                    "bits": None,
                },
                {
                    "name": "e",
                    "description": "",
                    "datatype": None,
                    "type": "E_t",
                    "external": None,
                    "header": None,
                    "dimensions": [],
                    "bits": None,
                },
            ],
        },
    ],
    "instances": [
        {
            "name": "V",
            "id": None,
            "extensions": {},
            "type": "S_t",
            "kind": "measurement",
            "description": "",
            "shape": [],
            "dimensions": [],
            "volatile": False,
            "section": None,
            "raster": None,
            "condition": None,
            "owner": None,
            "consumers": [],
            "local": False,
            "a2l": {"export": None, "format": None, "display_identifier": None},
        }
    ],
    "leaves": [
        {
            "path": "V.v",
            "instance": "V",
            "instance_id": None,
            "kind": "measurement",
            "datatype": "uint8",
            "description": "",
            "unit": "",
            "conversion": {"kind": "identity"},
            "limits": {"min": 0, "max": 255},
            "shape": [],
            "dimensions": [],
            "bits": None,
            "volatile": False,
            "section": None,
            "raster": None,
            "condition": None,
            "owner": None,
            "consumers": [],
            "local": False,
            "a2l": {"export": None, "format": None, "display_identifier": None},
        }
    ],
    "plugins": ["tag"],
    "extensions": {},
}
"""What :data:`STATING_THE_LEAST` reads as, every default spelled out: each record's, and the
document's own ``description``, ``source`` and ``extensions``."""


def dumped(tree: Path, files: dict[str, Any]) -> tuple[DataDictionary, Path]:
    dictionary, bag = run_analysis(tree, files)
    assert dictionary is not None, [finding.render() for finding in bag]
    target = tree / "baseline.json"
    target.write_text(dictionary.model_dump_json(indent=2), encoding="utf-8")
    return dictionary, target


def read_back(path: Path) -> DataDictionary:
    bag = DiagnosticBag()
    loaded = load_dictionary(path, bag)
    assert loaded is not None, [finding.render() for finding in bag]
    assert checks(bag) == []
    return loaded


class TestADumpReadsBack:
    def test_a_baseline_this_version_dumps_checks_and_compares_clean(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The run as a delivery makes it: ``ddd dump`` archives the baseline, and the project,
        unchanged, is checked and compared against it."""
        for name, content in MEMBERS_STATING_A_BLOCK.items():
            (tree / name).write_text(json.dumps(content), encoding="utf-8")
        baseline, root = tree / "baseline.json", tree / "project.ddd.json"
        assert main(["dump", str(root), "-o", str(baseline)]) == EXIT_OK
        leaves = json.loads(baseline.read_text(encoding="utf-8"))["leaves"]
        shown = {leaf["path"]: leaf["a2l"]["display_identifier"] for leaf in leaves}
        assert (shown["V.j.b"], shown["V.j.c"]) == ("V.J.b", "V.J.c")
        capsys.readouterr()

        for command in (
            ["check", "--baseline", str(baseline), "--strict", str(root)],
            ["compare", str(baseline), str(root)],
        ):
            status = main(command)
            printed = capsys.readouterr()
            assert status == EXIT_OK, printed.err
            assert not FINDING.search(printed.out + printed.err), printed.err

    def test_the_indices_of_arrays_of_structures_read_back(self, tree: Path) -> None:
        """Every part of the path keeps its index: an array of the variable's type, and an
        array of the member's, each displayed."""
        files = {
            "project.ddd.json": project("P", "types.ddd.json", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "V", typename="Out_t", dimensions=[2])),
            "types.ddd.json": types(
                struct_type(
                    "In_t", {"name": "b", "member": "value", "datatype": "uint8", "conversion": {}}
                ),
                struct_type(
                    "Mid_t",
                    {
                        "name": "n",
                        "member": "value",
                        "typename": "In_t",
                        "a2l": {"display_identifier": "Inner"},
                    },
                ),
                struct_type(
                    "Out_t",
                    {
                        "name": "j",
                        "member": "value",
                        "typename": "Mid_t",
                        "dimensions": [2],
                        "a2l": {"display_identifier": "J"},
                    },
                ),
            ),
        }
        dictionary, target = dumped(tree, files)
        loaded = read_back(target)
        assert loaded == dictionary
        shown = {leaf.path: leaf.a2l.display_identifier for leaf in loaded.leaves}
        assert shown == {
            "V[0].j[0].n.b": "V[0].J[0].Inner.b",
            "V[0].j[1].n.b": "V[0].J[1].Inner.b",
            "V[1].j[0].n.b": "V[1].J[0].Inner.b",
            "V[1].j[1].n.b": "V[1].J[1].Inner.b",
        }

    def test_a_dictionary_of_format_9_with_a_leaf_reads_back_as_before(self, tree: Path) -> None:
        """Format 10 widens what a leaf's display identifier may hold and adds no field, so a
        format 9 dictionary, whose leaves hold at most one plain identifier, is read as it was."""
        files = {
            "project.ddd.json": project("P", "types.ddd.json", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "V", typename="S_t")),
            "types.ddd.json": types(
                struct_type(
                    "S_t",
                    {
                        "name": "raw",
                        "member": "value",
                        "datatype": "uint8",
                        "conversion": {},
                        "a2l": {"display_identifier": "Raw"},
                    },
                )
            ),
        }
        dictionary, target = dumped(tree, files)
        document = json.loads(target.read_text(encoding="utf-8"))
        assert DICTIONARY_FORMAT == document["format"] == 11
        document["format"] = 9
        target.write_text(json.dumps(document), encoding="utf-8")
        loaded = read_back(target)
        assert loaded.format == 9
        assert loaded.leaves == dictionary.leaves
        assert loaded.leaves[0].a2l.display_identifier == "Raw"

    TABLE: ClassVar[dict[str, Any]] = {
        "kind": "table",
        "interpolate": True,
        "points": [[0, -40], [1024, 25.5], [2048.0, 60], [4095, 150]],
        "default": -40,
    }

    def test_a_table_is_dumped_as_the_description_states_it(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Each number of a table keeps the spelling it was written with, the raw values among
        them, so that the document can be read beside the description; and the baseline it makes
        checks and compares clean."""
        files = {
            "project.ddd.json": project("P", "types.ddd.json", "a.ddd.json"),
            "a.ddd.json": component(
                "A",
                declare("local", "T", "float32", conversion=self.TABLE, id="abcdefghjkmn"),
                declare("local", "V", typename="S_t", id="bcdefghjkmnp"),
            ),
            "types.ddd.json": types(
                struct_type(
                    "S_t",
                    {
                        "name": "raw",
                        "member": "value",
                        "datatype": "uint16",
                        "conversion": {"interpolate": False, "points": [[0, 1], [1, 2.5]]},
                    },
                )
            ),
        }
        dictionary, target = dumped(tree, files)
        document = json.loads(target.read_text(encoding="utf-8"))
        assert document["format"] == 11
        assert json.dumps(document["objects"][0]["conversion"]) == json.dumps(
            {name: self.TABLE[name] for name in ("kind", "interpolate", "points", "default")}
        )
        assert document["leaves"][0]["conversion"] == {
            "kind": "table",
            "interpolate": False,
            "points": [[0, 1], [1, 2.5]],
            "default": None,
        }
        assert read_back(target) == dictionary

        root = tree / "project.ddd.json"
        for command in (
            ["check", "--baseline", str(target), "--strict", str(root)],
            ["compare", str(target), str(root)],
        ):
            status = main(command)
            printed = capsys.readouterr()
            assert status == EXIT_OK, printed.err
            assert not FINDING.search(printed.out + printed.err), printed.err

    def test_a_dictionary_of_format_10_reads_back_as_before(self, tree: Path) -> None:
        """Format 11 adds a kind of conversion and changes none, so a format 10 dictionary, which
        carries no table, is read as it was."""
        dictionary, target = dumped(tree, MEMBERS_STATING_A_BLOCK)
        document = json.loads(target.read_text(encoding="utf-8"))
        document["format"] = 10
        target.write_text(json.dumps(document), encoding="utf-8")
        loaded = read_back(target)
        assert loaded.format == 10
        assert loaded == dictionary.model_copy(update={"format": 10})

    def test_a_dictionary_stating_the_least_each_record_asks_reads_as_the_literal(
        self, tree: Path
    ) -> None:
        """What a file does not state reads as the default of its field, so a default is what the
        dictionaries in the archives say wherever they say nothing: changing one changes what
        they mean.

        What the hand written dictionary reads as is compared whole with a literal that spells
        out every default, of each record and of the document. So a key added with a default is
        missing from the literal; and one added without, like one that loses its default, is
        asked of every file, and this one no longer loads."""
        target = tree / "archived.json"
        target.write_text(json.dumps(STATING_THE_LEAST), encoding="utf-8")
        assert read_back(target).model_dump(mode="json") == READ_AS

    def test_a_dictionary_stating_only_its_name_reads_with_every_list_empty(
        self, tree: Path
    ) -> None:
        """The lists and the text of the document itself, which the dictionary above states, read
        as the default of each where a file states none."""
        target = tree / "archived.json"
        target.write_text(json.dumps({"format": 7, "name": "P"}), encoding="utf-8")
        assert read_back(target).model_dump(mode="json") == {
            "format": 7,
            "name": "P",
            "description": "",
            "source": "",
            "components": [],
            "objects": [],
            "enums": [],
            "constants": [],
            "rasters": [],
            "types": [],
            "instances": [],
            "leaves": [],
            "plugins": [],
            "extensions": {},
        }


class TestTheTwoBlocks:
    @pytest.mark.parametrize(
        "path", ["V.J.b", "V[1].J.b", "V.J[0].Inner.x", "Inlet.cells[1].J.v", "A[0][1].B", "Raw"]
    )
    def test_a_leaf_block_takes_a_path_of_identifiers(self, path: str) -> None:
        assert LeafA2lOptions(display_identifier=path).display_identifier == path

    @pytest.mark.parametrize(
        "spelled", ["V..b", "V.J.", ".J", "1V.b", "V[x].b", "V[].b", "V.J b", "V-J", ""]
    )
    def test_a_leaf_block_refuses_what_no_path_is(self, spelled: str) -> None:
        with pytest.raises(ValidationError):
            LeafA2lOptions(display_identifier=spelled)

    def test_a_leaf_block_is_held_to_no_length(self) -> None:
        """A variable kept out of the a2l is not held by its checks, and its leaves are composed
        all the same, so a dictionary can carry a path past ``MAX_IDENT`` 1024, or a part past
        ``MAX_PARTIAL_IDENT`` 128, that nothing reported; it has to read back."""
        part = "m" * 126 + "[10]"
        path = "V.D." + ".".join([part] * 9) + ".v"
        assert len(path) > 1024 and len(part) > 128
        assert LeafA2lOptions(display_identifier=path).display_identifier == path

    def test_the_block_a_project_writes_keeps_one_plain_identifier(self, tree: Path) -> None:
        """A member's or a definition's display identifier is one identifier, as it was."""
        with pytest.raises(ValidationError):
            A2lObjectOptions(display_identifier="V.J.b")
        files = {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component(
                "A", declare("local", "X", a2l={"display_identifier": "X.Shown"})
            ),
        }
        _, bag = run_analysis(tree, files)
        assert checks(bag) == ["schema"]

    def test_the_leaf_block_is_built_with_validation(self) -> None:
        """What the analysis writes on a leaf is held to the leaf's model as it is made, so that
        the dump never carries what its reader refuses."""
        from ddd.analysis import _A2lScope, _Analysis
        from ddd.ir import ResolvedInstance
        from ddd.models import IdentityConversion, Member

        member = Member.model_validate(
            {"name": "b", "member": "value", "datatype": "uint8", "conversion": {}}
        )
        instance = ResolvedInstance(name="V", type="S_t", kind="measurement")
        with pytest.raises(ValidationError):
            _Analysis._leaf_a2l(instance, member, IdentityConversion(), _A2lScope(shown="V..J"))
        block = _Analysis._leaf_a2l(instance, member, IdentityConversion(), _A2lScope(shown="V.J"))
        assert type(block) is LeafA2lOptions
        assert block.display_identifier == "V.J.b"
