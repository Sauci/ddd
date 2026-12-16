"""Turning a run of the checks into what an editor draws.

Nothing here decides anything about a project. ``load_workspace`` and ``analyze`` do the same
work they do for ``ddd check``, under the same severity policy the build uses, and this module
only rearranges the result: findings are grouped by the file they belong to and each one is
given a range instead of a pointer.

Two choices shape the rest:

* **Every source of a project is published, not only the file that was saved.** A finding
  about a component is very often *caused* by another one - two components disagreeing about a
  unit is one finding on each side - so publishing only the saved file would leave half of
  every disagreement invisible until somebody happened to open the other half.
* **A file with nothing wrong is published as an empty list.** That is how the protocol says a
  previous complaint is withdrawn; leaving it out instead leaves the old squiggle on screen
  after the mistake is fixed, which is worse than never having shown it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Final

from ddd.analysis import analyze
from ddd.build_info import BuildInfo
from ddd.deliveries import Resolved
from ddd.diagnostics import (
    STANDALONE_POLICY,
    Diagnostic,
    DiagnosticBag,
    Location,
    Severity,
    SeverityPolicy,
    UnknownCheckError,
)
from ddd.ir import DataDictionary
from ddd.loading import FileRead, file_kind, load_workspace
from ddd.lsp.navigation import Descriptions, Index, Loaded, resolve_projects
from ddd.lsp.navigation import index as index_of
from ddd.plugins import PluginError
from ddd.ranges import Document, read

SOURCE: Final = "ddd"
"""What the editor shows next to each finding, so its origin is never in doubt."""

_LSP_SEVERITY: Final[dict[Severity, int]] = {
    Severity.ERROR: 1,
    Severity.WARNING: 2,
    Severity.INFO: 3,
}


@dataclass(frozen=True, slots=True)
class Run:
    """One analysis of one project: what it reported, the files it covered, what it resolved to.

    ``resolved`` is ``None`` when the analysis did not get that far - a read that reported an
    error is not analysed, and a plugin that raises stops the run - which is exactly when a
    reader of the dictionary has nothing it could trust.

    It is a :class:`~ddd.deliveries.Resolved`, the same shape ``ddd compare`` reads each side of
    a comparison into, rather than the ``DataDictionary`` alone: a project's plugins and where it
    writes each name are as much a part of what an analysis resolved as the dictionary is, and a
    caller that has one of the three has by construction the other two. Carrying the dictionary
    by itself is what left ``ddd gui``'s own comparison with no plugins to run the comparison
    hooks of, and so with a verdict that skipped every rule a plugin states.

    ``index`` is the language server's own index of where the project writes each name, built
    from the same read, or ``None`` when the project could not be read at all - which is a
    weaker condition than the above, so it is kept apart rather than folded in.

    ``files_read`` is what each file the read opened was read as - the fingerprint of the bytes
    parsed, and what their top level says the file is - the root's included where the project
    could not be read past it: the read ``index`` was built from, which is what ``ddd gui``
    describes the files of a revision by (:class:`~ddd.loading.FileRead`).
    """

    bag: DiagnosticBag
    covered: frozenset[Path]
    resolved: Resolved | None
    index: Index | None = None
    files_read: Mapping[Path, FileRead] = field(default_factory=dict)

    @property
    def dictionary(self) -> DataDictionary | None:
        """What the analysis resolved to, or ``None`` when it did not get that far."""
        return None if self.resolved is None else self.resolved.dictionary


def analyse(info: BuildInfo, *, run_plugins: bool = True) -> tuple[DiagnosticBag, frozenset[Path]]:
    """Run the checks over one configured project, exactly as its build would.

    The editor's answer; :func:`run_build` is the same run keeping the dictionary as well.
    """
    run = run_build(info, run_plugins=run_plugins)
    return run.bag, run.covered


def run_build(
    info: BuildInfo, *, includes: Sequence[str] | None = None, run_plugins: bool = True
) -> Run:
    """Run the checks over one configured project, exactly as its build would, keeping what it
    resolved to.

    Including the last step of "exactly", which used to be missing: an override naming a
    plugin's check is provisional until the project has been read, because which plugins
    there are is a property of the project, and holding it to what actually registered is
    what ``ddd check`` does before it reports anything. The server cannot answer that with a
    usage error - it has a session to keep - so it says so where the mistake is, on the
    project file the record names. Silently accepted, a build silencing a check by a name
    nothing registers looks exactly like a build silencing one that exists.

    ``includes`` is :func:`~ddd.loading.load_workspace`'s own override, passed on unchanged: the
    server's, for the one analysis that judges a removal, and never the editor's own runs.

    ``run_plugins`` false runs the checks as ``ddd check --no-plugins`` would, importing no
    plugin the project names, so that an override naming a plugin's check is accepted
    unverified while one was skipped (:meth:`~ddd.diagnostics.SeverityPolicy.verify`).
    """
    policy = SeverityPolicy.from_strings(list(info.severity), strict=info.strict)
    project = Path(info.project)
    run = _run(project, DiagnosticBag(policy), includes=includes, run_plugins=run_plugins)
    try:
        policy.verify(run.bag.registered, run.bag.skipped)
    except UnknownCheckError as fault:
        run.bag.add("plugin-invalid", str(fault), Location(project))
    return run


def run_project(
    root: Path, *, includes: Sequence[str] | None = None, run_plugins: bool = True
) -> Run:
    """Run the checks over a project description under the default severities, the way a
    project file no build configured is checked.

    ``includes`` and ``run_plugins`` are passed on to :func:`_run` unchanged - see
    :func:`run_build`.
    """
    return _run(root, DiagnosticBag(), includes=includes, run_plugins=run_plugins)


def analyse_standalone(
    path: Path, *, run_plugins: bool = True
) -> tuple[DiagnosticBag, frozenset[Path]]:
    """Run the checks over a file read as "a component on its own".

    A component names no plugin, and ``run_plugins`` is passed on all the same: what is read
    here is whatever the file holds when it is read, a project file among what it may hold."""
    policy = SeverityPolicy.from_strings(list(STANDALONE_POLICY), strict=False, standalone=True)
    run = _run(path, DiagnosticBag(policy), run_plugins=run_plugins)
    return run.bag, run.covered


def _analyse_root(
    path: Path, cache: dict[Path, Document], *, run_plugins: bool
) -> tuple[DiagnosticBag, frozenset[Path]]:
    """Run the checks over a file no build and no project above it claims.

    A project file is the whole project, whatever no build record says about it: it lists the
    components, so every check has what it needs, and the nine that need the whole project are
    exactly the ones somebody opening a project file wants to see. Reading it under the
    standalone policy silenced them for every file of the project - and, because opening a
    file republishes everything it covers, withdrew them from the components as well.

    The thinner policy stays for what it was written for: a component read alone really does
    have inputs nobody produces and outputs nobody reads, by construction rather than by
    mistake.
    """
    if _declares_a_project(path, cache):
        run = run_project(path, run_plugins=run_plugins)
        return run.bag, run.covered
    return analyse_standalone(path, run_plugins=run_plugins)


def _declares_a_project(path: Path, cache: dict[Path, Document]) -> bool:
    """Whether the file is a project file, by the loader's own reading of a kind
    (:func:`~ddd.loading.file_kind`): one stating a project beside another kind is none, and is
    read alone, where the loader refuses it as it does everywhere."""
    return file_kind(read(path, cache).data) == "project"


def _analysed(loaded: Loaded) -> tuple[DiagnosticBag, frozenset[Path]]:
    """The second phase of a run, over a project somebody has already read.

    The search for a document's containing project loads every candidate to ask whether it
    includes the document, so by the time one is found the read is done and its findings are
    in the bag it reported into. Running :func:`_run` on it read the same project a second
    time, every refresh - half a second per save on a flat project of two hundred components.
    Only the analysis is left to do, and only when the read reported no error, which is the
    same guard :func:`_run` applies for the same reason.
    """
    bag = loaded.bag
    try:
        if not bag.has_errors:
            analyze(loaded.workspace, bag)
    except PluginError as error:
        bag.add("plugin-invalid", str(error), Location(loaded.path))
    return bag, frozenset(loaded.workspace.sources())


def _run(
    root: Path, bag: DiagnosticBag, *, includes: Sequence[str] | None = None, run_plugins: bool
) -> Run:
    """The two phases of a run, and which files it turned out to cover.

    The early return when reading reported an error is the same one ``ddd check`` makes: there
    is no point resolving references between files that could not all be read. In an editor it
    shows as the semantic findings dropping away while a file is briefly unparseable, and
    coming back with the next save.

    Both phases run under the one guard, not just the second: a plugin's own model is run
    while the files are read, to validate the ``extensions`` blocks against it, so a defect in
    that model raises before the analysis is ever reached. ``covered`` is settled as each
    phase learns it, so a plugin defect during the analysis still withdraws the findings of
    every file the project covers, rather than of the project file alone.

    ``includes`` is passed on to :func:`~ddd.loading.load_workspace` unchanged, replacing the
    root project's own list for this one read alone - see :func:`run_build` - and so is
    ``run_plugins``.
    """
    covered = frozenset({root})
    resolved: Resolved | None = None
    built: Index | None = None
    files_read: dict[Path, FileRead] = {}
    try:
        workspace = load_workspace(
            root, bag, includes=includes, files_read=files_read, run_plugins=run_plugins
        )
        if workspace is None:
            return Run(bag, covered, None, files_read=files_read)
        covered = frozenset(workspace.sources())
        built = index_of(workspace)
        if not bag.has_errors:
            # Exactly what `deliveries.read_dictionary` builds for a side of a comparison given
            # as a description, from the same workspace: a run of the checks over a project and
            # a read of it as a delivery resolve the same five things, and they say so here by
            # holding one shape rather than two that have to be kept in step by hand.
            resolved = Resolved(
                analyze(workspace, bag),
                workspace.plugins,
                workspace.locate,
                True,
                workspace.sources(),
                workspace.settings,
                skipped=workspace.skipped,
            )
    except PluginError as error:
        # A hook or a model raising is a defect of the plugin, not of the project: ``ddd
        # check`` reports it as a usage error, but the server promises findings and never an
        # exception, so it is turned into one here, on the project file itself.
        bag.add("plugin-invalid", str(error), Location(root))
    return Run(bag, covered, resolved, built, files_read)


def collect(
    builds: Sequence[BuildInfo],
    documents: Iterable[Path] = (),
    root: Path | Callable[[Path], Path] | None = None,
    buffers: Mapping[Path, Document] | None = None,
    reported: dict[Path, set[Path]] | None = None,
    *,
    run_plugins: bool = True,
) -> dict[Path, list[dict[str, Any]]]:
    """Findings for every file the given builds cover, plus any document they do not.

    The result has an entry for every file that was looked at, whether or not anything is
    wrong with it, because an empty entry is what withdraws a finding that has been fixed.

    A document no build claims is checked through the projects that include it, if one lies
    above it, and only on its own when none does and no run here reported on it. That is the
    same order the hover and the jumps follow, and they have to agree: a squiggle saying a
    datatype names nothing, next to a hover that describes it in full, is worse than either
    answer on its own. ``root`` bounds the search above a document: one directory for every
    document, or what answers it for each, as the server answers it with the workspace folder
    holding the document.

    Each project is analysed once, however many of the documents it holds or answers for, and
    each description above them is read once: the server checks together every document that
    messages arriving together mark, and with ten documents open a watch event marks all ten.
    A document a build reported on is the build's alone; any other is searched for above even
    where a run reported on it already, since a project above it that the run was not may
    include it too. The documents no project answers for are read on their own last, once
    every project has reported, so that which of them a project reported on does not depend on
    the order they came in.

    A file is counted as covered by what a run *reported on*, not only by what the run managed
    to load. The two differ exactly when a run stopped early - a plugin defect ends the read
    after every file has been read and before the analysis - and counting only the load would
    then check an open file a second time on its own and publish everything about it twice.

    Every key is a resolved path, the document included, because that is the one spelling the
    loader hands back and two spellings of one file would be published as two files. Which
    words each one goes out in is the server's to decide, one layer up, where what the client
    called each document is known.

    The findings are the disk's, and so is what a file declares itself to be
    (:func:`_declares_a_project`), which decides how it is checked. Where each is drawn is the
    client's text, though: ``buffers`` holds the text of every document the client has open, by
    its resolved path, and a finding about one is drawn where that text holds its key - over the
    nearest key around it that the text holds where it does not, and at the top of a text that is
    not json (:meth:`~ddd.ranges.Document.range_of`). Drawn at the disk's place, a squiggle
    landed on whatever the text held there once lines were typed above it, unsaved.

    ``reported``, where given, takes which files each run reported on, by the resolved path of
    what it ran from: a build's project description, a description found above a document, or a
    document - what its search named that could not be read, and its run on its own where it had
    one; a document searched for is there whatever its search found. What a caller needs to tell
    a file no run reported on this time from one that a run from the same place no longer
    reports on, as the server does between two checks (:meth:`~ddd.lsp.server.Server.refresh`).

    ``run_plugins`` false reads every project as ``ddd lsp --no-plugins`` asks: no plugin a
    description names is imported, by a build's run, a search above a document or a run of a
    document on its own.
    """
    cache: dict[Path, Document] = {}
    """The files as the disk holds them, for what each declares itself."""
    drawn: dict[Path, Document] = dict(buffers or {})
    """The text each finding is drawn in: an open document's buffer, and any other file's disk."""
    grouped: dict[Path, list[Diagnostic]] = {}
    covered: set[Path] = set()
    ran: dict[Path, set[Path]] = {} if reported is None else reported

    def spoken(origin: Path, files: Iterable[Path]) -> None:
        """What one run reported on, from ``origin``: covered, and kept under it in ``ran``."""
        said = set(files)
        covered.update(said)
        ran.setdefault(origin.resolve(), set()).update(said)

    for info in builds:
        bag, sources = analyse(info, run_plugins=run_plugins)
        spoken(Path(info.project), sources | group_findings(bag, Path(info.project), grouped))
    claimed = frozenset(covered)
    descriptions = Descriptions(run_plugins=run_plugins)
    analysed: set[Path] = set()
    alone: list[Path] = []
    for document in documents:
        resolved = document.resolve()
        if resolved in claimed:
            continue
        bound = root(resolved) if callable(root) else root
        containing = resolve_projects(resolved, bound, descriptions)
        # A candidate that could not be read is named at its own file. Without this the reader
        # gets the thin standalone analysis below and nothing at all saying why: the project
        # that would have given the full answer is broken, and only the plugin can fix it.
        # Once per file: a candidate an earlier search of this call read is not read again, nor
        # named again by a later search that meets it, and one a run here reported on already
        # is not named at all.
        unreadable = DiagnosticBag()
        for path in sorted(set(containing.failed) - covered):
            unreadable.add("plugin-invalid", containing.failed[path], Location(path))
        spoken(resolved, group_findings(unreadable, resolved, grouped))
        if not containing.projects:
            alone.append(resolved)
        for loaded in containing.projects:
            description = loaded.path.resolve()
            if description not in analysed:
                analysed.add(description)
                bag, sources = _analysed(loaded)
                spoken(description, sources | group_findings(bag, loaded.path, grouped))
    for resolved in alone:
        if resolved not in covered:
            bag, sources = _analyse_root(resolved, cache, run_plugins=run_plugins)
            spoken(resolved, sources | group_findings(bag, resolved, grouped))

    return {
        path: [_as_lsp(finding, drawn, path) for finding in grouped.get(path, ())]
        for path in sorted(covered | set(grouped))
    }


def group_findings(
    bag: DiagnosticBag, fallback: Path, grouped: dict[Path, list[Diagnostic]]
) -> set[Path]:
    """Sort the findings of one run onto the files they belong to, and say which files those were.

    A finding with no location at all is about the project rather than about a place in it -
    an include that matched nothing, for one - and goes on the file the run started from,
    which is the only file the reader can be sure is open.

    The files are returned because they are the ones this run has now spoken for, which is
    what :func:`collect` needs in order not to speak for any of them twice.

    A finding equal to one already filed for that file is dropped. Every configured build is
    run, and a component linked into two images is in both of them, so one mistake in it was
    published once per image: every squiggle drawn twice and the Problems count doubled, with
    nothing in what the protocol carries to tell the two copies apart. Equal means the same
    check, message, place and severity - where two images differ about how loudly to report
    something, they really are saying two different things and both are kept.
    """
    filed: set[Path] = set()
    already = {
        (path, finding_identity(entry)) for path, entries in grouped.items() for entry in entries
    }
    for finding in bag.sorted:
        for entry in (finding, *_mirrors(finding)):
            path = entry.location.path if entry.location else fallback
            filed.add(path)
            key = (path, finding_identity(entry))
            if key in already:
                continue
            already.add(key)
            grouped.setdefault(path, []).append(entry)
    return filed


def finding_identity(finding: Diagnostic) -> tuple[str, Severity, Location | None, str]:
    """What makes two findings the same one, for a reader looking at an underline.

    Also the first match :func:`ddd.file_plans.new_errors` makes between two analyses of one
    project, and not the last: a message may name what else the project holds, so the same
    error may be worded differently once a file is gone, and what nothing matches word for word
    is counted by its check, its severity and its place instead - and by its wording, where the
    place is a whole file or none.
    """
    return (finding.check, finding.severity, finding.location, finding.message)


def _mirrors(finding: Diagnostic) -> list[Diagnostic]:
    """The same finding again, at each other place that takes part in it.

    A conflict has two sides and neither is the wrong one. ``ddd check`` reports it once, with
    a note pointing at the other declaration, which is right for a terminal: the list is read
    whole and saying it twice would be noise.

    An editor reads the other way round. Findings are attached to files, so a file with no
    finding on it looks *correct* - and of two components declaring the same output, only one
    would carry a mark, as though the other were the innocent party. Both are marked here.

    The message needs no rewriting because it already names both sides: "written by component
    'ComponentB' and by component 'ComponentA'" is as true on one as on the other. The notes
    are dropped from the copy: they read in one direction, and the copy points the other way.
    """
    if finding.location is None:
        return []
    seen = {finding.location}
    mirrors = []
    for _, location in finding.notes:
        if location is None or location in seen:
            continue
        seen.add(location)
        mirrors.append(replace(finding, location=location, notes=()))
    return mirrors


def _as_lsp(finding: Diagnostic, cache: dict[Path, Document], filed: Path) -> dict[str, Any]:
    """One finding as the protocol carries it; ``filed`` is the file it is published for."""
    location = finding.location
    document = read(location.path, cache) if location else None
    pointer = location.pointer if location else ""
    published: dict[str, Any] = {
        "range": document.range_of(pointer) if document else _WHOLE_FIRST_LINE,
        "severity": _LSP_SEVERITY[finding.severity],
        "code": finding.check,
        "source": SOURCE,
        "message": finding.message,
    }
    related = [_related(text, note, cache, filed) for text, note in finding.notes]
    if related:
        # Left out entirely rather than sent empty: this is where the "and here is the other
        # declaration" of a mismatch lands, and an empty list is a clickable nothing.
        published["relatedInformation"] = related
    return published


def _related(text: str, location: Any, cache: dict[Path, Document], filed: Path) -> dict[str, Any]:
    """One note of a finding, as somewhere the reader can jump to.

    A note without a location of its own belongs where its finding is, which the protocol has
    no way to say: every piece of related information carries a location. It is therefore
    given the first line of the file the finding is published for - which is what this
    docstring has always claimed and what an empty uri was not: a client reads ``""`` as
    ``file:///``, so the note was a thing to click that landed nowhere near the project.
    """
    if location is None:
        return {"location": {"uri": filed.as_uri(), "range": _WHOLE_FIRST_LINE}, "message": text}
    document = read(location.path, cache)
    return {
        "location": {
            "uri": location.path.as_uri(),
            "range": document.range_of(location.pointer),
        },
        "message": text,
    }


_WHOLE_FIRST_LINE: Final = {
    "start": {"line": 0, "character": 0},
    "end": {"line": 0, "character": 0},
}
