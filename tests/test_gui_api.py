"""The JSON API of ddd gui, answered without a network: request in, reply out."""

from __future__ import annotations

import ast
import dataclasses
import io
import json
import os
import re
import shutil
import sys
import threading
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path, PurePosixPath
from typing import Any, Final

import pytest

import ddd.gui.api as api_module
import ddd.gui.depth as depth_module
import ddd.gui.queries as queries_module
import ddd.gui.session as session_module
from conftest import (
    BLOCK_TOO_DEEP,
    DOUBLE_BESIDE_SCALED,
    EXAMPLES,
    FLOAT_BESIDE_ENUM,
    LOCAL_BESIDE_OUTPUT,
    LONE,
    LONE_SAID,
    LONG_WHOLE,
    LONGEST_NAME,
    MARK,
    MARK_SAID,
    NAMED_BY_NO_TEXT,
    STRING_TYPE_BESIDE_GRID,
    STRING_TYPE_BESIDE_SCALAR,
    TABLED,
    TEXT,
    TOO_MANY_DIGITS,
    Gated,
    SecondFailsInTheCall,
    Unwritable,
    begun,
    build_record,
    collected_project,
    component,
    declare,
    directory_link,
    landed,
    long_paths_refused,
    longest_name_in,
    looped,
    lying_under,
    membership,
    messages,
    offered_beside,
    project,
    read_refused,
    registered_beside,
    scalar_type,
    stopped,
    struct_type,
    types,
    value_member,
    without_ids,
    write_tree,
)
from ddd import __version__
from ddd.analysis import analyze
from ddd.cli import EXIT_FINDINGS, EXIT_OK, main
from ddd.declaration_plans import PRODUCING_SCOPES
from ddd.diagnostics import CHECKS, DiagnosticBag, Location, Severity
from ddd.editing import UNREADABLE, UNVERIFIED, UNWRITABLE, EditError, fingerprint
from ddd.file_plans import CREATABLE, spelled_with_slashes
from ddd.findings_by_file import FindingsByFile
from ddd.gui import contract
from ddd.gui.api import (
    MEMO,
    NAMES_ANSWERED,
    ROUTES,
    Api,
    Reply,
    _changed_in,
    _declared,
    _finding,
    _required_keys,
)
from ddd.gui.derived import Derived
from ddd.gui.queries import AddRaster, AddSection
from ddd.gui.routes import Policy
from ddd.gui.session import Filed, Revision, Session
from ddd.loading import included_files, load_workspace
from ddd.lsp.navigation import Index, Site
from ddd.lsp.units import ADOPTED
from ddd.models.common import MAX_VALUE_DEPTH
from ddd.paths import resolve_path
from ddd.project_shared import CONSTANTS, RASTERS, SECTIONS, Vocabulary
from ddd.project_shared import located_on as located_on_entry
from ddd.project_types import located_in_type
from ddd.project_units import located_on_unit
from ddd.ranges import Document
from ddd.variable_keys import KEY_ORDER
from ddd.variables import declarations_of, located_on

UNIT = "component.interface[0].definition.unit"

SETTLE_TAKES = "settle takes ?name= and ?key=, and ?raw= unless the key goes"

TYPED = {
    "p.ddd.json": project("P", "types.ddd.json", "a.ddd.json", "b.ddd.json"),
    "types.ddd.json": types(scalar_type("Speed_t", unit="rpm")),
    "a.ddd.json": component("A", declare("output", "Speed", typename="Speed_t")),
    "b.ddd.json": component("B", declare("input", "Speed", "uint16", unit="%")),
}

# A writer storing uint16 and a reader that reads text, which only a byte can hold: the writer's
# datatype is a value in play on the panel, and the reader would stop loading with it.
TEXT_READER = {
    "p.ddd.json": project("P", "w.ddd.json", "r.ddd.json"),
    "w.ddd.json": component("W", declare("output", "V", "uint16")),
    "r.ddd.json": component("R", declare("input", "V", "uint8", conversion=TEXT, dimensions=[8])),
}

# A plugin whose check files one finding twice in a run: `ddd check` prints it twice, and the
# Findings tab lists it once, as `group_findings` keeps one of several equal findings.
SAID_TWICE_PLUGIN = """
from ddd.diagnostics import CheckInfo, Severity
from ddd.plugins import CheckContext, Plugin


def check(context: CheckContext) -> None:
    for _ in range(2):
        context.bag.add("twice/said", "said twice of the project")


PLUGIN = Plugin(
    name="twice",
    checks=(CheckInfo("twice/said", Severity.WARNING, "a finding its run files twice"),),
    check=check,
)
"""

# A project naming that plugin, whose one component reports nothing of its own.
SAID_TWICE = {
    "tools/twice.py": SAID_TWICE_PLUGIN,
    "p.ddd.json": project("P", "a.ddd.json", plugins=["tools/twice.py"]),
    "a.ddd.json": component("A", declare("local", "X", id="aaaaaaaaaaaa")),
}

# A project whose one file declaring `Torque` was saved half-edited, as an editor saves a file
# being typed into: it no longer parses, so `Torque` is in no index while the file is like this.
HALF_SAVED = {
    "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
    "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
    "b.ddd.json": json.dumps(component("B", declare("input", "Torque", unit="Nm")), indent=2)[:60],
}

# The project HALF_SAVED becomes once `b.ddd.json` is saved whole: opened this way first, then
# broken exactly as HALF_SAVED is broken already (or removed outright) once the panel has read
# it once, to reproduce the race the CI diagnosis found deterministically - no browser, no
# timing, just a write landing between two requests of the same revision.
RACE = {
    "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
    "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
    "b.ddd.json": component("B", declare("input", "Torque", unit="Nm")),
}

# One unit stated three ways: by a variable, by a scalar type and by a structure member.
STATED_THREE_WAYS = {
    "p.ddd.json": project("P", "types.ddd.json", "a.ddd.json"),
    "types.ddd.json": types(
        scalar_type("Speed_t", unit="rpm"),
        struct_type("Sample_t", value_member("speed", unit="rpm")),
    ),
    "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
}

# A vocabulary listing one unit twice, which the loader reports as `duplicate-unit`.
LISTED_TWICE = {
    "p.ddd.json": project("P", "units.ddd.json", "a.ddd.json"),
    "units.ddd.json": {"units": ["rpm", "rpm"]},
    "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
}

# A units file declaring nothing - what taking out the last unit nothing states leaves - in a
# project stating two units. A units file opts its project in whatever it declares, so both are
# `unknown-unit`, and adopting fills this file rather than writing a second one.
EMPTY_UNITS_FILE = {
    "p.ddd.json": project("P", "units.ddd.json", "a.ddd.json"),
    "units.ddd.json": {"units": []},
    "a.ddd.json": component(
        "A", declare("local", "Speed", unit="rpm"), declare("local", "Torque", unit="Nm")
    ),
}

# A units file that fails to load - the empty spelling is refused - in a project stating two units:
# the analysis indexes none of its entries, and adopting is refused while it does not load.
BROKEN_UNITS_FILE = {
    "p.ddd.json": project("P", "units.ddd.json", "a.ddd.json"),
    "units.ddd.json": {"units": ["rpm", ""]},
    "a.ddd.json": component(
        "A", declare("local", "Speed", unit="rpm"), declare("local", "Torque", unit="Nm")
    ),
}

# A sub-project's units file declaring nothing, which is the very units.ddd.json adopting would
# write beside the root description: the root lists no units file of its own, so adopting would
# create one there, and the file is there already.
SUB_PROJECTS_UNITS_FILE = {
    "p.ddd.json": project("P", "sub.ddd.json", "a.ddd.json"),
    "sub.ddd.json": project("Sub", "units.ddd.json"),
    "units.ddd.json": {"units": []},
    "a.ddd.json": component("A", declare("local", "Speed", unit="rpm")),
}

# A constant declared with no `description` at all - `set_entry`'s "nothing to remove" arm
# needs an entry the key is already absent from, which no shipped example happens to have.
NO_DESCRIPTION = {
    "p.ddd.json": project("P", "c.ddd.json"),
    "c.ddd.json": {"constants": [{"name": "BARE", "value": 1}]},
}

# A constants file whose one entry fails the format - missing `value` - so the project as a
# whole still opens (unlike a component, which loads nothing when invalid) but this one file
# does not: measured with a scratch probe, `built` is not `None` and `c.ddd.json` is in both
# `revision.files` (not loaded) and `vocabulary_project(..., "constants", ...).files` (still
# recognised as a constants file, since that only asks whether its top level holds a `constants`
# key).
UNREADABLE_CONSTANTS = {
    "p.ddd.json": project("P", "c.ddd.json"),
    "c.ddd.json": {"constants": [{"name": "BAD"}]},
}

# A stray constants.ddd.json beside the project description, naming nothing the project
# includes: `add` must refuse to create over it rather than overwrite a file it does not own.
STRAY_CONSTANTS_FILE = {
    "p.ddd.json": project("P", "a.ddd.json"),
    "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
    "constants.ddd.json": "not a file `add` wrote",
}

# One constant and nothing else in the file's own list, so removing it leaves `"constants": []`, a
# file that loads and declares nothing. Two clicks from this tab's own add flow, since nothing names
# it and Remove is offered.
SOLE_CONSTANT_IN_A_FILE = {
    "p.ddd.json": project("P", "c.ddd.json"),
    "c.ddd.json": {"constants": [{"name": "SOLE", "value": 4, "description": "the only one"}]},
}

# The same case in the other home, where the list may still not be empty: `Component.constants`
# keeps its `min_length=1`, and a component that stops loading takes every variable it declares
# out of the project with it - so its last constant goes with the `constants` key instead.
SOLE_CONSTANT_IN_A_COMPONENT = {
    "p.ddd.json": project("P", "a.ddd.json"),
    "a.ddd.json": component(
        "A", declare("output", "Speed", unit="rpm"), constants=[{"name": "SOLE", "value": 4}]
    ),
}

# A project whose only constants file is truncated the way an editor leaves one being typed
# into. It parses as nothing, so its kind cannot be told - and `add` must not read that as "this
# project has no constants file" and write a second one beside the description.
HALF_WRITTEN_CONSTANTS = {
    "p.ddd.json": project("P", "sizes.ddd.json", "a.ddd.json"),
    "sizes.ddd.json": '{"constants": [{"name": "',
    "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
}

# Two constants, neither used, so that removing one leaves the other: the last one going is the
# case SOLE_CONSTANT_IN_A_FILE is for.
UNUSED_CONSTANT = {
    "p.ddd.json": project("P", "c.ddd.json"),
    "c.ddd.json": {
        "constants": [
            {"name": "SPARE", "value": 3, "description": "not used yet"},
            {"name": "KEPT", "value": 1, "description": "stays after SPARE goes"},
        ]
    },
}

# The sections the shipped example cannot supply: both of its own are placed in, so neither may
# be removed, and a project that has no sections file at all is the one `add` creates into.
#
# Two sections, one of them named by nothing, so that removing it leaves the other: the last one
# going is the case SOLE_SECTION_IN_A_FILE is for.
UNUSED_SECTION = {
    "p.ddd.json": project("P", "s.ddd.json", "a.ddd.json"),
    "s.ddd.json": {
        "sections": [
            {"section": ".spare", "access": "read-write", "alignment": 4},
            {"section": ".ram", "access": "read-write", "alignment": 4},
        ]
    },
    "a.ddd.json": component("A", declare("output", "Gain", section=".ram")),
}

# One section and nothing else in the list, so removing it leaves `"sections": []`, a file that
# loads, as `"constants": []` does. Two clicks from this tab: declare a section into a project that
# has none, then remove it.
SOLE_SECTION_IN_A_FILE = {
    "p.ddd.json": project("P", "s.ddd.json"),
    "s.ddd.json": {"sections": [{"section": ".sole", "access": "read-write", "alignment": 4}]},
}

# A sections file whose one entry fails the format - no `access` - so the project as a whole
# still opens and this one file does not: measured, `built` is not `None` and `s.ddd.json` is in
# both `revision.files` (not loaded) and `vocabulary_project(..., "sections", ...).files` (still
# recognised as a sections file, since that only asks whether its top level holds a `sections`
# key).
UNREADABLE_SECTIONS = {
    "p.ddd.json": project("P", "s.ddd.json"),
    "s.ddd.json": {"sections": [{"section": ".bad", "alignment": 4}]},
}

# A project whose only sections file is truncated the way an editor leaves one being typed into.
# Named `places.ddd.json` so that its kind cannot be guessed from its name either.
HALF_WRITTEN_SECTIONS = {
    "p.ddd.json": project("P", "places.ddd.json", "a.ddd.json"),
    "places.ddd.json": '{"sections": [{"section": "',
    "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
}

# A stray sections.ddd.json beside the project description, naming nothing the project includes.
STRAY_SECTIONS_FILE = {
    "p.ddd.json": project("P", "a.ddd.json"),
    "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
    "sections.ddd.json": "not a file `add` wrote",
}

# A vocabulary whose `keys` are deliberately out of alphabetical order, for the two tests that ask
# which table `_required_keys` reads the order off. Every real vocabulary happens to draw its keys
# alphabetically - a section's `access`, `alignment`, `description` - so over `SECTIONS` alone the
# panel's order and `sorted(SECTIONS.required)` are the same list, and neither test could say which
# of the two it was seeing. Here they disagree on every position.
#
# Six keys rather than a section's three for a second reason: an order read off a set would change
# with the interpreter's hash seed, and the more keys, the fewer the seeds under which it happens to
# be the order asked - a set of two strings falls into sorted order under about half of them.
#
# Nothing about this descriptor describes a real vocabulary; `judge` covers every key only because
# `Vocabulary.__post_init__` refuses a descriptor whose tables disagree.
WIDE_KEYS: Final = ("f", "d", "b", "e", "a", "c")
WIDE: Final = dataclasses.replace(
    SECTIONS,
    keys=(*WIDE_KEYS, "description"),
    required=frozenset(WIDE_KEYS),
    judge=dict.fromkeys((*WIDE_KEYS, "description"), SECTIONS.judge["description"]),
)

# A consumer restating the producer's `section`, which is `consumer-storage`: a key only the
# component producing a variable may state, filed at the same `definition.section` pointer the
# section's own three checks are filed at. `.ram` is read-write so no `section-access` fires
# beside it, leaving one finding in the project that names a section and is not about it.
CONSUMER_PLACES = {
    "p.ddd.json": project("P", "s.ddd.json", "a.ddd.json", "b.ddd.json"),
    "s.ddd.json": {"sections": [{"section": ".ram", "access": "read-write", "alignment": 4}]},
    "a.ddd.json": component("A", declare("output", "Gain", section=".ram")),
    "b.ddd.json": component("B", declare("input", "Gain", section=".ram")),
}

# A definition placed in a section no file declares, which is what `unknown-section` reports and
# the one route a reader follows to an add form rather than to a panel.
PLACED_NOWHERE = {
    "p.ddd.json": project("P", "s.ddd.json", "a.ddd.json"),
    "s.ddd.json": {"sections": [{"section": ".calib", "access": "read-only", "alignment": 4}]},
    "a.ddd.json": component("A", declare("output", "Gain", section=".nvm")),
}

# The two shapes that name a raster, on one raster: a component's own default and a definition's
# own key. The shipped example has both shapes but not on one entry - its pump defaults to `10ms`
# and measures `PumpSpeed` in `1ms` - so a panel listing both in one answer needs this tree.
MEASURED_TWICE = {
    "p.ddd.json": project("P", "r.ddd.json", "a.ddd.json"),
    "r.ddd.json": {"rasters": [{"raster": "10ms", "event": 1, "cycle": "10ms"}]},
    "a.ddd.json": component("A", declare("output", "X", raster="10ms"), raster="10ms"),
}

# A raster stating no `cycle` at all, which the model permits and gives no default for: every
# raster examples/vocabulary declares states one, so the key the panel reads as prose is never
# empty there.
NO_CYCLE = {
    "p.ddd.json": project("P", "r.ddd.json", "a.ddd.json"),
    "r.ddd.json": {"rasters": [{"raster": "20ms", "event": 2}]},
    "a.ddd.json": component("A", declare("output", "X", raster="20ms")),
}

# One name declared twice, which the loader reports as `duplicate-raster` - filed at the second
# entry and again at the first, which is the copy the first entry's panel lists.
DECLARED_TWICE = {
    "p.ddd.json": project("P", "r.ddd.json"),
    "r.ddd.json": {"rasters": [{"raster": "10ms", "event": 1}, {"raster": "10ms", "event": 2}]},
}

# A definition measured in a raster no file declares, which is what `unknown-raster` reports and
# the one route a reader follows to an add form rather than to a panel.
MEASURED_NOWHERE = {
    "p.ddd.json": project("P", "r.ddd.json", "a.ddd.json"),
    "r.ddd.json": {"rasters": [{"raster": "10ms", "event": 1, "cycle": "10ms"}]},
    "a.ddd.json": component("A", declare("output", "X", raster="50ms")),
}

# A consumer restating the producer's `raster`, which is `consumer-raster`: a key only the
# component producing a variable may state, filed at the same `definition.raster` pointer
# `unknown-raster` is filed at. The raster's copy of CONSUMER_PLACES above.
CONSUMER_MEASURES = {
    "p.ddd.json": project("P", "r.ddd.json", "a.ddd.json", "b.ddd.json"),
    "r.ddd.json": {"rasters": [{"raster": "10ms", "event": 1, "cycle": "10ms"}]},
    "a.ddd.json": component("A", declare("output", "X", raster="10ms")),
    "b.ddd.json": component("B", declare("input", "X", raster="10ms")),
}

# A calibration object stating a raster, which is `raster-kind`: the third check filed at
# `definition.raster` and the second of the two that are about the declaration, not the raster.
CALIBRATION_MEASURED = {
    "p.ddd.json": project("P", "r.ddd.json", "a.ddd.json"),
    "r.ddd.json": {"rasters": [{"raster": "10ms", "event": 1, "cycle": "10ms"}]},
    "a.ddd.json": component(
        "A", declare("output", "Gain", kind="parameter", init=1, raster="10ms")
    ),
}

# A rasters file whose one entry fails the format - no `event` - so the project as a whole still
# opens and this one file does not: measured, `built` is not `None` and `r.ddd.json` is in both
# `revision.files` (not loaded) and `vocabulary_project(..., "rasters", ...).files`, the sections
# fixture's own case at the third vocabulary.
UNREADABLE_RASTERS = {
    "p.ddd.json": project("P", "r.ddd.json"),
    "r.ddd.json": {"rasters": [{"raster": "50ms"}]},
}

# One raster and nothing else in the list, so removing it leaves `"rasters": []`, a file that loads,
# as `"sections": []` does.
SOLE_RASTER_IN_A_FILE = {
    "p.ddd.json": project("P", "r.ddd.json"),
    "r.ddd.json": {"rasters": [{"raster": "10ms", "event": 1}]},
}


def never_waited(after: int, timeout: float) -> None:
    """``Session.wait`` for a test of an answer given at once: waiting at all fails it."""
    raise AssertionError(f"waited for a version past {after}")


def opened(tmp_path: Path, files: dict[str, object]) -> Api:
    write_tree(tmp_path, files)
    session = Session(tmp_path)
    session.open(tmp_path / "p.ddd.json")
    return Api(session, tmp_path / "p.ddd.json", wait_seconds=0.05)


def opened_example(tmp_path: Path, example: str, description: str) -> Api:
    """``ddd gui`` over a copy of one of the shipped examples, so the test may edit it."""
    shutil.copytree(EXAMPLES / example, tmp_path / example)
    session = Session(tmp_path / example)
    session.open(tmp_path / example / description)
    return Api(session, tmp_path / example / description, wait_seconds=0.05)


def unloaded(tmp_path: Path) -> Api:
    """A project the analysis could not read at all, so its revision has no index."""
    api = opened(tmp_path, {"p.ddd.json": {"project": {"name": "P", "includes": 3}}})
    assert api.session.revision is not None
    assert api.session.revision.index is None
    return api


def posix(root: Path, name: str) -> str:
    return (root / name).resolve().as_posix()


def picked(body: dict[str, Any]) -> dict[str, Any]:
    """What the unit picker reads of ``GET /api/units``: the Units tab's rows and adoption left
    out, which the tests of the tab assert on their own."""
    return {key: body[key] for key in ("revision", "vocabulary", "used")}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    write_tree(
        tmp_path,
        {
            "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
            "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
            "b.ddd.json": component("B", declare("input", "Speed", unit="rpm")),
            "other/q.ddd.json": project("Q"),
        },
    )
    return tmp_path


@pytest.fixture
def api(root: Path) -> Api:
    session = Session(root)
    session.open(root / "p.ddd.json")
    return Api(session, root / "p.ddd.json", wait_seconds=0.05)


def get(api: Api, path: str, /, **query: str) -> Reply:
    # positional-only: a call passing path=... as part of ?path=... (the /api/file query) would
    # otherwise collide with this path, the url being requested.
    return api.handle("GET", path, {key: [value] for key, value in query.items()}, None)


def every_finding(api: Api) -> list[dict[str, Any]]:
    """Every finding of the newest revision, in the Findings tab's order, each without its
    ``key``."""
    return [
        {name: value for name, value in listed.items() if name != "key"}
        for listed in get(api, "/api/findings").body["findings"]
    ]


def post(api: Api, path: str, body: object) -> Reply:
    raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
    return api.handle("POST", path, {}, raw)


def nested(depth: int) -> list[Any]:
    """Lists ``depth`` levels deep, the innermost one empty: ``[]`` is one level, ``[[]]`` two."""
    value: list[Any] = []
    for _ in range(depth - 1):
        value = [value]
    return value


def around(depth: int) -> Any:
    """A number under lists, ``depth`` levels deep as pydantic-core counts them - the number at the
    bottom one of them: ``0`` is one level, ``[0]`` two."""
    value: Any = 0
    for _ in range(depth - 1):
        value = [value]
    return value


def block(depth: int) -> dict[str, Any]:
    """An extension block ``depth`` levels deep, itself the first of them: lists under ``v``."""
    return {"v": nested(depth - 1)}


def carried(tmp_path: Path, files: dict[str, object]) -> Api:
    """``ddd gui`` over ``files``, whose project's one build ignores ``unknown-extension``: a
    block no plugin owns is then carried into the dictionary as it is written, as a project
    relaxing that check asks for."""
    write_tree(tmp_path, files)
    build_record(tmp_path, tmp_path / "p.ddd.json", severity=["unknown-extension=ignore"])
    session = Session(tmp_path)
    session.open(tmp_path / "p.ddd.json")
    return Api(session, tmp_path / "p.ddd.json", wait_seconds=0.05)


def unit_edit(
    api: Api, root: Path, unit: str, name: str = "b.ddd.json", label: str = "the unit of Speed"
) -> dict:
    target = root / name
    return {
        "changes": [
            {
                "file": target.as_posix(),
                "fingerprint": fingerprint(target.read_bytes()),
                "operations": [{"op": "set", "pointer": UNIT, "raw": json.dumps(unit)}],
            }
        ],
        "label": label,
    }


def too_long(name: str, length: int) -> str:
    """The whole refusal of a name ``length`` bytes long, opening with ``name``: the file's path,
    as the edit names the file, or its name, as the plan of a new file does."""
    return (
        f"{name} cannot be created: its name is {length} bytes long, and a name is at most "
        f"{LONGEST_NAME} - the file is staged under the name, a dot, 8 hexadecimal digits of its "
        "own and '.ddd-staging' first, and ext4 takes a name of at most 255 bytes, NTFS one of at "
        "most 255 UTF-16 units, which 255 bytes never exceed"
    )


def a_device(name: str, device: str) -> str:
    """The whole refusal of a name Windows reads as ``device``, opening with ``name``, as
    :func:`too_long` opens."""
    return (
        f"{name} cannot be created: Windows reads its name as the device {device}, which it would "
        "open instead of a file"
    )


def asked_about(monkeypatch: pytest.MonkeyPatch, name: str) -> list[str]:
    """The questions the file system is asked from here on about a path ending in ``name``, by
    the function it is asked through: six of ``os``'s - ``stat``, ``lstat``, ``open``, ``readlink``,
    ``scandir`` and ``listdir`` - six of ``os.path``'s, ``realpath`` among them, which
    ``Path.resolve`` asks on every system, and ``io.open``, which ``pathlib`` opens a file by -
    each swapped for one recording the path before it answers. Not every way there is to ask:
    the ways an edit and the plan of a new file take."""
    asked: list[str] = []

    def record(where: Any, function: str) -> None:
        answer = getattr(where, function)

        def recorded(place: Any, *args: Any, **kwargs: Any) -> Any:
            spelled = isinstance(place, str | bytes | os.PathLike)
            if spelled and os.fsdecode(os.fspath(place)).endswith(name):
                asked.append(f"{where.__name__}.{function}")
            return answer(place, *args, **kwargs)

        monkeypatch.setattr(where, function, recorded)

    for function in ("stat", "lstat", "open", "readlink", "scandir", "listdir"):
        record(os, function)
    for function in ("realpath", "exists", "lexists", "isfile", "isdir", "islink"):
        record(os.path, function)
    record(io, "open")
    return asked


def creating(root: Path, name: str) -> dict[str, Any]:
    """An edit creating a units file called ``name`` beside ``root``'s project, whose includes
    name it in the same edit - the one shape an edit may create a file in."""
    described = root / "p.ddd.json"
    return {
        "changes": [
            {
                "file": (root / name).as_posix(),
                "fingerprint": None,
                "operations": [{"op": "set", "pointer": "", "raw": '{"units": ["rpm"]}'}],
            },
            {
                "file": described.as_posix(),
                "fingerprint": fingerprint(described.read_bytes()),
                "operations": [
                    {"op": "insert", "pointer": "project.includes[2]", "raw": json.dumps(name)}
                ],
            },
        ],
        "label": "the vocabulary adopted",
    }


class TestRoutes:
    def test_an_unknown_path_is_not_found(self, api: Api) -> None:
        assert get(api, "/api/nothing") == Reply(
            404, {"error": "not-found", "message": "/api/nothing is not part of the api"}
        )

    def test_a_known_path_with_the_wrong_method_is_refused(self, api: Api) -> None:
        reply = api.handle("POST", "/api/state", {}, b"{}")
        assert (reply.status, reply.body["error"]) == (405, "method-not-allowed")

    def test_a_path_taking_two_methods_names_both_in_the_order_they_are_routed(
        self, api: Api
    ) -> None:
        assert api.handle("PUT", "/api/undo", {}, None) == Reply(
            405, {"error": "method-not-allowed", "message": "/api/undo takes GET or POST"}
        )


class TestTheRouteTable:
    """One record a route, in the order the api has always listed them, each saying what it
    does besides answering."""

    def test_every_route_of_the_api_is_listed_once_in_its_order(self) -> None:
        assert [(route.method, route.path) for route in ROUTES] == [
            ("GET", "/api/session"),
            ("GET", "/api/projects"),
            ("POST", "/api/open"),
            ("GET", "/api/state"),
            ("GET", "/api/findings"),
            ("GET", "/api/file"),
            ("GET", "/api/component"),
            ("GET", "/api/dictionary"),
            ("GET", "/api/graph"),
            ("GET", "/api/checks"),
            ("POST", "/api/edit"),
            ("GET", "/api/undo"),
            ("POST", "/api/undo"),
            ("GET", "/api/variable"),
            ("GET", "/api/names"),
            ("GET", "/api/units"),
            ("GET", "/api/settle"),
            ("GET", "/api/fix"),
            ("GET", "/api/unit"),
            ("GET", "/api/unit-plan"),
            ("GET", "/api/types"),
            ("GET", "/api/type"),
            ("GET", "/api/type-plan"),
            ("GET", "/api/shared"),
            ("GET", "/api/constant"),
            ("GET", "/api/constant-plan"),
            ("GET", "/api/section"),
            ("GET", "/api/section-plan"),
            ("GET", "/api/raster"),
            ("GET", "/api/raster-plan"),
            ("GET", "/api/files"),
            ("GET", "/api/files-plan"),
            ("GET", "/api/declarable"),
            ("GET", "/api/declaration-plan"),
            ("GET", "/api/description-plan"),
            ("GET", "/api/values"),
            ("GET", "/api/value-plan"),
            ("GET", "/api/cells-plan"),
            ("GET", "/api/values-plan"),
            ("GET", "/api/compare"),
        ]

    def test_what_each_route_does_besides_answering(self) -> None:
        """A route not listed here does none of the four. Plugin code runs where a route's
        answer, or the analysis it asks for, analyses a project: one opened, an edit's or an
        undo's, a baseline compared, and the files plan's judgement of the project with its
        includes changed."""
        assert {
            (route.method, route.path): route.policy for route in ROUTES if route.policy != Policy()
        } == {
            ("POST", "/api/open"): Policy(opens=True, runs_plugins=True),
            ("GET", "/api/state"): Policy(waits=True),
            ("POST", "/api/edit"): Policy(writes=True, runs_plugins=True),
            ("POST", "/api/undo"): Policy(writes=True, runs_plugins=True),
            ("GET", "/api/files-plan"): Policy(runs_plugins=True),
            ("GET", "/api/compare"): Policy(runs_plugins=True),
        }
        assert Policy() == Policy(writes=False, opens=False, runs_plugins=False, waits=False)

    def test_a_route_is_called_by_its_path_s_last_segment(self) -> None:
        """How its sentences name it: ``findings``, ``unit-plan``."""
        assert [route.name for route in ROUTES] == [
            route.path.removeprefix("/api/") for route in ROUTES
        ]

    def test_every_query_model_is_published_to_the_page(self) -> None:
        """The page's own types are generated from what the contract publishes, so a query
        model left out of it would leave the page building that query unchecked."""
        published = {model for model, _ in contract._ENDPOINTS}
        assert {route.query for route in ROUTES} <= published

    def test_only_a_post_takes_a_body(self) -> None:
        assert {route.path for route in ROUTES if route.body is not None} == {
            "/api/open",
            "/api/edit",
            "/api/undo",
        }
        assert all(route.method == "POST" for route in ROUTES if route.body is not None)


class TestEveryPlanIsAnsweredOneWay:
    """What a route answers of a plan, and of an edit engine's refusal, is written once: copied into
    each route, each copy would drift from its neighbours, and a route added would copy the one
    beside it. Read off the api's own source, which is where a copy would come back."""

    TREE: Final = ast.parse(Path(api_module.__file__).read_text(encoding="utf-8"))

    def test_the_status_an_edit_refusal_is_answered_with_is_decided_once(self) -> None:
        """Which of the engine's refusals a page can act on, ``409``, and which are the server's
        own failure, ``500``, is asked of :data:`~ddd.gui.api.REFUSALS` in one place."""
        asked = [
            node.lineno
            for node in ast.walk(self.TREE)
            if isinstance(node, ast.Name)
            and node.id == "REFUSALS"
            and isinstance(node.ctx, ast.Load)
        ]
        assert len(asked) == 1, f"the edit refusals are mapped to a status at lines {asked}"

    def test_a_plan_s_reply_is_made_in_one_place(self) -> None:
        """Every plan route but the Files tab's, whose reply says more, answers ``PlanReply``
        through one function."""
        made = [
            node.lineno
            for node in ast.walk(self.TREE)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "PlanReply"
        ]
        assert len(made) == 1, f"a plan's reply is made at lines {made}"


class TestAPlanChangingNoLineIsAnsweredWithItsFile:
    """A plan of the unit, type, shared and declaration routes keeps, in its reply, a file its edit
    leaves as it was, where the value and description routes leave it out. Which way each route
    answers is the route's own, and a route moved to the other way answers a page something
    different: the Types tab plans a row's current value at each keystroke."""

    @pytest.mark.parametrize(
        ("example", "project_file", "route", "query", "file"),
        [
            (
                "vocabulary",
                "project.ddd.json",
                "/api/unit-plan",
                {
                    "action": "describe",
                    "unit": "rpm",
                    "description": "rotational speed, revolutions per minute",
                },
                "units.ddd.json",
            ),
            (
                "structures",
                "project.ddd.json",
                "/api/type-plan",
                {
                    "action": "set",
                    "name": "Temperature_t",
                    "key": "description",
                    "raw": '"A temperature as every component of this project agrees to see it"',
                },
                "types.ddd.json",
            ),
            (
                "vocabulary",
                "project.ddd.json",
                "/api/constant-plan",
                {
                    "action": "set",
                    "name": "TREND_SAMPLES",
                    "key": "description",
                    "raw": '"sample slots of a pressure trend buffer, '
                    'a device wide size no single component owns"',
                },
                "constants.ddd.json",
            ),
            (
                "vocabulary",
                "project.ddd.json",
                "/api/section-plan",
                {
                    "action": "set",
                    "name": ".calib",
                    "key": "description",
                    "raw": '"calibration flash, tool writable through the emulation overlay"',
                },
                "sections.ddd.json",
            ),
            (
                "vocabulary",
                "project.ddd.json",
                "/api/raster-plan",
                {
                    "action": "set",
                    "name": "10ms",
                    "key": "description",
                    "raw": '"control task"',
                },
                "rasters.ddd.json",
            ),
        ],
        ids=["unit", "type", "constant", "section", "raster"],
    )
    def test_the_route_answers_the_file_with_one_operation_and_no_hunk(
        self,
        tmp_path: Path,
        example: str,
        project_file: str,
        route: str,
        query: dict[str, str],
        file: str,
    ) -> None:
        """A description set to the text it already has: the route answers 200 with that file,
        its one operation and ``hunks: []``, where the value and description routes answer a
        plan of no change."""
        api, _ = copied(tmp_path, example, project_file)
        reply = get(api, route, **query)
        assert reply.status == 200
        [change] = reply.body["changes"]
        assert Path(change["file"]).name == file
        assert len(change["operations"]) == 1
        assert change["hunks"] == []


class TestTheQueryIsReadOnce:
    """Every request's query read once, one value a key, through the route's own model, before
    the route is asked anything: a key given twice and a key the route does not take are
    refused, by the route's name."""

    @pytest.fixture
    def demo(self, tmp_path: Path) -> Api:
        """``ddd gui``'s api over a copy of examples/demo, which declares both ``ValueA`` and
        ``ValueB``: neither name is refused for what it means."""
        api, _ = copied(tmp_path, "demo", "demo.ddd.json")
        return api

    def test_a_key_given_twice_is_refused(self, demo: Api) -> None:
        reply = demo.handle("GET", "/api/variable", {"name": ["ValueA", "ValueB"]}, None)
        assert reply == Reply(
            400, {"error": "bad-request", "message": "variable takes ?name= once"}
        )

    def test_a_key_the_route_does_not_take_is_refused(self, demo: Api) -> None:
        reply = demo.handle("GET", "/api/variable", {"name": ["ValueA"], "x": ["1"]}, None)
        assert reply == Reply(400, {"error": "bad-request", "message": "variable takes no ?x="})

    def test_a_route_with_no_query_refuses_one(self, demo: Api) -> None:
        reply = demo.handle("GET", "/api/session", {"x": ["1"]}, None)
        assert reply == Reply(400, {"error": "bad-request", "message": "session takes no ?x="})

    def test_the_first_key_given_twice_is_the_one_named(self, demo: Api) -> None:
        reply = demo.handle(
            "GET",
            "/api/findings",
            {"limit": ["1"], "offset": ["0", "1"], "check": ["a", "b"]},
            None,
        )
        assert reply == Reply(
            400, {"error": "bad-request", "message": "findings takes ?offset= once"}
        )

    def test_the_values_read_once_are_what_the_route_answers_from(self, demo: Api) -> None:
        reply = demo.handle("GET", "/api/variable", {"name": ["ValueB"]}, None)
        assert (reply.status, reply.body["name"]) == (200, "ValueB")


class TestPathsAreReadAgainstWhatIsServed:
    """A network path is a path like any other where it names one under a directory ``ddd gui``
    serves - the directory it was started in, on a mapped drive Windows resolves to its network
    path - and refused anywhere else, before anything resolves it. Spelt as strings: these tests
    never ask a path of the platform, nor touch the network."""

    def test_with_no_project_open_a_path_is_read_against_the_root(self, tmp_path: Path) -> None:
        api = Api(Session(tmp_path))
        api.session.root = PurePosixPath("//server/share/p")
        under = api.handle("GET", "/api/file", {"path": ["//server/share/p/a.ddd.json"]}, None)
        assert (under.status, under.body["error"]) == (409, "no-project")
        outside = api.handle("GET", "/api/file", {"path": ["//server/share/q/a.ddd.json"]}, None)
        assert outside == Reply(
            400, {"error": "bad-request", "message": "file takes ?path= as a file's path"}
        )

    def test_a_body_s_path_is_read_against_the_same(self, tmp_path: Path) -> None:
        api = Api(Session(tmp_path))
        api.session.root = PurePosixPath("//server/share/p")

        def edited(file: str) -> Reply:
            change = {
                "file": file,
                "fingerprint": "x",
                "operations": [{"op": "remove", "pointer": "a"}],
            }
            return post(api, "/api/edit", {"changes": [change], "label": "x"})

        under = edited("//server/share/p/a.ddd.json")
        assert (under.status, under.body["error"]) == (409, "no-project")
        assert edited("//server/share/q/a.ddd.json") == Reply(
            400, {"error": "bad-request", "message": "changes[0].file: edit takes a file's path"}
        )

    def test_with_a_revision_a_path_is_read_against_every_directory_it_serves(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A project the analysis could not read answers 409 before anything resolves the
        baseline it was asked to compare against: what reaches that 409 was taken by the
        query."""
        api = unloaded(tmp_path)
        revision = api.session.revision
        assert revision is not None
        served = (*revision.served, PurePosixPath("//server/share/p"))
        monkeypatch.setattr(api.session, "_revision", dataclasses.replace(revision, served=served))
        under = get(api, "/api/compare", baseline="//server/share/p/baseline.json")
        assert (under.status, under.body["error"]) == (409, "unreadable")
        assert get(api, "/api/compare", baseline="//server/share/q/baseline.json") == Reply(
            400,
            {
                "error": "bad-request",
                "message": "the baseline '//server/share/q/baseline.json' is outside the directory "
                f"ddd gui was started in, '{tmp_path.resolve().as_posix()}'",
            },
        )

    @pytest.mark.parametrize(
        ("baseline", "named"),
        [
            ("//server/share/baseline.json", "//server/share/baseline.json"),
            ("\\\\server\\share\\baseline.json", "\\\\server\\share\\baseline.json"),
            ('"\\\\server\\share\\baseline.json"', "\\\\server\\share\\baseline.json"),
        ],
        ids=["forward", "backward", "in-quotes"],
    )
    def test_a_network_baseline_outside_is_refused_in_compare_s_words_before_it_is_resolved(
        self,
        api: Api,
        root: Path,
        baseline: str,
        named: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Named without the quotes it was copied with, which come off first."""

        def resolving(self: Path, *args: object, **kwargs: object) -> Path:
            raise AssertionError(f"{self} was resolved")

        monkeypatch.setattr(Path, "resolve", resolving)
        assert get(api, "/api/compare", baseline=baseline) == Reply(
            400,
            {
                "error": "bad-request",
                "message": f"the baseline '{named}' is outside the directory ddd gui was started "
                f"in, '{api.session.root.as_posix()}'",
            },
        )


class TestNoMalformedValueIsA500:
    """A route whose query is plain, and a NUL in a body's path, are each answered as the refusal
    it is, in the route's own words. And a body nested too deep is refused by pydantic's own
    parser."""

    def test_a_file_filter_holding_a_nul_is_refused(self, api: Api, root: Path) -> None:
        reply = get(api, "/api/findings", file=f"{posix(root, 'a.ddd.json')}\x00")
        assert reply == Reply(
            400, {"error": "bad-request", "message": "findings takes ?file= as a file's path"}
        )

    @pytest.mark.parametrize(
        ("key", "sentence"),
        [
            ("offset", "findings takes ?offset= as a whole number from 0"),
            ("limit", "findings takes ?limit= as a whole number from 1"),
        ],
    )
    def test_a_page_of_more_digits_than_a_number_holds_is_refused_as_any_other_is(
        self, api: Api, key: str, sentence: str
    ) -> None:
        reply = get(api, "/api/findings", **{key: "1" * 4301})
        assert reply == Reply(400, {"error": "bad-request", "message": sentence})

    def test_a_version_of_more_digits_than_a_number_holds_is_answered_at_once(
        self, api: Api, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """As a version that is not a number is: nothing is waited for."""
        monkeypatch.setattr(api.session, "wait", never_waited)
        reply = get(api, "/api/state", after="1" * 4301)
        assert (reply.status, reply.body["revision"]) == (200, 1)

    def test_a_file_path_holding_a_nul_is_refused(self, api: Api, root: Path) -> None:
        reply = get(api, "/api/file", path=f"{posix(root, 'a.ddd.json')}\x00")
        assert reply == Reply(
            400, {"error": "bad-request", "message": "file takes ?path= as a file's path"}
        )

    def test_a_value_nested_three_thousand_deep_is_refused_in_parse_raws_words(
        self, api: Api
    ) -> None:
        raw = "[" * 3000 + "]" * 3000
        reply = get(api, "/api/settle", name="Speed", key="unit", raw=raw)
        assert reply == Reply(
            400,
            {
                "error": "bad-request",
                "message": f"{raw!r} is not one json value: the json is nested too deeply to read",
            },
        )

    def test_a_project_to_open_named_with_a_nul_is_refused(self, api: Api, root: Path) -> None:
        reply = post(api, "/api/open", {"path": f"{posix(root, 'p.ddd.json')}\x00"})
        assert reply == Reply(
            400, {"error": "bad-request", "message": "path: open takes a project's path"}
        )

    def test_an_edit_of_a_file_named_with_a_nul_is_refused(self, api: Api, root: Path) -> None:
        edit = unit_edit(api, root, "Hz")
        edit["changes"][0]["file"] += "\x00"
        reply = post(api, "/api/edit", edit)
        assert reply == Reply(
            400, {"error": "bad-request", "message": "changes[0].file: edit takes a file's path"}
        )

    def test_a_body_nested_three_thousand_deep_is_refused_at_the_parsers_own_limit(
        self, api: Api
    ) -> None:
        """Json in a body keeps pydantic's own limit on depth, which refuses the request whole,
        never a ``RecursionError``."""
        body = ('{"changes": ' + "[" * 3000 + "]" * 3000 + ', "label": "x"}').encode("utf-8")
        assert api.handle("POST", "/api/edit", {}, body) == Reply(
            400,
            {
                "error": "bad-request",
                "message": "Invalid JSON: recursion limit exceeded at line 1 column 213",
            },
        )


@pytest.fixture(params=["a-loop-of-links", "a-resolve-that-raises"])
def unresolvable(
    request: pytest.FixtureRequest, root: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """A directory under ``root`` no path through which resolves: two links naming each other,
    which python 3.12's ``Path.resolve`` raises ``RuntimeError`` on and 3.13's walks past; or a
    ``resolve`` raising that error for every path through it, on every python, as one through a
    loop raised on 3.12 - and as Windows raises ``OSError`` for an error its walk does not list."""
    directory = root / "loop"
    if request.param == "a-loop-of-links":
        looped(directory, root / "pool")
        return directory
    resolve = Path.resolve

    def refusing(path: Path) -> Path:
        if directory.name in path.parts:
            raise RuntimeError(f"Symlink loop from {str(path)!r}")
        return resolve(path)

    monkeypatch.setattr(Path, "resolve", refusing)
    return directory


def unreadable_baseline(baseline: str) -> str:
    """``GET /api/compare``'s refusal of ``baseline``, a path through :func:`unresolvable`'s
    directory, as this python names it: where ``resolve`` raises, the path as given; where it walks
    past the loop, the path it resolved to, which opening then refuses. Neither says the error
    after it, the system's own words."""
    path = Path(baseline)
    try:
        resolved = path.resolve()
    except RuntimeError:
        return f"the baseline '{path.as_posix()}' is unreadable"
    with pytest.raises(OSError):
        resolved.open("rb")
    return f"the baseline '{resolved.as_posix()}' is unreadable"


class TestAPathThatWillNotResolve:
    """Every route that takes a path, given one through a loop of links: answered as a path that
    names nothing of the project, never ``500``. Each resolves it as the loader does
    (:func:`ddd.paths.resolve_path`), which hands back a path it cannot resolve as given; on
    python 3.12 ``Path.resolve`` itself raised ``RuntimeError`` there, and every one of these
    answered ``500`` with a traceback. On 3.13 and later the loop is walked past and these pass
    either way - the raising ``resolve`` is what holds each route to it on every python."""

    def test_a_file_is_not_one_of_the_project(self, api: Api, unresolvable: Path) -> None:
        looping = (unresolvable / "p.ddd.json").as_posix()
        assert get(api, "/api/file", path=looping) == Reply(
            404,
            {
                "error": "not-found",
                "message": f"{looping} is not a description file of the open project",
            },
        )

    def test_its_findings_are_none(self, api: Api, unresolvable: Path) -> None:
        looping = (unresolvable / "p.ddd.json").as_posix()
        assert get(api, "/api/findings", file=looping) == Reply(
            200, {"revision": 1, "total": 0, "offset": 0, "findings": []}
        )

    def test_a_fix_is_of_no_file_of_the_project(self, api: Api, unresolvable: Path) -> None:
        looping = (unresolvable / "p.ddd.json").as_posix()
        reply = get(api, "/api/fix", file=looping, pointer="", check="unknown-unit")
        assert reply == Reply(
            404, {"error": "not-found", "message": f"{looping} is not a file of the open project"}
        )

    @pytest.mark.parametrize(
        ("route", "query"),
        [
            ("/api/declarable", {}),
            ("/api/declaration-plan", {"action": "read", "name": "Speed", "scope": "local"}),
            ("/api/component", {}),
        ],
        ids=["declarable", "declaration-plan", "component"],
    )
    def test_a_component_is_not_one_of_the_project(
        self, api: Api, unresolvable: Path, route: str, query: dict[str, str]
    ) -> None:
        looping = (unresolvable / "p.ddd.json").as_posix()
        assert get(api, route, file=looping, **query) == Reply(
            404,
            {
                "error": "not-found",
                "message": f"{looping} is not a description file of the open project",
            },
        )

    def test_a_file_to_add_names_no_file(self, api: Api, unresolvable: Path) -> None:
        looping = (unresolvable / "p.ddd.json").as_posix()
        assert get(api, "/api/files-plan", action="add", path=looping) == Reply(
            404,
            {
                "error": "not-found",
                "message": f"{looping} names no file; a file not there yet is created, not added",
            },
        )

    def test_a_file_to_remove_is_no_row(self, api: Api, unresolvable: Path) -> None:
        looping = (unresolvable / "p.ddd.json").as_posix()
        assert get(api, "/api/files-plan", action="remove", path=looping) == Reply(
            404,
            {
                "error": "not-found",
                "message": "no entry of p.ddd.json's includes names p.ddd.json, and none of its "
                "patterns matches it",
            },
        )

    def test_a_baseline_is_unreadable(self, api: Api, unresolvable: Path) -> None:
        looping = (unresolvable / "p.ddd.json").as_posix()
        assert get(api, "/api/compare", baseline=looping) == Reply(
            400, {"error": "bad-request", "message": unreadable_baseline(looping)}
        )

    def test_a_project_to_open_is_not_one_found_here(self, api: Api, unresolvable: Path) -> None:
        looping = (unresolvable / "p.ddd.json").as_posix()
        assert post(api, "/api/open", {"path": looping}) == Reply(
            404, {"error": "not-found", "message": f"{looping} is not a project found here"}
        )

    def test_a_file_to_edit_is_not_one_of_the_project(
        self, api: Api, root: Path, unresolvable: Path
    ) -> None:
        looping = (unresolvable / "p.ddd.json").as_posix()
        edit = creating(root, "units.ddd.json")
        changed = edit["changes"][1]
        changed["file"] = looping
        assert post(api, "/api/edit", {"changes": [changed], "label": "x"}) == Reply(
            404,
            {
                "error": "not-found",
                "message": f"{looping} is not a description file of the open project",
            },
        )

    def test_a_file_to_create_beside_it_is_created_beside_no_description_the_edit_changes(
        self, api: Api, root: Path, unresolvable: Path
    ) -> None:
        """The created file confined first, its fellow changes each resolved to find the
        description that includes it: the one through the loop is that description nowhere."""
        edit = creating(root, "units.ddd.json")
        edit["changes"][1]["file"] = (unresolvable / "p.ddd.json").as_posix()
        assert post(api, "/api/edit", edit) == Reply(
            409,
            {
                "error": "invalid",
                "message": f"{root / 'units.ddd.json'} can be created only beside p.ddd.json, "
                "by an edit that adds it to the includes there",
            },
        )
        assert not (root / "units.ddd.json").exists()


class TestAPathNamingADevice:
    """Where a device is opened for its name - on Windows, in whatever directory the name is
    written - a path a request names holding one, in any of its names, is refused ``400`` in its
    route's own words before anything looks it up: resolving it asks the system about each
    directory along the way, and opening a serial port can reset the board on it. Read here
    where a device is opened (``ddd.gui.queries._OPENS_DEVICES``), on every system; elsewhere
    such a name is a file or a directory like any other."""

    @pytest.fixture(autouse=True)
    def opening(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(queries_module, "_OPENS_DEVICES", True)

    @pytest.mark.parametrize(
        ("route", "key", "query", "said"),
        [
            ("/api/file", "path", {}, "file takes ?path= as a file's path"),
            ("/api/component", "file", {}, "component takes ?file= as a file's path"),
            ("/api/findings", "file", {}, "findings takes ?file= as a file's path"),
            (
                "/api/fix",
                "file",
                {"pointer": "", "check": "unknown-unit"},
                "fix takes ?file= as a file's path",
            ),
            ("/api/declarable", "file", {}, "declarable takes ?file= as a file's path"),
            (
                "/api/declaration-plan",
                "file",
                {"action": "read", "name": "Speed", "scope": "local"},
                "read takes ?file= as a file's path",
            ),
            ("/api/files-plan", "path", {"action": "add"}, "add takes ?path= as a file's path"),
            ("/api/files-plan", "path", {"action": "remove"}, "remove takes ?path= as a row's key"),
            ("/api/compare", "baseline", {}, "compare takes ?baseline= as a file's path"),
        ],
        ids=[
            "file",
            "component",
            "findings",
            "fix",
            "declarable",
            "declaration-plan",
            "files-plan-add",
            "files-plan-remove",
            "compare",
        ],
    )
    def test_a_query_naming_one_is_refused_before_it_is_looked_up(
        self,
        api: Api,
        root: Path,
        monkeypatch: pytest.MonkeyPatch,
        route: str,
        key: str,
        query: dict[str, str],
        said: str,
    ) -> None:
        asked = asked_about(monkeypatch, "COM1")
        reply = get(api, route, **{key: (root / "COM1" / "a.ddd.json").as_posix()}, **query)
        assert reply == Reply(400, {"error": "bad-request", "message": said})
        assert asked == []

    def test_a_project_to_open_naming_one_is_refused_before_it_is_looked_up(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked = asked_about(monkeypatch, "COM1")
        reply = post(api, "/api/open", {"path": (root / "COM1" / "p.ddd.json").as_posix()})
        assert reply == Reply(
            400, {"error": "bad-request", "message": "path: open takes a project's path"}
        )
        assert asked == []

    def test_a_file_to_create_under_a_devices_name_is_refused_before_it_is_looked_up(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Before the session judges the name it would create (``uncreatable``), which answers
        such a name ``409`` where no device is opened for it."""
        request = creating(root, "COM1.ddd.json")
        before = contents(root)
        asked = asked_about(monkeypatch, "COM1.ddd.json")
        assert post(api, "/api/edit", request) == Reply(
            400, {"error": "bad-request", "message": "changes[0].file: edit takes a file's path"}
        )
        assert asked == []
        assert contents(root) == before


DIGITS: Final = "1" * 4301
"""A whole number of one digit more than ``int()`` reads from text, which raises past 4,300."""

NESTED: Final = ("[" * 3000 + "]" * 3000, '{"a": ' * 3000 + "1" + "}" * 3000, "[" * 100_000)
"""Text nested 3,000 deep, as arrays and as objects, and an array opened 100,000 times and never
closed. On the Linux development PC's Python 3.14, ``json.loads`` reads the first two and raises
``RecursionError`` on the third: deeper than any query takes, each is refused before anything
parses it."""


class TestNoPlanValueIsA500:
    """What a plan route would answer 500 for, each refused: a count, or an element, of more digits
    than a number holds; a count nested deeper than a parser goes; a definition the same; a
    component's path holding a NUL. A count is refused by its handler, as one that is not a number
    is, and so is a definition: the panels show both."""

    @pytest.fixture
    def demo(self, tmp_path: Path) -> tuple[Api, Path]:
        return copied(tmp_path, "demo", "demo.ddd.json")

    def test_a_count_of_more_digits_than_a_number_holds_is_not_a_number(self, demo) -> None:
        api, _ = demo
        not_a_number = Reply(409, {"error": "invalid", "message": f"'{DIGITS}' is not a number"})
        assert get(api, "/api/value-plan", name="CurveA", at="[2]", raw=DIGITS) == not_a_number
        counts = f"1200,{DIGITS},800,750,700,650"
        assert get(api, "/api/values-plan", name="CurveA", raw=counts) == not_a_number

    @pytest.mark.parametrize("raw", NESTED, ids=["arrays", "objects", "unclosed"])
    def test_a_count_nested_however_deep_is_not_a_number(self, demo, raw: str) -> None:
        api, _ = demo
        not_a_number = Reply(409, {"error": "invalid", "message": f"'{raw}' is not a number"})
        assert get(api, "/api/value-plan", name="CurveA", at="[2]", raw=raw) == not_a_number
        assert get(api, "/api/values-plan", name="CurveA", raw=raw) == not_a_number

    @pytest.mark.parametrize("at", [DIGITS, f"[{DIGITS}]"])
    def test_an_element_of_more_digits_than_a_number_holds_is_refused(self, demo, at: str) -> None:
        api, _ = demo
        assert get(api, "/api/value-plan", name="CurveA", at=at, raw="750") == Reply(
            400,
            {"error": "bad-request", "message": "value-plan takes ?at= as an element's indices"},
        )

    @pytest.mark.parametrize(
        "definition",
        [*NESTED, DIGITS, '{"name": "P", "init": ' + DIGITS + "}", '{"name": "P", "init": 1e999}'],
        ids=["arrays", "objects", "unclosed", "digits", "digits inside", "too large a number"],
    )
    def test_a_definition_json_text_does_not_take_is_not_json(self, demo, definition: str) -> None:
        """Read by json text's rules - its depth counted first, its numbers finite - and refused
        as any other definition that is not one json object is, 409: the declare panel shows it
        as its offer's refusal."""
        api, root = demo
        reply = get(
            api,
            "/api/declaration-plan",
            action="declare",
            file=(root / "components" / "controller.ddd.json").as_posix(),
            scope="output",
            definition=definition,
        )
        assert reply == Reply(409, {"error": "invalid", "message": "the definition is not json"})

    @pytest.mark.parametrize(
        ("action", "query"),
        [
            ("read", {"name": "ValueC", "scope": "input"}),
            ("declare", {"scope": "output", "definition": '{"name": "P"}'}),
            ("remove", {"name": "ValueA"}),
        ],
    )
    def test_a_component_s_path_holding_a_nul_is_refused(
        self, demo, action: str, query: dict[str, str]
    ) -> None:
        api, root = demo
        file = f"{(root / 'components' / 'controller.ddd.json').as_posix()}\x00"
        reply = get(api, "/api/declaration-plan", action=action, file=file, **query)
        assert reply == Reply(
            400, {"error": "bad-request", "message": f"{action} takes ?file= as a file's path"}
        )


class TestABlankPlanValueKeepsItsMeaning:
    """A blank value of a plan route means what it always has: the empty text a description is
    set to; a key taken away, as a ``raw`` left out takes it; a unit spelled empty, which the plan
    itself refuses; no component; and, for a declaration, whatever its handler makes of it."""

    def test_a_blank_spelling_to_rename_a_unit_to_is_refused_by_the_plan(self, api: Api) -> None:
        reply = get(api, "/api/unit-plan", action="rename", unit="rpm", to="")
        assert reply == Reply(409, {"error": "invalid", "message": "the empty unit is no unit"})

    def test_a_blank_description_sets_the_empty_text(self, tmp_path: Path) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/unit-plan", action="describe", unit="rpm", description="")
        assert [change["operations"] for change in reply.body["changes"]] == [
            [{"op": "set", "pointer": "units[0].description", "raw": '""'}]
        ]

    @pytest.mark.parametrize(
        ("example", "project_file", "route", "query"),
        [
            ("structures", "project.ddd.json", "/api/type-plan", {"name": "Temperature_t"}),
            ("vocabulary", "project.ddd.json", "/api/constant-plan", {"name": "TREND_SAMPLES"}),
            ("vocabulary", "project.ddd.json", "/api/section-plan", {"name": ".calib"}),
            ("vocabulary", "project.ddd.json", "/api/raster-plan", {"name": "10ms"}),
        ],
    )
    def test_a_blank_raw_takes_the_key_away_as_leaving_it_out_does(
        self, tmp_path: Path, example: str, project_file: str, route: str, query: dict[str, str]
    ) -> None:
        api, _ = copied(tmp_path, example, project_file)
        left_out = get(api, route, action="set", key="description", **query)
        assert left_out.status == 200
        assert [change["operations"][0]["op"] for change in left_out.body["changes"]] == ["remove"]
        assert get(api, route, action="set", key="description", raw="", **query) == left_out

    def test_a_blank_component_is_none(self, tmp_path: Path) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        created = get(api, "/api/files-plan", action="create", kind="types", name="sizes")
        assert created.status == 200
        blank = get(
            api, "/api/files-plan", action="create", kind="types", name="sizes", component=""
        )
        assert blank == created
        assert get(
            api, "/api/files-plan", action="create", kind="component", name="valve", component=""
        ) == Reply(
            409, {"error": "invalid", "message": "a new component needs a name, besides its file's"}
        )

    @pytest.mark.parametrize(
        ("query", "status", "code", "sentence"),
        [
            (
                {"action": "remove", "file": "", "name": "ValueA"},
                404,
                "not-found",
                ". is not a description file of the open project",
            ),
            (
                {"action": "read", "name": "", "scope": "input"},
                404,
                "not-found",
                "the project declares no ''",
            ),
            (
                {"action": "read", "name": "ValueC", "scope": ""},
                409,
                "invalid",
                "'ValueC' may not be declared '' here",
            ),
            (
                {"action": "declare", "scope": "output", "definition": ""},
                409,
                "invalid",
                "the definition is not json",
            ),
        ],
    )
    def test_a_blank_part_of_a_declaration_reaches_its_handler(
        self, tmp_path: Path, query: dict[str, str], status: int, code: str, sentence: str
    ) -> None:
        api, root = copied(tmp_path, "demo", "demo.ddd.json")
        asked = {"file": (root / "components" / "controller.ddd.json").as_posix(), **query}
        reply = get(api, "/api/declaration-plan", **asked)
        assert reply == Reply(status, {"error": code, "message": sentence})


class TestSession:
    def test_the_open_project_and_the_version_are_described(self, api: Api, root: Path) -> None:
        reply = get(api, "/api/session")
        assert reply.status == 200
        assert reply.body == {
            "version": __version__,
            "preview": True,
            "root": root.resolve().as_posix(),
            "project": {"path": (root / "p.ddd.json").resolve().as_posix(), "name": "P"},
            "builds": [],
        }

    def test_without_a_project_the_session_says_so(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/session")
        assert (reply.body["project"], reply.body["builds"]) == (None, [])

    def test_the_records_a_project_is_analysed_under_are_listed(self, root: Path) -> None:
        from conftest import build_record

        build_record(root, root / "p.ddd.json", severity=["unused-output=error"])
        session = Session(root)
        session.open(root / "p.ddd.json")
        assert get(Api(session), "/api/session").body["builds"] == [
            {"image": "firmware.elf", "strict": False, "severity": ["unused-output=error"]}
        ]


class TestProjects:
    def test_the_projects_found_are_listed(self, api: Api, root: Path) -> None:
        body = get(api, "/api/projects").body
        # sorted by path: other/q.ddd.json comes before p.ddd.json
        assert [(p["name"], p["images"]) for p in body["projects"]] == [("Q", []), ("P", [])]
        assert body["refused"] == []

    def test_a_description_that_does_not_parse_is_listed_with_its_reason(self, root: Path) -> None:
        (root / "other" / "broken.ddd.json").write_text("{", encoding="utf-8")
        body = get(Api(Session(root)), "/api/projects").body
        assert [p["name"] for p in body["projects"]] == ["Q", "P"]
        (entry,) = body["unreadable"]
        assert entry["path"] == (root / "other" / "broken.ddd.json").resolve().as_posix()
        assert entry["reason"].startswith("does not parse: ")

    def test_none_is_unreadable_where_every_description_parses(self, api: Api) -> None:
        assert get(api, "/api/projects").body["unreadable"] == []

    def test_a_refused_record_is_listed_with_its_reason(self, root: Path) -> None:
        from conftest import build_record

        record = build_record(root, root / "p.ddd.json", severity=["no-such-check=error"])
        body = get(Api(Session(root)), "/api/projects").body
        assert [entry["record"] for entry in body["refused"]] == [record.resolve().as_posix()]

    def test_a_record_from_a_newer_ddd_is_listed_with_both_formats(self, root: Path) -> None:
        """The start page lists it with the reason, as the language server logs it."""
        from conftest import build_record
        from ddd.build_info import BUILD_INFO_FORMAT

        newer = BUILD_INFO_FORMAT + 1
        record = build_record(root, root / "p.ddd.json", format=newer, colour="blue")
        body = get(Api(Session(root)), "/api/projects").body
        assert body["refused"] == [
            {
                "record": record.resolve().as_posix(),
                "reason": f"written in format {newer} by a newer DDD, and this one understands "
                f"up to format {BUILD_INFO_FORMAT}",
            }
        ]

    def test_a_project_found_can_be_opened(self, api: Api, root: Path) -> None:
        reply = post(api, "/api/open", {"path": (root / "other" / "q.ddd.json").as_posix()})
        assert (reply.status, reply.body["project"]["name"]) == (200, "Q")

    def test_the_project_named_on_the_command_line_can_be_opened_from_anywhere(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        elsewhere = tmp_path_factory.mktemp("elsewhere")
        write_tree(elsewhere, {"p.ddd.json": project("Far")})
        start = tmp_path_factory.mktemp("start")
        api = Api(Session(start), elsewhere / "p.ddd.json")
        reply = post(api, "/api/open", {"path": (elsewhere / "p.ddd.json").as_posix()})
        assert reply.body["project"]["name"] == "Far"

    def test_a_path_that_is_not_a_project_found_is_not_opened(self, api: Api, root: Path) -> None:
        reply = post(api, "/api/open", {"path": (root / "a.ddd.json").as_posix()})
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_a_record_naming_something_that_is_not_a_project_cannot_be_opened(
        self, root: Path
    ) -> None:
        from conftest import build_record

        build_record(root, root / "a.ddd.json")
        reply = post(Api(Session(root)), "/api/open", {"path": (root / "a.ddd.json").as_posix()})
        assert (reply.status, reply.body["error"]) == (409, "not-a-project")

    @pytest.mark.parametrize("body", [b"not json", b"[]", {"path": 7}, {}, {"path": "a", "x": 1}])
    def test_an_open_request_without_a_path_is_bad(self, api: Api, body: object) -> None:
        reply = post(api, "/api/open", body)
        assert (reply.status, reply.body["error"]) == (400, "bad-request")


@pytest.fixture
def walks(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Every walk the api makes from now on for the projects under the directory ``ddd gui`` was
    started in (``find_projects``), by the directory walked: each parses every description the
    walk reaches."""
    walked: list[Path] = []
    real = api_module.find_projects

    def walking(root: Path, build_directories: Iterable[Path] = ()) -> Any:
        walked.append(root)
        return real(root, tuple(build_directories))

    monkeypatch.setattr(api_module, "find_projects", walking)
    return walked


class TestOpeningWithoutTheWalk:
    """``POST /api/open`` answers the project named on the command line, the open project, or one
    the last listing found, without walking for the projects under the start directory, which parses
    every description there. It walks for a path none of those holds, and one held is answered only
    where the walk would find it now: a description deleted or replaced since is walked for, and
    refused where the walk does not find it."""

    def test_the_project_named_on_the_command_line_is_opened_without_the_walk(
        self, api: Api, root: Path, walks: list[Path]
    ) -> None:
        reply = post(api, "/api/open", {"path": (root / "p.ddd.json").as_posix()})
        assert (reply.status, reply.body["project"]["name"], walks) == (200, "P", [])

    def test_a_project_the_listing_found_is_opened_without_walking_again(
        self, api: Api, root: Path, walks: list[Path]
    ) -> None:
        get(api, "/api/projects")
        reply = post(api, "/api/open", {"path": (root / "other" / "q.ddd.json").as_posix()})
        assert (reply.status, reply.body["project"]["name"], len(walks)) == (200, "Q", 1)

    def test_the_open_project_is_opened_again_without_the_walk(
        self, root: Path, walks: list[Path]
    ) -> None:
        """Opened once by a walk, no project having been named on the command line: opened
        again, as the page asks when it is loaded again, it is not walked for."""
        api = Api(Session(root))
        wanted = {"path": (root / "other" / "q.ddd.json").as_posix()}
        assert post(api, "/api/open", wanted).status == 200
        assert post(api, "/api/open", wanted).status == 200
        assert len(walks) == 1

    def test_the_project_the_session_opened_itself_is_opened_again_without_the_walk(
        self, root: Path, walks: list[Path]
    ) -> None:
        """Opened on the session itself, through no route, and named on no command line: no walk
        of this api's found it, and it is the open project, held as such."""
        session = Session(root)
        session.open(root / "other" / "q.ddd.json")
        api = Api(session)
        reply = post(api, "/api/open", {"path": (root / "other" / "q.ddd.json").as_posix()})
        assert (reply.status, reply.body["project"]["name"], walks) == (200, "Q", [])

    def test_a_project_an_open_s_own_walk_found_is_opened_without_walking_again(
        self, root: Path, walks: list[Path]
    ) -> None:
        """No listing asked for, the first open walks for its path; the walk it made is kept as
        a listing's is, and another project it found is opened without walking again."""
        api = Api(Session(root))
        first = post(api, "/api/open", {"path": (root / "other" / "q.ddd.json").as_posix()})
        second = post(api, "/api/open", {"path": (root / "p.ddd.json").as_posix()})
        assert (first.status, second.status, len(walks)) == (200, 200, 1)

    def test_a_project_no_listing_found_is_walked_for(
        self, api: Api, root: Path, walks: list[Path]
    ) -> None:
        get(api, "/api/projects")
        write_tree(root, {"new/r.ddd.json": project("R")})
        reply = post(api, "/api/open", {"path": (root / "new" / "r.ddd.json").as_posix()})
        assert (reply.status, reply.body["project"]["name"], len(walks)) == (200, "R", 2)

    @pytest.mark.parametrize(
        "change",
        [
            lambda q: q.unlink(),
            lambda q: write_tree(q.parent, {q.name: component("Q")}),
            lambda q: write_tree(q.parent, {q.name: '{"project": {"name": "Q"'}),
        ],
        ids=["deleted", "replaced-by-a-component", "cut-short"],
    )
    def test_a_description_deleted_or_replaced_since_the_listing_is_walked_for_and_refused(
        self, api: Api, root: Path, walks: list[Path], change: Callable[[Path], object]
    ) -> None:
        get(api, "/api/projects")
        listed = root / "other" / "q.ddd.json"
        change(listed)
        reply = post(api, "/api/open", {"path": listed.as_posix()})
        assert (reply.status, reply.body["error"], len(walks)) == (404, "not-found", 2)

    def test_a_listed_description_moved_out_from_under_the_start_directory_is_refused(
        self, api: Api, root: Path, walks: list[Path], tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        """Listed, its directory is then a link to a directory outside the one ``ddd gui`` was
        started in, holding the same description: the path asked resolves outside, which no walk
        finds, and is not answered from the listing."""
        get(api, "/api/projects")
        elsewhere = tmp_path_factory.mktemp("elsewhere")
        shutil.move(root / "other", elsewhere / "other")
        directory_link(root / "other", elsewhere / "other")
        reply = post(api, "/api/open", {"path": (root / "other" / "q.ddd.json").as_posix()})
        assert (reply.status, reply.body["error"], len(walks)) == (404, "not-found", 2)

    def test_the_open_project_a_record_named_is_walked_for_and_refused_once_the_record_is_gone(
        self, root: Path, walks: list[Path], tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        """A build record under the start directory names a project outside it, which only the
        record offers. Listed and opened, its record then taken away, the open project asked
        again lies where no walk of the start directory finds a description, so it is walked for
        and refused: the record no longer offers it."""
        elsewhere = tmp_path_factory.mktemp("far")
        write_tree(elsewhere, {"far.ddd.json": project("Far")})
        record = build_record(root, elsewhere / "far.ddd.json")
        api = Api(Session(root))
        wanted = {"path": (elsewhere / "far.ddd.json").as_posix()}
        get(api, "/api/projects")
        assert post(api, "/api/open", wanted).status == 200
        record.unlink()
        reply = post(api, "/api/open", wanted)
        assert (reply.status, reply.body["error"], len(walks)) == (404, "not-found", 3)


class TestState:
    def test_a_key_of_a_long_bracketed_number_is_listed_as_any_finding(
        self, tmp_path: Path
    ) -> None:
        """The project's ``schema`` finding of the unknown key is counted in its state and listed
        among its findings, at the object holding the key, as any other finding is."""
        long_key = "includes[" + "1" * 4301 + "]"
        api = opened(
            tmp_path, {"p.ddd.json": {"project": {"name": "P", "includes": [], long_key: 1}}}
        )
        reply = get(api, "/api/state")
        assert reply.status == 200
        assert reply.body["counts"] == {"error": 1, "warning": 0, "info": 0}
        ((check, pointer),) = [(found["check"], found["pointer"]) for found in every_finding(api)]
        assert (check, pointer) == ("schema", "project")

    def test_the_state_lists_every_file_and_counts_every_finding(
        self, api: Api, root: Path
    ) -> None:
        body = get(api, "/api/state").body
        assert body["revision"] == 1
        assert body["project"] == (root / "p.ddd.json").resolve().as_posix()
        files = {Path(f["path"]).name: f for f in body["files"]}
        assert files["a.ddd.json"]["kind"] == "component"
        assert files["a.ddd.json"]["name"] == "A"
        assert files["a.ddd.json"]["loaded"] is True
        assert files["a.ddd.json"]["findings"] == {"error": 0, "warning": 0, "info": 1}
        assert body["counts"] == {"error": 0, "warning": 0, "info": 1}
        assert {f["check"] for f in every_finding(api)} == {"missing-id"}

    def test_the_state_counts_each_statement_once_as_ddd_check_does(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """examples/inconsistent: three of its five findings name a declaration in a second file,
        and each is filed on both, so the Findings tab lists eight. ``statements`` counts the
        five, as ``ddd check`` does; ``counts`` the eight rows the tab lists."""
        api = opened_example(tmp_path, "inconsistent", "project.ddd.json")
        description = tmp_path / "inconsistent" / "project.ddd.json"
        assert main(["check", str(description), "--format", "json"]) == EXIT_FINDINGS
        checked = json.loads(capsys.readouterr().out)["summary"]
        body = get(api, "/api/state").body
        assert body.get("statements") == checked == {"error": 4, "warning": 1, "info": 0}
        assert body["counts"] == {"error": 7, "warning": 1, "info": 0}
        assert sum(body["counts"].values()) == get(api, "/api/findings").body["total"]

    def test_a_producer_three_readers_disagree_with_makes_three_statements_over_six_rows(
        self, tmp_path: Path
    ) -> None:
        """Each reader's disagreement is filed on the reader and again on the producer."""
        readers = {
            f"r{n}.ddd.json": (f"R{n}", unit) for n, unit in enumerate(("krpm", "Hz", "%"), start=1)
        }
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "w.ddd.json", *readers),
                "w.ddd.json": component(
                    "W", declare("output", "Speed", unit="rpm", id="aaaaaaaaaaaa")
                ),
                **{
                    file: component(name, declare("input", "Speed", unit=unit))
                    for file, (name, unit) in readers.items()
                },
            },
        )
        body = get(api, "/api/state").body
        assert body["statements"] == {"error": 3, "warning": 0, "info": 0}
        assert body["counts"] == {"error": 6, "warning": 0, "info": 0}

    def test_a_statement_two_builds_make_is_counted_once_and_once_under_each_severity(
        self, tmp_path: Path
    ) -> None:
        """``every_severity``'s two builds: both make the two ``definition-mismatch`` errors and
        the ``missing-id`` note, each counted once, and grade ``storage-mismatch`` apart - a note
        under the first, a warning under the second - two statements of it. The rows list every
        statement naming a second file on both files, each of the two ``storage-mismatch``."""
        body = get(every_severity(tmp_path, two_builds=True), "/api/state").body
        assert body["statements"] == {"error": 2, "warning": 1, "info": 2}
        assert body["counts"] == {"error": 4, "warning": 2, "info": 3}

    def test_a_finding_its_run_files_twice_is_two_statements_as_ddd_check_prints_it(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """``ddd check`` prints every finding its run files, one filed twice twice, and the state
        counts it so - though the table lists it once, as an editor underlines it once."""
        api = opened(tmp_path, SAID_TWICE)
        assert main(["check", str(tmp_path / "p.ddd.json"), "--format", "json"]) == EXIT_OK
        checked = json.loads(capsys.readouterr().out)["summary"]
        body = get(api, "/api/state").body
        assert body["statements"] == checked == {"error": 0, "warning": 2, "info": 0}
        assert body["counts"] == {"error": 0, "warning": 1, "info": 0}

    def test_a_finding_two_builds_file_twice_each_is_counted_as_one_of_them_prints_it(
        self, tmp_path: Path
    ) -> None:
        """Two builds alike each print the finding twice: the state counts it as often as the
        build filing it most often does, twice, and never once per build besides."""
        write_tree(tmp_path, SAID_TWICE)
        for image in ("a.elf", "b.elf"):
            build_record(tmp_path, tmp_path / "p.ddd.json", image=image)
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        body = get(Api(session, tmp_path / "p.ddd.json"), "/api/state").body
        assert body["statements"] == {"error": 0, "warning": 2, "info": 0}
        assert body["counts"] == {"error": 0, "warning": 1, "info": 0}

    def test_a_disagreement_carries_its_pointer_and_its_note(self, api: Api, root: Path) -> None:
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        findings = [f for f in every_finding(api) if f["check"] == "definition-mismatch"]
        assert {Path(f["file"]).name for f in findings} == {"a.ddd.json", "b.ddd.json"}
        assert all(f["pointer"] == "component.interface[0].definition" for f in findings)
        noted = [f for f in findings if f["notes"]]
        assert noted and noted[0]["notes"][0]["pointer"] == "component.interface[0].definition"

    def test_a_note_without_a_place_is_carried_without_one(self, api: Api) -> None:
        from ddd.diagnostics import Diagnostic, Severity
        from ddd.gui.api import _finding
        from ddd.gui.session import Filed

        filed = Filed(
            Path("a.ddd.json"), Diagnostic("schema", Severity.ERROR, "m", None, (("n", None),))
        )
        found = _finding(filed, None, {})
        assert found["notes"] == [{"message": "n", "file": None, "pointer": ""}]
        assert (found["pointer"], found["line"], found["column"]) == ("", None, None)
        # A file the analysis did not list has no kind to route by, so the finding leads nowhere.
        assert found["route"] is None

    def test_asking_for_a_newer_version_waits_for_one(self, api: Api, root: Path) -> None:
        version = get(api, "/api/state").body["version"]
        threading.Timer(0.01, api.session.open, args=(root / "p.ddd.json",)).start()
        api.wait_seconds = 5
        assert get(api, "/api/state", after=str(version)).body["version"] > version

    def test_asking_for_a_newer_version_answers_with_the_current_one_after_waiting(
        self, api: Api
    ) -> None:
        body = get(api, "/api/state", after=str(api.session.snapshot().version)).body
        assert (body["revision"], body["version"]) == (1, 2)

    @pytest.mark.parametrize("after", ["", "-1", "one", "٣"])
    def test_an_after_that_is_not_a_number_does_not_wait(
        self, api: Api, after: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(api.session, "wait", never_waited)
        assert get(api, "/api/state", after=after).body["revision"] == 1

    def test_the_state_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root), wait_seconds=0.01), "/api/state", after="0")
        assert (reply.status, reply.body["error"]) == (409, "no-project")

    def test_the_state_says_why_the_last_analysis_failed_until_one_succeeds(
        self, root: Path
    ) -> None:
        """The state says why the last analysis failed, beside the revision analysed before it,
        until an analysis succeeds: with the reason the terminal's alone, the state would read as
        that revision, as though no analysis had been asked for."""

        session = SecondFailsInTheCall(root)
        session.words = "the plugin's hook raised"
        session.open(root / "p.ddd.json")
        api = Api(session, root / "p.ddd.json", wait_seconds=0.05)
        assert get(api, "/api/state").body["failed"] is None
        with pytest.raises(RuntimeError):
            post(api, "/api/edit", unit_edit(api, root, "Hz"))
        failed = get(api, "/api/state").body
        assert (failed["revision"], failed["failed"]) == (1, "the plugin's hook raised")
        assert session.poll() is True
        mended = get(api, "/api/state").body
        assert (mended["revision"], mended["failed"]) == (2, None)

    def test_the_state_lists_the_refused_build_records_as_the_start_page_does(
        self, root: Path
    ) -> None:
        """The state lists a record this DDD cannot use beside the revision analysed without it, in
        the start page's own words: told on the start page alone, it would reach no project opened
        on the command line, which never draws that page."""
        from conftest import build_record
        from ddd.build_info import BUILD_INFO_FORMAT

        newer = BUILD_INFO_FORMAT + 1
        record = build_record(root, root / "p.ddd.json", format=newer)
        checking = build_record(
            root, root / "p.ddd.json", image="test.elf", severity=["no-such-check=error"]
        )
        session = Session(root)
        session.open(root / "p.ddd.json")
        api = Api(session, root / "p.ddd.json", wait_seconds=0.05)
        refused = get(api, "/api/state").body["refused"]
        assert refused == get(api, "/api/projects").body["refused"]
        assert [entry["record"] for entry in refused] == sorted(
            path.resolve().as_posix() for path in (record, checking)
        )
        assert refused[0]["reason"].startswith(f"written in format {newer} by a newer DDD")

    def test_every_finding_says_where_it_leads(self, api: Api) -> None:
        # The root fixture's two components declare Speed, and `a.ddd.json` states no id: every
        # finding this project reports is about that declaration, and each says so.
        findings = every_finding(api)
        assert findings
        assert all(
            finding["route"] == {"kind": "variable", "name": "Speed"} for finding in findings
        )

    def test_a_finding_on_a_file_that_did_not_load_leads_nowhere(self, tmp_path: Path) -> None:
        findings = every_finding(opened(tmp_path, HALF_SAVED))
        half = next(finding for finding in findings if finding["file"].endswith("b.ddd.json"))
        assert half["route"] is None

    def test_a_finding_carries_the_line_and_column_the_loader_found(self, tmp_path: Path) -> None:
        findings = every_finding(opened(tmp_path, HALF_SAVED))
        half = next(finding for finding in findings if finding["check"] == "json-syntax")
        # The place `ddd check` prints for it, `b.ddd.json:L:C`, as numbers: the file ends on its
        # fifth line, after five spaces, where the text stops short of what a value needs.
        assert (tmp_path / "b.ddd.json").read_text(encoding="utf-8").endswith("[\n     ")
        assert (half["line"], half["column"]) == (5, 6)
        # A finding the loader gave no line to says so, with both keys present.
        loaded = next(finding for finding in every_finding(opened(tmp_path, TEXT_READER)))
        assert (loaded["line"], loaded["column"]) == (None, None)

    def test_an_unknown_unit_leads_to_its_unit(self, tmp_path: Path) -> None:
        api = opened_example(tmp_path, "vocabulary", "project.ddd.json")
        drifted = tmp_path / "vocabulary" / "pump.ddd.json"
        drifted.write_text(
            drifted.read_text(encoding="utf-8").replace('"unit": "kPa"', '"unit": "KPA"', 1),
            encoding="utf-8",
            newline="",
        )
        # Session has no `refresh`; `poll()` is what re-analyses the open project on demand when
        # a file of it changed on disk (its own docstring, and the pattern the rest of this file
        # uses), which is the same thing under a different name.
        assert api.session.poll() is True
        unknown = next(
            finding for finding in every_finding(api) if finding["check"] == "unknown-unit"
        )
        assert unknown["route"] == {"kind": "unit", "name": "KPA"}


def unkeyed(listed: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Listed findings, each without its ``key``."""
    return [{name: value for name, value in found.items() if name != "key"} for found in listed]


def in_the_tabs_order(api: Api) -> list[dict[str, Any]]:
    """Every finding of the newest revision in the Findings tab's order, worked out from the
    revision rather than asked of a route: each listed with where it leads, and sorted by severity,
    worst first, keeping the revision's order within a severity."""
    revision, _ = analysed(api)
    return as_listed(
        api, sorted(revision.findings, key=lambda filed: filed.diagnostic.severity.rank)
    )


def every_severity(tmp_path: Path, *, two_builds: bool = False) -> Api:
    """``ddd gui`` over a copy of examples/demo under ``real``, which reports nothing as it ships,
    drifted until it reports seven findings of every severity, filed on four files in another
    order than the tab lists them, and checks whose names do not sort as their severities do:
    ``ValueE`` read in kHz by both its readers against its producer's Hz - a
    ``definition-mismatch`` error on each reader, and one on the producer for each - ``ValueB``
    presented in the a2l as ``%6.3`` by its reader controller.ddd.json against its producer's
    ``%6.2`` - a ``storage-mismatch`` warning on each of the two files - and controller.ddd.json's
    ``ValueH`` without its id - a ``missing-id`` note.

    ``two_builds``: the copy built for two images, the first lowering ``storage-mismatch`` to a
    note, so that the revision files controller.ddd.json's two notes before its warning - each
    build's run files a file's findings worst first, and the second build's come after the
    first's.

    Opened at revision 2, as every copy of examples/demo is: opening does not stamp the logging
    sub-project's own event_logger.ddd.json before the first analysis reads it, and the revision
    that analysis publishes asks for one more."""
    root = copied_example(tmp_path / "real", "demo")

    def controller(document: dict[str, Any]) -> None:
        definition_of(document, "ValueB")["a2l"] = {"format": "%6.3"}
        definition_of(document, "ValueH").pop("id")

    for reader in (
        "components/user_interface.ddd.json",
        "subsystems/logging/event_logger.ddd.json",
    ):
        changed(root, reader, lambda document: definition_of(document, "ValueE").update(unit="kHz"))
    changed(
        root,
        "components/sensor_hub.ddd.json",
        lambda document: definition_of(document, "ValueB").update(a2l={"format": "%6.2"}),
    )
    changed(root, "components/controller.ddd.json", controller)
    if two_builds:
        lowered = ["storage-mismatch=info"]
        build_record(root, root / "demo.ddd.json", image="a.elf", severity=lowered)
        build_record(root, root / "demo.ddd.json", image="b.elf")
    session = Session(root)
    session.open(root / "demo.ddd.json")
    return Api(session, root / "demo.ddd.json", wait_seconds=0.05)


PANEL_ROUTES: Final = {
    "variable": "/api/variable",
    "values": "/api/values",
    "unit": "/api/unit",
    "type": "/api/type",
    "constant": "/api/constant",
    "section": "/api/section",
    "raster": "/api/raster",
}
"""The route of the api each kind of a finding's route opens its panel from, by ``?name=``: what
the panel lists is that answer's ``findings``."""

REPEATED: Final = {
    "constants": ({"name": "CELLS", "value": 4}, {"name": "CELLS", "value": 5}),
    "sections": (
        {"section": ".calib", "access": "read-only", "alignment": 4},
        {"section": ".calib", "access": "read-write", "alignment": 8},
    ),
    "rasters": ({"raster": "10ms", "event": 1}, {"raster": "10ms", "event": 2}),
}
"""A name each vocabulary declares twice: the loader refuses the second entry as repeating the
first."""


class TestAFindingLeadsToAPanelThatListsIt:
    """The panel a finding leads to lists it - the copy pressed, at its own file and place, not
    another copy of it, or nothing."""

    @staticmethod
    def unlisted(api: Api) -> list[tuple[str, str, str]]:
        """Each finding of the revision whose route opens a panel that does not list it, by its
        file's name, its place and its check - failing where no finding opens a panel at all,
        which no panel could fail."""
        unlisted: list[tuple[str, str, str]] = []
        asked = 0
        for finding in every_finding(api):
            route = finding["route"]
            if route is None or route["kind"] not in PANEL_ROUTES:
                continue
            asked += 1
            panel = get(api, PANEL_ROUTES[route["kind"]], name=route["name"])
            assert panel.status == 200, (route, panel.body)
            listed = {(f["file"], f["pointer"], f["check"]) for f in panel.body["findings"]}
            if (finding["file"], finding["pointer"], finding["check"]) not in listed:
                unlisted.append((Path(finding["file"]).name, finding["pointer"], finding["check"]))
        assert asked, "no finding of the revision opens a panel"
        return unlisted

    def test_a_reader_s_init_leads_to_its_variable_s_panel(self, tmp_path: Path) -> None:
        """The values grid is the producer's, read from another file, and lists nothing filed at
        a reader's ``init``: the reader's ``consumer-storage`` there leads to the variable's
        panel, which lists it."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "w.ddd.json", "r.ddd.json"),
                "w.ddd.json": component("W", declare("output", "Gain", init=3)),
                "r.ddd.json": component("R", declare("input", "Gain", init=4)),
            },
        )
        assert self.unlisted(api) == []
        stated = [found for found in every_finding(api) if found["check"] == "consumer-storage"]
        assert [(Path(found["file"]).name, found["route"]) for found in stated] == [
            ("r.ddd.json", {"kind": "variable", "name": "Gain"})
        ]

    @pytest.mark.parametrize("vocabulary", sorted(REPEATED))
    @pytest.mark.parametrize("apart", [False, True])
    def test_an_entry_repeating_a_name_leads_to_a_panel_listing_both_copies(
        self, tmp_path: Path, vocabulary: str, apart: bool
    ) -> None:
        """The repetition is filed at the later entry and at the first's own record, where its
        note points: the later copy led to the first's panel, which listed the other alone, and
        the row counted one of the two - in one file, or ``apart``, the first in one file and the
        later in another."""
        first, later = REPEATED[vocabulary]
        tree: dict[str, object] = {
            "p.ddd.json": project("P", "v.ddd.json"),
            "v.ddd.json": {vocabulary: [first, later]},
        }
        if apart:
            tree = {
                "p.ddd.json": project("P", "v.ddd.json", "w.ddd.json"),
                "v.ddd.json": {vocabulary: [first]},
                "w.ddd.json": {vocabulary: [later]},
            }
        api = opened(tmp_path, tree)
        kind = vocabulary.removesuffix("s")
        repeated = [found for found in every_finding(api) if found["check"] == f"duplicate-{kind}"]
        assert len(repeated) == 2
        assert self.unlisted(api) == []
        rows = [row for row in get(api, "/api/shared").body["entries"] if row["kind"] == kind]
        assert [row["findings"] for row in rows] == [2]

    @pytest.mark.parametrize("inline", [False, True])
    def test_a_type_declared_twice_leads_to_a_panel_listing_both_copies(
        self, tmp_path: Path, inline: bool
    ) -> None:
        """A type is repeated across files alone - one file declaring a name twice does not load -
        and as a shared entry is: ``duplicate-type`` is filed at the later entry, naming the first
        by its note, and again at the first's own record. The later copy led to the type's panel,
        which listed the other alone, and the Types tab's row counted one of the two - the later
        entry in a second types file, or ``inline``, in a component's own types."""
        later: dict[str, object] = {"types": [scalar_type("Speed_t", "uint8")]}
        if inline:
            later = component("C", types=[scalar_type("Speed_t", "uint8")])
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "t.ddd.json", "u.ddd.json"),
                "t.ddd.json": types(scalar_type("Speed_t", "uint16")),
                "u.ddd.json": later,
            },
        )
        repeated = [found for found in every_finding(api) if found["check"] == "duplicate-type"]
        files = sorted(Path(found["file"]).name for found in repeated)
        assert files == ["t.ddd.json", "u.ddd.json"]
        assert self.unlisted(api) == []
        rows = [row for row in get(api, "/api/types").body["types"] if row["name"] == "Speed_t"]
        assert [row["findings"] for row in rows] == [2]

    def test_an_init_of_one_of_two_producers_leads_to_a_grid_listing_it(
        self, tmp_path: Path
    ) -> None:
        """A variable two declarations produce has a values grid of no one file, which can be read
        and not changed, and which listed no finding at all: a finding at either producer's
        ``init`` led there all the same. The grid lists what is filed at the ``init`` of each
        declaration producing it - each at its own file and place: ``Other``'s, filed in one
        producer's file at the place the other producer's declaration has in its own, is not."""

        def block(name: str, *init: int) -> dict[str, Any]:
            return declare("output", name, kind="value_block", dimensions=[2], init=list(init))

        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "w.ddd.json", "v.ddd.json"),
                "w.ddd.json": component("W", block("Other", 1, 2, 3), block("Gain", 1, 2)),
                "v.ddd.json": component("V", block("Gain", 1, 2, 3)),
            },
        )
        grid = get(api, "/api/values", name="Gain").body
        assert grid["file"] is None
        assert [(Path(f["file"]).name, f["pointer"], f["check"]) for f in grid["findings"]] == [
            ("v.ddd.json", "component.interface[0].definition.init", "init-invalid")
        ]
        assert self.unlisted(api) == []
        invalid = [found for found in every_finding(api) if found["check"] == "init-invalid"]
        assert sorted((Path(found["file"]).name, found["route"]["name"]) for found in invalid) == [
            ("v.ddd.json", "Gain"),
            ("w.ddd.json", "Other"),
        ]

    def test_a_grid_of_two_producers_lists_the_findings_at_each_one_s_init(
        self, tmp_path: Path
    ) -> None:
        """Both declarations state a wrong ``init``: the grid lists the finding at each, which
        the rule of the one producing declaration listed none, there being no one."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "w.ddd.json", "v.ddd.json"),
                "w.ddd.json": component("W", block_of("Gain", 1, 2, 3)),
                "v.ddd.json": component("V", block_of("Gain", 1, 2, 3, 4)),
            },
        )
        revision, built = analysed(api)
        grid = get(api, "/api/values", name="Gain").body
        names = sorted(Path(f["file"]).name for f in grid["findings"])
        assert names == ["v.ddd.json", "w.ddd.json"]
        assert grid["findings"] == as_listed(api, filed_at_inits(revision, built, "Gain"))


DEMO_FILES: Final = {
    "controller": "components/controller.ddd.json",
    "user_interface": "components/user_interface.ddd.json",
    "sensor_hub": "components/sensor_hub.ddd.json",
    "event_logger": "subsystems/logging/event_logger.ddd.json",
    "logging": "subsystems/logging/logging.ddd.json",
}
"""The files of examples/demo a filter by file names, by their own name."""


class TestFindingsAPageAtATime:
    """``GET /api/findings``: the newest revision's findings a page at a time, those a filter by
    severity, file or check leaves, in the Findings tab's order - worst first, and within a
    severity in the revision's own order - each with a key it keeps on every page, under every
    filter, and into the next revision where it stays."""

    @pytest.fixture
    def demo(self, tmp_path: Path) -> Api:
        return every_severity(tmp_path)

    def test_the_copy_reports_every_severity_in_another_order_than_the_tab_s(
        self, demo: Api
    ) -> None:
        revision, _ = analysed(demo)
        severities = [filed.diagnostic.severity for filed in revision.findings]
        assert set(severities) == {Severity.ERROR, Severity.WARNING, Severity.INFO}
        assert severities != sorted(severities, key=lambda severity: severity.rank)

    def test_the_pages_of_every_size_laid_end_to_end_are_the_tab_s_whole_list(
        self, demo: Api
    ) -> None:
        expected = in_the_tabs_order(demo)
        assert len(expected) == 7
        for size in range(1, 8):
            laid: list[dict[str, Any]] = []
            for offset in range(0, len(expected), size):
                body = get(demo, "/api/findings", offset=str(offset), limit=str(size)).body
                assert (body["revision"], body["total"], body["offset"]) == (2, 7, offset)
                assert len(body["findings"]) == min(size, len(expected) - offset)
                laid.extend(body["findings"])
            assert unkeyed(laid) == expected, size

    def test_every_key_is_its_finding_s_own_on_every_page(self, demo: Api) -> None:
        whole = [found["key"] for found in get(demo, "/api/findings").body["findings"]]
        assert len(set(whole)) == len(whole) == 7
        for size in range(1, 8):
            paged = [
                found["key"]
                for offset in range(0, len(whole), size)
                for found in get(demo, "/api/findings", offset=str(offset), limit=str(size)).body[
                    "findings"
                ]
            ]
            assert paged == whole, size

    def test_two_findings_of_equal_content_on_one_file_have_keys_of_their_own(
        self, demo: Api, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The same check, severity, place and words filed twice on one file - as a check
        reporting one disagreement for two of its readers in one sentence would - told apart by
        which repeat each is, the first keeping the key it has alone."""
        revision, _ = analysed(demo)
        alone = get(Api(demo.session, demo.project), "/api/findings").body["findings"]
        twice = revision.findings[0]
        monkeypatch.setattr(
            demo.session,
            "_revision",
            dataclasses.replace(revision, findings=(twice, *revision.findings)),
        )
        listed = get(demo, "/api/findings").body["findings"]
        keys = [found["key"] for found in listed]
        assert len(set(keys)) == len(keys) == 8
        same = [found for found in listed if unkeyed([found]) == unkeyed([alone[0]])]
        assert len(same) == 2
        assert same[0]["key"] == alone[0]["key"]
        assert json.loads(same[1]["key"]) == [*json.loads(alone[0]["key"])[:-1], 1]

    def test_a_key_is_the_finding_s_file_severity_check_place_words_and_repeat(
        self, demo: Api
    ) -> None:
        for found in get(demo, "/api/findings").body["findings"]:
            content = [found[name] for name in ("file", "severity", "check", "pointer", "message")]
            assert found["key"] == json.dumps([*content, 0], separators=(",", ":"))

    @pytest.mark.parametrize(
        "query",
        [
            {"severity": "error"},
            {"severity": "warning"},
            {"severity": "info"},
            {"check": "definition-mismatch"},
            {"check": "storage-mismatch"},
            {"check": "missing-id"},
            {"check": "unknown-unit"},
            {"file": "controller"},
            {"file": "sensor_hub"},
            {"file": "event_logger"},
            {"file": "logging"},
            {"severity": "error", "file": "controller"},
            {"severity": "info", "check": "missing-id"},
            {"check": "storage-mismatch", "file": "sensor_hub"},
            {"severity": "warning", "check": "definition-mismatch", "file": "event_logger"},
        ],
        ids=lambda query: "&".join(f"{name}={value}" for name, value in query.items()),
    )
    def test_a_filter_leaves_what_it_leaves_of_the_whole_list_keys_and_all(
        self, demo: Api, tmp_path: Path, query: dict[str, str]
    ) -> None:
        """A file is named through a link to the directory the copy is in: a second spelling
        of the path the analysis filed its findings by."""
        link = tmp_path / "link"
        directory_link(link, tmp_path / "real")
        asked = dict(query)
        if "file" in asked:
            asked["file"] = (link / "demo" / DEMO_FILES[asked["file"]]).as_posix()

        def kept(found: dict[str, Any]) -> bool:
            for name, value in query.items():
                if name == "file":
                    real = tmp_path / "real" / "demo" / DEMO_FILES[value]
                    if Path(found["file"]).resolve() != real.resolve():
                        return False
                elif found[name] != value:
                    return False
            return True

        whole = get(demo, "/api/findings").body["findings"]
        body = get(demo, "/api/findings", **asked).body
        assert body["findings"] == [found for found in whole if kept(found)]
        assert body["total"] == len(body["findings"])
        assert body["offset"] == 0

    def test_a_filter_by_file_answers_its_findings_and_no_other(
        self, demo: Api, tmp_path: Path
    ) -> None:
        """What a component's page asks: its own file's findings, every one, worst first."""
        controller = tmp_path / "real" / "demo" / DEMO_FILES["controller"]
        body = get(demo, "/api/findings", file=controller.as_posix()).body
        assert [(found["severity"], found["check"]) for found in body["findings"]] == [
            ("error", "definition-mismatch"),
            ("error", "definition-mismatch"),
            ("warning", "storage-mismatch"),
            ("info", "missing-id"),
        ]

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            # A check's name, whatever its case: no finding's words or file's name hold it.
            ("STORAGE", [("warning", "storage-mismatch")] * 2),
            # Words, whatever their case: the four disagreements about ValueE.
            ("valuee", [("error", "definition-mismatch")] * 4),
            # A file's own name: the one finding filed on event_logger.ddd.json - its words name
            # the component EventLogger, spelled without the underscore.
            ("event_logger", [("error", "definition-mismatch")]),
            ("EventLogger", [("error", "definition-mismatch")] * 2),
            # A folder of a file's path is not its name: nothing says logging.
            ("logging", []),
            ("ddd id --assign", [("info", "missing-id")]),
            ("nothing says this", []),
        ],
    )
    def test_a_text_filter_leaves_the_findings_whose_check_words_or_file_s_name_hold_it(
        self, demo: Api, text: str, expected: list[tuple[str, str]]
    ) -> None:
        """What the Findings tab's filter asks: each finding whose check, words or file's own name -
        as its File column names it - holds the text, whatever its case, in the tab's order, keys
        and all."""
        wanted = text.lower()

        def holds(found: dict[str, Any]) -> bool:
            texts = (found["check"], found["message"], Path(found["file"]).name)
            return any(wanted in each.lower() for each in texts)

        whole = get(demo, "/api/findings").body["findings"]
        body = get(demo, "/api/findings", text=text).body
        assert body["findings"] == [found for found in whole if holds(found)]
        assert [(found["severity"], found["check"]) for found in body["findings"]] == expected
        assert (body["total"], body["offset"]) == (len(expected), 0)

    def test_a_text_filter_joins_the_others_and_is_answered_a_page_at_a_time(
        self, demo: Api, tmp_path: Path
    ) -> None:
        controller = (tmp_path / "real" / "demo" / DEMO_FILES["controller"]).as_posix()
        mismatched = get(demo, "/api/findings", text="ValueE", file=controller).body
        assert [found["check"] for found in mismatched["findings"]] == ["definition-mismatch"] * 2
        # Controller by its file's name on one side, and by the words on the other.
        warned = get(demo, "/api/findings", text="controller", severity="warning").body
        assert [Path(found["file"]).name for found in warned["findings"]] == [
            "controller.ddd.json",
            "sensor_hub.ddd.json",
        ]
        assert get(demo, "/api/findings", text="controller", check="missing-id").body["total"] == 1
        whole = get(demo, "/api/findings", text="mismatch").body
        assert whole["total"] == 6
        page = get(demo, "/api/findings", text="mismatch", offset="2", limit="3").body
        assert page["findings"] == whole["findings"][2:5]
        assert (page["total"], page["offset"]) == (6, 2)

    def test_a_blank_text_leaves_every_finding(self, demo: Api) -> None:
        """Every finding's words hold the empty text: the page sends none, and a blank asks for
        nothing narrower than none."""
        assert get(demo, "/api/findings", text="").body == get(demo, "/api/findings").body

    def test_a_text_filter_asked_twice_is_the_reply_made_first(self, demo: Api) -> None:
        first = get(demo, "/api/findings", text="ValueE", offset="0", limit="1")
        assert first.status == 200
        assert get(demo, "/api/findings", text="ValueE", offset="0", limit="1") is first
        assert get(demo, "/api/findings", text="ValueB", offset="0", limit="1") is not first

    def test_a_file_s_findings_come_worst_first_where_two_builds_file_them_otherwise(
        self, tmp_path: Path
    ) -> None:
        """A file's own findings are put in the tab's order too, not merely kept in the revision's:
        the order each build's run files them in, worst first, holds for one build alone."""
        api = every_severity(tmp_path, two_builds=True)
        revision, _ = analysed(api)
        controller = (tmp_path / "real" / "demo" / DEMO_FILES["controller"]).resolve()
        filed = [
            found.diagnostic.severity
            for found in revision.findings
            if found.file.resolve() == controller
        ]
        assert filed == [
            Severity.ERROR,
            Severity.ERROR,
            Severity.INFO,
            Severity.INFO,
            Severity.WARNING,
        ]
        body = get(api, "/api/findings", file=controller.as_posix()).body
        assert [(found["severity"], found["check"]) for found in body["findings"]] == [
            ("error", "definition-mismatch"),
            ("error", "definition-mismatch"),
            ("warning", "storage-mismatch"),
            ("info", "storage-mismatch"),
            ("info", "missing-id"),
        ]
        whole = get(api, "/api/findings").body["findings"]
        assert body["findings"] == [
            found for found in whole if Path(found["file"]).resolve() == controller
        ]

    def test_the_state_counts_what_the_findings_answer_severity_by_severity(
        self, demo: Api
    ) -> None:
        """What the Findings tab sizes its window by: the state's counts, which add up to the
        endpoint's whole list, and each to what a filter by its severity leaves."""
        counts = get(demo, "/api/state").body["counts"]
        assert counts == {"error": 4, "warning": 2, "info": 1}
        assert sum(counts.values()) == get(demo, "/api/findings").body["total"]
        for severity, count in counts.items():
            assert get(demo, "/api/findings", severity=severity).body["total"] == count

    def test_without_a_limit_every_finding_from_the_offset_is_answered(self, demo: Api) -> None:
        whole = get(demo, "/api/findings").body
        assert (whole["offset"], whole["total"], len(whole["findings"])) == (0, 7, 7)
        body = get(demo, "/api/findings", offset="2").body
        assert body["findings"] == whole["findings"][2:]
        assert (body["offset"], body["total"]) == (2, 7)

    @pytest.mark.parametrize(("offset", "limit"), [("7", "3"), ("8", "1"), ("1000", None)])
    def test_an_offset_past_the_end_answers_none_with_how_many_there_are(
        self, demo: Api, offset: str, limit: str | None
    ) -> None:
        asked = {"offset": offset} if limit is None else {"offset": offset, "limit": limit}
        body = get(demo, "/api/findings", **asked).body
        assert (body["findings"], body["total"], body["offset"]) == ([], 7, int(offset))
        filtered = get(demo, "/api/findings", severity="warning", offset="2").body
        assert (filtered["findings"], filtered["total"]) == ([], 2)

    @pytest.mark.parametrize(
        ("query", "sentence"),
        [
            ({"offset": "-1"}, "findings takes ?offset= as a whole number from 0"),
            ({"offset": "1.5"}, "findings takes ?offset= as a whole number from 0"),
            ({"offset": ""}, "findings takes ?offset= as a whole number from 0"),
            (
                {"offset": "\N{ARABIC-INDIC DIGIT THREE}"},
                "findings takes ?offset= as a whole number from 0",
            ),
            ({"limit": "0"}, "findings takes ?limit= as a whole number from 1"),
            ({"limit": "-2"}, "findings takes ?limit= as a whole number from 1"),
            ({"limit": "all"}, "findings takes ?limit= as a whole number from 1"),
            ({"limit": ""}, "findings takes ?limit= as a whole number from 1"),
            ({"severity": "ignore"}, "findings takes ?severity= as error, warning or info"),
            ({"severity": "Error"}, "findings takes ?severity= as error, warning or info"),
            ({"severity": ""}, "findings takes ?severity= as error, warning or info"),
        ],
    )
    def test_a_query_it_cannot_read_is_refused_by_its_whole_sentence(
        self, api: Api, query: dict[str, str], sentence: str
    ) -> None:
        assert get(api, "/api/findings", **query) == Reply(
            400, {"error": "bad-request", "message": sentence}
        )

    def test_a_page_asked_twice_is_the_reply_made_first_and_a_new_revision_s_a_new_one(
        self, api: Api, root: Path
    ) -> None:
        first = get(api, "/api/findings", offset="0", limit="1")
        assert first.status == 200
        assert get(api, "/api/findings", offset="0", limit="1") is first
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        newer = get(api, "/api/findings", offset="0", limit="1")
        assert newer is not first
        assert newer.body["revision"] == 2

    def test_a_finding_keeps_its_key_into_the_next_revision_where_it_stays(
        self, demo: Api, tmp_path: Path
    ) -> None:
        """The two warnings taken out by an edit of the reader's a2l format: every other finding
        stays, and keeps its key though the note after the warnings moves up two places."""
        before = get(demo, "/api/findings").body["findings"]
        controller = tmp_path / "real" / "demo" / DEMO_FILES["controller"]
        edit = {
            "changes": [
                {
                    "file": controller.as_posix(),
                    "fingerprint": fingerprint(controller.read_bytes()),
                    "operations": [
                        {"op": "remove", "pointer": "component.interface[1].definition.a2l"}
                    ],
                }
            ],
            "label": "the a2l format of ValueB",
        }
        assert post(demo, "/api/edit", edit).status == 200
        after = get(demo, "/api/findings").body
        assert after["revision"] == 3
        assert after["findings"] == [
            found for found in before if found["check"] != "storage-mismatch"
        ]
        assert len(after["findings"]) == 5

    def test_at_most_memo_answers_are_kept_the_oldest_dropped_first(self, api: Api) -> None:
        first = get(api, "/api/findings", offset="0", limit="1")
        second = get(api, "/api/findings", offset="1", limit="1")
        for offset in range(2, MEMO + 1):
            get(api, "/api/findings", offset=str(offset), limit="1")
        assert len(api._memo) == MEMO
        assert get(api, "/api/findings", offset="1", limit="1") is second
        assert get(api, "/api/findings", offset="0", limit="1") is not first


NAMED_FILES: Final = {
    "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json", "c.ddd.json"),
    "a.ddd.json": component("A", declare("output", "EngineSpeed"), declare("input", "Speed")),
    "b.ddd.json": component("B", declare("output", "Speed"), declare("local", "speed_raw")),
    "c.ddd.json": component("C", declare("input", "Torque"), declare("input", "EngineSpeed")),
}
"""Three components naming four variables: ``Speed``, which A reads before B, its producer, is
listed; ``speed_raw``, B's own local; and ``Torque``, which C reads and nothing produces."""


class TestNamesFoundForTheGoTo:
    """``GET /api/names``: what the masthead's go-to asks as a reader types - every variable whose
    name holds the text, whatever its case, the one it spells exactly first, then the others by
    name, at most :data:`NAMES_ANSWERED` of them, each with its kind and the component the page
    opens its panel on, and how many hold the text in all."""

    @pytest.fixture
    def demo(self, tmp_path: Path) -> tuple[Api, Path]:
        return copied(tmp_path, "demo", "demo.ddd.json")

    def test_each_name_holding_the_text_whatever_its_case_by_name_with_its_component(
        self, demo: tuple[Api, Path]
    ) -> None:
        api, root = demo
        body = get(api, "/api/names", text="VALUE").body
        expected = [
            ("ValueA", "SensorHub", "components/sensor_hub.ddd.json"),
            ("ValueB", "SensorHub", "components/sensor_hub.ddd.json"),
            ("ValueC", "SensorHub", "components/sensor_hub.ddd.json"),
            ("ValueD", "SensorHub", "components/sensor_hub.ddd.json"),
            ("ValueE", "Controller", "components/controller.ddd.json"),
            ("ValueF", "Controller", "components/controller.ddd.json"),
            ("ValueG", "Controller", "components/controller.ddd.json"),
            ("ValueH", "Controller", "components/controller.ddd.json"),
            ("ValueI", "UserInterface", "components/user_interface.ddd.json"),
            ("ValueJ", "EventLogger", "subsystems/logging/event_logger.ddd.json"),
            ("ValueK", "EventLogger", "subsystems/logging/event_logger.ddd.json"),
        ]
        assert body == {
            "revision": analysed(api)[0].number,
            "total": 11,
            "names": [
                {
                    "name": name,
                    "kind": "measurement",
                    "file": posix(root, file),
                    "component": component_name,
                }
                for name, component_name, file in expected
            ],
        }

    def test_each_name_says_its_kind(self, demo: tuple[Api, Path]) -> None:
        api, _ = demo
        found = get(api, "/api/names", text="a").body["names"]
        kinds = {named["name"]: named["kind"] for named in found}
        assert (kinds["AxisA"], kinds["CurveA"], kinds["MapA"], kinds["ParameterA"]) == (
            "axis",
            "curve",
            "map",
            "parameter",
        )
        assert kinds["SoftwareLabel"] == "value_block"

    def test_the_name_the_text_spells_exactly_comes_first(self, tmp_path: Path) -> None:
        api = opened(tmp_path, NAMED_FILES)
        exact = get(api, "/api/names", text="Speed").body["names"]
        assert [named["name"] for named in exact] == ["Speed", "EngineSpeed", "speed_raw"]
        # Spelled in no name's own case, the text spells no name exactly: every one by name.
        folded = get(api, "/api/names", text="speed").body["names"]
        assert [named["name"] for named in folded] == ["EngineSpeed", "Speed", "speed_raw"]

    def test_a_name_opens_on_its_producer_and_where_none_produces_it_on_the_first_declaring_it(
        self, tmp_path: Path
    ) -> None:
        api = opened(tmp_path, NAMED_FILES)
        found = {
            named["name"]: (named["component"], Path(named["file"]).name)
            for named in get(api, "/api/names", text="e").body["names"]
        }
        assert found == {
            "EngineSpeed": ("A", "a.ddd.json"),
            # A reads it, listed first; B produces it.
            "Speed": ("B", "b.ddd.json"),
            # B keeps it, a local.
            "speed_raw": ("B", "b.ddd.json"),
            # Nothing produces it: the one declaring it.
            "Torque": ("C", "c.ddd.json"),
        }

    def test_at_most_fifty_are_answered_and_the_total_counts_every_one(
        self, tmp_path: Path
    ) -> None:
        many = [declare("output", f"Signal{number:02}") for number in range(60)]
        api = opened(
            tmp_path,
            {"p.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": component("A", *many)},
        )
        assert NAMES_ANSWERED == 50
        body = get(api, "/api/names", text="signal").body
        assert body["total"] == 60
        assert [named["name"] for named in body["names"]] == [
            f"Signal{number:02}" for number in range(50)
        ]
        # The exact name first, past the cap where the order would leave it.
        exact = get(api, "/api/names", text="Signal59").body
        assert (exact["total"], [named["name"] for named in exact["names"]]) == (1, ["Signal59"])
        narrowed = get(api, "/api/names", text="Signal5").body
        assert narrowed["total"] == 10
        assert [named["name"] for named in narrowed["names"]] == [
            f"Signal{number}" for number in range(50, 60)
        ]

    def test_a_text_no_name_holds_answers_none(self, api: Api) -> None:
        assert get(api, "/api/names", text="Torque").body == {
            "revision": 1,
            "total": 0,
            "names": [],
        }

    def test_with_no_index_it_is_refused_naming_what_did_not_load(self, tmp_path: Path) -> None:
        assert get(unloaded(tmp_path), "/api/names", text="Speed") == Reply(
            409,
            {
                "error": "unreadable",
                "message": "p.ddd.json did not load, so no variable of the project can be found",
            },
        )

    def test_with_no_index_though_every_file_read_loaded_it_names_the_description(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        api = unloaded(tmp_path)
        revision = api.session.revision
        assert revision is not None
        loaded = tuple(dataclasses.replace(file, loaded=True) for file in revision.files)
        monkeypatch.setattr(api.session, "_revision", dataclasses.replace(revision, files=loaded))
        assert get(api, "/api/names", text="Speed").body == {
            "error": "unreadable",
            "message": "p.ddd.json did not load, so no variable of the project can be found",
        }

    def test_it_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root), wait_seconds=0.01), "/api/names", text="Speed")
        assert (reply.status, reply.body["error"]) == (409, "no-project")


class TestFiles:
    def test_a_description_file_is_read(self, api: Api, root: Path) -> None:
        body = get(api, "/api/file", path=(root / "a.ddd.json").as_posix()).body
        assert body["data"]["component"]["name"] == "A"
        assert body["fingerprint"] == fingerprint((root / "a.ddd.json").read_bytes())
        assert body["error"] is None

    @pytest.mark.parametrize(
        ("content", "reason"),
        [
            ('{"component": {"name": "B", "limit": NaN}}', "'NaN' is not valid json"),
            ('{"component": {"name": "B", "name": "C"}}', "key 'name' appears twice"),
            ('{"component": {"name": "B", "limit": ' + LONG_WHOLE + "}}", TOO_MANY_DIGITS),
            (MARK * 2 + '{"component": {"name": "B"}}', MARK_SAID),
            (json.dumps({"component": {"name": "B", "description": LONE}}), LONE_SAID),
        ],
    )
    def test_a_file_the_loader_does_not_read_as_json_is_answered_as_its_reason(
        self, root: Path, content: str, reason: str
    ) -> None:
        """Parsed by python's own reader, the first was answered with a ``NaN`` that the page's
        parser turned into nothing at all, and the page went blank. The last was answered with
        python's advice to raise its bound."""
        (root / "b.ddd.json").write_text(content, encoding="utf-8")
        session = Session(root)
        session.open(root / "p.ddd.json")
        body = get(Api(session), "/api/file", path=(root / "b.ddd.json").as_posix()).body
        assert body["data"] is None
        assert reason in body["error"]
        assert "set_int_max_str_digits" not in body["error"]
        assert "utf-8-sig" not in body["error"]
        assert json.loads(json.dumps(body, allow_nan=False)) == body

    def test_a_file_outside_the_project_is_not_found(self, api: Api, root: Path) -> None:
        reply = get(api, "/api/file", path=(root / "other" / "q.ddd.json").as_posix())
        assert (reply.status, reply.body["error"]) == (404, "not-found")
        # Posix-separated, as every path the api hands the page is: this reason is drawn in the
        # same banner as the rest, and on windows it read with backslashes.
        assert (root / "other" / "q.ddd.json").as_posix() in reply.body["message"]

    @pytest.mark.parametrize("query", [{}, {"path": ""}])
    def test_a_file_request_needs_a_path(self, api: Api, query: dict[str, str]) -> None:
        assert get(api, "/api/file", **query) == Reply(
            400, {"error": "bad-request", "message": "file takes ?path="}
        )

    def test_a_file_request_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/file", path=(root / "a.ddd.json").as_posix())
        assert (reply.status, reply.body["error"]) == (409, "no-project")

    @pytest.mark.parametrize("described", [nested(97), around(97)], ids=["lists", "a-number"])
    def test_a_file_99_levels_deep_is_answered_whole(
        self, root: Path, described: Any, capsys
    ) -> None:
        """The deepest file its reply carries on every system: ``data`` is the untyped field
        itself, which pydantic-core writes 99 levels deep on Windows - and counts every value, the
        number at the bottom of a list as much as the list."""
        deep = {"component": {"name": "B", "description": described}}
        (root / "b.ddd.json").write_text(json.dumps(deep), encoding="utf-8")
        session = Session(root)
        session.open(root / "p.ddd.json")
        reply = get(Api(session), "/api/file", path=(root / "b.ddd.json").as_posix())
        assert (reply.status, reply.body["data"]) == (200, deep)
        assert capsys.readouterr() == ("", "")

    @pytest.mark.parametrize("described", [nested(98), around(98)], ids=["lists", "a-number"])
    def test_a_file_100_levels_deep_is_refused_naming_it(
        self, root: Path, described: Any, capsys
    ) -> None:
        """One level deeper, pydantic-core gives up writing the reply on Windows - ``Circular
        reference detected (depth exceeded)`` before pydantic-core 2.50, ``Maximum serialization
        depth exceeded`` from 2.50 on - answered ``500``, so it is refused on every system, the
        depth counted before anything writes it."""
        deep = {"component": {"name": "B", "description": described}}
        (root / "b.ddd.json").write_text(json.dumps(deep), encoding="utf-8")
        session = Session(root)
        session.open(root / "p.ddd.json")
        reply = get(Api(session), "/api/file", path=(root / "b.ddd.json").as_posix())
        assert reply == Reply(
            409,
            {
                "error": "unreadable",
                "message": "b.ddd.json is nested more than 99 levels deep, "
                "deeper than ddd gui can show",
            },
        )
        assert capsys.readouterr() == ("", "")


class TestAComponentsTable:
    """``GET /api/component``: the rows of a component's table, each field but the shape text
    asked of what already answers it, and the file read as ``GET /api/file`` reads it."""

    @staticmethod
    def row(api: Api, root: Path, file: str, name: str) -> dict[str, Any]:
        reply = get(api, "/api/component", file=posix(root, file))
        assert reply.status == 200, reply.body
        (found,) = [row for row in reply.body["declarations"] if row["name"] == name]
        return found

    def test_every_row_opens_a_grid_where_the_values_route_answers_one(
        self, tmp_path: Path
    ) -> None:
        """Each row's flag, paired with what ``GET /api/values`` answers of that declaration: a
        grid to draw - not text, with a shape or a row to lay cells in - or else a refusal, or
        values with no cell. Both are met, so a flag saying a grid opens where the page has none
        to draw fails this, and so does one saying none opens where it is drawn. Text, which the
        values page says is text, is no grid."""
        api = opened(tmp_path, TABLED)
        paired: dict[tuple[str, str], bool] = {}
        for file in ("a.ddd.json", "b.ddd.json"):
            reply = get(api, "/api/component", file=posix(tmp_path, file))
            assert reply.status == 200, reply.body
            for row in reply.body["declarations"]:
                values = get(api, "/api/values", name=row["name"])
                drawn = (
                    values.status == 200
                    and values.body["stated"] != "text"
                    and bool(values.body["shape"] or values.body["rows"])
                )
                assert row["grid"] is drawn, (file, row["name"], values.body)
                paired[(file, row["name"])] = row["grid"]
        assert paired == {
            ("a.ddd.json", "Block"): True,
            ("a.ddd.json", "Meas"): True,
            ("a.ddd.json", "Ax"): True,
            ("a.ddd.json", "OverStruct"): False,
            ("a.ddd.json", "Sampled"): False,
            ("a.ddd.json", "Cube"): False,
            ("a.ddd.json", "Own"): True,
            ("a.ddd.json", "Driven"): False,
            ("a.ddd.json", "Label"): False,
            ("b.ddd.json", "Own"): True,
            ("b.ddd.json", "Block"): True,
        }

    def test_a_whole_number_past_2_53_opens_its_page_which_says_why_it_draws_no_grid(
        self, tmp_path: Path
    ) -> None:
        """The flag is that the values route answers with a grid that has a cell to draw, not that
        the page can show every number in it: ``Big`` holds 2^60 + 1, which a double does not, so
        its page still opens, and the route answers it with the reason (``unshown``) the grid
        gives."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Big", "uint64", init=2**60 + 1)),
            },
        )
        assert self.row(api, tmp_path, "a.ddd.json", "Big")["grid"] is True
        values = get(api, "/api/values", name="Big")
        assert values.status == 200
        assert values.body["unshown"] == "Big"

    def test_a_value_block_naming_a_scalar_type_with_dimensions_opens_its_grid(
        self, tmp_path: Path
    ) -> None:
        api = opened(tmp_path, TABLED)
        block = self.row(api, tmp_path, "a.ddd.json", "Block")
        assert (block["type"], block["shape"], block["grid"]) == ("Speed_t", "4", True)

    def test_a_measurement_naming_a_scalar_type_means_the_type_s_unit(self, tmp_path: Path) -> None:
        api = opened(tmp_path, TABLED)
        meas = self.row(api, tmp_path, "a.ddd.json", "Meas")
        assert (meas["unit"], meas["shape"], meas["grid"]) == ("rpm", "scalar", True)

    def test_a_curve_naming_a_structure_opens_no_grid(self, tmp_path: Path) -> None:
        api = opened(tmp_path, TABLED)
        curve = self.row(api, tmp_path, "a.ddd.json", "OverStruct")
        assert (curve["shape"], curve["grid"]) == ("curve", False)

    def test_every_row_means_the_unit_the_variable_route_lists_for_its_declaration(
        self, tmp_path: Path
    ) -> None:
        """What ``GET /api/variable`` lists of each declaration: the unit it states, or the one
        the type it names fixes. A reader naming the scalar type means the type's ``rpm``
        beside a producer stating ``1/min``, which is the disagreement the analysis reports."""
        api = opened(tmp_path, TABLED)
        units: dict[tuple[str, str], str] = {}
        for file in ("a.ddd.json", "b.ddd.json"):
            path = posix(tmp_path, file)
            for row in get(api, "/api/component", file=path).body["declarations"]:
                listed = get(api, "/api/variable", name=row["name"]).body["declarations"]
                (declared,) = [entry for entry in listed if entry["path"] == path]
                raw = declared["stated"].get("unit", declared["fixed"].get("unit"))
                assert row["unit"] == ("" if raw is None else json.loads(raw)), (file, row)
                units[(file, row["name"])] = row["unit"]
        assert (units[("a.ddd.json", "Own")], units[("b.ddd.json", "Own")]) == ("1/min", "rpm")
        assert units[("a.ddd.json", "Ax")] == ""

    def test_the_reply_names_the_component_and_its_file_at_the_newest_revision(
        self, tmp_path: Path
    ) -> None:
        api = opened(tmp_path, TABLED)
        body = get(api, "/api/component", file=posix(tmp_path, "a.ddd.json")).body
        assert {key: body[key] for key in ("revision", "path", "name", "error")} == {
            "revision": 1,
            "path": posix(tmp_path, "a.ddd.json"),
            "name": "A",
            "error": None,
        }
        assert body["declarations"][6] == {
            "pointer": "component.interface[6]",
            "scope": "output",
            "name": "Own",
            "kind": "measurement",
            "type": "uint8",
            "unit": "1/min",
            "shape": "scalar",
            "grid": True,
            "description": "the engine's own speed",
        }

    @pytest.mark.parametrize(
        "text",
        [
            b'{"component": {"name": "Control", "interface": [',
            b'{"component": {"name": "Control"}, "component": {"name": "Control"}}',
            b'{"component": {"name": "Contr\xc3\x28l"}}',
            b'{"component": {"name": "Control", "x": ' + LONG_WHOLE.encode() + b"}}",
        ],
        ids=["cut short", "a key spelled twice", "no utf-8", "a number past python's digits"],
    )
    def test_a_file_that_does_not_parse_is_answered_with_the_file_route_s_reason(
        self, tmp_path: Path, text: bytes
    ) -> None:
        """One reading of "does not parse", the loader's: such a file is drawn by the Graph as a
        module not loaded, and no row of it is read - the reply carries ``GET /api/file``'s reason
        instead."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "control.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
            },
        )
        (tmp_path / "control.ddd.json").write_bytes(text)
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        api = Api(session)
        path = posix(tmp_path, "control.ddd.json")
        modules = {module["path"]: module for module in get(api, "/api/graph").body["modules"]}
        assert (modules[path]["name"], modules[path]["loaded"]) == ("control", False)
        file = get(api, "/api/file", path=path)
        assert (file.status, file.body["data"]) == (200, None)
        assert file.body["error"].startswith(f"{Path(path)} is not json: ")
        assert get(api, "/api/component", file=path) == Reply(
            200,
            {
                "revision": 1,
                "path": path,
                "name": None,
                "declarations": [],
                "error": file.body["error"],
            },
        )

    def test_a_component_that_parses_and_does_not_load_is_read_as_it_stands(
        self, tmp_path: Path
    ) -> None:
        """The Graph draws it as a module not loaded too, but its text parses, and
        ``GET /api/file`` answers it whole: its rows are read as it states them, a grid opening
        nowhere while the project does not resolve."""
        unnamed = {"component": {"interface": [declare("input", "Torque", unit="Nm")]}}
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": unnamed,
            },
        )
        path = posix(tmp_path, "b.ddd.json")
        modules = {module["path"]: module for module in get(api, "/api/graph").body["modules"]}
        assert (modules[path]["name"], modules[path]["loaded"]) == ("b", False)
        assert get(api, "/api/file", path=path).body["error"] is None
        body = get(api, "/api/component", file=path).body
        assert (body["name"], body["error"]) == (None, None)
        assert [(row["name"], row["unit"], row["grid"]) for row in body["declarations"]] == [
            ("Torque", "Nm", False)
        ]

    def test_a_name_that_is_no_text_is_answered_with_no_name_and_no_grid(
        self, tmp_path: Path
    ) -> None:
        """A file saved since the analysis, while the project's dictionary still resolves: each
        declaration named by a list or an object is answered ``200`` with no name and no grid,
        and a kind that is a list with no kind."""
        api = opened(tmp_path, TABLED)
        write_tree(tmp_path, {"b.ddd.json": NAMED_BY_NO_TEXT})
        reply = get(api, "/api/component", file=posix(tmp_path, "b.ddd.json"))
        assert reply.status == 200, reply.body
        assert [(row["name"], row["kind"], row["grid"]) for row in reply.body["declarations"]] == [
            (None, None, False),
            (None, "measurement", False),
        ]

    def test_its_rows_are_of_the_text_its_one_read_judged(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The file is read once, for its verdict and its rows alike: a save landing right after
        that read - a text cut short, which no longer parses - leaves the reply as it was before
        the save, where a second read would draw the rows of the text saved."""
        api = opened(tmp_path, TABLED)
        path = posix(tmp_path, "b.ddd.json")
        before = get(api, "/api/component", file=path)
        assert [row["name"] for row in before.body["declarations"]] == ["Own", "Block"]
        read_file = api.session.read_file

        def saved_after(asked: Path) -> session_module.FileContent:
            content = read_file(asked)
            (tmp_path / "b.ddd.json").write_bytes(b'{"component": {"name": "B", "interface": [')
            return content

        monkeypatch.setattr(api.session, "read_file", saved_after)
        assert get(api, "/api/component", file=path) == before
        said = get(api, "/api/file", path=path).body["error"]
        assert said.startswith(f"{Path(path)} is not json: ")

    def test_a_file_gone_since_the_analysis_is_answered_with_the_file_route_s_reason(
        self, api: Api, root: Path
    ) -> None:
        (root / "b.ddd.json").unlink()
        path = (root / "b.ddd.json").as_posix()
        file = get(api, "/api/file", path=path)
        assert file.body["error"].startswith(f"{Path(path)} cannot be read: ")
        component = get(api, "/api/component", file=path)
        assert (component.status, component.body["declarations"]) == (200, [])
        assert component.body["error"] == file.body["error"]

    @pytest.mark.parametrize(
        ("described", "status"),
        [(nested(97), 200), (around(97), 200), (nested(98), 409), (around(98), 409)],
        ids=["99-levels-of-lists", "99-levels-to-a-number", "100-of-lists", "100-to-a-number"],
    )
    def test_a_file_is_refused_for_its_depth_where_the_file_route_refuses_it(
        self, root: Path, described: Any, status: int
    ) -> None:
        deep = {"component": {"name": "B", "description": described}}
        (root / "b.ddd.json").write_text(json.dumps(deep), encoding="utf-8")
        session = Session(root)
        session.open(root / "p.ddd.json")
        api = Api(session)
        path = (root / "b.ddd.json").as_posix()
        file = get(api, "/api/file", path=path)
        component = get(api, "/api/component", file=path)
        assert (file.status, component.status) == (status, status)
        if status == 409:
            assert component == file
        else:
            assert (component.body["name"], component.body["error"]) == ("B", None)

    def test_a_file_that_is_no_description_of_the_project_is_refused_as_the_file_route_does(
        self, api: Api, root: Path
    ) -> None:
        path = (root / "other" / "q.ddd.json").as_posix()
        refused = get(api, "/api/file", path=path)
        assert (refused.status, refused.body["error"]) == (404, "not-found")
        assert get(api, "/api/component", file=path) == refused

    def test_a_component_request_needs_an_open_project(self, root: Path) -> None:
        api = Api(Session(root))
        path = (root / "a.ddd.json").as_posix()
        refused = get(api, "/api/component", file=path)
        assert (refused.status, refused.body["error"]) == (409, "no-project")
        assert refused == get(api, "/api/file", path=path)

    def test_a_project_whose_own_description_did_not_load_has_no_rows(self, tmp_path: Path) -> None:
        """Its index was never built, so no type is known to read a row's unit or shape by: its
        description, the one file of the revision, is answered with no rows, though it states a
        component's interface beside its project, which no description may."""
        both = {
            "project": {"name": "P", "includes": 3},
            **component("X", declare("output", "Speed", typename="Speed_t")),
        }
        api = opened(tmp_path, {"p.ddd.json": both})
        assert api.session.revision is not None and api.session.revision.index is None
        path = posix(tmp_path, "p.ddd.json")
        assert get(api, "/api/file", path=path).body["error"] is None
        assert get(api, "/api/component", file=path) == Reply(
            200, {"revision": 1, "path": path, "name": None, "declarations": [], "error": None}
        )

    def test_asking_writes_nothing(self, tmp_path: Path) -> None:
        api = opened(tmp_path, TABLED)

        def files() -> dict[Path, bytes]:
            return {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}

        before = files()
        for file in ("a.ddd.json", "b.ddd.json", "types.ddd.json", "p.ddd.json"):
            assert get(api, "/api/component", file=posix(tmp_path, file)).status == 200
        assert files() == before
        assert api.session.revision is not None and api.session.revision.number == 1


class TestWhatTheSessionServes:
    """``ddd gui`` serves the directory it was started in, and the open project's own where that
    lies elsewhere: a file the page reads, writes or previews by its path lies in one of them.
    What the open project *includes* is wider than that and is the project's own business - a
    directory up is where a shared vocabulary lives - and an edit may add such an entry. The
    analysis reads a file so included, and the routes answering from it answer what it states;
    named by its path, it is refused, read or edited alike.
    """

    @pytest.fixture
    def reaching_out(self, tmp_path: Path) -> tuple[Api, Path]:
        """A project under the root, its ``includes`` edited to name a file above the root -
        the escape, step one - and that file, which declares the same variable in another unit.
        """
        write_tree(
            tmp_path,
            {
                "outside.ddd.json": component("S", declare("output", "Speed", unit="rpm")),
                "inside/p.ddd.json": project("P", "a.ddd.json"),
                "inside/a.ddd.json": component("A", declare("input", "Speed", unit="km/h")),
            },
        )
        inside = tmp_path / "inside"
        session = Session(inside)
        session.open(inside / "p.ddd.json")
        api = Api(session, inside / "p.ddd.json", wait_seconds=0.05)
        described = inside / "p.ddd.json"
        added = post(
            api,
            "/api/edit",
            {
                "changes": [
                    {
                        "file": described.as_posix(),
                        "fingerprint": fingerprint(described.read_bytes()),
                        "operations": [
                            {
                                "op": "insert",
                                "pointer": "project.includes[1]",
                                "raw": '"../outside.ddd.json"',
                            }
                        ],
                    }
                ],
                "label": "one more include",
            },
        )
        assert added.status == 200
        outside = (tmp_path / "outside.ddd.json").resolve()
        revision = api.session.revision
        assert revision is not None
        # Step one worked: the file above the root is a file of the open project now. Asserted
        # here so no test below can pass by the edit having been refused instead.
        assert outside in {file.path for file in revision.files}
        return api, outside

    def test_a_file_outside_them_is_not_read(self, reaching_out: tuple[Api, Path]) -> None:
        api, outside = reaching_out
        reply = get(api, "/api/file", path=outside.as_posix())
        assert (reply.status, reply.body["error"]) == (404, "not-found")
        assert outside.as_posix() in reply.body["message"]
        assert api.session.root.as_posix() in reply.body["message"]

    def test_an_edit_of_a_file_outside_them_is_refused(
        self, reaching_out: tuple[Api, Path]
    ) -> None:
        """Refused though the fingerprint is right: read from disk here, since no route hands such a
        file over."""
        api, outside = reaching_out
        reply = post(
            api,
            "/api/edit",
            {
                "changes": [
                    {
                        "file": outside.as_posix(),
                        "fingerprint": fingerprint(outside.read_bytes()),
                        "operations": [{"op": "set", "pointer": UNIT, "raw": '"km/h"'}],
                    }
                ],
                "label": "the unit of Speed",
            },
        )
        assert (reply.status, reply.body["error"]) == (404, "not-found")
        assert outside.read_bytes() == json.dumps(
            component("S", declare("output", "Speed", unit="rpm")), indent=2
        ).encode("utf-8")

    def test_a_settlement_reaching_a_file_outside_them_is_refused(
        self, reaching_out: tuple[Api, Path]
    ) -> None:
        """A preview carries the very lines it would change, so offering this one would show a
        file the page may not read - and the edit it offers would then be refused anyway."""
        api, outside = reaching_out
        reply = get(api, "/api/settle", name="Speed", key="unit", raw='"km/h"')
        assert (reply.status, reply.body["error"]) == (404, "not-found")
        assert outside.as_posix() in reply.body["message"]

    def test_a_settlement_reaching_only_served_files_is_offered(
        self, reaching_out: tuple[Api, Path]
    ) -> None:
        """The other way round on the same project: the value settled on is the one the file
        above the root already spells, so nothing there has to change and the preview stands."""
        api, _ = reaching_out
        reply = get(api, "/api/settle", name="Speed", key="unit", raw='"rpm"')
        assert reply.status == 200
        assert [Path(change["file"]).name for change in reply.body["changes"]] == ["a.ddd.json"]

    def test_a_project_named_from_outside_the_root_is_served_with_its_own_directory(
        self, tmp_path: Path
    ) -> None:
        """``ddd gui ../elsewhere/p.ddd.json`` serves the directory it was started in - where
        the picker looks - and the project the operator named, whose own directory that operator
        named just as plainly. Confined to the root alone, that invocation would answer a banner
        in place of every component's table.
        """
        write_tree(
            tmp_path,
            {
                "work/.keep": "",
                "elsewhere/p.ddd.json": project("P", "a.ddd.json"),
                "elsewhere/a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
            },
        )
        described = tmp_path / "elsewhere" / "p.ddd.json"
        session = Session(tmp_path / "work")
        session.open(described)
        api = Api(session, described, wait_seconds=0.05)
        reply = get(api, "/api/file", path=(tmp_path / "elsewhere" / "a.ddd.json").as_posix())
        assert reply.status == 200
        assert reply.body["data"]["component"]["name"] == "A"


class TestDictionaryAndChecks:
    def test_the_dictionary_of_the_current_revision_is_served(self, api: Api) -> None:
        body = get(api, "/api/dictionary").body
        assert body["revision"] == 1
        assert body["dictionary"]["name"] == "P"

    def test_a_project_that_does_not_resolve_has_no_dictionary(self, root: Path) -> None:
        (root / "b.ddd.json").write_text("{", encoding="utf-8")
        session = Session(root)
        session.open(root / "p.ddd.json")
        assert get(Api(session), "/api/dictionary").body["dictionary"] is None

    def test_the_dictionary_needs_an_open_project(self, root: Path) -> None:
        assert get(Api(Session(root)), "/api/dictionary").status == 409

    BLOCKED: Final = {
        "object": lambda depth: {
            "p.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component(
                "A", declare("output", "Speed", extensions={"deep": block(depth)})
            ),
        },
        "instance": lambda depth: {
            "p.ddd.json": project("P", "t.ddd.json", "a.ddd.json"),
            "t.ddd.json": types(struct_type("Sample_t")),
            "a.ddd.json": component(
                "A",
                declare("output", "Inlet", typename="Sample_t", extensions={"deep": block(depth)}),
            ),
        },
        "project": lambda depth: {
            "p.ddd.json": project("P", "a.ddd.json", extensions={"deep": block(depth)}),
            "a.ddd.json": component("A", declare("output", "Speed")),
        },
    }
    """A project holding one extension block ``depth`` levels deep: on an object, on a structured
    object - which the dictionary lists under ``instances`` rather than ``objects`` - or among the
    project's own settings, under the dictionary's ``extensions``."""

    @pytest.mark.parametrize(
        ("holder", "where"),
        [
            ("object", ("objects", "Speed")),
            ("instance", ("instances", "Inlet")),
            ("project", None),
        ],
    )
    def test_the_deepest_block_the_dictionary_carries_is_answered(
        self, tmp_path: Path, holder: str, where: tuple[str, str] | None, capsys
    ) -> None:
        """The loader holds a block to 64 levels, and pydantic-core writes the dictionary's
        untyped json 99 levels deep on Windows: an object's block sits three levels down it - the
        dictionary's ``objects`` or ``instances``, the object, its ``extensions`` - and the
        project's own one, under ``extensions`` alone, each written whole."""
        api = carried(tmp_path, self.BLOCKED[holder](MAX_VALUE_DEPTH))
        reply = get(api, "/api/dictionary")
        assert reply.status == 200
        dictionary = reply.body["dictionary"]
        if where is None:
            assert dictionary["extensions"] == {"deep": block(MAX_VALUE_DEPTH)}
        else:
            listed, name = where
            entry = next(entry for entry in dictionary[listed] if entry["name"] == name)
            assert entry["extensions"] == {"deep": block(MAX_VALUE_DEPTH)}
        assert capsys.readouterr() == ("", "")

    @pytest.mark.parametrize(
        ("holder", "bound", "file"),
        [
            ("object", "OBJECT_BLOCK_DEPTH", "a.ddd.json"),
            ("instance", "OBJECT_BLOCK_DEPTH", "a.ddd.json"),
            ("project", "PROJECT_BLOCK_DEPTH", "p.ddd.json"),
        ],
    )
    def test_a_block_a_level_deeper_is_refused_naming_its_file(
        self, tmp_path: Path, holder: str, bound: str, file: str, monkeypatch, capsys
    ) -> None:
        """One level deeper than its reply carries, writing the reply failed on Windows -
        ``Circular reference detected (depth exceeded)`` before pydantic-core 2.50, ``Maximum
        serialization depth exceeded`` from 2.50 on - answered ``500``, so every block is measured
        before anything writes it, on every system, and the refusal names the file that states it.
        A block a file states is one the loader took, which every reply carries: met here by a
        bound lowered below it, the rule standing for what a plugin's model makes of a block."""
        monkeypatch.setattr(depth_module, bound, MAX_VALUE_DEPTH - 1)
        api = carried(tmp_path, self.BLOCKED[holder](MAX_VALUE_DEPTH))
        assert get(api, "/api/dictionary") == Reply(
            409,
            {
                "error": "unreadable",
                "message": f"{file} holds an extension block nested more than "
                f"{MAX_VALUE_DEPTH - 1} levels deep, deeper than ddd gui can show",
            },
        )
        assert capsys.readouterr() == ("", "")

    @pytest.mark.parametrize(
        ("holder", "where"),
        [
            ("object", "component.interface[0].definition.extensions.deep"),
            ("instance", "component.interface[0].definition.extensions.deep"),
            ("project", "project.extensions.deep"),
        ],
    )
    def test_a_block_deeper_than_the_loader_takes_leaves_no_dictionary(
        self, tmp_path: Path, holder: str, where: str, capsys
    ) -> None:
        """Held to 64 levels by the loader, as an ``init`` is: a block nested deeper is the
        load's ``schema`` finding, at the block, and a project that does not load has no
        dictionary to answer."""
        api = carried(tmp_path, self.BLOCKED[holder](MAX_VALUE_DEPTH + 1))
        reply = get(api, "/api/dictionary")
        assert (reply.status, reply.body["dictionary"]) == (200, None)
        revision = api.session.revision
        assert revision is not None
        assert [
            (filed.diagnostic.check, filed.diagnostic.location.pointer, filed.diagnostic.message)
            for filed in revision.findings
            if filed.diagnostic.location is not None
        ] == [("schema", where, BLOCK_TOO_DEEP)]
        assert capsys.readouterr() == ("", "")

    def test_a_block_a_sub_project_states_is_refused_naming_that_project(
        self, tmp_path: Path, monkeypatch, capsys
    ) -> None:
        """A plugin's settings are stated by one project file of the tree, which need not be the
        root: the refusal names the one that states them."""
        monkeypatch.setattr(depth_module, "PROJECT_BLOCK_DEPTH", MAX_VALUE_DEPTH - 1)
        api = carried(
            tmp_path,
            {
                "p.ddd.json": project("P", "sub/s.ddd.json"),
                "sub/s.ddd.json": project(
                    "S", "a.ddd.json", extensions={"deep": block(MAX_VALUE_DEPTH)}
                ),
                "sub/a.ddd.json": component("A", declare("output", "Speed")),
            },
        )
        assert get(api, "/api/dictionary") == Reply(
            409,
            {
                "error": "unreadable",
                "message": "s.ddd.json holds an extension block nested more than 63 levels "
                "deep, deeper than ddd gui can show",
            },
        )
        assert capsys.readouterr() == ("", "")

    @pytest.mark.parametrize(
        "now",
        [project("S", "a.ddd.json"), "{", {"component": {"name": "S"}}],
        ids=["without-the-block", "not-json", "not-a-project"],
    )
    def test_settings_no_project_file_states_any_more_are_refused_naming_the_plugin(
        self, tmp_path: Path, now: object, monkeypatch, capsys
    ) -> None:
        """The dictionary keeps a plugin's settings, not the file that stated them, which is read
        again to be named - and may have changed since the analysis read it. Named by no file
        then, the sentence names the plugin whose settings they are."""
        monkeypatch.setattr(depth_module, "PROJECT_BLOCK_DEPTH", MAX_VALUE_DEPTH - 1)
        api = carried(
            tmp_path,
            {
                "p.ddd.json": project("P", "sub/s.ddd.json"),
                "sub/s.ddd.json": project(
                    "S", "a.ddd.json", extensions={"deep": block(MAX_VALUE_DEPTH)}
                ),
                "sub/a.ddd.json": component("A", declare("output", "Speed")),
            },
        )
        write_tree(tmp_path, {"sub/s.ddd.json": now})
        assert get(api, "/api/dictionary") == Reply(
            409,
            {
                "error": "unreadable",
                "message": "the settings of plugin 'deep', which no project file states any "
                "more, are nested more than 63 levels deep, deeper than ddd gui can show",
            },
        )
        assert capsys.readouterr() == ("", "")

    @pytest.mark.parametrize(("bound", "status"), [(67, 200), (66, 409)])
    def test_a_reply_deeper_than_the_serializer_writes_is_refused_by_the_net(
        self, tmp_path: Path, bound: int, status: int, monkeypatch: pytest.MonkeyPatch, capsys
    ) -> None:
        """An init is a recursive value, which the loader holds to 64 lists
        (:data:`ddd.models.common.MAX_VALUE_DEPTH`) - one deeper than its shape is found
        ``init-invalid``, after which the project still resolves - and written two levels down the
        dictionary's untyped json, under ``objects`` and the object: 67 levels in all, which the
        serializer writes on every system. Past the levels it writes, the reply is refused before
        it is written, by the net every reply is written through rather than by a rule of this
        route's own: met here by a bound lowered below the reply."""
        monkeypatch.setattr(depth_module, "SERIALIZED_DEPTH", bound)
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Speed", unit="rpm", dimensions=[1], init=around(65))
                ),
            },
        )
        reply = get(api, "/api/dictionary")
        if status == 200:
            speed = next(o for o in reply.body["dictionary"]["objects"] if o["name"] == "Speed")
            assert (reply.status, speed["init"]) == (200, around(65))
        else:
            assert reply == Reply(
                409,
                {
                    "error": "unreadable",
                    "message": f"this answer is nested more than {bound} levels deep, "
                    "deeper than ddd gui can show",
                },
            )
        assert capsys.readouterr() == ("", "")

    def test_the_built_in_checks_are_listed_without_a_project(self, root: Path) -> None:
        checks = get(Api(Session(root)), "/api/checks").body["checks"]
        assert [c["check"] for c in checks] == list(CHECKS)
        assert set(checks[0]) == {
            "check",
            "default_severity",
            "description",
            "overridable",
            "needs_every_component",
            "comparison",
        }

    def test_the_checks_of_the_open_projects_plugins_follow(self, api: Api, monkeypatch) -> None:
        from dataclasses import replace

        from ddd.diagnostics import CheckInfo, Severity

        revision = api.session.revision
        assert revision is not None
        extra = CheckInfo("demo/tagged", Severity.WARNING, "a demonstration check")
        monkeypatch.setattr(api.session, "_revision", replace(revision, checks=(extra,)))
        assert get(api, "/api/checks").body["checks"][-1]["check"] == "demo/tagged"


class TestGraph:
    COMPONENTS: Final = {
        "components/controller.ddd.json": "Controller",
        "components/sensor_hub.ddd.json": "SensorHub",
        "components/user_interface.ddd.json": "UserInterface",
        "subsystems/logging/event_logger.ddd.json": "EventLogger",
    }
    """Every component of examples/demo, by its path relative to the project."""

    FLOWS: Final = {
        ("components/controller.ddd.json", "components/user_interface.ddd.json"),
        ("components/controller.ddd.json", "subsystems/logging/event_logger.ddd.json"),
        ("components/sensor_hub.ddd.json", "components/controller.ddd.json"),
        ("components/sensor_hub.ddd.json", "components/user_interface.ddd.json"),
        ("components/sensor_hub.ddd.json", "subsystems/logging/event_logger.ddd.json"),
        ("components/user_interface.ddd.json", "subsystems/logging/event_logger.ddd.json"),
        ("subsystems/logging/event_logger.ddd.json", "components/user_interface.ddd.json"),
    }
    """Every producing-consuming pair examples/demo's dictionary puts a flow between."""

    @pytest.fixture
    def demo(self, tmp_path: Path) -> tuple[Api, Path]:
        """``ddd gui``'s api over a copy of examples/demo, and where the copy is: at revision 2,
        its sub-project's own component costing opening one analysis more."""
        root = tmp_path / "demo"
        shutil.copytree(EXAMPLES / "demo", root)
        session = Session(root)
        session.open(root / "demo.ddd.json")
        return Api(session, root / "demo.ddd.json"), root.resolve()

    def test_the_demo_lists_its_modules_and_the_flows_between_them(
        self, demo: tuple[Api, Path]
    ) -> None:
        api, root = demo
        body = get(api, "/api/graph").body
        assert body["revision"] == 2
        modules = {m["path"]: m for m in body["modules"]}
        assert set(modules) == {(root / suffix).as_posix() for suffix in self.COMPONENTS}
        for suffix, name in self.COMPONENTS.items():
            module = modules[(root / suffix).as_posix()]
            assert (module["name"], module["loaded"]) == (name, True)
            assert module["findings"] == {"error": 0, "warning": 0, "info": 0}
        pairs = {(f["from"], f["to"]) for f in body["flows"]}
        assert pairs == {
            ((root / source).as_posix(), (root / target).as_posix())
            for source, target in self.FLOWS
        }
        assert all(f["severity"] is None and f["disagreements"] == [] for f in body["flows"])

    def test_a_structured_variable_draws_its_arrow(self, tmp_path: Path) -> None:
        """examples/structures: ``Inlet`` is a structure owned by Sensing and read by Monitoring,
        so it is among the dictionary's instances, and the flow carries it."""
        root = copied_example(tmp_path, "structures")
        session = Session(root)
        session.open(root / "project.ddd.json")
        body = get(Api(session, root / "project.ddd.json"), "/api/graph").body
        (flow,) = body["flows"]
        assert (flow["from"], flow["to"]) == (
            (root / "sensing.ddd.json").resolve().as_posix(),
            (root / "monitoring.ddd.json").resolve().as_posix(),
        )
        assert "Inlet" in flow["objects"]

    def test_a_revision_that_resolved_a_dictionary_says_so(self, demo: tuple[Api, Path]) -> None:
        api, _ = demo
        assert get(api, "/api/graph").body["dictionary"] is True

    def test_a_revision_with_no_dictionary_says_so_and_answers_the_modules_alone(
        self, root: Path
    ) -> None:
        """What the page shows its "no dictionary" banner for: it is told, rather than guessing
        it from an answer a project whose modules share nothing gives just as well."""
        (root / "b.ddd.json").write_text('{"component": {}}', encoding="utf-8")
        session = Session(root)
        session.open(root / "p.ddd.json")
        body = get(Api(session), "/api/graph").body
        assert body["dictionary"] is False
        assert [module["name"] for module in body["modules"]] == ["A", "b"]
        assert body["flows"] == []

    def test_a_disagreement_with_the_producer_colours_the_flow(
        self, demo: tuple[Api, Path]
    ) -> None:
        api, root = demo
        controller = root / "components" / "controller.ddd.json"
        edit = {
            "changes": [
                {
                    "file": controller.as_posix(),
                    "fingerprint": fingerprint(controller.read_bytes()),
                    "operations": [{"op": "set", "pointer": UNIT, "raw": json.dumps("rpm")}],
                }
            ],
            "label": "the unit of ValueA",
        }
        assert post(api, "/api/edit", edit).status == 200
        body = get(api, "/api/graph").body
        sensor_hub = (root / "components" / "sensor_hub.ddd.json").as_posix()
        flow = next(
            f for f in body["flows"] if (f["from"], f["to"]) == (sensor_hub, controller.as_posix())
        )
        assert flow["severity"] == "error"
        assert any(
            (d["check"], d["object"], d["severity"]) == ("definition-mismatch", "ValueA", "error")
            for d in flow["disagreements"]
        )
        assert all(f["severity"] is None for f in body["flows"] if f is not flow)

    @staticmethod
    def disagreeing_past_a_dropped_declaration(tmp_path: Path, *after: dict[str, Any]) -> Api:
        """W writing ``Inlet``, a structure, ``Speed`` and ``Temp``, and R reading ``Inlet``, then
        ``Other`` of a type nobody declares - which the analysis drops, leaving it out of the
        dictionary's declarations of R - then ``Speed`` in another unit, the disagreement, at
        ``component.interface[2]``, then ``after``."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "t.ddd.json", "w.ddd.json", "r.ddd.json"),
                "t.ddd.json": types(struct_type("Inlet_t")),
                "w.ddd.json": component(
                    "W",
                    declare("output", "Inlet", typename="Inlet_t"),
                    declare("output", "Speed", unit="rpm"),
                    declare("output", "Temp", unit="degC"),
                ),
                "r.ddd.json": component(
                    "R",
                    declare("input", "Inlet", typename="Inlet_t"),
                    declare("input", "Other", typename="Nope_t"),
                    declare("input", "Speed", unit="krpm"),
                    *after,
                ),
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        return Api(session, tmp_path / "p.ddd.json")

    def test_a_disagreement_names_the_declaration_it_is_filed_at(self, tmp_path: Path) -> None:
        """The third of R's declarations is ``Speed``, though the third the analysis kept is
        ``Temp``."""
        api = self.disagreeing_past_a_dropped_declaration(
            tmp_path, declare("input", "Temp", unit="degC")
        )
        (flow,) = get(api, "/api/graph").body["flows"]
        assert flow["objects"] == ["Inlet", "Speed", "Temp"]
        assert [(d["object"], d["check"]) for d in flow["disagreements"]] == [
            ("Speed", "definition-mismatch")
        ]

    def test_a_disagreement_stays_on_its_arrow_where_the_name_kept_there_flows_nowhere(
        self, tmp_path: Path
    ) -> None:
        """The third declaration R's analysis kept is its own local, which flows nowhere, so read by
        position the disagreement would leave the arrow, which would read as agreeing."""
        api = self.disagreeing_past_a_dropped_declaration(tmp_path, declare("local", "Mine"))
        (flow,) = get(api, "/api/graph").body["flows"]
        assert flow["severity"] == "error"
        assert [d["object"] for d in flow["disagreements"]] == ["Speed"]

    def test_the_graph_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/graph")
        assert (reply.status, reply.body["error"]) == (409, "no-project")

    def test_a_component_that_does_not_load_is_a_module_with_no_flow(self, tmp_path: Path) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": '{"component": {}}',
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        body = get(Api(session), "/api/graph").body
        modules = {m["path"]: m for m in body["modules"]}
        broken = (tmp_path / "b.ddd.json").resolve().as_posix()
        assert (modules[broken]["loaded"], modules[broken]["name"]) == (False, "b")
        assert body["flows"] == []

    @pytest.mark.parametrize(
        "text",
        [
            b'{"component": {"name": "Control", "interface": [',
            b'{"component": {"name": "Control"}, "component": {"name": "Control"}}',
            b'{"component": {"name": "Contr\xc3\x28l"}}',
            b'{"component": {"name": "Control", "x": ' + LONG_WHOLE.encode() + b"}}",
        ],
        ids=["cut short", "a key spelled twice", "no utf-8", "a number past python's digits"],
    )
    def test_a_description_that_does_not_parse_is_a_module_named_by_its_file(
        self, tmp_path: Path, text: bytes
    ) -> None:
        """No reading tells what it is, so it is drawn as the component it may be, as a
        vocabulary file that does not parse is too: named by its file's stem and not loaded,
        beside the modules that loaded, with no flow while the project has no dictionary."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "control.ddd.json", "units.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "units.ddd.json": '{"units": [',
            },
        )
        (tmp_path / "control.ddd.json").write_bytes(text)
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        body = get(Api(session), "/api/graph").body
        assert [(m["name"], m["loaded"]) for m in body["modules"]] == [
            ("A", True),
            ("control", False),
            ("units", False),
        ]
        assert body["flows"] == []

    @pytest.mark.parametrize(
        "text",
        [
            b"\xff\xfe" + json.dumps(component("Control")).encode("utf-16-le"),
            json.dumps(component("Control \N{DEGREE SIGN}C"), ensure_ascii=False).encode("cp1252"),
        ],
        ids=["utf-16, as windows powershell 5.1 redirects", "windows-1252"],
    )
    def test_a_description_of_no_utf_8_a_pattern_names_among_others_is_a_module(
        self, tmp_path: Path, text: bytes
    ) -> None:
        """The loader files its error at the entry, which names several files, and the analysis's
        record of each file it read tells which of them held no text: that one is drawn as the
        component it may be, named by its file's stem and not loaded, where a file of the same
        pattern stating no kind is no module."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "comps/*.ddd.json"),
                "comps/a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "comps/listed.ddd.json": [1, 2],
            },
        )
        (tmp_path / "comps" / "control.ddd.json").write_bytes(text)
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        body = get(Api(session), "/api/graph").body
        assert [(m["name"], m["loaded"]) for m in body["modules"]] == [
            ("A", True),
            ("control", False),
        ]

    def test_a_description_that_parses_and_is_no_component_is_no_module(
        self, tmp_path: Path
    ) -> None:
        """Of the files that did not load, the Graph draws only those the loader read no document
        from: not one that states no kind, nor one of another kind failing its model, nor one
        that is not there."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project(
                    "P",
                    "a.ddd.json",
                    "named.ddd.json",
                    "listed.ddd.json",
                    "units.ddd.json",
                    "sub.ddd.json",
                    "missing.ddd.json",
                ),
                "a.ddd.json": component("A"),
                "named.ddd.json": {"name": "X"},
                "listed.ddd.json": [1, 2],
                "units.ddd.json": {"units": 5},
                "sub.ddd.json": {"project": {"name": "S", "includes": [], "unexpected": 1}},
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        revision = session.revision
        assert revision is not None
        unloaded = {file.path.name for file in revision.files if not file.loaded}
        assert unloaded >= {"named.ddd.json", "listed.ddd.json", "units.ddd.json", "sub.ddd.json"}
        body = get(Api(session), "/api/graph").body
        assert [m["name"] for m in body["modules"]] == ["A"]

    def test_the_project_s_own_description_that_does_not_parse_is_no_module(
        self, tmp_path: Path
    ) -> None:
        """Saved cut short once it is open, the project's own description is the one whose text
        the Graph never draws."""
        api = opened(
            tmp_path, {"p.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": component("A")}
        )
        (tmp_path / "p.ddd.json").write_text('{"project": {"name": "P", "includes": [', "utf-8")
        assert api.session.poll() is True
        assert get(api, "/api/graph").body["modules"] == []

    def test_a_component_named_in_capitals_is_named_by_its_file_without_the_suffix(
        self, tmp_path: Path
    ) -> None:
        """A module that did not load is named by its file's stem, the suffix taken off in
        whatever case it is spelt, as the tool reads a description's name."""
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "Broken.DDD.JSON"),
                "Broken.DDD.JSON": '{"component": {}}',
            },
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        (module,) = get(Api(session), "/api/graph").body["modules"]
        assert (module["loaded"], module["name"]) == (False, "Broken")


class TestEdit:
    def test_an_edit_is_written_and_its_number_answered(self, api: Api, root: Path) -> None:
        reply = post(api, "/api/edit", unit_edit(api, root, "Hz"))
        assert reply.status == 200
        assert reply.body["edit"] == 1
        target = (root / "b.ddd.json").resolve()
        assert reply.body["files"] == [
            {"path": target.as_posix(), "fingerprint": fingerprint(target.read_bytes())}
        ]
        assert '"unit": "Hz"' in target.read_text(encoding="utf-8")

    def test_an_edit_whose_raw_value_is_a_fractional_number_is_written_as_typed(
        self, api: Api, root: Path
    ) -> None:
        """``1.0`` must not become ``1``: contract.Operation.raw is a str pydantic never parses,
        and the value it carries reaches the file exactly as it was sent, decimal point kept."""
        target = root / "b.ddd.json"
        edit = {
            "changes": [
                {
                    "file": target.as_posix(),
                    "fingerprint": fingerprint(target.read_bytes()),
                    "operations": [{"op": "set", "pointer": UNIT, "raw": "1.0"}],
                }
            ],
            "label": "the unit of Speed",
        }
        assert post(api, "/api/edit", edit).status == 200
        assert '"unit": 1.0' in target.read_text(encoding="utf-8")

    @staticmethod
    def described(target: Path, raw: str) -> dict[str, Any]:
        """An edit writing ``raw`` as the description of ``target``'s first declaration."""
        return {
            "changes": [
                {
                    "file": target.as_posix(),
                    "fingerprint": fingerprint(target.read_bytes()),
                    "operations": [
                        {
                            "op": "set",
                            "pointer": "component.interface[0].definition.description",
                            "raw": raw,
                        }
                    ],
                }
            ],
            "label": "a nested description",
        }

    def test_a_value_64_levels_deep_is_written(self, api: Api, root: Path) -> None:
        """As deep as json a query carries (``MAX_DEPTH``), and well short of what the page can
        show once it is written."""
        target = root / "a.ddd.json"
        assert post(api, "/api/edit", self.described(target, "[" * 64 + "]" * 64)).status == 200
        written = json.loads(target.read_text(encoding="utf-8"))
        assert written["component"]["interface"][0]["definition"]["description"] == nested(64)

    def test_a_value_65_levels_deep_is_refused_in_the_engines_own_words(
        self, api: Api, root: Path
    ) -> None:
        """Refused before the engine is asked, which lays out values hundreds of levels deeper:
        the page would then write a file it could not show (``FILE_DEPTH``)."""
        target = root / "a.ddd.json"
        before = target.read_bytes()
        raw = "[" * 65 + "]" * 65
        assert post(api, "/api/edit", self.described(target, raw)) == Reply(
            409,
            {
                "error": "invalid",
                "message": f"{target}: {raw!r} is not one json value: "
                "the json is nested too deeply to read",
            },
        )
        assert target.read_bytes() == before

    @pytest.mark.parametrize(
        ("raw", "number"),
        [("1e999", "1e999"), ('{"max": -1e999}', "-1e999"), ("[1, 2.5e400]", "2.5e400")],
        ids=["alone", "in-an-object", "in-an-array"],
    )
    def test_a_value_holding_a_number_too_large_to_be_finite_is_refused(
        self, api: Api, root: Path, raw: str, number: str
    ) -> None:
        """As the same text in a query is (``ddd.gui.queries.json_text``): ``1e999`` reads as
        infinity, which DDD has no representation for. Written, it was shown back as ``null``,
        which is how pydantic writes infinity, and the analysis filed a finding of the file it
        made. Refused before the engine is asked, in its own words."""
        target = root / "a.ddd.json"
        before = target.read_bytes()
        assert post(api, "/api/edit", self.described(target, raw)) == Reply(
            409,
            {
                "error": "invalid",
                "message": f"{target}: {raw!r} is not one json value: '{number}' is not a "
                "finite number; DDD has no representation for it",
            },
        )
        assert target.read_bytes() == before

    def test_a_value_json_cannot_read_is_the_engines_to_refuse_in_its_own_order(
        self, api: Api, root: Path
    ) -> None:
        """Only a value json reads is judged before the engine is asked, as it was: one it
        cannot read at all is refused by the engine, after what the engine refuses first - here,
        a file changed since the edit was computed."""
        edit = unit_edit(api, root, "Hz")
        edit["changes"][0]["operations"][0]["raw"] = "not json"
        (root / "b.ddd.json").write_text("{}", encoding="utf-8")
        assert post(api, "/api/edit", edit) == Reply(
            409,
            {
                "error": "stale",
                "message": f"{root / 'b.ddd.json'} changed on disk since it was read",
            },
        )

    def test_a_stale_edit_is_a_refusal_the_page_can_act_on(self, api: Api, root: Path) -> None:
        edit = unit_edit(api, root, "Hz")
        (root / "b.ddd.json").write_text("{}", encoding="utf-8")
        reply = post(api, "/api/edit", edit)
        assert (reply.status, reply.body["error"]) == (409, "stale")

    def test_a_stale_edit_stays_a_refusal_where_its_analysis_fails_and_cannot_be_printed(
        self, root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A stale refusal asks for an analysis, and one that raises is printed where the
        terminal can be written: where it cannot, the line is lost and the answer is still the
        refusal's ``409``, never the failing print's server error."""

        session = SecondFailsInTheCall(root)
        session.open(root / "p.ddd.json")
        api = Api(session, root / "p.ddd.json", wait_seconds=0.05)
        edit = unit_edit(api, root, "Hz")
        (root / "b.ddd.json").write_text("{}", encoding="utf-8")
        monkeypatch.setattr(sys, "stderr", Unwritable())
        reply = post(api, "/api/edit", edit)
        assert (reply.status, reply.body["error"], session.analyses) == (409, "stale", 2)

    def test_an_edit_the_disk_refused_is_a_refusal_the_page_can_act_on(
        self, api: Api, root: Path, monkeypatch
    ) -> None:
        """``unwritable`` names what the disk refused, and the files it could not put back where
        there are any: the reader's to mend, ``409``, never ddd gui failing on the request."""

        def unwritable(changes, label):
            raise EditError(UNWRITABLE, "disk full")

        monkeypatch.setattr(api.session, "edit", unwritable)
        reply = post(api, "/api/edit", unit_edit(api, root, "Hz"))
        assert (reply.status, reply.body["error"]) == (409, "unwritable")

    def test_an_edit_refused_with_a_code_no_page_acts_on_is_a_server_error(
        self, api: Api, root: Path, monkeypatch
    ) -> None:
        """A code missing from :data:`~ddd.gui.api.REFUSALS` is the server's own failure, ``500``:
        a refusal added to the engine and not to that list is said to be a fault, not a refusal
        the page can act on."""

        def unlisted(changes, label):
            raise EditError("unlisted", "a refusal no page acts on")

        monkeypatch.setattr(api.session, "edit", unlisted)
        reply = post(api, "/api/edit", unit_edit(api, root, "Hz"))
        assert reply == Reply(500, {"error": "unlisted", "message": "a refusal no page acts on"})

    def test_an_edit_of_a_read_only_file_is_refused_in_a_sentence_saying_nothing_was_written(
        self, api: Api, root: Path
    ) -> None:
        """A checkout kept read-only is refused on every system, as the rename of a stage over
        it was on Windows alone, after a second and with its stage left beside the file: the
        sentence is the engine's, which the page shows as it stands, and nothing is written, or
        staged, or left to undo. A refusal the reader mends by making the file writable, so
        ``409``, as every other refusal the page can act on is."""
        edit = unit_edit(api, root, "Hz")
        target = root / "b.ddd.json"
        before = target.read_bytes()
        target.chmod(0o444)
        reply = post(api, "/api/edit", edit)
        assert reply == Reply(
            409,
            {"error": "unwritable", "message": f"{target} is read-only, so nothing was written"},
        )
        assert target.read_bytes() == before
        assert not [entry for entry in root.iterdir() if entry.name.endswith(".ddd-staging")]
        assert api.session.undoable is None

    def test_an_edit_that_does_not_read_back_is_a_refusal_the_page_can_act_on(
        self, api: Api, root: Path, monkeypatch
    ) -> None:
        def unverified(changes, label):
            raise EditError(
                UNVERIFIED, "the edited file does not read back as the intended document"
            )

        monkeypatch.setattr(api.session, "edit", unverified)
        reply = post(api, "/api/edit", unit_edit(api, root, "Hz"))
        assert (reply.status, reply.body["error"]) == (409, "unverified")

    def test_an_edit_outside_the_project_is_not_found(self, api: Api, root: Path) -> None:
        reply = post(api, "/api/edit", unit_edit(api, root, "Hz", name="other/q.ddd.json"))
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_an_edit_needs_an_open_project(self, root: Path) -> None:
        reply = post(Api(Session(root)), "/api/edit", unit_edit(None, root, "Hz"))
        assert (reply.status, reply.body["error"]) == (409, "no-project")

    @pytest.mark.parametrize(
        "body",
        [
            b"not json",
            {},
            {"changes": [], "label": "x"},
            {"changes": [7], "label": "x"},
            {
                "changes": [
                    {
                        "file": 1,
                        "fingerprint": "x",
                        "operations": [{"op": "set", "pointer": "a", "raw": "1"}],
                    }
                ],
                "label": "x",
            },
            {"changes": [{"file": "a", "fingerprint": "x", "operations": []}], "label": "x"},
            {"changes": [{"file": "a", "fingerprint": "x", "operations": [7]}], "label": "x"},
            {
                "changes": [
                    {
                        "file": "a",
                        "fingerprint": "x",
                        "operations": [{"op": "rename", "pointer": "a"}],
                    }
                ],
                "label": "x",
            },
            {
                "changes": [
                    {"file": "a", "fingerprint": "x", "operations": [{"op": "set", "pointer": 1}]}
                ],
                "label": "x",
            },
            {
                "changes": [
                    {
                        "file": "a",
                        "fingerprint": "x",
                        "operations": [{"op": "set", "pointer": "a", "raw": 1}],
                    }
                ],
                "label": "x",
            },
            {
                "changes": [
                    {
                        "file": "a",
                        "fingerprint": "x",
                        "operations": [{"op": "move", "pointer": "a[0]", "to": "1"}],
                    }
                ],
                "label": "x",
            },
            {
                "changes": [
                    {
                        "file": "a",
                        "fingerprint": "x",
                        "operations": [{"op": "move", "pointer": "a[0]", "to": True}],
                    }
                ],
                "label": "x",
            },
            {
                "changes": [
                    {
                        "file": "a",
                        "fingerprint": "x",
                        "operations": [{"op": "set", "pointer": "a", "raw": "1", "unknown": True}],
                    }
                ],
                "label": "x",
            },
        ],
    )
    def test_a_malformed_edit_is_a_bad_request(self, api: Api, body: object) -> None:
        reply = post(api, "/api/edit", body)
        assert (reply.status, reply.body["error"]) == (400, "bad-request")

    def test_an_edit_without_a_label_is_refused(self, api: Api, root: Path) -> None:
        controller = root / "a.ddd.json"
        reply = post(
            api,
            "/api/edit",
            {
                "changes": [
                    {
                        "file": controller.as_posix(),
                        "fingerprint": fingerprint(controller.read_bytes()),
                        "operations": [{"op": "set", "pointer": UNIT, "raw": '"Hz"'}],
                    }
                ]
            },
        )
        assert reply.status == 400
        assert reply.body["error"] == "bad-request"

    @pytest.mark.parametrize("label", ["", "x" * 121])
    def test_a_label_is_a_sentence_of_at_most_a_hundred_and_twenty_characters(
        self, api: Api, root: Path, label: str
    ) -> None:
        reply = post(api, "/api/edit", unit_edit(api, root, "Hz", label=label))
        assert (reply.status, reply.body["error"]) == (400, "bad-request")

    def test_a_pointer_that_names_nothing_is_an_invalid_edit(self, api: Api, root: Path) -> None:
        edit = unit_edit(api, root, "Hz")
        edit["changes"][0]["operations"][0]["pointer"] = "component.interface[5].definition.unit"
        reply = post(api, "/api/edit", edit)
        assert (reply.status, reply.body["error"]) == (409, "invalid")

    @pytest.mark.parametrize(
        "content",
        [
            "{",
            '{"component": {"name": "B", "limit": NaN}}',
            '{"component": {"name": "B", "name": "C"}}',
        ],
    )
    def test_an_edit_of_a_file_that_is_not_json_is_unreadable(
        self, root: Path, content: str
    ) -> None:
        (root / "b.ddd.json").write_text(content, encoding="utf-8")
        session = Session(root)
        session.open(root / "p.ddd.json")
        api = Api(session)
        reply = post(api, "/api/edit", unit_edit(api, root, "Hz"))
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_a_change_without_a_fingerprint_creates_the_file_the_edit_includes(
        self, api: Api, root: Path
    ) -> None:
        described = root / "p.ddd.json"
        created = {"op": "set", "pointer": "", "raw": '{"units": ["rpm"]}'}
        included = {"op": "insert", "pointer": "project.includes[2]", "raw": '"units.ddd.json"'}
        edit = {
            "changes": [
                {
                    "file": (root / "units.ddd.json").as_posix(),
                    "fingerprint": None,
                    "operations": [created],
                },
                {
                    "file": described.as_posix(),
                    "fingerprint": fingerprint(described.read_bytes()),
                    "operations": [included],
                },
            ],
            "label": "the vocabulary adopted",
        }
        reply = post(api, "/api/edit", edit)
        assert reply.status == 200
        assert (root / "units.ddd.json").read_bytes() == b'{"units": ["rpm"]}'
        assert {f["path"] for f in reply.body["files"]} == {
            posix(root, "units.ddd.json"),
            posix(root, "p.ddd.json"),
        }
        files = {Path(f["path"]).name: f for f in get(api, "/api/state").body["files"]}
        assert (files["units.ddd.json"]["kind"], files["units.ddd.json"]["loaded"]) == (
            "units",
            True,
        )

    def test_the_longest_name_a_file_can_be_created_under_is_written(
        self, api: Api, root: Path
    ) -> None:
        longest = longest_name_in(root)
        name = "n" * (longest - len(".ddd.json")) + ".ddd.json"
        assert len(name.encode("utf-8")) == longest
        assert post(api, "/api/edit", creating(root, name)).status == 200
        assert (root / name).read_bytes() == b'{"units": ["rpm"]}'

    def test_a_path_longer_than_the_system_takes_is_a_file_that_could_not_be_written(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """On a Windows that holds a whole path to 259 characters, as it does unless long paths
        are switched on, a name ``ddd gui`` takes - here the longest - is staged under a path the
        system refuses, python's ``os.open`` raising ``FileNotFoundError`` there, errno 2, as for
        a directory that is not there. The edit is refused as a file that could not be written,
        naming the file, and leaves nothing behind: no file, no stage - the project description's
        is made first here, before the new file's is refused - and nothing to undo. The system's
        refusal is stood in for, so that every system answers it."""
        name = "n" * (LONGEST_NAME - len(".ddd.json")) + ".ddd.json"
        edit = creating(root, name)
        edit["changes"].reverse()
        before = contents(root)
        refused = long_paths_refused(monkeypatch)
        reply = post(api, "/api/edit", edit)
        (stage,) = refused
        assert re.fullmatch(re.escape(str(root / name)) + r"\.[0-9a-f]{8}\.ddd-staging", stage)
        assert reply == Reply(
            409,
            {
                "error": "unwritable",
                "message": f"{root / name} could not be written ([Errno 2] No such file or "
                f"directory: {stage!r}); the files already written were put back",
            },
        )
        assert contents(root) == before
        assert api.session.undoable is None

    @pytest.mark.parametrize(
        ("name", "length"),
        [
            pytest.param("n" * 226 + ".ddd.json", 235, id="a-byte-longer"),
            pytest.param("n" * 291 + ".ddd.json", 300, id="longer-than-a-file-system-takes"),
            pytest.param("\u00e9" * 118 + ".ddd.json", 245, id="counted-in-bytes"),
        ],
    )
    def test_a_longer_name_is_refused_before_anything_is_written(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch, name: str, length: int
    ) -> None:
        """Input, not a failure to write: refused before the file system is asked anything about
        the name - which python 3.12's own ``Path.exists`` raises on past 255 bytes on Linux, and
        which Windows answers with an error ``Path.resolve`` may not walk past. Counted in the
        bytes utf-8 spells it with - what ext4 counts, and never fewer than the utf-16 units NTFS
        counts - so that a name ``é`` spells in 127 characters is refused at 245 bytes. The
        refusal names the file's path as the edit gives it, which here is the directory's
        resolved already - pytest's own temporary directory is - and the name."""
        request = creating(root, name)
        before = contents(root)
        asked = asked_about(monkeypatch, name)
        assert post(api, "/api/edit", request) == Reply(
            409, {"error": "invalid", "message": too_long(str(root.resolve() / name), length)}
        )
        assert asked == []
        assert contents(root) == before

    @pytest.mark.parametrize(
        ("name", "device"),
        [
            pytest.param("COM1.ddd.json", "COM1", id="a-port"),
            pytest.param("con.ddd.json", "CON", id="the-console-in-lower-case"),
            pytest.param("nul .ddd.json", "NUL", id="a-space-before-the-dot"),
            pytest.param("CONIN$.ddd.json", "CONIN$", id="the-console-s-input"),
            pytest.param("LPT\u00b9.ddd.json", "LPT\u00b9", id="a-superscript"),
        ],
    )
    def test_a_name_windows_keeps_for_a_device_is_refused_before_anything_is_written(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch, name: str, device: str
    ) -> None:
        """On every system, a project being as much Windows' as its own: there, staging the file
        or renaming it into place opens the device rather than a file. Refused as the page path
        is (``ddd.gui.server``), before anything looks the name up. The session's own rule, read
        where no device is opened for a name in a path: where one is, the path is refused
        before the session sees it (:class:`TestAPathNamingADevice`)."""
        monkeypatch.setattr(queries_module, "_OPENS_DEVICES", False)
        request = creating(root, name)
        before = contents(root)
        asked = asked_about(monkeypatch, name)
        assert post(api, "/api/edit", request) == Reply(
            409, {"error": "invalid", "message": a_device(str(root.resolve() / name), device)}
        )
        assert asked == []
        assert contents(root) == before

    @pytest.mark.parametrize(
        ("name", "said"),
        [
            pytest.param("COM1.ddd.json", lambda path: a_device(path, "COM1"), id="a-device"),
            pytest.param(
                "n" * 226 + ".ddd.json", lambda path: too_long(path, 235), id="a-byte-too-long"
            ),
        ],
    )
    def test_a_second_file_to_create_is_judged_before_the_first_is_looked_up(
        self,
        api: Api,
        root: Path,
        monkeypatch: pytest.MonkeyPatch,
        name: str,
        said: Callable[[str], str],
    ) -> None:
        """Every name an edit creates is judged before any change of it is confined: confining
        the first file looks up each name the project description's includes give, the second's
        among them, and on Windows looking up a device's name opens the device. Read where no
        device is opened for a name in a path, as the session's own rule is above."""
        monkeypatch.setattr(queries_module, "_OPENS_DEVICES", False)
        request = creating(root, "units.ddd.json")
        second = {**request["changes"][0], "file": (root / name).as_posix()}
        request["changes"].insert(1, second)
        request["changes"][2]["operations"].append(
            {"op": "insert", "pointer": "project.includes[3]", "raw": json.dumps(name)}
        )
        before = contents(root)
        asked = asked_about(monkeypatch, name)
        assert post(api, "/api/edit", request) == Reply(
            409, {"error": "invalid", "message": said(str(root.resolve() / name))}
        )
        assert asked == []
        assert contents(root) == before

    @pytest.mark.parametrize(
        ("name", "why"),
        [
            *[
                # Never second: "a:b.ddd.json" joined to a Windows path is a drive's path.
                pytest.param(f"ab{c}c.ddd.json", f"its name holds '{c}'", id=f"holding-{c}")
                for c in '<>:"|?*'
            ],
            pytest.param(
                "a\x01b.ddd.json", "its name holds the control character U+0001", id="a-control"
            ),
            pytest.param("units.ddd.json.", "its name ends in a dot", id="a-dot-last"),
            pytest.param("units.ddd.json ", "its name ends in a space", id="a-space-last"),
        ],
    )
    def test_a_name_windows_could_not_create_is_refused_before_anything_is_written(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch, name: str, why: str
    ) -> None:
        """On every system, as a device's name is: on Windows the staged write of such a name
        failed, answered ``500``, a colon naming a stream of another file instead, and a dot or
        a space it ends in would be dropped, creating the file under another name than the one
        the includes give it. The separators are no part of a name a path gives."""
        request = creating(root, name)
        before = contents(root)
        asked = asked_about(monkeypatch, name)
        if why.startswith("its name holds"):
            said = f"{why}, which Windows keeps out of a file's name"
        else:
            said = f"{why}, which Windows drops from a file's name"
        assert post(api, "/api/edit", request) == Reply(
            409,
            {
                "error": "invalid",
                "message": f"{root.resolve() / name} cannot be created: {said}",
            },
        )
        assert asked == []
        assert contents(root) == before

    def test_a_file_the_edit_does_not_include_is_not_created(self, api: Api, root: Path) -> None:
        edit = {
            "changes": [
                {
                    "file": (root / "units.ddd.json").as_posix(),
                    "fingerprint": None,
                    "operations": [{"op": "set", "pointer": "", "raw": '{"units": ["rpm"]}'}],
                }
            ],
            "label": "the vocabulary adopted",
        }
        reply = post(api, "/api/edit", edit)
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert not (root / "units.ddd.json").exists()

    def test_a_change_that_leaves_its_fingerprint_out_is_a_bad_request(
        self, api: Api, root: Path
    ) -> None:
        """Left out is not ``null``: a page that forgot the fingerprint is not taken to be
        creating the file."""
        edit = unit_edit(api, root, "Hz")
        del edit["changes"][0]["fingerprint"]
        reply = post(api, "/api/edit", edit)
        assert (reply.status, reply.body["error"]) == (400, "bad-request")

    def test_a_move_carries_its_target_index(self, api: Api, root: Path) -> None:
        target = root / "p.ddd.json"
        edit = {
            "changes": [
                {
                    "file": target.as_posix(),
                    "fingerprint": fingerprint(target.read_bytes()),
                    "operations": [{"op": "move", "pointer": "project.includes[0]", "to": 1}],
                }
            ],
            "label": "the includes reordered",
        }
        assert post(api, "/api/edit", edit).status == 200
        includes = json.loads(target.read_text(encoding="utf-8"))["project"]["includes"]
        assert includes == ["b.ddd.json", "a.ddd.json"]


_PLUGINS_SAID: Final = "ddd gui does not change which plugins the project's descriptions name; "
"""What every shape of the plugins refusal opens with (``ddd.gui.session._PLUGINS_SAID``): each
then says what the reader changes in a text editor instead."""

REFUSED_LIST: Final = f"{_PLUGINS_SAID}change the plugins list in a text editor"
"""A change of a ``plugins`` list, or a document rewritten to name plugins among them."""

REFUSED_CREATED: Final = f"{_PLUGINS_SAID}create a file that names plugins in a text editor"
"""A file an edit creates whose document names plugins."""

REFUSED_INCLUDES: Final = f"{_PLUGINS_SAID}change the includes in a text editor"
"""A change of ``includes`` that brings in or drops a description naming plugins."""


def plugins_op(
    root: Path, *operations: dict[str, Any], label: str = "the plugins"
) -> dict[str, Any]:
    """An edit of the open project's own description, made of ``operations``: how these tests
    change its ``plugins`` or ``includes`` list, or leave both as they are."""
    described = root / "p.ddd.json"
    return {
        "changes": [
            {
                "file": described.as_posix(),
                "fingerprint": fingerprint(described.read_bytes()),
                "operations": list(operations),
            }
        ],
        "label": label,
    }


def creating_doc(root: Path, name: str, raw: str, *, at: int = 1) -> dict[str, Any]:
    """An edit creating a file ``name`` holding ``raw`` beside ``root``'s project, whose includes
    name it in the same edit - the one shape an edit may create a file in - with ``raw`` free to
    be any document, not the units file :func:`creating` always writes."""
    described = root / "p.ddd.json"
    return {
        "changes": [
            {
                "file": (root / name).as_posix(),
                "fingerprint": None,
                "operations": [{"op": "set", "pointer": "", "raw": raw}],
            },
            {
                "file": described.as_posix(),
                "fingerprint": fingerprint(described.read_bytes()),
                "operations": [
                    {"op": "insert", "pointer": f"project.includes[{at}]", "raw": json.dumps(name)}
                ],
            },
        ],
        "label": "create",
    }


class TestAnEditCannotChangeWhichPluginsTheDescriptionsName:
    """``POST /api/edit`` refuses an edit after which the project's descriptions would name plugins
    other than they name now, so the token names no code they do not name already. A plugin here is
    a ``.py`` path that imports to nothing - no plugin DDD runs is built: these assert the refusal,
    which is reached before a file is read for its hooks."""

    def test_setting_a_plugins_list_is_refused_and_nothing_is_written(
        self, api: Api, root: Path
    ) -> None:
        before = contents(root)
        reply = post(
            api,
            "/api/edit",
            plugins_op(
                root, {"op": "set", "pointer": "project.plugins", "raw": json.dumps(["x.py"])}
            ),
        )
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_LIST})
        assert contents(root) == before

    def test_adding_to_a_plugins_list_is_refused(self, tmp_path: Path) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", plugins=["one.py"]),
                "a.ddd.json": component("A"),
            },
        )
        before = contents(tmp_path)
        reply = post(
            api,
            "/api/edit",
            plugins_op(
                tmp_path,
                {"op": "insert", "pointer": "project.plugins[1]", "raw": json.dumps("two.py")},
            ),
        )
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_LIST})
        assert contents(tmp_path) == before

    def test_removing_from_a_plugins_list_is_refused(self, tmp_path: Path) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", plugins=["one.py", "two.py"]),
                "a.ddd.json": component("A"),
            },
        )
        reply = post(
            api,
            "/api/edit",
            plugins_op(tmp_path, {"op": "remove", "pointer": "project.plugins[1]"}),
        )
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_LIST})

    def test_reordering_a_plugins_list_is_refused(self, tmp_path: Path) -> None:
        """A reorder changes which hook runs first, so it changes which code runs in what order:
        refused, the lists compared in order."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", plugins=["one.py", "two.py"]),
                "a.ddd.json": component("A"),
            },
        )
        reply = post(
            api,
            "/api/edit",
            plugins_op(tmp_path, {"op": "move", "pointer": "project.plugins[0]", "to": 1}),
        )
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_LIST})

    def test_setting_the_whole_project_object_to_change_plugins_is_refused(
        self, tmp_path: Path
    ) -> None:
        """Not only a pointer at the list itself: an edit replacing the whole ``project`` object
        with one naming other plugins is refused too, the lists compared, not the pointer."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", plugins=["one.py"]),
                "a.ddd.json": component("A"),
            },
        )
        new_project = {"name": "P", "includes": ["a.ddd.json"], "plugins": ["two.py"]}
        reply = post(
            api,
            "/api/edit",
            plugins_op(
                tmp_path, {"op": "set", "pointer": "project", "raw": json.dumps(new_project)}
            ),
        )
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_LIST})

    def test_an_edit_touching_no_plugins_list_still_passes(self, api: Api, root: Path) -> None:
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200

    def test_editing_a_project_description_that_leaves_plugins_as_they_are_passes(
        self, tmp_path: Path
    ) -> None:
        """A project description may be edited where its ``plugins`` and ``includes`` are left as
        they are: the refusal compares the lists, and does not turn away every edit of a file
        that names plugins."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", plugins=["one.py"]),
                "a.ddd.json": component("A"),
            },
        )
        reply = post(
            api,
            "/api/edit",
            plugins_op(
                tmp_path, {"op": "set", "pointer": "project.description", "raw": json.dumps("hi")}
            ),
        )
        assert reply.status == 200

    def test_a_created_file_whose_document_names_plugins_is_refused(
        self, api: Api, root: Path
    ) -> None:
        before = contents(root)
        sub = json.dumps({"project": {"name": "Sub", "plugins": ["x.py"]}})
        reply = post(api, "/api/edit", creating_doc(root, "sub.ddd.json", sub, at=2))
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_CREATED})
        assert contents(root) == before

    def test_a_created_file_whose_includes_bring_in_a_description_naming_plugins_is_refused(
        self, tmp_path: Path
    ) -> None:
        """The includes of a file an edit creates are walked, as a change of the project's
        includes is: a created file bringing in a description that names plugins is refused by the
        includes shape of the refusal, with nothing written. The plugin named does not exist, so
        a regression reaches the loader and imports nothing."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A"),
                "other.ddd.json": project("Other", plugins=["nothere.py"]),
            },
        )
        before = contents(tmp_path)
        made = json.dumps({"project": {"name": "New", "includes": ["other.ddd.json"]}})
        reply = post(api, "/api/edit", creating_doc(tmp_path, "new.ddd.json", made))
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_INCLUDES})
        assert contents(tmp_path) == before

    def test_including_an_existing_description_that_names_plugins_is_refused(
        self, tmp_path: Path
    ) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A"),
                "sub.ddd.json": project("Sub", plugins=["x.py"]),
            },
        )
        before = contents(tmp_path)
        reply = post(
            api,
            "/api/edit",
            plugins_op(
                tmp_path,
                {
                    "op": "insert",
                    "pointer": "project.includes[1]",
                    "raw": json.dumps("sub.ddd.json"),
                },
            ),
        )
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_INCLUDES})
        assert contents(tmp_path) == before

    def test_including_an_existing_description_that_only_sub_includes_a_plugin_namer_is_refused(
        self, tmp_path: Path
    ) -> None:
        """A description that names no plugin of its own but includes one that does is refused as
        well: the files it brings in are read for their plugins, the include tree walked by the
        reading of json alone."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A"),
                "mid.ddd.json": project("Mid", "deep.ddd.json"),
                "deep.ddd.json": project("Deep", plugins=["x.py"]),
            },
        )
        reply = post(
            api,
            "/api/edit",
            plugins_op(
                tmp_path,
                {
                    "op": "insert",
                    "pointer": "project.includes[1]",
                    "raw": json.dumps("mid.ddd.json"),
                },
            ),
        )
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_INCLUDES})

    def test_dropping_an_included_description_that_names_plugins_is_refused(
        self, tmp_path: Path
    ) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "sub.ddd.json"),
                "a.ddd.json": component("A"),
                "sub.ddd.json": project("Sub", plugins=["x.py"]),
            },
        )
        reply = post(
            api,
            "/api/edit",
            plugins_op(tmp_path, {"op": "remove", "pointer": "project.includes[1]"}),
        )
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_INCLUDES})

    @pytest.mark.parametrize(
        "doc",
        [
            pytest.param({"component": {"name": "A", "interface": []}}, id="component"),
            pytest.param({"units": ["rpm"]}, id="units"),
            pytest.param({"types": []}, id="types"),
            pytest.param({"notes": 1}, id="a-file-of-no-description-kind"),
        ],
    )
    def test_an_included_description_rewritten_into_a_project_naming_plugins_is_refused(
        self, tmp_path: Path, doc: dict[str, Any]
    ) -> None:
        """A description already in the includes, of whatever kind, rewritten into a project that
        names plugins would make the project name them: the whole document is compared, not the
        kind it was before the edit, so each such rewrite is refused with nothing written. The
        plugin named does not exist, so a regression reaches the loader and imports nothing."""
        api = opened(tmp_path, {"p.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": doc})
        before = contents(tmp_path)
        target = tmp_path / "a.ddd.json"
        made = json.dumps({"project": {"name": "A", "plugins": ["nothere.py"]}})
        edit = {
            "changes": [
                {
                    "file": target.as_posix(),
                    "fingerprint": fingerprint(target.read_bytes()),
                    "operations": [{"op": "set", "pointer": "", "raw": made}],
                }
            ],
            "label": "the file rewritten",
        }
        reply = post(api, "/api/edit", edit)
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_LIST})
        assert contents(tmp_path) == before

    def test_an_included_description_made_a_project_naming_plugins_by_two_operations_is_refused(
        self, tmp_path: Path
    ) -> None:
        """The same by two operations, the component taken out and a project set in its place:
        the after document is what is compared, not the operations."""
        api = opened(
            tmp_path, {"p.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": component("A")}
        )
        before = contents(tmp_path)
        target = tmp_path / "a.ddd.json"
        edit = {
            "changes": [
                {
                    "file": target.as_posix(),
                    "fingerprint": fingerprint(target.read_bytes()),
                    "operations": [
                        {"op": "remove", "pointer": "component"},
                        {
                            "op": "set",
                            "pointer": "project",
                            "raw": json.dumps({"name": "A", "plugins": ["nothere.py"]}),
                        },
                    ],
                }
            ],
            "label": "the file rewritten",
        }
        reply = post(api, "/api/edit", edit)
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_LIST})
        assert contents(tmp_path) == before

    def test_an_included_description_rewritten_into_a_project_including_a_plugin_namer_is_refused(
        self, tmp_path: Path
    ) -> None:
        """A description rewritten into a project that includes a description naming plugins would
        bring those plugins in too: refused, by the includes shape of the refusal."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A"),
                "deep.ddd.json": project("Deep", plugins=["nothere.py"]),
            },
        )
        before = contents(tmp_path)
        target = tmp_path / "a.ddd.json"
        made = json.dumps({"project": {"name": "A", "includes": ["deep.ddd.json"]}})
        edit = {
            "changes": [
                {
                    "file": target.as_posix(),
                    "fingerprint": fingerprint(target.read_bytes()),
                    "operations": [{"op": "set", "pointer": "", "raw": made}],
                }
            ],
            "label": "the file rewritten",
        }
        reply = post(api, "/api/edit", edit)
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_INCLUDES})
        assert contents(tmp_path) == before

    def test_an_includes_entry_holding_a_nul_is_answered_as_it_was(self, tmp_path: Path) -> None:
        """The walk for plugins reads a file as the next analysis reads one: an includes entry the
        system cannot represent as a path - one holding a NUL - is answered as the analysis
        answers it, a located finding, never a server error. How deep the walk goes is another
        matter, which ``_subtree_names_plugins`` says: further than the analysis."""
        api = opened(
            tmp_path, {"p.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": component("A")}
        )
        entry = json.dumps("a\x00b.ddd.json")
        insert = {"op": "insert", "pointer": "project.includes[1]", "raw": entry}
        assert post(api, "/api/edit", plugins_op(tmp_path, insert)).status == 200

    def test_including_an_existing_description_naming_no_plugins_is_allowed(
        self, tmp_path: Path
    ) -> None:
        """What keeps the refusal from turning away the Files tab's own add of a plain
        description: a component brought into the includes names no plugins, and is allowed."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A"),
                "c.ddd.json": component("C"),
            },
        )
        reply = post(
            api,
            "/api/edit",
            plugins_op(
                tmp_path,
                {"op": "insert", "pointer": "project.includes[1]", "raw": json.dumps("c.ddd.json")},
            ),
        )
        assert reply.status == 200

    def test_dropping_an_included_description_naming_no_plugins_is_allowed(
        self, tmp_path: Path
    ) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A"),
                "b.ddd.json": component("B"),
            },
        )
        reply = post(
            api,
            "/api/edit",
            plugins_op(tmp_path, {"op": "remove", "pointer": "project.includes[1]"}),
        )
        assert reply.status == 200

    def test_an_include_whose_tree_leads_back_to_the_edited_description_is_judged_without_it(
        self, tmp_path: Path
    ) -> None:
        """The edited description is not read again for the plugins it names already, which an
        edit of its includes leaves as they are: a description brought in that includes it back
        is judged by what else it brings, and here brings no plugin."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", plugins=["one.py"]),
                "a.ddd.json": component("A"),
                "back.ddd.json": project("Back", "p.ddd.json"),
            },
        )
        insert = {"op": "insert", "pointer": "project.includes[1]", "raw": '"back.ddd.json"'}
        assert post(api, "/api/edit", plugins_op(tmp_path, insert)).status == 200

    def test_a_cycle_of_includes_that_names_no_plugins_is_allowed_and_ends(
        self, tmp_path: Path
    ) -> None:
        """The walk of an include tree for the plugins it names ends on a tree that includes
        itself: were it not, this would never answer."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A"),
                "la.ddd.json": project("La", "lb.ddd.json"),
                "lb.ddd.json": project("Lb", "la.ddd.json"),
            },
        )
        reply = post(
            api,
            "/api/edit",
            plugins_op(
                tmp_path,
                {
                    "op": "insert",
                    "pointer": "project.includes[1]",
                    "raw": json.dumps("la.ddd.json"),
                },
            ),
        )
        assert reply.status == 200


class TestACreatedFileIsADescription:
    """An edit creates only a project description file ``ddd gui`` creates - never a plugin, nor a
    file of no kind of description."""

    def test_the_vocabulary_flow_still_creates_its_file(self, api: Api, root: Path) -> None:
        assert post(api, "/api/edit", creating(root, "u.ddd.json")).status == 200
        assert (root / "u.ddd.json").read_bytes() == b'{"units": ["rpm"]}'

    def test_a_created_python_file_is_refused_even_holding_a_description(
        self, api: Api, root: Path
    ) -> None:
        """A ``.py`` file is a plugin whatever it holds, so one is refused though its bytes would
        read as a units file: the kind is the name's, not the content's."""
        before = contents(root)
        reply = post(
            api, "/api/edit", creating_doc(root, "helper.py", json.dumps({"units": ["rpm"]}), at=2)
        )
        assert reply == Reply(
            409,
            {
                "error": "invalid",
                "message": f"{(root / 'helper.py').resolve().as_posix()} cannot be created: "
                "ddd gui creates a project's description files, and this is not one",
            },
        )
        assert contents(root) == before

    @pytest.mark.parametrize("name", ["notes.ddd.json", "notes.txt"])
    def test_a_created_file_of_no_description_kind_is_refused(
        self, api: Api, root: Path, name: str
    ) -> None:
        before = contents(root)
        reply = post(api, "/api/edit", creating_doc(root, name, json.dumps({"foo": 1}), at=2))
        assert reply == Reply(
            409,
            {
                "error": "invalid",
                "message": f"{(root / name).resolve().as_posix()} cannot be created: ddd gui "
                "creates a project's description files, and this is not one",
            },
        )
        assert contents(root) == before

    def test_a_file_an_edit_creates_is_named_as_a_description_is(
        self, api: Api, root: Path
    ) -> None:
        """A file an edit creates is named ``*.ddd.json``, the one name every create flow writes,
        besides holding a description: a valid description written under another name is refused,
        with nothing written, so none is left under a name told apart by its content alone."""
        before = contents(root)
        doc = json.dumps({"units": ["rpm"]})
        reply = post(api, "/api/edit", creating_doc(root, "fresh.json", doc, at=2))
        assert reply == Reply(
            409,
            {
                "error": "invalid",
                "message": f"{(root / 'fresh.json').resolve().as_posix()} cannot be created: "
                "ddd gui names a description it creates '*.ddd.json'",
            },
        )
        assert contents(root) == before

    def test_a_created_file_is_judged_by_its_name_before_the_plugins_it_names(
        self, api: Api, root: Path
    ) -> None:
        """What a created file is comes before what it names: a project naming a plugin, written
        under a name no description takes, is refused for its name."""
        before = contents(root)
        doc = json.dumps({"project": {"name": "F", "plugins": ["x.py"]}})
        reply = post(api, "/api/edit", creating_doc(root, "fresh.json", doc, at=2))
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert contents(root) == before

    @pytest.mark.parametrize(
        ("first", "answered"), [("described", "plugins"), ("created", "invalid")]
    )
    def test_each_change_is_judged_in_the_order_the_edit_lists_it(
        self, api: Api, root: Path, first: str, answered: str
    ) -> None:
        """A change of an edit is judged whole before the next: the description's change naming a
        plugin, listed first, is refused for that before the file the edit creates is judged no
        description, and listed after it, after it."""
        described = root / "p.ddd.json"
        created = {
            "file": (root / "notes.ddd.json").as_posix(),
            "fingerprint": None,
            "operations": [{"op": "set", "pointer": "", "raw": json.dumps({"foo": 1})}],
        }
        changed = {
            "file": described.as_posix(),
            "fingerprint": fingerprint(described.read_bytes()),
            "operations": [
                {"op": "insert", "pointer": "project.includes[2]", "raw": '"notes.ddd.json"'},
                {"op": "set", "pointer": "project.plugins", "raw": json.dumps(["x.py"])},
            ],
        }
        changes = [changed, created] if first == "described" else [created, changed]
        before = contents(root)
        reply = post(api, "/api/edit", {"changes": changes, "label": "both at once"})
        assert (reply.status, reply.body["error"]) == (409, answered)
        assert contents(root) == before


class TestAFilesPlanAsksThePluginsRefusal:
    """``GET /api/files-plan`` asks the edit's own plugins refusal, so an add or a creation the
    Apply would refuse is refused on the plan too, before the reader presses."""

    def test_an_add_of_a_description_that_names_plugins_is_refused(self, tmp_path: Path) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A"),
                "sub.ddd.json": project("Sub", plugins=["x.py"]),
            },
        )
        reply = get(api, "/api/files-plan", action="add", path="sub.ddd.json")
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_INCLUDES})

    def test_an_add_of_a_description_that_only_sub_includes_a_plugin_namer_is_refused(
        self, tmp_path: Path
    ) -> None:
        """The plan walks the include tree of the file it would add, as the edit does: a
        description that names no plugin of its own but includes one that does is refused too."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A"),
                "mid.ddd.json": project("Mid", "deep.ddd.json"),
                "deep.ddd.json": project("Deep", plugins=["x.py"]),
            },
        )
        reply = get(api, "/api/files-plan", action="add", path="mid.ddd.json")
        assert reply == Reply(409, {"error": "plugins", "message": REFUSED_INCLUDES})

    def test_an_add_of_a_description_naming_no_plugins_still_plans(self, tmp_path: Path) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A"),
                "c.ddd.json": component("C"),
            },
        )
        assert get(api, "/api/files-plan", action="add", path="c.ddd.json").status == 200

    def test_a_plan_asked_after_the_description_changed_on_disk_says_so_in_its_own_words(
        self, tmp_path: Path
    ) -> None:
        """The plugins refusal is the one the plan's early check answers: a description changed on
        disk since the analysis is the plan's own judgement's to report, in its own sentence."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A"),
                "c.ddd.json": component("C"),
            },
        )
        saved = project("P", "a.ddd.json", description="saved in an editor")
        (tmp_path / "p.ddd.json").write_text(json.dumps(saved), encoding="utf-8")
        reply = get(api, "/api/files-plan", action="add", path="c.ddd.json")
        assert reply == Reply(
            409,
            {
                "error": "stale",
                "message": "p.ddd.json changed since the project was analysed, so the change "
                "cannot be judged until the project is analysed again",
            },
        )


class TestUndoing:
    def test_the_state_says_what_there_is_to_undo(self, api: Api, root: Path) -> None:
        assert get(api, "/api/state").body["undoable"] is None
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        assert get(api, "/api/state").body["undoable"] == {"at": 1, "label": "the unit of Speed"}

    def test_a_preview_with_nothing_to_undo_is_refused_as_its_undo_is(self, api: Api) -> None:
        reply = get(api, "/api/undo", at="1")
        assert reply == Reply(
            409, {"error": "stale", "message": "edit 1 is not the one to undo any more"}
        )

    def test_a_preview_is_of_the_edit_it_names_and_refused_where_that_is_not_on_top(
        self, api: Api, root: Path
    ) -> None:
        """The strip asks for the preview of the edit its state names, which another window may
        have moved past: one not on top is refused ``stale``, as its undo would be, and the stack
        is left as it is - a preview takes off no edit but the one it names."""
        first = unit_edit(api, root, "Hz", "a.ddd.json", "the unit of Speed in A")
        assert post(api, "/api/edit", first).status == 200
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        preview = get(api, "/api/undo", at="2")
        assert (preview.status, preview.body["at"]) == (200, 2)
        reply = get(api, "/api/undo", at="1")
        assert reply == Reply(
            409, {"error": "stale", "message": "edit 1 is not the one to undo any more"}
        )
        assert get(api, "/api/state").body["undoable"] == {"at": 2, "label": "the unit of Speed"}

    def test_two_windows_previews_each_take_off_the_edit_they_name_and_no_other(
        self, api: Api, root: Path
    ) -> None:
        """Two edits of one file, then a save from outside. A window whose state still names the
        first, with the second on top, takes nothing off. The preview of the second takes it off;
        the same preview from a window not yet told is refused as not on top, and takes nothing
        off either - the first, beneath, waits for a preview naming it, which takes it off in
        turn: each refusal is of the edit asked for, and each edit goes with one."""
        first = unit_edit(api, root, "Hz", label="the unit of Speed")
        assert post(api, "/api/edit", first).status == 200
        second = unit_edit(api, root, "rad", label="the unit of Speed again")
        assert post(api, "/api/edit", second).status == 200
        b = root / "b.ddd.json"
        b.write_bytes(b.read_bytes().replace(b'"rad"', b'"rpm"'))
        changed = Reply(
            409, {"error": "stale", "message": "b.ddd.json changed on disk since it was written"}
        )
        assert get(api, "/api/undo", at="1") == Reply(
            409, {"error": "stale", "message": "edit 1 is not the one to undo any more"}
        )
        assert get(api, "/api/state").body["undoable"]["at"] == 2
        assert get(api, "/api/undo", at="2") == changed
        assert get(api, "/api/undo", at="2") == Reply(
            409, {"error": "stale", "message": "edit 2 is not the one to undo any more"}
        )
        assert get(api, "/api/state").body["undoable"] == {"at": 1, "label": "the unit of Speed"}
        assert get(api, "/api/undo", at="1") == changed
        assert get(api, "/api/state").body["undoable"] is None

    def test_a_preview_takes_the_number_of_the_edit_it_previews(self, api: Api, root: Path) -> None:
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        for query in ({}, {"at": ""}, {"at": "0"}, {"at": "one"}):
            reply = get(api, "/api/undo", **query)
            assert (reply.status, reply.body["error"]) == (400, "bad-request")

    def test_the_preview_carries_the_lines_each_file_would_get_back(
        self, api: Api, root: Path
    ) -> None:
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        body = get(api, "/api/undo", at="1").body
        assert (body["at"], body["label"]) == (1, "the unit of Speed")
        assert body["revision"] == get(api, "/api/state").body["revision"]
        change = body["changes"][0]
        assert Path(change["file"]).name == "b.ddd.json"
        assert change["gone"] is False
        assert any('"Hz"' in line for hunk in change["hunks"] for line in hunk["before"])
        assert any('"rpm"' in line for hunk in change["hunks"] for line in hunk["after"])

    def test_a_file_changed_since_the_edit_refuses_the_preview(self, api: Api, root: Path) -> None:
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        b = root / "b.ddd.json"
        b.write_text('{"component": {"name": "B", "interface": []}}', encoding="utf-8")
        reply = get(api, "/api/undo", at="1")
        assert (reply.status, reply.body["error"]) == (409, "stale")
        assert reply.body["message"] == "b.ddd.json changed on disk since it was written"

    def test_a_preview_the_disk_refused_is_a_refusal_the_page_can_act_on(
        self, api: Api, root: Path, monkeypatch
    ) -> None:
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200

        def unwritable(entry):
            raise EditError(UNWRITABLE, "disk full")

        monkeypatch.setattr("ddd.gui.api.unchanged", unwritable)
        reply = get(api, "/api/undo", at="1")
        assert (reply.status, reply.body["error"]) == (409, "unwritable")
        # Not stale: the edit stays, for the reader to ask again once the disk is mended.
        assert get(api, "/api/state").body["undoable"] == {"at": 1, "label": "the unit of Speed"}

    def test_a_preview_refused_because_a_file_changed_on_disk_takes_its_edit_off_the_stack(
        self, api: Api, root: Path
    ) -> None:
        """The strip asks for the preview first: refused because a file the edit wrote was saved
        from outside since, the edit can never be put back as that file stands, so it is taken
        off the stack - the state's version moving with it - and the next preview is the one of
        the edit beneath it."""
        first = unit_edit(api, root, "Hz", "a.ddd.json", "the unit of Speed in A")
        assert post(api, "/api/edit", first).status == 200
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        b = root / "b.ddd.json"
        b.write_bytes(b.read_bytes().replace(b'"Hz"', b'"rad"'))
        said = get(api, "/api/state").body["version"]
        reply = get(api, "/api/undo", at="2")
        assert reply == Reply(
            409, {"error": "stale", "message": "b.ddd.json changed on disk since it was written"}
        )
        state = get(api, "/api/state").body
        assert state["undoable"] == {"at": 1, "label": "the unit of Speed in A"}
        assert state["version"] > said
        preview = get(api, "/api/undo", at="1")
        assert (preview.status, preview.body["at"]) == (200, 1)
        assert [Path(change["file"]).name for change in preview.body["changes"]] == ["a.ddd.json"]

    def test_a_preview_refused_for_a_file_that_cannot_be_read_keeps_its_edit(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A file the edit wrote that cannot be read while the strip asks for the preview: refused
        ``stale``, as the engine refuses a file it cannot read, and the edit kept, the disk not
        having moved past it - once the file reads again, as the edit left it, its undo goes
        through."""
        b = root / "b.ddd.json"
        before = b.read_bytes()
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        with read_refused(b, monkeypatch):
            reply = get(api, "/api/undo", at="1")
        assert reply == Reply(
            409, {"error": "stale", "message": "b.ddd.json can no longer be read"}
        )
        assert get(api, "/api/state").body["undoable"] == {"at": 1, "label": "the unit of Speed"}
        assert post(api, "/api/undo", {"at": 1}).status == 200
        assert b.read_bytes() == before

    def test_an_unreadable_file_names_itself_alike_in_the_put_back_and_the_preview_it_refuses(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A Put back refused because a file it would put back cannot be read, and the preview the
        strip asks again at the analysis that refusal asks for, name the file alike, by its own
        name, as the page names a file: the two are one refusal, which the strip says once."""
        b = root / "b.ddd.json"
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        with read_refused(b, monkeypatch):
            put_back = post(api, "/api/undo", {"at": 1})
            preview = get(api, "/api/undo", at="1")
        assert put_back == Reply(
            409, {"error": "stale", "message": "b.ddd.json can no longer be read"}
        )
        assert preview == put_back
        assert get(api, "/api/state").body["undoable"] == {"at": 1, "label": "the unit of Speed"}

    def test_an_undo_refused_because_its_file_changed_on_disk_lets_the_edit_beneath_be_undone(
        self, api: Api, root: Path
    ) -> None:
        """Two edits, then a save from outside of the file the second wrote: its undo is refused
        ``stale``, that edit is taken off the stack, and the first is the one to undo - put back
        as it always was, the save left as it stands."""
        a = root / "a.ddd.json"
        before = a.read_bytes()
        first = unit_edit(api, root, "Hz", "a.ddd.json", "the unit of Speed in A")
        assert post(api, "/api/edit", first).status == 200
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        b = root / "b.ddd.json"
        b.write_bytes(b.read_bytes().replace(b'"Hz"', b'"rad"'))
        reply = post(api, "/api/undo", {"at": 2})
        assert (reply.status, reply.body["error"]) == (409, "stale")
        assert reply.body["message"] == "b.ddd.json changed on disk since it was written"
        assert get(api, "/api/state").body["undoable"] == {
            "at": 1,
            "label": "the unit of Speed in A",
        }
        assert post(api, "/api/undo", {"at": 1}).status == 200
        assert a.read_bytes() == before
        assert b'"rad"' in b.read_bytes()
        assert get(api, "/api/state").body["undoable"] is None

    def test_an_undo_puts_the_files_back_and_answers_its_own_number(
        self, api: Api, root: Path
    ) -> None:
        b = root / "b.ddd.json"
        before = b.read_bytes()
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        reply = post(api, "/api/undo", {"at": 1})
        assert reply.status == 200
        assert reply.body == {"edit": 2}
        assert b.read_bytes() == before
        assert get(api, "/api/state").body["undoable"] is None

    def test_an_undo_of_anything_but_the_top_is_refused(self, api: Api, root: Path) -> None:
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        reply = post(api, "/api/undo", {"at": 9})
        assert (reply.status, reply.body["error"]) == (409, "stale")
        assert get(api, "/api/state").body["undoable"] == {"at": 1, "label": "the unit of Speed"}

    def test_an_undo_the_disk_refused_is_a_refusal_the_page_can_act_on(
        self, api: Api, monkeypatch
    ) -> None:
        def unwritable(at):
            raise EditError(UNWRITABLE, "disk full")

        monkeypatch.setattr(api.session, "undo", unwritable)
        reply = post(api, "/api/undo", {"at": 1})
        assert (reply.status, reply.body["error"]) == (409, "unwritable")

    def test_an_undo_of_a_read_only_file_is_refused_in_a_sentence_saying_nothing_was_put_back(
        self, api: Api, root: Path
    ) -> None:
        """The undo's half of the edit's own refusal of a read-only file: asked before any file is
        staged, ``409``, and the edit stays on top to be put back once the file is writable."""
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        target = root / "b.ddd.json"
        written = target.read_bytes()
        target.chmod(0o444)
        try:
            reply = post(api, "/api/undo", {"at": 1})
        finally:
            target.chmod(0o644)
        assert reply == Reply(
            409,
            {"error": "unwritable", "message": f"{target} is read-only, so nothing was put back"},
        )
        assert target.read_bytes() == written
        assert get(api, "/api/state").body["undoable"] == {"at": 1, "label": "the unit of Speed"}

    def test_an_undo_takes_a_number(self, api: Api) -> None:
        reply = post(api, "/api/undo", {})
        assert (reply.status, reply.body["error"]) == (400, "bad-request")

    def test_undoing_needs_an_open_project(self, root: Path) -> None:
        bare = Api(Session(root))
        assert get(bare, "/api/undo", at="1").status == 409
        assert post(bare, "/api/undo", {"at": 1}).status == 409

    def test_both_methods_of_one_path_are_served(self, api: Api) -> None:
        reply = api.handle("DELETE", "/api/undo", {}, None)
        assert (reply.status, reply.body["error"]) == (405, "method-not-allowed")
        assert reply.body["message"] == "/api/undo takes GET or POST"


NOT_ANALYSED: Final = Reply(
    409, {"error": "analysing", "message": "the open project has not been analysed yet"}
)
"""What every answer needing a revision is before the open project's first analysis lands."""

WAITING_WRITE: Final = '"written while its analysis waits"'
"""What :func:`touching` writes, as json text."""


def waiting_for(*names: str) -> Reply:
    """The refusal of a plan changing the files ``names`` an edit wrote and no analysis has read
    yet, in the order the plan's own edits name them."""
    return Reply(
        409,
        {
            "error": "analysing",
            "message": f"an edit that wrote {', '.join(names)} has not been analysed yet, so "
            "this change can be planned once it has",
        },
    )


def touching(path: Path, pointer: str) -> dict[str, Any]:
    """An edit of ``path`` alone, setting the text at ``pointer`` - a description of the file's
    own, which moves no declaration of it."""
    return {
        "changes": [
            {
                "file": path.as_posix(),
                "fingerprint": fingerprint(path.read_bytes()),
                "operations": [{"op": "set", "pointer": pointer, "raw": WAITING_WRITE}],
            }
        ],
        "label": f"the description of {path.name}",
    }


@pytest.fixture
def gated() -> Iterator[Callable[[Path], Api]]:
    """Opening a project description over a started, gated session, its first analysis landed and
    the gate closed behind it: an edit posted then is answered, and its analysis waits at the
    gate for as long as the test asks what it likes."""
    sessions: list[Gated] = []

    def opening(description: Path) -> Api:
        session = Gated(description.parent)
        sessions.append(session)
        session.gate.set()
        session.start()
        session.open(description)
        begun(session)
        landed(session)
        session.gate.clear()
        return Api(session, description, wait_seconds=0.05)

    yield opening
    for session in sessions:
        session.gate.set()
        stopped(session)


def left_waiting(api: Api, edit: dict[str, Any]) -> dict[str, Any]:
    """``edit`` posted and answered, its analysis begun and waiting at the gate."""
    reply = post(api, "/api/edit", edit)
    assert reply.status == 200, reply.body
    begun(api.session)
    return reply.body


class Window:
    """A second window's long poll, ``GET /api/state?after=``, asked on a thread of its own."""

    def __init__(self, api: Api, after: int) -> None:
        self.answers: list[Reply] = []
        self.thread = threading.Thread(
            target=lambda: self.answers.append(get(api, "/api/state", after=str(after))),
            daemon=True,
        )
        self.thread.start()

    def answer(self) -> dict[str, Any]:
        """What it answered, within ten seconds: with the api waiting thirty, an answer means the
        version moved, not that the wait ran out."""
        self.thread.join(timeout=10)
        assert not self.thread.is_alive(), "the long poll did not answer"
        (reply,) = self.answers
        assert reply.status == 200, reply.body
        return reply.body


def copied_example(tmp_path: Path, example: str) -> Path:
    """A copy of one of the shipped examples, which a test may edit; returns its directory."""
    shutil.copytree(EXAMPLES / example, tmp_path / example)
    return tmp_path / example


class TestBeforeTheFirstAnalysis:
    """Opening a project answers at once, naming it; until its first analysis lands the state
    says it is being analysed, and every answer needing a revision is refused."""

    @pytest.fixture
    def opening(self, root: Path) -> Iterator[Api]:
        """``POST /api/open`` over a started session whose first analysis waits at the gate."""
        session = Gated(root)
        session.start()
        try:
            api = Api(session, wait_seconds=0.05)
            reply = post(api, "/api/open", {"path": (root / "p.ddd.json").as_posix()})
            assert (reply.status, reply.body["project"]) == (
                200,
                {"path": posix(root, "p.ddd.json"), "name": "P"},
            )
            begun(session)
            yield api
        finally:
            session.gate.set()
            stopped(session)

    def test_the_session_names_the_project_before_its_first_analysis(
        self, opening: Api, root: Path
    ) -> None:
        assert get(opening, "/api/session").body == {
            "version": __version__,
            "preview": True,
            "root": root.resolve().as_posix(),
            "project": {"path": posix(root, "p.ddd.json"), "name": "P"},
            "builds": [],
        }

    def test_the_state_says_the_project_is_being_analysed(self, opening: Api, root: Path) -> None:
        assert get(opening, "/api/state") == Reply(
            200,
            {
                "revision": 0,
                "version": 1,
                "project": posix(root, "p.ddd.json"),
                "files": [],
                "counts": {"error": 0, "warning": 0, "info": 0},
                "statements": {"error": 0, "warning": 0, "info": 0},
                "failed": None,
                "refused": [],
                "undoable": None,
                "analysing": True,
                "edits": 0,
            },
        )

    def test_what_needs_no_revision_is_answered_at_once(self, opening: Api) -> None:
        for path in ("/api/session", "/api/projects", "/api/checks", "/api/state"):
            assert get(opening, path).status == 200, path

    @pytest.mark.parametrize(
        ("method", "path", "query"),
        [
            ("GET", "/api/file", {"path": "a.ddd.json"}),
            ("GET", "/api/component", {"file": "a.ddd.json"}),
            ("GET", "/api/dictionary", {}),
            ("GET", "/api/findings", {}),
            ("GET", "/api/findings", {"offset": "0", "limit": "100", "severity": "error"}),
            ("GET", "/api/graph", {}),
            ("POST", "/api/edit", {}),
            ("GET", "/api/undo", {"at": "1"}),
            ("POST", "/api/undo", {}),
            ("GET", "/api/variable", {"name": "Speed"}),
            ("GET", "/api/names", {"text": "Speed"}),
            ("GET", "/api/units", {}),
            ("GET", "/api/settle", {"name": "Speed", "key": "unit", "raw": '"Hz"'}),
            ("GET", "/api/fix", {"file": "a.ddd.json", "pointer": "", "check": "missing-id"}),
            ("GET", "/api/unit", {"name": "rpm"}),
            ("GET", "/api/unit-plan", {"action": "adopt"}),
            ("GET", "/api/types", {}),
            ("GET", "/api/type", {"name": "Speed_t"}),
            ("GET", "/api/type-plan", {"action": "rename", "name": "Speed_t", "to": "S_t"}),
            ("GET", "/api/shared", {}),
            ("GET", "/api/constant", {"name": "SIZE"}),
            ("GET", "/api/constant-plan", {"action": "remove", "name": "SIZE"}),
            ("GET", "/api/section", {"name": ".ram"}),
            ("GET", "/api/section-plan", {"action": "remove", "name": ".ram"}),
            ("GET", "/api/raster", {"name": "10ms"}),
            ("GET", "/api/raster-plan", {"action": "remove", "name": "10ms"}),
            ("GET", "/api/files", {}),
            ("GET", "/api/files-plan", {"action": "add", "path": "c.ddd.json"}),
            ("GET", "/api/declarable", {"file": "a.ddd.json"}),
            (
                "GET",
                "/api/declaration-plan",
                {"action": "remove", "file": "a.ddd.json", "name": "Speed"},
            ),
            ("GET", "/api/values", {"name": "Speed"}),
            (
                "GET",
                "/api/description-plan",
                {"file": "a.ddd.json", "name": "Speed", "description": "d"},
            ),
            ("GET", "/api/value-plan", {"name": "Speed", "at": "[0]", "raw": "1"}),
            ("GET", "/api/cells-plan", {"name": "Speed", "at": "[0],[1]", "raw": "1,2"}),
            ("GET", "/api/values-plan", {"name": "Speed", "raw": "1"}),
            ("GET", "/api/compare", {"baseline": "p.ddd.json"}),
        ],
    )
    def test_every_answer_needing_a_revision_is_refused_until_the_first_lands(
        self, opening: Api, root: Path, method: str, path: str, query: dict[str, str]
    ) -> None:
        asked = {
            key: [posix(root, value) if key in {"path", "file", "baseline"} else value]
            for key, value in query.items()
        }
        body = None
        if (method, path) == ("POST", "/api/edit"):
            body = json.dumps(unit_edit(opening, root, "Hz")).encode("utf-8")
        elif method == "POST":
            body = b'{"at": 1}'
        assert opening.handle(method, path, asked, body) == NOT_ANALYSED


class TestAnsweredOnceWritten:
    """An edit and an undo are answered as soon as they are written, each with its own number;
    the state says an analysis is coming, and a second window hears of the write at once and of
    its analysis when it lands."""

    def test_an_edit_answers_its_number_while_its_analysis_waits(
        self, gated: Callable[[Path], Api], root: Path
    ) -> None:
        api = gated(root / "p.ddd.json")
        before = get(api, "/api/state").body
        assert (before["revision"], before["analysing"], before["edits"]) == (1, False, 0)
        target = (root / "b.ddd.json").resolve()
        edited = left_waiting(api, unit_edit(api, root, "Hz"))
        assert edited == {
            "edit": 1,
            "files": [{"path": target.as_posix(), "fingerprint": fingerprint(target.read_bytes())}],
        }
        waiting = get(api, "/api/state").body
        assert (waiting["revision"], waiting["analysing"], waiting["edits"]) == (1, True, 0)
        assert waiting["undoable"] == {"at": 1, "label": "the unit of Speed"}
        assert "definition-mismatch" not in {finding["check"] for finding in every_finding(api)}
        api.session.gate.set()
        landed(api.session)
        after = get(api, "/api/state").body
        assert (after["revision"], after["analysing"], after["edits"]) == (2, False, 1)
        assert "definition-mismatch" in {finding["check"] for finding in every_finding(api)}

    def test_an_undo_answers_its_number_while_its_analysis_waits(
        self, gated: Callable[[Path], Api], root: Path
    ) -> None:
        api = gated(root / "p.ddd.json")
        edited = left_waiting(api, unit_edit(api, root, "Hz"))
        api.session.gate.set()
        landed(api.session)
        api.session.gate.clear()
        undone = post(api, "/api/undo", {"at": edited["edit"]})
        assert (undone.status, undone.body) == (200, {"edit": 2})
        begun(api.session)
        waiting = get(api, "/api/state").body
        assert (waiting["revision"], waiting["analysing"], waiting["edits"]) == (2, True, 1)
        assert waiting["undoable"] is None
        api.session.gate.set()
        landed(api.session)
        after = get(api, "/api/state").body
        assert (after["revision"], after["analysing"], after["edits"]) == (3, False, 2)

    def test_a_second_window_hears_of_an_edit_once_written_and_again_once_analysed(
        self, gated: Callable[[Path], Api], root: Path
    ) -> None:
        api = gated(root / "p.ddd.json")
        api.wait_seconds = 30
        first = get(api, "/api/state").body
        window = Window(api, first["version"])
        edited = left_waiting(api, unit_edit(api, root, "Hz"))
        heard = window.answer()
        assert (heard["version"], heard["revision"], heard["analysing"]) == (
            first["version"] + 1,
            1,
            True,
        )
        assert heard["undoable"] == {"at": edited["edit"], "label": "the unit of Speed"}
        window = Window(api, heard["version"])
        api.session.gate.set()
        analysed = window.answer()
        assert (analysed["version"], analysed["revision"]) == (first["version"] + 2, 2)
        assert (analysed["analysing"], analysed["edits"]) == (False, edited["edit"])

    def test_the_state_is_made_once_a_version(self, api: Api, root: Path) -> None:
        first = get(api, "/api/state")
        assert get(api, "/api/state") is first
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        after = get(api, "/api/state")
        assert after is not first
        assert after.body["version"] == first.body["version"] + 2
        assert get(api, "/api/state") is after


class TestAPlanWhileAnEditWaits:
    """A plan changing a file an edit wrote that no analysis has read yet is refused, naming the
    file - computed, it would carry the fingerprint the analysis read the file at, and be refused
    stale on Apply - while a plan changing only other files is made at once. Each plan below changes
    one file, or the files named; the edit waiting writes that file, or another."""

    @pytest.mark.parametrize(
        ("touched", "pointer", "refused"),
        [
            ("units.ddd.json", "units[3].description", True),
            ("pump.ddd.json", "component.description", False),
        ],
    )
    def test_a_unit_plan(
        self,
        gated: Callable[[Path], Api],
        tmp_path: Path,
        touched: str,
        pointer: str,
        refused: bool,
    ) -> None:
        root = copied_example(tmp_path, "vocabulary")
        api = gated(root / "project.ddd.json")
        left_waiting(api, touching(root / touched, pointer))
        reply = get(api, "/api/unit-plan", action="describe", unit="Nm", description="torque")
        if refused:
            assert reply == waiting_for("units.ddd.json")
        else:
            assert reply.status == 200, reply.body
            assert [Path(change["file"]).name for change in reply.body["changes"]] == [
                "units.ddd.json"
            ]

    @pytest.mark.parametrize(
        ("vocabulary", "name", "file", "pointer"),
        [
            ("constant", "TREND_SAMPLES", "constants.ddd.json", "constants[0].description"),
            ("section", ".calib", "sections.ddd.json", "sections[0].description"),
            ("raster", "100ms", "rasters.ddd.json", "rasters[0].description"),
        ],
    )
    @pytest.mark.parametrize("refused", [True, False])
    def test_a_shared_plan(
        self,
        gated: Callable[[Path], Api],
        tmp_path: Path,
        vocabulary: str,
        name: str,
        file: str,
        pointer: str,
        refused: bool,
    ) -> None:
        root = copied_example(tmp_path, "vocabulary")
        api = gated(root / "project.ddd.json")
        if refused:
            left_waiting(api, touching(root / file, pointer))
        else:
            left_waiting(api, touching(root / "pump.ddd.json", "component.description"))
        reply = get(
            api,
            f"/api/{vocabulary}-plan",
            action="set",
            name=name,
            key="description",
            raw='"planned while an edit waits"',
        )
        if refused:
            assert reply == waiting_for(file)
        else:
            assert reply.status == 200, reply.body
            assert [Path(change["file"]).name for change in reply.body["changes"]] == [file]

    @pytest.mark.parametrize(
        ("touched", "pointer", "refused"),
        [
            ("types.ddd.json", "types[1].description", True),
            ("sensing.ddd.json", "component.description", False),
        ],
    )
    def test_a_type_plan(
        self,
        gated: Callable[[Path], Api],
        tmp_path: Path,
        touched: str,
        pointer: str,
        refused: bool,
    ) -> None:
        root = copied_example(tmp_path, "structures")
        api = gated(root / "project.ddd.json")
        left_waiting(api, touching(root / touched, pointer))
        reply = get(
            api,
            "/api/type-plan",
            action="set",
            name="Temperature_t",
            key="description",
            raw='"planned while an edit waits"',
        )
        if refused:
            assert reply == waiting_for("types.ddd.json")
        else:
            assert reply.status == 200, reply.body
            assert [Path(change["file"]).name for change in reply.body["changes"]] == [
                "types.ddd.json"
            ]

    @pytest.mark.parametrize(
        ("touched", "refused"),
        [("controller.ddd.json", True), ("user_interface.ddd.json", False)],
    )
    def test_a_settlement(
        self, gated: Callable[[Path], Api], tmp_path: Path, touched: str, refused: bool
    ) -> None:
        """Settling ValueA's unit changes both its declarations: the controller's and the sensor
        hub's."""
        root = copied_example(tmp_path, "demo")
        api = gated(root / "demo.ddd.json")
        left_waiting(api, touching(root / "components" / touched, "component.description"))
        reply = get(api, "/api/settle", name="ValueA", key="unit", raw='"rpm"')
        if refused:
            assert reply == waiting_for("controller.ddd.json")
        else:
            assert reply.status == 200, reply.body
            assert [Path(change["file"]).name for change in reply.body["changes"]] == [
                "controller.ddd.json",
                "sensor_hub.ddd.json",
            ]

    @pytest.mark.parametrize(("touched", "refused"), [("a.ddd.json", True), ("b.ddd.json", False)])
    def test_a_fix(
        self, gated: Callable[[Path], Api], root: Path, touched: str, refused: bool
    ) -> None:
        """The one finding of the project: Speed's producer in ``a.ddd.json`` states no id, and
        the fix it carries gives it one there."""
        api = gated(root / "p.ddd.json")
        left_waiting(api, touching(root / touched, "component.description"))
        reply = get(
            api,
            "/api/fix",
            file=posix(root, "a.ddd.json"),
            pointer="component.interface[0].definition.name",
            check="missing-id",
        )
        if refused:
            assert reply == waiting_for("a.ddd.json")
        else:
            assert reply.status == 200, reply.body
            (fix,) = reply.body["fixes"]
            assert [Path(change["file"]).name for change in fix["changes"]] == ["a.ddd.json"]

    @pytest.mark.parametrize(
        ("touched", "refused"),
        [("controller.ddd.json", True), ("sensor_hub.ddd.json", False)],
    )
    @pytest.mark.parametrize(
        ("path", "query"),
        [
            ("/api/declaration-plan", {"action": "remove", "name": "ValueH"}),
            ("/api/description-plan", {"name": "ParameterA", "description": "Words"}),
            ("/api/value-plan", {"name": "CurveA", "at": "[2]", "raw": "750"}),
            ("/api/cells-plan", {"name": "CurveA", "at": "[0],[2]", "raw": "1300,750"}),
            ("/api/values-plan", {"name": "CurveA", "raw": "1300,950,850,800,750,700"}),
        ],
    )
    def test_a_plan_of_a_component(
        self,
        gated: Callable[[Path], Api],
        tmp_path: Path,
        touched: str,
        refused: bool,
        path: str,
        query: dict[str, str],
    ) -> None:
        """Removing ValueH from the controller, and one value or all of CurveA, which the
        controller produces: each changes the controller's file alone."""
        root = copied_example(tmp_path, "demo")
        api = gated(root / "demo.ddd.json")
        left_waiting(api, touching(root / "components" / touched, "component.description"))
        asked = dict(query)
        if path in ("/api/declaration-plan", "/api/description-plan"):
            asked["file"] = posix(root, "components/controller.ddd.json")
        reply = get(api, path, **asked)
        if refused:
            assert reply == waiting_for("controller.ddd.json")
        else:
            assert reply.status == 200, reply.body
            assert [Path(change["file"]).name for change in reply.body["changes"]] == [
                "controller.ddd.json"
            ]

    @pytest.mark.parametrize(
        ("touched", "pointer", "refused"),
        [
            ("p.ddd.json", "project.description", True),
            ("b.ddd.json", "component.description", False),
        ],
    )
    def test_a_files_plan(
        self,
        gated: Callable[[Path], Api],
        root: Path,
        touched: str,
        pointer: str,
        refused: bool,
    ) -> None:
        """A new units file, created beside the description and added to its includes: refused
        naming the description, the one file of the two an edit could have written."""
        api = gated(root / "p.ddd.json")
        left_waiting(api, touching(root / touched, pointer))
        reply = get(api, "/api/files-plan", action="create", kind="units", name="units")
        if refused:
            assert reply == waiting_for("p.ddd.json")
        else:
            assert reply.status == 200, reply.body
            assert [Path(change["file"]).name for change in reply.body["changes"]] == [
                "p.ddd.json",
                "units.ddd.json",
            ]

    def test_the_files_tabs_judge_answers_stale_while_an_edit_of_a_component_waits(
        self, gated: Callable[[Path], Api], root: Path
    ) -> None:
        """The removal changes the description alone, which nobody wrote, so it is not refused
        for waiting; judged, it is refused in the words it answers, for the component the
        waiting edit wrote."""
        api = gated(root / "p.ddd.json")
        left_waiting(api, touching(root / "b.ddd.json", "component.description"))
        reply = get(api, "/api/files-plan", action="remove", path=posix(root, "a.ddd.json"))
        assert reply == Reply(
            409,
            {
                "error": "stale",
                "message": "b.ddd.json changed since the project was analysed, so the change "
                "cannot be judged until the project is analysed again",
            },
        )

    def test_the_files_tabs_judge_is_not_asked_while_an_edit_of_the_description_waits(
        self, gated: Callable[[Path], Api], root: Path
    ) -> None:
        api = gated(root / "p.ddd.json")
        left_waiting(api, touching(root / "p.ddd.json", "project.description"))
        reply = get(api, "/api/files-plan", action="remove", path=posix(root, "a.ddd.json"))
        assert reply == waiting_for("p.ddd.json")

    def test_an_addition_is_refused_while_an_edit_of_the_description_waits(
        self, gated: Callable[[Path], Api], root: Path
    ) -> None:
        """Adding a file appends to the description's includes, as a removal takes from them:
        refused, not judged, while an edit of the description waits for its analysis."""
        write_tree(root, {"c.ddd.json": component("C", declare("input", "Speed", unit="rpm"))})
        api = gated(root / "p.ddd.json")
        assert get(api, "/api/files-plan", action="add", path="c.ddd.json").status == 200
        left_waiting(api, touching(root / "p.ddd.json", "project.description"))
        reply = get(api, "/api/files-plan", action="add", path="c.ddd.json")
        assert reply == waiting_for("p.ddd.json")


class TestVariable:
    def test_every_declaration_of_a_variable_is_described(self, api: Api, root: Path) -> None:
        reply = get(api, "/api/variable", name="Speed")
        assert reply.status == 200
        # `a.ddd.json` produces `Speed` and states no `id`, so `missing-id` is filed on it too -
        # the same info finding `TestState.test_the_state_lists_every_file_and_finding` already
        # counts for this fixture; asserted by its check alone, the declarations below are what
        # this test is about.
        assert (reply.body["revision"], reply.body["name"]) == (1, "Speed")
        assert {f["check"] for f in reply.body["findings"]} == {"missing-id"}
        assert [
            (d["path"], d["pointer"], d["component"], d["role"], d["stated"]["unit"], d["type"])
            for d in reply.body["declarations"]
        ] == [
            (
                posix(root, "a.ddd.json"),
                "component.interface[0].definition",
                "A",
                "produces",
                '"rpm"',
                None,
            ),
            (
                posix(root, "b.ddd.json"),
                "component.interface[0].definition",
                "B",
                "reads",
                '"rpm"',
                None,
            ),
        ]

    def test_a_panel_finding_carries_its_route(self, api: Api) -> None:
        findings = get(api, "/api/variable", name="Speed").body["findings"]
        # `a.ddd.json` states no id for Speed, so the panel has a finding to carry a route at
        # all: asserted, or the `all` below would pass over an empty list saying nothing.
        assert findings
        assert all(
            finding["route"] == {"kind": "variable", "name": "Speed"} for finding in findings
        )

    def test_a_disagreement_is_among_its_findings_on_both_sides(self, api: Api, root: Path) -> None:
        assert post(api, "/api/edit", unit_edit(api, root, "%")).status == 200
        findings = get(api, "/api/variable", name="Speed").body["findings"]
        # Filtered to the check this test is about: `a.ddd.json` also carries its standing
        # `missing-id` info finding (see the note above), which is not what "among" means here.
        mismatches = [f for f in findings if f["check"] == "definition-mismatch"]
        assert sorted((f["file"], f["check"]) for f in mismatches) == [
            (posix(root, "a.ddd.json"), "definition-mismatch"),
            (posix(root, "b.ddd.json"), "definition-mismatch"),
        ]

    def test_a_declaration_naming_a_type_says_what_the_type_fixes(self, tmp_path: Path) -> None:
        declarations = get(opened(tmp_path, TYPED), "/api/variable", name="Speed").body[
            "declarations"
        ]
        assert (declarations[0]["type"], declarations[0]["fixed"]["unit"]) == ("Speed_t", '"rpm"')
        assert "unit" not in declarations[0]["stated"]

    @pytest.mark.parametrize("query", [{}, {"name": ""}])
    def test_a_variable_is_asked_for_by_name(self, api: Api, query: dict[str, str]) -> None:
        assert get(api, "/api/variable", **query) == Reply(
            400, {"error": "bad-request", "message": "variable takes ?name="}
        )

    def test_a_name_nothing_declares_is_not_found(self, api: Api) -> None:
        assert get(api, "/api/variable", name="Torque").status == 404

    def test_a_name_only_a_file_that_did_not_load_declares_is_not_said_to_be_gone(
        self, tmp_path: Path
    ) -> None:
        # Answered "not declared", the page would close the name's panel for good,
        # when the next save puts the declaration back: the answer says which file did not load.
        reply = get(opened(tmp_path, HALF_SAVED), "/api/variable", name="Torque")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "'Torque' is not declared in any file that loaded, and b.ddd.json did not load"
        )

    def test_a_dangling_include_is_the_file_that_did_not_load_not_the_description(
        self, tmp_path: Path
    ) -> None:
        """``gone.ddd.json`` is named by an include and is not there: every refusal naming the
        files that did not load names it, and not the description, which parsed and matched."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "gone.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
            },
        )
        assert get(api, "/api/variable", name="Torque") == Reply(
            409,
            {
                "error": "unreadable",
                "message": "'Torque' is not declared in any file that loaded, "
                "and gone.ddd.json did not load",
            },
        )
        assert get(api, "/api/unit-plan", action="adopt") == Reply(
            409,
            {
                "error": "unreadable",
                "message": "gone.ddd.json did not load, "
                "so adopting could not list every unit in use",
            },
        )
        assert get(api, "/api/values", name="Speed") == Reply(
            409,
            {
                "error": "unreadable",
                "message": "gone.ddd.json did not load, so no object's values can be read",
            },
        )
        state = get(api, "/api/state").body
        assert {file["path"].rsplit("/", 1)[1]: file["loaded"] for file in state["files"]} == {
            "p.ddd.json": True,
            "a.ddd.json": True,
            "gone.ddd.json": False,
        }

    def test_a_name_only_a_file_that_changed_since_declares_is_not_said_to_be_gone(
        self, tmp_path: Path
    ) -> None:
        # The race itself: a file saved half-edited between the analysis and this request is
        # still recorded loaded, with the fingerprint it had before the save. Answered "not
        # declared", the page would close the panel for good instead of waiting out the second
        # or so until the next analysis catches up.
        api = opened(tmp_path, RACE)
        assert get(api, "/api/variable", name="Torque").status == 200
        write_tree(tmp_path, {"b.ddd.json": HALF_SAVED["b.ddd.json"]})
        reply = get(api, "/api/variable", name="Torque")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "'Torque' is not declared in any file that has not changed since, "
            "and b.ddd.json changed since it was read"
        )

    def test_a_name_only_a_file_deleted_since_declares_is_not_said_to_be_gone(
        self, tmp_path: Path
    ) -> None:
        # Gone missing since counts as changed: the fingerprint recorded at the analysis cannot
        # be read back at all, which is answered the same as a file whose bytes moved on.
        api = opened(tmp_path, RACE)
        assert get(api, "/api/variable", name="Torque").status == 200
        (tmp_path / "b.ddd.json").unlink()
        reply = get(api, "/api/variable", name="Torque")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "'Torque' is not declared in any file that has not changed since, "
            "and b.ddd.json changed since it was read"
        )

    def test_a_project_the_analysis_could_not_read_cannot_say_what_it_declares(
        self, tmp_path: Path
    ) -> None:
        reply = get(unloaded(tmp_path), "/api/variable", name="Speed")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_a_variable_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/variable", name="Speed")
        assert (reply.status, reply.body["error"]) == (409, "no-project")

    def test_every_shared_key_is_answered_with_what_it_offers(self, api: Api) -> None:
        offered = {
            offer["key"]: offer for offer in get(api, "/api/variable", name="Speed").body["keys"]
        }
        assert list(offered) == list(KEY_ORDER)
        # Both declarations of the root fixture are measurements stating rpm.
        assert offered["unit"]["values"] == [
            {"raw": '"rpm"', "components": ["A", "B"], "producer": True}
        ]
        assert offered["volatile"]["carried"] == [
            {"allowed": True, "required": True},
            {"allowed": True, "required": True},
        ]
        assert offered["size"]["carried"] == [
            {"allowed": False, "required": False},
            {"allowed": False, "required": False},
        ]

    def test_the_keys_that_disagree_say_so(self, api: Api, root: Path) -> None:
        assert post(api, "/api/edit", unit_edit(api, root, "%")).status == 200
        offered = {
            offer["key"]: offer for offer in get(api, "/api/variable", name="Speed").body["keys"]
        }
        assert offered["unit"]["disagrees"] is True
        assert offered["datatype"]["disagrees"] is False
        assert offered["limits"]["disagrees"] is False

    def test_a_key_says_which_field_chooses_it_and_what_that_field_lists(self, api: Api) -> None:
        offered = {
            offer["key"]: offer for offer in get(api, "/api/variable", name="Speed").body["keys"]
        }
        assert (offered["datatype"]["editor"], offered["datatype"]["choices"][:2]) == (
            "datatype",
            ["boolean", "uint8"],
        )
        assert (offered["conversion"]["editor"], offered["conversion"]["choices"]) == ("none", [])
        assert (offered["unit"]["editor"], offered["limits"]["editor"]) == ("unit", "limits")

    def test_a_value_a_type_fixes_is_in_play_and_its_storage_is_not_removable(
        self, tmp_path: Path
    ) -> None:
        offered = {
            offer["key"]: offer
            for offer in get(opened(tmp_path, TYPED), "/api/variable", name="Speed").body["keys"]
        }
        # `a.ddd.json` names Speed_t, which fixes rpm; `b.ddd.json` states % itself.
        assert offered["unit"]["values"] == [
            {"raw": '"rpm"', "components": ["A"], "producer": True},
            {"raw": '"%"', "components": ["B"], "producer": False},
        ]
        assert offered["typename"]["carried"] == [
            {"allowed": True, "required": True},
            {"allowed": True, "required": False},
        ]
        assert offered["typename"]["choices"] == ["Speed_t"]

    def test_a_key_naming_an_object_lists_the_projects_objects_of_that_kind(
        self, tmp_path: Path
    ) -> None:
        api = opened_example(tmp_path, "demo", "demo.ddd.json")
        offered = {
            offer["key"]: offer for offer in get(api, "/api/variable", name="MapA").body["keys"]
        }
        # The demo's map is declared once, local to Controller, over the two axes it declares.
        assert offered["x_axis"]["values"] == [
            {"raw": '"AxisA"', "components": ["Controller"], "producer": False}
        ]
        assert offered["x_axis"]["choices"] == ["AxisA", "AxisB"]
        assert offered["y_axis"]["choices"] == ["AxisA", "AxisB"]
        # A map has no `axis` of its own, and the axes are not measurements.
        assert offered["axis"]["carried"] == [{"allowed": False, "required": False}]
        assert "ValueA" in offered["input"]["choices"]
        assert "AxisA" not in offered["input"]["choices"]

    def test_one_value_two_files_spell_differently_is_one_value_in_play(
        self, tmp_path: Path
    ) -> None:
        api = opened_example(tmp_path, "demo", "demo.ddd.json")
        offered = {
            offer["key"]: offer for offer in get(api, "/api/variable", name="ValueA").body["keys"]
        }
        # SensorHub writes ValueA's conversion over four lines and Controller writes it on one:
        # one conversion, in the producer's spelling, and a row the panel does not mark.
        assert [
            (value["components"], value["producer"]) for value in offered["conversion"]["values"]
        ] == [(["Controller", "SensorHub"], True)]
        assert json.loads(offered["conversion"]["values"][0]["raw"])["kind"] == "linear"
        assert "\n" in offered["conversion"]["values"][0]["raw"]


class TestUnits:
    def test_without_a_vocabulary_the_units_in_use_are_answered(self, api: Api) -> None:
        assert picked(get(api, "/api/units").body) == {
            "revision": 1,
            "vocabulary": None,
            "used": [{"unit": "rpm", "variables": 1}],
        }

    def test_a_vocabulary_is_answered_with_its_descriptions(self, tmp_path: Path) -> None:
        files = {
            "p.ddd.json": project("P", "units.ddd.json", "a.ddd.json"),
            "units.ddd.json": {"units": ["rpm", {"unit": "Nm", "description": "torque"}]},
            "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
        }
        assert get(opened(tmp_path, files), "/api/units").body["vocabulary"] == [
            {"unit": "rpm", "description": None},
            {"unit": "Nm", "description": "torque"},
        ]

    def test_a_project_the_analysis_could_not_read_uses_no_units(self, tmp_path: Path) -> None:
        assert get(unloaded(tmp_path), "/api/units").body["used"] == []

    def test_units_need_an_open_project(self, root: Path) -> None:
        assert get(Api(Session(root)), "/api/units").status == 409


class TestSettle:
    def test_a_preview_is_the_edit_and_the_lines_it_changes(self, api: Api, root: Path) -> None:
        before = {name: (root / name).read_bytes() for name in ("a.ddd.json", "b.ddd.json")}
        reply = get(api, "/api/settle", name="Speed", key="unit", raw='"%"')
        assert reply.status == 200
        assert [change["file"] for change in reply.body["changes"]] == [
            posix(root, "a.ddd.json"),
            posix(root, "b.ddd.json"),
        ]
        for change in reply.body["changes"]:
            name = Path(change["file"]).name
            lines = before[name].decode("utf-8").splitlines()
            line = next(n for n, text in enumerate(lines, 1) if '"unit": "rpm"' in text)
            assert change["fingerprint"] == fingerprint(before[name])
            assert change["operations"] == [{"op": "set", "pointer": UNIT, "raw": '"%"'}]
            assert change["hunks"] == [
                {
                    "line": line,
                    "before": [lines[line - 1]],
                    "after": [lines[line - 1].replace('"rpm"', '"%"')],
                }
            ]
        assert {name: (root / name).read_bytes() for name in before} == before

    def test_posting_a_preview_makes_every_declaration_agree(self, api: Api, root: Path) -> None:
        before = {name: (root / name).read_bytes() for name in ("a.ddd.json", "b.ddd.json")}
        preview = get(api, "/api/settle", name="Speed", key="unit", raw='"%"').body
        edit = {
            "changes": [
                {key: change[key] for key in ("file", "fingerprint", "operations")}
                for change in preview["changes"]
            ],
            "label": "the unit of Speed",
        }
        assert post(api, "/api/edit", edit).status == 200
        for name, bytes_before in before.items():
            expected = bytes_before.decode("utf-8").replace('"unit": "rpm"', '"unit": "%"')
            assert (root / name).read_bytes() == expected.encode("utf-8")
        declarations = get(api, "/api/variable", name="Speed").body["declarations"]
        assert {d["stated"]["unit"] for d in declarations} == {'"%"'}

    def test_when_every_declaration_agrees_there_is_nothing_to_change(self, api: Api) -> None:
        reply = get(api, "/api/settle", name="Speed", key="unit", raw='"rpm"')
        assert reply.body == {"revision": 1, "changes": [], "unloadable": []}

    def test_without_a_value_the_key_is_taken_out(self, api: Api) -> None:
        changes = get(api, "/api/settle", name="Speed", key="unit").body["changes"]
        assert [change["operations"] for change in changes] == [
            [{"op": "remove", "pointer": UNIT, "raw": None}],
            [{"op": "remove", "pointer": UNIT, "raw": None}],
        ]

    def test_a_unit_a_type_fixes_to_another_value_is_refused(self, tmp_path: Path) -> None:
        reply = get(opened(tmp_path, TYPED), "/api/settle", name="Speed", key="unit", raw='"%"')
        assert (reply.status, reply.body["error"]) == (409, "fixed-by-type")
        assert "Speed_t" in reply.body["message"]

    def test_a_declaration_moved_since_the_analysis_is_unreadable(
        self, api: Api, root: Path
    ) -> None:
        write_tree(root, {"b.ddd.json": component("B", declare("input", "Torque"))})
        reply = get(api, "/api/settle", name="Speed", key="unit", raw='"%"')
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_a_preview_the_engine_refuses_is_a_refusal_the_page_can_act_on(
        self, api: Api, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(*_: object) -> None:
            raise EditError(UNVERIFIED, "does not read back")

        monkeypatch.setattr("ddd.gui.api.preview", refuse)
        reply = get(api, "/api/settle", name="Speed", key="unit", raw='"%"')
        assert (reply.status, reply.body["error"]) == (409, "unverified")

    @pytest.mark.parametrize(
        ("query", "sentence"),
        [
            ({"key": "unit", "raw": '"%"'}, SETTLE_TAKES),
            ({"name": "Speed", "raw": '"%"'}, SETTLE_TAKES),
            (
                {"name": "Speed", "key": "name", "raw": '"B"'},
                "'name' is not a key the declarations of a variable share",
            ),
            (
                {"name": "Speed", "key": "unit", "raw": "not json"},
                "'not json' is not one json value: Expecting value: line 1 column 1 (char 0)",
            ),
        ],
    )
    def test_a_malformed_request_is_bad(
        self, api: Api, query: dict[str, str], sentence: str
    ) -> None:
        assert get(api, "/api/settle", **query) == Reply(
            400, {"error": "bad-request", "message": sentence}
        )

    def test_a_name_nothing_declares_is_not_found(self, api: Api) -> None:
        assert get(api, "/api/settle", name="Torque", key="unit", raw='"%"').status == 404

    def test_a_name_only_a_file_that_did_not_load_declares_is_not_said_to_be_gone(
        self, tmp_path: Path
    ) -> None:
        reply = get(
            opened(tmp_path, HALF_SAVED), "/api/settle", name="Torque", key="unit", raw="null"
        )
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert "b.ddd.json did not load" in reply.body["message"]

    def test_a_project_the_analysis_could_not_read_settles_nothing(self, tmp_path: Path) -> None:
        reply = get(unloaded(tmp_path), "/api/settle", name="Speed", key="unit", raw='"%"')
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_settling_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/settle", name="Speed", key="unit", raw='"%"')
        assert reply.status == 409

    @pytest.mark.parametrize(
        ("name", "key", "raw", "written"),
        [
            ("ValueA", "unit", '"Hz"', "Hz"),
            ("ValueA", "limits", '{"min": 0, "max": 50}', {"min": 0, "max": 50}),
            (
                "ValueA",
                "conversion",
                '{"kind": "linear", "factor": 0.25}',
                {"kind": "linear", "factor": 0.25},
            ),
            ("ValueA", "volatile", "true", True),
            ("CurveA", "axis", '"AxisB"', "AxisB"),
        ],
    )
    def test_a_key_of_any_shape_previews_without_writing_and_applies_what_it_said(
        self, tmp_path: Path, name: str, key: str, raw: str, written: Any
    ) -> None:
        api = opened_example(tmp_path, "demo", "demo.ddd.json")
        root = tmp_path / "demo"
        before = contents(root)
        preview = get(api, "/api/settle", name=name, key=key, raw=raw)
        assert preview.status == 200
        assert contents(root) == before, "a preview writes nothing"
        edit = {
            "changes": [
                {field: change[field] for field in ("file", "fingerprint", "operations")}
                for change in preview.body["changes"]
            ],
            "label": f"the {key} of {name}",
        }
        assert post(api, "/api/edit", edit).status == 200
        for declaration in get(api, "/api/variable", name=name).body["declarations"]:
            assert json.loads(declaration["stated"][key]) == written

    def test_a_key_a_declarations_kind_cannot_hold_is_refused_whole(self, tmp_path: Path) -> None:
        # Two kinds under one name: the measurement may hold dimensions and the parameter may
        # not, so the change reaches some declarations and not others - which `ddd gui` refuses
        # rather than applying by halves (see `ddd.lsp.edits.settle`).
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", dimensions=[4])),
                "b.ddd.json": component("B", declare("input", "Speed", kind="parameter")),
            },
        )
        before = contents(tmp_path)
        reply = get(api, "/api/settle", name="Speed", key="dimensions", raw="[8]")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert "b.ddd.json" in reply.body["message"]
        assert contents(tmp_path) == before

    def test_a_value_that_would_leave_a_file_unable_to_load_is_planned_with_a_sentence(
        self, tmp_path: Path
    ) -> None:
        """The panel's datatype row offers the writer's uint16, which is in play, and the reader
        reads text: a string conversion needs a byte datatype. The reader chose the value, so it is
        planned, and says what the file will do - written and reported, where the same fix of a
        finding is withheld (``TestFix``)."""
        api = opened(tmp_path, TEXT_READER)
        reply = get(api, "/api/settle", name="V", key="datatype", raw='"uint16"')
        assert reply.status == 200
        assert [change["file"] for change in reply.body["changes"]] == [
            posix(tmp_path, "r.ddd.json")
        ]
        assert reply.body["unloadable"] == [
            "the declaration of 'V' in r.ddd.json would not load with that datatype: "
            "a string conversion needs a byte datatype, uint8 or sint8, got 'uint16'"
        ]

    def test_that_sentence_is_what_the_loader_says_once_the_value_is_written(
        self, tmp_path: Path
    ) -> None:
        """Applied all the same: the plan said the file would not load, and the next analysis
        reports it, in the same words."""
        api = opened(tmp_path, TEXT_READER)
        preview = get(api, "/api/settle", name="V", key="datatype", raw='"uint16"').body
        assert applied(api, preview).status == 200
        bag = DiagnosticBag()
        assert load_workspace(tmp_path / "p.ddd.json", bag) is not None
        assert "a string conversion needs a byte datatype, uint8 or sint8, got 'uint16'" in (
            messages(bag)
        )

    def test_a_value_that_makes_the_limits_infinite_is_planned_with_a_sentence(
        self, tmp_path: Path
    ) -> None:
        """The panel's datatype row offers the writer's float64, which is in play, and the reader
        doubles a 16 bit integer: the models take the pair and the analysis files it as ``schema``,
        after which ``ddd gui`` counts the file as one that did not load and settles nothing
        further. The reader chose the value, so it is planned, and says what the file will do."""
        files = {"p.ddd.json": project("P", "w.ddd.json", "r.ddd.json"), **DOUBLE_BESIDE_SCALED}
        api = opened(tmp_path, files)
        reply = get(api, "/api/settle", name="V", key="datatype", raw='"float64"')
        assert reply.status == 200
        assert [change["file"] for change in reply.body["changes"]] == [
            posix(tmp_path, "r.ddd.json")
        ]
        assert reply.body["unloadable"] == [
            "the declaration of 'V' in r.ddd.json would not load with that datatype: "
            "the limits derived from 'float64' and this conversion are not finite; state finite "
            "limits beside it"
        ]

    def test_that_sentence_is_what_the_analysis_says_once_the_value_is_written(
        self, tmp_path: Path
    ) -> None:
        files = {"p.ddd.json": project("P", "w.ddd.json", "r.ddd.json"), **DOUBLE_BESIDE_SCALED}
        api = opened(tmp_path, files)
        preview = get(api, "/api/settle", name="V", key="datatype", raw='"float64"').body
        assert applied(api, preview).status == 200
        bag = DiagnosticBag()
        workspace = load_workspace(tmp_path / "p.ddd.json", bag)
        assert workspace is not None
        analyze(workspace, bag)
        assert (
            "the limits derived from 'float64' and this conversion are not finite; state finite "
            "limits beside it" in messages(bag)
        )
        assert "schema" in [diagnostic.check for diagnostic in bag]

    def test_a_dimension_taken_out_of_a_string_type_is_planned_with_a_sentence(
        self, tmp_path: Path
    ) -> None:
        """The type is the project's: the reader's declaration of ``Text_t`` states one dimension,
        the writer states none, and the panel's row for no dimension at all is the one the reader
        chose. It is planned, and says what the analysis will file once it is written."""
        files = {
            "p.ddd.json": project("P", *STRING_TYPE_BESIDE_SCALAR),
            **STRING_TYPE_BESIDE_SCALAR,
        }
        api = opened(tmp_path, files)
        reply = get(api, "/api/settle", name="V", key="dimensions")
        assert reply.status == 200
        assert [change["file"] for change in reply.body["changes"]] == [
            posix(tmp_path, "r.ddd.json")
        ]
        said = (
            "'V' is declared as 'Text_t', which is a string: a string states exactly one "
            "dimension, its length in bytes, got none; an array of strings is written as an "
            "array of structures with a string member"
        )
        assert reply.body["unloadable"] == [
            f"the declaration of 'V' in r.ddd.json would not load with that dimensions: {said}"
        ]
        assert applied(api, reply.body).status == 200
        bag = DiagnosticBag()
        workspace = load_workspace(tmp_path / "p.ddd.json", bag)
        assert workspace is not None
        analyze(workspace, bag)
        assert said in messages(bag)
        assert "schema" in [diagnostic.check for diagnostic in bag]

    def test_a_shape_past_what_the_analysis_carries_is_planned_with_a_sentence(
        self, tmp_path: Path
    ) -> None:
        """The two files of a variable, each with the one dimension the panel's row would write
        past the cap: both are planned, and both are named."""
        files = {
            "p.ddd.json": project("P", "w.ddd.json", "r.ddd.json"),
            "w.ddd.json": component("W", declare("output", "V", "uint8", dimensions=[8])),
            "r.ddd.json": component("R", declare("input", "V", "uint8", dimensions=[8])),
        }
        reply = get(
            opened(tmp_path, files), "/api/settle", name="V", key="dimensions", raw="[4000, 4000]"
        )
        assert reply.status == 200
        assert reply.body["unloadable"] == [
            "the declaration of 'V' in r.ddd.json would not load with that dimensions: "
            "'V' has 16000000 elements; DDD carries at most 10000000",
            "the declaration of 'V' in w.ddd.json would not load with that dimensions: "
            "'V' has 16000000 elements; DDD carries at most 10000000",
        ]

    def test_a_shape_naming_a_constant_past_the_cap_by_its_numbers_is_planned_with_a_sentence(
        self, tmp_path: Path
    ) -> None:
        """The panel's judge asks the models, which refuse a shape whose numbers alone pass the
        cap whatever the constant it names comes to, in the sentence the analysis files once the
        shape is written."""
        files = {
            "p.ddd.json": project("P", "w.ddd.json", "r.ddd.json"),
            "w.ddd.json": component(
                "W",
                declare("output", "V", "uint8", dimensions=[8]),
                constants=[{"name": "CELLS", "value": 2}],
            ),
            "r.ddd.json": component("R", declare("input", "V", "uint8", dimensions=[8])),
        }
        api = opened(tmp_path, files)
        reply = get(api, "/api/settle", name="V", key="dimensions", raw='["CELLS", 4000, 4000]')
        assert reply.status == 200
        said = (
            "'V' has at least 16000000 elements, each constant of its shape counted as one; DDD "
            "carries at most 10000000"
        )
        assert reply.body["unloadable"] == [
            f"the declaration of 'V' in r.ddd.json would not load with that dimensions: {said}",
            f"the declaration of 'V' in w.ddd.json would not load with that dimensions: {said}",
        ]
        assert applied(api, reply.body).status == 200
        bag = DiagnosticBag()
        workspace = load_workspace(tmp_path / "p.ddd.json", bag)
        assert workspace is not None
        analyze(workspace, bag)
        assert messages(bag).count(said) == 2

    def test_taking_a_key_out_that_a_declaration_cannot_do_without_is_planned_with_a_sentence(
        self, tmp_path: Path
    ) -> None:
        """A string states one dimension, and settling the key on none takes it from the reader
        as well as the writer: both files change, and one of them stops loading."""
        files = {
            "p.ddd.json": project("P", "w.ddd.json", "r.ddd.json"),
            "w.ddd.json": component("W", declare("output", "V", "uint8", dimensions=[8])),
            "r.ddd.json": component(
                "R", declare("input", "V", "uint8", conversion=TEXT, dimensions=[8])
            ),
        }
        reply = get(opened(tmp_path, files), "/api/settle", name="V", key="dimensions")
        assert reply.status == 200
        assert len(reply.body["changes"]) == 2
        assert reply.body["unloadable"] == [
            "the declaration of 'V' in r.ddd.json would not load with that dimensions: "
            "a string states exactly one dimension, its length in bytes, got none; an array of "
            "strings is written as an array of structures with a string member"
        ]

    def test_the_sentences_follow_the_files_and_not_the_order_the_project_includes_them_in(
        self, tmp_path: Path
    ) -> None:
        files = {
            "p.ddd.json": project("P", "w.ddd.json", "r2.ddd.json", "r1.ddd.json"),
            "w.ddd.json": component("W", declare("output", "V", "uint16")),
            "r1.ddd.json": component(
                "R1", declare("input", "V", "uint8", conversion=TEXT, dimensions=[8])
            ),
            "r2.ddd.json": component(
                "R2", declare("input", "V", "sint8", conversion=TEXT, dimensions=[4])
            ),
        }
        reply = get(
            opened(tmp_path, files), "/api/settle", name="V", key="datatype", raw='"uint16"'
        )
        why = "a string conversion needs a byte datatype, uint8 or sint8, got 'uint16'"
        assert reply.body["unloadable"] == [
            f"the declaration of 'V' in r1.ddd.json would not load with that datatype: {why}",
            f"the declaration of 'V' in r2.ddd.json would not load with that datatype: {why}",
        ]

    def test_a_value_that_loads_is_planned_with_no_sentence(self, api: Api) -> None:
        reply = get(api, "/api/settle", name="Speed", key="unit", raw='"%"')
        assert reply.status == 200
        assert reply.body["unloadable"] == []

    def test_a_container_value_spelled_differently_but_meaning_the_producers_is_settled(
        self, tmp_path: Path
    ) -> None:
        # A and B mean the same range of limits - one spelled with ints, the other with floats. A
        # settlement weighs what a value means rather than how it is spelled (`_already`,
        # ddd.lsp.edits): compared as text, the producer's own value (A's, the int spelling) would
        # differ from B's, and there would be something to change here. It is already what B means,
        # so there is nothing to settle.
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Speed", limits={"min": 0, "max": 100})
                ),
                "b.ddd.json": component(
                    "B", declare("input", "Speed", limits={"min": 0.0, "max": 100.0})
                ),
            },
        )
        raw = next(
            key["values"][0]["raw"]
            for key in get(api, "/api/variable", name="Speed").body["keys"]
            if key["key"] == "limits"
        )
        assert json.loads(raw) == {"min": 0, "max": 100}
        assert get(api, "/api/settle", name="Speed", key="limits", raw=raw).body["changes"] == []

    @pytest.mark.parametrize(
        "reader",
        [{}, {"typename": "Speed_t"}],
        ids=["a-reader-spelling-its-storage", "a-reader-whose-type-states-none"],
    )
    def test_limits_nobody_states_are_planned_on_the_producer_and_applied(
        self, tmp_path: Path, reader: dict[str, str]
    ) -> None:
        """A Min and a Max typed on a variable no declaration states limits of are planned on the
        producer, the reader leaving them to it, and the project checks clean: planned on nobody,
        they would read "Nothing to change", and no declaration made in the panel could ever be
        given any. A reader naming a type that states none leaves them to the producer too: stated
        on that reader, they would be refused, its type fixing them, and the panel's settlement with
        them."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "t.ddd.json", "a.ddd.json", "b.ddd.json"),
                "t.ddd.json": types(scalar_type("Speed_t", "uint8")),
                "a.ddd.json": component("A", declare("output", "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed", **reader)),
            },
        )
        before = contents(tmp_path)
        sent = '{ "min": 0, "max": 100 }'
        reply = get(api, "/api/settle", name="Speed", key="limits", raw=sent)
        assert reply.status == 200
        assert [change["file"] for change in reply.body["changes"]] == [
            posix(tmp_path, "a.ddd.json")
        ]
        assert contents(tmp_path) == before, "a preview writes nothing"
        assert applied(api, reply.body, "the limits of Speed").status == 200
        stated = {
            Path(declaration["path"]).name: declaration["stated"].get("limits")
            for declaration in get(api, "/api/variable", name="Speed").body["declarations"]
        }
        assert stated == {"a.ddd.json": sent, "b.ddd.json": None}
        bag = DiagnosticBag()
        workspace = load_workspace(tmp_path / "p.ddd.json", bag)
        assert workspace is not None
        analyze(workspace, bag)
        assert "definition-mismatch" not in [diagnostic.check for diagnostic in bag]

    def test_limits_nobody_states_are_refused_where_nobody_produces_the_variable(
        self, tmp_path: Path
    ) -> None:
        """Every declaration reads it, and a reader leaves its limits to the producer: no
        declaration is the one to state them, which the refusal says, where it said there was
        nothing to change."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("input", "Speed")),
                "b.ddd.json": component("B", declare("input", "Speed")),
            },
        )
        before = contents(tmp_path)
        reply = get(api, "/api/settle", name="Speed", key="limits", raw='{ "min": 0, "max": 100 }')
        assert reply == Reply(
            409,
            {
                "error": "invalid",
                "message": "no declaration of 'Speed' produces it, and a declaration reading it "
                "leaves its limits to the one that does",
            },
        )
        assert contents(tmp_path) == before


class TestFix:
    def test_a_missing_id_is_previewed_and_applied(self, tmp_path: Path) -> None:
        # A second producing declaration without an id, so that stamping the first proves the
        # fix is scoped to the pointer it was asked about rather than to every unstamped
        # declaration the file holds.
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("output", "Speed", unit="rpm"),
                    declare("output", "Torque", unit="Nm"),
                ),
            },
        )
        root = tmp_path
        before = contents(root)
        reply = get(
            api,
            "/api/fix",
            file=posix(root, "a.ddd.json"),
            pointer="component.interface[0].definition",
            check="missing-id",
        )
        assert reply.status == 200
        assert [fix["title"] for fix in reply.body["fixes"]] == ["Give 'Speed' an id"]
        assert contents(root) == before, "a preview writes nothing"

        (change,) = reply.body["fixes"][0]["changes"]
        assert change["hunks"], "the reader is shown the line it would add"
        edit = {
            "changes": [{f: change[f] for f in ("file", "fingerprint", "operations")}],
            "label": "Give 'Speed' an id",
        }
        assert post(api, "/api/edit", edit).status == 200
        stamped = json.loads((root / "a.ddd.json").read_text(encoding="utf-8"))
        assert len(stamped["component"]["interface"][0]["definition"]["id"]) == 12
        # Named by the pointer alone: the declaration `/api/fix` was not asked about is left as
        # it was, which a fixture with only one unstamped declaration could not have shown.
        assert "id" not in stamped["component"]["interface"][1]["definition"]

    def test_the_fix_applied_writes_what_ddd_id_writes(self, tmp_path: Path) -> None:
        """One id, one diff: the page applies the operations it was previewed, and the file is
        what ``ddd id`` makes of the same description - the id after the name it identifies. The
        fix puts it there, not after the last member, so that a project's diff does not show which
        of the two stamped a declaration."""
        files = {
            "p.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
        }
        api = opened(tmp_path / "gui", files)
        write_tree(tmp_path / "cli", files)
        reply = get(
            api,
            "/api/fix",
            file=posix(tmp_path / "gui", "a.ddd.json"),
            pointer="component.interface[0].definition",
            check="missing-id",
        )
        assert applied(api, reply.body["fixes"][0]).status == 200
        assert main(["id", "--assign", str(tmp_path / "cli" / "a.ddd.json")]) == EXIT_OK
        by_the_fix = (tmp_path / "gui" / "a.ddd.json").read_bytes().decode("utf-8")
        by_the_command = (tmp_path / "cli" / "a.ddd.json").read_bytes().decode("utf-8")
        assert '"id": "' in by_the_fix
        assert without_ids(by_the_fix) == without_ids(by_the_command)

    def test_a_mismatch_is_previewed(self, tmp_path: Path) -> None:
        # Not applied here too, unlike the missing-id test above: applying is `POST /api/edit`
        # spelling the same operations regardless of which finding asked for them, and that
        # round trip is already shown there. What only this check can show is that the preview
        # really reaches the edit engine for a fix with several files behind one title.
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="Hz")),
            },
        )
        root = tmp_path
        reply = get(
            api,
            "/api/fix",
            file=posix(root, "b.ddd.json"),
            pointer="component.interface[0].definition",
            check="definition-mismatch",
        )
        assert reply.status == 200
        assert reply.body["revision"] == 1
        assert [fix["title"] for fix in reply.body["fixes"]] == [
            "Use the unit declared in a (the code of the readers is not touched)"
        ]
        (change,) = reply.body["fixes"][0]["changes"]
        assert change["file"] == posix(root, "b.ddd.json")
        assert change["hunks"], "the reader is shown the line it would change"

    def test_a_fix_whose_result_would_not_load_is_not_offered(self, tmp_path: Path) -> None:
        """The first button of the reader, until the loader refused the file it wrote: it took the
        writer's float32 under an enumeration. The next fix is the one that settles the same
        mismatch by the writer's conversion, and leaves both files loading."""
        files = {"p.ddd.json": project("P", "w.ddd.json", "r.ddd.json"), **FLOAT_BESIDE_ENUM}
        api = opened(tmp_path, files)
        reply = get(
            api,
            "/api/fix",
            file=posix(tmp_path, "r.ddd.json"),
            pointer="component.interface[0].definition",
            check="definition-mismatch",
        )
        assert reply.status == 200
        assert [fix["title"] for fix in reply.body["fixes"]] == [
            "Use the conversion declared in w (the code of the readers is not touched)"
        ]
        assert applied(api, reply.body["fixes"][0]).status == 200
        bag = DiagnosticBag()
        workspace = load_workspace(tmp_path / "p.ddd.json", bag)
        assert workspace is not None
        assert "schema" not in [diagnostic.check for diagnostic in bag], messages(bag)

    def test_a_fix_whose_result_the_analysis_would_refuse_is_not_offered(
        self, tmp_path: Path
    ) -> None:
        """The first button of the reader, until the analysis refused what it wrote: the writer's
        float64 under a factor of two has limits that are not finite, a ``schema`` the models did
        not say and which left the file counted as one that did not load."""
        files = {"p.ddd.json": project("P", "w.ddd.json", "r.ddd.json"), **DOUBLE_BESIDE_SCALED}
        api = opened(tmp_path, files)
        reply = get(
            api,
            "/api/fix",
            file=posix(tmp_path, "r.ddd.json"),
            pointer="component.interface[0].definition",
            check="definition-mismatch",
        )
        assert reply.status == 200
        assert [fix["title"] for fix in reply.body["fixes"]] == [
            "Use the conversion declared in w (the code of the readers is not touched)"
        ]
        assert applied(api, reply.body["fixes"][0]).status == 200
        bag = DiagnosticBag()
        workspace = load_workspace(tmp_path / "p.ddd.json", bag)
        assert workspace is not None
        analyze(workspace, bag)
        assert "schema" not in [diagnostic.check for diagnostic in bag], messages(bag)

    @pytest.mark.parametrize(
        "files", [STRING_TYPE_BESIDE_SCALAR, STRING_TYPE_BESIDE_GRID], ids=["scalar", "grid"]
    )
    def test_a_fix_that_leaves_a_string_type_without_its_one_dimension_is_not_offered(
        self, tmp_path: Path, files: dict[str, Any]
    ) -> None:
        """The page's only fix of the reader, until the analysis refused what it wrote: the
        reader names a string type, which the models cannot see into, and the writer's
        dimensions - none, or two - leave it a string of none or of two."""
        api = opened(tmp_path, {"p.ddd.json": project("P", *files), **files})
        reply = get(
            api,
            "/api/fix",
            file=posix(tmp_path, "r.ddd.json"),
            pointer="component.interface[0].definition",
            check="definition-mismatch",
        )
        assert (reply.status, reply.body["fixes"]) == (200, [])

    def test_a_key_written_twice_since_the_analysis_is_a_fix_left_out_and_not_an_error(
        self, tmp_path: Path
    ) -> None:
        """The fix is read from the file as it stands now, and a file edited since the analysis may
        say a key twice, which python reads and the loader refuses: the answer is the fixes there
        are, and none of them spreads that text."""
        files = {
            "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
            "a.ddd.json": component(
                "A", declare("output", "Speed", "float32", limits={"min": 0, "max": 100})
            ),
            "b.ddd.json": component(
                "B", declare("input", "Speed", "float32", limits={"min": 0, "max": 50})
            ),
        }
        api = opened(tmp_path, files)
        producer = tmp_path / "a.ddd.json"
        typed = producer.read_text(encoding="utf-8").replace('"max": 100', '"max": 100, "max": 200')
        producer.write_text(typed, encoding="utf-8", newline="")
        reply = get(
            api,
            "/api/fix",
            file=posix(tmp_path, "b.ddd.json"),
            pointer="component.interface[0].definition",
            check="definition-mismatch",
        )
        assert (reply.status, reply.body["fixes"]) == (200, [])

    def test_a_fix_the_engine_refuses_is_a_refusal_the_page_can_act_on(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # `fixes_for` and `planned` each read the file from disk, moments apart, inside the one
        # request: an external rewrite or delete in that window is refused by `planned`, the way
        # `_settle`/`_unit_plan` are, rather than crashing into a generic 500.
        def refuse(*_: object) -> None:
            raise EditError(UNREADABLE, "a.ddd.json can no longer be read as utf-8")

        monkeypatch.setattr("ddd.gui.api.planned", refuse)
        reply = get(
            api,
            "/api/fix",
            file=posix(root, "a.ddd.json"),
            pointer="component.interface[0].definition",
            check="missing-id",
        )
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == "a.ddd.json can no longer be read as utf-8"

    def test_a_finding_with_no_fix_answers_none(self, api: Api, root: Path) -> None:
        reply = get(
            api,
            "/api/fix",
            file=posix(root, "a.ddd.json"),
            pointer="component.interface[0].definition",
            check="definition-mismatch",
        )
        assert (reply.status, reply.body["fixes"]) == (200, [])

    @pytest.mark.parametrize(
        ("query", "sentence"),
        [
            ({}, "fix takes ?file=, ?pointer= and ?check="),
            ({"file": "/p/a.ddd.json"}, "fix takes ?file=, ?pointer= and ?check="),
            ({"file": "/p/a.ddd.json", "pointer": "x"}, "fix takes ?file=, ?pointer= and ?check="),
            (
                {"file": "a.ddd.json", "pointer": "x", "check": "missing-id"},
                "fix takes ?file= as a file's path",
            ),
        ],
    )
    def test_a_malformed_request_is_bad(
        self, api: Api, query: dict[str, str], sentence: str
    ) -> None:
        assert get(api, "/api/fix", **query) == Reply(
            400, {"error": "bad-request", "message": sentence}
        )

    def test_a_file_of_no_project_is_not_found(self, api: Api, tmp_path: Path) -> None:
        reply = get(
            api,
            "/api/fix",
            file=(tmp_path / "elsewhere.ddd.json").resolve().as_posix(),
            pointer="component.interface[0].definition",
            check="missing-id",
        )
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_a_project_that_did_not_load_offers_no_fix(self, tmp_path: Path) -> None:
        # No index, no declarations: a revision whose project did not load has nothing to
        # reconcile, and this answers no fixes rather than an error - the one file such a
        # revision has is the project description itself.
        reply = get(
            unloaded(tmp_path),
            "/api/fix",
            file=posix(tmp_path, "p.ddd.json"),
            pointer="component.interface[0].definition",
            check="definition-mismatch",
        )
        assert (reply.status, reply.body["fixes"]) == (200, [])

    def test_fixing_needs_an_open_project(self, root: Path) -> None:
        reply = get(
            Api(Session(root)),
            "/api/fix",
            file=posix(root, "a.ddd.json"),
            pointer="component.interface[0].definition",
            check="missing-id",
        )
        assert (reply.status, reply.body["error"]) == (409, "no-project")


def dumped(source: Path, target: Path) -> None:
    """``target`` as ``ddd dump`` would write it for the project description at ``source``."""
    target.parent.mkdir(parents=True, exist_ok=True)
    assert main(["dump", str(source), "-o", str(target)]) == EXIT_OK


class TestCompare:
    def test_a_project_compared_against_a_dump_of_itself_matches(
        self, api: Api, root: Path
    ) -> None:
        dump = root / "baseline.json"
        dumped(root / "p.ddd.json", dump)
        reply = get(api, "/api/compare", baseline=dump.as_posix())
        assert reply.status == 200
        assert reply.body["revision"] == 1
        assert reply.body["verdict"] is True
        assert reply.body["findings"] == []
        assert reply.body["baseline_findings"] == []
        assert reply.body["renames"] == []

    def test_a_renamed_object_is_one_entry_with_its_id_its_old_name_and_its_new_one(
        self, tmp_path: Path
    ) -> None:
        speed = {"datatype": "uint16", "unit": "rpm", "id": "k7m2q9xr4t8w"}
        write_tree(
            tmp_path / "old",
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", **speed)),
            },
        )
        dump = tmp_path / "baseline.json"
        dumped(tmp_path / "old" / "p.ddd.json", dump)
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Velocity", **speed)),
            },
        )
        reply = get(api, "/api/compare", baseline=dump.as_posix())
        assert reply.status == 200
        assert reply.body["renames"] == [{"id": "k7m2q9xr4t8w", "old": "Speed", "new": "Velocity"}]

    def test_a_drifted_datatype_fails_the_verdict_with_a_changed_interface_finding(
        self, tmp_path: Path
    ) -> None:
        root = tmp_path
        write_tree(
            root,
            {
                "old/p.ddd.json": project("P", "a.ddd.json"),
                "old/a.ddd.json": component("A", declare("output", "Speed", "uint8", unit="rpm")),
            },
        )
        dump = root / "baseline.json"
        dumped(root / "old" / "p.ddd.json", dump)
        api = opened(
            root,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", "uint16", unit="rpm")),
            },
        )
        reply = get(api, "/api/compare", baseline=dump.as_posix())
        assert reply.status == 200
        assert reply.body["verdict"] is False
        changed = [f for f in reply.body["findings"] if f["check"] == "changed-interface"]
        assert len(changed) == 1
        assert changed[0]["file"] == posix(root, "p.ddd.json")
        # `compare()` takes one location for the whole call, the way `ddd compare`'s own text
        # report does, so every finding of a comparison is filed at the candidate's own project
        # file - never at the component that happens to declare the object. `route_of` only
        # opens a component file at a declaration's own pointer, so - like every finding
        # `/api/state` already answers this way for a file that did not load or names no place -
        # there is nothing here for the page to open either.
        assert changed[0]["route"] is None

    def test_comparing_a_project_against_itself_with_its_own_conflict_never_routes_into_it(
        self, tmp_path: Path
    ) -> None:
        """Comparing a project against itself is the first thing a reader tries, and a baseline only
        has to sit under the session root - it is not required to be a file other than the
        candidate's own. Here the open project has a `multiple-producers` conflict of its own, so
        reading it a second time as its own baseline forwards that same conflict, once per producer,
        at files that really are `revision.files`' own. Neither carries a route, though an api that
        asked "is this file one of the open project's" would answer yes, honestly, for a message
        that says "in the baseline: ...". A baseline finding is carried in its own field of the
        reply, `baseline_findings`, never in `findings` - marked by which one it is in, not by where
        its path happens to resolve to, and a page reading the wire is told the same way a test
        reading this reply's body is."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("output", "Speed", unit="rpm")),
            },
        )
        reply = get(api, "/api/compare", baseline=posix(tmp_path, "p.ddd.json"))
        assert reply.status == 200
        # Never here: `multiple-producers` is not one of `compare`'s own comparison checks, and
        # nothing the baseline's analysis forwards is ever mixed into this field.
        assert not any(f["check"] == "multiple-producers" for f in reply.body["findings"])
        forwarded = [
            f for f in reply.body["baseline_findings"] if f["check"] == "multiple-producers"
        ]
        assert len(forwarded) == 2
        assert all(f["message"].startswith("in the baseline: ") for f in forwarded)
        assert all(f["route"] is None for f in forwarded)
        # Each really is a file of the open project - the coincidence a path check alone
        # cannot tell apart from a baseline kept somewhere else entirely.
        assert {Path(f["file"]).name for f in forwarded} == {"a.ddd.json", "b.ddd.json"}

    def test_a_comparison_counts_each_statement_once_as_ddd_compare_does(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """On the Compare tab, a baseline of two components writing one variable forwards its
        ``multiple-producers``, which is filed on each producer. The reply lists both copies, and
        its ``statements`` count the one ``ddd compare`` prints."""
        speed = declare("output", "Speed", unit="rpm", id="aaaaaaaaaaaa")
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", speed),
                "b.ddd.json": component("B", declare("input", "Speed", unit="rpm")),
                "base/p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "base/a.ddd.json": component("A", speed),
                "base/b.ddd.json": component("B", speed),
            },
        )
        baseline, candidate = tmp_path / "base" / "p.ddd.json", tmp_path / "p.ddd.json"
        assert main(["compare", str(baseline), str(candidate), "--format", "json"]) == EXIT_FINDINGS
        printed = json.loads(capsys.readouterr().out)["summary"]
        body = get(api, "/api/compare", baseline=baseline.as_posix()).body
        assert body["findings"] == []
        assert [Path(f["file"]).name for f in body["baseline_findings"]] == [
            "a.ddd.json",
            "b.ddd.json",
        ]
        assert body.get("statements") == printed == {"error": 1, "warning": 0, "info": 0}

    @pytest.mark.parametrize("query", [{}, {"baseline": ""}])
    def test_a_missing_baseline_is_bad(self, api: Api, query: dict[str, str]) -> None:
        assert get(api, "/api/compare", **query) == Reply(
            400, {"error": "bad-request", "message": "compare takes ?baseline="}
        )

    def test_a_baseline_outside_the_root_is_refused(self, api: Api, tmp_path: Path) -> None:
        outside = tmp_path / "elsewhere.json"
        outside.write_text("{}")
        reply = get(api, "/api/compare", baseline=outside.as_posix())
        assert reply.status == 400
        assert "outside" in reply.body["message"]

    def test_an_unreadable_baseline_is_refused(self, api: Api, root: Path) -> None:
        reply = get(api, "/api/compare", baseline=posix(root, "missing.json"))
        assert reply.status == 400
        assert "unreadable" in reply.body["message"]

    @pytest.mark.parametrize("named", ["nothing.json", "folder"])
    def test_a_baseline_not_there_or_a_directory_is_refused_as_unreadable_and_no_more(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch, named: str
    ) -> None:
        """Named from the directory ``ddd gui`` was started in, as it is started there, a
        baseline that is not there and one that is a directory are both unreadable, and the
        refusal says that much: the system's own error after it - its number, and the path again
        as python quotes a string, every backslash of a Windows path doubled - is no reader's."""
        monkeypatch.chdir(root)
        (root / "folder").mkdir()
        assert get(api, "/api/compare", baseline=named) == Reply(
            400,
            {
                "error": "bad-request",
                "message": f"the baseline '{posix(root, named)}' is unreadable",
            },
        )

    def test_a_baseline_outside_is_refused_in_the_words_the_tab_says_its_reach_in(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The tab says a baseline is read under "the directory ddd gui was started in", and a
        baseline outside it is refused in those words, naming that directory."""
        monkeypatch.chdir(root)
        outside = (root / ".." / "elsewhere.json").resolve().as_posix()
        assert get(api, "/api/compare", baseline="../elsewhere.json") == Reply(
            400,
            {
                "error": "bad-request",
                "message": f"the baseline '{outside}' is outside the directory ddd gui was "
                f"started in, '{api.session.root.as_posix()}'",
            },
        )

    @pytest.mark.parametrize("quote", ['"', "'"], ids=["double", "single"])
    def test_a_baseline_in_quotes_is_the_path_between_them(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch, quote: str
    ) -> None:
        """A path copied with the quotes around it - Windows' Copy as path writes double ones, a
        shell's quoting single ones - is read as the path between them, absolute or relative: kept,
        the quotes would make it a path relative to the root, the first quote its first character,
        refused as unreadable, naming the root and the path one after the other."""
        monkeypatch.chdir(root)
        dumped(root / "p.ddd.json", root / "baseline.json")
        for baseline in (posix(root, "baseline.json"), "baseline.json"):
            reply = get(api, "/api/compare", baseline=f"{quote}{baseline}{quote}")
            assert reply.status == 200, reply.body
            assert reply.body["verdict"] is True, baseline
        assert get(api, "/api/compare", baseline=f"{quote}nothing.json{quote}") == Reply(
            400,
            {
                "error": "bad-request",
                "message": f"the baseline '{posix(root, 'nothing.json')}' is unreadable",
            },
        )

    @pytest.mark.parametrize("quotes", ['""', "''"], ids=["double", "single"])
    def test_quotes_around_nothing_are_no_baseline(self, api: Api, quotes: str) -> None:
        """Nothing between them, the quotes name no file: refused as no path is."""
        assert get(api, "/api/compare", baseline=quotes) == Reply(
            400, {"error": "bad-request", "message": "compare takes ?baseline= as a file's path"}
        )

    @pytest.mark.parametrize(
        "named",
        ['"nothing.json', "nothing.json'", "\"nothing.json'", '"'],
        ids=["opening-alone", "closing-alone", "two-unlike", "one-alone"],
    )
    def test_a_quote_that_is_not_one_of_a_pair_around_the_path_is_the_path_s_own(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch, named: str
    ) -> None:
        """Only a pair of like quotes at its two ends is taken off a baseline: any other quote is
        one of its own characters, as a file's name may hold one."""
        monkeypatch.chdir(root)
        assert get(api, "/api/compare", baseline=named) == Reply(
            400,
            {
                "error": "bad-request",
                "message": f"the baseline '{posix(root, named)}' is unreadable",
            },
        )

    def test_a_baseline_path_with_a_nul_byte_is_refused(self, api: Api) -> None:
        """Reader input over the wire: ``parse_qs`` decodes ``%00`` into a real NUL. Caught, it
        does not reach ``Path.resolve`` unguarded, which would leave the terminal holding a
        traceback and the reader a 500 telling them to go and read it - and ``ddd gui --host``
        widens the bind beyond loopback."""
        baseline = "base\x00line.json"
        reply = get(api, "/api/compare", baseline=baseline)
        assert (reply.status, reply.body["error"]) == (400, "bad-request")
        # Which of the four refusals answers this is platform-dependent, though a refusal
        # always does: `Path.resolve` raises `ValueError` on an embedded NUL on POSIX, straight
        # into the *unreadable* rule (`_resolved_baseline`'s `except (OSError, ValueError)`);
        # on Windows it resolves the path against the current drive instead - a real path that
        # merely lands outside the session root, straight into the confinement rule
        # (`is_relative_to`). Both name the path the reader typed in their message, which is
        # the one thing asserted here rather than pinning either reason by name.
        assert baseline in reply.body["message"]

    def test_a_baseline_whose_resolve_raises_a_value_error_is_refused(
        self, api: Api, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Forced rather than left to the platform, the way ``test_hardening.py``'s own
        ``test_a_path_refused_by_resolve_itself`` forces the same thing for the same reason: the
        NUL byte above only raises ``ValueError`` out of ``resolve()`` on POSIX, so the real test
        alone leaves this except clause unexercised on Windows - and the 100% coverage gate is
        read once per platform, not once for whichever machine happened to run the suite."""

        def refuse(self: Path, *args: object, **kwargs: object) -> Path:
            msg = "embedded null character in path"
            raise ValueError(msg)

        monkeypatch.setattr(Path, "resolve", refuse)
        reply = get(api, "/api/compare", baseline="whatever.json")
        assert (reply.status, reply.body["error"]) == (400, "bad-request")
        assert "whatever.json' is unreadable" in reply.body["message"]

    def test_a_baseline_whose_resolve_raises_an_os_error_is_refused(
        self, api: Api, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The other exception the same clause catches, which nothing above ever reaches on
        either platform: ``Path.resolve()`` can still raise ``OSError`` outright even unstrict -
        a symlink loop is the one case it does not swallow. Forced for its own sake and not only
        the gate's: one ``except`` clause covering two exceptions is a choice that could quietly
        drop either from its tuple, and only a test naming each one separately would notice."""

        def refuse(self: Path, *args: object, **kwargs: object) -> Path:
            msg = "Too many levels of symbolic links"
            raise OSError(40, msg)

        monkeypatch.setattr(Path, "resolve", refuse)
        reply = get(api, "/api/compare", baseline="whatever.json")
        assert (reply.status, reply.body["error"]) == (400, "bad-request")
        assert "whatever.json' is unreadable" in reply.body["message"]

    @pytest.mark.parametrize(
        "error",
        [
            RuntimeError("Symlink loop from 'whatever.json'"),
            RecursionError("maximum recursion depth exceeded"),
        ],
        ids=["a-loop-on-python-3.12", "a-chain-of-links-on-python-3.12"],
    )
    def test_a_baseline_whose_resolve_raises_as_python_3_12_does_is_refused(
        self, api: Api, monkeypatch: pytest.MonkeyPatch, error: Exception
    ) -> None:
        """The two python 3.12's ``Path.resolve`` raises besides those, which 3.13's never does:
        ``RuntimeError`` for a loop of links and ``RecursionError`` for a chain of about a
        thousand. Forced, one test each, for the reason the two above are."""

        def refuse(self: Path, *args: object, **kwargs: object) -> Path:
            raise error

        monkeypatch.setattr(Path, "resolve", refuse)
        assert get(api, "/api/compare", baseline="whatever.json") == Reply(
            400,
            {
                "error": "bad-request",
                "message": "the baseline 'whatever.json' is unreadable",
            },
        )

    def test_a_baseline_that_is_not_json_is_refused(self, api: Api, root: Path) -> None:
        (root / "bad.json").write_text("{not json at all")
        reply = get(api, "/api/compare", baseline=posix(root, "bad.json"))
        assert reply.status == 400
        assert "not valid json" in reply.body["message"]

    def test_a_baseline_that_is_neither_a_dictionary_nor_a_description_is_refused(
        self, api: Api, root: Path
    ) -> None:
        # The fourth reason, the one nobody thinks of: a perfectly valid json file that is
        # simply something else.
        (root / "odd.json").write_text(json.dumps({"something": "else"}))
        reply = get(api, "/api/compare", baseline=posix(root, "odd.json"))
        assert reply.status == 400
        assert "neither a dictionary nor a description" in reply.body["message"]

    def test_a_project_that_did_not_load_cannot_be_compared(self, tmp_path: Path) -> None:
        reply = get(unloaded(tmp_path), "/api/compare", baseline=posix(tmp_path, "p.ddd.json"))
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_a_missing_baseline_is_refused_before_any_project_is_looked_for(
        self, root: Path
    ) -> None:
        """The query first, on every route: asked with no project open and no baseline, the
        answer is the query's refusal, not the 409 of the project."""
        reply = get(Api(Session(root)), "/api/compare")
        assert reply == Reply(400, {"error": "bad-request", "message": "compare takes ?baseline="})

    def test_comparing_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/compare", baseline=posix(root, "p.ddd.json"))
        assert (reply.status, reply.body["error"]) == (409, "no-project")


def copied(tmp_path: Path, example: str, project_file: str) -> tuple[Api, Path]:
    """``ddd gui``'s api over a copy of one of the examples, and where the copy is: the example
    itself is never written to."""
    root = tmp_path / example
    shutil.copytree(EXAMPLES / example, root)
    session = Session(root)
    session.open(root / project_file)
    return Api(session, root / project_file), root


def contents(root: Path) -> dict[str, bytes]:
    """Every file under ``root``, by its path relative to it: what an edit may have changed."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def applied(api: Api, preview: dict[str, Any], label: str = "the change previewed") -> Reply:
    """A preview's edit posted exactly as the page posts it: each change without its hunks."""
    changes = [
        {key: change[key] for key in ("file", "fingerprint", "operations")}
        for change in preview["changes"]
    ]
    return post(api, "/api/edit", {"changes": changes, "label": label})


def with_unit(data: bytes, name: str, unit: str | None) -> bytes:
    """A file's bytes with the unit of the definition named ``name`` replaced by ``unit``, or
    taken out with its line for ``None``, and nothing else touched: the first ``"unit"`` member
    after that name, which in the examples is always followed by another member."""
    text = data.decode("utf-8")
    if unit is None:
        member = re.compile(rf'("name": "{name}"[\s\S]*?)\n *"unit": "[^"]*",')
        changed = member.sub(lambda found: found[1], text, count=1)
    else:
        value = re.compile(rf'("name": "{name}"[\s\S]*?"unit": )"[^"]*"')
        changed = value.sub(lambda found: found[1] + json.dumps(unit), text, count=1)
    assert changed != text
    return changed.encode("utf-8")


def findings_of(api: Api) -> set[tuple[str, str, str, str]]:
    """What the open project reports, each finding by its file, check, place and sentence."""
    return {(f["file"], f["check"], f["pointer"], f["message"]) for f in every_finding(api)}


class TestTheDemo:
    """The three endpoints over a copy of examples/demo, and what applying a preview writes."""

    CONTROLLER: Final = "components/controller.ddd.json"
    SENSOR_HUB: Final = "components/sensor_hub.ddd.json"

    @pytest.fixture
    def demo(self, tmp_path: Path) -> tuple[Api, Path]:
        """At revision 2: the demo's sub-project's own component costs opening one analysis
        more."""
        return copied(tmp_path, "demo", "demo.ddd.json")

    def test_a_variable_is_answered_with_each_file_declaring_it(
        self, demo: tuple[Api, Path]
    ) -> None:
        api, root = demo
        reply = get(api, "/api/variable", name="ValueA")
        assert reply.status == 200
        assert [
            (d["path"], d["component"], d["role"], d["stated"]["unit"], d["type"])
            for d in reply.body["declarations"]
        ] == [
            (posix(root, self.CONTROLLER), "Controller", "reads", '"%"', None),
            (posix(root, self.SENSOR_HUB), "SensorHub", "produces", '"%"', None),
        ]
        assert reply.body["findings"] == []

    def test_settling_a_conversion_onto_the_producers_own_layout_reaches_nothing_to_change(
        self, demo: tuple[Api, Path]
    ) -> None:
        # SensorHub (ValueA's producer) pretty-prints its conversion over three lines; Controller
        # keeps it compact. Drifting Controller's factor gives the settlement something real to
        # change; applying it writes the value in Controller's own layout, not SensorHub's - so a
        # second preview that compared text, as `ddd.lsp.edits.settle` alone does, would find
        # something to change again forever. It must not: this is the case that would go wrong.
        api, root = demo
        controller = root / self.CONTROLLER
        before = controller.read_text("utf-8")
        pattern = r'("name": "ValueA"[\s\S]*?"factor": )[0-9.]+'
        drifted = re.sub(pattern, r"\g<1>0.25", before, count=1)
        assert drifted != before
        controller.write_text(drifted, encoding="utf-8")
        assert api.session.poll() is True

        raw = next(
            key["values"][0]["raw"]
            for key in get(api, "/api/variable", name="ValueA").body["keys"]
            if key["key"] == "conversion"
        )
        preview = get(api, "/api/settle", name="ValueA", key="conversion", raw=raw).body
        assert [change["file"] for change in preview["changes"]] == [posix(root, self.CONTROLLER)]
        assert applied(api, preview).status == 200
        declarations = get(api, "/api/variable", name="ValueA").body["declarations"]
        controller_conversion = next(d for d in declarations if d["component"] == "Controller")[
            "stated"
        ]["conversion"]
        assert json.loads(controller_conversion) == {"kind": "linear", "factor": 0.5}

        again = get(api, "/api/settle", name="ValueA", key="conversion", raw=raw).body
        assert again["changes"] == []

    def test_without_a_vocabulary_the_units_in_use_are_answered_most_used_first(
        self, demo: tuple[Api, Path]
    ) -> None:
        api, _ = demo
        assert picked(get(api, "/api/units").body) == {
            "revision": 2,
            "vocabulary": None,
            "used": [
                {"unit": "%", "variables": 5},
                {"unit": "Hz", "variables": 3},
                {"unit": "V", "variables": 2},
                {"unit": "degC", "variables": 2},
                {"unit": "ms", "variables": 1},
            ],
        }

    def test_a_preview_writes_nothing_and_its_edit_changes_exactly_the_units(
        self, demo: tuple[Api, Path]
    ) -> None:
        api, root = demo
        before = contents(root)
        preview = get(api, "/api/settle", name="ValueA", key="unit", raw='"rpm"').body
        assert contents(root) == before
        assert [change["file"] for change in preview["changes"]] == [
            posix(root, self.CONTROLLER),
            posix(root, self.SENSOR_HUB),
        ]
        assert applied(api, preview).status == 200
        assert contents(root) == {
            **before,
            self.CONTROLLER: with_unit(before[self.CONTROLLER], "ValueA", "rpm"),
            self.SENSOR_HUB: with_unit(before[self.SENSOR_HUB], "ValueA", "rpm"),
        }

    def test_no_unit_takes_the_unit_out_of_every_declaration_and_nothing_else(
        self, demo: tuple[Api, Path]
    ) -> None:
        api, root = demo
        before = contents(root)
        preview = get(api, "/api/settle", name="ValueA", key="unit").body
        assert contents(root) == before
        assert [change["operations"] for change in preview["changes"]] == [
            [{"op": "remove", "pointer": "component.interface[0].definition.unit", "raw": None}],
            [{"op": "remove", "pointer": "component.interface[0].definition.unit", "raw": None}],
        ]
        assert applied(api, preview).status == 200
        assert contents(root) == {
            **before,
            self.CONTROLLER: with_unit(before[self.CONTROLLER], "ValueA", None),
            self.SENSOR_HUB: with_unit(before[self.SENSOR_HUB], "ValueA", None),
        }
        declarations = get(api, "/api/variable", name="ValueA").body["declarations"]
        assert [declaration["stated"].get("unit") for declaration in declarations] == [None, None]

    def test_the_units_tab_lists_every_unit_in_use_and_how_many_adopting_would_list(
        self, demo: tuple[Api, Path]
    ) -> None:
        api, _ = demo
        body = get(api, "/api/units").body
        assert body["adoptable"] == 5
        assert [
            (u["unit"], u["variables"], u["types"], u["members"], u["findings"])
            for u in body["units"]
        ] == [
            ("%", 5, 0, 0, 0),
            ("Hz", 3, 0, 0, 0),
            ("V", 2, 0, 0, 0),
            ("degC", 2, 0, 0, 0),
            ("ms", 1, 0, 0, 0),
        ]
        assert all((u["description"], u["files"]) == (None, []) for u in body["units"])

    def test_adopting_writes_the_units_file_includes_it_and_reports_nothing_more(
        self, demo: tuple[Api, Path]
    ) -> None:
        api, root = demo
        before = contents(root)
        reported = findings_of(api)
        preview = get(api, "/api/unit-plan", action="adopt").body
        assert contents(root) == before
        described, created = preview["changes"]
        assert (described["file"], created["file"]) == (
            posix(root, "demo.ddd.json"),
            posix(root, "units.ddd.json"),
        )
        assert described["fingerprint"] == fingerprint(before["demo.ddd.json"])
        assert created["fingerprint"] is None
        assert applied(api, preview).status == 200
        text = (root / "units.ddd.json").read_text(encoding="utf-8")
        assert created["hunks"] == [{"line": 1, "before": [], "after": text.splitlines()}]
        listed = json.loads(text)["units"]
        assert sorted(entry["unit"] for entry in listed) == ["%", "Hz", "V", "degC", "ms"]
        assert all(entry["description"] == "" for entry in listed)
        last = b'"subsystems/logging/logging.ddd.json"'
        assert contents(root) == {
            **before,
            "demo.ddd.json": before["demo.ddd.json"].replace(
                last, last + b',\n      "units.ddd.json"'
            ),
            "units.ddd.json": text.encode("utf-8"),
        }
        assert findings_of(api) <= reported
        units = get(api, "/api/units").body
        assert units["adoptable"] is None
        assert {u["unit"]: u["files"] for u in units["units"]}["Hz"] == [
            posix(root, "units.ddd.json")
        ]

    def test_undoing_an_adoption_takes_the_file_away_and_puts_the_description_back(
        self, demo: tuple[Api, Path]
    ) -> None:
        api, root = demo
        before = contents(root)
        preview = get(api, "/api/unit-plan", action="adopt").body
        assert applied(api, preview, "the vocabulary adopted").status == 200
        undo = get(api, "/api/undo", at=str(get(api, "/api/state").body["undoable"]["at"])).body
        assert undo["label"] == "the vocabulary adopted"
        changes = {Path(c["file"]).name: c for c in undo["changes"]}
        assert changes["units.ddd.json"]["gone"] is True
        assert changes["units.ddd.json"]["hunks"][0]["after"] == []
        assert changes["demo.ddd.json"]["gone"] is False
        assert post(api, "/api/undo", {"at": undo["at"]}).status == 200
        # Every file of the project is exactly as it was, the new one gone with the line that
        # included it.
        assert contents(root) == before

    def test_undoing_a_settlement_puts_a_re_laid_out_container_back_exactly(
        self, demo: tuple[Api, Path]
    ) -> None:
        api, root = demo
        before = contents(root)
        preview = get(
            api, "/api/settle", name="ValueA", key="limits", raw='{"min": 0, "max": 10}'
        ).body
        assert applied(api, preview, "the limits of ValueA").status == 200
        assert contents(root) != before
        assert post(api, "/api/undo", {"at": 1}).status == 200
        assert contents(root) == before


class TestTheVocabulary:
    """The three endpoints over a copy of examples/vocabulary, a project that pins its units."""

    PUMP: Final = "pump.ddd.json"

    @pytest.fixture
    def vocabulary(self, tmp_path: Path) -> tuple[Api, Path]:
        return copied(tmp_path, "vocabulary", "project.ddd.json")

    def test_the_vocabulary_is_answered_described_beside_the_units_in_use(
        self, vocabulary: tuple[Api, Path]
    ) -> None:
        api, _ = vocabulary
        assert picked(get(api, "/api/units").body) == {
            "revision": 1,
            "vocabulary": [
                {"unit": "rpm", "description": "rotational speed, revolutions per minute"},
                {"unit": "Nm", "description": "torque, newton metre"},
                {"unit": "degC", "description": "temperature"},
                {"unit": "kPa", "description": "pressure"},
            ],
            "used": [{"unit": "kPa", "variables": 2}, {"unit": "rpm", "variables": 1}],
        }

    def test_a_local_variable_is_answered_with_its_one_declaration(
        self, vocabulary: tuple[Api, Path]
    ) -> None:
        api, root = vocabulary
        declarations = get(api, "/api/variable", name="PumpSpeed").body["declarations"]
        assert [
            (d["path"], d["component"], d["role"], d["stated"]["unit"]) for d in declarations
        ] == [(posix(root, self.PUMP), "Pump", "local", '"rpm"')]

    def test_a_preview_writes_nothing_and_its_edit_changes_exactly_the_unit(
        self, vocabulary: tuple[Api, Path]
    ) -> None:
        api, root = vocabulary
        before = contents(root)
        preview = get(api, "/api/settle", name="PumpSpeed", key="unit", raw='"kPa"').body
        assert contents(root) == before
        assert [change["file"] for change in preview["changes"]] == [posix(root, self.PUMP)]
        assert applied(api, preview).status == 200
        assert contents(root) == {
            **before,
            self.PUMP: with_unit(before[self.PUMP], "PumpSpeed", "kPa"),
        }

    def test_a_unit_the_declared_type_fixes_is_left_to_the_type(
        self, vocabulary: tuple[Api, Path]
    ) -> None:
        api, root = vocabulary
        before = contents(root)
        declaration = get(api, "/api/variable", name="TorqueLimit").body["declarations"][0]
        assert (declaration["type"], declaration["fixed"]["unit"]) == ("Torque_t", '"Nm"')
        assert "unit" not in declaration["stated"]
        agreed = get(api, "/api/settle", name="TorqueLimit", key="unit", raw='"Nm"')
        assert (agreed.status, agreed.body["changes"]) == (200, [])
        refused = get(api, "/api/settle", name="TorqueLimit", key="unit", raw='"rpm"')
        assert (refused.status, refused.body["error"]) == (409, "fixed-by-type")
        assert "Torque_t" in refused.body["message"]
        assert contents(root) == before

    def test_the_units_tab_lists_the_vocabulary_beside_what_states_each_unit(
        self, vocabulary: tuple[Api, Path]
    ) -> None:
        api, root = vocabulary
        body = get(api, "/api/units").body
        listing = [posix(root, "units.ddd.json")]
        assert body["adoptable"] is None
        assert body["units"] == [
            {
                "unit": "Nm",
                "description": "torque, newton metre",
                "files": listing,
                "variables": 0,
                "types": 1,
                "members": 0,
                "findings": 0,
            },
            {
                "unit": "degC",
                "description": "temperature",
                "files": listing,
                "variables": 0,
                "types": 0,
                "members": 0,
                "findings": 0,
            },
            {
                "unit": "kPa",
                "description": "pressure",
                "files": listing,
                "variables": 2,
                "types": 0,
                "members": 0,
                "findings": 0,
            },
            {
                "unit": "rpm",
                "description": "rotational speed, revolutions per minute",
                "files": listing,
                "variables": 1,
                "types": 0,
                "members": 0,
                "findings": 0,
            },
        ]

    def test_a_unit_a_type_states_is_answered_with_its_entry_and_the_type(
        self, vocabulary: tuple[Api, Path]
    ) -> None:
        api, root = vocabulary
        assert get(api, "/api/unit", name="Nm").body == {
            "revision": 1,
            "unit": "Nm",
            "description": "torque, newton metre",
            "entries": [{"file": posix(root, "units.ddd.json"), "pointer": "units[1]"}],
            "sites": [
                {
                    "path": posix(root, self.PUMP),
                    "pointer": "component.types[0].unit",
                    "kind": "type",
                    "name": "Torque_t",
                    "component": None,
                    "role": None,
                }
            ],
            "findings": [],
        }

    def test_a_spelling_drifted_from_outside_merges_into_the_vocabularys_own(
        self, vocabulary: tuple[Api, Path]
    ) -> None:
        api, root = vocabulary
        original = contents(root)
        (root / self.PUMP).write_bytes(with_unit(original[self.PUMP], "PumpSpeed", "RPM"))
        assert api.session.poll() is True
        drifted = {u["unit"]: u for u in get(api, "/api/units").body["units"]}["RPM"]
        assert (drifted["description"], drifted["files"], drifted["findings"]) == (None, [], 1)
        before = contents(root)
        preview = get(api, "/api/unit-plan", action="rename", unit="RPM", to="rpm").body
        assert contents(root) == before
        assert [(c["file"], c["operations"]) for c in preview["changes"]] == [
            (
                posix(root, self.PUMP),
                [
                    {
                        "op": "set",
                        "pointer": "component.interface[0].definition.unit",
                        "raw": '"rpm"',
                    }
                ],
            )
        ]
        assert applied(api, preview).status == 200
        assert contents(root) == original
        units = {u["unit"]: u for u in get(api, "/api/units").body["units"]}
        assert "RPM" not in units
        assert (units["rpm"]["variables"], units["rpm"]["findings"]) == (1, 0)

    def test_a_description_is_written_into_its_entry_and_nowhere_else(
        self, vocabulary: tuple[Api, Path]
    ) -> None:
        api, root = vocabulary
        before = contents(root)
        preview = get(
            api, "/api/unit-plan", action="describe", unit="kPa", description="pressure, kilopascal"
        ).body
        assert contents(root) == before
        assert applied(api, preview).status == 200
        assert contents(root) == {
            **before,
            "units.ddd.json": before["units.ddd.json"].replace(
                b'"pressure"', b'"pressure, kilopascal"'
            ),
        }
        assert get(api, "/api/unit", name="kPa").body["description"] == "pressure, kilopascal"

    def test_a_unit_outside_the_vocabulary_is_added_in_the_form_its_entries_take(
        self, vocabulary: tuple[Api, Path]
    ) -> None:
        api, root = vocabulary
        original = contents(root)
        (root / self.PUMP).write_bytes(with_unit(original[self.PUMP], "ManifoldPressure", "bar"))
        assert api.session.poll() is True
        before = contents(root)
        preview = get(api, "/api/unit-plan", action="add", unit="bar").body
        assert contents(root) == before
        assert applied(api, preview).status == 200
        last = b'{ "unit": "kPa", "description": "pressure" }'
        assert contents(root) == {
            **before,
            "units.ddd.json": before["units.ddd.json"].replace(
                last, last + b',\n    { "unit": "bar", "description": "" }'
            ),
        }
        assert "unknown-unit" not in {f["check"] for f in every_finding(api)}

    def test_a_unit_nothing_states_is_removed_from_the_vocabulary(
        self, vocabulary: tuple[Api, Path]
    ) -> None:
        api, root = vocabulary
        before = contents(root)
        preview = get(api, "/api/unit-plan", action="remove", unit="degC").body
        assert contents(root) == before
        assert applied(api, preview).status == 200
        assert contents(root) == {
            **before,
            "units.ddd.json": before["units.ddd.json"].replace(
                b'    { "unit": "degC", "description": "temperature" },\n', b""
            ),
        }
        assert get(api, "/api/unit", name="degC").status == 404

    def test_a_unit_something_still_states_is_not_removed(
        self, vocabulary: tuple[Api, Path]
    ) -> None:
        api, root = vocabulary
        before = contents(root)
        reply = get(api, "/api/unit-plan", action="remove", unit="rpm")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert contents(root) == before


class TestUnitsTab:
    """The rows ``GET /api/units`` adds for the Units tab, and what adopting would list."""

    def test_a_project_with_a_vocabulary_is_refused_adopting_with_no_include_expanded(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The first of adopting's guards reads the index alone, and refuses a project with a
        vocabulary already: the units files among its includes, which only the guards after it
        read, are not looked for on disk at all - every include expanded and every file read,
        which while an analysis runs took the request seconds at 100,000 declarations."""
        api = opened(tmp_path, LISTED)
        asked: list[object] = []
        real = api_module.vocabulary_project

        def counted(*arguments: Any, **keywords: Any) -> Any:
            asked.append(arguments)
            return real(*arguments, **keywords)

        monkeypatch.setattr(api_module, "vocabulary_project", counted)
        assert get(api, "/api/units").body["adoptable"] is None
        assert asked == []

    def test_each_unit_in_use_is_a_row_and_adopting_would_list_it(self, api: Api) -> None:
        body = get(api, "/api/units").body
        assert body["units"] == [
            {
                "unit": "rpm",
                "description": None,
                "files": [],
                "variables": 1,
                "types": 0,
                "members": 0,
                "findings": 0,
            }
        ]
        assert body["adoptable"] == 1

    def test_a_unit_is_counted_by_the_variables_types_and_members_stating_it(
        self, tmp_path: Path
    ) -> None:
        (row,) = get(opened(tmp_path, STATED_THREE_WAYS), "/api/units").body["units"]
        assert (row["unit"], row["variables"], row["types"], row["members"]) == ("rpm", 1, 1, 1)

    def test_a_unit_listed_twice_counts_its_findings_on_both_entries_and_its_file_once(
        self, tmp_path: Path
    ) -> None:
        body = get(opened(tmp_path, LISTED_TWICE), "/api/units").body
        assert body["adoptable"] is None
        (row,) = body["units"]
        assert (row["files"], row["findings"]) == ([posix(tmp_path, "units.ddd.json")], 2)

    def test_a_project_the_analysis_could_not_read_has_no_rows_and_is_offered_no_adoption(
        self, tmp_path: Path
    ) -> None:
        """No index, so no plan: the offer answers as the plan does, and not with 0, which the
        banner reads as "it states no unit" - of a project nobody could read."""
        api = unloaded(tmp_path)
        body = get(api, "/api/units").body
        assert (body["units"], body["adoptable"]) == ([], None)
        reply = get(api, "/api/unit-plan", action="adopt")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_a_units_file_that_did_not_load_is_offered_no_adoption_the_plan_would_refuse(
        self, tmp_path: Path
    ) -> None:
        """The offer and the plan ask the same guards. Asked only whether a units file lists a
        unit the index holds, the offer would read a file that did not load as one listing
        nothing, and the banner would offer adopting two units the plan then refuses - a warning
        with no Adopt under it, for as long as the file being edited does not load."""
        api = opened(tmp_path, BROKEN_UNITS_FILE)
        assert get(api, "/api/units").body["adoptable"] is None
        reply = get(api, "/api/unit-plan", action="adopt")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "units.ddd.json did not load, so adopting could not list every unit in use"
        )

    def test_a_sub_projects_units_file_where_adopting_would_write_is_offered_no_adoption(
        self, tmp_path: Path
    ) -> None:
        """The same property in the rarer shape: the root description lists no units file, so
        adopting would write units.ddd.json beside it - where a sub-project's own already is."""
        api = opened(tmp_path, SUB_PROJECTS_UNITS_FILE)
        assert get(api, "/api/units").body["adoptable"] is None
        reply = get(api, "/api/unit-plan", action="adopt")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == (
            "adopting writes units.ddd.json beside p.ddd.json, and a file of that name is there "
            "already"
        )

    def test_a_units_file_declaring_nothing_reports_every_unit_and_offers_adopting_them(
        self, tmp_path: Path
    ) -> None:
        """The file opts the project in, so each stated unit is a row carrying its finding, and
        adoption is offered - the count the server gives is the page's whole answer to whether."""
        body = get(opened(tmp_path, EMPTY_UNITS_FILE), "/api/units").body
        assert body["vocabulary"] == []
        assert [(u["unit"], u["files"], u["findings"]) for u in body["units"]] == [
            ("Nm", [], 1),
            ("rpm", [], 1),
        ]
        assert body["adoptable"] == 2

    def test_adopting_fills_a_units_file_declaring_nothing(self, tmp_path: Path) -> None:
        """One file changed and none created: the project description keeps its ``includes``."""
        api = opened(tmp_path, EMPTY_UNITS_FILE)
        before = contents(tmp_path)
        preview = get(api, "/api/unit-plan", action="adopt").body
        assert [(Path(c["file"]).name, c["fingerprint"] is None) for c in preview["changes"]] == [
            ("units.ddd.json", False)
        ]
        assert applied(api, preview, "the vocabulary adopted").status == 200
        assert contents(tmp_path)["p.ddd.json"] == before["p.ddd.json"]
        listed = json.loads((tmp_path / "units.ddd.json").read_text(encoding="utf-8"))["units"]
        assert [entry["unit"] for entry in listed] == ["Nm", "rpm"]
        body = get(api, "/api/units").body
        assert body["adoptable"] is None
        assert [(u["unit"], u["findings"]) for u in body["units"]] == [("Nm", 0), ("rpm", 0)]


class TestUnit:
    def test_every_place_stating_a_unit_is_answered_with_its_variable(
        self, api: Api, root: Path
    ) -> None:
        reply = get(api, "/api/unit", name="rpm")
        assert reply.status == 200
        assert reply.body == {
            "revision": 1,
            "unit": "rpm",
            "description": None,
            "entries": [],
            "sites": [
                {
                    "path": posix(root, name),
                    "pointer": UNIT,
                    "kind": "variable",
                    "name": "Speed",
                    "component": component_name,
                    "role": role,
                }
                for name, component_name, role in (
                    ("a.ddd.json", "A", "produces"),
                    ("b.ddd.json", "B", "reads"),
                )
            ],
            "findings": [],
        }

    def test_a_type_and_a_structure_member_are_places_of_their_unit(self, tmp_path: Path) -> None:
        sites = get(opened(tmp_path, STATED_THREE_WAYS), "/api/unit", name="rpm").body["sites"]
        assert sorted(
            (s["kind"], s["name"], s["pointer"], s["component"], s["role"]) for s in sites
        ) == [
            ("member", "Sample_t.speed", "types[1].members[0].unit", None, None),
            ("type", "Speed_t", "types[0].unit", None, None),
            ("variable", "Speed", UNIT, "A", "produces"),
        ]

    def test_a_variable_its_file_no_longer_declares_there_is_left_out(
        self, api: Api, root: Path
    ) -> None:
        write_tree(root, {"b.ddd.json": component("B", declare("input", "Torque", unit="rpm"))})
        sites = get(api, "/api/unit", name="rpm").body["sites"]
        assert [(s["component"], s["name"]) for s in sites] == [("A", "Speed")]

    def test_a_place_on_a_file_unchanged_since_the_analysis_is_named_unread(
        self, api: Api, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Its component and role are the index's record of what the analysis loaded there:
        nothing reads a declaration again, where every file stating the unit was parsed."""

        def unread(*_: object) -> None:
            raise AssertionError("a declaration was read again from a file the analysis read")

        monkeypatch.setattr("ddd.project_units.declarations_of", unread)
        sites = get(api, "/api/unit", name="rpm").body["sites"]
        assert [(s["component"], s["name"], s["role"]) for s in sites] == [
            ("A", "Speed", "produces"),
            ("B", "Speed", "reads"),
        ]

    def test_a_place_on_a_file_changed_since_the_analysis_is_read_as_it_now_stands(
        self, api: Api, root: Path
    ) -> None:
        """Its component and its role as the file states them now, not as the analysis loaded
        them: the file's bytes are not the ones the revision fingerprinted."""
        write_tree(root, {"b.ddd.json": component("Bee", declare("output", "Speed", unit="rpm"))})
        sites = get(api, "/api/unit", name="rpm").body["sites"]
        assert [(s["component"], s["name"], s["role"]) for s in sites] == [
            ("A", "Speed", "produces"),
            ("Bee", "Speed", "produces"),
        ]

    def test_a_file_has_changed_since_unless_it_reads_as_the_revision_read_it(
        self, api: Api, root: Path
    ) -> None:
        """However the file is spelled; and a file the revision did not read at all has changed,
        having no reading to compare with."""
        revision = api.session.revision
        assert revision is not None
        changed = _changed_in(api._derive(revision))
        (root / "sub").mkdir()
        assert not changed(root / "sub" / ".." / "a.ddd.json")
        assert changed(root / "other" / "q.ddd.json")
        write_tree(root, {"b.ddd.json": component("B", declare("input", "Speed", unit="Hz"))})
        assert changed(root / "b.ddd.json")

    def test_a_unit_listed_twice_has_its_findings_on_both_entries(self, tmp_path: Path) -> None:
        body = get(opened(tmp_path, LISTED_TWICE), "/api/unit", name="rpm").body
        units = posix(tmp_path, "units.ddd.json")
        assert body["entries"] == [
            {"file": units, "pointer": "units[0]"},
            {"file": units, "pointer": "units[1]"},
        ]
        assert sorted((f["file"], f["check"], f["pointer"]) for f in body["findings"]) == [
            (units, "duplicate-unit", "units[0]"),
            (units, "duplicate-unit", "units[1]"),
        ]

    def test_a_unit_is_asked_for_by_name(self, api: Api) -> None:
        assert get(api, "/api/unit") == Reply(
            400, {"error": "bad-request", "message": "unit takes ?name="}
        )

    def test_a_unit_nothing_states_or_lists_is_not_found(self, api: Api) -> None:
        reply = get(api, "/api/unit", name="RPM")
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_a_unit_only_a_file_that_did_not_load_states_is_not_said_to_be_gone(
        self, tmp_path: Path
    ) -> None:
        reply = get(opened(tmp_path, HALF_SAVED), "/api/unit", name="Nm")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert "b.ddd.json did not load" in reply.body["message"]

    def test_a_project_the_analysis_could_not_read_cannot_say_what_it_states(
        self, tmp_path: Path
    ) -> None:
        reply = get(unloaded(tmp_path), "/api/unit", name="rpm")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_a_unit_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/unit", name="rpm")
        assert (reply.status, reply.body["error"]) == (409, "no-project")


class TestUnitPlan:
    def test_a_rename_is_previewed_as_the_edit_and_the_lines_it_changes(
        self, api: Api, root: Path
    ) -> None:
        before = contents(root)
        reply = get(api, "/api/unit-plan", action="rename", unit="rpm", to="Hz")
        assert reply.status == 200
        assert contents(root) == before
        assert reply.body["revision"] == 1
        assert [change["file"] for change in reply.body["changes"]] == [
            posix(root, "a.ddd.json"),
            posix(root, "b.ddd.json"),
        ]
        for change in reply.body["changes"]:
            name = Path(change["file"]).name
            lines = before[name].decode("utf-8").splitlines()
            line = next(n for n, text in enumerate(lines, 1) if '"unit": "rpm"' in text)
            assert change["fingerprint"] == fingerprint(before[name])
            assert change["operations"] == [{"op": "set", "pointer": UNIT, "raw": '"Hz"'}]
            assert change["hunks"] == [
                {
                    "line": line,
                    "before": [lines[line - 1]],
                    "after": [lines[line - 1].replace('"rpm"', '"Hz"')],
                }
            ]

    def test_each_file_a_rename_writes_is_scanned_once_before_its_edit(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A rename reads every file stating the unit before it plans, to see that each still
        holds the unit where the index found it (``unit_drift``), and the edit is made from the
        document it read: each file is scanned once as it stands and once as its edit leaves it,
        which the engine reads back. Scanned again for the edit, a unit renamed in the 1,167
        files of a generated project of 35,000 declarations was every one of them scanned three
        times."""
        scanned: list[str] = []
        init = Document.__init__

        def scanning(document: Document, text: str) -> None:
            scanned.append(text)
            init(document, text)

        monkeypatch.setattr(Document, "__init__", scanning)
        reply = get(api, "/api/unit-plan", action="rename", unit="rpm", to="Hz")
        assert reply.status == 200
        for name in ("a.ddd.json", "b.ddd.json"):
            text = (root / name).read_text(encoding="utf-8")
            renamed = text.replace('"unit": "rpm"', '"unit": "Hz"')
            assert (scanned.count(text), scanned.count(renamed)) == (1, 1)

    def test_posting_a_rename_changes_the_unit_everywhere_it_is_stated(
        self, api: Api, root: Path
    ) -> None:
        before = contents(root)
        preview = get(api, "/api/unit-plan", action="rename", unit="rpm", to="Hz").body
        assert applied(api, preview).status == 200
        assert contents(root) == {
            **before,
            **{
                name: before[name].replace(b'"unit": "rpm"', b'"unit": "Hz"')
                for name in ("a.ddd.json", "b.ddd.json")
            },
        }
        assert get(api, "/api/unit", name="rpm").status == 404

    @pytest.mark.parametrize(
        ("query", "sentence"),
        [
            ({}, "unit-plan takes ?action= one of rename, add, describe, remove, adopt"),
            (
                {"action": "merge", "unit": "rpm"},
                "unit-plan takes ?action= one of rename, add, describe, remove, adopt",
            ),
            ({"action": "rename", "unit": "rpm"}, "rename takes ?unit= and ?to="),
            ({"action": "rename", "to": "Hz"}, "rename takes ?unit= and ?to="),
            ({"action": "describe", "unit": "rpm"}, "describe takes ?unit= and ?description="),
            ({"action": "remove", "unit": ""}, "remove takes ?unit="),
        ],
    )
    def test_a_missing_or_unknown_parameter_is_a_bad_request(
        self, api: Api, query: dict[str, str], sentence: str
    ) -> None:
        reply = get(api, "/api/unit-plan", **query)
        assert reply == Reply(400, {"error": "bad-request", "message": sentence})

    @pytest.mark.parametrize(
        ("query", "sentence"),
        [
            ({"action": "rename", "unit": "rpm", "to": "rpm"}, "'rpm' is spelled that way already"),
            ({"action": "rename", "unit": "rpm", "to": ""}, "the empty unit is no unit"),
            ({"action": "add", "unit": "rpm"}, "p.ddd.json includes no units file to add 'rpm' to"),
        ],
    )
    def test_a_plan_its_rules_refuse_is_invalid_and_writes_nothing(
        self, api: Api, root: Path, query: dict[str, str], sentence: str
    ) -> None:
        before = contents(root)
        reply = get(api, "/api/unit-plan", **query)
        assert reply == Reply(409, {"error": "invalid", "message": sentence})
        assert contents(root) == before

    def test_a_unit_the_project_neither_states_nor_lists_is_not_found(self, api: Api) -> None:
        reply = get(api, "/api/unit-plan", action="rename", unit="Nm", to="rpm")
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_a_rename_while_a_file_does_not_load_is_unreadable_and_names_it(
        self, tmp_path: Path
    ) -> None:
        reply = get(
            opened(tmp_path, HALF_SAVED), "/api/unit-plan", action="rename", unit="rpm", to="Hz"
        )
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert "b.ddd.json" in reply.body["message"]

    def test_a_project_the_analysis_could_not_read_plans_nothing(self, tmp_path: Path) -> None:
        reply = get(unloaded(tmp_path), "/api/unit-plan", action="adopt")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "p.ddd.json did not load, so no unit of the project can be changed"
        )

    def test_a_project_not_read_though_every_file_read_loaded_names_its_description(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """With no index and no file that did not load to name, the refusal names the project's
        description, which the analysis read no further than, rather than naming nothing."""
        api = unloaded(tmp_path)
        revision = api.session.revision
        assert revision is not None
        loaded = tuple(dataclasses.replace(file, loaded=True) for file in revision.files)
        monkeypatch.setattr(api.session, "_revision", dataclasses.replace(revision, files=loaded))
        assert get(api, "/api/unit-plan", action="adopt") == Reply(
            409,
            {
                "error": "unreadable",
                "message": "p.ddd.json did not load, so no unit of the project can be changed",
            },
        )

    def test_a_preview_the_engine_refuses_is_a_refusal_the_page_can_act_on(
        self, api: Api, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(*_: object) -> None:
            raise EditError(UNVERIFIED, "does not read back")

        monkeypatch.setattr("ddd.gui.api.previewed", refuse)
        reply = get(api, "/api/unit-plan", action="rename", unit="rpm", to="Hz")
        assert (reply.status, reply.body["error"]) == (409, "unverified")

    def test_planning_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/unit-plan", action="adopt")
        assert (reply.status, reply.body["error"]) == (409, "no-project")


class TestTheTypesTab:
    """The three endpoints over a copy of examples/structures, and what applying a plan writes."""

    @pytest.fixture
    def structures(self, tmp_path: Path) -> tuple[Api, Path]:
        return copied(tmp_path, "structures", "project.ddd.json")

    def test_every_type_is_a_row_with_its_kind_and_uses(self, structures) -> None:
        api, _ = structures
        body = get(api, "/api/types").body
        rows = {row["name"]: row for row in body["types"]}
        assert [row["name"] for row in body["types"]] == sorted(rows)
        assert (rows["Temperature_t"]["kind"], rows["Temperature_t"]["uses"]) == ("scalar", 3)
        assert rows["DriverStatus_t"]["kind"] == "external"
        assert rows["Sample_t"]["kind"] == "struct"

    def test_a_scalar_answers_what_it_fixes_as_offers(self, structures) -> None:
        api, _ = structures
        body = get(api, "/api/type", name="Temperature_t").body
        assert (body["kind"], body["header"]) == ("scalar", None)
        assert body["description"].startswith("A temperature as every component")
        offers = {offer["key"]: offer for offer in body["keys"]}
        assert list(offers) == ["datatype", "unit", "conversion", "limits"]
        assert offers["unit"]["values"][0]["raw"] == '"degC"'
        assert offers["unit"]["editor"] == "unit"
        assert offers["datatype"]["carried"][0]["required"] is True
        assert offers["limits"]["carried"][0]["required"] is False
        assert body["members"] == []

    def test_a_scalar_answers_what_it_fixes_as_its_author_wrote_it(self, tmp_path: Path) -> None:
        """``GET /api/type`` answers each key as the json text the file holds, so a unit's
        characters and a number's spelling are the author's."""
        write_tree(tmp_path, {"p.ddd.json": project("P", "t.ddd.json")})
        (tmp_path / "t.ddd.json").write_text(
            '{"types": [{"type": "scalar", "name": "Temp_t", "datatype": "sint16", '
            '"unit": "\N{DEGREE SIGN}C", '
            '"conversion": {"kind": "linear", "factor": 1e-1, "offset": 0}, '
            '"limits": {"min": -4.0e1, "max": 1.5e2}}]}',
            encoding="utf-8",
        )
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        api = Api(session, tmp_path / "p.ddd.json", wait_seconds=0.05)
        body = get(api, "/api/type", name="Temp_t").body
        offers = {offer["key"]: offer for offer in body["keys"]}
        assert offers["unit"]["values"][0]["raw"] == '"\N{DEGREE SIGN}C"'
        assert offers["conversion"]["values"][0]["raw"] == (
            '{"kind": "linear", "factor": 1e-1, "offset": 0}'
        )
        assert offers["limits"]["values"][0]["raw"] == '{"min": -4.0e1, "max": 1.5e2}'

    def test_a_structure_answers_its_members_and_no_offers(self, structures) -> None:
        api, _ = structures
        body = get(api, "/api/type", name="Sensor_t").body
        assert body["keys"] == []
        assert [member["name"] for member in body["members"]] == [
            "latest",
            "status",
            "driver",
            "history",
        ]
        assert body["members"][3]["dimensions"] == ["8"]
        assert body["members"][0]["typename"] == "Sample_t"

    @pytest.mark.parametrize(
        ("key", "saved", "read"),
        [
            ("name", None, ""),
            ("member", "other", "value"),
            ("bits", "a", None),
            ("typename", 5, None),
            ("datatype", 5, None),
            ("unit", 5, None),
            ("dimensions", 5, []),
            ("dimensions", [2, "N"], ["2", "N"]),
        ],
    )
    def test_a_member_saved_with_a_key_the_contract_does_not_hold_is_read_as_saved(
        self, structures, key: str, saved: object, read: object
    ) -> None:
        """A save that still parses is answered while the open revision is the one before it:
        every key of the member is read by what the reply wants, and the rest is left to the
        finding the next analysis files."""
        api, root = structures

        def drift(document: dict[str, Any]) -> None:
            member = next(t for t in document["types"] if t["name"] == "Sample_t")["members"][0]
            member[key] = saved

        changed(root, "types.ddd.json", drift)
        reply = get(api, "/api/type", name="Sample_t")
        assert reply.status == 200
        assert reply.body["members"][0][key] == read

    @pytest.mark.parametrize("key", ["name", "member"])
    def test_a_member_saved_without_a_key_is_read_without_it(self, structures, key: str) -> None:
        api, root = structures

        def drift(document: dict[str, Any]) -> None:
            next(t for t in document["types"] if t["name"] == "Sample_t")["members"][0].pop(key)

        changed(root, "types.ddd.json", drift)
        reply = get(api, "/api/type", name="Sample_t")
        assert reply.status == 200
        assert reply.body["members"][0][key] == {"name": "", "member": "value"}[key]

    def test_an_external_saved_with_a_header_that_is_no_text_answers_none(self, structures) -> None:
        api, root = structures

        def drift(document: dict[str, Any]) -> None:
            next(t for t in document["types"] if t["name"] == "DriverStatus_t")["header"] = 5

        changed(root, "types.ddd.json", drift)
        reply = get(api, "/api/type", name="DriverStatus_t")
        assert (reply.status, reply.body["header"]) == (200, None)

    def test_an_external_answers_its_header(self, structures) -> None:
        api, _ = structures
        body = get(api, "/api/type", name="DriverStatus_t").body
        assert (body["kind"], body["header"]) == ("external", "driver_status.h")
        assert body["keys"] == []

    def test_the_uses_carry_the_component_and_the_role(self, structures) -> None:
        api, _ = structures
        body = get(api, "/api/type", name="Sensor_t").body
        assert [
            (use["kind"], use["name"], use["component"], use["role"]) for use in body["uses"]
        ] == [
            ("variable", "Inlet", "Sensing", "produces"),
            ("variable", "Inlet", "Monitoring", "reads"),
        ]

    def test_a_type_is_asked_for_by_name(self, structures) -> None:
        api, _ = structures
        assert get(api, "/api/type") == Reply(
            400, {"error": "bad-request", "message": "type takes ?name="}
        )

    def test_a_type_the_project_does_not_declare_is_not_found(self, structures) -> None:
        api, _ = structures
        reply = get(api, "/api/type", name="Nothing_t")
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_setting_a_unit_is_previewed_then_written(self, structures) -> None:
        api, root = structures
        before = contents(root)
        preview = get(
            api, "/api/type-plan", action="set", name="Temperature_t", key="unit", raw='"K"'
        ).body
        assert contents(root) == before
        assert [Path(change["file"]).name for change in preview["changes"]] == ["types.ddd.json"]
        assert applied(api, preview, "the unit of Temperature_t").status == 200
        assert '"unit": "K"' in (root / "types.ddd.json").read_text(encoding="utf-8")

    @pytest.mark.parametrize(
        ("key", "raw", "says"),
        [
            ("datatype", '"uint7"', "Input should be 'boolean', 'uint8', 'sint8', 'uint16'"),
            ("limits", '{"min": 10, "max": 1}', "min (10) is greater than max (1)"),
            ("conversion", '{"kind": "linear", "factor": 0}', "factor must not be zero"),
        ],
        ids=["a-datatype-that-is-none", "an-empty-range", "a-conversion-of-factor-0"],
    )
    def test_a_value_the_type_would_not_load_with_is_refused_before_anything_is_written(
        self, structures, key: str, raw: str, says: str
    ) -> None:
        """A plan whose Apply would write a types file the loader refuses, taking every type of the
        file with it, is refused instead, in the models' words, as the Shared files tab refuses a
        value its vocabulary's model would not take."""
        api, root = structures
        before = contents(root)
        reply = get(api, "/api/type-plan", action="set", name="Temperature_t", key=key, raw=raw)
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"].startswith(
            f"the type 'Temperature_t' in types.ddd.json would not load with that {key}: {says}"
        )
        assert contents(root) == before

    @pytest.mark.parametrize("raw", ['"rpm"', '"Nm"'], ids=["its-own-unit", "another-unit"])
    def test_a_type_the_analysis_refuses_already_is_planned_a_change_leaving_that_as_it_was(
        self, tmp_path: Path, raw: str
    ) -> None:
        """A double scaled by two runs past the largest float, which the analysis refuses at the
        type's conversion while its file loads. The tab asks a plan of a selected row's own value
        at once, and every row of the type was answered with a refusal blaming its own key: the
        refusal is the entry's, and a change leaving it as it was is planned."""
        doubled = {"kind": "linear", "factor": 2}
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "t.ddd.json"),
                "t.ddd.json": types(
                    scalar_type("Wide_t", "float64", unit="rpm", conversion=doubled)
                ),
            },
        )
        reply = get(api, "/api/type-plan", action="set", name="Wide_t", key="unit", raw=raw)
        assert reply.status == 200
        assert "error" not in reply.body

    def test_a_conversion_whose_derived_range_is_no_finite_one_is_refused_in_the_models_words(
        self, tmp_path: Path
    ) -> None:
        """A double scaled by two derives limits past the largest float: the type is refused as
        the models refuse it, before anything is written, and a scale that keeps them finite is
        planned."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "t.ddd.json"),
                "t.ddd.json": types(scalar_type("Wide_t", "float64")),
            },
        )
        before = contents(tmp_path)
        reply = get(
            api,
            "/api/type-plan",
            action="set",
            name="Wide_t",
            key="conversion",
            raw='{"kind": "linear", "factor": 2}',
        )
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"].startswith(
            "the type 'Wide_t' in t.ddd.json would not load with that conversion: the limits "
            "derived from 'float64' and this conversion are not finite"
        )
        assert contents(tmp_path) == before
        kept = get(
            api,
            "/api/type-plan",
            action="set",
            name="Wide_t",
            key="conversion",
            raw='{"factor": 0.5}',
        )
        assert kept.status == 200, kept.body

    def test_an_external_type_s_header_is_set_where_its_entry_names_it(self, structures) -> None:
        """The header is the one key an external type has to set: planned as one operation on
        the entry, and not as a rename, which the header's definition forbids."""
        api, _ = structures
        reply = get(
            api,
            "/api/type-plan",
            action="set",
            name="DriverStatus_t",
            key="header",
            raw='"other_driver.h"',
        )
        assert reply.status == 200, reply.body
        assert [
            (Path(change["file"]).name, [op["raw"] for op in change["operations"]])
            for change in reply.body["changes"]
        ] == [("types.ddd.json", ['"other_driver.h"'])]

    def test_renaming_rewrites_the_type_and_every_name_reaching_it(self, structures) -> None:
        api, root = structures
        preview = get(api, "/api/type-plan", action="rename", name="Sensor_t", to="Probe_t").body
        assert [Path(change["file"]).name for change in preview["changes"]] == [
            "monitoring.ddd.json",
            "sensing.ddd.json",
            "types.ddd.json",
        ]
        assert applied(api, preview, "the rename of 'Sensor_t' to 'Probe_t'").status == 200
        for name in ("monitoring.ddd.json", "sensing.ddd.json", "types.ddd.json"):
            text = (root / name).read_text(encoding="utf-8")
            assert "Sensor_t" not in text
        assert get(api, "/api/type", name="Probe_t").status == 200

    @pytest.mark.parametrize(
        ("to", "says"),
        [("Sample_t", "shares c's namespace"), ("uint16", "spells a base datatype")],
    )
    def test_a_rename_that_may_not_be_made_is_refused_in_the_editor_s_words(
        self, structures, to, says
    ) -> None:
        api, _ = structures
        reply = get(api, "/api/type-plan", action="rename", name="Temperature_t", to=to)
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert says in reply.body["message"]

    def test_an_external_type_is_not_renamed(self, structures) -> None:
        """Its name is the one its header defines: the plan refuses it, and the route
        answers that refusal as any other, before anything is written."""
        api, root = structures
        before = contents(root)
        reply = get(api, "/api/type-plan", action="rename", name="DriverStatus_t", to="X_t")
        assert reply == Reply(
            409,
            {
                "error": "invalid",
                "message": "'DriverStatus_t' is an external type whose name driver_status.h "
                "defines, so a rename here would leave that header defining the old one",
            },
        )
        assert contents(root) == before

    @pytest.mark.parametrize(
        ("query", "sentence"),
        [
            ({"action": "set", "name": "Temperature_t"}, "set takes ?name= and ?key="),
            ({"action": "rename", "name": "Temperature_t"}, "rename takes ?name= and ?to="),
            (
                {"action": "dance", "name": "Temperature_t"},
                "type-plan takes ?action= one of set, rename",
            ),
            ({"name": "Temperature_t", "to": "X_t"}, "type-plan takes ?action= one of set, rename"),
        ],
    )
    def test_a_plan_takes_the_parameters_its_action_names(
        self, structures, query: dict[str, str], sentence: str
    ) -> None:
        api, _ = structures
        reply = get(api, "/api/type-plan", **query)
        assert reply == Reply(400, {"error": "bad-request", "message": sentence})

    def test_a_finding_inside_a_type_carries_its_route(self, structures) -> None:
        api, root = structures
        # A unit no vocabulary lists is not reported here. Naming the external DriverStatus_t
        # directly - rather than through a structure member - is a type-kind, and the refusal's own
        # note ("declared here") points at the type's entry, so the mirrored copy of the finding is
        # filed there and routes to it. Drift the file rather than inventing a finding: replacing
        # the typename with "Sample_t" (a structure) instead produces a definition-mismatch between
        # the two components declaring 'Inlet', filed on their two declarations - neither of which
        # is inside a type's own entry - so it never routes to "type"; DriverStatus_t is the
        # substitution that actually lands a finding there.
        broken = (root / "sensing.ddd.json").read_text(encoding="utf-8")
        (root / "sensing.ddd.json").write_text(
            broken.replace('"typename": "Sensor_t"', '"typename": "DriverStatus_t"', 1),
            encoding="utf-8",
        )
        api.session.poll()
        routes = {
            finding["check"]: finding["route"]
            for finding in every_finding(api)
            if finding["route"] is not None and finding["route"]["kind"] == "type"
        }
        assert routes == {"type-kind": {"kind": "type", "name": "DriverStatus_t"}}

    def test_the_types_of_a_project_that_declares_none_are_empty(self, api: Api) -> None:
        # The `api` fixture's project has no types file at all.
        assert get(api, "/api/types").body["types"] == []

    def test_a_project_the_analysis_could_not_read_has_no_types(self, tmp_path: Path) -> None:
        body = get(unloaded(tmp_path), "/api/types").body
        assert body["types"] == []

    def test_a_project_the_analysis_could_not_read_cannot_answer_a_type(
        self, tmp_path: Path
    ) -> None:
        reply = get(unloaded(tmp_path), "/api/type", name="Temperature_t")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_a_project_the_analysis_could_not_read_plans_no_type_change(
        self, tmp_path: Path
    ) -> None:
        reply = get(
            unloaded(tmp_path), "/api/type-plan", action="rename", name="Temperature_t", to="X_t"
        )
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "p.ddd.json did not load, so no type of the project can be changed"
        )

    def test_a_type_the_project_neither_declares_cannot_be_changed(self, structures) -> None:
        api, _ = structures
        reply = get(api, "/api/type-plan", action="rename", name="Nothing_t", to="X_t")
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_a_type_preview_the_engine_refuses_is_a_refusal_the_page_can_act_on(
        self, structures, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        api, _ = structures

        def refuse(*_: object) -> None:
            raise EditError(UNVERIFIED, "does not read back")

        monkeypatch.setattr("ddd.gui.api.previewed", refuse)
        reply = get(api, "/api/type-plan", action="rename", name="Sensor_t", to="Probe_t")
        assert (reply.status, reply.body["error"]) == (409, "unverified")


class TestShared:
    """``GET /api/shared``: the Shared files tab's one table, over examples/vocabulary - the one
    example declaring a constant in a constants file (`TREND_SAMPLES`) and one inline in a
    component (`PRESSURE_CELLS`), both named by a dimension, two memory sections its pump places
    data in, and three measurement rasters it samples on, checking clean."""

    def test_the_table_lists_every_entry_of_every_kind_with_what_it_states(
        self, tmp_path: Path
    ) -> None:
        """All three vocabularies in one table, sorted by kind then name: the endpoint answers
        whatever `ddd.project_shared.HELD` holds, so a section row and then a raster row each
        arrived here without this route learning that either exists. A constant states the json
        text of its value; a section its access and its alignment; a raster its event and its
        cycle - which is why the column is headed `States` and not `Value`. The three rasters sort
        by name as strings, which puts `100ms` in front of `1ms`."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        body = get(api, "/api/shared").body
        assert body["revision"] == 1
        assert [(e["kind"], e["name"], e["states"]) for e in body["entries"]] == [
            ("constant", "PRESSURE_CELLS", "8"),
            ("constant", "TREND_SAMPLES", "16"),
            ("raster", "100ms", "event 2, 100ms"),
            ("raster", "10ms", "event 1, 10ms"),
            ("raster", "1ms", "event 0, 1ms"),
            ("section", ".calib", "read-only, align 4"),
            ("section", ".fast_ram", "read-write, align 4"),
        ]

    def test_each_row_counts_its_uses_and_its_findings(self, tmp_path: Path) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        rows = {e["name"]: e for e in get(api, "/api/shared").body["entries"]}
        assert (rows["PRESSURE_CELLS"]["uses"], rows["PRESSURE_CELLS"]["findings"]) == (1, 0)
        assert (rows["TREND_SAMPLES"]["uses"], rows["TREND_SAMPLES"]["findings"]) == (1, 0)

    def test_a_finding_on_a_shape_naming_a_constant_counts_on_its_row(self, tmp_path: Path) -> None:
        """Every fixture elsewhere in this class checks clean, so this is the one test that asks a
        row's own `findings` count to be anything but 0: a mutation that hard-codes it to 0 would
        pass every other test of the file. `dimension-value` is filed at the shape naming the
        constant, not at its own entry (`located_on` counts both), so breaking `TREND_SAMPLES`'s
        value files exactly one finding, on the one row, without disturbing `PRESSURE_CELLS`'s."""
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        text = (root / "constants.ddd.json").read_text(encoding="utf-8")
        (root / "constants.ddd.json").write_text(
            text.replace('"value": 16', '"value": 0'), encoding="utf-8"
        )
        api.session.poll()
        rows = {e["name"]: e for e in get(api, "/api/shared").body["entries"]}
        assert rows["TREND_SAMPLES"]["findings"] == 1
        assert rows["PRESSURE_CELLS"]["findings"] == 0

    def test_a_project_declaring_none_of_them_has_an_empty_table(self, api: Api) -> None:
        # The `api` fixture's project includes neither a constants file nor a sections one.
        assert get(api, "/api/shared").body["entries"] == []

    def test_a_project_the_analysis_could_not_read_has_an_empty_table(self, tmp_path: Path) -> None:
        assert get(unloaded(tmp_path), "/api/shared").body["entries"] == []

    def test_shared_needs_an_open_project(self, root: Path) -> None:
        assert get(Api(Session(root)), "/api/shared").status == 409


def reading(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Every file read from now on through ``Path.read_bytes`` or ``Path.read_text``, in order."""
    read: list[Path] = []
    as_bytes, as_text = Path.read_bytes, Path.read_text

    def reading_bytes(path: Path) -> bytes:
        read.append(path)
        return as_bytes(path)

    def reading_text(path: Path, *arguments: Any, **keywords: Any) -> str:
        read.append(path)
        return as_text(path, *arguments, **keywords)

    monkeypatch.setattr(Path, "read_bytes", reading_bytes)
    monkeypatch.setattr(Path, "read_text", reading_text)
    return read


class TestASharedPlanReadsTheProjectOnlyToAdd:
    """Of the four verbs a vocabulary of the Shared files tab plans, only ``add`` needs to know
    where the vocabulary's own files are, which reads every file the project description includes -
    and a panel asks for a plan at each keystroke. The other three read only what they plan."""

    @pytest.mark.parametrize(
        ("route", "query", "status", "files"),
        [
            (
                "/api/constant-plan",
                {"action": "set", "name": "TREND_SAMPLES", "key": "value", "raw": "32"},
                200,
                ["constants.ddd.json"],
            ),
            (
                "/api/constant-plan",
                {"action": "rename", "name": "TREND_SAMPLES", "to": "SAMPLE_SLOTS"},
                200,
                ["constants.ddd.json", "pump.ddd.json"],
            ),
            ("/api/constant-plan", {"action": "remove", "name": "TREND_SAMPLES"}, 409, []),
            (
                "/api/section-plan",
                {"action": "set", "name": ".calib", "key": "description", "raw": '"flash"'},
                200,
                ["sections.ddd.json"],
            ),
            (
                "/api/raster-plan",
                {"action": "set", "name": "10ms", "key": "description", "raw": '"control"'},
                200,
                ["rasters.ddd.json"],
            ),
        ],
        ids=["a-constant-set", "renamed", "removed", "a-section-set", "a-raster-set"],
    )
    def test_a_plan_but_add_reads_no_file_but_those_it_plans(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        route: str,
        query: dict[str, str],
        status: int,
        files: list[str],
    ) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        read = reading(monkeypatch)
        reply = get(api, route, **query)
        assert reply.status == status, reply.body
        assert sorted({path.name for path in read}) == files

    def test_add_still_finds_where_the_vocabulary_is_kept(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        read = reading(monkeypatch)
        preview = get(api, "/api/constant-plan", action="add", name="SPARE_CELLS", raw="4").body
        assert [change["file"] for change in preview["changes"]] == [
            posix(root, "constants.ddd.json")
        ]
        assert "project.ddd.json" in {path.name for path in read}


class TestConstant:
    """``GET /api/constant`` and ``GET /api/constant-plan``, over examples/vocabulary and a
    handful of small trees it cannot exercise on its own: an absent key, a constants file that
    did not load, a stray one beside the project description, and a constant nothing uses."""

    def test_the_panel_names_its_entry_its_uses_and_its_description(self, tmp_path: Path) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        body = get(api, "/api/constant", name="PRESSURE_CELLS").body
        assert body["revision"] == 1
        assert body["value"] == "8"
        assert body["description"] == "cells of the pressure manifold"
        assert body["file"] == posix(root, "pump.ddd.json")
        assert body["pointer"] == "component.constants[0]"
        assert [(u["kind"], u["name"], u["component"]) for u in body["uses"]] == [
            ("variable", "ManifoldPressure", "Pump")
        ]
        assert body["findings"] == []

    def test_a_constant_declared_in_a_constants_file_answers_the_same_shape(
        self, tmp_path: Path
    ) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        body = get(api, "/api/constant", name="TREND_SAMPLES").body
        assert body["value"] == "16"
        assert body["description"].startswith("sample slots of a pressure trend buffer")
        assert body["file"] == posix(root, "constants.ddd.json")
        assert body["pointer"] == "constants[0]"
        assert [(u["kind"], u["name"], u["component"]) for u in body["uses"]] == [
            ("variable", "PressureTrend", "Pump")
        ]

    def test_a_dimension_value_finding_routes_back_to_the_constant_and_nowhere_else(
        self, tmp_path: Path
    ) -> None:
        """``FindingRoute.kind`` has a ``"constant"`` member: without it, building this very finding
        for the panel would raise a ``pydantic.ValidationError`` before a test reached the assertion
        below, and every other test of this class happens to ask about a constant with no finding on
        it, which is why only this one would catch the member left out. Also checks the finding does
        not bleed into a different constant's own count."""
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        text = (root / "constants.ddd.json").read_text(encoding="utf-8")
        (root / "constants.ddd.json").write_text(
            text.replace('"value": 16', '"value": 0'), encoding="utf-8"
        )
        api.session.poll()
        trend = get(api, "/api/constant", name="TREND_SAMPLES").body
        findings = {f["check"]: f for f in trend["findings"]}
        assert findings["dimension-value"]["route"] == {
            "kind": "constant",
            "name": "TREND_SAMPLES",
        }
        pressure = get(api, "/api/constant", name="PRESSURE_CELLS").body
        assert pressure["findings"] == []

    def test_a_constant_is_asked_for_by_name(self, tmp_path: Path) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        assert get(api, "/api/constant") == Reply(
            400, {"error": "bad-request", "message": "constant takes ?name="}
        )

    def test_a_constant_the_project_does_not_declare_is_not_found(self, tmp_path: Path) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/constant", name="NOTHING")
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_a_name_only_a_file_that_did_not_load_declares_is_not_said_to_be_gone(
        self, tmp_path: Path
    ) -> None:
        files = {
            "p.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": json.dumps(
                component(
                    "A",
                    declare("output", "Speed", unit="rpm"),
                    constants=[{"name": "GHOST", "value": 1}],
                ),
                indent=2,
            )[:60],
        }
        reply = get(opened(tmp_path, files), "/api/constant", name="GHOST")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert "a.ddd.json did not load" in reply.body["message"]

    def test_a_project_the_analysis_could_not_read_cannot_answer_a_constant(
        self, tmp_path: Path
    ) -> None:
        reply = get(unloaded(tmp_path), "/api/constant", name="TREND_SAMPLES")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_a_constant_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/constant", name="TREND_SAMPLES")
        assert (reply.status, reply.body["error"]) == (409, "no-project")

    def test_setting_a_value_is_previewed_then_written(self, tmp_path: Path) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        before = contents(root)
        preview = get(
            api, "/api/constant-plan", action="set", name="PRESSURE_CELLS", key="value", raw="9"
        ).body
        assert contents(root) == before
        assert [Path(c["file"]).name for c in preview["changes"]] == ["pump.ddd.json"]
        assert applied(api, preview, "the value of PRESSURE_CELLS").status == 200
        assert '"value": 9' in (root / "pump.ddd.json").read_text(encoding="utf-8")

    def test_renaming_rewrites_the_entry_and_every_shape_naming_it(self, tmp_path: Path) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        preview = get(
            api, "/api/constant-plan", action="rename", name="TREND_SAMPLES", to="SAMPLE_COUNT"
        ).body
        assert [Path(c["file"]).name for c in preview["changes"]] == [
            "constants.ddd.json",
            "pump.ddd.json",
        ]
        label = "the rename of 'TREND_SAMPLES' to 'SAMPLE_COUNT'"
        assert applied(api, preview, label).status == 200
        for name in ("constants.ddd.json", "pump.ddd.json"):
            assert "TREND_SAMPLES" not in (root / name).read_text(encoding="utf-8")
        assert get(api, "/api/constant", name="SAMPLE_COUNT").status == 200
        assert get(api, "/api/constant", name="TREND_SAMPLES").status == 404

    @pytest.mark.parametrize(
        ("to", "says"),
        [("PRESSURE_CELLS", "is the name of the declared constant"), ("if", "is reserved")],
    )
    def test_a_rename_that_may_not_be_made_is_refused_in_the_editor_s_words(
        self, tmp_path: Path, to: str, says: str
    ) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/constant-plan", action="rename", name="TREND_SAMPLES", to=to)
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert says in reply.body["message"]

    def test_removing_an_unused_constant_takes_its_entry_out(self, tmp_path: Path) -> None:
        api = opened(tmp_path, UNUSED_CONSTANT)
        preview = get(api, "/api/constant-plan", action="remove", name="SPARE").body
        assert applied(api, preview, "SPARE removed").status == 200
        assert get(api, "/api/constant", name="SPARE").status == 404

    def test_removing_the_only_constant_a_file_declares_leaves_it_declaring_nothing(
        self, tmp_path: Path
    ) -> None:
        """The file's own list may be empty: the removal is applied, and what is left,
        `{"constants": []}`, loads, reported as `empty-vocabulary` at the list - so the project
        stays open rather than emptying the page.
        """
        api = opened(tmp_path, SOLE_CONSTANT_IN_A_FILE)
        preview = get(api, "/api/constant-plan", action="remove", name="SOLE").body
        assert applied(api, preview, "SOLE removed").status == 200
        written = json.loads((tmp_path / "c.ddd.json").read_text(encoding="utf-8"))
        assert written == {"constants": []}
        assert [(f["check"], f["severity"], f["pointer"]) for f in every_finding(api)] == [
            ("empty-vocabulary", "info", "constants")
        ]
        assert get(api, "/api/constant", name="SOLE").status == 404

    def test_removing_the_only_constant_a_component_declares_inline_takes_the_key_with_it(
        self, tmp_path: Path
    ) -> None:
        """The other home, whose list may still not be empty: a component publishing no constant
        leaves the key out, so the key goes with its last entry. `"constants": []` written there
        would stop the component loading, and `Speed` - every variable it declares - would leave
        the project along with the constant the reader meant to remove."""
        api = opened(tmp_path, SOLE_CONSTANT_IN_A_COMPONENT)
        preview = get(api, "/api/constant-plan", action="remove", name="SOLE").body
        assert [change["operations"] for change in preview["changes"]] == [
            [{"op": "remove", "pointer": "component.constants", "raw": None}]
        ]
        assert applied(api, preview, "SOLE removed").status == 200
        written = json.loads((tmp_path / "a.ddd.json").read_text(encoding="utf-8"))
        assert "constants" not in written["component"]
        assert "schema" not in {f["check"] for f in every_finding(api)}
        assert get(api, "/api/variable", name="Speed").status == 200
        assert get(api, "/api/constant", name="SOLE").status == 404

    def test_removing_a_constant_a_shape_names_is_refused(self, tmp_path: Path) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        before = contents(root)
        reply = get(api, "/api/constant-plan", action="remove", name="TREND_SAMPLES")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert "pump.ddd.json" in reply.body["message"]
        assert contents(root) == before

    def test_adding_to_an_existing_constants_file_is_previewed_then_written(
        self, tmp_path: Path
    ) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        preview = get(api, "/api/constant-plan", action="add", name="SPARE_CELLS", raw="4").body
        assert [Path(c["file"]).name for c in preview["changes"]] == ["constants.ddd.json"]
        assert applied(api, preview, "SPARE_CELLS declared").status == 200
        text = (root / "constants.ddd.json").read_text(encoding="utf-8")
        assert '"name": "SPARE_CELLS"' in text
        assert get(api, "/api/constant", name="SPARE_CELLS").status == 200

    def test_adding_when_the_project_has_no_constants_file_creates_one(
        self, api: Api, root: Path
    ) -> None:
        before = contents(root)
        preview = get(api, "/api/constant-plan", action="add", name="NEW_CONST", raw="5").body
        assert contents(root) == before
        # Sorted by path, as `Plan` promises: "constants.ddd.json" sorts before
        # "p.ddd.json" beside it, unlike the units precedent this test is modelled on, where the
        # project file happens to sort first - so the two are told apart here by which one has a
        # fingerprint rather than by position.
        created, described = preview["changes"]
        assert (Path(described["file"]).name, Path(created["file"]).name) == (
            "p.ddd.json",
            "constants.ddd.json",
        )
        assert described["fingerprint"] == fingerprint(before["p.ddd.json"])
        assert created["fingerprint"] is None
        assert applied(api, preview, "NEW_CONST declared").status == 200
        text = (root / "constants.ddd.json").read_text(encoding="utf-8")
        assert created["hunks"] == [{"line": 1, "before": [], "after": text.splitlines()}]
        # The whole entry, not just its name: `add` gives `description` an empty string of its
        # own although the form asks for none, and nothing else in this suite says so - the hunk
        # above is checked against the file it wrote, so it agrees with whatever was written.
        assert json.loads(text)["constants"] == [
            {"name": "NEW_CONST", "value": 5, "description": ""}
        ]
        assert '"constants.ddd.json"' in (root / "p.ddd.json").read_text(encoding="utf-8")

    def test_an_add_of_a_name_already_declared_is_refused_in_the_editor_s_words(
        self, tmp_path: Path
    ) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/constant-plan", action="add", name="PRESSURE_CELLS", raw="1")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert "is the name of the declared constant" in reply.body["message"]

    def test_an_add_while_the_constants_file_did_not_load_is_unreadable(
        self, tmp_path: Path
    ) -> None:
        reply = get(
            opened(tmp_path, UNREADABLE_CONSTANTS),
            "/api/constant-plan",
            action="add",
            name="NEW",
            raw="1",
        )
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert "c.ddd.json" in reply.body["message"]

    def test_an_add_while_a_file_nobody_could_read_is_included_creates_nothing(
        self, tmp_path: Path
    ) -> None:
        """Measured before it was guarded: with `sizes.ddd.json` truncated mid-save, the index is
        still built - so the 409 the route gives an unreadable project never fires - and this
        request answered 200 with a two-edit plan creating a second `constants.ddd.json` and
        adding it to `project.includes`. What the truncated file declares is unknown, so the name
        declared here can collide with one in it the moment it is saved."""
        api = opened(tmp_path, HALF_WRITTEN_CONSTANTS)
        before = contents(tmp_path)
        reply = get(api, "/api/constant-plan", action="add", name="NEW_ONE", raw="8")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert "sizes.ddd.json did not parse" in reply.body["message"]
        assert contents(tmp_path) == before

    def test_an_add_that_would_overwrite_a_stray_file_is_refused(self, tmp_path: Path) -> None:
        reply = get(
            opened(tmp_path, STRAY_CONSTANTS_FILE),
            "/api/constant-plan",
            action="add",
            name="NEW",
            raw="1",
        )
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert "constants.ddd.json" in reply.body["message"]

    def test_a_constant_no_file_declares_cannot_be_changed(self, tmp_path: Path) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/constant-plan", action="set", name="NOPE", key="value", raw="1")
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_setting_an_absent_key_to_nothing_is_an_empty_plan_not_a_refusal(
        self, tmp_path: Path
    ) -> None:
        reply = get(
            opened(tmp_path, NO_DESCRIPTION),
            "/api/constant-plan",
            action="set",
            name="BARE",
            key="description",
        )
        assert reply.status == 200
        assert reply.body["changes"] == []

    def test_a_malformed_raw_is_bad_before_any_refusal_about_the_project(
        self, tmp_path: Path
    ) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(
            api,
            "/api/constant-plan",
            action="set",
            name="TREND_SAMPLES",
            key="value",
            raw="not json",
        )
        assert (reply.status, reply.body["error"]) == (400, "bad-request")

    @pytest.mark.parametrize(
        ("query", "sentence"),
        [
            ({}, "constant-plan takes ?action= one of set, rename, add, remove"),
            (
                {"action": "dance", "name": "TREND_SAMPLES"},
                "constant-plan takes ?action= one of set, rename, add, remove",
            ),
            ({"action": "set", "name": "TREND_SAMPLES"}, "set takes ?name= and ?key="),
            (
                {"action": "set", "name": "", "key": "value", "raw": "1"},
                "set takes ?name= and ?key=",
            ),
            ({"action": "rename", "name": "TREND_SAMPLES"}, "rename takes ?name= and ?to="),
            ({"action": "add", "name": "NEW"}, "add takes ?name= and ?raw="),
            ({"action": "add", "name": "NEW", "raw": ""}, "add takes ?name= and ?raw="),
            ({"action": "remove"}, "remove takes ?name="),
        ],
    )
    def test_a_missing_or_unknown_parameter_is_a_bad_request(
        self, tmp_path: Path, query: dict[str, str], sentence: str
    ) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/constant-plan", **query)
        assert reply == Reply(400, {"error": "bad-request", "message": sentence})

    def test_a_project_the_analysis_could_not_read_plans_no_constant_change(
        self, tmp_path: Path
    ) -> None:
        reply = get(unloaded(tmp_path), "/api/constant-plan", action="remove", name="X")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "p.ddd.json did not load, so no constant of the project can be changed"
        )

    def test_a_constant_preview_the_engine_refuses_is_a_refusal_the_page_can_act_on(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")

        def refuse(*_: object) -> None:
            raise EditError(UNVERIFIED, "does not read back")

        monkeypatch.setattr("ddd.gui.api.previewed", refuse)
        reply = get(
            api, "/api/constant-plan", action="set", name="TREND_SAMPLES", key="value", raw="20"
        )
        assert (reply.status, reply.body["error"]) == (409, "unverified")

    def test_constant_plan_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/constant-plan", action="remove", name="X")
        assert (reply.status, reply.body["error"]) == (409, "no-project")


class TestSection:
    """``GET /api/section`` and ``GET /api/section-plan``, over examples/vocabulary and the small
    trees it cannot supply: both of its sections are placed in, so neither may be removed, and it
    has a sections file, so nothing there reaches ``add``'s creating arm.

    The constants pair's sibling, request for request, which is the point: the two routes run the
    same five verbs over a different :class:`~ddd.project_shared.Vocabulary`, so a case one of
    them answers and the other does not would be a case the descriptor failed to describe.
    """

    def test_the_panel_names_its_entry_its_keys_and_the_variable_it_holds(
        self, tmp_path: Path
    ) -> None:
        """`access` and `description` arrive as prose and `alignment` as the json text its file
        spells, which is what `SECTIONS.strings` decides: read the other way round, `access` would
        carry its quotes onto the chooser and `alignment` would come back empty, the value at that
        key being no string."""
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        body = get(api, "/api/section", name=".calib").body
        assert body["revision"] == 1
        assert body["name"] == ".calib"
        assert body["access"] == "read-only"
        assert body["alignment"] == "4"
        assert body["description"].startswith("calibration flash")
        assert body["file"] == posix(root, "sections.ddd.json")
        assert body["pointer"] == "sections[1]"
        assert [(u["kind"], u["name"], u["component"], u["pointer"]) for u in body["uses"]] == [
            ("variable", "TorqueLimit", "Pump", "component.interface[3].definition.section")
        ]
        assert body["findings"] == []

    def test_a_section_two_definitions_place_data_in_lists_both(self, tmp_path: Path) -> None:
        """The count is the one a reader of the tab came for - which variables sit there - so a
        panel listing whichever the index happened to record first would be worse than none.
        `.calib` above holds one; `.fast_ram` is the example's other section and holds two."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        body = get(api, "/api/section", name=".fast_ram").body
        assert body["access"] == "read-write"
        assert [u["name"] for u in body["uses"]] == ["PumpSpeed", "ManifoldPressure"]

    def test_a_finding_at_a_definition_placing_data_there_is_the_section_s_own(
        self, tmp_path: Path
    ) -> None:
        """Both arms of the panel's own filter in one revision: `section-access` is filed at the
        definition's `section` key - a use site, never the entry - so making `.fast_ram` read-only
        files one finding per measurement it holds, on that panel, and leaves `.calib`'s empty.

        Each leads back to the section it is shown on, which is `PLACEMENT_KEY` reaching through the
        api: both findings name `.fast_ram`, the `access` they complain about is the one this panel
        edits, and the two variables they are also about are in the `uses` list beside them. The
        route is pointer shaped, so the same request does not answer `{"kind": "variable", ...}`."""
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        text = (root / "sections.ddd.json").read_text(encoding="utf-8")
        (root / "sections.ddd.json").write_text(
            text.replace(
                '"section": ".fast_ram", "access": "read-write"',
                '"section": ".fast_ram", "access": "read-only"',
            ),
            encoding="utf-8",
        )
        api.session.poll()
        fast = get(api, "/api/section", name=".fast_ram").body
        assert [(f["check"], f["route"]) for f in fast["findings"]] == [
            ("section-access", {"kind": "section", "name": ".fast_ram"}),
            ("section-access", {"kind": "section", "name": ".fast_ram"}),
        ]
        assert [f["message"].split("'")[1] for f in fast["findings"]] == [
            "PumpSpeed",
            "ManifoldPressure",
        ]
        assert [u["name"] for u in fast["uses"]] == ["PumpSpeed", "ManifoldPressure"]
        assert get(api, "/api/section", name=".calib").body["findings"] == []

    def test_a_duplicate_section_finding_routes_back_to_the_section(self, tmp_path: Path) -> None:
        """`FindingRoute.kind` has a `"section"` member, and `_finding` builds that model for every
        finding of every request: without the member, this panel would raise a
        `pydantic.ValidationError` before a test could reach the assertion. Every other test of this
        class asks about a section carrying no section-routed finding, which is why only this one
        would catch the member left out.

        Both copies are listed, each leading back here: the repeat's, filed at the later entry and
        naming this one by its note, and the one filed again at this entry's own record, where the
        note points."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "s.ddd.json"),
                "s.ddd.json": {
                    "sections": [
                        {"section": ".calib", "access": "read-only", "alignment": 4},
                        {"section": ".calib", "access": "read-write", "alignment": 8},
                    ]
                },
            },
        )
        body = get(api, "/api/section", name=".calib").body
        assert [(f["check"], f["pointer"], f["route"]) for f in body["findings"]] == [
            ("duplicate-section", "sections[1]", {"kind": "section", "name": ".calib"}),
            ("duplicate-section", "sections[0]", {"kind": "section", "name": ".calib"}),
        ]

    def test_a_consumers_stray_section_key_is_neither_counted_nor_listed_on_the_section(
        self, tmp_path: Path
    ) -> None:
        """Both halves of the same rule, end to end: the route obeys it and so do the reader's two
        screens.

        `consumer-storage` is filed at `component.interface[i].definition.section`, so it matches
        every pointer test `located_on` makes: counted so, this project's `.ram` row would read
        `findings: 1` and its panel list a finding whose route leaves the panel, with nothing in it
        a reader can act on. The Findings column is what a reader scans for what needs attention, so
        a count they cannot act on is worse than no count.

        The finding is not lost, only re-attributed, which the third assertion holds: the project
        still reports it, at the declaration that states the key, where the fix is. And the `uses`
        count stays at two - the consumer's key really does name the section, which is exactly what
        `consumer-storage` complains about."""
        api = opened(tmp_path, CONSUMER_PLACES)
        row = {e["name"]: e for e in get(api, "/api/shared").body["entries"]}[".ram"]
        assert (row["uses"], row["findings"]) == (2, 0)
        assert get(api, "/api/section", name=".ram").body["findings"] == []
        assert {f["check"]: f["route"] for f in every_finding(api)}["consumer-storage"] == {
            "kind": "variable",
            "name": "Gain",
        }

    def test_an_unknown_section_leads_to_the_name_the_definition_names(
        self, tmp_path: Path
    ) -> None:
        """The route the page turns into a pre-filled add form: the name is in no index, so the
        panel would answer 404 and the route carries it anyway."""
        routes = {f["check"]: f["route"] for f in every_finding(opened(tmp_path, PLACED_NOWHERE))}
        assert routes["unknown-section"] == {"kind": "section", "name": ".nvm"}

    def test_a_section_is_asked_for_by_name(self, tmp_path: Path) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/section")
        assert (reply.status, reply.body["error"]) == (400, "bad-request")
        assert reply.body["message"] == "section takes ?name="

    def test_a_section_the_project_does_not_declare_is_not_found(self, tmp_path: Path) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/section", name=".nvm")
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_a_name_only_a_sections_file_that_did_not_load_declares_is_not_said_to_be_gone(
        self, tmp_path: Path
    ) -> None:
        reply = get(opened(tmp_path, UNREADABLE_SECTIONS), "/api/section", name=".bad")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert "s.ddd.json did not load" in reply.body["message"]

    def test_a_project_the_analysis_could_not_read_cannot_answer_a_section(
        self, tmp_path: Path
    ) -> None:
        reply = get(unloaded(tmp_path), "/api/section", name=".calib")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_a_section_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/section", name=".calib")
        assert (reply.status, reply.body["error"]) == (409, "no-project")

    def test_setting_an_alignment_is_previewed_then_written(self, tmp_path: Path) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        before = contents(root)
        preview = get(
            api, "/api/section-plan", action="set", name=".calib", key="alignment", raw="8"
        ).body
        assert contents(root) == before
        assert [Path(c["file"]).name for c in preview["changes"]] == ["sections.ddd.json"]
        assert applied(api, preview, "the alignment of .calib").status == 200
        assert '"alignment": 8' in (root / "sections.ddd.json").read_text(encoding="utf-8")
        assert get(api, "/api/section", name=".calib").body["alignment"] == "8"

    def test_renaming_rewrites_the_entry_and_every_definition_placing_data_there(
        self, tmp_path: Path
    ) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        preview = get(api, "/api/section-plan", action="rename", name=".calib", to=".eeprom").body
        assert [Path(c["file"]).name for c in preview["changes"]] == [
            "pump.ddd.json",
            "sections.ddd.json",
        ]
        assert applied(api, preview, "the rename of '.calib' to '.eeprom'").status == 200
        for name in ("sections.ddd.json", "pump.ddd.json"):
            assert ".calib" not in (root / name).read_text(encoding="utf-8")
        assert get(api, "/api/section", name=".eeprom").status == 200
        assert get(api, "/api/section", name=".calib").status == 404

    def test_declaring_one_takes_a_json_text_per_key_the_model_gives_no_default(
        self, tmp_path: Path
    ) -> None:
        """Where a constant's `add` takes a lone `?raw=`: a section the file states no `access` or
        no `alignment` for is one that does not load, so both are the request's to supply and
        `description`, which defaults, is not."""
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        preview = get(
            api,
            "/api/section-plan",
            action="add",
            name=".nvm",
            access='"read-write"',
            alignment="8",
        ).body
        assert [Path(c["file"]).name for c in preview["changes"]] == ["sections.ddd.json"]
        assert applied(api, preview, ".nvm declared").status == 200
        declared = json.loads((root / "sections.ddd.json").read_text(encoding="utf-8"))
        assert declared["sections"][-1] == {
            "section": ".nvm",
            "access": "read-write",
            "alignment": 8,
            "description": "",
        }
        assert get(api, "/api/section", name=".nvm").status == 200

    def test_adding_when_the_project_has_no_sections_file_creates_one(
        self, api: Api, root: Path
    ) -> None:
        """`SECTIONS.filename` and `SECTIONS.containers[0]` both, in the bytes of a file nothing
        else in this suite ever sees written: the name beside the description and the key its one
        entry is wrapped in."""
        before = contents(root)
        preview = get(
            api,
            "/api/section-plan",
            action="add",
            name=".nvm",
            access='"read-write"',
            alignment="4",
        ).body
        assert contents(root) == before
        described, created = preview["changes"]
        assert (Path(described["file"]).name, Path(created["file"]).name) == (
            "p.ddd.json",
            "sections.ddd.json",
        )
        assert (described["fingerprint"], created["fingerprint"]) == (
            fingerprint(before["p.ddd.json"]),
            None,
        )
        assert applied(api, preview, ".nvm declared").status == 200
        assert created["hunks"] == [
            {
                "line": 1,
                "before": [],
                "after": [
                    "{",
                    '  "sections": [',
                    '    { "section": ".nvm", "access": "read-write", "alignment": 4, '
                    '"description": "" }',
                    "  ]",
                    "}",
                ],
            }
        ]
        assert '"sections.ddd.json"' in (root / "p.ddd.json").read_text(encoding="utf-8")

    def test_removing_a_section_nothing_places_data_in_takes_its_entry_out(
        self, tmp_path: Path
    ) -> None:
        api = opened(tmp_path, UNUSED_SECTION)
        preview = get(api, "/api/section-plan", action="remove", name=".spare").body
        assert applied(api, preview, ".spare removed").status == 200
        assert get(api, "/api/section", name=".spare").status == 404
        assert get(api, "/api/section", name=".ram").status == 200

    @pytest.mark.parametrize(
        ("query", "says"),
        [
            (
                {"action": "rename", "name": ".calib", "to": "my section"},
                "'my section' is not a usable linker section name",
            ),
            (
                {"action": "rename", "name": ".calib", "to": ".fast_ram"},
                "'.fast_ram' is already a section this project declares",
            ),
            (
                {"action": "add", "name": ".fast_ram", "access": '"read-write"', "alignment": "4"},
                "'.fast_ram' is already a section this project declares",
            ),
            (
                {"action": "set", "name": ".calib", "key": "alignment", "raw": "3"},
                "3 is not an alignment a section may state, so '.calib' cannot take it in "
                "sections.ddd.json: a power of two",
            ),
            (
                {"action": "add", "name": ".nvm", "access": '"read-write"', "alignment": "3"},
                "3 is not an alignment a section may state, so '.nvm' cannot take it in "
                "sections.ddd.json: a power of two",
            ),
            (
                {"action": "set", "name": ".calib", "key": "access", "raw": '"read-sideways"'},
                "\"read-sideways\" is not an access a section may state, so '.calib' cannot take "
                "it in sections.ddd.json: read-write or read-only",
            ),
            (
                {"action": "set", "name": ".calib", "key": "access"},
                "a section states an access, so '.calib' cannot be left without one in "
                "sections.ddd.json",
            ),
            (
                {"action": "set", "name": ".calib", "key": "unit", "raw": '"rpm"'},
                "a section has no 'unit' to set in sections.ddd.json: it states access, "
                "alignment and description",
            ),
            (
                {"action": "remove", "name": ".calib"},
                "'.calib' has 1 use, the first in pump.ddd.json",
            ),
        ],
    )
    def test_a_change_the_project_refuses_says_why_in_the_format_s_own_words(
        self, tmp_path: Path, query: dict[str, str], says: str
    ) -> None:
        """The refusals of the route, each asserted by its sentence and not only by its code. Each
        is a substring long enough that a rewording fails here, where a test that checks a file name
        or a clause would pass a sentence rewritten around it.

        Nothing is written either: a refusal that had already touched a file would be the one
        outcome none of these codes can describe."""
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        before = contents(root)
        reply = get(api, "/api/section-plan", **query)
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert says in reply.body["message"]
        assert contents(root) == before

    def test_removing_the_only_section_a_file_declares_leaves_it_declaring_nothing(
        self, tmp_path: Path
    ) -> None:
        """The constants case at the second vocabulary: applied, and the file left behind loads."""
        api = opened(tmp_path, SOLE_SECTION_IN_A_FILE)
        preview = get(api, "/api/section-plan", action="remove", name=".sole").body
        assert applied(api, preview, ".sole removed").status == 200
        written = json.loads((tmp_path / "s.ddd.json").read_text(encoding="utf-8"))
        assert written == {"sections": []}
        assert [(f["check"], f["severity"], f["pointer"]) for f in every_finding(api)] == [
            ("empty-vocabulary", "info", "sections")
        ]
        assert get(api, "/api/section", name=".sole").status == 404

    def test_a_section_no_file_declares_cannot_be_changed(self, tmp_path: Path) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/section-plan", action="set", name=".nope", key="alignment", raw="8")
        assert (reply.status, reply.body["error"]) == (404, "not-found")
        assert reply.body["message"] == (
            "no file of this project declares a section called '.nope'"
        )

    def test_an_add_while_the_sections_file_did_not_load_is_unreadable(
        self, tmp_path: Path
    ) -> None:
        reply = get(
            opened(tmp_path, UNREADABLE_SECTIONS),
            "/api/section-plan",
            action="add",
            name=".new",
            access='"read-write"',
            alignment="4",
        )
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert (
            "s.ddd.json did not load, so what it declares is unknown and '.new' cannot be added "
            "to it" in reply.body["message"]
        )

    def test_an_add_while_a_file_nobody_could_read_is_included_creates_nothing(
        self, tmp_path: Path
    ) -> None:
        """What `places.ddd.json` holds is unknown, so whether this project already keeps its
        sections there is unknown too - and a second `sections.ddd.json` written beside the
        description could collide with a name in it the moment the first one parses again."""
        api = opened(tmp_path, HALF_WRITTEN_SECTIONS)
        before = contents(tmp_path)
        reply = get(
            api,
            "/api/section-plan",
            action="add",
            name=".nvm",
            access='"read-write"',
            alignment="4",
        )
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert "places.ddd.json did not parse" in reply.body["message"]
        assert "keeps its sections there is unknown" in reply.body["message"]
        assert contents(tmp_path) == before

    def test_an_add_that_would_overwrite_a_stray_file_is_refused(self, tmp_path: Path) -> None:
        reply = get(
            opened(tmp_path, STRAY_SECTIONS_FILE),
            "/api/section-plan",
            action="add",
            name=".nvm",
            access='"read-write"',
            alignment="4",
        )
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert (
            "declaring '.nvm' writes sections.ddd.json beside p.ddd.json, and a file of that name "
            "is there already" in reply.body["message"]
        )

    @pytest.mark.parametrize(
        ("query", "said"),
        [
            (
                {"action": "set", "name": ".calib", "key": "alignment", "raw": "not json"},
                "'not json' is not one json value: Expecting value: line 1 column 1 (char 0)",
            ),
            (
                {"action": "add", "name": ".nvm", "access": "read-write", "alignment": "4"},
                "'read-write' is not one json value: Expecting value: line 1 column 1 (char 0)",
            ),
            (
                {"action": "add", "name": ".nvm", "access": '"read-write"', "alignment": "4 8"},
                "'4 8' is not one json value: Extra data: line 1 column 3 (char 2)",
            ),
        ],
    )
    def test_a_value_that_is_not_json_is_bad_before_any_refusal_about_the_project(
        self, tmp_path: Path, query: dict[str, str], said: str
    ) -> None:
        """`?access=read-write` is the mistake this guard is really for. Left to the model, it
        would meet *"read-write is not an access a section may state ... : read-write or
        read-only"* - a sentence naming the value it refuses among the ones it allows, because
        what is wrong with it is the missing quotes and not the word."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/section-plan", **query)
        assert reply == Reply(400, {"error": "bad-request", "message": said})

    def test_two_values_that_are_not_json_are_refused_in_a_fixed_order(
        self, tmp_path: Path
    ) -> None:
        """One bad value has only one sentence to answer with; two have a choice, and the choice is
        the panel's field order. `AddSection` declares its parts in `SECTIONS.keys`' order filtered
        to the required ones, and a query is refused for the first part it reads that is not json
        - so the refusal is about `access`, the first field the form draws, and not about
        whichever key a container happened to yield first."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(
            api,
            "/api/section-plan",
            action="add",
            name=".nvm",
            access="read-write",
            alignment="4 8",
        )
        assert reply == Reply(
            400,
            {
                "error": "bad-request",
                "message": "'read-write' is not one json value: Expecting value: line 1 column 1 "
                "(char 0)",
            },
        )

    def test_two_values_the_model_refuses_name_the_same_one_every_run(self, tmp_path: Path) -> None:
        """The same choice one layer down, and the one the written file cannot show: `_entry_text`
        composes the entry in `SECTIONS.keys` order, so the bytes an `add` writes do not depend on
        how `raws` was built - but `add_entry` and `_created` both judge `raws.items()` in insertion
        order and stop at the first key the model refuses. `_declared` builds it in the panel's
        order, so a request with a bad `access` and a bad `alignment` meets the access refusal."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(
            api,
            "/api/section-plan",
            action="add",
            name=".nvm",
            access='"read-sideways"',
            alignment="3",
        )
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"].startswith(
            '"read-sideways" is not an access a section may state'
        )

    def test_a_declared_entry_is_built_in_the_panels_own_order(self) -> None:
        """The other walk, pinned the same way, plus one promise of its own: `description` comes
        after the required keys and not among them. It is the key `add` supplies itself, so no
        refusal can be about it."""
        given = {key: f'"{key}"' for key in WIDE_KEYS}
        assert list(_declared(WIDE, given)) == [*WIDE_KEYS, "description"]

    def test_a_key_the_panel_draws_but_the_model_defaults_is_not_a_request_parameter(self) -> None:
        """The arm of `_required_keys`'s filter that skips a key: `description` is drawn by both
        real vocabularies and required by neither, so it is never asked of a request. Asserted
        because a comprehension filter registers no branch with coverage.py - the loop there is
        written as statements for that reason, and this is the test that would notice if the skip
        stopped happening.

        `WIDE` draws `f, d, b, e, a, c`, where the panel's order and a sort disagree on every
        position: the order holds only if it is read off `Vocabulary.keys`, and fails against a
        sort, which would put `access` before `alignment` because of the alphabet rather than
        because that is the field the reader is looking at."""
        assert _required_keys(WIDE) == list(WIDE_KEYS)
        assert "description" not in _required_keys(SECTIONS)

    @pytest.mark.parametrize(
        ("query", "sentence"),
        [
            ({}, "section-plan takes ?action= one of set, rename, add, remove"),
            (
                {"action": "dance", "name": ".calib"},
                "section-plan takes ?action= one of set, rename, add, remove",
            ),
            ({"action": "set", "name": ".calib"}, "set takes ?name= and ?key="),
            (
                {"action": "set", "name": "", "key": "alignment", "raw": "4"},
                "set takes ?name= and ?key=",
            ),
            ({"action": "rename", "name": ".calib"}, "rename takes ?name= and ?to="),
            (
                {"action": "add", "name": ".nvm", "access": '"read-write"'},
                "add takes ?name= and ?access= and ?alignment=",
            ),
            (
                {"action": "add", "name": ".nvm", "alignment": "4"},
                "add takes ?name= and ?access= and ?alignment=",
            ),
            ({"action": "remove"}, "remove takes ?name="),
        ],
    )
    def test_a_missing_or_unknown_parameter_is_a_bad_request(
        self, tmp_path: Path, query: dict[str, str], sentence: str
    ) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/section-plan", **query)
        assert reply == Reply(400, {"error": "bad-request", "message": sentence})

    def test_the_actions_a_section_plan_offers_are_named_in_its_refusal(
        self, tmp_path: Path
    ) -> None:
        """The noun comes off the descriptor, so a route wired to the wrong vocabulary would say
        `constant-plan` here - which no status code would show."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/section-plan", action="dance")
        assert reply.body["message"] == (
            "section-plan takes ?action= one of set, rename, add, remove"
        )

    def test_an_add_names_a_parameter_for_each_key_the_section_model_requires(self) -> None:
        """The one thing neither the endpoint's tests nor the coverage gate can see going wrong:
        `AddSection`'s parts and `SECTIONS.required` are two tables of the same fact, and
        `_declared` reads the request by the second. A key added to the model's required set
        without a part there would raise `KeyError` inside the route - a 500 where a reader
        should meet a form.

        Asserted against `_required_keys` rather than against `sorted(...)`, so the two statements
        are the relation and the literal rather than the relation twice: the parts after `?name=`
        are the required keys in the order the panel draws them, which is also the order a
        refusal names them in - the order the model reads them in."""
        assert [*AddSection.model_fields] == ["action", "name", *_required_keys(SECTIONS)]
        assert [*AddSection.model_fields] == ["action", "name", "access", "alignment"]

    def test_a_project_the_analysis_could_not_read_plans_no_section_change(
        self, tmp_path: Path
    ) -> None:
        reply = get(unloaded(tmp_path), "/api/section-plan", action="remove", name=".calib")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "p.ddd.json did not load, so no section of the project can be changed"
        )

    def test_a_section_preview_the_engine_refuses_is_a_refusal_the_page_can_act_on(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")

        def refuse(*_: object) -> None:
            raise EditError(UNVERIFIED, "does not read back")

        monkeypatch.setattr("ddd.gui.api.previewed", refuse)
        reply = get(api, "/api/section-plan", action="set", name=".calib", key="alignment", raw="8")
        assert (reply.status, reply.body["error"]) == (409, "unverified")

    def test_section_plan_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/section-plan", action="remove", name=".calib")
        assert (reply.status, reply.body["error"]) == (409, "no-project")


class TestRaster:
    """``GET /api/raster`` and ``GET /api/raster-plan``, over examples/vocabulary and the small
    trees it cannot supply.

    The third of the pair, request for request, which is the point: the same five verbs over a
    third :class:`~ddd.project_shared.Vocabulary`, so a case two of them answer and the third does
    not would be a case the descriptor failed to describe.

    The example is richer here than it is for a section: its ``100ms`` is named by nothing, so
    ``remove``'s happy path needs no tree of its own, and its ``10ms`` and ``1ms`` are named by a
    component's own default and by a definition respectively - the two kinds of use, one apiece.

    Every refusal below is asserted whole, with ``==``: a tail reworded in
    :data:`~ddd.project_shared.RASTERS` fails here rather than passing a substring check. Each
    sentence is what the source renders, not one copied from elsewhere.
    """

    def test_the_panel_names_its_entry_its_keys_and_the_component_measuring_in_it(
        self, tmp_path: Path
    ) -> None:
        """`event` arrives as the json text its file spells and `cycle` and `description` as the
        strings they hold, which is what `RASTERS.strings` decides: read the other way round,
        `cycle` would carry its quotes onto the panel and `event` would come back empty, the value
        at that key being no string.

        The use is the component's own, `Pump` naming `10ms` as the default for everything it
        produces - a use inside no definition at all, and the one `SectionUse.kind` could not
        describe."""
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        body = get(api, "/api/raster", name="10ms").body
        assert body["revision"] == 1
        assert body["name"] == "10ms"
        assert body["event"] == "1"
        assert body["cycle"] == "10ms"
        assert body["description"] == "control task"
        assert body["file"] == posix(root, "rasters.ddd.json")
        assert body["pointer"] == "rasters[1]"
        assert [(u["kind"], u["name"], u["component"], u["pointer"]) for u in body["uses"]] == [
            ("component", "Pump", "Pump", "component.raster")
        ]
        assert body["findings"] == []

    def test_a_definition_measured_in_a_raster_is_a_use_of_the_variable(
        self, tmp_path: Path
    ) -> None:
        """The other kind, and the one a section's panel also lists: `PumpSpeed` states `1ms`
        itself rather than taking its component's default, so the reader is shown which variable is
        sampled there and in which component."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        body = get(api, "/api/raster", name="1ms").body
        assert body["event"] == "0"
        assert [(u["kind"], u["name"], u["component"], u["pointer"]) for u in body["uses"]] == [
            ("variable", "PumpSpeed", "Pump", "component.interface[0].definition.raster")
        ]

    def test_a_raster_named_both_ways_lists_both_uses_in_the_index_s_own_order(
        self, tmp_path: Path
    ) -> None:
        """No raster of the example is named both ways, so the order the two kinds come in is
        askable only here: per component, its own default ahead of its own definitions', which is
        the order `ddd.lsp.navigation.index` records them in."""
        body = get(opened(tmp_path, MEASURED_TWICE), "/api/raster", name="10ms").body
        assert [(u["kind"], u["name"], u["pointer"]) for u in body["uses"]] == [
            ("component", "A", "component.raster"),
            ("variable", "X", "component.interface[0].definition.raster"),
        ]

    def test_a_raster_stating_no_cycle_answers_an_empty_one(self, tmp_path: Path) -> None:
        """`cycle` is `str | None` in the model and every shipped raster states one, so the empty
        answer needs a tree of its own. An event that is not cyclic is a real kind of raster rather
        than an omission, which is why the panel draws the field empty instead of the endpoint
        refusing to answer."""
        body = get(opened(tmp_path, NO_CYCLE), "/api/raster", name="20ms").body
        assert (body["event"], body["cycle"], body["description"]) == ("2", "", "")

    def test_a_duplicate_raster_finding_routes_back_to_the_raster(self, tmp_path: Path) -> None:
        """`FindingRoute.kind` has a `"raster"` member, and `_finding` builds that model for every
        finding of every request: without the member, this panel would raise a
        `pydantic.ValidationError` before a test could reach the assertion. Every other test of this
        class asks about a raster carrying no raster-routed finding, which is why only this one
        would catch the member left out.

        The panel is the *first* entry's, the one the index registers, and lists both copies, since
        `duplicate-raster` is filed at the repeat and again at the entry it repeats: the repeat's,
        at an entry no place the index records is, by its note naming the first, and the other at
        the first's own pointer."""
        body = get(opened(tmp_path, DECLARED_TWICE), "/api/raster", name="10ms").body
        assert body["pointer"] == "rasters[0]"
        assert [(f["check"], f["pointer"], f["route"]) for f in body["findings"]] == [
            ("duplicate-raster", "rasters[1]", {"kind": "raster", "name": "10ms"}),
            ("duplicate-raster", "rasters[0]", {"kind": "raster", "name": "10ms"}),
        ]

    def test_an_unknown_raster_leads_to_the_name_the_definition_names(self, tmp_path: Path) -> None:
        """The route the page turns into a pre-filled add form: the name is in no index, so the
        panel would answer 404 and the route carries it anyway."""
        routes = {f["check"]: f["route"] for f in every_finding(opened(tmp_path, MEASURED_NOWHERE))}
        assert routes["unknown-raster"] == {"kind": "raster", "name": "50ms"}

    def test_a_consumers_stray_raster_key_is_neither_counted_nor_listed_on_the_raster(
        self, tmp_path: Path
    ) -> None:
        """The raster's copy of the same rule end to end, and a case of its own, not one inherited
        from the sections pair: `consumer-raster` is filed at
        `component.interface[i].definition.raster`, which is a shape naming the raster, so that,
        counted at every shape naming it, `10ms`'s row would read `findings: 1` for a finding
        whose route leaves the panel - and the panel would list it.

        The finding is not lost, only attributed: the project still reports it, at the declaration
        that states the key, where the fix is. The `uses` count stays at two - the consumer's key
        really does name the raster, which is exactly what `consumer-raster` complains about."""
        api = opened(tmp_path, CONSUMER_MEASURES)
        row = {e["name"]: e for e in get(api, "/api/shared").body["entries"]}["10ms"]
        assert (row["uses"], row["findings"]) == (2, 0)
        assert get(api, "/api/raster", name="10ms").body["findings"] == []
        assert {f["check"]: f["route"] for f in every_finding(api)}["consumer-raster"] == {
            "kind": "variable",
            "name": "X",
        }

    def test_a_raster_on_a_calibration_object_is_not_counted_on_the_raster_either(
        self, tmp_path: Path
    ) -> None:
        """The second of the two checks at that pointer that are not the raster's. `raster-kind`
        says a calibration object states a raster and no daq list carries one: the entry is
        innocent, and both ways to settle it are edits to the declaration."""
        api = opened(tmp_path, CALIBRATION_MEASURED)
        row = {e["name"]: e for e in get(api, "/api/shared").body["entries"]}["10ms"]
        assert (row["uses"], row["findings"]) == (1, 0)
        assert get(api, "/api/raster", name="10ms").body["findings"] == []
        assert {f["check"]: f["route"] for f in every_finding(api)}["raster-kind"] == {
            "kind": "variable",
            "name": "Gain",
        }

    @pytest.mark.parametrize("query", [{}, {"name": ""}])
    def test_a_raster_is_asked_for_by_name(self, tmp_path: Path, query: dict[str, str]) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/raster", **query)
        assert (reply.status, reply.body["error"]) == (400, "bad-request")
        assert reply.body["message"] == "raster takes ?name="

    def test_a_raster_the_project_does_not_declare_is_not_found(self, tmp_path: Path) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/raster", name="50ms")
        assert (reply.status, reply.body["error"]) == (404, "not-found")
        assert reply.body["message"] == "'50ms' is not declared in the open project"

    def test_a_name_only_a_rasters_file_that_did_not_load_declares_is_not_said_to_be_gone(
        self, tmp_path: Path
    ) -> None:
        reply = get(opened(tmp_path, UNREADABLE_RASTERS), "/api/raster", name="50ms")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "'50ms' is not declared in any file that loaded, and r.ddd.json did not load"
        )

    def test_a_project_the_analysis_could_not_read_cannot_answer_a_raster(
        self, tmp_path: Path
    ) -> None:
        reply = get(unloaded(tmp_path), "/api/raster", name="10ms")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_a_raster_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/raster", name="10ms")
        assert (reply.status, reply.body["error"]) == (409, "no-project")

    def test_setting_a_cycle_is_previewed_then_written(self, tmp_path: Path) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        before = contents(root)
        preview = get(
            api, "/api/raster-plan", action="set", name="10ms", key="cycle", raw='"20ms"'
        ).body
        assert contents(root) == before
        assert [Path(c["file"]).name for c in preview["changes"]] == ["rasters.ddd.json"]
        assert applied(api, preview, "the cycle of 10ms").status == 200
        assert '"cycle": "20ms"' in (root / "rasters.ddd.json").read_text(encoding="utf-8")
        assert get(api, "/api/raster", name="10ms").body["cycle"] == "20ms"

    def test_renaming_rewrites_the_entry_and_every_shape_naming_it(self, tmp_path: Path) -> None:
        """Both shapes in one rename, which is what `rename_sites` reaches for a raster: the
        entry's own name in the rasters file, and the pump's default in the component.

        Asserted key by key rather than by `'10ms' not in the file`, which is how the sections pair
        asserts its own rename and which cannot be asked here: a raster is the one vocabulary whose
        name and one of its values are spelled alike - `10ms` names the entry *and* states its
        cycle - so the entry that has been correctly renamed still holds the string. That the cycle
        is left alone is worth its own line: a rename reaching it would silently change how often
        the signal is sampled."""
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        preview = get(api, "/api/raster-plan", action="rename", name="10ms", to="20ms").body
        assert [Path(c["file"]).name for c in preview["changes"]] == [
            "pump.ddd.json",
            "rasters.ddd.json",
        ]
        assert applied(api, preview, "the rename of '10ms' to '20ms'").status == 200
        declared = json.loads((root / "rasters.ddd.json").read_text(encoding="utf-8"))
        assert declared["rasters"][1] == {
            "raster": "20ms",
            "event": 1,
            "cycle": "10ms",
            "description": "control task",
        }
        pump = json.loads((root / "pump.ddd.json").read_text(encoding="utf-8"))
        assert pump["component"]["raster"] == "20ms"
        assert get(api, "/api/raster", name="20ms").status == 200
        assert get(api, "/api/raster", name="10ms").status == 404

    def test_declaring_one_takes_a_json_text_per_key_the_model_gives_no_default(
        self, tmp_path: Path
    ) -> None:
        """`event` alone, where a section's `add` takes two: a raster the file states no `event`
        for is one that does not load, and `cycle` - which a raster may honestly state none of -
        is not the request's to supply. The entry written states no `cycle` at all rather than an
        explicit `null`, which is `_entry_text` skipping a key `raws` leaves out."""
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        preview = get(api, "/api/raster-plan", action="add", name="50ms", event="3").body
        assert [Path(c["file"]).name for c in preview["changes"]] == ["rasters.ddd.json"]
        assert applied(api, preview, "50ms declared").status == 200
        declared = json.loads((root / "rasters.ddd.json").read_text(encoding="utf-8"))
        assert declared["rasters"][-1] == {"raster": "50ms", "event": 3, "description": ""}
        assert get(api, "/api/raster", name="50ms").status == 200

    def test_adding_when_the_project_has_no_rasters_file_creates_one(
        self, api: Api, root: Path
    ) -> None:
        """`RASTERS.filename` and `RASTERS.containers[0]` both, in the bytes of a file nothing else
        in this suite ever sees written: the name beside the description and the key its one entry
        is wrapped in."""
        before = contents(root)
        preview = get(api, "/api/raster-plan", action="add", name="10ms", event="1").body
        assert contents(root) == before
        described, created = preview["changes"]
        assert (Path(described["file"]).name, Path(created["file"]).name) == (
            "p.ddd.json",
            "rasters.ddd.json",
        )
        assert (described["fingerprint"], created["fingerprint"]) == (
            fingerprint(before["p.ddd.json"]),
            None,
        )
        assert applied(api, preview, "10ms declared").status == 200
        assert created["hunks"] == [
            {
                "line": 1,
                "before": [],
                "after": [
                    "{",
                    '  "rasters": [',
                    '    { "raster": "10ms", "event": 1, "description": "" }',
                    "  ]",
                    "}",
                ],
            }
        ]
        assert '"rasters.ddd.json"' in (root / "p.ddd.json").read_text(encoding="utf-8")

    def test_removing_a_raster_nothing_names_takes_its_entry_out(self, tmp_path: Path) -> None:
        """`100ms` is the example's own unused entry, so this needs no tree of its own where the
        sections pair needed UNUSED_SECTION: both of that example's sections are placed in."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        preview = get(api, "/api/raster-plan", action="remove", name="100ms").body
        assert applied(api, preview, "100ms removed").status == 200
        assert get(api, "/api/raster", name="100ms").status == 404
        assert get(api, "/api/raster", name="10ms").status == 200

    @pytest.mark.parametrize(
        ("query", "says"),
        [
            (
                {"action": "rename", "name": "10ms", "to": "not a raster name!"},
                "'not a raster name!' is not a usable raster name",
            ),
            (
                {"action": "rename", "name": "10ms", "to": "100ms"},
                "'100ms' is already a raster this project declares",
            ),
            (
                {"action": "add", "name": "100ms", "event": "9"},
                "'100ms' is already a raster this project declares",
            ),
            (
                {"action": "set", "name": "10ms", "key": "event", "raw": "4.0"},
                "4.0 is not an event a raster may state, so '10ms' cannot take it in "
                "rasters.ddd.json: a channel number xcp addresses - 0 to 65535 - written "
                "without a decimal point",
            ),
            (
                {"action": "add", "name": "50ms", "event": "1e3"},
                "1e3 is not an event a raster may state, so '50ms' cannot take it in "
                "rasters.ddd.json: a channel number xcp addresses - 0 to 65535 - written "
                "without a decimal point",
            ),
            (
                {"action": "set", "name": "10ms", "key": "cycle", "raw": '"potato"'},
                "\"potato\" is not a cycle a raster may state, so '10ms' cannot take it in "
                "rasters.ddd.json: a count of 1 to 255 times a decade from 1ns to 1s, written "
                "as one string - '1500us', '10ms'. A raster that is not cyclic states no cycle "
                "at all: the key is left out of its entry, which no value set here can do",
            ),
            (
                {"action": "set", "name": "10ms", "key": "cycle", "raw": '""'},
                "\"\" is not a cycle a raster may state, so '10ms' cannot take it in "
                "rasters.ddd.json: a count of 1 to 255 times a decade from 1ns to 1s, written "
                "as one string - '1500us', '10ms'. A raster that is not cyclic states no cycle "
                "at all: the key is left out of its entry, which no value set here can do",
            ),
            (
                {"action": "set", "name": "10ms", "key": "event", "raw": "0"},
                "event 0 is already claimed by raster '1ms'",
            ),
            (
                {"action": "add", "name": "50ms", "event": "1"},
                "event 1 is already claimed by raster '10ms'",
            ),
            (
                {"action": "set", "name": "10ms", "key": "event"},
                "a raster states an event, so '10ms' cannot be left without one in "
                "rasters.ddd.json",
            ),
            (
                {"action": "set", "name": "10ms", "key": "unit", "raw": '"rpm"'},
                "a raster has no 'unit' to set in rasters.ddd.json: it states cycle, "
                "description and event",
            ),
            (
                {"action": "remove", "name": "10ms"},
                "'10ms' has 1 use, the first in pump.ddd.json; nothing may name it before it goes",
            ),
        ],
    )
    def test_a_change_the_project_refuses_says_why_in_the_format_s_own_words(
        self, tmp_path: Path, query: dict[str, str], says: str
    ) -> None:
        """Every refusal a raster has, each asserted whole rather than by a substring: a tail
        reworded in `RASTERS.judge` or a clause dropped from `shared_plans` fails here.

        The rows of `cycle` and of `event` are those a substring would let through. `cycle`'s tail
        names the period rule and not the annotation: `"potato"` *is* a json string, so a tail of
        `"a json string, or nothing"` would make the one sentence a reader with a mistyped period
        ever sees refute itself. `event`'s names both halves of what its field refuses, a channel
        number xcp addresses and a number written without a decimal point. Every sentence here is
        what the source renders, rather than copied from the sections pair beside it.

        The `cycle` pair is two rows for one tail: `"potato"` is what the panel sends for a
        mistyped period, and `""` what it sends for an emptied Cycle field (`rasterRaw`), the
        likelier keystroke. Both are asked because the tail has to hold for each: a tail ending
        `or nothing` would answer the reader who cleared the field by naming the state just
        refused. The key is taken out for a `raw` of `None` alone, which this field has no way to
        send, so the tail says what a raster that is not cyclic is, its entry with the key left
        out, and that no value set here reaches one.

        The two `already claimed` rows are the raster's own refusal, which neither of the other
        vocabularies has: a value, not a name, that is the project's alone. Both verbs that write
        one are asked, since asking in only one would refuse a collision on edit and write it on
        create.

        Nothing is written either: a refusal that had already touched a file would be the one
        outcome none of these codes can describe."""
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        before = contents(root)
        reply = get(api, "/api/raster-plan", **query)
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == says
        assert contents(root) == before

    def test_removing_the_only_raster_a_file_declares_leaves_it_declaring_nothing(
        self, tmp_path: Path
    ) -> None:
        """The constants case at the third vocabulary: applied, and the file left behind loads."""
        api = opened(tmp_path, SOLE_RASTER_IN_A_FILE)
        preview = get(api, "/api/raster-plan", action="remove", name="10ms").body
        assert applied(api, preview, "10ms removed").status == 200
        written = json.loads((tmp_path / "r.ddd.json").read_text(encoding="utf-8"))
        assert written == {"rasters": []}
        assert [(f["check"], f["severity"], f["pointer"]) for f in every_finding(api)] == [
            ("empty-vocabulary", "info", "rasters")
        ]
        assert get(api, "/api/raster", name="10ms").status == 404

    def test_a_raster_no_file_declares_cannot_be_changed(self, tmp_path: Path) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/raster-plan", action="set", name="50ms", key="cycle", raw='"50ms"')
        assert (reply.status, reply.body["error"]) == (404, "not-found")
        assert reply.body["message"] == ("no file of this project declares a raster called '50ms'")

    def test_an_add_while_the_rasters_file_did_not_load_is_unreadable(self, tmp_path: Path) -> None:
        reply = get(
            opened(tmp_path, UNREADABLE_RASTERS),
            "/api/raster-plan",
            action="add",
            name="60ms",
            event="4",
        )
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "r.ddd.json did not load, so what it declares is unknown and '60ms' cannot be "
            "added to it"
        )

    @pytest.mark.parametrize(
        ("query", "said"),
        [
            (
                {"action": "set", "name": "10ms", "key": "cycle", "raw": "not json"},
                "'not json' is not one json value: Expecting value: line 1 column 1 (char 0)",
            ),
            (
                {"action": "add", "name": "50ms", "event": "3 4"},
                "'3 4' is not one json value: Extra data: line 1 column 3 (char 2)",
            ),
        ],
    )
    def test_a_value_that_is_not_json_is_bad_before_any_refusal_about_the_project(
        self, tmp_path: Path, query: dict[str, str], said: str
    ) -> None:
        """The whole sentence, as the section pair's own
        ``test_two_values_that_are_not_json_are_refused_in_a_fixed_order`` asserts it: the
        clause ``parse_raw`` writes, and after it python's json decoder's own words."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/raster-plan", **query)
        assert reply == Reply(400, {"error": "bad-request", "message": said})

    @pytest.mark.parametrize(
        ("query", "sentence"),
        [
            ({}, "raster-plan takes ?action= one of set, rename, add, remove"),
            (
                {"action": "dance", "name": "10ms"},
                "raster-plan takes ?action= one of set, rename, add, remove",
            ),
            ({"action": "set", "name": "10ms"}, "set takes ?name= and ?key="),
            (
                {"action": "set", "name": "", "key": "cycle", "raw": '"20ms"'},
                "set takes ?name= and ?key=",
            ),
            ({"action": "rename", "name": "10ms"}, "rename takes ?name= and ?to="),
            ({"action": "add", "name": "50ms"}, "add takes ?name= and ?event="),
            ({"action": "remove"}, "remove takes ?name="),
        ],
    )
    def test_a_missing_or_unknown_parameter_is_a_bad_request(
        self, tmp_path: Path, query: dict[str, str], sentence: str
    ) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/raster-plan", **query)
        assert reply == Reply(400, {"error": "bad-request", "message": sentence})

    def test_the_actions_a_raster_plan_offers_are_named_in_its_refusal(
        self, tmp_path: Path
    ) -> None:
        """The noun comes off the descriptor, so a route wired to the wrong vocabulary would say
        `section-plan` here - which no status code would show."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        reply = get(api, "/api/raster-plan", action="dance")
        assert reply.body["message"] == "raster-plan takes ?action= one of set, rename, add, remove"

    def test_an_add_names_a_parameter_for_each_key_the_raster_model_requires(self) -> None:
        """The same relation `AddSection` is asserted by, at the vocabulary whose required set
        has one member rather than two: a key added to the model's required set without a part
        in `AddRaster` would raise `KeyError` inside the route - a 500 where a reader should meet
        a form."""
        assert [*AddRaster.model_fields] == ["action", "name", *_required_keys(RASTERS)]
        assert [*AddRaster.model_fields] == ["action", "name", "event"]

    def test_a_project_the_analysis_could_not_read_plans_no_raster_change(
        self, tmp_path: Path
    ) -> None:
        reply = get(unloaded(tmp_path), "/api/raster-plan", action="remove", name="10ms")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "p.ddd.json did not load, so no raster of the project can be changed"
        )

    def test_a_raster_preview_the_engine_refuses_is_a_refusal_the_page_can_act_on(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")

        def refuse(*_: object) -> None:
            raise EditError(UNVERIFIED, "does not read back")

        monkeypatch.setattr("ddd.gui.api.previewed", refuse)
        reply = get(api, "/api/raster-plan", action="set", name="10ms", key="cycle", raw='"20ms"')
        assert (reply.status, reply.body["error"]) == (409, "unverified")

    def test_raster_plan_needs_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/raster-plan", action="remove", name="10ms")
        assert (reply.status, reply.body["error"]) == (409, "no-project")


class TestAnEntryMovedSinceTheAnalysis:
    """An entry's panel, and a tab's rows, asked after its file changed and before the analysis
    reading it again.

    The index recorded each entry where its file's list held it, and an entry above it taken out -
    or put back by an undo, which asks every open panel again at once - leaves another entry, or
    none, at that place. Each panel's route first checks that the entry there still names the one
    asked for, as :func:`ddd.variables.declarations_of` checks a variable's declaration, and where
    it does not, answers what it answers for an entry no unchanged file declares: never a
    neighbour's fields under this entry's name. Over copies of examples/vocabulary and, for types,
    examples/structures, on a session never started, so a file written after the analysis stays
    unread by it.

    A tab lists every entry the index recorded - the one taken out too, until the analysis lands -
    with the uses and the findings the analysis counted, and reads what each entry says of itself
    where the index recorded it. A row whose place no longer names its entry keeps its name and
    shows none of its file's fields, empty, until the analysis lands. The Shared files and the
    Units tabs are asked around the page's own Remove, over a gated session, so between the edit
    and its analysis; no edit takes a type out, so the Types tab's file is saved from outside, and
    the tab asked before the poll notices.
    """

    @staticmethod
    def opened(root: Path, project_file: str) -> Api:
        session = Session(root)
        session.open(root / project_file)
        return Api(session, root / project_file)

    @staticmethod
    def listed(root: Path, file: str, key: str, entries: list[Any]) -> None:
        """``file`` of the copy, its list under ``key`` replaced by ``entries``."""
        path = root / file
        data = json.loads(path.read_text(encoding="utf-8"))
        data[key] = entries
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    @staticmethod
    def refused(name: str, file: str) -> dict[str, str]:
        return {
            "error": "unreadable",
            "message": (
                f"'{name}' is not declared in any file that has not changed since, "
                f"and {file} changed since it was read"
            ),
        }

    def test_a_constant(self, tmp_path: Path) -> None:
        root = copied_example(tmp_path, "vocabulary")
        trend = json.loads((root / "constants.ddd.json").read_text(encoding="utf-8"))["constants"]
        kept = {"name": "KEPT", "value": 2, "description": "stays where it is"}
        spare = {"name": "SPARE", "value": 3, "description": "taken out after the analysis"}
        last = {"name": "LAST", "value": 4, "description": "comes up into the place above"}
        self.listed(root, "constants.ddd.json", "constants", [kept, spare, *trend, last])
        api = self.opened(root, "project.ddd.json")
        assert get(api, "/api/constant", name="TREND_SAMPLES").body["value"] == "16"
        self.listed(root, "constants.ddd.json", "constants", [kept, *trend, last])
        # Where the index recorded TREND_SAMPLES, the file now holds LAST.
        reply = get(api, "/api/constant", name="TREND_SAMPLES")
        assert (reply.status, reply.body) == (
            409,
            self.refused("TREND_SAMPLES", "constants.ddd.json"),
        )
        still = get(api, "/api/constant", name="KEPT")
        assert (still.status, still.body["value"], still.body["description"]) == (
            200,
            "2",
            "stays where it is",
        )

    def test_a_section(self, tmp_path: Path) -> None:
        root = copied_example(tmp_path, "vocabulary")
        fast, calib = json.loads((root / "sections.ddd.json").read_text(encoding="utf-8"))[
            "sections"
        ]
        spare = {"section": ".spare", "access": "read-write", "alignment": 8}
        last = {"section": ".last", "access": "read-only", "alignment": 2}
        self.listed(root, "sections.ddd.json", "sections", [fast, spare, calib, last])
        api = self.opened(root, "project.ddd.json")
        assert get(api, "/api/section", name=".calib").body["access"] == "read-only"
        self.listed(root, "sections.ddd.json", "sections", [fast, calib, last])
        reply = get(api, "/api/section", name=".calib")
        assert (reply.status, reply.body) == (409, self.refused(".calib", "sections.ddd.json"))
        still = get(api, "/api/section", name=".fast_ram")
        assert (still.status, still.body["access"], still.body["alignment"]) == (
            200,
            "read-write",
            "4",
        )

    def test_a_raster(self, tmp_path: Path) -> None:
        root = copied_example(tmp_path, "vocabulary")
        shipped = json.loads((root / "rasters.ddd.json").read_text(encoding="utf-8"))["rasters"]
        fast, control, diagnostic = shipped
        last = {"raster": "1000ms", "event": 3, "cycle": "1000ms"}
        self.listed(root, "rasters.ddd.json", "rasters", [fast, control, diagnostic, last])
        api = self.opened(root, "project.ddd.json")
        assert get(api, "/api/raster", name="100ms").body["event"] == "2"
        self.listed(root, "rasters.ddd.json", "rasters", [fast, diagnostic, last])
        reply = get(api, "/api/raster", name="100ms")
        assert (reply.status, reply.body) == (409, self.refused("100ms", "rasters.ddd.json"))
        still = get(api, "/api/raster", name="1ms")
        assert (still.status, still.body["event"], still.body["description"]) == (
            200,
            "0",
            "fast control task",
        )

    def test_a_unit(self, tmp_path: Path) -> None:
        # Every shape the place can hold: the same spelling, the same entry, another spelling,
        # another entry, and nothing - past the list's new end.
        root = copied_example(tmp_path, "vocabulary")
        rpm = {"unit": "rpm", "description": "rotational speed, revolutions per minute"}
        hpa = {"unit": "hPa", "description": "taken out after the analysis"}
        degc = {"unit": "degC", "description": "temperature"}
        self.listed(root, "units.ddd.json", "units", ["Nm", rpm, hpa, "kPa", "bar", degc])
        api = self.opened(root, "project.ddd.json")
        assert get(api, "/api/unit", name="degC").body["description"] == "temperature"
        self.listed(root, "units.ddd.json", "units", ["Nm", rpm, "kPa", "bar", degc])
        for moved in ("kPa", "bar", "degC"):
            reply = get(api, "/api/unit", name=moved)
            assert (reply.status, reply.body) == (409, self.refused(moved, "units.ddd.json"))
        spelled = get(api, "/api/unit", name="Nm")
        assert (spelled.status, spelled.body["description"]) == (200, None)
        described = get(api, "/api/unit", name="rpm")
        assert (described.status, described.body["description"]) == (
            200,
            "rotational speed, revolutions per minute",
        )
        # The Units tab reads each description the same way: a moved entry's is none of its
        # neighbour's - bar's place now holds degC's entry, and its description.
        rows = {row["unit"]: row["description"] for row in get(api, "/api/units").body["units"]}
        assert (rows["rpm"], rows["bar"], rows["degC"]) == (
            "rotational speed, revolutions per minute",
            None,
            None,
        )

    def test_a_type(self, tmp_path: Path) -> None:
        root = copied_example(tmp_path, "structures")
        types = json.loads((root / "types.ddd.json").read_text(encoding="utf-8"))["types"]
        api = self.opened(root, "project.ddd.json")
        assert get(api, "/api/type", name="Sample_t").body["kind"] == "struct"
        # DriverStatus_t taken out: where the index recorded Sample_t, the file now holds Status_t.
        self.listed(root, "types.ddd.json", "types", [types[0], *types[2:]])
        reply = get(api, "/api/type", name="Sample_t")
        assert (reply.status, reply.body) == (409, self.refused("Sample_t", "types.ddd.json"))
        still = get(api, "/api/type", name="Temperature_t")
        assert (still.status, still.body["kind"], still.body["description"]) == (
            200,
            "scalar",
            "A temperature as every component of this project agrees to see it",
        )

    @staticmethod
    def removing(api: Api, plan: str, **asked: str) -> dict[str, Any]:
        """The edit the page posts for a Remove ``plan`` previews: each change without its hunks,
        as :func:`applied` posts one."""
        preview = get(api, plan, action="remove", **asked)
        assert preview.status == 200, preview.body
        changes = [
            {key: change[key] for key in ("file", "fingerprint", "operations")}
            for change in preview.body["changes"]
        ]
        return {"changes": changes, "label": "the entry removed"}

    # Per vocabulary of the Shared files tab: its file and list, the list written before the
    # analysis - an entry that keeps its place, the one taken out after the analysis, and those
    # below it, each of which moves up a place - the entry taken out, and each row's States as
    # analysed, between the Remove and its analysis, and once the analysis has landed.
    SHARED_TAB: Final[dict[str, tuple[Any, ...]]] = {
        "constant": (
            "constants.ddd.json",
            "constants",
            lambda shipped: [
                {"name": "KEPT", "value": 2, "description": "stays where it is"},
                {"name": "SPARE", "value": 3, "description": "taken out after the analysis"},
                *shipped,
                {"name": "LAST", "value": 4, "description": "comes up into the place above"},
            ],
            "SPARE",
            {"KEPT": "2", "SPARE": "3", "TREND_SAMPLES": "16", "LAST": "4", "PRESSURE_CELLS": "8"},
            {"KEPT": "2", "SPARE": "", "TREND_SAMPLES": "", "LAST": "", "PRESSURE_CELLS": "8"},
            {"KEPT": "2", "TREND_SAMPLES": "16", "LAST": "4", "PRESSURE_CELLS": "8"},
        ),
        "section": (
            "sections.ddd.json",
            "sections",
            lambda shipped: [
                shipped[0],
                {"section": ".spare", "access": "read-write", "alignment": 8},
                *shipped[1:],
                {"section": ".last", "access": "read-only", "alignment": 2},
            ],
            ".spare",
            {
                ".fast_ram": "read-write, align 4",
                ".spare": "read-write, align 8",
                ".calib": "read-only, align 4",
                ".last": "read-only, align 2",
            },
            {".fast_ram": "read-write, align 4", ".spare": "", ".calib": "", ".last": ""},
            {
                ".fast_ram": "read-write, align 4",
                ".calib": "read-only, align 4",
                ".last": "read-only, align 2",
            },
        ),
        "raster": (
            "rasters.ddd.json",
            "rasters",
            lambda shipped: [
                shipped[0],
                {"raster": "1000ms", "event": 3, "cycle": "1000ms"},
                *shipped[1:],
            ],
            "1000ms",
            {
                "1ms": "event 0, 1ms",
                "1000ms": "event 3, 1000ms",
                "10ms": "event 1, 10ms",
                "100ms": "event 2, 100ms",
            },
            {"1ms": "event 0, 1ms", "1000ms": "", "10ms": "", "100ms": ""},
            {"1ms": "event 0, 1ms", "10ms": "event 1, 10ms", "100ms": "event 2, 100ms"},
        ),
    }

    @pytest.mark.parametrize("kind", list(SHARED_TAB))
    def test_the_shared_files_tab(
        self, gated: Callable[[Path], Api], tmp_path: Path, kind: str
    ) -> None:
        file, key, written, removed, analysed, between, landed_rows = self.SHARED_TAB[kind]
        root = copied_example(tmp_path, "vocabulary")
        shipped = json.loads((root / file).read_text(encoding="utf-8"))[key]
        self.listed(root, file, key, written(shipped))
        api = gated(root / "project.ddd.json")

        def rows() -> tuple[int, dict[str, dict[str, Any]]]:
            body = get(api, "/api/shared").body
            return body["revision"], {e["name"]: e for e in body["entries"] if e["kind"] == kind}

        def states(asked: tuple[int, dict[str, dict[str, Any]]]) -> tuple[int, dict[str, str]]:
            return asked[0], {name: row["states"] for name, row in asked[1].items()}

        # Asked before the Remove, so that what it is asked after is made anew - kept by the edits
        # the session has written - rather than this answer kept.
        assert states(rows()) == (1, analysed)
        left_waiting(api, self.removing(api, f"/api/{kind}-plan", name=removed))
        between_rows = rows()
        assert states(between_rows) == (1, between)
        # The entry taken out is still the index's, until the analysis lands: listed, its place
        # holding the entry that was below it, with the uses and the findings it was analysed with.
        assert between_rows[1][removed] == {
            "kind": kind,
            "name": removed,
            "states": "",
            "uses": 0,
            "findings": 0,
        }
        api.session.gate.set()
        landed(api.session)
        assert states(rows()) == (2, landed_rows)

    def test_the_types_tab(self, tmp_path: Path) -> None:
        root = copied_example(tmp_path, "structures")
        types = json.loads((root / "types.ddd.json").read_text(encoding="utf-8"))["types"]
        api = self.opened(root, "project.ddd.json")
        # DriverStatus_t taken out from outside: its place and each one below it hold the type
        # that was below, and the last one holds nothing.
        self.listed(root, "types.ddd.json", "types", [types[0], *types[2:]])
        body = get(api, "/api/types").body
        said = {row["name"]: (row["kind"], row["description"]) for row in body["types"]}
        assert (body["revision"], said) == (
            1,
            {
                "Temperature_t": ("scalar", types[0]["description"]),
                **{entry["name"]: ("", "") for entry in types[1:]},
            },
        )
        removed = next(row for row in body["types"] if row["name"] == "DriverStatus_t")
        assert removed == {
            "name": "DriverStatus_t",
            "kind": "",
            "description": "",
            "uses": 1,
            "findings": 0,
        }
        assert api.session.poll()
        after = get(api, "/api/types").body
        assert (
            after["revision"],
            {row["name"]: (row["kind"], row["description"]) for row in after["types"]},
        ) == (
            2,
            {
                entry["name"]: (entry["type"], entry["description"])
                for entry in [types[0], *types[2:]]
            },
        )

    def test_the_units_tab(self, gated: Callable[[Path], Api], tmp_path: Path) -> None:
        root = copied_example(tmp_path, "vocabulary")
        rpm = {"unit": "rpm", "description": "rotational speed, revolutions per minute"}
        hpa = {"unit": "hPa", "description": "taken out after the analysis"}
        degc = {"unit": "degC", "description": "temperature"}
        self.listed(root, "units.ddd.json", "units", ["Nm", rpm, hpa, "kPa", "bar", degc])
        api = gated(root / "project.ddd.json")

        def rows() -> tuple[int, dict[str, dict[str, Any]]]:
            body = get(api, "/api/units").body
            return body["revision"], {row["unit"]: row for row in body["units"]}

        def described(asked: tuple[int, dict[str, dict[str, Any]]]) -> tuple[int, dict[str, Any]]:
            return asked[0], {unit: row["description"] for unit, row in asked[1].items()}

        listed = {
            "Nm": None,
            "rpm": rpm["description"],
            "kPa": None,
            "bar": None,
            "degC": "temperature",
        }
        assert described(rows()) == (1, {**listed, "hPa": hpa["description"]})
        left_waiting(api, self.removing(api, "/api/unit-plan", unit="hPa"))
        # hPa's place now holds "kPa", kPa's "bar", bar's degC's entry, and degC's nothing.
        between = rows()
        assert described(between) == (1, {**listed, "hPa": None, "degC": None})
        assert between[1]["hPa"] == {
            "unit": "hPa",
            "description": None,
            "files": [posix(root, "units.ddd.json")],
            "variables": 0,
            "types": 0,
            "members": 0,
            "findings": 0,
        }
        api.session.gate.set()
        landed(api.session)
        assert described(rows()) == (2, listed)


class TestAPlanWhosePlaceMovedSinceTheAnalysis:
    """Every plan pointing into a file by the index, asked after that file was saved with an
    entry or a declaration put in at its top and before an analysis reads it again: refused
    ``stale``, naming the file, rather than made at the place the index recorded - which holds
    what was put in - and answered with that one's lines.

    Each plan asks of every place it points at the question its panel's route asks of the entry
    (``TestAnEntryMovedSinceTheAnalysis``). On a session never started, so a file written after
    the analysis stays unread by it, and each plan is asked once before the save, so that the
    refusal is the save's.
    """

    FILES: Final[dict[str, Any]] = {
        "units.ddd.json": {"units": ["Nm", {"unit": "rpm", "description": "speed"}, "spare"]},
        "types.ddd.json": types(scalar_type("Speed_t", unit="rpm")),
        "constants.ddd.json": {
            "constants": [{"name": "CELLS", "value": 3}, {"name": "SPARE", "value": 2}]
        },
        "a.ddd.json": component(
            "A",
            declare("output", "Speed", unit="rpm"),
            declare(
                "output",
                "Table",
                kind="value_block",
                dimensions=["CELLS"],
                init=[1, 2, 3],
            ),
        ),
        "b.ddd.json": component("B"),
    }
    """A project with something for each plan to point at: a unit stated and listed, one listed
    alone, a type, a constant a shape names and one nothing names, an object with values, and a
    component to read one into."""

    MOVED: Final[dict[str, Any]] = {
        "units.ddd.json": {
            "units": ["kPa", "Nm", {"unit": "rpm", "description": "speed"}, "spare"]
        },
        "types.ddd.json": types(scalar_type("Above_t"), scalar_type("Speed_t", unit="rpm")),
        "constants.ddd.json": {
            "constants": [
                {"name": "ABOVE", "value": 1},
                {"name": "CELLS", "value": 3},
                {"name": "SPARE", "value": 2},
            ]
        },
        "a.ddd.json": component(
            "A",
            declare("output", "Above", unit="Nm"),
            *FILES["a.ddd.json"]["component"]["interface"],
        ),
    }
    """Each of those files saved with one more entry, or one more declaration, at its top."""

    @classmethod
    def written(cls, base: Path) -> Path:
        """:attr:`FILES` under ``base``, with a project description including each of them."""
        write_tree(base, {"p.ddd.json": project("P", *cls.FILES), **cls.FILES})
        return base

    @staticmethod
    def refused(file: str, consequence: str) -> Reply:
        return Reply(
            409,
            {
                "error": "stale",
                "message": (
                    f"{file} changed since the project was analysed, so {consequence} until the "
                    "project is analysed again"
                ),
            },
        )

    PLANS: Final = [
        (
            "/api/unit-plan",
            {"action": "rename", "unit": "rpm", "to": "rev/min"},
            "a.ddd.json",
            "renaming 'rpm' cannot be planned",
        ),
        (
            "/api/unit-plan",
            {"action": "describe", "unit": "rpm", "description": "revolutions"},
            "units.ddd.json",
            "the description of 'rpm' cannot be set",
        ),
        (
            "/api/unit-plan",
            {"action": "remove", "unit": "spare"},
            "units.ddd.json",
            "'spare' cannot be taken out of the vocabulary",
        ),
        (
            "/api/type-plan",
            {"action": "rename", "name": "Speed_t", "to": "Rate_t"},
            "types.ddd.json",
            "renaming 'Speed_t' cannot be planned",
        ),
        (
            "/api/type-plan",
            {"action": "set", "name": "Speed_t", "key": "unit", "raw": '"rev/min"'},
            "types.ddd.json",
            "'Speed_t' cannot be changed",
        ),
        (
            "/api/constant-plan",
            {"action": "set", "name": "SPARE", "key": "value", "raw": "4"},
            "constants.ddd.json",
            "'SPARE' cannot be changed",
        ),
        (
            "/api/constant-plan",
            {"action": "rename", "name": "SPARE", "to": "SPARE_CELLS"},
            "constants.ddd.json",
            "renaming 'SPARE' cannot be planned",
        ),
        (
            "/api/constant-plan",
            {"action": "remove", "name": "SPARE"},
            "constants.ddd.json",
            "'SPARE' cannot be removed",
        ),
        (
            "/api/value-plan",
            {"name": "Table", "at": "[1]", "raw": "5"},
            "a.ddd.json",
            "the values of 'Table' cannot be set",
        ),
        (
            "/api/cells-plan",
            {"name": "Table", "at": "[0],[1]", "raw": "4,5"},
            "a.ddd.json",
            "the values of 'Table' cannot be set",
        ),
        (
            "/api/values-plan",
            {"name": "Table", "raw": "4,5,6"},
            "a.ddd.json",
            "the values of 'Table' cannot be set",
        ),
        (
            "/api/declaration-plan",
            {"action": "read", "file": "b.ddd.json", "name": "Speed", "scope": "input"},
            "a.ddd.json",
            "'Speed' cannot be declared here",
        ),
        (
            "/api/description-plan",
            {"file": "a.ddd.json", "name": "Speed", "description": "rotational speed"},
            "a.ddd.json",
            "the description of 'Speed' cannot be set",
        ),
    ]
    """Each plan pointing into a file by the index - a unit's, a type's, a constant's, an
    object's values, a variable read into ``b.ddd.json`` and a declaration's description - with
    the file :attr:`MOVED` moves its place in, and what it then cannot do."""

    @pytest.mark.parametrize(("route", "query", "file", "consequence"), PLANS)
    def test_each_plan_is_refused_as_stale(
        self, tmp_path: Path, route: str, query: dict[str, str], file: str, consequence: str
    ) -> None:
        root = self.written(tmp_path)
        asked = {
            key: posix(root, value) if key == "file" else value for key, value in query.items()
        }
        session = Session(root)
        session.open(root / "p.ddd.json")
        api = Api(session, root / "p.ddd.json")
        planned = get(api, route, **asked)
        assert planned.status == 200, planned.body
        write_tree(root, {file: self.MOVED[file]})
        assert get(api, route, **asked) == self.refused(file, consequence)

    LISTS: Final = {
        "units.ddd.json": "units",
        "types.ddd.json": "types",
        "constants.ddd.json": "constants",
        "a.ddd.json": "component.interface",
    }
    """Where each file of :attr:`MOVED` keeps the list it has one more entry at the top of."""

    @classmethod
    def putting_in(cls, root: Path, file: str) -> dict[str, Any]:
        """An edit of the page's own putting in at the top of ``file`` the entry :attr:`MOVED`
        holds there, which moves every place below it."""
        container = cls.LISTS[file]
        entries: Any = cls.MOVED[file]
        for key in container.split("."):
            entries = entries[key]
        path = root / file
        return {
            "changes": [
                {
                    "file": path.as_posix(),
                    "fingerprint": fingerprint(path.read_bytes()),
                    "operations": [
                        {
                            "op": "insert",
                            "pointer": f"{container}[0]",
                            "raw": json.dumps(entries[0]),
                        }
                    ],
                }
            ],
            "label": f"an entry at the top of {file}",
        }

    @pytest.mark.parametrize(("route", "query", "file"), [plan[:3] for plan in PLANS])
    def test_each_plan_an_edit_moved_waits_for_that_edit_s_analysis(
        self,
        gated: Callable[[Path], Api],
        tmp_path: Path,
        route: str,
        query: dict[str, str],
        file: str,
    ) -> None:
        """The same entry put in by an edit of the page's own, whose analysis waits: refused
        ``analysing``, naming the file, as a plan writing a file that edit wrote is, and not
        ``stale``, which says the file was saved from elsewhere - the plan asked once that
        analysis lands is made where the place now is. A variable read into ``b.ddd.json`` writes
        that file alone and reads its producer's declaration in ``a.ddd.json``: what the plan
        reads is asked, not only what it writes."""
        root = self.written(tmp_path)
        asked = {
            key: posix(root, value) if key == "file" else value for key, value in query.items()
        }
        api = gated(root / "p.ddd.json")
        planned = get(api, route, **asked)
        assert planned.status == 200, planned.body
        left_waiting(api, self.putting_in(root, file))
        assert get(api, route, **asked) == waiting_for(file)

    @pytest.mark.parametrize(("route", "query", "file"), [plan[:3] for plan in PLANS])
    def test_each_plan_an_edit_moved_is_made_where_the_place_is_once_that_analysis_lands(
        self,
        gated: Callable[[Path], Api],
        tmp_path: Path,
        route: str,
        query: dict[str, str],
        file: str,
    ) -> None:
        """The plan an edit's waiting analysis refused is answered once it lands, against the
        revision it made: the same change, at the place the entry put in above it moved it to."""
        root = self.written(tmp_path)
        asked = {
            key: posix(root, value) if key == "file" else value for key, value in query.items()
        }
        api = gated(root / "p.ddd.json")
        before = get(api, route, **asked)
        assert before.status == 200, before.body
        left_waiting(api, self.putting_in(root, file))
        assert get(api, route, **asked) == waiting_for(file)
        api.session.gate.set()
        landed(api.session)
        after = get(api, route, **asked)
        assert after.status == 200, after.body
        assert after.body["revision"] == before.body["revision"] + 1
        # A plan that writes the file the entry went into has its hunks where the place moved to;
        # a variable read into another file writes that alone, and reads this one's declaration.
        if file in {Path(change["file"]).name for change in after.body["changes"]}:
            assert after.body["changes"] != before.body["changes"]

    def test_a_plan_a_save_moved_is_stale_while_an_edit_of_a_file_it_does_not_read_waits(
        self, gated: Callable[[Path], Api], tmp_path: Path
    ) -> None:
        """An edit waiting for its analysis says nothing of a file it did not write: a unit's
        description whose place a save from elsewhere moved is refused ``stale``, as with no edit
        waiting, while an edit of ``b.ddd.json``, which the plan never reads, waits."""
        root = self.written(tmp_path)
        asked = {"action": "describe", "unit": "rpm", "description": "revolutions"}
        api = gated(root / "p.ddd.json")
        assert get(api, "/api/unit-plan", **asked).status == 200
        left_waiting(api, touching(root / "b.ddd.json", "component.description"))
        write_tree(root, {"units.ddd.json": self.MOVED["units.ddd.json"]})
        assert get(api, "/api/unit-plan", **asked) == self.refused(
            "units.ddd.json", "the description of 'rpm' cannot be set"
        )

    def test_a_plan_a_save_moved_waits_while_an_edit_of_another_file_it_reads_waits(
        self, gated: Callable[[Path], Api], tmp_path: Path
    ) -> None:
        """The place moved by a save from elsewhere, while an edit of ``p.ddd.json`` - which a
        unit's plans read, to find the units files - waits for its analysis: refused
        ``analysing``, naming the description, whichever file the place is in. The plan asked
        once that analysis lands is judged against what it read."""
        root = self.written(tmp_path)
        asked = {"action": "describe", "unit": "rpm", "description": "revolutions"}
        api = gated(root / "p.ddd.json")
        assert get(api, "/api/unit-plan", **asked).status == 200
        left_waiting(api, touching(root / "p.ddd.json", "project.description"))
        write_tree(root, {"units.ddd.json": self.MOVED["units.ddd.json"]})
        assert get(api, "/api/unit-plan", **asked) == waiting_for("p.ddd.json")

    def test_a_plan_refused_for_what_it_asks_says_so_while_an_edit_of_a_file_it_read_waits(
        self, gated: Callable[[Path], Api], tmp_path: Path
    ) -> None:
        """Only a place that moved is the waiting edit's to explain: a rename onto the spelling
        the unit has already is refused in its own words, while an edit of ``units.ddd.json``,
        which the plan reads, waits for its analysis."""
        root = self.written(tmp_path)
        api = gated(root / "p.ddd.json")
        left_waiting(api, self.putting_in(root, "units.ddd.json"))
        reply = get(api, "/api/unit-plan", action="rename", unit="rpm", to="rpm")
        assert reply == Reply(
            409, {"error": "invalid", "message": "'rpm' is spelled that way already"}
        )

    def test_a_read_whose_producer_was_taken_out_is_refused_as_stale_too(
        self, tmp_path: Path
    ) -> None:
        """The producer's file saved with its declarations taken out rather than one put in above
        them: the place the index recorded holds no object any more, and the read is refused as
        stale all the same - the index the reader took the name from still names it, so the 404
        of a name the project does not declare would contradict the panel."""
        root = self.written(tmp_path)
        route = "/api/declaration-plan"
        asked = {
            "action": "read",
            "file": posix(root, "b.ddd.json"),
            "name": "Speed",
            "scope": "input",
        }
        session = Session(root)
        session.open(root / "p.ddd.json")
        api = Api(session, root / "p.ddd.json")
        planned = get(api, route, **asked)
        assert planned.status == 200, planned.body
        write_tree(root, {"a.ddd.json": component("A")})
        assert get(api, route, **asked) == self.refused(
            "a.ddd.json", "'Speed' cannot be declared here"
        )

    def test_a_save_landing_while_the_analysis_runs_is_refused_the_same_way(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A declaration put in at the top of a component once the analysis has read it, before
        the revision is published: the revision gives the file the fingerprint of the bytes the
        analysis read, and a value's plan, asked as the revision lands, is refused where it
        would have set the declaration put in."""
        root = self.written(tmp_path)
        component_file = root / "a.ddd.json"
        read = component_file.read_bytes()
        real = session_module.run_project

        def saving(project_file: Path, *, includes: Any = None) -> Any:
            answer = real(project_file, includes=includes)
            write_tree(root, {"a.ddd.json": self.MOVED["a.ddd.json"]})
            return answer

        monkeypatch.setattr(session_module, "run_project", saving)
        session = Session(root)
        session.open(root / "p.ddd.json")
        monkeypatch.undo()
        api = Api(session, root / "p.ddd.json")
        files = {Path(f["path"]).name: f for f in get(api, "/api/state").body["files"]}
        assert files["a.ddd.json"]["fingerprint"] == fingerprint(read)
        assert component_file.read_bytes() != read
        reply = get(api, "/api/value-plan", name="Table", at="[1]", raw="5")
        assert reply == self.refused("a.ddd.json", "the values of 'Table' cannot be set")


def while_half_saved(
    route: str, refusal: str | None, id: str, *, vocabulary: bool = True, **query: str
) -> Any:
    """One case of :meth:`TestAPlanWhileAFileDidNotLoad.test_each_plan_route`: ``route`` asked
    with ``query`` and answered ``refusal`` - the sentence after ``b.ddd.json did not load, so`` -
    or answered, for ``None``; over the project with a vocabulary, or without one."""
    return pytest.param(route, query, refusal, vocabulary, id=id)


class TestAPlanWhileAFileDidNotLoad:
    """Every plan route, asked while ``b.ddd.json`` was saved half way, as an editor saves a file
    being typed into: it no longer parses, so what it names is in no index.

    A plan that renames or takes out a name, or settles a key on every declaration of a variable,
    has to see every file that may name it: made over the files that loaded, it rewrites some and
    leaves the old spelling in the one it could not see, or takes out what that file still names,
    and the project fails ``ddd check`` once the file is repaired. Each such plan is refused
    ``unreadable``, naming the file, as a unit's rename is. A plan that writes only where
    it points - a key set, an entry or an object added, a variable read into a component - does
    not need what the file says, and is answered; so is a change of the project's own files,
    which the Files tab answers with what it could not judge.
    """

    FULL: Final = component(
        "B",
        declare("input", "Pace", typename="Speed_t"),
        declare("input", "Speed", unit="rpm"),
        declare("input", "Gone", unit="Nm"),
        declare("output", "Torque", unit="Nm"),
    )
    """What ``b.ddd.json`` says once it is saved whole: it names the type, the unit and the
    variables the other files declare, and produces the one ``a.ddd.json`` reads."""

    FILES: Final[dict[str, Any]] = {
        "units.ddd.json": {"units": ["Nm", {"unit": "rpm", "description": "speed"}, "spare"]},
        "types.ddd.json": types(scalar_type("Speed_t", unit="rpm")),
        "constants.ddd.json": {
            "constants": [{"name": "CELLS", "value": 3}, {"name": "SPARE", "value": 2}]
        },
        "sections.ddd.json": {
            "sections": [{"section": ".fast", "access": "read-write", "alignment": 4}]
        },
        "rasters.ddd.json": {"rasters": [{"raster": "10ms", "event": 1}]},
        "a.ddd.json": component(
            "A",
            declare("output", "Pace", typename="Speed_t"),
            declare("output", "Speed", unit="rpm"),
            declare("output", "Table", kind="value_block", dimensions=["CELLS"], init=[1, 2, 3]),
            declare("output", "Gone", unit="Nm"),
            declare("input", "Torque", unit="Nm"),
        ),
        "c.ddd.json": component("C"),
        "d.ddd.json": component("D"),
    }
    """What each plan has something to point at in: a unit listed and stated, one listed alone, a
    type, a constant a shape names and one nothing names, a section, a raster, an object with
    values, a variable another file would read, one nothing that loaded produces, a component to
    read one into, and a file a reader might add."""

    AN_OUTPUT: Final = "declaring an output could not tell whether anything already produces it"
    A_LOCAL: Final = "declaring a local could not tell whether anything already declares it"
    NOTHING_IN_IT: Final = "what it declares is unknown and nothing can be declared in it"
    """What a declaration is refused with: ``NOTHING_IN_IT``, where the file it would be written
    into is the one that did not load, and ``AN_OUTPUT`` or ``A_LOCAL``, where it is written into
    a file that loaded and produces its name."""

    @classmethod
    def written(cls, base: Path, *, vocabulary: bool = True, whole: bool = False) -> Path:
        """:attr:`FILES` under ``base``, the units file left out where ``vocabulary`` is false,
        and ``b.ddd.json`` beside them, cut short - or saved whole, for ``whole`` - with a
        description including every file but ``d``."""
        files = {
            name: found
            for name, found in cls.FILES.items()
            if vocabulary or name != "units.ddd.json"
        }
        included = [name for name in files if name != "d.ddd.json"]
        saved = json.dumps(cls.FULL, indent=2)
        files["b.ddd.json"] = cls.FULL if whole else saved[:60]
        write_tree(base, {"p.ddd.json": project("P", *included, "b.ddd.json"), **files})
        return base

    @staticmethod
    def asked(root: Path, query: dict[str, str]) -> dict[str, str]:
        """``query`` with each ``ROOT`` in it - a file's absolute path - made this project's."""
        return {
            key: value.replace("ROOT", root.resolve().as_posix()) for key, value in query.items()
        }

    @pytest.mark.parametrize(
        ("route", "query", "refusal", "vocabulary"),
        [
            while_half_saved(
                "/api/unit-plan",
                "renaming 'rpm' could not reach every place it is stated",
                "a unit is renamed",
                action="rename",
                unit="rpm",
                to="Hz",
            ),
            while_half_saved(
                "/api/unit-plan",
                "taking out 'spare' could not tell whether anything still states it",
                "a unit is taken out",
                action="remove",
                unit="spare",
            ),
            while_half_saved("/api/unit-plan", None, "a unit is added", action="add", unit="Hz"),
            while_half_saved(
                "/api/unit-plan",
                None,
                "a unit is described",
                action="describe",
                unit="rpm",
                description="speed",
            ),
            while_half_saved(
                "/api/unit-plan",
                "adopting could not list every unit in use",
                "a vocabulary is adopted",
                vocabulary=False,
                action="adopt",
            ),
            while_half_saved(
                "/api/type-plan",
                "renaming 'Speed_t' could not reach every place that names it",
                "a type is renamed",
                action="rename",
                name="Speed_t",
                to="Rate_t",
            ),
            while_half_saved(
                "/api/type-plan",
                None,
                "a type has a key set",
                action="set",
                name="Speed_t",
                key="unit",
                raw='"Hz"',
            ),
            while_half_saved(
                "/api/constant-plan",
                "renaming 'CELLS' could not reach every place that names it",
                "a constant is renamed",
                action="rename",
                name="CELLS",
                to="SLOTS",
            ),
            while_half_saved(
                "/api/constant-plan",
                "taking out 'SPARE' could not tell whether anything still names it",
                "a constant is taken out",
                action="remove",
                name="SPARE",
            ),
            while_half_saved(
                "/api/constant-plan",
                None,
                "a constant has a key set",
                action="set",
                name="SPARE",
                key="value",
                raw="5",
            ),
            while_half_saved(
                "/api/constant-plan", None, "a constant is added", action="add", name="NEW", raw="1"
            ),
            while_half_saved(
                "/api/section-plan",
                "renaming '.fast' could not reach every place that names it",
                "a section is renamed",
                action="rename",
                name=".fast",
                to=".faster",
            ),
            while_half_saved(
                "/api/section-plan",
                "taking out '.fast' could not tell whether anything still names it",
                "a section is taken out",
                action="remove",
                name=".fast",
            ),
            while_half_saved(
                "/api/section-plan",
                None,
                "a section has a key set",
                action="set",
                name=".fast",
                key="alignment",
                raw="8",
            ),
            while_half_saved(
                "/api/section-plan",
                None,
                "a section is added",
                action="add",
                name=".new",
                access='"read-only"',
                alignment="4",
            ),
            while_half_saved(
                "/api/raster-plan",
                "renaming '10ms' could not reach every place that names it",
                "a raster is renamed",
                action="rename",
                name="10ms",
                to="20ms",
            ),
            while_half_saved(
                "/api/raster-plan",
                "taking out '10ms' could not tell whether anything still names it",
                "a raster is taken out",
                action="remove",
                name="10ms",
            ),
            while_half_saved(
                "/api/raster-plan",
                None,
                "a raster has a key set",
                action="set",
                name="10ms",
                key="event",
                raw="3",
            ),
            while_half_saved(
                "/api/raster-plan", None, "a raster is added", action="add", name="20ms", event="2"
            ),
            while_half_saved(
                "/api/settle",
                "settling the unit of 'Speed' could not reach every declaration of it",
                "a key is settled",
                name="Speed",
                key="unit",
                raw='"Hz"',
            ),
            while_half_saved(
                "/api/declaration-plan",
                "taking out 'Gone' could not tell whether anything still names it",
                "a declaration is taken out",
                action="remove",
                file="ROOT/a.ddd.json",
                name="Gone",
            ),
            while_half_saved(
                "/api/declaration-plan",
                None,
                "a variable is read into a component",
                action="read",
                file="ROOT/c.ddd.json",
                name="Speed",
                scope="input",
            ),
            while_half_saved(
                "/api/declaration-plan",
                AN_OUTPUT,
                "a variable only the file that did not load can produce is read as an output",
                action="read",
                file="ROOT/c.ddd.json",
                name="Torque",
                scope="output",
            ),
            while_half_saved(
                "/api/declaration-plan",
                None,
                "an object is declared as an input",
                action="declare",
                file="ROOT/c.ddd.json",
                scope="input",
                definition=json.dumps(declare("input", "Zed")["definition"]),
            ),
            while_half_saved(
                "/api/declaration-plan",
                AN_OUTPUT,
                "an object is declared as an output",
                action="declare",
                file="ROOT/c.ddd.json",
                scope="output",
                definition=json.dumps(declare("output", "Zed")["definition"]),
            ),
            while_half_saved(
                "/api/declaration-plan",
                A_LOCAL,
                "an object is declared as a local",
                action="declare",
                file="ROOT/c.ddd.json",
                scope="local",
                definition=json.dumps(declare("local", "Zed")["definition"]),
            ),
            while_half_saved(
                "/api/declaration-plan",
                NOTHING_IN_IT,
                "a variable is read into the file that did not load",
                action="read",
                file="ROOT/b.ddd.json",
                name="Speed",
                scope="input",
            ),
            while_half_saved(
                "/api/declaration-plan",
                NOTHING_IN_IT,
                "a variable is read as an output into the file that did not load",
                action="read",
                file="ROOT/b.ddd.json",
                name="Torque",
                scope="output",
            ),
            while_half_saved(
                "/api/declaration-plan",
                NOTHING_IN_IT,
                "an object is declared in the file that did not load",
                action="declare",
                file="ROOT/b.ddd.json",
                scope="input",
                definition=json.dumps(declare("input", "Zed")["definition"]),
            ),
            while_half_saved(
                "/api/value-plan",
                "no object's values can be read",
                "a value is set",
                name="Table",
                at="[1]",
                raw="5",
            ),
            while_half_saved(
                "/api/cells-plan",
                "no object's values can be read",
                "cells are set",
                name="Table",
                at="[0],[1]",
                raw="4,5",
            ),
            while_half_saved(
                "/api/values-plan",
                "no object's values can be read",
                "values are set",
                name="Table",
                raw="4,5,6",
            ),
            while_half_saved(
                "/api/files-plan",
                None,
                "a file is created",
                action="create",
                kind="constants",
                name="more",
            ),
            while_half_saved(
                "/api/files-plan", None, "a file is added", action="add", path="d.ddd.json"
            ),
            while_half_saved(
                "/api/files-plan",
                None,
                "a file is taken out",
                action="remove",
                path="ROOT/units.ddd.json",
            ),
            while_half_saved(
                "/api/files-plan",
                None,
                "the file that did not load is taken out",
                action="remove",
                path="ROOT/b.ddd.json",
            ),
        ],
    )
    def test_each_plan_route(
        self,
        tmp_path: Path,
        route: str,
        query: dict[str, str],
        refusal: str | None,
        vocabulary: bool,
    ) -> None:
        """A plan that has to see every file is refused ``unreadable``, naming ``b.ddd.json``
        and what could not be done without it; the rest are answered, the Files tab's included,
        and so is taking ``b.ddd.json`` itself out of the project, which is how a reader leaves a
        file they will not repair. Nothing is written either way: a plan only previews."""
        root = self.written(tmp_path, vocabulary=vocabulary)
        session = Session(root)
        session.open(root / "p.ddd.json")
        api = Api(session, root / "p.ddd.json", wait_seconds=0.05)
        assert [file.path.name for file in api.session.current().files if not file.loaded] == [
            "b.ddd.json"
        ]
        before = contents(root)
        reply = get(api, route, **self.asked(root, query))
        if refusal is None:
            assert reply.status == 200, reply.body
        else:
            assert (reply.status, reply.body) == (
                409,
                {"error": "unreadable", "message": f"b.ddd.json did not load, so {refusal}"},
            )
        assert contents(root) == before

    def test_a_declaration_is_refused_for_each_scope_that_produces_and_for_none_other(self) -> None:
        """The sentence each producing scope is refused with is the api's, and which scopes
        produce is the models': a scope that began to produce would be answered 500 here, with
        no sentence to give, rather than written as a second producer."""
        assert set(api_module._PRODUCING) == PRODUCING_SCOPES

    def test_a_refused_shared_plan_has_found_no_file_of_the_project(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Refused before the project's own files are found, which reads every file it includes:
        a project too large to plan in a second is not read whole to be told it cannot be."""
        root = self.written(tmp_path)
        session = Session(root)
        session.open(root / "p.ddd.json")
        api = Api(session, root / "p.ddd.json", wait_seconds=0.05)

        def found(*_: object, **__: object) -> None:
            raise AssertionError("the files of the project were found for a plan refused")

        monkeypatch.setattr(api_module, "vocabulary_project", found)
        for route, query in (
            ("/api/constant-plan", {"action": "rename", "name": "CELLS", "to": "SLOTS"}),
            ("/api/section-plan", {"action": "remove", "name": ".fast"}),
            ("/api/raster-plan", {"action": "rename", "name": "10ms", "to": "20ms"}),
        ):
            assert get(api, route, **query).status == 409

    def test_a_rename_refused_for_the_file_is_made_once_it_is_saved_whole(
        self, tmp_path: Path
    ) -> None:
        """The refusal lasts as long as the file does not load: saved whole, the rename is planned
        and reaches the name that file spells - the one a plan made without it would have left,
        the project failing ``ddd check`` once it loaded - and nothing is reported once the rename
        is applied."""
        root = self.written(tmp_path)
        session = Session(root)
        session.open(root / "p.ddd.json")
        api = Api(session, root / "p.ddd.json", wait_seconds=0.05)
        ask = {"action": "rename", "name": "Speed_t", "to": "Rate_t"}
        assert get(api, "/api/type-plan", **ask).status == 409
        write_tree(root, {"b.ddd.json": self.FULL})
        assert api.session.poll() is True
        preview = get(api, "/api/type-plan", **ask)
        assert preview.status == 200, preview.body
        assert {Path(change["file"]).name for change in preview.body["changes"]} == {
            "a.ddd.json",
            "b.ddd.json",
            "types.ddd.json",
        }
        assert applied(api, preview.body, "Speed_t renamed").status == 200
        assert errors_in(api) == []
        assert (root / "b.ddd.json").read_text(encoding="utf-8").count("Rate_t") == 1

    def test_a_project_that_did_not_resolve_with_every_file_loaded_says_so(
        self, tmp_path: Path
    ) -> None:
        """A unit listed twice is an error of the read, and no file of the project failed to load
        for it: there is none to name, and the project resolved to no dictionary all the same."""
        api = opened(tmp_path, LISTED_TWICE)
        assert api.session.current().dictionary is None
        assert [file.path.name for file in api.session.current().files if not file.loaded] == []
        for reply in (
            get(api, "/api/values", name="Speed"),
            get(api, "/api/value-plan", name="Speed", at="[0]", raw="5"),
            get(api, "/api/cells-plan", name="Speed", at="[0],[1]", raw="4,5"),
            get(api, "/api/values-plan", name="Speed", raw="4"),
        ):
            assert (reply.status, reply.body) == (
                409,
                {
                    "error": "unreadable",
                    "message": "the open project did not resolve, so no object's values can be "
                    "read",
                },
            )


class TestTwoFilesOfOneNameThatDidNotLoad:
    """Two components saved half way, each ``b.ddd.json`` in a folder of its own: every refusal
    naming the files that did not load tells the two apart by as much of their paths as it takes,
    as the editor's does (:func:`ddd.paths.told_apart`). By their names alone they read
    ``b.ddd.json, b.ddd.json``, and a reader sent to repair it opened whichever came first."""

    @staticmethod
    def opened(base: Path) -> Api:
        return opened(
            base,
            {
                "p.ddd.json": project(
                    "P", "t.ddd.json", "a.ddd.json", "x/b.ddd.json", "y/b.ddd.json"
                ),
                "t.ddd.json": types(scalar_type("Speed_t", unit="rpm")),
                "a.ddd.json": component("A", declare("output", "Pace", typename="Speed_t")),
                "x/b.ddd.json": '{"component": {"name": "B1"',
                "y/b.ddd.json": '{"component": {"name": "B2"',
            },
        )

    def test_a_plan_that_has_to_see_every_file_names_each_apart(self, tmp_path: Path) -> None:
        reply = get(
            self.opened(tmp_path), "/api/type-plan", action="rename", name="Speed_t", to="Rate_t"
        )
        assert reply == Reply(
            409,
            {
                "error": "unreadable",
                "message": "x/b.ddd.json, y/b.ddd.json did not load, so renaming 'Speed_t' could "
                "not reach every place that names it",
            },
        )

    def test_a_name_no_file_that_loaded_declares_names_each_apart(self, tmp_path: Path) -> None:
        reply = get(self.opened(tmp_path), "/api/variable", name="Torque")
        assert reply == Reply(
            409,
            {
                "error": "unreadable",
                "message": "'Torque' is not declared in any file that loaded, and x/b.ddd.json, "
                "y/b.ddd.json did not load",
            },
        )


class TestTwoFilesOfOneNameInTheFindingsFilter:
    """Two components, each ``b.ddd.json`` in a folder of its own, both loaded and both filing a
    finding: the Findings tab's File column names each by as much of its path as tells the two
    apart (``toldApart``, ``gui/src/lib/paths.ts``), and its text filter matches what that column
    draws, so that a reader typing a name as the column shows it finds the row."""

    @staticmethod
    def opened(base: Path) -> Api:
        return opened(
            base,
            {
                "p.ddd.json": project("P", "x/b.ddd.json", "y/b.ddd.json", "c.ddd.json"),
                "x/b.ddd.json": component("B1", declare("output", "Pace", typename="Speed_t")),
                "y/b.ddd.json": component("B2", declare("output", "Pace", typename="Speed_t")),
                "c.ddd.json": component("C", declare("output", "Pace", typename="Speed_t")),
            },
        )

    @staticmethod
    def files_of(api: Api, text: str) -> list[str]:
        body = get(api, "/api/findings", text=text).body
        return sorted({"/".join(found["file"].split("/")[-2:]) for found in body["findings"]})

    def test_a_text_as_the_column_names_one_file_leaves_its_findings_alone(
        self, tmp_path: Path
    ) -> None:
        api = self.opened(tmp_path)
        assert self.files_of(api, "x/b.ddd.json") == ["x/b.ddd.json"]
        assert self.files_of(api, "Y/B.ddd.json") == ["y/b.ddd.json"]

    def test_a_text_as_the_column_names_a_file_of_a_name_of_its_own_is_unchanged(
        self, tmp_path: Path
    ) -> None:
        api = self.opened(tmp_path)
        assert {
            Path(found["file"]).name
            for found in get(api, "/api/findings", text="c.ddd.json").body["findings"]
        } == {"c.ddd.json"}

    def test_the_name_alone_leaves_both_files_and_a_folder_of_a_path_is_still_no_name(
        self, tmp_path: Path
    ) -> None:
        api = self.opened(tmp_path)
        assert self.files_of(api, "b.ddd.json") == ["x/b.ddd.json", "y/b.ddd.json"]
        assert self.files_of(api, tmp_path.name) == []

    def test_the_column_names_a_file_among_every_file_of_the_project_one_that_did_not_load_too(
        self, tmp_path: Path
    ) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "x/b.ddd.json", "y/b.ddd.json"),
                "x/b.ddd.json": component("B1", declare("output", "Pace", typename="Speed_t")),
                "y/b.ddd.json": '{"component": {"name": "B2"',
            },
        )
        # The one that did not load files its own error, and is named by its path as its
        # neighbour of the same name is, which no finding was filed on while it was unread.
        assert self.files_of(api, "y/b.ddd.json") == ["y/b.ddd.json"]
        assert self.files_of(api, "x/b.ddd.json") == []

    def test_a_text_that_is_a_file_s_whole_name_finds_that_file_alone(self) -> None:
        """Two namesakes at the root of a drive: ``/x/b.ddd.json`` is contained in
        ``a/x/b.ddd.json``, and the link that leads to the first must not list the second's
        findings too."""
        from ddd.diagnostics import Diagnostic, Severity
        from ddd.gui.api import _holds
        from ddd.gui.session import Filed

        first, second = Path("/x/b.ddd.json"), Path("/a/x/b.ddd.json")
        named = {first: "/x/b.ddd.json", second: "a/x/b.ddd.json"}
        finding = Diagnostic("schema", Severity.ERROR, "m", None, ())
        assert _holds(Filed(first, finding), "/x/b.ddd.json", named, exact=True)
        assert not _holds(Filed(second, finding), "/x/b.ddd.json", named, exact=True)
        # Typed as part of a name, the same text is found in both.
        assert _holds(Filed(second, finding), "/x/b.ddd.json", named, exact=False)

    def test_the_link_to_a_namesake_whose_name_another_contains_finds_its_own_alone(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Through the api: names as two namesakes at a drive's root draw them, one the other's
        tail, ``/x/b.ddd.json`` and ``a/x/b.ddd.json``."""
        api = self.opened(tmp_path)
        first, second = (tmp_path / "x" / "b.ddd.json"), (tmp_path / "y" / "b.ddd.json")
        monkeypatch.setattr(
            "ddd.gui.api._file_names",
            lambda revision: {
                file.path: names
                for file in revision.files
                for path, names in ((first, "/x/b.ddd.json"), (second, "a/x/b.ddd.json"))
                if file.path == path
            },
        )
        assert self.files_of(api, "/x/b.ddd.json") == ["x/b.ddd.json"]
        assert self.files_of(api, "a/x/b.ddd.json") == ["y/b.ddd.json"]
        assert self.files_of(api, "x/b.ddd.json") == ["x/b.ddd.json", "y/b.ddd.json"]

    def test_the_filter_reads_a_text_that_is_a_name_the_column_draws_as_a_whole_name(
        self, tmp_path: Path
    ) -> None:
        api = self.opened(tmp_path)
        assert self.files_of(api, "y/b.ddd.json") == ["y/b.ddd.json"]
        # Part of a name is still found where it is: the one `y/b.ddd.json` among the findings.
        assert self.files_of(api, "/b.ddd.json") == ["x/b.ddd.json", "y/b.ddd.json"]

    def test_a_file_the_revision_does_not_list_is_named_by_its_own_name(self) -> None:
        from ddd.diagnostics import Diagnostic, Severity
        from ddd.gui.api import _holds
        from ddd.gui.session import Filed

        filed = Filed(
            Path("/w/z/unlisted.ddd.json"), Diagnostic("schema", Severity.ERROR, "m", None, ())
        )
        assert _holds(filed, "unlisted.ddd", {}, exact=False)
        assert not _holds(filed, "z/unlisted", {}, exact=False)
        assert _holds(filed, "z/unlisted", {filed.file: "z/unlisted.ddd.json"}, exact=False)


class TestAPlanOfWhatNoFileThatLoadedDeclares:
    """A name only a file that did not load declares is in no index, and a plan asked about it
    has to say why: that a file did not load, naming it, in the words its panel's route answers
    with - never that no file of the project declares it. Over a project whose every vocabulary
    file, and one component, was cut short, as an editor leaves a file being typed into.
    """

    CUT: Final[dict[str, Any]] = {
        "p.ddd.json": project(
            "P",
            "units.ddd.json",
            "types.ddd.json",
            "constants.ddd.json",
            "sections.ddd.json",
            "rasters.ddd.json",
            "a.ddd.json",
            "c.ddd.json",
        ),
        "units.ddd.json": '{"units": ["Hz", {"unit": "',
        "types.ddd.json": '{"types": [{"type": "scalar", "name": "',
        "constants.ddd.json": '{"constants": [{"name": "',
        "sections.ddd.json": '{"sections": [{"section": "',
        "rasters.ddd.json": '{"rasters": [{"raster": "',
        "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
        "c.ddd.json": json.dumps(component("C", declare("input", "Torque", unit="Nm")), indent=2)[
            :60
        ],
    }

    NOT_LOADED: Final = (
        "c.ddd.json, constants.ddd.json, rasters.ddd.json, sections.ddd.json, types.ddd.json, "
        "units.ddd.json did not load"
    )

    @pytest.mark.parametrize(
        ("plan", "query", "read", "named"),
        [
            pytest.param(
                "/api/type-plan",
                {"action": "set", "name": "Speed_t", "key": "unit", "raw": '"rpm"'},
                "/api/type",
                "Speed_t",
                id="a type",
            ),
            pytest.param(
                "/api/constant-plan",
                {"action": "set", "name": "CELLS", "key": "value", "raw": "4"},
                "/api/constant",
                "CELLS",
                id="a constant",
            ),
            pytest.param(
                "/api/section-plan",
                {"action": "set", "name": ".fast", "key": "alignment", "raw": "8"},
                "/api/section",
                ".fast",
                id="a section",
            ),
            pytest.param(
                "/api/raster-plan",
                {"action": "set", "name": "10ms", "key": "event", "raw": "3"},
                "/api/raster",
                "10ms",
                id="a raster",
            ),
            pytest.param(
                "/api/declaration-plan",
                {"action": "read", "file": "ROOT/a.ddd.json", "name": "Torque", "scope": "input"},
                "/api/variable",
                "Torque",
                id="a variable",
            ),
        ],
    )
    def test_a_plan_says_what_the_panel_beside_it_says(
        self, tmp_path: Path, plan: str, query: dict[str, str], read: str, named: str
    ) -> None:
        api = opened(tmp_path, self.CUT)
        said = get(api, read, name=named)
        assert (said.status, said.body) == (
            409,
            {
                "error": "unreadable",
                "message": f"'{named}' is not declared in any file that loaded, and "
                f"{self.NOT_LOADED}",
            },
        )
        asked = {
            key: value.replace("ROOT", tmp_path.resolve().as_posix())
            for key, value in query.items()
        }
        assert get(api, plan, **asked) == said

    @pytest.mark.parametrize(
        ("plan", "query"),
        [
            pytest.param(
                "/api/type-plan",
                {"action": "rename", "name": "Speed_t", "to": "Rate_t"},
                id="a type",
            ),
            pytest.param(
                "/api/constant-plan",
                {"action": "rename", "name": "CELLS", "to": "SLOTS"},
                id="a constant is renamed",
            ),
            pytest.param(
                "/api/constant-plan",
                {"action": "remove", "name": "CELLS"},
                id="a constant is removed",
            ),
            pytest.param(
                "/api/section-plan",
                {"action": "rename", "name": ".fast", "to": ".faster"},
                id="a section is renamed",
            ),
            pytest.param(
                "/api/section-plan",
                {"action": "remove", "name": ".fast"},
                id="a section is removed",
            ),
            pytest.param(
                "/api/raster-plan",
                {"action": "rename", "name": "10ms", "to": "20ms"},
                id="a raster is renamed",
            ),
            pytest.param(
                "/api/raster-plan", {"action": "remove", "name": "10ms"}, id="a raster is removed"
            ),
            pytest.param(
                "/api/unit-plan",
                {"action": "rename", "unit": "Mx", "to": "Wb"},
                id="a unit is renamed",
            ),
            pytest.param(
                "/api/unit-plan", {"action": "remove", "unit": "Mx"}, id="a unit is removed"
            ),
            pytest.param(
                "/api/declaration-plan",
                {"action": "remove", "file": "ROOT/a.ddd.json", "name": "Torque"},
                id="a declaration is removed",
            ),
        ],
    )
    def test_a_rename_or_a_removal_of_one_is_refused_for_the_files_not_loaded(
        self, tmp_path: Path, plan: str, query: dict[str, str]
    ) -> None:
        """The refusal a rename or a removal gets while any file did not load comes before the
        one about a name nothing declares, which named no file."""
        api = opened(tmp_path, self.CUT)
        asked = {
            key: value.replace("ROOT", tmp_path.resolve().as_posix())
            for key, value in query.items()
        }
        reply = get(api, plan, **asked)
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"].startswith(f"{self.NOT_LOADED}, so ")

    def test_a_unit_is_said_as_its_panel_says_it_while_a_component_did_not_load(
        self, tmp_path: Path
    ) -> None:
        """What no file that loaded states or lists may be stated by the component that did not:
        the vocabulary's own file loaded, so what it lists is known, and the unit's description
        is refused for the unit being nowhere the project can see."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "units.ddd.json", "c.ddd.json"),
                "units.ddd.json": {"units": ["rpm"]},
                "c.ddd.json": self.CUT["c.ddd.json"],
            },
        )
        said = get(api, "/api/unit", name="Mx")
        assert (said.status, said.body) == (
            409,
            {
                "error": "unreadable",
                "message": "'Mx' is not declared in any file that loaded, and c.ddd.json did not "
                "load",
            },
        )
        planned = get(api, "/api/unit-plan", action="describe", unit="Mx", description="flux")
        assert planned == said

    def test_a_unit_is_not_added_to_a_units_file_nobody_could_parse(self, tmp_path: Path) -> None:
        """The project includes ``units.ddd.json``, which says it is a units file and does not
        parse: saying that it includes no units file would be false."""
        reply = get(opened(tmp_path, self.CUT), "/api/unit-plan", action="add", unit="Mx")
        assert (reply.status, reply.body) == (
            409,
            {
                "error": "unreadable",
                "message": "units.ddd.json did not parse, so whether p.ddd.json includes a "
                "units file is unknown and 'Mx' cannot be added to one",
            },
        )

    def test_a_unit_is_not_said_missing_from_a_vocabulary_nobody_could_parse(
        self, tmp_path: Path
    ) -> None:
        """``rpm`` is stated by a component that loaded and listed by no file that did: the
        file that did not parse may list it, so it is not said to be outside the vocabulary."""
        reply = get(
            opened(tmp_path, self.CUT),
            "/api/unit-plan",
            action="describe",
            unit="rpm",
            description="speed",
        )
        assert (reply.status, reply.body) == (
            409,
            {
                "error": "unreadable",
                "message": "units.ddd.json did not load, so its description cannot be set there",
            },
        )

    def test_a_component_that_did_not_load_is_not_said_to_be_no_component(
        self, tmp_path: Path
    ) -> None:
        """What its kind is cannot be told, so what it may declare cannot be listed: the answer
        says the file did not load, where a file that did is refused for being another kind."""
        half = get(
            opened(tmp_path, self.CUT), "/api/declarable", file=(tmp_path / "c.ddd.json").as_posix()
        )
        assert (half.status, half.body) == (
            409,
            {
                "error": "unreadable",
                "message": "c.ddd.json did not load, so it cannot be told whether it is a "
                "component",
            },
        )

    def test_declaring_into_a_file_that_declares_no_interface_is_not_found(
        self, tmp_path: Path
    ) -> None:
        """The refusal is about a file and no name an index holds, so it is the plan's own: the
        project description is a file of the project, and holds no component."""
        api = opened(tmp_path, self.CUT)
        reply = get(
            api,
            "/api/declaration-plan",
            action="declare",
            file=(tmp_path / "p.ddd.json").as_posix(),
            scope="input",
            definition=json.dumps(declare("input", "Zed")["definition"]),
        )
        assert (reply.status, reply.body) == (
            404,
            {"error": "not-found", "message": "p.ddd.json declares no interface"},
        )

    def test_reading_a_name_the_index_holds_into_a_file_with_no_interface_is_not_found(
        self, tmp_path: Path
    ) -> None:
        """``Speed`` is declared by a file that loaded, and the refusal is about the file it
        would be read into: it is not said that no file that loaded declares it, which the
        panel beside it says is false."""
        api = opened(tmp_path, self.CUT)
        reply = get(
            api,
            "/api/declaration-plan",
            action="read",
            file=(tmp_path / "p.ddd.json").as_posix(),
            name="Speed",
            scope="input",
        )
        assert (reply.status, reply.body) == (
            404,
            {"error": "not-found", "message": "p.ddd.json declares no interface"},
        )
        assert get(api, "/api/variable", name="Speed").status == 200

    def test_taking_a_declaration_out_of_a_file_changed_since_does_not_unsay_the_others(
        self, tmp_path: Path
    ) -> None:
        """``a.ddd.json`` was saved without ``Gone`` after the analysis, and ``b.ddd.json``, which
        did not change, still reads it: the panel lists that declaration, and the refusal is about
        what ``a.ddd.json`` declares now, not that no file that has not changed declares it."""
        files = {
            "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
            "a.ddd.json": component("A", declare("output", "Gone", unit="Nm")),
            "b.ddd.json": component("B", declare("input", "Gone", unit="Nm")),
        }
        api = opened(tmp_path, files)
        write_tree(tmp_path, {"a.ddd.json": component("A")})
        reply = get(
            api,
            "/api/declaration-plan",
            action="remove",
            file=(tmp_path / "a.ddd.json").as_posix(),
            name="Gone",
        )
        assert (reply.status, reply.body) == (
            404,
            {"error": "not-found", "message": "a.ddd.json declares no 'Gone'"},
        )
        panel = get(api, "/api/variable", name="Gone")
        assert panel.status == 200
        assert [Path(place["path"]).name for place in panel.body["declarations"]] == ["b.ddd.json"]

    def test_taking_out_a_name_no_file_declares_says_which_file_changed_since(
        self, tmp_path: Path
    ) -> None:
        """A removal is asked what the panel is asked, as a read is: ``Torque`` is in no index,
        ``b.ddd.json`` was saved since the analysis and may declare it, and the panel's route says
        which file changed - where the plan said only that ``a.ddd.json`` does not declare it."""
        files = {
            "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
            "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
            "b.ddd.json": component("B"),
        }
        api = opened(tmp_path, files)
        write_tree(tmp_path, {"b.ddd.json": component("B", declare("input", "Torque", unit="Nm"))})
        reply = get(
            api,
            "/api/declaration-plan",
            action="remove",
            file=(tmp_path / "a.ddd.json").as_posix(),
            name="Torque",
        )
        assert (reply.status, reply.body) == (
            409,
            {
                "error": "unreadable",
                "message": "'Torque' is not declared in any file that has not changed since, "
                "and b.ddd.json changed since it was read",
            },
        )
        assert get(api, "/api/variable", name="Torque") == reply

    def test_a_plan_of_a_name_nobody_declares_is_not_found_while_every_file_loaded(
        self, tmp_path: Path
    ) -> None:
        """What a plan says of a name no file declares is unchanged where no file failed to
        load, and no file changed since the analysis."""
        api = opened(
            tmp_path,
            {"p.ddd.json": project("P", "types.ddd.json"), "types.ddd.json": types(scalar_type())},
        )
        reply = get(api, "/api/type-plan", action="set", name="Nope", key="unit", raw='"rpm"')
        assert (reply.status, reply.body) == (
            404,
            {"error": "not-found", "message": "this project declares no type called 'Nope'"},
        )

    def test_a_plan_of_a_name_nobody_declares_says_which_file_changed_since(
        self, tmp_path: Path
    ) -> None:
        """The other half of the same sentence: a file saved since the analysis may be the one
        that declares it, which the panel's route says and the plan's did not."""
        api = opened(
            tmp_path,
            {"p.ddd.json": project("P", "types.ddd.json"), "types.ddd.json": types(scalar_type())},
        )
        write_tree(tmp_path, {"types.ddd.json": types(scalar_type(), scalar_type("Nope"))})
        reply = get(api, "/api/type-plan", action="set", name="Nope", key="unit", raw='"rpm"')
        assert (reply.status, reply.body) == (
            409,
            {
                "error": "unreadable",
                "message": "'Nope' is not declared in any file that has not changed since, and "
                "types.ddd.json changed since it was read",
            },
        )
        assert get(api, "/api/type", name="Nope") == reply


def refused_as_generated(sentence: str) -> Reply:
    """The answer refusing a change that would write where the build generates the open
    project."""
    return Reply(409, {"error": "generated", "message": sentence})


class TestAProjectTheBuildCollected:
    """``ddd_generate(fw NAME Fw)`` with no ``PROJECT``: ``Fw.ddd.json`` collected into the build
    tree ``b`` out of what ``ddd_add_component`` registers on what ``fw`` links - two components
    of the source tree - and opened by ``ddd gui -b b b/ddd/fw/Fw.ddd.json``, the start page
    offering no other project of that build.

    The build writes that description again at every configure, so an entry added or taken out
    here does not outlive the next one, and a file created beside it, in the build tree, is no
    longer included after it and is deleted with the build tree. Every change writing under that
    tree is refused, saying that membership is ``ddd_add_component``'s, a new file offered beside
    a description of the source tree instead, with the line that registers it; the components
    themselves are changed as in any other project."""

    SOURCES: Final[dict[str, Any]] = {
        "pump/pump.ddd.json": component("Pump", declare("output", "Pressure", unit="bar")),
        "pump/CMakeLists.txt": "ddd_add_component(pump JSON pump.ddd.json)\n",
        "valve/valve.ddd.json": component("Valve", declare("input", "Pressure", unit="bar")),
        "valve/CMakeLists.txt": "ddd_add_component(valve JSON valve.ddd.json)\n",
        "spare/spare.ddd.json": component("Spare"),
    }
    """The source tree: the two components registered on what ``fw`` links, each by the
    CMakeLists.txt beside it, and a description nothing registers."""

    @classmethod
    def collected(cls, root: Path) -> Path:
        """:attr:`SOURCES` under ``root / "src"``, and the description the build collects out of
        the two components registered."""
        write_tree(root / "src", cls.SOURCES)
        return collected_project(
            root, root / "src" / "pump" / "pump.ddd.json", root / "src" / "valve" / "valve.ddd.json"
        )

    @pytest.fixture
    def opened(self, tmp_path: Path) -> tuple[Api, Path]:
        """The api over the collected project, opened as ``ddd gui -b b`` opens it."""
        described = self.collected(tmp_path)
        session = Session(tmp_path, [tmp_path / "b"])
        session.open(described)
        return Api(session, described), tmp_path

    def test_a_new_component_is_refused_and_offered_beside_a_source_file(
        self, opened: tuple[Api, Path]
    ) -> None:
        """New file's component, planned as in a project somebody wrote: ``newcomp.ddd.json``
        beside ``Fw.ddd.json``, in the build tree, and an entry for it there. Offered instead
        beside the first description the build collects from the source tree, with the line that
        registers it."""
        api, root = opened
        reply = get(
            api,
            "/api/files-plan",
            action="create",
            kind="component",
            name="newcomp",
            component="NewComp",
        )
        pump = posix(root, "src/pump/pump.ddd.json")
        assert reply == refused_as_generated(offered_beside(root, "newcomp.ddd.json", pump))

    def test_an_include_is_refused_saying_that_membership_is_ddd_add_components(
        self, opened: tuple[Api, Path]
    ) -> None:
        """Add a file: a description of the source tree that no target registers, appended to
        the includes, an entry the next configure would drop. Offered instead the line that
        registers it, as a new file is offered it, in the CMakeLists.txt beside it."""
        api, root = opened
        spare = posix(root, "src/spare/spare.ddd.json")
        reply = get(api, "/api/files-plan", action="add", path=spare)
        assert reply == refused_as_generated(registered_beside(root, spare))

    def test_a_description_of_its_build_tree_added_is_offered_no_line(self, tmp_path: Path) -> None:
        """One a custom command writes into the build tree goes with that tree, and is no file a
        CMakeLists.txt beside it registers: the refusal says the build's membership alone."""
        described = self.collected(tmp_path)
        write_tree(tmp_path / "b" / "gen", {"gauge.ddd.json": component("Gauge")})
        session = Session(tmp_path, [tmp_path / "b"])
        session.open(described)
        api = Api(session, described)
        reply = get(
            api, "/api/files-plan", action="add", path=posix(tmp_path, "b/gen/gauge.ddd.json")
        )
        assert reply == refused_as_generated(membership(tmp_path))

    def test_taking_an_include_out_is_refused_the_same_way(self, opened: tuple[Api, Path]) -> None:
        """A component the build collects is taken out where it is registered: an entry taken
        out here is written again by the next configure."""
        api, root = opened
        reply = get(
            api, "/api/files-plan", action="remove", path=posix(root, "src/valve/valve.ddd.json")
        )
        assert reply == refused_as_generated(membership(root))

    def test_a_create_posted_beside_it_is_refused_and_nothing_is_written(
        self, opened: tuple[Api, Path]
    ) -> None:
        """``POST /api/edit`` with the changes New file plans in a project somebody wrote, which
        were answered 200 and written here too: the file created beside the description and
        its entry appended there."""
        api, root = opened
        described = root / "b" / "ddd" / "fw" / "Fw.ddd.json"
        before = contents(root)
        created = json.dumps(component("NewComp"), indent=2) + "\n"
        reply = post(
            api,
            "/api/edit",
            {
                "changes": [
                    {
                        "file": (described.parent / "newcomp.ddd.json").as_posix(),
                        "fingerprint": None,
                        "operations": [{"op": "set", "pointer": "", "raw": created}],
                    },
                    {
                        "file": described.as_posix(),
                        "fingerprint": fingerprint(described.read_bytes()),
                        "operations": [
                            {
                                "op": "insert",
                                "pointer": "project.includes[2]",
                                "raw": '"newcomp.ddd.json"',
                            }
                        ],
                    },
                ],
                "label": "a new component",
            },
        )
        pump = posix(root, "src/pump/pump.ddd.json")
        assert reply == refused_as_generated(offered_beside(root, "newcomp.ddd.json", pump))
        assert contents(root) == before
        assert get(api, "/api/state").body["undoable"] is None

    def test_an_include_posted_by_hand_is_refused_and_nothing_is_written(
        self, opened: tuple[Api, Path]
    ) -> None:
        api, root = opened
        described = root / "b" / "ddd" / "fw" / "Fw.ddd.json"
        before = contents(root)
        spare = json.dumps(posix(root, "src/spare/spare.ddd.json"))
        reply = post(
            api,
            "/api/edit",
            {
                "changes": [
                    {
                        "file": described.as_posix(),
                        "fingerprint": fingerprint(described.read_bytes()),
                        "operations": [
                            {"op": "insert", "pointer": "project.includes[2]", "raw": spare}
                        ],
                    }
                ],
                "label": "an include",
            },
        )
        assert reply == refused_as_generated(membership(root))
        assert contents(root) == before

    def test_adopting_a_vocabulary_is_refused_and_offered_beside_a_source_file(
        self, opened: tuple[Api, Path]
    ) -> None:
        """Adopting writes ``units.ddd.json`` beside the description, listing the unit in use."""
        api, root = opened
        pump = posix(root, "src/pump/pump.ddd.json")
        reply = get(api, "/api/unit-plan", action="adopt")
        assert reply == refused_as_generated(offered_beside(root, "units.ddd.json", pump))

    @pytest.mark.parametrize(
        ("route", "query", "created"),
        [
            ("/api/constant-plan", {"name": "CELLS", "raw": "3"}, "constants.ddd.json"),
            (
                "/api/section-plan",
                {"name": ".fast", "access": '"read-write"', "alignment": "4"},
                "sections.ddd.json",
            ),
            ("/api/raster-plan", {"name": "10ms", "event": "1"}, "rasters.ddd.json"),
        ],
    )
    def test_a_first_shared_file_is_refused_and_offered_beside_a_source_file(
        self, opened: tuple[Api, Path], route: str, query: dict[str, str], created: str
    ) -> None:
        """A project declaring its first entry of a vocabulary writes that vocabulary's file
        beside its description."""
        api, root = opened
        pump = posix(root, "src/pump/pump.ddd.json")
        reply = get(api, route, action="add", **query)
        assert reply == refused_as_generated(offered_beside(root, created, pump))

    def test_a_component_the_build_collects_is_changed_as_in_any_other_project(
        self, opened: tuple[Api, Path]
    ) -> None:
        """The source tree is where a collected project's components are written: a unit both
        state, renamed, is planned and written there."""
        api, root = opened
        preview = get(api, "/api/unit-plan", action="rename", unit="bar", to="kPa")
        assert preview.status == 200, preview.body
        assert [Path(change["file"]).name for change in preview.body["changes"]] == [
            "pump.ddd.json",
            "valve.ddd.json",
        ]
        assert applied(api, preview.body).status == 200
        pump = (root / "src" / "pump" / "pump.ddd.json").read_text(encoding="utf-8")
        assert '"unit": "kPa"' in pump

    def test_a_plan_reaching_a_description_generated_in_the_build_tree_is_refused(
        self, tmp_path: Path
    ) -> None:
        """A component a custom command writes into a directory of the build tree of its own,
        registered with ``ddd_add_component`` as the module allows: settling a unit every reader
        of ``Pressure`` states reaches it beside the two of the source tree, and is refused,
        naming it, since the build writes it again."""
        write_tree(tmp_path / "src", self.SOURCES)
        write_tree(
            tmp_path / "b" / "gen",
            {"gauge.ddd.json": component("Gauge", declare("input", "Pressure", unit="bar"))},
        )
        described = collected_project(
            tmp_path,
            tmp_path / "src" / "pump" / "pump.ddd.json",
            tmp_path / "src" / "valve" / "valve.ddd.json",
            tmp_path / "b" / "gen" / "gauge.ddd.json",
        )
        session = Session(tmp_path, [tmp_path / "b"])
        session.open(described)
        api = Api(session, described)
        reply = get(api, "/api/settle", name="Pressure", key="unit", raw='"kPa"')
        assert reply == refused_as_generated(lying_under(tmp_path, "gauge.ddd.json"))

    def test_the_project_is_still_read(self, opened: tuple[Api, Path]) -> None:
        api, root = opened
        files = get(api, "/api/files")
        assert files.status == 200, files.body
        assert [Path(entry["key"]).name for entry in files.body["entries"]] == [
            "pump.ddd.json",
            "valve.ddd.json",
        ]
        read = get(api, "/api/file", path=posix(root, "b/ddd/fw/Fw.ddd.json"))
        assert read.status == 200, read.body

    def test_the_record_beside_it_says_so_without_the_build_directory_named(
        self, tmp_path: Path
    ) -> None:
        """``b`` is no name a build directory is looked for under, so without ``-b b`` the
        session finds no build of the project and analyses it under the defaults: the record
        beside the description still says that the build generates it."""
        described = self.collected(tmp_path)
        session = Session(tmp_path)
        session.open(described)
        api = Api(session, described)
        assert get(api, "/api/session").body["builds"] == []
        spare = posix(tmp_path, "src/spare/spare.ddd.json")
        reply = get(api, "/api/files-plan", action="add", path=spare)
        assert reply == refused_as_generated(registered_beside(tmp_path, spare))


class TestAPlanWritingBesideAProjectTheBuildCollected:
    """Every plan route over files of a collected project lying beside its description, under its
    build tree - put there and listed by hand, entries the next configure drops: refused, naming
    the first of them and the tree; and the same plans over the same files in the source tree,
    where ``ddd_add_component`` registers them, made as in any other project."""

    FILES: Final[dict[str, Any]] = {
        "units.ddd.json": {"units": ["Nm", {"unit": "rpm", "description": "speed"}, "spare"]},
        "types.ddd.json": types(scalar_type("Speed_t", unit="rpm")),
        "constants.ddd.json": {
            "constants": [{"name": "CELLS", "value": 3}, {"name": "SPARE", "value": 2}]
        },
        "a.ddd.json": component(
            "A",
            declare("output", "Speed", unit="rpm"),
            declare("output", "Torque", unit="Nm"),
            declare(
                "output",
                "Table",
                kind="value_block",
                dimensions=["CELLS"],
                init=[1, 2, 3],
            ),
        ),
        "b.ddd.json": component(
            "B", declare("input", "Speed", unit="rpm"), declare("local", "Count")
        ),
    }
    """Something for each plan to point at: a unit stated and listed, one listed alone, a type, a
    constant a shape names and one nothing names, an object with values, a variable two
    components declare and one a component could read, and a local to take out."""

    @pytest.mark.parametrize(
        ("route", "query", "file"),
        [
            ("/api/unit-plan", {"action": "rename", "unit": "rpm", "to": "rev/min"}, "a.ddd.json"),
            (
                "/api/unit-plan",
                {"action": "describe", "unit": "rpm", "description": "revolutions"},
                "units.ddd.json",
            ),
            ("/api/unit-plan", {"action": "remove", "unit": "spare"}, "units.ddd.json"),
            ("/api/unit-plan", {"action": "add", "unit": "kPa"}, "units.ddd.json"),
            (
                "/api/type-plan",
                {"action": "rename", "name": "Speed_t", "to": "Rate_t"},
                "types.ddd.json",
            ),
            (
                "/api/type-plan",
                {"action": "set", "name": "Speed_t", "key": "unit", "raw": '"Nm"'},
                "types.ddd.json",
            ),
            (
                "/api/constant-plan",
                {"action": "set", "name": "SPARE", "key": "value", "raw": "4"},
                "constants.ddd.json",
            ),
            (
                "/api/constant-plan",
                {"action": "rename", "name": "SPARE", "to": "SPARE_CELLS"},
                "constants.ddd.json",
            ),
            ("/api/constant-plan", {"action": "remove", "name": "SPARE"}, "constants.ddd.json"),
            (
                "/api/constant-plan",
                {"action": "add", "name": "FRESH", "raw": "5"},
                "constants.ddd.json",
            ),
            ("/api/settle", {"name": "Speed", "key": "unit", "raw": '"Nm"'}, "a.ddd.json"),
            (
                "/api/fix",
                {
                    "file": "a.ddd.json",
                    "pointer": "component.interface[0].definition.name",
                    "check": "missing-id",
                },
                "a.ddd.json",
            ),
            (
                "/api/declaration-plan",
                {"action": "read", "file": "b.ddd.json", "name": "Torque", "scope": "input"},
                "b.ddd.json",
            ),
            (
                "/api/declaration-plan",
                {
                    "action": "declare",
                    "file": "b.ddd.json",
                    "scope": "local",
                    "definition": json.dumps(
                        {
                            "name": "Fresh",
                            "kind": "measurement",
                            "datatype": "uint8",
                            "conversion": {"kind": "identity"},
                            "volatile": False,
                        }
                    ),
                },
                "b.ddd.json",
            ),
            (
                "/api/declaration-plan",
                {"action": "remove", "file": "b.ddd.json", "name": "Count"},
                "b.ddd.json",
            ),
            (
                "/api/description-plan",
                {"file": "a.ddd.json", "name": "Speed", "description": "d"},
                "a.ddd.json",
            ),
            ("/api/value-plan", {"name": "Table", "at": "[1]", "raw": "5"}, "a.ddd.json"),
            ("/api/cells-plan", {"name": "Table", "at": "[0],[1]", "raw": "4,5"}, "a.ddd.json"),
            ("/api/values-plan", {"name": "Table", "raw": "4,5,6"}, "a.ddd.json"),
        ],
    )
    @pytest.mark.parametrize("where", ["src", "b/ddd/fw"])
    def test_each_plan(
        self, tmp_path: Path, where: str, route: str, query: dict[str, str], file: str
    ) -> None:
        write_tree(tmp_path / where, self.FILES)
        described = collected_project(tmp_path, *(tmp_path / where / name for name in self.FILES))
        session = Session(tmp_path, [tmp_path / "b"])
        session.open(described)
        api = Api(session, described)
        asked = {
            key: posix(tmp_path / where, value) if key == "file" else value
            for key, value in query.items()
        }
        reply = get(api, route, **asked)
        if where == "src":
            assert reply.status == 200, reply.body
        else:
            assert reply == refused_as_generated(lying_under(tmp_path, file))


class TestWhatAComponentMayAdd:
    @pytest.fixture
    def demo(self, tmp_path: Path) -> tuple[Api, Path]:
        return copied(tmp_path, "demo", "demo.ddd.json")

    def controller(self, root: Path) -> str:
        return (root / "components" / "controller.ddd.json").as_posix()

    def test_the_names_it_may_read_come_with_their_producer_and_scopes(self, demo) -> None:
        api, root = demo
        body = get(api, "/api/declarable", file=self.controller(root)).body
        names = {entry["name"]: entry for entry in body["names"]}
        # Measured against examples/demo: Controller declares 14 of the project's 23 names, and
        # of the 9 it does not, BlockA, CurveB, Diagnosis, ValueD and ValueK are another
        # component's locals, which no other component may declare - so they are not offered.
        assert sorted(names) == ["FlagA", "ValueC", "ValueI", "ValueJ"]
        assert (names["ValueC"]["producer"], names["ValueC"]["kind"]) == (
            "SensorHub",
            "measurement",
        )
        # Every one of them is produced by something, so reading is all any of them may be.
        assert names["ValueC"]["scopes"] == ["input"]

    def test_no_producer_s_file_is_read_to_name_its_component(
        self, demo, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Each producer is named as the analysis loaded its component, which the index holds, and
        no producer's file is read to name it, however many names the panel offers: the largest
        component of a generated project of 100,000 declarations is offered 46,666."""
        api, root = demo
        read: list[Path] = []
        as_bytes, as_text = Path.read_bytes, Path.read_text

        def reading_bytes(path: Path) -> bytes:
            read.append(path)
            return as_bytes(path)

        def reading_text(path: Path, *arguments: Any, **keywords: Any) -> str:
            read.append(path)
            return as_text(path, *arguments, **keywords)

        monkeypatch.setattr(Path, "read_bytes", reading_bytes)
        monkeypatch.setattr(Path, "read_text", reading_text)
        body = get(api, "/api/declarable", file=self.controller(root)).body
        assert {entry["producer"] for entry in body["names"]} == {
            "SensorHub",
            "UserInterface",
            "EventLogger",
        }
        assert read == []

    def test_a_name_another_component_keeps_local_is_neither_offered_nor_planned(
        self, tmp_path: Path
    ) -> None:
        """``Loc`` is ``W``'s ``local``, so it is not offered to ``R``, and a read of it is refused
        in the sentence that says why; what ``W`` outputs is offered still. Offered as an ``input``,
        planned and applied, it would have the project that reports nothing report a
        ``local-conflict``."""
        api = opened(
            tmp_path,
            {"p.ddd.json": project("P", *LOCAL_BESIDE_OUTPUT), **LOCAL_BESIDE_OUTPUT},
        )
        reader = posix(tmp_path, "r.ddd.json")
        assert every_finding(api) == []
        body = get(api, "/api/declarable", file=reader).body
        assert [(entry["name"], entry["scopes"]) for entry in body["names"]] == [("Out", ["input"])]
        before = contents(tmp_path)
        assert get(
            api, "/api/declaration-plan", action="read", file=reader, name="Loc", scope="input"
        ) == Reply(
            409,
            {
                "error": "invalid",
                "message": "'Loc' is local to component 'W', so no other component may declare it",
            },
        )
        assert contents(tmp_path) == before

    def test_a_name_another_component_keeps_local_typed_as_a_new_object_names_it(
        self, tmp_path: Path
    ) -> None:
        """``Loc`` typed into the add panel's name as a new object, which no chooser offers: the
        refusal names whose local it is, in the words a read of it is refused in, rather than
        that the project declares it already."""
        api = opened(
            tmp_path,
            {"p.ddd.json": project("P", *LOCAL_BESIDE_OUTPUT), **LOCAL_BESIDE_OUTPUT},
        )
        before = contents(tmp_path)
        assert get(
            api,
            "/api/declaration-plan",
            action="declare",
            file=posix(tmp_path, "r.ddd.json"),
            scope="input",
            definition=json.dumps({"name": "Loc", "kind": "measurement", "volatile": False}),
        ) == Reply(
            409,
            {
                "error": "invalid",
                "message": "'Loc' is local to component 'W', so no other component may declare it",
            },
        )
        assert contents(tmp_path) == before

    def test_the_kinds_carry_the_form_each_one_asks_for(self, demo) -> None:
        api, root = demo
        body = get(api, "/api/declarable", file=self.controller(root)).body
        forms = {entry["kind"]: entry for entry in body["kinds"]}
        assert list(forms) == ["measurement", "parameter", "value_block", "curve", "map", "axis"]
        required = {
            key["key"] for key in forms["value_block"]["keys"] if key["carried"][0]["required"]
        }
        assert required == {"volatile", "dimensions"}
        editors = {key["key"]: key["editor"] for key in forms["axis"]["keys"]}
        assert (editors["size"], editors["unit"], editors["input"]) == ("size", "unit", "name")

    def test_a_name_the_project_has_never_seen_may_take_any_scope(self, demo) -> None:
        api, root = demo
        body = get(api, "/api/declarable", file=self.controller(root)).body
        assert body["scopes"] == ["output", "input", "local"]

    def test_the_project_s_constants_come_with_it_for_a_value_block_s_dimensions(
        self, tmp_path
    ) -> None:
        # The panel reads these off no `dimensions` offer: `variable_keys` answers that one with
        # `editor: "none"` and no choices - the variable's panel shares that answer - so a field
        # reading it would never offer what a dimension may name. examples/vocabulary is the example
        # that declares any: one in the project's own constants file and one inside the component,
        # both of which a size may name.
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        body = get(api, "/api/declarable", file=(root / "pump.ddd.json").as_posix()).body
        assert body["constants"] == ["PRESSURE_CELLS", "TREND_SAMPLES"]
        dimensions = next(
            key
            for form in body["kinds"]
            if form["kind"] == "value_block"
            for key in form["keys"]
            if key["key"] == "dimensions"
        )
        assert (dimensions["editor"], dimensions["choices"]) == ("none", [])

    def test_a_project_declaring_no_constants_offers_none(self, demo) -> None:
        api, root = demo
        body = get(api, "/api/declarable", file=self.controller(root)).body
        assert body["constants"] == []

    def test_without_a_file_it_says_so(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/declarable")
        assert (reply.status, reply.body["error"]) == (400, "bad-request")
        assert reply.body["message"] == "declarable takes ?file="

    def test_a_file_outside_the_project_is_not_found(self, demo, tmp_path) -> None:
        api, _ = demo
        reply = get(api, "/api/declarable", file=(tmp_path / "x.ddd.json").as_posix())
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_a_file_of_the_project_that_is_not_a_component_is_refused(self, demo) -> None:
        api, root = demo
        reply = get(api, "/api/declarable", file=(root / "demo.ddd.json").as_posix())
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == "demo.ddd.json is not a component of the open project"

    def test_a_project_that_did_not_load_has_nothing_to_add_to(self, tmp_path) -> None:
        # Measured: `unloaded` leaves one file in the revision, p.ddd.json, kind "project", with
        # `index is None` - so it passes `source_path` and is refused for the missing index before
        # the component check ever runs, the same answer `/api/declaration-plan` gives for the
        # same project.
        api = unloaded(tmp_path)
        reply = get(api, "/api/declarable", file=(tmp_path / "p.ddd.json").as_posix())
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "p.ddd.json did not load, so no interface of the project can be changed"
        )


class TestPlanningAChangeOfAnInterface:
    @pytest.fixture
    def demo(self, tmp_path: Path) -> tuple[Api, Path]:
        return copied(tmp_path, "demo", "demo.ddd.json")

    def controller(self, root: Path) -> str:
        return (root / "components" / "controller.ddd.json").as_posix()

    def test_reading_a_variable_is_previewed_then_written(self, demo) -> None:
        api, root = demo
        before = contents(root)
        preview = get(
            api,
            "/api/declaration-plan",
            action="read",
            file=self.controller(root),
            name="ValueC",
            scope="input",
        ).body
        assert contents(root) == before  # a plan writes nothing
        assert [Path(change["file"]).name for change in preview["changes"]] == [
            "controller.ddd.json"
        ]
        assert applied(api, preview, "reading ValueC").status == 200
        written = (root / "components" / "controller.ddd.json").read_text(encoding="utf-8")
        assert '"name": "ValueC"' in written

    def test_declaring_a_new_object_takes_the_definition_as_json(self, demo) -> None:
        api, root = demo
        # `datatype` needs a `conversion` beside it - declaration_plans.declare_object
        # validates the composed definition against the models, which is exactly the rule
        # tests/test_declaration_plans.py::TestDeclaringSomethingNew::
        # test_a_stated_datatype_with_no_conversion_is_refused_rather_than_planned pins for
        # this same definition minus the conversion.
        definition = json.dumps(
            {
                "name": "Pressure",
                "kind": "measurement",
                "datatype": "uint16",
                "conversion": {"kind": "identity"},
                "volatile": False,
            }
        )
        preview = get(
            api,
            "/api/declaration-plan",
            action="declare",
            file=self.controller(root),
            scope="output",
            definition=definition,
        ).body
        assert len(preview["changes"]) == 1
        assert applied(api, preview, "declaring Pressure").status == 200
        written = (root / "components" / "controller.ddd.json").read_text(encoding="utf-8")
        assert '"name": "Pressure"' in written and '"id"' in written

    def test_removing_a_declaration_previews_its_going(self, demo) -> None:
        api, root = demo
        preview = get(
            api,
            "/api/declaration-plan",
            action="remove",
            file=self.controller(root),
            name="ValueA",
        ).body
        # `Hunk` carries whole lines under `before`/`after` (tests/test_gui_api.py already
        # reads it this way at TestEdit's "Hz" -> "rpm" assertions), not a per-line kind/text
        # breakdown - a removal's deleted lines are `before` with no `after` to match.
        removed = [
            line
            for change in preview["changes"]
            for hunk in change["hunks"]
            for line in hunk["before"]
        ]
        assert any('"name": "ValueA"' in text for text in removed)
        assert applied(api, preview, "removing ValueA").status == 200
        written = (root / "components" / "controller.ddd.json").read_text(encoding="utf-8")
        assert '"name": "ValueA"' not in written

    def test_an_action_that_is_not_one_of_the_three_says_which_are(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/declaration-plan", action="invent")
        assert (reply.status, reply.body["error"]) == (400, "bad-request")
        assert reply.body["message"] == (
            "declaration-plan takes ?action= one of read, declare, remove"
        )

    def test_an_action_missing_a_parameter_says_which_it_takes(self, demo) -> None:
        api, root = demo
        reply = get(api, "/api/declaration-plan", action="read", file=self.controller(root))
        assert reply.status == 400
        assert reply.body["message"] == "read takes ?file= and ?name= and ?scope="

    @pytest.mark.parametrize("definition", ["{not json", "[1, 2]"])
    def test_a_definition_that_is_not_a_json_object_is_refused(self, demo, definition) -> None:
        api, root = demo
        reply = get(
            api,
            "/api/declaration-plan",
            action="declare",
            file=self.controller(root),
            scope="output",
            definition=definition,
        )
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == "the definition is not json"

    def test_a_refusal_carries_the_module_s_own_code_and_sentence(self, demo) -> None:
        api, root = demo
        reply = get(
            api,
            "/api/declaration-plan",
            action="read",
            file=self.controller(root),
            name="ValueA",
            scope="input",
        )
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == "this component already declares 'ValueA'"

    def test_a_name_the_project_has_not_is_not_found(self, demo) -> None:
        api, root = demo
        reply = get(
            api,
            "/api/declaration-plan",
            action="read",
            file=self.controller(root),
            name="Nope",
            scope="input",
        )
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_a_file_outside_the_project_is_not_found(self, demo, tmp_path) -> None:
        api, _ = demo
        reply = get(
            api,
            "/api/declaration-plan",
            action="remove",
            file=(tmp_path / "x.ddd.json").as_posix(),
            name="ValueA",
        )
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_a_project_that_did_not_load_has_nothing_to_plan_against(self, tmp_path) -> None:
        # The answer /api/type-plan already gives: measured, `unloaded`'s revision has
        # `index is None` and one file, p.ddd.json, which `source_path` accepts - so the guard that
        # answers here is the missing index, not the missing file.
        api = unloaded(tmp_path)
        reply = get(
            api,
            "/api/declaration-plan",
            action="remove",
            file=(tmp_path / "p.ddd.json").as_posix(),
            name="ValueA",
        )
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "p.ddd.json did not load, so no interface of the project can be changed"
        )

    def test_a_preview_the_engine_refuses_is_a_refusal_the_page_can_act_on(
        self, demo, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The same pattern as TestTheTypesTab's equivalent, over /api/declaration-plan's own
        # call to `previewed`: a stale fingerprint or any other engine refusal reaches the page
        # exactly as /api/unit-plan and /api/type-plan already answer it.
        api, root = demo

        def refuse(*_: object) -> None:
            raise EditError(UNVERIFIED, "does not read back")

        monkeypatch.setattr("ddd.gui.api.previewed", refuse)
        reply = get(
            api,
            "/api/declaration-plan",
            action="read",
            file=self.controller(root),
            name="ValueC",
            scope="input",
        )
        assert (reply.status, reply.body["error"]) == (409, "unverified")


class TestAPlanThatChangesNothing:
    """A plan whose edit leaves its file as it was, every byte the same, is no change - answered as
    a settled key every declaration already states is, with no file to change - not as a file whose
    diff is empty, which an Apply would write again and leave an undo of."""

    @pytest.fixture
    def demo(self, tmp_path: Path) -> tuple[Api, Path]:
        return copied(tmp_path, "demo", "demo.ddd.json")

    @pytest.mark.parametrize(
        ("route", "query"),
        [
            pytest.param(
                "/api/value-plan", {"name": "CurveA", "at": "[0]", "raw": "1200"}, id="a-cell"
            ),
            pytest.param(
                "/api/cells-plan",
                {"name": "CurveA", "at": "[0],[1]", "raw": "1200,900"},
                id="cells",
            ),
            pytest.param(
                "/api/values-plan",
                {"name": "CurveA", "raw": "1200,900,800,750,700,650"},
                id="a-table",
            ),
            pytest.param(
                "/api/value-plan", {"name": "ParameterA", "at": "", "raw": "3200"}, id="a-scalar"
            ),
        ],
    )
    def test_the_values_the_file_holds_written_again_change_nothing(
        self, demo: tuple[Api, Path], route: str, query: dict[str, str]
    ) -> None:
        api, root = demo
        before = contents(root)
        reply = get(api, route, **query)
        assert (reply.status, reply.body["changes"]) == (200, [])
        assert contents(root) == before

    def test_a_description_written_as_it_stands_changes_nothing(
        self, demo: tuple[Api, Path]
    ) -> None:
        api, root = demo
        reply = get(
            api,
            "/api/description-plan",
            file=posix(root, "components/controller.ddd.json"),
            name="ParameterA",
            description="Single calibratable constant",
        )
        assert (reply.status, reply.body["changes"]) == (200, [])

    def test_one_cell_of_two_changing_is_a_change_of_the_file(self, demo: tuple[Api, Path]) -> None:
        api, _ = demo
        reply = get(api, "/api/cells-plan", name="CurveA", at="[0],[1]", raw="1200,950")
        assert reply.status == 200
        assert [Path(change["file"]).name for change in reply.body["changes"]] == [
            "controller.ddd.json"
        ]


class TestAUnitSettledWithSpacesAroundIt:
    """``GET /api/settle`` refuses a unit with spaces around it in the words ``GET /api/unit-plan``
    refuses that spelling in, and plans nothing; ``GET /api/type-plan`` refuses a type's unit alike,
    as it refuses a type's limits as a variable's."""

    @pytest.mark.parametrize("unit", ["rpm ", " rpm"])
    def test_is_refused_as_the_units_tab_refuses_it(self, api: Api, root: Path, unit: str) -> None:
        before = contents(root)
        reply = get(api, "/api/settle", name="Speed", key="unit", raw=json.dumps(unit))
        assert reply == Reply(
            409, {"error": "invalid", "message": f"'{unit}' has spaces around it"}
        )
        tab = get(api, "/api/unit-plan", action="rename", unit="rpm", to=unit)
        assert (tab.status, tab.body["message"]) == (409, reply.body["message"])
        assert contents(root) == before

    def test_a_unit_without_is_settled(self, api: Api) -> None:
        reply = get(api, "/api/settle", name="Speed", key="unit", raw='"Hz"')
        assert reply.status == 200
        assert len(reply.body["changes"]) == 2

    @pytest.mark.parametrize("unit", ["degC ", " degC", "\tdegC"])
    def test_a_types_unit_is_refused_alike(self, tmp_path: Path, unit: str) -> None:
        api, root = copied(tmp_path, "structures", "project.ddd.json")
        before = contents(root)
        reply = get(
            api,
            "/api/type-plan",
            action="set",
            name="Temperature_t",
            key="unit",
            raw=json.dumps(unit),
        )
        assert reply == Reply(
            409, {"error": "invalid", "message": f"'{unit}' has spaces around it"}
        )
        assert contents(root) == before

    def test_a_types_unit_without_is_planned(self, tmp_path: Path) -> None:
        api, _ = copied(tmp_path, "structures", "project.ddd.json")
        reply = get(
            api, "/api/type-plan", action="set", name="Temperature_t", key="unit", raw='"K"'
        )
        assert reply.status == 200
        assert [Path(change["file"]).name for change in reply.body["changes"]] == ["types.ddd.json"]


class TestDescribingADeclarationOverHttp:
    """``GET /api/description-plan``: a declaration's own description, planned for the one file."""

    @pytest.fixture
    def demo(self, tmp_path: Path) -> tuple[Api, Path]:
        return copied(tmp_path, "demo", "demo.ddd.json")

    def controller(self, root: Path) -> str:
        return posix(root, "components/controller.ddd.json")

    def test_a_description_is_previewed_then_written(self, demo) -> None:
        api, root = demo
        before = contents(root)
        preview = get(
            api,
            "/api/description-plan",
            file=self.controller(root),
            name="ParameterA",
            description="A calibratable gain",
        ).body
        assert contents(root) == before
        (change,) = preview["changes"]
        assert Path(change["file"]).name == "controller.ddd.json"
        (operation,) = change["operations"]
        assert (operation["op"], operation["raw"]) == ("set", '"A calibratable gain"')
        assert operation["pointer"].endswith(".definition.description")
        assert applied(api, preview, "the description of ParameterA").status == 200
        written = (root / "components" / "controller.ddd.json").read_text(encoding="utf-8")
        assert '"description": "A calibratable gain"' in written
        assert "Single calibratable constant" not in written

    def test_the_empty_text_takes_the_description_away(self, demo) -> None:
        api, root = demo
        preview = get(
            api,
            "/api/description-plan",
            file=self.controller(root),
            name="ParameterA",
            description="",
        ).body
        (change,) = preview["changes"]
        assert [op["op"] for op in change["operations"]] == ["remove"]
        assert applied(api, preview, "the description of ParameterA").status == 200
        written = (root / "components" / "controller.ddd.json").read_text(encoding="utf-8")
        assert "Single calibratable constant" not in written

    def test_it_is_this_files_declaration_alone(self, demo) -> None:
        # ValueA is declared by the controller and by the sensor hub: describing it in the
        # controller's file writes the controller's file alone.
        api, root = demo
        preview = get(
            api,
            "/api/description-plan",
            file=self.controller(root),
            name="ValueA",
            description="Read as a percentage",
        ).body
        assert [Path(c["file"]).name for c in preview["changes"]] == ["controller.ddd.json"]

    def test_without_a_part_it_says_which_it_takes(self, demo) -> None:
        api, root = demo
        reply = get(api, "/api/description-plan", file=self.controller(root), name="ParameterA")
        assert (reply.status, reply.body["error"]) == (400, "bad-request")
        assert reply.body["message"] == (
            "description-plan takes ?file= and ?name= and ?description="
        )

    def test_a_declaration_this_file_does_not_hold_is_not_found(self, demo) -> None:
        api, root = demo
        reply = get(
            api, "/api/description-plan", file=self.controller(root), name="Nope", description="x"
        )
        assert reply == Reply(
            404, {"error": "not-found", "message": "controller.ddd.json declares no 'Nope'"}
        )

    def test_a_variable_another_component_declares_is_not_this_files_to_describe(
        self, demo
    ) -> None:
        # ValueC is the sensor hub's: the project declares it, this file does not, and the refusal
        # is about the file - its own sentence - not the "declared no longer" of a name nothing
        # declares.
        api, root = demo
        reply = get(
            api, "/api/description-plan", file=self.controller(root), name="ValueC", description="x"
        )
        assert reply == Reply(
            404, {"error": "not-found", "message": "controller.ddd.json declares no 'ValueC'"}
        )

    def test_a_name_the_index_holds_is_not_said_undeclared_while_another_file_did_not_load(
        self, tmp_path: Path
    ) -> None:
        # b.ddd.json did not load, which a name only it declares is refused with; One is
        # a.ddd.json's, so a refusal of c.ddd.json is about c.ddd.json.
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json", "c.ddd.json"),
                "a.ddd.json": component("A", declare("output", "One", init=1)),
                "b.ddd.json": {"component": 3},
                "c.ddd.json": component("C", declare("output", "Two", init=2)),
            },
        )
        reply = get(
            api,
            "/api/description-plan",
            file=posix(tmp_path, "c.ddd.json"),
            name="One",
            description="x",
        )
        assert reply == Reply(
            404, {"error": "not-found", "message": "c.ddd.json declares no 'One'"}
        )
        unknown = get(
            api,
            "/api/description-plan",
            file=posix(tmp_path, "c.ddd.json"),
            name="Nobody",
            description="x",
        )
        assert (unknown.status, unknown.body["error"]) == (409, "unreadable")
        assert "b.ddd.json did not load" in unknown.body["message"]

    def test_a_declaration_the_file_holds_no_more_where_the_index_found_it_is_stale(
        self, tmp_path: Path
    ) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "One", init=1)),
            },
        )
        write_tree(
            tmp_path,
            {
                "a.ddd.json": component(
                    "A", declare("output", "Other"), declare("output", "One", init=1)
                )
            },
        )
        reply = get(
            api,
            "/api/description-plan",
            file=posix(tmp_path, "a.ddd.json"),
            name="One",
            description="x",
        )
        assert (reply.status, reply.body["error"]) == (409, "stale")

    def test_a_file_that_did_not_load_is_named(self, tmp_path: Path) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component("A", declare("output", "One", init=1)),
                "b.ddd.json": {"component": 3},
            },
        )
        reply = get(
            api,
            "/api/description-plan",
            file=posix(tmp_path, "b.ddd.json"),
            name="One",
            description="x",
        )
        assert reply == Reply(
            409,
            {
                "error": "unreadable",
                "message": "b.ddd.json did not load, so what it declares is unknown and nothing "
                "can be described in it",
            },
        )

    def test_a_project_that_did_not_load_has_nothing_to_describe(self, tmp_path: Path) -> None:
        reply = get(
            unloaded(tmp_path),
            "/api/description-plan",
            file=posix(tmp_path, "p.ddd.json"),
            name="Anything",
            description="x",
        )
        assert (reply.status, reply.body["error"]) == (409, "unreadable")
        assert reply.body["message"] == (
            "p.ddd.json did not load, so no interface of the project can be changed"
        )

    def test_a_file_outside_the_project_is_not_found(self, demo, tmp_path: Path) -> None:
        api, _ = demo
        reply = get(
            api,
            "/api/description-plan",
            file=(tmp_path / "elsewhere.ddd.json").as_posix(),
            name="ParameterA",
            description="x",
        )
        # The whole reply: a route the server lacks answers 404 too, and its message is not this.
        elsewhere = (tmp_path / "elsewhere.ddd.json").as_posix()
        assert reply == Reply(
            404,
            {
                "error": "not-found",
                "message": f"{elsewhere} is not a description file of the open project",
            },
        )

    def test_a_lone_surrogate_is_refused_not_planned(self, demo) -> None:
        api, root = demo
        reply = get(
            api,
            "/api/description-plan",
            file=self.controller(root),
            name="ParameterA",
            description="\ud800",
        )
        assert reply == Reply(
            409,
            {
                "error": "invalid",
                "message": "a description holds a character that no file can hold, "
                "a lone surrogate",
            },
        )

    def test_a_description_in_non_ascii_is_previewed_and_written_as_typed(self, demo) -> None:
        api, root = demo
        preview = get(
            api,
            "/api/description-plan",
            file=self.controller(root),
            name="ParameterA",
            description="Kühlung in °C",
        ).body
        (change,) = preview["changes"]
        assert change["operations"][0]["raw"] == '"Kühlung in °C"'
        assert any(
            '"description": "Kühlung in °C",' in line
            for hunk in change["hunks"]
            for line in hunk["after"]
        )
        assert applied(api, preview, "the description of ParameterA").status == 200
        written = (root / "components" / "controller.ddd.json").read_text(encoding="utf-8")
        assert '"description": "Kühlung in °C",' in written

    def test_a_structure_is_refused_on_the_scalar_path(self, demo) -> None:
        # Diagnosis is a structure: it has no cell, and the project declares no object by that name.
        api, _ = demo
        assert get(api, "/api/value-plan", name="Diagnosis", at="", raw="1") == Reply(
            404, {"error": "not-found", "message": "the project declares no 'Diagnosis'"}
        )

    def test_a_plan_the_engine_refuses_is_a_refusal_the_page_can_act_on(
        self, demo, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        api, root = demo

        def refuse(*_: object) -> None:
            raise EditError(UNVERIFIED, "does not read back")

        monkeypatch.setattr("ddd.gui.api.previewed", refuse)
        reply = get(
            api,
            "/api/description-plan",
            file=self.controller(root),
            name="ParameterA",
            description="x",
        )
        assert (reply.status, reply.body["error"]) == (409, "unverified")


class TestAScalarIsOneCell:
    """A scalar's value is planned, applied and read back as the one cell of its grid."""

    @pytest.fixture
    def demo(self, tmp_path: Path) -> tuple[Api, Path]:
        return copied(tmp_path, "demo", "demo.ddd.json")

    def test_a_value_is_previewed_then_written_at_the_init(self, demo) -> None:
        api, root = demo
        before = contents(root)
        preview = get(api, "/api/value-plan", name="ParameterA", at="", raw="4000").body
        assert contents(root) == before
        (change,) = preview["changes"]
        assert Path(change["file"]).name == "controller.ddd.json"
        (operation,) = change["operations"]
        assert (operation["op"], operation["raw"]) == ("set", "4000")
        assert operation["pointer"].endswith(".definition.init")
        assert applied(api, preview, "the value of ParameterA").status == 200
        written = (root / "components" / "controller.ddd.json").read_text(encoding="utf-8")
        assert '"init": 4000' in written
        assert '"init": 3200' not in written

    def test_a_scalar_stating_no_init_gains_one_in_the_preview(self, demo) -> None:
        api, root = demo
        preview = get(api, "/api/value-plan", name="ValueC", at="", raw="21.5").body
        (change,) = preview["changes"]
        (operation,) = change["operations"]
        assert operation["pointer"].endswith(".definition.init")
        # One line gained, the init, which the file did not state: the preview shows it.
        assert any('"init": 21.5' in line for hunk in change["hunks"] for line in hunk["after"])
        assert not any('"init"' in line for hunk in change["hunks"] for line in hunk["before"])
        assert applied(api, preview, "the value of ValueC").status == 200
        written = (root / "components" / "sensor_hub.ddd.json").read_text(encoding="utf-8")
        assert '"init": 21.5' in written

    def test_a_blank_element_of_a_shaped_object_is_no_element(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/value-plan", name="CurveA", at="", raw="750")
        assert reply == Reply(
            409, {"error": "invalid", "message": "'' is not an element of this object"}
        )

    def test_text_is_no_value_to_set(self, tmp_path: Path) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Label", init="OFF")),
            },
        )
        assert get(api, "/api/value-plan", name="Label", at="", raw="1") == Reply(
            409, {"error": "invalid", "message": "'Label' has no cell for a value to sit in"}
        )

    def test_a_value_beyond_its_datatype_is_refused(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/value-plan", name="ParameterA", at="", raw="70000")
        assert reply == Reply(
            409, {"error": "invalid", "message": "70000 does not fit into uint16 (0 .. 65535)"}
        )


class TestTheValuesGrid:
    @pytest.fixture
    def demo(self, tmp_path: Path) -> tuple[Api, Path]:
        return copied(tmp_path, "demo", "demo.ddd.json")

    def test_a_curve_answers_its_row_and_its_axis(self, demo) -> None:
        api, _ = demo
        body = get(api, "/api/values", name="CurveA").body
        assert (body["kind"], body["datatype"], body["unit"]) == ("curve", "uint16", "ms")
        assert body["shape"] == [6]
        assert body["rows"] == [[1200, 900, 800, 750, 700, 650]]
        assert body["stated"] == "array"
        assert [(a["position"], a["name"], a["unit"]) for a in body["axes"]] == [
            ("axis", "AxisA", "Hz")
        ]
        assert body["axes"][0]["breakpoints"] == [0, 3200, 6400, 12800, 19200, 32000]
        assert body["owner"] == "Controller"
        assert body["file"].endswith("controller.ddd.json")
        assert body["unshown"] is None
        assert (body["minimum_text"], body["maximum_text"]) == (None, None)

    def test_an_axis_whose_points_rise_is_refused_a_change_leaving_them_falling(self, demo) -> None:
        """By each route the grid plans by, in the sentence ``init-invalid`` reports such
        points in; AxisB's are 0, 60, 140 and 200."""
        api, root = demo
        before = contents(root)
        falls = Reply(
            409,
            {
                "error": "invalid",
                "message": "the points of axis 'AxisB' do not rise strictly: [1] is 60 and [2] "
                "is 50",
            },
        )
        assert get(api, "/api/value-plan", name="AxisB", at="[2]", raw="50") == falls
        assert get(api, "/api/cells-plan", name="AxisB", at="[0],[2]", raw="0,50") == falls
        assert get(api, "/api/values-plan", name="AxisB", raw="0,60,50,200") == falls
        assert get(api, "/api/value-plan", name="AxisB", at="[2]", raw="100").status == 200
        assert contents(root) == before

    def test_a_map_answers_four_rows_of_six(self, demo) -> None:
        api, _ = demo
        body = get(api, "/api/values", name="MapA").body
        assert body["shape"] == [4, 6]
        assert body["rows"][1] == [18, 22, 26, 28, 30, 28]
        assert [a["position"] for a in body["axes"]] == ["x_axis", "y_axis"]

    def test_an_object_with_no_shape_answers_a_grid_of_one_cell(self, demo) -> None:
        # ParameterA: a scalar, which the page lays out as one cell holding its raw count.
        api, _ = demo
        reply = get(api, "/api/values", name="ParameterA")
        assert reply.status == 200
        body = reply.body
        assert (body["shape"], body["rows"], body["stated"]) == ([], [[3200]], "scalar")
        assert (body["kind"], body["datatype"], body["unit"]) == ("parameter", "uint16", "Hz")
        assert body["conversion"]["factor"] == 0.25
        assert body["file"].endswith("controller.ddd.json")

    def test_without_a_name_it_says_so(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/values")
        assert (reply.status, reply.body["error"]) == (400, "bad-request")
        assert reply.body["message"] == "values takes ?name="

    def test_a_name_the_project_has_not_is_not_found(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/values", name="Nope")
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_a_structured_variable_says_its_values_are_its_members(self, tmp_path: Path) -> None:
        """``/api/variable`` answers ``Inlet``, so the project does declare it: a structure has no
        grid of its own, and the sentence says so rather than that nothing declares it."""
        api, _ = copied(tmp_path, "structures", "project.ddd.json")
        assert get(api, "/api/variable", name="Inlet").status == 200
        assert get(api, "/api/values", name="Inlet") == Reply(
            409,
            {
                "error": "invalid",
                "message": "'Inlet' is a structure of type 'Sensor_t', so its values are its "
                "members' and it has no grid of its own",
            },
        )

    def test_an_object_dropped_for_its_own_finding_names_that_finding(self, tmp_path: Path) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output", "Curve", kind="curve", datatype="uint8", axis="Nope", init=[1, 2]
                    ),
                ),
            },
        )
        assert get(api, "/api/variable", name="Curve").status == 200
        assert get(api, "/api/values", name="Curve") == Reply(
            409,
            {
                "error": "invalid",
                "message": "'Curve' is left out of the project's objects by a finding: curve "
                "'Curve' refers to 'Nope' as its axis, but no component declares 'Nope' "
                "(unknown-reference)",
            },
        )

    def test_a_curve_over_a_dropped_axis_names_the_finding_that_dropped_the_axis(
        self, tmp_path: Path
    ) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "BadAxis",
                        kind="axis",
                        datatype="uint8",
                        size=2,
                        typename="Nope_t",
                    ),
                    declare(
                        "output",
                        "Map",
                        kind="curve",
                        datatype="uint8",
                        axis="BadAxis",
                        init=[1, 2],
                    ),
                ),
            },
        )
        reply = get(api, "/api/values", name="Map")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == (
            "'Map' is left out of the project's objects with 'BadAxis', which it refers to: "
            "'BadAxis' is declared as 'Nope_t', which is neither a base datatype nor a type any "
            "file of this project declares (unknown-type)"
        )

    def test_a_shape_of_more_than_two_dimensions_is_refused_rather_than_drawn(
        self, tmp_path: Path
    ) -> None:
        # The other status this endpoint answers, and the reason it weighs the code at all:
        # `dimensions: [2, 3, 4]` must not reach `ValuesReply` as a three level nest and come
        # back 500 out of the server's blanket handler. A refusal, with the sentence the page
        # renders, and 409 rather than 404 - the project does declare this object.
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output", "Cube", kind="value_block", datatype="uint8", dimensions=[2, 3, 4]
                    ),
                ),
            },
        )
        reply = get(api, "/api/values", name="Cube")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == "'Cube' has 3 dimensions, and a grid draws at most two"
        plan = get(api, "/api/value-plan", name="Cube", at="[1][2][3]", raw="7")
        assert (plan.status, plan.body["error"]) == (409, "invalid")
        plans = get(api, "/api/values-plan", name="Cube", raw="7")
        assert (plans.status, plans.body["error"]) == (409, "invalid")
        cells = get(api, "/api/cells-plan", name="Cube", at="[1][2][3],[0][0][0]", raw="7,8")
        assert (cells.status, cells.body["error"]) == (409, "invalid")

    def test_an_init_that_does_not_fit_its_shape_is_refused_rather_than_drawn(
        self, tmp_path: Path, capsys
    ) -> None:
        """A list a level deeper than the shape: the loader keeps it, the analysis finds it
        ``init-invalid`` and still resolves the project, and its rows reached ``ValuesReply``
        as lists where numbers belong - a ``ValidationError``, answered ``500``. Refused as the
        three-dimension grid is, in the finding's own words."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Speed", unit="rpm", dimensions=[2], init=[[1], [2]])
                ),
            },
        )
        assert get(api, "/api/values", name="Speed") == Reply(
            409,
            {
                "error": "invalid",
                "message": "'Speed' is initialised with values that do not fit its shape: "
                "element [0] is a list but the shape has no further dimension",
            },
        )
        assert capsys.readouterr() == ("", "")

    def test_an_axis_whose_init_does_not_fit_its_shape_refuses_the_grid_it_lies_under(
        self, tmp_path: Path, capsys
    ) -> None:
        """An axis's breakpoints are its init laid flat, and an element of it written as a list
        reached ``GridAxis.breakpoints`` where a number belongs - a ``ValidationError`` answered
        ``500`` for the curve, though its own init fits. The axis is named, its finding's words
        given."""
        root = copied_example(tmp_path, "demo")
        changed(
            root,
            "components/controller.ddd.json",
            lambda document: definition_of(document, "AxisA")["init"].__setitem__(0, [1]),
        )
        session = Session(root)
        session.open(root / "demo.ddd.json")
        api = Api(session, root / "demo.ddd.json", wait_seconds=0.05)
        assert get(api, "/api/values", name="CurveA") == Reply(
            409,
            {
                "error": "invalid",
                "message": "'AxisA' is initialised with values that do not fit its shape: "
                "element [0] is a list but the shape has no further dimension",
            },
        )
        assert capsys.readouterr() == ("", "")

    @pytest.mark.parametrize(
        ("dimensions", "init", "says"),
        [
            pytest.param(
                [3],
                [1, [2]],
                "element [1] is a list but the shape has no further dimension",
                id="a-list-where-a-number-belongs-in-a-short-init",
            ),
            pytest.param(
                [2, 2],
                [[1], 2],
                "element [1] must be a list of 2 elements; only the whole init may be a single "
                "scalar",
                id="a-number-where-a-row-belongs-after-a-short-row",
            ),
            pytest.param(
                [2, 3],
                [[1, 2, 3], 4],
                "element [1] must be a list of 3 elements; only the whole init may be a single "
                "scalar",
                id="a-number-where-a-row-of-three-belongs",
            ),
            pytest.param(
                [2, 2],
                [[1], [2, [3]]],
                "element [1][1] is a list but the shape has no further dimension",
                id="a-list-where-a-number-belongs-after-a-short-row",
            ),
        ],
    )
    def test_an_init_a_grid_has_no_place_for_is_refused_by_what_it_has_no_place_for(
        self, tmp_path: Path, dimensions: list[int], init: list[Any], says: str
    ) -> None:
        """A grid is rows of numbers, so it has no place for a list where a number belongs, or a
        number where a row belongs - the two kinds of init a grid was answered ``500`` for. Each
        is refused by the element a grid cannot carry, in the words the analysis's own judge
        gives that element, even where the init is also short or ragged and the finding names
        that first: how many values an init holds is no reason to refuse its grid. A row is as
        long as the last dimension, which the words count it by: only a shape that is not
        square tells that from the first."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Speed", unit="rpm", dimensions=dimensions, init=init)
                ),
            },
        )
        refusal = Reply(
            409,
            {
                "error": "invalid",
                "message": f"'Speed' is initialised with values that do not fit its shape: {says}",
            },
        )
        assert get(api, "/api/values", name="Speed") == refusal
        assert get(api, "/api/values-plan", name="Speed", raw="1,2,3,4") == refusal

    def test_a_short_init_is_drawn_as_written_and_planned_whole_or_a_cell_at_a_time(
        self, tmp_path: Path
    ) -> None:
        """``[1, 2]`` on a shape of three - which the analysis finds ``init-invalid`` and resolves
        regardless - is drawn as written, and both changes that repair it are planned: a cell, and
        a pasted table, which, applied, leaves the init the shape asks for."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Speed", unit="rpm", dimensions=[3], init=[1, 2])
                ),
            },
        )
        drawn = get(api, "/api/values", name="Speed").body
        assert (drawn["shape"], drawn["rows"], drawn["stated"]) == ([3], [[1, 2]], "array")
        cell = get(api, "/api/value-plan", name="Speed", at="[1]", raw="7").body
        assert [change["operations"] for change in cell["changes"]] == [
            [{"op": "set", "pointer": "component.interface[0].definition.init[1]", "raw": "7"}]
        ]
        pasted = get(api, "/api/values-plan", name="Speed", raw="1,2,3").body
        assert applied(api, pasted, "the values of Speed").status == 200
        assert get(api, "/api/values", name="Speed").body["rows"] == [[1, 2, 3]]

    def test_a_ragged_init_is_drawn_as_written_and_planned_whole_or_a_cell_at_a_time(
        self, tmp_path: Path
    ) -> None:
        """A second row one value short: drawn as written, and repaired as a short one is."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("output", "Speed", unit="rpm", dimensions=[2, 2], init=[[1, 2], [3]]),
                ),
            },
        )
        assert get(api, "/api/values", name="Speed").body["rows"] == [[1, 2], [3]]
        cell = get(api, "/api/value-plan", name="Speed", at="[0][1]", raw="7").body
        assert [change["operations"] for change in cell["changes"]] == [
            [{"op": "set", "pointer": "component.interface[0].definition.init[0][1]", "raw": "7"}]
        ]
        pasted = get(api, "/api/values-plan", name="Speed", raw="1,2,3,4").body
        assert applied(api, pasted, "the values of Speed").status == 200
        assert get(api, "/api/values", name="Speed").body["rows"] == [[1, 2], [3, 4]]

    @pytest.mark.parametrize("init", [[1, 2], [[1], 2]], ids=["a-list", "a-list-holding-a-list"])
    def test_a_list_on_an_object_of_no_shape_is_drawn_as_no_cell(
        self, tmp_path: Path, init: list[Any]
    ) -> None:
        """No shape, so no cell to lay a value in: the list is never laid out, whatever it holds,
        and the grid is drawn empty, as any other object of no shape is; a pasted table has
        nowhere to go."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm", init=init)),
            },
        )
        drawn = get(api, "/api/values", name="Speed").body
        assert (drawn["shape"], drawn["rows"], drawn["stated"]) == ([], [], "scalar")
        assert get(api, "/api/values-plan", name="Speed", raw="1") == Reply(
            409, {"error": "invalid", "message": "'Speed' has no cell for a value to sit in"}
        )

    def test_a_short_axis_is_drawn_as_written(self, tmp_path: Path) -> None:
        """An axis whose init is a breakpoint short of its size: its breakpoints are drawn as
        written, over the curve's own row."""
        root = copied_example(tmp_path, "demo")
        changed(
            root,
            "components/controller.ddd.json",
            lambda document: definition_of(document, "AxisA")["init"].pop(),
        )
        session = Session(root)
        session.open(root / "demo.ddd.json")
        api = Api(session, root / "demo.ddd.json", wait_seconds=0.05)
        drawn = get(api, "/api/values", name="CurveA").body
        assert drawn["axes"][0]["breakpoints"] == [0, 3200, 6400, 12800, 19200]
        assert drawn["rows"] == [[1200, 900, 800, 750, 700, 650]]

    def test_a_short_init_the_dimensions_settle_leaves_is_drawn_and_its_paste_repairs_it(
        self, tmp_path: Path
    ) -> None:
        """The page's own flow: the variable panel settles ``dimensions`` to the consumer's
        ``[3]``, which leaves the producer's ``[1, 2]`` a value short - and the grid is then
        drawn, and the table pasted into it repairs the init."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Speed", unit="rpm", dimensions=[2], init=[1, 2])
                ),
                "b.ddd.json": component("B", declare("input", "Speed", unit="rpm", dimensions=[3])),
            },
        )
        settled = get(api, "/api/settle", name="Speed", key="dimensions", raw="[3]").body
        assert applied(api, settled, "the dimensions of Speed").status == 200
        drawn = get(api, "/api/values", name="Speed").body
        assert (drawn["shape"], drawn["rows"]) == ([3], [[1, 2]])
        pasted = get(api, "/api/values-plan", name="Speed", raw="1,2,3").body
        assert applied(api, pasted, "the values of Speed").status == 200
        assert get(api, "/api/values", name="Speed").body["rows"] == [[1, 2, 3]]

    def test_a_name_two_declarations_produce_is_read_only(self, tmp_path: Path) -> None:
        # The values come from the analysis's own producer and the file does too, not from
        # `Index.producers[0]`, which is a different choice: with the project listing b first,
        # the reply would show A's numbers over b's file and an edit would replace a value
        # that was never on screen. No one file to write into, so the grid opens read-only -
        # the numbers and the owner still shown, since they are how the reader finds the
        # second producer.
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "b.ddd.json", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "Twin",
                        kind="value_block",
                        datatype="uint8",
                        dimensions=[3],
                        init=[1, 2, 3],
                    ),
                ),
                "b.ddd.json": component(
                    "B",
                    declare(
                        "output",
                        "Twin",
                        kind="value_block",
                        datatype="uint8",
                        dimensions=[3],
                        init=[7, 8, 9],
                    ),
                ),
            },
        )
        body = get(api, "/api/values", name="Twin").body
        assert (body["rows"], body["owner"], body["file"]) == ([[1, 2, 3]], "A", None)
        before = contents(tmp_path)
        plan = get(api, "/api/value-plan", name="Twin", at="[0]", raw="5")
        assert (plan.status, plan.body["error"]) == (409, "invalid")
        assert plan.body["message"] == (
            "'Twin' is produced in more than one place, so there is no one file to set it in"
        )
        plans = get(api, "/api/values-plan", name="Twin", raw="1,2,3")
        assert (plans.status, plans.body["error"]) == (409, "invalid")
        # The same sentence as the cell's above, not a second spelling of the same condition:
        # a reader who pastes and a reader who types are told the one thing that is true.
        assert plans.body["message"] == plan.body["message"]
        assert contents(tmp_path) == before

    def test_a_project_that_did_not_load_has_no_dictionary(self, tmp_path) -> None:
        reply = get(unloaded(tmp_path), "/api/values", name="Anything")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_the_findings_on_its_init_are_carried_and_others_are_not(self, tmp_path: Path) -> None:
        # examples/demo (the `demo` fixture above) has no finding at all - measured by
        # TestGraph.test_the_demo_lists_its_modules_and_the_flows_between_them, every module's
        # count is zero - so this exercises the filter with its own small project instead.
        # `Bad`'s only bad value (9999, over uint8) files `init-invalid` at exactly
        # `…definition.init`, the pointer test_finding_routes.py's own "Measured" note pins;
        # the same declaration, unread and unidentified, also files `unused-output` (at the
        # bare declaration) and `missing-id` (at `…definition.name`) - neither pointer ends
        # `.definition.init`, so neither is carried here.
        #
        # `Second` is declared beside it, in the same file, with its own bad value: a pointer
        # ending `.definition.init` is not enough to tell the two objects' findings apart, both
        # answer at `…interface[N].definition.init` for their own N, so `Bad`'s own request must
        # not carry `Second`'s finding, and `Second`'s must not carry `Bad`'s.
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "Bad",
                        kind="value_block",
                        datatype="uint8",
                        dimensions=[2],
                        init=[1, 9999],
                    ),
                    declare(
                        "output",
                        "Second",
                        kind="value_block",
                        datatype="uint8",
                        dimensions=[2],
                        init=[2, 8888],
                    ),
                ),
            },
        )
        first = get(api, "/api/values", name="Bad").body["findings"]
        assert [(f["check"], f["pointer"]) for f in first] == [
            ("init-invalid", "component.interface[0].definition.init")
        ]
        second = get(api, "/api/values", name="Second").body["findings"]
        assert [(f["check"], f["pointer"]) for f in second] == [
            ("init-invalid", "component.interface[1].definition.init")
        ]

    def test_setting_a_cell_is_previewed_then_written(self, demo) -> None:
        api, root = demo
        before = contents(root)
        preview = get(api, "/api/value-plan", name="CurveA", at="[2]", raw="750").body
        assert contents(root) == before
        assert [Path(c["file"]).name for c in preview["changes"]] == ["controller.ddd.json"]
        assert applied(api, preview, "element 3 of CurveA").status == 200
        written = (root / "components" / "controller.ddd.json").read_text(encoding="utf-8")
        assert '"init": [1200, 900, 750, 750, 700, 650]' in written

    def test_a_map_cell_names_its_row_and_column(self, demo) -> None:
        api, root = demo
        preview = get(api, "/api/value-plan", name="MapA", at="[1][3]", raw="99").body
        assert applied(api, preview, "element 2, 4 of MapA").status == 200
        written = (root / "components" / "controller.ddd.json").read_text(encoding="utf-8")
        assert "[18, 22, 26, 99, 30, 28]" in written

    def test_a_plan_missing_a_parameter_says_which_it_takes(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/value-plan", name="CurveA")
        assert reply.status == 400
        assert reply.body["message"] == "value-plan takes ?name= and ?at= and ?raw="

    def test_a_raw_that_is_not_a_number_is_refused(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/value-plan", name="CurveA", at="[2]", raw="lots")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == "'lots' is not a number"

    def test_a_raw_that_is_valid_json_but_not_a_number_is_refused(self, demo) -> None:
        # `json.loads("true")` parses fine and answers a bool - which is an `int` in python, so
        # `isinstance(value, int | float)` alone would let it through as 1. `raw` is always a
        # count, and `true` is not one.
        api, _ = demo
        reply = get(api, "/api/value-plan", name="CurveA", at="[2]", raw="true")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == "'true' is not a number"

    def test_a_refusal_carries_the_module_s_own_sentence(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/value-plan", name="CurveA", at="[2]", raw="70000")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == "70000 does not fit into uint16 (0 .. 65535)"

    def test_a_name_the_project_has_not_is_not_found_for_a_plan(self, demo) -> None:
        # set_cell raises "not-found" through grid_of, for a name the project has not - unlike
        # _values, this handler keeps both of set_cell's refusal codes, and this is the only
        # test reaching the 404 one; without it the status choice's "not-found" arm is untested.
        api, _ = demo
        reply = get(api, "/api/value-plan", name="Nope", at="[0]", raw="1")
        assert (reply.status, reply.body["error"]) == (404, "not-found")
        assert reply.body["message"] == "the project declares no 'Nope'"

    def test_a_project_that_did_not_load_has_nothing_to_plan_a_value_of(
        self, tmp_path: Path
    ) -> None:
        reply = get(unloaded(tmp_path), "/api/value-plan", name="Anything", at="[0]", raw="1")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_a_plan_the_engine_refuses_is_a_refusal_the_page_can_act_on(
        self, demo, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The same pattern as TestPlanningAChangeOfAnInterface's equivalent, over
        # /api/value-plan's own call to `previewed`.
        api, _ = demo

        def refuse(*_: object) -> None:
            raise EditError(UNVERIFIED, "does not read back")

        monkeypatch.setattr("ddd.gui.api.previewed", refuse)
        reply = get(api, "/api/value-plan", name="CurveA", at="[2]", raw="750")
        assert (reply.status, reply.body["error"]) == (409, "unverified")

    def test_a_pasted_curve_is_previewed_then_written(self, demo) -> None:
        api, root = demo
        before = contents(root)
        preview = get(api, "/api/values-plan", name="CurveA", raw="1300,950,850,800,750,700").body
        assert contents(root) == before
        assert [Path(c["file"]).name for c in preview["changes"]] == ["controller.ddd.json"]
        assert applied(api, preview, "the values of CurveA").status == 200
        written = (root / "components" / "controller.ddd.json").read_text(encoding="utf-8")
        assert '"init": [1300, 950, 850, 800, 750, 700]' in written

    def test_a_pasted_map_is_folded_by_the_shape_the_server_knows(self, demo) -> None:
        # Every row, not the first and the last alone: a fold that got those two right and
        # scrambled the two between them would have passed, which is the one thing this test -
        # the only one whose subject is `_folded` itself - is here to catch.
        api, root = demo
        counts = ",".join(str(n) for n in range(1, 25))
        preview = get(api, "/api/values-plan", name="MapA", raw=counts).body
        assert applied(api, preview, "the values of MapA").status == 200
        written = (root / "components" / "controller.ddd.json").read_text(encoding="utf-8")
        # Read back as one value rather than as four substrings: `in` says a row is somewhere in
        # the file and nothing about where, so four of them pass just as happily on a fold that
        # swapped the middle two - which is exactly what this test says it is here to catch.
        interface = json.loads(written)["component"]["interface"]
        init = next(e["definition"]["init"] for e in interface if e["definition"]["name"] == "MapA")
        assert init == [
            [1, 2, 3, 4, 5, 6],
            [7, 8, 9, 10, 11, 12],
            [13, 14, 15, 16, 17, 18],
            [19, 20, 21, 22, 23, 24],
        ]

    def test_a_list_of_the_wrong_length_says_what_it_wanted(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/values-plan", name="CurveA", raw="1,2,3")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == ("'CurveA' takes 1 row of 6 values, and this is 1 row of 3")

    def test_a_two_dimensional_name_given_the_wrong_count_is_laid_out_as_one_row(
        self, demo
    ) -> None:
        # `_folded`'s wrong-length arm for a two-dimensional name: every other wrong-count test
        # here names a one- or three-dimensional object, which takes the `len(shape) != 2` half
        # of the same `or` and leaves the length half unexercised for a shape that has one.
        # One row of 23 is what the reader is told they pasted, which is what they did.
        api, _ = demo
        counts = ",".join(str(n) for n in range(1, 24))
        reply = get(api, "/api/values-plan", name="MapA", raw=counts)
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == "'MapA' takes 4 rows of 6 values, and this is 1 row of 23"

    def test_a_name_the_project_has_not_is_not_found_for_a_values_plan(self, demo) -> None:
        # Named distinctly from TestTheValuesGrid's own /api/values test above (and
        # /api/value-plan's own "_for_a_plan" test below): two methods of the same name in one
        # class would shadow one another, silently dropping the first from the suite.
        api, _ = demo
        reply = get(api, "/api/values-plan", name="Nope", raw="1")
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_without_its_parameters_it_says_which_it_takes(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/values-plan", name="CurveA")
        assert (reply.status, reply.body["error"]) == (400, "bad-request")
        assert reply.body["message"] == "values-plan takes ?name= and ?raw="

    def test_a_count_that_is_not_a_number_is_refused(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/values-plan", name="CurveA", raw="1200,900,lots,750,700,650")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == "'lots' is not a number"

    def test_a_project_that_did_not_load_has_nothing_to_plan_values_of(self, tmp_path) -> None:
        # Named distinctly from TestTheValuesGrid's own /api/values test above, for the same
        # reason as the "not-found" rename just above it.
        reply = get(unloaded(tmp_path), "/api/values-plan", name="Anything", raw="1")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_a_values_plan_the_engine_refuses_is_a_refusal_the_page_can_act_on(
        self, demo, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The same pattern as test_a_plan_the_engine_refuses_is_a_refusal_the_page_can_act_on
        # above, over /api/values-plan's own call to `previewed` - its own line in this
        # handler, and the coverage gate cannot tell it was exercised by the other endpoint's
        # test alone.
        api, _ = demo

        def refuse(*_: object) -> None:
            raise EditError(UNVERIFIED, "does not read back")

        monkeypatch.setattr("ddd.gui.api.previewed", refuse)
        reply = get(api, "/api/values-plan", name="CurveA", raw="1300,950,850,800,750,700")
        assert (reply.status, reply.body["error"]) == (409, "unverified")

    def test_a_text_init_cannot_be_pasted_into_at_the_endpoint(self, demo) -> None:
        # set_values's own text refusal, plumbed through: neither /api/values nor
        # /api/value-plan has a test of this at the http layer either, so this is new ground
        # rather than a sibling to extend.
        api, _ = demo
        reply = get(api, "/api/values-plan", name="SoftwareLabel", raw="1")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == "'SoftwareLabel' is initialised with text, not with a grid"

    def test_a_shapeless_object_cannot_be_pasted_into_at_the_endpoint(self, demo) -> None:
        # set_values's own shapeless refusal, plumbed through - the other refusal kind with no
        # existing http-layer test to extend.
        api, _ = demo
        reply = get(api, "/api/values-plan", name="ValueA", raw="1")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == "'ValueA' has no cell for a value to sit in"

    def test_several_cells_are_previewed_written_and_put_back_and_nothing_else(self, demo) -> None:
        api, root = demo
        controller = root / "components" / "controller.ddd.json"
        before = controller.read_bytes()
        preview = get(api, "/api/cells-plan", name="CurveA", at="[0],[2]", raw="1300,750").body
        assert controller.read_bytes() == before
        (change,) = preview["changes"]
        assert [(o["pointer"].rsplit(".", 1)[1], o["raw"]) for o in change["operations"]] == [
            ("init[0]", "1300"),
            ("init[2]", "750"),
        ]
        assert [(h["before"], h["after"]) for h in change["hunks"]] == [
            (
                ['          "init": [1200, 900, 800, 750, 700, 650],'],
                ['          "init": [1300, 900, 750, 750, 700, 650],'],
            )
        ]
        reply = applied(api, preview, "2 elements of CurveA")
        assert reply.status == 200
        lines = zip(
            before.decode("utf-8").splitlines(),
            controller.read_text(encoding="utf-8").splitlines(),
            strict=True,
        )
        assert [(old, new) for old, new in lines if old != new] == [
            (
                '          "init": [1200, 900, 800, 750, 700, 650],',
                '          "init": [1300, 900, 750, 750, 700, 650],',
            )
        ]
        assert post(api, "/api/undo", {"at": reply.body["edit"]}).status == 200
        assert controller.read_bytes() == before

    def test_two_cells_on_one_line_of_a_map_are_one_line_previewed_written_and_put_back(
        self, demo
    ) -> None:
        api, root = demo
        controller = root / "components" / "controller.ddd.json"
        before = controller.read_bytes()
        preview = get(api, "/api/cells-plan", name="MapA", at="[1][1],[1][3]", raw="99,77").body
        (change,) = preview["changes"]
        assert len(change["operations"]) == 2
        assert [(h["before"], h["after"]) for h in change["hunks"]] == [
            (["            [18, 22, 26, 28, 30, 28],"], ["            [18, 99, 26, 77, 30, 28],"])
        ]
        reply = applied(api, preview, "2 elements of MapA")
        assert reply.status == 200
        assert "            [18, 99, 26, 77, 30, 28],\n" in controller.read_text(encoding="utf-8")
        assert post(api, "/api/undo", {"at": reply.body["edit"]}).status == 200
        assert controller.read_bytes() == before

    def test_two_cells_of_a_block_past_one_address_are_planned_alone(self, tmp_path) -> None:
        # Its table cannot be asked for in one request: 10240 counts of four digits need more
        # than the 65521 characters an address holds. Two of its cells are two short pairs.
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "Long",
                        "uint16",
                        kind="value_block",
                        dimensions=[10240],
                        init=[1000] * 10240,
                    ),
                ),
            },
        )
        assert len(",".join(["1000"] * 10240).replace(",", "%2C")) > 65521
        reply = get(api, "/api/cells-plan", name="Long", at="[3],[9000]", raw="7,8")
        assert reply.status == 200, reply.body
        (change,) = reply.body["changes"]
        assert [(o["pointer"].rsplit(".", 1)[1], o["raw"]) for o in change["operations"]] == [
            ("init[3]", "7"),
            ("init[9000]", "8"),
        ]

    def test_a_cells_plan_missing_a_parameter_says_which_it_takes(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/cells-plan", name="CurveA", at="[0]")
        assert (reply.status, reply.body["error"]) == (400, "bad-request")
        assert reply.body["message"] == "cells-plan takes ?name= and ?at= and ?raw="

    def test_a_count_of_a_cell_that_is_not_a_number_is_refused(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/cells-plan", name="CurveA", at="[0],[2]", raw="1300,lots")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == "'lots' is not a number"

    def test_every_cell_refused_is_named(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/cells-plan", name="CurveA", at="[1],[3],[9]", raw="70000,750,5")
        assert (reply.status, reply.body["error"]) == (409, "invalid")
        assert reply.body["message"] == (
            "2 elements of 'CurveA' are refused: element 2 because 70000 does not fit into uint16 "
            "(0 .. 65535); element 10 because '[9]' is past the end of this object"
        )

    def test_a_name_the_project_has_not_is_not_found_for_a_cells_plan(self, demo) -> None:
        api, _ = demo
        reply = get(api, "/api/cells-plan", name="Nope", at="[0],[1]", raw="1,2")
        assert (reply.status, reply.body["error"]) == (404, "not-found")
        assert reply.body["message"] == "the project declares no 'Nope'"

    def test_a_project_that_did_not_load_has_no_cells_to_plan(self, tmp_path) -> None:
        reply = get(unloaded(tmp_path), "/api/cells-plan", name="Anything", at="[0]", raw="1")
        assert (reply.status, reply.body["error"]) == (409, "unreadable")

    def test_a_cells_plan_the_engine_refuses_is_a_refusal_the_page_can_act_on(
        self, demo, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # /api/cells-plan's own call to `previewed`, as the two tests above do for theirs.
        api, _ = demo

        def refuse(*_: object) -> None:
            raise EditError(UNVERIFIED, "does not read back")

        monkeypatch.setattr("ddd.gui.api.previewed", refuse)
        reply = get(api, "/api/cells-plan", name="CurveA", at="[0],[2]", raw="1300,750")
        assert (reply.status, reply.body["error"]) == (409, "unverified")


def big_block(tmp_path: Path, init: object, datatype: str = "uint64") -> Api:
    """A project of one block of two, ``Big``, of ``datatype`` and holding ``init`` as written:
    ``write_tree`` writes a python ``int`` as its own digits, so a number past 2^53 reaches the
    file exactly."""
    return opened(
        tmp_path,
        {
            "p.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component(
                "A",
                declare("output", "Big", datatype, kind="value_block", dimensions=[2], init=init),
            ),
        },
    )


AT_OR_PAST: Final = (
    "is at or past {side}2^53, where the page cannot hold every whole number exactly, so no "
    "{datatype} is set to it here"
)
"""The server's refusal of a 64 bit integer's value, the number, its side and the datatype left
out."""


class TestAWholeNumberPastWhatADoubleHolds:
    """Past 2^53 a double, the number the page holds, no longer holds every whole number:
    ``9007199254740993`` reaches it as ``9007199254740992``, and ``18446744073709551615``, the
    most a uint64 holds, as ``18446744073709551616``, which none holds. Drawn, and planned from,
    such numbers would leave a value the grid shows, or is given, other than the file's. Rather than
    carry every cell across as exact text, the page refuses such a number, the values route marks a
    block holding one so that the grid says it cannot show it, and the server refuses a 64 bit
    integer any whole number at or past 2^53: a number it is sent there may be another the page
    rounded."""

    def test_a_block_holding_one_is_marked_as_one_the_grid_cannot_show(
        self, tmp_path: Path
    ) -> None:
        api = big_block(tmp_path, [9007199254740993, 18446744073709551615])
        body = get(api, "/api/values", name="Big").body
        # What the wire answers for it, each the double nearest it: the mark is what says so.
        assert body["rows"] == [[9007199254740992.0, 1.8446744073709552e19]]
        assert body["unshown"] == "Big"

    @pytest.mark.parametrize(
        ("datatype", "extra", "texts"),
        [
            pytest.param("uint64", {}, (None, "18446744073709551615"), id="a-uint64-s-own-range"),
            pytest.param(
                "sint64",
                {},
                ("-9223372036854775808", "9223372036854775807"),
                id="a-sint64-s-own-range",
            ),
            pytest.param(
                "uint64",
                {"limits": {"min": 0, "max": 2**53}},
                (None, None),
                id="limits-up-to-2^53-which-the-double-shows-as-they-are",
            ),
            pytest.param(
                "uint64",
                {"limits": {"min": 0, "max": 2**53 + 1}},
                (None, "9007199254740993"),
                id="a-limit-past-2^53-stated",
            ),
            pytest.param(
                "uint64",
                {"conversion": {"kind": "linear", "factor": 0.5}},
                (None, None),
                id="a-limit-a-conversion-makes-is-a-float-already",
            ),
            pytest.param("float32", {}, (None, None), id="a-float-s-range-is-doubles"),
        ],
    )
    def test_a_limit_the_double_cannot_carry_comes_as_its_own_digits(
        self, tmp_path: Path, datatype: str, extra: dict[str, Any], texts: tuple[str | None, ...]
    ) -> None:
        """``minimum`` and ``maximum`` cross as doubles, so the default maximum of a uint64,
        ``18446744073709551615``, printed as ``18446744073709552000``, which no uint64 holds -
        above every 64 bit values page. A whole number past 2^53 travels as its digits too."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare(
                        "output",
                        "Big",
                        datatype,
                        kind="value_block",
                        dimensions=[2],
                        init=[1, 2],
                        **extra,
                    ),
                ),
            },
        )
        body = get(api, "/api/values", name="Big").body
        assert (body["minimum_text"], body["maximum_text"]) == texts

    @pytest.mark.parametrize(
        ("datatype", "init", "unshown"),
        [
            pytest.param("uint64", [2**53 - 1, 1], None, id="2^53-less-one"),
            pytest.param("uint64", [2**53, 1], "Big", id="2^53-which-a-uint64-cannot-be-set-back"),
            pytest.param("uint64", [1, 2**53 + 1], "Big", id="2^53-and-one"),
            pytest.param("sint64", [-(2**53) + 1, 1], None, id="minus-2^53-less-one"),
            pytest.param("sint64", [-(2**53), 1], "Big", id="minus-2^53"),
            pytest.param("sint64", [-(2**53) - 1, 1], "Big", id="minus-2^53-and-one"),
            pytest.param("uint64", 2**64 - 1, "Big", id="one-value-stated-for-every-cell"),
            pytest.param("uint32", [2**53, 1], None, id="2^53-on-a-narrower-integer"),
            pytest.param("uint32", [2**53 + 1, 1], "Big", id="2^53-and-one-on-a-narrower-integer"),
            pytest.param("float64", [2**53, 0.5], None, id="2^53-on-a-float"),
            pytest.param("float64", [1e300, 0.5], None, id="a-float-is-the-double-it-is"),
            pytest.param("float64", [2**53 + 1, 0.5], "Big", id="a-whole-number-on-a-float"),
        ],
    )
    def test_the_mark_falls_where_the_page_cannot_hold_or_set_back_a_whole_number(
        self, tmp_path: Path, datatype: str, init: object, unshown: str | None
    ) -> None:
        """Past 2^53 for any datatype, and at it for a 64 bit integer, which the server refuses a
        value at 2^53: drawn, it would be a value its own cell cannot be set back to. A float in
        the file is a double already, so the page holds it as it is; a whole number is exact in
        the file and in the server, and is the page's to lose. A narrower integer holding 2^53 -
        which it cannot store, and the analysis says so - is drawn as written."""
        api = big_block(tmp_path, init, datatype)
        assert get(api, "/api/values", name="Big").body["unshown"] == unshown

    @pytest.mark.parametrize(
        ("axis_datatype", "axis", "curve_datatype", "curve", "unshown"),
        [
            pytest.param("uint64", [0, 2**53 + 1], "uint64", [1, 2], "AxisX", id="the-axis-alone"),
            pytest.param(
                "uint64", [0, 2**53], "uint64", [1, 2], "AxisX", id="2^53-on-a-uint64-axis"
            ),
            pytest.param(
                "uint32",
                [0, 2**53],
                "uint64",
                [1, 2],
                None,
                id="2^53-on-a-narrower-axis-under-a-uint64-curve",
            ),
            pytest.param(
                "uint64",
                [0, 2**53],
                "float64",
                [1, 2],
                "AxisX",
                id="2^53-on-a-uint64-axis-under-a-float-curve",
            ),
            pytest.param(
                "uint64",
                [0, 2**53 + 1],
                "uint64",
                [1, 2**53 + 1],
                "CurveX",
                id="the-object-before-its-axis",
            ),
        ],
    )
    def test_an_axis_holding_one_is_named_by_the_grid_lying_against_it(
        self,
        tmp_path: Path,
        axis_datatype: str,
        axis: list[int],
        curve_datatype: str,
        curve: list[int],
        unshown: str | None,
    ) -> None:
        """Its breakpoints are drawn as the grid's own header, so they would be the rounded
        numbers drawn there; weighed by the axis's own datatype, which is its cells', and not by
        the curve's."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("local", "AxisX", axis_datatype, kind="axis", size=2, init=axis),
                    declare(
                        "local", "CurveX", curve_datatype, kind="curve", axis="AxisX", init=curve
                    ),
                ),
            },
        )
        assert get(api, "/api/values", name="CurveX").body["unshown"] == unshown

    @pytest.mark.parametrize(
        ("datatype", "raw", "side"),
        [
            pytest.param("uint64", "9007199254740992", "", id="2^53"),
            pytest.param("uint64", "18446744073709551615", "", id="the-most-a-uint64-holds"),
            pytest.param("sint64", "-9007199254740992", "-", id="minus-2^53"),
            pytest.param("sint64", "-9223372036854775808", "-", id="the-least-a-sint64-holds"),
            pytest.param("sint64", "9223372036854775807", "", id="the-most-a-sint64-holds"),
        ],
    )
    def test_a_64_bit_integer_is_refused_a_whole_number_at_or_past_2_53(
        self, tmp_path: Path, datatype: str, raw: str, side: str
    ) -> None:
        api = big_block(tmp_path, [1, 2], datatype)
        before = contents(tmp_path)
        said = AT_OR_PAST.format(side=side, datatype=datatype)
        assert get(api, "/api/value-plan", name="Big", at="[0]", raw=raw) == Reply(
            409, {"error": "invalid", "message": f"{raw} {said}"}
        )
        assert contents(tmp_path) == before

    @pytest.mark.parametrize(
        ("datatype", "raw"),
        [
            pytest.param("uint64", "9007199254740991", id="2^53-less-one"),
            pytest.param("sint64", "-9007199254740991", id="minus-2^53-less-one"),
        ],
    )
    def test_a_64_bit_integer_takes_a_whole_number_short_of_2_53_as_it_is_written(
        self, tmp_path: Path, datatype: str, raw: str
    ) -> None:
        api = big_block(tmp_path, [1, 2], datatype)
        body = get(api, "/api/value-plan", name="Big", at="[0]", raw=raw).body
        assert [change["operations"] for change in body["changes"]] == [
            [{"op": "set", "pointer": "component.interface[0].definition.init[0]", "raw": raw}]
        ]

    def test_a_pasted_table_names_each_element_at_or_past_2_53(self, tmp_path: Path) -> None:
        api = big_block(tmp_path, [1, 2])
        reply = get(api, "/api/values-plan", name="Big", raw="9007199254740991,9007199254740992")
        assert reply == Reply(
            409,
            {
                "error": "invalid",
                "message": "element 2 of 'Big' is refused: "
                f"9007199254740992 {AT_OR_PAST.format(side='', datatype='uint64')}",
            },
        )

    @pytest.mark.parametrize(
        ("datatype", "raw", "says"),
        [
            pytest.param(
                "uint32",
                "9007199254740992",
                "9007199254740992 does not fit into uint32 (0 .. 4294967295)",
                id="a-narrower-integer-for-which-it-is-out-of-range",
            ),
            pytest.param(
                "uint64",
                "18446744073709551616",
                "18446744073709551616 does not fit into uint64 (0 .. 18446744073709551615)",
                id="a-number-past-the-datatype-is-refused-as-not-fitting",
            ),
        ],
    )
    def test_a_number_the_datatype_cannot_hold_is_refused_as_not_fitting_first(
        self, tmp_path: Path, datatype: str, raw: str, says: str
    ) -> None:
        api = big_block(tmp_path, [1, 2], datatype)
        assert get(api, "/api/value-plan", name="Big", at="[0]", raw=raw) == Reply(
            409, {"error": "invalid", "message": says}
        )

    @pytest.mark.parametrize(
        ("sent", "written"),
        [
            pytest.param("9007199254740992", "9007199254740992.0", id="2^53"),
            pytest.param("10000000000000000000", "1e+19", id="1e19"),
        ],
    )
    def test_a_float_is_set_to_a_whole_number_past_2_53_as_the_double_it_is(
        self, tmp_path: Path, sent: str, written: str
    ) -> None:
        """A float64 is no 64 bit integer: it holds the double the page sends, and nothing else -
        written as a float, where a whole number's spelling past 2^53 would be a number the grid
        could not show."""
        api = big_block(tmp_path, [0.5, 1.5], "float64")
        body = get(api, "/api/value-plan", name="Big", at="[0]", raw=sent).body
        assert [change["operations"] for change in body["changes"]] == [
            [
                {
                    "op": "set",
                    "pointer": "component.interface[0].definition.init[0]",
                    "raw": written,
                }
            ]
        ]


def wide_limits(
    tmp_path: Path, datatype: str = "uint64", low: int = 0, high: int = 2**64 - 1
) -> Api:
    """A project of one variable, ``Speed``, of ``datatype``, stating the limits ``low`` and
    ``high`` - written as their own digits, so a bound past 2^53 reaches the file exactly - and of
    one scalar type, ``Wide_t``, of the same datatype and limits."""
    limits = {"min": low, "max": high}
    return opened(
        tmp_path,
        {
            "p.ddd.json": project("P", "a.ddd.json"),
            "a.ddd.json": component(
                "A",
                declare("output", "Speed", datatype, limits=limits),
                types=[scalar_type("Wide_t", datatype=datatype, limits=limits)],
            ),
        },
    )


LIMIT_AT_OR_PAST: Final = (
    "{value} is at or past {side}2^53, where the page cannot hold every whole number exactly, so "
    "no limit of a {datatype} is set to it here"
)
"""The server's refusal of a 64 bit integer's limit."""


class TestALimitPastWhatADoubleHolds:
    """The limits fields send what the page holds, a double: a range typed past 2^53 reached
    ``/api/settle`` as another, and the variable's own ``18446744073709551615``, pre-filled as
    ``18446744073709552000``, came back with whatever bound was edited beside it - a file that would
    not load, over a number nobody typed. A 64 bit integer takes no limit at or past 2^53 from the
    page, as it takes no value there (``_acceptable``), and a type's limits are refused alike."""

    @pytest.mark.parametrize(
        ("datatype", "sent", "value", "side"),
        [
            pytest.param(
                "uint64", '{ "min": 0, "max": 9007199254740992 }', 9007199254740992, "", id="2^53"
            ),
            pytest.param(
                "uint64",
                '{ "min": 1, "max": 18446744073709552000 }',
                18446744073709552000,
                "",
                id="the-most-a-uint64-holds-pre-filled-as-a-double",
            ),
            pytest.param(
                "sint64",
                '{ "min": -9007199254740992, "max": 0 }',
                -9007199254740992,
                "-",
                id="minus-2^53",
            ),
        ],
    )
    def test_a_variable_is_refused_a_limit_at_or_past_2_53(
        self, tmp_path: Path, datatype: str, sent: str, value: int, side: str
    ) -> None:
        api = wide_limits(tmp_path, datatype, low=-1 if datatype == "sint64" else 0)
        before = contents(tmp_path)
        said = LIMIT_AT_OR_PAST.format(value=value, side=side, datatype=datatype)
        assert get(api, "/api/settle", name="Speed", key="limits", raw=sent) == Reply(
            409, {"error": "invalid", "message": said}
        )
        assert contents(tmp_path) == before

    @pytest.mark.parametrize(
        ("route", "query"),
        [
            pytest.param("/api/settle", {"name": "Speed", "key": "limits"}, id="a-variable"),
            pytest.param(
                "/api/type-plan",
                {"action": "set", "name": "Wide_t", "key": "limits"},
                id="a-type",
            ),
        ],
    )
    def test_a_bound_written_as_a_float_is_weighed_as_any_other(
        self, tmp_path: Path, route: str, query: dict[str, str]
    ) -> None:
        """A 1e21 sent as the page spells it, an exponent, is weighed as its whole number's digits
        are, and refused, where a check that let the exponent's spelling by would plan the range."""
        api = wide_limits(tmp_path)
        before = contents(tmp_path)
        said = LIMIT_AT_OR_PAST.format(value="1e+21", side="", datatype="uint64")
        assert get(api, route, **query, raw='{ "min": 0, "max": 1e+21 }') == Reply(
            409, {"error": "invalid", "message": said}
        )
        assert contents(tmp_path) == before

    def test_a_variable_takes_a_limit_short_of_2_53_as_it_is_written(self, tmp_path: Path) -> None:
        api = wide_limits(tmp_path)
        sent = '{ "min": 0, "max": 9007199254740991 }'
        body = get(api, "/api/settle", name="Speed", key="limits", raw=sent).body
        assert body["unloadable"] == []
        assert [hunk["after"] for change in body["changes"] for hunk in change["hunks"]] == [
            [f'          "limits": {sent}']
        ]

    def test_a_float_takes_a_whole_limit_past_2_53(self, tmp_path: Path) -> None:
        """A float holds the double the page sends, so its limit is no 64 bit integer's."""
        api = wide_limits(tmp_path, "float64", high=1)
        sent = '{ "min": 0, "max": 10000000000000000000 }'
        reply = get(api, "/api/settle", name="Speed", key="limits", raw=sent)
        assert (reply.status, reply.body["unloadable"]) == (200, [])

    def test_a_type_is_refused_a_limit_at_or_past_2_53(self, tmp_path: Path) -> None:
        api = wide_limits(tmp_path)
        before = contents(tmp_path)
        sent = '{ "min": 0, "max": 9007199254740992 }'
        said = LIMIT_AT_OR_PAST.format(value=9007199254740992, side="", datatype="uint64")
        assert get(
            api, "/api/type-plan", action="set", name="Wide_t", key="limits", raw=sent
        ) == Reply(409, {"error": "invalid", "message": said})
        assert contents(tmp_path) == before

    def test_a_name_no_type_has_is_refused_as_the_plan_refuses_it(self, tmp_path: Path) -> None:
        api = wide_limits(tmp_path)
        sent = '{ "min": 0, "max": 9007199254740992 }'
        reply = get(api, "/api/type-plan", action="set", name="Nope", key="limits", raw=sent)
        assert (reply.status, reply.body["error"]) == (404, "not-found")

    def test_a_range_that_is_no_object_is_left_to_the_models(self, tmp_path: Path) -> None:
        """No bound to weigh: the settlement plans it, and says which declaration it leaves
        unable to load, as for any value the reader chose."""
        api = wide_limits(tmp_path)
        body = get(api, "/api/settle", name="Speed", key="limits", raw="5").body
        assert len(body["unloadable"]) == 1

    def test_a_type_takes_a_limit_short_of_2_53(self, tmp_path: Path) -> None:
        api = wide_limits(tmp_path)
        sent = '{ "min": 0, "max": 9007199254740991 }'
        reply = get(api, "/api/type-plan", action="set", name="Wide_t", key="limits", raw=sent)
        assert reply.status == 200
        assert [op["raw"] for change in reply.body["changes"] for op in change["operations"]] == [
            sent
        ]


# The four shapes an entry of the root's includes takes, in one list: a literal naming a file, a
# pattern matching two, a plain path naming no file and a pattern matching none. The last two carry
# the findings filed at the entry itself - `file-not-found` and `include-empty` - and the first
# names a file with a finding of its own, `empty-vocabulary`, which is the file's and not its row's.
ENTRIES_OF_EVERY_SHAPE = {
    "p.ddd.json": project(
        "P", "units.ddd.json", "sensors/*.ddd.json", "missing.ddd.json", "nothing/*.ddd.json"
    ),
    "units.ddd.json": {"units": []},
    "sensors/b.ddd.json": component("B"),
    "sensors/a.ddd.json": component("A"),
}

# A root that loads, its first entry an empty vocabulary and its second a pattern matching no file:
# both findings the Files tab gives a row to, on files the analysis loaded, so both have a route.
FINDINGS_ABOUT_FILES = {
    "p.ddd.json": project("P", "units.ddd.json", "nothing/*.ddd.json"),
    "units.ddd.json": {"units": []},
}


class TestTheFilesTab:
    """``GET /api/files``: the root's includes, one row per entry, as the loader reads them."""

    def test_each_entry_is_listed_in_order_with_what_it_brings(self, tmp_path: Path) -> None:
        api = opened(tmp_path, ENTRIES_OF_EVERY_SHAPE)
        reply = get(api, "/api/files")
        assert reply == Reply(
            200,
            {
                "revision": 1,
                "project": posix(tmp_path, "p.ddd.json"),
                "entries": [
                    {
                        "index": 0,
                        "entry": "units.ddd.json",
                        "names": True,
                        "key": posix(tmp_path, "units.ddd.json"),
                        "files": [posix(tmp_path, "units.ddd.json")],
                        "findings": 0,
                    },
                    {
                        "index": 1,
                        "entry": "sensors/*.ddd.json",
                        "names": False,
                        "key": posix(tmp_path, "sensors/*.ddd.json"),
                        "files": [
                            posix(tmp_path, "sensors/a.ddd.json"),
                            posix(tmp_path, "sensors/b.ddd.json"),
                        ],
                        "findings": 0,
                    },
                    {
                        "index": 2,
                        "entry": "missing.ddd.json",
                        "names": False,
                        "key": posix(tmp_path, "missing.ddd.json"),
                        "files": [],
                        "findings": 1,
                    },
                    {
                        "index": 3,
                        "entry": "nothing/*.ddd.json",
                        "names": False,
                        "key": posix(tmp_path, "nothing/*.ddd.json"),
                        "files": [],
                        "findings": 1,
                    },
                ],
                "creatable": ["component", "types", "units", "constants", "sections", "rasters"],
            },
        )

    def test_a_row_counts_the_findings_at_its_entry_and_its_file_keeps_its_own(
        self, tmp_path: Path
    ) -> None:
        """Which finding each count is: the two rows naming nothing carry the two findings filed
        at their own entries, and the vocabulary's `empty-vocabulary` is counted on its file in
        `State.files`, never again on the row naming it."""
        api = opened(tmp_path, ENTRIES_OF_EVERY_SHAPE)
        at_entries = {
            (finding["check"], finding["pointer"])
            for finding in every_finding(api)
            if finding["file"] == posix(tmp_path, "p.ddd.json")
        }
        assert at_entries == {
            ("file-not-found", "project.includes[2]"),
            ("include-empty", "project.includes[3]"),
        }
        files = {file["path"]: file for file in get(api, "/api/state").body["files"]}
        assert files[posix(tmp_path, "units.ddd.json")]["findings"] == {
            "error": 0,
            "warning": 0,
            "info": 1,
        }
        counts = [entry["findings"] for entry in get(api, "/api/files").body["entries"]]
        assert counts == [0, 0, 1, 1]

    def test_a_finding_at_an_entry_of_a_sub_project_is_not_the_root_s(self, tmp_path: Path) -> None:
        """The sub-project's own first entry matches nothing, and the finding sits at its
        `project.includes[0]` - the same pointer as the root's first entry, on another file."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "sub/project.ddd.json", "a.ddd.json"),
                "sub/project.ddd.json": project("Sub", "nothing/*.ddd.json"),
                "a.ddd.json": component("A"),
            },
        )
        filed = [
            (finding["file"], finding["check"], finding["pointer"])
            for finding in every_finding(api)
        ]
        assert filed == [
            (posix(tmp_path, "sub/project.ddd.json"), "include-empty", "project.includes[0]")
        ]
        counts = [entry["findings"] for entry in get(api, "/api/files").body["entries"]]
        assert counts == [0, 0]

    def test_a_finding_at_an_entry_is_counted_whatever_its_severity(self, tmp_path: Path) -> None:
        """A build may lower `include-empty` to a warning; the row carries it all the same, as a
        file's three counts together carry every finding filed on it."""
        from conftest import build_record

        write_tree(tmp_path, FINDINGS_ABOUT_FILES)
        build_record(tmp_path, tmp_path / "p.ddd.json", severity=["include-empty=warning"])
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        api = Api(session, tmp_path / "p.ddd.json", wait_seconds=0.05)
        at_entries = [
            (finding["check"], finding["severity"], finding["pointer"])
            for finding in every_finding(api)
            if finding["file"] == posix(tmp_path, "p.ddd.json")
        ]
        assert at_entries == [("include-empty", "warning", "project.includes[1]")]
        counts = [entry["findings"] for entry in get(api, "/api/files").body["entries"]]
        assert counts == [0, 1]

    def test_a_root_failing_its_schema_lists_files_the_analysis_never_read(
        self, tmp_path: Path
    ) -> None:
        """A schema error in the root stops its read before its includes, so no file they bring
        is among `State.files`, while the entries, read off the description, still name them."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "lib/*.ddd.json", colour="red"),
                "a.ddd.json": component("A"),
                "lib/l.ddd.json": component("L"),
            },
        )
        read = {file["path"] for file in get(api, "/api/state").body["files"]}
        assert read == {posix(tmp_path, "p.ddd.json")}
        listed = [
            file for entry in get(api, "/api/files").body["entries"] for file in entry["files"]
        ]
        assert listed == [posix(tmp_path, "a.ddd.json"), posix(tmp_path, "lib/l.ddd.json")]

    def test_what_can_be_created_is_the_plans_own_list(self, tmp_path: Path) -> None:
        """Sent rather than restated on the page, where a second copy could drift from the server's
        with nothing to catch it."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        body = get(api, "/api/files").body
        assert body["creatable"] == list(CREATABLE)
        assert [
            (entry["entry"], entry["names"], entry["findings"]) for entry in body["entries"]
        ] == [
            ("units.ddd.json", True, 0),
            ("sections.ddd.json", True, 0),
            ("constants.ddd.json", True, 0),
            ("rasters.ddd.json", True, 0),
            ("pump.ddd.json", True, 0),
        ]

    def test_a_finding_about_an_entry_or_a_file_leads_to_its_row(self, tmp_path: Path) -> None:
        """What `route_of` names is what a row is keyed by, read through both endpoints the page
        joins: the pattern's `include-empty` to the pattern's row, the vocabulary's
        `empty-vocabulary` to its own."""
        api = opened(tmp_path, FINDINGS_ABOUT_FILES)
        routes = {finding["check"]: finding["route"] for finding in every_finding(api)}
        keys = [entry["key"] for entry in get(api, "/api/files").body["entries"]]
        assert routes == {
            "include-empty": {"kind": "file", "name": keys[1]},
            "empty-vocabulary": {"kind": "file", "name": keys[0]},
        }

    def test_a_missing_file_s_finding_leads_nowhere_and_the_description_beside_it_loaded(
        self, tmp_path: Path
    ) -> None:
        """`file-not-found` leads nowhere: its row is reached by the tab, not by a link. The file
        that did not load is the one it names, so the description carrying it loaded, and the
        `include-empty` beside it leads to its own row."""
        api = opened(tmp_path, ENTRIES_OF_EVERY_SHAPE)
        routes = {
            finding["check"]: finding["route"]
            for finding in every_finding(api)
            if finding["file"] == posix(tmp_path, "p.ddd.json")
        }
        keys = [entry["key"] for entry in get(api, "/api/files").body["entries"]]
        assert routes == {
            "file-not-found": None,
            "include-empty": {"kind": "file", "name": keys[3]},
        }

    def test_the_files_need_an_open_project(self, root: Path) -> None:
        reply = get(Api(Session(root)), "/api/files")
        assert (reply.status, reply.body["error"]) == (409, "no-project")


def files_plan(api: Api, action: str, **query: str) -> Reply:
    """``GET /api/files-plan`` as the page asks it."""
    return get(api, "/api/files-plan", action=action, **query)


def refused(reply: Reply) -> tuple[int, str, str]:
    """A refusal as the page receives it: its status, its code and its whole sentence."""
    return reply.status, reply.body["error"], reply.body["message"]


def written(preview: dict[str, Any], file: Path) -> str:
    """What a preview's change of ``file`` writes: the text of the one ``set`` creating it."""
    change = next(change for change in preview["changes"] if change["file"] == file.as_posix())
    [operation] = change["operations"]
    return operation["raw"]


def errors_in(api: Api) -> list[tuple[str, str, str]]:
    """Every error the open project reports now, by file name, check and message."""
    return [
        (Path(finding["file"]).name, finding["check"], finding["message"])
        for finding in every_finding(api)
        if finding["severity"] == "error"
    ]


def vocabulary_below(tmp_path: Path) -> Api:
    """``examples/vocabulary`` included as a sub-project by a root with no units file of its own,
    ``Device``: its only units file, and its only component, ``Pump``, are the sub-project's."""
    shutil.copytree(EXAMPLES / "vocabulary", tmp_path / "vocabulary")
    return opened(tmp_path, {"p.ddd.json": project("Device", "vocabulary/project.ddd.json")})


# A root with a literal entry and a pattern, and beside them files a reader might add: one bringing
# an error - it reads what nothing writes - one bringing none, and three the loader recognises no
# kind in: json that is no description, a half-saved file, and a plugin's python.
ADDABLE = {
    "p.ddd.json": project("P", "a.ddd.json", "lib/*.ddd.json"),
    "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
    "lib/l.ddd.json": component("L", declare("input", "Speed", unit="rpm")),
    "b.ddd.json": component("B", declare("input", "Torque", unit="Nm")),
    "c.ddd.json": component("C", declare("input", "Speed", unit="rpm")),
    "notes.json": {"title": "not a description"},
    "half.ddd.json": '{"component": {"name": "H',
    "tool.py": "print('a plugin')\n",
}

# A component reading what the one file writing it would write, that file - in a directory of
# its own - saved half-edited: the project is not analysed, and removing the broken file would
# leave `missing-producer` if judged.
READER_OF_A_BROKEN_WRITER = {
    "p.ddd.json": project("P", "a.ddd.json", "lib/b.ddd.json"),
    "a.ddd.json": component("A", declare("input", "Speed", unit="rpm")),
    "lib/b.ddd.json": json.dumps(component("B", declare("output", "Speed")), indent=2)[:60],
}

# A reader of three variables, each written by a component that a pattern in a directory of its
# own brings in: one in `lib`, two in `sensors`.
WRITERS_IN_DIRECTORIES = {
    "p.ddd.json": project("P", "a.ddd.json", "lib/*.ddd.json", "sensors/*.ddd.json"),
    "a.ddd.json": component(
        "A",
        declare("input", "Speed", unit="rpm"),
        declare("input", "Torque", unit="Nm"),
        declare("input", "Flow", unit="l/min"),
    ),
    "lib/speed.ddd.json": component("S", declare("output", "Speed", unit="rpm")),
    "sensors/torque.ddd.json": component("T", declare("output", "Torque", unit="Nm")),
    "sensors/flow.ddd.json": component("F", declare("output", "Flow", unit="l/min")),
}

# A root whose pattern will match a file created once the revision is analysed, beside a file
# nothing uses and one it could add.
PATTERN_OVER_A_DIRECTORY = {
    "p.ddd.json": project("P", "a.ddd.json", "lib/*.ddd.json", "spare.ddd.json"),
    "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
    "lib/l.ddd.json": component("L", declare("input", "Speed", unit="rpm")),
    "spare.ddd.json": component("Spare"),
    "c.ddd.json": component("C"),
}

NEW_READER = component("N", declare("input", "Torque", unit="Nm"))
"""A component saved into a matched directory after the analysis, reading what nothing writes:
judged against a revision that never read it, its error read as the change's."""

APPEARED = (
    "new.ddd.json appeared since the project was analysed, so the change cannot be judged until "
    "the project is analysed again"
)

NO_KIND = (
    "is no kind of file a project includes: it cannot be read as json, or its top level holds "
    "none of project, component, types, units, sections, constants and rasters"
)

UNJUDGED_ADDING = (
    "not every analysis of this project ran to its end, so what adding c.ddd.json brings cannot "
    "be judged"
)
"""What an add to READER_OF_A_BROKEN_WRITER is answered with: nothing brought, and why."""

UNJUDGED_REMOVING = (
    "not every analysis of this project ran to its end, so what removing lib/b.ddd.json leaves "
    "cannot be judged"
)
"""What removing READER_OF_A_BROKEN_WRITER's broken writer is answered with: allowed, and why
unjudged - the file named as the includes spell it, from the description's directory."""


class TestAFilesPlanRequest:
    """What ``GET /api/files-plan`` takes, before any plan is asked for."""

    @pytest.mark.parametrize("action", ["", "rename"])
    def test_an_action_it_does_not_take_is_a_bad_request(self, api: Api, action: str) -> None:
        assert refused(files_plan(api, action)) == (
            400,
            "bad-request",
            "files-plan takes ?action= one of create, add, remove",
        )

    @pytest.mark.parametrize(
        ("action", "query", "says"),
        [
            pytest.param(
                "create", {"name": "sizes"}, "create takes ?kind= and ?name=", id="no kind"
            ),
            pytest.param(
                "create",
                {"kind": "types", "name": ""},
                "create takes ?kind= and ?name=",
                id="no name",
            ),
            pytest.param("add", {}, "add takes ?path=", id="add, no path"),
            pytest.param("add", {"path": ""}, "add takes ?path=", id="add, an empty path"),
            pytest.param("remove", {}, "remove takes ?path=", id="remove, no path"),
        ],
    )
    def test_a_parameter_missing_or_empty_is_a_bad_request(
        self, api: Api, action: str, query: dict[str, str], says: str
    ) -> None:
        assert refused(files_plan(api, action, **query)) == (400, "bad-request", says)

    @pytest.mark.parametrize("path", ["a.ddd.json", "../p/a.ddd.json"])
    def test_a_key_to_remove_that_is_not_absolute_is_a_bad_request(
        self, api: Api, path: str
    ) -> None:
        """A row's key is absolute. Read against the server's own working directory, a relative
        one named another file, and the refusal said no entry names a file one names."""
        assert refused(files_plan(api, "remove", path=path)) == (
            400,
            "bad-request",
            f"remove takes ?path= as a row's key, which is absolute, and '{path}' is not",
        )

    def test_a_plan_needs_an_open_project(self, root: Path) -> None:
        reply = files_plan(Api(Session(root)), "remove", path=posix(root, "a.ddd.json"))
        assert (reply.status, reply.body["error"]) == (409, "no-project")

    def test_a_files_plan_the_engine_refuses_is_a_refusal_the_page_can_act_on(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The same pattern as every other plan endpoint's, over this handler's own call to
        `previewed`."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")

        def refuse(*_: object) -> None:
            raise EditError(UNVERIFIED, "does not read back")

        monkeypatch.setattr("ddd.gui.api.previewed", refuse)
        reply = files_plan(api, "create", kind="types", name="more")
        assert (reply.status, reply.body["error"]) == (409, "unverified")


class TestCreatingAFile:
    """``create``: a new file beside the description, appended to its includes in one edit."""

    def test_a_vocabulary_file_is_previewed_declaring_nothing(self, tmp_path: Path) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        described = root / "project.ddd.json"
        reply = files_plan(api, "create", kind="constants", name="limits")
        assert reply == Reply(
            200,
            {
                "revision": 1,
                "changes": [
                    {
                        "file": posix(root, "limits.ddd.json"),
                        "fingerprint": None,
                        "operations": [
                            {"op": "set", "pointer": "", "raw": '{\n  "constants": []\n}\n'}
                        ],
                        "hunks": [
                            {
                                "line": 1,
                                "before": [],
                                "after": ["{", '  "constants": []', "}"],
                            }
                        ],
                    },
                    {
                        "file": posix(root, "project.ddd.json"),
                        "fingerprint": fingerprint(described.read_bytes()),
                        "operations": [
                            {
                                "op": "insert",
                                "pointer": "project.includes[5]",
                                "raw": '"limits.ddd.json"',
                            }
                        ],
                        "hunks": [
                            {
                                "line": 11,
                                "before": ['      "pump.ddd.json"'],
                                "after": ['      "pump.ddd.json",', '      "limits.ddd.json"'],
                            }
                        ],
                    },
                ],
                "unjudged": None,
                "brings": [],
                "kept_by": None,
                "appended": {
                    "index": 5,
                    "entry": "limits.ddd.json",
                    "names": True,
                    "key": posix(root, "limits.ddd.json"),
                    "files": [posix(root, "limits.ddd.json")],
                    "findings": 0,
                },
                "removed": None,
            },
        )

    def test_a_first_units_file_lists_every_unit_the_project_states(self, tmp_path: Path) -> None:
        """No units file anywhere in the tree: the file created opts the project in, so it lists
        what the project states rather than making each of them `unknown-unit`."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component(
                    "A", declare("output", "Speed", unit="rpm"), declare("local", "Load", unit="%")
                ),
            },
        )
        preview = files_plan(api, "create", kind="units", name="units").body
        assert written(preview, (tmp_path / "units.ddd.json").resolve()) == (
            '{\n  "units": [\n    { "unit": "%", "description": "" },\n'
            '    { "unit": "rpm", "description": "" }\n  ]\n}\n'
        )

    def test_a_units_file_of_a_project_a_sub_project_opted_in_is_created_empty(
        self, tmp_path: Path
    ) -> None:
        """Whether a units file is the first is asked of every file of the tree, not of the
        root's own includes: listing the sub-project's four units again in a root file would fail
        the project with a `duplicate-unit` for each. Applied, and the project read again."""
        api = vocabulary_below(tmp_path)
        before = errors_in(api)
        preview = files_plan(api, "create", kind="units", name="units").body
        assert written(preview, (tmp_path / "units.ddd.json").resolve()) == '{\n  "units": []\n}\n'
        assert applied(api, preview).status == 200
        assert (tmp_path / "units.ddd.json").read_text(encoding="utf-8") == (
            '{\n  "units": []\n}\n'
        )
        assert errors_in(api) == before == []

    def test_a_component_is_refused_the_name_of_a_sub_project_s_but_for_its_case(
        self, tmp_path: Path
    ) -> None:
        """Every component of the tree takes its name, a sub-project's among them."""
        api = vocabulary_below(tmp_path)
        assert refused(
            files_plan(api, "create", kind="component", name="pump", component="pump")
        ) == (
            409,
            "invalid",
            "this project has a component called 'Pump' already, and 'pump' differs from it only "
            "in upper and lower case, so the two would ask for the same generated header",
        )

    def test_a_component_that_did_not_load_still_takes_its_name(self, tmp_path: Path) -> None:
        """Its name read off the file, since it clashes the moment the file is fixed; and a
        component naming itself nothing takes no name at all, so that a name no component has is
        compared, case folded, with the names there are and nothing else."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "broken.ddd.json", "nameless.ddd.json"),
                "broken.ddd.json": {"component": {"name": "Broken", "interface": 3}},
                "nameless.ddd.json": {"component": {"interface": []}},
            },
        )
        assert refused(
            files_plan(api, "create", kind="component", name="other", component="Broken")
        ) == (409, "invalid", "this project has a component called 'Broken' already")
        reply = files_plan(api, "create", kind="component", name="fresh", component="Fresh")
        assert reply.status == 200

    def test_the_project_s_own_name_is_no_component_s(self, tmp_path: Path) -> None:
        """A description's name is no component's: only a component takes one from a new
        component. Measured, a component named as its project passes `ddd check`."""
        api = vocabulary_below(tmp_path)
        reply = files_plan(api, "create", kind="component", name="device", component="Device")
        assert reply.status == 200

    @pytest.mark.parametrize(
        ("query", "says"),
        [
            pytest.param(
                {"kind": "project", "name": "sub"},
                "no file of kind 'project' can be created here; the kinds that can are component, "
                "types, units, constants, sections and rasters",
                id="a kind",
            ),
            pytest.param(
                {"kind": "types", "name": "a.b"},
                "'a.b' cannot name a new file: a name is one or more of the letters a to z and A "
                "to Z, the digits 0 to 9, '_' and '-', and .ddd.json is added to it",
                id="a name",
            ),
            pytest.param(
                {"kind": "types", "name": "units"},
                "units.ddd.json is there already, beside project.ddd.json",
                id="a file there already",
            ),
            pytest.param(
                {"kind": "component", "name": "motor"},
                "a new component needs a name, besides its file's",
                id="no component's name",
            ),
            pytest.param(
                {"kind": "component", "name": "motor", "component": ""},
                "a new component needs a name, besides its file's",
                id="an empty component's name",
            ),
            pytest.param(
                {"kind": "component", "name": "motor", "component": "2Motor"},
                "'2Motor' cannot name a component, not being a usable c identifier",
                id="no c identifier",
            ),
            pytest.param(
                {"kind": "component", "name": "motor", "component": "int"},
                "'int' cannot name a component, being reserved by c or by a header DDD generates",
                id="a reserved name",
            ),
            pytest.param(
                {"kind": "component", "name": "motor", "component": "Pump"},
                "this project has a component called 'Pump' already",
                id="a component's name taken",
            ),
        ],
    )
    def test_a_refused_creation_says_why(
        self, tmp_path: Path, query: dict[str, str], says: str
    ) -> None:
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        assert refused(files_plan(api, "create", **query)) == (409, "invalid", says)

    def test_the_longest_name_a_file_can_be_created_under_is_planned_and_written(
        self, tmp_path: Path
    ) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        name = "n" * (longest_name_in(root) - len(".ddd.json"))
        preview = files_plan(api, "create", kind="constants", name=name).body
        assert applied(api, preview, "a constants file created").status == 200
        assert (root / f"{name}.ddd.json").is_file()

    @pytest.mark.parametrize(
        "letters", [226, 300], ids=["a-byte-longer", "longer-than-a-file-system-takes"]
    )
    def test_a_longer_name_is_refused_before_the_disk_is_asked_about_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, letters: int
    ) -> None:
        """The plan's own refusal, in the edit's words: a name of 247 letters or more, past what
        a file system takes once ``.ddd.json`` is added, made python 3.12's own ``Path.exists``
        raise on Linux, answered ``500``."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        asked = asked_about(monkeypatch, f"{'n' * letters}.ddd.json")
        assert refused(files_plan(api, "create", kind="constants", name="n" * letters)) == (
            409,
            "invalid",
            too_long(f"{'n' * letters}.ddd.json", letters + len(".ddd.json")),
        )
        assert asked == []

    @pytest.mark.parametrize(
        ("name", "device"),
        [("COM1", "COM1"), ("con", "CON"), ("Nul", "NUL"), ("lpt9", "LPT9"), ("prn", "PRN")],
    )
    def test_a_name_windows_keeps_for_a_device_is_refused_before_the_disk_is_asked_about_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, device: str
    ) -> None:
        """The edit's own refusal, on every system: :data:`~ddd.file_plans.FILE_NAME` takes
        ``COM1`` and the rest, letters and digits, and Windows opens the device for them."""
        api, _ = copied(tmp_path, "vocabulary", "project.ddd.json")
        asked = asked_about(monkeypatch, f"{name}.ddd.json")
        assert refused(files_plan(api, "create", kind="constants", name=name)) == (
            409,
            "invalid",
            a_device(f"{name}.ddd.json", device),
        )
        assert asked == []

    def test_a_first_units_file_is_refused_while_a_file_did_not_load(self, tmp_path: Path) -> None:
        api = opened(tmp_path, HALF_SAVED)
        assert refused(files_plan(api, "create", kind="units", name="units")) == (
            409,
            "unreadable",
            "b.ddd.json did not load, so a first units file could not list every unit in use",
        )

    def test_a_file_created_where_a_pattern_matches_its_name_is_applied_and_read(
        self, tmp_path: Path
    ) -> None:
        """The new file is appended by its own name although the pattern reaches it: an edit may
        create a file only where an entry names it. Applied through the edit a page posts, and
        the project read again: listed twice, read once, and passing."""
        api = opened(
            tmp_path,
            {"p.ddd.json": project("P", "*.ddd.json"), "a.ddd.json": component("A")},
        )
        preview = files_plan(api, "create", kind="component", name="extra", component="Extra")
        assert preview.status == 200
        assert applied(api, preview.body).status == 200
        described = json.loads((tmp_path / "p.ddd.json").read_text(encoding="utf-8"))
        assert described["project"]["includes"] == ["*.ddd.json", "extra.ddd.json"]
        assert json.loads((tmp_path / "extra.ddd.json").read_text(encoding="utf-8")) == {
            "component": {"name": "Extra", "interface": []}
        }
        assert errors_in(api) == []
        assert posix(tmp_path, "extra.ddd.json") in {
            file["path"] for file in get(api, "/api/state").body["files"]
        }


class TestAddingAFile:
    """``add``: an existing file appended to the includes as written, and the errors it is
    counted to bring - previewed, never refused by the analysis."""

    def test_an_added_owner_turning_a_readers_disagreement_leaves_it_unlisted(
        self, tmp_path: Path
    ) -> None:
        """The cost of counting per place, an add's as a removal's: `W2` writes `X` as `uint32`
        in `Nm` and `R` reads it as `uint32` in `rpm`, a `definition-mismatch` with `W2` over its
        unit, on `R`. Added, `W1` writes it as `uint16` in `rpm` and owns it, its name sorting
        first, and `R`'s disagreement becomes one with `W1` over its datatype at the same place:
        counted as the one `R` has, it is not listed, while the writers' conflict and `W2`'s
        disagreement with `W1` are. Applied, the project reports it. The answer asserted is the
        one given."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "w2.ddd.json", "r.ddd.json"),
                "w1.ddd.json": component("W1", declare("output", "X", "uint16", unit="rpm")),
                "w2.ddd.json": component("W2", declare("output", "X", "uint32", unit="Nm")),
                "r.ddd.json": component("R", declare("input", "X", "uint32", unit="rpm")),
            },
        )
        reply = files_plan(api, "add", path="w1.ddd.json")
        assert reply.body["unjudged"] is None
        assert [
            (Path(brought["file"]).name, brought["check"], brought["message"])
            for brought in reply.body["brings"]
        ] == [
            (
                "w1.ddd.json",
                "multiple-producers",
                "'X' is written by component 'W1' and by component 'W2'; exactly one writer is "
                "allowed",
            ),
            (
                "w2.ddd.json",
                "definition-mismatch",
                "'X' is declared differently by component 'W2' than by 'W1' (datatype: uint32 != "
                "uint16, unit: 'Nm' != 'rpm')",
            ),
        ]
        assert applied(api, reply.body).status == 200
        assert (
            "r.ddd.json",
            "definition-mismatch",
            "'X' is declared differently by component 'R' than by 'W1' (datatype: uint32 != "
            "uint16)",
        ) in errors_in(api)

    def test_an_absolute_path_is_appended_relative_to_the_description(self, tmp_path: Path) -> None:
        """A path need not be typed from the description's directory: one inside what is served
        may be absolute, and is appended relative to it, as ``/`` writes it - an absolute entry
        names the file on this machine alone."""
        api = opened(tmp_path, ADDABLE)
        typed = posix(tmp_path, "c.ddd.json")
        reply = files_plan(api, "add", path=typed)
        assert (reply.status, reply.body["unjudged"], reply.body["brings"]) == (200, None, [])
        assert reply.body["changes"][0]["operations"] == [
            {"op": "insert", "pointer": "project.includes[2]", "raw": '"c.ddd.json"'}
        ]

    def test_a_file_is_appended_with_the_errors_it_would_bring(self, tmp_path: Path) -> None:
        api = opened(tmp_path, ADDABLE)
        described = tmp_path / "p.ddd.json"
        reply = files_plan(api, "add", path="b.ddd.json")
        assert reply == Reply(
            200,
            {
                "revision": 1,
                "changes": [
                    {
                        "file": posix(tmp_path, "p.ddd.json"),
                        "fingerprint": fingerprint(described.read_bytes()),
                        "operations": [
                            {
                                "op": "insert",
                                "pointer": "project.includes[2]",
                                "raw": '"b.ddd.json"',
                            }
                        ],
                        "hunks": [
                            {
                                "line": 6,
                                "before": ['      "lib/*.ddd.json"'],
                                "after": ['      "lib/*.ddd.json",', '      "b.ddd.json"'],
                            }
                        ],
                    }
                ],
                "unjudged": None,
                "brings": [
                    {
                        "file": posix(tmp_path, "b.ddd.json"),
                        "check": "missing-producer",
                        "message": "'Torque' is read by component 'B' but no component declares "
                        "it as output",
                    }
                ],
                "kept_by": None,
                "appended": {
                    "index": 2,
                    "entry": "b.ddd.json",
                    "names": True,
                    "key": posix(tmp_path, "b.ddd.json"),
                    "files": [posix(tmp_path, "b.ddd.json")],
                    "findings": 0,
                },
                "removed": None,
            },
        )

    def test_an_error_of_a_file_s_text_is_told_with_its_place(self, tmp_path: Path) -> None:
        """Its words are of a key or of a line that they do not name, and the page has the file
        beside them and no more: "Field required" was all that it said."""
        broken = component("B", declare("output", "Torque", unit="Nm"))
        del broken["component"]["interface"][0]["definition"]["kind"]
        files = {
            **ADDABLE,
            "b.ddd.json": broken,
            "q/q.ddd.json": project("Q", "half.ddd.json", "gone.ddd.json", "../lib/l.ddd.json"),
            "q/half.ddd.json": "{\n  nope",
        }
        api = opened(tmp_path, files)

        def brought(path: str) -> list[tuple[str, str, str]]:
            reply = files_plan(api, "add", path=path)
            return [(one["file"], one["check"], one["message"]) for one in reply.body["brings"]]

        assert brought("b.ddd.json") == [
            (
                posix(tmp_path, "b.ddd.json"),
                "schema",
                "component.interface[0].definition.kind: Field required",
            )
        ]
        assert brought("q/q.ddd.json") == [
            (
                posix(tmp_path, "q/half.ddd.json"),
                "json-syntax",
                "line 2, column 3: Expecting property name enclosed in double quotes",
            ),
            (
                posix(tmp_path, "q/q.ddd.json"),
                "file-not-found",
                f"project.includes[1]: file '{posix(tmp_path, 'q/gone.ddd.json')}' does not exist",
            ),
        ]

    def test_a_file_bringing_nothing_brings_nothing(self, tmp_path: Path) -> None:
        body = files_plan(opened(tmp_path, ADDABLE), "add", path="c.ddd.json").body
        assert (body["unjudged"], body["brings"], body["kept_by"]) == (None, [], None)

    @pytest.mark.parametrize(
        ("path", "status", "code", "says"),
        [
            pytest.param(
                "missing.ddd.json",
                404,
                "not-found",
                "missing.ddd.json names no file; a file not there yet is created, not added",
                id="no file",
            ),
            pytest.param(
                "n" * 300 + ".ddd.json",
                404,
                "not-found",
                f"{'n' * 300}.ddd.json names no file; a file not there yet is created, not added",
                id="a name longer than a file system takes",
            ),
            pytest.param(
                "p.ddd.json",
                409,
                "invalid",
                "p.ddd.json is this project's own description, which it cannot include",
                id="the description",
            ),
            pytest.param(
                "./a.ddd.json",
                409,
                "invalid",
                "./a.ddd.json is part of this project already, as the entry 'a.ddd.json'",
                id="an entry's file",
            ),
            pytest.param(
                "lib/l.ddd.json",
                409,
                "invalid",
                "lib/l.ddd.json is part of this project already: the pattern 'lib/*.ddd.json' "
                "brings it in",
                id="a pattern's file",
            ),
            pytest.param("notes.json", 409, "invalid", f"notes.json {NO_KIND}", id="no kind"),
            pytest.param(
                "half.ddd.json", 409, "invalid", f"half.ddd.json {NO_KIND}", id="half saved"
            ),
            pytest.param(
                "tool.py",
                409,
                "invalid",
                "tool.py is a python file, which a project names among its plugins rather than "
                "its includes",
                id="a plugin",
            ),
        ],
    )
    def test_a_refused_addition_says_why(
        self, tmp_path: Path, path: str, status: int, code: str, says: str
    ) -> None:
        assert refused(files_plan(opened(tmp_path, ADDABLE), "add", path=path)) == (
            status,
            code,
            says,
        )

    @pytest.fixture
    def served_below(self, tmp_path: Path) -> Api:
        """``ddd gui`` started in ``inside``, a description file lying one directory up."""
        write_tree(
            tmp_path,
            {
                "outside.ddd.json": component("S", declare("output", "Speed", unit="rpm")),
                "inside/p.ddd.json": project("P", "a.ddd.json"),
                "inside/a.ddd.json": component("A", declare("input", "Speed", unit="rpm")),
            },
        )
        session = Session(tmp_path / "inside")
        session.open(tmp_path / "inside" / "p.ddd.json")
        return Api(session, tmp_path / "inside" / "p.ddd.json", wait_seconds=0.05)

    @pytest.mark.parametrize("path", ["../outside.ddd.json", "../missing.ddd.json"])
    def test_a_file_outside_what_the_session_serves_is_refused_first(
        self, served_below: Api, tmp_path: Path, path: str
    ) -> None:
        """Decided by the rule every read and every edit is, so that adding and reading never
        disagree; asked before anything else, a file there or not."""
        assert refused(files_plan(served_below, "add", path=path)) == (
            409,
            "invalid",
            f"{path} lies outside what ddd gui serves, {(tmp_path / 'inside').resolve().as_posix()}"
            "; start it in a directory holding this file to add it here",
        )

    def test_a_backslash_names_what_the_slash_does_where_it_is_asked_and_where_it_is_written(
        self, tmp_path: Path
    ) -> None:
        """The path is spelled with slashes once, before the served directories are asked about
        it, the disk, and the kind of file: ``sub\\x.ddd.json`` names ``sub/x.ddd.json``, which is
        what the entry reads, and none of those was asked of another path than the one written."""
        api = opened(tmp_path, {**ADDABLE, "sub/x.ddd.json": component("X")})
        reply = files_plan(api, "add", path="sub\\x.ddd.json")
        assert reply.status == 200
        assert reply.body["changes"][0]["operations"] == [
            {"op": "insert", "pointer": "project.includes[2]", "raw": '"sub/x.ddd.json"'}
        ]

    def test_a_backslash_does_not_take_a_path_out_of_what_the_session_serves_unasked(
        self, served_below: Api, tmp_path: Path
    ) -> None:
        """A file named with the backslashes, inside what is served, and the one the slashes name,
        outside it: the entry written is the second, so the second is what is asked about."""
        (tmp_path / "inside" / "..\\outside.ddd.json").write_text(
            json.dumps(component("Z")), encoding="utf-8"
        )
        assert refused(files_plan(served_below, "add", path="..\\outside.ddd.json")) == (
            409,
            "invalid",
            f"..\\outside.ddd.json lies outside what ddd gui serves, "
            f"{(tmp_path / 'inside').resolve().as_posix()}"
            "; start it in a directory holding this file to add it here",
        )

    def test_a_dot_dot_after_a_link_is_written_as_the_file_judged_and_not_as_another(
        self, tmp_path: Path
    ) -> None:
        """``served/proj/lnk`` leads into ``served/elsewhere/sub``. Where ``..`` follows the link,
        ``lnk/../lnk3/x`` is ``served/elsewhere/lnk3/x``, which is served; read off the text
        alone it is ``proj/lnk3/x``, and ``proj/lnk3`` leads outside what is served, which is
        what a system reading ``..`` by the text, as Windows does, makes of it. On both, what is
        judged is what is written: the entry, read back by the loader, is the file asked about,
        or the path is refused."""
        write_tree(
            tmp_path,
            {
                "served/proj/p.ddd.json": project("P"),
                "served/elsewhere/lnk3/x.ddd.json": component("X"),
                "secret/x.ddd.json": component("S"),
            },
        )
        (tmp_path / "served" / "elsewhere" / "sub").mkdir()
        served = tmp_path / "served"
        directory_link(served / "proj" / "lnk", served / "elsewhere" / "sub")
        directory_link(served / "proj" / "lnk3", tmp_path / "secret")
        session = Session(served)
        session.open(served / "proj" / "p.ddd.json")
        api = Api(session, served / "proj" / "p.ddd.json", wait_seconds=0.05)
        path = (served.resolve() / "proj" / "lnk" / ".." / "lnk3" / "x.ddd.json").as_posix()
        reply = files_plan(api, "add", path=path)
        judged = resolve_path(Path(path))
        if not judged.is_relative_to(served.resolve()):
            assert refused(reply)[:2] == (409, "invalid")
            assert "lies outside what ddd gui serves" in reply.body["message"]
            return
        assert reply.status == 200
        entry = json.loads(reply.body["changes"][0]["operations"][0]["raw"])
        described = (served / "proj" / "p.ddd.json").resolve()
        assert [resolve_path(file) for file in included_files(described, entry)] == [judged]
        assert entry == "../elsewhere/lnk3/x.ddd.json"

    def test_every_refusal_of_an_add_names_the_entry_as_it_was_typed(self, tmp_path: Path) -> None:
        api = opened(tmp_path, {**ADDABLE, "sub/tool.py": "print('x')\n"})
        assert refused(files_plan(api, "add", path="sub\\missing.ddd.json")) == (
            404,
            "not-found",
            "sub\\missing.ddd.json names no file; a file not there yet is created, not added",
        )
        assert refused(files_plan(api, "add", path="sub\\tool.py"))[2].startswith(
            "sub\\tool.py is a python file"
        )

    @pytest.mark.parametrize(
        "path",
        [
            "//server/share/a.ddd.json",
            "\\\\server\\share\\a.ddd.json",
            "\\\\?\\UNC\\server\\share\\a.ddd.json",
        ],
    )
    def test_a_network_file_outside_what_it_serves_is_refused_before_anything_resolves_it(
        self, served_below: Api, tmp_path: Path, path: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """In the same words, by the query itself: resolving a network path is what would open
        it, on Windows. Spelt as strings, and ``Path.resolve`` made to fail the test if asked."""
        serves = (tmp_path / "inside").resolve().as_posix()

        def resolving(self: Path, *args: object, **kwargs: object) -> Path:
            raise AssertionError(f"{self} was resolved")

        monkeypatch.setattr(Path, "resolve", resolving)
        assert refused(files_plan(served_below, "add", path=path)) == (
            400,
            "bad-request",
            f"{path} lies outside what ddd gui serves, {serves}; start it in a directory holding "
            "this file to add it here",
        )

    def test_a_file_the_project_has_is_refused_as_such_before_its_kind(
        self, tmp_path: Path
    ) -> None:
        api = opened(
            tmp_path,
            {"p.ddd.json": project("P", "lib/*.ddd.json"), "lib/half.ddd.json": '{"component": '},
        )
        assert refused(files_plan(api, "add", path="lib/half.ddd.json")) == (
            409,
            "invalid",
            "lib/half.ddd.json is part of this project already: the pattern 'lib/*.ddd.json' "
            "brings it in",
        )

    def test_an_addition_to_a_project_not_analysed_brings_nothing_unjudged(
        self, tmp_path: Path
    ) -> None:
        api = opened(tmp_path, {**READER_OF_A_BROKEN_WRITER, "c.ddd.json": component("C")})
        body = files_plan(api, "add", path="c.ddd.json").body
        assert (body["unjudged"], body["brings"], body["kept_by"]) == (UNJUDGED_ADDING, [], None)

    def test_an_addition_is_refused_where_a_file_changed_since_the_analysis(
        self, tmp_path: Path
    ) -> None:
        """What the file brings is judged against the revision's findings, which a file saved
        since no longer says."""
        api = opened(tmp_path, ADDABLE)
        (tmp_path / "lib" / "l.ddd.json").write_text(
            json.dumps(component("L", declare("input", "Speed", unit="km/h"))), encoding="utf-8"
        )
        assert refused(files_plan(api, "add", path="c.ddd.json")) == (
            409,
            "stale",
            "l.ddd.json changed since the project was analysed, so the change cannot be judged "
            "until the project is analysed again",
        )

    def test_an_addition_is_refused_where_a_file_appeared_since_the_analysis(
        self, tmp_path: Path
    ) -> None:
        """Judged, the addition would list what the added file brings with the new file's error
        beside it, which no revision has shown: it is refused until the project is analysed
        again."""
        api = opened(tmp_path, PATTERN_OVER_A_DIRECTORY)
        write_tree(tmp_path, {"lib/new.ddd.json": NEW_READER})
        assert refused(files_plan(api, "add", path="c.ddd.json")) == (409, "stale", APPEARED)

    def test_an_addition_the_disk_refuses_is_refused_so_though_a_file_changed_since(
        self, tmp_path: Path
    ) -> None:
        """What the disk answers holds whenever it is asked; only the judgement is the revision's
        to spoil."""
        api = opened(tmp_path, ADDABLE)
        (tmp_path / "a.ddd.json").write_bytes((tmp_path / "a.ddd.json").read_bytes() + b"\n")
        assert refused(files_plan(api, "add", path="missing.ddd.json")) == (
            404,
            "not-found",
            "missing.ddd.json names no file; a file not there yet is created, not added",
        )

    def test_an_unjudged_addition_is_not_refused_for_a_file_saved_since(
        self, tmp_path: Path
    ) -> None:
        """Nothing is judged, so nothing is stale: a project not analysed is answered unjudged,
        with no refusal, whatever was saved since."""
        api = opened(tmp_path, {**READER_OF_A_BROKEN_WRITER, "c.ddd.json": component("C")})
        (tmp_path / "a.ddd.json").write_bytes((tmp_path / "a.ddd.json").read_bytes() + b"\n")
        body = files_plan(api, "add", path="c.ddd.json").body
        assert (body["unjudged"], body["brings"]) == (UNJUDGED_ADDING, [])


class TestRemovingAFile:
    """``remove``: every entry keyed by the path taken out, refused where the project without it
    would have an error more than it has now at its place."""

    def test_the_units_file_is_removed_and_the_project_read_again_checking_no_unit(
        self, tmp_path: Path
    ) -> None:
        """`pump.ddd.json` states units `units.ddd.json` declares, but a units file is what opts
        a project into checking its units: with none left no unit is checked, and nothing
        fails."""
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        described = root / "project.ddd.json"
        reply = files_plan(api, "remove", path=posix(root, "units.ddd.json"))
        assert reply == Reply(
            200,
            {
                "revision": 1,
                "changes": [
                    {
                        "file": posix(root, "project.ddd.json"),
                        "fingerprint": fingerprint(described.read_bytes()),
                        "operations": [
                            {"op": "remove", "pointer": "project.includes[0]", "raw": None}
                        ],
                        "hunks": [{"line": 7, "before": ['      "units.ddd.json",'], "after": []}],
                    }
                ],
                "unjudged": None,
                "brings": [],
                "kept_by": None,
                "appended": None,
                "removed": posix(root, "units.ddd.json"),
            },
        )
        assert applied(api, reply.body).status == 200
        assert json.loads(described.read_text(encoding="utf-8"))["project"]["includes"] == [
            "sections.ddd.json",
            "constants.ddd.json",
            "rasters.ddd.json",
            "pump.ddd.json",
        ]
        assert errors_in(api) == []

    def test_a_file_whose_declaration_is_used_is_refused_naming_the_error_it_would_leave(
        self, tmp_path: Path
    ) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        assert refused(files_plan(api, "remove", path=posix(root, "constants.ddd.json"))) == (
            409,
            "invalid",
            "removing constants.ddd.json would leave one error more than the project has now at "
            "its place, in pump.ddd.json: 'PressureTrend' is dimensioned by 'TREND_SAMPLES', "
            "which is not a constant any file of this project declares",
        )

    def test_a_file_leaving_several_errors_is_refused_naming_the_first_and_how_many(
        self, tmp_path: Path
    ) -> None:
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        assert refused(files_plan(api, "remove", path=posix(root, "sections.ddd.json"))) == (
            409,
            "invalid",
            "removing sections.ddd.json would leave 3 errors more than the project has now at "
            "their places, the first in pump.ddd.json: 'PumpSpeed' is placed in '.fast_ram', "
            "which is not a section any file of this project declares",
        )

    @pytest.mark.parametrize(
        ("pattern", "says"),
        [
            pytest.param(
                "lib/*.ddd.json",
                "removing lib/*.ddd.json would leave one error more than the project has now at "
                "its place, in a.ddd.json: 'Speed' is read by component 'A' but no component "
                "declares it as output",
                id="one error",
            ),
            pytest.param(
                "sensors/*.ddd.json",
                "removing sensors/*.ddd.json would leave 2 errors more than the project has now "
                "at their places, the first in a.ddd.json: 'Torque' is read by component 'A' but "
                "no component declares it as output",
                id="several",
            ),
        ],
    )
    def test_a_pattern_in_a_directory_is_named_as_the_includes_spell_it(
        self, tmp_path: Path, pattern: str, says: str
    ) -> None:
        """Named relative to the description's directory, as its entry is written, and not by
        its last part: `lib/*.ddd.json`, never `*.ddd.json`, which another pattern may end in."""
        api = opened(tmp_path, WRITERS_IN_DIRECTORIES)
        assert refused(files_plan(api, "remove", path=posix(tmp_path, pattern))) == (
            409,
            "invalid",
            says,
        )

    def test_a_failing_project_s_count_is_of_errors_more_at_their_places_not_a_total(
        self, tmp_path: Path
    ) -> None:
        """The project fails already, with four errors, and the writer removed reads a variable
        nothing writes. Measured: five errors once it is gone, its own leaving with it, so read as
        a total, "two errors more than it has now" would say six."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "w.ddd.json"),
                "a.ddd.json": component(
                    "A", *(declare("input", name) for name in ("X1", "X2", "X3", "Y1", "Y2"))
                ),
                "w.ddd.json": component(
                    "W", declare("output", "Y1"), declare("output", "Y2"), declare("input", "Z")
                ),
            },
        )
        assert len(errors_in(api)) == 4
        assert refused(files_plan(api, "remove", path=posix(tmp_path, "w.ddd.json"))) == (
            409,
            "invalid",
            "removing w.ddd.json would leave 2 errors more than the project has now at their "
            "places, the first in a.ddd.json: 'Y1' is read by component 'A' but no component "
            "declares it as output",
        )

    def test_a_removal_is_named_by_its_entry_as_the_includes_spell_it(self, tmp_path: Path) -> None:
        """Written through a link to a directory, the pattern is keyed by where the link leads,
        and named as it is written - not by the key, which names a pattern no entry spells."""
        write_tree(tmp_path, {"lib/w.ddd.json": component("W", declare("output", "Speed"))})
        directory_link(tmp_path / "link", tmp_path / "lib")
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "link/*.ddd.json"),
                "a.ddd.json": component("A", declare("input", "Speed")),
            },
        )
        key = get(api, "/api/files").body["entries"][1]["key"]
        assert key == posix(tmp_path, "lib/*.ddd.json")
        assert refused(files_plan(api, "remove", path=key)) == (
            409,
            "invalid",
            "removing link/*.ddd.json would leave one error more than the project has now at its "
            "place, in a.ddd.json: 'Speed' is read by component 'A' but no component declares it "
            "as output",
        )

    def test_a_file_listed_twice_is_named_by_the_first_entry_removed(self, tmp_path: Path) -> None:
        """Every entry naming the file goes, and the one the list has first names the removal."""
        api = opened(
            tmp_path,
            {
                **READER_OF_A_BROKEN_WRITER,
                "p.ddd.json": project("P", "./lib/b.ddd.json", "a.ddd.json", "lib/b.ddd.json"),
            },
        )
        body = files_plan(api, "remove", path=posix(tmp_path, "lib/b.ddd.json")).body
        assert body["unjudged"] == (
            "not every analysis of this project ran to its end, so what removing ./lib/b.ddd.json "
            "leaves cannot be judged"
        )
        assert body["changes"][0]["operations"] == [
            {"op": "remove", "pointer": "project.includes[2]", "raw": None},
            {"op": "remove", "pointer": "project.includes[0]", "raw": None},
        ]

    def test_a_file_a_pattern_pulled_in_is_refused_naming_the_pattern(self, tmp_path: Path) -> None:
        api = opened(
            tmp_path,
            {"p.ddd.json": project("P", "lib/*.ddd.json"), "lib/a.ddd.json": component("A")},
        )
        assert refused(files_plan(api, "remove", path=posix(tmp_path, "lib/a.ddd.json"))) == (
            409,
            "invalid",
            "a.ddd.json has no entry of its own: the pattern 'lib/*.ddd.json' brings it in, and "
            "only the whole pattern can be removed",
        )

    def test_a_path_no_entry_brings_in_is_not_found(self, tmp_path: Path) -> None:
        api = opened(
            tmp_path, {"p.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": component("A")}
        )
        assert refused(files_plan(api, "remove", path=posix(tmp_path, "other.ddd.json"))) == (
            404,
            "not-found",
            "no entry of p.ddd.json's includes names other.ddd.json, and none of its patterns "
            "matches it",
        )

    def test_a_key_ending_in_a_link_is_named_as_the_request_sent_it(self, tmp_path: Path) -> None:
        """Never by what it resolves to: `elsewhere`, a link among the files served, leads to
        `outside`, a directory beside them that is not served, and the refusal names only what
        the request wrote."""
        write_tree(
            tmp_path,
            {
                "served/p.ddd.json": project("P", "a.ddd.json"),
                "served/a.ddd.json": component("A"),
                "outside/secret.ddd.json": component("S"),
            },
        )
        directory_link(tmp_path / "served" / "elsewhere", tmp_path / "outside")
        session = Session(tmp_path / "served")
        session.open(tmp_path / "served" / "p.ddd.json")
        api = Api(session, tmp_path / "served" / "p.ddd.json", wait_seconds=0.05)
        sent = (tmp_path / "served" / "elsewhere").as_posix()
        assert refused(files_plan(api, "remove", path=sent)) == (
            404,
            "not-found",
            "no entry of p.ddd.json's includes names elsewhere, and none of its patterns "
            "matches it",
        )

    def test_a_file_a_pattern_keeps_in_the_project_says_which(self, tmp_path: Path) -> None:
        """The literal entry goes, and the pattern left still brings the file in: allowed, and
        the plan says so for the preview to tell the reader."""
        api = opened(
            tmp_path,
            {"p.ddd.json": project("P", "*.ddd.json", "a.ddd.json"), "a.ddd.json": component("A")},
        )
        body = files_plan(api, "remove", path=posix(tmp_path, "a.ddd.json")).body
        assert (body["unjudged"], body["brings"], body["kept_by"]) == (None, [], "*.ddd.json")
        assert body["changes"][0]["operations"] == [
            {"op": "remove", "pointer": "project.includes[1]", "raw": None}
        ]

    def test_an_unjudged_removal_says_which_pattern_keeps_the_file_all_the_same(
        self, tmp_path: Path
    ) -> None:
        """Whether a pattern keeps the file is the loader's rule over the entries left, and needs
        no analysis: a project that is not analysed is told it too."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "*.ddd.json", "a.ddd.json"),
                "a.ddd.json": component("A"),
                "b.ddd.json": '{"component": ',
            },
        )
        body = files_plan(api, "remove", path=posix(tmp_path, "a.ddd.json")).body
        assert (body["unjudged"], body["brings"], body["kept_by"]) == (
            "not every analysis of this project ran to its end, so what removing a.ddd.json "
            "leaves cannot be judged",
            [],
            "*.ddd.json",
        )

    def test_a_row_s_key_spelled_another_way_still_names_its_row(self, tmp_path: Path) -> None:
        """Resolved before it is compared, as every path the page sends is, and as the row's own
        key was made."""
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        spelled = f"{root.resolve().as_posix()}/sub/../units.ddd.json"
        body = files_plan(api, "remove", path=spelled).body
        assert body["changes"][0]["operations"] == [
            {"op": "remove", "pointer": "project.includes[0]", "raw": None}
        ]

    def test_a_broken_file_of_a_project_not_analysed_is_removed_unjudged(
        self, tmp_path: Path
    ) -> None:
        """Judged, removing the half-saved writer would be refused for the `missing-producer`
        its reader is left with - an error of an analysis that never ran on the project as it is,
        so one the reader cannot see. Not every run analysed: allowed, and said to be unjudged."""
        api = opened(tmp_path, READER_OF_A_BROKEN_WRITER)
        reply = files_plan(api, "remove", path=posix(tmp_path, "lib/b.ddd.json"))
        assert reply.status == 200
        assert (reply.body["unjudged"], reply.body["brings"], reply.body["kept_by"]) == (
            UNJUDGED_REMOVING,
            [],
            None,
        )

    def test_a_missing_file_s_entry_is_removed_unjudged(self, tmp_path: Path) -> None:
        """A plain path naming no file is `file-not-found`, a load check: the project is not
        analysed, and taking the entry out is allowed without a judgement."""
        api = opened(tmp_path, ENTRIES_OF_EVERY_SHAPE)
        body = files_plan(api, "remove", path=posix(tmp_path, "missing.ddd.json")).body
        assert (body["unjudged"], body["brings"], body["kept_by"]) == (
            "not every analysis of this project ran to its end, so what removing missing.ddd.json "
            "leaves cannot be judged",
            [],
            None,
        )
        assert body["changes"][0]["operations"] == [
            {"op": "remove", "pointer": "project.includes[2]", "raw": None}
        ]

    def test_a_removal_is_refused_where_any_file_changed_since_the_analysis(
        self, tmp_path: Path
    ) -> None:
        """Not only the description: a component saved just before the next poll would make an
        error that save brought read as the removal's. Every file saved since is named, in the
        revision's order."""
        api, root = copied(tmp_path, "vocabulary", "project.ddd.json")
        for saved in ("rasters.ddd.json", "pump.ddd.json"):
            (root / saved).write_bytes((root / saved).read_bytes() + b"\n")
        assert refused(files_plan(api, "remove", path=posix(root, "units.ddd.json"))) == (
            409,
            "stale",
            "pump.ddd.json, rasters.ddd.json changed since the project was analysed, so the "
            "change cannot be judged until the project is analysed again",
        )

    def test_a_removal_is_refused_where_a_file_appeared_since_the_analysis(
        self, tmp_path: Path
    ) -> None:
        """Saved where the pattern matches once the revision was analysed, a new component reads
        what nothing writes. Judged, removing a file nothing uses would be refused for the new
        file's error, which no revision has shown: the removal is refused until the project is
        analysed again."""
        api = opened(tmp_path, PATTERN_OVER_A_DIRECTORY)
        write_tree(tmp_path, {"lib/new.ddd.json": NEW_READER})
        assert refused(files_plan(api, "remove", path=posix(tmp_path, "spare.ddd.json"))) == (
            409,
            "stale",
            APPEARED,
        )

    def test_a_file_appearing_under_a_sub_project_s_pattern_is_seen_too(
        self, tmp_path: Path
    ) -> None:
        """Every description of the tree is expanded, a sub-project's as well as the root's."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "sub/project.ddd.json", "spare.ddd.json"),
                "sub/project.ddd.json": project("Sub", "lib/*.ddd.json"),
                "sub/lib/l.ddd.json": component("L"),
                "spare.ddd.json": component("Spare"),
            },
        )
        write_tree(tmp_path, {"sub/lib/new.ddd.json": NEW_READER})
        assert refused(files_plan(api, "remove", path=posix(tmp_path, "spare.ddd.json"))) == (
            409,
            "stale",
            APPEARED,
        )

    def test_a_file_two_entries_reach_is_named_once(self, tmp_path: Path) -> None:
        """Both patterns match what the analysis read, and both reach the new file."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "lib/*.ddd.json", "lib/*w.ddd.json", "spare.ddd.json"),
                "lib/low.ddd.json": component("Low"),
                "spare.ddd.json": component("Spare"),
            },
        )
        write_tree(tmp_path, {"lib/new.ddd.json": NEW_READER})
        assert refused(files_plan(api, "remove", path=posix(tmp_path, "spare.ddd.json"))) == (
            409,
            "stale",
            APPEARED,
        )

    def test_a_file_changed_is_named_before_one_that_appeared(self, tmp_path: Path) -> None:
        api = opened(tmp_path, PATTERN_OVER_A_DIRECTORY)
        write_tree(tmp_path, {"lib/new.ddd.json": NEW_READER})
        (tmp_path / "a.ddd.json").write_bytes((tmp_path / "a.ddd.json").read_bytes() + b"\n")
        assert refused(files_plan(api, "remove", path=posix(tmp_path, "spare.ddd.json"))) == (
            409,
            "stale",
            "a.ddd.json changed since the project was analysed, so the change cannot be judged "
            "until the project is analysed again",
        )

    def test_an_unjudged_plan_is_not_refused_for_a_file_that_appeared(self, tmp_path: Path) -> None:
        """Nothing is judged, so nothing appearing spoils a judgement: a project not analysed is
        answered unjudged, whatever a pattern matches since."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "lib/*.ddd.json"),
                "a.ddd.json": component("A", declare("input", "Speed")),
                "lib/b.ddd.json": READER_OF_A_BROKEN_WRITER["lib/b.ddd.json"],
                "c.ddd.json": component("C"),
            },
        )
        write_tree(tmp_path, {"lib/new.ddd.json": NEW_READER})
        removed = files_plan(api, "remove", path=posix(tmp_path, "a.ddd.json")).body
        assert removed["unjudged"] == (
            "not every analysis of this project ran to its end, so what removing a.ddd.json "
            "leaves cannot be judged"
        )
        added = files_plan(api, "add", path="c.ddd.json").body
        assert added["unjudged"] == UNJUDGED_ADDING

    def test_a_removal_the_disk_refuses_is_refused_so_though_a_file_changed_since(
        self, tmp_path: Path
    ) -> None:
        """What the disk answers holds whenever it is asked; only the judgement is the revision's
        to spoil."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "b.ddd.json", "lib/*.ddd.json"),
                "b.ddd.json": component("B"),
                "lib/a.ddd.json": component("A"),
            },
        )
        (tmp_path / "b.ddd.json").write_bytes((tmp_path / "b.ddd.json").read_bytes() + b"\n")
        assert refused(files_plan(api, "remove", path=posix(tmp_path, "lib/a.ddd.json"))) == (
            409,
            "invalid",
            "a.ddd.json has no entry of its own: the pattern 'lib/*.ddd.json' brings it in, and "
            "only the whole pattern can be removed",
        )

    def test_an_unjudged_removal_is_not_refused_for_a_file_saved_since(
        self, tmp_path: Path
    ) -> None:
        """Nothing is judged, so nothing is stale: a project not analysed has its removal answered
        unjudged, with no refusal, whatever was saved since."""
        api = opened(tmp_path, READER_OF_A_BROKEN_WRITER)
        (tmp_path / "a.ddd.json").write_bytes((tmp_path / "a.ddd.json").read_bytes() + b"\n")
        body = files_plan(api, "remove", path=posix(tmp_path, "lib/b.ddd.json")).body
        assert (body["unjudged"], body["brings"]) == (UNJUDGED_REMOVING, [])


LOWERED: Final = tuple(
    f"{check}=warning"
    for check in (
        "duplicate-unit",
        "duplicate-constant",
        "duplicate-type",
        "duplicate-section",
        "duplicate-event",
        "include-empty",
    )
)
"""The load checks the drifted examples below report, lowered by their build record: each is an
error that stops a run at its read, and lowered, the analysis goes on, so that one revision
carries what the read and the analysis say alike."""


def definition_of(document: dict[str, Any], name: str) -> dict[str, Any]:
    """The definition a component's document declares ``name`` by."""
    return next(
        entry["definition"]
        for entry in document["component"]["interface"]
        if entry["definition"]["name"] == name
    )


def changed(root: Path, name: str, change: Callable[[dict[str, Any]], object]) -> None:
    """``root / name`` read as json, ``change`` made to it, and written back."""
    path = root / name
    document = json.loads(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")


def unnamed(value: Any) -> Any:
    """``value`` with every ``id`` taken out, however deep: each producing declaration is then a
    ``missing-id``."""
    if isinstance(value, dict):
        return {key: unnamed(entry) for key, entry in value.items() if key != "id"}
    if isinstance(value, list):
        return [unnamed(entry) for entry in value]
    return value


def drift_demo(root: Path) -> None:
    """The sub-project read first, so that the index lists `event_logger.ddd.json`'s
    declarations before the components' while the revision files them last; a vocabulary
    listing `%` twice and leaving `V`, `degC` and `ms` out; `ValueE` read as `V` against its
    producer's `Hz`; a structure member stating `degC`; an `init` no `uint16` holds; and an
    include matching nothing."""
    changed(
        root,
        "demo.ddd.json",
        lambda document: document["project"].update(
            includes=[
                "subsystems/logging/logging.ddd.json",
                "components/*.ddd.json",
                "units.ddd.json",
                "missing/*.ddd.json",
            ]
        ),
    )
    write_tree(root, {"units.ddd.json": {"units": ["%", "%", {"unit": "Hz"}]}})
    changed(
        root,
        "subsystems/logging/event_logger.ddd.json",
        lambda document: definition_of(document, "ValueE").update(unit="V"),
    )
    changed(
        root,
        "components/sensor_hub.ddd.json",
        lambda document: document["component"]["types"][1]["members"][1].update(unit="degC"),
    )
    changed(
        root,
        "components/controller.ddd.json",
        lambda document: definition_of(document, "ParameterA").update(init=999999),
    )


def drift_pump(document: dict[str, Any]) -> None:
    """A unit the vocabulary does not list, a measurement placed in read-only memory, an `init` no
    `uint16` holds on a parameter naming a raster, a constant no shape can be sized by, and
    limits the type's own datatype cannot reach."""
    definition_of(document, "PumpSpeed")["unit"] = "bar"
    definition_of(document, "ManifoldPressure")["section"] = ".calib"
    definition_of(document, "TorqueLimit").update(init=99999999, raster="10ms")
    document["component"]["constants"][0]["value"] = 0
    document["component"]["types"][0]["limits"] = {"min": 0, "max": 99999999}


def drift_vocabulary(root: Path) -> None:
    """Every vocabulary of the example given a finding: `pump.ddd.json` drifted as
    :func:`drift_pump` says, a unit, a constant and a section each declared twice, two rasters
    claiming one event, and an include matching nothing."""
    changed(root, "pump.ddd.json", drift_pump)
    changed(root, "units.ddd.json", lambda document: document["units"].append("rpm"))
    changed(
        root,
        "rasters.ddd.json",
        lambda document: document["rasters"].append({"raster": "5ms", "event": 1}),
    )
    changed(
        root,
        "sections.ddd.json",
        lambda document: document["sections"].append(
            {"section": ".calib", "access": "read-only", "alignment": 4}
        ),
    )
    changed(
        root,
        "constants.ddd.json",
        lambda document: document["constants"].append({"name": "TREND_SAMPLES", "value": 16}),
    )
    changed(
        root,
        "project.ddd.json",
        lambda document: document["project"]["includes"].insert(1, "missing/*.ddd.json"),
    )


def drift_structures(root: Path) -> None:
    """A vocabulary listing `ms` twice and `degC` not at all, `Temperature_t` declared a second
    time by the component producing `Inlet`, `Inlet` read as another type than it is written as -
    `sensing.ddd.json`, which the index lists first, filed after `monitoring.ddd.json` - and an
    include matching nothing."""
    changed(
        root,
        "project.ddd.json",
        lambda document: document["project"].update(
            includes=["units.ddd.json", *document["project"]["includes"], "missing/*.ddd.json"]
        ),
    )
    write_tree(root, {"units.ddd.json": {"units": ["ms", "ms"]}})
    changed(
        root,
        "sensing.ddd.json",
        lambda document: document["component"].update(
            types=[scalar_type("Temperature_t", "uint8", unit="degC")]
        ),
    )
    changed(
        root,
        "monitoring.ddd.json",
        lambda document: definition_of(document, "Inlet").update(typename="Sample_t"),
    )


DRIFTED: Final[dict[str, tuple[str, Callable[[Path], None]]]] = {
    "demo": ("demo.ddd.json", drift_demo),
    "vocabulary": ("project.ddd.json", drift_vocabulary),
    "structures": ("project.ddd.json", drift_structures),
}
"""Each example the answers are checked on, with its description and how it is drifted."""


def through(path: Path, real: Path, link: Path) -> Path:
    """``path``, under ``real``, spelled through ``link`` instead."""
    return link / path.relative_to(real)


def respelled(filed: Filed, real: Path, link: Path) -> Filed:
    """A finding shown on the same file and place, both spelled through ``link``: a second
    spelling of every path, as a plugin filing its findings by a path of its own would give."""
    found = filed.diagnostic
    location = found.location
    if location is not None:
        found = dataclasses.replace(
            found, location=dataclasses.replace(location, path=through(location.path, real, link))
        )
    return Filed(through(filed.file, real, link), found)


def drifted(
    tmp_path: Path, example: str, monkeypatch: pytest.MonkeyPatch, *, spelled_again: bool
) -> Api:
    """``ddd gui``'s api over a copy of one of the examples, every id taken out and the rest
    drifted until the analysis reports findings on every kind of name the panels list - under
    :data:`LOWERED`, so the analysis runs to its end. ``spelled_again``: every finding of the
    revision filed through a link to the directory the copy is in, before any request."""
    description, drift = DRIFTED[example]
    real = tmp_path / "real"
    root = real / example
    shutil.copytree(EXAMPLES / example, root)
    for path in root.rglob("*.ddd.json"):
        document = unnamed(json.loads(path.read_text(encoding="utf-8")))
        path.write_text(json.dumps(document, indent=2), encoding="utf-8")
    drift(root)
    build_record(root, root / description, severity=list(LOWERED))
    session = Session(root)
    session.open(root / description)
    revision = session.revision
    assert revision is not None
    assert revision.analysed
    if spelled_again:
        link = tmp_path / "link"
        directory_link(link, real)
        findings = tuple(respelled(filed, real.resolve(), link) for filed in revision.findings)
        monkeypatch.setattr(session, "_revision", dataclasses.replace(revision, findings=findings))
    return Api(session, root / description, wait_seconds=0.05)


def analysed(api: Api) -> tuple[Revision, Index]:
    revision = api.session.revision
    assert revision is not None
    assert revision.index is not None
    return revision, revision.index


def filed_at_inits(revision: Revision, built: Index, name: str) -> list[Filed]:
    """The findings a grid lists: those at the ``init`` of each declaration producing ``name``,
    each at its own file and place."""
    places = {
        (site.path.resolve().as_posix(), f"{site.pointer}.init")
        for site in built.producers.get(name, ())
    }
    return [
        filed
        for filed in revision.findings
        if filed.diagnostic.location is not None
        and (filed.file.resolve().as_posix(), filed.diagnostic.location.pointer) in places
    ]


def block_of(name: str, *init: int) -> dict[str, Any]:
    return declare("output", name, kind="value_block", dimensions=[2], init=list(init))


def as_listed(api: Api, found: Iterable[Filed]) -> list[dict[str, Any]]:
    """Findings as a panel lists them, each with where it leads: what the api answered for the
    findings a predicate kept, before it indexed a revision's findings by file."""
    revision, _ = analysed(api)
    sources = {file.path.resolve(): file for file in revision.files}
    cache: dict[Path, Document] = {}
    return [_finding(filed, sources.get(filed.file.resolve()), cache) for filed in found]


def places_as_read(built: Index, unit: str) -> list[dict[str, Any]]:
    """Every place stating ``unit`` as ``GET /api/unit`` answers it: a variable's component and role
    read by :func:`ddd.variables.declarations_of`, and one its file no longer declares left out."""
    cache: dict[Path, Document] = {}
    sites = []
    for stated in built.units.get(unit, ()):
        component_name = role = None
        if stated.kind == "variable":
            definition = Site(stated.site.path, stated.site.pointer.removesuffix(".unit"))
            declared = next(
                (d for d in declarations_of(built, stated.name, cache) if d.site == definition),
                None,
            )
            if declared is None:
                continue
            component_name, role = declared.component, declared.role
        sites.append(
            {
                "path": stated.site.path.resolve().as_posix(),
                "pointer": stated.site.pointer,
                "kind": stated.kind,
                "name": stated.name,
                "component": component_name,
                "role": role,
            }
        )
    return sites


BY_KIND: Final[dict[str, tuple[Vocabulary, str]]] = {
    "constant": (CONSTANTS, "/api/constant"),
    "section": (SECTIONS, "/api/section"),
    "raster": (RASTERS, "/api/raster"),
}
"""Each kind of row of the Shared files tab, with its vocabulary and its panel's route."""


@pytest.mark.parametrize("spelled_again", [False, True], ids=["as-filed", "through-a-link"])
class TestEachAnswerIsEveryFindingAskedAlone:
    """Every name's panel and every tab's count, against what the api computed before it indexed
    a revision's findings: every finding of the revision asked the name's own predicate, in the
    revision's order - which is file by file in path order, and not the order the index lists a
    name's places in. Each example is drifted so that the two orders differ where a name's
    findings lie on several files, and asked once as the analysis filed it and once with every
    finding filed through a link, a second spelling of every path."""

    @pytest.mark.parametrize("example", list(DRIFTED))
    def test_the_findings_list_every_finding_with_where_it_leads(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, example: str, spelled_again: bool
    ) -> None:
        """In the Findings tab's order: the revision's sorted by severity, keeping its order
        within a severity."""
        api = drifted(tmp_path, example, monkeypatch, spelled_again=spelled_again)
        listed = every_finding(api)
        assert listed == in_the_tabs_order(api)
        assert listed

    @pytest.mark.parametrize("example", list(DRIFTED))
    def test_every_variable_s_panel_lists_its_findings(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, example: str, spelled_again: bool
    ) -> None:
        api = drifted(tmp_path, example, monkeypatch, spelled_again=spelled_again)
        revision, built = analysed(api)
        answered = 0
        for name in sorted(built.declarations):
            declared = declarations_of(built, name, {})
            expected = as_listed(
                api,
                [
                    filed
                    for filed in revision.findings
                    if located_on(declared, filed.file, filed.diagnostic)
                ],
            )
            assert get(api, "/api/variable", name=name).body["findings"] == expected, name
            answered += len(expected)
        assert answered

    @pytest.mark.parametrize("example", list(DRIFTED))
    def test_every_unit_s_panel_lists_its_places_and_findings(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, example: str, spelled_again: bool
    ) -> None:
        api = drifted(tmp_path, example, monkeypatch, spelled_again=spelled_again)
        revision, built = analysed(api)
        answered = 0
        for unit in sorted(built.units.keys() | built.vocabulary.keys()):
            body = get(api, "/api/unit", name=unit).body
            expected = as_listed(
                api,
                [
                    filed
                    for filed in revision.findings
                    if located_on_unit(built, unit, filed.file, filed.diagnostic)
                ],
            )
            assert body["findings"] == expected, unit
            assert body["sites"] == places_as_read(built, unit), unit
            answered += len(expected)
        assert answered

    @pytest.mark.parametrize("example", list(DRIFTED))
    def test_every_type_s_panel_lists_its_findings(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, example: str, spelled_again: bool
    ) -> None:
        api = drifted(tmp_path, example, monkeypatch, spelled_again=spelled_again)
        revision, built = analysed(api)
        answered = 0
        for name in sorted(built.types):
            expected = as_listed(
                api,
                [
                    filed
                    for filed in revision.findings
                    if located_in_type(built, name, filed.file, filed.diagnostic)
                ],
            )
            assert get(api, "/api/type", name=name).body["findings"] == expected, name
            answered += len(expected)
        assert answered

    def test_every_constant_section_and_raster_s_panel_lists_its_findings(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, spelled_again: bool
    ) -> None:
        """The vocabulary example alone declares entries of the three vocabularies."""
        api = drifted(tmp_path, "vocabulary", monkeypatch, spelled_again=spelled_again)
        revision, built = analysed(api)
        answered = 0
        for vocabulary, route in BY_KIND.values():
            for name in sorted(vocabulary.entries(built)):
                expected = as_listed(
                    api,
                    [
                        filed
                        for filed in revision.findings
                        if located_on_entry(vocabulary, built, name, filed.file, filed.diagnostic)
                    ],
                )
                assert get(api, route, name=name).body["findings"] == expected, name
                answered += len(expected)
        assert answered

    @pytest.mark.parametrize("example", ["demo", "vocabulary"])
    def test_every_grid_lists_the_findings_about_its_init(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, example: str, spelled_again: bool
    ) -> None:
        """The two examples that state an `init` a grid shows a finding about. A name with no grid
        - one the dictionary holds no object of - is refused before any finding is read."""
        api = drifted(tmp_path, example, monkeypatch, spelled_again=spelled_again)
        revision, built = analysed(api)
        assert revision.dictionary is not None
        answered = 0
        for name in sorted(built.declarations):
            reply = get(api, "/api/values", name=name)
            if reply.status != 200:
                continue
            expected = as_listed(api, filed_at_inits(revision, built, name))
            assert reply.body["findings"] == expected, name
            answered += len(expected)
        assert answered

    @pytest.mark.parametrize("example", list(DRIFTED))
    def test_the_units_and_types_tabs_count_what_each_panel_lists(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, example: str, spelled_again: bool
    ) -> None:
        api = drifted(tmp_path, example, monkeypatch, spelled_again=spelled_again)
        revision, built = analysed(api)
        units = get(api, "/api/units").body["units"]
        assert [row["unit"] for row in units] == sorted(built.units.keys() | built.vocabulary)
        assert [row["findings"] for row in units] == [
            sum(
                1
                for filed in revision.findings
                if located_on_unit(built, row["unit"], filed.file, filed.diagnostic)
            )
            for row in units
        ]
        types_listed = get(api, "/api/types").body["types"]
        assert [row["name"] for row in types_listed] == sorted(built.types)
        assert [row["findings"] for row in types_listed] == [
            sum(
                1
                for filed in revision.findings
                if located_in_type(built, row["name"], filed.file, filed.diagnostic)
            )
            for row in types_listed
        ]
        assert any(row["findings"] for row in units)
        assert any(row["findings"] for row in types_listed)

    def test_the_shared_files_tab_counts_what_each_panel_lists(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, spelled_again: bool
    ) -> None:
        api = drifted(tmp_path, "vocabulary", monkeypatch, spelled_again=spelled_again)
        revision, built = analysed(api)
        rows = get(api, "/api/shared").body["entries"]
        assert [(row["kind"], row["name"]) for row in rows] == sorted(
            (vocabulary.kind, name)
            for vocabulary, _ in BY_KIND.values()
            for name in vocabulary.entries(built)
        )
        assert [row["findings"] for row in rows] == [
            sum(
                1
                for filed in revision.findings
                if located_on_entry(
                    BY_KIND[row["kind"]][0], built, row["name"], filed.file, filed.diagnostic
                )
            )
            for row in rows
        ]
        assert any(row["findings"] for row in rows)

    @pytest.mark.parametrize("example", list(DRIFTED))
    def test_the_files_tab_counts_the_findings_at_each_entry(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, example: str, spelled_again: bool
    ) -> None:
        """Compared as a whole location, the description's own path and the entry's pointer, as
        the tab always compared them - so an entry's finding filed through the link is no entry's,
        and the tab counts none where the analysis filed one."""
        api = drifted(tmp_path, example, monkeypatch, spelled_again=spelled_again)
        revision, _ = analysed(api)
        entries = get(api, "/api/files").body["entries"]
        counted = [
            sum(
                1
                for filed in revision.findings
                if filed.diagnostic.location
                == Location(revision.project, f"project.includes[{entry['index']}]")
            )
            for entry in entries
        ]
        assert [entry["findings"] for entry in entries] == counted
        assert any(counted) is not spelled_again


# A vocabulary of two units, and one variable read as it is written: an edit of the reader's unit
# to one the vocabulary does not list brings an `unknown-unit`, which the Units tab counts.
LISTED = {
    "p.ddd.json": project("P", "units.ddd.json", "a.ddd.json", "b.ddd.json"),
    "units.ddd.json": {"units": ["rpm", "Hz"]},
    "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
    "b.ddd.json": component("B", declare("input", "Speed", unit="rpm")),
}

KEPT: Final = ("/api/graph", "/api/types", "/api/shared", "/api/findings")
"""The answers made once per revision and kept for as long as it is the newest: each reads only
the revision and the files it read."""

# A root including a pattern, one file of which is there to be matched: a file appearing where the
# pattern matches is one no revision read, until the poll notices the directory the pattern
# expands in move and an analysis lands.
PATTERNED = {
    "p.ddd.json": project("P", "a.ddd.json", "lib/*.ddd.json"),
    "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
    "lib/b.ddd.json": component("B", declare("input", "Speed", unit="rpm")),
}


class TestAnswersKeptForARevision:
    """What the api makes of one revision it makes once: the findings grouped by file, and the
    graph, the Types and the Shared files tabs and each page of findings, each kept until a new
    revision - or an edit - is written. The Files and the Units tabs are answered anew each time:
    each reads what no revision records."""

    @pytest.mark.parametrize("path", KEPT)
    def test_one_revision_answers_with_the_very_reply_it_made_first(
        self, api: Api, path: str
    ) -> None:
        first = get(api, path)
        assert first.status == 200
        assert get(api, path) is first

    def test_a_new_revision_answers_the_graph_anew_showing_the_change(
        self, api: Api, root: Path
    ) -> None:
        before = get(api, "/api/graph")
        assert [flow["disagreements"] for flow in before.body["flows"]] == [[]]
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        after = get(api, "/api/graph")
        assert after is not before
        assert after.body["revision"] == 2
        (flow,) = after.body["flows"]
        assert [d["check"] for d in flow["disagreements"]] == ["definition-mismatch"]

    def test_a_new_revision_counts_its_own_findings_on_the_tabs_rows(self, tmp_path: Path) -> None:
        """The rows count the findings the newest revision groups, never the last one's: the
        unit the edit brings is counted with the finding it brings."""
        api = opened(tmp_path, LISTED)
        before = get(api, "/api/units").body["units"]
        assert [(row["unit"], row["findings"]) for row in before] == [("Hz", 0), ("rpm", 0)]
        assert post(api, "/api/edit", unit_edit(api, tmp_path, "Nm")).status == 200
        after = get(api, "/api/units").body
        assert after["revision"] == 2
        assert [(row["unit"], row["findings"]) for row in after["units"]] == [
            ("Hz", 0),
            ("Nm", 1),
            ("rpm", 0),
        ]

    def test_an_edit_written_before_its_analysis_shows_on_the_rows_kept(
        self, gated: Callable[[Path], Api], tmp_path: Path
    ) -> None:
        """A type's description, changed by an edit whose analysis has not landed: the Types
        tab's rows read it as it stands, and are kept by the edits written as well as by the
        revision, so the change shows before the revision moves."""
        root = copied_example(tmp_path, "structures")
        api = gated(root / "project.ddd.json")
        before = get(api, "/api/types").body
        described = {row["name"]: row["description"] for row in before["types"]}
        assert described["Temperature_t"] != json.loads(WAITING_WRITE)
        left_waiting(api, touching(root / "types.ddd.json", "types[0].description"))
        after = get(api, "/api/types").body
        assert after["revision"] == before["revision"] == 1
        assert get(api, "/api/state").body["analysing"] is True
        assert {row["name"]: row["description"] for row in after["types"]} == {
            **described,
            "Temperature_t": json.loads(WAITING_WRITE),
        }

    def test_the_files_tab_lists_a_file_appearing_where_a_pattern_matches(
        self, tmp_path: Path
    ) -> None:
        """A file appearing where a root pattern matches is one no revision read until the poll
        notices it and an analysis lands, so no revision could say a kept answer had gone stale
        meanwhile: the tab is answered anew, and lists the file at the next request, asked here
        before any poll."""
        api = opened(tmp_path, PATTERNED)
        assert not api.session.poll()
        before = get(api, "/api/files").body
        write_tree(tmp_path, {"lib/c.ddd.json": component("C")})
        after = get(api, "/api/files").body
        assert (before["revision"], after["revision"]) == (1, 1)
        assert [Path(file).name for file in before["entries"][1]["files"]] == ["b.ddd.json"]
        assert [Path(file).name for file in after["entries"][1]["files"]] == [
            "b.ddd.json",
            "c.ddd.json",
        ]
        assert after == get(Api(api.session, api.project), "/api/files").body

    def test_the_units_tab_offers_adopting_as_the_disk_now_allows(self, tmp_path: Path) -> None:
        """Whether adopting may write units.ddd.json beside the description, and which units file
        it would fill instead, are read from the disk as it stands: a file no include names starts
        no analysis, and one a root pattern has come to match is no revision's until the analysis
        the poll asks for lands. The offer is answered anew, as the plan would be made - asked
        here before any poll."""
        api = opened(tmp_path, PATTERNED)
        assert not api.session.poll()
        assert get(api, "/api/units").body["adoptable"] == 1
        write_tree(tmp_path, {"units.ddd.json": {"units": []}})
        assert not api.session.poll()
        assert get(api, "/api/units").body["adoptable"] is None
        write_tree(tmp_path, {"lib/units.ddd.json": {"units": ["rpm"]}})
        body = get(api, "/api/units").body
        assert (body["revision"], body["adoptable"]) == (1, 1)
        assert body == get(Api(api.session, api.project), "/api/units").body

    def test_a_revision_is_derived_once_and_its_successor_anew(self, api: Api, root: Path) -> None:
        revision = api.session.revision
        assert revision is not None
        kept = api._derive(revision)
        assert api._derive(revision) is kept
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        newer = api.session.revision
        assert newer is not None
        assert api._derive(newer) is not kept
        assert api._derive(newer).number == newer.number

    def test_each_kept_answer_is_the_one_its_own_route_makes(self, api: Api) -> None:
        """Kept side by side, each under its own name: asked again after every other, each route
        answers what an api that has kept nothing answers it - a new one for each route, so that
        what it keeps while answering one cannot answer the next."""
        for path in KEPT:
            get(api, path)
        for path in KEPT:
            fresh = Api(api.session, api.project, wait_seconds=0.05)
            assert get(api, path).body == get(fresh, path).body, path

    def test_the_answers_kept_are_the_newest_revision_s_alone(self, api: Api, root: Path) -> None:
        """A revision's kept answers go with it: the graph asked first of the next revision, the
        one answer that reads nothing derived, is kept in place of every answer of the last."""
        for path in KEPT:
            get(api, path)
        assert {key[1] for key in api._memo} == {1}
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        get(api, "/api/graph")
        assert sorted(api._memo) == [(("graph",), 2, 1)]


def resolving(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Every path :meth:`pathlib.Path.resolve` is asked of from now on, in order: each one a system
    call per directory of its path, which while an analysis runs waits out the analysis's turn of
    the interpreter."""
    asked: list[Path] = []
    real = Path.resolve

    def counted(self: Path, strict: bool = False) -> Path:
        asked.append(self)
        return real(self, strict)

    monkeypatch.setattr(Path, "resolve", counted)
    return asked


PLANS: Final = (
    (
        "vocabulary",
        "project.ddd.json",
        "/api/unit-plan",
        {"action": "describe", "unit": "Nm", "description": "torque"},
    ),
    (
        "vocabulary",
        "project.ddd.json",
        "/api/constant-plan",
        {"action": "set", "name": "TREND_SAMPLES", "key": "description", "raw": '"planned"'},
    ),
    (
        "vocabulary",
        "project.ddd.json",
        "/api/section-plan",
        {"action": "set", "name": ".calib", "key": "description", "raw": '"planned"'},
    ),
    (
        "vocabulary",
        "project.ddd.json",
        "/api/raster-plan",
        {"action": "set", "name": "100ms", "key": "description", "raw": '"planned"'},
    ),
    (
        "structures",
        "project.ddd.json",
        "/api/type-plan",
        {"action": "set", "name": "Temperature_t", "key": "description", "raw": '"planned"'},
    ),
    ("demo", "demo.ddd.json", "/api/settle", {"name": "ValueA", "key": "unit", "raw": '"rpm"'}),
    (
        "demo",
        "demo.ddd.json",
        "/api/declaration-plan",
        {"action": "remove", "name": "ValueH", "file": "components/controller.ddd.json"},
    ),
    (
        "demo",
        "demo.ddd.json",
        "/api/description-plan",
        {"name": "ParameterA", "description": "words", "file": "components/controller.ddd.json"},
    ),
    ("demo", "demo.ddd.json", "/api/value-plan", {"name": "CurveA", "at": "[2]", "raw": "750"}),
    (
        "demo",
        "demo.ddd.json",
        "/api/values-plan",
        {"name": "CurveA", "raw": "1300,950,850,800,750,700"},
    ),
    (
        "vocabulary",
        "project.ddd.json",
        "/api/files-plan",
        {"action": "create", "kind": "units", "name": "more"},
    ),
)
"""A plan of every endpoint that makes one, over the shipped example it is answered for, each
changing at least one file the revision read - ``files-plan``'s the description it appends to."""


def _a_variable(tmp_path: Path) -> tuple[Api, str, dict[str, str]]:
    """ValueE of the drifted demo, read in kHz by both its readers against its producer's Hz."""
    return every_severity(tmp_path), "/api/variable", {"name": "ValueE"}


def _a_unit(tmp_path: Path) -> tuple[Api, str, dict[str, str]]:
    """Nm, stated by a reader its vocabulary does not list: an ``unknown-unit`` of its own."""
    files = {**LISTED, "b.ddd.json": component("B", declare("input", "Speed", unit="Nm"))}
    return opened(tmp_path, files), "/api/unit", {"name": "Nm"}


def _a_type(tmp_path: Path) -> tuple[Api, str, dict[str, str]]:
    """The external DriverStatus_t named directly by a declaration of examples/structures: a
    ``type-kind`` whose note's copy is filed inside the type's own entry."""
    api = opened_example(tmp_path, "structures", "project.ddd.json")
    sensing = tmp_path / "structures" / "sensing.ddd.json"
    text = sensing.read_text(encoding="utf-8")
    replaced = text.replace('"typename": "Sensor_t"', '"typename": "DriverStatus_t"', 1)
    sensing.write_text(replaced, encoding="utf-8")
    assert api.session.poll()
    return api, "/api/type", {"name": "DriverStatus_t"}


def _a_constant(tmp_path: Path) -> tuple[Api, str, dict[str, str]]:
    """TREND_SAMPLES of examples/vocabulary set to 0, a dimension no shape may take: a
    ``dimension-value`` at the shape naming it."""
    api = opened_example(tmp_path, "vocabulary", "project.ddd.json")
    constants = tmp_path / "vocabulary" / "constants.ddd.json"
    text = constants.read_text(encoding="utf-8")
    constants.write_text(text.replace('"value": 16', '"value": 0'), encoding="utf-8")
    assert api.session.poll()
    return api, "/api/constant", {"name": "TREND_SAMPLES"}


def _a_section(tmp_path: Path) -> tuple[Api, str, dict[str, str]]:
    """.calib declared twice: a ``duplicate-section`` at its entry."""
    sections = [
        {"section": ".calib", "access": "read-only", "alignment": 4},
        {"section": ".calib", "access": "read-write", "alignment": 8},
    ]
    files = {"p.ddd.json": project("P", "s.ddd.json"), "s.ddd.json": {"sections": sections}}
    return opened(tmp_path, files), "/api/section", {"name": ".calib"}


def _a_raster(tmp_path: Path) -> tuple[Api, str, dict[str, str]]:
    """10ms declared twice: a ``duplicate-raster`` at its entry."""
    return opened(tmp_path, DECLARED_TWICE), "/api/raster", {"name": "10ms"}


PANELS: Final = (_a_variable, _a_unit, _a_type, _a_constant, _a_section, _a_raster)
"""A panel of every kind that lists findings, each over a project carrying one of its own."""


class TestEachRevisionIsResolvedOnce:
    """Every path a revision names - its files', its findings' - is resolved once, by the
    analysis that made it, and what the api derives of a revision is derived once, behind a lock
    of its own: nothing answering a request about it resolves one of them again. While an analysis
    runs, each system call waits out the analysis's turn of the interpreter, and at 100,000
    declarations the first state of a revision made 45,403 of them, a plan resolved every file
    again for its stamps, and a unit's panel 199,024 (counted on the Linux development PC over
    100000-mixed-heavy, idle)."""

    def test_the_first_state_of_a_revision_resolves_none_of_its_paths(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        api = opened_example(tmp_path, "demo", "demo.ddd.json")
        asked = resolving(monkeypatch)
        assert get(api, "/api/state").status == 200
        assert asked == []

    @pytest.mark.parametrize("panel", PANELS, ids=lambda panel: panel.__name__)
    def test_a_panel_resolves_none_of_the_revisions_paths(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        panel: Callable[[Path], tuple[Api, str, dict[str, str]]],
    ) -> None:
        """Every file it names and every finding it lists is a path the revision names, resolved
        already; once the revision is derived, as the first state of it derives it, a panel
        resolves none again - the findings it keeps among those on its files included."""
        api, path, query = panel(tmp_path)
        assert get(api, "/api/state").status == 200
        asked = resolving(monkeypatch)
        reply = get(api, path, **query)
        assert reply.status == 200, reply.body
        assert reply.body["findings"]
        assert asked == []

    @pytest.mark.parametrize(("example", "description", "path", "query"), PLANS)
    def test_each_plan_carries_the_revisions_own_stamps(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        example: str,
        description: str,
        path: str,
        query: dict[str, str],
    ) -> None:
        """The very map the revision's derivation made, never one made again for the request: made
        again, it resolved every file of the revision, each a system call per directory."""
        api = opened_example(tmp_path, example, description)
        revision = api.session.revision
        assert revision is not None
        carried: list[object] = []

        def carrying(name: str, stamps_at: int) -> None:
            real = getattr(api_module, name)

            def spied(*arguments: Any) -> Any:
                carried.append(arguments[stamps_at])
                return real(*arguments)

            monkeypatch.setattr(api_module, name, spied)

        # Each takes the stamps after what it previews, the plan's read cache after them.
        for name, stamps_at in (("previewed", 1), ("preview", 2), ("planned", 2)):
            carrying(name, stamps_at)
        asked = dict(query)
        if "file" in asked:
            asked["file"] = posix(tmp_path / example, asked["file"])
        reply = get(api, path, **asked)
        assert reply.status == 200, reply.body
        stamps = api._derive(revision).stamps
        assert carried
        assert all(each is stamps for each in carried)

    @pytest.mark.parametrize(
        ("example", "description", "path", "query"),
        [
            *PLANS,
            (
                "demo",
                "demo.ddd.json",
                "/api/cells-plan",
                {"name": "CurveA", "at": "[0],[2]", "raw": "1300,750"},
            ),
        ],
    )
    def test_each_plan_s_edit_is_made_from_the_documents_its_plan_read(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        example: str,
        description: str,
        path: str,
        query: dict[str, str],
    ) -> None:
        """The route hands the engine the cache its plan read each file through, so that making
        the edit scans no file as it stands again: only the text each edit leaves, which the
        engine reads back."""
        api = opened_example(tmp_path, example, description)
        scanned: list[str] = []
        previewing: list[bool] = []
        init = Document.__init__

        def scanning(document: Document, text: str) -> None:
            if previewing:
                scanned.append(text)
            init(document, text)

        def watched(name: str) -> None:
            real = getattr(api_module, name)

            def previewed(*arguments: Any) -> Any:
                previewing.append(True)
                try:
                    return real(*arguments)
                finally:
                    previewing.pop()

            monkeypatch.setattr(api_module, name, previewed)

        for name in ("previewed", "preview", "planned"):
            watched(name)
        monkeypatch.setattr(Document, "__init__", scanning)
        asked = dict(query)
        if "file" in asked:
            asked["file"] = posix(tmp_path / example, asked["file"])
        reply = get(api, path, **asked)
        assert reply.status == 200, reply.body
        changed = [
            Path(change["file"]) for change in reply.body["changes"] if change["fingerprint"]
        ]
        assert changed
        assert scanned
        assert not {file.read_text(encoding="utf-8") for file in changed} & set(scanned)

    def test_a_fix_s_edit_is_made_from_the_document_its_plan_read(
        self, api: Api, root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """As every plan's (above): the one finding of the project, Speed's producer stating no
        id, whose fix gives it one."""
        scanned: list[str] = []
        planning: list[bool] = []
        init = Document.__init__
        real = api_module.planned

        def scanning(document: Document, text: str) -> None:
            if planning:
                scanned.append(text)
            init(document, text)

        def planned(*arguments: Any) -> Any:
            planning.append(True)
            try:
                return real(*arguments)
            finally:
                planning.pop()

        monkeypatch.setattr(api_module, "planned", planned)
        monkeypatch.setattr(Document, "__init__", scanning)
        reply = get(
            api,
            "/api/fix",
            file=posix(root, "a.ddd.json"),
            pointer="component.interface[0].definition.name",
            check="missing-id",
        )
        assert reply.status == 200, reply.body
        (fix,) = reply.body["fixes"]
        assert [Path(change["file"]).name for change in fix["changes"]] == ["a.ddd.json"]
        assert scanned
        assert (root / "a.ddd.json").read_text(encoding="utf-8") not in scanned

    @pytest.mark.parametrize("example", ["demo", "structures", "vocabulary"])
    def test_the_plan_stamps_are_each_files_fingerprint_by_resolved_path_as_they_were(
        self, tmp_path: Path, example: str
    ) -> None:
        description = "demo.ddd.json" if example == "demo" else "project.ddd.json"
        api = opened_example(tmp_path, example, description)
        revision = api.session.revision
        assert revision is not None
        assert api._derive(revision).stamps == {
            file.path.resolve(): file.fingerprint for file in revision.files
        }

    def test_the_stamps_of_a_project_reached_through_a_link_are_as_they_were(
        self, tmp_path: Path
    ) -> None:
        """Opened through a second spelling of its directory, every file of the project is named
        the way the loader resolves it, and the stamps are keyed so, as they were."""
        write_tree(
            tmp_path / "real",
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
            },
        )
        directory_link(tmp_path / "link", tmp_path / "real")
        session = Session(tmp_path / "link")
        session.open(tmp_path / "link" / "p.ddd.json")
        api = Api(session, tmp_path / "link" / "p.ddd.json", wait_seconds=0.05)
        revision = session.revision
        assert revision is not None
        stamps = api._derive(revision).stamps
        assert stamps == {file.path.resolve(): file.fingerprint for file in revision.files}
        assert set(stamps) == {
            (tmp_path / "real" / name).resolve() for name in ("p.ddd.json", "a.ddd.json")
        }

    def test_the_findings_are_grouped_by_file_as_they_were(self, tmp_path: Path) -> None:
        """Every file of the drifted demo, spelled as the revision names it and spelled through
        ``..``: the findings each is asked for are those it was asked for when each finding's
        file was resolved as it was grouped."""
        api = every_severity(tmp_path)
        revision = api.session.revision
        assert revision is not None
        grouped = api._derive(revision).findings
        before = FindingsByFile((filed.file, filed.diagnostic) for filed in revision.findings)
        for file in revision.files:
            through = file.path.parent / ".." / file.path.parent.name / file.path.name
            for spelled in (file.path, through):
                assert grouped.positions(spelled) == before.positions(spelled)
                assert grouped.on(spelled) == before.on(spelled)
        assert sum(1 for file in revision.files if grouped.positions(file.path)) == 4

    def test_a_revision_is_derived_once_under_concurrent_first_requests(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The page's first requests of a revision, asked at once: the first derives it, held
        there, and each other arrives at the derivation's lock - or at the derivation itself,
        where nothing guards it - before the first is let go. Counted: one derivation, and every
        answer the one a fresh api gives alone."""
        api = opened_example(tmp_path, "demo", "demo.ddd.json")
        paths = (
            "/api/state",
            "/api/findings",
            "/api/graph",
            "/api/types",
            "/api/shared",
            "/api/files",
        )
        arrived = threading.Semaphore(0)
        going = threading.Event()
        made: list[int] = []
        real = api_module.derived

        def held(revision: Revision) -> Derived:
            made.append(revision.number)
            arrived.release()
            assert going.wait(timeout=10), "the test never let the derivation go"
            return real(revision)

        class Arriving:
            """The derivation's lock, saying when a request arrives at it."""

            def __init__(self, lock: Any) -> None:
                self.lock = lock

            def __enter__(self) -> None:
                arrived.release()
                self.lock.acquire()

            def __exit__(self, *raised: object) -> None:
                self.lock.release()

        monkeypatch.setattr(api_module, "derived", held)
        monkeypatch.setattr(api, "_deriving", Arriving(api._deriving))
        answers: dict[str, Reply] = {}
        threads = [
            threading.Thread(
                target=lambda path=path: answers.update({path: get(api, path)}), daemon=True
            )
            for path in paths
        ]
        try:
            for thread in threads:
                thread.start()
            # Each request arrives at the lock, and the first at the derivation as well.
            for _ in range(len(paths) + 1):
                assert arrived.acquire(timeout=10), "a request never arrived"
        finally:
            going.set()
            for thread in threads:
                thread.join(timeout=10)
        assert not any(thread.is_alive() for thread in threads)
        assert made == [api.session.revision.number]
        fresh = Api(api.session, api.project, wait_seconds=0.05)
        assert {path: answers[path] for path in paths} == {path: get(fresh, path) for path in paths}

    def test_a_request_holding_an_older_revision_derives_it_and_keeps_the_newer(
        self, api: Api, root: Path
    ) -> None:
        """Answered from the revision it holds, as every request is, and keeping nothing: the
        newer revision's derivation and the answers kept beside it stay."""
        older = api.session.revision
        assert older is not None
        assert post(api, "/api/edit", unit_edit(api, root, "Hz")).status == 200
        newer = api.session.revision
        assert newer is not None and newer.number > older.number
        kept = api._derive(newer)
        graph = get(api, "/api/graph")
        made = api._derive(older)
        assert made.number == older.number and made is not kept
        assert api._derive(newer) is kept
        assert get(api, "/api/graph") is graph

    def test_a_project_including_a_path_no_system_reads_is_answered(self, tmp_path: Path) -> None:
        """Its state, and its findings: the path is resolved by the loader's own rule, which hands
        such a path back as it is, where resolving it raised and the state answered a server
        error."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b\u0000.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
            },
        )
        state = get(api, "/api/state")
        assert state.status == 200, state.body
        assert [Path(file["path"]).name for file in state.body["files"]] == [
            "a.ddd.json",
            "b\u0000.ddd.json",
            "p.ddd.json",
        ]
        findings = get(api, "/api/findings").body["findings"]
        assert [(Path(found["file"]).name, found["check"]) for found in findings] == [
            ("p.ddd.json", "file-not-found")
        ]


BARE_PLUGIN_SOURCE = 'from ddd.plugins import Plugin\n\nPLUGIN = Plugin(name="plug")\n'
"""A plugin that loads and files nothing: what tells it changed is its bytes alone."""


class TestWhilePluginChangedStands:
    """``plugin-changed``, an error by default, is filed once the analysis has run, and no plan or
    edit of ``ddd gui`` is refused because an error stands - each judges what a change does, never
    what is standing. The one answer it changes is the Compare tab's, whose verdict counts the
    project's own errors as ``ddd compare`` counts them."""

    def test_a_plan_an_edit_and_a_removal_are_answered_and_the_verdict_alone_refuses(
        self, tmp_path: Path
    ) -> None:
        write_tree(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json", plugins=["plug.py"]),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
                "b.ddd.json": component("B", declare("input", "Speed", unit="rpm")),
            },
        )
        plugin = tmp_path / "plug.py"
        plugin.write_text(BARE_PLUGIN_SOURCE, encoding="utf-8")
        baseline = tmp_path / "baseline.json"
        dumped = ["dump", posix(tmp_path, "p.ddd.json"), "-o", str(baseline)]
        assert main([*dumped, "-W", "missing-id=ignore"]) == EXIT_OK
        session = Session(tmp_path)
        session.open(tmp_path / "p.ddd.json")
        api = Api(session, tmp_path / "p.ddd.json", wait_seconds=0.05)
        plugin.write_text(f"{BARE_PLUGIN_SOURCE}# saved again\n", encoding="utf-8")
        assert session.poll() is True
        standing = [found for found in every_finding(api) if found["severity"] == "error"]
        assert [(Path(found["file"]).name, found["check"]) for found in standing] == [
            ("plug.py", "plugin-changed")
        ]
        compared = get(api, "/api/compare", baseline=str(baseline))
        assert compared.status == 200
        assert (compared.body["findings"], compared.body["own_errors"]) == ([], 1)
        assert compared.body["verdict"] is False
        planned = get(api, "/api/settle", name="Speed", key="unit", raw='"Hz"')
        assert planned.status == 200
        assert applied(api, planned.body, "the unit of Speed").status == 200
        assert "plugin-changed" in {found["check"] for found in every_finding(api)}
        removal = get(api, "/api/files-plan", action="remove", path=posix(tmp_path, "b.ddd.json"))
        assert removal.status == 200
        assert removal.body["unjudged"] is None

    def test_a_plugin_of_the_baseline_is_told_among_the_baselines_findings(
        self, tmp_path: Path
    ) -> None:
        """The other side of the comparison: a row of the baseline's, which leads nowhere in the
        open project, and no error of the project's own."""
        write_tree(
            tmp_path,
            {
                f"{side}/{name}": content
                for side in ("old", "new")
                for name, content in {
                    "p.ddd.json": project("P", "a.ddd.json", plugins=["plug.py"]),
                    "a.ddd.json": component("A", declare("local", "Speed", unit="rpm")),
                }.items()
            },
        )
        for side in ("old", "new"):
            (tmp_path / side / "plug.py").write_text(BARE_PLUGIN_SOURCE, encoding="utf-8")
        session = Session(tmp_path)
        session.open(tmp_path / "new" / "p.ddd.json")
        api = Api(session, tmp_path / "new" / "p.ddd.json", wait_seconds=0.05)
        baseline = posix(tmp_path, "old/p.ddd.json")
        before = get(api, "/api/compare", baseline=baseline).body
        assert before["verdict"] is True
        assert (before["findings"], before["baseline_findings"]) == ([], [])
        saved = f"{BARE_PLUGIN_SOURCE}# saved again\n"
        (tmp_path / "old" / "plug.py").write_text(saved, encoding="utf-8")
        answered = get(api, "/api/compare", baseline=baseline)
        assert answered.status == 200
        assert (answered.body["verdict"], answered.body["findings"]) == (False, [])
        assert answered.body["own_errors"] == 0
        (told,) = answered.body["baseline_findings"]
        assert (told["severity"], told["check"], told["route"]) == ("error", "plugin-changed", None)
        assert told["file"] == posix(tmp_path, "old/plug.py")
        assert "plugin-changed" not in {found["check"] for found in every_finding(api)}


def listed_entries(api: Api) -> list[dict[str, Any]]:
    """The root's includes as ``GET /api/files`` lists them now."""
    entries: list[dict[str, Any]] = get(api, "/api/files").body["entries"]
    return entries


class TestAFilesPlanCarriesWhatItChanges:
    """``appended`` and ``removed``: the row New file or Add appends and the key Remove takes out,
    as ``GET /api/files`` keys them - the page holds both as they come, and joins nothing."""

    @pytest.mark.parametrize(
        "entry",
        [
            pytest.param("sub/x1.ddd.json", id="as the file is spelt"),
            pytest.param("./sub//../sub/x1.ddd.json", id="with a dot, a dot dot and a doubled /"),
            pytest.param("SUB/X1.DDD.JSON", id="in other capitals"),
            pytest.param("sub\\x1.ddd.json", id="with a backslash"),
            pytest.param("link/x1.ddd.json", id="through a directory link"),
            pytest.param("{root}/sub/x1.ddd.json", id="rooted"),
        ],
    )
    def test_an_add_carries_the_row_the_list_shows_once_the_edit_is_made(
        self, tmp_path: Path, entry: str
    ) -> None:
        """Field for field, the row the plan sends is the entry the list has after the edit. The
        file is written under its own spelling and under the capitals': one file where the file
        system ignores case, two where it does not - so the key is where the entry leads on both,
        which the entry's words joined to the directory is not on the first."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A"),
                "sub/x1.ddd.json": component("X1"),
                "SUB/X1.DDD.JSON": component("X1"),
                "real/x1.ddd.json": component("X1"),
            },
        )
        directory_link(tmp_path / "link", tmp_path / "real")
        before = listed_entries(api)
        typed = entry.format(root=tmp_path.as_posix())
        reply = files_plan(api, "add", path=typed)
        assert reply.status == 200
        assert reply.body["removed"] is None
        appended = reply.body["appended"]
        assert appended["key"] == posix(tmp_path, spelled_with_slashes(typed))
        assert appended["findings"] == 0
        assert applied(api, reply.body).status == 200
        after = listed_entries(api)
        assert after[:-1] == before
        assert after[-1] == appended

    @pytest.mark.parametrize("kind", ["component", "units", "types"])
    def test_a_create_carries_the_row_for_the_file_it_makes(
        self, tmp_path: Path, kind: str
    ) -> None:
        """The file is not there when the plan is made, and its row says it names a file and
        brings it, as the list will once the edit has written it."""
        api = opened(
            tmp_path,
            {"p.ddd.json": project("P", "a.ddd.json"), "a.ddd.json": component("A")},
        )
        asked = {"kind": kind, "name": "fresh"}
        if kind == "component":
            asked["component"] = "Fresh"
        reply = files_plan(api, "create", **asked)
        assert reply.status == 200
        created = posix(tmp_path, "fresh.ddd.json")
        assert reply.body["appended"] == {
            "index": 1,
            "entry": "fresh.ddd.json",
            "names": True,
            "key": created,
            "files": [created],
            "findings": 0,
        }
        assert reply.body["removed"] is None
        assert applied(api, reply.body).status == 200
        assert listed_entries(api)[-1] == reply.body["appended"]

    def test_an_add_to_a_description_with_no_includes_carries_the_first_row(
        self, tmp_path: Path
    ) -> None:
        api = opened(
            tmp_path, {"p.ddd.json": {"project": {"name": "P"}}, "x1.ddd.json": component("X1")}
        )
        reply = files_plan(api, "add", path="x1.ddd.json")
        assert reply.body["appended"]["index"] == 0
        assert applied(api, reply.body).status == 200
        assert listed_entries(api) == [reply.body["appended"]]

    def test_an_add_the_analysis_did_not_judge_carries_its_row_too(self, tmp_path: Path) -> None:
        api = opened(tmp_path, {**READER_OF_A_BROKEN_WRITER, "c.ddd.json": component("C")})
        reply = files_plan(api, "add", path="c.ddd.json")
        assert reply.body["unjudged"] == UNJUDGED_ADDING
        assert reply.body["appended"]["entry"] == "c.ddd.json"

    @pytest.mark.parametrize(
        "spelled",
        [
            pytest.param("{root}/sub/x1.ddd.json", id="as listed"),
            pytest.param("{root}/sub/../sub/x1.ddd.json", id="through a dot dot"),
            pytest.param("{root}/link/x1.ddd.json", id="through a directory link"),
        ],
    )
    def test_a_remove_carries_the_key_the_list_gives_its_entries(
        self, tmp_path: Path, spelled: str
    ) -> None:
        """Asked by the listed key, by a path through ``..`` and by a path through a directory
        link - none of them resolved before it is sent - the plan answers the key the list has
        for the entries it takes out, and the list, once the edit is made, has none of it."""
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "sub/x1.ddd.json", "./sub/x1.ddd.json"),
                "a.ddd.json": component("A"),
                "sub/x1.ddd.json": component("X1"),
            },
        )
        directory_link(tmp_path / "link", tmp_path / "sub")
        listed = listed_entries(api)
        key = listed[1]["key"]
        assert listed[2]["key"] == key
        reply = files_plan(api, "remove", path=spelled.format(root=tmp_path.as_posix()))
        assert reply.status == 200
        assert reply.body["appended"] is None
        assert reply.body["removed"] == key
        assert applied(api, reply.body).status == 200
        assert [entry["key"] for entry in listed_entries(api)] == [listed[0]["key"]]

    def test_a_remove_the_analysis_did_not_judge_carries_its_key_too(self, tmp_path: Path) -> None:
        api = opened(tmp_path, READER_OF_A_BROKEN_WRITER)
        reply = files_plan(api, "remove", path=posix(tmp_path, "lib/b.ddd.json"))
        assert reply.body["unjudged"] == UNJUDGED_REMOVING
        assert reply.body["removed"] == posix(tmp_path, "lib/b.ddd.json")


class TestAValuesReplySaysWhyAGridIsReadOnly:
    """``read_only`` on ``GET /api/values``: the sentence the grid's cells and table are refused
    with, spelt once on the server, and ``None`` where one declaration produces the grid."""

    def test_each_cause_is_the_refusals_own_sentence(self, tmp_path: Path) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json", "b.ddd.json"),
                "a.ddd.json": component(
                    "A",
                    declare("input", "Orphan", kind="value_block", dimensions=[2]),
                    declare("output", "Twin", kind="value_block", dimensions=[2], init=[1, 2]),
                    declare("output", "Solo", kind="value_block", dimensions=[2], init=[1, 2]),
                ),
                "b.ddd.json": component(
                    "B", declare("output", "Twin", kind="value_block", dimensions=[2], init=[3, 4])
                ),
            },
        )
        solo = get(api, "/api/values", name="Solo").body
        assert (solo["file"] is not None, solo["read_only"]) == (True, None)
        for name, says in (
            ("Orphan", "nothing produces 'Orphan', so it has no values to set"),
            (
                "Twin",
                "'Twin' is produced in more than one place, so there is no one file to set it in",
            ),
        ):
            grid = get(api, "/api/values", name=name).body
            assert (grid["file"], grid["read_only"]) == (None, says)
            cell = get(api, "/api/value-plan", name=name, at="[0]", raw="1")
            table = get(api, "/api/values-plan", name=name, raw="1,2")
            assert [(reply.status, reply.body["message"]) for reply in (cell, table)] == [
                (409, says),
                (409, says),
            ]


class TestAUnitsReplyNamesTheFileAdoptingWrites:
    def test_the_name_is_the_one_adopting_writes(self, tmp_path: Path) -> None:
        api = opened(
            tmp_path,
            {
                "p.ddd.json": project("P", "a.ddd.json"),
                "a.ddd.json": component("A", declare("output", "Speed", unit="rpm")),
            },
        )
        body = get(api, "/api/units").body
        assert body["adopts"] == ADOPTED == "units.ddd.json"
        plan = get(api, "/api/unit-plan", action="adopt")
        written = [Path(change["file"]).name for change in plan.body["changes"]]
        assert body["adopts"] in written
