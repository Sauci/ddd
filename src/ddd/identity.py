"""Making an identity, and writing one into a description file without reformatting it.

The insertion is textual rather than a json round trip on purpose. Rewriting the whole
document to add one key would produce a diff in which every line moved, and a diff nobody can
read is exactly what makes a tool that edits hand-authored sources dangerous. What justifies
this command is that the project is in git - the tool proposes, the diff is reviewed, a
checkout undoes it - and that justification only holds while the diff is one line per object.

The writing is the edit engine's (:mod:`ddd.editing`), the one every description ``ddd gui``
changes is written by: :func:`assign` hands it one operation for each declaration that wants an
id (:func:`stamp`), and gets a file that keeps its mode, written through a link to the file the
link names, staged under a name of its own and looked at once more right before it is renamed
into place - and one the loader refuses, a key spelled twice or ``NaN``, left as it is. The
engine writes the key right after the declaration's ``name``.

The text positions come from :mod:`ddd.lsp.ranges`, which is a json-pointer-to-text utility
that happens to live under the language server; the command reuses it rather than growing a
second scanner that would drift from it.

That import is deferred into :func:`assign` rather than made at the top, for two reasons that
point the same way. Importing ``ddd.lsp.ranges`` runs the package's ``__init__``, which brings
up the whole language server - a cost ``ddd id`` has no use for and a dependency a command
line tool should not have on an editor service. And the server's own quick fix reads
:func:`unstamped` and :func:`stamp` from here, so a module level import would close a cycle.
Only :func:`assign` touches the filesystem; everything above it works on a document it is handed.
"""

from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from ddd.editing import (
    STALE,
    UNREADABLE,
    UNWRITABLE,
    EditError,
    FileChange,
    Operation,
    apply_changes,
)
from ddd.loading import fingerprint, parse_json_text, resolve_path
from ddd.models.common import OBJECT_ID_ALPHABET, OBJECT_ID_LENGTH
from ddd.models.component import Scope

if TYPE_CHECKING:
    from ddd.lsp.ranges import Document

_PRODUCING = (Scope.OUTPUT.value, Scope.LOCAL.value)
"""Spelled as the raw strings a description carries, not as ``Scope`` itself.

This module reads a file's json directly, before the loader has had a chance to say
whether it is well formed - so a declaration's ``scope`` is whatever the author typed, not
yet a validated :class:`Scope`. Comparing against the enum's own values keeps this from
drifting from what ``Scope`` calls a producer, without asking pydantic to construct one
from a string that has not been checked, which would turn an unrelated malformed value into
an exception this module has no business raising.
"""


class Skipped(NamedTuple):
    """What :func:`assign` returns for a file it did not stamp, instead of a count, which is not
    zero: a file with nothing to stamp is zero, and is left exactly as it was.

    ``code`` is the edit engine's word for the kind of refusal (:mod:`ddd.editing`), or
    :data:`MISSING`, and ``detail`` what the system or the loader said of it, for the caller
    to word as it will:

    - :data:`MISSING`, a file that does not exist, or a link to none, which ``ddd check``
      reports as ``file-not-found``: not a file that does not read as json;
    - :data:`~ddd.editing.UNREADABLE`, a file DDD does not read as json - one that is not json at
      all, and one the loader refuses although python's parser reads it, a key spelled twice in
      one object or ``NaN``, which ``ddd check`` reports as ``json-syntax``. ``ranges.read``
      answers an unreadable or half-written file with an empty document rather than an exception,
      so "nothing to do" and "could not read it" would arrive looking identical; the command
      exits non-zero on the second and says nothing about the first.
    - :data:`~ddd.editing.STALE`, a file saved while the command was at it, which the engine
      refuses rather than write over;
    - :data:`~ddd.editing.UNWRITABLE`, a file it read, had ids for, and the engine would not
      write back, or could not: a read-only file in a checkout, or one an editor is holding, a
      full disk. The command is given a list of files and stamps what it can, so a write that
      fails is reported like a read that failed and the files after it are still stamped.
    """

    code: str
    detail: str


MISSING = "missing"
"""What :func:`assign` answers for a file that does not exist: no word of the edit engine's,
which is never handed the file."""

NOWHERE_TO_POINT = "no position in it can be located"
"""What :func:`assign` says of a document the loader reads but the scanner locates nothing in:
one nested more deeply than a position can be pointed at, and a bare ``null``."""


def new_id() -> str:
    """A fresh identity: twelve characters of the unambiguous lowercase base32 alphabet."""
    return "".join(secrets.choice(OBJECT_ID_ALPHABET) for _ in range(OBJECT_ID_LENGTH))


def unstamped(document: Document) -> list[tuple[str, bool]]:
    """Every producing declaration without an id: its ``...definition`` pointer, and whether
    it states the key as ``null`` - which the dump writes for an unstamped object, and which
    ``missing-id`` reports exactly as it reports the key's absence.

    A component file is the only kind that declares data objects, so a file of any other kind
    yields nothing and is left untouched rather than reported: ``ddd id`` is pointed at a
    directory of description files as readily as at one component.
    """
    parsed = document.data
    if not isinstance(parsed, dict):
        return []
    component = parsed.get("component")
    if not isinstance(component, dict):
        return []
    interface = component.get("interface")
    if not isinstance(interface, list):
        return []
    wanted = []
    for index, entry in enumerate(interface):
        if not isinstance(entry, dict) or entry.get("scope") not in _PRODUCING:
            continue
        definition = entry.get("definition")
        if not isinstance(definition, dict) or "name" not in definition:
            continue
        if "id" in definition and definition["id"] is not None:
            continue
        wanted.append((f"component.interface[{index}].definition", "id" in definition))
    return wanted


def stamp(definition: str) -> Operation:
    """The operation giving the declaration at the pointer ``definition`` a fresh identity.

    What the command, the page's fix for ``missing-id`` and the editor's each hand the edit
    engine, which writes the ``id`` right after the declaration's ``name`` - or, where the
    declaration states one as ``null``, in place of that ``null`` - in the layout of the file
    around it (:func:`ddd.editing.member_addition`). Spelled once, here, so that the three cannot
    ask for one edit in two ways; a fresh id per call, so a caller applies the answer it was
    given rather than asking again.
    """
    return Operation("set", f"{definition}.id", json.dumps(new_id()))


def assign(path: Path) -> int | Skipped:
    """Write an id into every producing declaration of ``path`` that lacks one.

    Returns how many were written, or :class:`Skipped` saying why the file was not stamped. A
    file that reads but declares no data objects is left exactly as it was and reports zero: the
    loader is what has something to say about a description, and this command must not rewrite
    one it could not read.

    The file is the one ``path`` names, followed through a symbolic link: the engine stages the
    new bytes beside the file it writes and renames them onto it, which on the link's own name
    replaces the link with a copy and leaves the file the link names as it was - a description
    shared between projects, forked in silence. Resolved as the loader and ``ddd gui`` resolve
    a path (:func:`ddd.loading.resolve_path`).
    """
    from ddd.lsp.ranges import Document

    path = resolve_path(path)
    # The bytes as they are: their fingerprint is what the engine checks the edit against, and
    # a byte order mark is the engine's to keep. Read as the loader reads a description, not as
    # python's parser does - which takes a key spelled twice and ``NaN`` - because what the
    # loader refuses this command must not rewrite, and the engine would refuse to edit it.
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8-sig")
        parse_json_text(text)
    except FileNotFoundError as error:
        return Skipped(MISSING, error.strerror or str(error))
    except OSError as error:
        return Skipped(UNREADABLE, error.strerror or str(error))
    except ValueError as error:  # a decoding error is one
        return Skipped(UNREADABLE, str(error))
    document = Document(text)
    if document.data is None:
        return Skipped(UNREADABLE, NOWHERE_TO_POINT)
    wanted = unstamped(document)
    if not wanted:
        return 0
    try:
        apply_changes(
            [FileChange(path, fingerprint(raw), tuple(stamp(found) for found, _ in wanted))]
        )
    except EditError as error:
        # The command is handed a list of files and stamps what it can: a file it may not
        # write - read-only in the checkout, held open by an editor, saved while it worked - is
        # one file to report, not a reason to leave the rest of the list untouched and print
        # no total.
        return Skipped(STALE if error.code == STALE else UNWRITABLE, str(error))
    return len(wanted)
