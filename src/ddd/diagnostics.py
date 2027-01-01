"""Diagnostics, check registry and severity policy."""

from __future__ import annotations

import contextlib
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Final, Self

from ddd.paths import resolve_path
from ddd.pointers import BRACKETED_INDEX


class Severity(StrEnum):
    """How a finding is reported."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"
    IGNORE = "ignore"

    @property
    def rank(self) -> int:
        return _SEVERITY_RANK[self]


_NOTE_INDENT: Final = "    note: "

_CONTROL: Final = re.compile(r"[\x00-\x1f\x7f-\x9f]")
"""The control characters, C0, DEL and C1."""


def escape_control_characters(text: str) -> str:
    """``text`` with each control character - C0, DEL and C1, the line feed and the escape that
    opens a terminal sequence among them - written out as ``\\xNN``.

    How the text report prints what a finding quotes (:meth:`Diagnostic.render`): a key, a unit
    or an include is anyone's text, and printed as it was, a line feed in it made two lines of
    one finding, the second shaped as a finding of its own, while an escape sequence in it
    reached the terminal. The line ``ddd`` ends a failed run with is written so too. The rule is
    the one :mod:`ddd.elf` writes an image's names by, written again here since that module
    imports nothing of ``ddd``.
    """
    return _CONTROL.sub(lambda control: f"\\x{ord(control.group()):02x}", text)


PLUGIN_CHECK_SEPARATOR: Final = "/"
"""What separates a plugin's name from its check: ``layout/duplicate-key``.

A built-in identifier never contains it, which is what keeps the two namespaces disjoint: a
plugin cannot shadow a built-in check, two plugins cannot collide, and a severity override
naming a check with the separator in it is known to be a plugin's before any plugin is loaded.
"""

_SEVERITY_RANK: Final[dict[Severity, int]] = {
    Severity.ERROR: 0,
    Severity.WARNING: 1,
    Severity.INFO: 2,
    Severity.IGNORE: 3,
}


LISTED_LIMIT: Final = 5
"""How many names a finding spells out before it starts counting instead."""


def listed(names: Sequence[str], *, quoted: bool = True) -> str:
    """``'A', 'B' and 3 others``: enough to recognise, never a screenful. Numbers are listed
    without the quotes, ``quoted`` unset."""
    spelled = ", ".join(f"'{name}'" if quoted else name for name in names[:LISTED_LIMIT])
    rest = len(names) - LISTED_LIMIT
    return f"{spelled} and {rest} other{'s' if rest != 1 else ''}" if rest > 0 else spelled


def _refused(what: str, wanted: str, given: object) -> str:
    return f"{what} must be {wanted}, not {type(given).__name__}"


@dataclass(frozen=True, slots=True)
class CheckInfo:
    """Static description of one consistency check."""

    identifier: str
    default_severity: Severity
    """What the check is reported at where no ``-W`` says otherwise: a :class:`Severity`, which
    the entry is held to where it is made.

    ``"warning"`` is a string and no severity. A plugin's check registered with one passed
    every rule a plugin is held to, and failed the first run that reported it as an unexpected
    ``AttributeError``, and ``ddd checks`` once it had listed the built-in checks. Refused here
    with a ``TypeError``, it is the failure of the module that makes the entry, which a
    plugin's is reported as: ``plugin-invalid``, with the reason
    (:func:`ddd.plugins.load_plugin`).
    """

    description: str
    overridable: bool = True

    needs_every_component: bool = False
    """Whether the check reaches the *wrong* answer when a component is missing.

    Most checks read one file and are right about it whatever else exists. A few conclude
    something from the absence of a declaration - an input nobody produces, an output nobody
    reads, a reference to an object no component declares - and those are wrong by
    construction about a project only some of which is present. Anything that reads one file
    on its own, as the language server does when no build claims it, has to leave them out
    rather than report a finding whose only cause is what it was not shown.
    """

    comparison: bool = False
    """Whether the check grades a difference between two deliveries rather than one project.

    Only a comparison reports one - ``ddd compare``, ``ddd check --baseline`` and the Compare
    tab of ``ddd gui`` make one - and the documentation lists them apart from the consistency
    checks for that reason. The flag is what that list is derived from, so that a comparison
    check added here cannot be left out of it.
    """

    def __post_init__(self) -> None:
        if not isinstance(self.default_severity, Severity):
            what = f"the default severity of check '{self.identifier}'"
            raise TypeError(_refused(what, "a Severity", self.default_severity))


def _check(
    identifier: str,
    severity: Severity,
    description: str,
    *,
    overridable: bool = True,
    needs_every_component: bool = False,
    comparison: bool = False,
) -> CheckInfo:
    return CheckInfo(
        identifier, severity, description, overridable, needs_every_component, comparison
    )


CHECKS: Final[dict[str, CheckInfo]] = {
    check.identifier: check
    for check in (
        _check("file-not-found", Severity.ERROR, "a referenced file does not exist",
               overridable=False),
        _check("json-syntax", Severity.ERROR, "a file is not valid json", overridable=False),
        _check("file-kind", Severity.ERROR,
               "the top level key of a file names no description kind, or several",
               overridable=False),
        _check("file-extension", Severity.ERROR,
               "a description file is not named '*.ddd.json'"),
        _check("schema", Severity.ERROR, "a file does not match the DDD contract",
               overridable=False),
        _check("include-cycle", Severity.ERROR, "projects include each other recursively",
               overridable=False),
        _check("include-depth", Severity.ERROR,
               "a project's include tree goes more than 64 levels deep", overridable=False),
        _check("include-empty", Severity.ERROR, "an include pattern matches no file"),
        _check("plugin-not-found", Severity.ERROR,
               "a project names a plugin that cannot be found", overridable=False),
        _check("plugin-invalid", Severity.ERROR,
               "a plugin module does not expose a well formed PLUGIN, or two plugins claim "
               "one name", overridable=False),
        # Filed by `ddd gui` alone, which imports a plugin once for as long as it runs
        # (`ddd.gui.session`): an error, since every finding after the edit is the old code's.
        _check("plugin-changed", Severity.ERROR,
               "a plugin named by its path changed since ddd gui imported it, so ddd gui runs "
               "the old code until it is restarted"),
        _check("duplicate-component", Severity.ERROR,
               "two different files declare the same component name"),
        _check("duplicate-type", Severity.ERROR,
               "two different files declare the same type name"),
        _check("duplicate-unit", Severity.ERROR,
               "a unit is declared more than once, in one file or across files"),
        _check("duplicate-section", Severity.ERROR,
               "a memory section is declared more than once, in one file or across files"),
        _check("duplicate-constant", Severity.ERROR,
               "a constant is declared more than once, in one file or across files"),
        _check("duplicate-raster", Severity.ERROR,
               "a measurement raster is declared more than once, in one file or across files"),
        _check("duplicate-id", Severity.ERROR,
               "two data objects of one project carry the same id"),
        _check("duplicate-event", Severity.ERROR,
               "two measurement rasters claim the same event channel number"),
        _check("unknown-type", Severity.ERROR,
               "a typename names no type any file declares",
               needs_every_component=True),
        _check("unknown-unit", Severity.ERROR,
               "a unit is not in the vocabulary the project declares",
               needs_every_component=True),
        _check("unknown-section", Severity.ERROR,
               "a definition names a memory section no file declares",
               needs_every_component=True),
        _check("unknown-constant", Severity.ERROR,
               "a shape names a constant no file of the project declares",
               needs_every_component=True),
        _check("dimension-value", Severity.ERROR,
               "a shape names a constant whose value is no array length"),
        _check("unknown-raster", Severity.ERROR,
               "a definition or a component names a measurement raster no file declares",
               needs_every_component=True),
        _check("unknown-extension", Severity.ERROR,
               "an extensions block names a plugin the project does not load",
               needs_every_component=True),
        _check("section-access", Severity.ERROR,
               "a measurement is placed in a section the software cannot write, or shares a "
               "read-write one with calibration data, which the example templates define const"),
        _check("raster-kind", Severity.ERROR,
               "a raster is stated on a calibration object, which no daq list carries"),
        _check("type-kind", Severity.ERROR,
               "a declared type is used where its shape does not fit"),
        _check("type-cycle", Severity.ERROR,
               "structures nest each other, directly or through others"),
        _check("reserved-identifier", Severity.ERROR,
               "a name is a c keyword, a name <stdint.h> or <stdbool.h> declares, one c reserves "
               "where it is written for the implementation or its library, or one holding a "
               "double underscore, which DDD keeps for the names it generates"),
        _check("a2l-keyword", Severity.ERROR,
               "a name reaching the a2l is a keyword or an enumeration value of ASAP2 1.6.1"),
        _check("name-collision", Severity.ERROR,
               "two generated names collide in the same c namespace or file name, a scalar type "
               "is named like a variable or a constant, or a generated file's name is one a "
               "system keeps"),
        _check("duplicate-declaration", Severity.ERROR,
               "a component declares the same variable more than once"),
        _check("consumer-storage", Severity.ERROR,
               "an input declaration states storage that only the producing component decides"),
        _check("consumer-raster", Severity.ERROR,
               "an input declaration states a measurement raster only the producer decides"),
        _check("consumer-identity", Severity.ERROR,
               "a declaration that reads a variable states its identity"),
        _check("consumer-extension", Severity.ERROR,
               "a declaration that reads a variable states a plugin's block for it"),
        _check("multiple-producers", Severity.ERROR,
               "a variable is written by more than one component"),
        _check("missing-producer", Severity.ERROR,
               "an input variable is written by nobody, which a comparison also files for an "
               "object whose producer the candidate lost while a component still reads it",
               needs_every_component=True),
        _check("local-conflict", Severity.ERROR,
               "a component local variable is also used by another component"),
        _check("definition-mismatch", Severity.ERROR,
               "components disagree on kind, datatype, unit, scaling, shape, volatility, "
               "stated limits or referenced axes"),
        _check("enum-conflict", Severity.ERROR,
               "the same enum name is defined with different enumerators"),
        _check("unknown-reference", Severity.ERROR,
               "a curve, map or axis refers to an object that no component declares",
               needs_every_component=True),
        _check("reference-kind", Severity.ERROR,
               "a reference points at an object of the wrong kind"),
        _check("init-invalid", Severity.ERROR,
               "an initial value, an enumerator or a raw value of a conversion table does not fit "
               "the datatype or the shape, the points of an axis do not rise, or a string init "
               "breaks the rules for one"),
        _check("table-not-invertible", Severity.ERROR,
               "the conversion table of a calibration object gives several raw values one "
               "physical value, so a calibration tool cannot turn a value entered for it back "
               "into one raw value"),
        _check("point-counts-unrepresentable", Severity.ERROR,
               "a table stores its point counts in a datatype that cannot hold them"),
        # Filed by the loader (`ddd.loading`) at each entry of a `plugins` list that a run given
        # `--no-plugins` did not import. A warning: the run did what it was asked, and what it
        # says is what was left undone.
        _check("plugin-skipped", Severity.WARNING,
               "a project names a plugin that did not run, as --no-plugins asks, so its checks did "
               "not run and its blocks were not validated"),
        _check("storage-mismatch", Severity.WARNING,
               "components disagree on how the a2l presents the object; the producer wins"),
        _check("condition-mismatch", Severity.WARNING,
               "declarations of one variable, or an object and what it refers to, use different "
               "preprocessor conditions"),
        _check("unused-output", Severity.WARNING,
               "an output variable is declared as input by no component",
               needs_every_component=True),
        _check("enum-duplicate-value", Severity.WARNING,
               "two enumerators of one enum share the same value"),
        _check("section-alignment", Severity.WARNING,
               "an object needs stricter alignment than its section guarantees"),
        _check("limits-out-of-range", Severity.WARNING,
               "the physical limits exceed what the datatype can represent"),
        _check("init-outside-limits", Severity.WARNING,
               "an initial value reads, through its conversion, outside the limits stated for "
               "its object, or, where none are, outside the span of its enumeration, or is no raw "
               "value its conversion table covers"),
        _check("elf-mismatch", Severity.WARNING,
               "the image the a2l takes its addresses from holds a variable with another size, "
               "encoding, width, qualifiers or shape than its description states, describes it in "
               "two ways, or holds an extern that gives it another type"),
        _check("name-similar", Severity.WARNING,
               "two variables differ only in upper/lower case"),
        _check("a2l-unrepresentable", Severity.WARNING,
               "an object cannot be described by the a2l version that is generated, or the a2l "
               "carries a string, an identifier or a partial identifier past the limits of the "
               "format"),
        _check("point-counts-mismatch", Severity.WARNING,
               "a curve or map and one of its axes store their point counts differently"),
        _check("input-mismatch", Severity.WARNING,
               "an axis and the measurement its input names state different units"),
        _check("reference-left-out", Severity.WARNING,
               "a curve or a map is left out of the a2l with its axis, which the build left out "
               "while it holds the curve or the map"),
        _check("address-missing", Severity.WARNING,
               "an object reaching the a2l gets no address from the address map or the image the "
               "run was given"),
        _check("condition-left-out", Severity.INFO,
               "the build holds nothing of an object stating a condition, which the a2l leaves "
               "out: the image defines no variable or symbol of its name, or the address map "
               "names none of it"),
        _check("image-load-relative", Severity.INFO,
               "the image the a2l takes its addresses from is position independent, so they are "
               "offsets from where it loads"),
        _check("byte-order-defaulted", Severity.INFO,
               "the a2l is written with neither --byte-order nor an image, so its byte order is "
               "a default rather than a choice"),
        _check("bitfield-left-out", Severity.INFO,
               "the a2l is written without an image, the one source that says where a bitfield's "
               "bits are, so the bitfield members it would carry with one are left out"),
        _check("empty-component", Severity.INFO, "a component declares no variable at all"),
        _check("empty-vocabulary", Severity.INFO,
               "a types, units, constants, sections or rasters file declares nothing"),
        # Not one of the checks a missing component makes wrong, although every one of those
        # can be its cause: the analysis weighs the cause instead, and says nothing when the
        # run is itself the reason nobody reported it - see ``_silenced_by_construction``.
        # What is left is a declaration a caller's own ``-W`` took out of the dictionary,
        # which is as true of a component read alone as of a whole project, and one those
        # checks drop from a project root under ``--standalone``, a run handed every file the
        # project lists.
        _check("incomplete-project", Severity.INFO,
               "a declaration is missing from the dictionary and the finding that explains "
               "why is not reported"),
        _check("missing-id", Severity.INFO,
               "a declaration that produces a variable states no identity for it"),
        _check("presentation-ignored", Severity.INFO,
               "an input declaration states an a2l format or display_identifier that its "
               "producer leaves unstated, which the a2l does not use"),
        _check("renamed-object", Severity.WARNING,
               "an object of the baseline is offered under a different name; no component read "
               "it, and it is not an output of a component read alone",
               comparison=True),
        _check("renamed-read-object", Severity.ERROR,
               "an object of the baseline that somebody read, or an output of a component read "
               "alone, is offered under a different name, so a reader compiled against the "
               "baseline looks for a spelling that is gone",
               comparison=True),
        _check("removed-object", Severity.ERROR,
               "an object of the baseline is gone and somebody read it, or an output of a "
               "component read alone, whose readers the run was not shown",
               comparison=True),
        _check("removed-input", Severity.INFO,
               "an input of a component read alone is gone, or, where the candidate is read alone "
               "too and does not produce the object, is put under a condition where it had none: "
               "the component stops reading it, in every build or in some, which harms nobody",
               comparison=True),
        _check("changed-interface", Severity.ERROR,
               "kind, datatype, unit, scaling, shape, axes, locality or where a table keeps "
               "its point counts changed, or a plain object became a structured one or the "
               "reverse, or the value of a constant, or the layout a released structure fixed: a "
               "bitfield's width, the type a structured variable names, or the members of that "
               "structure in order, each with what it holds and its dimensions, nested and "
               "external ones included, an external one by its header too, save a member added at "
               "the end of it when the variable is no array, or volatile turned on for an object "
               "a component reads or an output of a component read alone",
               comparison=True),
        _check("removed-constant", Severity.ERROR,
               "a constant of the baseline is gone, so a reader that uses its macro no longer "
               "builds",
               comparison=True),
        _check("reused-name", Severity.ERROR,
               "a name of the baseline now belongs to a different object",
               comparison=True),
        _check("uncompared-object", Severity.ERROR,
               "a variable of a component read alone, or of what it is compared with, is not "
               "resolved by the files given for that side, as where none of them declares a "
               "constant, a type, an axis or a measurement it needs, so whether it changed is not "
               "known",
               comparison=True),
        _check("removed-unused-object", Severity.WARNING,
               "an object of the baseline is gone; no component read it",
               comparison=True),
        _check("changed-storage", Severity.WARNING,
               "the initial value, volatility, memory section or measurement raster of an "
               "object changed, or the event or cycle of a raster; volatile turned on for an "
               "object a component reads or an output of a component read alone is "
               "changed-interface instead, and what the project of a component read alone states "
               "of an input of it is no change, but for its volatility",
               comparison=True),
        _check("narrowed-limits", Severity.WARNING,
               "the physical limits of an object got tighter, so calibrated data may not fit; "
               "a measurement somebody reads, or an output measurement of a component read "
               "alone, is widened-limits or narrowed-read-limits instead",
               comparison=True),
        _check("widened-limits", Severity.WARNING,
               "the physical limits of a measurement somebody reads, or of an output measurement "
               "of a component read alone, got wider, so a reader sized for the baseline's range "
               "may meet a value it was not written for",
               comparison=True),
        _check("narrowed-read-limits", Severity.INFO,
               "the physical limits of a measurement somebody reads, or of an output measurement "
               "of a component read alone, got tighter: a reader still gets values inside the "
               "range it was written for",
               comparison=True),
        _check("changed-owner", Severity.WARNING,
               "another component produces the object now; the one that the project of a component "
               "read alone has for an input of it is no change",
               comparison=True),
        _check("narrowed-condition", Severity.ERROR,
               "the preprocessor condition of an object somebody reads, or of any output of a "
               "component read alone, was added or replaced, so a reader compiled against the "
               "baseline does not link in a build where the new condition is false; the condition "
               "of an input of a component read alone is the reader's own where the candidate is "
               "read alone too and does not produce the object, and is then never this check",
               comparison=True),
        _check("changed-condition", Severity.WARNING,
               "the preprocessor condition of an object changed; one added or replaced on an "
               "object somebody reads, or on an output of a component read alone, is "
               "narrowed-condition instead; on an input of a component read alone, where the "
               "candidate is read alone too and does not produce the object, one replaced is this "
               "check and one added is removed-input",
               comparison=True),
        _check("changed-a2l", Severity.WARNING,
               "the a2l entry of an object changed; what the project of a component read alone "
               "states of the entry of an input of it is no change, unless it leaves out of the "
               "a2l what the component asked for there",
               comparison=True),
        _check("project-mismatch", Severity.WARNING,
               "the two sides of a comparison describe differently named projects",
               comparison=True),
        _check("missing-plugin", Severity.WARNING,
               "a compared dictionary records a plugin that is not among the candidate's, so that "
               "plugin's comparison rules did not run; none is filed while the candidate's "
               "read skipped a plugin",
               comparison=True),
        _check("added-object", Severity.INFO, "the candidate declares an object the baseline "
               "did not",
               comparison=True),
        _check("added-constant", Severity.INFO, "the candidate declares a constant the baseline "
               "did not",
               comparison=True),
        _check("uncompared-point-counts", Severity.INFO,
               "neither side stores the number of points of a curve, a map or an axis, and no "
               "file given for a component read alone says so of it, so whether that changed is "
               "not known",
               comparison=True),
    )
}  # fmt: skip

STANDALONE_POLICY: Final = tuple(
    f"{identifier}=ignore"
    for identifier, check in sorted(CHECKS.items())
    if check.needs_every_component
)
"""What is silenced for a component read on its own.

The editor applies it to a file no build claims, and ``ddd check --standalone`` - which a
build's per-component target runs - applies it under whatever ``-W`` the caller adds, beside
:attr:`SeverityPolicy.standalone`, which says that this is why they are silenced. A component
read on its own has inputs nobody produces, outputs nobody reads and types, units, sections,
constants and axes declared in files nobody handed over - all by construction rather than by
mistake. Reporting those fills the run with findings whose only cause is what it was not
shown, and buries the ones about the file in front of the reader.

Derived from the registry rather than listed anywhere, because listing it is how this went
wrong twice already: ``missing-producer`` was silenced and ``unused-output``, which is the same
mistake seen from the other end, was not; then a build integration named two checks by hand
where ten were needed. A check that needs the whole project says so where it is defined, and
is covered without anyone remembering this tuple exists.
"""


def index_order(text: str) -> tuple[tuple[bool, int | str], ...]:
    """Sort key for a spelling that carries ``[n]``, with the indices ordered as numbers.

    Sorted as plain text, ``interface[10]`` comes before ``interface[2]`` and the findings of
    one file are listed in an order that has nothing to do with the file; the same is true of
    ``Inst[10].value`` and the leaves of an instance, which is why this is here rather than
    inside the one that met it first - a json pointer and the access path of a leaf spell an
    index the same way, and a reader expects 2 before 10 in both.

    Each part carries whether it is text, so that two spellings whose shapes differ at one
    position - an index against a key - still compare, where a bare number and a bare string
    would not and the sort would raise instead of listing anything. Whether a part is an
    index comes from its position in the split, not from what it looks like: a key can look
    like a number and still not be one - ``str.isdigit`` is true of superscripts and other
    Unicode digits that ``int`` refuses. Nor is a bracketed run of more digits than an index can
    need (:data:`~ddd.pointers.INDEX_DIGITS`) one: it is text, as the grammar of a pointer reads
    it, and never reaches ``int``, which refuses a run of more than 4,300 digits.
    """
    parts = BRACKETED_INDEX.split(text)
    return tuple((False, int(p)) if i % 2 else (True, p) for i, p in enumerate(parts) if p)


@dataclass(frozen=True, slots=True)
class Location:
    """Where a diagnostic comes from."""

    path: Path
    pointer: str = ""
    """Dotted path inside the json document, e.g. ``component.interface[2].definition``."""

    line: int | None = None
    column: int | None = None

    def render(self, root: Path | None = None) -> str:
        path = self.path
        if root is not None:
            with contextlib.suppress(ValueError):
                path = path.relative_to(root)
        text = path.as_posix()
        if self.line is not None:
            text += f":{self.line}"
            if self.column is not None:
                text += f":{self.column}"
        if self.pointer:
            text += f"#{self.pointer}"
        return text

    @property
    def inside(self) -> str:
        """Where in its file this is, for words that name the file already: its pointer, or the
        line and the column of a text that no document was read from; empty for the whole file."""
        written = (("line", self.line), ("column", self.column))
        return self.pointer or ", ".join(f"{what} {at}" for what, at in written if at is not None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path.as_posix(),
            "pointer": self.pointer or None,
            "line": self.line,
            "column": self.column,
        }


def where(path: Path) -> Location:
    """A finding's place, out of a path typed on the command line.

    Resolved rather than taken as typed: a ``location`` is "an absolute, forward-slashed
    path" (``docs/consistency_checks.rst``), and everything the loader locates is one, because
    it resolves every file it reads. The paths a caller locates a finding at itself - the
    project or candidate a comparison is about, the address map a note is about - arrive as
    somebody typed them, and a relative one is unresolvable to whoever reads the json without
    the working directory the run had. It is also unorderable against the rest: within one
    severity the findings sort by path, so a relative one landed apart from the findings of
    the very file it is about. The text report is unchanged, because it renders every path
    back against the working directory.
    """
    return Location(resolve_path(path))


@dataclass(frozen=True, slots=True)
class Diagnostic:
    """A single finding."""

    check: str
    severity: Severity
    message: str
    location: Location | None = None
    notes: tuple[tuple[str, Location | None], ...] = ()
    """Additional ``(text, location)`` hints, e.g. the conflicting declaration site."""

    sequence: int = 0
    """Where the finding came in the run, which orders findings at one place.

    Two findings of one severity at one place are listed as they were reported rather than
    by their identifier: a checker that reports the cause before its consequences - a name
    that now belongs to a different object, then the removal and the addition it explains -
    is listing them in the order a reader needs, and an alphabet would undo that.
    """

    @property
    def sort_key(self) -> tuple[int, str, tuple[tuple[bool, int | str], ...], int]:
        location = self.location
        return (
            self.severity.rank,
            location.path.as_posix() if location else "",
            index_order(location.pointer) if location else (),
            self.sequence,
        )

    def render(self, root: Path | None = None) -> str:
        """The finding as the text report prints it: one line, and one more for each note.

        Every control character of either - of the place, the message or a note - is written out
        (:func:`escape_control_characters`), so that each stays the one line it is, whatever a
        key, a unit or an include holds; :meth:`to_dict` carries the text as it is, which a json
        string escapes already."""
        # Not `where`: that is the name of the module-level function a few lines above, which
        # builds the very `Location` being rendered here, and a reader tracing it stopped at
        # this local instead.
        place = self.location.render(root) if self.location else "<project>"
        lines = [f"{place}: {self.severity.value}[{self.check}]: {self.message}"]
        for text, location in self.notes:
            prefix = f"{location.render(root)}: " if location else ""
            lines.append(f"{_NOTE_INDENT}{prefix}{text}")
        return "\n".join(escape_control_characters(line) for line in lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "check": self.check,
            "severity": self.severity.value,
            "message": self.message,
            "location": self.location.to_dict() if self.location else None,
            "notes": [
                {"message": text, "location": location.to_dict() if location else None}
                for text, location in self.notes
            ],
        }


class UnknownCheckError(ValueError):
    """Raised when a severity override names a check that does not exist."""


def _parse_severity(text: str, check: str) -> Severity:
    try:
        return Severity(text.strip().lower())
    except ValueError:
        choices = ", ".join(s.value for s in Severity)
        msg = f"unknown severity '{text}' for check '{check}', expected one of {choices}"
        raise UnknownCheckError(msg) from None


def _unchangeable(check: str) -> str:
    """What an override naming ``check``, a check whose severity cannot be changed, is refused
    with, in the same words whoever registered it: a built-in check's as the command line is
    read, a plugin's once its plugin registered it (:meth:`SeverityPolicy.verify`)."""
    return f"the severity of check '{check}' cannot be changed"


@dataclass(frozen=True, slots=True)
class SeverityPolicy:
    """Maps check identifiers to the severity they are reported with."""

    overrides: dict[str, Severity] = field(default_factory=dict)
    strict: bool = False
    """Report warnings as errors."""

    standalone: bool = False
    """Whether this run reads under the floor of ``--standalone``, which holds back the checks
    that need every component (:meth:`resolve`).

    What :data:`STANDALONE_POLICY` silences is then silenced by the run itself rather than by
    anybody's opinion of the check, and an analysis that reasons about a silenced finding has
    to be able to tell the two apart: a declaration dropped because a constant lives in a file
    nobody handed over is not an omission to report, where the same declaration dropped
    because the caller relaxed ``dimension-value`` is exactly one. Only a run handed one
    component is that reason: a project root read under the floor was handed every file it
    lists, and the analysis tells the two apart by the root it reads.
    """

    floored: frozenset[str] = frozenset()
    """The checks whose override is the floor's alone: given to :meth:`from_strings` as ``floor``
    and stated again by no ``-W`` of the caller.

    What a comparison needs to tell the two apart. ``missing-producer=ignore`` is the floor
    saying a component read alone was never shown its producers, and it is also a project saying
    it can live with an input nobody produces; the first does not reach a producer the baseline
    had, the second may.
    """

    @classmethod
    def from_strings(
        cls,
        values: Iterable[str],
        *,
        floor: Iterable[str] = (),
        strict: bool = False,
        standalone: bool = False,
    ) -> Self:
        """Build a policy from ``check=severity`` strings (as given on the command line).

        ``floor`` is read first and ``values`` over it, so that a caller's own ``-W`` keeps the
        last word, and what no ``-W`` restated is :attr:`floored`.
        """
        if floor:
            under = cls.from_strings(floor)
            stated = cls.from_strings(values)
            return cls(
                {**under.overrides, **stated.overrides},
                strict,
                standalone,
                frozenset(under.overrides) - frozenset(stated.overrides),
            )
        overrides: dict[str, Severity] = {}
        for value in values:
            name, separator, severity = value.partition("=")
            name = name.strip()
            if not separator:
                msg = f"expected 'check=severity', got '{value}'"
                raise UnknownCheckError(msg)
            if PLUGIN_CHECK_SEPARATOR in name:
                # A plugin's check. Which plugins there are is known only once the project
                # is read, so the override is kept now and ``verify`` holds it to the
                # plugins that actually loaded.
                overrides[name] = _parse_severity(severity, name)
                continue
            info = CHECKS.get(name)
            if info is None:
                msg = f"unknown check '{name}'"
                raise UnknownCheckError(msg)
            if not info.overridable:
                raise UnknownCheckError(_unchangeable(name))
            overrides[name] = _parse_severity(severity, name)
        return cls(overrides, strict, standalone)

    @property
    def provisional(self) -> tuple[str, ...]:
        """The overrides naming a plugin's check, sorted; nothing has confirmed them yet."""
        return tuple(sorted(name for name in self.overrides if PLUGIN_CHECK_SEPARATOR in name))

    def verify(self, registered: Mapping[str, CheckInfo], skipped: Sequence[str] = ()) -> None:
        """Hold every provisional override to the checks the loaded plugins registered.

        The same outcome an unknown built-in check gets, reached later: a usage error, not a
        finding, because the mistake is on the command line and not in the project. So is an
        override naming a check its plugin registered as fixed, ``overridable`` false, as one
        naming a fixed built-in check is: accepted, it changed nothing, and the finding it named
        was reported at the severity it was written against.

        ``skipped`` are the plugins the run names and did not run, as ``--no-plugins`` asks
        (:attr:`DiagnosticBag.skipped`). Which checks a plugin registers is known once it ran, so
        while one was skipped an override naming a plugin's check may name one of its checks, and
        every such override is accepted unverified.
        """
        if skipped:
            return
        for name in self.provisional:
            info = registered.get(name)
            if info is None:
                msg = f"unknown check '{name}': no loaded plugin registers it"
                raise UnknownCheckError(msg)
            if not info.overridable:
                raise UnknownCheckError(_unchangeable(name))

    def resolve(self, check: str, info: CheckInfo | None = None) -> Severity:
        """The severity ``check`` is reported with; ``info`` is a plugin's entry for it.

        Under :attr:`standalone`, a check that needs every component (``info`` or the built-in
        entry of ``check``) is reported at ``ignore`` unless the caller's own override of it says
        otherwise: for a built-in check that is what the floor does by writing
        :data:`STANDALONE_POLICY` into :attr:`overrides`, and for a plugin's, which the floor
        cannot name, it is this. A bare ``SeverityPolicy(standalone=True)``, whose overrides hold
        no floor, therefore holds back the built-in checks that need every component as well.
        """
        if info is None:
            info = CHECKS.get(check)
        if info is None:
            severity = Severity.ERROR
        elif (
            self.standalone
            and info.needs_every_component
            and (check not in self.overrides or not info.overridable)
        ):
            # A registered check that concludes from the components a run was not shown: held
            # back by the run, as the floor holds the built-in ones back, which a plugin's
            # identifier cannot be written into (it is known only once the plugin loaded). A
            # caller's own ``-W`` on it keeps the last word, as it has on a built-in's; a check
            # whose severity no ``-W`` changes has no word to keep, and is held back all the same
            # for the answer it would give.
            severity = Severity.IGNORE
        elif info.overridable:
            severity = self.overrides.get(check, info.default_severity)
        else:
            severity = info.default_severity
        if self.strict and severity is Severity.WARNING:
            return Severity.ERROR
        return severity


def _held_location(what: str, location: object) -> None:
    """Refuse a ``location`` that is no :class:`Location` or ``None``, or whose fields hold what
    they do not declare: ``Location("file.json")`` is one, and fails where a finding is reported,
    not where it is filed."""
    if location is None:
        return
    if not isinstance(location, Location):
        raise TypeError(_refused(what, "a Location or None", location))
    if not isinstance(location.path, Path):
        raise TypeError(_refused(f"{what} path", "a Path", location.path))
    if not isinstance(location.pointer, str):
        raise TypeError(_refused(f"{what} pointer", "a str", location.pointer))
    for name in ("line", "column"):
        value = getattr(location, name)
        if value is not None and not isinstance(value, int):
            raise TypeError(_refused(f"{what} {name}", "an int or None", value))


def _pairs(notes: Any) -> tuple[tuple[str, Location | None], ...]:
    """The notes of a finding as pairs of a ``str`` and a location or ``None``, each a tuple."""
    try:
        listed = tuple(notes)
    except TypeError:
        raise TypeError(_refused("notes", "an iterable of pairs", notes)) from None
    pairs: list[tuple[str, Location | None]] = []
    for note in listed:
        if not (isinstance(note, tuple | list) and len(note) == 2):
            raise TypeError(_refused("note", "a pair of a str and a Location or None", note))
        text, where = note
        if not isinstance(text, str):
            raise TypeError(_refused("note text", "a str", text))
        _held_location("note location", where)
        pairs.append((text, where))
    return tuple(pairs)


class DiagnosticBag:
    """Collects diagnostics and applies the severity policy."""

    def __init__(self, policy: SeverityPolicy | None = None) -> None:
        self.policy = policy or SeverityPolicy()
        self._items: list[Diagnostic] = []
        self._registered: dict[str, CheckInfo] = {}
        self._skipped: list[str] = []

    def register(self, checks: Iterable[CheckInfo]) -> None:
        """Make a plugin's checks resolvable through this bag.

        Through this bag and no other: ``CHECKS`` stays the registry of the built-in checks
        and is never mutated, so two runs in one process - the language server checking two
        projects with different plugins - cannot leak a check from one into the other.
        """
        for info in checks:
            self._registered[info.identifier] = info

    @property
    def registered(self) -> Mapping[str, CheckInfo]:
        """The plugin checks registered on this bag, by identifier."""
        return self._registered

    def skip(self, spelling: str) -> None:
        """Note a plugin a description names that this run did not run, as ``--no-plugins`` asks:
        whatever checks it registers, none is registered here (:meth:`SeverityPolicy.verify`)."""
        self._skipped.append(spelling)

    @property
    def skipped(self) -> tuple[str, ...]:
        """The plugins noted as not run (:meth:`skip`), by the spelling that names each, in the
        order they were met: once for each entry naming one."""
        return tuple(self._skipped)

    def add(
        self,
        check: str,
        message: str,
        location: Location | None = None,
        notes: Iterable[tuple[str, Location | None]] = (),
        *,
        severity: Severity | None = None,
    ) -> Diagnostic | None:
        """Record a finding; returns ``None`` when the check is ignored.

        ``severity`` states one the policy has no say over, for a finding whose severity was
        decided elsewhere. The errors a baseline's own analysis produced are carried into this
        run's report prefixed, and they are that delivery's findings rather than this run's to
        re-grade: graded here, a ``-W`` of this run would relax or silence the one word saying
        that the dictionary the comparison rests on could not be trusted, and the run would
        report no verdict and exit 0. And a producer the candidate lost under the floor of
        ``--standalone`` is filed by the comparison as the error its check is by default, since
        the floor's ``ignore`` is the policy's only word on it (:attr:`SeverityPolicy.floored`).

        A finding is held to its shape here: a ``TypeError`` for a ``check`` or a ``message``
        that is no ``str``, a ``location`` that is no :class:`Location` or ``None`` or that is
        one whose fields hold what they do not declare - a ``path`` that is no ``Path``
        (``Location("file.json")``), a ``pointer`` that is no ``str``, a ``line`` or a ``column``
        that is no ``int`` or ``None`` - a ``severity`` that is no :class:`Severity` or ``None``
        (``"warning"`` is not one), and a note that is no pair of a ``str`` and such a location.
        Python checks none of it, and a finding that is none was kept until the report, where
        it ended the run in a traceback with every other finding lost; raised here it is the
        failure of the hook that filed it, which a plugin's hook is reported as
        (:class:`~ddd.plugins.PluginError`).
        """
        if not isinstance(check, str):
            raise TypeError(_refused("check", "a str", check))
        if not isinstance(message, str):
            raise TypeError(_refused("message", "a str", message))
        _held_location("location", location)
        if severity is not None and not isinstance(severity, Severity):
            raise TypeError(_refused("severity", "a Severity or None", severity))
        notes = _pairs(notes)
        if severity is None:
            severity = self.policy.resolve(check, self._registered.get(check))
        if severity is Severity.IGNORE:
            return None
        diagnostic = Diagnostic(check, severity, message, location, notes, len(self._items))
        self._items.append(diagnostic)
        return diagnostic

    def __iter__(self) -> Iterator[Diagnostic]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    @property
    def sorted(self) -> list[Diagnostic]:
        return sorted(self._items, key=lambda d: d.sort_key)

    def count(self, severity: Severity) -> int:
        return sum(1 for item in self._items if item.severity is severity)

    @property
    def has_errors(self) -> bool:
        return any(item.severity is Severity.ERROR for item in self._items)

    def summary(self) -> str:
        parts = []
        for severity in (Severity.ERROR, Severity.WARNING, Severity.INFO):
            count = self.count(severity)
            if count:
                parts.append(f"{count} {severity.value}{'s' if count != 1 else ''}")
        return ", ".join(parts) if parts else "no findings"
