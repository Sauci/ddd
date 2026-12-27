"""What every backend is and what every backend gets.

A backend turns a :class:`~ddd.ir.DataDictionary` into files. It may know everything about
its own output format, and it imports no other backend: the dictionary is what the c and the
a2l backend have in common. Adding a third output - a header for another language, a csv, an
ARXML - means adding a package next to them, exporting it from :mod:`ddd.backends`,
registering the artefact in :mod:`ddd.cli` and naming it in the suites that enumerate the
artefacts; "Adding an output format" in the developer documentation lists the steps. Neither
existing backend is touched by any of them.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import stat
import sys
import time
from collections.abc import Callable, Iterable, Iterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import StrEnum
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Any, Final, Protocol, runtime_checkable

from jinja2 import (
    Environment,
    FileSystemLoader,
    StrictUndefined,
    TemplateError,
    TemplateSyntaxError,
)

from ddd.ir import DataDictionary
from ddd.paths import Files

STAGING_SUFFIX: Final = ".ddd-staging"
"""What :func:`write` appends to a target's name to stage that target's bytes beside it.

A file or a link standing at a staging name is taken away without asking, so the name has to
be one no artefact would ever carry: ``.tmp`` is a name people give real files, and a project
keeping a hand-written ``ddd_globals.c.tmp`` beside the generated ``ddd_globals.c`` - or a
backend emitting an ``x.h.tmp`` of its own beside ``x.h`` - would have watched a plain run take
it away. This spelling nobody else picks is what makes the reservation logic that would
otherwise be needed unnecessary; a leftover of a crashed earlier run still carries it, and
taking that one away is right, because it is ours by construction. What stands at the name is
looked at first, and taken away where it is a regular file or a link, the link never followed,
before the stage is made afresh: nothing is ever written through what stands there. A run that
writes takes away, too, the leftover it finds beside each file its record names, which no run
that stopped writing that file would otherwise reach."""

REPLACE_TRIES: Final = 50
"""How many times :func:`write` renames a file into place, or takes one away, before a refusal
stands on Windows; elsewhere one try is all.

Windows refuses both while another handle holds the file, and a file written a moment ago is held
so now and then with nothing of DDD's reading it: something else on the machine opens what it sees
written, and lets go within milliseconds. ``ddd generate`` was refused so on its manifest and on
its artefacts, ``Access is denied``, runs repeated one after the other above all, and a
second try made at once is too soon for some of those holds. The count and the pause are
therefore the edit engine's (:data:`ddd.editing.REPLACE_TRIES`). On posix neither a rename nor a
removal waits on a reader, and a refusal is final at once."""

REPLACE_PAUSE: Final = 0.02
"""Seconds between two of :func:`write`'s tries: fifty wait a second at most."""


MANIFEST_NAME: Final = ".ddd-manifest.json"
"""What :func:`write` records a run's own files in, inside the directory it writes them to.

One file per output directory rather than one per project, because what it answers is a
question about the directory: which of the files in it did DDD write, and for which artefact.
The name is out of the way of everything a project compiles - a leading dot keeps it out of
the ``*.c`` and ``*.h`` globs a build collects sources with, and no template renders to a
name starting with one - and the extension says what a reader opening it will find."""

MANIFEST_FORMAT: Final = 2
"""The shape of the manifest document; a reader declines one it does not know.

A manifest is read to decide what to *delete*, so misreading a future version of it would
delete the wrong files. An unknown format therefore removes nothing and is overwritten with
this one, which costs one run's worth of leftovers and no file anybody wanted.

Format 2 holds, beside the artefact each file came from, a SHA-256 of the bytes written there
(:class:`Recorded`). Format 1 held the artefact alone, so that a file put at a recorded path
since - a header written by hand where a generated one had been - was taken away as the
generated one would have been. A record of format 1 is still read, as names without
digests: a run removes none of the files it names, and carries none of them into its own
record, which costs the first run of each artefact after the upgrade the same leftovers as a
format it does not know."""


@dataclass(frozen=True, slots=True)
class GeneratedFile:
    """One artefact, fully rendered but not yet written.

    ``artefact`` names what produced it - ``c``, ``a2l``, a plugin's name, or
    :data:`DICTIONARY_ARTEFACT` - which is what :class:`Manifest` records beside the path so
    that a later run removes only the files of the artefacts it produced itself. A backend
    does not fill it in: :func:`render` stamps every file with the name of the backend it
    came from, which is the one place that knows.
    """

    path: Path
    content: str
    artefact: str = ""


@runtime_checkable
class Backend(Protocol):
    """Turns a data dictionary into files."""

    name: str

    def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
        """Render every artefact of this backend; nothing is written to disk."""
        ...


class WriteStatus(StrEnum):
    CREATED = "created"
    UPDATED = "updated"
    UNCHANGED = "unchanged"
    REMOVED = "removed"
    KEPT = "kept"
    """A file an earlier run wrote and this one no longer writes, left in place because this run
    read it, or because it does not hold the bytes recorded for it, or cannot be read
    (:meth:`Manifest.stale`)."""


@dataclass(frozen=True, slots=True)
class WriteResult:
    path: Path
    status: WriteStatus


class RemovalError(OSError):
    """A file an earlier run wrote could not be removed; ``filename`` names it.

    Its own class because the sentence a caller prints for it is not the one it prints for a
    write: "cannot write" about a file this run was deleting reads as the opposite of what
    happened, and the advice a failed write carries - the path is too long - is advice about
    a path that does not exist yet, which this one certainly does.
    """


DICTIONARY_ARTEFACT: Final = "--dictionary"
"""The artefact name of the dictionary a ``generate`` run is asked to write beside the others.

Spelled as the option that asks for it, because a plugin's artefact is asked for by the
plugin's name and a plugin name is a lowercase identifier: no plugin can ever be called this,
so the dictionary's entries in the manifest cannot be taken for a plugin's."""


def resolve_from_existing(path: Path) -> Path:
    """``path`` absolute and free of links, as :meth:`~pathlib.Path.resolve` answers it, but with
    no resolution asked of a part of it that is not there - the start of the path aside, where
    not even that is.

    The nearest of its directories that exists is resolved, and the rest of the path is walked
    forward from there as the system walks it. A part that is not there is joined on as written,
    a ``..`` steps up from what has been reached, and a part that exists - one a ``..`` led back
    to out of a part that is not there, a link above all - is resolved in its turn, so that it
    leads wherever the system would follow it. Joined on as written, ``missing/../link/f.h`` kept
    its link, and a file the link took outside the output directory passed for one inside it.

    What a run writes is held to its output directory by comparing the two resolved, and on
    Windows a path that is not there resolves by two looks at it: where a directory on the way
    is created between the two - another process making the output directory the run was about
    to make - the answer keeps a ``\\\\?\\`` prefix the directory's has not, and the run refused its
    own files as written outside it, or left one out of its record. A path that exists
    reads the same at both looks, so the output directory, each file and every path weighed
    against them are resolved here, alike, a dry run's included, which makes nothing."""
    tail: list[str] = []
    while not os.path.lexists(path) and path.name:
        tail.append(path.name)
        path = path.parent
    reached = path.resolve()
    for part in reversed(tail):
        if part == "..":
            reached = reached.parent
            continue
        reached /= part
        if os.path.lexists(reached):
            reached = reached.resolve()
    return reached


@dataclass(frozen=True, slots=True)
class Recorded:
    """What the manifest holds of one file: the artefact it came from, and a SHA-256 of the bytes
    written there, in hexadecimal - ``None`` for a file a record of format 1 names, which holds no
    digest (:data:`MANIFEST_FORMAT`)."""

    artefact: str
    digest: str | None


def _digest(data: bytes) -> str:
    """The digest the manifest records of ``data``: its SHA-256, in hexadecimal."""
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True, slots=True)
class Manifest:
    """The output directory a ``generate`` run owns, and the artefacts it produced into it.

    ``ddd generate`` writes what it renders; what it renders follows from the descriptions,
    so a component dropped from a project - or renamed, or compiled out - simply stops being
    rendered, and used to leave its header behind. On the include path of every component, in
    a directory a build system cannot clean either, because the per-component file names are
    exactly the ones it cannot know at configure time. So a run records the files it wrote
    here, and the next one removes those it no longer writes.

    Three rules bound that. **Only what this tool wrote is ever removed**: a file the manifest
    does not name - a hand-written header beside the artefacts, an object file, a note - is
    not ours, and is left alone however stale it looks. A file it names is ours only while it
    holds the bytes this tool recorded writing there, whose digest the manifest keeps beside its
    name: one that holds others - edited or replaced by hand, or renamed into place by a run that
    then failed - or that cannot be read is left where it is and named, and the record names it no
    longer. **Nothing this run read is removed**, though this tool wrote it: a header a template
    takes since, or a module a plugin imports, is one of the project's sources by now, and is left
    and named the same way; ``read`` is what the run read. And **only the artefacts this run
    produced** are weighed: ``ddd generate a2l`` into the directory a ``generate all`` filled
    regenerates the A2L "without touching the sources the image was built from"
    (``SPEC.md`` section 6), so the c entries of the manifest are carried over untouched
    rather than read as files that have gone away. The same holds for ``--without c``, for
    ``NO_A2L``, and for a plugin a project stopped naming.
    """

    directory: Path
    artefacts: Iterable[str]
    read: Files = field(default_factory=Files)

    def __post_init__(self) -> None:
        # Resolved once, here: the paths a run writes are resolved (:func:`render` resolves
        # the output directory before any backend sees it), and a relative spelling of the
        # same directory would make every one of them look like a file outside it. Resolved
        # as they are, through what exists of it (:func:`resolve_from_existing`).
        object.__setattr__(self, "directory", resolve_from_existing(self.directory))
        object.__setattr__(self, "artefacts", frozenset(self.artefacts))

    @property
    def path(self) -> Path:
        return self.directory / MANIFEST_NAME

    def previous(self) -> dict[str, Recorded]:
        """What the last run recorded: relative POSIX path to the artefact that wrote it, and the
        digest of what it wrote.

        Empty for a directory no run has owned yet - the first run after an upgrade removes
        nothing and records what it wrote - and empty for a document this version cannot
        read, for the reason :data:`MANIFEST_FORMAT` gives. A record of format 1 names its
        files with no digest.
        """
        try:
            document: Any = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(document, dict) or not isinstance(document.get("files"), dict):
            return {}
        files: dict[str, Any] = document["files"]
        if document.get("format") == 1:
            if not all(isinstance(artefact, str) for artefact in files.values()):
                return {}
            return {name: Recorded(artefact, None) for name, artefact in files.items()}
        if document.get("format") != MANIFEST_FORMAT or not all(
            isinstance(entry, dict)
            and isinstance(entry.get("artefact"), str)
            and isinstance(entry.get("sha256"), str)
            for entry in files.values()
        ):
            return {}
        return {name: Recorded(entry["artefact"], entry["sha256"]) for name, entry in files.items()}

    def stale(
        self, previous: dict[str, Recorded], written: set[Path]
    ) -> tuple[list[Path], list[Path]]:
        """The recorded files this run no longer writes: those it removes, in the order it
        removes them, and those it leaves in place.

        A file is removed while it holds the bytes recorded for it, which are this tool's, unless
        this run read it: the run was made from it, whoever wrote it, and the next one would fail
        for want of it. One that holds others - edited or replaced by hand, or renamed into place
        by a run that then failed, its record left as it stood - is no longer this tool's to take
        back. Either is left in place for the caller to name, and the record this run writes no
        longer names it (:meth:`record`), so that no later run takes it back either. One that
        cannot be read is left so too, since nothing shows that it still holds what was recorded.
        Which of these a file is, and why its bytes differ, is not said here. A file a record of
        format 1 names, with no digest, is neither removed nor named. Only a regular file is
        weighed, and read: whatever else stands at a recorded path - a fifo a run wrote through, a
        directory - is neither.

        A recorded file is weighed by what it is on the disk, not by its spelling alone
        (:class:`~ddd.paths.Files`): one that is a file this run writes or finds unchanged, under
        another name, is no file this run no longer writes. A disk that does not tell case apart,
        read through posix paths, spells one file ``Sensor.h`` and ``SENSOR.h``, so that a
        component whose name changed only in its case had the run take back the header it had just
        written."""
        removed: list[Path] = []
        kept: list[Path] = []
        current = Files(written)
        for name, entry in sorted(previous.items()):
            if entry.artefact not in self.artefacts:
                continue
            path = resolve_from_existing(self.directory / name)
            # A name that climbs out of the directory, or an absolute one, comes from a hand
            # edit of the record rather than from a run: the directory is what this owns.
            if not path.is_relative_to(self.directory) or current.find(path) is not None:
                continue
            if not path.is_file():
                continue
            if entry.digest is None:
                continue
            try:
                holds = _digest(path.read_bytes()) == entry.digest
            except OSError:
                holds = False
            if holds and self.read.find(path) is None:
                removed.append(path)
            else:
                kept.append(path)
        return removed, kept

    def record(self, previous: dict[str, Recorded], files: Iterable[GeneratedFile]) -> str:
        """The document to write: what this run wrote, and what earlier runs wrote of the
        artefacts this one did not produce.

        Each file this run wrote, or found unchanged, is recorded with the digest of its bytes,
        and what it wrote through - a fifo, a device - with the digest of the bytes it wrote,
        though no run reads such a file back (:meth:`stale`). An entry of another artefact is
        carried over with its digest, and one of format 1, which holds none, is not carried."""
        entries = {
            name: entry
            for name, entry in previous.items()
            if entry.artefact not in self.artefacts and entry.digest is not None
        }
        for file in files:
            # Resolved rather than taken as written: a backend's paths already are, but the
            # dictionary's is the one the caller typed, and a relative spelling of a file
            # inside this directory is one this run wrote here like any other.
            path = resolve_from_existing(file.path)
            if path.is_relative_to(self.directory):
                written = Recorded(file.artefact, _digest(file.content.encode("utf-8")))
                entries[path.relative_to(self.directory).as_posix()] = written
        document = {
            "format": MANIFEST_FORMAT,
            "files": {
                name: {"artefact": entry.artefact, "sha256": entry.digest}
                for name, entry in sorted(entries.items())
            },
        }
        return json.dumps(document, indent=2) + "\n"

    def stages(self, previous: dict[str, Recorded], written: set[Path]) -> list[Path]:
        """Where a stage stands beside each file the last record names or this run writes, in
        this directory, and beside the record itself.

        A stage's name is one only :func:`write` gives a file (:data:`STAGING_SUFFIX`), so what
        stands at one once a run is done is what a run killed before it was done left there,
        DDD's to take away. A later run made a stage afresh only beside a file it wrote again,
        and no record names a stage, so the one beside a file no run wrote again stayed for
        good. A name that climbs out of the directory, or names the directory itself,
        comes from a hand edit of the record: what stands beside it is no stage of a run's."""
        named = {resolve_from_existing(self.directory / name) for name in previous}
        return sorted(
            path.with_name(path.name + STAGING_SUFFIX)
            for path in {*named, *written, self.path}
            if path != self.directory and path.is_relative_to(self.directory)
        )


def render(
    dictionary: DataDictionary, backends: Iterable[Backend], output_dir: Path
) -> list[GeneratedFile]:
    """Run every backend, keep every file inside ``output_dir``, and refuse two that clash.

    ``output_dir`` is resolved once, here, before any backend runs - not resolved again later
    against each path a backend hands back. The guarantee this function makes is only
    checkable against a single fixed root, and a backend echoes the directory it was handed
    straight back into the paths it builds - every built-in backend, and the worked example,
    do exactly this - so the root a backend echoes and the root its files are measured against
    have to be the same resolved directory. Resolved only after the backends have already run,
    a bare relative climb a plugin computes from ``output_dir`` - ``output_dir.parent``, say -
    would still be relative when it left the backend and could resolve to somewhere that looks
    anchored under ``output_dir`` by the time it is checked, even though it never was. Resolved
    first, a path a backend hands back is either already absolute - built from the resolved
    directory, or an escape stated outright - or bare, in which case it can only mean
    ``output_dir / name`` and never wherever the process happens to be running from. Either
    way, ``sub/../ddd_globals.h`` is the same claim as ``ddd_globals.h`` and not a second one,
    and a spelling that resolves outside ``output_dir`` - a climb through enough ``..``, or an
    absolute path elsewhere entirely - is refused before it, or whatever it would have
    collided with, reaches disk.

    The directory and each file are resolved alike, through what exists of them
    (:func:`resolve_from_existing`), which no other process creating the output directory
    meanwhile can part: nothing is made here, a dry run's directory being made by nobody, and a
    run's by :func:`write` once there is something to write into it.
    """
    output_dir = resolve_from_existing(output_dir)
    files: list[GeneratedFile] = []
    produced_by: dict[Path, str] = {}
    for backend in backends:
        for file in backend.generate(dictionary, output_dir):
            path = resolve_from_existing(
                file.path if file.path.is_absolute() else output_dir / file.path
            )
            if not path.is_relative_to(output_dir):
                msg = (
                    f"backend '{backend.name}' writes outside the output directory: "
                    f"{path.as_posix()}"
                )
                raise ValueError(msg)
            if path == output_dir / MANIFEST_NAME:
                # The record of what this run owns cannot also be one of the files it owns:
                # written over by a backend it would name whatever that backend rendered, and
                # the next run would delete the directory's real contents for want of them.
                msg = (
                    f"backend '{backend.name}' would write '{MANIFEST_NAME}', which is the "
                    f"record ddd keeps of the files it wrote here; rename the template"
                )
                raise ValueError(msg)
            previous = produced_by.get(path)
            if previous is not None:
                who = (
                    f"the {backend.name} backend would write '{path.name}' twice"
                    if previous == backend.name
                    else f"the {backend.name} and {previous} backends would both write "
                    f"'{path.name}'"
                )
                msg = f"{who}; rename the component or the template"
                raise ValueError(msg)
            produced_by[path] = backend.name
            files.append(GeneratedFile(path, file.content, backend.name))
    return files


@dataclass(frozen=True, slots=True)
class _Pending:
    """A file :func:`write` is to write: the path it was handed, which a failure names, the file
    whose bytes it replaces there, and how."""

    target: Path
    destination: Path
    """``target``, or the file a link at ``target`` names (:func:`_destination`)."""

    payload: bytes
    status: WriteStatus
    through: bool
    """Written through ``destination``, which is no regular file: no stage and no rename."""

    @property
    def stage(self) -> Path:
        """Where the bytes are staged: beside the file they replace."""
        return self.destination.with_name(self.destination.name + STAGING_SUFFIX)


def write(
    files: Iterable[GeneratedFile], *, dry_run: bool = False, manifest: Manifest | None = None
) -> list[WriteResult]:
    """Write every file that needs it, all of them or none, skipping those already current.

    Every file's status - unchanged, created or updated - is decided first, against the bytes
    already on disk, before anything is written: an unchanged file is left alone and keeps its
    mtime, which is what lets a build system that watches mtimes skip work a rerun did not
    actually change.

    What needs writing is then written twice over. By the time this function runs every payload
    is already a rendered ``str`` - :func:`render_template` produced it, and the decide loop
    above already encoded it to bytes - so staging cannot catch a mistake in the render itself;
    that would already have raised before ``write`` was ever called. What staging buys instead:
    each payload is first written to a sibling ``<name>.ddd-staging`` - a fixed name
    (:data:`STAGING_SUFFIX` says why it is that one and not ``.tmp``), so a stale staging file
    an earlier run left behind is taken away and the stage made afresh (:func:`_staged`) - and
    only once every temporary exists does the function start renaming them onto their real
    targets in turn.
    A filesystem failure on file *N* - no space left, a parent directory that cannot be created,
    a target that cannot be replaced - therefore happens while file 1's target is still
    untouched, so the run fails before it has committed to anything rather than partway through
    it, and what staging leaves behind is a sequence of renames rather than a sequence of writes.
    Two runs into one directory at once are not supported (``SPEC.md`` section 5): even two that
    write no artefact in common both read the manifest (:class:`Manifest`), and stage it under
    one name and rename it.

    What is written at a target is the file a symbolic link there names, staged beside that file
    and renamed onto it, so that the link stays a link (:func:`_destination`), and the stage of a
    file that is there takes that file's mode and owner first (:func:`_keep_access`). A target
    that is no regular file is written through instead, at its turn among the renames, with no
    stage and no rename. A fifo or a device takes the bytes, and what it holds is never read, a
    fifo's bytes being its reader's, so it is reported updated. A directory refuses the write at
    once, with nothing tried again, and the call fails naming it - though a dry run, which writes
    nothing, cannot know that, and reports it updated as well.

    The rename itself is :meth:`~pathlib.Path.replace` (``os.replace`` underneath), which trades
    a silent partial write for a clean all-or-nothing failure - and the trade has a cost on at
    least one platform this runs on. On Windows, replacing a target that another handle holds
    open with default sharing raises ``PermissionError``, in a case where ``write_bytes`` writing
    straight onto that same target would have gone through; and where the target is one name of a
    hard link, replace detaches this name from the shared file and points it at the temporary's
    data instead, so the other name keeps the old bytes rather than seeing the update - again
    unlike ``write_bytes``, which writes through the shared file and so updates every name linked
    to it. A handle let go within milliseconds costs a pause rather than the run: on Windows, each
    rename, and each removal this function makes, is tried again while it is refused access
    (:data:`REPLACE_TRIES` says why). A target that cannot be written - a directory, which
    refuses the write through it at once, or any other permission problem, on either half -
    raises from wherever it happens, and the error that escapes always carries the target's path
    in ``filename``, as the caller named it, never the temporary's nor that of the file a link
    names, because that is the path the caller typed and recognises.

    On that failure - and on an interrupt, or anything else raised meanwhile, which is raised
    again once this is done - every temporary file this call made is removed, and so is every
    target this call had already renamed into place if nothing existed there before it ran:
    undoing a fresh creation costs nothing, so a caller never sees only part of what a run would
    have produced. Whether a rename went through is read off its temporary, gone once it has,
    rather than off the call: Ctrl-C pressed while a rename is made is raised after it, the
    target already in place (:func:`_take_back`). A target this call *updated*, though, is left
    with the new content once its rename has gone through - the bytes it held before are
    already gone, overwritten by that rename, and there is nothing left to put back - and what it
    wrote through a fifo or a device has reached it, beyond any taking back. That window holds
    only those renames and writes, which is why it is small, and is accepted rather than solved
    by first moving every existing target aside on the chance that a later file fails. Once the
    record is in place, renamed last of all, the run is whole, and what is raised as that rename
    returns takes nothing back: the files the run created are the ones the record names, and
    taken back they left it naming files that were not there.

    ``manifest`` hands ``write`` the output directory the run owns (:class:`Manifest`). The
    record of what this run wrote is then staged with the artefacts and renamed **after** them
    and after the files it says are no longer generated have been removed, which is what makes
    the ownership survive every way a run can fail: a run that could not write leaves the
    previous record describing what is still there, and a file that could not be removed stays
    named in it, so the next run tries again instead of losing sight of it. The record is not
    a result: what a run reports is what it generated, and this is the bookkeeping underneath.
    A file it names that the run no longer writes is reported ``removed`` while it holds the
    bytes recorded for it, and ``kept``, left in place, where it holds others or cannot be read,
    and where the run read it.
    Once the record is in place, the run takes away what a run killed before it was done left at
    the name of a stage beside each file the last record or this run names, and beside the record
    (:meth:`Manifest.stages`), as the stage's own rule takes away what stands at its name
    (:func:`_clear`): a run made a stage afresh only beside a file it wrote again, and a stage
    beside a file no run wrote again stayed for good. It says nothing of them, a stage
    being no file of the run's, and a run that changes nothing takes them away as well.

    ``dry_run`` returns the decided statuses - the removals included, so that a dry run says
    what a real one would delete - without writing or removing anything, not even a temporary
    file, checked before any of them is created.
    """
    rendered = list(files)
    results: list[WriteResult] = []
    pending: list[_Pending] = []
    for file in rendered:
        payload = file.content.encode("utf-8")
        destination, through = _destination(file.path)
        # What stands at a target written through is never read: a fifo's bytes are its
        # reader's, and a read would wait for a writer that is not coming.
        existing = None
        if not through and destination.is_file():
            existing = destination.read_bytes()
        if existing == payload:
            results.append(WriteResult(file.path, WriteStatus.UNCHANGED))
            continue
        status = WriteStatus.UPDATED if through or existing is not None else WriteStatus.CREATED
        results.append(WriteResult(file.path, status))
        pending.append(_Pending(file.path, destination, payload, status, through))

    stale: list[Path] = []
    record: list[tuple[Path, bytes]] = []
    leftovers: list[Path] = []
    if manifest is not None:
        previous = manifest.previous()
        written = {resolve_from_existing(file.path) for file in rendered}
        stale, kept = manifest.stale(previous, written)
        results.extend(WriteResult(path, WriteStatus.REMOVED) for path in stale)
        results.extend(WriteResult(path, WriteStatus.KEPT) for path in kept)
        document = manifest.record(previous, rendered).encode("utf-8")
        current = manifest.path.read_bytes() if manifest.path.is_file() else None
        if current != document:
            record.append((manifest.path, document))
        leftovers = manifest.stages(previous, written)
    if dry_run:
        return results

    temporaries: list[Path] = []
    staged_record: list[Path] = []
    renames: list[tuple[Path, Path, WriteStatus]] = []
    recording = False
    try:
        for entry in pending:
            target = entry.target
            if entry.through:
                continue
            entry.destination.parent.mkdir(parents=True, exist_ok=True)
            # Recorded before writing, not after: a write that fails once the file already
            # exists on disk - a full disk partway through, an I/O error - must still be found
            # and removed below. `_take_back` takes away nothing but a regular file or a link at
            # the name, and suppresses the OSError of each removal, so recording a temporary
            # that, in some other failure, was never created costs nothing.
            temporaries.append(entry.stage)
            _staged(entry.stage, entry.payload)
            if entry.status is WriteStatus.UPDATED:
                _keep_access(entry.destination, entry.stage)
        for target, payload in record:
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + STAGING_SUFFIX)
            staged_record.append(temporary)
            _staged(temporary, payload)
        for entry in pending:
            target = entry.target
            if entry.through:
                # Where its turn comes, as a rename would: what goes before it in a run that
                # fails here is taken back as for a rename that fails.
                entry.destination.write_bytes(entry.payload)
                continue
            # Recorded before the rename, as a temporary is before its write: Ctrl-C pressed
            # while the rename is made is raised after it, and `_take_back` reads whether it
            # was made off the temporary.
            renames.append((entry.destination, entry.stage, entry.status))
            _patiently(partial(entry.stage.replace, entry.destination))
        for target in stale:
            try:
                _patiently(target.unlink)
            except OSError as error:
                raise RemovalError(error.errno, error.strerror, str(target)) from None
        for (target, _), temporary in zip(record, staged_record, strict=True):
            # Noted before the rename, as each artefact's is: whether it went through is read off
            # the record's stage, gone once it has.
            recording = True
            _patiently(partial(temporary.replace, target))
    except BaseException as error:
        # The record is renamed last of all, so once it is in place the run is whole: what is
        # raised as that rename returns takes back nothing the record names.
        if not recording or os.path.lexists(staged_record[-1]):
            _take_back((*temporaries, *staged_record), renames)
        if isinstance(error, OSError):
            # `target` is bound fresh at the top of each loop iteration above, rather than read
            # off whichever `for` last left `file` bound, so a line later added to either loop -
            # or between them - cannot silently misname the file here.
            error.filename = str(target)
            # A failed `Path.replace` leaves `filename2` set to this same target (`filename`
            # was the temporary, now overwritten above); left alone, `str(error)` would read
            # 'target' -> 'target'. `= None` is not enough - the attribute would still print as
            # ' -> None' - so it is removed outright.
            del error.filename2
        raise
    # Once the record is in place, and only by a run that writes. A dry run takes nothing away,
    # and a run that failed took away only the leftovers at the names of the stages it made.
    for leftover in leftovers:
        _clear(leftover)
    return results


def _take_back(
    temporaries: Iterable[Path], renames: Iterable[tuple[Path, Path, WriteStatus]]
) -> None:
    """Undo what can be undone of a :func:`write` that failed or was interrupted: take away each
    target it created and renamed into place - ``renames`` holds each target, its temporary and
    its status - and then every temporary it made.

    A rename went through where its temporary is gone. That is read off the disk rather than
    noted by ``write``, because Ctrl-C pressed while a rename is made is raised after it, before
    ``write`` can note it. A target that existed before keeps what its rename gave it.
    A temporary is taken away as what stands at a stage's name is (:func:`_clear`): made
    writable first, since it took the access of the file it was to replace, which may be
    read-only, and only where it is a regular file or a link - a directory standing where a stage
    could not be made is no stage of this run's. A file that cannot be looked at or taken away is
    left as it is: what brought the run here is the thing to raise, not this."""
    for target, temporary, status in renames:
        with contextlib.suppress(OSError):
            if status is WriteStatus.CREATED and not temporary.exists():
                _patiently(target.unlink)
    for temporary in temporaries:
        _clear(temporary)


def _staged(stage: Path, payload: bytes) -> None:
    """Write ``payload`` into a stage made afresh at ``stage``, a name only :func:`write` gives a
    file (:data:`STAGING_SUFFIX`).

    What a run killed before it was done left there is taken away first (:func:`_clear`), and
    the stage is created where nothing is, as the edit engine creates its own stages: nothing
    that stands at the name is ever written into. Written over, a link there had the file it
    named take the bytes, and was itself renamed onto the target; and a leftover kept its mode,
    which a target the run created took in place of the one any new file gets. It is
    made in binary, as Windows needs for a file to hold the bytes written rather than each
    ``\\n`` as ``\\r\\n``. What else stands at the name - a directory - refuses the stage at
    once."""
    _clear(stage)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(stage, flags, 0o666), "wb") as handle:
        handle.write(payload)


def _clear(stage: Path) -> None:
    """Take away what stands at ``stage``, the name of a stage, where it is a regular file - made
    writable first (:func:`_discard`) - or a symbolic link, which is taken away itself and never
    followed: a link a stage's name holds is no stage, and the file it names is nobody's to
    change here. Whatever else stands there is left as it is, and so is what cannot be looked
    at or taken away - among it a name holding a NUL, which a record edited by hand may give and
    no system looks up: python refuses it with a ``ValueError`` rather than an ``OSError``.
    Windows refuses to take a directory away as it refuses a file another handle holds, and a
    directory taken for a stage was made writable and waited on for every try of a removal
    before the same failure."""
    try:
        mode = stage.lstat().st_mode
    except (OSError, ValueError):
        return
    if stat.S_ISLNK(mode):
        with contextlib.suppress(OSError):
            _patiently(stage.unlink)
    elif stat.S_ISREG(mode):
        _discard(stage)


def _keep_access(original: Path, staged: Path) -> None:
    """Give ``staged`` the permissions of ``original``, the file it is renamed onto, and its owner
    and group where this process may.

    Renamed onto it as written, it had this process's umask and user rather than the file's own:
    a file kept readable by its group alone came back readable by everybody, and one kept
    read-only came back writable. The edit engine's rule, written again here, since a
    backend may not import that engine. Giving a file away is root's alone on a posix system and
    no notion at all on Windows, so a refusal - or a system without ``chown`` - leaves the owner
    the write gave it."""
    status = original.stat()
    staged.chmod(stat.S_IMODE(status.st_mode))
    chown = getattr(os, "chown", None)
    if chown is not None:
        with contextlib.suppress(OSError):
            chown(staged, status.st_uid, status.st_gid)


def _discard(stage: Path) -> None:
    """Take ``stage`` away, made writable first: it may hold the access of a read-only file, and
    Windows refuses to delete a read-only file. A stage that is gone already, or that cannot be
    taken away, is left as it is."""
    with contextlib.suppress(OSError):
        stage.chmod(stat.S_IREAD | stat.S_IWRITE)
    with contextlib.suppress(OSError):
        _patiently(stage.unlink)


def _destination(target: Path) -> tuple[Path, bool]:
    """The file whose bytes :func:`write` replaces at ``target``, and whether it writes them
    through that file rather than staging them beside it.

    A symbolic link is followed: the file it names is the one written, staged beside it and
    renamed onto it, and the link stays the link it was, as the edit engine writes a description.
    Renamed onto the link's own name, the stage left a copy where the link was, and the file the
    link named as it had been. What is no regular file - a fifo, a device, ``/dev/fd/N``,
    ``NUL``, a directory - is written through: replaced by a regular file, a fifo's reader was
    told nothing and a device was gone, and a directory refuses the write at once, as it refuses
    a rename, without the tries a refused rename gets on Windows. Whatever cannot be looked at
    otherwise is taken for no file yet, which the stage and the rename then meet.

    A target the system finds nothing at, as it is typed, is weighed where its path leads
    (:func:`resolve_from_existing`), which is the file a write creates or finds there. On posix
    a path that climbs out of a part not there yet - ``missing/../link/d.json`` - cannot be
    looked up, though the system steps back out of that part once it is there: weighed as
    typed, such a target passed for a file to create where a file stood, which a new one was
    renamed over, the stage making ``missing`` on its way, and a run that failed later took
    back a file that was there before it. A target that can be looked at is weighed as
    it stands: resolved, ``/dev/fd/N`` leads into ``/proc`` to a name that is not there."""
    try:
        mode: int | None = target.stat().st_mode
    except FileNotFoundError:
        place = resolve_from_existing(target)
        try:
            found = place.stat().st_mode
        except OSError:
            return place, False
        return place, not stat.S_ISREG(found)
    except OSError:
        mode = None
    if mode is not None and not stat.S_ISREG(mode):
        return target, True
    return (Path(os.path.realpath(target)) if target.is_symlink() else target), False


def _patiently(act: Callable[[], object]) -> None:
    """``act`` - a rename or a removal of :func:`write`'s - tried again while the system refuses
    it access: :data:`REPLACE_TRIES` times in all on Windows, :data:`REPLACE_PAUSE` apart, and
    once elsewhere. The last refusal is raised."""
    tries = REPLACE_TRIES if sys.platform == "win32" else 1
    while True:
        try:
            act()
            return
        except PermissionError:
            tries -= 1
            if tries == 0:
                raise
        time.sleep(REPLACE_PAUSE)


def describe_write_failure(error: OSError, shown: str) -> str:
    """One line for a write that failed: the file, and what was really refused.

    ``strerror`` is the whole of what an errno carries, and for one ordinary mistake it says
    the opposite of what happened. A path longer than the platform accepts comes back from
    Windows as ``ENOENT`` - "No such file or directory" - about a file that was never
    supposed to exist yet, and the reader goes looking for a directory that is sitting right
    there. :func:`write` creates that directory itself, immediately before writing into it,
    so a missing element of the path is not a thing that happens here: the directory being
    there is the evidence that the path itself is what was refused, and its length is the
    thing to look at. Said beside the errno rather than instead of it, because the errno is
    what the platform answered and the sentence after it is a reading of it.

    ``shown`` is the path the way the caller typed it, which is not always ``error.filename``
    - a generated file is reported relative to the ``-o`` that was given - so both are used:
    the spelling to print, and the real path to weigh.
    """
    detail = error.strerror or str(error)
    if error.errno == errno.ENOENT and error.filename is not None:
        written = Path(error.filename)
        if written.parent.is_dir():
            detail += (
                f" - the directory it goes in exists, so it is the path itself that was "
                f"refused: {len(str(written))} characters, and "
                f"{len(str(written)) + len(STAGING_SUFFIX)} while it is staged beside its "
                f"target"
            )
    return f"cannot write '{shown}': {detail}"


_OPENED: Final[ContextVar[list[Path] | None]] = ContextVar("opened", default=None)
"""Where the files opened as templates are kept while a run asks for them
(:func:`templates_opened`); ``None``, keeping none, everywhere else."""


@contextlib.contextmanager
def templates_opened(into: list[Path]) -> Iterator[None]:
    """Keep in ``into`` every file that an environment of :func:`make_environment` opens while the
    block lasts, in the order they are opened: what a run read as templates, which a run asks for
    so that it writes over none of them (``SPEC.md`` section 7).

    A template reaches another by a name in its own text - ``{% import "macros.txt" as m %}`` -
    whatever the file is called, and through a folder that is a link wherever that leads. So what
    a run reads does not follow from the names in the template directory, and is noted by the
    loader, which finds and opens each."""
    token = _OPENED.set(into)
    try:
        yield
    finally:
        _OPENED.reset(token)


class _TemplateLoader(FileSystemLoader):
    """The templates of one directory, each noted as it is opened (:func:`templates_opened`)."""

    def get_source(
        self, environment: Environment, template: str
    ) -> tuple[str, str, Callable[[], bool]]:
        found = super().get_source(environment, template)
        opened = _OPENED.get()
        if opened is not None:
            # Joined as jinja joined it to open it. The path it hands back is that one shortened
            # as text, which names another file where the directory is spelled through `..` after
            # a link. A name that starts with a slash is looked for in the directory all the same.
            opened.append(Path(self.searchpath[0], *template.split("/")))
        return found


def make_environment(template_dir: Path) -> Environment:
    """A jinja environment configured the way generated source files want it."""
    return Environment(
        loader=_TemplateLoader(template_dir),
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        undefined=StrictUndefined,
    )


def render_template(
    environment: Environment,
    template_name: str,
    path: Path,
    *,
    component: str | None = None,
    **context: object,
) -> GeneratedFile:
    """Render one template, turning what it raises into something an author can act on.

    The templates are the project's own files, so a mistake in one is a usage mistake and not
    a defect of the tool: it is reported as one line naming the template rather than escaping
    as a python traceback through a library the author never imported. Jinja does not wrap
    every such mistake as a ``TemplateError`` - ``{{ 1 / 0 }}`` raises a bare
    ``ZeroDivisionError``, a filter handed the wrong type a bare ``TypeError`` - so both kinds
    are caught here and described alike: jinja rewrites the traceback of either the same way,
    so :func:`describe_template_error` finds the failing line regardless of which it is.
    ``component`` names the component a per-component template is being rendered for, so a
    failure that only one component's data provokes says which one.
    """
    try:
        template = environment.get_template(template_name)
        content = template.render(**context)
    except TemplateError as error:
        raise ValueError(
            describe_template_error(template_name, error, component=component)
        ) from None
    except Exception as error:
        # Not a TemplateError, but no less the template author's mistake than one is: raised
        # from inside the template's own body, over data this run supplied, not from ddd's own
        # code. Left uncaught here it would print as a python traceback through jinja - a
        # library the author never imported - rather than the one line every other template
        # mistake is reported as.
        raise ValueError(
            describe_template_error(template_name, error, component=component)
        ) from None
    if not content.endswith("\n"):
        content += "\n"
    return GeneratedFile(path, content)


def describe_template_error(
    template_name: str, error: Exception, *, component: str | None = None
) -> str:
    """One line: the template, the line in it, and what went wrong.

    A syntax error knows its own line. A runtime error - an undefined name under
    ``StrictUndefined``, or a bare python exception a template's own body raised - does not,
    but jinja rewrites its traceback with a frame per template line it passed through, and the
    deepest of those is where it happened. A ``{component}`` template is rendered once per
    component, with data that differs per run, so the message carries the component the
    failing render was for.

    A line belongs to the file the failing frame came from, which is not always the template
    being rendered: a macro imported from a helper fails on the helper's line, and a helper
    that does not parse is reported while the template that imports it is being loaded. Named
    under the rendered template alone, such a line points at whatever that file happens to
    carry there - usually nothing at all - so the file is named beside the line whenever the
    two differ, and left unsaid when they do not.
    """
    if isinstance(error, TemplateSyntaxError):
        line: int | None = error.lineno
        source = error.name
        reason = error.message or str(error)
    else:
        line, source = _template_frame(error)
        reason = str(error)
    where = f"template '{template_name}'"
    if component is not None:
        where += f" for component '{component}'"
    if line is not None:
        where += f", line {line}"
        if source is not None and _file_name(source) != _file_name(template_name):
            where += f" of '{_file_name(source)}'"
    return f"cannot render {where}: {reason}"


def _file_name(spelling: str) -> str:
    """The last segment of a template name or of the path jinja compiled it from.

    A template is named to jinja with ``/`` whatever the platform is, and jinja names the code
    it compiles by the path the loader read it from, so the two spellings of one file never
    match as written. Comparing and printing the last segment is what makes them comparable;
    a template directory holding two files of the same name in different subdirectories is
    the one arrangement this cannot tell apart, and it reports the name they share.
    """
    return PurePosixPath(spelling.replace("\\", "/")).name


def _template_frame(error: Exception) -> tuple[int | None, str | None]:
    """The template line a runtime error was raised from, and the file it is a line of.

    jinja marks the frames it fabricates with ``__jinja_exception__`` in their globals,
    whether it is fabricating them for one of its own exceptions or for a bare python one a
    template's body raised; the last one on the stack is the line of the template that
    actually failed, and the code object it belongs to carries that template's own path.
    ``None`` when there is no such frame to read, in which case the message goes out without
    a line rather than not at all.
    """
    line: int | None = None
    source: str | None = None
    trace = error.__traceback__
    while trace is not None:
        if trace.tb_frame.f_globals.get("__jinja_exception__") is not None:
            line = trace.tb_lineno
            source = trace.tb_frame.f_code.co_filename
        trace = trace.tb_next
    return line, source
