"""The transcripts of the documentation are re-run, and have to print what they show.

A page that says "this is the actual output of the tool" makes a claim that rots the moment
a check is added or a message is reworded, and nobody re-reads every page after every
release. So every ``$ ddd ...`` command a page runs over the shipped examples is run here,
in a scratch copy of ``examples/``, and its output is compared line by line with the lines
the page shows beneath it.

Four conventions keep the transcripts honest without making them unreadable:

* a line that is only ``...`` stands for any run of lines the page left out;
* ``$ echo $?`` followed by a number pins the exit status of the command before it;
* a command carrying a trailing ``# comment`` is shown rather than run: it depends on an
  edit the prose describes, or on a set of files the page describes without shipping them;
* ``/home/you/ddd`` stands for the reader's checkout wherever a command prints an absolute
  path - both the scratch directory a page's runs happen in, and this checkout, which is
  what a command asked where the tool keeps its templates or its cmake module prints.

A transcript that shows a file being ``created`` runs against an emptied output directory,
so a page may show a first run wherever its story needs one; ``updated`` and ``unchanged``
runs see whatever the page's earlier commands left behind. A json file a command names
that the examples do not ship - an address map, say - is written from the json block the
page shows last before the command, which is where a reader would have copied it from.

A page that builds its own project - the tutorial - writes it for the reader too: a json
block whose introducing paragraph names exactly one ``*.ddd.json`` path in double backticks
is that file. A page whose commands then name one of the files it wrote is building a
project of its own, and every command of its transcripts runs, through ``bash`` in the
page's own working directory, exactly as the reader types them - globs, redirections and
``cp`` included. The commands over the shipped examples run in-process on every page, and a
page quoting a shipped file under its own name, or naming files it never writes, has its
other commands read as illustrations.

That last sentence is the hole this module used to fall through: a page whose every command
was read as an illustration was not a page that failed, it was a page that never appeared,
and nothing on it was checked at all. So a page that shows ``$ ddd`` commands now has to
re-run at least one of them. A page that runs none of them fails, naming the page and every
command it could not run, unless each of those commands carries a trailing comment - which
is how a page says that what it shows illustrates a project it describes rather than a run
its reader can reproduce.
"""

from __future__ import annotations

import contextlib
import io
import itertools
import json
import os
import re
import shlex
import shutil
import subprocess
import sysconfig
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from a2l_reader import read_a2l
from ddd.cli import main

ROOT = Path(__file__).resolve().parents[1]
PAGES = [
    *sorted(page for page in (ROOT / "docs").rglob("*.rst") if "superpowers" not in page.parts),
    ROOT / "README.md",
]

SHELL = re.compile(r"^(?P<indent>\s*)\$ (?P<command>.*)$")
ELISION = "..."
CHECKOUT = "/home/you/ddd"
NAMED_FILE = re.compile(r"``([\w./-]+\.ddd\.json)``")
OUTPUT = ("-o", "--output-dir")
"""The flags whose argument names something the command writes rather than something it reads."""
TERMINAL_WIDTH = 80
"""The width a page's transcripts are shown at, which is what argparse wraps a help text to.

Without it the width is whoever is running the suite's: captured output falls back to eighty
columns, but ``pytest -s`` in a wide terminal would rewrap ``ddd lsp --help`` and fail the page
that pins it.
"""
SCRIPTS = Path(sysconfig.get_path("scripts"))
"""Where ``ddd`` is installed for this interpreter, put first on the path of a shell run."""


@dataclass
class Transcript:
    """One documented run: where it is, what was typed, and what the page shows for it."""

    page: Path
    line: int
    command: str
    shown: list[str] = field(default_factory=list)
    status: int | None = None

    @property
    def where(self) -> str:
        return f"{self.page.relative_to(ROOT)}:{self.line}"

    @property
    def illustrative(self) -> bool:
        """A trailing comment marks a run the page shows rather than performs.

        One that depends on an edit the prose describes, or on files the page describes
        without shipping them.
        """
        return " #" in self.command

    @property
    def over_the_examples(self) -> bool:
        """Whether the run needs nothing but the shipped examples, and so runs on every page.

        A command naming a path under ``examples/`` is one, and so is a command with no file
        to find at all: ``ddd checks``, ``ddd templates-dir`` and ``ddd lsp --help`` read
        nothing, and the file ``ddd schema project -o project.schema.json`` names is one it
        writes rather than one it has to be given.
        """
        arguments = shlex.split(self.command.partition(" > ")[0])[1:]
        written = [after for flag, after in itertools.pairwise(arguments) if flag in OUTPUT]
        needed = [name for name in arguments if name.endswith(".json") and name not in written]
        return "examples/" in self.command or not needed

    def mode(self, page_writes_files: bool) -> str | None:
        """How to run this transcript: in this process, through a shell, or not at all.

        ``ddd lsp`` is the one command with no file to find that must not be run for what it
        prints: without ``--help`` it speaks the Language Server Protocol on stdin, which is a
        wait for input nobody will type - harmless under pytest's capture, and a hung suite
        under ``pytest -s``.
        """
        if self.illustrative:
            return None
        words = self.command.split()
        if words[:2] == ["ddd", "lsp"] and "--help" not in words:
            return None
        if self.over_the_examples and self.command.startswith("ddd "):
            return "process"
        return "shell" if page_writes_files else None


def shell_segments(page: Path) -> list[tuple[int, str, list[str]]]:
    """Every ``$`` line of a page with the lines shown after it, up to the end of its block.

    A block ends at the first line indented less than the command (reStructuredText) or at
    a closing fence (markdown); a blank line inside a block belongs to it.
    """
    segments: list[tuple[int, str, list[str]]] = []
    lines = page.read_text(encoding="utf-8").splitlines()
    current: list[str] | None = None
    indent = 0
    for number, text in enumerate(lines, start=1):
        stripped = text.strip()
        if current is not None:
            own_indent = len(text) - len(text.lstrip())
            if stripped.startswith("```") or (stripped and own_indent < indent):
                current = None
            elif not SHELL.match(text):
                current.append(text[indent:].rstrip())
                continue
        found = SHELL.match(text)
        if found:
            indent = len(found.group("indent"))
            current = []
            segments.append((number, found.group("command").strip(), current))
    for _, _, shown in segments:
        while shown and not shown[-1]:
            shown.pop()
    return segments


def transcripts(page: Path) -> list[Transcript]:
    """The runs of a page, each with the exit status the page pins, if it does.

    Every command is kept, ``ddd`` or not: a tutorial copies templates and lists them, and
    the shell has to see those in order. ``echo $?`` is not a run of its own but the status
    of the one before it.
    """
    found: list[Transcript] = []
    for number, command, shown in shell_segments(page):
        if command == "echo $?":
            if found and shown and shown[0].strip().isdigit():
                found[-1].status = int(shown[0])
            continue
        found.append(Transcript(page, number, command, shown))
    return found


def written_files(page: Path) -> dict[str, str]:
    """The description files a page writes for its reader, by the path the page names.

    A json block is a file when the paragraph introducing it names exactly one ``*.ddd.json``
    path in double backticks; a paragraph naming several names no single one.
    """
    lines = page.read_text(encoding="utf-8").splitlines()
    found: dict[str, str] = {}
    for number, text in enumerate(lines):
        if text.strip() != ".. code-block:: json":
            continue
        end = number
        while end > 0 and not lines[end - 1].strip():
            end -= 1
        start = end
        while start > 0 and lines[start - 1].strip():
            start -= 1
        names = NAMED_FILE.findall(" ".join(lines[start:end]))
        if len(names) != 1 or names[0].startswith("examples/"):
            continue  # several files named, or a shipped one quoted
        body: list[str] = []
        for line in lines[number + 1 :]:
            if line.strip() and not line.startswith("   "):
                break
            body.append(line[3:])
        content = "\n".join(body).strip() + "\n"
        json.loads(content)  # the page has to show valid json
        found[names[0]] = content
    return found


def json_block_before(page: Path, line: int) -> str | None:
    """The last json code block a page shows before a line, dedented."""
    lines = page.read_text(encoding="utf-8").splitlines()[: line - 1]
    starts = [
        number
        for number, text in enumerate(lines)
        if text.strip() in (".. code-block:: json", "```json")
    ]
    if not starts:
        return None
    start = starts[-1]
    body: list[str] = []
    for text in lines[start + 1 :]:
        if text.strip().startswith("```"):
            break
        if body and text.strip() and (len(text) - len(text.lstrip())) == 0:
            break
        body.append(text)
    while body and not body[0].strip():
        body.pop(0)
    indent = min(len(text) - len(text.lstrip()) for text in body if text.strip())
    return "\n".join(text[indent:] for text in body).strip() + "\n"


def prepare(transcript: Transcript, cwd: Path) -> None:
    """Puts the working directory in the state the page's reader would have it in."""
    arguments = shlex.split(transcript.command)[1:]
    for flag in OUTPUT:
        if flag in arguments and any("(created)" in line for line in transcript.shown):
            shutil.rmtree(cwd / arguments[arguments.index(flag) + 1], ignore_errors=True)
    for previous, argument in zip(["", *arguments[:-1]], arguments, strict=True):
        if previous in OUTPUT or not argument.endswith(".json"):
            continue
        if any(character in argument for character in "*?["):
            continue  # a glob names files that exist already, for the shell to expand
        target = cwd / argument
        if not target.exists() and not argument.startswith("examples/"):
            block = json_block_before(transcript.page, transcript.line)
            if block is not None:
                json.loads(block)  # the page has to show valid json
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(block, encoding="utf-8")


_PATH_CHARACTER = r"[\w./\\~-]"
"""A character that continues a path token rather than ending or starting one."""


def _replace_directory(text: str, directory: str, placeholder: str) -> str:
    """Replaces ``directory`` with ``placeholder`` everywhere it stands as a path, not a
    substring: a match has to begin a path token - the start of the string, or after
    whitespace, a quote, or another delimiter a printed path can follow - and has to be
    followed by a path separator or the end of the token.

    Without that, replacing the checkout's root when it is mounted at ``/work`` - the Docker
    test service's own mount point - also ate the ``work`` of the committed
    ``examples/pressure/work/``: its ``work`` sits after a ``/`` that belongs to the same
    token, which is a continuation, not a delimiter a path can start after.
    """
    pattern = re.compile(
        rf"(?<!{_PATH_CHARACTER}){re.escape(directory)}(?=[/\\]|(?!{_PATH_CHARACTER}))"
    )
    return pattern.sub(placeholder, text)


def normalized(text: str, cwd: Path, root: Path = ROOT) -> list[str]:
    """The printed lines as a page shows them, the scratch directory standing for the checkout.

    This checkout stands for it too: a command asked where the tool keeps its templates or its
    cmake module answers with the installation it is running from, which here is this tree.
    The tool prints paths in posix form on every platform, so both spellings of each directory
    are replaced: the native one and the posix one. ``root`` defaults to this module's own
    :data:`ROOT`, and takes another value only to make this function testable against a root
    that collides with a shipped example, such as the Docker test image's ``/work``.
    """
    directories = (str(cwd), cwd.as_posix(), str(root), root.as_posix())
    printed = []
    for line in text.splitlines():
        stripped = line.rstrip()
        for directory in directories:
            stripped = _replace_directory(stripped, directory, CHECKOUT)
        printed.append(stripped)
    while printed and not printed[-1]:
        printed.pop()
    return printed


def run(
    transcript: Transcript, cwd: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[list[str], int]:
    """Runs a ``ddd`` command in this process, output and findings merged as a terminal would.

    ``> file`` sends the payload where the page sends it - an archived dump, say - and the
    terminal then shows the findings alone, which is what the page shows too.
    """
    prepare(transcript, cwd)
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("COLUMNS", str(TERMINAL_WIDTH))
    command, _, target = transcript.command.partition(" > ")
    stream, payload = io.StringIO(), io.StringIO()
    with (
        contextlib.redirect_stdout(payload if target else stream),
        contextlib.redirect_stderr(stream),
    ):
        try:
            status = main(shlex.split(command)[1:])
        except SystemExit as usage_error:  # argparse refusing the command line
            status = int(usage_error.code or 0)
    if target:
        (cwd / target.strip()).write_text(payload.getvalue(), encoding="utf-8")
    return normalized(stream.getvalue(), cwd), status


def run_in_shell(transcript: Transcript, cwd: Path) -> tuple[list[str], int]:
    """Runs a command as the reader types it, through bash, in the page's own directory."""
    bash = shutil.which("bash")
    assert bash is not None, "the tutorial's transcripts are shell sessions; bash is needed"
    prepare(transcript, cwd)
    environment = {
        **os.environ,
        "PATH": f"{SCRIPTS}{os.pathsep}{os.environ.get('PATH', '')}",
        "PYTHONPATH": str(ROOT / "src"),
        "PYTHONUTF8": "1",
        "COLUMNS": str(TERMINAL_WIDTH),
    }
    completed = subprocess.run(
        [bash, "-c", transcript.command],
        cwd=cwd,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    return normalized(completed.stdout, cwd), completed.returncode


def matches(shown: list[str], printed: list[str]) -> bool:
    """Whether the printed lines are the shown ones, ``...`` standing for any run of lines."""
    groups = [
        list(group)
        for is_gap, group in itertools.groupby(shown, key=lambda line: line.strip() == ELISION)
        if not is_gap
    ]
    if not groups:
        return bool(shown) or not printed
    position = 0
    for index, group in enumerate(groups):
        if index == 0 and shown[0].strip() != ELISION:
            if printed[: len(group)] != group:
                return False
            position = len(group)
            continue
        window = len(group)
        found = next(
            (
                start
                for start in range(position, len(printed) - window + 1)
                if printed[start : start + window] == group
            ),
            None,
        )
        if found is None:
            return False
        position = found + window
    return shown[-1].strip() == ELISION or position == len(printed)


FILES = {page: written_files(page) for page in PAGES}


def builds_its_own_project(page: Path) -> bool:
    """Whether a page's commands run over files it wrote, which is what opts it into a shell."""
    return any(name in t.command for name in FILES[page] for t in transcripts(page))


BUILDS = {page: builds_its_own_project(page) for page in PAGES}
RUNS = {page: [t for t in transcripts(page) if t.mode(BUILDS[page]) is not None] for page in PAGES}
SHOWN = {page: [t for t in transcripts(page) if t.command.startswith("ddd ")] for page in PAGES}


def unrun(page: Path) -> list[Transcript]:
    """The commands of a page that nothing runs, on a page that runs none of them at all.

    A page that runs one of its commands has the rest read as illustrations, as it always
    has; a page that runs none has to say so command by command, so that the difference
    between "shown on purpose" and "quietly not tested" is written down rather than guessed.
    """
    if RUNS[page]:
        return []
    return [t for t in SHOWN[page] if not t.illustrative]


def never_run(page: Path) -> list[Transcript]:
    """The commands of a page that nothing runs, on a page that runs some of the others.

    The other half of :func:`unrun`. A page that runs one of its commands has the rest read
    as illustrations, and a command carrying a trailing comment says it is one; these carry
    none. They are shown to a reader as the tool's own output and are compared with no run.
    """
    if not RUNS[page]:
        return []
    running = {transcript.line for transcript in RUNS[page]}
    return [t for t in SHOWN[page] if t.line not in running and not t.illustrative]


SILENTLY_SHOWN: dict[str, int] = {
    "docs/a2l.rst": 1,
    "docs/consistency_checks.rst": 3,
    "docs/data_dictionary.rst": 1,
    "docs/faq.rst": 12,
    "docs/file_formats/component.rst": 7,
    "docs/file_formats/index.rst": 5,
    "docs/file_formats/project.rst": 6,
    "docs/file_formats/types.rst": 14,
}
"""How many ``$ ddd`` commands each page shows that nothing here re-runs: 49 of 178.

A ledger rather than a rule. The convention is that a page which runs one of its commands
has the rest read as illustrations, which is what keeps a page free to show a command whose
project it only describes - and is also how a command can be shown as the tool's output,
never compared with any, and nobody notice. Written down, the number moves only when
somebody moves it, and the diff says which page gained or lost a silent command.
"""

PINNED_EXIT_STATUSES = 6
"""How many of the documented runs pin an exit status with ``$ echo $?``.

Every run's output is compared line by line; its status is compared only where the page
shows one. Six of eighty-eight is the honest figure, and this is where it is said out loud.
"""


def test_the_commands_shown_and_never_run_are_counted() -> None:
    """The number stays visible, so that it is a decision rather than a drift."""
    measured = {
        page.relative_to(ROOT).as_posix(): len(never_run(page)) for page in PAGES if never_run(page)
    }
    assert measured == SILENTLY_SHOWN, (
        f"the count of commands shown and never run has moved: {measured}. A page that "
        f"gained one is showing output nothing compares - spell the shipped example it "
        f"reads, or end the command with a comment saying what it illustrates; a page that "
        f"lost one is good news and wants its number lowered here"
    )


def test_the_documented_runs_that_pin_an_exit_status_are_counted() -> None:
    pinned = [t.where for runs in RUNS.values() for t in runs if t.status is not None]
    assert len(pinned) == PINNED_EXIT_STATUSES, (
        f"{len(pinned)} documented runs pin an exit status, not {PINNED_EXIT_STATUSES}: "
        f"{pinned}. Add `$ echo $?` under a command whose verdict a reader relies on, and "
        f"raise the number here"
    )


@pytest.mark.parametrize(
    "page",
    [page for page, shown in SHOWN.items() if shown],
    ids=lambda page: str(page.relative_to(ROOT)),
)
def test_every_page_showing_a_command_runs_one_of_them(page: Path) -> None:
    """A page nothing on this module reaches is a page whose transcripts nothing guards."""
    listed = "\n".join(f"  {t.where}: $ {t.command}" for t in unrun(page))
    assert not listed, (
        f"{page.relative_to(ROOT)} shows commands and runs none of them, so nothing here\n"
        f"checks what it prints. Spell the shipped example a command reads - "
        f"examples/demo/demo.ddd.json rather than demo.ddd.json - or, where the page "
        f"describes\na set of files it does not ship, end the command with a comment saying "
        f"what they are:\n{listed}"
    )


@pytest.mark.parametrize(
    "page",
    [page for page, runs in RUNS.items() if runs],
    ids=lambda page: str(page.relative_to(ROOT)),
)
def test_every_documented_run_prints_what_the_page_shows(
    page: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One scratch copy of the examples per page; the page's runs happen in its order. Each a2l
    they leave in the copy is read once they are done, the ones a run through bash wrote too.
    Every ``*.a2l`` there is taken for a whole file: a page that puts a module fragment there
    names it otherwise."""
    shutil.copytree(ROOT / "examples", tmp_path / "examples")
    for name, content in FILES[page].items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(content, encoding="utf-8")
    complaints: list[str] = []
    for transcript in RUNS[page]:
        if transcript.mode(BUILDS[page]) == "process":
            printed, status = run(transcript, tmp_path, monkeypatch)
        else:
            printed, status = run_in_shell(transcript, tmp_path)
        if not matches(transcript.shown, printed):
            shown = "\n".join(transcript.shown)
            complaints.append(
                f"{transcript.where}: $ {transcript.command}\n"
                f"--- the page shows ---\n{shown}\n"
                f"--- the tool prints ---\n" + "\n".join(printed)
            )
        if transcript.status is not None and status != transcript.status:
            complaints.append(
                f"{transcript.where}: $ {transcript.command}\n"
                f"the page pins exit status {transcript.status}, the tool exits {status}"
            )
    assert not complaints, "\n\n".join(complaints)
    for written in sorted(tmp_path.rglob("*.a2l")):
        read_a2l(written)


def test_the_pages_this_module_runs_were_found() -> None:
    """Positive control: an empty parameter set is reported as a skip, not as a failure.

    Both tests above are parametrized over sets computed at import, from the pages, with a
    regex for the shell prompt. pytest answers a parametrize over nothing with one skipped
    test - "got empty parameter set" - and a green run, so a drift in how the pages spell a
    prompt, or in what counts as runnable, would silence the strongest guard in the suite
    rather than fail it. Every documented command would stop being run, and nothing would say
    so louder than a line in the summary nobody reads.
    """
    assert any(SHOWN.values()), (
        "no page is seen to show a ddd command, so the guard that every page showing one runs "
        "one of them is parametrized over nothing"
    )
    assert any(RUNS.values()), (
        "no command on any page is seen as runnable, so nothing re-runs the documentation and "
        "the transcripts are unguarded"
    )


class TestNormalized:
    """The replacement has to find the checkout's root as a path, not as a substring."""

    def test_the_root_is_replaced_only_where_it_stands_as_a_path(self, tmp_path: Path) -> None:
        """Measured in the Docker test image, where the checkout is mounted at ``/work``:
        ``/work`` is also a substring of the committed ``examples/pressure/work/``, whose
        ``work`` must survive untouched. ``/workspace/x.json`` pins the lookahead - without it,
        ``/work`` matches as a prefix of ``/workspace`` too, becoming ``/home/you/dddspace/x``.
        ``../work/x.json`` pins the lookbehind's non-``\\w`` characters - narrowed to ``\\w``
        alone, a ``.`` no longer blocks a match starting right after ``..``."""
        text = (
            "examples/pressure/work/x.json\n"
            "/work/examples/x.json\n"
            "/workspace/x.json\n"
            "../work/x.json\n"
        )
        assert normalized(text, tmp_path, root=Path("/work")) == [
            "examples/pressure/work/x.json",
            f"{CHECKOUT}/examples/x.json",
            "/workspace/x.json",
            "../work/x.json",
        ]


class TestTheMatcher:
    """The elision rule is the one thing here that could pass a stale page by accident."""

    def test_an_exact_transcript_matches_only_itself(self) -> None:
        assert matches(["a", "b"], ["a", "b"])
        assert not matches(["a", "b"], ["a", "b", "c"])
        assert not matches(["a", "b"], ["a"])

    def test_an_elision_stands_for_any_run_of_lines(self) -> None:
        assert matches(["a", "...", "d"], ["a", "b", "c", "d"])
        assert matches(["a", "...", "d"], ["a", "d"])
        assert not matches(["a", "...", "d"], ["a", "b", "c"])

    def test_an_elision_at_either_end_leaves_that_end_open(self) -> None:
        assert matches(["...", "d"], ["a", "d"])
        assert matches(["a", "..."], ["a", "b"])
        assert not matches(["...", "d"], ["a", "d", "e"])

    def test_the_shown_lines_have_to_appear_in_order(self) -> None:
        assert not matches(["b", "...", "a"], ["a", "b"])


class TestWhatIsRun:
    """What a page's command is run by, and the one command that must not be run at all."""

    @staticmethod
    def shown(command: str) -> Transcript:
        return Transcript(ROOT / "README.md", 1, command)

    def test_the_language_server_runs_only_to_print_its_help(self) -> None:
        assert self.shown("ddd lsp").mode(False) is None
        assert self.shown("ddd lsp -b build").mode(False) is None
        assert self.shown("ddd lsp --help").mode(False) == "process"

    def test_a_command_over_the_examples_runs_wherever_it_is_shown(self) -> None:
        assert self.shown("ddd check examples/demo/demo.ddd.json").mode(False) == "process"
        assert self.shown("ddd check thermostat.ddd.json").mode(False) is None
        assert self.shown("ddd check thermostat.ddd.json").mode(True) == "shell"
