Consistency checks
==================

The global variables of a component based project are declared in as many files as there are
components, and nothing in the c language ties those declarations together: a component that
reads ``SharedValue`` as an unscaled ``uint16`` and a component that writes it as an ``sint16``
in percent with a factor of 0.5 compile perfectly well, link without a word, and produce a
value that is wrong by a factor of two - or by 65536, once the sign bit travels. The
disagreement is invisible to the compiler because each translation unit only ever sees its own
opinion of the variable. DDD sees all of them, because every declaration passes through it
before a single line of c is written, and that is what the consistency checks are for: they
are the only place in the tool chain where "these two components do not mean the same thing by
this name" can still be said cheaply, on a source file, with a location, instead of expensively,
at link time or in the calibration lab.

The same checks run on every command that resolves a project - ``check``, ``generate``, ``list``
and ``dump`` - so the artefacts can never be generated from inputs that were not checked.
``ddd generate`` refuses to write anything while an error is outstanding, unless it is told to
with ``--force``, which the errors of the checks allow and those of reading or validating a file
do not:

.. code-block:: text

   $ ddd generate all examples/inconsistent/project.ddd.json -o build/gen -t examples/templates
   ...
   4 errors, 1 warning, 1 info
   $ echo $?
   1

What a check is
---------------

A check is a rule with a **stable identifier** and a **default severity**. The identifier is
the kebab-case name that appears in every finding - ``multiple-producers``,
``definition-mismatch``, ``unused-output`` - and it is part of the tool interface rather than
an implementation detail: a build script pins it in a severity override, a ci job greps for it,
a code review discusses it. Identifiers therefore do not change once they have been published.
A check may be added in a later release, and the wording of a message may improve, but a name
a project has written into its build files keeps meaning what it meant.

The authoritative list is the one the tool prints itself, which is also how the tables further
down should be read after a DDD upgrade:

.. code-block:: text

   $ ddd checks
   file-not-found                error    a referenced file does not exist (fixed)
   json-syntax                   error    a file is not valid json (fixed)
   file-kind                     error    the top level key of a file names no description kind, or several (fixed)
   file-extension                error    a description file is not named '*.ddd.json'
   schema                        error    a file does not match the DDD contract (fixed)
   include-cycle                 error    projects include each other recursively (fixed)
   include-depth                 error    a project's include tree goes more than 64 levels deep (fixed)
   include-empty                 error    an include pattern matches no file
   plugin-not-found              error    a project names a plugin that cannot be found (fixed)
   plugin-invalid                error    a plugin module does not expose a well formed PLUGIN, or two plugins claim one name (fixed)
   plugin-changed                error    a plugin named by its path changed since ddd gui imported it, so ddd gui runs the old code until it is restarted
   duplicate-component           error    two different files declare the same component name
   duplicate-type                error    two different files declare the same type name
   duplicate-unit                error    a unit is declared more than once, in one file or across files
   duplicate-section             error    a memory section is declared more than once, in one file or across files
   duplicate-constant            error    a constant is declared more than once, in one file or across files
   ...

The ``(fixed)`` marker means the severity of that check cannot be changed; the reason is in
`Severity policy`_ below.

Anatomy of a finding
~~~~~~~~~~~~~~~~~~~~

Every finding is one line, in a shape an editor or a log parser can pick apart, followed by
zero or more indented notes:

.. code-block:: text

   $ ddd check examples/inconsistent/project.ddd.json
   examples/inconsistent/component_b.ddd.json#component.interface[0]: error[multiple-producers]: 'SharedValue' is written by component 'ComponentB' and by component 'ComponentA'; exactly one writer is allowed
       note: examples/inconsistent/component_a.ddd.json#component.interface[0]: also written here
   ...

The part before the first colon is the location: the path of the description file, relative to
the working directory when it lies below it, followed by ``#`` and a dotted json pointer into
the document. The pointer is what makes a finding actionable in a project of a hundred
components - ``component.interface[0]`` is the first entry of the ``interface`` array,
and ``component.interface[0].definition`` narrows it further to the definition object inside
it. A key no pointer can spell - one holding a ``.`` or a bracket, or no character at all - is
named in the message of a finding at or under it, which points at the object holding the key. A
finding about json DDD refuses - a key spelled twice, ``NaN`` - points at the key or the value it
refuses as well. One
about text that is no json at all carries a line and a column instead, the place the parser
stopped at, because there is no document to give a pointer into; or neither, at the file, where
the text is not utf-8, nests deeper than the parser reads, or is no json past a refusal, which
then has no place to point at:

.. code-block:: text

   $ ddd check broken.ddd.json
   broken.ddd.json:4:22: error[json-syntax]: Expecting value
   1 error

Then comes ``severity[check]``, and then the message. The notes are the second half of the
story: almost every disagreement is a disagreement *between two places*, and a finding that
pointed at only one of them would send its reader hunting for the other. The note therefore
names the declaration the finding was measured against - "also written here", "reference
declaration", "declared local here" - with a location of its own.

Findings are printed errors first, then warnings, then information, and within one severity by
file and by position in the file, so that fixing one finding does not shuffle the others around
in the next run. The run ends with a one line summary (``4 errors, 1 warning``) or, when a
project is entirely clean, with a statement of what was checked:

.. code-block:: text

   $ ddd check examples/demo/demo.ddd.json
   ok: 23 variables in 4 components are consistent

All of this goes to **stderr** - every finding, every note and the closing summary or ``ok:``
line. Stdout is reserved for whatever the command was asked to produce: the dictionary of
``ddd dump``, the table of ``ddd list``, the schema of ``ddd schema``. The two streams never
carry each other's content, which is what makes
``ddd dump project.ddd.json > baseline.json`` safe - the findings cannot end up inside the
artefact.

Severity policy
---------------

Not every project is at the same point in its life. A project being migrated onto DDD starts
with descriptions that are incomplete on purpose; a component being developed on its own cannot
see the components that produce its inputs; a project approaching a release wants the build to
fail on what was merely a warning last month. Each check therefore carries a default severity
which the project can change, per run, with ``-W`` (long form ``--severity``), repeatable:

.. code-block:: bash

   ddd check project.ddd.json -W unused-output=info
   ddd check project.ddd.json -W missing-id=error -W empty-component=ignore
   ddd check project.ddd.json --strict

A project being migrated onto DDD relaxes some checks on the way: :doc:`adopting` says which,
and what relaxing ``missing-producer`` does to its build.

The four levels are:

``error``
   The finding fails the run: the exit code becomes 1, and ``ddd generate`` writes nothing.

``warning``
   The finding is printed and counted, but the run still succeeds. Something is suspect and a
   human should look at it.

``info``
   The finding is printed and counted, and nothing else happens. Useful to keep a rule visible
   without letting it interrupt anybody.

``ignore``
   The finding is not produced at all. It appears neither in the text output, nor in the json
   output, nor in the summary counts.

``--strict`` reports as an error everything that would be reported as a warning. It is applied
*after* the ``-W`` overrides, on the effective severity, and that order is what makes the two
options composable: a project can turn its warnings into errors and still exempt the one check
it has consciously decided to live with.

.. code-block:: text

   $ ddd check examples/inconsistent/project.ddd.json --strict -W unused-output=info
   ...
   examples/inconsistent/component_a.ddd.json#component.interface[1]: info[unused-output]: 'UnusedSignal' is written by component 'ComponentA' but declared as input by nobody
   4 errors, 1 info

The policy belongs to the project rather than to the engineer who happens to be typing: whoever
checks the project should get the same verdict as the build server, so the overrides are best
written once into the build system - the CMake integration takes them as ``SEVERITY`` and
``STRICT`` arguments, see :doc:`build_integration` - instead of being remembered by hand. The
relaxations of that policy reach a baseline given as a project description as well, so a project
that builds with ``-W missing-producer=ignore`` can compare its branch against its trunk; its
promotions and ``--strict`` do not, see :doc:`comparing_deliveries`.

A :doc:`plugin <plugins>` check is spelled ``<plugin>/<check>`` and takes the same overrides
a built-in check does - ``-W layout/duplicate-key=warning``, ``--strict``, ``ignore`` - the
prefix being the only thing that keeps two plugins, or a plugin and a built-in check, from
colliding on one identifier. Which checks a run actually registers is only known once its
plugins are loaded, which happens after the command line is parsed, so an override naming a
plugin check is accepted provisionally at that point and verified once the project is read;
one naming a check no loaded plugin registered is then the same usage error an unknown
built-in check is. It is verified whether or not the read found anything - the plugins are
loaded before the rest of the project, so a typo does not wait for the first run that happens
to load cleanly - and a run given a baseline as well is held to the baseline's plugins too,
which it loaded to analyse it. Where a plugin the run names was skipped (``--no-plugins``),
which checks it registers is not known, and an override naming a plugin's check is accepted
unverified.

.. _checks-a-component-on-its-own:

Checking a component on its own
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Checking a single component before it is integrated is the one case where a relaxed policy is
the normal thing to do, because the components producing its inputs and consuming its outputs -
and the files declaring the types, units, sections, constants and rasters it names - are by
definition not part of the file:

.. code-block:: text

   $ ddd check examples/demo/components/controller.ddd.json
   examples/demo/components/controller.ddd.json#component.interface[0]: error[missing-producer]: 'ValueA' is read by component 'Controller' but no component declares it as output
   examples/demo/components/controller.ddd.json#component.interface[1]: error[missing-producer]: 'ValueB' is read by component 'Controller' but no component declares it as output
   examples/demo/components/controller.ddd.json#component.interface[2]: warning[unused-output]: 'ValueE' is written by component 'Controller' but declared as input by nobody
   ...
   2 errors, 6 warnings

   $ ddd check examples/demo/components/controller.ddd.json --standalone
   ok: 14 variables in 1 component are consistent

``--standalone`` is that policy, and the whole of it. It holds back the nine checks that need
every component of a project - ``missing-producer``, ``unknown-constant``,
``unknown-extension``, ``unknown-raster``, ``unknown-reference``, ``unknown-section``,
``unknown-type``, ``unknown-unit`` and ``unused-output`` - and touches nothing else of the
analysis, so everything DDD can decide from the file in front of it is still reported. A check a
plugin registers with ``needs_every_component`` is held back with them (see :doc:`plugins`).
Beside
``--baseline``, a producer the candidate lost is said by the comparison instead, as an error the
floor does not reach (``missing-producer`` below). A variable that no file given lets the run
resolve is said by the comparison too, as an error (``uncompared-object``). Of a component checked
alone, a declaration one of the nine drops is left out of the dictionary in silence as well, because
``incomplete-project`` - the trace a dropped declaration leaves when the finding that says
why is silenced - has nothing to say where the missing file is the reason: the constant, the
raster or the type is declared, in a file this run was not handed. Given a project root, the
flag holds the nine back all the same and keeps that trace for them: the run was handed every
file the project lists, so what no file declares is missing from the project. The trace stays
as well for the other cause it has, a check the caller's own ``-W`` relaxed, which takes a
variable out of ``ddd list`` and ``ddd dump`` whether the run was given one component or a whole
project. A project file that lists a component and the files it shares, given with ``--standalone``
and ``--baseline``, is how such a component is compared with its predecessor:
:ref:`comparing-a-component-on-its-own` has the rules. Whether a check needs the whole project is
stated where the check itself is - ``ddd checks`` marks each one ``(project)`` - and that is what
keeps this set, the one the language server holds back for a file no build claims (see
:doc:`editor_integration`) and the one the per-component target of the CMake integration silences
(see :doc:`build_integration`) from drifting apart.

The flag sets the floor rather than having the last word: an explicit ``-W`` on the same run
still wins, so a supplier who does want to hear about outputs nobody reads asks for that one
back with ``--standalone -W unused-output=warning``. ``ddd list`` and ``ddd dump`` take the
flag as well: a component that names its project's vocabulary, or carries the block of a
plugin only its project loads, is listed or dumped on its own under the same policy.

Naming the overrides by hand instead is the mistake the flag exists to end. Two of the nine
are about the other side of the interface; the other seven are about names the component uses
and the file it lives in does not carry - a type, a unit, a section, a constant, a raster, a
plugin's ``extensions`` block, an axis or an input quantity another component declares, and
the declaration DDD then has to drop. A component using the vocabulary of its project meets
the second group at once:

.. code-block:: text

   $ ddd check examples/vocabulary/pump.ddd.json -W missing-producer=ignore -W unused-output=ignore
   ...
   6 errors

   $ ddd check examples/vocabulary/pump.ddd.json --standalone
   ok: 3 variables in 1 component are consistent

The eight checks whose severity is fixed
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Eight checks cannot be relaxed: ``file-not-found``, ``json-syntax``, ``file-kind``,
``schema``, ``include-cycle``, ``include-depth``, ``plugin-not-found`` and
``plugin-invalid``. Six of them
report that a description could not be *read*, and a file that cannot be read has nothing
further to say. Downgrading them would not make the project more permissive, it would make
the rest of the run meaningless: a file that is not valid json contributes no declarations,
so every variable it produces would be reported as having no producer and every name it
defines would look free. The tool would bury the one real finding - "this file has a comma
too many on line 4" - under a page of consequences. ``include-depth`` is the same story
told about a tree rather than a file: the entry that goes too deep is not followed whatever
the finding is reported as, so relaxing it would hide the absence rather than allow it. The
other two report that a project names a plugin that cannot be found, or that is not well
formed - a project cannot be interpreted without the plugins it names, for the same reason.

The same reasoning explains why every other check reported while the files are read *is*
relaxable. DDD read the file tree perfectly well, it just has something to say about what it
found there:

* ``file-extension``: a description named ``foo.json`` instead of ``foo.ddd.json`` is fully
  understood.
* ``include-empty``: an include pattern that is legitimately empty in one variant of a project is
  a normal thing to allow.
* ``duplicate-component``, ``duplicate-type``, ``duplicate-unit``, ``duplicate-section``,
  ``duplicate-constant`` and ``duplicate-raster``: of two declarations of one name, the one whose
  file's path sorts first by code point stands, the earlier of two in one file, whichever is read
  first, and the other is read and dropped, the finding naming what went.
* ``incomplete-project``: where one of those checks is set to ``ignore``, this one names what went.
* ``unknown-extension``: a block for a plugin the project does not load is kept as written.
* ``plugin-skipped``: the run was asked, with ``--no-plugins``, to do without the plugin.
* ``empty-vocabulary``: a types, units, constants, sections or rasters file may declare nothing.

(``duplicate-declaration``, ``duplicate-id`` and ``duplicate-event`` are named alike but belong to
the interface checks below, which need the assembled project.)

Trying to change a fixed check is a usage error rather than a silently ignored request, as is
naming a check or a severity that does not exist - the value of stable identifiers would be
lost if a typo in a build script quietly disabled a rule:

.. code-block:: text

   $ ddd check examples/inconsistent/project.ddd.json -W schema=warning
   ddd: the severity of check 'schema' cannot be changed
   $ echo $?
   2

   $ ddd check examples/inconsistent/project.ddd.json -W typo=warning
   ddd: unknown check 'typo'

   $ ddd check examples/inconsistent/project.ddd.json -W unused-output=fatal
   ddd: unknown severity 'fatal' for check 'unused-output', expected one of error, warning, info, ignore

.. note::
   As long as anything reported while the files are read stands as an error - one of the eight
   above, or one of the relaxable ones beside them - the interface checks do not run at all:
   the project has not been assembled, so there is nothing to compare. On a project that is
   broken in both ways the findings therefore arrive in two waves - repair the file tree, and
   the interface findings appear on the next run. This is why ``consumer-extension``, which
   speaks about a plugin's block on a declaration, is never seen while ``unknown-extension`` is
   an error on the same block.

   Relaxing whichever check fired is the other way through: ``-W file-extension=warning`` or
   ``-W duplicate-unit=warning`` lets the second wave arrive immediately, while a fixed check
   leaves repairing the tree as the only way. Under ``--strict`` a warning is an error as well,
   so there it takes ``info`` or ``ignore``: ``ddd check --no-plugins --strict`` reports the
   plugins it skipped and no interface finding, until ``-W plugin-skipped=info`` lets them by.

The checks
----------

The tables below list the checks as ``ddd checks`` reports them, grouped by their default
severity. The identifier and the default severity are the two things a project pins; the third
column says what the tool is actually looking at when the check fires.

Errors
~~~~~~

An error means the project is wrong, in the sense that generating from it would produce c code
or an a2l file that does not do what the description says - or that does not compile at all.

.. list-table::
   :header-rows: 1
   :widths: 24 14 62

   * - Check
     - Default
     - Fires when
   * - ``file-not-found``
     - error (fixed)
     - a file named on the command line or reached through an ``includes`` pattern does not
       exist, is a directory, or cannot be read.
   * - ``json-syntax``
     - error (fixed)
     - a description file is not valid json, is nested too deeply to read, or is not valid
       utf-8; or it is json DDD refuses: an object spelling one key twice, ``NaN``,
       ``Infinity``, a number no double holds, a string holding a lone surrogate, or a second
       byte order mark. The finding carries the line and the column the parser stopped at, or
       the pointer of the key or the value it refuses; or neither, at the file, where the text
       is not utf-8 (the message names the byte), nests too deeply to read, or is no json past a
       refusal, which then has no place to point at.
   * - ``file-kind``
     - error (fixed)
     - the top level of the document is not a json object, or names none of the description
       kinds (``project``, ``component``, ``types``, ``units``, ``sections``,
       ``constants``, ``rasters``), or several of them at once. A dumped data dictionary
       handed to a command that reads descriptions is recognised as one and named as one,
       rather than counted as a description stating three kinds at once.
   * - ``file-extension``
     - error
     - a description file is not named ``*.ddd.json``. Relaxable with
       ``-W file-extension=warning`` while a project is being migrated.
   * - ``schema``
     - error (fixed)
     - the document does not match the DDD contract: a missing or unknown key, a value of the
       wrong type, a datatype that does not exist, a shape or a nesting beyond what DDD
       carries. One finding per violated constraint - of the rules across several keys of one
       object, the first it breaks - each pointing at the offending key, a missing one
       included; a key no pointer can spell, holding a ``.`` or a bracket or no character at
       all, is named in the message, and the finding points at the object holding it. It also
       fires on an archived dictionary written by a newer DDD than the one reading it, on a
       whole number of more digits than python converts, at the number, the rest of its file
       not read, and on an ``extensions`` block holding a number python's reader takes for
       infinity, such as ``1e400``, or a whole number past 64 bits, each at the number, or
       nesting more than 64 levels of arrays and objects, at the block.
       It is also what refuses a string conversion on anything but a one dimensional byte
       array, or beside a unit, limits or a display format.
   * - ``include-cycle``
     - error (fixed)
     - a project includes a file which, directly or indirectly, includes it again. A diamond -
       the same component reached through two paths - is not a cycle and is quietly used once.
   * - ``include-depth``
     - error (fixed)
     - the include tree of a project goes more than 64 levels deep, counting the root as the
       first, a file of any kind as a level, and a file that several routes reach at the
       shallowest of them. One finding, at the entry that crosses the limit; that file and
       everything under it is left out, and the rest of the project is read as usual.
   * - ``include-empty``
     - error
     - an ``includes`` pattern matches no file, which usually means a renamed directory or a
       typo rather than a component that genuinely has no description.
   * - ``duplicate-component``
     - error
     - two different files declare a component of the same name. Component names have to be
       unique: each component gets a generated header named after it.
   * - ``duplicate-type``
     - error
     - two different files declare a type of the same name. Which of two answers the generated
       c would get is not something an include order should decide, so the declaration whose
       file's path sorts later by code point is refused rather than allowed to win, whichever
       is read first. One file declaring a name twice is the other half of the
       same rule and is not this check: a types file is validated as a whole before anything
       looks at what other files declare, so the repeat is a ``schema`` error, located at the
       ``name`` given the second time, where ``duplicate-unit``, ``duplicate-section``,
       ``duplicate-constant`` and ``duplicate-raster`` cover both cases.
   * - ``unknown-type``
     - error
     - a ``typename`` names no type any file of the project declares - on a component
       declaration or on a structure member alike. It is refused rather than skipped, because
       an object of unknown storage has no limits, no size and nothing later to check
       against. The nearest known name is suggested, which is what answers a transposition
       like ``unit16``.
   * - ``duplicate-unit``
     - error
     - a unit is declared more than once, in one file or across files. The vocabulary is a set of
       spellings, so a second entry is either a copy that will drift or a disagreement about the
       description, and neither is worth keeping quiet.
   * - ``duplicate-section``
     - error
     - a memory section is declared more than once, in one file or across files: either a copy that
       will drift or a disagreement about its properties, and neither is worth keeping quiet.
   * - ``duplicate-constant``
     - error
     - a constant is declared more than once, in one file or across files (see the
       :doc:`constants file <file_formats/constants>`): either a copy that will drift or a
       disagreement about the value, and a size that depends on which file loads first is
       exactly what the vocabulary exists to prevent.
   * - ``unknown-section``
     - error
     - a definition names a memory section no file declares (see the
       :doc:`sections file <file_formats/sections>`). Unlike a unit there is no free text
       fallback: a section without declared properties is a name the placement checks can
       say nothing about. The nearest declared name is suggested.
   * - ``section-access``
     - error
     - a measurement, which the software writes, is placed in a ``read-only`` section. A
       calibration object may live in either direction: ``const`` data in RAM is a mirrored
       calibration. But not beside a measurement: the example templates define calibration
       data ``const`` and a measurement without it, and gcc and clang refuse a ``const`` and
       a writable object in one section, a section type conflict, so a calibration object in
       a ``read-write`` section that also holds a measurement is reported at its ``section``,
       with a note at the measurement's. A project whose templates spell the qualifier
       otherwise relaxes it. A reader's ``section``, refused as ``consumer-storage``, places
       nothing and is not weighed in the pair.
   * - ``raster-kind``
     - error
     - a raster is stated on a calibration object (see the
       :doc:`rasters file <file_formats/rasters>`). A calibration object becomes a
       ``CHARACTERISTIC`` rather than a ``MEASUREMENT`` in the generated a2l, and no DAQ
       list - the schedule a raster names - carries one.
   * - ``unknown-constant``
     - error
     - a shape - a ``dimensions`` entry, or the ``size`` of an axis - names a constant no
       file of the project declares (see the
       :doc:`constants file <file_formats/constants>`). Like a section there is no free
       text fallback, because a name without a value is a dimension nothing can resolve.
       The nearest declared name is suggested.
   * - ``dimension-value``
     - error
     - a shape names a constant whose value is no array length: zero, negative, or not a
       whole number (see the :doc:`constants file <file_formats/constants>`). A constant
       holds any number, because most of what a project names is emitted and dimensions
       nothing; the rule a literal dimension obeys applies only where a shape names one,
       and is reported there. The declaration is dropped, as for an unknown constant. At a
       structure member it is the type that goes: a member of no known length leaves the
       structure without a size, so the type is unusable and every declaration naming it is
       dropped with it.
   * - ``unknown-raster``
     - error
     - a definition or a component names a measurement raster no file declares (see the
       :doc:`rasters file <file_formats/rasters>`). Like a section and unlike a unit there
       is no free text fallback: an event nothing describes is a name the a2l could only
       write as a number nobody chose. The nearest declared name is suggested.
   * - ``duplicate-raster``
     - error
     - a measurement raster is declared more than once, in one file or across files - the
       rule a unit, a section or a constant obey, since a raster is vocabulary like them.
   * - ``duplicate-id``
     - error
     - two data objects of one project carry the same ``id``. An identity relates an object
       to its predecessor in a delivery comparison, so one shared by two objects can relate
       neither, and a declaration copied with its ``id`` still in it is refused rather than
       paired wrongly.
   * - ``duplicate-event``
     - error
     - two measurement rasters claim the same event channel number (see the
       :doc:`rasters file <file_formats/rasters>`), which would put two rasters on one
       event.
   * - ``plugin-not-found``
     - error (fixed)
     - a project names a plugin, in ``plugins``, that cannot be found at the path or as the
       module it names. A project cannot be interpreted without the plugins it names, so
       there is nothing further to say.
   * - ``plugin-invalid``
     - error (fixed)
     - a plugin module raises while it is imported, exposes no ``PLUGIN``, exposes one that
       is not a well formed ``ddd.plugins.Plugin``, or claims a name another loaded plugin
       already has; and, in the language server and beside the listing of ``ddd sources`` and
       ``ddd artefacts``, a hook or a model of a plugin that raises. Fixed for the same reason
       as ``plugin-not-found``.
   * - ``plugin-changed``
     - error
     - filed by ``ddd gui`` alone, on the file of a plugin named by its path that holds other
       bytes than the server imported it from. A module is imported once per process, so the
       server goes on running the old code until it is restarted, and every finding of an
       analysis after the edit is that code's. The same bytes written again are no change, and
       ``ddd check``, which imports every plugin afresh, never files it. The Compare tab files
       it of a baseline's plugins as well. A module a plugin imports is not watched, and a plugin
       named as a module is not compared (see :doc:`plugins`).
   * - ``unknown-extension``
     - error
     - an ``extensions`` block, on the project or on a definition, names a plugin the
       project does not load. A block only means something to the plugin that owns it, so a
       misspelled or removed name is refused rather than kept as dead configuration;
       relaxing the check is how a project deliberately keeps a block that no installed
       plugin currently reads.
   * - ``unknown-unit``
     - error
     - a unit is not in the vocabulary the project declares (see the
       :doc:`units file <file_formats/units>`). Without a units file, units stay free text and
       the check never fires; with one - even one declaring nothing - every stated unit is
       checked where it is written, with the nearest declared spelling suggested. The empty
       unit is always allowed - a dimensionless value states no unit rather than a spelling of
       one.
   * - ``type-kind``
     - error
     - a declared type is used where its shape does not fit: a declaration naming a structure
       while being a curve, a map, an axis or a value block, all of which refer to other
       objects or are arrays of one datatype, or one stating an ``init``, which for a
       structure is written by the code that starts it rather than by the description. A
       declaration naming an external type is refused the same way: DDD knows neither its
       layout nor its meaning, so only a structure member may name one.
   * - ``type-cycle``
     - error
     - structures nest each other, directly or through others. The finding names the chain,
       ``A -> B -> C -> A``, because that says which member to remove; a structure that
       contains itself has no size at all.
   * - ``reserved-identifier``
     - error
     - a project, component, variable, type, structure member, enum, enumerator or constant
       name is one c keeps from a program where the generated code writes it, by the scopes of
       C11 7.1.3, or one DDD keeps for itself. Wherever it is written: a c keyword, a name
       declared by one of the headers the generated code includes (everything ``<stdint.h>``
       and ``<stdbool.h>`` bring in, so ``uint16_t`` is out), or one starting with two
       underscores, or with one underscore and a capital letter. At file scope, which a
       variable, a structure, an enum, an enumerator and a constant share: also a name starting
       with an underscore (``_speed``), and a name the C library declares with external linkage
       (``time``, ``log``, ``errno``), which a source including the library's header beside a
       generated one meets declared twice, but not its future directions, which would take
       ``total``. A structure member, a scalar type, a component and a project are held to what
       c reserves wherever a name is written; a member named after a macro of the C library
       that takes no arguments (``EOF``) is left to the project, a source including the macro's
       header ahead of the generated one breaking. ``errno`` is refused wherever it is written:
       MinGW's headers, which the generated header includes, define it as a macro, so that a
       member of that name stops the generated header itself. A double underscore anywhere in
       a name (``Speed__raw``) is refused as DDD's own rule and not c's: the example templates'
       scale macros (``<name>__FACTOR``) and the include guard of a component's header rely on
       it. An external type's name is refused only as a keyword, its header declaring it, so
       ``size_t`` from ``<stddef.h>`` is one.
   * - ``a2l-keyword``
     - error
     - a name that reaches the a2l as an identifier, or as a part of one, is a keyword or an
       enumeration value of ASAP2 1.6.1: ``MAP``, ``VALUE``, ``IDENTICAL``, ``ROOT`` and
       ``MODULE`` are among them, and the standard keeps identifiers off its index. The match is
       exact and case sensitive, so ``map`` is a name. It holds the project, a component that
       gets a group, an object the a2l carries, each member of a path and a
       ``display_identifier``, judged from the descriptions alone. It skips what the a2l keeps
       out and holds what the closure over references brings in: an object that
       states ``export: false`` for the a2l is skipped, unless an exported object names it, an
       axis under an exported curve or a measurement an exported axis names as its ``input``,
       and is held then; a member that states it is always skipped, since nothing names a
       member from outside. It reads neither the image nor the map, so an object a run drops
       because its build holds none of it (``condition-left-out``) still draws the error, and
       ``-W a2l-keyword=ignore`` relaxes it for that run. A member is the finding of the file
       that declares its structure, once. It
       is separate from ``reserved-identifier``, which is about c: a name can be fine for the
       compiler and forbidden by the a2l.
   * - ``name-collision``
     - error
     - two names that are distinct in the description files would become the same c
       identifier or the same generated file, or a generated file's name is one that a header
       already on the include path, or a system, keeps, or a scalar type is named like a
       variable or a constant: an enumerator and a variable, a variable and the name of an
       enum or of a declared type (the shipped types header makes an enum's and a structure's
       name a typedef name, and an external type's header declares its own, in the same file
       scope namespace as the variables; no generated file holds a scalar type's name, and a
       rule of DDD's own keeps a project's types in one namespace with its variables and its
       constants), an enumerator
       claimed by two enums (all enumerators share one c namespace), an enum and an
       enumerator of one name, of that enum or of another (the enum's typedef name and the
       enumerator share that namespace in the types header itself), a declared constant and
       a variable, an enum, an enumerator or a declared type (the constant reaches the
       generated code as an identifier of its own, in that same namespace, and the same rule
       of DDD's keeps a scalar type's name from it), a declared
       constant and the member of a structure (a member has a namespace of its own, but the
       constant is a preprocessor definition in the same types header and replaces the
       member's name where the structure declares it), two component names differing only in
       case, which ask for the same header on a case insensitive filesystem, a component
       whose header, ``<name>.h``, is a header of the C library or the bare name of one an
       external type is included from (no directory, a leading ``./`` ignored), compared
       without regard to case (the generated headers' directory comes ahead of the system's
       on the include path, and a case insensitive filesystem takes either case for the
       other), or a component or a project named after a Windows device, ``NUL``, ``CON``,
       ``AUX``, ``COM1``, ``LPT1`` and the rest, which a Windows that opens the device for a
       file of that name would lose the file of.
   * - ``duplicate-declaration``
     - error
     - one component declares the same variable twice, for instance once as ``input`` and once
       as ``output``. The second declaration is ignored for the rest of the run.
   * - ``consumer-storage``
     - error
     - an ``input`` declaration states ``init`` or ``section``. What a variable starts out
       as, and which memory it lives in, is decided by the component that produces it, so a
       component that only reads it is claiming storage it does not own - which is a
       different thing from the disagreements above, and is reported where the claim is
       written rather than where it is overruled. Relaxable, so a project migrating existing
       descriptions can lower it while the ``init`` and ``section`` keys are removed. This one
       and the three below are relaxed one by one: lowering it leaves a reader's raster, ``id``
       and ``extensions`` refused.
   * - ``consumer-raster``
     - error
     - an ``input`` declaration states a measurement raster (see the
       :doc:`rasters file <file_formats/rasters>`). Which event updates a variable is
       decided by the component that produces it, exactly as ``init`` and ``section`` are,
       so a reader stating one is claiming an authority it does not have.
   * - ``consumer-identity``
     - error
     - an ``input`` declaration states an ``id``. Which earlier delivery a variable continues
       is decided by the component that produces it, exactly as ``init`` and ``section`` are,
       so a reader stating one is claiming an identity it does not have.
   * - ``consumer-extension``
     - error
     - an ``input`` declaration states an ``extensions`` block. What a plugin knows about a
       variable is decided by the component that produces it, exactly as ``init``,
       ``section`` and ``id`` are, so a reader stating a block is claiming something it does
       not own.
   * - ``multiple-producers``
     - error
     - a variable is declared ``output`` by more than one component. Exactly one component owns
       the storage of a variable; two definitions would not link, or would be :ref:`folded into
       one <one-component-owns-each-variable>`.
   * - ``missing-producer``
     - error
     - a variable is read as ``input`` but no component declares it as an output. The generated
       consumer header would declare a symbol nobody defines. A producer whose own declaration
       could not resolve still counts as a producer, so a consumer of the same variable is not
       told that nobody produces it. ``ddd compare`` says it too of an object a dumped candidate
       lost the producer of while a component still reads it, at this severity and under this
       run's ``-W``, and so does ``ddd check --baseline --standalone`` of an output the component
       turned into an input, as an error whatever the floor says, since the floor does not reach a
       producer the baseline had; a project's own ``-W missing-producer=ignore`` still silences
       it.
   * - ``local-conflict``
     - error
     - a variable declared ``local`` by one component is also declared by another. ``local`` is
       a promise that the variable is nobody else's business, and DDD keeps it out of every other
       component's header accordingly. A reference is a use of it as much as a declaration is, so
       a curve, map or axis that another component produces and that names it as its ``axis``,
       ``x_axis``, ``y_axis`` or ``input`` is the same conflict, reported at the reference, and
       the object is not dropped. A curve another component only reads, which names the axis of
       the component that produces it, is no conflict, or it could have no reader.
   * - ``definition-mismatch``
     - error
     - two components describe the same variable differently in a property that changes what
       the value *means*: kind, datatype, unit, declared shape, conversion, volatility,
       physical limits, or the axis references of a curve or a map. A consumer that simply
       omits ``limits`` is not disagreeing and is not reported, because they are derived from
       the datatype and the conversion when nobody states them. ``volatile`` cannot be left
       out that way: every definition of every kind has to state it, so a difference there is
       always two components saying two different things rather than one of them saying
       nothing at all. An enum conversion is compared here by its name alone; the enumerators
       behind it are ``enum-conflict``'s, immediately below, so a reordered or revalued
       enumerator is that one finding rather than two.
   * - ``enum-conflict``
     - error
     - the same enum type name is defined with different enumerators. One c enum is generated
       per name, so only one set of enumerators can survive, and it is the first one met: a
       declared type's before a component's, the types in the order of their names by code point,
       the components in the order they are included. The header, the a2l, the dictionary and a
       comparison of two deliveries all go by it, and so do the checks of an object under the enum:
       its datatype has to hold those enumerators, and its limits and its ``init`` lie within their
       span, whatever its own file says of them.
   * - ``unknown-reference``
     - error
     - a curve, a map or an axis refers by name to an object no component declares. The
       referring object is dropped as unresolvable whatever severity this check is given -
       a curve without its axis has no shape, and an axis naming an absent measurement
       would leave a dangling name in the a2l - and ``incomplete-project`` reports the
       absence when the finding is silenced.
   * - ``reference-kind``
     - error
     - a reference points at an object of the wrong kind, for example the ``axis`` of a curve
       naming a measurement instead of an axis. A structured object is the wrong kind for the
       ``input`` of an axis as well, although an instance of a structure *is* a measurement:
       it reaches the a2l as one record per value-holding member and none of its own, so an
       axis indexed by it would carry a name the file does not declare. So are an array and a
       string, which have a record each: the a2l's input quantity names a measurement whole,
       never one of its elements, and a string holds text, where an axis is indexed by one
       number. The referring object is dropped as unresolvable too, exactly as
       ``unknown-reference`` drops one.
   * - ``init-invalid``
     - error
     - an initial value does not fit its datatype - out of range, written as a fraction for an
       integer, anything but ``true``, ``false``, ``1`` or ``0`` for a bool, ``1.0`` among
       them, ``true`` or ``false`` for any other datatype, or a magnitude a floating point
       datatype rounds to zero, such as ``1e-50`` on a ``float32`` - or an initialiser has a
       shape the variable does not have (for a curve or a map, the shape given by its axes), or
       the points an axis's initialiser states do not rise strictly, each above the one before,
       a scalar filling two points or more among them, or an enumerator does not fit the
       datatype of the variable, or does not fit into a c ``int``, which every enumerator has
       to (C11 6.7.2.2), or a string init that is not printable ASCII, leaves no room for its
       terminator, or sits on an object that is not a string. The values of one initialiser
       that are wrong in the same way are one finding, which names how many there are and what
       else is among them: a table typed one datatype too narrow is one mistake, not one per
       element. The raw values a :doc:`table conversion <file_formats/conversions>` lists are held to
       the storage in the same ways, a bitfield's width included.
   * - ``table-not-invertible``
     - error
     - a calibration object the a2l carries reads its values by a
       :doc:`table conversion <file_formats/conversions>` that gives several raw values one physical
       value: its physical values turn round or stand still from one point to the next where the
       table interpolates, or two points state the same one where it does not. A calibration tool
       turns a value entered into it back into a raw one, and nothing in the a2l says which of the
       several it writes. A measurement is only read, so any table does. The finding is the
       declaration's, once per object, at the ``conversion`` it states or at the ``typename``
       whose type fixes it, with a note leading there; for a structured parameter it is one per
       member under such a table, and names the records. The rule is DDD's own, the standard
       asking it of a ``RAT_FUNC`` and not of a ``COMPU_TAB``, and
       ``-W table-not-invertible=warning`` relaxes it for a run.
   * - ``point-counts-unrepresentable``
     - error
     - a table stores its point counts in a datatype that cannot hold them: a ``boolean``
       table, or an integer one whose range stops short of a count. Only a counted table is
       checked; a float holds any count.

Warnings
~~~~~~~~

A warning means the project generates, and what it generates is well defined, but something in
it is either a smell or a decision somebody should have taken consciously.

.. list-table::
   :header-rows: 1
   :widths: 24 14 62

   * - Check
     - Default
     - Fires when
   * - ``plugin-skipped``
     - warning
     - a project names a :doc:`plugin <plugins>` that the run did not import, as
       ``--no-plugins`` asks, so its checks did not run and its blocks were not validated: one
       finding for each entry of a ``plugins`` list, at the entry. A read that skipped one
       carries a block naming no loaded plugin into the dictionary as written rather than
       reporting it as ``unknown-extension``.
   * - ``storage-mismatch``
     - warning
     - two components describe the same variable differently in a property that shapes how
       the a2l presents it - a ``format`` string, a ``display_identifier`` - rather than the
       meaning of the value. This is a warning and not an error because the outcome is
       defined: the producer's value is the one that is generated, and the message says so.
       A structured variable is not compared: the a2l describes its members, and the
       presentation a declaration of the variable states is used by none of them.
   * - ``condition-mismatch``
     - warning
     - the declarations of one variable carry different preprocessor conditions, so the
       components do not agree on when the variable exists at all. The producer's condition is
       the one that guards the generated definition. It is also raised for a reference: a curve
       or a map over an axis, or an axis over its input, where the object referred to carries a
       condition the referrer does not. A build without it holds the one and not the other: the
       a2l of that build, written from an image or a map that shows the object compiled out,
       leaves a curve or a map out with its axis (``reference-left-out``), and writes an axis
       whose input it left out with no input quantity.
   * - ``unused-output``
     - warning
     - a variable is declared ``output`` by its producer and ``input`` by no component: a
       curve, a map or an axis naming it is no ``input`` declaration. Either a consumer forgot
       to declare it, or the variable exists for measurement only, in which case ``local``
       says so more honestly. A consumer whose own declaration could not resolve still counts
       as a reader, so the producer is not told that nobody declares it as input.
   * - ``enum-duplicate-value``
     - warning
     - two enumerators of one enum share the same numeric value. Legal c, and occasionally
       intended as an alias, but a calibration tool can no longer display the raw value
       unambiguously.
   * - ``limits-out-of-range``
     - warning
     - the declared physical limits are wider than what the datatype can represent through the
       conversion, so part of the declared range is unreachable. An integer datatype under the
       identity is held to its raw ends exactly, an enum to the span of its enumerators and a
       table to the span of the physical values its points state, since nothing was computed: a
       ``uint32`` whose ``max`` is 4294967296 is one count past it. Any other end allows a
       relative tolerance of 1e-11, taken of the largest term of the
       sum that computed it - the raw end times the factor, or the offset - and of the limit,
       so a limit at the edge of a scaled or a floating point range is not refused for
       rounding, a limit of 0 that a raw end and an offset cancel to among them.
   * - ``init-outside-limits``
     - warning
     - an initial value the storage holds reads, through its conversion, outside the limits
       the object resolves to: its declaration's own or, named in a note, another
       declaration's or those of the scalar type it names, and where nobody states any, the
       span of the enumerators of an enum conversion, a note naming the enum - a value no
       enumerator names within it is no finding. The value is stored, but a calibration tool
       offers none outside the limits, so the object starts where the tool would not set it.
       The reading is weighed exactly where it is a whole number, and otherwise with the
       relative tolerance of ``limits-out-of-range`` taken of the magnitudes that produced it -
       the count times the factor, the offset - and of the limit, so a reading at a limit is
       not reported for rounding, a limit of 0 that a count and an offset cancel to among them.
       A value the storage does not hold is ``init-invalid`` alone. One a
       :doc:`table conversion <file_formats/conversions>` does not cover is told as that, with a note
       leading to the table, whether or not the table states a ``default``: a calibration tool
       has no reading of what the object starts as.
       ``-W init-outside-limits=ignore`` relaxes it for a run.
   * - ``section-alignment``
     - warning
     - an object needs stricter alignment than its section guarantees. A warning rather than
       an error because for a structure the need is an estimate - the strictest of its
       members' datatypes - and the compiler's word on the real layout is final.
   * - ``name-similar``
     - warning
     - two variables differ only in upper and lower case. They are distinct in c, and confusing
       everywhere else.
   * - ``a2l-unrepresentable``
     - warning
     - an object the a2l carries cannot be fully described by the version DDD writes, or the a2l
       carries a string, an identifier or a part of one past what the format holds, or a signed
       bitfield of a parameter, which the a2l leaves out. An array of
       more than three dimensions is the first: the ``MATRIX_DIM`` of ASAP2 1.6.1 cannot carry
       it, and the extra dimensions are written out and only a 1.7 reader understands them; a
       member with too many is named once at its type, however many variables reach it. A
       size past 65,535 is the second: the ``MATRIX_DIM`` of an array, a string measurement's
       among them, the ``NUMBER`` of a string characteristic and the ``MaxAxisPoints`` of an
       axis are a ``uint`` of two bytes, and the record is written with the number whole; the
       finding names the field the record writes. A curve or a map is named at its axis, and a
       member of a structure at its type, once, a string member naming both of its fields,
       since its record is a measurement or a characteristic as the variable holding it is.
       The limits are those of table 5 of ASAP2 1.6.1: a string, which is a description of an
       object, a member, a component or the project (written on ``PROJECT``, ``HEADER`` and
       ``MODULE``), a unit (237 characters at most under an identity conversion, whose
       method describes itself as ``physical value in`` and the unit), or the ``SYMBOL_LINK`` of a
       record before the image names the variable, is at most 255 characters (``MAX_STRING``); a
       record's name is at most 1024 (``MAX_IDENT``); and a part of that name is at most 128
       (``MAX_PARTIAL_IDENT``), an array index counted within it, so an array of structures named
       with the full 128 characters passes it. The file is written whole, a signed bitfield of a
       parameter excepted. A string or the name of a
       member is the finding of the file that states it, once. It fires for what the descriptions
       send to the a2l: it skips what the a2l keeps out and holds what the closure over references
       brings in, so an object kept out of the a2l on its own is skipped unless an exported object
       names it, an axis under an exported curve or a measurement an exported axis names as its
       ``input``, while a member that states ``export: false`` is always skipped, since nothing
       names a member from outside. It reads neither the image nor the map, so an object a run drops
       because its build holds none of it (``condition-left-out``) is reported all the same, and
       stops a ``--strict`` run; ``-W a2l-unrepresentable=ignore`` relaxes it for that run. A
       signed bitfield of a parameter is left out of the file: a ``CHARACTERISTIC`` has
       no ``BIT_OPERATION``, so nothing in the file could say that the field is to be sign
       extended, and the a2l leaves the member out of every run, with an image or without. One
       finding per variable and member declaration, at the variable's definition, naming the
       records the member gives it, five by name and the rest counted: ``'Xs.cells[0].bias',
       'Xs.cells[1].bias', 'Xs.cells[2].bias', 'Xs.cells[3].bias', 'Xs.cells[4].bias' and 2 others
       are signed bitfields of a parameter, and a CHARACTERISTIC cannot sign-extend them, so the
       a2l leaves them out``. The same member of a measurement is carried. The keyword and length
       causes hold every bitfield that can reach the a2l, as they hold a value member.
   * - ``input-mismatch``
     - warning
     - an axis and the measurement its ``input`` names state different units. The a2l writes both
       conversions, and ASAP2 1.6.1 expects them to lead to the same result, so an axis in ``Hz``
       indexed by a measurement in ``rpm`` is a file that contradicts itself, and the operating
       point lands on the wrong cell. Units are compared to the letter, and a side stating none
       defers to the other. A different datatype or scaling on one unit is no finding; where the
       conversions differ besides the units, a note of the warning names both. A project that
       means the two to differ relaxes it with ``-W input-mismatch=ignore``.
   * - ``point-counts-mismatch``
     - warning
     - a curve or a map stores its point counts one way and one of its axes the other. The a2l
       describes each as resolved; the interpolation routine is unlikely to read both. Only a
       curve or a map and an axis that each have a producer in the run are compared, so a
       component checked alone is not told that a producer it was not shown disagrees with it:
       what it reads from another component resolves to the default because nothing in the run
       states another.
   * - ``reference-left-out``
     - warning
     - a curve or a map is left out of the a2l because its axis was (``condition-left-out``),
       while the build holds the curve or the map. One finding per axis names the axis and its
       condition beside what goes with it. A warning where the left-out axis is only
       information, since the a2l lacks what the build has; ``--strict`` stops a build for it
       even where ``condition-mismatch``, which reports the cause in ``ddd check``, is ignored.
   * - ``address-missing``
     - warning
     - an object that reaches the a2l has no entry in the map ``--address-map`` was given, or
       the image ``--image`` was given does not place it, so its ``ECU_ADDRESS`` stays 0; with
       an image, why it does not is a note of the finding. A bitfield the image does not place is
       not written at address 0, whose record would claim the whole word: the a2l leaves it out,
       and the finding names it, in a finding of its own beside the one for the other objects,
       ending ``left out of the a2l`` where that one ends ``reach the a2l at address 0``, its
       reasons notes in the same way. A map is never asked about a bitfield, so a run with one
       raises its one finding as before. A map produced from a linker output
       legitimately lacks the objects that were not linked into this image, and an image lacks
       the objects a condition compiled out of it, which is why the run goes on; a post-link
       build that wants an a2l with no hole in it runs with ``--strict``, which makes this an
       error and writes nothing. An object stating a condition is not reported here where the
       build holds nothing of it: it is left out of the a2l, and ``condition-left-out`` says so.
       What the a2l leaves out with it is not reported here either: a curve or a map over an axis
       so left out, which ``reference-left-out`` names, and a measurement that asked to stay out
       of the file and was in it only as the input of such an axis, which no finding names.
   * - ``elf-mismatch``
     - warning
     - the image ``--image`` was given holds a variable it places otherwise than its description
       states: the size of one element, its encoding (a signed or an unsigned integer, a
       floating point number, a boolean, an enumeration), its shape, or the qualifiers the
       generated c gives its kind - ``const`` on everything but a measurement, ``volatile``
       where the description says so. A type is compared by what it resolves to, so a
       ``UWORD`` defined as ``uint16_t`` agrees with a ``uint16`` and a ``uint32_t`` does not.
       A template that leaves out a qualifier the kind carries, and a definition of another
       type, are what it catches: the generator cannot promise what a project's templates or a
       hand edit write, and the image is the c that was compiled. One finding per variable,
       each difference with what the description states and what the image holds. A
       member is named once for all the elements of an array, and together with the
       others that have the same difference. Where the units of the image describe one
       name at one address with two types, the finding says that, quoting each unit where
       they first differ, and the variable is compared with none of them. A member that
       two of them put at two places, or past the end of the variable the linker kept,
       is not placed, and is ``address-missing``. A structure member is compared on its
       size, encoding and shape, and a bitfield on its width as well, in the words a size is given
       (``as the width of its member 'mode', the description states 4 bits and the image holds 5
       bits``); a ``_Bool`` bitfield of the image agrees with a ``uint8`` one of the description,
       which is how ``ddd tool from-elf`` describes it. Where a bitfield differs in its size or
       width alone, a note names the field and says that the a2l takes its bits from the image and
       its limits from the description. A unit that declares the variable without defining it, as a
       consumer does through a component header, is held to the qualifiers of the kind too,
       and the finding names the unit: a header that leaves out ``volatile`` lets that unit's
       compiler read the variable once, and one that adds ``const`` leaves two declarations
       of an object c leaves undefined; every difference is judged as the definition's is. An
       ``extern`` that gives the variable another type than its definition has is a finding of
       its own, one for each line of the source that does, naming the units compiled with it: the
       linker compares no type, so those units use the variable as what it is not. An integer for an
       enum of its size and sign is no other type, nor is an array declared without its length, nor
       a ``bool`` for an unsigned integer of one byte, or that for it, unless the description states
       a number there. Only declarations the image's debug information states are seen, which gcc
       writes for a variable a unit uses and clang does not, and none written inside a function.
       None is held to anything where it may be of another variable of the name: one of its size
       that no unit describes, as a library or a boot loader has that is linked in without ``-g``,
       or a second global that a unit does.

Information
~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 24 14 62

   * - Check
     - Default
     - Fires when
   * - ``byte-order-defaulted``
     - info
     - the a2l is written with neither ``--byte-order`` nor ``--image``, so ``MSB_LAST`` is a
       default and not a choice. The finding says what the run assumed and how to state the other
       one: ``--byte-order big``, or ``BYTE_ORDER`` of ``ddd_generate`` in cmake. An image states
       its own byte order.
   * - ``bitfield-left-out``
     - info
     - the a2l is written without ``--image``, from ``--address-map`` or from no address source, so
       it carries no bitfield member: only a linked image says where a field's bits are. One
       finding per run, naming the members the a2l would carry with an image, five by name,
       sorted by path, and the rest counted.
   * - ``image-load-relative``
     - info
     - the image ``--image`` was given is position independent (``ET_DYN``): the addresses the a2l
       takes from it are offsets from where it loads, and the a2l states them as they are. Right
       for a project that adds its load base when it reads the file, wrong for one that does not,
       which the note says.
   * - ``condition-left-out``
     - info
     - an object that states a condition is absent from the build: the image ``--image`` was
       given defines no variable of its name and holds no symbol of it, or the map
       ``--address-map`` was given, which has entries, names neither the object nor any member
       of it. The build was made without the feature, so the a2l leaves the object out. One
       finding per condition. A curve or map over an axis left out cannot be described without
       it and goes with it, which ``reference-left-out`` names. Any other reason an image gives, and
       an object stating no condition, are ``address-missing`` instead, so that a hole stays one.
   * - ``empty-component``
     - info
     - a component declares no variable at all. Perfectly legal - a component may have no global
       interface - but worth saying out loud, because the usual cause is a description file that
       was registered before it was written.
   * - ``empty-vocabulary``
     - info
     - a types, units, constants, sections or rasters file declares nothing: its own list is
       empty, and the finding is drawn there. Legal as well, and an information rather than a
       warning because emptying a file is how a project goes from one entry of a vocabulary to
       none - removing the last one in ``ddd gui`` leaves exactly that - so it is said rather
       than held against the project. A units file declaring nothing still opts the project
       into ``unknown-unit``, so every stated unit no other units file declares is reported.
   * - ``incomplete-project``
     - info
     - a declaration is missing from the dictionary and the finding that says why has been
       silenced - a ``type-kind`` relaxed to ``ignore``, for instance. The declaration is left
       out rather than generated wrong, and this is the trace that leaves, so that a dictionary
       short of a variable is never a surprise. It fires once for every declaration the
       dictionary omits this way, not only the one that was dropped: a variable of a poisoned
       type, the consumers of a dropped producer, a curve or an axis whose own reference names
       nothing or names the wrong kind, and a curve or an axis referring to one that went are
       each reported in turn. A declaration dropped as the duplicate of another, its
       ``duplicate-*`` relaxed to ``ignore``, is one as well: an entry of a vocabulary dropped
       for the one kept, and each declaration, type and constant of a component dropped. Only a
       declaration the component kept lacks is said to be missing from the dictionary; one it
       declares too is said to be dropped for that one.
   * - ``missing-id``
     - info
     - a declaration that produces a variable states no ``id``, so a delivery that renames the
       variable is compared as a removal and an unrelated addition. ``ddd id --assign`` writes
       the identities; a project that has adopted them raises the check to ``error``, so that a
       new declaration cannot go out without one.
   * - ``presentation-ignored``
     - info
     - an ``input`` declaration states a ``format`` or a ``display_identifier`` in its ``a2l``
       block, and the component producing the variable leaves that key unstated. The a2l takes
       how it presents a variable from the producer alone, so the reader's answer reaches nothing,
       where one the producer states too is ``storage-mismatch``'s. One finding per key, at
       the key. A structured variable is not told: the a2l describes its members, and the
       presentation a declaration of the variable states is used by none of them.

Checks of the delivery comparison
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The remaining checks of the registry answer a different question - whether one delivery can
replace another - and fire only for ``ddd compare`` and for ``ddd check --baseline``. They obey
exactly the same policy: same identifiers, same ``-W`` and ``--strict``, same exit codes.
:doc:`comparing_deliveries` explains the grading; the identifiers are listed here so that the
registry can be read in one place.

.. list-table::
   :header-rows: 1
   :widths: 24 14 62

   * - Check
     - Default
     - Fires when
   * - ``removed-object``
     - error
     - an object of the baseline is gone and a component read it, or an output of a component
       read alone, whose readers the run was not shown: the readers of a component file read
       alone are the component itself, so the message does not claim that nobody read it, and
       every grade that waits on a reader takes such an output as read.
   * - ``changed-interface``
     - error
     - kind, datatype, unit, scaling, shape, axes, locality or where a table keeps its point counts
       changed, or a plain object became a structured one or the reverse, or the value of a
       constant, or the layout a released structure fixed: a bitfield's width, the type a structured
       variable names, or the members of that structure in order, each with what it holds and its
       dimensions, nested and external ones included, an external one by its header too, save a
       member added at the end of it when the variable is no array, or volatile turned on for an
       object a component reads or an output of a component read alone. Turned on, ``volatile`` is
       the interface of an object a reader was compiled against: a reader built without the
       qualifier reaches it through an lvalue that is not volatile, which C leaves undefined, and
       the finding is not repeated as ``changed-storage``. Scaling compares an enum by its name and
       its ordered enumerators, whose descriptions are documentation and are not compared, and a
       table by every number it states, naming the first point that differs.
   * - ``renamed-read-object``
     - error
     - an object of the baseline that a component read, or an output of a component read alone, is
       offered under a different name. A reader may be a binary compiled against the baseline's
       headers, and it looks for a spelling that is gone. A structured variable's rename is said
       under the path of each leaf the two deliveries share, and each leaf answers for its
       variable's readers; it is said at the variable where they share none. ``-W renamed-object``
       relaxes the warning an unread object's rename is, and does not reach this error.
   * - ``narrowed-condition``
     - error
     - the preprocessor condition of an object a component reads, or of any output of a component
       read alone, was added or replaced, so a reader compiled against the baseline does not link in
       a build where the new condition is false. DDD cannot weigh one condition against another and
       takes a replacement as the builds the object is present in changing. A
       ``-W changed-condition`` relaxation does not reach it. The condition of an input of a
       component read alone is the reader's own where the candidate is read alone too and does not
       produce the object, and is then never this check.
   * - ``reused-name``
     - error
     - a name of the baseline now belongs to a different object: the object that carried it
       was renamed or removed, and a new one took the spelling. Nothing about the delivery
       looks broken, and a dataset or a recording keyed by the name binds to the wrong storage. A
       project that reuses names deliberately can relax it with ``-W reused-name=warning``.
   * - ``uncompared-object``
     - error
     - a variable of a component read alone, or of what it is compared with, is not resolved by the
       files given for that side, as where none of them declares a constant, a type, an axis or a
       measurement it needs, so whether it changed is not known, and what is not known cannot be
       said to replace anything. It is said of two declarations that read the same too, once for
       each variable, with a note on what to give for it to be compared: a project file listing the
       component and the files it shares, which ``ddd check --standalone --baseline`` takes on
       either side. :ref:`comparing-a-component-on-its-own` shows it. Where a fault in the files
       given is all that leaves the variable unresolved, the analysis of that side names the fault,
       and there is no note.
   * - ``removed-constant``
     - error
     - a constant of the baseline is gone, so a reader that uses its macro no longer builds. It
       is an error whether or not an object is dimensioned by it, because a macro is what a
       reader compiled against the baseline's headers names. One that a variable told as
       ``uncompared-object`` needs, and that no file given declares now, may be in a file the run
       was not shown, and is told with that variable instead.
   * - ``renamed-object``
     - warning
     - an object of the baseline is offered under a different name and no component read it;
       its ``id`` is what says so. The interface comparison still runs across the pair, and
       ``--renames`` writes the old and the new spelling out, for migrating datasets and recordings.
   * - ``removed-unused-object``
     - warning
     - an object of the baseline is gone that no component read - a calibration dataset or an
       external tool still might.
   * - ``changed-storage``
     - warning
     - the initial value, the volatility, the memory section or the measurement raster of an
       object changed, or the event or cycle of a raster. A
       calibration object whose ``volatile`` went from ``true`` to ``false`` is the case worth
       reading twice: it keeps its address and a tool can still write to it, but the compiler
       is now entitled to fold the initial value into the code that reads it, so tuning it
       while the software runs stops working. The section says literally which memory the
       object ends up in, and the raster which DAQ event a calibration tool measures it on.
       The initial value compares as the bytes it produces, so respelling one without moving
       a byte is not a change; on a structured variable the three storage properties are the
       variable's own and are reported at it, once, rather than under every member. What the project
       of a component read alone states of an input of it is no change of any of these but the
       volatility: the component's file had none of it to say.
   * - ``narrowed-limits``
     - warning
     - the physical limits of an object got tighter, so calibrated data may no longer fit.
       Widening is silent, because every value the baseline allowed still fits; this is the
       grade of calibration data and of a measurement nobody reads. The ends are compared with
       the relative tolerance of ``limits-out-of-range``, 1e-11 of the larger end or of the
       larger of the two terms the conversion adds up to either end, a stated one included:
       its offset, and the end less that offset. Most limits are derived, and a candidate
       that writes down the ones its
       datatype implies is not narrowing the unrounded ends an older baseline carries, nor
       is one writing the round number an end a sum cancels near stands for, ``0.001`` for
       ``0.0010000000002037268``, nor is an end this version keeps whole narrowing the
       twelve digit decimal nearest it that an older baseline carries. A ``uint32`` whose
       ``max`` goes from 4294967295 to 4294967291 is ``narrowed-limits``. A project that
       relaxed ``narrowed-limits`` for a
       measurement a component reads relaxes ``narrowed-read-limits`` and ``widened-limits``
       instead.
   * - ``widened-limits``
     - warning
     - the physical limits of a measurement a component reads, or of an output measurement of a
       component read alone, got wider, so a reader sized for the range of the baseline may meet a
       value it was not written for. The ends are weighed as ``narrowed-limits`` weighs them.
   * - ``changed-owner``
     - warning
     - another component produces the object now. The one that the project of a component read alone
       has for an input of it is no change.
   * - ``changed-condition``
     - warning
     - the preprocessor condition of an object changed; one added or replaced on an object a
       component reads, or on an output of a component read alone, is ``narrowed-condition``
       instead. On an input of a component read alone, where the candidate is read alone too and
       does not produce the object, one replaced is this check and one added is ``removed-input``.
   * - ``changed-a2l``
     - warning
     - the a2l entry of an object changed; what the project of a component read alone states of the
       entry of an input of it is no change, unless it leaves out of the a2l what the component
       asked for there.
   * - ``project-mismatch``
     - warning
     - the two sides of the comparison describe differently named projects, so the baseline is
       probably not the predecessor of this candidate.
   * - ``missing-plugin``
     - warning
     - a compared dictionary records a plugin that is not among the candidate's, so that
       plugin's comparison rules did not run, save while the candidate's read skipped a plugin
       (``--no-plugins``), which may be that one. Once per plugin and side, reported at the
       file that records it, because a comparison that silently skipped a rule would be a
       confident verdict with a hole in it.
   * - ``added-object``
     - info
     - the candidate declares an object the baseline did not.
   * - ``added-constant``
     - info
     - the candidate declares a constant the baseline did not, which no reader of the baseline
       can be disturbed by.
   * - ``uncompared-point-counts``
     - info
     - neither side stores the number of points of a curve, a map or an axis, and no file given for
       a component read alone says so of it, so whether that changed is not known. Once for a side,
       naming the tables; a project that does store the counts is ``changed-interface`` at each of
       them, with a note saying what the component was taken to store. ``point_counts`` answers it,
       stated by the component that produces the table, or by a project file that lists the
       component, which ``ddd check --standalone --baseline`` takes and asks of the other side as
       well.
   * - ``narrowed-read-limits``
     - info
     - the physical limits of a measurement a component reads, or of an output measurement of a
       component read alone, got tighter: a reader still gets values inside the range it was written
       for.
   * - ``removed-input``
     - info
     - an input of a component read alone is gone, or, where the candidate is read alone too and
       does not produce the object, is put under a condition where it had none: the component stops
       reading it, in every build or in some, which harms nobody. Only for a baseline read alone,
       whose dictionary records no reader but the components it was given.

The producing component wins
----------------------------

Two components can describe the same variable, and one of the two descriptions has to be the
one that is generated. DDD does not average them and does not simply take the first one it
read: the declaration of the **producing** component is the reference. The rule is not
arbitrary. The producer is the component that owns the storage - its declaration is where the
definition is emitted, its initial value is the one the linker puts into the image, its
condition is the one that decides whether the variable exists at all. A consumer only ever
describes what it expects to find, and when expectation and reality differ, reality is what the
hardware will do.

Two things follow. The first is that the diagnostic points at the **deviating consumer**, with
a note referring back to the producer, so that the finding lands on the file that has to
change:

.. code-block:: text

   examples/inconsistent/component_c.ddd.json#component.interface[0].definition: error[definition-mismatch]: 'SharedValue' is declared differently by component 'ComponentC' than by 'ComponentA' (datatype: uint16 != sint16, conversion: identity != linear(factor=0.5, offset=0))
       note: examples/inconsistent/component_a.ddd.json#component.interface[0].definition: reference declaration

The second is that a property which merely shapes how the a2l *presents* the object does not
have to stop the build, precisely because the outcome is defined. Given a producer and a
consumer that ask for different display formats,

.. code-block:: json

   { "scope": "output", "definition": { "name": "ValueA", "kind": "measurement", "datatype": "uint16", "conversion": {}, "a2l": { "format": "%5.0" }, "volatile": false } }

.. code-block:: json

   { "scope": "input", "definition": { "name": "ValueA", "kind": "measurement", "datatype": "uint16", "conversion": {}, "a2l": { "format": "%8.3" }, "volatile": false } }

the check names the value that is going to be used:

.. code-block:: text

   consumer.ddd.json#component.interface[0].definition: warning[storage-mismatch]: 'ValueA': component 'Consumer' specifies a different a2l format than 'Producer' (a2l format: '%8.3' != '%5.0'); the value of 'Producer' is used
       note: producer.ddd.json#component.interface[0].definition: reference declaration

A consumer that merely leaves the ``a2l`` block or one of its keys out is not asking for
anything and is not reported; only two stated values can disagree.

A consumer stating ``init`` is refused as ``consumer-storage``, where the claim is written.
Reading a variable gives a component no say in what the variable starts as, so its ``init`` is
not a losing opinion but a claim over storage it does not own.

Two declarations that state ``volatile`` differently are a ``definition-mismatch`` error. The
qualifier reaches every consumer's own header - ``extern volatile uint16_t ValueA`` - and that
is what tells that component's code not to cache the value and not to expect two reads to
agree. The key is required on every definition of every kind: unlike ``limits``, which DDD
derives when a declaration omits them, there is nothing here to derive. A definition without it
does not load, and is reported as ``schema``, one of the eight checks whose severity no ``-W``
can change.

``export`` is not compared at all. Which signals a calibration engineer needs to see is not the
producer's to decide alone, so any component may ask for an object to reach the a2l and asking
wins over declining - see :ref:`who-asks-for-an-export`.

.. note::
   When *no* component produces a variable - which is reported on its own as
   ``missing-producer`` - the first declaration the tool read stands in as the reference, so
   that the remaining checks still have something to compare the others against. This is why a
   project with a missing producer reports both the missing producer and any disagreement
   between its consumers, instead of hiding the second finding behind the first.

A project that does not check out
---------------------------------

``examples/inconsistent`` is a deliberately broken project of three components, kept in the
repository so that the checks can be seen firing on something small. The project file only
collects them:

.. code-block:: json

   {
     "project": {
       "name": "BrokenProject",
       "description": "Deliberately inconsistent project, used to demonstrate the checks",
       "includes": [
         "component_a.ddd.json",
         "component_b.ddd.json",
         "component_c.ddd.json"
       ]
     }
   }

``ComponentA`` writes ``SharedValue`` as an ``sint16`` in percent with a factor of 0.5, writes
``UnusedSignal``, and keeps a ``local`` variable ``Scratch``. ``ComponentB`` writes
``SharedValue`` as well. ``ComponentC`` reads ``SharedValue`` as an unscaled ``uint16``, reads
a ``MissingValue`` nobody writes, and reads ``ComponentA``'s ``Scratch``. Checking the project
gives:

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

Five findings, and each one is a different kind of mistake.

**multiple-producers.** Two components claim to write ``SharedValue``. In c that is two
definitions of one symbol, which the linker rejects outright or, under a permissive setting,
silently merges; in the project it means that nobody is responsible for the value. The finding
lands on ``ComponentB`` because ``ComponentA`` was seen first, and the note points at the other
writer. The fix is an organisational decision rather than a textual one: exactly one component
owns the value and the other declares it as ``input`` - which is also what makes the data flow
of the project visible in the first place.

**definition-mismatch.** ``ComponentC`` reads the same name as an unscaled ``uint16``. Both
halves of the disagreement matter: the datatype changes how many bytes are read and how the
sign bit is interpreted, and the missing conversion means the consumer would understand a raw
200 as 200 percent where the producer meant 100. The finding points at the consumer and the
note at the producer, because the producer's declaration is the reference. The fix is to copy
the producer's datatype and conversion into the consumer - or, if the consumer is right and the
producer is wrong, to change the producer and let the check point at the next component that
has not followed.

**missing-producer.** ``ComponentC`` reads ``MissingValue`` and no component writes it. The
generated consumer header would declare a symbol that has no definition anywhere, and the
mistake would surface at link time as an undefined reference, several minutes and one full
build later. Either a component declares it as ``output``, or the read is stale and the
declaration goes.

**local-conflict.** ``Scratch`` is ``local`` to ``ComponentA``, which is a promise that no
other component depends on it: DDD keeps it out of every other component's header and out of the
interface of the project, so ``ComponentA`` may rename or delete it freely. ``ComponentC`` reading
it breaks that promise. Referring to it breaks the promise just as surely: a curve of
``ComponentC`` interpolated over an axis ``ComponentA`` declared ``local`` would reach the a2l
bound to that private axis, so a reference to another component's ``local`` variable - as an
``axis``, an ``x_axis``, a ``y_axis`` or the ``input`` of an axis - is the same finding,
reported where the reference is written rather than at a declaration. Either the variable is
genuinely shared, in which case ``ComponentA`` declares it as ``output``, or it is not, in which
case ``ComponentC`` has to do without.

**unused-output.** ``ComponentA`` writes ``UnusedSignal`` and no component declares it as
``input``. Only a warning, because a value may legitimately exist for measurement alone, and
because the consumer may be a component that is not integrated yet. If it is measurement only,
declaring it ``local`` says so and removes the warning; if a consumer was forgotten, this is the
reminder.

With all five addressed - ``ComponentB`` reading ``SharedValue`` instead of writing it,
``ComponentC`` adopting the producer's datatype and conversion, dropping its read of ``Scratch``
and reading ``UnusedSignal`` instead of the ``MissingValue`` nobody produces - the same command
says:

.. code-block:: text

   $ ddd check project.ddd.json
   ok: 3 variables in 3 components are consistent

Exit codes and ci
-----------------

DDD is meant to be a build step, so the verdict is in the exit code and not only in the text:

.. list-table::
   :header-rows: 1
   :widths: 10 90

   * - Code
     - Meaning
   * - ``0``
     - The run succeeded. There may still have been warnings or information findings - they are
       printed and counted, but they do not fail the run. ``--strict`` is how a project changes
       that.
   * - ``1``
     - At least one finding was reported with the severity ``error``, whatever its default
       severity was. ``ddd generate`` additionally wrote nothing, unless ``--force`` was given and
       the files were read and validated, an error of that leaving nothing to write.
   * - ``2``
     - The command was used wrongly: an unknown severity, or an unknown check that names
       no plugin, in ``-W``, an attempt to change one of the fixed checks, a missing or
       unrecognized argument, an output directory that cannot be written to. The command
       line itself could not be used - nothing was checked, and nothing but the error is
       printed; or a plugin, a file or an output could not be used after the analysis
       ran, or an override naming a plugin check no loaded plugin registers or one its
       plugin registers as fixed, in which
       case the findings gathered before the failure are still printed. This case stays
       distinguishable from "checked, and found wanting" by its exit code alone, not by
       what it printed.

A ci job therefore needs no output parsing at all to decide whether it passes:

.. code-block:: bash

   ddd check project.ddd.json --strict || exit 1

``--format json`` is for the other half of the job - annotating a merge request, feeding a
dashboard, turning findings into editor markers. It replaces the human readable rendering
rather than accompanying it: the findings become one document on **stdout** and stderr stays
empty, so a job can consume the whole of stdout without having to recognise where the
document begins:

.. code-block:: text

   $ ddd check project.ddd.json --format json
   {
     "diagnostics": [
       {
         "check": "multiple-producers",
         "severity": "error",
         "message": "'SharedValue' is written by component 'ComponentB' and by component 'ComponentA'; exactly one writer is allowed",
         "location": {
           "path": "C:/work/project/component_b.ddd.json",
           "pointer": "component.interface[0]",
           "line": null,
           "column": null
         },
         "notes": [
           {
             "message": "also written here",
             "location": {
               "path": "C:/work/project/component_a.ddd.json",
               "pointer": "component.interface[0]",
               "line": null,
               "column": null
             }
           }
         ]
       },
       ...
     ],
     "summary": {
       "error": 4,
       "warning": 1,
       "info": 0
     }
   }

Every finding carries the information the text form carries, in fields that are stable:
``check`` is the identifier, ``severity`` is the severity the finding was *reported with* once
the policy had been applied, and ``location`` is an absolute, forward-slashed path together
with the json pointer and, where the finding has one, a line and a column. Each of a finding's
``notes`` holds a ``message`` and a ``location``, and no identifier or severity of its own. No
field is left out for want of a value: a ``pointer``, a ``line`` or a ``column`` that is not
known is ``null``, and so is the whole ``location`` where there is no place to give, as for a
note that only explains, or for a finding about the project as a whole, which the text form
prints at ``<project>``. The ``summary`` object closes the document with the counts a dashboard
usually wants; a check set to ``ignore`` contributes to none of them. The exit code is unaffected
by ``--format json``, so a job can consume the document and still let the code decide the
verdict.

Finally, the registry itself is machine readable, which is how a build script can confirm that
the identifiers it pins still exist after a DDD upgrade, instead of discovering it through a
usage error:

.. code-block:: text

   $ ddd checks --format json
   [
     {
       "check": "file-not-found",
       "default_severity": "error",
       "description": "a referenced file does not exist",
       "overridable": false,
       "needs_every_component": false,
       "comparison": false
     },
     ...
   ]

``overridable`` is the machine readable form of the ``(fixed)`` marker: ``false`` for the eight
checks whose severity cannot be changed - the six of load time and the two plugin checks -
``true`` for every other check. ``needs_every_component`` is the machine readable form of the
``(project)`` marker: ``true`` for the checks needing every component of a project, ``false``
for the rest. ``comparison`` is the machine readable form of the ``(comparison)`` marker:
``true`` for the checks of a delivery comparison (:doc:`comparing_deliveries`), ``false`` for
every other check.
