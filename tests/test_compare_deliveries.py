"""One ``compare_deliveries``, which ``ddd compare``, ``ddd check --baseline`` and the Compare tab
all call, and so one verdict on one pair.

Were each caller to run its own copy of "compare, then the plugins' hooks, then the verdict", the
copies could disagree: the tab not counting the project's own errors, and saying "can replace" of a
candidate both commands exit 1 on. These tests put the three on one pair and hold them to one
answer.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any, ClassVar

import pytest

from conftest import build_record, component, declare, project, write_tree
from ddd.cli import EXIT_FINDINGS, EXIT_OK, EXIT_USAGE, main
from ddd.compare import renames
from ddd.deliveries import (
    Comparison,
    Reading,
    Refusal,
    compare_deliveries,
    read_baseline,
    read_dictionary,
    relaxations,
)
from ddd.diagnostics import DiagnosticBag, Location, Severity, SeverityPolicy
from ddd.gui.api import Api
from ddd.gui.session import Session
from ddd.lsp.diagnostics import run_project
from ddd.plugins import CompareContext, Plugin, PluginError
from test_gui_api import Reply, get, posix
from test_plugins import (
    DOUBLING,
    DRAWN,
    MARKING_PLUGIN,
    MEDDLING,
    SETTINGS_PLUGIN,
    SKIPPED,
    naming_the_marker,
    ran,
    write_plugin,
)

CLEAN: dict[str, object] = {
    "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
    "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
    "b.ddd.json": component("B", declare("input", "Speed", unit="rpm")),
}
"""A project with nothing to report: the baseline every case below is compared against, and the
candidate each of them changes in one place."""


def _without(files: dict[str, object], *names: str) -> dict[str, object]:
    return {key: value for key, value in files.items() if key not in names}


# What a candidate can have wrong of its own while the comparison finds nothing at all: the
# delivery's interface is what the baseline's was, and the project still has errors.
OWN_ERRORS: dict[str, dict[str, object]] = {
    "a reader that disagrees with its producer": {
        "b.ddd.json": component("B", declare("input", "Speed", unit="km/h"))
    },
    "a reader of nothing": {
        "b.ddd.json": component(
            "B", declare("input", "Speed", unit="rpm"), declare("input", "Ghost")
        )
    },
    "a short init": {
        "a.ddd.json": component(
            "A",
            declare("output", "Speed", unit="rpm"),
            declare("local", "T", dimensions=[3], init=[1, 2]),
        )
    },
}
"""``definition-mismatch``, ``missing-producer`` and ``init-invalid``: three errors of the
project's own, none of which ``compare`` reports."""


def _baseline(tmp_path: Path) -> Path:
    """A dump of :data:`CLEAN` of another tree than the candidate's, kept under the root the tab
    names baselines in."""
    write_tree(tmp_path / "old", CLEAN)
    dump = tmp_path / "new" / "baseline.dictionary.json"
    assert main(["dump", str(tmp_path / "old" / "p.ddd.json"), "-o", str(dump)]) == EXIT_OK
    return dump


def _candidate(tmp_path: Path, change: dict[str, object]) -> Api:
    root = tmp_path / "new"
    write_tree(root, {**CLEAN, **change})
    session = Session(root)
    session.open(root / "p.ddd.json")
    return Api(session, root / "p.ddd.json", wait_seconds=0.05)


def _the_three(baseline: Path, api: Api) -> tuple[int, int, Reply]:
    """What ``ddd compare``, ``ddd check --baseline`` and ``GET /api/compare`` say of one pair."""
    candidate = api.session.root / "p.ddd.json"
    return (
        main(["compare", str(baseline), str(candidate)]),
        main(["check", str(candidate), "--baseline", str(baseline)]),
        get(api, "/api/compare", baseline=baseline.as_posix()),
    )


class TestTheCandidatesOwnErrors:
    @pytest.mark.parametrize("case", sorted(OWN_ERRORS))
    def test_a_candidate_with_an_error_of_its_own_cannot_replace_on_any_of_the_three(
        self, tmp_path: Path, case: str
    ) -> None:
        baseline = _baseline(tmp_path)
        api = _candidate(tmp_path, OWN_ERRORS[case])
        compared, checked, reply = _the_three(baseline, api)
        assert compared == EXIT_FINDINGS
        assert checked == EXIT_FINDINGS
        assert reply.status == 200
        assert reply.body["verdict"] is False
        # No error of the comparison itself: what is wrong is the project's own, and the
        # reply says how much of it there is rather than leaving the page to guess.
        assert [f for f in reply.body["findings"] if f["severity"] == "error"] == []
        revision = api.session.revision
        assert revision is not None
        own = sum(1 for filed in revision.findings if filed.diagnostic.severity is Severity.ERROR)
        assert own >= 1
        assert reply.body["own_errors"] == own

    def test_a_disagreement_is_counted_on_each_file_it_concerns_as_the_state_counts_it(
        self, tmp_path: Path
    ) -> None:
        """``own_errors`` is ``State.counts``' error: the rows, a disagreement once on each file,
        and not ``State.statements``', which counts it once."""
        baseline = _baseline(tmp_path)
        api = _candidate(tmp_path, OWN_ERRORS["a reader that disagrees with its producer"])
        reply = get(api, "/api/compare", baseline=baseline.as_posix())
        state = get(api, "/api/state").body
        assert state["statements"]["error"] == 1
        assert state["counts"]["error"] == 2
        assert reply.body["own_errors"] == state["counts"]["error"]

    def test_a_clean_candidate_is_told_it_has_none_of_its_own(self, tmp_path: Path) -> None:
        baseline = _baseline(tmp_path)
        api = _candidate(tmp_path, {})
        reply = get(api, "/api/compare", baseline=baseline.as_posix())
        assert reply.body["verdict"] is True
        assert reply.body["own_errors"] == 0

    def test_two_builds_that_disagree_give_the_verdict_the_state_counts(
        self, tmp_path: Path
    ) -> None:
        """One build relaxing ``definition-mismatch`` and one not: the revision holds the error
        of the build that does not, which is what the state counts, and ``ddd check --baseline``
        under that build's own ``-W`` exits 1. The tab answered ``true`` from the first build's
        policy alone."""
        baseline = _baseline(tmp_path)
        root = tmp_path / "new"
        write_tree(root, {**CLEAN, **OWN_ERRORS["a reader that disagrees with its producer"]})
        build_record(
            root, root / "p.ddd.json", image="aaa", severity=["definition-mismatch=warning"]
        )
        build_record(root, root / "p.ddd.json", image="zzz")
        session = Session(root)
        session.open(root / "p.ddd.json")
        api = Api(session, root / "p.ddd.json", wait_seconds=0.05)
        reply = get(api, "/api/compare", baseline=baseline.as_posix())
        assert reply.body["verdict"] is False
        assert reply.body["own_errors"] >= 1
        strict = main(["check", str(root / "p.ddd.json"), "--baseline", str(baseline)])
        relaxed = main(
            [
                "check",
                str(root / "p.ddd.json"),
                "--baseline",
                str(baseline),
                "-W",
                "definition-mismatch=warning",
            ]
        )
        assert (strict, relaxed) == (EXIT_FINDINGS, EXIT_OK)


class TestOneVerdictOnOnePair:
    @pytest.mark.parametrize(
        "change",
        [
            {},
            {"a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm"))},
            {"a.ddd.json": component("A", declare("output", "Other", unit="rpm"))},
            *OWN_ERRORS.values(),
        ],
        ids=["identical", "a changed datatype", "a removed object", *sorted(OWN_ERRORS)],
    )
    def test_the_three_callers_agree(self, tmp_path: Path, change: dict[str, object]) -> None:
        baseline = _baseline(tmp_path)
        api = _candidate(tmp_path, change)
        compared, checked, reply = _the_three(baseline, api)
        assert reply.status == 200
        assert compared == checked
        assert (compared == EXIT_OK) is reply.body["verdict"]


RULES_PLUGIN = """
from ddd.diagnostics import CheckInfo, Severity
from ddd.plugins import CompareContext, Plugin


def compare(context: CompareContext) -> None:
    context.bag.add("{filed}", "a rule of the project's own is broken")


PLUGIN = Plugin(name="{name}", checks=({checks}), compare=compare)
"""
"""A plugin whose compare hook files one check, whichever plugin registers it, or DDD itself."""


def ruling(name: str, filed: str, *checks: str) -> str:
    """:data:`RULES_PLUGIN` named ``name``, its hook filing ``filed``, registering ``checks``, each
    the arguments of its ``CheckInfo``."""
    registered = "".join(f"CheckInfo({arguments})," for arguments in checks)
    return RULES_PLUGIN.format(name=name, filed=filed, checks=registered)


class TestEveryFindingIsGradedAsTheCommandsGradeIt:
    """What a plugin's compare hook files is graded by the options of the build, ``-W`` and
    ``--strict``, whatever check it is. The commands are given them; the tab reads them in the build
    record, and graded by them the checks of DDD's own comparison and those a plugin flags with
    ``comparison``, and every other one by its default: it said "can replace" of a delivery both
    commands refuse, and refused one they accept."""

    def _pair(self, tmp_path: Path, plugins: dict[str, str], *, old: dict[str, str]) -> Path:
        """A project naming ``plugins``, each a file beside it, and its baseline: a dump of the
        same project without them, or, where ``old`` has any, a description naming these. Clean
        under ``--strict`` but for what the hooks file. Returns the baseline."""
        root = tmp_path / "new"
        for directory, named in ((root, plugins), (root / "old", old)):
            naming = {"plugins": list(named)} if named else {}
            write_tree(
                directory,
                {
                    "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json", **naming),
                    "a.ddd.json": component(
                        "A", declare("output", "Speed", unit="rpm", id="aaaaaaaaaaaa")
                    ),
                    "b.ddd.json": component("B", declare("input", "Speed", unit="rpm")),
                },
            )
            for name, source in named.items():
                write_plugin(directory, name, source)
        described = root / "old" / "p.ddd.json"
        if old:
            return described
        dump = root / "old.json"
        assert main(["dump", str(described), "-o", str(dump)]) == EXIT_OK
        return dump

    def _told(
        self, baseline: Path, check: str, capsys: pytest.CaptureFixture[str], **build: Any
    ) -> list[tuple[bool, str | None]]:
        """Whether the project can replace ``baseline``, and the severity ``check`` is told at:
        by ``ddd compare`` and by ``ddd check --baseline``, given the options ``build`` states,
        and by the tab, a build record stating them."""
        root = baseline.parents[1] if baseline.parent.name == "old" else baseline.parent
        candidate = root / "p.ddd.json"
        options = [part for stated in build.get("severity", ()) for part in ("-W", stated)]
        options += ["--strict"] if build.get("strict") else []
        capsys.readouterr()
        told = []
        for command in (
            ["compare", str(baseline), str(candidate)],
            ["check", str(candidate), "--baseline", str(baseline)],
        ):
            code = main([*command, "--format", "json", *options])
            printed = json.loads(capsys.readouterr().out)["diagnostics"]
            told.append((code == EXIT_OK, self._grade(printed, check)))
        build_record(root, candidate, **build)
        body = self._asked(root, baseline)
        told.append((body["verdict"], self._grade(body["findings"], check)))
        return told

    @staticmethod
    def _asked(root: Path, baseline: Path) -> dict[str, Any]:
        session = Session(root)
        session.open(root / "p.ddd.json")
        api = Api(session, root / "p.ddd.json", wait_seconds=0.05)
        reply = get(api, "/api/compare", baseline=baseline.as_posix())
        assert reply.status == 200
        return reply.body

    @staticmethod
    def _grade(findings: list[dict[str, Any]], check: str) -> str | None:
        (severity,) = {found["severity"] for found in findings if found["check"] == check} or {None}
        return severity

    @pytest.mark.parametrize(
        ("registered", "build", "graded"),
        [
            ("Severity.WARNING, 'told'", {"strict": True}, "error"),
            ("Severity.ERROR, 'told'", {"severity": ["rules/told=warning"]}, "warning"),
            ("Severity.INFO, 'told'", {"severity": ["rules/told=error"]}, "error"),
            ("Severity.ERROR, 'told'", {"severity": ["rules/told=ignore"]}, None),
            ("Severity.WARNING, 'told', overridable=False", {"strict": True}, "error"),
            ("Severity.WARNING, 'told', comparison=True", {"strict": True}, "error"),
            ("Severity.WARNING, 'told'", {}, "warning"),
        ],
        ids=[
            "a warning, under --strict",
            "an error, made a warning",
            "an information, made an error",
            "an error, silenced",
            "a fixed warning, under --strict",
            "a warning flagged as a comparison check, under --strict",
            "a warning, as it is",
        ],
    )
    def test_a_check_of_the_plugin_filing_it(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        registered: str,
        build: dict[str, Any],
        graded: str | None,
    ) -> None:
        plugin = ruling("rules", "rules/told", f"'rules/told', {registered}")
        baseline = self._pair(tmp_path, {"rules.py": plugin}, old={})
        assert (
            self._told(baseline, "rules/told", capsys, **build) == [(graded != "error", graded)] * 3
        )

    @pytest.mark.parametrize("filed", ["other/told", "unused-output"])
    def test_a_check_of_another_plugin_and_one_of_ddd_s_that_is_no_comparison_check(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], filed: str
    ) -> None:
        other = ruling(
            "other",
            "other/silent",
            "'other/told', Severity.WARNING, 'told'",
            "'other/silent', Severity.IGNORE, 'nothing'",
        )
        baseline = self._pair(
            tmp_path, {"rules.py": ruling("rules", filed), "other.py": other}, old={}
        )
        assert self._told(baseline, filed, capsys, strict=True) == [(False, "error")] * 3

    @pytest.mark.parametrize("others", [[], ["other"]], ids=["its only one", "its second"])
    def test_a_check_that_a_plugin_of_the_baseline_alone_registers(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], others: list[str]
    ) -> None:
        """The commands know the checks of every plugin the run loaded, the baseline's among them,
        and graded this one as that plugin registers it; to the tab it was a check nobody knows, an
        error."""
        old = {f"{name}.py": ruling(name, "missing-plugin") for name in others}
        old["older.py"] = ruling("older", "older/told", "'older/told', Severity.WARNING, 'told'")
        baseline = self._pair(tmp_path, {"rules.py": ruling("rules", "older/told")}, old=old)
        assert self._told(baseline, "older/told", capsys) == [(True, "warning")] * 3

    @pytest.mark.parametrize(
        ("build", "graded"),
        [({}, "warning"), ({"severity": ["rules/told=info"]}, "info")],
        ids=["as it is", "relaxed"],
    )
    def test_a_check_both_sides_register_is_the_project_s(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        build: dict[str, Any],
        graded: str,
    ) -> None:
        """The plugin reporting through the bag is the project's, and what it registers holds: its
        severity, and that a ``-W`` may change it, where the baseline's version had it fixed."""
        fixed = "'rules/told', Severity.ERROR, 'told', overridable=False"
        was = ruling("rules", "rules/told", fixed)
        now = ruling("rules", "rules/told", "'rules/told', Severity.WARNING, 'told'")
        baseline = self._pair(tmp_path, {"rules.py": now}, old={"rules.py": was})
        assert self._told(baseline, "rules/told", capsys, **build) == [(True, graded)] * 3

    @pytest.mark.parametrize(
        ("one", "other", "graded"),
        [
            ({"strict": True, "severity": ["rules/told=info"]}, {}, "warning"),
            ({"strict": True}, {"severity": ["rules/told=ignore"]}, "error"),
            ({"severity": ["rules/told=info"]}, {"severity": ["rules/told=ignore"]}, "info"),
        ],
        ids=["a strict one that relaxes it", "a strict one", "two that relax it"],
    )
    def test_of_two_builds_the_stricter_answer(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        one: dict[str, Any],
        other: dict[str, Any],
        graded: str,
    ) -> None:
        """Each build's record is asked by itself: ``--strict`` of one says nothing of what another
        leaves a warning."""
        plugin = ruling("rules", "rules/told", "'rules/told', Severity.WARNING, 'told'")
        baseline = self._pair(tmp_path, {"rules.py": plugin}, old={})
        root = tmp_path / "new"
        for image, build in (("aaa", one), ("zzz", other)):
            build_record(root, root / "p.ddd.json", image=image, **build)
        body = self._asked(root, baseline)
        assert (body["verdict"], self._grade(body["findings"], "rules/told")) == (
            graded != "error",
            graded,
        )


class TestAComponentBaselineReadAlone:
    """A baseline that is one component file is read alone, for every caller: with the floor
    ``check --standalone`` reads one with, so that an input nobody was shown the producer of
    is not an error of the baseline."""

    def _tree(self, tmp_path: Path) -> Path:
        write_tree(
            tmp_path,
            {
                **CLEAN,
                "baseline.ddd.json": component("B", declare("input", "Speed", unit="rpm")),
            },
        )
        return tmp_path / "baseline.ddd.json"

    def test_ddd_compare_reads_it_with_the_floor(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        baseline = self._tree(tmp_path)
        assert main(["compare", str(baseline), str(tmp_path / "p.ddd.json")]) == EXIT_OK
        assert "in the baseline" not in capsys.readouterr().err

    def test_check_baseline_reads_it_with_the_floor_without_being_told_so(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        baseline = self._tree(tmp_path)
        assert main(["check", str(tmp_path / "p.ddd.json"), "--baseline", str(baseline)]) == EXIT_OK
        assert "in the baseline" not in capsys.readouterr().err

    def test_the_tab_reads_it_with_the_floor(self, tmp_path: Path) -> None:
        baseline = self._tree(tmp_path)
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        api = Api(session, tmp_path / "p.ddd.json", wait_seconds=0.05)
        reply = get(api, "/api/compare", baseline=baseline.as_posix())
        assert reply.status == 200
        assert reply.body["baseline_findings"] == []
        assert reply.body["verdict"] is True

    def test_the_tab_grades_a_gone_output_as_the_commands_do(self, tmp_path: Path) -> None:
        """Read alone, an output the component stopped offering is ``removed-object`` and not
        a claim that no component read it; the candidate here has dropped ``Speed``."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "b.ddd.json"),
                "b.ddd.json": component("B", declare("input", "Other", unit="rpm")),
                "baseline.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        api = Api(session, tmp_path / "p.ddd.json", wait_seconds=0.05)
        reply = get(api, "/api/compare", baseline=posix(tmp_path, "baseline.ddd.json"))
        removed = [f for f in reply.body["findings"] if f["check"] == "removed-object"]
        assert len(removed) == 1
        assert "no component read it" not in removed[0]["message"]

    def test_the_tab_names_a_variable_the_file_alone_does_not_resolve(self, tmp_path: Path) -> None:
        """As the commands do, and as an error that refuses the candidate: the size of ``Temps`` is
        a constant of a file the project has and the baseline came without."""
        temps = component("B", declare("output", "Temps", dimensions=["N"]))
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("B", "b.ddd.json", "n.ddd.json"),
                "n.ddd.json": {"constants": [{"name": "N", "value": 4}]},
                "b.ddd.json": temps,
                "baseline.ddd.json": temps,
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        api = Api(session, tmp_path / "p.ddd.json", wait_seconds=0.05)
        reply = get(api, "/api/compare", baseline=posix(tmp_path, "baseline.ddd.json"))
        assert (reply.body["verdict"], reply.body["own_errors"]) == (False, 0)
        (refused,) = [f for f in reply.body["findings"] if f["severity"] == "error"]
        assert (refused["check"], refused["message"]) == (
            "uncompared-object",
            "'Temps' cannot be compared: no file given for the baseline declares the constant 'N'",
        )

    def test_the_three_refuse_a_project_that_leaves_a_reader_without_its_object(
        self, tmp_path: Path
    ) -> None:
        """``B`` reads ``Speed`` in every build, and is the same file in the project it is taken
        into. Nobody there produces ``Speed`` and the project lives with it, so DDD defines it,
        under the condition of its first declaration, which is ``A``'s: ``B`` does not link in a
        build where that one is false."""
        baseline = self._tree(tmp_path)
        write_tree(
            tmp_path,
            {"a.ddd.json": component("A", declare("input", "Speed", "uint8", "TURBO", unit="rpm"))},
        )
        root = tmp_path / "p.ddd.json"
        relaxed = "missing-producer=ignore"
        build_record(tmp_path, root, severity=[relaxed])
        session = Session(tmp_path)
        session.open(root)
        reply = get(
            Api(session, root, wait_seconds=0.05), "/api/compare", baseline=baseline.as_posix()
        )
        assert [
            main(["compare", str(baseline), str(root), "-W", relaxed]),
            main(["check", str(root), "--baseline", str(baseline), "-W", relaxed]),
            reply.body["verdict"],
        ] == [EXIT_FINDINGS, EXIT_FINDINGS, False]
        assert reply.body["own_errors"] == 0
        (refused,) = [f for f in reply.body["findings"] if f["severity"] == "error"]
        assert refused["check"] == "narrowed-condition"
        assert refused["message"].endswith("read by B, whose builds do not link there")

    @pytest.mark.parametrize(("name", "alone"), [("c.ddd.json", True), ("p.ddd.json", False)])
    def test_whoever_reads_a_description_knows_a_component_file_from_a_project(
        self, tmp_path: Path, name: str, alone: bool
    ) -> None:
        """The run of the checks the page's candidate comes of resolves the side of a comparison
        that reading the file as a delivery does."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "c.ddd.json"),
                "c.ddd.json": component("C", declare("output", "Speed")),
            },
        )
        read = read_dictionary(tmp_path / name, DiagnosticBag())
        run = run_project(tmp_path / name).resolved
        assert read is not None
        assert run is not None
        assert (read.alone, run.alone) == (alone, alone)


class TestCompareDeliveries:
    def _sides(self, tmp_path: Path) -> tuple[Any, Any]:
        write_tree(tmp_path, CLEAN)
        bag = DiagnosticBag()
        resolved = read_dictionary(tmp_path / "p.ddd.json", bag)
        assert resolved is not None
        return resolved, resolved

    def test_it_is_compare_and_then_the_hooks(self, tmp_path: Path) -> None:
        baseline, candidate = self._sides(tmp_path)
        bag = DiagnosticBag()
        found = compare_deliveries(
            baseline, candidate, bag, location=Location(tmp_path / "p.ddd.json")
        )
        assert isinstance(found, Comparison)
        assert found.verdict is True
        assert len(bag) == 0

    def test_the_verdict_counts_the_errors_the_bag_already_held(self, tmp_path: Path) -> None:
        baseline, candidate = self._sides(tmp_path)
        bag = DiagnosticBag()
        bag.add("definition-mismatch", "the project's own", Location(tmp_path / "p.ddd.json"))
        found = compare_deliveries(
            baseline, candidate, bag, location=Location(tmp_path / "p.ddd.json")
        )
        assert found.verdict is False

    def test_the_verdict_counts_errors_held_outside_the_bag(self, tmp_path: Path) -> None:
        baseline, candidate = self._sides(tmp_path)
        found = compare_deliveries(
            baseline,
            candidate,
            DiagnosticBag(),
            location=Location(tmp_path / "p.ddd.json"),
            held_elsewhere=1,
        )
        assert found.verdict is False

    def test_a_plugin_that_raises_is_raised_unless_the_caller_takes_it(
        self, tmp_path: Path
    ) -> None:
        baseline, candidate = self._sides(tmp_path)

        def broken(context: CompareContext) -> None:
            raise RuntimeError("this hook is broken")

        plugins = (Plugin(name="demo", compare=broken),)
        location = Location(tmp_path / "p.ddd.json")
        with pytest.raises(PluginError):
            compare_deliveries(
                baseline, candidate, DiagnosticBag(), location=location, plugins=plugins
            )
        taken: list[PluginError] = []
        found = compare_deliveries(
            baseline,
            candidate,
            DiagnosticBag(),
            location=location,
            plugins=plugins,
            on_plugin_error=taken.append,
        )
        assert len(taken) == 1
        # The hook did not finish, so there is no verdict a reader may rely on: the caller that
        # took the error files it, and the verdict says so by refusing.
        assert found.verdict is False

    def test_the_pairing_is_handed_back_for_the_renames(self, tmp_path: Path) -> None:
        baseline, candidate = self._sides(tmp_path)
        found = compare_deliveries(
            baseline, candidate, DiagnosticBag(), location=Location(tmp_path / "p.ddd.json")
        )
        assert renames(found.paired) == []


class TestACompareHookIsHandedWhatTheCandidateStates:
    """Every caller hands a compare hook the settings validated from the block the candidate project
    states, and none the dictionary's dump of that block validated once more: a model reads its dump
    back only as far as it was written to, and the one here doubles what its validator is given, so
    a value read twice doubles twice."""

    def test_the_three_hand_the_hook_the_block_the_candidate_states(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        baseline = _baseline(tmp_path)
        plugin = SETTINGS_PLUGIN.replace("MODEL", DOUBLING)
        write_plugin(tmp_path / "new" / "tools", "set_plugin.py", plugin)
        stated = project(
            "P",
            "a.ddd.json",
            "b.ddd.json",
            plugins=["tools/set_plugin.py"],
            extensions={"set": {"a": 5}},
        )
        api = _candidate(tmp_path, {"p.ddd.json": stated})
        compared, checked, reply = _the_three(baseline, api)
        assert (compared, checked) == (EXIT_OK, EXIT_OK)
        assert capsys.readouterr().err.count("compare was handed S(a=10)") == 2
        assert reply.status == 200
        handed = [
            found["message"] for found in reply.body["findings"] if found["check"] == "set/handed"
        ]
        assert handed == ["compare was handed S(a=10)"]

    def test_the_three_hand_the_hook_the_instance_the_candidate_s_check_hook_had(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """One instance per read of the candidate, validated once, and its check hook and its
        compare hook both handed it: a default drawn afresh at each validation is one value for
        the two, in each command and in the tab, whose check hook ran in its own analysis."""
        baseline = _baseline(tmp_path)
        plugin = SETTINGS_PLUGIN.replace("MODEL", DRAWN)
        write_plugin(tmp_path / "new" / "tools", "set_plugin.py", plugin)
        named = project("P", "a.ddd.json", "b.ddd.json", plugins=["tools/set_plugin.py"])
        api = _candidate(tmp_path, {"p.ddd.json": named})
        compared, checked, reply = _the_three(baseline, api)
        assert (compared, checked) == (EXIT_OK, EXIT_OK)
        said = re.findall(r"(check|compare) was handed (S\(a=\d+\))", capsys.readouterr().err)
        assert [hook for hook, _ in said] == ["check", "compare", "check", "compare"]
        assert said[0][1] == said[1][1] and said[2][1] == said[3][1]
        revision = api.session.revision
        assert revision is not None
        own = [
            filed.diagnostic.message
            for filed in revision.findings
            if filed.diagnostic.check == "set/handed"
        ]
        handed = [
            found["message"] for found in reply.body["findings"] if found["check"] == "set/handed"
        ]
        assert len(own) == 1 and own[0].startswith("check was handed ")
        assert handed == [own[0].replace("check", "compare", 1)]

    def test_a_field_a_compare_hook_assigns_stays_out_of_the_tab_s_next_request(
        self, tmp_path: Path
    ) -> None:
        """The revision keeps one instance for as long as it stands, and the tab runs the
        comparison anew at each request: each compare hook is handed a shallow copy, so the ``a``
        it assigns is gone by the next request, while the list it appends to in place, as the
        revision's check hook did, is the instance's and grows."""
        baseline = _baseline(tmp_path)
        plugin = SETTINGS_PLUGIN.replace("MODEL", MEDDLING)
        write_plugin(tmp_path / "new" / "tools", "set_plugin.py", plugin)
        named = project("P", "a.ddd.json", "b.ddd.json", plugins=["tools/set_plugin.py"])
        api = _candidate(tmp_path, {"p.ddd.json": named})
        handed = []
        for _ in range(2):
            reply = get(api, "/api/compare", baseline=baseline.as_posix())
            assert reply.status == 200
            handed += [
                found["message"]
                for found in reply.body["findings"]
                if found["check"] == "set/handed"
            ]
        assert handed == [
            "compare was handed S(a=1, keys=['x'])",
            "compare was handed S(a=1, keys=['x', 'x'])",
        ]


class TestTheBaselinesOwnErrors:
    """A baseline whose own components disagree carries its errors into every caller's verdict,
    and the floor of a component read alone is for a component file only."""

    BROKEN: ClassVar[dict[str, object]] = {
        "p.ddd.json": project("P", "b.ddd.json"),
        "b.ddd.json": component("B", declare("input", "Speed", unit="rpm")),
    }

    def test_every_caller_refuses_a_clean_candidate_against_a_broken_baseline(
        self, tmp_path: Path
    ) -> None:
        write_tree(tmp_path / "old", self.BROKEN)
        api = _candidate(tmp_path, {})
        baseline = tmp_path / "old" / "p.ddd.json"
        candidate = api.session.root / "p.ddd.json"
        # The baseline is a description, so the commands do not attempt the comparison at all
        # and exit 1 on its errors; the tab reports them beside it and refuses.
        assert main(["compare", str(baseline), str(candidate)]) == EXIT_FINDINGS
        assert main(["check", str(candidate), "--baseline", str(baseline)]) == EXIT_FINDINGS
        shutil.copytree(tmp_path / "old", api.session.root / "old")
        reply = get(api, "/api/compare", baseline=posix(api.session.root, "old/p.ddd.json"))
        assert reply.body["verdict"] is False
        assert reply.body["own_errors"] == 0
        assert reply.body["baseline_findings"] != []

    def test_a_project_baseline_keeps_the_errors_the_floor_would_silence_of_a_component(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tmp_path, {**self.BROKEN, **{"q.ddd.json": CLEAN["p.ddd.json"]}})
        write_tree(tmp_path, {key: value for key, value in CLEAN.items() if key != "p.ddd.json"})
        assert main(["compare", str(tmp_path / "p.ddd.json"), str(tmp_path / "q.ddd.json")]) == (
            EXIT_FINDINGS
        )
        assert "in the baseline: 'Speed' is read by component 'B'" in capsys.readouterr().err

    def test_an_override_of_the_bag_keeps_the_last_word_over_the_floor(
        self, tmp_path: Path
    ) -> None:
        write_tree(tmp_path, {"c.ddd.json": component("B", declare("input", "Speed"))})
        bag = DiagnosticBag(SeverityPolicy.from_strings(["missing-producer=error"]))
        assert read_dictionary(tmp_path / "c.ddd.json", bag, floor_when_alone=True) is not None
        assert [d.check for d in bag] == ["missing-producer"]
        silent = DiagnosticBag()
        read_dictionary(tmp_path / "c.ddd.json", silent, floor_when_alone=True)
        assert len(silent) == 0

    def test_the_strictness_of_the_bag_survives_the_floor(self, tmp_path: Path) -> None:
        wide = declare("output", "X", limits={"min": 0, "max": 300})
        write_tree(tmp_path, {"c.ddd.json": component("B", wide)})
        relaxed = DiagnosticBag()
        read_dictionary(tmp_path / "c.ddd.json", relaxed, floor_when_alone=True)
        strict = DiagnosticBag(SeverityPolicy.from_strings([], strict=True))
        read_dictionary(tmp_path / "c.ddd.json", strict, floor_when_alone=True)
        assert sorted(d.check for d in relaxed) == ["limits-out-of-range", "missing-id"]
        assert strict.has_errors and not relaxed.has_errors


def _read_of(path: Path, *, relaxing: tuple[str, ...] = ()) -> tuple[Any, DiagnosticBag]:
    """What ``read_baseline`` makes of ``path`` for a run that was given ``-W``."""
    bag = DiagnosticBag(SeverityPolicy.from_strings(relaxing))
    return read_baseline(path, bag), bag


# A project that holds an input nobody produces, and an output nobody reads: the first is an
# error of its own analysis, the second a warning.
UNPRODUCED: dict[str, object] = {
    "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
    "a.ddd.json": component("A", declare("output", "Lonely", unit="rpm")),
    "b.ddd.json": component("B", declare("input", "Ghost", unit="rpm")),
}


class TestADumpFromAFailingProject:
    """``ddd dump`` exits 1 on a project with an input nobody produces and writes the file all the
    same; compared as a candidate, it is told by its ``missing-producer`` alone, with no
    ``changed-owner`` beside it, and it cannot replace its baseline."""

    def _dumps(self, tmp_path: Path) -> tuple[Path, Path]:
        write_tree(tmp_path / "old", CLEAN)
        write_tree(tmp_path / "new", _without(CLEAN, "a.ddd.json"))
        write_tree(tmp_path / "new", {"a.ddd.json": component("A")})
        base, broken = tmp_path / "base.json", tmp_path / "broken.json"
        assert main(["dump", str(tmp_path / "old" / "p.ddd.json"), "-o", str(base)]) == EXIT_OK
        assert main(["dump", str(tmp_path / "new" / "p.ddd.json"), "-o", str(broken)]) == (
            EXIT_FINDINGS
        )
        return base, broken

    def test_ddd_compare_cannot_replace(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        base, broken = self._dumps(tmp_path)
        capsys.readouterr()
        assert main(["compare", str(base), str(broken)]) == EXIT_FINDINGS
        report = capsys.readouterr().err
        assert "error[missing-producer]: 'Speed' is read by B" in report
        assert "broken.json cannot replace base.json" in report

    def test_it_is_said_once_and_the_producer_that_left_is_not_told_beside_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        base, broken = self._dumps(tmp_path)
        capsys.readouterr()
        main(["compare", str(base), str(broken), "--format", "json"])
        found = [d["check"] for d in json.loads(capsys.readouterr().out)["diagnostics"]]
        assert found == ["missing-producer"]

    def test_two_dumps_that_fail_alike_hold_no_change(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _, broken = self._dumps(tmp_path)
        again = tmp_path / "again.json"
        assert main(["dump", str(tmp_path / "new" / "p.ddd.json"), "-o", str(again)]) == (
            EXIT_FINDINGS
        )
        capsys.readouterr()
        assert main(["compare", str(broken), str(again)]) == EXIT_OK

    def test_a_description_that_lost_the_producer_is_told_by_its_analysis_alone(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tmp_path / "old", CLEAN)
        write_tree(tmp_path / "new", {**CLEAN, "a.ddd.json": component("A")})
        capsys.readouterr()
        argv = [str(tmp_path / "old" / "p.ddd.json"), str(tmp_path / "new" / "p.ddd.json")]
        assert main(["compare", *argv]) == EXIT_FINDINGS
        report = capsys.readouterr().err
        assert report.count("[missing-producer]") == 1
        assert "changed-owner" not in report

    def test_a_project_that_relaxes_the_check_has_chosen_to_hold_such_objects(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        base, broken = self._dumps(tmp_path)
        capsys.readouterr()
        assert main(["compare", str(base), str(broken), "-W", "missing-producer=ignore"]) == EXIT_OK
        assert "missing-producer" not in capsys.readouterr().err


def _versions(tmp_path: Path) -> tuple[Path, Path]:
    """One component, in two versions: the second reads one more input, which nobody in the file
    produces - what a supplier's next release of a component does."""
    write_tree(
        tmp_path,
        {
            "v1.ddd.json": component("C", declare("input", "Speed", unit="rpm")),
            "v2.ddd.json": component(
                "C", declare("input", "Speed", unit="rpm"), declare("input", "Torque", unit="Nm")
            ),
        },
    )
    return tmp_path / "v1.ddd.json", tmp_path / "v2.ddd.json"


class TestTwoVersionsOfAComponentWithInputs:
    """The release-to-release comparison of a component read alone, which is ``check --baseline
    --standalone``'s: what one file cannot know is not a fault of it."""

    def test_two_standalone_dumps_compare_clean_when_the_second_reads_one_more_input(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        one, two = _versions(tmp_path)
        first, second = tmp_path / "d1.json", tmp_path / "d2.json"
        assert main(["dump", str(one), "--standalone", "-o", str(first)]) == EXIT_OK
        assert main(["dump", str(two), "--standalone", "-o", str(second)]) == EXIT_OK
        capsys.readouterr()
        assert main(["compare", str(first), str(second)]) == EXIT_OK
        report = capsys.readouterr().err
        assert "missing-producer" not in report
        assert "d2.json can replace d1.json" in report

    def test_check_baseline_standalone_is_the_command_that_judges_the_two_files(
        self, tmp_path: Path
    ) -> None:
        one, two = _versions(tmp_path)
        assert main(["check", str(two), "--baseline", str(one), "--standalone"]) == EXIT_OK

    def test_compare_reads_a_component_candidate_as_a_projects_file_is_read(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Only the baseline is read under the floor: the candidate's own inputs are the
        candidate's own errors, which is why the supplier uses the command with the option."""
        one, two = _versions(tmp_path)
        assert main(["compare", str(one), str(two)]) == EXIT_FINDINGS
        assert "error[missing-producer]: 'Torque' is read by component 'C'" in (
            capsys.readouterr().err
        )


class TestABrokenBaselineWithholdsNothingOfTheCandidates:
    """The baseline's carried errors stop nothing: a description candidate is analysed, and all
    its findings and its renames are reported, as ``ddd check --baseline`` reports them."""

    def _trees(self, tmp_path: Path) -> tuple[Path, Path]:
        write_tree(
            tmp_path / "old",
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Old", unit="rpm", id="aaaaaaaaaaaa")
                ),
                "b.ddd.json": component(
                    "B", declare("input", "Old", unit="rpm"), declare("input", "Ghost", unit="rpm")
                ),
            },
        )
        write_tree(
            tmp_path / "new",
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("output", "New", unit="rpm", id="aaaaaaaaaaaa"),
                    declare("output", "Lonely", unit="rpm"),
                ),
                "b.ddd.json": component("B", declare("input", "New", unit="rpm")),
            },
        )
        return tmp_path / "old" / "p.ddd.json", tmp_path / "new" / "p.ddd.json"

    def test_the_candidates_warnings_are_reported(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = self._trees(tmp_path)
        assert main(["compare", str(old), str(new)]) == EXIT_FINDINGS
        report = capsys.readouterr().err
        assert "in the baseline: 'Ghost' is read by component 'B'" in report
        assert "warning[unused-output]: 'Lonely'" in report
        assert "error[renamed-read-object]" in report

    def test_check_baseline_reports_the_same_findings_of_the_candidate(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = self._trees(tmp_path)
        main(["compare", str(old), str(new)])
        compared = capsys.readouterr().err
        main(["check", str(new), "--baseline", str(old)])
        checked = capsys.readouterr().err

        def findings(report: str) -> list[str]:
            return sorted(line for line in report.splitlines() if "[" in line and ": " in line)

        assert findings(compared) == findings(checked)

    def test_the_renames_are_written(self, tmp_path: Path) -> None:
        old, new = self._trees(tmp_path)
        written = tmp_path / "renames.json"
        assert main(["compare", str(old), str(new), "--renames", str(written)]) == EXIT_FINDINGS
        assert json.loads(written.read_text(encoding="utf-8")) == [
            {"id": "aaaaaaaaaaaa", "from": "Old", "to": "New"}
        ]

    def test_a_baseline_that_cannot_be_read_still_has_the_candidates_findings_reported(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Nothing to compare, so no verdict - and the candidate, analysed all the same, says what
        it has of its own."""
        _, new = self._trees(tmp_path)
        assert main(["compare", str(tmp_path / "gone.json"), str(new)]) == EXIT_FINDINGS
        report = capsys.readouterr().err
        assert "error[file-not-found]: in the baseline:" in report
        assert "warning[unused-output]: 'Lonely'" in report
        assert "replace" not in report

    def test_a_candidate_that_is_itself_broken_still_stops_at_its_own_errors(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """What the baseline does not excuse: a candidate whose own files do not load is not
        analysed, as it was not before."""
        old, new = self._trees(tmp_path)
        (tmp_path / "new" / "a.ddd.json").write_text("{not json", encoding="utf-8")
        written = tmp_path / "renames.json"
        assert main(["compare", str(old), str(new), "--renames", str(written)]) == EXIT_FINDINGS
        assert not written.exists()
        assert "error[json-syntax]" in capsys.readouterr().err


class TestADescriptionBaselineTakesTheProjectsRelaxationsAlone:
    """A project that builds with ``-W missing-producer=ignore`` can compare its branch against
    its trunk: the relaxation reaches the baseline's own analysis. A promotion never does."""

    def _trees(self, tmp_path: Path) -> tuple[Path, Path]:
        write_tree(tmp_path / "old", UNPRODUCED)
        write_tree(tmp_path / "new", UNPRODUCED)
        return tmp_path / "old" / "p.ddd.json", tmp_path / "new" / "p.ddd.json"

    def test_without_the_relaxation_the_baselines_error_is_carried(self, tmp_path: Path) -> None:
        old, new = self._trees(tmp_path)
        assert main(["compare", str(old), str(new)]) == EXIT_FINDINGS

    @pytest.mark.parametrize("severity", ["ignore", "warning", "info"])
    def test_ddd_compare_under_the_projects_w_has_a_verdict(
        self, tmp_path: Path, severity: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = self._trees(tmp_path)
        argv = ["compare", str(old), str(new), "-W", f"missing-producer={severity}"]
        assert main(argv) == EXIT_OK
        report = capsys.readouterr().err
        assert "in the baseline" not in report
        assert " can replace " in report and "cannot replace" not in report

    def test_ddd_check_baseline_takes_it_too(self, tmp_path: Path) -> None:
        old, new = self._trees(tmp_path)
        argv = ["check", str(new), "--baseline", str(old), "-W", "missing-producer=ignore"]
        assert main(argv) == EXIT_OK

    def test_a_promotion_does_not_reach_the_baseline(self, tmp_path: Path) -> None:
        """What ``-W unused-output=error`` says about this run's own outputs: the baseline's
        unread output is its own, as it always was, and the run's strictness is no more its."""
        write_tree(
            tmp_path / "old",
            {
                **CLEAN,
                "a.ddd.json": component(
                    "A",
                    declare("output", "Speed", unit="rpm"),
                    declare("output", "Lonely", unit="rpm"),
                ),
            },
        )
        write_tree(tmp_path / "new", CLEAN)
        old, new = tmp_path / "old" / "p.ddd.json", tmp_path / "new" / "p.ddd.json"
        assert main(["compare", str(old), str(new), "-W", "unused-output=error"]) == EXIT_OK

    def test_an_override_equal_to_the_checks_grade_is_not_a_relaxation_and_the_floor_stands(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``-W missing-producer=error`` states what the check already is: it must not take the
        last word over the floor a component baseline is read under."""
        write_tree(
            tmp_path,
            {**CLEAN, "baseline.ddd.json": component("B", declare("input", "Speed", unit="rpm"))},
        )
        argv = [
            "compare",
            str(tmp_path / "baseline.ddd.json"),
            str(tmp_path / "p.ddd.json"),
            "-W",
            "missing-producer=error",
        ]
        assert main(argv) == EXIT_OK
        assert "in the baseline" not in capsys.readouterr().err

    def test_the_relaxations_of_a_policy_are_the_overrides_below_the_checks_own_grade(self) -> None:
        policy = SeverityPolicy.from_strings(
            [
                "missing-producer=ignore",
                "unused-output=error",
                "definition-mismatch=warning",
                "missing-id=warning",
                "demo/rule=ignore",
                "demo/mild=warning",
                "demo/other=error",
            ],
            strict=True,
        )
        assert relaxations(policy) == {
            "missing-producer": Severity.IGNORE,
            "definition-mismatch": Severity.WARNING,
            "demo/rule": Severity.IGNORE,
        }

    def test_what_is_read_is_the_same_whichever_way_it_is_asked(self, tmp_path: Path) -> None:
        write_tree(tmp_path, UNPRODUCED)
        resolved, bag = _read_of(tmp_path / "p.ddd.json", relaxing=("missing-producer=ignore",))
        assert resolved is not None and len(bag) == 0


class TestADescriptionStatingTwoKinds:
    """A file stating a project and a component at once is a description the loader refuses
    (``file-kind``), on either side of a comparison and in the loader's own words: it states a
    project, so the comparison's refusal of a file stating neither is not its."""

    BOTH: ClassVar[dict[str, Any]] = {**project("P", "a.ddd.json"), **component("A")}

    def test_its_refusal_names_both_kinds(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(tmp_path, {**CLEAN, "both.ddd.json": self.BOTH})
        both = str(tmp_path / "both.ddd.json")
        assert main(["compare", str(tmp_path / "p.ddd.json"), both]) == EXIT_FINDINGS
        report = capsys.readouterr().err
        assert "file has 'project' and 'component' at the top level" in report
        assert "neither a dumped dictionary" not in report

    def test_it_is_read_under_no_floor(self, tmp_path: Path) -> None:
        """The floor of a component read alone is for a file the loader reads as one component
        (:func:`~ddd.loading.file_kind`), which this is not."""
        write_tree(tmp_path, {"both.ddd.json": self.BOTH})
        bag = DiagnosticBag()
        reading = Reading()
        both = tmp_path / "both.ddd.json"
        assert read_dictionary(both, bag, reading, floor_when_alone=True) is None
        assert reading.refusal is Refusal.DESCRIPTION
        assert [diagnostic.check for diagnostic in bag] == ["file-kind"]
        assert not bag.policy.standalone


class TestAJsonHoldingOnlyANameIsNoDelivery:
    """A lone ``name`` is no empty dictionary, though the stamp of the format is a field with a
    default: taken for one, it would make every object of the other side an addition, or a removal.
    A file that is neither a dump nor a description is refused, on either side."""

    def _almost(self, tmp_path: Path) -> Path:
        write_tree(tmp_path, {**CLEAN, "almost.json": {"name": "P"}})
        return tmp_path / "almost.json"

    def test_as_a_baseline_it_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        almost = self._almost(tmp_path)
        assert main(["compare", str(almost), str(tmp_path / "p.ddd.json")]) == EXIT_FINDINGS
        report = capsys.readouterr().err
        assert "neither a dumped dictionary nor a project or component description" in report
        assert "can replace" not in report

    def test_as_a_candidate_it_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        almost = self._almost(tmp_path)
        assert main(["compare", str(tmp_path / "p.ddd.json"), str(almost)]) == EXIT_FINDINGS
        report = capsys.readouterr().err
        assert "neither a dumped dictionary nor a project or component description" in report
        assert "can replace" not in report

    def test_the_reader_says_which_refusal_it_is(self, tmp_path: Path) -> None:
        almost = self._almost(tmp_path)
        reading = Reading()
        assert read_dictionary(almost, DiagnosticBag(), reading) is None
        assert reading.refusal is Refusal.NEITHER

    def test_a_dump_with_no_objects_still_reads(self, tmp_path: Path) -> None:
        write_tree(tmp_path, {"p.ddd.json": project("Empty")})
        dump = tmp_path / "empty.json"
        assert main(["dump", str(tmp_path / "p.ddd.json"), "-o", str(dump)]) == EXIT_OK
        assert json.loads(dump.read_text(encoding="utf-8"))["format"] >= 4
        bag = DiagnosticBag()
        resolved = read_dictionary(dump, bag)
        assert resolved is not None and len(bag) == 0


def _turned_into_an_input(tmp_path: Path) -> tuple[Path, Path]:
    """A component in two versions, the second of which reads ``X`` where the first wrote it: an
    output the component dropped, which is what the supplier's gate exists to refuse."""
    write_tree(
        tmp_path,
        {
            "v1.ddd.json": component(
                "C", declare("output", "Speed", unit="rpm"), declare("output", "X", unit="rpm")
            ),
            "v2.ddd.json": component(
                "C", declare("output", "Speed", unit="rpm"), declare("input", "X", unit="rpm")
            ),
        },
    )
    return tmp_path / "v1.ddd.json", tmp_path / "v2.ddd.json"


def _findings(report: str) -> list[str]:
    return [
        line
        for line in report.splitlines()
        if "[missing-producer]" in line or "[changed-owner]" in line
    ]


class TestAProducerLostInAComponentReadAlone:
    """The floor of ``--standalone`` silences ``missing-producer`` for what the component was never
    shown, and a producer the baseline had is not that: the comparison says it, as an error that
    the floor does not reach, graded as an output gone from a component read alone is."""

    @pytest.mark.parametrize("extra", [[], ["--strict"]], ids=["by default", "under --strict"])
    def test_check_baseline_standalone_refuses_the_dropped_output(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: list[str]
    ) -> None:
        one, two = _turned_into_an_input(tmp_path)
        capsys.readouterr()
        assert main(["check", str(two), "--baseline", str(one), "--standalone", *extra]) == (
            EXIT_FINDINGS
        )
        found = _findings(capsys.readouterr().err)
        assert len(found) == 1
        assert (
            "error[missing-producer]: 'X' is read by C and nothing in the candidate produces"
            in (found[0])
        )

    def test_the_two_standalone_dumps_say_the_same(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        one, two = _turned_into_an_input(tmp_path)
        first, second = tmp_path / "d1.json", tmp_path / "d2.json"
        assert main(["dump", str(one), "--standalone", "-o", str(first)]) == EXIT_OK
        assert main(["dump", str(two), "--standalone", "-o", str(second)]) == EXIT_OK
        capsys.readouterr()
        assert main(["compare", str(first), str(second)]) == EXIT_FINDINGS
        found = _findings(capsys.readouterr().err)
        assert len(found) == 1 and "error[missing-producer]: 'X' is read by C" in found[0]

    def test_a_project_can_still_silence_it_with_its_own_w(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        one, two = _turned_into_an_input(tmp_path)
        argv = ["check", str(two), "--baseline", str(one), "--standalone", "--strict"]
        capsys.readouterr()
        assert main([*argv, "-W", "missing-producer=ignore"]) == EXIT_OK
        assert _findings(capsys.readouterr().err) == []

    def test_a_grade_of_its_own_is_the_analysis_to_say_and_is_said_once(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        one, two = _turned_into_an_input(tmp_path)
        capsys.readouterr()
        argv = ["check", str(two), "--baseline", str(one), "--standalone"]
        assert main([*argv, "-W", "missing-producer=warning"]) == EXIT_OK
        found = _findings(capsys.readouterr().err)
        assert len(found) == 1 and "warning[missing-producer]" in found[0]

    def test_the_policy_knows_which_overrides_are_the_floors_alone(self) -> None:
        floor = ("missing-producer=ignore", "unknown-type=ignore")
        plain = SeverityPolicy.from_strings(["missing-id=ignore"], floor=floor, standalone=True)
        assert plain.floored == {"missing-producer", "unknown-type"}
        assert plain.overrides["missing-producer"] is Severity.IGNORE
        stated = SeverityPolicy.from_strings(["missing-producer=ignore"], floor=floor)
        assert stated.floored == {"unknown-type"}
        raised = SeverityPolicy.from_strings(["missing-producer=error"], floor=floor)
        assert raised.floored == {"unknown-type"}
        assert raised.overrides["missing-producer"] is Severity.ERROR
        assert SeverityPolicy.from_strings(["missing-id=ignore"]).floored == frozenset()

    def test_a_whole_project_is_not_told_twice(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Without the floor the analysis says it, and the comparison leaves it to it."""
        write_tree(tmp_path / "old", CLEAN)
        write_tree(tmp_path / "new", {**CLEAN, "a.ddd.json": component("A")})
        capsys.readouterr()
        argv = ["check", str(tmp_path / "new" / "p.ddd.json"), "--baseline"]
        main([*argv, str(tmp_path / "old" / "p.ddd.json")])
        assert len(_findings(capsys.readouterr().err)) == 1


def _plain_dump(tmp_path: Path) -> Path:
    """A dump of a project ``P`` naming no plugin, declaring the one object the marking project
    of :func:`~test_plugins.naming_the_marker` does."""
    write_tree(
        tmp_path,
        {
            "plain/p.ddd.json": project("P", "a.ddd.json"),
            "plain/a.ddd.json": component("A", declare("local", "X")),
        },
    )
    archive = tmp_path / "plain.json"
    assert main(["dump", str(tmp_path / "plain" / "p.ddd.json"), "-o", str(archive)]) == EXIT_OK
    return archive


class TestADeliveryReadWithNoPlugin:
    """``ddd compare --no-plugins`` imports no plugin a description on either side names, and
    ``ddd check --baseline --no-plugins`` none on either side: each is said not to have run, a
    baseline's as the baseline's, graded as the run grades its own. Each test that says a plugin did
    not run says, without the switch, that it did."""

    @pytest.mark.parametrize(
        ("side", "said"),
        [
            ("baseline", ["in the baseline: "]),
            ("candidate", [""]),
            ("both", ["", "in the baseline: "]),
        ],
    )
    def test_compare_runs_no_plugin_a_description_on_either_side_names(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], side: str, said: list[str]
    ) -> None:
        described = naming_the_marker(tmp_path)
        archive = _plain_dump(tmp_path)
        baseline, candidate = {
            "baseline": (described, archive),
            "candidate": (archive, described),
            "both": (described, described),
        }[side]
        capsys.readouterr()
        argv = [str(baseline), str(candidate), "-W", "missing-id=ignore"]
        assert main(["compare", "--no-plugins", *argv]) == EXIT_OK
        assert not ran(tmp_path)
        found = re.findall(
            r"warning\[plugin-skipped\]: (in the baseline: )?(.*)", capsys.readouterr().err
        )
        assert sorted(found) == [(prefix, SKIPPED) for prefix in said]
        assert main(["compare", *argv]) == EXIT_OK
        assert ran(tmp_path)

    @pytest.mark.parametrize("named_by", ["the baseline", "the project"])
    def test_check_with_a_baseline_runs_no_plugin_on_either_side(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], named_by: str
    ) -> None:
        described = naming_the_marker(tmp_path)
        archive = _plain_dump(tmp_path)
        plain = tmp_path / "plain" / "p.ddd.json"
        checked, baseline, prefix = {
            "the baseline": (plain, described, "in the baseline: "),
            "the project": (described, archive, ""),
        }[named_by]
        capsys.readouterr()
        argv = ["-W", "missing-id=ignore", str(checked), "--baseline", str(baseline)]
        assert main(["check", "--no-plugins", *argv]) == EXIT_OK
        assert not ran(tmp_path)
        assert f"warning[plugin-skipped]: {prefix}{SKIPPED}" in capsys.readouterr().err
        assert main(["check", *argv]) == EXIT_OK
        assert ran(tmp_path)

    def test_the_baseline_s_finding_is_graded_as_the_run_grades_its_own(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A plugin that did not run is this run's doing, not the baseline's: ``--strict`` makes
        it an error, and an override silences it, as they do the candidate's."""
        described = naming_the_marker(tmp_path)
        archive = _plain_dump(tmp_path)
        capsys.readouterr()
        argv = ["compare", "--no-plugins", str(described), str(archive), "-W", "missing-id=ignore"]
        assert main([*argv, "--strict"]) == EXIT_FINDINGS
        assert f"error[plugin-skipped]: in the baseline: {SKIPPED}" in capsys.readouterr().err
        assert main([*argv, "-W", "plugin-skipped=ignore"]) == EXIT_OK
        assert "plugin-skipped" not in capsys.readouterr().err

    @pytest.mark.parametrize("command", ["check", "compare"])
    def test_an_override_naming_a_check_the_baseline_s_plugin_may_register_is_accepted(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str
    ) -> None:
        """Which checks the baseline's plugin registers is known once it ran, as the candidate's
        is: here the candidate names none, and the baseline's was skipped."""
        described = naming_the_marker(tmp_path)
        archive = _plain_dump(tmp_path)
        plain = tmp_path / "plain" / "p.ddd.json"
        argv = {
            "check": ["check", str(plain), "--baseline", str(described)],
            "compare": ["compare", str(described), str(archive)],
        }[command]
        capsys.readouterr()
        assert main([*argv, "--no-plugins", "-W", "mark/checked=ignore"]) == EXIT_OK
        assert "unknown check" not in capsys.readouterr().err
        assert not ran(tmp_path)

    def test_a_candidate_s_block_no_plugin_could_own_is_unknown_beside_a_skipping_baseline(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Whether a read skipped a plugin is the read's own: the run skipped the baseline's, and
        the candidate, which names none, still carries a block no plugin could own."""
        described = naming_the_marker(tmp_path)
        write_tree(
            tmp_path,
            {
                "stray/p.ddd.json": project("P", "a.ddd.json"),
                "stray/a.ddd.json": component(
                    "A", declare("local", "X", extensions={"mark": {"key": 1}})
                ),
            },
        )
        capsys.readouterr()
        stray = tmp_path / "stray" / "p.ddd.json"
        argv = ["compare", "--no-plugins", "-W", "missing-id=ignore", str(described), str(stray)]
        assert main(argv) == EXIT_FINDINGS
        said = capsys.readouterr().err
        assert (
            "a.ddd.json#component.interface[0].definition.extensions.mark: error[unknown-extension]"
            in said
        )
        assert f"warning[plugin-skipped]: in the baseline: {SKIPPED}" in said

    @pytest.mark.parametrize("command", ["check", "compare"])
    def test_a_plugin_the_candidate_s_read_skipped_is_not_missing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str
    ) -> None:
        """The archive was made with the plugin and records it; the candidate names it and the
        run skipped it, and which name a plugin has only its module knows."""
        described = naming_the_marker(tmp_path)
        archive = tmp_path / "release.json"
        assert main(["dump", str(described), "-o", str(archive)]) == EXIT_OK
        assert json.loads(archive.read_text(encoding="utf-8"))["plugins"] == ["mark"]
        capsys.readouterr()
        argv = {
            "check": ["check", str(described), "--baseline", str(archive)],
            "compare": ["compare", str(archive), str(described)],
        }[command]
        assert main([*argv, "--no-plugins", "-W", "missing-id=ignore"]) == EXIT_OK
        said = capsys.readouterr().err
        assert "missing-plugin" not in said
        assert f"warning[plugin-skipped]: {SKIPPED}" in said

    @pytest.mark.parametrize(
        ("candidate", "side", "why"),
        [
            ("a project naming no plugin", "baseline", "is not among the candidate's plugins"),
            ("an archive made with the plugin", "candidate", "this run has not loaded"),
        ],
    )
    def test_a_plugin_no_read_skipped_is_missing_as_ever(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        candidate: str,
        side: str,
        why: str,
    ) -> None:
        described = naming_the_marker(tmp_path)
        archive = tmp_path / "release.json"
        assert main(["dump", str(described), "-o", str(archive)]) == EXIT_OK
        plain = _plain_dump(tmp_path)
        baseline, compared = {
            "a project naming no plugin": (archive, tmp_path / "plain" / "p.ddd.json"),
            "an archive made with the plugin": (plain, archive),
        }[candidate]
        capsys.readouterr()
        argv = ["compare", "--no-plugins", "-W", "missing-id=ignore", str(baseline), str(compared)]
        assert main(argv) == EXIT_OK
        said = capsys.readouterr().err
        assert (
            f"warning[missing-plugin]: the {side} was produced with plugin 'mark', which {why};"
            in said
        )

    def test_a_delivery_read_says_which_plugins_it_skipped(self, tmp_path: Path) -> None:
        described = naming_the_marker(tmp_path)
        archive = _plain_dump(tmp_path)
        skipping = read_dictionary(described, DiagnosticBag(), run_plugins=False)
        assert skipping is not None and skipping.skipped == ("tools/mark.py",)
        dumped = read_dictionary(archive, DiagnosticBag(), run_plugins=False)
        assert dumped is not None and dumped.skipped == ()
        running = read_dictionary(described, DiagnosticBag())
        assert running is not None and running.skipped == ()

    @pytest.mark.parametrize("reader", [read_dictionary, read_baseline])
    def test_a_description_read_as_a_delivery_runs_its_plugins_unless_asked_not_to(
        self, tmp_path: Path, reader: Any
    ) -> None:
        described = naming_the_marker(tmp_path)
        bag = DiagnosticBag()
        assert reader(described, bag, run_plugins=False) is not None
        assert not ran(tmp_path)
        assert bag.skipped == ("tools/mark.py",)
        assert reader(described, DiagnosticBag()) is not None
        assert ran(tmp_path)

    def test_plugin_beside_no_plugins_is_refused_before_anything_is_read(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A description on one side, which a read says a word of: nothing is said but the
        refusal, and no plugin ran, neither the description's nor the one ``--plugin`` names."""
        described = naming_the_marker(tmp_path)
        archive = _plain_dump(tmp_path)
        write_plugin(tmp_path / "named", "mark.py", MARKING_PLUGIN)
        monkeypatch.chdir(tmp_path)
        capsys.readouterr()
        argv = [
            "compare",
            "--no-plugins",
            "--plugin",
            "named/mark.py",
            str(described),
            str(archive),
        ]
        assert main(argv) == EXIT_USAGE
        assert capsys.readouterr() == (
            "",
            "ddd: --plugin cannot be given together with --no-plugins, which runs no plugin\n",
        )
        assert sorted(tmp_path.rglob("ran.txt")) == []
