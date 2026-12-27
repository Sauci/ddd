Adopting DDD in an existing project
===================================

Many projects meet DDD with their code already written. Their global variables are defined in
C files, declared again wherever they are read, often as an ``extern`` line next to the code
reading them, and described to the calibration tool by an a2l somebody keeps up to date by hand.
This page is for such a project. It gives an order in which to move onto DDD, says what becomes
of the definitions, the declarations and the a2l along the way, and states plainly what DDD
cannot do for it.

The example is a project of two pieces of code: ``speed.c`` defines ``VehicleSpeed`` and writes
it, and the dashboard reads it. The dashboard, the reader, is described first, and
`A reader whose writer stays old code`_ says what that order costs. Its description is
``components/dashboard.ddd.json``, which the project file ``project.ddd.json`` includes with the
pattern ``components/*.ddd.json``:

.. code-block:: json

   {
     "component": {
       "name": "Dashboard",
       "description": "Shows the speed on the cluster",
       "interface": [
         {
           "scope": "input",
           "definition": {
             "kind": "measurement",
             "name": "VehicleSpeed",
             "description": "Speed of the vehicle",
             "datatype": "uint16",
             "unit": "km/h",
             "conversion": { "kind": "linear", "factor": 0.01, "offset": 0.0 },
             "volatile": true
           }
         }
       ]
     }
   }

What DDD takes over
-------------------

Three things pass from the old code to DDD, one object at a time, as the objects are described:

* every **definition**. DDD writes all the definitions of a project into one file,
  ``ddd_globals.c`` with the example templates, so a definition the old code keeps for an object
  that is now described is a second one;
* the **declarations** a component's code reads the objects through. A component includes the
  header generated for it, which declares what its description declares;
* the **a2l**, which DDD writes whole from the descriptions.

The code reading and writing the variables stays as it is, apart from two edits for each object:
its definition goes, and the ``extern`` lines that declared it give way to the generated header.

An order of work
----------------

#. **Name the files.** Each description is named ``*.ddd.json``. A file of another name that
   the project includes is ``file-extension``, an error, and ``ddd check``, ``ddd dump`` and
   ``ddd generate`` stop on an error met while the files are read, before they analyse the
   project: one misnamed file hides every other file's ``missing-producer``, ``unused-output``
   and the like. A file the includes do not take is not read, and nothing says so. This page's
   pattern, ``components/*.ddd.json``, leaves out a writer described in
   ``components/speed_sensor.json``, and the dashboard reading what it writes is
   ``missing-producer``. Until every file is renamed, the includes name, beside the pattern, each
   one that keeps its old name, ``components/speed_sensor.json`` here, and
   ``-W file-extension=warning`` lets the run go on to check them. A pattern taking either name,
   ``components/*.json``, would also read whatever else in that directory ends in ``.json``, and
   a file there that holds no description is ``file-kind``, an error whose severity no ``-W``
   changes. ``ddd_add_component`` of the cmake module does not take a misnamed file: it refuses
   one named otherwise when the build is configured.
#. **Read the first declarations off the image.** ``ddd tool from-elf`` reads a linked image
   built with ``-g`` and prints the declaration of each variable it is asked for, as far as the
   image states it, and ``--scope input`` prints the declarations as a reader states them. An
   image states no unit, no description and no conversion but an enum's, and the author adds
   them; :doc:`toolbox` says what the tool reads, and what it refuses.
#. **Settle the units.** A project that lists its units in a units file has every unit a
   description states checked against it, and one that no units file lists is
   ``unknown-unit``, an error. ``-W unknown-unit=warning`` lets the descriptions be written while
   the spellings are agreed on (:doc:`file_formats/units`).
#. **Describe the writers first.** An output that no component reads is ``unused-output``, a
   warning, while a reader of an object no description produces is ``missing-producer``, an
   error that stops ``ddd check`` and ``ddd generate`` alike. Describing each object's writer
   before its first reader is the order in which no check has to be relaxed, warnings aside.
#. **Register each description with the build.** The cmake module's ``ddd_add_component()``
   registers a component's descriptions on its target, and ``ddd_generate()``, in the
   ``CMakeLists.txt`` that defines the image, generates the code of the image from the
   descriptions of the components it links and compiles the definition file into it
   (:doc:`build_integration`).
#. **Generate, and delete the old definitions in the same change.** The definitions DDD writes
   replace them, as the next section shows.
#. **Include the generated headers.** A component's code includes its header, ``Dashboard.h`` for
   the component ``Dashboard``, in place of its own ``extern`` lines.
#. **Take the first baseline,** once, so that every delivery after it can be compared with it
   (`The first baseline`_).

.. _adopting-old-definitions:

The old definitions and declarations
------------------------------------

Once a component is described, DDD defines each object it produces or keeps to itself, and the
old definition of each has to go in the same change. Left where it was, it is a second definition
of the symbol, which the link refuses with gcc 12's default, ``-fno-common``:

.. code-block:: text

   $ gcc -o vehicle ddd_globals.o dashboard.o speed.o main.o  # gcc 12.2, GNU ld 2.40
   /usr/bin/ld: speed.o:(.bss+0x0): multiple definition of `VehicleSpeed'; ddd_globals.o:(.bss+0x0): first defined here
   collect2: error: ld returned 1 exit status

Built with ``-fcommon``, the same link can succeed. Under it, gcc 12.2 emits an uninitialised
definition that is neither placed in a section nor marked ``retain`` as a common symbol, and the
linker folds a common symbol into any other definition of its name: one variable results, and
where both state the same type nothing tells that two sources defined it, unless the link is
given ``-Wl,--warn-common``. DDD's definition of an object stating neither ``init`` nor
``section`` is such a one while ``DDD_RETAIN`` is left empty. Placed in a section, or retained
by ``DDD_RETAIN`` defined as the example template advises for a link with ``--gc-sections``, it
is not, and beside an old definition with an initialiser the link is refused under ``-fcommon``
as well, as it is for two definitions that both have an initialiser. When DDD's definition of a
``const`` parameter is merged with an old definition that has an initialiser, that initialiser
is what code reads at run time, and no description states it.

An ``extern`` the old code keeps meets the generated declaration only in a unit that includes the
generated header, and there one stating other qualifiers or another type is a compile error. In a
unit of its own, nothing at compile or link time compares it: a reader declaring
``extern uint16_t VehicleSpeed;``, without the ``volatile`` the description states, compiles and
links, and so does one declaring it a ``uint32_t``. Where gcc built the image with ``-g``,
``ddd generate a2l --image`` reads the declarations its debug information records, and names
the units whose declaration states other qualifiers than the description, or another type than
the definition, ``elf-mismatch``, a warning. ``ddd tool from-elf`` names one of another type
before there is any description, as ``elf-extern-conflict``. A unit that includes the generated
header in place of its ``extern`` is left with the declaration the description states.

One component at a time
-----------------------

A project can move onto DDD one component at a time, repeating steps 1 to 7 of the order of work
above for each: the first baseline, step 8, is taken once, and every later delivery is compared
with it. While a description is being written,
``ddd check components/dashboard.ddd.json --standalone`` checks it on its own, holding back the
checks that need the rest of the project, ``missing-producer`` among them; the ``<target>.ddd``
target the cmake module creates for a registered component runs that check
(:doc:`build_integration`). Then the project checks it with the others.

A component producing an object takes over its definition. The old definition goes, and the
readers that are still old code go on reading the object through their own ``extern`` lines,
which the definition DDD writes satisfies at the link. A writer described after its readers has to
state each object as they do: a reader stating ``volatile`` beside a writer that does not is
``definition-mismatch``, an error.

A component reading an object that old code defines is where DDD stops.

A reader whose writer stays old code
------------------------------------

DDD cannot state that an object is defined by code it does not write. No scope, key or option
says so. A component's description produces an object or keeps it to itself, and DDD defines it;
or it reads the object, and another description has to produce it. A reader described before its
writer is stopped by the check:

.. code-block:: text

   $ ddd check project.ddd.json  # the dashboard described, the code writing VehicleSpeed not
   components/dashboard.ddd.json#component.interface[0]: error[missing-producer]: 'VehicleSpeed' is read by component 'Dashboard' but no component declares it as output
   1 error

``ddd generate`` stops on the same error and writes nothing. There are two ways on from there.

**Describe the code that writes it.** The code writing ``VehicleSpeed`` gets a description, as
the component it is or as one standing for the old code, declaring the object as an output; its
old definition is deleted, and it includes its generated header. Nothing is relaxed and nothing
is left out, and the object is the project's like any other.

**Keep the old definition.** Relax the check, and leave the object out of the definitions.
Relaxed, DDD still writes the object, into a final group called ``<unresolved>``, and the
example templates define it there, as ``DDD_RETAIN volatile uint16_t VehicleSpeed;``. The run
takes them from ``templates``, a copy of the directory ``ddd templates-dir`` prints:

.. code-block:: text

   $ ddd generate c project.ddd.json -o gen -t templates -W missing-producer=info  # as above
   components/dashboard.ddd.json#component.interface[0]: info[missing-producer]: 'VehicleSpeed' is read by component 'Dashboard' but no component declares it as output
   1 info
   wrote       gen/ddd_globals.c (created)
   wrote       gen/ddd_globals.h (created)
   wrote       gen/ddd_types.h (created)
   wrote       gen/Dashboard.h (created)

Beside the old definition, DDD's is the multiple definition shown above, or one symbol with it
where ``-fcommon`` merges the two, as `The old definitions and declarations`_ says. A project's
own definition template can leave the group out by its name; in the loop over the groups of the
example template, that is:

.. code-block:: jinja

   {% for group in model.groups if group.name != "<unresolved>" %}

The definition file then defines nothing for the object, the old definition is its only one, and
the image links and reads what the old code writes. What remains is everything else DDD writes
of the object. The headers still declare it, ``Dashboard.h`` as
``extern volatile uint16_t VehicleSpeed;  /* produced by <unresolved> */``, and the a2l still
describes it. Given ``--image``, the a2l takes the address of the old definition, and holds that
definition to the description: one without the ``volatile`` the description states is
``elf-mismatch``. The image is also where DDD checks that some code defines what the group leaves
out: an object the image has no address for is ``address-missing``, a warning, and reaches the
a2l at address 0. At the link, an object no code defines is an undefined reference where code
reads it, and the repository's compile service (:doc:`build_integration`), whose symbol check
reads the objects of the generated sources alone, reports every object of the group as declared
by DDD and not defined.

The relaxation is ``-W missing-producer=info`` rather than ``ignore``: an info names every such
object in every run and fails nothing, ``--strict`` included, since that turns warnings alone
into errors, while ``ignore`` names none. A build through the cmake module gives it as
``SEVERITY missing-producer=info`` of ``ddd_generate()``, beside the template directory as
``TEMPLATE_DIRECTORY``.

The a2l kept by hand
--------------------

DDD writes the a2l from the descriptions. A variable becomes one record named after it,
``MEASUREMENT VehicleSpeed`` here, and a structured variable one record for each of its leaves,
named by its access path (:doc:`a2l`). DDD reads nothing of the a2l a project kept by hand: no
command imports its records, merges them into the file DDD writes or compares the two, and
``ddd compare`` takes a dictionary or a description on either side. What the old file says of
the target rather than of the variables - the ``A2ML``, the module's ``IF_DATA``, an ``EPK``, a
``MEMORY_SEGMENT`` - DDD does not model, and it moves into a module fragment the a2l holds
unchanged (:ref:`a2l-module-fragment`). A project declaring a named constant cannot carry a
``MOD_PAR`` through the fragment, and so no ``EPK`` and no ``MEMORY_SEGMENT``.

Two things a record of the old file may state about how a variable is shown have keys in a
description: the ``a2l`` block of a definition states the name a calibration tool shows,
``display_identifier``, and the display format, ``format``, which the a2l writes as
``DISPLAY_IDENTIFIER`` and ``FORMAT``. They are the producer's to state, and a reader's reach the
a2l only while no description produces the object. ``export: false`` in the same block keeps an
object out of the a2l, unless another declaration of it states ``true``
(:ref:`who-asks-for-an-export`).

A calibration dataset written against the old file, or a recording, is keyed by the names of its
records. Where those were the variables' names, the file DDD writes has records of the same
names. Whether each of them also states what the old record stated - its datatype, its
conversion, its limits - is for the project to compare, with its own tools, since DDD has nothing
to compare the first file with. DDD's comparison starts at the first baseline.

The first baseline
------------------

Once DDD generates a delivery, every later one can be compared with it. Each output and local
first gets an identity, so that a rename is reported as a rename, and then the dictionary is
archived:

.. code-block:: bash

   ddd id --assign components/*.ddd.json
   ddd dump project.ddd.json -o baseline.json -W missing-producer=info

A later delivery is held to the baseline by ``ddd compare baseline.json project.ddd.json``, or
in the gate by ``ddd check project.ddd.json --baseline baseline.json``. ``ddd dump``,
``ddd compare`` and ``ddd check --baseline`` each report what ``ddd check`` reports of the
project and exit with 1 on an error, so a project keeping an old definition gives
``-W missing-producer=info`` to each command on this page that reads the project,
``ddd generate``, ``ddd dump``, ``ddd compare`` and ``ddd check``, for as long as it keeps the
definition: given to the dump alone, it leaves both comparisons failing on ``missing-producer``.
An object described since is ``added-object``, an info. An object that no component produced in
the baseline and one produces now - an object of the old code, once its writer is described - is
``changed-owner``, a warning. Given ``--renames`` and a file, ``ddd compare`` writes there the old
and the new name of each renamed object, which is what a dataset keyed by the old names is
migrated with; :doc:`comparing_deliveries` is the guide.

What DDD cannot state
---------------------

These are the limits an existing project meets.

* An object defined by code DDD does not write. A reader of one is ``missing-producer``, and the
  two ways on are the ones above.
* An object both the software and the calibration tool write. Calibration data is generated
  ``const``, so a value the software writes itself, a learned one say, is a ``measurement``, and
  the a2l DDD writes declares no measurement writable: it writes no ``READ_WRITE``
  (:doc:`acronyms`).
* An object with two writers. A second component declaring it as an output is
  ``multiple-producers``, an error, and so it is where the two are variants of one build, their
  declarations under exclusive conditions such as ``defined(VARIANT_A)`` and
  ``defined(VARIANT_B)``. DDD holds the object to one of the two writers, picked by component
  name and not by the order of the includes: the writer whose name comes first in ASCII order,
  in which capital letters precede lower-case ones. It warns of every declaration whose
  condition differs from that writer's, the second writer's and that of a reader stating none:
  ``condition-mismatch``, a warning. With ``multiple-producers`` relaxed to a warning, the
  definition file defines the object under that writer's condition alone, and the build of the
  other variant fails to link where its code uses the object.
* Two instances of one component. A second description of a component's name is
  ``duplicate-component``, an error, and two components producing objects of one name are
  ``multiple-producers``: each instance needs a description, a component name and object names
  of its own.
* Two objects of one name. A ``local`` object is defined in the definition file like any other,
  with external linkage, so two components declaring a local of one name are ``local-conflict``,
  an error, where the old code could keep a ``static`` of that name in each of two files.
* The initial value of a structured object. An ``init`` on one is ``type-kind``, an error, and
  one written member by member, as an object, is ``schema``, an error; DDD defines a structured
  object with no initialiser. The code that starts a structured ``measurement`` sets the values
  its old initialiser gave it. A structured ``parameter``, the one kind of calibration data a
  structure can be, is defined ``const``, as ``DDD_RETAIN const Filter_t SpeedFilter;`` with
  the example templates, so code writing it does not compile; where its old definition held
  values, nothing DDD writes holds them, and no description can state them.
* An axis whose input is one member of a structure or one element of an array. An axis names
  the measurement indexing it, ``input``: an access path such as ``Wheel.speed`` or
  ``WheelSpeeds[1]`` is not a name, and is ``schema``, an error, and a structured or an array
  measurement named whole is ``reference-kind``, an error.
* A curve with axis points of its own. A curve names the axis it is interpolated over, ``axis``,
  which is an object of its own, of kind ``axis``: the curve's record in the a2l describes its
  axis as a ``COM_AXIS``, with an ``AXIS_PTS_REF`` naming that object. A curve without one is
  ``schema``, an error.
* A variable of a type DDD has no description for: a pointer, a union or an ``_Atomic`` type,
  which ``ddd tool from-elf`` refuses as ``elf-type-unsupported`` (:doc:`toolbox` lists the
  others), and a whole variable of an external type, which only a structure member may name
  (``type-kind``).
