Memory sections
===============

Each data object of an embedded project lives in a memory with a character of its own - RAM,
flash, calibratable ROM behind an emulation overlay, NVM - and the linker places it there by
section. A ``sections`` file declares the sections a project uses, and a definition names
one of them; DDD checks the placement and carries it into the generated c.

.. code-block:: json

   {
     "$schema": "../../schemas/ddd_sections.schema.json",
     "sections": [
       { "section": ".fast_ram", "access": "read-write", "alignment": 4 },
       { "section": ".calib", "access": "read-only", "alignment": 4,
         "description": "calibration flash, tool writable through the emulation overlay" }
     ]
   }

``section`` is the name as the linker script spells it - a linker name rather than a c
identifier, so ``.calib`` is a normal spelling. ``access`` is ``read-write`` or
``read-only`` *from the running software's point of view*; whether a calibration tool can
write a read-only section - an emulation overlay, a calibratable flash - is the target's
business and deliberately not modelled, because the object's ``volatile`` already states
what the software has to assume. ``alignment`` is what the section guarantees, in bytes, a
power of two. The file is listed in the ``includes`` of a project like any other
description, and ``ddd schema sections`` prints its published contract. A file that declares
no section loads, reported as ``empty-vocabulary``.
``examples/vocabulary`` is a ready to run project placing measurements and a parameter
into exactly these two sections, next to the :doc:`unit vocabulary <units>` and the
:doc:`constants <constants>` of the same project; it checks clean:

.. code-block:: text

   $ ddd check examples/vocabulary/project.ddd.json
   ok: 4 variables in 1 component are consistent

A definition then states its ``section`` - a storage key like ``init``: the producer states
it, a consumer stating one is refused as ``consumer-storage``, and a structured variable is
placed whole, its members having no placement of their own. An object without a ``section``
goes wherever the toolchain's defaults put it, which is what makes placement adoptable
gradually.

.. code-block:: json

   {
     "scope": "output",
     "definition": {
       "name": "Speed",
       "kind": "measurement",
       "datatype": "uint16",
       "conversion": {},
       "volatile": true,
       "section": ".fast_ram"
     }
   }

Unlike a unit, a section is a reference rather than a spelling: naming one that no file
declares is refused whether or not any sections file exists, because a section without
declared properties is a name the checks below can say nothing about:

.. code-block:: text

   $ ddd check p.ddd.json  # a project placing an object in the undeclared '.calibb'
   a.ddd.json#component.interface[2].definition.section: error[unknown-section]: 'Bad' is placed in '.calibb', which is not a section any file of this project declares - did you mean '.calib'?
   a.ddd.json#component.interface[0].definition.name: info[missing-id]: 'Speed' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   a.ddd.json#component.interface[1].definition.name: info[missing-id]: 'Gain' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   a.ddd.json#component.interface[2].definition.name: info[missing-id]: 'Bad' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   1 error, 3 infos

Two checks tie placement to what the description already says. A measurement is written by
the software, so placing one in a read-only section is an error; a calibration object may
live in either - ``const`` data in RAM is a mirrored calibration:

.. code-block:: text

   $ ddd check p.ddd.json  # the same project with 'Bad' a measurement in the read-only '.calib'
   a.ddd.json#component.interface[2].definition.section: error[section-access]: 'Bad' is a measurement, which the software writes, but '.calib' is read-only
   a.ddd.json#component.interface[0].definition.name: info[missing-id]: 'Speed' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   a.ddd.json#component.interface[1].definition.name: info[missing-id]: 'Gain' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   a.ddd.json#component.interface[2].definition.name: info[missing-id]: 'Bad' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   1 error, 3 infos

But not in a read-write section that holds a measurement as well: the example templates define
calibration data ``const`` and a measurement without it, and gcc and clang refuse the two in one
section as a section type conflict, in the generated file. So that is ``section-access`` too,
at the calibration object's ``section``, with a note at the measurement's; a project whose
templates spell the qualifier otherwise relaxes the check:

.. code-block:: text

   $ ddd check p.ddd.json  # the same project with 'Gain' in '.fast_ram', beside 'Speed'
   a.ddd.json#component.interface[1].definition.section: error[section-access]: 'Gain' is calibration data, which the example templates define 'const', but '.fast_ram' also holds the measurement 'Speed', which they do not; gcc and clang refuse a const and a writable object in one section
       note: a.ddd.json#component.interface[0].definition.section: the measurement is placed here
   a.ddd.json#component.interface[0].definition.name: info[missing-id]: 'Speed' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   a.ddd.json#component.interface[1].definition.name: info[missing-id]: 'Gain' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   a.ddd.json#component.interface[2].definition.name: info[missing-id]: 'Bad' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   1 error, 3 infos

And an object whose datatype needs stricter alignment than its section guarantees is
reported - as a warning, because for a structure the need is estimated as the strictest of
its members' datatypes and the compiler's word on the real layout is final:

.. code-block:: text

   $ ddd check p.ddd.json  # the same project with 'Gain' needing four byte alignment
   a.ddd.json#component.interface[1].definition.section: warning[section-alignment]: 'Gain' needs an alignment of 4, but '.calib' guarantees 2
   a.ddd.json#component.interface[0].definition.name: info[missing-id]: 'Speed' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   a.ddd.json#component.interface[1].definition.name: info[missing-id]: 'Gain' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   a.ddd.json#component.interface[2].definition.name: info[missing-id]: 'Bad' has no 'id', so a later delivery that renames it reports a removal and an unrelated addition; 'ddd id --assign' writes one
   1 warning, 3 infos

The generated c carries the placement in whatever spelling the toolchain wants, which is the
templates' business like the rest of the house style; the shipped example templates spell
the GCC attribute, with the attribute between the declarator and the initialiser:

.. code-block:: c

   DDD_RETAIN volatile uint16_t Speed __attribute__((section(".fast_ram")));
   DDD_RETAIN const uint32_t Gain __attribute__((section(".calib"))) = 3U;

Templates also receive the placed objects grouped per section under ``model.sections``,
ordered strictest alignment first with names breaking ties, so that a project wanting
padding-minimal layout can emit each section's data in that order. DDD does not describe the
layout in the a2l: it writes no ``MEMORY_SEGMENT``, and a segment's address and size exist
only after linking, so the vocabulary does not restate them - the linker script owns them,
and a copy would drift. A project that wants its segments in the a2l states them in its
:ref:`module fragment <a2l-module-fragment>`, inside a ``MOD_PAR``, and DDD pastes the
fragment unchanged. DDD writes a ``MOD_PAR`` of its own beside a :doc:`named constant
<constants>`, and a fragment holding one there is refused, so a project declaring a named
constant cannot carry a ``MEMORY_SEGMENT`` through the fragment.
