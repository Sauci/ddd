"""Applying one declaration's value to the others that describe the same object.

Two components sharing a variable have to agree about it, and until now the editor could only
say so. This is the other half: ask for a fix anywhere in a declaration and the editor offers
to make every other declaration of that object say the same thing.

The protocol has no notion of an edit that propagates - nothing says "when this changes, change
that too" - so this is a code action, offered where the cursor is rather than applied behind
one. That is the better shape anyway: the server marks a multi-file code action
``needsConfirmation`` for a client that announced it (``_workspace_edit``), so that client shows
it in a preview first and nobody's files change without being seen - where the reader may leave
a file out, which applies the fix in part.

Four rules keep the writing safe:

* **The value is copied as source text, never re-serialised.** ``{ "kind": "linear", "factor":
  0.5 }`` arrives in the other file looking the way its author wrote it. Round-tripping it
  through a json library would arrive as four differently indented lines and turn a one line
  change into a reformatting of the file.
* **A key the target lacks is inserted next to its neighbours**, taking the indentation of the
  member above it, on its own line or beside it depending on how that object is written.
* **Silence is a value too, and travels both ways.** Two declarations disagree just as much
  when one of them says nothing, so a key can be removed from here to match the others, or
  removed from the others to match here. Removing takes exactly one comma with it - the one
  after the member, or the one before it when the member is last - which is the fiddly part
  and the reason this came last. A declaration naming a declared type is not silent about a key
  the type fixes, whatever its file holds: every builder below reads another declaration's key
  through its type (:func:`_resolved`), as the checks read it, and :func:`settled_at` reads each
  declaration a settlement asks the same way - a type whose entry has moved since the index was
  built stating what nobody can read (:class:`_Unread`), which is neither a value nor silence.
* **A fix that would leave a file the project refuses is not offered.** What a definition is,
  once the key is written, is asked of the models and of the rules of the analysis that need no
  more of the project than the declaration and the type it names (:func:`loading_problem`): a
  rule between keys - an enumeration wants an integer, a string wants a byte and no unit - is
  the models', limits that run past the largest float and a shape past the caps are the
  analysis's, and so is what a string type asks of what names it - one dimension, no display
  format - and no list of keys says any of them. Each is a ``schema`` error, and a lightbulb
  that stops the project loading takes every further fix with it. What needs more - a
  structure's leaves, a map's axes, the constant a dimension names, a plugin's ``extensions`` -
  is still the next analysis's to report. The variable's panel in ``ddd gui`` is the one client
  that may write such a value - its reader chose it - and its plan says so
  (:func:`ddd.variables.unloadable`).

Every key is offered at most two ways: somebody else's answer brought here, and this one's
answer sent out. Either may be a value or its absence. They are ordered by which component owns
the variable - a consumer is shown the producer's answer first, the producer its own - and
nothing here decides which is right, because nothing here can.

One action per key rather than one that settles the whole declaration, because two keys the
other declaration lacks would be two insertions anchored at the same position - which is not a
pair of edits any client can apply. Applying one and asking again is the way round it, and the
editor re-asks after every fix anyway.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace
from enum import Enum
from functools import partial
from pathlib import Path
from typing import Any, Final, Literal

from ddd.analysis import close_units
from ddd.editing import EditError, TextEdit, engine_edit, member_addition, removal
from ddd.identity import stamp, unstamped
from ddd.loading import description_stem, named_as_a_description, parse_json_text
from ddd.lsp.navigation import Index, Site, renameable_at
from ddd.lsp.units import (
    VocabularyProject,
    add_unit,
    rename_unit,
    text_edits,
    unit_drift,
)
from ddd.models import (
    Conversion,
    TypeConversions,
    definition_keys,
    definition_problem,
    scalar_conversion,
)
from ddd.models.objects import FIXED_BY_A_TYPE, STORAGE_NAMES, storage_keys
from ddd.plans import PlanRefusalError
from ddd.pointers import WITHIN_DEFINITION
from ddd.ranges import Document, read
from ddd.value_identity import same_value

PROPAGATED_KEYS: Final = frozenset(
    {
        "datatype",
        "typename",
        "unit",
        "conversion",
        "limits",
        "dimensions",
        "size",
        "volatile",
        "axis",
        "x_axis",
        "y_axis",
        "input",
    }
)
"""Keys every declaration of one object has to agree on, and may therefore be given.

The interface, in other words - what ``definition-mismatch`` is about. ``name`` is not here
because changing it is a rename, ``description`` because two components may describe the same
variable in their own words, and ``init`` because only a producer may state one at all.

``kind`` is left out although the declarations do have to agree on it, and it is the one key
here whose value decides which *other* keys the definition may carry: a value block has
``dimensions``, a curve has ``axis``, an axis has ``size``. Writing one declaration's ``kind``
into another therefore leaves keys behind that the new kind does not allow and keys missing
that it requires, and the file stops loading at all - a schema error, which is the one class of
finding no severity setting can turn down. A disagreement about ``kind`` is two components
describing different objects under one name, and the edit that settles it is not a key at a
time.
"""

DEFERRED_KEYS: Final = frozenset({"limits"})
"""Keys a declaration may leave to whoever states them, which the checker counts as agreement.

The one exception to silence being a value: ``definition-mismatch`` compares limits only where
both sides state them, and a consumer that leaves them out defers to the producer. Offering to
spread a range into a declaration that deferred, or to strip the one range anybody stated,
would be a fix on a declaration the checker calls clean - and taking it would change the range
the a2l publishes without a finding before or after. Two stated ranges that differ are still
reconciled both ways. Where no declaration states them there is nobody to defer to, and a
settlement writes them on the producers (:func:`settle`).
"""

QUICK_FIX: Final = "quickfix"

CODE_NOT_TOUCHED: Final = " (the code of the readers is not touched)"
"""What every reconcile fix's title says after what it changes: ``ddd check`` goes green once the
descriptions agree, and the code that reads the variable keeps the scale it was written with.

The page's fix says it in the same words (:data:`ddd.finding_fixes.CODE_NOT_TOUCHED`), and a test
holds the two to one text: one decision, titled alike wherever a reader is offered it.
"""

RECONCILED: Final = frozenset({"definition-mismatch"})
"""The finding these actions settle, so an editor can show them as its fix.

An action carrying the diagnostic it resolves is the one a client puts a lightbulb on, right
at the squiggle. Left unattached it is still offered, but only to somebody who already thought
to ask - which is the wrong way round for a fix. ``storage-mismatch`` is not here: it is about
the a2l presentation keys, which none of these actions carries, and an action claiming to
settle a finding it leaves in place is worse than one that stays quiet about it.
"""


UNIDENTIFIED: Final = frozenset({"missing-id"})
"""The finding the identity action settles, so a client can put its lightbulb on the squiggle.

Its own set rather than a member of :data:`RECONCILED`, because it settles a different kind of
thing: those actions carry one declaration's answer to another, while this one invents a value
no declaration has. Sharing the set would offer every reconcile action as a fix for a missing
id, and this one as a fix for a disagreement it does nothing about.
"""


UNKNOWN_UNIT: Final = frozenset({"unknown-unit"})
"""The finding the vocabulary actions settle, so a client can put its lightbulb on the squiggle.

Its own set for the reason :data:`UNIDENTIFIED` has one: these actions change the vocabulary, or
every place a unit is stated, rather than one declaration to agree with another.
"""


def _keys_of(document: Document, definition: str) -> tuple[frozenset[str], frozenset[str]]:
    """What the definition at that pointer accepts and must state, by its own ``kind``.

    Read from the file rather than from the object being reconciled, because the two
    declarations need not agree - a disagreement about ``kind`` is precisely one of the things
    being reported. Each side is measured against its own kind.
    """
    kind = document.value_at(f"{definition}.kind")
    return definition_keys(kind) if isinstance(kind, str) else (frozenset(), frozenset())


def _give_an_identity(
    path: Path, document: Document, definition: str, name: str
) -> dict[str, Any] | None:
    """Offer this declaration an identity, when it produces the object and states none.

    The same answer ``ddd id --assign`` would give. Which declarations want one is
    :mod:`ddd.identity`'s to say (:func:`~ddd.identity.unstamped`), and the key goes right after
    the name, where the edit engine writes it for the command, for the page's fix and for this
    one alike, in the bytes the engine lays out; a test holds the three to one text. Only the
    applying differs - the command rewrites the file, this returns an edit and lets the client
    do it. Asked of the one declaration, so the file's text is laid out once.
    """
    if all(found != definition for found, _ in unstamped(document)):
        return None
    # The operation the command and the page hand the engine (:func:`~ddd.identity.stamp`),
    # made as the engine makes it: the key right after the name, or in place of a stated
    # ``null``, laid out as the object around it is.
    operation = stamp(definition)
    return {
        "title": f"Give '{name}' an id",
        "kind": QUICK_FIX,
        "edit": {
            "changes": {path.as_uri(): [_protocol_edit(document, engine_edit(document, operation))]}
        },
    }


@dataclass(frozen=True, slots=True)
class Asked:
    """One project a position's quick fixes are asked of."""

    description: Path
    """The description it was read from, resolved: what tells it from another project. Where one
    project is asked alone (:func:`actions`), which is given the index and not the description it
    came of, the document's path stands in: nothing else is told from it."""

    built: Index
    project: VocabularyProject | None = None
    """Where a unit's plans are made in it, for a request about a unit; ``None`` otherwise, and
    for a project reached beyond the document's (:attr:`Elsewhere.holding`)."""


@dataclass(frozen=True, slots=True)
class Elsewhere:
    """What a position's quick fixes reach beyond the projects holding the document.

    The language server's are its closure of projects (:class:`ddd.lsp.navigation.Reach`) and a
    unit renamed as Rename Symbol renames it; a project asked alone reaches nothing beyond itself
    (:func:`actions`).
    """

    holding: Callable[[set[Path]], Sequence[Asked] | None]
    """Every project reached that holds one of these files, those reached only now included; or
    ``None`` where one reached only now may not be edited, which withholds every fix."""

    renamed: Callable[[str, str], dict[str, list[dict[str, Any]]] | None]
    """The first unit respelled as the second everywhere its rename reaches, as text edits by file
    uri; or ``None`` where the rename is refused."""


def actions(
    built: Index,
    path: Path,
    document: Document,
    pointer: str,
    cache: dict[Path, Document],
    reported: Sequence[dict[str, Any]] = (),
    project: VocabularyProject | None = None,
) -> list[dict[str, Any]]:
    """What an editor may offer at this position, in one project, which reaches nothing beyond
    itself: :func:`actions_across` for that project alone.

    On a key that can be propagated, that key. Anywhere else inside the declaration - on the
    ``"definition"`` line, on a nested ``limits.min``, on a selection covering the lot - every
    key that differs from the other declarations, one action each.

    The wide answer is the one that matters in practice. The finding is drawn over the whole
    declaration, so that is where the pointer lands when somebody asks for a fix; requiring
    them to have first found the offending key is asking them to do the diagnosis the fix is
    for.

    Nothing at all when there is nothing to change: a fix that does nothing teaches a reader
    to stop reading the lightbulb.

    The reconcile actions are offered whether or not the client sent a finding with its
    request; the identity one is not. It is offered only where ``missing-id`` was actually
    reported, which is what keeps it inside the project's own severity policy: a project that
    has silenced the check with ``-W missing-id=ignore`` has said it is not adopting ids yet,
    and an editor that goes on offering them anyway is arguing with a decision already made.

    The vocabulary actions are offered only where ``unknown-unit`` was reported, for the same
    reason, and on whatever states the unit - a scalar type or a structure member as much as a
    declaration. They are planned in the project ``project`` names; without one, none is.
    """
    alone = Elsewhere(lambda _: (), partial(_renamed_in, built, project, cache))
    asked = (Asked(path, built, project),)
    return actions_across(asked, path, document, pointer, cache, reported, alone) or []


def actions_across(
    asked: Sequence[Asked],
    path: Path,
    document: Document,
    pointer: str,
    cache: dict[Path, Document],
    reported: Sequence[dict[str, Any]],
    elsewhere: Elsewhere,
) -> list[dict[str, Any]] | None:
    """What an editor may offer at this position, over every project holding the document - the
    projects ``asked``, which a component linked into two images is in two of - each fix once.

    Offered once rather than once per project: two images offering one fix offered it twice,
    with one edit, and both marked preferred. A fix taking another declaration's answer into
    this one is offered where the projects offering it write the same edit under the same title,
    and not where two of them write different edits under one title, since no single press could
    be both. A fix sending this declaration's answer out is one fix over every declaration of the
    variable in every project holding the document, and in every project holding a file it
    writes, until none is new (:func:`_reached`): offered in each image apart, the fixes at a
    writer each reached one image's reader under the same title, and none reached both - and
    pressed at a reader of one image, the writer it rewrote left the other image's reader
    disagreeing. A unit's rename is planned as Rename Symbol plans it, over every project it
    reaches (:attr:`Elsewhere.renamed`).

    ``None`` where a project the fixes reach may not be edited (:attr:`Elsewhere.holding`): then
    nothing is offered.
    """
    # After the declaration's own actions, so that neither inherits the other's findings, and
    # a fix the reader asked for about the declaration keeps the preferred slot.
    declared = _on_the_declaration(asked, path, document, pointer, cache, reported, elsewhere)
    if declared is None:
        return None
    return [*declared, *_vocabulary_actions(asked, document, pointer, cache, reported, elsewhere)]


def _on_the_declaration(
    asked: Sequence[Asked],
    path: Path,
    document: Document,
    pointer: str,
    cache: dict[Path, Document],
    reported: Sequence[dict[str, Any]],
    elsewhere: Elsewhere,
) -> list[dict[str, Any]] | None:
    """The actions on the declaration around the cursor: its keys brought into agreement with
    the other declarations of its object, and an identity where ``missing-id`` was reported -
    ``None`` where a project the fixes reach may not be edited."""
    within = WITHIN_DEFINITION.match(pointer)
    if within is None:
        return []
    definition = within.group()
    name = document.value_at(f"{definition}.name")
    if not isinstance(name, str):
        return []

    joined = _joined(asked, path, document, pointer, name, cache, elsewhere)
    if joined is None:
        return None
    reconciled, preferred = joined
    offered = [_protocol_action(action, cache) for action in reconciled]
    settles = [entry for entry in reported if entry.get("code") in RECONCILED]
    if settles and offered:
        for action, decision in zip(offered, reconciled, strict=True):
            carried = [entry for entry in settles if _settles(decision.key, entry)]
            if carried:
                action["diagnostics"] = carried
        # The preferred fix is the one a lightbulb applies by itself, so it is the way the
        # ownership rule wants or none: where that way is withheld, the fix in front goes the
        # other way round - a reader's own value sent into its producer's file, or the producer
        # taking what its readers say - and passing the slot down to it would apply what nobody
        # chose (``Reconciliation.leads``).
        if preferred:
            offered[0]["isPreferred"] = True

    # Appended rather than folded into the loop above: it settles its own finding and answers
    # a different question, so it must not inherit the reconcile actions' diagnostics or take
    # the preferred slot from a fix the reader actually asked for.
    unstamped = [entry for entry in reported if entry.get("code") in UNIDENTIFIED]
    if unstamped:
        identity = _give_an_identity(path, document, definition, name)
        if identity is not None:
            identity["diagnostics"] = unstamped
            offered.append(identity)
    return offered


_COMPARED: Final = re.compile(
    r"(?:\(|, )(kind|datatype|unit|shape|conversion|references|volatile|limits): "
)
"""Where a ``definition-mismatch`` message names a key it found different, as the checks spell
it: ``(datatype: uint8 != uint16, unit: 'V' != 'Hz')``."""

_KEYS_OF_A_COMPARED_ONE: Final = {
    "datatype": frozenset({"datatype", "typename"}),
    "shape": frozenset({"dimensions", "size"}),
}
"""The keys one of the compared fields is written by, where it is not the one key of its name.
``references`` is not here: it names each reference that differs (:data:`_REFERENCES`)."""

_REFERENCES: Final = re.compile(
    r"references: (.*?) != (.*?)(?=, (?:kind|datatype|unit|shape|conversion|volatile|limits): |\)$)"
)
"""The two sides of the ``references`` of a message, as ``axis=Speed, input=Raw`` or ``none``."""


def _references_that_differ(message: str) -> frozenset[str] | None:
    """The keys among ``axis``, ``x_axis``, ``y_axis`` and ``input`` whose target a message says
    two declarations spell differently, or ``None`` where it does not say.

    The checks compare them as one field, so a message names a map's two axes together, and a
    curve's axis with its input; the fix of one key leaves the others' difference in place."""
    found = _REFERENCES.search(message)
    if found is None:
        return None
    sides = [
        {} if side == "none" else dict(item.split("=", 1) for item in side.split(", "))
        for side in found.groups()
    ]
    return frozenset(
        key for key in {*sides[0], *sides[1]} if sides[0].get(key) != sides[1].get(key)
    )


def _settles(key: str, finding: dict[str, Any]) -> bool:
    """Whether the fix of one key settles a finding a client sent: one naming that key alone.

    A ``definition-mismatch`` names every key it found different, and a fix writes one
    (:data:`PROPAGATED_KEYS`): a finding naming two stays after either, and an action carrying a
    finding it leaves in place is the one :data:`RECONCILED` rules out. A client sending a
    finding that names no key - less than the server publishes - has it carried by every fix,
    as it was before the message was read.
    """
    message = finding.get("message")
    spelled = message if isinstance(message, str) else ""
    named = set(_COMPARED.findall(spelled))
    if not named:
        return True
    if "references" in named:
        named.discard("references")
        differing = _references_that_differ(spelled)
        if differing is None or differing != {key}:
            return False
    return all(key in _KEYS_OF_A_COMPARED_ONE.get(compared, {compared}) for compared in named)


type _Fix = tuple[str, str]
"""What tells one way of settling a declaration from another across projects: one sending this
declaration's answer out, by its key; one taking another's in, by its title, which names whose."""


def _fix(decision: Reconciliation) -> _Fix:
    return ("sends", decision.key) if decision.spreads else ("takes", decision.title)


def _spread_value(decision: Reconciliation) -> str | None:
    """The value a decision sending this declaration's answer out spreads: what each declaration
    it changes comes to state, or ``None`` for the key taken out. A builder makes such a decision
    only where it changes one."""
    return decision.settlement.changes[0].raw


def _differs(known: Reconciliation, other: Reconciliation) -> bool:
    """Whether two projects' ways of one :func:`_fix` would write different things: two values
    sent out for one key, or two edits taken in under one title."""
    if known.spreads:
        return _spread_value(known) != _spread_value(other)
    return known.settlement != other.settlement


def _joined(
    asked: Sequence[Asked],
    path: Path,
    document: Document,
    pointer: str,
    name: str,
    cache: dict[Path, Document],
    elsewhere: Elsewhere,
) -> tuple[list[Reconciliation], bool] | None:
    """Every project's ways to settle the declaration at ``pointer``, put together, and whether the
    first of them is preferred; ``None`` where a project they reach may not be edited.

    One way is offered once however many projects offer it, in the order the first of them does.
    Two projects offering one under one title and writing different edits - two producers'
    values, two consensuses, two values a type states in two images - offer neither, nor two
    sending out different values for one key. The first is preferred where it is the first way
    offered of every project that offers one, and leads there; a project offering none - the
    declaration alone in it - has no say. A way withheld once every project is settled
    (:func:`_spread`) is not offered, and has no say either: asked before, a removal withheld
    because a type keeps its key took the slot from the next key's fix, which leads.
    """
    offered: dict[_Fix, Reconciliation] = {}
    differing: set[_Fix] = set()
    ways: list[list[Reconciliation]] = []
    """Each project's ways, in its own order."""
    for each in asked:
        decisions = reconciliations(each.built, path, document, pointer, cache)
        ways.append(decisions)
        for decision in decisions:
            if _differs(offered.setdefault(_fix(decision), decision), decision):
                differing.add(_fix(decision))
    sending = {
        fix: decision
        for fix, decision in offered.items()
        if decision.spreads and fix not in differing
    }
    reached = _reached(sending, asked, name, cache, elsewhere)
    if reached is None:
        return None
    settled, measured = reached
    joined: list[Reconciliation] = []
    for fix, decision in offered.items():
        if fix in differing:
            continue
        spread = (
            _spread(decision, name, settled[fix], measured[fix]) if decision.spreads else decision
        )
        if spread is not None:
            joined.append(spread)
    kept = {_fix(decision) for decision in joined}
    firsts: list[_Fix | None] = []
    for decisions in ways:
        first = next((decision for decision in decisions if _fix(decision) in kept), None)
        if first is not None:
            firsts.append(_fix(first) if first.leads else None)
    preferred = bool(joined) and all(first == _fix(joined[0]) for first in firsts)
    return joined, preferred


def _reached(
    sending: dict[_Fix, Reconciliation],
    asked: Sequence[Asked],
    name: str,
    cache: dict[Path, Document],
    elsewhere: Elsewhere,
) -> tuple[dict[_Fix, list[Settlement]], dict[_Fix, set[Site | None]]] | None:
    """Each decision sending this declaration's answer out, settled in every project holding the
    document, and then in every project holding a file one of them writes there, until none is
    new, and the declarations that the others are measured against in those projects, for its key
    (:func:`_measured_against`); ``None`` where a project reached so may not be edited.

    A component linked into two images is in two projects, and a value written into it is
    written for both: a reader's unit sent into the writer two images share is the writer's in
    the other image too, and the reader of that image has to take it as well, or the fix moves the
    disagreement there. One closure for every decision of the position, as Rename Symbol has one:
    a project one of them reaches is settled by the others too, for the variable they all settle.
    """
    settled: dict[_Fix, list[Settlement]] = {fix: [] for fix in sending}
    measured: dict[_Fix, set[Site | None]] = {fix: set() for fix in sending}
    seen: set[Path] = set()
    projects: Sequence[Asked] = asked
    while projects:
        written: set[Path] = set()
        for each in projects:
            seen.add(each.description)
            for fix, decision in sending.items():
                settlement = settle(each.built, name, decision.key, _spread_value(decision), cache)
                settled[fix].append(settlement)
                measured[fix].add(_measured_against(each.built, name, decision.key, cache))
                written.update(change.site.path for change in settlement.changes)
        if not written:
            # Nothing is sent out: no file is written, and none of another project is reached.
            break
        held = elsewhere.holding(written)
        if held is None:
            return None
        projects = [each for each in held if each.description not in seen]
    return settled, measured


def _measured_against(
    built: Index, name: str, key: str, cache: dict[Path, Document]
) -> Site | None:
    """The declaration of ``name`` that a ``definition-mismatch`` compares the ``key`` of the others
    with, or ``None`` in a project where it compares none.

    It is the one the analysis builds the object from: of several producers the ``local`` one, or
    else the first by the name of its component, and where nothing produces it the first one read.
    Where that one leaves the key to whoever states it (:data:`DEFERRED_KEYS`), it is the first one
    read that does.
    """
    producers = sorted(
        built.producers.get(name, ()),
        key=lambda site: (built.scopes[site] != "local", built.components[site.path]),
    )
    return next(
        (
            site
            for site in (*producers[:1], *built.declarations.get(name, ()))
            if key not in DEFERRED_KEYS or _states(built, site, name, key, cache)
        ),
        None,
    )


def _spread(
    decision: Reconciliation,
    name: str,
    settlements: Sequence[Settlement],
    measured: Collection[Site | None],
) -> Reconciliation | None:
    """A decision sending this declaration's answer out, over every project it reaches, or
    nothing where that is not one fix the editor offers.

    Each declaration is changed once, however many of those projects hold it, and not where one of
    them cannot change it there. What cannot take the value is left out of the fix and the rest
    reconciled, as one project's fix always was (:func:`settle`) - but for a declaration whose
    buffer has moved since the index was built (``unreachable``), whose file no longer names the
    variable at that pointer: the fix is withheld then, rather than performed in part, as the fixes
    that read the other declarations withhold, and a rename beside it is refused. Nor is a key
    taken out while a declaration naming a type that states it is among those that cannot lose it,
    this one or another: that declaration goes on stating the key whatever the rest lose, and the
    silence spread to them is not one it shares. Nor is anything sent out past one of ``measured``,
    the declarations that the others are measured against, that cannot take it: the finding that
    the fix is offered for would stay, and every declaration the fix wrote be given one.
    """
    raw = _spread_value(decision)
    changes: dict[Site, Settled] = {}
    unsettled: dict[Site, Unsettled] = {}
    for settlement in settlements:
        for left in settlement.unsettled:
            unsettled.setdefault(left.site, left)
        for change in settlement.changes:
            changes.setdefault(change.site, change)
    reasons = {left.reason for left in unsettled.values()}
    if "unreachable" in reasons or (raw is None and "type" in reasons):
        return None
    if any(site in unsettled for site in measured):
        return None
    taken = tuple(change for site, change in changes.items() if site not in unsettled)
    if not taken:
        return None
    return replace(
        decision,
        title=_sent_out(decision.key, name, raw, len(taken)),
        settlement=Settlement(taken, tuple(unsettled.values())),
    )


def _sent_out(key: str, name: str, raw: str | None, elsewhere: int) -> str:
    """The title of a fix sending this declaration's answer for ``key`` out to ``elsewhere`` other
    declarations: its value applied to them, or the key taken out of them for ``None``."""
    others = f"{elsewhere} other declaration{'s' if elsewhere != 1 else ''} of '{name}'"
    if raw is None:
        return f"Remove the {key} from {others}"
    return f"Apply this {key} to {others}"


def _renamed_in(
    built: Index,
    project: VocabularyProject | None,
    cache: dict[Path, Document],
    unit: str,
    new: str,
) -> dict[str, list[dict[str, Any]]] | None:
    """``unit`` respelled ``new`` in one project alone, as ``ddd gui`` plans it in the project it
    has open; ``None`` where the plan is refused, would be made in a buffer that has moved what the
    index found - its pointers are the disk's, and made there it would respell whatever sits there
    now - or cannot be made in a buffer as it stands, a units file caught halfway through an edit.
    """
    # Asked only for a project the request planned a unit's fixes in (:func:`_vocabulary_actions`).
    assert project is not None
    if unit_drift(built, unit, cache):
        return None
    try:
        return text_edits(rename_unit(built, project, unit, new, cache), cache)
    except (PlanRefusalError, EditError):
        return None


def reconciliations(
    built: Index,
    path: Path,
    document: Document,
    pointer: str,
    cache: dict[Path, Document],
    *,
    owned: bool = False,
) -> list[Reconciliation]:
    """Every way to settle the declaration at ``pointer``, in the order to offer them.

    On a key that can be propagated, that key; anywhere else inside the declaration, every key
    that differs from the other declarations. Two ways at most per key - somebody else's answer
    brought here, and this one's answer sent out - ordered by which side owns the variable, the
    first of each pair marked as the direction the ownership rule wants
    (:attr:`Reconciliation.leads`).

    ``owned=True`` keeps only the first of each key's pair - the direction the ownership rule
    wants for this declaration - or nothing when that direction does not exist, and nothing at
    all, for every key, when the variable has no single producer: two components writing it, or
    none, leaves no side to take without the tool choosing a winner it has no standing to choose.
    The editor calls without it, offering both (and whatever else two or no producers still
    leaves reachable) and letting the reader pick; ``ddd gui`` calls with it, because a button
    whose direction the reader has to work out is not the one press it exists to be, and falling
    through to the *other* direction when the wanted one is missing would have a consumer rewrite
    its producers, a producer adopt its consumers' consensus, or - with no producer to prefer at
    all - one disagreeing declaration overwrite another in a dispute neither of them owns.

    Kept taking is also widened to every declaration of the variable, not left at the one it was
    computed for: the editor's own actions reach where the cursor is, which is right for a
    cursor and wrong for a finding, where pressing the button means the disagreement over
    everywhere, not moved along to the next file that still carries it. Giving needs no such
    widening - it is built from :func:`settle` already, which never reached only one file.

    The builders are told which reach they are being asked for, because a removal's own
    "otherwise this settles nothing" depends on it: a consumer taking a key out while another
    consumer keeps it changes nothing about the disagreement, and taking it out of every
    declaration at once ends it.

    Taking is narrower too, under ``owned=True``: adopting what the other readers agree on is
    offered to the editor, never to the page. It only ever arises with a silent producer - the
    one case ``_from_producer`` cannot answer for - and a silent owner is not standing in for
    its readers' consensus, whatever they happen to agree on among themselves.

    A way sending this declaration's answer out is answered with every declaration it leaves out
    among its settlement's ``unsettled``, which the page refuses whole. The editor puts every
    project's ways together (:func:`_joined`), settles such a way again over every project it
    reaches, and withholds it there for a declaration whose buffer moved, whose type keeps the
    key it takes out, or that the others are measured against (:func:`_spread`).

    The declaration asked at is the one the index found at ``path`` resolved, which is how every
    site of the index is spelled. An editor sends the path it opened the document under, through a
    junction or a link as readily as not, and taken as it came it equalled no site of the index:
    the producer was taken for a reader of its own variable, its own declaration counted among the
    others, so that its removal was lost, and its fixes were ordered as a reader's, none leading.
    """
    within = WITHIN_DEFINITION.match(pointer)
    if within is None:
        return []
    definition = within.group()
    name = document.value_at(f"{definition}.name")
    if not isinstance(name, str):
        return []
    here = Site(path.resolve(), definition)
    key = pointer.rsplit(".", 1)[-1]
    if pointer == f"{definition}.{key}" and key in PROPAGATED_KEYS:
        wanted = [key]
    else:
        wanted = _keys_stated(built, document, definition, cache) + _missing(
            built, here.path, document, name, definition, cache
        )
    produces = here in built.producers.get(name, ())
    owner = len(built.producers.get(name, ())) == 1
    if owned and not owner:
        # No single owner, so no direction for a fix to flow in. Two components writing one
        # variable - or none writing it - is its own finding, and settling the disagreement
        # between them would be choosing a winner this has no standing to choose.
        return []
    # Whether what is taken will reach every declaration of the variable rather than this one:
    # the page's reach, and what the builders below have to know before deciding that a removal
    # settles nothing.
    widened = owned and not produces
    offered: list[Reconciliation] = []
    for candidate in wanted:
        # Two ways to settle a key, and at most one of each. Taking is somebody else's answer
        # brought here - the producer's for preference, the one the rest agree on otherwise,
        # or their silence. Giving is this declaration's answer sent out, value or silence.
        taken = _from_producer(built, here, document, name, candidate, cache) or _remove_here(
            built, here, document, name, candidate, cache, across=widened
        )
        if not owned:
            # The editor offers a consensus among the other declarations where the producer is
            # silent. The page does not: with one owner guaranteed above, a silent owner means
            # there is no owner's answer to take, and what the other readers happen to agree on
            # is not one.
            taken = taken or _adopt(built, here, document, name, candidate, cache)
        given = _propagate(built, here, document, name, candidate, cache) or _remove_elsewhere(
            built, here, document, name, candidate, cache
        )
        # A consumer is offered the producer's value first; the producer is offered its own,
        # outward. Which side owns the variable is not a matter of taste here - it is the rule
        # the whole tool is built on, and the fix that reads naturally is the one that follows
        # it rather than the one that quietly redefines somebody else's data.
        ordered = [given, taken] if produces else [taken, given]
        if owned:
            first = ordered[0]
            if widened and first is not None:
                first = _across(built, name, first, cache)
            ordered = [first]
        if owner and ordered[0] is not None:
            # Where two components write the variable, or none does, the editor still offers
            # both ways in the order above, but neither is an owner's, so neither leads.
            ordered[0] = replace(ordered[0], leads=True)
        offered.extend(action for action in ordered if action is not None)
    return offered


def _across(
    built: Index, name: str, action: Reconciliation, cache: dict[Path, Document]
) -> Reconciliation:
    """One declaration's settlement widened to every declaration of the variable.

    The editor changes what the cursor is in, which is the right reach for a cursor and the
    wrong one for a finding: a reader pressing a finding's button means the disagreement to be
    over, not to move to the next file that still carries it.

    ``action`` is a *taking* decision, which settles exactly one declaration - the one asked
    at - and whose single change is therefore the value to widen. :func:`reconciliations` calls
    this on ``ordered[0]`` of a row that does not produce the variable, where ``owned=True``
    leaves ``_from_producer`` or ``_remove_here`` and nothing else, and both build their
    settlement from one :class:`Settled` literally. The two builders that reach several
    declarations, ``_propagate`` and ``_remove_elsewhere``, are the giving direction and never
    arrive here. Said here because the unpack below is where it would be discovered otherwise,
    as a ``ValueError`` out of ``GET /api/fix`` - a 500 rather than a missing button.
    """
    (change,) = action.settlement.changes
    return Reconciliation(
        action.title, action.key, settle(built, name, action.key, change.raw, cache)
    )


def _vocabulary_actions(
    asked: Sequence[Asked],
    document: Document,
    pointer: str,
    cache: dict[Path, Document],
    reported: Sequence[dict[str, Any]],
    elsewhere: Elsewhere,
) -> list[dict[str, Any]]:
    """Put the unit under the cursor into the vocabulary, or respell it everywhere as a unit the
    vocabulary lists.

    Both are the plans of :mod:`ddd.lsp.units`, the ones ``ddd gui`` makes, so an editor and the
    page write the same edit. The spellings offered are the finding's own suggestions -
    :func:`ddd.analysis.close_units` over the same vocabulary - so the lightbulb never proposes
    a unit the message did not name, and a unit nothing is close to is offered no rename at
    all. A plan that is refused is not offered.

    Planned in each project asked whose vocabulary does not list the unit, and offered once. The
    unit is added where every one of them adds it with the same edit, and nowhere where they add
    it to different files: an image holding both would list it twice. It is renamed as Rename
    Symbol renames it (:attr:`Elsewhere.renamed`), over every project the rename reaches, onto
    each spelling one of them suggests.
    """
    unknown = [entry for entry in reported if entry.get("code") in UNKNOWN_UNIT]
    subject = renameable_at(document, pointer)
    if not unknown or subject is None or subject[0] != "unit":
        return []
    unit = subject[1]
    # A vocabulary that lists the unit now is newer than the finding.
    planning = [
        (each.built, each.project)
        for each in asked
        if each.project is not None and unit not in each.built.vocabulary
    ]
    added: list[dict[str, list[dict[str, Any]]]] = []
    for built, project in planning:
        # Refused, or not an edit the engine can make in the buffer as it stands - a units file
        # caught halfway through an edit: either way there is nothing to offer.
        with contextlib.suppress(PlanRefusalError, EditError):
            added.append(text_edits(add_unit(built, project, unit, cache), cache))
    plans: list[tuple[str, dict[str, list[dict[str, Any]]] | None]] = []
    if added and all(changes == added[0] for changes in added):
        plans.append((f"Add '{unit}' to the vocabulary", added[0]))
    suggested = dict.fromkeys(
        close for built, _ in planning for close in close_units(unit, sorted(built.vocabulary))
    )
    plans.extend(
        (f"Rename '{unit}' to '{close}' everywhere", elsewhere.renamed(unit, close))
        for close in suggested
    )
    return [
        {"title": title, "kind": QUICK_FIX, "edit": {"changes": changes}, "diagnostics": unknown}
        for title, changes in plans
        if changes is not None
    ]


def interface_keys(members: Any) -> list[str]:
    """The propagatable keys an object states, in the order they are written; one written ``null``
    is not among them.

    Tolerant of being handed something that is not an object at all: a definition is one in
    every file that loaded, but these are read from disk a moment after the loader saw them,
    and a file rewritten in between should not take the server down.
    """
    if not isinstance(members, dict):
        return []
    return [key for key in members if key in PROPAGATED_KEYS and members[key] is not None]


@dataclass(frozen=True, slots=True)
class Settled:
    """One declaration a settlement changes, and what it states from then on."""

    site: Site
    raw: str | None
    """The json text the declaration is to state, or ``None`` to stop stating the key at all."""


@dataclass(frozen=True, slots=True)
class Unsettled:
    """One declaration a settlement cannot change, and why not."""

    site: Site
    reason: Literal["unreachable", "kind", "type", "storage", "load", "unproduced"]
    """``unreachable``: its file no longer names the variable at that pointer, or no longer
    reads as json. ``kind``: its kind has no such key, or requires the one being taken out.
    ``type``: it names a declared type that fixes the key to another value, or whose entry has
    moved since the index was built, so that what it fixes cannot be read. ``storage``: the
    key is the storage it named, or would name it a second way - what
    :func:`ddd.models.objects.storage_keys` answers. ``load``: the models or the analysis refuse
    its definition with the key written, or the type it names, by a rule none of the others
    holds - :func:`loading_problem`. ``unproduced``: the key is one a declaration may leave to
    whoever states it (:data:`DEFERRED_KEYS`), no declaration states it, and none produces the
    variable, so that none is the one to state it - every declaration is answered so, by
    :func:`settle`."""

    type_name: str | None = None
    """The declared type that fixes the key, when ``reason`` is ``type``."""

    problem: str | None = None
    """What ``ddd check`` would file as ``schema`` of the definition with the key written, in its
    sentence, when ``reason`` is ``load``: the models', or the analysis's."""


@dataclass(frozen=True, slots=True)
class Settlement:
    """What making every declaration of one variable state one value for one key takes."""

    changes: tuple[Settled, ...]
    unsettled: tuple[Unsettled, ...]


def _type_named(document: Document, definition: str) -> str | None:
    """The declared type ``definition`` names, or ``None`` when it names none.

    Read by value, not by the json text a member happens to hold: written ``"typename": null``,
    it has text but names nothing, and a plain declaration that happens to state that beside its
    ``datatype`` has to read the same way wherever the question is asked. :func:`settled_at` and
    :func:`_assign` each need exactly this answer, so it is asked here once instead of spelled
    out twice - the two cannot drift into different answers for the same shape.
    """
    typename = document.value_at(f"{definition}.typename")
    return typename if isinstance(typename, str) else None


def type_conversions(built: Index, cache: dict[Path, Document]) -> TypeConversions:
    """What the project's scalar types fix, as a declaration naming one is told it.

    The conversion of the type of a name, read from the file that declares it as it stands - the
    way :func:`_fixed_by` reads what a type states - through the model of the entry
    (:func:`ddd.models.scalar_conversion`), or ``None`` for a name the project does not declare
    as a scalar type, and for one whose entry has moved since the index was built: a place that
    names another type now says nothing of this one, as a declaration that has drifted is
    treated as absent (:func:`_at_site`). Looked up when asked, and only for a declaration that
    names a type, so a project of plain declarations never reads a types file for this.
    """

    def conversion_of(typename: str) -> Conversion | None:
        site = built.types.get(typename)
        if site is None:
            return None
        entry = read(site.path, cache).value_at(site.pointer)
        if not isinstance(entry, dict) or entry.get("name") != typename:
            return None
        return scalar_conversion(entry)

    return conversion_of


def loading_problem(
    document: Document,
    definition: str,
    key: str,
    raw: str | None,
    *,
    types: TypeConversions | None = None,
) -> str | None:
    """What the project would refuse of the definition at ``definition`` once ``key`` states
    ``raw`` - or states nothing, for ``None`` - or ``None`` where it still loads.

    The definition as the key would leave it, asked of the models and of the rules of the
    analysis that need no more of the project than the declaration and the type it names
    (:func:`ddd.models.definition_problem`), and in their words: what ``ddd check`` files as
    ``schema``, which ``ddd gui`` counts as a file that did not load. ``types`` says what the
    project's types fix (:func:`type_conversions`): without it nothing is asked of a type, and a
    declaration naming a string type is judged by what a definition alone says. The declaration
    is read and never changed: a copy of its members is what is asked, so that a question about a
    value leaves the document it was asked of as it was. ``definition`` names an object - the
    precondition :func:`settled_at` checks first and a settlement's sites keep.

    ``raw`` is the text of a value in some document, and a document is read as python reads
    json - an editor's buffer as much as a file - which takes what the loader refuses: a key
    written twice, ``NaN``. Written into another file that text is a ``json-syntax`` error, so
    it is answered as the problem it is, in the loader's words, and not raised: a request that
    raised here ended the language server's run.
    """
    left = {
        member: value for member, value in document.value_at(definition).items() if member != key
    }
    if raw is not None:
        try:
            left[key] = parse_json_text(raw)
        except ValueError as refused:
            return str(refused)
    return definition_problem(left, types)


def settled_at(
    built: Index,
    site: Site,
    name: str,
    key: str,
    raw: str | None,
    cache: dict[Path, Document],
    *,
    withholding: bool = True,
    deferring: bool = True,
) -> Settled | Unsettled | None:
    """What one declaration does about ``raw`` for ``key``: take it, refuse it, or nothing.

    ``None`` where there is nothing to do - the declaration already means that value, or it is
    leaving a deferred key to whoever states it. The body of :func:`settle`'s own loop, lifted
    so that an action changing one declaration asks it the same question a whole settlement
    asks of each: the two must not drift into two readings of "can this declaration take it".
    ``deferring=False`` is the one question a settlement asks that no action changing one
    declaration does: of a producer of a variable no declaration states a deferred key of, which
    has nobody to leave it to (:func:`settle`).

    A declaration naming a declared type takes none of the keys the type fixes - every key of
    :data:`ddd.models.objects.FIXED_BY_A_TYPE`, the ``datatype`` as much as what it means: it
    agrees when the type states ``raw``, and refuses otherwise - stating the key beside the type
    is an error the loader reports, not an override. Read from what the declaration *resolves
    to*, in other words, which is what ``definition-mismatch`` compares and what makes a
    ``typename`` carrying the answer something other than silence.

    Nor does a declaration give up the storage it named, or name it a second way. That is
    :func:`ddd.models.objects.storage_keys`', the same reading the variable's panel hides its
    "state nothing" by, and the loader refuses a file either would write: a ``datatype`` taken
    out, or a ``typename`` written beside one, leaves storage named twice or not at all - by what
    the two keys mean, the same way :func:`_type_named` reads ``typename`` above, so an explicit
    ``null`` beside a stated ``datatype`` is a plain declaration and not one caught here either.

    Nor does a declaration take a value that leaves its definition unable to load: what none of
    the rules above can say - an enumeration beside a float, a string beside a unit, limits or
    anything but one dimension, limits that run past the largest float, a string type named with
    none or with two - is the models' to say, or the analysis's where it needs no more of the
    project than the declaration and the type it names (:func:`loading_problem`), asked last, of
    the definition as the key leaves it. A fix whose declaration is refused so is withheld, in the
    editor and in ``ddd gui`` alike, and the project is spared the ``schema`` error that no severity
    turns down. ``withholding=False`` is the one client that chooses otherwise, the variable's
    panel: its reader chose the value, so it is settled, and what the loader will say of it is told
    before it is written (:func:`ddd.variables.unloadable`).
    """
    document = _at_site(site, name, cache)
    if document is None:
        return Unsettled(site, "unreachable")
    typename = _type_named(document, site.pointer)
    if key in FIXED_BY_A_TYPE and typename is not None:
        # A type whose entry has moved (:class:`_Unread`) equals no text and no silence, so it is
        # refused whatever ``raw`` is: taking the key out beside it settles nothing anybody knows.
        if _fixed_by(built, typename, key, cache) != raw:
            return Unsettled(site, "type", typename)
        return None
    stated = document.stated_at(f"{site.pointer}.{key}")
    if _already(key, stated, raw) or (deferring and key in DEFERRED_KEYS and stated is None):
        return None
    named = [
        name for name in STORAGE_NAMES if document.value_at(f"{site.pointer}.{name}") is not None
    ]
    storage, another = storage_keys(named)
    if (raw is None and key in storage) or (raw is not None and key in another):
        return Unsettled(site, "storage")
    accepted, required = _keys_of(document, site.pointer)
    if (raw is None and key in required) or (raw is not None and key not in accepted):
        return Unsettled(site, "kind")
    if withholding:
        problem = loading_problem(
            document, site.pointer, key, raw, types=type_conversions(built, cache)
        )
        if problem is not None:
            return Unsettled(site, "load", problem=problem)
    return Settled(site, raw)


def settle(
    built: Index,
    name: str,
    key: str,
    raw: str | None,
    cache: dict[Path, Document],
    *,
    withholding: bool = True,
) -> Settlement:
    """Which declarations of ``name`` change for every one of them to state ``raw`` as ``key``,
    and which of them cannot.

    One rule for two callers. The language server's "Apply this unit to N other declarations"
    leaves out what cannot change and offers the rest; ``ddd gui`` refuses the whole change
    instead, because its reader chose a value for the variable and a change that reaches only
    some of its declarations is not the one they chose. Deciding here, once, is what keeps the
    editor and the page from disagreeing about what a change touches.

    ``withholding`` is :func:`settled_at`'s, passed to every declaration: ``False`` settles a
    value that leaves a definition unable to load, which only the panel's reader may ask for.

    A key a declaration may leave to whoever states it (:data:`DEFERRED_KEYS`) is taken by none
    that leaves it, as the checker reads it. Where no declaration states it, every one has left it
    and nobody is there to state it: the producers state it then - every declaration of a
    producing scope, both of two - and the readers go on leaving it to them, not
    asked at all. Each was read through the type it names, so that a reader naming a type that
    states none leaves it as the analysis reads it, where asked it would have answered that its
    type fixes the key. With none producing the variable no declaration is the one to state it,
    and every one is answered ``unproduced``. Decided here, over every declaration, and never by
    :func:`settled_at` alone, whose answer for one declaration the editor's actions changing one
    ask.
    """
    sites = built.declarations.get(name, ())
    deferring = True
    if (
        key in DEFERRED_KEYS
        and raw is not None
        and not any(_states(built, site, name, key, cache) for site in sites)
    ):
        producers = built.producers.get(name, ())
        if not producers:
            return Settlement((), tuple(Unsettled(site, "unproduced") for site in sites))
        sites, deferring = producers, False
    changes: list[Settled] = []
    unsettled: list[Unsettled] = []
    for site in sites:
        decided = settled_at(
            built, site, name, key, raw, cache, withholding=withholding, deferring=deferring
        )
        if isinstance(decided, Settled):
            changes.append(decided)
        elif decided is not None:
            unsettled.append(decided)
    return Settlement(tuple(changes), tuple(unsettled))


def _states(built: Index, site: Site, name: str, key: str, cache: dict[Path, Document]) -> bool:
    """Whether the declaration at ``site`` states ``key``, as the checks read it: in its file, or
    through the type it names (:func:`_resolved`). One its file no longer holds where the index
    found it, or whose type's entry has moved, is not known to state none, and counts as stating
    it, as :func:`_remove_here` counts it."""
    document = _at_site(site, name, cache)
    return document is None or _resolved(built, site, document, key, cache) is not None


@dataclass(frozen=True, slots=True)
class Reconciliation:
    """One way to settle one key of one variable: decided, and not yet spelled.

    What the two clients share. The decision is which declarations come to state what, which is
    a question about the project; how that arrives in a file is a question about text, and the
    two have no business being one function. :mod:`ddd.finding_fixes` spells this as operations
    on json pointers, this module as edits with ranges.
    """

    title: str
    key: str
    settlement: Settlement
    leads: bool = False
    """Whether this is the first of its key's pair as the ownership rule orders them: somebody
    else's answer taken, asked at a declaration that does not produce the variable - the
    producer's, for preference - and this one's own sent out, asked at one that does. Nothing
    leads where the variable has two producers or none, which leaves it no owner. The editor
    prefers its first fix only when that one leads (:func:`_on_the_declaration`); the page keeps
    no other (``owned=True``)."""

    spreads: bool = False
    """Whether this sends the declaration's own answer out to the others (:func:`_propagate`,
    :func:`_remove_elsewhere`): a settlement :func:`settle` makes of one value, which the editor
    makes again in every project it reaches (:func:`_reached`) - where the others take one
    answer into this declaration alone."""


def _protocol_action(reconciliation: Reconciliation, cache: dict[Path, Document]) -> dict[str, Any]:
    """A decision as the protocol carries it: a titled quick fix over one or more files, whose
    title says, after what it changes, that the code of the readers is not touched
    (:data:`CODE_NOT_TOUCHED`), as the page's does.

    ``_assign`` and ``_erase`` answer ``None`` for a change the decision already ruled out, so
    nothing here is expected to skip; the guard is the only-child refusal of :func:`_erase`,
    which stays a question about a file's own style rather than about the data.
    """
    changes: dict[str, list[dict[str, Any]]] = {}
    for change in reconciliation.settlement.changes:
        document = read(change.site.path, cache)
        edit = (
            _erase(document, change.site.pointer, reconciliation.key)
            if change.raw is None
            else _assign(document, change.site.pointer, reconciliation.key, change.raw)
        )
        if edit is not None:
            changes.setdefault(change.site.path.as_uri(), []).append(edit)
    return {
        "title": f"{reconciliation.title}{CODE_NOT_TOUCHED}",
        "kind": QUICK_FIX,
        "edit": {"changes": changes},
    }


class _Unread(Enum):
    """What a declared type states, where the place the index found it holds another entry now.

    A types file edited since the index was built - a type inserted above, as a buffer holds it
    before it is saved, or a file the page reads as it stands after the revision it analysed.
    What the type states for any key is then not known: neither a value, nor the silence that a
    removal beside the declaration naming it would take for agreement. It equals neither.
    """

    MOVED = "moved"


def _fixed_by(
    built: Index, typename: str, key: str, cache: dict[Path, Document]
) -> str | _Unread | None:
    """The json text a declared type states for ``key``, or ``None`` when it states none - a
    structure, which has no room for a unit, or a name no type of the project declares.

    Read where the index found the entry, and only while that entry still names the type: a types
    file edited since may hold another entry at that place, whose keys are another type's. Such a
    place is answered as unread (:class:`_Unread`) rather than as silence, the way a declaration
    that has drifted is withheld from rather than counted as agreeing (:func:`_at_site`).
    """
    site = built.types.get(typename)
    if site is None:
        return None
    document = read(site.path, cache)
    if document.value_at(f"{site.pointer}.name") != typename:
        return _Unread.MOVED
    return document.stated_at(f"{site.pointer}.{key}")


def _resolved(
    built: Index, site: Site, document: Document, key: str, cache: dict[Path, Document]
) -> str | _Unread | None:
    """The json text the declaration at ``site`` means for ``key``, or ``None`` where it means none.

    What its file states, or, for a key a declared type fixes (:data:`FIXED_BY_A_TYPE`), what the
    type it names states (:func:`_fixed_by`) - the definition resolved through its type, which is
    what ``definition-mismatch`` compares. Such a declaration states none of those keys itself,
    and read from its file alone it is silent where it means the type's answer: a writer naming
    ``Speed_t`` had no unit to give its reader, and a reader naming one looked like nobody stating
    a unit, so the only fixes left took a unit out and settled nothing.

    Where the type's entry has moved, what the declaration means is not known (:class:`_Unread`):
    there is nothing in it to take, and a statement that may be there all the same.
    """
    typename = _type_named(document, site.pointer)
    if key in FIXED_BY_A_TYPE and typename is not None:
        return _fixed_by(built, typename, key, cache)
    return document.stated_at(f"{site.pointer}.{key}")


def _already(key: str, stated: str | None, raw: str | None) -> bool:
    """Whether the declaration already says what the settlement would write.

    By what the value means rather than by its json text. The text is the file's own layout,
    and an edit writes a value in the *target* file's layout: comparing text would call a
    declaration changed for spelling a conversion over four lines where the value came from a
    file that writes it on one, and would go on asking for that change after every apply.
    Removing a key compares as it always did - ``None`` against ``None`` is nothing to remove,
    and a stated key has something to take out whatever it says.
    """
    if stated is None or raw is None:
        return stated == raw
    return same_value(key, stated) == same_value(key, raw)


def _at_site(site: Site, name: str, cache: dict[Path, Document]) -> Document | None:
    """The document a site lies in, provided the site still names the object there.

    The index is built from the files on disk and a site's pointer describes them; an open
    buffer may have a declaration inserted above, after which the same pointer names a
    different object. Reading a value from there, or inserting one, would reconcile the
    wrong declaration - so a site that has drifted is treated as absent.
    """
    document = read(site.path, cache)
    return document if document.value_at(f"{site.pointer}.name") == name else None


def _missing(
    built: Index,
    path: Path,
    document: Document,
    name: str,
    definition: str,
    cache: dict[Path, Document],
) -> list[str]:
    """Keys the other declarations state and this one does not.

    The other direction, and the one the first version could not do anything about: a
    declaration missing a ``unit`` the rest agree on cannot *give* one, so without this the
    only file offering a fix was one of the files that was already right.

    Keys this declaration already has are left out, or every shared key would be considered
    twice and offered twice. What each declaration states is read through the type it names
    (:func:`_keys_stated`): a reader stating no unit, beside a writer whose type states one, was
    offered nothing at either end, while the check filed the two disagreeing.
    """
    mine = set(_keys_stated(built, document, definition, cache))
    absent: set[str] = set()
    for site in built.declarations.get(name, ()):
        if site.path == path and site.pointer == definition:
            continue
        target = _at_site(site, name, cache)
        if target is None:
            continue
        absent.update(_keys_stated(built, target, site.pointer, cache))
    # A key this declaration may defer on is not missing from it.
    return sorted(absent - mine - DEFERRED_KEYS)


def _keys_stated(
    built: Index, document: Document, definition: str, cache: dict[Path, Document]
) -> list[str]:
    """The propagatable keys the declaration at ``definition`` states, as the checks read it: the
    ones its file states, in the order it writes them, and then the ones a declared type it names
    states for it (:func:`_fixed_by`), in the order :data:`FIXED_BY_A_TYPE` lists them.

    A type whose entry has moved states nothing anybody can read, and adds no key.
    """
    stated = interface_keys(document.value_at(definition))
    typename = _type_named(document, definition)
    if typename is not None:
        stated.extend(
            key
            for key in FIXED_BY_A_TYPE
            if key not in stated and isinstance(_fixed_by(built, typename, key, cache), str)
        )
    return stated


def _adopt(
    built: Index, here: Site, document: Document, name: str, key: str, cache: dict[Path, Document]
) -> Reconciliation | None:
    """Take a value the others state and this declaration does not.

    Only when they agree with each other about it - by what the value means, the rule
    ``definition-mismatch`` compares by, so two declarations spelling one conversion
    differently are one answer rather than two. Two different answers is a question about which
    one is right, and picking one silently is exactly the kind of help nobody asked for.

    Written through :func:`_assign` rather than straight into the text, so that this direction
    is refused for a key the target's own kind does not have on the same terms as every other.

    What the others state is what they resolve to (:func:`_resolved`): a reader naming a declared
    type states what the type fixes, so a reader stating rpm beside one naming a type that states
    krpm is two answers, where read from their files alone they looked like one - and taking it
    left the second meaning krpm under a title saying the others state rpm.
    """
    if key in DEFERRED_KEYS or document.stated_at(f"{here.pointer}.{key}") is not None:
        return None
    others = [site for site in built.declarations.get(name, ()) if site != here]
    targets: list[Document] = []
    for site in others:
        target = _at_site(site, name, cache)
        if target is None:
            # The title claims the other declarations state this value - a claim only
            # available having actually read every one of them. A declaration drifted out of
            # reach is not the same as one that agrees, so a single reading among several
            # readable others is not the unanimity the title would assert; withhold instead.
            return None
        targets.append(target)
    spelled: list[str] = []
    for site, target in zip(others, targets, strict=True):
        raw = _resolved(built, site, target, key, cache)
        if raw is _Unread.MOVED:
            # What a type whose entry has moved states is not known, and so neither is the
            # agreement the title would claim: withheld, as for a declaration drifted above.
            return None
        if raw is not None:
            spelled.append(raw)
    # Counted by what each value means rather than by its json text: two files writing one
    # conversion differently state one value, which is why the checker files nothing between
    # them, and counting their spellings would withhold this action from declarations it calls
    # settled. The text carried is the first spelling of the one value - they say the same
    # thing, and it travels verbatim as every value here does.
    stated: dict[str, str] = {}
    for raw in spelled:
        stated.setdefault(same_value(key, raw), raw)
    if len(stated) != 1:
        return None
    decided = settled_at(built, here, name, key, next(iter(stated.values())), cache)
    if not isinstance(decided, Settled):
        return None
    return Reconciliation(
        f"Take the {key} the other declarations of '{name}' state",
        key,
        Settlement((decided,), ()),
    )


def _from_producer(
    built: Index, here: Site, document: Document, name: str, key: str, cache: dict[Path, Document]
) -> Reconciliation | None:
    """Take the value the producing component states, into the declaration asked at.

    The direction that reads naturally from a consumer. A component that reads a variable is
    describing what it expects to find, and the component that writes it is the one that
    decides - so "use what the producer says" is a fix, where "make the producer say what I
    say" is a consumer redefining data it does not own.

    What the producer says is what it resolves to (:func:`_resolved`): a producer naming a
    declared type says what the type states for a key the type fixes, though its file says none.
    """
    producers = [site for site in built.producers.get(name, ()) if site != here]
    if len(producers) != 1:
        # No producer, or several - which is its own finding, and not one to guess through.
        return None
    producer = producers[0]
    target = _at_site(producer, name, cache)
    raw = None if target is None else _resolved(built, producer, target, key, cache)
    if not isinstance(raw, str):
        # Nothing stated, or a type whose entry has moved: no value to take either way.
        return None
    decided = settled_at(built, here, name, key, raw, cache)
    if not isinstance(decided, Settled):
        return None
    return Reconciliation(
        f"Use the {key} declared in {_owner(producer.path)}", key, Settlement((decided,), ())
    )


def _owner(path: Path) -> str:
    """The file a producer is declared in, as an offer names it: a description by its name less
    the suffix in whatever case (:func:`~ddd.loading.description_stem`), and a file not named as
    one - which the loader reads all the same, under its ``file-extension`` finding - by its stem
    less a ``.ddd``, so ``A.json`` as ``A``."""
    if named_as_a_description(path.name):
        return description_stem(path.name)
    return path.stem.removesuffix(".ddd")


def _remove_here(
    built: Index,
    here: Site,
    document: Document,
    name: str,
    key: str,
    cache: dict[Path, Document],
    *,
    across: bool = False,
) -> Reconciliation | None:
    """Take a key out, when this declaration is the only one that states it.

    The other half of adopting somebody else's answer: a key nobody else mentions is
    reconciled by removing it just as much as by spreading it, and which of the two an author
    wants is not something to decide for them. Only offered when no other declaration has one,
    because otherwise removing it settles nothing.

    ``across`` says the caller will widen this to every declaration of the variable, which is
    what :func:`reconciliations` does for a finding's one press. That changes the question: the
    other declarations stating the key are ones this removal now reaches too, so the
    disagreement it settles is between all of them and the owner's silence, and only the *owner*
    stating the key is a reason to withhold - taking the owner's value is that key's fix then,
    and this title would be untrue besides. Without it the button vanished from every consumer's
    row of a variable with two readers, exactly where the widening exists to reach them both.

    Another declaration states the key when it resolves to one (:func:`_resolved`): one naming a
    declared type states what the type fixes, whatever its file holds, and goes on stating it
    once this one is silent - so neither a reader agreeing with its writer's type nor a writer
    whose reader's type states another value is offered a removal under a title that is untrue.
    One naming a type whose entry has moved is not known not to state it, and counts as stating it,
    for the reason a declaration that has drifted withholds the offer.
    """
    if key in DEFERRED_KEYS or document.stated_at(f"{here.pointer}.{key}") is None:
        return None
    others = [site for site in built.declarations.get(name, ()) if site != here]
    # Nobody to disagree with is not the same as everybody agreeing: a variable one component
    # declares on its own has nothing to reconcile, and offering to strip its unit would be a
    # suggestion to lose information for no reason at all.
    if not others:
        return None
    targets: list[Document] = []
    for site in others:
        target = _at_site(site, name, cache)
        if target is None:
            # The title below claims no other declaration has this key - a claim only
            # available having actually read every one of them. A declaration drifted out of
            # reach is not the same as one that agrees, so it must not be counted out of the
            # "other declarations" the title speaks for; withhold the offer instead.
            return None
        targets.append(target)
    # Unread (:class:`_Unread`) is not ``None``: a type whose entry has moved counts as stating.
    stating = {
        site
        for site, target in zip(others, targets, strict=True)
        if _resolved(built, site, target, key, cache) is not None
    }
    producers = [site for site in built.producers.get(name, ()) if site != here]
    if across:
        # Widened, only the owner's own value stands in the way; see the docstring.
        stating &= set(producers)
    if stating:
        return None
    decided = settled_at(built, here, name, key, None, cache)
    if not isinstance(decided, Settled):
        return None
    where = (
        f"which {_owner(producers[0].path)} does not declare"
        if len(producers) == 1
        else f"which no other declaration of '{name}' has"
    )
    return Reconciliation(f"Remove this {key}, {where}", key, Settlement((decided,), ()))


def _remove_elsewhere(
    built: Index, here: Site, document: Document, name: str, key: str, cache: dict[Path, Document]
) -> Reconciliation | None:
    """Take the key out of the other declarations, when this one does not state it.

    The mirror of spreading a value, and the direction that was missing: a declaration with no
    ``unit`` could take one from the others but never say "none of you should have one
    either". Both are ways of agreeing, and which one is meant is the author's to choose.

    Which declarations it reaches is :func:`settle`'s to say, as it is for :func:`_propagate`,
    and it carries what cannot lose the key as well: an editor offers the reachable part, and a
    page that refuses a partial settlement needs to be told there is one. This declaration is
    among the ones asked and answers nothing, since silence is what it already states - except
    where a type it names states the key for it, which is a declaration that cannot lose it
    either and is exactly how a removal that settles nothing used to be offered.

    So the editor offers none while a declaration naming a type that states the key is among
    those the settlement cannot change, this one or another, in any project the removal reaches
    (:func:`_spread`): that declaration goes on stating the key whatever the rest lose.
    """
    if key in DEFERRED_KEYS or document.stated_at(f"{here.pointer}.{key}") is not None:
        return None
    settlement = settle(built, name, key, None, cache)
    if not settlement.changes:
        return None
    return Reconciliation(
        _sent_out(key, name, None, len(settlement.changes)), key, settlement, spreads=True
    )


def _erase(document: Document, definition: str, key: str) -> dict[str, Any] | None:
    """Cut a member out of an object, taking exactly one comma with it.

    Which comma is the whole difficulty, and it depends on where the member sits. A member
    with one after it is removed up to the start of that one, which takes its own comma and
    leaves the next where this began. The last member is removed from the *end of the one
    before it*, which takes the comma that used to join them and leaves no trailing one. The
    cutting itself is :func:`ddd.editing.removal`'s, which the GUI's edits share; the refusal
    of an only child stays here, a decision about what a quick fix offers.

    An only child is refused: what to leave between the braces is a judgement about the file's
    style rather than about the data. It cannot arise for these keys anyway - every definition
    has a ``name`` beside them.
    """
    members = document.value_at(definition)
    if not isinstance(members, dict) or key not in members or len(members) == 1:
        return None
    return _protocol_edit(document, removal(document, f"{definition}.{key}"))


def _propagate(
    built: Index, here: Site, document: Document, name: str, key: str, cache: dict[Path, Document]
) -> Reconciliation | None:
    """One action, or nothing when every other declaration already says the same.

    Which declarations it reaches is :func:`settle`'s to say, as it is for ``ddd gui``. One that
    cannot take the value is left out of the action rather than refusing it: the others can
    still be reconciled from here, and an editor offers what it can - but for one whose buffer
    has moved, which withholds the action in the editor (:func:`_spread`).

    What this declaration sends out is what it resolves to (:func:`_resolved`): a writer naming
    a declared type sends the unit the type states, though its file states none, where it was
    offered nothing to send while the check filed its reader's other unit.
    """
    raw = _resolved(built, here, document, key, cache)
    if not isinstance(raw, str):
        # Nothing stated, or a type whose entry has moved: no value to send out either way.
        return None
    settlement = settle(built, name, key, raw, cache)
    if not settlement.changes:
        return None
    return Reconciliation(
        _sent_out(key, name, raw, len(settlement.changes)), key, settlement, spreads=True
    )


def _assign(document: Document, definition: str, key: str, raw: str) -> dict[str, Any] | None:
    """The edit that makes one declaration say ``key: raw``, or nothing if it already does.

    Refused for a key the target's own kind does not have. Two declarations of one object
    disagreeing about ``kind`` is a finding of its own, and while it stands, writing a curve's
    ``axis`` into the measurement somebody else declared would only add a file that no longer
    loads to a project that already has something to fix.

    Refused as well for a key a named type fixes - what it means and the storage under it alike,
    :data:`ddd.models.objects.FIXED_BY_A_TYPE` - for the same reason: the declaration already
    gets this key from its ``typename``, and stating it again beside that is an error the loader
    reports, not an override. The same question :func:`settled_at` asks first, through
    :func:`_type_named` rather than a second spelling of it, so the two cannot come to two
    answers.
    """
    if key not in _keys_of(document, definition)[0]:
        return None
    if key in FIXED_BY_A_TYPE and _type_named(document, definition) is not None:
        # The type it names fixes this key; stated beside it, the loader refuses the file.
        # ``_type_named`` reads an explicit ``null`` as naming none, so a plain declaration
        # that happens to state ``"typename": null`` beside its ``datatype`` is not caught here.
        return None
    existing = document.raw_at(f"{definition}.{key}")
    if existing is not None:
        # The same question :func:`settle` asks of every declaration it reaches, asked through
        # the same function: a value already meaning what would be written is nothing to write,
        # and the two must not drift into two readings of "already says it".
        if _already(key, existing, raw):
            return None
        return {
            "range": document.value_range_of(f"{definition}.{key}"),
            "newText": document.spelled(raw),
        }
    return _insert(document, definition, key, raw)


def _insert(document: Document, definition: str, key: str, raw: str) -> dict[str, Any] | None:
    """Add a key an object does not have, next to the one written last.

    After the last member rather than at the front, because that is where a person adding a key
    by hand puts it, and because the first member of a definition is its ``name`` - which is
    what somebody reading the file scans for. Where the key goes and how it is separated is
    :func:`ddd.editing.member_addition`'s; the value travels verbatim, as the author of the
    other declaration wrote it.
    """
    members = document.value_at(definition)
    if not isinstance(members, dict) or not members:
        return None
    return _protocol_edit(document, member_addition(document, definition, key, raw, verbatim=True))


def _protocol_edit(document: Document, edit: TextEdit) -> dict[str, Any]:
    """An edit the engine computed as offsets, as the protocol carries it: a range and a text."""
    return {
        "range": {"start": document.position(edit.start), "end": document.position(edit.end)},
        "newText": document.spelled(edit.text),
    }
