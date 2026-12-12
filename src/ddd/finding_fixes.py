"""The fixes a finding of ``ddd gui`` carries.

Two checks have any (:func:`fixes_for`); every other check names what is wrong, and the panel
that owns the key is where a reader settles it. Each fix is planned as operations on json
pointers, the form ``POST /api/edit`` applies, and the page previews it before anything is
written (``GET /api/fix``).

``missing-id``'s, an identity for a producing declaration that states none, is the one fix a
finding has nowhere else to offer. ``ddd id`` hands the edit engine the same operation
(:func:`ddd.identity.stamp`), and the language server offers the same fix as a text edit with a
range, computed by :mod:`ddd.identity` from the same walk this reads: which declarations want an
id, and what is written for each, is decided in one place, and only how the edit is spelled
differs between the clients.

``definition-mismatch``'s are reconciliations, in the one direction the producing component
decides - a reader brought to its producer's value, or the producer's value given to its
readers - and none where that direction does not exist, nor one that would not reach every
declaration or would change none (:func:`_reconciled`): the variable's panel settles a key the
other way, or to any value.

A list of fixes rather than one, since a ``definition-mismatch`` carries one for each key its
declaration disagrees on. A fix carries whatever files its decision names.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final

from ddd.editing import Operation
from ddd.identity import stamp, unstamped
from ddd.lsp.edits import reconciliations
from ddd.lsp.navigation import Index
from ddd.pointers import WITHIN_DEFINITION
from ddd.ranges import Document, read
from ddd.variables import operations_for

MISSING_ID: Final = "missing-id"
"""The one check whose fix the page has nowhere else to offer."""

MISMATCH: Final = "definition-mismatch"
"""Two components describing one variable differently: the finding this tool exists to file,
whose fixes are reconciliations (:func:`_reconciled`)."""


@dataclass(frozen=True, slots=True)
class FileEdit:
    """What one fix writes in one file."""

    path: Path
    operations: tuple[Operation, ...]


@dataclass(frozen=True, slots=True)
class Fix:
    """One fix a finding carries."""

    title: str
    """What the button says, naming the thing it changes."""

    changes: tuple[FileEdit, ...]
    """One per file, in the order the settlement names them. An identity has exactly one; a
    reconciliation has as many as the variable has declarations that must move."""


def fixes_for(
    check: str, path: Path, pointer: str, cache: dict[Path, Document], built: Index
) -> tuple[Fix, ...]:
    """The fixes the finding filed at ``pointer`` of ``path`` carries, in the order to offer
    them.

    Empty for every check but two, and empty for those wherever the declaration they name has
    moved on since the analysis: a file is read here as it stands now, and a fix planned against
    something that is no longer there would be refused by the engine anyway - with a sentence
    about fingerprints rather than about the declaration.
    """
    if check == MISSING_ID:
        return _an_identity(path, pointer, cache)
    if check == MISMATCH:
        return _reconciled(built, path, pointer, cache)
    return ()


def _an_identity(path: Path, pointer: str, cache: dict[Path, Document]) -> tuple[Fix, ...]:
    document = read(path, cache)
    within = WITHIN_DEFINITION.match(pointer)
    if within is None:
        return ()
    definition = within.group()
    if definition not in {found for found, _ in unstamped(document)}:
        return ()
    name = document.value_at(f"{definition}.name")
    if not isinstance(name, str):
        return ()
    # A fresh id per call: the page applies the preview it was given, never one asked for twice.
    return (Fix(f"Give '{name}' an id", (FileEdit(path, (stamp(definition),)),)),)


CODE_NOT_TOUCHED = " (the code of the readers is not touched)"
"""What every reconcile fix says after what it changes: ``ddd check`` goes green once the
descriptions agree, and the code that reads the variable keeps the scale it was written with."""


def _reconciled(
    built: Index, path: Path, pointer: str, cache: dict[Path, Document]
) -> tuple[Fix, ...]:
    """One fix per key the declaration disagrees on: the direction the owning component decides.

    Asks ``reconciliations`` for ``owned=True``, which already keeps only the direction the
    ownership rule wants for this declaration - a consumer takes the producer's value, the
    producer sends its own out - or nothing when that direction does not exist, rather than
    falling through to the other one: a button whose direction the reader has to work out is not
    the one press this exists to be. The other way is a click away, in the variable's own panel,
    which settles any value the reader chooses.

    A settlement that cannot reach every declaration is dropped rather than offered. The page
    refuses a partial settlement, so the button would do nothing but explain itself, and a fix
    that does nothing teaches a reader to stop reading the fixes.

    Nor is one that reaches no declaration at all, for the same reason and with nothing left even
    to explain: the panel would draw the button, print "Nothing to change" under it and offer no
    apply control. That is the window this function reads files for - a widened settlement is
    computed over the declarations the index recorded, and a file that has drifted since is not
    among them, so the change the decision was built from is no longer one anybody makes.
    """
    document = read(path, cache)
    fixes: list[Fix] = []
    for decision in reconciliations(built, path, document, pointer, cache, owned=True):
        if decision.settlement.unsettled or not decision.settlement.changes:
            continue
        changes = tuple(
            FileEdit(edit_path, operations)
            for edit_path, operations in operations_for(decision.settlement, decision.key)
        )
        fixes.append(Fix(f"{decision.title}{CODE_NOT_TOUCHED}", changes))
    return tuple(fixes)
