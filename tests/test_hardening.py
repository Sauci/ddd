"""What the tool refuses, and what it no longer gets wrong.

Every test here stands for a defect that reached a customer-facing artefact or verdict: a
transposed a2l array, a header that does not compile, a legal name rejected, a description
file that ended the run with a python traceback. They are grouped by what was at stake
rather than by module, because that is what a regression here would cost.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from a2l_reader import a2l_blocks, a2l_lines
from conftest import (
    checks,
    compiled,
    component,
    declare,
    looped,
    messages,
    project,
    render_files,
    run_analysis,
    struct_type,
    types,
    value_member,
    write_tree,
)
from ddd import identity, loading
from ddd.addresses import load_address_map
from ddd.backends import weigh_addresses
from ddd.backends.c.literals import c_literal
from ddd.cli import EXIT_FINDINGS, main
from ddd.deliveries import load_dictionary
from ddd.diagnostics import Diagnostic, DiagnosticBag, Location, Severity, index_order
from ddd.ir import DICTIONARY_FORMAT, DataDictionary
from ddd.loading import load_workspace
from ddd.lsp.diagnostics import group_findings
from ddd.models import Datatype
from ddd.models.refusals import TOO_LARGE
from ddd.models.reserved import C11_HEADER_NAMES
from ddd.paths import resolve_path


def pointers(bag: DiagnosticBag) -> list[str]:
    """Where each finding of ``bag`` points inside its file."""
    return [d.location.pointer for d in bag if d.location is not None]


def enum_declaration(name: str, enum: str, **enumerators: int) -> dict[str, object]:
    return declare(
        "local",
        name,
        "uint8",
        conversion={"kind": "enum", "name": enum, "enumerators": enumerators},
    )


class TestGeneratedArtefactsAreCorrect:
    """A wrong artefact is the worst failure: it compiles, links and lies."""

    def test_matrix_dim_is_not_transposed(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "Blk", "uint8", kind="value_block", dimensions=[2, 3])
                ),
            },
        )
        assert dictionary is not None
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        assert "const uint8_t Blk[2][3]" in files["ddd_globals.h"]
        # a2l counts the fastest running index first, c declares it last.
        assert "MATRIX_DIM 3 2 1" in a2l_lines(files["P.a2l"])

    def test_int64_min_is_written_as_a_valid_literal(self) -> None:
        """'-9223372036854775808LL' negates a literal too large for any signed type."""
        assert c_literal(-(2**63), Datatype.SINT64) == "(-9223372036854775807LL - 1)"
        assert c_literal(-(2**63) + 1, Datatype.SINT64) == "-9223372036854775807LL"

    def test_a_64_bit_limit_keeps_every_digit(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "Big", "uint64")),
            },
        )
        assert dictionary is not None
        content = {f.path.name: f.content for f in render_files(dictionary, tree / "gen")}["P.a2l"]
        assert "18446744073709551615" in content  # not ...616, which a float would give

    def test_an_axis_input_quantity_is_never_left_dangling(self, tree: Path) -> None:
        """An unexported measurement is pulled back in by the axis that names it."""
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "Speed", "uint16", a2l={"export": False}),
                    declare("local", "Ax", "uint16", kind="axis", size=3, input="Speed"),
                ),
            },
        )
        assert dictionary is not None
        content = {f.path.name: f.content for f in render_files(dictionary, tree / "gen")}["P.a2l"]
        assert "/begin MEASUREMENT Speed" in content

    def test_a_description_cannot_end_the_comment_it_sits_in(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "local",
                        "X",
                        "uint8",
                        conversion={
                            "kind": "enum",
                            "name": "E",
                            "enumerators": [
                                {"name": "OFF", "value": 0, "description": "ends */ x"}
                            ],
                        },
                    ),
                    description="component */ int hijack; /*",
                ),
            },
        )
        assert dictionary is not None
        # Only the c files matter here: in the a2l the same text sits inside a quoted
        # string, where a comment marker is just two characters.
        for file in render_files(dictionary, tree / "gen"):
            if file.path.suffix in (".c", ".h"):
                assert "*/ int hijack" not in file.content
                assert "ends */ x" not in file.content

    def test_a_component_named_types_does_not_capture_the_shared_guard(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("types", declare("local", "X")),
            },
        )
        assert dictionary is not None
        files = {file.path.name: file.content for file in render_files(dictionary, tree / "gen")}
        assert "#ifndef DDD_COMPONENT_TYPES_H" in files["types.h"]
        assert "#ifndef DDD_TYPES_H" in files["ddd_types.h"]

    def test_a_template_directory_that_renders_nothing_is_refused(self, tree: Path) -> None:
        """Silence would look like a project with no variables; it is a missing template."""
        from ddd.backends import CBackend

        empty = tree / "templates"
        empty.mkdir()
        (empty / "_helper.jinja2").write_text("{% macro noop() %}{% endmacro %}", encoding="utf-8")
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        with pytest.raises(ValueError, match="no template to render"):
            CBackend(empty).generate(dictionary, tree / "gen")

    def loaded(self, tree: Path) -> DataDictionary:
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        return dictionary

    @pytest.mark.parametrize(
        ("text", "said"),
        [
            pytest.param(
                "{{ entry.const }}",
                "'.const' of a header entry was removed in 0.12.0 with --const-inputs: it said "
                "whether the option had added a const to the declaration, and the option is "
                "gone because a header that declares an input const while its definition is "
                "not leaves C's two declarations undefined. Use entry.line.",
                id="attribute",
            ),
            pytest.param(
                "{{ entry.variable.declaration(const=true) }}",
                "'declaration(const=...)' was removed in 0.12.0 with --const-inputs: the "
                "option is gone because a header that declares an input const while its "
                "definition is not leaves C's two declarations undefined. Call "
                "declaration() without it.",
                id="keyword",
            ),
            pytest.param(
                "{{ entry.variable.declaration(const=false) }}",
                "'declaration(const=...)' was removed in 0.12.0 with --const-inputs: the "
                "option is gone because a header that declares an input const while its "
                "definition is not leaves C's two declarations undefined. Call "
                "declaration() without it.",
                id="keyword-false",
            ),
        ],
    )
    def test_a_template_using_what_the_const_option_gave_is_told_so(
        self, tree: Path, text: str, said: str
    ) -> None:
        """Not as jinja's ``has no attribute 'const'`` or python's ``unexpected keyword``."""
        from ddd.backends import CBackend

        templates = tree / "templates"
        templates.mkdir()
        (templates / "{component}.h.jinja2").write_text(
            "{% for entry in header.inputs %}\n" + text + "\n{% endfor %}\n", encoding="utf-8"
        )
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X")),
                "b.ddd.json": component("B", declare("input", "X")),
            },
        )
        assert dictionary is not None
        with pytest.raises(ValueError) as caught:
            CBackend(templates).generate(dictionary, tree / "gen")
        assert str(caught.value) == (
            f"cannot render template '{{component}}.h.jinja2' for component 'B', line 2: {said}"
        )

    def test_a_template_directory_that_is_not_there_says_so(self, tree: Path) -> None:
        """A path nobody created and a directory holding the wrong files are two different
        mistakes with two different answers; reported as an empty one, the author reads the
        advice about helper templates and goes looking for a template that is not the
        problem."""
        from ddd.backends import CBackend

        dictionary = self.loaded(tree)
        missing = tree / "nowhere"
        with pytest.raises(ValueError) as caught:
            CBackend(missing).generate(dictionary, tree / "gen")
        assert str(caught.value).startswith(f"no template directory at '{missing.as_posix()}'")
        assert "ddd templates-dir" in str(caught.value)

    def test_a_template_directory_that_is_a_file_says_so(self, tree: Path) -> None:
        """``-t`` pointed at one template rather than at the directory holding it."""
        from ddd.backends import CBackend

        dictionary = self.loaded(tree)
        single = tree / "ddd_globals.c.jinja2"
        single.write_text("/* nothing */\n", encoding="utf-8")
        with pytest.raises(ValueError) as caught:
            CBackend(single).generate(dictionary, tree / "gen")
        assert str(caught.value).startswith(f"'{single.as_posix()}' is not a directory")
        assert "ddd templates-dir" in str(caught.value)


class TestNamesThatWouldNotCompile:
    def test_an_enum_and_its_enumerators_are_screened(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", enum_declaration("X", "switch", case=0, default=1)),
            },
        )
        assert checks(bag).count("reserved-identifier") == 3

    def test_identifiers_from_stdint_are_reserved_too(self, tree: Path) -> None:
        """ddd_types.h includes <stdint.h>, so 'uint16_t uint16_t;' has to be refused."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "uint16_t", "uint16")),
            },
        )
        assert "reserved-identifier" in checks(bag)

    def test_a_name_of_the_c_library_meets_its_declaration_in_a_source_including_both(
        self, tree: Path
    ) -> None:
        """1:M3: why a name of the C library is refused at file scope. With the check relaxed, a
        variable called ``time`` is generated, its header compiles alone, and a source including
        ``<time.h>`` beside it stops: the name is declared twice, as two kinds of thing."""
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "time")),
            },
            severities=("reserved-identifier=ignore",),
        )
        assert checks(bag) == []
        assert dictionary is not None
        directory = tree / "gen"
        directory.mkdir()
        for file in render_files(dictionary, directory, emit_a2l=False):
            (directory / file.path.name).write_text(file.content, encoding="utf-8")
        alone = compiled(
            directory, '#include "A.h"\nunsigned char read_it(void) { return time; }\n'
        )
        assert alone.returncode == 0, alone.stderr
        both = compiled(directory, '#include <time.h>\n#include "A.h"\n')
        assert both.returncode != 0
        assert "redeclared as different kind of symbol" in both.stderr

    def test_two_enums_may_not_contribute_the_same_enumerator(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    enum_declaration("X", "StateA_t", STATE_OFF=0),
                    enum_declaration("Y", "StateB_t", STATE_OFF=4),
                ),
            },
        )
        assert "name-collision" in checks(bag)

    def test_a_variable_may_not_share_a_name_with_an_enumerator(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    enum_declaration("X", "StateA_t", Ready=1),
                    declare("local", "Ready", "uint8"),
                ),
            },
        )
        assert "name-collision" in checks(bag)

    def test_a_variable_may_not_share_a_name_with_an_enum(self, tree: Path) -> None:
        """The enum becomes a typedef name, which c keeps with the variables at file scope."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    enum_declaration("X", "State", STATE_OFF=0),
                    declare("local", "State", "uint8"),
                ),
            },
        )
        assert "name-collision" in checks(bag)
        assert "typedef name" in messages(bag)

    def test_components_differing_only_in_case_ask_for_one_header(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("Sensor", declare("local", "X")),
                "b.ddd.json": component("SENSOR", declare("local", "Y")),
            },
        )
        assert "name-collision" in checks(bag)
        assert "same generated header" in messages(bag)

    @pytest.mark.parametrize("name", ["stdint", "StdBool", "Signal", "MATH", "time", "Assert"])
    def test_a_component_named_after_a_c_library_header_takes_its_place(
        self, tree: Path, name: str
    ) -> None:
        """``<name>.h`` is generated into a directory ahead of the system's on the include
        path, and a case insensitive disk reads it for the library's header whatever the case."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(name, declare("local", "X")),
            },
        )
        assert checks(bag) == ["name-collision"]
        assert f"component '{name}' generates the header '{name}.h'" in messages(bag)
        assert f"the C library's <{name.lower()}.h>" in messages(bag)
        assert pointers(bag) == ["component.name"]

    def test_the_c11_headers_are_the_29_of_its_clause_7_1_2(self) -> None:
        """Spelled out from the clause, so that a misspelling of one leaves it free to take."""
        clause = {
            "assert",
            "complex",
            "ctype",
            "errno",
            "fenv",
            "float",
            "inttypes",
            "iso646",
            "limits",
            "locale",
            "math",
            "setjmp",
            "signal",
            "stdalign",
            "stdarg",
            "stdatomic",
            "stdbool",
            "stddef",
            "stdint",
            "stdio",
            "stdlib",
            "stdnoreturn",
            "string",
            "tgmath",
            "threads",
            "time",
            "uchar",
            "wchar",
            "wctype",
        }
        assert clause == C11_HEADER_NAMES
        assert len(C11_HEADER_NAMES) == 29

    def test_a_component_named_after_a_header_that_is_not_the_librarys_is_free(
        self, tree: Path
    ) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("Com", declare("local", "X")),
                "b.ddd.json": component("Timer", declare("local", "Y")),
            },
        )
        assert checks(bag) == []

    @pytest.mark.parametrize(
        ("header", "name"),
        [
            ("driver.h", "driver"),
            ("<driver.h>", "Driver"),
            ("Driver.H", "driver"),
            ("./driver.h", "driver"),
            ("<././Driver.h>", "DRIVER"),
        ],
    )
    def test_a_component_named_after_an_external_header_takes_its_place(
        self, tree: Path, header: str, name: str
    ) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": types(
                    {"type": "external", "name": "Dr_t", "header": header},
                    struct_type("S_t", value_member("raw", typename="Dr_t")),
                ),
                "a.ddd.json": component(name, declare("local", "X", typename="S_t")),
            },
        )
        assert checks(bag) == ["name-collision"]
        assert f"component '{name}' generates the header '{name}.h'" in messages(bag)
        assert f"the header external type 'Dr_t' is included from ({header})" in messages(bag)
        assert [note for d in bag for note, _ in d.notes] == ["external type declared here"]
        assert [where.pointer for d in bag for _, where in d.notes if where is not None] == [
            "types[0].header"
        ]
        assert "ahead of the system's" in messages(bag)

    def test_an_external_header_in_a_directory_is_no_bare_name(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": types(
                    {"type": "external", "name": "Dr_t", "header": "vendor/driver.h"},
                    struct_type("S_t", value_member("raw", typename="Dr_t")),
                ),
                "a.ddd.json": component("driver", declare("local", "X", typename="S_t")),
            },
        )
        assert checks(bag) == []

    @pytest.mark.parametrize("name", ["NUL", "Con", "aux", "COM1", "lpt9", "PRN"])
    def test_a_component_named_after_a_windows_device_is_refused(
        self, tree: Path, name: str
    ) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(name, declare("local", "X")),
            },
        )
        assert checks(bag) == ["name-collision"]
        assert f"component '{name}' is named after the Windows device {name.upper()}" in (
            messages(bag)
        )
        assert pointers(bag) == ["component.name"]

    @pytest.mark.parametrize("name", ["NUL", "com2"])
    def test_a_project_named_after_a_windows_device_is_refused(self, tree: Path, name: str) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(name, "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert checks(bag) == ["name-collision"]
        assert f"project '{name}' is named after the Windows device {name.upper()}" in (
            messages(bag)
        )
        assert pointers(bag) == ["project.name"]

    def test_a_sub_project_named_after_a_windows_device_is_refused_too(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("Main", "sub/project.ddd.json"),
                "sub/project.ddd.json": project("NUL", "a.ddd.json"),
                "sub/a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert checks(bag) == ["name-collision"]
        assert "project 'NUL' is named after the Windows device NUL" in messages(bag)
        assert [d.location.path.name for d in bag if d.location is not None] == ["project.ddd.json"]
        assert [d.location.path.parent.name for d in bag if d.location is not None] == ["sub"]

    def test_a_name_merely_like_a_device_is_free(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("Console", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("com10", declare("local", "X")),
                "b.ddd.json": component("Null", declare("local", "Y")),
            },
        )
        assert checks(bag) == []

    def test_a_project_can_relax_the_name_of_a_device(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("NUL", declare("local", "X")),
            },
            severities=["name-collision=warning"],
        )
        assert [d.severity.value for d in bag] == ["warning"]

    def test_an_enumerator_has_to_fit_into_an_int(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "local",
                        "X",
                        "uint64",
                        conversion={
                            "kind": "enum",
                            "name": "E",
                            "enumerators": {"BIG": 5_000_000_000},
                        },
                    ),
                ),
            },
        )
        assert "do not fit into a c 'int'" in messages(bag)


class TestVerdictsThatWereWrong:
    def test_an_enum_documented_on_one_side_only_is_not_a_mismatch(self, tree: Path) -> None:
        """The two spellings the format offers cannot carry the same information."""
        spelled_out = declare(
            "input",
            "S",
            "uint8",
            conversion={
                "kind": "enum",
                "name": "E",
                "enumerators": [{"name": "OFF", "value": 0, "description": "off"}],
            },
        )
        shorthand = declare(
            "output",
            "S",
            "uint8",
            conversion={"kind": "enum", "name": "E", "enumerators": {"OFF": 0}},
        )
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", shorthand),
                "b.ddd.json": component("B", spelled_out),
            },
        )
        assert "definition-mismatch" not in checks(bag)

    def test_the_generated_enum_does_not_depend_on_the_include_order(self, tree: Path) -> None:
        documented = declare(
            "output",
            "S",
            "uint8",
            conversion={
                "kind": "enum",
                "name": "E",
                "enumerators": [{"name": "OFF", "value": 0, "description": "documented"}],
            },
        )
        bare = declare(
            "input",
            "S",
            "uint8",
            conversion={"kind": "enum", "name": "E", "enumerators": {"OFF": 0}},
        )
        files = {
            "a.ddd.json": component("A", documented),
            "b.ddd.json": component("B", bare),
        }
        forwards, _ = run_analysis(
            tree / "one", {**files, "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json")}
        )
        backwards, _ = run_analysis(
            tree / "two", {**files, "project.ddd.json": project("P", "b.ddd.json", "a.ddd.json")}
        )
        assert forwards is not None and backwards is not None
        assert forwards.enums == backwards.enums
        assert forwards.enums[0].enumerators[0].description == "documented"

    def test_a_consumer_may_leave_the_limits_to_the_producer(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "X", "uint8", limits={"min": 0, "max": 100})
                ),
                "b.ddd.json": component("B", declare("input", "X", "uint8")),
            },
        )
        assert "definition-mismatch" not in checks(bag)

    def test_disagreeing_a2l_blocks_are_reported(self, tree: Path) -> None:
        """How the object is displayed: two *stated* format strings cannot both be used."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "X", "uint8", a2l={"format": "%4.1"})
                ),
                "b.ddd.json": component(
                    "B", declare("input", "X", "uint8", a2l={"format": "%8.3"})
                ),
            },
        )
        assert "storage-mismatch" in checks(bag)
        assert "a2l format: '%8.3' != '%4.1'" in messages(bag)

    def test_an_unstated_a2l_block_defers_to_whoever_states_one(self, tree: Path) -> None:
        """Only a consumer stating something else is told so (SPEC 3.3.1.3).

        A consumer that simply omits the block, or one of its keys, is not disagreeing with
        the producer's presentation, so there is nothing to warn about.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "X",
                        "uint8",
                        a2l={"format": "%8.3", "display_identifier": "Xd"},
                    ),
                ),
                "b.ddd.json": component("B", declare("input", "X", "uint8")),
            },
        )
        assert "storage-mismatch" not in checks(bag)

    def test_a_consumer_stating_only_export_is_not_disagreeing(self, tree: Path) -> None:
        """Export is combined, not ranked, so stating it alone leaves nothing to mismatch."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "X", "uint8", a2l={"format": "%8.3"})
                ),
                "b.ddd.json": component("B", declare("input", "X", "uint8", a2l={"export": True})),
            },
        )
        assert "storage-mismatch" not in checks(bag)

    def test_any_component_may_ask_for_the_a2l_and_none_may_veto_that(self, tree: Path) -> None:
        """Which signals a calibration engineer needs is not the producer's to decide alone.

        An object missing from the a2l costs somebody a measurement they cannot take; one
        nobody looks at costs a longer file. So asking wins over declining.
        """
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "X", "uint8", a2l={"export": False})
                ),
                "b.ddd.json": component("B", declare("input", "X", "uint8", a2l={"export": True})),
            },
        )
        assert checks(bag) == []
        assert dictionary is not None
        assert dictionary.by_name["X"].a2l.export is True

    def test_a_producer_can_still_keep_an_object_out_of_the_a2l(self, tree: Path) -> None:
        """The opt-out that existed before consumers could ask; two examples rely on it."""
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "X", "uint8", a2l={"export": False})
                ),
                "b.ddd.json": component("B", declare("input", "X", "uint8")),
            },
        )
        assert dictionary is not None
        assert dictionary.by_name["X"].a2l.export is False

    def test_a_comparison_of_two_different_projects_says_so(self, tree: Path) -> None:
        from ddd.compare import compare

        one, _ = run_analysis(
            tree / "one",
            {
                "project.ddd.json": project("Alpha", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        two, _ = run_analysis(
            tree / "two",
            {
                "project.ddd.json": project("Beta", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert one is not None and two is not None
        bag = DiagnosticBag()
        compare(one, two, bag)
        assert "project-mismatch" in checks(bag)

    def test_wrapping_an_unconditional_object_reads_as_a_loss(self, tree: Path) -> None:
        from ddd.compare import compare

        always, _ = run_analysis(
            tree / "one",
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        guarded, _ = run_analysis(
            tree / "two",
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", condition="defined(F)")),
            },
        )
        assert always is not None and guarded is not None
        bag = DiagnosticBag()
        compare(always, guarded, bag)
        assert "now absent from every build" in messages(bag)

        other = DiagnosticBag()
        compare(guarded, always, other)
        assert "now present in every build" in messages(other)

        both = DiagnosticBag()
        third, _ = run_analysis(
            tree / "three",
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", condition="defined(G)")),
            },
        )
        assert third is not None
        compare(guarded, third, both)
        assert "builds it is present in have changed" in messages(both)

    def test_changed_a2l_names_only_what_differs(self, tree: Path) -> None:
        """Rendering the whole record made one change read as several."""
        from ddd.compare import compare

        def delivery(where: str, **a2l: object) -> object:
            dictionary, _ = run_analysis(
                tree / where,
                {
                    "project.ddd.json": project("P", "a.ddd.json"),
                    "a.ddd.json": component(
                        "A", declare("local", "Gain", "uint8", **({"a2l": a2l} if a2l else {}))
                    ),
                },
            )
            return dictionary

        plain = delivery("one")
        named = delivery("two", display_identifier="FiltGain")
        assert plain is not None and named is not None

        bag = DiagnosticBag()
        compare(plain, named, bag)
        assert "display_identifier: none -> 'FiltGain'" in messages(bag)
        assert "export" not in messages(bag)  # it did not change, so it is not mentioned

        back = DiagnosticBag()
        compare(named, plain, back)
        assert "display_identifier: 'FiltGain' -> none" in messages(back)

    def test_findings_of_one_file_are_ordered_by_declaration(self) -> None:
        bag = DiagnosticBag()
        for index in (10, 2):
            bag.add("schema", "x", Location(Path("a.ddd.json"), f"component.interface[{index}]"))
        assert [d.location.pointer for d in bag.sorted if d.location] == [
            "component.interface[2]",
            "component.interface[10]",
        ]


class TestInputTheToolMustSurvive:
    """Every one of these used to end the run with a traceback or a silent pass."""

    def test_nan_is_refused(self, tree: Path) -> None:
        (tree / "a.ddd.json").write_text(
            '{"component": {"name": "A", "interface": [{"scope": "local", "definition": '
            '{"name": "X", "datatype": "uint16", "limits": {"min": NaN, "max": 10}}}]}}',
            encoding="utf-8",
        )
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        assert "not valid json" in messages(bag)

    def test_a_literal_that_overflows_to_infinity_is_refused(self, tree: Path) -> None:
        """`1e400` is well formed json, and python reads it as inf: the models catch it.

        Everything the definition needs is written out - `kind` and `volatile` included -
        because a definition missing either fails on the discriminator before a number is
        read at all, and the finding is then `Field required` at `definition.kind`. That is a
        `schema` finding too, so a test asserting the identifier alone on an incomplete payload
        stays green with the infinity refusal deleted. The pointer and the phrase below are what
        only the refusal produces.
        """
        (tree / "a.ddd.json").write_text(
            '{"component": {"name": "A", "interface": [{"scope": "local", "definition": '
            '{"name": "X", "kind": "measurement", "volatile": false, "datatype": "float64", '
            '"conversion": {"factor": 1e400}}}]}}',
            encoding="utf-8",
        )
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        assert checks(bag) == ["schema"]
        assert [d.location.pointer for d in bag.sorted if d.location] == [
            "component.interface[0].definition.conversion.factor"
        ]
        assert [d.message for d in bag] == [TOO_LARGE]

    def test_a_file_that_is_not_utf8(self, tree: Path) -> None:
        (tree / "a.ddd.json").write_bytes(b"\xff\xfe{ not utf 8")
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        assert "is not valid utf-8" in messages(bag)

    def test_a_byte_order_mark_is_accepted(self, tree: Path) -> None:
        (tree / "a.ddd.json").write_bytes(
            b"\xef\xbb\xbf" + json.dumps(component("A", declare("local", "X"))).encode()
        )
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is not None

    def test_a_file_too_large_to_hold_in_memory_is_a_finding(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A log a careless include pattern matched, larger than the memory left.

        ``MemoryError`` was the one failure of the read that reached the caller as a
        traceback, where everything else it can do - missing, unreadable, not utf-8, a
        directory - is a located finding and the run goes on to the rest of the tree.
        """
        write_tree(tree, {"a.ddd.json": component("A", declare("local", "X"))})
        reading = Path.read_bytes

        def refusing(self: Path) -> bytes:
            if self.name == "a.ddd.json":
                raise MemoryError
            return reading(self)

        monkeypatch.setattr(Path, "read_bytes", refusing)
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        assert checks(bag) == ["file-not-found"]
        assert "is too large to read" in messages(bag)

    def test_a_file_whose_text_is_too_large_to_hold_is_a_finding_too(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Its bytes held and the text they decode to not: the read is two steps, the bytes
        and then their text, and either can run out of memory."""
        write_tree(tree, {"a.ddd.json": component("A", declare("local", "X"))})

        def refusing(*args: Any, **kwargs: Any) -> Any:
            raise MemoryError

        monkeypatch.setattr(loading, "TextIOWrapper", refusing)
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        assert checks(bag) == ["file-not-found"]
        assert "is too large to read" in messages(bag)

    def test_a_parser_that_gives_up_on_depth_says_so(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """How deep is too deep belongs to the interpreter, and it moves.

        Python 3.12 and 3.13 give up a few thousand levels down; 3.14 reads a hundred
        thousand without pausing. What has to hold on every one of them is that the parser
        giving up is a finding rather than the traceback it used to be - so the refusal is
        asked for here rather than waited for.
        """

        def giving_up(*args: Any, **kwargs: Any) -> Any:
            raise RecursionError

        write_tree(tree, {"a.ddd.json": component("A", declare("local", "X"))})
        monkeypatch.setattr(json, "loads", giving_up)
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        assert checks(bag) == ["json-syntax"]
        assert "nested too deeply" in messages(bag)

    def test_json_nested_beyond_what_python_can_read(self, tree: Path) -> None:
        """Deeper than any description, and refused rather than survived by accident.

        Which finding it earns is the interpreter's: ``json-syntax`` where the parser gives
        up on the depth, ``file-kind`` where it reads the document and meets the list at the
        top of it. The load fails with one of them, and with no traceback, either way.
        """
        (tree / "a.ddd.json").write_text("[" * 20_000 + "]" * 20_000, encoding="utf-8")
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        assert checks(bag) in (["json-syntax"], ["file-kind"]), messages(bag)

    def test_a_dumped_dictionary_nested_beyond_what_python_can_read(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Neither side of this comparison names a project or a component, so both reach
        the dictionary reader through ``_holds_a_description``'s own sniff - which used to
        run ``json.loads`` unguarded and end the run with an uncaught ``RecursionError``
        before ``load_dictionary`` ever had a chance to report anything.

        Which finding each side earns is the interpreter's, as above: too deep to read where
        the parser gives up, a list where the top level should be an object where it does
        not. The run ends in findings on stderr and in no traceback on either.
        """
        deep = "[" * 100_000 + "]" * 100_000
        (tree / "baseline.json").write_text(deep, encoding="utf-8")
        (tree / "candidate.json").write_text(deep, encoding="utf-8")
        code = main(["compare", str(tree / "baseline.json"), str(tree / "candidate.json")])
        captured = capsys.readouterr()
        assert code == EXIT_FINDINGS
        assert "baseline.json: error[" in captured.err
        assert "candidate.json: error[" in captured.err
        assert "Traceback" not in captured.err
        assert "Traceback" not in captured.out

    def test_assigning_ids_to_a_document_nested_beyond_what_python_can_read(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``ddd id --assign`` delegates its parse to ``Document``, which used to catch
        only ``ValueError`` - so a ``RecursionError`` from a document nested this deeply
        ended the run instead of being reported the way any other unparsable file is.

        Which reason the line gives is the interpreter's, as the loader's finding is above:
        too deep to read where the parser gives up on the depth, and nowhere to point where
        it reads the document and the scanner that locates positions gives up instead. Python
        3.14 bounds its parser by the thread's stack alone, so a hundred thousand levels are
        read on a machine whose stack holds them and refused on one whose stack does not. The
        file is skipped with a reason, and no traceback, either way; the test below and the
        scanner's own test after it pin each reason on every machine.
        """
        (tree / "a.ddd.json").write_text("[" * 100_000 + "]" * 100_000, encoding="utf-8")
        code = main(["id", "--assign", str(tree / "a.ddd.json")])
        captured = capsys.readouterr()
        assert code == EXIT_FINDINGS
        skipped = {
            f"{tree / 'a.ddd.json'}: not readable as json ({reason}), skipped"
            for reason in (loading.NESTED_TOO_DEEPLY, identity.NOWHERE_TO_POINT)
        }
        assert captured.err.splitlines()[0] in skipped, captured.err
        assert captured.err.splitlines()[1:] == ["wrote 0 ids"]
        assert "Traceback" not in captured.err
        assert "Traceback" not in captured.out

    def test_assigning_ids_where_the_parser_gives_up_on_depth_says_so(
        self,
        tree: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """The loader's reason, too deep to read, asked for rather than waited for, as the
        loader's own finding is: what the parser does at a hundred thousand levels moves with
        the interpreter and its stack, and what has to hold wherever it gives up is that
        ``ddd id`` says so and leaves the file as it was, a declaration it would have stamped
        included."""

        def giving_up(*args: Any, **kwargs: Any) -> Any:
            raise RecursionError

        write_tree(tree, {"a.ddd.json": component("A", declare("output", "X"))})
        before = (tree / "a.ddd.json").read_bytes()
        monkeypatch.setattr(json, "loads", giving_up)
        code = main(["id", "--assign", str(tree / "a.ddd.json")])
        captured = capsys.readouterr()
        assert code == EXIT_FINDINGS
        said = f"not readable as json ({loading.NESTED_TOO_DEEPLY}), skipped"
        assert captured.err.splitlines() == [f"{tree / 'a.ddd.json'}: {said}", "wrote 0 ids"]
        assert (tree / "a.ddd.json").read_bytes() == before

    def test_a_document_python_can_read_but_the_scanner_cannot_has_no_spans(self) -> None:
        """The scan sat outside the guard, which covered ``json.loads`` alone - and the
        scanner recurses two frames per level where the parser recurses less, so between
        about five hundred and three thousand levels python read the document and the scanner
        died on it. A document nobody can point into answers every question with nothing,
        which is what the callers already read an unparsable one as."""
        from ddd.ranges import Document

        text = "[" * 600 + "]" * 600
        assert json.loads(text) is not None
        document = Document(text)
        assert document.data is None
        assert document.range_of("")["start"] == {"line": 0, "character": 0}

    def test_assigning_ids_to_a_document_deeper_than_the_scanner_walks(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Reported as a file it cannot read, which is a sentence somebody can act on, rather
        than as the ``RecursionError`` traceback that used to end the run."""
        (tree / "a.ddd.json").write_text("[" * 600 + "]" * 600, encoding="utf-8")
        code = main(["id", "--assign", str(tree / "a.ddd.json")])
        captured = capsys.readouterr()
        assert code == EXIT_FINDINGS
        said = f"not readable as json ({identity.NOWHERE_TO_POINT}), skipped"
        assert f"{tree / 'a.ddd.json'}: {said}" in captured.err
        assert "Traceback" not in captured.err + captured.out

    def test_a_non_utf8_compare_candidate_is_a_finding_not_a_usage_error(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``_holds_a_description`` used to raise the bare ``UnicodeDecodeError`` its own
        read hit, which is a ``ValueError`` that ``main`` already catches - so the file was
        refused as a usage error (exit 2) instead of the located finding every other
        unreadable file gets."""
        write_tree(tree, {"a.ddd.json": component("A", declare("local", "X"))})
        (tree / "candidate.json").write_bytes(b"\xff\xfe\x00")
        code = main(["compare", str(tree / "a.ddd.json"), str(tree / "candidate.json")])
        captured = capsys.readouterr()
        assert code == EXIT_FINDINGS
        assert "json-syntax" in captured.err
        assert "not valid utf-8" in captured.err
        assert "Traceback" not in captured.err
        assert "Traceback" not in captured.out

    def test_a_key_that_looks_numeric_does_not_break_the_pointer_sort(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``str.isdigit`` is true of a superscript two, which ``int`` refuses; sorting the
        findings of this file by pointer used to raise that bare ``ValueError`` - which
        ``main`` already catches - so the file was refused as a usage error (exit 2) instead
        of reporting the extra key it actually has."""
        document = component("A", declare("local", "X"))
        document["²"] = 1
        write_tree(tree, {"a.ddd.json": document})
        code = main(["check", str(tree / "a.ddd.json"), "--standalone"])
        captured = capsys.readouterr()
        assert code == EXIT_FINDINGS
        assert "schema" in captured.err
        assert "Traceback" not in captured.err
        assert "Traceback" not in captured.out

    LONG_KEY = "x[" + "1" * 4301 + "]"
    """A key holding a bracketed run of more digits than ``int()`` reads, 4,300 by default."""

    @pytest.mark.parametrize("report", [[], ["--format", "json"]], ids=["text", "json"])
    def test_a_key_holding_a_long_bracketed_number_is_an_ordinary_finding(
        self, tree: Path, capsys: pytest.CaptureFixture[str], report: list[str]
    ) -> None:
        """17:M2. The pointer of the key read the bracketed run as an index, and sorting the
        findings by it handed the run to ``int()``, whose refusal - advice to raise python's own
        limit - ended the run as a usage error, exit 2 with nothing on stdout. A run longer than
        any index is text, and the key is the unknown key it is: named in the message, quoted
        and cut as a value is, at the object holding it, since no pointer spells it (17:M7)."""
        document = {"component": {"name": "A", "interface": [], self.LONG_KEY: 1}}
        write_tree(tree, {"a.ddd.json": document})
        code = main(["check", str(tree / "a.ddd.json"), "--standalone", *report])
        captured = capsys.readouterr()
        assert code == EXIT_FINDINGS
        assert "set_int_max_str_digits" not in captured.err + captured.out
        named = f'the key "{self.LONG_KEY[:56]}...: Extra inputs are not permitted (got: 1)'
        if report:
            (found,) = json.loads(captured.out)["diagnostics"]
            assert (found["check"], found["location"]["pointer"], found["message"]) == (
                "schema",
                "component",
                named,
            )
        else:
            assert f"#component: error[schema]: {named}" in captured.err

    def test_the_editor_files_a_finding_at_such_a_key(self, tree: Path) -> None:
        """``ddd lsp`` sorts a run's findings onto their files by the same key, and the file it
        opened went unpublished, the server reporting a defect of its own."""
        write_tree(
            tree, {"a.ddd.json": {"component": {"name": "A", "interface": [], self.LONG_KEY: 1}}}
        )
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        grouped: dict[Path, list[Diagnostic]] = {}
        group_findings(bag, tree / "a.ddd.json", grouped)
        assert [found.check for found in grouped[resolve_path(tree / "a.ddd.json")]] == ["schema"]

    @pytest.mark.parametrize(
        "condition",
        [
            "defined(X)\n#include <stdio.h>",
            "defined(A) /* c */",
            "defined(A) // c",
            "defined(A) ??/",
            "A &&",
            "1 +",
            "(A",
            "defined(A) defined(B)",
            "defined(",
        ],
    )
    def test_a_condition_cannot_carry_more_than_an_expression(
        self, tree: Path, condition: str
    ) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", condition=condition)),
            },
        )
        assert "schema" in checks(bag)

    @pytest.mark.parametrize(
        ("condition", "refused"),
        [
            (
                "defined(A)\n|| defined(B)",
                "a condition is a single expression and cannot contain a line break "
                '(got: "defined(A)\\n|| defined(B)")',
            ),
            (
                "defined(A)\r|| defined(B)",
                "a condition is a single expression and cannot contain a line break "
                '(got: "defined(A)\\r|| defined(B)")',
            ),
            ("defined(A) /* B", "a condition cannot contain '/*' (got: \"defined(A) /* B\")"),
            ("defined(A) */ B", "a condition cannot contain '*/' (got: \"defined(A) */ B\")"),
            ("defined(A) // B", "a condition cannot contain '//' (got: \"defined(A) // B\")"),
            ("defined(A) # B", "a condition cannot contain '#' (got: \"defined(A) # B\")"),
        ],
    )
    def test_each_thing_a_condition_cannot_contain_is_refused_in_its_own_words(
        self, tree: Path, condition: str, refused: str
    ) -> None:
        """Each of the six is refused by a rule of its own in
        ``_condition_is_a_single_expression``, and would be refused without that rule by the
        reading of the expression in ``_condition_problem``: a finding of the same check,
        ``schema``, in a sentence that starts ``a preprocessor refuses this condition:``. With
        one rule taken out, the check stays as it was and only the sentence changes, so the
        finding is asserted whole. A compiler does not refuse all six, written where the
        example templates write a condition. gcc, with ``-Wall -Wextra -Wpedantic``, compiles
        ``//`` without a word, reading what follows it as a comment. It compiles either break,
        a line feed or a carriage return, without a word only while the expression ahead of the
        break is false, which skips what follows the break: once that expression is true, what
        follows, here ``|| defined(B)``, is compiled as c and stops the build. Three of the six
        can reach a build unnoticed."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", condition=condition)),
            },
        )
        assert [(found.check, found.message) for found in bag] == [("schema", refused)]

    @pytest.mark.parametrize(
        ("condition", "refused"),
        [
            (
                "(<1)",
                "a preprocessor refuses this condition: '(' has no operand after it "
                '(got: "(<1)")',
            ),
            (
                '("a")',
                "a preprocessor refuses this condition: '\"a\"' is not valid in an '#if' "
                'expression (got: "(\\"a\\")")',
            ),
            ("(1)", None),
        ],
    )
    def test_a_condition_with_one_token_before_a_quote_or_an_angle_is_read_as_an_expression(
        self, tree: Path, condition: str, refused: str | None
    ) -> None:
        """A header name is read only after ``(`` and a word that takes one, so the lone ``(``
        of a condition that opens with it is no such word: what follows is read as a token,
        and refused as one."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", condition=condition)),
            },
        )
        assert [(found.check, found.message) for found in bag] == (
            [] if refused is None else [("schema", refused)]
        )

    def test_a_blank_condition_is_still_no_condition(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", condition="   ")),
            },
        )
        assert dictionary is not None
        assert dictionary.by_name["X"].condition is None

    def test_a_rooted_include_pattern_does_not_crash(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree, {"project.ddd.json": project("P", "/nowhere-at-all/*.ddd.json")}
        )
        assert "include-empty" in checks(bag)

    def test_an_a2l_format_string_has_to_look_like_one(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", a2l={"format": '%8.3" evil'})),
            },
        )
        assert "schema" in checks(bag)

    def test_an_address_outside_the_a2l_field_is_refused(self, tree: Path) -> None:
        """For a symbol the a2l states an address for: a negative value renders as
        ``0x-0000010`` and a wider one as a 33 bit literal, either of which makes the whole
        file unreadable."""
        write_tree(tree, {"map.json": {"X": -16}})
        with pytest.raises(ValueError, match="outside the range"):
            weigh_addresses(load_address_map(tree / "map.json"), ("X",), "map.json")
        write_tree(tree, {"wide.json": {"X": "0x1FFFFFFFF"}})
        with pytest.raises(ValueError, match="outside the range"):
            weigh_addresses(load_address_map(tree / "wide.json"), ("X",), "wide.json")

    def test_an_address_outside_it_is_kept_for_a_symbol_the_a2l_never_states(
        self, tree: Path
    ) -> None:
        """The documented recipe extracts every defined symbol of the image, which on a 64 bit
        host puts a hundred entries of the c runtime above 4 GB. None of them is formatted
        into the a2l, so refusing them failed every build after the first for entries nobody
        asked for; they stay in the map and are named in the ``address-missing`` note."""
        write_tree(tree, {"map.json": {"X": "0x1000", "___crt_xc_end__": "0x140009018"}})
        addresses = load_address_map(tree / "map.json")
        weigh_addresses(addresses, ("X",), "map.json")
        assert addresses == {"X": 0x1000, "___crt_xc_end__": 0x140009018}

    def test_an_address_map_that_is_not_json_names_the_file(self, tree: Path) -> None:
        """The bare json message says where inside the document; the reader's first question
        is which file, and the map is typically written by a tool nobody is watching."""
        (tree / "map.json").write_text("{ not json", encoding="utf-8")
        with pytest.raises(ValueError) as caught:
            load_address_map(tree / "map.json")
        assert "map.json" in str(caught.value)
        assert "is not valid json" in str(caught.value)

    @pytest.mark.parametrize("value", [12.5, None, [1]])
    def test_an_address_that_is_no_integer_is_told_the_rule(
        self, tree: Path, value: object
    ) -> None:
        """12.5 *is* a number, so 'not a number' left the actual rule unsaid."""
        write_tree(tree, {"map.json": {"X": value}})
        with pytest.raises(ValueError, match="address of 'X' is not an integer"):
            load_address_map(tree / "map.json")

    def test_control_characters_never_reach_an_a2l_string(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("local", "X", description="a\rb\tc", unit="d\x7fe")
                ),
            },
        )
        assert dictionary is not None
        content = {f.path.name: f.content for f in render_files(dictionary, tree / "gen")}["P.a2l"]
        assert "\r" not in content
        assert '"a b c"' in content

    def test_every_text_a_person_writes_reads_back_with_its_quotes_and_backslashes(
        self, tree: Path
    ) -> None:
        """A quote ends an a2l string and a backslash escapes what follows it, so both are
        escaped wherever the file quotes a description or a unit: read back, each text is the
        one written, the backslash it ends with included."""
        said = {
            "project": 'the "P" project \\',
            "component": 'the "A" component \\',
            "measurement": 'the "Speed" signal \\',
            "member": 'the "value" member \\',
            "axis": 'the "Ax" axis \\',
            "curve": 'the "C" curve \\',
            "unit": 'm"s\\',
        }
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project(
                    "P", "t.ddd.json", "a.ddd.json", description=said["project"]
                ),
                "t.ddd.json": types(
                    struct_type("Sample_t", value_member("value", description=said["member"]))
                ),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "local",
                        "Speed",
                        "uint16",
                        description=said["measurement"],
                        unit=said["unit"],
                    ),
                    declare(
                        "local",
                        "Ax",
                        "uint16",
                        kind="axis",
                        size=3,
                        input="Speed",
                        description=said["axis"],
                    ),
                    declare(
                        "local", "C", "uint8", kind="curve", axis="Ax", description=said["curve"]
                    ),
                    declare("local", "S", typename="Sample_t"),
                    description=said["component"],
                ),
            },
        )
        assert dictionary is not None, [d.render() for d in bag]
        content = {f.path.name: f.content for f in render_files(dictionary, tree / "gen")}["P.a2l"]

        def described(keyword: str) -> dict[str, str]:
            """Each block of ``keyword`` by its name, with its first string, the description."""
            return {block.name: block.strings[0] for block in a2l_blocks(content, keyword)}

        for keyword in ("PROJECT", "HEADER", "MODULE"):
            assert [block.strings[0] for block in a2l_blocks(content, keyword)] == [said["project"]]
        assert described("GROUP") == {"A": said["component"]}
        assert described("MEASUREMENT") == {"Speed": said["measurement"], "S.value": said["member"]}
        assert described("AXIS_PTS") == {"Ax": said["axis"]}
        assert described("CHARACTERISTIC") == {"C": said["curve"]}
        # A conversion states its long identifier, its format and its unit, in that order.
        (conversion,) = a2l_blocks(content, "COMPU_METHOD")
        description, _, unit = conversion.strings
        assert (description, unit) == (f"physical value in {said['unit']}", said["unit"])

    def test_more_dimensions_than_the_a2l_version_can_carry(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "X", "uint8", kind="value_block", dimensions=[2, 2, 2, 2]),
                ),
            },
        )
        assert "a2l-unrepresentable" in checks(bag)

    def hyper_member(self, **member_extra: object) -> dict[str, object]:
        """A structure whose member needs one dimension more than MATRIX_DIM has."""
        return {
            "types": [
                {
                    "type": "struct",
                    "name": "S_t",
                    "members": [
                        {
                            "name": "hyper",
                            "member": "value",
                            "datatype": "uint8",
                            "conversion": {},
                            "dimensions": [2, 2, 2, 2],
                            **member_extra,
                        }
                    ],
                }
            ]
        }

    def test_more_dimensions_on_a_member_than_the_a2l_version_can_carry(self, tree: Path) -> None:
        """The member is an a2l object of its own, so it gets the warning a plain object with
        too many dimensions gets; it used to get a four entry MATRIX_DIM silently."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": self.hyper_member(),
                "a.ddd.json": component("A", declare("local", "X", typename="S_t")),
            },
        )
        assert "a2l-unrepresentable" in checks(bag)
        assert "member 'hyper' of structure 'S_t' has 4 dimensions" in messages(bag)

    def test_a_member_kept_out_of_the_a2l_raises_no_dimension_warning(self, tree: Path) -> None:
        """The warning is about the file the member reaches; a member that reaches none has
        nothing to be unrepresentable in."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": self.hyper_member(a2l={"export": False}),
                "a.ddd.json": component("A", declare("local", "X", typename="S_t")),
            },
        )
        assert "a2l-unrepresentable" not in checks(bag)

    def test_an_instance_kept_out_of_the_a2l_raises_no_dimension_warning(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": self.hyper_member(),
                "a.ddd.json": component(
                    "A", declare("local", "X", typename="S_t", a2l={"export": False})
                ),
            },
        )
        assert "a2l-unrepresentable" not in checks(bag)


class TestWhatABuildSystemIsTold:
    def test_a_rejected_file_is_still_a_source(self, tree: Path) -> None:
        """A file read and then rejected still belongs to the dependency list.

        Otherwise the build never re-runs DDD when somebody fixes it, and the fix appears to
        change nothing.
        """
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "c/*.ddd.json"),
                "c/a.ddd.json": component("Same", declare("output", "X")),
                "c/b.ddd.json": component("Same", declare("input", "X")),
            },
        )
        bag = DiagnosticBag()
        workspace = load_workspace(tree / "project.ddd.json", bag)
        assert workspace is not None
        assert "duplicate-component" in checks(bag)  # b was read, and rejected
        names = {path.name for path in workspace.sources()}
        assert names == {"project.ddd.json", "a.ddd.json", "b.ddd.json"}

    def test_a_file_that_is_not_even_json_is_still_a_source(self, tree: Path) -> None:
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "c/*.ddd.json"),
                "c/broken.ddd.json": "{ not json",
            },
        )
        bag = DiagnosticBag()
        workspace = load_workspace(tree / "project.ddd.json", bag)
        assert workspace is not None
        assert "broken.ddd.json" in {path.name for path in workspace.sources()}


class TestOneMistakeIsOneFinding:
    def test_a_list_emptied_by_a_rejected_entry_is_not_reported_as_well(self, tree: Path) -> None:
        """pydantic drops the bad entry and then calls the list too short; one mistake.

        Written against a component's own ``constants``, a list that is still ``min_length=1``.
        It used to be a sections file's list, which may be empty now: pydantic says nothing
        more about that one, and this test went on passing there without exercising anything.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", constants=[{"name": "", "value": 1}]),
            },
        )
        assert len(bag) == 1
        assert "component.constants[0].name" in messages(bag)

    def test_a_list_that_was_written_empty_still_reports_itself(self, tree: Path) -> None:
        """Against the same list as the case above, for the same reason."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", constants=[]),
            },
        )
        assert "at least 1 item" in messages(bag)

    @staticmethod
    def _bad_init(tree: Path, init: Any) -> DiagnosticBag:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", dimensions=[2, 2], init=init)),
            },
        )
        return bag

    @pytest.mark.parametrize(
        ("written", "spelled"),
        [
            (None, "Input should be a number, a boolean or an array (got: null)"),
            ("x", 'Input should be a number, a boolean or an array (got: "x")'),
            ({}, "Input should be a number, a boolean or an array (got: {})"),
        ],
    )
    def test_a_mistake_inside_a_nested_init_is_one_finding_at_the_value(
        self, tree: Path, written: Any, spelled: str
    ) -> None:
        """The enclosing lists are not three mistakes, and they are not lists that should
        have been integers: each one holds the finding below it, which is the whole story."""
        bag = self._bad_init(tree, [[1, 2], [3, written]])
        assert len(bag) == 1, messages(bag)
        assert f"definition.init[1][1]: error[schema]: {spelled}" in messages(bag), messages(bag)

    def test_a_value_too_wide_for_64_bits_is_reported_where_it_is_written(self, tree: Path) -> None:
        """The real finding used to arrive behind 'init: should be a valid integer'."""
        bag = self._bad_init(tree, [[1, 2], [3, 2**64]])
        assert len(bag) == 1, messages(bag)
        assert "definition.init[1][1]: error[schema]:" in messages(bag), messages(bag)
        assert "does not fit 64 bits" in messages(bag), messages(bag)

    def test_two_mistakes_in_one_init_are_still_two_findings(self, tree: Path) -> None:
        bag = self._bad_init(tree, [[None, 2], [3, None]])
        assert len(bag) == 2, messages(bag)
        assert "definition.init[0][0]: error[schema]:" in messages(bag), messages(bag)
        assert "definition.init[1][1]: error[schema]:" in messages(bag), messages(bag)

    def test_a_whole_init_that_is_the_mistake_still_reports_itself(self, tree: Path) -> None:
        """Nothing is written under it, so there is no deeper finding to stand in for it."""
        bag = self._bad_init(tree, {"a": 1})
        assert len(bag) == 1, messages(bag)
        assert "definition.init: error[schema]:" in messages(bag), messages(bag)


class TestTheArchivedDictionary:
    def test_a_newer_format_is_refused_rather_than_misread(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        payload = json.loads(dictionary.model_dump_json())
        payload["format"] = DICTIONARY_FORMAT + 1
        (tree / "baseline.json").write_text(json.dumps(payload), encoding="utf-8")
        bag = DiagnosticBag()
        assert load_dictionary(tree / "baseline.json", bag) is None
        assert "use a newer DDD" in messages(bag)

    @pytest.mark.parametrize(
        "payload",
        [
            "{ not json at all",
            "[1, 2, 3]",
            '{"format": "two", "name": "P"}',
            '{"format": true, "name": "P"}',
        ],
        ids=["unparseable", "not-an-object", "format-not-a-number", "format-is-a-bool"],
    )
    def test_the_version_peek_judges_only_the_version(self, tree: Path, payload: str) -> None:
        """Anything else wrong with the document is left to the real validation.

        The peek runs before pydantic and on unvalidated json, so it has to keep its hands
        off everything it is not there to decide: a document that is not json, or not an
        object, or whose ``format`` is not a number it recognises, must come back with
        pydantic's located finding rather than with a complaint about the version.
        """
        (tree / "bad.json").write_text(payload, encoding="utf-8")
        bag = DiagnosticBag()
        load_dictionary(tree / "bad.json", bag)
        assert "use a newer DDD" not in messages(bag)

    def test_the_version_is_read_before_the_document_is_validated(self, tree: Path) -> None:
        """A newer dump carries unknown fields, and the contract forbids those.

        Validating first would answer 'extra inputs are not permitted', which says nothing
        about what actually happened.
        """
        (tree / "future.json").write_text(
            json.dumps(
                {
                    "format": DICTIONARY_FORMAT + 1,
                    "name": "P",
                    "objects": [{"name": "X", "kind": "measurement", "future_field": 1}],
                }
            ),
            encoding="utf-8",
        )
        bag = DiagnosticBag()
        assert load_dictionary(tree / "future.json", bag) is None
        assert "use a newer DDD" in messages(bag)
        assert "Extra inputs are not permitted" not in messages(bag)

    def dump(self, tree: Path) -> dict[str, Any]:
        """A dumped dictionary of a one-object project, as json a test can doctor."""
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        payload: dict[str, Any] = json.loads(dictionary.model_dump_json())
        return payload

    @pytest.mark.parametrize(
        "spelled",
        ["9", 9.0, 0, -3],
        ids=["text", "fractional", "zero", "negative"],
    )
    def test_a_format_that_is_not_a_version_is_refused(self, tree: Path, spelled: object) -> None:
        """The version gate compares a number, and the field coerced whatever it was given.

        ``"9"`` and ``9.0`` went past the gate - neither is an ``int``, so there was nothing
        to compare - and were then coerced to the 9 the gate exists to refuse, so a dictionary
        from a DDD that does not exist yet compared clean and "can replace". ``0`` and ``-3``
        are versions no DDD ever wrote.
        """
        payload = self.dump(tree)
        payload["format"] = spelled
        (tree / "baseline.json").write_text(json.dumps(payload), encoding="utf-8")
        bag = DiagnosticBag()
        assert load_dictionary(tree / "baseline.json", bag) is None
        assert checks(bag) == ["schema"], messages(bag)
        assert "format" in messages(bag)

    def test_a_duplicate_key_in_a_dump_is_refused_as_it_is_in_a_description(
        self, tree: Path
    ) -> None:
        """json lets an object spell one key twice and the last spelling wins silently.

        The description loader refuses it; the dictionary reader handed the text straight to
        pydantic, whose parser has no such hook, so a baseline carrying ``"name": "P",
        "name": "Q"`` read back as a delivery of a project called 'Q' and the comparison
        reported a project-mismatch against a file that says 'P' on the line above.
        """
        payload = self.dump(tree)
        text = json.dumps(payload)
        doctored = text.replace('"name": "P"', '"name": "P", "name": "Q"', 1)
        assert doctored != text
        (tree / "baseline.json").write_text(doctored, encoding="utf-8")
        bag = DiagnosticBag()
        assert load_dictionary(tree / "baseline.json", bag) is None
        assert checks(bag) == ["json-syntax"], messages(bag)
        assert "appears twice in one object" in messages(bag)

    def test_a_finding_inside_a_dumped_entry_names_the_entry(self, tree: Path) -> None:
        """A dump is validated without the document beside it, so every segment of a finding
        in it is judged by its shape: an index into a list is an index and not a union tag,
        and the entry that is wrong is named rather than the list holding it."""
        payload = self.dump(tree)
        payload["objects"][0]["name"] = 5
        (tree / "baseline.json").write_text(json.dumps(payload), encoding="utf-8")
        bag = DiagnosticBag()
        assert load_dictionary(tree / "baseline.json", bag) is None
        assert "baseline.json#objects[0].name: error[schema]" in messages(bag), messages(bag)

    def test_the_current_format_round_trips(self, tree: Path) -> None:
        dictionary, _ = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert dictionary is not None
        (tree / "baseline.json").write_text(dictionary.model_dump_json(), encoding="utf-8")
        bag = DiagnosticBag()
        reloaded = load_dictionary(tree / "baseline.json", bag)
        assert reloaded == dictionary


class TestTheRestOfTheEdges:
    """Paths that only a deliberate mistake reaches, and which must still be findings."""

    def test_two_explicit_and_different_limits_are_spelled_out(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "X", "uint8", limits={"min": 0, "max": 100})
                ),
                "b.ddd.json": component(
                    "B", declare("input", "X", "uint8", limits={"min": 0, "max": 50})
                ),
            },
        )
        assert "definition-mismatch" in checks(bag)
        assert "limits: [0, 50] != [0, 100]" in messages(bag)
        (finding,) = bag
        assert (finding.location.path.name, finding.location.pointer) == (
            "b.ddd.json",
            "component.interface[0].definition",
        )

    def test_a_path_the_system_cannot_represent(self, tree: Path) -> None:
        """Where such a path is refused differs by platform; the finding must not.

        linux rejects a NUL byte already in ``resolve()`` while Windows carries it as far as
        the read, so the loader has to survive both and report the same thing.
        """
        bag = DiagnosticBag()
        assert load_workspace(tree / "a\x00b.ddd.json", bag) is None
        assert "cannot read" in messages(bag)

    def test_an_include_through_a_loop_of_links_is_a_located_finding(self, tree: Path) -> None:
        """``ddd check`` ended here in a traceback on python 3.12, whose ``Path.resolve`` raises
        ``RuntimeError`` on a loop of links where 3.13's walks past it to a read that fails, a
        finding at the entry. Now the entry is resolved as far as it can be on every python, and
        the read's failure is that finding on all of them - its reason the system's own words.
        How far is the platform's: linux leaves the loop where it was written, and Windows walks
        one junction into it before giving up, so the finding names the entry as resolve_path
        reads it there."""
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "a.ddd.json", "loop/x.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        looped(tree / "loop", tree / "pool")
        through = tree / "loop" / "x.ddd.json"
        with pytest.raises(OSError) as refused:
            through.read_text(encoding="utf-8")
        bag = DiagnosticBag()
        load_workspace(tree / "p.ddd.json", bag)
        assert [(d.check, d.severity, d.location, d.message) for d in bag] == [
            (
                "file-not-found",
                Severity.ERROR,
                Location(tree / "p.ddd.json", "project.includes[1]"),
                f"cannot read '{resolve_path(through).as_posix()}': "
                f"{refused.value.strerror or refused.value}",
            )
        ]

    def test_a_path_refused_by_resolve_itself(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The other half of the platform split, forced so that both are tested everywhere.

        linux raises inside ``resolve()`` for a NUL byte and Windows does not, so whichever
        platform runs the suite would otherwise leave one of the two paths unexercised.
        """

        def refuse(self: Path, *args: object, **kwargs: object) -> Path:
            msg = "lstat: embedded null character in path"
            raise ValueError(msg)

        monkeypatch.setattr(Path, "resolve", refuse)
        bag = DiagnosticBag()
        assert load_workspace(tree / "a\x00b.ddd.json", bag) is None
        assert "cannot read" in messages(bag)

    def test_a_file_the_filesystem_refuses_to_open(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Permissions, a device that went away, a name this platform will not have.

        Forced rather than provoked with an odd file name: which names are illegal is itself
        platform specific, and this is about the handler, not about the name.
        """
        write_tree(tree, {"a.ddd.json": component("A", declare("local", "X"))})

        def refuse(self: Path) -> bytes:
            msg = "Input/output error"
            raise OSError(5, msg)

        monkeypatch.setattr(Path, "read_bytes", refuse)
        bag = DiagnosticBag()
        assert load_workspace(tree / "a.ddd.json", bag) is None
        assert "cannot read" in messages(bag)
        assert "Input/output error" in messages(bag)

    def test_a_pattern_the_platform_refuses_to_expand(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Platforms disagree about which patterns they accept; none may end the run."""

        def refuse(self: Path, pattern: str) -> object:
            msg = "Non-relative patterns are unsupported"
            raise NotImplementedError(msg)

        monkeypatch.setattr(Path, "glob", refuse)
        _, bag = run_analysis(tree, {"project.ddd.json": project("P", "*.ddd.json")})
        assert "include-empty" in checks(bag)
        assert "cannot expand pattern" in messages(bag)


class TestDiagnosticPlumbing:
    def test_a_severity_of_a_note_carrying_diagnostic_survives_a_copy(self) -> None:
        """`check --baseline` re-adds the baseline's errors; the notes must come along."""
        bag = DiagnosticBag()
        diagnostic = bag.add("schema", "bad", Location(Path("a.json")), notes=[("why", None)])
        assert isinstance(diagnostic, Diagnostic)
        assert diagnostic.severity is Severity.ERROR
        assert diagnostic.notes == (("why", None),)

    def test_a_pointer_index_sorts_as_a_number(self) -> None:
        assert index_order("a[10].b") > index_order("a[2].b")

    def test_a_bracketed_run_longer_than_any_index_sorts_as_text(self) -> None:
        """17:M2. As many digits as an index of a list can have - as ``sys.maxsize`` has - is an
        index; one more is text, and so is a run ``int()`` would refuse to read at all."""
        bound = len(str(sys.maxsize))
        longest = "9" * bound
        assert index_order(f"a[{longest}]") == ((True, "a"), (False, int(longest)))
        for text in (f"a[{longest}9]", "x[" + "1" * 4301 + "]"):
            assert index_order(text) == ((True, text),)

    def test_a_key_that_looks_numeric_still_sorts_as_text(self) -> None:
        """``str.isdigit`` is true of a superscript two, which ``int`` refuses; whether a
        part is an index has to come from its position in the split, not from this check."""
        assert "²".isdigit()
        with pytest.raises(ValueError, match="invalid literal"):
            int("²")
        assert index_order("²") == ((True, "²"),)


class TestBrokenInitPointers:
    def test_a_wrong_typed_element_of_a_nested_init_is_reported_without_crashing(
        self, tree: Path
    ) -> None:
        """pydantic tries every branch of the init union and names each one in the location;
        those names are not keys of the document, and a sort key built from them must not
        compare a list index with a branch name."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "V", kind="value_block", dimensions=[1, 2], init=[[1, "bad"]]),
                ),
            },
        )
        listed = bag.sorted
        assert listed and {diagnostic.check for diagnostic in listed} == {"schema"}
        pointers = [diagnostic.location.pointer for diagnostic in listed if diagnostic.location]
        assert pointers
        assert not any(pointer.endswith((".bool", ".int", ".float")) for pointer in pointers)


class TestTheA2lClosure:
    def test_an_object_pulled_into_the_a2l_by_a_reference_is_checked_for_its_size(
        self, tree: Path
    ) -> None:
        """The a2l backend pulls an axis into the file whatever its own export says, where an
        exported curve is over it; the size warning has to follow the same closure, not the
        object's own flag."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "local", "Ax", "uint16", kind="axis", size=70000, a2l={"export": False}
                    ),
                    declare("local", "Cv", "uint16", kind="curve", axis="Ax"),
                ),
            },
        )
        assert checks(bag) == ["a2l-unrepresentable"]
        assert "'Ax' has a dimension of 70000 elements, but the MaxAxisPoints" in messages(bag)

    def test_an_array_is_no_input_the_a2l_could_pull_in(self, tree: Path) -> None:
        """The dimension warning followed the closure for an input of four dimensions kept out of
        the file. An axis's input is a scalar now (7:M13): the array is refused as the input, the
        axis goes with it, and nothing pulls the array into the file, so it warns of nothing."""
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "M2", "uint8", dimensions=[2, 2, 2, 2], a2l={"export": False}),
                    declare("local", "Ax2", "uint16", kind="axis", size=4, input="M2"),
                ),
            },
        )
        assert checks(bag) == ["reference-kind"]
