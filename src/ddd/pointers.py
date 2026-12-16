"""The spelling of a ddd pointer, such as ``component.interface[2].definition.unit``.

Every reader of a pointer must agree on what one means - the scanner (:mod:`ddd.ranges`), the edit
engine (:mod:`ddd.editing`), the language server, the checks that route a finding, the read models
and the server of ``ddd gui`` - so the grammar lives here, once: how a pointer is taken apart, how
its parent is found, and every pattern that says which key or which entry a pointer names. Each
pattern is named for what it matches. Where two readers need grammars that differ - an index with
or without leading zeros, of one bound or another - both are here, named apart. This module
imports nothing but the standard library, so every one of them can import it at module level
without pulling another in.
"""

from __future__ import annotations

import re
import sys
from typing import Final

INDEX_DIGITS: Final = len(str(sys.maxsize))
"""The most digits an index of a list can need: no list holds more than ``sys.maxsize`` elements -
nineteen digits on a 64-bit python.

A bracketed run of more digits is no index, and the grammar reads it as text: read as one, it went
to ``int()``, which refuses a run of more than 4,300 digits with advice to raise python's limit, and
a key spelling such a run - an unknown key the loader reports at its own pointer - ended
``ddd check`` there and left a file the editor opened unpublished. The sort key of a finding's
pointer reads an index by the same bound (:func:`ddd.diagnostics.index_order`), and so does the
edit engine."""

BRACKETED_INDEX: Final = re.compile(rf"\[(\d{{1,{INDEX_DIGITS}}})\]")
"""An index as a pointer spells one, its digits the group: ``[2]``."""

LONG_INDEX: Final = re.compile(rf"\[\d{{{INDEX_DIGITS + 1},}}\]")
"""A bracketed run of more digits than any index needs, which names nothing - and which ``int()``
refuses with a plain ``ValueError`` past 4,300 digits."""

INDEXED: Final = re.compile(r"(.*)\[(\d+)\]")
"""A pointer ending in an index: the pointer of the list, and the index, as two groups."""

_SEGMENT: Final = re.compile(rf"{BRACKETED_INDEX.pattern}|([^.\[\]]+)")


def segments(pointer: str) -> list[str | int]:
    """``a.b[2].c`` -> ``['a', 'b', 2, 'c']``, the way into a parsed document."""
    return [
        int(index) if index is not None else key
        for index, key in (match.group(1, 2) for match in _SEGMENT.finditer(pointer))
    ]


def parent_pointer(pointer: str) -> str:
    """``a.b[2].c`` -> ``a.b[2]`` -> ``a.b`` -> ``a`` -> ``''``."""
    cut = max(pointer.rfind("."), pointer.rfind("["))
    return pointer[:cut] if cut > 0 else ""


# What a pointer is inside, and where a key is spelled. Each of these that reads an index reads it
# as ``\d+``: a pointer is matched by the shape of its keys, and its index is checked no further.
# (``TYPE_ENTRIES`` and ``CONSTANT_ENTRIES`` read no index at all.)

_INTERFACE: Final = r"component\.interface"
_DECLARATION: Final = rf"{_INTERFACE}\[\d+\]"
_DEFINITION: Final = rf"{_DECLARATION}\.definition"
_TYPE: Final = r"(?:component\.)?types\[\d+\]"
_MEMBER: Final = rf"{_TYPE}\.members\[\d+\]"

WITHIN_DECLARATION: Final = re.compile(rf"^{_INTERFACE}\[(\d+)\]")
"""Anywhere inside one declaration, definition or not - the prefix names the declaration, and its
index is the group.

:data:`WITHIN_DEFINITION` names the definition a key belongs to; this names the declaration a
finding is about, which is broader by exactly the keys a declaration carries beside its
definition - ``scope`` and ``condition``."""

WITHIN_DEFINITION: Final = re.compile(rf"^{_DEFINITION}")
"""Anywhere inside one definition, however deep - the prefix names the definition."""

WITHIN_TYPE: Final = re.compile(rf"^{_TYPE}")
"""The entry a pointer inside a type lies in: the type itself, one of its keys, or a member of it -
whether the type was declared in a types file (``types[i]``) or inline by a component
(``component.types[i]``)."""

TYPE_ENTRIES: Final = re.compile(r"^(?:component\.)?types\[")
"""Inside a type entry, in either of its homes, with no more said of the index than its bracket."""

WITHIN_CONSTANT: Final = re.compile(r"^(?:component\.)?constants\[\d+\]")
"""The entry a pointer inside a constant lies in, whether the constant was declared in a constants
file (``constants[i]``) or inline by a component (``component.constants[i]``)."""

CONSTANT_ENTRIES: Final = re.compile(r"^(?:component\.)?constants\[")
"""Inside a constant entry, in either of its homes, with no more said of the index than its
bracket."""

WITHIN_SECTION: Final = re.compile(r"^sections\[\d+\]")
"""The entry a pointer inside a section lies in: the entry itself, its name, its ``access``, its
``alignment`` or its ``description``, all of which the one panel shows.

No ``component.`` alternative, where :data:`WITHIN_CONSTANT` has one: a section is a project wide
vocabulary with no home inside a component, so it has one container, ``sections``, where a constant
has two."""

WITHIN_RASTER: Final = re.compile(r"^rasters\[\d+\]")
"""The entry a pointer inside a raster lies in: the entry itself - where ``duplicate-raster`` and
``duplicate-event`` are both filed - its name, its ``event``, its ``cycle`` or its
``description``, all of which the one panel shows.

One home, a rasters file, for the reason :data:`WITHIN_SECTION` gives: a component names a raster,
and declares none."""

WITHIN_INIT: Final = re.compile(rf"^({_DECLARATION})\.definition\.init\b")
"""A pointer inside a declaration's ``init``, the declaration it belongs to being the group.

``init-invalid`` is filed at ``component.interface[0].definition.init``, the whole init with no
element index, because the check folds every value wrong in the same way into one finding: the
route names the object, and which cell is wrong is not something the finding says."""

CONDITION_SHAPE: Final = re.compile(rf"^({_DECLARATION})\.condition$")
"""A declaration's own ``condition``, and the declaration it guards, whose definition's ``name``
names the variable."""

DEFINITION_KEY: Final = re.compile(rf"^{_DEFINITION}\.(?:name|axis|x_axis|y_axis|input)$")
"""One of the keys naming a data object, *directly* under a definition.

``name`` is among them on purpose: from the name of an ``input``, the jump the author wants is to
whoever writes it, which is exactly the jump a reference key makes. Anchored rather than matched on
the last segment of the pointer, so that the name of an enum's conversion, one of its enumerators,
or a key an ``extensions`` block spells the same way, is not the object's own."""

DECLARATION_SHAPE: Final = re.compile(rf"^({_DEFINITION})\.(?:dimensions\[\d+\]|size)$")
"""A declaration's own shape - an entry of its ``dimensions``, or the ``size`` of its axis - and
the definition it belongs to, whose ``name`` names the variable."""

MEMBER_SHAPE: Final = re.compile(rf"^({_TYPE})\.(members\[\d+\])\.dimensions\[\d+\]$")
"""A structure member's dimension, and the two halves of its address: the structure and the
member, the structure being a component's own, inline, or a types file's."""

DIMENSION_KEY: Final = re.compile(
    rf"^(?:{_DEFINITION}\.(?:dimensions\[\d+\]|size)|{_MEMBER}\.dimensions\[\d+\])$"
)
"""Where a shape is written, and therefore where a constant name may be spelled: the strings
:data:`DECLARATION_SHAPE` and :data:`MEMBER_SHAPE` match between them."""

TYPENAME_KEY: Final = re.compile(rf"^(?:{_DEFINITION}|{_MEMBER})\.typename$")
"""The two homes of a ``typename``: a declaration, and a structure member."""

MEMBER_TYPENAME: Final = re.compile(rf"^({_TYPE})\.(members\[\d+\])\.typename$")
"""A member's ``typename``, and the two halves of its address: the structure, and the member."""

TYPE_NAME: Final = re.compile(rf"^{_TYPE}\.name$")
"""The ``name`` of a type entry."""

CONSTANT_NAME: Final = re.compile(r"^(?:component\.)?constants\[\d+\]\.name$")
"""The ``name`` of a constant entry."""

SECTION_NAME: Final = re.compile(r"^sections\[\d+\]\.section$")
"""The name of a section, in a sections file."""

PLACEMENT_KEY: Final = re.compile(rf"^({_DEFINITION})\.section$")
"""A definition's own ``section`` key, and the definition it belongs to, whose ``name`` names the
variable placed there. The one shape outside a sections file that names a section: a section is a
project wide vocabulary with no home inside a component.

Nothing else is written at ``definition.section``, so the pointer alone says a finding there is
about a section, and a placement check added tomorrow leads to the section's panel without the
route being told. A route by the pointer is what finds it; which findings filed there are about the
declaration instead is :data:`ddd.finding_routes.ABOUT_THE_DECLARATION`'s."""

RASTER_NAME: Final = re.compile(r"^rasters\[\d+\]\.raster$")
"""The name of a raster, in a rasters file."""

RASTER_DEFAULT: Final = re.compile(r"^component\.raster$")
"""A component's own default raster - the one use written outside any definition at all."""

RASTER_DEFINITION: Final = re.compile(rf"^({_DEFINITION})\.raster$")
"""A definition's own raster, and the definition it belongs to."""

RASTER_KEY: Final = re.compile(rf"^(?:component\.raster|{_DEFINITION}\.raster)$")
"""Where a raster is spelled: the strings :data:`RASTER_DEFAULT` and :data:`RASTER_DEFINITION`
match between them."""

UNIT_KEY: Final = re.compile(
    rf"^(?:(?:{_DEFINITION}|{_TYPE}|{_MEMBER}|units\[\d+\])\.unit|units\[\d+\])$"
)
"""Where a unit is spelled: a declaration's ``unit``; a scalar type's or a structure member's; and
an entry of a units file - the spelling on its own, or the ``unit`` of an object. The places
``unknown-unit`` checks, and the vocabulary it checks them against."""

COMPONENT_TYPE_INDEX: Final = re.compile(r"component\.types\[(\d+)\]")
"""The index of the component's own type a pointer starts in, the one group. Narrower than
:data:`WITHIN_TYPE`, which also reads a types file's ``types[i]``; a reader asks it with ``match``,
which anchors it at the start."""

INCLUDE_ENTRY: Final = re.compile(r"project\.includes\[\d+\]")
"""One entry of a project description's ``includes``: its index any run of digits, of any script,
and ``[x]`` no entry."""

# The grammars below read ascii digits only, each with a bound of its own: they stay apart from
# the ``\d+`` patterns above on purpose, and a ``\d`` here would let other scripts' digits pass.

CANONICAL_INCLUDE_ENTRY: Final = re.compile(
    rf"project\.includes\[(0|[1-9][0-9]{{0,{INDEX_DIGITS - 1}}})\]"
)
"""One entry of ``includes`` as ``f"project.includes[{i}]"`` spells it, the index the group: in
ascii digits with no leading zero, of no more digits than an index can need. A longer run is a
key, and never reaches ``int()``. Apart from :data:`INCLUDE_ENTRY`, which reads ``[01]`` as an
entry too."""

ELEMENT_INDICES: Final = re.compile(r"(?:\[[0-9]+\])+")
"""An element's indices as the pointer writes them: each in brackets, ``[2]`` or ``[1][3]``, in
ascii digits of any number."""

ELEMENT_INDEX: Final = re.compile(r"\[([0-9]+)\]")
"""One of an element's indices, its digits the group."""

QUERY_INDEX_DIGITS: Final = 9
"""The most digits an index has in the ``at`` of a query: far below a billion, and no more than a
number a query reads."""

QUERY_ELEMENTS: Final = re.compile(rf"(?:\[(?:0|[1-9][0-9]{{0,{QUERY_INDEX_DIGITS - 1}}})\])+")
"""One element's indices in a query's ``at``: each a whole number of at most
:data:`QUERY_INDEX_DIGITS` digits, written with no zero before it. Narrower than
:data:`ELEMENT_INDICES`, which reads what the pointer of a stored value may hold."""
