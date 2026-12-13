Command line interface
======================

DDD is a plain command line tool: it reads json files, writes files or a report, and exits,
and everything a build or a delivery needs from it happens in one such run. That is what
makes it usable from wherever the build already lives - a makefile, a cmake project (see
:doc:`build_integration`), a batch file on an engineer's machine, or a ci job that never sees
a terminal. Two commands do not exit: ``ddd lsp``, the language server an editor keeps running
(see :doc:`editor_integration`), and ``ddd gui``, the preview of a browser interface, which
serves until it is interrupted. Two files are left behind for the tool's own use: the
``.ddd-manifest.json`` that ``ddd generate`` keeps in its output directory, the record of the
files it wrote there, by which the next run takes back those it no longer writes (see
:ref:`what-a-run-owns`), and the ``ddd-build.json`` that ``ddd build-info`` writes for the
language server and for ``ddd gui``, which both apply the severities of the build that names a
project.

The transcripts on this page are bash. The one spelling PowerShell reads differently, running
the tool from a checkout as ``PYTHONPATH=src python -m ddd``, is
``$env:PYTHONPATH = "src"; python -m ddd`` there.

The same discipline governs the output. The findings - everything the tool has to say about
a project - are written to standard error, one line per finding followed by a summary, while
what a command actually produces (a listing, the dumped dictionary, a json schema, the list
of source files) goes to standard output. The two never mix, so
nothing has to be filtered out of a redirection: ``ddd dump project.ddd.json >
baseline.json`` archives the dictionary and nothing else, even on a run that had something to
say about it. Both streams carry UTF-8 on every system. Standard output ends every line with a
line feed alone, on Windows as well, so that ``ddd sources`` read line by line in a shell gives
paths with no carriage return on their end, and ``ddd dump project.ddd.json > baseline.json``
writes the very bytes ``-o baseline.json`` writes. Standard error writes a character it cannot
encode as its escape - ``\ud800`` for a lone surrogate - so that a finding or a refusal of the
command line quoting one is still reported. A finding is one line, and each of its notes
another, whatever it quotes: the text report writes a control character - a line feed, or the
escape that opens a terminal sequence - as ``\xNN``, while ``--format json`` carries the text as
it is.

For a job that files findings rather than reads them, nine commands understand
``--format json``: ``check``, ``compare``, ``generate``, ``list``, ``dump``, ``sources``,
``artefacts``, ``checks`` and ``tool``. That leaves out ``schema`` and ``build-info``, whose
output is json already, ``lsp``, which speaks json-rpc, ``gui``, which serves pages to a
browser, ``cmake-dir`` and ``templates-dir``, which print one path, and ``id``, which reports
the files it skipped and one total rather than findings. In json the diagnostics become part
of the document the command prints, next to whatever else it has to report:

.. code-block:: text

   $ ddd generate all examples/demo/demo.ddd.json -o build/gen -t examples/templates --byte-order little --format json
   {
     "diagnostics": [],
     "summary": {
       "error": 0,
       "warning": 0,
       "info": 0
     },
     "generated": [
       {
         "path": "build/gen/ddd_globals.c",
         "status": "created"
       },
       {
         "path": "build/gen/ddd_globals.h",
         "status": "created"
       },
       ...
       {
         "path": "build/gen/DemoDevice.a2l",
         "status": "created"
       }
     ]
   }

The one exception is ``ddd dump``, whose standard output is itself the payload: there the json
diagnostics go to standard error, so that both formats leave the dictionary alone. Given
``-o``, the dictionary goes into that file instead and standard output stays empty; the
diagnostics stay where they were, and in json they name the file written, with its status,
under the same ``generated`` key ``generate`` uses:

.. code-block:: text

   $ ddd dump examples/demo/demo.ddd.json -o build/dump/demo.json --format json
   {
     "diagnostics": [],
     "summary": {
       "error": 0,
       "warning": 0,
       "info": 0
     },
     "generated": [
       {
         "path": "build/dump/demo.json",
         "status": "created"
       }
     ]
   }

A ``path`` is spelled as the run was asked for it - relative when ``-o`` was relative - and a
``status`` is ``created``, ``updated``, ``unchanged`` or, for a file an earlier ``generate``
wrote into its output directory and this run no longer writes, ``removed`` - or ``kept``, where
that file no longer holds the bytes recorded for it, or cannot be read, and the run leaves it in
place, which the text report says in a note (see :ref:`what-a-run-owns`).

``ddd list --format json`` answers with the project, its components and one row per variable
beside the diagnostics. A row is the record the :doc:`data dictionary <data_dictionary>`
carries for that object, so the rows come in two shapes: a member of a structured variable
carries ``path``, ``instance`` and ``instance_id`` where a plain object carries ``id``. Every
row of either shape opens with ``name`` - a member's being its access path - so one key
answers what a row is about:

.. code-block:: text

   $ ddd list examples/demo/demo.ddd.json --format json
   {
     "project": "DemoDevice",
     "components": [
   ...
     "variables": [
       {
         "name": "AxisA",
   ...
         "name": "Diagnosis.faults",
         "path": "Diagnosis.faults",
         "instance": "Diagnosis",
   ...
     "diagnostics": [],
     "summary": {
       "error": 0,
       "warning": 0,
       "info": 0
     }
   }

Where a run stops short - at a project it could not resolve, or, for ``generate``, at the errors
that keep it from writing - ``list`` answers with the same keys, ``project`` null and
``components`` and ``variables`` empty, and ``generate`` with ``generated`` empty, so that a
script reading one finds it on such a run too.

``ddd artefacts --format json`` answers with ``artefacts``, one ``{"name", "kind"}`` per
artefact with ``kind`` either ``built-in`` or ``plugin``, and ``plugins_without_artefact``,
the names the text format puts in a note:

.. code-block:: text

   $ ddd artefacts examples/layout/project.ddd.json --format json
   {
     "artefacts": [
       {
         "name": "c",
         "kind": "built-in"
       },
   ...
       {
         "name": "layout",
         "kind": "plugin"
       }
     ],
     "plugins_without_artefact": [],
     "diagnostics": [],
     "summary": {
       "error": 0,
       "warning": 0,
       "info": 0
     }
   }

``ddd checks --format json`` is a list rather than an object, one entry per check, each
carrying ``check``, ``default_severity``, ``description``, ``overridable``,
``needs_every_component`` and ``comparison`` - the last three being the facts the text format
marks with ``(fixed)``, ``(project)`` and ``(comparison)``. ``ddd sources --format json``
carries its listing as ``sources``, described with the command further down this page.

The exit code is the same everywhere, which lets a build system treat DDD like a compiler:

.. list-table::
   :header-rows: 1
   :widths: 10 90

   * - code
     - meaning
   * - ``0``
     - the command did what it was asked and found nothing worth reporting.
   * - ``1``
     - findings: at least one diagnostic of severity ``error`` survived the severity policy.
       ``ddd sources`` and ``ddd artefacts`` also exit ``1`` when the root file cannot be read
       at all, and ``ddd id`` when one of the files it was given did not exist, was not
       readable as json, or could not be written back, or a pattern it was given matched no
       file, and had to be skipped - the others are stamped either way, and it reports each
       skipped file without a diagnostic.
   * - ``2``
     - the command line itself was wrong: a missing or malformed argument, an unknown
       severity, or an unknown check that names no plugin, in ``-W``, a fixed check
       overridden, ``--plugin`` given to ``ddd compare`` beside ``--no-plugins``, or a missing
       ``-t`` where the c sources are part of the run - raised before any analysis, so the
       project was never examined and nothing but the error is printed. A usage error raised
       by a step that follows the analysis instead - a
       plugin hook that raises, an override naming a plugin check no loaded plugin
       registers or one its plugin registers as fixed, a ``--renames`` file, a dumped
       dictionary or an artefact that cannot be
       written, an output path naming a file the run itself read (``dump -o``,
       ``compare --renames``, ``generate --dictionary`` and an artefact of ``generate`` each
       refuse one, naming it, since nothing DDD writes is ever a file it read: a description or
       a plugin, the image, the address map, the a2l module fragment, any template under ``-t``
       at any depth, on a dry run as well; ``build-info -o`` refuses the description it names,
       and it and ``schema -o`` any path named ``*.ddd.json``), an address map that cannot be read,
       ``ddd compare --plugin`` refused beside a project description on the *candidate*
       side, which names its own plugins, or a run that would write nothing - reports the
       findings of the run
       first, in the requested format, before the error follows; the exit code is still
       ``2``. A run that found no error ends at ``2`` as well when the report it owed on
       standard error could not be written there, its reader gone (below). A run that
       raised an ``Exception`` no command reports in words ends at ``2`` too, with one line,
       ``ddd: unexpected`` and the type of the exception, followed by its traceback where
       ``DDD_TRACEBACK`` is set (see :doc:`plugins`), rather than at ``1``.
   * - ``130``
     - the run was interrupted: Ctrl-C, or anything else that raises ``KeyboardInterrupt``,
       inside DDD or inside a plugin's hook. It is the code a shell reports for a command
       killed by ``SIGINT``, and it is distinct from ``1`` and ``2`` so that a script does
       not read a run somebody stopped as a project with errors. The run prints one line,
       ``ddd: interrupted``, and no traceback.

A reader that stops reading is not an error either, and it takes nothing of the verdict with
it. Whether the reader of standard output stops early - ``ddd check project.ddd.json --format
json | head -1`` - or is gone before the first line, the run ends at the code it would have
ended at had the reader read on: ``1`` for a project with errors, so that a gate under ``set
-o pipefail`` still fails it however early its reader stopped, and ``0`` for a clean one and
for a command with no verdict to keep, such as ``ddd schema component | head -1``. The run says
nothing of the pipe its reader left; the traceback of a plugin's failure that
``DDD_TRACEBACK`` asks for still follows on standard error. A standard error whose reader has
gone by the time the run writes its report there is never ``0``, since that report was not
made: the run ends at ``1`` where it would have, and at ``2`` otherwise. The one line a usage
error, an interrupt or an ``Exception`` no command reports in words ends a run with is given up
where that reader has gone, and the run ends at the code it would have ended at: ``130`` for the
interrupt, and ``2`` for the other two. That line is one line whatever its message holds, a
control character in it written ``\xNN`` as in a finding; a command line the parser itself
refuses is answered in the parser's own words instead, its usage and then its error, printed as
it writes them. Windows reports a pipe nobody reads any more as an invalid argument, and the run
reads it there as the closed pipe it is.

Every long option is spelled in full. ``argparse`` offers any unambiguous prefix by default,
and DDD turns that off: ``--stand`` for ``--standalone`` would work until the day a second
option begins with those letters, and the script that took the offer would then fail with
"ambiguous option" and nothing else to go on.

A relative path on the command line names a file in the directory the command was started in,
and DDD makes it absolute before it imports any plugin: a plugin that changes the working
directory - at its import, or in a hook - moves no path the run reads or writes, a later
``--plugin`` among them, nor the directory the findings are spelled against. What DDD itself
says of such a path keeps it as it was typed: a file written, updated or removed, a path
refused, the two deliveries a comparison weighed. A message that a file named on the command
line could not be read, or is not what it should be, may also name the file in full, by its
absolute path, beside the spelling typed or in place of it. ``ddd lsp`` reads a relative ``-b``
against each workspace folder instead (see :doc:`editor_integration`).

A path option given the empty string, ``-o ""`` for one, names no path and is refused by the
parser, a usage error and exit 2, before anything runs: ``Path("")`` is the working directory,
which the empty spelling of an unset variable would otherwise have made the place the files are
written. An output path that names a directory that is there, ``dump -o sub``, ``-o ..`` or
``-o .``, is refused in the tool's own words, ``-o names a directory``, by ``ddd dump``,
``ddd build-info``, ``ddd schema``, ``ddd compare --renames``, ``ddd generate --dictionary`` and
``ddd tool from-elf -o``. ``ddd gui`` refuses, before it binds anything, a ``-b`` naming no
directory, a ``-b`` naming a file and a project path naming no file, each with the path as it
was typed, spelled with forward slashes, as it refuses a ``--host`` it cannot serve; a build
directory the first configure has not made yet is left out of the command. A ``--renames`` file
is written as ``ddd dump -o`` writes a dictionary: its directory is made, it is staged beside
its target and renamed onto it, and it is left alone when it would not change. A
``ddd check --baseline`` run whose project could not be opened holds no ``-W`` naming a
plugin's check to anything, there being no plugin loaded to register one.

The commands
------------

.. list-table::
   :header-rows: 1
   :widths: 42 58

   * - command
     - purpose
   * - ``ddd check FILE``
     - run every consistency check on a project or on a single component; with ``--baseline``
       also answer whether that project can still replace a published delivery, so that one
       command and one exit code cover both questions, and with ``--standalone`` judge a
       component on its own, holding back the checks that need the rest of the project. With
       ``--no-plugins`` it runs none of the plugins the project names, nor, with
       ``--baseline``, the baseline's.
   * - ``ddd compare BASELINE CANDIDATE``
     - report whether the candidate delivery can stand in for the baseline. Either side may be
       an archived dictionary or a project description; ``--plugin`` loads the plugins of an
       archived candidate, since only a project description names its own, and ``--renames``
       also writes the old-to-new name pairs the identities revealed, for migrating datasets
       and recordings. ``--no-plugins`` runs none of the plugins a description on either side
       names, and is refused beside ``--plugin``.
   * - ``ddd generate c|a2l|all|<plugin> FILE -o DIR``
     - check the project and, if it is consistent, write the named artefact into ``DIR``:
       ``c`` renders the c sources, ``a2l`` writes the a2l file, ``all`` produces both and
       the artefact of every plugin the project names that provides one, and the name of such
       a plugin runs its backend alone. Each
       artefact takes only its own options - ``-t`` names the directory of jinja2
       templates the c sources are rendered from, required wherever c is rendered and with no
       default, because which files the project wants and what they look like is not
       something DDD can guess; ``--address-map``, ``--image``, ``--byte-order`` and
       ``--a2l-module-fragment`` belong to the a2l. ``--a2l-module-fragment FILE`` pastes that
       text file, unchanged, at the head of the a2l's ``MODULE`` - the ``A2ML``, a module level
       ``IF_DATA``, and in a project that declares no named constant the ``MOD_PAR`` carrying
       ``EPK`` and ``MEMORY_SEGMENT`` (:ref:`a2l-module-fragment`); a file that cannot be read or
       is not UTF-8 is refused naming it, and so is a ``MOD_PAR`` beside a named constant. ``--image`` reads every address the a2l carries out of a linked ELF image's
       DWARF - an object by its name, a structure member by its access path - and the a2l takes
       the image's byte order, so a ``--byte-order`` contradicting it is refused, as is
       ``--image`` beside ``--address-map``; what the image cannot place keeps address 0 and is
       reported as ``address-missing``, each reason a note. It reads the images ``ddd tool
       from-elf`` reads, and refuses the others in the same words.
       ``all`` alone takes ``--without c`` or ``--without a2l``, repeatable, which leaves that
       built-in artefact out while still producing the plugins' - the run a build wants when
       the a2l is written later, once the addresses are known. Naming ``c`` instead is not the
       same thing: it produces no plugin artefact at all, and says nothing about it.
       Subtracting an artefact takes its options with it, so ``--without a2l`` beside an
       ``--address-map`` or ``--a2l-module-fragment`` is refused rather than quietly ignored, and a run that has subtracted
       the c neither wants nor accepts ``-t``.
       ``--dry-run`` reports what would be written without writing anything, ``--force``
       generates in spite of the errors of the analysis; a file that cannot be read or does
       not fit its format leaves no dictionary, and nothing to generate. Every artefact also
       takes ``--dictionary FILE``, which writes the resolved data dictionary - the text
       ``ddd dump`` prints - in the same write as
       the artefacts, so that all of them are written or none is; a path an artefact of the
       run is written to is refused, and so is ``.ddd-manifest.json`` in the output directory,
       the name the run's manifest is kept under. That is how a build keeps the dictionary
       beside what it generated, in one analysis and one report of its findings.
   * - ``ddd list FILE``
     - print the table of variables with their kind, datatype, unit, shape, initial value
       with its physical reading, producer and consumers - the quickest answer to "who
       writes this?". With ``--standalone`` a component is listed on its own, the checks
       that need the rest of its project held back as ``check --standalone`` holds them.
       ``--no-plugins`` runs none of the plugins the project names, as it does for ``check``.
   * - ``ddd dump FILE [-o FILE]``
     - print the resolved data dictionary, the contract every backend consumes. This is what
       gets archived next to a delivery and handed to ``ddd compare`` later. ``-o`` writes it
       into a file instead, the way ``generate`` writes an artefact: the same bytes on every
       platform, and a file whose content would not change is left untouched, which is what a
       build depending on it needs and what a redirection cannot promise. A file there keeps its
       mode, and its owner where the run may give it; a symbolic link there is followed, the
       file it names written and the link kept, and a fifo or a device such as ``/dev/null`` is
       written through (see :doc:`generated_artefacts`). Unlike ``generate``,
       a finding does not hold the dictionary back: errors and all, the dictionary is what the
       project resolved to and ``-o`` writes it, so a script archiving a delivery reads the
       exit code rather than the presence of the file - once the files were read and validated.
       An error in reading or validating a file leaves no dictionary and so no file, and ``-o``
       leaves the file as it was. ``--standalone`` dumps a component on its own, as it does for
       ``list``, and ``--no-plugins`` runs none of the plugins the project names.
   * - ``ddd id --assign FILE...``
     - write an ``id`` into every producing declaration of the given description files that
       has none, as one added line each, right after the declaration's ``name``: the file keeps
       its byte order mark, its line endings, its formatting and its mode, and the new text is
       staged beside it, under a name of its own, and renamed onto it - onto the file a
       symbolic link names, which stays a link - so a run that dies leaves a hand-authored
       description as it was. A declaration that has one is left alone, so a second run changes
       nothing. A file that is read-only where it has an id to write into it, or that is not
       json as ``ddd check`` reads it - one that spells a key twice in an object, or holds
       ``NaN`` - is reported and left as it is, and the others are stamped, each with the reason
       it was skipped: ``does not exist`` for a file that is missing, the loader's own for a
       file that is not read as json, ``changed while it was being stamped`` for one saved
       while the command was at it, and ``cannot be written`` for the others, so that a
       read-only file is reported where it has an id to write into it,
       and a read-only file with nothing to stamp is left alone, the run exiting ``0``. An
       argument naming no file but holding one of ``*``, ``?`` and ``[`` is read as a pattern,
       against the directory the run started in, as ``cmd`` and PowerShell, which leave it
       unexpanded, need it to be: its matches are sorted, ``**`` is read as an ``includes``
       entry reads it, and a pattern matching no file is reported as such, the run exiting
       ``1``. The identity is what lets ``ddd compare`` report a rename as a rename, and what
       ``missing-id`` asks for.
   * - ``ddd schema KIND``
     - print the json schema of ``component``, ``constants``, ``dictionary``, ``project``,
       ``rasters``, ``sections``, ``types`` or ``units``, for an editor that offers completion
       inside a
       ``*.ddd.json`` file or for a validator in a ci job; ``all`` writes every schema into
       a directory; ``--plugin`` closes the ``extensions`` property of ``component`` and
       ``project`` over the named plugins' models.
   * - ``ddd sources FILE``
     - list every file the project is built out of - the description files and the modules of
       the plugins it names - for the dependency list of a build system. It reports its
       findings without letting them change its exit code. With ``--no-plugins`` it imports
       none of the plugins the project names, and leaves out a plugin named by a dotted module
       name, since locating its file imports the packages above it.
   * - ``ddd artefacts [FILE]``
     - list the artefacts ``generate`` accepts for this project: the built-in ``c`` and
       ``a2l``, and the name of every plugin it names that provides one. What each writes is
       not listed, because a plugin's file names follow from the resolved project rather than
       from the plugin alone - ``ddd generate all --dry-run`` reports those. A plugin that
       provides no backend is no artefact of its own; it is named in a note rather than left
       out in silence, which would read as the plugin having failed to load. Such a plugin is
       not idle: the block it contributes is part of the vocabulary a project's own templates
       read, and those are rendered by ``c``. With ``--plugin`` and no file it answers the same question for a
       build that has not assembled its project description yet.
   * - ``ddd lsp``
     - run the language server, speaking the Language Server Protocol on stdin and stdout,
       so an editor reports the checks while a description file is being written; see
       :doc:`editor_integration`. ``ddd lsp --no-plugins`` runs none of the plugins the
       projects name, at any read the server makes.
   * - ``ddd gui [PROJECT]``
     - preview: serve a browser interface over one project's description files, on this
       computer by default, and open the browser on it. The project opens on a graph
       of its modules - its components, and each description of it but its own whose text
       does not parse, which no reading tells from one, named by its file and drawn as not
       loaded - an arrow per pair coloured by the worst disagreement between
       them, laid out in a worker rather than on the page's own thread, falling back to
       ranks alone when the layout overflows its own stack on a chain too long for it -
       ``Laid out in ranks only: the project is too large for the full layout.`` -
       with the component table, a Units tab - listing the project's units and
       maintaining its vocabulary - a Findings tab of every finding, worst first, and a
       Compare tab asking whether the open project can replace a baseline delivery the
       reader names, one tab away. The Findings and Compare tabs list a disagreement on each
       file it concerns, as the component table counts it on each, and the line above each of
       the three tables counts it once, as ``ddd check`` and ``ddd compare`` do. A variable's
       panel shows every key its declarations
       share, says which of them they disagree about, and settles one on every declaration
       at once. Limits that no declaration states are written on the producer - on each of
       two, where two produce the variable - its readers leaving them to it as ``ddd check``
       reads them; a variable no declaration produces is refused them, since none is the one
       to state them. A declaration naming a type and one spelling what that type fixes agree,
       as ``ddd check`` reads them: the ``typename`` row disagrees only where two declarations
       name different types, and a unit of no text beside none is no disagreement. A
       ``definition-mismatch`` finding carries that settlement as a button of
       its own, one per disagreeing key, reaching every declaration that disagrees, not only the
       one the finding names. Opened on a consumer it takes the producing component's
       value; opened on the producer's own row, where the same disagreement is filed a
       second time, it sends that value outward - never a direction the reader chooses.
       That value may be silence: a producer stating no unit where its readers state
       one is settled by taking it out of all of them, from either row.
       Nothing is offered where the variable has no single producer - several components
       writing it, or none, leaves no owner to take a direction from; the variable's own
       panel, one click from the finding, still settles any value the reader chooses. A key is
       offered only where one change settles it for every declaration: never ``kind``, the one
       key no edit may carry between declarations, and not a key some declaration could neither
       take nor drop - one its named type fixes, one its kind does not allow, or the
       ``datatype``, ``conversion`` or ``typename`` its own storage is made of. Nor is a button
       the cause of a ``schema`` error that the declaration and the type it names can say, which
       no severity turns down: the writer's ``float32`` is not offered under a reader's
       enumeration, nor a unit beside a string, nor a ``float64`` under a factor of two where the
       declaration states no limits, nor a dimension taken out of a declaration naming a string
       type, because the file that writes it would not load. What takes more of the project -
       the leaves of a structure, a map's axes, a plugin's ``extensions`` - is reported by the
       next analysis, as it is for a change made by hand. The panel, whose reader chose the
       value, previews such a change all the same: a sentence above Apply names each
       declaration that would not load and why, in the words ``ddd check`` files it in, and
       Apply writes it. A component's page
       adds a declaration to its interface - a variable
       already declared, carrying the producer's keys where there is one and the
       project's own where there is not, or a new object of one of six kinds - and
       takes one away. A variable another component declares ``local`` is not offered: no
       other component may declare it in any scope, and writing the declaration would be a
       ``local-conflict``; its name typed in as a new object's all the same is refused,
       naming the component that keeps it. A component's page also holds the description
       of that component's own declaration of the variable, in the variable's panel, as a text
       field: a description is the declaration's and not a key the declarations share,
       two components describing one variable in their own words. It is planned,
       previewed, applied and undone as any key the panel writes is - one ``set`` at the
       declaration's ``description``, in its file alone - and emptying the field takes
       the key away, the default being the empty text. The panel of the project screen,
       where no component is in view, offers none. The panel says what it does not do:
       renaming the variable and changing its scope are done in its file, in the editor.
       A component's table is the rows ``GET /api/component`` answers for its file, one for each
       declaration of its interface, each worked out by the code that already answers it: its
       Shape column spells the shape - the dimensions, each as the Types tab spells a member's,
       the kind's own word for a curve, a map or an axis, ``scalar`` for a number of no
       dimensions, which is a declaration stating its own datatype or naming a scalar type - and
       its Unit column reads the unit the declaration means, its own or the one a type it names
       fixes, as its panel does. The Shape text is a button to the declaration's page wherever
       the server draws a grid of it, and plain text where it refuses one. The page shows its
       values as a grid, laid against its axes' breakpoints or plain indices and named with the
       axis on each edge, in physical or in raw by a toggle. The grid has a column for each its
       shape has, and a row for each: a breakpoint only labels its column, so the columns
       past an axis's last breakpoint are drawn unlabelled and a breakpoint past the shape
       labels none. A cell the file does not state - past the end of a short ``init``, or
       any cell of a declaration stating none - is drawn hollow, empty under a dashed
       border, its name saying it is not stated; typed into, it is planned as any cell is,
       the whole ``init`` written where the array lacks it, and the preview shows what is
       written. A scalar, a number of no dimensions, reads ``scalar`` there and opens the same page
       as a grid of one cell, its ``init``: the cell reads 3200 in raw and 800 in
       physical for ``ParameterA`` of ``examples/demo``, a value typed into it is one
       ``set`` at the declaration's own ``init`` - added, and shown as a line of the
       preview, where the file states none - and nothing is drawn of one point, nor a
       table pasted into it. The button is offered where the server's values route answers
       the declaration with a grid that has a cell to draw, and the table asks it. A
       declaration a file initialises with text, whether a number of no dimensions or a block
       of them, has no cell for a value, and nor has a declaration of no shape initialised
       with a list: the Shape column offers no button for either, for a reader of such a
       variable as for its producer. It offers none for any row while the project does not
       resolve, whether a file does not parse or a datatype is one the schema refuses, nor
       for a declaration with an ``init`` its shape cannot hold, nor for one the analysis
       dropped - a dimension naming a constant nothing declares, or a curve over an axis it
       dropped - nor for a reader of any of them. A variable produced in more than one place
       keeps its button at each producer and at a reader, and opens its page; an edit of it
       alone is refused. A grid holding a whole number the page cannot show exactly, at
       or past 2^53, still opens its page, which says why it draws none. A declaration naming
       a type is offered the page as soon as the table is read, the project's types not waited
       for: a scalar naming a scalar type reads ``scalar`` and a value block naming it keeps
       its dimensions. No button is offered either where the server refuses the grid: a
       declaration naming a structure or an external type, whose values are its members' or
       the target's, a shape of more than two dimensions, or a curve, a map or an axis naming
       a structure. A row whose shape the table cannot read has no button either, the shape being its label.
       Asked for the values of a name the project does declare and holds no grid of - a
       structured variable, whose values are its members', or an object the analysis
       dropped, or a curve over an axis it dropped - ``GET /api/values`` is refused
       ``invalid`` and says why, naming the finding that dropped it, and never that
       the project declares no such name, which it says only of a name nothing declares.
       Cells typed into are held together, each showing what was typed into it, and
       previewed as one change - in a sentence naming how many elements it sets, the first
       five of them and what each is set to, then how many more, and the producing
       file it lands in - that one Apply writes, like every other change here, and one undo
       puts back. Each cell typed is written where it stands, the rest of the file staying as
       it was, its spellings and its layout too, where the file writes its ``init`` out far
       enough to hold them; where it states one value for every cell, states none, or writes
       too short an array, the whole ``init`` is written instead - the cells typed set in it,
       every other holding the value the file states for it, or zero - and the preview shows
       it. A cell keeps the reading it was typed in: turned from physical to raw, the grid
       shows the count it sets. A cell typed back to its file's value - a ``float32``'s to the
       same float32 - drops out of the change, and a cell the page refuses holds Apply back for
       them all, named in the sentence. A plan whose edit would leave its file as it was, every
       byte the same - a table pasted over the values the file spells, a description typed as
       it stands - is no change, and is offered as none. The sentence and Apply stay at the
       foot of the window while they are offered, however tall the grid. A table copied from a
       spreadsheet is pasted anywhere in the grid to replace every value of the object at
       once - the object's own shape, or exactly one row and one column larger for the header
       pasted along with it - previewed and undone the same way, in place of any cells typed
       before it, as a cell typed after it takes the table's place. Its header is discarded
       unread, and the preview's sentence says that the first row and column pasted are taken
       for a header and not written: a table of that size is read so whatever it holds, and one
       whose header names a different axis is caught by that preview, not by the paste itself.
       One value pasted into a cell - a single cell of text, a trailing line break aside - is
       no table: it sets that cell as if typed into it, held with the cells typed before it;
       anything more, pasted into a cell or anywhere else in the grid, is a table. A paste of
       no text at all - nothing, or an image alone - changes nothing: the cell it is pasted
       into keeps what was typed there, as any text field keeps its text. A table past
       about 10,000 counts is not one ``ddd gui`` takes: one whose counts outgrow the address a
       request carries - past about 8,000 counts of five digits each - is refused as it is
       pasted, before anything is asked of the server, in a sentence naming the object and
       saying to set its values cell by cell, or in its file in an editor. Any other plan whose
       request would outgrow that address is refused the same way, naming its route.
       Every field
       of the page reads a number the same way, in decimal notation: an optional sign, digits
       with an optional fraction or a fraction alone, and an optional exponent, the white
       space around it ignored. A number written in hexadecimal, binary or octal, ``Infinity``,
       ``NaN`` and digits parted by underscores are refused in one sentence, the same in every
       field, and nothing is asked of the server for them - but a size and a dimension, which
       may name a constant, read ``Infinity`` and ``NaN`` as names, as they read any name. A
       comma is a decimal point where it cannot group thousands - after a first group of 0 or
       of more than three digits, or before anything but exactly three digits - and groups
       thousands where it cannot be a decimal point, two of them or a point after it; text
       holding both has its decimal point last, so ``1.234,5`` and ``1,234.5`` both read
       1234.5. Values read
       together - a block pasted, the cells typed into a grid, a range's two fields - read a
       comma that could be either as the others show theirs, where they all show one reading:
       ``0,5`` makes ``1,250`` beside it one and a quarter, and ``1,234,567`` makes ``1,500``
       beside it fifteen hundred. A block pasted whose values show both readings is refused,
       in a sentence saying what it mixes, and so is one whose decimal comma stands beside a
       point that is the decimal point; cells typed are each read as they are written. A comma
       that could be either, ``1,200``, is refused with the choice of what it means one press
       away where nothing else decides it, the same for a cell typed into and for a block
       pasted, and an answer given stands, whatever is typed after it. Only the grid offers
       that choice: a range's two fields, a size, a dimension, a constant's value, a section's
       alignment and a raster's event refuse such a comma in the same sentence, and a range's
       sentence names the field it is about. A boolean takes 0 and 1 alone, in physical as in
       raw. An axis whose points rise, each above the one before it - a cell the file does not
       state counting as the zero the startup code makes of it - keeps them rising where its
       storage holds every one of them: a cell typed, the cells typed together or a table
       pasted that would leave them not rising is refused, in the sentence ``init-invalid``
       reports such points in. An axis whose points do not rise, or one holding a point its
       storage does not hold, is mended a cell at a time, whatever each cell leaves. The page
       holds a number as a double, which past 2^53 no longer holds every whole number, so a
       cell of an integer datatype refuses a number past 2^53 either side of zero, however it
       is spelled, where it is typed or pasted in raw, and a fraction the double would drop
       with it; in physical it refuses a value whose raw count lies past 2^53. A float's cell
       takes every number as the double it is, but none past what its float holds, nor one
       rounding to zero in it; typed or pasted in raw into a ``float32`` cell, a number is
       planned as the float32 it rounds to, so C's ``3.4028235e38`` is FLT_MAX's own double. A
       physical value comes to its raw count exactly, worked out on
       the decimals typed and the conversion's own: a whole datatype's count is the nearest
       one, an exact half going to the even count, either side of zero, as ``round_physical``
       rounds; a float's is the float its datatype stores nearest, spelled as briefly as it
       reads back, so 0.3 at a factor of 0.1 is 3. FLT_MAX, either side of zero, is its own
       double, 3.4028234663852886e+38, planned so and shown so in raw: its briefest spelling,
       3.4028235e+38, is a double past it, which the server and ``ddd check`` refuse a
       ``float32``. A float's value is written as a float, its whole numbers too, and a
       boolean's as ``true`` or ``false``. Physical shows a whole datatype's raw count as the
       exact product, the count times the factor plus the offset, and a float's as the shortest
       decimal whose plan comes to that same float - a ``float32``'s being the float32 its
       file's number rounds to, which raw shows the same way, so a ``float32`` its file spells
       ``0.10000000149011612`` reads 0.1 - never cut at twelve significant digits and never
       with the tail of the double arithmetic: 255 counts of 0.03 read 7.65, and a float64 of
       1234567890123 reads so. A grid
       holding a whole number
       past 2^53, among its values or its axis's breakpoints, or one at 2^53 in a ``uint64``
       or ``sint64``, says it cannot show it rather than draw another number. A ``uint64`` or
       ``sint64`` value that large is set in the file; from the page neither takes a whole
       number at 2^53 or past it, as a value or as a limit, however it is written - the server
       refuses a bound at or past 2^53 for either, written in digits or as a float. The two
       fields a variable's or a type's range is typed into show a bound past 2^53 in its file's
       own digits, and read a bound as a cell of the datatype the declarations state reads a
       number: a float's as the double it is, written as a float, and any other's refused past
       2^53 however it is spelled, and wherever the double would send another number than the
       one typed. A bound is sent in the digits it was typed in, ``1e3`` as ``1e3`` and
       ``12.50`` as ``12.50``, a float's given a point where it was typed whole. Under
       the grid, the object's values are drawn as a picture too: a marker at each point
       and a line joining them where a row holds more than one, laid against its axis's
       own breakpoints - unevenly spaced, exactly as those breakpoints are - or over
       plain indices where it has no axis, or one stating fewer breakpoints than the shape
       has columns, its ticks then reading the indices too, and no axis named under them,
       with its declared limits ruled across it wherever they fall inside the drawn range. It
       follows the same toggle, offers no control of its own, changes nothing, and is drawn
       under a read-only grid exactly as under a writable one. It
       draws what the file states, as the cells do: a scalar's one value draws none, and
       nor does a grid whose file states nothing, every cell of it hollow.
       The toggle always rescales to its own range: for a positive conversion the same
       numbers in a different unit draw the very same picture, only the readings along
       its edges changing; a negative one - legal here - mirrors the curve instead of
       leaving it alone. A Types tab lists the types the project declares, with
       what each fixes and what names it;
       what a scalar type fixes is changed there, and renaming a type rewrites every
       declaration and member naming it in one edit, but an external type is refused,
       its name being the one the header defining it spells. A value the type's entry
       would not load with - a datatype that is none, a maximum below its minimum, a
       factor of 0 - is refused there before it is planned, in the words ``ddd check``
       files it in, since a types file that does not load takes every type it declares
       with it. A type saved since the analysis, and still json, is answered as it is saved until
       the next analysis files what is wrong with it: a member without its ``name``, or whose
       ``bits`` is no integer, is listed with the keys that read and the others empty, and an
       external's header that is no text is none, where the panel would otherwise be an internal
       error. A type ``ddd check`` refuses already is not refused again for it: a change
       that leaves that refusal as it was is planned, the value a row holds among them,
       and so is one that mends it. A type a second file declares again is the first's, as
       a repeated entry of a shared file is: the repetition is listed on its panel and
       counted on its row at both places it is filed.
       Every change is written into the files in their own layout and checked
       the way ``ddd check`` checks them. A change is refused as a whole, every file
       left as it was, where a file it changes was saved from elsewhere since it was
       planned - all but a save landing in the instant between the last look at the file
       and its rename, which is still written over - or is read-only, on every system
       alike, and where a file cannot be written the ones already written are put back,
       the sentence naming any that cannot be. Each file's new bytes are synced to the disk
       before they are renamed onto it, where the file system has a sync to offer, so that
       on a journaling file system a power cut leaves a file as it was or as the change
       made it, and not empty. A refusal is what a change is made all at once against: a server
       stopped while it writes, by a closed terminal or a ``kill``, can leave some of
       the files renamed as the change made them, the others as they were and, beside
       them, the ``.ddd-staging`` files it was writing, and the next ``ddd gui`` has
       nothing of it to undo. A change applied here can be undone while the server
       runs, from a button beside the project's name naming what it would put back:
       the files are shown first, the lines on request, and a file that changed on
       disk since is named and left alone: that change can no longer be put back, so it
       leaves the list, and the one before it is offered in its place. A change whose
       file cannot be read or written stays, to be put back once it can be. The list of
       what can be undone lives in the running server and ends with it.
       The Compare tab's baseline is a dumped dictionary, or a project or component
       description, at a path under the directory ``ddd gui`` was started in, refused, and
       told why, when it is outside that directory, unreadable, not valid json, a
       description or a dictionary this DDD could not read, or json that is neither. Its
       verdict is the one ``ddd compare`` exits on, and the project's own errors count in it
       as the baseline's and the comparison's do, so that a project the Findings tab shows
       errors on cannot replace a baseline; the answer says how many errors the project has of
       its own. While ``plugin-changed`` stands as an error, as it does by default, it is one of
       them, so the verdict is a refusal until the server is restarted or the plugin's file holds
       the bytes it was imported from again, where ``ddd compare``, which imports every plugin
       afresh, never files it. A finding that names a place in
       this project leads there, as on the Findings tab: a plugin's comparison rule files at
       the declaration it is about. The comparison's own findings name the whole delivery
       rather than a place in one file, and the baseline's own, marked ``in the baseline:``,
       name a place in the baseline's files rather than in this project's - for those the
       panel says so rather than offering to go anywhere. The renames the comparison finds
       are drawn here as a
       table, exactly what ``ddd compare --renames`` would write to a file, and are not
       written from this tab.
       A Shared files tab lists what the project declares in its shared files: every constant,
       from a constants file or a component's own list, every memory section, declared in a
       sections file and nowhere else, and every measurement raster, declared in a rasters file
       and nowhere else. A row says which vocabulary an entry belongs to, what it states - a
       constant its value, a section the access the running software has to it and the alignment
       it guarantees, a raster its event and its cycle, stated together as ``event 1, 10ms`` or
       as ``event 2`` alone where it states none - and what names it. What an entry states is
       changed there: a constant's value and its description, a section's access, its alignment
       and its description, a raster's event, its cycle and its description. Renaming one
       rewrites every place naming it in one edit - for a constant every shape spelling it
       and its word in every ``condition`` spelling it; for a section its own entry and
       every definition placing data in it; for a raster its own entry, every definition
       measured in it and a component's own default naming it for everything it produces -
       since a rename reaching the entry alone would leave those definitions, or that
       default, naming a section or a raster nothing declares. A section's
       name is judged as the linker string it is rather than as a c identifier, which is why a
       leading dot is an ordinary spelling; a name outside the letters, digits, ``.``, ``_`` and
       ``$`` that spelling allows is refused, being one whose file would then not load, and so
       is a name the project already declares as a section, for a rename and for a new entry
       alike, because each entry carries its own access and alignment and merging two would move
       data into memory with different properties. A raster's name is judged as the short name
       of an XCP event it is, rather than as a c identifier either: a name outside the printable
       ASCII, with no space, that a short name allows, or one longer than the eight characters
       the a2l field holds, is refused, being one whose file would then not load, and so is a
       name the project already declares as a raster - ``'10ms' is already a raster this project
       declares`` - for a rename and for a new entry alike, because each entry carries its own
       event and cycle and merging two would sample one signal on another's channel. One of the
       three is declared there too, writing ``constants.ddd.json``, ``sections.ddd.json`` or
       ``rasters.ddd.json`` beside the project description and adding it to ``includes`` where
       the project has no file of that kind - refused instead of written while a file the
       project includes could not be read at all, since one of those may be the file the new one
       would be a second of. A section is declared with both an access and an alignment, the
       format defaulting neither: an entry missing one is an entry whose file would not load.
       What each may say is the model's rule rather than the interface's, and a refusal names it
       - the access is one of two words, the alignment a power of two written as a whole number.
       A raster is declared with an event alone, the format defaulting its cycle and its
       description both: a raster whose cycle is left unstated is not cyclic - crank
       synchronous, on change, on demand - a real kind of raster and not an omission. A refusal
       names what either may say - the event a channel number from 0 to 65535 written without a
       decimal point, the cycle a count of 1 to 255 times a decade from 1ns to 1s written as one
       string. Making a raster that is already declared acyclic is not something the tab does:
       a raster states no cycle by leaving the key out of its entry, and an emptied Cycle field
       asks for the empty string instead, which is no period and is refused as one. An event
       another raster already states is refused too, naming which
       one - ``event 1 is already claimed by raster '10ms'`` - whether it is being declared or
       changed: an event is a property of the target's XCP configuration, distinct across the
       project, so not free for a second raster to claim. Removing one is refused while anything
       still names it - a shape or a ``condition`` spelling it, for a constant; a
       definition placing data there, for a section; a definition measured in it or a
       component's own default naming it, for a raster, its own refusal counting every
       shape rather than naming one: ``2 shapes name 10ms, so it cannot be removed.``
       The last one a file declares is removed like any other, leaving a file that
       declares nothing, which loads and is reported as ``empty-vocabulary``; the last constant
       a component declares takes the component's ``constants`` key with it, since a component
       that publishes none leaves the key out. A constant value no shape can use is reported
       there by ``dimension-value`` rather than refused: the interface does not invent a rule
       the format itself does not have. A finding
       naming a constant, a section or a raster leads to the tab, a name no file declares
       landing on the form that declares it. An entry repeating a name declared before it,
       which the analysis leaves out, is that name's: the repetition, filed at the entry and
       again at the first, is listed on that name's panel and counted on its row at both, as
       the Units tab lists a unit listed twice.
       A file an ``includes`` entry names by a plain path that no file answers is listed in
       ``State.files`` as a file of no kind that did not load, and the description holding the
       entry, which parsed and matched its shape, as one that did: a refusal naming the files that
       did not load names the missing file, never the description, and the finding stays filed
       at the entry, in the description. An entry that is a pattern naming several files does not
       say which of them could not be read, and its error stays the description's.
       A Files tab lists the root project's own ``includes``, one row per entry in the
       description's own order - a pattern's own row followed immediately by every file it
       matched, indented beneath it - each named as the description spells it, or, for one
       of a pattern's files, by its path relative to the project's own directory, or by its
       base name where it lies outside that directory. A row's Kind is read off the same
       ``State.files`` every other tab reads, and its Findings column counts what is filed
       on its file there, and on an entry's own row what is filed on the entry itself as
       well: a pattern's own row adds up every file it matched, and a row naming nothing
       has only its entry's. Its State is read off ``State.files`` where the row's file is
       there - blank for a file that loaded, ``did not load`` for one that did not - and off
       the entry where it is not: blank for a pattern's own row, ``names no file`` for an
       entry naming nothing at all, a plain path to no file or a pattern matching none, and
       ``not read by the last analysis`` for a file an entry names that the revision the
       page holds has not read. Among the causes of that last: the root's own schema failing
       before its includes are read, a plugin's model raising while the project is read, a
       pattern matching a file created since, or an entry the description gained since: the
       row a New file or an Add makes is drawn once the edit answers, from the plan applied,
       before the tab's own next list of its entries carries it, and reads ``not read by the
       last analysis`` until the analysis after it, which is what the next list of entries
       then reads instead. The rows of the entries a Remove takes out go the same way, once
       the edit answers and before the next list of entries leaves them out too; a pattern
       keeping the file in keeps its own row, and the file's beneath it. New file, Add a
       file and Remove are its three actions, the first two above the table and the third
       opened by selecting a row. New file takes a
       kind - ``component``, ``types``, ``units``, ``constants``, ``sections`` or
       ``rasters``, offered as ``GET /api/files`` sends the list, the page keeping no copy of
       its own - and a name, creating the file beside the project description, written in the
       newline and the indentation the description is written in, and adding it
       to the includes in the same edit: a vocabulary file declares nothing and a component
       takes a second name of its own, while a units file is the exception, listing every
       unit the project states where no file of its tree is a units file already, so the one
       click cannot fail a passing project with ``unknown-unit`` at once, and created empty
       where a sub-project's own units file has opted the whole tree in already. Add a file
       takes a path, written from the project description's own directory or absolute,
       appended to the includes with ``/`` for every separator and relative to that
       directory, since an entry naming a file absolutely or with a backslash names it on one
       machine only, and previews the errors the analysis
       counts it bringing rather than refusing for them: it informs rather than refuses.
       Remove offers to take every entry of the selected row's own key out of the includes -
       the files stay on disk - refused where the analysis counts an error more at some place
       than the project has there now, naming the first and how many. Both count place by
       place, so an error that takes the place of another of its check at a place within a
       file is not counted: Add's preview can leave it out, and a removal can let it through,
       but never in a project with no errors. On a whole file, or on no place at all, the two
       are told apart by their words as well, and such an error is counted. An allowed
       removal a pattern still keeps in the project all the same says so, naming the pattern.
       Each is refused in the server's own words. New file: a kind it does not create - ``no
       file of kind 'project' can be created here; the kinds that
       can are component, types, units, constants, sections and rasters``; a name outside
       what a file may be called - ``'a.b' cannot name a new file: a name is one or more
       of the letters a to z and A to Z, the digits 0 to 9, '_' and '-', and .ddd.json is
       added to it``; a file of that name there already, naming both - ``units.ddd.json
       is there already, beside project.ddd.json``; a component with no second name - ``a
       new component needs a name, besides its file's``; one no c identifier - ``'2Motor'
       cannot name a component, not being a usable c identifier``; one c or a generated
       header reserves - ``'int' cannot name a component, being reserved by c or by a
       header DDD generates``; one holding a double underscore, which DDD keeps for itself -
       ``'Pump__x' cannot name a component, holding a double underscore, which DDD keeps for
       the names it generates``; one whose header would take the place of the C library's -
       ``'Signal' cannot name a component: its header, Signal.h, would take the place of the C
       library's <signal.h>, wherever a generated header comes first on the include path or the
       file system compares without regard to case`` - or of the header an external type of the
       project is included from, where the project loaded - ``'driver' cannot name a component:
       its header, driver.h, would take the place of driver.h, the header the external type
       'Drv_t' is included from``; one Windows keeps for a device - ``'Con' cannot name a
       component: Windows reads the name as the device CON, which it would open instead of the
       header's file``; and one taken already, naming the component that has it
       - ``this project has a component called 'Pump' already`` - or naming it and the
       case-folded spelling offered - ``this project has a component called 'Pump' already,
       and 'pump' differs from it only in upper and lower case, so the two would ask for
       the same generated header``. A first units file is refused too, where a file of the
       project did not load - ``b.ddd.json did not load, so a first units file could not
       list every unit in use``. Add a file: a path lying outside what ``ddd gui`` serves,
       naming the path and the directories served - ``../outside.ddd.json lies outside
       what ddd gui serves, /home/you/project; start it in a directory holding this file
       to add it here``; one naming no file - ``missing.ddd.json names no file; a file not
       there yet is created, not added``; the project's own description - ``p.ddd.json is
       this project's own description, which it cannot include``; on Windows, a file on
       another drive than the description, which no entry can name - ``D:/x/b.ddd.json is on
       another drive than p.ddd.json, so no entry can name it``; a file the project has
       already, naming the entry - ``./a.ddd.json is part of this project already, as the
       entry 'a.ddd.json'`` - or naming the pattern that brings it in - ``lib/l.ddd.json is
       part of this project already: the pattern 'lib/*.ddd.json' brings it in``; a python
       file - ``tool.py is a python file, which a project names among its plugins rather
       than its includes``; and one no kind the loader recognises at all - ``notes.json
       is no kind of file a project includes: it cannot be read as json, or its top level
       holds none of project, component, types, units, sections, constants and rasters``.
       Remove: a file only a pattern brings in, naming it - ``a.ddd.json has no entry of
       its own: the pattern 'lib/*.ddd.json' brings it in, and only the whole pattern
       can be removed``; a path no entry or pattern reaches - ``no entry of p.ddd.json's
       includes names other.ddd.json, and none of its patterns matches it``; and, where
       the analysis counts more errors at their places without it, naming the first and
       how many - ``removing constants.ddd.json would leave one error more than the
       project has now at its place, in pump.ddd.json: 'PressureTrend' is dimensioned by
       'TREND_SAMPLES', which is not a constant any file of this project declares`` for
       one, and, for several, ``removing sections.ddd.json would leave 3 errors more than
       the project has now at their places, the first in pump.ddd.json: 'PumpSpeed' is
       placed in '.fast_ram', which is not a section any file of this project declares``.
       Adding and removing alike are refused ``stale`` sooner than judged where a file
       changed since the project was analysed, naming every one changed - ``pump.ddd.json,
       rasters.ddd.json changed since the project was analysed, so the change cannot be
       judged until the project is analysed again`` - or a pattern reaches a file created
       since, naming every one that appeared - ``new.ddd.json appeared since the project was
       analysed, so the change cannot be judged until the project is analysed again`` - and
       are allowed unjudged instead of refused, with the same reason stated rather than a
       verdict, where the project's own last analysis did not run to its end at all - ``not every
       analysis of this project ran to its end, so what removing lib/b.ddd.json leaves
       cannot be judged``, adding answered the same way about what it would bring.
       What the page reads and writes is bounded by the directory ``ddd gui`` was started in,
       and by the project's own where a project elsewhere was named on the command line. A file
       the project includes from outside those is read by ``ddd check`` like any other and named
       by the findings on it, but is not opened, edited or drawn into a preview here: the
       refusal names the directories served, and starting ``ddd gui`` in one that holds them all
       opens them together.
       A project a build generates is changed in its components alone. Without ``PROJECT``,
       ``ddd_generate()`` writes the project description into its output directory, beside the
       ``ddd-build.json`` naming it, out of what ``ddd_add_component()`` registers on what the
       image links, and writes it again at every configure: an entry added or taken out here
       would be undone then, and a file created beside it would no longer be included, and be
       deleted with the build tree. So nothing under that build tree is written - the nearest
       directory at or above the record holding a ``CMakeCache.txt``, or the output directory
       alone where none does, or where that cache's source tree lies under it, as an in-source
       build's does. New file, Add a file, Remove, adopting a unit vocabulary, a first
       constants, sections or rasters file, and any change of a file lying under the tree are
       each refused, in the server's own words - ``Fw.ddd.json is generated by the build of fw
       at every configure, so which files belong to it is ddd_add_component's to say, and
       nothing under /home/you/project/build is written from here`` - the first file lying under
       the tree named instead where the change leaves the description alone - ``gen.ddd.json
       lies under /home/you/project/build, where Fw.ddd.json is generated by the build of fw at
       every configure: which files belong to it is ddd_add_component's to say, and nothing
       there is written from here`` - and a new file offered in the source tree instead, beside
       the first description the build collects from it that ``ddd gui`` serves and that has a
       ``CMakeLists.txt`` beside it, with the line that registers it there: ``; create
       newcomp.ddd.json beside /home/you/project/src/pump/pump.ddd.json instead, and add
       ddd_add_component(<target> JSON newcomp.ddd.json) to the CMakeLists.txt there, replacing
       <target> with your component's target`` - and an existing description added with Add a
       file offered the same line, in the ``CMakeLists.txt`` beside it, where it lies outside
       the build tree: ``; add ddd_add_component(<target> JSON spare.ddd.json) to the
       CMakeLists.txt beside /home/you/project/src/spare/spare.ddd.json instead, replacing
       <target> with your component's target``. The record beside the description is what says
       so, read for the project it names whatever its format and its severities, and whether or
       not ``-b`` names the build directory. A project given to ``ddd_generate()`` with
       ``PROJECT`` is edited as any other where its record says so, ``"origin": "given"``, whether
       the record lies in the build tree or, where ``OUTPUT_DIRECTORY`` is the description's own
       directory, beside it. Any other record beside a description makes it a generated one,
       one without the key included, as every record is that a module wrote before the key
       existed: a project given with such a record beside it stays refused until the build is
       configured again, and the module writes the key. A record there that does not read as
       one, a write of it cut short among them, says nothing either way, and the description is
       refused until the record reads, the refusal naming it - ``Fw.ddd.json may be generated
       by a build: the build record beside it, /home/you/project/build/ddd/fw/ddd-build.json,
       does not read as one, so nothing under /home/you/project/build is written from here
       until it does``.
       A pattern of ``includes`` is watched in each directory it expands in, and a ``**``
       expands in every directory it walks, hidden ones among them: at a project's root, as in
       ``**/*.ddd.json``, it watches the checkout's ``.git``, its ``node_modules`` and its build
       trees, so committing, checking out, installing a package or building there asks for an
       analysis - no plan or edit is refused for it - and every directory under that root is
       looked at each time the server looks for changes on disk, as each file an analysis
       reads is.
       A plugin named by its path that changed since the server imported it is reported with
       ``plugin-changed`` on its file, an error by default: a module is imported once per
       process, so the server goes on running the old code until it is restarted. A module a
       plugin imports is not watched, and a plugin named as a module is not compared, so editing
       either takes a restart unsaid.
       Large projects stay responsive. An edit is answered once its files are written, before
       it is analysed, and the change shows where it was made; its findings follow once the
       project has been analysed again, the heading saying ``Updating the findings…`` until
       then, and every panel listing findings saying so too, in its own place. A request
       answered while an analysis runs shares one interpreter with it. Measured on a
       developer's desktop over a generated project of 100,000 declarations, each asked
       halfway through an analysis: the state of a revision just analysed was answered in
       0.19 to 0.61 s, while the Files tab, which lists every file its patterns reach on disk
       at each request, and the panel of a unit every component states, which reads each file
       stating it, each took about two seconds; and an analysis took 5.1 to 6.0 s beside a
       page of findings asked every tenth of a second, as scrolling the Findings tab asks
       them, against 3.8 to 4.5 s alone. Asked the same way on the same desktop, over
       generated projects of 100,000 declarations in the mixed, large and many shapes, clean
       and findings-heavy, each held in memory, a variable's plan was answered in 43 to 493 ms,
       within the second a panel has, and an edit in 121 to 940 ms, past the half second an
       Apply has to show its change in four of the seven runs, at 540 to 940 ms, and in one run
       at 35,000 declarations, at 547 ms. A plan stays well within a second where the file it
       changes is large, the lines it shows read off the places its edit replaces rather than
       found by comparing the whole file: with no analysis running, the plan of a variable
       declared in one or two of a generated project's largest components took 34 to 72 ms at
       35,000 declarations, each component holding 1,168 of them over 16,359 to 16,943 lines,
       and 97 to 213 ms at 100,000, each holding 3,334 over 46,683 to 48,350 lines. A change
       reaching every component takes longer: renaming the unit stated in the most files took
       1.2 to 1.3 s to plan at 35,000 declarations and 3.5 to 4.1 s at 100,000, and 2.2 to
       2.4 s and 6.6 to 7.3 s to apply, the project held in memory, where no write waits for a
       disk.
       The server stopping is reported only once an ask that failed outright - its connection
       refused or reset, never a slow answer alone, which nothing here times out - is asked
       again and fails the same way, not after the first failure by itself.
       A plan that would change a file an edit wrote since the revision it is judged
       against was analysed is refused until that edit's own analysis has landed, naming
       the file - ``an edit that wrote pump.ddd.json has not been analysed yet, so this
       change can be planned once it has`` - and so is a plan refused for a place that
       moved, below, where it reads a file such an edit wrote, whichever file the place is
       in, rather than refused ``stale``. Renaming, describing or taking out a unit,
       changing or renaming a type, changing, renaming or taking out a constant, a section
       or a raster, setting an object's values, reading a variable into a component and
       describing a declaration are refused ``stale`` where a file no longer holds, at a
       place the plan points at, what the analysis found there - the file saved from
       elsewhere since, an entry or a declaration put in above or taken out - until the
       project is analysed again, naming
       the file - ``units.ddd.json changed since the project was analysed, so renaming
       'rpm' cannot be planned until the project is analysed again`` - rather than made
       where another now stands. While a file of the project did not load, a plan that
       renames a type, a constant, a section, a raster or a unit, takes out a constant,
       a section, a raster, a unit or a declaration, or settles a key on every
       declaration of a variable, is refused ``unreadable``, naming each file that did
       not, two of one name by as much of their paths as tells them apart - ``b.ddd.json
       did not load, so renaming 'Speed_t' could not reach every place that names it`` -
       rather than made over the files that did, which would leave the
       old name in the one that did not, or take out what it still names. So is a plan that
       declares an object, or reads a variable, as an output or a local, which a file that
       did not load may produce or declare already; and one that writes into the file that
       did not load, whatever its scope, is refused naming that file alone - ``b.ddd.json did
       not load, so what it declares is unknown and nothing can be declared in it``. One that
       declares or reads an input into a file that loaded is answered. A plan for a name only
       such a file declares says what its panel says, that no file that loaded declares it
       and which did not load, and not that no file declares it. Opening a project answers at
       once with its name, read from its description as it stands and kept in the heading until
       another project is opened, in that page or another: the server has one project open at a
       time, and every page names the new one from then on, by its description's file until the
       server has said its name; until the first analysis lands, ``Analysing the project…``
       stands where the tab's own content goes, and nothing does once one has failed or ``ddd
       gui`` has stopped, which a banner under the masthead says, and every answer needing a
       revision is refused, in the same words - ``the open project has not been analysed yet``.
       An analysis that raises - a plugin failing while the project is read, say - is printed
       in the terminal ``ddd gui`` runs in, ``ddd gui: analysing the project failed:`` and its
       reason, and the state the page reads carries the same reason until an analysis succeeds:
       the revision before it stands meanwhile, or none, and the next poll asks for another
       analysis. A panel's own plan request goes out at once the first time a field asks for
       one; typed text asks again only after a pause in the reader's typing; a pick from a
       list, or Enter, always goes out at once, first time or later. The Findings tab asks for
       its findings a page at a time as the reader scrolls it, rather than every one at once,
       and every long table - the component table, the Types, Units, Shared files, Files and
       Compare tabs' own, a component's own declarations, a unit's own places and a variable's
       keys - draws only the rows in view, in a box of its own. The component table, a
       component's own declarations, a unit's own places and the Findings tab each take a
       filter, which leaves the rows holding the text typed, whatever its case - a component by
       its name or its file, a declaration by its name, a place by its name or its file's, and
       a finding, asked of the server, by its check, its words or its file's name as the File
       column draws it - by its own name, and by as much of its path as tells it apart from
       another file of that name - and says how many rows it leaves of how many. A text that is
       a whole name the File column draws leaves that file's findings, and of every other file
       only those whose check or words hold it, where part of a name is found wherever it
       stands. The Findings tab's File column, a plan's consequence and the lines a change
       prints name two files of one name in different folders by as much of their paths as
       tells them apart. The masthead goes to a variable by a part of its name, listing at most
       fifty of the names holding it, and opens its panel on the page of the component
       producing it, or of the first declaring it where none does.
       A build record this DDD cannot use - written by a newer DDD, or naming a check this one
       has not got - applies its severities to no analysis: the start page lists it with its
       reason, as the language server logs one, the state the page reads carries it beside the
       open project's revision, and the terminal is told of it once, and again whenever its
       reason changes - ``ddd gui: /home/you/project/build/ddd/fw/ddd-build.json: written in
       format 3 by a newer DDD, and this one understands up to format 2; this record is
       ignored, so its severities apply to no analysis``.
       Every page of the open project, a component's among them, says under its masthead why
       the last analysis failed, and, while ``ddd gui`` runs, that it tries again about every
       second until one succeeds; the files that did not load, each named as a refusal names it
       and leading to the Findings tab filtered by the name its File column draws it by, where
       the finding saying why is listed - past four, three of them and a count of the rest,
       which leads to the Files tab; and each build record this DDD cannot use, by its path
       from the project's directory, with its reason.
       While a file did not load, the Graph's line on a project with no dictionary names it as
       the cause.
       ``-b DIR`` names a build directory as for ``ddd lsp``, ``--host 0.0.0.0``
       listens beyond this computer for a container, ``--port N`` fixes the port and
       ``--no-browser`` only prints the address. ``--host`` takes that address, the
       default ``127.0.0.1`` or a name resolving to either, and refuses any other. It
       serves until interrupted, and its options are not yet part of the stable interface.
   * - ``ddd build-info FILE -o FILE``
     - record which project description a build runs DDD on, whether it was given to the build
       (``--origin given``, written into the record, which is then format 2) or collected by it
       (``collected``, the default, with no such key), and under which
       severity policy, the ``ddd-build.json`` the language server and ``ddd gui`` read;
       ``ddd_generate()`` calls it at configure time, so a hand-rolled build is the only caller
       that needs it directly.
   * - ``ddd checks``
     - list every check with its identifier, its default severity, whether it can be relaxed
       (``(fixed)`` if not), whether it needs every component of a project (``(project)``)
       and whether it grades a delivery comparison rather than one project (``(comparison)``);
       ``--plugin`` lists a named plugin's own checks after the built-in ones.
   * - ``ddd cmake-dir``
     - print the directory holding ``Ddd.cmake``, so that a ``CMakeLists.txt`` finds the
       integration module of the installation it is actually using.
   * - ``ddd templates-dir``
     - print the directory holding the example c templates, to copy into a project as a
       starting point for its own. They are an example and not a default: no run of
       ``generate`` falls back to them.
   * - ``ddd tool from-elf IMAGE SYMBOL...``
     - print, as json, the declarations of the C variables a linked ELF image's DWARF
       describes - by name, by glob, or narrowed to a unit as ``UNIT:NAME`` - checked by DDD
       itself before they are printed. No conversion is printed for what is not an enum, since
       an image does not say that raw is physical; ``--identity-conversions`` writes the identity
       on the author's word. :doc:`toolbox` is the guide.

``FILE`` is a project description or a single component description in every command that
takes one. A component checks, lists and dumps on its own - with ``--standalone`` holding
back the checks that need the rest of the project - which is what lets a supplier verify a
component long before an integrator ever sees it. With ``--baseline`` the gate compares that
component with its predecessor, and what it can know is what one file shows: an output a
component drops, renames, puts under a new condition or turns ``volatile`` fails that gate,
whoever reads it, and the limits of a measurement it widens are warned of, while an input it
stops reading does not fail it. That holds when the baseline is the component file itself; an archived dump
of a component carries no mark of how it was read, and :doc:`comparing_deliveries` says what
that costs.
``ddd generate`` takes no ``--standalone``: generating from a component is generating the c
and the a2l of a project of one, and the inputs nobody produces there are errors that stop
the run. A supplier who wants the files anyway asks for them with ``--force``, which the errors of
the analysis allow and those of reading or validating a file do not, or silences the checks it has
decided about with ``-W``.

The ``-t`` of the c-rendering artefacts has no default at all: an invocation that renders c
without it is refused rather than falling back to templates of DDD's own.

.. code-block:: text

   $ ddd generate all examples/demo/demo.ddd.json -o build/gen
   ddd: the c sources are part of this run, so -t/--template-dir is required

A default would have to be somebody's house style, and a project that inherited one without
choosing it would find out which one only by reading the generated code; :doc:`templates`
makes that case at length. The a2l is the opposite case, since its structure is ASAM's rather
than the project's: the a2l backend is internal and there is no template directory to give
it - which is why ``ddd generate a2l``, the run a build repeats after linking to fill the
addresses in, does not even accept one.

``cmake-dir`` and ``templates-dir`` exist for a related reason. Neither the cmake module nor
the example templates have a fixed path once DDD is installed - a wheel, an editable install
and a source checkout put them in three different places - so a project asks the tool it is
actually running where they are instead of hard-coding a guess:

.. code-block:: text

   $ ddd templates-dir
   /home/you/ddd/examples/templates

How a ``CMakeLists.txt`` finds the module with ``cmake-dir``, and what it does with a template
directory, is in :doc:`build_integration`.

Severity options
----------------

``check``, ``compare``, ``generate``, ``list`` and ``dump`` all reach the same analysis, so
they all take the same two options for deciding how loud a finding is: ``-W CHECK=SEVERITY``
(repeatable, also spelled ``--severity``) sets one check to ``error``, ``warning``, ``info``
or ``ignore``, and ``--strict`` reports every warning as an error.

The reason the policy lives on the command line rather than in the description files is that
the same finding means different things in different places. A component checked on its own
has no counterpart: the components producing its inputs are by definition not part of the
file, nobody reads its outputs yet, and the types, units, sections, constants and rasters it
names are declared in files it was not handed - so the checks that need the rest of the
project have to be held back, while everything DDD can decide from the file alone still
applies. That is what ``--standalone`` does on ``check``, ``list`` and ``dump``, in one option
rather than in a list of ``-W`` a build has to keep in step with the registry;
:doc:`consistency_checks` names the checks it covers, and an explicit ``-W`` on the same run
still wins over it.

.. code-block:: text

   $ ddd check examples/demo/components/controller.ddd.json
   examples/demo/components/controller.ddd.json#component.interface[0]: error[missing-producer]: 'ValueA' is read by component 'Controller' but no component declares it as output
   examples/demo/components/controller.ddd.json#component.interface[1]: error[missing-producer]: 'ValueB' is read by component 'Controller' but no component declares it as output
   examples/demo/components/controller.ddd.json#component.interface[2]: warning[unused-output]: 'ValueE' is written by component 'Controller' but declared as input by nobody
   examples/demo/components/controller.ddd.json#component.interface[3]: warning[unused-output]: 'ValueF' is written by component 'Controller' but declared as input by nobody
   examples/demo/components/controller.ddd.json#component.interface[4]: warning[unused-output]: 'StateA' is written by component 'Controller' but declared as input by nobody
   examples/demo/components/controller.ddd.json#component.interface[5]: warning[unused-output]: 'StateName' is written by component 'Controller' but declared as input by nobody
   examples/demo/components/controller.ddd.json#component.interface[6]: warning[unused-output]: 'ValueG' is written by component 'Controller' but declared as input by nobody
   examples/demo/components/controller.ddd.json#component.interface[10]: warning[unused-output]: 'AxisA' is written by component 'Controller' but declared as input by nobody
   2 errors, 6 warnings

   $ ddd check examples/demo/components/controller.ddd.json --standalone
   ok: 14 variables in 1 component are consistent

A check identifier or a severity that DDD does not know is a usage error rather than a silent
no-op, because the opposite behaviour would let a typo in a ci script disable a check for
years without anybody noticing:

.. code-block:: text

   $ ddd check examples/demo/demo.ddd.json -W no-such-check=ignore
   ddd: unknown check 'no-such-check'

   $ ddd check examples/demo/demo.ddd.json -W unused-output=nope
   ddd: unknown severity 'nope' for check 'unused-output', expected one of error, warning, info, ignore

Both exit with ``2``. Eight checks cannot be relaxed at all - ``file-not-found``,
``json-syntax``, ``file-kind``, ``schema``, ``include-cycle``, ``include-depth``,
``plugin-not-found`` and
``plugin-invalid`` - because a file that cannot be read has nothing further to say, a
project cannot be interpreted without the plugins it names, or an include tree DDD refuses
to follow stays unread whatever the finding is reported as - and a run that carried on
regardless would report the absence of findings about a project it never saw. ``ddd checks``
marks those ``(fixed)``, and an attempt to override one is refused rather than ignored:

.. code-block:: text

   $ ddd check examples/demo/demo.ddd.json -W schema=ignore
   ddd: the severity of check 'schema' cannot be changed

``--strict`` is the other end of the same dial: it turns every warning into an error, which is
what a delivery build wants, while the daily build of the same project stays readable. The
full list of checks, with the reasoning behind each default severity, is in
:doc:`consistency_checks`.

The sources of a project
------------------------

A project description does not name its components on the command line; it pulls them in
through ``includes``, possibly through wildcards, and possibly through further project files.
A build system that made the generated code depend on the project file alone would therefore
be wrong in the ordinary case: editing a component would change nothing the build can see, and
the image would happily link yesterday's globals and ship yesterday's a2l.

``ddd sources`` closes that gap. It prints one absolute path per line: the project file
itself, every description it includes however deeply, and the module of every
:doc:`plugin <plugins>` those files name, since a plugin decides what the generation writes
as much as a description does. A plugin that is a package is listed by every ``.py`` file of
it, and one named by a ``.py`` path is listed whether or not it imports, as a missing include
is; one named as a module, by the file the finder locates for it. The demo names none, so its
listing is descriptions alone:

.. code-block:: text

   $ ddd sources examples/demo/demo.ddd.json
   /home/you/ddd/examples/demo/components/controller.ddd.json
   /home/you/ddd/examples/demo/components/sensor_hub.ddd.json
   /home/you/ddd/examples/demo/components/user_interface.ddd.json
   /home/you/ddd/examples/demo/demo.ddd.json
   /home/you/ddd/examples/demo/subsystems/logging/event_logger.ddd.json
   /home/you/ddd/examples/demo/subsystems/logging/logging.ddd.json

The paths are absolute and always written with forward slashes, on Windows as well, so the
list can be pasted into a makefile, a ninja file or a cmake dependency list without being
translated first, and a file reached over two different include paths appears once.

The command is deliberately more tolerant than the others: a project whose interfaces disagree
still has a well defined set of source files, and a build system asking what to watch deserves
an answer even while the project does not check out. Only a file that cannot be read at all is
fatal. Tolerant is not silent: a finding the load turned up - a missing include, a plugin that
does not import, a plugin whose model raises (``plugin-invalid``, where the other commands
stop with exit ``2``) - is reported on stderr after the listing, so a configure step hears
about it from the run that found it rather than from whichever DDD command the build runs
next. ``-W CHECK=SEVERITY`` and ``--strict`` mean here what they mean on ``check``: they grade
what is reported, so a check the build relaxed is not reported, and they change neither the
listing nor the exit code. This is what ``cmake/Ddd.cmake`` uses to make a hand written
project description watch its own components, described in :doc:`build_integration`, which
passes it the ``SEVERITY`` and ``STRICT`` of the call and prints that stderr as a warning of
the configure.

With ``--format json`` the same list arrives as the ``sources`` array of a json document, next
to the diagnostics and their summary, exactly as the other commands report them.

Reference
---------

The reference below is generated from the argument parser of the tool itself, so an option
that is added, renamed or removed cannot leave its documentation behind.

.. autoprogram:: ddd.cli:_build_parser()
   :prog: ddd
