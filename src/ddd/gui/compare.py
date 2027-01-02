"""Answering the question ``ddd check`` was never asked: can the open project stand in for a
delivery already handed out?

``ddd compare`` and ``ddd check --baseline`` ask this on the command line, against a candidate
and a baseline both named there. The page only ever has one candidate - the project it has
open - so this is narrower on purpose: the reader names a baseline, and the answer is read
against the revision the session already analysed. Nothing here re-reads or re-analyses the
candidate; ``revision.dictionary`` is what the session resolved for :mod:`ddd.gui.session`'s own
purposes, and comparing it a second time would mean two copies of "how a candidate becomes a
dictionary" agreeing by coincidence rather than by construction.

Reading the baseline is not this module's to reinvent either: :func:`ddd.deliveries.read_baseline`
is the policy ``ddd compare`` reads one by - a bag of its own, the project's relaxations reaching
it and no promotion of any ``-W``, only its errors carried over - and using anything else here
would drift from ``ddd compare`` the first time either side changed.

**A comparison is :func:`ddd.deliveries.compare_deliveries`**, the one function ``ddd compare`` and
``ddd check --baseline`` call as well: :func:`ddd.compare.compare`, then
:func:`ddd.plugins.run_compare_hooks`, then the verdict. Three copies of that order were written
once and disagreed - the page's answered "can replace" for a delivery the command exits 1 on,
because it left out the hooks, and then because its verdict did not count the project's own
errors. The second half is not an extra: the built-in comparison checks grade what every
delivery has, and a plugin's comparison rules grade what *this* project stamps on it - a layout
key a dataset is keyed on, a version that has to rise with the bytes - and ``missing-plugin`` is
filed by the hooks, to say that a rule did not run at all. Running them needs the candidate's
plugins, which is why :class:`~ddd.gui.session.Revision` carries the whole
:class:`~ddd.deliveries.Resolved` the session's analysis produced rather than its dictionary
alone.

**A note on what a comparison's findings are filed on.** :func:`~ddd.lsp.diagnostics.group_findings`
is the same function that turns a session's own analysis into rows the page can draw, and it is
reused unchanged, per the same reasoning that keeps :func:`~ddd.gui.api._finding` unchanged: a
comparison finding must not route differently from a consistency finding for no visible reason.
That function's ``_mirrors`` step files a second copy of a finding at each location one of its
notes points to - right for a session, where both locations are always files of the open project,
so that neither side of an in-project disagreement looks unmarked. A comparison's own findings
never trigger it: every one of them carries the single ``location`` this module passes to
:func:`ddd.compare.compare`, and none of them attaches a note with a location of its own (checked
against the table in ``ddd/compare.py``: every note it builds is ``(text, None)``). It *can* fire
on the errors :func:`~ddd.deliveries.read_baseline` forwards, prefixed ``"in the baseline: "``,
because those are the baseline's own analysis handed back unchanged - a ``multiple-producers``
found while reading a baseline given as a multi-file project description carries a note pointing
at the *other* file that also produces the object, and both copies are the baseline's, whatever
either happens to be named. They are two rows of one statement, which ``ddd compare`` prints once,
so the reply counts its findings before they are filed (:attr:`Compared.statements`).

**Whatever it happens to be named is the part a path check cannot settle.** A baseline is named
under the session root, and the candidate's own files are under it too - a reader may legally
point ``?baseline=`` at the project it already has open, which is the very first thing anyone
compares against. When they do, a baseline finding's file coincides with a real file of
``revision.files``, id for id and path for path. Filing baseline findings through the same
``Filed`` list the comparison's own findings use, and letting the api layer resolve a route for
every entry by asking "is this file one of ``revision.files``", answered that question wrong:
a message that says "in the baseline: ..." got a live link into the open project, because the
open project and the baseline happened to be read from the same file. **The two are kept apart
instead**: :attr:`Compared.findings` is what :func:`ddd.compare.compare` itself reported, routed
normally, and :attr:`Compared.baseline_findings` is everything :func:`~ddd.deliveries.read_baseline`
forwarded, with what the server says of the baseline's plugins, always answered ``route: None`` by
the caller - marked as the baseline's by which list it is in, not by where its path happens to
resolve to.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from ddd.compare import renames
from ddd.deliveries import (
    BASELINE_PREFIX,
    Reading,
    Refusal,
    Resolved,
    compare_deliveries,
    read_baseline,
    relaxations,
)
from ddd.diagnostics import (
    CheckInfo,
    Diagnostic,
    DiagnosticBag,
    Location,
    Severity,
    SeverityPolicy,
    where,
)
from ddd.gui.session import (
    Filed,
    Revision,
    named_by,
    stamped,
    watched_by,
    words_of_change,
)
from ddd.lsp.diagnostics import group_findings
from ddd.plugins import PluginError, changed_since_imported

_REASONS: Final[dict[Refusal, str]] = {
    Refusal.NOT_JSON: "is not valid json",
    Refusal.DESCRIPTION: "is a description that could not be read",
    Refusal.DICTIONARY: "is a dumped dictionary that could not be read",
    Refusal.NEITHER: "is neither a dictionary nor a description",
}
"""What each of the reader's own refusals is called on the page, one entry per
:class:`~ddd.deliveries.Refusal` - the words are this layer's, the classification is not.

``Refusal.NOT_JSON`` covers a file whose bytes could not be read at all as well, which this
never sees: :func:`_read` opens the file first and answers *unreadable* itself, so by the time
the reader is asked the bytes are known to be there."""


@dataclass(frozen=True, slots=True)
class Cached:
    """One baseline this session has resolved, and what would make it stale."""

    file: Path
    """The file it was read from, resolved, which a finding about the baseline as a whole is
    located at."""

    resolved: Resolved
    """The side of the comparison :func:`~ddd.deliveries.read_baseline` produced."""

    forwarded: tuple[Diagnostic, ...]
    """Every diagnostic that read forwarded ("in the baseline: ..."), captured once so that a
    cache hit still reports them without reading the file again."""

    plugins: tuple[Path, ...]
    """Every file the baseline's descriptions name as a plugin by its path, sorted: none for an
    archived dump, which runs none. Whether one changed since the server imported it is asked at
    each comparison, of a baseline served from the cache as of one just read: an edit that keeps
    the file's time and size leaves the entry good, and the server runs the old code all the
    same."""

    relaxed: dict[str, Severity]
    """The relaxations of the project this baseline was read under
    (:func:`~ddd.deliveries.relaxations`): a read under other ones is another read."""

    verified: bool
    """Whether everything :attr:`stamps` names carried, when the read ended, the very stamp it was
    given *before* the read began - the order :mod:`ddd.gui.session` keeps for the open project,
    "before, never after", and the equality its poll uses. A write that moves a file's
    modification time or size while the read goes on is told, whatever time it gives the file; one
    that leaves both exactly as they were is not, here as it is not for the session. An entry
    that cannot say so is read again rather than served: it still names what is to be stamped,
    which the next read does beforehand."""

    stamps: dict[Path, tuple[int, int] | None]
    """The stamp, as :func:`~ddd.gui.session.stamped` takes them, of every file the read was made
    out of - :attr:`ddd.deliveries.Resolved.sources`, which is the whole include tree and the
    plugins for a description and the one file for an archived dump - and of every directory a
    pattern of a description's ``includes`` is matched in (:func:`~ddd.gui.session.watched_by`),
    which a component saved there changes, and nothing else the read was made out of."""


type BaselineCache = dict[Path, Cached]
"""Every baseline this session has resolved, by its resolved path - one entry each, the newest
read of it holding the entry.

**What is cached is the whole delivery, not the file that names it.** Keyed on the named file
and a fingerprint of it, an edit to a file that file *includes* would leave the key untouched
and serve a stale verdict; and comparing a project against itself - the very first thing anyone
compares against - would answer *cannot replace* or *can*, depending on nothing but whether the
entry happened to be warm. A cache in the strict sense, whose discarding changes speed and
nothing else, may not decide an answer, so an entry is used only while every file it was read
out of, and every directory a pattern of theirs is matched in, still carries the stamp it was
read at.

Nothing is kept for a baseline that did not resolve: a refusal is not a delivery, and one held
here would go stale the moment the reader fixed the file it is about.
"""

MAX_BASELINES: Final = 4
"""How many baselines the cache keeps, the one read longest ago falling off.

Every entry holds a whole :class:`~ddd.ir.DataDictionary` - "the 45 MB one of a thousand object
project", as :mod:`ddd.deliveries` sizes it - and the cache lives as long as the server, which
is a day. Re-asking one baseline costs a single entry however many times it is re-read, but
nothing bounded how many *paths* a session could name, and ``ddd gui --host`` lets somebody else
name them. Four is past what a reader flips between while comparing; the undo stack is bounded
at :data:`~ddd.gui.session.MAX_UNDO` for the same reason, and a cache in the strict sense may be
discarded at will.
"""


class BaselineRefusedError(ValueError):
    """Why ``?baseline=`` could not be read as one, for the route to answer 400 with.

    Every reason is a message a reader can act on rather than a bare refusal: the path they
    typed is the thing they have to fix, and only the message says how. Which reason it is comes
    from whoever settled it - this module for a path outside the root or one that will not open,
    and :class:`ddd.deliveries.Refusal` for everything past that.
    """


@dataclass(frozen=True, slots=True)
class Compared:
    """Whether the open project can replace a baseline, and everything the page draws about it."""

    verdict: bool
    """``True`` when no finding of severity error survived its policy: the project's own
    (:attr:`own_errors`), those the baseline carries over, and the comparison's."""

    findings: tuple[Filed, ...]
    """Every finding ``ddd.compare.compare`` itself reported, filed on the candidate exactly as
    a revision's own findings are, and routed the same way through ``_finding``."""

    baseline_findings: tuple[Filed, ...]
    """Every error the baseline's own analysis reported, forwarded here prefixed ``"in the
    baseline: "``, and ``plugin-changed``, prefixed so too, for each plugin of its own that changed
    since the server imported it. Never routed by the caller, whatever file one of these happens
    to sit at - a baseline given as a project description can share files, ids and paths with the
    open project, and being in this list rather than in ``findings`` is what marks a finding as
    the baseline's, not where it resolves to."""

    statements: tuple[int, int, int]
    """How many errors, warnings and informational findings :attr:`findings` and
    :attr:`baseline_findings` make: each once, as ``ddd compare`` counts them,
    however many files it is filed on - a disagreement the baseline forwards, on each of the
    files it concerns (the module's docstring)."""

    renames: tuple[dict[str, str], ...]
    """Every object the two sides agree is one and the same but call differently now, as
    :func:`ddd.compare.renames` already shapes them - what ``ddd compare --renames`` writes."""

    own_errors: int
    """How many errors the open project has of its own, which the verdict counts as ``ddd compare``
    exit code does: what the state's count of errors is, so that a reader told "cannot replace"
    of a project whose comparison found nothing is told why. ``plugin-changed`` is among them while
    it stands as an error, which no command files: the verdict then refuses where ``ddd compare``
    may not, until the server is restarted or the plugin's file holds the bytes it was imported
    from again."""


def compared(revision: Revision, baseline: Path, root: Path, cache: BaselineCache) -> Compared:
    """Compare what ``revision`` resolved to against the baseline named at ``baseline``, under
    every rule the command's own exit code answers by - the built-in comparison checks and the
    project's plugins' own.

    ``root`` is the session's own root, the directory a relative ``baseline`` is named from and
    the one a baseline may be *named* in: a path :func:`_resolved_baseline` finds outside it is
    refused with its reason instead of being clamped to something inside it, which would silently
    compare against a delivery nobody named. What that file includes is read wherever it points,
    as ``ddd compare`` reads it - :func:`_resolved_baseline` says why. ``cache`` is owned by the
    caller - the route itself keeps nothing between two requests - and this only ever reads it,
    adds to it and drops from it what :data:`MAX_BASELINES` puts over the edge.
    """
    candidate = revision.resolved
    if candidate is None:
        # The caller (`Api._compare`) already answers this before it ever reaches here, the way
        # `_values` and `_value_plan` answer their own "the project did not resolve" without
        # calling into a helper that cannot do anything about it either. Kept as a real check
        # and not an assertion so that a caller who does not guard it is told why, in a sentence,
        # rather than by a type error at the call to `compare` two lines down.
        raise ValueError(
            "the open project did not resolve, so it cannot be compared against a baseline"
        )
    read = _resolved_baseline(baseline, root, cache, _relaxed_by(revision))
    policy = _policy_of(revision)

    # The baseline's own errors, in a bag of their own: kept apart from `compare`'s own findings
    # from the moment they are read, exactly so that they are never routed as though they were
    # about the open project - see the module docstring's note on what this list is.
    baseline_bag = DiagnosticBag(policy)
    for diagnostic in read.forwarded:
        # Replayed rather than re-derived: a cache hit skips reading the baseline again, and its
        # errors are read back from what the first read forwarded, at the severity that read
        # gave them - under the relaxations of the project and no promotion of any `-W`, the rule
        # `read_baseline` documents.
        # `baseline_bag`'s own policy plays no part in this: every one of these calls states its
        # severity, and `DiagnosticBag.add` asks the policy for one nobody stated.
        baseline_bag.add(
            diagnostic.check,
            diagnostic.message,
            diagnostic.location,
            diagnostic.notes,
            severity=diagnostic.severity,
        )
    for plugin in read.plugins:
        # That the server runs a plugin's old code is the server's doing and no error of the
        # baseline's, so it is graded as the project's builds grade it, as `read_baseline` has a
        # plugin that a run did not run graded by the run. By its whole path: beside a finding of
        # the baseline the page has the name of its file alone, and two packages are two files
        # named `__init__.py`.
        if changed_since_imported(plugin):
            words = f"{BASELINE_PREFIX}{words_of_change([plugin.as_posix()])}"
            baseline_bag.add("plugin-changed", words, Location(plugin))
    baseline_grouped: dict[Path, list[Diagnostic]] = {}
    group_findings(baseline_bag, revision.project, baseline_grouped)
    baseline_findings = tuple(
        Filed(path, found) for path in sorted(baseline_grouped) for found in baseline_grouped[path]
    )

    compare_bag = DiagnosticBag(policy)
    # The candidate's own plugin checks, so that a finding one of their comparison rules files
    # is graded by the policy above rather than by `SeverityPolicy.resolve`'s fallback for a
    # check it has never heard of, which is `Severity.ERROR` whatever the plugin declared.
    compare_bag.register(revision.checks)
    location = where(revision.project)

    def refused(error: PluginError) -> None:
        # A hook raising is a defect of the plugin rather than of either delivery. ``ddd
        # compare`` answers a usage error; the server promises findings and never an exception,
        # so it is filed as one here, the way `ddd.lsp.diagnostics._run` files the same defect
        # met while analysing. `plugin-invalid` is an error, so the verdict refuses rather than
        # answering one the plugin's own rules never graded.
        compare_bag.add("plugin-invalid", str(error), location)

    # What both commands do, from the one place that order is written: `compare()` grades the
    # built-in comparison checks, and every rule a plugin states about a replacement -
    # ``layout/key-changed``, that a dataset keyed on an entry now reads an orphan - is run
    # after it, with ``missing-plugin``, which exists to close the hole a skipped rule leaves.
    # Missed, the verdict was a confident "can replace" with a hole in it.
    own_errors = _own_errors(revision)
    comparison = compare_deliveries(
        read.resolved,
        candidate,
        compare_bag,
        location=location,
        baseline_location=Location(read.file),
        on_plugin_error=refused,
        # The two lists the verdict also answers for, which this keeps apart from the bag: the
        # candidate's own errors and the baseline's carried ones, as the commands' one bag holds.
        held_elsewhere=own_errors + baseline_bag.count(Severity.ERROR),
    )
    compare_grouped: dict[Path, list[Diagnostic]] = {}
    group_findings(compare_bag, revision.project, compare_grouped)
    findings = tuple(
        Filed(path, found) for path in sorted(compare_grouped) for found in compare_grouped[path]
    )

    return Compared(
        comparison.verdict,
        findings,
        baseline_findings,
        _statements(compare_bag, baseline_bag),
        tuple(renames(comparison.paired)),
        own_errors,
    )


def _statements(*bags: DiagnosticBag) -> tuple[int, int, int]:
    """:attr:`Compared.statements` of ``bags``, the comparison's and the baseline's: every finding
    each holds, counted before :func:`~ddd.lsp.diagnostics.group_findings` files any of them on
    the files its notes point at - as ``ddd compare`` counts the one bag it holds both in."""
    errors, warnings, infos = (
        sum(bag.count(severity) for bag in bags)
        for severity in (Severity.ERROR, Severity.WARNING, Severity.INFO)
    )
    return (errors, warnings, infos)


def _own_errors(revision: Revision) -> int:
    """How many findings of severity error the open project has of its own: what the state counts
    of it, whichever build graded them, and so what ``ddd check`` exits 1 on, save
    ``plugin-changed`` while it stands as an error, which ``ddd gui`` alone files.

    Counted from the revision's findings rather than computed again under :func:`_policy_of`,
    which grades what the comparison files: the project's own are graded by each build's own run,
    and a project whose builds disagree about a check keeps the finding of the build that grades it
    an error - the one any build would refuse the delivery for.
    """
    return sum(1 for filed in revision.findings if filed.diagnostic.severity is Severity.ERROR)


@dataclass(frozen=True, slots=True)
class _Strictest(SeverityPolicy):
    """A policy that asks others, and gives a check the strictest grade any of them does.

    Asked when a finding is filed, so that whatever check a plugin's hook files is graded as the
    commands grade it: a list of severities made beforehand holds the checks its author thought of.
    Nor are the options of several builds one policy: a strict one that makes a check an
    information, beside one that is not strict and leaves it a warning, gives a warning, and no
    error. What is inherited beside :meth:`resolve` keeps its defaults, and says nothing of any
    build."""

    policies: tuple[SeverityPolicy, ...] = ()

    def resolve(self, check: str, info: CheckInfo | None = None) -> Severity:
        graded = (policy.resolve(check, info) for policy in self.policies)
        return min(graded, key=lambda severity: severity.rank)


def _policy_of(revision: Revision) -> SeverityPolicy:
    """The severity policy to grade the comparison's own findings with: the session's own, not a
    new control the route invents.

    A revision with no build record analysing it is checked under the defaults, the same run
    ``_analysed`` makes for it. One with several is checked under the *strictest* reading any
    of them gives a check - the worst of what each build's own ``-W`` and ``--strict`` resolve it
    to, not the first build's answer alone, whichever check it is: one of ``compare``'s own, or any
    that a plugin's hook files, flagged as a comparison check or not (:class:`_Strictest`).
    A build's own filename or discovery order must not decide a verdict: two records disagreeing
    about ``changed-interface``'s severity used to make the same comparison pass or fail by
    which one happened to sort first, which is not a property of the delivery being compared. A
    delivery any one of the project's builds would refuse is not one to call acceptable, so the
    strictest reading is the one taken - at the cost that a project whose images genuinely
    disagree is told an error where one image alone would have said warning.

    Running the comparison once per build and showing a row each, the way ``_analysed`` keeps
    two images that disagree as two findings, is not done here: a comparison finding is not
    "this build's opinion of a consistency rule" the way `group_findings`'s own docstring means
    it, and multiplying every one of them by the number of images is a part of its own rather
    than a tie-break for this one.
    """
    each = tuple(
        SeverityPolicy.from_strings(list(build.severity), strict=build.strict)
        for build in revision.builds
    )
    return _Strictest(policies=each or (SeverityPolicy(),))


def _relaxed_by(revision: Revision) -> dict[str, Severity]:
    """What a description baseline is read under: the relaxations every build of the project
    makes, each at the strictest grade any build gives it - a check one build does not relax is
    one the project does not, as :func:`_policy_of` takes the strictest reading of a check. Never
    a promotion, for the reason ``ddd compare`` gives (:func:`read_baseline`)."""
    each = [
        relaxations(SeverityPolicy.from_strings(list(build.severity), strict=build.strict))
        for build in revision.builds
    ]
    if not each:
        return {}
    return {
        check: min((one[check] for one in each), key=lambda severity: severity.rank)
        for check in set.intersection(*(set(one) for one in each))
    }


def _resolved_baseline(
    path: Path, root: Path, cache: BaselineCache, relaxed: dict[str, Severity]
) -> Cached:
    """Read the baseline named at ``path``, which must be under ``root``, through the cache.

    A relative path is one from ``root``, the directory ``ddd gui`` was started in, and never from
    the working directory of the moment: the server runs for as long as its reader works, and a
    plugin may move that directory as it is imported or in a hook.

    Confinement is checked before anything is read, on the resolved path alone - a path that
    does not exist yet still resolves - so that a reader who typed one outside the root is told
    that and nothing about the file itself. ``Path.resolve()`` then ``is_relative_to`` is the
    reading :func:`~ddd.gui.session.find_projects` already gives its own root, followed rather
    than invented a second time; a path that will not resolve at all is *unreadable*, which is
    what it is.

    **It confines the file the reader names, and not the files that file includes.** A
    description under the root whose ``includes`` point above it is read, and a finding of its
    own comes back filed at a path outside the root. That is deliberate: the include tree is how
    a project is composed and it is that project's own business - ``ddd compare`` reads it the
    same way, and holding the tree to this root here would be a second reading of "which files
    is a delivery made of", diverging from the command the first time either changed. Nor does
    it read further than the open project's own analysis can be made to read: an edit may point
    the open project's ``includes`` at a file anywhere, and that analysis then reads it, as
    ``ddd check`` does - what the directories ``ddd gui`` serves guard, and what they do not,
    :attr:`~ddd.gui.session.Revision.served` says.

    An entry already held is used only while every file it was read out of still carries the
    stamp it was read at - :func:`~ddd.gui.session.stamped`, the session's own reading of "has
    this file changed", asked of the baseline's files as the poller asks it of the candidate's -
    and so does every directory a pattern of its descriptions is matched in: a component saved on
    a pattern changes no file that was read, and makes another delivery of the baseline as it
    makes another revision of the open project (:attr:`~ddd.gui.session.Revision.watched`).
    """
    try:
        resolved = (root / path).resolve()
    except (OSError, ValueError, RuntimeError, RecursionError) as error:
        # Resolving is not total, and it is the first thing reader input meets: a NUL inside the
        # path raises `ValueError` out of the stat behind it - and `parse_qs` decodes `%00` into
        # a real one, so it arrives over the wire; on Windows, from python 3.13 on, resolving
        # hands such a path back as it is instead, and `_read`'s open refuses it - while a path
        # the filesystem refuses outright raises `OSError`, and on python 3.12 a loop of links
        # `RuntimeError` and a chain of about a thousand `RecursionError` (a `RuntimeError`
        # already, named for the reader). None is one of the three below, and unanswered here
        # each left a traceback in the terminal and a 500 telling the reader to go and read it.
        # Named as typed, because there is no resolved spelling of a path that would not resolve,
        # and no more said of it than that, as `_read` says no more.
        raise BaselineRefusedError(f"the baseline '{path.as_posix()}' is unreadable") from error
    if not resolved.is_relative_to(root):
        # In the words the tab says its reach in, naming that directory.
        raise BaselineRefusedError(
            f"the baseline '{resolved.as_posix()}' is outside the directory ddd gui was started "
            f"in, '{root.as_posix()}'"
        )
    hit = cache.get(resolved)
    if (
        hit is None
        or not hit.verified
        or hit.relaxed != relaxed
        or stamped(hit.stamps) != hit.stamps
    ):
        # Stamped before the read, by what the last read of it stamped - an entry that was not
        # kept still says which - and, for a first read, by what the description names itself
        # (:func:`~ddd.gui.session.named_by`, as the session opens a project), so that a flat
        # project is kept from its first read. Compared with the stamps after it by
        # equality, as the session compares a revision's: no window and no clock, so a write
        # that moves the time or the size, an older time and a file dated ahead included, is told.
        known = tuple(named_by(resolved)) if hit is None else tuple(hit.stamps)
        hit = _read(resolved, relaxed, known)
        # Taken out and put back rather than assigned in place, so that the entry dropped below
        # is the one read longest ago: updating a key leaves it where it first went in.
        cache.pop(resolved, None)
        cache[resolved] = hit
        while len(cache) > MAX_BASELINES:
            del cache[next(iter(cache))]
    return hit


def _read(path: Path, relaxed: dict[str, Severity], known: tuple[Path, ...]) -> Cached:
    """The baseline at ``path``, read and stamped, or the reason it is not one.

    ``known`` are the paths stamped with ``path`` before this read begins
    (:attr:`Cached.verified`): those the last read of it stamped, or, for a first read, those the
    file names itself (:func:`~ddd.gui.session.named_by`).

    The open is a probe and reads nothing: it answers *unreadable* - a file that is not there,
    a directory, one whose permissions refuse, a path no file can bear - before
    ``read_baseline`` is asked for a reading that would report it as something else entirely.
    It says *unreadable* and no more: what the system answers the open is its own, an
    error's number and the path again as python quotes a string, every backslash of a Windows path
    doubled, and differs between systems for one and the same file.
    ``open`` raises ``ValueError`` rather than ``OSError`` for a path holding a NUL, which
    resolving hands back as it is on Windows from python 3.13 on, where elsewhere it raises
    (:func:`_resolved_baseline`): refused here as unreadable all the same, the route's ``400``.
    Reading the bytes here as well would put a dumped dictionary through once more on every
    read, and a dump grows with its project. A first read parses a dump twice already, once to
    learn what it names (:func:`~ddd.gui.session.named_by`) and once in ``read_baseline``, a cost
    paid once per baseline the cache does not hold. A description is parsed twice in
    ``read_baseline``, which asks first whether it is a dump, and each project it is made of,
    itself among them, once more for what is watched of it (:func:`_watched_of`): lists of files,
    where a dump holds every object.
    """
    try:
        with path.open("rb"):
            pass
    except (OSError, ValueError) as error:
        raise BaselineRefusedError(f"the baseline '{path.as_posix()}' is unreadable") from error
    before = stamped((path, *known))
    # The bag the carried errors are forwarded into, graded by the project's relaxations as
    # ``ddd compare``'s own bag is: that is where `read_baseline` takes them from.
    own = DiagnosticBag(SeverityPolicy(dict(relaxed)))
    reading = Reading()
    try:
        found = read_baseline(path, own, reading=reading)
    except PluginError as error:
        # A description's own plugins are loaded and run while it is read - `load_workspace`
        # validates each `extensions` block against its plugin's model, and `analyze` runs the
        # check hooks - and a defect in one raises instead of reporting. Only a description can
        # reach this: a dump runs no hook of anybody's. Refused as the description it is, with
        # what the plugin did as the detail, so that the reader is told why.
        _, plugins = _watched_of(reading)
        raise BaselineRefusedError(
            _refused(path, Refusal.DESCRIPTION, str(error), plugins)
        ) from error
    watched, plugins = _watched_of(reading)
    forwarded = tuple(own.sorted)
    if found is None:
        # `read_dictionary` records one before every `return None` of its own, whichever of its
        # two readers met the file, so there is always a reason here to put into words.
        assert reading.refusal is not None
        raise BaselineRefusedError(_refusal_reason(path, reading.refusal, forwarded, plugins))
    after = stamped((*found.sources, *watched))
    verified = all(file in before and before[file] == stamp for file, stamp in after.items())
    return Cached(path, found, forwarded, plugins, dict(relaxed), verified, after)


def _watched_of(reading: Reading) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
    """What is watched of the baseline ``reading`` read, and :attr:`Cached.plugins` among it: the
    session's own answer about the open project (:func:`~ddd.gui.session.watched_by`), given of
    the project descriptions of this one. Whatever came of the read: a baseline refused for what
    its plugin does is the one most in need of telling that it changed."""
    return watched_by(path for path, file in reading.files.items() if file.kind == "project")


def _refusal_reason(
    path: Path, refusal: Refusal, diagnostics: tuple[Diagnostic, ...], plugins: Iterable[Path]
) -> str:
    """Why a baseline that did not resolve was refused, in the reader's own words - "outside the
    root" and "unreadable" are both settled before this is ever called.

    The reason comes from :class:`~ddd.deliveries.Refusal`, which the reader sets as it goes,
    and never from classifying one diagnostic out of a bag this did not fill: that told a
    description with a missing include, and a dump from a newer DDD, that they were "neither a
    dictionary nor a description" - the one refusal that means *you named the wrong file*, said
    of two files that were exactly the right kind and merely broken.

    The detail is the first error the read reported, which is the one a reader acts on, with
    :data:`~ddd.deliveries.BASELINE_PREFIX` taken off: that prefix marks a finding shown beside
    a run's own findings, and inside a sentence that has already named the baseline it reads as
    a stutter. ``read_baseline`` never answers ``None`` without forwarding at least one error
    first, so there is always one.

    Its place goes before it, as the words of most name no key: "Field required" was all that was
    said of a project of many files. That is where in the baseline it is, which the sentence has
    named, or else the file by its whole path, as the baseline is named, and where in it: the open
    project may well have a file of the same name. How many more there are goes after it, since the
    page shows none of them.
    """
    first, *more = diagnostics
    at = first.location or Location(path)
    place = at.inside if at.path == path else at.render()
    detail = f"{place}: " if place else ""
    detail += first.message.removeprefix(BASELINE_PREFIX)
    if more:
        detail += f" (and {len(more)} more error{'s' if len(more) != 1 else ''})"
    return _refused(path, refusal, detail, plugins)


def _refused(path: Path, refusal: Refusal, detail: str, plugins: Iterable[Path]) -> str:
    """One refusal, in the one shape all of them take: which file, which reason, what happened, and
    which of ``plugins``, the baseline's, changed since the server imported them, each by its whole
    path as the baseline is, and as a finding of the baseline names one (:func:`compared`).

    Mended, a plugin the baseline was refused for goes on being run by its old code, and the
    refusal goes on giving the old reason: said here or nowhere, since a refusal is no finding,
    and said whatever severity the builds give ``plugin-changed``, for the same reason."""
    said = f"the baseline '{path.as_posix()}' {_REASONS[refusal]}: {detail}"
    changed = [plugin.as_posix() for plugin in plugins if changed_since_imported(plugin)]
    return f"{said}; {words_of_change(changed)}" if changed else said
