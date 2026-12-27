Generated artefacts
===================

``ddd generate`` runs every consistency check first and only then hands the resolved data
dictionary to the backends, because generating from a project whose components disagree
would produce code that compiles and links and is nevertheless wrong; ``--force`` overrides
that refusal where the checks ran - a file that cannot be read or does not fit its format
leaves no dictionary to hand over - for the case where somebody needs to look at the output
of a project that is still being assembled. What comes out is c code - the definition of every
global variable and the declarations each component is allowed to see - and the a2l description
that measurement and calibration tools read, the subject of a page of its own, :doc:`a2l`.
Neither of the two backends imports the other, and both consume the same :doc:`data dictionary
</data_dictionary>`.

The two artefacts are not produced the same way, and that asymmetry is deliberate. How many c
files there are, what they are called, which comment marker documents a variable and which
include guard protects a header is a house style that follows from nothing in the data, so
the c sources are rendered from templates the project provides and points ``--template-dir``
at; the argument and the mechanism are on the :doc:`templates` page. An a2l is the opposite
case. Its structure is dictated by ASAM and its reader is a measurement and calibration tool
nobody in the project controls, so there is nothing left for a house style to decide: the a2l
generator is internal, takes no template directory, and writes the same shape of file for
everybody.

Everything on this page is the output of the demonstration project shipped in
``examples/demo``. Its c files are the ones the example templates in ``examples/templates``
produce, which is what every transcript below hands to ``--template-dir``:

.. code-block:: text

   $ ddd generate all examples/demo/demo.ddd.json -o build/gen -t examples/templates
   <project>: info[byte-order-defaulted]: no --byte-order and no --image was given, so the a2l states MSB_LAST, little endian, as a default; a big endian target needs --byte-order big (the BYTE_ORDER of ddd_generate in cmake), and an image states its own
   1 info
   wrote       build/gen/ddd_globals.c (created)
   wrote       build/gen/ddd_globals.h (created)
   wrote       build/gen/ddd_types.h (created)
   wrote       build/gen/Controller.h (created)
   wrote       build/gen/SensorHub.h (created)
   wrote       build/gen/UserInterface.h (created)
   wrote       build/gen/EventLogger.h (created)
   wrote       build/gen/DemoDevice.a2l (created)

The project ``DemoDevice`` is made of four components - ``Controller``, ``SensorHub``,
``UserInterface`` and ``EventLogger``, the last one reached through a sub project of its own
- and it declares one object of every kind DDD supports, which is why its output is used
throughout this page.

c code
------

The files come from the templates
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``--template-dir`` is required and has no default, because there is no set of files DDD could
sensibly fall back to. Every ``*.jinja2`` file directly inside that directory is rendered, and
the name of the generated file is the name of its template without that extension, so the
template directory alone says what a run will write. The rest of the mechanism - the names
that mean something special, what a template may import, and what the data model offers it -
is on the :doc:`templates` page; the point here is that the list below is a property of the
example templates and not of the tool.

Those examples are a working set to copy and change rather than a default, and nothing falls
back to them. ``ddd templates-dir`` prints where they are, in the installed package or in a
source checkout:

.. code-block:: text

   $ ddd templates-dir
   /home/you/ddd/examples/templates

Five templates live there, and four of them produce a file:

.. list-table::
   :header-rows: 1
   :widths: 26 74

   * - template
     - what it renders
   * - ``_macros.jinja2``
     - Nothing on its own: a name starting with an underscore is a helper. It holds the
       banner the other four import, which is how the same header comment appears on every
       generated file without being written five times.
   * - ``ddd_types.h.jinja2``
     - ``ddd_types.h``, the types the generated declarations are written in: ``<stdint.h>``,
       ``<stdbool.h>`` when the project declares a ``boolean``, the headers of the
       :doc:`external types <file_formats/types>` in use - deduplicated, sorted by spelling,
       quoted or angled exactly as declared - one ``#define`` per declared constant, one
       ``typedef enum`` per enum conversion and one ``typedef struct`` per declared structure,
       each after the structures it nests. Every other generated header includes this one and
       nothing else, so a
       component that includes its own interface header needs no further include to compile.
   * - ``ddd_globals.h.jinja2``
     - ``ddd_globals.h``, an ``extern`` declaration of *every* object of the project, grouped
       by owning component. It exists for one reader only, ``ddd_globals.c``, so that the
       definition file is compiled against declarations and a typo cannot silently create a
       second object. Software components are not meant to include it.
   * - ``ddd_globals.c.jinja2``
     - ``ddd_globals.c``, the single definition of every global variable of the project.
       Compile and link it exactly once; from that point on DDD owns the storage of every
       declared object and a duplicate definition elsewhere fails at link time where every
       unit is compiled with ``-fno-common`` (:ref:`one-component-owns-each-variable`). A project
       that declares no object at all - an image whose components are not registered yet -
       gets a file carrying one typedef and no storage, because ISO C forbids a translation
       unit with nothing in it, which ``-Wpedantic`` with ``-Werror`` makes an error.
   * - ``{component}.h.jinja2``
     - One header per component - ``Controller.h``, ``SensorHub.h``, ``UserInterface.h`` and
       ``EventLogger.h`` for the demo - carrying the objects that component declared and
       nothing else. This is the file a component includes, and it is how the scopes reach
       its code.

No option renames any of this, and none is needed: a project that wants ``device_globals.c``
renames ``ddd_globals.c.jinja2``, and the ``#include`` line and the include guard that mention
the old name are in the templates next to it. The component headers are the one name a project
does not spell out, since ``{component}`` is filled in from the description files - renaming
that template to ``{component}_if.h.jinja2`` yields ``Controller_if.h`` and the rest without
listing a single component anywhere.

A component's name decides its file, so it cannot be one the include path already holds. The
directory of the generated headers comes ahead of the system's, and a case insensitive file
system - Windows's, and macOS's by default - takes ``Signal.h`` for ``<signal.h>``: so
``name-collision`` refuses a component whose ``<name>.h`` is a header of the C library or
the bare name of the header an external type is included from (no directory, a leading
``./`` ignored), without regard to case, and a component or a project named after a Windows
device (``NUL``, ``CON``, ``AUX``, ``COM1``, ``LPT1`` and the rest). It asks of
``<name>.h``, the name the example templates give, and a project whose templates spell the
header otherwise can relax it with ``-W``, which relaxes every other pair of
``name-collision`` as well.

.. note::
   ``ddd generate`` accepts a single component description as well as a project. In that
   case the component name is used where a project name would be, so a component called
   ``Controller`` generates ``Controller.h`` next to the shared files and an a2l file called
   ``Controller.a2l``. Check it with ``ddd check --standalone`` first. ``ddd generate`` takes
   no such flag, so relax ``missing-producer`` for it as well, with
   ``-W missing-producer=ignore``: the components producing the inputs are by definition not
   part of the file.

The type header
~~~~~~~~~~~~~~~

An enum conversion, a declared constant and a declared structure are the parts of a
description that become a c type or a macro rather than a c declaration, and the example
templates emit them in a header of their own so that every component sharing them sees one
definition. The demo declares no constants, so its type header holds the enum, the structure
``SensorHub`` declares, and the include line of the vendor header its external member names:

.. code-block:: c

   /*
    * ddd_types.h
    *
    * Global variable data dictionary of project 'DemoDevice'.
    * Generated from 'demo.ddd.json' by ddd 0.11.0.
    *
    * DO NOT EDIT - every change is lost the next time DDD runs.
    */
   #ifndef DDD_TYPES_H
   #define DDD_TYPES_H

   #include <stdint.h>
   #include <stdbool.h>

   /* headers defining the external types */
   #include "sensor_hub_driver.h"

   /* StateA_t */
   typedef enum
   {
       STATE_OFF = 0, /**< powered but not started */
       STATE_INIT = 1,
       STATE_ACTIVE = 2,
       STATE_DEGRADED = 3,
       STATE_FAULT = 15
   } StateA_t;

   /* SensorDiagnosis_t - What the sensor hub keeps for the vendor's own diagnosis code */
   typedef struct
   {
       DriverState_t driver; /**< Raw driver state, kept verbatim for the vendor's diagnosis code */
       uint16_t faults; /**< Faults the driver has reported since the last reset */
   } SensorDiagnosis_t;

   #endif /* DDD_TYPES_H */

That ``#include`` is the whole of what DDD does about an external type. It knows the type's
name and the header defining it and nothing else - no datatype, no unit, no conversion, no size
- so ``DriverState_t`` is emitted as written and the vendor's header is left to define it. What
follows is worth stating plainly: an external member reaches no a2l record and no ``GROUP``, it
contributes no leaf to :doc:`ddd list </command_line_interface>`, and a structure containing one
gets no section alignment estimate. It is storage DDD carries into the image without describing.

Back to the enum, and to what a variable of one is declared as. A variable keeps the storage
its ``datatype`` asks for - ``StateA`` is declared ``uint8_t``, not ``StateA_t`` - because the
size of an enumerated type is up to the compiler
and a global variable whose width depends on the toolchain is not something an interface
description should hand over. The ``typedef`` exists so that the code can be written in terms
of ``STATE_ACTIVE`` instead of ``2``, and the ``enum-conflict`` check makes sure the same
enum name never carries two different sets of enumerators across the project.

The definition file
~~~~~~~~~~~~~~~~~~~

``ddd_globals.c`` is where the memory is. The model hands the templates one group per owning
component, with the measurements and the calibration data of a component in two separate
lists, and the example template writes them in that order so that a diff of the file after a
description change points at the component that changed:

.. code-block:: c

   /* ---------------------------------------------------------------------------
    * Controller - Consumes the raw values and produces the derived ones
    * ------------------------------------------------------------------------ */

   /* measurements */
   /** Measurement with a verbal conversion table */
   DDD_RETAIN uint8_t StateA = 0U;
   /** Name of the current state, as text */
   DDD_RETAIN uint8_t StateName[16] = "OFF";
   /** Measurement used as the input quantity of AxisA [Hz] */
   DDD_RETAIN volatile uint16_t ValueE = 0U;
   /** Signed measurement with a fixed point conversion [degC] */
   DDD_RETAIN int16_t ValueF = -400;
   #if defined(FEATURE_X)
   /** Measurement that only exists when FEATURE_X is defined [V] */
   DDD_RETAIN uint16_t ValueG = 1000U;
   #endif /* defined(FEATURE_X) */
   /** Component local measurement of the controller [%] */
   DDD_RETAIN int16_t ValueH = 0;

   /* calibration data */
   /** Shared axis indexed by ValueE [Hz] (calibration axis, 6 points) */
   DDD_RETAIN const uint16_t AxisA[6] = { 0U, 3200U, 6400U, 12800U, 19200U, 32000U };
   /** Component local axis indexed by ValueA [%] (calibration axis, 4 points) */
   DDD_RETAIN const uint8_t AxisB[4] = { 0U, 60U, 140U, 200U };
   /** Calibratable curve over AxisA [ms] (calibration curve over AxisA) */
   DDD_RETAIN const uint16_t CurveA[6] = { 1200U, 900U, 800U, 750U, 700U, 650U };
   /** Calibratable map over AxisA and AxisB [%] (calibration map over AxisA and AxisB) */
   DDD_RETAIN const int8_t MapA[4][6] = {
       { 20, 24, 28, 30, 32, 30 },
       { 18, 22, 26, 28, 30, 28 },
       { 12, 16, 20, 22, 24, 22 },
       { 6, 10, 14, 16, 18, 16 }
   };
   /** Single calibratable constant [Hz] (calibration parameter) */
   DDD_RETAIN const uint16_t ParameterA = 3200U;

Several details of that excerpt are deliberate, and they fall on both sides of the split
between the data and its presentation. The text of the comment is DDD's: it is assembled from
the ``description``, the ``unit`` in square brackets and, for calibration data, a note saying
what the object is and what it is dimensioned by, so that a reader of the c file does not have
to open the json to find out that ``CurveA`` is indexed by ``AxisA``. What surrounds that text
is the template's, and the examples put it in an ordinary ``/* ... */`` comment; whether the
generated code should instead be documented in the form a documentation generator reads is a
decision about the project's sources rather than about its data, and it is made by writing the
markers that generator expects in the template. So is the ``DDD_RETAIN`` before each
definition, a macro the file defines empty unless the build defines it first, which a build
linking with ``--gc-sections`` on ELF does so that the linker keeps what no code references
(:doc:`templates`). The values are DDD's again: every literal
carries the suffix its datatype asks for, in upper case as the coding standards common in the
industry require: ``U`` for ``uint8``, ``uint16`` and ``uint32``, ``ULL`` and ``LL`` for the
64 bit types, ``F`` for ``float32``, nothing for the signed narrow types and for
``float64``. And an object whose description gives no ``init`` is emitted without an
initialiser at all, as ``float ValueC;`` and ``uint16_t ValueD[8];`` are, because an object
of static storage duration without an initialiser is zero initialised by the c standard; a
``"init": null`` in the description means exactly that, and writing the zeros out would only
say the same thing at greater length.

Access rules are a visibility problem
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The point of rendering a header per component, rather than one for the whole project, is that
a component does not *see* a variable it never declared: it includes its own header and no
other, the header declares the objects that component declared, and a reference to any other
global is an undeclared identifier that the compiler rejects. The header of ``UserInterface``
looks like this:

.. code-block:: c

   /*
    * Interface of software component 'UserInterface'.
    *
    * Reads the values of the other components and drives the display
    *
    * Only the variables declared in the DDD description of this component are
    * visible here; everything else is intentionally out of reach.
    */
   #ifndef DDD_COMPONENT_USERINTERFACE_H
   #define DDD_COMPONENT_USERINTERFACE_H

   #include "ddd_types.h"

   /* outputs - written by UserInterface, read by other components */
   /** Bit coded measurement written by the user interface */
   extern uint32_t ValueI;

   /* inputs - produced elsewhere, UserInterface may only read them */
   /** Measurement used as the input quantity of AxisA [Hz] */
   extern volatile uint16_t ValueE;  /* produced by Controller */
   #define ValueE__FACTOR (0.25)
   #define ValueE__OFFSET (0.0)
   /** Signed measurement with a fixed point conversion [degC] */
   extern int16_t ValueF;  /* produced by Controller */
   #define ValueF__FACTOR (0.1)
   #define ValueF__OFFSET (0.0)
   /** Floating point measurement without a conversion [degC] */
   extern float ValueC;  /* produced by SensorHub */
   /** Measurement with a verbal conversion table */
   extern uint8_t StateA;  /* produced by Controller */
   /** Name of the current state, as text */
   extern uint8_t StateName[16];  /* produced by Controller */
   /** Array measurement with four elements [V] */
   extern volatile uint16_t ValueB[4];  /* produced by SensorHub */
   #define ValueB__FACTOR (0.001)
   #define ValueB__OFFSET (0.0)
   #if defined(FEATURE_X)
   /** Measurement that only exists when FEATURE_X is defined [V] */
   extern uint16_t ValueG;  /* produced by Controller */
   #define ValueG__FACTOR (0.001)
   #define ValueG__OFFSET (0.0)
   #endif /* defined(FEATURE_X) */
   /** Counter written by the event logger */
   extern uint8_t ValueJ;  /* produced by EventLogger */
   /** Shared axis indexed by ValueE [Hz] (calibration axis, 6 points) */
   extern const uint16_t AxisA[6];  /* produced by Controller */
   #define AxisA__FACTOR (0.25)
   #define AxisA__OFFSET (0.0)

   /* locals - owned exclusively by UserInterface */
   /** Second calibratable curve over the same shared axis [%] (calibration curve over AxisA) */
   extern const uint8_t CurveB[6];
   /** Calibratable array of constants (calibration value block) */
   extern const uint8_t BlockA[8];

   #endif /* DDD_COMPONENT_USERINTERFACE_H */

The three sections mirror the three scopes and each one is labelled with what the component
is allowed to do with it. The guard is one the model offers ready made per component - hence
the ``COMPONENT`` in the middle, which keeps a component called ``types`` from defining
``DDD_TYPES_H`` and preprocessing the types header away - and a template that would rather
write its own is free to, as :doc:`templates` describes. Every input carries the name of the
component that produces it as a trailing comment, which is the piece of information a
developer reading unfamiliar code usually wants next: not only *what* the value is, but *who*
is responsible for it. The locals of ``UserInterface`` appear in this header and in no other
component's, which is what ``local`` means - and it is worth stressing that ``local`` is a
statement about c visibility only. A local object still lives in the shared ``ddd_globals.c``
and still appears in the a2l, because a calibration engineer has to be able to tune ``CurveB``
whether or not another component may read it.

.. note::
   The enforcement is against accident, not against determination. All these objects have
   external linkage, so a component that writes its own ``extern`` declaration by hand, or
   that includes ``ddd_globals.h``, reaches everything. What the generated headers remove is
   the possibility of doing it *without noticing*: the include line of a foreign header, or
   a hand-written ``extern`` in the middle of a component, is a visible thing that a reviewer
   can object to. The :doc:`cmake integration </build_integration>` reinforces this by putting
   the generated directory on the include path of the components and expecting each of them
   to include its own header. What travels to a component is that directory and the compile
   usage needed to read what is in it, never a link edge.

Inputs are declared as they are defined
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

In a source that includes its own component's header and no other of the generated ones, a
variable the component never declared is an undeclared identifier, and the compiler says so. A
write to a measurement it declared as an ``input`` compiles there. The generated headers do
not try to stop one: every declaration of an object carries the qualifiers its definition
carries and no others, so a consumer sees ``extern int16_t ValueF;`` where ``ddd_globals.c``
defines ``int16_t ValueF = -400;``. A header that declared the input ``const`` instead would
leave two declarations of one object that disagree about their qualifiers, which c leaves
undefined, and an optimising compiler may then read the variable once where its producer
writes it in between. A write to a variable owned by somebody else is a matter for review, and
:ref:`the concept page <who-can-write-a-variable>` says which line to look for.

.. note::
   Migrating from 0.11: ``ddd generate c --const-inputs``, ``CONST_INPUTS`` of
   ``ddd_generate()``, ``.const`` of a header entry and ``declaration(const=...)`` of an
   object are refused in a sentence naming 0.12.0. Delete them; a template that printed
   ``entry.line`` needs nothing else. ``ddd generate a2l --image`` names, where the
   compiler records it, a header that declares a variable with a ``const`` its description
   does not state.

Conditional declarations
~~~~~~~~~~~~~~~~~~~~~~~~

A declaration may carry a ``condition``, a c preprocessor expression, and the condition
travels with the object into every place it is written - the definition file, the shared
declaration header and the header of every component that declares it - so that the example
templates emit the same ``#if`` around all of them:

.. code-block:: c

   #if defined(FEATURE_X)
   /** Measurement that only exists when FEATURE_X is defined [V] */
   DDD_RETAIN uint16_t ValueG = 1000U;
   #endif /* defined(FEATURE_X) */

They repeat the condition in the ``#endif`` comment because these guards are frequently
nested inside the hand-written ``#if`` blocks of a component, and an unlabelled ``#endif``
several dozen lines below its ``#if`` is a well known way to lose an hour. DDD does not
evaluate the expression and does not need to: it is the compiler that decides whether the
object exists, and because the same condition reaches every file that mentions the object,
the definition and all its declarations appear or disappear together. What DDD does check is
that the components declaring one object agree on the condition - a disagreement is the
``condition-mismatch`` warning, since it means one component expects the variable in a build
where another does not define it.

.. note::
   The demonstration build exercises both states. ``docker compose run --rm compile``
   generates the demo, compiles it, links it and then compares the symbols of the binary
   against ``ddd dump --format json``, once without defines and once with ``-DFEATURE_X``::

      == symbols   [base]
      22 of 23 declared variables are defined
        conditional, absent : ValueG
      == symbols   [defines]
      23 of 23 declared variables are defined
        conditional, present: ValueG

Calibration data is const, and volatile when a tool tunes it
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Everything that is not a ``measurement`` - a parameter, a value block, an axis, a curve, a
map - is data the software reads and never writes, and it is generated ``const`` for that
reason. The immediate benefit is that a component which tries to write its own calibration
parameter does not compile, which catches the mistake at the point where somebody typed it
rather than in the field. The second is that the linker is free to place the object in read
only memory, which on a flash based target is where a constant that is only ever changed by
reflashing the image belongs.

What ``const`` does not say is whether anything *outside* the compiled code changes the
value while it runs, and that is the question ``volatile`` answers. It is a key of every
definition of every kind, required and without a default, so a parameter, an axis, a curve
and a map state it exactly as a measurement does. The two qualifiers describe two different
things - ``const`` that this software never writes the object, ``volatile`` that somebody
else does - so DDD composes them independently instead of letting one displace the other:

.. code-block:: c

   volatile uint16_t Speed;            /* measurement, "volatile": true  */
   uint16_t Speed;                     /* measurement, "volatile": false */
   const volatile uint16_t Gain = 3U;  /* parameter,   "volatile": true  */
   const uint16_t Gain = 3U;           /* parameter,   "volatile": false */

Every ``extern`` declaration of the object is qualified to match, in ``ddd_globals.h`` and in
the header of each component that declared it, so that the whole image is compiled against
one statement about the value. ``const volatile`` is the correct qualification
for a value this translation unit may not write but that something else changes underneath
it, and whether that something else is the producing component or the calibration tool
connected to the running ecu makes no difference to the compiler.

DDD states no preference between the two answers and reports nothing about the choice. There
is nothing in a description it could derive one from - unlike the limits, which follow from
the datatype and the conversion - and the two answers have different costs, of which only the
project knows which it is paying. A project that tunes calibration data in a running ecu
writes ``true`` and arranges the placement; a project that changes a constant by reflashing
the image writes ``false`` and keeps its data in flash, where the ``const`` alone puts it.
Both are ordinary, and DDD renders what the description says.

Where a calibration parameter lives is the project's to decide, by the ``section`` DDD writes
and by the linker script, and a tool writes a parameter that stays in flash through an overlay
or an emulation memory. A project that calibrates from RAM places the object there itself,
with the startup copy that implies.

The reason a tuned constant needs the ``volatile`` is that ``const`` is a promise the
compiler is entitled to act on, and it does. Compiled with the gcc 12.2.0 of the project's
own container, ``const uint16_t Gain = 3;`` read by ``apply(x) { return x * Gain; }`` becomes
``lea eax, [rdi+rdi*2]`` at ``-O2``: the 3 has been turned into a shift and an add and no
load of ``Gain`` is left in the function. Declared ``const volatile``, the same source
compiles to ``movzx eax, WORD PTR Gain[rip]`` followed by ``imul eax, edi``, which reads the
object every time it is evaluated. This is not an optimiser level anybody can dial down: at
``-O0`` the body is ``mov eax, 3``, because the c front end substitutes the initialiser while
it parses, before an optimiser has run. Nor is it confined to scalars, since
``pick() { return Curve[2]; }`` on a ``const`` array is ``mov eax, 30`` at ``-O0`` as well.
Across translation units without link time optimisation the load does survive, but the
``const`` still allows the compiler to collapse two source level reads into one and to move
that one across an opaque call, so a value that changes while the software runs cannot be
observed to change between them - and with ``-flto`` it folds outright. Reading the parameter
once into a ram copy at startup is no escape either: ``RamGain = Gain;`` is ``mov eax, 3``.

What a tool's write then does was run as a hosted program (gcc 15.2.0, binutils 2.46) that stores
7 through the address of ``Gain`` and prints what memory holds, what ``Gain`` reads and what
``apply(1)`` returns. On an ordinary hosted build the store faults, a segmentation fault, at
``-O0``, ``-O2`` and ``-Os``, for ``const`` and ``const volatile`` alike, because both lie in
``.rodata``. With the page made writable first (``mprotect``, as an overlay or an emulation
memory makes it for a tool), a plain ``const`` object reads 3 and ``apply(1)`` returns 3 at all
three levels, while memory holds 7 at ``-O0`` and still 3 at ``-O2`` and ``-Os``. A
``const volatile`` object reads 7 and ``apply(1)`` returns 7 at all three. What a particular
target does with a store to flash is the target's to say, and was not measured.

Where the object lies is a separate question, and ``volatile`` does not answer it:
``volatile`` does not move a value to RAM on any toolchain measured. The committed ELF images
the test suite reads, built by gcc 14.2.0 (x86_64, i686, aarch64, powerpc and s390x),
arm-none-eabi-gcc 14.2.1 and clang 19.1.7, hold every ``const volatile`` object in ``.rodata``,
which is not writable, except the small ones on powerpc, which lie in ``.sdata``, a writable
section, as the plain ``const`` objects of their size do. ``readelf`` reports the flags ``A``, not
``WA``, for ``.rodata``, and ``nm`` the class ``R``, not ``D``, on every image measured but
the small objects of powerpc. Where the compiler
places such an object depends on the target and on the compiler's version, and no other
version was measured: confirm it once on the toolchain a project ships with.

.. note::
   A definition that leaves ``volatile`` out is refused as ``schema`` and does not load (see
   :doc:`consistency_checks`). No template has to spell a qualifier out: ``.definition`` and
   ``.declaration()`` compose ``const`` and ``volatile``, and a template that lays a
   declaration out itself reads the two booleans behind them, as :doc:`templates` describes.

.. warning::
   ``const volatile`` propagates into the hand-written code that reads the object. Passing a
   ``const volatile`` array to a helper declared to take a plain ``const`` pointer is
   ``error: passing argument 1 of 'sum' discards 'volatile' qualifier
   [-Werror=discarded-qualifiers]``, and casting the qualifier away is refused in turn where
   ``-Wcast-qual`` is on, so such a helper has to be re-typed rather than worked around. The
   qualifier also buys freshness at the price of coherence: the compiler has to re-read the
   object at every mention, so a set of parameters read at several points of one control
   step can straddle a calibration write and be half old and half new, and at ``-O3`` a loop
   over a ``const volatile`` gain is not vectorised at all.

Regeneration is stable
----------------------

Nothing DDD hands a template varies from run to run: there is no time stamp, no host name and
no user name anywhere in the data model, so a project can write a banner that names the
project, the description file it was generated from and the version of the tool, and be sure
that it says the same thing tomorrow. The example templates put exactly that at the top of
every file they render:

.. code-block:: c

   /*
    * ddd_globals.c
    *
    * Global variable data dictionary of project 'DemoDevice'.
    * Generated from 'demo.ddd.json' by ddd 0.11.0.
    *
    * DO NOT EDIT - every change is lost the next time DDD runs.
    */

A regeneration from unchanged inputs therefore produces byte identical output, and DDD makes
use of that fact: it renders every artefact in memory, compares it with what is already on
disk and only writes the ones that actually differ. The report says which is which, and the
exit code is unaffected:

.. code-block:: text

   $ ddd generate all examples/demo/demo.ddd.json -o build/gen -t examples/templates
   <project>: info[byte-order-defaulted]: no --byte-order and no --image was given, so the a2l states MSB_LAST, little endian, as a default; a big endian target needs --byte-order big (the BYTE_ORDER of ddd_generate in cmake), and an image states its own
   1 info
   unchanged   build/gen/ddd_globals.c
   unchanged   build/gen/ddd_globals.h
   unchanged   build/gen/ddd_types.h
   unchanged   build/gen/Controller.h
   unchanged   build/gen/SensorHub.h
   unchanged   build/gen/UserInterface.h
   unchanged   build/gen/EventLogger.h
   unchanged   build/gen/DemoDevice.a2l

This matters because of what a build system does with modification times. DDD sits at the
very bottom of the include graph - here ``ddd_types.h`` is included by every generated header,
which is included by every component - so a generator that rewrites its output on every run
invalidates the whole tree on every run, and an incremental build of a large image
degenerates into a full rebuild. With the comparison in place, only what genuinely changed is
touched. Changing the description of one variable in ``SensorHub`` shows the granularity:

.. code-block:: text

   $ ddd generate all examples/demo/demo.ddd.json -o build/gen -t examples/templates  # after the edit
   <project>: info[byte-order-defaulted]: no --byte-order and no --image was given, so the a2l states MSB_LAST, little endian, as a default; a big endian target needs --byte-order big (the BYTE_ORDER of ddd_generate in cmake), and an image states its own
   1 info
   wrote       build/gen/ddd_globals.c (updated)
   wrote       build/gen/ddd_globals.h (updated)
   unchanged   build/gen/ddd_types.h
   unchanged   build/gen/Controller.h
   wrote       build/gen/SensorHub.h (updated)
   unchanged   build/gen/UserInterface.h
   wrote       build/gen/EventLogger.h (updated)
   wrote       build/gen/DemoDevice.a2l (updated)

``Controller.h`` and ``UserInterface.h`` were left alone because neither component declares
that variable, so neither of those components has to be recompiled. ``EventLogger.h`` was
rewritten because ``EventLogger`` reads it and the description text appears in the comment on
its declaration. This granularity is a property of the templates as much as of the tool: a
project that renders one header for everybody instead of one per component gets a correct
build and a coarser one, and that trade is its to make.

``--dry-run`` performs the whole comparison and writes nothing, which answers the question a
ci job asks when the generated code is committed to the repository: is what is checked in
still what the descriptions produce? Note that the exit code continues to report the
consistency checks and nothing else, so a job using it this way has to read the report rather
than the status. Here the output directory did not exist yet, which is why every line says
``created``:

.. code-block:: text

   $ ddd generate all examples/demo/demo.ddd.json -o build/gen -t examples/templates --dry-run
   <project>: info[byte-order-defaulted]: no --byte-order and no --image was given, so the a2l states MSB_LAST, little endian, as a default; a big endian target needs --byte-order big (the BYTE_ORDER of ddd_generate in cmake), and an image states its own
   1 info
   would write build/gen/ddd_globals.c (created)
   would write build/gen/ddd_globals.h (created)
   would write build/gen/ddd_types.h (created)
   would write build/gen/Controller.h (created)
   would write build/gen/SensorHub.h (created)
   would write build/gen/UserInterface.h (created)
   would write build/gen/EventLogger.h (created)
   would write build/gen/DemoDevice.a2l (created)

A run that does write writes every artefact or none. Each artefact the run has to write -
an unchanged one is never touched, as above - is staged beside its target under the name
``<target>.ddd-staging``, and only once every one of them is staged are they renamed into
place, one after the other. A failure to write one - a disk that filled up, a directory that
stopped being writable - therefore leaves the others as they were, except one the run had already
renamed over a file that existed before it, which keeps its new content, and a fifo or a device it
had already written through, which keeps what reached it; the failure names the artefact and is a
usage error. The staging name is fixed rather than random so that a staging file a crashed run
left behind is taken away rather than accumulated, and it is a name no artefact of a project would
carry: ``.tmp`` is one people give real files. Since the name is DDD's own, what stands there is
looked at first: a regular file or a symbolic link there is taken away, the link never followed,
and the stage is made afresh, so that nothing is ever written through it; whatever else stands at
that name - a directory - fails the run at once, naming the artefact.

A target that is a symbolic link is followed: the file it names is the one written, staged
beside it and renamed onto it, so that the link stays a link rather than turning into a copy
while the file it named keeps its old bytes. A file that is there keeps its mode, and its owner
and group where the run may give them, since the stage renamed onto it would otherwise carry
the run's own: a file kept read-only stays read-only, and one kept from all but its group stays
so. On Windows a read-only file refuses the rename onto it, and the run fails naming it. A
target that is no regular file - a fifo, or a device such as ``/dev/null`` or ``NUL`` - is
written through, with no stage and no rename, since a regular file renamed over it would leave a
fifo's reader with nothing and replace a device; it is reported ``updated``, what it held being
nothing a run reads. A directory where a file is to go is no file to write through: the write
is refused at once, with nothing tried again, and the run stops there with an error naming it.
All of this holds of every file written the way an artefact is: the ``--dictionary`` of a run,
and what ``ddd dump -o``, ``ddd build-info -o`` and ``ddd tool from-elf -o`` write.

.. _what-a-run-owns:

What a run owns
---------------

``ddd generate`` owns its output directory. It records the files it wrote there in
``.ddd-manifest.json`` beside them, and the next run removes the recorded files it no longer
writes, saying so:

.. code-block:: text

   $ ddd generate all examples/demo/demo.ddd.json -o build/gen -t examples/templates  # after the component left
   ...
   wrote       build/gen/ddd_globals.c (updated)
   ...
   removed     build/gen/EventLogger.h

A header left behind would do harm. What a run writes follows from the descriptions, so the
header of a component that leaves the project is written no more, and as long as it stayed there,
on the include path of every component, a translation unit would go on compiling against the
interface of a component the project no longer contains. The build cannot take it away: the cmake
module declares the per-component files of the components an image links, under the names it
reads when the build is configured, and the file of a component that has left is one nothing
declares any more (see :doc:`build_integration`).

Three rules bound what a run can remove. **Only files DDD itself wrote are ever removed**: a file
the manifest does not name - a header checked in beside the generated ones, a note, an object
file of an earlier build - is not DDD's, and stays however stale it looks. The manifest also
records a digest of the bytes each file was written with, and a file it names that no longer
holds those bytes - edited or replaced by hand, or renamed into place by a run that then
failed - or that cannot be read is not taken back either: the run leaves it in place, says so
in a note, and records it no longer, so that no later run takes it back:

.. code-block:: text

   $ ddd generate all examples/demo/demo.ddd.json -o build/gen -t examples/templates  # after EventLogger.h was edited, and the component left
   ...
   note: 'build/gen/EventLogger.h' does not hold the bytes ddd recorded for it, or cannot be read: it is left in place, and no longer recorded

A recorded file is weighed by what it is on the disk rather than by its spelling alone: a disk
that does not tell case apart names one file both ``Sensor.h`` and ``SENSOR.h``, and a run that
writes it under one name does not take it back under the other.

**Nothing that DDD knows the run read is removed**, though DDD wrote it: a header that a template
now includes, or a module that a plugin now imports, has become one of the project's sources (see
:ref:`what-a-run-reads`). The run leaves it in place and records it no longer, and the note says so:

.. code-block:: text

   $ ddd generate c project.ddd.json -o templates -t templates  # after limits.h.jinja2 was taken away, and a template included limits.h
   ...
   note: 'templates/limits.h' is a file this run read: it is left in place, and no longer recorded

And **only the artefacts the run produced** are weighed: ``ddd generate a2l`` into the directory
a ``generate all`` filled regenerates the a2l without touching the c sources the image was built
from, which is the whole point of the two-run flow (:doc:`build_integration`), and the same
holds for a run that subtracts an artefact with ``--without`` and for a plugin a project has
stopped naming. The manifest is written in the same all-or-nothing step as the artefacts and
renamed after them and after the removals, so a run that fails before its manifest is in place
leaves the previous record describing what is still on disk, a file that could not be removed
stays recorded for the next run to take back, and a run that changes nothing rewrites nothing -
the manifest included. Once the manifest's own rename is made, the run is whole: an interrupt
arriving then leaves the manifest and the files in place, though the run still ends as
interrupted. ``--dry-run`` says what it would remove and removes nothing. Once its manifest is
in place, a run that writes also takes away the staging file a run killed before it was done
left beside a file the manifest names, or beside the manifest itself: such a file is DDD's by
its name, and a run that no longer writes the file beside it would otherwise never reach it. A
run that fails before then takes away no such file but the one at the name of a stage it makes
itself, which every run that stages a file takes away first; a dry run takes none away.

The manifest is a small json document, one entry per file, naming the artefact that wrote it
and the SHA-256 of the bytes written, or found there unchanged (shortened here):

.. code-block:: json

   {
     "format": 2,
     "files": {
       "Controller.h": {"artefact": "c", "sha256": "c1b70464…"},
       "DemoDevice.a2l": {"artefact": "a2l", "sha256": "3043e9d0…"},
       "DemoDevice.dictionary.json": {"artefact": "--dictionary", "sha256": "690d9615…"},
       "ddd_globals.c": {"artefact": "c", "sha256": "4ebf9855…"}
     }
   }

It is bookkeeping rather than an artefact, so it is not reported among the files a run wrote,
and a ``format`` this version does not know is one it declines rather than misreads: such a run
removes nothing and records what it wrote. A manifest of ``format`` 1, which a DDD before this
one kept without digests, is read for its names alone: the run removes none of its files either,
having no bytes to weigh them against, and records what it wrote. Nothing but DDD is meant to
read it, and one directory holds one: two ``ddd generate`` runs sharing an output directory - a
thing to avoid for other reasons, since each would overwrite the other's artefacts - would each
take back what the other wrote of the artefacts they share. Two runs into one directory at once
are not supported, even of artefacts that share no file - ``ddd generate c`` and
``ddd generate a2l``, say, started together: they share the manifest, which each may read before
the other has written it, and its stage, which both write under one name, so one of the two can
fail, and the manifest left behind can name the files of one run alone - a file it leaves out is
one no later run removes. The cmake module never starts its two runs at once: the a2l's step
after the link waits for the image, which is built from what the generation before the link
wrote (see :doc:`build_integration`).

a2l
---

The second artefact is the a2l, the ASAM MCD-2 MC description that lets a measurement and
calibration tool display and tune the data of a running target. It has a page of its own,
:doc:`a2l`, which says which record each object becomes, where the addresses come from and what
the file leaves to the project.
