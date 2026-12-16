"""How a path is turned into the one spelling every module compares and keys by, and how files are
named in a sentence.

A leaf, so that a module low in the import graph - the one that files a finding, the one that
reads a file - can ask for it without the loader, which sits above them.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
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


def told_apart(files: Iterable[Path]) -> list[str]:
    """Each file as a sentence names it, in order: by its name alone, as a refusal always named a
    file, unless another of ``files`` has that name too - then by its path from the first directory
    up that the two do not share, and in full where nothing short of the root tells them apart.

    Named by their names alone, a units file in each of two images' folders was
    ``units.ddd.json`` twice, and a reader sent to fix it opened whichever one came first.

    Walked over the segments of each path's posix spelling, so that its anchor - nothing before
    the first slash for a root, a drive, a share's double slash - is one segment like any other,
    and all of them together spell the path in full.
    """
    listed = [(file, file.as_posix().split("/")) for file in files]
    # Counted rather than compared pair by pair: a project of thousands of files, named all at
    # once for a filter over its findings, took seconds to compare each with every other.
    ending: Counter[tuple[str, ...]] = Counter()
    for _, segments in listed:
        for depth in range(1, len(segments) + 1):
            ending[tuple(segments[-depth:])] += 1
    listing = Counter(file for file, _ in listed)
    named = []
    for file, segments in listed:
        # The last segment is the name, so a file of another name stops the walk at once. Those
        # equal to the file are the file itself, set aside.
        depth = 1
        while depth < len(segments) and ending[tuple(segments[-depth:])] > listing[file]:
            depth += 1
        named.append("/".join(segments[-depth:]))
    return named
