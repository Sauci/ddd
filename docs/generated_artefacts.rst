Generated artefacts
===================

``ddd generate`` runs every consistency check first and only then hands the resolved data
dictionary to the backends, because generating from a project whose components disagree
would produce code that compiles and links and is nevertheless wrong; ``--force`` overrides
that refusal where the checks ran - a file that cannot be read or does not fit its format
leaves no dictionary to hand over - for the case where somebody needs to look at the output
of a project that is still being assembled. What comes out is c code - the definition of every
global variable and the declarations each component is allowed to see - and the a2l description that
measurement and calibration tools read. The two backends never see each other: the c backend does
not know that a2l exists, the a2l backend does not know what a ``uint16_t`` is called, and both
consume the same :doc:`data dictionary </data_dictionary>`.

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
       declared object and a duplicate definition elsewhere fails at link time. A project
       that declares no object at all - an image whose components are not registered yet -
       gets a file carrying one typedef and no storage, because ISO C forbids a translation
       unit with nothing in it and the warning set below treats that as an error.
   * - ``{component}.h.jinja2``
     - One header per component - ``Controller.h``, ``SensorHub.h``, ``UserInterface.h`` and
       ``EventLogger.h`` for the demo - carrying the objects that component declared and
       nothing else. This is the file a component includes, and it is where the access rules
       are enforced.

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
a component cannot write a variable that belongs to somebody else. That is enforced by not
letting it *see* the variable in the first place: a component includes its own header, the
header declares the objects that component declared, and a reference to any other global is an
undeclared identifier that the compiler rejects. The header of ``UserInterface`` looks like
this:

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
is responsible for it. The locals of ``UserInterface`` appear in this header and in no other,
which is exactly what ``local`` means - and it is worth stressing that ``local`` is a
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

Visibility stops a component from touching a variable it never declared, but it does not
stop it from writing to one it declared as an ``input``. The generated headers do not try to:
every declaration of an object carries the qualifiers its definition carries and no others,
so a consumer sees ``extern int16_t ValueF;`` where ``ddd_globals.c`` defines
``int16_t ValueF = -400;``. A header that declared the input ``const`` instead would leave two
declarations of one object that disagree about their qualifiers, which c leaves undefined, and
an optimising compiler may then read the variable once where its producer writes it in
between. A write to a variable owned by somebody else is a matter for review.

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
three levels, while memory holds 7 at ``-O0`` and still 3 at ``-O2`` and ``-Os``. A ``const volatile`` object reads 7 and ``apply(1)`` returns 7 at all
three. What a particular target does with a store to flash is the target's to say, and was not
measured.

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

Where a calibration parameter lives is the project's to decide, by the ``section`` DDD writes
and by the linker script, and a tool writes a parameter that stays in flash through an overlay
or an emulation memory. A project that calibrates from RAM places the object there itself,
with the startup copy that implies.

DDD states no preference between the two answers and reports nothing about the choice. There
is nothing in a description it could derive one from - unlike the limits, which follow from
the datatype and the conversion - and the two answers have different costs, of which only the
project knows which it is paying. A project that tunes calibration data in a running ecu
writes ``true`` and arranges the placement; a project that changes a constant by reflashing
the image writes ``false`` and keeps its data in flash, where the ``const`` alone puts it.
Both are ordinary, and DDD renders what the description says.

.. note::
   Because the key is required and has no default, a description written before it existed
   gains it on every definition of every kind. There is no phase-in: an omitted ``volatile``
   is reported by the ``schema`` check, one of the eight whose severity ``-W`` refuses to
   relax, so ``-W schema=warning`` does not buy a project the time to migrate one component
   at a time. Templates need no change at all, because no template spells a qualifier out:
   ``.definition`` and ``.declaration()`` compose it, and a template that lays a declaration
   out itself reads the two booleans behind it, as :doc:`templates` describes.

.. warning::
   ``const volatile`` propagates into the hand-written code that reads the object. Passing a
   ``const volatile`` array to a helper declared to take a plain ``const`` pointer is
   ``error: passing argument 1 of 'sum' discards 'volatile' qualifier
   [-Werror=discarded-qualifiers]``, and casting the qualifier away is refused in turn by
   ``-Wcast-qual``, which the flag set above includes, so such a helper has to be re-typed
   rather than worked around. The qualifier also buys freshness at the price of coherence:
   the compiler has to re-read the object at every mention, so a set of parameters read at
   several points of one control step can straddle a calibration write and be half old and
   half new, and at ``-O3`` a loop over a ``const volatile`` gain is not vectorised at all.

Regeneration is stable
~~~~~~~~~~~~~~~~~~~~~~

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
place, one after the other. A failure
to write one - a disk that filled up, a directory that stopped being writable - therefore
leaves the others as they were, except one the run had already renamed over a file that
existed before it, which keeps its new content, and a fifo or a device it had already written
through, which keeps what reached it; the failure names the artefact and is a usage error. The
staging name is fixed rather than random so that a staging file a crashed run left behind is
taken away rather than accumulated, and it is a name no artefact of a project would carry:
``.tmp`` is one people give real files. Since the name is DDD's own, what stands there is
looked at first: a regular file or a symbolic link there is taken away, the link never followed,
and the stage is made afresh, so that nothing is ever written through it; whatever else stands
at that name - a directory - fails the run at once, naming the artefact.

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
~~~~~~~~~~~~~~~

A run writes what it renders, and what it renders follows from the descriptions - so a
component that leaves a project simply stops being rendered. Its header used to stay where
the last run had put it, on the include path of every component, and a translation unit went
on compiling against the interface of a component the project no longer contains. The build
did not clean that up either: the cmake module declares the per-component files of the
components an image links, under the names it reads when the build is configured, and the
file of a component that has left is one nothing declares any more (see
:doc:`build_integration`).

So ``ddd generate`` owns its output directory. It records the files it wrote there in
``.ddd-manifest.json`` beside them, and the next run removes the recorded files it no longer
writes, saying so:

.. code-block:: text

   $ ddd generate all examples/demo/demo.ddd.json -o build/gen -t examples/templates  # after the component left
   ...
   wrote       build/gen/ddd_globals.c (updated)
   ...
   removed     build/gen/EventLogger.h

Two rules bound what that can reach. **Only files DDD itself wrote are ever removed**: a file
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

The second artefact is the ASAM MCD-2 MC description, better known by the extension of its
files, and it is what lets a measurement and calibration tool display and tune the data of a
running target. DDD writes **ASAP2 1.6.1** and says so on the second line of the file:

.. code-block:: text

   /* DemoDevice.a2l - generated from 'DemoDevice' by ddd 0.11.0. DO NOT EDIT. */
   ASAP2_VERSION 1 61
   /* written with no address source: every address below is 0x00000000 */

   /begin PROJECT DemoDevice "Demonstration project showing every kind of data object"

     /begin HEADER "Demonstration project showing every kind of data object"
       PROJECT_NO DemoDevice
       VERSION "generated by ddd 0.11.0"
     /end HEADER

     /begin MODULE DemoDevice "Demonstration project showing every kind of data object"

       /begin MOD_COMMON "global variables of DemoDevice"
         BYTE_ORDER MSB_LAST
         ALIGNMENT_BYTE 1
         ALIGNMENT_WORD 2
         ALIGNMENT_LONG 4
         ALIGNMENT_INT64 8
         ALIGNMENT_FLOAT32_IEEE 4
         ALIGNMENT_FLOAT64_IEEE 8
       /end MOD_COMMON

Before that first line the file carries a UTF-8 byte order mark, which is the only encoding
declaration ASAP2 1.6.1 has: section 1.5 of the standard tells a reader to detect the encoding
from such a mark and to fall back to ISO-8859-1 where there is none, and the ``ENCODING``
keyword that would state it in words arrives only with 1.7. Without it a unit as ordinary as
``°C``, written as the utf-8 DDD writes everywhere, reaches a calibration tool as ``Â°C`` or
stops its parser. The a2l is the one generated file that carries a mark; the c sources and the
dumped dictionary stay utf-8 without one, because a compiler and a json reader already know
what they are reading.

The whole project becomes a single ``MODULE`` named after the project, which is the right
granularity here: a module is what a calibration tool connects to, and the components of the
image are one target, not several. ``BYTE_ORDER`` follows ``--byte-order``, which writes
``MSB_LAST`` for ``little`` (the default) and ``MSB_FIRST`` for ``big``; a run that gives
neither the option nor an image says at ``info``, as ``byte-order-defaulted``, that it
assumed little endian (cmake's ``BYTE_ORDER`` is the same choice). The alignment values are
the natural alignment of each width by default, which is what a compiler targeting a modern
core does unless it is told to pack. With ``--image`` the 64 bit ones come from the image's
machine: ``ALIGNMENT_INT64`` and ``ALIGNMENT_FLOAT64_IEEE`` are 4 for an i386 image, which
aligns a 64 bit scalar to 4. For a machine and ABI the tool holds no alignment rule for, the
defaults stand. The a2l is written by the ``a2l`` and ``all`` artefacts, and
it is named after the project, so ``DemoDevice`` produces ``DemoDevice.a2l``.

A project that declares a :doc:`constant vocabulary <file_formats/constants>` gets a
``MOD_PAR`` after the ``MOD_COMMON``, stating one ``SYSTEM_CONSTANT`` per declared constant
in name order, both halves quoted as the format wants them; a project that declares none
gets no empty block. The records themselves still spell every size as a resolved number,
because a ``MATRIX_DIM`` accepts no symbol where it expects a count - the ``MOD_PAR`` is
where a downstream tool finds the name and the value it stands for:

.. code-block:: text

       /begin MOD_PAR "named constants of PumpDevice"
         SYSTEM_CONSTANT "PRESSURE_CELLS" "8"
         SYSTEM_CONSTANT "TREND_SAMPLES" "16"
       /end MOD_PAR

What is emitted for what
~~~~~~~~~~~~~~~~~~~~~~~~

Every object that ends up in the file - which is every object of the project unless its
description asks otherwise, see `Keeping an object out of the a2l`_ - becomes exactly one
record, and the kind of the object decides which. Two structure members are the exception
and produce no record at all: a ``bits`` member, which waits for a build that can report
where its bits sit, and a member of an :doc:`external type <file_formats/types>`, because
the format cannot describe storage whose layout DDD does not know; neither appears in any
``GROUP`` either.

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - record
     - emitted for
   * - ``MEASUREMENT``
     - every ``measurement``; a string one as the byte array it is, with an ``ANNOTATION``
   * - ``CHARACTERISTIC ... VALUE``
     - every ``parameter``
   * - ``CHARACTERISTIC ... VAL_BLK``
     - every ``value_block`` that is not a string
   * - ``CHARACTERISTIC ... ASCII``
     - every ``value_block`` under a string conversion, with a ``NUMBER``
   * - ``CHARACTERISTIC ... CURVE``
     - every ``curve``
   * - ``CHARACTERISTIC ... MAP``
     - every ``map``
   * - ``AXIS_PTS``
     - every ``axis``
   * - ``RECORD_LAYOUT``
     - one per datatype and storage category actually used
   * - ``COMPU_METHOD``
     - one per distinct combination of conversion, unit **and** display format
   * - ``COMPU_VTAB``
     - one per enum conversion a record in the file refers to
   * - ``GROUP``
     - one per component that exports at least one object

The record layouts and the compu methods are shared rather than repeated per object, because
they describe *how* a value is stored and scaled rather than *which* value it is, and two
objects that agree on both have no reason to carry two copies. The eight calibration objects
of the demo share five record layouts, and its twenty-three objects share eight compu methods:

.. code-block:: text

       /begin RECORD_LAYOUT RL_AXIS_UWORD
         AXIS_PTS_X 1 UWORD INDEX_INCR DIRECT
       /end RECORD_LAYOUT

       /begin RECORD_LAYOUT RL_VALUES_SBYTE
         FNC_VALUES 1 SBYTE ROW_DIR DIRECT
       /end RECORD_LAYOUT

An axis deposits its break points with ``AXIS_PTS_X ... INDEX_INCR``, meaning the points are
stored in increasing index order, one after the other; a parameter, value block, curve or map
deposits its values with ``FNC_VALUES ... ROW_DIR``, meaning row wise, which is how c lays
out a multidimensional array. Both use ``DIRECT`` addressing, since the generated c
declaration is the array itself and not a pointer to it.

A curve, map or axis whose ``point_counts`` resolves to ``leading`` deposits differently: one
``NO_AXIS_PTS_X`` (and, for a map, ``NO_AXIS_PTS_Y``) ahead of the data, each in the object's
own datatype, in a layout of its own -

.. code-block:: text

       /begin RECORD_LAYOUT RL_MAP_COUNTED_ULONG
         NO_AXIS_PTS_X 1 ULONG
         NO_AXIS_PTS_Y 2 ULONG
         FNC_VALUES 3 ULONG ROW_DIR DIRECT
       /end RECORD_LAYOUT

matching the c declaration that puts the counts first. No ``STATIC_RECORD_LAYOUT`` is written:
without it, a tool that lets an engineer remove points compacts the data behind the new count,
which is what a routine computing ``y * nx + x`` from the stored count expects, and
``STATIC_RECORD_LAYOUT`` would say the shape never changes. A curve or map that references its
axis with ``COM_AXIS`` still carries its own ``NO_AXIS_PTS_X``, one for its axis' points -
redundant with the axis' own count, but the image stores it, and the only other truthful
description of those bytes would be ``RESERVED``. An object that never states the key, or
states ``none``, keeps the plain ``RL_VALUES_<T>`` and ``RL_AXIS_<T>`` unchanged.

The records share a skeleton. A measurement is written as its name, its long identifier, the
a2l datatype, the compu method, a resolution and an accuracy field, and the lower and upper
physical limits:

.. code-block:: text

       /begin MEASUREMENT ValueF "Signed measurement with a fixed point conversion"
         SWORD CM_LIN_DEGC 0 0 -40 150
         ECU_ADDRESS 0x00000000
         SYMBOL_LINK "ValueF" 0
       /end MEASUREMENT

The long identifier is the ``description`` of the object, falling back to its name when there
is none, so the free text written once in the json is what the calibration engineer reads in
the tool. Resolution and accuracy are written as ``0`` because DDD describes the conversion
exactly and has nothing approximate to declare. The limits are the physical ``limits`` of the
object, either as the description gave them or derived from the datatype and the conversion
when it did not - ``ValueF`` is an ``sint16`` scaled by ``0.1``, and the description restricts
it to -40 .. 150 degC. A measurement with ``dimensions`` also carries a ``MATRIX_DIM`` - the
demo's array measurement is written as

.. code-block:: text

       /begin MEASUREMENT ValueB "Array measurement with four elements"
         UWORD CM_LIN_V 0 0 0 65.535
         ECU_ADDRESS 0x00000000
         SYMBOL_LINK "ValueB" 0
         MATRIX_DIM 4 1 1
       /end MEASUREMENT

and a ``FORMAT`` or a ``DISPLAY_IDENTIFIER`` is appended in the same way when the
description asks for one under its ``a2l`` key.

Last inside the record comes the DAQ event, written for a measurement whose
:doc:`raster <file_formats/rasters>` resolves to one - its own ``raster`` key, or the default
its producing component states. The demo declares none, so this example comes from
``examples/vocabulary``, whose ``PumpSpeed`` names the ``1ms`` raster that the project's
rasters file put on event channel 0:

.. code-block:: text

       /begin MEASUREMENT PumpSpeed "Measured pump speed, written by the speed capture interrupt"
         UWORD CM_IDENT_RPM 0 0 0 65535
         ECU_ADDRESS 0x00000000
         SYMBOL_LINK "PumpSpeed" 0
         /begin IF_DATA XCP
           /begin DAQ_EVENT VARIABLE
             /begin DEFAULT_EVENT_LIST
               EVENT 0
             /end DEFAULT_EVENT_LIST
           /end DAQ_EVENT
         /end IF_DATA
       /end MEASUREMENT

The block names the event *channel number* and not the raster, because that is what an a2l
refers to an event by; the module level ``DAQ`` list that gives the channels their names
describes the target's XCP implementation rather than its data, and comes from whatever
configures the stack. It is a ``DEFAULT_EVENT_LIST`` rather than a fixed one, so the raster
is the event a calibration tool preselects and not the only one it will accept. A
measurement that resolves to no raster - and every measurement of a project that declares
none - carries no ``IF_DATA`` block at all, exactly as before rasters existed.

Conversions, and why ``COEFFS`` looks inverted
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A ``COMPU_METHOD`` is created per distinct combination of conversion, unit and display
format. The unit is part of the key because two objects scaled by the same factor but
measured in different units are not the same conversion to a calibration tool - one displays
``Hz`` and the other ``%``:

.. code-block:: text

       /begin COMPU_METHOD CM_LIN_HZ "phys = raw * 0.25 + 0"
         RAT_FUNC "%8.3" "Hz"
         COEFFS 0 1 0 0 0 0.25
       /end COMPU_METHOD

       /begin COMPU_METHOD CM_LIN_PCT "phys = raw * 0.5 + 0"
         RAT_FUNC "%8.3" "%"
         COEFFS 0 1 0 0 0 0.5
       /end COMPU_METHOD

The generated names are derived from the conversion and the unit, so ``CM_LIN_HZ`` is
readable in a tool rather than being a serial number, and a unit that is not a valid
identifier is transliterated - ``%`` becomes ``PCT``, ``m/s^2`` becomes ``M_PER_S2``. When two
different conversions share a unit, the second one gets a numeric suffix; the demo carries
both ``CM_LIN_PCT`` (factor 0.5) and ``CM_LIN_PCT_2`` (factor 0.1). The unsuffixed name goes
to the object whose record the file writes first: the measurements, then the axes, then the
other calibration objects, curves and maps among them, each in the dictionary's order, with the members of structures after the plain
objects of their kind. A measurement that comes before an axis in the file therefore keeps the
plain name, whatever the axis's curve is called. The display format is the
third part of the key, because a method carries exactly one: it is derived from the datatype
and the conversion - ``%8.0`` where every physical value is whole, ``%8.3`` otherwise - so an
integer and a float object scaled the same way in the same unit get a method each, with the
same coefficients and the suffix telling them apart.

The ``COEFFS`` line is the part that surprises everybody who reads an a2l for the first time.
A description says ``{"kind": "linear", "factor": 0.25, "offset": 0.0}``, which means
``physical = raw * factor + offset``, and yet the coefficients written out are
``0 1 0 0 0 0.25``. The reason is that ``RAT_FUNC`` describes the conversion in the *other*
direction.

Writing ``RAT_FUNC`` for a linear conversion is a choice. The standard (ASAP2 1.6.1, the
``COMPU_METHOD`` record) says to use the conversion type ``LINEAR`` for linear functions, and
``COEFFS_LINEAR a b`` states ``physical = a * raw + b``, the description's own direction,
which would leave nothing to explain here. DDD writes ``RAT_FUNC`` anyway and keeps
doing so: a file written by an earlier version keeps the
type of its methods, and the choice is not an option of the tool.

Its six coefficients ``a b c d e f`` define

.. code-block:: text

   raw = (a * phys^2 + b * phys + c) / (d * phys^2 + e * phys + f)

which is the formula a calibration tool needs when the user types a physical value and the
tool has to work out the bit pattern to write into the target. Substituting the linear case
``phys = raw * factor + offset``, and therefore ``raw = (phys - offset) / factor``, gives
``a = 0``, ``b = 1``, ``c = -offset``, ``d = 0``, ``e = 0``, ``f = factor`` - so the factor
appears in the denominator slot and the offset appears negated. A conversion with a non-zero
offset makes that visible: ``{"factor": 0.25, "offset": -40.0}`` becomes

.. code-block:: text

       /begin COMPU_METHOD CM_LIN_DEGC "phys = raw * 0.25 + -40"
         RAT_FUNC "%8.3" "degC"
         COEFFS 0 1 40 0 0 0.25
       /end COMPU_METHOD

which is why the description string of the record spells the forward formula out: the
``COEFFS`` line is correct but unreadable, and the human reading the file should not have to
invert a rational function in their head to find out that the raw value 0 means -40 degC.

An identity conversion becomes an ``IDENTICAL`` compu method carrying the unit, and an
identity conversion on an object that has no unit either becomes no compu method at all - the
literal keyword ``NO_COMPU_METHOD``, since there is nothing to convert and nothing to
display:

.. code-block:: text

       /begin COMPU_METHOD CM_IDENT_DEGC "physical value in degC"
         IDENTICAL "%8.3" "degC"
       /end COMPU_METHOD

       /begin MEASUREMENT ValueI "Bit coded measurement written by the user interface"
         ULONG NO_COMPU_METHOD 0 0 0 4294967295
         ECU_ADDRESS 0x00000000
         SYMBOL_LINK "ValueI" 0
       /end MEASUREMENT

The display format of a generated compu method is ``%8.0`` when both the datatype and the
conversion are integral and ``%8.3`` otherwise. That is a default rather than a claim about
the value: no decimals on a plain counter avoids a column of ``.000``, and three decimals on
a value scaled by 0.25 or 0.001 shows something rather than rounding it to nothing. Where it
matters, say so per object with ``"a2l": {"format": "..."}``, which adds a ``FORMAT`` line to
that record and overrides the compu method for it.

Enumerations
~~~~~~~~~~~~

An enum conversion becomes a verbal table, so that the calibration tool shows
``STATE_DEGRADED`` where the target holds a 3. The table is a ``COMPU_VTAB``, referenced by a
``COMPU_METHOD`` of type ``TAB_VERB``, and it pairs each raw value with the name of its
enumerator - the same names that became the members of ``StateA_t`` in the generated c code,
so that the identifier the c code uses and the text the calibration tool displays are one and
the same string:

.. code-block:: text

       /begin COMPU_VTAB VTAB_StateA_t "values of StateA_t" TAB_VERB 5
         0 "STATE_OFF"
         1 "STATE_INIT"
         2 "STATE_ACTIVE"
         3 "STATE_DEGRADED"
         15 "STATE_FAULT"
       /end COMPU_VTAB

       /begin COMPU_METHOD CM_StateA_t "verbal conversion for StateA_t"
         TAB_VERB "%8.0" ""
         COMPU_TAB_REF VTAB_StateA_t
       /end COMPU_METHOD

       /begin MEASUREMENT StateA "Measurement with a verbal conversion table"
         UBYTE CM_StateA_t 0 0 0 15
         ECU_ADDRESS 0x00000000
         SYMBOL_LINK "StateA" 0
       /end MEASUREMENT

The table is written once per enum name rather than once per object, which is the direct
consequence of ``enum-conflict`` being an error: because the project cannot contain two
different definitions of ``StateA_t``, one table can serve every object that uses it. The
upper limit of ``StateA`` is 15 rather than 255, because the limits of an enum-converted
object default to the range its enumerators actually span, and offering the calibration
engineer values that mean nothing is worse than offering too few.

Strings
~~~~~~~

A string conversion becomes one of two records, and which one depends on the kind rather than
on anything about the text itself: a value block becomes a ``CHARACTERISTIC`` of type
``ASCII``, and a measurement stays the byte array it is, with an ``ANNOTATION`` saying why -
no version of ASAP2 has a string measurement. Both records, and the reasoning behind them, are
on the :doc:`conversions page <file_formats/conversions>`.

.. code-block:: text

       /begin CHARACTERISTIC SoftwareLabel "Software label of the controller, as text"
         ASCII 0x00000000 RL_VALUES_UBYTE 0 NO_COMPU_METHOD 0 255
         SYMBOL_LINK "SoftwareLabel" 0
         NUMBER 16
       /end CHARACTERISTIC

Arrays, ``MATRIX_DIM``, and the reversed index order
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

An array shaped measurement or value block gets a ``MATRIX_DIM``, and this is the one place
where the a2l does not simply repeat what the c declaration says. **ASAP2 lists the fastest
running index first, c declares it last.** A declaration of

.. code-block:: c

   uint8_t Table[2][3];

is two rows of three elements: the second subscript is the one that walks over consecutive
addresses, so it is the fastest running index, and it is written last in c. ASAP2 wants the
dimensions in the opposite order, so DDD reverses them:

.. code-block:: text

       /begin MEASUREMENT Table "Two rows of three columns"
         UBYTE NO_COMPU_METHOD 0 0 0 255
         ECU_ADDRESS 0x00000000
         SYMBOL_LINK "Table" 0
         MATRIX_DIM 3 2 1
       /end MEASUREMENT

Emitting ``2 3 1`` instead would describe a transposed object, and the failure mode of that
mistake is nasty: the file parses, the tool connects, the display fills with plausible
numbers, and every element but the diagonal ones is read from the wrong address. This is
worth internalising when comparing a generated a2l against a hand-written one, because a
hand-written file that was never validated against a transposed table is exactly where the
discrepancy tends to hide.

``MATRIX_DIM`` in 1.6.1 carries exactly three values, so a one dimensional array is padded
with ones - the demo's ``ValueB[4]`` becomes ``MATRIX_DIM 4 1 1``. An object with more than
three dimensions cannot be expressed at all in this version. DDD writes all of its dimensions
anyway, which is what ASAP2 1.7 expects and what a 1.7 reader will understand, and reports
the situation rather than silently truncating:

.. code-block:: text

   $ ddd generate all cube.ddd.json -o build/gen -t templates -W unused-output=ignore
   cube.ddd.json#component.interface[0].definition: warning[a2l-unrepresentable]: 'Cube' has 4 dimensions, but the MATRIX_DIM of ASAP2 1.6.1 carries 3; the extra dimensions are written out and only a 1.7 reader understands them
   <project>: info[byte-order-defaulted]: no --byte-order and no --image was given, so the a2l states MSB_LAST, little endian, as a default; a big endian target needs --byte-order big (the BYTE_ORDER of ddd_generate in cmake), and an image states its own
   1 warning, 1 info
   wrote       build/gen/ddd_globals.c (created)
   ...

The record that comes out of it carries all four dimensions, again reversed, which is what a
1.7 reader expects and more than a 1.6.1 reader is specified to handle:

.. code-block:: text

       /begin MEASUREMENT Cube "Cube"
         UBYTE NO_COMPU_METHOD 0 0 0 255
         ECU_ADDRESS 0x00000000
         SYMBOL_LINK "Cube" 0
         MATRIX_DIM 5 4 3 2
       /end MEASUREMENT

Of the characteristics, only a value block carries a ``MATRIX_DIM``. A curve and a map do
not, because their shape follows from the axes they refer to and the number of points is
already stated in each ``AXIS_DESCR``; writing it a second time would create a second place
for the same fact to be wrong. A parameter is a scalar and has no shape to describe.

A curve, a map and their shared axes
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

An axis becomes an ``AXIS_PTS`` record, which is an object in its own right: it has an
address, break points stored in the target, and its own conversion and limits. The
``input`` of the axis - the measurement whose value selects the position along it - becomes
the input quantity of the record:

.. code-block:: text

       /begin AXIS_PTS AxisA "Shared axis indexed by ValueE"
         0x00000000 ValueE RL_AXIS_UWORD 0 CM_LIN_HZ 6 0 8000
         SYMBOL_LINK "AxisA" 0
       /end AXIS_PTS

The fields after the name and the long identifier are the address, the input quantity, the
record layout the points are deposited in, a maximum difference of ``0``, the compu method,
the maximum number of axis points, and the physical limits. The maximum is the ``size`` the
description gave, because the array generated for the axis is exactly that long and there is
no room for a calibration tool to add a point. An axis whose description gives no ``input``
gets the keyword ``NO_INPUT_QUANTITY`` instead of a name, and so does one whose ``input``
names something the dictionary being written does not carry - which the checks leave in no
project DDD resolves itself, only in a dictionary read back from a dump or written by another
producer, where a name no record answers to would make the whole module invalid.

A curve or a map then refers to that axis instead of carrying its own copy of the break
points. The reference is an ``AXIS_DESCR`` of attribute ``COM_AXIS`` - a *common* axis, one
shared between several characteristics - plus an ``AXIS_PTS_REF`` naming the record above:

.. code-block:: text

       /begin CHARACTERISTIC CurveA "Calibratable curve over AxisA"
         CURVE 0x00000000 RL_VALUES_UWORD 0 CM_LIN_MS 0 655.35
         SYMBOL_LINK "CurveA" 0
         /begin AXIS_DESCR
           COM_AXIS ValueE CM_LIN_HZ 6 0 8000
           AXIS_PTS_REF AxisA
         /end AXIS_DESCR
       /end CHARACTERISTIC

       /begin CHARACTERISTIC MapA "Calibratable map over AxisA and AxisB"
         MAP 0x00000000 RL_VALUES_SBYTE 0 CM_LIN_PCT -64 63.5
         SYMBOL_LINK "MapA" 0
         /begin AXIS_DESCR
           COM_AXIS ValueE CM_LIN_HZ 6 0 8000
           AXIS_PTS_REF AxisA
         /end AXIS_DESCR
         /begin AXIS_DESCR
           COM_AXIS ValueA CM_LIN_PCT 4 0 100
           AXIS_PTS_REF AxisB
         /end AXIS_DESCR
       /end CHARACTERISTIC

The shared axis is the point of the exercise: ``CurveA`` and ``CurveB`` are declared by
different components and both refer to ``AxisA``, so the six break points exist once in the
target and recalibrating them moves both curves at the same time, which is what a shared
break point set is supposed to mean. For a map the ``AXIS_DESCR`` records appear in x, y
order, which pairs with the c declaration ``const int8_t MapA[4][6]`` - six columns along the
x axis, four rows along the y axis, deposited ``ROW_DIR``.

An axis and the measurement named by its ``input`` are one quantity, and the a2l writes the
conversion of each: ASAP2 1.6.1 expects them to lead to the same result. Two units that differ,
an axis in ``Hz`` over a measurement in ``rpm``, are reported as ``input-mismatch``, a warning
that names both conversions where they differ besides the units; one unit over two datatypes
is no finding.

.. warning::
   A referenced object is **always** exported, whatever its description says. An
   ``AXIS_PTS_REF`` pointing at an axis that was kept out of the file, or an input quantity
   naming a measurement that was, is a dangling reference, and a dangling reference does not
   make the file smaller - it makes it invalid, and a calibration tool will refuse the whole
   module rather than the one record. DDD therefore starts from the objects marked for export
   and pulls in whatever they point at, transitively: a curve pulls its axis, and the axis
   pulls the measurement it is indexed by. In the following description, ``Speed`` and
   ``SpeedAxis`` are both marked ``{"export": false}`` and both appear in the a2l anyway,
   because ``Fuel`` needs them:

   .. code-block:: text

          /begin MEASUREMENT Speed "Speed"
            UWORD CM_IDENT_HZ 0 0 0 65535
            ECU_ADDRESS 0x00000000
            SYMBOL_LINK "Speed" 0
          /end MEASUREMENT

          /begin AXIS_PTS SpeedAxis "SpeedAxis"
            0x00000000 Speed RL_AXIS_UWORD 0 CM_IDENT_HZ 3 0 65535
            SYMBOL_LINK "SpeedAxis" 0
          /end AXIS_PTS

          /begin CHARACTERISTIC Fuel "Fuel"
            CURVE 0x00000000 RL_VALUES_UBYTE 0 NO_COMPU_METHOD 0 255
            SYMBOL_LINK "Fuel" 0
            /begin AXIS_DESCR
              COM_AXIS Speed CM_IDENT_HZ 3 0 65535
              AXIS_PTS_REF SpeedAxis
            /end AXIS_DESCR
          /end CHARACTERISTIC

   ``{"export": false}`` is therefore a request rather than an instruction, and it is honoured
   exactly when honouring it leaves a valid file behind. It never affects the c code: an
   object kept out of the a2l is still defined and still declared everywhere the c templates
   put it.

One group per component
~~~~~~~~~~~~~~~~~~~~~~~

The component structure of the project is not something the c code can carry - after
compilation and linking there are only symbols - but it is exactly the structure a
calibration engineer wants to navigate by, so it is preserved in the a2l as one ``GROUP`` per
component that exports at least one object, listing the objects that component declared:

.. code-block:: text

       /begin GROUP SensorHub "Produces the raw input values of the device"
         ROOT
         /begin REF_MEASUREMENT
           ValueA
           ValueB
           ValueC
           FlagA
           Diagnosis.faults
         /end REF_MEASUREMENT
       /end GROUP

The groups are ``ROOT`` groups, because DDD does not currently express the sub project
nesting of the description files as nested groups - ``EventLogger`` is reached through a sub
project of its own and still appears as a root group next to the others. A group lists what
its component *declared*, in any scope, so an object read by three components appears in
three groups; that is intentional, since the engineer looking at ``SensorHub`` wants to see
the values it consumes as well as the ones it produces. A component that exports no object at
all produces no group rather than an empty one.

.. _a2l-addresses:

Addresses
~~~~~~~~~

The address of an object is not known until the linker has run, and DDD generates the c code
*before* that. Every record therefore carries ``0x00000000`` unless it is told better:

.. code-block:: text

       /begin MEASUREMENT ValueE "Measurement used as the input quantity of AxisA"
         UWORD CM_LIN_HZ 0 0 0 8000
         ECU_ADDRESS 0x00000000
         SYMBOL_LINK "ValueE" 0
       /end MEASUREMENT

Where that zero appears depends on the record, which is a wrinkle of the format rather than
of DDD: a ``MEASUREMENT`` carries its address in a keyed ``ECU_ADDRESS`` line, while an
``AXIS_PTS`` and a ``CHARACTERISTIC`` carry it as the first positional field of the record,
right after the long identifier. Both are shown in the excerpts below. A file written with no
address source - no ``--image`` and no ``--address-map`` with an entry, the two described
below - says so on the line under its ``ASAP2_VERSION``, as the head of the file above does,
since no ``address-missing`` can: there is nothing to miss.

Three mechanisms exist to fix that up, and DDD offers all three because projects are split
between them. The first is ``SYMBOL_LINK``, which names the linker symbol the record lies in,
with the offset from it, and is emitted for **every** object, always, whether or not an address
is known. A variable that is not a member names itself at offset 0; a structure member names the
variable and its own offset when ``--image`` placed it, and its path at offset 0 before the link
or with a map, which is a path no linker map can answer. It is what an a2l
address patcher - a tool that reads the map file or the debug information of the linked image
and rewrites the ``ECU_ADDRESS`` fields - matches on, so a build that patches its a2l after
linking needs no configuration on the DDD side at all.

The second is ``--image``, which lets DDD read the addresses out of the linked image itself:
an ELF image with DWARF debug information, in which every object the a2l carries is found by
its name and every structure member by its access path, at the offset the compiler gave it.
The a2l takes the byte order the image states, and an object the image does not place keeps
address 0 and is reported, as ``address-missing``, with why: no variable of that name, or a
member the image's type does not have. An image linked position independent (``-pie``, or
``-static-pie``, which a hosted toolchain's default often is) holds offsets from where it loads, not
the addresses of a run: the a2l states them as they are, which is right for a project that adds
its load base itself, and the run says so at ``info``, as ``image-load-relative``. The image is
also held to the description: each variable it places is compared with its object on the size and
encoding of an element, its shape and the qualifiers its kind carries (``const`` on everything but
a measurement, ``volatile`` where the description says so), and a variable that differs is a
warning, ``elf-mismatch``, naming what the description states and what the image holds. A type
is compared by what it resolves to, so a ``UWORD`` defined as ``uint16_t`` agrees with a
``uint16`` and a ``uint32_t`` does not. A consumer's ``extern`` that leaves out a qualifier of
its kind is a warning too, where the compiler records the declaration in the debug information,
which gcc does for a variable a unit reads and clang does not. An image
whose debug information is split into ``.dwo`` files (``-gsplit-dwarf``) places nothing, the
files being the ones the reader does not read, and one built with ``-g1``, which keeps the
variables and no types, places the objects and not a member. An object that states a condition is the exception, and
is left out of the a2l (`Conditional objects`_). Nothing has to be
extracted, and no member offset worked out by hand.

The third is ``--address-map``, for an image without debug information: DDD does the
substitution itself, out of a file the build writes. It takes a flat json object mapping
symbol names to addresses, written either as decimal numbers or as hexadecimal strings,
whichever the tool producing it finds easier:

.. code-block:: json

   {
     "ValueE": "0x20000100",
     "AxisA": "0x08004000",
     "ParameterA": 134234128
   }

A string address is written in decimal, or in hexadecimal behind a ``0x`` prefix, and in
neither case anything else: the file is machine written and read by nobody, so a spelling
nothing produces on purpose - a digit separator, a leading ``+``, digits of another script -
is refused rather than guessed at. A symbol the file states twice is refused as well, instead
of the second address quietly winning, because two addresses for one symbol mean the map was
merged from two sources or written twice. The file may carry a byte order mark, as every
other file DDD reads may. It has to be UTF-8 text, and the one thing that is not is what Windows
PowerShell's ``>`` writes, which is UTF-16: the run refuses it, naming the file, and the remedy
is to write the map another way. A map nested far deeper than any map is, or holding a number of
more digits than python converts (4300 by default), is refused naming the file as well.

Writing that file is the project's step: DDD ships no extractor and runs no toolchain tool,
so the map comes from whatever reads the linked image - ``nm``, the map file, the debug
information. :doc:`build_integration` shows one worked way of doing it, as a post-build step
of the image.

Running the generator a second time with that map produces the same a2l with the addresses
filled in:

.. code-block:: text

       /begin MEASUREMENT ValueE "Measurement used as the input quantity of AxisA"
         UWORD CM_LIN_HZ 0 0 0 8000
         ECU_ADDRESS 0x20000100
         SYMBOL_LINK "ValueE" 0
       /end MEASUREMENT

       /begin AXIS_PTS AxisA "Shared axis indexed by ValueE"
         0x08004000 ValueE RL_AXIS_UWORD 0 CM_LIN_HZ 6 0 8000
         SYMBOL_LINK "AxisA" 0
       /end AXIS_PTS

       /begin CHARACTERISTIC ParameterA "Single calibratable constant"
         VALUE 0x08004010 RL_VALUES_UWORD 0 CM_LIN_HZ 500 1500
         SYMBOL_LINK "ParameterA" 0
       /end CHARACTERISTIC

This is why DDD is normally run twice per build: ``ddd generate all`` before compiling, to
produce the c code and an a2l with zero addresses, and ``ddd generate a2l`` after linking,
with the image or the map extracted from the linker output, to produce the a2l that ships.
:doc:`build_integration` makes that second run one step of a single build, reading either. The
artefact name says what the second run is there for: it renders no c - it takes no template
directory either - so it cannot invalidate the build it was produced from.

A symbol the map does not mention keeps address 0, and the run says so: the
``address-missing`` warning names the objects the map left out, once, and the a2l is written
all the same. A conditional object the map does not mention is not one of them: see
`Conditional objects`_ below. It is a warning rather than an error because a map produced from a linker
output legitimately contains only the objects that ended up in the image, and it is a
warning a post-link build can promote: under ``--strict`` (the ``STRICT`` option of ``ddd_generate``) it is an
error, nothing is written, and the map has to be completed or the check relaxed with
``-W address-missing=ignore``. An address outside the range an a2l can hold, on the other
hand, is refused before anything is written. With ``bad.json`` holding

.. code-block:: json

   { "ValueE": 8589934591 }

the run stops at the map:

.. code-block:: text

   $ ddd generate all examples/demo/demo.ddd.json -o build/gen -t examples/templates --address-map bad.json
   ddd: bad.json: address of 'ValueE' is 8589934591, outside the range 0 .. 0xFFFFFFFF that an a2l address can hold
   $ echo $?
   2

``ECU_ADDRESS`` is an unsigned 32 bit field. A negative value would render as ``0x-0000010``
and a wider one as a 33 bit literal, and either makes the whole file unreadable - so the
range is checked when the map is read, where the offending symbol can still be named, rather
than at formatting time where it could not. The exit code is 2, the one that means the tool
was asked to do something it cannot do, as opposed to 1, which means the project has
findings.

Conditional objects
~~~~~~~~~~~~~~~~~~~

a2l has no notion of preprocessor conditions. There is no way to say "this measurement exists
only when ``FEATURE_X`` is defined", and no way for a calibration tool to find out what was
defined when the image was built. DDD states the condition in a comment above the record:

.. code-block:: text

       /* only present in the build when: defined(FEATURE_X) */
       /begin MEASUREMENT ValueG "Measurement that only exists when FEATURE_X is defined"
         UWORD CM_LIN_V 0 0 0 5
         ECU_ADDRESS 0x20000104
         SYMBOL_LINK "ValueG" 0
       /end MEASUREMENT

Whether the record is there at all depends on what DDD is told about the build. Without an
image or a map it cannot tell, and writes every conditional object, as it writes every
address, as 0. Given an image (``--image``) or a map with entries (``--address-map``) that
places the object, the build held it and the record is written, at its address. Given an image
that defines no variable of its name, with no symbol of it either, or a map that names neither
the object nor any member of it, the build was made without the feature: the object is left
out of the a2l, and the run says so at ``info``, naming the object and the condition, as
``condition-left-out``:

.. code-block:: text

   firmware.elf: info[condition-left-out]: the image has no address for 'ValueG', which is only present in the build when 'defined(FEATURE_X)'; it is left out of the a2l
       note: the image's debug information holds no variable named 'ValueG'

An a2l that kept the record at address 0 would describe storage the image does not hold, and
a calibration tool would read and write at 0. Nothing is lost by leaving it out, since the
a2l is generated again, after the link, for each build; and the finding keeps the omission
visible, so that a record missing from the file is never mistaken for one that was not
declared. Only absence counts. An image that holds the variable and cannot place it - as a
``static``, from a unit built without ``-g``, at several addresses, with a member the C
lacks, or discarded by the linker - has a defect to show, and a map that names a structure
by its own name, as a symbol lister writes it, holds it: those stay ``address-missing`` for
what they do not place. So does an object that states no condition, a hole in the map being a
hole, so that ``--strict`` still stops a build for it.

Leaving an object out cannot leave a record naming it behind. A curve or a map over an axis
that was left out cannot be described without it and goes with it, which the build holds:
the run names it, as a ``reference-left-out`` warning, since the a2l lacks what the build holds and
a ``--strict`` build stops for it, whatever is done to ``condition-mismatch``. An axis indexed by a measurement that
was left out is written without an input quantity. A project should not rely on that: an object
that refers to another one under a condition it does not share is reported by
``ddd check`` as ``condition-mismatch``, since a build without the condition holds the one and
not the other.

Keeping an object out of the a2l
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``"a2l": {"export": false}`` on a definition keeps it out of the file, subject to the
reference rule above. The demo uses it twice, on scratch data that a calibration tool has no
business displaying:

.. code-block:: json

   {
     "scope": "local",
     "definition": {
       "name": "ValueD",
       "kind": "measurement",
       "description": "Component local measurement, kept out of the a2l",
       "datatype": "uint16",
       "conversion": { "kind": "identity" },
       "dimensions": [8],
       "a2l": { "export": false },
       "volatile": false
     }
   }

Note that ``scope`` has nothing to do with it. A ``local`` object is still exported: locality
is a statement about which c file may see the declaration, and a calibration engineer needs
to reach the parameters of a component whether or not another component may read them. Of the
demo's calibration objects, ``ParameterA``, ``AxisB``, ``CurveA``, ``MapA``, ``CurveB`` and
``BlockA`` are all declared ``local`` and all appear in ``DemoDevice.a2l``.

A member of a structure states it in its own ``a2l`` block, and DDD resolves the variable's
answer and the member's into the one each record of the file carries. A member stating
``export: false`` keeps its own record out, and a member naming a structure every record below
it, in every instance of the type: an inner ``export: true`` does not bring one back, and
neither does a member stating ``true`` under a variable stating ``false``. The component's
``GROUP`` lists only the records the file holds. Nothing refers to a member from another
object, so the reference rule above never brings one back, which it does to a definition.
The :doc:`a2l checks <consistency_checks>` follow the file: ``a2l-keyword`` and
``a2l-unrepresentable`` always skip such a member, where they hold a definition stating
``export: false`` when an exported object names it (:doc:`types <file_formats/types>`).

.. note::
   A change to what the a2l says about an object is not invisible to
   :doc:`ddd compare </comparing_deliveries>`: the ``changed-a2l`` check reports it as a
   warning when a candidate delivery is measured against an archived baseline, because a
   calibration file prepared against the previous a2l may no longer apply cleanly.

.. _a2l-module-fragment:

What the a2l leaves to the project
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

DDD writes what the data dictionary holds, and nothing about the target that reads the file.
The ``IF_DATA`` blocks it writes on a measurement are described by an ``A2ML``, the ASAM MCD-2
MC metalanguage, which ASAP2 asks the file to carry; the module's own ``IF_DATA`` - the protocol
layer, the transport and the ``DAQ`` list of the XCP stack - is the stack's; and what lets a tool
trust that this file belongs to this image, an ``EPK`` with its ``ADDR_EPK``, and the
``MEMORY_SEGMENT`` of each memory the target has, are the target's as well. None of it is
modelled. A project that needs any of it names a text file with ``--a2l-module-fragment``, or
``A2L_MODULE_FRAGMENT`` in cmake, and the a2l holds that file once, unchanged, as the first thing
inside the ``MODULE``:

.. code-block:: text

   ddd generate a2l project.ddd.json -o gen --a2l-module-fragment module.a2l

.. code-block:: text

     /begin MODULE DemoDevice "..."
   /begin A2ML
     ...
   /end A2ML

       /begin MOD_COMMON "global variables of DemoDevice"
       ...

The text is pasted as it is - not indented, not checked and not reordered - with a final
newline added if the file has none. It comes before every ``IF_DATA`` of the file, so a reader
that parses an ``IF_DATA`` by the metalanguage has met the metalanguage first. DDD does not read
the fragment's keywords, with one exception: a ``MOD_PAR`` may appear once in a module, and
``EPK``, ``ADDR_EPK`` and ``MEMORY_SEGMENT`` live inside it. DDD writes a ``MOD_PAR`` of its own
wherever the project declares a :doc:`named constant <file_formats/constants>`, for its
``SYSTEM_CONSTANT``\ s, so a fragment holding one beside a named constant is a usage error naming
the fragment. In a project that declares no constant the fragment's ``MOD_PAR`` is the module's.
A project with named constants therefore cannot carry an ``EPK`` or a ``MEMORY_SEGMENT``
through the fragment.

What was tried of this is the text. The suite generates the a2l with a fragment and reads the
file back: the fragment is there once, unchanged, before every ``IF_DATA``, and its ``MOD_PAR``
is the module's own where the project names no constant and is refused where it does. No
calibration tool was tried with a generated a2l and a fragment here: no ASAP2 parser is among
what the suite is run with, and no XCP stack or tool loads the file. Whether the tool a project
uses accepts the ``A2ML``, the ``DAQ`` list, the ``EPK`` or the ``MEMORY_SEGMENT`` it pastes is
for the project to find out with that tool.

A fragment that cannot be read, or is not UTF-8 text, is refused naming the file, as an address
map is. In cmake the file is an input of whichever step writes the a2l, the run before the link
or the one after it, so an edit to it writes the a2l again; it is the a2l's alone, and is
refused beside ``NO_A2L`` or ``--without a2l``.
