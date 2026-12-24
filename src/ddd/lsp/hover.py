"""What a variable actually is, once the whole project has been resolved.

The file under the cursor says what one component asked for. This says what the project made
of it, which is a different and usually more interesting thing: the shape a curve got from its
axis, the limits derived from a datatype and a conversion nobody wrote down, who produces the
value and who reads it. None of that is in the file being hovered, and none of it is reachable
from a json schema, which sees one file at a time.

The init values are drawn as a sparkline where there is something to see. Two limits are worth
knowing about it:

* **These are initial values, not calibration data.** DDD describes an interface; what an
  engineer actually calibrates lives in the calibration tool, the hex file and the a2l. A
  curve whose ``init`` is a single scalar is flat here because that is genuinely all the
  project says about it.
* **A flat line is not drawn at all.** A row of identical bars looks like information and is
  not; the value is stated instead.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from math import isinf
from pathlib import Path
from typing import Final

from ddd.analysis import analyze
from ddd.diagnostics import DiagnosticBag
from ddd.ir import DataDictionary, ResolvedInstance, ResolvedLeaf, ResolvedObject
from ddd.lsp.navigation import Loaded
from ddd.models.common import format_number
from ddd.models.component import Scope
from ddd.models.conversion import (
    EnumConversion,
    TableConversion,
    conversion_range,
    raw_reading,
    round_physical,
)
from ddd.models.objects import ObjectKind, broadcast, flatten, format_shape
from ddd.models.types import ExternalType, Member, ScalarType, StructType
from ddd.paths import told_apart
from ddd.plugins import PluginError

BARS: Final = "▁▂▃▄▅▆▇█"
"""Eight levels, which is as much as a proportional font renders evenly."""

MAX_ENUMERATORS: Final = 12
"""Past this many enumerators, or points of a table, a hover is a wall of text rather than a
reminder."""

_AXIS_KEYS: Final = ("axis", "x_axis", "y_axis", "input")

type DeclaredType = ExternalType | ScalarType | StructType
"""The three shapes a types file declares, which is what ``TypeEntry.declared`` holds."""


def sparkline(values: list[float], low: float, high: float) -> str:
    """One bar per value, against a scale given from outside.

    The scale is passed in rather than taken from ``values`` so that the rows of a map share
    one: a row drawn against its own minimum and maximum says nothing about whether it sits
    above or below its neighbour, which is most of what there is to see in a map.

    ``high`` above ``low`` is the caller's promise; a set with no variation in it is not drawn
    at all, because a row of identical bars looks like a reading of the data rather than the
    absence of one.

    Two finite values can lie further apart than a float counts: ``-1.7e308`` and ``1.7e308``
    are both doubles, and the distance between them is not. The span is halved there, every
    value with it, which leaves each bar where it falls and the arithmetic finite. Taken whole,
    the span was infinite: every bar fell to the lowest, the highest value's position was NaN,
    and a hover on a project ``ddd check`` passes ended the session.
    """
    span = high - low
    if isinf(span):
        values, low, span = [value / 2 for value in values], low / 2, high / 2 - low / 2
    return "".join(
        BARS[min(int((value - low) / span * len(BARS)), len(BARS) - 1)] for value in values
    )


def _readings(entry: ResolvedObject) -> list[float]:
    """The init values in physical units, in the order they are stored, or none at all where one of
    them has no reading, its table neither covering it nor stating a ``default``: a bar, or a span,
    would claim one. Each is rounded as a reading is
    (:func:`~ddd.models.conversion.round_physical`), since the ends of a drawing and of a span are
    spelled out."""
    if entry.init is None:
        return []
    read = [
        entry.conversion.to_physical(value)
        for value in flatten(broadcast(entry.init, tuple(entry.shape)))
    ]
    known = [round_physical(value) for value in read if value is not None]
    return known if len(known) == len(read) else []


def rows(entry: ResolvedObject) -> list[list[float]]:
    """The init values in physical units, one list per row of the object.

    A map is stored row wise, so the last dimension is the width of a row: that is the
    direction the x axis runs in, and drawing it that way puts the picture the same way round
    as the calibration tool shows it. An init that flattens to no values draws no rows: a
    string, which ``_drawing`` states as text before it ever asks, and a list stating nothing,
    which the checks report as ``init-invalid``. A scalar has no dimension to take the width of
    a row from, so the rows of such a list were cut at a width of nothing, and a hover on it
    ended the session. An init with a value that has no reading draws none either
    (:func:`_readings`).
    """
    values = _readings(entry)
    if not values:
        return []
    width = entry.shape[-1] if entry.shape else len(values)
    return [values[start : start + width] for start in range(0, len(values), width)]


def resolve(projects: Sequence[Loaded]) -> DataDictionary | None:
    """The first of these projects, resolved, or nothing when there are none.

    Takes the loaded projects rather than the build records that lead to them, because
    finding them is the expensive half and the caller asks several questions of one answer:
    this and :func:`describe_external` used to walk the file tree from scratch apiece, for
    one hover.

    A project that did not read cleanly is still resolved here, unlike in a run of the checks.
    The findings will already be saying what is wrong with it; refusing to answer what a
    variable is on top of that helps nobody.
    """
    for loaded in projects:
        try:
            return analyze(loaded.workspace, DiagnosticBag())
        except PluginError:
            # A plugin that raises, or settings that do not validate: the findings of the last
            # save already say so, and a hover that answers nothing beats a server that exits.
            return None
    return None


def describe_constant(dictionary: DataDictionary, name: str) -> str | None:
    """The markdown for one declared constant, or nothing when nothing declares it.

    The value is the whole point of hovering the name: the file under the cursor spells
    ``"PRESSURE_CELLS"`` and the number lives in another file, next to the one description
    of what is being counted.
    """
    entry = next((constant for constant in dictionary.constants if constant.name == name), None)
    if entry is None:
        return None
    lines = [f"**{entry.name}** = {entry.value} — declared constant"]
    if entry.description:
        lines += ["", entry.description]
    return "\n".join(lines)


def describe_external(projects: Sequence[Loaded], name: str) -> str | None:
    """The markdown for one external type, or nothing when no project declares that name so.

    Answered from the loaded workspace rather than from the resolved dictionary, because an
    external type deliberately resolves to nothing: DDD knows neither its layout nor its
    meaning, so what there is to say - the name, the header that defines it, the free text -
    is exactly what the description states, and the header is the half that lives in another
    file from the member naming the type.
    """
    declared = _declared(projects, name)
    return _rendered(declared) if isinstance(declared, ExternalType) else None


def describe_type(projects: Sequence[Loaded], name: str) -> str | None:
    """The markdown for one declared type of any kind, or nothing when nothing declares it.

    The answer of last resort for a type name, offered where no data object answered first: in
    a component a ``typename`` is about the variable that names it, and a reader pointing at
    it wants what the project made of that variable. Inside a types file there is no variable
    to describe, and a type's own entry used to answer nothing at all - the one place a name
    is defined was the one place hovering it said less than anywhere else.

    Answered from the loaded workspace for the reason :func:`describe_external` is: a type is
    not a data object, so the resolved dictionary holds what *declarations* made of it and a
    type nothing declares is in no dictionary at all.
    """
    declared = _declared(projects, name)
    return None if declared is None else _rendered(declared)


def _declared(projects: Sequence[Loaded], name: str) -> DeclaredType | None:
    """The entry a project declares under this name, in the order the projects were found."""
    for loaded in projects:
        for entry in loaded.workspace.types:
            if entry.declared.name == name:
                return entry.declared
    return None


def _rendered(declared: DeclaredType) -> str:
    """One type entry as markdown, in the terms that kind of type is written in."""
    if isinstance(declared, ExternalType):
        heading = f"**{declared.name}** — external type, defined by `{declared.header}`"
        return "\n".join([heading, *_described(declared.description)])
    if isinstance(declared, ScalarType):
        return "\n".join(
            [
                f"**{declared.name}** — scalar type, `{declared.datatype.value}`",
                *_described(declared.description),
                "",
                "| | |",
                "|---|---|",
                *_table(
                    [
                        ("unit", _cell(declared.unit) if declared.unit else "*none*"),
                        ("conversion", _cell(declared.conversion.describe())),
                    ]
                ),
            ]
        )
    members = declared.members
    return "\n".join(
        [
            f"**{declared.name}** — structure type",
            *_described(declared.description),
            "",
            f"**{len(members)} member{'s' if len(members) != 1 else ''}**",
            "",
            "| member | type |",
            "|---|---|",
            *_table([(f"`{member.name}`", _member_type(member)) for member in members]),
        ]
    )


def _span(text: str) -> str:
    """One value as an inline code span that the value itself cannot end.

    A unit, a condition and a string init are free text, and a backtick in any of them closed
    the span early: the rest of the value fell out into the markdown around it. Markdown's
    answer is not an escape but a longer fence - a span opened with more backticks than the
    text holds in a row can hold them all - plus a space where the text begins or ends with
    one, which the fence would otherwise swallow.
    """
    longest = max((len(run) for run in re.findall("`+", text)), default=0)
    fence = "`" * (longest + 1)
    padding = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{padding}{text}{padding}{fence}"


def _bars(text: str) -> str:
    """Free text with its pipes escaped, which is what a cell of a table needs.

    A pipe ends the cell wherever it stands, a code span included, and the table syntax reads
    a backslash before one as the character rather than the divider. ``defined(A) ||
    defined(B)`` is an ordinary condition to write and drew three cells where the row has two.
    """
    return text.replace("|", "\\|")


def _cell(text: str) -> str:
    """Free text as a code span in a cell of a table: both hazards at once."""
    return _span(_bars(text))


def _described(description: str) -> list[str]:
    """The free text under a heading, where there is any."""
    return ["", description] if description else []


def _table(cells: Sequence[tuple[str, str]]) -> list[str]:
    return [f"| {label} | {value} |" for label, value in cells]


def _member_type(member: Member) -> str:
    """What a member is made of, as the file spells it: a base datatype or a declared type."""
    spelled = member.typename or (member.datatype.value if member.datatype else "")
    if member.bits is not None:
        return f"`{spelled}:{member.bits}`"
    if member.dimensions:
        return f"`{spelled}{format_shape(tuple(member.dimensions))}`"
    return f"`{spelled}`"


def describe(dictionary: DataDictionary, name: str) -> str | None:
    """The markdown an editor shows for one data object, or nothing if it has none: as one
    project resolves it, which reaches no project beside it (:func:`describe_across`)."""
    return describe_across(dictionary, name)


def describe_across(
    dictionary: DataDictionary,
    name: str,
    *,
    others: Sequence[DataDictionary] = (),
    unloaded: Sequence[Path] = (),
    stopped: Sequence[str] = (),
) -> str | None:
    """The markdown an editor shows for one data object, or nothing if ``dictionary`` has none.

    ``dictionary`` and ``others`` are every project holding the document a hover is asked in that
    resolved, the first first; ``unloaded`` the files of any project holding it that did not load,
    and ``stopped`` the names of the projects holding it whose analysis a plugin stopped, as a
    sentence names a project. The object is described as ``dictionary`` resolves it; who writes it
    and who reads it is said for all of them (:func:`_ownership`), since a component linked into
    two images is in two projects, and a variable it writes is read by the readers of both. Said
    from the first alone, a writer in two images was read by the first image's reader, while find
    references listed the second's too.
    """
    every = (dictionary, *others)
    instance = next((entry for entry in dictionary.instances if entry.name == name), None)
    if instance is not None:
        ownership = _ownership(every, name, unloaded, stopped)
        return _describe_instance(dictionary, instance, ownership)
    entry = dictionary.by_name.get(name)
    if entry is None:
        return None
    lines = [f"**{entry.name}** — {entry.kind.value}, `{entry.datatype.value}`", ""]
    if entry.description:
        lines += [entry.description, ""]
    lines += [*_ownership(every, name, unloaded, stopped), "", *_facts(entry, dictionary)]
    drawn = _drawing(entry)
    if drawn:
        lines += ["", *drawn]
    return "\n".join(lines)


def _describe_instance(
    dictionary: DataDictionary, entry: ResolvedInstance, ownership: list[str]
) -> str:
    """What a structured variable is: the type it names, and what that type holds.

    The members are the whole point of hovering one. The file under the cursor says
    ``"typename": "Sensor_t"`` and nothing else; what a reader wants is what is inside it,
    which lives in another file - and, for each member, the unit and limits the project worked
    out rather than the ones anybody wrote down. Who writes it and who reads it is
    ``ownership``, said for every project holding the document (:func:`_ownership`).
    """
    lines = [f"**{entry.name}** — {entry.kind.value}, `{entry.type}`", ""]
    if entry.description:
        lines += [entry.description, ""]
    lines += [*ownership, ""]
    facts = [("type", f"`{entry.type}`")]
    if entry.shape:
        facts.append(("shape", f"`{format_shape(entry.spelled_shape)}`"))
    if entry.condition:
        facts.append(("condition", _cell(entry.condition)))
    facts.append(("volatile", "yes" if entry.volatile else "no"))
    lines += ["| | |", "|---|---|"]
    lines += [f"| {label} | {value} |" for label, value in facts]

    # The value holding members: a member of an external type contributes no leaf - DDD
    # knows neither its layout nor its meaning - so a structure of only external members
    # honestly reports zero, and the count below spells that without a branch.
    leaves = [leaf for leaf in dictionary.leaves if leaf.instance == entry.name]
    lines += ["", f"**{len(leaves)} member{'s' if len(leaves) != 1 else ''}**", ""]
    lines += ["| member | type | unit | limits |", "|---|---|---|---|"]
    lines += [
        f"| `{leaf.path.removeprefix(entry.name).lstrip('.')}` "
        f"| `{_member_storage(leaf)}` "
        f"| {_bars(leaf.unit) or '*none*'} "
        f"| {format_number(leaf.limits.min)} .. {format_number(leaf.limits.max)} |"
        for leaf in leaves
    ]
    return "\n".join(lines)


def _member_storage(leaf: ResolvedLeaf) -> str:
    """``uint16``, ``uint16[8]`` or ``uint16:2``, which is how the c spells it."""
    if leaf.bits is not None:
        return f"{leaf.datatype.value}:{leaf.bits}"
    return (
        f"{leaf.datatype.value}{format_shape(leaf.spelled_shape)}"
        if leaf.shape
        else (leaf.datatype.value)
    )


def _ownership(
    dictionaries: Sequence[DataDictionary],
    name: str,
    unloaded: Sequence[Path],
    stopped: Sequence[str],
) -> list[str]:
    """Who writes it and who reads it, which is the whole point of a data dictionary: in every
    project of ``dictionaries``, each component named once, however many of them hold it.

    Read off the components each project resolved, which keep every declaration the analysis
    kept, rather than off the object, which keeps the one producer it is built from: of two
    components writing it - ``multiple-producers``, or one in each of two images - the hover named
    that one alone. A component declaring it ``local`` is the only one that may, and the sentence
    says so where it is the only writer.

    Where it says that no component produces the object, or that none reads it, the files of those
    projects that did not load are named under it (:func:`_did_not_load`): what such a file
    declares is in no project's answer, and the sentence was untrue of a project whose writer, or
    whose reader, is there. Where it names both, an unread file takes nothing from what it says.

    A project holding the document that a plugin stopped resolving - ``stopped`` names each - is
    in no answer at all, so every name the sentence gives is partial, whatever it gives: the
    projects are named under it, whichever it is (:func:`_unresolved`). Left out in silence, a
    writer whose only reader is in such a project was read by nobody.
    """
    writers: set[str] = set()
    local: set[str] = set()
    readers: set[str] = set()
    for dictionary in dictionaries:
        for component in dictionary.components:
            for declared in component.declarations:
                if declared.name != name:
                    continue
                if declared.scope is Scope.INPUT:
                    readers.add(component.name)
                    continue
                writers.add(component.name)
                if declared.scope is Scope.LOCAL:
                    local.add(component.name)
    if not writers:
        said = ["*No component produces this.*", *_did_not_load(unloaded, "writer")]
    elif len(writers) == 1 and writers == local:
        said = [f"Local to **{next(iter(writers))}**."]
    else:
        sentence = f"Written by {_listed(writers)}, read by {_listed(readers) or '*nobody*'}."
        said = [sentence] if readers else [sentence, *_did_not_load(unloaded, "reader")]
    return [*said, *_unresolved(stopped)]


def _listed(names: Iterable[str]) -> str:
    """Components named in a sentence, in order of their names: ``**A**``, ``**A** and **B**``,
    ``**A**, **B** and **C**``; nothing for none."""
    return _joined([f"**{name}**" for name in sorted(names)])


def _joined(items: Sequence[str]) -> str:
    """Items named in a sentence, in their order: ``A``, ``A and B``, ``A, B and C``; nothing for
    none."""
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _unresolved(stopped: Sequence[str]) -> list[str]:
    """The line under who writes an object and who reads it, naming each project holding the
    document whose analysis a plugin stopped as a rename's refusal names one - by its image, or by
    its description where no build record names one (:meth:`~ddd.lsp.navigation.Reach.described`);
    nothing where every project resolved."""
    if not stopped:
        return []
    named = _joined([_span(project) for project in stopped])
    holds = "holds" if len(stopped) == 1 else "hold"
    return [
        "",
        f"*In {named}, which {holds} this file too, a plugin stopped the analysis: who writes "
        "this there, and who reads it, is not named.*",
    ]


def _did_not_load(unloaded: Sequence[Path], role: str) -> list[str]:
    """The line under a sentence saying that no ``role`` - a writer, or a reader - is known,
    naming the files that did not load, each told apart from another of its name
    (:func:`~ddd.paths.told_apart`); nothing where every file loaded."""
    if not unloaded:
        return []
    named = ", ".join(_span(file) for file in told_apart(unloaded))
    return ["", f"*{named} did not load, so a {role} there would not be named.*"]


def _facts(entry: ResolvedObject, dictionary: DataDictionary) -> list[str]:
    """The resolved properties, as a table an editor renders."""
    rendered = [("unit", _cell(entry.unit) if entry.unit else "*none*")]
    # An enumeration's limits are the span of its enumerators, which is the datatype's only where
    # they run from the datatype's lowest value to its highest: they are compared with that. A
    # table's are the span of its points, of which nothing is said of the datatype.
    whole = (entry.datatype.raw_min, entry.datatype.raw_max)
    low, high = (
        whole
        if isinstance(entry.conversion, EnumConversion)
        else conversion_range(entry.conversion, entry.datatype)
    )
    limits = f"{format_number(entry.limits.min)} .. {format_number(entry.limits.max)}"
    if (entry.limits.min, entry.limits.max) == (low, high):
        # Said rather than guessed at: the dictionary has resolved away whether this was
        # written down or worked out, but that it *is* the whole range is worth knowing,
        # because it means nothing has been narrowed for the calibration tool.
        table = isinstance(entry.conversion, TableConversion)
        limits += f" — the full range of the {'table' if table else 'datatype'}"
    rendered.append(("limits", limits))
    rendered.append(("conversion", _cell(entry.conversion.describe())))
    if entry.shape:
        # Spelled as the project writes it: a constant-dimensioned array names its constant.
        rendered.append(("shape", f"`{format_shape(entry.spelled_shape)}`"))
    for key in _AXIS_KEYS:
        target = entry.references.get(key)
        if target is not None:
            rendered.append((key, f"`{target}`{_axis_range(dictionary, target)}"))
    if entry.condition:
        rendered.append(("condition", _cell(entry.condition)))
    # Always, unlike the rows above it: every definition states this one, so leaving it out
    # when it is false would be the reader's only way of confusing "no" with "not asked".
    rendered.append(("volatile", "yes" if entry.volatile else "no"))
    facts = ["| | |", "|---|---|"]
    facts += [f"| {label} | {value} |" for label, value in rendered]
    return facts + _listed_values(entry)


def _axis_range(dictionary: DataDictionary, target: str) -> str:
    """The span an axis covers, which is what makes its name mean something.

    Only for an axis, and only when it has points: an init stating none, which the checks
    report as ``init-invalid``, has no span either, and asking one of no points ended the
    session. Nor is one said where a point has no reading (:func:`_readings`). The ``input`` of an
    axis names a measurement rather than an axis, and its init is one value, so a range of it would
    be a number repeated twice.
    """
    axis = dictionary.by_name.get(target)
    if axis is None or axis.kind is not ObjectKind.AXIS:
        return ""
    points = _readings(axis)
    if not points:
        return ""
    span = f"{format_number(min(points))} .. {format_number(max(points))} {_bars(axis.unit)}"
    return f" — {span.rstrip()}"


def _listed_values(entry: ResolvedObject) -> list[str]:
    """The raw values the conversion lists, when it lists any, each with what it stands for: the
    verbal values of an enum, the reason its datatype is an integer, or the points of a table."""
    conversion = entry.conversion
    if isinstance(conversion, EnumConversion):
        title, count = conversion.name, len(conversion.enumerators)
        listed = [
            f"`{item.value}` {item.name}" for item in conversion.enumerators[:MAX_ENUMERATORS]
        ]
    elif isinstance(conversion, TableConversion):
        title, count = "Points", len(conversion.points)
        listed = [
            f"`{format_number(raw)}` {format_number(physical)}"
            for raw, physical in conversion.points[:MAX_ENUMERATORS]
        ]
    else:
        return []
    if count > len(listed):
        listed.append(f"… {count - len(listed)} more")
    return ["", f"**{title}**: " + " · ".join(listed)]


def _drawing(entry: ResolvedObject) -> list[str]:
    """The init values, drawn if there is anything to see in them."""
    if isinstance(entry.init, str):
        # Text, stated as the file spells it: there is no reading to add and nothing to draw.
        return [f"init {_span(json.dumps(entry.init))}"]
    if entry.init is not None and not isinstance(entry.init, tuple):
        return [_stated_init(entry, entry.init)]
    drawn = rows(entry)
    if not drawn:
        return []
    flat = [value for row in drawn for value in row]
    low, high = min(flat), max(flat)
    if low == high:
        # Every element the same. A row of equal bars would look like a reading of the data
        # rather than the absence of one.
        return [f"init `{format_number(low)}` {entry.unit}".rstrip()]
    return [
        "```text",
        *(sparkline(row, low, high) for row in drawn),
        f"{format_number(low)} .. {format_number(high)} {entry.unit}".rstrip(),
        "```",
    ]


def _stated_init(entry: ResolvedObject, raw: float) -> str:
    """One scalar init: the raw value the file states, and what it reads as.

    The raw value first, because raw is what ``init`` *is* - the generated c carries it
    verbatim. The reading beside it is the forward conversion, which every raw value has but one
    a table does not cover: that one is stated without the unit, which is not its own. Under the
    identity the two are one number, and an enum whose table does not name the value has no
    reading to add - both state the raw value alone, as before.
    """
    stated = f"init `{format_number(raw)}`"
    reading = raw_reading(entry.conversion, raw, entry.unit)
    if reading is None:
        unit = "" if isinstance(entry.conversion, TableConversion) else entry.unit
        return f"{stated} {unit}".rstrip()
    return f"{stated} {reading}"
