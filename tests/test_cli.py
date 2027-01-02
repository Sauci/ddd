"""End to end tests of the command line interface."""

from __future__ import annotations

import argparse
import codecs
import errno
import functools
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path
from typing import Any, ClassVar

import elftools
import pytest
from build_address_fixtures import root_of
from pydantic import BaseModel, ConfigDict

from conftest import (
    DEMO,
    EXAMPLES,
    INCONSISTENT,
    LONE,
    LONE_SAID,
    LONG_WHOLE,
    MARK,
    MARK_SAID,
    TEMPLATES,
    TOO_MANY_DIGITS,
    bits_member,
    child_environment,
    component,
    created_while_resolved,
    declare,
    directory_link,
    os_opening,
    project,
    struct_type,
    types,
    value_member,
    write_tree,
)
from ddd import cli, editing, identity, loading
from ddd.backends import MANIFEST_NAME, GeneratedFile
from ddd.backends.base import STAGING_SUFFIX
from ddd.build_info import BUILD_INFO_FORMAT
from ddd.cli import (
    EXIT_FINDINGS,
    EXIT_INTERRUPTED,
    EXIT_OK,
    EXIT_USAGE,
    _build_parser,
    _dictionary_file,
    _display_width,
    _displayed_path,
    _plugin_artefact,
    main,
)
from ddd.deliveries import read_dictionary
from ddd.diagnostics import (
    Diagnostic,
    DiagnosticBag,
    Location,
    Severity,
    UnknownCheckError,
    where,
)
from ddd.ir import DICTIONARY_FORMAT
from ddd.loading import parse_json_text
from ddd.models.common import OBJECT_ID_PATTERN
from ddd.names import SCHEMA_KINDS


class TestStandalone:
    """A component checked on its own is judged by what one file can decide.

    Nine checks need every component of a project; the language server holds them back for a
    file no build claims, and a build's per-component target has to do the same instead of
    hand-listing two of them.
    """

    PUMP = EXAMPLES / "vocabulary" / "pump.ddd.json"
    STORAGE = EXAMPLES / "layout" / "storage.ddd.json"
    """A component carrying plugin blocks: only a project names the plugin that reads them."""

    def test_a_component_naming_shared_vocabulary_checks_clean_alone(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["check", str(self.PUMP)]) == EXIT_FINDINGS
        assert "unknown-section" in capsys.readouterr().err
        assert main(["check", str(self.PUMP), "--standalone"]) == EXIT_OK
        assert "are consistent" in capsys.readouterr().err

    def test_it_holds_back_exactly_the_checks_that_need_the_project(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """What the flag silences is what the registry says, not a list kept beside it."""
        from ddd.diagnostics import CHECKS

        held_back = {name for name, info in CHECKS.items() if info.needs_every_component}
        main(["check", str(self.PUMP), "--format", "json"])
        reported = {entry["check"] for entry in json.loads(capsys.readouterr().out)["diagnostics"]}
        assert reported & held_back, "the fixture no longer trips a project-wide check"
        main(["check", str(self.PUMP), "--standalone", "--format", "json"])
        remaining = {entry["check"] for entry in json.loads(capsys.readouterr().out)["diagnostics"]}
        assert not remaining & held_back
        assert remaining == reported - held_back

    def test_a_cause_the_absent_project_explains_leaves_no_trace(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A shape named by a constant the project declares is a drop the flag is about."""
        assert main(["check", str(self.PUMP), "--standalone"]) == EXIT_OK
        assert "incomplete-project" not in capsys.readouterr().err

    def test_a_silenced_cause_that_needs_no_project_still_says_what_went(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``--standalone`` is about what the file was not shown, not about what it says.

        ``incomplete-project`` was silenced with the nine, so a check the caller relaxed took
        a variable out of the listing and the dump with nothing said at all - the very
        outcome the trace exists to prevent, and the one the flag has no business hiding: the
        constant is the component's own, and its value is wrong wherever the rest of the
        project is.
        """
        write_tree(
            tree,
            {
                "c.ddd.json": component(
                    "C",
                    declare("local", "Trend", "uint8", dimensions=["ZERO"]),
                    constants=[{"name": "ZERO", "value": 0}],
                )
            },
        )
        code = main(
            ["check", str(tree / "c.ddd.json"), "--standalone", "-W", "dimension-value=ignore"]
        )
        captured = capsys.readouterr().err
        assert code == EXIT_OK
        assert "info[incomplete-project]" in captured
        assert "the dimension-value that says why is not reported" in captured

    def test_a_project_root_keeps_the_trace_of_what_the_nine_drop(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Handed a project root, the flag holds the nine back project-wide, and the run is still
        handed every file the project lists: a variable naming a type that no file declares is
        missing from the project rather than from the run, and leaves the dictionary with the
        trace any omission leaves. Its component read alone drops it in silence, since for all
        that run knows the type is declared in a file it was not handed."""
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "c.ddd.json"),
                "c.ddd.json": component(
                    "C",
                    declare("local", "K", "uint16"),
                    declare("local", "V", typename="Missing_t"),
                ),
            },
        )
        alone = main(["check", str(tree / "c.ddd.json"), "--standalone", "-W", "missing-id=ignore"])
        said = capsys.readouterr().err
        assert (alone, said) == (EXIT_OK, "ok: 1 variable in 1 component is consistent\n")
        whole = main(["check", str(tree / "p.ddd.json"), "--standalone", "-W", "missing-id=ignore"])
        said = capsys.readouterr().err
        assert whole == EXIT_OK
        assert said.splitlines()[-1] == "1 info"
        assert (
            "c.ddd.json#component.interface[1].definition.typename: info[incomplete-project]: the "
            "declaration of 'V' by component 'C' is not in the data dictionary: the unknown-type "
            "that says why is not reported"
        ) in said

    def test_an_explicit_override_still_wins(self, capsys: pytest.CaptureFixture[str]) -> None:
        """``--standalone`` sets the floor; ``-W`` on the same run says what the caller wants."""
        code = main(["check", str(self.PUMP), "--standalone", "-W", "unknown-section=warning"])
        captured = capsys.readouterr().err
        assert code == EXIT_OK
        assert "warning[unknown-section]" in captured

    @pytest.mark.parametrize("command", ["list", "dump"])
    def test_list_and_dump_read_a_component_on_its_own_like_check(
        self, command: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A component's plugin blocks name a plugin only its project loads, so read alone they
        are ``unknown-extension``: the flag holds that back for these two as it does for
        ``check``, and the component is listed or dumped rather than refused."""
        assert main([command, str(self.STORAGE)]) == EXIT_FINDINGS
        assert "unknown-extension" in capsys.readouterr().err
        assert main([command, str(self.STORAGE), "--standalone"]) == EXIT_OK
        assert "EngineHours" in capsys.readouterr().out


LAYOUT = EXAMPLES / "layout" / "project.ddd.json"
PLUGIN_FILE = (EXAMPLES / "plugins" / "ddd_layout.py").resolve()


class TestCheck:
    def test_consistent_project(self, capsys: pytest.CaptureFixture[str]) -> None:
        # The demo has not adopted ids, so 'missing-id' is silenced here; it is an adoption
        # nudge, not a consistency problem, and is not what this test is about.
        assert main(["check", str(DEMO), "-W", "missing-id=ignore"]) == EXIT_OK
        assert "are consistent" in capsys.readouterr().err

    def test_inconsistent_project(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["check", str(INCONSISTENT)]) == EXIT_FINDINGS
        captured = capsys.readouterr().err
        assert "multiple-producers" in captured
        assert "definition-mismatch" in captured
        assert "4 errors, 1 warning" in captured

    def test_json_output(self, capsys: pytest.CaptureFixture[str]) -> None:
        # The known 4 errors and 1 warning of this fixture are the point; the example has not
        # adopted ids, and that adoption nudge is not one of them.
        arguments = ["check", str(INCONSISTENT), "--format", "json", "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_FINDINGS
        payload = json.loads(capsys.readouterr().out)
        assert payload["summary"] == {"error": 4, "warning": 1, "info": 0}
        assert payload["diagnostics"][0]["check"] == "multiple-producers"
        assert payload["diagnostics"][0]["location"]["pointer"].startswith("component")

    def test_severity_override(self) -> None:
        arguments = [
            "check",
            str(INCONSISTENT),
            "-W",
            "multiple-producers=ignore",
            "-W",
            "definition-mismatch=ignore",
            "-W",
            "missing-producer=ignore",
            "-W",
            "local-conflict=ignore",
        ]
        assert main(arguments) == EXIT_OK

    def test_strict_promotes_warnings(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A project whose only finding is a warning: the flag is what changes the verdict.

        Written against a tree with a warning in it rather than against the demo, which is
        consistent - `ok: 23 variables in 4 components are consistent` with the flag and
        without it - so a run over the demo says `EXIT_OK` either way and would say it with
        the promotion deleted.
        """
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X")),
            },
        )
        root = str(tmp_path / "p.ddd.json")
        assert main(["check", root]) == EXIT_OK
        assert "1 warning" in capsys.readouterr().err
        assert main(["check", root, "--strict"]) == EXIT_FINDINGS
        promoted = capsys.readouterr().err
        assert "error[unused-output]" in promoted
        assert "1 error" in promoted

    def test_unknown_check_is_a_usage_error(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["check", str(DEMO), "-W", "nope=error"]) == EXIT_USAGE
        assert "unknown check 'nope'" in capsys.readouterr().err

    def test_unknown_severity_is_a_usage_error(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["check", str(DEMO), "-W", "unused-output=loud"]) == EXIT_USAGE
        assert "unknown severity" in capsys.readouterr().err

    def test_fixed_check_cannot_be_overridden(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["check", str(DEMO), "-W", "schema=ignore"]) == EXIT_USAGE
        assert "cannot be changed" in capsys.readouterr().err

    def test_missing_file(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["check", "does-not-exist.ddd.json"]) == EXIT_FINDINGS
        assert "file-not-found" in capsys.readouterr().err

    def test_warnings_alone_do_not_fail_the_check(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X")),
            },
        )
        assert main(["check", str(tmp_path / "p.ddd.json")]) == EXIT_OK
        captured = capsys.readouterr().err
        assert "unused-output" in captured
        assert "1 warning" in captured
        assert "are consistent" not in captured

    def test_an_instantiated_structure_with_an_unknown_member_type_still_reports(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The unknown-type finding survives the structure being instantiated.

        A declaration naming the broken structure must not crash with a KeyError, which would
        swallow every finding of the run: the instance is dropped from resolution and every command
        finishes with the finding on record.
        """
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": {
                    "types": [
                        {
                            "type": "struct",
                            "name": "Broken_t",
                            "members": [
                                {"name": "ghost", "member": "value", "typename": "Missing_t"}
                            ],
                        }
                    ]
                },
                "a.ddd.json": component("A", declare("output", "V", typename="Broken_t")),
            },
        )
        target = str(tmp_path / "p.ddd.json")
        assert main(["check", target]) == EXIT_FINDINGS
        assert "unknown-type" in capsys.readouterr().err
        assert main(["dump", target]) == EXIT_FINDINGS
        assert main(["list", target]) == EXIT_FINDINGS
        capsys.readouterr()


class TestGenerateAll:
    """``all`` means everything the project produces, the plugins' artefacts included."""

    def run(
        self,
        artefact: str,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        *extra: str,
    ) -> list[str]:
        renders_c = artefact != "a2l" and "c" not in extra
        templates = ["-t", str(TEMPLATES)] if renders_c else []
        arguments = ["generate", artefact, str(LAYOUT), "-o", str(tmp_path), *templates, *extra]
        assert main([*arguments, "-W", "missing-id=ignore", "--format", "json"]) == EXIT_OK
        return [
            Path(entry["path"]).name for entry in json.loads(capsys.readouterr().out)["generated"]
        ]

    def test_all_produces_the_plugins_artefact_after_the_built_in_ones(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        written = self.run("all", tmp_path, capsys)
        assert written[-1] == "ddd_layout.h"
        assert "ddd_globals.c" in written and "LayoutDevice.a2l" in written
        assert (tmp_path / "ddd_layout.h").is_file()

    @pytest.mark.parametrize("artefact", ["c", "a2l"])
    def test_a_single_built_in_artefact_runs_no_plugin(
        self, tmp_path: Path, artefact: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        written = self.run(artefact, tmp_path, capsys)
        assert "ddd_layout.h" not in written
        assert not (tmp_path / "ddd_layout.h").exists()

    def test_without_the_a2l_keeps_the_plugins_artefact(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """What a build asks for when the a2l is written later, once the addresses are known.

        Selecting the c artefact instead is the trap this option exists to avoid: it drops the
        plugins' artefacts along with the a2l, and says nothing about having done so.
        """
        written = self.run("all", tmp_path, capsys, "--without", "a2l")
        assert "ddd_layout.h" in written and "ddd_globals.c" in written
        assert "LayoutDevice.a2l" not in written
        assert (tmp_path / "ddd_layout.h").is_file()
        assert not (tmp_path / "LayoutDevice.a2l").exists()

    def test_without_the_c_keeps_the_a2l_and_the_plugins_artefact(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        written = self.run("all", tmp_path, capsys, "--without", "c")
        assert "LayoutDevice.a2l" in written and "ddd_layout.h" in written
        assert "ddd_globals.c" not in written

    @pytest.mark.parametrize(
        ("option", "value", "artefact"),
        [
            ("--address-map", "map.json", "a2l"),
            ("--byte-order", "big", "a2l"),
        ],
    )
    def test_an_option_of_a_subtracted_artefact_is_refused(
        self,
        tmp_path: Path,
        option: str,
        value: str,
        artefact: str,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Subtracting an artefact takes its options with it, rather than ignoring them.

        The address map is the one that matters: loading it is what a two-run build wants to
        avoid before the link, and a run that accepted and ignored it would also drop the
        address coverage check without saying so.
        """
        arguments = ["generate", "all", str(LAYOUT), "-o", str(tmp_path), "-t", str(TEMPLATES)]
        arguments += ["--without", artefact, option, value, "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_USAGE
        assert option in capsys.readouterr().err

    def test_a_run_left_with_nothing_to_write_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Subtracting both built-in artefacts from a project that provides no plugin artefact.

        Reporting success while writing nothing is what this whole option is about, so the one
        combination that would still do it is a usage error.
        """
        arguments = ["generate", "all", str(DEMO), "-o", str(tmp_path)]
        arguments += ["--without", "c", "--without", "a2l"]
        assert main(arguments) == EXIT_USAGE
        assert "would write nothing" in capsys.readouterr().err


VOCABULARY = EXAMPLES / "vocabulary" / "project.ddd.json"
MODULE_OPENING = '  /begin MODULE DemoDevice "'


class TestWhatTheForceHelpSays:
    """The help is where a build author looks before asking for the outputs anyway."""

    def test_the_generate_help_says_force_cannot_write_what_was_never_resolved(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``--force`` writes what the analysis resolved; a file that cannot be read or does not
        fit its format leaves no dictionary, and the help is where a build author looks."""
        with pytest.raises(SystemExit):
            main(["generate", "all", "--help"])
        said = " ".join(capsys.readouterr().out.split())
        assert "generate in spite of the errors of the analysis" in said
        assert "a file that cannot be read or checked against its format leaves nothing" in said


class TestTheA2lModuleFragment:
    """``--a2l-module-fragment``: a project's file pasted at the head of the ``MODULE``."""

    FRAGMENT = '/begin A2ML\n  block "IF_DATA" taggedunion if_data {\n  };\n/end A2ML\n'

    def fragment(self, tmp_path: Path, text: str = FRAGMENT) -> Path:
        path = tmp_path / "module.a2l"
        path.write_text(text, encoding="utf-8")
        return path

    @pytest.mark.parametrize("addresses", [False, True], ids=["before-the-link", "after-the-link"])
    def test_the_fragment_is_once_the_head_of_the_module_with_or_without_a_map(
        self, addresses: bool, tmp_path: Path
    ) -> None:
        """The run before the link writes the a2l with no address source; the one after it
        reads a map. Both write the file the same way round the fragment."""
        arguments = ["generate", "a2l", str(DEMO), "-o", str(tmp_path / "gen")]
        arguments += ["--a2l-module-fragment", str(self.fragment(tmp_path))]
        if addresses:
            (tmp_path / "map.json").write_text('{"ValueE": "0x20001000"}', encoding="utf-8")
            arguments += ["--address-map", str(tmp_path / "map.json")]
        assert main(arguments) == EXIT_OK
        content = (tmp_path / "gen" / "DemoDevice.a2l").read_text(encoding="utf-8")
        assert content.count(self.FRAGMENT) == 1
        assert content.count("/begin A2ML") == 1
        head = content.index(MODULE_OPENING)
        assert content.index(self.FRAGMENT) == content.index("\n", head) + 1
        assert content.index(self.FRAGMENT) < content.index("/begin MOD_COMMON")
        assert content.index("/end MOD_COMMON") < content.index("/end MODULE")
        assert content.index(self.FRAGMENT) < content.index("/end MODULE")
        assert ("ECU_ADDRESS 0x20001000" in content) is addresses

    def test_all_hands_it_to_the_a2l_alone(self, tmp_path: Path) -> None:
        arguments = ["generate", "all", str(LAYOUT), "-o", str(tmp_path / "gen")]
        arguments += ["-t", str(TEMPLATES), "-W", "missing-id=ignore"]
        arguments += ["--a2l-module-fragment", str(self.fragment(tmp_path))]
        assert main(arguments) == EXIT_OK
        written = {
            path.name: path.read_text(encoding="utf-8") for path in (tmp_path / "gen").iterdir()
        }
        assert [name for name, text in written.items() if "/begin A2ML" in text] == [
            "LayoutDevice.a2l"
        ]

    def test_the_c_artefact_does_not_take_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = ["generate", "c", str(DEMO), "-o", str(tmp_path / "gen"), "-t", str(TEMPLATES)]
        with pytest.raises(SystemExit) as refused:
            main([*arguments, "--a2l-module-fragment", str(self.fragment(tmp_path))])
        assert refused.value.code == EXIT_USAGE
        assert "--a2l-module-fragment" in capsys.readouterr().err

    def test_a_subtracted_a2l_takes_the_option_with_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = ["generate", "all", str(LAYOUT), "-o", str(tmp_path / "gen")]
        arguments += ["-t", str(TEMPLATES), "--without", "a2l", "-W", "missing-id=ignore"]
        arguments += ["--a2l-module-fragment", str(self.fragment(tmp_path))]
        assert main(arguments) == EXIT_USAGE
        assert capsys.readouterr().err == (
            "ddd: --a2l-module-fragment belongs to the a2l artefact, left out by --without\n"
        )

    def test_the_help_offers_it(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit):
            main(["generate", "a2l", "--help"])
        assert "--a2l-module-fragment" in capsys.readouterr().out

    def test_a_missing_file_is_named(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        missing = tmp_path / "nosuch.a2l"
        arguments = ["generate", "a2l", str(DEMO), "-o", str(tmp_path / "gen")]
        assert main([*arguments, "--a2l-module-fragment", str(missing)]) == EXIT_USAGE
        assert capsys.readouterr().err.endswith(
            f"ddd: cannot read the a2l module fragment '{missing.as_posix()}': "
            "No such file or directory\n"
        )
        assert not (tmp_path / "gen").exists()

    def test_a_file_that_is_not_utf_8_is_named(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """What Windows PowerShell's ``>`` writes, as for the address map."""
        path = tmp_path / "module.a2l"
        path.write_bytes(b"\xff\xfe" + "/begin A2ML".encode("utf-16-le"))
        arguments = ["generate", "a2l", str(DEMO), "-o", str(tmp_path / "gen")]
        assert main([*arguments, "--a2l-module-fragment", str(path)]) == EXIT_USAGE
        assert capsys.readouterr().err.endswith(
            f"ddd: the a2l module fragment '{path.as_posix()}' is not UTF-8 text, and Windows "
            "PowerShell's > writes UTF-16; write the fragment as UTF-8\n"
        )
        assert not (tmp_path / "gen").exists()

    def test_a_second_mod_par_is_a_usage_error_naming_the_fragment(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = self.fragment(tmp_path, '/begin MOD_PAR "ecu"\n  EPK "EPROM1"\n/end MOD_PAR\n')
        arguments = ["generate", "a2l", str(VOCABULARY), "-o", str(tmp_path / "gen")]
        assert main([*arguments, "--a2l-module-fragment", str(path)]) == EXIT_USAGE
        assert capsys.readouterr().err.endswith(
            f"ddd: the a2l module fragment '{path.as_posix()}' holds a MOD_PAR, and the named "
            "constants of this project make ddd write one: ASAP2 allows one MOD_PAR in a "
            "MODULE, so a project that declares a named constant cannot carry EPK, ADDR_EPK "
            "or MEMORY_SEGMENT through the fragment\n"
        )
        assert not (tmp_path / "gen").exists()


class TestGenerateOwnsItsOutputDirectory:
    """What a run wrote once and no longer writes, the next run takes back.

    A component that leaves a project - dropped from the link graph, renamed, compiled out -
    stops being rendered, and its header would otherwise stay behind on every component's include
    path, where a translation unit would go on compiling against the interface of a component the
    image no longer contains. A build system cannot clean it either: the per-component names
    are the ones it does not know at configure time.
    """

    def project(self, tree: Path, *components: str) -> list[str]:
        """The arguments of a ``generate all`` over a project of one component per name."""
        write_tree(
            tree,
            {
                "project.ddd.json": project(
                    "P", *(f"{name.lower()}.ddd.json" for name in components)
                ),
                **{
                    f"{name.lower()}.ddd.json": component(name, declare("local", f"{name}Value"))
                    for name in components
                },
            },
        )
        return [
            "generate",
            "all",
            str(tree / "project.ddd.json"),
            "-o",
            str(tree / "gen"),
            "-t",
            str(TEMPLATES),
        ]

    def test_a_header_of_a_component_that_is_gone_is_removed_and_said(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(self.project(tree, "A", "B")) == EXIT_OK
        assert (tree / "gen" / "B.h").is_file()
        capsys.readouterr()
        assert main(self.project(tree, "A")) == EXIT_OK
        assert not (tree / "gen" / "B.h").exists()
        assert (tree / "gen" / "A.h").is_file()
        shown = re.escape((tree / "gen" / "B.h").as_posix())
        assert re.search(rf"^removed\s+{shown}$", capsys.readouterr().err, re.M)

    def test_json_reports_the_removal_beside_the_files_written(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(self.project(tree, "A", "B")) == EXIT_OK
        capsys.readouterr()
        assert main([*self.project(tree, "A"), "--format", "json"]) == EXIT_OK
        generated = json.loads(capsys.readouterr().out)["generated"]
        removed = (tree / "gen" / "B.h").as_posix()
        assert {"path": removed, "status": "removed"} in generated

    def test_a_dry_run_says_what_it_would_remove_and_removes_nothing(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(self.project(tree, "A", "B")) == EXIT_OK
        capsys.readouterr()
        assert main([*self.project(tree, "A"), "--dry-run"]) == EXIT_OK
        shown = re.escape((tree / "gen" / "B.h").as_posix())
        assert re.search(rf"^would remove {shown}$", capsys.readouterr().err, re.M)
        assert (tree / "gen" / "B.h").is_file()

    @pytest.mark.parametrize(
        ("options", "left"),
        [
            pytest.param([], "it is left", id="a run"),
            pytest.param(["--dry-run"], "it would be left", id="a dry run"),
        ],
    )
    def test_a_header_holding_other_bytes_is_left_and_named_in_a_note(
        self, tree: Path, options: list[str], left: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A file DDD recorded that no longer holds the bytes recorded for it - here a header
        written by hand where the generated one was - is no longer DDD's to take back: the run
        leaves it, and a note names it, after the files written. The note says what is known, and
        nothing of why the bytes differ."""
        assert main(self.project(tree, "A", "B")) == EXIT_OK
        header = tree / "gen" / "B.h"
        header.write_text("mine\n", encoding="utf-8")
        capsys.readouterr()
        assert main([*self.project(tree, "A"), *options]) == EXIT_OK
        assert header.read_text(encoding="utf-8") == "mine\n"
        said = capsys.readouterr().err.splitlines()
        assert said[-1] == (
            f"note: '{header.as_posix()}' does not hold the bytes ddd recorded for it, or cannot "
            f"be read: {left} in place, and no longer recorded"
        )
        assert not any(line.startswith(("removed", "would remove")) for line in said)

    def test_json_reports_a_changed_header_as_kept(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Under ``generated``, beside a file removed: what became of each file the run weighed."""
        assert main(self.project(tree, "A", "B")) == EXIT_OK
        header = tree / "gen" / "B.h"
        header.write_text("mine\n", encoding="utf-8")
        capsys.readouterr()
        assert main([*self.project(tree, "A"), "--format", "json"]) == EXIT_OK
        generated = json.loads(capsys.readouterr().out)["generated"]
        assert generated[-1] == {"path": header.as_posix(), "status": "kept"}
        assert header.read_text(encoding="utf-8") == "mine\n"

    def taken_since(self, base: Path) -> list[str]:
        """The arguments of a ``generate c`` into its own template directory, which holds a header
        an earlier run rendered there, ``defs.h``, and a template that takes it. The template of
        ``defs.h`` is gone since, as when somebody goes on by hand from what DDD made once."""
        self.project(base, "A")
        write_tree(base, {"t/defs.h.jinja2": "#define ROWS 4\n"})
        project_path, templates = (base / "project.ddd.json").as_posix(), (base / "t").as_posix()
        arguments = ["generate", "c", project_path, "-t", templates, "-o", templates]
        assert main(arguments) == EXIT_OK
        (base / "t/defs.h.jinja2").unlink()
        write_tree(base, {"t/{component}.h.jinja2": "{% include 'defs.h' %}\n"})
        return arguments

    @pytest.mark.parametrize("edited", [False, True], ids=["as-generated", "edited-since"])
    @pytest.mark.parametrize(
        ("options", "left"),
        [
            pytest.param([], "it is left", id="a run"),
            pytest.param(["--dry-run"], "it would be left", id="a dry run"),
        ],
    )
    def test_a_header_a_template_takes_is_left_and_named_in_a_note(
        self,
        tree: Path,
        options: list[str],
        left: str,
        edited: bool,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """What a run read is a source of the project's, whoever wrote it: taken back, it made the
        next run fail for want of it. It is left in place, a note says why, and the next run,
        which reads it again, says nothing of it. The note is the same for one edited since."""
        monkeypatch.chdir(tree)
        arguments = self.taken_since(Path())
        if edited:
            Path("t/defs.h").write_text("#define ROWS 5\n", encoding="utf-8")
        held = Path("t/defs.h").read_bytes()
        capsys.readouterr()
        assert main([*arguments, *options]) == EXIT_OK
        said = capsys.readouterr().err.splitlines()
        assert said[-1] == (
            f"note: 't/defs.h' is a file this run read: {left} in place, and no longer recorded"
        )
        assert not any(line.startswith(("removed", "would remove")) for line in said)
        assert Path("t/defs.h").read_bytes() == held
        if not options:
            assert main(arguments) == EXIT_OK
            assert "defs.h" not in capsys.readouterr().err
            assert Path("t/defs.h").read_bytes() == held

    def test_json_reports_a_header_a_template_takes_as_kept(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = self.taken_since(tree)
        capsys.readouterr()
        assert main([*arguments, "--format", "json"]) == EXIT_OK
        generated = json.loads(capsys.readouterr().out)["generated"]
        assert generated[-1] == {"path": (tree / "t/defs.h").as_posix(), "status": "kept"}
        assert (tree / "t/defs.h").is_file()

    def test_a_module_a_plugin_imports_is_left(
        self, importable: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A table a run rendered as python once, and a plugin of the project imports since."""
        self.project(importable, "A")
        write_tree(importable, {"t/table.py.jinja2": "ROWS = 4\n", "t/unused.py.jinja2": "X = 1\n"})
        base = importable.as_posix()
        arguments = ["generate", "c", f"{base}/project.ddd.json", "-t", f"{base}/t", "-o", base]
        assert main(arguments) == EXIT_OK
        plugin = "import table\nfrom ddd.plugins import Plugin\nPLUGIN = Plugin(name='plug')\n"
        named = project("P", "a.ddd.json", plugins=["plug.py"])
        write_tree(importable, {"plug.py": plugin, "project.ddd.json": named})
        for template in ("table.py.jinja2", "unused.py.jinja2"):
            (importable / "t" / template).unlink()
        write_tree(importable, {"t/{component}.h.jinja2": "x\n"})
        capsys.readouterr()
        assert main(arguments) == EXIT_OK
        said = capsys.readouterr().err.splitlines()
        assert said[-2:] == [
            f"removed     {base}/unused.py",
            f"note: '{base}/table.py' is a file this run read: it is left in place, and no longer "
            f"recorded",
        ]
        assert (importable / "table.py").is_file()
        assert not (importable / "unused.py").exists()

    def test_a_file_the_run_never_wrote_is_left_where_it_is(self, tree: Path) -> None:
        """Only the files this tool wrote are ever removed: whatever else a project keeps
        beside them - a checked-in header, a note, an object file - is not ours to delete."""
        assert main(self.project(tree, "A", "B")) == EXIT_OK
        foreign = tree / "gen" / "notes.txt"
        foreign.write_text("mine\n", encoding="utf-8")
        assert main(self.project(tree, "A")) == EXIT_OK
        assert foreign.read_text(encoding="utf-8") == "mine\n"

    def test_a_file_that_cannot_be_removed_is_named_as_a_removal(
        self, tree: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Held open, or read only: the run fails naming the file it was deleting.  "cannot
        write" about a file being deleted would read as the opposite of what happened."""
        assert main(self.project(tree, "A", "B")) == EXIT_OK
        real_unlink = Path.unlink

        def refuse(path: Path, **keywords: Any) -> None:
            if path.name == "B.h":
                raise OSError(errno.EACCES, "Access is denied", str(path))
            real_unlink(path, **keywords)

        monkeypatch.setattr(Path, "unlink", refuse)
        assert main(self.project(tree, "A")) == EXIT_USAGE
        shown = (tree / "gen" / "B.h").as_posix()
        assert f"cannot remove '{shown}': Access is denied" in capsys.readouterr().err

    def test_the_a2l_run_of_a_two_run_build_keeps_the_c_the_image_was_built_from(
        self, tree: Path
    ) -> None:
        """``ddd generate a2l`` into the directory a ``generate all`` filled regenerates the
        a2l "without touching the sources the image was built from": a run weighs the stale
        files of the artefacts it produced and of no others."""
        assert main(self.project(tree, "A", "B")) == EXIT_OK
        arguments = ["generate", "a2l", str(tree / "project.ddd.json"), "-o", str(tree / "gen")]
        assert main(arguments) == EXIT_OK
        assert (tree / "gen" / "B.h").is_file()
        assert (tree / "gen" / "ddd_globals.c").is_file()


class TestGenerate:
    def test_writes_every_artefact(self, tmp_path: Path) -> None:
        output = tmp_path / "gen"
        assert (
            main(["generate", "all", str(DEMO), "-o", str(output), "-t", str(TEMPLATES)]) == EXIT_OK
        )
        names = sorted(path.name for path in output.iterdir())
        assert names == [
            # The record of what the run wrote here, so that the next one can take back what
            # it no longer writes; every other name is an artefact.
            MANIFEST_NAME,
            "Controller.h",
            "DemoDevice.a2l",
            "EventLogger.h",
            "SensorHub.h",
            "UserInterface.h",
            "ddd_globals.c",
            "ddd_globals.h",
            "ddd_types.h",
        ]

    def test_is_idempotent(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        output = tmp_path / "gen"
        main(["generate", "all", str(DEMO), "-o", str(output), "-t", str(TEMPLATES)])
        capsys.readouterr()
        # An unchanged file is left alone, not rewritten in place, so a rerun that changes
        # nothing leaves its mtime exactly as the first run left it. Stamped to a sentinel
        # well in the past, rather than read straight after the first run, because two runs
        # close enough together can land on the same clock tick and match by coincidence even
        # when the second one did rewrite the file - a rewrite would replace the sentinel
        # with a fresh time, which is what makes this a real check rather than a flaky one.
        generated = output / "ddd_globals.c"
        stamp = generated.stat().st_mtime_ns - 10**10
        os.utime(generated, ns=(stamp, stamp))
        main(["generate", "all", str(DEMO), "-o", str(output), "-t", str(TEMPLATES)])
        assert "unchanged" in capsys.readouterr().err
        assert generated.stat().st_mtime_ns == stamp

    def test_the_a2l_artefact_writes_the_a2l_and_nothing_else(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The second run of a build regenerates the a2l once the linker has decided the
        addresses; `generate a2l` says so, needing no templates and reporting no c."""
        addresses = tmp_path / "addresses.json"
        addresses.write_text('{"ValueE": "0x20001000"}', encoding="utf-8")
        output = tmp_path / "gen"
        arguments = ["generate", "a2l", str(DEMO), "-o", str(output)]
        assert main([*arguments, "--address-map", str(addresses)]) == EXIT_OK
        assert [path.name for path in output.iterdir() if path.name != MANIFEST_NAME] == [
            "DemoDevice.a2l"
        ]
        assert "ECU_ADDRESS 0x20001000" in (output / "DemoDevice.a2l").read_text(encoding="utf-8")
        assert "unchanged" not in capsys.readouterr().err

    @pytest.mark.parametrize("artefact", ["c", "all"])
    def test_whatever_renders_c_requires_the_template_directory(
        self, artefact: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """There is no fallback to relax, only a difference in where the refusal comes from.

        ``c`` cannot be anything but a c run, so its parser demands the directory. ``all`` can
        subtract the c, so it is asked for once the subtraction has been applied - which is why
        the one refuses before parsing finishes and the other after.
        """
        arguments = ["generate", artefact, str(DEMO), "-o", str(tmp_path / "gen")]
        if artefact == "all":
            assert main(arguments) == EXIT_USAGE
        else:
            with pytest.raises(SystemExit) as exit_code:
                main(arguments)
            assert exit_code.value.code == EXIT_USAGE
        assert "-t/--template-dir" in capsys.readouterr().err

    @pytest.mark.parametrize("artefact", ["c", "all"])
    def test_const_inputs_is_refused_with_the_release_that_removed_it(
        self, artefact: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        output = tmp_path / "gen"
        arguments = ["generate", artefact, str(DEMO), "-t", str(TEMPLATES), "-o", str(output)]
        assert main([*arguments, "--const-inputs"]) == EXIT_USAGE
        captured = capsys.readouterr()
        assert captured.err == (
            "ddd: --const-inputs was removed in 0.12.0: the header it wrote declared an input "
            "const while the input's definition is not const. C leaves such a pair of "
            "declarations undefined, so an optimising compiler may hand the reader a stale "
            "value. Generate the headers without it.\n"
        )
        assert captured.out == ""
        assert not output.exists()

    def test_const_inputs_is_not_offered_by_the_help(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            main(["generate", "c", "--help"])
        assert "const-inputs" not in capsys.readouterr().out

    def test_the_a2l_artefact_refuses_the_options_of_the_c_one(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Each artefact carries only its own options, so handing the a2l run a template
        directory is a contradiction the parser itself reports, not an ignored no-op."""
        arguments = ["generate", "a2l", str(DEMO), "-o", str(tmp_path / "gen")]
        with pytest.raises(SystemExit) as exit_code:
            main([*arguments, "-t", str(TEMPLATES)])
        assert exit_code.value.code == EXIT_USAGE
        assert "unrecognized arguments" in capsys.readouterr().err

    def test_the_artefact_is_not_optional(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A bare `ddd generate PROJECT` predates the artefacts; the error names them.

        Asserted as three names in the message rather than as one spelling of the list,
        because the spelling is argparse's and it moves: 3.13 writes ``choose from 'c',
        'a2l', 'all'`` and 3.12.14 writes ``choose from c, a2l, all``. Both name the three
        artefacts, which is the whole of what this command promises the reader.
        """
        with pytest.raises(SystemExit) as exit_code:
            main(["generate", str(DEMO), "-o", str(tmp_path / "gen"), "-t", str(TEMPLATES)])
        assert exit_code.value.code == EXIT_USAGE
        reported = capsys.readouterr().err
        assert "invalid choice" in reported
        offered = reported.split("choose from", 1)[1]
        assert all(artefact in offered for artefact in ("c", "a2l", "all"))

    def test_refuses_an_inconsistent_project(self, tmp_path: Path) -> None:
        output = tmp_path / "gen"
        assert (
            main(["generate", "all", str(INCONSISTENT), "-o", str(output), "-t", str(TEMPLATES)])
            == EXIT_FINDINGS
        )
        assert not output.exists()

    def test_refuses_an_array_too_large_to_carry(self, tmp_path: Path) -> None:
        """A billion elements with a scalar ``init`` would be a run that never came back.

        ``initializer_of`` broadcasts the scalar over the shape and renders one literal per element,
        so this project would produce no file and no message for as long as anybody cared to wait.
        The analysis refuses the array, and `schema` is an error, so the run stops before any
        backend is asked for anything - and ``--force``, which generates over findings, writes the
        header without the declaration, because a refused declaration is not in the dictionary at
        all.
        """
        write_tree(
            tmp_path,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "HugeArray", dimensions=[1000000000], init=0)
                ),
            },
        )
        root = str(tmp_path / "project.ddd.json")
        output = tmp_path / "gen"
        arguments = ["generate", "c", root, "-o", str(output), "-t", str(TEMPLATES)]
        assert main(arguments) == EXIT_FINDINGS
        assert not output.exists()
        assert main([*arguments, "--force"]) == EXIT_FINDINGS
        assert "HugeArray" not in (output / "ddd_globals.c").read_text(encoding="utf-8")

    def test_refuses_a_map_too_large_to_carry(self, tmp_path: Path) -> None:
        """Each axis is within the element cap on its own; their product, a map's whole
        shape, is not - and a scalar ``init`` would have broadcast that product the same
        way one over a plain array's dimensions does, so the run has to stop before
        ``generate c`` is asked to write anything.
        """
        write_tree(
            tmp_path,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Ax", "uint16", kind="axis", size=5000),
                    declare("local", "Ay", "uint16", kind="axis", size=5000),
                    declare("local", "M", "uint16", kind="map", x_axis="Ax", y_axis="Ay", init=0),
                ),
            },
        )
        root = str(tmp_path / "project.ddd.json")
        output = tmp_path / "gen"
        arguments = ["generate", "c", root, "-o", str(output), "-t", str(TEMPLATES)]
        assert main(arguments) == EXIT_FINDINGS
        assert not output.exists()

    def test_force_generates_anyway(self, tmp_path: Path) -> None:
        output = tmp_path / "gen"
        assert (
            main(
                [
                    "generate",
                    "all",
                    str(INCONSISTENT),
                    "-o",
                    str(output),
                    "-t",
                    str(TEMPLATES),
                    "--force",
                ]
            )
            == EXIT_FINDINGS
        )
        assert (output / "ddd_globals.c").is_file()

    def test_dry_run(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        output = tmp_path / "gen"
        assert (
            main(
                ["generate", "all", str(DEMO), "-o", str(output), "-t", str(TEMPLATES), "--dry-run"]
            )
            == EXIT_OK
        )
        assert "would write" in capsys.readouterr().err
        assert not output.exists()

    def test_the_templates_decide_what_the_files_are_called(self, tmp_path: Path) -> None:
        """Renaming a template renames what it generates; there is no prefix option."""
        templates = tmp_path / "templates"
        templates.mkdir()
        (templates / "device_globals.c.jinja2").write_text(
            "/* {{ model.project }} */\n", encoding="utf-8"
        )
        output = tmp_path / "gen"
        main(["generate", "c", str(DEMO), "-o", str(output), "-t", str(templates)])
        assert (output / "device_globals.c").is_file()
        assert not (output / "ddd_globals.c").exists()
        assert not list(output.glob("*.a2l"))

    def test_the_templates_are_rendered_in_the_order_of_their_names(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A run renders the templates of its directory, and reports the files they make, in
        the order of their names, whatever order the directory lists them in. A directory keeps
        an order of its own, the newest entry first on some disks and by a hash of the name on
        others, and the six are written here in an order that is neither their names' nor its
        reverse."""
        templates = tmp_path / "templates"
        templates.mkdir()
        for stem in ["mike.h", "alpha.c", "zulu.h", "bravo.h", "yankee.c", "charlie.c"]:
            (templates / f"{stem}.jinja2").write_text(
                "/* {{ model.project }} */\n", encoding="utf-8"
            )
        arguments = ["generate", "c", str(DEMO), "-o", str(tmp_path / "gen"), "-t", str(templates)]
        assert main([*arguments, "--format", "json"]) == EXIT_OK
        generated = json.loads(capsys.readouterr().out)["generated"]
        assert [Path(entry["path"]).name for entry in generated] == [
            "alpha.c",
            "bravo.h",
            "charlie.c",
            "mike.h",
            "yankee.c",
            "zulu.h",
        ]

    def test_a_template_directory_with_nothing_to_render(self, tmp_path: Path) -> None:
        templates = tmp_path / "templates"
        templates.mkdir()
        (templates / "_helper.jinja2").write_text("{% macro x() %}{% endmacro %}", encoding="utf-8")
        arguments = [
            "generate",
            "all",
            str(DEMO),
            "-o",
            str(tmp_path / "gen"),
            "-t",
            str(templates),
        ]
        assert main(arguments) == EXIT_USAGE

    def broken_template(self, tmp_path: Path, content: str) -> list[str]:
        """A template directory holding one broken template, and the arguments to render it."""
        templates = tmp_path / "templates"
        templates.mkdir()
        (templates / "ddd_globals.c.jinja2").write_text(content, encoding="utf-8")
        output = str(tmp_path / "gen")
        return ["generate", "c", str(DEMO), "-o", output, "-t", str(templates)]

    def test_a_template_naming_nothing_the_model_has_is_a_usage_error(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The templates are the project's own files, so a typo in one is reported like any
        other input mistake - one line naming the template - not as a jinja traceback."""
        arguments = self.broken_template(tmp_path, "/* fine */\n/* {{ model.prjoect }} */\n")
        assert main(arguments) == EXIT_USAGE
        err = capsys.readouterr().err
        assert "ddd: cannot render template 'ddd_globals.c.jinja2', line 2" in err
        assert "prjoect" in err
        assert "Traceback" not in err

    def test_a_template_that_does_not_parse_is_a_usage_error(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = self.broken_template(tmp_path, "line one\n{% if %}\n")
        assert main(arguments) == EXIT_USAGE
        err = capsys.readouterr().err
        assert "ddd: cannot render template 'ddd_globals.c.jinja2', line 2" in err
        assert "Traceback" not in err

    def test_a_template_raising_a_bare_exception_is_a_usage_error(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Not every mistake a template's own body makes is one jinja wraps as a
        ``TemplateError`` - dividing by zero raises a bare ``ZeroDivisionError`` - and it is no
        less the template author's mistake for that: reported the same one line, not as a
        python traceback through jinja, a library the author never imported."""
        arguments = self.broken_template(tmp_path, "/* fine */\n/* {{ 1 / 0 }} */\n")
        assert main(arguments) == EXIT_USAGE
        err = capsys.readouterr().err
        expected = "ddd: cannot render template 'ddd_globals.c.jinja2', line 2: division by zero"
        assert expected in err
        assert "Traceback" not in err

    def test_a_template_raising_a_bare_exception_from_a_filter_names_the_template_too(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = self.broken_template(
            tmp_path, "/* fine */\n/* {{ model.groups | length + 'x' }} */\n"
        )
        assert main(arguments) == EXIT_USAGE
        err = capsys.readouterr().err
        assert "ddd: cannot render template 'ddd_globals.c.jinja2', line 2:" in err
        assert "unsupported operand type(s) for +: 'int' and 'str'" in err
        assert "Traceback" not in err

    def test_a_component_template_error_names_the_component(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A ``{component}`` template renders once per component, over data that differs per
        render, so the one line says which component's render failed."""
        templates = tmp_path / "templates"
        templates.mkdir()
        (templates / "{component}.h.jinja2").write_text(
            "/* fine */\n/* {{ header.nonsense }} */\n", encoding="utf-8"
        )
        write_tree(
            tmp_path,
            {
                "project.ddd.json": project("P", "beta.ddd.json"),
                "beta.ddd.json": component("Beta", declare("local", "X")),
            },
        )
        arguments = [
            "generate",
            "c",
            str(tmp_path / "project.ddd.json"),
            "-o",
            str(tmp_path / "gen"),
            "-t",
            str(templates),
        ]
        assert main(arguments) == EXIT_USAGE
        err = capsys.readouterr().err
        expected = "cannot render template '{component}.h.jinja2' for component 'Beta', line 2"
        assert f"ddd: {expected}" in err
        assert "Traceback" not in err

    def test_a_dropped_declaration_is_absent_from_every_artefact(self, tmp_path: Path) -> None:
        """unknown-constant relaxed to a warning: per the spec a warnings-only run is clean,
        the artefacts are written, and the dropped axis - with the curve over it, dropped
        along quietly - is simply absent from the headers and the a2l."""
        write_tree(
            tmp_path,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "GoneAxis", kind="axis", size="NOPE", datatype="uint16"),
                    declare("local", "GoneCurve", kind="curve", axis="GoneAxis", datatype="uint16"),
                    declare("local", "KeptValue"),
                ),
            },
        )
        output = tmp_path / "gen"
        arguments = [
            "generate",
            "all",
            str(tmp_path / "project.ddd.json"),
            "-o",
            str(output),
            "-t",
            str(TEMPLATES),
            "-W",
            "unknown-constant=warning",
        ]
        assert main(arguments) == EXIT_OK
        generated = {path.name: path.read_text(encoding="utf-8") for path in output.iterdir()}
        assert "KeptValue" in generated["A.h"]
        assert "KeptValue" in generated["ddd_globals.c"]
        for content in generated.values():
            assert "GoneAxis" not in content
            assert "GoneCurve" not in content

    def test_force_generates_through_every_kind_of_dropped_declaration(
        self, tmp_path: Path
    ) -> None:
        """Every way a declaration can be dropped, stacked into one project: an unknown
        member type, a type cycle, a poisoned member dimension, an unknown declaration
        dimension, a curve over the dropped axis, and an init on a structure. ``--force``
        still writes the artefacts, without the dropped objects and without a traceback."""
        write_tree(
            tmp_path,
            {
                "project.ddd.json": project("P", "types.ddd.json", "a.ddd.json"),
                "types.ddd.json": {
                    "types": [
                        {
                            "type": "struct",
                            "name": "Bad_t",
                            "members": [
                                {
                                    "name": "a",
                                    "member": "value",
                                    "datatype": "uint8",
                                    "conversion": {},
                                    "dimensions": ["NOPE"],
                                }
                            ],
                        },
                        {
                            "type": "struct",
                            "name": "Cyc_t",
                            "members": [{"name": "b", "member": "value", "typename": "Cyc2_t"}],
                        },
                        {
                            "type": "struct",
                            "name": "Cyc2_t",
                            "members": [{"name": "c", "member": "value", "typename": "Cyc_t"}],
                        },
                        {
                            "type": "struct",
                            "name": "Ghostly_t",
                            "members": [{"name": "d", "member": "value", "typename": "Ghost_t"}],
                        },
                        {
                            "type": "struct",
                            "name": "Fine_t",
                            "members": [
                                {
                                    "name": "e",
                                    "member": "value",
                                    "datatype": "uint8",
                                    "conversion": {},
                                }
                            ],
                        },
                    ]
                },
                "a.ddd.json": component(
                    "A",
                    declare("local", "GonePoisoned", typename="Bad_t"),
                    declare("local", "GoneCyclic", typename="Cyc_t"),
                    declare("local", "GoneGhostly", typename="Ghostly_t"),
                    declare("local", "GoneAxis", kind="axis", size="NOPE2", datatype="uint16"),
                    declare("local", "GoneCurve", kind="curve", axis="GoneAxis", datatype="uint16"),
                    declare("local", "GoneDims", dimensions=["NOPE3"]),
                    declare("local", "GoneInit", typename="Fine_t", init=1),
                    declare("local", "KeptValue"),
                ),
            },
        )
        output = tmp_path / "gen"
        arguments = [
            "generate",
            "all",
            str(tmp_path / "project.ddd.json"),
            "-o",
            str(output),
            "-t",
            str(TEMPLATES),
            "--force",
        ]
        assert main(arguments) == EXIT_FINDINGS
        generated = {path.name: path.read_text(encoding="utf-8") for path in output.iterdir()}
        assert "KeptValue" in generated["A.h"]
        for content in generated.values():
            assert "Gone" not in content

    def test_address_map(self, tmp_path: Path) -> None:
        addresses = tmp_path / "addresses.json"
        addresses.write_text('{"ValueE": "0x20001000"}', encoding="utf-8")
        output = tmp_path / "gen"
        main(
            [
                "generate",
                "all",
                str(DEMO),
                "-o",
                str(output),
                "-t",
                str(TEMPLATES),
                "--address-map",
                str(addresses),
            ]
        )
        assert "ECU_ADDRESS 0x20001000" in (output / "DemoDevice.a2l").read_text(encoding="utf-8")

    def test_a_symbol_the_address_map_leaves_out_is_reported(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Address zero is what a missing entry silently became, on every object at once.

        The map is written by a linker script or a patch tool against the names of one build,
        so a renamed variable or a stale file covers some of the objects and not the rest -
        and the a2l that comes out points a calibration tool at 0x00000000 without anything
        in the run saying so.
        """
        addresses = tmp_path / "addresses.json"
        addresses.write_text('{"ValueE": "0x20001000"}', encoding="utf-8")
        code = main(
            [
                "generate",
                "a2l",
                str(DEMO),
                "-o",
                str(tmp_path / "gen"),
                "--address-map",
                str(addresses),
            ]
        )
        captured = capsys.readouterr().err
        assert code == EXIT_OK
        assert "address-missing" in captured
        assert "ValueE" not in captured.split("address-missing", 1)[1].splitlines()[0]

    def a2l_symbols(self, written: str) -> list[str]:
        """Every record of an emitted a2l, read back out of the file it was written to.

        Read rather than asked for, so that what the check compares against is the file a
        calibration tool would open and not a second opinion from the same function.
        """
        wanted = [["/begin", kind] for kind in ("MEASUREMENT", "CHARACTERISTIC", "AXIS_PTS")]
        return [line.split()[2] for line in written.splitlines() if line.split()[:2] in wanted]

    def test_an_empty_address_map_is_a_first_run_and_not_a_hole(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The two-run flow seeds ``{}`` before anything has linked, and STRICT rides along.

        A map that names some objects and not others has a hole in it; a map that names
        nothing is the run a build makes before it has addresses, and a strict first build
        that failed on it could never reach the second run that fills the map.
        """
        addresses = tmp_path / "addresses.json"
        addresses.write_text("{}", encoding="utf-8")
        code = main(
            [
                "generate",
                "a2l",
                str(DEMO),
                "-o",
                str(tmp_path / "gen"),
                "--address-map",
                str(addresses),
                "--strict",
            ]
        )
        captured = capsys.readouterr().err
        assert code == EXIT_OK, captured
        assert "address-missing" not in captured
        written = (tmp_path / "gen" / "DemoDevice.a2l").read_text(encoding="utf-8")
        assert "ValueG" in self.a2l_symbols(written), "no link has told what the build holds"

    def test_a_complete_address_map_is_not_reported(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        addresses = tmp_path / "addresses.json"
        output = tmp_path / "gen"
        assert main(["generate", "a2l", str(DEMO), "-o", str(output)]) == EXIT_OK
        symbols = self.a2l_symbols((output / "DemoDevice.a2l").read_text(encoding="utf-8"))
        assert symbols, "the demo project has records to address"
        addresses.write_text(json.dumps(dict.fromkeys(symbols, "0x20001000")), encoding="utf-8")
        capsys.readouterr()
        code = main(
            [
                "generate",
                "a2l",
                str(DEMO),
                "-o",
                str(tmp_path / "gen2"),
                "--address-map",
                str(addresses),
                "--strict",
            ]
        )
        assert code == EXIT_OK
        assert "address-missing" not in capsys.readouterr().err

    def a_map_of_the_demo_built_without_feature_x(
        self, tmp_path: Path, without: tuple[str, ...] = ()
    ) -> tuple[Path, list[str]]:
        """The map a build without ``FEATURE_X`` extracts: every record of the a2l that states
        no condition, less the ``without``, and the symbols the condition guards, which it
        does not hold."""
        full = tmp_path / "full"
        assert main(["generate", "a2l", str(DEMO), "-o", str(full)]) == EXIT_OK
        written = (full / "DemoDevice.a2l").read_text(encoding="utf-8").splitlines()
        guarded = [
            line.split()[2]
            for before, line in pairwise(written)
            if "only present in the build when" in before
        ]
        symbols = self.a2l_symbols("\n".join(written))
        addresses = tmp_path / "addresses.json"
        kept = [symbol for symbol in symbols if symbol not in guarded and symbol not in without]
        addresses.write_text(json.dumps(dict.fromkeys(kept, "0x20001000")), encoding="utf-8")
        return addresses, guarded

    def test_the_demo_built_without_its_condition_passes_strict_and_leaves_the_object_out(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A condition the build left out is a feature that is off, not a hole in the map:
        ``ValueG`` is no record, the run says so at ``info`` and ``--strict`` lets it through."""
        addresses, guarded = self.a_map_of_the_demo_built_without_feature_x(tmp_path)
        assert "ValueG" in guarded
        capsys.readouterr()
        code = main(
            [
                "generate",
                "a2l",
                str(DEMO),
                "-o",
                str(tmp_path / "gen"),
                "--address-map",
                str(addresses),
                "--strict",
            ]
        )
        captured = capsys.readouterr().err
        assert code == EXIT_OK, captured
        assert "address-missing" not in captured
        assert (
            "info[condition-left-out]: the address map has no entry for 'ValueG', which is only "
            "present in the build when 'defined(FEATURE_X)'; it is left out of the a2l"
        ) in captured
        written = (tmp_path / "gen" / "DemoDevice.a2l").read_text(encoding="utf-8")
        assert "ValueG" not in self.a2l_symbols(written)
        assert "ValueG" not in written
        assert "ValueE" in self.a2l_symbols(written)

    def test_an_unconditional_object_missing_beside_a_left_out_one_still_stops_strict(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        addresses, _ = self.a_map_of_the_demo_built_without_feature_x(tmp_path, ("ValueE",))
        capsys.readouterr()
        code = main(
            [
                "generate",
                "a2l",
                str(DEMO),
                "-o",
                str(tmp_path / "gen"),
                "--address-map",
                str(addresses),
                "--strict",
            ]
        )
        captured = capsys.readouterr().err
        assert code == EXIT_FINDINGS
        assert "error[address-missing]: the address map has no entry for 'ValueE'; " in captured
        assert "ValueG" not in captured.split("address-missing", 1)[1].splitlines()[0]
        assert not (tmp_path / "gen").exists()

    PAIR_T = types(
        {
            "name": "Pair_t",
            "type": "struct",
            "members": [
                {
                    "name": "a",
                    "member": "value",
                    "datatype": "uint8",
                    "conversion": {"kind": "identity"},
                },
                {
                    "name": "b",
                    "member": "value",
                    "datatype": "uint8",
                    "conversion": {"kind": "identity"},
                },
            ],
        }
    )

    def generate_strict(
        self,
        tmp_path: Path,
        interface: list[dict[str, Any]],
        mapping: dict[str, str],
        *extra: str,
        files: dict[str, Any] | None = None,
        strict: bool = True,
    ) -> tuple[int, str, str]:
        """``generate a2l --strict`` of a project of ``interface`` with a map: the exit status,
        what it printed, and the a2l it wrote ("" when it wrote none)."""
        includes = ["a.ddd.json", *(files or {})]
        write_tree(
            tmp_path / "tree",
            {
                "project.ddd.json": project("Device", *includes),
                "a.ddd.json": component("A", *interface),
                **(files or {}),
            },
        )
        (tmp_path / "map.json").write_text(json.dumps(mapping), encoding="utf-8")
        code = main(
            [
                "generate",
                "a2l",
                str(tmp_path / "tree" / "project.ddd.json"),
                "-o",
                str(tmp_path / "gen"),
                "--address-map",
                str(tmp_path / "map.json"),
                *(["--strict"] if strict else []),
                "-W",
                "missing-id=ignore",
                *extra,
            ]
        )
        written = tmp_path / "gen" / "Device.a2l"
        return code, "", written.read_text(encoding="utf-8") if written.is_file() else ""

    @staticmethod
    def a_conditional_pair() -> list[dict[str, Any]]:
        return [
            declare("local", "S", typename="Pair_t", condition="defined(F)"),
            declare("local", "Kept"),
        ]

    def test_a_conditional_structure_the_map_holds_by_its_own_name_keeps_its_members_missing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A symbol lister writes ``S`` and no member path: the build holds the structure, so
        its members are holes the recipe lowers, not a feature that is off."""
        code, _, a2l = self.generate_strict(
            tmp_path,
            self.a_conditional_pair(),
            {"Kept": "0x20000100", "S": "0x20000200"},
            files={"t.ddd.json": self.PAIR_T},
        )
        captured = capsys.readouterr().err
        assert code == EXIT_FINDINGS
        assert "error[address-missing]: the address map has no entry for 'S.a', 'S.b'" in captured
        assert "condition-left-out" not in captured
        assert a2l == ""

    def test_a_conditional_structure_the_map_holds_in_part_keeps_the_rest_missing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, _, _ = self.generate_strict(
            tmp_path,
            self.a_conditional_pair(),
            {"Kept": "0x20000100", "S.a": "0x20000200"},
            "--force",
            files={"t.ddd.json": self.PAIR_T},
        )
        captured = capsys.readouterr().err
        assert code == EXIT_FINDINGS
        assert "error[address-missing]: the address map has no entry for 'S.b'; " in captured
        assert "condition-left-out" not in captured
        assert "MEASUREMENT S.a" in (tmp_path / "gen" / "Device.a2l").read_text(encoding="utf-8")

    def test_a_conditional_structure_the_map_knows_nothing_of_is_left_out_as_one_object(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, _, a2l = self.generate_strict(
            tmp_path,
            self.a_conditional_pair(),
            {"Kept": "0x20000100"},
            files={"t.ddd.json": self.PAIR_T},
        )
        captured = capsys.readouterr().err
        assert code == EXIT_OK, captured
        assert (
            "info[condition-left-out]: the address map has no entry for 'S', which is only "
            "present in the build when 'defined(F)'; it is left out of the a2l"
        ) in captured
        assert "MEASUREMENT Kept" in a2l
        assert "S.a" not in a2l

    @staticmethod
    def a_curve_over_a_conditional_axis() -> list[dict[str, Any]]:
        return [
            declare("local", "Speed"),
            declare("local", "Ax", "uint16", "defined(F)", kind="axis", size=2, input="Speed"),
            declare("local", "Cv", kind="curve", axis="Ax"),
        ]

    def test_several_curves_that_go_with_a_left_out_axis_are_named_together(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, _, _ = self.generate_strict(
            tmp_path,
            [
                *self.a_curve_over_a_conditional_axis(),
                declare("local", "Cw", kind="curve", axis="Ax"),
            ],
            {"Speed": "0x20000000"},
            "-W",
            "condition-mismatch=ignore",
            strict=False,
        )
        assert code == EXIT_OK
        assert (
            "warning[reference-left-out]: 'Cv', 'Cw' refer to the axis 'Ax', which is only present "
            "in the build when 'defined(F)' and is left out of the a2l; the a2l cannot describe "
            "them without the axis, so they are left out too"
        ) in capsys.readouterr().err

    def test_a_curve_that_goes_with_a_left_out_axis_is_named(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The build holds ``Cv`` and the file cannot describe it without ``Ax``: the run says
        so, and ``address-missing`` does not claim it reaches the a2l."""
        code, _, a2l = self.generate_strict(
            tmp_path,
            self.a_curve_over_a_conditional_axis(),
            {"Speed": "0x20000000"},
            "-W",
            "condition-mismatch=ignore",
            strict=False,
        )
        captured = capsys.readouterr().err
        assert code == EXIT_OK, captured
        assert (
            "warning[reference-left-out]: 'Cv' refers to the axis 'Ax', which is only present in "
            "the build when 'defined(F)' and is left out of the a2l; the a2l cannot describe it "
            "without the axis, so it is left out too"
        ) in captured
        assert "address-missing" not in captured
        assert "MEASUREMENT Speed" in a2l
        assert "Cv" not in a2l

    def test_each_axis_left_out_is_named_with_its_condition_beside_what_goes_with_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Findings print by severity, so the warning comes before the information naming the
        axis, and with that information ignored it is all a reader is told: each finding names
        its own axis and the condition it went under, and a map over two goes with each."""
        code, _, a2l = self.generate_strict(
            tmp_path,
            [
                *self.a_curve_over_a_conditional_axis(),
                declare("local", "Bx", "uint16", "defined(G)", kind="axis", size=2, input="Speed"),
                declare("local", "Cw", kind="curve", axis="Bx"),
                declare("local", "Mp", "uint8", kind="map", x_axis="Ax", y_axis="Bx"),
            ],
            {"Speed": "0x20000000"},
            "-W",
            "condition-mismatch=ignore",
            "-W",
            "condition-left-out=ignore",
            strict=False,
        )
        captured = capsys.readouterr().err
        assert code == EXIT_OK, captured
        said = [line.split(": ", 1)[1] for line in captured.splitlines() if "-left-out]" in line]
        assert said == [
            "warning[reference-left-out]: 'Cv', 'Mp' refer to the axis 'Ax', which is only "
            "present in the build when 'defined(F)' and is left out of the a2l; the a2l cannot "
            "describe them without the axis, so they are left out too",
            "warning[reference-left-out]: 'Cw', 'Mp' refer to the axis 'Bx', which is only "
            "present in the build when 'defined(G)' and is left out of the a2l; the a2l cannot "
            "describe them without the axis, so they are left out too",
        ]
        assert "above" not in captured
        assert "MEASUREMENT Speed" in a2l
        assert "AXIS_PTS" not in a2l
        assert "CHARACTERISTIC" not in a2l

    def test_that_warning_stops_a_strict_build_whatever_is_done_to_the_mismatch(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, _, a2l = self.generate_strict(
            tmp_path,
            self.a_curve_over_a_conditional_axis(),
            {"Speed": "0x20000000"},
            "-W",
            "condition-mismatch=ignore",
        )
        assert code == EXIT_FINDINGS
        assert (
            "error[reference-left-out]: 'Cv' refers to the axis 'Ax', which is only present in "
            "the build when 'defined(F)'"
        ) in capsys.readouterr().err
        assert a2l == ""

    def test_a_measurement_only_a_left_out_axis_pulled_in_is_not_named_as_reaching_the_a2l(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``Speed`` asks to stay out of the file and is in it only as the input of ``Ax``, which
        the run leaves out: the a2l does not hold it, so ``address-missing`` has nothing to say
        of it and ``--strict`` has nothing to stop for."""
        code, _, a2l = self.generate_strict(
            tmp_path,
            [
                declare("local", "Kept"),
                declare("local", "Speed", a2l={"export": False}),
                declare(
                    "local",
                    "Ax",
                    "uint16",
                    "defined(F)",
                    kind="axis",
                    size=2,
                    input="Speed",
                    a2l={"export": True},
                ),
            ],
            {"Kept": "0x20000000"},
            "-W",
            "condition-mismatch=ignore",
        )
        captured = capsys.readouterr().err
        assert code == EXIT_OK, captured
        assert "address-missing" not in captured
        assert "info[condition-left-out]: the address map has no entry for 'Ax'" in captured
        assert "MEASUREMENT Kept" in a2l
        assert "Speed" not in a2l

    def test_a_measurement_an_axis_the_run_keeps_pulled_in_is_still_named_when_the_map_lacks_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The control: the same measurement under an axis with no condition is in the file, at
        address 0 where the map has no entry for it."""
        code, _, a2l = self.generate_strict(
            tmp_path,
            [
                declare("local", "Kept"),
                declare("local", "Speed", a2l={"export": False}),
                declare(
                    "local",
                    "Ax",
                    "uint16",
                    kind="axis",
                    size=2,
                    input="Speed",
                    a2l={"export": True},
                ),
            ],
            {"Kept": "0x20000000"},
        )
        captured = capsys.readouterr().err
        assert code == EXIT_FINDINGS
        assert "error[address-missing]: the address map has no entry for 'Ax', 'Speed'" in captured
        assert a2l == ""

    def test_a_map_entry_matching_nothing_is_named_beside_the_missing_ones(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Usually the other half of one mistake: the old spelling of the renamed symbol."""
        addresses = tmp_path / "addresses.json"
        addresses.write_text('{"ValueEE": "0x20001000"}', encoding="utf-8")
        main(
            [
                "generate",
                "a2l",
                str(DEMO),
                "-o",
                str(tmp_path / "gen"),
                "--address-map",
                str(addresses),
            ]
        )
        captured = capsys.readouterr().err
        assert "the map also carries 'ValueEE', which the a2l does not" in captured

    def test_an_address_no_a2l_field_could_hold_is_read_where_the_a2l_never_states_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The recipe the build page documents extracts every defined symbol of the image, so
        on a 64 bit host the map carries a hundred entries of the c runtime above 4 GB - and
        every build after the first failed on the first of them, which is what the page itself
        calls "what a host build of an embedded project runs into first". None of them is
        formatted into the a2l; they are counted among the entries the a2l does not carry."""
        addresses = tmp_path / "addresses.json"
        addresses.write_text(
            json.dumps({"ValueE": "0x20001000", "___crt_xc_end__": "0x140009018"}),
            encoding="utf-8",
        )
        code = main(
            [
                "generate",
                "a2l",
                str(DEMO),
                "-o",
                str(tmp_path / "gen"),
                "--address-map",
                str(addresses),
            ]
        )
        captured = capsys.readouterr().err
        assert code == EXIT_OK, captured
        assert "___crt_xc_end__" in captured.split("the map also carries", 1)[1]
        assert "ECU_ADDRESS 0x20001000" in (tmp_path / "gen" / "DemoDevice.a2l").read_text(
            encoding="utf-8"
        )

    def test_an_address_no_a2l_field_could_hold_is_refused_where_the_a2l_states_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The other half of the same rule: for a symbol the a2l addresses, a value no
        ``ECU_ADDRESS`` can hold would render as a 33 bit literal and make the file
        unreadable, so it is a usage error naming the symbol."""
        addresses = tmp_path / "addresses.json"
        addresses.write_text('{"ValueE": "0x140009018"}', encoding="utf-8")
        code = main(
            [
                "generate",
                "a2l",
                str(DEMO),
                "-o",
                str(tmp_path / "gen"),
                "--address-map",
                str(addresses),
            ]
        )
        assert code == EXIT_USAGE
        assert "address of 'ValueE' is 5368746008, outside the range" in capsys.readouterr().err

    def test_an_address_no_a2l_field_could_hold_names_the_map_forward_slashed(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The range is weighed by the a2l backend, which is handed the map's path as every
        path this tool prints is spelled; on Windows its str() carries backslashes."""
        addresses = tmp_path / "addresses.json"
        addresses.write_text('{"ValueE": "0x140009018"}', encoding="utf-8")
        output = tmp_path / "gen"
        arguments = ["generate", "a2l", str(DEMO), "-o", str(output), "--address-map"]
        assert main([*arguments, str(addresses)]) == EXIT_USAGE
        assert capsys.readouterr().err == (
            f"ddd: {addresses.as_posix()}: address of 'ValueE' is 5368746008, outside the range "
            "0 .. 0xFFFFFFFF that an a2l address can hold\n"
        )

    def test_a_project_that_cannot_be_read_generates_nothing(self, tmp_path: Path) -> None:
        write_tree(tmp_path, {"broken.ddd.json": "{ not json"})
        code = main(
            [
                "generate",
                "a2l",
                str(tmp_path / "broken.ddd.json"),
                "-o",
                str(tmp_path / "gen"),
            ]
        )
        assert code == EXIT_FINDINGS
        assert not (tmp_path / "gen").exists()

    def test_a_missing_address_fails_a_strict_run(self, tmp_path: Path) -> None:
        """What a post-link build wants: the map covers the file, or the build stops."""
        addresses = tmp_path / "addresses.json"
        addresses.write_text('{"ValueE": "0x20001000"}', encoding="utf-8")
        code = main(
            [
                "generate",
                "a2l",
                str(DEMO),
                "-o",
                str(tmp_path / "gen"),
                "--address-map",
                str(addresses),
                "--strict",
            ]
        )
        assert code == EXIT_FINDINGS

    def test_no_address_map_reports_nothing(self, tmp_path: Path) -> None:
        """Without a map every address is zero on purpose: this is the pre-link run."""
        code = main(["generate", "a2l", str(DEMO), "-o", str(tmp_path / "gen"), "--strict"])
        assert code == EXIT_OK

    def test_broken_address_map(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        addresses = tmp_path / "addresses.json"
        addresses.write_text('{"ValueE": "nowhere"}', encoding="utf-8")
        code = main(
            [
                "generate",
                "all",
                str(DEMO),
                "-o",
                str(tmp_path / "gen"),
                "-t",
                str(TEMPLATES),
                "--address-map",
                str(addresses),
            ]
        )
        assert code == EXIT_USAGE
        assert "is not an integer" in capsys.readouterr().err

    def test_json_output(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """The whole payload of a clean run, which is the shape a build reads.

        The statuses alone left the other two keys unpinned on a run with nothing to report -
        so a `generate` that dropped `diagnostics` or `summary` where there were none would
        have failed only on a project that had findings, which is the run a build does not do.
        """
        output = tmp_path / "gen"
        code = main(
            [
                "generate",
                "all",
                str(DEMO),
                "-o",
                str(output),
                "-t",
                str(TEMPLATES),
                "--byte-order",
                "little",
                "--format",
                "json",
            ]
        )
        assert code == EXIT_OK
        captured = capsys.readouterr()
        payload = json.loads(captured.out)
        assert {entry["status"] for entry in payload["generated"]} == {"created"}
        assert payload["diagnostics"] == []
        assert payload["summary"] == {"error": 0, "warning": 0, "info": 0}
        # stdout is the document and nothing else, and under --format json the report is the
        # document, so nothing at all is said on the other stream.
        assert json.dumps(payload, indent=2) + "\n" == captured.out
        assert captured.err == ""

    def test_json_spells_a_path_the_way_the_output_directory_was_typed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The json payload is what a build reads, so the spelling is part of the contract: a
        relative ``-o`` stays relative here, exactly as it does in the text report, rather than
        turning into whatever absolute path the run happened to resolve it to."""
        monkeypatch.chdir(tmp_path)
        arguments = ["generate", "c", str(DEMO), "-o", "build/gen", "-t", str(TEMPLATES)]
        assert main([*arguments, "--format", "json"]) == EXIT_OK
        payload = json.loads(capsys.readouterr().out)
        paths = [entry["path"] for entry in payload["generated"]]
        assert "build/gen/ddd_globals.c" in paths


PINNED_LIST_PAYLOAD = """\
{
  "project": "Pin",
  "components": [
    {
      "name": "A",
      "description": "",
      "source": "a.ddd.json",
      "declarations": [
        {
          "name": "Temperature",
          "scope": "local",
          "condition": null
        },
        {
          "name": "State",
          "scope": "local",
          "condition": null
        }
      ]
    }
  ],
  "variables": [
    {
      "name": "State",
      "id": null,
      "extensions": {},
      "kind": "measurement",
      "datatype": "uint8",
      "description": "",
      "unit": "",
      "conversion": {
        "kind": "enum",
        "name": "PinState",
        "enumerators": [
          {
            "name": "STATE_OK",
            "value": 0,
            "description": ""
          },
          {
            "name": "STATE_FAULT",
            "value": 15,
            "description": ""
          }
        ]
      },
      "limits": {
        "min": 0.0,
        "max": 15.0
      },
      "shape": [],
      "dimensions": [],
      "init": 15,
      "section": null,
      "raster": null,
      "point_counts": "none",
      "volatile": false,
      "condition": null,
      "references": {},
      "owner": "A",
      "consumers": [],
      "local": true,
      "a2l": {
        "export": true,
        "format": null,
        "display_identifier": null
      }
    },
    {
      "name": "Temperature",
      "id": null,
      "extensions": {},
      "kind": "measurement",
      "datatype": "uint16",
      "description": "",
      "unit": "degC",
      "conversion": {
        "kind": "linear",
        "factor": 0.05,
        "offset": 0.0
      },
      "limits": {
        "min": 0.0,
        "max": 3276.75
      },
      "shape": [],
      "dimensions": [],
      "init": 800,
      "section": null,
      "raster": null,
      "point_counts": "none",
      "volatile": false,
      "condition": null,
      "references": {},
      "owner": "A",
      "consumers": [],
      "local": true,
      "a2l": {
        "export": true,
        "format": null,
        "display_identifier": null
      }
    }
  ],
  "diagnostics": [],
  "summary": {
    "error": 0,
    "warning": 0,
    "info": 0
  }
}
"""
"""The whole payload of ``ddd list --format json``, captured before the text table learned to
state physical readings. The json is a published shape, so it must stay byte-identical: the
reading is a spelling for people, and it lives in the text table alone."""


class TestList:
    def test_table(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["list", str(DEMO)]) == EXIT_OK
        out = capsys.readouterr().out
        assert "VARIABLE" in out
        assert "ValueE" in out
        assert "EventLogger, UserInterface" in out

    def test_table_states_the_physical_reading_of_a_scalar_init(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["list", str(DEMO)]) == EXIT_OK
        out = capsys.readouterr().out
        assert "INIT" in out
        assert "3200 (= 800 Hz)" in out  # linear, with the unit of the object
        assert "0 (= STATE_OFF)" in out  # an enum init reads as its enumerator
        assert "[...]" in out  # a nested init is abbreviated, not spelled out
        assert "1000 (= 1 V)" in out  # the reading round-trips through format_number

    def test_a_string_init_is_quoted_and_has_no_reading(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tmp_path,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "local",
                        "Label",
                        "uint8",
                        kind="value_block",
                        conversion={"kind": "string"},
                        dimensions=[8],
                        init="V1.2",
                    ),
                ),
            },
        )
        assert main(["list", str(tmp_path / "project.ddd.json")]) == EXIT_OK
        out = capsys.readouterr().out
        assert '"V1.2"' in out
        assert "(=" not in out

    def test_the_reading_carries_no_float_artifacts(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """3 raw counts of 0.1 compute as 0.30000000000000004 in binary floats; the reading
        rounds the artifact away and says what the author meant."""
        write_tree(
            tmp_path,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Offset", unit="V", conversion={"factor": 0.1}, init=3),
                ),
            },
        )
        assert main(["list", str(tmp_path / "project.ddd.json")]) == EXIT_OK
        assert "3 (= 0.3 V)" in capsys.readouterr().out

    def test_a_reading_past_the_largest_float_is_said_in_words(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A ``float64`` in degF holds 1e308, which stated limits let it state, and whose
        reading is no number: the cell says so in the tool's words, never python's ``inf``."""
        degf: dict[str, Any] = {
            "kind": "parameter",
            "unit": "degF",
            "conversion": {"factor": 1.8, "offset": 32},
            "limits": {"min": -40, "max": 300},
        }
        write_tree(
            tmp_path,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Hot", "float64", init=1e308, **degf),
                    declare("local", "Cold", "float64", init=-1e308, **degf),
                ),
            },
        )
        assert main(["list", str(tmp_path / "project.ddd.json")]) == EXIT_OK
        out = capsys.readouterr().out
        assert "1e+308 (which reads past the largest float)" in out
        assert "-1e+308 (which reads below the lowest float)" in out
        assert "inf" not in out

    def test_json_payload_is_byte_identical_to_the_published_shape(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The text table may say what a raw init reads as; the json payload may not move."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("Pin", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "local",
                        "Temperature",
                        datatype="uint16",
                        unit="degC",
                        conversion={"kind": "linear", "factor": 0.05, "offset": 0.0},
                        init=800,
                    ),
                    declare(
                        "local",
                        "State",
                        conversion={
                            "kind": "enum",
                            "name": "PinState",
                            "enumerators": {"STATE_OK": 0, "STATE_FAULT": 15},
                        },
                        init=15,
                    ),
                ),
            },
        )
        # Neither declaration carries an id; the payload this pins predates the check, and
        # the adoption nudge is not part of the shape being pinned here.
        arguments = [
            "list",
            str(tmp_path / "p.ddd.json"),
            "--format",
            "json",
            "-W",
            "missing-id=ignore",
        ]
        assert main(arguments) == EXIT_OK
        assert capsys.readouterr().out == PINNED_LIST_PAYLOAD

    def test_json(self, capsys: pytest.CaptureFixture[str]) -> None:
        # The demo has not adopted ids; that adoption nudge is not what this test is about.
        assert main(["list", str(DEMO), "--format", "json", "-W", "missing-id=ignore"]) == EXIT_OK
        payload = json.loads(capsys.readouterr().out)
        assert payload["project"] == "DemoDevice"
        entry = next(v for v in payload["variables"] if v.get("name") == "ValueE")
        assert entry["owner"] == "Controller"
        assert entry["consumers"] == ["EventLogger", "UserInterface"]
        assert entry["conversion"] == {"kind": "linear", "factor": 0.25, "offset": 0.0}
        # A structured variable is listed by its leaves. They carry the path and the instance
        # they belong to rather than a name of their own, and an external member contributes
        # none at all: DDD does not know what is inside it.
        leaf = next(v for v in payload["variables"] if v.get("path") == "Diagnosis.faults")
        assert leaf["instance"] == "Diagnosis" and leaf["owner"] == "SensorHub"
        assert leaf["name"] == "Diagnosis.faults"
        assert not [
            v for v in payload["variables"] if v.get("path", "").startswith("Diagnosis.driver")
        ]
        # The json contract of every reporting command: diagnostics and their summary.
        assert payload["diagnostics"] == []
        assert payload["summary"] == {"error": 0, "warning": 0, "info": 0}

    def test_every_variable_row_carries_a_name(self, capsys: pytest.CaptureFixture[str]) -> None:
        """One key answers "what is this row about" for both shapes of row.

        A leaf's ``name`` is a property of the model and not a field of it, so a leaf row
        carried ``path`` and no ``name`` at all, and a script keying the rows on ``name``
        dropped every member of every structured variable in silence.
        """
        assert main(["list", str(DEMO), "--format", "json", "-W", "missing-id=ignore"]) == EXIT_OK
        rows = json.loads(capsys.readouterr().out)["variables"]
        assert all(isinstance(row.get("name"), str) for row in rows)
        # And it is the first key of the row, as it already was on a plain object.
        assert {next(iter(row)) for row in rows} == {"name"}
        by_name = {row["name"]: row for row in rows}
        assert by_name["Diagnosis.faults"]["path"] == "Diagnosis.faults"
        assert "path" not in by_name["ValueE"]

    def test_a_wide_unit_does_not_shift_the_rest_of_its_row(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The table padded to a count of code points, which is not a count of columns.

        A unit such as ``温度`` is two code points and four columns wide, so ``ljust`` added
        the padding of a two-column cell and every cell after it on that row started two
        columns to the right of its header.
        """
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Wide", unit="温度"),
                    declare("local", "Narrow", unit="degC"),
                ),
            },
        )
        arguments = ["list", str(tmp_path / "p.ddd.json"), "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_OK
        header, *rows = capsys.readouterr().out.splitlines()
        # Every row's last cell is the one-character "-" of CONSUMERS, so the width of what
        # precedes it is the column that cell starts in; the header says which column that is.
        start = _display_width(header[: -len("CONSUMERS")])
        assert {_display_width(row[:-1]) for row in rows} == {start}


class TestARedirectedRun:
    """``ddd list > log 2>&1`` shows its table before the findings, not after them.

    Redirected, standard output is block buffered while standard error is not, so a table
    printed and left unflushed reached the file when the process ended - after every finding
    of the run. ``ddd sources`` and ``ddd artefacts`` flush for this reason; ``list`` and
    ``dump`` did not, and a build log read their output in the wrong order.
    """

    class _Buffered:
        """A standard output redirected into a file: what is written waits for a flush."""

        def __init__(self, ledger: list[str]) -> None:
            self._ledger = ledger
            self._pending: list[str] = []

        def write(self, text: str) -> int:
            self._pending.append(text)
            return len(text)

        def flush(self) -> None:
            text = "".join(self._pending)
            self._pending.clear()
            self._ledger.extend(text.splitlines())

    class _Direct:
        """A standard error, which is line buffered wherever it is pointed."""

        def __init__(self, ledger: list[str]) -> None:
            self._ledger = ledger
            self._partial = ""

        def write(self, text: str) -> int:
            *whole, self._partial = (self._partial + text).split("\n")
            self._ledger.extend(whole)
            return len(text)

        def flush(self) -> None:
            pass

    def logged(self, monkeypatch: pytest.MonkeyPatch, arguments: list[str]) -> list[str]:
        """The one file both streams of the run land in, in the order they reach it."""
        ledger: list[str] = []
        out = self._Buffered(ledger)
        monkeypatch.setattr("sys.stdout", out)
        monkeypatch.setattr("sys.stderr", self._Direct(ledger))
        assert main(arguments) == EXIT_OK
        # What the interpreter does with what is left in the buffer when the process ends.
        out.flush()
        return ledger

    @pytest.fixture
    def noisy(self, tmp_path: Path) -> str:
        """A project that resolves and has something to say: an output nobody reads."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X")),
            },
        )
        return str(tmp_path / "p.ddd.json")

    def test_the_table_comes_before_the_findings(
        self, noisy: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        lines = self.logged(monkeypatch, ["list", noisy, "-W", "missing-id=ignore"])
        assert lines[0].startswith("VARIABLE")
        assert any("unused-output" in line for line in lines)

    def test_the_dictionary_comes_before_the_findings(
        self, noisy: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        lines = self.logged(monkeypatch, ["dump", noisy, "-W", "missing-id=ignore"])
        assert lines[0] == "{"
        assert any("unused-output" in line for line in lines)

    def test_the_listing_of_sources_still_comes_first(
        self, noisy: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The control: the two commands that already flushed still do."""
        lines = self.logged(monkeypatch, ["sources", noisy])
        assert lines[0].endswith("a.ddd.json")


class TestArtefacts:
    """What ``ddd generate`` will accept for a project, which only the project can say."""

    def test_a_project_naming_a_plugin_reports_its_artefact(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["artefacts", str(LAYOUT)]) == EXIT_OK
        lines = capsys.readouterr().out.splitlines()
        assert [line.split()[0] for line in lines] == ["c", "a2l", "layout"]
        assert lines[-1].split()[1] == "plugin"

    def test_a_project_without_plugins_reports_the_built_in_pair(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["artefacts", str(DEMO)]) == EXIT_OK
        assert [line.split()[0] for line in capsys.readouterr().out.splitlines()] == ["c", "a2l"]

    def test_the_plugins_can_be_named_without_a_project(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The question a build asks before it has assembled a project description of its own."""
        arguments = ["artefacts", "--plugin", str(EXAMPLES / "plugins" / "ddd_layout.py")]
        assert main(arguments) == EXIT_OK
        assert "layout" in capsys.readouterr().out

    def test_a_plugin_without_a_backend_is_named_rather_than_omitted(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A plugin may contribute only checks and a block, so it is no artefact of its own.

        Leaving it out in silence reads as the plugin having failed to load, and calling it
        one that generates nothing reads as a plugin with no effect. Neither is true, so the
        note says what it is and where the files that do carry its block come from.
        """
        module = tmp_path / "ddd_quiet.py"
        module.write_text(
            "from ddd.plugins import Plugin" + chr(10) + "PLUGIN = Plugin(name='quiet')" + chr(10),
            encoding="utf-8",
        )
        assert main(["artefacts", "--plugin", str(module)]) == EXIT_OK
        captured = capsys.readouterr()
        assert [line.split()[0] for line in captured.out.splitlines()] == ["c", "a2l"]
        assert "'quiet'" in captured.err and "no artefact of its own" in captured.err
        assert "the c artefact renders" in captured.err, "the note says where its block lands"

        assert main(["artefacts", "--plugin", str(module), "--format", "json"]) == EXIT_OK
        payload = json.loads(capsys.readouterr().out)
        assert payload["plugins_without_artefact"] == ["quiet"]
        assert [entry["name"] for entry in payload["artefacts"]] == ["c", "a2l"]

    def test_a_project_and_plugins_together_are_refused(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A project names its own, so the two spellings would be two sources of truth."""
        arguments = ["artefacts", str(LAYOUT), "--plugin", "ddd_layout"]
        assert main(arguments) == EXIT_USAGE
        assert "--plugin cannot be given together with a project" in capsys.readouterr().err

    def test_json_carries_the_artefacts_and_the_diagnostics_contract(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["artefacts", str(LAYOUT), "--format", "json"]) == EXIT_OK
        payload = json.loads(capsys.readouterr().out)
        assert {"name": "layout", "kind": "plugin"} in payload["artefacts"]
        assert payload["summary"] == {"error": 0, "warning": 0, "info": 0}

    def test_an_unreadable_project_is_a_finding_in_both_formats(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Tolerant like ``sources``: only a root file nothing can read is fatal."""
        missing = str(tmp_path / "nope.ddd.json")
        assert main(["artefacts", missing]) == EXIT_FINDINGS
        capsys.readouterr()
        assert main(["artefacts", missing, "--format", "json"]) == EXIT_FINDINGS
        assert json.loads(capsys.readouterr().out)["artefacts"] == []


class TestSchemaAndChecks:
    def test_schema_to_stdout(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["schema", "component"]) == EXIT_OK
        schema = json.loads(capsys.readouterr().out)
        assert "component" in schema["properties"]

    def test_schema_to_file(self, tmp_path: Path) -> None:
        target = tmp_path / "schema" / "project-schema.json"
        assert main(["schema", "project", "-o", str(target)]) == EXIT_OK
        assert "project" in json.loads(target.read_text(encoding="utf-8"))["properties"]

    def test_checks_listing(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["checks"]) == EXIT_OK
        out = capsys.readouterr().out
        assert "multiple-producers" in out
        assert "(fixed)" in out

    def test_checks_listing_says_what_three_checks_are_about(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The summary of a check as ``ddd checks`` prints it, beside its severity."""
        assert main(["checks"]) == EXIT_OK
        listed = {
            line.split()[0]: line.split(maxsplit=2)[1:]
            for line in capsys.readouterr().out.splitlines()
        }
        assert listed["consumer-raster"] == [
            "error",
            "an input declaration states a measurement raster only the producer decides",
        ]
        assert listed["multiple-producers"] == [
            "error",
            "a variable is written by more than one component",
        ]
        assert listed["condition-mismatch"] == [
            "warning",
            "declarations of one variable, or an object and what it refers to, use different "
            "preprocessor conditions",
        ]

    def test_the_registry_describes_every_way_init_invalid_fires(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``ddd checks`` is "the authoritative list", and an editor may quote its wording.

        The entry said "an initial value does not fit the datatype of the variable" while the
        check also fires for an enumerator, for the shape and for a string init, as the
        specification, the checks page and the README all say - so the authoritative list was
        the narrowest of the four texts that describe one check.
        """
        assert main(["checks"]) == EXIT_OK
        entry = next(
            line for line in capsys.readouterr().out.splitlines() if line.startswith("init-invalid")
        )
        assert all(word in entry for word in ("enumerator", "shape", "string"))

    def test_checks_marks_the_project_wide_and_the_comparison_checks(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """All three markers are derived from the registry, not hand listed.

        The set marked ``(project)`` in the text form is exactly what ``STANDALONE_POLICY``
        holds back, the set marked ``(comparison)`` is exactly the checks of the delivery
        comparison (section 4.1), and the set marked ``(fixed)`` is exactly the checks whose
        severity cannot be relaxed - all three read off the registry here too, so a check
        gaining or losing a flag would fail this test rather than leave the text form silent
        about it.

        The markers are read out of the trailing parenthetical rather than looked for anywhere
        in the line: a check carrying two of them renders them together, ``(fixed, project)``,
        which a substring search for ``(project)`` would miss.
        """
        from ddd.diagnostics import CHECKS, STANDALONE_POLICY

        def markers(line: str) -> set[str]:
            match = re.search(r"\(([^)]*)\)$", line)
            return set(match.group(1).split(", ")) if match else set()

        project_wide = {entry.removesuffix("=ignore") for entry in STANDALONE_POLICY}
        comparison = {name for name, info in CHECKS.items() if info.comparison}
        fixed = {name for name, info in CHECKS.items() if not info.overridable}
        assert main(["checks"]) == EXIT_OK
        lines = capsys.readouterr().out.splitlines()
        marked_project = {line.split()[0] for line in lines if "project" in markers(line)}
        marked_comparison = {line.split()[0] for line in lines if "comparison" in markers(line)}
        marked_fixed = {line.split()[0] for line in lines if "fixed" in markers(line)}
        assert marked_project == project_wide
        assert marked_comparison == comparison
        assert marked_fixed == fixed

    def test_a_check_carrying_two_markers_lists_them_in_one_parenthetical(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The rendering the registry cannot exercise, pinned from a plugin that can.

        The three flags are independent, and no built-in check sets two of them today, so
        nothing else here would notice the day one did - or the day the two markers started
        being printed as two parentheticals. A plugin declares the pair instead, and the line
        it produces is the one the documentation and the changelog quote.
        """
        module = tmp_path / "ddd_two_markers.py"
        module.write_text(
            """\
from ddd.diagnostics import CheckInfo, Severity
from ddd.plugins import Plugin

PLUGIN = Plugin(
    name="two",
    checks=(
        CheckInfo(
            "two/needs-everything",
            Severity.ERROR,
            "a plugin check that needs every component and cannot be relaxed",
            overridable=False,
            needs_every_component=True,
        ),
    ),
)
""",
            encoding="utf-8",
        )
        assert main(["checks", "--plugin", str(module)]) == EXIT_OK
        listed = [
            line for line in capsys.readouterr().out.splitlines() if "two/needs-everything" in line
        ]
        assert listed and listed[0].endswith(" (fixed, project)"), listed

    def test_cmake_dir(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["cmake-dir"]) == EXIT_OK
        directory = Path(capsys.readouterr().out.strip())
        assert (directory / "Ddd.cmake").is_file()

    def test_checks_json(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["checks", "--format", "json"]) == EXIT_OK
        entries = json.loads(capsys.readouterr().out)
        assert {
            "check",
            "default_severity",
            "description",
            "overridable",
            "needs_every_component",
            "comparison",
        } <= set(entries[0])

    def test_checks_json_flags_match_the_registry(self, capsys: pytest.CaptureFixture[str]) -> None:
        """The two new booleans are the registry's own flags, not a copy that can drift."""
        from ddd.diagnostics import CHECKS

        assert main(["checks", "--format", "json"]) == EXIT_OK
        entries = json.loads(capsys.readouterr().out)
        for entry in entries:
            info = CHECKS[entry["check"]]
            assert entry["needs_every_component"] == info.needs_every_component
            assert entry["comparison"] == info.comparison


class TestSingleComponent:
    def test_a_component_file_can_be_checked_on_its_own(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tmp_path, {"a.ddd.json": component("A", declare("input", "X"))})
        assert main(["check", str(tmp_path / "a.ddd.json")]) == EXIT_FINDINGS
        assert "missing-producer" in capsys.readouterr().err

    def test_project_without_components(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tmp_path, {"p.ddd.json": project("Empty")})
        arguments = [
            "generate",
            "all",
            str(tmp_path / "p.ddd.json"),
            "-o",
            str(tmp_path / "gen"),
            "-t",
            str(TEMPLATES),
        ]
        assert main(arguments) == EXIT_OK
        source = (tmp_path / "gen" / "ddd_globals.c").read_text(encoding="utf-8")
        assert "does not define any global variable" in source


class TestSources:
    """What a build system asks for when it needs to know whether to run DDD again."""

    def test_every_included_file_is_listed(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["sources", str(DEMO)]) == EXIT_OK
        listed = capsys.readouterr().out.split()
        assert str(DEMO.as_posix()) in listed
        # The components are the point: the project file alone would never go out of date.
        assert any(name.endswith("controller.ddd.json") for name in listed)
        assert any(name.endswith("event_logger.ddd.json") for name in listed)

    def test_the_plugin_modules_are_among_the_sources(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A build that does not re-run when a plugin changes generates with yesterday's rules."""
        assert main(["sources", str(LAYOUT)]) == EXIT_OK
        listed = capsys.readouterr().out.splitlines()
        assert PLUGIN_FILE.as_posix() in listed
        assert listed == sorted(listed)

    def test_the_help_says_the_plugin_modules_are_listed(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``--help`` said "the project file and every file it includes however deeply", which
        is the one text a reader consults before a build depends on the answer - and it left
        out the half that makes a plugin change re-run the generation."""
        with pytest.raises(SystemExit):
            main(["sources", "--help"])
        assert "plugin" in capsys.readouterr().out

    def test_the_plugin_modules_are_in_the_json_list_too(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["sources", str(LAYOUT), "--format", "json"]) == EXIT_OK
        assert PLUGIN_FILE.as_posix() in json.loads(capsys.readouterr().out)["sources"]

    @pytest.mark.parametrize(
        ("body", "check", "said"),
        [
            pytest.param(None, "plugin-not-found", "does not exist", id="missing"),
            pytest.param("def broken(:\n", "plugin-invalid", "invalid syntax", id="not importable"),
            pytest.param("X = 1\n", "plugin-invalid", "exposes no PLUGIN", id="no plugin"),
        ],
    )
    def test_a_plugin_that_did_not_load_is_listed_all_the_same(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        body: str | None,
        check: str,
        said: str,
    ) -> None:
        """What the project names is what a build watches, whether or not it loaded - as a
        missing include already is: left out of the list, the plugin that stopped importing
        was dropped from the dependencies of the next configure, and the build after its repair
        (or its next edit) had nothing to do. The finding says why, beside the listing."""
        write_tree(tmp_path, {"p.ddd.json": project("P", plugins=["plug.py"])})
        if body is not None:
            (tmp_path / "plug.py").write_text(body, encoding="utf-8")
        assert main(["sources", str(tmp_path / "p.ddd.json")]) == EXIT_OK
        captured = capsys.readouterr()
        assert (tmp_path / "plug.py").resolve().as_posix() in captured.out.splitlines()
        assert f"error[{check}]" in captured.err
        assert said in captured.err

    def test_a_plugin_that_did_not_load_is_listed_in_json_too(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tmp_path, {"p.ddd.json": project("P", plugins=["plug.py"])})
        (tmp_path / "plug.py").write_text("def broken(:\n", encoding="utf-8")
        assert main(["sources", str(tmp_path / "p.ddd.json"), "--format", "json"]) == EXIT_OK
        document = json.loads(capsys.readouterr().out)
        assert (tmp_path / "plug.py").resolve().as_posix() in document["sources"]
        assert [entry["check"] for entry in document["diagnostics"]] == ["plugin-invalid"]

    def test_a_package_that_stopped_importing_lists_every_module_of_it_still(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A module spelling that fails to import is in no ``sys.modules``, which the listing
        read its file from: the breaking edit of a package under development dropped all of
        it, and the repair was ``no work to do``. The finder locates it without running it."""
        package = tmp_path / "site" / "broken_pkg"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("def broken(:\n", encoding="utf-8")
        (package / "impl.py").write_text("", encoding="utf-8")
        write_tree(tmp_path, {"p.ddd.json": project("P", plugins=["broken_pkg"])})
        monkeypatch.syspath_prepend(str(tmp_path / "site"))
        assert main(["sources", str(tmp_path / "p.ddd.json")]) == EXIT_OK
        captured = capsys.readouterr()
        assert {
            (package.resolve() / name).as_posix() for name in ("__init__.py", "impl.py")
        } <= set(captured.out.splitlines())
        assert "error[plugin-invalid]" in captured.err

    def test_a_package_is_listed_once_per_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from ddd.plugins import plugin_files

        package = tmp_path / "once_pkg"
        package.mkdir()
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "impl.py").write_text("", encoding="utf-8")
        monkeypatch.syspath_prepend(str(tmp_path))
        assert plugin_files("once_pkg", tmp_path) == (
            (package / "__init__.py").resolve(),
            (package / "impl.py").resolve(),
        )

    @pytest.mark.parametrize(
        "spelling", ["no_such_module_zz", "sys", "namespace_dir", "bad_parent.child"]
    )
    def test_a_module_with_no_file_to_locate_lists_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, spelling: str
    ) -> None:
        """Not found, built in, a namespace package, and a dotted name whose parent raises
        when the finder imports it: each has no file, and none of them raises here."""
        from ddd.plugins import plugin_files

        (tmp_path / "namespace_dir").mkdir()
        (tmp_path / "bad_parent").mkdir()
        (tmp_path / "bad_parent" / "__init__.py").write_text("raise RuntimeError('x')\n", "utf-8")
        (tmp_path / "bad_parent" / "child.py").write_text("", encoding="utf-8")
        monkeypatch.syspath_prepend(str(tmp_path))
        try:
            assert plugin_files(spelling, tmp_path) == ()
        finally:
            sys.modules.pop("bad_parent", None)

    def test_the_policy_of_the_build_grades_what_is_reported_beside_the_listing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``-W`` and ``--strict`` mean what they mean on ``check``: a check the build relaxed
        is not reported, and the listing and the exit code are what they were."""
        write_tree(tmp_path, {"p.ddd.json": project("P", "nothing/*.ddd.json")})
        root = str(tmp_path / "p.ddd.json")
        assert main(["sources", root]) == EXIT_OK
        assert "error[include-empty]" in capsys.readouterr().err
        assert main(["sources", root, "-W", "include-empty=ignore"]) == EXIT_OK
        relaxed = capsys.readouterr()
        assert relaxed.err == ""
        assert relaxed.out.splitlines() == [(tmp_path / "p.ddd.json").resolve().as_posix()]
        assert main(["sources", root, "-W", "include-empty=warning"]) == EXIT_OK
        assert "warning[include-empty]" in capsys.readouterr().err
        arguments = ["sources", root, "-W", "include-empty=warning", "--strict"]
        assert main(arguments) == EXIT_OK
        assert "error[include-empty]" in capsys.readouterr().err

    def test_a_plugin_that_is_a_package_lists_every_module_of_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A build watched ``__init__.py`` alone, so an edit of the module it imports its
        ``PLUGIN`` from - where shared code goes - was ``no work to do``."""
        package = tmp_path / "site" / "listed_pkg"
        (package / "inner").mkdir(parents=True)
        (package / "__init__.py").write_text("from listed_pkg.impl import PLUGIN\n", "utf-8")
        (package / "impl.py").write_text(
            "from ddd.plugins import Plugin\n\nPLUGIN = Plugin(name='listed')\n", "utf-8"
        )
        (package / "inner" / "__init__.py").write_text("", encoding="utf-8")
        (package / "inner" / "deep.py").write_text("", encoding="utf-8")
        (package / "data.json").write_text("{}", encoding="utf-8")
        (package / "__pycache__").mkdir()
        (package / "__pycache__" / "impl.cpython-312.pyc").write_bytes(b"")
        write_tree(tmp_path, {"p.ddd.json": project("P", plugins=["listed_pkg"])})
        monkeypatch.syspath_prepend(str(tmp_path / "site"))
        try:
            assert main(["sources", str(tmp_path / "p.ddd.json")]) == EXIT_OK
        finally:
            for name in ("listed_pkg", "listed_pkg.impl"):
                sys.modules.pop(name, None)
        listed = capsys.readouterr().out.splitlines()
        wanted = {
            (package.resolve() / name).as_posix()
            for name in ("__init__.py", "impl.py", "inner/__init__.py", "inner/deep.py")
        }
        assert wanted <= set(listed)
        assert not any(line.endswith((".json", ".pyc")) and "listed_pkg" in line for line in listed)

    def test_a_missing_include_is_reported_beside_the_listing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The root still reads, so the listing goes out; the missing file is a finding on
        stderr rather than a silent gap - only a root that cannot be read stops the listing."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "missing.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert main(["sources", str(tmp_path / "p.ddd.json")]) == EXIT_OK
        captured = capsys.readouterr()
        assert (tmp_path / "a.ddd.json").as_posix() in captured.out.splitlines()
        assert "error[file-not-found]" in captured.err

    def test_a_missing_include_does_not_change_the_json_contract(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The json document carries the finding; text mode says it too."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "missing.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        arguments = ["sources", str(tmp_path / "p.ddd.json"), "--format", "json"]
        assert main(arguments) == EXIT_OK
        payload = json.loads(capsys.readouterr().out)
        assert payload["diagnostics"][0]["check"] == "file-not-found"
        assert payload["summary"]["error"] == 1

    def test_an_unreadable_root_is_reported(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["sources", str(tmp_path / "absent.ddd.json")]) == EXIT_FINDINGS
        assert "does not exist" in capsys.readouterr().err

    def test_json_output_carries_the_sources_and_the_summary(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The json contract of every reporting command holds here too."""
        assert main(["sources", str(DEMO), "--format", "json"]) == EXIT_OK
        payload = json.loads(capsys.readouterr().out)
        assert str(DEMO.as_posix()) in payload["sources"]
        assert any(name.endswith("controller.ddd.json") for name in payload["sources"])
        assert payload["diagnostics"] == []
        assert payload["summary"] == {"error": 0, "warning": 0, "info": 0}

    def test_an_unreadable_root_is_a_json_finding(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = ["sources", str(tmp_path / "absent.ddd.json"), "--format", "json"]
        assert main(arguments) == EXIT_FINDINGS
        payload = json.loads(capsys.readouterr().out)
        assert payload["sources"] == []
        assert payload["diagnostics"][0]["check"] == "file-not-found"
        assert payload["summary"]["error"] == 1


class TestBuildInfo:
    """What a build hands to an editor, so that both report the same project the same way.

    The two things in it are the two a description file cannot state: which project the build
    actually runs DDD on, and under which severity policy.
    """

    def test_it_records_the_project_and_the_policy(self, tmp_path: Path) -> None:
        target = tmp_path / "ddd" / "firmware" / "ddd-build.json"
        assert (
            main(
                [
                    "build-info",
                    str(DEMO),
                    "-o",
                    str(target),
                    "--image",
                    "firmware.elf",
                    "-W",
                    "unused-output=info",
                    "--strict",
                ]
            )
            == EXIT_OK
        )
        recorded = json.loads(target.read_text(encoding="utf-8"))
        assert recorded["project"] == DEMO.resolve().as_posix()
        assert recorded["image"] == "firmware.elf"
        assert recorded["severity"] == ["unused-output=info"]
        assert recorded["strict"] is True
        # A collected description, which is what a record says unless it says otherwise: the
        # record every DDD reads, in format 1, with no key of the description's origin.
        assert recorded["format"] == 1
        assert "origin" not in recorded

    def test_the_recorded_project_is_absolute(self, tmp_path: Path) -> None:
        """Whoever reads this file is not in the directory the build ran in."""
        target = tmp_path / "ddd-build.json"
        assert main(["build-info", str(DEMO), "-o", str(target)]) == EXIT_OK
        recorded = json.loads(target.read_text(encoding="utf-8"))
        assert Path(recorded["project"]).is_absolute()
        # Everything else is optional, so a build that tunes nothing writes a usable file.
        assert recorded["image"] == ""
        assert recorded["severity"] == []
        assert recorded["strict"] is False

    def test_a_given_description_is_said_so_and_stamps_the_record_format_2(
        self, tmp_path: Path
    ) -> None:
        """``--origin given``: the description a build was handed, as ``PROJECT``. The key is
        written for it alone, and the record is stamped the format that has the key."""
        target = tmp_path / "given.json"
        assert main(["build-info", str(DEMO), "-o", str(target), "--origin", "given"]) == EXIT_OK
        recorded = json.loads(target.read_text(encoding="utf-8"))
        assert recorded["origin"] == "given"
        assert recorded["format"] == BUILD_INFO_FORMAT == 2

    def test_a_collected_description_is_the_record_of_format_1_without_the_key(
        self, tmp_path: Path
    ) -> None:
        """With ``--origin collected`` and without it: nothing a DDD that predates the key could
        not read, so nothing is asked of any reader in a team that has not upgraded."""
        said = tmp_path / "collected.json"
        unsaid = tmp_path / "unsaid.json"
        assert main(["build-info", str(DEMO), "-o", str(said), "--origin", "collected"]) == (
            EXIT_OK
        )
        assert main(["build-info", str(DEMO), "-o", str(unsaid)]) == EXIT_OK
        assert said.read_text(encoding="utf-8") == unsaid.read_text(encoding="utf-8")
        recorded = json.loads(said.read_text(encoding="utf-8"))
        assert recorded["format"] == 1
        assert set(recorded) == {"format", "project", "image", "strict", "severity"}

    def test_a_record_built_without_saying_holds_collected(self) -> None:
        """What a record without the key is, whoever reads it: the build's own description."""
        from ddd.build_info import BuildInfo

        assert BuildInfo(project="p.ddd.json").origin == "collected"

    def test_an_origin_that_is_neither_is_refused(self, tmp_path: Path) -> None:
        target = tmp_path / "ddd-build.json"
        with pytest.raises(SystemExit) as raised:
            main(["build-info", str(DEMO), "-o", str(target), "--origin", "guessed"])
        assert raised.value.code == EXIT_USAGE
        assert not target.exists()

    def test_this_version_reads_the_record_of_each_format_it_understands(
        self, tmp_path: Path
    ) -> None:
        from ddd.lsp.discovery import load_builds

        collected = tmp_path / "collected" / "ddd-build.json"
        given = tmp_path / "given" / "ddd-build.json"
        assert main(["build-info", str(DEMO), "-o", str(collected)]) == EXIT_OK
        assert main(["build-info", str(DEMO), "-o", str(given), "--origin", "given"]) == EXIT_OK
        refused: dict[Path, str] = {}
        builds = load_builds([collected, given], refused)
        assert [(build.format, build.origin) for build in builds] == [
            (1, "collected"),
            (2, "given"),
        ]
        assert refused == {}

    def test_only_the_record_with_the_key_is_one_an_older_reader_declines(
        self, tmp_path: Path
    ) -> None:
        """A reader of format 1 validates a closed object, so a key it does not know fails the
        record: the record of a given description carries one and is stamped 2, which a DDD
        from 0.11.0 on declines as written by a newer DDD, and an older one skips in silence.
        The record of a collected description is what every such reader read before."""
        from ddd.lsp.discovery import load_builds

        collected = tmp_path / "collected.json"
        given = tmp_path / "given.json"
        assert main(["build-info", str(DEMO), "-o", str(collected)]) == EXIT_OK
        assert main(["build-info", str(DEMO), "-o", str(given), "--origin", "given"]) == EXIT_OK

        class Older(BaseModel):
            model_config = ConfigDict(extra="forbid")
            format: int
            project: str
            image: str
            strict: bool
            severity: tuple[str, ...]

        assert Older.model_validate_json(collected.read_text(encoding="utf-8")).format == 1
        with pytest.raises(ValueError, match="origin"):
            Older.model_validate_json(given.read_text(encoding="utf-8"))
        # The reader of the formats up to the next one, which this record is stamped past.
        future = json.loads(given.read_text(encoding="utf-8")) | {"format": BUILD_INFO_FORMAT + 1}
        later = tmp_path / "later.json"
        later.write_text(json.dumps(future), encoding="utf-8")
        refused: dict[Path, str] = {}
        assert load_builds([later], refused) == []
        assert "written in format 3 by a newer DDD" in refused[later]

    @pytest.mark.parametrize("stamp", [0, -1, "1", "3", True, 1.0, None])
    def test_a_record_whose_format_is_no_whole_number_of_at_least_one_is_declined(
        self, stamp: object, tmp_path: Path
    ) -> None:
        """A ``format`` of ``0``, ``-1``, ``"1"`` or ``true`` is no record of format 1, since
        SPEC 3.6 has a reader decline what it does not understand.

        Declined as every record this version cannot validate is, in silence: nobody writes one,
        the CMake module stamps 1 or 2, and a reader that guessed would read it as format 1.
        """
        from ddd.build_info import BuildInfo
        from ddd.lsp.discovery import load_builds

        record = {"format": stamp, "project": (tmp_path / "p.ddd.json").as_posix()}
        path = tmp_path / "ddd-build.json"
        path.write_text(json.dumps(record), encoding="utf-8")
        with pytest.raises(ValueError, match="format"):
            BuildInfo.model_validate_json(path.read_text(encoding="utf-8"))
        refused: dict[Path, str] = {}
        assert load_builds([path], refused) == []
        assert refused == {}

    @pytest.mark.parametrize("stamp", [1, 2])
    def test_a_record_of_a_format_this_version_reads_is_read(
        self, stamp: int, tmp_path: Path
    ) -> None:
        from ddd.lsp.discovery import load_builds

        path = tmp_path / "ddd-build.json"
        path.write_text(
            json.dumps({"format": stamp, "project": (tmp_path / "p.ddd.json").as_posix()}),
            encoding="utf-8",
        )
        assert [build.format for build in load_builds([path])] == [stamp]

    def test_a_project_that_does_not_exist_yet_is_recorded_anyway(self, tmp_path: Path) -> None:
        """The collected project description is written later in the same configure run.

        ``file(GENERATE)`` runs at the end of a cmake configure, after the ``execute_process``
        that writes this file, so refusing to name a file that is not there yet would fail
        every first configure of every project that lets cmake collect its components.
        """
        target = tmp_path / "ddd-build.json"
        absent = tmp_path / "build" / "firmware.ddd.json"
        assert main(["build-info", str(absent), "-o", str(target)]) == EXIT_OK
        assert json.loads(target.read_text(encoding="utf-8"))["project"] == absent.as_posix()

    def test_a_severity_override_naming_no_check_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """At configure time, where the typo is, rather than at build time where it lands."""
        target = tmp_path / "ddd-build.json"
        assert main(["build-info", str(DEMO), "-o", str(target), "-W", "nonsense=info"]) == (
            EXIT_USAGE
        )
        assert "unknown check 'nonsense'" in capsys.readouterr().err
        assert not target.exists()

    def test_it_is_not_named_like_a_description_file(self) -> None:
        """``*.ddd.json`` means "a DDD description file", and this is a document about one."""
        from ddd.build_info import BUILD_INFO_FILENAME

        assert not BUILD_INFO_FILENAME.endswith(".ddd.json")


class TestBaselineIsolation:
    """The findings of a past delivery are not findings of this run."""

    def test_the_baseline_findings_are_not_reported_twice(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        project_file = str(tmp_path / "p.ddd.json")
        assert main(["dump", project_file]) == EXIT_OK
        (tmp_path / "base.json").write_text(capsys.readouterr().out, encoding="utf-8")

        # Comparing the project against a dictionary of itself: one clean verdict, and the
        # project's own warnings are not doubled by the baseline being analysed as well.
        assert main(["check", project_file, "--baseline", str(tmp_path / "base.json")]) == EXIT_OK

    def test_a_baseline_that_cannot_be_read_says_so(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
                # The baseline reads fine but does not resolve: two producers of Y is the
                # error, and neither output is read, which is a warning. Only the error is
                # carried over - a warning about a past delivery is nobody's problem now.
                "bad.ddd.json": project("B", "one.ddd.json", "two.ddd.json"),
                "one.ddd.json": component("First", declare("output", "Y")),
                "two.ddd.json": component("Second", declare("output", "Y")),
            },
        )
        arguments = [
            "check",
            str(tmp_path / "p.ddd.json"),
            "--baseline",
            str(tmp_path / "bad.ddd.json"),
        ]
        assert main(arguments) == EXIT_FINDINGS
        assert "in the baseline:" in capsys.readouterr().err

    def test_an_override_does_not_reach_the_baselines_own_analysis(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``-W`` is this run's taste, and the baseline's findings are its own.

        Sharing the overrides made ``-W unused-output=error`` promote a warning about a
        predecessor into an error carried over as ``in the baseline:``, so a run that asked
        to be told about *its* unread outputs got no verdict about the delivery at all -
        while ``--strict``, which says the same thing in one word, already left the baseline
        alone.
        """
        write_tree(
            tmp_path,
            {
                "old.ddd.json": project("P", "old-a.ddd.json"),
                "old-a.ddd.json": component("A", declare("output", "X")),
                "new.ddd.json": project("P", "new-a.ddd.json", "new-b.ddd.json"),
                "new-a.ddd.json": component("A", declare("output", "X")),
                "new-b.ddd.json": component("B", declare("input", "X")),
            },
        )
        arguments = [
            "check",
            str(tmp_path / "new.ddd.json"),
            "--baseline",
            str(tmp_path / "old.ddd.json"),
            "-W",
            "unused-output=error",
            "-W",
            "missing-id=ignore",
        ]
        assert main(arguments) == EXIT_OK
        assert "in the baseline:" not in capsys.readouterr().err

    def test_a_relaxation_does_reach_the_baseline(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The other direction is not the same rule: a project that relaxes an error has decided
        it can live with it, in the delivery it compares against as much as in its own, so
        branch against trunk has a verdict wherever ``check`` is clean. It was the cost of the
        symmetry: a baseline that resolved only because this run relaxed an error of its own
        reported it, and the documented comparison of two working trees had none."""
        write_tree(
            tmp_path,
            {
                "old.ddd.json": project("P", "plain.json"),
                "plain.json": component("A", declare("local", "X")),
                "new.ddd.json": project("P", "new-a.ddd.json"),
                "new-a.ddd.json": component("A", declare("local", "X")),
            },
        )
        arguments = [
            "check",
            str(tmp_path / "new.ddd.json"),
            "--baseline",
            str(tmp_path / "old.ddd.json"),
            "-W",
            "file-extension=warning",
            "-W",
            "missing-id=ignore",
        ]
        assert main(arguments) == EXIT_OK
        assert "in the baseline:" not in capsys.readouterr().err

    def test_the_floor_of_a_component_read_alone_still_reaches_the_baseline(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``--standalone`` says how the file was handed over, not how strictly this run
        grades, and the baseline was handed over the same way."""
        write_tree(
            tmp_path,
            {
                "old.ddd.json": component("A", declare("input", "X")),
                "new.ddd.json": component("A", declare("input", "X"), declare("local", "Y")),
            },
        )
        arguments = [
            "check",
            "--standalone",
            str(tmp_path / "new.ddd.json"),
            "--baseline",
            str(tmp_path / "old.ddd.json"),
            "-W",
            "missing-id=ignore",
        ]
        assert main(arguments) == EXIT_OK
        assert "in the baseline:" not in capsys.readouterr().err

    def test_a_bom_marked_description_is_compared_as_a_description(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The sniff has to read the byte order mark the loader accepts.

        Read with plain utf-8, a BOM'd project or component file failed the sniff, was
        taken for a dumped dictionary, and the comparison produced schema findings about a
        perfectly good description.
        """
        write_tree(tmp_path, {"a.ddd.json": component("A", declare("local", "X"))})
        plain = tmp_path / "a.ddd.json"
        bom = tmp_path / "bom.ddd.json"
        bom.write_text(chr(0xFEFF) + plain.read_text(encoding="utf-8"), encoding="utf-8")
        # On either side of a comparison, and as the baseline of a check.
        assert main(["compare", str(plain), str(bom)]) == EXIT_OK
        assert main(["compare", str(bom), str(plain)]) == EXIT_OK
        assert main(["check", str(plain), "--baseline", str(bom)]) == EXIT_OK
        assert "schema" not in capsys.readouterr().err


class TestOutputDirectory:
    def test_an_output_directory_that_is_a_file(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tmp_path, {"a.ddd.json": component("A", declare("local", "X"))})
        (tmp_path / "blocked").write_text("not a directory", encoding="utf-8")
        arguments = [
            "generate",
            "all",
            str(tmp_path / "a.ddd.json"),
            "-o",
            str(tmp_path / "blocked"),
            "-t",
            str(TEMPLATES),
        ]
        assert main(arguments) == EXIT_USAGE
        captured = capsys.readouterr().err
        # The refusal names the path that could not be written, quoted: here, the directory itself.
        assert "cannot write '" in captured
        assert (tmp_path / "blocked").as_posix() in captured

    def describe(self, error: OSError, shown: str) -> str:
        from ddd.backends import describe_write_failure

        return describe_write_failure(error, shown)

    def refusal(self, tmp_path: Path, target: Path) -> OSError:
        """What Windows raises for a path longer than it accepts: a plain ``ENOENT``."""
        error = OSError(errno.ENOENT, "No such file or directory")
        error.filename = str(target)
        return error

    def test_a_path_too_long_for_the_platform_says_so(self, tmp_path: Path) -> None:
        """A path past the platform's limit comes back as "No such file or directory",
        which sends the reader looking for a directory that is sitting right there. The
        directory is what the writer has just created, so it existing is the evidence that
        the path, and not a missing element of it, is what was refused."""
        target = tmp_path / ("C" + "y" * 120 + ".h")
        described = self.describe(self.refusal(tmp_path, target), target.as_posix())
        assert described.startswith(f"cannot write '{target.as_posix()}': ")
        assert "No such file or directory" in described
        assert "the directory it goes in exists" in described
        assert f"{len(str(target))} characters" in described

    def test_a_missing_directory_is_still_reported_as_one(self, tmp_path: Path) -> None:
        """The same errno with no directory behind it says what the errno says."""
        target = tmp_path / "gone" / "x.h"
        described = self.describe(self.refusal(tmp_path, target), target.as_posix())
        assert described == f"cannot write '{target.as_posix()}': No such file or directory"

    def test_another_failure_keeps_its_own_words(self, tmp_path: Path) -> None:
        error = OSError(errno.EACCES, "Permission denied")
        error.filename = str(tmp_path / "x.h")
        assert self.describe(error, "x.h") == "cannot write 'x.h': Permission denied"

    def test_a_failure_that_names_no_file_keeps_its_own_words(self) -> None:
        """``write`` names the target on every failure it raises; a caller handing over an
        error from somewhere else still gets a line rather than an exception of its own."""
        assert self.describe(OSError(errno.ENOENT, "No such file or directory"), "gen") == (
            "cannot write 'gen': No such file or directory"
        )


RAISING_COMPARE_PLUGIN = '''
"""A plugin whose compare hook always raises, for testing that findings survive it."""

from __future__ import annotations

from ddd.plugins import CompareContext, Plugin


def compare(context: CompareContext) -> None:
    raise RuntimeError("boom")


PLUGIN = Plugin(name="raiser", compare=compare)
'''


RAISING_CHECK_PLUGIN = '''
"""A plugin whose check hook always raises, for testing that findings survive it."""

from __future__ import annotations

from ddd.plugins import CheckContext, Plugin


def check(context: CheckContext) -> None:
    raise RuntimeError("boom")


PLUGIN = Plugin(name="raiser", check=check)
'''


class TestFindingsSurviveAFailedStep:
    """A step that fails after the analysis must not take the findings down with it.

    The one run that fails is the one whose findings the reader needs; and the failing step
    - a file that cannot be written, a template that cannot render - is usually unrelated to
    what the findings say.
    """

    def files(self) -> dict[str, Any]:
        # An info finding (`missing-id`) on an otherwise clean project: what has to survive.
        return {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "X")),
        }

    def test_a_renames_file_that_cannot_be_written(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.files())
        (tree / "blocked").mkdir()
        code = main(
            [
                "compare",
                str(tree / "project.ddd.json"),
                str(tree / "project.ddd.json"),
                "--renames",
                str(tree / "blocked"),
            ]
        )
        captured = capsys.readouterr()
        assert code == EXIT_USAGE
        assert "info[missing-id]" in captured.err
        assert "--renames names a directory" in captured.err
        assert captured.err.index("missing-id") < captured.err.index("--renames names")

    def test_a_template_that_fails_to_render(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.files())
        templates = tree / "templates"
        templates.mkdir()
        (templates / "ddd_globals.c.jinja2").write_text(
            "{{ model.no_such_attribute.deeper }}", encoding="utf-8"
        )
        code = main(
            [
                "generate",
                "c",
                str(tree / "project.ddd.json"),
                "-t",
                str(templates),
                "-o",
                str(tree / "out"),
            ]
        )
        captured = capsys.readouterr()
        assert code == EXIT_USAGE
        assert "info[missing-id]" in captured.err
        assert "ddd_globals.c.jinja2" in captured.err
        assert captured.err.index("missing-id") < captured.err.index("ddd_globals.c.jinja2")

    def test_an_address_map_that_cannot_be_read(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.files())
        (tree / "map.json").write_text("{ not json", encoding="utf-8")
        code = main(
            [
                "generate",
                "a2l",
                str(tree / "project.ddd.json"),
                "-o",
                str(tree / "out"),
                "--address-map",
                str(tree / "map.json"),
            ]
        )
        captured = capsys.readouterr()
        assert code == EXIT_USAGE
        assert "info[missing-id]" in captured.err
        assert "not valid json" in captured.err
        assert captured.err.index("missing-id") < captured.err.index("not valid json")

    def test_an_output_file_that_cannot_be_written_is_named(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The directory is fine; one target inside it is a directory itself. Naming the
        directory sent the reader to check its permissions.

        ``ddd_globals.c`` sorts before ``ddd_globals.h`` and so renders and renames first;
        that it never appears is what shows the failure on the second file takes the first
        one back out rather than leaving the run half done. No temporary file survives
        either, wherever in the two files it was writing that the failure actually happened.
        """
        write_tree(tree, self.files())
        out = tree / "out"
        (out / "ddd_globals.h").mkdir(parents=True)
        code = main(
            ["generate", "c", str(tree / "project.ddd.json"), "-t", str(TEMPLATES), "-o", str(out)]
        )
        captured = capsys.readouterr()
        assert code == EXIT_USAGE
        assert "info[missing-id]" in captured.err
        assert "cannot write '" in captured.err and "ddd_globals.h'" in captured.err
        assert not (out / "ddd_globals.c").exists()
        assert not any(out.rglob("*.ddd-staging"))

    def test_json_output_carries_the_findings_too(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.files())
        (tree / "blocked").mkdir()
        code = main(
            [
                "compare",
                str(tree / "project.ddd.json"),
                str(tree / "project.ddd.json"),
                "--renames",
                str(tree / "blocked"),
                "--format",
                "json",
            ]
        )
        captured = capsys.readouterr()
        assert code == EXIT_USAGE
        payload = json.loads(captured.out)
        assert [entry["check"] for entry in payload["diagnostics"]] == ["missing-id"]
        assert "--renames names a directory" in captured.err

    def test_a_run_that_would_write_nothing(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.files())
        code = main(
            [
                "generate",
                "all",
                str(tree / "project.ddd.json"),
                "-o",
                str(tree / "out"),
                "--without",
                "c",
                "--without",
                "a2l",
            ]
        )
        captured = capsys.readouterr()
        assert code == EXIT_USAGE
        assert "info[missing-id]" in captured.err
        assert "would write nothing" in captured.err
        assert captured.err.index("missing-id") < captured.err.index("would write nothing")

    def test_the_same_in_json(self, tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
        write_tree(tree, self.files())
        code = main(
            [
                "generate",
                "all",
                str(tree / "project.ddd.json"),
                "-o",
                str(tree / "out"),
                "--without",
                "c",
                "--without",
                "a2l",
                "--format",
                "json",
            ]
        )
        captured = capsys.readouterr()
        assert code == EXIT_USAGE
        payload = json.loads(captured.out)
        assert [entry["check"] for entry in payload["diagnostics"]] == ["missing-id"]
        assert "would write nothing" in captured.err

    def test_a_plugin_option_refused_beside_a_description(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.files())
        code = main(
            [
                "compare",
                str(tree / "project.ddd.json"),
                str(tree / "project.ddd.json"),
                "--plugin",
                "nowhere.py",
            ]
        )
        captured = capsys.readouterr()
        assert code == EXIT_USAGE
        assert "info[missing-id]" in captured.err
        assert "--plugin names the plugins" in captured.err
        assert captured.err.index("missing-id") < captured.err.index("--plugin names the plugins")

    def test_a_compare_hook_that_raises_under_check_baseline(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["raising.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
                "raising.py": RAISING_COMPARE_PLUGIN,
            },
        )
        code = main(
            [
                "check",
                str(tree / "project.ddd.json"),
                "--baseline",
                str(tree / "project.ddd.json"),
            ]
        )
        captured = capsys.readouterr()
        assert code == EXIT_USAGE
        assert "info[missing-id]" in captured.err
        assert "failed in its compare hook" in captured.err
        assert captured.err.index("missing-id") < captured.err.index("failed in its compare hook")

    def test_a_check_hook_that_raises_leaves_dump_json_stdout_empty(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``ddd dump`` promises stdout to the dictionary alone, in both formats; a step
        that fails after the analysis must keep that promise too, not just a clean run."""
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["raising.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
                "raising.py": RAISING_CHECK_PLUGIN,
            },
        )
        code = main(["dump", str(tree / "project.ddd.json"), "--format", "json"])
        captured = capsys.readouterr()
        assert code == EXIT_USAGE
        assert captured.out == ""
        boundary = captured.err.index("ddd: plugin")
        payload = json.loads(captured.err[:boundary])
        assert payload["summary"]["info"] == 1
        assert "failed in its check hook" in captured.err[boundary:]

    def test_an_unknown_plugin_check_reports_the_load_time_findings_first(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """An override naming a plugin check is held until the project is read; what the
        read already found - here a relaxed ``file-extension`` warning - must not be lost
        under the usage error that follows once no loaded plugin registers it."""
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "plain.json"),
                "plain.json": component("A", declare("local", "X")),
                # The baseline is judged on its own terms - ``-W`` does not reach its
                # analysis - so it has to be a delivery that resolves without a relaxation.
                "baseline.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        project_path = tree / "project.ddd.json"
        severities = ["-W", "file-extension=warning", "-W", "tag/no-such=error"]
        for arguments in (
            ["check", str(project_path), *severities],
            ["compare", str(tree / "baseline.ddd.json"), str(project_path), *severities],
        ):
            code = main(arguments)
            captured = capsys.readouterr()
            assert code == EXIT_USAGE
            assert "warning[file-extension]" in captured.err
            assert "unknown check 'tag/no-such'" in captured.err
            assert captured.err.index("warning[file-extension]") < captured.err.index(
                "unknown check 'tag/no-such'"
            )


class TestVersion:
    """The version is what a bug report quotes, so both spellings have to work."""

    @pytest.mark.parametrize("flag", ["-v", "--version"])
    def test_the_version_is_printed_and_the_run_ends(
        self, flag: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from ddd import __version__

        # argparse exits directly for an action of type "version".
        with pytest.raises(SystemExit) as exit_code:
            main([flag])
        assert exit_code.value.code == EXIT_OK
        assert capsys.readouterr().out.strip() == f"ddd {__version__}"


class TestTemplatesDir:
    """The example templates are a starting point to copy, never a fallback."""

    def test_it_prints_a_directory_holding_templates(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["templates-dir"]) == EXIT_OK
        directory = Path(capsys.readouterr().out.strip())
        assert directory.is_dir()
        rendered = sorted(p.name for p in directory.glob("*.jinja2"))
        assert "ddd_globals.c.jinja2" in rendered
        assert "{component}.h.jinja2" in rendered
        assert "_macros.jinja2" in rendered  # the helper travels with them

    def test_the_printed_directory_really_generates(self, tmp_path: Path) -> None:
        """Whatever the command prints has to be usable as it stands."""
        import contextlib
        import io

        from ddd.cli import main as run

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            run(["templates-dir"])
        directory = out.getvalue().strip()
        assert (
            run(["generate", "all", str(DEMO), "-o", str(tmp_path / "gen"), "-t", directory])
            == EXIT_OK
        )
        assert (tmp_path / "gen" / "ddd_globals.c").is_file()

    def test_an_installation_without_the_examples(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from ddd import backends

        monkeypatch.setattr(backends, "example_template_directory", lambda: None)
        assert main(["templates-dir"]) == EXIT_USAGE
        assert "not part of this installation" in capsys.readouterr().err


class TestSchemaAll:
    """One command for a project setting up its editor, rather than one per file format."""

    def test_it_writes_every_schema_into_a_directory(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        from ddd.cli import SCHEMA_FILENAME, schema_models, schema_text

        output = tmp_path / "schemas"
        assert main(["schema", "all", "-o", str(output)]) == EXIT_OK
        assert "wrote" in capsys.readouterr().err
        for kind in schema_models():
            path = output / SCHEMA_FILENAME.format(kind=kind)
            assert path.read_text(encoding="utf-8") == schema_text(kind)

    def test_it_needs_a_directory(self, capsys: pytest.CaptureFixture[str]) -> None:
        """Several files cannot go to stdout, and silently writing one would be worse."""
        assert main(["schema", "all"]) == EXIT_USAGE
        assert "needs a directory" in capsys.readouterr().err

    def test_a_written_schema_is_what_the_printed_one_is(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """`-o` and stdout must not drift; the committed schemas depend on it."""
        assert main(["schema", "component"]) == EXIT_OK
        printed = capsys.readouterr().out
        target = tmp_path / "one.json"
        assert main(["schema", "component", "-o", str(target)]) == EXIT_OK
        assert target.read_text(encoding="utf-8") == printed


@pytest.mark.parametrize(
    ("in_a", "in_b", "said"),
    [
        (["X"], None, "ok: 1 variable in 1 component is consistent"),
        (["X", "Y"], None, "ok: 2 variables in 1 component are consistent"),
        (["X"], ["X"], "ok: 1 variable in 2 components is consistent"),
        (["X", "Y"], ["X"], "ok: 2 variables in 2 components are consistent"),
    ],
)
def test_the_count_line_agrees_in_number(tree, capsys, in_a, in_b, said):
    """The verb follows the variables counted, not the components: ``1 variable in 2
    components is consistent``, ``2 variables in 1 component are``. The second component,
    where there is one, only consumes ``X``."""
    ids = {"X": "k7m2q9xr4t8w", "Y": "p3n6v8c2d5fz"}

    def scope(name):
        return "output" if name == "X" and in_b is not None else "local"

    files = {
        "a.ddd.json": component("A", *(declare(scope(name), name, id=ids[name]) for name in in_a))
    }
    includes = ["a.ddd.json"]
    if in_b is not None:
        files["b.ddd.json"] = component("B", declare("input", "X"))
        includes.append("b.ddd.json")
    files["project.ddd.json"] = project("P", *includes)
    write_tree(tree, files)
    assert main(["check", str(tree / "project.ddd.json")]) == EXIT_OK
    assert said in capsys.readouterr().err


def test_the_dictionary_carries_the_identity_and_states_the_format(tree, capsys):
    write_tree(
        tree,
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "X", id="k7m2q9xr4t8w")),
        },
    )
    assert main(["dump", str(tree / "project.ddd.json")]) == EXIT_OK
    dumped = json.loads(capsys.readouterr().out)
    assert dumped["format"] == DICTIONARY_FORMAT
    assert dumped["objects"][0]["id"] == "k7m2q9xr4t8w"


def test_the_dump_states_a_null_id_for_an_object_that_carries_none(tree, capsys):
    """``id`` serializes like every other optional field of the model.

    Unstated, it writes ``null`` exactly as ``section``, ``raster`` and ``condition`` do -
    there is no consumer of a dumped dictionary to protect from the key's arrival.
    """
    write_tree(
        tree,
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "X")),
        },
    )
    assert main(["dump", str(tree / "project.ddd.json")]) == EXIT_OK
    dumped = json.loads(capsys.readouterr().out)
    assert dumped["objects"][0]["id"] is None


class TestDumpToAFile:
    """``-o`` changes where the dictionary goes; the text, the exit code and the findings stay.

    A build wants the dictionary in a file, and a redirection leaves the bytes to the shell:
    Windows PowerShell writes a byte order mark and crlf, and every shell empties the target
    before the tool has even started. The file is therefore written the way ``generate``
    writes an artefact, while everything a reader of stdout relied on - the text, the exit
    code, the findings on stderr - stays what it was.
    """

    CLEAN: ClassVar[dict[str, Any]] = {
        "project.ddd.json": project("P", "a.ddd.json"),
        "a.ddd.json": component("A", declare("local", "X", description="Température")),
    }
    """Resolves without an error, and carries text beyond ascii, which a codepage would show."""

    WITH_ERRORS: ClassVar[dict[str, Any]] = {
        "project.ddd.json": project("P", "a.ddd.json"),
        "a.ddd.json": component("A", declare("local", "X"), declare("input", "Unproduced")),
    }
    """Resolves, and reports an error: an input no component produces."""

    @pytest.mark.parametrize(
        ("files", "code"),
        [(CLEAN, EXIT_OK), (WITH_ERRORS, EXIT_FINDINGS)],
        ids=["clean", "with-errors"],
    )
    def test_the_file_holds_what_stdout_would_have_carried(
        self,
        files: dict[str, Any],
        code: int,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Byte for byte - utf-8, no byte order mark, lf - and with the same exit code: a
        project whose errors still let it resolve is written, exactly as it is printed."""
        write_tree(tree, files)
        source = str(tree / "project.ddd.json")
        assert main(["dump", source]) == code
        printed = capsys.readouterr().out
        target = tree / "dictionary.json"
        assert main(["dump", source, "-o", str(target)]) == code
        assert capsys.readouterr().out == ""
        assert target.read_bytes() == printed.encode("utf-8")

    def test_a_file_that_would_not_change_is_left_alone(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Its timestamp is what a build compares; a rewrite would re-run whatever reads it."""
        write_tree(tree, self.CLEAN)
        target = tree / "dictionary.json"
        shown = re.escape(target.as_posix())
        arguments = ["dump", str(tree / "project.ddd.json"), "-o", str(target)]
        assert main(arguments) == EXIT_OK
        assert re.search(rf"^wrote\s+{shown} \(created\)$", capsys.readouterr().err, re.M)
        os.utime(target, (1_000_000_000, 1_000_000_000))
        assert main(arguments) == EXIT_OK
        assert re.search(rf"^unchanged\s+{shown}$", capsys.readouterr().err, re.M)
        assert target.stat().st_mtime == 1_000_000_000

    def test_it_creates_the_directory_it_writes_into(self, tree: Path) -> None:
        """A release step names where the dictionary goes before anything has made that place."""
        write_tree(tree, self.CLEAN)
        target = tree / "release" / "1.4.0" / "dictionary.json"
        assert main(["dump", str(tree / "project.ddd.json"), "-o", str(target)]) == EXIT_OK
        assert target.is_file()

    def test_a_project_that_does_not_resolve_leaves_the_file_as_it_was(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """There is no dictionary to write, so the last one stays; a redirection would have
        emptied it before the run even started."""
        target = tree / "dictionary.json"
        target.write_bytes(b"the previous dictionary\n")
        arguments = ["dump", str(tree / "missing.ddd.json"), "-o", str(target)]
        assert main(arguments) == EXIT_FINDINGS
        assert "file-not-found" in capsys.readouterr().err
        assert target.read_bytes() == b"the previous dictionary\n"

    def test_an_error_stops_generate_and_not_the_dump_of_the_same_project(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The two commands that write "what ``dump`` prints" part here, so the spec says it.

        ``generate`` gates its artefacts on the findings - a delivery is never generated from a
        project with errors - while ``dump`` describes the project as it is, errors and all,
        which is what makes it the thing to archive beside a delivery that failed. A build
        therefore reads the exit code rather than the presence of the file.
        """
        write_tree(tree, self.WITH_ERRORS)
        source = str(tree / "project.ddd.json")
        dumped = tree / "dumped.json"
        generated = tree / "gen" / "generated.json"
        assert main(["dump", source, "-o", str(dumped)]) == EXIT_FINDINGS
        assert dumped.is_file()
        arguments = ["generate", "a2l", source, "-o", str(tree / "gen")]
        assert main([*arguments, "--dictionary", str(generated)]) == EXIT_FINDINGS
        assert not generated.exists()
        assert "missing-producer" in capsys.readouterr().err

    def test_a_target_that_cannot_be_written_is_a_usage_error_after_the_findings(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A file standing where the directory goes is the caller's mistake: one line and
        exit 2, after the findings of the run - which is the run whose findings are needed."""
        write_tree(tree, self.CLEAN)
        (tree / "afile").write_text("", encoding="utf-8")
        target = tree / "afile" / "dictionary.json"
        assert main(["dump", str(tree / "project.ddd.json"), "-o", str(target)]) == EXIT_USAGE
        err = capsys.readouterr().err
        assert "info[missing-id]" in err
        assert f"cannot write '{target.as_posix()}'" in err
        assert err.index("info[missing-id]") < err.index("cannot write")

    def test_in_json_a_target_that_cannot_be_written_leaves_stdout_empty(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The findings reported ahead of the usage error go to stderr, as every report of
        ``dump`` does: stdout belongs to the dictionary, and there is none to print."""
        write_tree(tree, self.CLEAN)
        (tree / "afile").write_text("", encoding="utf-8")
        target = tree / "afile" / "dictionary.json"
        arguments = ["dump", str(tree / "project.ddd.json"), "-o", str(target), "--format", "json"]
        assert main(arguments) == EXIT_USAGE
        captured = capsys.readouterr()
        assert captured.out == ""
        boundary = captured.err.index("ddd: cannot write")
        assert json.loads(captured.err[:boundary])["summary"]["info"] == 1

    def test_in_json_the_written_file_is_reported_with_the_findings_on_stderr(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """In the document ``dump`` already sends to stderr, the way ``generate`` reports a
        file in its own; stdout stays empty in both formats."""
        write_tree(tree, self.CLEAN)
        target = tree / "dictionary.json"
        arguments = ["dump", str(tree / "project.ddd.json"), "-o", str(target), "--format", "json"]
        assert main(arguments) == EXIT_OK
        captured = capsys.readouterr()
        assert captured.out == ""
        payload = json.loads(captured.err)
        assert payload["summary"] == {"error": 0, "warning": 0, "info": 1}
        assert payload["generated"] == [{"path": target.as_posix(), "status": "created"}]


class TestGenerateTheDictionary:
    """``--dictionary`` writes the dictionary a run generates from, beside what it generates.

    In the same run - one analysis, one report of its findings - and in the same write as the
    artefacts, so that all of them are written or none is, and a build never keeps a dictionary
    that does not describe the files beside it.
    """

    def a2l(
        self, output: Path, dictionary: Path | str, *extra: str, project: Path = DEMO
    ) -> list[str]:
        """``generate a2l``, the artefact that needs no templates, with the dictionary asked for."""
        arguments = ["generate", "a2l", str(project), "-o", str(output)]
        return [*arguments, "--dictionary", str(dictionary), *extra]

    @pytest.mark.parametrize("artefact", ["c", "a2l", "all"])
    def test_every_artefact_writes_what_dump_prints(
        self, artefact: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["dump", str(DEMO)]) == EXIT_OK
        printed = capsys.readouterr().out
        target = tmp_path / "gen" / "DemoDevice.dictionary.json"
        templates = [] if artefact == "a2l" else ["-t", str(TEMPLATES)]
        arguments = ["generate", artefact, str(DEMO), "-o", str(tmp_path / "gen"), *templates]
        assert main([*arguments, "--dictionary", str(target)]) == EXIT_OK
        assert target.read_bytes() == printed.encode("utf-8")

    def test_it_is_reported_with_the_artefacts(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        target = tmp_path / "gen" / "DemoDevice.dictionary.json"
        assert main([*self.a2l(tmp_path / "gen", target), "--format", "json"]) == EXIT_OK
        generated = json.loads(capsys.readouterr().out)["generated"]
        assert {"path": target.as_posix(), "status": "created"} in generated

    def test_a_run_whose_checks_fail_writes_no_dictionary(self, tmp_path: Path) -> None:
        """The gate the artefacts go through: nothing is written from a project with errors."""
        target = tmp_path / "dictionary.json"
        assert main(self.a2l(tmp_path / "gen", target, project=INCONSISTENT)) == EXIT_FINDINGS
        assert not target.exists()

    def test_a_dry_run_reports_it_and_writes_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        target = tmp_path / "gen" / "DemoDevice.dictionary.json"
        assert main(self.a2l(tmp_path / "gen", target, "--dry-run")) == EXIT_OK
        shown = re.escape(target.as_posix())
        assert re.search(rf"^would write\s+{shown} \(created\)$", capsys.readouterr().err, re.M)
        assert not target.exists()

    @pytest.mark.parametrize("blocked", ["dictionary", "a2l"])
    def test_it_is_written_with_the_artefacts_or_none_of_them_is(
        self, blocked: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """One write for all of them: whichever file cannot be written, the other one the run
        created is taken back - a dictionary never outlives the artefacts it describes, and an
        artefact never appears without the dictionary asked for beside it."""
        output = tmp_path / "gen"
        files = {
            "dictionary": output / "blocker" / "DemoDevice.dictionary.json",
            "a2l": output / "DemoDevice.a2l",
        }
        if blocked == "dictionary":
            output.mkdir()
            output.joinpath("blocker").write_text("", encoding="utf-8")
        else:
            files[blocked].mkdir(parents=True)
        assert main(self.a2l(output, files["dictionary"])) == EXIT_USAGE
        assert f"cannot write '{files[blocked].as_posix()}'" in capsys.readouterr().err
        assert not any(path.exists() for name, path in files.items() if name != blocked)

    def test_a_path_an_artefact_is_written_to_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Two writes to one file would keep whichever came last; the run refuses before either."""
        output = tmp_path / "gen"
        assert main(self.a2l(output, output / "DemoDevice.a2l")) == EXIT_USAGE
        assert "would both write 'DemoDevice.a2l'" in capsys.readouterr().err
        assert not output.exists()

    def test_the_name_the_runs_manifest_is_kept_under_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The manifest is the record of what the run wrote there, so a dictionary under its name
        would be taken for that record by the next run. It was refused with a message about the
        length of the path, which is not the reason."""
        output = tmp_path / "gen"
        output.mkdir()
        assert main(self.a2l(output, output / ".ddd-manifest.json")) == EXIT_USAGE
        said = capsys.readouterr().err
        assert (
            "the dictionary would be written as '.ddd-manifest.json', which is the name the "
            "manifest of this run is kept under; give --dictionary another file"
        ) in said
        assert "characters" not in said
        assert not (output / "DemoDevice.a2l").exists()

    def test_a_run_left_with_the_dictionary_alone_still_writes_it(self, tmp_path: Path) -> None:
        """``--without`` may take every built-in artefact away; the dictionary is still a file
        this run writes, so the run is not refused as one that would write nothing."""
        target = tmp_path / "dictionary.json"
        arguments = ["generate", "all", str(DEMO), "-o", str(tmp_path / "gen")]
        arguments += ["--without", "c", "--without", "a2l", "--dictionary", str(target)]
        assert main(arguments) == EXIT_OK
        assert target.is_file()

    def test_a_relative_path_is_taken_from_the_working_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Like every other path on the command line, and unlike a file a backend names: the
        output directory does not prefix it."""
        monkeypatch.chdir(tmp_path)
        assert main(self.a2l(Path("gen"), "dictionary.json")) == EXIT_OK
        assert (tmp_path / "dictionary.json").is_file()
        assert not (tmp_path / "gen" / "dictionary.json").exists()


class TestWhatAFailedReadOrWriteSays:
    """A file the run could not read or write is named, beside what it was doing with it.

    ``compare`` and ``generate`` already say ``cannot write the --renames file '...'`` and
    ``cannot write '...'``; three other paths handed the caller the bare errno text, which
    names neither the option nor the purpose - ``ddd: [Errno 13] Permission denied: 'adir'``
    is the whole of what a build read.
    """

    def test_an_address_map_that_cannot_be_read_names_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = ["generate", "a2l", str(DEMO), "-o", str(tmp_path / "gen")]
        assert main([*arguments, "--address-map", str(tmp_path / "nosuch.json")]) == EXIT_USAGE
        assert "cannot read the address map" in capsys.readouterr().err

    def test_an_address_map_that_is_a_directory_names_it_too(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The other errno a map arrives with, and the one python words the least usefully."""
        (tmp_path / "amap").mkdir()
        arguments = ["generate", "a2l", str(DEMO), "-o", str(tmp_path / "gen")]
        assert main([*arguments, "--address-map", str(tmp_path / "amap")]) == EXIT_USAGE
        assert "cannot read the address map" in capsys.readouterr().err

    def test_a_schema_that_cannot_be_written_names_the_file(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``all`` takes a directory; given a file, the mkdir failed on the first schema and
        answered `[WinError 183] Cannot create a file when that file already exists`."""
        from ddd.cli import SCHEMA_FILENAME

        standing = tmp_path / "afile.txt"
        standing.write_text("not a directory\n", encoding="utf-8")
        assert main(["schema", "all", "-o", str(standing)]) == EXIT_USAGE
        target = f"{standing.as_posix()}/{SCHEMA_FILENAME.format(kind='component')}"
        assert f"cannot write '{target}'" in capsys.readouterr().err

    def test_one_schema_into_a_directory_says_the_same(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        target = tmp_path / "adir"
        target.mkdir()
        assert main(["schema", "component", "-o", str(target)]) == EXIT_USAGE
        assert f"-o names a directory, '{target.as_posix()}'" in capsys.readouterr().err

    def test_a_build_record_that_cannot_be_written_names_the_file(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tmp_path / "afile").write_text("", encoding="utf-8")
        target = tmp_path / "afile" / "record.json"
        assert main(["build-info", str(DEMO), "-o", str(target)]) == EXIT_USAGE
        assert f"cannot write '{target.as_posix()}'" in capsys.readouterr().err


class TestADumpHandedToTheWrongCommand:
    """A dumped dictionary is the one json a user of DDD has at hand beside a description.

    Handed to ``check``, ``list`` or ``dump``, it is said to be a dumped data dictionary, with
    the command that takes it. Read as a vocabulary file, the top-level keys it carries would
    state too many kinds at once - "file has 'types' and 'constants' and 'rasters' at the top
    level; it must have exactly one" - which describes a file nobody wrote.
    """

    FILES: ClassVar[dict[str, Any]] = {
        "project.ddd.json": project("P", "a.ddd.json"),
        "a.ddd.json": component("A", declare("local", "X")),
    }

    def archive(self, tree: Path, capsys: pytest.CaptureFixture[str]) -> str:
        write_tree(tree, self.FILES)
        target = tree / "v1.3.ddd.json"
        arguments = ["dump", str(tree / "project.ddd.json"), "-o", str(target)]
        assert main([*arguments, "-W", "missing-id=ignore"]) == EXIT_OK
        capsys.readouterr()
        return str(target)

    @pytest.mark.parametrize("command", ["check", "list", "dump"])
    def test_it_says_what_the_file_is_and_which_command_takes_it(
        self, command: str, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        archived = self.archive(tree, capsys)
        assert main([command, archived]) == EXIT_FINDINGS
        err = capsys.readouterr().err
        assert "is a dumped data dictionary" in err
        assert "ddd compare" in err
        assert "it must have exactly one" not in err

    def test_the_vocabulary_message_is_still_there_for_a_vocabulary_file(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The control: a description stating two kinds at once is what that message is for."""
        write_tree(tree, {"both.ddd.json": {"types": [], "constants": []}})
        assert main(["check", str(tree / "both.ddd.json")]) == EXIT_FINDINGS
        assert "it must have exactly one" in capsys.readouterr().err


class TestTheOptionsAreSpelledOut:
    """No option is accepted by a prefix of its name.

    argparse offers every unambiguous abbreviation by default, so ``--stand`` and ``--dict``
    were accepted - and a script spelling one of them breaks the day a second option starts
    with the same letters, with argparse's "ambiguous option" as the only clue. What a
    command accepts is part of the tool's interface; what it happens not to be ambiguous
    about today is not.
    """

    def test_an_abbreviated_option_of_a_command_is_refused(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as exit_code:
            main(["check", str(DEMO), "--stand"])
        assert exit_code.value.code == EXIT_USAGE
        assert "unrecognized arguments: --stand" in capsys.readouterr().err

    def test_an_abbreviated_option_of_an_artefact_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = ["generate", "a2l", str(DEMO), "-o", str(tmp_path / "gen")]
        with pytest.raises(SystemExit) as exit_code:
            main([*arguments, "--dict", str(tmp_path / "d.json"), "--dry-run"])
        assert exit_code.value.code == EXIT_USAGE
        assert "unrecognized arguments: --dict" in capsys.readouterr().err

    def test_the_option_itself_still_works(self, capsys: pytest.CaptureFixture[str]) -> None:
        """The control: only the abbreviation is gone, and the short flags still group."""
        assert main(["check", str(EXAMPLES / "layout" / "storage.ddd.json"), "--standalone"]) == 0
        assert "ok:" in capsys.readouterr().err


class TestAClosedPipe:
    """``ddd schema component | head -1`` is a reader that stopped reading, not an error.

    The run ends at what its command decided before it printed, and says nothing: reported as a
    usage error, one line of errno text and exit 2, the broken pipe would fail a paging script on
    the tool's side under ``set -o pipefail``. A reader gone before the run wrote anything is met as
    the run ends, and both streams are then pointed at the null device: left to the flush as the
    interpreter ends, past every clause of ``main``, what stayed in a buffer would print
    ``Exception ignored`` and exit 120. Windows reports that reader as ``EINVAL``, which a stream's
    own write or flush reads as the closed pipe it is, not as an invalid argument.

    A test that closes one stream hands the other to ``capsys`` or to a stand-in: a closed pipe
    points both at the null device, and pytest's own capture is a descriptor as well.
    """

    class _Closed:
        """A standard stream whose reader is gone; ``fileno`` is what a captured stream
        refuses."""

        def write(self, text: str) -> int:
            raise BrokenPipeError(errno.EPIPE, "Broken pipe")

        def flush(self) -> None:
            raise BrokenPipeError(errno.EPIPE, "Broken pipe")

        def fileno(self) -> int:
            raise OSError(errno.EBADF, "Bad file descriptor")

    class _ClosedOnFd(_Closed):
        """The same, on a real file descriptor, so the redirection below can be watched."""

        def __init__(self, descriptor: int) -> None:
            self._descriptor = descriptor

        def fileno(self) -> int:
            return self._descriptor

    class _Held(_ClosedOnFd):
        """The same as a real stream into a pipe meets it: what it is given waits in a buffer,
        and the closed pipe is met when that is flushed."""

        def write(self, text: str) -> int:
            return len(text)

    class _Invalid(_Closed):
        """The same stream as Windows reports it: ``EINVAL``, a plain ``OSError``."""

        def write(self, text: str) -> int:
            raise OSError(errno.EINVAL, "Invalid argument")

        def flush(self) -> None:
            raise OSError(errno.EINVAL, "Invalid argument")

    def test_the_run_ends_quietly_and_successfully(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr("sys.stdout", self._Closed())
        assert main(["schema", "component"]) == EXIT_OK
        assert capsys.readouterr().err == ""

    def test_what_is_left_of_stdout_goes_to_the_null_device(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Python flushes what it buffered when the interpreter ends; a stdout still pointing
        at the closed pipe prints ``Exception ignored ... BrokenPipeError`` after the run."""
        spare = os.open(tmp_path / "spare", os.O_WRONLY | os.O_CREAT)
        try:
            monkeypatch.setattr("sys.stdout", self._ClosedOnFd(spare))
            assert main(["schema", "component"]) == EXIT_OK
            os.write(spare, b"whatever is still buffered")
        finally:
            os.close(spare)
        assert (tmp_path / "spare").read_bytes() == b""
        assert capsys.readouterr().err == ""

    @pytest.mark.parametrize("arguments", [["--format", "json"], []])
    def test_a_closed_pipe_keeps_the_verdict_of_a_failing_check(
        self, arguments: list[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("sys.stdout", self._Closed())
        monkeypatch.setattr("sys.stderr", self._Closed())
        assert main(["check", str(INCONSISTENT), *arguments]) == EXIT_FINDINGS

    @pytest.mark.parametrize(
        ("project", "code"),
        [(INCONSISTENT, EXIT_FINDINGS), (DEMO, EXIT_OK)],
        ids=["errors", "clean"],
    )
    def test_a_reader_of_stdout_that_stops_leaves_the_verdict_in_silence(
        self,
        project: Path,
        code: int,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """``ddd check p --format json | head -1`` ended at 0, so under ``set -o pipefail`` a gate
        passed a project with errors, the likelier the more it had: a report that outgrows the
        pipe is the one cut short. A clean one still ends at 0, as a pager over it should."""
        monkeypatch.setattr("sys.stdout", self._Closed())
        assert main(["check", str(project), "--format", "json"]) == code
        assert capsys.readouterr().err == ""

    @pytest.mark.parametrize(
        ("project", "code"),
        [(INCONSISTENT, EXIT_FINDINGS), (DEMO, EXIT_USAGE)],
        ids=["errors", "clean"],
    )
    @pytest.mark.parametrize("closed", [_Closed, _Invalid], ids=["a closed pipe", "on windows"])
    def test_a_closed_stderr_is_never_0(
        self,
        closed: type[_Closed],
        project: Path,
        code: int,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """The text report goes to stderr, and a clean check's is its ``ok:`` line. A run that
        could not make its report has not said that it found nothing: it ends at 1 where an
        error stands, and at 2, what a run that could not do as asked ends at, where none does.
        """
        if closed is self._Invalid:
            monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr("sys.stderr", closed())
        assert main(["check", str(project)]) == code
        assert capsys.readouterr().out == ""

    VERDICTS: ClassVar[dict[str, list[str]]] = {
        "compare, a side unread": ["compare", "{tmp}/gone.ddd.json", "{inconsistent}"],
        "compare": ["compare", "{inconsistent}", "{inconsistent}"],
        "generate, a project unread": ["generate", "c", "{tmp}/gone.ddd.json", "-t", "{c}"],
        "generate, a project with errors": ["generate", "c", "{inconsistent}", "-t", "{c}"],
        "generate --force": ["generate", "c", "{inconsistent}", "-t", "{c}", "--force"],
        "list, a project unread": ["list", "{tmp}/gone.ddd.json"],
        "list": ["list", "{inconsistent}"],
        "dump, a project unread": ["dump", "{tmp}/gone.ddd.json"],
        "dump": ["dump", "{inconsistent}"],
        "from-elf, an error": ["tool", "from-elf", "{image}", "Cal_Gain", "Type_Pointer"],
        "from-elf --force": ["tool", "from-elf", "{image}", "Cal_Gain", "Type_Pointer", "--force"],
        "id": ["id", "--assign", "{tmp}/broken.ddd.json"],
        "sources, a project unread": ["sources", "{tmp}/gone.ddd.json"],
        "artefacts, a project unread": ["artefacts", "{tmp}/gone.ddd.json"],
    }
    """Each place a command ends with findings, by the command line that reaches it."""

    @pytest.mark.parametrize(
        ("reached", "output_format"),
        [
            (reached, output_format)
            for reached in sorted(VERDICTS)
            for output_format in (["text"] if reached == "id" else ["text", "json"])
        ],
    )
    def test_each_command_keeps_the_verdict_it_decided(
        self, reached: str, output_format: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A command decides the code it ends at before it prints what can meet a closed pipe,
        so a reader who stops early takes nothing of it, whichever way the command ends."""
        (tmp_path / "broken.ddd.json").write_text("not json", encoding="utf-8")
        places = {"tmp": tmp_path.as_posix(), "inconsistent": str(INCONSISTENT)}
        places |= {"c": str(TEMPLATES), "image": str(X86)}
        arguments = [argument.format(**places) for argument in self.VERDICTS[reached]]
        if arguments[0] == "generate":
            arguments += ["-o", str(tmp_path / "generated")]
        if arguments[0] != "id":  # which takes no ``--format``, and is asked once
            arguments += ["--format", output_format]
        monkeypatch.setattr("sys.stdout", self._Closed())
        monkeypatch.setattr("sys.stderr", self._Closed())
        assert main(arguments) == EXIT_FINDINGS

    def test_a_report_refused_at_the_last_flush_is_never_0(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A stderr that holds what the run printed until it is flushed meets the closed pipe at
        the run's last flush: answered there, inside the run, a clean check whose report was
        never made ends at 2 rather than at the 0 the command returned."""
        spare = os.open(tmp_path / "spare", os.O_WRONLY | os.O_CREAT)
        try:
            monkeypatch.setattr("sys.stderr", self._Held(spare))
            assert main(["check", str(DEMO)]) == EXIT_USAGE
        finally:
            os.close(spare)
        assert capsys.readouterr().out == ""

    def test_a_verdict_ends_with_its_run(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """One process may run ``main`` more than once, as this suite does: a check that found
        errors leaves no verdict behind for a later run that decides none."""
        assert main(["check", str(INCONSISTENT), "--format", "json"]) == EXIT_FINDINGS
        monkeypatch.setattr("sys.stdout", self._Closed())
        assert main(["schema", "component"]) == EXIT_OK
        assert capsys.readouterr().err == ""

    def test_the_streams_are_given_back_as_they_were_handed_over(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``main`` watches both streams while it runs, and whoever called it gets back the very
        streams they set, closed pipe or not."""
        stdout, stderr = self._Closed(), sys.stderr
        monkeypatch.setattr("sys.stdout", stdout)
        assert main(["schema", "component"]) == EXIT_OK
        assert sys.stdout is stdout
        assert sys.stderr is stderr

    def test_what_argparse_prints_is_answered_inside_the_run(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``ddd --version | true``: argparse prints and leaves by ``SystemExit``, and what it
        printed was flushed only as the interpreter ended. Flushed inside the run, the closed
        pipe is the run's to answer, and nothing is left for the interpreter to fail on."""
        spare = os.open(tmp_path / "spare", os.O_WRONLY | os.O_CREAT)
        try:
            monkeypatch.setattr("sys.stdout", self._ClosedOnFd(spare))
            assert main(["--version"]) == EXIT_OK
            os.write(spare, b"whatever is still buffered")
        finally:
            os.close(spare)
        assert (tmp_path / "spare").read_bytes() == b""
        assert capsys.readouterr().err == ""

    def test_both_streams_are_pointed_at_the_null_device(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Whichever lost its reader: the interpreter flushes both as it ends, and stderr is
        often the same pipe as stdout (``2>&1 | head``)."""
        spare = os.open(tmp_path / "spare", os.O_WRONLY | os.O_CREAT)
        try:
            with (tmp_path / "stderr").open("w", encoding="utf-8") as stderr:
                monkeypatch.setattr("sys.stdout", self._ClosedOnFd(spare))
                monkeypatch.setattr("sys.stderr", stderr)
                assert main(["schema", "component"]) == EXIT_OK
                os.write(spare, b"left in stdout")
                os.write(stderr.fileno(), b"left in stderr")
        finally:
            os.close(spare)
        assert (tmp_path / "spare").read_bytes() == b""
        assert (tmp_path / "stderr").read_bytes() == b""

    def test_findings_a_usage_error_prints_into_a_closed_pipe_leave_nothing_behind(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A usage error after the analysis prints the findings first, in json on stdout here,
        and its reader may be gone by then: the run still ends at 2, and what it printed there
        goes to the null device rather than to the interpreter's last flush."""
        spare = os.open(tmp_path / "spare", os.O_WRONLY | os.O_CREAT)
        try:
            monkeypatch.setattr("sys.stdout", self._Held(spare))
            arguments = ["check", str(INCONSISTENT), "--format", "json"]
            assert main([*arguments, "-W", "nosuch/check=ignore"]) == EXIT_USAGE
            os.write(spare, b"whatever is still buffered")
        finally:
            os.close(spare)
        assert (tmp_path / "spare").read_bytes() == b""
        assert "nosuch/check" in capsys.readouterr().err

    @pytest.mark.parametrize("arguments", [["schema", "component"], ["--version"]])
    def test_on_windows_a_reader_gone_is_a_closed_pipe_not_an_invalid_argument(
        self,
        arguments: list[str],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """On Windows, ``ddd schema component | true`` ends at 0 and says nothing: the ``EINVAL`` a
        reader gone fails the write with is the closed pipe it is there, where read as an invalid
        argument it would end the run with ``ddd: [Errno 22] Invalid argument`` and exit 2.
        ``schema`` meets it in its own write, ``--version`` in the flush after argparse, which
        ignores a failing write of its own."""
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr("sys.stdout", self._Invalid())
        assert main(arguments) == EXIT_OK
        assert capsys.readouterr().err == ""

    def test_on_windows_an_invalid_argument_of_anything_else_stays_a_usage_error(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``EINVAL`` is a closed pipe only where a stream's own write or flush answers it: said
        of a path, or by a plugin, it still means what it says."""

        def schema_text(kind: str, plugins: Any = ()) -> str:
            raise OSError(errno.EINVAL, "Invalid argument")

        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr("ddd.cli.schema_text", schema_text)
        assert main(["schema", "component"]) == EXIT_USAGE
        assert capsys.readouterr().err == "ddd: [Errno 22] Invalid argument\n"

    def test_on_windows_a_stream_failing_otherwise_stays_a_usage_error(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A full disk under a redirected stdout is no reader gone."""

        class Full:
            def write(self, text: str) -> int:
                raise OSError(errno.ENOSPC, "No space left on device")

            def flush(self) -> None:
                pass

        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr("sys.stdout", Full())
        assert main(["schema", "component"]) == EXIT_USAGE
        assert capsys.readouterr().err == "ddd: [Errno 28] No space left on device\n"

    def test_elsewhere_an_invalid_argument_of_stdout_stays_a_usage_error(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Only Windows answers a closed pipe with ``EINVAL``: on any other system it means what
        it says."""
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.setattr("sys.stdout", self._Invalid())
        assert main(["schema", "component"]) == EXIT_USAGE
        assert "[Errno 22] Invalid argument" in capsys.readouterr().err

    def test_a_stream_closed_before_the_run_is_left_as_python_left_it(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A descriptor closed before the interpreter started (``ddd schema component >&-``)
        leaves ``sys.stdout`` at ``None``, which a ``print`` writes nothing to."""
        monkeypatch.setattr("sys.stdout", None)
        assert main(["schema", "component"]) == EXIT_OK
        assert capsys.readouterr().err == ""

    def test_a_system_with_no_null_device_still_gets_its_streams_back(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A sandbox with no ``/dev/null`` refuses the null device the streams are pointed at: what
        they still hold stays where they point, and the run ends at its code with the very streams
        it was handed given back, where a refusal that escaped ``main`` would leave the streams it
        watched in place of those."""
        opened = os.open
        asked: list[Any] = []

        def refused(path: Any, flags: int, *rest: Any, **keywords: Any) -> int:
            asked.append(path)
            if path == os.devnull:
                raise FileNotFoundError(errno.ENOENT, "No such file or directory", path)
            return opened(path, flags, *rest, **keywords)

        stdout, stderr = self._Closed(), sys.stderr
        monkeypatch.setattr("sys.stdout", stdout)
        os_opening(monkeypatch, "ddd.cli", refused)
        assert main(["schema", "component"]) == EXIT_OK
        assert sys.stdout is stdout
        assert sys.stderr is stderr
        assert capsys.readouterr().err == ""
        assert asked
        assert set(asked) == {os.devnull}

    def test_an_interrupt_at_the_last_flush_still_gets_the_streams_back(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Ctrl-C while the run's last flush waits on a pipe: the interrupt is the user's own and
        leaves ``main`` as it came, with the streams it was handed given back all the same."""

        class Interrupted:
            def __init__(self) -> None:
                self.flushes = 0

            def write(self, text: str) -> int:
                return len(text)

            def flush(self) -> None:
                self.flushes += 1
                if self.flushes > 1:
                    raise KeyboardInterrupt

        stdout, stderr = Interrupted(), sys.stderr
        monkeypatch.setattr("sys.stdout", stdout)
        with pytest.raises(KeyboardInterrupt):
            main(["schema", "component"])
        assert sys.stdout is stdout
        assert sys.stderr is stderr


class TestAClosedPipeInAProcessOfItsOwn:
    """What only a process of its own shows: the code that reaches the shell.

    A stream into a pipe is buffered, so a closed pipe is met at a flush, and python flushes
    both streams once more as it ends: one that still points at the pipe then fails again,
    prints ``Exception ignored`` where nobody reads it, and makes the exit code 120, whatever
    ``main`` returned. A stream replaced in process meets none of that.
    """

    @staticmethod
    def with_a_reader_gone(arguments: list[str], stream: str) -> subprocess.CompletedProcess[bytes]:
        """``ddd`` with ``stream`` a pipe whose reading end was closed before the run began, so
        that the first write the run makes into it meets a closed pipe."""
        read, write = os.pipe()
        os.close(read)
        try:
            return subprocess.run(
                [sys.executable, "-m", "ddd", *arguments],
                stdout=write if stream == "stdout" else subprocess.DEVNULL,
                stderr=write if stream == "stderr" else subprocess.PIPE,
                cwd=EXAMPLES.parent,
                env=child_environment(),
                check=False,
            )
        finally:
            os.close(write)

    @pytest.mark.parametrize(
        ("arguments", "stream", "code"),
        [
            (["--version"], "stdout", EXIT_OK),
            (["--help"], "stdout", EXIT_OK),
            (["cmake-dir"], "stdout", EXIT_OK),
            (["checks"], "stdout", EXIT_OK),
            (["schema", "component"], "stdout", EXIT_OK),
            (["check", str(DEMO), "--format", "json"], "stdout", EXIT_OK),
            (["check", str(INCONSISTENT), "--format", "json"], "stdout", EXIT_FINDINGS),
            (["list", str(INCONSISTENT)], "stdout", EXIT_FINDINGS),
            (["dump", str(INCONSISTENT)], "stdout", EXIT_FINDINGS),
            (["check", str(INCONSISTENT)], "stderr", EXIT_FINDINGS),
            (["check", str(DEMO)], "stderr", EXIT_USAGE),
            (["check", str(INCONSISTENT), "-W", "nosuch/check=ignore"], "stderr", EXIT_USAGE),
        ],
        ids=[
            "--version",
            "--help",
            "cmake-dir",
            "checks",
            "schema",
            "a clean check in json",
            "a failing check in json",
            "list",
            "dump",
            "a failing check's report",
            "a clean check's report",
            "a usage error's line",
        ],
    )
    def test_a_reader_gone_before_the_first_line_leaves_the_code_to_the_run(
        self, arguments: list[str], stream: str, code: int
    ) -> None:
        ran = self.with_a_reader_gone(arguments, stream)
        assert ran.returncode == code, ran.stderr
        assert ran.stderr in (None, b"")

    @pytest.fixture
    def many(self, tmp_path: Path) -> Path:
        """A project of 4,000 errors, whose report outgrows any pipe and any buffer: its reader
        stops while the run still has most of it to write."""
        inputs = [declare("input", f"Input{index}") for index in range(4000)]
        write_tree(
            tmp_path,
            {"p.ddd.json": project("P", "c.ddd.json"), "c.ddd.json": component("C", *inputs)},
        )
        return tmp_path / "p.ddd.json"

    @pytest.mark.parametrize(
        ("output_format", "stream"),
        [("json", "stdout"), ("text", "stderr")],
        ids=["json on stdout", "text on stderr"],
    )
    def test_a_reader_that_stops_after_one_line_keeps_the_verdict(
        self, many: Path, output_format: str, stream: str
    ) -> None:
        """``ddd check p --format json | head -1`` and ``ddd check p 2>&1 | head -1``. The text
        report cut on stderr ended at 0 in process and at 120 in a process of its own, where
        what stderr still held failed again as the interpreter ended."""
        with subprocess.Popen(
            [sys.executable, "-m", "ddd", "check", str(many), "--format", output_format],
            stdout=subprocess.PIPE if stream == "stdout" else subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            cwd=EXAMPLES.parent,
            env=child_environment(),
        ) as process:
            reader = process.stdout if stream == "stdout" else process.stderr
            assert reader is not None
            assert process.stderr is not None
            assert reader.readline()
            reader.close()
            said = b"" if stream == "stderr" else process.stderr.read()
            assert (process.wait(timeout=120), said) == (EXIT_FINDINGS, b"")


class TestATargetWithNoName:
    """``-o .`` names a directory, and the refusal says so in the tool's own words.

    The writer stages beside the target, and a path with no final component has nothing to stage
    beside: handed to the writer, it would end the run with python's
    ``WindowsPath('.') has an empty name`` - a message about pathlib, printed as the whole of what
    the run had to say.
    """

    FILES: ClassVar[dict[str, Any]] = {
        "project.ddd.json": project("P", "a.ddd.json"),
        "a.ddd.json": component("A", declare("local", "X")),
    }

    def test_dump_says_which_option_needs_a_file(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.FILES)
        monkeypatch.chdir(tree)
        assert main(["dump", "project.ddd.json", "-o", "."]) == EXIT_USAGE
        assert "-o names a directory" in capsys.readouterr().err

    def test_the_dictionary_of_a_generate_says_the_same(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.FILES)
        monkeypatch.chdir(tree)
        arguments = ["generate", "a2l", "project.ddd.json", "-o", "gen", "--dictionary", "."]
        assert main(arguments) == EXIT_USAGE
        assert "--dictionary names a directory" in capsys.readouterr().err
        assert not (tree / "gen").exists()


class TestATargetThatIsALinkOrNoFile:
    """``-o`` naming a symbolic link writes the file the link names and keeps the link, and
    ``-o /dev/null`` writes through the device. A writer that replaced the path would put a copy of
    the dictionary in the link's place, reported ``updated``, while the file the link names kept
    what it held, and would refuse ``/dev/null``, the stage beside the device not to be made."""

    FILES: ClassVar[dict[str, Any]] = {
        "project.ddd.json": project("P", "a.ddd.json"),
        "a.ddd.json": component("A", declare("local", "X")),
    }

    def test_dump_writes_the_file_a_link_names_and_keeps_the_link(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.FILES)
        real = tree / "real.json"
        real.write_text("old\n", encoding="utf-8")
        link = tree / "link.json"
        link.symlink_to("real.json")
        arguments = ["dump", str(tree / "project.ddd.json"), "-W", "missing-id=ignore"]
        assert main([*arguments, "-o", str(link)]) == EXIT_OK
        assert capsys.readouterr().err == f"wrote       {link.as_posix()} (updated)\n"
        assert link.is_symlink()
        assert json.loads(real.read_text(encoding="utf-8"))["name"] == "P"

    def test_the_dictionary_of_a_generate_is_written_to_the_file_its_link_names(
        self, tree: Path
    ) -> None:
        write_tree(tree, self.FILES)
        real = tree / "archive" / "real.json"
        real.parent.mkdir()
        real.write_text("old\n", encoding="utf-8")
        link = tree / "dictionary.json"
        link.symlink_to(Path("archive") / "real.json")
        arguments = ["generate", "a2l", str(tree / "project.ddd.json"), "-o", str(tree / "gen")]
        assert main([*arguments, "-W", "missing-id=ignore", "--dictionary", str(link)]) == EXIT_OK
        assert link.is_symlink()
        assert json.loads(real.read_text(encoding="utf-8"))["name"] == "P"

    def test_dump_writes_through_the_null_device(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.FILES)
        null = Path(os.devnull)
        arguments = ["dump", str(tree / "project.ddd.json"), "-W", "missing-id=ignore"]
        assert main([*arguments, "-o", os.devnull]) == EXIT_OK
        assert capsys.readouterr().err == f"wrote       {null.as_posix()} (updated)\n"
        assert null.exists()
        assert not null.is_file()


class TestAnOutputKeepsItsMode:
    """``dump -o`` over a dictionary kept readable by its group alone keeps the file's own mode:
    written anew, it would be readable by everybody, the mode any new file gets."""

    def test_dump_keeps_the_mode_of_the_file_it_writes_again(self, tree: Path) -> None:
        write_tree(tree, TestATargetThatIsALinkOrNoFile.FILES)
        target = tree / "dictionary.json"
        target.write_text("old\n", encoding="utf-8")
        target.chmod(0o640)
        before = stat.S_IMODE(target.stat().st_mode)
        arguments = ["dump", str(tree / "project.ddd.json"), "-W", "missing-id=ignore"]
        assert main([*arguments, "-o", str(target)]) == EXIT_OK
        assert stat.S_IMODE(target.stat().st_mode) == before


class TestWhatIsPrintedSpellsAPathAsTyped:
    """Every path the command line gives is made absolute before any plugin runs, and what a run
    prints still spells each one as it was typed: relative where it was typed so, its ``..`` kept.
    Each test types a relative path, from ``tree``, and reads the line naming it."""

    FILES: ClassVar[dict[str, Any]] = {
        "p.ddd.json": project("P", "a.ddd.json"),
        "a.ddd.json": component("A", declare("local", "X")),
    }

    @pytest.fixture(autouse=True)
    def started_in_the_tree(self, tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        write_tree(tree, self.FILES)
        monkeypatch.chdir(tree)

    def test_dump_names_its_output(self, tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
        (tree / "sub").mkdir()
        arguments = ["dump", "p.ddd.json", "-W", "missing-id=ignore", "-o", "sub/../d.json"]
        assert main(arguments) == EXIT_OK
        assert capsys.readouterr().err == "wrote       sub/../d.json (created)\n"

    def test_dump_names_an_output_it_cannot_write(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tree / "afile").write_text("", encoding="utf-8")
        arguments = ["dump", "p.ddd.json", "-W", "missing-id=ignore", "-o", "afile/d.json"]
        assert main(arguments) == EXIT_USAGE
        assert "ddd: cannot write 'afile/d.json': " in capsys.readouterr().err

    def test_build_info_names_its_record(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["build-info", "p.ddd.json", "-o", "record.json"]) == EXIT_OK
        assert capsys.readouterr().err == "wrote       record.json (created)\n"

    def test_build_info_names_a_record_named_as_a_description(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["build-info", "p.ddd.json", "-o", "x.ddd.json"]) == EXIT_USAGE
        assert "-o names a description, 'x.ddd.json'" in capsys.readouterr().err

    def test_build_info_names_a_record_it_cannot_write(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tree / "afile").write_text("", encoding="utf-8")
        assert main(["build-info", "p.ddd.json", "-o", "afile/r.json"]) == EXIT_USAGE
        assert "ddd: cannot write 'afile/r.json': " in capsys.readouterr().err

    def test_schema_names_its_file(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert main(["schema", "component", "-o", "s.json"]) == EXIT_OK
        assert capsys.readouterr().err == "wrote s.json\n"

    def test_schema_all_names_each_file_under_its_directory(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["schema", "all", "-o", "schemas"]) == EXIT_OK
        assert "wrote schemas/ddd_component.schema.json\n" in capsys.readouterr().err

    def test_schema_names_a_file_it_cannot_write(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tree / "afile").write_text("", encoding="utf-8")
        assert main(["schema", "component", "-o", "afile/s.json"]) == EXIT_USAGE
        assert "ddd: cannot write 'afile/s.json': " in capsys.readouterr().err

    def test_id_names_a_file_it_skipped(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tree / "broken.ddd.json").write_text("{ not json", encoding="utf-8")
        assert main(["id", "--assign", "broken.ddd.json"]) == EXIT_FINDINGS
        assert capsys.readouterr().err == (
            f"broken.ddd.json: not readable as json ({loaders_reason('{ not json')}), skipped\n"
            "wrote 0 ids\n"
        )

    def test_compare_names_two_files_of_one_name_by_their_paths(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree / "one", self.FILES)
        write_tree(tree / "two", self.FILES)
        arguments = ["compare", "one/p.ddd.json", "two/p.ddd.json", "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_OK
        assert capsys.readouterr().err.endswith("two/p.ddd.json can replace one/p.ddd.json\n")

    def test_compare_names_a_renames_file_it_cannot_write(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tree / "renames").write_text("", encoding="utf-8")
        arguments = ["compare", "p.ddd.json", "p.ddd.json", "--renames", "renames/r.json"]
        assert main([*arguments, "-W", "missing-id=ignore"]) == EXIT_USAGE
        assert "cannot write the --renames file 'renames/r.json': " in capsys.readouterr().err

    def test_compare_names_a_renames_file_that_is_a_source(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = ["compare", "p.ddd.json", "p.ddd.json", "--renames", "a.ddd.json"]
        assert main([*arguments, "-W", "missing-id=ignore"]) == EXIT_USAGE
        assert "--renames would write over 'a.ddd.json'" in capsys.readouterr().err

    def test_generate_names_its_dictionary(self, capsys: pytest.CaptureFixture[str]) -> None:
        arguments = ["generate", "a2l", "p.ddd.json", "-o", "gen", "-W", "missing-id=ignore"]
        assert main([*arguments, "--dictionary", "d.json"]) == EXIT_OK
        assert "wrote       d.json (created)\n" in capsys.readouterr().err

    def test_generate_names_a_dictionary_that_is_a_source(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = ["generate", "a2l", "p.ddd.json", "-o", "gen", "--dictionary", "a.ddd.json"]
        assert main(arguments) == EXIT_USAGE
        assert "--dictionary would write over 'a.ddd.json'" in capsys.readouterr().err

    def test_generate_names_an_artefact_it_cannot_write_under_the_output_as_typed(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tree / "gen" / "P.a2l").mkdir(parents=True)
        arguments = ["generate", "a2l", "p.ddd.json", "-o", "gen", "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_USAGE
        assert "ddd: cannot write 'gen/P.a2l': " in capsys.readouterr().err

    def test_generate_names_its_output_directory_for_a_failure_naming_no_file(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        def full(*files: object, **how: object) -> list[object]:
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr("ddd.backends.write", full)
        arguments = ["generate", "a2l", "p.ddd.json", "-o", "gen", "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_USAGE
        assert "ddd: cannot write 'gen': No space left on device\n" in capsys.readouterr().err

    def test_tool_keeps_its_paths_as_typed(self, capsys: pytest.CaptureFixture[str]) -> None:
        """``ddd tool`` runs no plugin, so nothing moves its paths: they stay as typed, and the
        image reader names a relative one as it was typed."""
        assert main(["tool", "from-elf", "nowhere.elf", "Speed"]) == EXIT_USAGE
        assert "cannot read 'nowhere.elf': " in capsys.readouterr().err

    def test_generate_names_an_address_map_whose_address_it_refuses(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tree / "addresses.json").write_text('{"ValueE": "0x140009018"}', encoding="utf-8")
        arguments = ["generate", "a2l", str(DEMO), "-o", "gen", "--address-map", "addresses.json"]
        assert main(arguments) == EXIT_USAGE
        assert capsys.readouterr().err == (
            "ddd: addresses.json: address of 'ValueE' is 5368746008, outside the range "
            "0 .. 0xFFFFFFFF that an a2l address can hold\n"
        )

    def test_generate_names_an_image_whose_byte_order_it_is_told_otherwise(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(ADDRESS_FIXTURES)
        arguments = ["generate", "a2l", str(ADDRESS_PROJECT), "-o", str(tree / "gen")]
        assert main([*arguments, "--image", "x86_64.elf", "--byte-order", "big"]) == EXIT_USAGE
        assert capsys.readouterr().err == (
            bias_warning()
            + "1 warning\n"
            + "ddd: --byte-order big contradicts 'x86_64.elf', which is little endian\n"
        )


class TestARunStartedInADirectoryTakenAway:
    """The paths of a run are made absolute against the directory it started in; a run started in a
    directory taken away since has none to make them absolute against, and a command that needs no
    directory still answers."""

    def test_a_command_that_reads_no_path_still_answers(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        def gone(cls: type[Path]) -> Path:
            raise FileNotFoundError(errno.ENOENT, "No such file or directory")

        monkeypatch.setattr(Path, "cwd", classmethod(gone))
        assert main(["templates-dir"]) == EXIT_OK
        assert Path(capsys.readouterr().out.strip()).is_dir()


class TestWhereTheRunsOwnFindingsAre:
    """A finding DDD locates at a file named on the command line says where that file is.

    ``location`` is "an absolute, forward-slashed path together with the json pointer"
    (``docs/consistency_checks.rst``), and every finding of an analysis is one, because the
    loader resolves what it reads. The findings the command line locates itself - a
    comparison's, a `--baseline` comparison's, the note about an address map - carried the
    path as it was typed, so a dashboard could not resolve it without knowing the working
    directory of the run; and in text, where the sort key inside one severity is the path,
    a relative one sorted apart from the findings of the very file it is about.
    """

    BASE: ClassVar[dict[str, Any]] = {
        "app.ddd.json": project("P", "components/a.ddd.json"),
        "components/a.ddd.json": component(
            "A", declare("output", "Kept"), declare("output", "Gone")
        ),
    }
    """Sorts the project file before its component, so the order below is a real question."""

    def deliveries(self, tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """An archived baseline beside a candidate that has dropped one unused output.

        What the archiving run printed is drained, so that what each test reads is the output
        of the one command it is about.
        """
        write_tree(tree, self.BASE)
        assert main(["dump", str(tree / "app.ddd.json"), "-o", str(tree / "base.json")]) == EXIT_OK
        write_tree(tree, {"components/a.ddd.json": component("A", declare("output", "Kept"))})
        capsys.readouterr()

    def test_a_comparison_finding_carries_an_absolute_path(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.deliveries(tree, capsys)
        monkeypatch.chdir(tree)
        arguments = ["compare", "base.json", "app.ddd.json", "--format", "json"]
        assert main([*arguments, "-W", "missing-id=ignore"]) == EXIT_OK
        payload = json.loads(capsys.readouterr().out)
        checks = {entry["check"] for entry in payload["diagnostics"]}
        assert "removed-unused-object" in checks and "unused-output" in checks
        for entry in payload["diagnostics"]:
            path = entry["location"]["path"]
            assert Path(path).is_absolute(), entry
            assert "\\" not in path

    def test_the_text_output_is_the_one_it_was(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Rendered against the working directory, so what a reader sees is what they typed."""
        self.deliveries(tree, capsys)
        monkeypatch.chdir(tree)
        assert main(["compare", "base.json", "app.ddd.json", "-W", "missing-id=ignore"]) == EXIT_OK
        lines = capsys.readouterr().err.splitlines()
        assert [line for line in lines if "removed-unused-object" in line] == [
            "app.ddd.json: warning[removed-unused-object]: 'Gone' is gone; no component read "
            "it, but a calibration dataset or an external tool still might"
        ]

    def test_a_comparison_finding_sorts_with_the_file_it_is_about(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Both are warnings, so the path decides: the project file, then its component.

        Typed, the comparison's path sorted after every absolute one of the analysis - which
        is what the comparison page says does not happen.
        """
        self.deliveries(tree, capsys)
        monkeypatch.chdir(tree)
        assert main(["compare", "base.json", "app.ddd.json", "-W", "missing-id=ignore"]) == EXIT_OK
        err = capsys.readouterr().err
        assert err.index("warning[removed-unused-object]") < err.index("warning[unused-output]")

    def test_a_baseline_comparison_under_check_carries_an_absolute_path(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``check --baseline`` locates the same findings at the project it was given."""
        self.deliveries(tree, capsys)
        monkeypatch.chdir(tree)
        arguments = ["check", "app.ddd.json", "--baseline", "base.json", "--format", "json"]
        assert main([*arguments, "-W", "missing-id=ignore"]) == EXIT_OK
        payload = json.loads(capsys.readouterr().out)
        located = [
            entry["location"]["path"]
            for entry in payload["diagnostics"]
            if entry["check"] == "removed-unused-object"
        ]
        assert located == [(tree / "app.ddd.json").as_posix()]

    def test_the_note_about_an_address_map_carries_an_absolute_path(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.BASE)
        (tree / "addresses.json").write_text('{"Elsewhere": "0x20001000"}', encoding="utf-8")
        monkeypatch.chdir(tree)
        arguments = ["generate", "a2l", "app.ddd.json", "-o", "gen", "--format", "json"]
        assert main([*arguments, "--address-map", "addresses.json", "-W", "missing-id=ignore"]) == 0
        payload = json.loads(capsys.readouterr().out)
        located = [
            entry["location"]["path"]
            for entry in payload["diagnostics"]
            if entry["check"] == "address-missing"
        ]
        assert located == [(tree / "addresses.json").as_posix()]

    def test_a_finding_a_plugin_places_on_an_archived_dictionary_is_absolute(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A dump has no declaration to point at, so a hook's finding lands on the file."""
        self.deliveries(tree, capsys)
        monkeypatch.chdir(tree)
        resolved = read_dictionary(Path("base.json"), DiagnosticBag())
        assert resolved is not None
        located = resolved.locate("Kept")
        assert located is not None and located.path == tree / "base.json"

    def test_a_finding_about_a_dump_that_cannot_be_read_is_absolute(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The loader resolves a description before it reads it; a dump is read by its own
        entry point, and everything reported about it was located as it was typed."""
        write_tree(tree, self.BASE)
        (tree / "base.json").write_text("{ not json", encoding="utf-8")
        monkeypatch.chdir(tree)
        assert main(["compare", "base.json", "app.ddd.json", "--format", "json"]) == EXIT_FINDINGS
        payload = json.loads(capsys.readouterr().out)
        # The candidate is analysed beside the baseline that could not be read, and says what it
        # has of its own: what is asked here is where the finding about the dump is.
        assert [
            entry["location"]["path"]
            for entry in payload["diagnostics"]
            if entry["check"] == "json-syntax"
        ] == [(tree / "base.json").as_posix()]


class TestAnOutputThatIsASource:
    """A file the run read is not a file the run writes over.

    ``-o``, ``--renames`` and ``--dictionary`` name a file on the command line, and a
    tab-completed path lands on a description of the very project being read: a
    hand-written source was replaced by the dictionary, or by a list of renames, and the run
    said `wrote ...` and exited 0. The refusal names the file, before anything is written.
    """

    FILES: ClassVar[dict[str, Any]] = {
        "project.ddd.json": project("P", "a.ddd.json"),
        "a.ddd.json": component("A", declare("local", "X")),
    }

    def test_dump_refuses_a_component_of_the_project_it_read(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.FILES)
        target = tree / "a.ddd.json"
        before = target.read_bytes()
        assert main(["dump", str(tree / "project.ddd.json"), "-o", str(target)]) == EXIT_USAGE
        err = capsys.readouterr().err
        assert f"-o would write over '{target.as_posix()}'" in err
        assert err.index("info[missing-id]") < err.index("would write over")
        assert target.read_bytes() == before

    def test_compare_refuses_a_renames_file_that_is_the_project_it_read(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.FILES)
        root = str(tree / "project.ddd.json")
        before = (tree / "project.ddd.json").read_bytes()
        assert main(["compare", root, root, "--renames", root]) == EXIT_USAGE
        assert f"--renames would write over '{Path(root).as_posix()}'" in capsys.readouterr().err
        assert (tree / "project.ddd.json").read_bytes() == before

    def test_compare_refuses_a_renames_file_that_is_the_baseline_dump(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The baseline is read too, whichever of the two shapes it has."""
        write_tree(tree, self.FILES)
        root = str(tree / "project.ddd.json")
        archived = tree / "baseline.json"
        assert main(["dump", root, "-o", str(archived)]) == EXIT_OK
        before = archived.read_bytes()
        assert main(["compare", str(archived), root, "--renames", str(archived)]) == EXIT_USAGE
        assert f"--renames would write over '{archived.as_posix()}'" in capsys.readouterr().err
        assert archived.read_bytes() == before

    def test_generate_refuses_a_dictionary_that_is_a_source(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Beside the refusal of a path an artefact of the run already claims."""
        write_tree(tree, self.FILES)
        target = tree / "a.ddd.json"
        before = target.read_bytes()
        arguments = ["generate", "a2l", str(tree / "project.ddd.json"), "-o", str(tree / "gen")]
        assert main([*arguments, "--dictionary", str(target)]) == EXIT_USAGE
        assert f"--dictionary would write over '{target.as_posix()}'" in capsys.readouterr().err
        assert target.read_bytes() == before
        assert not (tree / "gen").exists()

    def test_a_file_the_run_never_read_is_written(self, tree: Path) -> None:
        """The control: a target beside the sources, which is what the option is for."""
        write_tree(tree, self.FILES)
        root = str(tree / "project.ddd.json")
        target = tree / "elsewhere.ddd.json"
        assert main(["dump", root, "-o", str(target)]) == EXIT_OK
        assert json.loads(target.read_text(encoding="utf-8"))["format"] == DICTIONARY_FORMAT


class TestAnArtefactThatIsAFileTheRunRead:
    """``--dictionary`` and the artefacts are held to the files the run read beside its sources.

    An image, an address map, an a2l module fragment and every file of the template directory
    are read as much as a description is, and a path typed for one of them - or a template
    named for a description - replaced it with the dictionary or with a render, the run
    reporting `wrote ...` and exiting 0; a dry run said it would. Each is refused naming the
    file, before anything is written.
    """

    FILES: ClassVar[dict[str, Any]] = {
        "project.ddd.json": project("P", "A.ddd.json"),
        "A.ddd.json": component("A", declare("local", "X")),
    }

    ARTEFACT_ADVICE = "give -o another directory"

    def made(self, tree: Path) -> Path:
        write_tree(tree, self.FILES)
        return tree / "project.ddd.json"

    def refused(
        self,
        arguments: list[str],
        read: Path,
        capsys: pytest.CaptureFixture[str],
        advice: str = "give it a file of its own",
    ) -> None:
        before = read.read_bytes()
        assert main(arguments) == EXIT_USAGE
        said = capsys.readouterr().err.splitlines()[-1]
        assert f"would write over '{read.as_posix()}', which this run reads; {advice}" in said
        assert read.read_bytes() == before

    def test_a_dictionary_over_the_image_is_refused(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self.made(tree)
        image = tree / "fw.elf"
        image.write_bytes(X86.read_bytes())
        arguments = ["generate", "a2l", str(root), "-o", str(tree / "gen"), "--image", str(image)]
        self.refused([*arguments, "--dictionary", str(image), "--force"], image, capsys)
        assert not (tree / "gen").exists()

    def test_a_dictionary_over_the_address_map_is_refused(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self.made(tree)
        addresses = tree / "m.json"
        addresses.write_text('{"X": "0x20001000"}', encoding="utf-8")
        arguments = ["generate", "a2l", str(root), "-o", str(tree / "gen")]
        arguments += ["--address-map", str(addresses), "--dictionary", str(addresses)]
        self.refused(arguments, addresses, capsys)

    def test_a_dictionary_over_the_module_fragment_is_refused(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self.made(tree)
        fragment = tree / "module.a2l"
        fragment.write_text(TestTheA2lModuleFragment.FRAGMENT, encoding="utf-8")
        arguments = ["generate", "a2l", str(root), "-o", str(tree / "gen")]
        arguments += ["--a2l-module-fragment", str(fragment), "--dictionary", str(fragment)]
        self.refused(arguments, fragment, capsys)

    @pytest.mark.parametrize("name", ["a.c.jinja2", "_helper.jinja2", "deeper/_helper.jinja2"])
    def test_a_dictionary_over_a_template_is_refused(
        self, name: str, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A template, or a helper it includes, at any depth: a template is read by name."""
        root = self.made(tree)
        (tree / "tpl").mkdir()
        (tree / "tpl" / "a.c.jinja2").write_text("{# one #}\n", encoding="utf-8")
        read = tree / "tpl" / name
        read.parent.mkdir(exist_ok=True)
        read.write_text(read.read_text(encoding="utf-8") if read.exists() else "x\n", "utf-8")
        arguments = ["generate", "c", str(root), "-o", str(tree / "gen"), "-t", str(tree / "tpl")]
        self.refused([*arguments, "--dictionary", str(read)], read, capsys)
        assert not (tree / "gen").exists()

    def test_the_a2l_over_the_address_map_it_read_is_refused(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self.made(tree)
        addresses = tree / "P.a2l"
        addresses.write_text('{"X": "0x20001000"}', encoding="utf-8")
        arguments = ["generate", "a2l", str(root), "-o", str(tree)]
        self.refused(
            [*arguments, "--address-map", str(addresses)], addresses, capsys, self.ARTEFACT_ADVICE
        )

    @pytest.mark.parametrize("dry_run", [False, True], ids=["written", "dry-run"])
    @pytest.mark.parametrize("name", ["project.ddd.json", "{component}.ddd.json"])
    def test_a_template_naming_a_description_is_refused(
        self, name: str, dry_run: bool, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The render of ``project.ddd.json.jinja2`` is the root, and that of
        ``{component}.ddd.json.jinja2`` a component; a dry run must not say it would."""
        root = self.made(tree)
        (tree / "tpl").mkdir()
        (tree / "tpl" / f"{name}.jinja2").write_text("{}\n", encoding="utf-8")
        read = root if name == "project.ddd.json" else tree / "A.ddd.json"
        arguments = ["generate", "c", str(root), "-o", str(tree), "-t", str(tree / "tpl")]
        arguments += ["--dry-run"] if dry_run else []
        self.refused(arguments, read, capsys, self.ARTEFACT_ADVICE)

    @pytest.mark.parametrize("deeper", [False, True], ids=["beside", "below"])
    def test_a_run_into_its_own_template_directory_writes_again(
        self, deeper: bool, tree: Path
    ) -> None:
        """What a run wrote under ``-t`` is not a template: the identical run after it writes
        as the first did, whether the output is the template directory or a directory in it."""
        root = self.made(tree)
        templates = tree / "tpl"
        templates.mkdir()
        (templates / "a.c.jinja2").write_text("{# one #}\n", encoding="utf-8")
        output = templates / "gen" if deeper else templates
        arguments = ["generate", "c", str(root), "-o", str(output), "-t", str(templates)]
        assert main(arguments) == EXIT_OK
        assert main(arguments) == EXIT_OK
        assert (output / "a.c").exists()

    def test_a_dictionary_over_a_file_of_the_template_directory_that_is_no_template_is_written(
        self, tree: Path
    ) -> None:
        root = self.made(tree)
        (tree / "tpl").mkdir()
        (tree / "tpl" / "a.c.jinja2").write_text("{# one #}\n", encoding="utf-8")
        target = tree / "tpl" / "notes.txt"
        target.write_text("mine\n", encoding="utf-8")
        arguments = ["generate", "c", str(root), "-o", str(tree / "gen"), "-t", str(tree / "tpl")]
        assert main([*arguments, "--dictionary", str(target)]) == EXIT_OK
        assert target.read_text(encoding="utf-8").startswith("{")

    def test_a_dictionary_over_a_template_behind_a_link_that_none_takes_is_written(
        self, tree: Path
    ) -> None:
        """The templates of a run are those that lie in its template directory. One behind a link
        to a directory is read where a template takes it, and is none of the run's where none does.
        Made with ``symlink_to``, as the file links of this suite are: python walks through a
        junction as through a directory that lies there."""
        root = self.made(tree)
        for name in ("tpl/a.c.jinja2", "shared/_helper.jinja2"):
            (tree / name).parent.mkdir()
            (tree / name).write_text("{# one #}\n", encoding="utf-8")
        (tree / "tpl" / "linked").symlink_to(tree / "shared", target_is_directory=True)
        target = tree / "shared" / "_helper.jinja2"
        arguments = ["generate", "c", str(root), "-o", str(tree / "gen"), "-t", str(tree / "tpl")]
        assert main([*arguments, "--dictionary", str(target)]) == EXIT_OK
        assert target.read_text(encoding="utf-8").startswith("{")

    def test_a_dictionary_over_a_file_the_run_did_not_read_is_written(self, tree: Path) -> None:
        """The control: the image of a run that writes no a2l is never read."""
        root = self.made(tree)
        target = tree / "fw.json"
        arguments = ["generate", "a2l", str(root), "-o", str(tree / "gen")]
        assert main([*arguments, "--dictionary", str(target)]) == EXIT_OK
        assert target.exists()


IMPORTED_AFTERWARDS = """
import sys

import ddd.plugins
from ddd.cli import main

imported_files, asked = ddd.plugins.imported_files, []


def noted():
    asked.append(set(sys.modules))
    return imported_files()


ddd.plugins.imported_files = noted
code = main(sys.argv[1:])
late = set(sys.modules) - asked[-1]
print(code, sorted(name for name in late if getattr(sys.modules[name], "__file__", None)))
"""


class TestAnOutputReadBehindTheCommandLine:
    """What a run read is more than its command line and its descriptions name.

    Python imports what a plugin imports, and jinja opens what a template takes, by a name
    written in the plugin or in the template. Such a file was written over, and so was the plugin
    of ``--plugin``: the run said `wrote`, exited 0, and the next one failed at what it had left
    there. Each is refused as a file the command line names is, before anything is written.
    """

    OWN_FILE: ClassVar[str] = "give it a file of its own"
    ANOTHER_DIRECTORY: ClassVar[str] = "give -o another directory"
    MACROS: ClassVar[str] = "{% macro banner() %}/* kept by hand */{% endmacro %}\n"
    TAKES: ClassVar[str] = "{{% import '{name}' as m %}}{{{{ m.banner() }}}}\n"

    @pytest.fixture(autouse=True)
    def _made(self, importable: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A project with a plugin that imports a file beside it, which imports one of a package,
        and one more in its check; the run is started there, so that every path is typed as its
        user types it."""
        monkeypatch.chdir(importable)
        write_tree(
            importable,
            {
                "p.ddd.json": project("P", "A.ddd.json", plugins=["plug.py"]),
                "A.ddd.json": component("A", declare("local", "X")),
                "plug.py": (
                    "import helper\n"
                    "from ddd.plugins import Plugin\n\n\n"
                    "def check(context):\n"
                    "    import late\n\n\n"
                    "PLUGIN = Plugin(name='plug', check=check)\n"
                ),
                "helper.py": "from house import table\n",
                "house/__init__.py": "",
                "house/table.py": "ROWS = 1\n",
                "house/unused.py": "ROWS = 2\n",
                "late.py": "ROWS = 3\n",
            },
        )

    def refused(
        self, arguments: list[str], said: str, capsys: pytest.CaptureFixture[str], *read: str
    ) -> None:
        """The run ends in ``said``, a usage error, and every file is what it was."""
        before = self.held()
        assert before.keys() >= set(read)
        assert main(arguments) == EXIT_USAGE
        assert capsys.readouterr().err.splitlines()[-1] == f"ddd: {said}"
        assert self.held() == before

    @staticmethod
    def held() -> dict[str, bytes]:
        """What every file under the directory holds, but for what python compiled."""
        return {
            path.as_posix(): path.read_bytes()
            for path in sorted(Path().rglob("*"))
            if path.is_file() and "__pycache__" not in path.parts
        }

    DUMP: ClassVar[list[str]] = ["dump", "p.ddd.json", "-o"]
    COMPARE: ClassVar[list[str]] = ["compare", "p.ddd.json", "p.ddd.json", "--renames"]
    SCHEMA: ClassVar[list[str]] = ["schema", "component", "--plugin", "plug.py", "-o"]
    GENERATE: ClassVar[list[str]] = ["generate", "a2l", "p.ddd.json", "-o", "gen", "--dictionary"]

    @pytest.mark.parametrize("name", ["plug.py", "helper.py", "house/__init__.py"])
    @pytest.mark.parametrize("command", [DUMP, COMPARE, SCHEMA, GENERATE], ids=lambda c: c[0])
    def test_a_module_that_was_imported_is_refused(
        self, command: list[str], name: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The plugin itself, a file beside it, and one of the package that imports."""
        said = f"{command[-1]} would write over '{name}', which this run reads; {self.OWN_FILE}"
        self.refused([*command, name], said, capsys, name)

    def test_the_plugin_of_an_archived_delivery_is_refused(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``ddd compare --plugin`` runs the plugin of two dictionaries, which name none."""
        assert main([*self.DUMP, "old.json"]) == EXIT_OK
        arguments = ["compare", "old.json", "old.json", "--plugin", "plug.py", "--renames"]
        said = f"--renames would write over 'plug.py', which this run reads; {self.OWN_FILE}"
        self.refused([*arguments, "plug.py"], said, capsys)

    @pytest.mark.parametrize("command", [DUMP, COMPARE, GENERATE], ids=lambda c: c[0])
    def test_a_module_imported_in_a_hook_is_refused(
        self, command: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        """What was imported is asked when the run has read all it reads."""
        said = f"{command[-1]} would write over 'late.py', which this run reads; {self.OWN_FILE}"
        self.refused([*command, "late.py"], said, capsys)

    def test_a_module_imported_while_a_schema_is_made_is_refused(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A plugin's model may make part of its schema when it is asked for it, and import what it
        makes that from. The text is made before it is asked what was read."""
        model = (
            "from pydantic import BaseModel, ConfigDict\n"
            "from ddd.plugins import Plugin\n\n\n"
            "def extra(schema):\n"
            "    import late\n\n\n"
            "class Block(BaseModel):\n"
            "    model_config = ConfigDict(json_schema_extra=extra)\n\n\n"
            "PLUGIN = Plugin(name='plug', object_model=Block)\n"
        )
        write_tree(Path(), {"plug.py": model})
        said = f"-o would write over 'late.py', which this run reads; {self.OWN_FILE}"
        self.refused([*self.SCHEMA, "late.py"], said, capsys, "late.py")

    @pytest.mark.parametrize(
        "command",
        [
            pytest.param(DUMP, id="dump"),
            pytest.param(COMPARE, id="compare"),
            pytest.param(SCHEMA, id="schema"),
            pytest.param(
                [*GENERATE[:1], "all", *GENERATE[2:], "out.json", "-t", "tpl"], id="generate"
            ),
            pytest.param(["build-info", "p.ddd.json", "-o"], id="build-info"),
            pytest.param(["tool", "from-elf", "fw.elf", "Cal_Gain", "-o"], id="from-elf"),
        ],
    )
    def test_nothing_is_imported_once_it_was_asked(self, command: list[str]) -> None:
        """What writes the file is a module too, and a command imports it as late as it can: one
        imported after the question would be missing from the answer. In a process of its own,
        since this one has imported them all."""
        write_tree(Path(), {"tpl/{component}.h.jinja2": "/* made */\n"})
        shutil.copy(X86, "fw.elf")
        arguments = command if "out.json" in command else [*command, "out.json"]
        ran = subprocess.run(
            [sys.executable, "-c", IMPORTED_AFTERWARDS, *arguments],
            env=child_environment(),
            capture_output=True,
            text=True,
            check=False,
        )
        assert ran.stdout.splitlines()[-1:] == ["0 []"], ran.stderr
        assert Path("out.json").is_file()

    def test_a_module_imported_through_a_linked_folder_is_given_one_name(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Python keeps the path it found a module under, whatever links it leads through. The one
        that is typed leads to the same place, so the message sets no second name against it."""
        Path("lib").mkdir()
        directory_link(Path("linked"), Path("lib").resolve())
        monkeypatch.syspath_prepend(str(Path("linked").absolute()))
        write_tree(Path(), {"lib/rows.py": "ROWS = 1\n", "helper.py": "import rows\n"})
        said = f"-o would write over 'lib/rows.py', which this run reads; {self.OWN_FILE}"
        self.refused([*self.DUMP, "lib/rows.py"], said, capsys, "lib/rows.py")

    def test_an_artefact_over_a_module_that_was_imported_is_refused(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(Path(), {"tpl/helper.py.jinja2": "x\n"})
        said = (
            f"the c artefact would write over '{Path('helper.py').resolve().as_posix()}', which "
            f"this run reads; {self.ANOTHER_DIRECTORY}"
        )
        self.refused(["generate", "c", "p.ddd.json", "-t", "tpl", "-o", "."], said, capsys)

    @pytest.mark.parametrize(
        ("command", "name"),
        [
            pytest.param(DUMP, "house/unused.py", id="a-package-has-it-and-nobody-asked"),
            pytest.param([*DUMP[:-1], "--no-plugins", "-o"], "helper.py", id="no-plugin-ran"),
            pytest.param(SCHEMA, "late.py", id="no-hook-ran"),
        ],
    )
    def test_a_module_that_was_not_imported_is_written(self, command: list[str], name: str) -> None:
        """The control. The plugin is named by its path: of one named as a package every file is
        held to be read, as ``ddd sources`` lists it."""
        assert main([*command, name]) == EXIT_OK
        assert Path(name).read_text(encoding="utf-8").startswith("{")

    @pytest.mark.parametrize("dry_run", [[], ["--dry-run"]], ids=["written", "dry-run"])
    @pytest.mark.parametrize("name", ["macros.txt", "parts/_macros", "linked/macros.jinja2"])
    def test_a_dictionary_over_a_file_a_template_takes_is_refused(
        self, name: str, dry_run: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Of any name, in the template directory or behind a folder of it that is a link, where
        the file is refused as it is reached and as it lies."""
        for directory in ("tpl/parts", "shared"):
            Path(directory).mkdir(parents=True)
        directory_link(Path("tpl/linked"), Path("shared").resolve())
        takes = self.TAKES.format(name=name)
        write_tree(Path("tpl"), {name: self.MACROS, "{component}.h.jinja2": takes})
        arguments = ["generate", "c", "p.ddd.json", "-t", "tpl", "-o", "gen", *dry_run]
        lies = Path("tpl", name).resolve().relative_to(Path().resolve()).as_posix()
        for typed in (f"tpl/{name}", lies):
            said = f"--dictionary would write over '{typed}', which this run reads; {self.OWN_FILE}"
            self.refused([*arguments, "--dictionary", typed], said, capsys, lies)

    @pytest.mark.parametrize("dry_run", [[], ["--dry-run"]], ids=["written", "dry-run"])
    def test_an_artefact_over_a_file_a_template_takes_is_refused(
        self, dry_run: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A run into its own template directory, whose output is named as the helper is. Each
        artefact is asked for, and this one is the second."""
        takes = self.TAKES.format(name="A.h")
        files = {"0.h.jinja2": "first\n", "A.h": self.MACROS, "{component}.h.jinja2": takes}
        write_tree(Path("tpl"), files)
        said = (
            f"the c artefact would write over '{Path('tpl/A.h').resolve().as_posix()}', which "
            f"this run reads; {self.ANOTHER_DIRECTORY}"
        )
        arguments = ["generate", "c", "p.ddd.json", "-t", "tpl", "-o", "tpl", *dry_run]
        self.refused(arguments, said, capsys, "tpl/A.h")


@pytest.mark.usefixtures("no_file_numbers")
class TestAnOutputWhereNoFileHasANumber:
    """On a disk that numbers no file, as some network disks do, a file is told by its path alone.

    That is the path a link leads to, for what was read as for the output: a file read through a
    linked folder is refused where it lies, whatever read it.
    """

    @pytest.fixture(autouse=True)
    def _made(self, importable: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Every file in a folder that the run reaches through a link, python's path included."""
        monkeypatch.chdir(importable)
        Path("lies").mkdir()
        directory_link(Path("linked"), Path("lies").resolve())
        monkeypatch.syspath_prepend(str(Path("linked").absolute()))
        write_tree(
            Path("lies"),
            {
                "p.ddd.json": project("P", "A.ddd.json"),
                "A.ddd.json": component("A", declare("local", "X")),
                "record.json": project("P", "A.ddd.json"),
                "plug.py": (
                    "import helper\nfrom ddd.plugins import Plugin\nPLUGIN = Plugin(name='plug')\n"
                ),
                "helper.py": "ROWS = 1\n",
                "map.json": '{"X": "0x20001000"}',
                "tpl/{component}.h.jinja2": "{% include 'taken.txt' %}\n",
                "tpl/taken.txt": "/* kept by hand */",
                "tpl/_not_taken.jinja2": "/* kept by hand */",
            },
        )
        shutil.copy(X86, "lies/fw.elf")

    held = staticmethod(TestAnOutputReadBehindTheCommandLine.held)
    refused = TestAnOutputReadBehindTheCommandLine.refused

    GENERATE: ClassVar[list[str]] = ["linked/p.ddd.json", "-o", "gen"]
    RENDER: ClassVar[list[str]] = ["generate", "c", *GENERATE, "-t", "linked/tpl", "--dictionary"]

    @pytest.mark.parametrize(
        ("arguments", "name"),
        [
            (["dump", "linked/p.ddd.json", "-o"], "A.ddd.json"),
            (["compare", "linked/A.ddd.json", "linked/p.ddd.json", "--renames"], "A.ddd.json"),
            (["schema", "units", "--plugin", "linked/plug.py", "-o"], "plug.py"),
            (["schema", "units", "--plugin", "linked/plug.py", "-o"], "helper.py"),
            (["build-info", "linked/record.json", "-o"], "record.json"),
            (["tool", "from-elf", "linked/fw.elf", "Cal_Gain", "-o"], "fw.elf"),
            (
                ["generate", "a2l", *GENERATE, "--address-map", "linked/map.json", "--dictionary"],
                "map.json",
            ),
            (RENDER, "tpl/taken.txt"),
            (RENDER, "tpl/_not_taken.jinja2"),
        ],
        ids=lambda value: value if isinstance(value, str) else value[0],
    )
    def test_what_was_read_through_a_link_is_refused_where_it_lies(
        self, arguments: list[str], name: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        said = (
            f"{arguments[-1]} would write over 'lies/{name}', which this run reads; "
            f"give it a file of its own"
        )
        self.refused([*arguments, f"lies/{name}"], said, capsys, f"lies/{name}")


class TestAnOutputThatIsASecondNameOfAFileTheRunRead:
    """A file is told by what it is on the disk, not by its path alone.

    A disk that does not tell case apart, read through posix paths, gives ``Pump.ddd.json`` and
    ``pump.ddd.json`` two resolved paths and one file: ``ddd dump -o pump.ddd.json`` wrote the
    dictionary over the description it had read. No system of the matrix has such a disk, so a
    hard link stands here for the second spelling, two names of one file. The message says which
    file it is, since the name that was typed does not.
    """

    FILES: ClassVar[dict[str, Any]] = {
        "p.ddd.json": project("P", "A.ddd.json"),
        "A.ddd.json": component("A", declare("local", "X")),
        "plug.py": "from ddd.plugins import Plugin\nPLUGIN = Plugin(name='plug')\n",
        "tpl/{component}.h.jinja2": "/* made */\n",
        "map.json": '{"X": "0x20001000"}',
    }

    @pytest.fixture(autouse=True)
    def _made(self, tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tree)
        write_tree(tree, self.FILES)
        shutil.copy(X86, "fw.elf")

    def refused(self, arguments: list[str], said: str, capsys: pytest.CaptureFixture[str]) -> None:
        """The run ends in ``said``, a usage error, and both names hold what they held."""
        before = Path("second").read_bytes()
        assert main(arguments) == EXIT_USAGE
        assert capsys.readouterr().err.splitlines()[-1] == f"ddd: {said}"
        assert Path("second").read_bytes() == before
        assert Path("second").stat().st_nlink == 2

    DICTIONARY: ClassVar[list[str]] = ["generate", "a2l", "p.ddd.json", "-o", "gen"]

    @pytest.mark.parametrize("second", ["second", "gone/../second"])
    @pytest.mark.parametrize(
        ("arguments", "read"),
        [
            pytest.param(["dump", "p.ddd.json", "-o"], "A.ddd.json", id="dump"),
            pytest.param(
                ["compare", "A.ddd.json", "p.ddd.json", "--renames"], "p.ddd.json", id="candidate"
            ),
            pytest.param(
                ["compare", "A.ddd.json", "p.ddd.json", "--renames"], "A.ddd.json", id="baseline"
            ),
            pytest.param(["schema", "units", "--plugin", "plug.py", "-o"], "plug.py", id="schema"),
            pytest.param(["build-info", "p.ddd.json", "-o"], "p.ddd.json", id="build-info"),
            pytest.param(["tool", "from-elf", "fw.elf", "Cal_Gain", "-o"], "fw.elf", id="from-elf"),
            pytest.param([*DICTIONARY, "--dictionary"], "A.ddd.json", id="generate"),
            pytest.param(
                [*DICTIONARY, "--address-map", "map.json", "--dictionary"], "map.json", id="map"
            ),
        ],
    )
    def test_it_is_refused(
        self, arguments: list[str], read: str, second: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """By every command that writes a file, through a folder that is not there as well, which
        the writer would make."""
        os.link(read, "second")
        said = (
            f"{arguments[-1]} would write over '{second}', which this run reads as '{read}'; "
            f"give it a file of its own"
        )
        self.refused([*arguments, second], said, capsys)

    def test_an_artefact_is_refused(self, capsys: pytest.CaptureFixture[str]) -> None:
        """The template itself, here: it is refused whatever it renders."""
        read = "tpl/{component}.h.jinja2"
        Path("gen").mkdir()
        os.link(read, "gen/A.h")
        before = Path(read).read_bytes()
        assert main(["generate", "c", "p.ddd.json", "-t", "tpl", "-o", "gen"]) == EXIT_USAGE
        assert capsys.readouterr().err.splitlines()[-1] == (
            f"ddd: the c artefact would write over '{Path('gen/A.h').resolve().as_posix()}', "
            f"which this run reads as '{read}'; give -o another directory"
        )
        assert Path(read).read_bytes() == before
        assert Path("gen/A.h").read_bytes() == before

    def test_each_file_of_every_schema_is_asked_for_before_one_is_written(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``ddd schema all`` writes eight files, and the last is the one refused here."""
        Path("schemas").mkdir()
        last = Path("schemas", f"ddd_{SCHEMA_KINDS[-1]}.schema.json")
        os.link("plug.py", last)
        arguments = ["schema", "all", "--plugin", "plug.py", "-o", "schemas"]
        assert main(arguments) == EXIT_USAGE
        assert capsys.readouterr().err == (
            f"ddd: -o would write over '{last.as_posix()}', which this run reads as 'plug.py'; "
            f"give it a file of its own\n"
        )
        assert list(Path("schemas").iterdir()) == [last]
        assert Path("plug.py").read_text(encoding="utf-8") == self.FILES["plug.py"]

    @pytest.mark.parametrize("link", ["second", "kept/A.ddd.json"])
    def test_the_file_a_link_leads_to_is_named(
        self, link: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The writer follows a link at its target, and the name of this one, or the folder it is
        in, says nothing of the file it would write. Made with ``symlink_to``, as the other file
        links of this suite are."""
        Path("kept").mkdir()
        Path(link).symlink_to(Path("A.ddd.json").resolve())
        before = Path("A.ddd.json").read_bytes()
        assert main(["dump", "p.ddd.json", "-o", link]) == EXIT_USAGE
        assert capsys.readouterr().err.splitlines()[-1] == (
            f"ddd: -o would write over '{link}', which this run reads as 'A.ddd.json'; "
            f"give it a file of its own"
        )
        assert Path("A.ddd.json").read_bytes() == before
        assert Path(link).is_symlink()

    def test_another_case_is_named_as_the_disk_spells_it(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Windows takes the two spellings for one path and has the one file; elsewhere the second
        is linked to the first. The message is the same."""
        if not Path("a.ddd.json").exists():
            os.link("A.ddd.json", "a.ddd.json")
        before = Path("A.ddd.json").read_bytes()
        assert main(["dump", "p.ddd.json", "-o", "a.ddd.json"]) == EXIT_USAGE
        assert capsys.readouterr().err.splitlines()[-1] == (
            "ddd: -o would write over 'a.ddd.json', which this run reads as 'A.ddd.json'; "
            "give it a file of its own"
        )
        assert Path("A.ddd.json").read_bytes() == before

    def test_a_file_out_of_the_directory_is_named_in_full(
        self, tmp_path_factory: pytest.TempPathFactory, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """As a finding names one: by its path from the directory the run started in, or whole."""
        elsewhere = tmp_path_factory.mktemp("elsewhere") / "A.ddd.json"
        Path("A.ddd.json").rename(elsewhere)
        write_tree(Path(), {"p.ddd.json": project("P", elsewhere.as_posix())})
        os.link(elsewhere, "second")
        said = (
            f"-o would write over 'second', which this run reads as '{elsewhere.as_posix()}'; "
            f"give it a file of its own"
        )
        self.refused(["dump", "p.ddd.json", "-o", "second"], said, capsys)

    def test_a_copy_is_no_second_name(self) -> None:
        """The control: another file, though it holds the same."""
        shutil.copy("A.ddd.json", "second")
        assert main(["dump", "p.ddd.json", "-o", "second"]) == EXIT_OK
        assert json.loads(Path("second").read_text(encoding="utf-8"))["format"] == DICTIONARY_FORMAT


class TestARecordOrASchemaThatIsADescription:
    """``build-info -o`` and ``schema -o`` overwrite no description, and ``build-info -o`` is
    written as a dictionary is: staged, and left alone when nothing changes."""

    FILES = TestAnArtefactThatIsAFileTheRunRead.FILES

    def made(self, tree: Path) -> Path:
        write_tree(tree, self.FILES)
        return tree / "project.ddd.json"

    refused = TestAnArtefactThatIsAFileTheRunRead.refused

    @pytest.mark.parametrize("name", ["project.ddd.json", "project.json"])
    def test_a_build_record_over_the_description_it_names_is_refused(
        self, name: str, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Whatever the description is called: the file named is the one refused."""
        self.made(tree)
        named = tree / name
        named.write_text(named.read_text(encoding="utf-8") if named.exists() else "{}\n", "utf-8")
        self.refused(["build-info", str(named), "-o", str(named)], named, capsys)

    def test_a_build_record_through_a_link_to_the_description_spelled_otherwise_is_refused(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The writer follows a link at its target, so a record named through a link to the
        description lands in the description. Both the target and the description are resolved to be
        compared, and the link is refused however the description is spelled - through ``..``, a
        linked directory, a junction or a ``subst`` drive: were only the target resolved, such a
        spelling would tell the two apart, and the record would replace the description, saying
        `wrote` and exiting 0. Made with ``symlink_to``, as the other file links of this suite
        are."""
        root = self.made(tree)
        (tree / "sub").mkdir()
        link = tree / "record.json"
        link.symlink_to("project.ddd.json")
        spelled = tree / "sub" / ".." / "project.ddd.json"
        before = root.read_bytes()
        assert main(["build-info", str(spelled), "-o", str(link)]) == EXIT_USAGE
        said = capsys.readouterr().err
        assert f"-o would write over '{link.as_posix()}', which this run reads" in said
        assert root.read_bytes() == before
        assert link.is_symlink()

    @pytest.mark.parametrize("command", ["build-info", "schema"])
    def test_a_description_name_is_no_target_for_a_record_or_a_schema(
        self, command: str, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Neither reads the description it overwrites, so the name alone refuses it."""
        write_tree(tree, self.FILES)
        target = tree / "A.ddd.json"
        before = target.read_bytes()
        arguments = (
            ["build-info", str(tree / "project.ddd.json")]
            if command == "build-info"
            else [
                "schema",
                "component",
            ]
        )
        assert main([*arguments, "-o", str(target)]) == EXIT_USAGE
        said = capsys.readouterr().err
        assert f"-o names a description, '{target.as_posix()}'" in said
        assert said.endswith("is not one; give it another name\n")
        assert target.read_bytes() == before

    @pytest.mark.parametrize("command", ["build-info", "schema"])
    def test_a_description_name_is_refused_in_any_case(
        self, command: str, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A file system that ignores case holds the description under either spelling."""
        write_tree(tree, self.FILES)
        target = tree / "Other.DDD.JSON"
        arguments = (
            ["build-info", str(tree / "project.ddd.json")]
            if command == "build-info"
            else [
                "schema",
                "component",
            ]
        )
        assert main([*arguments, "-o", str(target)]) == EXIT_USAGE
        assert f"-o names a description, '{target.as_posix()}'" in capsys.readouterr().err
        assert not target.exists()

    def test_a_build_record_naming_a_directory_is_refused(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self.made(tree)
        assert main(["build-info", str(root), "-o", "."]) == EXIT_USAGE
        assert "-o names a directory, '.'; give it a file to write" in capsys.readouterr().err

    def test_a_build_record_is_written_like_a_dictionary_and_left_alone_when_unchanged(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self.made(tree)
        target = tree / "build" / "ddd-build.json"
        assert main(["build-info", str(root), "-o", str(target)]) == EXIT_OK
        assert capsys.readouterr().err == f"wrote       {target.as_posix()} (created)\n"
        stamp = target.stat().st_mtime_ns - 10**10
        os.utime(target, ns=(stamp, stamp))
        assert main(["build-info", str(root), "-o", str(target)]) == EXIT_OK
        assert capsys.readouterr().err == f"unchanged   {target.as_posix()}\n"
        assert target.stat().st_mtime_ns == stamp
        assert [path.name for path in target.parent.iterdir()] == ["ddd-build.json"]


def test_assigning_ids_writes_one_per_producing_declaration(tree, capsys):
    write_tree(
        tree,
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component(
                "A", declare("local", "X"), declare("output", "Y"), declare("input", "Z")
            ),
        },
    )
    assert main(["id", "--assign", str(tree / "a.ddd.json")]) == EXIT_OK
    assert "wrote 2 ids" in capsys.readouterr().err
    written = json.loads((tree / "a.ddd.json").read_text(encoding="utf-8"))
    interface = written["component"]["interface"]
    # Against the published pattern rather than a hand-written one: `[a-z0-9]{12}` would
    # accept `i`, `l`, `o` and `u`, which the alphabet excludes precisely so that an id read
    # off a screen can be typed back. The alphabet itself is pinned in tests/test_models.py.
    assert re.fullmatch(OBJECT_ID_PATTERN, interface[0]["definition"]["id"])
    assert re.fullmatch(OBJECT_ID_PATTERN, interface[1]["definition"]["id"])
    assert "id" not in interface[2]["definition"], "a consumer owns no identity"


class TestIdWithoutAssign:
    def test_it_is_a_usage_error_and_no_file_is_edited(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Y")),
            },
        )
        before = (tree / "a.ddd.json").read_bytes()
        with pytest.raises(SystemExit) as exited:
            main(["id", str(tree / "a.ddd.json")])
        assert exited.value.code == EXIT_USAGE
        assert "--assign" in capsys.readouterr().err
        assert (tree / "a.ddd.json").read_bytes() == before


PLUGIN_ARTEFACT = "report_card"
"""The name of an artefact no built-in command has, as ``ddd generate`` is asked for it."""


def commands_with(dest: str) -> dict[tuple[str, ...], Any]:
    """The commands of the parser, by their words, that take an option stored as ``dest``:
    found by walking the parser ``main`` builds for a ``generate`` of a plugin's artefact, so
    that the command such an artefact adds is walked too, and a command added later is held to
    what is asked of the others."""
    found: dict[tuple[str, ...], Any] = {}

    def walk(parser: Any, words: tuple[str, ...]) -> None:
        if any(action.dest == dest for action in parser._actions):
            found[words] = parser
        if any(a.__class__.__name__ == "_SubParsersAction" for a in parser._actions):
            for name, sub in subcommands(parser).items():
                walk(sub, (*words, name))

    walk(_build_parser(_plugin_artefact(["generate", PLUGIN_ARTEFACT])), ())
    return found


class TestTheFormatOfAReport:
    def test_every_command_that_has_the_option_is_found(self) -> None:
        found = commands_with("format")
        # Down to the commands of two words, and to the one a plugin's artefact adds.
        assert ("tool", "from-elf") in found
        assert ("generate", "a2l") in found
        assert ("generate", PLUGIN_ARTEFACT) in found
        assert ("check",) in found

    def test_each_takes_text_and_json_and_no_other(self) -> None:
        for words, parser in commands_with("format").items():
            (option,) = [action for action in parser._actions if action.dest == "format"]
            assert list(option.choices) == ["text", "json"], words
            assert option.default == "text", words

    def test_each_refuses_anything_else_with_a_usage_error(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        for words in commands_with("format"):
            with pytest.raises(SystemExit) as exited:
                main([*words, "--format", "xml"])
            assert exited.value.code == EXIT_USAGE, words
            assert "invalid choice: 'xml'" in capsys.readouterr().err, words


class TestIdExpandsAPatternTheShellLeftAlone:
    """``cmd`` and PowerShell hand ``components/*.ddd.json`` to the command as typed, where bash
    expands it: ``ddd id --assign`` reads an argument that names no file but holds a pattern
    character as a pattern, against the directory the run started in."""

    @staticmethod
    def stamped(path: Path) -> bool:
        return '"id"' in path.read_text(encoding="utf-8")

    def two_components(self, tree: Path) -> None:
        write_tree(
            tree,
            {
                f"components/{name}.ddd.json": component(name.upper(), declare("local", f"X{name}"))
                for name in ("a", "b")
            },
        )

    def test_it_takes_a_pattern_for_what_the_loader_does(self) -> None:
        """The command asks the loader to expand the pattern (``expand_include``), which reads an
        entry as one by its own three characters: the two sets are one."""
        assert cli._PATTERN_CHARACTERS == loading._GLOB_CHARACTERS

    def test_a_pattern_is_expanded_against_the_directory_the_run_started_in(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.two_components(tree)
        monkeypatch.chdir(tree)
        assert main(["id", "--assign", "components/*.ddd.json"]) == EXIT_OK
        assert capsys.readouterr().err == "wrote 2 ids\n"
        assert all(self.stamped(tree / "components" / f"{name}.ddd.json") for name in "ab")

    def test_it_is_read_against_where_the_run_started_not_where_the_process_is(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A plugin may change the working directory, and :func:`_fixed_paths` fixed what the
        command line names before it did."""
        self.two_components(tree)
        elsewhere = tree / "elsewhere"
        elsewhere.mkdir()
        monkeypatch.chdir(tree)
        monkeypatch.setattr(cli, "_started_in", lambda: tree)
        monkeypatch.chdir(elsewhere)
        assert main(["id", "--assign", "components/*.ddd.json"]) == EXIT_OK
        assert capsys.readouterr().err == "wrote 2 ids\n"

    def test_the_matches_are_sorted_and_spelled_under_where_the_run_started(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``**`` is read as the loader reads it, a file of the directory itself and of a
        directory under it alike, and the files come in the order of their POSIX spelling."""
        names = ["z.ddd.json", "m/b.ddd.json", "a/c.ddd.json", "m/a.ddd.json", "a.ddd.json"]
        write_tree(tree, dict.fromkeys(names, "{ not json"))
        monkeypatch.chdir(tree)
        reason = loaders_reason("{ not json")
        assert main(["id", "--assign", "**/*.ddd.json"]) == EXIT_FINDINGS
        assert capsys.readouterr().err.splitlines() == [
            *[
                f"{Path(name)}: not readable as json ({reason}), skipped"
                for name in sorted(names, key=lambda name: Path(name).as_posix())
            ],
            "wrote 0 ids",
        ]

    def test_the_files_of_every_argument_are_stamped_in_the_order_given(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.two_components(tree)
        write_tree(tree, {"c.ddd.json": component("C", declare("local", "Xc"))})
        monkeypatch.chdir(tree)
        arguments = ["id", "--assign", "components/*.ddd.json", "c.ddd.json"]
        assert main(arguments) == EXIT_OK
        assert capsys.readouterr().err == "wrote 3 ids\n"

    def test_an_absolute_pattern_is_spelled_as_it_resolves(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, {"a.ddd.json": "{ not json"})
        monkeypatch.chdir(tree)
        assert main(["id", "--assign", str(tree / "*.ddd.json")]) == EXIT_FINDINGS
        reason = loaders_reason("{ not json")
        shown = (tree / "a.ddd.json").resolve()
        assert f"{shown}: not readable as json ({reason}), skipped\n" in capsys.readouterr().err

    def test_a_file_outside_the_directory_is_spelled_as_it_resolves(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, {"shared/a.ddd.json": "{ not json"})
        (tree / "work").mkdir()
        monkeypatch.chdir(tree / "work")
        assert main(["id", "--assign", "../shared/*.ddd.json"]) == EXIT_FINDINGS
        shown = (tree / "shared" / "a.ddd.json").resolve()
        assert f"{shown}: not readable as json" in capsys.readouterr().err

    def test_a_pattern_matching_nothing_is_reported_as_such(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.two_components(tree)
        monkeypatch.chdir(tree)
        assert main(["id", "--assign", "components/*.nothing.json"]) == EXIT_FINDINGS
        assert capsys.readouterr().err == (
            f"{Path('components/*.nothing.json')}: matches no file, skipped\nwrote 0 ids\n"
        )

    @pytest.mark.parametrize(
        "refusal", [OSError("denied"), ValueError("bad"), NotImplementedError("no")]
    )
    def test_a_pattern_pathlib_refuses_is_reported_with_its_reason(
        self,
        refusal: Exception,
        tree: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Which patterns pathlib refuses depends on its version, so the refusal is given."""

        def refusing(*arguments: object) -> list[Path]:
            raise refusal

        monkeypatch.setattr(loading, "expand_include", refusing)
        assert main(["id", "--assign", "a*.ddd.json"]) == EXIT_FINDINGS
        assert capsys.readouterr().err == (
            f"a*.ddd.json: not a pattern that can be expanded ({refusal}), skipped\nwrote 0 ids\n"
        )

    def test_a_name_that_is_a_file_is_the_file_whatever_it_holds(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """As an ``includes`` entry is: a directory named ``proj [v2]`` is not a character class."""
        write_tree(
            tree, {"a[1].ddd.json": component("A", declare("local", "X")), "a1.ddd.json": "{"}
        )
        monkeypatch.chdir(tree)
        assert main(["id", "--assign", "a[1].ddd.json"]) == EXIT_OK
        assert capsys.readouterr().err == "wrote 1 id\n"

    def test_a_name_that_is_a_file_is_spelled_as_typed_not_as_it_resolves(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A file a pattern found is spelled as it resolves; one the command line named is not
        read as a pattern at all, and prints as it was typed. Made with ``symlink_to``, as the
        link test of this file is."""
        write_tree(tree, {"real.ddd.json": "{ not json"})
        (tree / "a[1].ddd.json").symlink_to("real.ddd.json")
        monkeypatch.chdir(tree)
        assert main(["id", "--assign", "a[1].ddd.json"]) == EXIT_FINDINGS
        assert capsys.readouterr().err.startswith("a[1].ddd.json: not readable as json (")

    def test_a_file_that_is_not_there_is_not_taken_for_a_pattern(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(tree)
        assert main(["id", "--assign", "missing.ddd.json"]) == EXIT_FINDINGS
        assert "missing.ddd.json: does not exist, skipped\n" in capsys.readouterr().err


def test_assigning_ids_twice_changes_nothing(tree):
    write_tree(
        tree,
        {
            "project.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("local", "X")),
        },
    )
    assert main(["id", "--assign", str(tree / "a.ddd.json")]) == EXIT_OK
    once = (tree / "a.ddd.json").read_text(encoding="utf-8")
    assert main(["id", "--assign", str(tree / "a.ddd.json")]) == EXIT_OK
    assert (tree / "a.ddd.json").read_text(encoding="utf-8") == once


def test_assigning_ids_leaves_the_rest_of_the_file_alone(tree):
    """One inserted line per declaration, and nothing else touched."""
    original = (
        '{\n  "component": {\n    "name": "A",\n    "interface": [\n      {\n'
        '        "scope": "local",\n        "definition": {\n'
        '          "name": "X",\n          "datatype": "uint8",\n'
        '          "conversion": {"kind": "identity"},\n          "kind": "measurement",\n'
        '          "volatile": false\n        }\n      }\n    ]\n  }\n}\n'
    )
    write_tree(tree, {"a.ddd.json": original})
    assert main(["id", "--assign", str(tree / "a.ddd.json")]) == EXIT_OK
    after = (tree / "a.ddd.json").read_text(encoding="utf-8")
    added = [line for line in after.splitlines() if line not in original.splitlines()]
    assert len(added) == 1
    assert added[0].startswith('          "id": "')


def loaders_reason(text: str) -> str:
    """What the loader says of ``text`` that is not json as it reads it: the reason ``ddd id``
    gives for a file it skips."""
    with pytest.raises(ValueError) as refused:
        parse_json_text(text)
    return str(refused.value)


def test_assigning_ids_skips_a_file_it_cannot_parse(tree, capsys):
    write_tree(tree, {"a.ddd.json": "{ not json"})
    assert main(["id", "--assign", str(tree / "a.ddd.json")]) == EXIT_FINDINGS
    assert (tree / "a.ddd.json").read_text(encoding="utf-8") == "{ not json"
    captured = capsys.readouterr().err
    reason = loaders_reason("{ not json")
    assert f"{tree / 'a.ddd.json'}: not readable as json ({reason}), skipped" in captured
    assert "wrote 0 ids" in captured


def test_assigning_ids_reports_a_file_it_cannot_write_and_stamps_the_rest(
    tree, monkeypatch, capsys
):
    """A file that cannot be parsed "is reported while the others are stamped"; one that
    cannot be written was not held to that - the run stopped on it with a bare errno, the
    files after it untouched and no total at all."""
    files = {
        f"{name}.ddd.json": component(name.upper(), declare("local", f"X{name}"))
        for name in ("first", "locked", "last")
    }
    write_tree(tree, files)
    staging = editing._new_stage

    def refusing(target: Path, *access: Path | None) -> Any:
        if target.name == "locked.ddd.json":  # the stage the engine writes beside the file
            raise PermissionError(errno.EACCES, "Permission denied", str(target))
        return staging(target, *access)

    monkeypatch.setattr(editing, "_new_stage", refusing)
    named = [str(tree / name) for name in files]
    assert main(["id", "--assign", *named]) == EXIT_FINDINGS
    captured = capsys.readouterr().err
    assert f"{tree / 'locked.ddd.json'}: cannot be written, skipped" in captured
    assert "wrote 2 ids" in captured
    assert '"id"' in (tree / "last.ddd.json").read_text(encoding="utf-8")
    assert '"id"' not in (tree / "locked.ddd.json").read_text(encoding="utf-8")


def test_assigning_ids_reports_a_read_only_file_and_stamps_the_rest(tree, capsys):
    """A checkout somebody kept read-only has no protection but the tool's refusal: the file was
    replaced all the same, a rename asking the permission of the folder and not of the file,
    and left with the mode a new file gets. Nobody has the permission to write it, which stops
    even a process that may write anything - ``ddd id`` run as root, in a container."""
    files = {
        f"{name}.ddd.json": component(name.upper(), declare("local", f"X{name}"))
        for name in ("first", "locked", "last")
    }
    write_tree(tree, files)
    locked = tree / "locked.ddd.json"
    locked.chmod(0o444)
    before, mode = locked.read_bytes(), stat.S_IMODE(locked.stat().st_mode)
    named = [str(tree / name) for name in files]
    assert main(["id", "--assign", *named]) == EXIT_FINDINGS
    captured = capsys.readouterr().err
    assert f"{locked}: cannot be written, skipped" in captured
    assert "wrote 2 ids" in captured
    assert locked.read_bytes() == before
    assert stat.S_IMODE(locked.stat().st_mode) == mode
    assert '"id"' in (tree / "first.ddd.json").read_text(encoding="utf-8")
    assert '"id"' in (tree / "last.ddd.json").read_text(encoding="utf-8")
    assert list(tree.glob("*" + STAGING_SUFFIX)) == []


def test_assigning_ids_does_not_touch_a_file_with_nothing_to_stamp(tree, capsys):
    """A second run changes nothing: the file is not written again with the bytes it has - which
    a checkout kept read-only would refuse, and report - but left as it is."""
    path = tree / "a.ddd.json"
    write_tree(tree, {"a.ddd.json": component("A", declare("local", "X", id="k7m2q9xr4t8w"))})
    path.chmod(0o444)
    before = path.stat()
    assert main(["id", "--assign", str(path)]) == EXIT_OK
    assert "wrote 0 ids" in capsys.readouterr().err
    after = path.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)


def test_assigning_ids_does_not_write_over_a_file_saved_while_it_worked(tree, monkeypatch, capsys):
    """The bytes the ids were worked out for are the bytes the engine checks the file against:
    one saved since the command read it is somebody's, and a rename over it would lose the save -
    which the stamp, as good a description as the one read, would not have shown."""
    path = tree / "a.ddd.json"
    write_tree(tree, {"a.ddd.json": component("A", declare("local", "X"))})
    saved = path.read_bytes().replace(b'"name": "A"', b'"name": "B"', 1)
    assert saved != path.read_bytes()
    walking = identity.unstamped

    def saving(document: Any) -> list[tuple[str, bool]]:
        wanted = walking(document)
        path.write_bytes(saved)  # the editor's save, landing once the command has read the file
        return wanted

    monkeypatch.setattr(identity, "unstamped", saving)
    assert main(["id", "--assign", str(path)]) == EXIT_FINDINGS
    assert f"{path}: changed while it was being stamped, skipped" in capsys.readouterr().err
    assert path.read_bytes() == saved
    assert list(tree.glob("*" + STAGING_SUFFIX)) == []


@pytest.mark.parametrize("mode", [0o600, 0o640])
def test_assigning_ids_keeps_the_mode_of_the_file(tree, mode):
    """A file written afresh takes the umask's mode rather than its own: a description kept to
    its owner came back readable by the group, and one kept group-writable came back without
    it. A mode is what a checkout's owner chose, and a stamp is not a reason to change it."""
    path = tree / "a.ddd.json"
    write_tree(tree, {"a.ddd.json": component("A", declare("local", "X"))})
    path.chmod(mode)
    kept = stat.S_IMODE(path.stat().st_mode)
    assert main(["id", "--assign", str(path)]) == EXIT_OK
    assert '"id"' in path.read_text(encoding="utf-8")
    assert stat.S_IMODE(path.stat().st_mode) == kept


def test_assigning_ids_writes_through_a_symbolic_link_and_leaves_it_a_link(tree, capsys):
    """A description shared between projects by a link is one description: the id belongs in
    the file the link names. The staged file was renamed onto the link's own name, which
    replaced the link with a copy holding the id and left the shared file without one - each
    project then minting an identity of its own for one object, and ``wrote 1 id`` said it was
    done.

    Made with ``symlink_to`` as the language server's own link test makes its: Windows makes a
    file link for any account where Developer Mode is on, and elsewhere only for an account
    holding the privilege to create one; on the continuous integration's runners it is made."""
    write_tree(tree, {"shared/common.ddd.json": component("A", declare("output", "X"))})
    (tree / "proj").mkdir()
    link = tree / "proj" / "common.ddd.json"
    link.symlink_to(Path("..") / "shared" / "common.ddd.json")
    shared = tree / "shared" / "common.ddd.json"
    assert main(["id", "--assign", str(link)]) == EXIT_OK
    assert "wrote 1 id" in capsys.readouterr().err
    assert link.is_symlink()
    assert link.resolve() == shared.resolve()
    stamped = json.loads(shared.read_text(encoding="utf-8"))
    assert re.fullmatch(OBJECT_ID_PATTERN, stamped["component"]["interface"][0]["definition"]["id"])
    assert link.read_bytes() == shared.read_bytes()
    assert [entry.name for entry in shared.parent.iterdir()] == [shared.name]
    assert [entry.name for entry in link.parent.iterdir()] == [link.name]


@pytest.mark.parametrize(
    "spelled",
    [
        pytest.param(
            ('"volatile": false', '"volatile": false, "volatile": false'), id="a-key-spelled-twice"
        ),
        pytest.param(('"volatile": false', '"volatile": false, "init": NaN'), id="nan"),
    ],
)
def test_assigning_ids_refuses_a_file_the_loader_refuses(tree, capsys, spelled):
    """Python reads both and DDD reads neither: ``ddd check`` reports each as ``json-syntax``.
    A file it could not read is one this command must not rewrite, and it was stamped - ``wrote
    1 id``, exit 0 - because it asked python's parser rather than the loader's."""
    good = json.dumps(component("A", declare("local", "X")), indent=2)
    files = {
        "first.ddd.json": good,
        "refused.ddd.json": good.replace(*spelled),
        "last.ddd.json": good,
    }
    write_tree(tree, files)
    refusing = tree / "refused.ddd.json"
    before = refusing.read_bytes()
    assert main(["check", str(refusing), "--standalone"]) == EXIT_FINDINGS
    assert "json-syntax" in capsys.readouterr().err
    named = [str(tree / name) for name in files]
    assert main(["id", "--assign", *named]) == EXIT_FINDINGS
    captured = capsys.readouterr().err
    assert (
        f"{refusing}: not readable as json ({loaders_reason(refusing.read_text())}), skipped"
        in captured
    )
    assert "wrote 2 ids" in captured
    assert refusing.read_bytes() == before
    assert '"id"' in (tree / "first.ddd.json").read_text(encoding="utf-8")
    assert '"id"' in (tree / "last.ddd.json").read_text(encoding="utf-8")
    assert list(tree.glob("*" + STAGING_SUFFIX)) == []


def test_assigning_ids_skips_a_whole_number_past_pythons_digits_in_the_loaders_words(tree, capsys):
    """``ddd id`` skips a file holding a whole number of more digits than python converts, and the
    reason it gives is the loader's own (SPEC 7), the sentence ``ddd check`` says, never python's
    advice to raise its bound."""
    path = tree / "a.ddd.json"
    text = json.dumps(component("A", declare("local", "X")), indent=2)
    path.write_text(text.replace('"volatile": false', '"volatile": false, "init": ' + LONG_WHOLE))
    before = path.read_bytes()
    assert main(["check", str(path), "--standalone"]) == EXIT_FINDINGS
    assert f": error[schema]: {TOO_MANY_DIGITS}" in capsys.readouterr().err
    assert main(["id", "--assign", str(path)]) == EXIT_FINDINGS
    said = capsys.readouterr().err
    assert f"{path}: not readable as json ({TOO_MANY_DIGITS}), skipped" in said
    assert "set_int_max_str_digits" not in said
    assert path.read_bytes() == before


def test_assigning_ids_skips_a_lone_surrogate_in_the_loaders_words(tree, capsys):
    """``ddd id`` skips a file whose description holds half of a surrogate pair alone, a string
    ``ddd check`` refuses, and leaves the file as it is: the reason it gives is the loader's own
    (SPEC 7), where a reader that took the string as json would stamp the file."""
    path = tree / "a.ddd.json"
    path.write_text(json.dumps(component("A", declare("local", "X", description=LONE)), indent=2))
    before = path.read_bytes()
    assert main(["check", str(path), "--standalone"]) == EXIT_FINDINGS
    finding = f"#component.interface[0].definition.description: error[json-syntax]: {LONE_SAID}"
    assert finding in capsys.readouterr().err
    assert main(["id", "--assign", str(path)]) == EXIT_FINDINGS
    assert f"{path}: not readable as json ({LONE_SAID}), skipped" in capsys.readouterr().err
    assert path.read_bytes() == before


def test_assigning_ids_skips_a_file_of_two_byte_order_marks_in_the_loaders_words(tree, capsys):
    """``ddd id`` reads past the one mark a file may begin with, as the loader does, and the second
    is refused in the loader's words, not in python's advice on the codec to decode with: the reason
    is the loader's own finding, as SPEC 7 has it."""
    path = tree / "a.ddd.json"
    text = json.dumps(component("A", declare("local", "X")), indent=2)
    path.write_text(MARK * 2 + text, encoding="utf-8")
    before = path.read_bytes()
    bag = DiagnosticBag()
    assert loading.load_workspace(path, bag) is None
    ((check, message),) = [(found.check, found.message) for found in bag]
    assert (check, message) == ("json-syntax", MARK_SAID)
    assert main(["id", "--assign", str(path)]) == EXIT_FINDINGS
    said = capsys.readouterr().err
    assert f"{path}: not readable as json ({message}: line 1 column 1 (char 0)), skipped" in said
    assert "utf-8-sig" not in said
    assert path.read_bytes() == before


def test_assigning_ids_reports_a_file_the_loader_refuses_even_with_nothing_to_stamp(tree, capsys):
    """Said whatever the file holds: a description DDD does not read is skipped and reported
    the way one that is not json at all is, not left to be found by the run that checks it."""
    path = tree / "a.ddd.json"
    stamped = json.dumps(component("A", declare("local", "X", id="k7m2q9xr4t8w")), indent=2)
    path.write_text(stamped.replace('"volatile": false', '"volatile": false, "init": NaN'))
    before = path.read_bytes()
    assert main(["id", "--assign", str(path)]) == EXIT_FINDINGS
    said = f"{path}: not readable as json ({loaders_reason(path.read_text())}), skipped"
    assert said in capsys.readouterr().err
    assert path.read_bytes() == before


def test_assigning_ids_keeps_a_byte_order_mark(tree):
    """``ranges.read`` reads with utf-8-sig, so the mark is invisible by the time we edit.

    Written back as plain utf-8 it would be silently dropped - a change to a file this
    command promises to leave alone but for one line, and one that several Windows editors
    and PowerShell redirection put there in the first place.
    """
    path = tree / "a.ddd.json"
    write_tree(tree, {"a.ddd.json": component("A", declare("local", "X"))})
    path.write_bytes(codecs.BOM_UTF8 + path.read_bytes())
    assert main(["id", "--assign", str(path)]) == EXIT_OK
    assert path.read_bytes().startswith(codecs.BOM_UTF8)


def test_assigning_ids_keeps_the_line_endings(tree):
    """``read`` decodes with universal newlines, so a crlf file arrives here as lf.

    Written back with the default translation it would come out lf on Linux and crlf on
    Windows, whatever it went in as - a diff on every line of the file, which is exactly what
    makes editing a hand-authored source unreviewable.
    """
    path = tree / "a.ddd.json"
    write_tree(tree, {"a.ddd.json": component("A", declare("local", "X"))})
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert main(["id", "--assign", str(path)]) == EXIT_OK
    assert b"\r\n" in path.read_bytes()
    assert path.read_bytes().replace(b"\r\n", b"").count(b"\n") == 0


def test_assigning_ids_keeps_a_file_free_of_crlf(tree):
    """The other side of ``test_assigning_ids_keeps_the_line_endings``.

    ``write_tree`` passes ``newline=""`` (``tests/conftest.py``), so the fixture is an lf file
    on every platform and there is nothing to translate back before stamping it. A project
    that has only ever seen ``\\n`` must not gain a ``\\r`` from being stamped.
    """
    path = tree / "a.ddd.json"
    write_tree(tree, {"a.ddd.json": component("A", declare("local", "X"))})
    assert b"\r\n" not in path.read_bytes()
    assert main(["id", "--assign", str(path)]) == EXIT_OK
    assert b"\r\n" not in path.read_bytes()


def test_assigning_ids_ignores_a_file_that_is_not_a_json_object(tree):
    """A component file is the only kind that declares data objects.

    ``ddd id --assign`` is pointed at whatever files a shell glob expands to, so a stray
    json file that is not even an object - an array, here - has to be left alone rather
    than crash the run.
    """
    write_tree(tree, {"a.ddd.json": "[]"})
    assert main(["id", "--assign", str(tree / "a.ddd.json")]) == EXIT_OK
    assert (tree / "a.ddd.json").read_text(encoding="utf-8") == "[]"


def test_assigning_ids_ignores_a_project_file(tree):
    """A project file is valid json and an object, but declares no interface at all.

    Pointing the command at a whole project's file list has to be as safe as pointing it at
    one component, so the project file in the middle of that list is skipped rather than
    reported as a problem.
    """
    write_tree(tree, {"project.ddd.json": project("P", "a.ddd.json")})
    assert main(["id", "--assign", str(tree / "project.ddd.json")]) == EXIT_OK


def test_assigning_ids_ignores_a_component_with_no_interface(tree):
    """A component may declare no interface at all; there is then nothing to stamp."""
    write_tree(tree, {"a.ddd.json": {"component": {"name": "A"}}})
    assert main(["id", "--assign", str(tree / "a.ddd.json")]) == EXIT_OK


class TestBaselineUnderStrict:
    def test_a_warning_in_the_baseline_does_not_abort_a_strict_comparison(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A past delivery's warnings are nobody's problem now, however strict this run is:
        the comparison still runs and the renames are still written."""

        def delivery(alignment: int) -> dict[str, Any]:
            return {
                "p.ddd.json": project("P", "s.ddd.json", "a.ddd.json"),
                "s.ddd.json": {
                    "sections": [
                        {"section": ".slow", "access": "read-write", "alignment": alignment}
                    ]
                },
                "a.ddd.json": component("A", declare("local", "X", "uint32", section=".slow")),
            }

        write_tree(tmp_path / "old", delivery(1))
        write_tree(tmp_path / "new", delivery(4))
        renames = tmp_path / "renames.json"
        arguments = [
            "compare",
            "--strict",
            str(tmp_path / "old" / "p.ddd.json"),
            str(tmp_path / "new" / "p.ddd.json"),
            "--renames",
            str(renames),
            "-W",
            "missing-id=ignore",
        ]
        assert main(arguments) == EXIT_OK
        assert "can replace" in capsys.readouterr().err
        assert renames.read_text(encoding="utf-8") == "[]\n"


class TestCmakeModule:
    def test_the_a2l_options_are_not_passed_to_a_c_only_generation(self) -> None:
        """A run without the a2l refuses its options; a rule carrying them fails on every build.
        The byte order reaches the run before the link only where that run writes the a2l, and
        the map never does: the step after the link reads it."""
        from ddd.cli import cmake_module_directory

        directory = cmake_module_directory()
        assert directory is not None
        text = (directory / "Ddd.cmake").read_text(encoding="utf-8")
        appended = text.index("list(APPEND generate_options --byte-order")
        guard = text[:appended].rsplit("if(", 1)[1]
        assert "NOT arg_NO_A2L" in guard, "--byte-order is appended without a NO_A2L guard"
        assert "NOT a2l_after_the_link" in guard, "--byte-order reaches a run without the a2l"
        assert "generate_options --address-map" not in text


def test_assigning_ids_fills_an_explicit_null(tree, capsys):
    """``"id": null`` is what the dump writes for an unstamped object; a description carrying
    it is as unstamped as one without the key, and the check says so."""
    path = tree / "a.ddd.json"
    write_tree(tree, {"a.ddd.json": component("A", declare("output", "X", id=None))})
    assert main(["id", "--assign", str(path)]) == EXIT_OK
    assert "wrote 1 id" in capsys.readouterr().err
    stamped = json.loads(path.read_text(encoding="utf-8"))
    assert re.fullmatch(OBJECT_ID_PATTERN, stamped["component"]["interface"][0]["definition"]["id"])


def test_assigning_ids_stamps_a_declaration_whose_name_key_is_escaped(tree, capsys):
    """``"na\\u006de"`` is ``name``: a json escape is a spelling, not a different key.

    The scan recorded the key as it was written, so the pointer the insertion was computed
    for named a key the parsed document has not got; the declaration was skipped without a
    word - ``wrote 0 ids``, exit 0 - while ``ddd check`` went on reporting ``missing-id``
    for it.
    """
    path = tree / "a.ddd.json"
    path.write_text(
        r"""{
  "component": {
    "name": "A",
    "interface": [
      {
        "scope": "local",
        "definition": {
          "kind": "measurement",
          "na\u006de": "V",
          "datatype": "uint8",
          "conversion": {},
          "volatile": false
        }
      }
    ]
  }
}
""",
        encoding="utf-8",
    )
    assert main(["id", "--assign", str(path)]) == EXIT_OK
    assert "wrote 1 id" in capsys.readouterr().err
    stamped = json.loads(path.read_text(encoding="utf-8"))
    assert re.fullmatch(OBJECT_ID_PATTERN, stamped["component"]["interface"][0]["definition"]["id"])


def test_assigning_ids_keeps_a_file_written_with_bare_carriage_returns(tree):
    """A file written with classic-Mac endings has no ``\\n`` at all, and none is written into it.

    A bare carriage return ends a line as much as a line feed does: the stamp goes on a line of
    its own, indented like the name it follows and ended as the file ends its lines. Read as one
    line, the stamp joined the line of the name; and the search for a line feed once found none,
    and the line the stamp added was given the ending the file does not use."""
    text = json.dumps(component("A", declare("output", "X")), indent=2)
    path = tree / "a.ddd.json"
    path.write_bytes(text.replace("\n", "\r").encode("utf-8"))
    assert main(["id", "--assign", str(path)]) == EXIT_OK
    after = path.read_bytes()
    assert b"\n" not in after
    assert after.count(b"\r") == text.count("\n") + 1
    assert re.search(rb'"name": "X",\r {10}"id": "[a-z0-9]{12}",\r', after)


def test_assigning_ids_leaves_the_file_alone_when_the_write_fails(tree, monkeypatch, capsys):
    """The new text goes to a sibling temporary and is renamed onto the description.

    Written straight onto the file, a write that died partway through - a full disk, a kill between
    the truncation and the write - would leave a hand-authored description truncated or empty, with
    nothing left to put back.
    """
    path = tree / "a.ddd.json"
    write_tree(tree, {"a.ddd.json": component("A", declare("local", "X"))})
    before = path.read_bytes()
    staging = editing._new_stage

    class FillingUp:
        """A stage that takes half its bytes and then finds the disk full."""

        def __init__(self, handle: Any) -> None:
            self.handle = handle

        def __enter__(self) -> FillingUp:
            return self

        def __exit__(self, *exception: object) -> None:
            self.handle.close()

        def write(self, data: bytes) -> None:
            self.handle.write(data[: len(data) // 2])
            raise OSError(errno.ENOSPC, "No space left on device")

    def filling_up(target: Path, *access: Path | None) -> tuple[Path, FillingUp]:
        stage, handle = staging(target, *access)
        return stage, FillingUp(handle)

    monkeypatch.setattr(editing, "_new_stage", filling_up)
    assert main(["id", "--assign", str(path)]) == EXIT_FINDINGS
    assert f"{path}: cannot be written, skipped" in capsys.readouterr().err
    assert path.read_bytes() == before
    assert list(tree.glob("*" + STAGING_SUFFIX)) == []


def test_the_id_command_stages_under_a_name_of_its_own_beside_the_file(tree, monkeypatch):
    """What the command stages its bytes under is the edit engine's: the file's name, a token
    of that write's own and the suffix every writer stages under - so that two writers of one
    file never share a stage, as they would under one fixed name."""
    path = tree / "a.ddd.json"
    write_tree(tree, {"a.ddd.json": component("A", declare("local", "X"))})
    renamed: list[tuple[Path, Path]] = []
    replacing = Path.replace

    def spying(self: Path, target: Path) -> Path:
        renamed.append((self, Path(target)))
        return replacing(self, target)

    monkeypatch.setattr(Path, "replace", spying)
    assert main(["id", "--assign", str(path)]) == EXIT_OK
    ((stage, target),) = renamed
    assert target == path.resolve()
    assert stage.parent == target.parent
    assert re.fullmatch(
        re.escape(path.name) + r"\.[0-9a-f]{8}" + re.escape(STAGING_SUFFIX), stage.name
    )


def test_assigning_ids_keeps_mixed_line_endings(tree):
    """A file with one stray CRLF line keeps exactly that one; the rest stays LF."""
    text = json.dumps(component("A", declare("output", "X")), indent=2)
    first, rest = text.split("\n", 1)
    path = tree / "a.ddd.json"
    path.write_bytes((first + "\r\n" + rest + "\n").encode("utf-8"))
    assert main(["id", "--assign", str(path)]) == EXIT_OK
    after = path.read_bytes()
    assert after.count(b"\r\n") == 1
    assert after.count(b"\n") == text.count("\n") + 2  # the final newline and one line added


def test_the_renames_file_is_written_with_the_line_endings_ddd_always_writes(tree):
    """Every file DDD writes passes ``newline=""``: the same bytes on Windows as anywhere.

    Read off the disk rather than watched for the keyword: the bytes are what a build reading
    the file gets, and a run that reached ``newline=""`` and then wrote crlf some other way
    would satisfy a spy on the argument. The delivery carries a real rename, so the document
    is more than the one line an empty ``[]`` would be and there are line endings to weigh.
    """
    for name, declared in (("old", "X"), ("new", "Y")):
        write_tree(
            tree,
            {
                f"{name}.ddd.json": project("P", f"{name}-a.ddd.json"),
                f"{name}-a.ddd.json": component("A", declare("local", declared, id="k7m2q9xr4t8w")),
            },
        )
    renames = tree / "renames.json"
    arguments = ["compare", str(tree / "old.ddd.json"), str(tree / "new.ddd.json"), "--renames"]
    assert main([*arguments, str(renames), "-W", "missing-id=ignore"]) == EXIT_OK
    body = renames.read_bytes()
    assert b'"X"' in body and b"\r\n" not in body
    assert body.count(b"\n") > 1


def test_assigning_ids_to_a_missing_file_says_so(tree, capsys):
    """A file that is not there is not a file that does not read as json, which the run said of
    it in the system's own words: it says that the file does not exist, as the loader does."""
    missing = tree / "missing.ddd.json"
    assert main(["id", "--assign", str(missing)]) == EXIT_FINDINGS
    said = capsys.readouterr().err
    assert said == f"{missing}: does not exist, skipped\nwrote 0 ids\n"


def test_a_path_that_is_there_and_cannot_be_read_keeps_the_systems_words(tree, capsys):
    """Missing is one reason the read fails, and the only one worded on its own: a directory,
    which linux refuses to read as an error of its own and windows as a denied access, is still
    reported as the system says it."""
    folder = tree / "components.ddd.json"
    folder.mkdir()
    with pytest.raises(OSError) as refused:
        folder.read_bytes()
    assert main(["id", "--assign", str(folder)]) == EXIT_FINDINGS
    said = capsys.readouterr().err
    assert (
        said == f"{folder}: not readable as json ({refused.value.strerror}), skipped\nwrote 0 ids\n"
    )


def test_a_missing_file_among_others_leaves_them_stamped(tree, capsys):
    write_tree(tree, {"a.ddd.json": component("A", declare("output", "X"))})
    missing = tree / "missing.ddd.json"
    assert main(["id", "--assign", str(missing), str(tree / "a.ddd.json")]) == EXIT_FINDINGS
    assert capsys.readouterr().err == f"{missing}: does not exist, skipped\nwrote 1 id\n"
    assert '"id"' in (tree / "a.ddd.json").read_text(encoding="utf-8")


def test_assigning_ids_skips_a_definition_without_a_name(tree, capsys):
    """Nothing to hang an id on; the loader is what has something to say about the file."""
    path = tree / "a.ddd.json"
    write_tree(
        tree,
        {
            "a.ddd.json": {
                "component": {"name": "A", "interface": [{"scope": "output", "definition": {}}]}
            }
        },
    )
    before = path.read_bytes()
    assert main(["id", "--assign", str(path)]) == EXIT_OK
    assert "wrote 0 ids" in capsys.readouterr().err
    assert path.read_bytes() == before


class TestDisplayedPath:
    """A written path is reported the way the reader typed its output directory.

    A failure on the output directory itself hands the reporter that directory, not a file
    under it, and a text join would print ``out/.``; a path join collapses the dot, for
    ``-o .`` as much as for a directory reported on its own.
    """

    def test_the_output_directory_itself_is_spelled_as_typed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        assert _displayed_path((tmp_path / "out").resolve(), Path("out")) == "out"
        assert _displayed_path((tmp_path / "out" / "x.h").resolve(), Path("./out")) == "out/x.h"
        assert _displayed_path(tmp_path.resolve(), Path()) == "."
        assert _displayed_path((tmp_path / "x.h").resolve(), Path()) == "x.h"

    def test_an_absolute_output_directory_is_spelled_as_typed_too(self, tmp_path: Path) -> None:
        """An absolute ``-o`` is printed as typed, not resolved, which would throw away the very
        spelling this exists to keep: a junction, or - portably - a climb back out of a directory,
        is the reader's own way of naming the place and is what the report should say."""
        out = tmp_path.resolve() / "out"
        typed = out / ".." / "out"
        assert _displayed_path(out / "x.h", typed) == (typed / "x.h").as_posix()
        assert _displayed_path(out / "x.h", out) == (out / "x.h").as_posix()

    def test_a_path_that_is_not_under_the_output_directory_is_left_as_it_is(
        self, tmp_path: Path
    ) -> None:
        """The failure path hands this the raw ``filename`` of an ``OSError``, which is not a
        path the renderer has already vetted: a ``-o build/gen`` whose ``build`` cannot be
        created fails on ``build``, which is above the output directory, not under it."""
        outside = tmp_path.resolve() / "build"
        assert _displayed_path(outside, outside / "gen") == outside.as_posix()

    def test_a_path_is_spelled_as_typed_when_the_directory_is_created_meanwhile(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The output directory is resolved as the renderer resolves the files it measures, through
        what exists of it: a ``-o build/gen`` another process creates while it is resolved is still
        the directory the written path is under."""
        monkeypatch.chdir(tmp_path)
        written = tmp_path.resolve() / "build" / "gen" / "x.h"
        created_while_resolved(monkeypatch, tmp_path / "build" / "gen", at=1)
        assert _displayed_path(written, Path("build/gen")) == "build/gen/x.h"
        assert (tmp_path / "build" / "gen").is_dir()


class TestTheDictionaryIsWeighedAsTheArtefactsAre:
    """``--dictionary`` is held to the files the renderer resolved, and resolved as they are:
    a directory created while it is resolved cannot hide a clash with an artefact."""

    def test_a_dictionary_over_an_artefact_is_refused_when_the_directory_is_created_meanwhile(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        out = tmp_path / "gen"
        artefact = GeneratedFile(tmp_path.resolve() / "gen" / "ddd_globals.c", "x\n", "c")
        dictionary = read_dictionary(DEMO, DiagnosticBag())
        assert dictionary is not None
        created_while_resolved(monkeypatch, out, at=1)
        with pytest.raises(ValueError, match=r"would both write 'ddd_globals\.c'"):
            _dictionary_file(dictionary.dictionary, out / "ddd_globals.c", [artefact], out)
        assert out.is_dir()

    def test_a_dictionary_named_as_the_manifest_is_refused_when_the_directory_is_created_meanwhile(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The output directory resolved as the dictionary is, through what exists of it: here it
        is created, its own directory with it, while it is resolved."""
        out = tmp_path / "build" / "gen"
        dictionary = read_dictionary(DEMO, DiagnosticBag())
        assert dictionary is not None
        created_while_resolved(monkeypatch, out, at=2)
        with pytest.raises(ValueError, match="the name the manifest of this run is kept under"):
            _dictionary_file(dictionary.dictionary, out / MANIFEST_NAME, [], out)
        assert out.is_dir()

    def test_a_dictionary_a_climb_leads_to_through_a_link_is_the_one_the_run_wrote(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``--dictionary gen/missing/../inside/d.json``, ``inside`` a link to ``gen/real``, names
        ``gen/real/d.json`` on posix, where the run writes it: weighed as written, the link left
        standing, it would pass for another file, and the record of a run that had written
        ``real/d.json`` before would have this run delete the dictionary it had just written. A
        writer weighing it by its spelling too, which posix cannot look up through the missing part,
        would report the dictionary created, and make ``gen/missing`` on its way. It is the file the
        first run wrote, found unchanged."""
        write_tree(tree, TestATargetThatIsALinkOrNoFile.FILES)
        out = tree / "gen"
        (out / "real").mkdir(parents=True)
        directory_link(out / "inside", out / "real")
        arguments = ["generate", "a2l", str(tree / "project.ddd.json"), "-o", str(out)]
        arguments += ["-W", "missing-id=ignore", "--dictionary"]
        assert main([*arguments, str(out / "real" / "d.json")]) == EXIT_OK
        capsys.readouterr()
        climb = out / "missing" / ".." / "inside" / "d.json"
        assert main([*arguments, str(climb)]) == EXIT_OK
        assert f"unchanged   {climb.as_posix()}" in capsys.readouterr().err.splitlines()
        assert not (out / "missing").exists()
        assert json.loads((out / "real" / "d.json").read_text(encoding="utf-8"))["name"] == "P"


class TestWhatOneRunReads:
    """A dumped dictionary is a file a build reads whole; reading it twice is a second of it."""

    def test_a_dumped_dictionary_is_read_and_parsed_once_per_side(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """It was read to find out what kind of file it is, then read again to be validated.

        Measured on the 45 MB dump of a thousand-object project, each of those passes is
        about a third of a second, and a comparison does it for both sides.
        """
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        dump = tree / "baseline.json"
        assert main(["dump", str(tree / "project.ddd.json"), "-o", str(dump)]) == EXIT_OK

        reads: list[str] = []
        parses: list[int] = []
        reading = Path.read_bytes
        loading = json.loads

        def counted_read(self: Path) -> bytes:
            reads.append(self.name)
            return reading(self)

        def counted_parse(text: Any, *args: Any, **kwargs: Any) -> Any:
            parses.append(len(text))
            return loading(text, *args, **kwargs)

        monkeypatch.setattr(Path, "read_bytes", counted_read)
        monkeypatch.setattr(json, "loads", counted_parse)
        assert main(["compare", str(dump), str(dump)]) == EXIT_OK
        assert reads.count("baseline.json") == 2, reads  # one per side
        assert len(parses) == 2, parses

    def test_asking_for_the_version_leaves_the_project_machinery_unimported(self) -> None:
        """``ddd --version`` answers before anything is read, and a cmake configure step and
        a pre-commit hook pay for that answer once per file."""
        import subprocess
        import sys

        code = (
            "import sys\n"
            "from ddd.cli import main\n"
            "try:\n"
            "    main(['--version'])\n"
            "except SystemExit:\n"
            "    pass\n"
            "print(' '.join(sorted(sys.modules)))\n"
        )
        finished = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=True
        )
        loaded = set(finished.stdout.split())
        unwanted = {
            name
            for name in loaded
            if name.startswith(("ddd.backends", "ddd.models", "ddd.lsp", "jinja2"))
            or name in {"ddd.analysis", "ddd.compare", "ddd.ir", "ddd.loading", "ddd.plugins"}
        }
        assert not unwanted, sorted(unwanted)


class TestTheNamesTheParserIsBuiltFrom:
    """:mod:`ddd.names` is what argparse may read before a project is; these hold it in place.

    Each value there is the one definition of its name - the modules that own the behaviour
    import their spelling from it - except these two, which are a list beside an enum and a
    list beside a table, and drift is what a test is for.
    """

    def test_the_schema_kinds_are_the_kinds_that_have_a_model(self) -> None:
        from ddd.cli import schema_models

        assert sorted(schema_models()) == sorted(SCHEMA_KINDS)

    def test_the_byte_orders_are_what_the_a2l_backend_accepts(self) -> None:
        from ddd.backends import ByteOrder
        from ddd.names import BYTE_ORDERS

        assert tuple(order.value for order in ByteOrder) == BYTE_ORDERS
        assert ByteOrder(BYTE_ORDERS[0]) is ByteOrder.LITTLE  # the default the help names


class TestGui:
    """The command only hands its options to the server; tests/test_gui_server.py runs it."""

    @staticmethod
    def recorder(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
        seen: dict[str, object] = {}

        def run(project, build_directories, port, *, host, open_browser, static=None):
            seen.update(
                project=project,
                build_directories=build_directories,
                port=port,
                host=host,
                open_browser=open_browser,
            )
            return EXIT_OK

        monkeypatch.setattr("ddd.gui.server.run", run)
        return seen

    def test_the_options_reach_the_server(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The project and the build directories made absolute against the directory the
        command started in, before the server runs any plugin of the project, which may change
        the working directory."""
        (tmp_path / "build").mkdir()
        (tmp_path / "p.ddd.json").write_text("{}", encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        seen = self.recorder(monkeypatch)
        arguments = [
            "gui",
            "p.ddd.json",
            "-b",
            "build",
            "--host",
            "0.0.0.0",
            "--port",
            "8123",
            "--no-browser",
        ]
        assert main(arguments) == EXIT_OK
        assert seen == {
            "project": tmp_path / "p.ddd.json",
            "build_directories": [tmp_path / "build"],
            "port": 8123,
            "host": "0.0.0.0",
            "open_browser": False,
        }

    def test_by_default_the_system_picks_the_port_and_the_browser_is_opened(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen = self.recorder(monkeypatch)
        assert main(["gui"]) == EXIT_OK
        assert seen == {
            "project": None,
            "build_directories": [],
            "port": 0,
            "host": "127.0.0.1",
            "open_browser": True,
        }

    def test_the_highest_port_there_is_is_taken(self, monkeypatch: pytest.MonkeyPatch) -> None:
        seen = self.recorder(monkeypatch)
        assert main(["gui", "--port", "65535"]) == EXIT_OK
        assert seen["port"] == 65535

    @pytest.mark.parametrize("port", ["-1", "65536", "http", "٣"])
    def test_a_port_that_is_not_one_is_a_usage_error(
        self, port: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as exited:
            main(["gui", "--port", port])
        assert exited.value.code == EXIT_USAGE
        assert "is not a port number from 0 to 65535" in capsys.readouterr().err


FIXTURES = Path(__file__).parent / "fixtures" / "elf"
FIXTURE_ROWS = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))["rows"]
X86 = FIXTURES / "x86_64.elf"
SAMPLE_ENTRY = {
    "type": "struct",
    "name": "Sample_t",
    "members": [
        {
            "name": "low",
            "member": "bits",
            "datatype": "sint8",
            "conversion": {"kind": "identity"},
            "bits": 3,
        },
        {
            "name": "high",
            "member": "bits",
            "datatype": "sint16",
            "conversion": {"kind": "identity"},
            "bits": 5,
        },
        {
            "name": "level",
            "member": "value",
            "datatype": "uint8",
            "conversion": {"kind": "identity"},
        },
    ],
}
FRAME_ENTRY = {
    "type": "struct",
    "name": "Frame_t",
    "members": [
        {"name": "samples", "member": "value", "typename": "Sample_t", "dimensions": [3]},
        {
            "name": "grid",
            "member": "value",
            "datatype": "uint16",
            "conversion": {"kind": "identity"},
            "dimensions": [2, 3],
        },
        {
            "name": "trim",
            "member": "bits",
            "datatype": "sint8",
            "conversion": {"kind": "identity"},
            "bits": 4,
        },
    ],
}
"""An array of structures inside a structure, a two dimensional array member and signed
bitfields, as every row must describe them."""


def fixture_line(unit: str, text: str) -> int:
    """The line of a fixture unit holding ``text``: the oracle for where DWARF says a variable
    is declared."""
    lines = (FIXTURES / "src" / unit).read_text(encoding="utf-8").splitlines()
    (found,) = [number for number, line in enumerate(lines, start=1) if text in line]
    return found


def subcommands(parser: Any) -> dict[str, Any]:
    """The subcommands of a parser, by name: argparse keeps them on a private action."""
    (action,) = [a for a in parser._actions if a.__class__.__name__ == "_SubParsersAction"]
    return dict(action.choices)


def from_elf(capsys: pytest.CaptureFixture[str], *arguments: str) -> tuple[int, str, str]:
    code = main(["tool", "from-elf", *arguments])
    out, err = capsys.readouterr()
    return code, out, err


SIGNED_ENUMERATORS = {
    "SIGNED_NEG": -2,
    "SIGNED_POS": 3,
    "SIGNED_BIG": 200,
    "SIGNED_WIDE": 40000,
    "SIGNED_MIN8": -128,
    "SIGNED_MIN16": -32768,
}
"""``Signed_e`` of main.c: 40000 and -32768 make it a 32 bit enum on every row, the short-enum
rows included. gcc writes -2, -128 and -32768 as ``DW_FORM_sdata`` and 3, 200 and 40000 as the
``DW_FORM_dataN`` that holds each."""


def expected_definitions(traits: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """What a row must print for the variables of main.c every row describes: the values the
    source states, and what the row's own toolchain said its target makes of the rest."""
    identity = {"kind": "identity"}
    unsigned_enum = {1: "uint8", 4: "uint32"}[traits["sizeof_enum"]]
    state = {
        "kind": "enum",
        "name": "State_t",
        "enumerators": {"STATE_OFF": 0, "STATE_ON": 1, "STATE_FAULT": 200},
    }

    def value(
        name: str,
        kind: str,
        datatype: str,
        init: Any = None,
        *,
        dimensions: list[int] | None = None,
        conversion: dict[str, Any] = identity,
        volatile: bool = False,
    ) -> dict[str, Any]:
        definition: dict[str, Any] = {"name": name, "kind": kind, "datatype": datatype}
        if dimensions is not None:
            definition["dimensions"] = dimensions
        definition["conversion"] = conversion
        if init is not None:
            definition["init"] = init
        definition["volatile"] = volatile
        return definition

    rows = [
        value("Meas_U16", "measurement", "uint16", 0x1234),
        value("Meas_Volatile", "measurement", "uint32", 0x12345678, volatile=True),
        value("Meas_Array", "measurement", "sint16", [-2, 0x1234, 7], dimensions=[3]),
        value("Meas_Matrix", "measurement", "uint8", [[1, 2, 3], [4, 5, 6]], dimensions=[2, 3]),
        value("Meas_Fill", "measurement", "uint8", 9, dimensions=[4]),
        value("Meas_Bss", "measurement", "uint32"),
        value("Cal_Gain", "parameter", "uint16", 300),
        value("Cal_Tunable", "parameter", "uint8", 0x5A, volatile=True),
        value("Cal_Table", "value_block", "sint32", [-2, 0x12345678, 0, 1], dimensions=[4]),
        value("Cal_Declared_First", "parameter", "uint16", 0x1234),
        value(
            "Cal_Curve",
            "value_block",
            "uint16",
            [0x1234, 0x5678, 0x9ABC, 0xDEF0],
            dimensions=[4],
        ),
        value("Type_Bool", "measurement", "boolean", True),
        value("Type_Char", "measurement", "uint8" if traits["char_unsigned"] else "sint8", 65),
        value("Type_Long", "measurement", {4: "sint32", 8: "sint64"}[traits["sizeof_long"]], -2),
        value("Type_U64", "measurement", "uint64", 0x0102030405060708),
        value("Type_S64", "measurement", "sint64", -0x0102030405060708),
        value("Type_F32", "measurement", "float32", 1.5),
        value("Type_F32_Tenth", "measurement", "float32", 0.1),
        value("Type_F64", "measurement", "float64", 0.1),
        value("Enum_State", "measurement", unsigned_enum, 1, conversion=state),
        value(
            "Enum_Signed",
            "measurement",
            "sint32",
            -2,
            conversion={
                "kind": "enum",
                "name": "Signed_e",
                "enumerators": SIGNED_ENUMERATORS,
            },
        ),
        value(
            "Enum_Anonymous",
            "measurement",
            unsigned_enum,
            2,
            conversion={
                "kind": "enum",
                "name": "Enum_Anonymous_t",
                "enumerators": {"ANON_A": 1, "ANON_B": 2},
            },
        ),
        value(
            "Enum_Table", "value_block", unsigned_enum, [200, 0], dimensions=[2], conversion=state
        ),
        value("Static_Used", "measurement", "uint16", 0x0102),
        # unit_a.c and unit_b.c each define it, and the linker makes the two one variable.
        value("Common_Counter", "measurement", "uint32"),
    ]
    definitions = {definition["name"]: definition for definition in rows}
    definitions["Section_Calib"] = {
        "name": "Section_Calib",
        "kind": "parameter",
        "datatype": "uint16",
        "conversion": identity,
        "init": 0x1234,
        "section": ".calib",
        "volatile": False,
    }
    for name, dimensions in (("Struct_Inlet", None), ("Struct_Inlets", [2])):
        structured: dict[str, Any] = {"name": name, "kind": "measurement", "typename": "Inlet_t"}
        if dimensions is not None:
            structured["dimensions"] = dimensions
        structured["volatile"] = False
        definitions[name] = structured
    definitions["Struct_Config"] = {
        "name": "Struct_Config",
        "kind": "parameter",
        "typename": "Inlet_t",
        "volatile": False,
    }
    definitions["Nested_Frame"] = {
        "name": "Nested_Frame",
        "kind": "measurement",
        "typename": "Frame_t",
        "volatile": False,
    }
    return definitions


class TestToolFromElf:
    """``ddd tool from-elf`` end to end, over the committed fixture matrix."""

    @pytest.mark.parametrize("row", sorted(FIXTURE_ROWS))
    def test_every_row_prints_what_its_toolchain_says_its_variables_are(
        self, capsys: pytest.CaptureFixture[str], row: str
    ) -> None:
        expected = expected_definitions(FIXTURE_ROWS[row]["traits"])
        code, out, err = from_elf(
            capsys,
            str(FIXTURES / f"{row}.elf"),
            *expected,
            "--component",
            "Fixture",
            "--identity-conversions",
        )
        assert code == EXIT_OK, err
        document = json.loads(out)["component"]
        interface = document["interface"]
        assert {entry["definition"]["name"]: entry["definition"] for entry in interface} == expected
        assert {entry["scope"] for entry in interface} == {"output"}
        types = {entry["name"]: entry for entry in document["types"]}
        assert (types["Sample_t"], types["Frame_t"]) == (SAMPLE_ENTRY, FRAME_ENTRY)

    @pytest.mark.parametrize("row", sorted(FIXTURE_ROWS))
    def test_every_row_refuses_a_flexible_a_zero_length_and_an_anonymous_member(
        self, capsys: pytest.CaptureFixture[str], row: str
    ) -> None:
        """Section 4.4 refuses each at the member, naming its path. gcc states no line for an
        anonymous member, clang the line the anonymous structure opens on."""
        code, out, err = from_elf(
            capsys,
            str(FIXTURES / f"{row}.elf"),
            "Member_Flexible",
            "Member_Zero",
            "Member_Anonymous",
        )
        line = functools.partial(fixture_line, "main.c")
        expected = [
            f"main.c:{line('struct Flexible_s Member_Flexible;')}: error[elf-type-unsupported]: "
            f"'Member_Flexible' cannot be described: 'Flexible_s.data' is an array without a "
            f"fixed size of at least one element, which DDD cannot state",
            f"    note: main.c:{line('uint8_t data[];')}: 'Flexible_s.data' is declared here",
            f"main.c:{line('struct Zero_s Member_Zero;')}: error[elf-type-unsupported]: "
            f"'Member_Zero' cannot be described: 'Zero_s.none' is an array without a fixed size "
            f"of at least one element, which DDD cannot state",
            f"    note: main.c:{line('uint8_t none[0];')}: 'Zero_s.none' is declared here",
            f"main.c:{line('struct Anonymous_s Member_Anonymous;')}: "
            f"error[elf-type-unsupported]: 'Member_Anonymous' cannot be described: "
            f"'Anonymous_s.<anonymous>' is an anonymous member, which DDD cannot state",
        ]
        if "clang" in FIXTURE_ROWS[row]["compiler"]:
            expected.append(
                f"    note: main.c:{line('struct Anonymous_s {') + 2}: "
                f"'Anonymous_s.<anonymous>' is declared here"
            )
        assert (code, out, err.splitlines()) == (EXIT_FINDINGS, "", [*expected, "3 errors"])

    @pytest.mark.parametrize("row", sorted(FIXTURE_ROWS))
    def test_long_double_is_a_float64_only_where_the_target_makes_it_eight_bytes(
        self, capsys: pytest.CaptureFixture[str], row: str
    ) -> None:
        size = FIXTURE_ROWS[row]["traits"]["sizeof_long_double"]
        code, out, err = from_elf(
            capsys, str(FIXTURES / f"{row}.elf"), "Type_Long_Double", "--force"
        )
        if size == 8:
            assert code == EXIT_OK, err
            (entry,) = json.loads(out)
            assert (entry["definition"]["datatype"], entry["definition"]["init"]) == (
                "float64",
                1.0,
            )
        else:
            assert code == EXIT_FINDINGS
            assert f"'long double', a floating point number of {size} bytes" in err

    def test_the_component_output_carries_its_types_and_passes_ddd_check_standalone(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        code, out, err = from_elf(
            capsys,
            str(X86),
            "Struct_Inlet",
            "Struct_Anonymous",
            "Struct_Qualified",
            "Layout_*",
            "Shared_*",
            "Nested_Frame",
            "--component",
            "Fixture",
            "--identity-conversions",
        )
        assert code == EXIT_OK, err
        document = json.loads(out)["component"]
        assert [entry["name"] for entry in document["types"]] == [
            "Inlet_t_pair_t",
            "Inlet_t",
            "Struct_Anonymous_t",
            "Qualified_s",
            "Aligned_s",
            "Gapped_s",
            "Padded_s",
            "Shared_t",
            "Sample_t",
            "Frame_t",
        ]
        written = tmp_path / "fixture.ddd.json"
        written.write_text(out, encoding="utf-8")
        assert main(["check", "--standalone", str(written)]) == EXIT_OK

    def test_every_finding_about_a_variable_is_shown_at_its_line_of_the_source(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, _, err = from_elf(
            capsys,
            str(X86),
            "Type_Pointer",
            "Struct_With_Pointer",
            "Tls_Counter",
            "Static_Folded",
            "Nodebug_Counter",
            "Twin",
            "Struct_Config",
            "Layout_Gapped",
            "Section_Calib",
        )
        assert code == EXIT_FINDINGS
        lines = err.splitlines()
        main_c = "main.c"
        expected = [
            f"{main_c}:{fixture_line(main_c, 'uint8_t *Type_Pointer;')}: "
            f"error[elf-type-unsupported]: 'Type_Pointer' is a pointer, which DDD cannot state",
            f"{main_c}:{fixture_line(main_c, '} Struct_With_Pointer;')}: "
            f"error[elf-type-unsupported]: 'Struct_With_Pointer' cannot be described: "
            f"'Holder_s.ptr' is a pointer, which DDD cannot state",
            f"    note: {main_c}:{fixture_line(main_c, 'uint8_t *ptr;')}: "
            f"'Holder_s.ptr' is declared here",
            f"{main_c}:{fixture_line(main_c, '_Thread_local uint32_t Tls_Counter;')}: "
            f"error[elf-no-storage]: 'Tls_Counter' has no address in the image: it is "
            f"thread-local, with an address of its own in every thread",
            f"{main_c}:{fixture_line(main_c, 'static const uint32_t Static_Folded = 7;')}: "
            f"error[elf-no-storage]: 'Static_Folded' has no address in the image: the compiler "
            f"replaced it by its value, and gave it no storage",
            f"{where(X86).render(Path.cwd())}: error[elf-symbol-missing]: the image's debug "
            f"information holds no variable named 'Nodebug_Counter'; the symbol table holds it, "
            f"so the unit defining it was built without debug information (-g)",
            f"unit_a.c:{fixture_line('unit_a.c', 'static uint16_t Twin')}: "
            f"error[elf-symbol-ambiguous]: 'Twin' names a variable in 2 units, 'unit_a.c', "
            f"'unit_b.c': prefix it with one, as 'unit_a.c:Twin'",
            f"{main_c}:{fixture_line(main_c, 'const Inlet_t Struct_Config =')}: "
            f"warning[elf-init-dropped]: 'Struct_Config' starts with values the image holds, "
            f"which DDD does not carry: a structured object is zero-initialised, and its values "
            f"reach it from the running software or from the calibration tool",
            # Gapped_s.b is the line after its unnamed field; Padded_s has a `b : 2` of its own.
            f"{main_c}:{fixture_line(main_c, 'uint8_t : 3;') + 1}: warning[elf-bitfield-gap]: "
            f"'Gapped_s.b' starts at bit 5 although it fits at bit 2: an unnamed or zero width "
            f"bitfield leaves such a gap, which DDD cannot state, so the structure DDD generates "
            f"starts it at bit 2",
            f"{main_c}:{fixture_line(main_c, 'const uint16_t Section_Calib')}: "
            f"warning[elf-section]: 'Section_Calib' is placed in '.calib', the name of the "
            f"image's output section: DDD's section is the one the source places it in, which "
            f"the linker script may have renamed, and the project has to declare it in a "
            f"sections file, or 'ddd check' reports unknown-section",
        ]
        for line in expected:
            assert line in lines, line

    def test_an_error_writes_nothing_and_exits_1(self, capsys: pytest.CaptureFixture[str]) -> None:
        code, out, _ = from_elf(capsys, str(X86), "Cal_Gain", "Type_Pointer")
        assert (code, out) == (EXIT_FINDINGS, "")

    def test_force_writes_what_was_described_and_still_exits_1(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, _ = from_elf(capsys, str(X86), "Cal_Gain", "Type_Pointer", "--force")
        assert code == EXIT_FINDINGS
        assert [entry["definition"]["name"] for entry in json.loads(out)] == ["Cal_Gain"]

    def test_a_consumer_s_entries_state_no_storage(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, _ = from_elf(capsys, str(X86), "Section_Calib", "--scope", "input")
        assert code == EXIT_OK
        (entry,) = json.loads(out)
        assert entry["scope"] == "input"
        assert {"init", "section"}.isdisjoint(entry["definition"])

    def test_a_renamed_section_s_control_characters_are_escaped_in_the_finding(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        """A section's name comes from ``.shstrtab``, not DWARF, and reaches this finding by a
        different path than the strings that reach it from DWARF: ``.calib`` renamed in place to the
        same six bytes, ``.c\\x1b[2K``, with its ``sh_size`` shrunk so ``Section_Calib``'s own two
        bytes run past it.

        Shrinking rather than renaming alone is deliberate: DDD's own 'section' pattern
        (letters, digits, '_', '.', '$') refuses the backslash any escaped control character
        introduces, so a renamed-but-otherwise-ordinary section is rejected by that schema
        before 'elf-section' or the output's 'section' key ever see it, whichever name caused
        it. This finding is reported before a definition - and its 'section' key - exists.
        """
        import struct

        from elftools.elf.elffile import ELFFile

        data = bytearray(X86.read_bytes())
        with X86.open("rb") as stream:
            elf = ELFFile(stream)
            index = elf.get_section_index(".calib")
            calib = elf.get_section(index)
            shstrtab = elf.get_section(elf.header["e_shstrndx"])
            name_at = shstrtab["sh_offset"] + calib.header["sh_name"]
            entry = elf.header["e_shoff"] + index * elf.header["e_shentsize"]
        assert bytes(data[name_at : name_at + 6]) == b".calib"
        data[name_at : name_at + 6] = b".c\x1b[2K"
        struct.pack_into("<Q", data, entry + 32, 1)  # sh_size: too small for the uint16
        renamed = tmp_path / "renamed.elf"
        renamed.write_bytes(bytes(data))
        code, out, err = from_elf(capsys, str(renamed), "Section_Calib")
        line = fixture_line("main.c", "const uint16_t Section_Calib")
        assert (code, out, err) == (
            EXIT_FINDINGS,
            "",
            f"main.c:{line}: error[elf-init-unsupported]: 'Section_Calib' runs past the end "
            f"of section '.c\\x1b[2K', so its initial value cannot be read\n1 error\n",
        )

    def test_the_findings_go_to_stderr_as_json_and_the_declarations_stay_on_stdout(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, err = from_elf(capsys, str(X86), "Cal_Gain", "--format", "json")
        assert code == EXIT_OK
        assert json.loads(out)[0]["definition"]["name"] == "Cal_Gain"
        assert [d["check"] for d in json.loads(err)["diagnostics"]] == ["elf-not-inferred"]

    def test_output_writes_the_file_and_leaves_it_alone_when_nothing_changes(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        target = tmp_path / "gain.json"
        code, out, err = from_elf(capsys, str(X86), "Cal_Gain", "-o", str(target))
        assert (code, out) == (EXIT_OK, "")
        assert json.loads(target.read_text(encoding="utf-8"))[0]["definition"]["name"] == "Cal_Gain"
        assert err.splitlines()[-1] == f"wrote       {target.as_posix()} (created)"
        code, _, err = from_elf(capsys, str(X86), "Cal_Gain", "-o", str(target), "--format", "json")
        assert code == EXIT_OK
        assert json.loads(err)["generated"] == [{"path": target.as_posix(), "status": "unchanged"}]

    def test_a_debug_only_companion_is_refused_and_the_image_it_came_from_is_read(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        companion = FIXTURES / "x86_64.debug"
        code, out, err = from_elf(capsys, str(companion), "Cal_Gain")
        assert (code, out, err) == (
            EXIT_USAGE,
            "",
            f"ddd: '{companion.as_posix()}' is debug information without the image's contents: "
            f"its sections hold none of the program, so no initial value can be read from it; give "
            f"it the linked image it was split from\n",
        )
        code, out, _ = from_elf(capsys, str(X86), "Cal_Gain")
        assert code == EXIT_OK
        assert "init" in json.loads(out)[0]["definition"]

    def test_an_output_naming_the_image_is_refused_and_the_image_kept(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        image = tmp_path / "copy.elf"
        image.write_bytes(X86.read_bytes())
        code, _, err = from_elf(capsys, str(image), "Cal_Gain", "-o", str(image))
        assert code == EXIT_USAGE
        assert err.splitlines()[-1] == (
            f"ddd: -o would write over '{image.as_posix()}', which this run reads; give it a "
            f"file of its own"
        )
        assert image.read_bytes() == X86.read_bytes()

    def test_an_output_naming_the_image_is_refused_before_the_image_is_read(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        """Refused only when the output was written, the refusal never came where a finding
        stopped the run first: 'Missing_Name -o copy.elf' exited 1, the code of a finding."""
        image = tmp_path / "copy.elf"
        image.write_bytes(X86.read_bytes())
        code, out, err = from_elf(capsys, str(image), "Missing_Name", "-o", str(image))
        assert (code, out, err) == (
            EXIT_USAGE,
            "",
            f"ddd: -o would write over '{image.as_posix()}', which this run reads; give it a "
            f"file of its own\n",
        )
        assert image.read_bytes() == X86.read_bytes()

    def test_an_output_naming_a_directory_is_refused_before_the_image_is_read(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        code, out, err = from_elf(capsys, str(tmp_path / "missing.elf"), "Cal_Gain", "-o", ".")
        assert (code, out, err) == (
            EXIT_USAGE,
            "",
            "ddd: -o names a directory, '.'; give it a file to write\n",
        )

    def test_a_malformed_symbol_is_refused_before_the_image_is_read(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """stripped.elf is refused once read; the argument after the one that would be read
        fine is refused first, without reading the image at all."""
        code, out, err = from_elf(capsys, str(FIXTURES / "stripped.elf"), "Cal_Gain", "main.c:")
        assert (code, out, err) == (
            EXIT_USAGE,
            "",
            "ddd: 'main.c:' names no variable: give a name or a pattern after the unit\n",
        )

    def test_an_image_that_cannot_be_used_is_a_usage_error(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        stripped = FIXTURES / "stripped.elf"
        code, out, err = from_elf(capsys, str(stripped), "Cal_Gain")
        assert (code, out) == (EXIT_USAGE, "")
        assert err == (
            f"ddd: '{stripped.as_posix()}' carries no DWARF debug information: build it with -g\n"
        )

    def test_a_variable_the_linker_discarded_is_refused_rather_than_read_from_address_0(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """gc-sections.elf's text starts at 0, where GNU ld put Cal_Discarded's DWARF address:
        read from there, it once printed the first bytes of the code as its initial value."""
        code, out, err = from_elf(
            capsys, str(FIXTURES / "gc-sections.elf"), "Cal_Discarded", "Cal_Kept", "--force"
        )
        assert code == EXIT_FINDINGS
        (entry,) = json.loads(out)
        assert (entry["definition"]["name"], entry["definition"]["init"]) == (
            "Cal_Kept",
            0x55667788,
        )
        line = fixture_line("gc_sections.c", "const uint32_t Cal_Discarded")
        assert err.splitlines()[0] == (
            f"gc_sections.c:{line}: error[elf-no-storage]: 'Cal_Discarded' has no address in the "
            f"image: the linker discarded its storage"
        )

    def test_a_split_image_is_told_that_its_debug_information_is_in_dwo_files(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """split-dwarf.elf: ``-gsplit-dwarf`` leaves a skeleton of each unit in the image and the
        unit itself in a ``.dwo`` file, so the unit was built with ``-g``, and telling the reader
        to build it so sends them back to what the build already did."""
        image = FIXTURES / "split-dwarf.elf"
        code, out, err = from_elf(capsys, str(image), "Cal_Gain")
        assert (code, out) == (EXIT_FINDINGS, "")
        place, said = err.splitlines()[0].split(": ", 1)
        assert place.endswith("split-dwarf.elf")
        assert said == (
            "error[elf-symbol-missing]: the image's debug information holds no variable named "
            "'Cal_Gain'; the symbol table holds it, and the debug information of this image is in "
            "separate .dwo files (-gsplit-dwarf), which this tool does not read"
        )

    def test_a_variable_debug_level_1_leaves_without_a_type_is_told_so(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """debug-level-1.elf: ``-g1`` keeps each variable and its address and no type, which the
        reader reads as C's ``void``; the variable is not one of ``void``."""
        code, out, err = from_elf(capsys, str(FIXTURES / "debug-level-1.elf"), "Cal_Gain")
        assert (code, out) == (EXIT_FINDINGS, "")
        line = fixture_line("type_units.c", "const uint16_t Cal_Gain")
        assert err.splitlines()[0] == (
            f"type_units.c:{line}: error[elf-type-unsupported]: the image's debug information "
            f"gives 'Cal_Gain' no type, as -g1 leaves it, so DDD cannot state it"
        )

    def test_the_unit_gold_discarded_is_refused_and_the_static_a_kept_unit_holds_is_read(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """gold-gc-sections.elf: gold leaves First_Unused at the offset 8 of the section it
        discarded, where no section of the image lies and no symbol of its name sits."""
        code, out, err = from_elf(
            capsys,
            str(FIXTURES / "gold-gc-sections.elf"),
            "First_Unused",
            "Gold_Static",
            "--force",
        )
        assert code == EXIT_FINDINGS
        (entry,) = json.loads(out)
        assert (entry["definition"]["name"], entry["definition"]["init"]) == (
            "Gold_Static",
            0x01020304,
        )
        line = fixture_line("gold_unused.c", "uint32_t First_Unused")
        assert err.splitlines()[0] == (
            f"gold_unused.c:{line}: error[elf-no-storage]: the symbol table holds no object named "
            f"'First_Unused' at 0x8, where its debug information puts it, as a linker leaves a "
            f"variable of a unit it discarded and clang one of two constants of one content"
        )

    def test_a_damaged_image_is_a_usage_error_rather_than_a_traceback(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        """pyelftools answers a damaged compressed section with zlib's own error, which once
        escaped as a traceback and exit 1, the code of a finding."""
        from elftools.elf.elffile import ELFFile

        source = FIXTURES / "s390x.elf"
        data = bytearray(source.read_bytes())
        with source.open("rb") as stream:
            elf = ELFFile(stream)
            section = elf.get_section_by_name(".debug_info")
            data[section["sh_offset"] + elf.structs.Elf_Chdr.sizeof()] = 0
        damaged = tmp_path / "inflated.elf"
        damaged.write_bytes(bytes(data))
        code, out, err = from_elf(capsys, str(damaged), "Cal_Gain")
        assert (code, out, err) == (
            EXIT_USAGE,
            "",
            f"ddd: '{damaged.as_posix()}' is not an ELF image this tool can read: zlib.error: "
            f"Error -3 while decompressing data: incorrect header check\n",
        )

    @pytest.mark.parametrize("name", ["1bad", "N" * 129])
    def test_a_component_name_that_is_no_c_identifier_is_a_usage_error(
        self, capsys: pytest.CaptureFixture[str], name: str
    ) -> None:
        code, _, err = from_elf(capsys, str(X86), "Cal_Gain", "--component", name)
        assert (code, err) == (
            EXIT_USAGE,
            f"ddd: --component takes a C identifier of at most 128 characters, not '{name}'\n",
        )

    def test_a_malformed_symbol_is_a_usage_error(self, capsys: pytest.CaptureFixture[str]) -> None:
        code, _, err = from_elf(capsys, str(X86), "main.c:")
        assert (code, err) == (
            EXIT_USAGE,
            "ddd: 'main.c:' names no variable: give a name or a pattern after the unit\n",
        )

    def test_without_pyelftools_the_command_says_how_to_install_it(
        self, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An import answers from sys.modules before it looks at a parent package, so every
        elftools module an earlier test loaded is taken out too - otherwise ddd.elf imports
        again, and its classes are no longer the ones the toolbox tests instances against."""
        loaded = [name for name in sys.modules if name.partition(".")[0] == "elftools"]
        for name in loaded:
            monkeypatch.delitem(sys.modules, name)
        monkeypatch.setitem(sys.modules, "elftools", None)
        monkeypatch.delitem(sys.modules, "ddd.elf", raising=False)
        code, _, err = from_elf(capsys, str(X86), "Cal_Gain")
        assert (code, err) == (
            EXIT_USAGE,
            "ddd: reading an ELF image needs pyelftools, which is not installed: "
            "pip install 'pyelftools>=0.32,<1'\n",
        )

    def test_an_old_pyelftools_is_named_and_not_the_image(
        self, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An environment still holding pyelftools 0.31 ends a read of any image at exit 2, with the
        sentence that names the pyelftools installed and the version an image needs, and the command
        that upgrades it: the image is not the one blamed."""
        monkeypatch.setattr(elftools, "__version__", "0.31")
        code, _, err = from_elf(capsys, str(X86), "Cal_Gain")
        assert (code, err) == (
            EXIT_USAGE,
            "ddd: pyelftools 0.31 is installed, and reading an ELF image needs 0.32 or newer: "
            "pip install --upgrade 'pyelftools>=0.32'\n",
        )

    def test_a_missing_module_of_ddd_is_not_blamed_on_pyelftools(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A defect of ddd's own, reported as the unexpected failure it is, by its type and
        never as the advice to install a library that is installed."""
        monkeypatch.setitem(sys.modules, "ddd.elf", None)
        assert main(["tool", "from-elf", str(X86), "Cal_Gain"]) == EXIT_USAGE
        said = capsys.readouterr().err
        assert said.startswith("ddd: unexpected ModuleNotFoundError: ")
        assert "pip install" not in said

    def test_the_toolbox_without_a_tool_is_a_usage_error_listing_the_tools(
        self, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The error lists the tools, as 'ddd' alone lists its commands, rather than a
        placeholder naming none of them.

        PYTHON_COLORS=0 keeps this independent of the environment's own colour settings:
        Python 3.14's argparse colours its usage text, which 'can_colorize' decides from
        PYTHON_COLORS before it even looks at FORCE_COLOR. 3.13's can_colorize already reads
        both variables; it is argparse itself that does not colour its output before 3.14."""
        monkeypatch.setenv("PYTHON_COLORS", "0")
        with pytest.raises(SystemExit) as exited:
            main(["tool"])
        assert exited.value.code == EXIT_USAGE
        assert set(subcommands(subcommands(_build_parser())["tool"])) == {"from-elf"}
        assert capsys.readouterr().err.splitlines() == [
            "usage: ddd tool [-h] {from-elf} ...",
            "ddd tool: error: the following arguments are required: tool",
        ]

    def test_the_scopes_offered_are_ddd_s_scopes(self) -> None:
        from ddd.models.component import Scope

        tool = subcommands(subcommands(_build_parser())["tool"])["from-elf"]
        (scope,) = [action for action in tool._actions if action.dest == "scope"]
        assert set(scope.choices) == {member.value for member in Scope}

    def test_by_default_no_conversion_is_printed_for_what_is_not_an_enum(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, err = from_elf(capsys, str(X86), "Cal_Gain", "Enum_State")
        assert code == EXIT_OK, err
        definitions = {
            entry["definition"]["name"]: entry["definition"] for entry in json.loads(out)
        }
        assert "conversion" not in definitions["Cal_Gain"]
        assert definitions["Enum_State"]["conversion"]["kind"] == "enum"
        assert "'--identity-conversions' writes the identity, where you state it" in err

    def test_what_it_prints_by_default_is_a_schema_error_until_its_author_states_it(
        self, capsys: pytest.CaptureFixture[str], tmp_path: Path
    ) -> None:
        _, out, _ = from_elf(capsys, str(X86), "Cal_Gain", "--component", "Fixture")
        written = tmp_path / "fixture.ddd.json"
        written.write_text(out, encoding="utf-8")
        assert main(["check", "--standalone", str(written)]) == EXIT_FINDINGS
        assert "a 'datatype' comes with a 'conversion'" in capsys.readouterr().err

    def test_the_option_prints_the_identity_and_says_it_was_asked_for(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, out, err = from_elf(capsys, str(X86), "Cal_Gain", "--identity-conversions")
        assert code == EXIT_OK, err
        assert json.loads(out)[0]["definition"]["conversion"] == {"kind": "identity"}
        assert "which '--identity-conversions' writes on your word" in err

    def test_the_option_is_offered_and_says_why(self) -> None:
        tool = subcommands(subcommands(_build_parser())["tool"])["from-elf"]
        (option,) = [a for a in tool._actions if a.dest == "identity_conversions"]
        assert option.option_strings == ["--identity-conversions"]
        assert option.default is False
        assert "on your word that its raw value is its physical one" in option.help

    def test_the_diagnostics_formats_offered_are_text_and_json(self) -> None:
        """No test above asks for ``--format text`` by name: the default bypasses the choice
        check, so a ``choices`` list that quietly lost ``"text"`` - or gained a third value
        nothing else here exercises - would pass every other test in this class."""
        tool = subcommands(subcommands(_build_parser())["tool"])["from-elf"]
        (output_format,) = [action for action in tool._actions if action.dest == "format"]
        assert set(output_format.choices) == {"text", "json"}


ADDRESS_FIXTURES = Path(__file__).parent / "fixtures" / "addresses"
ADDRESS_PROJECT = ADDRESS_FIXTURES / "project" / "project.ddd.json"
ADDRESS_ROWS = json.loads((ADDRESS_FIXTURES / "manifest.json").read_text(encoding="utf-8"))["rows"]
"""Five images of one project, each beside what its own toolchain says of it: ``nm``'s address
of every variable, the compiler's ``offsetof`` of every member, and the target's byte order."""
LISTED_FIELDS = json.loads((ADDRESS_FIXTURES / "symbols.json").read_text(encoding="utf-8"))
X86_ADDRESSES = ADDRESS_FIXTURES / "x86_64.elf"

BIAS_IGNORED = ["-W", "a2l-unrepresentable=ignore"]
"""``Tuning.bias``, a signed bitfield of a parameter, gives the project a warning that a strict
build stops at. A strict run over the project, or a copy of it, is about its own finding, and
ignores this one so that it stops, or does not, at that finding alone."""

BIAS_WARNING = (
    "{}#component.interface[16].definition: warning[a2l-unrepresentable]: 'Tuning.bias' is a "
    "signed bitfield of a parameter, and a CHARACTERISTIC cannot sign-extend it, so the a2l "
    "leaves it out\n"
)
"""What a run over the fixture project says of ``Tuning.bias``, at the ``engine.ddd.json`` the
run read: its location is spelled against the working directory, as every finding's is."""


def bias_warning(project: Path = ADDRESS_PROJECT) -> str:
    """The warning of ``Tuning.bias`` as a run over ``project``, the fixtures' or a copy of it,
    prints it."""
    return BIAS_WARNING.format(where(project.parent / "engine.ddd.json").render(Path.cwd()))


def bias_among(project: Path, image: Path, findings: str) -> str:
    """The warning of ``Tuning.bias`` and ``findings``, the warnings located at ``image``, in the
    order a run prints warnings: by the location's resolved path, which is the checkout's for the
    image and the temporary directory's for a copy of the project, so that which comes first is
    the host's, the container's and the windows runner's to say."""
    blocks = [
        ((project.parent / "engine.ddd.json").resolve().as_posix(), bias_warning(project)),
        (image.resolve().as_posix(), findings),
    ]
    return "".join(text for _, text in sorted(blocks, key=lambda block: block[0]))


NO_ADDRESS_SOURCE = "/* written with no address source: every address below is 0x00000000 */"
"""The line under ``ASAP2_VERSION`` of an a2l written with nothing to read its addresses from."""


def a2l_addresses(text: str) -> dict[str, int]:
    """Every record of an a2l and the address it states, read back out of the file: a
    measurement's on its ``ECU_ADDRESS`` line, a characteristic's on its ``VALUE`` or
    ``VAL_BLK`` line.

    A record that states a ``BIT_MASK`` is left out: the manifest's ``addresses`` are the value
    members', and a bitfield's word is held to the mask oracle
    (``test_every_bitfield_record_selects_exactly_the_bits_its_compiler_set``) instead."""
    found: dict[str, int] = {}
    record: str | None = None
    address: int | None = None
    masked = False
    for line in text.splitlines():
        words = line.split()
        if words[:2] in (["/begin", "MEASUREMENT"], ["/begin", "CHARACTERISTIC"]):
            record, address, masked = words[2], None, False
        elif (
            record is not None
            and address is None
            and words[:1]
            in (
                ["ECU_ADDRESS"],
                ["VALUE"],
                ["VAL_BLK"],
            )
        ):
            address = int(words[1], 16)
        elif words[:1] == ["BIT_MASK"]:
            masked = True
        elif record is not None and words[:2] in (
            ["/end", "MEASUREMENT"],
            ["/end", "CHARACTERISTIC"],
        ):
            if address is not None and not masked:
                found[record] = address
            record = None
    return found


def a2l_record(text: str, name: str) -> str:
    """The record ``name`` of an a2l whole, from its ``/begin`` line to its ``/end`` line."""
    lines = text.splitlines(keepends=True)
    (start,) = [
        index
        for index, line in enumerate(lines)
        if line.split()[:1] == ["/begin"]
        and line.split()[1:2] in (["MEASUREMENT"], ["CHARACTERISTIC"])
        and line.split()[2:3] == [name]
    ]
    kind = lines[start].split()[1]
    indent = lines[start][: len(lines[start]) - len(lines[start].lstrip())]
    end = lines.index(f"{indent}/end {kind}\n", start)
    return "".join(lines[start : end + 1])


def edited_project(tmp_path: Path, file: str, edit: Callable[[dict[str, Any]], None]) -> Path:
    """A copy of the address fixtures' project with one of its files edited, so that it says
    something the images were not built from; ``edit`` changes the file's json in place."""
    shutil.copytree(ADDRESS_PROJECT.parent, tmp_path / "project")
    path = tmp_path / "project" / file
    described = json.loads(path.read_text(encoding="utf-8"))
    edit(described)
    path.write_text(json.dumps(described, indent=2), encoding="utf-8")
    return tmp_path / "project" / "project.ddd.json"


def with_a_window(described: dict[str, Any]) -> None:
    """``Tuning_t`` gains a member, ``window``, that the C of every image lacks."""
    (tuning,) = [entry for entry in described["types"] if entry["name"] == "Tuning_t"]
    tuning["members"].append(value_member("window", "uint16"))


def with_a_ghost(described: dict[str, Any]) -> None:
    """``Engine`` gains ``Ghost``, a measurement under a condition, which no image holds."""
    described["component"]["interface"].append(
        {
            "scope": "local",
            "condition": "defined(FEATURE_X)",
            "definition": {
                "name": "Ghost",
                "id": "gbcdefghjkmn",
                "kind": "measurement",
                "description": "A feature the build left out",
                "datatype": "uint8",
                "conversion": {"kind": "identity"},
                "volatile": False,
            },
        }
    )


def as_a_bitfield(
    type_name: str, member: str, datatype: str, bits: int
) -> Callable[[dict[str, Any]], None]:
    """An edit of the types file: ``type_name``'s value member ``member`` becomes a bitfield of
    ``bits`` bits, which the C of every image still holds as the value it was."""

    def edit(described: dict[str, Any]) -> None:
        (entry,) = [entry for entry in described["types"] if entry["name"] == type_name]
        entry["members"] = [
            bits_member(member, datatype, bits) if each["name"] == member else each
            for each in entry["members"]
        ]

    return edit


def with_a_ghost_of_status(described: dict[str, Any]) -> None:
    """``with_a_ghost``, but of ``Status_t``."""
    with_a_ghost_of("Status_t")(described)


def with_a_ghost_of(typename: str, kind: str = "measurement") -> Callable[[dict[str, Any]], None]:
    """``with_a_ghost``, but of the type ``typename``, which holds bitfields, and of ``kind``."""

    def edit(described: dict[str, Any]) -> None:
        with_a_ghost(described)
        definition = described["component"]["interface"][-1]["definition"]
        definition["kind"] = kind
        definition["typename"] = typename
        del definition["datatype"], definition["conversion"]

    return edit


class TestASignedEnumFromAnImage:
    """200 and 40000 stay 200 and 40000 in what the reader says of a signed enum, and in everything
    generated from it."""

    @pytest.mark.parametrize("row", sorted(FIXTURE_ROWS))
    def test_every_row_reads_200_and_40000_positive_and_minus_128_and_32768_negative(
        self, capsys: pytest.CaptureFixture[str], row: str
    ) -> None:
        """Over DWARF 2, 3, 4 and 5: the rows carry every version."""
        code, out, err = from_elf(capsys, str(FIXTURES / f"{row}.elf"), "Enum_Signed")
        assert code == EXIT_OK, err
        (entry,) = json.loads(out)
        assert entry["definition"]["conversion"]["enumerators"] == SIGNED_ENUMERATORS
        assert entry["definition"]["datatype"] == "sint32"

    @pytest.mark.parametrize("row", sorted(FIXTURE_ROWS))
    def test_every_row_generates_them_with_the_values_and_limits_of_the_source(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], row: str
    ) -> None:
        """What ``from-elf`` prints is a component, and ``generate all --image`` of it writes
        the header, the a2l's conversion table and the limits derived from the enumerators:
        the limits were -25536 .. 0 when 200 and 40000 read negative."""
        image = FIXTURES / f"{row}.elf"
        project = tmp_path / "project"
        project.mkdir()
        (project / "project.ddd.json").write_text(
            json.dumps({"project": {"name": "Signed", "includes": ["component.ddd.json"]}}),
            encoding="utf-8",
        )
        code, _, err = from_elf(
            capsys,
            str(image),
            "Enum_Signed",
            "--component",
            "Fixture",
            "-o",
            str(project / "component.ddd.json"),
        )
        assert code == EXIT_OK, err
        output = tmp_path / "gen"
        arguments = ["generate", "all", str(project / "project.ddd.json"), "-o", str(output)]
        assert main([*arguments, "-t", str(TEMPLATES), "--image", str(image)]) == EXIT_OK
        header = (output / "ddd_types.h").read_text(encoding="utf-8")
        for name, value in SIGNED_ENUMERATORS.items():
            assert f"    {name} = {value}" in header
        a2l = (output / "Signed.a2l").read_text(encoding="utf-8")
        for name, value in SIGNED_ENUMERATORS.items():
            assert f'      {value} "{name}"\n' in a2l
        assert "      SLONG CM_Signed_e 0 0 -32768 40000\n" in a2l
        assert "      ECU_ADDRESS 0x" in a2l
        definitions = (output / "ddd_globals.c").read_text(encoding="utf-8")
        assert "int32_t Enum_Signed = -2;" in definitions


LOAD_RELATIVE_FINDING = (
    "{}: info[image-load-relative]: the image is position independent, so the addresses the "
    "a2l states are offsets from where it loads\n"
    "    note: a project that adds its load base when it reads the a2l is right, and one that "
    "does not finds every address wrong\n"
)
"""What a run says of a position independent image: the finding, at the image, before whatever
else the run has to say of it."""
LOAD_RELATIVE_NOTE = LOAD_RELATIVE_FINDING + "1 info\n"
"""The whole of it where it is all the run says."""


BYTE_ORDER_DEFAULTED = (
    "info[byte-order-defaulted]: no --byte-order and no --image was given, so the a2l states "
    "MSB_LAST, little endian, as a default; a big endian target needs --byte-order big (the "
    "BYTE_ORDER of ddd_generate in cmake), and an image states its own\n"
)


class TestADefaultedByteOrder:
    """No ``--byte-order`` and no ``--image``: the byte order is not a choice, and is said so."""

    def arguments(self, tmp_path: Path, *more: str) -> list[str]:
        return ["generate", "a2l", str(ADDRESS_PROJECT), "-o", str(tmp_path / "gen"), *more]

    def test_the_default_is_reported_at_info_and_stops_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        assert main(self.arguments(tmp_path, "--strict", *BIAS_IGNORED)) == EXIT_OK
        err = capsys.readouterr().err
        assert BYTE_ORDER_DEFAULTED in err
        assert "      BYTE_ORDER MSB_LAST\n" in a2l.read_text(encoding="utf-8")

    def test_a_stated_byte_order_is_not_a_default(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(self.arguments(tmp_path, "--byte-order", "little")) == EXIT_OK
        assert "byte-order-defaulted" not in capsys.readouterr().err

    def test_an_image_states_it(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        image = ADDRESS_FIXTURES / "armv7m.elf"
        assert main(self.arguments(tmp_path, "--image", str(image))) == EXIT_OK
        assert "byte-order-defaulted" not in capsys.readouterr().err

    def test_a_run_writing_no_a2l_has_no_byte_order_to_default(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = ["generate", "c", str(ADDRESS_PROJECT), "-o", str(tmp_path / "gen")]
        assert main([*arguments, "-t", str(TEMPLATES)]) == EXIT_OK
        assert "byte-order-defaulted" not in capsys.readouterr().err

    def test_it_can_be_silenced_like_any_info(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(self.arguments(tmp_path, "-W", "byte-order-defaulted=ignore")) == EXIT_OK
        assert "byte-order-defaulted" not in capsys.readouterr().err


class TestGenerateFromAnImage:
    """``ddd generate a2l --image``: every address the a2l carries, out of the linked image."""

    def test_a_position_independent_image_is_read_and_its_addresses_said_to_be_offsets(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``ET_DYN``: the link-time addresses of a static pie are offsets from where it loads.
        The a2l carries them as they are: a project that adds its load base reads them right, and
        the run says so at info, so that a strict build does not stop at it."""
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        arguments = [*self.arguments(tmp_path), "--image", str(X86_ADDRESSES), "--strict"]
        assert main([*arguments, *BIAS_IGNORED]) == EXIT_OK
        shown = where(X86_ADDRESSES).render(Path.cwd())
        assert capsys.readouterr().err == (
            LOAD_RELATIVE_NOTE.format(shown) + f"wrote       {a2l.as_posix()} (created)\n"
        )
        assert a2l_addresses(a2l.read_text(encoding="utf-8")) == ADDRESS_ROWS["x86_64"]["addresses"]

    def test_a_fixed_address_image_is_not_noted(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        image = ADDRESS_FIXTURES / "armv7m.elf"
        assert main([*self.arguments(tmp_path), "--image", str(image)]) == EXIT_OK
        assert "image-load-relative" not in capsys.readouterr().err

    def test_an_address_map_naming_a_pie_is_not_noted(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Only an image states its type; a map is what the author wrote."""
        addresses = tmp_path / "addresses.json"
        addresses.write_text("{}", encoding="utf-8")
        assert main([*self.arguments(tmp_path), "--address-map", str(addresses)]) == EXIT_OK
        assert "image-load-relative" not in capsys.readouterr().err

    def test_a_map_that_cannot_be_read_is_a_usage_error_naming_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A map nested deeper than the reader takes was a traceback with the findings exit."""
        addresses = tmp_path / "addresses.json"
        addresses.write_text("[" * 200_000, encoding="utf-8")
        assert main([*self.arguments(tmp_path), "--address-map", str(addresses)]) == EXIT_USAGE
        assert capsys.readouterr().err == (
            bias_warning()
            + "1 warning\n"
            + f"ddd: the address map '{addresses.as_posix()}' is not valid json: it is nested "
            f"more deeply than this tool reads\n"
        )

    def arguments(self, tmp_path: Path, project: Path = ADDRESS_PROJECT) -> list[str]:
        return ["generate", "a2l", str(project), "-o", str(tmp_path / "gen")]

    @pytest.mark.parametrize("row", sorted(ADDRESS_ROWS))
    def test_every_row_writes_the_addresses_and_the_byte_order_of_its_image(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], row: str
    ) -> None:
        """Every object and member at the address ``nm`` and the compiler's own ``offsetof`` give it
        - the value members after bitfields included - and the byte order the image states: two of
        the rows are big endian, and ``i686`` lays the project out unlike the other four. Every
        bitfield the a2l carries has its record, stating a ``BIT_MASK``."""
        expected = ADDRESS_ROWS[row]
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        image = ADDRESS_FIXTURES / f"{row}.elf"
        assert main([*self.arguments(tmp_path), "--image", str(image)]) == EXIT_OK
        noted = (
            LOAD_RELATIVE_FINDING.format(where(image).render(Path.cwd())) + "1 warning, 1 info\n"
            if row == "x86_64"
            else "1 warning\n"
        )
        assert capsys.readouterr().err == (
            f"{bias_warning()}{noted}wrote       {a2l.as_posix()} (created)\n"
        )
        text = a2l.read_text(encoding="utf-8")
        assert a2l_addresses(text) == expected["addresses"]
        assert [
            path
            for path in LISTED_FIELDS["carried_bitfields"]
            if "BIT_MASK" not in a2l_record(text, path)
        ] == []
        order = {"little": "MSB_LAST", "big": "MSB_FIRST"}[expected["byte_order"]]
        assert f"      BYTE_ORDER {order}\n" in text

    @pytest.mark.parametrize("row", sorted(ADDRESS_ROWS))
    def test_every_bitfield_record_selects_exactly_the_bits_its_compiler_set(
        self, tmp_path: Path, row: str
    ) -> None:
        """The compiler's own constant for each bitfield is its variable with the field set to
        all ones, read back out of the image. The record's word is where those bits lie, and its
        mask is those bits, in the row's byte order."""
        expected = ADDRESS_ROWS[row]
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        image = ADDRESS_FIXTURES / f"{row}.elf"
        assert main([*self.arguments(tmp_path), "--image", str(image)]) == EXIT_OK
        text = a2l.read_text(encoding="utf-8")
        sizes = {
            "UBYTE": 1,
            "SBYTE": 1,
            "UWORD": 2,
            "SWORD": 2,
            "ULONG": 4,
            "SLONG": 4,
            "A_UINT64": 8,
            "A_INT64": 8,
        }
        for path in LISTED_FIELDS["carried_bitfields"]:
            record = a2l_record(text, path)
            lines = [line.split() for line in record.splitlines()]
            variable = expected["bitfields"][path]["variable"]
            ones = bytes.fromhex(expected["bitfields"][path]["ones"])
            if lines[0][1] == "MEASUREMENT":
                (datatype,) = [words[0] for words in lines if words[:1] and words[0] in sizes]
                (address,) = [int(words[1], 16) for words in lines if words[:1] == ["ECU_ADDRESS"]]
            else:
                (first,) = [words for words in lines if words[:1] in (["VALUE"], ["VAL_BLK"])]
                datatype = first[2].removeprefix("RL_VALUES_")
                address = int(first[1], 16)
            (link,) = [words for words in lines if words[:1] == ["SYMBOL_LINK"]]
            (mask,) = [int(words[1], 16) for words in lines if words[:1] == ["BIT_MASK"]]
            size, offset = sizes[datatype], int(link[2])
            assert link[1] == f'"{root_of(path)}"', path
            assert address == variable + offset, path
            assert ones[:offset] == bytes(offset), path
            assert ones[offset + size :] == bytes(len(ones) - offset - size), path
            assert int.from_bytes(ones[offset : offset + size], expected["byte_order"]) == mask, (
                path
            )
            operation = [words for words in lines if words[:1] == ["RIGHT_SHIFT"]]
            signed = LISTED_FIELDS["bitfields"][path]["signed"]
            if signed and lines[0][1] == "MEASUREMENT":
                assert operation == [["RIGHT_SHIFT", str((mask & -mask).bit_length() - 1)]], path
                assert ["SIGN_EXTEND"] in lines, path
            else:
                assert operation == [] and ["SIGN_EXTEND"] not in lines, path
        left_out = [
            line
            for line in text.splitlines()
            if line.split()[:1] == ["/begin"] and line.split()[2:3] == ["Tuning.bias"]
        ]
        assert left_out == []

    @pytest.mark.parametrize("row", sorted(ADDRESS_ROWS))
    def test_a_mask_past_32_bits_is_written_whole(self, tmp_path: Path, row: str) -> None:
        """A forty bit field and a seven bit one, in an eight byte word: the mask is the whole
        word's, sixteen hex digits, where it lies in the row's byte order."""
        order = ADDRESS_ROWS[row]["byte_order"]
        image = ADDRESS_FIXTURES / f"{row}.elf"
        assert main([*self.arguments(tmp_path), "--image", str(image)]) == EXIT_OK
        text = (tmp_path / "gen" / "AddressFixture.a2l").read_text(encoding="utf-8")
        big = {"little": "0x000000FFFFFFFFFF", "big": "0xFFFFFFFFFF000000"}[order]
        assert f"      BIT_MASK {big}\n" in a2l_record(text, "Mixed.big")
        if row in ("x86_64", "armv7m"):
            assert "      BIT_MASK 0x00007F0000000000\n" in a2l_record(text, "Mixed.small")

    @pytest.mark.parametrize(
        ("row", "wide"), [("i686", 4), ("x86_64", 8), ("armv7m", 8), ("powerpc", 8)]
    )
    def test_the_alignments_are_the_images_machines_where_it_has_a_table_for_it(
        self, tmp_path: Path, row: str, wide: int
    ) -> None:
        """A 64 bit scalar is aligned to 4 on i386, where the file states 4, not 8, for a record
        the image places at an address 4 modulo 8."""
        image = ADDRESS_FIXTURES / f"{row}.elf"
        assert main([*self.arguments(tmp_path), "--image", str(image)]) == EXIT_OK
        text = (tmp_path / "gen" / "AddressFixture.a2l").read_text(encoding="utf-8")
        assert (
            "      ALIGNMENT_BYTE 1\n      ALIGNMENT_WORD 2\n      ALIGNMENT_LONG 4\n"
            f"      ALIGNMENT_INT64 {wide}\n      ALIGNMENT_FLOAT32_IEEE 4\n"
            f"      ALIGNMENT_FLOAT64_IEEE {wide}\n"
        ) in text

    def test_an_image_of_a_machine_without_a_table_keeps_the_fixed_alignments(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("ddd.toolbox.mapping.alignment_cap", lambda machine, flags: None)
        image = ADDRESS_FIXTURES / "i686.elf"
        assert main([*self.arguments(tmp_path), "--image", str(image)]) == EXIT_OK
        text = (tmp_path / "gen" / "AddressFixture.a2l").read_text(encoding="utf-8")
        assert "ALIGNMENT_INT64 8\n" in text
        assert "ALIGNMENT_FLOAT64_IEEE 8\n" in text

    def test_a_run_without_an_image_states_the_fixed_alignments(self, tmp_path: Path) -> None:
        assert main([*self.arguments(tmp_path), "--byte-order", "little"]) == EXIT_OK
        text = (tmp_path / "gen" / "AddressFixture.a2l").read_text(encoding="utf-8")
        assert "ALIGNMENT_INT64 8\n" in text
        assert "ALIGNMENT_FLOAT64_IEEE 8\n" in text

    def test_generate_all_reads_the_image_as_generate_a2l_does(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        output = tmp_path / "gen"
        arguments = [
            "generate",
            "all",
            str(ADDRESS_PROJECT),
            "-o",
            str(output),
            "-t",
            str(TEMPLATES),
        ]
        assert main([*arguments, "--image", str(ADDRESS_FIXTURES / "powerpc.elf")]) == EXIT_OK
        text = (output / "AddressFixture.a2l").read_text(encoding="utf-8")
        assert a2l_addresses(text) == ADDRESS_ROWS["powerpc"]["addresses"]
        assert (output / "ddd_globals.c").is_file()

    def test_a_byte_order_the_image_agrees_with_is_accepted(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        image = ADDRESS_FIXTURES / "powerpc.elf"
        arguments = [*self.arguments(tmp_path), "--image", str(image), "--byte-order", "big"]
        assert main(arguments) == EXIT_OK
        text = (tmp_path / "gen" / "AddressFixture.a2l").read_text(encoding="utf-8")
        assert "      BYTE_ORDER MSB_FIRST\n" in text

    @pytest.mark.parametrize("row", sorted(ADDRESS_ROWS))
    def test_a_byte_order_the_image_contradicts_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], row: str
    ) -> None:
        """The image states the target's byte order, so an option saying the other one is a mistake
        about the target, refused rather than obeyed into an a2l whose every value a calibration
        tool would read byte-swapped."""
        stated = ADDRESS_ROWS[row]["byte_order"]
        other = {"little": "big", "big": "little"}[stated]
        image = ADDRESS_FIXTURES / f"{row}.elf"
        arguments = [*self.arguments(tmp_path), "--image", str(image), "--byte-order", other]
        assert main(arguments) == EXIT_USAGE
        assert capsys.readouterr().err == (
            bias_warning()
            + "1 warning\n"
            + f"ddd: --byte-order {other} contradicts '{image.as_posix()}', which is {stated} "
            f"endian\n"
        )
        assert not (tmp_path / "gen").exists()

    def test_an_image_beside_an_address_map_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        addresses = tmp_path / "addresses.json"
        addresses.write_text("{}", encoding="utf-8")
        arguments = [*self.arguments(tmp_path), "--image", str(X86_ADDRESSES)]
        assert main([*arguments, "--address-map", str(addresses)]) == EXIT_USAGE
        assert capsys.readouterr().err == (
            "ddd: --image and --address-map are two sources of the a2l's addresses; give one of "
            "them\n"
        )
        assert not (tmp_path / "gen").exists()

    def test_an_image_given_to_a_run_without_the_a2l_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """As the map is: a run that never writes the a2l has no use for its addresses."""
        output = tmp_path / "gen"
        arguments = [
            "generate",
            "all",
            str(ADDRESS_PROJECT),
            "-o",
            str(output),
            "-t",
            str(TEMPLATES),
        ]
        assert main([*arguments, "--without", "a2l", "--image", str(X86_ADDRESSES)]) == EXIT_USAGE
        assert capsys.readouterr().err == (
            "ddd: --image belongs to the a2l artefact, left out by --without\n"
        )

    def test_an_address_map_given_to_a_run_without_the_a2l_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Refused before anything is read, so that only a run writing the a2l reads a map."""
        addresses = tmp_path / "addresses.json"
        addresses.write_text("{}", encoding="utf-8")
        arguments = ["generate", "all", str(ADDRESS_PROJECT), "-o", str(tmp_path / "gen")]
        arguments += ["-t", str(TEMPLATES), "--without", "a2l", "--address-map", str(addresses)]
        assert main(arguments) == EXIT_USAGE
        assert capsys.readouterr().err == (
            "ddd: --address-map belongs to the a2l artefact, left out by --without\n"
        )

    @pytest.mark.parametrize(
        ("image", "said"),
        [
            (
                FIXTURES / "stripped.elf",
                "'{}' carries no DWARF debug information: build it with -g",
            ),
            (ADDRESS_FIXTURES / "missing.elf", "cannot read '{}': No such file or directory"),
        ],
    )
    def test_an_image_the_reader_refuses_is_a_usage_error_in_its_words(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], image: Path, said: str
    ) -> None:
        assert main([*self.arguments(tmp_path), "--image", str(image)]) == EXIT_USAGE
        assert capsys.readouterr().err == (
            bias_warning() + f"1 warning\nddd: {said.format(image.as_posix())}\n"
        )
        assert not (tmp_path / "gen").exists()

    def test_without_pyelftools_an_image_is_refused_saying_how_to_install_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """In the words ``ddd tool from-elf`` uses, through the same import. Every elftools
        module an earlier test loaded is taken out, as that command's test explains."""
        loaded = [name for name in sys.modules if name.partition(".")[0] == "elftools"]
        for name in loaded:
            monkeypatch.delitem(sys.modules, name)
        monkeypatch.setitem(sys.modules, "elftools", None)
        monkeypatch.delitem(sys.modules, "ddd.elf", raising=False)
        assert main([*self.arguments(tmp_path), "--image", str(X86_ADDRESSES)]) == EXIT_USAGE
        assert capsys.readouterr().err == (
            bias_warning() + "1 warning\n"
            "ddd: reading an ELF image needs pyelftools, which is not installed: "
            "pip install 'pyelftools>=0.32,<1'\n"
        )

    @pytest.mark.parametrize("typed", ["absolute", "relative"])
    @pytest.mark.parametrize(
        ("variable", "named", "word"),
        [
            pytest.param("Speed", "Speed", 0, id="a value"),
            pytest.param("Tuning", "Tuning.enable", 6, id="a variable of bitfields alone"),
        ],
    )
    def test_a_carried_address_beyond_32_bits_is_refused_naming_the_symbol_and_the_image(
        self,
        tmp_path: Path,
        typed: str,
        variable: str,
        named: str,
        word: int,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """A 64 bit target may place its data above 4 GB, where no ``ECU_ADDRESS`` reaches.
        ``variable`` is moved there in a copy of the x86_64 image, at the value of its symbol: its
        DWARF locates it with an expression of nine bytes, ``DW_OP_addr`` (3) and the address,
        which the copy rewrites. An image is placed where its symbol table and its sections agree
        with the DWARF, so the copy moves the symbol too, and its section grows to hold both
        addresses; a section the file holds the contents of is made one it does not, so that its
        grown size does not run past the end of the file. The image is named as it was typed,
        relative where it was.

        A bitfield's word is weighed as a value's address is, and refused naming the bitfield:
        ``Tuning`` holds values, which are placed first and would be refused first, so its run is
        over a copy of the project whose ``Tuning_t`` keeps two of its three bitfields, ``enable``
        and ``retries``, and drops ``bias``, which would be warned of. The image still holds the
        values, which the description then never asks about. The word of ``enable``
        is six bytes in, after ``gain`` and ``shift``."""
        from elftools.elf.elffile import ELFFile
        from elftools.elf.sections import SymbolTableSection

        def bitfields_alone(described: dict[str, Any]) -> None:
            (tuning,) = [entry for entry in described["types"] if entry["name"] == "Tuning_t"]
            tuning["members"] = [
                member for member in tuning["members"] if member["name"] in ("enable", "retries")
            ]

        project = (
            ADDRESS_PROJECT
            if variable == "Speed"
            else edited_project(tmp_path, "types.ddd.json", bitfields_alone)
        )
        with X86_ADDRESSES.open("rb") as stream:
            elf = ELFFile(stream)
            symbols = elf.get_section_by_name(".symtab")
            assert isinstance(symbols, SymbolTableSection)
            (index,) = [i for i, sym in enumerate(symbols.iter_symbols()) if sym.name == variable]
            address = symbols.get_symbol(index)["st_value"]
            value_at = symbols["sh_offset"] + index * symbols["sh_entsize"] + 8
            (holder,) = [
                s
                for s in elf.iter_sections()
                if s["sh_addr"] <= address < s["sh_addr"] + s["sh_size"] and s["sh_addr"]
            ]
            header_at = elf["e_shoff"] + elf.get_section_index(holder.name) * elf["e_shentsize"]
        moved = address + 0x1_0000_0000
        data = bytearray(X86_ADDRESSES.read_bytes())
        located = bytes([9, 3]) + address.to_bytes(8, "little")
        assert data.count(located) == 1, f"the x86_64 image no longer locates {variable} this way"
        data = bytearray(bytes(data).replace(located, bytes([9, 3]) + moved.to_bytes(8, "little")))
        data[value_at : value_at + 8] = moved.to_bytes(8, "little")
        size_at = header_at + 32
        data[size_at : size_at + 8] = (0x1_0000_0000 + holder["sh_size"]).to_bytes(8, "little")
        if holder["sh_type"] == "SHT_PROGBITS":
            # ``Tuning`` is a constant, in a section the file holds, whose grown size would run
            # past the end of it: the copy keeps no contents for it, as ``.bss`` keeps none.
            data[header_at + 4 : header_at + 8] = (8).to_bytes(4, "little")
        image = tmp_path / "above.elf"
        image.write_bytes(bytes(data))
        shown = image.as_posix()
        if typed == "relative":
            monkeypatch.chdir(tmp_path)
            shown = image.name
        assert main([*self.arguments(tmp_path, project), "--image", shown]) == EXIT_USAGE
        findings = LOAD_RELATIVE_NOTE.format(shown)
        if variable == "Speed":
            findings = (
                bias_warning(project) + LOAD_RELATIVE_FINDING.format(shown) + "1 warning, 1 info\n"
            )
        assert capsys.readouterr().err == findings + (
            f"ddd: {shown}: address of '{named}' is {moved + word}, outside the range "
            f"0 .. 0xFFFFFFFF that an a2l address can hold\n"
        )

    def test_a_member_the_image_lacks_reaches_the_a2l_at_0_and_the_finding_says_why(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A description edited after the image was built: the declarations name a member its
        C did not have. The finding is located at the image, resolved as every location is -
        named relative to the working directory here - and its note is the reason."""
        project = edited_project(tmp_path, "types.ddd.json", with_a_window)
        monkeypatch.chdir(ADDRESS_FIXTURES)
        arguments = [*self.arguments(tmp_path, project), "--image", "x86_64.elf"]
        assert main([*arguments, "--format", "json"]) == EXIT_OK
        found = json.loads(capsys.readouterr().out)["diagnostics"]
        locations = {
            "address-missing": X86_ADDRESSES.resolve().as_posix(),
            "a2l-unrepresentable": (project.parent / "engine.ddd.json").resolve().as_posix(),
        }
        assert [entry["check"] for entry in found] == [
            *sorted(locations, key=locations.__getitem__),
            "image-load-relative",
        ]
        assert [entry for entry in found if entry["check"] == "address-missing"] == [
            {
                "check": "address-missing",
                "severity": "warning",
                "message": (
                    "the image has no address for 'Tuning.window'; it reaches the a2l at address 0"
                ),
                "location": {
                    "path": X86_ADDRESSES.resolve().as_posix(),
                    "pointer": None,
                    "line": None,
                    "column": None,
                },
                "notes": [
                    {
                        "message": "'Tuning' has no member named 'window' in the image",
                        "location": None,
                    }
                ],
            }
        ]
        text = (tmp_path / "gen" / "AddressFixture.a2l").read_text(encoding="utf-8")
        assert a2l_addresses(text) == {**ADDRESS_ROWS["x86_64"]["addresses"], "Tuning.window": 0}

    def test_a_symbol_the_image_cannot_place_fails_a_strict_run_which_writes_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        project = edited_project(tmp_path, "types.ddd.json", with_a_window)
        arguments = [*self.arguments(tmp_path, project), "--image", str(X86_ADDRESSES)]
        assert main([*arguments, "--strict", *BIAS_IGNORED]) == EXIT_FINDINGS
        shown = where(X86_ADDRESSES).render(Path.cwd())
        assert capsys.readouterr().err == (
            f"{shown}: error[address-missing]: the image has no address for 'Tuning.window'; "
            f"it reaches the a2l at address 0\n"
            f"    note: 'Tuning' has no member named 'window' in the image\n"
            + LOAD_RELATIVE_FINDING.format(shown)
            + "1 error, 1 info\n"
        )
        assert not (tmp_path / "gen").exists()

    def test_a_conditional_variable_the_image_lacks_is_left_out_and_said_at_info(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The image holds no ``Ghost``, which is guarded by a condition: a feature compiled
        out, so the a2l has no record of it, and a strict run does not stop at it."""
        project = edited_project(tmp_path, "engine.ddd.json", with_a_ghost)
        arguments = [*self.arguments(tmp_path, project), "--image", str(X86_ADDRESSES)]
        assert main([*arguments, "--strict", *BIAS_IGNORED]) == EXIT_OK
        shown = where(X86_ADDRESSES).render(Path.cwd())
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        assert capsys.readouterr().err == (
            LOAD_RELATIVE_FINDING.format(shown)
            + f"{shown}: info[condition-left-out]: the image has no address for 'Ghost', which "
            f"is only present in the build when 'defined(FEATURE_X)'; it is left out of the "
            f"a2l\n"
            f"    note: the image's debug information holds no variable named 'Ghost'\n"
            f"2 infos\n"
            f"wrote       {a2l.as_posix()} (created)\n"
        )
        text = a2l.read_text(encoding="utf-8")
        assert "Ghost" not in text
        assert a2l_addresses(text) == ADDRESS_ROWS["x86_64"]["addresses"]

    def test_the_objects_left_out_are_said_once_per_condition_in_the_plural_for_several(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The condition is named as the first of them spells it: another that differs from it in
        its spaces alone is the same one."""

        def several(described: dict[str, Any]) -> None:
            for name, ident, condition in (
                ("Ghost", "gbcdefghjkmn", "defined(FEATURE_X)"),
                ("Wraith", "wbcdefghjkmn", "defined(FEATURE_Y)"),
                ("Shade", "sbcdefghjkmn", "defined( FEATURE_X )"),
            ):
                with_a_ghost(described)
                entry = described["component"]["interface"][-1]
                entry["condition"] = condition
                entry["definition"]["name"] = name
                entry["definition"]["id"] = ident

        project = edited_project(tmp_path, "engine.ddd.json", several)
        arguments = [*self.arguments(tmp_path, project), "--image", str(X86_ADDRESSES)]
        assert main(arguments) == EXIT_OK
        captured = capsys.readouterr().err
        assert (
            "info[condition-left-out]: the image has no address for 'Ghost', 'Shade', which "
            "are only present in the build when 'defined(FEATURE_X)'; they are left out of "
            "the a2l\n"
        ) in captured
        assert (
            "info[condition-left-out]: the image has no address for 'Wraith', which is only "
            "present in the build when 'defined(FEATURE_Y)'; it is left out of the a2l\n"
        ) in captured
        assert "3 infos" in captured
        text = (tmp_path / "gen" / "AddressFixture.a2l").read_text(encoding="utf-8")
        assert [name for name in ("Ghost", "Wraith", "Shade") if name in text] == []

    def test_a_conditional_member_the_c_lacks_is_a_hole_and_stops_strict(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The image defines ``Tuning``; it is a declaration that names a member its C does not
        have, which is no feature that is off, and the other members are placed."""
        project = edited_project(tmp_path, "types.ddd.json", with_a_window)
        engine = project.parent / "engine.ddd.json"
        described = json.loads(engine.read_text(encoding="utf-8"))
        (tuning,) = [
            entry
            for entry in described["component"]["interface"]
            if entry["definition"]["name"] == "Tuning"
        ]
        tuning["condition"] = "defined(FEATURE_T)"
        engine.write_text(json.dumps(described, indent=2), encoding="utf-8")
        arguments = [*self.arguments(tmp_path, project), "--image", str(X86_ADDRESSES)]
        assert main([*arguments, "--strict", *BIAS_IGNORED]) == EXIT_FINDINGS
        captured = capsys.readouterr().err
        assert "error[address-missing]: the image has no address for 'Tuning.window'" in captured
        assert "condition-left-out" not in captured
        assert main(arguments) == EXIT_OK
        text = (tmp_path / "gen" / "AddressFixture.a2l").read_text(encoding="utf-8")
        assert (
            a2l_addresses(text)["Tuning.gain"] == ADDRESS_ROWS["x86_64"]["addresses"]["Tuning.gain"]
        )

    def test_a_conditional_variable_the_image_holds_only_as_a_static_stops_strict(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tmp_path / "tree",
            {
                "project.ddd.json": project("Device", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "Static_Used", "uint16", condition="defined(F)")
                ),
            },
        )
        arguments = [
            "generate",
            "a2l",
            str(tmp_path / "tree" / "project.ddd.json"),
            "-o",
            str(tmp_path / "gen"),
            "--image",
            str(FIXTURES / "x86_64.elf"),
            "--strict",
            "-W",
            "missing-id=ignore",
        ]
        assert main(arguments) == EXIT_FINDINGS
        captured = capsys.readouterr().err
        assert "error[address-missing]: the image has no address for 'Static_Used'" in captured
        assert "the image holds 'Static_Used' only as a static" in captured
        assert "condition-left-out" not in captured
        assert not (tmp_path / "gen").exists()

    def test_an_unconditional_variable_the_image_lacks_beside_one_left_out_still_fails_strict(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        def both(described: dict[str, Any]) -> None:
            with_a_ghost(described)
            entry = {**described["component"]["interface"][-1]}
            entry = json.loads(json.dumps(entry))
            del entry["condition"]
            entry["definition"]["name"] = "Phantom"
            entry["definition"]["id"] = "pbcdefghjkmn"
            described["component"]["interface"].append(entry)

        project = edited_project(tmp_path, "engine.ddd.json", both)
        arguments = [*self.arguments(tmp_path, project), "--image", str(X86_ADDRESSES)]
        assert main([*arguments, "--strict", *BIAS_IGNORED]) == EXIT_FINDINGS
        captured = capsys.readouterr().err
        assert (
            "error[address-missing]: the image has no address for 'Phantom'; it reaches" in captured
        )
        assert "info[condition-left-out]: the image has no address for 'Ghost'" in captured
        assert not (tmp_path / "gen").exists()

    def test_the_notes_are_the_reasons_of_the_symbols_named_each_said_once(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """An image of the project before two renames, ``Cells`` to ``Bells`` and ``Speed`` to
        ``Spool``: seven symbols it cannot place. The finding names five, the members of
        ``Bells`` sharing one reason, and counts the rest, as it counts a map's: an image whose
        definition file was compiled without ``-g`` misses every symbol of the project, and the
        finding has to stay short. ``Spool``'s reason is not among the notes. The six bitfields of
        ``Bells`` are a finding of their own, which ends as a bitfield's does: left out."""

        def renamed(described: dict[str, Any]) -> None:
            for entry in described["component"]["interface"]:
                name = entry["definition"]["name"]
                entry["definition"]["name"] = {"Cells": "Bells", "Speed": "Spool"}.get(name, name)

        project = edited_project(tmp_path, "engine.ddd.json", renamed)
        arguments = [*self.arguments(tmp_path, project), "--image", str(X86_ADDRESSES)]
        assert main(arguments) == EXIT_OK
        shown = where(X86_ADDRESSES).render(Path.cwd())
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        missing = (
            f"{shown}: warning[address-missing]: the image has no address for 'Bells[0].raw', "
            f"'Bells[0].v', 'Bells[1].raw', 'Bells[1].v', 'Bells[2].raw' and 2 others; they "
            f"reach the a2l at address 0\n"
            f"    note: the image's debug information holds no variable named 'Bells'\n"
            f"{shown}: warning[address-missing]: the image has no address for 'Bells[0].bias', "
            f"'Bells[0].valid', 'Bells[1].bias', 'Bells[1].valid', 'Bells[2].bias' and 1 other; "
            f"they are left out of the a2l\n"
            f"    note: the image's debug information holds no variable named 'Bells'\n"
        )
        assert capsys.readouterr().err == (
            bias_among(project, X86_ADDRESSES, missing)
            + LOAD_RELATIVE_FINDING.format(shown)
            + "3 warnings, 1 info\n"
            f"wrote       {a2l.as_posix()} (created)\n"
        )

    def test_status_trim_is_the_record_the_design_shows(self, tmp_path: Path) -> None:
        """``Status.trim``, a signed field of four bits: the x86_64 image holds it at bits 1 to 4
        of the variable's first byte, so its mask is 0x1E and its right shift 1. Its word is the
        variable's address, which is ``Status.level``'s less its offset."""
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        assert main([*self.arguments(tmp_path), "--image", str(X86_ADDRESSES)]) == EXIT_OK
        row = ADDRESS_ROWS["x86_64"]
        word = row["addresses"]["Status.level"] - row["offsets"]["Status.level"]
        assert a2l_record(a2l.read_text(encoding="utf-8"), "Status.trim") == (
            '    /begin MEASUREMENT Status.trim "Four signed bits after it"\n'
            "      SBYTE NO_COMPU_METHOD 0 0 -8 7\n"
            f"      ECU_ADDRESS 0x{word:08X}\n"
            '      SYMBOL_LINK "Status" 0\n'
            "      BIT_MASK 0x1E\n"
            "      /begin BIT_OPERATION\n"
            "        RIGHT_SHIFT 1\n"
            "        SIGN_EXTEND\n"
            "      /end BIT_OPERATION\n"
            "    /end MEASUREMENT\n"
        )

    @pytest.mark.parametrize("row", ["powerpc", "aarch64_be"])
    def test_a_signed_bitfield_of_a_big_endian_row_is_shifted_by_3(
        self, tmp_path: Path, row: str
    ) -> None:
        """The same field, bits 3 to 6 of its byte, whichever the byte order: a mask is of the bits
        of the word, and the shift that brings them down is the same."""
        image = ADDRESS_FIXTURES / f"{row}.elf"
        assert main([*self.arguments(tmp_path), "--image", str(image)]) == EXIT_OK
        text = (tmp_path / "gen" / "AddressFixture.a2l").read_text(encoding="utf-8")
        record = a2l_record(text, "Status.trim")
        assert "      BIT_MASK 0x78\n" in record
        assert "        RIGHT_SHIFT 3\n" in record

    def test_a_bitfield_the_image_holds_as_a_value_member_is_left_out_and_said_missing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The description states ``Status.level`` as a bitfield of four bits, where the C the
        image was built from holds a byte. Written at address 0 without its mask the record
        would claim a whole word, so it is left out, and the finding says so."""
        project = edited_project(
            tmp_path, "types.ddd.json", as_a_bitfield("Status_t", "level", "uint8", 4)
        )
        arguments = [*self.arguments(tmp_path, project), "--image", str(X86_ADDRESSES)]
        assert main(arguments) == EXIT_OK
        shown = where(X86_ADDRESSES).render(Path.cwd())
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        missing = (
            f"{shown}: warning[address-missing]: the image has no address for 'Status.level'; "
            f"it is left out of the a2l\n"
            f"    note: the image holds 'Status.level' as a value member, where the description "
            f"states a bitfield\n"
        )
        assert capsys.readouterr().err == (
            bias_among(project, X86_ADDRESSES, missing)
            + LOAD_RELATIVE_FINDING.format(shown)
            + "2 warnings, 1 info\n"
            f"wrote       {a2l.as_posix()} (created)\n"
        )
        assert "Status.level" not in a2l.read_text(encoding="utf-8")

    def test_several_bitfields_left_out_are_one_finding_in_the_plural(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        def both(described: dict[str, Any]) -> None:
            as_a_bitfield("Status_t", "level", "uint8", 4)(described)
            as_a_bitfield("Mixed_t", "last", "uint32", 4)(described)

        project = edited_project(tmp_path, "types.ddd.json", both)
        arguments = [*self.arguments(tmp_path, project), "--image", str(X86_ADDRESSES)]
        assert main(arguments) == EXIT_OK
        shown = where(X86_ADDRESSES).render(Path.cwd())
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        missing = (
            f"{shown}: warning[address-missing]: the image has no address for 'Mixed.last', "
            f"'Status.level'; they are left out of the a2l\n"
            f"    note: the image holds 'Mixed.last' as a value member, where the description "
            f"states a bitfield\n"
            f"    note: the image holds 'Status.level' as a value member, where the description "
            f"states a bitfield\n"
        )
        assert capsys.readouterr().err == (
            bias_among(project, X86_ADDRESSES, missing)
            + LOAD_RELATIVE_FINDING.format(shown)
            + "2 warnings, 1 info\n"
            f"wrote       {a2l.as_posix()} (created)\n"
        )

    @pytest.mark.parametrize(
        ("typename", "kind"),
        [
            ("Status_t", "measurement"),
            ("Ghost_t", "measurement"),
            ("Tuning_t", "parameter"),
        ],
    )
    def test_a_variable_a_feature_compiled_out_is_left_out_by_its_condition_alone(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], typename: str, kind: str
    ) -> None:
        """``Ghost`` is of a type holding bitfields, with a value member beside them
        (``Status_t``) or with nothing else (``Ghost_t``, which the edit adds, holding two
        unsigned bitfields): no image holds it, so its type need not be one an image holds. The
        run says what it says of a ``Ghost`` of a value, ``condition-left-out`` once, and never
        names a bitfield of it as one the image cannot place.

        ``Tuning_t`` of a parameter holds a signed bitfield, ``bias``, which the file leaves out
        for no condition's sake. It does not count against the object, whose other members the
        image lacks: were it asked of the image, the object would not be left out by its
        condition, and its values would reach the a2l at address 0, where a calibration tool
        writes them. Strict, and ignoring the warning of ``Tuning.bias``, the run stops at
        nothing."""

        def ghost_of_bitfields(described: dict[str, Any]) -> None:
            described["types"].append(
                struct_type(
                    "Ghost_t", bits_member("on", "uint8", 1), bits_member("off", "uint8", 3)
                )
            )

        project = edited_project(
            tmp_path,
            "types.ddd.json",
            ghost_of_bitfields if typename == "Ghost_t" else lambda _: None,
        )
        engine = project.parent / "engine.ddd.json"
        described = json.loads(engine.read_text(encoding="utf-8"))
        with_a_ghost_of(typename, kind)(described)
        engine.write_text(json.dumps(described, indent=2), encoding="utf-8")
        arguments = [*self.arguments(tmp_path, project), "--image", str(X86_ADDRESSES), "--strict"]
        assert main([*arguments, *BIAS_IGNORED]) == EXIT_OK
        shown = where(X86_ADDRESSES).render(Path.cwd())
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        assert capsys.readouterr().err == (
            LOAD_RELATIVE_FINDING.format(shown)
            + f"{shown}: info[condition-left-out]: the image has no address for 'Ghost', which "
            f"is only present in the build when 'defined(FEATURE_X)'; it is left out of the "
            f"a2l\n"
            f"    note: the image's debug information holds no variable named 'Ghost'\n"
            f"2 infos\n"
            f"wrote       {a2l.as_posix()} (created)\n"
        )
        assert "Ghost" not in a2l.read_text(encoding="utf-8")

    @staticmethod
    def gold_project(tmp_path: Path) -> Path:
        """A project of one kept variable and two of the unit gold-gc-sections.elf discarded."""
        project = tmp_path / "gold"
        project.mkdir()
        (project / "project.ddd.json").write_text(
            json.dumps(
                {"project": {"name": "Gold", "description": "x", "includes": ["gold.ddd.json"]}}
            ),
            encoding="utf-8",
        )
        interface = [
            {
                "scope": "local",
                "definition": {
                    "name": name,
                    "kind": "measurement",
                    "description": "d",
                    "datatype": "uint32",
                    "conversion": {"kind": "identity"},
                    "volatile": False,
                },
            }
            for name in ("Gold_Kept", "First_Unused", "Second_Unused")
        ]
        (project / "gold.ddd.json").write_text(
            json.dumps({"component": {"name": "Gold", "description": "x", "interface": interface}}),
            encoding="utf-8",
        )
        return project / "project.ddd.json"

    @pytest.mark.parametrize(
        ("linker", "note"),
        [
            (
                "gold",
                "the symbol table holds no object named 'First_Unused' at 0x8, where its debug "
                "information puts it, as a linker leaves a variable of a unit it discarded and "
                "clang one of two constants of one content",
            ),
            ("bfd", "the image's debug information holds no variable named 'First_Unused'"),
        ],
    )
    def test_the_variables_of_a_unit_the_linker_discarded_reach_the_a2l_at_0_and_say_so(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], linker: str, note: str
    ) -> None:
        """Gold keeps the discarded unit's debug information, with offsets as addresses, and
        GNU ld drops it: neither unit's variables are placed, and the one the entry reads is."""
        image = FIXTURES / f"{linker}-gc-sections.elf"
        arguments = [*self.arguments(tmp_path, self.gold_project(tmp_path)), "--image", str(image)]
        assert main([*arguments, "--format", "json"]) == EXIT_OK
        (finding,) = [
            item
            for item in json.loads(capsys.readouterr().out)["diagnostics"]
            if item["check"] == "address-missing"
        ]
        assert finding["message"] == (
            "the image has no address for 'First_Unused', 'Second_Unused'; they reach the a2l "
            "at address 0"
        )
        assert finding["notes"][0]["message"] == note
        text = (tmp_path / "gen" / "Gold.a2l").read_text(encoding="utf-8")
        addresses = a2l_addresses(text)
        assert (addresses["First_Unused"], addresses["Second_Unused"]) == (0, 0)
        assert addresses["Gold_Kept"] != 0

    def test_a_strict_run_stops_for_the_unit_gold_discarded(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        image = FIXTURES / "gold-gc-sections.elf"
        arguments = [*self.arguments(tmp_path, self.gold_project(tmp_path)), "--image", str(image)]
        assert main([*arguments, "--strict"]) == EXIT_FINDINGS
        assert "error[address-missing]: the image has no address for" in capsys.readouterr().err
        assert not (tmp_path / "gen").exists()

    def test_the_a2l_run_after_the_link_leaves_what_generate_all_wrote_untouched(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``generate all --without a2l --dictionary`` before the link, then
        ``generate a2l --image`` into the same directory. The second run produces the a2l alone, and
        the output directory's manifest weighs only the a2l's files: the c sources, the headers and
        the dictionary of the first are neither taken back nor written again.
        ``tests/test_cmake.py`` builds the same story where the host's toolchain links ELF; this
        runs on every host."""
        output = tmp_path / "gen"
        dictionary = output / "AddressFixture.dictionary.json"
        before = ["generate", "all", str(ADDRESS_PROJECT), "-o", str(output), "-t", str(TEMPLATES)]
        assert main([*before, "--without", "a2l", "--dictionary", str(dictionary)]) == EXIT_OK
        written = {
            path.name: (path.read_bytes(), path.stat().st_mtime_ns)
            for path in output.iterdir()
            if path.name != MANIFEST_NAME
        }
        assert sorted(written) == [
            "AddressFixture.dictionary.json",
            "Engine.h",
            "ddd_globals.c",
            "ddd_globals.h",
            "ddd_types.h",
        ]
        capsys.readouterr()
        a2l = output / "AddressFixture.a2l"
        assert main([*self.arguments(tmp_path), "--image", str(X86_ADDRESSES)]) == EXIT_OK
        assert capsys.readouterr().err == (
            bias_warning()
            + LOAD_RELATIVE_FINDING.format(where(X86_ADDRESSES).render(Path.cwd()))
            + "1 warning, 1 info\n"
            + f"wrote       {a2l.as_posix()} (created)\n"
        )
        kept = {
            path.name: (path.read_bytes(), path.stat().st_mtime_ns)
            for path in output.iterdir()
            if path.name not in (MANIFEST_NAME, a2l.name)
        }
        assert kept == written


class TestAnA2lWrittenWithNoAddressSource:
    """Every address of such a file is 0, and no ``address-missing`` can say so, there being
    nothing to miss: the file says it itself, on the line under ``ASAP2_VERSION``. An empty
    map is no source, being the one a build seeds before its first link; an image is one
    whatever it places, the finding naming what it does not."""

    @pytest.mark.parametrize(
        ("source", "said"),
        [
            pytest.param(None, True, id="no address source"),
            pytest.param("{}", True, id="an empty address map"),
            pytest.param('{"ValueE": "0x20001000"}', False, id="a map with an entry"),
            pytest.param(X86_ADDRESSES, False, id="an image placing none of its objects"),
        ],
    )
    def test_it_says_so_under_its_version(
        self, tmp_path: Path, source: str | Path | None, said: bool
    ) -> None:
        arguments = ["generate", "a2l", str(DEMO), "-o", str(tmp_path / "gen")]
        if isinstance(source, Path):
            arguments += ["--image", str(source)]
        elif source is not None:
            addresses = tmp_path / "addresses.json"
            addresses.write_text(source, encoding="utf-8")
            arguments += ["--address-map", str(addresses)]
        assert main(arguments) == EXIT_OK
        head = (tmp_path / "gen" / "DemoDevice.a2l").read_text(encoding="utf-8").splitlines()
        assert head[1] == "ASAP2_VERSION 1 61", "the version is no longer on the second line"
        assert (head[2] == NO_ADDRESS_SOURCE) is said
        assert NO_ADDRESS_SOURCE not in head[3:]


class TestTheBitfieldsAnA2lWithoutAnImageLeavesOut:
    """Only an image says where a bitfield's bits are, so a run that writes the a2l without one
    says, once and at info, which bitfields its file leaves out."""

    LEFT_OUT = (
        "<project>: info[bitfield-left-out]: the a2l leaves out 'Cells[0].bias', 'Cells[0].valid', "
        "'Cells[1].bias', 'Cells[1].valid', 'Cells[2].bias' and 29 others: only --image says "
        "where a bitfield's bits are\n"
    )

    def arguments(self, tmp_path: Path, project: Path = ADDRESS_PROJECT) -> list[str]:
        return ["generate", "a2l", str(project), "-o", str(tmp_path / "gen")]

    @staticmethod
    def a_map(tmp_path: Path) -> Path:
        """The x86_64 row's addresses, as the map a build writes."""
        addresses = tmp_path / "addresses.json"
        addresses.write_text(json.dumps(ADDRESS_ROWS["x86_64"]["addresses"]), encoding="utf-8")
        return addresses

    def test_a_run_with_no_address_source_says_which_bitfields_it_leaves_out(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        assert main(self.arguments(tmp_path)) == EXIT_OK
        assert capsys.readouterr().err == (
            bias_warning()
            + "<project>: "
            + BYTE_ORDER_DEFAULTED
            + self.LEFT_OUT
            + "1 warning, 2 infos\n"
            f"wrote       {a2l.as_posix()} (created)\n"
        )
        assert "BIT_MASK" not in a2l.read_text(encoding="utf-8")

    def test_a_run_with_a_map_says_the_same(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        arguments = [*self.arguments(tmp_path), "--address-map", str(self.a_map(tmp_path))]
        assert main(arguments) == EXIT_OK
        assert capsys.readouterr().err == (
            bias_warning()
            + "<project>: "
            + BYTE_ORDER_DEFAULTED
            + self.LEFT_OUT
            + "1 warning, 2 infos\n"
            f"wrote       {a2l.as_posix()} (created)\n"
        )
        assert "BIT_MASK" not in a2l.read_text(encoding="utf-8")

    def test_a_map_run_does_not_count_the_bitfields_a_condition_left_out(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A ``Ghost`` of ``Status_t``, which the map names no part of: the condition leaves it
        out, with its bitfields, and the count of the others is what it was."""
        project = edited_project(tmp_path, "engine.ddd.json", with_a_ghost_of_status)
        addresses = self.a_map(tmp_path)
        arguments = [*self.arguments(tmp_path, project), "--address-map", str(addresses)]
        assert main(arguments) == EXIT_OK
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        # The findings of no place come first among the infos, the map's after them.
        assert capsys.readouterr().err == (
            bias_warning(project)
            + "<project>: "
            + BYTE_ORDER_DEFAULTED
            + self.LEFT_OUT
            + f"{where(addresses).render(Path.cwd())}: info[condition-left-out]: the address map "
            f"has no entry for 'Ghost', which is only present in the build when "
            f"'defined(FEATURE_X)'; it is left out of the a2l\n"
            "1 warning, 3 infos\n"
            f"wrote       {a2l.as_posix()} (created)\n"
        )

    @pytest.mark.parametrize("with_a_map", [False, True], ids=["no address source", "a map"])
    def test_a_strict_run_still_writes_its_a2l(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], with_a_map: bool
    ) -> None:
        """``--strict`` raises warnings alone, and this finding is information."""
        arguments = self.arguments(tmp_path)
        if with_a_map:
            arguments += ["--address-map", str(self.a_map(tmp_path))]
        assert main([*arguments, "--strict", *BIAS_IGNORED]) == EXIT_OK
        a2l = tmp_path / "gen" / "AddressFixture.a2l"
        assert capsys.readouterr().err == (
            "<project>: " + BYTE_ORDER_DEFAULTED + self.LEFT_OUT + "2 infos\n"
            f"wrote       {a2l.as_posix()} (created)\n"
        )
        assert a2l.is_file()

    def test_a_run_with_an_image_says_nothing_of_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main([*self.arguments(tmp_path), "--image", str(X86_ADDRESSES)]) == EXIT_OK
        assert "bitfield-left-out" not in capsys.readouterr().err

    def test_a_project_without_bitfields_says_nothing_of_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["generate", "a2l", str(DEMO), "-o", str(tmp_path / "gen")]) == EXIT_OK
        assert "bitfield-left-out" not in capsys.readouterr().err

    def test_a_run_writing_only_c_says_nothing_of_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = ["generate", "c", str(ADDRESS_PROJECT), "-o", str(tmp_path / "gen")]
        assert main([*arguments, "-t", str(TEMPLATES)]) == EXIT_OK
        assert "bitfield-left-out" not in capsys.readouterr().err


class TestTheLastResort:
    """What no clause of ``main`` names ends the run at 2, in one line naming its type, rather
    than in a traceback under the code 1 that reads as findings. Its traceback follows the line
    under ``DDD_TRACEBACK`` alone, and no clause before it prints one, set or not."""

    @staticmethod
    def _raising(monkeypatch: pytest.MonkeyPatch, error: BaseException) -> None:
        def handler(args: argparse.Namespace) -> int:
            raise error

        monkeypatch.setattr("ddd.cli._command_schema", handler)

    @pytest.fixture(params=[None, "1"], ids=["unset", "DDD_TRACEBACK"])
    def traced(self, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
        """Each clause before the last resort, run with ``DDD_TRACEBACK`` unset and set: no
        traceback is any of theirs to print."""
        if request.param is not None:
            monkeypatch.setenv("DDD_TRACEBACK", request.param)

    def test_an_unexpected_exception_is_one_line_and_a_usage_error(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self._raising(monkeypatch, RuntimeError("boom"))
        assert main(["schema", "component"]) == EXIT_USAGE
        captured = capsys.readouterr()
        assert captured.err == "ddd: unexpected RuntimeError: boom\n"
        assert captured.out == ""

    @pytest.mark.parametrize("value", ["1", "0", "no"])
    def test_under_ddd_traceback_its_traceback_follows_the_line(
        self, value: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Any value but the empty one asks for it, ``0`` and ``no`` among them."""
        monkeypatch.setenv("DDD_TRACEBACK", value)
        self._raising(monkeypatch, RuntimeError("boom"))
        assert main(["schema", "component"]) == EXIT_USAGE
        err = capsys.readouterr().err
        assert err.startswith(
            "ddd: unexpected RuntimeError: boom\nTraceback (most recent call last):\n"
        )
        assert ", in handler\n" in err
        assert err.endswith("\nRuntimeError: boom\n")

    def test_an_empty_ddd_traceback_asks_for_none(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("DDD_TRACEBACK", "")
        self._raising(monkeypatch, RuntimeError("boom"))
        assert main(["schema", "component"]) == EXIT_USAGE
        assert capsys.readouterr().err == "ddd: unexpected RuntimeError: boom\n"

    def test_the_type_is_named_when_the_message_is_empty(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self._raising(monkeypatch, KeyError())
        assert main(["schema", "component"]) == EXIT_USAGE
        assert capsys.readouterr().err == "ddd: unexpected KeyError\n"

    @pytest.mark.usefixtures("traced")
    def test_an_interrupt_is_still_130(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self._raising(monkeypatch, KeyboardInterrupt())
        assert main(["schema", "component"]) == EXIT_INTERRUPTED
        assert capsys.readouterr().err == "ddd: interrupted\n"

    @pytest.mark.usefixtures("traced")
    def test_a_closed_pipe_is_still_the_verdict_and_silent(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self._raising(monkeypatch, BrokenPipeError(errno.EPIPE, "Broken pipe"))
        assert main(["schema", "component"]) == EXIT_OK
        assert capsys.readouterr().err == ""

    @pytest.mark.usefixtures("traced")
    @pytest.mark.parametrize(
        "error",
        [OSError("no disk"), ValueError("no value"), UnknownCheckError("unknown check 'x'")],
    )
    def test_an_os_error_and_a_value_error_keep_their_wording(
        self, error: Exception, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self._raising(monkeypatch, error)
        assert main(["schema", "component"]) == EXIT_USAGE
        assert capsys.readouterr().err == f"ddd: {error}\n"

    @pytest.mark.usefixtures("traced")
    def test_an_exit_is_not_swallowed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._raising(monkeypatch, SystemExit(7))
        with pytest.raises(SystemExit) as raised:
            main(["schema", "component"])
        assert raised.value.code == 7


class TestAPrintThatFailsKeepsTheFindings:
    """What ``list``, ``dump``, ``sources`` and ``artefacts`` print to stdout after their analysis
    can fail: a stream that refuses the write, as a full disk does under a redirect, or text it
    cannot encode, as a lone surrogate in a description is. Each reports the findings of its run
    before it prints, so that a failed print takes none of them with it: a failed run is the one
    whose findings its reader needs. A reader gone is no such failure: the run ends at its verdict
    and says nothing, as a closed pipe does elsewhere."""

    COMMANDS: ClassVar[dict[str, tuple[list[str], str, int]]] = {
        "list": (["list", "{inconsistent}"], "error[", EXIT_FINDINGS),
        "dump": (["dump", "{inconsistent}"], "error[", EXIT_FINDINGS),
        "sources": (["sources", "{gaps}"], "error[include-empty]", EXIT_OK),
        "artefacts": (["artefacts", "{gaps}"], "error[include-empty]", EXIT_OK),
    }
    """Each command, a project it reports a finding of, the finding, and the run's verdict."""

    class _Full:
        """A stdout that refuses every write."""

        def write(self, text: str) -> int:
            raise OSError(errno.ENOSPC, "No space left on device")

        def flush(self) -> None:
            pass

    @staticmethod
    def _arguments(command: str, tree: Path) -> list[str]:
        """The command line of ``command`` over a project with a finding of its own."""
        write_tree(
            tree,
            {
                "gaps.ddd.json": project("P", "a.ddd.json", "none/*.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        places = {"inconsistent": str(INCONSISTENT), "gaps": str(tree / "gaps.ddd.json")}
        return [
            argument.format(**places)
            for argument in TestAPrintThatFailsKeepsTheFindings.COMMANDS[command][0]
        ]

    @pytest.mark.parametrize("command", sorted(COMMANDS))
    def test_the_findings_are_reported_before_the_failure(
        self,
        command: str,
        tree: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        arguments = self._arguments(command, tree)
        monkeypatch.setattr("sys.stdout", self._Full())
        assert main(arguments) == EXIT_USAGE
        err = capsys.readouterr().err
        finding = self.COMMANDS[command][1]
        assert err.index(finding) < err.index("ddd: [Errno 28] No space left on device")

    @pytest.mark.parametrize("command", sorted(COMMANDS))
    def test_a_reader_gone_leaves_the_verdict_and_says_nothing(
        self,
        command: str,
        tree: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        arguments = self._arguments(command, tree)
        monkeypatch.setattr("sys.stdout", TestAClosedPipe._Closed())
        assert main(arguments) == self.COMMANDS[command][2]
        assert capsys.readouterr().err == ""


class TestTheStandardStreams:
    """What ``main`` makes of the two standard streams before it reads the command line.

    stdout ends each line with a line feed alone on every system: with the carriage return Windows
    puts before each, a shell reading ``ddd sources`` line by line would meet every path with a
    ``\\r`` on its end, and ``ddd dump > d.json`` would write other bytes than
    ``ddd dump -o d.json``. stderr, turned to utf-8, writes what it cannot encode as its escape, one
    handed over strict included: strict, it would end a run whose finding quotes a lone surrogate
    at 2, a codec error in place of the finding, and a usage error quoting one would escape
    ``main``.

    Each stream here is a ``TextIOWrapper``, as python's own are, in a code page: the one ending its
    lines with ``\\r\\n`` is Windows' stdout, on every leg.
    """

    @staticmethod
    def _handed(errors: str = "strict", newline: str | None = "\r\n") -> io.TextIOWrapper:
        """A standard stream as Windows hands a redirected one over: in its code page, and each
        line ended with a carriage return and a line feed."""
        return io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors=errors, newline=newline)

    @staticmethod
    def _written(stream: io.TextIOWrapper) -> bytes:
        stream.flush()
        buffer = stream.buffer
        assert isinstance(buffer, io.BytesIO)
        return buffer.getvalue()

    def test_stdout_ends_each_line_with_a_line_feed_alone(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stdout = self._handed()
        monkeypatch.setattr("sys.stdout", stdout)
        assert main(["sources", str(DEMO)]) == EXIT_OK
        written = self._written(stdout)
        assert len(written.splitlines()) > 1
        assert written.endswith(b".ddd.json\n")
        assert b"\r" not in written

    def test_a_dump_to_stdout_is_the_file_dump_o_writes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``ddd dump p > d.json`` archives the bytes ``ddd dump p -o d.json`` writes."""
        target = tmp_path / "d.json"
        assert main(["dump", str(DEMO), "-o", str(target)]) == EXIT_OK
        stdout = self._handed()
        monkeypatch.setattr("sys.stdout", stdout)
        assert main(["dump", str(DEMO)]) == EXIT_OK
        assert self._written(stdout) == target.read_bytes()

    def test_stdout_keeps_the_errors_it_was_handed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """What stdout cannot encode stays python's to decide, as it decided it for the system:
        what stdout carries is read by a program, which would take an escape for the text."""
        stdout = self._handed(errors="surrogateescape")
        monkeypatch.setattr("sys.stdout", stdout)
        assert main(["schema", "component"]) == EXIT_OK
        assert (stdout.encoding, stdout.errors) == ("utf-8", "surrogateescape")

    UNDECODED: ClassVar[str] = chr(0xDCFF)
    """How python on Linux spells a byte of a name the system's encoding cannot decode: a lone
    surrogate, which a path the command line names carries into a finding's place."""

    def test_a_finding_quoting_a_lone_surrogate_is_reported_with_its_escape(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A path is where a finding meets a lone surrogate, since the loader refuses a description
        that holds one: the run reports the file it cannot find and ends at 1, where a strict stderr
        would end it at 2 on a codec error and say nothing of the file."""
        stderr = self._handed(errors="backslashreplace", newline=None)
        monkeypatch.setattr("sys.stderr", stderr)
        named = tree / f"{self.UNDECODED}.ddd.json"
        assert main(["check", str(named)]) == EXIT_FINDINGS
        said = self._written(stderr).decode("utf-8").splitlines()
        assert ": error[file-not-found]: " in said[0]
        assert f"{json.dumps(self.UNDECODED)[1:-1]}.ddd.json' does not exist" in said[0]
        assert said[1:] == ["1 error"]

    def test_a_usage_error_quoting_a_lone_surrogate_is_said_with_its_escape(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A byte the system's encoding cannot decode reaches ``sys.argv`` as one, on Linux, and a
        usage error says what was typed."""
        stderr = self._handed(errors="backslashreplace", newline=None)
        monkeypatch.setattr("sys.stderr", stderr)
        assert main(["check", str(DEMO), "-W", "\udcff=ignore"]) == EXIT_USAGE
        said = self._written(stderr).decode("utf-8").splitlines()
        assert said == ["ddd: unknown check '\\udcff'"]

    def test_what_argparse_refuses_is_said_with_its_escape(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """argparse prints its own refusal of a command line, before any command runs."""
        stderr = self._handed(errors="backslashreplace", newline=None)
        monkeypatch.setattr("sys.stderr", stderr)
        with pytest.raises(SystemExit) as refused:
            main(["checks", "\udcff"])
        assert refused.value.code == EXIT_USAGE
        said = self._written(stderr).decode("utf-8").splitlines()
        assert said[-1] == "ddd: error: unrecognized arguments: \\udcff"

    def test_a_stderr_handed_strict_writes_the_escape_from_the_start(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Python's own stderr writes the escape already; one a host hands over strict - a test's
        capture is one - is made to, and before argparse prints a refusal of its own."""
        stderr = self._handed(errors="strict", newline=None)
        monkeypatch.setattr("sys.stderr", stderr)
        with pytest.raises(SystemExit) as refused:
            main(["checks", "\udcff"])
        assert refused.value.code == EXIT_USAGE
        said = self._written(stderr).decode("utf-8").splitlines()
        assert said[-1] == "ddd: error: unrecognized arguments: \\udcff"

    def test_a_finding_on_a_stderr_handed_strict_is_reported_with_its_escape(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stderr = self._handed(errors="strict", newline=None)
        monkeypatch.setattr("sys.stderr", stderr)
        named = tree / f"{self.UNDECODED}.ddd.json"
        assert main(["check", str(named)]) == EXIT_FINDINGS
        said = self._written(stderr).decode("utf-8").splitlines()
        assert f"{json.dumps(self.UNDECODED)[1:-1]}.ddd.json' does not exist" in said[0]
        assert said[1:] == ["1 error"]

    def test_stderr_keeps_the_line_ending_it_was_handed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A line feed alone is stdout's rule: stderr, which a person reads, ends its lines as the
        system it was handed by ends them."""
        stderr = self._handed(errors="backslashreplace")
        monkeypatch.setattr("sys.stderr", stderr)
        assert main(["check", str(DEMO), "-W", "nosuch=ignore"]) == EXIT_USAGE
        assert self._written(stderr) == b"ddd: unknown check 'nosuch'\r\n"


class TestTheStandardStreamsInAProcessOfTheirOwn:
    """What only a process of its own shows: the streams python made for the system it runs on,
    and a command line that reached ``sys.argv`` as the system handed it over."""

    @staticmethod
    def _ran(*arguments: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [sys.executable, "-m", "ddd", *arguments],
            capture_output=True,
            cwd=EXAMPLES.parent,
            env=child_environment(),
            check=False,
            timeout=120,
        )

    @pytest.mark.parametrize("command", ["sources", "dump"])
    def test_stdout_ends_each_line_with_a_line_feed_alone(self, command: str) -> None:
        ran = self._ran(command, str(DEMO))
        assert ran.returncode == EXIT_OK, ran.stderr
        assert ran.stdout.endswith(b"\n")
        assert b"\r" not in ran.stdout

    def test_a_dump_to_a_pipe_is_the_bytes_the_same_dump_writes_to_a_file(self, tree: Path) -> None:
        """The environment sets the pipe's encoding to one that has no omega, and sets nothing
        that makes python write utf-8: the dump is utf-8 all the same."""
        omega = "\N{GREEK CAPITAL LETTER OMEGA}"
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "u.ddd.json", "a.ddd.json"),
                "u.ddd.json": {"units": [omega]},
                "a.ddd.json": component("A", declare("output", "R", unit=omega, id="aaaaaaaaaaa1")),
            },
        )
        environment = child_environment(PYTHONIOENCODING="latin-1")
        environment.pop("PYTHONUTF8", None)
        written = tree / "dumped.json"
        # The file is written by the command itself, in the encoding it names, and no stream is
        # in it: the same dump in this process and in a child is one dump.
        assert main(["dump", str(tree / "p.ddd.json"), "-o", str(written)]) == EXIT_OK
        to_a_pipe = subprocess.run(
            [sys.executable, "-m", "ddd", "dump", str(tree / "p.ddd.json")],
            capture_output=True,
            cwd=EXAMPLES.parent,
            env=environment,
            check=False,
            timeout=120,
        )
        assert to_a_pipe.returncode == EXIT_OK, to_a_pipe.stderr
        assert omega.encode("utf-8") in written.read_bytes()
        assert to_a_pipe.stdout == written.read_bytes()

    def test_a_lone_surrogate_on_the_command_line_is_said_with_its_escape(self) -> None:
        """It ended at 1, the codec error lost with the stderr it was printed to."""
        ran = self._ran("check", str(DEMO), "-W", "\udcff=ignore")
        said = ran.stderr.splitlines()
        assert (ran.returncode, said) == (EXIT_USAGE, [b"ddd: unknown check '\\udcff'"])


class TestAFindingIsOneLine:
    """The text report writes each control character of a finding - C0, DEL and C1, the line feed
    and the escape that opens a terminal sequence among them - as ``\\xNN``, the rule the ELF reader
    writes an image's names by. Written as it is, a key, a unit or an include holding a line feed
    would print one finding as two lines, the second shaped as a finding of its own, and an escape
    sequence in one would reach the terminal. The json carries the text as it is, which a json
    string escapes already."""

    FORGED = "x\nforged.ddd.json: warning[made-up]: a finding of nobody's"
    """A key whose second line reads as a finding of its own."""

    NAMED = 'the key "x\\nforged.ddd.json: warning[made-up]: a finding of nobod...: '
    """How a finding names :data:`FORGED`, which no pointer spells: quoted, and cut, as a value."""

    UNKNOWN = "Extra inputs are not permitted (got: 1)"
    """What the finding of an unknown key holding ``1`` says of it."""

    def test_a_key_holding_a_line_feed_is_one_finding_on_one_line(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The key holds a ``.`` and brackets as well, which no pointer spells: it is named in the
        message, quoted as a value is, its line feed written ``\\n`` and cut where a value is."""
        write_tree(tree, {"c.ddd.json": component("C", **{self.FORGED: 1})})
        assert main(["check", str(tree / "c.ddd.json")]) == EXIT_FINDINGS
        said = capsys.readouterr().err.splitlines()
        assert said[0].endswith(f"#component: error[schema]: {self.NAMED}{self.UNKNOWN}")
        assert said[1:] == ["1 error"]

    def test_a_key_holding_a_line_feed_in_the_pointer_is_written_out(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A key a pointer spells, line feed and all, stays in the pointer, where the line feed is
        written out as every control character of a finding is."""
        write_tree(tree, {"c.ddd.json": component("C", **{"x\nforged": 1})})
        assert main(["check", str(tree / "c.ddd.json")]) == EXIT_FINDINGS
        said = capsys.readouterr().err.splitlines()
        assert said[0].endswith(f"#component.x\\x0aforged: error[schema]: {self.UNKNOWN}")
        assert said[1:] == ["1 error"]

    def test_the_json_carries_the_key_as_it_is(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """In the message, quoted as a value is, where no pointer can carry it."""
        write_tree(tree, {"c.ddd.json": component("C", **{self.FORGED: 1})})
        assert main(["check", str(tree / "c.ddd.json"), "--format", "json"]) == EXIT_FINDINGS
        (finding,) = json.loads(capsys.readouterr().out)["diagnostics"]
        assert finding["location"]["pointer"] == "component"
        assert finding["message"] == f"{self.NAMED}{self.UNKNOWN}"

    def test_a_unit_holding_an_escape_sequence_reaches_no_terminal(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "units.ddd.json", "a.ddd.json"),
                "units.ddd.json": {"units": ["Nm"]},
                "a.ddd.json": component("A", declare("local", "X", unit="N\n\x1b[7mm")),
            },
        )
        arguments = ["check", str(tree / "p.ddd.json"), "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_FINDINGS
        said = capsys.readouterr().err.splitlines()
        assert said[0].endswith(
            "#component.interface[0].definition.unit: error[unknown-unit]: "
            "'N\\x0a\\x1b[7mm' is not a unit this project declares"
        )
        assert said[1:] == ["1 error"]

    def test_an_include_holding_an_escape_sequence_reaches_no_terminal(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, {"p.ddd.json": project("P", "c\n\x1b[1Aup.ddd.json")})
        assert main(["check", str(tree / "p.ddd.json")]) == EXIT_FINDINGS
        said = capsys.readouterr().err.splitlines()
        assert said[0].endswith(
            "#project.includes[0]: error[include-empty]: "
            "pattern 'c\\x0a\\x1b[1Aup.ddd.json' matches no file"
        )
        assert said[1:] == ["1 error"]

    def test_every_control_character_of_a_message_a_pointer_and_a_note_is_written_out(
        self,
    ) -> None:
        """A tab, a bell, DEL and a C1 character as much as a line feed; the text around them,
        and a character that prints, are left as they are."""
        diagnostic = Diagnostic(
            "schema",
            Severity.ERROR,
            "tab\there, bell\x07, del\x7f, csi\x9b, 25°C",
            Location(Path("/p/a.ddd.json"), "component.k\x1b"),
            notes=(("first\nsecond\x85", Location(Path("/p/b.ddd.json"), "x\ry")), ("\x00", None)),
        )
        assert diagnostic.render(Path("/p")).split("\n") == [
            "a.ddd.json#component.k\\x1b: error[schema]: "
            "tab\\x09here, bell\\x07, del\\x7f, csi\\x9b, 25°C",
            "    note: b.ddd.json#x\\x0dy: first\\x0asecond\\x85",
            "    note: \\x00",
        ]
        assert diagnostic.to_dict()["message"] == "tab\there, bell\x07, del\x7f, csi\x9b, 25°C"
        assert diagnostic.to_dict()["notes"][0]["message"] == "first\nsecond\x85"


class TestTheJsonOfARunThatStoppedEarly:
    """``list --format json`` and ``generate --format json`` carry their keys on every exit 1: a run
    that read no project carries the listing's keys with nothing in them, and a ``generate`` stopped
    before it wrote carries ``generated`` empty. A script reading ``doc["variables"]`` meets no
    ``KeyError`` on an ordinary failing run, as ``sources`` and ``artefacts`` carry theirs too."""

    @staticmethod
    def _roots(tmp_path: Path) -> dict[str, Path]:
        """A root nothing can read: one that is not there, and one that is not json."""
        (tmp_path / "broken.ddd.json").write_text("not json", encoding="utf-8")
        return {"gone": tmp_path / "gone.ddd.json", "broken": tmp_path / "broken.ddd.json"}

    @pytest.mark.parametrize("root", ["gone", "broken"])
    def test_list_carries_no_project_and_empty_lists(
        self, root: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = ["list", str(self._roots(tmp_path)[root]), "--format", "json"]
        assert main(arguments) == EXIT_FINDINGS
        payload = json.loads(capsys.readouterr().out)
        assert list(payload) == ["project", "components", "variables", "diagnostics", "summary"]
        assert (payload["project"], payload["components"], payload["variables"]) == (None, [], [])
        assert payload["summary"]["error"] == 1

    def test_a_listing_s_keys_are_the_same_on_a_run_that_read_its_project(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The control: the keys in the order a listing carries them."""
        assert main(["list", str(DEMO), "--format", "json"]) == EXIT_OK
        payload = json.loads(capsys.readouterr().out)
        assert list(payload) == ["project", "components", "variables", "diagnostics", "summary"]

    @pytest.mark.parametrize("root", ["gone", "broken", "inconsistent"])
    def test_generate_carries_nothing_generated(
        self, root: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A project it could not read, or one whose errors stop the run before it writes."""
        project_file = {**self._roots(tmp_path), "inconsistent": INCONSISTENT}[root]
        target = tmp_path / "gen"
        arguments = ["generate", "c", str(project_file), "-t", str(TEMPLATES), "-o", str(target)]
        assert main([*arguments, "--format", "json"]) == EXIT_FINDINGS
        payload = json.loads(capsys.readouterr().out)
        assert list(payload) == ["diagnostics", "summary", "generated"]
        assert payload["generated"] == []
        assert payload["summary"]["error"] > 0
        assert not target.exists()

    def test_the_text_report_of_such_a_run_is_as_it_was(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The findings on stderr and nothing else, stdout empty."""
        arguments = ["generate", "c", str(INCONSISTENT), "-t", str(TEMPLATES)]
        assert main([*arguments, "-o", str(tmp_path / "gen")]) == EXIT_FINDINGS
        captured = capsys.readouterr()
        assert captured.out == ""
        assert re.match(r"\d+ errors?\b", captured.err.splitlines()[-1])
        assert "wrote" not in captured.err


class TestALineToAClosedStderr:
    """The line a clause of ``main`` ends a run with goes to stderr, whose reader may be gone: a
    usage error's line then escaped ``main`` as the closed pipe it met, and the run ended at 1, the
    code of findings, where the pages promise 2; an interrupt's ended there too, not at 130, and so
    did the last resort's. The line is given up, and the run ends at the code the clause decided:
    a usage error and the last resort at 2, and an interrupt at 130, since what stopped it is the
    user's own stop whatever became of the line saying so. The closed pipe, which prints none, is
    pinned beside them in the clauses' order."""

    CLAUSES: ClassVar[dict[str, tuple[BaseException, int]]] = {
        "an interrupt": (KeyboardInterrupt(), EXIT_INTERRUPTED),
        "a closed pipe": (BrokenPipeError(errno.EPIPE, "Broken pipe"), EXIT_OK),
        "an unknown check": (UnknownCheckError("unknown check 'x'"), EXIT_USAGE),
        "an OSError": (OSError("no disk"), EXIT_USAGE),
        "a ValueError": (ValueError("no value"), EXIT_USAGE),
        "the last resort": (RuntimeError("boom"), EXIT_USAGE),
    }
    """Each clause of ``main``, in its order, by what reaches it, and the code it ends at."""

    @pytest.mark.parametrize("clause", sorted(CLAUSES))
    def test_the_line_is_given_up_and_the_code_stays(
        self, clause: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        error, code = self.CLAUSES[clause]
        TestTheLastResort._raising(monkeypatch, error)
        stderr = TestAClosedPipe._Closed()
        monkeypatch.setattr("sys.stderr", stderr)
        assert main(["schema", "component"]) == code
        assert sys.stderr is stderr
        assert capsys.readouterr().out == ""

    def test_a_usage_error_after_the_analysis_ends_at_2(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """An override no loaded plugin registers, refused once the project is read: the
        findings it prints first meet the closed pipe as well."""
        monkeypatch.setattr("sys.stderr", TestAClosedPipe._Closed())
        arguments = ["check", str(INCONSISTENT), "-W", "nosuch/check=ignore"]
        assert main(arguments) == EXIT_USAGE
        assert capsys.readouterr().out == ""

    def test_the_last_resort_s_traceback_is_given_up_with_its_line(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("DDD_TRACEBACK", "1")
        TestTheLastResort._raising(monkeypatch, RuntimeError("boom"))
        monkeypatch.setattr("sys.stderr", TestAClosedPipe._Closed())
        assert main(["schema", "component"]) == EXIT_USAGE
        assert capsys.readouterr().out == ""


class TestALineWhoseMessageCannotBeRead:
    """An exception's message is what its own ``__str__`` answers, and an exception class of a
    plugin's may have one that raises. Each clause that says an exception's message says, beside the
    type, what reading it raised, and ends at its own code: read where the clause builds its line,
    outside the guard that prints it, the message would raise out of ``main`` and end in a traceback
    at 1, the code of findings."""

    UNREADABLE: ClassVar[str] = "Unreadable: <its message raised LookupError>"
    """What a line says of the exception below in place of its message."""

    CLAUSES: ClassVar[dict[str, tuple[type[Exception], str]]] = {
        "an unknown check": (UnknownCheckError, f"ddd: {UNREADABLE}"),
        "an OSError": (OSError, f"ddd: {UNREADABLE}"),
        "a ValueError": (ValueError, f"ddd: {UNREADABLE}"),
        "the last resort": (RuntimeError, f"ddd: unexpected {UNREADABLE}"),
    }
    """Each clause whose line says an exception's message, by the class it catches, and the line
    it says of one whose message cannot be read."""

    @pytest.mark.parametrize("clause", sorted(CLAUSES))
    def test_the_line_names_the_type_and_the_code_stays(
        self, clause: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        caught, said = self.CLAUSES[clause]

        class Unreadable(caught):
            def __str__(self) -> str:
                raise LookupError("no message today")

        TestTheLastResort._raising(monkeypatch, Unreadable())
        assert main(["schema", "component"]) == EXIT_USAGE
        assert capsys.readouterr().err == f"{said}\n"


class TestAClausesLineIsOneLine:
    """The line a clause of ``main`` ends a run with is one line, whatever its message holds: a
    control character in it is written as the text report writes one, ``\\xNN``, at the last resort
    as in a usage error, which says what was typed. Printed whole, a line feed in the message would
    start a second line, which the pages promise none of, and an escape sequence in it would reach
    the terminal."""

    @pytest.mark.parametrize(
        ("error", "said"),
        [
            (
                RuntimeError("two\nlines\x1b[2K"),
                "ddd: unexpected RuntimeError: two\\x0alines\\x1b[2K",
            ),
            (ValueError("a tab\there, a bell\x07"), "ddd: a tab\\x09here, a bell\\x07"),
        ],
        ids=["the last resort", "a usage error"],
    )
    def test_a_control_character_of_its_message_is_written_out(
        self,
        error: Exception,
        said: str,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        TestTheLastResort._raising(monkeypatch, error)
        assert main(["schema", "component"]) == EXIT_USAGE
        assert capsys.readouterr().err == f"{said}\n"

    def test_a_check_typed_with_a_line_feed_is_named_on_one_line(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["check", str(DEMO), "-W", "a\nb=ignore"]) == EXIT_USAGE
        assert capsys.readouterr().err == "ddd: unknown check 'a\\x0ab'\n"

    def test_a_command_line_the_parser_refuses_is_told_in_its_words(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The parser's refusal is no clause's line: argparse prints its usage and its error
        itself, as it writes them, a line feed typed in an argument included."""
        with pytest.raises(SystemExit) as refused:
            main(["checks", "a\nb"])
        assert refused.value.code == EXIT_USAGE
        err = capsys.readouterr().err
        assert err.startswith("usage: ddd ")
        assert err.endswith("ddd: error: unrecognized arguments: a\nb\n")


class TestAStderrClosedBeforeTheRun:
    """A descriptor closed before the interpreter started (``ddd check p 2>&-``) leaves
    ``sys.stderr`` at ``None``, and a ``print`` handed ``None`` writes to stdout: the line a clause
    of ``main`` ends a run with, and a traceback under ``DDD_TRACEBACK``, would land on the stream
    that carries the run's document. They are given up, as to a stderr whose reader is gone."""

    @pytest.mark.parametrize("traced", [None, "1"], ids=["unset", "DDD_TRACEBACK"])
    def test_the_last_resort_s_line_and_traceback_go_nowhere(
        self,
        traced: str | None,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        if traced is not None:
            monkeypatch.setenv("DDD_TRACEBACK", traced)
        TestTheLastResort._raising(monkeypatch, RuntimeError("boom"))
        monkeypatch.setattr("sys.stderr", None)
        assert main(["schema", "component"]) == EXIT_USAGE
        assert capsys.readouterr().out == ""

    def test_a_usage_error_s_line_goes_nowhere(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr("sys.stderr", None)
        assert main(["check", str(DEMO), "-W", "nosuch=ignore"]) == EXIT_USAGE
        assert capsys.readouterr().out == ""

    @pytest.mark.parametrize("output_format", ["text", "json"])
    def test_a_dump_to_stdout_carries_the_dictionary_alone(
        self,
        output_format: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """``ddd dump p 2>&-``: the findings report does not follow the dictionary onto stdout, in
        either format: the specification promises the dictionary alone there."""
        target = tmp_path / "d.json"
        assert main(["dump", str(INCONSISTENT), "-o", str(target)]) == EXIT_FINDINGS
        capsys.readouterr()
        monkeypatch.setattr("sys.stderr", None)
        assert main(["dump", str(INCONSISTENT), "--format", output_format]) == EXIT_FINDINGS
        assert capsys.readouterr().out == target.read_text(encoding="utf-8")

    @pytest.mark.parametrize("output_format", ["text", "json"])
    def test_a_dump_into_a_file_leaves_stdout_empty(
        self,
        output_format: str,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """``ddd dump p -o d.json 2>&-``: neither the report of the file written nor the findings
        beside it reach stdout, which the specification promises empty."""
        monkeypatch.setattr("sys.stderr", None)
        arguments = ["dump", str(INCONSISTENT), "-o", str(tmp_path / "d.json")]
        assert main([*arguments, "--format", output_format]) == EXIT_FINDINGS
        assert capsys.readouterr().out == ""

    def test_the_artefacts_listing_stands_alone_on_stdout(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``ddd artefacts --plugin quiet.py 2>&-``, the plugin providing no artefact: the note
        saying so followed the listing onto stdout, one line more for a script reading the
        listing to take for an artefact."""
        module = tmp_path / "ddd_quiet.py"
        module.write_text(
            "from ddd.plugins import Plugin" + chr(10) + "PLUGIN = Plugin(name='quiet')" + chr(10),
            encoding="utf-8",
        )
        arguments = ["artefacts", "--plugin", str(module)]
        assert main(arguments) == EXIT_OK
        listed = capsys.readouterr()
        assert "no artefact of its own" in listed.err
        monkeypatch.setattr("sys.stderr", None)
        assert main(arguments) == EXIT_OK
        assert capsys.readouterr().out == listed.out

    @pytest.mark.parametrize(
        "arguments",
        [
            pytest.param(lambda out: ["check", str(DEMO)], id="check-ok"),
            pytest.param(lambda out: ["compare", str(DEMO), str(DEMO)], id="compare-verdict"),
            pytest.param(lambda out: ["generate", "a2l", str(DEMO), "-o", str(out)], id="generate"),
            pytest.param(
                lambda out: ["build-info", str(DEMO), "-o", str(out / "ddd-build.json")],
                id="build-info",
            ),
            pytest.param(
                lambda out: ["schema", "component", "-o", str(out / "c.json")], id="schema"
            ),
        ],
    )
    def test_what_a_command_says_of_its_run_leaves_stdout_empty(
        self,
        arguments: Callable[[Path], list[str]],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """``ddd check p 2>&-``: the line saying the project is consistent, a comparison's
        verdict, and the line of each file ``generate``, ``build-info -o`` and ``schema -o``
        wrote reached stdout, which these runs leave empty."""
        monkeypatch.setattr("sys.stderr", None)
        assert main(arguments(tmp_path)) == EXIT_OK
        assert capsys.readouterr().out == ""

    @pytest.mark.parametrize("command", ["cmake-dir", "templates-dir"])
    def test_a_directory_the_installation_lacks_is_refused_off_stdout(
        self, command: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``ddd cmake-dir 2>&-`` where the installation holds no module: the refusal reached
        stdout, the stream a build reads the directory from."""
        from ddd import backends

        monkeypatch.setattr(cli, "cmake_module_directory", lambda: None)
        monkeypatch.setattr(backends, "example_template_directory", lambda: None)
        monkeypatch.setattr("sys.stderr", None)
        assert main([command]) == EXIT_USAGE
        assert capsys.readouterr().out == ""


class TestTheRenamesFileIsWrittenLikeEveryOther:
    """``compare --renames`` goes through the writer ``dump -o`` and ``build-info -o`` use: its
    directory is made, the file staged and left alone when it would not change."""

    FILES: ClassVar[dict[str, Any]] = {
        "p.ddd.json": project("P", "a.ddd.json"),
        "a.ddd.json": component("A", declare("local", "X")),
    }

    def run(self, tree: Path, target: str) -> int:
        write_tree(tree, self.FILES)
        arguments = ["compare", str(tree / "p.ddd.json"), str(tree / "p.ddd.json")]
        return main([*arguments, "--renames", target, "-W", "missing-id=ignore"])

    def test_the_directory_it_goes_in_is_made(self, tree: Path) -> None:
        target = tree / "nosub" / "deeper" / "r.json"
        assert self.run(tree, str(target)) == EXIT_OK
        assert target.read_text(encoding="utf-8") == "[]\n"

    def test_it_is_written_by_the_staged_writer(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from ddd import backends

        seen: list[list[GeneratedFile]] = []
        real = backends.write

        def spy(files: Any, **keywords: Any) -> Any:
            files = list(files)
            seen.append(files)
            return real(files, **keywords)

        monkeypatch.setattr(backends, "write", spy)
        target = tree / "r.json"
        assert self.run(tree, str(target)) == EXIT_OK
        assert [[file.path for file in files] for files in seen] == [[target]]
        assert not list(tree.glob(f"*{STAGING_SUFFIX}"))

    def test_an_unchanged_file_keeps_its_mtime(self, tree: Path) -> None:
        target = tree / "r.json"
        assert self.run(tree, str(target)) == EXIT_OK
        os.utime(target, ns=(1_000_000_000, 1_000_000_000))
        assert self.run(tree, str(target)) == EXIT_OK
        assert target.stat().st_mtime_ns == 1_000_000_000

    def test_a_target_that_is_a_directory_is_refused_in_the_tools_words(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tree / "blocked").mkdir()
        assert self.run(tree, str(tree / "blocked")) == EXIT_USAGE
        assert f"--renames names a directory, '{(tree / 'blocked').as_posix()}'" in (
            capsys.readouterr().err
        )

    def test_a_target_that_cannot_be_written_is_named(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        (tree / "afile").write_text("", encoding="utf-8")
        target = tree / "afile" / "r.json"
        assert self.run(tree, str(target)) == EXIT_USAGE
        assert f"cannot write the --renames file '{target.as_posix()}': " in (
            capsys.readouterr().err
        )


class TestOverridesWithABaselineWhenTheRootWasNotRead:
    """``check --baseline`` holds a ``-W`` naming a plugin's check to nothing when the project
    could not be opened: what the run has to say is that, and no plugin ran to register
    anything."""

    def test_a_project_that_is_not_there_is_not_blamed_for_the_command_line(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tree,
            {
                "b.ddd.json": project("B", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        arguments = ["check", str(tree / "nosuch.ddd.json"), "-W", "tag/typo=ignore"]
        assert main(arguments) == EXIT_FINDINGS
        alone = capsys.readouterr().err
        assert main([*arguments, "--baseline", str(tree / "b.ddd.json")]) == EXIT_FINDINGS
        with_baseline = capsys.readouterr().err
        assert with_baseline == alone
        assert "no loaded plugin registers it" not in with_baseline

    def test_a_project_read_with_errors_still_holds_them_to_what_loaded(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tree,
            {
                "b.ddd.json": project("B", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
                "bad.ddd.json": project("Bad", "one.ddd.json", "two.ddd.json"),
                "one.ddd.json": component("First", declare("output", "Y")),
                "two.ddd.json": component("Second", declare("output", "Y")),
            },
        )
        arguments = ["check", str(tree / "bad.ddd.json"), "-W", "tag/typo=ignore"]
        arguments += ["--baseline", str(tree / "b.ddd.json")]
        assert main(arguments) == EXIT_USAGE
        assert "unknown check 'tag/typo': no loaded plugin registers it" in capsys.readouterr().err


class TestAnOutputPathNamingNothing:
    """``-o ""`` is ``Path("")``, which is the working directory, and is refused for every path
    option, at parse: taken as the path it is, it would have ``generate`` write into the working
    directory and exit 0."""

    @pytest.mark.parametrize(
        "arguments",
        [
            ["generate", "c", "p.ddd.json", "-o", "", "-t", "t"],
            ["dump", "p.ddd.json", "-o", ""],
            ["schema", "component", "-o", ""],
            ["compare", "p.ddd.json", "p.ddd.json", "--renames", ""],
            ["build-info", "p.ddd.json", "-o", ""],
            ["gui", "-b", ""],
            ["check", ""],
        ],
        ids=["generate", "dump", "schema", "renames", "build-info", "gui", "positional"],
    )
    def test_it_is_a_usage_error_before_anything_runs(
        self,
        arguments: list[str],
        tree: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.chdir(tree)
        # Never a server: a command that reaches it would serve until interrupted.
        monkeypatch.setattr("ddd.gui.server.run", lambda *_a, **_k: EXIT_OK)
        with pytest.raises(SystemExit) as exited:
            main(arguments)
        assert exited.value.code == EXIT_USAGE
        assert "names no path" in capsys.readouterr().err
        assert list(tree.iterdir()) == []

    def test_the_dictionary_option_of_generate_is_held_too(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tree)
        with pytest.raises(SystemExit) as exited:
            main(["generate", "a2l", "p.ddd.json", "-o", "gen", "--dictionary", ""])
        assert exited.value.code == EXIT_USAGE


class TestAnOutputPathNamingADirectory:
    """``-o sub`` and ``-o ..`` name a directory that exists: refused in the tool's words, not left
    to the system's refusal, which Windows words as a fault of permissions."""

    FILES: ClassVar[dict[str, Any]] = {
        "p.ddd.json": project("P", "a.ddd.json"),
        "a.ddd.json": component("A", declare("local", "X")),
    }

    @pytest.mark.parametrize("target", ["sub", "..", "sub/..", "."])
    @pytest.mark.parametrize("command", ["dump", "build-info", "schema"])
    def test_it_is_refused(
        self,
        command: str,
        target: str,
        tree: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        write_tree(tree, self.FILES)
        (tree / "sub").mkdir()
        monkeypatch.chdir(tree)
        arguments = {
            "dump": ["dump", "p.ddd.json", "-o", target],
            "build-info": ["build-info", "p.ddd.json", "-o", target],
            "schema": ["schema", "component", "-o", target],
        }[command]
        assert main(arguments) == EXIT_USAGE
        said = capsys.readouterr().err
        assert f"-o names a directory, '{target}'; give it a file to write" in said
        assert "denied" not in said

    def test_the_dictionary_of_a_generate_is_refused_the_same(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tree, self.FILES)
        (tree / "sub").mkdir()
        monkeypatch.chdir(tree)
        arguments = ["generate", "a2l", "p.ddd.json", "-o", "gen", "--dictionary", "sub"]
        assert main(arguments) == EXIT_USAGE
        assert "--dictionary names a directory, 'sub'" in capsys.readouterr().err
        assert not (tree / "gen").exists()


class TestGuiRefusesWhatItCannotServe:
    """``-b`` naming no directory or a file, and a project naming no file, are refused before
    anything binds, spelled as typed and with forward slashes, as ``--host`` is."""

    @staticmethod
    def recorder(monkeypatch: pytest.MonkeyPatch) -> list[object]:
        called: list[object] = []

        def run(*arguments: object, **keywords: object) -> int:
            called.append(arguments)
            return EXIT_OK

        monkeypatch.setattr("ddd.gui.server.run", run)
        return called

    @pytest.mark.parametrize(
        ("arguments", "said"),
        [
            (["gui", "-b", "nodir"], "ddd: -b names no directory, 'nodir'\n"),
            (["gui", "-b", "sub/nodir"], "ddd: -b names no directory, 'sub/nodir'\n"),
            (["gui", "-b", "afile"], "ddd: -b names a file, 'afile', and not a directory\n"),
            (["gui", "p.ddd.json"], "ddd: the project 'p.ddd.json' names no file\n"),
            (["gui", "sub"], "ddd: the project 'sub' names no file\n"),
        ],
    )
    def test_each_is_a_usage_error_and_nothing_binds(
        self,
        arguments: list[str],
        said: str,
        tree: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        (tree / "sub").mkdir()
        (tree / "afile").write_text("", encoding="utf-8")
        monkeypatch.chdir(tree)
        called = self.recorder(monkeypatch)
        assert main(arguments) == EXIT_USAGE
        assert capsys.readouterr().err == said
        assert called == []

    def test_what_is_there_is_handed_on(self, tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        (tree / "build").mkdir()
        (tree / "p.ddd.json").write_text("{}", encoding="utf-8")
        monkeypatch.chdir(tree)
        called = self.recorder(monkeypatch)
        assert main(["gui", "p.ddd.json", "-b", "build"]) == EXIT_OK
        assert len(called) == 1
