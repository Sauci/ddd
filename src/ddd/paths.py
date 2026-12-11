"""How a path is turned into the one spelling every module compares and keys by.

A leaf, so that a module low in the import graph - the one that files a finding, the one that
reads a file - can ask for it without the loader, which sits above them.
"""

from __future__ import annotations

from pathlib import Path


def resolve_path(path: Path) -> Path:
    """Absolute, symlink free path; works for files that do not exist yet.

    A path the operating system refuses to even look at - one with a NUL byte in it, say -
    is handed back unresolved rather than raising. Where that refusal surfaces is otherwise
    a property of the platform: linux rejects such a path in ``resolve()`` while Windows
    carries it as far as the read. Degrading here puts every one of them through the same
    handler of the loader's reader of text (``ddd.loading``), so the run ends with one located
    finding on both. So is a path ``resolve()`` cannot resolve for any other reason it raises:
    on Windows an error its walk does not list, and on python 3.12 a loop of links,
    ``RuntimeError``, or a chain of about a thousand, ``RecursionError``, both of which 3.13's
    walks past. On 3.12 an include through such a loop ended ``ddd check`` in a traceback, and
    a request of ``ddd gui`` naming a path through one was answered ``500``; every route of it
    resolves a path a request names through here, but compare's baseline, which
    ``ddd.gui.compare`` resolves under a guard of its own as wide, and a page's path, which is
    never resolved.

    A leading ``~`` is left where it stands: expansion is the shell's, and a root named
    ``~x.ddd.json`` was being looked for in user ``x``'s home directory, a path its author
    never wrote.
    """
    try:
        return Path(path).resolve()
    except (OSError, ValueError, RuntimeError, RecursionError):
        # One clause, so that every python's NUL test enters it; RecursionError is a
        # RuntimeError already, and named for the chain of links 3.12 raises it on.
        return Path(path)
