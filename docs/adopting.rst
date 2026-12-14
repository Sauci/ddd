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

#. **Name the files.** A description is a ``*.ddd.json`` file, and a file named otherwise is
   ``file-extension``, an error under which the file is not read. A project whose json files
   exist under other names can have them read with ``-W file-extension=warning`` while it renames
   them. ``ddd_add_component`` of the cmake module does not take such a file: it refuses one
   named otherwise when the build is configured.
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
#. **Generate, and delete the old definitions in the same change.** The definitions DDD writes
   replace them, as the next section shows.
#. **Include the generated headers.** A component's code includes its header, ``Dashboard.h`` for
   the component ``Dashboard``, in place of its own ``extern`` lines.
#. **Take the first baseline,** so that every delivery after it can be compared with it
   (`The first baseline`_).

The old definitions and declarations
------------------------------------

Once a component is described, DDD defines each object it produces or keeps to itself, and the
old definition of each has to go in the same change. Left where it was, it is a second definition
of the symbol, which the link refuses with gcc 12's default, ``-fno-common``:

.. code-block:: text

   $ gcc -o vehicle ddd_globals.o dashboard.o speed.o main.o  # gcc 12.2, GNU ld 2.40
   /usr/bin/ld: speed.o:(.bss+0x0): multiple definition of `VehicleSpeed'; ddd_globals.o:(.bss+0x0): first defined here
   collect2: error: ld returned 1 exit status

Built with ``-fcommon``, the same link succeeds wherever one of the two definitions has no
initialiser, and DDD writes none for an output that states no ``init``: the two become one
symbol, and nothing reports that the sources define it twice. Two definitions that both have an
initialiser are refused under ``-fcommon`` as well.

An ``extern`` the old code keeps meets the generated declaration only in a unit that includes the
generated header, and there one stating other qualifiers or another type is a compile error. In a
unit of its own, nothing compares it: a reader declaring ``extern uint16_t VehicleSpeed;``,
without the ``volatile`` the description states, compiles and links, and so does one declaring
it a ``uint32_t``. Where gcc built the image with ``-g``, ``ddd generate a2l --image`` reads the
declarations its debug information records, and names each unit whose declaration states other
qualifiers than the description, ``elf-mismatch``, a warning; a declaration of another type with
the same qualifiers is not reported. A unit that includes the generated header in place of its
``extern`` is left with the declaration the description states.

One component at a time
-----------------------

A project can move onto DDD one component at a time, repeating the order of work above for each.
While a description is being written,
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
says so. A component's description produces an object or keeps it to itself, and DDD defines it,
or reads it, and another description has to produce it. A reader described before its writer is
stopped by the check:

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
Relaxed, DDD still writes the object, into a last group of the definitions called
``<unresolved>``, and the example templates define it there, as
``DDD_RETAIN volatile uint16_t VehicleSpeed;``. The run takes them from ``templates``, a copy of
the directory ``ddd templates-dir`` prints:

.. code-block:: text

   $ ddd generate c project.ddd.json -o gen -t templates -W missing-producer=info  # as above
   components/dashboard.ddd.json#component.interface[0]: info[missing-producer]: 'VehicleSpeed' is read by component 'Dashboard' but no component declares it as output
   1 info
   wrote       gen/ddd_globals.c (created)
   wrote       gen/ddd_globals.h (created)
   wrote       gen/ddd_types.h (created)
   wrote       gen/Dashboard.h (created)

Beside the old definition, DDD's is the multiple definition shown above, or, under
``-fcommon``, one symbol with it. A project's own definition template can leave the group out by
its name; in the loop over the groups of the example template, that is:

.. code-block:: jinja

   {% for group in model.groups if group.name != "<unresolved>" %}

The definition file then defines nothing for the object, the old definition is its only one, and
the image links and reads what the old code writes. What remains is everything else DDD writes
of the object. The headers still declare it, ``Dashboard.h`` as
``extern volatile uint16_t VehicleSpeed;  /* produced by <unresolved> */``, and the a2l still
describes it. Given ``--image``, the a2l takes the address of the old definition, and holds that
definition to the description: one without the ``volatile`` the description states is
``elf-mismatch``. DDD does not check that some code defines what the group leaves out. An object
no code defines is an undefined reference at the link, and the repository's compile service
(:doc:`build_integration`), whose symbol check reads the objects of the generated sources alone,
reports every object of the group as declared by DDD and not defined.

The relaxation is ``-W missing-producer=info`` rather than ``ignore``: an info names every such
object in every run and fails nothing, ``--strict`` included, since that turns warnings alone
into errors, while ``ignore`` names none. A build through the cmake module gives it as
``SEVERITY missing-producer=info`` of ``ddd_generate()``, beside the template directory as
``TEMPLATE_DIRECTORY``.

The a2l kept by hand
--------------------

DDD writes the a2l from the descriptions. A variable becomes one record named after it,
``MEASUREMENT VehicleSpeed`` here, and a structured variable one record for each of its leaves,
named by its access path (:doc:`generated_artefacts`). DDD reads nothing of the a2l a project
kept by hand: no command imports its records, merges them into the file DDD writes or compares
the two, and ``ddd compare`` takes a dictionary or a description on either side. What the old
file says of the target rather than of the variables - the ``A2ML``, the module's ``IF_DATA``,
an ``EPK``, a ``MEMORY_SEGMENT`` - DDD does not model, and it moves into a module fragment the
a2l holds unchanged (:ref:`a2l-module-fragment`). A project declaring a named constant cannot
carry a ``MOD_PAR`` through the fragment, and so no ``EPK`` and no ``MEMORY_SEGMENT``.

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

``ddd dump`` reports what ``ddd check`` reports and exits with 1 on an error, so a project
relaxing a check for its build relaxes it for the dump too. A later delivery is held to the
baseline by ``ddd compare baseline.json project.ddd.json``, or in the gate by
``ddd check project.ddd.json --baseline baseline.json``. An object described since is
``added-object``, an info. An object that no component produced in the baseline and one produces
now - an object of the old code, once its writer is described - is ``changed-owner``, a warning.
Given ``--renames`` and a file, ``ddd compare`` writes there the old and the new name of each
renamed object, which is what a dataset keyed by the old names is migrated with;
:doc:`comparing_deliveries` is the guide.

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
  ``multiple-producers``, an error.
* Two objects of one name. A ``local`` object is defined in the definition file like any other,
  with external linkage, so two components declaring a local of one name are ``local-conflict``,
  an error, where the old code could keep a ``static`` of that name in each of two files.
* The initial value of a structured object. DDD writes none for one, and an ``init`` on it is
  ``type-kind``, an error: the code that starts the object writes what an initialiser in the old
  definition held.
* A variable of a type DDD has no description for: a pointer, a union or an ``_Atomic`` type,
  which ``ddd tool from-elf`` refuses as ``elf-type-unsupported`` (:doc:`toolbox` lists the
  others), and a whole variable of an external type, which only a structure member may name
  (``type-kind``).
