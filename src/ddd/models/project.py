"""Contract for the project description file."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ddd.models.common import (
    EXTENSION_KEYS_SCHEMA,
    FileRoot,
    Identifier,
    PluginName,
    hash_excluding_mappings,
)
from ddd.models.objects import PointCounts


class Project(BaseModel):
    """A project is a named list of components and/or sub-projects."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    name: Identifier
    """Name of the project; also the a2l project and module name."""

    description: str = ""
    """Free text describing the project."""

    includes: tuple[str, ...] = ()
    """Paths to component, types, units, sections, constants, rasters or sub-project files,
    relative to this file.

    Shell style wildcards (``*``, ``?``, ``[...]``, ``**``) are expanded; the kind of every
    included file is detected from its top level key. An entry that names an existing file is
    that file whatever characters it holds, so a path under a directory somebody called
    ``proj [v2]`` is a path and not a character class; only an entry naming no file is
    expanded as a pattern.
    """

    plugins: tuple[Annotated[str, StringConstraints(min_length=1)], ...] = ()
    """Plugins that extend DDD for this project, in the order their hooks run.

    Each entry is a ``.py`` path relative to this file - a plugin the project keeps in its
    own repository - or a dotted module name imported from the environment - one installed as
    a distribution. A plugin acts on a project because the project names it, never because
    it happens to be installed. A sub-project may name plugins too; the set in play is the
    union, because the blocks a plugin interprets may sit in any component.
    """

    extensions: dict[PluginName, dict[str, Any]] = Field(
        default_factory=dict, json_schema_extra=EXTENSION_KEYS_SCHEMA
    )
    """The settings of each plugin, keyed by plugin name: ``{"layout": {"max_key": 4095}}``.

    Validated against the plugin's project model, defaults filled in, and carried into the
    dictionary so that a comparison over an archived dump still knows them. A plugin's
    settings are stated by one project file; a second file stating them is a ``schema``
    finding, the way a second file declaring a section is refused.
    """

    point_counts: PointCounts | None = None
    """Where the project's curves, maps and axes store their point counts: ``"leading"``
    ahead of the data, or ``"none"``. Unstated, it is ``"none"``.

    The default a component's own ``point_counts`` overrides. It belongs to the firmware's
    interpolation library, which is why it is stated here and not on each object; the root
    project of a run states it, and a project another includes stating it is refused, even with
    the root's own value.
    """

    def __hash__(self) -> int:
        return hash_excluding_mappings(self)


class ProjectFile(FileRoot):
    """Root object of a ``*.ddd.json`` project description.

    ``project`` is the top level key that makes this a project file rather than a component
    or a types file; DDD decides what a file is from that key alone, so exactly one of them
    appears here.
    """

    model_config = ConfigDict(title="DDD project description")

    project: Project
    """The project this file describes; the key that identifies the file as a project."""
