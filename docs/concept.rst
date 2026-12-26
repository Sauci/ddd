Concept
=======

In a component based embedded software project, the components talk to each other by reading
and writing global variables. That is a perfectly reasonable design for a target with a few
kilobytes of ram and no operating system worth the name: a write costs one store instruction,
a read costs one load, there is no message queue to size and no serialisation to get wrong.
What it costs instead is that the interface between two components exists only by convention.
Nothing in the c code says that ``ValueE`` is written by the controller and read by the user
interface; the compiler sees one ``extern uint16_t`` and is perfectly happy to let anybody
assign to it.

A convention holds for as long as the people who agreed on it remember it, and it stops
holding at exactly the point where the project gets large enough for that to matter. Three
failure modes recur.

An **interface that exists only by convention is not reviewable.** When a component is
delivered by another team or another company, the only description of what it produces and
what it consumes is a header file somebody wrote by hand, a spreadsheet, and eventually a
conversation. There is no artefact an integrator can check before the first build, and no
artefact a supplier can be held to.

A variable with **no single owner is written from two places.** This is the failure that
survives compilation and linking: two components both decide that they are the ones computing
``SharedValue``, the linker resolves both writes to the same address, and the value the
consumers observe depends on the order in which the two producers happen to run. Nothing in
the build reports it, and the symptom appears months later as an intermittent fault.

**Silent drift** is the slowest of the three. A component declares ``ValueF`` as an ``sint16``
scaled by 0.1 degC per bit; six months later its author rescales it to 0.01, and the consumer
- which declared its own ``extern int16_t ValueF`` in its own header, because that is how c
works - keeps multiplying by 0.1. The software compiles, links, runs, and reports every
temperature wrong by a factor of ten. The same drift reaches the calibration engineer, because
the a2l file that describes the scaling to the measurement and calibration tool is maintained
by hand somewhere else again.

DDD answers all three by turning the interface into an artefact rather than an agreement.
Every component describes the variables it produces and consumes in a small json file, DDD
checks that all components agree, and then DDD - not the component authors - writes the c code
that declares and defines those variables, and the a2l file that describes them to the
measurement and calibration tools.


Principles
----------

Five principles decide everything else in the tool. They are worth reading before the file
formats, because most of the questions that come up later - "why can I not just declare it in
my own header?", "why does DDD refuse two writers?", "why is the producer's definition the one
that wins?", "why does DDD not decide what my generated header is called?", "where does ``ddd
gui`` keep my project?" - are answered by one of them.

Every component declares its data interface explicitly
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A component ships a ``*.ddd.json`` file listing every global variable it takes part in,
together with what the value *is*: its datatype, its physical unit, the conversion from the
raw stored value to the physical one, its limits, its initial value, whether the software has
to re-read it at every access, and, for calibration data, the axes it is defined over. Nothing
about a shared variable stays implicit, and in particular nothing about it lives in a hand
written header that only one team ever reads.

.. code-block:: json

   {
     "scope": "output",
     "definition": {
       "name": "ValueF",
       "kind": "measurement",
       "description": "Signed measurement with a fixed point conversion",
       "datatype": "sint16",
       "unit": "degC",
       "conversion": { "kind": "linear", "factor": 0.1, "offset": 0.0 },
       "limits": { "min": -40, "max": 150 },
       "init": -400,
       "volatile": false
     }
   }

Writing the unit and the conversion down next to the datatype is not decoration: they are part
of the interface in exactly the same way the datatype is. A consumer that reads ``ValueF`` as
raw counts and multiplies by 0.01 is as broken as one that reads it as a ``uint8_t``, and both
are equally invisible to a compiler. Because the declaration is a data file rather than c code,
DDD can compare it against the declaration made by every other component, which is the second
half of the job and the subject of :doc:`consistency_checks`.

The description is also the only place the information is written down. The same declaration
produces the c definition, the comment above it, the ``extern`` declaration in each consumer's
header and the ``MEASUREMENT`` entry of the a2l, so those four are written from one declaration
and the generator cannot make them differ. A project's own template or a hand edit could, and the
run that reads the linked image for the a2l's addresses closes most of that: it holds the
definition of each variable it places - size, encoding, qualifiers and shape - to the declaration,
on every image, and a consumer's ``extern`` to the type of that definition and the qualifiers of
its kind where the compiler records it in the debug information, which gcc does for a variable a
unit reads and clang does not. A definition of another type, or a template that drops a ``const``
or ``volatile`` there, is a warning, ``elf-mismatch``, and so is a header that gives another type
or drops them, on a gcc image.
Changing the scaling is one edit in one file when the variables name a shared type, and one
edit in each declaring file when each restates its definition; what is generated follows on the
next build. The code a person wrote does not: a ``* 0.1`` in a consumer's source is nothing DDD
reads, which is what the next section is about.

What is detected, and what is not
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``ddd check`` compares **descriptions**. It never compares a description with code: the
hand written c that multiplies ``ValueF`` by 0.1 is not read by anything in the tool, so a
rescale to 0.01 leaves it wrong and silent. What is detected depends on how the variable is
declared:

* **Each component restates the definition.** Producer and consumer each write the datatype,
  the unit, the conversion and the limits. Two descriptions that disagree are a
  ``definition-mismatch``, reported before anything is built, naming the consumer to change.
  This redundancy is what lets ``ddd check`` see the two sides drift apart. It does not reach
  the code: once the consumer's description is edited to agree, the check is green whether or
  not its code was updated.
* **Producer and consumers name a shared** :doc:`type <file_formats/types>`. There is one
  place to write the scaling and nothing for two descriptions to disagree about, so
  ``ddd check`` has nothing to report - including when the type is rescaled and no reader has
  seen it. The rescale is one edit that no reader's description shows. What names it is
  ``ddd compare`` against a baseline dump archived before the change, which reports the
  interface as changed; and the example templates write each linear conversion's factor and
  offset as two macros in the header every reader includes (``Speed__FACTOR`` and
  ``Speed__OFFSET``), so the rescale changes that header and every reader that includes it is
  rebuilt. A reader that uses the macros follows the rescale; a reader that wrote the number
  itself does not, and the rebuild is the only thing that tells it so. A project's own
  templates get the same from ``.unit``, ``.conversion`` and ``.limits`` of each variable, see
  :doc:`templates`.
* **Reconciling is not a code change either.** The quick fix and the settle panel of
  ``ddd gui`` push the producer's value into every consumer's description in one click. The
  descriptions agree afterwards, and the code that reads the variable is untouched; the fix a
  finding carries says so in its title.

Choose a shared type when the meaning of the number is one fact the whole project holds, and
accept that a change to it reaches the readers' headers and the a2l, not their descriptions or
their code. Restate the definition where each side should be made to state, and be held to,
what it expects: a deliberate duplication, paid for with one edit per file, which buys the
check that notices when one side moves.

.. _one-component-owns-each-variable:

Exactly one component owns each variable
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Each declaration carries a scope, and a variable may be declared ``output`` by exactly one
component. That component is the **producer** of the variable, and two consequences follow.

The first is that a second declared writer is a build error rather than a race nobody notices,
and that the error names both declarations before anything is compiled. The second is that when
two components describe the same variable differently, the disagreement has a resolution
rather than a discussion: **the producer's declaration is the authoritative one.** It is the
definition that gets generated, and the diagnostic points at the consumer that deviates from
it, which is also the component that has to change. Both appear in the ``inconsistent``
example, whose whole point is to fail:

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

Every finding names the file, the path inside it and the check that produced it, and the
findings are collected rather than raised one at a time, so a single run tells an integrator
everything that does not fit. The remaining three findings above belong to the scopes:
``missing-producer`` and ``local-conflict`` are met again below, and ``unused-output`` is an
output that no component declares as an ``input``. :doc:`consistency_checks` covers the full list
and how a project changes the severity of any of them.

Ownership is what makes a project reviewable rather than merely consistent. For every variable
there is one component, one file and one team answerable for what the value means.
:doc:`comparing_deliveries` builds directly on that, because a variable that changed owner
between two deliveries is a fact somebody needs to be told about even when both deliveries are
internally consistent.

One owner in the descriptions is not yet one definition in the image. DDD defines each variable
once and reads no c code, so stopping a second definition is left to the linker. It refuses one
where every unit is compiled with ``-fno-common``, as gcc does by default since release 10 and
clang since release 11: a ``uint8_t ValueA;`` written by hand beside DDD's is then a multiple
definition. With ``-fcommon`` the same line links, and so does one of another type: having no
initialiser, it is merged into DDD's, and a unit that says ``uint32_t ValueA;`` goes on to
write four bytes where DDD's definition has one. ``ddd generate a2l --image`` :ref:`reads the
linked image <a2l-addresses>`, and reports the two sizes as ``elf-mismatch`` where that unit was
compiled with ``-g``. A second ``uint8_t ValueA;`` agrees with DDD's, and neither that run nor
the link tells of it, unless the link is given ``-Wl,--warn-common``. The page on :ref:`adopting
DDD <adopting-old-definitions>` goes through the cases.

.. _who-can-write-a-variable:

Each component gets a header of its own declarations
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A scope says what a component may do with a variable. The generated code carries part of that
rule to the compiler, and a review of the code has to hold the rest.

Every component gets one header containing the declarations of that component and nothing
else, and that header is the only one a component is expected to include. There is deliberately
no project wide header offering everything: ``ddd_globals.h`` declares every object of the
project, but it exists so that the single definition file can be compiled with full prototype
checking, and it says so in its own text rather than leaving the reader to guess.

What a component's header allows its code depends on how the component declared the variable.
Where the component's own code goes past that declaration, the last column has the line to look
for:

.. list-table::
   :header-rows: 1
   :widths: 34 22 44

   * - what it declared
     - its header allows
     - the line to look for
   * - a measurement, as ``output`` or ``local``
     - reading and writing
     - none: the variable is its own
   * - a measurement, as ``input``
     - reading and writing
     - the write, or whatever takes its address
   * - calibration data, in any scope
     - reading
     - * a cast, pointer or call argument that drops the ``const``
       * an ``extern`` written without it
   * - nothing of that name
     - nothing
     - * ``ddd_globals.h`` or another component's header, included in the source or in a header
         of the project's own
       * an ``extern`` written by hand

An owner can also hand its variable to others: a function of another component that ``SensorHub``
calls with ``&ValueA`` can write the variable without naming it, and the line to look for is that
call.

``BlockA`` belongs to the user interface, and the controller declares nothing of that name: in a
source that includes ``Controller.h`` alone it is an undeclared identifier. What stops the
controller from including ``UserInterface.h`` as well is a convention rather than the
compiler. The headers are generated side by side and travel as one include directory - that is
what the :doc:`cmake integration <build_integration>` hands each component - so ``#include
"UserInterface.h"`` from the controller's source compiles. What the build does guarantee is
that the directory holds the headers of this image and no others, so an include that reaches
across is at least an include of a component the image really links. The controller's own
header has no ``BlockA`` in it:

.. code-block:: c

   /* Controller.h, shortened - the whole file has the same three sections */

   /* outputs - written by Controller, read by other components */
   /** Measurement used as the input quantity of AxisA [Hz] */
   extern volatile uint16_t ValueE;
   #define ValueE__FACTOR (0.25)
   #define ValueE__OFFSET (0.0)
   /** Signed measurement with a fixed point conversion [degC] */
   extern int16_t ValueF;
   #define ValueF__FACTOR (0.1)
   #define ValueF__OFFSET (0.0)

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

An input is declared there exactly as its producer defines it, and calibration data is
``const`` in every header: an assignment to the first compiles, and one to the second does not.
A header that declared an input ``const`` while the definition is not would leave two
declarations of one object that c leaves undefined, so an optimising compiler could hand the
reader a stale value.

The generator carries two more rules in the same way. A component local variable is defined in
``ddd_globals.c`` like any other, so that the project still has exactly one definition per
object, but its declaration is in the header of its owner and in no other component's. An axis
a curve refers to is written to the a2l even when the axis itself was marked as not exported,
because an ``AXIS_PTS_REF`` without the ``AXIS_PTS`` it points at would not be a valid a2l file
and the calibration tool would reject the whole thing. In both cases the rule is carried by
what comes out of the generator, not by a sentence in a document that somebody has to have
read.

DDD owns the data, the project owns the presentation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

What the generated c *says* follows from the declarations. What it *looks like* does not: the
comment style, the banner, the include guards, the section headings and the names of the files
themselves are house style, they differ between projects, and nothing in a description file
decides them. A generator that imposed its own would either be argued with or be worked around
with a post-processing script, so DDD does not: the c sources are rendered from jinja2
templates the project provides. ``ddd generate`` requires ``--template-dir`` on every run that
renders c and falls back to nothing, ``ddd templates-dir`` prints a working set of examples to
copy into a project and change, and a project renames a generated file by renaming the
template that produces it. Even the file names above are the example templates':
``ddd_globals.h`` is called that because a template is called ``ddd_globals.h.jinja2``.
:doc:`templates` describes the rules in full.

Owning the presentation is not owning the rules. A component template is handed the
declarations of its own component - already grouped by scope, already spelled in c - and
the ownership, the visibility and the datatypes are settled before any template runs.
The example templates write plain c comments because a comment convention is exactly the
kind of decision this principle leaves to the project; one that documents its generated
code differently, or not at all, changes the comment in the template and nothing else.

The a2l file is the exception that proves the point. Its structure is dictated by ASAM rather
than by a house style: a measurement and calibration tool rejects a ``COMPU_METHOD`` in the
wrong place no matter whose coding standard produced it. There is nothing to decide about that
structure, so there is no template option for the a2l - that backend carries its own template
and stays internal. What a project does decide is what the file says beyond the data
dictionary: the ``A2ML`` that describes the ``IF_DATA`` blocks, a module level ``IF_DATA``, an
``EPK`` and a ``MEMORY_SEGMENT`` belong to the target and its tool chain, and DDD does not model
them. A project hands the decision to DDD the way the c templates do, as a file of its own:
``--a2l-module-fragment`` (``A2L_MODULE_FRAGMENT`` in cmake) names a text file that is pasted,
unchanged, at the head of the module.

The project is its description files
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

DDD helps to write the descriptions in an editor, through the language server ``ddd lsp``
(:doc:`editor_integration`), and in a browser, through ``ddd gui``, which is a preview
(:doc:`gui`). Neither keeps a project of its own, so there is nothing to import, to export or
to keep in step. Both read what ``ddd check`` reads, and run its checks, with the severities of
the build where one names the project. A change made with either is a change to the description
files, in the layout each has, so it is reviewed, merged and reverted like one typed by hand.

No description is written behind its author's back. The language server never writes one: an
edit goes to the editor, to be saved or undone there as any other. ``ddd gui`` says which files
a change writes, shows the lines on request, and writes them when the button of that change is
pressed; where one of them was saved from elsewhere since the change was planned, it writes
none (:ref:`gui-guide-writes`). Its undo holds fifty changes, and is emptied when another
project is opened and when the server stops. On the command line, ``ddd id --assign`` edits the
description files listed after it: each ``output`` or ``local`` declaration without an ``id``
gets one, and nothing else changes (:doc:`command_line_interface`).


Vocabulary
----------

The terms below are used with these meanings throughout the documentation, the diagnostics and
the json schemas. They describe the roles the data plays, not the kind of device the software
runs on: DDD is not tied to any industry, and "measurement" or "calibration parameter" say
what a value is *for*, not what it controls.

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - term
     - meaning
   * - project
     - a named set of components and/or sub-projects, described by a file whose top level key
       is ``project``. The project name becomes the a2l project and module name, so it is the
       name the calibration engineer sees.
   * - component
     - a software unit with an explicitly declared data interface, described by a file whose
       top level key is ``component``. One component corresponds to one generated header
       and, once it exports anything, to one a2l ``GROUP``.
   * - declaration
     - one entry of a component interface: a scope, an optional c preprocessor condition and a
       definition. A component takes part in a variable by declaring it, and only by
       declaring it.
   * - data object
     - the thing being declared: a measurement, a parameter, a value block, a curve, a map or
       an axis. "Variable" and "data object" are used interchangeably; the second is the more
       precise word once calibration data is involved.
   * - scope
     - ownership and visibility of a data object with respect to the declaring component, one
       of ``input``, ``output`` and ``local``.
   * - conversion
     - the rule that maps the raw value stored in the target to the physical value a human
       reads: the identity, a linear factor and offset, an enumeration, a table of points, or
       text.
   * - producer
     - the component that owns a data object, that is the one which declared it ``output`` or
       ``local``. Its declaration is the authoritative one when components disagree.
   * - declared type
     - a scalar, structure or external type a :doc:`types file <file_formats/types>` declares,
       or the component that publishes it, and that a definition names with ``typename``
       instead of stating a ``datatype``.
   * - instance
     - the data object of a declaration naming a *structure* type: one c object whose members
       are data objects in their own right. It is a data object like any other - it has a
       producer, consumers and an ``id`` - and the dictionary records it as its own kind of
       entry. These pages and the checks also say *structured variable* for it, and ``SPEC.md``,
       the specification, *structured object*: the three are one thing.
   * - leaf
     - one member of an instance that holds a value, as the dictionary sees it: what appears
       in ``ddd list``, in the a2l and in an address map. A ``bits`` member appears in the
       first, and in the a2l of a run given an image, but never in an address map, since C takes
       no address of a bitfield, and a member that an
       ``export: false`` keeps out of the a2l needs no address in the map either (see
       :doc:`file_formats/types`). A member naming an external type is opaque storage and is
       no leaf.
   * - access path
     - the c expression that reads a member of an instance - ``Inlet.latest``, or
       ``Inlet[2].raw`` for an element of an array of them - which is the name a leaf carries
       and the name the a2l and the address map know it by.
   * - data dictionary
     - the resolved result: every object with its owner, its consumers, its shape and its
       limits worked out. It is the contract between the checking front end and the output
       backends, and DDD publishes it - see :doc:`data_dictionary`.
   * - plan
     - what ``ddd gui`` works out before it writes anything: the files a change would write, and
       the lines it would remove from each and add to it. A panel says in one line which files the
       change writes, :guilabel:`Show changes` shows the lines, and nothing is written until the
       plan's button is pressed. See :doc:`gui`.
   * - revision
     - one analysis of the open project in ``ddd gui``: the files as that analysis read them and
       the findings and the dictionary it made of them. The project is analysed again once a
       change is written and when a file changes on disk, and each analysis is a new revision, of
       which the newest is the one a page shows. See :doc:`gui`.
   * - stale
     - what a plan is refused as when the file no longer holds, at the place the plan points at,
       what the newest revision found there - because it was saved from elsewhere since, say.
       Nothing is written, and the plan can be made again once the project has been analysed
       again. See :doc:`gui`.
   * - Apply
     - the label of the button that writes a plan, with the number of files it writes in it:
       :guilabel:`Apply to 1 file`, :guilabel:`Apply to 2 files`. A panel may give the button its
       own word for its change instead. One undo puts back what one Apply wrote. See :doc:`gui`.


scope
-----

A declaration states what the declaring component does with the object, and that single word
is all DDD needs in order to work out ownership, visibility and the direction of every
interface in the project.

.. list-table::
   :header-rows: 1
   :widths: 14 86

   * - scope
     - meaning
   * - ``input``
     - the component reads the object, and some other component has to produce it. An input
       that nobody produces is reported as ``missing-producer``. No description can say that
       code DDD does not write defines the object, and with the check relaxed the object joins
       a final group called ``<unresolved>``, which the example templates define like any
       other, so a hand written definition beside it is a second one. :doc:`adopting` says what
       that does at the link, and what a project keeping such a definition can do.
   * - ``output``
     - the component owns the object, and exactly one component may do so. Its declaration is
       the authoritative one, and the object appears in the headers of the consumers annotated
       with the name of its producer.
   * - ``local``
     - the component owns the object exclusively and no other component may use it. A second
       component declaring the same name is reported as ``local-conflict`` rather than
       quietly becoming a consumer, and a curve, a map or an axis of another component that
       names it is the same conflict.

For a measurement, ``output`` has the obvious reading: the component writes the variable at
run time and everybody else reads it. For calibration data - parameters, value blocks, curves,
maps and axes - the software never writes anything at all, since those objects are generated
``const``. ``output`` there means that the component *provides* the data and that other
components may read it; the writing is done by the calibration tool, from outside the
software.

Whether the software has to *notice* that writing is the other half of the answer, and it is
what every definition states as ``volatile``. An object a calibration tool tunes while the
software runs is generated ``const volatile``, because ``const`` alone lets the compiler use
the initial value in place of a read wherever it can see it - within one translation unit at
every optimisation level, ``-O0`` included, and across them under ``-flto`` - and, where the
load does survive, still lets it serve two reads from one of them. Either way the tool writes
a value the software does not pick up. Where the object lies
is a separate question: ``volatile`` does not move a value to RAM on any toolchain measured,
and where a calibration parameter lives is the project's to decide, by the ``section`` DDD
writes and by the linker script. Where the compiler places it depends on the target and on
the compiler's version, which :doc:`generated_artefacts` gives the measurement of. An object
that is never tuned online states ``false`` and is generated plain ``const``. DDD states no preference between the two and reports nothing about the choice;
it renders what the description says.

The demo project uses both readings. ``AxisA`` is declared ``output`` by the controller and
``input`` by the user interface, which defines its own curve ``CurveB`` over the controller's
break points - the axis is stored once and shared, which is what the a2l calls ``COM_AXIS``.
The controller's ``ParameterA``, on the other hand, is ``local``, because it parametrises the
controller and nothing else:

.. code-block:: text

   $ ddd list examples/demo/demo.ddd.json
   VARIABLE          KIND         DATATYPE  UNIT  SHAPE   INIT               PRODUCER               CONSUMERS
   AxisA             axis         uint16    Hz    [6]     [...]              Controller             UserInterface
   AxisB             axis         uint8     %     [4]     [...]              Controller (local)     -
   BlockA            value_block  uint8     -     [8]     [...]              UserInterface (local)  -
   CurveA            curve        uint16    ms    [6]     [...]              Controller (local)     -
   CurveB            curve        uint8     %     [6]     200 (= 100 %)      UserInterface (local)  -
   Diagnosis.faults  measurement  uint16    -     -       -                  SensorHub (local)      -
   FlagA             measurement  boolean   -     -       0                  SensorHub              EventLogger
   MapA              map          sint8     %     [4][6]  [...]              Controller (local)     -
   ParameterA        parameter    uint16    Hz    -       3200 (= 800 Hz)    Controller (local)     -
   SoftwareLabel     value_block  uint8     -     [16]    "V1.2.3"           Controller (local)     -
   StateA            measurement  uint8     -     -       0 (= STATE_OFF)    Controller             UserInterface
   StateName         measurement  uint8     -     [16]    "OFF"              Controller             UserInterface
   ValueA            measurement  uint8     %     -       0 (= 0 %)          SensorHub              Controller
   ValueB            measurement  uint16    V     [4]     0 (= 0 V)          SensorHub              Controller, UserInterface
   ValueC            measurement  float32   degC  -       -                  SensorHub              UserInterface
   ValueD            measurement  uint16    -     [8]     -                  SensorHub (local)      -
   ValueE            measurement  uint16    Hz    -       0 (= 0 Hz)         Controller             EventLogger, UserInterface
   ValueF            measurement  sint16    degC  -       -400 (= -40 degC)  Controller             UserInterface
   ValueG            measurement  uint16    V     -       1000 (= 1 V)       Controller             UserInterface
   ValueH            measurement  sint16    %     -       0 (= 0 %)          Controller (local)     -
   ValueI            measurement  uint32    -     -       0                  UserInterface          EventLogger
   ValueJ            measurement  uint8     -     -       0                  EventLogger            UserInterface
   ValueK            measurement  sint8     -     [3][4]  [...]              EventLogger (local)    -

``local`` is the normal choice for calibration data that only tunes its owning component, and
it is worth preferring over ``output`` whenever it applies: it keeps the object out of every
other component's header, and it lets the tool report a new user as a mistake instead of
silently accepting it.

.. note::

   Scope is a property of a *declaration*, not of an object. The same object is ``output`` in
   the file of its producer and ``input`` in the file of every consumer, and each side states
   the full definition. That redundancy is deliberate when the declarations are restated: it
   is what allows ``ddd check`` to notice that two descriptions have drifted apart, which a
   shared type, naming the meaning once, trades away; see *What is detected, and what is not*
   above.


Position in the build process
-----------------------------

DDD is a command line tool, so that it can be driven from :ref:`make <build-without-cmake>`, from
CMake, from a batch file or from a ci job, and it runs **twice per build**. Understanding why
there are two runs explains most of what the build system integration does.

The first run happens before anything is compiled. It reads the project description, follows
the includes, resolves the declarations of all components into one data dictionary, runs the
consistency checks and - only if they pass - renders the project's c templates and writes a
first a2l file. From then on the compiler has both the definitions of every global variable
and one header per component:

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

The second run happens after linking, and it exists because of one piece of information that
does not exist before then: the address of every object in the target. A measurement and
calibration tool reaches a variable over the debug or xcp interface by address, so an a2l
without addresses describes the software correctly but cannot be used to measure it. The
addresses are decided by the linker, so DDD reads them out of the linked image's debug
information (``--image``), or is handed a symbol to address map extracted from the linker
output (``--address-map``), and rewrites the a2l with the real values. The map is a flat json
object, with the addresses written in decimal or hexadecimal:

.. code-block:: json

   { "ValueE": "0x20000100", "AxisA": "0x08004000", "CurveA": 134234128 }

.. code-block:: text

   $ ddd generate a2l examples/demo/demo.ddd.json -o build/gen --address-map build/addresses.json
   build/addresses.json: warning[address-missing]: the address map has no entry for 'AxisB', 'BlockA', 'CurveB', 'Diagnosis.faults', 'FlagA' and 12 others; they reach the a2l at address 0
   <project>: info[byte-order-defaulted]: no --byte-order and no --image was given, so the a2l states MSB_LAST, little endian, as a default; a big endian target needs --byte-order big (the BYTE_ORDER of ddd_generate in cmake), and an image states its own
   build/addresses.json: info[condition-left-out]: the address map has no entry for 'ValueG', which is only present in the build when 'defined(FEATURE_X)'; it is left out of the a2l
   1 warning, 2 infos
   wrote       build/gen/DemoDevice.a2l (updated)

The ``a2l`` artefact is what makes the second run one that *cannot* touch the c sources: it
renders none, so it needs no template directory, and the build the image came out of stays
valid by construction. Rewriting a file whose content did not change is avoided in general -
a generated file with identical content is left untouched on disk, so its time stamp does not
move - and the generated files carry no time stamp of their own, so regenerating from
unchanged inputs produces a byte identical result, which is what makes a delivery
reproducible.

Before the address map is applied every address in the a2l is ``0x00000000``; afterwards the
objects named in the map carry their real address, and the ones that are not named keep zero
and are reported once, as the ``address-missing`` warning above - which ``--strict`` turns
into an error, so that a build run with it cannot ship an a2l with a hole in it. An object
that states a condition, and of which the map names nothing, is left out of the file instead,
as ``ValueG`` is above. A map without a single entry is no source of addresses: nothing is
reported, ``--strict`` or not, and the a2l says so itself, under its ``ASAP2_VERSION``.

``SYMBOL_LINK`` is emitted with a map and without one, so a project that would rather patch
the addresses into the a2l with a separate tool after linking can skip the second run
entirely and still have the symbol names in the file. It names a linker symbol and the
offset from it, which for a variable that is not a member is its own name at offset 0:

.. code-block:: text

   /begin MEASUREMENT ValueE "Measurement used as the input quantity of AxisA"
     UWORD CM_LIN_HZ 0 0 0 8000
     ECU_ADDRESS 0x20000100
     SYMBOL_LINK "ValueE" 0
   /end MEASUREMENT

A member of a structure is another matter. With ``--image`` its record names the variable's
symbol and the member's offset from it, both taken from where the image placed the member:
``SYMBOL_LINK "Inlet"`` and the offset in bytes for ``Inlet.cells[1].v``. Before the link, and with an address map,
which gives a symbol's address and nothing of a member's offset, the record names the member's
path at offset 0, which is a path no linker map can answer. A tool that reads the debug
information of the linked image may resolve it; no such tool was tried.

.. uml::

   folder "software repository" as repository {
       collections "component descriptions\n(*.ddd.json)" as component_files
       file "project description\n(demo.ddd.json)" as project_file
       collections "c templates\n(*.jinja2)" as templates
       collections "hand written\nc sources" as c_sources
   }

   component "ddd generate all" as ddd_first
   component "ddd generate a2l\n~--image or ~--address-map" as ddd_second
   component "compiler / linker" as toolchain

   artifact "ddd_globals.c, ddd_globals.h,\nddd_types.h, one header\nper component" as generated_c
   artifact "project a2l\n(addresses 0x00000000)" as provisional_a2l
   artifact "firmware image" as image
   file "addresses.json\n(symbol to address)" as address_map
   artifact "project a2l\n(linker addresses)" as final_a2l

   component "measurement and\ncalibration tool" as mc_tool

   component_files --> project_file: collected through\nthe includes key
   project_file --> ddd_first: the consistency\nchecks run here
   templates --> ddd_first: --template-dir: the c files\nand their names come from here
   ddd_first --> generated_c
   ddd_first --> provisional_a2l

   generated_c --> toolchain
   c_sources --> toolchain: each component includes\nits own header only
   toolchain --> image
   image --> ddd_second: --image: every address read\nout of its debug information
   image --> address_map: or a map extracted\nfrom the linker output

   project_file --> ddd_second
   address_map --> ddd_second: --address-map
   ddd_second --> final_a2l: the a2l alone is rewritten;\nthe c sources are not touched
   final_a2l --> mc_tool: measure and calibrate\nthe built software

Neither run needs a compiler, a target or a calibration tool to be present, which is what makes
the tool usable from a pipeline that only checks: :doc:`command_line_interface` describes the
exit codes and the machine readable output a ci job consumes, and with
``ADDRESSES_FROM_IMAGE`` :doc:`build_integration` reduces the whole sequence above to two calls
and one build in a CMake project.

.. note::

   A project that has no use for an a2l at all runs ``ddd generate c`` and uses DDD purely as
   the owner of its global variables; a build refreshing the a2l with the linker's addresses
   runs ``ddd generate a2l`` and renders no c; a project that only wants the verdict, for
   instance in a merge request pipeline, runs ``ddd check`` and generates nothing.

A build is not the only place DDD runs. ``ddd lsp`` runs behind an editor, and marks there,
as descriptions are opened, saved or changed on disk, what ``ddd check`` would report
(:doc:`editor_integration`). ``ddd gui`` serves a project to a browser until it is stopped
(:doc:`gui`). ``ddd tool from-elf`` runs once, for a project whose variables are older than its
descriptions: it reads them out of a linked image and prints their declarations, for the author
to complete and paste into a component (:doc:`toolbox`).


.. _how-the-tool-is-put-together:

How the tool is put together
----------------------------

The internal structure of DDD deserves a paragraph in a conceptual page because it is visible
from the outside. It is the reason the tool can be relied on to say the same thing about a
project in c as it says in a2l, and the reason a project can generate an output format DDD
does not ship.

What a backend learns about a project comes in a single artefact, the **data dictionary**. The
front end - the file formats, the loader that follows the includes and the analysis that works
out ownership, agreement and references - produces it, and writes neither c nor a2l. It knows
enough of both to find in the descriptions what one of them could not hold: the names each
reserves, such as ``while`` in c and ``VERSION`` in the a2l; the limits each sets, such as the
three dimensions of ASAP2 1.6.1 and the range of a 32 bit ``int`` in c; and how each is written
where a description states a piece of it, so that ``A &&`` is no ``condition`` and ``%8.3x`` no
``format``. It also works out what a description asks of each: which objects the a2l describes
and in which ``format``, under which preprocessor ``condition`` the c defines one, and which
header declares an external type. The backends consume the dictionary, and never touch a
description file, an include or a check. The c backend spells the ``uint16_t`` and the include
guards, the a2l backend the ``UWORD`` and the ``COMPU_METHOD``, and neither imports the other.

The two differ in where their templates come from, and that difference is the fourth principle
in code. The c backend is handed a template directory and renders whatever it finds there, so
the shape of the generated c is outside the tool; the a2l backend is self-contained, because
the shape of an a2l file is outside the *project*.

.. uml::

   package "front end - writes no output format" as front_end {
       component "ddd.models\nthe json file formats,\nstorage sizes, value ranges" as models
       component "ddd.loading\nfiles, includes, globs" as loading
       component "ddd.analysis\nownership, agreement,\nreferences" as analysis
   }

   component "ddd.ir.DataDictionary\nthe contract: every object with\nits owner, consumers,\nshape and limits" as dictionary

   package "backends - one output format each" as backends {
       component "ddd.backends.c\nuint16_t, literals, include\nguards; renders the\nproject's templates" as c_backend
       component "ddd.backends.a2l\nUWORD, compu methods,\nrecord layouts; carries\nits own templates" as a2l_backend
   }

   folder "c templates of the project\n(*.jinja2, --template-dir)" as c_templates
   artifact "ddd_globals.c, ddd_globals.h,\nddd_types.h, one header\nper component" as c_files
   artifact "project a2l" as a2l_file

   loading --> models: parses the description\nfiles into
   models --> analysis
   analysis --> dictionary: resolves ownership\nand agreement into
   dictionary --> c_backend
   dictionary --> a2l_backend
   c_templates --> c_backend: name and render\nthe c files
   c_backend --> c_files
   a2l_backend --> a2l_file

Two things follow from that split. The dictionary is **published**: ``ddd dump`` writes it out
as json and ``ddd schema dictionary`` prints its schema, so a generator DDD does not ship - a
header for another language, a csv for a test bench, an ARXML - can consume the resolved data
of a project without depending on anything inside the tool. And a backend is nothing more than
an object with a ``name`` and a ``generate(dictionary, output_dir)`` method
(the ``Backend`` protocol of ``ddd.backends.base``), so an output format DDD does not ship is
a :doc:`plugin's <plugins>` backend, which touches nothing inside the tool, and a built-in one
is a package next to the two existing ones, registered as an artefact of the generate command
the way :doc:`developer_documentation` describes.

The boundary is not a matter of intent. ``tests/test_layers.py`` gives every module of the tool
a layer and every layer the layers it may import, reads every import of every module - at the
top of a file, deferred into a function, relative or not - and fails the build if the front
end imports a backend, if a backend reaches into the loader or the analysis, or if one backend
imports the other. The imports that break the table today are listed in that test, and the
list only shrinks: a new one fails, and so does one that has been mended and is still on the
list. The suite also fails if a spelling that belongs to a single output format - ``uint16_t``,
``UWORD``, ``AXIS_PTS`` - appears in the file formats, outside the two files that list the names
c and the a2l keep for themselves. :doc:`developer_documentation` describes those guards in
detail.

Four more parts stand on the front end, beside the backends. It imports none of them, and none
of them imports a backend. The edit layer adds how a description file is changed: a value at a
time, in the layout the file has. The language server adds the protocol an editor speaks, and
which project an open file belongs to. The browser interface adds the web server, the pages and
the undo. The toolbox adds what a project had before its descriptions: it reads a linked image,
and has the front end check the declarations it makes of it.

.. uml::

   folder "description files" as files
   component "front end\nreads and checks" as front_end
   component "edit layer\nhow a file is changed,\nin its own layout" as edit
   component "toolbox\nddd tool from-elf" as toolbox
   component "language server\nddd lsp" as lsp
   component "browser interface\nddd gui" as gui
   artifact "linked image" as image
   rectangle "editor" as editor

   files --> front_end
   image --> toolbox
   front_end --> toolbox
   front_end --> edit
   front_end --> lsp
   front_end --> gui
   edit --> lsp
   edit --> gui
   lsp --> editor: hands over the edit
   editor --> files: saves
   gui --> files: writes

One last property of the front end is easier to appreciate here than in a reference page: the
loader and the analysis never raise on a bad project. They collect as many findings as they
can in one run and report them together, because an integrator assembling a dozen components
wants the list of everything that does not fit, not the first thing that did not.
