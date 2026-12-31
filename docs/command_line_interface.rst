Command line interface
======================

DDD is a plain command line tool: it reads json files, writes files or a report, and exits,
and everything a build or a delivery needs from it happens in one such run. That is what
makes it usable from wherever the build already lives - a makefile (see
:ref:`build-without-cmake`), a cmake project (see :doc:`build_integration`), a batch file on an
engineer's machine, or a ci job that never sees a terminal. Two commands do not exit: ``ddd lsp``,
the language server an editor keeps running (see :doc:`editor_integration`), and ``ddd gui``, the
preview of a browser interface, which serves until it is interrupted. Two files are left behind
for the tool's own use: the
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
the files it skipped and one total rather than findings. One of the nine, ``ddd checks``, has no
diagnostics, since it lists the checks and runs none. The others make theirs part of the json
document they print, next to whatever else they have to report, except ``ddd dump`` and
``ddd tool from-elf``, which write them to standard error. ``ddd generate`` prints them beside
the files it wrote:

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

The two exceptions are ``ddd dump`` and ``ddd tool from-elf``, whose standard output is itself
the payload, the dictionary or the declarations: there the json diagnostics go to standard
error, so that both formats leave the payload alone. Given ``-o``, the payload goes into that
file instead and standard output stays empty; the diagnostics stay where they were, and in
json they name the file written, with its status, under the same ``generated`` key
``generate`` uses:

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
wrote into its output directory and this run no longer writes, ``removed`` - or ``kept``, where the
run leaves that file in place because it read it, or because it no longer holds the bytes recorded
for it or cannot be read, which the text report says in a note (see :ref:`what-a-run-owns`).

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

The exit code is the same for every command that does its work and ends, which lets a build
system treat DDD like a compiler. The two commands that keep running, ``ddd gui`` and
``ddd lsp``, end otherwise, as the paragraph after the table says. The codes of the others are:

.. list-table::
   :header-rows: 1
   :widths: 10 90

   * - code
     - meaning
   * - ``0``
     - the command did what it was asked. The warnings and the information it may have reported
       do not fail it; ``--strict`` makes an error of every warning.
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
       written, an output path naming a file the run itself read, which every command that writes a
       file refuses, naming it (see :ref:`what-a-run-reads`), an address map that cannot be read,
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

``ddd gui`` serves until it is interrupted, so Ctrl-C is how it normally ends, and it ends at ``0``
there, without the ``ddd: interrupted`` line; an interrupt while it opens its project, before it
serves, ends the run at ``130`` with that line, as it ends every command. What it refuses before it
serves ends at ``2`` as any usage error does: a ``-b`` that names no directory, a project that names
no file, a ``--host`` it cannot serve, a port it cannot bind (see :doc:`gui`). ``ddd lsp`` ends when
its client ends the session, at ``0`` when ``exit`` follows ``shutdown`` or when its input ends, and
at ``1`` when ``exit`` comes without ``shutdown`` or when what it reads cannot be read as the
protocol, which it says on one line of standard error (see :doc:`editor_integration`). It catches no
interrupt: one that reaches it ends the run at ``130``, as for any other command.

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
       is not UTF-8 is refused naming it, and so is a ``MOD_PAR`` beside a named constant.
       ``--image`` reads every address the a2l carries out of a linked ELF image's DWARF - an object
       by its name, a structure member by its access path - and the a2l takes the image's byte
       order, so a ``--byte-order`` contradicting it is refused, as is ``--image`` beside
       ``--address-map``; what the image cannot place keeps address 0 and is reported as
       ``address-missing``, each reason a note. It reads the images ``ddd tool from-elf`` reads, and
       refuses the others in the same words.
       ``all`` alone takes ``--without c`` or ``--without a2l``, repeatable, which leaves that
       built-in artefact out while still producing the plugins' - the run a build wants when
       the a2l is written later, once the addresses are known. Naming ``c`` instead is not the
       same thing: it produces no plugin artefact at all, and says nothing about it.
       Subtracting an artefact takes its options with it, so ``--without a2l`` beside an
       ``--address-map`` or ``--a2l-module-fragment`` is refused rather than quietly ignored, and a
       run that has subtracted the c neither wants nor accepts ``-t``.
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
       has none, right after the declaration's ``name``: on a line of its own, or inside the
       line of a declaration written on one. The file keeps its byte order mark, its line
       endings, its formatting and its mode, and the new text is staged beside it, under a
       name of its own, and renamed onto it - onto the file a symbolic link names, which
       stays a link - so a run that dies leaves a hand-authored description as it was. A
       declaration that has one is left alone, so a second run changes nothing. A file that
       is read-only where it has an id to write into it, or that is not json as
       ``ddd check`` reads it - one that spells a key twice in an object, or holds ``NaN`` -
       is reported and left as it is, and the others are stamped, each with the reason it
       was skipped: ``does not exist`` for a file that is missing, the loader's own for a
       file that is not read as json, ``changed while it was being stamped`` for one saved
       while the command was at it, and ``cannot be written`` for the others, so that a
       read-only file is reported where it has an id to write into it, and a read-only file
       with nothing to stamp is left alone, the run exiting ``0``. An argument naming no
       file but holding one of ``*``, ``?`` and ``[`` is read as a pattern, against the
       directory the run started in, as ``cmd`` and PowerShell, which leave it unexpanded,
       need it to be: its matches are sorted, ``**`` is read as an ``includes`` entry reads
       it, and a pattern matching no file is reported as such, the run exiting ``1``. The
       identity is what lets ``ddd compare`` report a rename as a rename, and what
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
       read, and those are rendered by ``c``. With ``--plugin`` and no file it answers the same
       question for a build that has not assembled its project description yet.
   * - ``ddd lsp``
     - run the language server, speaking the Language Server Protocol on stdin and stdout,
       so an editor reports the checks while a description file is being written; see
       :doc:`editor_integration`. ``ddd lsp --no-plugins`` runs none of the plugins the
       projects name, at any read the server makes.
   * - ``ddd gui [PROJECT]``
     - preview: serve a browser interface over one project's description files, on this computer
       by default, and open the browser on it; :doc:`gui` is its guide. ``-b DIR`` names a build
       directory as for ``ddd lsp``, ``--host`` takes the default ``127.0.0.1``, ``0.0.0.0`` or a
       name resolving to either, and refuses any other, ``--port N`` fixes the port and
       ``--no-browser`` only prints the address. It serves until interrupted, which ends it at
       exit code ``0``, and its options are not yet part of the stable interface.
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
whoever reads it, and the limits of a measurement it widens are warned of, while an input it stops
reading, in every build or in those a new condition leaves out, does not fail it. A variable whose
type, size or axis another file declares fails it too, since what it was and is cannot be known from
the component's file: a project file listing the component and the files it shares, given for both
sides, has it compared. That holds when the baseline is the component file or such a project file;
an archived dump of a component carries no mark of how it was read, and :doc:`comparing_deliveries`
says what that costs. ``ddd generate`` takes no ``--standalone``: generating from a component is
generating the c and the a2l of a project of one, and the inputs nobody produces there are errors
that stop the run. A supplier who wants the files anyway asks for them with ``--force``, which the
errors of the analysis allow and those of reading or validating a file do not, or silences the
checks it has decided about with ``-W``.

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

.. _what-a-run-reads:

What a run never writes over
----------------------------

A run writes over no file that DDD knows it read. The easy way to get an output path wrong is to
complete the name of a description that lies beside the file one meant, and what stands there was
written by hand. So every command that writes a file refuses an output path that names one, before
anything is written, and a dry run of ``ddd generate`` refuses it as the run would:

.. code-block:: text

   $ ddd dump examples/demo/demo.ddd.json -o examples/demo/components/controller.ddd.json
   ddd: -o would write over 'examples/demo/components/controller.ddd.json', which this run reads; give it a file of its own
   $ echo $?
   2

A run reads what its command line names - a description, a dictionary, an image, an address map, an
a2l module fragment, a plugin - and what those lead to: the descriptions a project includes and the
plugins it names; the modules python imports for them, a helper beside a plugin or a package several
share; and, where the run renders the c sources, every template under ``-t``, at any depth though
not through a symbolic link to a directory, and every file a template imports, includes or extends,
whatever it is called and wherever a link under ``-t`` leads. What an earlier run wrote is no such
file, so ``ddd generate`` writes into its own template directory as often as it is asked, for as
long as no template takes what it wrote there.

A file is told by what it is on the disk rather than by its spelling alone. A hard link to a
description is that description, and so, on a disk that does not tell case apart, is
``pump.ddd.json`` where the project includes ``Pump.ddd.json``. Where the file goes by another name
than the path that leads to it, as behind a link to the file itself, the refusal names it as well:

.. code-block:: text

   ddd: -o would write over 'pump.ddd.json', which this run reads as 'Pump.ddd.json'; give it a file of its own

So a tool that links equal files together to save space, as ``hardlink`` does, makes one file of a
template with nothing to fill in and of what it was rendered to, and the next run is refused: delete
the rendered one, and the run writes it afresh, as a file of its own.

What a plugin opens by itself DDD does not see: an output path that names a table a plugin reads is
written, and what the table held is gone. So it is with code whose file ``sys.modules`` does not
name: a file the plugin runs without entering it there, a module whose import failed, or one that
put something else in its place (see :ref:`a-well-behaved-plugin`). Such a file is also taken back,
where an earlier run of DDD wrote it and this one no longer does (see :ref:`what-a-run-owns`).
``<target>.ddd-staging`` and ``.ddd-manifest.json`` are names DDD gives its own files, and a project
keeps none of its own under them: what stands there is taken away or written over, read or not.

``build-info -o`` and ``schema -o`` refuse any path named ``*.ddd.json`` besides, whether or not the
run read it.

Reference
---------

The reference below is generated from the argument parser of the tool itself, so an option
that is added, renamed or removed cannot leave its documentation behind.

.. autoprogram:: ddd.cli:_build_parser()
   :prog: ddd
