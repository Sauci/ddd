The toolbox
===========

Some work is done once rather than in every build: bringing what a project already has into
DDD, or taking DDD's descriptions somewhere else. That is what the toolbox is for. Its tools
are commands under ``ddd tool``, and ``ddd tool from-elf`` is the first.

From an ELF image
-----------------

A project that adopts DDD rarely starts from nothing: its variables already exist, in C,
compiled into an image, and :doc:`adopting` gives the order in which they move onto DDD and
what DDD cannot state of them. ``ddd tool from-elf`` reads a linked ELF image and its DWARF debug
information, and prints the DDD declaration of every C variable it is asked for - as far as
the image states it, and checked by DDD itself before it is printed, the way
``ddd check --standalone`` checks a component. It needs an image built with debug information
(``-g``) and with its contents, the linked image itself: a debug-only companion, the file
``objcopy --only-keep-debug`` splits off, has the DWARF and none of the contents of the image's
sections, so no initial value can be read from it, and the tool refuses it. An image whose code
alone has no contents in the file, a ``NOLOAD`` region, keeps its data and is read. A separate debug file is not read
in place of an image. pyelftools, which reads the image, is installed with DDD.

A variable is named as it is in C, or matched with a glob such as ``'Cal_*'``, and a
``static`` that several compilation units define is taken from one of them by naming its unit
first, ``cal.c:Gain``. What the tool prints is the ``interface`` of a component, to paste
into one once its author has stated what an image does not say, the conversions above all; ``examples/firmware/firmware.elf`` is an image of the tests' fixture, built for a
Cortex-M4:

.. code-block:: text

   $ ddd tool from-elf examples/firmware/firmware.elf Cal_Gain Enum_State
   [
     {
       "scope": "output",
       "definition": {
         "name": "Cal_Gain",
         "kind": "parameter",
         "datatype": "uint16",
         "init": 300,
         "volatile": false
       }
     },
     {
       "scope": "output",
       "definition": {
         "name": "Enum_State",
         "kind": "measurement",
         "datatype": "uint8",
         "conversion": {
           "kind": "enum",
           "name": "State_t",
           "enumerators": {
             "STATE_OFF": 0,
             "STATE_ON": 1,
             "STATE_FAULT": 200
           }
         },
         "init": 1,
         "volatile": false
       }
     }
   ]
   examples/firmware/firmware.elf: info[elf-not-inferred]: an image states no unit, description, limits, scaling or id, so the output states none: it states no conversion for what is not an enum either, since raw equalling physical is a claim about the data that an image does not make, and 'ddd check' asks its author to state it ('--identity-conversions' writes the identity, where you state it); the limits are the ones DDD derives, and 'ddd id --assign' writes the ids
   1 info
   $ echo $?
   0

``Enum_State`` is a ``uint8`` because this target makes an enum as small as its values: the
datatype is the one the image states, never the one its C spelling suggests elsewhere.
``--scope input`` prints the same entries as a consumer states them, without the initial value
and the section; ``-o FILE`` writes them into a file instead of standard output.

``--format`` changes the form of the findings, text or json, and not the declarations, which are
json either way. The findings go to standard error in both, so that standard output carries the
declarations alone, as ``ddd dump``'s carries the dictionary. In json the findings are a
single ``diagnostics`` document on standard error, which given ``-o`` names the file written.

``Cal_Gain`` states no ``conversion``, and that is deliberate. Whether a raw value is the
physical one is a claim about the data, not something a variable's type says, and DDD asks its
author to state it (:doc:`faq`): pasted as it is, the entry is a ``schema`` error until it
does. ``--identity-conversions`` writes the identity where you state it for every entry and
member that is not an enum, so that it is one choice made for the whole run rather than a default
the tool falls into:

.. code-block:: text

   $ ddd tool from-elf examples/firmware/firmware.elf Cal_Gain --identity-conversions
   [
     {
       "scope": "output",
       "definition": {
         "name": "Cal_Gain",
         "kind": "parameter",
         "datatype": "uint16",
         "conversion": {
           "kind": "identity"
         },
         "init": 300,
         "volatile": false
       }
     }
   ]
   examples/firmware/firmware.elf: info[elf-not-inferred]: an image states no unit, description, limits, scaling or id, so the output states none: every conversion but an enum's is the identity, which '--identity-conversions' writes on your word, since nothing in an image says that raw equals physical; the limits are the ones DDD derives, and 'ddd id --assign' writes the ids
   1 info
   $ echo $?
   0

What an image states, and what it does not
------------------------------------------

.. list-table::
   :header-rows: 1
   :widths: 28 72

   * - key
     - where it comes from
   * - ``kind``
     - the variable's ``const``: a ``measurement`` without it; with it a ``parameter``, or a
       ``value_block`` for an array. Nothing in an image tells a curve, a map or an axis from
       any other array, so none is inferred.
   * - ``datatype``
     - the encoding and size DWARF states: ``long``, plain ``char`` and an enum follow the
       target that built the image.
   * - ``conversion``
     - an ``enum`` conversion carrying the enumerators in declaration order, named after the
       typedef closest to the enum, else its tag; for anything else none, since an image does
       not say that raw is physical, and ``--identity-conversions`` writes the identity where
       you do. An enumerator
       the image writes as a fixed-width constant is the unsigned value it holds, whatever the
       sign of its enum and whether its form is narrower or wider than the enum. An
       enumerator of a signed enum is negative only where its fixed-width constant is as
       wide as the enum and its top bit is set: 200 and 40000 in a signed 32 bit enum stay
       positive.
   * - ``dimensions``
     - the array's extents, in C order.
   * - ``init``
     - the image's own bytes, in its byte order; an array of one value as that value, a
       ``float32`` in the fewest digits that read it back, except FLT_MAX and its negative, written
       as the double each is, since their shortest spelling lies past the range DDD holds a
       ``float32`` to. None for a variable in a section
       without contents, whose bytes the image does not hold: ``.bss`` starts at zero, a
       ``.noinit`` section is not initialised at all, and ``section`` says which.
   * - ``section``
     - stated only where the variable's section is not one of the toolchain's defaults. It is
       the image's output section, which is the name the source used when the linker script
       kept it, and the project has to declare it in a sections file. It is the section the
       variable's symbol names, which is what tells two sections a linker script overlays at
       one address apart.
   * - ``volatile``
     - the qualifier.
   * - ``typename`` and ``types``
     - a structure, its members, bitfields and nested structures, one ``types`` entry per
       structure.
   * - ``unit``, ``description``, ``limits``, ``id``, ``raster``, the ``a2l`` block
     - nothing in an image states them. They are left out, and the run says so once:
       ``elf-not-inferred``.

Structures
----------

A variable of a structure names it as its ``typename``, and ``--component NAME`` prints a whole
component file, with a ``types`` entry for every structure the variables reach:

.. code-block:: text

   $ ddd tool from-elf examples/firmware/firmware.elf Struct_Inlet --component Inlet
   {
     "component": {
       "name": "Inlet",
       "types": [
   ...
       "interface": [
         {
           "scope": "output",
           "definition": {
             "name": "Struct_Inlet",
             "kind": "measurement",
             "typename": "Inlet_t",
             "volatile": false
           }
         }
       ]
     }
   }
   main.c:57: warning[elf-name-synthesized]: an anonymous structure is named 'Inlet_t_pair_t', after the first thing that reaches it; rename it if the source has a better name
   examples/firmware/firmware.elf: info[elf-not-inferred]: an image states no unit, description, limits, scaling or id, so the output states none: it states no conversion for what is not an enum either, since raw equalling physical is a claim about the data that an image does not make, and 'ddd check' asks its author to state it ('--identity-conversions' writes the identity, where you state it); the limits are the ones DDD derives, and 'ddd id --assign' writes the ids
   main.c:63: info[elf-boolean-bitfield]: 'Inlet_t.ready' is a _Bool bitfield, described as a uint8 one of the same width: DDD refuses a boolean bitfield
   1 warning, 2 infos

The list output has nowhere to put a ``types`` entry, and says so (``elf-types-omitted``). A
structure's entry belongs once in a project: where two components need it, move it into a
shared types file rather than pasting it into both.

A structure is named by the typedef closest to it, else by its tag, and an anonymous one after
the first thing that reaches it (``elf-name-synthesized``). Two structures of one name that
differ - one per compilation unit, each unit's own - are ``elf-type-conflict``, and no
variable reaching either is printed. They differ when their members do, and also when they lay
the same members out at other offsets or to another size: a name that one unit packs and
another lays out as the target does is a conflict. A ``_Bool`` bitfield is described as a
``uint8`` one (``elf-boolean-bitfield``), since DDD refuses a boolean bitfield, and the
description still agrees with the image it came from: ``ddd generate a2l --image`` reads a ``_Bool``
bitfield of the image and a ``uint8`` one of the description as the same (``elf-mismatch``). ``const``
or ``volatile`` on a member is dropped (``elf-qualifier-dropped``): DDD qualifies whole
objects. A structured object states no initial value, as DDD requires; values the image holds
for one are dropped and said to be (``elf-init-dropped``).

The layout of a structure
~~~~~~~~~~~~~~~~~~~~~~~~~

DDD states member order, datatypes and widths, never offsets, and the compiler lays out the
structure it generates. Nothing in the a2l depends on that, but the structure DDD generates can
lay out differently from the source's where the source asked for a layout its members do not
imply: packing (``#pragma pack``, ``packed``), an alignment, an unnamed bitfield or a zero
width one. DWARF records only some of those requests directly (DWARF 5's alignment attribute
records one, and ``elf-alignment`` reads it), and states what they did: where each member is,
and how large the structure is.

The tool lays each structure out as DDD's generated C would, every member at the next offset
its alignment allows, a scalar's alignment held to what the image's target allows inside a
structure (the header's ``e_machine`` and ``e_flags`` name it: a ``double`` is aligned to 4 on
i386 and to 8 on the other machines the tool holds), and warns ``elf-layout`` where the image
differs: the first member at another offset than the generated structure puts it at, or, where
every member sits as generated, a size of its own. Packing, ``pack(2)``, a packed member, and
an unnamed or zero width bitfield anywhere in the structure are all found this way, and so is
an alignment the source states, which ``elf-alignment`` names as well. Bits skipped where the
next bitfield would have fit are ``elf-bitfield-gap`` instead, and the structure is not warned
a second time. A layout a build flag gives every structure (``-fpack-struct``,
``-malign-double``) is warned too, although the generated C, built the same way, repeats it.
A structure the target lays out by its own alignment is never warned.

The machines the tool holds are x86-64, i386, 32-bit PowerPC, S/390, ARM under an EABI,
AArch64 and RISC-V other than RV32E. An image of another machine or ABI - ARM built for the
older ABIs (``-mabi=apcs-gnu``, ``atpcs``), RV32E - is not checked, and the run says so once
(``elf-layout-unchecked``).

A layout that a wire format or a non-volatile memory image depends on changes when the generated
C replaces the source: read the offsets a warning names before relying on one.

What the tool cannot describe
-----------------------------

A variable that cannot be described is not printed, and a run with one exits ``1`` and writes
nothing, unless ``--force`` asks for what could be described:

.. code-block:: text

   $ ddd tool from-elf examples/firmware/firmware.elf Type_Pointer Tls_Counter Cal_Gain
   main.c:106: error[elf-no-storage]: 'Tls_Counter' has no address in the image: it is thread-local, with an address of its own in every thread
   main.c:38: error[elf-type-unsupported]: 'Type_Pointer' is a pointer, which DDD cannot state
   examples/firmware/firmware.elf: info[elf-not-inferred]: an image states no unit, description, limits, scaling or id, so the output states none: it states no conversion for what is not an enum either, since raw equalling physical is a claim about the data that an image does not make, and 'ddd check' asks its author to state it ('--identity-conversions' writes the identity, where you state it); the limits are the ones DDD derives, and 'ddd id --assign' writes the ids
   2 errors, 1 info
   $ echo $?
   1

The reader is for the C that gcc and clang write, and C++ is not described by it. Where a C++
shape would be described wrongly the tool refuses it, each in a sentence of its own, and describes
nothing it does not state: a structure with a base class, whose members the base holds as well,
is ``elf-type-unsupported``, as is a structure with a static member where DWARF writes the
static as a member, which DWARF 4 does, with no place in the object (at DWARF 5 gcc writes it
apart, and the structure is described by its storage); and a variable of a namespace or a class, which gcc writes at
the top of its unit beside the C variables, is ``elf-no-storage`` and no candidate by its short
name, so that a DDD object of that name is not given the address of ``ns::name``.

One name at one address is one variable, however many units define it, and the tool says so
where the definitions disagree about it, ``elf-type-conflict``: a common symbol (``-fcommon``)
declared at two sizes, an array declared with two lengths, a weak definition over a strong one of
another type, an ``unsigned int`` that another unit defines as a ``float``, and a description whose
size is not the size its symbol states, as a unit built without ``-g`` leaves it. The variable is
left out, since no one of the descriptions is right, and a unit prefix does not change that: the
types are judged over every unit that defines the variable. The types are compared by what DDD would
declare: the size and the encoding of an element, the shape, ``const`` and ``volatile``, the
enumerators of an enum, and each member of a structure by its name, its place, its width and its
type. Two names for one type do not make two, and neither does ``_Atomic``, which DWARF states from
version 5 on. What a union holds, or a pointer points to, is not compared. A unit built with ``-g1``
gives a variable no type, and nothing is held against it: the variable is described by a unit that
does. One that calls it ``_Atomic`` gives way too, to a unit that does not.

A unit that only declares the variable, with an ``extern``, is none of them. The variable is
described as it is defined, and an ``extern`` of another type is ``elf-extern-conflict``, a warning:
``extern float Gain;`` links with the ``unsigned int Gain;`` of another unit, since a linker
compares no type, and the code compiled with it reads the integer as a float. It is one finding for
each line of the source that declares a variable so, shown at that line, and it names the units
compiled with it, five of them and how many more there are. A structure that a header has out of
date is told at each variable declared with it. The types are compared as those of two definitions
are, but for ``const`` and ``volatile``, and an integer of the size and the sign of an enum may
stand for it, as an unsigned one of one byte may for a boolean: an image does not say whether that
is a flag, as AUTOSAR's ``boolean`` is, or a number, which a description does say beside
``--image``. A class of C++, or a structure with a base class or a static member, is held to
nothing, since the tool does not take it apart. An array declared without its length, as ``extern
float Table[];``, is compared by its elements. Only gcc records what a unit declares of a variable
it uses and does not define, and an ``extern`` written inside a function is not read. Neither is one
held to anything where it may be of another variable of the name, since the image does not say which
of the two a unit was given. That is one that units define as a global as well, as a library leaves
it that keeps its names to itself, or one that the symbol table alone holds, of the size of the
``extern``'s type or of none: a library's or a boot loader's, linked in without ``-g``, or one of
assembly.

Where a linker script overlays two sections at one address, the variable's section is the one its
symbol names; a variable that nothing places in either is ``elf-section-ambiguous``. A name two
arguments reach by their two unit prefixes, as ``cal.c:Gain`` and ``io.c:Gain`` do, is refused as
``elf-symbol-ambiguous``, naming both arguments: DDD names an object once.

A finding about a variable is shown at its declaration in the C source, as the image recorded
the path. An image that cannot be used at all - not ELF, without DWARF, a relocatable object
rather than a linked image, one whose types sit in DWARF type units (``-fdebug-types-section``),
one built with gcc's link-time optimisation (``-flto``; clang's is read), one whose debug
information is compressed with zstd rather than zlib (``-gz=zlib``), a debug-only companion,
whose sections hold none of the program, or a damaged file - is a usage error,
exit ``2``, and the message names the flag to build it with or without where one would do. So
are a malformed argument and an ``-o`` naming the image, refused before the image is read.
Debug information compressed in GNU's old form, in sections named ``.zdebug_info`` and the like, is
read where the linker compressed every section the tool needs. It leaves one as it was that would
not get smaller, as it does in a small program; the image is then refused, and the message names
the command that undoes the compression, ``objcopy --decompress-debug-sections``.

The findings
~~~~~~~~~~~~

They are the tool's own rather than checks of the catalogue: ``ddd checks`` does not list them
and ``-W`` does not take them. DDD's own findings on the declarations are reported beside them
under DDD's identifiers.

.. list-table::
   :header-rows: 1
   :widths: 30 12 58

   * - finding
     - severity
     - when
   * - ``elf-symbol-missing``
     - error
     - a name or a pattern matches no variable of the image's debug information; where the
       symbol table holds the name and no unit's debug information does, the unit defining it
       was built without ``-g``, or, in an image whose debug information is split into ``.dwo``
       files (``-gsplit-dwarf``), is described in those, which the tool does not read
   * - ``elf-symbol-ambiguous``
     - error
     - several compilation units define the name, other than as one variable at one
       address; ``UNIT:NAME`` takes one. A tentative definition two units share
       (``-fcommon``) is one variable, and so is a definition link-time optimisation kept of two,
       whichever unit is asked for. Two ``static`` variables that a linker put at one address, as it
       may two constants of one content, are two only where their types differ. Two arguments that
       each take a variable of one name, from two units, are refused too, naming both arguments
   * - ``elf-no-storage``
     - error
     - the variable has no address: only declared, folded into a constant, removed by the
       compiler or by link-time optimisation, thread-local, at a location that is not a fixed
       address, discarded by the linker, or at an address no section of the image holds. A linker
       leaves the address of a variable it discarded at 0, at all ones or, with gold, at an offset
       into the section it dropped, so that an external variable with no object symbol of its name
       at its address counts as discarded, or as one of two constants of one content, of which clang
       keeps one, a symbol clang renamed, as ``Count.5`` for ``Count``, counting as one of its name;
       and so does a ``static`` where the image holds the symbols of its ``static`` variables and
       none of its name there: a link made with ``-Wl,-x`` drops them, and a ``static`` is then read
       by its address alone. A global the symbol table holds and no unit with debug information
       defines, one written in assembly or built without ``-g``, is said to be defined where the
       debug information does not describe it. A name each of several units leaves without an
       address, as a header's ``static const`` each folded, is reported once, naming the
       units, since a unit prefix would take none of them. A variable of a C++ namespace or
       class, which no short name names, is refused here too
   * - ``elf-section-ambiguous``
     - error
     - two sections of the image hold the variable's address, as a linker script that overlays
       them makes it, and its symbol names neither, or two symbols of its name name both, so its
       section and its initial value cannot be stated
   * - ``elf-type-unsupported``
     - error
     - a type DDD cannot state - a pointer, a union, a ``long double`` wider than eight bytes,
       a ``const`` array of structures, a C++ structure with a base class or, at DWARF 4, a static
       member - named at the member where it occurs; and a variable the debug information gives
       no type, as ``-g1`` leaves every one
   * - ``elf-type-conflict``
     - error
     - one name stands for two different structures or enums, or for one variable that two units
       describe with two types, or that a unit gives another size than the symbol table
   * - ``elf-init-unsupported``
     - error
     - an initial value DDD has no spelling for, such as NaN, or one whose bytes run past
       the end of the section holding it
   * - ``elf-extern-conflict``
     - warning
     - an ``extern`` gives the variable another type than its definition has, which is what is
       described: one for each such line of the source, naming the units compiled with it
   * - ``elf-init-dropped``
     - warning
     - a structured object whose values the image holds
   * - ``elf-bitfield-gap``
     - warning
     - bits skipped where the next bitfield would have fit
   * - ``elf-alignment``
     - warning
     - an alignment the source states, on a variable or a member, and a GNU vector, which the
       target aligns as a whole, as a variable or a member; none where the producer writes
       no alignment (``-gstrict-dwarf`` at DWARF 4 and before)
   * - ``elf-layout``
     - warning
     - a member at another offset, or a structure of another size, than the structure DDD
       generates has: packing, an alignment, an unnamed or a zero width bitfield
   * - ``elf-qualifier-dropped``
     - warning
     - ``const`` or ``volatile`` on a structure member
   * - ``elf-section``
     - warning
     - a section the output states, once per name
   * - ``elf-name-synthesized``
     - warning
     - an anonymous structure or enum given a name
   * - ``elf-types-omitted``
     - warning
     - the list output holds a structured object, whose type only ``--component`` prints
   * - ``elf-boolean-bitfield``
     - info
     - a ``_Bool`` bitfield described as a ``uint8`` one
   * - ``elf-layout-unchecked``
     - info
     - an image of a machine whose alignment rules the tool does not hold, so no structure of it
       is checked for ``elf-layout``
   * - ``elf-not-inferred``
     - info
     - once per run: what an image never states
