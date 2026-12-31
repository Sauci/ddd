"""What a dictionary does not say of the description it was made of, for a comparison to know.

A supplier hands over one component file, or a project listing it and some of the files it
shares. What such a run cannot resolve it leaves out of the dictionary: an array whose size is a
constant of a file nobody gave has no size, whatever the component says of it. The dictionary
holds no word of that, so two of them compare in silence where the variable is in neither, and two
versions of it whose datatypes differ read as one.

:func:`unshown` says it, of a workspace and of the dictionary the analysis made of it, so that
:func:`ddd.compare.compare` can tell what it was not shown from what did not change. It is apart
from the analysis because it is no finding there: what a description read alone lacks is no fault
of it (:data:`~ddd.diagnostics.STANDALONE_POLICY`).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from ddd.models import COUNTED_KINDS, DataObject, ObjectKind, Scope
from ddd.models.objects import spelled_dimensions
from ddd.models.types import StructType

if TYPE_CHECKING:
    from ddd.ir import DataDictionary
    from ddd.loading import Workspace
    from ddd.models import Declaration


@dataclass(frozen=True, slots=True)
class LeftOut:
    """A variable the description declares and its dictionary does not hold.

    What its declaration states all the same, which is what pairs a variable with the other
    delivery's and what says that it is gone, new or renamed: every field but the last is what a
    :class:`~ddd.ir.ResolvedObject` of the variable would hold.
    """

    name: str
    id: str | None
    kind: ObjectKind
    owner: str | None
    consumers: tuple[str, ...]
    local: bool

    needs: tuple[tuple[str, str], ...]
    """What it cannot be resolved without and no file given declares, each as what it is and its
    name: a ``constant``, a ``type``, an ``axis`` or a ``measurement``. Empty where no file is
    missing and those given are at fault - a size that is no whole number, an axis naming a
    curve - which the analysis reports."""


@dataclass(frozen=True, slots=True)
class Unshown:
    """What the dictionary of one side of a comparison does not say of its description."""

    left_out: tuple[LeftOut, ...] = ()
    """The variables it declares and its dictionary does not hold, in the order they are
    declared."""

    point_counts: frozenset[str] = frozenset()
    """The names of the curves, maps and axes of its dictionary of which no file given says where
    they store their number of points. The dictionary has each as storing none, which is what a
    project that says nothing means, and a project the run was not shown may say otherwise. None,
    where the project was read whole."""

    exports: frozenset[str] = frozenset()
    """The names of the variables of which it is not known whether the a2l of their project
    carries them. Any component may ask for one with an ``export`` of ``true``, and one that does
    is enough, so a variable is here unless a file given asks for it, whatever the dictionary has,
    which is the answer of the files given alone. None, where the project was read whole."""


NOTHING: Final = Unshown()
"""What is known to be missing from an archived dictionary, which carries no mark of how the
description it was made of was read, or of what was left out of it."""


def unshown(workspace: Workspace, dictionary: DataDictionary, *, alone: bool) -> Unshown:
    """What ``dictionary``, which the analysis made of ``workspace``, does not say of it:
    ``alone`` where it is a description read without the rest of its project."""
    declared = _Declared(workspace)
    left_out = tuple(declared.left_out(dictionary))
    if not alone:
        return Unshown(left_out)
    return Unshown(left_out, _uncounted(workspace, dictionary), declared.unasked())


def _uncounted(workspace: Workspace, dictionary: DataDictionary) -> frozenset[str]:
    """The tables of which no file given says where they store their number of points: neither the
    root project, which says it for every table, nor the component producing the table, which says
    it for its own. What a reader states is of the tables it produces itself."""
    if workspace.projects and workspace.projects[0].project.point_counts is not None:
        return frozenset()
    stating = {
        loaded.name for loaded in workspace.components if loaded.component.point_counts is not None
    }
    return frozenset(
        entry.name
        for entry in dictionary.objects
        if entry.kind in COUNTED_KINDS and entry.owner not in stating
    )


class _Declared:
    """What the files given declare, by name."""

    def __init__(self, workspace: Workspace) -> None:
        self._types = {entry.name: entry for entry in workspace.types}
        self._constants = {entry.name for entry in workspace.constants}
        self._variables: dict[str, list[tuple[str, Declaration]]] = {}
        for loaded in workspace.components:
            stated: set[str] = set()
            for declaration in loaded.component.interface:
                name = declaration.definition.name
                if name not in stated:  # a second declaration of a name in one file is no word
                    stated.add(name)
                    self._variables.setdefault(name, []).append((loaded.name, declaration))

    def left_out(self, dictionary: DataDictionary) -> Iterator[LeftOut]:
        """Each variable ``dictionary`` does not hold, with what no file given declares of what
        it needs."""
        held = {entry.name for entry in dictionary.objects}
        held |= {entry.name for entry in dictionary.instances}
        for name, declarations in self._variables.items():
            if name in held:
                continue
            deciding = self._deciding(name)
            component, declaration = deciding[0]
            produced = declaration.scope.is_producer
            yield LeftOut(
                name=name,
                id=declaration.definition.id,
                kind=declaration.definition.kind,
                owner=component if produced else None,
                consumers=tuple(
                    sorted(reader for reader, one in declarations if one.scope is Scope.INPUT)
                ),
                local=declaration.scope is Scope.LOCAL,
                needs=self._lacking([declared.definition for _, declared in deciding], held),
            )

    def unasked(self) -> frozenset[str]:
        """The variables that no declaration of theirs asks for in the a2l."""
        return frozenset(
            name
            for name, declarations in self._variables.items()
            if not any(one.definition.a2l.export for _, one in declarations)
        )

    def _deciding(self, name: str) -> list[tuple[str, Declaration]]:
        """The declarations of ``name`` that decide whether a dictionary holds it: its owner's,
        which the analysis picks among the producers as this does, and every reader's where nobody
        produces it, one that resolves being enough."""
        declarations = self._variables[name]
        producers = [one for one in declarations if one[1].scope.is_producer]
        if not producers:
            return declarations
        return [min(producers, key=lambda one: (one[1].scope is not Scope.LOCAL, one[0]))]

    def _lacking(
        self, definitions: Iterable[DataObject], held: set[str]
    ) -> tuple[tuple[str, str], ...]:
        """What ``definitions`` name that no file given declares, and what they name leads to: a
        type to the types of its members, an axis to the measurement that indexes it. The nearest
        first, each once.

        Walked with a list that grows as it is read rather than by recursion: a chain of types is
        as long as somebody wrote it, and one that closes on itself has no end.
        """
        lacking: list[tuple[str, str]] = []
        met: set[tuple[str, str]] = set()
        pending: list[DataObject | StructType] = [*definitions]
        for one in pending:
            for noun, name in _named_by(one):
                if (noun, name) in met:
                    continue
                met.add((noun, name))
                if noun == "constant":
                    declared = name in self._constants
                elif noun == "type":
                    entry = self._types.get(name)
                    declared = entry is not None
                    if entry is not None and entry.structure is not None:
                        pending.append(entry.structure)
                else:
                    declared = name in self._variables
                    if declared and name not in held:
                        pending += [target.definition for _, target in self._deciding(name)]
                if not declared:
                    lacking.append((noun, name))
        return tuple(lacking)


def _named_by(one: DataObject | StructType) -> Iterator[tuple[str, str]]:
    """The names a declaration or a structure cannot be resolved without, each with what it is a
    name of: a constant, a type, an axis or a measurement."""
    if isinstance(one, StructType):
        for member in one.members:
            for dimension in member.dimensions:
                if isinstance(dimension, str):
                    yield "constant", dimension
            if member.typename is not None:
                yield "type", member.typename
        return
    for constant, _ in spelled_dimensions(one):
        yield "constant", constant
    if one.declared_type is not None:
        yield "type", one.declared_type
    for key, target in one.references.items():
        yield ("measurement" if key == "input" else "axis"), target
