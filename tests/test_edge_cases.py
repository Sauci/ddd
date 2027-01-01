"""The paths the happy-path tests never reach: bad input, odd values, rare branches.

Every test here exists because a coverage gap pointed at a line no test executed. They are
kept in one place so it stays obvious which behaviour is only guarded by a coverage run.
"""

from __future__ import annotations

import importlib
import runpy
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from conftest import (
    DEMO,
    checks,
    child_environment,
    component,
    declare,
    messages,
    project,
    render_files,
    run_analysis,
    write_tree,
)
from ddd.backends.a2l.model import build_a2l_model
from ddd.backends.a2l.options import A2lOptions
from ddd.backends.base import GeneratedFile, make_environment, render_template
from ddd.backends.c.literals import (
    c_constant_literal,
    c_literal,
    component_guard,
    guard_name,
    sanitize_comment,
)
from ddd.diagnostics import (
    CHECKS,
    DiagnosticBag,
    Location,
    Severity,
    SeverityPolicy,
    UnknownCheckError,
)
from ddd.loading import load_workspace
from ddd.models import AnyDataObject, Datatype, EnumConversion, IdentityConversion, format_number
from ddd.models.objects import check_shape

DEFINITION = TypeAdapter(AnyDataObject)


class TestLoadingFailures:
    def test_a_root_component_that_does_not_match_the_contract(self, tree: Path) -> None:
        write_tree(tree, {"a.ddd.json": {"component": {"name": "A", "interface": [], "bogus": 1}}})
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        assert checks(bag) == ["schema"]

    def test_a_root_project_that_does_not_match_the_contract(self, tree: Path) -> None:
        write_tree(tree, {"p.ddd.json": {"project": {"name": "P", "bogus": 1}}})
        bag = DiagnosticBag()
        assert load_workspace(tree / "p.ddd.json", bag) is None
        assert checks(bag) == ["schema"]

    def test_an_included_project_that_does_not_match_the_contract(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "sub.ddd.json"),
                "sub.ddd.json": {"project": {"name": "Sub", "bogus": 1}},
            },
        )
        assert checks(bag) == ["schema"]

    def test_a_definition_without_volatile_is_a_schema_error(self, tree: Path) -> None:
        """The key is required, and a missing one is refused where every contract breach is.

        Written by hand rather than through ``declare``, which fills the key in: this is the
        one test that must see a definition without it. The severity of ``schema`` cannot be
        relaxed, so this is also what a project upgrading to the required key runs into, and
        the finding names the key it is missing.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": {
                    "component": {
                        "name": "A",
                        "interface": [
                            {
                                "scope": "local",
                                "definition": {
                                    "name": "X",
                                    "kind": "measurement",
                                    "datatype": "uint8",
                                },
                            }
                        ],
                    }
                },
            },
        )
        assert checks(bag) == ["schema"]
        assert "volatile" in messages(bag)

    def test_an_included_file_of_an_unknown_kind_is_skipped(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "mystery.ddd.json"),
                "mystery.ddd.json": {"something": "else"},
            },
        )
        assert checks(bag) == ["file-kind"]

    def test_a_missing_required_field_is_reported_without_a_value(self, tree: Path) -> None:
        """A "missing" error has no input to quote, unlike a wrong one."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": {"component": {"interface": []}},
            },
        )
        assert checks(bag) == ["schema"]
        assert "component.name" in messages(bag)
        assert "got:" not in messages(bag)

    def test_a_directory_in_place_of_a_description_file(self, tree: Path) -> None:
        """Anything the filesystem refuses is reported, not raised.

        A directory is named as one, rather than surfacing as the 'permission denied' the
        operating system happens to raise for it on Windows.
        """
        (tree / "adirectory.ddd.json").mkdir()
        bag = DiagnosticBag()
        assert load_workspace(tree / "adirectory.ddd.json", bag) is None
        assert checks(bag) == ["file-not-found"]
        assert "is a directory" in messages(bag)


class TestDiagnosticRendering:
    def test_a_location_with_line_and_column(self) -> None:
        location = Location(Path("a.ddd.json"), line=3, column=7)
        assert location.render() == "a.ddd.json:3:7"

    def test_a_location_with_a_line_only(self) -> None:
        assert Location(Path("a.ddd.json"), line=3).render() == "a.ddd.json:3"

    @pytest.mark.parametrize(
        ("at", "inside"),
        [
            ({}, ""),
            ({"pointer": "project.includes[1]"}, "project.includes[1]"),
            ({"line": 3, "column": 7}, "line 3, column 7"),
            ({"line": 3}, "line 3"),
        ],
    )
    def test_where_in_its_file_a_location_is(self, at: dict[str, Any], inside: str) -> None:
        assert Location(Path("a.ddd.json"), **at).inside == inside

    def test_a_syntax_error_is_rendered_with_its_position(self, tree: Path) -> None:
        write_tree(tree, {"p.ddd.json": '{\n  "project": {,\n}'})
        bag = DiagnosticBag()
        load_workspace(tree / "p.ddd.json", bag)
        assert ":2:" in messages(bag)


class TestSeverityPolicy:
    def test_an_override_without_an_equals_sign(self) -> None:
        with pytest.raises(UnknownCheckError, match="expected 'check=severity'"):
            SeverityPolicy.from_strings(["unused-output"])

    def test_an_unregistered_check_defaults_to_error(self) -> None:
        """A typo in a check identifier inside DDD must not silently disable a finding."""
        assert "not-a-check" not in CHECKS
        assert SeverityPolicy().resolve("not-a-check") is Severity.ERROR

    def test_an_unregistered_check_is_still_reported(self) -> None:
        bag = DiagnosticBag()
        bag.add("not-a-check", "something went wrong")
        assert bag.has_errors


class TestModelEdges:
    def test_an_explicit_null_condition(self) -> None:
        model = component("A", declare("local", "X"))
        model["component"]["interface"][0]["condition"] = None
        from ddd.models import ComponentFile

        assert ComponentFile.model_validate(model).component.interface[0].condition is None

    def test_an_empty_conversion_object_means_identity(self) -> None:
        definition = DEFINITION.validate_python(
            {
                "kind": "measurement",
                "name": "X",
                "datatype": "uint8",
                "volatile": False,
                "conversion": {},
            }
        )
        assert isinstance(definition.conversion, IdentityConversion)

    def test_identity_and_enum_conversions_leave_the_value_alone(self) -> None:
        identity = IdentityConversion()
        assert identity.to_physical(7) == 7
        enum = EnumConversion(name="E", enumerators=[{"name": "A", "value": 3}])
        assert enum.to_physical(3) == 3
        assert enum.describe() == "enum(E)"

    def test_an_enum_that_is_not_an_object_at_all(self) -> None:
        """The shorthand expansion must pass anything it does not understand straight on."""
        with pytest.raises(ValidationError):
            EnumConversion.model_validate("not an object")

    def test_format_number_of_a_boolean(self) -> None:
        assert format_number(True) == "1"
        assert format_number(False) == "0"

    @pytest.mark.parametrize(
        ("value", "spelled"),
        [
            (9999999999999998.0, "9999999999999998"),
            (-9999999999999998.0, "-9999999999999998"),
            (1e16, "1e+16"),
            (-1e16, "-1e+16"),
            (2.0, "2"),
            (2.5, "2.5"),
            (-0.0, "0"),
        ],
    )
    def test_a_whole_float_is_spelled_as_a_whole_number_below_1e16(
        self, value: float, spelled: str
    ) -> None:
        """A whole float is spelled without its ``.0`` up to the last one below ten to the
        sixteenth; from there on it is spelled as python spells it."""
        assert format_number(value) == spelled

    def test_a_scalar_inside_a_nested_init_is_rejected(self, tree: Path) -> None:
        """A scalar only fills the whole init from the top; nested, it describes no shape."""
        assert check_shape((1, (2, 3)), (2, 2)) is not None
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "X", dimensions=[2, 2], init=[[1, 2], 3])
                ),
            },
        )
        assert checks(bag) == ["init-invalid"]
        assert "only the whole init may be a single scalar" in messages(bag)


class TestMismatchMessages:
    def test_the_shape_of_a_curve_is_described_as_coming_from_its_axes(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size=3),
                    declare("output", "C", "uint8", kind="curve", axis="Ax"),
                ),
                "b.ddd.json": component("B", declare("input", "C", "uint8")),
            },
        )
        assert "definition-mismatch" in checks(bag)
        assert "shape: scalar != from the axes" in messages(bag)

    def test_a_consumer_saying_nothing_about_storage_is_not_disagreeing(self, tree: Path) -> None:
        """Silence is not a claim.

        A consumer that leaves ``init`` out is not reported as specifying "none" against the
        producer's value, or every reader of a variable would have to restate an initial value
        it has no say in just to keep the run quiet.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X", init=1)),
                "b.ddd.json": component("B", declare("input", "X")),
            },
        )
        assert checks(bag) == []

    def test_both_sides_saying_nothing_agree(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X")),
                "b.ddd.json": component("B", declare("input", "X")),
            },
        )
        assert checks(bag) == []

    def test_a_stated_volatile_disagreement_is_an_error(self, tree: Path) -> None:
        """It reaches the consumer's own header as a type qualifier, so a component that
        believes the opposite has been compiled against something else than it thinks."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X", volatile=True)),
                "b.ddd.json": component("B", declare("input", "X", volatile=False)),
            },
        )
        assert checks(bag) == ["definition-mismatch"]
        assert "volatile: false != true" in messages(bag)

    def test_an_enum_conversion_is_named_in_a_mismatch(self, tree: Path) -> None:
        enum = {"kind": "enum", "name": "E", "enumerators": {"A": 0}}
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X", conversion=enum)),
                "b.ddd.json": component("B", declare("input", "X")),
            },
        )
        assert "conversion: identity != enum(E)" in messages(bag)

    def test_a_boolean_with_a_nonsense_init(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", "boolean", init=7)),
            },
        )
        assert checks(bag) == ["init-invalid"]
        assert "is not a valid bool" in messages(bag)

    def test_a_fractional_init_on_a_boolean_is_quoted_as_it_was_written(self, tree: Path) -> None:
        """``2.0`` was reported as "init value 2", which reads as a complaint about a whole
        number nobody wrote - the refusal beside it, for a fractional init on an integer
        datatype, has spelled the value as written for exactly this reason.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", "boolean", init=2.0)),
            },
        )
        assert checks(bag) == ["init-invalid"]
        assert "init value 2.0 is not a valid bool" in messages(bag)

    def test_a_map_whose_axes_are_unknown_is_dropped(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "M", "uint8", kind="map", x_axis="Nx", y_axis="Ny")
                ),
            },
            severities=["unknown-reference=warning"],
        )
        assert dictionary is not None
        assert checks(bag) == ["unknown-reference", "unknown-reference"]
        assert "M" not in dictionary.by_name


class TestBackendEdges:
    def test_a_curve_whose_axis_is_missing_is_left_out(self, tree: Path) -> None:
        """Dropped at analysis: a CURVE without its AXIS_DESCR would be an invalid file
        rather than a smaller one, so the object never reaches the backend."""
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "C", "uint8", kind="curve", axis="Nx")
                ),
            },
            severities=["unknown-reference=warning"],
        )
        assert dictionary is not None
        model = build_a2l_model(dictionary, A2lOptions(), "test")
        assert model.characteristics == ()

    def test_one_enum_with_two_units_shares_its_value_table(self, tree: Path) -> None:
        enum = {"kind": "enum", "name": "E", "enumerators": {"A": 0, "B": 1}}
        files = render_files(
            *_dictionary_of(
                tree,
                declare("local", "X", "uint8", unit="Hz", conversion=enum),
                declare("local", "Y", "uint8", unit="V", conversion=enum),
            )
        )
        content = next(f.content for f in files if f.path.name.endswith(".a2l"))
        assert content.count("/begin COMPU_VTAB") == 1
        assert content.count("/begin COMPU_METHOD") == 2

    def test_a_prefix_starting_with_a_digit_still_yields_a_valid_guard(self) -> None:
        assert guard_name("2fast", "types") == "N2FAST_TYPES_H"

    def test_a_guard_collapses_runs_and_strips_underscores_as_it_always_did(self) -> None:
        assert guard_name("a-", "b") == "A_B_H"
        assert guard_name("_x_", "y") == "X_Y_H"
        assert guard_name("a_", "_b") == "A_B_H"
        assert guard_name("my-file.h", "a  b") == "MY_FILE_H_A_B_H"

    def test_a_component_guard_is_the_old_one_unless_a_name_has_an_edge_underscore(self) -> None:
        assert component_guard("Valve") == guard_name("ddd", "component", "Valve")
        assert component_guard("2fast") == "DDD_COMPONENT_2FAST_H"
        assert component_guard("Valve_") == "DDD_COMPONENTS_TRAILING_VALVE_H"
        assert component_guard("_valve") == "DDD_COMPONENTS_LEADING_VALVE_H"
        assert component_guard("_valve_") == "DDD_COMPONENTS_BOTH_VALVE_H"

    @pytest.mark.parametrize(
        ("text", "defused"),
        [
            ("a??/", "a? ?/"),
            ("a???/", "a?? ?/"),
            ("a????/", "a??? ?/"),
            ("??-?", "? ?-?"),
            ("??", "??"),
            ("a ?? b", "a ?? b"),
            ("??x", "??x"),
        ],
    )
    def test_the_question_marks_of_a_trigraph_are_separated(self, text: str, defused: str) -> None:
        assert sanitize_comment(text) == defused

    @pytest.mark.parametrize(
        ("value", "literal"),
        [
            (5, "5"),
            (2147483647, "2147483647"),
            (-2147483648, "-2147483648"),
            (2147483648, "2147483648LL"),
            (4294967295, "4294967295LL"),
            (5000000000, "5000000000LL"),
            (-2147483649, "-2147483649LL"),
            (9223372036854775807, "9223372036854775807LL"),
            (-9223372036854775808, "(-9223372036854775807LL - 1)"),
            (18446744073709551615, "18446744073709551615ULL"),
            (0.5, "0.5"),
        ],
    )
    def test_a_constant_literal_is_chosen_by_range_alone(
        self, value: int | float, literal: str
    ) -> None:
        """The values the templates page names, one by one."""
        assert c_constant_literal(value) == literal

    def test_no_docstring_calls_the_literal_the_narrowest_type(self) -> None:
        from ddd.backends.c.model import ConstantView

        for documented in (c_constant_literal, ConstantView.literal.fget):
            assert documented is not None and documented.__doc__ is not None
            text = " ".join(documented.__doc__.split())
            assert "narrowest" not in text
            assert "range alone" in text

    def test_float_literals_are_never_mistaken_for_integers(self) -> None:
        assert c_literal(2, Datatype.FLOAT32) == "2.0F"
        assert c_literal(1e17, Datatype.FLOAT64) == "1e+17"

    def test_a_template_without_a_trailing_newline_gets_one(self, tree: Path) -> None:
        (tree / "templates").mkdir()
        (tree / "templates" / "bare.jinja").write_text("no newline here", encoding="utf-8")
        environment = make_environment(tree / "templates")
        file = render_template(environment, "bare.jinja", tree / "out.txt")
        assert file.content == "no newline here\n"
        assert isinstance(file, GeneratedFile)


def _dictionary_of(tree: Path, *declarations: dict) -> tuple[object, Path]:
    dictionary, bag = run_analysis(
        tree,
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", *declarations),
        },
    )
    assert dictionary is not None, [d.render() for d in bag]
    return dictionary, tree / "gen"


class TestCommandLineEdges:
    def test_listing_a_project_that_cannot_be_loaded(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from ddd.cli import EXIT_FINDINGS, main

        assert main(["list", "no-such-file.ddd.json"]) == EXIT_FINDINGS
        assert "file-not-found" in capsys.readouterr().err

    def test_dump_prints_the_contract(self, capsys: pytest.CaptureFixture[str]) -> None:
        import json

        from ddd.cli import EXIT_OK, main
        from ddd.ir import DataDictionary

        assert main(["dump", str(DEMO)]) == EXIT_OK
        payload = json.loads(capsys.readouterr().out)
        assert DataDictionary.model_validate(payload).name == "DemoDevice"

    def test_dump_of_a_project_that_cannot_be_loaded(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from ddd.cli import EXIT_FINDINGS, main

        assert main(["dump", "no-such-file.ddd.json"]) == EXIT_FINDINGS
        assert "file-not-found" in capsys.readouterr().err

    def test_dump_reports_findings_next_to_the_contract(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from ddd.cli import EXIT_OK, main

        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X")),
            },
        )
        assert main(["dump", str(tmp_path / "p.ddd.json")]) == EXIT_OK
        captured = capsys.readouterr()
        assert '"name": "X"' in captured.out
        assert "unused-output" in captured.err

    def test_dump_puts_only_the_dictionary_on_stdout(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """`ddd dump > baseline.json` has to archive the dictionary and nothing else.

        stdout therefore carries one json document in both formats, and --format json
        selects how the diagnostics are written on stderr.
        """
        import json

        from ddd.cli import EXIT_OK, main

        assert main(["dump", str(DEMO), "--format", "json"]) == EXIT_OK
        captured = capsys.readouterr()
        assert json.loads(captured.out)["name"] == "DemoDevice"
        assert json.loads(captured.err)["summary"]["error"] == 0

        assert main(["dump", str(DEMO)]) == EXIT_OK
        captured = capsys.readouterr()
        assert json.loads(captured.out)["name"] == "DemoDevice"

    def test_cmake_dir_without_the_packaged_module(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from ddd import cli
        from ddd.cli import EXIT_USAGE, main

        monkeypatch.setattr(cli, "cmake_module_directory", lambda: None)
        assert main(["cmake-dir"]) == EXIT_USAGE
        assert "not part of this installation" in capsys.readouterr().err

    def test_the_module_entry_point_exits_with_the_command_status(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``python -m ddd`` has to hand the exit code of the command to the shell."""
        monkeypatch.setattr(sys, "argv", ["ddd", "checks"])
        with pytest.raises(SystemExit) as exit_info:
            runpy.run_module("ddd", run_name="__main__")
        assert exit_info.value.code == 0
        assert "multiple-producers" in capsys.readouterr().out

    def test_importing_the_entry_point_module_does_not_run_it(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Only `python -m ddd` may call sys.exit; a plain import must stay silent.

        Both halves of "silent" are observable and both are asserted: no ``SystemExit``
        escaping the reload, and nothing written to either stream. ``sys.argv`` is pointed at
        a command that prints, so that a module running its main on import would be loud
        rather than accidentally quiet.
        """
        monkeypatch.setattr(sys, "argv", ["ddd", "checks"])
        module = importlib.import_module("ddd.__main__")
        importlib.reload(module)  # re-executes with __name__ != "__main__"
        captured = capsys.readouterr()
        assert (captured.out, captured.err) == ("", "")

    def test_the_module_entry_point_runs_as_documented(self) -> None:
        """`python -m ddd` is the documented way to run from a source checkout.

        The test above already runs the module in process and asserts what it prints and what
        it exits with; what only a real process can show is the status reaching the shell,
        which is what a build reads. Asserted rather than left to ``check=True``, whose
        failure reads as an error of the harness rather than as a verdict of the tool.
        """
        result = subprocess.run(
            [sys.executable, "-m", "ddd", "--version"],
            capture_output=True,
            text=True,
            check=False,
            cwd=Path(__file__).resolve().parents[1],
            env=child_environment(),
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.startswith("ddd ")
