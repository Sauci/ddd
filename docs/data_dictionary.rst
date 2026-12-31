Data dictionary
===============

The data dictionary is the resolved form of a project: every data object with its owner, its
users, its shape, its limits and its scaling already worked out. It is the contract between
the checking front end of DDD and its output backends: all that a backend is told about a
project. Everything before it - loading the description files, resolving the declarations,
running the :doc:`consistency checks <consistency_checks>` - produces a dictionary; everything
after it - the c backend, the a2l backend, whatever is added next - consumes one. A backend
therefore never reaches into the loader or into the analysis, and if it needs to know something
about the project, that something is a field of the dictionary rather than a second calculation
performed in a template.

That arrangement is worth having for two reasons. The first is that two backends cannot
disagree about what a project contains: the number of elements of an array is worked out
once, by the analysis, and each backend only has to order the indices the way its own format
wants them, c with the last index running fastest and ASAP2 with the first. The two do not
read one field: the a2l backend writes ``MATRIX_DIM`` from ``shape``, and the c backend writes
the array from ``dimensions``, which names a declared constant where the description stated
one. That they agree holds of the shipped backends and templates; nothing holds a template of a
project's own that reads the other field to it.

DDD publishes the dictionary rather than keeping it to itself. ``ddd dump`` writes it out as
json, and ``ddd schema dictionary`` prints its json schema, so a generator DDD does not ship
- a report, a database importer, a header for a language DDD knows nothing about - can
consume a checked project without importing python and without depending on any of the
implementation:

.. code-block:: bash

   ddd dump examples/demo/demo.ddd.json > dictionary.json
   ddd schema dictionary > dictionary.schema.json

The redirection is the bash spelling. In Windows PowerShell 5.1 a ``>`` re-encodes what it
writes as UTF-16 with a byte order mark, which no description file may be: ``ddd compare``
refuses the file, naming it, and a script writes it with ``-o`` instead, as described below.

.. code-block:: text

   $ ddd dump examples/demo/demo.ddd.json
   {
     "format": 11,
     "name": "DemoDevice",
     "description": "Demonstration project showing every kind of data object",
     "source": "demo.ddd.json",
     "components": [
       {
         "name": "Controller",
         "description": "Consumes the raw values and produces the derived ones",
         "source": "controller.ddd.json",
         "declarations": [
           {
             "name": "ValueA",
             "scope": "input",
             "condition": null
           },
   ...

``ddd dump`` is one of two commands that report findings and keep them off standard output in json
as well - ``ddd tool from-elf``, which prints declarations, is the other - so its findings go to
standard error and the redirection above works whether or not the project has any. A script writes
the file with ``-o dictionary.json`` instead: the same text, as the same bytes on every platform,
and a file whose content would not change is left untouched, so that what reads it does not run
again for nothing - a redirection leaves the bytes to the shell, which is UTF-16 in Windows
PowerShell 5.1, and empties the file before the tool has even started. A run that generates anyway
writes it beside the artefacts with ``ddd generate --dictionary``, in the same write as them, which
is what the :doc:`cmake integration <build_integration>` does. The same file is what :doc:`comparing
two deliveries <comparing_deliveries>` needs: archive the dictionary of a delivery next to its
binary, and a later ``ddd compare`` can answer whether the next delivery may replace it, long after
the sources of the first one have moved on.

What is already resolved
------------------------

The value of the dictionary is what a backend no longer has to work out. By the time a
backend sees it:

The **limits are filled in.** ``limits`` is never absent. A declaration that states its
physical limits keeps them; one that does not gets the full range its datatype and
conversion imply, computed once. A backend writing the lower and the upper limit of a record
into an a2l therefore never has to decide what a missing limit means, and cannot decide it
differently from anybody else.

The **shape is a tuple of dimensions**, empty for a scalar, and it is complete even when the
description file never stated it. A measurement or a value block declares its ``dimensions``
and an axis its ``size``, but a curve and a map deliberately do not repeat the size of their
tables: they name the axes they are interpolated over, and the shape follows from those. The
demo project declares ``CurveA`` like this - no limits, no dimensions:

.. code-block:: json

   {
     "scope": "local",
     "definition": {
       "kind": "curve",
       "name": "CurveA",
       "id": "6ywadt4ekhj3",
       "description": "Calibratable curve over AxisA",
       "datatype": "uint16",
       "unit": "ms",
       "conversion": { "factor": 0.01 },
       "axis": "AxisA",
       "init": [1200, 900, 800, 750, 700, 650],
       "volatile": false
     }
   }

and the dictionary hands the backends this:

.. code-block:: json

   {
     "name": "CurveA",
     "id": "6ywadt4ekhj3",
     "extensions": {},
     "kind": "curve",
     "datatype": "uint16",
     "description": "Calibratable curve over AxisA",
     "unit": "ms",
     "conversion": { "kind": "linear", "factor": 0.01, "offset": 0.0 },
     "limits": { "min": 0.0, "max": 655.35 },
     "shape": [6],
     "dimensions": [6],
     "init": [1200, 900, 800, 750, 700, 650],
     "section": null,
     "raster": null,
     "point_counts": "none",
     "volatile": false,
     "condition": null,
     "references": { "axis": "AxisA" },
     "owner": "Controller",
     "consumers": [],
     "local": true,
     "a2l": { "export": true, "format": null, "display_identifier": null }
   }

The six points come from ``AxisA``, and the limits from the full ``uint16`` range through
the linear conversion: 65535 raw counts of 0.01 ms are 655.35 ms. ``dimensions`` is the same
shape again, spelled the way the project spells it: here the number, and for an array
dimensioned by a :doc:`declared constant <file_formats/constants>` the constant's name, so a
generator can declare the array by the name while sizing it by the number. The ``kind`` of the
conversion, left out of the description because a block carrying a ``factor`` can only be
linear, is spelled out. Both blocks above are folded onto fewer lines than the files
themselves use; the values are exactly the ones in ``examples/demo`` and in the dump of it.

The **owner and the consumers are worked out.** ``owner`` names the component whose
declaration was taken as the authoritative one, ``consumers`` lists the components that
declared the object as an input, and ``local`` says whether the owner keeps it to itself.
This is what lets the c backend group the definitions by owning component and emit a header
per component that contains that component's interface and nothing else, and what lets the
a2l backend build one ``GROUP`` per component with something to export - without either of
them working out who owns an object, or how a disagreement between two components is settled.
Where components disagreed, the **producing component's declaration is the one that
survives**: the analysis reports the disagreement against the deviating consumer and puts
the producer's definition into the dictionary, so a backend never sees two versions of one
object. What an enumeration lists is not settled so, being the enumeration's and not one object's:
every object under it states the enumerators of its entry in ``enums``, whatever the producer's own
file lists.

The **condition is the producing declaration's.** A variable that only exists when a
preprocessor symbol is defined carries that expression here, which is what the c backend
wraps in ``#if`` and what the a2l backend notes in a comment, a2l having no notion of
conditional compilation.

The **objects are sorted by name** and the enumerations are collected, de-duplicated and
sorted by name as well, so that a generated file depends on the content of a project and not
on the order in which its files happened to be read. Together with the include patterns
being expanded in sorted order and the generated files carrying no time stamp, that is what
makes a regeneration without an input change produce a byte identical result - and therefore
what lets a build system skip the recompilation. The components, by contrast, keep the order
in which the project included them, and the declarations of a component keep the order the
author wrote them in, because that order is information: it is how the interface of a
component reads in its own file, and it is how it reads in its generated header.

The **plugin blocks are resolved too.** Every object, every structured instance and the
dictionary itself carry ``extensions``, validated and dumped back with each plugin's own
defaults filled in, and the dictionary names the plugins in play under ``plugins``. That is
what keeps a plugin's questions answerable from the dictionary alone, long after the project
that named the plugin has moved on: the archived dump is what ``ddd compare --plugin`` reads
back a plugin's comparison rules against, and what ``ddd generate <name>`` hands to a
plugin's own backend. See :doc:`plugins` for what a plugin does with them.

.. note::
   ``owner`` is ``null`` for an input that no component produces, which reaches the
   dictionary whenever ``missing-producer`` is relaxed - a component checked or dumped on its
   own, or an inconsistent project generated with ``ddd generate --force``; the c backend
   files such an object under ``<unresolved>``. ``ddd compare`` says ``missing-producer`` of such
   an object in a candidate dump when the baseline had a producer for it. Every other field is always present.

Point counts ahead of a table
-----------------------------

Some firmware stores the number of axis points *inside* every curve, map and axis, ahead of
its data, in the object's own type - a 16 by 16 ``uint32`` map begins with its two counts::

   8093841c  10000000 10000000 00000000 ...     a 16 x 16 map of uint32
             nx = 16  ny = 16   then the 256 values

``point_counts`` says whether an object is stored that way. It takes ``"none"``, the
ordinary layout, or ``"leading"``. The root project states it, as the default for every
curve, map and axis of the run, and a sub-project stating it is refused as ``schema``; a
component may state it again to override that default for the curves, maps and axes *it
defines* - the producing declaration, exactly as a component's
:doc:`raster <file_formats/rasters>` does. A reader of the object never influences it. A
component read on its own - a standalone ``ddd dump``, ``list`` or ``generate`` of a
component file - has no project to take a default from, so its tables resolve to ``"none"`` unless
the component states the key itself. Comparing such a component with a project names the tables of
which nobody said it (``uncompared-point-counts``, in :doc:`comparing_deliveries`).

A table resolved to ``"leading"`` is declared flat, counts first, in its own datatype:

.. code-block:: c

   DDD_RETAIN const uint32_t M[2 + (16) * (16)] = { 16U, 16U, ... };

and the a2l describes it with a record layout of its own, the counts ahead of the values it
governs:

.. code-block:: text

   /begin RECORD_LAYOUT RL_MAP_COUNTED_ULONG
     NO_AXIS_PTS_X 1 ULONG
     NO_AXIS_PTS_Y 2 ULONG
     FNC_VALUES 3 ULONG ROW_DIR DIRECT
   /end RECORD_LAYOUT

Two :doc:`consistency checks <consistency_checks>` come with the setting:
``point-counts-unrepresentable`` refuses a table whose datatype cannot hold one of its
counts, and ``point-counts-mismatch`` warns when a curve or a map resolves to one convention
and one of its axes to the other, where the run holds a producer of both. From format 9 on,
every resolved object carries the ``point_counts`` it was given, ``"none"`` for every kind but
a curve, a map or an axis.

The format field
----------------

A dumped dictionary is meant to be archived next to a delivery and read back by a later
version of DDD, possibly years later. The ``format`` field stamps the shape of the document
- currently ``11`` - and changes only when that shape changes, not with every release of the
tool. Format 10 lets a leaf's ``display_identifier`` be a path of identifiers, ``V[1].J.b``,
which a member naming a structure composes for every leaf below it; a format 9 dictionary
holds at most one identifier there, and reads back unchanged. Format 11 carries a
:doc:`table conversion <file_formats/conversions>`, each number of it as the description wrote it;
a format 10 dictionary holds none. From format 11 on, an object or a leaf under an enumeration
states the enumerators of that enumeration's entry in ``enums``. Before that it stated those of its
own declaration, which are others where two declarations of the enumeration disagreed. The entry is
what the types header of that delivery declared, whatever the format, so a comparison takes each
object of an older dictionary by it. The a2l of such a delivery could carry another list in its
``COMPU_VTAB``, the one of the object written first, which the dictionary does not record.

It is also what tells a dictionary from any other json file: every dump states it, and a file that
states neither it, nor ``project``, nor ``component`` - a file holding only a ``name``, say - is no
delivery and is refused as such, where its missing ``format`` would otherwise have read as the
current one and the file as an empty dictionary.

It exists so that a later reader can say *this file is newer than I understand* rather than
misread it. DDD accepts a dictionary whose format is the one it knows or older, and refuses
one that is newer:

.. code-block:: text

   $ ddd compare baseline.json demo.ddd.json
   baseline.json#format: error[schema]: in the baseline: this dictionary is in format 12, and this DDD understands up to 11; use a newer DDD to read it
   1 error

Refusing is the only safe answer: reading the file anyway would compare a delivery against
fields this version does not know about, and quietly report every one of them as unchanged -
which is precisely the verdict that would let a broken delivery out of the door. The rule is
one-directional on purpose, so that a new DDD keeps reading the dictionaries archived by
older ones.

That is also why a field of the dictionary may keep a default the description files no longer
allow. ``volatile`` has to be stated by every definition an author writes, but the dictionary
still defaults it to ``false``, so a dictionary dumped by an older DDD still reads back and can
still be compared against, instead of a required field turning every archived document into a
file this version refuses.

.. warning::
   A dictionary is a snapshot of a project, not a description of it. ``ddd generate`` and
   ``ddd check`` read description files; the dictionary is what ``ddd compare`` reads back
   and what a foreign generator consumes. Treat it as an artefact of a build - archive it,
   do not edit it, and do not maintain a project in it.

Consuming it from another tool
------------------------------

The document is plain json, described by a published schema, and it round-trips: a
dictionary written by ``ddd dump`` and read back is the same dictionary, and a backend fed
the reloaded document produces byte identical output. Both properties are asserted by the
test suite (``tests/test_backends.py``), because they are the whole point of publishing the
contract - a third party generating from a dumped dictionary has to get what DDD would have
got. They hold of a plugin's ``extensions`` blocks too: no number in the dictionary is
infinite, which the dump would have written as ``null``, and none is a whole number past 64
bits, since ``ddd check`` refuses either where it is written. A whole number is written as its
digits, so a consumer keeps one of 64 bits whole, as DDD does, rather than reading it as a
double.

One field asks something of its reader: ``init`` is carried as the declaration wrote it, so a
list is nested one level per dimension and a scalar written for an array is still a scalar -
``"init": 0`` beside ``"shape": [4]`` means four zeros. It is not expanded here because
expanding it would write one literal per element for a value the description states once, and
an array of ten thousand elements would carry ten thousand of them. A generator broadcasts the
scalar over ``shape``, which is what the c backend does before rendering the initialiser.

``ddd schema dictionary`` prints the whole thing, definitions included; its top level, which
is where a consumer starts, is this (the per field documentation the schema also carries is
elided here for space):

.. code-block:: json

   {
     "additionalProperties": false,
     "description": "The resolved data of one project.",
     "properties": {
       "format": {
         "default": 11,
         "minimum": 1,
         "title": "Format",
         "type": "integer"
       },
       "name": {
         "maxLength": 128,
         "minLength": 1,
         "pattern": "^[A-Za-z_][A-Za-z0-9_]*$",
         "title": "Name",
         "type": "string"
       },
       "description": {
         "default": "",
         "title": "Description",
         "type": "string"
       },
       "source": {
         "default": "",
         "title": "Source",
         "type": "string"
       },
       "components": {
         "default": [],
         "items": {
           "$ref": "#/$defs/ResolvedComponent"
         },
         "title": "Components",
         "type": "array"
       },
       "objects": {
         "default": [],
         "items": {
           "$ref": "#/$defs/ResolvedObject"
         },
         "title": "Objects",
         "type": "array"
       },
       "enums": {
         "default": [],
         "items": {
           "$ref": "#/$defs/EnumConversion"
         },
         "title": "Enums",
         "type": "array"
       },
       "constants": {
         "default": [],
         "items": {
           "$ref": "#/$defs/ConstantDeclaration"
         },
         "title": "Constants",
         "type": "array"
       },
       "rasters": {
         "default": [],
         "items": {
           "$ref": "#/$defs/ResolvedRaster"
         },
         "title": "Rasters",
         "type": "array"
       },
       "types": {
         "default": [],
         "items": {
           "$ref": "#/$defs/ResolvedStruct"
         },
         "title": "Types",
         "type": "array"
       },
       "instances": {
         "default": [],
         "items": {
           "$ref": "#/$defs/ResolvedInstance"
         },
         "title": "Instances",
         "type": "array"
       },
       "leaves": {
         "default": [],
         "items": {
           "$ref": "#/$defs/ResolvedLeaf"
         },
         "title": "Leaves",
         "type": "array"
       },
       "plugins": {
         "default": [],
         "items": {
           "type": "string"
         },
         "title": "Plugins",
         "type": "array"
       },
       "extensions": {
         "additionalProperties": {
           "additionalProperties": true,
           "type": "object"
         },
         "title": "Extensions",
         "type": "object"
       }
     },
     "required": [
       "name"
     ],
     "title": "DDD data dictionary",
     "type": "object"
   }

``additionalProperties`` is ``false`` here, as it is on every object DDD describes - the one
open door is ``extensions``, whose blocks belong to the plugins that own them - so a consumer
validating against the schema finds a key it was not expecting instead of skipping it.
``enums`` carries the distinct enumerations the project declares, so a consumer that wants to
emit a type per enumeration - which is what the c backend offers its templates as
``model.enums`` - does not have to walk every object and de-duplicate them itself. An object or a
leaf under one of them states the same enumerators, with the same descriptions, whichever of the
project's files its own declaration is in.
``constants`` records the :doc:`declared constants <file_formats/constants>` whole - name,
value and description - so a dimension an object spells by name stays resolvable from the
document alone. ``rasters`` records the
:doc:`declared measurement rasters <file_formats/rasters>` the same way - name, event
channel, period and description - so that a generator can write the XCP event list itself
instead of reconstructing it from the events the objects happen to name. The
conversions themselves are the same models the description files use, and they are documented
with the other :doc:`data contracts <data_contracts>`. ``types``, ``instances`` and
``leaves`` describe the structured variables: the declared structures, the variables
instantiating one, and the member objects each instance flattens into.

Reference
---------

The dictionary is a pydantic model like every other contract, which means it is validated
when the analysis hands it over: a bug in the front end surfaces at that boundary rather
than half way through a jinja template.

.. autopydantic_model:: ddd.ir.DataDictionary
   :field-show-constraints: False

.. autopydantic_model:: ddd.ir.ResolvedObject
   :field-show-constraints: False

.. autopydantic_model:: ddd.ir.ResolvedComponent
   :field-show-constraints: False

.. autopydantic_model:: ddd.ir.ComponentDeclaration
   :field-show-constraints: False

.. autopydantic_model:: ddd.ir.ResolvedRaster
   :field-show-constraints: False

.. autopydantic_model:: ddd.ir.ResolvedStruct
   :field-show-constraints: False

.. autopydantic_model:: ddd.ir.ResolvedMember
   :field-show-constraints: False

.. autopydantic_model:: ddd.ir.ResolvedInstance
   :field-show-constraints: False

.. autopydantic_model:: ddd.ir.ResolvedLeaf
   :field-show-constraints: False
