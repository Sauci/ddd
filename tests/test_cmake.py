"""The CMake module, configured and built rather than read.

``cmake/Ddd.cmake`` is the largest piece of DDD that no unit test can reach: it is CMake code,
and everything else in this suite that touches it checks what the file says, not what it does.
So it is run here, with the ``cmake`` the development requirements install, over the shipped
example and over small projects written into the temporary directory - one collecting its
components through the link graph and naming a plugin with ``PLUGINS``, one handing the tool a
hand-written project description that names its own plugin, and several written to exercise
one keyword each. What is asserted is what a build would see: the files the generation writes,
the project description the module assembles, the schemas it closes over the plugins, a
rebuild that notices an edited plugin, and what the build after an edit compiles and what the
image it links then reads.

A configure and a build cost seconds each, and this file is nearly two thirds of the suite's
runtime, so a class whose tests ask several questions of one tree configures and builds it once
in a class-scoped fixture and hands each test what that left behind. A class whose tests need
different calls, or that edit the tree and build again, keeps a tree per test - which is what
the ``tmp_path`` ones below are.

Not skipped when ``cmake`` is missing: it comes from ``requirements-dev.txt``, and a test that
skips when a tool is absent reports success without having run. The generator is ninja, from
the same requirements: the module refuses a multi-config generator, which is what cmake
defaults to on Windows, and a compiler is named explicitly where ``cl`` is not on the path,
which is a GitHub runner with MinGW's ``gcc`` and no developer prompt. The story of the build
after an edit is told under the platform's Makefile generator as well, with a ``make`` no
requirements file installs: GNU make on Linux, and MinGW's ``mingw32-make`` beside that ``gcc``
on Windows.

The requirements bring the newest ``cmake``, and ci runs this file once more with each of the
oldest two the module takes: 3.20, and 3.30 where the components of an image are collected. A
test that registers a component, or has the module collect them, is marked ``needs_cmake_3_30``,
and 3.20 runs every other: a listing that takes no more than it says so to cmake, with
``cmake_minimum_required(VERSION 3.20...3.30)``.
"""

from __future__ import annotations

import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, ClassVar, Literal

import pytest
from build_address_fixtures import ORACLE, PROJECT, SYMBOLS, addresses_of, oracle_of, root_of

from a2l_reader import read_a2l, read_every_a2l
from conftest import DESCRIPTION_NAMES, EXAMPLES, declare, directory_drive, directory_link
from ddd import __version__
from ddd.loading import named_as_a_description
from test_cli import NO_ADDRESS_SOURCE, a2l_addresses

pytestmark = pytest.mark.slow
"""Every test here, which ``-m "not slow"`` leaves out: the short loop of the developer page."""

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(sysconfig.get_path("scripts"))
"""Where this interpreter's console scripts live: the venv's bin, or Scripts beside python.exe."""
CMAKE = shutil.which("cmake", path=str(SCRIPTS)) or shutil.which("cmake") or str(SCRIPTS / "cmake")
NINJA = shutil.which("ninja", path=str(SCRIPTS)) or shutil.which("ninja") or str(SCRIPTS / "ninja")
DDD = SCRIPTS / ("ddd.exe" if os.name == "nt" else "ddd")
"""The console script of this environment, handed to the module so that it runs this tree."""


def release() -> tuple[int, int]:
    """The release of the cmake that these tests run, ``(4, 4)`` say, for the few things that an old
    one does otherwise."""
    run = subprocess.run([CMAKE, "--version"], capture_output=True, text=True, check=True)
    said = re.match(r"cmake version (\d+)\.(\d+)", run.stdout)
    assert said is not None, run.stdout
    return int(said[1]), int(said[2])


def compiler() -> list[str]:
    """``-DCMAKE_C_COMPILER=gcc`` where MSVC is not set up but MinGW is, else cmake's own pick."""
    if shutil.which("cl") is None and (gcc := shutil.which("gcc")):
        return [f"-DCMAKE_C_COMPILER={Path(gcc).as_posix()}"]
    return []


LAYOUT = EXAMPLES / "layout"
PLUGIN = EXAMPLES / "plugins" / "ddd_layout.py"
TEMPLATES = EXAMPLES / "templates"


FIVE_MINUTES = 300
"""How long one cmake invocation may take, in seconds, which none comes near: a configure that
never ends fails its test, and does not keep the suite until the memory is full."""


CONSOLE = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
"""On Windows each cmake has a console of its own, in the code page of the system as a user's is.
That of GitHub's runners is in UTF-8, where what CMake reads in the code page is right by chance."""


def cmake(*arguments: str, cwd: Path, site: Path | None = None) -> subprocess.CompletedProcess[str]:
    """One cmake invocation, its output kept for the failure message. ``site`` is a directory
    the tool may import modules from, as an installed plugin is. A build that succeeds has each
    a2l in its build directory read by the reader of the tests, whether a test opens it or not."""
    path = os.pathsep.join([str(ROOT / "src"), *([str(site)] if site else [])])
    env = {**os.environ, "PYTHONPATH": path, "PYTHONUTF8": "1"}
    run = subprocess.run(
        [CMAKE, *arguments],
        cwd=cwd,
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=FIVE_MINUTES,
        creationflags=CONSOLE,
    )
    if arguments[:1] == ("--build",) and run.returncode == 0:
        read_every_a2l(cwd / arguments[1])
    return run


MAKE = "MinGW Makefiles" if os.name == "nt" else "Unix Makefiles"
"""The platform's Makefile generator, which the module takes like any single-config one."""


def make_program() -> str:
    """The ``make`` that :data:`MAKE` runs: ``mingw32-make`` on Windows, from the MinGW whose
    ``gcc`` the suite compiles with there, else ``make``; its bare name where none is found,
    which :func:`test_the_tools_this_module_runs_exist` then names as missing."""
    name = "mingw32-make" if os.name == "nt" else "make"
    gcc = shutil.which("gcc")
    beside = shutil.which(name, path=str(Path(gcc).parent)) if gcc else None
    return beside or shutil.which(name) or name


MAKE_PROGRAMS = {"Ninja": NINJA, "Ninja Multi-Config": NINJA, MAKE: make_program()}
"""The build tool each generator the suite configures with runs, by the generator's name."""

TO_THE_SECOND = {MAKE} if os.name == "nt" else set()
"""The generators whose build tool may compare files' times to the whole second - a ``make``
built for Windows - to which a file edited in the second a build ended is no newer than what
that build wrote, nor a header the next build writes than the object the last one compiled
from it. A :class:`Story` sets its whole tree back after each of their builds (:func:`set_back`)
rather than wait for the clock to leave that second."""

SET_BACK_NS = 2_000_000_000
"""How far :func:`set_back` moves every file back: two whole seconds, so that what is written
next is newer to the second, even on a filesystem keeping times to two seconds."""


def set_back(root: Path) -> None:
    """Every file below ``root`` older by :data:`SET_BACK_NS`, each by the same amount, so that
    their order - which a build reads - is kept, and what is written next, by the test or by the
    build after, is newer than all of them to the second."""
    for path in root.rglob("*"):
        if path.is_file():
            times = path.stat()
            os.utime(path, ns=(times.st_atime_ns - SET_BACK_NS, times.st_mtime_ns - SET_BACK_NS))


def attempt(
    source: Path,
    build: Path,
    *definitions: str,
    generator: str = "Ninja",
    site: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """One configure, whether or not it is expected to succeed."""
    return cmake(
        "-S",
        str(source),
        "-B",
        str(build),
        "-G",
        generator,
        f"-DCMAKE_MAKE_PROGRAM={MAKE_PROGRAMS[generator]}",
        f"-DDDD_EXECUTABLE={DDD.as_posix()}",
        *compiler(),
        *definitions,
        cwd=source,
        site=site,
    )


def stopped(run: subprocess.CompletedProcess[str]) -> str:
    """What a configure stopped on, on one line, cmake folding a message to a width of its own.

    Not what it said before: a refusal that only warned would let the call go on, and stop on
    something else a step later."""
    said = " ".join((run.stdout + run.stderr).split())
    assert run.returncode != 0, said
    return said.partition("CMake Error")[2]


def configure(
    source: Path, build: Path, *definitions: str, generator: str = "Ninja"
) -> subprocess.CompletedProcess[str]:
    run = attempt(source, build, *definitions, generator=generator)
    assert run.returncode == 0, run.stdout + run.stderr
    return run


def build(build_dir: Path, *targets: str) -> str:
    target = ["--target", *targets] if targets else []
    run = cmake("--build", str(build_dir), *target, cwd=build_dir)
    assert run.returncode == 0, run.stdout + run.stderr
    return run.stdout + run.stderr


def closed_over_layout(schema_file: Path) -> bool:
    """Whether the component schema published carries the layout plugin's model."""
    schema = json.loads(schema_file.read_text(encoding="utf-8"))
    measurement = schema["$defs"]["Measurement"]["properties"]["extensions"]
    return "layout" in measurement.get("properties", {})


def edit_plugin(plugin: Path) -> None:
    """A change a build has to notice: the header the plugin writes changes its first line."""
    source = plugin.read_text(encoding="utf-8")
    phrase = "one entry per stamped object, by key"
    assert source.count(phrase) == 1, "the example plugin no longer writes that header line"
    plugin.write_text(source.replace(phrase, phrase + ", edited"), encoding="utf-8")


def add_an_unproduced_input(description: Path) -> None:
    """An input no component produces: ``missing-producer``, an error of the analysis rather
    than of the reading, so the project still resolves to a dictionary that could be dumped."""
    written = json.loads(description.read_text(encoding="utf-8"))
    written["component"]["interface"].append(declare("input", "Unproduced"))
    description.write_text(json.dumps(written, indent=2), encoding="utf-8")


@pytest.mark.needs_cmake_3_30
class TestTheShippedExample:
    def test_it_configures_builds_and_checks_each_component_alone(self, tmp_path: Path) -> None:
        """The example the build integration page shows is the example the suite builds."""
        configure(EXAMPLES / "cmake", tmp_path / "build")
        build(tmp_path / "build")
        generated = tmp_path / "build" / "ddd" / "firmware.elf"
        assert (generated / "ddd_globals.c").is_file()
        read_a2l(generated / "DemoDevice.a2l")
        assert (generated / "DemoDevice.ddd.json").is_file(), "the collected project description"
        assert (generated / "DemoDevice.dictionary.json").is_file(), "the dictionary it resolves to"
        # The per-component target runs the standalone check, which a lone component passes.
        build(tmp_path / "build", "sensor_hub.ddd")


BUILD_PAGE = ROOT / "docs" / "build_integration.rst"
"""The page whose recipes two of the classes below run rather than paraphrase."""


def example_project(tmp_path: Path) -> Path:
    """``examples/cmake`` beside the description and template directories it points at.

    Copied rather than built in place, because these tests edit the ``CMakeLists.txt`` the
    page shows; the relative paths it reaches its neighbours by are rewritten to the copies.
    """
    source = tmp_path / "example"
    shutil.copytree(EXAMPLES / "cmake", source)
    shutil.copytree(EXAMPLES / "demo", tmp_path / "demo")
    shutil.copytree(TEMPLATES, tmp_path / "templates")
    listing = source / "CMakeLists.txt"
    text = listing.read_text(encoding="utf-8")
    for spelling, replacement in (
        ("${CMAKE_CURRENT_SOURCE_DIR}/../../cmake", (ROOT / "cmake").as_posix()),
        ("${CMAKE_CURRENT_SOURCE_DIR}/../demo", (tmp_path / "demo").as_posix()),
        ("${CMAKE_CURRENT_SOURCE_DIR}/../templates", (tmp_path / "templates").as_posix()),
    ):
        assert spelling in text, f"the example no longer names {spelling}"
        text = text.replace(spelling, replacement)
    listing.write_text(text, encoding="utf-8")
    return source


def documented_block(opening: str) -> str:
    """The code block of the build page that begins with ``opening``, dedented.

    Read out of the page rather than copied into this file: what these tests run then *is*
    what the page tells a reader to write, and a page that drifts from it fails here.
    """
    lines = BUILD_PAGE.read_text(encoding="utf-8").splitlines()
    start = next(index for index, line in enumerate(lines) if line.strip().startswith(opening))
    indent = len(lines[start]) - len(lines[start].lstrip())
    block: list[str] = []
    for line in lines[start:]:
        if line.strip() and len(line) - len(line.lstrip()) < indent:
            break
        block.append(line[indent:] if line.strip() else "")
    return "\n".join(block).rstrip() + "\n"


def address_map_recipe(image: str) -> tuple[str, str]:
    """The build page's address map recipe, for ``image`` where the page writes
    ``firmware.elf``: what comes before the ``ddd_generate`` call, which names the map, and the
    step after the link that extracts it, running the page's ``cmake/AddressMap.cmake``."""
    recipe = documented_block("set(address_map")
    assert 'ADDRESS_MAP "${address_map}"' in recipe, "the page no longer names the map so"
    before = recipe.split("ddd_generate(")[0]
    step = "add_custom_command(" + recipe.split("add_custom_command(", 1)[1]
    return before.replace("firmware.elf", image), step.replace("firmware.elf", image)


def based_low(image: str) -> str:
    """The link options basing ``image`` where a 32 bit ``ECU_ADDRESS`` holds its addresses.

    A 64 bit image is based above 4 GB - 0x140000000 on Windows, and wherever the loader cares
    to put a position independent executable on linux - which no ECU_ADDRESS holds; an
    embedded image is not, and it is an embedded image the a2l describes. A GNU toolchain from
    end to end, since the recipe reads the nm of binutils as the page says, but the option is
    the object format's rather than the toolchain's: `ld` writing PE takes a base to write at,
    `ld` writing ELF places a non relocatable executable at 0x400000 on its own and has no
    `--image-base` at all.
    """
    return (
        "if(WIN32 AND NOT MSVC)\n"
        f'    target_link_options({image} PRIVATE "-Wl,--image-base,0x400000")\n'
        "elseif(NOT MSVC)\n"
        f'    target_link_options({image} PRIVATE "-no-pie")\n'
        "endif()\n"
    )


@dataclass(frozen=True)
class Dropped:
    """What the five steps of the class below left behind, for its two tests to read."""

    generated: Path
    built: bool
    """Whether the header of the component that later left was there while it was linked."""

    cleaned: tuple[bool, bool]
    """After ``ninja -t clean``: whether the header, and whether a declared output, survived."""

    described: dict[str, Any]
    """The collected project description, once the component had left the link graph."""

    rebuilt: tuple[int, str]
    """The exit code and output of the build after that, which has to fail."""


@pytest.mark.needs_cmake_3_30
class TestAComponentThatLeavesTheImage:
    """The header of a component dropped from the link graph goes with it.

    The module declares the headers of the components an image links as it finds them when
    configured, so once a component is dropped from ``target_link_libraries`` and the configure has
    run again, nothing declares its header, and ``ninja -t clean`` does not take it.
    ``ddd generate`` takes it back: a generate that wrote what it rendered and removed nothing would
    leave it in the output directory, on the include path of every component, where a translation
    unit would go on compiling against the interface of a component the image no longer links.
    """

    def write(self, tmp_path: Path) -> Path:
        return example_project(tmp_path)

    def drop_the_event_logger(self, source: Path) -> None:
        """The trigger: the image stops linking one of its four components.

        ``missing-producer`` is relaxed with it, because ``UserInterface`` reads a value
        ``EventLogger`` produced: an image that deliberately links a subset of a project is
        exactly the run that relaxes it, and without that the generation would refuse to
        write anything and the question of what it leaves behind would never arise.
        """
        listing = source / "CMakeLists.txt"
        text = listing.read_text(encoding="utf-8")
        linked = "target_link_libraries(firmware.elf PRIVATE user_interface event_logger)"
        schemas = 'SCHEMA_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/schemas")'
        assert linked in text, "the example no longer links event_logger into the image"
        assert schemas in text, (
            "the example's ddd_generate() call no longer ends on SCHEMA_DIRECTORY"
        )
        text = text.replace(linked, linked.replace(" event_logger", ""))
        relaxed = schemas[:-1] + '\n             SEVERITY "missing-producer=ignore")'
        listing.write_text(text.replace(schemas, relaxed), encoding="utf-8")

    @pytest.fixture(scope="class")
    @staticmethod
    def dropped(tmp_path_factory: pytest.TempPathFactory) -> Dropped:
        """One story, told once: build, drop the component, clean, regenerate, build again.

        Both questions below are about the same five steps of the same tree - what the drop
        takes away, and what a clean in the middle of it does not lose - and each of them
        configuring and building the four-component example on its own costs seven seconds.
        """
        story = TestAComponentThatLeavesTheImage()
        source = story.write(tmp_path_factory.mktemp("leaving"))
        build_dir = source.parent / "build"
        configure(source, build_dir)
        build(build_dir)
        generated = build_dir / "ddd" / "firmware.elf"
        built = (generated / "EventLogger.h").is_file()
        story.drop_the_event_logger(source)
        # The clean before the regeneration: what it leaves behind is what the next
        # generation has to know it once wrote.
        build(build_dir, "clean")
        cleaned = (
            (generated / "EventLogger.h").is_file(),
            (generated / "ddd_globals.c").exists(),
        )
        build(build_dir, "firmware_ddd_generation")
        described = json.loads((generated / "DemoDevice.ddd.json").read_text(encoding="utf-8"))
        run = cmake("--build", str(build_dir), cwd=build_dir)
        return Dropped(
            generated=generated,
            built=built,
            cleaned=cleaned,
            described=described,
            rebuilt=(run.returncode, run.stdout + run.stderr),
        )

    def test_its_header_is_removed_and_stops_compiling(self, dropped: Dropped) -> None:
        """The whole build first, which is what proves the header was usable: ``event_logger.c``
        includes ``EventLogger.h`` and compiled against it. After the drop it cannot, which is
        what keeps the include path to the components of the image the build page describes.
        """
        generated = dropped.generated
        assert dropped.built, "the header of a linked component was never written"
        includes = dropped.described["project"]["includes"]
        assert not any("event_logger" in entry for entry in includes)
        assert not (generated / "EventLogger.h").exists(), "the header of a component that left"
        assert (generated / "SensorHub.h").is_file(), "the components that stayed keep theirs"

        code, output = dropped.rebuilt
        assert code != 0, "a component the image no longer links still compiled"
        assert "EventLogger.h" in output

    def test_a_clean_does_not_lose_what_the_next_build_has_to_take_back(
        self, dropped: Dropped
    ) -> None:
        """``ninja -t clean`` removes the files the module declares, and the configure ninja
        runs before it no longer declares the header of the component that left: the clean
        leaves that header, so the record of it has to survive the clean too - which it does,
        being declared by nothing."""
        assert dropped.cleaned == (True, False), (
            "a clean either took the header of the component that left, or left the outputs "
            "the module declares"
        )
        assert not (dropped.generated / "EventLogger.h").exists(), "the generation after it"
        assert (dropped.generated / "ddd_globals.c").is_file()


STORY_GENERATORS = ["Ninja", MAKE]
"""The generators the story of the build after an edit is told under: ninja, which restats
what a step wrote, and the platform's make, which has nothing of the kind.

A case the configure decides alone - a refusal, a warning - is told under ninja alone: the
module reads a call alike under every generator, and a configure is what a case costs most of,
several times over on a Windows leg."""

Linked = Literal[
    "before the call",
    "after the call",
    "in a call it defers",
    "from the parent",
    "in a call the parent defers",
    "through a library defined later",
]
"""Where the image of a :class:`Story` is linked to its components (``Shape.linked``)."""


@dataclass(frozen=True)
class Shape:
    """How a :class:`Story` hands the module its components, a field for each way it can differ.

    A case a later edit needs - a plugin a project names, an include that is a wildcard - is one
    more value of a field rather than one more branch of the listing.
    """

    project: bool = False
    """A hand written project lists the components (``PROJECT``); otherwise they are collected
    from the link graph."""

    registered: bool = True
    """The components register their descriptions on their targets, which collecting them
    needs; a hand written project may do without, linking the headers into its libraries
    itself."""

    spare_linked: bool = False
    """The image links ``spare`` as well, a component a hand written project may leave out."""

    subdirectory: bool = False
    """The image is defined and generated in ``app/``, which the top directory adds once the
    components are defined; the two late links below put it there too."""

    linked: Linked = "before the call"
    """Where the image is linked to ``bundle``: before or after the call, in the directory
    calling ``ddd_generate``, or in a call that this directory defers, which registers the
    components as well; from the parent, the top directory linking it once ``app/`` is done, or
    in a call it defers; or through a library defined later, the image linking in ``app/`` a
    ``platform`` the top directory defines afterwards."""

    described_by_the_build: bool = False
    """The logger's description is copied into the build tree by the build, so it is not there
    when the build is first configured."""

    units_by_the_build: bool = False
    """The device's units file is copied into the build tree by the build, as the logger's
    description is above: a vocabulary the first configure cannot read."""

    registered_late: bool = False
    """The top directory registers the components once the directory generating the image is
    done, the image linking them in time."""

    traced: Literal["", "before the image", "after the image"] = ""
    """The image links ``trace`` in a build with debug information alone,
    ``$<$<CONFIG:Debug,RelWithDebInfo>:trace>``: a component the top directory defines and
    registers before it adds ``app/``, or once ``app/`` is done."""

    build_type: str = ""
    """``CMAKE_BUILD_TYPE``, which a ``$<CONFIG:...>`` link is read for; none where empty."""

    own_templates: bool = False
    """The story copies the shipped templates into ``templates/`` and generates from that copy,
    which a test may then edit."""

    includes: tuple[str, ...] = (
        "components/sensor.ddd.json",
        "components/logger.ddd.json",
        "components/units.ddd.json",
    )
    """What a hand written project includes, relative to it: the image's components, which live
    in ``components/`` apart from every other description a pattern could match."""

    plugins: tuple[str, ...] = ()
    """The plugins of the project, a ``.py`` spec relative to the source directory: given with
    ``PLUGINS`` when collected, written into its ``plugins`` when hand written."""

    logger_file: str = "logger.ddd.json"
    """The name of the logger's description in ``components/``, whose case neither the tool nor
    ``ddd_add_component`` minds."""

    address_map: bool = False
    """The a2l takes its addresses from ``ADDRESS_MAP``, the map the build page's recipe extracts
    from the image once it is linked, the image based where an ``ECU_ADDRESS`` holds them."""

    severity: tuple[str, ...] = ()
    """``SEVERITY`` is given, each ``check=level`` of it."""

    strict: bool = False
    """``STRICT`` is given, so that a warning stops the build - ``address-missing`` among them."""

    copied: str = ""
    """The image property - ``DDD_DICTIONARY``, ``DDD_A2L`` - naming a generated file a step of
    the project copies to ``copied`` beside the image, depending on the file by its path alone,
    for a target ``copy`` built by default."""

    def takes_3_30(self) -> bool:
        """Whether the module needs CMake 3.30 for it: where a component is registered, whatever
        the image is generated from, and where the components are collected."""
        return self.registered or not self.project

    def in_a_subdirectory(self) -> bool:
        """Whether the image is defined and generated in ``app/`` rather than at the top."""
        return self.subdirectory or self.linked in (
            "from the parent",
            "in a call the parent defers",
            "through a library defined later",
        )


STORY_SHAPES = {
    "collected": Shape(),
    "linked after the call": Shape(linked="after the call"),
    "registered and linked in a call it defers": Shape(linked="in a call it defers"),
    "in a subdirectory": Shape(subdirectory=True),
    "project": Shape(project=True, registered=False),
}
"""The shapes the whole story is told for, under the names their tests are listed by."""

IN_CAPITALS = Shape(
    project=True,
    registered=False,
    logger_file="logger.DDD.JSON",
    includes=(
        "components/sensor.ddd.json",
        "components/logger.DDD.JSON",
        "components/units.ddd.json",
    ),
)
"""A hand written project whose logger's description is spelled in capitals, as a project kept
on a filesystem that does not mind may have it."""

REGISTERED_IN_CAPITALS = Shape(logger_file="logger.DDD.JSON")
"""The components collected from the link graph, the logger's description registered on its
target spelled in capitals."""

LINKING_MORE_THAN_IT_NAMES = Shape(project=True, spare_linked=True)
"""A hand written project whose components register too, for their own check targets, and
whose image links one the project leaves out."""

DESCRIBED_BY_THE_BUILD = Shape(described_by_the_build=True)
"""Collected, with the logger's description written by the build."""

UNITS_BY_THE_BUILD = Shape(units_by_the_build=True)
"""Collected, with the device's units file written by the build."""

LINKED_LATE = {
    "from the parent": Shape(linked="from the parent"),
    "in a call the parent defers": Shape(linked="in a call the parent defers"),
    "through a library defined later": Shape(linked="through a library defined later"),
}
"""The shapes whose image reaches its components only once the directory generating it is done."""

REGISTERED_LATE = Shape(subdirectory=True, registered_late=True)
"""The image generated in ``app/``, linked in time, its components registered once ``app/`` is
done."""

TRACE_C = "int trace(void);\n\nint trace(void)\n{\n    return 0;\n}\n"
"""The traced component's code, which reads no generated header."""

MAPPED = Shape(address_map=True, strict=True)
"""Collected, under ``STRICT``, the a2l's addresses read out of the map the page's recipe
extracts after the link."""

COMPILED = re.compile(r"Building C object \S*?(\w+\.c)\.o(?:bj)?\b")
"""A compile in a build's log, read back as the c file compiled, whichever generator wrote it."""

SENSOR_C = """#include "Sensor.h"

void sensor_step(void);

void sensor_step(void)
{{
    Sample = {value}u;
}}
"""
"""The writer, whose stored value is the edit a story makes to the c."""

LOGGER_C = """#include "Logger.h"

unsigned long logger_reads(void);

unsigned long logger_reads(void)
{
    return (unsigned long)Sample;
}
"""
"""The reader, never edited: it reads what its header said when it was last compiled."""

STORY_MAIN = """#include <stdio.h>

void sensor_step(void);
unsigned long logger_reads(void);

int main(void)
{
    sensor_step();
    printf("logged %lu\\n", logger_reads());
    return 0;
}
"""

STORY_UNITS = {"units": [{"unit": "rpm", "description": "rotational speed"}]}
"""The device's vocabulary: registered, read by the generation, and naming no component."""


@dataclass(frozen=True)
class Step:
    """One build of a :class:`Story`, and what the image it left behind printed."""

    code: int
    output: str
    compiled: frozenset[str]
    """The c files the build compiled, by name: ``logger.c`` for its object, ``.o`` or ``.obj``."""

    printed: str
    """What the image printed when run after the build, or nothing where the build failed."""

    def generated(self) -> bool:
        return "Generating the data dictionary" in self.output

    def did_nothing(self) -> bool:
        """Nothing configured, generated, compiled, linked or read after the link, and a build
        that succeeded: one with nothing to do, read off what it did rather than off the words
        one build tool has for that. A build whose CMake re-run failed prints ``Configuring
        incomplete`` and compiles nothing, which is no build with nothing to do."""
        return (
            self.code == 0
            and "Configuring done" not in self.output
            and not self.generated()
            and not self.compiled
            and "Linking" not in self.output
            and "Reading the addresses of the a2l" not in self.output
        )


class Story:
    """``Sensor`` writes ``Sample`` and ``Logger`` reads it, in an image printing what it read.

    The link graph has every kind of edge the components of an image are found through: the
    image links ``bundle``, an interface library carrying the device's units, which links the
    sensor by its alias ``story::writer``; the sensor links the logger privately, which a
    static library passes on as ``$<LINK_ONLY:logger>``; and the logger links the sensor back
    by its own name, so the two use each other and the sensor is met under two names.
    ``Spare`` is registered and, unless the shape says otherwise, linked by no image, as the
    component of another image is. The image's components are described in ``components/``,
    ``Spare`` beside it.

    The :class:`Shape` is how the module is handed the components. A build is read back as a
    :class:`Step`, and the image is run after it, so that what the reader was compiled against
    is asked of the image rather than of the build's log.
    """

    def __init__(
        self, root: Path, shape: Shape, generator: str, *, configured: bool = True
    ) -> None:
        self.source = root
        self.site: Path | None = None
        """A directory the tool imports plugins from by their module name, where there is one."""
        self.components = root / "components"
        self.build_dir = root / "build"
        self.shape = shape
        self.generator = generator
        self.components.mkdir(parents=True, exist_ok=True)
        self.describe("uint8")
        self.write_sensor(200)
        (root / "logger.c").write_text(LOGGER_C, encoding="utf-8")
        (root / "spare.c").write_text("int spare(void) { return 0; }\n", encoding="utf-8")
        spare = {"component": {"name": "Spare", "interface": [declare("local", "SpareCount")]}}
        (root / "spare.ddd.json").write_text(json.dumps(spare, indent=2), encoding="utf-8")
        units = self.components / "units.ddd.json"
        units.write_text(json.dumps(STORY_UNITS, indent=2), encoding="utf-8")
        if shape.own_templates:
            shutil.copytree(TEMPLATES, root / "templates")
        if shape.traced:
            (root / "trace.c").write_text(TRACE_C, encoding="utf-8")
            trace = {"component": {"name": "Trace", "interface": [declare("local", "Traces")]}}
            (root / "trace.ddd.json").write_text(json.dumps(trace, indent=2), encoding="utf-8")
        if shape.project:
            project = {"project": {"name": "StoryDevice", "includes": list(shape.includes)}}
            if shape.plugins:
                project["project"]["plugins"] = list(shape.plugins)
            (root / "project.ddd.json").write_text(json.dumps(project), encoding="utf-8")
        images = root / "app" if shape.in_a_subdirectory() else root
        images.mkdir(exist_ok=True)
        (images / "main.c").write_text(STORY_MAIN, encoding="utf-8")
        if shape.address_map:
            (images / "cmake").mkdir()
            (images / "cmake" / "AddressMap.cmake").write_text(
                documented_block("# cmake/AddressMap.cmake"), encoding="utf-8"
            )
        if shape.in_a_subdirectory():
            (images / "CMakeLists.txt").write_text(self.image(), encoding="utf-8")
        (root / "CMakeLists.txt").write_text(self.listing(), encoding="utf-8")
        self.configured = self.reconfigure() if configured else ""
        """What the first configure printed, unless the story was written to be configured by
        the test, with :meth:`attempt`."""

    def generation(self) -> str:
        """The ``ddd_generate`` call, and the links a hand written project makes after it."""
        templates = f'TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"'
        if self.shape.own_templates:
            templates = 'TEMPLATE_DIRECTORY "${CMAKE_SOURCE_DIR}/templates"'
        if self.shape.address_map:
            templates += ' ADDRESS_MAP "${address_map}"'
        if self.shape.strict:
            templates += " STRICT"
        if self.shape.severity:
            templates += f" SEVERITY {' '.join(self.shape.severity)}"
        if self.shape.project:
            generation = (
                f'ddd_generate(img PROJECT "${{CMAKE_SOURCE_DIR}}/project.ddd.json" {templates})\n'
            )
            if self.shape.registered:
                return generation
            return (
                f"{generation}"
                "target_link_libraries(sensor PRIVATE img_ddd_headers)\n"
                "target_link_libraries(logger PRIVATE img_ddd_headers)\n"
            )
        plugins = "".join(f' "${{CMAKE_SOURCE_DIR}}/{spec}"' for spec in self.shape.plugins)
        plugins = f" PLUGINS{plugins}" if plugins else ""
        return f"ddd_generate(img NAME StoryDevice {templates}{plugins})\n"

    def registrations(self) -> str:
        """Each component's description on its target, where the shape registers them; the
        logger's, and the units file, are written by the build where it says so."""
        if not self.shape.registered:
            return ""
        here = "${CMAKE_CURRENT_SOURCE_DIR}"
        logger = f'"{here}/components/{self.shape.logger_file}"'
        units = f'"{here}/components/units.ddd.json"'
        written = ""
        if self.shape.described_by_the_build:
            copied, logger = logger, '"${CMAKE_CURRENT_BINARY_DIR}/logger.ddd.json"'
            written += self.written_by_the_build(copied, logger)
        if self.shape.units_by_the_build:
            copied, units = units, '"${CMAKE_CURRENT_BINARY_DIR}/units.ddd.json"'
            written += self.written_by_the_build(copied, units)
        return (
            f"{written}"
            f'ddd_add_component(sensor JSON "{here}/components/sensor.ddd.json")\n'
            f"ddd_add_component(logger JSON {logger})\n"
            f"ddd_add_component(bundle JSON {units})\n"
            f'ddd_add_component(spare JSON "{here}/spare.ddd.json")\n'
        )

    @staticmethod
    def written_by_the_build(copied: str, written: str) -> str:
        """The step of the build copying a description into the build tree."""
        return (
            f"add_custom_command(OUTPUT {written}\n"
            f'                   COMMAND "${{CMAKE_COMMAND}}" -E copy {copied} {written}\n'
            f"                   DEPENDS {copied}\n"
            "                   VERBATIM)\n"
        )

    def image(self) -> str:
        """Where the image is defined, linked and generated, in the order the shape says, and
        the page's recipe around the call where the a2l takes its addresses from a map."""
        linked = self.shape.linked
        spare = " spare" if self.shape.spare_linked else ""
        link = {
            "from the parent": "",
            "in a call the parent defers": "",
            "through a library defined later": "target_link_libraries(img PRIVATE platform)\n",
        }.get(linked, f"target_link_libraries(img PRIVATE bundle{spare})\n")
        if self.shape.traced:
            link += 'target_link_libraries(img PRIVATE "$<$<CONFIG:Debug,RelWithDebInfo>:trace>")\n'
        if linked == "in a call it defers":
            deferred = self.registrations() + link
            link = f"function(finish)\n{deferred}endfunction()\ncmake_language(DEFER CALL finish)\n"
        calls = [link, self.generation()]
        before, after = "", ""
        if self.shape.address_map:
            before, step = address_map_recipe("img")
            after = step + based_low("img")
        if self.shape.copied:
            copy = "${CMAKE_CURRENT_BINARY_DIR}/copied"
            after += (
                f"get_target_property(generated img {self.shape.copied})\n"
                f'add_custom_command(OUTPUT "{copy}"\n'
                '                   COMMAND "${CMAKE_COMMAND}" -E copy "${generated}"\n'
                f'                           "{copy}"\n'
                '                   DEPENDS "${generated}"\n'
                "                   VERBATIM)\n"
                f'add_custom_target(copy ALL DEPENDS "{copy}")\n'
            )
        return (
            "add_executable(img main.c)\n"
            + before
            + "".join(
                reversed(calls) if linked in ("after the call", "in a call it defers") else calls
            )
            + after
        )

    def listing(self) -> str:
        """The top directory's ``CMakeLists.txt``: the components, then the image or the
        subdirectory defining it, and whatever the top directory links, defines or registers
        once that is done."""
        image = self.image()
        if self.shape.in_a_subdirectory():
            image = "add_subdirectory(app)\n" + {
                "from the parent": "target_link_libraries(img PRIVATE bundle)\n",
                "in a call the parent defers": (
                    "cmake_language(DEFER CALL target_link_libraries img PRIVATE bundle)\n"
                ),
                "through a library defined later": (
                    "add_library(platform INTERFACE)\n"
                    "target_link_libraries(platform INTERFACE bundle)\n"
                ),
            }.get(self.shape.linked, "")
        registrations = self.registrations() if self.shape.linked != "in a call it defers" else ""
        if self.shape.registered_late:
            image, registrations = image + registrations, ""
        trace = (
            "add_library(trace STATIC trace.c)\n"
            'ddd_add_component(trace JSON "${CMAKE_CURRENT_SOURCE_DIR}/trace.ddd.json")\n'
        )
        if self.shape.traced == "before the image":
            image = trace + image
        elif self.shape.traced == "after the image":
            image += trace
        level = "3.30" if self.shape.takes_3_30() else "3.20...3.30"
        return f"""cmake_minimum_required(VERSION {level})
project(Story LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_library(sensor STATIC sensor.c)
add_library(story::writer ALIAS sensor)
add_library(logger STATIC logger.c)
target_link_libraries(sensor PRIVATE logger)
target_link_libraries(logger PRIVATE sensor)
add_library(bundle INTERFACE)
target_link_libraries(bundle INTERFACE story::writer)
add_library(spare STATIC spare.c)
{registrations}{image}"""

    def reshape(self, shape: Shape) -> None:
        """The project's ``CMakeLists.txt`` rewritten for another shape of the same layout, as
        a developer edits it: the build that follows configures again."""
        self.shape = shape
        if shape.in_a_subdirectory():
            (self.source / "app" / "CMakeLists.txt").write_text(self.image(), encoding="utf-8")
        (self.source / "CMakeLists.txt").write_text(self.listing(), encoding="utf-8")

    def description(self, name: str) -> Path:
        """Where the description of ``name``, ``"sensor"`` or ``"logger"``, is written."""
        return self.components / (
            self.shape.logger_file if name == "logger" else f"{name}.ddd.json"
        )

    def describe(self, datatype: str, *more: dict[str, Any]) -> None:
        """Both descriptions, ``Sample`` of ``datatype`` in each, and whatever more the sensor
        declares beside it. A description this leaves as it was is not written at all."""
        for name, scope, extra in (("Sensor", "output", more), ("Logger", "input", ())):
            described = {
                "component": {
                    "name": name,
                    "interface": [declare(scope, "Sample", datatype), *extra],
                }
            }
            path = self.description(name.lower())
            text = json.dumps(described, indent=2)
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                path.write_text(text, encoding="utf-8")

    def write_sensor(self, value: int) -> None:
        (self.source / "sensor.c").write_text(SENSOR_C.format(value=value), encoding="utf-8")

    def write_plugin(self, source: str) -> None:
        """The project's plugin, ``plug.py``, as the source says."""
        (self.source / "plug.py").write_text(source, encoding="utf-8")

    def attempt(self) -> subprocess.CompletedProcess[str]:
        """A configure of the tree, whether or not it is expected to succeed."""
        build_type = (
            [f"-DCMAKE_BUILD_TYPE={self.shape.build_type}"] if self.shape.build_type else []
        )
        return attempt(
            self.source, self.build_dir, *build_type, generator=self.generator, site=self.site
        )

    def reconfigure(self) -> str:
        """Configures the tree again, and answers with what the configure printed."""
        run = self.attempt()
        assert run.returncode == 0, run.stdout + run.stderr
        return run.stdout + run.stderr

    def images(self) -> Path:
        """The build directory the image is linked into, and generated in."""
        return self.build_dir / "app" if self.shape.in_a_subdirectory() else self.build_dir

    def image_file(self) -> Path:
        return self.images() / ("img.exe" if os.name == "nt" else "img")

    def a2l(self) -> str:
        """The a2l as the last build left it."""
        return read_a2l(self.images() / "ddd" / "img" / "StoryDevice.a2l")

    def placed(self) -> dict[str, int]:
        """Where the image the last build linked has each record of the a2l, as ``nm`` reads it
        - never through the map the build extracted, nor through DDD's reader."""
        found = addresses_of(self.image_file())
        return {symbol: found[symbol] for symbol in a2l_addresses(self.a2l())}

    def build(self) -> Step:
        run = self.build_target()
        output = run.stdout + run.stderr
        printed = ""
        if run.returncode == 0:
            image = self.image_file()
            shown = subprocess.run([str(image)], capture_output=True, text=True, check=False)
            assert shown.returncode == 0, shown.stdout + shown.stderr
            printed = shown.stdout.strip()
        return Step(run.returncode, output, frozenset(COMPILED.findall(output)), printed)

    def build_target(self, *targets: str) -> subprocess.CompletedProcess[str]:
        """One build, of the targets named or of everything, whether or not it succeeds; where
        the build tool reads times to the second, the tree is set back before the test edits
        anything (:data:`TO_THE_SECOND`)."""
        target = ["--target", *targets] if targets else []
        run = cmake("--build", str(self.build_dir), *target, cwd=self.build_dir, site=self.site)
        if self.generator in TO_THE_SECOND:
            set_back(self.source)
        return run


@dataclass(frozen=True)
class AfterAnEdit:
    """What the builds of one story left behind, in order, for the class below to read."""

    widened: Step
    """``Sample`` widened from ``uint8`` to ``uint16`` in both descriptions, the writer storing
    1234, which a byte cannot hold."""

    settled: Step
    """The build after it, nothing touched."""

    elsewhere: Step
    """``Sensor`` given a local of its own, which ``Logger.h`` does not show."""


class TestTheBuildAfterAnEdit:
    """A build after an edit rebuilds what the edit changed, and no more.

    The object of a component reading a generated header depends on the header the module declares
    for that component: ninja looks at every input before it runs anything, so an object that only
    waited for the generation would not see what it rewrote, and the build after a datatype change
    would compile the writer and the definitions, relink, and keep the reader compiled for the old
    type - exit 0, with only the build after that one compiling the reader again. Both modes, an
    image linked after the call that generates it, which is the link graph the module can only read
    once the directory is done, and an image generated in a directory of its own; and an image
    reaching its components only once that directory is done, which the configure refuses.
    """

    @pytest.fixture(
        scope="class",
        params=[
            pytest.param(
                (shape, generator),
                id=f"{name}, {generator}",
                marks=[pytest.mark.needs_cmake_3_30] if shape.takes_3_30() else [],
            )
            for name, shape in STORY_SHAPES.items()
            for generator in STORY_GENERATORS
        ],
    )
    @staticmethod
    def edited(
        request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
    ) -> AfterAnEdit:
        """One story per shape and generator: build, widen, build twice, edit the writer's
        description alone, build."""
        shape, generator = request.param
        story = Story(tmp_path_factory.mktemp("story"), shape, generator)
        first = story.build()
        assert first.code == 0 and first.printed == "logged 200", first.output
        story.describe("uint16")
        story.write_sensor(1234)
        widened = story.build()
        settled = story.build()
        story.describe("uint16", declare("local", "Ticks", "uint16"))
        return AfterAnEdit(widened, settled, story.build())

    def test_a_datatype_widened_in_both_descriptions_reaches_the_reader_in_one_build(
        self, edited: AfterAnEdit
    ) -> None:
        """``logger.c`` is not edited and has to be compiled again all the same, its header
        having changed: compiled against the old one, it reads the low byte of 1234."""
        widened = edited.widened
        assert widened.code == 0, widened.output
        assert "logger.c" in widened.compiled, widened.output
        assert widened.printed == "logged 1234"

    def test_the_build_after_it_has_nothing_to_do(self, edited: AfterAnEdit) -> None:
        """Every header the generation writes is one it declares, and the other way round: a
        header declared and never written - the one of a component another image links, say -
        is a generation at every build."""
        assert edited.settled.did_nothing(), edited.settled.output

    def test_an_edit_the_readers_header_does_not_show_recompiles_the_writer_alone(
        self, edited: AfterAnEdit
    ) -> None:
        """A local of ``Sensor`` rewrites ``Sensor.h`` and the definitions, and leaves
        ``Logger.h`` as it was, so ``sensor.c`` is compiled again, without an edit of its own,
        and ``logger.c`` is not: the granularity the generated headers are written for."""
        elsewhere = edited.elsewhere
        assert elsewhere.code == 0, elsewhere.output
        assert {"sensor.c", "ddd_globals.c"} <= elsewhere.compiled, elsewhere.output
        assert "logger.c" not in elsewhere.compiled, elsewhere.output

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_description_touched_and_left_as_it_was_runs_the_generation_once(
        self, tmp_path: Path, generator: str
    ) -> None:
        """A run that changes nothing leaves every file it would write as it was. Ninja looks
        at them again after the run and finds nothing to do; make has nothing of the kind, so
        the first file of the generation stayed older than the description, and every build
        after ran the whole analysis again - while CMake touched each other file of it after
        each run, ``ddd_types.h`` among them, and every component compiled again."""
        story = Story(tmp_path, STORY_SHAPES["collected"], generator)
        assert story.build().code == 0
        os.utime(story.description("sensor"))
        touched = story.build()
        assert touched.code == 0 and touched.generated(), touched.output
        assert not touched.compiled, touched.output
        assert story.build().did_nothing()

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_file_of_the_generation_deleted_by_hand_is_written_again(
        self, tmp_path: Path, generator: str
    ) -> None:
        """Ninja makes a declared file that is missing. Make, with a stamp the step's one output,
        does not: every build stops on the file until the stamp goes, and the rule of the file's
        own claims to generate nothing in the meantime. Deleting the stamp is the way back."""
        story = Story(tmp_path, STORY_SHAPES["collected"], generator)
        assert story.build().code == 0
        generated = story.images() / "ddd" / "img"
        (generated / "ddd_globals.c").unlink()
        deleted = story.build()
        if generator == "Ninja":
            assert deleted.code == 0 and deleted.generated(), deleted.output
        else:
            assert deleted.code != 0, deleted.output
            assert "Generating ddd/img/ddd_globals.c" not in deleted.output, deleted.output
            assert story.build().code != 0
            (generated / "ddd-generation.stamp").unlink()
            assert story.build().printed == "logged 200"
        assert (generated / "ddd_globals.c").is_file()

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize(
        "shape",
        [
            pytest.param(Shape(copied="DDD_DICTIONARY"), id="the dictionary"),
            pytest.param(
                Shape(address_map=True, strict=True, copied="DDD_A2L"),
                id="the a2l written after the link",
            ),
        ],
    )
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_step_reading_a_generated_file_by_its_path_reads_it_fresh(
        self, tmp_path: Path, generator: str, shape: Shape
    ) -> None:
        """A step of the project depending on a file of the generation by its path alone - the
        copy of the dictionary a delivery archives, say. Under make the file was the output of
        no rule once a stamp was the step's: in a fresh tree the step had nothing to make it
        with, and after an edit it copied the file the build before had left."""
        story = Story(tmp_path, shape, generator)
        copied = story.images() / "copied"

        def read() -> str:
            if shape.copied == "DDD_A2L":
                return read_a2l(copied)
            return copied.read_text(encoding="utf-8")

        first = story.build_target("copy")
        assert first.returncode == 0, first.stdout + first.stderr
        assert "Sample" in read()
        story.describe("uint8", declare("local", "Fresh"))
        again = story.build_target("copy")
        assert again.returncode == 0, again.stdout + again.stderr
        assert "Fresh" in read()

    @pytest.mark.needs_cmake_3_30
    def test_a_component_registered_after_the_directory_is_done_is_refused_as_such(
        self, tmp_path: Path
    ) -> None:
        """The image links its components in time, and the top directory registers them only
        once the directory generating it is done: no link was made late, and no library defined
        late, so the refusal names what did come late."""
        run = Story(tmp_path, REGISTERED_LATE, "Ninja", configured=False).attempt()
        said = " ".join((run.stdout + run.stderr).split())
        assert run.returncode != 0, said
        assert "through a link made" not in said, said
        assert (
            'ddd_generate: the component(s) "Logger", "Sensor" of "img" were registered after '
            f'"{(tmp_path / "app").as_posix()}" - where ddd_generate() is called - was done, on '
            "targets the image links in time. Their headers are not declared as outputs of the "
            "generation, so the build after one of them changed would compile the components "
            "reading it against the old one. Register the image's components before that "
            "directory is done."
        ) in said

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_link_for_another_build_type_is_no_late_link(
        self, tmp_path: Path, generator: str
    ) -> None:
        """``$<$<CONFIG:Debug,RelWithDebInfo>:trace>``, with ``trace`` defined once ``app/`` is
        done: a Release image does not link it, as CMake reads the link for the one build type a
        single-config generator has, and the module reads it so too. It was taken whatever its
        condition, and the Release configure refused a component its image does not link."""
        shape = Shape(subdirectory=True, traced="after the image", build_type="Release")
        story = Story(tmp_path, shape, generator)
        assert story.build().printed == "logged 200"
        assert story.build().did_nothing()

    @pytest.mark.needs_cmake_3_30
    def test_a_link_for_this_build_type_made_late_is_refused_saying_how_links_are_read(
        self, tmp_path: Path
    ) -> None:
        """The same link in a Debug configure is one the image makes, through a library defined
        late, and is refused; the refusal says how a link behind an expression is read."""
        shape = Shape(subdirectory=True, traced="after the image", build_type="Debug")
        run = Story(tmp_path, shape, "Ninja", configured=False).attempt()
        said = " ".join((run.stdout + run.stderr).split())
        assert run.returncode != 0, said
        assert 'reaches the component(s) "Trace" through a link made' in said, said
        assert (
            "A link behind a generator expression is taken whatever the expression comes to, "
            "the names being read when the build is configured, before CMake evaluates any; one "
            "behind $<CONFIG:...> alone is read for the CMAKE_BUILD_TYPE configured."
        ) in said

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_link_for_another_build_type_declares_no_header(
        self, tmp_path: Path, generator: str
    ) -> None:
        """With ``trace`` defined in time, the Release generation declared ``Trace.h``, which it
        never writes, the image not linking ``trace``: under ninja a byproduct missing after the
        run is one to make, so the generation ran at every build."""
        shape = Shape(subdirectory=True, traced="before the image", build_type="Release")
        story = Story(tmp_path, shape, generator)
        assert story.build().printed == "logged 200"
        assert story.build().did_nothing()

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize(
        "shape", [pytest.param(shape, id=name) for name, shape in LINKED_LATE.items()]
    )
    def test_a_component_reached_after_the_directory_is_done_stops_the_configure(
        self, tmp_path: Path, shape: Shape
    ) -> None:
        """The components are named once the directory calling ``ddd_generate`` is done, and
        an image linked to them only after that - by the directory above, or through a library
        it defines later - reached none of them then: their headers would go undeclared, and
        the build after one of them changed would compile its reader against the old one. The
        configure stops instead, once the top directory is done, naming them."""
        run = Story(tmp_path, shape, "Ninja", configured=False).attempt()
        said = " ".join((run.stdout + run.stderr).split())
        assert run.returncode != 0, said
        assert (
            'ddd_generate: "img" reaches the component(s) "Logger", "Sensor" through a link '
            f'made, or a library defined, after "{(tmp_path / "app").as_posix()}" - where '
            "ddd_generate() is called - was done. Their headers are not declared as "
            "outputs of the generation, so the build after one of them changed would compile "
            "the components reading it against the old one. Link the image's components, and "
            "define every library on the way to them, before that directory is done - or define "
            "the image and call ddd_generate() where they are."
        ) in said

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_hand_written_project_may_link_a_component_it_does_not_name(
        self, tmp_path: Path, generator: str
    ) -> None:
        """With ``PROJECT`` the components are the project's, whatever the image links, so the
        link graph is not asked about: a component registered for its own check target and
        linked, but left out of the project, is no late link, and the build after a change is
        right all the same."""
        story = Story(tmp_path, LINKING_MORE_THAN_IT_NAMES, generator)
        assert story.build().code == 0
        story.describe("uint16")
        story.write_sensor(1234)
        widened = story.build()
        assert widened.code == 0, widened.output
        assert widened.printed == "logged 1234"

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_component_named_like_a_file_of_the_generation_is_refused_by_name(
        self, tmp_path: Path, generator: str
    ) -> None:
        """A component named ``ddd_types`` has ``{component}.h.jinja2`` render ``ddd_types.h``,
        which ``ddd_types.h.jinja2`` renders too. The configure refuses it, under either generator,
        naming the component and the template, and giving both reasons; the build after the repair
        configures again by itself. Left to the build, ninja would refuse to load a build declaring
        that file twice, naming no component, and would go on refusing once the description was put
        right, the build being one that could no longer configure itself again; under make the tool
        would refuse to write the file twice, when the build ran it."""
        story = Story(tmp_path, STORY_SHAPES["collected"], generator)
        assert story.build().code == 0
        spare = tmp_path / "spare.ddd.json"
        named = spare.read_text(encoding="utf-8")
        spare.write_text(named.replace('"Spare"', '"ddd_types"'), encoding="utf-8")
        story.reshape(Shape(spare_linked=True))
        refused = story.build()
        said = " ".join(refused.output.split())
        assert refused.code != 0, said
        assert (
            'ddd_generate: the component "ddd_types" of "img" would have "{component}.h.jinja2" '
            'render "ddd_types.h", which "ddd_types.h.jinja2" renders already: the tool refuses to '
            "write a file twice, and a build declaring it twice does not load under Ninja, not "
            "even to configure again. Rename the component, or one of the templates."
        ) in said
        spare.write_text(named, encoding="utf-8")
        assert story.build().code == 0

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_project_spelling_a_description_in_capitals_has_its_header_declared(
        self, tmp_path: Path, generator: str
    ) -> None:
        """The names of a hand written project's components are read off the json files
        ``ddd sources`` lists, and the tool takes a description's suffix whatever its case, so
        the module does too: ``logger.DDD.JSON`` names ``Logger``, whose header is declared, and
        the widened ``Sample`` reaches its reader in one build."""
        story = Story(tmp_path, IN_CAPITALS, generator)
        assert story.build().code == 0
        story.describe("uint16")
        story.write_sensor(1234)
        widened = story.build()
        assert widened.code == 0, widened.output
        assert "logger.c" in widened.compiled, widened.output
        assert widened.printed == "logged 1234"

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_description_registered_in_capitals_is_collected_and_declared(
        self, tmp_path: Path, generator: str
    ) -> None:
        """``ddd_add_component`` reads a registered file's name as the tool does, whatever its
        case: ``logger.DDD.JSON`` is registered, collected into the image's project, and names
        ``Logger``, whose header is declared, and the widened ``Sample`` reaches its reader in one
        build."""
        story = Story(tmp_path, REGISTERED_IN_CAPITALS, generator)
        first = story.build()
        assert first.code == 0, first.output
        story.describe("uint16")
        story.write_sensor(1234)
        widened = story.build()
        assert widened.code == 0, widened.output
        assert "logger.c" in widened.compiled, widened.output
        assert widened.printed == "logged 1234"

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_description_unreadable_when_configured_is_read_after_its_repair(
        self, tmp_path: Path, generator: str
    ) -> None:
        """A component's name is read when the build is configured, and a description that
        does not parse then - mid edit, or mid merge - names none: its header goes undeclared.
        The file is a dependency of the configure while it does not parse, so the build after
        its repair configures again, reads the name, and compiles the reader when the repair
        changed its header."""
        story = Story(tmp_path, STORY_SHAPES["collected"], generator)
        assert story.build().code == 0
        story.description("logger").write_text("{ broken", encoding="utf-8")
        story.reconfigure()
        story.describe("uint16")
        story.write_sensor(1234)
        repaired = story.build()
        assert repaired.code == 0, repaired.output
        assert repaired.printed == "logged 1234"

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_description_the_build_writes_is_named_by_the_configure_that_finds_it(
        self, tmp_path: Path, generator: str
    ) -> None:
        """A description generated into the build tree is not there when the build is first
        configured, so it names no component yet. The file is watched, so the build after the one
        that wrote it configures first, by itself, and names it: with no configure coming by itself,
        the build after its header changed would compile the reader against the old one under ninja,
        until somebody configured by hand."""
        story = Story(tmp_path, DESCRIBED_BY_THE_BUILD, generator)
        written = (story.build_dir / "logger.ddd.json").as_posix()
        said = " ".join(story.configured.split())
        assert "CMake Warning" not in said, said
        assert (
            f'-- ddd_add_component: "{written}" does not exist yet, so neither the component it '
            "may describe nor its kind can be read; the first build to find it there configures "
            "again, and reads both."
        ) in said
        assert story.build().code == 0
        story.describe("uint16")
        story.write_sensor(1234)
        widened = story.build()
        assert widened.code == 0, widened.output
        assert "Configuring done" in widened.output, widened.output
        assert widened.printed == "logged 1234"

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_vocabulary_the_build_writes_is_not_checked_as_a_component(
        self, tmp_path: Path, generator: str
    ) -> None:
        """A file that is not there yet says nothing about its kind. The configure that finds it
        comes by itself, and reads it for a vocabulary, which is checked in context: checked by its
        target's ``.ddd`` as a component, which a units file the build writes is not, it would be a
        ``file-kind`` error until somebody configured again by hand."""
        story = Story(tmp_path, UNITS_BY_THE_BUILD, generator)
        assert story.build().printed == "logged 200"
        checked = story.build_target("bundle.ddd")
        assert checked.returncode == 0, checked.stdout + checked.stderr
        assert "file-kind" not in checked.stdout + checked.stderr

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_an_output_directory_deleted_is_written_again_by_the_build(
        self, tmp_path: Path, generator: str
    ) -> None:
        """The output directory holds what the configure writes - the record of the build,
        and the project description collected out of the link graph - which no step of the
        build writes again: the build stopped on that description, missing and with no rule
        to make it, and nothing said that a configure would mend it. The record is watched,
        so the build configures again by itself, and generates the rest."""
        story = Story(tmp_path, STORY_SHAPES["collected"], generator)
        assert story.build().code == 0
        output = story.images() / "ddd" / "img"
        shutil.rmtree(output)
        rebuilt = story.build()
        assert rebuilt.code == 0, rebuilt.output
        assert "Configuring done" in rebuilt.output, rebuilt.output
        assert rebuilt.printed == "logged 200"
        assert (output / "ddd-build.json").is_file()
        assert story.build().did_nothing()

    @pytest.mark.needs_cmake_3_30
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_an_edited_vocabulary_file_runs_the_generation_and_no_configure(
        self, tmp_path: Path, generator: str
    ) -> None:
        """A registered units file names no component and, unlike a description that does not
        parse, is no dependency of the configure step: its edit runs the generation, which
        reads it, and configures nothing again."""
        story = Story(tmp_path, STORY_SHAPES["collected"], generator)
        assert story.build().code == 0
        units = story.components / "units.ddd.json"
        text = units.read_text(encoding="utf-8")
        units.write_text(text.replace("speed", "speed, per minute"), encoding="utf-8")
        edited = story.build()
        assert edited.code == 0 and edited.generated(), edited.output
        assert "Configuring done" not in edited.output, edited.output


BANNER = '{% include "inc/banner.jinja2" %}\n'
"""What a template writes to include a helper kept in a subdirectory of the template directory."""


@pytest.mark.needs_cmake_3_30
class TestTheTemplateDirectory:
    """What the module reads out of the template directory is what the tool renders from it.

    Its path is no pattern: globbed as one, a checkout in ``pr[1]`` would read its own directory as
    a character class and find no template in it. A helper below the directory, which jinja finds
    and a template includes, is a dependency, or its edit would build to ``no work to do`` over the
    old text. And a template removed generates again, taking the file it rendered off the include
    path, where it would otherwise stay, nothing having changed that the generation depends on.
    """

    def story(self, root: Path, generator: str) -> Story:
        """A story generating from a copy of the shipped templates, unconfigured."""
        return Story(root, Shape(own_templates=True), generator, configured=False)

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_checkout_spelled_like_a_pattern_finds_its_templates(
        self, tmp_path: Path, generator: str
    ) -> None:
        """The templates are found, the generation depends on them, so an edit of one of them
        regenerates, and the build after has nothing to do. The record in the output directory
        is watched by a glob of its own path, spelled as that path alone: read as a pattern, the
        glob would match nothing and watch nothing, and a deleted output directory stop the
        build under ninja, the project description missing with no rule to make it."""
        story = self.story(tmp_path / "pr[1]", generator)
        story.reconfigure()
        assert story.build().printed == "logged 200"
        assert story.build().did_nothing()
        definitions = tmp_path / "pr[1]" / "templates" / "ddd_globals.c.jinja2"
        definitions.write_text(
            definitions.read_text(encoding="utf-8") + "/* an edit of the template */\n", "utf-8"
        )
        edited = story.build()
        assert edited.code == 0 and edited.generated(), edited.output
        globals_c = story.images() / "ddd" / "img" / "ddd_globals.c"
        assert "an edit of the template" in globals_c.read_text(encoding="utf-8")
        shutil.rmtree(story.images() / "ddd" / "img")
        rebuilt = story.build()
        assert rebuilt.code == 0 and rebuilt.printed == "logged 200", rebuilt.output

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_helper_in_a_subdirectory_is_a_dependency_of_the_generation(
        self, tmp_path: Path, generator: str
    ) -> None:
        story = self.story(tmp_path, generator)
        templates = tmp_path / "templates"
        (templates / "inc").mkdir()
        helper = templates / "inc" / "banner.jinja2"
        helper.write_text("/* the first banner */\n", encoding="utf-8")
        definitions = templates / "ddd_globals.c.jinja2"
        definitions.write_text(BANNER + definitions.read_text(encoding="utf-8"), "utf-8")
        story.reconfigure()
        assert story.build().code == 0
        globals_c = story.images() / "ddd" / "img" / "ddd_globals.c"
        assert "the first banner" in globals_c.read_text(encoding="utf-8")
        helper.write_text("/* the second banner */\n", encoding="utf-8")
        edited = story.build()
        assert edited.code == 0 and edited.generated(), edited.output
        assert "the second banner" in globals_c.read_text(encoding="utf-8")
        assert story.build().did_nothing()

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_template_removed_takes_the_file_it_rendered_with_it(
        self, tmp_path: Path, generator: str
    ) -> None:
        story = self.story(tmp_path, generator)
        extra = tmp_path / "templates" / "extra.h.jinja2"
        extra.write_text("/* rendered by a template the project removes */\n", "utf-8")
        story.reconfigure()
        assert story.build().code == 0
        rendered = story.images() / "ddd" / "img" / "extra.h"
        assert rendered.is_file()
        extra.unlink()
        removed = story.build()
        assert removed.code == 0 and removed.generated(), removed.output
        assert not rendered.exists(), "the file of a template removed stays on the include path"
        assert story.build().did_nothing()


WILDCARDS = {
    "a wildcard": (("components/*.ddd.json",), "components"),
    "a recursive wildcard": (("components/**/*.ddd.json",), "components/deeper/still"),
    "a wildcard of a sub-project, spelled in capitals, in a directory of its own": (
        ("parts/Sub.DDD.JSON",),
        "components",
    ),
    "an absolute wildcard": (("{root}/components/*.ddd.json",), "components"),
    "a wildcard spelled with the platform's separator": (
        (f"components{os.sep}*.ddd.json",),
        "components",
    ),
}
"""A hand written project including the descriptions of ``components/`` by a wildcard - its
own, a recursive one, or one of a project it includes - and the directory a file the wildcard
matches is written into. ``project.ddd.json`` and ``spare.ddd.json`` beside the components are
matched by none."""

WILDCARD_UNDER_MAKE = "a wildcard"
"""The one shape of :data:`WILDCARDS` told under make as well as ninja. The others differ from
it only in how the module spells the pattern it watches, which the configure does alike under
every generator."""

STAMP_PLUGIN = """from __future__ import annotations

from pydantic import BaseModel, field_validator

from ddd.plugins import Plugin


class Stamp(BaseModel):
    tag: str

    @field_validator("tag")
    @classmethod
    def own_code(cls, value: str) -> str:
        {body}
        return value


PLUGIN = Plugin(name="stamp", object_model=Stamp)
"""
"""A plugin whose model validates the block ``Ticks`` carries; ``{body}`` is what its validator
does, and each edit of it is a different file."""

SYNTAX_ERROR = "def broken(:\n"

PLUGIN_PROJECT = Shape(project=True, registered=False, plugins=("plug.py",))
"""A hand written project naming a plugin of its own, which the story writes."""

MODULE_PROJECT = Shape(project=True, registered=False, plugins=("storypkg",))
"""A hand written project naming a plugin by its module name, a package the story writes."""

UNMATCHED = Shape(
    project=True,
    registered=False,
    includes=(*Shape().includes, "nothing/*.ddd.json"),
)
"""A hand written project with an include that matches no file: an ``include-empty`` finding."""

RELAXED = Shape(
    project=True,
    registered=False,
    includes=UNMATCHED.includes,
    severity=("include-empty=ignore",),
)
"""The same project, the call relaxing that check."""


def plugged(root: Path, generator: str, body: str = "pass") -> Story:
    """A story of ``PLUGIN_PROJECT`` whose component carries a block of the plugin ``plug.py``
    writes, so that the plugin's own model runs on a file of the project."""
    story = Story(root, PLUGIN_PROJECT, generator, configured=False)
    story.describe("uint8", declare("local", "Ticks", extensions={"stamp": {"tag": "t"}}))
    story.write_plugin(STAMP_PLUGIN.format(body=body))
    story.configured = story.reconfigure()
    return story


class TestAWildcardThatStartsOrStopsMatching:
    """A file an ``includes`` wildcard starts matching is a component of the project, and one
    it stops matching is not: the build that follows each says so. Both left the build with
    nothing to do while the wildcards went unwatched: the files watched were those the
    configure listed, a file created later was not among them, and a deletion left the
    generation with the same command and fewer inputs."""

    @pytest.mark.parametrize(
        ("generator", "includes", "directory"),
        [
            pytest.param(generator, *case, id=f"{generator}-{name}")
            for name, case in WILDCARDS.items()
            for generator in (STORY_GENERATORS if name == WILDCARD_UNDER_MAKE else ["Ninja"])
        ],
    )
    def test_the_next_build_follows_the_file_in_and_out_of_the_match(
        self, tmp_path: Path, generator: str, includes: tuple[str, ...], directory: str
    ) -> None:
        includes = tuple(entry.format(root=tmp_path.as_posix()) for entry in includes)
        shape = Shape(project=True, registered=False, includes=includes)
        story = Story(tmp_path, shape, generator, configured=False)
        (tmp_path / "parts").mkdir()
        (tmp_path / "parts" / "Sub.DDD.JSON").write_text(
            json.dumps({"project": {"name": "Sub", "includes": ["../components/*.ddd.json"]}}),
            encoding="utf-8",
        )
        story.configured = story.reconfigure()
        assert story.build().code == 0
        # A configure finding the same files leaves the list alone, and the build nothing to do.
        story.reconfigure()
        assert story.build().did_nothing()
        globals_c = story.images() / "ddd" / "img" / "ddd_globals.c"
        assert "LateCount" not in globals_c.read_text(encoding="utf-8")
        late = tmp_path / directory / "late.ddd.json"
        late.parent.mkdir(parents=True, exist_ok=True)
        late.write_text(
            json.dumps(
                {"component": {"name": "Late", "interface": [declare("local", "LateCount")]}}
            ),
            encoding="utf-8",
        )
        started = story.build()
        assert started.code == 0 and started.generated(), started.output
        assert "LateCount" in globals_c.read_text(encoding="utf-8")
        assert story.build().did_nothing()
        late.unlink()
        stopped = story.build()
        assert stopped.code == 0 and stopped.generated(), stopped.output
        assert "LateCount" not in globals_c.read_text(encoding="utf-8")
        assert story.build().did_nothing()

    @pytest.mark.parametrize(
        ("pattern", "directory"),
        [
            pytest.param("components/*.ddd.json", "components", id="a wildcard"),
            pytest.param("components/**/*.ddd.json", "components/deeper", id="a recursive one"),
        ],
    )
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_checkout_in_a_directory_spelled_like_a_pattern_is_watched_all_the_same(
        self, tmp_path: Path, generator: str, pattern: str, directory: str
    ) -> None:
        """The tool reads the directory of the project as a directory, so the watch does: a
        checkout in ``proj [v2]`` is no character class, which matched nothing, and no wildcard
        reaching the directory above it."""
        root = tmp_path / "outer" / "proj [v2]"
        shape = Shape(project=True, registered=False, includes=(pattern,))
        story = Story(root, shape, generator)
        assert story.build().code == 0
        late = root / directory / "late.ddd.json"
        late.parent.mkdir(parents=True, exist_ok=True)
        late.write_text(
            json.dumps(
                {"component": {"name": "Late", "interface": [declare("local", "LateCount")]}}
            ),
            encoding="utf-8",
        )
        started = story.build()
        assert started.code == 0 and started.generated(), started.output
        globals_c = story.images() / "ddd" / "img" / "ddd_globals.c"
        assert "LateCount" in globals_c.read_text(encoding="utf-8")

    @staticmethod
    def follows(root: Path, pattern: str, directory: Path) -> None:
        """A project in ``root`` finds the descriptions of ``directory`` by ``pattern``: one when it
        is configured, and then the next build takes in a second, and the one after has nothing to
        do."""

        def describe(name: str) -> None:
            described = {"component": {"name": name, "interface": [declare("local", f"{name}s")]}}
            file = directory / f"{name.lower()}.ddd.json"
            file.write_text(json.dumps(described), encoding="utf-8")

        describe("Early")
        includes = ("components/*.ddd.json", pattern)
        story = Story(root, Shape(project=True, registered=False, includes=includes), "Ninja")
        assert story.build().code == 0
        describe("Late")
        started = story.build()
        assert started.code == 0 and started.generated(), started.output
        globals_c = story.images() / "ddd" / "img" / "ddd_globals.c"
        assert "Lates" in globals_c.read_text(encoding="utf-8")
        assert story.build().did_nothing()

    @pytest.mark.parametrize(
        ("pattern", "directory"),
        [
            pytest.param("../shared/*.ddd.json", "a [1]/shared", id="a wildcard"),
            pytest.param("../shared/**/*.ddd.json", "a [1]/shared/deeper", id="a recursive one"),
            pytest.param("./..//../shared/*.ddd.json", "shared", id="two up, in more words"),
        ],
    )
    def test_so_is_what_an_include_finds_that_goes_up_from_it(
        self, tmp_path: Path, pattern: str, directory: str
    ) -> None:
        """A glob finds no ``..`` in a directory whose name it has to read as a pattern."""
        (tmp_path / directory).mkdir(parents=True)
        self.follows(tmp_path / "a [1]" / "proj [v2]", pattern, tmp_path / directory)

    def test_what_is_found_behind_a_link_is_watched(self, tmp_path: Path) -> None:
        """A wildcard of its own before the two stars leads through one, here as in the tool."""
        (tmp_path / "elsewhere" / "deeper").mkdir(parents=True)
        (tmp_path / "checkout" / "parts").mkdir(parents=True)
        directory_link(tmp_path / "checkout" / "parts" / "pump", tmp_path / "elsewhere")
        pattern = "parts/*/**/*.ddd.json"
        self.follows(tmp_path / "checkout", pattern, tmp_path / "elsewhere" / "deeper")

    @pytest.mark.parametrize(
        ("pattern", "directory"),
        [
            pytest.param("parts/[^a]*/**/*.ddd.json", "parts/air", id="a set of characters"),
            pytest.param("parts/*/./**/*.ddd.json", "parts/air", id="a dot behind a wildcard"),
        ],
    )
    def test_what_cmake_reads_otherwise_than_the_tool_is_watched(
        self, tmp_path: Path, pattern: str, directory: str
    ) -> None:
        """``[^a]`` is any character but that one to a glob of CMake, and one of the two to the
        tool; and a glob finds no ``.`` behind a wildcard."""
        (tmp_path / directory).mkdir(parents=True)
        self.follows(tmp_path, pattern, tmp_path / directory)

    def test_no_link_below_two_stars_is_followed(self, tmp_path: Path) -> None:
        """CMake would warn at every build of one that leads back up."""
        shape = Shape(project=True, registered=False, includes=("components/**/*.ddd.json",))
        root = tmp_path / "checkout"
        (tmp_path / "elsewhere").mkdir()
        (root / "components").mkdir(parents=True)
        directory_link(root / "components" / "linked", tmp_path / "elsewhere")
        story = Story(root, shape, "Ninja")
        assert story.build().code == 0
        (tmp_path / "elsewhere" / "other.ddd.json").write_text("{}", encoding="utf-8")
        assert story.build().did_nothing()

    def test_a_missing_include_is_a_warning_and_no_reason_to_refuse_to_configure(
        self, tmp_path: Path
    ) -> None:
        """The tool lists an include that does not exist, and says so on its standard error:
        the file is nothing to watch, and the configure warns and goes on, the build deciding
        what the project is worth."""
        shape = Shape(
            project=True, registered=False, includes=("components/*.ddd.json", "later.ddd.json")
        )
        story = Story(tmp_path, shape, "Ninja", configured=False)
        configured = story.reconfigure()
        assert "CMake Warning" in configured, configured
        assert "later.ddd.json" in configured, configured

    def test_a_sub_project_whose_includes_is_no_list_is_a_warning_too(self, tmp_path: Path) -> None:
        """The tool reports the schema error and lists the file all the same, so the watch
        reads a file whose ``includes`` is an object, and finds nothing in it to watch."""
        shape = Shape(
            project=True, registered=False, includes=("components/*.ddd.json", "sub.json")
        )
        story = Story(tmp_path, shape, "Ninja", configured=False)
        (tmp_path / "sub.json").write_text(
            json.dumps({"project": {"name": "Sub", "includes": {"a": "b"}}}), encoding="utf-8"
        )
        configured = story.reconfigure()
        assert "CMake Warning" in configured, configured

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_recursive_wildcard_is_watched_below_its_own_directory_alone(
        self, tmp_path: Path, generator: str
    ) -> None:
        """A file the name of which fits ``**/*.ddd.json`` but which lies outside ``components/``
        is no match, and the build after it has nothing to do."""
        shape = Shape(project=True, registered=False, includes=("components/**/*.ddd.json",))
        story = Story(tmp_path, shape, generator)
        assert story.build().code == 0
        (tmp_path / "elsewhere").mkdir()
        (tmp_path / "elsewhere" / "other.ddd.json").write_text("{}", encoding="utf-8")
        assert story.build().did_nothing()

    def test_a_project_including_nothing_has_nothing_to_watch_and_configures(
        self, tmp_path: Path
    ) -> None:
        shape = Shape(project=True, registered=False, includes=())
        story = Story(tmp_path, shape, "Ninja", configured=False)
        story.reconfigure()

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_vocabulary_file_gained_or_lost_reaches_the_a2l_written_after_the_link(
        self, tmp_path: Path, generator: str
    ) -> None:
        """A units file adds no object, so the c is as it was and the image is not linked
        again, and a file that left leaves every input of the a2l step as it was: the list of the
        project's files is what tells it, and it reads the map again all the same."""
        shape = Shape(
            project=True,
            registered=False,
            address_map=True,
            includes=("components/*.ddd.json",),
        )
        story = Story(tmp_path, shape, generator)
        assert story.build().code == 0
        spare = {"units": [{"unit": "mph", "description": "road speed"}]}
        (story.components / "more.ddd.json").write_text(json.dumps(spare), encoding="utf-8")
        gained = story.build()
        assert gained.code == 0, gained.output
        assert "Reading the addresses of the a2l out of the address map" in gained.output
        assert "Linking" not in gained.output, gained.output
        assert story.build().did_nothing()
        (story.components / "more.ddd.json").unlink()
        lost = story.build()
        assert lost.code == 0, lost.output
        assert "Reading the addresses of the a2l out of the address map" in lost.output
        assert story.build().did_nothing()


class TestAPluginThatBreaksStillWatchedByTheBuild:
    """A plugin that stops importing, or whose model raises, is a defect to report and a file
    to keep watching.

    ``ddd sources`` lists every plugin the project names, the broken one too, so the configure the
    edit runs keeps its file in what the generation depends on: dropped from it, the build would say
    ``no work to do`` with the old artefacts, and so would every later one - the repair, and the
    edit of a component after it - until something else configured again. The module prints the
    tool's stderr whatever it exits with, so the defect, a finding, reaches the developer: printed
    only on a non-zero exit, it would reach nobody.
    """

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    @pytest.mark.parametrize(
        ("broken", "reported"),
        [
            pytest.param(SYNTAX_ERROR, "invalid syntax", id="stops importing"),
            pytest.param(
                STAMP_PLUGIN.format(body='raise RuntimeError("validator defect")'),
                "validator defect",
                id="its model raises",
            ),
        ],
    )
    def test_the_build_after_the_edit_fails_and_the_one_after_its_repair_runs(
        self, tmp_path: Path, generator: str, broken: str, reported: str
    ) -> None:
        """The edit is noticed: the configure it runs warns, the generation stops loudly, the
        repair is generated, and an edit of a component after that reaches the image."""
        story = plugged(tmp_path, generator)
        assert "CMake Warning" not in story.configured, story.configured
        assert story.build().code == 0
        story.write_plugin(broken)
        edited = story.build()
        assert edited.code != 0, edited.output
        assert "CMake Warning" in edited.output and reported in edited.output, edited.output
        story.write_plugin(STAMP_PLUGIN.format(body="pass") + "\n# repaired\n")
        repaired = story.build()
        assert repaired.code == 0 and repaired.generated(), repaired.output
        assert "CMake Warning" not in repaired.output, repaired.output
        assert story.build().did_nothing()
        story.describe("uint16", declare("local", "Ticks", extensions={"stamp": {"tag": "t"}}))
        story.write_sensor(1234)
        widened = story.build()
        assert widened.code == 0, widened.output
        assert widened.printed == "logged 1234"

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_validator_raising_at_the_first_configure_is_warned_about_and_mended(
        self, tmp_path: Path, generator: str
    ) -> None:
        """The first configure meets the defect: it prints a warning and exits 0, the build
        fails loudly, and once the plugin is mended a component's edit reaches the image
        rather than ``no work to do``: the configure listed what the project names, the
        plugin's file among it, so the mending ran it again."""
        story = plugged(tmp_path, generator, 'raise RuntimeError("validator defect")')
        said = " ".join(story.configured.split())
        assert "CMake Warning" in said, said
        assert "validator defect" in said, said
        # The tool's trailing newline is stripped, so the warning ends where its text does.
        assert "1 error\nCall Stack" in story.configured, story.configured
        assert story.build().code != 0
        story.write_plugin(STAMP_PLUGIN.format(body="pass"))
        mended = story.build()
        assert mended.code == 0 and mended.printed == "logged 200", mended.output
        story.describe("uint16", declare("local", "Ticks", extensions={"stamp": {"tag": "t"}}))
        story.write_sensor(1234)
        widened = story.build()
        assert widened.code == 0, widened.output
        assert widened.printed == "logged 1234"

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_plugin_deleted_is_noticed_and_its_return_is_generated(
        self, tmp_path: Path, generator: str
    ) -> None:
        story = plugged(tmp_path, generator)
        assert story.build().code == 0
        (tmp_path / "plug.py").unlink()
        assert story.build().code != 0
        story.write_plugin(STAMP_PLUGIN.format(body="pass"))
        returned = story.build()
        assert returned.code == 0 and returned.generated(), returned.output

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_project_the_tool_cannot_resolve_stays_a_dependency_of_the_configure(
        self, tmp_path: Path, generator: str
    ) -> None:
        """A root that parses and fails its schema lists nothing: the configure warns, and the
        project file is the one thing it can watch, so the edit repairing it configures again
        and the build after it is the right one."""
        story = Story(tmp_path, PLUGIN_PROJECT, generator, configured=False)
        story.write_plugin(STAMP_PLUGIN.format(body="pass"))
        project = tmp_path / "project.ddd.json"
        named = project.read_text(encoding="utf-8")
        project.write_text(named.replace('"includes"', '"included"'), encoding="utf-8")
        configured = story.reconfigure()
        assert "CMake Warning" in configured, configured
        # Not "yet": a file that has yet to exist, or to parse, is refused before the tool is asked.
        said = f'ddd_generate: cannot resolve the sources of "{project.as_posix()}" ('
        assert said in " ".join(configured.split()), configured
        project.write_text(named, encoding="utf-8")
        repaired = story.build()
        assert repaired.code == 0 and repaired.printed == "logged 200", repaired.output
        assert "Configuring done" in repaired.output, repaired.output

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_package_named_by_its_module_stops_importing_and_is_mended(
        self, tmp_path: Path, generator: str
    ) -> None:
        """A module spelling that fails to import is in no ``sys.modules``, so the file its import
        records is never there to list: listed from it, the configure the breaking edit runs would
        drop the package, and the build after it, and after its repair, would have nothing to do.
        The finder locates it without running it, so every file of it stays listed - ``impl.py``,
        where the shared code lives, as much as ``__init__.py``."""
        site = tmp_path / "site"
        package = site / "storypkg"
        package.mkdir(parents=True)
        init = "from storypkg.impl import PLUGIN\n"
        story = Story(tmp_path, MODULE_PROJECT, generator, configured=False)
        story.site = site
        (package / "__init__.py").write_text(init, encoding="utf-8")
        (package / "impl.py").write_text(STAMP_PLUGIN.format(body="pass"), encoding="utf-8")
        story.configured = story.reconfigure()
        assert story.build().code == 0
        (package / "__init__.py").write_text("def broken(:\n", encoding="utf-8")
        edited = story.build()
        assert edited.code != 0, edited.output
        assert "invalid syntax" in edited.output, edited.output
        (package / "__init__.py").write_text(init + "# repaired\n", encoding="utf-8")
        repaired = story.build()
        assert repaired.code == 0 and repaired.generated(), repaired.output
        assert story.build().did_nothing()
        (package / "impl.py").write_text(
            STAMP_PLUGIN.format(body="pass") + "\n# edited\n", encoding="utf-8"
        )
        again = story.build()
        assert again.code == 0 and again.generated(), again.output

    def test_a_check_the_call_relaxes_is_not_warned_of_at_the_configure(
        self, tmp_path: Path
    ) -> None:
        """``ddd sources`` grades what it says by the ``SEVERITY`` and ``STRICT`` of the call:
        graded by the defaults, a project relaxing a load-time check there would have a warning at
        every configure that it could not silence."""
        said = " ".join(Story(tmp_path / "loud", UNMATCHED, "Ninja").configured.split())
        assert "CMake Warning" in said and "include-empty" in said, said
        relaxed = Story(tmp_path / "quiet", RELAXED, "Ninja").configured
        assert "CMake Warning" not in relaxed, relaxed

    def test_a_failed_build_is_not_a_build_with_nothing_to_do(self) -> None:
        """A CMake re-run that fails prints ``Configuring incomplete`` and compiles nothing, which
        is no build that had nothing to do; nor is one that reads the addresses of the a2l again,
        and does nothing else."""
        failed = Step(1, "-- Configuring incomplete, errors occurred!", frozenset(), "")
        assert not failed.did_nothing()
        reread = "[100%] Reading the addresses of the a2l out of the address map of img"
        assert not Step(0, reread, frozenset(), "logged 200").did_nothing()
        assert Step(0, "ninja: no work to do.", frozenset(), "").did_nothing()


class TestTheRecordSaysWhereTheDescriptionCameFrom:
    """``ddd-build.json`` says, for a description given to the module as ``PROJECT``, that it
    was: ``ddd gui`` edits the project of such a record and refuses every other. The record of
    a collected description is the one every DDD reads, with no such key. Configured only: the
    module writes the record while it configures."""

    @pytest.mark.parametrize(
        ("shape", "written"),
        [
            pytest.param(
                STORY_SHAPES["collected"],
                {"format": 1},
                id="without PROJECT",
                marks=pytest.mark.needs_cmake_3_30,
            ),
            pytest.param(
                STORY_SHAPES["project"], {"format": 2, "origin": "given"}, id="with PROJECT"
            ),
        ],
    )
    def test_the_module_writes_the_key_for_a_given_description_alone(
        self, tmp_path: Path, shape: Shape, written: dict[str, object]
    ) -> None:
        story = Story(tmp_path, shape, "Ninja")
        record = story.images() / "ddd" / "img" / "ddd-build.json"
        recorded = json.loads(record.read_text(encoding="utf-8"))
        assert {key: recorded.get(key) for key in ("format", "origin")} == {
            "format": written["format"],
            "origin": written.get("origin"),
        }
        assert ("origin" in recorded) == ("origin" in written)


@pytest.mark.needs_cmake_3_30
class TestACleanUnderMake:
    """``make clean`` takes what the generation and the a2l wrote, a Makefile generator having
    made each of those files the output of a rule of its own, which CMake cleans only in the
    target that reads it: they were byproducts of the generation's target, where it cleaned
    them, and nothing else read them."""

    @pytest.mark.parametrize(
        "shape",
        [
            pytest.param(Shape(), id="the a2l written before the link"),
            pytest.param(MAPPED, id="the a2l written after the link"),
        ],
    )
    def test_nothing_the_steps_wrote_is_left(self, tmp_path: Path, shape: Shape) -> None:
        story = Story(tmp_path, shape, MAKE)
        assert story.build().code == 0
        generated = story.images() / "ddd" / "img"
        written = {
            path.name
            for path in generated.iterdir()
            if path.suffix in {".h", ".a2l"} or path.name.endswith(".dictionary.json")
        }
        assert {"ddd_types.h", "ddd_globals.h", "StoryDevice.a2l"} <= written
        assert any(name.endswith(".dictionary.json") for name in written)
        cleaned = story.build_target("clean")
        assert cleaned.returncode == 0, cleaned.stdout + cleaned.stderr
        assert [name for name in written if (generated / name).exists()] == []
        # What the configure writes is no step's, and a clean leaves it: the record, and the
        # description collected out of the link graph, which no build writes again.
        assert (generated / "ddd-build.json").is_file()
        assert (generated / "StoryDevice.ddd.json").is_file()


@pytest.mark.needs_cmake_3_30
class TestTheMapReadOnceTheImageIsLinked:
    """``ADDRESS_MAP`` with the build page's recipe, under ``STRICT``: the a2l a build writes
    holds the addresses of the image that build linked.

    The map is read once the image is linked, by ``<stem>_ddd_a2l``, as ``ADDRESSES_FROM_IMAGE``
    reads the image. Read by the generation before the link, it would be the map the link before had
    extracted, and each build's a2l would carry the addresses of the image linked before it: every
    address 0 on the first build of a clean tree, and after an edit that moved a variable, the
    address it had - with no finding, not even under ``STRICT``, and nothing in the file to tell. An
    object a description gained would be missing from that map, so under ``STRICT`` the generation
    would stop before anything compiled, and since only a link rewrites the map, every build after
    it would stop the same way. An a2l written with nothing to read its addresses from says so
    itself, no finding being able to.
    """

    @pytest.mark.parametrize(
        ("shape", "addressed"),
        [
            pytest.param(MAPPED, True, id="its addresses read from the map"),
            pytest.param(Shape(strict=True), False, id="no address source"),
        ],
    )
    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_clean_trees_first_build_is_said_for_what_it_is(
        self, tmp_path: Path, generator: str, shape: Shape, addressed: bool
    ) -> None:
        """With the map, the first build of a clean tree gives the a2l of the image it linked,
        rather than one of zeros a second build would correct; without an address source the
        a2l can only be one of zeros, and the line under its version says so."""
        story = Story(tmp_path, shape, generator)
        first = story.build()
        assert first.code == 0, first.output
        head = story.a2l().splitlines()[:3]
        recorded = a2l_addresses(story.a2l())
        assert recorded, "the story has records to address"
        if addressed:
            assert recorded == story.placed()
            assert NO_ADDRESS_SOURCE not in head
        else:
            assert set(recorded.values()) == {0}
            assert head[1:] == ["ASAP2_VERSION 1 61", NO_ADDRESS_SOURCE]

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_an_array_grown_and_built_once_is_at_this_links_addresses(
        self, tmp_path: Path, generator: str
    ) -> None:
        """``Buffer`` grows from 2 to 40 elements in one build, and the variables the linker
        places after it move: the a2l says where they are now."""
        story = Story(tmp_path, MAPPED, generator)
        story.describe("uint8", declare("local", "Buffer", dimensions=[2]))
        assert story.build().code == 0
        before = story.placed()
        story.describe("uint8", declare("local", "Buffer", dimensions=[40]))
        grown = story.build()
        assert grown.code == 0, grown.output
        after = story.placed()
        assert after != before, "nothing moved, so the story does not tell the two apart"
        assert a2l_addresses(story.a2l()) == after

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_an_object_added_still_builds(self, tmp_path: Path, generator: str) -> None:
        """``Ticks`` is new to the sensor, so the map the last link extracted has no entry for it:
        nothing reads that map before the link, and the one this link extracts has it."""
        story = Story(tmp_path, MAPPED, generator)
        assert story.build().code == 0
        story.describe("uint8", declare("local", "Ticks", "uint16"))
        added = story.build()
        assert added.code == 0, added.output
        assert "Ticks" in story.placed()
        assert a2l_addresses(story.a2l()) == story.placed()

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_map_written_without_a_link_is_read_again_and_nothing_else_runs(
        self, tmp_path: Path, generator: str
    ) -> None:
        """A map may be written otherwise than by a step of the link - by hand, say - so the
        step after the link depends on it as well as on the image; the generation before the
        link, which does not read it, does not run for it, nor does anything it orders."""
        story = Story(tmp_path, MAPPED, generator)
        assert story.build().code == 0
        address_map = story.images() / "ddd" / "img" / "addresses.json"
        entries = json.loads(address_map.read_text(encoding="utf-8"))
        entries["Sample"] = "0x00500000"
        address_map.write_text(json.dumps(entries), encoding="utf-8")
        reread = story.build()
        assert reread.code == 0, reread.output
        assert "Reading the addresses of the a2l out of the address map of img" in reread.output
        assert not reread.generated() and not reread.compiled, reread.output
        assert "Linking" not in reread.output
        assert a2l_addresses(story.a2l())["Sample"] == 0x00500000

    @pytest.mark.parametrize("generator", STORY_GENERATORS)
    def test_a_map_touched_and_left_as_it_was_is_read_once(
        self, tmp_path: Path, generator: str
    ) -> None:
        """A read of the map that changes nothing leaves the a2l as it was. Under make, which
        looks at no file again once a step has run, the a2l stayed older than the map, and
        every build after read the map again - the one rerun the pages stated."""
        story = Story(tmp_path, MAPPED, generator)
        assert story.build().code == 0
        os.utime(story.images() / "ddd" / "img" / "addresses.json")
        touched = story.build()
        assert touched.code == 0, touched.output
        assert "Reading the addresses of the a2l out of the address map of img" in touched.output
        assert story.build().did_nothing()


@pytest.mark.needs_cmake_3_30
class TestACollectedProjectWithPlugins:
    """Two of these share one configure and one build.

    Both ask what the same tree came out as - the project the module wrote, the schemas it
    closed over the plugin, the artefacts, and the table the list target prints - and a
    configure and a build of even this small project cost four seconds together. The two that
    have a tree of their own are the two that cannot share one: one subtracts the a2l from
    the call, the other edits the plugin and builds again.
    """

    @pytest.fixture(scope="class")
    @staticmethod
    def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path, Path, str]:
        """The tree, its component, its plugin, and what the list target printed."""
        source = tmp_path_factory.mktemp("collected")
        component, plugin = TestACollectedProjectWithPlugins().write(source)
        configure(source, source / "build")
        build(source / "build")
        return source, component, plugin, build(source / "build", "img_ddd_list")

    def write(self, tmp_path: Path, options: str = "") -> tuple[Path, Path]:
        """A component carrying the layout plugin's blocks, collected into an image naming it."""
        component = tmp_path / "storage.ddd.json"
        shutil.copy(LAYOUT / "storage.ddd.json", component)
        plugin = tmp_path / "ddd_layout.py"
        shutil.copy(PLUGIN, plugin)
        (tmp_path / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "store.c").write_text("int store(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.30)
project(Collected LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_library(store STATIC store.c)
ddd_add_component(store JSON "{component.as_posix()}")
add_executable(img main.c)
target_link_libraries(img PRIVATE store)
ddd_generate(img
             NAME LayoutDevice
             TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"
             SCHEMA_DIRECTORY "${{CMAKE_CURRENT_BINARY_DIR}}/schemas"
             PLUGINS "{plugin.as_posix()}"{options})
""",
            encoding="utf-8",
        )
        return component, plugin

    def test_the_plugin_reaches_the_project_the_schemas_and_the_artefacts(
        self, built: tuple[Path, Path, Path, str]
    ) -> None:
        source, component, plugin, _ = built
        generated = source / "build" / "ddd" / "img"
        described = json.loads((generated / "LayoutDevice.ddd.json").read_text(encoding="utf-8"))
        assert described["project"]["plugins"] == [plugin.as_posix()]
        assert described["project"]["includes"] == [component.as_posix()]
        assert (generated / "ddd_layout.h").is_file(), "the plugin's artefact, under generate all"
        assert closed_over_layout(source / "build" / "schemas" / "ddd_component.schema.json")

    def test_no_a2l_keeps_the_plugins_artefact(self, tmp_path: Path) -> None:
        """NO_A2L subtracts the a2l from the run; it does not narrow the run to the c artefact.

        'all' is the only artefact that produces the plugins' output, so narrowed, a build asking
        for no a2l would silently get no plugin artefact either - and nothing would fail, because a
        plugin's files are not declared outputs.
        """
        self.write(tmp_path, options="\n             NO_A2L")
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")
        generated = tmp_path / "build" / "ddd" / "img"
        assert (generated / "ddd_layout.h").is_file(), "the plugin's artefact, with no a2l asked"
        assert (generated / "ddd_globals.c").is_file()
        assert not (generated / "LayoutDevice.a2l").exists(), "the a2l is what was subtracted"

    def test_an_edited_plugin_regenerates(self, tmp_path: Path) -> None:
        """The plugin file is a dependency of the generation, so its edit reaches the header."""
        _, plugin = self.write(tmp_path)
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")
        header = tmp_path / "build" / "ddd" / "img" / "ddd_layout.h"
        before = header.read_text(encoding="utf-8")
        edit_plugin(plugin)
        build(tmp_path / "build")
        after = header.read_text(encoding="utf-8")
        assert after != before and "by key, edited" in after.splitlines()[0]

    def test_the_list_target_lists_the_image_with_its_plugins_loaded(
        self, built: tuple[Path, Path, Path, str]
    ) -> None:
        """The image's project names the plugin the blocks belong to, so the table comes out
        with every block placed - and nothing has to be generated or compiled first."""
        listed = built[3]
        assert "EngineHours" in listed
        assert "unknown-extension" not in listed


VENDOR_HEADER = """#ifndef VENDOR_TYPES_H
#define VENDOR_TYPES_H
#ifndef VENDOR_PROFILE
#error "VENDOR_PROFILE is not defined; the component declaring the type publishes it."
#endif
typedef struct { unsigned short revision; } VendorState_t;
#endif
"""
"""A hand written header that refuses to compile without the flag its component publishes."""


def component(name: str, *, owns_the_type: bool) -> dict:
    """One component description, optionally declaring the external type and a struct using it."""
    body: dict = {
        "name": name,
        "description": name + " of the vendor block",
        "interface": [
            {
                "scope": "local",
                "definition": {
                    "name": name + "Value",
                    "kind": "measurement",
                    "description": "a plain local, so the component declares something",
                    "datatype": "uint8",
                    "conversion": {"kind": "identity"},
                    "volatile": False,
                },
            }
        ],
    }
    if owns_the_type:
        body["types"] = [
            {
                "type": "external",
                "name": "VendorState_t",
                "description": "the vendor's own type, defined by its own header",
                "header": "vendor_types.h",
            },
            {
                "type": "struct",
                "name": "VendorBlock_t",
                "description": "carries the vendor state",
                "members": [
                    {
                        "name": "state",
                        "member": "value",
                        "description": "opaque to DDD",
                        "typename": "VendorState_t",
                    }
                ],
            },
        ]
    return {"component": body}


@pytest.mark.needs_cmake_3_30
class TestTheCompileUsageReachesEveryComponent:
    """The half of the propagation the shipped example cannot demonstrate.

    ``examples/cmake`` proves that a registered component's include directories travel, because
    its vendor header is findable no other way. Compile definitions and options travel by the
    same mechanism, and nothing shipped depends on one, so a regression could drop them in
    silence. Here the component declaring the type also publishes a flag its header refuses to
    compile without, and a component that links neither has to receive both.
    """

    def write(self, tmp_path: Path) -> None:
        (tmp_path / "vendor").mkdir()
        (tmp_path / "vendor" / "vendor_types.h").write_text(VENDOR_HEADER, encoding="utf-8")
        for spelling, name in (("owner", "Owner"), ("stranger", "Stranger")):
            (tmp_path / (spelling + ".c")).write_text(
                '#include "' + name + '.h"' + chr(10), encoding="utf-8"
            )
            (tmp_path / (spelling + ".ddd.json")).write_text(
                json.dumps(component(name, owns_the_type=name == "Owner"), indent=2),
                encoding="utf-8",
            )
        (tmp_path / "main.c").write_text("int main(void) { return 0; }" + chr(10), encoding="utf-8")
        (tmp_path / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.30)
project(Usage LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_library(owner STATIC owner.c)
target_include_directories(owner PUBLIC "${{CMAKE_CURRENT_SOURCE_DIR}}/vendor")
target_compile_definitions(owner PUBLIC VENDOR_PROFILE=1)
ddd_add_component(owner JSON "{(tmp_path / "owner.ddd.json").as_posix()}")
add_library(stranger STATIC stranger.c)
ddd_add_component(stranger JSON "{(tmp_path / "stranger.ddd.json").as_posix()}")
add_executable(img main.c)
target_link_libraries(img PRIVATE owner stranger)
ddd_generate(img
             NAME UsageDevice
             TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}")
""",
            encoding="utf-8",
        )

    def test_a_component_compiles_under_flags_it_never_asked_for(self, tmp_path: Path) -> None:
        """``stranger`` links nothing, yet must read the vendor header the way ``owner`` does.

        Its generated header includes ``ddd_types.h``, which includes the vendor header, which
        refuses to compile without the flag ``owner`` publishes. The build therefore passes only
        if both the include directory and the compile definition were collected and handed on.
        """
        self.write(tmp_path)
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")
        types = (tmp_path / "build" / "ddd" / "img" / "ddd_types.h").read_text(encoding="utf-8")
        assert '#include "vendor_types.h"' in types


@pytest.mark.needs_cmake_3_30
class TestWhatIsRegisteredAfterTheCall:
    """A target registered after ``ddd_generate()`` that the image links gives its compile usage and
    is handed the headers as one registered before is, and one the image does not link neither.

    The call used to settle both with what was registered by then. A description registered further
    down was in the image all the same, so the flags of its component reached no generated file: a
    vendor's structure had one layout where DDD defined a variable and another where the component
    wrote it, with nothing to show for it. ``Owner`` publishes the flag its header refuses to
    compile without, as in :class:`TestTheCompileUsageReachesEveryComponent`, and ``Stranger``,
    registered before the call, links nothing of it.
    """

    OWNER = """add_library(owner STATIC "${CMAKE_SOURCE_DIR}/owner.c")
target_include_directories(owner PUBLIC "${CMAKE_SOURCE_DIR}/vendor")
target_compile_definitions(owner PUBLIC VENDOR_PROFILE=1)
ddd_add_component(owner JSON "${CMAKE_SOURCE_DIR}/owner.ddd.json")
"""
    OWNER_BY_OPTION = OWNER.replace("target_compile_definitions", "target_compile_options").replace(
        " VENDOR_PROFILE", " -DVENDOR_PROFILE"
    )
    STRANGER = """add_library(stranger STATIC stranger.c)
ddd_add_component(stranger JSON stranger.ddd.json)
"""
    IMAGE = """add_executable(img "${CMAKE_SOURCE_DIR}/main.c")
target_link_libraries(img PRIVATE stranger)
"""
    CALL = f"""ddd_generate(img TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}")
"""
    LINKED = "target_link_libraries(img PRIVATE owner)\n"
    ONCE_DONE = "cmake_language(DEFER CALL cmake_language DEFER CALL look)\n"
    """Has the function ``look`` of a test see what the module did, which it does after the calls
    that the project defers."""

    def write(self, tmp_path: Path, *pieces: str, level: str = "3.30", **directories: str) -> Path:
        """The tree: its ``CMakeLists.txt`` made of the pieces, and one of a directory's name each
        for the others, beside the sources and descriptions of whatever a test registers. The
        module is included under the policies of the ``level``."""
        head = f"""cmake_minimum_required(VERSION {level})
project(Late LANGUAGES C)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
"""
        (tmp_path / "CMakeLists.txt").write_text(head + "".join(pieces), encoding="utf-8")
        for name, text in directories.items():
            (tmp_path / name).mkdir()
            (tmp_path / name / "CMakeLists.txt").write_text(text, encoding="utf-8")
        (tmp_path / "vendor").mkdir(exist_ok=True)
        (tmp_path / "vendor" / "vendor_types.h").write_text(VENDOR_HEADER, encoding="utf-8")
        for name in ("owner", "stranger", "double", "shared"):
            described = component(name.capitalize(), owns_the_type=name == "owner")
            (tmp_path / f"{name}.ddd.json").write_text(json.dumps(described), encoding="utf-8")
        for name in ("owner", "stranger"):
            include = f'#include "{name.capitalize()}.h"\n'
            (tmp_path / f"{name}.c").write_text(include, encoding="utf-8")
        for name in ("double", "group"):
            (tmp_path / f"{name}.c").write_text(f"int {name};\n", encoding="utf-8")
        for name in ("main", "test"):
            (tmp_path / f"{name}.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        return tmp_path

    @staticmethod
    def commands(build_dir: Path) -> dict[str, str]:
        """What each source is compiled with, by the name of the source."""
        listed = json.loads((build_dir / "compile_commands.json").read_text(encoding="utf-8"))
        return {
            PurePosixPath(entry["file"].replace("\\", "/")).name: entry["command"].replace(
                "\\", "/"
            )
            for entry in listed
        }

    @pytest.mark.parametrize(
        ("after", "directories"),
        [
            pytest.param(OWNER + LINKED, {}, id="in the directory of the call"),
            pytest.param(
                "add_subdirectory(below)\n" + LINKED, {"below": OWNER}, id="in one that it adds"
            ),
            pytest.param(OWNER_BY_OPTION + LINKED, {}, id="publishing an option"),
            pytest.param(
                OWNER
                + "add_library(Vendor::owner ALIAS owner)\n"
                + "target_link_libraries(img PRIVATE Vendor::owner)\n",
                {},
                id="linked under an alias",
            ),
            pytest.param(
                OWNER
                + "add_library(group STATIC group.c)\n"
                + "target_link_libraries(group PRIVATE owner)\n"
                + "target_link_libraries(img PRIVATE group)\n",
                {},
                id="linked by a library registered nowhere",
            ),
            pytest.param(
                OWNER
                + "add_library(parts INTERFACE)\n"
                + "set_property(TARGET parts PROPERTY INTERFACE_LINK_LIBRARIES_DIRECT owner)\n"
                + "target_link_libraries(img PRIVATE parts)\n",
                {},
                id="linked directly on behalf of another library",
            ),
            pytest.param(
                OWNER + "target_link_libraries(owner group)\nadd_library(group group.c)\n" + LINKED,
                {},
                id="linking a library without a keyword",
            ),
            pytest.param(
                OWNER + "target_link_libraries(owner PUBLIC img_ddd_headers)\n" + LINKED,
                {},
                id="linking the headers by hand and passing them on",
            ),
            pytest.param(
                'target_include_directories(img PUBLIC "${CMAKE_SOURCE_DIR}/vendor")\n'
                "target_compile_definitions(img PUBLIC VENDOR_PROFILE=1)\n"
                "ddd_add_component(img JSON owner.ddd.json)\n",
                {},
                id="being the image itself",
            ),
            pytest.param(
                "function(finish)\n"
                + OWNER
                + LINKED
                + "endfunction()\ncmake_language(DEFER CALL finish)\n",
                {},
                id="in a call that the project defers",
            ),
        ],
    )
    def test_its_usage_is_carried_and_it_is_handed_the_headers(
        self, tmp_path: Path, after: str, directories: dict[str, str]
    ) -> None:
        """The build passes only if ``Stranger`` and the definition file, which read the vendor's
        header through ``ddd_types.h``, are given the flag, and ``Owner`` finds ``Owner.h``."""
        before = self.STRANGER + self.IMAGE + self.CALL
        self.write(tmp_path, before, after, **directories)
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")
        types = (tmp_path / "build" / "ddd" / "img" / "ddd_types.h").read_text(encoding="utf-8")
        assert '#include "vendor_types.h"' in types

    @pytest.mark.parametrize("owner", [OWNER, OWNER_BY_OPTION], ids=["defined", "an option"])
    @pytest.mark.parametrize("before", [True, False], ids=["registered before", "late too"])
    def test_it_is_compiled_under_what_the_headers_carry(
        self, tmp_path: Path, owner: str, before: bool
    ) -> None:
        """``Stranger`` is the one registered after the call, and reads the vendor's header in its
        turn, which takes the directory and the flag of ``Owner``, wherever that one is."""
        image = self.IMAGE.replace("stranger", "owner")
        linked = "target_link_libraries(img PRIVATE stranger)\n"
        call = owner + image + self.CALL if before else image + self.CALL + owner
        self.write(tmp_path, call, self.STRANGER, linked)
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")

    ASKS = """target_compile_definitions(asking PUBLIC "READ_BY=$<TARGET_PROPERTY:NAME>")
ddd_add_component(asking JSON shared.ddd.json)
target_link_libraries(img PRIVATE asking)
"""

    @pytest.mark.parametrize(
        ("asking", "compiled"),
        [
            pytest.param("add_library(asking STATIC group.c)\n" + ASKS, True, id="compiled here"),
            pytest.param(
                "add_library(asking INTERFACE IMPORTED)\n"
                + ASKS.replace("PUBLIC", "INTERFACE")
                + "target_link_libraries(stranger PRIVATE asking)\n",
                False,
                id="imported, and linked by a reader too",
            ),
        ],
    )
    def test_a_requirement_that_asks_for_its_reader_is_answered_for_each(
        self, tmp_path: Path, asking: str, compiled: bool
    ) -> None:
        """As it is where the component is registered before the call: a definition that spells
        the name of whatever is compiled under it has one value for each, and not the image's for
        all of them. Beside its own, a compiler warns of that one; where the reader links the
        component itself, behind the headers, it is the only one, CMake reading each target once."""
        self.write(tmp_path, self.STRANGER, self.IMAGE, self.CALL, asking)
        configure(tmp_path, tmp_path / "build")
        said = {
            name: re.findall(r"READ_BY=(\w+)", command)
            for name, command in self.commands(tmp_path / "build").items()
        }
        readers = {"stranger.c": "stranger", "main.c": "img", "ddd_globals.c": "img_ddd_globals"}
        if compiled:
            readers["group.c"] = "asking"
        assert said == {name: [reader] for name, reader in readers.items()}

    def test_one_of_another_directory_is_handed_them_under_an_old_policy_level(
        self, tmp_path: Path
    ) -> None:
        """Where a project includes the module under a level below 3.13, the module's functions
        have it, and ``target_link_libraries()`` refuses a target of another directory (CMP0079)."""
        self.write(
            tmp_path,
            self.STRANGER + self.IMAGE + self.CALL,
            "add_subdirectory(below)\n" + self.LINKED,
            level="3.12",
            below=self.OWNER,
        )
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")

    @pytest.mark.parametrize("library", ["INTERFACE", "STATIC ../group.c"])
    @pytest.mark.parametrize(
        ("linked", "app"),
        [
            pytest.param("", "target_link_libraries(stranger PRIVATE words)\n", id="by its name"),
            pytest.param(
                "target_link_libraries(stranger PRIVATE words)\n",
                "add_library(words INTERFACE IMPORTED)\n",
                id="by a name that means another target where the call is",
            ),
            pytest.param(
                "target_link_libraries(stranger PRIVATE words)\n",
                "add_library(words INTERFACE IMPORTED)\n"
                "ddd_add_component(words JSON ../shared.ddd.json)\n",
                id="by a name that the call has served",
            ),
        ],
    )
    def test_a_vocabulary_registered_in_a_later_directory_has_its_usage_carried(
        self, tmp_path: Path, linked: str, app: str, library: str
    ) -> None:
        """A vocabulary declares no component, so it may be registered once the directory of the
        call is done, on a target that the image reaches through a private link alone. CMake takes
        its name twice where the other is imported, which is seen in its own directory only, and
        looks up what the headers name from the directory of the call."""
        published = library.split()[0].replace("STATIC", "PUBLIC")
        self.write(
            tmp_path,
            self.STRANGER,
            linked,
            "add_subdirectory(app)\nadd_subdirectory(words)\n",
            app=app + self.IMAGE + self.CALL,
            words=f"add_library(words {library})\n"
            f'target_include_directories(words {published} "${{CMAKE_SOURCE_DIR}}/vendor")\n'
            f"target_compile_definitions(words {published} VENDOR_PROFILE=1)\n"
            "ddd_add_component(words JSON types.ddd.json)\n",
        )
        types = component("Owner", owns_the_type=True)["component"]["types"]
        (tmp_path / "words" / "types.ddd.json").write_text(json.dumps({"types": types}), "utf-8")
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")

    def test_an_imported_one_is_read_where_nobody_else_sees_it(self, tmp_path: Path) -> None:
        """An imported target is seen in the directory defining it and below. What one publishes
        that the image reaches through ``Group``, defined beside it, is carried all the same, though
        neither the image nor the headers are in a directory that sees it."""
        self.write(
            tmp_path,
            self.STRANGER,
            "add_subdirectory(app)\nadd_subdirectory(words)\n",
            app=self.IMAGE + "target_link_libraries(img PRIVATE group)\n" + self.CALL,
            words="add_library(words INTERFACE IMPORTED)\n"
            'target_include_directories(words INTERFACE "${CMAKE_SOURCE_DIR}/vendor")\n'
            "target_compile_definitions(words INTERFACE VENDOR_PROFILE=1)\n"
            "ddd_add_component(words JSON types.ddd.json)\n"
            "add_library(group STATIC ../group.c)\n"
            "target_link_libraries(group PRIVATE words)\n",
        )
        types = component("Owner", owns_the_type=True)["component"]["types"]
        (tmp_path / "words" / "types.ddd.json").write_text(json.dumps({"types": types}), "utf-8")
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")

    LATER = """function(later turns body)
  if(turns GREATER 0)
    math(EXPR left "${turns} - 1")
    cmake_language(EVAL CODE "cmake_language(DEFER CALL later ${left} [==[${body}]==])")
    return()
  endif()
  cmake_language(EVAL CODE "${body}")
endfunction()
"""
    """Has the directory make the calls of a body in a call that a deferred call defers, so many
    times over."""

    @pytest.mark.parametrize("turns", [2, 3])
    def test_its_usage_is_carried_however_late_it_is_registered(
        self, tmp_path: Path, turns: int
    ) -> None:
        """In a call that a deferred call defers, say, which comes after whatever the module defers:
        what is generated from its description is compiled under its flags all the same. No
        generation declares its header by then, so it is handed none: its build stops at the
        header, where one handed it would be compiled against the old one after a change."""
        self.write(
            tmp_path,
            self.STRANGER + self.IMAGE + self.CALL,
            self.LATER + f"later({turns} [=[{self.OWNER}{self.LINKED}]=])\n",
        )
        configure(tmp_path, tmp_path / "build")
        commands = self.commands(tmp_path / "build")
        assert "VENDOR_PROFILE" in commands["ddd_globals.c"]
        assert "VENDOR_PROFILE" in commands["stranger.c"]
        assert "ddd/img" not in commands["owner.c"]

    def test_with_a_project_it_is_handed_them_however_late_it_is_registered(
        self, tmp_path: Path
    ) -> None:
        """The project names its components, so that every header is declared: what a call registers
        and links once others had the headers handed is handed them as well, and those not twice."""
        given = {"project": {"name": "Given", "includes": ["owner.ddd.json"]}}
        self.write(
            tmp_path,
            self.STRANGER + self.IMAGE,
            self.CALL.replace("TEMPLATE_DIRECTORY", "PROJECT given.ddd.json TEMPLATE_DIRECTORY"),
            "add_library(group STATIC group.c)\n"
            "ddd_add_component(group JSON double.ddd.json)\n"
            "target_link_libraries(img PRIVATE group)\n",
            self.LATER + f"later(3 [=[{self.OWNER}{self.LINKED}]=])\n",
            "later(6 [=[get_property(links TARGET group PROPERTY LINK_LIBRARIES)\n"
            'message(STATUS "group links [${links}]")]=])\n',
        )
        (tmp_path / "given.ddd.json").write_text(json.dumps(given), encoding="utf-8")
        said = configure(tmp_path, tmp_path / "build").stdout
        assert "group links [img_ddd_late_headers]" in said
        commands = self.commands(tmp_path / "build")
        assert "ddd/img" in commands["group.c"]
        assert "ddd/img" in commands["owner.c"]
        build(tmp_path / "build", "owner")

    @pytest.mark.parametrize("generator", ["Ninja", MAKE])
    @pytest.mark.parametrize(
        "project", ["", "PROJECT project.ddd.json "], ids=["collected", "given"]
    )
    def test_it_is_compiled_after_the_generation(
        self, tmp_path: Path, project: str, generator: str
    ) -> None:
        """Built alone in a fresh tree, it finds the header the generation writes for it. ``Double``
        is registered after the call, with a project given by hand as well."""
        self.write(
            tmp_path,
            self.STRANGER,
            self.IMAGE,
            self.CALL.replace("TEMPLATE_DIRECTORY", project + "TEMPLATE_DIRECTORY"),
            "add_library(late STATIC late.c)\nddd_add_component(late JSON double.ddd.json)\n",
            "target_link_libraries(img PRIVATE late)\n",
        )
        (tmp_path / "late.c").write_text('#include "Double.h"\n', encoding="utf-8")
        includes = {"name": "Late", "includes": ["stranger.ddd.json", "double.ddd.json"]}
        (tmp_path / "project.ddd.json").write_text(json.dumps({"project": includes}), "utf-8")
        configure(tmp_path, tmp_path / "build", generator=generator)
        build(tmp_path / "build", "late")

    @pytest.mark.parametrize("generator", ["Ninja", MAKE])
    @pytest.mark.parametrize("before", [True, False], ids=["before the call", "after it"])
    def test_one_whose_own_step_writes_its_description_builds_by_the_recipe_of_the_page(
        self, tmp_path: Path, before: bool, generator: str
    ) -> None:
        """A component of another directory whose c file and description come out of one step: the
        generation waits for the step, which would wait for the generation with the component. A
        target of the step's own, which the component depends on and the call names in ``DEPENDS``,
        opens the circle."""
        added = "add_subdirectory(below)\n"
        call = self.CALL.replace("TEMPLATE_DIRECTORY", "DEPENDS model TEMPLATE_DIRECTORY")
        self.write(
            tmp_path,
            added if before else "",
            "add_executable(img main.c)\n" + call,
            "" if before else added,
            "target_link_libraries(img PRIVATE modelled)\n",
            below="""add_custom_command(OUTPUT model.c model.ddd.json
  COMMAND "${CMAKE_COMMAND}" -E copy "${CMAKE_SOURCE_DIR}/model.in" model.c
  COMMAND "${CMAKE_COMMAND}" -E copy "${CMAKE_SOURCE_DIR}/double.ddd.json" model.ddd.json
  DEPENDS "${CMAKE_SOURCE_DIR}/model.in" "${CMAKE_SOURCE_DIR}/double.ddd.json")
add_custom_target(model DEPENDS model.c model.ddd.json)
add_library(modelled STATIC model.c)
add_dependencies(modelled model)
ddd_add_component(modelled JSON "${CMAKE_CURRENT_BINARY_DIR}/model.ddd.json")
""",
        )
        (tmp_path / "model.in").write_text('#include "Double.h"\n', encoding="utf-8")
        configure(tmp_path, tmp_path / "build", generator=generator)
        build(tmp_path / "build")
        # The description is there now, so this one configures again and declares the header.
        build(tmp_path / "build")

    @pytest.mark.parametrize(
        "linked",
        [
            pytest.param("target_link_libraries(img PRIVATE owner)\n", id="by the image"),
            pytest.param(
                "add_library(glue INTERFACE IMPORTED)\n"
                "target_link_libraries(glue INTERFACE owner)\n"
                "target_link_libraries(img PRIVATE glue)\n",
                id="by a target that its directory alone sees",
            ),
        ],
    )
    def test_one_of_a_later_directory_is_handed_them_with_a_project(
        self, tmp_path: Path, linked: str
    ) -> None:
        """The components are the ones that the project names there, so one may be registered once
        the directory of the call is done: who is handed the headers is settled after that. An
        imported target is out of sight by then, and ``owner`` no target yet where it is seen."""
        call = self.CALL.replace(
            "TEMPLATE_DIRECTORY", "PROJECT ../given.ddd.json TEMPLATE_DIRECTORY"
        )
        self.write(
            tmp_path,
            "add_subdirectory(app)\nadd_subdirectory(late)\n",
            app='add_executable(img "${CMAKE_SOURCE_DIR}/main.c")\n' + linked + call,
            late=self.OWNER,
        )
        given = {"project": {"name": "Given", "includes": ["owner.ddd.json"]}}
        (tmp_path / "given.ddd.json").write_text(json.dumps(given), encoding="utf-8")
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build", "owner")

    def test_one_whose_header_the_generation_does_not_declare_is_handed_none(
        self, tmp_path: Path
    ) -> None:
        """Collected, the same link through a target that the image's directory alone sees reaches a
        component that the generation knew nothing of: its usage is carried, and its build stops at
        the header, as it did, where a change of one handed it would come a build late."""
        glue = "add_library(glue INTERFACE IMPORTED)\ntarget_link_libraries(glue INTERFACE owner)\n"
        self.write(
            tmp_path,
            self.STRANGER,
            "add_subdirectory(app)\nadd_subdirectory(late)\n",
            app=self.IMAGE + glue + "target_link_libraries(img PRIVATE glue)\n" + self.CALL,
            late=self.OWNER,
        )
        configure(tmp_path, tmp_path / "build")
        commands = self.commands(tmp_path / "build")
        assert "VENDOR_PROFILE" in commands["ddd_globals.c"]
        assert "ddd/img" not in commands["owner.c"]

    def test_each_component_of_one_linked_too_late_is_named(self, tmp_path: Path) -> None:
        """A target may register several descriptions, and each of its headers is undeclared."""
        self.write(
            tmp_path,
            self.STRANGER,
            "add_subdirectory(app)\n",
            self.OWNER,
            "ddd_add_component(owner JSON double.ddd.json)\n",
            self.LINKED,
            app=self.IMAGE + self.CALL,
        )
        run = attempt(tmp_path, tmp_path / "build")
        said = " ".join((run.stdout + run.stderr).split())
        assert run.returncode != 0, said
        assert 'ddd_generate: "img" reaches the component(s) "Double", "Owner" through' in said

    @pytest.mark.parametrize(
        "linked",
        [
            "add_library(parts INTERFACE)\n"
            "set_property(TARGET parts PROPERTY PARTS owner)\n"
            "target_link_libraries(img PRIVATE $<TARGET_PROPERTY:parts,PARTS>)\n",
            "target_link_libraries(img PRIVATE facade)\n",
            LATER + f"later(4 [=[{LINKED}]=])\n",
        ],
        ids=["a property", "a target imported elsewhere", "a call that a deferred call defers"],
    )
    @pytest.mark.parametrize("project", ["", "PROJECT given.ddd.json "], ids=["collected", "given"])
    def test_one_not_found_in_time_is_handed_them_once_a_link_names_it(
        self, tmp_path: Path, project: str, linked: str
    ) -> None:
        """The module reads the names in the link lists once the calls that the project defers are
        made. What the image links by no name that it finds there has its usage carried and is
        handed no headers, so that its build stops at its own; a link that names it, beside the
        one it has, has it handed them, and its header declared."""
        given = {"project": {"name": "Given", "includes": ["owner.ddd.json"]}}
        elsewhere = """add_library(glue INTERFACE IMPORTED)
target_link_libraries(glue INTERFACE owner)
add_library(facade INTERFACE)
target_link_libraries(facade INTERFACE glue)
"""
        for named in ("", self.LINKED):
            source = tmp_path / ("named" if named else "alone")
            source.mkdir()
            self.write(
                source,
                self.STRANGER + "add_subdirectory(elsewhere)\n" + self.IMAGE,
                self.CALL.replace("TEMPLATE_DIRECTORY", project + "TEMPLATE_DIRECTORY"),
                self.OWNER + linked + named,
                elsewhere=elsewhere,
            )
            (source / "given.ddd.json").write_text(json.dumps(given), encoding="utf-8")
            configure(source, source / "build")
            commands = self.commands(source / "build")
            assert ("VENDOR_PROFILE" in commands["ddd_globals.c"]) is not bool(project)
            assert ("ddd/img" in commands["owner.c"]) is bool(named)
        build(source / "build", "owner")

    @pytest.mark.parametrize(
        "linked",
        [
            "target_link_libraries(glue INTERFACE owner)\n",
            "cmake_language(DEFER CALL target_link_libraries glue INTERFACE owner)\n",
        ],
        ids=["at once", "in a deferred call"],
    )
    @pytest.mark.parametrize(
        "project", ["", "PROJECT ../given.ddd.json "], ids=["collected", "given"]
    )
    def test_one_reached_through_a_target_of_the_image_s_directory_alone_is_handed_them(
        self, tmp_path: Path, project: str, linked: str
    ) -> None:
        """An imported target is seen in the directory defining it and below, not at the end of
        the configure in the directory above, where the links are read once more."""
        self.write(
            tmp_path,
            self.STRANGER,
            "add_subdirectory(app)\n",
            app=self.IMAGE
            + self.CALL.replace("TEMPLATE_DIRECTORY", project + "TEMPLATE_DIRECTORY")
            + self.OWNER
            + "add_library(glue INTERFACE IMPORTED)\n"
            + linked
            + "target_link_libraries(img PRIVATE glue)\n",
        )
        given = {"project": {"name": "Given", "includes": ["owner.ddd.json"]}}
        (tmp_path / "given.ddd.json").write_text(json.dumps(given), encoding="utf-8")
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build", "owner")

    TESTS = """add_library(double STATIC "${CMAKE_SOURCE_DIR}/double.c")
target_compile_definitions(double PUBLIC DOUBLED=1)
ddd_add_component(double JSON "${CMAKE_SOURCE_DIR}/double.ddd.json")
add_executable(test "${CMAKE_SOURCE_DIR}/test.c")
target_link_libraries(test PRIVATE double)
"""
    """The unit tests of the product, written below it: a double under a flag of its own, with a
    description of its own, that the test links and the product does not."""

    @pytest.mark.parametrize(
        "project", ["", "PROJECT project.ddd.json "], ids=["collected", "given"]
    )
    def test_one_that_the_image_does_not_link_gives_and_is_given_nothing(
        self, tmp_path: Path, project: str
    ) -> None:
        """Nor is it given anything by ``Shared``, an interface library that both link, registered
        after the call as well: its flag reaches both, and no header of the image the double. The
        definitions are compiled under it in the collected mode, ``PROJECT`` leaving that to the
        project."""
        self.write(
            tmp_path,
            self.OWNER,
            "add_executable(img main.c)\ntarget_link_libraries(img PRIVATE owner)\n",
            self.CALL.replace("TEMPLATE_DIRECTORY", project + "TEMPLATE_DIRECTORY"),
            "add_library(shared INTERFACE)\n"
            "target_compile_definitions(shared INTERFACE SHARED=1)\n"
            "ddd_add_component(shared JSON shared.ddd.json)\n"
            "target_link_libraries(img PRIVATE shared)\n",
            self.TESTS,
            "target_link_libraries(double PRIVATE shared)\n",
        )
        includes = {"name": "Late", "includes": ["owner.ddd.json", "shared.ddd.json"]}
        (tmp_path / "project.ddd.json").write_text(json.dumps({"project": includes}), "utf-8")
        configure(tmp_path, tmp_path / "build")
        commands = self.commands(tmp_path / "build")
        assert "ddd/img" in commands["owner.c"]
        assert "DOUBLED" in commands["double.c"]
        assert "SHARED" in commands["double.c"]
        assert "ddd/img" not in commands["double.c"]
        assert "VENDOR_PROFILE" not in commands["double.c"]
        assert ("SHARED" in commands["ddd_globals.c"]) is (project == "")
        others = {name: said for name, said in commands.items() if "DOUBLED" in said}
        assert sorted(others) == ["double.c", "test.c"]

    @pytest.mark.parametrize(
        ("spelled", "project"),
        [
            pytest.param("$<$<BOOL:OFF>:double>", "", id="behind an expression"),
            pytest.param(
                "$<$<BOOL:OFF>:double>",
                "PROJECT project.ddd.json ",
                id="behind an expression, with a project",
            ),
            pytest.param('"${CMAKE_SOURCE_DIR}/prebuilt/double/libparts.a"', "", id="in a path"),
            pytest.param('"-Wl,--defsym,double=0"', "", id="in a flag"),
        ],
    )
    def test_one_that_the_links_of_the_image_only_name_is_given_nothing(
        self, tmp_path: Path, spelled: str, project: str
    ) -> None:
        """The module reads the names in the links, and cannot tell what CMake makes of them: an
        expression that comes to nothing here, or a directory of the supplier's that is called as
        the unit test's double is. The double is compiled as it was, and gives nothing."""
        self.write(
            tmp_path,
            self.OWNER,
            "add_library(group STATIC group.c)\nadd_executable(img main.c)\n",
            f"target_link_libraries(img PRIVATE owner group {spelled})\n",
            self.CALL.replace("TEMPLATE_DIRECTORY", project + "TEMPLATE_DIRECTORY"),
            self.TESTS,
        )
        given = {"project": {"name": "Given", "includes": ["owner.ddd.json"]}}
        (tmp_path / "project.ddd.json").write_text(json.dumps(given), encoding="utf-8")
        configure(tmp_path, tmp_path / "build")
        commands = self.commands(tmp_path / "build")
        assert "ddd/img" in commands["owner.c"]
        assert "ddd/img" not in commands["double.c"]
        assert "VENDOR_PROFILE" not in commands["double.c"]
        assert "ddd/img" not in commands["group.c"], "a library registered nowhere"
        others = {name: said for name, said in commands.items() if "DOUBLED" in said}
        assert sorted(others) == ["double.c", "test.c"]

    @pytest.mark.parametrize("registered", [True, False], ids=["registered", "registered nowhere"])
    def test_one_of_the_name_of_an_archive_that_the_image_links_is_given_nothing(
        self, tmp_path: Path, registered: bool
    ) -> None:
        """An imported target is seen in its own directory and below, so that CMake takes the name
        again beside it: the product links the supplier's ``double``, and the unit tests below it
        compile what stands in for it, under the same name. Registered nowhere, it is no component,
        and does not even wait for the generation, which may wait for a tool that it is part of."""
        archive = """add_library(double STATIC IMPORTED)
set_target_properties(double PROPERTIES IMPORTED_LOCATION "${CMAKE_SOURCE_DIR}/libdouble.a")
ddd_add_component(double JSON "${CMAKE_SOURCE_DIR}/double.ddd.json")
target_link_libraries(img PRIVATE double)
"""
        tests = "".join(
            line
            for line in self.TESTS.splitlines(keepends=True)
            if registered or "ddd_add_component" not in line
        )
        look = """function(look)
  get_property(links TARGET double PROPERTY LINK_LIBRARIES)
  message(STATUS "double links [${links}]")
endfunction()
"""
        self.write(
            tmp_path,
            "add_subdirectory(product)\nadd_subdirectory(tests)\n" + look + self.ONCE_DONE,
            product=self.OWNER + self.IMAGE.replace("stranger", "owner") + self.CALL + archive,
            tests=tests,
        )
        said = configure(tmp_path, tmp_path / "build").stdout
        command = self.commands(tmp_path / "build")["double.c"]
        assert "DOUBLED" in command
        assert "ddd/img" not in command
        assert "VENDOR_PROFILE" not in command
        assert ("double links []" in said) is not registered

    def test_an_imported_library_has_its_usage_carried_and_is_handed_nothing(
        self, tmp_path: Path
    ) -> None:
        """A supplier's archive compiles nothing, and CMake links nothing into it. ``Stranger``, in
        a directory where the archive's target is not seen, is given its flag all the same."""
        self.write(
            tmp_path,
            "add_subdirectory(parts)\nadd_subdirectory(app)\n",
            parts=self.STRANGER.replace("stranger.", "../stranger."),
            app=self.IMAGE
            + self.CALL
            + "add_library(supplier STATIC IMPORTED)\n"
            + "set_target_properties(supplier PROPERTIES IMPORTED_LOCATION "
            + '"${CMAKE_SOURCE_DIR}/libsupplier.a" INTERFACE_COMPILE_DEFINITIONS SUPPLIED=1)\n'
            + "ddd_add_component(supplier JSON ../double.ddd.json)\n"
            + "target_link_libraries(img PRIVATE supplier)\n",
        )
        configure(tmp_path, tmp_path / "build")
        commands = self.commands(tmp_path / "build")
        assert "SUPPLIED" in commands["ddd_globals.c"]
        assert "SUPPLIED" in commands["stranger.c"]

    def test_what_is_handed_nothing_is_left_as_it_was_written(self, tmp_path: Path) -> None:
        """An interface library and an archive, which compile nothing, and a library that is
        registered nowhere, each linked by the image. ``Late``, beside them, is linked to what hands
        it the headers, and ``Stranger``, registered before the call, to the headers alone."""
        look = """function(look)
  foreach(target IN ITEMS words archive group late stranger)
    get_property(links TARGET ${target} PROPERTY LINK_LIBRARIES)
    message(STATUS "${target} links [${links}]")
  endforeach()
endfunction()
"""
        self.write(
            tmp_path,
            self.STRANGER + self.IMAGE + self.CALL,
            "add_library(words INTERFACE)\nddd_add_component(words JSON shared.ddd.json)\n",
            "add_library(archive STATIC IMPORTED)\nset_target_properties(archive PROPERTIES "
            'IMPORTED_LOCATION "${CMAKE_SOURCE_DIR}/libarchive.a")\n'
            "ddd_add_component(archive JSON owner.ddd.json)\n",
            "add_library(group STATIC group.c)\n",
            "add_library(late STATIC double.c)\nddd_add_component(late JSON double.ddd.json)\n",
            "target_link_libraries(img PRIVATE words archive group late)\n",
            look + self.ONCE_DONE,
        )
        said = configure(tmp_path, tmp_path / "build").stdout
        assert re.findall(r"-- (\w+ links \[.*\])", said) == [
            "words links []",
            "archive links []",
            "group links []",
            "late links [img_ddd_late_headers]",
            "stranger links [img_ddd_headers]",
        ]

    @pytest.mark.parametrize(
        "headers",
        [
            "test_ddd_headers",
            "Test::headers",
            "test_ddd_headers shared",
            "test_ddd_headers stranger",
        ],
    )
    def test_one_that_links_the_headers_of_an_image_itself_is_handed_no_others(
        self, tmp_path: Path, headers: str
    ) -> None:
        """Linked by two images, it has said which headers it compiles against, under their own
        name or an alias of the project's, whatever it links after them: ``Stranger``, which is
        handed those of ``img``, does not pass them on."""
        self.write(
            tmp_path,
            self.OWNER,
            "add_executable(img main.c)\ntarget_link_libraries(img PRIVATE owner)\n",
            self.CALL,
            self.TESTS,
            self.STRANGER,
            "target_link_libraries(img PRIVATE double stranger)\n",
            self.CALL.replace("img ", "test NO_PROPAGATE_HEADERS "),
            "add_library(Test::headers ALIAS test_ddd_headers)\nadd_library(shared INTERFACE)\n",
            f"target_link_libraries(double PRIVATE {headers})\n",
        )
        configure(tmp_path, tmp_path / "build")
        commands = self.commands(tmp_path / "build")
        assert "ddd/img" in commands["stranger.c"]
        assert "ddd/test" in commands["double.c"]
        assert "ddd/img" not in commands["double.c"]

    def test_an_imported_one_adds_no_target_that_its_directory_compiles(
        self, tmp_path: Path
    ) -> None:
        """A project may give each target of a directory its warnings, which CMake refuses of an
        interface library: the check of the description is the only target that comes, as it was."""
        self.write(
            tmp_path,
            self.STRANGER + self.IMAGE + self.CALL + "add_subdirectory(below)\n",
            below="add_library(supplier INTERFACE IMPORTED)\n"
            "ddd_add_component(supplier JSON ../double.ddd.json)\n"
            "get_property(targets DIRECTORY PROPERTY BUILDSYSTEM_TARGETS)\n"
            'message(STATUS "below: [${targets}]")\n',
        )
        assert "below: [supplier.ddd]" in configure(tmp_path, tmp_path / "build").stdout

    def test_one_that_is_exported_is_exported_as_it_was(self, tmp_path: Path) -> None:
        """What a static library links privately is on the interface of its export all the same, and
        CMake refuses an export naming a target that is in none: the headers are not put there."""
        exported = "export(TARGETS owner NAMESPACE Parts:: FILE parts.cmake)\n"
        self.write(
            tmp_path, self.STRANGER, self.IMAGE, self.CALL, self.OWNER, self.LINKED, exported
        )
        configure(tmp_path, tmp_path / "build")
        assert "ddd/img" in self.commands(tmp_path / "build")["owner.c"]
        said = (tmp_path / "build" / "parts.cmake").read_text(encoding="utf-8")
        assert "add_library(Parts::owner STATIC IMPORTED)" in said
        assert "img_ddd_headers" not in said

    def test_one_that_links_the_image_says_nothing_of_the_module_s_in_its_export(
        self, tmp_path: Path
    ) -> None:
        """An image may be a library, and a component link it. CMake then exports of the component
        whatever the image's links bring, and what the module has them bring names targets of this
        build, which another build does not have: its configure stopped at the first. The
        description alone is exported, as it always was."""
        linking = "target_link_libraries(owner PUBLIC img)\n"
        exported = "owner img stranger img_ddd_globals img_ddd_headers"
        self.write(
            tmp_path,
            self.STRANGER + self.IMAGE.replace("add_executable(img", "add_library(img STATIC"),
            self.CALL + self.OWNER + linking,
            f"export(TARGETS {exported} NAMESPACE Parts:: FILE parts.cmake)\n",
        )
        configure(tmp_path, tmp_path / "build")
        said = (tmp_path / "build" / "parts.cmake").read_text(encoding="utf-8")
        assert "add_library(Parts::owner STATIC IMPORTED)" in said
        assert set(re.findall(r"INTERFACE_DDD_\w+", said)) == {"INTERFACE_DDD_JSON"}

    @pytest.mark.parametrize("beside", ["", " img"], ids=["alone", "beside the image"])
    def test_what_was_exported_before_is_exported_as_it_was(
        self, tmp_path: Path, beside: str
    ) -> None:
        """CMake asks for the headers in the export of a component registered before the call,
        which links them. That export is the same to the word once a unit test below registers its
        double: it names no target that it lacks, which CMake refuses."""
        self.write(
            tmp_path,
            self.OWNER,
            "add_executable(img main.c)\ntarget_link_libraries(img PRIVATE owner)\n",
            self.CALL,
            "if(TESTS)\n" + self.TESTS + "endif()\n",
            f"export(TARGETS owner img_ddd_headers{beside} NAMESPACE Parts:: FILE parts.cmake)\n",
        )
        exported = []
        for tests in ("OFF", "ON"):
            built = tmp_path / tests
            configure(tmp_path, built, f"-DTESTS={tests}")
            said = (built / "parts.cmake").read_text(encoding="utf-8")
            exported.append(said.replace(built.as_posix(), ""))
        assert "Parts::img_ddd_headers" in exported[0]
        assert exported[1] == exported[0]

    def test_none_is_handed_the_headers_where_the_call_keeps_them(self, tmp_path: Path) -> None:
        """``NO_PROPAGATE_HEADERS`` holds for whatever is registered later, whose usage the headers
        carry all the same."""
        kept = self.CALL.replace("img ", "img NO_PROPAGATE_HEADERS ")
        self.write(tmp_path, self.STRANGER, self.IMAGE, kept, self.OWNER, self.LINKED)
        configure(tmp_path, tmp_path / "build")
        commands = self.commands(tmp_path / "build")
        assert "ddd/img" not in commands["owner.c"]
        assert "VENDOR_PROFILE" in commands["ddd_globals.c"]

    def test_a_second_image_keeping_its_headers_hands_none(self, tmp_path: Path) -> None:
        """Two images link ``Owner``, registered after both calls: it is handed the headers of the
        one, and not those of the other, whose call came first and has ``NO_PROPAGATE_HEADERS``. The
        definitions of each are compiled under its flag, without which neither builds."""
        self.write(
            tmp_path,
            self.STRANGER,
            "add_executable(test test.c)\n",
            self.CALL.replace("img ", "test NO_PROPAGATE_HEADERS "),
            self.IMAGE,
            self.CALL,
            self.OWNER,
            self.LINKED,
            "target_link_libraries(test PRIVATE owner)\n",
        )
        configure(tmp_path, tmp_path / "build")
        command = self.commands(tmp_path / "build")["owner.c"]
        assert "ddd/img" in command
        assert "ddd/test" not in command
        build(tmp_path / "build")

    @staticmethod
    def definitions(build_dir: Path) -> dict[str, str]:
        """What the definitions of each image are compiled with, by the name of the image."""
        listed = json.loads((build_dir / "compile_commands.json").read_text(encoding="utf-8"))
        return {
            PurePosixPath(entry["file"].replace("\\", "/")).parent.name: entry["command"].replace(
                "\\", "/"
            )
            for entry in listed
            if entry["file"].endswith("ddd_globals.c")
        }

    KEPT = CALL.replace("img ", "img NO_PROPAGATE_HEADERS ")
    BY_HAND = "target_link_libraries(stranger PRIVATE img_ddd_headers)\n"
    ANOTHER = """add_executable(test "${CMAKE_SOURCE_DIR}/test.c")
target_link_libraries(test PRIVATE stranger)
""" + CALL.replace("img ", "test NO_PROPAGATE_HEADERS ")
    GIVEN = ANOTHER.replace("TEMPLATE_DIRECTORY", "PROJECT given.ddd.json TEMPLATE_DIRECTORY")

    @pytest.mark.parametrize("owner", [OWNER, OWNER_BY_OPTION], ids=["defined", "an option"])
    @pytest.mark.parametrize(
        "pieces",
        [
            pytest.param(
                (STRANGER, IMAGE, KEPT, ANOTHER, BY_HAND, OWNER, LINKED), id="linked by hand"
            ),
            pytest.param((IMAGE, CALL, ANOTHER, STRANGER, OWNER, LINKED), id="handed"),
            pytest.param(
                (IMAGE, CALL, ANOTHER, STRANGER.replace("STATIC", "SHARED"), OWNER, LINKED),
                id="handed and a shared library",
            ),
            pytest.param(
                (STRANGER, IMAGE, KEPT, GIVEN, BY_HAND, OWNER, LINKED), id="given a project"
            ),
            pytest.param(
                (STRANGER, IMAGE, KEPT, BY_HAND, OWNER, LINKED, ANOTHER), id="called afterwards"
            ),
            pytest.param(
                (STRANGER, IMAGE, KEPT, BY_HAND, OWNER, LINKED, GIVEN),
                id="given a project and called afterwards",
            ),
        ],
    )
    def test_the_usage_an_object_is_compiled_under_since_reaches_each_image_linking_it(
        self, tmp_path: Path, pieces: tuple[str, ...], owner: str
    ) -> None:
        """Both images link ``Stranger``, which is compiled once, against the headers of ``img``,
        and so under what ``Owner`` publishes, which ``img`` alone links. A flag may change the
        layout of a type, so ``test`` is given it: what is generated for it has to agree with
        ``Stranger``, a project given by hand included, whose headers carry nothing else. The
        headers it reads are its own, and what asks for its reader is answered for it."""
        owner += 'target_compile_definitions(owner PUBLIC "READ_BY=$<TARGET_PROPERTY:NAME>")\n'
        self.write(tmp_path, *(owner if piece is self.OWNER else piece for piece in pieces))
        self.give(tmp_path)
        configure(tmp_path, tmp_path / "build")
        assert "VENDOR_PROFILE" in self.commands(tmp_path / "build")["stranger.c"]
        definitions = self.definitions(tmp_path / "build")
        for image in ("img", "test"):
            assert "VENDOR_PROFILE" in definitions[image]
            assert re.findall(r"READ_BY=(\w+)", definitions[image]) == [f"{image}_ddd_globals"]
        assert "ddd/img" not in definitions["test"]

    @pytest.mark.parametrize("another", [ANOTHER, GIVEN], ids=["collected", "given a project"])
    def test_the_directory_of_that_usage_stays_with_the_image_linking_it(
        self, tmp_path: Path, another: str
    ) -> None:
        """A unit test has a fake of the vendor's header, in a system directory, which a compiler
        searches last. Were it given the directory of ``Owner`` with the flag, it would find the
        header of the product, and say nothing."""
        fake = "target_include_directories(test SYSTEM PRIVATE fake)\n"
        pieces = (self.STRANGER, self.IMAGE, self.KEPT, another, fake, self.BY_HAND)
        self.write(tmp_path, *pieces, self.OWNER, self.LINKED)
        self.give(tmp_path)
        configure(tmp_path, tmp_path / "build")
        commands, definitions = (
            read(tmp_path / "build") for read in (self.commands, self.definitions)
        )
        assert "/vendor" in definitions["img"]
        for compiled in (commands["test.c"], definitions["test"]):
            assert "VENDOR_PROFILE" in compiled
            assert "/vendor" not in compiled

    @staticmethod
    def give(tmp_path: Path) -> None:
        """The project description of the images given one, which names ``Stranger`` alone."""
        project = {"project": {"name": "Given", "includes": ["stranger.ddd.json"]}}
        (tmp_path / "given.ddd.json").write_text(json.dumps(project), encoding="utf-8")

    def test_what_reaches_an_image_so_goes_on_to_the_next(self, tmp_path: Path) -> None:
        """``Double`` is compiled against the headers of ``test``, which have the flag through
        ``Stranger`` alone, and ``last`` links ``Double`` and nothing else."""
        double = """add_library(double STATIC double.c)
ddd_add_component(double JSON double.ddd.json)
target_link_libraries(double PRIVATE test_ddd_headers)
target_link_libraries(test PRIVATE double)
"""
        last = self.ANOTHER.replace("(test ", "(last ").replace("stranger", "double")
        pieces = (self.STRANGER, self.IMAGE, self.KEPT, self.ANOTHER, last, self.BY_HAND)
        self.write(tmp_path, *pieces, self.OWNER, self.LINKED, double)
        configure(tmp_path, tmp_path / "build")
        assert "VENDOR_PROFILE" in self.commands(tmp_path / "build")["double.c"]
        assert "VENDOR_PROFILE" in self.definitions(tmp_path / "build")["last"]

    @pytest.mark.parametrize("project", ["", "PROJECT given.ddd.json "], ids=["collected", "given"])
    def test_an_image_handed_the_headers_of_another_has_what_came_to_them(
        self, tmp_path: Path, project: str
    ) -> None:
        """``Stranger`` is a component of ``img`` and has a dictionary of its own, so that it can be
        tested alone. Its sources are compiled under the flag of ``Owner``, which ``img`` alone
        links, and what is generated for it has to agree with them."""
        alone = self.CALL.replace("img ", f"stranger NO_PROPAGATE_HEADERS {project}")
        pieces = (self.IMAGE, self.CALL, self.STRANGER, alone, self.OWNER, self.LINKED)
        self.write(tmp_path, *pieces)
        self.give(tmp_path)
        configure(tmp_path, tmp_path / "build")
        assert "VENDOR_PROFILE" in self.commands(tmp_path / "build")["stranger.c"]
        assert "VENDOR_PROFILE" in self.definitions(tmp_path / "build")["stranger"]

    def test_what_reaches_an_image_so_comes_after_its_own(self, tmp_path: Path) -> None:
        """``Double``, which ``test`` links after ``Stranger``, publishes an option of its own. Of
        two that contradict each other a compiler takes the last, which has to be the one
        ``Stranger`` was compiled under."""
        double = """add_library(double STATIC double.c)
target_compile_options(double PUBLIC -DFAKED)
ddd_add_component(double JSON double.ddd.json)
target_link_libraries(test PRIVATE double)
"""
        pieces = (self.STRANGER, self.IMAGE, self.KEPT, self.ANOTHER, self.BY_HAND)
        self.write(tmp_path, *pieces, self.OWNER_BY_OPTION, self.LINKED, double)
        configure(tmp_path, tmp_path / "build")
        command = self.definitions(tmp_path / "build")["test"]
        assert re.findall("-DFAKED|-DVENDOR_PROFILE", command) == ["-DFAKED", "-DVENDOR_PROFILE"]

    def test_what_the_call_of_one_image_found_registered_reaches_no_other(
        self, tmp_path: Path
    ) -> None:
        """``Owner`` comes before the call of ``img``, whose headers carry its flag as ever, and
        after that of ``test``, which does not link it and stays clear of it: a unit test is not to
        be compiled under the product's ``NDEBUG`` for a component that it links. ``Double``, which
        ``img`` links too, comes after both calls, and its flag reaches ``test``."""
        double = """add_library(double STATIC double.c)
target_compile_definitions(double PUBLIC DOUBLED=1)
ddd_add_component(double JSON double.ddd.json)
target_link_libraries(img PRIVATE double)
"""
        before = (self.STRANGER, self.ANOTHER, self.OWNER, self.IMAGE, self.LINKED)
        self.write(tmp_path, *before, self.KEPT, self.BY_HAND, double)
        configure(tmp_path, tmp_path / "build")
        command = self.commands(tmp_path / "build")["stranger.c"]
        assert "VENDOR_PROFILE" in command
        assert "DOUBLED" in command
        definitions = self.definitions(tmp_path / "build")
        assert "VENDOR_PROFILE" not in definitions["test"]
        assert "DOUBLED" in definitions["test"]

    @pytest.mark.parametrize("kind", ["STATIC", "SHARED", "OBJECT"])
    def test_a_project_that_linked_them_into_the_headers_itself_is_configured_as_before(
        self, tmp_path: Path, kind: str
    ) -> None:
        """The headers carried nothing of what came late, so a project linked it into them by hand.
        What is handed to a late component must not link the headers in turn: ``Owner`` would wait
        for itself by way of ``Double``, which CMake allows of static libraries alone."""
        double = f"""add_library(double {kind} double.c)
ddd_add_component(double JSON double.ddd.json)
target_link_libraries(img PRIVATE double)
"""
        by_hand = "target_link_libraries(img_ddd_headers INTERFACE owner double)\n"
        pieces = (self.STRANGER, self.IMAGE, self.CALL, self.OWNER.replace("STATIC", kind))
        self.write(tmp_path, *pieces, self.LINKED, double, by_hand)
        configure(tmp_path, tmp_path / "build")
        assert "VENDOR_PROFILE" in self.definitions(tmp_path / "build")["img"]

    def test_what_a_project_linked_into_the_headers_itself_reaches_no_other_image(
        self, tmp_path: Path
    ) -> None:
        """``Owner`` is linked into the headers of ``img`` by hand, and ``Stranger``, which ``test``
        links too, is handed them. The flag goes on to ``test``, and not ``Owner`` itself, whose
        description would stand in its project beside that of its own double."""
        by_hand = "target_link_libraries(img_ddd_headers INTERFACE owner)\n"
        pieces = (self.IMAGE, self.CALL, self.ANOTHER, self.STRANGER, self.OWNER, self.LINKED)
        self.write(tmp_path, *pieces, by_hand)
        configure(tmp_path, tmp_path / "build")
        collected = tmp_path / "build" / "ddd" / "test" / "test.ddd.json"
        includes = json.loads(collected.read_text(encoding="utf-8"))["project"]["includes"]
        assert [PurePosixPath(name).name for name in includes] == ["stranger.ddd.json"]
        assert "VENDOR_PROFILE" in self.definitions(tmp_path / "build")["test"]

    @pytest.mark.parametrize("whose", ["img", "test"])
    def test_a_component_of_both_images_may_pass_on_the_headers_of_either(
        self, tmp_path: Path, whose: str
    ) -> None:
        """``Owner`` alone came late, both images link it, and it links the headers of one of them
        for whatever links it, as a component does whose own header includes a generated one. So
        CMake meets the directories that the late ones publish inside themselves, once for either
        image: read in the same words, it took them for a loop, and stopped."""
        both = f"""target_link_libraries(test PRIVATE owner)
target_link_libraries(owner PUBLIC {whose}_ddd_headers)
"""
        pieces = (self.STRANGER, self.IMAGE, self.KEPT, self.ANOTHER, self.OWNER, self.LINKED)
        self.write(tmp_path, *pieces, both)
        configure(tmp_path, tmp_path / "build")
        definitions = self.definitions(tmp_path / "build")
        for image in ("img", "test"):
            for published in ("/vendor", "VENDOR_PROFILE"):
                assert published in definitions[image], image

    @pytest.mark.parametrize("late", [True, False], ids=["registered after", "registered before"])
    @pytest.mark.parametrize("calls", [("img", "test"), ("test", "img")], ids=" then ".join)
    def test_two_images_reaching_a_circle_at_either_side_link_all_that_is_behind_it(
        self, tmp_path: Path, calls: tuple[str, str], late: bool
    ) -> None:
        """Two static libraries may link each other, and one image link the one, another the other.
        CMake settles once for each target whether a property may come through it, and takes one
        that it meets again on its way for one that has nothing behind it: ``Owner`` was missing in
        the description of the second image to ask, or what it publishes on that one's definitions,
        unsaid. An export of the three says of ``Owner`` that it is described, as before."""
        called = "".join(self.CALL.replace("img ", f"{x} NO_PROPAGATE_HEADERS ") for x in calls)
        owner = self.OWNER + "target_compile_options(owner PUBLIC -DBY_OPTION)\n"
        self.write(
            tmp_path,
            "" if late else owner,
            "add_library(double STATIC double.c)\nadd_library(group STATIC group.c)\n"
            "target_link_libraries(double PRIVATE group)\n"
            "target_link_libraries(group PRIVATE double owner)\n"
            "add_executable(img main.c)\ntarget_link_libraries(img PRIVATE group)\n"
            "add_executable(test test.c)\ntarget_link_libraries(test PRIVATE double)\n",
            called,
            owner if late else "",
            "export(TARGETS double group owner FILE parts.cmake)\n",
        )
        configure(tmp_path, tmp_path / "build")
        definitions = self.definitions(tmp_path / "build")
        for image in ("img", "test"):
            collected = tmp_path / "build" / "ddd" / image / f"{image}.ddd.json"
            assert "owner.ddd.json" in collected.read_text(encoding="utf-8"), image
            for published in ("/vendor", "VENDOR_PROFILE", "BY_OPTION"):
                assert published in definitions[image], image
        exported = (tmp_path / "build" / "parts.cmake").read_text(encoding="utf-8")
        assert re.findall(r"INTERFACE_DDD_\w+", exported) == ["INTERFACE_DDD_JSON"]

    @pytest.mark.parametrize("calls", [("img", "test"), ("test", "img")], ids=" then ".join)
    def test_a_circle_hides_no_object_that_is_compiled_under_a_late_usage(
        self, tmp_path: Path, calls: tuple[str, str]
    ) -> None:
        """What reaches an image through a component compiled against the headers of another comes
        through such a circle too, whichever image CMake asks first."""
        called = "".join(self.CALL.replace("img ", f"{x} NO_PROPAGATE_HEADERS ") for x in calls)
        self.write(
            tmp_path,
            self.STRANGER,
            "add_library(double STATIC double.c)\nadd_library(group STATIC group.c)\n"
            "target_link_libraries(double PRIVATE group)\n"
            "target_link_libraries(group PRIVATE double stranger)\n"
            "add_executable(img main.c)\ntarget_link_libraries(img PRIVATE group)\n"
            "add_executable(test test.c)\ntarget_link_libraries(test PRIVATE double)\n",
            called + self.BY_HAND + self.OWNER + self.LINKED,
        )
        configure(tmp_path, tmp_path / "build")
        definitions = self.definitions(tmp_path / "build")
        for image in ("img", "test"):
            assert "VENDOR_PROFILE" in definitions[image], image

    @pytest.mark.parametrize("deferred", [False, True], ids=["defined first", "in a deferred call"])
    @pytest.mark.parametrize("sides", [("group", "double"), ("double", "group")], ids=" and ".join)
    def test_a_circle_hides_none_from_an_image_given_a_project_either(
        self, tmp_path: Path, sides: tuple[str, str], deferred: bool
    ) -> None:
        """Nothing is collected for one, whose links are followed for this alone, once the calls
        that the project defers in its top directory are made. ``img``, against whose headers
        ``Stranger`` is compiled, links nothing of the circle."""
        circle = (
            "add_library(double STATIC double.c)\nadd_library(group STATIC group.c)\n"
            "target_link_libraries(double PRIVATE group)\n"
            "target_link_libraries(group PRIVATE double stranger)\n"
        )
        app = "add_subdirectory(app)\n"
        finish = f"function(finish)\n{circle}endfunction()\ncmake_language(DEFER CALL finish)\n"
        given = self.GIVEN.replace("given.", "../given.")
        self.write(
            tmp_path,
            app + finish if deferred else circle + app,
            app=self.STRANGER.replace("stranger.", "../stranger.")
            + self.IMAGE
            + self.KEPT
            + given.replace("stranger", sides[0])
            + given.replace("(test ", "(last ").replace("stranger", sides[1])
            + self.BY_HAND
            + self.OWNER
            + self.LINKED,
        )
        self.give(tmp_path)
        configure(tmp_path, tmp_path / "build")
        definitions = self.definitions(tmp_path / "build")
        for image in ("test", "last"):
            assert "VENDOR_PROFILE" in definitions[image], image

    @pytest.mark.parametrize("calls", [("img", "test"), ("test", "img")], ids=" then ".join)
    def test_a_circle_defined_in_a_later_directory_hides_nothing_either(
        self, tmp_path: Path, calls: tuple[str, str]
    ) -> None:
        """Its libraries are no targets yet when the directory of the calls is done, and a
        vocabulary behind them, which declares no component, may come as late."""
        called = "".join(self.CALL.replace("img ", f"{x} NO_PROPAGATE_HEADERS ") for x in calls)
        self.write(
            tmp_path,
            "add_subdirectory(app)\nadd_subdirectory(libs)\n",
            app=self.STRANGER.replace("stranger.", "../stranger.")
            + 'add_executable(img "${CMAKE_SOURCE_DIR}/main.c")\n'
            "target_link_libraries(img PRIVATE stranger group)\n"
            'add_executable(test "${CMAKE_SOURCE_DIR}/test.c")\n'
            "target_link_libraries(test PRIVATE stranger double)\n" + called,
            libs="add_library(double STATIC ../double.c)\nadd_library(group STATIC ../group.c)\n"
            "target_link_libraries(double PRIVATE group)\n"
            "target_link_libraries(group PRIVATE double words)\n"
            "add_library(words INTERFACE)\nddd_add_component(words JSON types.ddd.json)\n",
        )
        types = component("Owner", owns_the_type=True)["component"]["types"]
        (tmp_path / "libs" / "types.ddd.json").write_text(json.dumps({"types": types}), "utf-8")
        configure(tmp_path, tmp_path / "build")
        for image in ("img", "test"):
            collected = tmp_path / "build" / "app" / "ddd" / image / f"{image}.ddd.json"
            assert "types.ddd.json" in collected.read_text(encoding="utf-8"), image

    def test_the_links_are_followed_once_however_many_are_late(self, tmp_path: Path) -> None:
        """CMake follows every link of the image each time it is asked, for each target reading the
        headers: asked by each of 300 late components, a configure took 12 seconds and not 3. The
        module reads them too, ``stranger`` among them, for the headers to declare, for the refusal
        and to hand the headers: done for each of 300, ten minutes were not enough."""
        look = """function(look)
  get_property(carried TARGET img_ddd_headers PROPERTY INTERFACE_COMPILE_OPTIONS)
  message(STATUS "carried: ${carried}")
  get_property(links_read TARGET img PROPERTY DDD_LINKS_READ)
  message(STATUS "read: ${links_read}")
endfunction()
"""
        late = "".join(
            f"add_library({name} STATIC {name}.c)\n"
            f"ddd_add_component({name} JSON {name}.ddd.json)\n"
            f"target_link_libraries(img PRIVATE {name})\n"
            for name in ("owner", "double")
        )
        self.write(tmp_path, self.STRANGER + self.IMAGE + self.CALL, late, look + self.ONCE_DONE)
        said = configure(tmp_path, tmp_path / "build").stdout
        [carried] = re.findall(r"carried: (.*)", said)
        assert re.findall(r"<TARGET_PROPERTY:img,(\w+)>", carried) == [
            "DDD_LATE_USAGE_0",
            "DDD_HEADERS_USAGE",
        ]
        [read] = re.findall(r"read: (.*)", said)
        assert read.split(";").count("stranger") == 3

    def test_a_project_registering_everything_before_asks_for_nothing_more(
        self, tmp_path: Path
    ) -> None:
        """Asking CMake for the usage along the links costs a large project time at each configure,
        so a project that the call has served keeps the headers it had, to the word: each target
        once, ``Stranger``'s among them, which registers two descriptions, and ``Owner``'s, which
        registers another after the call. No component says what an image that came first would
        ask it, or what several would, and there is no library to hand it the headers."""
        look = """function(look)
  foreach(usage IN ITEMS INCLUDE_DIRECTORIES COMPILE_DEFINITIONS COMPILE_OPTIONS)
    get_property(carried TARGET img_ddd_headers PROPERTY INTERFACE_${usage})
    message(STATUS "carried: ${carried}")
  endforeach()
  get_property(says TARGET owner PROPERTY INTERFACE_DDD_LINKED_TARGETS)
  get_property(publishes TARGET owner PROPERTY INTERFACE_DDD_LATE_USAGE_0)
  get_property(opened TARGET owner PROPERTY INTERFACE_DDD_HEADERS_USAGE)
  get_property(asked TARGET img_ddd_globals PROPERTY TRANSITIVE_LINK_PROPERTIES)
  if(TARGET img_ddd_late_headers)
    set(made TRUE)
  endif()
  message(STATUS "said beside [${says}${publishes}${opened}${asked}${made}]")
endfunction()
"""
        twice = "ddd_add_component(stranger JSON shared.ddd.json)\n"
        before = [self.STRANGER, twice, self.OWNER, self.IMAGE, self.LINKED, self.CALL]
        again = twice.replace("stranger", "owner")
        self.write(tmp_path, *before, again, look + self.ONCE_DONE)
        said = configure(tmp_path, tmp_path / "build").stdout
        generated = (tmp_path / "build" / "ddd" / "img").as_posix()
        both = "$<TARGET_PROPERTY:stranger,INTERFACE_{0}>;$<TARGET_PROPERTY:owner,INTERFACE_{0}>"
        assert re.findall(r"carried: (.*)", said) == [
            generated + ";" + both.format("INCLUDE_DIRECTORIES"),
            both.format("COMPILE_DEFINITIONS"),
            both.format("COMPILE_OPTIONS"),
        ]
        assert "said beside []" in said

    @pytest.mark.parametrize(
        "pieces",
        [
            pytest.param((STRANGER, IMAGE, KEPT, GIVEN), id="given a project"),
            pytest.param((STRANGER, IMAGE, KEPT, OWNER, LINKED, ANOTHER), id="called afterwards"),
        ],
    )
    def test_an_image_that_nothing_is_late_for_asks_its_links_for_nothing(
        self, tmp_path: Path, pieces: tuple[str, ...]
    ) -> None:
        """``test`` is given a project, and nothing is registered late that the headers of ``img``
        could say anything of; or it is called once ``Owner``, which is late for ``img``, is there,
        and its own headers carry it from the call on."""
        look = """function(look)
  get_property(asked TARGET test_ddd_globals PROPERTY TRANSITIVE_LINK_PROPERTIES)
  message(STATUS "asked for [${asked}]")
endfunction()
"""
        self.write(tmp_path, *pieces, look + self.ONCE_DONE)
        self.give(tmp_path)
        assert "asked for []" in configure(tmp_path, tmp_path / "build").stdout


@pytest.mark.needs_cmake_3_30
class TestWhichDirectoriesAreSearchedLast:
    """The headers of an image list the include directories of packages after all others, as CMake
    has whatever links a package search them.

    They listed them in the order in which the components were registered. So where a vendor's
    package brings a default of a header and the project has a header of that name, each component
    that links the package found the project's, and the definition file whichever was listed first:
    a structure that a value of that header sizes had less storage than the components write, with
    nothing to show for it.

    It is all of them or none. Where one target takes such a directory for a plain one, or the
    module cannot tell, each stays where it was, and the configure says why.
    """

    HEAD = f"""cmake_minimum_required(VERSION 3.20)
project(Searched LANGUAGES C)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
set(CMAKE_BUILD_TYPE Debug)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
"""
    IMAGE = 'add_executable(img "${CMAKE_SOURCE_DIR}/main.c")\n'
    CALL = f"""ddd_generate(img TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}")
"""
    SAID = "the include directories of packages are not searched last"
    """What the configure says where it leaves them where they were."""

    @staticmethod
    def write(root: Path, *pieces: str, directories: dict[str, str] | None = None) -> Path:
        """The tree: its ``CMakeLists.txt`` made of the pieces, and one in each of the directories,
        beside every source, description and include directory that one of them names."""
        head = TestWhichDirectoriesAreSearchedLast.HEAD
        texts = {"": head + "".join(pieces), **(directories or {})}
        for name, text in texts.items():
            (root / name).mkdir(parents=True, exist_ok=True)
            (root / name / "CMakeLists.txt").write_text(text, encoding="utf-8")
        named = "".join(texts.values())
        for name in re.findall(r"(\w+)\.ddd\.json", named):
            described = json.dumps(component(name.title(), owns_the_type=False))
            (root / f"{name}.ddd.json").write_text(described, encoding="utf-8")
        for name in re.findall(r"(\w+)\.c\b", named):
            (root / f"{name}.c").write_text(f"int {name}_c;\n", encoding="utf-8")
        (root / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        # CMake refuses an imported target that publishes a directory which is not there.
        for name in re.findall(r"dirs/+(\w+)", named):
            (root / "dirs" / name).mkdir(parents=True, exist_ok=True)
        return root

    @staticmethod
    def told_apart(commands: dict[str, str]) -> dict[str, tuple[list[str], list[str]]]:
        """The plain directories of each command and the system ones, in their order and by their
        names."""
        found: dict[str, tuple[list[str], list[str]]] = {}
        flags = r"(?<!\S)(-isystem|[-/]external:I|[-/]I) ?(\S+)"
        for name, command in commands.items():
            found[name] = plain, system = [], []
            for flag, path in re.findall(flags, command):
                (plain if flag in ("-I", "/I") else system).append(PurePosixPath(path).name)
        return found

    @classmethod
    def searched(cls, build_dir: Path) -> dict[str, tuple[list[str], list[str]]]:
        """The same of each source, by its name."""
        return cls.told_apart(TestWhatIsRegisteredAfterTheCall.commands(build_dir))

    @classmethod
    def definitions(cls, build_dir: Path) -> dict[str, list[str]]:
        """The directories that the definitions of each image are compiled with, by the name of the
        image. None of them is a system one: nothing says so of any."""
        told_apart = cls.told_apart(TestWhatIsRegisteredAfterTheCall.definitions(build_dir))
        assert not any(system for _, system in told_apart.values())
        return {image: plain for image, (plain, _) in told_apart.items()}

    PACKAGES = """add_library(Vendor::package INTERFACE IMPORTED)
target_include_directories(Vendor::package INTERFACE dirs/package dirs/default)
add_library(system_off INTERFACE IMPORTED)
set_property(TARGET system_off PROPERTY SYSTEM OFF)
target_include_directories(system_off INTERFACE dirs/system_off)
add_library(no_system INTERFACE IMPORTED)
set_property(TARGET no_system PROPERTY IMPORTED_NO_SYSTEM ON)
target_include_directories(no_system INTERFACE dirs/no_system)
add_library(system_off_later INTERFACE IMPORTED)
target_include_directories(system_off_later INTERFACE dirs/system_off_later)
add_library(no_system_later INTERFACE IMPORTED)
target_include_directories(no_system_later INTERFACE dirs/no_system_later)
add_library(insistent INTERFACE IMPORTED)
target_include_directories(insistent SYSTEM INTERFACE dirs/insistent)
add_library(property INTERFACE)
target_include_directories(property INTERFACE dirs/property)
add_library(stated INTERFACE)
target_include_directories(stated INTERFACE dirs/beside dirs/stated dirs/stated_too)
target_include_directories(stated SYSTEM INTERFACE dirs/stated_too dirs/stated)
add_library(itself INTERFACE)
target_include_directories(itself INTERFACE dirs/itself)
set_property(TARGET itself PROPERTY INTERFACE_SYSTEM_INCLUDE_DIRECTORIES
             "$<TARGET_PROPERTY:itself,INTERFACE_INCLUDE_DIRECTORIES>")
add_library(searched INTERFACE IMPORTED)
set_property(TARGET searched PROPERTY INTERFACE_INCLUDE_DIRECTORIES
             "${CMAKE_C_IMPLICIT_INCLUDE_DIRECTORIES}")
add_library(whole INTERFACE IMPORTED)
target_include_directories(whole INTERFACE .)
add_library(private INTERFACE IMPORTED)
target_include_directories(private INTERFACE dirs/private)
add_library(objects OBJECT library.c)
add_library(released INTERFACE)
target_include_directories(released INTERFACE dirs/package)
add_subdirectory(vendored SYSTEM)
add_subdirectory(current SYSTEM)
add_subdirectory(shared)
add_subdirectory(outer)
"""
    """A target for each way there is to say what a directory is, each with one of its own. What is
    linked under an option that is off is not linked, and may take a package's for a plain one."""

    COMPONENTS = """set(CMAKE_LINK_LIBRARY_USING_ours_SUPPORTED TRUE)
set(CMAKE_LINK_LIBRARY_USING_ours "LINKER:--ours,<LIBRARY>")
set(CMAKE_LINK_GROUP_USING_ours_SUPPORTED TRUE)
set(CMAKE_LINK_GROUP_USING_ours "LINKER:--begin-ours" "LINKER:--end-ours")
add_library(owner STATIC owner.c)
target_include_directories(owner PUBLIC "$<BUILD_INTERFACE:${CMAKE_SOURCE_DIR}/dirs/owner>"
                                 PRIVATE ${CMAKE_C_IMPLICIT_INCLUDE_DIRECTORIES})
target_link_libraries(owner
  PUBLIC Vendor::package system_off no_system system_off_later no_system_later
         "$<BUILD_INTERFACE:insistent>" "$<BUILD_LOCAL_INTERFACE:property>"
         "$<COMPILE_ONLY:stated>" "$<TARGET_NAME:itself>" "$<TARGET_NAME_IF_EXISTS:searched>"
         "$<$<BOOL:${RELEASED}>:released>" "$<IF:$<CONFIG:Debug>,vendored,>" under_conditions
         "$<0:property>" listed "$<LINK_LIBRARY:ours,built>" "$<LINK_GROUP:ours,current>"
         Shared::shown outer whole
  PRIVATE private)
ddd_add_component(owner JSON owner.ddd.json)
add_library(stranger STATIC stranger.c)
target_include_directories(stranger PUBLIC dirs/stranger)
ddd_add_component(stranger JSON stranger.ddd.json)
add_library(header_only INTERFACE)
target_include_directories(header_only INTERFACE dirs/header_only)
set_property(TARGET header_only PROPERTY SYSTEM ON)
ddd_add_component(header_only JSON header_only.ddd.json)
"""
    """``stranger`` links nothing: what it searches beside its own is what the headers list."""

    FINISHED = """function(finish)
  set_property(TARGET property PROPERTY SYSTEM ON)
  set_property(TARGET system_off_later PROPERTY SYSTEM OFF)
  set_property(TARGET no_system_later PROPERTY IMPORTED_NO_SYSTEM ON)
endfunction()
cmake_language(DEFER CALL finish)
target_link_libraries(img PRIVATE inner owner stranger header_only "$<TARGET_OBJECTS:objects>"
                                  "$<TARGET_FILE:built>" "$<TARGET_LINKER_FILE:current>"
                                  "-Wl,-Map=$<TARGET_PROPERTY:img,NAME>.map")
add_library(reader STATIC reader.c)
target_link_libraries(reader PRIVATE inner owner stranger header_only)
add_executable(program main.c)
target_include_directories(program PRIVATE dirs/package)
add_library(port INTERFACE IMPORTED)
target_include_directories(port INTERFACE dirs/port)
add_library(port_of_ours INTERFACE)
target_include_directories(port_of_ours INTERFACE dirs/port)
target_link_libraries(img PRIVATE port port_of_ours)
"""
    """``reader`` is no component, and links them in the order in which they are registered: how it
    searches each directory is CMake's word. Nothing links ``program``, which takes that of a
    package for a plain one. And no component brings that of ``port``, which is either kind to the
    image."""

    DIRECTORIES: ClassVar[dict[str, str]] = {
        "vendored": """add_library(vendored INTERFACE)
target_include_directories(vendored INTERFACE "${CMAKE_SOURCE_DIR}/dirs/vendored_$<CONFIG>")
add_library(under_conditions INTERFACE)
foreach(condition IN ITEMS BOOL:1 AND:1,1 OR:0,1 NOT:$<CONFIG:Release> STREQUAL:a,a EQUAL:1,1
                           IN_LIST:a,a VERSION_LESS:1,2 PLATFORM_ID:${CMAKE_SYSTEM_NAME}
                           TARGET_EXISTS:vendored COMPILE_LANGUAGE:C CONFIG:Debug
                           PATH_EQUAL:a,a TARGET_POLICY:CMP0065
                           C_COMPILER_ID:${CMAKE_C_COMPILER_ID})
  target_include_directories(under_conditions INTERFACE
                             "$<$<${condition}>:${CMAKE_SOURCE_DIR}/dirs/under_conditions>")
endforeach()
add_library(listed INTERFACE)
target_include_directories(listed INTERFACE
  "$<BUILD_INTERFACE:${CMAKE_SOURCE_DIR}/dirs/listed$<SEMICOLON>${CMAKE_SOURCE_DIR}/dirs/listed_too>"
  "$<INSTALL_INTERFACE:$<INSTALL_PREFIX>/include>" "$<0:${CMAKE_SOURCE_DIR}/dirs/package>")
# A library of the vendor's that is compiled here, its own directory a plain one to it.
add_library(built STATIC "${CMAKE_SOURCE_DIR}/library.c")
target_include_directories(built PUBLIC "${CMAKE_SOURCE_DIR}/dirs/built")
set_property(TARGET built PROPERTY NO_SYSTEM_FROM_IMPORTED ON)
""",
        # Publishes its own directory, which its properties do not show.
        "current": """set(CMAKE_INCLUDE_CURRENT_DIR_IN_INTERFACE ON)
add_library(current STATIC "${CMAKE_SOURCE_DIR}/library.c")
""",
        # Calls nothing of the module, and imports for all.
        "shared": """add_library(Shared::shown INTERFACE IMPORTED GLOBAL)
target_include_directories(Shared::shown INTERFACE "${CMAKE_SOURCE_DIR}/dirs/shown")
""",
        # Imports three before the directory of a component is added, and says of two after it that
        # they are no system ones, when it imports a fourth.
        "outer": """add_library(before INTERFACE IMPORTED)
target_include_directories(before INTERFACE "${CMAKE_SOURCE_DIR}/dirs/before")
add_library(outer_off INTERFACE IMPORTED)
target_include_directories(outer_off INTERFACE "${CMAKE_SOURCE_DIR}/dirs/outer_off")
add_library(outer_none INTERFACE IMPORTED)
target_include_directories(outer_none INTERFACE "${CMAKE_SOURCE_DIR}/dirs/outer_none")
add_subdirectory(inner)
set_property(TARGET outer_off PROPERTY SYSTEM OFF)
set_property(TARGET outer_none PROPERTY IMPORTED_NO_SYSTEM ON)
add_library(after INTERFACE IMPORTED)
target_include_directories(after INTERFACE "${CMAKE_SOURCE_DIR}/dirs/after")
add_library(outer INTERFACE)
target_link_libraries(outer INTERFACE after)
""",
        # Its package has the name of the one that the directory above imports after it, and is
        # described in a call that this directory defers.
        "outer/inner": """add_library(after INTERFACE IMPORTED)
add_library(inner STATIC "${CMAKE_SOURCE_DIR}/inner.c")
target_link_libraries(inner PUBLIC before after outer_off outer_none)
ddd_add_component(inner JSON "${CMAKE_SOURCE_DIR}/inner.ddd.json")
cmake_language(DEFER CALL target_include_directories
               after INTERFACE "${CMAKE_SOURCE_DIR}/dirs/own_package")
""",
    }
    PLAIN = (
        *("outer_off", "outer_none", "owner", "system_off", "no_system", "system_off_later"),
        *("no_system_later", "beside", "stranger"),
    )
    LAST = (
        *("before", "own_package", "package", "default", "insistent", "property", "stated"),
        *("stated_too", "itself", "vendored_Debug", "under_conditions", "listed", "listed_too"),
        *("built", "current", "current", "shown", "after", "whole", "header_only"),
    )
    """Each in the order in which the components bring it. ``current`` publishes two: the directory
    it is built in and the one it is described in."""

    @pytest.fixture(scope="class", params=["registered before the call", "registered after it"])
    @staticmethod
    def one_of_each(
        request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
    ) -> tuple[dict[str, tuple[list[str], list[str]]], str]:
        """How each source of the tree with a directory of every kind searches them, and what the
        configure says, once for each order of the two. A comma, which divides what CMake is asked
        in an expression, is in the path of each."""
        case = TestWhichDirectoriesAreSearchedLast
        call, targets = case.IMAGE + case.CALL, case.PACKAGES + case.COMPONENTS
        late = request.param == "registered after it"
        source = case.write(
            tmp_path_factory.mktemp("one,of,each") / "whole",
            *([call, targets] if late else [targets, call]),
            case.FINISHED,
            directories=case.DIRECTORIES,
        )
        run = configure(source, source / "build")
        return case.searched(source / "build"), run.stdout + run.stderr

    def test_what_links_the_components_searches_the_directories_of_packages_last(
        self, one_of_each: tuple[dict[str, tuple[list[str], list[str]]], str]
    ) -> None:
        """As CMake has it: the measure of all that follows."""
        plain, system = one_of_each[0]["reader.c"]
        assert [name for name in plain if name != "img"] == [*self.PLAIN]
        assert system == [*self.LAST]

    def test_what_is_generated_searches_them_in_the_same_order(
        self, one_of_each: tuple[dict[str, tuple[list[str], list[str]]], str]
    ) -> None:
        assert one_of_each[0]["ddd_globals.c"] == (["img", *self.PLAIN, *self.LAST], [])

    def test_so_does_a_component_that_links_no_package(
        self, one_of_each: tuple[dict[str, tuple[list[str], list[str]]], str]
    ) -> None:
        """After its own."""
        searched = ["stranger", "img", *self.PLAIN[:-1], *self.LAST]
        assert one_of_each[0]["stranger.c"] == (searched, [])

    def test_a_component_that_links_some_is_told_of_none_but_them(
        self, one_of_each: tuple[dict[str, tuple[list[str], list[str]]], str]
    ) -> None:
        """Those of its own packages would be found after those of others, were it told that these
        are system directories too."""
        plain, system = one_of_each[0]["inner.c"]
        assert system == ["before", "own_package"]
        others = [name for name in self.LAST if name not in system]
        assert plain == ["outer_off", "outer_none", "img", *self.PLAIN[2:], *others]

    def test_nothing_is_said_of_it(
        self, one_of_each: tuple[dict[str, tuple[list[str], list[str]]], str]
    ) -> None:
        assert self.SAID not in one_of_each[1] and "Ddd.cmake" not in one_of_each[1]

    HAL = """add_library(hal INTERFACE IMPORTED)
target_include_directories(hal INTERFACE "${CMAKE_SOURCE_DIR}/dirs/vendor")
"""
    OWNER = """add_library(owner STATIC "${CMAKE_SOURCE_DIR}/owner.c")
ddd_add_component(owner JSON "${CMAKE_SOURCE_DIR}/owner.ddd.json")
"""
    STRANGER = """add_library(stranger STATIC "${CMAKE_SOURCE_DIR}/stranger.c")
target_include_directories(stranger PUBLIC "${CMAKE_SOURCE_DIR}/dirs/project")
ddd_add_component(stranger JSON "${CMAKE_SOURCE_DIR}/stranger.ddd.json")
"""
    LINKED = "target_link_libraries(img PRIVATE owner stranger)\n"
    CALLED = IMAGE + LINKED + CALL
    FIRST = HAL + OWNER + "target_link_libraries(owner PUBLIC hal)\n"
    PAIR = FIRST + STRANGER
    """A component that links a package, and one of the project's own directory after it."""

    WAS = ("img", "vendor", "project")
    NOW = ("img", "project", "vendor")

    @pytest.fixture(scope="class")
    @staticmethod
    def tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
        """One directory for the small projects, each written over the one before it: what the
        first configure finds out about the compiler, the others do not ask again."""
        return tmp_path_factory.mktemp("tree")

    def configured(
        self, tree: Path, *pieces: str, directories: dict[str, str] | None = None
    ) -> tuple[dict[str, list[str]], list[str]]:
        """How the definitions of each image search the directories, and the reasons that the
        configure gives for leaving each where it was. It warns of nothing in the module, nor does
        CMake of a variable that the module reads and nothing has set."""
        self.write(tree, *pieces, directories=directories)
        run = configure(tree, tree / "build", "--warn-uninitialized", "--check-system-vars")
        assert "Ddd.cmake" not in run.stderr
        _, found, reasons = run.stdout.partition(self.SAID)
        listed = re.findall(r"^ {5}(.*)", reasons.split("\n--")[0], re.MULTILINE)
        assert bool(listed) == bool(found)
        # A directory by its name alone: its path may be spelled in more than one way.
        named = [re.sub(r'"[^"]*/(\w+)"', r'"\1"', text) for text in listed]
        return self.definitions(tree / "build"), named

    def test_they_are_searched_last_whichever_component_is_registered_first(
        self, tree: Path
    ) -> None:
        assert self.configured(tree, self.PAIR, self.CALLED) == ({"img": [*self.NOW]}, [])

    def test_the_project_s_header_is_found_before_a_vendor_s_default(self, tmp_path: Path) -> None:
        """The build passes only if every source finds the project's: the default stops the
        compiler. ``Stranger``, which is registered first, has the package listed before the
        directory of ``Owner``."""
        self.write(
            tmp_path,
            """add_library(vendor INTERFACE IMPORTED)
target_include_directories(vendor INTERFACE vendor/include vendor/default)
foreach(name IN ITEMS stranger owner)
  add_library(${name} STATIC ${name}.c)
  target_link_libraries(${name} PUBLIC vendor)
  ddd_add_component(${name} JSON ${name}.ddd.json)
endforeach()
target_include_directories(owner PUBLIC config)
""",
            self.IMAGE + "target_link_libraries(img PRIVATE stranger owner)\n" + self.CALL,
        )
        for name in ("Owner", "Stranger"):
            described = json.dumps(component(name, owns_the_type=name == "Owner"))
            (tmp_path / f"{name.lower()}.ddd.json").write_text(described, encoding="utf-8")
            (tmp_path / f"{name.lower()}.c").write_text(f'#include "{name}.h"\n', encoding="utf-8")
        for path, text in {
            "vendor/include/vendor_types.h": '#include "vendor_config.h"\n'
            "typedef struct { unsigned char slots[VENDOR_SLOTS]; } VendorState_t;\n",
            "vendor/default/vendor_config.h": '#error "the default of the vendor"\n',
            "config/vendor_config.h": "#define VENDOR_SLOTS 64\n",
        }.items():
            (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / path).write_text(text, encoding="utf-8")
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")

    def test_a_directory_that_the_build_creates_is_read_as_the_others_are(self, tree: Path) -> None:
        """CMake warns where it is asked to follow the links of a path that leads nowhere yet."""
        made = 'target_include_directories({} "${{CMAKE_BINARY_DIR}}/{}")\n'
        publishing = self.PAIR + made.format("stranger PUBLIC", "made")
        assert self.configured(tree, publishing, self.CALLED) == (
            {"img": ["img", "project", "made", "vendor"]},
            [],
        )
        searched, reasons = self.configured(
            tree,
            publishing + self.HEADERS + made.format("library SYSTEM INTERFACE", "more/../made/"),
            "target_link_libraries(owner PRIVATE library)\n",
            self.CALLED,
        )
        assert searched == {"img": ["img", "vendor", "project", "made"]}
        assert reasons == [
            '"made" is a system include directory by "library", and "stranger" has it among its own'
        ]

    def test_a_component_finds_what_the_definitions_find_of_two_packages(self, tree: Path) -> None:
        """Both of which may have a header of one name. ``settings`` links the second alone, which
        is a system directory to it, and the first is none: told that it is one, the component
        would find that of the second, and the definition file that of the first."""
        searched, _ = self.configured(
            tree,
            self.PAIR + "add_library(sdk INTERFACE IMPORTED)\n"
            "target_include_directories(sdk INTERFACE dirs/sdk)\n"
            "target_link_libraries(owner PUBLIC sdk)\n"
            "add_library(settings STATIC settings.c)\n"
            "target_link_libraries(settings PRIVATE sdk)\n"
            "ddd_add_component(settings JSON settings.ddd.json)\n",
            self.CALLED,
        )
        assert searched == {"img": ["img", "project", "vendor", "sdk"]}
        assert self.searched(tree / "build")["settings.c"] == (
            ["img", "project", "vendor"],
            ["sdk"],
        )

    SHARED = """add_library(shared INTERFACE)
target_include_directories(shared INTERFACE "${CMAKE_SOURCE_DIR}/dirs/shared")
ddd_add_component(shared JSON "${CMAKE_SOURCE_DIR}/shared.ddd.json")
"""
    """A component of headers alone. It hands the generated ones on to whatever links it."""

    @pytest.mark.parametrize(
        ("linked", "later"),
        [
            pytest.param("target_link_libraries(first PUBLIC shared sdk)\n", "", id="beside it"),
            pytest.param(
                "target_link_libraries(first PUBLIC shared)\n",
                "target_link_libraries(shared INTERFACE sdk)\n",
                id="by it, after the call",
            ),
        ],
    )
    def test_no_two_packages_change_places(self, tree: Path, linked: str, later: str) -> None:
        """Nor for a target that has them in another order than the definitions. The image reaches
        the generated headers by the component ``shared``, which hands them on, and so what they
        carry before the package that is linked after ``shared``. The definitions find that package
        first, for ``first`` is registered before ``owner``."""
        searched, reasons = self.configured(
            tree,
            self.HAL + self.HAL.replace("(hal", "(sdk").replace("vendor", "sdk"),
            self.SHARED + "add_library(first STATIC first.c)\n" + linked,
            "ddd_add_component(first JSON first.ddd.json)\n",
            self.OWNER + "target_link_libraries(owner PUBLIC hal)\n" + self.STRANGER,
            self.CALLED.replace("PRIVATE owner", "PRIVATE first owner") + later,
        )
        assert searched == {"img": ["img", "shared", "project", "sdk", "vendor"]}
        assert self.searched(tree / "build")["main.c"] == (
            ["shared", "img", "project"],
            ["vendor", "sdk"],
        )
        assert reasons == []

    @pytest.mark.parametrize(
        ("linked", "later"),
        [
            pytest.param("base library", "", id="after another that does"),
            pytest.param("", "target_link_libraries(shared INTERFACE library)\n", id="later on"),
        ],
    )
    def test_they_come_after_what_a_component_links_that_hands_the_headers_on(
        self, tree: Path, linked: str, later: str
    ) -> None:
        """What ``shared`` links comes after the generated headers for whatever finds these by it.
        So ``stranger`` searched the package that they bring it before the library."""
        searched, reasons = self.configured(
            tree,
            self.PUBLISHES.format("dirs/library") + self.FIRST,
            self.SHARED.replace("shared", "base") + self.SHARED,
            f"target_link_libraries(shared INTERFACE {linked})\n",
            self.STRANGER + "target_link_libraries(stranger PRIVATE shared)\n",
            self.CALLED + later,
        )
        assert searched == {"img": ["img", "base", "shared", "library", "project", "vendor"]}
        plain, system = self.searched(tree / "build")["stranger.c"]
        assert plain.index("img") < plain.index("library") < plain.index("vendor")
        assert (system, reasons) == ([], [])

    LIBRARY = "add_library(library STATIC library.c)\n"
    HEADERS = "add_library(library INTERFACE)\n"
    PUBLISHES = HEADERS + "target_include_directories(library INTERFACE {})\n"
    SEARCHES = LIBRARY + "target_include_directories(library PRIVATE {})\n"
    PROGRAM = """add_executable({0} "${{CMAKE_SOURCE_DIR}}/main.c")
target_include_directories({0} PRIVATE "${{CMAKE_SOURCE_DIR}}/dirs/vendor")
target_link_libraries({0} PRIVATE {1})
"""
    HERE = "add_subdirectory(dirs/vendor)\n"
    IN_IT = 'add_library(library STATIC "${CMAKE_SOURCE_DIR}/library.c")\n'
    THERE = "${CMAKE_SOURCE_DIR}/dirs/vendor"
    BY_LIBRARY = (
        '"vendor" is a system include directory by "hal", and "library" has it among its own'
    )

    @pytest.mark.parametrize(
        ("piece", "within"),
        [
            pytest.param(PUBLISHES.format("dirs/vendor"), "", id="for those that link it"),
            pytest.param(SEARCHES.format("dirs/vendor"), "", id="for its own sources"),
            pytest.param(
                HERE, "set(CMAKE_INCLUDE_CURRENT_DIR ON)\n" + IN_IT, id="being described there"
            ),
            pytest.param(
                HERE,
                "set(CMAKE_INCLUDE_CURRENT_DIR_IN_INTERFACE ON)\n" + IN_IT,
                id="being described there, for those that link it",
            ),
            pytest.param(
                'add_subdirectory(built "${CMAKE_SOURCE_DIR}/dirs/vendor")\n',
                "set(CMAKE_INCLUDE_CURRENT_DIR ON)\n" + IN_IT,
                id="being built there",
            ),
            pytest.param(
                "add_library(library INTERFACE IMPORTED)\n"
                "target_include_directories(library INTERFACE dirs/vendor)\n"
                "cmake_language(DEFER CALL set_property TARGET library PROPERTY SYSTEM OFF)\n",
                "",
                id="being a package that is told so",
            ),
            pytest.param(
                PUBLISHES.format("dirs/vendor")
                + "set_property(TARGET library PROPERTY SYSTEM T)\n",
                "",
                id="being told so in a word that is none to CMake",
            ),
            # The same directory by another name. Some disks take two that differ by case for one.
            pytest.param(PUBLISHES.format("dirs/vendor/"), "", id="with a slash"),
            pytest.param(PUBLISHES.format("dirs//vendor"), "", id="with two slashes"),
            pytest.param(PUBLISHES.format("dirs/project/../vendor"), "", id="from another"),
            # From where the link leads, but on Windows, which drops the two names unread.
            pytest.param(
                PUBLISHES.format(("dirs/project" if os.name == "nt" else "aside") + "/../vendor"),
                "",
                id="from where a link leads",
            ),
            pytest.param(PUBLISHES.format("dirs/VENDOR"), "", id="in another case"),
            pytest.param(PUBLISHES.format(f'"$<$<NOT:0>:{THERE}>"'), "", id="under a condition"),
            pytest.param(PUBLISHES.format(f'"$<IF:0,,{THERE}>"'), "", id="under another"),
            pytest.param(
                PUBLISHES.format(f'"$<BUILD_INTERFACE:{THERE}2;{THERE}>"'), "", id="among others"
            ),
        ],
    )
    def test_each_stays_where_it_was_where_a_library_takes_one_for_a_plain_one(
        self, tree: Path, piece: str, within: str
    ) -> None:
        """One that a component links, for itself."""
        (tree / "dirs" / "project").mkdir(parents=True, exist_ok=True)
        for link, target in {"link": "dirs", "aside": "dirs/project"}.items():
            if not (tree / link).exists():
                directory_link(tree / link, tree / target)
        searched, reasons = self.configured(
            tree,
            self.PAIR + piece + "target_link_libraries(owner PRIVATE library)\n",
            self.CALLED,
            directories={"dirs/vendor": within, "built": within},
        )
        assert searched == {"img": [*self.WAS]}
        assert {reason.lower() for reason in reasons} == {self.BY_LIBRARY}

    def named(self, tree: Path, vendor: str) -> tuple[dict[str, list[str]], list[str]]:
        """What becomes of the order where the library names the directory in its own way."""
        links = "target_link_libraries(owner PRIVATE library)\n"
        return self.configured(tree, self.PAIR + self.PUBLISHES.format(vendor) + links, self.CALLED)

    def test_so_does_it_by_a_link_where_cmake_follows_one(self, tree: Path) -> None:
        """Which it does on Windows from 4.0 on. Before, what a link leads to is a directory of its
        own to cmake, as the build page says."""
        if not (tree / "link").exists():
            directory_link(tree / "link", tree / "dirs")
        found = self.named(tree, "link/vendor")
        if os.name == "nt" and release() < (4, 0):
            assert found == ({"img": [*self.NOW]}, [])
        else:
            assert found == ({"img": [*self.WAS]}, [self.BY_LIBRARY])

    def test_a_drive_that_stands_for_a_directory_is_another_one(self, tree: Path) -> None:
        """To cmake, whatever its release, as the build page says. What stands for a drive where
        there are none is a link, which is followed."""
        with directory_drive(tree / "dirs") as drive:
            found = self.named(tree, (drive / "vendor").as_posix())
        if os.name == "nt":
            assert found == ({"img": [*self.NOW]}, [])
        else:
            assert found == ({"img": [*self.WAS]}, [self.BY_LIBRARY])

    def test_what_a_condition_leaves_out_does_not_count(self, tree: Path) -> None:
        """Where that is known while CMake configures: an option of the project that is off, or a
        system and a compiler that this build is not for. An optional package is linked so, which
        the build may not have at all."""
        conditions = (
            *("BOOL:", "BOOL:0", "BOOL:no", "BOOL:Off", "BOOL:zlib-NOTFOUND", "NOT:$<BOOL:ON>"),
            *("BOOL:Ignore", "AND:1,$<BOOL:N>", "AND:$<CONFIG:Debug>,0", "OR:0,$<BOOL:FALSE>"),
            *("NOT:$<NOT:0>", "NOT:$<AND:1,$<BOOL:Y>>", "NOT:$<OR:$<CONFIG:Debug>,1>"),
            *("PLATFORM_ID:Elsewhere", "C_COMPILER_ID:None", "CXX_COMPILER_ID:None"),
            *("PLATFORM_ID:", "NOT:$<PLATFORM_ID:Elsewhere,${CMAKE_SYSTEM_NAME}>"),
            "BOOL:$<NOT:1>",
        )
        places = [f'"$<$<{condition}>:{self.THERE}>"' for condition in conditions]
        links = [
            *(f'"$<$<{condition}>:Absent::one>"' for condition in conditions),
            *('"$<0:$<1:$<1:Absent::one>>>"', '"$<$<BOOL:OFF>:$<TARGET_PROPERTY:none,NAME>>"'),
            *('"$<IF:0,Absent::one,hal>"', '"$<IF:1,hal,Absent::one>"'),
        ]
        searched, reasons = self.configured(
            tree,
            "set(CMAKE_CXX_COMPILER_ID Another)\n" + self.HAL + "add_subdirectory(parts)\n",
            self.STRANGER,
            self.CALLED,
            directories={
                "parts": self.OWNER
                + "target_link_libraries(owner PUBLIC hal library)\n"
                + self.PUBLISHES.format(" ".join(places))
                + f"target_link_libraries(library INTERFACE {' '.join(links)})\n"
            },
        )
        assert searched == {"img": [*self.NOW]}
        assert reasons == []

    def test_what_another_condition_leaves_out_may_count(self, tree: Path) -> None:
        """One that is met does, and one of which nothing is known by then: which language a source
        is of, the compiler of one that the top directory does not enable, a property, or the build
        type, which each directory may set for itself and an imported target may map to another."""
        conditions = (
            *("BOOL:notfound", "BOOL:${CMAKE_SOURCE_DIR}", "NOT:$<BOOL:OFF>", "AND:1,$<BOOL:Y>"),
            *("OR:0,$<BOOL:1>", "OR:$<COMPILE_LANGUAGE:CXX>,1", "OR:0,$<COMPILE_LANGUAGE:CXX>"),
            *("PLATFORM_ID:Elsewhere,${CMAKE_SYSTEM_NAME}", "NOT:$<COMPILE_LANGUAGE:C>"),
            *("C_COMPILER_ID:${CMAKE_C_COMPILER_ID},None", "CXX_COMPILER_ID:None"),
            *("COMPILE_LANG_AND_ID:CXX,None", "BOOL:$<TARGET_PROPERTY:hal,TYPE>"),
            *("CONFIG:Release", "NOT:$<CONFIG:Debug>", "PATH_EQUAL:one,another"),
            *("COMPILE_FEATURES:c_std_99", "STREQUAL:$<TARGET_PROPERTY:hal,TYPE>,none"),
            "AND:1,$<BOOL:$<TARGET_PROPERTY:hal,TYPE>>",
        )
        texts = [
            *(f"$<$<{condition}>:%s>" for condition in conditions),
            "$<IF:$<COMPILE_LANGUAGE:C>,%s,${CMAKE_SOURCE_DIR}/dirs/library>",
            "$<IF:$<COMPILE_LANGUAGE:C>,${CMAKE_SOURCE_DIR}/dirs/library,%s>",
            "$<IF:$<BOOL:$<TARGET_PROPERTY:hal,TYPE>>,${CMAKE_SOURCE_DIR}/dirs/library,%s>",
        ]
        pieces = [self.PAIR]
        for place, text in enumerate(texts):
            directory = f"${{CMAKE_SOURCE_DIR}}/dirs/at_{place}"
            library = self.PUBLISHES.replace("(library", f"(library_{place}")
            pieces += [
                library.format(f'"{text % directory}"'),
                f'target_include_directories(hal INTERFACE "{directory}")\n',
                f"target_link_libraries(owner PRIVATE library_{place})\n",
            ]
        self.write(tree, *pieces, self.CALLED)
        said = configure(tree, tree / "build").stdout
        assert f"{self.SAID}. {len(texts)} reason(s)" in said and "cannot be read" not in said

    @pytest.mark.parametrize(
        ("mapped", "own"),
        [
            pytest.param("set(CMAKE_MAP_IMPORTED_CONFIG_DEBUG Release)\n", "", id="is used so"),
            pytest.param("", "set(CMAKE_BUILD_TYPE Release)\n", id="is built so in its directory"),
        ],
    )
    def test_a_package_for_a_release_alone_counts_where_the_image(
        self, tree: Path, mapped: str, own: str
    ) -> None:
        """In a build for debugging, that is. Packages of a release have their directories under
        such a condition, and an image is linked against them all the same."""
        released = self.HAL.replace(self.THERE, f"$<$<CONFIG:Release>:{self.THERE}>")
        parts = self.PAIR.removeprefix(self.HAL) + self.CALLED
        assert self.configured(
            tree,
            mapped + released + "add_subdirectory(parts)\n",
            directories={"parts": own + parts},
        ) == ({"img": [*self.NOW]}, [])

    @pytest.mark.parametrize(
        "linked",
        [
            pytest.param('"-T$<TARGET_PROPERTY:img,SOURCE_DIR>/img.ld" library', id="before it"),
            pytest.param(
                '"-Wl$<COMMA>-rpath$<COMMA>$ORIGIN/$<TARGET_PROPERTY:img,NAME>" library',
                id="with a dollar that begins none",
            ),
            pytest.param(
                '"$<$<C_COMPILER_ID:${CMAKE_C_COMPILER_ID}>:'
                '-Wl,--start-group;hal;library;-Wl,--end-group>"',
                id="around it, under a condition",
            ),
            pytest.param(
                '"$<$<BOOL:ON>:library;-Wl,-Map=$<LOWER_CASE:$<TARGET_PROPERTY:img,NAME>>.map>"',
                id="after it, under a condition",
            ),
            pytest.param(
                '"$<$<BOOL:ON>:-Wl,-Map=$<TARGET_PROPERTY:img,NAME>.map;library>"',
                id="first under a condition",
            ),
            pytest.param(
                '"-Tdebugged_$<BOOL:$<NOT:$<CONFIG:Debug>>>.ld" library',
                id="before it, with a condition of a condition",
            ),
            pytest.param(
                '"$<LINK_GROUP:ours,${CMAKE_SOURCE_DIR}/apart/libmore.a,library>"',
                id="but the path of an archive",
            ),
        ],
    )
    def test_an_option_of_the_linker_is_no_hindrance(self, tree: Path, linked: str) -> None:
        """A library beside it counts as any other does."""
        assert self.configured(
            tree,
            "set(CMAKE_LINK_GROUP_USING_ours_SUPPORTED TRUE)\n"
            'set(CMAKE_LINK_GROUP_USING_ours "LINKER:--begin-ours" "LINKER:--end-ours")\n',
            self.PAIR + self.PUBLISHES.format("dirs/vendor"),
            self.CALLED + f"target_link_libraries(owner PRIVATE {linked})\n",
        ) == ({"img": [*self.WAS]}, [self.BY_LIBRARY])

    @pytest.mark.parametrize(
        "condition",
        [
            "LINK_LANGUAGE:C",
            "LINK_LANG_AND_ID:C,${CMAKE_C_COMPILER_ID}",
            "COMPILE_FEATURES:c_std_99",
            "TARGET_POLICY:CMP0065",
            "PATH_EQUAL:a,a",
        ],
    )
    def test_a_link_counts_under_a_condition(self, tree: Path, condition: str) -> None:
        """Whichever it is of all that CMake has: what stands in the place of one is one."""
        assert self.configured(
            tree,
            self.PAIR + self.PUBLISHES.format("dirs/vendor"),
            self.CALLED + f'target_link_libraries(owner PRIVATE "$<$<{condition}>:library>")\n',
        ) == ({"img": [*self.WAS]}, [self.BY_LIBRARY])

    ASKED = '"$<TARGET_NAME_IF_EXISTS:Absent::one>" "$<$<TARGET_EXISTS:Absent::one>:Absent::one>"'

    @pytest.mark.parametrize(
        ("directory", "reasons"),
        [
            pytest.param("", [], id="the top directory"),
            pytest.param(
                "parts",
                [
                    '"owner" names "Absent::one" in its links, and the top directory does not know '
                    "it (import it GLOBAL)"
                ],
                id="another directory",
            ),
        ],
    )
    def test_a_package_that_may_exist_does_not_where_its_directory_does_not_know_it(
        self, tree: Path, directory: str, reasons: list[str]
    ) -> None:
        """Which can be told of the one that is read when the order is settled. Of another, only
        that nothing of the name is known in this one."""
        texts = {"": "", "parts": ""}
        texts[directory] = self.OWNER + f"target_link_libraries(owner PUBLIC hal {self.ASKED})\n"
        assert self.configured(
            tree,
            self.HAL + texts[""] + "add_subdirectory(parts)\n" + self.STRANGER + self.CALLED,
            directories={"parts": texts["parts"]},
        ) == ({"img": [*(self.WAS if reasons else self.NOW)]}, reasons)

    UNREAD = "{} states its include directories or its links in a way that cannot be read here"

    @pytest.mark.parametrize(
        "piece",
        [
            pytest.param(
                SEARCHES.format('"$<TARGET_PROPERTY:hal,INTERFACE_INCLUDE_DIRECTORIES>"'),
                id="those of the package by its name",
            ),
            pytest.param(PUBLISHES.format(f'"{THERE}$<1:/>"'), id="one put together"),
            pytest.param(
                PUBLISHES.format('"${CMAKE_SOURCE_DIR}/dirs/more>"'),
                id="one of a name that would end an expression",
            ),
            pytest.param(
                PUBLISHES.format(
                    '"$<$<BOOL:$<TARGET_PROPERTY:FLAG>>:${CMAKE_SOURCE_DIR}/dirs/library>"'
                ),
                id="one for some of those that link it",
            ),
            pytest.param(
                HEADERS + "set_property(TARGET library PROPERTY LINKED hal)\n"
                'target_link_libraries(library INTERFACE "$<TARGET_PROPERTY:library,LINKED>")\n',
                id="a link that its text does not name",
            ),
            pytest.param(
                HEADERS + "target_link_libraries(library INTERFACE\n"
                '                      "$<$<BOOL:$<TARGET_PROPERTY:FLAG>>:hal>")\n',
                id="a link for some of those that link it",
            ),
            pytest.param(
                PUBLISHES.format("dirs/library") + "add_library(behind INTERFACE)\n"
                "target_link_libraries(library INTERFACE behind)\n"
                "set_property(TARGET library PROPERTY INTERFACE_SYSTEM_INCLUDE_DIRECTORIES\n"
                '             "$<TARGET_PROPERTY:library,INTERFACE_INCLUDE_DIRECTORIES>")\n',
                id="as system ones all that it brings",
            ),
            pytest.param(
                HEADERS + f'target_include_directories(library SYSTEM INTERFACE "{THERE}$<1:/>")\n',
                id="one put together that it states with SYSTEM",
            ),
        ],
    )
    def test_each_stays_where_it_was_where_a_library_cannot_be_read(
        self, tree: Path, piece: str
    ) -> None:
        searched, reasons = self.configured(
            tree,
            self.PAIR + piece + "target_link_libraries(owner PRIVATE library)\n",
            self.CALLED,
        )
        assert searched == {"img": [*self.WAS]}
        assert reasons == [self.UNREAD.format('"library"')]

    def test_what_cannot_be_read_of_two_targets_is_not_taken_for_one_directory(
        self, tree: Path
    ) -> None:
        """Of a library and of a package, say. No reason names a directory that none states."""
        searched, reasons = self.configured(
            tree,
            self.PAIR.replace(self.THERE, f"{self.THERE}$<1:/>"),
            self.SEARCHES.format('"$<TARGET_PROPERTY:hal,INTERFACE_INCLUDE_DIRECTORIES>"'),
            "target_link_libraries(owner PRIVATE library)\n",
            self.CALLED,
        )
        assert searched == {"img": [*self.WAS]}
        assert reasons == [self.UNREAD.format('"hal"'), self.UNREAD.format('"library"')]

    @pytest.mark.parametrize(
        ("piece", "directories"),
        [
            pytest.param(
                LIBRARY + "target_include_directories(library SYSTEM PUBLIC dirs/vendor)\n",
                {},
                id="that states it with SYSTEM",
            ),
            pytest.param(
                HEADERS + "target_include_directories(library INTERFACE dirs/vendor)\n"
                "set_property(TARGET library PROPERTY SYSTEM ON)\n"
                "set_property(TARGET library PROPERTY IMPORTED_NO_SYSTEM ON)\n",
                {},
                id="that is no system one if it were imported",
            ),
            pytest.param(
                HAL.replace("(hal", "(library")
                + "set_property(TARGET library PROPERTY IMPORTED_NO_SYSTEM T)\n",
                {},
                id="that is imported, and no system one in a word that is none to CMake",
            ),
            pytest.param(
                HEADERS + "set_property(TARGET library PROPERTY NO_SYSTEM_FROM_IMPORTED ON)\n",
                {},
                id="that takes no package for one and compiles nothing",
            ),
            pytest.param(
                PUBLISHES.format(f'"$<BUILD_INTERFACE:{THERE},too>"'),
                {},
                id="whose directory has the name of one before a comma",
            ),
            pytest.param(
                PUBLISHES.format("dirs/vendor").replace("(library", "(apart")
                + HEADERS
                + 'target_link_libraries(library INTERFACE "${CMAKE_SOURCE_DIR}/apart/libmore.a"\n'
                '                      "$<$<CONFIG:Debug>:${CMAKE_SOURCE_DIR}/apart/most.a>"\n'
                '                      "apart\\\\more.a")\n',
                {},
                id="that links an archive below a directory of the name of one that does",
            ),
            pytest.param(
                "add_subdirectory(dirs/vendor)\n",
                {
                    "dirs/vendor": "set(CMAKE_INCLUDE_CURRENT_DIR_IN_INTERFACE ON)\n"
                    + IN_IT.replace("STATIC", "OBJECT")
                },
                id="of objects, for which CMake adds none",
            ),
            pytest.param(
                "add_subdirectory(dirs/vendor)\n",
                {
                    "dirs/vendor": "set(CMAKE_INCLUDE_CURRENT_DIR ON)\n"
                    "set(CMAKE_INCLUDE_CURRENT_DIR_IN_INTERFACE ON)\n"
                    "add_library(library STATIC IMPORTED GLOBAL)\n"
                    "set_property(TARGET library PROPERTY SYSTEM OFF)\n"
                    "set_property(TARGET library PROPERTY NO_SYSTEM_FROM_IMPORTED ON)\n"
                    "set_property(TARGET library PROPERTY IMPORTED_LOCATION\n"
                    '             "${CMAKE_SOURCE_DIR}/library.a")\n'
                },
                id="that is imported, for which CMake adds none either",
            ),
        ],
    )
    def test_a_library_changes_nothing(
        self, tree: Path, piece: str, directories: dict[str, str]
    ) -> None:
        searched, reasons = self.configured(
            tree,
            self.PAIR + piece + "target_link_libraries(owner PRIVATE library)\n",
            self.CALLED,
            directories=directories,
        )
        assert searched == {"img": [*self.NOW]}
        assert reasons == []

    TAKEN = '"vendor" is a system include directory by "hal", and "{}" has it among its own'
    PUBLISHED_SO = '"{}" is compiled with an include directory that it publishes as a system one'
    TAKES_NONE = '"{}" has NO_SYSTEM_FROM_IMPORTED'
    STATED = "target_include_directories(img_ddd_headers {})\n"

    @pytest.mark.parametrize(
        ("piece", "reason"),
        [
            pytest.param(
                "target_include_directories(owner PRIVATE dirs/vendor)\n",
                TAKEN.format("owner"),
                id="a component takes one for a plain one",
            ),
            pytest.param(
                "target_include_directories(owner SYSTEM PRIVATE dirs/vendor)\n",
                TAKEN.format("owner"),
                id="nothing shows that it takes it for a system one",
            ),
            pytest.param(
                "target_include_directories(img PRIVATE dirs/vendor)\n",
                TAKEN.format("img"),
                id="the image does",
            ),
            pytest.param(
                STATED.format("INTERFACE dirs/vendor"),
                TAKEN.format("img_ddd_headers"),
                id="the project has the generated headers list one",
            ),
            pytest.param(
                STATED.format('INTERFACE "$<TARGET_PROPERTY:hal,INTERFACE_INCLUDE_DIRECTORIES>"'),
                UNREAD.format('"img_ddd_headers"'),
                id="it has them list those of a package by its name",
            ),
            pytest.param(
                SEARCHES.format("dirs/vendor").replace("STATIC", "OBJECT")
                + "target_sources(img PRIVATE $<TARGET_OBJECTS:library>)\n",
                BY_LIBRARY,
                id="a library does whose objects are sources of the image",
            ),
            pytest.param(
                SEARCHES.format("dirs/vendor").replace("STATIC", "OBJECT")
                + "target_sources(owner INTERFACE $<TARGET_OBJECTS:library>)\n",
                BY_LIBRARY,
                id="a library does whose objects a component has whatever links it compile",
            ),
            pytest.param(
                "target_include_directories(stranger SYSTEM PUBLIC dirs/project)\n",
                PUBLISHED_SO.format("stranger"),
                id="a component states its own with SYSTEM",
            ),
            pytest.param(
                "set_property(TARGET stranger PROPERTY SYSTEM ON)\n",
                PUBLISHED_SO.format("stranger"),
                id="a component is told to be a package",
            ),
            pytest.param(
                "set_property(TARGET stranger PROPERTY NO_SYSTEM_FROM_IMPORTED ON)\n",
                TAKES_NONE.format("stranger"),
                id="a component takes no package for one",
            ),
            pytest.param(
                "set_property(TARGET img_ddd_globals PROPERTY NO_SYSTEM_FROM_IMPORTED ON)\n",
                TAKES_NONE.format("img_ddd_globals"),
                id="the definitions take none for one",
            ),
            pytest.param(
                LIBRARY + "set_property(TARGET library PROPERTY NO_SYSTEM_FROM_IMPORTED ON)\n"
                "target_link_libraries(owner PRIVATE library)\n",
                TAKES_NONE.format("library"),
                id="a library takes none for one",
            ),
            pytest.param(
                PUBLISHES.format("dirs/vendor") + "target_link_libraries(img PRIVATE library)\n",
                BY_LIBRARY,
                id="a library that the image links takes one for a plain one",
            ),
            pytest.param(
                PUBLISHES.format("dirs/vendor/")
                + "target_include_directories(library SYSTEM INTERFACE dirs/vendor)\n"
                "target_link_libraries(owner PRIVATE library)\n",
                BY_LIBRARY.replace("hal", "library"),
                id="a library takes one for either, by two names",
            ),
            pytest.param(
                PUBLISHES.format("dirs/vendor") + "add_library(before INTERFACE)\n"
                "target_link_libraries(owner PRIVATE before)\n"
                "set_property(TARGET before PROPERTY INTERFACE_LINK_LIBRARIES_DIRECT library)\n",
                BY_LIBRARY,
                id="a library does that another has linked beside it",
            ),
            pytest.param(
                HAL.replace("(hal", "(other").replace("vendor", "project")
                + "target_link_libraries(img PRIVATE other)\n",
                '"project" is a system include directory by "other", and "stranger" has it among '
                "its own",
                id="a package of the image publishes that of a component",
            ),
        ],
    )
    def test_each_stays_where_it_was_where(self, tree: Path, piece: str, reason: str) -> None:
        searched, reasons = self.configured(tree, self.PAIR, self.CALLED, piece)
        assert searched == {"img": [*self.WAS]}
        assert reasons == [reason]

    @pytest.mark.parametrize(
        ("pieces", "directories", "taker"),
        [
            pytest.param(
                ("add_subdirectory(app)\n",),
                {"app": 'include_directories("${CMAKE_SOURCE_DIR}/dirs/vendor")\n' + CALLED},
                "img_ddd_globals",
                id="as each target of their directory",
            ),
            pytest.param(
                (
                    PUBLISHES.format("dirs/vendor"),
                    CALLED.replace("TEMPLATE_", "LINK_LIBRARIES library TEMPLATE_"),
                ),
                {},
                "library",
                id="by what LINK_LIBRARIES names",
            ),
        ],
    )
    def test_each_stays_where_it_was_where_the_definitions_take_one_for_a_plain_one(
        self, tree: Path, pieces: tuple[str, ...], directories: dict[str, str], taker: str
    ) -> None:
        """They search it first."""
        searched, reasons = self.configured(tree, self.PAIR, *pieces, directories=directories)
        assert searched == {"img": ["vendor", "img", "project"]}
        assert reasons == [self.TAKEN.format(taker)]

    def test_each_stays_where_it_was_where_a_program_that_links_the_definitions_takes_one(
        self, tree: Path
    ) -> None:
        """A unit test that is no image, say, in a directory that calls nothing of the module. One
        that links the headers alone defines the variables itself, and as it finds them. Another
        image that is generated later changes nothing."""
        piece = "add_subdirectory(tests)\n"
        alone = self.PROGRAM.format("alone", "img_ddd_headers")
        assert self.configured(
            tree, self.PAIR, self.CALLED, piece, directories={"tests": alone}
        ) == ({"img": [*self.NOW]}, [])
        assert self.configured(
            tree,
            self.PAIR,
            self.CALLED,
            piece,
            directories={"tests": alone + self.PROGRAM.format("program", "img_ddd_globals")},
        ) == ({"img": [*self.WAS]}, [self.TAKEN.format("program")])
        assert self.configured(
            tree,
            self.PAIR + self.CALLED + self.TESTED + piece,
            directories={"tests": self.PROGRAM.format("program", "img_ddd_globals")},
        ) == (
            {"img": [*self.WAS], "test": ["test", "vendor", "project"]},
            [self.TAKEN.format("program")],
        )

    @pytest.mark.parametrize(
        ("called", "tests"),
        [
            pytest.param(
                CALLED,
                "add_library(support INTERFACE)\n"
                "target_link_libraries(support INTERFACE img_ddd_globals)\n"
                + PROGRAM.format("program", "support"),
                id="a library that has whatever links it link them",
            ),
            pytest.param(
                CALLED,
                IN_IT.replace("library ", "support ")
                + "target_link_libraries(support PRIVATE img_ddd_globals)\n"
                "add_library(further INTERFACE)\n"
                "target_link_libraries(further INTERFACE support)\n"
                + PROGRAM.format("program", "further"),
                id="a library that links them for itself, behind another",
            ),
            pytest.param(
                CALLED,
                "add_library(Our::globals ALIAS img_ddd_globals)\n"
                + PROGRAM.format("program", "Our::globals"),
                id="another name of theirs",
            ),
            pytest.param(
                CALLED,
                PROGRAM.format("program", "img_ddd_headers")
                + "target_sources(program PRIVATE $<TARGET_OBJECTS:img_ddd_globals>)\n",
                id="their objects",
            ),
            pytest.param(
                CALLED,
                "add_library(support INTERFACE)\n"
                "target_sources(support INTERFACE $<TARGET_OBJECTS:img_ddd_globals>)\n"
                + PROGRAM.format("program", "support"),
                id="a library that has whatever links it compile their objects",
            ),
            pytest.param(
                CALLED,
                "add_library(support INTERFACE IMPORTED GLOBAL)\n"
                "target_link_libraries(support INTERFACE img_ddd_globals)\n"
                + PROGRAM.format("program", "support"),
                id="an imported target",
            ),
            pytest.param(
                CALLED,
                "add_library(shared INTERFACE)\n"
                'ddd_add_component(shared JSON "${CMAKE_SOURCE_DIR}/shared.ddd.json")\n'
                "add_library(support INTERFACE IMPORTED)\n"
                "target_link_libraries(support INTERFACE img_ddd_globals)\n"
                + PROGRAM.format("program", "support"),
                id="an imported target that is known there alone",
            ),
            pytest.param(
                CALLED,
                "add_library(before INTERFACE)\n"
                "set_property(TARGET before\n"
                "             PROPERTY INTERFACE_LINK_LIBRARIES_DIRECT img_ddd_globals)\n"
                + PROGRAM.format("program", "before"),
                id="a library that has them linked beside it",
            ),
            pytest.param(
                CALLED.replace("add_executable(img ", "add_library(img STATIC "),
                PROGRAM.format("program", "img"),
                id="the image, being a library",
            ),
            pytest.param(
                CALLED,
                PROGRAM.format("program", "$<$<CONFIG:Debug>:img_ddd_globals>"),
                id="an expression",
            ),
        ],
    )
    def test_so_it_does_where_the_program_comes_to_the_definitions_by(
        self, tree: Path, called: str, tests: str
    ) -> None:
        """It has the variables in it, and takes them for what its own sources find."""
        assert self.configured(
            tree,
            self.PAIR,
            called,
            "add_subdirectory(tests)\n",
            directories={"tests": tests},
        ) == ({"img": [*self.WAS]}, [self.TAKEN.format("program")])

    MISSING = '"made" does not exist, and "{}", which is imported, hands the headers on'
    MADE = 'target_include_directories(stranger PUBLIC "${CMAKE_BINARY_DIR}/made")\n'
    IMPORTED = SHARED.replace("INTERFACE)", "INTERFACE IMPORTED)", 1)
    LINKS_ONE = (
        SHARED
        + "add_library(sdk INTERFACE IMPORTED)\ntarget_link_libraries(sdk INTERFACE shared)\n"
    )
    BRINGS = """add_library(api INTERFACE IMPORTED)
target_link_libraries(api INTERFACE {})
"""
    TOOL = """add_executable(tool "${CMAKE_SOURCE_DIR}/main.c")
target_link_libraries(tool PRIVATE stranger api)
"""
    """No component and no image comes to either."""

    @pytest.mark.parametrize(
        ("handing", "by", "last"),
        [
            pytest.param(IMPORTED, "shared", ("vendor", "shared"), id="that is a component"),
            pytest.param(LINKS_ONE, "sdk", ("shared", "vendor"), id="that links one"),
        ],
    )
    def test_each_stays_where_it_was_where_an_imported_target_would_bring_a_missing_directory(
        self, tree: Path, handing: str, by: str, last: tuple[str, ...]
    ) -> None:
        """CMake stops for a directory that is not there where such a target brings it, and not
        where what reads it has it by another link before that, as the image has here. The headers
        that the target hands on would name it once more. Where the directory is there, or nothing
        that is imported hands them on, all are in order."""
        call = self.CALLED.replace("owner stranger)", f"owner stranger {by})")
        assert self.configured(tree, self.PAIR, self.MADE, handing, call) == (
            {"img": [*self.WAS, "made", "shared"]},
            [self.MISSING.format(by)],
        )
        there = "target_include_directories(stranger PUBLIC dirs/there)\n"
        assert self.configured(tree, self.PAIR, there, handing, call) == (
            {"img": ["img", "project", "there", *last]},
            [],
        )
        ours = handing.replace(" IMPORTED", "")
        assert self.configured(tree, self.PAIR, self.MADE, ours, call) == (
            {"img": ["img", "project", "made", "shared", "vendor"]},
            [],
        )
        unread = 'target_include_directories(stranger PUBLIC "${CMAKE_SOURCE_DIR}/dirs/on$<1:e>")\n'
        assert self.configured(tree, self.PAIR, unread, handing, call) == (
            {"img": [*self.WAS, "one", "shared"]},
            [self.UNREAD.format('"stranger"')],
        )

    @pytest.mark.parametrize(
        ("linked", "searched", "reasons"),
        [
            pytest.param(
                "stranger sdk",
                (*WAS, "made", "shared"),
                [MISSING.format("sdk")],
                id="and a component links it",
            ),
            pytest.param(
                "stranger",
                ("img", "project", "made", "shared", "vendor"),
                [],
                id="and nothing links it",
            ),
        ],
    )
    def test_another_directory_may_import_that_target(
        self, tree: Path, linked: str, searched: tuple[str, ...], reasons: list[str]
    ) -> None:
        """For itself, so that the top directory, where the order is settled, does not know it. That
        target counts where something of the build links it."""
        radio = self.OWNER.replace("owner", "radio")
        links = f"target_link_libraries(radio PUBLIC {linked})\n"
        assert self.configured(
            tree,
            self.PAIR + self.MADE + "add_subdirectory(parts)\n",
            self.CALLED.replace("owner stranger)", "owner stranger radio)"),
            directories={"parts": self.LINKS_ONE + radio + links},
        ) == ({"img": [*searched]}, reasons)

    @pytest.mark.parametrize(
        ("kind", "searched"),
        [
            pytest.param("STATIC", ("first", "vendor", "shared", "project"), id="an archive"),
            pytest.param("INTERFACE", ("first", "shared", "vendor", "project"), id="headers alone"),
        ],
    )
    def test_another_directory_may_import_a_component(
        self, tree: Path, kind: str, searched: tuple[str, ...]
    ) -> None:
        """For itself. An archive of a supplier's was compiled without what is generated here, so
        the headers of an image that links no other component but headers stay as they are."""
        supplied = f"""add_library(supplied {kind} IMPORTED)
target_include_directories(supplied INTERFACE "${{CMAKE_SOURCE_DIR}}/dirs/project")
ddd_add_component(supplied JSON "${{CMAKE_SOURCE_DIR}}/supplied.ddd.json")
"""
        if kind == "STATIC":
            supplied += (
                "set_property(TARGET supplied PROPERTY IMPORTED_LOCATION\n"
                '             "${CMAKE_SOURCE_DIR}/supplied.a")\n'
            )
        (tree / "supplied.a").touch()
        assert self.configured(
            tree,
            "add_subdirectory(parts)\n",
            directories={
                "parts": self.HAL
                + self.SHARED.replace("shared", "first")
                + "target_link_libraries(first INTERFACE hal)\n"
                + self.SHARED
                + supplied
                + self.KEPT.replace("owner stranger", "first shared supplied")
            },
        ) == ({"img": ["img", *searched]}, [])

    @pytest.mark.parametrize(
        ("piece", "parts", "searched", "reasons"),
        [
            pytest.param(
                MADE + CALLED + BRINGS.format("img_ddd_headers") + TOOL,
                "",
                (*WAS, "made"),
                [MISSING.format("api")],
                id="that a program links",
            ),
            pytest.param(
                MADE + CALLED + "add_subdirectory(parts)\n",
                BRINGS.format("img_ddd_headers").replace("IMPORTED", "IMPORTED GLOBAL") + TOOL,
                (*WAS, "made"),
                [MISSING.format("api")],
                id="that another directory imports for all, and links",
            ),
            pytest.param(
                SHARED
                + 'target_include_directories(shared SYSTEM INTERFACE "${CMAKE_BINARY_DIR}/made")\n'
                + CALLED
                + BRINGS.format("img_ddd_headers")
                + TOOL.replace("stranger", "shared"),
                "",
                (*WAS, "shared", "made"),
                [MISSING.format("api")],
                id="that a program links, for one stated with SYSTEM",
            ),
            pytest.param(
                MADE + CALLED + BRINGS.format("img_ddd_headers"),
                "",
                ("img", "project", "made", "vendor"),
                [],
                id="but for one that nothing links",
            ),
            pytest.param(
                MADE + CALLED + BRINGS.format("owner") + TOOL,
                "",
                ("img", "project", "made", "vendor"),
                [],
                id="but for one that brings a component which reads the headers itself",
            ),
        ],
    )
    def test_no_component_has_to_link_that_target(
        self, tree: Path, piece: str, parts: str, searched: tuple[str, ...], reasons: list[str]
    ) -> None:
        """CMake stops whatever reads the headers by it."""
        assert self.configured(tree, self.PAIR, piece, directories={"parts": parts}) == (
            {"img": [*searched]},
            reasons,
        )

    PART = HAL.replace("(hal", "(part").replace("vendor", "part")
    WRAPPER = "add_library(wrapper INTERFACE)\ntarget_link_libraries(wrapper INTERFACE {})\n"
    UNKNOWN = (
        '"{}" names "{}" in its links, and the top directory does not know it (import it GLOBAL)'
    )

    @pytest.mark.parametrize(
        ("before", "after", "parts", "name"),
        [
            pytest.param("", "", PART + WRAPPER.format("part"), "part", id="behind a library"),
            pytest.param(
                "",
                "add_library(part INTERFACE)\n",
                PART + WRAPPER.format("part"),
                "part",
                id="and by its name another target",
            ),
            pytest.param(
                "",
                "",
                PART + "add_library(Parts::part ALIAS part)\n" + WRAPPER.format("Parts::part"),
                "Parts::part",
                id="under another name of it",
            ),
            pytest.param(
                "add_library(wrapper INTERFACE)\n",
                "add_library(part INTERFACE)\n",
                PART + "target_link_libraries(wrapper INTERFACE part)\n",
                "part",
                id="that is linked to a library of the top directory",
            ),
        ],
    )
    def test_each_stays_where_it_was_where_a_package_is_out_of_sight(
        self, tree: Path, before: str, after: str, parts: str, name: str
    ) -> None:
        """Of the top directory, where the order is settled: one that a directory imports for
        itself, after one for all, and which calls nothing of the module."""
        searched, reasons = self.configured(
            tree,
            self.PAIR + before + "add_subdirectory(parts)\n" + after,
            "target_link_libraries(owner PUBLIC wrapper)\n",
            self.CALLED,
            directories={"parts": "add_library(for_all INTERFACE IMPORTED GLOBAL)\n" + parts},
        )
        assert searched == {"img": ["img", "vendor", "part", "project"]}
        assert reasons == [self.UNKNOWN.format("wrapper", name)]

    def test_a_package_that_is_imported_for_all_is_in_sight(self, tree: Path) -> None:
        searched, reasons = self.configured(
            tree,
            self.PAIR + "add_subdirectory(parts)\ntarget_link_libraries(owner PUBLIC wrapper)\n",
            self.CALLED,
            directories={
                "parts": self.PART.replace("IMPORTED", "IMPORTED GLOBAL")
                + self.WRAPPER.format("part")
            },
        )
        assert searched == {"img": ["img", "project", "vendor", "part"]}
        assert reasons == []

    def test_what_the_top_directory_says_of_such_a_package_counts(self, tree: Path) -> None:
        """Though the directory that imports it is done by then, and registers a component."""
        searched, reasons = self.configured(
            tree,
            "add_subdirectory(parts)\nset_property(TARGET hal PROPERTY SYSTEM OFF)\n",
            self.STRANGER + self.CALLED,
            directories={"parts": self.FIRST.replace("IMPORTED", "IMPORTED GLOBAL")},
        )
        assert searched == {"img": [*self.WAS]}
        assert reasons == []

    HAL_OF = HAL.replace("(hal", "(${name}_hal")
    OWNER_OF = OWNER.replace("(owner", "(${name}") + (
        "target_link_libraries(${name} PUBLIC ${name}_hal)\n"
    )
    BELOW = "add_subdirectory(below)\n"
    TWICE = (
        '"parts" is added more than once, and imports what the top directory does not know '
        "(import it GLOBAL)"
    )

    @pytest.mark.parametrize(
        ("parts", "below", "searched", "reasons"),
        [
            pytest.param(
                HAL_OF + OWNER_OF + BELOW,
                OWNER_OF.replace("(${name}", "(${name}_below"),
                NOW,
                [],
                id="that registers, and below",
            ),
            pytest.param(
                HAL_OF.replace("IMPORTED", "IMPORTED GLOBAL")
                + OWNER_OF.replace("ddd_add_component", "# ddd_add_component"),
                "",
                NOW,
                [],
                id="that registers nothing, and imports for all",
            ),
            pytest.param(HAL_OF + BELOW, OWNER_OF, WAS, [TWICE], id="that registers below alone"),
            pytest.param(
                HAL_OF + OWNER_OF.replace("ddd_add_component", "# ddd_add_component"),
                "",
                WAS,
                [TWICE, UNKNOWN.format("one", "one_hal")],
                id="that registers nothing",
            ),
            pytest.param(
                HAL_OF
                + 'if("${name}" STREQUAL "one")\n'
                + OWNER_OF
                + OWNER_OF.replace("(${name}", "(more")
                + "else()\n"
                + OWNER_OF.replace("ddd_add_component", "# ddd_add_component")
                + "endif()\n",
                "",
                WAS,
                [TWICE],
                id="that registers two in the first and nothing in the second",
            ),
            pytest.param(
                HAL_OF
                + 'if("${name}" STREQUAL "two")\n'
                + BELOW
                + "else()\n"
                + OWNER_OF.replace("ddd_add_component", "# ddd_add_component")
                + "endif()\n",
                OWNER_OF,
                WAS,
                [TWICE, UNKNOWN.format("one", "one_hal")],
                id="that registers below the second alone",
            ),
        ],
    )
    def test_a_source_directory_that_is_added_twice(
        self,
        tree: Path,
        parts: str,
        below: str,
        searched: tuple[str, ...],
        reasons: list[str],
    ) -> None:
        """CMake finds a directory by its source, and so the first of the two alone. What the second
        imports is told by the calls of the module in it, and in no other way."""
        assert self.configured(
            tree,
            "add_subdirectory(other)\n"
            "foreach(name IN ITEMS one two)\n  add_subdirectory(parts ${name})\nendforeach()\n"
            + self.OWNER
            + "target_link_libraries(owner PUBLIC one two)\n"
            + self.STRANGER,
            self.CALLED,
            directories={
                "other": self.OWNER.replace("owner", "other"),
                "parts": parts,
                "parts/below": below,
            },
        ) == ({"img": [*searched]}, reasons)

    AGAIN = """if(NOT DEFINED again)
  set(again _again)
  add_subdirectory({} again)
  unset(again)
endif()
"""
    ONCE = AGAIN.replace("unset(again)\nendif()", "unset(again)\nelse()\n  return()\nendif()")
    PRODUCT = re.sub(
        r"(?<=[( ])(hal|owner|stranger|img)(?=[ )_])",
        r"\1${again}",
        PAIR
        + CALLED.replace("(img TEMPLATE", "(img NO_PROPAGATE_HEADERS TEMPLATE")
        + "target_link_libraries(owner PRIVATE img_ddd_headers)\n"
        "target_link_libraries(stranger PRIVATE img_ddd_headers)\n",
    )
    BOTH: ClassVar[dict[str, list[str]]] = {"img": [*NOW], "img_again": ["img_again", *NOW[1:]]}

    @pytest.mark.parametrize(
        ("top", "parts", "searched", "reasons"),
        [
            pytest.param(ONCE.format(".") + PAIR + CALLED, "", {"img": [*NOW]}, [], id="for tools"),
            pytest.param(AGAIN.format(".") + PRODUCT, "", BOTH, [], id="for another product"),
            pytest.param(PRODUCT + AGAIN.format("."), "", BOTH, [], id="for another, at its end"),
            pytest.param(
                "add_subdirectory(parts)\n",
                AGAIN.format(".") + PRODUCT,
                BOTH,
                [],
                id="being a part, for another product",
            ),
            pytest.param(
                PRODUCT + "if(NOT DEFINED again)\n  add_subdirectory(parts)\nendif()\n",
                AGAIN.format("${CMAKE_SOURCE_DIR}"),
                BOTH,
                [],
                id="by one of its parts",
            ),
            pytest.param(
                "add_subdirectory(parts)\n" + STRANGER + CALLED,
                ONCE.format("${CMAKE_CURRENT_SOURCE_DIR}") + FIRST,
                {"img": [*WAS]},
                [TWICE],
                id="being a part, for tools",
            ),
        ],
    )
    def test_a_directory_may_be_added_once_more_below_itself(
        self,
        tree: Path,
        top: str,
        parts: str,
        searched: dict[str, list[str]],
        reasons: list[str],
    ) -> None:
        """As a tree is that is built for the target and for the host. CMake lists it below itself
        then, whichever of the two is asked by its source. What a copy that calls nothing of the
        module imports is not known, but in the top directory, which the order is settled in."""
        assert self.configured(tree, top, directories={"parts": parts}) == (searched, reasons)

    def test_a_package_is_known_by_the_directory_that_imports_it(self, tree: Path) -> None:
        """Whatever has its name elsewhere: the unit tests, which register nothing, import one of
        the name of that of the top directory, and build a double of that of the product."""
        searched, reasons = self.configured(
            tree,
            "add_subdirectory(product)\nadd_subdirectory(tests)\n" + self.PAIR,
            self.CALLED,
            directories={
                "product": self.PART
                + "add_library(Parts::part ALIAS part)\nadd_library(kit INTERFACE IMPORTED)\n"
                "target_link_libraries(kit INTERFACE Parts::part)\n"
                + self.OWNER.replace("owner", "inner")
                + "target_link_libraries(inner PUBLIC kit)\n",
                "tests": self.HAL.replace("vendor", "double")
                + 'add_library(part STATIC "${CMAKE_SOURCE_DIR}/library.c")\n'
                'target_include_directories(part PUBLIC "${CMAKE_SOURCE_DIR}/dirs/double")\n',
            },
        )
        assert searched == {"img": ["img", "project", "part", "vendor"]}
        assert reasons == []

    SDK = HAL.replace("(hal", "(Vendor::sdk")
    LINKS = "target_link_libraries(owner PUBLIC {})\n"

    @pytest.mark.parametrize(
        ("above", "parts"),
        [
            pytest.param(SDK, LINKS.format("Vendor::sdk"), id="imported above it"),
            pytest.param("", SDK + LINKS.format("Vendor::sdk"), id="imported there"),
            pytest.param(
                "",
                SDK + LINKS.format('"$<BUILD_INTERFACE:Vendor::sdk>"'),
                id="named in an expression",
            ),
            pytest.param(
                "",
                SDK + "add_library(Vendor::other ALIAS Vendor::sdk)\n"
                "add_library(kit INTERFACE IMPORTED)\n"
                "target_link_libraries(kit INTERFACE Vendor::other)\n" + LINKS.format("kit"),
                id="behind another, which has a name of its own for it",
            ),
        ],
    )
    def test_a_package_is_known_that_a_component_of_another_directory_links(
        self, tree: Path, above: str, parts: str
    ) -> None:
        """By a name as most packages have it, which no target of this build could have. The top
        directory knows the first alone, and there is no other package that would be seen."""
        assert self.configured(
            tree,
            above + "add_subdirectory(parts)\n" + self.STRANGER,
            self.CALLED,
            directories={"parts": self.OWNER + parts},
        ) == ({"img": [*self.NOW]}, [])

    def test_a_package_may_link_what_is_described_after_it(self, tree: Path) -> None:
        """In the directory above it, under another name, which takes one of a package for a plain
        one."""
        searched, reasons = self.configured(
            tree,
            self.HAL + "add_subdirectory(parts)\n" + self.PUBLISHES.format("dirs/vendor"),
            "add_library(Our::library ALIAS library)\n" + self.STRANGER,
            self.CALLED,
            directories={
                "parts": self.PART
                + "target_link_libraries(part INTERFACE Our::library)\n"
                + self.OWNER
                + "target_link_libraries(owner PUBLIC hal part)\n"
            },
        )
        assert searched == {"img": ["img", "vendor", "part", "project"]}
        assert reasons == [self.BY_LIBRARY]

    @pytest.mark.parametrize(
        ("of", "more"),
        [
            pytest.param("", "", id="for each configuration"),
            pytest.param("_DEBUG", "", id="for the build type"),
            pytest.param(
                "_RELEASE", "MAP_IMPORTED_CONFIG_DEBUG Release", id="for one that stands for that"
            ),
            pytest.param("_RELEASE", "IMPORTED_CONFIGURATIONS Release", id="for the one it has"),
            pytest.param("_NOCONFIG", "", id="for a build without a build type"),
        ],
    )
    def test_a_package_may_name_what_it_links_by_an_older_property(
        self, tree: Path, of: str, more: str
    ) -> None:
        """By which CMake goes where ``INTERFACE_LINK_LIBRARIES`` is empty."""
        assert self.configured(
            tree,
            'set(CMAKE_BUILD_TYPE "")\n' if of == "_NOCONFIG" else "",
            self.HAL + self.OWNER,
            f"""add_library(outer STATIC IMPORTED)
target_include_directories(outer INTERFACE dirs/outer)
set_target_properties(outer PROPERTIES IMPORTED_LOCATION{of} "${{CMAKE_SOURCE_DIR}}/outer.a"
                      IMPORTED_LINK_INTERFACE_LIBRARIES{of} hal {more})
target_link_libraries(owner PUBLIC outer)
""",
            self.STRANGER,
            self.CALLED,
        ) == ({"img": ["img", "project", "outer", "vendor"]}, [])

    @pytest.mark.parametrize(
        ("kind", "links", "searched"),
        [
            pytest.param(
                "STATIC IMPORTED",
                "IMPORTED_LOCATION outer.a INTERFACE_LINK_LIBRARIES hal",
                ["img", "project", "vendor", "outer"],
                id="beside the newer one",
            ),
            pytest.param(
                "INTERFACE IMPORTED",
                "",
                ["img", "project", "vendor", "outer"],
                id="of an interface library",
            ),
            pytest.param(
                "STATIC owner.c",
                "",
                ["img", "outer", "project", "vendor"],
                id="of a library that is built",
            ),
        ],
    )
    def test_cmake_does_not_read_the_older_property(
        self, tree: Path, kind: str, links: str, searched: list[str]
    ) -> None:
        """So what it names is no package of the component, whose directory is another's own."""
        assert self.configured(
            tree,
            self.PAIR,
            f"""add_library(gone INTERFACE IMPORTED)
target_include_directories(gone INTERFACE dirs/project)
add_library(outer {kind})
target_include_directories(outer INTERFACE dirs/outer)
set_target_properties(outer PROPERTIES IMPORTED_LINK_INTERFACE_LIBRARIES gone {links})
target_link_libraries(owner PUBLIC outer)
""",
            self.CALLED,
        ) == ({"img": searched}, [])

    def test_a_package_counts_where_a_component_hands_it_on(self, tree: Path) -> None:
        """The headers carry nothing of one that a component links for itself alone, so another may
        search the directory of that among its own."""
        assert self.configured(
            tree,
            self.PAIR + self.PART,
            "target_link_libraries(owner PRIVATE part)\n"
            "target_include_directories(stranger PRIVATE dirs/part)\n",
            self.CALLED,
        ) == ({"img": [*self.NOW]}, [])

    @pytest.mark.parametrize(
        ("linked", "called", "searched"),
        [
            pytest.param(
                "", CALLED, {"img": ["img", "project"]}, id="no component links a package"
            ),
            pytest.param(
                "target_link_libraries(owner PRIVATE hal)\n",
                CALLED,
                {"img": ["img", "project"]},
                id="a component links one for itself alone",
            ),
            pytest.param(
                "target_link_libraries(owner PUBLIC hal)\n", "", {}, id="nothing is generated"
            ),
            pytest.param(
                "add_executable(tool main.c)\n"
                "target_link_libraries(tool PUBLIC hal)\n"
                "ddd_add_component(tool JSON tool.ddd.json)\n",
                CALLED,
                {"img": ["img", "project"]},
                id="a program links one, which hands nothing on",
            ),
        ],
    )
    def test_no_reason_is_given_where(
        self, tree: Path, linked: str, called: str, searched: dict[str, list[str]]
    ) -> None:
        """Though a component is compiled with what cannot be read."""
        assert self.configured(
            tree,
            self.HAL + self.OWNER + self.STRANGER + linked,
            f'target_include_directories(owner PRIVATE "{self.THERE}$<1:/>")\n' + called,
        ) == (searched, [])

    OF_THE_HEADERS = "set_property(TARGET img_ddd_headers PROPERTY {})\n"
    IS_SYSTEM = '"img_ddd_headers" has its SYSTEM property set'
    LISTED = "INTERFACE_SYSTEM_INCLUDE_DIRECTORIES"

    @pytest.mark.parametrize(
        ("app", "stated", "searched", "reason"),
        [
            pytest.param(
                "app SYSTEM",
                "",
                ((), WAS),
                IS_SYSTEM,
                id="the directory of the image is added with SYSTEM",
            ),
            pytest.param(
                "app",
                OF_THE_HEADERS.format("SYSTEM ON"),
                ((), WAS),
                IS_SYSTEM,
                id="the project sets the property on them",
            ),
            pytest.param(
                "app",
                "get_property(listed TARGET img_ddd_headers\n"
                "  PROPERTY INTERFACE_INCLUDE_DIRECTORIES)\n"
                + OF_THE_HEADERS.format(f'{LISTED} "${{listed}}"'),
                ((), WAS),
                UNREAD.format('"img_ddd_headers"'),
                id="the project states all that they list as such",
            ),
            pytest.param(
                "app",
                OF_THE_HEADERS.format(
                    f'{LISTED} "$<TARGET_PROPERTY:img_ddd_headers,INTERFACE_INCLUDE_DIRECTORIES>"'
                ),
                ((), WAS),
                UNREAD.format('"img_ddd_headers"'),
                id="the project states so by their name",
            ),
            pytest.param(
                "app",
                STATED.format('SYSTEM INTERFACE "${CMAKE_SOURCE_DIR}/dirs/project"'),
                (("img", "vendor"), ("project",)),
                'project" is a system include directory by "img_ddd_headers", and "stranger" has '
                "it among its own",
                id="the project states so of its own directory",
            ),
        ],
    )
    def test_each_stays_where_it_was_where_the_headers_carry_system_directories(
        self,
        tree: Path,
        app: str,
        stated: str,
        searched: tuple[tuple[str, ...], tuple[str, ...]],
        reason: str,
    ) -> None:
        """A component would find the package that it links before the project's directory then, and
        the definitions would not."""
        self.write(
            tree,
            self.PAIR + f"add_subdirectory({app})\n",
            directories={"app": self.CALLED + stated},
        )
        said = configure(tree, tree / "build").stdout
        plain, system = self.searched(tree / "build")["ddd_globals.c"]
        assert (tuple(plain), tuple(system)) == searched
        assert f"{self.SAID}. 1 reason(s), five at most shown:\n" in said
        assert f"{reason}\n" in said

    @pytest.mark.parametrize(
        ("stated", "searched"),
        [
            pytest.param(
                f'{LISTED} "${{CMAKE_BINARY_DIR}}/ddd/img"',
                (("project", "vendor"), ("img",)),
                id="the generated headers",
            ),
            pytest.param(
                f'{LISTED} "${{CMAKE_SOURCE_DIR}}/dirs/vendor"',
                (("img", "project"), ("vendor",)),
                id="the package",
            ),
        ],
    )
    def test_the_headers_may_say_so_of_the_directory_of(
        self, tree: Path, stated: str, searched: tuple[tuple[str, ...], tuple[str, ...]]
    ) -> None:
        """What none has among its own changes no place with another by it."""
        self.write(tree, self.PAIR, self.CALLED, self.OF_THE_HEADERS.format(stated))
        assert self.SAID not in configure(tree, tree / "build").stdout
        plain, system = self.searched(tree / "build")["ddd_globals.c"]
        assert (tuple(plain), tuple(system)) == searched

    def test_no_reason_is_given_where_the_headers_alone_carry_a_system_directory(
        self, tree: Path
    ) -> None:
        """What the project says of them brings no package: they are what a component of headers
        alone hands on."""
        self.write(
            tree,
            self.OWNER + self.STRANGER,
            f'target_include_directories(owner PRIVATE "{self.THERE}$<1:/>")\n',
            "add_library(layer INTERFACE)\nddd_add_component(layer JSON layer.ddd.json)\n",
            self.CALLED
            + self.OF_THE_HEADERS.format(f'{self.LISTED} "${{CMAKE_BINARY_DIR}}/ddd/img"'),
        )
        assert self.SAID not in configure(tree, tree / "build").stdout

    def test_another_directory_may_enable_the_language(self, tree: Path) -> None:
        """The top one knows neither the compiler nor a build type then."""
        none = self.HEAD.replace("LANGUAGES C", "LANGUAGES NONE").replace("Debug", "")
        assert self.configured(
            tree,
            directories={
                "": none + "add_subdirectory(parts)\n",
                "parts": "enable_language(C)\n" + self.PAIR + self.CALLED,
            },
        ) == ({"img": [*self.NOW]}, [])

    def test_no_variable_of_a_project_matters(self, tmp_path: Path) -> None:
        """A cache variable is found by whatever reads its name without having set it. The project
        has one of each word that this part of the module says, but for the names into which it
        reads properties that nothing may have set."""
        module = (ROOT / "cmake" / "Ddd.cmake").read_text(encoding="utf-8")
        part = module[module.index("function(_ddd_await_packages)") :]
        part = part[: part.index("function(_ddd_serve_late_component")]
        words = {
            word
            for word in re.findall(r"\b[a-z]+(?:_[a-z]+)*\b", part)
            if not word.startswith(("its_", "is_"))
        }
        assert {"images", "names", "registered"} < words
        names = sorted(words | {"more_img"})
        of_the_project = f"""foreach(name IN ITEMS {" ".join(names)})
  set(${{name}} "?;No::Where;img;apart;hal;library;img_ddd_headers;apart_ddd_headers;\
${{CMAKE_SOURCE_DIR}}/wrapped;${{CMAKE_BINARY_DIR}}/wrapped" CACHE INTERNAL "")
endforeach()
"""
        # A product and its unit test, an image whose component reads no generated header, a package
        # that hands the headers on, and a library that nothing links, which searches one itself.
        assert self.configured(
            tmp_path,
            of_the_project + "add_subdirectory(parts)\n" + self.STRANGER + self.LINKS_ONE,
            self.SEARCHES.format("dirs/vendor"),
            self.CALLED.replace("owner stranger)", "owner stranger sdk)"),
            self.OTHER.format("test", "owner stranger"),
            self.OWNER.replace("owner", "loner") + self.OTHER.format("apart", "loner"),
            directories={"parts": self.FIRST},
        ) == (
            {
                "img": ["img", "project", "shared", "vendor"],
                "test": ["test", "project", "shared", "img", "vendor"],
                "apart": ["apart", "vendor", "project", "shared", "img"],
            },
            [],
        )
        # A package that the top directory knows, and one that it does not.
        assert self.configured(
            tmp_path,
            of_the_project + self.HAL + "add_subdirectory(parts)\nadd_subdirectory(wrapped)\n",
            self.STRANGER + self.CALLED,
            directories={
                "parts": self.OWNER + "target_link_libraries(owner PUBLIC hal wrapper)\n",
                "wrapped": self.PART + self.WRAPPER.format("part"),
            },
        ) == (
            {"img": ["img", "vendor", "part", "project"]},
            [self.UNKNOWN.format("wrapper", "part")],
        )
        # No package, and a library that cannot be read.
        assert self.configured(
            tmp_path,
            of_the_project + self.PUBLISHES.format('"${CMAKE_SOURCE_DIR}/dirs/more$<1:>"'),
            self.STRANGER + "target_link_libraries(stranger PUBLIC library)\n",
            self.CALLED.replace("owner ", ""),
        ) == ({"img": ["img", "project", "more"]}, [])

    def test_a_command_of_the_project_reads_each_directory_once(self, tree: Path) -> None:
        """A project may put an option before each item of the list. Before an empty one it would
        stand alone, and the compiler takes the next argument for the directory that is missing."""
        lists = {
            "img_ddd_headers,INTERFACE_INCLUDE_DIRECTORIES": ["img", "project", "vendor"],
            "img_ddd_globals,INCLUDE_DIRECTORIES": ["img", "project", "vendor"],
            "stranger,INCLUDE_DIRECTORIES": ["project", "img", "project", "vendor"],
        }
        options = "\n".join(f"$<LIST:TRANSFORM,$<TARGET_PROPERTY:{of}>,PREPEND,-I>" for of in lists)
        reading = f'file(GENERATE OUTPUT "${{CMAKE_BINARY_DIR}}/read.txt" CONTENT "{options}")\n'
        assert self.configured(tree, self.PAIR, self.CALLED, reading) == ({"img": [*self.NOW]}, [])
        read = (tree / "build" / "read.txt").read_text(encoding="utf-8").splitlines()
        assert [[PurePosixPath(option).name for option in line.split(";")] for line in read] == [
            *lists.values()
        ]

    def test_it_reads_what_it_did_where_no_component_brings_a_package(self, tree: Path) -> None:
        """That is each directory as often as the components bring it: nothing is put in order
        there, and such a project has the build files that it had."""
        searched, reasons = self.configured(
            tree,
            self.STRANGER + self.STRANGER.replace("stranger", "neighbour"),
            self.CALLED.replace("owner", "neighbour"),
            'file(GENERATE OUTPUT "${CMAKE_BINARY_DIR}/read.txt"\n'
            '  CONTENT "$<TARGET_PROPERTY:img_ddd_headers,INTERFACE_INCLUDE_DIRECTORIES>")\n',
        )
        assert (searched, reasons) == ({"img": ["img", "project"]}, [])
        read = (tree / "build" / "read.txt").read_text(encoding="utf-8").strip().split(";")
        assert [PurePosixPath(directory).name for directory in read] == [
            *("img", "project", "project")
        ]

    def test_an_installed_export_says_nothing_of_it(self, tmp_path: Path) -> None:
        """What is told here is of the directories of this build, and whoever imports the export has
        none of them. That goes for the headers of the image as for a component."""
        installed = "$<BUILD_INTERFACE:${CMAKE_SOURCE_DIR}/dirs/project>"
        output = tmp_path / "output" / "img"
        self.write(
            tmp_path / "source",
            self.PAIR.replace("${CMAKE_SOURCE_DIR}/dirs/project", installed),
            self.CALLED.replace("(img T", f'(img OUTPUT_DIRECTORY "{output.as_posix()}" T'),
            "install(TARGETS owner stranger img_ddd_headers EXPORT parts DESTINATION lib)\n"
            "install(EXPORT parts DESTINATION lib)\n",
        )
        configure(tmp_path / "source", tmp_path / "build")
        assert self.definitions(tmp_path / "build") == {"img": ["img", "project", "vendor"]}
        (export,) = (tmp_path / "build" / "CMakeFiles" / "Export").rglob("parts.cmake")
        said = export.read_text(encoding="utf-8")
        assert "$<TARGET_PROPERTY:stranger,INTERFACE_INCLUDE_DIRECTORIES>" in said.replace(
            "\\$", "$"
        )
        assert "INTERFACE_DDD_DIRECTORIES" not in said and "$<LIST" not in said.replace("\\$", "$")

    def test_the_image_may_be_a_component_itself(self, tree: Path) -> None:
        searched, reasons = self.configured(
            tree,
            self.PAIR + self.IMAGE,
            "ddd_add_component(img JSON img.ddd.json)\n",
            self.CALLED.replace(self.IMAGE, "")
            + "target_include_directories(img PUBLIC dirs/main)\n",
        )
        assert searched == {"img": ["img", "project", "main", "vendor"]}
        assert reasons == []

    EXPORTS = "set_property(TARGET tool PROPERTY ENABLE_EXPORTS ON)\n"

    @pytest.mark.parametrize(
        ("owner", "exports", "searched"),
        [
            pytest.param(FIRST, "", NOW, id="exports none of its symbols"),
            pytest.param(
                FIRST, EXPORTS, ("img", "tool", "tool", "project", "vendor"), id="exports them"
            ),
            pytest.param(
                HAL + OWNER,
                EXPORTS + "target_link_libraries(tool PUBLIC hal)\n",
                ("img", "tool", "tool", "project", "vendor"),
                id="exports them and brings the package",
            ),
        ],
    )
    def test_a_directory_that_cmake_adds_counts_as_it_does_to_cmake_where_a_program(
        self, tree: Path, owner: str, exports: str, searched: tuple[str, ...]
    ) -> None:
        """Those in which a component is built and described, for a variable of its directory. A
        program publishes them to what links it, and nothing may link one that exports nothing."""
        tool = """set(CMAKE_INCLUDE_CURRENT_DIR_IN_INTERFACE ON)
add_executable(tool "${CMAKE_SOURCE_DIR}/main.c")
ddd_add_component(tool JSON "${CMAKE_SOURCE_DIR}/tool.ddd.json")
"""
        assert self.configured(
            tree,
            owner + "add_subdirectory(tool)\n" + self.STRANGER,
            self.CALLED,
            directories={"tool": tool + exports},
        ) == ({"img": [*searched]}, [])

    BY_HAND = "target_link_libraries({} {} {}_ddd_headers)\n"

    @pytest.mark.parametrize(
        ("owner", "made"),
        [
            pytest.param(FIRST, "add_custom_target(tool)\n", id="a target that builds nothing"),
            pytest.param(
                OWNER,
                HAL + "add_executable(tool IMPORTED GLOBAL)\n"
                "set_property(TARGET tool PROPERTY IMPORTED_LOCATION tool)\n"
                "target_link_libraries(tool INTERFACE hal)\n",
                id="a program that is imported",
            ),
        ],
    )
    def test_it_is_as_cmake_has_it_where_a_component_is(
        self, tree: Path, owner: str, made: str
    ) -> None:
        """No directory of its own is added to what it publishes, and the links of the program are
        handed on whatever it exports. Neither can be handed the headers."""
        by_hand = "".join(
            self.BY_HAND.format(name, "PRIVATE", "img") for name in ("owner", "stranger")
        )
        described = 'ddd_add_component(tool JSON "${CMAKE_SOURCE_DIR}/tool.ddd.json")\n'
        assert self.configured(
            tree,
            owner + "add_subdirectory(tool)\n" + self.STRANGER,
            self.CALLED.replace("(img TEMPLATE", "(img NO_PROPAGATE_HEADERS TEMPLATE") + by_hand,
            directories={
                "tool": "set(CMAKE_INCLUDE_CURRENT_DIR_IN_INTERFACE ON)\n" + made + described
            },
        ) == ({"img": [*self.NOW]}, [])

    def test_every_reason_is_named(self, tree: Path) -> None:
        _, reasons = self.configured(
            tree,
            self.PAIR + "add_subdirectory(parts)\n"
            "target_link_libraries(owner PUBLIC wrapper)\n"
            "target_include_directories(owner PRIVATE\n"
            '                           "$<TARGET_PROPERTY:hal,INTERFACE_INCLUDE_DIRECTORIES>")\n',
            self.CALLED,
            directories={"parts": self.PART + self.WRAPPER.format("part")},
        )
        assert reasons == [self.UNREAD.format('"owner"'), self.UNKNOWN.format("wrapper", "part")]

    def test_five_reasons_are_named_at_most(self, tree: Path) -> None:
        self.write(
            tree,
            "set(CMAKE_NO_SYSTEM_FROM_IMPORTED ON)\n" + self.PAIR,
            """foreach(name IN ITEMS more yet_more)
  add_library(${name} STATIC library.c)
  ddd_add_component(${name} JSON owner.ddd.json)
endforeach()
""",
            self.CALLED,
        )
        said = configure(tree, tree / "build").stdout
        assert f"{self.SAID}. 6 reason(s), five at most shown:\n" in said
        assert said.count(" has NO_SYSTEM_FROM_IMPORTED\n") == 5

    HANDED = CALLED
    KEPT = CALLED.replace("(img TEMPLATE", "(img NO_PROPAGATE_HEADERS TEMPLATE")
    TEST = f"""add_library(fake STATIC fake.c)
target_include_directories(fake PUBLIC dirs/fake)
ddd_add_component(fake JSON fake.ddd.json)
add_executable(test main.c)
target_link_libraries(test PRIVATE owner stranger fake)
{KEPT.replace(IMAGE + LINKED, "").replace("(img", "(test")}"""

    @pytest.mark.parametrize(
        "product",
        [
            pytest.param(HANDED, id="hands them on"),
            pytest.param(
                KEPT
                + BY_HAND.format("owner", "PRIVATE", "img")
                + BY_HAND.format("stranger", "PRIVATE", "img"),
                id="has them linked by hand",
            ),
        ],
    )
    def test_a_unit_test_searches_a_fake_after_what_the_components_search(
        self, tree: Path, product: str
    ) -> None:
        """They were compiled against the headers of the product, which carry nothing of a fake
        that is registered after its call. If the fake has a header of the name of one of the
        package, they found the package's, and the definitions of the test have to. One of them is
        registered twice, for a description more."""
        more = "ddd_add_component(owner JSON more.ddd.json)\n"
        components = self.FIRST + more + self.STRANGER
        searched, reasons = self.configured(tree, components, product, self.TEST)
        assert searched == {
            "img": [*self.NOW],
            "test": ["test", "project", "vendor", "fake"],
        }
        assert reasons == []

    @pytest.mark.parametrize("first", ["double", "fake"])
    def test_a_unit_test_has_what_it_brings_itself_in_order_too(
        self, tree: Path, first: str
    ) -> None:
        """Behind what the components of the product search, whichever is registered first. A double
        links a package that the product does not, and a fake has a header of the name of one of
        that: the double finds the fake's, and the definitions of the test have to."""
        double = (
            self.OWNER.replace("owner", "double") + "target_link_libraries(double PUBLIC sdk)\n"
        )
        fake, test = self.TEST.split("add_executable")
        searched, reasons = self.configured(
            tree,
            self.PAIR,
            self.HANDED,
            self.HAL.replace("(hal", "(sdk").replace("vendor", "sdk"),
            *((double, fake) if first == "double" else (fake, double)),
            "add_executable" + test.replace("stranger fake", "stranger double fake"),
            self.BY_HAND.format("double", "PRIVATE", "test"),
        )
        assert searched == {
            "img": [*self.NOW],
            "test": ["test", "project", "vendor", "fake", "sdk"],
        }
        assert self.searched(tree / "build")["double.c"] == (
            ["test", "project", "vendor", "fake"],
            ["sdk"],
        )
        assert reasons == []

    @pytest.mark.parametrize(
        ("stated", "searched"),
        [
            pytest.param(
                "target_include_directories(test_ddd_headers BEFORE\n"
                "                           INTERFACE dirs/first dirs/then)\n",
                ("first", "then", "test", "project", "vendor", "fake"),
                id="that is stated before it",
            ),
            pytest.param(
                """get_property(all TARGET test_ddd_headers PROPERTY INTERFACE_INCLUDE_DIRECTORIES)
list(TRANSFORM all REPLACE "^(.+)$" "$<BUILD_INTERFACE:\\\\1>" AT 0)
set_property(TARGET test_ddd_headers PROPERTY INTERFACE_INCLUDE_DIRECTORIES "${all}")
""",
                ("test", "project", "vendor", "fake"),
                id="that is stated in other words",
            ),
            pytest.param(
                "target_include_directories(test_ddd_headers BEFORE\n"
                '                           INTERFACE "${CMAKE_BINARY_DIR}/ddd/test")\n',
                ("test", "project", "vendor", "fake"),
                id="that is stated once more",
            ),
        ],
    )
    def test_the_generated_headers_of_a_unit_test_come_before_those_of_the_product(
        self, tree: Path, stated: str, searched: tuple[str, ...]
    ) -> None:
        """Whatever the project states of its own on the headers of the test."""
        assert self.configured(tree, self.PAIR, self.HANDED, self.TEST, stated) == (
            {"img": [*self.NOW], "test": [*searched]},
            [],
        )

    def test_a_double_may_be_compiled_against_the_headers_of_the_product(self, tree: Path) -> None:
        """It searches nothing of a fake then, and finds the package's header where what is
        generated for the test finds the fake's. The two share nothing that this lays out: the
        headers of the product bring none of that name, and none that is generated for the
        double."""
        double = (
            self.OWNER.replace("owner", "double") + "target_link_libraries(double PUBLIC sdk)\n"
        )
        test = self.TEST.replace("owner stranger", "owner stranger double")
        searched, reasons = self.configured(
            tree,
            self.PAIR,
            self.HANDED,
            self.HAL.replace("(hal", "(sdk").replace("vendor", "sdk"),
            double,
            self.BY_HAND.format("double", "PRIVATE", "img"),
            test,
        )
        assert searched["test"] == ["test", "project", "vendor", "fake", "sdk"]
        assert self.searched(tree / "build")["double.c"] == ([*self.NOW], ["sdk"])
        assert reasons == []

    def test_the_product_may_be_called_before_every_component(self, tree: Path) -> None:
        """A library that is no component reads its headers here. All that the headers of the test
        list was registered after that call, and is in order together."""
        helper = "add_library(helper STATIC helper.c)\n" + self.BY_HAND.format(
            "helper", "PRIVATE", "img"
        )
        test = self.TEST.replace("owner stranger", "helper owner stranger")
        assert self.configured(
            tree, self.KEPT.replace(self.LINKED, ""), helper, self.PAIR, test
        ) == ({"img": ["img"], "test": ["test", "project", "fake", "vendor"]}, [])

    REMADE = """get_property(listed TARGET {0}_ddd_headers PROPERTY INTERFACE_INCLUDE_DIRECTORIES)
{1}
set_property(TARGET {0}_ddd_headers PROPERTY INTERFACE_INCLUDE_DIRECTORIES "${{listed}}")
"""
    """What a project makes of what the headers of an image list."""

    @pytest.mark.parametrize(
        ("whose", "made_of_it", "product", "test"),
        [
            pytest.param(
                "img",
                'list(FILTER listed EXCLUDE REGEX "owner")',
                ("img", "project"),
                ("test", "vendor", "project", "fake"),
                id="takes the package from those of the product",
            ),
            pytest.param(
                "img",
                """list(FILTER listed EXCLUDE REGEX "stranger")
list(APPEND listed "${CMAKE_SOURCE_DIR}/dirs/project")""",
                ("img", "vendor", "project"),
                ("test", "vendor", "project", "fake"),
                id="has those of the product list a directory in place of its component",
            ),
            pytest.param(
                "img",
                'list(INSERT listed 1 "${CMAKE_SOURCE_DIR}/dirs/project")',
                ("img", "project", "vendor"),
                ("test", "vendor", "project", "fake"),
                id="puts a directory first in those of the product",
            ),
            pytest.param(
                "test",
                'list(INSERT listed 1 "${CMAKE_SOURCE_DIR}/dirs/project")',
                ("img", "vendor", "project"),
                ("test", "project", "vendor", "fake"),
                id="puts one first in those of the test",
            ),
            pytest.param(
                "test",
                'list(FILTER listed EXCLUDE REGEX "stranger")',
                ("img", "vendor", "project"),
                ("test", "vendor", "fake"),
                id="takes a component from those of the test",
            ),
            pytest.param(
                "test",
                "set(listed)",
                ("img", "vendor", "project"),
                (),
                id="takes everything from those of the test",
            ),
        ],
    )
    def test_the_headers_of_both_list_first_what_the_product_was_called_with(
        self,
        tree: Path,
        whose: str,
        made_of_it: str,
        product: tuple[str, ...],
        test: tuple[str, ...],
    ) -> None:
        """They do as the module makes them. Where the project makes another list of either, no
        order of the one is sure to have what is generated find what the other had the components
        find, so each directory stays where it was."""
        making = self.REMADE.format(whose, made_of_it)
        found = self.configured(tree, self.PAIR, self.HANDED, self.TEST, making)
        text = f'the headers of "{whose}" do not list first what is registered before {{}}'
        reason = self.READS.format("test", "img", text.format("ddd_generate(img)"))
        assert found == ({"img": [*product], "test": [*test]}, [reason])

    def test_so_it_does_where_a_component_hands_the_headers_of_the_product_on(
        self, tree: Path
    ) -> None:
        """A component of headers alone does, and the definitions of the test search what is
        generated for the product too, after what they find first by that component."""
        searched, reasons = self.configured(
            tree,
            self.FIRST + self.SHARED + self.STRANGER,
            self.HANDED.replace("PRIVATE owner", "PRIVATE owner shared"),
            self.TEST.replace("PRIVATE owner", "PRIVATE owner shared"),
        )
        assert searched == {
            "img": ["img", "shared", "project", "vendor"],
            "test": ["test", "shared", "img", "project", "vendor", "fake"],
        }
        assert reasons == []

    def test_what_the_headers_of_another_image_carry_is_told_apart_too(self, tree: Path) -> None:
        """The headers of the test carry them, for a component hands them on, and by them what the
        product links that is registered after both calls."""
        searched, reasons = self.configured(
            tree,
            self.FIRST + self.SHARED,
            self.KEPT.replace("owner stranger", "stranger"),
            self.OTHER.format("test", ""),
            self.HAL.replace("(hal", "(sdk").replace("vendor", "sdk"),
            self.STRANGER + "target_link_libraries(stranger PUBLIC sdk)\n",
            self.BY_HAND.format("shared", "INTERFACE", "img"),
            self.BY_HAND.format("stranger", "PRIVATE", "img"),
        )
        assert searched == {
            "img": ["img", "shared", "project", "vendor", "sdk"],
            "test": ["test", "shared", "img", "project", "vendor", "sdk"],
        }
        assert reasons == []

    def test_so_is_what_those_headers_make_a_system_directory(self, tree: Path) -> None:
        """Whatever links the component that hands them on takes it for one and searches it last,
        after the package that they list as a plain one. So do the definitions of the test."""
        self.write(
            tree,
            self.FIRST + self.SHARED,
            self.KEPT.replace("owner stranger", ""),
            self.OTHER.format("test", ""),
            self.STATED.format("SYSTEM INTERFACE dirs/more"),
            self.BY_HAND.format("shared", "INTERFACE", "img"),
            self.STRANGER + "target_link_libraries(stranger PUBLIC shared)\n",
        )
        assert self.SAID not in configure(tree, tree / "build").stdout
        assert self.searched(tree / "build")["stranger.c"] == (
            ["project", "shared", "img", "vendor"],
            ["more"],
        )
        commands = TestWhatIsRegisteredAfterTheCall.definitions(tree / "build")
        assert self.told_apart(commands) == {
            "img": (["img", "shared", "vendor"], ["more"]),
            "test": (["test", "shared", "img", "vendor", "more"], []),
        }

    OTHER = f"""add_executable({{0}} main.c)
target_link_libraries({{0}} PRIVATE {{1}})
ddd_generate({{0}} NO_PROPAGATE_HEADERS TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}")
"""
    READS = '"{}" links components that read the headers of "{}", and {}'
    TESTED = OTHER.format("test", "owner stranger")
    MORE = "add_library(more STATIC more.c)\nddd_add_component(more JSON more.ddd.json)\n"

    @pytest.mark.parametrize(
        ("pieces", "reasons"),
        [
            pytest.param(
                (PAIR, OTHER.format("test", "owner stranger"), MORE, HANDED),
                [("test", "img", "ddd_generate(img) is called after ddd_generate(test)")],
                id="the call of the test comes first",
            ),
            pytest.param(
                (
                    PAIR,
                    HANDED,
                    MORE,
                    "target_link_libraries(img PRIVATE more)\n",
                    OTHER.format("test", "owner stranger"),
                ),
                [
                    (
                        *("test", "img"),
                        '"img" links "more", which is registered after ddd_generate(img)',
                    )
                ],
                id="the product links a component registered after its call",
            ),
            pytest.param(
                (
                    FIRST,
                    OTHER.format("base", "owner"),
                    STRANGER,
                    KEPT,
                    BY_HAND.format("img", "PRIVATE", "base"),
                    BY_HAND.format("stranger", "PRIVATE", "img"),
                    OTHER.format("test", "stranger"),
                ),
                [("test", "img", '"img" links some that read those of "base"')],
                id="the product reads those of a third",
            ),
            pytest.param(
                (
                    PAIR,
                    OTHER.format("base", "owner"),
                    KEPT.replace("owner stranger", "stranger"),
                    OTHER.format("test", "stranger"),
                    BY_HAND.format("owner", "PUBLIC", "base"),
                    BY_HAND.format("stranger", "PRIVATE", "img"),
                ),
                [("test", "img", 'the headers of "img" bring those of "base"')],
                id="a component hands those of a third to the product",
            ),
            pytest.param(
                (PAIR, HANDED, STATED.format("INTERFACE dirs/more"), TESTED),
                [("test", "img", 'the headers of "img" list a directory that no component brings')],
                id="the project states a directory on those of the product",
            ),
            pytest.param(
                (
                    PAIR,
                    OTHER.format("base", "owner"),
                    KEPT.replace("owner stranger", "stranger"),
                    OTHER.format("test", "owner stranger"),
                    BY_HAND.format("owner", "PRIVATE", "base"),
                    BY_HAND.format("stranger", "PRIVATE", "img"),
                ),
                [
                    ("test", "base", 'some that read those of "img"'),
                    ("test", "img", 'some that read those of "base"'),
                ],
                id="the components of the test read those of two",
            ),
            pytest.param(
                (
                    IMAGE.replace("img", "base") + CALL.replace("img", "base NO_PROPAGATE_HEADERS"),
                    FIRST,
                    KEPT.replace("owner stranger", "owner"),
                    STRANGER,
                    BY_HAND.format("owner", "PRIVATE", "img"),
                    BY_HAND.format("stranger", "PRIVATE", "base"),
                    OTHER.format("test", "owner stranger"),
                ),
                [
                    ("test", "img", 'some that read those of "base"'),
                    ("test", "base", 'some that read those of "img"'),
                ],
                id="the components of the test read those of two that know nothing of each other",
            ),
        ],
    )
    def test_each_stays_where_it_was_where_images_share_components_and(
        self, tree: Path, pieces: tuple[str, ...], reasons: list[tuple[str, str, str]]
    ) -> None:
        searched, named = self.configured(tree, *pieces)
        for names in searched.values():
            before = names[: names.index("vendor")] if "vendor" in names else names
            assert "project" not in before
        assert named == [self.READS.format(*reason) for reason in reasons]

    LATELY = f"""function(register)
{MORE}endfunction()
cmake_language(DEFER CALL cmake_language DEFER CALL cmake_language DEFER CALL register)
"""

    @pytest.mark.parametrize(
        ("pieces", "directories", "searched", "reasons"),
        [
            pytest.param(
                (PAIR, HANDED, STATED.format("BEFORE INTERFACE dirs/more"), TESTED),
                {},
                ("more", "img", "project", "vendor"),
                [],
                id="before the generated headers",
            ),
            pytest.param(
                (PAIR, HANDED, STATED.format("BEFORE INTERFACE dirs/vendor"), TESTED),
                {},
                ("vendor", "img", "project"),
                [TAKEN.format("img_ddd_headers")],
                id="of a package before the generated headers",
            ),
            pytest.param(
                (
                    PAIR,
                    HANDED,
                    STATED.format(
                        'BEFORE INTERFACE "$<TARGET_PROPERTY:hal,INTERFACE_INCLUDE_DIRECTORIES>"'
                    ),
                    TESTED,
                ),
                {},
                ("vendor", "img", "project"),
                [UNREAD.format('"img_ddd_headers"')],
                id="of a package before the generated headers by its name",
            ),
            pytest.param(
                (
                    PAIR + PART,
                    "target_link_libraries(owner PRIVATE part)\n",
                    HANDED,
                    STATED.format("INTERFACE dirs/part"),
                ),
                {},
                (*WAS, "part"),
                [
                    TAKEN.replace('"vendor"', '"part"')
                    .replace('"hal"', '"part"')
                    .format("img_ddd_headers")
                ],
                id="of a package that a component links for itself alone",
            ),
            pytest.param(
                (
                    PAIR,
                    HANDED,
                    STATED.format('INTERFACE "$<TARGET_PROPERTY:hal,INTERFACE_SOURCES>"'),
                    TESTED,
                ),
                {},
                WAS,
                [UNREAD.format('"img_ddd_headers"')],
                id="that cannot be read",
            ),
            pytest.param(
                (
                    PAIR,
                    HANDED,
                    "get_property(listed TARGET img_ddd_headers\n"
                    "  PROPERTY INTERFACE_INCLUDE_DIRECTORIES)\n"
                    "list(REMOVE_AT listed 0)\n"
                    "set_property(TARGET img_ddd_headers\n"
                    '  PROPERTY INTERFACE_INCLUDE_DIRECTORIES "${listed}")\n',
                    TESTED,
                ),
                {},
                NOW[1:],
                [],
                id="and take away the one of the generated headers",
            ),
            pytest.param(
                (
                    PAIR,
                    HANDED,
                    "get_property(listed TARGET img_ddd_headers\n"
                    "  PROPERTY INTERFACE_INCLUDE_DIRECTORIES)\n"
                    "list(REVERSE listed)\n"
                    "set_property(TARGET img_ddd_headers\n"
                    '  PROPERTY INTERFACE_INCLUDE_DIRECTORIES "${listed}")\n',
                ),
                {},
                ("project", "vendor", "img"),
                [UNREAD.format('"img_ddd_headers"')],
                id="and put the one of the generated headers last",
            ),
            pytest.param(
                (
                    FIRST,
                    HANDED,
                    "set_property(TARGET img_ddd_headers PROPERTY INTERFACE_INCLUDE_DIRECTORIES)\n",
                    STRANGER,
                ),
                {},
                ("project",),
                [],
                id="and take away all, before a component is registered",
            ),
            pytest.param(
                (PAIR, HANDED, STATED.format("INTERFACE dirs/project"), TESTED),
                {},
                NOW,
                [],
                id="that a component brings",
            ),
            pytest.param(
                (PAIR, HANDED, STATED.format("INTERFACE dirs/project"), TESTED, LATELY),
                {},
                NOW,
                [],
                id="that a component brings, and a deferred call registers another",
            ),
            pytest.param(
                (PAIR, HANDED, STATED.format("INTERFACE dirs/more")),
                {},
                ("img", "project", "more", "vendor"),
                [],
                id="where no test reads those headers",
            ),
            pytest.param(
                (PAIR, HANDED, STATED.format('INTERFACE "${CMAKE_BINARY_DIR}/ddd/img"'), TESTED),
                {},
                NOW,
                [],
                id="that is the one of the generated headers",
            ),
            pytest.param(
                (
                    PAIR,
                    HANDED,
                    STATED.format('INTERFACE "$<1:${CMAKE_BINARY_DIR}/ddd//img>"'),
                    TESTED,
                ),
                {},
                NOW,
                [],
                id="that is the one of the generated headers, in other words",
            ),
            pytest.param(
                (PAIR, "add_subdirectory(product)\n", TESTED),
                {"product": "set(CMAKE_INCLUDE_CURRENT_DIR_IN_INTERFACE ON)\n" + HANDED},
                (*WAS, "product", "product"),
                [
                    READS.format(
                        "test",
                        "img",
                        'the headers of "img" list a directory that no component brings',
                    )
                ],
                id="by a variable of the directory of the product",
            ),
        ],
    )
    def test_a_project_may_state_a_directory_on_the_headers_of_a_product(
        self,
        tree: Path,
        pieces: tuple[str, ...],
        directories: dict[str, str],
        searched: tuple[str, ...],
        reasons: list[str],
    ) -> None:
        """The components of the product find it by these headers. What is generated for a unit test
        does not, and is not to find another header than they do for it."""
        found, named = self.configured(tree, *pieces, directories=directories)
        assert (found["img"], named) == ([*searched], reasons)
        if "test" in found and not reasons:
            assert found["test"] == ["test", "project", "vendor"]

    @pytest.mark.parametrize("directory", ["dirs/more", "/one,two"])
    def test_what_the_headers_make_a_system_directory_is_listed_as_one(
        self, tree: Path, directory: str
    ) -> None:
        """A component that is registered after the call takes it for a plain one, and the
        definitions search it after the packages."""
        components = self.FIRST + self.IMAGE + self.LINKED + self.CALL
        stated = self.STATED.format(f"SYSTEM INTERFACE {directory}")
        self.write(tree, components + stated + self.STRANGER)
        assert self.SAID not in configure(tree, tree / "build").stdout
        searched = self.searched(tree / "build")
        named = PurePosixPath(directory).name
        assert searched["ddd_globals.c"] == (["img", "project", "vendor"], [named])
        assert searched["stranger.c"] == (["project", "img", "vendor", named], [])

    @pytest.mark.parametrize(
        ("pieces", "late"),
        [
            pytest.param((PAIR, HANDED), None, id="with all registered before the call"),
            pytest.param((PAIR, HANDED, TEST), None, id="with the fake of a test after it"),
            pytest.param(
                (FIRST, HANDED, STRANGER),
                ["project", "vendor", "img"],
                id="with a component after it",
            ),
        ],
    )
    def test_a_system_directory_may_stand_before_the_generated_headers(
        self, tree: Path, pieces: tuple[str, ...], late: list[str] | None
    ) -> None:
        """The definitions search it last all the same. A component that is registered after the
        call is handed it as a plain one, and searches it first, as it did."""
        self.write(tree, *pieces, self.STATED.format("SYSTEM BEFORE INTERFACE dirs/vendor"))
        assert self.SAID not in configure(tree, tree / "build").stdout
        commands = TestWhatIsRegisteredAfterTheCall.definitions(tree / "build")
        assert self.told_apart(commands)["img"] == (["img", "project"], ["vendor"])
        if late:
            assert self.searched(tree / "build")["stranger.c"] == (late, [])

    @pytest.mark.parametrize(
        ("taken", "searched"),
        [
            pytest.param("", NOW, id="beside what they list"),
            pytest.param(
                "set_property(TARGET img_ddd_headers PROPERTY INTERFACE_INCLUDE_DIRECTORIES)\n",
                (),
                id="where the project has them list nothing",
            ),
        ],
    )
    def test_the_headers_may_call_a_system_directory_what_they_do_not_list(
        self, tree: Path, taken: str, searched: tuple[str, ...]
    ) -> None:
        """That has nobody search it."""
        called = (
            "set_property(TARGET img_ddd_headers PROPERTY INTERFACE_SYSTEM_INCLUDE_DIRECTORIES\n"
            '  "${CMAKE_SOURCE_DIR}/dirs/more")\n'
        )
        configured = self.configured(tree, self.PAIR, self.HANDED, taken, called)
        assert configured == ({"img": [*searched]}, [])

    def test_what_is_registered_before_the_product_may_read_the_headers_of_others(
        self, tree: Path
    ) -> None:
        """All components before all images: the fake of the unit test, which reads the headers of
        the test, and the component of a second product, which reads those of that. Neither hands
        them on, and so the headers of the product carry nothing of them."""
        fake = self.TEST[: self.TEST.index("add_executable")]
        searched, reasons = self.configured(
            tree,
            self.PAIR + self.MORE + fake + self.KEPT,
            self.OTHER.format("second", "more"),
            self.OTHER.format("test", "owner stranger fake"),
            *(
                self.BY_HAND.format(*pair)
                for pair in (
                    *(("owner", "PRIVATE", "img"), ("stranger", "PRIVATE", "img")),
                    *(("more", "PRIVATE", "second"), ("fake", "PRIVATE", "test")),
                )
            ),
        )
        assert searched == {
            image: [image, "project", "fake", "vendor"] for image in ("img", "second", "test")
        }
        assert reasons == []

    def test_the_headers_that_another_image_s_components_read_are_in_order_too(
        self, tree: Path
    ) -> None:
        """The product links the one component that is compiled without generated headers, and the
        test the one that is compiled against those of the product."""
        searched, reasons = self.configured(
            tree,
            self.PAIR,
            self.KEPT.replace("owner stranger", "owner"),
            self.BY_HAND.format("stranger", "PRIVATE", "img"),
            self.OTHER.format("test", "stranger"),
        )
        assert searched == {"img": [*self.NOW], "test": ["test", "project", "vendor"]}
        assert reasons == []

    def test_each_stays_where_it_was_where_the_components_read_no_generated_header(
        self, tree: Path
    ) -> None:
        """What they find is up to what each links, and nothing is said of it: the images beside
        it have their own in order. The components of the one are compiled against its headers, and
        those of the other are headers alone, which nothing is compiled for."""
        reader = (
            "add_library(reader STATIC reader.c)\nddd_add_component(reader JSON reader.ddd.json)\n"
        )
        searched, reasons = self.configured(
            tree,
            self.PAIR + reader + self.OTHER.format("test", "reader"),
            self.BY_HAND.format("reader", "PRIVATE", "test"),
            self.KEPT,
            self.OTHER.format("tool", "shared"),
            self.SHARED + "target_link_libraries(shared INTERFACE hal)\n",
            self.HAL.replace("(hal", "(sdk").replace("vendor", "sdk"),
            "target_include_directories(shared INTERFACE dirs/shared_too)\n",
        )
        assert searched == {
            "test": ["test", "project", "vendor"],
            "img": [*self.WAS],
            "tool": ["tool", "project", "shared", "shared_too", "vendor"],
        }
        assert reasons == []

    def test_a_project_says_what_the_headers_of_such_a_unit_test_search_first(
        self, tree: Path
    ) -> None:
        """Nothing tells there which of two headers of one name the components were compiled with.
        What is generated for the test finds the one registered first, and a line of the project
        has it find the other."""
        given = self.HANDED.replace("TEMPLATE_", "PROJECT given.ddd.json TEMPLATE_")
        line = self.STATED.replace("img", "test").format("BEFORE INTERFACE dirs/project")
        for pieces, searched in (
            ((self.PAIR, given, self.TESTED), ["test", "vendor", "project"]),
            ((self.PAIR, given, self.TESTED, line), ["project", "test", "vendor"]),
            ((self.PAIR, self.TESTED, line, given), ["project", "test", "vendor"]),
        ):
            assert self.configured(tree, *pieces) == ({"img": ["img"], "test": searched}, [])

    def test_an_image_given_a_project_has_nothing_to_put_in_order(self, tree: Path) -> None:
        """Its headers carry nothing of a component. So those that are compiled against them search
        what they link alone, and the headers of a test that links them stay as they are. Nor has a
        test that is given one, whatever its components read and whichever is called first. A
        component that is registered after its call brings its headers no directory."""
        given = self.HANDED.replace("TEMPLATE_", "PROJECT given.ddd.json TEMPLATE_")
        test = self.OTHER.format("test", "owner stranger")
        test_given = test.replace("TEMPLATE_", "PROJECT given.ddd.json TEMPLATE_")
        searched, reasons = self.configured(tree, self.PAIR, given, test)
        assert searched == {"img": ["img"], "test": ["test", "vendor", "project"]}
        assert reasons == []
        for pieces in (
            (self.PAIR, self.HANDED, test_given),
            (self.FIRST, test_given, self.STRANGER, self.HANDED),
        ):
            searched, reasons = self.configured(tree, *pieces)
            assert searched == {"img": [*self.NOW], "test": ["test"]}
            assert reasons == []
        # Its components read those of two that know nothing of each other.
        searched, reasons = self.configured(
            tree,
            self.PAIR,
            self.KEPT,
            self.OTHER.format("base", "stranger"),
            self.BY_HAND.format("owner", "PRIVATE", "img"),
            self.BY_HAND.format("stranger", "PRIVATE", "base"),
            test_given,
        )
        assert searched == {
            "img": [*self.NOW],
            "base": ["base", "project", "vendor"],
            "test": ["test"],
        }
        assert reasons == []
        # A component hands those of a third on, which is given one: they are nothing but a
        # directory more.
        third = self.OTHER.format("third", "").replace("(main", "(third")
        searched, reasons = self.configured(
            tree,
            self.PAIR,
            third.replace("TEMPLATE_", "PROJECT given.ddd.json TEMPLATE_"),
            self.BY_HAND.format("owner", "PUBLIC", "third"),
            self.HANDED,
            test,
        )
        assert searched == {
            "img": ["img", "third", "project", "vendor"],
            "test": ["test", "third", "project", "vendor"],
            "third": ["third"],
        }
        assert reasons == []

    @pytest.mark.parametrize(
        ("directory", "listed", "reason"),
        [
            pytest.param(
                "dirs/vendor", ["vendor"], TAKEN.format("third_ddd_headers"), id="by its path"
            ),
            pytest.param(
                '"$<TARGET_PROPERTY:owner,INTERFACE_INCLUDE_DIRECTORIES>"',
                ["vendor"],
                UNREAD.format('"third_ddd_headers"'),
                id="by the name of a component",
            ),
        ],
    )
    def test_each_stays_where_it_was_where_the_headers_of_such_an_image_list_a_package_s(
        self, tree: Path, directory: str, listed: list[str], reason: str
    ) -> None:
        """A component that is compiled against them, and against those of another image, finds the
        header of the package there."""
        third = self.OTHER.format("third", "").replace("(main", "(third")
        searched, reasons = self.configured(
            tree,
            self.PAIR,
            third.replace("TEMPLATE_", "PROJECT given.ddd.json TEMPLATE_"),
            self.STATED.replace("img", "third").format(f"INTERFACE {directory}"),
            self.BY_HAND.format("stranger", "PRIVATE", "third"),
            self.HANDED,
        )
        assert searched == {"img": [*self.WAS], "third": ["third", *listed]}
        assert reasons == [reason]

    def test_the_generated_headers_are_searched_first(self, tree: Path) -> None:
        """Though a package has their directory for its own, for what reads them without the
        module."""
        searched, reasons = self.configured(
            tree,
            self.PAIR + 'file(MAKE_DIRECTORY "${CMAKE_BINARY_DIR}/ddd/img")\n'
            'target_include_directories(hal INTERFACE "${CMAKE_BINARY_DIR}/ddd/img")\n',
            self.CALLED,
        )
        assert searched == {"img": [*self.NOW]}
        assert reasons == []

    def test_a_project_may_be_configured_by_a_link(self, tree: Path) -> None:
        """Its directories are named by the link then, that of the generated headers among them,
        and each is known by where it leads: the project may state that one once more, and the
        headers of both images are found to list first what the module has them."""
        if not (tree / "linked").exists():
            (tree / "whole").mkdir()
            directory_link(tree / "linked", tree / "whole")
        again = self.STATED.format('INTERFACE "${CMAKE_BINARY_DIR}/ddd/img"')
        searched, reasons = self.configured(
            tree / "linked", self.PAIR, self.HANDED, again, self.TEST
        )
        assert searched == {
            "img": [*self.NOW],
            "test": ["test", "project", "vendor", "fake"],
        }
        assert reasons == []

    def test_what_a_deferred_call_registers_is_put_in_order_too(self, tree: Path) -> None:
        """By a call that a deferred call defers, after the order was settled a first time."""
        searched, reasons = self.configured(
            tree,
            self.FIRST,
            self.CALLED,
            'add_library(late STATIC "${CMAKE_SOURCE_DIR}/late.c")\nfunction(register)\n'
            + self.STRANGER
            + "endfunction()\n"
            "cmake_language(DEFER CALL cmake_language DEFER CALL cmake_language DEFER CALL "
            "register)\n",
        )
        assert searched == {"img": [*self.NOW]}
        assert reasons == []

    def test_a_package_of_the_directory_of_the_image_is_known(self, tree: Path) -> None:
        """And one of the directory above it, neither of which the top directory knows."""
        searched, reasons = self.configured(
            tree,
            self.PAIR + "add_subdirectory(product)\n",
            directories={
                "product": self.PART.replace("part", "above") + "add_subdirectory(image)\n",
                "product/image": self.PART.replace("part", "here")
                + self.WRAPPER.format("here above")
                + "target_link_libraries(owner PUBLIC wrapper)\n"
                + self.CALLED,
            },
        )
        assert searched == {"img": ["img", "project", "vendor", "here", "above"]}
        assert reasons == []

    def test_each_image_has_what_is_registered_after_its_call_in_order(self, tree: Path) -> None:
        """Each the late component that it links, which has the package behind libraries that link
        each other."""
        searched, reasons = self.configured(
            tree,
            self.HAL
            + """add_library(double STATIC library.c)
add_library(group STATIC library.c)
target_include_directories(group PUBLIC dirs/group)
target_link_libraries(double PUBLIC hal group)
target_link_libraries(group PUBLIC double)
""",
            self.KEPT.replace("owner stranger", "owner"),
            self.OTHER.format("test", "stranger"),
            self.OWNER + "target_link_libraries(owner PUBLIC double)\n",
            self.STRANGER + "target_link_libraries(stranger PUBLIC group)\n",
            self.BY_HAND.format("owner", "PRIVATE", "img"),
            self.BY_HAND.format("stranger", "PRIVATE", "test"),
        )
        assert searched == {
            "img": ["img", "group", "vendor"],
            "test": ["test", "project", "group", "vendor"],
        }
        assert reasons == []

    def test_the_directories_that_cmake_adds_to_the_headers_are_no_package_s(
        self, tree: Path
    ) -> None:
        """Those in which the image is built and described, for a variable of its directory."""
        searched, reasons = self.configured(
            tree,
            self.PAIR + 'add_subdirectory("an,image")\n',
            directories={
                "an,image": "set(CMAKE_INCLUDE_CURRENT_DIR_IN_INTERFACE ON)\n" + self.CALLED
            },
        )
        assert searched == {"img": ["img", "project", "an,image", "an,image", "vendor"]}
        assert reasons == []

    def test_a_comma_in_a_directory_that_a_project_adds_to_the_headers_divides_nothing(
        self, tree: Path
    ) -> None:
        """It would divide what CMake is asked in an expression."""
        adding = 'target_include_directories(img_ddd_headers INTERFACE "/one,two")\n'
        searched = ["img", "project", "one,two", "vendor"]
        assert self.configured(tree, self.PAIR, self.CALLED, adding) == ({"img": searched}, [])


OPENS_A_COMMENT = "opens a comment /* inside"
"""The one piece of prose that turns every generated comment into a build failure.

``-Wcomment`` is in ``-Wall`` and reports ``"/*" within comment``; with ``-Werror`` beside it -
the set ``docker/compile.sh`` and ``docs/generated_artefacts.rst`` verify the generated code
with - a single description carrying it stops the build in the definition file and in every
header that repeats it. Nothing shipped carries one, so only a project written here can prove
the escape."""


@pytest.mark.needs_cmake_3_30
class TestGeneratedCommentsUnderTheVerifiedWarningSet:
    """The generated code compiled the way the repository says it verifies it."""

    def write(self, tmp_path: Path) -> None:
        described = {
            "component": {
                "name": "Store",
                "description": OPENS_A_COMMENT,
                "constants": [{"name": "STORE_CELLS", "value": 4, "description": OPENS_A_COMMENT}],
                "interface": [
                    {
                        "scope": "local",
                        "definition": {
                            "name": "StoreValue",
                            "kind": "measurement",
                            "description": OPENS_A_COMMENT,
                            "unit": OPENS_A_COMMENT,
                            "datatype": "uint8",
                            "conversion": {"kind": "identity"},
                            "volatile": False,
                        },
                    }
                ],
            }
        }
        (tmp_path / "store.ddd.json").write_text(json.dumps(described, indent=2), encoding="utf-8")
        (tmp_path / "store.c").write_text('#include "Store.h"\n', encoding="utf-8")
        (tmp_path / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.30)
project(Comments LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
if(NOT MSVC)
    add_compile_options(-Wall -Wextra -Wpedantic -Werror -Wconversion -Wshadow -Wcast-qual
                        -Wstrict-prototypes)
else()
    add_compile_options(/W4 /WX)
endif()
add_library(store STATIC store.c)
ddd_add_component(store JSON "{(tmp_path / "store.ddd.json").as_posix()}")
add_executable(img main.c)
target_link_libraries(img PRIVATE store)
ddd_generate(img
             NAME CommentDevice
             TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}")
""",
            encoding="utf-8",
        )

    def test_a_description_that_opens_a_comment_compiles(self, tmp_path: Path) -> None:
        """A description, a unit, a component and a constant, each carrying ``/*``.

        The definition file, the shared header, the types header and the component's own
        header all repeat the same prose, so the compiler answers for every template the
        examples ship rather than for the one the assertion below reads.
        """
        self.write(tmp_path)
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")
        generated = tmp_path / "build" / "ddd" / "img"
        assert "/ * inside" in (generated / "ddd_globals.c").read_text(encoding="utf-8")


class TestEveryGeneratedHeaderCompilesAlone:
    """``docker/compile.sh``'s own proof, over the projects that stress it.

    The shipped verification writes one translation unit per generated header - the header included
    twice, and nothing else - so that every header is shown to be self contained and to survive
    being included a second time. A header with nothing in it would make a translation unit with
    nothing in it, which ``-Wpedantic -Werror`` refuses
    (``ISO C forbids an empty translation unit``), and three legitimate projects would end there:
    one whose objects are all floating point, one that declares no object at all, and the layout
    example, whose plugin writes a table naming objects no include of its own declares. Compiled
    through cmake rather than by hand so that the flag set is the one every other test in this file
    uses, and so that MSVC - where the same defect is ``C4206`` - is answered for as well.
    """

    def generated(self, tmp_path: Path, project: Path) -> Path:
        """The directory ``ddd generate all`` writes ``project`` into, each a2l in it read by the
        reader of the tests."""
        output = tmp_path / "gen"
        run = subprocess.run(
            [str(DDD), "generate", "all", str(project), "-o", str(output), "-t", TEMPLATES],
            cwd=tmp_path,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"},
            capture_output=True,
            text=True,
            check=False,
        )
        assert run.returncode == 0, run.stdout + run.stderr
        read_every_a2l(output)
        return output

    def compile_alone(self, tmp_path: Path, output: Path) -> None:
        """One translation unit per generated header, beside the generated sources."""
        units = tmp_path / "units"
        units.mkdir()
        sources = sorted(output.glob("*.c"))
        headers = sorted(output.glob("*.h"))
        assert headers, "nothing was generated to compile"
        for header in headers:
            unit = units / f"tu_{header.stem}.c"
            unit.write_text(f'#include "{header.name}"\n' * 2, encoding="utf-8")
            sources.append(unit)
        listed = "\n    ".join(f'"{source.as_posix()}"' for source in sources)
        (tmp_path / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.20...3.30)
project(Alone LANGUAGES C)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
if(NOT MSVC)
    add_compile_options(-Wall -Wextra -Wpedantic -Werror -Wconversion -Wshadow -Wcast-qual
                        -Wstrict-prototypes)
else()
    add_compile_options(/W4 /WX)
endif()
add_library(alone STATIC
    {listed})
target_include_directories(alone PRIVATE "{output.as_posix()}")
""",
            encoding="utf-8",
        )
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")

    def project(self, tmp_path: Path, *includes: str) -> Path:
        description = tmp_path / "project.ddd.json"
        description.write_text(
            json.dumps({"project": {"name": "P", "includes": list(includes)}}), encoding="utf-8"
        )
        return description

    def test_a_project_whose_objects_are_all_floating_point_compiles(self, tmp_path: Path) -> None:
        """No integer datatype, so nothing asked for ``<stdint.h>`` and the types header was
        a guard around nothing - which every other generated header includes and nothing
        else, so two translation units ended there rather than one."""
        (tmp_path / "f.ddd.json").write_text(
            json.dumps(
                {
                    "component": {
                        "name": "F",
                        "interface": [declare("local", "Fx", "float32")],
                    }
                }
            ),
            encoding="utf-8",
        )
        output = self.generated(tmp_path, self.project(tmp_path, "f.ddd.json"))
        assert "#include <stdint.h>" in (output / "ddd_types.h").read_text(encoding="utf-8")
        self.compile_alone(tmp_path, output)

    def test_an_image_registering_no_component_compiles(self, tmp_path: Path) -> None:
        """The cmake module calls an empty ``includes`` list a project DDD accepts, and it
        is - an image that registers no component yet. Everything it generates was empty."""
        output = self.generated(tmp_path, self.project(tmp_path))
        assert "This project does not define any global variable" in (
            output / "ddd_globals.c"
        ).read_text(encoding="utf-8")
        self.compile_alone(tmp_path, output)

    def test_the_layout_examples_plugin_header_compiles(self, tmp_path: Path) -> None:
        """The plugin's table takes the address and the size of every stamped object and
        included no declaration of any of them, so the one artefact the example exists to
        show was the one the shipped harness could not compile."""
        shutil.copytree(LAYOUT, tmp_path / "layout")
        shutil.copytree(EXAMPLES / "plugins", tmp_path / "plugins")
        output = self.generated(tmp_path, tmp_path / "layout" / "project.ddd.json")
        assert '#include "ddd_globals.h"' in (output / "ddd_layout.h").read_text(encoding="utf-8")
        self.compile_alone(tmp_path, output)

    def test_a_table_keeping_its_counts_compiles_with_them_in_front(self, tmp_path: Path) -> None:
        """The flat declaration, its initialiser and the extern in the component header agree
        with one another under the full warning set - ``-Wconversion`` included, which is what
        a count spelled as a constant's name meets - and a static assertion pins the size the
        counts add ahead of the data. ``tests/test_point_counts.py::TestTheC`` is what checks
        the values and their order."""
        (tmp_path / "k.ddd.json").write_text(
            json.dumps({"constants": [{"name": "NX", "value": 8}]}), encoding="utf-8"
        )
        (tmp_path / "t.ddd.json").write_text(
            json.dumps(
                {
                    "component": {
                        "name": "T",
                        "interface": [
                            declare("output", "AX", "uint16", kind="axis", size="NX"),
                            declare("output", "AY", "uint16", kind="axis", size=11),
                            declare("output", "M", "uint32", kind="map", x_axis="AX", y_axis="AY"),
                        ],
                    }
                }
            ),
            encoding="utf-8",
        )
        description = tmp_path / "project.ddd.json"
        description.write_text(
            json.dumps(
                {
                    "project": {
                        "name": "P",
                        "includes": ["k.ddd.json", "t.ddd.json"],
                        "point_counts": "leading",
                    }
                }
            ),
            encoding="utf-8",
        )
        output = self.generated(tmp_path, description)
        (output / "check_counts.c").write_text(
            '#include "T.h"\n'
            '_Static_assert(sizeof M == (2 + 8 * 11) * sizeof(uint32_t), "counts ahead of M");\n'
            '_Static_assert(sizeof AX == (1 + 8) * sizeof(uint16_t), "count ahead of AX");\n',
            encoding="utf-8",
        )
        self.compile_alone(tmp_path, output)


class TestAHandWrittenProject:
    def write(self, tmp_path: Path) -> Path:
        """The layout example as shipped, its project naming ``../plugins/ddd_layout.py``."""
        shutil.copytree(LAYOUT, tmp_path / "layout")
        shutil.copytree(EXAMPLES / "plugins", tmp_path / "plugins")
        (tmp_path / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.20...3.30)
project(Hand LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_executable(img main.c)
ddd_generate(img
             PROJECT "{(tmp_path / "layout" / "project.ddd.json").as_posix()}"
             NAME Ignored
             TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"
             SCHEMA_DIRECTORY "${{CMAKE_CURRENT_BINARY_DIR}}/schemas")
""",
            encoding="utf-8",
        )
        return tmp_path / "plugins" / "ddd_layout.py"

    def test_the_projects_own_plugins_close_the_schemas_and_produce_their_artefact(
        self, tmp_path: Path
    ) -> None:
        self.write(tmp_path)
        configured = configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")
        assert (tmp_path / "build" / "ddd" / "img" / "ddd_layout.h").is_file()
        assert closed_over_layout(tmp_path / "build" / "schemas" / "ddd_component.schema.json")
        # Named, like the a2l, after the project inside the file rather than after the image.
        dictionary = tmp_path / "build" / "ddd" / "img" / "LayoutDevice.dictionary.json"
        assert json.loads(dictionary.read_text(encoding="utf-8"))["plugins"] == ["layout"]
        # The call gives NAME as well, which this mode has no use for: the name inside the
        # file is what everything is named after, and saying so is better than renaming
        # nothing in silence.
        assert not (tmp_path / "build" / "ddd" / "img" / "Ignored.a2l").exists()
        assert "NAME is ignored with PROJECT" in configured.stdout, configured.stdout

    def test_a_checkout_under_a_non_ascii_directory_builds(self, tmp_path: Path) -> None:
        """``ddd sources`` writes UTF-8 whatever the console's code page is, and the module has
        to read it as UTF-8: decoded in the code page, ``Müller`` became other characters, and
        the build asked ninja for a description at a path that does not exist. Every leg runs
        it; the windows legs are the ones whose code page is not UTF-8, in the console that
        :data:`CONSOLE` gives each cmake. The graph is asked for a file only the listing names, by
        its tail, which a drive's colon does not reach: the project file is in it whatever is
        decoded, CMake writing it from the call's own words.

        Before 3.21 CMake writes a file of the source tree there as seen from the build, which a
        path decoded otherwise is none of. On Windows it writes the graph in the code page then,
        which Ninja reads as UTF-8: no project builds under such a directory, with DDD or without,
        so what the module read is all that is looked at."""
        root = tmp_path / "Müller-project"
        root.mkdir()
        self.write(root)
        configure(root, root / "build")
        if os.name != "nt" or release() >= (3, 21):
            build(root / "build")
            assert (root / "build" / "ddd" / "img" / "ddd_layout.h").is_file()
        graph = (root / "build" / "build.ninja").read_text(encoding="utf-8", errors="replace")
        assert re.search(r"(Müller-project|\s\.\.)[\\/]layout[\\/]storage\.ddd\.json\b", graph)

    @pytest.mark.parametrize("step", ["schemas", "record"])
    def test_a_refusal_names_a_non_ascii_directory_as_the_tool_does(
        self, tmp_path: Path, step: str
    ) -> None:
        """What the tool writes on stderr is UTF-8 as well, and the two steps after the listing
        pass it on where they fail: here for a plugin that raises, and for a directory where the
        record goes. A project whose policies are those of CMake 3.31 has that by default."""
        root = tmp_path / "Müller-project"
        root.mkdir()
        plugin = self.write(root)
        if step == "schemas":
            plugin.write_text("raise RuntimeError\n", encoding="utf-8")
            words = f"ddd: plugin '{plugin.as_posix()}' failed to import"
        else:
            record = root / "build" / "ddd" / "img" / "ddd-build.json"
            record.mkdir(parents=True)
            words = f"ddd: -o names a directory, '{record.as_posix()}'"
        run = attempt(root, root / "build")
        said = " ".join((run.stdout + run.stderr).split())
        assert run.returncode != 0, said
        assert f'"{DDD.as_posix()}" (2): {words}' in said, said

    def test_an_edited_plugin_regenerates_through_the_sources(self, tmp_path: Path) -> None:
        """``ddd sources`` names the plugin, which is how the module learns to depend on it."""
        plugin = self.write(tmp_path)
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")
        header = tmp_path / "build" / "ddd" / "img" / "ddd_layout.h"
        before = header.read_text(encoding="utf-8")
        edit_plugin(plugin)
        build(tmp_path / "build")
        assert header.read_text(encoding="utf-8") != before

    def test_plugins_beside_project_is_refused(self, tmp_path: Path) -> None:
        """Two lists of plugins would be two sources of truth."""
        self.write(tmp_path)
        listing = tmp_path / "CMakeLists.txt"
        listing.write_text(
            listing.read_text(encoding="utf-8").replace(
                '/schemas")', '/schemas"\n             PLUGINS "x.py")'
            ),
            encoding="utf-8",
        )
        run = cmake(
            "-S",
            str(tmp_path),
            "-B",
            str(tmp_path / "build"),
            "-G",
            "Ninja",
            f"-DCMAKE_MAKE_PROGRAM={NINJA}",
            f"-DDDD_EXECUTABLE={DDD.as_posix()}",
            *compiler(),
            cwd=tmp_path,
        )
        assert "PLUGINS cannot be given together with PROJECT" in stopped(run)


MARKING = """from pathlib import Path

from ddd.plugins import Plugin

Path(__file__).with_name("imported").touch()
PLUGIN = Plugin(name="marking")
"""
"""A plugin whose module leaves a file beside it each time it is imported."""


@pytest.mark.needs_cmake_3_30
class TestWhatAConfigureImports:
    """Importing a plugin runs it, so the plugins page and the ``PLUGINS`` row of the build page
    say which calls of ``ddd_generate()`` do so when the build is configured, before anything is
    built. ``PLUGINS`` alone does not: the generation is the first to import them. Beside
    ``SCHEMA_DIRECTORY`` the step that writes the schemas does, and so does the ``ddd sources``
    that reads a ``PROJECT``, at each configure.

    One tree makes the three calls, each for an image of its own naming a plugin of its own, so
    that one configure answers for all three; it is configured twice, the build page saying
    *each*. No image has a component, and the one target built compiles nothing.
    ``NO_PROPAGATE_HEADERS`` is what the module asks of every call where a build has several
    images, whatever they import.
    """

    def test_a_call_that_writes_the_schemas_or_names_a_project_does(self, tmp_path: Path) -> None:
        calls = {
            "alone": 'PLUGINS "alone/marking.py"',
            "schemas": 'PLUGINS "schemas/marking.py" '
            'SCHEMA_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/written"',
            "given": 'PROJECT "given/project.ddd.json"',
        }
        for image in calls:
            (tmp_path / image).mkdir()
            (tmp_path / image / "marking.py").write_text(MARKING, encoding="utf-8")
        described = {"project": {"name": "Given", "includes": [], "plugins": ["marking.py"]}}
        (tmp_path / "given" / "project.ddd.json").write_text(json.dumps(described), "utf-8")
        (tmp_path / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.30)\n"
            "project(Marked LANGUAGES C)\n"
            f'list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")\n'
            "include(Ddd)\n"
            + "".join(
                f"add_executable({image} main.c)\n"
                f'ddd_generate({image} TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}" {call} '
                "NO_PROPAGATE_HEADERS)\n"
                for image, call in calls.items()
            ),
            encoding="utf-8",
        )

        def imported() -> set[str]:
            """The images whose plugin was imported since the last look, which takes the files
            away."""
            left = {image for image in calls if (tmp_path / image / "imported").exists()}
            for image in left:
                (tmp_path / image / "imported").unlink()
            return left

        for _ in range(2):
            configure(tmp_path, tmp_path / "build")
            assert imported() == {"schemas", "given"}
        build(tmp_path / "build", "alone_ddd_generation")
        assert "alone" in imported()


def cxx_compiler() -> list[str]:
    """``-DCMAKE_CXX_COMPILER=g++`` beside the gcc :func:`compiler` names, where it names one."""
    if shutil.which("cl") is None and (gcc := shutil.which("gcc")):
        gxx = shutil.which("g++", path=str(Path(gcc).parent))
        if gxx is not None:
            return [f"-DCMAKE_CXX_COMPILER={Path(gxx).as_posix()}"]
    return []


class TestAProjectThatEnablesNoC:
    """The definitions the templates render are C, compiled by an object library of the module's,
    which a directory with no C cannot build: under ``project(<name> LANGUAGES CXX)`` CMake
    stopped at it, unable to determine its linker language - a target of the module's named, and
    not the language the project left out. What counts is whether C is enabled in the directory
    calling ``ddd_generate``, once that directory is done: a sibling enabling it does not help
    that directory, and an ``enable_language(C)`` after the call, in it, does."""

    IMAGE = (
        "add_library(store STATIC store.cpp)\n"
        "add_executable(img main.cpp)\n"
        "target_link_libraries(img PRIVATE store)\n"
    )
    COLLECTED = (
        f'{IMAGE}ddd_add_component(store JSON "${{CMAKE_CURRENT_SOURCE_DIR}}/store.ddd.json")\n'
        f'ddd_generate(img TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}")\n'
    )
    """A component and an image in C++, generated where they are out of what the image links."""
    GIVEN = (
        f'{IMAGE}ddd_generate(img PROJECT "${{CMAKE_CURRENT_SOURCE_DIR}}/store.ddd.json"\n'
        f'             TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}")\n'
    )
    """The same, generated out of the component's description, given as the project's."""

    generations = pytest.mark.parametrize(
        "generation",
        [
            pytest.param(COLLECTED, id="collected", marks=pytest.mark.needs_cmake_3_30),
            pytest.param(GIVEN, id="given"),
        ],
    )

    def write(self, tmp_path: Path, tail: str, generating: Path) -> Path:
        """The top ``CMakeLists.txt``, a C++ project, ending with ``tail``; the component and the
        image in ``generating``, a directory of their own or the top one."""
        described = {"component": {"name": "Store", "interface": [declare("local", "Level")]}}
        generating.mkdir(parents=True, exist_ok=True)
        (generating / "store.ddd.json").write_text(json.dumps(described), encoding="utf-8")
        (generating / "main.cpp").write_text("int main() { return 0; }\n", encoding="utf-8")
        (generating / "store.cpp").write_text("int store() { return 0; }\n", encoding="utf-8")
        (tmp_path / "CMakeLists.txt").write_text(
            "cmake_minimum_required(VERSION 3.20...3.30)\n"
            "project(Cxx LANGUAGES CXX)\n"
            f'list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")\n'
            f"include(Ddd)\n{tail}",
            encoding="utf-8",
        )
        return generating

    def refusal(self, directory: Path) -> str:
        return (
            f'ddd_generate: the templates in "{TEMPLATES.as_posix()}" render C - "ddd_globals.c" '
            f"- the definitions of the image's variables, and C is not enabled in \""
            f'{directory.as_posix()}", where ddd_generate() is called. Enable it there, or in a '
            "directory above it, before that directory is done: project(<name> LANGUAGES C CXX), "
            "or enable_language(C)."
        )

    @generations
    def test_it_is_refused_naming_the_language(self, tmp_path: Path, generation: str) -> None:
        self.write(tmp_path, generation, tmp_path)
        run = attempt(tmp_path, tmp_path / "build", *cxx_compiler())
        said = " ".join((run.stdout + run.stderr).split())
        assert run.returncode != 0, said
        assert "can not determine linker language" not in said, said
        assert self.refusal(tmp_path) in said

    @generations
    def test_c_enabled_in_a_sibling_directory_alone_is_refused_too(
        self, tmp_path: Path, generation: str
    ) -> None:
        """The language CMake reads for the directory calling ``ddd_generate`` is that
        directory's own: C enabled in a sibling passed a check of the languages enabled anywhere,
        and CMake then stopped generating, missing ``CMAKE_C_COMPILE_OBJECT``."""
        (tmp_path / "clib").mkdir()
        (tmp_path / "clib" / "CMakeLists.txt").write_text(
            "enable_language(C)\nadd_library(clib STATIC clib.c)\n", encoding="utf-8"
        )
        (tmp_path / "clib" / "clib.c").write_text("int clib(void) { return 0; }\n", "utf-8")
        generating = self.write(
            tmp_path, "add_subdirectory(clib)\nadd_subdirectory(fw)\n", tmp_path / "fw"
        )
        (generating / "CMakeLists.txt").write_text(generation, encoding="utf-8")
        run = attempt(tmp_path, tmp_path / "build", *cxx_compiler())
        said = " ".join((run.stdout + run.stderr).split())
        assert run.returncode != 0, said
        assert "CMAKE_C_COMPILE_OBJECT" not in said, said
        assert self.refusal(generating) in said

    @generations
    def test_c_enabled_after_the_call_in_its_directory_builds(
        self, tmp_path: Path, generation: str
    ) -> None:
        """CMake builds the object library once the directory has C, which it reads when the
        directory is done: refused at the call, this layout was refused for nothing."""
        self.write(tmp_path, generation + "enable_language(C)\n", tmp_path)
        configure(tmp_path, tmp_path / "build", *cxx_compiler())
        build(tmp_path / "build")
        assert (tmp_path / "build" / "ddd" / "img" / "ddd_globals.c").is_file()


class TestAProjectFileReadWhenConfigured:
    """``PROJECT`` is read when the build is configured - the files it is made of, its plugins,
    its name - so it has to exist, parse and name its project by then.

    A file in the build tree is not let through as one the build might write later, nor is a file
    that does not parse: each is refused, naming the file and why it has to be there. Let through,
    the call would say it could not resolve the project *yet* and that the generation will depend
    on that file alone, as the module words it; CMake's own ``file failed to open for reading``
    would then stop the configure, or for a file that does not parse,
    ``has neither a project nor a component name``. A project that parses and that the tool cannot
    resolve all the same still falls back, as :class:`TestAPluginThatBreaksStillWatchedByTheBuild`
    shows.
    """

    def write(self, tmp_path: Path, project: str, options: str = "") -> Path:
        (tmp_path / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.20)
project(Read LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_executable(img main.c)
ddd_generate(img PROJECT "{project}" TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"{options})
""",
            encoding="utf-8",
        )
        return tmp_path

    def test_one_the_build_would_write_is_refused_naming_it(self, tmp_path: Path) -> None:
        source = self.write(tmp_path, "${CMAKE_BINARY_DIR}/later.ddd.json")
        run = attempt(source, tmp_path / "build")
        said = " ".join((run.stdout + run.stderr).split())
        assert run.returncode != 0, said
        assert "will depend on that file alone" not in said, said
        assert (
            f'ddd_generate: PROJECT names "{(tmp_path / "build" / "later.ddd.json").as_posix()}", '
            "which does not exist. The project description is read when the build is configured "
            "- the files it is made of, its plugins and its name - so it has to exist, "
            "parse and name its project by then: a file the build has yet to write is no "
            "project description."
        ) in stopped(run)

    def test_one_that_does_not_parse_is_refused_saying_so(self, tmp_path: Path) -> None:
        project = tmp_path / "project.ddd.json"
        project.write_text('{"project": {"name": "Read",', encoding="utf-8")
        source = self.write(tmp_path, project.as_posix())
        run = attempt(source, tmp_path / "build")
        said = " ".join((run.stdout + run.stderr).split())
        assert run.returncode != 0, said
        assert "will depend on that file alone" not in said, said
        assert (
            f'ddd_generate: PROJECT names "{project.as_posix()}", which does not parse as json. '
            "The project description is read when the build is configured - the files it is "
            "made of, its plugins and its name - so it has to exist, parse and name its project "
            "by then:"
        ) in stopped(run)

    def test_one_that_names_nothing_is_refused_saying_so(self, tmp_path: Path) -> None:
        """A root that parses and names no project: the a2l and the dictionary are named after that
        name, so the call cannot declare them, and refuses it, saying why. Warned of as a project
        the generation would depend on alone, it would be offered a fallback the call then does not
        take, and stop on ``has neither a project nor a component name``."""
        project = tmp_path / "project.ddd.json"
        project.write_text(json.dumps({"project": {"includes": []}}), encoding="utf-8")
        source = self.write(tmp_path, project.as_posix())
        run = attempt(source, tmp_path / "build")
        said = " ".join((run.stdout + run.stderr).split())
        assert run.returncode != 0, said
        assert "will depend on that file alone" not in said, said
        assert (
            f'ddd_generate: PROJECT names "{project.as_posix()}", which gives its project - or '
            "its component - no name. The project description is read when the build is "
            "configured - the files it is made of, its plugins and its name - so it has to exist, "
            "parse and name its project by then: the a2l and the dictionary are named after "
            "that name."
        ) in said

    def test_a_severity_naming_no_check_is_refused_in_the_tools_words(self, tmp_path: Path) -> None:
        """``ddd sources`` is asked with the call's ``SEVERITY``, and refuses one naming no check as
        the usage error it is, exit 2, where a project it cannot resolve is exit 1. Taking either
        for the second, the configure would warn of a project the generation would depend on alone,
        blaming the project, and only the record written next would give the reason. No fallback
        mends a call, so the configure stops at it, in the tool's words, as the record does."""
        project = tmp_path / "project.ddd.json"
        project.write_text(json.dumps({"project": {"name": "Read", "includes": []}}), "utf-8")
        source = self.write(tmp_path, project.as_posix(), ' SEVERITY "nosuch=info"')
        run = attempt(source, tmp_path / "build")
        said = " ".join((run.stdout + run.stderr).split())
        assert run.returncode != 0, said
        assert "will depend on that file alone" not in said, said
        assert (
            f'ddd_generate: cannot list the sources of "{project.as_posix()}" using '
            f"\"{DDD.as_posix()}\" (2): ddd: unknown check 'nosuch'"
        ) in said


COLLECTED = """{
  "project": {
    "name": "Kept",
    "description": "Collected from the link closure of %s by ddd_generate()",
    "plugins": [],
    "includes": [
      "%s"
    ]
  }
}
"""
"""A collected description as the module writes it, of an image that links one component."""


@pytest.mark.needs_cmake_3_30
class TestAFileInThePlaceOfTheCollectedDescription:
    """In the collected mode the module writes the project description at every configure, over the
    one an earlier configure collected there, and over nothing else.

    ``OUTPUT_DIRECTORY`` may be a directory of the source tree, where ``<NAME>.ddd.json`` may be a
    file somebody wrote - the project given with ``PROJECT`` until the keyword was dropped, say. It
    was written over without a word: what it said beside its includes was gone, and nothing told.
    One tree for the class, configured once, and each test puts its own file there.
    """

    @pytest.fixture(scope="class")
    @staticmethod
    def tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
        """The tree, configured once: a component in the source tree, and an image linking it. Its
        directory is spelled like a pattern, the place being looked at with a glob, and with a
        letter outside ASCII, since the module passes on what the tool says of it."""
        root = tmp_path_factory.mktemp("in_the_way") / "prü[1]"
        root.mkdir()
        described = {"component": {"name": "Store", "interface": [declare("local", "Level")]}}
        (root / "store.ddd.json").write_text(json.dumps(described), encoding="utf-8")
        (root / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (root / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.30)
project(InTheWay LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_library(store INTERFACE)
ddd_add_component(store JSON store.ddd.json)
add_executable(img main.c)
target_link_libraries(img PRIVATE store)
ddd_generate(img ${{CALL}} TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}")
""",
            encoding="utf-8",
        )
        configure(root, root / "build")
        return root

    @staticmethod
    def call(out: Path, *options: str) -> str:
        """The keywords of the call: those given, or else the ones that collect into ``out``."""
        return "-DCALL=" + ";".join(options or ("NAME", "Kept", "OUTPUT_DIRECTORY", out.as_posix()))

    @staticmethod
    def refusal(place: Path) -> str:
        return (
            f'ddd_generate: the project description collected for "img" goes into '
            f'"{place.as_posix()}", and the file there does not read as one that this module '
            "collected: writing the description would lose it. Name the file with PROJECT if the "
            "image is generated from it, give the image an OUTPUT_DIRECTORY of its own, or delete "
            "the file if nobody needs it."
        )

    @staticmethod
    def given_refusal(place: Path) -> str:
        record = place.with_name("ddd-build.json").as_posix()
        return (
            f'ddd_generate: the project description collected for "img" goes into '
            f'"{place.as_posix()}", and "{record}" says that a build with this OUTPUT_DIRECTORY '
            "was given that file with PROJECT: writing the description could lose what somebody "
            "changed in it. Name the file with PROJECT here too, give the image an "
            "OUTPUT_DIRECTORY of its own, or, if no build with this one is given the file any "
            f'more, delete "{record}".'
        )

    def stops(self, tree: Path, call: str, refusal: str) -> None:
        """The configure stops on the whole refusal, and on nothing else."""
        said = stopped(attempt(tree, tree / "build", call))
        assert refusal in said, said
        assert "CMake Error" not in said, said

    def test_the_module_writes_what_these_tests_take_for_its_own(self, tree: Path) -> None:
        place = tree / "Kept.ddd.json"
        place.unlink(missing_ok=True)
        configure(tree, tree / "build", self.call(tree))
        ours = COLLECTED % ("img", (tree / "store.ddd.json").as_posix())
        assert place.read_text(encoding="utf-8").split() == ours.split()

    @pytest.mark.parametrize(
        "written",
        [
            pytest.param(
                '{"project": {"name": "Kept", "point_counts": "leading", "includes": []}}',
                id="a project written by hand",
            ),
            pytest.param(
                COLLECTED.replace('"plugins": []', '"point_counts": "leading"') % ("img", "a"),
                id="a collected one completed by hand",
            ),
            pytest.param(
                COLLECTED.replace("Collected from", "Edited. Collected from") % ("img", "a"),
                id="a collected one described by hand",
            ),
            pytest.param(
                COLLECTED.replace("ddd_generate()", "ddd_generate(), then edited") % ("img", "a"),
                id="a collected one whose description goes on",
            ),
            pytest.param('{"component": {"name": "Store"}}', id="a component"),
            pytest.param(
                '{"units": [], ' + COLLECTED[1:] % ("img", "a"), id="two documents in one"
            ),
            pytest.param('{"project": {"name": "Kept",', id="no json"),
            pytest.param(
                COLLECTED.replace('      "%s"\n', '<<<<<<< ours\n      "%s"\n') % ("img", "a"),
                id="a collected one that a merge left in conflict",
            ),
        ],
    )
    def test_a_file_somebody_wrote_stops_the_configure_and_is_kept(
        self, tree: Path, written: str
    ) -> None:
        place = tree / "Kept.ddd.json"
        place.write_text(written, encoding="utf-8")
        self.stops(tree, self.call(tree), self.refusal(place))
        assert place.read_text(encoding="utf-8") == written

    @pytest.mark.parametrize("closed", ["the file", "its directory"])
    def test_a_file_that_cannot_be_read_or_listed_is_kept(
        self, tree: Path, tmp_path: Path, closed: str
    ) -> None:
        """CMake's ``EXISTS`` is false of a file nobody may read, and its glob finds none in a
        directory nobody may list: looking with one of the two alone finds no file there. Where a
        mode stops neither, the file is refused for what it holds."""
        place = tmp_path / "Kept.ddd.json"
        place.write_text("mine", encoding="utf-8")
        shut, mode = (place, 0) if closed == "the file" else (tmp_path, 0o300)
        before = shut.stat().st_mode
        shut.chmod(mode)
        try:
            self.stops(tree, self.call(tmp_path), self.refusal(place))
        finally:
            shut.chmod(before)
        assert place.read_text(encoding="utf-8") == "mine"

    def test_a_link_is_kept_whether_it_leads_to_a_directory_or_nowhere(self, tree: Path) -> None:
        """The module makes none, so somebody did, and wants it back, also once what it leads to is
        there again. Nothing is read of either, the second being no file at all."""
        place = tree / "Kept.ddd.json"
        place.unlink(missing_ok=True)
        led_to = tree / "led-to"
        led_to.mkdir()
        directory_link(place, led_to)
        try:
            self.stops(tree, self.call(tree), self.refusal(place))
            led_to.rmdir()
            self.stops(tree, self.call(tree), self.refusal(place))
            led_to.mkdir()
            assert place.is_dir()
        finally:
            place.unlink()

    @pytest.mark.parametrize("way", ["PROJECT", "OUTPUT_DIRECTORY", "delete it"])
    def test_each_way_out_that_the_refusal_names_configures(self, tree: Path, way: str) -> None:
        place = tree / "Kept.ddd.json"
        written = '{"project": {"name": "Kept", "includes": ["store.ddd.json"]}}'
        place.write_text(written, encoding="utf-8")
        assert attempt(tree, tree / "build", self.call(tree)).returncode != 0
        mended = {
            "PROJECT": self.call(
                tree, "OUTPUT_DIRECTORY", tree.as_posix(), "PROJECT", place.as_posix()
            ),
            "OUTPUT_DIRECTORY": self.call(
                tree, "NAME", "Kept", "OUTPUT_DIRECTORY", (tree / "own").as_posix()
            ),
            "delete it": self.call(tree),
        }
        if way == "delete it":
            place.unlink()
        configure(tree, tree / "build", mended[way])
        if way != "delete it":
            assert place.read_text(encoding="utf-8") == written

    @pytest.mark.parametrize(
        "written",
        [
            pytest.param(
                COLLECTED % ("img", "/another/tree/a.ddd.json"), id="another build tree's"
            ),
            pytest.param(COLLECTED % ("firmware.elf", "a.ddd.json"), id="another image's"),
            pytest.param(
                COLLECTED.replace('    "plugins": [],\n', "") % ("img", "a.ddd.json"),
                id="that of a release up to 0.8.0, which names no plugins",
            ),
        ],
    )
    def test_a_collected_description_is_written_again(self, tree: Path, written: str) -> None:
        """One under version control, or left by the image before it was renamed or by the release
        before an upgrade: the module wrote it, and writes it again. A record that says a file was
        given to the build, and names another, says nothing of this one."""
        place, other = tree / "Kept.ddd.json", tree / "Other.ddd.json"
        other.write_text('{"project": {"name": "Kept", "includes": []}}', encoding="utf-8")
        given = self.call(tree, "OUTPUT_DIRECTORY", tree.as_posix(), "PROJECT", other.as_posix())
        configure(tree, tree / "build", given)
        place.write_text(written, encoding="utf-8")
        configure(tree, tree / "build", self.call(tree))
        ours = COLLECTED % ("img", (tree / "store.ddd.json").as_posix())
        assert place.read_text(encoding="utf-8").split() == ours.split()

    def test_an_empty_file_is_written_over(self, tree: Path) -> None:
        """A configure that finds the disk full leaves one, and says nothing: it holds nothing that
        the next one could lose."""
        place = tree / "Kept.ddd.json"
        place.write_bytes(b"")
        configure(tree, tree / "build", self.call(tree))
        ours = COLLECTED % ("img", (tree / "store.ddd.json").as_posix())
        assert place.read_text(encoding="utf-8").split() == ours.split()

    @pytest.mark.parametrize("mistyped", ["house\\layout", 'house"layout'])
    def test_one_naming_a_plugin_that_was_mistyped_is_written_again(
        self, tree: Path, tmp_path: Path, mistyped: str
    ) -> None:
        """The description names the plugin as it was typed, a character of json's own among it, so
        that it reads as the module's once the name is mended."""
        place = tmp_path / "Kept.ddd.json"
        call = ("NAME", "Kept", "OUTPUT_DIRECTORY", tmp_path.as_posix(), "PLUGINS")
        for plugin in (mistyped, "house.layout"):
            configure(tree, tree / "build", self.call(tree, *call, plugin))
            written = json.loads(place.read_text(encoding="utf-8"))
            assert written["project"]["plugins"] == [plugin]

    def test_one_with_no_record_beside_it_is_written_again(
        self, tree: Path, tmp_path: Path
    ) -> None:
        """As a clone has it, where the descriptions are under version control and the record of a
        build is not."""
        place = tmp_path / "Kept.ddd.json"
        place.write_text(COLLECTED % ("img", "/another/tree/a.ddd.json"), encoding="utf-8")
        configure(tree, tree / "build", self.call(tmp_path))
        ours = COLLECTED % ("img", (tree / "store.ddd.json").as_posix())
        assert place.read_text(encoding="utf-8").split() == ours.split()

    @pytest.mark.parametrize("linked", ["never", "all along", "since"])
    def test_a_collected_description_given_to_the_build_is_kept(
        self, tree: Path, tmp_path: Path, linked: str
    ) -> None:
        """Copied from a collected one and given with ``PROJECT``, it is somebody's from then on,
        though it still says what it was: the record beside it says it was given to the build,
        which is what lets ``ddd gui`` edit it. The record spells it as the tool resolved it, and
        the call as somebody typed it, so the two differ where its directory is a link, and where it
        has become one, the directory being elsewhere now."""
        out, elsewhere = tmp_path / "out", tmp_path / "elsewhere"
        if linked == "all along":
            elsewhere.mkdir()
            directory_link(out, elsewhere)
        else:
            out.mkdir()
        place = out / "Kept.ddd.json"
        written = COLLECTED % ("img", (tree / "store.ddd.json").as_posix())
        place.write_text(written, encoding="utf-8")
        given = self.call(tree, "OUTPUT_DIRECTORY", out.as_posix(), "PROJECT", place.as_posix())
        configure(tree, tree / "build", given)
        if linked == "since":
            out.rename(elsewhere)
            directory_link(out, elsewhere)
        self.stops(tree, self.call(out), self.given_refusal(place))
        assert place.read_text(encoding="utf-8") == written

    def test_so_is_one_on_a_drive_that_stands_for_a_directory(
        self, tree: Path, tmp_path: Path
    ) -> None:
        """The record names the directory, and the call the drive, which cmake takes for another
        place."""
        project = tmp_path / "project"
        (project / "out").mkdir(parents=True)
        with directory_drive(project) as drive:
            place = drive / "out" / "Kept.ddd.json"
            written = COLLECTED % ("img", (tree / "store.ddd.json").as_posix())
            place.write_text(written, encoding="utf-8")
            out = ("OUTPUT_DIRECTORY", place.parent.as_posix())
            configure(tree, tree / "build", self.call(tree, *out, "PROJECT", place.as_posix()))
            self.stops(tree, self.call(place.parent), self.given_refusal(place))
            assert place.read_text(encoding="utf-8") == written

    def test_so_is_one_that_the_call_spells_in_another_case(
        self, tree: Path, tmp_path: Path
    ) -> None:
        """On a disk that takes the two for one file. Another file on any other, and written."""
        out, spelled = tmp_path / "out", tmp_path / "OUT"
        out.mkdir()
        place = out / "Kept.ddd.json"
        written = COLLECTED % ("img", (tree / "store.ddd.json").as_posix())
        place.write_text(written, encoding="utf-8")
        given = self.call(tree, "OUTPUT_DIRECTORY", out.as_posix(), "PROJECT", place.as_posix())
        configure(tree, tree / "build", given)
        if spelled.exists():
            self.stops(tree, self.call(spelled), self.given_refusal(spelled / place.name))
        else:
            configure(tree, tree / "build", self.call(spelled))
            assert (spelled / place.name).is_file()
        assert place.read_text(encoding="utf-8") == written

    def test_so_is_one_that_the_tool_cannot_tell_of(self, tree: Path, tmp_path: Path) -> None:
        """The record and the call spell it in two ways here, and the tool, which is asked where
        each of them leads, fails: there is a directory where it is to put the answer. The file may
        be the one that was given, so the configure stops, on what the tool says."""
        out, elsewhere = tmp_path / "out", tmp_path / "elsewhere"
        elsewhere.mkdir()
        directory_link(out, elsewhere)
        place = out / "Kept.ddd.json"
        written = COLLECTED % ("img", (tree / "store.ddd.json").as_posix())
        place.write_text(written, encoding="utf-8")
        given = self.call(tree, "OUTPUT_DIRECTORY", out.as_posix(), "PROJECT", place.as_posix())
        configure(tree, tree / "build", given)
        answer = tree / "build" / "ddd-resolved.json"
        answer.mkdir()
        try:
            self.stops(
                tree,
                self.call(out),
                f'ddd_generate: cannot tell where "{(elsewhere / place.name).as_posix()}" leads '
                f'using "{DDD.as_posix()}" (2): ddd: -o names a directory, '
                f"'{answer.as_posix()}'; give it a file to write",
            )
        finally:
            answer.rmdir()
        assert place.read_text(encoding="utf-8") == written

    def test_a_record_that_names_the_same_file_elsewhere_says_nothing_of_this_one(
        self, tree: Path, tmp_path: Path
    ) -> None:
        """A directory copied whole, as a build tree is: the record in the copy names the first
        one's description, which is there still, or no longer. Nor does one that names none. And
        what the module asks the tool for this leaves no file in the build directory."""
        first, copy = tmp_path / "first", tmp_path / "copy"
        first.mkdir()
        written = COLLECTED % ("img", (tree / "store.ddd.json").as_posix())
        (first / "Kept.ddd.json").write_text(written, encoding="utf-8")
        out = ("OUTPUT_DIRECTORY", first.as_posix())
        project = ("PROJECT", (first / "Kept.ddd.json").as_posix())
        configure(tree, tree / "build", self.call(tree, *out, *project))
        shutil.copytree(first, copy)
        record = (first / "ddd-build.json").read_text(encoding="utf-8")
        for named in ("one that is there", "one that is gone", "none"):
            if named == "one that is gone":
                (first / "Kept.ddd.json").unlink()
            if named == "none":
                record = json.dumps(json.loads(record) | {"project": ""})
            (copy / "ddd-build.json").write_text(record, encoding="utf-8")
            configure(tree, tree / "build", self.call(copy))
            # CMake writes this one where the environment asks for it.
            left = {path.name for path in (tree / "build").glob("*.json")}
            assert left <= {"compile_commands.json"}

    @pytest.mark.parametrize("way", ["PROJECT", "OUTPUT_DIRECTORY", "delete the record"])
    def test_each_way_out_that_this_refusal_names_configures(
        self, tree: Path, tmp_path: Path, way: str
    ) -> None:
        """One build collects into a directory, and another with the same is given what the first
        collected, as a release build may be. The first writes the description again once the other
        has a directory of its own and the record that it left is gone, configured after it too."""
        place, own = tmp_path / "Kept.ddd.json", (tmp_path / "own").as_posix()

        def given(out: str) -> str:
            return self.call(tree, "PROJECT", place.as_posix(), "OUTPUT_DIRECTORY", out)

        collects = self.call(tmp_path)
        configure(tree, tree / "build", collects)
        configure(tree, tree / "other", given(tmp_path.as_posix()))
        self.stops(tree, collects, self.given_refusal(place))
        if way == "PROJECT":
            configure(tree, tree / "build", given(tmp_path.as_posix()))
        elif way == "OUTPUT_DIRECTORY":
            configure(tree, tree / "build", self.call(tmp_path / "own"))
        else:
            place.with_name("ddd-build.json").unlink()
            for _ in range(2):
                configure(tree, tree / "build", collects)
                configure(tree, tree / "other", given(own))


@pytest.mark.needs_cmake_3_30
class TestTheDictionary:
    """The build writes the resolved dictionary beside what it generated out of it.

    The first two share a configure and a build: they ask two questions of one tree, and this
    file pays for a tree in seconds. The three below have their own, because each wants a
    different call - one without the dictionary, one whose description is edited after the
    build, one with a severity override.
    """

    @pytest.fixture(scope="class")
    @staticmethod
    def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str, str]:
        """The tree, what configure printed, and what the first build said."""
        source = tmp_path_factory.mktemp("dictionary")
        TestTheDictionary().write(source)
        configured = configure(source, source / "build")
        return source, configured.stdout, build(source / "build")

    def write(self, tmp_path: Path, options: str = "") -> Path:
        """One component collected into an image, which prints where its dictionary goes."""
        description = tmp_path / "store.ddd.json"
        described = {"component": {"name": "Store", "interface": [declare("output", "Level")]}}
        description.write_text(json.dumps(described, indent=2), encoding="utf-8")
        (tmp_path / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "store.c").write_text("int store(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.30)
project(Dictionary LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_library(store STATIC store.c)
ddd_add_component(store JSON "{description.as_posix()}")
add_executable(img main.c)
target_link_libraries(img PRIVATE store)
ddd_generate(img
             NAME StoreDevice
             TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"{options})
get_target_property(dictionary img DDD_DICTIONARY)
message(STATUS "DDD_DICTIONARY=${{dictionary}}")
""",
            encoding="utf-8",
        )
        return description

    def test_it_is_what_the_collected_project_dumps_where_the_property_says(
        self, built: tuple[Path, str, str]
    ) -> None:
        source, configured, _ = built
        generated = source / "build" / "ddd" / "img"
        printed = re.search(r"DDD_DICTIONARY=(.*)", configured)
        assert printed is not None, configured
        assert Path(printed.group(1).strip()) == generated / "StoreDevice.dictionary.json"
        # From outside the build directory the step runs in: the dictionary may not depend on
        # where the tool was started, so a dump from anywhere is the one the build wrote.
        dumped = subprocess.run(
            [str(DDD), "dump", str(generated / "StoreDevice.ddd.json")],
            cwd=source,
            env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"},
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        assert dumped.returncode == 0, dumped.stderr
        written = (generated / "StoreDevice.dictionary.json").read_text(encoding="utf-8")
        assert written == dumped.stdout

    def test_a_finding_is_reported_once(self, built: tuple[Path, str, str]) -> None:
        """The dictionary comes out of the generation's own run, so the build log carries each
        finding once, rather than once for every command that analysed the project."""
        output = built[2]
        assert output.count("warning[unused-output]") == 1, output

    def test_no_dictionary_leaves_out_the_file_and_the_property(self, tmp_path: Path) -> None:
        self.write(tmp_path, options="\n             NO_DICTIONARY")
        configured = configure(tmp_path, tmp_path / "build")
        assert "DDD_DICTIONARY=dictionary-NOTFOUND" in configured.stdout
        build(tmp_path / "build")
        generated = tmp_path / "build" / "ddd" / "img"
        assert (generated / "ddd_globals.c").is_file()
        assert not (generated / "StoreDevice.dictionary.json").exists()

    def test_a_run_that_fails_its_checks_keeps_the_last_dictionary(self, tmp_path: Path) -> None:
        """The dictionary is written with the artefacts or not at all: a failing run leaves it
        describing the artefacts that are still beside it.

        A dump of its own beside the generation would not guarantee that - a finding of the
        analysis stops no dump - so this holds because the generation writes it.
        """
        description = self.write(tmp_path)
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")
        dictionary = tmp_path / "build" / "ddd" / "img" / "StoreDevice.dictionary.json"
        before = dictionary.read_bytes()
        add_an_unproduced_input(description)
        run = cmake("--build", str(tmp_path / "build"), cwd=tmp_path / "build")
        assert run.returncode != 0, run.stdout + run.stderr
        assert "missing-producer" in run.stdout + run.stderr
        assert dictionary.read_bytes() == before

    def test_severity_reaches_the_dictionary_as_it_reaches_the_artefacts(
        self, tmp_path: Path
    ) -> None:
        """An error relaxed with ``SEVERITY`` lets the generation through, dictionary included:
        whatever writes the dictionary has to apply the policy the build was given."""
        description = self.write(
            tmp_path, options='\n             SEVERITY "missing-producer=warning"'
        )
        add_an_unproduced_input(description)
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")
        dictionary = tmp_path / "build" / "ddd" / "img" / "StoreDevice.dictionary.json"
        objects = json.loads(dictionary.read_text(encoding="utf-8"))["objects"]
        assert "Unproduced" in {entry["name"] for entry in objects}


@pytest.mark.needs_cmake_3_30
class TestTheDocumentedAddressMapRecipe:
    """The build page's address map recipe, run: one build, what the a2l ends up with, and the
    build after it.

    Every build after the first succeeds. The recipe extracts every defined symbol of the image, and
    an address outside ``0 .. 0xFFFFFFFF`` is refused only when DDD knows the symbol - or on a 64
    bit host the hundred entries of the c runtime above 4 GB would stop the generation with a usage
    error, and the a2l would keep ``ECU_ADDRESS 0x00000000`` for ever. Only the symbols the a2l
    states an address for are weighed.

    Two adaptations, both of them the page's own subject. The image is linked at a base a 32 bit
    ``ECU_ADDRESS`` can hold, because this host would otherwise place *DDD's own* variables above 4
    GB, which is not a thing the tool can do anything about - "what a host build of an embedded
    project runs into first". And ``address-missing`` is lowered to ``info`` rather than left to
    ``STRICT``, because this project has an object a symbol lister cannot answer for: a structure
    member, addressed under its access path, which the page says a project adds itself. The one a
    condition compiled out of the image needs no lowering: it is left out of the a2l and said at
    ``info``, and this build, strict as it is, is not stopped by it.
    """

    def write(self, tmp_path: Path) -> Path:
        source = example_project(tmp_path)
        before, step = address_map_recipe("firmware.elf")
        (source / "cmake").mkdir()
        (source / "cmake" / "AddressMap.cmake").write_text(
            documented_block("# cmake/AddressMap.cmake"), encoding="utf-8"
        )
        listing = source / "CMakeLists.txt"
        text = listing.read_text(encoding="utf-8")
        schemas = 'SCHEMA_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/schemas")'
        assert schemas in text
        text = text.replace(
            "ddd_generate(firmware.elf", before + "ddd_generate(firmware.elf"
        ).replace(
            schemas,
            schemas[:-1] + '\n             ADDRESS_MAP "${address_map}"'
            '\n             STRICT\n             SEVERITY "address-missing=info")',
        )
        text += "\n" + step + "\n" + based_low("firmware.elf")
        listing.write_text(text, encoding="utf-8")
        return source

    def test_one_build_gives_the_addresses_and_the_next_has_nothing_to_do(
        self, tmp_path: Path
    ) -> None:
        source = self.write(tmp_path)
        configure(source, tmp_path / "build")
        generated = tmp_path / "build" / "ddd" / "firmware.elf"

        output = build(tmp_path / "build")
        extracted = json.loads((generated / "addresses.json").read_text(encoding="utf-8"))
        assert "ValueA" in extracted, "the step extracts the symbols of the image"
        assert any(name.startswith("_") for name in extracted), "the c runtime's among them"
        assert "Reading the addresses of the a2l out of the address map of firmware.elf" in output
        assert "address-missing" in output, "the member a symbol lister cannot answer for"
        assert "info[condition-left-out]" in output, "ValueG, which the image is built without"
        a2l = read_a2l(generated / "DemoDevice.a2l")
        assert "ValueG" not in a2l
        assert f"ECU_ADDRESS 0x{int(extracted['ValueA'], 16):08X}" in a2l

        # "nothing is extracted, read, compiled or linked again" - the page's own sentence
        # about the build after it.
        assert "no work to do" in build(tmp_path / "build")

    def test_two_file_local_statics_of_one_name_do_not_collide(self, tmp_path: Path) -> None:
        """Two translation units, each with its own ``static int cntr_50ms_decimate_5``. Without
        ``--extern-only`` the listing carries both under the same name, and ``load_address_map``
        refuses a symbol named twice with two addresses; kept to global symbols only, the file-local
        statics never reach the map."""
        source = self.write(tmp_path)
        for suffix, function in (("a", "bump_a"), ("b", "bump_b")):
            (source / f"statics_{suffix}.c").write_text(
                "static int cntr_50ms_decimate_5 = 1;\n"
                "\n"
                f"int {function}(void)\n"
                "{\n"
                "    return cntr_50ms_decimate_5++;\n"
                "}\n",
                encoding="utf-8",
            )
        listing = source / "CMakeLists.txt"
        text = listing.read_text(encoding="utf-8")
        marker = "add_executable(firmware.elf main.c)"
        assert marker in text
        text = text.replace(
            marker, marker + "\ntarget_sources(firmware.elf PRIVATE statics_a.c statics_b.c)"
        )
        listing.write_text(text, encoding="utf-8")

        configure(source, tmp_path / "build")
        # One build links, extracts the map and reads it: a symbol named twice would fail the read.
        build(tmp_path / "build")
        generated = tmp_path / "build" / "ddd" / "firmware.elf"
        extracted = json.loads((generated / "addresses.json").read_text(encoding="utf-8"))
        assert "cntr_50ms_decimate_5" not in extracted


NOT_ELF = "is not an ELF image this tool can read: Magic number does not match"
"""How DDD's reader refuses an image that is not ELF, a PE file included: the first four bytes
are where it stops."""

PRE_LINK = (
    "ddd_globals.c",
    "ddd_globals.h",
    "ddd_types.h",
    "Engine.h",
    "AddressFixture.dictionary.json",
)
"""What the run before the link writes into the directory the a2l is written into after it."""


def oracle(image: Path) -> dict[str, int]:
    """Where the toolchain put every symbol the a2l carries: ``nm``'s address of its variable,
    plus the compiler's own ``offsetof`` of it, which ``oracle.c`` compiled into the image - read
    back as the address fixtures read theirs, and never through DDD's reader."""
    carried = json.loads(SYMBOLS.read_text(encoding="utf-8"))["addressed"]
    found = addresses_of(image)
    offsets = zip(carried, oracle_of(image, sys.byteorder), strict=True)
    return {symbol: found[root_of(symbol)] + offset for symbol, offset in offsets}


@dataclass(frozen=True)
class Built:
    """One build of the class below, and what it left behind."""

    code: int
    output: str
    a2l: str
    """The a2l once the build was over, or nothing where there was none."""

    oracle: dict[str, int]
    """What the toolchain says of the image the build linked, where it linked ELF."""

    written: dict[str, int | None]
    """When each file of the run before the link was last written, or None where it is gone."""


@dataclass(frozen=True)
class FromTheImage:
    """What one configure and the builds after it left behind, for the class below."""

    configured: str
    generated: Path
    elf: bool
    builds: list[Built]
    """The first build, the same again, one after an edit that relinks the image, and one after
    a description edit the c does not see - or the first alone, where the image is not ELF."""

    def linked_elf(self) -> bool:
        """Whether the host's toolchain linked an ELF image, which is what DDD reads.

        MinGW's gcc, which the windows cells build with, links PE: there the step after the
        link refuses the image in the reader's words and the build stops with no a2l, which is
        asserted here before answering no - so that a test with nothing more to ask of such a
        host has still checked what it gets."""
        if self.elf:
            return True
        (first,) = self.builds
        assert first.code != 0, first.output
        assert NOT_ELF in first.output, first.output
        assert first.a2l == ""
        return False


class TestAddressesFromTheImage:
    """``ADDRESSES_FROM_IMAGE``: the a2l written once the image is linked, out of that image.

    One configure and four builds of one tree, the class fixture's story: the build that gives
    the whole a2l, the same build again, one after an edit that relinks the image, and one after
    a description edit that reaches the a2l and none of the c. The project is the address
    fixtures' - bitfields before value members, arrays of structures in one and two dimensions -
    built by the host's toolchain into an image that also carries ``oracle.c``, so that what the
    toolchain says of every symbol is read back out of the very image the a2l was read from.

    That needs a host whose toolchain links ELF, as every linux cell's does. MinGW's gcc, which
    the windows cells build with, links PE, which DDD does not read: what a build gets there is
    the step after the link refusing the image in the reader's words, and that is what each test
    asserts there instead (``FromTheImage.linked_elf``) - a test that skipped would report
    success without having run.
    """

    def write(self, source: Path, options: str = "", tail: str = "") -> None:
        """The address fixtures' project and oracle, and an image of them both."""
        shutil.copytree(PROJECT.parent, source / "project")
        shutil.copy(ORACLE, source / "oracle.c")
        (source / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (source / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.20...3.30)
project(FromImage LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_executable(img main.c oracle.c)
ddd_generate(img
             PROJECT "${{CMAKE_CURRENT_SOURCE_DIR}}/project/project.ddd.json"
             TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"
             ADDRESSES_FROM_IMAGE{options})
{tail}
get_target_property(a2l img DDD_A2L)
message(STATUS "DDD_A2L=${{a2l}}")
""",
            encoding="utf-8",
        )

    @staticmethod
    def image(build_dir: Path) -> Path:
        return build_dir / ("img.exe" if os.name == "nt" else "img")

    @pytest.fixture(scope="class")
    @staticmethod
    def story(tmp_path_factory: pytest.TempPathFactory) -> FromTheImage:
        """One story, told once: build, build again, relink, edit a description."""
        source = tmp_path_factory.mktemp("from-image")
        TestAddressesFromTheImage().write(source)
        build_dir = source / "build"
        # With debug information, which the image has to carry and an empty build type omits.
        configured = configure(source, build_dir, "-DCMAKE_BUILD_TYPE=RelWithDebInfo")
        generated = build_dir / "ddd" / "img"
        image = TestAddressesFromTheImage.image(build_dir)

        def built() -> Built:
            run = cmake("--build", str(build_dir), cwd=build_dir)
            a2l = generated / "AddressFixture.a2l"
            paths = [generated / name for name in PRE_LINK]
            return Built(
                code=run.returncode,
                output=run.stdout + run.stderr,
                a2l=read_a2l(a2l) if a2l.exists() else "",
                oracle=oracle(image) if image.read_bytes()[:4] == b"\x7fELF" else {},
                written={
                    path.name: path.stat().st_mtime_ns if path.exists() else None for path in paths
                },
            )

        builds = [built()]
        elf = image.read_bytes()[:4] == b"\x7fELF"
        if elf:
            builds.append(built())
            # An initialised array more: the image relinks, and what follows it moves.
            (source / "main.c").write_text(
                "int Padding[64] = {1};\n\nint main(void) { return Padding[0]; }\n",
                encoding="utf-8",
            )
            builds.append(built())
            types = source / "project" / "types.ddd.json"
            text = types.read_text(encoding="utf-8")
            assert text.count('"factor": 0.1,') == 1, "Temperature_t's factor is no longer 0.1"
            types.write_text(text.replace('"factor": 0.1,', '"factor": 0.2,'), encoding="utf-8")
            builds.append(built())
        return FromTheImage(configured.stdout, generated, elf, builds)

    def test_one_build_gives_the_a2l_the_toolchain_gives(self, story: FromTheImage) -> None:
        """Every symbol at ``nm``'s address of its variable plus the compiler's own
        ``offsetof``, the value members after bitfields and the elements of ``Grid`` included:
        no map to extract, no second build to read it."""
        if not story.linked_elf():
            return
        first = story.builds[0]
        assert first.code == 0, first.output
        assert a2l_addresses(first.a2l) == first.oracle
        assert len(first.oracle) == 46

    def test_the_a2l_property_names_the_file_the_step_writes(self, story: FromTheImage) -> None:
        """Unchanged: what a step installing or publishing the a2l reads."""
        printed = re.search(r"DDD_A2L=(.*)", story.configured)
        assert printed is not None, story.configured
        assert Path(printed.group(1).strip()) == story.generated / "AddressFixture.a2l"

    def test_a_second_build_runs_no_step(self, story: FromTheImage) -> None:
        if not story.linked_elf():
            return
        assert "ninja: no work to do." in story.builds[1].output

    def test_a_relink_reads_the_addresses_again(self, story: FromTheImage) -> None:
        """``main.c`` gains an initialised array, which the linker places before the definition
        file's variables without an initial value: they move, and the a2l says where to, as the
        toolchain does."""
        if not story.linked_elf():
            return
        first, _, relinked, _ = story.builds
        assert "Reading the addresses of the a2l out of img" in relinked.output
        assert relinked.oracle != first.oracle
        assert a2l_addresses(relinked.a2l) == relinked.oracle

    def test_the_step_after_the_link_leaves_what_the_step_before_it_wrote(
        self, story: FromTheImage
    ) -> None:
        """The a2l is written into the directory the run before the link wrote the c, the headers
        and the dictionary into, and the relink's step leaves every one of them as it is - not
        rewritten, not taken back - so nothing is compiled again."""
        if not story.linked_elf():
            return
        first, _, relinked, _ = story.builds
        assert None not in first.written.values()
        assert relinked.written == first.written
        assert "ddd_globals.c" not in relinked.output

    def test_a_description_the_a2l_reads_reruns_the_step_without_a_relink(
        self, story: FromTheImage
    ) -> None:
        """A conversion's factor reaches the a2l and none of the c: the c is left as it was, so
        nothing compiles or links, and the step reads the image again all the same. It updates
        the a2l rather than creating it: the run before the link, which the factor reran for
        the dictionary, left the a2l the step had written where it was."""
        if not story.linked_elf():
            return
        redescribed = story.builds[3]
        assert "Reading the addresses of the a2l out of img" in redescribed.output
        a2l = (story.generated / "AddressFixture.a2l").as_posix()
        assert f"wrote       {a2l} (updated)\n" in redescribed.output
        assert "Linking" not in redescribed.output
        assert "      COEFFS 0 1 40 0 0 0.2\n" in redescribed.a2l

    @pytest.mark.parametrize(
        ("keyword", "said"),
        [
            pytest.param(
                'ADDRESS_MAP "${CMAKE_CURRENT_BINARY_DIR}/map.json"',
                "ddd_generate: ADDRESSES_FROM_IMAGE cannot be given together with ADDRESS_MAP: "
                "the a2l takes its addresses from one of the two.",
                id="ADDRESS_MAP",
            ),
            pytest.param(
                "NO_A2L",
                "ddd_generate: ADDRESSES_FROM_IMAGE cannot be given together with NO_A2L: the "
                "addresses it reads out of the image are the a2l's.",
                id="NO_A2L",
            ),
        ],
    )
    def test_a_keyword_it_contradicts_is_refused_at_configure_time(
        self, tmp_path: Path, keyword: str, said: str
    ) -> None:
        self.write(tmp_path, options=f"\n             {keyword}")
        run = attempt(tmp_path, tmp_path / "build")
        assert run.returncode != 0, run.stdout + run.stderr
        # Rewrapped: cmake folds a message to its own width.
        assert said in " ".join(run.stderr.split())

    def test_const_inputs_is_refused_at_configure_time_with_the_release_that_removed_it(
        self, tmp_path: Path
    ) -> None:
        self.write(tmp_path, options="\n             CONST_INPUTS")
        assert (
            "ddd_generate: CONST_INPUTS was removed in 0.12.0: the header it wrote declared an "
            "input const while the input's definition is not const. C leaves such a pair of "
            "declarations undefined, so an optimising compiler may hand the reader a stale "
            "value. Generate the headers without it."
        ) in stopped(attempt(tmp_path, tmp_path / "build"))

    def test_under_strict_a_symbol_the_image_cannot_place_stops_the_build(
        self, tmp_path: Path
    ) -> None:
        """The definition file compiled without debug information, as a project's flags for
        generated code may have it: no symbol of the a2l has an address in the image, and the
        build stops rather than ship an a2l whose every address is 0. ``Tuning.bias``'s warning is
        ignored, so that the build stops at the addresses alone. A unit reading ``Cells``
        through its component's header, as a consumer does, is compiled with it, so the image's
        debug information declares ``Cells`` there, and the note still names -g."""
        (tmp_path / "consumer.c").write_text(
            '#include "Engine.h"\n\nunsigned consumed(void) { return Cells[0].raw; }\n',
            encoding="utf-8",
        )
        self.write(
            tmp_path,
            options='\n             STRICT\n             SEVERITY "a2l-unrepresentable=ignore"',
            tail=(
                "target_compile_options(img_ddd_globals PRIVATE -g0)\n"
                "target_sources(img PRIVATE consumer.c)"
            ),
        )
        configure(tmp_path, tmp_path / "build", "-DCMAKE_BUILD_TYPE=RelWithDebInfo")
        run = cmake("--build", str(tmp_path / "build"), cwd=tmp_path)
        output = run.stdout + run.stderr
        assert run.returncode != 0, output
        assert not (tmp_path / "build" / "ddd" / "img" / "AddressFixture.a2l").exists()
        if self.image(tmp_path / "build").read_bytes()[:4] != b"\x7fELF":
            assert NOT_ELF in output, output
            return
        assert (
            "error[address-missing]: the image has no address for 'Cells[0].raw', 'Cells[0].v', "
            "'Cells[1].raw', 'Cells[1].v', 'Cells[2].raw' and 41 others; they reach the a2l at "
            "address 0\n"
            "    note: the image's debug information only declares 'Cells'; the symbol table "
            "holds it, so the unit defining it was built without debug information (-g)\n"
        ) in output

    def test_a_byte_order_the_image_contradicts_stops_the_build(self, tmp_path: Path) -> None:
        """``BYTE_ORDER`` reaches the step after the link, where the image says otherwise."""
        other = {"little": "big", "big": "little"}[sys.byteorder]
        self.write(tmp_path, options=f"\n             BYTE_ORDER {other}")
        configure(tmp_path, tmp_path / "build", "-DCMAKE_BUILD_TYPE=RelWithDebInfo")
        run = cmake("--build", str(tmp_path / "build"), cwd=tmp_path)
        output = run.stdout + run.stderr
        assert run.returncode != 0, output
        image = self.image(tmp_path / "build")
        if image.read_bytes()[:4] != b"\x7fELF":
            assert NOT_ELF in output, output
            return
        assert (
            f"ddd: --byte-order {other} contradicts '{image.as_posix()}', which is "
            f"{sys.byteorder} endian\n"
        ) in output

    @pytest.mark.needs_cmake_3_30
    def test_in_the_collected_mode_a_plugin_or_a_description_reruns_the_step(
        self, tmp_path: Path
    ) -> None:
        """The layout example as ``TestACollectedProjectWithPlugins`` builds it, the keyword
        added. Collected, the descriptions travel the link graph as a generator expression, and
        the step depends on them as the run before the link does, and on the ``.py`` plugin
        ``PLUGINS`` names: an edited plugin or conversion reaches the a2l and relinks nothing,
        and reruns the step all the same. The plugin's own header, which the run before the
        link wrote beside the a2l, is still there after it."""
        component, plugin = TestACollectedProjectWithPlugins().write(
            tmp_path, options="\n             ADDRESSES_FROM_IMAGE"
        )
        configure(tmp_path, tmp_path / "build", "-DCMAKE_BUILD_TYPE=RelWithDebInfo")
        run = cmake("--build", str(tmp_path / "build"), cwd=tmp_path)
        output = run.stdout + run.stderr
        generated = tmp_path / "build" / "ddd" / "img"
        a2l = generated / "LayoutDevice.a2l"
        image = self.image(tmp_path / "build")
        if image.read_bytes()[:4] != b"\x7fELF":
            assert run.returncode != 0, output
            assert NOT_ELF in output, output
            assert not a2l.exists()
            return
        assert run.returncode == 0, output
        found = addresses_of(image)
        assert a2l_addresses(read_a2l(a2l)) == {
            name: found[name] for name in ("CoolantTemperature", "EngineHours", "ServiceCount")
        }
        assert (generated / "ddd_layout.h").is_file()

        edit_plugin(plugin)
        replugged = build(tmp_path / "build")
        assert "Reading the addresses of the a2l out of img" in replugged
        assert "Linking" not in replugged

        described = json.loads(component.read_text(encoding="utf-8"))
        (coolant,) = [
            entry["definition"]
            for entry in described["component"]["interface"]
            if entry["definition"]["name"] == "CoolantTemperature"
        ]
        coolant["conversion"]["factor"] = 0.2
        component.write_text(json.dumps(described, indent=2), encoding="utf-8")
        redescribed = build(tmp_path / "build")
        assert "Reading the addresses of the a2l out of img" in redescribed
        assert "Linking" not in redescribed
        assert "COEFFS 0 1 0 0 0 0.2" in read_a2l(a2l)


class TestAKeywordGivenNoValue:
    """``ADDRESS_MAP ${DDD_MAP}`` with ``DDD_MAP`` unset is the ordinary CMake mistake.

    Neither function read ``KEYWORDS_MISSING_VALUES``, so the keyword was dropped in silence
    and the call ran as if it had never been given: the a2l came out with every
    ``ECU_ADDRESS 0x00000000``, no map was seeded and none was a dependency, so the two-run
    flow the map was configured for never happened - and ``PROJECT`` without a value fell
    into the collected mode, generating something else entirely.

    Refused from CMake 3.20 on, the oldest the module takes, as the build page says: before the
    call collects anything, which takes 3.30. So no call here registers a component but those
    that are about ``JSON``.
    """

    def write(self, tmp_path: Path, call: str) -> Path:
        component = tmp_path / "store.ddd.json"
        described = {"component": {"name": "Store", "interface": [declare("local", "Level")]}}
        component.write_text(json.dumps(described, indent=2), encoding="utf-8")
        (tmp_path / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "store.c").write_text("int store(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.20...3.30)
project(Missing LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_library(store STATIC store.c)
add_executable(img main.c)
target_link_libraries(img PRIVATE store)
{call.format(component=component.as_posix(), templates=TEMPLATES.as_posix())}
""",
            encoding="utf-8",
        )
        return tmp_path

    @pytest.mark.parametrize(
        ("call", "keyword"),
        [
            pytest.param(
                'ddd_generate(img PROJECT "{component}" TEMPLATE_DIRECTORY "{templates}" '
                "ADDRESS_MAP ${{DDD_MAP}})",
                "ADDRESS_MAP",
                id="the address map of the two-run flow",
            ),
            pytest.param(
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}" '
                'A2L_MODULE_FRAGMENT "${{DDD_FRAGMENT}}")',
                "A2L_MODULE_FRAGMENT",
                id="the a2l module fragment, quoted",
            ),
            pytest.param(
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}" PROJECT ${{DDD_PROJECT}})',
                "PROJECT",
                id="the project description, which decides the mode",
            ),
            pytest.param(
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}" ADDRESS_MAP "${{DDD_MAP}}")',
                "ADDRESS_MAP",
                id="the address map, quoted as every recipe quotes it",
            ),
            pytest.param(
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}" PROJECT "${{DDD_PROJECT}}")',
                "PROJECT",
                id="the project description, quoted",
            ),
            pytest.param(
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}" NAME "${{DDD_NAME}}")',
                "NAME",
                id="a single value keyword, quoted",
            ),
            pytest.param(
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}" SEVERITY "${{DDD_SEVERITY}}")',
                "SEVERITY",
                id="a multi value keyword, quoted",
            ),
            pytest.param(
                'ddd_add_component(store JSON "${{DDD_FILES}}")\n'
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}")',
                "JSON",
                id="the descriptions of a component, quoted",
            ),
            pytest.param(
                "ddd_generate(img TEMPLATE_DIRECTORY ${{DDD_TEMPLATES}})",
                "TEMPLATE_DIRECTORY",
                id="the required keyword",
            ),
            pytest.param(
                "ddd_add_component(store JSON ${{DDD_FILES}})\n"
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}")',
                "JSON",
                id="the descriptions of a component",
            ),
        ],
    )
    def test_it_is_refused_and_named(self, tmp_path: Path, call: str, keyword: str) -> None:
        source = self.write(tmp_path, call)
        run = attempt(source, tmp_path / "build")
        assert f'"{keyword}" was given no value' in stopped(run)

    def test_a_quoted_keyword_is_refused_with_the_whole_sentence(self, tmp_path: Path) -> None:
        source = self.write(
            tmp_path,
            'ddd_generate(img TEMPLATE_DIRECTORY "{templates}" ADDRESS_MAP "${{DDD_MAP}}")',
        )
        run = attempt(source, tmp_path / "build")
        assert run.returncode == 1, run.stdout + run.stderr
        assert (
            'ddd_generate: "ADDRESS_MAP" was given no value. A variable that expands to nothing '
            "leaves the keyword with no argument, which reads exactly like a keyword that was "
            "never given - so the call would quietly have done something else. Give it a value, "
            "or leave the keyword out."
        ) in stopped(run)

    def test_a_keyword_with_a_value_still_configures(self, tmp_path: Path) -> None:
        """The positive control: the same call with the variable set is not refused."""
        source = self.write(
            tmp_path,
            'ddd_generate(img PROJECT "{component}" TEMPLATE_DIRECTORY "{templates}" '
            "ADDRESS_MAP ${{DDD_MAP}})",
        )
        # A map in the source tree has to exist: there, a missing file is a mistake of its own.
        (tmp_path / "map.json").write_text("{}\n", encoding="utf-8")
        configure(source, tmp_path / "build", f"-DDDD_MAP={(tmp_path / 'map.json').as_posix()}")

    @pytest.mark.parametrize("function", ["ddd_generate", "ddd_add_component"])
    def test_the_check_weighs_the_keywords_its_call_parses(self, function: str) -> None:
        """``_ddd_refuse_empty_keywords`` is handed the option, one-value and multi-value lists
        of the ``cmake_parse_arguments`` beside it spelled again - a test of the build page reads
        those lists literally. A keyword added to one and not the other would take an empty
        value unrefused, or have its values counted to the keyword before it."""
        module = (ROOT / "cmake" / "Ddd.cmake").read_text(encoding="utf-8")
        body = module.split(f"function({function} ", 1)[1].split("\nendfunction()", 1)[0]
        lists = r'\s+"([^"]*)"\s+"([^"]*)"\s+"([^"]*)"\)'
        parsed = re.search(r"cmake_parse_arguments\(PARSE_ARGV 1 arg" + lists, body)
        weighed = re.search(
            r'_ddd_refuse_empty_keywords\(\s*"' + function + r'" \$\{ARGC\}' + lists, body
        )
        assert parsed is not None, f"{function} no longer parses its arguments in one call"
        assert weighed is not None, f"{function} no longer weighs its arguments' values"
        assert weighed.groups() == parsed.groups()

    def test_an_empty_argument_after_a_single_value_is_no_value_of_it(self, tmp_path: Path) -> None:
        """A keyword taking one value has it after one argument, as cmake_parse_arguments reads
        the call: an empty argument after it is no value of that keyword, nor of any other."""
        source = self.write(
            tmp_path,
            'ddd_generate(img PROJECT "{component}" TEMPLATE_DIRECTORY "{templates}" '
            'NAME Named "${{DDD_NOTHING}}")',
        )
        configure(source, tmp_path / "build")

    @pytest.mark.parametrize(
        ("call", "keyword"),
        [
            pytest.param(
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}" '
                'SEVERITY "unused-output=info" "${{DDD_SEVERITY}}" "missing-producer=ignore")',
                "SEVERITY",
                id="a severity among others",
            ),
            pytest.param(
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}" '
                'SEVERITY "${{DDD_SEVERITY}}" "unused-output=info")',
                "SEVERITY",
                id="a severity before another",
            ),
            pytest.param(
                'ddd_add_component(store JSON "{component}" "${{DDD_FILES}}")\n'
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}")',
                "JSON",
                id="a description",
            ),
            pytest.param(
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}" '
                'PLUGINS "${{CMAKE_CURRENT_SOURCE_DIR}}/plug.py" "${{DDD_PLUGINS}}")',
                "PLUGINS",
                id="a plugin",
            ),
            pytest.param(
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}" '
                'LINK_LIBRARIES store "${{DDD_LIBRARIES}}")',
                "LINK_LIBRARIES",
                id="a library",
            ),
            pytest.param(
                'ddd_generate(img TEMPLATE_DIRECTORY "{templates}" '
                'DEPENDS "${{CMAKE_CURRENT_SOURCE_DIR}}/main.c" "${{DDD_DEPENDS}}")',
                "DEPENDS",
                id="a file the generation depends on",
            ),
        ],
    )
    def test_an_empty_value_among_values_is_refused(
        self, tmp_path: Path, call: str, keyword: str
    ) -> None:
        """A variable that expanded to nothing among a keyword's values drops out of the list
        without a word - ``SEVERITY "unused-output=info" "${RAISE}"`` with ``RAISE`` mistyped is
        a policy quietly weaker than the call says - so every one is refused, not only the one
        right after the keyword."""
        source = self.write(tmp_path, call)
        (tmp_path / "plug.py").write_text(
            "from ddd.plugins import Plugin\n\nPLUGIN = Plugin(name='plug')\n", encoding="utf-8"
        )
        run = attempt(source, tmp_path / "build")
        assert (
            f'"{keyword}" was given an empty value among its values. A variable that expands to '
            "nothing there drops out of the list without a word, so the call would quietly have "
            "done without it. Give it a value, or leave it out."
        ) in stopped(run)


@pytest.mark.needs_cmake_3_30
class TestAProjectFileRegisteredAsAComponent:
    """A project description is no component, and ``ddd_add_component`` does not take it as one.

    Were the file collected into the generation, only the file itself would be watched: an edit to
    what it includes, or to a plugin it names, would build to ``no work to do`` over a generated
    source that no longer matches the project. A supplier handing over a project is registered
    through ``PROJECT`` of ``ddd_generate``, which follows its includes, and the registration here
    is refused, naming that keyword.
    """

    def write(self, tmp_path: Path, *registered: Path) -> subprocess.CompletedProcess[str]:
        """A configure registering the files on one target, in the order given."""
        (tmp_path / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "store.c").write_text("int store(void) { return 0; }\n", encoding="utf-8")
        spelled = " ".join(f'"{path.as_posix()}"' for path in registered)
        (tmp_path / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.30)
project(Supplied LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_library(store STATIC store.c)
add_executable(img main.c)
target_link_libraries(img PRIVATE store)
ddd_add_component(store JSON {spelled})
""",
            encoding="utf-8",
        )
        return attempt(tmp_path, tmp_path / "build")

    def supplied(self, tmp_path: Path) -> Path:
        supplied = tmp_path / "supplier.ddd.json"
        supplied.write_text(json.dumps({"project": {"name": "Supplier"}}), encoding="utf-8")
        return supplied

    def component(self, tmp_path: Path, file: str, name: str, **more: object) -> Path:
        """A component file of the given name, with whatever more its component carries."""
        described = {"component": {"name": name, "interface": [declare("local", "Level")]}}
        described["component"].update(more)
        path = tmp_path / file
        path.write_text(json.dumps(described, indent=2), encoding="utf-8")
        return path

    def test_it_is_refused_naming_project(self, tmp_path: Path) -> None:
        supplied = self.supplied(tmp_path)
        run = self.write(tmp_path, supplied)
        assert run.returncode != 0, run.stdout + run.stderr
        assert (
            f'ddd_add_component: "{supplied.as_posix()}" registered on target "store" describes '
            "a project, and a component is not one. Name a project file with PROJECT of "
            "ddd_generate(), which follows what it includes."
        ) in " ".join(run.stderr.split())

    def test_one_registered_second_is_refused_as_well(self, tmp_path: Path) -> None:
        """Every file of the call is read, not only the first."""
        supplied = self.supplied(tmp_path)
        run = self.write(tmp_path, self.component(tmp_path, "store.ddd.json", "Store"), supplied)
        assert run.returncode != 0, run.stdout + run.stderr
        assert f'"{supplied.as_posix()}" registered on target "store" describes a project' in (
            " ".join(run.stderr.split())
        )

    def test_a_component_named_or_filed_as_a_project_is_registered(self, tmp_path: Path) -> None:
        """What makes a file a project is its top level key: a component whose file is named
        ``project.ddd.json``, whose name is ``project``, or which carries a block keyed
        ``project`` - the extension of a plugin of that name - is a component."""
        named = self.component(tmp_path, "project.ddd.json", "project")
        keyed = self.component(tmp_path, "keyed.ddd.json", "Keyed", extensions={"project": {}})
        run = self.write(tmp_path, named, keyed)
        assert run.returncode == 0, run.stdout + run.stderr
        assert "describes a project" not in run.stdout + run.stderr


VENDOR_TYPES = """#ifndef KEYWORD_VENDOR_H
#define KEYWORD_VENDOR_H
typedef struct { unsigned short revision; } VendorState_t;
#endif
"""
"""A header no registered component publishes the directory of: only ``LINK_LIBRARIES`` does."""


@dataclass(frozen=True)
class Configured:
    """What one configure and three builds of one tree left behind, for the class below."""

    generated: Path
    configured: str
    checked: str
    """The output of building ``<stem>_ddd_check`` before anything else was built."""

    after_check: list[str]
    """What was in the output directory once the check target had run, by file name."""

    built: str
    rebuilt: str
    """The build after a ``DEPENDS`` file was rewritten and nothing else."""


@pytest.mark.needs_cmake_3_30
class TestTheKeywordsOfOneCall:
    """Five keywords, a property and a target, asked of one project configured once.

    A configure and a build cost seconds each, and this file is nearly two thirds of the
    suite's runtime, so every keyword answered by its own tree is a keyword that goes on being
    untested instead. These are the ones that can share a project: they are the arguments of
    one call, they do not contradict each other, and what each does is visible in the tree the
    build leaves behind. The class is configured and built once, by the fixture below, and
    each test reads one answer out of it. ``STRICT`` and ``NO_PROPAGATE_HEADERS`` are not here
    because a project exercising them is a build that fails, which is a project of its own.
    """

    def write(self, source: Path) -> None:
        """What the call is made of but the listing: a component whose types header includes a
        vendor's, the vendor's header in a directory of its own, and a file for ``DEPENDS``."""
        (source / "vendor").mkdir()
        (source / "vendor" / "vendor_types.h").write_text(VENDOR_TYPES, encoding="utf-8")
        (source / "extra.txt").write_text("the file DEPENDS names\n", encoding="utf-8")
        (source / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        # Includes nothing: what needs the vendor header here is the *definition* file, which
        # is the translation unit LINK_LIBRARIES reaches.
        (source / "store.c").write_text("int store(void) { return 0; }\n", encoding="utf-8")
        (source / "store.ddd.json").write_text(
            json.dumps(
                {
                    "component": {
                        "name": "Store",
                        "description": "one component, so the call has something to generate",
                        "types": [
                            {
                                "type": "external",
                                "name": "VendorState_t",
                                "description": "defined by the vendor's own header",
                                "header": "vendor_types.h",
                            },
                            {
                                "type": "struct",
                                "name": "VendorBlock_t",
                                "description": "carries the vendor state",
                                "members": [
                                    {
                                        "name": "state",
                                        "member": "value",
                                        "description": "opaque to DDD",
                                        "typename": "VendorState_t",
                                    }
                                ],
                            },
                        ],
                        "interface": [declare("local", "Level", "uint16", id="ab3cd4ef5gh6")],
                    }
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    @pytest.fixture(scope="class")
    @staticmethod
    def built(tmp_path_factory: pytest.TempPathFactory) -> Configured:
        source = tmp_path_factory.mktemp("keywords")
        TestTheKeywordsOfOneCall().write(source)
        # The image is named so that the defaulted NAME has something to sanitise: the stem
        # names the helper targets as written, and the project name has to be a c identifier.
        (source / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.30)
project(Keywords LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_library(vendor INTERFACE)
target_include_directories(vendor INTERFACE "${{CMAKE_CURRENT_SOURCE_DIR}}/vendor")
add_library(store STATIC store.c)
ddd_add_component(store JSON "{(source / "store.ddd.json").as_posix()}")
add_executable(2nd-image.elf main.c)
target_link_libraries(2nd-image.elf PRIVATE store)
ddd_generate(2nd-image.elf
             OUTPUT_DIRECTORY generated
             TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"
             BYTE_ORDER big
             LINK_LIBRARIES vendor
             DEPENDS "${{CMAKE_CURRENT_SOURCE_DIR}}/extra.txt")
get_target_property(a2l 2nd-image.elf DDD_A2L)
message(STATUS "DDD_A2L=${{a2l}}")
""",
            encoding="utf-8",
        )
        build_dir = source / "build"
        configured = configure(source, build_dir)
        generated = build_dir / "generated"
        # Before anything else, so that what the check target leaves behind is only what
        # configure wrote there.
        checked = build(build_dir, "2nd-image_ddd_check")
        after_check = sorted(path.name for path in generated.iterdir())
        output = build(build_dir)
        (source / "extra.txt").write_text("rewritten by the test\n", encoding="utf-8")
        return Configured(
            generated=generated,
            configured=configured.stdout,
            checked=checked,
            after_check=after_check,
            built=output,
            rebuilt=build(build_dir),
        )

    def test_the_name_defaults_to_the_image_sanitised_into_an_identifier(
        self, built: Configured
    ) -> None:
        """``2nd-image.elf`` is not a c identifier and the a2l project name has to be one, so
        the hyphen becomes an underscore and the leading digit gains an ``N``. The helper
        targets are named after the stem as written - ``2nd-image_ddd_check`` is what the
        fixture built - because a target name is nobody's identifier."""
        read_a2l(built.generated / "N2nd_image.a2l")
        assert (built.generated / "N2nd_image.ddd.json").is_file(), "the collected project"
        assert (built.generated / "N2nd_image.dictionary.json").is_file()

    def test_the_output_directory_is_where_the_files_are(self, built: Configured) -> None:
        """A relative ``OUTPUT_DIRECTORY`` is resolved against the build directory, which is
        the only place a generated file may go."""
        assert (built.generated / "ddd_globals.c").is_file()
        assert built.generated.name == "generated"
        assert not (built.generated.parent / "ddd" / "2nd-image.elf").exists(), (
            "the default output directory was used beside the one the call named"
        )

    def test_the_byte_order_reaches_the_a2l(self, built: Configured) -> None:
        a2l = read_a2l(built.generated / "N2nd_image.a2l")
        assert "BYTE_ORDER MSB_FIRST" in a2l, "BYTE_ORDER big is MSB_FIRST in ASAP2"

    def test_the_a2l_property_names_the_file_that_was_written(self, built: Configured) -> None:
        """What a post-build step reads to install or publish the a2l, so it has to be the
        path the generator actually wrote - the a2l is named from inside the description."""
        printed = re.search(r"DDD_A2L=(.*)", built.configured)
        assert printed is not None, built.configured
        assert Path(printed.group(1).strip()) == built.generated / "N2nd_image.a2l"

    def test_link_libraries_reaches_the_definition_file(self, built: Configured) -> None:
        """The definition file includes the types header, which includes the vendor header.
        Nothing registered publishes that directory - the vendor library is linked by no
        component - so the build compiled only because ``LINK_LIBRARIES`` handed it over."""
        types = (built.generated / "ddd_types.h").read_text(encoding="utf-8")
        assert '#include "vendor_types.h"' in types
        assert "ddd_globals.c.obj" in built.built or "ddd_globals.c.o" in built.built, built.built

    def test_depends_retriggers_the_generation(self, built: Configured) -> None:
        """A file the project names with ``DEPENDS`` - a linker script, a header the templates
        read - is a dependency of the generation and nothing else changed between the two
        builds the fixture ran."""
        assert "Generating the data dictionary of 2nd-image.elf" in built.rebuilt, built.rebuilt

    def test_the_check_target_checks_without_generating(self, built: Configured) -> None:
        """What a ci job runs for the verdict alone: the whole project under the same policy,
        and not one artefact written."""
        assert re.search(
            r"ok: \d+ variables? in \d+ components? (is|are) consistent", built.checked
        ), built.checked
        # Both of these are written by the configure step, not by the build: the record of
        # what the build runs, and the project description assembled from the link closure.
        assert built.after_check == ["N2nd_image.ddd.json", "ddd-build.json"], (
            "the check target generated something, which is what it exists not to do"
        )


class TestTheKeywordsOfACallGivenAProject:
    """What a call may say beside ``PROJECT``, asked of one tree for each way the a2l is written:
    before the link, and after it, where the call names an ``ADDRESS_MAP``, which the configure
    seeds empty and nothing fills here.

    The class above asks the same of a call that collects, which takes CMake 3.30. Given a project
    the module takes 3.20, and ci runs these with it too. ``LINK_LIBRARIES`` is what the page keeps
    for this mode: no component being registered, nothing else says where the vendor's header is.
    """

    FRAGMENT = "/* the project's own text */\n"

    @pytest.fixture(
        scope="class",
        params=[
            pytest.param("", id="the a2l before the link"),
            pytest.param(
                'ADDRESS_MAP "${CMAKE_CURRENT_BINARY_DIR}/map.json"', id="the a2l after the link"
            ),
        ],
    )
    @staticmethod
    def built(
        request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
    ) -> Configured:
        source = tmp_path_factory.mktemp("given")
        TestTheKeywordsOfOneCall().write(source)
        # Handed no headers, not being registered, a component links them, and the vendor's.
        (source / "store.c").write_text('#include "Store.h"\n', encoding="utf-8")
        (source / "module.a2l").write_text(
            TestTheKeywordsOfACallGivenAProject.FRAGMENT, encoding="utf-8"
        )
        (source / "project.ddd.json").write_text(
            json.dumps({"project": {"name": "Given", "includes": ["store.ddd.json"]}}),
            encoding="utf-8",
        )
        (source / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.20...3.30)
project(Keywords LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_library(vendor INTERFACE)
target_include_directories(vendor INTERFACE "${{CMAKE_CURRENT_SOURCE_DIR}}/vendor")
add_library(store STATIC store.c)
add_executable(img main.c)
target_link_libraries(img PRIVATE store)
ddd_generate(img
             PROJECT project.ddd.json
             OUTPUT_DIRECTORY generated
             TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"
             BYTE_ORDER big
             A2L_MODULE_FRAGMENT module.a2l
             LINK_LIBRARIES vendor
             DEPENDS "${{CMAKE_CURRENT_SOURCE_DIR}}/extra.txt"
             {request.param})
target_link_libraries(store PRIVATE vendor img_ddd_headers)
""",
            encoding="utf-8",
        )
        build_dir = source / "build"
        configured = configure(source, build_dir)
        generated = build_dir / "generated"
        checked = build(build_dir, "img_ddd_check") + build(build_dir, "img_ddd_list")
        after_check = sorted(path.name for path in generated.iterdir())
        output = build(build_dir)
        (source / "extra.txt").write_text("rewritten by the test\n", encoding="utf-8")
        return Configured(
            generated=generated,
            configured=configured.stdout,
            checked=checked,
            after_check=after_check,
            built=output,
            rebuilt=build(build_dir),
        )

    def test_the_check_and_the_list_answer_without_generating(self, built: Configured) -> None:
        assert "ok: 1 variable in 1 component is consistent" in built.checked, built.checked
        assert re.search(r"^Level +measurement +uint16 ", built.checked, re.M), built.checked
        assert built.after_check == ["ddd-build.json"]

    def test_link_libraries_reaches_the_definition_file(self, built: Configured) -> None:
        """It includes the vendor's header by way of ``ddd_types.h``, and was compiled."""
        types = (built.generated / "ddd_types.h").read_text(encoding="utf-8")
        assert '#include "vendor_types.h"' in types
        assert {"ddd_globals.c", "store.c"} <= set(COMPILED.findall(built.built)), built.built

    def test_the_byte_order_and_the_fragment_reach_the_a2l(self, built: Configured) -> None:
        a2l = read_a2l(built.generated / "Given.a2l")
        assert "BYTE_ORDER MSB_FIRST" in a2l
        assert a2l.index(self.FRAGMENT) == a2l.index("\n", a2l.index("/begin MODULE Given")) + 1

    def test_depends_retriggers_the_generation(self, built: Configured) -> None:
        assert "Generating the data dictionary of img" in built.rebuilt, built.rebuilt

    def test_two_images_of_one_build_each_leave_out_what_they_say(self, tmp_path: Path) -> None:
        """A boot loader and a program, each given a project of its own and
        ``NO_PROPAGATE_HEADERS``, which the module asks of both. One writes no a2l and the other no
        dictionary, and each links its component for the one build type that is configured."""
        TestTheKeywordsOfOneCall().write(tmp_path)
        (tmp_path / "store.c").write_text('#include "Store.h"\n', encoding="utf-8")
        listing = f"""cmake_minimum_required(VERSION 3.20...3.30)
project(Two LANGUAGES C)
set(CMAKE_BUILD_TYPE Debug)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
include_directories(vendor)
"""
        for image, left_out in {"boot": "NO_A2L", "program": "NO_DICTIONARY"}.items():
            described = {"project": {"name": image.title(), "includes": ["store.ddd.json"]}}
            (tmp_path / f"{image}.ddd.json").write_text(json.dumps(described), encoding="utf-8")
            listing += f"""add_library({image}_store STATIC store.c)
add_executable({image} main.c)
target_link_libraries({image} PRIVATE $<$<CONFIG:Debug>:{image}_store>)
ddd_generate({image} PROJECT {image}.ddd.json TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"
             NO_PROPAGATE_HEADERS {left_out})
target_link_libraries({image}_store PRIVATE {image}_ddd_headers)
"""
        (tmp_path / "CMakeLists.txt").write_text(listing, encoding="utf-8")
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")
        generated = tmp_path / "build" / "ddd"
        written = [*generated.rglob("*.a2l"), *generated.rglob("*.dictionary.json")]
        assert {path.name for path in written} == {"Boot.dictionary.json", "Program.a2l"}


GIVEN = f'PROJECT project.ddd.json TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"'
"""What a call given a project cannot do without, for the class below."""


class TestACallThatIsRefused:
    """What stops a call, but for what has a class of its own: a keyword without a value, a project
    file that cannot be read or that is registered, a language that is not enabled, a file in the
    way, a link that comes too late.

    ci asks CMake 3.20 for those of a call given a ``PROJECT``. A refusal written in what a newer
    one has would stop the configure there as well, on CMake's words in place of its own. One tree
    for the class and a listing for each test; its directories of templates are looked at by the
    names in them alone.
    """

    @pytest.fixture(scope="class")
    @staticmethod
    def tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
        root = tmp_path_factory.mktemp("refused")
        described = {"component": {"name": "Store", "interface": [declare("local", "Level")]}}
        for name in "store.ddd.json", "store.json":
            (root / name).write_text(json.dumps(described), encoding="utf-8")
        project = {"project": {"name": "Given", "includes": ["store.ddd.json"]}}
        (root / "project.ddd.json").write_text(json.dumps(project), encoding="utf-8")
        (root / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (root / "module.a2l").write_text("/* the project's own text */\n", encoding="utf-8")
        for directory, templates in {
            "none": [],
            "helpers": ["_banner.jinja2", "{component}.h.jinja2"],
            "headers": ["types.h.jinja2"],
            "twice": ["globals.c.jinja2", "Store.h.jinja2", "{component}.h.jinja2"],
        }.items():
            (root / directory).mkdir()
            for template in templates:
                (root / directory / template).touch()
        return root

    def configured(
        self, tree: Path, calls: str, generator: str = "Ninja"
    ) -> subprocess.CompletedProcess[str]:
        """The configure of a listing that ends on ``calls``."""
        (tree / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.20...3.30)
project(Refused LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_executable(img main.c)
add_executable(other main.c)
{calls}
""",
            encoding="utf-8",
        )
        return attempt(tree, tree / generator, generator=generator)

    @pytest.mark.parametrize(
        ("calls", "refusal"),
        [
            pytest.param(
                f"ddd_generate(img NOSUCH {GIVEN})",
                'ddd_generate: unknown argument(s) "NOSUCH".',
                id="a keyword there is none of",
            ),
            pytest.param(
                f"ddd_generate(img {GIVEN} A2L_MODULE_FRAGMENT module.a2l NO_A2L)",
                "ddd_generate: A2L_MODULE_FRAGMENT cannot be given together with NO_A2L: the "
                "fragment is the a2l's.",
                id="a fragment of no a2l",
            ),
            pytest.param(
                f"ddd_generate(nosuch {GIVEN})",
                'ddd_generate: "nosuch" is not a target.',
                id="an image there is none of",
            ),
            pytest.param(
                f'set(DDD_EXECUTABLE "")\nddd_generate(img {GIVEN})',
                "ddd_generate: the ddd tool was not found. Install it, or point DDD_EXECUTABLE at "
                "it.",
                id="no tool",
            ),
            pytest.param(
                f"ddd_generate(img {GIVEN} BYTE_ORDER middle)",
                'ddd_generate: BYTE_ORDER must be little or big, got "middle".',
                id="a byte order there is none of",
            ),
            pytest.param(
                f"ddd_generate(img {GIVEN} ADDRESS_MAP nosuch.json)",
                'ddd_generate: the file "TREE/nosuch.json" does not exist.',
                id="a file that is not there",
            ),
            pytest.param(
                "ddd_generate(img PROJECT project.ddd.json)",
                "ddd_generate: TEMPLATE_DIRECTORY is required. The c sources are rendered from "
                "jinja2 templates the project provides, so that their house style is the "
                "project's own; "
                '"ddd templates-dir" prints a working set to copy from.',
                id="no directory of templates",
            ),
            pytest.param(
                "ddd_generate(img PROJECT project.ddd.json TEMPLATE_DIRECTORY none)",
                'ddd_generate: no *.jinja2 template in "TREE/none". The c sources are rendered '
                'from templates the project provides; "ddd templates-dir" prints a set to copy '
                "from.",
                id="one without a template",
            ),
            pytest.param(
                "ddd_generate(img PROJECT project.ddd.json TEMPLATE_DIRECTORY helpers)",
                'ddd_generate: every template in "TREE/helpers" is a helper or a {component} '
                "template, so no file can be declared as an output of the generation.",
                id="one whose templates may render nothing",
            ),
            pytest.param(
                "ddd_generate(img PROJECT project.ddd.json TEMPLATE_DIRECTORY headers)",
                'ddd_generate: no template in "TREE/headers" renders a .c file. The definitions '
                "of the global variables have to be compiled into the image, so one template must "
                "produce a source file (for example ddd_globals.c.jinja2).",
                id="one without definitions",
            ),
            pytest.param(
                "ddd_generate(img PROJECT project.ddd.json TEMPLATE_DIRECTORY twice)",
                'ddd_generate: the component "Store" of "img" would have "{component}.h.jinja2" '
                'render "Store.h", which "Store.h.jinja2" renders already: the tool refuses to '
                "write a file twice, and a build declaring it twice does not load under Ninja, "
                "not even to configure again. Rename the component, or one of the templates.",
                id="two templates of one file",
            ),
            pytest.param(
                f"ddd_generate(img {GIVEN})\nddd_generate(other {GIVEN})",
                "ddd_generate: the components already compile against the headers generated for "
                '"img"; "other" cannot hand them a second set without making their include order '
                'ambiguous. Give NO_PROPAGATE_HEADERS to *both* "img" and "other", and link the '
                "wanted <stem>_ddd_headers into each component explicitly - propagating from only "
                "one of the two leaves that same ambiguity in place, because the call that "
                "propagates hands its headers to every component registered before it rather than "
                "to the ones its image links.",
                id="two images that hand out their headers",
            ),
            pytest.param(
                "ddd_add_component(img NOSUCH store.ddd.json)",
                'ddd_add_component: unknown argument(s) "NOSUCH;store.ddd.json".',
                id="a keyword of a registration there is none of",
            ),
            pytest.param(
                "ddd_add_component(img)",
                "ddd_add_component: at least one description file is required (JSON <file>...).",
                id="a registration of nothing",
            ),
            pytest.param(
                "ddd_add_component(nosuch JSON store.ddd.json)",
                'ddd_add_component: "nosuch" is not a target.',
                id="a component there is none of",
            ),
            pytest.param(
                "ddd_add_component(img JSON store.json)",
                'ddd_add_component: "TREE/store.json" registered on target "img" is a DDD '
                'description and has to be named "*.ddd.json".',
                id="a description that is not named as one",
                marks=pytest.mark.needs_cmake_3_30,
            ),
        ],
    )
    def test_the_configure_stops_on_the_words_of_the_module(
        self, tree: Path, calls: str, refusal: str
    ) -> None:
        said = stopped(self.configured(tree, calls))
        assert refusal.replace("TREE", tree.as_posix()) in said, said
        assert "CMake Error" not in said, said

    def test_it_does_under_a_generator_of_several_configurations(self, tree: Path) -> None:
        run = self.configured(tree, f"ddd_generate(img {GIVEN})", "Ninja Multi-Config")
        assert (
            "ddd_generate: multi-config generators are not supported, use a single-config "
            "generator such as Ninja."
        ) in stopped(run)

    @pytest.mark.needs_cmake_3_30
    def test_a_registration_without_the_tool_goes_on(self, tree: Path) -> None:
        """It says what is left out: the target that has the tool check the component."""
        registered = 'set(DDD_EXECUTABLE "")\nddd_add_component(img JSON store.ddd.json)'
        run = self.configured(tree, registered)
        said = " ".join((run.stdout + run.stderr).split())
        assert run.returncode == 0, said
        assert (
            "ddd_add_component: not creating the img.ddd check target (the ddd tool was not found)."
        ) in said


@pytest.mark.needs_cmake_3_30
class TestTheComponentCheckTarget:
    """What ``ninja <target>.ddd`` says about a component that is wrong in the two ways it can be.

    A description that does not parse at all was skipped at configure time:
    ``_ddd_is_component_file`` answered FALSE for it, which is the answer it owes a
    *vocabulary* file, so the target was created with no command on it and ``ninja
    store.ddd`` said ``no work to do`` about a file that does not parse - and went on saying
    it, the target being built at configure time, until somebody configured again.  The other
    way, a description that reads and does not hold together, was pinned nowhere: the shipped
    example's target is built in this file, and it passes.

    One configure for both, because the two components are two targets of one project and
    neither test touches the other's file.
    """

    @pytest.fixture(scope="class")
    @staticmethod
    def source(tmp_path_factory: pytest.TempPathFactory) -> Path:
        source = tmp_path_factory.mktemp("check-targets")
        # What an editor leaves behind mid-edit, and a merge conflict leaves for longer.
        (source / "store.ddd.json").write_text("{ broken", encoding="utf-8")
        (source / "bad.ddd.json").write_text(
            json.dumps(
                {
                    "component": {
                        "name": "Bad",
                        "description": "reads, and does not hold together",
                        "interface": [
                            declare("local", "Level", "uint8", init=300, id="ab3cd4ef5gh6")
                        ],
                    }
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        (source / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        for name in ("store", "bad"):
            (source / f"{name}.c").write_text(f"int {name}(void) {{ return 0; }}\n", "utf-8")
        (source / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.30)
project(Broken LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_library(store STATIC store.c)
ddd_add_component(store JSON "{(source / "store.ddd.json").as_posix()}")
add_library(bad STATIC bad.c)
ddd_add_component(bad JSON "{(source / "bad.ddd.json").as_posix()}")
add_executable(img main.c)
target_link_libraries(img PRIVATE store bad)
ddd_generate(img
             NAME BrokenDevice
             TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}")
""",
            encoding="utf-8",
        )
        configure(source, source / "build")
        return source

    def test_a_description_that_does_not_parse_is_reported_and_the_repair_is_checked(
        self, source: Path
    ) -> None:
        """Configured over the broken file, so the target is the one that configure built.

        The second half is what the target being empty hid: the file is repaired without
        configuring again - which is what a developer does, the editor being where both
        happen - and the same target has to run the check over the repaired file.
        """
        run = cmake("--build", str(source / "build"), "--target", "store.ddd", cwd=source)
        assert run.returncode != 0, "a component that does not parse passed its own check target"
        assert "json-syntax" in run.stdout + run.stderr

        described = {
            "component": {
                "name": "Store",
                "interface": [declare("local", "Level", id="ab3cd4ef5gh6")],
            }
        }
        (source / "store.ddd.json").write_text(json.dumps(described, indent=2), encoding="utf-8")
        assert "1 component" in build(source / "build", "store.ddd")

    def test_a_component_that_fails_its_own_check_fails_its_target(self, source: Path) -> None:
        """``init: 300`` on a ``uint8``: an error of the component alone, which is what the
        standalone check is for. The target has to carry the exit code out of the tool."""
        run = cmake("--build", str(source / "build"), "--target", "bad.ddd", cwd=source)
        assert run.returncode != 0, "a component whose own check fails passed its check target"
        assert "init-invalid" in run.stdout + run.stderr


@pytest.mark.needs_cmake_3_30
class TestStrict:
    """``STRICT`` is what a ci build wants and a developer build does not: a warning stops it.

    The positive control is two classes up: ``TestTheDictionary`` builds a project with this
    very warning, without ``STRICT``, and the build passes with the warning in its log; and
    ``TestTheDocumentedAddressMapRecipe`` builds a clean project *with* ``STRICT``. What was
    pinned nowhere is that the keyword reaches the generation at all.
    """

    def test_a_warning_stops_the_build_and_writes_nothing(self, tmp_path: Path) -> None:
        described = {"component": {"name": "Store", "interface": [declare("output", "Level")]}}
        (tmp_path / "store.ddd.json").write_text(json.dumps(described, indent=2), encoding="utf-8")
        (tmp_path / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "store.c").write_text("int store(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.30)
project(Strict LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_library(store STATIC store.c)
ddd_add_component(store JSON "{(tmp_path / "store.ddd.json").as_posix()}")
add_executable(img main.c)
target_link_libraries(img PRIVATE store)
ddd_generate(img
             NAME StrictDevice
             TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"
             STRICT)
""",
            encoding="utf-8",
        )
        configure(tmp_path, tmp_path / "build")
        run = cmake("--build", str(tmp_path / "build"), cwd=tmp_path)
        assert run.returncode != 0, "STRICT let a build through on a warning"
        assert "unused-output" in run.stdout + run.stderr
        assert not (tmp_path / "build" / "ddd" / "img" / "ddd_globals.c").exists(), (
            "the generation wrote its artefacts and then failed"
        )


@pytest.mark.needs_cmake_3_30
class TestTheCheckTargetUnderTheDefaultPolicy:
    """``<target>.ddd`` checks a component under the default policy, whatever the image asks.

    One component may be linked into several images and ``ddd_add_component`` has no ``STRICT``
    nor ``SEVERITY`` keyword, so the target has no image whose policy it could take. The build page
    says so, and says that a supplier's check is therefore not the build's: green where the
    image is red under ``STRICT``, and red where the image relaxed a check the component trips.
    """

    @staticmethod
    def project(root: Path, interface: list[dict[str, object]], options: str) -> Path:
        (root / "store.ddd.json").write_text(
            json.dumps({"component": {"name": "Store", "interface": interface}}, indent=2),
            encoding="utf-8",
        )
        (root / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (root / "store.c").write_text("int store(void) { return 0; }\n", encoding="utf-8")
        (root / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.30)
project(Policy LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_library(store STATIC store.c)
ddd_add_component(store JSON "{(root / "store.ddd.json").as_posix()}")
add_executable(img main.c)
target_link_libraries(img PRIVATE store)
ddd_generate(img
             NAME PolicyDevice
             TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"
             {options})
""",
            encoding="utf-8",
        )
        configure(root, root / "build")
        return root / "build"

    def test_a_warning_the_image_makes_an_error_passes_the_target(self, tmp_path: Path) -> None:
        directory = self.project(
            tmp_path, [declare("local", "Speed"), declare("local", "SPEED")], "STRICT"
        )
        image = cmake("--build", str(directory), "--target", "img", cwd=tmp_path)
        assert image.returncode != 0, "STRICT let the image through on a warning"
        output = build(directory, "store.ddd")
        assert "name-similar" in output, "the target no longer reports the finding"

    def test_an_error_the_image_relaxes_still_fails_the_target(self, tmp_path: Path) -> None:
        interface = [declare("local", "Level", "uint8", init=300, id="ab3cd4ef5gh6")]
        directory = self.project(tmp_path, interface, "SEVERITY init-invalid=warning")
        build(directory, "img")
        run = cmake("--build", str(directory), "--target", "store.ddd", cwd=tmp_path)
        assert run.returncode != 0, "the target took the image's relaxation"
        assert "init-invalid" in run.stdout + run.stderr

    def test_the_build_page_says_which_policy_the_target_applies(self) -> None:
        page = " ".join(BUILD_PAGE.read_text(encoding="utf-8").split())
        assert "cannot drift apart" not in page, "the page still promises the three agree"
        assert "under the default severity policy" in page
        assert "not the build's" in page


@pytest.mark.needs_cmake_3_30
class TestPropagatingTheHeaders:
    """``NO_PROPAGATE_HEADERS``, which a project with two images has to give to both.

    Every other test in this file takes the propagation: a component includes its generated
    header and nothing in its own ``CMakeLists`` says where that header is. This one is the
    other half - what a project gets when it opts out, and what it then has to write itself -
    and the refusal that makes opting out compulsory for the second image.
    """

    OPT_OUT = "\n             NO_PROPAGATE_HEADERS"

    def write(self, tmp_path: Path, tail: str, options: str = OPT_OUT) -> None:
        described = {"component": {"name": "Store", "interface": [declare("local", "Level")]}}
        (tmp_path / "store.ddd.json").write_text(json.dumps(described, indent=2), encoding="utf-8")
        (tmp_path / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        # Includes the header generated for it, which is what the propagation is for.
        (tmp_path / "store.c").write_text('#include "Store.h"\n', encoding="utf-8")
        (tmp_path / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.30)
project(Propagation LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_library(store STATIC store.c)
ddd_add_component(store JSON "{(tmp_path / "store.ddd.json").as_posix()}")
add_executable(img main.c)
target_link_libraries(img PRIVATE store)
ddd_generate(img
             NAME StoreDevice
             TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"{options})
{tail.format(templates=TEMPLATES.as_posix())}
""",
            encoding="utf-8",
        )

    def test_a_component_is_not_handed_the_headers_and_says_so(self, tmp_path: Path) -> None:
        """Nothing else tells the compiler where ``Store.h`` is, so the component's own
        translation unit is where the opt-out becomes visible."""
        self.write(tmp_path, "")
        configure(tmp_path, tmp_path / "build")
        run = cmake("--build", str(tmp_path / "build"), cwd=tmp_path)
        assert run.returncode != 0, "the headers were propagated after all"
        assert "Store.h" in run.stdout + run.stderr

    def test_linking_them_by_hand_is_what_the_page_tells_a_project_to_do(
        self, tmp_path: Path
    ) -> None:
        """The interface library is still there and still carries the include directory; what
        ``NO_PROPAGATE_HEADERS`` withdraws is only the automatic link into every component."""
        self.write(tmp_path, "target_link_libraries(store PRIVATE img_ddd_headers)")
        configure(tmp_path, tmp_path / "build")
        build(tmp_path / "build")
        assert (tmp_path / "build" / "ddd" / "img" / "Store.h").is_file()

    def test_a_second_image_may_not_hand_the_components_a_second_set(self, tmp_path: Path) -> None:
        """Two images propagating would give one component two sets of headers, and whichever
        include directory came first would silently decide which interface it compiles
        against. The second call refuses, naming the first image."""
        self.write(
            tmp_path,
            "add_executable(second.elf main.c)\n"
            "target_link_libraries(second.elf PRIVATE store)\n"
            "ddd_generate(second.elf\n"
            "             NAME SecondDevice\n"
            '             TEMPLATE_DIRECTORY "{templates}")',
            # The first image propagates, which is the default and what makes the second's
            # propagation the ambiguity: opting *both* out is the answer the message gives.
            options="",
        )
        run = attempt(tmp_path, tmp_path / "build")
        assert run.returncode != 0, "a second image propagated its headers over the first's"
        said = " ".join(run.stderr.split())
        assert "already compile against the headers generated for" in said, said
        assert "NO_PROPAGATE_HEADERS to *both*" in said


class TestAToolOfAnotherRelease:
    """The module and the ``ddd`` it drives have to be one release.

    ``ddd cmake-dir`` and the header of the module invite a project to copy ``Ddd.cmake`` into its
    own tree, where it then sits beside whichever ``ddd`` the environment has: 0.10.0's module
    with 0.9.0's tool, say. The module asks the tool's version where it is included, and refuses
    another release. Unasked, the configure step would pass - ``schema all``, ``build-info`` and
    ``sources`` are older than either release - and the first *build* would fail with argparse's
    ``unrecognized arguments: --dictionary``, which names the option and not the mismatch behind it;
    the other way round, the build would quietly run with the old module's option set. Every other
    test in this file is the positive control: they all configure against the ``ddd`` of this tree,
    whose version the module states.
    """

    def fake_tool(self, tmp_path: Path, answer: str) -> Path:
        """A ``ddd`` that answers ``--version`` and nothing else, as the handshake needs."""
        if os.name == "nt":
            tool = tmp_path / "ddd.bat"
            tool.write_text(f"@echo {answer}\n", encoding="utf-8")
        else:
            tool = tmp_path / "ddd.sh"
            tool.write_text(f'#!/bin/sh\necho "{answer}"\n', encoding="utf-8")
            tool.chmod(0o755)
        return tool

    def write(self, tmp_path: Path) -> None:
        (tmp_path / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.20...3.30)
project(Mismatch LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
include(Ddd)
add_executable(img main.c)
""",
            encoding="utf-8",
        )

    def test_the_include_refuses_it_naming_both_versions(self, tmp_path: Path) -> None:
        """Refused where the module is included, before a single target is defined: the
        mismatch is a property of the pair, not of anything a call says."""
        self.write(tmp_path)
        tool = self.fake_tool(tmp_path, "ddd 0.0.1")
        run = cmake(*self.arguments(tmp_path, tool), cwd=tmp_path)
        assert run.returncode != 0, "a tool of another release configured without a word"
        said = " ".join(run.stderr.split())
        assert "0.0.1" in said and __version__ in said, said
        assert tool.as_posix() in said.replace("\\", "/"), "the message does not name the tool"

    def test_one_that_does_not_say_its_release_is_warned_of(self, tmp_path: Path) -> None:
        """And no more: what is wrong with it is said by the first step that needs it. What it
        answers, another program of that name here, is passed on, read as UTF-8 like all that the
        tool says."""
        self.write(tmp_path)
        answer = "Müller's debugger 3.3"
        tool = self.fake_tool(tmp_path, answer)
        run = cmake(*self.arguments(tmp_path, tool), cwd=tmp_path)
        assert run.returncode == 0, run.stdout + run.stderr
        said = " ".join(run.stderr.split())
        assert f'Ddd.cmake: cannot tell which release "{tool.as_posix()}" is (0): {answer}' in said

    def test_a_tool_upgraded_where_it_stands_is_asked_again(self, tmp_path: Path) -> None:
        """``pip install -U`` into the environment ``DDD_EXECUTABLE`` names, or an editable
        install whose checkout moved on: the same path answers with another release. The
        handshake was kept in the cache by the path, so the configure of the same tree went on
        as if nothing had changed, and only a fresh build tree refused the pair. A wrapper
        reading its release from a file beside it is that tool: the wrapper itself keeps its
        size and its time, so nothing short of asking it tells the two answers apart."""
        self.write(tmp_path)
        arguments = self.wrapped(tmp_path)
        first = cmake(*arguments, cwd=tmp_path)
        assert first.returncode == 0, first.stdout + first.stderr
        (tmp_path / "release.txt").write_text("ddd 0.0.1\n", encoding="utf-8")
        again = cmake(*arguments, cwd=tmp_path)
        assert again.returncode != 0, "a tool upgraded in place configured without a word"
        said = " ".join(again.stderr.split())
        assert "0.0.1" in said and __version__ in said, said

    def test_a_configure_asks_once_however_often_the_module_is_included(
        self, tmp_path: Path
    ) -> None:
        """The module has no include guard, and a project may include it in every directory
        that calls it: the question was asked at each include. A global property keeps the
        answer for the configure run alone, so the next configure asks again."""
        self.write(tmp_path)
        (tmp_path / "sub").mkdir()
        (tmp_path / "sub" / "CMakeLists.txt").write_text("include(Ddd)\n", encoding="utf-8")
        listing = tmp_path / "CMakeLists.txt"
        listing.write_text(
            listing.read_text(encoding="utf-8") + "add_subdirectory(sub)\ninclude(Ddd)\n",
            encoding="utf-8",
        )
        arguments = self.wrapped(tmp_path)
        asked = tmp_path / "asked.txt"
        first = cmake(*arguments, cwd=tmp_path)
        assert first.returncode == 0, first.stdout + first.stderr
        assert len(asked.read_text(encoding="utf-8").splitlines()) == 1
        again = cmake(*arguments, cwd=tmp_path)
        assert again.returncode == 0, again.stdout + again.stderr
        assert len(asked.read_text(encoding="utf-8").splitlines()) == 2

    def wrapped(self, tmp_path: Path) -> tuple[str, ...]:
        """A configure of ``tmp_path`` with a ``ddd`` wrapper that answers ``--version`` with
        what ``release.txt`` beside it says - this release, until a test writes another - and
        notes each time it is asked in ``asked.txt``."""
        if os.name == "nt":
            tool = tmp_path / "ddd.bat"
            tool.write_text(
                '@echo asked>>"%~dp0asked.txt"\n@type "%~dp0release.txt"\n', encoding="utf-8"
            )
        else:
            tool = tmp_path / "ddd.sh"
            tool.write_text(
                '#!/bin/sh\necho asked >> "$(dirname "$0")/asked.txt"\n'
                'cat "$(dirname "$0")/release.txt"\n',
                encoding="utf-8",
            )
            tool.chmod(0o755)
        (tmp_path / "release.txt").write_text(f"ddd {__version__}\n", encoding="utf-8")
        return self.arguments(tmp_path, tool)

    @staticmethod
    def arguments(tmp_path: Path, tool: Path) -> tuple[str, ...]:
        """A configure of ``tmp_path`` with ``tool`` for its ``ddd``."""
        return (
            "-S",
            str(tmp_path),
            "-B",
            str(tmp_path / "build"),
            "-G",
            "Ninja",
            f"-DCMAKE_MAKE_PROGRAM={NINJA}",
            f"-DDDD_EXECUTABLE={tool.as_posix()}",
            *compiler(),
        )


class TestAVariableOfTheProjectNamedLikeOneOfTheModule:
    """An option of a project may have the name of a variable of the module, ``images`` say.

    CMake finds a cache variable, as an option is one, by whatever reads its name where nothing has
    set it. ``get_property()`` takes its variable away where the property is not set, and ``set()``
    does where it is given an empty list without quotes. So an option called ``images`` or ``names``
    stopped the configure, on a target ``ON``, and one called ``generate_options`` had the tool
    called with an argument ``ON``.
    """

    MODULE = (ROOT / "cmake" / "Ddd.cmake").read_text(encoding="utf-8")
    FOR_WHAT_MAY_BE_UNSET = ("its_", "is_")
    """How the names begin into which it reads a property all the same, since no option has one."""

    @staticmethod
    def written(story: Story) -> dict[str, str]:
        """What a configure leaves for the build: its rules, and the files of the module."""
        rules = story.build_dir / "build.ninja"
        files = [path for path in (story.build_dir / "ddd").rglob("*") if path.is_file()]
        return {path.as_posix(): path.read_text(encoding="utf-8") for path in (rules, *files)}

    @pytest.mark.parametrize(
        "shape",
        [
            pytest.param(Shape(), id="collected", marks=pytest.mark.needs_cmake_3_30),
            pytest.param(
                Shape(address_map=True),
                id="with an address map",
                marks=pytest.mark.needs_cmake_3_30,
            ),
            pytest.param(
                Shape(project=True, registered=False, includes=("components/*.ddd.json",)),
                id="given a project",
            ),
        ],
    )
    def test_the_build_is_what_it_is_without_them(self, tmp_path: Path, shape: Shape) -> None:
        """The project has one of each word that the module says, but for the names above."""
        words = set(re.findall(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)*\b", self.MODULE))
        assert {"images", "names", "generate_options"} < words
        names = sorted(word for word in words if not word.startswith(self.FOR_WHAT_MAY_BE_UNSET))
        story = Story(tmp_path, shape, "Ninja")
        without = self.written(story)
        shutil.rmtree(story.build_dir)
        listing = tmp_path / "CMakeLists.txt"
        head, included, tail = listing.read_text(encoding="utf-8").partition("include(Ddd)\n")
        options = f"""foreach(name IN ITEMS {" ".join(names)})
  option(${{name}} "" ON)
endforeach()
"""
        listing.write_text(head + included + options + tail, encoding="utf-8")
        story.reconfigure()
        assert self.written(story) == without

    def test_it_reads_a_property_into_no_other_name(self) -> None:
        """But by a function of its own, which leaves the variable empty, or to ask whether the
        property is set."""
        read = re.findall(r"^ *get_property\((\S+) (.*)\)$", self.MODULE, re.MULTILINE)
        assert ("is_multi_config", "GLOBAL PROPERTY GENERATOR_IS_MULTI_CONFIG") in read
        assert [
            name
            for name, asked in read
            if not name.startswith((*self.FOR_WHAT_MAY_BE_UNSET, "_ddd_"))
            and not asked.endswith(" SET")
        ] == []


class TestTheOldestCMake:
    """The module takes CMake 3.20, and 3.30 where the components of an image are collected, and
    says so where it is given an older one, before anything of that one's own fails.

    The older one is played here, by the version it states, which is all that the module reads. ci
    runs this file with a real 3.20 and a real 3.30 besides: the ``cmake`` job of ``ci.yml``.
    """

    def said(self, tmp_path: Path, version: str, tail: str) -> str:
        """What stops the configure of a project that includes the module under this version, and
        goes on with ``tail``."""
        described = {"component": {"name": "Store", "interface": [declare("local", "Level")]}}
        (tmp_path / "store.ddd.json").write_text(json.dumps(described), encoding="utf-8")
        (tmp_path / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        (tmp_path / "CMakeLists.txt").write_text(
            f"""cmake_minimum_required(VERSION 3.20...3.30)
project(Old LANGUAGES C)
list(APPEND CMAKE_MODULE_PATH "{(ROOT / "cmake").as_posix()}")
set(CMAKE_VERSION {version})
include(Ddd)
add_library(store INTERFACE)
add_executable(img main.c)
{tail}
""",
            encoding="utf-8",
        )
        return stopped(attempt(tmp_path, tmp_path / "build"))

    def test_one_older_than_3_20_is_refused_where_the_module_is_included(
        self, tmp_path: Path
    ) -> None:
        assert (
            "Ddd.cmake requires CMake 3.20 or newer (found 3.19.8): it relies on cmake_path() and "
            "string(JSON)."
        ) in self.said(tmp_path, "3.19.8", 'message(FATAL_ERROR "the module took it")')

    @pytest.mark.parametrize(
        ("function", "call"),
        [
            pytest.param("ddd_add_component", "store JSON store.ddd.json", id="registering"),
            pytest.param(
                "ddd_generate",
                f'img TEMPLATE_DIRECTORY "{TEMPLATES.as_posix()}"',
                id="collecting",
            ),
        ],
    )
    def test_one_older_than_3_30_is_refused_where_components_are_collected(
        self, tmp_path: Path, function: str, call: str
    ) -> None:
        assert (
            f"{function}: collecting the DDD descriptions through the link graph requires CMake "
            "3.30 or newer (found 3.29.9): it relies on the TRANSITIVE_LINK_PROPERTIES feature. An "
            "older CMake would silently collect an incomplete set of components. Pass a ready "
            "made project description with PROJECT to ddd_generate() instead."
        ) in self.said(tmp_path, "3.29.9", f"{function}({call})")

    def test_a_project_file_takes_no_more_of_cmake_than_before(self, tmp_path: Path) -> None:
        """3.20, where what is asked of the packages takes 3.30, as a component does. The older one
        is played by its version, and by two commands that it does not have as the module uses
        them."""
        case = TestWhichDirectoriesAreSearchedLast
        older = """set(CMAKE_VERSION 3.20.0)
foreach(command IN ITEMS define_property cmake_policy)
  cmake_language(EVAL CODE "function(${command})
    message(FATAL_ERROR \\"${command} is newer\\")
  endfunction()")
endforeach()
"""
        given = case.IMAGE + case.CALL.replace("TEMPLATE_", "PROJECT given.ddd.json TEMPLATE_")
        case.write(
            tmp_path,
            older + "add_subdirectory(product)\n",
            directories={"product": case.HAL + given.replace("given", "../given")},
        )
        configure(tmp_path, tmp_path / "build")
        assert case.definitions(tmp_path / "build") == {"img": ["img"]}


@pytest.mark.needs_cmake_3_30
class TestTheA2lModuleFragment:
    """``A2L_MODULE_FRAGMENT``: a project's file pasted at the head of the a2l's ``MODULE``.

    The shipped example, built twice over: with the a2l written before the link, and with
    ``ADDRESS_MAP`` naming a map in the build tree - seeded empty at configure time, which is all
    this needs - so that it is written after the link, by the step of its own. Each is told the way
    the stale-build tests tell theirs: build, build again, edit an input, and read what the build
    did.
    """

    TEXT = '/begin A2ML\n  block "IF_DATA" taggedunion if_data {\n  };\n/end A2ML\n'

    def write(self, tmp_path: Path, keywords: str) -> Path:
        source = example_project(tmp_path)
        (source / "module.a2l").write_text(self.TEXT, encoding="utf-8")
        listing = source / "CMakeLists.txt"
        text = listing.read_text(encoding="utf-8")
        assert text.count("NAME DemoDevice\n") == 1, "the example no longer names the device so"
        listing.write_text(
            text.replace("NAME DemoDevice\n", f"NAME DemoDevice\n             {keywords}\n"),
            encoding="utf-8",
        )
        return source

    @pytest.mark.parametrize(
        "address_map", [False, True], ids=["before-the-link", "after-the-link"]
    )
    def test_the_fragment_is_once_the_head_of_the_module_and_an_edit_to_it_writes_the_a2l_again(
        self, tmp_path: Path, address_map: bool
    ) -> None:
        step = "Reading the addresses of the a2l out of the address map"
        keywords = 'A2L_MODULE_FRAGMENT "${CMAKE_CURRENT_SOURCE_DIR}/module.a2l"'
        if address_map:
            keywords += ' ADDRESS_MAP "${CMAKE_CURRENT_BINARY_DIR}/map.json"'
        source = self.write(tmp_path, keywords)
        build_dir = tmp_path / "build"
        configure(source, build_dir)
        first = build(build_dir)
        a2l = build_dir / "ddd" / "firmware.elf" / "DemoDevice.a2l"
        content = read_a2l(a2l)
        assert content.count(self.TEXT) == 1
        opening = content.index("  /begin MODULE DemoDevice")
        assert content.index(self.TEXT) == content.index("\n", opening) + 1
        assert content.index(self.TEXT) < content.index("/begin MOD_COMMON")
        assert content.index(self.TEXT) < content.index("/end MODULE")
        assert (step in first) is address_map
        # Nothing to do the second time: the fragment is an input, not a reason to run.
        assert "ninja: no work to do." in build(build_dir)

        set_back(tmp_path)
        edited = self.TEXT + "/* a project's own line */\n"
        (source / "module.a2l").write_text(edited, encoding="utf-8")
        rebuilt = build(build_dir)
        assert (step in rebuilt) is address_map
        rewritten = read_a2l(a2l)
        assert rewritten.count(edited) == 1
        assert rewritten.count("/begin A2ML") == 1

    def test_no_fragment_writes_the_module_as_it_was(self, tmp_path: Path) -> None:
        configure(EXAMPLES / "cmake", tmp_path / "build")
        build(tmp_path / "build")
        a2l = tmp_path / "build" / "ddd" / "firmware.elf" / "DemoDevice.a2l"
        assert "A2ML" not in read_a2l(a2l)

    def test_a_fragment_the_a2l_does_not_take_is_refused_at_configure_time(
        self, tmp_path: Path
    ) -> None:
        source = self.write(
            tmp_path, 'A2L_MODULE_FRAGMENT "${CMAKE_CURRENT_SOURCE_DIR}/module.a2l" NO_A2L'
        )
        run = attempt(source, tmp_path / "build")
        assert run.returncode != 0, run.stdout + run.stderr
        assert (
            "ddd_generate: A2L_MODULE_FRAGMENT cannot be given together with NO_A2L: the "
            "fragment is the a2l's." in " ".join(run.stderr.split())
        )

    def test_a_missing_fragment_is_refused_at_configure_time(self, tmp_path: Path) -> None:
        source = self.write(
            tmp_path, 'A2L_MODULE_FRAGMENT "${CMAKE_CURRENT_SOURCE_DIR}/nosuch.a2l"'
        )
        run = attempt(source, tmp_path / "build")
        assert run.returncode != 0, run.stdout + run.stderr
        assert (
            f'ddd_generate: the file "{(source / "nosuch.a2l").as_posix()}" does not exist.'
            in " ".join(run.stderr.split())
        )


@pytest.mark.parametrize("tool", [CMAKE, NINJA, MAKE_PROGRAMS[MAKE], str(DDD)])
def test_the_tools_this_module_runs_exist(tool: str) -> None:
    """Said out loud, so that a missing tool is this failure and not a hundred cryptic ones.
    The make is the one no requirements file installs: GNU make on Linux, and on Windows the
    ``mingw32-make`` of the MinGW whose gcc the suite compiles with."""
    assert Path(tool).is_file(), f"{tool} is not installed in this environment"


def test_the_cmake_these_tests_run_is_the_one_of_this_environment() -> None:
    """The wheel that the requirements ask for, or the older one that ci's ``cmake`` job installs
    over it. A runner has a CMake of its own as well, and tests that ran that one would say of
    each release what is true of the runner's. An environment without a wheel of it has the one on
    the path, and nothing to hold that to."""
    run = subprocess.run([CMAKE, "--version"], capture_output=True, text=True, check=True)
    said = re.match(r"cmake version (\d+\.\d+\.\d+)", run.stdout)
    assert said is not None, run.stdout
    wheel = next(iter(importlib.metadata.distributions(name="cmake")), None)
    if wheel is not None:
        assert wheel.version.split(".")[:3] == said[1].split("."), f"{CMAKE} is no {wheel.version}"


def test_a_c_compiler_this_module_builds_with_exists() -> None:
    """The fifth tool, which the four above leave out.

    Every test here configures and builds, so cmake needs a C compiler; without one the first
    ``configure()`` fails inside its own assertion and prints cmake's whole output, which
    says what is missing somewhere in forty lines. ``compiler()`` picks MinGW's gcc when MSVC
    is not set up and otherwise leaves the choice to cmake, so either one being on the path
    is what this module needs.
    """
    assert shutil.which("cl") or shutil.which("gcc"), (
        "no C compiler on the path: cmake needs one to configure, and every test in this "
        "module configures. Install MinGW's gcc or run from an MSVC developer shell"
    )


def test_the_module_reads_a_description_s_name_as_the_tool_does(tmp_path: Path) -> None:
    """``ddd_add_component`` refuses a file not named as a description by the module's own test of
    a name, held here to the tool's (:func:`ddd.loading.named_as_a_description`) over the table the
    pre-commit hook's test reads too: in any case, and nothing the tool does not read as one."""
    module = (ROOT / "cmake" / "Ddd.cmake").as_posix()
    calls = "".join(
        f'_ddd_is_description(named "{name}")\nmessage(STATUS "named {name} ${{named}}")\n'
        for name in DESCRIPTION_NAMES
    )
    script = tmp_path / "names.cmake"
    script.write_text(f'include("{module}")\n{calls}', encoding="utf-8")
    run = cmake(f"-DDDD_EXECUTABLE={DDD.as_posix()}", "-P", str(script), cwd=tmp_path)
    assert run.returncode == 0, run.stdout + run.stderr
    said = dict(
        line.removeprefix("-- named ").rsplit(" ", 1)
        for line in run.stdout.splitlines()
        if line.startswith("-- named ")
    )
    assert said == {
        name: "TRUE" if named_as_a_description(PurePosixPath(name).name) else "FALSE"
        for name in DESCRIPTION_NAMES
    }


MAKEFILE_OPENING = "# GNU make, or mingw32-make on Windows."
"""The first line of the build page's makefile, by which :func:`documented_block` finds it."""


@dataclass(frozen=True)
class MakeRun:
    """One run of the page's makefile: what it printed, and whether it succeeded."""

    code: int
    output: str


class TestTheMakefileOnTheBuildPage:
    """The section for a build make drives gives a makefile, and this runs it rather than reads it.

    The block is read out of the page, written into a copy of the cmake example's sources beside
    the description and template directories, and run with the make and the compiler the rest of
    this module builds with: GNU make and gcc on linux, ``mingw32-make`` and MinGW's gcc on
    windows. What each host gets is asserted: the image's own story everywhere - the first build
    generates, compiles and links, a second has nothing to do, an edit of a description
    generates again and compiles what the change reaches - and the a2l where the toolchain links
    ELF, as linux's does, or the step after the link refusing the image in the reader's words
    where it links PE, as MinGW's does. A test that skipped would report success without having
    run.
    """

    IMAGE = "build/firmware.elf"

    @staticmethod
    def project(tmp_path: Path) -> Path:
        """The example's own sources and the page's makefile, beside the demo's descriptions and
        the templates, which the makefile reaches by ``../demo`` and ``../templates``."""
        source = tmp_path / "example"
        shutil.copytree(EXAMPLES / "cmake", source)
        (source / "CMakeLists.txt").unlink()
        shutil.copytree(EXAMPLES / "demo", tmp_path / "demo")
        shutil.copytree(TEMPLATES, tmp_path / "templates")
        (source / "Makefile").write_text(documented_block(MAKEFILE_OPENING), encoding="utf-8")
        return source

    @staticmethod
    def make(source: Path, *goals: str) -> MakeRun:
        """One make in ``source``, then the tree set back, so that what is edited or written next
        is newer to the second on a host whose make compares no finer. A make that succeeds has
        each a2l in ``build``, where the makefile writes, read by the reader of the tests."""
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"}
        run = subprocess.run(
            [make_program(), f"DDD={DDD}", *goals],
            cwd=source,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if run.returncode == 0:
            read_every_a2l(source / "build")
        set_back(source.parent)
        return MakeRun(run.returncode, run.stdout + run.stderr)

    @staticmethod
    def edit_a_description(source: Path) -> None:
        """A change the generated c carries: a variable's description, written into its header."""
        description = source.parent / "demo" / "components" / "controller.ddd.json"
        text = description.read_text(encoding="utf-8")
        phrase = "Measurement used as the input quantity of AxisA"
        assert phrase in text, "the demo's controller no longer has that description"
        description.write_text(text.replace(phrase, "Measurement used as the input of AxisA"))

    @staticmethod
    def a2l(source: Path) -> Path:
        return source / "build" / "gen" / "DemoDevice.a2l"

    def test_the_gcc_it_compiles_with_is_on_the_path(self) -> None:
        assert shutil.which("gcc"), "the makefile on the page compiles with gcc"

    def test_the_first_build_generates_compiles_and_links(self, tmp_path: Path) -> None:
        source = self.project(tmp_path)
        run = self.make(source, self.IMAGE)
        assert run.code == 0, run.output
        assert "generate c " in run.output, run.output
        for name in ("main", "controller", "event_logger", "sensor_hub", "user_interface"):
            assert f"-o build/{name}.o" in run.output, run.output
        assert "-o build/ddd_globals.o" in run.output, run.output
        assert f"-o {self.IMAGE}" in run.output, run.output
        generated = source / "build" / "gen"
        assert (generated / "ddd_globals.c").is_file()
        assert (generated / "Controller.h").is_file()
        assert (source / self.IMAGE).is_file()

    def test_a_second_build_has_nothing_to_do(self, tmp_path: Path) -> None:
        source = self.project(tmp_path)
        assert self.make(source, self.IMAGE).code == 0
        again = self.make(source, self.IMAGE)
        assert again.code == 0, again.output
        assert "generate" not in again.output, again.output
        assert " -c " not in again.output, again.output
        assert f"-o {self.IMAGE}" not in again.output, again.output

    def test_an_edit_of_a_description_generates_again_and_compiles_what_it_reaches(
        self, tmp_path: Path
    ) -> None:
        source = self.project(tmp_path)
        assert self.make(source, self.IMAGE).code == 0
        self.edit_a_description(source)
        run = self.make(source, self.IMAGE)
        assert run.code == 0, run.output
        assert "generate c " in run.output, run.output
        assert "-c components/controller.c " in run.output, run.output
        assert f"-o {self.IMAGE}" in run.output, run.output
        assert "components/sensor_hub.c" not in run.output, "its header did not change"
        again = self.make(source, self.IMAGE)
        assert "generate" not in again.output and " -c " not in again.output, again.output

    def test_a_parallel_make_compiles_every_object_whose_header_changed(
        self, tmp_path: Path
    ) -> None:
        """The headers the generation writes are no rule's outputs, so a make that runs rules
        side by side looks at one before the generation has finished: after an edit it
        compiled the globals alone and linked the stale objects of the components. The page's
        makefile runs its rules one at a time, and the build after the edit is whole."""
        source = self.project(tmp_path)
        assert self.make(source, self.IMAGE).code == 0
        self.edit_a_description(source)
        run = self.make(source, "-j4", self.IMAGE)
        assert run.code == 0, run.output
        for name in ("controller", "event_logger", "user_interface", "ddd_globals"):
            assert f"-o build/{name}.o" in run.output, run.output
        again = self.make(source, self.IMAGE)
        assert " -c " not in again.output, "the build left an object for the next one"

    RECORD = "build/gen/ddd-build.json"
    PROJECT_TEXT = "Demonstration project showing every kind of data object"

    @staticmethod
    def linked_elf(source: Path) -> bool:
        """Whether the host's toolchain linked an ELF image, which is what DDD reads: the image's
        own first four bytes say, as :meth:`FromTheImage.linked_elf` reads them - not make's exit
        status, which a makefile that never wrote the a2l would leave at 0."""
        image = source / TestTheMakefileOnTheBuildPage.IMAGE
        assert image.is_file(), "the image goal left no image"
        return image.read_bytes()[:4] == b"\x7fELF"

    @staticmethod
    def edit_the_projects_description(source: Path) -> None:
        """An edit the a2l carries and no c file does: the project's own ``description``."""
        project = source.parent / "demo" / "demo.ddd.json"
        text = project.read_text(encoding="utf-8")
        assert TestTheMakefileOnTheBuildPage.PROJECT_TEXT in text, "the demo's description moved"
        project.write_text(
            text.replace(TestTheMakefileOnTheBuildPage.PROJECT_TEXT, "Demonstration, every kind"),
            encoding="utf-8",
        )

    def image_built(self, tmp_path: Path) -> tuple[Path, bool]:
        """The project with its image goal built, and whether that image is ELF."""
        source = self.project(tmp_path)
        assert self.make(source, self.IMAGE).code == 0
        return source, self.linked_elf(source)

    def test_the_a2l_is_written_out_of_the_image_where_it_is_elf_and_refused_where_it_is_pe(
        self, tmp_path: Path
    ) -> None:
        source, elf = self.image_built(tmp_path)
        run = self.make(source)
        if elf:
            assert run.code == 0, run.output
            assert "generate a2l " in run.output, run.output
            read_a2l(self.a2l(source))
            assert (source / self.RECORD).is_file()
            again = self.make(source)
            assert "generate" not in again.output and " -c " not in again.output, again.output
        else:
            assert run.code != 0, run.output
            assert NOT_ELF in run.output, run.output
            assert not self.a2l(source).exists()

    def test_an_edit_that_reaches_the_a2l_and_no_c_file_writes_the_a2l_alone(
        self, tmp_path: Path
    ) -> None:
        """The project's own description is in the a2l and in no generated c: the step after
        the link runs again, the a2l holds the new text, and nothing is compiled or linked."""
        source, elf = self.image_built(tmp_path)
        if not elf:
            assert NOT_ELF in self.make(source).output
            return
        assert self.make(source).code == 0
        assert self.PROJECT_TEXT in read_a2l(self.a2l(source))
        self.edit_the_projects_description(source)
        run = self.make(source)
        assert run.code == 0, run.output
        assert "generate a2l " in run.output, run.output
        assert " -c " not in run.output and f"-o {self.IMAGE}" not in run.output, run.output
        text = read_a2l(self.a2l(source))
        assert "Demonstration, every kind" in text
        assert self.PROJECT_TEXT not in text

    def test_generate_c_runs_at_each_make_after_an_edit_that_changes_none_of_what_it_writes(
        self, tmp_path: Path
    ) -> None:
        """DDD writes no file whose content would not change, so ``ddd_globals.c`` stays older
        than the description, and the rule that names it runs the generation again at each make
        - and compiles and links nothing."""
        source = self.project(tmp_path)
        assert self.make(source, self.IMAGE).code == 0
        self.edit_the_projects_description(source)
        for _ in range(3):
            run = self.make(source, self.IMAGE)
            assert run.code == 0, run.output
            assert "generate c " in run.output, run.output
            assert " -c " not in run.output and f"-o {self.IMAGE}" not in run.output, run.output

    def test_generate_a2l_runs_at_each_make_after_a_relink_that_leaves_every_variable_in_place(
        self, tmp_path: Path
    ) -> None:
        """The a2l comes out as it was, so it is not written and stays older than the image,
        until an edit changes it. Where the image is not ELF there is no a2l to see this of:
        the host's step refuses the image, as the test above holds."""
        source, elf = self.image_built(tmp_path)
        if not elf:
            assert NOT_ELF in self.make(source).output
            return
        assert self.make(source).code == 0
        main = source / "main.c"
        main.write_text(main.read_text(encoding="utf-8"), encoding="utf-8")
        linked = self.make(source)
        assert f"-o {self.IMAGE}" in linked.output and "generate a2l " in linked.output
        for _ in range(2):
            run = self.make(source)
            assert "generate a2l " in run.output, run.output
            assert " -c " not in run.output and f"-o {self.IMAGE}" not in run.output, run.output
        self.edit_the_projects_description(source)
        assert "generate a2l " in self.make(source).output
        assert "generate a2l " not in self.make(source).output

    def test_a_description_dropped_from_the_project_is_not_seen_until_the_generation_is_asked(
        self, tmp_path: Path
    ) -> None:
        """Nothing is newer than the outputs, so make has nothing to do and the dropped
        component's header stands. Removing ``ddd_globals.c`` has the next make generate again,
        and the header goes, as every file the project no longer has."""
        source = self.project(tmp_path)
        extra = {
            "component": {
                "name": "Extra",
                "interface": [
                    declare("local", "ExtraCount"),
                ],
            }
        }
        description = tmp_path / "demo" / "components" / "extra.ddd.json"
        description.write_text(json.dumps(extra, indent=2), encoding="utf-8")
        assert self.make(source, self.IMAGE).code == 0
        header = source / "build" / "gen" / "Extra.h"
        assert header.is_file()
        description.unlink()
        run = self.make(source, self.IMAGE)
        assert run.code == 0 and "generate" not in run.output, run.output
        assert header.is_file()
        (source / "build" / "gen" / "ddd_globals.c").unlink()
        run = self.make(source, self.IMAGE)
        assert run.code == 0 and "generate c " in run.output, run.output
        assert not header.exists()

    def test_a_generated_file_deleted_by_hand_stops_the_build_until_the_globals_are_deleted(
        self, tmp_path: Path
    ) -> None:
        source = self.project(tmp_path)
        assert self.make(source, self.IMAGE).code == 0
        generated = source / "build" / "gen"
        (generated / "ddd_types.h").unlink()
        stopped = self.make(source, self.IMAGE)
        assert stopped.code != 0 and "ddd_types.h" in stopped.output, stopped.output
        (generated / "ddd_globals.c").unlink()
        mended = self.make(source, self.IMAGE)
        assert mended.code == 0, mended.output
        assert (generated / "ddd_types.h").is_file()

    def test_a_template_in_a_subdirectory_is_not_seen(self, tmp_path: Path) -> None:
        """The module collects the templates recursively and ``wildcard`` does not. A template
        of the directory's own level is seen: the control that the rule reads the templates."""
        source = self.project(tmp_path)
        parts = tmp_path / "templates" / "parts"
        parts.mkdir()
        part = parts / "note.jinja2"
        part.write_text("{# a template nothing renders #}\n", encoding="utf-8")
        assert self.make(source, self.IMAGE).code == 0
        part.write_text("{# edited #}\n", encoding="utf-8")
        assert "generate" not in self.make(source, self.IMAGE).output
        macros = tmp_path / "templates" / "_macros.jinja2"
        macros.write_text(macros.read_text(encoding="utf-8") + "{# edited #}\n", encoding="utf-8")
        assert "generate c " in self.make(source, self.IMAGE).output

    def test_the_record_is_written_once(self, tmp_path: Path) -> None:
        """Nothing in it comes from what the project holds, so an edit of the project does
        not write it again; deleting it does."""
        source = self.project(tmp_path)
        assert self.make(source, self.RECORD).code == 0
        record = source / self.RECORD
        written = record.read_bytes()
        self.edit_the_projects_description(source)
        run = self.make(source, self.RECORD)
        assert run.code == 0 and "build-info" not in run.output, run.output
        assert record.read_bytes() == written
        record.unlink()
        assert "build-info" in self.make(source, self.RECORD).output
        assert record.read_bytes() == written

    def test_no_rule_names_the_tool_and_the_a2l_does_not_read_the_templates(self) -> None:
        rules = [
            line
            for line in documented_block(MAKEFILE_OPENING).splitlines()
            if re.match(r"[^\s#>.][^=]*:(?!=)", line)
        ]
        assert rules, "no rule found"
        assert not [rule for rule in rules if "$(DDD)" in rule], rules
        (a2l,) = [rule for rule in rules if rule.startswith("$(GEN)/DemoDevice.a2l")]
        assert "TEMPLATE" not in a2l and "$(DESCRIPTIONS)" in a2l, a2l
        (generation,) = [rule for rule in rules if rule.startswith("$(GEN)/ddd_globals.c")]
        assert "$(DESCRIPTIONS)" in generation and "$(TEMPLATE_FILES)" in generation, generation
        (record,) = [rule for rule in rules if rule.startswith("$(GEN)/ddd-build.json")]
        assert record.split(":", 1)[1].strip() == "| $(GEN)/ddd_globals.c", record

    def test_the_check_target_checks_the_project(self, tmp_path: Path) -> None:
        source = self.project(tmp_path)
        run = self.make(source, "check")
        assert run.code == 0, run.output
        assert "consistent" in run.output, run.output

    def test_no_recipe_line_asks_the_shell_for_anything_but_a_program_and_its_arguments(
        self,
    ) -> None:
        """The lines run under ``/bin/sh`` on linux and under whatever shell ``mingw32-make``
        takes on windows, which no one can run from here: each is one of the tools the page
        names - ``$(DDD)``, ``$(CC)`` - and its arguments, with no shell syntax in them. They
        start with ``>``, the makefile's ``.RECIPEPREFIX``: the page cannot carry a tab."""
        recipes = [
            line.removeprefix(">").strip()
            for line in documented_block(MAKEFILE_OPENING).splitlines()
            if line.startswith(">")
        ]
        assert ".RECIPEPREFIX = >" in documented_block(MAKEFILE_OPENING).splitlines()
        assert len(recipes) == 7, recipes
        for line in recipes:
            assert line.split(" ", 1)[0] in {"$(DDD)", "$(CC)"}, line
            bare = re.sub(r"\$[(@<][A-Za-z]*\)?", "", line)
            assert not re.search(r"[&|;<>`'\"*?~\\]|\s\$\s", bare), line
