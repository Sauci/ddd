"""Tests of the plugin mechanism: the object, loading, the keys, the blocks and the hooks.

The example plugin under ``examples/plugins`` is tested separately; what is tested here is
the api it is written against, with a plugin small enough to live in this file.
"""

from __future__ import annotations

import errno
import importlib.util
import json
import os
import re
import shutil
import sys
import threading
import types
import zipfile
from importlib.machinery import ModuleSpec, SourceFileLoader
from pathlib import Path

import jsonschema
import pytest
from pydantic import BaseModel, ValidationError

from conftest import (
    SAYING_PLUGIN,
    TEMPLATES,
    checks,
    component,
    declare,
    directory_link,
    looped,
    messages,
    project,
    run_analysis,
    write_tree,
)
from ddd.analysis import analyze
from ddd.backends import CBackend, GeneratedFile, render
from ddd.build_info import BuildInfo
from ddd.cli import (
    EXIT_FINDINGS,
    EXIT_OK,
    EXIT_USAGE,
    _plugin_artefact,
    _plugins_from_arguments,
    main,
    schema_text,
)
from ddd.deliveries import load_dictionary
from ddd.diagnostics import (
    CHECKS,
    CheckInfo,
    DiagnosticBag,
    Location,
    Severity,
    SeverityPolicy,
    UnknownCheckError,
)
from ddd.ir import DICTIONARY_FORMAT, DataDictionary
from ddd.loading import load_workspace
from ddd.lsp.diagnostics import analyse_standalone, run_build, run_project
from ddd.models import ComponentFile, ProjectFile
from ddd.plugins import (
    CheckContext,
    CompareContext,
    Plugin,
    PluginError,
    PluginInvalidError,
    PluginNotFoundError,
    backend_of,
    changed_since_imported,
    imported_files,
    load_plugin,
    settings_of,
)

TAG_PLUGIN = '''
"""A plugin that tags an object; the smallest consumer of every hook."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from ddd.backends import GeneratedFile
from ddd.diagnostics import CheckInfo, Severity
from ddd.ir import DataDictionary
from ddd.plugins import CheckContext, CompareContext, GenerateContext, Plugin


class Tag(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    tag: str


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    prefix: str = ""


def check(context: CheckContext) -> None:
    assert isinstance(context.settings, Settings)
    for entry in (*context.dictionary.objects, *context.dictionary.instances):
        block = entry.extensions.get("tag")
        if block is not None and not block["tag"].startswith(context.settings.prefix):
            context.bag.add(
                "tag/bad-prefix",
                f"'{entry.name}' is tagged '{block['tag']}', outside '{context.settings.prefix}'",
                context.locate(entry.name),
            )


def compare(context: CompareContext) -> None:
    for entry in context.candidate.objects:
        was = context.baseline.by_name.get(entry.name)
        if was is not None and was.extensions.get("tag") != entry.extensions.get("tag"):
            context.bag.add(
                "tag/retagged", f"'{entry.name}' was retagged", context.locate(entry.name)
            )


class TagBackend:
    name = "tag"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
        lines = [
            f"{entry.name} {entry.extensions['tag']['tag']}"
            for entry in dictionary.objects
            if "tag" in entry.extensions
        ]
        return [GeneratedFile(output_dir / "tags.txt", "\\n".join(lines) + "\\n")]


def backend(context: GenerateContext) -> TagBackend:
    assert isinstance(context.settings, Settings)
    return TagBackend(context.settings)


PLUGIN = Plugin(
    name="tag",
    object_model=Tag,
    project_model=Settings,
    checks=(
        CheckInfo("tag/bad-prefix", Severity.WARNING, "a tag is outside the project's prefix"),
        CheckInfo("tag/retagged", Severity.ERROR, "the tag of an object changed"),
    ),
    check=check,
    compare=compare,
    backend=backend,
)
'''


TAGGED = r"at line \d+ of '[^']*tag_plugin\.py'"
"""Where a failure of the tag plugin's own code is said to be, in a test that varies its line."""

AN_EXTENSIONS_BLOCK = r"an 'extensions' block at line \d+ of '[^']*model_plugin\.py'"
"""What a failing model of the broken plugin was validating, and where it failed."""

BROKEN_AT_IMPORT = r"failed to import at line 1 of '[^']*broken\.py': RuntimeError: boom"
"""What a plugin file whose one line raises is reported as."""


def write_plugin(base: Path, name: str = "tag_plugin.py", source: str = TAG_PLUGIN) -> Path:
    path = base / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


class TestThePluginObject:
    def test_a_plugin_needs_nothing_but_a_name(self) -> None:
        plugin = Plugin(name="bare")
        assert plugin.object_model is None
        assert plugin.checks == ()

    @pytest.mark.parametrize("name", ["Tag", "1tag", "tag-x", "", "tag/x"])
    def test_a_name_is_a_lowercase_identifier(self, name: str) -> None:
        with pytest.raises(ValueError, match="lowercase identifier"):
            Plugin(name=name)

    @pytest.mark.parametrize("identifier", ["bad-prefix", "other/bad-prefix", "tag/Bad", "tag/"])
    def test_a_check_is_spelled_with_the_plugin_name_and_a_slash(self, identifier: str) -> None:
        with pytest.raises(ValueError, match="is not spelled 'tag/<check>'"):
            Plugin(name="tag", checks=(CheckInfo(identifier, Severity.ERROR, "x"),))

    def test_a_check_is_registered_once(self) -> None:
        info = CheckInfo("tag/twice", Severity.ERROR, "x")
        with pytest.raises(ValueError, match="registers check 'tag/twice' twice"):
            Plugin(name="tag", checks=(info, info))

    @pytest.mark.parametrize(("stated", "named"), [("warning", "str"), (None, "NoneType")])
    def test_a_checks_default_severity_is_held_to_a_severity(
        self, stated: object, named: str
    ) -> None:
        """``"warning"`` is a string and no severity, and a check registered with one is refused
        where the entry is made, in the words the bag refuses a finding's severity in: taken, it
        would fail the first run that reports it as an unexpected ``AttributeError``, and
        ``ddd checks`` once it had listed the built-in checks."""
        with pytest.raises(
            TypeError,
            match=rf"^the default severity of check 'tag/x' must be a Severity, not {named}$",
        ):
            CheckInfo("tag/x", stated, "d")  # type: ignore[arg-type]


SELF_AWARE_PLUGIN = """
import sys

from ddd.plugins import Plugin

assert sys.modules[__name__] is not None

PLUGIN = Plugin(name="selfaware")
"""


class TestLoading:
    def test_a_path_is_relative_to_the_base(self, tmp_path: Path) -> None:
        write_plugin(tmp_path / "tools")
        plugin = load_plugin("tools/tag_plugin.py", tmp_path)
        assert plugin.name == "tag"

    def test_an_absolute_path_is_taken_as_written(self, tmp_path: Path) -> None:
        path = write_plugin(tmp_path)
        assert load_plugin(str(path), Path("/elsewhere")).name == "tag"

    def test_the_same_file_loads_to_the_same_object(self, tmp_path: Path) -> None:
        """Which is what lets the loader tell 'named twice' from 'two plugins, one name'."""
        write_plugin(tmp_path)
        assert load_plugin("tag_plugin.py", tmp_path) is load_plugin("./tag_plugin.py", tmp_path)

    def test_a_module_name_imports_from_the_environment(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_plugin(tmp_path, "installed_tag_plugin.py")
        monkeypatch.syspath_prepend(str(tmp_path))
        try:
            assert load_plugin("installed_tag_plugin", tmp_path).name == "tag"
        finally:
            sys.modules.pop("installed_tag_plugin", None)

    def test_a_missing_file_is_not_found(self, tmp_path: Path) -> None:
        with pytest.raises(PluginNotFoundError, match="does not exist"):
            load_plugin("nowhere.py", tmp_path)

    def test_a_missing_module_is_not_found(self, tmp_path: Path) -> None:
        with pytest.raises(PluginNotFoundError, match="not an importable module"):
            load_plugin("ddd_no_such_plugin_module", tmp_path)

    def test_a_dotted_module_whose_package_is_absent_is_not_found_like_one_without_a_dot(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(PluginNotFoundError) as raised:
            load_plugin("ddd_no_such_package.rules", tmp_path)
        assert str(raised.value) == (
            "plugin 'ddd_no_such_package.rules' is not an importable module"
        )

    def test_a_dotted_module_missing_from_a_package_that_is_there_is_not_found(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        package = tmp_path / "ddd_present_package"
        package.mkdir()
        (package / "__init__.py").write_text("", encoding="utf-8")
        monkeypatch.syspath_prepend(str(tmp_path))
        try:
            with pytest.raises(PluginNotFoundError) as raised:
                load_plugin("ddd_present_package.rules", tmp_path)
        finally:
            sys.modules.pop("ddd_present_package", None)
        assert str(raised.value) == (
            "plugin 'ddd_present_package.rules' is not an importable module"
        )

    def test_a_file_that_raises_on_import_is_invalid(self, tmp_path: Path) -> None:
        write_plugin(tmp_path, "broken.py", "raise RuntimeError('boom')\n")
        with pytest.raises(PluginInvalidError, match=BROKEN_AT_IMPORT):
            load_plugin("broken.py", tmp_path)

    def test_a_broken_plugin_is_not_cached_so_a_second_load_reports_again(
        self, tmp_path: Path
    ) -> None:
        """Registering the module before running it must not leave a half-run module cached
        on failure: it is popped in the ``except``, or a second load would find it sitting in
        ``sys.modules`` and skip re-reporting the very failure that never got fixed."""
        write_plugin(tmp_path, "broken.py", "raise RuntimeError('boom')\n")
        with pytest.raises(PluginInvalidError, match=BROKEN_AT_IMPORT):
            load_plugin("broken.py", tmp_path)
        with pytest.raises(PluginInvalidError, match=BROKEN_AT_IMPORT):
            load_plugin("broken.py", tmp_path)

    def test_a_plugin_body_sees_its_own_module_already_registered(self, tmp_path: Path) -> None:
        """The importlib recipe registers a module before running it, precisely so its own
        body can find itself in ``sys.modules`` - which is what a dataclass under ``from
        __future__ import annotations`` needs, to resolve its own forward references."""
        write_plugin(tmp_path, "selfaware.py", SELF_AWARE_PLUGIN)
        assert load_plugin("selfaware.py", tmp_path).name == "selfaware"

    def test_a_plugin_exiting_during_import_is_not_cached_so_a_second_load_reports_again(
        self, tmp_path: Path
    ) -> None:
        """``SystemExit`` is not an ``Exception``, yet it must not skip the pop that keeps a failed
        import from being cached, or a second load in the same process - the language server
        re-analysing after every keystroke - would find the half-run module already registered and
        report 'exposes no PLUGIN' instead of the real failure."""
        write_plugin(tmp_path, "exits.py", "import sys\n\nsys.exit(3)\n")
        exited = r"exited during import at line 3 of '[^']*exits\.py': SystemExit\(3\)"
        with pytest.raises(PluginInvalidError, match=exited):
            load_plugin("exits.py", tmp_path)
        with pytest.raises(PluginInvalidError, match=exited):
            load_plugin("exits.py", tmp_path)

    def test_a_keyboardinterrupt_during_import_still_interrupts_and_is_not_cached(
        self, tmp_path: Path
    ) -> None:
        """Only ``SystemExit`` becomes the plugin's own error; anything else - a
        ``KeyboardInterrupt`` above all - is not this plugin's failure and still has to
        interrupt. The half-run module must not be left cached either: the plugin's body
        records the name ``_load_from_path`` registered it under (``__name__``, read from
        inside its own execution) before interrupting, so the test can confirm that name is
        gone from ``sys.modules`` afterwards without reproducing the digest scheme itself."""
        marker = tmp_path / "name.txt"
        source = (
            "from pathlib import Path\n\n"
            f"Path({marker.as_posix()!r}).write_text(__name__, encoding='utf-8')\n"
            "raise KeyboardInterrupt\n"
        )
        write_plugin(tmp_path, "interrupts.py", source)
        with pytest.raises(KeyboardInterrupt):
            load_plugin("interrupts.py", tmp_path)
        assert marker.read_text(encoding="utf-8") not in sys.modules

    def test_a_module_whose_own_import_is_missing_is_invalid(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The module exists; something it needs does not. That is not 'not found'."""
        write_plugin(tmp_path, "needs_dep.py", "import ddd_no_such_dependency\n")
        monkeypatch.syspath_prepend(str(tmp_path))
        try:
            with pytest.raises(PluginInvalidError, match="failed to import"):
                load_plugin("needs_dep", tmp_path)
        finally:
            sys.modules.pop("needs_dep", None)

    def test_a_module_whose_name_extends_a_missing_dependencys_name_is_invalid(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """'reqplugin' importing missing 'req' is not 'reqplugin' itself being missing: a raw
        prefix match would say so, but the dotted-path boundary does not."""
        write_plugin(tmp_path, "reqplugin.py", "import req\n")
        monkeypatch.syspath_prepend(str(tmp_path))
        try:
            with pytest.raises(PluginInvalidError, match="failed to import"):
                load_plugin("reqplugin", tmp_path)
        finally:
            sys.modules.pop("reqplugin", None)

    def test_a_module_that_raises_on_import_is_invalid(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_plugin(tmp_path, "raises_on_import.py", "raise RuntimeError('boom')\n")
        monkeypatch.syspath_prepend(str(tmp_path))
        try:
            with pytest.raises(
                PluginInvalidError,
                match=r"failed to import at line 1 of '[^']*raises_on_import\.py': "
                r"RuntimeError: boom",
            ):
                load_plugin("raises_on_import", tmp_path)
        finally:
            sys.modules.pop("raises_on_import", None)

    def test_a_module_package_that_exits_during_import_is_invalid_not_a_process_exit(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """For the dotted-name path: ``SystemExit`` is not an ``Exception``, yet it must not escape
        ``_import`` uncaught, taking ``ddd``'s own exit code and process down with it instead of
        being reported as the plugin's own failure."""
        package = tmp_path / "exits_pkg"
        package.mkdir()
        (package / "__init__.py").write_text("import sys\n\nsys.exit(2)\n", encoding="utf-8")
        monkeypatch.syspath_prepend(str(tmp_path))
        try:
            with pytest.raises(
                PluginInvalidError,
                match=r"exited during import at line 3 of '[^']*exits_pkg/__init__\.py': "
                r"SystemExit\(2\)",
            ):
                load_plugin("exits_pkg", tmp_path)
        finally:
            sys.modules.pop("exits_pkg", None)

    def test_a_module_without_a_plugin_object_is_invalid(self, tmp_path: Path) -> None:
        write_plugin(tmp_path, "empty.py", "X = 1\n")
        with pytest.raises(PluginInvalidError, match="exposes no PLUGIN"):
            load_plugin("empty.py", tmp_path)

    def test_a_plugin_object_of_the_wrong_type_is_invalid(self, tmp_path: Path) -> None:
        write_plugin(tmp_path, "wrong.py", "PLUGIN = object()\n")
        with pytest.raises(PluginInvalidError, match="exposes no PLUGIN"):
            load_plugin("wrong.py", tmp_path)


def saying(words: str) -> str:
    return SAYING_PLUGIN.format(words=words)


def stamped_back(path: Path) -> None:
    """``path``'s modification time moved back ten seconds: a stamp that moved, whatever the
    clock's granularity."""
    status = path.stat()
    os.utime(path, ns=(status.st_atime_ns, status.st_mtime_ns - 10**10))


class TestWhatAProcessImported:
    """A module is imported once per process, and a plugin named by its path is one module object
    per file, handed out again by every later load: a file edited since holds other bytes than the
    module was run from. What each was run from is kept as it is imported, for ``ddd gui`` to tell
    such a plugin changed (:func:`ddd.plugins.changed_since_imported`)."""

    def test_a_plugin_saved_with_other_bytes_since_is_changed(self, tmp_path: Path) -> None:
        path = write_plugin(tmp_path, "plug.py", saying("OLD WORDS"))
        load_plugin("plug.py", tmp_path)
        assert changed_since_imported(path.resolve()) is False
        path.write_text(saying("NEW WORDS"), encoding="utf-8")
        assert changed_since_imported(path.resolve()) is True

    def test_a_plugin_saved_with_the_same_bytes_since_is_not(self, tmp_path: Path) -> None:
        """A stamp that moved over the same bytes is no change."""
        path = write_plugin(tmp_path, "plug.py", saying("OLD WORDS"))
        load_plugin("plug.py", tmp_path)
        path.write_bytes(path.read_bytes())
        stamped_back(path)
        assert changed_since_imported(path.resolve()) is False

    def test_a_file_no_plugin_was_imported_from_is_not(self, tmp_path: Path) -> None:
        """Its first load runs what it holds, whatever that is."""
        path = write_plugin(tmp_path, "plug.py", saying("OLD WORDS"))
        assert changed_since_imported(path.resolve()) is False

    def test_a_plugin_that_failed_to_import_is_not_once_mended(self, tmp_path: Path) -> None:
        """Nothing of it is kept, so the next load imports the mended file afresh."""
        path = write_plugin(tmp_path, "plug.py", "raise RuntimeError('boom')\n")
        with pytest.raises(PluginInvalidError, match="boom"):
            load_plugin("plug.py", tmp_path)
        path.write_text(saying("NEW WORDS"), encoding="utf-8")
        assert changed_since_imported(path.resolve()) is False
        assert load_plugin("plug.py", tmp_path).name == "plug"

    def test_a_plugin_removed_since_is_not(self, tmp_path: Path) -> None:
        """A load reports the file gone, ``plugin-not-found``, and hands its module to nobody."""
        path = write_plugin(tmp_path, "plug.py", saying("OLD WORDS"))
        load_plugin("plug.py", tmp_path)
        resolved = path.resolve()
        path.unlink()
        assert changed_since_imported(resolved) is False
        with pytest.raises(PluginNotFoundError, match="does not exist"):
            load_plugin("plug.py", tmp_path)

    def test_a_plugin_that_cannot_be_read_since_is(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A load still hands its module out, where an import afresh would fail to read the file:
        the bytes it was run from are not what the file gives now."""
        path = write_plugin(tmp_path, "plug.py", saying("OLD WORDS"))
        load_plugin("plug.py", tmp_path)
        resolved = path.resolve()
        real = Path.read_bytes

        def refused(self: Path) -> bytes:
            if self == resolved:
                raise PermissionError(13, "Permission denied", str(self))
            return real(self)

        monkeypatch.setattr(Path, "read_bytes", refused)
        assert changed_since_imported(resolved) is True
        assert load_plugin("plug.py", tmp_path).name == "plug"

    def test_the_bytes_it_was_run_from_are_read_before_it_runs(self, tmp_path: Path) -> None:
        """A plugin whose body saves its own file again: the module holds what was there before,
        and a save landing as the module is imported is a change, never one missed."""
        body = (
            "from pathlib import Path\n\n"
            "from ddd.plugins import Plugin\n\n"
            "Path(__file__).write_text('PLUGIN = None\\n', encoding='utf-8')\n"
            "PLUGIN = Plugin(name='rewrites')\n"
        )
        path = write_plugin(tmp_path, "rewrites.py", body)
        assert load_plugin("rewrites.py", tmp_path).name == "rewrites"
        assert changed_since_imported(path.resolve()) is True

    def test_a_plugin_under_a_directory_named_in_no_utf_8_loads_and_is_told(
        self, tmp_path: Path
    ) -> None:
        """``caf\\xe9``, a directory named in Latin-1 as an old archive leaves one, which python
        spells with a lone surrogate: the module is named, and what it was run from kept, by its
        path all the same."""
        directory = tmp_path / "caf\udce9"
        directory.mkdir()
        path = write_plugin(directory, "plug.py", saying("OLD WORDS"))
        assert load_plugin(str(path), tmp_path).name == "plug"
        assert changed_since_imported(path.resolve()) is False
        path.write_text(saying("NEW WORDS"), encoding="utf-8")
        assert changed_since_imported(path.resolve()) is True

    def test_ddd_check_never_files_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``plugin-changed`` is ``ddd gui``'s alone: ``ddd check`` imports every plugin afresh, in
        a process of its own. Run in this one, which holds the module of the old bytes, neither it
        nor the language server's analysis files it."""
        path = write_plugin(tmp_path, "plug.py", saying("OLD WORDS"))
        write_tree(tmp_path, {"p.ddd.json": project("P", plugins=["plug.py"])})
        project_file = tmp_path / "p.ddd.json"
        assert main(["check", str(project_file)]) == EXIT_OK
        path.write_text(saying("NEW WORDS"), encoding="utf-8")
        assert changed_since_imported(path.resolve()) is True
        capsys.readouterr()
        assert main(["check", str(project_file), "--format", "json"]) == EXIT_OK
        reported = json.loads(capsys.readouterr().out)["diagnostics"]
        assert [entry["check"] for entry in reported] == ["plug/say"]
        assert [finding.check for finding in run_project(project_file.resolve()).bag] == [
            "plug/say"
        ]

    def test_it_is_an_error_any_build_may_grade_otherwise(self) -> None:
        """Every finding of an analysis after the edit is the old code's, so it is an error by
        default; the project was read whole all the same, so a build may grade it as any other."""
        info = CHECKS["plugin-changed"]
        assert info.default_severity is Severity.ERROR
        assert info.overridable
        assert not info.needs_every_component
        assert not info.comparison


class Mute:
    """An object that answers nothing it is asked, not what its class is."""

    def __getattribute__(self, name: str) -> object:
        raise RuntimeError(f"asked for {name}")


class TestTheFilesPythonImported:
    """The files a run read as code: :func:`ddd.plugins.imported_files`.

    A project names its plugins, and not the modules those import, which python finds and runs
    behind DDD's back. ``sys.modules`` has those it holds, and what else somebody put there.
    """

    def test_a_plugin_and_what_it_imports_are_among_them(self, importable: Path) -> None:
        """A file beside the plugin, and one of a package, whose other files nobody imported."""
        plugin = write_plugin(importable, "plug.py", "import helper\n" + saying("WORDS"))
        helper = write_plugin(importable, "helper.py", "from house import table\n")
        package = write_plugin(importable / "house", "__init__.py", "")
        table = write_plugin(importable / "house", "table.py", "X = 1\n")
        write_plugin(importable / "house", "unused.py", "Y = 1\n")
        before = imported_files()
        load_plugin("plug.py", importable)
        assert set(imported_files()) - set(before) == {plugin, helper, package, table}

    def test_a_module_out_of_an_archive_is_there_by_the_archive(
        self, importable: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Python runs a module out of a zip file on its path as it does out of a folder, and names
        its file by a path that leads into the archive, where the disk has none."""
        archive = importable / "house.zip"
        with zipfile.ZipFile(archive, "w") as packed:
            packed.writestr("rows.py", "ROWS = 1\n")
        monkeypatch.syspath_prepend(str(archive))
        before = imported_files()
        rows = importlib.import_module("rows")
        assert rows.__file__ == str(archive / "rows.py")
        assert set(imported_files()) - set(before) == {archive}

    def test_what_is_no_module_of_a_file_is_passed_over(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``None`` stands for a module nobody may import, and any object may stand for one that
        is made by hand, one that answers nothing it is asked among them. A module has no file
        where it was made, and what it says its file is may be no text."""
        before = imported_files()
        for name, stands in {
            "a_none": None,
            "a_mute": Mute(),
            "a_made": types.ModuleType("a_made"),
            "a_fileless": types.ModuleType("a_fileless"),
            "a_nameless": types.ModuleType("a_nameless"),
            "a_muted": types.ModuleType("a_muted"),
        }.items():
            monkeypatch.setitem(sys.modules, name, stands)
        monkeypatch.setattr(sys.modules["a_fileless"], "__file__", None, raising=False)
        monkeypatch.setattr(sys.modules["a_nameless"], "__file__", b"a.py", raising=False)
        monkeypatch.setattr(sys.modules["a_muted"], "__file__", Mute(), raising=False)
        assert imported_files() == before

    def test_a_module_is_there_by_its_file_whatever_loaded_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Python keeps with a module what it was loaded by, which tells one out of an archive.
        With one made by hand there may be any object, or a record of python's own that names any
        for its loader, and neither is asked."""
        made = {
            "a_specless": None,
            "a_mute_spec": Mute(),
            "a_mute_loader": ModuleSpec("a_mute_loader", Mute()),  # type: ignore[arg-type]
        }
        for name, spec in made.items():
            module = types.ModuleType(name)
            module.__file__ = str(tmp_path / f"{name}.py")
            module.__spec__ = spec  # type: ignore[assignment]
            monkeypatch.setitem(sys.modules, name, module)
        assert imported_files()[-3:] == [tmp_path / f"{name}.py" for name in made]

    def test_none_is_loaded_by_being_looked_at(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A module may load what it stands for as soon as an attribute of it is asked for, as
        python's own ``LazyLoader`` has one do, or all of it when its namespace is: each is found
        by the file it names, and none of it runs."""
        lazy = write_plugin(tmp_path, "a_lazy.py", "raise RuntimeError('loaded')\n")
        spec = importlib.util.spec_from_file_location(
            "a_lazy",
            lazy,
            loader=importlib.util.LazyLoader(SourceFileLoader("a_lazy", str(lazy))),
        )
        assert spec is not None
        assert spec.loader is not None
        waiting = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, "a_lazy", waiting)
        spec.loader.exec_module(waiting)

        class Facade(types.ModuleType):
            @property
            def __dict__(self) -> dict[str, object]:
                raise RuntimeError("loaded")

        facade = Facade("a_facade")
        facade.__file__ = str(tmp_path / "a_facade.py")
        monkeypatch.setitem(sys.modules, "a_facade", facade)
        assert imported_files()[-2:] == [lazy, tmp_path / "a_facade.py"]
        with pytest.raises(RuntimeError, match="loaded"):
            _ = waiting.anything


class TestTheSourcesOfAProject:
    """A plugin is a file the project is built out of, whichever spelling reached it."""

    def test_a_module_named_by_dotted_name_lists_its_file(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_plugin(tmp_path / "site", "tag_plugin.py")
        monkeypatch.syspath_prepend(str(tmp_path / "site"))
        write_tree(tmp_path, {"p.ddd.json": project("P", plugins=["tag_plugin"])})
        assert main(["sources", str(tmp_path / "p.ddd.json")]) == EXIT_OK
        listed = capsys.readouterr().out.splitlines()
        assert (tmp_path / "site" / "tag_plugin.py").resolve().as_posix() in listed

    def test_a_module_without_a_file_contributes_nothing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Only a module planted without a file; nothing importlib loads from disk lacks one."""
        module = types.ModuleType("planted_plugin")
        module.PLUGIN = Plugin(name="planted")  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "planted_plugin", module)
        write_tree(tmp_path, {"p.ddd.json": project("P", plugins=["planted_plugin"])})
        assert main(["sources", str(tmp_path / "p.ddd.json")]) == EXIT_OK
        assert ".py" not in capsys.readouterr().out


COLLIDING_PLUGIN = """
from pathlib import Path

from ddd.backends import GeneratedFile
from ddd.ir import DataDictionary
from ddd.plugins import GenerateContext, Plugin


class Backend:
    name = "clash"

    def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
        return [GeneratedFile(output_dir / "ddd_globals.c", "// mine\\n")]


PLUGIN = Plugin(name="clash", backend=lambda context: Backend())
"""

DOTDOT_ALIAS_PLUGIN = COLLIDING_PLUGIN.replace(
    'output_dir / "ddd_globals.c"', 'output_dir / "sub" / ".." / "ddd_globals.h"'
)
"""Claims the c backend's own header through a path that resolves to the same file."""

BARE_RELATIVE_PLUGIN = COLLIDING_PLUGIN.replace(
    'output_dir / "ddd_globals.c"', 'Path("ddd_globals.c")'
)
"""Never anchors to ``output_dir`` at all; it is resolved against it all the same."""


class TestGenerateAllWithPlugins:
    """``all`` runs the plugins' backends after the built-in ones, in the project's order."""

    def generate_all(self, tmp_path: Path, plugins: list[str]) -> tuple[int, str, str]:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "c.ddd.json", plugins=plugins),
                "c.ddd.json": component("C", declare("output", "V")),
            },
        )
        code = main(
            [
                "generate",
                "all",
                str(tmp_path / "p.ddd.json"),
                "-o",
                str(tmp_path / "gen"),
                "-t",
                str(TEMPLATES),
                "-W",
                "missing-id=ignore",
                "--format",
                "json",
            ]
        )
        return code

    def test_the_plugins_artefacts_follow_the_project_order(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_plugin(tmp_path, "tag_plugin.py")
        write_plugin(
            tmp_path,
            "tug_plugin.py",
            TAG_PLUGIN.replace('"tag"', '"tug"')
            .replace("tags.txt", "tugs.txt")
            .replace("tag/", "tug/"),
        )
        assert self.generate_all(tmp_path, ["tug_plugin.py", "tag_plugin.py"]) == EXIT_OK
        written = [
            Path(entry["path"]).name for entry in json.loads(capsys.readouterr().out)["generated"]
        ]
        assert written[-2:] == ["tugs.txt", "tags.txt"]
        assert written.index("ddd_globals.c") < written.index("P.a2l") < written.index("tugs.txt")

    def test_a_plugin_file_colliding_with_a_built_in_one_is_refused(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The renderer refuses two backends claiming one path before anything is written."""
        write_plugin(tmp_path, "clash_plugin.py", COLLIDING_PLUGIN)
        assert self.generate_all(tmp_path, ["clash_plugin.py"]) == EXIT_USAGE
        captured = capsys.readouterr()
        assert (
            "clash" in captured.err
            and "c backends would both write 'ddd_globals.c'" in captured.err
        )
        assert not (tmp_path / "gen").exists()

    def test_a_dotdot_alias_of_a_built_in_path_is_the_same_clash(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``sub/../ddd_globals.h`` is refused exactly like ``ddd_globals.h`` would be."""
        write_plugin(tmp_path, "clash_plugin.py", DOTDOT_ALIAS_PLUGIN)
        assert self.generate_all(tmp_path, ["clash_plugin.py"]) == EXIT_USAGE
        captured = capsys.readouterr()
        assert (
            "clash" in captured.err
            and "c backends would both write 'ddd_globals.h'" in captured.err
        )
        assert not (tmp_path / "gen").exists()

    def test_a_bare_relative_path_is_anchored_to_the_output_directory_and_still_clashes(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A path with no ``output_dir`` of its own is resolved against it before comparison."""
        write_plugin(tmp_path, "clash_plugin.py", BARE_RELATIVE_PLUGIN)
        assert self.generate_all(tmp_path, ["clash_plugin.py"]) == EXIT_USAGE
        captured = capsys.readouterr()
        assert (
            "clash" in captured.err
            and "c backends would both write 'ddd_globals.c'" in captured.err
        )
        assert not (tmp_path / "gen").exists()


class TestTheKeys:
    def test_a_definition_carries_blocks_keyed_by_plugin(self) -> None:
        model = ComponentFile.model_validate(
            component("A", declare("local", "X", extensions={"tag": {"tag": "t"}}))
        )
        assert model.component.interface[0].definition.extensions == {"tag": {"tag": "t"}}

    def test_a_definition_without_blocks_has_none(self) -> None:
        model = ComponentFile.model_validate(component("A", declare("local", "X")))
        assert model.component.interface[0].definition.extensions == {}

    def test_a_block_is_an_object(self) -> None:
        with pytest.raises(ValidationError):
            ComponentFile.model_validate(
                component("A", declare("local", "X", extensions={"tag": "not an object"}))
            )

    def test_a_project_names_its_plugins_and_their_settings(self) -> None:
        model = ProjectFile.model_validate(
            project("P", plugins=["tools/tag.py"], extensions={"tag": {"prefix": "p"}})
        )
        assert model.project.plugins == ("tools/tag.py",)
        assert model.project.extensions == {"tag": {"prefix": "p"}}

    def test_an_empty_plugin_spelling_is_refused(self) -> None:
        with pytest.raises(ValidationError):
            ProjectFile.model_validate(project("P", plugins=[""]))

    def test_a_project_hashes_despite_its_settings_dict(self) -> None:
        loaded = ProjectFile.model_validate(
            project("P", extensions={"tag": {"prefix": "p"}})
        ).project
        hash(loaded)  # must not raise
        again = ProjectFile.model_validate(
            project("P", extensions={"tag": {"prefix": "p"}})
        ).project
        assert loaded == again
        assert hash(loaded) == hash(again)


class TestThePolicy:
    """A plugin's checks are known only once the project is read; the policy is parsed first."""

    def test_an_override_of_a_plugin_check_is_kept_provisionally(self) -> None:
        policy = SeverityPolicy.from_strings(["tag/bad-prefix=error", "unused-output=info"])
        assert policy.provisional == ("tag/bad-prefix",)
        assert policy.overrides["tag/bad-prefix"] is Severity.ERROR

    def test_a_bad_severity_on_a_provisional_override_is_still_refused(self) -> None:
        with pytest.raises(UnknownCheckError, match="unknown severity 'loud'"):
            SeverityPolicy.from_strings(["tag/bad-prefix=loud"])

    def test_verifying_holds_the_provisional_overrides_to_what_was_registered(self) -> None:
        policy = SeverityPolicy.from_strings(["tag/bad-prefix=error"])
        info = CheckInfo("tag/bad-prefix", Severity.WARNING, "x")
        policy.verify({"tag/bad-prefix": info})
        with pytest.raises(UnknownCheckError, match="no loaded plugin registers it"):
            policy.verify({})

    def test_an_override_is_accepted_unverified_while_a_plugin_did_not_run(self) -> None:
        """Which checks a plugin registers is known once it ran: while one the run names was
        skipped, an override naming a plugin's check may name one of its own."""
        policy = SeverityPolicy.from_strings(["tag/bad-prefix=error"])
        policy.verify({}, ("tools/tag_plugin.py",))
        with pytest.raises(UnknownCheckError, match="no loaded plugin registers it"):
            policy.verify({}, ())

    def test_verifying_refuses_an_override_of_a_check_registered_as_fixed(self) -> None:
        """In the words an override of a fixed built-in check is refused in: accepted, it would
        change nothing, and the finding it is written against would be reported as it is. While a
        plugin the run names was skipped, it is accepted unverified, as any override naming a
        plugin's check is."""
        fixed = CheckInfo("tag/fixed", Severity.WARNING, "x", overridable=False)
        policy = SeverityPolicy.from_strings(["tag/fixed=warning"])
        with pytest.raises(UnknownCheckError) as refused:
            policy.verify({"tag/fixed": fixed})
        with pytest.raises(UnknownCheckError) as built_in:
            SeverityPolicy.from_strings(["schema=error"])
        assert str(refused.value) == "the severity of check 'tag/fixed' cannot be changed"
        assert str(built_in.value) == "the severity of check 'schema' cannot be changed"
        policy.verify({"tag/fixed": fixed}, ("tools/tag_plugin.py",))

    def test_a_bag_holds_the_plugins_a_run_did_not_run_in_the_order_it_met_them(self) -> None:
        bag = DiagnosticBag()
        assert bag.skipped == ()
        bag.skip("tools/tag_plugin.py")
        bag.skip("company.ddd_plugin")
        assert bag.skipped == ("tools/tag_plugin.py", "company.ddd_plugin")

    def test_a_registered_check_resolves_like_a_built_in_one(self) -> None:
        info = CheckInfo("tag/bad-prefix", Severity.WARNING, "x")
        bag = DiagnosticBag()
        bag.register([info])
        assert bag.registered == {"tag/bad-prefix": info}
        found = bag.add("tag/bad-prefix", "m")
        assert found is not None and found.severity is Severity.WARNING

    def test_an_override_and_strict_apply_to_a_registered_check(self) -> None:
        info = CheckInfo("tag/bad-prefix", Severity.WARNING, "x")
        overridden = DiagnosticBag(SeverityPolicy.from_strings(["tag/bad-prefix=info"]))
        overridden.register([info])
        found = overridden.add("tag/bad-prefix", "m")
        assert found is not None and found.severity is Severity.INFO
        strict = DiagnosticBag(SeverityPolicy.from_strings([], strict=True))
        strict.register([info])
        found = strict.add("tag/bad-prefix", "m")
        assert found is not None and found.severity is Severity.ERROR

    def test_ignoring_a_registered_check_drops_the_finding(self) -> None:
        bag = DiagnosticBag(SeverityPolicy.from_strings(["tag/bad-prefix=ignore"]))
        bag.register([CheckInfo("tag/bad-prefix", Severity.WARNING, "x")])
        assert bag.add("tag/bad-prefix", "m") is None


BARE_PLUGIN = 'from ddd.plugins import Plugin\n\nPLUGIN = Plugin(name="bare")\n'

DATACLASS_PLUGIN = """
from __future__ import annotations

from dataclasses import dataclass

from ddd.plugins import Plugin


@dataclass
class Cfg:
    n: int = 1


PLUGIN = Plugin(name="dc")
"""


def tagged(base: Path, *declarations: dict, settings: dict | None = None, **project_keys):
    """A project naming the tag plugin, with one component; returns the loaded workspace."""
    write_plugin(base / "tools")
    extensions = {} if settings is None else {"extensions": {"tag": settings}}
    files = {
        "project.ddd.json": project(
            "P", "a.ddd.json", plugins=["tools/tag_plugin.py"], **extensions, **project_keys
        ),
        "a.ddd.json": component("A", *declarations),
    }
    write_tree(base, files)
    bag = DiagnosticBag(SeverityPolicy.from_strings(["missing-id=ignore"]))
    return load_workspace(base / "project.ddd.json", bag), bag


class TestLoadingAProject:
    def test_a_project_loads_the_plugins_it_names(self, tree: Path) -> None:
        workspace, bag = tagged(tree, declare("local", "X", extensions={"tag": {"tag": "t"}}))
        assert workspace is not None, messages(bag)
        assert [plugin.name for plugin in workspace.plugins] == ["tag"]
        assert set(bag.registered) == {"tag/bad-prefix", "tag/retagged"}
        assert checks(bag) == []

    def test_a_plugin_that_cannot_be_found_stops_the_run(self, tree: Path) -> None:
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["nowhere.py"]),
                "a.ddd.json": component("A"),
            },
        )
        bag = DiagnosticBag()
        load_workspace(tree / "project.ddd.json", bag)
        assert checks(bag) == ["plugin-not-found"]
        assert "project.ddd.json#project.plugins[0]" in messages(bag)
        assert not CHECKS["plugin-not-found"].overridable

    def test_a_plugin_that_is_broken_stops_the_run(self, tree: Path) -> None:
        write_plugin(tree, "broken.py", "raise RuntimeError('boom')\n")
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["broken.py"]),
                "a.ddd.json": component("A"),
            },
        )
        bag = DiagnosticBag()
        load_workspace(tree / "project.ddd.json", bag)
        assert checks(bag) == ["plugin-invalid"]
        assert "boom" in messages(bag)
        assert not CHECKS["plugin-invalid"].overridable

    def test_a_plugin_needing_its_own_module_registered_loads(self, tree: Path) -> None:
        """A dataclass under ``from __future__ import annotations`` resolves ``Cfg``'s forward
        references through ``sys.modules[Cfg.__module__]`` while its class body still runs, so
        the plugin's own module has to be registered there before ``exec_module``, not after."""
        write_plugin(tree, "dc.py", DATACLASS_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["dc.py"]),
                "a.ddd.json": component("A"),
            },
        )
        bag = DiagnosticBag()
        workspace = load_workspace(tree / "project.ddd.json", bag)
        assert workspace is not None, messages(bag)
        assert checks(bag) == []

    def test_two_plugins_claiming_one_name_is_refused_on_the_second(self, tree: Path) -> None:
        write_plugin(tree, "one.py")
        write_plugin(tree, "two.py")
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["one.py", "two.py"]),
                "a.ddd.json": component("A"),
            },
        )
        bag = DiagnosticBag()
        workspace = load_workspace(tree / "project.ddd.json", bag)
        assert checks(bag) == ["plugin-invalid"]
        assert "plugin 'tag' is already provided by 'one.py'" in messages(bag)
        assert "project.plugins[0]: first named here" in messages(bag)
        assert workspace is not None and len(workspace.plugins) == 1

    def test_the_same_plugin_named_by_two_projects_loads_once(self, tree: Path) -> None:
        write_plugin(tree / "tools")
        write_tree(
            tree,
            {
                "project.ddd.json": project(
                    "P", "sub/sub.ddd.json", "a.ddd.json", plugins=["tools/tag_plugin.py"]
                ),
                "sub/sub.ddd.json": project("S", plugins=["../tools/tag_plugin.py"]),
                "a.ddd.json": component("A"),
            },
        )
        bag = DiagnosticBag()
        workspace = load_workspace(tree / "project.ddd.json", bag)
        assert checks(bag) == []
        assert workspace is not None and len(workspace.plugins) == 1

    def test_a_block_is_validated_against_the_plugin_model(self, tree: Path) -> None:
        _, bag = tagged(tree, declare("local", "X", extensions={"tag": {"tag": 3}}))
        assert checks(bag) == ["schema"]
        assert "a.ddd.json#component.interface[0].definition.extensions.tag.tag" in messages(bag)

    def test_a_typo_inside_a_block_is_caught(self, tree: Path) -> None:
        _, bag = tagged(tree, declare("local", "X", extensions={"tag": {"tag": "t", "tg": 1}}))
        assert checks(bag) == ["schema"]
        assert "definition.extensions.tag.tg" in messages(bag)

    @pytest.mark.parametrize("name", ["a.b", "c[1]", "my-plugin", "Layout", "1st", ""])
    def test_a_block_is_keyed_by_something_a_plugin_could_be_called(
        self, tree: Path, name: str
    ) -> None:
        """A plugin name is a lowercase identifier, so a block key is one too.

        A key with a ``.`` or a ``[1]`` in it also made a pointer no consumer can split -
        ``definition.extensions.a.b`` reads as two keys, ``c[1]`` as an index - so an editor
        underlined the wrong thing for a block that could never have named a plugin anyway.
        """
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", extensions={name: {}})),
            },
        )
        assert checks(bag) == ["schema"]
        assert "String should match pattern" in messages(bag), messages(bag)

    def test_a_project_block_is_keyed_the_same_way(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": {
                    "project": {"name": "P", "includes": ["a.ddd.json"], "extensions": {"a.b": {}}}
                },
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert checks(bag) == ["schema"]
        assert 'project.extensions: error[schema]: the key "a.b": ' in messages(bag), messages(bag)

    def test_a_block_naming_no_loaded_plugin_is_unknown(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", extensions={"nvm": {}})),
            },
        )
        assert checks(bag) == ["unknown-extension"]
        assert "'nvm' names no plugin this project loads" in messages(bag)
        assert CHECKS["unknown-extension"].needs_every_component

    def test_an_unknown_block_can_be_relaxed(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", extensions={"nvm": {}})),
            },
            severities=["unknown-extension=ignore"],
        )
        assert dictionary is not None and checks(bag) == []

    def test_the_settings_are_validated(self, tree: Path) -> None:
        _, bag = tagged(tree, declare("local", "X"), settings={"prefix": 3})
        assert checks(bag) == ["schema"]
        assert "project.ddd.json#project.extensions.tag.prefix" in messages(bag)

    def test_settings_a_plugin_requires_are_missed_where_they_belong(self, tree: Path) -> None:
        source = TAG_PLUGIN.replace('prefix: str = ""', "prefix: str")
        write_plugin(tree / "tools", source=source)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A"),
            },
        )
        bag = DiagnosticBag()
        load_workspace(tree / "project.ddd.json", bag)
        assert checks(bag) == ["schema"]
        assert "project.ddd.json#project.extensions.tag.prefix" in messages(bag)
        assert "required" in messages(bag).lower()

    def test_settings_stated_twice_are_refused_on_the_second(self, tree: Path) -> None:
        write_plugin(tree / "tools")
        write_tree(
            tree,
            {
                "project.ddd.json": project(
                    "P",
                    "sub/sub.ddd.json",
                    "a.ddd.json",
                    plugins=["tools/tag_plugin.py"],
                    extensions={"tag": {"prefix": "a"}},
                ),
                "sub/sub.ddd.json": project("S", extensions={"tag": {"prefix": "b"}}),
                "a.ddd.json": component("A"),
            },
        )
        bag = DiagnosticBag()
        load_workspace(tree / "project.ddd.json", bag)
        assert checks(bag) == ["schema"]
        assert (
            "sub.ddd.json#project.extensions.tag: error[schema]: the settings of plugin 'tag' "
            "are already stated"
        ) in messages(bag)
        assert "project.ddd.json#project.extensions.tag: first stated here" in messages(bag)

    def test_a_plugin_without_a_project_model_takes_no_settings(self, tree: Path) -> None:
        write_plugin(tree, "bare.py", BARE_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project(
                    "P", "a.ddd.json", plugins=["bare.py"], extensions={"bare": {}}
                ),
                "a.ddd.json": component("A"),
            },
        )
        bag = DiagnosticBag()
        load_workspace(tree / "project.ddd.json", bag)
        assert checks(bag) == ["schema"]
        assert "plugin 'bare' takes no 'extensions' block on the project" in messages(bag)

    def test_a_plugin_without_an_object_model_takes_no_block(self, tree: Path) -> None:
        write_plugin(tree, "bare.py", BARE_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["bare.py"]),
                "a.ddd.json": component("A", declare("local", "X", extensions={"bare": {}})),
            },
        )
        bag = DiagnosticBag()
        load_workspace(tree / "project.ddd.json", bag)
        assert checks(bag) == ["schema"]
        assert "plugin 'bare' takes no 'extensions' block on a definition" in messages(bag)

    def test_a_block_on_a_consumer_is_still_validated(self, tree: Path) -> None:
        """Whose claim it is comes later, in the analysis; a typo is a typo either way."""
        _, bag = tagged(tree, declare("input", "X", extensions={"tag": {"tag": 3}}))
        assert checks(bag) == ["schema"]


LENGTHENING_PLUGIN = '''
"""A plugin whose model makes a list longer before it validates it, so that it refuses an
entry the file never wrote."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from ddd.plugins import Plugin


class Lengthened(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[int]

    @field_validator("items", mode="before")
    @classmethod
    def _one_more(cls, value: Any) -> Any:
        entries = list(value.values()) if isinstance(value, dict) else list(value)
        return [*entries, "past the end"]


PLUGIN = Plugin(name="lengthened", object_model=Lengthened)
'''


class TestARefusalPastWhatTheFileWrote:
    """A plugin's model sees the block as the file wrote it and may refuse an entry that is not
    there - one it added itself. What a person gets is a finding, not a traceback, placed at
    the index the entry would have had: one past the last the file wrote, whether the file
    wrote a list or a mapping."""

    @pytest.mark.parametrize(
        "block",
        [
            pytest.param({"items": [1, 2]}, id="a-list"),
            pytest.param({"items": {"A": 1, "B": 2}}, id="a-mapping"),
        ],
    )
    def test_an_entry_the_file_does_not_have_is_refused_at_the_list_or_mapping_it_would_join(
        self, tree: Path, block: dict
    ) -> None:
        write_plugin(tree, "lengthened.py", LENGTHENING_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["lengthened.py"]),
                "a.ddd.json": component(
                    "A", declare("local", "X", extensions={"lengthened": block})
                ),
            },
        )
        bag = DiagnosticBag()
        load_workspace(tree / "project.ddd.json", bag)
        assert checks(bag) == ["schema"]
        where = (tree / "a.ddd.json").resolve().as_posix()
        assert messages(bag) == (
            f"{where}#component.interface[0].definition.extensions.lengthened."
            "items[2]: error[schema]: Input should be a valid integer, unable to parse string "
            'as an integer (got: "past the end")'
        )


class TestLocating:
    def test_the_producing_declaration_is_where_a_finding_belongs(self, tree: Path) -> None:
        workspace, _ = tagged(tree, declare("input", "X"), declare("local", "Y"))
        assert workspace is not None
        assert workspace.locate("Y") == Location(tree / "a.ddd.json", "component.interface[1]")

    def test_a_consumer_is_the_fallback(self, tree: Path) -> None:
        workspace, _ = tagged(tree, declare("input", "X"))
        assert workspace is not None
        assert workspace.locate("X") == Location(tree / "a.ddd.json", "component.interface[0]")

    def test_an_unknown_name_has_no_place(self, tree: Path) -> None:
        workspace, _ = tagged(tree, declare("local", "X"))
        assert workspace is not None
        assert workspace.locate("Nope") is None


def analysed(base: Path, *declarations: dict, settings: dict | None = None, **project_keys):
    """The dictionary of a project naming the tag plugin, and the bag it was analysed into."""
    workspace, bag = tagged(base, *declarations, settings=settings, **project_keys)
    assert workspace is not None and not bag.has_errors, messages(bag)
    return analyze(workspace, bag), bag


class TestTheDictionary:
    def test_a_block_reaches_the_object_in_resolved_form(self, tree: Path) -> None:
        dictionary, _ = analysed(tree, declare("local", "X", extensions={"tag": {"tag": "t"}}))
        assert dictionary.by_name["X"].extensions == {"tag": {"tag": "t"}}
        assert dictionary.by_name["X"].model_dump()["extensions"] == {"tag": {"tag": "t"}}

    def test_the_settings_reach_the_dictionary_with_defaults_filled_in(self, tree: Path) -> None:
        dictionary, _ = analysed(tree, declare("local", "X"), settings={})
        assert dictionary.extensions == {"tag": {"prefix": ""}}
        assert dictionary.plugins == ("tag",)

    def test_a_project_stating_no_settings_still_records_them(self, tree: Path) -> None:
        dictionary, _ = analysed(tree, declare("local", "X"))
        assert dictionary.extensions == {"tag": {"prefix": ""}}

    def test_the_extensions_are_sorted_by_plugin_name(self, tree: Path) -> None:
        # Two plugins under different names, named in an order that would not itself sort
        # them, and settings stated for only one - so a dictionary that merely appended the
        # stated settings after the resolved blocks would still come out sorted by luck.
        write_plugin(
            tree / "tools",
            "beta_plugin.py",
            TAG_PLUGIN.replace('name="tag"', 'name="beta"').replace("tag/", "beta/"),
        )
        write_plugin(
            tree / "tools",
            "alpha_plugin.py",
            TAG_PLUGIN.replace('name="tag"', 'name="alpha"').replace("tag/", "alpha/"),
        )
        write_tree(
            tree,
            {
                "project.ddd.json": project(
                    "P",
                    "a.ddd.json",
                    plugins=["tools/beta_plugin.py", "tools/alpha_plugin.py"],
                    extensions={"beta": {"prefix": "p"}},
                ),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        bag = DiagnosticBag(SeverityPolicy.from_strings(["missing-id=ignore"]))
        workspace = load_workspace(tree / "project.ddd.json", bag)
        assert workspace is not None and not bag.has_errors, messages(bag)
        dictionary = analyze(workspace, bag)
        assert list(dictionary.extensions) == ["alpha", "beta"]
        assert dictionary.plugins == ("alpha", "beta")

    def test_an_unknown_block_that_was_relaxed_is_carried_as_written(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", extensions={"nvm": {"id": 1}})),
            },
            severities=["unknown-extension=ignore"],
        )
        assert dictionary is not None, messages(bag)
        assert dictionary.by_name["X"].extensions == {"nvm": {"id": 1}}
        assert dictionary.plugins == ()

    def test_an_instance_carries_the_block_and_its_leaves_do_not(self, tree: Path) -> None:
        write_plugin(tree / "tools")
        write_tree(
            tree,
            {
                "project.ddd.json": project(
                    "P", "t.ddd.json", "a.ddd.json", plugins=["tools/tag_plugin.py"]
                ),
                "t.ddd.json": {
                    "types": [
                        {
                            "type": "struct",
                            "name": "Pair_t",
                            "members": [
                                {
                                    "name": "a",
                                    "member": "value",
                                    "datatype": "uint8",
                                    "conversion": {"kind": "identity"},
                                },
                            ],
                        }
                    ]
                },
                "a.ddd.json": component(
                    "A",
                    declare("local", "P", typename="Pair_t", extensions={"tag": {"tag": "s"}}),
                ),
            },
        )
        bag = DiagnosticBag(SeverityPolicy.from_strings(["missing-id=ignore"]))
        workspace = load_workspace(tree / "project.ddd.json", bag)
        assert workspace is not None and not bag.has_errors, messages(bag)
        dictionary = analyze(workspace, bag)
        assert dictionary.instances[0].extensions == {"tag": {"tag": "s"}}
        assert not hasattr(dictionary.leaves[0], "extensions")

    def test_the_format_is_eleven(self, tree: Path) -> None:
        dictionary, _ = analysed(tree, declare("local", "X"))
        assert DICTIONARY_FORMAT == 11
        assert dictionary.format == 11

    def test_an_older_dump_reads_back_with_empty_blocks(self, tree: Path) -> None:
        dictionary, _ = analysed(tree, declare("local", "X"))
        archived = json.loads(dictionary.model_dump_json())
        archived["format"] = 6
        del archived["plugins"]
        del archived["extensions"]
        for entry in archived["objects"]:
            del entry["extensions"]
        (tree / "old.json").write_text(json.dumps(archived), encoding="utf-8")
        bag = DiagnosticBag()
        old = load_dictionary(tree / "old.json", bag)
        assert old is not None, messages(bag)
        assert old.plugins == () and old.extensions == {}
        assert old.by_name["X"].extensions == {}

    def test_the_dictionary_round_trips(self, tree: Path) -> None:
        dictionary, _ = analysed(
            tree, declare("local", "X", extensions={"tag": {"tag": "t"}}), settings={"prefix": "p"}
        )
        again = DataDictionary.model_validate_json(dictionary.model_dump_json())
        assert again == dictionary


SETTINGS_PLUGIN = '''
"""A plugin whose project model is ``S``, and whose every hook says the settings it was handed."""

from __future__ import annotations

import datetime
import enum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_serializer, field_validator

from ddd.backends import GeneratedFile
from ddd.diagnostics import CheckInfo, Severity
from ddd.ir import DataDictionary
from ddd.plugins import CheckContext, CompareContext, GenerateContext, Plugin


class Colour(enum.Enum):
    RED = "red"


def meddle(settings: BaseModel | None) -> None:
    """What a check or compare hook does to its settings once it has said what it was handed:
    nothing, unless the model's text defines it again."""


MODEL


def check(context: CheckContext) -> None:
    context.bag.add("set/handed", f"check was handed {context.settings!r}")
    meddle(context.settings)


def compare(context: CompareContext) -> None:
    context.bag.add("set/handed", f"compare was handed {context.settings!r}")
    meddle(context.settings)


class HandedBackend:
    name = "set"

    def __init__(self, settings: BaseModel | None) -> None:
        self.settings = settings

    def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
        said = f"backend was handed {self.settings!r}\\n"
        return [GeneratedFile(output_dir / "handed.txt", said)]


def backend(context: GenerateContext) -> HandedBackend:
    return HandedBackend(context.settings)


PLUGIN = Plugin(
    name="set",
    project_model=S,
    checks=(CheckInfo("set/handed", Severity.INFO, "the settings a hook was handed"),),
    check=check,
    compare=compare,
    backend=backend,
)
'''
"""``MODEL`` is the class ``S``, the plugin's project model; every use replaces it with one."""

ALIASED = """
class S(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_key: int = Field(alias="max-key")
"""
"""A field keyed by an alias, which is how a key such as ``max-key`` is spelled at all."""

KEYWORD = """
class S(BaseModel):
    model_config = ConfigDict(extra="forbid")
    class_: int = Field(alias="class")
"""
"""A key python spells as a keyword, which a field can only take through an alias."""

ALIASED_BY_DEFAULT = """
class S(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_key: int = Field(default=7, alias="max-key")
"""

COMPUTED = """
class S(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_key: int = 7

    @computed_field
    @property
    def doubled(self) -> int:
        return self.max_key * 2
"""


def stating(base: Path, model: str, settings: dict | None, name: str = "p") -> str:
    """A project naming the plugin of :data:`SETTINGS_PLUGIN` with ``model`` as its ``S``, stating
    ``settings`` for it - no block at all where that is ``None`` - and the path of its file."""
    write_plugin(base / "tools", "set_plugin.py", SETTINGS_PLUGIN.replace("MODEL", model))
    extensions = {} if settings is None else {"extensions": {"set": settings}}
    write_tree(
        base,
        {
            f"{name}.ddd.json": project(
                "P", f"{name}-a.ddd.json", plugins=["tools/set_plugin.py"], **extensions
            ),
            f"{name}-a.ddd.json": component("A", declare("local", "X")),
        },
    )
    return str(base / f"{name}.ddd.json")


ENTRY_PLUGIN = '''
"""A plugin whose object model is ``Entry``, and whose check hook reads every block on a
definition back with it, as the worked example reads its own."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, computed_field

from ddd.diagnostics import CheckInfo, Severity
from ddd.plugins import CheckContext, Plugin

MODEL


def check(context: CheckContext) -> None:
    for entry in context.dictionary.objects:
        block = entry.extensions.get("entry")
        if block is not None:
            context.bag.add("entry/read", f"read back {Entry.model_validate(block)!r}")


PLUGIN = Plugin(
    name="entry",
    object_model=Entry,
    checks=(CheckInfo("entry/read", Severity.INFO, "a block read back"),),
    check=check,
)
'''
"""``MODEL`` is the class ``Entry``, the plugin's object model; every use replaces it with one."""

ENTRY_ALIASED = """
class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key_no: int = Field(alias="key-no")
"""

ENTRY_KEYWORD = """
class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    class_: str = Field(alias="class")
"""

ENTRY_COMPUTED = """
class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: int

    @computed_field
    @property
    def doubled(self) -> int:
        return self.key * 2
"""


class TestABlockIsDumpedAsTheFileSpellsIt:
    """The dictionary holds each block as its model's dump. A dump keyed by field name and carrying
    every computed value could not be validated by a model with an alias - the only way a field
    takes a key like ``max-key`` or ``class`` - or with a computed field beside ``extra="forbid"``,
    so the settings read back from it would refuse each run with a hook in it, and the dictionary
    would key a block differently from its file. The dump is by alias, keyed as the file keys it,
    and for a round trip, which leaves a computed field out: what the model reads."""

    @pytest.mark.parametrize(
        ("model", "stated", "dumped"),
        [
            (ALIASED, {"max-key": 5}, {"max-key": 5}),
            (KEYWORD, {"class": 1}, {"class": 1}),
            (COMPUTED, {"max_key": 5}, {"max_key": 5}),
            (ALIASED_BY_DEFAULT, None, {"max-key": 7}),
            (COMPUTED, None, {"max_key": 7}),
        ],
        ids=[
            "an alias",
            "class, through an alias",
            "a computed field",
            "an alias by default",
            "a computed field by default",
        ],
    )
    def test_the_settings_are_dumped_as_the_file_spells_them(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        model: str,
        stated: dict | None,
        dumped: dict,
    ) -> None:
        """Stated and built from the defaults alike: a project stating no block is dumped by
        the same rule as one that states it."""
        root = stating(tree, model, stated)
        assert main(["dump", root, "-W", "missing-id=ignore"]) == EXIT_OK, capsys.readouterr().err
        assert json.loads(capsys.readouterr().out)["extensions"] == {"set": dumped}

    @pytest.mark.parametrize("command", ["check", "list"])
    def test_a_hook_runs_beside_an_aliased_block_the_loader_took(
        self, tree: Path, capsys: pytest.CaptureFixture[str], command: str
    ) -> None:
        """``Field(alias="max-key")`` under ``extra="forbid"``, stated as ``{"max-key": 5}``, beside
        a check hook: the settings named the field twice over, as missing and as an extra key,
        and both commands exited 2."""
        root = stating(tree, ALIASED, {"max-key": 5})
        assert main([command, root, "-W", "missing-id=ignore"]) == EXIT_OK
        said = capsys.readouterr().err
        assert "are invalid" not in said
        assert "check was handed S(max_key=5)" in said

    @pytest.mark.parametrize(
        ("model", "block", "read"),
        [
            (ENTRY_ALIASED, {"key-no": 3}, "Entry(key_no=3)"),
            (ENTRY_KEYWORD, {"class": "a"}, "Entry(class_='a')"),
            (ENTRY_COMPUTED, {"key": 3}, "Entry(key=3, doubled=6)"),
        ],
        ids=["an alias", "class, through an alias", "a computed field"],
    )
    def test_a_block_on_a_definition_reads_back_as_it_was_stated(
        self,
        tree: Path,
        capsys: pytest.CaptureFixture[str],
        model: str,
        block: dict,
        read: str,
    ) -> None:
        """A hook reaches a definition's block through the dictionary alone, and reads it with
        the object model, as the worked example does: the block it meets is the file's, which
        its model reads, and the dump an archive keeps is the same."""
        write_plugin(tree / "tools", "entry_plugin.py", ENTRY_PLUGIN.replace("MODEL", model))
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "p-a.ddd.json", plugins=["tools/entry_plugin.py"]),
                "p-a.ddd.json": component("A", declare("local", "X", extensions={"entry": block})),
            },
        )
        root = str(tree / "p.ddd.json")
        assert main(["check", root, "-W", "missing-id=ignore"]) == EXIT_OK, capsys.readouterr().err
        assert f"read back {read}" in capsys.readouterr().err
        assert main(["dump", root, "-W", "missing-id=ignore"]) == EXIT_OK
        assert json.loads(capsys.readouterr().out)["objects"][0]["extensions"] == {"entry": block}


class TestConsumerExtension:
    def test_a_consumer_stating_a_block_is_refused_where_it_is_written(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "X")),
                "b.ddd.json": component("B", declare("input", "X", extensions={"nvm": {}})),
            },
            severities=["unknown-extension=ignore"],
        )
        assert checks(bag) == ["consumer-extension"]
        assert "b.ddd.json#component.interface[0].definition.extensions" in messages(bag)
        assert "decided by the component that produces the variable" in messages(bag)

    def test_a_local_declaration_is_a_producer(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", extensions={"nvm": {}})),
            },
            severities=["unknown-extension=ignore"],
        )
        assert checks(bag) == []


class TestTheTemplates:
    def test_a_block_reaches_the_c_templates(self, tree: Path) -> None:
        from ddd.backends import CBackend, render

        dictionary, _ = analysed(tree, declare("local", "X", extensions={"tag": {"tag": "t"}}))
        templates = tree / "templates"
        templates.mkdir()
        (templates / "blocks.txt.jinja2").write_text(
            "{% for group in model.groups %}{% for v in group.variables %}"
            "{{ v.name }}={{ v.extensions.tag.tag }}\n{% endfor %}{% endfor %}",
            encoding="utf-8",
        )
        (file,) = render(dictionary, [CBackend(templates)], tree / "out")
        assert file.content == "X=t\n"


def definitions_with_extensions(schema: dict) -> list[dict]:
    return [
        node
        for node in (schema, *schema.get("$defs", {}).values())
        if "extensions" in node.get("properties", {})
    ]


class TestSchemaWithPlugins:
    def test_without_plugins_the_block_is_open(self) -> None:
        schema = json.loads(schema_text("component"))
        nodes = definitions_with_extensions(schema)
        assert nodes, "no definition publishes extensions"
        for node in nodes:
            assert node["properties"]["extensions"].get("additionalProperties") is not False

    def test_a_plugin_closes_the_block_over_its_model(self, tmp_path: Path) -> None:
        plugin = load_plugin(str(write_plugin(tmp_path)), tmp_path)
        schema = json.loads(schema_text("component", (plugin,)))
        for node in definitions_with_extensions(schema):
            extensions = node["properties"]["extensions"]
            assert extensions["additionalProperties"] is False
            assert extensions["properties"]["tag"]["properties"]["tag"]["type"] == "string"
            assert extensions["properties"]["tag"]["additionalProperties"] is False

    def test_the_project_schema_takes_the_project_model(self, tmp_path: Path) -> None:
        plugin = load_plugin(str(write_plugin(tmp_path)), tmp_path)
        schema = json.loads(schema_text("project", (plugin,)))
        (node,) = definitions_with_extensions(schema)
        assert "prefix" in node["properties"]["extensions"]["properties"]["tag"]["properties"]

    def test_a_plugin_without_the_model_is_left_out(self) -> None:
        plugin = Plugin(name="bare")
        schema = json.loads(schema_text("component", (plugin,)))
        for node in definitions_with_extensions(schema):
            assert node["properties"]["extensions"]["properties"] == {}
            assert node["properties"]["extensions"]["additionalProperties"] is False

    def test_a_nested_model_is_hoisted_under_the_plugin_name(self) -> None:
        class Inner(BaseModel):
            x: int

        class Outer(BaseModel):
            inner: Inner

        schema = json.loads(schema_text("component", (Plugin(name="nest", object_model=Outer),)))
        assert "nest.Inner" in schema["$defs"]
        node = definitions_with_extensions(schema)[0]
        reference = node["properties"]["extensions"]["properties"]["nest"]["properties"]["inner"]
        assert reference["$ref"] == "#/$defs/nest.Inner"

    def test_a_plugin_model_may_have_a_field_named_extensions(self) -> None:
        class Nested(BaseModel):
            extensions: dict[str, str] = {}

        class Outer(BaseModel):
            inner: Nested

        plugin = Plugin(name="weird", object_model=Outer)
        schema = json.loads(schema_text("component", (plugin,)))
        nested = schema["$defs"]["weird.Nested"]["properties"]["extensions"]
        assert nested["type"] == "object"
        assert "properties" not in nested
        closed = schema["$defs"]["Parameter"]["properties"]["extensions"]
        assert closed["additionalProperties"] is False
        assert "weird" in closed["properties"]

    def test_the_dictionary_schema_stays_open(self, tmp_path: Path) -> None:
        plugin = load_plugin(str(write_plugin(tmp_path)), tmp_path)
        assert schema_text("dictionary", (plugin,)) == schema_text("dictionary")

    def test_an_editor_validates_a_block_against_the_published_schema(self, tmp_path: Path) -> None:
        plugin = load_plugin(str(write_plugin(tmp_path)), tmp_path)
        schema = json.loads(schema_text("component", (plugin,)))
        good = component("A", declare("local", "X", extensions={"tag": {"tag": "t"}}))
        jsonschema.validate(good, schema)
        typo = component("A", declare("local", "X", extensions={"tag": {"tg": "t"}}))
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(typo, schema)
        unknown = component("A", declare("local", "X", extensions={"nvm": {}}))
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(unknown, schema)


class TestSchemaCommand:
    def test_the_option_names_a_plugin_relative_to_the_working_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_plugin(tmp_path / "tools")
        monkeypatch.chdir(tmp_path)
        assert main(["schema", "component", "--plugin", "tools/tag_plugin.py"]) == EXIT_OK
        schema = json.loads(capsys.readouterr().out)
        assert definitions_with_extensions(schema)[0]["properties"]["extensions"]["properties"][
            "tag"
        ]

    def test_all_writes_every_schema_with_the_plugins(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_plugin(tmp_path / "tools")
        monkeypatch.chdir(tmp_path)
        arguments = ["schema", "all", "-o", "schemas", "--plugin", "tools/tag_plugin.py"]
        assert main(arguments) == EXIT_OK
        written = json.loads((tmp_path / "schemas" / "ddd_project.schema.json").read_text())
        (node,) = definitions_with_extensions(written)
        assert "tag" in node["properties"]["extensions"]["properties"]

    def test_a_plugin_that_cannot_be_loaded_is_a_usage_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(tmp_path)
        assert main(["schema", "component", "--plugin", "nowhere.py"]) == EXIT_USAGE
        assert "does not exist" in capsys.readouterr().err
        write_plugin(tmp_path, "broken.py", "raise RuntimeError('boom')\n")
        assert main(["schema", "component", "--plugin", "broken.py"]) == EXIT_USAGE
        assert "boom" in capsys.readouterr().err

    def test_the_same_plugin_twice_is_loaded_once_and_two_with_one_name_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_plugin(tmp_path, "one.py")
        write_plugin(tmp_path, "two.py")
        monkeypatch.chdir(tmp_path)
        twice = ["schema", "project", "--plugin", "one.py", "--plugin", "./one.py"]
        assert main(twice) == EXIT_OK
        clash = ["schema", "project", "--plugin", "one.py", "--plugin", "two.py"]
        assert main(clash) == EXIT_USAGE
        assert "plugin 'tag' is named twice" in capsys.readouterr().err


class TestPluginsFromArguments:
    """The loading helper other commands reuse."""

    def test_the_bag_learns_the_plugins_checks(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_plugin(tmp_path)
        monkeypatch.chdir(tmp_path)
        bag = DiagnosticBag()
        (plugin,) = _plugins_from_arguments(["tag_plugin.py"], bag)
        assert set(bag.registered) == {info.identifier for info in plugin.checks}


MOVING_AT_IMPORT = """
import os

from ddd.plugins import Plugin

os.chdir("elsewhere")

PLUGIN = Plugin(name="mover")
"""
"""A plugin whose import moves the working directory into ``elsewhere``."""

MOVING_IN_A_CHECK = """
import os

from ddd.plugins import CheckContext, Plugin


def check(context: CheckContext) -> None:
    os.chdir("elsewhere")


PLUGIN = Plugin(name="mover", check=check)
"""
"""A plugin whose check hook moves the working directory into ``elsewhere``."""

OUT_OF_AN_ARCHIVE = """
import sys

sys.path.insert(0, "{archive}")
import rows
"""
"""What a plugin does to import ``rows`` out of an archive it knows by a relative path."""


class TestAPluginsChdirMovesNoPathOfTheRun:
    """A plugin's own code may change the working directory, at its import or in a hook, so every
    path the command line gives is made absolute before the first plugin is imported, the findings
    are spelled against the directory the run started in, and what is printed spells each path as it
    was typed. Read or written after such a change, a relative path would name a place under the
    plugin's directory: ``generate`` would find no template directory at a ``-t`` that is there, or
    write its files there while it reports them written where they were asked for."""

    @staticmethod
    def moving(tree: Path, monkeypatch: pytest.MonkeyPatch, source: str = MOVING_AT_IMPORT) -> None:
        """A project naming a plugin that moves the working directory into ``elsewhere``, run from
        ``tree``; the directory is given back once the test ends."""
        write_plugin(tree, "mover.py", source)
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "a.ddd.json", plugins=["mover.py"]),
                "a.ddd.json": component("A", declare("local", "V")),
            },
        )
        (tree / "elsewhere").mkdir()
        monkeypatch.chdir(tree)

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param(MOVING_AT_IMPORT, id="at its import"),
            pytest.param(MOVING_IN_A_CHECK, id="in a check hook"),
        ],
    )
    def test_generate_reads_and_writes_where_its_paths_were_typed(
        self,
        tree: Path,
        source: str,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        self.moving(tree, monkeypatch, source)
        shutil.copytree(TEMPLATES, tree / "templates")
        arguments = ["generate", "c", "p.ddd.json", "-o", "built", "-t", "templates"]
        assert main([*arguments, "-W", "missing-id=ignore"]) == EXIT_OK
        assert "wrote       built/ddd_globals.c (created)\n" in capsys.readouterr().err
        assert (tree / "built" / "ddd_globals.c").is_file()
        assert not (tree / "elsewhere" / "built").exists()

    def test_the_findings_are_spelled_against_the_directory_the_run_started_in(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.moving(tree, monkeypatch)
        assert main(["check", "p.ddd.json"]) == EXIT_OK
        said = capsys.readouterr().err
        assert said.startswith("a.ddd.json#component.interface[0].definition.name: info[")

    def test_a_plugin_named_after_one_that_moves_is_found_where_the_run_started(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_plugin(tree, "mover.py", MOVING_AT_IMPORT)
        write_plugin(tree)
        (tree / "elsewhere").mkdir()
        monkeypatch.chdir(tree)
        assert main(["checks", "--plugin", "mover.py", "--plugin", "tag_plugin.py"]) == EXIT_OK
        assert "tag/bad-prefix" in capsys.readouterr().out

    def test_dump_writes_where_its_output_was_typed(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.moving(tree, monkeypatch)
        arguments = ["dump", "p.ddd.json", "-W", "missing-id=ignore", "-o", "dictionary.json"]
        assert main(arguments) == EXIT_OK
        assert capsys.readouterr().err == "wrote       dictionary.json (created)\n"
        assert (tree / "dictionary.json").is_file()

    @pytest.mark.parametrize(
        ("source", "archive"),
        [
            pytest.param(
                OUT_OF_AN_ARCHIVE.format(archive="near.zip") + MOVING_AT_IMPORT,
                "near.zip",
                id="before-it-moves",
            ),
            pytest.param(
                MOVING_AT_IMPORT + OUT_OF_AN_ARCHIVE.format(archive="far.zip"),
                "elsewhere/far.zip",
                id="after-it-moved",
            ),
        ],
    )
    def test_an_archive_a_plugin_imports_from_is_refused_where_it_lies(
        self,
        importable: Path,
        source: str,
        archive: str,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Python makes the path of a folder it imports from absolute, and keeps that of an archive
        as it was put on its path, so what it says of one is said against the working directory of
        that moment: the one the run started in, or the one a plugin moved it to."""
        self.moving(importable, monkeypatch, source)
        with zipfile.ZipFile(importable / archive, "w") as packed:
            packed.writestr("rows.py", "ROWS = 1\n")
        held = (importable / archive).read_bytes()
        arguments = ["dump", "p.ddd.json", "-W", "missing-id=ignore", "-o", archive]
        assert main(arguments) == EXIT_USAGE
        assert capsys.readouterr().err == (
            f"ddd: -o would write over '{archive}', which this run reads; "
            "give it a file of its own\n"
        )
        assert (importable / archive).read_bytes() == held

    def test_compare_reads_both_sides_and_writes_its_renames_where_they_were_typed(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        self.moving(tree, monkeypatch)
        write_tree(tree, {"q.ddd.json": project("P", "a.ddd.json", plugins=["mover.py"])})
        arguments = ["compare", "p.ddd.json", "q.ddd.json", "--renames", "renames.json"]
        assert main([*arguments, "-W", "missing-id=ignore"]) == EXIT_OK
        assert capsys.readouterr().err.endswith("q.ddd.json can replace p.ddd.json\n")
        assert (tree / "renames.json").read_text(encoding="utf-8") == "[]\n"

    def test_compare_loads_its_plugin_where_the_run_started_after_a_baseline_that_moves(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``--plugin`` names the plugins of an archived candidate, and is loaded once both
        deliveries are read: here after a baseline whose plugin moved the working directory."""
        self.moving(tree, monkeypatch)
        write_plugin(tree)
        write_tree(tree, {"q.ddd.json": project("P", "a.ddd.json")})
        archived = ["dump", "q.ddd.json", "-W", "missing-id=ignore", "-o", "candidate.json"]
        assert main(archived) == EXIT_OK
        capsys.readouterr()
        arguments = ["compare", "p.ddd.json", "candidate.json", "--plugin", "tag_plugin.py"]
        assert main([*arguments, "-W", "missing-id=ignore"]) == EXIT_OK
        assert capsys.readouterr().err.endswith("candidate.json can replace p.ddd.json\n")

    def test_schema_writes_where_its_output_was_typed(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_plugin(tree, "mover.py", MOVING_AT_IMPORT)
        (tree / "elsewhere").mkdir()
        monkeypatch.chdir(tree)
        assert main(["schema", "component", "--plugin", "mover.py", "-o", "s.json"]) == EXIT_OK
        assert capsys.readouterr().err == "wrote s.json\n"
        assert (tree / "s.json").is_file()

    def test_a_run_leaves_nothing_of_where_it_started_to_what_follows_it(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The directory a run started in is the run's alone: a call made in the same process
        once it has ended - another run's, a language server's - reads the working directory it
        has itself."""
        first, second = tree / "first", tree / "second"
        write_plugin(first, "p.py", BARE_PLUGIN.replace('"bare"', '"first"'))
        write_plugin(second, "p.py", BARE_PLUGIN.replace('"bare"', '"second"'))
        monkeypatch.chdir(first)
        assert main(["checks", "--plugin", "p.py"]) == EXIT_OK
        monkeypatch.chdir(second)
        (plugin,) = _plugins_from_arguments(["p.py"])
        assert plugin.name == "second"


class TestWhatTheLanguageServerIsHanded:
    """``ddd gui`` is handed its project and its ``-b`` made absolute before it runs any plugin
    (``TestGui`` in ``tests/test_cli.py``). ``ddd lsp`` reads a relative ``-b`` against each
    workspace folder an editor names, and is handed it as typed."""

    def test_ddd_lsp_is_handed_its_build_directories_as_typed(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        handed: list[list[Path]] = []

        def serve(builds: list[Path], **how: object) -> int:
            handed.append(builds)
            return EXIT_OK

        monkeypatch.setattr("ddd.lsp.server.serve", serve)
        monkeypatch.chdir(tree)
        assert main(["lsp", "-b", "build"]) == EXIT_OK
        assert handed == [[Path("build")]]


RAISING_PLUGIN = TAG_PLUGIN.replace(
    "def check(context: CheckContext) -> None:\n",
    'def check(context: CheckContext) -> None:\n    raise RuntimeError("boom")\n',
)

EXITING_PLUGIN = TAG_PLUGIN.replace(
    "from pathlib import Path\n", "import sys\nfrom pathlib import Path\n"
).replace(
    "def check(context: CheckContext) -> None:\n",
    "def check(context: CheckContext) -> None:\n    sys.exit(0)\n",
)

MODEL_PLUGIN = '''
"""A plugin whose own model runs code of its own on every block validated against it."""

from __future__ import annotations

import sys

from pydantic import BaseModel, field_validator

from ddd.plugins import Plugin


class Tag(BaseModel):
    tag: str

    @field_validator("tag")
    @classmethod
    def own_code(cls, value: str) -> str:
        BODY
        return value


PLUGIN = Plugin(name="broken", object_model=Tag)
'''
"""``BODY`` is what the validator does; every use replaces it with one statement."""


class TestTheCheckHook:
    def test_a_hook_reports_through_the_bag_at_the_producing_declaration(self, tree: Path) -> None:
        _, bag = analysed(
            tree, declare("local", "X", extensions={"tag": {"tag": "zz"}}), settings={"prefix": "p"}
        )
        assert checks(bag) == ["tag/bad-prefix"]
        assert "a.ddd.json#component.interface[0]: warning[tag/bad-prefix]" in messages(bag)

    def test_the_hook_sees_the_defaults_of_its_settings(self, tree: Path) -> None:
        _, bag = analysed(tree, declare("local", "X", extensions={"tag": {"tag": "zz"}}))
        assert checks(bag) == []

    def test_the_policy_applies_to_a_hook_finding(self, tree: Path) -> None:
        tagged(
            tree, declare("local", "X", extensions={"tag": {"tag": "zz"}}), settings={"prefix": "p"}
        )
        root = str(tree / "project.ddd.json")
        quiet = ["-W", "missing-id=ignore"]
        assert main(["check", root, *quiet]) == EXIT_OK
        assert main(["check", root, *quiet, "--strict"]) == EXIT_FINDINGS
        assert main(["check", root, *quiet, "-W", "tag/bad-prefix=error"]) == EXIT_FINDINGS
        assert main(["check", root, *quiet, "-W", "tag/bad-prefix=ignore", "--strict"]) == EXIT_OK

    def test_an_override_no_plugin_registered_is_a_usage_error(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        tagged(tree, declare("local", "X"))
        root = str(tree / "project.ddd.json")
        assert main(["check", root, "-W", "tag/no-such=error"]) == EXIT_USAGE
        assert (
            "unknown check 'tag/no-such': no loaded plugin registers it" in capsys.readouterr().err
        )

    def test_a_hook_that_raises_is_a_usage_error_naming_the_plugin(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The findings gathered before the hook ran - here, the fixture's `missing-id` - must
        still reach the reader; the hook's own failure is not this project's only news."""
        write_plugin(tree / "tools", source=RAISING_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert main(["check", str(tree / "project.ddd.json")]) == EXIT_USAGE
        captured = capsys.readouterr().err
        assert "info[missing-id]" in captured
        assert re.search(
            rf"plugin 'tag' failed in its check hook {TAGGED}: RuntimeError: boom", captured
        )
        assert captured.index("missing-id") < captured.index("failed in its check hook")

    def test_the_language_server_runs_the_hook_too(self, tree: Path) -> None:
        tagged(
            tree, declare("local", "X", extensions={"tag": {"tag": "zz"}}), settings={"prefix": "p"}
        )
        bag, _ = analyse_standalone(tree / "project.ddd.json")
        assert "tag/bad-prefix" in checks(bag)

    def test_the_language_server_survives_a_hook_that_raises(self, tree: Path) -> None:
        write_plugin(tree / "tools", source=RAISING_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        bag, _ = analyse_standalone(tree / "project.ddd.json")
        assert "plugin-invalid" in checks(bag)
        assert re.search(rf"failed in its check hook {TAGGED}: RuntimeError: boom", messages(bag))

    def test_a_plugin_without_a_hook_is_nothing(self, tree: Path) -> None:
        write_plugin(tree, "bare.py", BARE_PLUGIN)
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["bare.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert checks(bag) == []

    def test_a_hook_that_exits_is_a_usage_error_naming_the_plugin(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``sys.exit()`` is not an ``Exception``; unhandled, it would take ``ddd check``'s
        exit code and leave the findings gathered so far unprinted. It is the plugin's failure
        like any other raised by a hook, named the same way, down to the findings that were
        gathered before it ran still reaching the reader first."""
        write_plugin(tree / "tools", source=EXITING_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert main(["check", str(tree / "project.ddd.json")]) == EXIT_USAGE
        captured = capsys.readouterr().err
        assert "info[missing-id]" in captured
        assert re.search(
            rf"plugin 'tag' failed in its check hook {TAGGED}: SystemExit\(0\)", captured
        )
        assert captured.index("missing-id") < captured.index("failed in its check hook")

    def test_the_language_server_survives_a_hook_that_exits(self, tree: Path) -> None:
        """The server promises findings and never an exception; a hook calling ``sys.exit()``
        must not kill it outright, as a hook that raises does not."""
        write_plugin(tree / "tools", source=EXITING_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        bag, _ = analyse_standalone(tree / "project.ddd.json")
        assert "plugin-invalid" in checks(bag)
        assert re.search(rf"failed in its check hook {TAGGED}: SystemExit\(0\)", messages(bag))


class TestTheHookBoundary:
    """``_call`` wraps every hook - check, compare, generate - the same way; pinned once here
    through ``run_check_hooks`` rather than once per hook kind."""

    def test_a_keyboardinterrupt_in_a_hook_still_interrupts(self, tree: Path) -> None:
        """Not caught alongside ``SystemExit``: a hook is not to blame for the user's own
        Ctrl-C, and it must still be able to stop a run in progress."""
        from ddd.plugins import run_check_hooks

        def interrupting(context: CheckContext) -> None:
            raise KeyboardInterrupt

        dictionary, bag = analysed(tree, declare("local", "X"))
        plugin = Plugin(name="interrupting", check=interrupting)
        with pytest.raises(KeyboardInterrupt):
            run_check_hooks((plugin,), dictionary, lambda _: None, bag, lambda _: None)

    @pytest.mark.parametrize(
        ("code", "rendered"),
        [(None, "SystemExit(None)"), ("bye", "SystemExit('bye')"), (7, "SystemExit(7)")],
    )
    def test_the_exit_code_is_rendered_whatever_shape_it_is(
        self, tree: Path, code: object, rendered: str
    ) -> None:
        """``SystemExit.code`` is ``None``, an int or whatever the plugin passed ``sys.exit``;
        ``str()`` alone would print an empty string for ``None`` and lose the quotes a string
        code needs to be told apart from an int one, so it is rendered explicitly instead."""
        from ddd.plugins import run_check_hooks

        def exiting(context: CheckContext) -> None:
            raise SystemExit(code)

        dictionary, bag = analysed(tree, declare("local", "X"))
        plugin = Plugin(name="exiting", check=exiting)
        with pytest.raises(PluginError, match=re.escape(f"failed in its check hook: {rendered}")):
            run_check_hooks((plugin,), dictionary, lambda _: None, bag, lambda _: None)


class TestAnInterruptedRun:
    """Ctrl-C is the user's, and anything else a plugin raises is the plugin's.

    ``_call`` caught ``Exception`` and ``SystemExit``, which is not everything: a
    ``BaseException`` of another kind - ``asyncio.CancelledError``, or one a plugin declared
    itself - escaped as a traceback carrying the findings exit code, and a ``KeyboardInterrupt``
    inside a hook printed thirty lines of python.
    """

    def tagged_project(self, tree: Path, body: str) -> str:
        source = TAG_PLUGIN.replace(
            "def check(context: CheckContext) -> None:\n",
            f"def check(context: CheckContext) -> None:\n    {body}\n",
        )
        write_plugin(tree / "tools", source=source)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        return str(tree / "project.ddd.json")

    def test_a_base_exception_from_a_hook_is_the_plugins_failure(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        body = 'raise type("Boom", (BaseException,), {})("boom")'
        assert main(["check", self.tagged_project(tree, body)]) == EXIT_USAGE
        captured = capsys.readouterr().err
        assert re.search(rf"plugin 'tag' failed in its check hook {TAGGED}: Boom: boom", captured)
        assert "Traceback" not in captured

    def test_a_base_exception_from_a_plugins_model_is_too(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A validator on a plugin's own model is plugin code on the same footing."""
        source = MODEL_PLUGIN.replace("BODY", 'raise type("Boom", (BaseException,), {})("boom")')
        write_plugin(tree / "tools", "model_plugin.py", source)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/model_plugin.py"]),
                "a.ddd.json": component(
                    "A", declare("local", "X", extensions={"broken": {"tag": "t"}})
                ),
            },
        )
        assert main(["check", str(tree / "project.ddd.json")]) == EXIT_USAGE
        captured = capsys.readouterr().err
        assert re.search(
            rf"plugin 'broken' failed validating {AN_EXTENSIONS_BLOCK}: Boom: boom", captured
        )
        assert "Traceback" not in captured

    def test_an_interrupt_is_one_line_and_the_shell_s_own_code(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """130 is what a shell reports for a command killed by SIGINT, and what a caller
        that distinguishes an interrupt from a finding looks for."""
        assert main(["check", self.tagged_project(tree, "raise KeyboardInterrupt")]) == 130
        captured = capsys.readouterr().err
        assert "ddd: interrupted" in captured
        assert "Traceback" not in captured


class TestThePluginModelBoundary:
    """A plugin's pydantic model is plugin code too, and is guarded like a hook.

    Every ``extensions`` block DDD reads is validated against the model whose plugin owns it,
    so a ``@field_validator`` on that model runs on the reader's own files. Pydantic gives two
    of its verdicts back as a ``ValidationError`` - a ``ValueError`` or an ``AssertionError``
    from a validator - and those are the block's problem, a finding. Everything else the model
    raises would leave the boundary raw were it not guarded, so the tests below are one per branch
    of ``guarding_plugin_model``: a wrapped raise, a wrapped exit, and a verdict left alone.
    """

    def broken(self, tree: Path, body: str) -> str:
        write_plugin(tree / "tools", "model_plugin.py", MODEL_PLUGIN.replace("BODY", body))
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/model_plugin.py"]),
                "a.ddd.json": component(
                    "A", declare("local", "X", extensions={"broken": {"tag": "t"}})
                ),
            },
        )
        return str(tree / "project.ddd.json")

    def test_a_validator_that_raises_is_a_usage_error_naming_the_plugin(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A ``RuntimeError`` in a validator must not end ``ddd check`` in a traceback about
        pydantic internals, which names neither the plugin nor anything the reader can act on."""
        assert main(["check", self.broken(tree, 'raise RuntimeError("boom")')]) == EXIT_USAGE
        captured = capsys.readouterr().err
        assert re.search(
            rf"ddd: plugin 'broken' failed validating {AN_EXTENSIONS_BLOCK}: RuntimeError: boom",
            captured,
        )
        assert "Traceback" not in captured

    def test_a_validator_that_exits_is_a_usage_error_too(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``sys.exit`` in a validator is a usage error that names the plugin and the exit: let
        through, it would end ``ddd check`` with the plugin's own code, printing nothing at all, and
        a build would read a 9 and have to guess - worse than a traceback."""
        assert main(["check", self.broken(tree, "sys.exit(9)")]) == EXIT_USAGE
        captured = capsys.readouterr().err
        assert re.search(
            rf"ddd: plugin 'broken' failed validating {AN_EXTENSIONS_BLOCK}: SystemExit\(9\)",
            captured,
        )
        assert "Traceback" not in captured

    def test_a_verdict_of_the_model_stays_the_project_s_own_finding(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Refusing a block that does not fit is what a model is *for*: that verdict is about
        the reader's file, and is reported where it always was, on the block."""
        assert main(["check", self.broken(tree, 'raise ValueError("not a tag")')]) == EXIT_FINDINGS
        captured = capsys.readouterr().err
        assert "not a tag" in captured
        assert "failed validating" not in captured

    def broken_beside_a_finding(self, tree: Path) -> str:
        """The model raises on one component's block, and another component has a ``schema``
        error of its own: the findings of the run are not lost with the plugin's defect."""
        root = self.broken(tree, 'raise RuntimeError("validator defect")')
        write_tree(
            tree,
            {
                "project.ddd.json": project(
                    "P", "a.ddd.json", "b.ddd.json", plugins=["tools/model_plugin.py"]
                ),
                "b.ddd.json": component("B", declare("local", "Y", "uint7")),
            },
        )
        return root

    def test_the_findings_of_the_run_are_printed_before_the_defect(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A hook that raises reports the findings gathered before it ran, and the pages say a
        model is reported the same way; the load stood outside that guard, so the ``schema``
        finding was lost with the plugin's defect."""
        assert main(["check", self.broken_beside_a_finding(tree)]) == EXIT_USAGE
        captured = capsys.readouterr().err
        defect = "ddd: plugin 'broken' failed validating an 'extensions' block"
        assert "error[schema]" in captured
        assert captured.index("error[schema]") < captured.index(defect)

    def test_check_prints_its_document_when_a_model_raises(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``--format json`` promises a document on stdout; a model that raised left it empty."""
        arguments = ["check", self.broken_beside_a_finding(tree), "--format", "json"]
        assert main(arguments) == EXIT_USAGE
        document = json.loads(capsys.readouterr().out)
        assert [entry["check"] for entry in document["diagnostics"]] == ["schema"]

    def test_sources_lists_the_project_and_reports_the_defect_beside_it(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """What a build watches is what the project names, whether or not a model of a plugin
        raises: the listing goes out with the defect as ``plugin-invalid``, rather than an exit
        of 2 and none, which the module read as a project it could not resolve."""
        root = self.broken_beside_a_finding(tree)
        assert main(["sources", root]) == EXIT_OK
        captured = capsys.readouterr()
        listed = captured.out.splitlines()
        assert (tree / "a.ddd.json").resolve().as_posix() in listed
        assert (tree / "tools" / "model_plugin.py").resolve().as_posix() in listed
        assert "error[plugin-invalid]" in captured.err
        assert re.search(
            rf"failed validating {AN_EXTENSIONS_BLOCK}: \w+: validator defect", captured.err
        )
        assert "error[schema]" in captured.err

    def test_sources_in_json_carries_the_defect_among_its_diagnostics(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["sources", self.broken_beside_a_finding(tree), "--format", "json"]) == EXIT_OK
        document = json.loads(capsys.readouterr().out)
        assert (tree / "tools" / "model_plugin.py").resolve().as_posix() in document["sources"]
        assert {entry["check"] for entry in document["diagnostics"]} == {
            "plugin-invalid",
            "schema",
        }

    @pytest.mark.parametrize("output_format", ["text", "json"])
    def test_artefacts_lists_what_the_project_names_and_reports_the_defect(
        self, tree: Path, capsys: pytest.CaptureFixture[str], output_format: str
    ) -> None:
        root = self.broken_beside_a_finding(tree)
        assert main(["artefacts", root, "--format", output_format]) == EXIT_OK
        captured = capsys.readouterr()
        if output_format == "json":
            document = json.loads(captured.out)
            assert [entry["name"] for entry in document["artefacts"]] == ["c", "a2l"]
            # The plugin has a model and no backend: named, not an artefact.
            assert document["plugins_without_artefact"] == ["broken"]
            assert "plugin-invalid" in {entry["check"] for entry in document["diagnostics"]}
        else:
            assert "built-in" in captured.out
            assert "error[plugin-invalid]" in captured.err

    def test_the_language_server_survives_a_model_that_exits(self, tree: Path) -> None:
        """The server promises findings and never an exception. A model runs while the files
        are read, before any hook, so this reaches the boundary by a different road than the
        hook that exits does - and has to arrive at the same place."""
        bag, _ = analyse_standalone(Path(self.broken(tree, "sys.exit(9)")))
        assert "plugin-invalid" in checks(bag)
        assert re.search(
            rf"failed validating {AN_EXTENSIONS_BLOCK}: SystemExit\(9\)", messages(bag)
        )


class TestSettings:
    def test_a_plugin_without_a_project_model_has_none(self) -> None:
        assert settings_of(Plugin(name="bare"), {"bare": {"x": 1}}) is None

    def test_invalid_settings_are_the_plugins_error(self, tmp_path: Path) -> None:
        source = TAG_PLUGIN.replace('prefix: str = ""', "prefix: str")
        plugin = load_plugin(str(write_plugin(tmp_path, "strict_tag.py", source)), tmp_path)
        with pytest.raises(PluginError, match="settings of plugin 'tag' are invalid"):
            settings_of(plugin, {})


def two_deliveries(base: Path, old_tag: str, new_tag: str) -> tuple[str, str]:
    """Two projects naming the tag plugin, whose one object is tagged differently."""
    write_plugin(base / "tools")
    for name, tag in (("old", old_tag), ("new", new_tag)):
        write_tree(
            base,
            {
                f"{name}.ddd.json": project(
                    "P", f"{name}-a.ddd.json", plugins=["tools/tag_plugin.py"]
                ),
                f"{name}-a.ddd.json": component(
                    "A", declare("local", "X", extensions={"tag": {"tag": tag}})
                ),
            },
        )
    return str(base / "old.ddd.json"), str(base / "new.ddd.json")


def dumped(root: str, base: Path, name: str, capsys: pytest.CaptureFixture[str]) -> str:
    assert main(["dump", root, "-W", "missing-id=ignore"]) == EXIT_OK
    path = base / name
    path.write_text(capsys.readouterr().out, encoding="utf-8")
    return str(path)


class TestTheCompareHook:
    def test_a_candidate_project_runs_its_own_plugins(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = two_deliveries(tree, "a", "b")
        assert main(["compare", old, new, "-W", "missing-id=ignore"]) == EXIT_FINDINGS
        assert "error[tag/retagged]: 'X' was retagged" in capsys.readouterr().err

    def test_check_with_a_baseline_runs_them_too(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = two_deliveries(tree, "a", "b")
        arguments = ["check", new, "--baseline", old, "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_FINDINGS
        assert "tag/retagged" in capsys.readouterr().err

    def test_an_unchanged_tag_is_no_finding(self, tree: Path) -> None:
        old, new = two_deliveries(tree, "a", "a")
        assert main(["compare", old, new, "-W", "missing-id=ignore"]) == EXIT_OK

    def test_two_dumps_without_the_plugin_say_so(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = two_deliveries(tree, "a", "b")
        old_dump, new_dump = (
            dumped(old, tree, "old.json", capsys),
            dumped(new, tree, "new.json", capsys),
        )
        assert main(["compare", old_dump, new_dump]) == EXIT_OK
        captured = capsys.readouterr().err
        assert "warning[missing-plugin]: the baseline was produced with plugin 'tag'" in captured
        assert "warning[missing-plugin]: the candidate was produced with plugin 'tag'" in captured
        assert "its comparison rules did not run" in captured
        assert "tag/retagged" not in captured

    def test_each_side_s_missing_plugin_sits_on_the_file_that_records_it(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Both findings were located at the candidate, so the one about the baseline pointed
        at a file that does not record the plugin it is about."""
        old, new = two_deliveries(tree, "a", "b")
        old_dump, new_dump = (
            dumped(old, tree, "old.json", capsys),
            dumped(new, tree, "new.json", capsys),
        )
        assert main(["compare", old_dump, new_dump]) == EXIT_OK
        located = {
            line.split(": warning[missing-plugin]: ")[0]: line
            for line in capsys.readouterr().err.splitlines()
            if "missing-plugin" in line
        }
        assert set(located) == {Path(old_dump).as_posix(), Path(new_dump).as_posix()}
        assert "the baseline was produced" in located[Path(old_dump).as_posix()]
        assert "the candidate was produced" in located[Path(new_dump).as_posix()]

    def test_a_plugin_only_the_baseline_names_is_not_called_unloaded(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The run did load it - for the baseline's own analysis - and its rules still did
        not run, because the comparison hooks are the candidate's."""
        old, _ = two_deliveries(tree, "a", "b")
        write_tree(
            tree,
            {
                "plain.ddd.json": project("P", "plain-a.ddd.json"),
                "plain-a.ddd.json": component("A", declare("local", "X")),
            },
        )
        arguments = ["compare", old, str(tree / "plain.ddd.json"), "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_OK
        captured = capsys.readouterr().err
        assert "is not among the candidate's plugins" in captured
        assert "this run has not loaded" not in captured

    @pytest.mark.parametrize(
        "others", [[], ["tools/silent_plugin.py"]], ids=["its only one", "its second"]
    )
    def test_an_override_naming_a_check_of_the_baselines_plugin_is_accepted(
        self, tree: Path, capsys: pytest.CaptureFixture[str], others: list[str]
    ) -> None:
        """The plugin ran for the baseline, so its checks are checks this run knows; refusing
        the override said the opposite of what the same run reports beside it."""
        old, _ = two_deliveries(tree, "a", "b")
        silent = 'from ddd.plugins import Plugin\n\nPLUGIN = Plugin(name="silent")\n'
        write_plugin(tree / "tools", "silent_plugin.py", silent)
        plugins = [*others, "tools/tag_plugin.py"]
        write_tree(
            tree,
            {
                "old.ddd.json": project("P", "old-a.ddd.json", plugins=plugins),
                "plain.ddd.json": project("P", "plain-a.ddd.json"),
                "plain-a.ddd.json": component("A", declare("local", "X")),
            },
        )
        arguments = ["compare", old, str(tree / "plain.ddd.json"), "-W", "missing-id=ignore"]
        assert main([*arguments, "-W", "tag/retagged=ignore"]) == EXIT_OK
        assert "unknown check" not in capsys.readouterr().err

    def test_an_override_naming_a_check_nobody_registers_is_still_refused(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = two_deliveries(tree, "a", "b")
        arguments = ["compare", old, new, "-W", "tag/no-such=ignore"]
        assert main(arguments) == EXIT_USAGE
        assert "unknown check 'tag/no-such'" in capsys.readouterr().err

    def test_the_option_loads_the_plugin_for_two_dumps(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = two_deliveries(tree, "a", "b")
        old_dump, new_dump = (
            dumped(old, tree, "old.json", capsys),
            dumped(new, tree, "new.json", capsys),
        )
        monkeypatch.chdir(tree)
        arguments = ["compare", old_dump, new_dump, "--plugin", "tools/tag_plugin.py"]
        assert main(arguments) == EXIT_FINDINGS
        captured = capsys.readouterr().err
        assert "missing-plugin" not in captured
        assert "error[tag/retagged]: 'X' was retagged" in captured

    def test_the_option_is_refused_beside_a_project_candidate(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = two_deliveries(tree, "a", "b")
        monkeypatch.chdir(tree)
        arguments = [
            "compare",
            old,
            new,
            "--plugin",
            "tools/tag_plugin.py",
            "-W",
            "missing-id=ignore",
        ]
        assert main(arguments) == EXIT_USAGE
        assert "a project description names its own" in capsys.readouterr().err

    def test_a_provisional_override_is_verified_against_the_loaded_plugins(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = two_deliveries(tree, "a", "b")
        old_dump, new_dump = (
            dumped(old, tree, "old.json", capsys),
            dumped(new, tree, "new.json", capsys),
        )
        monkeypatch.chdir(tree)
        relaxed = [
            "compare",
            old_dump,
            new_dump,
            "--plugin",
            "tools/tag_plugin.py",
            "-W",
            "tag/retagged=warning",
        ]
        assert main(relaxed) == EXIT_OK
        assert main(["compare", old_dump, new_dump, "-W", "tag/retagged=warning"]) == EXIT_USAGE
        assert "no loaded plugin registers it" in capsys.readouterr().err

    def test_a_dump_without_the_settings_a_plugin_requires_is_the_plugins_error(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = two_deliveries(tree, "a", "b")
        old_dump, new_dump = (
            dumped(old, tree, "old.json", capsys),
            dumped(new, tree, "new.json", capsys),
        )
        # A dump made with plain TAG_PLUGIN always carries 'prefix' with its default filled
        # in, so relaxing 'prefix' back to required would still find it stated. What the dump
        # never carries is a setting the plugin only started requiring afterwards.
        source = TAG_PLUGIN.replace('prefix: str = ""', 'prefix: str = ""\n    added: str')
        write_plugin(tree / "tools", "strict_tag.py", source)
        monkeypatch.chdir(tree)
        arguments = ["compare", old_dump, new_dump, "--plugin", "tools/strict_tag.py"]
        assert main(arguments) == EXIT_USAGE
        said = capsys.readouterr().err
        assert said.startswith("ddd: the settings of plugin 'tag' are invalid: ")
        # Pydantic says it over several lines, and the run still ends with the one line its
        # clause writes, each line feed written out, as PluginError's docstring says.
        assert said.count("\n") == 1
        assert "\\x0a" in said

    def test_a_plugin_the_baseline_records_is_missing_unless_the_candidate_skipped_one(
        self, tree: Path
    ) -> None:
        """A plugin the candidate's read skipped has a name only its module knows, so any the
        baseline records may be it."""
        from ddd.plugins import run_compare_hooks

        recorded, _ = analysed(tree, declare("local", "X"))
        candidate = recorded.model_copy(update={"plugins": ()})
        reported = DiagnosticBag()
        run_compare_hooks((), recorded, candidate, lambda _: None, reported, lambda _: None, None)
        assert checks(reported) == ["missing-plugin"]
        assert "the baseline was produced with plugin 'tag'" in messages(reported)
        skipping = DiagnosticBag()
        run_compare_hooks(
            (),
            recorded,
            candidate,
            lambda _: None,
            skipping,
            lambda _: None,
            None,
            skipped=("tools/tag_plugin.py",),
        )
        assert checks(skipping) == []

    def test_a_plugin_without_a_compare_hook_is_nothing(self, tree: Path) -> None:
        from ddd.plugins import run_compare_hooks

        # analysed() always loads the tag plugin, so it must be among the loaded plugins here
        # too - otherwise 'missing-plugin' fires and this stops testing what it says it tests.
        dictionary, bag = analysed(tree, declare("local", "X"))
        plugins = (Plugin(name="bare"), Plugin(name="tag"))
        run_compare_hooks(
            plugins, dictionary, dictionary, lambda _: None, bag, lambda _: None, None
        )
        assert checks(bag) == []


EXCLUDED = """
class S(BaseModel):
    a: int = Field(exclude=True)
"""
"""A field the model requires and its dump leaves out."""

DOUBLING = """
class S(BaseModel):
    a: int

    @field_validator("a")
    @classmethod
    def twice(cls, value: int) -> int:
        return value * 2
"""
"""A validator that does not hand back what it is given: a value read twice doubles twice."""

MEDDLING = """
class S(BaseModel):
    a: int = 1
    keys: list[str] = []


def meddle(settings: S) -> None:
    settings.a = 99
    settings.keys.append("x")
"""
"""A model whose check and compare hooks change their settings once they have said what they
were handed: a field assigned, and a list appended to in place."""

UNCOPIABLE = """
class S(BaseModel):
    a: int = 1

    def __copy__(self) -> S:
        raise RuntimeError("this model is not to be copied")
"""
"""A model whose own copying raises: the one way the shallow copy a hook is handed can fail."""

SPLITTING = """
class S(BaseModel):
    keys: list[str] = []

    @field_validator("keys", mode="before")
    @classmethod
    def split(cls, value: object) -> list[str]:
        if not isinstance(value, str):
            raise ValueError("keys are written as one string, a,b")
        return value.split(",")
"""
"""A validator that changes what it is given and refuses what it handed back: keys written as
one string become a list, which it does not take."""

STRICT_ENUM = """
class S(BaseModel):
    model_config = ConfigDict(strict=True)
    colour: Colour = Colour.RED
"""
"""A strict enum at its default, which the dump writes as the string a strict field refuses."""

STRICT_DATE = """
class S(BaseModel):
    model_config = ConfigDict(strict=True)
    since: datetime.date = datetime.date(2020, 1, 1)
"""

SERIALIZED = """
class S(BaseModel):
    keys: list[int] = [1, 2]

    @field_serializer("keys")
    def joined(self, keys: list[int]) -> str:
        return ",".join(str(key) for key in keys)
"""
"""A serializer writing a list as one string, which the field does not read."""

DRAWN = """
import itertools

_DRAWN = itertools.count(1)


class S(BaseModel):
    a: int = Field(default_factory=lambda: next(_DRAWN))
"""
"""A default drawn afresh at each validation, as a time or a uuid would be: the count it was
drawn at says which validation a value came from."""

HANDED = {
    "a field its dump leaves out": (EXCLUDED, {"a": 3}, "S(a=3)"),
    "a validator read twice": (DOUBLING, {"a": 5}, "S(a=10)"),
    "a strict enum by default": (STRICT_ENUM, None, "S(colour=<Colour.RED: 'red'>)"),
    "a strict date by default": (STRICT_DATE, None, "S(since=datetime.date(2020, 1, 1))"),
    "a serializer of another shape": (SERIALIZED, None, "S(keys=[1, 2])"),
}
"""Models whose dump does not read back as their block did, each as ``(model, stated, handed)``:
the block the project states, ``None`` for none, and the settings a hook is handed of it."""


class TestAHookIsHandedTheSettingsTheProjectStates:
    """Settings read back from the dictionary's dump of the block, validated once more, would fail,
    since a model reads its own dump only as far as it was written to: a field the dump leaves out,
    a validator changing a value each time it reads one, a strict field the dump writes as a string,
    a serializer of another shape. Each would stop a run with a hook in it at exit 2, or hand the
    hook a value nobody stated, over a block the loader had taken. A hook over a project is handed
    the settings validated from the block the project states; an archived dictionary alone, which
    states none, has its own block read back."""

    @pytest.mark.parametrize("case", sorted(HANDED))
    def test_the_check_hook(
        self, tree: Path, capsys: pytest.CaptureFixture[str], case: str
    ) -> None:
        model, stated, handed = HANDED[case]
        root = stating(tree, model, stated)
        assert main(["check", root, "-W", "missing-id=ignore"]) == EXIT_OK, capsys.readouterr().err
        assert f"check was handed {handed}" in capsys.readouterr().err

    @pytest.mark.parametrize("case", sorted(HANDED))
    def test_the_backend_hook_named_and_under_all(
        self, tree: Path, capsys: pytest.CaptureFixture[str], case: str
    ) -> None:
        model, stated, handed = HANDED[case]
        root = stating(tree, model, stated)
        for artefact, options in (("set", []), ("all", ["-t", str(TEMPLATES)])):
            out = tree / artefact
            arguments = ["generate", artefact, root, "-o", str(out), *options]
            assert main([*arguments, "-W", "missing-id=ignore"]) == EXIT_OK, capsys.readouterr().err
            said = (out / "handed.txt").read_text(encoding="utf-8")
            assert said == f"backend was handed {handed}\n"

    @pytest.mark.parametrize("case", sorted(HANDED))
    def test_the_compare_hook_of_a_project_candidate(
        self, tree: Path, capsys: pytest.CaptureFixture[str], case: str
    ) -> None:
        model, stated, handed = HANDED[case]
        old, new = stating(tree, model, stated, "old"), stating(tree, model, stated, "new")
        arguments = ["compare", old, new, "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_OK, capsys.readouterr().err
        assert f"compare was handed {handed}" in capsys.readouterr().err

    def test_an_archived_candidate_is_read_back_from_the_block_it_carries(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Two dumps under ``ddd compare --plugin`` come with no project to take the settings
        from: the candidate's are read back from its own block, keyed by alias as its file was."""
        old = stating(tree, ALIASED, {"max-key": 5}, "old")
        new = stating(tree, ALIASED, {"max-key": 5}, "new")
        old_dump, new_dump = (
            dumped(old, tree, "old.json", capsys),
            dumped(new, tree, "new.json", capsys),
        )
        monkeypatch.chdir(tree)
        arguments = ["compare", old_dump, new_dump, "--plugin", "tools/set_plugin.py"]
        assert main(arguments) == EXIT_OK, capsys.readouterr().err
        assert "compare was handed S(max_key=5)" in capsys.readouterr().err

    def test_an_archive_its_model_cannot_read_back_is_the_plugins_error(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """What the dump of a block leaves out an archive does not have, and a run over the
        project does: the two projects compare, and their two dumps are the plugin's usage
        error."""
        old = stating(tree, EXCLUDED, {"a": 3}, "old")
        new = stating(tree, EXCLUDED, {"a": 3}, "new")
        assert main(["compare", old, new, "-W", "missing-id=ignore"]) == EXIT_OK
        capsys.readouterr()
        old_dump, new_dump = (
            dumped(old, tree, "old.json", capsys),
            dumped(new, tree, "new.json", capsys),
        )
        monkeypatch.chdir(tree)
        arguments = ["compare", old_dump, new_dump, "--plugin", "tools/set_plugin.py"]
        assert main(arguments) == EXIT_USAGE
        assert "the settings of plugin 'set' are invalid" in capsys.readouterr().err

    def test_an_archive_of_a_validator_read_twice_reads_a_value_nobody_stated(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A validator that changes what it is given, and takes what it handed back, reads its
        own dump without an error and changes it once more: two archives of a project
        stating 5 carry the 10 it made of it, and comparing them hands the hook 20 and exits 0,
        with nothing said. Not every model whose dump does not read back fails where the dump is
        read."""
        old = stating(tree, DOUBLING, {"a": 5}, "old")
        new = stating(tree, DOUBLING, {"a": 5}, "new")
        old_dump, new_dump = (
            dumped(old, tree, "old.json", capsys),
            dumped(new, tree, "new.json", capsys),
        )
        archived = json.loads(Path(new_dump).read_text(encoding="utf-8"))
        assert archived["extensions"] == {"set": {"a": 10}}
        monkeypatch.chdir(tree)
        arguments = ["compare", old_dump, new_dump, "--plugin", "tools/set_plugin.py"]
        assert main(arguments) == EXIT_OK, capsys.readouterr().err
        assert "compare was handed S(a=20)" in capsys.readouterr().err

    def test_an_archive_of_a_validator_refusing_what_it_hands_back_is_the_plugins_error(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A validator that does not hand back what it is given fails where its dump is read when
        it refuses what it handed back: keys written as one string become a list over the
        project, which its hooks are handed, and two archives of it are the plugin's usage
        error."""
        old = stating(tree, SPLITTING, {"keys": "a,b"}, "old")
        new = stating(tree, SPLITTING, {"keys": "a,b"}, "new")
        assert main(["check", new, "-W", "missing-id=ignore"]) == EXIT_OK, capsys.readouterr().err
        assert "check was handed S(keys=['a', 'b'])" in capsys.readouterr().err
        old_dump, new_dump = (
            dumped(old, tree, "old.json", capsys),
            dumped(new, tree, "new.json", capsys),
        )
        monkeypatch.chdir(tree)
        arguments = ["compare", old_dump, new_dump, "--plugin", "tools/set_plugin.py"]
        assert main(arguments) == EXIT_USAGE
        assert "the settings of plugin 'set' are invalid" in capsys.readouterr().err

    def test_a_field_a_check_hook_assigns_is_its_own_and_a_list_it_appends_to_is_not(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Every hook is handed a shallow copy of the one instance: the backend after a check hook
        that assigned ``a`` is handed the validated value, and sees the list the check hook
        appended to, which the copies share."""
        root = stating(tree, MEDDLING, None)
        out = tree / "out"
        arguments = ["generate", "set", root, "-o", str(out), "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_OK, capsys.readouterr().err
        assert "check was handed S(a=1, keys=[])" in capsys.readouterr().err
        said = (out / "handed.txt").read_text(encoding="utf-8")
        assert said == "backend was handed S(a=1, keys=['x'])\n"

    def test_a_model_that_refuses_its_copy_is_the_plugins_failure(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The copy a hook is handed is made by the model's own code, and a model whose copying
        raises is a defect of the plugin like a validator that raises: a usage error naming the
        plugin, not a traceback."""
        root = stating(tree, UNCOPIABLE, None)
        assert main(["check", root, "-W", "missing-id=ignore"]) == EXIT_USAGE
        said = capsys.readouterr().err
        assert re.search(
            r"plugin 'set' failed copying its settings at line \d+ of '[^']*set_plugin\.py': "
            r"RuntimeError: this model is not to be copied",
            said,
        )

    def test_a_field_a_check_hook_assigns_stays_out_of_the_compare_hook(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The candidate's check hook, run by its analysis, assigns ``a``; its compare hook, run by
        the comparison after it, is handed the validated value."""
        old, new = stating(tree, MEDDLING, None, "old"), stating(tree, MEDDLING, None, "new")
        assert main(["compare", old, new, "-W", "missing-id=ignore"]) == EXIT_OK
        said = capsys.readouterr().err
        assert "check was handed S(a=1, keys=[])" in said
        assert "compare was handed S(a=1, keys=['x'])" in said

    @pytest.mark.parametrize("stated", [None, {}], ids=["no block", "an empty block"])
    def test_a_default_drawn_afresh_is_one_value_for_the_dump_and_every_hook(
        self, tree: Path, capsys: pytest.CaptureFixture[str], stated: dict | None
    ) -> None:
        """One instance is validated from the block the project states - an empty one, or none,
        and so ``{}`` - and the dictionary's dump of the settings and every hook of the run hold
        it, so a default drawn afresh at each validation is drawn once: a backend stamping one
        agrees with the dictionary archived beside its artefact, as when each hook read the
        dump's value back."""
        root = stating(tree, DRAWN, stated)
        out, written = tree / "out", tree / "dictionary.json"
        arguments = ["generate", "set", root, "-o", str(out), "--dictionary", str(written)]
        assert main([*arguments, "-W", "missing-id=ignore"]) == EXIT_OK, capsys.readouterr().err
        drawn = json.loads(written.read_text(encoding="utf-8"))["extensions"]["set"]["a"]
        assert f"check was handed S(a={drawn})" in capsys.readouterr().err
        said = (out / "handed.txt").read_text(encoding="utf-8")
        assert said == f"backend was handed S(a={drawn})\n"

    def test_a_default_drawn_afresh_is_one_value_for_a_candidate_s_hooks(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The candidate project's check hook, run by its analysis, and its compare hook, run by
        the comparison, are handed one instance: the baseline's own hooks report into a bag of
        its own, so the one check finding said is the candidate's."""
        old, new = stating(tree, DRAWN, None, "old"), stating(tree, DRAWN, None, "new")
        assert main(["compare", old, new, "-W", "missing-id=ignore"]) == EXIT_OK
        said = capsys.readouterr().err
        checked = re.findall(r"check was handed (S\(a=\d+\))", said)
        assert len(checked) == 1, said
        assert f"compare was handed {checked[0]}" in said


class TestWhenAnOverrideIsVerified:
    """A ``-W`` naming a plugin's check is held to the plugins this run loaded, whether or
    not the run got as far as a dictionary, and to all of them when there is a baseline."""

    def broken_project(self, tree: Path) -> str:
        """A project naming the tag plugin and one include that does not exist."""
        write_plugin(tree / "tools")
        write_tree(
            tree,
            {
                "p.ddd.json": project(
                    "P", "a.ddd.json", "gone.ddd.json", plugins=["tools/tag_plugin.py"]
                ),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        return str(tree / "p.ddd.json")

    def test_a_typo_is_refused_although_the_load_reported_an_error(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The plugins are loaded by the time an include is missed, so a check name nothing
        registers is a usage error on this run rather than on the first run that happens to
        load cleanly - which is when the typo would surface."""
        arguments = ["check", self.broken_project(tree), "-W", "tag/no-such=error"]
        assert main(arguments) == EXIT_USAGE
        captured = capsys.readouterr().err
        assert "unknown check 'tag/no-such'" in captured
        # The findings gathered before the usage error are still printed first.
        assert "error[file-not-found]" in captured

    def test_a_check_the_loaded_plugin_registers_survives_that_failure(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        arguments = ["check", self.broken_project(tree), "-W", "tag/bad-prefix=error"]
        assert main(arguments) == EXIT_FINDINGS
        assert "unknown check" not in capsys.readouterr().err

    def test_a_check_of_a_plugin_only_the_baseline_names_is_accepted(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``ddd compare`` accepts it; ``ddd check --baseline`` refused it, because the
        overrides were verified at the end of the analysis - before the baseline was read."""
        old, _ = two_deliveries(tree, "a", "b")
        write_tree(
            tree,
            {
                "plain.ddd.json": project("P", "plain-a.ddd.json"),
                "plain-a.ddd.json": component("A", declare("local", "X")),
            },
        )
        arguments = [
            "check",
            str(tree / "plain.ddd.json"),
            "--baseline",
            old,
            "-W",
            "missing-id=ignore",
            "-W",
            "tag/retagged=ignore",
        ]
        assert main(arguments) == EXIT_OK
        assert "unknown check" not in capsys.readouterr().err

    def test_a_typo_beside_a_baseline_is_still_refused(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, new = two_deliveries(tree, "a", "b")
        arguments = ["check", new, "--baseline", old, "-W", "tag/no-such=ignore"]
        assert main(arguments) == EXIT_USAGE
        assert "unknown check 'tag/no-such'" in capsys.readouterr().err

    def test_a_baseline_that_cannot_be_read_leaves_the_candidates_plugins(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Nothing says which plugins an unreadable baseline names, so the overrides are held
        to the candidate's - the plugin it does name is still accepted."""
        _, new = two_deliveries(tree, "a", "b")
        arguments = [
            "check",
            new,
            "--baseline",
            str(tree / "gone.json"),
            "-W",
            "missing-id=ignore",
            "-W",
            "tag/bad-prefix=ignore",
        ]
        assert main(arguments) == EXIT_FINDINGS
        captured = capsys.readouterr().err
        assert "unknown check" not in captured
        assert "gone.json" in captured

    def test_a_candidate_that_did_not_resolve_beside_a_baseline_still_holds_the_override(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        old, _ = two_deliveries(tree, "a", "b")
        arguments = ["check", self.broken_project(tree), "--baseline", old, "-W", "no/such=error"]
        assert main(arguments) == EXIT_USAGE
        assert "unknown check 'no/such'" in capsys.readouterr().err


FIXED_PLUGIN = '''
"""A plugin whose one check is reported on every run, at a severity no ``-W`` changes."""

from ddd.diagnostics import CheckInfo, Severity
from ddd.plugins import CheckContext, Plugin


def check(context: CheckContext) -> None:
    context.bag.add("fixed/always", "reported on every run")


PLUGIN = Plugin(
    name="fixed",
    checks=(CheckInfo("fixed/always", Severity.WARNING, "always reported", overridable=False),),
    check=check,
)
'''

LOOSE_PLUGIN = """
from ddd.diagnostics import CheckInfo
from ddd.plugins import CheckContext, Plugin

LOOSE = CheckInfo("loose/x", "warning", "a check")


def check(context: CheckContext) -> None:
    context.bag.add("loose/x", "reported on every run")


PLUGIN = Plugin(name="loose", checks=(LOOSE,), check=check)
"""
"""A plugin stating its check's default severity as the string, not the ``Severity``, and
reporting that check on every run."""


class TestAPluginsCheckIsHeldToWhatItDeclares:
    """A check a plugin registers as fixed is fixed against a ``-W`` as a built-in one is, and a
    check whose default severity is no ``Severity`` makes its plugin ``plugin-invalid``, with the
    reason, where a run reporting it would fail as an unexpected ``AttributeError``."""

    @staticmethod
    def naming(tree: Path, name: str, source: str) -> str:
        """A project naming the plugin file ``tools/<name>.py``, with one component."""
        write_plugin(tree / "tools", f"{name}.py", source)
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "a.ddd.json", plugins=[f"tools/{name}.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        return str(tree / "p.ddd.json")

    def test_an_override_of_a_fixed_check_is_the_usage_error_a_built_in_ones_is(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Accepted, it changed nothing: the finding it named was reported as it was, exit 0,
        where ``-W schema=ignore`` is refused."""
        root = self.naming(tree, "fixed", FIXED_PLUGIN)
        quiet = ["-W", "missing-id=ignore"]
        assert main(["check", root, *quiet]) == EXIT_OK
        assert "warning[fixed/always]: reported on every run" in capsys.readouterr().err
        for severity in ("ignore", "error", "warning"):
            assert main(["check", root, *quiet, "-W", f"fixed/always={severity}"]) == EXIT_USAGE
            said = capsys.readouterr().err.splitlines()
            assert said[-1] == "ddd: the severity of check 'fixed/always' cannot be changed"
        assert main(["check", root, *quiet, "-W", "schema=ignore"]) == EXIT_USAGE
        said = capsys.readouterr().err.splitlines()
        assert said[-1] == "ddd: the severity of check 'schema' cannot be changed"

    def test_it_is_accepted_unverified_while_its_plugin_did_not_run(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self.naming(tree, "fixed", FIXED_PLUGIN)
        arguments = ["check", "--no-plugins", root, "-W", "missing-id=ignore"]
        assert main([*arguments, "-W", "fixed/always=ignore"]) == EXIT_OK
        said = capsys.readouterr().err
        assert "warning[plugin-skipped]" in said
        assert "cannot be changed" not in said

    def test_the_language_server_reports_a_records_override_of_it_at_the_project(
        self, tree: Path
    ) -> None:
        """As it reports a record naming a plugin's check that nothing registers, and with the
        finding the record named reported as it was."""
        root = Path(self.naming(tree, "fixed", FIXED_PLUGIN)).resolve()
        info = BuildInfo(
            project=root.as_posix(), severity=("fixed/always=ignore", "missing-id=ignore")
        )
        run = run_build(info)
        refused = [
            (found.message, found.location) for found in run.bag if found.check == "plugin-invalid"
        ]
        assert refused == [
            ("the severity of check 'fixed/always' cannot be changed", Location(root))
        ]
        assert "fixed/always" in checks(run.bag)

    def test_a_default_severity_that_is_no_severity_makes_its_plugin_invalid(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Said where the plugin is named, and before ``ddd checks`` lists anything: the first
        run to report the check failed on it as an unexpected ``AttributeError``, and
        ``ddd checks`` listed the built-in checks and then failed at the plugin's.

        The line names the plugin as ``--plugin`` spelled it, separators and a ``.`` segment
        included, and the file its failure is in as a forward-slashed path: on Windows the
        first is backslashed, which a pattern spelling it with ``/`` missed."""
        root = self.naming(tree, "loose", LOOSE_PLUGIN)
        reason = (
            r"failed to import at line 5 of '[^']*/tools/loose\.py': TypeError: the default "
            r"severity of check 'loose/x' must be a Severity, not str"
        )
        assert main(["check", root]) == EXIT_FINDINGS
        assert re.search(
            rf"p\.ddd\.json#project\.plugins\[0\]: error\[plugin-invalid\]: plugin "
            rf"'tools/loose\.py' {reason}$",
            capsys.readouterr().err,
            re.MULTILINE,
        )
        spelling = f"{tree / 'tools'}{os.sep}.{os.sep}loose.py"
        assert main(["checks", "--plugin", spelling]) == EXIT_USAGE
        listed = capsys.readouterr()
        assert listed.out == ""
        assert re.fullmatch(rf"ddd: plugin '{re.escape(spelling)}' {reason}\n", listed.err)


_GENERATE_SIGNATURE = (
    "    def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:\n"
)
RAISING_GENERATE_PLUGIN = TAG_PLUGIN.replace(
    _GENERATE_SIGNATURE, f'{_GENERATE_SIGNATURE}        raise KeyError("nope")\n'
)

NONE_BACKEND_PLUGIN = TAG_PLUGIN.replace("return TagBackend(context.settings)", "return None")
"""The factory hook builds nothing; a defect of the plugin like any other."""

WRONG_TYPE_BACKEND_PLUGIN = TAG_PLUGIN.replace(
    "return TagBackend(context.settings)", 'return "not a backend"'
)
"""The factory hook returns something with neither a ``name`` nor a ``generate``."""

WRONG_GENERATE_BACKEND_PLUGIN = TAG_PLUGIN.replace(
    "return TagBackend(context.settings)",
    'return type("Wrong", (), {"name": "tag", "generate": None})()',
)
"""A valid ``str`` ``name`` but a ``generate`` that is not callable.

The other half of the same check: ``WRONG_TYPE_BACKEND_PLUGIN`` is a bare string, which fails
on ``name`` alone and never reaches the ``callable`` half.
"""

STRING_GENERATE_PLUGIN = TAG_PLUGIN.replace(
    _GENERATE_SIGNATURE, f'{_GENERATE_SIGNATURE}        return "not a list"\n'
)
"""``generate`` returns a single string rather than a list of generated files."""

WRONG_ITEM_GENERATE_PLUGIN = TAG_PLUGIN.replace(
    _GENERATE_SIGNATURE, f"{_GENERATE_SIGNATURE}        return [1]\n"
)
"""``generate`` returns a list, but not one of ``GeneratedFile``."""

WRONG_CONTENT_TYPE_GENERATE_PLUGIN = TAG_PLUGIN.replace(
    _GENERATE_SIGNATURE,
    f'{_GENERATE_SIGNATURE}        return [GeneratedFile(output_dir / "x.h", b"bytes")]\n',
)
"""A real ``Path`` for ``path``, but a ``content`` that is not a ``str``.

The other half of the same check: ``WRONG_ITEM_GENERATE_PLUGIN`` is a bare ``int``, which
fails on ``path`` alone and never reaches the ``content`` half.
"""

ESCAPING_PLUGIN = TAG_PLUGIN.replace('output_dir / "tags.txt"', 'output_dir.parent / "escape.h"')
"""Writes beside ``output_dir`` rather than under it."""

NESTED_PLUGIN = TAG_PLUGIN.replace('output_dir / "tags.txt"', 'output_dir / "sub" / "x.h"')
"""A legitimate artefact one directory below ``output_dir``."""

BARE_PROBE_PLUGIN = TAG_PLUGIN.replace('output_dir / "tags.txt"', 'Path("probe.h")')
"""Never anchors to ``output_dir`` at all; a bare name still means ``output_dir / name``."""


class TestGenerate:
    def project_with_tags(self, tree: Path) -> str:
        tagged(tree, declare("local", "X", extensions={"tag": {"tag": "t"}}), declare("local", "Y"))
        return str(tree / "project.ddd.json")

    def generated(
        self, tree: Path, source: str, capsys: pytest.CaptureFixture[str], *extra: str
    ) -> tuple[int, str]:
        """``ddd generate tag`` over a one-variable project carrying this plugin source.

        Nine tests below differed in the plugin source and in the line they expected back;
        the tree, the plugin file and the arguments were spelled out nine times over, so a
        change to what a plugin file has to contain was nine edits. Returns the exit code
        beside what was said, because a message on its own does not say what the run decided.
        """
        write_plugin(tree / "tools", source=source)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component(
                    "A", declare("local", "X", extensions={"tag": {"tag": "t"}})
                ),
            },
        )
        arguments = [
            "generate",
            "tag",
            str(tree / "project.ddd.json"),
            "-o",
            str(tree / "out"),
            "-W",
            "missing-id=ignore",
            *extra,
        ]
        return main(arguments), capsys.readouterr().err

    def test_a_plugin_artefact_is_generated_by_name(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self.project_with_tags(tree)
        out = tree / "out"
        assert main(["generate", "tag", root, "-o", str(out), "-W", "missing-id=ignore"]) == EXIT_OK
        assert (out / "tags.txt").read_text(encoding="utf-8") == "X t\n"
        assert "wrote" in capsys.readouterr().err

    def test_a_backends_generate_that_raises_is_a_usage_error_naming_the_plugin(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, said = self.generated(tree, RAISING_GENERATE_PLUGIN, capsys)
        assert code == EXIT_USAGE
        assert "plugin 'tag' failed in its generate hook" in said

    def test_a_backend_hook_returning_none_is_a_usage_error_naming_the_plugin(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``None`` is what a hook that only checks its settings and forgets to build a
        backend tends to return; a defect of the plugin, not an ``AttributeError`` later."""
        code, said = self.generated(tree, NONE_BACKEND_PLUGIN, capsys)
        assert code == EXIT_USAGE
        assert "ddd: plugin 'tag' returned no backend from its backend hook" in said
        assert "Traceback" not in said

    def test_a_backend_hook_returning_something_else_names_its_type(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A backend needs a ``name`` and a callable ``generate``; a plain string has neither,
        so it is refused rather than accepted as one because nothing crashed yet."""
        code, said = self.generated(tree, WRONG_TYPE_BACKEND_PLUGIN, capsys)
        assert code == EXIT_USAGE
        assert (
            "ddd: plugin 'tag' returned something other than a backend from its backend "
            "hook: str" in said
        )
        assert "Traceback" not in said

    def test_a_backend_hook_returning_a_valid_name_but_no_generate_names_its_type(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The ``name`` half of the check can pass on its own; a plain string, the only other
        malformed fixture, fails there and never reaches the ``callable`` half this covers."""
        code, said = self.generated(tree, WRONG_GENERATE_BACKEND_PLUGIN, capsys)
        assert code == EXIT_USAGE
        assert (
            "ddd: plugin 'tag' returned something other than a backend from its backend "
            "hook: Wrong" in said
        )
        assert "Traceback" not in said

    def test_a_generate_hook_returning_a_string_is_a_usage_error_naming_the_plugin(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, said = self.generated(tree, STRING_GENERATE_PLUGIN, capsys)
        assert code == EXIT_USAGE
        assert (
            "ddd: plugin 'tag' returned something other than a list of generated files "
            "from its generate hook" in said
        )
        assert "Traceback" not in said

    def test_a_generate_hook_returning_a_list_of_the_wrong_items_is_a_usage_error(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The list itself is the right shape; what it holds is not - checked item by item
        rather than trusted once the outer type is right."""
        code, said = self.generated(tree, WRONG_ITEM_GENERATE_PLUGIN, capsys)
        assert code == EXIT_USAGE
        assert (
            "ddd: plugin 'tag' returned something other than a list of generated files "
            "from its generate hook" in said
        )
        assert "Traceback" not in said

    def test_a_generate_hook_returning_an_item_with_non_str_content_is_a_usage_error(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A real ``Path`` for ``path`` is not enough on its own; ``content`` must be a
        ``str`` too - the bare ``int`` of ``WRONG_ITEM_GENERATE_PLUGIN`` fails on ``path``
        alone and never reaches the ``content`` half this covers."""
        code, said = self.generated(tree, WRONG_CONTENT_TYPE_GENERATE_PLUGIN, capsys)
        assert code == EXIT_USAGE
        assert (
            "ddd: plugin 'tag' returned something other than a list of generated files "
            "from its generate hook" in said
        )
        assert "Traceback" not in said

    def test_a_backend_escaping_the_output_directory_is_a_usage_error_naming_the_path(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, said = self.generated(tree, ESCAPING_PLUGIN, capsys)
        assert code == EXIT_USAGE
        assert "backend 'tag' writes outside the output directory" in said
        assert (tree / "escape.h").resolve().as_posix() in said
        assert not (tree / "out").exists()

    def test_a_backend_escaping_the_output_directory_is_refused_on_a_dry_run_too(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The paths are checked whether or not anything is about to be written."""
        write_plugin(tree / "tools", source=ESCAPING_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component(
                    "A", declare("local", "X", extensions={"tag": {"tag": "t"}})
                ),
            },
        )
        root = str(tree / "project.ddd.json")
        out = tree / "out"
        arguments = [
            "generate",
            "tag",
            root,
            "-o",
            str(out),
            "--dry-run",
            "-W",
            "missing-id=ignore",
        ]
        assert main(arguments) == EXIT_USAGE
        assert "writes outside the output directory" in capsys.readouterr().err
        assert not (tree / "escape.h").exists()

    def test_a_backend_writing_into_a_subdirectory_of_the_output_directory_still_works(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code, said = self.generated(tree, NESTED_PLUGIN, capsys)
        assert code == EXIT_OK
        assert ((tree / "out") / "sub" / "x.h").read_text(encoding="utf-8") == "X t\n"
        assert "wrote" in said

    def test_a_backend_escaping_the_output_directory_is_refused_with_a_relative_output_directory(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The boundary has to hold for the ``-o`` spelling every documented transcript
        actually uses - relative - not only for the absolute one ``tmp_path`` defaults tests
        to. A relative ``-o`` must not be re-anchored back inside itself by a fallback that
        resolves a plugin's escape only after it has already collapsed to something that
        looks contained; resolving ``output_dir`` before the backend runs at all is what
        makes the escape math absolute, and therefore genuinely outside, from the start.
        """
        write_plugin(tree / "tools", source=ESCAPING_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component(
                    "A", declare("local", "X", extensions={"tag": {"tag": "t"}})
                ),
            },
        )
        monkeypatch.chdir(tree)
        root = str(tree / "project.ddd.json")
        arguments = ["generate", "tag", root, "-o", "out", "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_USAGE
        assert "backend 'tag' writes outside the output directory" in capsys.readouterr().err
        # Refused before anything reaches disk: neither where a fallback would re-anchor
        # it (inside the output directory) nor where the plugin actually asked for it.
        assert not (tree / "out" / "escape.h").exists()
        assert not (tree / "escape.h").exists()
        assert not (tree / "out").exists()

    def test_generating_into_a_relative_multi_segment_output_directory_does_not_double_it(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Every built-in backend builds ``output_dir / name`` from the directory it is
        handed. Resolving ``output_dir`` before that call, rather than resolving each backend's
        already-relative result afterwards, is what stops a multi-segment relative ``-o`` such
        as ``build/gen`` - the documentation's own spelling - from doubling into
        ``build/gen/build/...``."""
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        monkeypatch.chdir(tree)
        root = str(tree / "project.ddd.json")
        arguments = [
            "generate",
            "c",
            root,
            "-o",
            "build/gen",
            "-t",
            str(TEMPLATES),
            "-W",
            "missing-id=ignore",
        ]
        assert main(arguments) == EXIT_OK
        assert (tree / "build" / "gen" / "ddd_globals.h").is_file()
        assert not (tree / "build" / "gen" / "build").exists()
        captured = capsys.readouterr().err
        assert "build/gen/ddd_globals.h (created)" in captured
        assert "build/gen/build" not in captured
        assert tree.resolve().as_posix() not in captured

    def test_a_bare_relative_path_from_a_plugin_lands_under_a_relative_output_directory(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A name a plugin never anchors at all still means ``output_dir / name``, not
        wherever the process happens to be running from - exercised through a relative ``-o``
        together with a changed working directory, so a regression that resolved a bare name
        against the cwd instead of the output directory cannot hide behind the two coinciding.
        """
        write_plugin(tree / "tools", source=BARE_PROBE_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component(
                    "A", declare("local", "X", extensions={"tag": {"tag": "t"}})
                ),
            },
        )
        monkeypatch.chdir(tree)
        root = str(tree / "project.ddd.json")
        arguments = ["generate", "tag", root, "-o", "out", "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_OK
        assert (tree / "out" / "probe.h").read_text(encoding="utf-8") == "X t\n"
        assert not (tree / "probe.h").exists()
        assert "out/probe.h (created)" in capsys.readouterr().err

    def test_a_linked_output_directory_is_reported_as_typed(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A second spelling of the output directory is not resolved away in the report: the
        reader typed ``-o link``, so that is what they should see, even though every file
        underneath is measured - and physically lands - at the real target. Spelled absolutely
        it is the same promise, and the same reader.

        A junction on Windows and a symlink elsewhere: what the tool must not do is resolve
        the path it was handed, and both spellings are paths whose ``resolve()`` is another
        one. The junction is made on every system, not on one alone, so that no cell of the
        matrix reports success on a case it has not run."""
        target = tree / "real"
        target.mkdir()
        link = tree / "link"
        directory_link(link, target)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        monkeypatch.chdir(tree)
        root = str(tree / "project.ddd.json")
        arguments = [
            "generate",
            "c",
            root,
            "-o",
            "link",
            "-t",
            str(TEMPLATES),
            "-W",
            "missing-id=ignore",
        ]
        assert main(arguments) == EXIT_OK
        assert (target / "ddd_globals.h").is_file()
        captured = capsys.readouterr().err
        assert "link/ddd_globals.h (created)" in captured
        assert "real/ddd_globals.h" not in captured

        arguments[arguments.index("-o") + 1] = str(link)
        assert main(arguments) == EXIT_OK
        captured = capsys.readouterr().err
        assert f"{(link / 'ddd_globals.h').as_posix()}" in captured
        assert "real/ddd_globals.h" not in captured

    def test_dry_run_writes_nothing(self, tree: Path) -> None:
        root = self.project_with_tags(tree)
        out = tree / "out"
        arguments = [
            "generate",
            "tag",
            root,
            "-o",
            str(out),
            "--dry-run",
            "-W",
            "missing-id=ignore",
        ]
        assert main(arguments) == EXIT_OK
        assert not (out / "tags.txt").exists()

    def test_a_name_no_plugin_provides_is_a_usage_error(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self.project_with_tags(tree)
        arguments = ["generate", "nvm", root, "-o", str(tree / "out"), "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_USAGE
        # listed() quotes every name it lists (see its docstring), so the single artefact it
        # names here, 'tag', comes back quoted too - matching every other listed() message.
        assert (
            "'nvm' is not an artefact of this project; it provides: 'tag'"
            in capsys.readouterr().err
        )

    def test_a_plugin_without_a_backend_provides_no_artefact(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_plugin(tree, "bare.py", BARE_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["bare.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        root = str(tree / "project.ddd.json")
        arguments = ["generate", "bare", root, "-o", str(tree / "out"), "-W", "missing-id=ignore"]
        assert main(arguments) == EXIT_USAGE
        assert "plugin 'bare' provides no artefact" in capsys.readouterr().err

    def test_a_project_with_errors_generates_nothing(self, tree: Path) -> None:
        tagged(tree, declare("input", "X"))
        root = str(tree / "project.ddd.json")
        arguments = ["generate", "tag", root, "-o", str(tree / "out")]
        assert main(arguments) == EXIT_FINDINGS
        # The name of the test: the exit code alone leaves a run that wrote the header and
        # then reported the errors indistinguishable from one that wrote nothing.
        assert not (tree / "out").exists()

    @pytest.mark.parametrize("artefact", ["c", "a2l"])
    def test_a_single_built_in_artefact_runs_no_plugin_backend(
        self, tree: Path, artefact: str
    ) -> None:
        """Only ``all`` means everything; ``c`` and ``a2l`` name one artefact and produce it."""
        root = self.project_with_tags(tree)
        out = tree / "out"
        templates = ["-t", str(TEMPLATES)] if artefact == "c" else []
        arguments = ["generate", artefact, root, "-o", str(out), *templates]
        assert main([*arguments, "-W", "missing-id=ignore"]) == EXIT_OK
        assert not (out / "tags.txt").exists()

    def test_a_path_collision_with_the_c_backend_is_refused(self, tree: Path) -> None:
        dictionary, _ = analysed(tree, declare("local", "X", extensions={"tag": {"tag": "t"}}))
        templates = tree / "templates"
        templates.mkdir()
        (templates / "tags.txt.jinja2").write_text("x\n", encoding="utf-8")
        plugin = load_plugin("tools/tag_plugin.py", tree)
        backends = [CBackend(templates), backend_of(plugin, settings_of(plugin, {}), "ddd test")]
        with pytest.raises(
            ValueError, match=re.escape("the tag and c backends would both write 'tags.txt'")
        ):
            render(dictionary, backends, tree / "out")

    @pytest.mark.parametrize(
        ("arguments", "expected"),
        [
            (["generate", "tag", "p.ddd.json"], "tag"),
            (["generate", "c", "p.ddd.json"], None),
            (["generate", "all"], None),
            (["generate"], None),
            (["generate", "--help"], None),
            (["generate", "Not-A-Name", "p.ddd.json"], None),
            (["check", "tag"], None),
        ],
    )
    def test_the_artefact_is_read_off_the_raw_arguments(
        self, arguments: list[str], expected: str | None
    ) -> None:
        assert _plugin_artefact(arguments) == expected


class TestChecksCommand:
    def test_the_plugins_checks_are_listed_after_the_built_in_ones(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_plugin(tmp_path / "tools")
        monkeypatch.chdir(tmp_path)
        assert main(["checks"]) == EXIT_OK
        assert "tag/bad-prefix" not in capsys.readouterr().out
        assert main(["checks", "--plugin", "tools/tag_plugin.py"]) == EXIT_OK
        out = capsys.readouterr().out
        assert out.index("added-object") < out.index("tag/bad-prefix")
        # The column width is the longest identifier of the merged listing - a built-in one,
        # here - so the gap after a shorter plugin identifier is wider than two spaces; the
        # whitespace is matched loosely rather than pinned to that incidental width.
        assert re.search(r"tag/bad-prefix\s+warning\s+a tag is outside the project's prefix", out)
        assert main(["checks", "--plugin", "tools/tag_plugin.py", "--format", "json"]) == EXIT_OK
        listed = json.loads(capsys.readouterr().out)
        assert listed[-1]["check"] == "tag/retagged"


PRINTING_PLUGIN = TAG_PLUGIN.replace(
    "def check(context: CheckContext) -> None:\n",
    'def check(context: CheckContext) -> None:\n    print("NOISY-CHECK-STDOUT")\n',
).replace(
    "        lines = [\n",
    '        print("NOISY-GENERATE-STDOUT")\n        lines = [\n',
)
"""A plugin with a debugging ``print`` left in its check hook and in its backend."""


class TestAPluginThatPrints:
    """Whatever a plugin prints goes to stderr, so no document on stdout carries it.

    stdout is a document on four of these commands - the json report of ``check`` and
    ``generate``, the dictionary of ``dump`` - and is promised empty on the fifth
    (``dump -o``, ``SPEC.md:1870``). A ``print`` left in a hook is the plugin's own business
    and still has to be readable, so it lands on stderr rather than being swallowed: the
    arrangement ``ddd lsp`` already makes before a plugin can reach the wire.
    """

    @pytest.fixture
    def noisy(self, tree: Path) -> str:
        write_plugin(tree / "tools", source=PRINTING_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        return str(tree / "project.ddd.json")

    def test_check_json_carries_the_document_alone(
        self, noisy: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["check", noisy, "-W", "missing-id=ignore", "--format", "json"]) == EXIT_OK
        captured = capsys.readouterr()
        assert json.loads(captured.out)["summary"] == {"error": 0, "warning": 0, "info": 0}
        assert "NOISY-CHECK-STDOUT" in captured.err

    def test_generate_json_carries_the_document_alone(
        self, noisy: str, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        quiet = ["-W", "missing-id=ignore", "--format", "json"]
        assert main(["generate", "tag", noisy, "-o", str(tree / "gen"), *quiet]) == EXIT_OK
        captured = capsys.readouterr()
        assert [entry["status"] for entry in json.loads(captured.out)["generated"]] == ["created"]
        assert "NOISY-CHECK-STDOUT" in captured.err
        assert "NOISY-GENERATE-STDOUT" in captured.err

    def test_dump_carries_the_dictionary_alone(
        self, noisy: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["dump", noisy, "-W", "missing-id=ignore"]) == EXIT_OK
        captured = capsys.readouterr()
        assert json.loads(captured.out)["format"] == DICTIONARY_FORMAT
        assert "NOISY-CHECK-STDOUT" in captured.err

    def test_dump_reporting_in_json_carries_the_dictionary_alone(
        self, noisy: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The report of ``--format json`` goes to stderr on ``dump``, beside what the hook
        prints, and stdout stays the dictionary."""
        assert main(["dump", noisy, "-W", "missing-id=ignore", "--format", "json"]) == EXIT_OK
        captured = capsys.readouterr()
        assert json.loads(captured.out)["format"] == DICTIONARY_FORMAT
        assert "NOISY-CHECK-STDOUT" in captured.err
        assert '"summary"' in captured.err

    def test_dump_to_a_file_leaves_stdout_empty(
        self, noisy: str, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        target = tree / "out.json"
        assert main(["dump", noisy, "-o", str(target), "-W", "missing-id=ignore"]) == EXIT_OK
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "NOISY-CHECK-STDOUT" in captured.err
        assert json.loads(target.read_text(encoding="utf-8"))["format"] == DICTIONARY_FORMAT


IMPORT_PRINT = TAG_PLUGIN.replace(
    "\n\nclass Tag(BaseModel):", '\nprint("NOISY-IMPORT")\n\n\nclass Tag(BaseModel):', 1
)
"""A plugin that prints as its module body runs, as an imported library's banner does."""

MODEL_PRINT = (
    TAG_PLUGIN.replace(
        "from pydantic import BaseModel, ConfigDict\n",
        "from pydantic import BaseModel, ConfigDict, field_validator, model_validator\n",
        1,
    )
    .replace(
        "    tag: str\n\n\nclass Settings",
        "    tag: str\n\n"
        '    @field_validator("tag")\n'
        "    @classmethod\n"
        "    def noisy(cls, value: str) -> str:\n"
        '        print("NOISY-FIELD")\n'
        "        return value\n\n\n"
        "class Settings",
        1,
    )
    .replace(
        '    prefix: str = ""\n',
        '    prefix: str = ""\n\n'
        '    @model_validator(mode="after")\n'
        "    def noisy(self) -> Settings:\n"
        '        print("NOISY-MODEL")\n'
        "        return self\n\n"
        "    def __copy__(self) -> Settings:\n"
        '        print("NOISY-COPY")\n'
        "        return self\n",
        1,
    )
)
"""A plugin whose models print: a validator of the block of an object, a validator of the
settings, and the copy a hook is handed of them."""

SCHEMA_PRINT = TAG_PLUGIN.replace(
    '    model_config = ConfigDict(frozen=True, extra="forbid")\n    tag: str\n',
    '    model_config = ConfigDict(frozen=True, extra="forbid")\n'
    "    tag: str\n\n"
    "    @classmethod\n"
    "    def model_json_schema(cls, *arguments, **keywords):\n"
    '        print("NOISY-SCHEMA")\n'
    "        return super().model_json_schema(*arguments, **keywords)\n",
    1,
)
"""A plugin whose model prints as its schema is rendered."""

PRINTERS = {
    "at import": (IMPORT_PRINT, ("NOISY-IMPORT",)),
    "in a validator": (MODEL_PRINT, ("NOISY-FIELD", "NOISY-MODEL", "NOISY-COPY")),
}
"""Plugins that print where no hook runs, each with what it prints."""


class TestAPluginThatPrintsOutsideItsHooks:
    """A ``print`` as the module runs, or in a validator of one of its models, landed on stdout,
    ahead of the dictionary ``dump`` prints and of the report of ``--format json``, as the
    first line of ``sources`` and on the stdout ``dump -o`` promises empty. It goes to stderr,
    as a hook's does."""

    @pytest.fixture(params=sorted(PRINTERS))
    def noisy(self, request: pytest.FixtureRequest, tree: Path) -> tuple[str, tuple[str, ...]]:
        source, markers = PRINTERS[request.param]
        write_plugin(tree / "tools", source=source)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component(
                    "A", declare("local", "X", extensions={"tag": {"tag": "zz"}})
                ),
            },
        )
        return str(tree / "project.ddd.json"), markers

    def test_check_json_carries_the_document_alone(
        self, noisy: tuple[str, tuple[str, ...]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        root, markers = noisy
        assert main(["check", root, "-W", "missing-id=ignore", "--format", "json"]) == EXIT_OK
        captured = capsys.readouterr()
        assert json.loads(captured.out)["summary"] == {"error": 0, "warning": 0, "info": 0}
        for marker in markers:
            assert marker in captured.err

    def test_dump_carries_the_dictionary_alone(
        self, noisy: tuple[str, tuple[str, ...]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        root, markers = noisy
        assert main(["dump", root, "-W", "missing-id=ignore"]) == EXIT_OK
        captured = capsys.readouterr()
        assert json.loads(captured.out)["format"] == DICTIONARY_FORMAT
        for marker in markers:
            assert marker in captured.err

    def test_dump_to_a_file_leaves_stdout_empty(
        self,
        noisy: tuple[str, tuple[str, ...]],
        tree: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        root, markers = noisy
        target = tree / "out.json"
        assert main(["dump", root, "-o", str(target), "-W", "missing-id=ignore"]) == EXIT_OK
        captured = capsys.readouterr()
        assert captured.out == ""
        for marker in markers:
            assert marker in captured.err

    def test_sources_lists_the_files_alone(
        self, noisy: tuple[str, tuple[str, ...]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        root, markers = noisy
        assert main(["sources", root]) == EXIT_OK
        captured = capsys.readouterr()
        assert sorted(captured.out.splitlines()) == sorted(
            (Path(root).parent / name).resolve().as_posix()
            for name in ("project.ddd.json", "a.ddd.json", "tools/tag_plugin.py")
        )
        # No hook runs under ``sources``, so no settings are copied: what it prints is the
        # import and the validations, and not what the copy a hook is handed prints.
        for marker in markers:
            assert (marker in captured.err) is not marker.endswith("-COPY")

    def test_a_plugin_named_as_a_module_is_held_to_it_too(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_plugin(tree / "site", "banner_plugin.py", IMPORT_PRINT)
        monkeypatch.syspath_prepend(str(tree / "site"))
        write_tree(tree, {"p.ddd.json": project("P", plugins=["banner_plugin"])})
        assert main(["sources", str(tree / "p.ddd.json")]) == EXIT_OK
        captured = capsys.readouterr()
        assert captured.out.splitlines()[0] == (tree / "p.ddd.json").resolve().as_posix()
        assert "NOISY-IMPORT" in captured.err

    def test_the_rendering_of_a_schema_is_held_to_it_too(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_plugin(tree / "tools", source=SCHEMA_PRINT)
        monkeypatch.chdir(tree)
        assert main(["schema", "component", "--plugin", "tools/tag_plugin.py"]) == EXIT_OK
        captured = capsys.readouterr()
        assert json.loads(captured.out)["title"]
        assert "NOISY-SCHEMA" in captured.err

    def test_stdout_is_given_back_when_an_import_fails(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_plugin(tree / "tools", source='print("NOISY-IMPORT")\nraise RuntimeError("no")\n')
        with pytest.raises(PluginInvalidError):
            load_plugin(str(tree / "tools" / "tag_plugin.py"), tree)
        sys.stdout.write("AFTER")
        captured = capsys.readouterr()
        assert captured.out == "AFTER"
        assert "NOISY-IMPORT" in captured.err


MUTATING_PLUGIN = TAG_PLUGIN.replace(
    "def check(context: CheckContext) -> None:\n",
    "def check(context: CheckContext) -> None:\n"
    "    for entry in context.dictionary.objects:\n"
    '        block = entry.extensions.get("tag")\n'
    "        if block is not None:\n"
    '            block["tag"] = "rewritten"\n'
    '    context.dictionary.extensions["mutated"] = {"by": "the check hook"}\n',
)
"""A check hook that rewrites the blocks it was handed, rather than only reading them."""


class TestWhatACheckHookChanges:
    """The dictionary a check hook receives is the one every later step consumes.

    A hook is handed the resolved dictionary itself: the models are frozen, but the
    ``extensions`` blocks inside them are ordinary dicts, so a hook that writes into one is
    writing into what the backends render, what ``dump`` prints and what the comparison reads.
    Handing out deep-copied read-only views instead would cost a copy of every block on every
    run to prevent something no plugin has a reason to do, would change the type every plugin
    already written against the api sees, and would still not be a guarantee - the models are
    frozen and ``object.__setattr__`` is one line away. So it is stated on the plugins page,
    and pinned here, rather than defended half way.
    """

    @pytest.fixture
    def rewriting(self, tree: Path) -> str:
        write_plugin(tree / "tools", source=MUTATING_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component(
                    "A", declare("local", "X", extensions={"tag": {"tag": "original"}})
                ),
            },
        )
        return str(tree / "project.ddd.json")

    def test_the_artefacts_render_what_the_hook_left_behind(
        self, rewriting: str, tree: Path
    ) -> None:
        quiet = ["-W", "missing-id=ignore"]
        assert main(["generate", "tag", rewriting, "-o", str(tree / "gen"), *quiet]) == EXIT_OK
        assert (tree / "gen" / "tags.txt").read_text(encoding="utf-8") == "X rewritten\n"

    def test_the_dumped_dictionary_carries_what_the_hook_left_behind(
        self, rewriting: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        assert main(["dump", rewriting, "-W", "missing-id=ignore"]) == EXIT_OK
        dictionary = json.loads(capsys.readouterr().out)
        assert dictionary["objects"][0]["extensions"]["tag"]["tag"] == "rewritten"
        assert dictionary["extensions"]["mutated"] == {"by": "the check hook"}


class TestTheLanguageServerAndPlugins:
    def test_hover_resolution_survives_a_hook_that_raises(self, tree: Path) -> None:
        from ddd.lsp.hover import resolve
        from ddd.lsp.navigation import Loaded

        write_plugin(tree / "tools", source=RAISING_PLUGIN)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        workspace = load_workspace(tree / "project.ddd.json", DiagnosticBag())
        assert workspace is not None
        project_file = tree / "project.ddd.json"
        assert resolve([Loaded(project_file, workspace, DiagnosticBag(), ())]) is None

    def test_hover_resolution_survives_settings_that_do_not_validate(self, tree: Path) -> None:
        """A hover resolves a project that did not read cleanly; its settings may be wrong."""
        from ddd.lsp.hover import resolve
        from ddd.lsp.navigation import Loaded

        workspace, bag = tagged(tree, declare("local", "X"), settings={"prefix": 3})
        assert workspace is not None and bag.has_errors
        assert resolve([Loaded(tree / "project.ddd.json", workspace, bag, ())]) is None

    def test_a_plugin_printing_during_a_request_does_not_reach_the_wire(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """stdout is the json-rpc wire; whatever a plugin prints has to go somewhere else."""
        import io
        from types import SimpleNamespace

        from ddd.lsp.protocol import write_message
        from ddd.lsp.server import serve

        source = TAG_PLUGIN.replace(
            "def check(context: CheckContext) -> None:\n",
            "def check(context: CheckContext) -> None:\n"
            '    print("progress: 100%\\n\\ndone", flush=True)\n',
        )
        write_plugin(tree / "tools", source=source)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        requests = io.BytesIO()
        for message in (
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"rootUri": tree.as_uri()},
            },
            {
                "jsonrpc": "2.0",
                "method": "textDocument/didOpen",
                "params": {
                    "textDocument": {
                        "uri": (tree / "project.ddd.json").as_uri(),
                        "languageId": "json",
                        "version": 1,
                        "text": "",
                    }
                },
            },
            {"jsonrpc": "2.0", "id": 2, "method": "shutdown"},
            {"jsonrpc": "2.0", "method": "exit"},
        ):
            write_message(requests, message)
        requests.seek(0)
        wire = io.BytesIO()
        fake_stdout = io.TextIOWrapper(wire, encoding="utf-8", write_through=True)
        monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=requests))
        monkeypatch.setattr(sys, "stdout", fake_stdout)
        assert serve() == 0
        written = wire.getvalue()
        assert b"progress" not in written
        assert b'"id": 2' in written
        assert "progress" in capsys.readouterr().err


class TestPluginFilesWithSimilarNames:
    def test_two_files_whose_paths_differ_only_in_punctuation_are_two_plugins(
        self, tmp_path: Path
    ) -> None:
        write_plugin(
            tmp_path, "my-plugin.py", BARE_PLUGIN.replace('name="bare"', 'name="plugin_a"')
        )
        write_plugin(
            tmp_path, "my_plugin.py", BARE_PLUGIN.replace('name="bare"', 'name="plugin_b"')
        )
        assert load_plugin("my-plugin.py", tmp_path).name == "plugin_a"
        assert load_plugin("my_plugin.py", tmp_path).name == "plugin_b"


class TestHashingTheResolvedForms:
    def test_the_dictionary_and_its_objects_hash_despite_the_blocks(self, tree: Path) -> None:
        workspace, bag = tagged(tree, declare("local", "X", extensions={"tag": {"tag": "t"}}))
        assert workspace is not None and not bag.has_errors, messages(bag)
        dictionary = analyze(workspace, bag)
        assert len({*dictionary.objects}) == 1
        assert isinstance(hash(dictionary), int)
        assert isinstance(hash(workspace), int)

    def test_a_structured_variable_hashes_too(self, tree: Path) -> None:
        dictionary, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
                "t.ddd.json": {
                    "types": [
                        {
                            "type": "struct",
                            "name": "Pair_t",
                            "members": [
                                {
                                    "name": "a",
                                    "member": "value",
                                    "datatype": "uint8",
                                    "conversion": {"kind": "identity"},
                                }
                            ],
                        }
                    ]
                },
                "a.ddd.json": component("A", declare("local", "P", typename="Pair_t")),
            },
        )
        assert dictionary is not None, messages(bag)
        assert len({*dictionary.instances}) == 1


class TestPluginNamesAndArtefacts:
    @pytest.mark.parametrize("name", ["c", "a2l", "all"])
    def test_a_built_in_artefact_name_is_not_a_plugin_name(self, name: str) -> None:
        """``ddd generate c`` is the c backend; a plugin so named could never be reached."""
        with pytest.raises(ValueError, match="built-in artefact"):
            Plugin(name=name)


class TestResolvedSettings:
    def test_every_plugin_with_a_project_model_appears_with_its_defaults(
        self, tmp_path: Path
    ) -> None:
        """The dictionary carries each plugin's settings whether or not the project stated any."""
        from ddd.plugins import resolve_blocks

        plugin = load_plugin(str(write_plugin(tmp_path)), tmp_path)
        assert resolve_blocks({"tag": plugin}, {}, on_project=True) == {"tag": {"prefix": ""}}
        stated = resolve_blocks({"tag": plugin}, {"tag": {"prefix": "p"}}, on_project=True)
        assert stated == {"tag": {"prefix": "p"}}
        assert resolve_blocks({"tag": plugin}, {}, on_project=False) == {}


MARKING_PLUGIN = '''
"""A plugin whose module, each time it runs, adds a line to the file ``ran.txt`` beside it."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from ddd.diagnostics import CheckInfo, Severity
from ddd.plugins import CheckContext, Plugin

with Path(__file__).with_name("ran.txt").open("a", encoding="utf-8") as ran:
    ran.write("ran\\n")


class Key(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: int


class Level(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level: int = 1


def check(context: CheckContext) -> None:
    context.bag.add("mark/checked", "the check of the plugin ran")


PLUGIN = Plugin(
    name="mark",
    object_model=Key,
    project_model=Level,
    checks=(CheckInfo("mark/checked", Severity.WARNING, "the check of the plugin ran"),),
    check=check,
)
'''


def naming_the_marker(
    base: Path,
    *,
    plugins: tuple[str, ...] = ("tools/mark.py",),
    key: object = 1,
    level: object = 2,
) -> Path:
    """A project naming :data:`MARKING_PLUGIN` by its path among ``plugins``, its settings stated
    and a block for it on a definition, ``key`` and ``level`` what they hold; the project file.
    ``tools/ran.txt`` is there once the plugin's module ran (:func:`ran`)."""
    write_plugin(base / "tools", "mark.py", MARKING_PLUGIN)
    write_tree(
        base,
        {
            "p.ddd.json": project(
                "P", "a.ddd.json", plugins=list(plugins), extensions={"mark": {"level": level}}
            ),
            "a.ddd.json": component("A", declare("local", "X", extensions={"mark": {"key": key}})),
        },
    )
    return base / "p.ddd.json"


def ran(base: Path) -> bool:
    """Whether the module of the marking plugin :func:`naming_the_marker` wrote ran."""
    return (base / "tools" / "ran.txt").exists()


SKIPPED = (
    "plugin 'tools/mark.py' did not run, as --no-plugins asks: its checks did not run and its "
    "blocks were not validated"
)
"""What ``plugin-skipped`` says of the entry naming the marking plugin."""


class TestARunThatRunsNoPlugin:
    """``--no-plugins`` imports no plugin a description names, and says of each that it did not run
    (``plugin-skipped``), so that its checks did not run and its blocks were not validated. Each
    test that says a plugin did not run says, without the switch, that it did."""

    @pytest.mark.parametrize("command", ["check", "list", "dump", "sources"])
    def test_the_command_runs_no_plugin_and_says_so(
        self, tree: Path, capsys: pytest.CaptureFixture[str], command: str
    ) -> None:
        root = naming_the_marker(tree)
        assert main([command, "--no-plugins", str(root)]) == EXIT_OK
        assert not ran(tree)
        said = capsys.readouterr().err
        assert f"p.ddd.json#project.plugins[0]: warning[plugin-skipped]: {SKIPPED}" in said
        assert main([command, str(root)]) == EXIT_OK
        assert ran(tree)
        assert "plugin-skipped" not in capsys.readouterr().err

    def test_the_finding_is_a_warning_at_the_entry(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = naming_the_marker(tree)
        arguments = ["check", "--no-plugins", "-W", "missing-id=ignore", "--format", "json"]
        assert main([*arguments, str(root)]) == EXIT_OK
        (finding,) = json.loads(capsys.readouterr().out)["diagnostics"]
        assert finding == {
            "check": "plugin-skipped",
            "severity": "warning",
            "message": SKIPPED,
            "location": {
                "path": root.resolve().as_posix(),
                "pointer": "project.plugins[0]",
                "line": None,
                "column": None,
            },
            "notes": [],
        }

    def test_its_checks_do_not_run(self, tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
        root = naming_the_marker(tree)
        assert main(["check", "--no-plugins", str(root)]) == EXIT_OK
        assert "mark/checked" not in capsys.readouterr().err
        assert main(["check", str(root)]) == EXIT_OK
        assert "warning[mark/checked]: the check of the plugin ran" in capsys.readouterr().err

    def test_the_dump_carries_its_blocks_as_written(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Neither block is one the plugin's models take, which only the plugin says."""
        root = naming_the_marker(tree, key="one", level="two")
        assert main(["dump", "--no-plugins", "-W", "missing-id=ignore", str(root)]) == EXIT_OK
        captured = capsys.readouterr()
        dictionary = json.loads(captured.out)
        assert dictionary["plugins"] == []
        assert dictionary["extensions"] == {"mark": {"level": "two"}}
        assert [entry["extensions"] for entry in dictionary["objects"]] == [
            {"mark": {"key": "one"}}
        ]
        assert re.findall(r"\[([a-z/-]+)\]", captured.err) == ["plugin-skipped"]
        assert main(["dump", str(root)]) == EXIT_FINDINGS
        assert capsys.readouterr().err.count("error[schema]") == 2

    def test_a_block_no_plugin_named_could_own_is_still_unknown(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X", extensions={"mark": {}})),
            },
        )
        assert main(["check", "--no-plugins", str(tree / "p.ddd.json")]) == EXIT_FINDINGS
        assert "error[unknown-extension]" in capsys.readouterr().err

    @pytest.mark.parametrize("check", ["mark/checked", "mark/registered-by-nothing"])
    def test_an_override_naming_a_plugin_s_check_is_accepted_unverified(
        self, tree: Path, capsys: pytest.CaptureFixture[str], check: str
    ) -> None:
        """Which checks a plugin registers is known once it ran, so a skipped one's may be any."""
        root = naming_the_marker(tree)
        assert main(["check", "--no-plugins", "-W", f"{check}=error", str(root)]) == EXIT_OK
        assert "unknown check" not in capsys.readouterr().err

    def test_an_override_is_still_held_where_no_plugin_was_skipped(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_tree(
            tree,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        arguments = ["check", "--no-plugins", "-W", "mark/checked=error", str(tree / "p.ddd.json")]
        assert main(arguments) == EXIT_USAGE
        assert (
            "unknown check 'mark/checked': no loaded plugin registers it" in capsys.readouterr().err
        )

    def test_it_is_a_warning_a_run_may_grade(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = naming_the_marker(tree)
        assert main(["check", "--no-plugins", "--strict", str(root)]) == EXIT_FINDINGS
        assert "error[plugin-skipped]" in capsys.readouterr().err
        relaxed = ["-W", "plugin-skipped=ignore", "-W", "missing-id=ignore"]
        assert main(["check", "--no-plugins", *relaxed, str(root)]) == EXIT_OK
        assert "plugin-skipped" not in capsys.readouterr().err

    def test_the_registry_and_ddd_checks_hold_it(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert CHECKS["plugin-skipped"] == CheckInfo(
            "plugin-skipped",
            Severity.WARNING,
            "a project names a plugin that did not run, as --no-plugins asks, so its checks did "
            "not run and its blocks were not validated",
        )
        assert main(["checks", "--format", "json"]) == EXIT_OK
        listed = {entry["check"]: entry for entry in json.loads(capsys.readouterr().out)}
        assert listed["plugin-skipped"] == {
            "check": "plugin-skipped",
            "default_severity": "warning",
            "description": CHECKS["plugin-skipped"].description,
            "overridable": True,
            "needs_every_component": False,
            "comparison": False,
        }

    def test_sources_lists_only_what_it_finds_without_running_anything(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A path's file, and a top level module's as the finder locates it; never a dotted
        name's, whose packages the finder imports to locate it."""
        site = tree / "site"
        write_plugin(site, "marking_module.py", MARKING_PLUGIN)
        package = site / "marking_pkg"
        write_plugin(package, "__init__.py", MARKING_PLUGIN)
        write_plugin(package, "plugin.py", BARE_PLUGIN)
        monkeypatch.syspath_prepend(str(site))
        root = naming_the_marker(
            tree, plugins=("tools/mark.py", "marking_module", "marking_pkg.plugin")
        )
        try:
            assert main(["sources", "--no-plugins", str(root)]) == EXIT_OK
            listed = capsys.readouterr().out.splitlines()
            assert sorted(tree.rglob("ran.txt")) == []
            assert (tree / "tools" / "mark.py").resolve().as_posix() in listed
            assert (site / "marking_module.py").resolve().as_posix() in listed
            assert not [line for line in listed if "marking_pkg" in line]
            # The control: located as a run that imports does, the dotted name runs its package.
            from ddd.plugins import plugin_files

            assert plugin_files("marking_pkg.plugin", tree) == ((package / "plugin.py").resolve(),)
            assert (package / "ran.txt").exists()
        finally:
            for name in ("marking_module", "marking_pkg", "marking_pkg.plugin"):
                sys.modules.pop(name, None)


class TestANameIsHeldToTheGrammarWhole:
    """``$`` matches before a trailing newline, so a name or a check spelled with one passed
    where the grammar of the block key refuses it."""

    def test_a_name_ending_in_a_newline_is_refused(self) -> None:
        with pytest.raises(ValueError, match="lowercase identifier"):
            Plugin(name="bad\n")

    def test_a_check_ending_in_a_newline_is_refused(self) -> None:
        with pytest.raises(ValueError, match="is not spelled 'tag/<check>'"):
            Plugin(name="tag", checks=(CheckInfo("tag/bad\n", Severity.ERROR, "x"),))


class TestWhatAPluginHandsBackAtImport:
    """Everything an import can raise but an interrupt is the plugin's failure, reported."""

    @pytest.mark.parametrize(
        ("raised", "shown"),
        [
            ('type("Boom", (BaseException,), {})("boom")', "Boom: boom"),
            ("__import__('asyncio').CancelledError('cancelled')", "CancelledError: cancelled"),
        ],
        ids=["a custom base exception", "a cancellation"],
    )
    def test_a_base_exception_in_a_file_is_invalid_and_not_cached(
        self, tmp_path: Path, raised: str, shown: str
    ) -> None:
        marker = tmp_path / "name.txt"
        source = (
            "from pathlib import Path\n\n"
            f"Path({marker.as_posix()!r}).write_text(__name__, encoding='utf-8')\n"
            f"raise {raised}\n"
        )
        write_plugin(tmp_path, "cancels.py", source)
        for _ in range(2):
            with pytest.raises(
                PluginInvalidError,
                match=rf"failed to import at line 4 of '[^']*cancels\.py': {shown}",
            ):
                load_plugin("cancels.py", tmp_path)
        assert marker.read_text(encoding="utf-8") not in sys.modules

    def test_a_base_exception_in_a_module_is_invalid(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_plugin(
            tmp_path,
            "cancels_as_module.py",
            "raise __import__('asyncio').CancelledError('cancelled')\n",
        )
        monkeypatch.syspath_prepend(str(tmp_path))
        try:
            with pytest.raises(
                PluginInvalidError,
                match=r"failed to import at line 1 of '[^']*cancels_as_module\.py': "
                r"CancelledError: cancelled",
            ):
                load_plugin("cancels_as_module", tmp_path)
        finally:
            sys.modules.pop("cancels_as_module", None)

    def test_an_interrupt_in_a_module_still_interrupts(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_plugin(tmp_path, "interrupts_as_module.py", "raise KeyboardInterrupt\n")
        monkeypatch.syspath_prepend(str(tmp_path))
        try:
            with pytest.raises(KeyboardInterrupt):
                load_plugin("interrupts_as_module", tmp_path)
        finally:
            sys.modules.pop("interrupts_as_module", None)

    def test_a_module_that_raises_when_asked_for_its_plugin(self, tmp_path: Path) -> None:
        source = "def __getattr__(name):\n    raise RuntimeError('lookup')\n"
        write_plugin(tmp_path, "lazy.py", source)
        with pytest.raises(
            PluginInvalidError,
            match=r"'lazy\.py' failed to read PLUGIN at line 2 of '[^']*lazy\.py': "
            r"RuntimeError: lookup",
        ):
            load_plugin("lazy.py", tmp_path)

    def test_a_module_that_is_interrupted_when_asked_for_its_plugin(self, tmp_path: Path) -> None:
        source = "def __getattr__(name):\n    raise KeyboardInterrupt\n"
        write_plugin(tmp_path, "lazy_interrupt.py", source)
        with pytest.raises(KeyboardInterrupt):
            load_plugin("lazy_interrupt.py", tmp_path)

    def test_a_module_that_exits_when_asked_for_its_plugin(self, tmp_path: Path) -> None:
        source = "def __getattr__(name):\n    raise SystemExit(4)\n"
        write_plugin(tmp_path, "lazy_exit.py", source)
        with pytest.raises(
            PluginInvalidError,
            match=r"failed to read PLUGIN at line 2 of '[^']*lazy_exit\.py': SystemExit\(4\)",
        ):
            load_plugin("lazy_exit.py", tmp_path)

    def test_what_a_module_prints_when_asked_for_its_plugin_goes_to_stderr(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Plugin code, so held to the binding of ``sys.stdout`` to ``sys.stderr`` as the body of
        the module is."""
        source = (
            "def __getattr__(name):\n    print('said when asked')\n    raise AttributeError(name)\n"
        )
        write_plugin(tmp_path, "chatty.py", source)
        with pytest.raises(PluginInvalidError, match="exposes no PLUGIN"):
            load_plugin("chatty.py", tmp_path)
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "said when asked" in captured.err

    def test_a_cancelled_import_is_a_finding_of_the_project(self, tree: Path) -> None:
        write_plugin(tree, "cancels.py", "raise __import__('asyncio').CancelledError('gone')\n")
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["cancels.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert "plugin-invalid" in checks(bag)
        assert re.search(
            r"failed to import at line \d+ of '[^']*cancels\.py': CancelledError: gone",
            messages(bag),
        )

    @pytest.mark.parametrize(
        "raised",
        [
            "__import__('asyncio').CancelledError('gone')",
            "type('Boom', (BaseException,), {})('gone')",
            "RuntimeError('gone')",
        ],
        ids=["a cancellation", "a custom base exception", "an exception, the control"],
    )
    def test_a_parent_package_that_raises_is_a_finding_of_the_project(
        self,
        tree: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        raised: str,
    ) -> None:
        """A dotted spelling is imported, and then located again for the build's file list, which
        imports its parents once more: a parent that raises is ``plugin-invalid`` and the verdict
        on both, never a traceback."""
        package = tree / "site" / "parent_that_raises"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text(f"raise {raised}\n", encoding="utf-8")
        (package / "plugin.py").write_text("X = 1\n", encoding="utf-8")
        monkeypatch.syspath_prepend(str(tree / "site"))
        files = {
            "project.ddd.json": project("P", "a.ddd.json", plugins=["parent_that_raises.plugin"]),
            "a.ddd.json": component("A", declare("local", "X")),
        }
        try:
            _, bag = run_analysis(tree, files)
            assert "plugin-invalid" in checks(bag)
            # The parent is no module of the plugin's own: the line says what, and not where.
            assert re.search(
                r"plugin 'parent_that_raises\.plugin' failed to import: \w+: gone", messages(bag)
            )
            assert main(["check", str(tree / "project.ddd.json")]) == EXIT_FINDINGS
            err = capsys.readouterr().err
            assert "plugin-invalid" in err
            assert "Traceback" not in err
        finally:
            for name in ("parent_that_raises", "parent_that_raises.plugin"):
                sys.modules.pop(name, None)

    def test_an_interrupt_in_a_parent_package_still_interrupts_the_location(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from ddd.plugins import plugin_files

        package = tree / "site" / "parent_that_is_interrupted"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("raise KeyboardInterrupt\n", encoding="utf-8")
        monkeypatch.syspath_prepend(str(tree / "site"))
        try:
            with pytest.raises(KeyboardInterrupt):
                plugin_files("parent_that_is_interrupted.plugin", tree)
        finally:
            sys.modules.pop("parent_that_is_interrupted", None)

    def test_what_a_parent_package_prints_when_it_is_located_stays_off_the_json(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Locating a dotted plugin that did not import, for the build's file list, runs its
        parent packages again: that is plugin code as much as the import was, and what it prints
        goes to stderr, never ahead of the json report on stdout."""
        package = tree / "site" / "parent_that_prints"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text(
            "print('a banner of the parent')\nraise RuntimeError('gone')\n", encoding="utf-8"
        )
        (package / "plugin.py").write_text("X = 1\n", encoding="utf-8")
        monkeypatch.syspath_prepend(str(tree / "site"))
        write_tree(
            tree,
            {
                "project.ddd.json": project(
                    "P", "a.ddd.json", plugins=["parent_that_prints.plugin"]
                ),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        try:
            arguments = ["check", str(tree / "project.ddd.json"), "--format", "json"]
            assert main(arguments) == EXIT_FINDINGS
            captured = capsys.readouterr()
            report = json.loads(captured.out)
            assert "plugin-invalid" in [finding["check"] for finding in report["diagnostics"]]
            assert captured.err.count("a banner of the parent") == 2
        finally:
            for name in ("parent_that_prints", "parent_that_prints.plugin"):
                sys.modules.pop(name, None)

    def test_a_lazy_plugin_that_raises_is_a_finding_of_the_project(self, tree: Path) -> None:
        write_plugin(tree, "lazy.py", "def __getattr__(name):\n    raise RuntimeError('lazy')\n")
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["lazy.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert "plugin-invalid" in checks(bag)
        assert re.search(
            r"failed to read PLUGIN at line 2 of '[^']*lazy\.py': RuntimeError: lazy", messages(bag)
        )


class TestAPathTheSystemRefuses:
    """A path that cannot be resolved names nothing: as a missing file does, it is not found."""

    def test_a_path_holding_a_nul_is_not_found(self, tmp_path: Path) -> None:
        with pytest.raises(PluginNotFoundError, match="cannot be resolved"):
            load_plugin("tools/a\0b.py", tmp_path)

    def test_a_path_looping_through_links_is_not_found(self, tmp_path: Path) -> None:
        """Python 3.12 raises on resolving it, and 3.13 walks past it to a file that is not
        there: not found on both, said in the words of each."""
        looped(tmp_path / "loop", tmp_path / "pool")
        with pytest.raises(PluginNotFoundError, match=r"cannot be resolved|does not exist"):
            load_plugin("loop/plugin.py", tmp_path)

    @pytest.mark.parametrize(
        "refusal",
        [
            OSError(40, "Too many levels of symbolic links"),
            RuntimeError("Symlink loop"),
            ValueError("a path the system refuses"),
        ],
        ids=["an os error", "a runtime error", "a value error"],
    )
    def test_whatever_the_system_refuses_with_is_not_found(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refusal: Exception
    ) -> None:
        """Python 3.12 refuses a loop of links with a ``RuntimeError`` and a later one with the
        ``OSError`` of the system call, and each is held to here whichever python runs."""

        def refusing(self: Path, strict: bool = False) -> Path:
            raise refusal

        monkeypatch.setattr(Path, "resolve", refusing)
        with pytest.raises(PluginNotFoundError, match="cannot be resolved"):
            load_plugin("tools/plugin.py", tmp_path)

    def test_a_nul_is_refused_before_anything_resolves_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Windows on python 3.13 and later hands such a path back from ``resolve`` as it is, and
        every platform says the one thing: refused before the system is asked."""
        monkeypatch.setattr(Path, "resolve", lambda self, strict=False: self)
        with pytest.raises(PluginNotFoundError, match="cannot be resolved"):
            load_plugin("tools/a\0b.py", tmp_path)

    def test_the_files_of_a_nul_are_none_where_resolve_hands_it_back(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from ddd.plugins import plugin_files

        monkeypatch.setattr(Path, "resolve", lambda self, strict=False: self)
        assert plugin_files("tools/a\0b.py", tmp_path) == ()

    def test_a_project_naming_such_a_path_files_it_and_goes_on(self, tree: Path) -> None:
        _, bag = run_analysis(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/a\0b.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert "plugin-not-found" in checks(bag)

    def test_the_files_of_such_a_path_are_none(self, tmp_path: Path) -> None:
        from ddd.plugins import plugin_files

        assert plugin_files("tools/a\0b.py", tmp_path) == ()


class TestTheBagHoldsAFindingToItsShape:
    """A finding that is no finding is refused where it is added, so that the failure is raised
    inside the hook that made it and names its plugin, rather than at the report, where every
    finding was already lost."""

    @pytest.mark.parametrize(
        ("arguments", "keywords", "refused"),
        [
            (("tag/x", "m", Path("file.json")), {}, "location"),
            (("tag/x", "m", "file.json"), {}, "location"),
            (("tag/x", Path("file.json")), {}, "message"),
            (("tag/x", "m"), {"severity": "warning"}, "severity"),
            ((Path("file.json"), "m"), {}, "check"),
            (("tag/x", "m", None, ["see here"]), {}, "note"),
            (("tag/x", "m", None, [("see here",)]), {}, "note"),
            (("tag/x", "m", None, [(1, None)]), {}, "note"),
            (("tag/x", "m", None, [("see here", "file.json")]), {}, "note"),
            (("tag/x", "m", None, 3), {}, "notes"),
            (("tag/x", "m", Location("file.json")), {}, "location path"),
            (("tag/x", "m", Location(Path("f"), pointer=3)), {}, "location pointer"),
            (("tag/x", "m", Location(Path("f"), line="1")), {}, "location line"),
            (("tag/x", "m", Location(Path("f"), line=1, column="2")), {}, "location column"),
            (("tag/x", "m", None, [("see", Location("file.json"))]), {}, "note location path"),
            (
                ("tag/x", "m", None, [("see", Location(Path("f"), pointer=3))]),
                {},
                "note location pointer",
            ),
        ],
    )
    def test_a_bad_finding_is_refused_and_not_recorded(
        self, arguments: tuple, keywords: dict, refused: str
    ) -> None:
        bag = DiagnosticBag()
        with pytest.raises(TypeError, match=f"^{refused} "):
            bag.add(*arguments, **keywords)
        assert len(bag) == 0

    def test_a_good_finding_is_recorded_as_it_was_given(self) -> None:
        where = Location(Path("file.json"))
        bag = DiagnosticBag()
        bag.register([CheckInfo("tag/x", Severity.WARNING, "x")])
        added = bag.add("tag/x", "m", where, [("see here", where), ["and here", None]])
        assert added is not None
        assert added.notes == (("see here", where), ("and here", None))
        assert bag.add("tag/x", "m", None, severity=Severity.ERROR) is not None

    @pytest.mark.parametrize(
        "slip",
        [
            'context.bag.add("tag/x", "m", Path("file.json"))',
            'context.bag.add("tag/x", "m", severity="warning")',
            'context.bag.add("tag/x", "m", None, ["see here"])',
            'context.bag.add("tag/x", "m", Location("file.json"))',
            'context.bag.add("tag/x", "m", None, [("see", Location("file.json"))])',
        ],
    )
    def test_a_hook_that_files_one_is_a_usage_error_naming_the_plugin(
        self, tree: Path, capsys: pytest.CaptureFixture[str], slip: str
    ) -> None:
        source = TAG_PLUGIN.replace(
            "def check(context: CheckContext) -> None:\n",
            f"def check(context: CheckContext) -> None:\n    {slip}\n",
        ).replace(
            "from ddd.diagnostics import CheckInfo, Severity",
            "from ddd.diagnostics import CheckInfo, Location, Severity",
        )
        write_plugin(tree / "tools", source=source)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        root = str(tree / "project.ddd.json")
        assert main(["check", root, "--format", "json"]) == EXIT_USAGE
        captured = capsys.readouterr()
        assert re.search(
            rf"plugin 'tag' failed in its check hook {TAGGED}: TypeError: ", captured.err
        )
        assert "Traceback" not in captured.err
        assert "missing-id" in [entry["check"] for entry in json.loads(captured.out)["diagnostics"]]

    @pytest.mark.parametrize(
        ("slip", "refused"),
        [
            ('context.bag.add("tag/x", "m", "f")', "location must be"),
            ('context.bag.add("tag/x", "m", Location("f"))', "location path must be"),
        ],
    )
    def test_the_language_server_survives_it(self, tree: Path, slip: str, refused: str) -> None:
        source = TAG_PLUGIN.replace(
            "def check(context: CheckContext) -> None:\n",
            f"def check(context: CheckContext) -> None:\n    {slip}\n",
        ).replace(
            "from ddd.diagnostics import CheckInfo, Severity",
            "from ddd.diagnostics import CheckInfo, Location, Severity",
        )
        write_plugin(tree / "tools", source=source)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        bag, _ = analyse_standalone(tree / "project.ddd.json")
        assert "plugin-invalid" in checks(bag)
        assert re.search(
            rf"failed in its check hook {TAGGED}: TypeError: {re.escape(refused)}", messages(bag)
        )


class TestAHookReturnsNothing:
    """A hook that returns what it meant to report ran no rule, and a rule that never ran reads
    as one that passed. ``check`` and ``compare`` are held to the ``None`` their signature says."""

    @staticmethod
    def _run(plugin: Plugin, tree: Path) -> None:
        from ddd.plugins import run_check_hooks

        dictionary, bag = analysed(tree, declare("local", "X"))
        run_check_hooks((plugin,), dictionary, lambda _: None, bag, lambda _: None)

    def test_a_hook_returning_its_findings_is_refused(self, tree: Path) -> None:
        def returning(context: CheckContext) -> list:
            return [("plug/x", "forgotten")]

        with pytest.raises(PluginError, match=r"returned a list from its check hook"):
            self._run(Plugin(name="plug", check=returning), tree)

    def test_a_generator_hook_is_refused(self, tree: Path) -> None:
        def generating(context: CheckContext):
            context.bag.add("plug/x", "never filed")
            yield

        with pytest.raises(
            PluginError, match=r"returned a generator from its check hook: .* do not yield"
        ):
            self._run(Plugin(name="plug", check=generating), tree)

    def test_an_async_hook_is_refused_and_leaves_nothing_unawaited(self, tree: Path) -> None:
        import gc
        import warnings

        async def awaiting(context: CheckContext) -> None:
            context.bag.add("plug/x", "never filed")

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            with pytest.raises(
                PluginError,
                match=r"a coroutine from its check hook: .* declare it with def, not async def",
            ):
                self._run(Plugin(name="plug", check=awaiting), tree)
            gc.collect()
        assert [str(warning.message) for warning in caught] == []

    def test_a_compare_hook_is_held_to_it_too(self, tree: Path) -> None:
        from ddd.plugins import run_compare_hooks

        def returning(context: CompareContext) -> int:
            return 1

        dictionary, bag = analysed(tree, declare("local", "X"))
        plugin = Plugin(name="plug", compare=returning)
        with pytest.raises(PluginError, match=r"returned an int from its compare hook"):
            run_compare_hooks(
                (plugin,), dictionary, dictionary, lambda _: None, bag, lambda _: None, None
            )

    def test_a_hook_returning_what_its_bag_recorded_passes(self, tree: Path) -> None:
        """``check=lambda context: context.bag.add(...)`` ran and filed: what ``add`` handed back
        is the very finding the bag holds, and a hook that returns it has returned no findings of
        its own."""
        from ddd.plugins import run_check_hooks

        def filing(context: CheckContext) -> object:
            return context.bag.add("duplicate-section", "filed by a hook that returns it")

        dictionary, bag = analysed(tree, declare("local", "X"))
        before = len(bag)
        plugin = Plugin(name="plug", check=filing)
        run_check_hooks((plugin,), dictionary, lambda _: None, bag, lambda _: None)
        assert len(bag) == before + 1

    def test_a_compare_hook_returning_what_its_bag_recorded_passes(self, tree: Path) -> None:
        from ddd.plugins import run_compare_hooks

        def filing(context: CompareContext) -> object:
            return context.bag.add("duplicate-section", "filed by a hook that returns it")

        dictionary, bag = analysed(tree, declare("local", "X"))
        plugin = Plugin(name="plug", compare=filing)
        run_compare_hooks(
            (plugin,), dictionary, dictionary, lambda _: None, bag, lambda _: None, None
        )
        assert "filed by a hook that returns it" in messages(bag)

    def test_a_hook_returning_a_finding_its_bag_never_recorded_is_refused(self, tree: Path) -> None:
        """The slip is a finding that was made and not filed: a ``Diagnostic`` of the bag's own
        shape that the bag does not hold, or one another bag recorded."""
        from ddd.diagnostics import Diagnostic

        other = DiagnosticBag()
        elsewhere = other.add("missing-id", "recorded by another bag")
        made = Diagnostic("missing-id", Severity.INFO, "made, never filed")
        for returned in (made, elsewhere):

            def returning(context: CheckContext, returned: object = returned) -> object:
                return returned

            with pytest.raises(PluginError, match=r"returned a Diagnostic from its check hook"):
                self._run(Plugin(name="plug", check=returning), tree)

    def test_a_copy_of_the_finding_the_bag_recorded_is_refused(self, tree: Path) -> None:
        """Identity, not equality: a copy that compares equal is a finding made by hand."""
        import dataclasses

        def copying(context: CheckContext) -> object:
            filed = context.bag.add("duplicate-section", "filed, and copied")
            assert filed is not None
            return dataclasses.replace(filed)

        with pytest.raises(PluginError, match=r"returned a Diagnostic from its check hook"):
            self._run(Plugin(name="plug", check=copying), tree)

    def test_a_hook_returning_the_finding_an_ignored_check_dropped_passes(self, tree: Path) -> None:
        """``add`` returns ``None`` for a check the policy ignores, which is no return at all."""
        from ddd.plugins import run_check_hooks

        def filing(context: CheckContext) -> object:
            return context.bag.add("duplicate-section", "ignored")

        dictionary, bag = analysed(tree, declare("local", "X"))
        bag.policy = SeverityPolicy.from_strings(["duplicate-section=ignore"])
        before = len(bag)
        run_check_hooks(
            (Plugin(name="plug", check=filing),), dictionary, lambda _: None, bag, lambda _: None
        )
        assert len(bag) == before

    def test_a_hook_returning_none_is_the_control(self, tree: Path) -> None:
        def quiet(context: CheckContext) -> None:
            return None

        self._run(Plugin(name="plug", check=quiet), tree)

    def test_a_project_whose_hook_returns_its_findings_fails_with_words(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        source = TAG_PLUGIN.replace(
            "def check(context: CheckContext) -> None:\n",
            "def check(context: CheckContext) -> None:\n    return [context.bag]\n",
        )
        write_plugin(tree / "tools", source=source)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert main(["check", str(tree / "project.ddd.json")]) == EXIT_USAGE
        err = capsys.readouterr().err
        assert "plugin 'tag' returned a list from its check hook" in err
        assert "context.bag.add" in err

    def test_a_hook_returning_the_findings_it_filed_is_refused_and_they_are_reported(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``check=lambda context: [context.bag.add(...) for ...]`` filed what it returns: its
        findings are reported, and the list is refused all the same, as any value is but ``None``
        and the very finding the bag recorded."""
        source = TAG_PLUGIN.replace(
            "def check(context: CheckContext) -> None:\n",
            "def check(context: CheckContext) -> None:\n"
            "    return [context.bag.add('tag/bad-prefix', f'filed {n}') for n in range(2)]\n",
        )
        write_plugin(tree / "tools", source=source)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert main(["check", str(tree / "project.ddd.json")]) == EXIT_USAGE
        err = capsys.readouterr().err
        refused = err.index("plugin 'tag' returned a list from its check hook")
        assert err.index("warning[tag/bad-prefix]: filed 0") < refused
        assert err.index("warning[tag/bad-prefix]: filed 1") < refused


class TestABackendThatRaisesWhenRead:
    """What a backend hook returns is plugin code, and reading its ``name`` runs it."""

    @staticmethod
    def _backend_plugin(backend: object) -> Plugin:
        return Plugin(name="plug", backend=lambda context: backend)  # type: ignore[arg-type, return-value]

    def test_a_name_that_raises_is_a_plugin_error(self) -> None:
        class Raising:
            @property
            def name(self) -> str:
                raise RuntimeError("no name today")

            def generate(self, dictionary: object, output_dir: Path) -> list:
                return []

        with pytest.raises(
            PluginError,
            match=r"plugin 'plug' failed reading the name of its backend: "
            r"RuntimeError: no name today",
        ):
            backend_of(self._backend_plugin(Raising()), None, "ddd test")

    def test_a_name_that_exits_is_a_plugin_error(self) -> None:
        class Exiting:
            @property
            def name(self) -> str:
                raise SystemExit(3)

            def generate(self, dictionary: object, output_dir: Path) -> list:
                return []

        with pytest.raises(PluginError, match=r"of its backend: SystemExit\(3\)"):
            backend_of(self._backend_plugin(Exiting()), None, "ddd test")

    def test_a_name_that_is_interrupted_still_interrupts(self) -> None:
        class Interrupted:
            @property
            def name(self) -> str:
                raise KeyboardInterrupt

            def generate(self, dictionary: object, output_dir: Path) -> list:
                return []

        with pytest.raises(KeyboardInterrupt):
            backend_of(self._backend_plugin(Interrupted()), None, "ddd test")

    def test_a_generate_that_raises_when_read_is_a_plugin_error(self) -> None:
        class Raising:
            name = "raising"

            @property
            def generate(self) -> object:
                raise RuntimeError("no generate today")

        with pytest.raises(
            PluginError, match=r"failed reading the generate of its backend: RuntimeError: no gen"
        ):
            backend_of(self._backend_plugin(Raising()), None, "ddd test")

    def test_what_a_property_prints_goes_to_stderr(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        class Chatty:
            @property
            def name(self) -> str:
                print("said when read")
                return "chatty"

            def generate(self, dictionary: object, output_dir: Path) -> list:
                return []

        backend_of(self._backend_plugin(Chatty()), None, "ddd test")
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "said when read" in captured.err

    def test_a_backend_is_read_once_whatever_it_is_called_after(self, tmp_path: Path) -> None:
        """What ``backend_of`` reads of the backend is read once - its ``name`` and its
        ``generate`` - and what the guarded backend runs is what was read, however often it is
        called, so a read that fails the second time is never blamed on another hook. The name
        the guarded backend goes by is the plugin's, whatever the backend was called."""
        reads: dict[str, int] = {"name": 0, "generate": 0}

        class Counting:
            @property
            def name(self) -> str:
                reads["name"] += 1
                return "counting"

            @property
            def generate(self) -> object:
                reads["generate"] += 1
                return lambda dictionary, output_dir: []

        guarded = backend_of(self._backend_plugin(Counting()), None, "ddd test")
        assert guarded.name == "plug"
        assert guarded.generate(None, tmp_path) == []
        assert guarded.generate(None, tmp_path) == []
        assert guarded.name == "plug"
        assert reads == {"name": 1, "generate": 1}


class TestAPluginCheckThatNeedsEveryComponent:
    """``--standalone`` holds back every registered check that needs every component of a
    project, a plugin's among them, not only the built-in ones of ``STANDALONE_POLICY``;
    a caller's own ``-W`` still has the last word."""

    SOURCE = TAG_PLUGIN.replace(
        'CheckInfo("tag/retagged", Severity.ERROR, "the tag of an object changed"),',
        'CheckInfo("tag/retagged", Severity.ERROR, "the tag of an object changed"),\n'
        '        CheckInfo("tag/unclaimed", Severity.ERROR, "nobody claims it",\n'
        "                  needs_every_component=True),",
    ).replace(
        "def check(context: CheckContext) -> None:\n",
        "def check(context: CheckContext) -> None:\n"
        '    context.bag.add("tag/unclaimed", "nobody claims it")\n',
    )

    def project_root(self, tree: Path) -> str:
        write_plugin(tree / "tools", source=self.SOURCE)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        return str(tree / "project.ddd.json")

    def test_a_run_of_the_whole_project_reports_it(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self.project_root(tree)
        assert main(["check", root, "-W", "missing-id=ignore"]) == EXIT_FINDINGS
        assert "tag/unclaimed" in capsys.readouterr().err

    def test_standalone_holds_it_back(self, tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
        root = self.project_root(tree)
        assert main(["check", root, "--standalone", "-W", "missing-id=ignore"]) == EXIT_OK
        assert "tag/unclaimed" not in capsys.readouterr().err

    def test_a_caller_who_asks_for_it_back_has_it(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        root = self.project_root(tree)
        arguments = ["check", root, "--standalone", "-W", "missing-id=ignore"]
        assert main([*arguments, "-W", "tag/unclaimed=warning"]) == EXIT_OK
        assert "warning[tag/unclaimed]" in capsys.readouterr().err

    def test_a_check_that_needs_no_other_component_is_not_held_back(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        write_plugin(tree / "tools", source=self.SOURCE)
        write_tree(
            tree,
            {
                "project.ddd.json": project(
                    "P",
                    "a.ddd.json",
                    plugins=["tools/tag_plugin.py"],
                    extensions={"tag": {"prefix": "p"}},
                ),
                "a.ddd.json": component(
                    "A", declare("local", "X", extensions={"tag": {"tag": "t"}})
                ),
            },
        )
        arguments = ["check", str(tree / "project.ddd.json"), "--standalone"]
        assert main([*arguments, "-W", "missing-id=ignore"]) == EXIT_OK
        assert "tag/bad-prefix" in capsys.readouterr().err

    def test_a_policy_holds_back_a_registered_check_only_while_standalone(self) -> None:
        info = CheckInfo("p/c", Severity.ERROR, "d", needs_every_component=True)
        alone = SeverityPolicy.from_strings([], standalone=True)
        assert alone.resolve("p/c", info) is Severity.IGNORE
        assert SeverityPolicy().resolve("p/c", info) is Severity.ERROR

    def test_a_bare_standalone_policy_holds_back_the_built_in_checks_that_need_everything(
        self,
    ) -> None:
        """No floor in the overrides, as ``from_strings`` writes one: the policy itself, which
        ``SeverityPolicy.resolve`` documents, holds a built-in check of that kind back."""
        needing = sorted(name for name, info in CHECKS.items() if info.needs_every_component)
        assert needing
        assert {SeverityPolicy(standalone=True).resolve(name) for name in needing} == {
            Severity.IGNORE
        }
        assert {SeverityPolicy().resolve(name) for name in needing} != {Severity.IGNORE}

    def test_a_fixed_check_that_needs_every_component_is_held_back_too(self) -> None:
        """Held back by what it concludes from, not by the policy's say over its grade."""
        info = CheckInfo("p/c", Severity.ERROR, "d", overridable=False, needs_every_component=True)
        for stated in ([], ["p/c=warning"]):
            alone = SeverityPolicy.from_strings(stated, standalone=True)
            assert alone.resolve("p/c", info) is Severity.IGNORE


class TestAPluginsFilesAreRecordedUnderItsName:
    """A plugin's files are stamped with the plugin's name, whatever its backend calls itself: a
    backend that calls itself ``c`` keys nothing under ``c``, the artefact the c sources are
    recorded under, so a run that produces the plugin takes none of them back."""

    BACKEND_CALLED_C = TAG_PLUGIN.replace('name = "tag"', 'name = "c"')

    def test_a_file_is_stamped_with_the_plugin_not_the_name_its_backend_gives_itself(
        self, tmp_path: Path
    ) -> None:
        backend = types.SimpleNamespace(
            name="c", generate=lambda dictionary, out: [GeneratedFile(out / "b.txt", "b\n")]
        )
        plugin = Plugin(name="plug", backend=lambda context: backend)  # type: ignore[arg-type, return-value]
        [file] = render(None, [backend_of(plugin, None, "ddd test")], tmp_path)  # type: ignore[arg-type]
        assert file.artefact == "plug"

    def test_the_manifest_files_a_plugins_file_under_the_plugin(self, tree: Path) -> None:
        write_plugin(tree / "tools", source=self.BACKEND_CALLED_C)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component(
                    "A", declare("local", "X", extensions={"tag": {"tag": "t"}})
                ),
            },
        )
        root, out = str(tree / "project.ddd.json"), tree / "out"
        silence = ["-W", "missing-id=ignore"]
        assert main(["generate", "all", root, "-o", str(out), "-t", str(TEMPLATES), *silence]) == 0
        record = json.loads((out / ".ddd-manifest.json").read_text(encoding="utf-8"))
        assert record["files"]["tags.txt"]["artefact"] == "tag"
        c_sources = sorted(out.glob("*.[ch]"))
        assert c_sources

        assert main(["generate", "tag", root, "-o", str(out), *silence]) == 0
        assert all(source.is_file() for source in c_sources)
        record = json.loads((out / ".ddd-manifest.json").read_text(encoding="utf-8"))
        assert {name: entry["artefact"] for name, entry in record["files"].items()}[
            c_sources[0].name
        ] == "c"

    def test_a_record_of_the_first_format_keeps_a_plugins_file_filed_under_a_backend_name(
        self, tree: Path
    ) -> None:
        """A record an older ddd kept files the plugin's ``tags.txt`` under ``c``; a run of
        ``c`` that follows would take it back as a c file it no longer writes, were it not for
        the rule that no file of a format-1 record is removed."""
        write_plugin(tree / "tools", source=self.BACKEND_CALLED_C)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component(
                    "A", declare("local", "X", extensions={"tag": {"tag": "t"}})
                ),
            },
        )
        out = tree / "out"
        out.mkdir()
        (out / "tags.txt").write_text("X t\n", encoding="utf-8")
        (out / ".ddd-manifest.json").write_text(
            json.dumps({"format": 1, "files": {"tags.txt": "c"}}), encoding="utf-8"
        )
        arguments = ["generate", "c", str(tree / "project.ddd.json"), "-o", str(out)]
        assert main([*arguments, "-t", str(TEMPLATES), "-W", "missing-id=ignore"]) == 0
        assert (out / "tags.txt").read_text(encoding="utf-8") == "X t\n"


class TestAGeneratedFileIsReadInItsHook:
    """The files a plugin's ``generate`` returns are plugin code too: a ``path`` or a ``content``
    may be a property, and reading one runs it. Each is read once, inside the hook, so that what
    it raises is a failure of the plugin's ``generate`` hook and what it prints goes to stderr,
    and the renderer meets the values that were read."""

    @staticmethod
    def _rendered(file: object, output_dir: Path) -> list:
        """What ``render`` makes of a plugin's backend whose ``generate`` returns ``file``."""
        backend = types.SimpleNamespace(name="plug", generate=lambda dictionary, out: [file])
        plugin = Plugin(name="plug", backend=lambda context: backend)  # type: ignore[arg-type, return-value]
        return render(None, [backend_of(plugin, None, "ddd test")], output_dir)  # type: ignore[arg-type]

    @pytest.mark.parametrize("read", ["path", "content"])
    def test_a_field_that_raises_is_a_failure_of_the_generate_hook(
        self, read: str, tmp_path: Path
    ) -> None:
        class Raising:
            @property
            def path(self) -> Path:
                if read == "path":
                    raise RuntimeError("unreadable")
                return tmp_path / "out.txt"

            @property
            def content(self) -> str:
                if read == "content":
                    raise RuntimeError("unreadable")
                return "x\n"

        with pytest.raises(
            PluginError, match=r"plugin 'plug' failed in its generate hook.*unreadable"
        ):
            self._rendered(Raising(), tmp_path)

    def test_what_a_field_prints_goes_to_stderr(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        class Chatty:
            @property
            def path(self) -> Path:
                print("said when read")
                return tmp_path / "out.txt"

            content = "x\n"

        self._rendered(Chatty(), tmp_path)
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err.count("said when read") == 1

    def test_the_renderer_meets_what_was_read_once(self, tmp_path: Path) -> None:
        reads: dict[str, int] = {"path": 0, "content": 0}

        class Counting:
            @property
            def path(self) -> Path:
                reads["path"] += 1
                return tmp_path / "out.txt"

            @property
            def content(self) -> str:
                reads["content"] += 1
                return "x\n"

        [file] = self._rendered(Counting(), tmp_path)
        assert (file.path, file.content, file.artefact) == (tmp_path / "out.txt", "x\n", "plug")
        assert reads == {"path": 1, "content": 1}

    def test_a_project_whose_generated_file_raises_names_the_plugin(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        anchor = (
            "    def generate(self, dictionary: DataDictionary, output_dir: Path) -> "
            "list[GeneratedFile]:\n"
        )
        source = TAG_PLUGIN.replace(anchor, f"{anchor}        return [Raising()]\n") + (
            "\n\nclass Raising:\n"
            "    content = ''\n\n"
            "    @property\n"
            "    def path(self) -> Path:\n"
            "        raise RuntimeError('no path today')\n"
        )
        assert anchor in TAG_PLUGIN
        write_plugin(tree / "tools", source=source)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/tag_plugin.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        arguments = ["generate", "tag", str(tree / "project.ddd.json"), "-o", str(tree / "gen")]
        assert main(arguments) == EXIT_USAGE
        err = capsys.readouterr().err
        assert "ddd: plugin 'tag' failed in its generate hook" in err
        assert "no path today" in err
        assert "unexpected" not in err


def line_of(source: str, marker: str = "# here") -> int:
    """The line of ``source`` that carries ``marker``, counted as python counts them."""
    return next(number for number, text in enumerate(source.splitlines(), 1) if marker in text)


FAILING_HOOK = """
import json
from pathlib import Path

from ddd.plugins import Plugin


def helper():
    STATEMENT  # here


def check(context):
    HOOK


PLUGIN = Plugin(name="faulty", check=check)
"""
"""A plugin whose check hook fails: ``HOOK`` is the hook's body, ``STATEMENT`` the helper's."""


class TestAFailureSaysWhatAndWhere:
    """A plugin's failure is said as the type of what it raised and its message, and the line of
    the plugin's own code it ran last: an ``assert``, an empty ``RuntimeError`` or a ``KeyError``
    said nothing after the colon, or only the key, and neither the type nor the line was said
    anywhere."""

    @staticmethod
    def _failing(tree: Path, statement: str, hook: str = "helper()  # here") -> Path:
        source = FAILING_HOOK.replace("STATEMENT", statement).replace("HOOK", hook)
        return write_plugin(tree, "faulty.py", source)

    @staticmethod
    def _checked(tree: Path, spelling: str = "faulty.py") -> str:
        """The message of the plugin error the hook's run ends in."""
        from ddd.plugins import run_check_hooks

        dictionary, bag = analysed(tree / "project", declare("local", "X"))
        plugin = load_plugin(spelling, tree)
        with pytest.raises(PluginError) as raised:
            run_check_hooks((plugin,), dictionary, lambda _: None, bag, lambda _: None)
        return str(raised.value)

    @pytest.mark.parametrize(
        ("statement", "said"),
        [
            ('raise RuntimeError("boom")', "RuntimeError: boom"),
            ("assert False", "AssertionError"),
            ("raise RuntimeError()", "RuntimeError"),
            ("next(iter(()))", "StopIteration"),
            ('{}["k"]', "KeyError: 'k'"),
            ("raise SystemExit(0)", "SystemExit(0)"),
        ],
        ids=["a message", "an assert", "an empty error", "a stop", "a key", "an exit"],
    )
    def test_a_hook_says_the_type_the_message_and_the_line(
        self, statement: str, said: str, tree: Path
    ) -> None:
        path = self._failing(tree, statement)
        line = line_of(path.read_text(encoding="utf-8"))
        where = f"at line {line} of '{path.resolve().as_posix()}'"
        assert self._checked(tree) == f"plugin 'faulty' failed in its check hook {where}: {said}"

    @pytest.mark.parametrize(
        "statement",
        ['json.loads("{")', 'context.bag.add("faulty/y", "said", Path("found.json"))'],
        ids=["the standard library", "ddd itself"],
    )
    def test_the_line_is_the_last_of_the_plugins_own_code(self, statement: str, tree: Path) -> None:
        """Raised in the standard library, or by ddd's bag refusing a finding: the line the plugin
        ran last is the one that called them, which is the line its author can change."""
        path = self._failing(tree, "pass", hook=f"{statement}  # there")
        line = line_of(path.read_text(encoding="utf-8"), "# there")
        where = f"at line {line} of '{path.resolve().as_posix()}'"
        assert f"plugin 'faulty' failed in its check hook {where}: " in self._checked(tree)

    def test_a_module_of_a_package_plugin_is_its_own(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        package = tree / "site" / "failing_package"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text(
            "from ddd.plugins import Plugin\n\nfrom .rules import check\n\n"
            'PLUGIN = Plugin(name="faulty", check=check)\n',
            encoding="utf-8",
        )
        rules = "def check(context):\n    raise LookupError('in a module of the package')  # here\n"
        (package / "rules.py").write_text(rules, encoding="utf-8")
        monkeypatch.syspath_prepend(str(tree / "site"))
        try:
            message = self._checked(tree, "failing_package")
        finally:
            for name in ("failing_package", "failing_package.rules"):
                sys.modules.pop(name, None)
        assert f"at line {line_of(rules)} of '{(package / 'rules.py').as_posix()}'" in message
        assert message.endswith(": LookupError: in a module of the package")

    def test_a_hook_that_is_none_of_the_plugins_code_says_no_line(self, tree: Path) -> None:
        """A hook that is another module's function - here the standard library's - runs no line
        of the plugin's: the line says the type and the message alone."""
        dictionary, bag = analysed(tree, declare("local", "X"))
        from ddd.plugins import run_check_hooks

        plugin = Plugin(name="faulty", check=json.loads)  # type: ignore[arg-type]
        with pytest.raises(PluginError) as raised:
            run_check_hooks((plugin,), dictionary, lambda _: None, bag, lambda _: None)
        assert str(raised.value).startswith("plugin 'faulty' failed in its check hook: TypeError: ")

    @pytest.mark.parametrize(
        ("body", "said"),
        [
            (
                "raise RuntimeError('boom')  # here\n",
                "failed to import {where}: RuntimeError: boom",
            ),
            ("import sys\nsys.exit(3)  # here\n", "exited during import {where}: SystemExit(3)"),
            (
                "import ddd_no_such_dependency  # here\n",
                "failed to import {where}: ModuleNotFoundError: "
                "No module named 'ddd_no_such_dependency'",
            ),
        ],
        ids=["a raise", "an exit", "a missing dependency"],
    )
    @pytest.mark.parametrize("spelled", ["path", "module"])
    def test_an_import_says_the_line_of_the_body(
        self, body: str, said: str, spelled: str, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        name = f"failing_body_{spelled}"
        path = write_plugin(tree, f"{name}.py", body)
        spelling = path.name if spelled == "path" else name
        monkeypatch.syspath_prepend(str(tree))
        try:
            with pytest.raises(PluginInvalidError) as raised:
                load_plugin(spelling, tree)
        finally:
            sys.modules.pop(name, None)
        where = f"at line {line_of(body)} of '{path.resolve().as_posix()}'"
        assert str(raised.value) == f"plugin '{spelling}' " + said.format(where=where)

    def test_a_syntax_error_says_the_file_and_line_it_names_itself(self, tree: Path) -> None:
        """No line of the plugin ran: what the line names is the file and the line python's own
        message names, after its type."""
        source = "PLUGIN = (\n"
        path = write_plugin(tree, "unparsed.py", source)
        try:
            compile(source, str(path), "exec")
        except SyntaxError as error:
            expected = f"plugin 'unparsed.py' failed to import: SyntaxError: {error}"
        with pytest.raises(PluginInvalidError) as raised:
            load_plugin("unparsed.py", tree)
        assert str(raised.value) == expected
        assert "(unparsed.py, line 1)" in expected

    def test_reading_plugin_says_the_line_of_the_module_s_getattr(self, tree: Path) -> None:
        source = "def __getattr__(name):\n    raise LookupError(name)  # here\n"
        path = write_plugin(tree, "lazy_line.py", source)
        with pytest.raises(PluginInvalidError) as raised:
            load_plugin("lazy_line.py", tree)
        where = f"at line {line_of(source)} of '{path.resolve().as_posix()}'"
        assert str(raised.value) == f"plugin 'lazy_line.py' failed to read PLUGIN {where}: " + (
            "LookupError: PLUGIN"
        )

    def test_a_model_says_the_line_of_its_validator(self, tree: Path) -> None:
        source = (
            "from pydantic import BaseModel, field_validator\n\n"
            "from ddd.plugins import Plugin\n\n\n"
            "class Entry(BaseModel):\n"
            "    key: int\n\n"
            "    @field_validator('key')\n"
            "    @classmethod\n"
            "    def broken(cls, value):\n"
            "        raise RuntimeError('a defect of the validator')  # here\n\n\n"
            "PLUGIN = Plugin(name='modelled', object_model=Entry)\n"
        )
        path = write_plugin(tree / "tools", "modelled.py", source)
        files = {
            "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/modelled.py"]),
            "a.ddd.json": component(
                "A", declare("local", "X", extensions={"modelled": {"key": 1}})
            ),
        }
        with pytest.raises(PluginError) as raised:
            run_analysis(tree, files)
        where = f"at line {line_of(source)} of '{path.resolve().as_posix()}'"
        assert str(raised.value) == (
            f"plugin 'modelled' failed validating an 'extensions' block {where}: "
            "RuntimeError: a defect of the validator"
        )

    def test_a_backend_says_the_line_of_its_name(self, tree: Path) -> None:
        source = (
            "from ddd.plugins import Plugin\n\n\n"
            "class Nameless:\n"
            "    @property\n"
            "    def name(self):\n"
            "        raise RuntimeError('no name today')  # here\n\n"
            "    def generate(self, dictionary, output_dir):\n"
            "        return []\n\n\n"
            "PLUGIN = Plugin(name='nameless', backend=lambda context: Nameless())\n"
        )
        path = write_plugin(tree, "nameless.py", source)
        with pytest.raises(PluginError) as raised:
            backend_of(load_plugin("nameless.py", tree), None, "ddd test")
        where = f"at line {line_of(source)} of '{path.resolve().as_posix()}'"
        assert str(raised.value) == (
            f"plugin 'nameless' failed reading the name of its backend {where}: "
            "RuntimeError: no name today"
        )

    def test_the_command_line_says_it_in_its_one_line(
        self, tree: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        path = self._failing(tree / "tools", "assert False")
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=["tools/faulty.py"]),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        assert main(["check", str(tree / "project.ddd.json")]) == EXIT_USAGE
        where = (
            f"at line {line_of(path.read_text(encoding='utf-8'))} of '{path.resolve().as_posix()}'"
        )
        err = capsys.readouterr().err
        assert f"ddd: plugin 'faulty' failed in its check hook {where}: AssertionError\n" in err


class TestATracebackUnderDddTraceback:
    """``DDD_TRACEBACK``, set to any value but the empty one, has a command print the traceback of
    each failure of a plugin's own code on stderr, at the end of its run, after the line or the
    finding that reports it: the line says what and where, and the traceback the rest."""

    @staticmethod
    def _project(tree: Path, *sources: str) -> str:
        """A project naming one plugin file of each source, ``faulty0.py`` first."""
        names = [f"tools/faulty{index}.py" for index in range(len(sources))]
        for name, source in zip(names, sources, strict=True):
            write_plugin(tree, name, source)
        write_tree(
            tree,
            {
                "project.ddd.json": project("P", "a.ddd.json", plugins=names),
                "a.ddd.json": component("A", declare("local", "X")),
            },
        )
        return str(tree / "project.ddd.json")

    @pytest.mark.parametrize("value", ["1", "0", "no"])
    def test_a_hook_s_line_is_followed_by_its_traceback(
        self,
        value: str,
        tree: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setenv("DDD_TRACEBACK", value)
        source = FAILING_HOOK.replace("STATEMENT", 'raise RuntimeError("deep")')
        root = self._project(tree, source.replace("HOOK", "helper()"))
        assert main(["check", root]) == EXIT_USAGE
        err = capsys.readouterr().err
        said = err.index("ddd: plugin 'faulty' failed in its check hook at line ")
        traced = err.index("Traceback (most recent call last):\n")
        assert said < traced
        assert 'faulty0.py", line' in err[traced:]
        assert ", in helper\n" in err[traced:]
        assert err.endswith("\nRuntimeError: deep\n")

    @pytest.mark.parametrize("output_format", ["text", "json"])
    def test_an_import_s_finding_is_followed_by_its_traceback(
        self,
        output_format: str,
        tree: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setenv("DDD_TRACEBACK", "1")
        root = self._project(tree, "raise RuntimeError('at import')\n")
        assert main(["check", root, "--format", output_format]) == EXIT_FINDINGS
        captured = capsys.readouterr()
        traced = captured.err.index("Traceback (most recent call last):\n")
        if output_format == "json":
            report = json.loads(captured.out)
            assert [entry["check"] for entry in report["diagnostics"]] == ["plugin-invalid"]
        else:
            assert captured.err.index("error[plugin-invalid]") < traced
            assert captured.err.index("1 error\n") < traced
        assert captured.err.endswith("\nRuntimeError: at import\n")

    def test_each_failure_is_followed_by_its_own_in_the_order_met(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("DDD_TRACEBACK", "1")
        root = self._project(tree, "raise LookupError('first')\n", "raise KeyError('second')\n")
        assert main(["check", root]) == EXIT_FINDINGS
        err = capsys.readouterr().err
        tracebacks = err.split("Traceback (most recent call last):\n")[1:]
        assert [trace.splitlines()[-1] for trace in tracebacks] == [
            "LookupError: first",
            "KeyError: 'second'",
        ]

    def test_a_model_s_line_is_followed_by_its_traceback(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("DDD_TRACEBACK", "1")
        root = TestThePluginModelBoundary().broken(tree, 'raise RuntimeError("in the validator")')
        assert main(["check", root]) == EXIT_USAGE
        err = capsys.readouterr().err
        said = err.index("ddd: plugin 'broken' failed validating an 'extensions' block at line ")
        assert said < err.index("Traceback (most recent call last):\n")
        assert err.endswith("\nRuntimeError: in the validator\n")

    def test_a_plugin_the_command_line_names_too(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setenv("DDD_TRACEBACK", "1")
        monkeypatch.chdir(tree)
        write_plugin(tree, "faulty.py", "raise RuntimeError('named on the line')\n")
        assert main(["checks", "--plugin", "faulty.py"]) == EXIT_USAGE
        err = capsys.readouterr().err
        assert err.startswith("ddd: plugin 'faulty.py' failed to import at line 1 of ")
        assert err.index("\nTraceback (most recent call last):\n") > 0
        assert err.endswith("\nRuntimeError: named on the line\n")

    def test_a_stderr_gone_takes_nothing_of_the_run_with_it(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The traceback is printed after the report: a stderr whose reader is gone refuses it,
        and the run still ends at the code it decided."""

        class Closed:
            def write(self, text: str) -> int:
                raise BrokenPipeError(errno.EPIPE, "Broken pipe")

            def flush(self) -> None:
                raise BrokenPipeError(errno.EPIPE, "Broken pipe")

        monkeypatch.setenv("DDD_TRACEBACK", "1")
        root = self._project(tree, "raise RuntimeError('at import')\n")
        monkeypatch.setattr("sys.stderr", Closed())
        assert main(["check", root, "--format", "json"]) == EXIT_FINDINGS
        assert json.loads(capsys.readouterr().out)["summary"]["error"] == 1

    def test_a_stdout_gone_leaves_the_traceback_to_stderr(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A reader of stdout that stopped reading takes the report with it, and nothing else:
        the run ends at the code its findings decided, and the traceback asked for still follows
        on stderr, whose reader is another one, still there. The run says nothing of the closed
        pipe itself, there or anywhere."""

        class Closed:
            def write(self, text: str) -> int:
                raise BrokenPipeError(errno.EPIPE, "Broken pipe")

            def flush(self) -> None:
                raise BrokenPipeError(errno.EPIPE, "Broken pipe")

        monkeypatch.setenv("DDD_TRACEBACK", "1")
        root = self._project(tree, "raise RuntimeError('at import')\n")
        monkeypatch.setattr("sys.stdout", Closed())
        assert main(["check", root, "--format", "json"]) == EXIT_FINDINGS
        err = capsys.readouterr().err
        assert err.startswith("Traceback (most recent call last):\n")
        assert err.count("Traceback (most recent call last):\n") == 1
        assert err.endswith("\nRuntimeError: at import\n")

    def test_a_failure_the_last_resort_s_traceback_holds_is_printed_once(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A hook's failure, held, and then an exception nobody expected, raised while the run
        reported it: the last resort's traceback prints the hook's with its own, as what it was
        raised while handling, and the hold does not print it a second time after it."""

        def failing(*arguments: object, **keywords: object) -> None:
            raise LookupError("the report failed")

        monkeypatch.setenv("DDD_TRACEBACK", "1")
        source = FAILING_HOOK.replace("STATEMENT", 'raise RuntimeError("deep")')
        root = self._project(tree, source.replace("HOOK", "helper()"))
        monkeypatch.setattr("ddd.cli._report", failing)
        assert main(["check", root]) == EXIT_USAGE
        err = capsys.readouterr().err
        assert err.startswith("ddd: unexpected LookupError: the report failed\n")
        assert err.splitlines().count("RuntimeError: deep") == 1
        assert err.endswith("\nLookupError: the report failed\n")

    def test_a_failure_whose_context_the_last_resort_suppressed_is_printed_by_the_hold(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The same, raised ``from None``: the last resort's traceback prints none of what it was
        raised while handling, so the hook's failure is printed once, by the hold, after it."""

        def failing(*arguments: object, **keywords: object) -> None:
            raise LookupError("the report failed") from None

        monkeypatch.setenv("DDD_TRACEBACK", "1")
        source = FAILING_HOOK.replace("STATEMENT", 'raise RuntimeError("deep")')
        root = self._project(tree, source.replace("HOOK", "helper()"))
        monkeypatch.setattr("ddd.cli._report", failing)
        assert main(["check", root]) == EXIT_USAGE
        err = capsys.readouterr().err
        assert err.startswith("ddd: unexpected LookupError: the report failed\n")
        assert err.splitlines().count("RuntimeError: deep") == 1
        assert err.endswith("\nRuntimeError: deep\n")

    def test_a_stderr_closed_before_the_run_leaves_stdout_its_document(
        self, tree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``ddd check p --format json 2>&-``: the traceback asked for has no stderr to go to,
        and goes nowhere, where it went after the json document on stdout."""
        monkeypatch.setenv("DDD_TRACEBACK", "1")
        root = self._project(tree, "raise RuntimeError('at import')\n")
        monkeypatch.setattr("sys.stderr", None)
        assert main(["check", root, "--format", "json"]) == EXIT_FINDINGS
        assert json.loads(capsys.readouterr().out)["summary"]["error"] == 1

    @pytest.mark.parametrize("value", [None, ""], ids=["unset", "empty"])
    def test_without_it_nothing_follows(
        self,
        value: str | None,
        tree: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        if value is not None:
            monkeypatch.setenv("DDD_TRACEBACK", value)
        root = self._project(tree, "raise RuntimeError('at import')\n")
        assert main(["check", root]) == EXIT_FINDINGS
        assert "Traceback" not in capsys.readouterr().err

    @pytest.mark.parametrize(("command", "kept"), [("check", 1), ("lsp", 0), ("gui", 0)])
    def test_the_two_servers_keep_none(
        self, command: str, kept: int, tree: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """``ddd lsp`` and ``ddd gui`` report for as long as they run: a failure kept for the end
        of their run would be printed when nobody reads it, and kept meanwhile, frames and all."""
        import argparse

        from ddd.cli import _kept_for_their_traceback

        monkeypatch.setenv("DDD_TRACEBACK", "1")
        write_plugin(tree, "broken.py", "raise RuntimeError('boom')\n")
        failures: list[BaseException] = []
        with (
            _kept_for_their_traceback(argparse.Namespace(command=command), failures),
            pytest.raises(PluginInvalidError),
        ):
            load_plugin("broken.py", tree)
        assert len(failures) == kept

    def test_a_failure_met_once_the_hold_is_let_go_is_kept_nowhere(self, tree: Path) -> None:
        """A run holds what its command meets: once its block has ended, a failure met later in
        the same thread - the next run of one process, as this suite's - goes to no list."""
        from ddd.plugins import failures_held

        write_plugin(tree, "broken.py", "raise RuntimeError('boom')\n")
        kept: list[BaseException] = []
        with failures_held(kept), pytest.raises(PluginInvalidError):
            load_plugin("broken.py", tree)
        with pytest.raises(PluginInvalidError):
            load_plugin("broken.py", tree)
        assert len(kept) == 1


SLOW_PLUGIN = """
import time

from ddd.plugins import Plugin

time.sleep(0.2)

PLUGIN = Plugin(name="slow")
"""
"""A plugin whose body takes 200 ms: long enough for a second thread to meet it half run."""


class TestTwoThreadsMeetingAPluginFirst:
    """A plugin file two threads meet for the first time at once - ``ddd gui`` answering a request
    while it analyses - is imported once, by one of them: the other waits for that import and is
    handed the whole module, where it would be handed the module the first has registered and not
    yet run, which exposes no ``PLUGIN``."""

    @staticmethod
    def _both(spelling: str, base: Path) -> list[object]:
        """What each of two threads released by one barrier gets of loading ``spelling``."""
        barrier = threading.Barrier(2)
        got: list[object] = [None, None]

        def load(index: int) -> None:
            barrier.wait()
            try:
                got[index] = load_plugin(spelling, base)
            except PluginInvalidError as error:
                got[index] = error

        threads = [threading.Thread(target=load, args=(index,)) for index in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        return got

    def test_the_second_is_handed_the_whole_module(self, tmp_path: Path) -> None:
        write_plugin(tmp_path, "slow.py", SLOW_PLUGIN)
        first, second = self._both("slow.py", tmp_path)
        assert isinstance(first, Plugin), first
        assert second is first

    def test_a_load_that_fails_hands_the_other_no_half_module(self, tmp_path: Path) -> None:
        """The first's failure takes its module out of ``sys.modules`` before the other is let
        in, which then runs the body itself and reports the same failure, as a second load in one
        thread does."""
        source = "import time\n\ntime.sleep(0.2)\nraise RuntimeError('slowly broken')\n"
        write_plugin(tmp_path, "slow_broken.py", source)
        got = self._both("slow_broken.py", tmp_path)
        assert [type(error) for error in got] == [PluginInvalidError, PluginInvalidError], got
        assert all("RuntimeError: slowly broken" in str(error) for error in got), got

    def test_a_load_in_the_same_thread_meets_the_module_half_run(self, tmp_path: Path) -> None:
        """A body that loads its own file again, in the thread running it, meets its module as
        far as it has run - as python's own import does a module that imports itself - rather
        than waiting for its own import to end, which it would for ever."""
        marker = tmp_path / "met.txt"
        source = (
            "from pathlib import Path\n\n"
            "from ddd.plugins import Plugin, PluginInvalidError, load_plugin\n\n"
            "try:\n"
            "    load_plugin(Path(__file__).name, Path(__file__).parent)\n"
            "except PluginInvalidError as error:\n"
            f"    Path({marker.as_posix()!r}).write_text(str(error), encoding='utf-8')\n\n"
            "PLUGIN = Plugin(name='reentrant')\n"
        )
        write_plugin(tmp_path, "reentrant.py", source)
        got: list[Plugin] = []
        thread = threading.Thread(
            target=lambda: got.append(load_plugin("reentrant.py", tmp_path)), daemon=True
        )
        thread.start()
        thread.join(timeout=10)
        assert not thread.is_alive(), "the load waited on itself"
        assert [plugin.name for plugin in got] == ["reentrant"]
        said = marker.read_text(encoding="utf-8")
        assert said == "plugin 'reentrant.py' exposes no PLUGIN that is a ddd.plugins.Plugin"
