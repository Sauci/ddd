"""Tests for ``ddd.gui.compare``: whether the open project can stand in for a baseline.

Every revision these tests need is built through ``opened``/``unloaded`` of ``test_gui_api.py`` -
the one place this suite already knows how to put a small project on disk and open a
``Session`` over it - reached as ``api.session.revision``, exactly as that module's own tests
reach it. A second way to build one here would be the duplication this series keeps paying for.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, ClassVar

import pytest

from conftest import (
    EXAMPLES,
    build_record,
    component,
    declare,
    first_revision,
    project,
    write_tree,
)
from ddd.cli import EXIT_OK, main
from ddd.deliveries import Refusal
from ddd.diagnostics import Severity
from ddd.gui import compare as gui_compare
from ddd.gui.api import _finding
from ddd.gui.compare import (
    _REASONS,
    MAX_BASELINES,
    BaselineCache,
    BaselineRefusedError,
    _relaxed_by,
    compared,
)
from ddd.gui.session import Revision, Session
from test_gui_api import opened, posix, unloaded
from test_gui_session import changed_words, moved, opened_and_settled

RAISING_PLUGIN = """
from ddd.plugins import CompareContext, Plugin


def compare(context: CompareContext) -> None:
    raise RuntimeError("the compare hook of this plugin is broken")


PLUGIN = Plugin(name="demo", compare=compare)
"""
"""A plugin whose comparison hook raises, to prove the route answers a finding rather than an
exception - the promise ``ddd.lsp.diagnostics._run`` already makes for a check hook."""

RAISING_CHECK_PLUGIN = """
from ddd.plugins import CheckContext, Plugin


def check(context: CheckContext) -> None:
    raise RuntimeError("this hook is broken")


PLUGIN = Plugin(name="old", check=check)
"""
"""A plugin whose *check* hook raises, for a baseline description that names it: the defect is
met while the baseline is being read, before any comparison is run."""


KEEPING_PLUGIN = """
from ddd.plugins import Plugin

PLUGIN = Plugin(name="keeping")
# one
"""
"""A plugin that loads and does nothing, whose last line a test may edit."""

MOVING_PLUGIN = """
import os
from pathlib import Path

from ddd.plugins import Plugin

os.chdir(Path(__file__).parent)

PLUGIN = Plugin(name="moving")
"""
"""A plugin that moves the working directory to its own as it is imported, which python lets it, and
which ``ddd gui`` then runs in for as long as it runs."""


def _revision(root: Path, files: dict[str, object]) -> Revision:
    """A revision over a small project written under ``root``, through ``opened`` - the one way
    this test suite builds a session, not a second one invented for this module."""
    api = opened(root, files)
    assert api.session.revision is not None
    return api.session.revision


def _dumped(source: Path, target: Path) -> None:
    """``target`` as ``ddd dump`` would write it for the project description at ``source``."""
    target.parent.mkdir(parents=True, exist_ok=True)
    assert main(["dump", str(source), "-o", str(target)]) == EXIT_OK


def _layout(tmp_path: Path) -> Path:
    """``examples/layout`` and the plugin it names, copied under ``tmp_path`` so that a test may
    edit them; returns the project description, with ``tmp_path`` as the session root.

    The repository's own proof that a plugin's comparison rules exist: ``ddd_layout.py``
    registers five of them, three at ``Severity.ERROR``. Used rather than a plugin written here
    because a rule nobody ships is a rule this module could have got wrong in the same way twice.
    """
    shutil.copytree(EXAMPLES / "layout", tmp_path / "layout")
    shutil.copytree(EXAMPLES / "plugins", tmp_path / "plugins")
    return tmp_path / "layout" / "project.ddd.json"


def _moved_key(tmp_path: Path) -> None:
    """Move ``EngineHours`` from layout key 12 to 112, which ``layout/key-changed`` is about:
    every dataset keyed on 12 now reads an entry the delivery has orphaned."""
    storage = tmp_path / "layout" / "storage.ddd.json"
    storage.write_text(
        storage.read_text(encoding="utf-8").replace('"key": 12,', '"key": 112,'), encoding="utf-8"
    )


def _unstamped(tmp_path: Path) -> None:
    """Take the plugin out of the candidate, blocks and all: a delivery that no longer stamps
    what the baseline was stamped with, which is what ``missing-plugin`` exists to say."""
    for path in (tmp_path / "layout").glob("*.ddd.json"):
        document = json.loads(path.read_text(encoding="utf-8"))
        for block in (document.get("project", {}), *_definitions(document)):
            block.pop("plugins", None)
            block.pop("extensions", None)
        path.write_text(json.dumps(document), encoding="utf-8")


def _definitions(document: dict[str, object]) -> list[dict[str, object]]:
    component = document.get("component")
    entries = component.get("interface", []) if isinstance(component, dict) else []
    return [entry["definition"] for entry in entries]


class TestThePathRule:
    def test_a_baseline_outside_the_root_is_refused(self, tmp_path: Path) -> None:
        # The page has never read a file that is not a file of the open project. A path that
        # climbs out of the session's root is refused with its reason, not clamped to something
        # inside it - a silent clamp would compare against a delivery nobody named.
        root = tmp_path / "project"
        root.mkdir()
        outside = tmp_path / "elsewhere.json"
        outside.write_text("{}")
        revision = _revision(root, {"p.ddd.json": project("P")})
        with pytest.raises(BaselineRefusedError) as refused:
            compared(revision, outside, root, {})
        # The reason travels, not merely the refusal: a reader who is told "no" and not "why"
        # cannot act on it, and the path they typed is the thing they have to correct.
        assert outside.as_posix() in str(refused.value)
        assert "outside" in str(refused.value)

    def test_a_baseline_inside_the_root_is_read(self, tmp_path: Path) -> None:
        """The mirror of the refusal above: a path that does not climb out is read, not refused
        for the same reason a sibling of the project would be."""
        root = tmp_path / "project"
        revision = _revision(root, {"p.ddd.json": project("P")})
        inside = root / "baseline.json"
        _dumped(root / "p.ddd.json", inside)
        result = compared(revision, inside, root, {})
        assert result.verdict is True

    def test_what_the_named_baseline_includes_is_read_where_it_points(self, tmp_path: Path) -> None:
        """The confinement is on the file the reader names, and not on the tree that file pulls
        in: a description under the root whose ``includes`` climb out of it is read, and one of
        its own findings comes back filed outside the root.

        Deliberate, and the reason is that the include tree is the baseline project's own business -
        ``ddd compare`` reads it the same way, and a second reading here of "which files a delivery
        is made of" would drift from it. It is no file-read primitive either: it needs a description
        *under* the root already pointing where somebody wants to look, and whoever can reach the
        port cannot put one there.
        """
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "baseline/p.ddd.json": project("P", "a.ddd.json", "../../outside/b.ddd.json"),
                "baseline/a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
            },
        )
        write_tree(
            tmp_path / "outside",
            {"b.ddd.json": component("B", declare("output", "Speed", unit="rpm"))},
        )
        result = compared(revision, root / "baseline" / "p.ddd.json", root, {})
        forwarded = {
            f.file for f in result.baseline_findings if f.diagnostic.check == "multiple-producers"
        }
        assert (tmp_path / "outside" / "b.ddd.json").resolve() in forwarded


class TestARelativeBaselineIsLookedForInTheDirectoryServed:
    """A baseline is named relative to the directory ``ddd gui`` was started in, as the page says,
    whatever a plugin did to the working directory since."""

    def _moved(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **files: object
    ) -> tuple[Path, Revision]:
        """A project whose plugin moved the working directory to ``tools``, ``files`` beside it."""
        root = (tmp_path / "project").resolve()
        root.mkdir()
        monkeypatch.chdir(root)
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json", plugins=["tools/moving.py"]),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "tools/moving.py": MOVING_PLUGIN,
                **files,
            },
        )
        assert Path.cwd() == root / "tools"
        return root, revision

    def test_and_not_where_a_plugin_went(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Two dumps of one name: the project can replace the one named, and not the other."""
        root, revision = self._moved(tmp_path, monkeypatch)
        _dumped(root / "p.ddd.json", root / "old.json")
        other = (root / "old.json").read_text(encoding="utf-8").replace("uint8", "uint16")
        (root / "tools" / "old.json").write_text(other, encoding="utf-8")
        assert compared(revision, root / "tools" / "old.json", root, {}).verdict is False
        assert compared(revision, Path("old.json"), root, {}).verdict is True

    def test_a_finding_about_it_names_that_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``missing-plugin``, which is said of the baseline's own file."""
        root, revision = self._moved(
            tmp_path,
            monkeypatch,
            **{
                "old/p.ddd.json": project("P", "../a.ddd.json", plugins=["gone.py"]),
                "old/gone.py": KEEPING_PLUGIN,
            },
        )
        _dumped(root / "old" / "p.ddd.json", root / "old.json")
        result = compared(revision, Path("old.json"), root, {})
        assert [(filed.file, filed.diagnostic.check) for filed in result.findings] == [
            (root / "old.json", "missing-plugin")
        ]

    @pytest.mark.parametrize(
        ("named", "reason"),
        [
            ("absent.json", "the baseline '{root}/absent.json' is unreadable"),
            (
                "../old.json",
                "the baseline '{above}/old.json' is outside the directory ddd gui was started in, "
                "'{root}'",
            ),
        ],
    )
    def test_a_refusal_names_that_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, named: str, reason: str
    ) -> None:
        root, revision = self._moved(tmp_path, monkeypatch)
        with pytest.raises(BaselineRefusedError) as refused:
            compared(revision, Path(named), root, {})
        assert str(refused.value) == reason.format(
            root=root.as_posix(), above=root.parent.as_posix()
        )


class TestTheRefusals:
    """Why a baseline was refused: outside the root and unreadable, which this module settles
    itself, and whichever of the reader's own :class:`Refusal` reasons it came back with.

    Each is the reader's own answer, never a classification of one diagnostic out of the bag -
    which named a description with a missing include "neither a dictionary nor a description"
    and sent a reader off to replace a file whose only fault was the missing include.
    """

    def test_a_missing_baseline_is_unreadable(self, tmp_path: Path) -> None:
        root = tmp_path / "project"
        revision = _revision(root, {"p.ddd.json": project("P")})
        with pytest.raises(BaselineRefusedError, match="unreadable"):
            compared(revision, root / "missing.json", root, {})

    def test_a_directory_named_as_a_baseline_is_unreadable(self, tmp_path: Path) -> None:
        """Reading a directory's bytes is the same ``OSError`` an unreadable file raises, not a
        shape a reader would ever call json - the loader's own ``read_text`` treats it the
        same way, and this does not invent a second rule for it."""
        root = tmp_path / "project"
        revision = _revision(root, {"p.ddd.json": project("P")})
        directory = root / "a_directory"
        directory.mkdir()
        with pytest.raises(BaselineRefusedError, match="unreadable"):
            compared(revision, directory, root, {})

    def test_a_baseline_that_is_not_json_is_refused(self, tmp_path: Path) -> None:
        root = tmp_path / "project"
        revision = _revision(root, {"p.ddd.json": project("P")})
        (root / "bad.json").write_text("{not json at all")
        with pytest.raises(BaselineRefusedError, match="not valid json"):
            compared(revision, root / "bad.json", root, {})

    def test_the_reason_does_not_repeat_the_baseline_it_already_names(self, tmp_path: Path) -> None:
        """``read_baseline``'s ``"in the baseline: "`` marks a finding shown beside a run's own
        findings. Inside a sentence that has already named the baseline it is a stutter, and it
        was on the page's own refusal banner."""
        root = tmp_path / "project"
        revision = _revision(root, {"p.ddd.json": project("P")})
        (root / "empty.json").write_text("")
        with pytest.raises(BaselineRefusedError) as refused:
            compared(revision, root / "empty.json", root, {})
        baseline = posix(root, "empty.json")
        assert str(refused.value) == (
            f"the baseline '{baseline}' is not valid json: line 1, column 1: Expecting value"
        )

    def test_a_baseline_that_is_neither_a_dictionary_nor_a_description_is_refused(
        self, tmp_path: Path
    ) -> None:
        root = tmp_path / "project"
        revision = _revision(root, {"p.ddd.json": project("P")})
        (root / "odd.json").write_text(json.dumps({"something": "else"}))
        with pytest.raises(BaselineRefusedError, match="neither a dictionary nor a description"):
            compared(revision, root / "odd.json", root, {})

    def test_a_json_holding_only_a_name_is_no_delivery(self, tmp_path: Path) -> None:
        """``format`` has a default, so this validated as an empty dictionary and every object of
        the open project was an addition to it."""
        root = tmp_path / "project"
        revision = _revision(root, {"p.ddd.json": project("P")})
        (root / "almost.json").write_text(json.dumps({"name": "P"}))
        with pytest.raises(BaselineRefusedError) as refused:
            compared(revision, root / "almost.json", root, {})
        assert "is neither a dictionary nor a description" in str(refused.value)
        assert "no `format`, no `project` and no `component`" in str(refused.value)

    def test_a_description_whose_include_is_missing_is_not_called_the_wrong_kind_of_file(
        self, tmp_path: Path
    ) -> None:
        """Measured, and with no race in it: this is a description, and it was told it was
        neither - which reads as "you named the wrong file" and is answered by replacing one
        whose only fault is a missing include."""
        root = tmp_path / "project"
        revision = _revision(
            root, {"p.ddd.json": project("P"), "old/p.ddd.json": project("P", "gone.ddd.json")}
        )
        with pytest.raises(BaselineRefusedError) as refused:
            compared(revision, root / "old" / "p.ddd.json", root, {})
        assert "is a description that could not be read" in str(refused.value)
        assert "gone.ddd.json" in str(refused.value)

    def test_a_description_that_does_not_validate_is_still_a_description(
        self, tmp_path: Path
    ) -> None:
        root = tmp_path / "project"
        revision = _revision(root, {"p.ddd.json": project("P")})
        (root / "named.ddd.json").write_text(json.dumps(project("P ")), encoding="utf-8")
        with pytest.raises(BaselineRefusedError, match="is a description that could not be read"):
            compared(revision, root / "named.ddd.json", root, {})

    @pytest.mark.parametrize(
        ("files", "told"),
        [
            pytest.param(
                {"p.ddd.json": {"project": {"includes": []}}},
                "project.name: Field required",
                id="a key of the baseline",
            ),
            pytest.param(
                {"p.ddd.json": "{\n  nope"},
                "line 2, column 3: Expecting property name enclosed in double quotes",
                id="a line of the baseline",
            ),
            pytest.param(
                {
                    "p.ddd.json": project("P", "a.ddd.json"),
                    "a.ddd.json": {"component": {"interface": [{}]}},
                },
                "{root}/a.ddd.json#component.interface[0].definition: Field required "
                "(and 2 more errors)",
                id="a key of a file it includes",
            ),
            pytest.param(
                {"p.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": "{\n  nope"},
                "{root}/a.ddd.json:2:3: Expecting property name enclosed in double quotes",
                id="a line of a file it includes",
            ),
            pytest.param(
                {"p.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": "[]"},
                "{root}/a.ddd.json: expected a json object at the top level, found an array",
                id="a file it includes",
            ),
            pytest.param(
                {"p.ddd.json": project("P", "a.ddd.json", "b.ddd.json")},
                "project.includes[0]: file '{root}/a.ddd.json' does not exist (and 1 more error)",
                id="an entry of the baseline",
            ),
        ],
    )
    def test_a_mistake_is_told_with_its_place_and_how_many_more_there_are(
        self, tmp_path: Path, files: dict[str, object], told: str
    ) -> None:
        """Most of what a file is refused for names no key, and the page shows nothing else of the
        baseline's findings: "Field required" was the whole of what it said of a project of many
        files. Of a file other than the baseline, which the sentence has named, the whole path: the
        open project may well have one of the same name."""
        root = tmp_path / "project"
        revision = _revision(root, {"p.ddd.json": project("P")})
        write_tree(root / "old", files)
        with pytest.raises(BaselineRefusedError) as refused:
            compared(revision, root / "old" / "p.ddd.json", root, {})
        baseline = posix(root, "old/p.ddd.json")
        reason = str(refused.value).removeprefix(f"the baseline '{baseline}' ")
        assert reason.split(": ", 1)[1] == told.format(root=posix(root, "old"))

    def test_a_dump_this_ddd_cannot_read_is_still_a_dump(self, tmp_path: Path) -> None:
        """A dictionary from a newer DDD is precisely the file this one cannot judge by its own
        contract, which is why ``load_dictionary`` gates on ``format`` before validating. Told
        it is neither, a reader would look for a file that is not the one they want."""
        root = tmp_path / "project"
        revision = _revision(root, {"p.ddd.json": project("P")})
        (root / "newer.json").write_text(json.dumps({"format": 999, "name": "P"}))
        with pytest.raises(BaselineRefusedError) as refused:
            compared(revision, root / "newer.json", root, {})
        assert "is a dumped dictionary that could not be read" in str(refused.value)
        assert "use a newer DDD to read it" in str(refused.value)

    def test_a_lone_component_description_is_a_baseline(self, tmp_path: Path) -> None:
        """``holds_a_description`` answers for a component file too, so one is read as a
        delivery of its own - which is what the field's own sentence says it accepts."""
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "Speed", "uint16", unit="rpm")),
            },
        )
        result = compared(revision, root / "a.ddd.json", root, {})
        assert result.verdict is True

    def test_a_baseline_whose_own_plugin_raises_is_refused_rather_than_thrown(
        self, tmp_path: Path
    ) -> None:
        """A description's plugins are loaded and run while it is read, and a defect in one raises
        instead of reporting - past the guard around the comparison's own hooks, which is reached
        later. The baseline is refused with the reason the page promises: thrown, the error would be
        a traceback in the terminal and a 500 telling the reader to go and read it."""
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P"),
                "old/tools/broken.py": RAISING_CHECK_PLUGIN,
                "old/p.ddd.json": project("P", plugins=["tools/broken.py"]),
            },
        )
        with pytest.raises(BaselineRefusedError) as refused:
            compared(revision, root / "old" / "p.ddd.json", root, {})
        assert "is a description that could not be read" in str(refused.value)
        assert "failed in its check hook" in str(refused.value)

    def test_every_refusal_the_reader_can_answer_has_words_for_it(self) -> None:
        """The mapping is the whole classification: a reason added to the reader and left out
        here would be a ``KeyError`` on the route rather than a sentence."""
        assert set(_REASONS) == set(Refusal)


class TestTheComparison:
    def test_a_project_compared_against_a_dump_of_itself_matches(self, tmp_path: Path) -> None:
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        dump = root / "baseline.json"
        _dumped(root / "p.ddd.json", dump)
        result = compared(revision, dump, root, {})
        assert result.verdict is True
        assert result.findings == ()
        assert result.baseline_findings == ()
        assert result.renames == ()

    def test_a_drifted_datatype_fails_the_verdict(self, tmp_path: Path) -> None:
        root = tmp_path / "project"
        old = tmp_path / "old"
        write_tree(
            old,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint8", unit="rpm")),
            },
        )
        dump = root / "baseline.json"
        _dumped(old / "p.ddd.json", dump)
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        result = compared(revision, dump, root, {})
        assert result.verdict is False
        changed = [f for f in result.findings if f.diagnostic.check == "changed-interface"]
        assert len(changed) == 1
        # `compare()` takes one location for the whole call, the way `ddd compare`'s own report
        # does, so every finding of one comparison is filed at the candidate's own project file -
        # never at the component that happens to declare the object.
        assert changed[0].file == (root / "p.ddd.json").resolve()

    def test_a_rename_is_listed_and_alone_does_not_fail_the_verdict(self, tmp_path: Path) -> None:
        root = tmp_path / "project"
        old = tmp_path / "old"
        write_tree(
            old,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Speed", "uint16", unit="rpm", id="k7m2q9xr4t8w")
                ),
            },
        )
        dump = root / "baseline.json"
        _dumped(old / "p.ddd.json", dump)
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Velocity", "uint16", unit="rpm", id="k7m2q9xr4t8w")
                ),
            },
        )
        result = compared(revision, dump, root, {})
        assert result.renames == ({"id": "k7m2q9xr4t8w", "from": "Speed", "to": "Velocity"},)
        # Only `renamed-object`, a warning: nothing about the object's interface changed.
        assert result.verdict is True

    def test_a_component_baseline_whose_output_was_renamed_fails_the_verdict(
        self, tmp_path: Path
    ) -> None:
        """A component file named as the baseline is read alone, and who read its output is what
        the tab was not shown: the rename is graded as one of an object somebody reads."""
        root = tmp_path / "project"
        speed = {"datatype": "uint16", "unit": "rpm", "id": "k7m2q9xr4t8w"}
        revision = _revision(
            root,
            {
                "p.ddd.json": project("A", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Velocity", **speed)),
                "old/a.ddd.json": component("A", declare("output", "Speed", **speed)),
            },
        )
        result = compared(revision, root / "old" / "a.ddd.json", root, {})
        assert [found.diagnostic.check for found in result.findings] == ["renamed-read-object"]
        assert "who read it is not known" in result.findings[0].diagnostic.message
        assert result.verdict is False

    def test_a_revision_with_no_dictionary_cannot_be_compared(self, tmp_path: Path) -> None:
        root = tmp_path / "project"
        api = unloaded(root)
        assert api.session.revision is not None
        baseline = root / "baseline.json"
        baseline.write_text("{}")
        with pytest.raises(ValueError, match="did not resolve"):
            compared(api.session.revision, baseline, root, {})

    def test_the_severity_policy_is_the_sessions_own_not_a_new_one(self, tmp_path: Path) -> None:
        """A build record's own ``-W`` grades a comparison check exactly as it grades every
        other one - no separate control this route invents."""
        root = tmp_path / "project"
        old = tmp_path / "old"
        write_tree(
            old,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint8", unit="rpm")),
            },
        )
        dump = root / "baseline.json"
        _dumped(old / "p.ddd.json", dump)
        write_tree(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        build_record(root, root / "p.ddd.json", severity=["changed-interface=warning"])
        session = Session(root)
        session.open(root / "p.ddd.json")
        revision = session.revision
        assert revision is not None and revision.builds
        result = compared(revision, dump, root, {})
        assert result.verdict is True

    def test_the_strictest_of_several_builds_governs_not_the_one_that_sorts_first(
        self, tmp_path: Path
    ) -> None:
        """A verdict must not depend on an image's name. Two build records disagreeing about
        ``changed-interface``'s severity must not produce opposite verdicts for the identical
        comparison depending on which one ``build_files``' own sort (by path, which orders by
        image name) puts first in ``revision.builds`` - here, deliberately, the lenient one."""
        root = tmp_path / "project"
        old = tmp_path / "old"
        write_tree(
            old,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint8", unit="rpm")),
            },
        )
        dump = root / "baseline.json"
        _dumped(old / "p.ddd.json", dump)
        write_tree(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        build_record(
            root,
            root / "p.ddd.json",
            image="aaa_lenient",
            severity=["changed-interface=warning"],
        )
        build_record(root, root / "p.ddd.json", image="zzz_strict")
        session = Session(root)
        session.open(root / "p.ddd.json")
        revision = session.revision
        assert revision is not None
        # The lenient record sorts first: it is `revision.builds[0]`.
        assert [build.image for build in revision.builds] == ["aaa_lenient", "zzz_strict"]
        result = compared(revision, dump, root, {})
        assert result.verdict is False

    def test_a_baseline_only_finding_files_its_mirror_on_the_baseline_too(
        self, tmp_path: Path
    ) -> None:
        """The judgement call: a comparison finding's own location and notes are always inside
        the open project - `compare()` takes one `location` for the whole call - but an error
        `read_baseline` forwards from the baseline's own analysis carries that analysis's own
        notes unchanged, and a baseline given as a multi-file project description can have a
        `multiple-producers` whose note points at a *second* baseline file. `group_findings`'s
        `_mirrors` step files a copy there too, same as it would for two files of an open
        project. Both copies are correctly attributed to the baseline - the message already
        says "in the baseline" - and both are kept in `baseline_findings`, never `findings`,
        which is what answers `route: null` for them regardless of where either path resolves
        to (see the next test for why that distinction, and not the path, is load-bearing).
        """
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "baseline/p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "baseline/a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "baseline/b.ddd.json": component("B", declare("output", "Speed", unit="rpm")),
            },
        )
        result = compared(revision, root / "baseline" / "p.ddd.json", root, {})
        assert not any(f.diagnostic.check == "multiple-producers" for f in result.findings)
        forwarded = [
            f for f in result.baseline_findings if f.diagnostic.check == "multiple-producers"
        ]
        assert len(forwarded) == 2
        assert {f.file for f in forwarded} == {
            (root / "baseline" / "a.ddd.json").resolve(),
            (root / "baseline" / "b.ddd.json").resolve(),
        }
        assert all(f.diagnostic.message.startswith("in the baseline: ") for f in forwarded)
        assert all(_finding(f, None, {})["route"] is None for f in forwarded)

    def test_a_baseline_finding_never_routes_even_when_its_file_is_also_the_open_projects(
        self, tmp_path: Path
    ) -> None:
        """Comparing a project against itself is the first thing a reader tries, and a baseline only
        has to be read from under the session root - it is not required to sit outside the
        candidate's own files, so ``?baseline=`` may legally name the project already open. When it
        does, a baseline finding's file is, path for path, a real file of ``revision.files`` -
        proved below rather than assumed. Answering a route by asking "is this file one of the open
        project's" would get that case wrong: a message that says "in the baseline: ..." would wire
        a live link into the candidate. What actually marks a finding as the baseline's is being in
        ``baseline_findings`` rather than ``findings``, which is a fact about which list it is in,
        not about where its path resolves to.
        """
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("output", "Speed", unit="rpm")),
            },
        )
        # The baseline is the project itself, read a second time.
        result = compared(revision, root / "p.ddd.json", root, {})
        forwarded = [
            f for f in result.baseline_findings if f.diagnostic.check == "multiple-producers"
        ]
        assert len(forwarded) == 2
        sources = {file.path.resolve(): file for file in revision.files}
        for filed in forwarded:
            # Each file really is one of the open project's - the coincidence a path check
            # alone cannot tell apart from a baseline kept in a directory of its own.
            assert filed.file in sources
            assert _finding(filed, sources[filed.file], {})["route"] is not None
            # What the caller actually does: never look a source up for one of these at all.
            assert _finding(filed, None, {})["route"] is None
        # `compare()`'s own findings agree the project can replace itself: no differences.
        assert result.findings == ()


class TestThePluginsComparisonRules:
    """A comparison that ran ``compare()`` and stopped answered a confident "can replace" for a
    delivery ``ddd compare`` exits 1 on: both commands follow it with ``run_compare_hooks``
    (``cli._command_compare``, ``cli._command_check``), and the page did not. ``missing-plugin``
    could not close the hole either, being filed by those same hooks.
    """

    def test_a_plugins_comparison_check_turns_the_verdict(self, tmp_path: Path) -> None:
        description = _layout(tmp_path)
        dump = tmp_path / "baseline.json"
        _dumped(description, dump)
        _moved_key(tmp_path)
        revision = first_revision(tmp_path, description)
        result = compared(revision, dump, tmp_path, {})
        assert result.verdict is False
        assert [f.diagnostic.check for f in result.findings] == ["layout/key-changed"]

    def test_a_plugins_comparison_finding_leads_to_the_declaration_it_names(
        self, tmp_path: Path
    ) -> None:
        """Running the hooks gives the tab something it never had: a comparison finding filed at
        a component of the open project with a real pointer, where ``compare()``'s own are all
        filed at the project file with an empty one. ``route_of`` routes by that pointer, so it
        leads exactly where a consistency finding filed there leads - and the page must let it,
        rather than answering ``null`` by hand."""
        description = _layout(tmp_path)
        dump = tmp_path / "baseline.json"
        _dumped(description, dump)
        _moved_key(tmp_path)
        revision = first_revision(tmp_path, description)
        result = compared(revision, dump, tmp_path, {})
        (filed,) = result.findings
        assert filed.file == (tmp_path / "layout" / "storage.ddd.json").resolve()
        sources = {file.path.resolve(): file for file in revision.files}
        answered = _finding(filed, sources[filed.file], {})
        assert answered["pointer"] == "component.interface[0]"
        assert answered["route"] == {"kind": "variable", "name": "EngineHours"}

    def test_a_plugin_of_the_baseline_the_candidate_does_not_name_is_reported(
        self, tmp_path: Path
    ) -> None:
        """``missing-plugin`` says a rule did not run, which is the one thing a silent partial
        verdict must not leave out - and it is filed by the hooks, so it went with them."""
        description = _layout(tmp_path)
        dump = tmp_path / "baseline.json"
        _dumped(description, dump)
        _unstamped(tmp_path)
        revision = first_revision(tmp_path, description)
        result = compared(revision, dump, tmp_path, {})
        missing = [f.diagnostic for f in result.findings if f.diagnostic.check == "missing-plugin"]
        assert len(missing) == 1
        assert "'layout'" in missing[0].message
        assert missing[0].severity is Severity.WARNING

    def test_a_build_records_override_grades_a_plugins_comparison_check(
        self, tmp_path: Path
    ) -> None:
        """The session's own policy, over a plugin's check as over a built-in one. Without the
        candidate's checks registered on the comparison's bag the policy has no entry to read
        and ``resolve`` falls back to ``Severity.ERROR``, so a ``-W`` the build states would be
        ignored and the verdict would stand against the project's own wishes."""
        description = _layout(tmp_path)
        dump = tmp_path / "baseline.json"
        _dumped(description, dump)
        _moved_key(tmp_path)
        build_record(tmp_path, description, severity=["layout/key-changed=warning"])
        revision = first_revision(tmp_path, description)
        assert [build.image for build in revision.builds] == ["firmware.elf"]
        result = compared(revision, dump, tmp_path, {})
        assert [f.diagnostic.severity.value for f in result.findings] == ["warning"]
        assert result.verdict is True

    def test_a_compare_hook_that_raises_is_a_finding_and_not_an_exception(
        self, tmp_path: Path
    ) -> None:
        """``ddd check`` reports a broken hook as a usage error; the server promises findings and
        never an exception, so it lands as ``plugin-invalid`` here exactly as it does in
        ``ddd.lsp.diagnostics._run`` - and, being an error, it refuses the verdict rather than
        answering one a rule never graded."""
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "tools/demo_plugin.py": RAISING_PLUGIN,
                "p.ddd.json": project("P", "a.ddd.json", plugins=["tools/demo_plugin.py"]),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        dump = root / "baseline.json"
        _dumped(root / "p.ddd.json", dump)
        result = compared(revision, dump, root, {})
        assert [f.diagnostic.check for f in result.findings] == ["plugin-invalid"]
        assert "failed in its compare hook" in result.findings[0].diagnostic.message
        assert result.verdict is False


class TestTheCache:
    def test_a_re_dump_in_place_is_read_again_and_still_holds_one_entry(
        self, tmp_path: Path
    ) -> None:
        root = tmp_path / "project"
        old = tmp_path / "old"
        write_tree(
            old,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint8", unit="rpm")),
            },
        )
        dump = root / "baseline.json"
        _dumped(old / "p.ddd.json", dump)
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint8", unit="rpm")),
            },
        )
        cache: BaselineCache = {}
        first = compared(revision, dump, root, cache)
        assert first.verdict is True
        assert len(cache) == 1

        # Asked again with nothing changed: served from the cache, not read a second time.
        again = compared(revision, dump, root, cache)
        assert again.verdict is True
        assert len(cache) == 1

        # A re-dump in place moves the file's stamp: read again, never served stale - the one
        # thing a comparison must not do. One entry per path, the newest read holding it.
        write_tree(
            old, {"a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm"))}
        )
        _dumped(old / "p.ddd.json", dump)
        after = compared(revision, dump, root, cache)
        assert after.verdict is False
        assert len(cache) == 1

    def test_an_edit_to_a_file_the_baseline_includes_is_read_again(self, tmp_path: Path) -> None:
        """A dumped dictionary is its own file; a project description is its whole include tree, and
        that tree is the delivery being compared against, so an edit to a file the baseline includes
        has it read again. Keyed on the named file alone, the entry would look untouched and a stale
        verdict would be served - a comparison answering ``True`` about bytes no longer on disk."""
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
                "old/p.ddd.json": project("P", "a.ddd.json"),
                "old/a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        baseline = root / "old" / "p.ddd.json"
        cache: BaselineCache = {}
        assert compared(revision, baseline, root, cache).verdict is True

        # The baseline's own component, not the file `?baseline=` names, which is untouched.
        write_tree(
            root / "old",
            {"a.ddd.json": component("A", declare("output", "Speed", "uint8", unit="rpm"))},
        )
        after = compared(revision, baseline, root, cache)
        assert after.verdict is False
        assert [f.diagnostic.check for f in after.findings] == ["changed-interface"]

    @pytest.mark.parametrize(
        ("baseline", "where"),
        [
            pytest.param({"p.ddd.json": project("P", "c/*.ddd.json")}, "c", id="its own"),
            pytest.param(
                {"p.ddd.json": project("P", "**/c/*.ddd.json")}, "c", id="its own, with **"
            ),
            pytest.param(
                {
                    "p.ddd.json": project("P", "sub/s.ddd.json"),
                    "sub/s.ddd.json": project("S", "c/*.ddd.json"),
                },
                "sub/c",
                id="a sub-project's",
            ),
        ],
    )
    def test_a_component_that_a_pattern_of_the_baseline_comes_to_match_is_read(
        self, tmp_path: Path, baseline: dict[str, Any], where: str
    ) -> None:
        """A checkout moved to the next release brings a component under a pattern and changes no
        file it had. Here the new one reads ``Load``, which the project has no more: nobody read it
        before, and its going was a warning."""
        root = tmp_path / "project"
        speed, load = declare("local", "Speed", unit="rpm"), declare("output", "Load", unit="%")
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", speed),
                **{f"old/{name}": description for name, description in baseline.items()},
                f"old/{where}/a.ddd.json": component("A", speed, load),
            },
        )
        described = root / "old" / "p.ddd.json"
        cache: BaselineCache = {}

        def answered() -> tuple[bool, list[str]]:
            result = compared(revision, described, root, cache)
            return result.verdict, [filed.diagnostic.check for filed in result.findings]

        # Twice, so that the one naming a sub-project is held in memory as well.
        for _ in range(2):
            assert answered() == (True, ["removed-unused-object"])
        reader = component("B", declare("input", "Load", unit="%"))
        write_tree(root / "old" / where, {"b.ddd.json": reader})
        moved(root / "old" / where)
        assert answered() == (False, ["removed-object"])
        assert main(["compare", str(described), str(root / "p.ddd.json")]) != EXIT_OK

    def test_a_project_can_replace_itself_however_warm_the_cache(self, tmp_path: Path) -> None:
        """The first thing anyone compares against, and the sharpest form of the staleness above:
        with the baseline the open project's own description, a project can replace itself however
        warm the cache. Served from an entry read before an edit, the comparison would weigh it
        against the revision made after it, and the tab would say a project could not replace
        itself; which of the two answers a reader got would depend on nothing but whether the cache
        happened to be warm, and nothing short of restarting the server could clear it. A cache is
        one in the strict sense - discarding it changes speed and nothing else - and may never
        decide an answer."""
        root = tmp_path / "project"
        api = opened(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        session = api.session
        first = session.revision
        assert first is not None
        cache: BaselineCache = {}
        assert compared(first, root / "p.ddd.json", root, cache).verdict is True

        write_tree(
            root, {"a.ddd.json": component("A", declare("output", "Speed", "uint8", unit="rpm"))}
        )
        assert session.poll() is True
        second = session.revision
        assert second is not None and second.number == 2
        assert compared(second, root / "p.ddd.json", root, cache).verdict is True

    def test_a_baseline_read_again_is_the_newest_of_the_cache(self, tmp_path: Path) -> None:
        """Replaced in place, an entry would keep the place it was first made in, and the next one
        dropped would be a baseline somebody has just asked for."""
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        dump = root / "baseline.json"
        _dumped(root / "p.ddd.json", dump)
        archived = [root / f"baseline_{number}.json" for number in range(MAX_BASELINES + 1)]
        cache: BaselineCache = {}
        for copy in archived[:MAX_BASELINES]:
            shutil.copy2(dump, copy)
            compared(revision, copy, root, cache)
        # The oldest is saved over, and so read again: it is now the newest.
        archived[0].write_text(dump.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        compared(revision, archived[0], root, cache)
        shutil.copy2(dump, archived[-1])
        compared(revision, archived[-1], root, cache)
        assert archived[0].resolve() in cache
        assert archived[1].resolve() not in cache

    def test_a_baseline_that_was_refused_is_never_served_from_the_cache(
        self, tmp_path: Path
    ) -> None:
        """The cache holds deliveries, and a refusal is not one: nothing is kept for a file that
        did not resolve, so the reason a reader is given is always this ask's own - and fixing
        the file is answered rather than met with the refusal it earned a minute ago."""
        root = tmp_path / "project"
        revision = _revision(root, {"p.ddd.json": project("P")})
        baseline = root / "baseline.json"
        baseline.write_text("{not json at all", encoding="utf-8")
        cache: BaselineCache = {}
        with pytest.raises(BaselineRefusedError, match="not valid json"):
            compared(revision, baseline, root, cache)
        assert cache == {}
        _dumped(root / "p.ddd.json", baseline)
        assert compared(revision, baseline, root, cache).verdict is True

    def test_the_cache_keeps_only_the_last_few_baselines(self, tmp_path: Path) -> None:
        """It lives as long as the server and every entry holds a whole dictionary - the 45 MB
        one of a thousand object project - so how many paths one session can be made to hold is
        not a question to leave to whoever can reach the port."""
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        dump = root / "baseline.json"
        _dumped(root / "p.ddd.json", dump)
        archived = [root / f"baseline_{number}.json" for number in range(MAX_BASELINES + 1)]
        cache: BaselineCache = {}
        for copy in archived:
            shutil.copy2(dump, copy)
            assert compared(revision, copy, root, cache).verdict is True
        assert len(cache) == MAX_BASELINES
        # The oldest fell off; the newest is still there, and the one that fell off is read
        # again rather than refused when it is asked for next.
        assert archived[0].resolve() not in cache
        assert archived[-1].resolve() in cache
        assert compared(revision, archived[0], root, cache).verdict is True


class TestABaselineIsStampedBeforeItIsRead:
    """The files of a baseline are stamped *before* the read and compared with the stamps after it,
    by equality, as the session does for the open project (``Revision``'s "before, never after"):
    a write landing while the read goes on moves the stamp whatever time it gives the file, and
    the entry made of the old bytes is never served. No window, no slack: a file dated ahead of the
    clock is kept like any other.

    What a read learns is which files make the baseline up, so a description is stamped before the
    read by the files the last read of it learned, and before its first read by the files it names
    itself, as the session stamps a project it opens: a flat one is kept from its first read, and
    one naming a sub-project from its second."""

    @staticmethod
    def reads(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
        """Every path ``read_baseline`` is asked for, in order."""
        asked: list[Path] = []
        real = gui_compare.read_baseline

        def counted(path: Path, *arguments: Any, **keywords: Any) -> Any:
            asked.append(path)
            return real(path, *arguments, **keywords)

        monkeypatch.setattr(gui_compare, "read_baseline", counted)
        return asked

    @staticmethod
    def saving(
        monkeypatch: pytest.MonkeyPatch, target: Path, *, keeping: int | None = None
    ) -> None:
        """Make the next read of anything a read during which ``target`` is saved - the second
        writer. ``keeping`` is the time the write gives the file, as ``cp -p`` and an unpacked
        archive give an old one: left out, it is the time of the write."""
        real = gui_compare.read_baseline

        def saved_meanwhile(*arguments: Any, **keywords: Any) -> Any:
            found = real(*arguments, **keywords)
            target.write_text(target.read_text(encoding="utf-8").replace("uint16", "uint8"))
            if keeping is not None:
                os.utime(target, ns=(keeping, keeping))
            return found

        monkeypatch.setattr(gui_compare, "read_baseline", saved_meanwhile)

    def _dump(self, tmp_path: Path) -> tuple[Path, Revision, Path]:
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        dump = root / "baseline.json"
        _dumped(root / "p.ddd.json", dump)
        return root, revision, dump

    def test_a_save_in_the_window_is_not_served_stale(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        root, revision, dump = self._dump(tmp_path)
        real = gui_compare.read_baseline
        self.saving(monkeypatch, dump)
        cache: BaselineCache = {}
        # What was read is what it was - the old bytes, and the answer to them.
        assert compared(revision, dump, root, cache).verdict is True
        monkeypatch.setattr(gui_compare, "read_baseline", real)
        # But it is not kept as though it were the file on disk.
        assert compared(revision, dump, root, cache).verdict is False
        assert main(["compare", str(dump), str(root / "p.ddd.json")]) != EXIT_OK

    @pytest.mark.parametrize("kept", ["the time it had", "an older time"])
    def test_a_write_that_keeps_an_older_time_is_not_served_stale_either(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kept: str
    ) -> None:
        """What ``cp -p``, ``rsync -t`` and an unpacked archive do: the new bytes under a time
        that is not new. Compared with the stamp taken before the read, the size still moves, and
        a time that went back moves it too."""
        root, revision, dump = self._dump(tmp_path)
        before = dump.stat().st_mtime_ns
        real = gui_compare.read_baseline
        self.saving(
            monkeypatch, dump, keeping=before if kept == "the time it had" else before - 10**10
        )
        cache: BaselineCache = {}
        assert compared(revision, dump, root, cache).verdict is True
        monkeypatch.setattr(gui_compare, "read_baseline", real)
        assert compared(revision, dump, root, cache).verdict is False

    def test_an_unchanged_dump_is_read_once(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        root, revision, dump = self._dump(tmp_path)
        asked = self.reads(monkeypatch)
        cache: BaselineCache = {}
        for _ in range(3):
            assert compared(revision, dump, root, cache).verdict is True
        assert len(asked) == 1

    def test_a_file_dated_ahead_of_the_clock_is_kept_like_any_other(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A zip unpacked from another time zone: no window to wait out, so it is read once."""
        root, revision, dump = self._dump(tmp_path)
        ahead = time.time_ns() + 24 * 3600 * 10**9
        os.utime(dump, ns=(ahead, ahead))
        asked = self.reads(monkeypatch)
        cache: BaselineCache = {}
        for _ in range(3):
            assert compared(revision, dump, root, cache).verdict is True
        assert len(asked) == 1

    @pytest.mark.parametrize("entry", ["a.ddd.json", "*.ddd.json"], ids=["a file", "a pattern"])
    def test_a_flat_description_is_kept_from_its_first_read(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str
    ) -> None:
        """The files its own ``includes`` name are stamped before the first read, and where its
        patterns are matched, as the session stamps them before the first analysis of a project it
        opens: nobody waits for a second read of a baseline that nothing has changed."""
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
                "old/p.ddd.json": project("P", entry),
                "old/a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        baseline = root / "old" / "p.ddd.json"
        asked = self.reads(monkeypatch)
        cache: BaselineCache = {}
        for _ in range(4):
            assert compared(revision, baseline, root, cache).verdict is True
        assert len(asked) == 1

    def test_a_description_naming_a_sub_project_is_kept_from_its_second_read(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """What the session cannot name beforehand either: a sub-project's own files have no stamp
        from before the first read, which learns them for the second."""
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
                "old/p.ddd.json": project("P", "sub/q.ddd.json"),
                "old/sub/q.ddd.json": project("Q", "a.ddd.json"),
                "old/sub/a.ddd.json": component(
                    "A", declare("output", "Speed", "uint16", unit="rpm")
                ),
            },
        )
        baseline = root / "old" / "p.ddd.json"
        asked = self.reads(monkeypatch)
        cache: BaselineCache = {}
        for _ in range(4):
            assert compared(revision, baseline, root, cache).verdict is True
        assert len(asked) == 2

    def test_a_save_in_the_window_of_a_description_is_not_served_stale(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
                "old/p.ddd.json": project("P", "a.ddd.json"),
                "old/a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        baseline = root / "old" / "p.ddd.json"
        real = gui_compare.read_baseline
        cache: BaselineCache = {}
        compared(revision, baseline, root, cache)
        assert compared(revision, baseline, root, cache).verdict is True
        # Its component is touched, so that the entry is stale and the next ask reads it again...
        component_file = root / "old" / "a.ddd.json"
        then = component_file.stat().st_mtime_ns - 10**10
        os.utime(component_file, ns=(then, then))
        # ... and saved over while that read goes on, under the time it already has.
        self.saving(monkeypatch, component_file, keeping=then)
        assert compared(revision, baseline, root, cache).verdict is True
        monkeypatch.setattr(gui_compare, "read_baseline", real)
        assert compared(revision, baseline, root, cache).verdict is False

    def test_a_component_saved_on_a_pattern_while_the_baseline_is_read_is_not_missed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """What the read expanded the pattern to is not what it matches when the read ends."""
        root = tmp_path / "project"
        speed, load = declare("local", "Speed", unit="rpm"), declare("output", "Load", unit="%")
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", speed),
                "old/p.ddd.json": project("P", "c/*.ddd.json"),
                "old/c/a.ddd.json": component("A", speed, load),
            },
        )
        baseline = root / "old" / "p.ddd.json"
        real = gui_compare.read_baseline

        def saved_meanwhile(*arguments: Any, **keywords: Any) -> Any:
            found = real(*arguments, **keywords)
            reader = component("B", declare("input", "Load", unit="%"))
            write_tree(root / "old" / "c", {"b.ddd.json": reader})
            moved(root / "old" / "c")
            return found

        monkeypatch.setattr(gui_compare, "read_baseline", saved_meanwhile)
        cache: BaselineCache = {}
        assert compared(revision, baseline, root, cache).verdict is True
        monkeypatch.setattr(gui_compare, "read_baseline", real)
        assert compared(revision, baseline, root, cache).verdict is False

    def test_a_file_that_is_new_to_the_baseline_is_not_stamped_by_the_read_that_found_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An include the last read did not know cannot have been stamped before this one: the
        entry is not kept, and the next read - which knows it - is."""
        root = tmp_path / "project"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
                "old/p.ddd.json": project("P", "a.ddd.json"),
                "old/a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        baseline = root / "old" / "p.ddd.json"
        cache: BaselineCache = {}
        compared(revision, baseline, root, cache)
        compared(revision, baseline, root, cache)
        write_tree(
            root / "old",
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "b.ddd.json": component("B", declare("input", "Speed", "uint16", unit="rpm")),
            },
        )
        asked = self.reads(monkeypatch)
        for _ in range(3):
            assert compared(revision, baseline, root, cache).verdict is True
        assert len(asked) == 2


class TestAPluginOfTheBaselineThatChanged:
    """A baseline given as a description runs the plugins it names, and the server imported each
    once: one edited since is run by its old code, whose word the verdict then is. The commands
    import it afresh, in a process of their own. Told as the project's own plugins are, by
    ``plugin-changed``, among the baseline's findings."""

    OLD: ClassVar[str] = "old/keeping.py"

    def _checkouts(self, tmp_path: Path, **files: object) -> tuple[Revision, Path]:
        """A project, and in ``old`` the checkout it is to replace, each naming its own copy of
        one plugin; ``files`` are written over them. Returns the project's revision, and the
        baseline's description."""
        root = tmp_path / "project"
        written = {
            "p.ddd.json": project("P", plugins=["keeping.py"]),
            "keeping.py": KEEPING_PLUGIN,
            "old/p.ddd.json": project("P", plugins=["keeping.py"]),
            self.OLD: KEEPING_PLUGIN,
        }
        write_tree(root, {**written, **files})
        return first_revision(root, root / "p.ddd.json"), root / "old" / "p.ddd.json"

    @staticmethod
    def _told(revision: Revision, baseline: Path, cache: BaselineCache) -> tuple[Any, ...]:
        """The verdict, each finding of the baseline - its file, its check, its severity and its
        words - and how many statements there are of each severity."""
        result = compared(revision, baseline, revision.project.parent, cache)
        assert result.findings == ()
        carried = [
            (
                filed.file,
                filed.diagnostic.check,
                filed.diagnostic.severity,
                filed.diagnostic.message,
            )
            for filed in result.baseline_findings
        ]
        return result.verdict, carried, result.statements

    @staticmethod
    def _saying(plugin: Path, severity: Severity = Severity.ERROR) -> list[tuple[Any, ...]]:
        """By its whole path: the page has the name alone beside a finding of the baseline."""
        file = plugin.resolve()
        words = f"in the baseline: {changed_words(file.as_posix())}"
        return [(file, "plugin-changed", severity, words)]

    def test_it_is_told_on_its_own_file_and_the_verdict_refuses(self, tmp_path: Path) -> None:
        revision, baseline = self._checkouts(tmp_path)
        plugin = baseline.parent / "keeping.py"
        cache: BaselineCache = {}
        assert self._told(revision, baseline, cache) == (True, [], (0, 0, 0))
        write_tree(plugin.parent, {plugin.name: KEEPING_PLUGIN + "# and another line\n"})
        assert self._told(revision, baseline, cache) == (False, self._saying(plugin), (1, 0, 0))
        # The baseline's, and none of the project's own.
        assert compared(revision, baseline, revision.project.parent, cache).own_errors == 0

    def test_it_is_told_of_a_baseline_served_from_the_cache(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Asked at every comparison, and not when the baseline was read: an edit that leaves the
        file the time and the size it had leaves the entry as it is, and the bytes are others."""
        revision, baseline = self._checkouts(tmp_path)
        plugin = baseline.parent / "keeping.py"
        cache: BaselineCache = {}
        # Twice: the plugin is no file the description includes, so it is stamped before the
        # second read, which is the first one kept.
        for _ in range(2):
            assert self._told(revision, baseline, cache) == (True, [], (0, 0, 0))
        asked = TestABaselineIsStampedBeforeItIsRead.reads(monkeypatch)
        before = plugin.stat()
        write_tree(plugin.parent, {plugin.name: KEEPING_PLUGIN.replace("one", "two")})
        os.utime(plugin, ns=(before.st_atime_ns, before.st_mtime_ns))
        for _ in range(2):
            assert self._told(revision, baseline, cache) == (
                False,
                self._saying(plugin),
                (1, 0, 0),
            )
        assert asked == []

    def test_it_is_told_no_more_once_the_file_holds_the_bytes_it_was_imported_from(
        self, tmp_path: Path
    ) -> None:
        revision, baseline = self._checkouts(tmp_path)
        plugin = baseline.parent / "keeping.py"
        cache: BaselineCache = {}
        assert self._told(revision, baseline, cache) == (True, [], (0, 0, 0))
        write_tree(plugin.parent, {plugin.name: KEEPING_PLUGIN.replace("one", "two")})
        assert self._told(revision, baseline, cache) == (False, self._saying(plugin), (1, 0, 0))
        write_tree(plugin.parent, {plugin.name: KEEPING_PLUGIN})
        assert self._told(revision, baseline, cache) == (True, [], (0, 0, 0))

    @pytest.mark.parametrize(
        ("builds", "graded"),
        [
            ([{"severity": ["plugin-changed=warning"]}], Severity.WARNING),
            ([{"severity": ["plugin-changed=ignore"]}], None),
            ([{"severity": ["plugin-changed=warning"], "strict": True}], Severity.ERROR),
            ([{"severity": ["plugin-changed=ignore"]}, {}], Severity.ERROR),
            (
                [{"severity": ["plugin-changed=ignore"]}, {"severity": ["plugin-changed=info"]}],
                Severity.INFO,
            ),
        ],
        ids=["a warning", "silenced", "a warning under --strict", "by one of two", "by both"],
    )
    def test_the_build_records_grade_it(
        self, tmp_path: Path, builds: list[dict[str, Any]], graded: Severity | None
    ) -> None:
        """As they grade what the comparison files, at the strictest any of them gives: that the
        server runs old code is no fault of the baseline's, which is read without what a project
        asks of itself."""
        root = tmp_path / "project"
        for number, build in enumerate(builds):
            build_record(root, root / "p.ddd.json", image=f"fw{number}", **build)
        revision, baseline = self._checkouts(tmp_path)
        plugin = baseline.parent / "keeping.py"
        cache: BaselineCache = {}
        assert self._told(revision, baseline, cache) == (True, [], (0, 0, 0))
        write_tree(plugin.parent, {plugin.name: KEEPING_PLUGIN.replace("one", "two")})
        assert self._told(revision, baseline, cache) == (
            graded is not Severity.ERROR,
            [] if graded is None else self._saying(plugin, graded),
            tuple(
                int(graded is severity)
                for severity in (Severity.ERROR, Severity.WARNING, Severity.INFO)
            ),
        )

    def test_each_one_that_changed_is_told_and_none_that_did_not(self, tmp_path: Path) -> None:
        """In the order of their paths, whichever way the baseline lists them. Two of these are
        packages, and their files have one name."""
        names = ["later/__init__.py", "keeping/__init__.py", "kept.py"]
        named = project("P", plugins=names)
        revision, baseline = self._checkouts(
            tmp_path,
            **{"p.ddd.json": named, "old/p.ddd.json": named},
            **{
                f"{side}{name}": KEEPING_PLUGIN.replace(
                    '"keeping"', f'"{name.removesuffix(".py").split("/")[0]}"'
                )
                for side in ("", "old/")
                for name in names
            },
        )
        cache: BaselineCache = {}
        assert self._told(revision, baseline, cache) == (True, [], (0, 0, 0))
        later, keeping, _ = (baseline.parent / name for name in names)
        for plugin in (later, keeping):
            write_tree(plugin.parent, {plugin.name: KEEPING_PLUGIN.replace("one", "two")})
        assert self._told(revision, baseline, cache) == (
            False,
            [*self._saying(keeping), *self._saying(later)],
            (2, 0, 0),
        )

    def test_a_plugin_that_a_sub_project_of_the_baseline_names_is_told(
        self, tmp_path: Path
    ) -> None:
        revision, baseline = self._checkouts(
            tmp_path,
            **{
                "old/p.ddd.json": project("P", "sub/s.ddd.json"),
                "old/sub/s.ddd.json": project("S", plugins=["../keeping.py"]),
            },
        )
        plugin = baseline.parent / "keeping.py"
        cache: BaselineCache = {}
        assert self._told(revision, baseline, cache) == (True, [], (0, 0, 0))
        write_tree(plugin.parent, {plugin.name: KEEPING_PLUGIN.replace("one", "two")})
        assert self._told(revision, baseline, cache) == (False, self._saying(plugin), (1, 0, 0))

    def test_a_plugin_named_as_a_module_is_told_nothing_of(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """As the project's own is not (``SPEC.md`` section 3.11): the environment imports it as it
        imports any other module."""
        site = tmp_path / "site"
        write_tree(site, {"keeping_by_name.py": KEEPING_PLUGIN})
        monkeypatch.syspath_prepend(str(site))
        named = project("P", plugins=["keeping_by_name"])
        revision, baseline = self._checkouts(
            tmp_path, **{"p.ddd.json": named, "old/p.ddd.json": named}
        )
        cache: BaselineCache = {}
        assert self._told(revision, baseline, cache) == (True, [], (0, 0, 0))
        changed = KEEPING_PLUGIN.replace("one", "two")
        (site / "keeping_by_name.py").write_text(changed, encoding="utf-8")
        assert self._told(revision, baseline, cache) == (True, [], (0, 0, 0))

    def test_a_dump_runs_no_plugin_and_is_told_nothing_of(self, tmp_path: Path) -> None:
        revision, baseline = self._checkouts(tmp_path)
        dump = revision.project.parent / "old.json"
        _dumped(baseline, dump)
        (baseline.parent / "keeping.py").write_text("changed = True\n", encoding="utf-8")
        assert self._told(revision, dump, {}) == (True, [], (0, 0, 0))

    def test_a_project_compared_with_itself_has_it_on_both_sides(self, tmp_path: Path) -> None:
        """As it has each of its own errors, which the baseline carries over: the two are one
        project, and one is told of each."""
        root = tmp_path / "project"
        write_tree(
            root,
            {
                "p.ddd.json": project("P", plugins=["keeping.py"]),
                "keeping.py": KEEPING_PLUGIN,
            },
        )
        session = opened_and_settled(root / "p.ddd.json")
        plugin = root / "keeping.py"
        write_tree(plugin.parent, {plugin.name: KEEPING_PLUGIN.replace("one", "two")})
        moved(plugin)
        assert session.poll() is True
        revision = session.revision
        assert revision is not None
        cache: BaselineCache = {}
        assert self._told(revision, root / "p.ddd.json", cache) == (
            False,
            self._saying(plugin),
            (1, 0, 0),
        )
        assert compared(revision, root / "p.ddd.json", root, cache).own_errors == 1


MENDED_CHECK_PLUGIN = RAISING_CHECK_PLUGIN.replace(
    'raise RuntimeError("this hook is broken")', "return None"
)

STRICT_BLOCK_PLUGIN = """
from pydantic import BaseModel

from ddd.plugins import Plugin


class Block(BaseModel):
    level: int


PLUGIN = Plugin(name="old", project_model=Block)
"""
"""A plugin whose model refuses a block of another type, a finding of the baseline and no defect
of the plugin."""


class TestARefusalSaysThatAPluginChanged:
    """A baseline refused for what a plugin of its own does is refused in the same words once the
    plugin is mended, the server running the code it imported: the refusal says so, or its reader
    mends a file that is right. A refusal is no finding, and has nothing else to say it by."""

    @pytest.mark.parametrize(
        ("source", "mended", "block", "reason"),
        [
            (RAISING_CHECK_PLUGIN, MENDED_CHECK_PLUGIN, {}, "failed in its check hook"),
            (
                STRICT_BLOCK_PLUGIN,
                STRICT_BLOCK_PLUGIN.replace("level: int", "level: str"),
                {"extensions": {"old": {"level": "high"}}},
                "Input should be a valid integer",
            ),
            ("RULES = ()\n", MENDED_CHECK_PLUGIN, {}, "exposes no PLUGIN"),
        ],
        ids=["a hook that raises", "a model that refuses a block", "no plugin in it"],
    )
    @pytest.mark.parametrize("severity", [[], ["plugin-changed=ignore"]], ids=["", "silenced"])
    def test_a_plugin_mended_is_told(
        self,
        tmp_path: Path,
        source: str,
        mended: str,
        block: dict[str, Any],
        reason: str,
        severity: list[str],
    ) -> None:
        assert mended != source
        root = tmp_path / "project"
        build_record(root, root / "p.ddd.json", severity=severity)
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P"),
                "old/tools/old.py": source,
                "old/p.ddd.json": project("P", plugins=["tools/old.py"], **block),
            },
        )
        baseline = root / "old" / "p.ddd.json"
        cache: BaselineCache = {}

        def refusal() -> str:
            with pytest.raises(BaselineRefusedError) as refused:
                compared(revision, baseline, root, cache)
            return str(refused.value)

        before = refusal()
        assert reason in before
        assert "changed since" not in before
        (root / "old" / "tools" / "old.py").write_text(mended, encoding="utf-8")
        assert refusal() == f"{before}; {changed_words(posix(root, 'old/tools/old.py'))}"

    def test_a_plugin_whose_import_failed_is_imported_again(self, tmp_path: Path) -> None:
        """Nothing of it was kept: mended, it is read as it stands, and no restart is asked for."""
        root = tmp_path / "project"
        broken = "raise RuntimeError('not yet')\n"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P"),
                "old/tools/old.py": broken,
                "old/p.ddd.json": project("P", plugins=["tools/old.py"]),
            },
        )
        baseline = root / "old" / "p.ddd.json"
        for source in (broken, f"{broken}# still\n"):
            write_tree(root / "old" / "tools", {"old.py": source})
            with pytest.raises(BaselineRefusedError) as refused:
                compared(revision, baseline, root, {})
            assert "not yet" in str(refused.value)
            assert "changed since" not in str(refused.value)
        write_tree(root / "old" / "tools", {"old.py": MENDED_CHECK_PLUGIN})
        result = compared(revision, baseline, root, {})
        assert (result.verdict, result.baseline_findings) == (True, ())

    def test_a_module_that_a_failed_import_had_imported_is_kept(self, tmp_path: Path) -> None:
        """As python keeps it, so that mending it alone is not enough, and nothing in the refusal
        says so: the guide does. One whose own import failed is imported again like the plugin."""
        root = tmp_path / "project"
        package = root / "old" / "tools"
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P"),
                "old/tools/__init__.py": f"from .rules import RULES\n{MENDED_CHECK_PLUGIN}",
                "old/tools/rules.py": "raise RuntimeError('not yet')\n",
                "old/p.ddd.json": project("P", plugins=["tools/__init__.py"]),
            },
        )
        baseline = root / "old" / "p.ddd.json"

        def refusal() -> str:
            with pytest.raises(BaselineRefusedError) as refused:
                compared(revision, baseline, root, {})
            return str(refused.value)

        assert "not yet" in refusal()
        write_tree(package, {"rules.py": "NOTHING = 0\n"})
        before = refusal()
        assert "cannot import name 'RULES'" in before
        write_tree(package, {"rules.py": "RULES = 0\n"})
        assert refusal() == before

    def test_each_one_that_changed_is_told_in_the_order_of_their_paths(
        self, tmp_path: Path
    ) -> None:
        """A sub-project's as the project's own, and none that did not change: which of them the
        reason is of, the server cannot say. By its whole path, since a refusal has nothing beside
        it that says where the file is, and two packages are two files named ``__init__.py``."""
        root = tmp_path / "project"
        names = [f"kept_{letter}" for letter in "fbdaec"]
        revision = _revision(
            root,
            {
                "p.ddd.json": project("P"),
                **{
                    f"old/{name}.py": KEEPING_PLUGIN.replace('"keeping"', f'"{name}"')
                    for name in names
                },
                "old/old.py": RAISING_CHECK_PLUGIN,
                "old/p.ddd.json": project(
                    "P",
                    "sub/s.ddd.json",
                    plugins=[f"{name}.py" for name in names[:3]] + ["old.py"],
                ),
                "old/sub/s.ddd.json": project("S", plugins=[f"../{name}.py" for name in names[3:]]),
            },
        )
        baseline = root / "old" / "p.ddd.json"
        with pytest.raises(BaselineRefusedError) as before:
            compared(revision, baseline, root, {})
        for name in names[1:]:
            with (root / "old" / f"{name}.py").open("a", encoding="utf-8") as plugin:
                plugin.write("# edited\n")
        with pytest.raises(BaselineRefusedError) as refused:
            compared(revision, baseline, root, {})
        told = [posix(root, f"old/{name}.py") for name in sorted(names[1:])]
        assert str(refused.value) == f"{before.value}; {changed_words(*told)}"


class TestTheTabReadsABaselineUnderTheProjectsRelaxations:
    """What ``ddd compare -W missing-producer=ignore`` does for the project's relaxation, the tab
    does for the build records' own: the strictest build that relaxes it."""

    FILES: ClassVar[dict[str, object]] = {
        "p.ddd.json": project("P", "b.ddd.json"),
        "b.ddd.json": component("B", declare("input", "Ghost", unit="rpm")),
        "old/p.ddd.json": project("P", "b.ddd.json"),
        "old/b.ddd.json": component("B", declare("input", "Ghost", unit="rpm")),
    }

    def _revision(self, root: Path, *severities: list[str]) -> Revision:
        if not (root / "p.ddd.json").exists():
            write_tree(root, self.FILES)
        for number, severity in enumerate(severities):
            build_record(root, root / "p.ddd.json", image=f"fw{number}", severity=severity)
        session = Session(root)
        session.open(root / "p.ddd.json")
        assert session.revision is not None
        return session.revision

    def test_a_relaxed_check_of_the_baseline_is_not_carried(self, tmp_path: Path) -> None:
        root = tmp_path / "project"
        revision = self._revision(root, ["missing-producer=ignore"])
        result = compared(revision, root / "old" / "p.ddd.json", root, {})
        assert result.baseline_findings == ()
        assert result.verdict is True

    def test_a_project_that_relaxes_nothing_carries_it(self, tmp_path: Path) -> None:
        root = tmp_path / "project"
        revision = self._revision(root)
        result = compared(revision, root / "old" / "p.ddd.json", root, {})
        assert [f.diagnostic.check for f in result.baseline_findings] == ["missing-producer"]
        assert result.verdict is False

    def test_a_check_one_build_relaxes_and_another_does_not_is_not_relaxed(
        self, tmp_path: Path
    ) -> None:
        root = tmp_path / "project"
        revision = self._revision(root, ["missing-producer=ignore"], [])
        result = compared(revision, root / "old" / "p.ddd.json", root, {})
        assert [f.diagnostic.check for f in result.baseline_findings] == ["missing-producer"]

    def test_the_least_relaxed_of_the_builds_that_relax_it_governs(self, tmp_path: Path) -> None:
        root = tmp_path / "project"
        revision = self._revision(root, ["missing-producer=ignore"], ["missing-producer=warning"])
        result = compared(revision, root / "old" / "p.ddd.json", root, {})
        assert result.baseline_findings == ()
        assert _relaxed_by(revision) == {"missing-producer": Severity.WARNING}

    def test_a_cached_baseline_is_read_again_for_other_relaxations(self, tmp_path: Path) -> None:
        root = tmp_path / "project"
        write_tree(root, self.FILES)
        cache: BaselineCache = {}
        plain = self._revision(root)
        # Twice, the second served from the cache: a flat description is kept from its first read.
        assert compared(plain, root / "old" / "p.ddd.json", root, cache).verdict is False
        assert compared(plain, root / "old" / "p.ddd.json", root, cache).verdict is False
        relaxed = self._revision(root, ["missing-producer=ignore"])
        assert compared(relaxed, root / "old" / "p.ddd.json", root, cache).verdict is True
        assert len(cache) == 1
