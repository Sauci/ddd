File formats
============

Every description file DDD reads is json and has to be named ``*.ddd.json``, in upper or lower
case, for the reason the first answer of :doc:`the FAQ </faq>` gives. One with any other name
is reported under the ``file-extension`` check:

.. code-block:: text

   $ ddd check plain.json
   plain.json: error[file-extension]: 'plain.json' is a DDD description file and has to be named '*.ddd.json'
   1 error

It is an error rather than a hard failure, so a project migrating an existing set of files can
relax it for as long as the rename is under way, and lower it back afterwards:

.. code-block:: text

   $ ddd check plain.json -W file-extension=warning
   plain.json: warning[file-extension]: 'plain.json' is a DDD description file and has to be named '*.ddd.json'
   plain.json#component: info[empty-component]: component 'Plain' declares no variable
   1 warning, 1 info

The second run says more than the first, and the reason is worth knowing early: reading the
files and analysing them are two phases, and the analysis does not start while the reading
phase has reported an error. There is no point resolving references between components that
could not all be read, and a hundred consequential findings would bury the one that has to be
fixed first. So a run that fails to read something reports exactly what stopped it, and the
rest of the checks appear once it is out of the way.

What kind of file this is
-------------------------

DDD does not ask the file name what a file contains; the **top level key** decides. There are
seven kinds: a file whose top level key is ``project`` is a
:doc:`project description <project>`, one whose top level key is ``component`` is a
:doc:`component description <component>`, ``types`` is a
:doc:`structured datatype description <types>`, ``units`` is the project's
:doc:`unit vocabulary <units>`, ``sections`` declares its
:doc:`memory sections <sections>`, ``constants`` its
:doc:`constant vocabulary <constants>`, and ``rasters`` its
:doc:`measurement rasters <rasters>`. They are named here in the order the tool itself lists
them, which is the order the ``file-kind`` message below prints. A file has to carry exactly
one of the seven. The one other key that may stand at that level is ``$schema``, by which an
editor finds the schema of the file: DDD takes it there and ignores it (see
:ref:`editor-schema`).

Detecting the kind from the content rather than from the path is what lets ``includes`` name
components and sub-projects in the same list, and what lets ``ddd check`` be pointed at either
a whole project or a single component file without being told which of the two it is getting.
The price is that a file with two top level keys is ambiguous, so it is refused rather than
guessed at, and a file with none of them is refused with the keys it does have printed next to
the message, because the usual cause is a file that was never meant for DDD at all:

.. code-block:: text

   $ ddd check both.ddd.json
   both.ddd.json: error[file-kind]: file has 'project' and 'component' at the top level; it must have exactly one
   1 error

   $ ddd check neither.ddd.json
   neither.ddd.json: error[file-kind]: missing top level key, one of 'project', 'component', 'types', 'units', 'sections', 'constants', 'rasters' (found: components, version)
   1 error

.. _unknown-keys:

Unknown keys are rejected
-------------------------

Every object in every description file is closed: a key DDD does not know is an error, not
something quietly ignored. The reason is that the alternative fails silently and in the worst
possible way. A misspelled ``definiton`` leaves a declaration without the definition it was
meant to carry. A ``dimension`` instead of ``dimensions`` does not produce a smaller array, it
produces a scalar, and neither the generated code nor the a2l would ever hint at why. A
misspelled ``limits`` puts the full range of the datatype into the a2l and lets a calibration
engineer enter a value the software cannot handle. Each comes from a file that looked perfectly
correct in review. Closing the objects turns every one of those into a finding that names the
offending key and points at it:

.. code-block:: text

   $ ddd check typo.ddd.json
   typo.ddd.json#component.interface[0].definition: error[schema]: Field required
   typo.ddd.json#component.interface[0].definiton: error[schema]: Extra inputs are not permitted (got: {"name": "ValueA", "datatype": "uint8"})
   2 errors

The location after the ``#`` is a path into the json document rather than a line number,
because a line number in a file that is often generated or reformatted means very little,
whereas ``component.interface[0].definiton`` is exactly where the key sits whatever the
formatting. Both halves of the mistake are reported: the key that should not be there, and the
key that is now missing because of it. A key no such path can spell - one holding a ``.`` or a
bracket, which a path reads as two keys or as an index, or no character at all - is named in the
message instead, and the finding points at the object holding it.

Those two halves are also why a key like ``volatile`` is required and has no default. A
misspelled ``volatille`` is caught twice over - the key that was written is not one DDD knows,
and the key that had to be there is missing - but only the second half catches the definition
where it was never typed at all. A default would have answered that one silently, and for this
key the silent answer decides whether the compiler may keep a variable in a register and
whether it may fold a calibration constant into the code that reads it.

.. note::
   ``schema`` is one of the eight checks whose severity cannot be changed, along with
   ``file-not-found``, ``json-syntax``, ``file-kind``, ``include-cycle``, ``include-depth``,
   ``plugin-not-found``
   and ``plugin-invalid``. A file that
   cannot be interpreted has nothing further to say, and a component whose description failed
   to validate is not added to the project at all - so the remaining checks are never handed a
   half-read file to draw conclusions from. The full list is on the
   :doc:`consistency checks </consistency_checks>` page.

.. _strict-json:

The json is read strictly
-------------------------

``NaN``, ``Infinity`` and ``-Infinity``, which python's json reader would otherwise accept, are
refused where they are written: none of them is json, and none of them survives the trip to an
output, since there is no c literal and no a2l number for either. NaN is worse than merely
unrepresentable, because every comparison against it is false, so a NaN limit would pass every
range check in silence instead of failing one. The rule holds for every number DDD reads - a
limit, an initial value, a conversion factor or offset, a number in a plugin's ``extensions``
block - and the finding points at the number:

.. code-block:: text

   $ ddd check infinity.ddd.json  # a file whose json holds Infinity as a limit
   infinity.ddd.json#component.interface[0].definition.limits.max: error[json-syntax]: 'Infinity' is not valid json; DDD has no representation for it
   1 error

A literal such as ``1e400``, whose exponent puts it past every double, is json, and python's
reader takes it for infinity: it is refused where it is written all the same, as ``schema``. A
number no double has the bits for, such as ``1e-400``, is refused where it is written, naming it,
for a related reason: python would read it as zero before the rule that a non-zero initial value
which its storage rounds to zero is ``init-invalid`` could see it.

No model of DDD reads an ``extensions`` block, so the loader looks at every number in one itself,
before the plugin's model does, which would take infinity as a ``float`` and leave the dictionary
to write it as ``null``. A whole number in a block is held to 64 bits as well, as every integer a
description states is.

Whole numbers are kept whole: a number is read as an ``int`` first and only then as a float,
because the range of a 64 bit datatype does not survive a float, and a limit rendered as
18446744073709551616 - one more than ``uint64`` can hold - is a value the calibration tool would
refuse. A whole number of more digits than python converts, 4300 by default, is ``schema`` where
it is written, since no datatype holds it, and nothing else of its file is read.

An object that spells one key twice is refused at that key, since json would keep the last
spelling in silence where a reader sees the first. A string holding one half of a surrogate pair
without the other, an escape such as ``\ud83d`` alone, is refused where it is written as well, and
a key holding one is named at the object holding it: python's reader keeps the half, and no utf-8
text holds it, so no file, report or answer DDD writes could carry it.

Where the text after one of these refusals is itself not json, or nests too deeply to read, there
is no place to point at, and the refusal is said of the file; for a number refused as ``schema``
it is the text that is refused then, where it stops being json, or for its nesting. A key spelled
twice and half a surrogate pair are seen where the object holding them ends: where the text stops
being json before that, it is refused for that instead.

A UTF-8 byte order mark in front of the file is accepted, on the other hand, since it is what
several Windows editors put there and the file is otherwise perfectly good json. A second mark
after it is no json, and is refused at the start of the file. What Windows PowerShell 5.1's ``>``
puts there is another mark, UTF-16's, and the file is no utf-8 at all: it is refused, naming the
file, and a command that writes a file, such as ``ddd dump``, writes it with ``-o`` instead.

.. _published-schemas:

The schema is published
-----------------------

The pages that follow are the prose form of a contract the tool publishes in machine readable
form as well. ``ddd schema`` prints the json schema of each file format, so an editor can
offer completion and validation while a description is being written, and a ci job can
validate the files without running DDD at all:

.. code-block:: bash

   ddd schema project      # the project description
   ddd schema component    # the component description, and every kind of data object in it
   ddd schema types        # the structured datatype description
   ddd schema units        # the unit vocabulary
   ddd schema sections     # the memory section description
   ddd schema rasters      # the measurement raster description
   ddd schema constants    # the constant vocabulary
   ddd schema dictionary   # the resolved data dictionary, the contract the backends consume
   ddd schema all -o DIR   # every schema at once, one file each, into a directory

``-o FILE`` writes to a file instead of to stdout, which is the form a build script uses:

.. code-block:: text

   $ ddd schema project -o project.schema.json
   wrote project.schema.json

A schema written out with ``-o`` keeps the line endings exactly as generated, so one checked in
from Windows does not differ from the same schema checked in from linux.

The first seven describe the files you write; ``dictionary`` describes what DDD makes of them and
is documented with the :doc:`data dictionary </data_dictionary>`. The closed objects described
above appear in all of them as ``"additionalProperties": false``, so a validating editor rejects
a misspelled key at the moment it is typed rather than at the next build; an ``extensions`` block
is the exception, open until ``--plugin`` closes it over the model of the plugin that owns it.

What the schema carries
~~~~~~~~~~~~~~~~~~~~~~~

A schema that only states which files are valid would do half the job. These carry the
documentation as well, because the moment somebody wants it is the moment they are typing the
key, not the moment they go looking for this page:

* every key has a ``description``, so nothing hovers blank;
* every value of a closed set has one of its own. Hovering ``uint16`` says how much storage it
  costs and which values fit in it, and hovering ``"kind": "curve"`` says what a curve is as
  against a value block. The per-value text is published twice - spelled out in the
  ``description`` of the key, which every editor shows, and repeated in ``enumDescriptions``,
  the parallel array VS Code reads to document each entry of the completion dropdown;
* the dialect is stated. Each file opens with
  ``"$schema": "https://json-schema.org/draft/2020-12/schema"``, so no validator has to guess
  which version of json schema it is reading.

The schema and the loader are not the same check, and each is stricter than the other
somewhere. ``ddd check`` is what decides whether a file is right; the schema is there to help
a file get written, and does not promise the loader's verdict either way.

* Some rules cannot be expressed as a constraint, and are written into the description of the
  key they hang off instead: that a ``bits`` member needs a width and refuses ``dimensions``,
  that a bitfield has to fit the datatype carrying it, that ``min`` cannot exceed ``max``.
* Some a constraint could state and the schema does not: that exactly one of ``datatype`` and
  ``typename`` is stated, that a ``factor`` is not zero. An editor therefore accepts a few
  files DDD will still reject, and ``ddd check`` says why.
* The keys of an ``extensions`` block are held to the spelling of a plugin name by the schema
  as by the loader, as ``propertyNames``: a block called ``Bad-Name`` is underlined as it is
  typed.
* The other way round, the loader reads what the schema refuses, for the keys below. The
  schema is the stricter there, so an editor underlines a file that checks clean: a boolean
  ``volatile`` or ``a2l`` ``export`` written as ``0``, ``1``, ``"no"`` or ``"true"``; a number
  written as a string or as ``true``, in ``factor``, ``offset``, ``limits`` ``min`` and
  ``max``, or in ``bits``, where ``true`` is a field of one bit. This is known and deferred, as
  it has been: the loader keeps reading them, and a file that spells them so is better
  rewritten with the type the schema names.

.. toctree::
   :maxdepth: 2

   project
   component
   variable_definition
   conversions
   types
   units
   sections
   rasters
   constants
