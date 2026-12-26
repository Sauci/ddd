Conversions
===========

A ``uint16`` in an embedded image is sixteen bits and nothing more. Whether those bits are a
frequency in quarter hertz, a temperature in tenths of a degree with an offset, or the number
three standing for the word ``STATE_DEGRADED`` is a fact that lives outside the c code - in a
comment, in a header of magic constants, or in the memory of whoever wrote the driver. That
fact is what a calibration engineer needs in order to read the value at all, and what a
consuming component has to agree with in order to use it correctly, so DDD makes it part of
the definition:

.. code-block:: json

   { "kind": "identity" }
   { "kind": "linear", "factor": 0.25, "offset": -40.0 }
   { "kind": "enum", "name": "StateA_t", "enumerators": { "STATE_OFF": 0, "STATE_FAULT": 15 } }
   { "kind": "table", "interpolate": true, "points": [[0, -40], [1024, 25], [2048, 60]] }
   { "kind": "string" }

The conversion is the rule that maps the **raw** value - the number in the storage the target
allocates - to the **physical** value, the quantity the number stands for. It is what makes
the a2l show 23.5 degC where the image holds 235, and it is one of the attributes on which the
components sharing a variable have to agree: a rescaling that only one side knows about is the
failure that compiles, links, runs, and reports every value wrong by a constant factor.

``kind`` may be omitted when the shape of the object makes it unambiguous. An object with
``enumerators`` or a ``name`` is an enum, one with a ``factor`` or an ``offset`` is linear, one
with ``points`` or ``interpolate`` is a table, and one with none of them is the identity. That
is why ``{"factor": 0.001}`` is a complete conversion, and it is the form most of
``examples/demo/`` uses. Spelling ``kind`` out is never wrong and is worth doing wherever the
file is read more often than it is written. A string is the one kind that is always spelled
out: a conversion with no key of its own is the identity.

Every kind but the table, which has an example of its own below, is at work in that demo, and
``ddd list`` shows what each of them comes to: an initial value is printed raw, with the
reading its conversion gives it beside it - nothing for the identity of ``FlagA``, 800 Hz for
the linear conversion of ``ParameterA``, and the name ``STATE_OFF`` for the enum of ``StateA``
- and, for the string ``SoftwareLabel``, the quoted text itself, which is the raw value spelled
as the file spells it, with no reading to add.

.. code-block:: text

   $ ddd list examples/demo/demo.ddd.json
   VARIABLE          KIND         DATATYPE  UNIT  SHAPE   INIT               PRODUCER               CONSUMERS
   ...
   FlagA             measurement  boolean   -     -       0                  SensorHub              EventLogger
   ...
   ParameterA        parameter    uint16    Hz    -       3200 (= 800 Hz)    Controller (local)     -
   SoftwareLabel     value_block  uint8     -     [16]    "V1.2.3"           Controller (local)     -
   StateA            measurement  uint8     -     -       0 (= STATE_OFF)    Controller             UserInterface
   ...

identity
--------

``physical == raw``: the stored number *is* the quantity. It is stated like every other
conversion - a ``conversion`` is required wherever storage is named by ``datatype``, and
``{}`` is its shortest spelling - because raw equalling physical is an engineering claim
about the data, and a forgotten scaling on a fixed point value displays raw counts without
anything looking broken. Use it for counters, bit fields, flags, and for floating point
values that already carry the physical quantity.

``linear`` with ``factor`` 1 and ``offset`` 0 is *not* the identity: conversions compare as
written, so two components spelling the no-op the two ways disagree
(``definition-mismatch``), and the a2l carries what was written - a ``RAT_FUNC`` against an
``IDENTICAL``.

The identity is not the absence of a conversion, though, and the a2l shows the difference. An
object with no unit gets ``NO_COMPU_METHOD``, because there is genuinely nothing to say about
how to read it:

.. code-block:: text

   /begin MEASUREMENT FlagA "Boolean measurement"
     UBYTE NO_COMPU_METHOD 0 0 0 1
     ECU_ADDRESS 0x00000000
     SYMBOL_LINK "FlagA" 0
   /end MEASUREMENT

An object that *does* carry a unit gets a ``COMPU_METHOD`` of type ``IDENTICAL``, whose whole
content is that unit and a display format - so the calibration tool labels the axis of its
plot and the column of its list, which is the entire point of having written ``"unit":
"degC"`` in the first place:

.. code-block:: text

   /begin COMPU_METHOD CM_IDENT_DEGC "physical value in degC"
     IDENTICAL "%8.3" "degC"
   /end COMPU_METHOD

   /begin MEASUREMENT ValueC "Floating point measurement without a conversion"
     FLOAT32_IEEE CM_IDENT_DEGC 0 0 -50 90
     ECU_ADDRESS 0x00000000
     SYMBOL_LINK "ValueC" 0
   /end MEASUREMENT

linear
------

``physical = raw * factor + offset``. This is the scaling of a fixed point value: the reason an
integer datatype can carry a fractional quantity, and by far the most common conversion in a
real project. ``factor`` defaults to ``1.0`` and ``offset`` to ``0.0``, so
``{"factor": 0.25}`` and ``{"offset": -40}`` are both complete.

.. list-table::
   :header-rows: 1
   :widths: 20 15 65

   * - key
     - default
     - meaning
   * - ``factor``
     - ``1.0``
     - The resolution: how much physical quantity one count of the raw value is worth. May be
       negative; may not be zero.
   * - ``offset``
     - ``0.0``
     - The physical value that raw zero stands for.

A whole number written for either fits 64 bits, as every integer a description states does: a
larger one is refused where it is written, rather than read as the float nearest it, which is
a number its author did not write.

``factor`` must not be zero, and a file that says otherwise is refused when it is read:

.. code-block:: text

   $ ddd check zerofactor.ddd.json  # a component whose conversion states a factor of zero
   zerofactor.ddd.json#component.interface[0].definition.conversion: error[schema]: factor must not be zero (got: {"kind": "linear", "factor": 0})
   1 error

A factor of zero would map every raw value in the image onto the same physical value, which
makes the variable unreadable, and it has no inverse - the calibration tool going the other
way computes ``raw = (physical - offset) / factor`` and would divide by zero. Neither the c
code nor the a2l could be generated meaningfully, so the value is rejected at the source
rather than producing an output that fails somewhere downstream.

What the a2l looks like
~~~~~~~~~~~~~~~~~~~~~~~

A linear conversion becomes a ``COMPU_METHOD`` of type ``RAT_FUNC``. Its ``COEFFS`` look
inverted at first sight, and they are: ASAP2 defines the rational function as a mapping from
the **physical** value to the raw one, ``f(x) = (a·x² + b·x + c) / (d·x² + e·x + f)``, so the
six coefficients ``0 1 -offset 0 0 factor`` spell out ``raw = (physical - offset) / factor``,
which is DDD's rule read backwards. The description string above the coefficients carries the
rule in the readable direction:

.. code-block:: text

   /begin COMPU_METHOD CM_LIN_DEGC "phys = raw * 0.1 + 0"
     RAT_FUNC "%8.3" "degC"
     COEFFS 0 1 0 0 0 0.1
   /end COMPU_METHOD

   /begin MEASUREMENT ValueF "Signed measurement with a fixed point conversion"
     SWORD CM_LIN_DEGC 0 0 -40 150
     ECU_ADDRESS 0x00000000
     SYMBOL_LINK "ValueF" 0
   /end MEASUREMENT

With a non-zero offset the sign becomes visible. A conversion of ``factor 0.5, offset -40``
produces ``COEFFS 0 1 40 0 0 0.5`` - the offset negated, exactly as the inverted reading
requires.

enum
----

Some values are not measured but named: a state machine, a fault code, an operating mode. An
enum conversion is a verbal conversion table - the raw value *is* the physical value, and what
the conversion adds is a name for each of them. It requires an integer datatype, since a state
machine cannot be in state 2.5 and no calibration tool would know what to display for it:

.. code-block:: text

   $ ddd check enumfloat.ddd.json  # an enum conversion on a float32 object
   enumfloat.ddd.json#component.interface[0].definition: error[schema]: enum conversion 'E_t' requires an integer datatype, got 'float32' (got: {"name": "EnumOnFloat", "datatype": "float32", "conversio...)
   1 error

.. list-table::
   :header-rows: 1
   :widths: 22 15 63

   * - key
     - default
     - meaning
   * - ``name``
     - required
     - The name of the generated c type. It is shared across the project: two objects with the
       same enum name are the same enumeration and must agree.
   * - ``enumerators``
     - required
     - The named values, at least one, in either of the two spellings below. Names have to be
       unique within the enum.

Two spellings
~~~~~~~~~~~~~

The short one is a plain json object mapping each name to its value. It is the form to use
when the names speak for themselves, and it keeps a twenty-entry fault code list readable:

.. code-block:: json

   {
     "name": "Mode",
     "kind": "measurement",
     "description": "Short form",
     "datatype": "uint8",
     "conversion": {
       "kind": "enum",
       "name": "Mode_t",
       "enumerators": { "MODE_OFF": 0, "MODE_RUN": 1, "MODE_FAULT": 15 }
     },
     "volatile": false
   }

The long one is a list of objects, which costs more lines and buys a ``description`` per
enumerator - the sentence that explains what the state actually means to somebody who did not
write the state machine:

.. code-block:: json

   {
     "name": "Level",
     "kind": "measurement",
     "description": "Long form",
     "datatype": "uint8",
     "conversion": {
       "name": "Level_t",
       "enumerators": [
         { "name": "LEVEL_LOW",  "value": 0, "description": "below the working range" },
         { "name": "LEVEL_OK",   "value": 1, "description": "inside the working range" },
         { "name": "LEVEL_HIGH", "value": 2, "description": "above the working range" }
       ]
     },
     "volatile": false
   }

The two are the same thing to DDD - the short form is expanded into the long one with empty
descriptions - so a project can start with the short spelling and grow into the long one
where it turns out to be worth the space. Note that the conversion of the second example above
omits its ``kind``: a conversion carrying ``enumerators`` cannot be anything else. The
``kind`` next to the name of the object is the other one - what sort of data object this is -
and that one is always stated.

What it generates
~~~~~~~~~~~~~~~~~

In c, each distinct enum reaches the templates as one entry of ``model.enums``, and the
example templates turn it into one ``typedef enum`` with the descriptions as comments on the
enumerators. The variable itself keeps its declared datatype, so the storage is exactly the
``uint8`` that was asked for rather than whatever width the compiler would pick for an enum;
the generated type is there for the application code to use for the constants and in its
switch statements.

.. code-block:: c

   /* Level_t */
   typedef enum
   {
       LEVEL_LOW = 0, /**< below the working range */
       LEVEL_OK = 1, /**< inside the working range */
       LEVEL_HIGH = 2 /**< above the working range */
   } Level_t;

   /* Mode_t */
   typedef enum
   {
       MODE_OFF = 0,
       MODE_RUN = 1,
       MODE_FAULT = 15
   } Mode_t;

In the a2l, the enum becomes a ``COMPU_VTAB`` holding the table and a ``COMPU_METHOD`` of type
``TAB_VERB`` pointing at it, so the calibration tool shows the name and not the number:

.. code-block:: text

   /begin COMPU_VTAB VTAB_Mode_t "values of Mode_t" TAB_VERB 3
     0 "MODE_OFF"
     1 "MODE_RUN"
     15 "MODE_FAULT"
   /end COMPU_VTAB

   /begin COMPU_METHOD CM_Mode_t "verbal conversion for Mode_t"
     TAB_VERB "%8.0" ""
     COMPU_TAB_REF VTAB_Mode_t
   /end COMPU_METHOD

One name, one enumeration
~~~~~~~~~~~~~~~~~~~~~~~~~

Because the enum name becomes a c type name shared by the whole project, two components using
that name for two different sets of values is an error, and the finding prints both sets so
that the difference does not have to be hunted for:

.. code-block:: text

   $ ddd check project.ddd.json  # two components defining 'State_t' differently
   b.ddd.json#component.interface[0].definition.conversion: error[enum-conflict]: enum 'State_t' is defined with different enumerators
       note: here: STATE_OFF=0, STATE_ON=2
       note: a.ddd.json#component.interface[0].definition.conversion: first defined as: STATE_OFF=0, STATE_ON=1
   a.ddd.json#component.interface[0].definition.name: info[missing-id]: 'ModeA' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   b.ddd.json#component.interface[0].definition.name: info[missing-id]: 'ModeB' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   1 error, 2 infos

A project that relaxes the check still has one ``State_t``, the first one met: a declared type's
before a component's, the types in the order of their names by code point and the components in the
order they are included. Here that is ``a.ddd.json``'s, so ``STATE_ON`` is 1 in the types header, in
the a2l's table and in the dictionary, and ``ModeB`` is offered 0 to 1. Were it to start at 2, the
``STATE_ON`` of its own file, that would be ``init-outside-limits``. The code of the component that
wrote 2 is compiled against that header and gets the 1, which is why the check is an error.

Two components declaring the **same** set of values are fine, and only one entry reaches the
templates for them. Where they differ only in how well they are documented, the better
documented spelling is the one that reaches the generated code - so a consumer that spelled
the enum out with descriptions improves the header for everybody, and a producer that used the
short form loses nothing:

.. code-block:: c

   typedef enum
   {
       STATE_OFF = 0, /**< powered but idle */
       STATE_ON = 1 /**< running */
   } State_t;

Two further things are checked. Every enumerator has to fit into the datatype of the object,
which is an error, since the constant would otherwise be truncated silently:

.. code-block:: text

   $ ddd check dupenum.ddd.json  # an enumerator too large for its datatype, and two sharing a value
   dupenum.ddd.json#component.interface[1].definition.conversion: error[init-invalid]: enumerator(s) N_A=200 of enum 'N_t' do not fit into sint8
   dupenum.ddd.json#component.interface[0].definition.conversion: warning[enum-duplicate-value]: enum 'M_t': M_A, M_B all have the value 1
   dupenum.ddd.json#component.interface[0].definition.name: info[missing-id]: 'M' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   dupenum.ddd.json#component.interface[1].definition.name: info[missing-id]: 'N' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   1 error, 1 warning, 2 infos

And two enumerators sharing a value is a warning rather than an error, because it is legal c
and occasionally intended - an alias for a state that has been renamed - but it makes the a2l
table ambiguous, since the calibration tool has two names to choose from for the same reading.

table
-----

Some quantities follow no factor and offset: the temperature a thermistor measures, the flow
through a sensor, the speed each relay setting of a fan gives. A table conversion lists raw
values beside the physical ones they stand for. ``thermistor.ddd.json`` is a component with
two of them, one that is read between its points and one that is not:

.. code-block:: json

   {
     "component": {
       "name": "Cooling",
       "interface": [
         {
           "scope": "local",
           "definition": {
             "name": "CoolantTemp",
             "id": "79hj74psq7g8",
             "kind": "measurement",
             "description": "Coolant temperature, read from a thermistor",
             "datatype": "uint16",
             "unit": "degC",
             "conversion": {
               "interpolate": true,
               "default": -40,
               "points": [[0, -40], [1024, 25], [2048, 60], [4095, 150]]
             },
             "init": 512,
             "volatile": false
           }
         },
         {
           "scope": "local",
           "definition": {
             "name": "FanSetting",
             "id": "vm3jyp5yz2rs",
             "kind": "parameter",
             "description": "Relays that drive the fan, one setting for each speed",
             "datatype": "uint8",
             "unit": "rpm",
             "conversion": {
               "interpolate": false,
               "points": [[0, 0], [1, 1200], [2, 1800], [4, 2600]]
             },
             "init": 2,
             "volatile": false
           }
         }
       ]
     }
   }

.. list-table::
   :header-rows: 1
   :widths: 22 15 63

   * - key
     - default
     - meaning
   * - ``points``
     - required
     - The points of the table, each a raw value and the physical value it stands for. The raw
       values rise strictly from one point to the next. One point is enough where the table
       does not interpolate, two where it does, and 65,535 are the most the a2l can count.
   * - ``interpolate``
     - required
     - ``true`` reads a raw value between two points on the line through them. ``false`` reads
       the points alone, and takes an integer datatype, as an enum does. The points do not say
       which of the two is meant, so the key has no default.
   * - ``default``
     - none
     - The physical value a calibration tool shows for a raw value the table does not cover.

What a table reads
~~~~~~~~~~~~~~~~~~

``ddd list`` states what an initial value reads, as it does under every other conversion:

.. code-block:: text

   $ ddd list thermistor.ddd.json
   VARIABLE     KIND         DATATYPE  UNIT  SHAPE  INIT               PRODUCER         CONSUMERS
   CoolantTemp  measurement  uint16    degC  -      512 (= -7.5 degC)  Cooling (local)  -
   FanSetting   parameter    uint8     rpm   -      2 (= 1800 rpm)     Cooling (local)  -

512 is half way between the first two points of ``CoolantTemp``, so it reads half way between
-40 and 25. For ``FanSetting``, 2 reads 1800 because a point says so, and 3 reads nothing. A
table does not cover such a value, nor one before its first point or after its last: no line is
carried on past the points. There the ``default`` is shown, by a calibration tool and by
``ddd list``, where the table states one.

What is checked
~~~~~~~~~~~~~~~

Every raw value of a table has to be one the storage holds, as every enumerator of an enum has
to (``init-invalid``). An ``init`` the table does not cover is ``init-outside-limits``, a
warning, whether or not the table states a ``default``: the ``default`` is what a tool shows for
a value it cannot read, not what the value means.

The table of a calibration object is read the other way as well, since a calibration tool turns
the value entered for a parameter into the raw one it writes. One physical value then has to
come from one raw value: the physical values rise or fall throughout where the table
interpolates, and differ from each other where it does not. In ``fan.ddd.json``, two settings
give one speed:

.. code-block:: json

   {
     "component": {
       "name": "Cooling",
       "interface": [
         {
           "scope": "local",
           "definition": {
             "name": "FanSetting",
             "id": "vm3jyp5yz2rs",
             "kind": "parameter",
             "datatype": "uint8",
             "unit": "rpm",
             "conversion": {
               "interpolate": false,
               "points": [[0, 0], [1, 1200], [2, 1800], [3, 1800]]
             },
             "volatile": false
           }
         }
       ]
     }
   }

.. code-block:: text

   $ ddd check fan.ddd.json
   fan.ddd.json#component.interface[0].definition.conversion: error[table-not-invertible]: a calibration tool cannot turn a value entered for 'FanSetting' back into one raw value: the physical values of its conversion table must differ, and points[2] and points[3] both state 1800
   1 error

A measurement is only read, so any table does for one. ``-W table-not-invertible=warning``
relaxes the check, for a project that knows which raw value its calibration tool picks.

What a table generates
~~~~~~~~~~~~~~~~~~~~~~

In c, nothing: ``CoolantTemp`` is the ``uint16_t`` it would be under any conversion, and how the
software reads the table is its own. A project that wants the points in its c writes them from
``.conversion.points`` in a template of its own (:doc:`../templates`). In the a2l a table is a
``COMPU_TAB``, which a ``COMPU_METHOD`` of type ``TAB_INTP`` or ``TAB_NOINTP`` leads to; the
:doc:`a2l page <../a2l>` shows the two.

string
------

Some byte arrays are not numbers at all: a software label, a vehicle identification number, a
part number in calibration memory, the name of the current state written into RAM for a
display. A string conversion says so. The storage stays what it is - a ``uint8`` or ``sint8``
array of one dimension, its length in bytes - and the conversion says the bytes are read as
text, one character per byte, which is what a consumer has to agree with to read them at all.

.. code-block:: json

   {
     "name": "SoftwareLabel",
     "kind": "value_block",
     "description": "Software label of the controller, as text",
     "datatype": "uint8",
     "conversion": { "kind": "string" },
     "dimensions": [16],
     "init": "V1.2.3",
     "volatile": false
   }

``kind`` is always written for a string, since the conversion has no key of its own to be
recognised by, and ``{}`` is the identity. Four rules hold wherever a string is stated - on a
definition, on a :doc:`structure member <types>` or on a scalar type - and a file breaking one
is refused when it is read:

* the datatype is ``uint8`` or ``sint8``, one byte per character;
* the shape is exactly one dimension, so the kind is ``measurement`` or ``value_block``, and
  a member is a ``value`` member with one dimension; an array of strings is written as an
  array of structures with a string member, because the a2l format has no string arrays;
* no ``unit``, no ``limits`` and, where the ``a2l`` block exists, no ``a2l.format``: text has
  none of them, and the limits of a string are the byte range of its datatype;
* a scalar type may be a string, and the declarations and members naming it state the
  length.

The ``init`` of a string may be written as text: printable ASCII, and shorter than the
dimension so that the terminating zero fits - a string that exactly fills its array is legal
c and refused by C++, and nobody reading the generated file can tell that the terminator is
missing. The integer and list spellings stay available, the list being how a fixed width field
without a terminator is written. In c the text becomes a string literal and the compiler fills
the rest of the array with zero:

.. code-block:: c

   /** Software label of the controller, as text (calibration value block) */
   DDD_RETAIN const uint8_t SoftwareLabel[16] = "V1.2.3";

In the a2l a calibration string is a ``CHARACTERISTIC`` of type ``ASCII``, the form Vector's
own files use, over the ordinary record layout of its datatype, with no compu method and the
length as a ``NUMBER``:

.. code-block:: text

   /begin CHARACTERISTIC SoftwareLabel "Software label of the controller, as text"
     ASCII 0x00000000 RL_VALUES_UBYTE 0 NO_COMPU_METHOD 0 255
     SYMBOL_LINK "SoftwareLabel" 0
     NUMBER 16
   /end CHARACTERISTIC

A string *measurement* is a different matter, and the difference is the format's: no version
of ASAP2 has a string measurement, its datatypes being numbers only. DDD therefore describes
one as the byte array it is, with a ``MATRIX_DIM``, and adds an ``ANNOTATION`` - the
documented place for a note to the calibration engineer, which tools show in the object's
properties - so that nobody wonders why the tool shows numbers:

.. code-block:: text

   /begin MEASUREMENT StateName "Name of the current state, as text"
     UBYTE NO_COMPU_METHOD 0 0 0 255
     ECU_ADDRESS 0x00000000
     SYMBOL_LINK "StateName" 0
     MATRIX_DIM 16 1 1
     /begin ANNOTATION
       ANNOTATION_LABEL "string"
       /begin ANNOTATION_TEXT
         "16 bytes of text; ASAP2 1.6.1 has no string measurement, so the tool shows the bytes"
       /end ANNOTATION_TEXT
     /end ANNOTATION
   /end MEASUREMENT

No finding is raised for it: the author cannot change what the format lacks. Everything else
reads the string as text - the dictionary carries it, the generated c initialises it, and a
component that reads the bytes as numbers while another writes text is ``definition-mismatch``,
exactly as any other disagreement about a conversion.

Limits, and where they come from when nobody writes them
--------------------------------------------------------

``limits`` are physical and optional, and DDD always ends up with a pair, because an a2l object
without a range is not something a calibration tool can work with. When the definition gives
none, the limits are derived from the datatype and the conversion - the full raw range of the
storage, run through the conversion:

* **identity** - the raw range of the datatype, unchanged. A ``uint8`` gives 0 .. 255.
* **linear** - the conversion applied to both ends of the raw range. A ``uint8`` with
  ``factor 0.5, offset -40`` gives -40 .. 87.5.
* **enum** - the smallest and the largest enumerator value. The values in between do not have
  to be contiguous, and the range is about what the tool may display, not about what the
  storage could hold.
* **table** - the least and the greatest physical value of the points. The ``default`` stays out
  of them, since a tool shows it and never writes it.
* **string** - the byte range of the datatype, 0 .. 255 for a ``uint8``; nobody may state others.

The derivation can run past the largest float there is: a ``float64`` under any factor whose
magnitude is above 1 has no finite end. No a2l and no calibration tool can carry such a range,
so the pair is refused where it is written (``schema``) unless ``limits`` are stated beside it,
and those are then what the object resolves to: a ``float64`` in degF, under
``{"factor": 1.8, "offset": 32}``, states its limits.

A derived end holds the physical value of its raw count. A decimal factor has no exact binary
float, so the multiplication leaves a tail: 255 counts of ``0.03`` multiply out to
``7.6499999999999995``, and a calibration tool holding data to the limits it reads would then
refuse ``7.65`` - the value that very raw count stands for. An end within four units in the
last place of its twelve digit decimal is written as that decimal, ``7.65`` here, which may
sit up to those four units inward of the product: ``sint16`` under ``factor 0.1`` gives
``3276.7`` where the product is ``3276.7000000000003``. Any other end is the number itself, in
the fewest digits that read back as it: ``uint64`` under ``factor 1`` gives
``1.8446744073709552e+19``, and ``uint32`` under 2^-10 ``4194303.9990234375``, where twelve
digits would state a number short of the top count. Under the identity the ends are the raw
ends, so a ``float32`` stops at ``FLT_MAX``, ``3.4028234663852886e+38``. The end is what
reaches the a2l and the dumped dictionary. Limits **stated** by hand are never rounded; they
are compared against the derived range with a relative tolerance of 1e-11, taken of the
largest term of the sum that derived the end - the raw end times the factor, or the offset -
and of the limit, so a limit copied out of an a2l an earlier version wrote is not reported as
off the range, nor a limit of 0 that a raw end and an offset cancel to. The raw ends of an
integer datatype under the identity are the exception, and so are the ends of an enum's span,
its least and greatest enumerator, and those of a table, each stated by a point: nothing was
computed, so a limit is held to them exactly, and a ``uint32`` stating a ``max`` of 4294967296
is ``limits-out-of-range``.

A **negative factor swaps the two ends**, and DDD swaps them back: the conversion of the
smallest raw value is then the largest physical value, and limits with ``min`` above ``max``
would be rejected by the very validation that keeps hand-written limits sane. An ``sint8`` with
``factor -0.25, offset 10`` runs from raw -128, which is 42, down to raw 127, which is -21.75,
and the derived limits come out in the order a reader expects:

.. code-block:: json

   {
     "name": "Inverted",
     "kind": "measurement",
     "datatype": "sint8",
     "unit": "bar",
     "conversion": { "factor": -0.25, "offset": 10 },
     "volatile": false
   }

.. code-block:: text

   /begin COMPU_METHOD CM_LIN_BAR "phys = raw * -0.25 + 10"
     RAT_FUNC "%8.3" "bar"
     COEFFS 0 1 -10 0 0 -0.25
   /end COMPU_METHOD

   /begin MEASUREMENT Inverted "Inverted"
     SBYTE CM_LIN_BAR 0 0 -21.75 42
     ECU_ADDRESS 0x00000000
     SYMBOL_LINK "Inverted" 0
   /end MEASUREMENT

Derived limits are what most of ``examples/demo/`` relies on for its calibration data:
``CurveA`` is a ``uint16`` scaled by 0.01 and gets ``0 655.35``, ``CurveB`` is a ``uint8``
scaled by 0.5 and gets ``0 127.5``, ``MapA`` is an ``sint8`` scaled by 0.5 and gets
``-64 63.5``. Writing the limits out by hand is worth doing when the *intended* range is
narrower than what the storage can hold - ``ParameterA`` is a ``uint16`` scaled by 0.25 and
could reach 16383.75, but the project means it to stay between 500 and 1500 Hz, and only the
description file knows that.

.. warning::
   Explicit limits are checked against the range the storage can actually represent, but only
   as a warning: ``limits-out-of-range`` fires when a ``uint8`` scaled by 0.5 is given a
   maximum of 200, which is beyond the 127.5 it can reach. It is a warning because limits
   never reach the c compiler - they are a statement of intent about the data - but it is the
   finding that stops a calibration engineer from entering a value the software will silently
   wrap.

One compu method per conversion, unit and format
------------------------------------------------

Conversions are not written out once per object. Two objects with the same conversion **and**
the same unit share one ``COMPU_METHOD``, whatever their kind and whatever their datatype so
long as the two derive the same display format, so the a2l stays readable and the
calibration tool has one entry to configure rather than twenty identical ones. In the demo,
``ValueA``, ``AxisB``, ``CurveB`` and ``MapA`` all use
``CM_LIN_PCT`` - a measurement, an axis, a curve and a map, over two datatypes and one
conversion.

The unit is part of the identity because it is part of what the method says; the name is built
from it, which is why ``CM_LIN_HZ``, ``CM_LIN_DEGC`` and ``CM_LIN_V`` read the way they do. Two
different conversions in the same unit therefore want the same name, and the second gets a
numbered suffix - the demo scales one percentage by 0.5 and another by 0.1, and ends up with
``CM_LIN_PCT`` and ``CM_LIN_PCT_2``. The display format that goes with a method is derived from
the datatype and the conversion, ``%8.0`` where every physical value is whole and ``%8.3``
otherwise, and it is the third part of the key: an integer and a float object scaled the same
way in the same unit derive different formats and get a method each, with the same
coefficients and a numbered suffix. The format of a table does not depend on the datatype, so
every object under one table in one unit shares ``CM_TAB_<unit>`` and the points behind it,
``CTAB_<unit>``. A single object can override the format with its own
``a2l.format``, which is described with the :doc:`variable definition <variable_definition>`.
A string gets no method at all: it has no unit, and no method reads a byte as a character.
