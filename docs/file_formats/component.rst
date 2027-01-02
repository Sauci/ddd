Component description
=====================

A component description is the data interface of one software component, written down. It says
which global variables the component reads, which ones it writes and which ones it keeps to
itself, and it says everything about each of them that a c compiler and a calibration tool
need to know. It is written by the team that owns the component, it lives next to that
component's sources, and it is the only thing another team has to read in order to depend on
it.

The file that ends up being interesting is not this one on its own but this one next to all
the others: because every component states both what it produces and what it expects to
consume, DDD can compare the two sides of every shared variable and report a disagreement
before it becomes a field report. That comparison is what the :doc:`consistency checks
</consistency_checks>` do; this page describes what the file itself may contain.

.. code-block:: json

   {
     "component": {
       "name": "Controller",
       "description": "Consumes the raw values and produces the derived ones",
       "interface": [
         {
           "scope": "output",
           "condition": "defined(FEATURE_X)",
           "definition": {
             "name": "ValueG",
             "kind": "measurement",
             "description": "Measurement that only exists when FEATURE_X is defined",
             "datatype": "uint16",
             "unit": "V",
             "conversion": { "factor": 0.001 },
             "limits": { "min": 0, "max": 5 },
             "init": 1000,
             "volatile": false
           }
         }
       ]
     }
   }

.. list-table::
   :header-rows: 1
   :widths: 20 15 65

   * - key
     - default
     - meaning
   * - ``name``
     - required
     - Identifier of the component. It becomes the name of the header DDD generates for it -
       ``Controller`` gives ``Controller.h`` - and the name of the a2l ``GROUP`` that collects
       the component's objects in the calibration tool.
   * - ``description``
     - ``""``
     - Free text. It is repeated in the banner of the generated header and becomes the long
       identifier of the a2l ``GROUP``.
   * - ``raster``
     - none
     - The :doc:`measurement raster <rasters>` every variable this component produces is
       measured in, unless its own definition names another. A default for the producer's
       own outputs and locals: it reaches nothing the component merely reads, and no
       calibration object.
   * - ``point_counts``
     - none
     - Where the curves, maps and axes this component defines store their point counts,
       overriding the project's default. Follows the producer, as ``raster`` does: it
       reaches nothing this component reads, and nothing that is not a curve, a map or an
       axis.
   * - ``interface``
     - required
     - The data interface: one entry per data object the component reads, writes or owns.
       Required with no default, so a component with nothing to declare says so with an
       explicit ``[]`` rather than with a key that might merely have been forgotten.
   * - ``types``
     - none
     - The declared types this component publishes, a non-empty list whose entries are
       exactly those of a :doc:`types file <types>`. See `Types and constants of the
       component`_.
   * - ``constants``
     - none
     - The declared constants this component publishes, a non-empty list whose entries are
       exactly those of a :doc:`constants file <constants>`. See `Types and constants of
       the component`_.

A component whose ``interface`` is the empty list is legal - a component may exist before it
has any data, or may genuinely have none - but it is reported at severity ``info``, because
far more often it means a file that was started and never finished:

.. code-block:: text

   $ ddd check emptycomp.ddd.json
   emptycomp.ddd.json#component: info[empty-component]: component 'Nothing' declares no variable
   1 info

What is
checked about a component name is that two of them cannot end up asking for the same generated
file, which on
a case insensitive file system means names differing only in case, and that its header, ``<name>.h``,
is no header of the C library, none an external type is included from (both without regard to case)
and no name Windows keeps for a device, ``NUL`` and ``CON`` among them:

.. code-block:: text

   $ ddd check project.ddd.json
   b.ddd.json#component.name: error[name-collision]: components 'Sensorhub' and 'SensorHub' differ only in upper/lower case, so they ask for the same generated header
       note: a.ddd.json#component.name: other component
   a.ddd.json#component.interface[0].definition.name: info[missing-id]: 'A' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   b.ddd.json#component.interface[0].definition.name: info[missing-id]: 'B' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   1 error, 2 infos

interface
---------

Each entry of ``interface`` binds one data object to this component, and consists of three
things: **what** is being declared, **how** this component relates to it, and **when** it
exists at all.

.. list-table::
   :header-rows: 1
   :widths: 20 15 65

   * - key
     - default
     - meaning
   * - ``scope``
     - required
     - ``input``, ``output`` or ``local`` - the relationship between this component and the
       object.
   * - ``condition``
     - ``null``
     - A single c preprocessor expression. The generated declaration and definition are
       wrapped in ``#if`` / ``#endif`` with it.
   * - ``definition``
     - required
     - The :doc:`variable definition <variable_definition>` - name, kind, datatype, unit,
       conversion, limits, initial value and a2l settings.

The same variable is normally declared by several components: once by the one that writes it
and once by each one that reads it. That repetition is not redundancy, it is the whole
mechanism. The consumer states what it *expects*, the producer states what it *promises*, and
DDD compares the two descriptions - a declared type in place of the repetition leaves nothing
to compare, which :doc:`../concept` weighs. Where they differ, the declaration of the **producing** component is the
authoritative one: its definition is what gets generated, and the finding points at the
consumer that deviates.

Declaring the same variable twice inside **one** component is a different matter, and always a
mistake - there is no second opinion to have with oneself:

.. code-block:: text

   $ ddd check dupdecl.ddd.json
   dupdecl.ddd.json#component.interface[1]: error[duplicate-declaration]: component 'Dup' declares 'V' twice (as local and as local)
       note: dupdecl.ddd.json#component.interface[0]: first declared here
   dupdecl.ddd.json#component.interface[0].definition.name: info[missing-id]: 'V' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   1 error, 1 info

scope
-----

The scope is what turns a set of variable descriptions into an interface with rules. It says
who owns a variable and who may see it. DDD checks the first, and carries the second into the
c code by what it puts into which generated header.

.. list-table::
   :header-rows: 1
   :widths: 15 85

   * - scope
     - meaning
   * - ``input``
     - The component reads the object. Some other component has to declare it as ``output``,
       otherwise the interface has a hole and ``missing-producer`` says so.
   * - ``output``
     - The component owns the object and writes it. Exactly one component in the project may
       say this about a given object; a second one is ``multiple-producers``. Other components
       may read it.
   * - ``local``
     - The component owns the object exclusively. No other component may declare it at all,
       in any scope, nor refer to it as an axis or an input; one that tries is
       ``local-conflict``.

For a measurement, ``output`` means what it sounds like: the software writes the variable. For
calibration data, which the software never writes, ``output`` means that the component
*provides* the data and other components may read it - a shared axis is the typical case, as
in the demo where ``Controller`` owns ``AxisA`` and ``UserInterface`` reads it in order to put
a second curve over the same break points. For data that only parametrises the component that
owns it, ``local`` is the normal choice, and it is the one that keeps the interface small.

The three scopes are what ``examples/inconsistent/`` exists to demonstrate; every declaration
rule above appears in one run:

.. code-block:: text

   $ ddd check examples/inconsistent/project.ddd.json
   examples/inconsistent/component_b.ddd.json#component.interface[0]: error[multiple-producers]: 'SharedValue' is written by component 'ComponentB' and by component 'ComponentA'; exactly one writer is allowed
       note: examples/inconsistent/component_a.ddd.json#component.interface[0]: also written here
   examples/inconsistent/component_c.ddd.json#component.interface[0].definition: error[definition-mismatch]: 'SharedValue' is declared differently by component 'ComponentC' than by 'ComponentA' (datatype: uint16 != sint16, conversion: identity != linear(factor=0.5, offset=0))
       note: examples/inconsistent/component_a.ddd.json#component.interface[0].definition: reference declaration
   examples/inconsistent/component_c.ddd.json#component.interface[1]: error[missing-producer]: 'MissingValue' is read by component 'ComponentC' but no component declares it as output
   examples/inconsistent/component_c.ddd.json#component.interface[2]: error[local-conflict]: 'Scratch' is local to component 'ComponentA' but is also declared as input by component 'ComponentC'
       note: examples/inconsistent/component_a.ddd.json#component.interface[2]: declared local here
   examples/inconsistent/component_a.ddd.json#component.interface[1]: warning[unused-output]: 'UnusedSignal' is written by component 'ComponentA' but declared as input by nobody
   4 errors, 1 warning

What the scope does to the generated code
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Checks catch a wrong description; what a component's header leaves out lets the compiler catch
one kind of wrong code, the use of a name the component never declared. Every variable of the
project is defined exactly once, in the definition file, but each component gets a header
containing only what *it* declared, grouped by scope and annotated with who produces what. Those
files are the project's own templates rendered - the example ones call them ``ddd_globals.c``
and ``<Component>.h``, and :doc:`templates </templates>` explains how a project changes that.
This is ``Controller.h`` from the demo, shortened to the parts that matter:

.. code-block:: c

   /* outputs - written by Controller, read by other components */
   /** Measurement used as the input quantity of AxisA [Hz] */
   extern volatile uint16_t ValueE;
   #define ValueE__FACTOR (0.25)
   #define ValueE__OFFSET (0.0)
   /** Shared axis indexed by ValueE [Hz] (calibration axis, 6 points) */
   extern const uint16_t AxisA[6];
   #define AxisA__FACTOR (0.25)
   #define AxisA__OFFSET (0.0)

   /* inputs - produced elsewhere, Controller may only read them */
   /** Scalar measurement with a linear conversion [%] */
   extern uint8_t ValueA;  /* produced by SensorHub */
   #define ValueA__FACTOR (0.5)
   #define ValueA__OFFSET (0.0)
   /** Array measurement with four elements [V] */
   extern volatile uint16_t ValueB[4];  /* produced by SensorHub */
   #define ValueB__FACTOR (0.001)
   #define ValueB__OFFSET (0.0)

   /* locals - owned exclusively by Controller */
   /** Component local measurement of the controller [%] */
   extern int16_t ValueH;
   /** Single calibratable constant [Hz] (calibration parameter) */
   extern const uint16_t ParameterA;

The qualifiers there belong to the object rather than to the scope. ``ValueE`` and ``ValueB``
are ``volatile`` because their definitions say so, and that has to reach every reader: a
consumer whose header declared them plain would be free to read them once and keep the value.
``AxisA`` and ``ParameterA`` are ``const`` because they are calibration data, and they are not
also ``volatile`` only because every calibration object of the demo states
``"volatile": false``; a project whose tool retunes a running ecu states ``true`` and reads
``extern const volatile uint16_t ParameterA;`` here instead.

A source file of ``Controller`` that includes this one header and nothing else cannot name a
variable that belongs to ``SensorHub`` and was not declared as one of its own inputs, since the
name is an undeclared identifier there, which the compiler refuses. Reading a foreign input is
possible by construction, since that is what an input is; *writing* one still compiles here,
because the declaration is not ``const``: a header that declared an input ``const`` while the
definition is not would leave two declarations of one object that c leaves undefined, so a write
to a foreign input is a matter for review. The whole picture is on the :doc:`generated artefacts
</generated_artefacts>` page, and the :ref:`concept page <who-can-write-a-variable>` says which
line a reviewer looks for.

condition
---------

Some variables only exist in some builds: a diagnostic buffer in a development image, a
feature behind a compile time switch, a signal that only the variant with the second sensor
produces. ``condition`` carries that, as a c preprocessor expression:

.. code-block:: json

   {
     "scope": "output",
     "condition": "defined(FEATURE_X)",
     "definition": {
       "name": "ValueG",
       "kind": "measurement",
       "description": "Measurement that only exists when FEATURE_X is defined",
       "datatype": "uint16",
       "unit": "V",
       "conversion": { "factor": 0.001 },
       "limits": { "min": 0, "max": 5 },
       "init": 1000,
       "volatile": false
     }
   }

The expression travels with the object into every place it is written - the definition and the
declaration in every header that carries the variable - and is emitted verbatim, so that the
example templates can put the same guard around all of them, with the condition repeated in a
comment on the ``#endif`` so that a long guarded region stays readable:

.. code-block:: c

   #if defined(FEATURE_X)
   /** Measurement that only exists when FEATURE_X is defined [V] */
   DDD_RETAIN uint16_t ValueG = 1000U;
   #endif /* defined(FEATURE_X) */

a2l has no notion of preprocessor conditions: the file describes one built image. Before the link,
with neither that image nor an address map with an entry to go by, DDD cannot tell whether the build
will hold the object. It writes the record all the same, with the condition above it as a comment,
so that a calibration engineer who cannot find the symbol in the image knows immediately why:

.. code-block:: text

   /* only present in the build when: defined(FEATURE_X) */
   /begin MEASUREMENT ValueG "Measurement that only exists when FEATURE_X is defined"
     UWORD CM_LIN_V 0 0 0 5
     ECU_ADDRESS 0x00000000
     SYMBOL_LINK "ValueG" 0
   /end MEASUREMENT

Given the linked image, or a map with an entry, DDD leaves such an object out of the a2l where the
build holds nothing of it, and says so as ``condition-left-out``: see
:ref:`a2l-conditional-objects`.

One expression, and nothing else
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A condition has to be a **single** preprocessor expression. Surrounding whitespace is
stripped, and a condition that is empty or only whitespace is the same as no condition at all;
but a line break and the comment markers ``/*``, ``*/`` and ``//`` are refused, and so are
``#``, a trailing ``\`` or ``??/``, and an expression no preprocessor takes:

.. code-block:: text

   $ ddd check cond.ddd.json
   cond.ddd.json#component.interface[1].condition: error[schema]: a condition is a single expression and cannot contain a line break (got: "defined(A)\n#undef NDEBUG")
   cond.ddd.json#component.interface[2].condition: error[schema]: a condition cannot contain '/*' (got: "defined(B) /* sneaky */")
   cond.ddd.json#component.interface[3].condition: error[schema]: a condition cannot end in '??/', a backslash to a compiler that reads trigraphs, which would splice the line after the '#if' into it (got: "defined(C) ??/")
   cond.ddd.json#component.interface[4].condition: error[schema]: a preprocessor refuses this condition: an operator is missing before 'defined' (got: "defined(D) defined(E)")
   cond.ddd.json#component.interface[5].condition: error[schema]: a preprocessor refuses this condition: U+00A0 NO-BREAK SPACE is not valid in an '#if' expression (got: "defined(F)\u00a0&& G")
   5 errors

The reason is that the text goes into somebody else's translation unit unchanged. A line break
would let a description file put arbitrary preprocessor directives - an ``#undef``, an
``#include``, a redefinition of a macro from a different component - inside the guarded region
of a file that team never sees. A comment marker would close the trailing
``#endif /* ... */`` early and leave whatever followed it as live code. A backslash at the end
would splice the line the generator writes next into the ``#if`` itself: the declaration below
``defined(FEAT_X) \`` would be part of the condition, and the compiler would stop there.
``??/`` is the same backslash to a compiler that reads trigraphs, as one does under
``-std=c11``, which replaces it before it joins any lines.
None of them is something the author of one component should be able to do to everybody
else's build, and none of them has
any legitimate use in an expression that is only ever meant to say *when* a variable exists.
Everything a real condition needs is still there: ``defined(FEATURE_X) && !defined(NO_FEATURE_X)``
is accepted as written.

An expression no preprocessor takes is refused because the compiler would otherwise stop on it
in a generated header, at a line nobody wrote: parentheses that do not balance, an operator
missing an operand on either side, ``defined`` without its one identifier, two operands with
nothing between them, as in ``defined(D) defined(E)`` above, a quote or a header name left open,
or, outside a macro's arguments, a token no ``#if`` expression holds, such as ``=`` or a string.

So is a character C has no place for in an expression, and the message names it by its number
and its Unicode name, since looking at the condition does not tell: a no-break space, as in the
last line above, looks like a space, and a long dash like a minus sign. A condition copied from a
document or a chat brings them along. gcc stops at any of them. clang compiles the no-break space
as a space, with a warning, but reads ``CFG_A≥3`` as one long name, of a macro nobody defines,
and leaves the variable out of the build without a word. A letter of any script may stand in a
name: ``CFG_ÉTÉ`` is one, written as it is or with ``\u00c9``. The characters C11 has in a name
are listed in its Annex D.

DDD expands no macro of the build's: an identifier is an operand, ``FEATURE(2)`` is the call of
a function-like macro whose arguments may be anything that balances its parentheses, and a
character constant and ``__has_include(<sensor.h>)`` are taken as written. The words
``<iso646.h>`` defines as operators - ``and``, ``or``, ``not``, ``bitand``, ``bitor``,
``xor``, ``compl``, ``not_eq``, and the assignments ``and_eq``, ``or_eq`` and ``xor_eq``,
which no ``#if`` holds - are read as those operators too, except as the identifier
``defined`` takes, so ``defined(A) and not defined(B)`` is taken. A macro of the build's own
that stands for an operator is still read as the operand it is spelled like. A build reads
trigraphs or does not, reads C23's digit separators in a number or does not, and includes
``<iso646.h>`` or does not, so a condition is read each of those ways, every one with every
other, and taken if any reading is an expression: ``F(1'a')`` is the call of a number and a
character constant to a build reading no digit separators. Where a condition holds a character C
has no place for, these words are the operators and a quote within a number is a digit separator,
whatever the build reads: ``not (CFG_A≥3)`` is refused, although a build without the header could
have a macro of its own named ``not``. The reading is no full grammar, and a compiler still
refuses some forms it takes: an unmatched ``?`` or ``:``, a number that is no integer constant,
such as ``1e5`` or ``08``, the empty character constant ``''``, and a call of a macro the build
does not define.

When the components disagree about the condition
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A condition belongs to the declaration, not to the variable, so two components can put
different conditions on the same variable. That is almost always a mistake - the variable
exists in the builds the producer says it exists in, and a consumer guarded by a different
symbol will either fail to link or quietly disappear - so it is reported, and the producer's
condition is the one that is generated:

.. code-block:: text

   $ ddd check project.ddd.json
   consumer.ddd.json#component.interface[0].condition: warning[condition-mismatch]: 'ValueX': component 'Consumer' uses condition 'defined(FEATURE_Y)' while 'Producer' uses 'defined(FEATURE_X)'
       note: producer.ddd.json#component.interface[0]: reference declaration
   producer.ddd.json#component.interface[0].definition.name: info[missing-id]: 'ValueX' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   1 warning, 1 info

It is a warning rather than an error because the case does occur legitimately: a consumer whose
own code is guarded by a wider condition may reasonably repeat the narrower one imprecisely,
and a project migrating from one feature macro to another goes through a state where the two
spellings coexist. What DDD refuses to do is decide silently, which is why the message names
both conditions and says which one won.

Two conditions that differ in the spaces between their parts alone are one: ``CFG_A>1`` and
``CFG_A > 1`` agree. ``A && B`` and ``B && A`` do not, since DDD runs no preprocessor to find that
they mean the same.

.. note::
   ``storage-mismatch`` applies the same principle to how the a2l presents an object - a
   ``format`` string, a ``display_identifier``: a difference between components is reported,
   and the producer's value is the one that is used. A consumer stating one the producer
   leaves unstated is told too, by ``presentation-ignored``, an information: the producer's
   silence is what the a2l keeps, so the consumer's value is not used. A structured object is
   told by neither: the a2l describes its members, and the presentation a declaration of the
   object states is used by none of them. Anything that would make
   the consumers actually *wrong* - datatype, unit, conversion, shape, limits, kind,
   ``volatile`` - is an error instead, under ``definition-mismatch``. ``volatile`` is in that
   list because it is interface and not storage: it reaches every consumer's own header as
   ``extern volatile uint16_t ValueB[4]``, and that is what tells the code reading the object
   not to keep the value it read the first time. A producer saying ``true`` and a consumer
   saying ``false`` is two components compiled against two different meanings of the same
   address.

   Seven keys of the block sit outside that. Five are refused on a consumer altogether -
   ``init`` and ``section`` as ``consumer-storage``, ``raster`` as ``consumer-raster``,
   ``id`` as ``consumer-identity`` and ``extensions`` as ``consumer-extension`` - because
   what an object starts as, where it lives, which event updates it, which earlier delivery
   it continues and what a plugin knows about it are decided by the component that produces
   the variable, not by one that reads it. Two more are compared by nobody: ``export``,
   because any component may ask for an object to reach the a2l and asking wins over
   declining, and ``description``, where the producer's text is simply the one that is used.

Types and constants of the component
------------------------------------

A component **may** declare the types and the constants it publishes inside its own
description, in two optional keys whose entries are exactly those of a vocabulary file: a
``types`` list as a :doc:`types file <types>` writes it, and a ``constants`` list as a
:doc:`constants file <constants>` writes it. This is the pump of ``examples/vocabulary``,
shortened to the parts that matter:

.. code-block:: json

   {
     "component": {
       "name": "Pump",
       "types": [
         {
           "type": "scalar",
           "name": "Torque_t",
           "description": "A torque as the pump publishes it: hundredths of a newton metre",
           "datatype": "uint16",
           "unit": "Nm",
           "conversion": { "kind": "linear", "factor": 0.01, "offset": 0.0 }
         }
       ],
       "constants": [
         { "name": "PRESSURE_CELLS", "value": 8,
           "description": "cells of the pressure manifold" }
       ],
       "interface": [
         {
           "scope": "local",
           "definition": {
             "name": "TorqueLimit",
             "kind": "parameter",
             "description": "Torque above which the pump is derated",
             "typename": "Torque_t",
             "init": 250,
             "section": ".calib",
             "volatile": false
           }
         }
       ]
     }
   }

Declaring them here co-locates a library's contract in one file; it does **not** scope it.
The names join the same project wide namespace as those a vocabulary file declares, every
consistency check applies to them unchanged - ``duplicate-type`` and ``duplicate-constant``
across both homes, ``reserved-identifier``, ``name-collision``, the unit vocabulary - and
any component of the project may name them, exactly as if a types or constants file had
declared them. Which home to choose is therefore a question of ownership rather than of
visibility: a type or constant that belongs to one component's published contract reads
best next to the interface that uses it, and one shared between several components, with no
single owner to live inside, stays in a file of its own. ``units``, ``sections`` and
``rasters`` are project wide vocabularies with no owner at all, so none of the three may
appear inside a component:

.. code-block:: text

   $ ddd check own_units.ddd.json
   own_units.ddd.json#component.units: error[schema]: Extra inputs are not permitted (got: ["rpm"])
   1 error

A name declared twice is refused wherever each declaration lives, embedded or standalone: the
one whose file's path sorts first by code point is kept, whichever is read first, and the other
is the finding, with a note at the one kept:

.. code-block:: text

   $ ddd check project.ddd.json
   shared.ddd.json#types[0]: error[duplicate-type]: type 'Torque_t' is already declared
       note: pump.ddd.json#component.types[0]: the declaration kept
       note: this declaration is dropped
   1 error

Checking a component on its own
-------------------------------

``ddd check`` and ``ddd generate`` accept a component file directly, which is what lets a team
check its own description before integrating it into a project. The inputs of that component
have no producer in such a run, by definition, and its outputs have no reader, so check it with
``--standalone``:

.. code-block:: text

   $ ddd check examples/demo/components/controller.ddd.json --standalone
   ok: 14 variables in 1 component are consistent

The flag holds back the checks that need every component of a project, ``missing-producer`` and
``unused-output`` among them, and a ``-W`` naming one of them on the same run asks for it back:
``--standalone -W unused-output=warning`` lists the outputs nobody reads. :ref:`The check
reference <checks-a-component-on-its-own>` names them all. Everything else applies unchanged:
the schema, the reserved identifiers, the references between the curves, maps and axes the file
declares, the initial values against the datatypes and against the shapes. What cannot be
checked this way is precisely what the project is for - whether the other components agree.

``ddd generate`` has no such flag. To generate from a component, ignore with ``-W`` each check
that stops the run and that ``--standalone`` would hold back: for the controller,
``-W missing-producer=ignore`` is enough. A declaration dropped by a check ignored this way is
in none of the files written, and the run says so on an ``incomplete-project`` line.

The types and constants the component declares inline resolve in such a run, which is the
practical payoff of the co-location: a self-contained library file answers ``ddd check`` and
``ddd list`` on its own, and only the references that genuinely live elsewhere stay open.
The pump of ``examples/vocabulary`` names its own ``Torque_t`` and ``PRESSURE_CELLS`` and
leans on the project only for its sections, its rasters and one shared size:

.. code-block:: text

   $ ddd check examples/vocabulary/pump.ddd.json
   examples/vocabulary/pump.ddd.json#component.interface[0].definition.raster: error[unknown-raster]: 'PumpSpeed' is measured in '1ms', which is not a raster any file of this project declares
   examples/vocabulary/pump.ddd.json#component.interface[0].definition.section: error[unknown-section]: 'PumpSpeed' is placed in '.fast_ram', which is not a section any file of this project declares
   examples/vocabulary/pump.ddd.json#component.interface[1].definition.section: error[unknown-section]: 'ManifoldPressure' is placed in '.fast_ram', which is not a section any file of this project declares
   examples/vocabulary/pump.ddd.json#component.interface[2].definition.dimensions[0]: error[unknown-constant]: 'PressureTrend' is dimensioned by 'TREND_SAMPLES', which is not a constant any file of this project declares
   examples/vocabulary/pump.ddd.json#component.interface[3].definition.section: error[unknown-section]: 'TorqueLimit' is placed in '.calib', which is not a section any file of this project declares
   examples/vocabulary/pump.ddd.json#component.raster: error[unknown-raster]: component 'Pump' measures in '10ms', which is not a raster any file of this project declares
   6 errors

   $ ddd check examples/vocabulary/pump.ddd.json --standalone
   ok: 3 variables in 1 component are consistent

That run counts three of the file's four variables. It leaves out ``PressureTrend``, which is
dimensioned by the shared size: the file does not declare that size, so the declaration is
dropped from the dictionary. ``--standalone`` alone does not say so; the same run with
``-W unknown-constant=warning`` names the variable. With ``--baseline`` the run names it as well, as
an error, because a variable without a size cannot be compared: see
:ref:`comparing-a-component-on-its-own`.
