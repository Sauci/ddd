Acronyms
========

The vocabulary of this documentation comes from two worlds that rarely overlap in one head:
the embedded software project, which speaks of components, images and linkers, and the
measurement and calibration world, whose file format is a list of upper case keywords with
thirty years of history behind them. The two tables below expand both, and say - where it
makes a difference - what the term means for DDD in particular.

Acronyms and abbreviations
--------------------------

.. list-table::
   :header-rows: 1
   :widths: 14 86

   * - Term
     - Meaning
   * - A2L
     - The file extension, and by extension the common name, of the ASAM MCD-2 MC description
       of an ECU. DDD generates one per project, named ``<Project>.a2l``: it is what a
       measurement and calibration tool reads to know which values exist in the software,
       where they live, how a raw value is converted into a physical one and within which
       limits it may be calibrated.
   * - API
     - Application programming interface. Used here of the python surface a plugin is written
       against - ``ddd.plugins.Plugin``, its hooks and its contexts - and of the token an
       upload to the package index authenticates with.
   * - ARXML
     - AUTOSAR XML, the interchange format of an AUTOSAR tool chain. DDD writes none; it is
       named as an example of what a consumer of the resolved dictionary could produce.
   * - ASAM
     - Association for Standardisation of Automation and Measuring Systems, the body that
       publishes the MCD-2 MC standard the generated a2l follows.
   * - ASAP2
     - The former name of ASAM MCD-2 MC, still used for the version number of the format.
       ``ASAP2_VERSION 1 61`` in the second line of every generated file says that DDD writes
       version 1.6.1.
   * - ASCII
     - American Standard Code for Information Interchange, the 128 character encoding whose
       printable range is what a string ``init`` is held to and what a raster name may use.
   * - AUTOSAR
     - AUTomotive Open System ARchitecture, an automotive software standard. DDD does not
       target it; its ``Platform_Types.h`` spelling of the integer types (``uint16``) is one
       of the two a template may render, the other being the ISO one (``uint16_t``).
   * - CCP
     - CAN Calibration Protocol, the older of the two protocols a calibration tool uses to
       reach the values described by an a2l. DDD describes the data, not the transport: no
       generated file contains an ``IF_DATA`` section for CCP.
   * - CI
     - Continuous integration, the automated build that runs the checks on every change. DDD
       is built for it: every command that produces findings also produces them as json with
       ``--format json``, and the exit code separates a clean run (``0``) from findings
       (``1``) and from a wrong invocation (``2``).
   * - DAQ
     - Data acquisition, the mechanism by which an XCP slave sends measured values
       cyclically, each one subscribed to an *event*. DDD writes which event a measurement
       belongs to when a :doc:`raster <file_formats/rasters>` names one; the module level
       list that configures the events themselves is not part of what DDD writes.
   * - DDD
     - The tool this documentation describes: a data dictionary for the global variables of a
       component based embedded software project. The same three letters name the command,
       the importable python package and the double extension of the description files,
       ``*.ddd.json``; the distribution on the package index is called ``ddd-tool``, because
       ``ddd`` was taken.
   * - DWARF
     - The debugging data format usually embedded in an ELF file, which describes the symbols
       of the compiled software. ``ddd generate a2l --image`` reads it to place the addresses the
       a2l needs; an image without it takes a json map with ``--address-map`` instead,
       produced from the linker output by whatever already parses it in the build.
   * - ECU
     - Electronic control unit, a piece of electronic hardware running the software whose
       variables DDD describes. The term appears in the a2l keywords - ``ECU_ADDRESS`` - and
       in the calibration vocabulary in general; DDD itself is not tied to any industry and
       says *target* or *image* where it can.
   * - ELF
     - Executable and Linkable Format, the format of the linked software image on most
       toolchains. It is the artefact whose link step decides the addresses that later go
       into the a2l, and the file an a2l address patcher resolves the generated
       ``SYMBOL_LINK`` entries against.
   * - GCC
     - The GNU Compiler Collection, the compiler the container compiles the generated c with,
       under ``-Wall -Wextra -Wpedantic -Werror -Wconversion`` among others. Nothing DDD
       writes is specific to it; it is the strictest of the compilers to hand.
   * - IEEE 754
     - The floating point standard the ``float32`` and ``float64`` datatypes follow, and the
       reason a limit or an initial value may be neither infinite nor NaN: no c literal and no
       a2l number carries either.
   * - IR
     - Intermediate representation: the resolved data dictionary that sits between the
       checking front end and the output backends, with every limit filled in, every shape
       worked out and the producing component's definition selected. It is a published
       contract rather than an internal detail - ``ddd dump`` writes it out and
       ``ddd schema dictionary`` publishes its json schema, so a generator that DDD does not
       ship can consume it.
   * - ISO
     - International Organization for Standardization. Named here for the ISO C spelling of
       the integer types - ``uint16_t``, from ``<stdint.h>`` - which is what the example
       templates render.
   * - json
     - JavaScript Object Notation, the format of the description files and of other things DDD reads
       or writes, among them the address map, the dictionary ``ddd dump`` archives, the
       ``ddd-build.json`` of a build and the report of a run given ``--format json``.
   * - LSP
     - Language Server Protocol, the protocol an editor speaks to a language server. ``ddd lsp`` is
       DDD's: the server runs the loader and the analysis that ``ddd check`` runs and reports the
       findings, and the editor draws each over the key it is about. See
       :doc:`editor integration <editor_integration>`.
   * - MCD-2 MC
     - Measurement, Calibration and Diagnostics, part 2, Measurement and Calibration: the
       formal ASAM name of the format everybody calls a2l.
   * - MISRA
     - The guidelines of the Motor Industry Software Reliability Association for c in safety
       related software. DDD takes no position on them: a project that needs a deviation
       record above every ``volatile`` object writes one in its own template.
   * - MSVC
     - The Microsoft Visual C++ compiler. Named on the :doc:`build integration
       <build_integration>` page, whose recipes guard a compiler flag with ``if(NOT MSVC)``
       because its command line spells warnings differently.
   * - NaN
     - Not a number, the IEEE 754 value that is equal to nothing including itself. A limit or
       an initial value may not be one: every comparison against it is false, so it would pass
       every range check in silence, and no output format can carry it.
   * - NVM
     - Non-volatile memory, storage that survives a power cycle. One of the kinds of memory a
       declared :doc:`section <file_formats/sections>` stands for; DDD carries the section
       name and the linker decides what it means.
   * - OIDC
     - OpenID Connect, the protocol behind trusted publishing: GitHub mints a short lived
       token for the publishing job and the package index decides whether the claims in it
       match a publisher somebody registered, so no API token is stored in the repository.
   * - PEP
     - Python Enhancement Proposal. PEP 440 says what a version of a python package may be,
       which is why the development builds on TestPyPI cannot carry their commit in theirs.
   * - PIE
     - Position independent executable, an image linked to load at an address the loader chooses
       (``-pie``, or ``-static-pie``), whose ELF type is ``ET_DYN``. The addresses in it are
       offsets from where it loads, which ``ddd generate a2l --image`` states as they are and
       says so, as ``image-load-relative``.
   * - RAM
     - Random access memory, the volatile storage a measurement normally lives in. Named in
       the :doc:`checks <consistency_checks>` for what a section usually stands for.
   * - ROM
     - Read-only memory, the storage a calibration value normally lives in - often behind an
       emulation overlay so that a calibration tool can write it. Another of the kinds of
       memory a declared section stands for.
   * - UTF-16
     - The two byte Unicode encoding Windows PowerShell 5.1 re-encodes redirected output in,
       which is why ``ddd dump -o FILE`` writes the file itself rather than leaving the bytes
       to the shell: a dictionary redirected with ``>`` there cannot be read back.
   * - VSIX
     - The package format of a Visual Studio Code extension. The ``ddd-<version>.vsix``
       attached to each GitHub release is the whole of how the editor extension is delivered.
   * - WSL
     - The Windows Subsystem for Linux, where docker speaks linux containers on a Windows
       machine. It is where the compose services of this repository are run from.
   * - XCP
     - Universal Measurement and Calibration Protocol, the successor of CCP. An exported
       measurement with a :doc:`raster <file_formats/rasters>` reaches the generated a2l with
       an ``IF_DATA XCP`` block naming its DAQ event; the rest of the protocol - the event
       configuration, ``PROTOCOL_LAYER`` and transport - is not part of what DDD writes.

a2l keywords
------------

These are the keywords that appear in the files DDD generates, and therefore in the chapter on
:doc:`the a2l file </a2l>` and in the :doc:`faq </faq>`. They are listed here in the order in
which they build on each other rather than alphabetically, so that the table can be read as a
description of one file. A row is headed by a word of the file and names the words of its own
block that need no row of their own; the datatypes, ten words, stand together in the row of
``UBYTE``. Three rows, ``A2ML``, ``EPK`` and ``MEMORY_SEGMENT``, are for words DDD never writes:
the :ref:`module fragment <a2l-module-fragment>` of a project may, and a reader of that
fragment meets them.

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - Keyword
     - Meaning
   * - ``ASAP2_VERSION``
     - Version of the format the file is written in. DDD writes ``ASAP2_VERSION 1 61`` and
       the version is not selectable.
   * - ``PROJECT``
     - The block that holds the whole file, but for what stands before it: a comment saying what
       generated the file, the ``ASAP2_VERSION`` line and, where the run had no source of addresses,
       a second comment saying so. It is named after the project and carries its description.
   * - ``HEADER``
     - The block that says what the file is: its ``PROJECT_NO`` is the project's name, and its
       ``VERSION`` reads ``generated by ddd`` and the version of the tool that wrote the file.
   * - ``MODULE``
     - The block that holds what a calibration tool reads, written once and named after the
       project. The project's :ref:`module fragment <a2l-module-fragment>`, if it names one,
       is pasted at its head.
   * - ``MOD_COMMON``
     - Module wide defaults: the byte order and the alignment of each datatype. The
       ``BYTE_ORDER`` appears as ``MSB_LAST`` for little endian targets and ``MSB_FIRST`` for
       big endian ones. With ``--image`` it is the image's own, and a ``--byte-order`` saying
       otherwise is refused; without an image it is the option's, and little endian where
       neither is given. The alignments are ``ALIGNMENT_BYTE``, ``ALIGNMENT_WORD``,
       ``ALIGNMENT_LONG``, ``ALIGNMENT_INT64``, ``ALIGNMENT_FLOAT32_IEEE`` and
       ``ALIGNMENT_FLOAT64_IEEE``: 1, 2, 4, 8, 4 and 8 bytes, where the two of 8 are
       narrower only if the image's ABI aligns a 64 bit scalar to less.
   * - ``MOD_PAR``
     - The module's parameter block, of which a module has one. DDD writes it for a project's
       named constants, one ``SYSTEM_CONSTANT`` each, and only for a project that has some; a
       fragment may hold the block only where the project declares none.
   * - ``EPK``
     - The identifier of the software version a tool uses to tell that an a2l belongs to an
       image, with its ``ADDR_EPK``. It lives inside ``MOD_PAR``. DDD writes neither; they go in
       the module fragment.
   * - ``MEMORY_SEGMENT``
     - A memory region of the target, as a calibration tool sees it, inside ``MOD_PAR`` as well.
       Not written by DDD; it goes in the module fragment.
   * - ``MEASUREMENT``
     - One quantity the software writes and the calibration tool measures. Every object of
       kind ``measurement`` becomes one, scalar or array. DDD writes no ``READ_WRITE``, the
       keyword that would declare the record writable, so a tool that also writes a
       measurement does it through the address rather than through the a2l.
   * - ``CHARACTERISTIC``
     - One quantity the calibration tool may write, because the software never does.
       Parameters, value blocks, curves, maps and string parameters all become one,
       distinguished by their type field: ``VALUE``, ``VAL_BLK``, ``CURVE``, ``MAP`` and
       ``ASCII``.
   * - ``VAL_BLK``
     - The ``CHARACTERISTIC`` type of an array of calibration values - a value block, in the
       vocabulary of the description files.
   * - ``ASCII``
     - The ``CHARACTERISTIC`` type of a string parameter. Its length in bytes is the record's
       ``NUMBER``, which stands where an array has its ``MATRIX_DIM``: the two are never
       written together.
   * - ``AXIS_PTS``
     - The break points of a shared axis, stored once as a record of their own so that every
       curve and map over the same axis can point at them instead of repeating them.
   * - ``AXIS_DESCR``
     - The description, inside a curve or a map, of one of its axes: which attribute it has,
       which quantity indexes it, how many points it holds and within which limits.
   * - ``COM_AXIS``
     - The ``AXIS_DESCR`` attribute meaning *common axis*: the break points are not stored
       inside this characteristic but in a separate ``AXIS_PTS`` record. It is the only
       attribute DDD emits, because an axis in a DDD description is always a data object in
       its own right.
   * - ``AXIS_PTS_REF``
     - The reference from an ``AXIS_DESCR`` to the ``AXIS_PTS`` holding its break points.
       Because a reference that resolves to nothing makes the whole file invalid, an axis
       pointed at by an exported object is always exported too, whatever its ``export``
       setting says.
   * - ``NO_INPUT_QUANTITY``
     - The placeholder written in place of the measurement that indexes an axis, when the axis
       names none or names one the file does not carry. It is written in the ``AXIS_PTS`` and in
       the ``AXIS_DESCR`` that points at it.
   * - ``RECORD_LAYOUT``
     - How the bytes of an object are laid out in memory. DDD emits one per datatype and
       storage category and shares it between all objects that deposit into it, which is why
       the generated names read ``RL_VALUES_UWORD`` and ``RL_AXIS_UBYTE``.
   * - ``ROW_DIR``
     - The index mode inside a ``RECORD_LAYOUT`` saying that a two dimensional object is
       stored row wise. It is what makes the a2l agree with the c declaration ``[y][x]``, in
       which the x index runs fastest.
   * - ``FNC_VALUES``
     - The entry of a ``RECORD_LAYOUT`` that places the values of a parameter, value block,
       curve or map: its position in the layout, the datatype and the index mode ``ROW_DIR``,
       then the addressing mode ``DIRECT``, which says that the bytes lie at the address
       itself and not behind a pointer to them.
   * - ``AXIS_PTS_X``
     - The entry that places the break points of an axis. Its index mode is ``INDEX_INCR``, the
       points stored one after the other in increasing index order, and its addressing mode is
       ``DIRECT`` as well.
   * - ``NO_AXIS_PTS_X``
     - The entry that places the count of points ahead of the data, in the object's own
       datatype, and so does ``NO_AXIS_PTS_Y`` for the second axis of a map. Written for a curve,
       map or axis whose ``point_counts`` resolves to ``leading``, in a layout that all the
       objects of one kind and one datatype keeping their counts share, apart from the layout
       of those that keep none.
   * - ``UBYTE``
     - The datatype names of the format: ``UBYTE`` and ``SBYTE``, ``UWORD`` and ``SWORD``,
       ``ULONG`` and ``SLONG``, ``A_UINT64`` and ``A_INT64`` for the unsigned and the signed
       integers of 8, 16, 32 and 64 bits, and ``FLOAT32_IEEE`` and ``FLOAT64_IEEE``. A boolean
       is a ``UBYTE``. A ``MEASUREMENT`` states its datatype on its own line; the line of an
       ``AXIS_PTS`` or of a ``CHARACTERISTIC`` names a ``RECORD_LAYOUT`` instead, and the entries
       of that layout state it.
   * - ``COMPU_METHOD``
     - The rule that converts a raw value into a physical one, together with the unit and the
       display format. DDD emits one per distinct conversion, unit and display format and
       shares it, so two objects scaled the same way in the same unit, and displayed with the
       same format, refer to the same method.
   * - ``IDENTICAL``
     - The ``COMPU_METHOD`` type of an identity conversion that has a unit: the raw value is
       already the physical one, and the method only carries the unit and the display format.
   * - ``RAT_FUNC``
     - The ``COMPU_METHOD`` type used for a linear conversion. Its ``COEFFS a b c d e f``
       describe ``raw = (a*phys^2 + b*phys + c) / (d*phys^2 + e*phys + f)``, so
       ``phys = raw * factor + offset`` is written as ``COEFFS 0 1 -offset 0 0 factor``.
   * - ``TAB_VERB``
     - The ``COMPU_METHOD`` type used for an enumeration: the conversion is a verbal table,
       named through a ``COMPU_TAB_REF``.
   * - ``COMPU_VTAB``
     - That verbal table itself - the list of raw values and the text shown for each of them.
       DDD emits one per enum conversion, filled with the enumerator names, so that a
       calibration tool displays ``STATE_FAULT`` where the software stores ``15``.
   * - ``TAB_INTP``
     - The ``COMPU_METHOD`` type used for a table conversion that interpolates: a raw value
       between two points reads along the line through them. A table that reads nothing but its
       points is a ``TAB_NOINTP``.
   * - ``COMPU_TAB``
     - That table of points itself, which a method names through its ``COMPU_TAB_REF`` as it does
       a verbal table: a raw value and the physical value it stands for on each line, and then,
       where the description states a ``default``, a ``DEFAULT_VALUE_NUMERIC``, the value a tool
       shows for a raw value the points do not cover.
   * - ``NO_COMPU_METHOD``
     - The placeholder written instead of a method name for an object whose conversion is the
       identity and which has no unit, so that its raw value is already the physical one, and
       for a string, whatever else it states.
   * - ``MATRIX_DIM``
     - The dimensions of an array, fastest index first - the reverse of the c declaration
       order. Version 1.6.1 carries exactly three, so an array of eight elements is written
       ``MATRIX_DIM 8 1 1``.
   * - ``ECU_ADDRESS``
     - The address of an object in the target, as it appears on a ``MEASUREMENT``. A
       ``CHARACTERISTIC`` and an ``AXIS_PTS`` carry the same value as their address field
       instead. It is ``0x00000000`` until the linked image (``--image``) or an address map supplies the
       real one.
   * - ``SYMBOL_LINK``
     - The name of a symbol of the linked software, and the offset from it at which the object
       lies. DDD always writes it. An object that is not a member of a structure names itself at
       offset 0, so that an address patcher can fill its address in after the link even when
       neither an image nor an address map was given; what a member names is on :ref:`the page
       on the a2l <a2l-addresses>`.
   * - ``BIT_MASK``
     - The bits of its word a bitfield member occupies, written after its ``SYMBOL_LINK`` in
       upper case hexadecimal, two digits for each byte of the word, on a ``MEASUREMENT`` or a
       ``CHARACTERISTIC``. Only a run given the linked image (``--image``) writes a bitfield,
       since only an image says where its bits are; any other run leaves it out.
   * - ``BIT_OPERATION``
     - What a tool does to the bits it has read before it shows them. A run given the linked
       image writes one on the ``MEASUREMENT`` of a signed bitfield: ``RIGHT_SHIFT`` moves the
       field down to bit 0, and ``SIGN_EXTEND`` makes the result the signed number the field
       holds. A ``CHARACTERISTIC`` has none, so a signed bitfield of a parameter is left out.
   * - ``FORMAT``
     - The display format of one record, written on a ``MEASUREMENT``, an ``AXIS_PTS`` or a
       ``CHARACTERISTIC`` only where the object's ``a2l.format`` states one, and then in
       preference to the format of its ``COMPU_METHOD``.
   * - ``DISPLAY_IDENTIFIER``
     - The name a calibration tool shows for a record instead of its own, written on the same
       three records only where the object's ``a2l.display_identifier`` states one.
   * - ``ANNOTATION``
     - A note in the record, with an ``ANNOTATION_LABEL`` and an ``ANNOTATION_TEXT``. DDD
       writes one kind: on the ``MEASUREMENT`` of a string, saying how many bytes of text the
       record is, because the format has no string measurement and the tool shows the bytes.
   * - ``IF_DATA``
     - An interface specific block, whose content is defined by the interface it names rather
       than by ASAP2 itself. DDD writes exactly one kind, ``IF_DATA XCP`` inside a
       ``MEASUREMENT``, and only for a measurement whose
       :doc:`raster <file_formats/rasters>` resolves to a declared event.
   * - ``DAQ_EVENT``
     - The XCP block inside that ``IF_DATA`` saying which event carries the measurement. DDD
       writes the ``VARIABLE`` form, in which the events named are the ones a calibration
       tool starts from rather than the only ones it may use.
   * - ``DEFAULT_EVENT_LIST``
     - The events a ``DAQ_EVENT VARIABLE`` preselects. It is what makes a raster a suggestion
       the engineer can override in the tool, so a raster that turns out wrong is corrected
       there rather than by regenerating the file.
   * - ``EVENT``
     - One entry of that list: the event *channel number*, which is the number the
       ``rasters`` file assigned. The name of the event lives in the module level ``DAQ``
       block, which describes the target's XCP implementation and which DDD does not write.
   * - ``A2ML``
     - The ASAM MCD-2 MC metalanguage, in which the parameters of an ``IF_DATA`` are described. DDD
       writes none: a project that needs one gives it in the
       :ref:`module fragment <a2l-module-fragment>`.
   * - ``GROUP``
     - A named collection of measurements and characteristics, used to organise the objects
       in the calibration tool. DDD emits one per component that exports at least one object,
       containing exactly the objects that component declares and that are present in the
       file. Each is marked ``ROOT``, a group of the top of the tool's tree, and lists its
       measurements in a ``REF_MEASUREMENT`` and every other object, an axis too, in a
       ``REF_CHARACTERISTIC``, either left out when the component has none of them.
