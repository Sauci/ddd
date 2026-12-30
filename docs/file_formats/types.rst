Type description
================

A ``types`` file declares the types a project names. There are three of them: a **structure**,
which lays several values out in one c object, a **scalar type**, which fixes what one
number means and says nothing about where it is stored, and an **external type**, which names
a c type that a hand written header defines and DDD does not. A declared type has two possible
homes, and the entries are the same in both: the types file this page describes, and
the ``types`` list a :doc:`component <component>` may carry for the types it publishes.
The choice between them is ownership, not visibility - either home puts the name in the
same project wide namespace. A types file of its own is the home of shared types, because a
type with no single owner has no component to live inside: the point of declaring
``Temperature_t`` once is that two components can agree on it without either of them owning it.

.. code-block:: json

   {
     "$schema": "../../schemas/ddd_types.schema.json",
     "types": [
       {
         "type": "scalar",
         "name": "Temperature_t",
         "description": "A temperature as every component of this project agrees to see it",
         "datatype": "uint16",
         "unit": "degC",
         "conversion": { "factor": 0.1, "offset": -40 },
         "limits": { "min": -40, "max": 150 }
       },
       {
         "type": "struct",
         "name": "Sample_t",
         "description": "One reading and the instant it was taken",
         "members": [
           {
             "name": "value",
             "member": "value",
             "description": "The reading itself",
             "typename": "Temperature_t"
           },
           {
             "name": "timestamp",
             "member": "value",
             "description": "Milliseconds since the last reset",
             "datatype": "uint32",
             "conversion": { "kind": "identity" },
             "unit": "ms"
           }
         ]
       }
     ]
   }

The list may be empty: such a file loads, reported as ``empty-vocabulary``. The file is listed
in the ``includes`` of a project, next to its components:

.. code-block:: json

   { "project": { "name": "StructuredDevice", "includes": ["types.ddd.json", "sensing.ddd.json", "monitoring.ddd.json"] } }

``examples/structures`` is exactly that, ready to run: a types file with those two entries and
four more - an external type among them - a component that declares variables of them, and a
second component that reads the structured output, so the interface has its two sides:

.. code-block:: text

   $ ddd check examples/structures/project.ddd.json
   ok: 9 variables in 2 components are consistent

A types file on its own is not a project, so pointing ``ddd check`` straight at one is refused
rather than half-processed. There is nothing to resolve or generate from a layout that no
component has instantiated, and validating the file against the published schema - which
``ddd schema types`` prints - is what an editor is for:

.. code-block:: text

   $ ddd check examples/structures/types.ddd.json
   examples/structures/types.ddd.json: error[file-kind]: this is a structured datatype description; list it in the 'includes' of the project that uses it instead of analysing it on its own
   1 error

Three kinds of entry
--------------------

Every entry says which of the three it is, in a required ``type`` key, and that key decides
which of the others the entry may carry:

.. list-table::
   :header-rows: 1
   :widths: 12 88

   * - ``type``
     - what the entry declares
   * - ``scalar``
     - a name for what a number means: a ``datatype``, and the ``unit``, ``conversion`` and
       ``limits`` that go with it.
   * - ``struct``
     - a name for a layout: the ``members``, in the order the generated c declares them.
   * - ``external``
     - a name for a c type DDD does not declare: the ``header`` that defines it, and nothing
       else, because DDD knows neither its layout nor its meaning.

All three carry a ``name`` and an optional ``description``, and nothing else is shared, because
nothing else means the same thing to each. Which of the three an entry is, is stated rather than
inferred from the keys that happen to be present, for the reason the member shapes below give
as well: a file that omits a key by mistake should be told which shape it failed to describe
instead of silently becoming another one. An entry with no ``type`` is therefore refused at the
``type`` it lacks, rather than tried against each shape in turn and reported against whichever
one it came closest to:

.. code-block:: text

   $ ddd check project.ddd.json
   types.ddd.json#types[0].type: error[schema]: Field required
   1 error

Two keys name the storage
-------------------------

``datatype`` takes one of the eleven base datatypes a
:doc:`variable definition <variable_definition>` lists, and nothing else; ``typename`` takes
the name of a type this project declares. Exactly one of the two is stated wherever storage
is named - on a member of a structure and on the definition of a variable alike - never
both, never neither:

.. code-block:: text

   $ ddd check project.ddd.json
   a.ddd.json#component.interface[0].definition: error[schema]: storage is named exactly once: 'datatype' for a base datatype, 'typename' for a type the project declares (got: {"name": "Count", "kind": "measurement", "volatile": fals...)
   1 error

Two keys rather than one union, so that each stays what it says. The published schema keeps
``datatype`` at exactly eleven values: an editor completes and documents precisely them, and
a mistyped ``uint166`` is refused as it is typed rather than reported as a type nobody
declares a build later. And a declaration tells its reader at the use site whether storage
is base or declared - ``"typename": "Int16_t"`` is unambiguous however much the name
dresses like storage, because the key already says it is declared.

A ``typename`` cannot spell a base datatype, in any case. A type called ``uint16`` - or
``UINT16`` - would wear the name of storage it is not, and every declaration naming it would
read like a typo:

.. code-block:: text

   $ ddd check project.ddd.json
   types.ddd.json#types[0].name: error[schema]: 'UINT16' spells a base datatype; a declared type carries a name of its own, so that reading a declaration tells the two apart (got: "UINT16")
   1 error

A ``typename`` that names no type any file of the project declares is answered by the
``unknown-type`` check, with the question a reader would have asked:

.. code-block:: text

   $ ddd check project.ddd.json
   a.ddd.json#component.interface[0].definition.typename: error[unknown-type]: 'Count' is declared as 'unit16', which is neither a base datatype nor a type any file of this project declares - did you mean 'uint16' or 'uint64' or 'sint16'?
   a.ddd.json#component.interface[0].definition.name: info[missing-id]: 'Count' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   1 error, 1 info

Scalar types
------------

.. list-table::
   :header-rows: 1
   :widths: 18 15 67

   * - key
     - default
     - meaning
   * - ``type``
     - required
     - ``"scalar"``.
   * - ``name``
     - required
     - The name components write in their ``typename``. It has to be distinct from every other
       type of the project.
   * - ``description``
     - ``""``
     - Free text saying what the type *is*: documentation for the reader of this file. The
       editor's hover shows it, and no generated file carries it, a scalar type having no
       typedef.
   * - ``datatype``
     - required
     - The storage, as one of the base datatypes.
   * - ``unit``
     - ``""``
     - The physical unit, as free text: ``rpm``, ``degC``, ``%``.
   * - ``conversion``
     - required
     - How the stored number maps to the physical one; see :doc:`conversions`. Required
       even when it is the identity, because fixing what a value means is the one job a
       scalar type has, and the identity is part of the answer rather than a silence to
       interpret. A scalar type may be a string, in which case the declarations and members
       naming it state the length.
   * - ``limits``
     - derived
     - ``min`` and ``max`` in physical units, derived from the datatype and the conversion when
       left out.

A scalar type is agreement by naming rather than by copying. Without one, three components
consuming an engine speed each write out the datatype, the unit, the scaling and the limits,
and DDD's job is to notice when one of the three is wrong. If all three say ``Speed_t`` instead,
there is nothing left for them to disagree about - which is a check turned into a construction,
and the reason the four keys above are exactly the ones a scalar type fixes. It is also a
check given up: with one description there is no second one for ``ddd check`` to find
different, so a rescale of the type is one edit that no reader's description shows, and it
changes no generated header but the one the example templates give a scale macro. A project
that wants a disagreement reported restates the definition instead; :doc:`../concept` sets
the two against each other. ``kind``,
``dimensions``, ``init``, ``volatile`` and the ``a2l`` block stay on the variable, because they
are properties of one object rather than of the type: two measurements of one type may well
differ in whether an interrupt writes one of them.

Naming a type and then restating what it fixes is an error rather than an override, so the
question "where is this unit written down" keeps one answer. The rule is the same on a member
of a structure as on the definition of a variable, because the confusion it prevents is the
same one:

.. code-block:: text

   $ ddd check project.ddd.json
   sensing.ddd.json#component.interface[0].definition: error[schema]: 'Temperature_t' is a declared type and already fixes what this value means, so 'limits' may not be stated here as well (got: {"name": "Inlet", "kind": "measurement", "typename": "Tem...)
   types.ddd.json#types[1].members[0]: error[schema]: 'Temperature_t' is a declared type and already fixes what this value means, so 'unit' may not be stated here as well (got: {"name": "value", "member": "value", "typename": "Tempera...)
   2 errors

A ``conversion`` or ``limits`` written ``null`` restates nothing: a key that may be ``null`` and
is written so counts as left out. A ``unit`` may not be ``null``, and an empty one is a value,
which is refused here as well.

The ``datatype`` of a scalar type is a base datatype and not another declared name, so a scalar
type cannot be defined in terms of a second one. A chain of names would have to be resolved,
could form a cycle, and buys nothing that a reader of the single entry could not already see.

A scalar type is a name for a meaning and not for a storage class, so it is not spelled out as
a c typedef: a member or a variable of ``Temperature_t`` is declared ``uint16_t``, and the unit,
the scaling and the limits travel to the a2l, which is where they are read. Nothing in the
generated c would ever consult the name, and a typedef per scalar type would put an identifier
into the c namespace for no reader to use.

Structures
----------

A ``struct`` entry carries ``members``, at least one, and their order is the order the generated
c declares them in. Every member states which shape it has, in the ``member`` key:

.. list-table::
   :header-rows: 1
   :widths: 12 88

   * - ``member``
     - what it is
   * - ``value``
     - a base ``datatype`` or a declared ``typename``, optionally an array through
       ``dimensions``. The ordinary case, and the one that nests a structure: a member whose
       ``typename`` names a structure *is* that structure, laid out inside this one.
   * - ``bits``
     - a base ``datatype`` and a width in ``bits``: a c bitfield. Consecutive bit members
       share a storage unit. It reaches the a2l, with a ``BIT_MASK``, in a run given the linked
       image (``--image``) and in no other.

Each shape permits exactly the keys it needs and refuses the rest, and the refusal is worth
more than it looks. ``bits`` together with ``dimensions`` has no single meaning, since an array
of bitfields is not something c can express, so accepting the pair and quietly ignoring one
half would put a structure in the generated c that the description does not describe. A
forgotten ``bits`` is the same problem in the other direction: it would turn a one bit flag
into a full width member and move every offset after it.

.. code-block:: text

   $ ddd check project.ddd.json
   types.ddd.json#types[0].members[0]: error[schema]: a 'bits' member needs a 'bits' (got: {"name": "ready", "member": "bits", "datatype": "uint16",...)
   types.ddd.json#types[0].members[1]: error[schema]: a 'value' member has no 'bits' (got: {"name": "history", "member": "value", "datatype": "uint1...)
   2 errors

A member says what its bytes *mean* as well as where they are, because once a structure is
flattened into the a2l each member is an object like any other and needs a unit and a range.
So a member carries ``unit``, ``conversion``, ``limits`` and an ``a2l`` block of its own, or
names a scalar type that fixes them, and never both. Which of the two to reach for is a
question of whether the answer is shared: a unit written on a member says it for that member of
that structure, and a ``Temperature_t`` says it once for everything in the project that names
it. The ``a2l`` block sits on the member rather than on the structure because that is the
granularity the file ends up with - keeping one member out of the a2l, or giving one member a
display format, is a decision about that member alone. A member that holds a value, a ``bits``
one among them, is a *leaf* of every structure it sits in, directly or further down, and a
member of an external type is none. On a member that names a structure the ``a2l`` block shapes
every record below it: ``export: false`` keeps the whole subtree out of the a2l in every
instance of the type, and nothing deeper brings a leaf back, an inner ``export: true``
included; ``format`` reaches each leaf below it, but not a string; and a ``display_identifier``
stands for that member's own segment of the path of each record below it, so ``V[1].j.b`` with
``j`` displayed ``J`` is displayed ``V[1].J.b``, and the identifiers of several members
compose: ``V.J[0].Inner.x`` for ``j`` displayed ``J`` and ``n`` below it ``Inner``. A deeper
member that states its own ``format`` wins for its own subtree. A leaf's own
``display_identifier``, on a member that names no structure, is written as stated and not
composed into a path, so the elements of an array of structures share it. Each identifier a
member states is held as a name is, at the member that states it: ``a2l-keyword`` for a
keyword, and ``a2l-unrepresentable`` past ``MAX_PARTIAL_IDENT``, or, for the composed
identifier, past ``MAX_IDENT``. A member kept out of the a2l by ``export: false``, or below a
member that is, is held for none of them. Two members displayed alike give records alike, and
DDD does not warn of it, as it does not of two leaves so displayed. A member under a string
conversion, its own or its type's, is a ``value`` member of exactly one dimension, and states
no unit, limits or format, as a definition would not.

What a member does not say
~~~~~~~~~~~~~~~~~~~~~~~~~~

A member states no ``kind``, and that is the scope of ``const`` rather than an oversight.
Whether an object is measured or calibrated decides whether the generated definition is
``const``, and ``const`` qualifies a whole c object - there is no way to make half a structure
constant. The *declaration* therefore decides, once, for all the members at once, and a
structure whose members are half measured and half calibrated is not something this file can
express rather than something DDD has to report afterwards. A component that needs both writes
two structures, which is what ``examples/structures`` does with ``Sensor_t`` for what the
software measures and ``SensorCal_t`` for what the calibration tool may change.

A member states no ``init`` and no ``volatile`` for the same kind of reason: both belong to a
variable rather than to a type. Two variables of one structure may perfectly well start at
different values, so the initial value is written where the variable is. And ``volatile`` is
answered by the object that has an address, which a structured variable is however many members
it has: it answers once, in its own declaration, and the answer covers the whole of it. A
types file describes a layout and not a variable, so there is nothing in it for either key to
belong to.

Bitfields
~~~~~~~~~

A bitfield has to fit its storage and has to sit in an integer. Seventeen bits do not fit a
``uint16``, and c allows a bitfield only in an integer type, so ``float32``, ``boolean`` and a
declared type are all refused - a scalar type would in any case bring limits that the width
contradicts:

.. code-block:: text

   $ ddd check project.ddd.json
   types.ddd.json#types[0].members[0]: error[schema]: a bitfield of 17 bits does not fit in 'uint16', which holds 16 (got: {"name": "wide", "member": "bits", "datatype": "uint16", ...)
   types.ddd.json#types[0].members[1]: error[schema]: a bitfield needs an integer datatype, got 'float32'; only an integer can carry one in c (got: {"name": "counted", "member": "bits", "datatype": "float3...)
   types.ddd.json#types[0].members[2]: error[schema]: a 'bits' member has no 'dimensions' (got: {"name": "flags", "member": "bits", "datatype": "uint8", ...)
   3 errors

The limits of a bitfield are derived from its **width** and not from the datatype carrying it.
A two bit ``mode`` offered to a calibration tool as ``0 .. 65535`` is worse than no limits at
all, because the tool then lets somebody enter a value the field cannot store and the software
reads back something else. ``faultCount`` in the example is four bits wide inside a ``uint16``
and comes out ``0 .. 15``; a signed field spends one bit on the sign, so a ``sint8 : 4`` runs
``-8 .. 7``. Stated ``limits`` win over the derivation, as everywhere else.

A ``bits`` member gives a width and no position, and that too is deliberate. C leaves the
allocation order within a storage unit implementation defined: whether ``ready : 1`` lands in
the least or the most significant bit is a property of the compiler and the target, not of the
description. Stating a position here would be stating something DDD cannot honour.

The position the a2l needs is therefore read back from the build. With ``--image``, a bitfield
becomes a record of its own, at the word of its datatype's size that holds the field, with a
``BIT_MASK`` of the field's bits in that word, the image's byte order deciding where they sit; a
signed field of a measurement adds a ``BIT_OPERATION`` that sign extends it, and a signed field of
a parameter is left out, which ``ddd check`` says as ``a2l-unrepresentable``, since a
``CHARACTERISTIC`` has no ``BIT_OPERATION`` to sign extend the field with. A run without the image, with a map or with no address
source, leaves every bitfield out of the a2l and says so, as ``bitfield-left-out``. The record is
shown on :doc:`the page on the a2l </a2l>`.

Member order is significant
~~~~~~~~~~~~~~~~~~~~~~~~~~~

The members are laid out in the order the file lists them, because that is the order the
generated c declares them in and therefore the order the compiler lays out. Reordering the
members of a structure that has already been delivered moves every address after the change,
and nothing in the description changes value or name, so before the next build measures the
move it shows in the diff of the json and in ``ddd compare`` against the delivered dictionary,
which reports it at each variable whose layout holds the structure
(:doc:`../comparing_deliveries`).

Where the members sit is not stated here
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A structure's members have offsets, and those follow from the target's alignment rules and from
whatever packing the build applies - which means the honest source for them is the build
itself and not a model of it. DDD reads the real layout back out of the compiled result rather
than predicting it, on exactly the principle that already applies to addresses: ``ddd generate``
writes ``0x00000000`` into the a2l until a build tells it otherwise: ``--image`` reads the
answer out of the linked image's debug information, member offsets included, and
``--address-map`` takes it keyed on the access path of each member. A predicted offset would be
indistinguishable from a measured one and wrong on the first target whose alignment differs.

External types
--------------

An ``external`` entry names a c type that DDD does not declare - a driver's status word, an
operating system's handle - together with the header that defines it. The point is precisely
that there is no second definition: the vendor's header already owns the layout, and a copy of
it in the description would drift.

.. code-block:: json

   {
     "type": "external",
     "name": "DriverStatus_t",
     "description": "The raw state of the vendor's sensor driver, as its own header defines it",
     "header": "driver_status.h"
   }

``header`` is spelled exactly the way the generated inclusion writes it: ``my_driver.h`` for
the quoted form, ``<os_types.h>`` for the angle form, a subdirectory path such as
``drivers/status.h`` in either. The ``name`` follows the rules of every declared type - it
cannot spell a base datatype, it shares the project wide namespace, and ``duplicate-type`` and
``name-collision`` reach it unchanged - but one: ``reserved-identifier`` refuses it only as a c
keyword. The header declares the name, and DDD declares nothing of it, so an entry may name
``size_t`` from ``<stddef.h>``, or a vendor's type whose name begins with two underscores.

Only a structure **member** may name an external type, and such a member is opaque storage: it
reaches the generated structure verbatim, may carry ``dimensions``, and states nothing about
meaning, because DDD does not check meaning it cannot see. ``unit``, ``conversion`` and
``limits`` are refused as on any member that names a declared type, and the ``a2l`` block is
refused too, because no a2l record exists for it to shape:

.. code-block:: text

   $ ddd check project.ddd.json
   types.ddd.json#types[1].members[0]: error[schema]: 'DriverStatus_t' is a declared type and already fixes what this value means, so 'unit' may not be stated here as well (got: {"name": "status", "member": "value", "typename": "Driver...)
   1 error

.. code-block:: text

   $ ddd check project.ddd.json
   types.ddd.json#types[1].members[0].a2l: error[schema]: member 'status' of structure 'Inlet_t' names the external type 'DriverStatus_t', which DDD cannot see into: the member reaches no a2l, so there is no record for the 'a2l' block to shape
   1 error

A whole *variable* of an external type is refused as ``type-kind``, for the reason the check
exists: DDD knows neither the layout nor the meaning, so a definition of one would be a
declaration the checks could say nothing about:

.. code-block:: text

   $ ddd check project.ddd.json
   sensing.ddd.json#component.interface[0].definition: error[type-kind]: 'DriverWord' is declared as 'DriverStatus_t', but that is an external type, whose layout and meaning DDD does not know; only a structure member may name one
       note: types.ddd.json#types[0]: declared here
   sensing.ddd.json#component.interface[0].definition.name: info[missing-id]: 'DriverWord' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   1 error, 1 info

DDD generates no typedef for an external type; what it generates is the include. The headers
of the external types in use reach ``ddd_types.h`` after the standard includes, deduplicated
and sorted by spelling, quoted or angled exactly as the entry spells them, so that a structure
whose member comes from a hand written header compiles without the template being edited.
``examples/structures`` declares ``DriverStatus_t`` and ships the little header beside the
project, and its generated types header opens like this:

.. code-block:: c

   #include <stdint.h>

   /* headers defining the external types */
   #include "driver_status.h"

Three consequences follow from the layout being unknown, and all three are silences rather
than findings. The member reaches **no a2l** - the format cannot describe storage whose
layout DDD does not know - as a ``bits`` member reaches none in a run without an image. A
structure containing such a member gets **no section-alignment estimate**, because the strictest of the *other*
members would be an estimate of part of the structure dressed up as the whole. And the member
contributes **no leaf**: it does not appear in ``ddd list`` or in the dictionary's
``leaves``, because there is no datatype, unit or range to compare; a delivery comparison
holds it by its type's name, its header and its dimensions alone, as part of the layout of each
variable that holds it. The dictionary still records the member itself, name, external type and header
included, so a generator consuming the dump never has to resolve the name a second time.

A variable of a declared type
-----------------------------

A component declares a structured variable by naming the structure: ``typename`` where a plain
declaration states its ``datatype``, and the scope, the kind, the description and ``volatile``
as in any other declaration:

.. code-block:: json

   {
     "scope": "output",
     "definition": {
       "name": "Inlet",
       "kind": "measurement",
       "description": "The inlet sensor as this ecu sees it",
       "typename": "Sensor_t",
       "volatile": true
     }
   }

The structures reach ``ddd_types.h``, each after every structure it nests, because c needs the
nested one complete first and a template has to be able to write them out in the order it is
given them. A member that names a scalar type is declared with that type's storage, a member
that names a structure is declared with the structure, and a member that names an external
type is declared with the external name verbatim, the include above making it compile:

.. code-block:: c

   /* Sample_t - One reading and the instant it was taken */
   typedef struct
   {
       uint16_t value; /**< The reading itself */
       uint32_t timestamp; /**< Milliseconds since the last reset */
   } Sample_t;

   /* Status_t - Flags packed into one word, as c bitfields */
   typedef struct
   {
       uint16_t ready : 1; /**< Set once the sensor has produced a first reading */
       uint16_t mode : 2; /**< Which of the three operating modes is active */
       uint16_t faultCount : 4; /**< Faults seen since the last reset, saturating */
   } Status_t;

   /* Sensor_t - Everything one sensor measures */
   typedef struct
   {
       Sample_t latest; /**< The most recent reading */
       Status_t status; /**< The flags of this sensor */
       DriverStatus_t driver; /**< Raw driver state, kept verbatim for the vendor's own diagnosis code */
       uint16_t history[8]; /**< The last eight readings, oldest first */
   } Sensor_t;

The variable itself is one c object, and the qualifiers are the ones any other declaration of
that kind and that ``volatile`` would get - which is the whole point of the kind belonging to
the declaration rather than to the members:

.. code-block:: c

   /** The inlet sensor as this ecu sees it */
   DDD_RETAIN volatile Sensor_t Inlet;
   /** What the calibration tool may change about the inlet sensor */
   DDD_RETAIN const volatile SensorCal_t InletCal;

A source reaches each member by its access path, as ``Inlet.latest.value`` does below, and the
a2l names the leaf by the same path (see *Flattened into the a2l* below). This source is written by
hand, not generated. It reads a member of ``latest`` and, of ``status``, a bitfield and an
enumerator of the conversion of ``mode``; it builds against what ``examples/structures``
generates:

.. code-block:: c

   #include "Monitoring.h"

   uint16_t monitoring_reading(void)
   {
       if (Inlet.status.ready && Inlet.status.mode == MODE_RUNNING) {
           return Inlet.latest.value;
       }
       return (uint16_t)Inlet.status.faultCount;
   }

Flattened into the a2l
~~~~~~~~~~~~~~~~~~~~~~

A structure does not become an a2l structure. It is flattened into one ordinary object per
member, named by the c expression that reads that member, so that the a2l, the generated c and
a map file all spell one thing one way. The reasoning is on the
:doc:`developer documentation </developer_documentation>` page and is not a matter of taste:
ASAP2 has a typedef family for the native form, and the calibration tools this project targets
load a file that uses it without a warning and then display nothing for it.

.. code-block:: text

   /begin MEASUREMENT Inlet.latest.value "The reading itself"
     UWORD CM_LIN_DEGC 0 0 -40 150
     ECU_ADDRESS 0x00000000
     SYMBOL_LINK "Inlet.latest.value" 0
   /end MEASUREMENT

``SYMBOL_LINK`` is shown as it is written before the link and with an address map: the member's
path at offset ``0``, which names no symbol a linker map holds. With ``--image`` it names the
variable's own symbol, ``Inlet``, and the member's offset from it in bytes, as ASAP2 defines
the record, and the same holds for the two records below. The limits ``-40 150`` and the
``CM_LIN_DEGC`` come from ``Temperature_t``, which the member names and the enclosing structure
never repeats. Each leaf also joins the ``GROUP`` of the component that declares the variable,
so a structured variable is not a hole in that component's measurement list.

An array is treated differently depending on what it is an array of, and the difference is
whether one record can honestly describe the whole of it. An array of **values** stays one
object with a ``MATRIX_DIM``, because its elements are consecutive and one address plus a shape
says where all of them are:

.. code-block:: text

   /begin MEASUREMENT Inlet.history "The last eight readings, oldest first"
     UWORD CM_LIN_DEGC 0 0 -40 150
     ECU_ADDRESS 0x00000000
     SYMBOL_LINK "Inlet.history" 0
     MATRIX_DIM 8 1 1
   /end MEASUREMENT

An array of **structures** contributes one set of leaves per element - ``Inlet.cell[0].raw``,
``Inlet.cell[1].raw`` and so on - because the members of ``cell[0]`` and ``cell[1]`` sit a whole
structure apart and no single record describes both at once. The same holds for a variable whose
own ``dimensions`` make it an array of structures.

Calibration members go the same way, as ``CHARACTERISTIC`` rather than ``MEASUREMENT``, since
the kind is the variable's and every leaf of one variable has it:

.. code-block:: text

   /begin CHARACTERISTIC InletCal.warnLimit "Reading above which the sensor reports a fault"
     VALUE 0x00000000 RL_VALUES_UWORD 0 CM_LIN_DEGC -40 150
     SYMBOL_LINK "InletCal.warnLimit" 0
   /end CHARACTERISTIC

.. note::
   A ``bits`` member reaches the a2l only in a run given the linked image. ``&s.ready`` does not
   compile, so nothing but the image's debug information can report where that member is, and a
   ``SYMBOL_LINK`` carries a byte offset with nowhere to put a bit position: leaving the mask out
   would claim the whole word, and writing zero would claim nothing. Both are wrong answers
   dressed up as output, so a run without the image leaves the member out and says so, as
   ``bitfield-left-out``, where a run with it writes the member's record with its ``BIT_MASK``
   (:doc:`/a2l`). Everything else about it is generated as usual - the c declaration, the width,
   the limits derived from that width - and ``Status_t`` in the example is therefore fully
   described in ``ddd_types.h`` and absent from ``StructuredDevice.a2l``, which is written without
   an image. A member of an external type reaches no a2l in any run, for a reason one step
   earlier: the format cannot describe storage whose layout DDD does not know.

Checks over the types
---------------------

Four of the checks below are about types alone, and ``reserved-identifier`` and
``name-collision`` hold the names of variables and enums as well. All six are errors by default.

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - check
     - what it means
   * - ``duplicate-type``
     - two files declare a type of the same name. Which of two layouts, or of two units, the
       generated c would get is not something an include order should decide, so the
       declaration whose file's path sorts later by code point is refused rather than allowed
       to win, whichever is read first.
   * - ``unknown-type``
     - a ``typename`` names no type any file of the project declares,
       whether it is written on a member or on a declaration. It is refused rather than skipped:
       a member of unknown size makes every offset after it wrong, and wrong offsets are
       addresses that point at the wrong bytes without anything looking broken.
   * - ``type-kind``
     - a declared type is used where its shape does not fit - a structure named by a ``curve``,
       a ``map``, an ``axis`` or a ``value_block``, all of which refer to other objects or are
       an array of one datatype, a structured declaration carrying an ``init``, since the
       initial value of a structure is written by the code that starts it, or a declaration
       naming an external type, which only a structure member may do.
   * - ``type-cycle``
     - structures nest each other, directly or through others. A structure that contains itself
       has no size at all, and the finding names the chain because that says which member to
       remove.
   * - ``reserved-identifier``
     - a type name is a c keyword, is declared by one of the headers the generated code
       includes, starts with two underscores or with one underscore and a capital letter, or
       holds a double underscore, which DDD keeps for the names it generates. A structure
       becomes a typedef in ``ddd_types.h``, at file scope, so the rule on the names of
       variables and enums applies to it unchanged: a name starting with an underscore, or
       a name of the C library such as ``time``, is refused too. A scalar type is no typedef,
       so it is held to the rest alone. An external type's name is refused only as a keyword,
       its header declaring it.
   * - ``name-collision``
     - a type name and a variable name are the same. The shipped types header makes a
       structure's name a typedef name, and an external type's header declares its own, which
       C keeps at file scope in the same namespace as the variables, so ``uint16_t Sample_t;``
       beside ``typedef struct { ... } Sample_t;`` is a redeclaration rather than two things.
       No generated file holds a scalar type's name, and a variable of its name is refused by
       a rule of DDD's own, which keeps a project's types in one namespace with its variables
       and its constants.

.. code-block:: text

   $ ddd check project.ddd.json
   types.ddd.json#types[0]: error[type-cycle]: structured datatypes nest each other: A_t -> B_t -> A_t
   types.ddd.json#types[2].members[0]: error[unknown-type]: member 'gone' names datatype 'Missing_t', which is neither a base datatype nor a type any file of this project declares
   2 errors

A cycle is reported once however many routes lead into it, and against the structure the cycle
closes on rather than whichever one the search happened to start from - a sound structure
nesting a recursive one reaches the same cycle, and keying the report on where the walk began
would report it once per route.

A chain that is deep rather than circular does end, but not within what DDD reads. A structure
nests at most 64 levels - one level per structure, so a structure whose members all hold values
is one and a member naming a scalar or an external type adds none - and a deeper one is
``schema``, reported at the innermost type that is already over the limit:

.. code-block:: text

   $ ddd check project.ddd.json   # a chain of sixty five structures, each nesting the one before it: T65_t holds T64_t
   types.ddd.json#types[64]: error[schema]: structure 'T65_t' nests 65 levels deep; DDD reads at most 64
   1 error

Every structure nesting that one is over the limit for the same reason, so this is one finding
rather than one per level, and a declaration naming any of them is dropped exactly as one
naming a recursive structure is.

A structure carries at most 100 000 leaves, and a variable that is an array of structures the
same in total - its elements times the leaves of one - because each is an entry of the
dictionary, and a record of the a2l too unless the a2l cannot describe it, as it cannot a ``bits``
member; a wider structure is ``schema`` at the innermost type already over the limit, a wider array
is ``schema`` at the ``dimensions`` of the declaration, and both are dropped the way a chain too
deep is.

A member's own shape is held to the caps of a declaration's - at most 64 dimensions and
10 000 000 elements - counted over the member alone and not over the variables of its
structure. A longer or a larger one is ``schema`` at the member's ``dimensions``, whether or
not anything declares a variable of the structure, and the structure is unusable, a
declaration naming it dropped as for a chain too deep. A structure that has no leaf, its
members opaque all the way down, adds nothing at any of its elements, and is not spread out,
whether a member nests it or a declaration names it.

``type-kind`` is reported against the declaration and not against the type, because the type is
usually perfectly good and the use made of it is not; the note points at the declaration of the
type so that both ends are on screen:

.. code-block:: text

   $ ddd check project.ddd.json
   sensing.ddd.json#component.interface[0].definition: error[type-kind]: 'History' is declared as the structure 'Sample_t', but the kind 'value_block' refers to other objects or is an array of one datatype, and a structure is neither; a structured object is 'measurement' or 'parameter'
       note: types.ddd.json#types[0]: declared here
   sensing.ddd.json#component.interface[1].definition: error[type-kind]: 'Preset' is declared as the structure 'Sample_t', but the initial value of a structure is written by the code that starts it
       note: types.ddd.json#types[0]: declared here
   sensing.ddd.json#component.interface[0].definition.name: info[missing-id]: 'History' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   sensing.ddd.json#component.interface[1].definition.name: info[missing-id]: 'Preset' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   2 errors, 2 infos

``duplicate-type`` and ``name-collision`` both name the other place, since the fix is to rename
one of the two and the author needs to see both before choosing which:

.. code-block:: text

   $ ddd check project.ddd.json
   types.ddd.json#types[0]: error[duplicate-type]: type 'Temperature_t' is already declared
       note: shared.ddd.json#types[0]: the declaration kept
       note: this declaration is dropped
   1 error

.. code-block:: text

   $ ddd check project.ddd.json
   sensing.ddd.json#component.interface[0].definition.name: error[name-collision]: 'Sample_t' is declared as a variable and is also the name of a structure; the shipped types header makes that a typedef name, which c keeps in the same namespace as the variable
       note: types.ddd.json#types[0]: type declared here
   types.ddd.json#types[1].name: error[reserved-identifier]: type name 'uint8_t' is reserved by the c language
   sensing.ddd.json#component.interface[0].definition.name: info[missing-id]: 'Sample_t' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   2 errors, 1 info
