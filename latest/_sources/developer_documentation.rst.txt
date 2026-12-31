Developer documentation
=======================

This page is for whoever has to change DDD rather than use it: to set a checkout up and run its
suite, to add an output format, to add a check, or to understand why the code is arranged the
way it is before moving something in it. It starts with what a first change needs: the set-up,
and what each kind of change has to touch. It ends with what happens once a change is pushed:
what ci runs, how the documentation and a release are published, and how the editor extension is
delivered.

DDD is a front end and a set of backends with one contract between them. The front end
reads the description files, resolves the project and reports every disagreement it finds;
each backend turns the resolved result into files of one output format. The front end imports
no backend, and a backend imports neither the loader, nor the analysis, nor another backend. So
the c output can be changed without a thought for the a2l, and a rule about ownership is
written once, in the analysis, rather than again, slightly differently, in a template. What the
front end knows of the two formats is on the :ref:`concept page <how-the-tool-is-put-together>`.

Setting up
----------

DDD needs python 3.12 or later, the ``requires-python`` of ``pyproject.toml``, and ci runs 3.12,
3.13 and 3.14 on ubuntu and on windows, and no macOS cell (:ref:`continuous-integration`). Clone
it, make a virtual environment and install the checkout the way ci's ``test`` and ``lint`` jobs
do:

.. code-block:: bash

   git clone https://github.com/Sauci/ddd && cd ddd
   python -m venv .venv          # python3, where there is no python yet
   source .venv/bin/activate     # on Windows, in PowerShell: .venv\Scripts\Activate.ps1
   pip install -e ".[dev]"

``pip install -e ".[dev]"`` installs the package from the checkout, for the reason
:ref:`continuous-integration` gives for its own jobs, and the development requirements of
``requirements-dev.txt``: pytest and its coverage plugin, ``ruff``, ``mypy``, ``jsonschema``,
``cmake`` and ``ninja``. :doc:`getting_started` shows the way a user runs the package straight
out of ``src``, which installs none of that.

The first run is the whole suite, which ends at its coverage gate: ``python -m pytest``.
:ref:`running-the-checks` has the commands, what a run costs and what to run in between, with
``ruff`` and ``mypy``. Make that run green before changing anything: a change is judged against
it.

The suite asks of the machine, beyond what pip installs:

* a c compiler on the path, ``gcc``: the c the suite generates is compiled with it, and the test
  that finds none fails and says so;
* ``make``, GNU make on Linux and ``mingw32-make`` beside ``gcc`` on Windows, which the cmake
  tests build under, as `The coverage gate`_ describes;
* ``bash``, which the transcripts of the tutorial are run through
  (``shutil.which("bash")`` in ``tests/test_transcripts.py``);
* ``git``, which the tests of the publishing steps run.

Nothing in the suite skips, so a machine without one of these fails the tests that need it, and
that failure is the machine's and not the change's.

ci's windows legs run ``pip install -e ".[dev]"`` and ``pytest`` under the runner's default
shell, PowerShell, and no step of that job installs a compiler, a ``make`` or a ``bash``. The
runner's image brings ``gcc``, ``mingw32-make``, a ``bash`` first on its ``PATH`` and an account
allowed to create symbolic links; a machine of your own has to bring them itself, and on Windows
two of them are worth a word:

* ``bash``, Git Bash being one. The transcripts run the tutorial's commands as ``bash`` does,
  globs, redirections and ``cp`` included, through the first ``bash`` on the ``PATH``: put Git for
  Windows' ahead of any other.
* The privilege to create symbolic links, ``SeCreateSymbolicLinkPrivilege``, or Developer Mode
  switched on. ``tests/test_cli.py``, ``tests/test_generation.py`` and ``tests/test_lsp.py`` link
  with ``symlink_to``, and ``gui/e2e/start.spec.ts`` links with ``symlinkSync`` in the journey that
  lists a description that is a link to a file that is not there: each makes its link where the
  account holds the privilege or Developer Mode is on, and fails where neither is. Node, like
  Python, asks Windows for a link that Developer Mode grants without the privilege. A junction,
  which ``gui/e2e/files.spec.ts`` makes, asks for none.
  ``directory_link`` in ``tests/conftest.py`` serves the tests that need nothing but a second
  way to spell a directory: it makes a junction there, which asks for no privilege. According to
  Python's documentation of ``os.symlink``, an administrator's shell holds the privilege, and with
  Developer Mode switched on Python needs none to create the links. A test that cannot make its
  link fails, and that failure is the machine's too.

Long paths need not be switched on. Windows as it is installed refuses a path longer than 259
characters, and under pytest's own directory a file created under the longest name ``ddd gui``
takes is staged under a path longer than that, so the tests that create one ask the system first
how long a name it lets them create there - ``longest_name`` in ``tests/conftest.py`` - and take a
shorter name where it takes less.

.. _what-a-change-touches:

What a change has to touch
--------------------------

A change is done when the suite is green and every place its kind of change names below says it
too. The README says, "Where this README summarises and the specification binds, the
specification wins", and ``SPEC.md`` is the specification, so a change of behaviour is written
there; ``tests/test_documentation.py`` holds the specification and the implementation together
wherever the table names a test. Where it names none, nothing fails if a place is left out, and
the table is what remembers it.

A change to what the preamble of ``CHANGELOG.md`` lists as the tool's public interface adds an
entry under ``## Unreleased``, saying what changed and what the migration costs.
``TestTheOpeningOfTheReleaseNote`` asks one of two things of each entry in that section, and not
both: the words ``Nothing to migrate``, or an item in the section's opening, in the group of
whoever has to act, that begins with the entry's lead in quotes and says what to do.

.. list-table::
   :header-rows: 1
   :widths: 14 40 46

   * - a change to
     - touches
     - and what fails without it
   * - a check
     - its entry in ``CHECKS`` (``src/ddd/diagnostics.py``) and the code that files it; its name
       in ``SPEC.md``, section 4; its row on :doc:`consistency_checks`, and in that page's
       comparison table if it is a comparison check; the changelog, as its identifier is public
     - ``test_every_check_has_a_row_on_the_reference_page``,
       ``test_the_reference_pages_row_is_the_registrys`` and
       ``test_every_check_is_named_in_the_spec``; for a comparison check,
       ``test_every_comparison_check_is_in_the_comparison_table``; for one that cannot be
       relaxed, ``test_the_fixed_checks_are_counted_as_the_registry_counts_them``, which moves
       the count the pages give; and, for an entry among the first of the registry, the listing
       that page opens on, ``ddd checks`` as it prints it
       (``test_the_check_reference_opens_on_the_listing_as_ddd_checks_prints_it``)
   * - a command
     - its parser in ``_build_parser`` (``src/ddd/cli.py``) and its handler; its name in
       ``SPEC.md``; its row in the command table of :doc:`command_line_interface`; its name in the
       set ``tests/test_documentation.py`` holds of the commands; the changelog
     - ``test_every_command_has_a_row_in_the_command_table``,
       ``test_the_parser_offers_the_commands_this_suite_knows_about`` and
       ``test_every_command_is_named_in_the_spec``
   * - an option of a command
     - its argument on the command's parser, from which the command line page is rendered; the
       changelog
     - nothing, for most: no test names an option of ``check``, say, and the page follows the
       parser. Five sets of options are held, though, each by a test of its own: the commands that
       take ``--format json`` (``test_the_commands_said_to_take_format_json_are_the_ones_that_do``)
       and those that take ``--no-plugins``
       (``test_the_commands_that_take_it_are_those_the_pages_name``); the options of ``ddd gui``,
       on :doc:`gui` (``test_the_guide_lists_every_option_of_ddd_gui_as_its_parser_takes_it``);
       the keywords of ``ddd_generate``, in ``cmake/Ddd.cmake``, on :doc:`build_integration`
       (``test_every_option_of_ddd_generate_has_a_row_on_the_page``); and the options only the
       a2l takes, in ``SPEC.md`` and on the command line page (``TestTheA2lOptions``)
   * - a key of a description file
     - its field and its docstring on the model under ``src/ddd/models/``, which are published:
       ``ddd schema all -o schemas`` writes ``schemas/`` again; its row in ``SPEC.md``; its row in
       the key table of the file format page, where the page has one; the changelog
     - ``test_every_committed_schema_is_current``; and, for the key tables of a definition's
       common attributes, of a component and of a scalar type,
       ``test_every_common_key_of_a_definition_has_a_row``,
       ``test_every_key_of_a_component_has_a_row`` and
       ``test_a_scalar_type_key_is_shown_as_required_when_the_model_requires_it``, which read the
       models. No test holds the other pages' tables
   * - a kind of data object
     - its member of ``ObjectKind`` (``src/ddd/models/objects.py``) with its docstring, which the
       published schema carries as the member's description; its definition model; ``SPEC.md``;
       ``schemas/``
     - ``test_every_object_kind_is_documented``, ``test_every_committed_schema_is_current``,
       ``test_every_enumerated_value_says_what_it_means`` and
       ``test_every_kind_of_data_object_documents_its_own_tag``
   * - a datatype
     - its member of ``Datatype`` (``src/ddd/models/common.py``) and its entry in
       ``_DATATYPE_INFO`` (``src/ddd/models/common.py``), which ``Datatype.info`` looks up and a
       member without one fails on; its spelling in the ``types.py`` of every backend, and its
       row in ``SPELLINGS`` (``tests/test_backends.py``), which holds both spellings to what each
       format says; ``SPEC.md``; ``schemas/``
     - ``test_every_datatype_is_documented``, ``test_every_datatype_is_spelled_by_every_backend``
       and ``test_every_committed_schema_is_current``; and the two that list the datatypes,
       ``test_the_eleven_datatypes_are_what_a_datatype_may_be`` and
       ``test_a_datatype_that_is_none_is_said_as_pydantic_says_it``, with the keyword list of the
       a2l, ``test_it_holds_every_word_a_record_layout_spells``
   * - a kind of description file
     - its name in ``FILE_KINDS`` (``src/ddd/loading.py``); its model, a ``FileRoot`` under
       ``src/ddd/models/``, and its schema in ``schemas/``; the ``file-kind`` row of
       :doc:`consistency_checks`; every page that counts the kinds in words; its page of
       :doc:`file_formats/index`; ``SPEC.md``
     - ``test_the_description_kinds_are_counted_as_the_loader_counts_them``,
       ``test_the_file_kind_row_names_every_kind`` and
       ``test_the_file_roots_allow_the_editor_binding``
   * - an output format, a route, a plan or a screen
     - the walks below: :ref:`adding-an-output-format`, :ref:`adding-a-route`,
       :ref:`adding-a-plan` and :ref:`adding-a-screen`
     - what each walk names

A fix of something that shows only with a second actor beside the first lands with a test that
brings that actor, as
``TestWritingFiles::test_what_an_edit_answers_is_true_of_the_file_when_another_writer_stages``
of ``tests/test_editing.py`` has a second writer stage its bytes beside the edit's,
``TestServer::test_a_rename_from_a_reader_reaches_the_other_images_reader`` of ``tests/test_lsp.py``
has a second image with a reader of its own, and the journey "a declaration made from a file that
changed on disk is refused, and made from the plan offered under the sentence once the page has
caught up" in ``gui/e2e/declarations.spec.ts`` changes the file under the plan the panel holds.

Layers
------

``tests/test_layers.py`` holds the layers below as data, and each row of this table is one of
its rows, in its order: the layers with nothing below them first, ``python -m ddd`` last. A
module may import the layers its row names, and a module of the same layer only where the row
names that layer too: a leaf imports no ``ddd`` module at all. ``ddd.lsp.*`` stands for every
module under ``ddd.lsp``.

.. list-table::
   :header-rows: 1
   :widths: 9 22 21 24 24

   * - layer
     - modules
     - may import
     - knows about
     - does not know about
   * - ``leaf``
     - ``ddd.build_info``, ``ddd.difflib_lock``, ``ddd.elf``, ``ddd.file_names``, ``ddd.names``,
       ``ddd.paths``, ``ddd.pointers``
     - nothing: not even another leaf
     - ELF images and DWARF 2 to 5 (``elf``), how a pointer and a path are spelt, the names
       Windows keeps for itself, the lock on ``difflib``, the spellings the command line is built
       from, and what a build tells an editor
     - DDD: no leaf imports a ``ddd`` module
   * - ``scanner``
     - ``ddd.ranges``
     - ``leaf``
     - where a json pointer points in the text of a document
     - anything of DDD but how a pointer is spelt
   * - ``models``
     - ``ddd.models``, ``ddd.models.*``
     - ``leaf``, ``models``
     - the json file formats, storage sizes, value ranges
     - how anything is rendered, the loader
   * - ``diagnostics``
     - ``ddd.diagnostics``
     - ``leaf``, ``models``
     - the severity policy and the registry of every check
     - the loader, the analysis, any backend
   * - ``facade``
     - ``ddd``
     - ``diagnostics``
     - what the package offers by its name: ``Diagnostic``, ``DiagnosticBag``, ``Severity`` and
       the version
     - everything else
   * - ``ir``
     - ``ddd.ir``
     - ``leaf``, ``models``, ``diagnostics``
     - **the contract**: the resolved data dictionary
     - how it is rendered
   * - ``plugins``
     - ``ddd.plugins``
     - ``leaf``, ``models``, ``diagnostics``, ``ir``
     - the plugin contract: the blocks, the hooks
     - the loader, the analysis, any backend
   * - ``loading``
     - ``ddd.loading``
     - ``leaf``, ``models``, ``diagnostics``, ``plugins``
     - files, includes, globs, encodings
     - what the data means
   * - ``analysis``
     - ``ddd.addresses``, ``ddd.agreement``, ``ddd.analysis``, ``ddd.compare``,
       ``ddd.deliveries``, ``ddd.image_types``, ``ddd.unshown``
     - ``leaf``, ``scanner``, ``models``, ``diagnostics``, ``ir``, ``plugins``, ``loading``,
       ``analysis``
     - ownership, agreement between components, references; whether one dictionary may replace
       another; a build's addresses, the image that places each symbol and whether its units agree
       on what they describe; a delivery as it was handed over
     - how anything is rendered
   * - ``backend_base``
     - ``ddd.backends.base``
     - ``leaf``, ``models``, ``diagnostics``, ``ir``
     - what every backend is and gets: the ``Backend`` protocol
     - any output format, the loader, the checks
   * - ``backend_c``
     - ``ddd.backends.c``, ``ddd.backends.c.*``
     - ``leaf``, ``models``, ``diagnostics``, ``ir``, ``backend_base``, ``backend_c``
     - ``uint16_t``, literals, include guards, rendering the project's templates
     - the a2l backend, the loader, the checks, what the generated files are called
   * - ``backend_a2l``
     - ``ddd.backends.a2l``, ``ddd.backends.a2l.*``
     - ``leaf``, ``models``, ``diagnostics``, ``ir``, ``backend_base``, ``backend_a2l``
     - ``UWORD``, compu methods, record layouts, its own templates
     - the c backend, the loader, the checks
   * - ``backends``
     - ``ddd.backends``
     - ``leaf``, ``models``, ``diagnostics``, ``ir``, ``backend_base``, ``backend_c``,
       ``backend_a2l``, ``backends``
     - the two backends, offered under one name
     - the loader, the analysis
   * - ``toolbox``
     - ``ddd.toolbox``, ``ddd.toolbox.*``
     - ``leaf``, ``scanner``, ``models``, ``diagnostics``, ``ir``, ``plugins``, ``loading``,
       ``analysis``, ``toolbox``
     - turning what a project already has into DDD descriptions, once
     - where its output goes, any output format, the edit layer
   * - ``edit``
     - ``ddd.editing``, ``ddd.component_table``, ``ddd.declaration_plans``, ``ddd.file_plans``,
       ``ddd.finding_fixes``, ``ddd.finding_routes``, ``ddd.findings_by_file``, ``ddd.graph``,
       ``ddd.identity``, ``ddd.object_values``, ``ddd.plans``, ``ddd.project_shared``,
       ``ddd.project_types``, ``ddd.project_units``, ``ddd.shared_plans``, ``ddd.type_plans``,
       ``ddd.value_identity``, ``ddd.variable_keys``, ``ddd.variables``
     - ``leaf``, ``scanner``, ``models``, ``diagnostics``, ``ir``, ``plugins``, ``loading``,
       ``analysis``, ``edit``
     - changing a description file as a person would, in its own layout, and what is built on
       that: the plans, the read models of a project's tabs and graph, the finders of findings
     - how an editor or a browser asks for a change; how anything is rendered. Today it still
       imports the language server's shared half: the ratchet below holds those pairs
   * - ``lsp``
     - ``ddd.lsp``, ``ddd.lsp.*``
     - ``leaf``, ``scanner``, ``models``, ``diagnostics``, ``ir``, ``plugins``, ``loading``,
       ``analysis``, ``edit``, ``facade``, ``lsp``
     - the language server protocol, finding the projects a file belongs to, and what an editor
       underlines and offers
     - how anything is rendered, the browser interface
   * - ``gui``
     - ``ddd.gui``, ``ddd.gui.*``
     - ``leaf``, ``scanner``, ``models``, ``diagnostics``, ``ir``, ``plugins``, ``loading``,
       ``analysis``, ``edit``, ``facade``, ``gui``
     - what ``ddd gui`` serves: the project a session has open, the requests the page may make
       and their answers, and the web server that sends the compiled pages
     - any output format. Today it still imports the language server's shared half: the ratchet
       below holds those pairs
   * - ``cli``
     - ``ddd.cli``
     - ``leaf``, ``scanner``, ``models``, ``diagnostics``, ``ir``, ``plugins``, ``loading``,
       ``analysis``, ``backend_base``, ``backend_c``, ``backend_a2l``, ``backends``,
       ``toolbox``, ``edit``, ``lsp``, ``gui``, ``facade``, ``cli``
     - the arguments, and which pieces a command assembles
     - what any of those pieces does inside
   * - ``entry``
     - ``ddd.__main__``
     - ``cli``
     - ``python -m ddd``
     - everything but the command line

The rows of ``models``, ``analysis``, ``edit`` and ``lsp`` say "how anything is rendered" rather
than "any output format" for a reason: five of the checks of the analysis weigh a name or a
number against what an output format can carry. ``reserved-identifier`` and ``a2l-keyword``
refuse a name the c or the a2l keeps for itself, and the models hold which names those are;
``name-collision`` refuses two names that would be one in the generated c. ``a2l-unrepresentable``
and ``init-invalid`` compare with limits, so ``analysis.py`` states the three dimensions
``MATRIX_DIM`` holds in ASAP2 1.6.1 and the range of a c ``int`` on a 32 bit target, and says so
in the findings it reports. The edit layer and the language server ask the models about a new name
as well, and turn one away that c keeps. What none of the four knows is how a ``MATRIX_DIM`` or an
``int`` is written, which is what the rows are about.

The rows of the two backends are deliberately not symmetric. The a2l backend carries its own
templates, because ASAP2 is a format ASAM defines and a project has nothing to decide about it;
the c backend carries none, because what generated c looks like is a house style. It is constructed
with the template directory ``--template-dir`` names, works out what to render from the file
names it finds there, and therefore does not know before a run which files that run produces.
Those naming rules are part of the interface a project depends on: :doc:`templates` documents
them, and the module docstring of ``src/ddd/backends/c/backend.py`` states them again next to
the code that implements them.

Several rows are a single module that the others report through or are built from.
``diagnostics.py`` holds the severity policy and the registry of every check, and is what both
the loader and the analysis report through. ``compare.py`` answers the directional question of
whether one dictionary may replace another, and is the second consumer of the contract next to
the backends. ``build_info.py`` is the hand-off from a build to an editor: which project
description was configured, and under which severity policy, neither of which any
``*.ddd.json`` file records.

``cli.py`` is the only module that parses arguments. It is also where the backends a ``ddd
generate`` run uses are assembled, and it reaches the layers it assembles through an import
inside the handler that needs it rather than at the top of the file, so that ``ddd --version``
and ``ddd --help`` - which a cmake configure step asks for once per project and a pre-commit
hook once per file - are answered without building a single contract. ``names.py`` is what makes
that possible: the handful of spellings argparse reads while it is still deciding what was
asked for, in a module that imports nothing, each of them the one definition of its name. The
exit codes are among them, and they are not the command line's alone: the web server of ``ddd
gui`` returns ``EXIT_USAGE`` itself, and says why on the standard error stream, when the host,
the port or the project it was given cannot be served, and when the installation has no compiled
pages to send: a source checkout that has not built them gets a message saying how, and no
server.

The edit layer sits between the core and the two front ends. ``editing.py`` is its engine: it
changes a description file the way a person would, one value at a time and in the file's own
layout. What is built on it answers what a front end asks, not how it asks: the plans, which
say what a change takes and refuse one that cannot be made; the read models of the tabs and the
graph a project is shown by; the finders of findings and the fixes they carry. ``identity.py``
makes an object identity and hands the engine the operation that writes one into a description
file textually, so that ``ddd id --assign`` produces a diff of one line per object rather than
a reformatted document, and writes a file as ``ddd gui`` does. Nothing in the layer speaks a
protocol or answers a request; that is what ``lsp`` and ``gui`` add above it. What it shares
with the rest is below it: ``ranges.py`` locates a json pointer in the bytes of a document, and
is read by the edit engine, ``identity.py`` and the plans as well, which reuse it rather than
growing a second scanner; ``paths.py`` is how a path is resolved and one file told from another, and
``deliveries.py`` reads a dumped dictionary, which the language server's diagnostics take from it.

``ddd.lsp`` is two halves in one package, and only one of them speaks to an editor.
``ddd.lsp.server``, ``ddd.lsp.protocol`` and ``ddd.lsp.hover`` speak the language server
protocol over a pipe, and nothing below the language server imports them. The other five
modules are its shared half, which the plans and read models of the edit layer and the modules
of the browser interface import as well. ``ddd.lsp.navigation`` jumps between the places a
project states the same name; ``ddd.lsp.edits`` applies one declaration's value to the others
that describe the same object; ``ddd.lsp.units`` changes a unit everywhere a project states it,
and the vocabulary that lists it; ``ddd.lsp.diagnostics`` arranges a run of the checks as an
editor draws it; ``ddd.lsp.discovery`` finds the projects a build configured, from what it left
in the build tree. Moving the shared half below the edit layer would give the table the
direction it describes and end every pair the ratchet holds. It waits because those modules
already serve more than one client, and what would justify the move is a further interface that
makes edits beside the language server and the browser interface; none is planned. What stays is
the ratchet in ``tests/test_layers.py``, which holds 28 pairs: 20 from the edit layer and 8
from the browser interface, every one into ``ddd.lsp``. The list only shrinks.
:doc:`editor_integration` describes what the language server offers a client.

The two contract pages describe the data that travels between the layers: the input file
formats under :doc:`data contracts <data_contracts>`, and the resolved form under
:doc:`data dictionary <data_dictionary>`.

The split is enforced by a test
-------------------------------

A layering that lives only in the documentation rots the first time somebody is in a hurry,
so DDD asserts it. ``tests/test_layers.py`` holds the layers as data: one row for every module
under ``src/ddd`` names the layer it belongs to, and one row for every layer names the layers
it may import. A test reads every import of every module with ``ast`` - at the top of a file or
deferred into a function, written absolute or relative, ``from ddd import backends`` where
``backends`` is a module - and fails on one the table does not allow. What sits under
``if TYPE_CHECKING:`` is passed over, because nothing runs it; the walk keeps those imports in
a list of their own, and a test of its own holds them to the same table in the modules that
the rules below name, ``plugins.py`` aside; in the other modules, what sits under
``if TYPE_CHECKING:`` is not read. A module that has no row fails the
test, so whoever adds a module must pick its layer. A module loaded by a name computed at run
time (``importlib.import_module``, ``__import__``) fails that walk as well, outside
``plugins.py``. Another test reads the table on this page and fails if a layer is missing,
added or out of order, if a row names modules other than the ones the data places in that
layer, or if it names other layers than the ones that layer may import; the words in the last
two columns are the page's own.

Some modules import against that table today: the plans and read models that reach into
``ddd.lsp`` for the language server's shared half, and the modules of the browser interface
that do the same. They are listed in the test, pair by
pair, as its ratchet, and the list only shrinks. A new pair fails the test, and so does a listed
pair that the code no longer holds, so the change that mends one deletes its line in the same
commit. A second list holds the groups of modules that import one another in a circle, deferred
imports counted, and follows the same rule; it is empty today. ``tests/test_layers.py`` also
imports ``tests/conftest.py`` in an interpreter of its own and fails if that loads ``ddd.lsp`` or
``ddd.gui``, which every test of the core would otherwise pay for.

The rows of the table above give these rules among others, and ``tests/test_layers.py`` holds
them. Each but the one for ``plugins.py`` reads the imports under ``if TYPE_CHECKING:`` as well
as the ones that run; the rule for ``plugins.py`` is about what runs:

* ``loading.py``, ``analysis.py``, ``ir.py`` and ``diagnostics.py`` import no backend,
* nothing under ``backends/`` imports ``ddd.loading`` or ``ddd.analysis``,
* the c backend does not import the a2l backend, and the a2l backend does not import the
  c one,
* ``plugins.py`` imports no loader, analysis or backend at runtime, so a plugin sees exactly
  what a backend sees, and the ``Backend`` protocol it names is only imported there under
  ``TYPE_CHECKING``,
* ``elf.py`` imports no ``ddd`` module at all, so that ``addresses.py`` reads images with it
  without the toolbox,
* ``addresses.py`` imports no backend and not ``ddd.cli``: reading a build's addresses is
  core, and the range an ``ECU_ADDRESS`` holds is the a2l backend's to weigh, and
* nothing under ``toolbox/`` imports a backend or ``ddd.cli``.

Beside the table, ``tests/test_backends.py`` holds rules that say nothing of which module may
import which:

* both backends satisfy the ``ddd.backends.base.Backend`` protocol, and every datatype
  is spelled by both of them, so a new datatype cannot be added to the contract while one
  output format silently has no name for it,
* the discriminator tags the loader hides from diagnostics are derived from the unions, so a
  new variant is not forgotten,
* no module reaches a private name of another, by an import, an attribute or ``getattr``, and
* how a finding is phrased belongs to the checker, and a test holds that
  ``src/ddd/models/objects.py`` has none of the three names it lists - ``describe_field``,
  ``interface_signature``, ``storage_signature`` - which is all it reads of the contract.

A test in ``tests/test_backends.py`` reads the text of ``src/ddd/models/`` and fails if a spelling
that belongs to a single output format - ``uint16_t``, ``UWORD``, ``COMPU_``, ``AXIS_PTS``,
``stdint`` - has leaked into the input contract. The two documented exceptions are
``src/ddd/models/reserved.py``, which lists the c keywords, the names ``<stdint.h>`` claims
and the names and headers of the C library, and ``src/ddd/models/a2l_keywords.py``, which lists
the keywords and enumeration values of ASAP2 1.6.1: which names an output keeps for itself is
a property of the input format, because a project's names reach both outputs. Each is a file of
its own precisely so that the guard can stay strict about everything else.

.. note::
   The word ``measurement`` is deliberately not on that list. It is DDD's own term for an
   online value and part of the input file format; that the a2l keyword ``MEASUREMENT``
   happens to coincide with it is not a leak.

What a backend is
-----------------

A backend is anything with a ``name`` and a ``generate(dictionary, output_dir)`` method, as
described by the protocol in ``src/ddd/backends/base.py``:

.. code-block:: python

   @runtime_checkable
   class Backend(Protocol):
       """Turns a data dictionary into files."""

       name: str

       def generate(self, dictionary: DataDictionary, output_dir: Path) -> list[GeneratedFile]:
           """Render every artefact of this backend; nothing is written to disk."""
           ...

That signature carries two decisions worth knowing. First, ``generate`` receives the resolved
:class:`ddd.ir.DataDictionary` and nothing else: no workspace, no diagnostic bag, no command
line arguments. Anything it needs about the project has to be a field of the contract, which
is what stops one output format from acquiring its own private view of what a project means.
Second, a backend *renders* but does not *write*. It returns fully rendered ``GeneratedFile``
objects, and the driver decides what happens to them, which is what makes three things
possible in one place rather than in every backend:

* two artefacts claiming the same path are refused with a message naming the backends
  involved, instead of one silently overwriting the other,
* a file whose content has not changed is left alone, so that a regeneration does not
  trigger a rebuild of everything downstream,
* ``--dry-run`` is a parameter of the writing step rather than a flag every backend has to
  honour correctly.

What a backend needs about the *run* rather than about the project is settled when it is
constructed, and the constructor is a backend's own business. That is where the two differ:

.. code-block:: python

   class CBackend:
       def __init__(
           self, template_dir: Path, options: COptions | None = None, generator: str = "ddd"
       ) -> None: ...

   class A2lBackend:
       def __init__(self, options: A2lOptions | None = None, generator: str = "ddd") -> None: ...

The template directory comes first for the c backend because it is the one argument that has
no default: a run without ``--template-dir`` is a usage error of ``ddd generate``, never a
fallback to a built-in set of templates, and there is nothing for the constructor to fall back
to either. The a2l backend takes no such argument at all, since its templates are part of the
package.

.. _adding-an-output-format:

Adding an output format
~~~~~~~~~~~~~~~~~~~~~~~

A format DDD does not ship is a :doc:`plugin's <plugins>` backend: the project names the
plugin, ``ddd generate <name>`` runs it, and nothing inside the tool changes. Adding a
*built-in* one - a header for another language, a csv, an ARXML - means adding a package next
to the existing two and registering it as an artefact of the generate command:

#. Create ``src/ddd/backends/<format>/`` with a class exposing ``name`` and ``generate``.
   Follow the shape of the existing two: a ``model.py`` that turns the dictionary into
   whatever the templates want to iterate over, a ``types.py`` mapping every
   ``ddd.models.Datatype`` to the spelling of that format, and an ``options.py`` for what
   the command line can tune. Then decide where the templates come from, which is the one
   design question a new backend has to answer for itself: ship a ``templates/`` directory
   inside the package if the format is specified elsewhere, as a2l is, or take a template
   directory as the first constructor argument if the format is a house style, as c is. Use
   ``ddd.backends.base.make_environment`` and ``render_template`` either way, so the jinja
   settings - in particular ``StrictUndefined``, which turns a typo in a template into an
   error rather than into an empty string - are the same as everywhere else.
#. Export it from ``src/ddd/backends/__init__.py``.
#. Register the artefact in ``src/ddd/cli.py``: an entry in the tuple ``_build_parser``
   turns into the ``generate`` subcommands, a ``render_<format>`` flag set by
   ``_add_generate_arguments`` together with the options that configure it, and the branch
   of ``_command_generate`` that appends the backend when the flag is set. Add the name to
   ``BUILT_IN_GENERATED`` in ``src/ddd/plugins.py`` as well: any other lowercase name is
   taken for a plugin's artefact before the parser is built, and a name that is both is a
   conflicting subparser. That tuple is the one to edit rather than ``BUILT_IN_ARTEFACTS``,
   which derives from it by adding ``all``; the choices of ``--without`` and what
   ``ddd artefacts`` reports as built-in are read from it too, so both follow on their own.
#. Add it to the protocol assertion in ``tests/test_backends.py``, and to the lists of
   artefacts ``tests/test_cli.py`` and ``tests/test_plugins.py`` enumerate. The import graph
   tests pick the new package up on their own, so the first thing the suite will tell you is
   whether the new backend reached into the front end.

The front end changes in those two places and nowhere else, and neither of the existing
backends is touched. ``cmake/Ddd.cmake`` asks for ``all`` on every build, so the new artefact
reaches every cmake project from the moment it exists; a build that does not want it needs a
new option on ``ddd_generate`` appending ``--without <format>``, the way ``NO_A2L`` appends
``--without a2l``.

Diagnostics never raise
-----------------------

The loader and the analysis report through a ``ddd.diagnostics.DiagnosticBag`` and do
not raise. An exception escaping from the middle of a run would end it with a bare python
message and throw away everything already collected, and the author would fix one problem,
run again, and be told about the next one. Collecting instead means a run reports as much as
it can: a file that cannot be read, a file that is not utf-8, json nested deeper than python
can parse, a path the operating system cannot represent - each comes back as a located
finding, and the rest of the project is still checked.

Two consequences for anyone adding a check. A check is an entry in the ``CHECKS`` registry
in ``src/ddd/diagnostics.py`` - an identifier, a default severity and a one line description
- plus the code that adds the finding; the identifier is part of the public interface of the
tool, since it is what ``-W`` and ``--strict`` address and what a ci job matches on, and
``ddd checks`` prints the registry as it stands (see :doc:`consistency checks
<consistency_checks>`); what else a new one has to reach is in :ref:`what-a-change-touches`.
And a check that cannot be relaxed has to say so: the entries marked ``overridable=False`` are
the ones after which nothing further can be said about the file, or the project, at all, and
every other check has to survive being set to ``ignore``.

What the calibration tools actually implement
---------------------------------------------

Structured data can be written into an a2l two ways, and the choice is not a matter of taste.
ASAP2 has a typedef family - ``TYPEDEF_STRUCTURE``, ``STRUCTURE_COMPONENT``, ``INSTANCE`` - that
describes a structure once and instantiates it, which is the obvious fit for a project with
twenty instances of one type. The alternative is to flatten: one ordinary object per leaf, named
after the path to it, at the address of the instance plus the offset of the member.

The native form was tested against **CANape 15** before any of it was built, with hand written
a2l files, and it is not usable there:

* ``ASAP2_VERSION 1 71`` is **refused outright** - ``unknown ASAP2 version 1.71`` - so the
  version DDD declares cannot simply be raised. ``1 70`` is accepted.
* at ``1 61`` and ``1 70`` a file containing a ``TYPEDEF_STRUCTURE`` and two ``INSTANCE`` of it
  **loads without a warning and contains no objects at all**. Loading is not evidence of support.
* the grammar does know the keyword: a ``SYMBOL_TYPE_LINK`` inside the structure is a syntax
  error on its own line, not on the enclosing block, so the body is being parsed and validated.
  It accepts the shape and exposes nothing for it.
* a ``GROUP`` referencing members through their instance loads, and is **empty**.

So the a2l flattens, and two further constraints come out of the same exercise. Do not emit
``ASAP2_VERSION 1 71``, since ``1 61`` carries everything a flattened structure needs. And do not
rely on a tool to report a bad reference: CANape silently dropped one it could not resolve, which
means a mistake in a generated name costs an object with no diagnostic anywhere, and the burden
of catching it sits here.

INCA has not been tested. Since it is generally the more conservative of the two, flattening is
what a project targeting both can rely on.

The coverage gate
-----------------

Coverage runs with every test run, over statements **and** branches, and a gap fails the
run:

.. code-block:: text

   [tool.pytest.ini_options]
   addopts = "-q --cov --cov-report=term-missing --cov-fail-under=100"

   [tool.coverage.run]
   source = ["ddd"]
   branch = true

The reasoning is that a line nobody executes is a line nobody has ever seen behave - and in
a code generator, an unexercised branch means an output nobody has ever looked at. Two
things follow for whoever meets the gate. Code that nothing in DDD reaches, such as a property
no caller reads, is deleted rather than given a test. And the paths that only a coverage run
points at - unreadable files, malformed json, a malformed ``-W``, odd float literals - have
their tests in ``tests/test_edge_cases.py`` rather than scattered through the suite that
describes behaviour, so that it stays plain what the gate alone guards.

Six suites guard things a type checker cannot. ``tests/test_layers.py`` walks the import graph
against a table of layers, which says which module may import which, and
``tests/test_backends.py`` holds rules beside it that do not, as described above.
``tests/test_cmake.py`` configures and builds the cmake module -
over the shipped example, over a collected project naming a plugin, over a hand written one
and over a project written to exercise the keywords of one call - with the ``cmake`` the
development requirements install, so that the module is held to
what it does rather than to what it says. ci runs it with the oldest ``cmake`` the module takes
as well (:ref:`continuous-integration`), for which a test, or a class of them, is marked
``needs_cmake_3_30`` where it registers a component or has the module collect them. Its story of
the build after an edit is told twice,
under Ninja, which the same requirements install, and under the platform's Makefile generator,
whose ``make`` no requirements file installs and the machine running the suite has to have on
its path: GNU ``make`` on Linux, and on Windows the ``mingw32-make`` of the MinGW whose ``gcc``
the suite compiles with, found beside that ``gcc``. On Windows, for a ``make`` that compares
files' times to the whole second, the story sets every file of its tree two seconds back after
each build under ``make``, all of them alike so that their order holds, rather than wait for
the clock: what it writes next, and what the build after writes, is newer than all of it. A
configure and a build cost seconds each, which makes that file nearly two thirds of the suite's
runtime and the one marked ``slow``, so the classes whose tests ask several questions of one tree
configure and build it once, in a class-scoped fixture, and each test reads one answer out of
what it left behind.
``tests/test_hardening.py`` holds one test per defect that once reached a customer-facing
artefact or verdict - a transposed a2l array, a header that does not compile, a legal name
rejected, a description file that ended the run with a python traceback - grouped by what was at
stake rather than by module. ``tests/test_documentation.py`` asserts that every check
identifier, every command, every object kind and every datatype is named in ``SPEC.md``, that
the reference pages list each check and each command, that the README invents no check that is
not registered, that each link of the README to a file or a directory of this repository, and
each relative link in the SPEC, points at one that exists, and that every link of the README
into the documentation names a page built from ``docs/``. And ``tests/test_transcripts.py``
re-runs the documentation: every ``$ ddd`` command a page runs over the shipped examples, and
the whole tutorial through ``bash``, has to print the lines the page shows beneath it. A page
that shows commands and runs none of them fails as well, unless each of those commands ends in
a comment marking it as an illustration, so that no page can quietly leave the harness by naming
files the examples do not ship. It is the stronger of the two documentation guards - a claim
about what the tool prints is checked against what it prints - so a reworded diagnostic fails
there first. What it does *not* run is counted rather than left to be discovered: a page that
runs one of its commands has the rest read as illustrations, and ``SILENTLY_SHOWN`` in that file
records how many such commands each page has, and ``PINNED_EXIT_STATUSES`` how many of the runs
pin an exit status. A page that gains one fails until somebody writes the new number down.

Every a2l the suite makes is read by ``tests/a2l_reader.py``, which refuses five kinds of fault:
blocks that do not balance, words outside every block, a name given twice in one space, a
reference to a record that is not there or not of its kind, and a ``MATRIX_DIM`` of fewer than
three numbers. One made in the process of the tests is read as it is made, through the hook
``tests/conftest.py`` sets on ``A2lBackend.generate``, and a test that made one with a fault in
it ends in an error beside its own outcome, naming the reader, the file and the fault. One that
another process writes, such as a build of ``tests/test_cmake.py`` or a run of a page's commands
in ``tests/test_transcripts.py``, is read with ``read_a2l``. ``tests/test_a2l_reader.py`` holds
the reader to the smallest text that breaks each of its rules.

The ELF fixtures
----------------

``ddd tool from-elf`` is tested against ten images of one C source - little and big endian, 32
and 64 bit, gcc and clang, DWARF 2 to 5, compressed debug sections and not, a static PIE - which
``tests/fixtures/elf/`` holds beside a manifest of what each image's own toolchain says about its
target: byte order, the signedness of ``char``, the sizes of ``long``, ``long double`` and an
enum, the alignment of a ``uint64_t``, and the section and size of every symbol - and what
``readelf`` says of each image as a file: its ELF type, the versions of its DWARF and whether
its debug sections are compressed. The reader's tests hold it to the manifest, never to itself.
``examples/firmware/firmware.elf`` is a copy of the Cortex-M4 image, for the transcripts of
:doc:`toolbox`. Beside the ten rows sit the negative inputs, each built by x86_64 gcc from a
small source of its own: DWARF type units at versions 4 and 5, gcc's link-time optimisation,
and a variable ``--gc-sections`` discarded - the images the reader refuses, or reads a way of
its own. Four more pin what it reports where an image holds more than one answer: two units that
state one name at one address in two ways, and one built without ``-g`` whose symbols are larger
than the description beside it; two sections a linker script overlays at one address; and a C++
unit, built by arm-none-eabi-g++, whose base class, static member and namespace the reader
refuses. In another, two units declare what a third defines, by a header that is out of date, and
in one more the variables of a module were made local before it was linked, beside an application
that has two of their names as well. Two link that module beside another application: one that
has all three names and is built with ``-g`` throughout, and one whose own variables are hidden,
which lld makes local too. One is linked with ``-Wl,-x`` by i686 gcc, whose linker drops the
symbols of the statics and leaves a local one of its own. The last four are clang's, from beyond
``-O2``: the blocks of variables it makes for Arm at ``-Oz``, one of which the linker discards, and
link-time optimisation, whole and thin, which writes a type two units use into one of them and
renames the symbol of what it moves.

The images are committed, so the suite needs neither Docker nor a compiler. They are built in
Docker, out of ``tests/fixtures/elf/src/``, by ``docker/build_elf_fixtures.py`` in the image of
``docker/elf-fixtures.Dockerfile``, a Debian image pinned by digest. Its packages are not
pinned, since a pinned version stops the build once a point release of Debian replaces it;
the manifest records the compiler that built each image instead:

.. code-block:: text

   $ docker compose run --rm elf-fixtures  # rebuilds every image and the manifest

The manifest holds a hash of every file the images are built from, and
``tests/test_elf_fixtures.py`` fails, naming that command, when one of them changed without a
rebuild. Commit what the rebuild writes.

The address fixtures
--------------------

``ddd generate a2l --image`` is held to five images of one DDD project, which
``tests/fixtures/addresses/`` holds: scalars, a structure nesting another, arrays of structures
in one and two dimensions, and structures mixing bitfields with the value members after them.
The project's c is what ``ddd generate c`` writes for it, committed beside it, and five rows
of the matrix above compile and link it - little and big endian, 32 and 64 bit, gcc and clang,
and ``i686``, whose ``uint64_t`` aligns to 4 and so lays the project out otherwise. The
manifest beside them is the toolchain's word, never the reader's: each variable's address
from ``nm``, and each member's offset from the compiler's own ``offsetof``, compiled into the
image and read back with ``readelf``.

Two steps rebuild them, because DDD and the toolchains live in different places:

.. code-block:: text

   $ python docker/build_address_fixtures.py --generate  # on the host: the c, symbols, oracle
   $ docker compose run --rm address-fixtures  # in docker: the five images and the manifest

``tests/test_address_fixtures.py`` regenerates the c with the current DDD and fails, naming
the first command, when DDD has come to generate other c for the project, and, naming the
second, when what the images are built from changed without a rebuild. A release needs
neither: the one line it changes in every generated file, the banner naming DDD's version,
is read as naming the version the committed files record.

.. _running-the-checks:

Running the checks
------------------

.. code-block:: bash

   python -m pytest              # the suite, the coverage gate and the documentation checks
   python -m pytest --no-cov     # quicker, while working on a single test
   python -m pytest --no-cov -m "not slow"  # the short loop: everything but tests/test_cmake.py
   python -m pytest --co         # what would run, reporting no coverage
   python -m ruff check .
   python -m ruff format .
   python -m mypy

``mypy`` runs in strict mode over ``src/ddd`` and ``tools/`` with the pydantic plugin;
``ruff`` lints the sources, the tests, the release machinery and the documentation
configuration with a line length of 100. The whole suite takes minutes rather than seconds, how
many varying with the machine - about six, in a fresh checkout, on the Linux machine it was last
timed on - so ``--no-cov`` and a ``-k`` are what a single test is worth running under, and the
whole of it is what a commit is worth running under. In between, ``-m "not slow"`` leaves out
``tests/test_cmake.py``, the one file marked ``slow``, and runs the rest without coverage in a
little over two minutes on that machine: the short loop. ci runs the whole suite, and no test is
left out of it by the ``addopts`` or by a workflow; its ``cmake`` job runs that one file again,
with the oldest CMake the module takes
(:ref:`continuous-integration`). Not ``-q``: the ``addopts`` in
``pyproject.toml`` carry one already, pytest counts them, and a second drops the summary - the
"N passed" line and the coverage total both - leaving the exit code as the only statement of
what happened. And ``--co`` runs no test, so ``tests/conftest.py`` has a run that only collects
report no coverage, though the ``addopts`` ask for it on every run: no table, and no gate that
fails it. The coverage plugin starts before any conftest is loaded, and clears the data file of the
last run as it starts, which ``--no-cov`` beside ``--co`` keeps. A run of one file that does run
its tests is measured as any other, and fails the gate.

Nothing in the suite skips, and a test in ``tests/test_documentation.py`` holds it to that:
no ``pytest.skip``, ``skipif``, ``importorskip`` or ``xfail`` anywhere under ``tests/``. A
test that skips reports success without having run, so what it covers is covered on somebody
else's machine and nowhere else. Two rules keep it so. A package a test needs is a development
dependency, as ``jsonschema`` is, which validates the examples against the committed schemas.
And a case needing something each platform makes in its own way gets it from a helper that
makes it on each: the platform changes the *spelling* of a second path to a directory, not the
behaviour under test, so ``tests/conftest.py`` offers ``directory_link``, a junction on Windows
and a symbolic link elsewhere, a path whose ``resolve()`` is another path on both.

``tests/test_documentation.py`` also carries the positive controls under the guards that read
the pages with a regex. A guard looping over what a pattern found passes when it found nothing,
so a sentence reworded until the pattern misses it would leave the suite green and the sentence
unheld. So each such guard has a test beside it asserting that the pattern still recognises
something - and the two transcript tests, which are parametrized over sets computed at import,
have one too, because pytest answers a parametrize over nothing with a skip rather than a
failure.

The repository also ships a small linux image, which is what the generated c code is
actually compiled with - a generator whose output no compiler has ever accepted is a
generator with no evidence behind it. Run it from a WSL shell, where docker speaks linux
containers:

.. code-block:: bash

   docker compose run --rm test        # pytest with the coverage gate
   docker compose run --rm coverage    # same, plus build/htmlcov/index.html
   docker compose run --rm lint        # ruff check, ruff format --check and mypy
   docker compose run --rm compile     # generate, compile, link and verify the symbols
   docker compose run --rm cmake       # build examples/cmake through cmake/Ddd.cmake
   docker compose run --rm docs        # build this documentation

The image serves ``ddd gui`` too: an earlier stage of ``docker/Dockerfile`` compiles the pages,
and only the pages reach the image, installed with the package - no node. A service runs the
working tree, though, and with it the pages compiled there, if any - except ``gui``, which clears
``PYTHONPATH`` to run the image's own code and pages instead, over the checkout's project files
still: an edit made in the browser writes back into the working tree, the file keeping its owner
and permissions although the service runs as root like every other. ``docker compose up gui``
builds the image first, from the cache when nothing changed, since the code it serves is the
image's, and starts it listening beyond the container's loopback and publishes the same port
number on the host's loopback, ``-p 127.0.0.1:8123:8123`` - a different one would misdirect the
Host header ``ddd gui`` checks - so the address it prints opens in a browser there. With Docker's
engine inside WSL, Windows reaches it through WSL's localhost forwarding, which is on by default.
``gui`` is started with ``up`` rather than ``run --rm``, because ``run`` does not publish the
port.

``gui-screenshots`` runs beside it: ``docker compose run --rm gui-screenshots`` photographs
every story of ``gui/`` and compares it with its reference image, and ``UPDATE=1 docker
compose run --rm gui-screenshots`` writes the references afresh. Playwright's own Linux
image, of the version ``gui/package.json`` pins, is the one place those images are made,
since Windows and Linux draw text differently. Node lives in that image, so the machine
running this needs none; its packages go into a volume of their own rather than the
checkout, and what the run writes into the checkout - the references, Ladle's build and
Playwright's results - is handed back to whoever owns ``gui/``, since this service too runs
as root.

The ``compile`` service is the one that keeps the c backend honest. It generates the demo
project, writes one translation unit per generated header that includes it twice - which
proves that every header is self contained and that its include guard works - compiles
everything with ``-std=c11 -Wall -Wextra -Wpedantic -Werror -Wconversion -Wshadow
-Wcast-qual -Wstrict-prototypes``, links all objects into one binary, and finally compares
``nm`` against ``ddd dump --format json`` so that every variable DDD promised is defined
exactly once and nothing else is. The last four steps run twice, once plain and once with
the conditional declarations enabled, so both states of a ``#if`` guarded variable are
covered. It renders the example templates, which is what makes them evidence rather than a
sketch: the set a project starts from is the set a compiler has accepted. ``TEMPLATES`` points
the service at any other directory, so a project can put its own templates through the same
treatment.

Building this documentation
---------------------------

.. code-block:: bash

   pip install -e ".[docs]"
   sphinx-build -b html docs build/docs/html -W --keep-going

Warnings are errors, which matters more here than in most projects: the reference sections
are generated from the sources - ``autoprogram`` renders the command line from the argument
parser itself, ``autodoc_pydantic`` renders the file formats from the contracts - so a
renamed option or a changed field cannot leave its documentation behind, and a reference
that no longer resolves fails the build instead of quietly disappearing from the page.

Two programs have to be on the path as well, and each fails visibly rather than silently
dropping a figure: ``dot`` from graphviz draws the entity relationship diagram of every model
on the pages of the :doc:`data contracts <data_contracts>` and of the
:doc:`data dictionary <data_dictionary>`, and ``plantuml`` draws the ``.. uml::`` diagrams.
Without a plantuml installation, ``docs/conf.py`` still names one, so the build reports a
warning per diagram - which under ``-W`` is a failure. Both are apt packages, and both are in
the image behind ``docker compose run --rm docs``, which carries the python requirements above
as well and is the way to build the documentation without installing any of it.

A machine with a plantuml jar and no ``plantuml`` launcher says so with two environment
variables, which nothing but ``docs/conf.py`` reads. ``docs/conf.py`` runs
``"<JAVA>" -jar "<PLANTUML_JAR>"`` when ``PLANTUML_JAR`` names a file, and the ``plantuml``
launcher on the path otherwise. ``PLANTUML_JAR`` is ``/plantuml.jar`` when it is unset, a file the
image does not ship, and ``JAVA`` is ``java``: set ``JAVA`` to the interpreter that is to run the
jar where ``java`` on the path is not that one.

The browser interface
---------------------

``ddd gui`` is a web server and a page shipped as one. The server is the package ``ddd.gui``, in
``src/ddd/gui/``: it holds the open project and answers a json api. The page is the TypeScript and
React project under ``gui/``, compiled into the pages that server sends. The parts that follow name
the pieces of both, follow one request from the browser to the disk and back, say what adding a
route, a plan or a screen takes, and give the rules the page keeps; the parts after them say how
the pages are built and checked, how the licences of what they bundle are walked, and how the
projects ``ddd gui`` is measured on are generated.

The pieces
~~~~~~~~~~

``ddd.gui`` has a module for each part of the server's work:

* ``server.py``: the web server - the addresses it listens on, the compiled pages, the sign-in at
  ``/open`` and the checks a request meets before the api sees it - and ``run``, which ``ddd gui``
  calls to serve until it is interrupted;
* ``api.py``: ``Api``, which answers each request of the api from the session as a ``Reply``, and
  ``ROUTES``, the table of every route it answers;
* ``routes.py``: what a route is (``Route``), what it does besides answering (``Policy``), and how
  a request's query string is split into one value per key, a key given twice refused
  (``one_value_each``);
* ``contract.py``: every body a request to the api carries and every answer the api gives, as
  pydantic models, and ``api_schema``, the one json schema of them the page's types are generated
  from;
* ``queries.py``: the model each route reads its query as, a model for each action of a plan route
  that takes several;
* ``session.py``: ``Session``, which holds the open project, its analyses, its edits and the stack
  of their undos, and runs the two threads ``ddd gui`` starts it with, one analysing the project
  and one watching its files;
* ``derived.py``: what the api works out from one revision, once for that revision rather than once
  for each request;
* ``depth.py``: how deep json may nest in a request and in an answer, and ``written``, which every
  answer is written through;
* ``compare.py``: the Compare tab's answer, made by ``ddd.deliveries.compare_deliveries``, the
  function ``ddd compare`` calls too.

The page is the folders of ``gui/src``, in the order of the layers ``gui/src/layers.test.ts``
holds, a file of each importing only from its own folder and the folders before it:

* ``generated``: ``api.ts``, the TypeScript types of every request and answer, which
  ``npm run schemas`` writes from ``api_schema`` and git ignores;
* ``api``: what the page sends the server - ``client.ts``, a function for each route the page asks,
  over ``request``, which sends the token with every request; ``revisions.ts``, which follows the
  open project's state, and ``asking.ts``, how soon that follow and the root's ask for the session
  are tried again after a failure, and what the page says meanwhile; the sign-in, ``signIn.ts`` and
  ``token.ts``; and ``types.ts``, the generated types under the names the page imports;
* ``lib``: what the page decides, each decision a function the unit tests call, among them what a
  tab draws of an answer, the edit a preview comes to (``plans.ts``) and the address of each screen
  (``route.ts``);
* ``state``: what the page remembers between answers - its own edits (``edits.ts``), the one way it
  writes an edit or an undo (``writing.ts``), and where a reader dragged each module of the Graph
  tab's canvas (``positions.ts``);
* ``ui``: the controls the screens are built from, React Aria's widgets wrapped once among them;
* ``hooks``: what joins the folders before it to React and to the document, among them the open
  project's state as it is followed (``useProjectState``), a tab's last good answer (``useKept``)
  and the wait before what a reader types is asked of the server (``useDebounced``);
* ``components``: the views, each ``*View`` a picture of its props, the smaller pieces they are
  drawn from, and the stories beside them;
* ``screens``: the screens and panels, which ask the server for what they show - all but
  ``ProjectPage``, which draws the state the root hands it - and draw it with the views and the
  controls, and ``useOffers``, the plan-and-Apply machinery of a panel of several writes, which
  the unit's, the type's, the constant's, the section's and the raster's panels share;
* ``app``: the root, ``App``, which draws the screen the address names inside the page's only error
  boundary (``ErrorBoundary``), and ``sheets.ts``, which asks again, before the page is drawn, for
  any stylesheet that failed to load;
* ``main.tsx``: what makes the query client, signs the page in and draws the root.

Beside the layers, ``gui/src/stories`` holds the fixtures the stories draw from and
``gui/src/styles`` the stylesheets. Beside ``gui/src``, ``gui/e2e`` holds the journeys and the
fixtures that serve them a project, ``gui/screenshots`` the spec that photographs every story and
the reference images it compares them with, ``gui/scripts`` the two scripts ``npm run schemas`` and
``npm run build`` run (``schemas.mjs``, ``licenses.mjs``), and ``gui/bench`` the page half of the
benchmark.

A request's life
~~~~~~~~~~~~~~~~

A request meets ``ddd.gui.server`` first, whose edge is a few rules. ``ddd gui`` listens on
``127.0.0.1``, or on every interface where ``--host 0.0.0.0`` asks it to answer a container's host
(``SERVED_ON``). On loopback it also holds ``[::1]`` at the same port, so that a browser opening
``localhost`` reaches it whichever address it tries first: where the system has no IPv6 loopback it
serves without that hold, and where the hold cannot otherwise be made it does not start
(``_held_beside``). It answers a request that names its own host and port, and no other. A request
a browser marks as sent from a page other than this server's own is refused before it reaches the
pages or the api, ``GET /open`` aside; a browser arriving at one of the pages from elsewhere is
shown, in its place, a page telling the reader to open the address ``ddd gui`` printed. Outside
``/api/``, a ``GET`` is sent a file of the compiled pages, or the page itself, whose router draws
the screen the path names, and a request of any other method is refused, the sign-in's
``POST /open`` aside. The page signs itself in: opened at the address ``ddd gui`` printed, or at
the one-time address it hands the browser it starts, it posts the token or the code that address
carries to ``POST /open``, keeps the token it is answered, and sends it as
``Authorization: Bearer`` with every request to the api, which refuses a request without that
token; a page refused so shows itself signed out. A ``POST`` must come from this server's own page,
as json, with a body no longer than its route takes: ``EDIT_BODY`` for ``POST /api/edit``,
``OPEN_BODY`` for ``POST /open`` and ``MAX_BODY`` for any other. The security page,
:doc:`gui_security`, gives each rule its reason, says what ``ddd gui`` trusts and what it leaves
open, and holds the :ref:`table of every route <gui-security-routes>`.

Past the edge, every path under ``/api/`` is handed to ``ddd.gui.api.Api.handle`` with its query
and a ``POST``'s body. Nothing in ``ddd.gui.api`` reads a socket: ``tests/test_gui_api.py`` asks it
directly, with no server. ``handle`` looks the path and the method up in ``ROUTES``, each row a
``Route`` of ``ddd.gui.routes`` naming the model its query is read as, the model its body is read
as, the ``Api`` method that answers it, and its ``Policy``. It refuses the first fault it finds - a
path the api does not have, ``404``; a method the path does not take, ``405``; a key given twice,
or a query or a body its model refuses, ``400`` - and only then calls the method, with the query
and the body as their models read them. The method answers a ``Reply``, a status and a json body:
an answer written through ``ddd.gui.depth.written``, or a refusal,
``{"error": ..., "message": ...}``, whose code is one of ``ddd.gui.contract.RefusalCode`` for the
page to tell apart and whose sentence is the one it shows.

The api answers from the session, ``ddd.gui.session.Session``, which holds the open project. A
``Revision`` is one analysis of it, numbered and never changed once made, holding among the rest
the files the analysis read, each with a fingerprint of its bytes, its findings, the build records
it could not use, what it resolved the project to, and the navigation index of the project's
names. The analysis is the language server's own, run one at a time on a thread of the session's,
which shares one interpreter with the requests answered meanwhile, and the edits that land while
one runs are analysed together by the next; another thread looks at the size and the time of last
change of each file every second, and asks for an analysis when either has changed
(``Session.poll``). A route that answers from the project takes its newest revision
(``Session.current``), and is refused ``no-project`` while none is open and ``analysing`` until its
first analysis has landed. What a route would otherwise work out again from that revision at every
request, such as each file's description and the findings grouped by file and sorted in the
Findings tab's order, ``ddd.gui.derived`` works out once for it.

Everything the session says at one moment - the project open, its newest revision, whether an
analysis is wanted or under way, why the last one failed if it did, and the edit on top of its undo
stack - is one ``Snapshot``, numbered by a version that changes whenever any of it does. The page
follows it a request at a time: ``GET /api/state`` with ``?after=`` the version it last saw is held
until the version moves past it, ``WAIT_SECONDS`` run out or the page goes away, and asked again
the moment it is answered (``followStates``, in ``gui/src/api/revisions.ts``, which
``useProjectState`` runs). Every query of the open project's answers is keyed on the revision the
state names, so the screen on view asks afresh for each new revision, and a tab or a panel passing
``placeholderData`` goes on drawing the answer it had while the next one is read.

A change starts as a plan. A screen asks the plan route of its family - ``GET /api/unit-plan``,
``/api/type-plan``, ``/api/declaration-plan`` and the others - with what the reader chose, and the
route's method asks the module that plans that family, against the newest revision, for a
``ddd.plans.Plan``: the operations each file takes, on json pointers. ``Api._answered`` answers it:
the plan's refusal, as its module made it, save that a ``stale`` one is answered ``analysing``
where a file the plan read was written by an edit made since the revision's analysis began; a
refusal where the plan would write under the build tree the project's description is generated in
(``generated``), or into a file such an edit wrote (``analysing``); and otherwise a ``PlanReply``,
each file's operations with the fingerprint the analysis read it at and the lines they would
change, worked out by the edit engine without writing anything (``ddd.project_units.previewed``).
Every plan route answers so but two, the Files tab's (``GET /api/files-plan``) and a variable's
settlement (``GET /api/settle``), which answer more beside it. The screen says which files the
change touches and shows their lines under "Show changes" before the reader applies it.

Apply posts the preview's changes as they are. ``planEdit``, in ``gui/src/lib/plans.ts``, turns the
preview of a plan, of a settlement or of a fix into the ``Changes`` ``POST /api/edit`` takes - each
file's operations with the fingerprint the preview carried - under a label for an undo to offer,
and ``writeEdit``, in ``gui/src/state/writing.ts``, posts them, the page's only path for an edit.
The session refuses, before a file is touched, a change ``ddd gui`` does not make - a write to a
file that is not one of the open project's descriptions, a change of which plugins the descriptions
name, a write under a generated build tree, a file created where the next paragraph does not allow
one, under a name some system cannot create or of a kind ``ddd gui`` does not create - and
``ddd.editing.apply_changes`` writes the rest, refusing the edit as ``stale`` where a file no
longer holds the bytes its fingerprint names. An edit is answered with its number as soon as it is
written, before its analysis, and goes on top of the undo stack. ``writeEdit`` notes that number
(``ownEdits``, in ``gui/src/state/edits.ts``), and the page says its findings are updating while an
analysis is wanted or under way and until the state's revision includes the page's own last edit
(``updatingOf``, in ``gui/src/lib/updating.ts``). How the engine writes the files, and puts them
back, is the rest of this part.

A change whose ``fingerprint`` is ``null`` creates its file, one ``set`` of the whole document at
the root pointer, and is refused as ``stale`` if the file exists by the time the edit is made. It
is staged and renamed into place like any other write, and taken away again if a later file of the
same edit fails. The session of ``ddd gui`` accepts such a change only beside the open project's
description, and only when the same edit's change to that description leaves the new file among its
``includes``; any other is refused as ``invalid`` before anything is written. Where a build
generates that description - the ``ddd-build.json`` beside it naming it, as ``ddd_generate()``
leaves one without ``PROJECT`` - it accepts none, nor any change of the description or of
another file under the build tree it is generated in, each refused as ``generated``: the build
writes the description again at every configure, and which files belong to the project is
``ddd_add_component()``'s to say. That tree is the nearest directory at or above the record
holding a ``CMakeCache.txt``, unless the source tree that cache names lies under it, as an
in-source build's does, and the description's own directory otherwise. What
says a description is not generated is its record's ``origin`` key, ``given`` where
the description was handed to ``ddd_generate()`` as ``PROJECT``, so that a description given
with an ``OUTPUT_DIRECTORY`` of its own directory, the record written beside it and naming it,
is not taken for one the build generates. Any other record is the build's, a record without the
key included, which is every record of a collected description and every one a module wrote
before the key: a project given with such a record beside it stays refused until the build is
configured again. The file it creates takes the mode, and where the process may set them the
owner and group, of the project description beside it, so ``ddd gui`` running in a container
leaves the developer a file of their own rather than root's.

Every write of the engine, an edit's and an undo's alike, looks at its file once more after
the stage is written and right before the rename - or the removal, for a file an edit
created. A file that no longer holds the bytes the write was made from, or that exists
where the write creates it, was changed by somebody else since the edit read it, and is
refused as ``stale`` rather than overwritten, taken away or brought back; the files
already written are put back, each one that still holds what the write left. A save landing
in the instant between that last look and the rename is still written over, no lock the file
systems offer closing that moment; and a file another writer creates there in that instant is
replaced, the rename taking whatever holds the name, where a write that refuses a name already
taken would close it. ``stale`` says that every one went back - the page tells a person that
nothing was written - and where one could not, the refusal is ``unwritable`` and its sentence
names the files it could not put back.

A file this process may not write is refused ``unwritable`` before the first file of an edit,
or of an undo, is staged, on every system: one with no permission to write it at all - a
mode of ``0444``, which is what Windows' read-only flag reads as - for root as for anyone, or
one the system says this process may not write, as it does for a file of another user's or on
a read-only mount. On Windows that question reads the read-only flag and nothing else,
``os.access`` leaving a file's permissions unasked: a file they forbid this process, or one on a
share that keeps no such flag, passes it, and the edit is refused when that file's stage cannot
replace it, once its retries are spent, with every file renamed before it put back. Left to
the rename, the two systems would differ: Windows refuses to rename a stage over a read-only
file, after a second of retries, and Linux, where a rename asks the permission of the folder
and not of the file, would write the file through and keep it read-only. A stage that is to
take a file's access is created ``0600``, for its owner alone, and a stage a write refused is
made writable before it is taken away, Windows not deleting a read-only file.

An edit stages every one of its files before it renames any. The stages are written and
closed, then synced together - on up to ``SYNC_WORKERS`` threads, a sync waiting for the disk
and a disk taking many at once, where one after the other would cost milliseconds a file - and only
then renamed, one file after the other, each given its file's access and its file looked at
once more right before. A sync the file system has none to offer, ``EINVAL`` or ``ENOTSUP``,
is let by, and any other error refuses the write; one that fails refuses the edit before any
file is renamed. An undo is written the same way, the file an edit created taken away in its
turn; only the put-back of a write that is refused - the files already renamed, or the ones an
undo had put back - writes one file at a time, each stage synced as it is made, as it is rare.
What an edit is made all at once against is a refusal and not a stop: a server killed while it
writes - a closed terminal, a ``kill`` - can leave some of the files it had renamed as the edit
made them, the others as they were, the stages it was writing beside them, and nothing to undo
once it is started again, and ``Changes`` in ``ddd.gui.contract`` says so. On a journaling
file system that has a sync to offer, a power cut leaves each file as it was or as the edit
made it, and not empty.

Undo is the same engine read backwards. ``ddd.editing.apply_changes`` answers a
:class:`~ddd.editing.Written` per file - the bytes it held before, ``None`` for a file the
edit created, and the fingerprint of the bytes it left - and ``ddd.editing.restore`` writes
those back through the same staging and sync, taking away again a file the edit created and,
when one file of several cannot be written, writing the ones already put back forward to what
the edit had left them. ``ddd.editing.unchanged`` is what says an edit may still be put back: a
file whose bytes are no longer the ones it left is somebody else's now, and the whole undo
is refused as ``stale`` rather than half of it applied, as it is for a file that cannot be read.
Where a file the edit wrote is gone, or holds other bytes, the disk has moved past that edit, so
``Session.undo`` takes it off the stack with the refusal - as ``Session.preview_refused`` does
where the preview meets it first - and the edits under it come within reach. One whose files
only could not be read, or written - a permission, a handle held without sharing, a full disk -
stays, for the file to be mended and the undo asked again. The session keeps one stack of
``Undoable`` entries per open project, numbered as it pushes and capped at ``MAX_UNDO`` - fifty -
entries, each labelled by the screen that applied it; ``POST /api/edit`` takes that label,
because only the screen knows that the edit was "the rename of 'rpm' to 'RPM'".
``GET /api/state`` carries ``Session.undoable``, the top of the stack, so the control
appears without a request of its own, ``GET /api/undo`` previews it - the lines each file
would get back, and no operations, since an undo is bytes the server is holding rather than
an edit the page composes - and ``POST /api/undo`` calls ``Session.undo``. Both name the entry by
its own number, ``?at=`` and ``at``, and both refuse one that is no longer the top
(``Session.to_undo``), so that two windows cannot put back each other's changes, nor take one off
the stack for the other. The stack lives in the running server and nothing of it is written into
the project.

.. _adding-a-route:

Adding a route
~~~~~~~~~~~~~~

A route of the api is a row of ``ROUTES``, and a route the page asks has a function of the page's
client besides. Adding one takes:

#. its models in ``ddd.gui.contract``: what it answers, and the body of a ``POST`` that takes one,
   listed in ``_ENDPOINTS``, which ``api_schema`` publishes - ``tests/test_gui_contract.py`` fails
   on a model of the module the published schema does not reach;
#. its query, a model of ``ddd.gui.queries`` - ``NoQuery`` where it takes none, and one model over
   a model for each action where a plan route takes several - listed in ``_ENDPOINTS`` as well, so
   that the page builds the query with a type of its own
   (``test_every_query_model_is_published_to_the_page``);
#. its method on ``Api``, taking the query and the body as their models read them and answering a
   ``Reply``: its answer written through ``written``, a refusal through ``_error``, and a plan's
   through ``_answered``;
#. its row in ``ROUTES``, its ``Policy`` setting ``writes``, ``opens``, ``runs_plugins`` and
   ``waits`` as the route needs - ``TestTheRouteTable``, in ``tests/test_gui_api.py``, lists every
   route in its order with its policy, and the routes that take a body;
#. where it writes a file, two things: what it writes and when, in ``SPEC.md``, section 7.4, which
   says it of all that ``ddd gui`` writes; and its row in the list of the routes that write, in
   ``TestWhatAProjectMayRelyOnFromDddGui`` of ``tests/test_documentation.py``, which fails on a
   route set to write that the list lacks;
#. its row in the security page's :ref:`table of every route <gui-security-routes>`, which
   ``tests/test_gui_docs.py`` reads against ``ROUTES``, its policy included;
#. where the page asks it, its function in ``gui/src/api/client.ts``, through ``request`` and typed
   by what ``npm run schemas`` writes into ``gui/src/generated/api.ts`` from ``api_schema``: once
   they are written again, ``npm run typecheck`` fails wherever the page and the contract disagree.

The server needs nothing more: ``ddd.gui.server`` hands every path under ``/api/`` to
``Api.handle`` once the request has passed the edge, its body read up to ``EDIT_BODY`` for an edit
and up to ``MAX_BODY`` for any other.

.. _adding-a-plan:

Adding a plan
~~~~~~~~~~~~~

A new plan, and a read model a tab draws from, goes into the edit layer, which speaks no protocol
and answers no request: a front end asks it, and turns what it answers into a reply of its own. A
unit's change and a variable's settlement are planned in the language server's shared half instead
(``ddd.lsp.units``, ``ddd.lsp.edits``), the language server and ``ddd gui`` both asking them. The
module's row in ``tests/test_layers.py`` puts it among the edit layer's modules, and the ``edit``
row of the table under *Layers* names it, as another test there requires. A plan is a
``ddd.plans.Plan``, a ``PlannedEdit`` for each file in the order of their paths, each the edit
engine's operations on json pointers, a file the plan creates being written whole by a single
``set`` at the root; or it is refused with a ``PlanRefusalError``, its code one of
``ddd.plans.PlanRefusalCode`` and its sentence the one the page shows. It is planned against the
revision's navigation index and the documents of one read cache, which its preview is then made
from, so that the lines shown are those of the text the plan read. Its route answers it through
``Api._answered`` as a ``PlanReply``, and a test file of its own, ``tests/test_<module>.py``, holds
what it plans and what it refuses with no server running. The paragraphs below take the plans and
the read models there are, family by family.

A change to the project's units - a rename, an addition, a description, a removal, an
adoption - is planned once, in ``ddd.lsp.units``: the operations ``ddd.editing`` takes, on
json pointers, file by file, or a refusal naming the file it concerns. The language server
renders a plan as the text edits of ``F2`` on a unit and of its two quick fixes on
``unknown-unit``; ``ddd gui`` previews the same plan and posts its changes, unchanged, to
``POST /api/edit``. Neither client decides on its own what a rename or an adoption does, so
the two can never disagree about it - as ``ddd.lsp.edits.settle`` already does for a
variable's keys, one rule the language server's reconcile quick fix and ``ddd gui``'s
variable panel both read.

That rule includes what the project would say of the declaration once a key is written, as far as
the declaration and the type it names can say it. A rule between keys - an enumeration, or a table
that does not interpolate, wants an integer datatype, a string a byte, one dimension and no unit -
is held by the models and by no
list of keys, and the analysis files three more ``schema`` findings from the declaration and its
type: limits derived from a datatype and a conversion that are not finite on a declaration stating
none of its own, a shape past the caps by its numbers alone, each constant it names counted as
one, and, for a declaration naming a string type, anything but one dimension and no display
format. ``settled_at`` asks all of them, of the
definition as the key would leave it
(``ddd.lsp.edits.loading_problem``, over ``ddd.models.definition_problem``, which
``ddd.declaration_plans`` asks of a declared object too), told what the project's types fix by
``ddd.lsp.edits.type_conversions``; the analysis takes each rule from the models, so that the
sentence is one. What needs more of the project - whether a type or an axis it names is declared,
the number a constant a shape names comes to, the leaves of an array of structures, the elements of
a map over its axes, a plugin's ``extensions`` - is not asked, and stays a finding of the next
analysis. A declaration whose answer is a problem is ``Unsettled`` with the reason ``load``. A text
``json.loads`` takes and the loader refuses - a key written twice, which an editor's buffer may
hold - is such an answer as well, in the loader's words, and never an exception. The rule
also says who states a key a declaration may leave to another - one that ``definition-mismatch``
leaves out of its comparison wherever one side is silent: ``limits``, the one key
``ddd.lsp.edits.DEFERRED_KEYS`` holds. Given a value where no declaration states it, the key is
written on the declarations that produce the variable alone, and no reader is touched, each
still leaving the key to its producers; where none produces the variable, it is no
declaration's place to state the key, and ``settle`` answers every declaration ``Unsettled``
with the reason ``unproduced``, which ``ddd gui`` refuses as ``invalid``
(``ddd.variables.SETTLE_CODES``), saying that no declaration produces it. Every button
- a quick fix, and the page's fix of a ``definition-mismatch`` - is built from
``reconciliations``, so none of them leaves a file unable to load by what is asked: the editor
leaves such a declaration out of an action that reaches several, as it leaves out one a type
fixes, and the page drops a fix that cannot reach every declaration. The variable's panel is the
one client that chooses otherwise: ``GET /api/settle`` settles with ``withholding=False``, its
reader chose the value, and ``unloadable`` in its reply says which declarations would not load and
why, in the sentence ``ddd check`` files as ``schema`` once the change is written. The page draws
each sentence as it comes, above Apply, which stays available: ``unloadableOf``, in
``gui/src/lib/plans.ts`` and under the page's own tests, says which.

What a key of a variable offers the panel is worked out in ``ddd.variable_keys``: per key,
and per declaration, whether that declaration's kind has the key at all and whether it
must state it - ``ddd.models.definition_keys``, plus the storage keys a declaration cannot
be left without - beside the values in play, one entry per value however its file spells
it, the components stating it and whether one of them produces the variable. It says which
field chooses the key and what that field names: the eleven datatypes, the project's
types, its declared constants, or its axes and measurements, which the navigation index
records as it reads each declaration's kind. ``GET /api/variable`` answers those beside
the declarations themselves, ``GET /api/type`` answers the offer of each key of a scalar type,
and ``GET /api/declarable`` the offer of each key of every kind of object a component may add,
with no value in play (``ddd.declaration_plans.form_for``); ``GET /api/settle`` settles any of
the twelve keys of ``ddd.lsp.edits.PROPAGATED_KEYS``, the unit among them.
``ddd.value_identity.same_value`` decides when two spellings are one value - a conversion
through the models and an enum by its name, limits as the numbers they resolve to, compared
exactly as ``definition-mismatch`` compares them and never as the doubles nearest them,
everything else its canonical json text, anything the models refuse outright falling back to
that text - so the panel's values in play, ``definition-mismatch`` and what
``GET /api/settle`` previews can never disagree about one.

Where a finding leads is answered once, in ``ddd.finding_routes``, from the finding's own check,
file and pointer, together with the file's own kind and whether it loaded: the variable a
declaration is about, or the values grid of the object whose producer's ``init`` the finding is
in; the unit ``unknown-unit`` or ``duplicate-unit`` is filed at, in a component, a type
or a vocabulary's entry; the constant, the section or the raster whose entry the finding is in;
in a component, the constant ``unknown-constant`` or ``dimension-value`` names, the raster
``unknown-raster`` names and the section a definition's ``section`` key names - but
``consumer-storage``, ``consumer-raster`` and ``raster-kind`` lead to the variable, at whichever
name they are filed; the type an entry declares; the entry of the project's
includes or the whole file the finding is about; or the component the finding is filed on - and
nothing for a finding with nowhere to go, a file that did not load or one of a kind the page has
no screen for among them. ``GET /api/findings``, ``GET /api/variable``, ``GET /api/unit``,
``GET /api/type``, ``GET /api/constant``, ``GET /api/section``, ``GET /api/raster``,
``GET /api/values`` and ``GET /api/compare`` all carry that answer on every finding they list -
``GET /api/compare`` on its candidate's findings alone, since the baseline's carry none.
``ddd.finding_fixes`` plans
the fixes a finding carries (``fixes_for``), and two checks have any. A ``missing-id``
finding's identity is the one fix a finding has nowhere else to offer, from the same walk
``ddd.identity.unstamped`` gives ``ddd id`` and the language server's own quick fix, written as
the operations ``POST /api/edit`` takes rather than as a text edit - the operation ``ddd id``
hands the engine too (``ddd.identity.stamp``). A ``definition-mismatch`` finding carries a
reconciliation for a key its declaration disagrees on, in the one direction that sides with its
producer - a reader brought to agree with its producer, or a producer's value given to its
readers - and none where that direction does not exist, as where the variable has no single
producer (``reconciliations``, with ``owned=True``), nor one that cannot reach every
declaration or would change none: the variable's panel settles the key the other way, or to a
value its reader chooses, where ``settled_at`` has every declaration take it. ``GET /api/fix``
previews every fix of a finding, as ``GET /api/settle`` previews a settlement.
``ddd.lsp.edits.settle`` compares what a value means rather than its text, by the same
``ddd.value_identity.same_value`` that groups the panel's values in play, so a declaration that
already means what is being settled is left as it is. The rule is there alone, for ``ddd gui``
and the language server alike.

The types a project declares are read by ``ddd.project_types`` and changed by
``ddd.type_plans``, the pair ``ddd.project_units`` and ``ddd.lsp.units`` already make for
units. Neither indexes anything new: ``ddd.lsp.navigation.Index`` records every type's entry
and the header of each external one, every declaration and member naming one, and every c
identifier the project has spent, and what a type *says* is read from the document at its
entry. A rename is the editor's rename - ``rename_sites`` says which strings it rewrites,
``named_by_a_header`` why an external type is not renamed at all and ``rename_problem`` why
a name may not be used, so the tab and the editor cannot disagree - planned as edit-engine
operations rather than the text edits ``rename_edits`` answers, the way the identity fix
does. ``GET /api/types`` lists them, ``GET /api/type`` answers one with its uses and its
members, and ``GET /api/type-plan`` previews a change of either kind as ``PlanReply``, which
the page applies through ``POST /api/edit`` and the undo puts back. A key set is asked of the
models as the entry would be left, as ``settled_at`` asks of a definition:
``ddd.models.type_problem`` validates the entry by its ``type`` and, for a scalar type stating no
limits, holds the limits its datatype and conversion derive finite, as the analysis does, and
``set_key`` refuses what it refuses, ``invalid``, in the models' words. It is asked of the entry
as it stands too, and an answer the change leaves as it was refuses nothing: a type the analysis
refuses already is planned a change leaving that refusal as it was, and one mending it.

``ddd.declaration_plans`` sits beside ``ddd.type_plans`` and ``ddd.project_units``: a
component may add a declaration of a variable the project already declares or of a new
object of one of the six kinds, and its three verbs take a file, a name and a scope to
read one; a file, a scope and a definition to declare one; and a file and a name to
remove one. A fourth, ``describe_declaration``, sets or takes away the ``description`` of
that file's own declaration and of no other, two components describing one variable in
their own words. A variable another component declares ``local`` is not one it may read:
``Index.producers`` counts a local among the producers of a name, so ``scopes_for`` asks the
scope each declaration states instead and answers none, ``declarable`` leaves the name out,
and ``read_object`` refuses it in any scope, since a declaration beside a local is the
``local-conflict`` the analysis reports whatever its scope.

``ddd.object_values`` sits beside ``ddd.declaration_plans`` and ``ddd.type_plans``: what
one object's grid shows - its kind, datatype, unit, conversion, resolved limits, shape,
values and the breakpoints of the axes it is laid against - and what changing one cell of
it takes: an edit-engine ``set`` at the element's own pointer where the file already holds
an array, or of the whole ``init`` where it states one value for every element or none at
all, written into the file that produces it either way. ``set_cells`` plans the cells
typed into the grid where more than one of them sets an element: a ``set`` at each one's
own pointer, in one edit, so that what nobody typed stays as the file writes it, its
spellings and its layout too - or, where the array is not written yet or is too short for
one of them, the whole ``init`` with each of them set in it, as for one cell. It refuses
what ``set_cell`` refuses, in the same order, and a scalar besides, saying it has no cell
for a value to sit in, where ``set_cell`` sets its one cell; and it names every cell past
the shape or holding a value its datatype cannot hold, as ``set_values`` names a table's.
``set_values`` sits beside ``set_cell`` for a whole table pasted at once. The shape is
checked here too, because
the page that already checked it is not this function's only caller, and every element
is weighed by the same ``_acceptable``, a refusal naming up to five that fail - each
with its own reason, since a block can fail two checks at once - and, beyond that, how
many more, rather than stopping at the first. It always plans one
``set`` of the whole ``init`` regardless of what the file held before - one line for a
curve, whose ``init`` sits on a line of its own, and one line per row for a map, whose
``init`` is written a row to a line. A shape of more than two dimensions is refused
rather than drawn a dimension short, a grid being rows of cells and nothing deeper; and
a name that is not produced by exactly one declaration answers its grid read-only,
because the values and the owner are the analysis's own
producer's and ``Index.producers`` need not name that same declaration first. A name the
project declares and has no grid for is refused ``invalid`` by ``GET /api/values``, in a
sentence saying why (``no_grid_because``), and only one nothing declares ``not-found``. The
raw count a physical value comes to is the page's to work out, exactly, in
``gui/src/lib/numbers.ts`` (``rawCount``), an exact half going to the even count, as
``ddd.models.round_physical`` rounds the digit it keeps. It works out neither from the other
under a table of points, so an object under one, or against an axis under one, is shown and
taken in raw alone (``rawOnlyNote``, ``gui/src/lib/objectValues.ts``). A whole number the page
sends at or past 2^53 may be one it rounded, so a 64 bit integer is refused it here too, as a
value (``_acceptable``) and as a limit (``limits_refusal``).

``ddd.component_table`` reads the rows ``GET /api/component`` answers for a component's
table, one for each declaration of its interface. One field of a row is put together there:
the shape text - the declaration's dimensions joined by a multiplication sign, the kind's own
word for an axis, a curve or a map, or ``scalar`` for a number. The module is the one home of its
rule, and the page's table draws the text as it comes. Every other field is asked of the code that
already answers it. Each declaration is read as a variable's panel reads one
(``ddd.variables.declared_at``), and its unit is what it says of ``unit`` there - its own, or
the one the type it names fixes. Its dimensions are spelled as the Types tab spells a member's
(``ddd.project_types.dimension_texts``). Whether the type it names holds a number is read from
the kind the Types tab gives that type (``ddd.project_types.listed_kind``). Whether its grid
opens is asked of ``ddd.object_values.grids_opening``. The flag says that ``GET /api/values``
answers with a grid that has a cell to draw: not a refusal, not text, and with a shape or a row. So
it says no while the project has no dictionary, where ``grid_of`` refuses a name (an init that does
not fit its shape, a declaration the analysis dropped) and where what it would answer has no cell to
draw - a text init, or a list for a declaration of no shape, which ``grid_of`` lays out by the same
rule (``_states``) - and a row with no shape text opens none, a button needing its label. A grid
holding a whole number at or past 2^53, which the page cannot show exactly, still opens, and says
why it draws none. A variable produced in more than one place keeps its button; only an edit of it
is refused. The route reads the file once, as ``GET /api/file`` reads it, and draws the rows from
the text that read judged (``ddd.ranges.document_of``), or refuses the file, or says why it was not
read, in that route's words.

``ddd.file_plans`` reads the entries the Files tab lists, the project description's own
``includes``, by the loader's rule (``included_entries``), and plans the tab's three changes of
them. ``GET /api/files`` reads them afresh at every request, a pattern expanded on the disk as it
stands, because no revision yet holds a file new to one. It answers the files each entry names, and
how many findings are filed on the entry itself. What the analysis made of a file - its kind,
whether it loaded, its findings - is in ``State.files``, where a plain path to no file stands as
one of kind ``unknown`` that did not load, and the tab joins the two on the path (``rowsOf``, in
``gui/src/lib/files.ts``). The answer also carries the kinds New file creates (``CREATABLE``), so
that the page keeps no list of its own. The tab asks for its entries again while the edit it has
just written is being analysed, and until they show the change it draws that change from the plan
it applied (``filesHoldOf``, in ``gui/src/lib/filesHold.ts``).

.. _adding-a-screen:

Adding a screen
~~~~~~~~~~~~~~~

A screen is a file of ``gui/src/screens``. Where it asks the server for its answers, it does so
with TanStack Query's ``useQuery``, through the functions of ``gui/src/api/client.ts``, every query
of the open project keyed on the revision the state names: with ``placeholderData`` a tab keeps the
answer it had on screen while the next is read, and with ``useKept`` its last good one where the
read of a new revision fails. Where it writes an edit or an undo, it does so through ``writeEdit``
and ``writeUndo``, so that the heading hears of every write. What it decides - what an answer means
for what is drawn, which control is offered, what typed text asks of the server - belongs in a
function of ``gui/src/lib``, what it remembers between answers in ``gui/src/state``, and a new call
to the server in ``gui/src/api``: the three folders the unit tests' coverage gate holds. What it
draws belongs in a view of ``gui/src/components``. A ``*View`` is a picture of its props, handed
everything it shows and asking nothing of the server, so that a story, in a ``*.stories.tsx``
beside the view, can draw each state of one with no server running. A new address is a ``Route`` of
``gui/src/lib/route.ts``, read off the location by ``parseRoute`` and written by ``hrefOf``, and
``App``, in ``gui/src/app/App.tsx``, draws the screen it names. The screen's journeys go in
``gui/e2e/`` and drive it in a browser against a real ``ddd gui``: *Checking the pages*, below,
says how they are run and what the fixtures that serve them provide.

React Aria Components is the widget library the screens are built from, wrapped once in
``gui/src/ui/`` - Button, ComboBox and Table over its own primitives, Chip, Banner and
LinkTabs beside them, and Panel around a Button - under the tokens of
``gui/src/styles/tokens.css`` and the rules of ``gui/src/styles/ui.css``, and a screen takes
none of its widgets from anywhere else. React Aria's press handling injects a ``<style>``
element that the page's Content-Security-Policy forbids, so ``gui/public/pressable.css``,
linked from ``gui/index.html`` under the id ``react-aria-pressable-style``, stands in for it;
a React Aria upgrade must check the rule still matches the one React Aria would inject.
``npm run ladle`` serves every story with hot reloading, on mock data and without ``ddd
gui``; a story imports nothing from Ladle itself, because it ships raw ``.tsx`` sources that
fail this project's type check, and ``skipLibCheck`` does not skip a ``.tsx``. Every story is
then photographed and compared with its reference image by ``npm run screenshots``: only in
Playwright's Linux image, since Windows and Linux draw text differently, through ``docker
compose run --rm gui-screenshots`` on a developer's machine or ci's own job of that name.
``UPDATE=1 docker compose run --rm gui-screenshots`` writes the references afresh, and they
are made nowhere else.

The page's rules
~~~~~~~~~~~~~~~~

No decision of the page's domain is to be made in a ``.tsx`` file of the page or in a hook of
``gui/src/hooks``, nor anything kept there that a test would want to call. Each such choice is made
in ``gui/src/lib``, ``gui/src/state`` or ``gui/src/api``, where Vitest runs it in node, with no
DOM, and the coverage gate holds every line and branch of it; a screen, a view or a hook does no
more than put what was decided in front of the reader. No unit test runs a ``.tsx`` file. The
journeys run the compiled pages, every screen's code with them, yet they hold only what they
assert: a branch they pass through without asserting its outcome is held by nothing, and logic kept
in a ``.tsx`` file is held only as far as some journey asserts its result. ``gui/vite.config.ts``
states the rule where it sets the gate, and ``useDebounced`` and ``useLayout`` state it among the
hooks.

The folders of the page are layered as the Python package is, and ``gui/src/layers.test.ts`` holds
the layers as data. ``LAYERS`` lists them in the order the pieces above give; a file imports only
from its own folder and the folders before it, and a file of ``ui`` from no other folder whatever,
since a control is meant to serve any screen as it is. A file in a folder the list does not hold
fails the walk, so a new folder takes its place in the list as a new module of ``ddd`` takes its
row; a test, a story and the stories' fixtures are left out of the walk, and no file of the page
may import one. The imports that go the wrong way are listed in ``WRONG_WAY`` - today each of them
a control of ``ui`` reaching into ``lib`` - and the list only shrinks: a pair missing from it fails
the walk, as does a pair listed that is gone, so an entry leaves the list in the commit that ends
its import. Import cycles between files are listed in ``LOOPS`` the same way.

Every request a screen sends, the state's long poll aside, goes through TanStack Query and the one
query client ``gui/src/main.tsx`` sets up: a read as a query, a write as a mutation. The library
asks a failed query no second time, and neither a query nor a mutation waits for the browser to say
it is online, the server being on loopback. A query of the open project is keyed on what it asks
and on the revision it is about, so that each new revision is asked afresh. What the Graph, Units,
Types, Shared files and Files tabs draw once such a read fails is ``useKept``'s to say, over
``kept`` and ``shown`` in ``gui/src/lib/kept.ts``: the last good answer to the same question where
the read of a new revision failed, and none where the server refused the question. The Findings
tab, which reads its listing a page at a time, keeps the listing it last drew whole by rules of its
own (``drawnWindow`` and ``keptAfter``, in ``gui/src/lib/findingsWindow.ts``), and the Compare tab
draws no earlier answer once the read of a new revision fails.

A journey waits for what the reader sees: an assertion on the page, which Playwright asks again
until it holds or its time runs out, and not the answer the page waits for, whose arrival says
nothing yet of what the page drew from it. Where what it asserts is a request or an answer itself -
that the page asked, or what the server answered - it waits for that request or response; where it
asserts what is left once the page's own waits are over, it waits past the longest of them
(``PAST_THE_WAITS``, in ``gui/e2e/demo.ts``). ``gui/playwright.config.ts`` sets no retries, so a
journey that passes only when run again fails.

Every journey that sets a cell of a grid types into it key by key, as a reader types, with
``pressSequentially`` (``typed``, in ``gui/e2e/values.spec.ts``): a cell handles keys itself, and
``fill`` puts the whole text in at once, past whatever the field does with a key. A chooser, a
ComboBox, such as a unit, a variable's kind, its datatype or "Go to a variable", handles keys too:
it answers each key as the key goes down. Given a whole text in one input event, as ``fill`` gives
it, it opens and narrows its list once, on that text alone; keys make it answer each shorter text
first. A journey types into one by keys alone: with ``typedIntoChooser`` (``gui/e2e/demo.ts``) where
the text replaces the field's, which clicks into the field, empties it by keys if it holds
something, presses each key of the text in turn and leaves the list open; with ``pressSequentially``
alone where the keys add to what the field holds, an empty field included; or with the page's own
keyboard (``page.keyboard``) into the chooser that has the focus. It never uses ``fill`` or
``clear`` on a chooser, nor a select-all pressed by hand: a plain input keeps ``fill`` and
``clear``.

Building the pages
~~~~~~~~~~~~~~~~~~

``ddd gui`` serves pages compiled from ``gui/``, a Vite project in TypeScript and React, into
``src/ddd/gui/static/``. git ignores the compiled pages, and Node.js is needed where they are
compiled, never where ddd is installed. The release build compiles them before it builds the
wheel, which then carries them. The ``gui`` job of ci does the same and uploads the wheel as
``ddd-tool-<commit>``, stamped as a development build of that commit, so every branch ci runs on
installs without Node.js as well, and
``dev-build`` does it again for the :ref:`development build <development-builds>` of the last
commit of a push to ``master`` or to a pull request, which TestPyPI serves to anybody. The image
behind ``docker compose`` compiles them in a build stage of its own, thrown away with its
Node.js: the image carries the pages and no Node.js. A source checkout needs Node.js 24 to build
them, with the package installed so that its types can be generated:

.. code-block:: text

   cd gui
   npm ci
   npm run schemas     # TypeScript types of the api, from ddd.gui.contract
   npm run build       # the pages, and third-party-licenses.txt beside them
   npm run watch       # builds again on an edit of a bundled module, index.html or tsconfig.json,
                       # without the licences; reload the page ddd gui serves

Checking the pages
~~~~~~~~~~~~~~~~~~

``npm run lint`` and ``npm run typecheck`` are the frontend's ruff and mypy, and ``npm test``
runs Vitest with a 100 % gate over the modules that hold logic - ``src/api``, ``src/lib`` and
``src/state``. The screens are covered by ``npm run e2e``: Playwright drives the real
``ddd gui`` over a copy of ``examples/demo``, over copies of ``examples/vocabulary`` and
``examples/structures`` that other spec files serve instead, and over two projects it
generates and serves the same way - ``gui/e2e/fixtures.ts``'s own ``vocabularyGui``,
``structuresGui``, ``generatedGui`` and ``chainedGui`` - each started with the interpreter
``DDD_PYTHON`` names, and ``PLAYWRIGHT_CHANNEL=msedge`` drives the installed Edge on a machine
without Playwright's own Chromium.

The journeys drive the pages ``npm run build`` last compiled, not their sources: build before a
run. ``gui/playwright.setup.ts`` stops a run before its first journey where there are no compiled
pages, or where a file of their sources was written after them - a file of ``src`` or of
``public``, ``index.html``, ``package.json``, ``package-lock.json``, ``tsconfig.json``,
``vite.config.ts`` or ``scripts/licenses.mjs`` - saying which, and to run ``npm run build``; it
builds nothing. A test of Vitest's, a story, the sample answers the stories draw from, a
declaration file, and the types ``npm run schemas`` writes into ``src/generated/``, anew at each
run, are files of ``src`` that no build opens, and stop nothing. Any other file of ``src`` or
``public`` stops a run, even one no build reads, such as ``src/api/types.ts``, which re-exports
types alone, or a module only the tests import: a build after an edit of such a file gives the
same pages. ``npm run watch`` builds again on an edit of a module the build bundles, of
``index.html`` or of ``tsconfig.json``, and on no other: after an edit of any other of the files
that stop a run, the next run is refused, and ``npm run build`` is what to run. A watch already
running goes on with the configuration it read when it began: once ``vite.config.ts`` is edited, its
next build lifts the refusal over pages made the old way. For the edit to reach the pages, the watch
has to be stopped, after which a watch started anew, or an ``npm run build``, makes the pages with
the edit, and only the latter writes the licences. While the old watch runs, the pages an
``npm run build`` writes stay only until it builds next, and that build writes them back as the old
configuration makes them. The watch's builds write no licences: each empties the directory of the
pages (``emptyOutDir``, in ``vite.config.ts``), ``third-party-licenses.txt`` with it, and
``npm run build`` alone writes that file back. The journeys, each run once, took 13.7 minutes on a
Linux PC, and between 16 and 24 minutes on ci's windows chromium leg. One spec file, or one journey
by the line it starts on or by words of its title, is run so:

.. code-block:: text

   npm run e2e -- values.spec.ts
   npm run e2e -- values.spec.ts:<line>
   npm run e2e -- -g "<words of its title>"

A stock Windows, its virus scanner reading each file python opens, is a supported place to run them,
except that the one journey of ``gui/e2e/start.spec.ts`` that makes a symbolic link fails on a
machine where Developer Mode is off, unless the account holds the privilege to create one, as the
bullet on it under Setting up says. The journeys give it
time: ``ddd gui`` has a minute to print its address and two more for its first analysis
(``ADDRESS_WAIT_MS`` and ``ANALYSIS_WAIT_MS``, in ``gui/e2e/fixtures.ts``), each start in a time of
its own beside the journey's minute. A ``ddd gui`` that hangs as it starts costs
each journey that starts one its minute for the address, or, where the address came, the two minutes
of its first analysis, and fails it in words that give what the server printed or last answered: a
run is best stopped at the first such failure, which ``npm run e2e -- -x`` does. An action - a
press, a fill - whose control is not there fails within 15 s (``actionTimeout``, in
``gui/playwright.config.ts``), and so do a wait for a request, a response or an event, and a fetch
in a route. A navigation, a ``goto`` or a ``waitForURL``, has no time but the journey's own: where
``navigationTimeout`` is not set, Playwright Test sets the default time of a navigation to 0, which
is no limit. An assertion or a poll fails within 10 s, unless the journey gives it a time of its
own. Whatever of these lasts until the server has analysed a change, which a slow machine may take
long over, is given ``CHANGE_ANALYSIS_WAIT_MS`` instead, whatever its kind: an assertion or a poll
of what the page draws, a poll of what the server answers, a wait for a request, a response or an
event, a fetch in a route, an action whose control comes only with the analysis. Where a route
fetches the long poll, which the server may hold 25 s, its fetch is given no limit (``timeout: 0``).
Whatever lasts until the first analysis of a project the journey opens from the start page is over,
which no fixture waits for, is given ``ANALYSIS_WAIT_MS`` beside the journey's minute, as a start is
(``untilFirstAnalysed``, in ``gui/e2e/fixtures.ts``): while the wait runs, the journey is given that
much more and 20 s besides, so that a wait begun in the last moments of the journey's minute still
fails in its own words; once it ends, the journey is given only the time it took, so that what is
left of the journey's minute is what was left before the wait. Whatever is given
``CHANGE_ANALYSIS_WAIT_MS`` has it within the journey's own minute.

With ``CI`` set, which GitHub Actions does, both Playwright
configs - ``playwright.config.ts`` and ``playwright.screenshots.config.ts`` - add the html
report to the list reporter, without opening it. ``mapped.spec.ts`` is left out of that run unless
``DDD_MAPPED_DRIVE`` is set, rather than skipped: its own fixture, ``mappedGui``, copies the demo
onto a fresh directory of the drive that variable names and serves it there, so a project on a
mapped drive - named by its network path, as Windows names one - is exercised too. ci's windows
chromium leg maps one before the journeys run: its own "Map a drive for the mapped-drive journey"
step shares a local directory as ``New-SmbShare -Name ddd-mapped`` and maps it with
``net use M: \\localhost\ddd-mapped``. ``mapped.spec.ts`` itself requires every path to begin
``//localhost/ddd-mapped/``, so only a drive mapped to that very share passes it. Run the journey by
hand the same way, on a Windows machine with such a share and drive already mapped:

in cmd:

.. code-block:: text

   set DDD_MAPPED_DRIVE=M:
   npm run e2e -- mapped.spec.ts

in PowerShell:

.. code-block:: text

   $env:DDD_MAPPED_DRIVE = "M:"
   npm run e2e -- mapped.spec.ts

in Git Bash or a similar shell:

.. code-block:: text

   DDD_MAPPED_DRIVE=M: npm run e2e -- mapped.spec.ts

``copiedGui``, beside those fixtures in ``gui/e2e/fixtures.ts``, serves a copy of
``examples/demo``, ``examples/vocabulary``, ``examples/structures`` or ``examples/layout``
that the journey changes before ``ddd gui`` starts on it, for a state no example has as it
stands - no project at all, a project with no dictionary, or a build record not used - naming
its project unless the journey asks for the start page; a journey may serve several. A copy of
``examples/layout`` is made with a copy of ``examples/plugins`` beside it, because its project
loads ``../plugins/ddd_layout.py``: it is the one example in which a plugin's own rules file
findings, a comparison rule's among them. ``failing``, in ``gui/e2e/demo.ts``, makes the
page's requests to one path, or to every path a pattern matches, fail - the first so many of
them, or every one - and lets the rest through to the server: each is answered as the server
answers a request it failed on, a ``500``, or not answered at all, as a dropped connection.
The page sends a GET once more when its fetch got no answer at all, and asks once more for a
stylesheet or for its layout worker's script that failed, so a journey that wants the failure
state fails every request, ``failing(page, path, "network")`` with no ``times``:
``failing(page, path, "network", 1)`` on one of those loads shows no banner, where a ``POST``,
never sent again, shows its banner at the first failure. ``failing`` is Playwright's own route
on that one page, so the server's code is never touched. The ``500``'s message,
``SERVER_FAILED``, is the server's own sentence for such a request, ``_INTERNAL`` in
``src/ddd/gui/server.py``, so a banner it raises reads as the one a real failure raises.
``held``, beside it, holds the page's next request to one path, to a path a pattern matches, or
to an address a function accepts, its query included, until the journey lets it go, and lets
every later one straight through: the journey sees what the page shows while it waits, and lets
the request go in a ``finally``, so that a failed assertion never leaves the page waiting. With
``every``, each such request is held until then, for a claim about every answer rather than the
next one; with ``onAnswer``, the server's answer is fetched and handed to the journey before the
page gets it, for a claim about an answer the page has not drawn yet. The two together leave a
route that fetches every later request it matches until the page closes, the teardown's own
included, which on Windows can meet a server already going away: they go together only for a
path the page never asks on its own. A path given to ``failing`` or ``held`` as a string is a
pathname, from its leading ``/``, and never a glob: any other string is refused, rather than
left to match nothing. ``restamp`` moves a file's modification time to now and changes none of
its bytes. The session's watcher compares a file's modification time and size alone
(``stamped``, in ``src/ddd/gui/session.py``), so its next poll reads a new revision, and the long
poll the page has open, which would otherwise wait out its ``WAIT_SECONDS``, answers at once: a
journey needs it to make the page's next read of the state the one ``failing`` fails, or to read
a revision whose answers ``failing`` fails. A file new to a pattern needs none: the watcher stamps
the directory the pattern expands in as well, whose time the file moves.

A journey that changes the project's files, and then presses what the revision reading the change
takes away, waits for that revision first. ``changedAndAnalysed`` makes a change before the page
is opened and waits until the server has analysed it; ``caughtUpAfter`` acts while the page is
open - a save from outside, or an Apply of the page's own - and waits until the page has drawn the
revision that follows. Neither is for a change no revision follows, which would have it wait until
it gave up: bytes written under a file's old stamp (``writeUnseen``), or a file no description
names, such as a baseline. Each gives the analysis 30 s (``CHANGE_ANALYSIS_WAIT_MS``), within the
journey's minute. A journey that fails because the system had no buffer space for a connection of
the browser's (``net::ERR_NO_BUFFER_SPACE``) has how the machine's sockets stand, as Windows' own
``netsh`` and ``netstat`` tell it, attached to its result (``socketsAttached``). Chromium itself
brings that about: it asks Windows for a random port for each connection, and Windows refuses one
now and then though thousands are free. ``SWITCHED_OFF``, in ``gui/playwright.config.ts``, has the
journeys' browser ask for none.

``openedGui``, a fixture beside ``copiedGui``, serves a copy of the demo as a reader's own ``ddd
gui`` serves it: started without ``--no-browser``, so that it opens a browser, with the
``BROWSER`` variable naming a program of the fixture's own. Python's ``webbrowser`` runs that
program in place of a browser, handed the address to open as its one argument, and the program,
a shell script or on Windows a batch file, only writes that address to a file. The fixture's
``opened`` waits for the file and answers the address: ``/open?code=...`` on the server's own
port, the one-time sign-in address ``ddd gui`` hands its browser instead of the token the
printed address carries. A journey presents it to a page as the reader's browser would, and
shows what the page does with it. ``webbrowser`` splits ``BROWSER`` at the system's path
separator, ``os.pathsep`` - ``:``, or ``;`` on Windows - and runs an entry with no ``%s`` in it
whole, as one program handed the address, so the fixture refuses a path that holds that
separator. A path that holds a space is run whole too, though no CI run has had one, so a batch
file reached through such a path is untested.

``chainedGui``, beside ``generatedGui`` in ``gui/e2e/fixtures.ts``, serves a project that
``tools/generate_project.py`` writes in its ``chain`` shape: 2,000 components, each reading the
next one's output. The page lays its canvas out with dagre, in a worker of its own, and dagre
overflows that worker's stack on a chain so deep, so the canvas is laid out in ranks only: a
state no example and no other generated project reaches. In Chrome on Linux the shortest chain
laid out in ranks only is 908 components long, and the fixture's is more than twice that.

The licence walk
~~~~~~~~~~~~~~~~

The build writes the licence of every package the pages bundle into
``third-party-licenses.txt``, beside them, and refuses a bundled package whose licence is not
MIT, ISC, Apache-2.0, BSD-2-Clause, BSD-3-Clause or 0BSD. It lists every production package of
``gui/package-lock.json`` that is installed: it walks npm's own tree of them, reads each one's
directory off the lock file rather than off a path npm prints, and refuses, naming each, a
production package of the lock file the walk did not list - which would ship without its notice,
and past the licence check - and a package it listed that the lock file does not hold. The
project screen's canvas is drawn with ``@xyflow/react`` and laid out with ``@dagrejs/dagre``, both
MIT.

Generated projects and the benchmark
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``.venv/bin/python tools/generate_project.py DIRECTORY --declarations N`` writes a project of ``N``
declarations, rounded down to even components and refused under 120, to measure ``ddd gui`` on -
large enough to matter in a way nothing under ``examples/`` is, the same bytes for the same
arguments on every machine. ``--shape`` chooses ``many`` small components (the default), ``large``
thirty components sharing every declaration, ``mixed`` half of each, or ``chain``: components of one
output and one input each, every one reading the next one's output and the last reading the first's.
That is one cycle as long as the project, which the canvas's layout breaks into one chain as deep as
the project is long. The other shapes keep every reader about thirty components from its source, so
only a chain gets deep enough for the canvas to be laid out in ranks only, which takes about nine
hundred components in the layout worker. Every output takes an id and a unit its vocabulary lists,
and every input reads one stating what its producer states, so a project generated with no further
option carries no finding at all. ``--missing-ids`` gives that fraction of outputs no id instead, a
``missing-id`` each; ``--unread`` turns that fraction of the *inputs* into outputs of their own
instead, each leaving two outputs unread - itself, and the one it would have read - an
``unused-output`` each: the findings a project half-way through a migration carries, at the density
asked for. ``--missing-ids 1 --unread 0.5`` is what "findings-heavy" means below, as opposed to the
clean project the defaults make. ``--types N`` writes ``N`` structures of ``--members`` members each
(ten by default) to a ``types.ddd.json``, and ``--constants N`` writes ``N`` constants to a
``constants.ddd.json``, both included by the project and neither written by default: the
vocabulary of a project that mixes a legacy header's constants with many structures, whose names
no declaration, member or constant shares, so that it adds no finding. The benchmark's
``analysis`` measure is read on the project ``--declarations 1200 --types 4000 --constants 4000``
makes, to see that the check comparing the constants with the members does not cost the product
of the two: a project of declarations alone has neither, and could not show it.

The benchmark measuring ``ddd gui`` on what it makes is in two halves, run by hand and never in
continuous integration - both are slow, and the machine's own, so a shared or variably loaded runner
could not answer either honestly. ``.venv/bin/python tools/bench_gui.py PROJECT...`` times the
server half in process, one :class:`~ddd.gui.session.Session` and one :class:`~ddd.gui.api.Api` over
each project named in turn, in this order: opening it through ``POST /api/open`` - the project named
on the command line, in the body the start page posts, which the server answers before any walk for
the projects under its start directory; the open of a project the start page lists, which may walk,
is not timed - until the answer and until its first analysis has landed; six of its plain ``GET``
endpoints - ``/api/state``, ``/graph``, ``/units``, ``/types``, ``/shared`` and ``/files``; the
Findings tab's first page and one component's own findings; a variable's panel; a unit's panel; the
plan of a variable declared in the component file holding the most declarations (``GET
/api/settle``); judging a removal on the Files tab; one analysis; an edit answered and then
analysed; and, once that analysis has landed, planning the rename of the unit stated in the most
files and applying that plan as the page's Apply posts it, undone once its own analysis has landed.
Then, over a second session polling once a second, as ``ddd gui``'s own does, three requests each
asked halfway through an analysis - by the run's own measure of one - to be answered while it runs:
``/api/state``, the plan of that edit's own change (``GET /api/settle``, what a variable's panel
asks while a reader picks a unit), and the edit itself. One answered once its analysis had ended is
no figure of that, and its row says so in the figure's place, the run going on to the next measure.
Each row says how many bytes the reply is, and, for a measure posting a body, how many bytes that
body is, posted as the page posts one. A measure held to a figure is printed with it and with
whether it met it (``BUDGETS``): the second a tab or a panel has, which every plan is held to as
what a panel draws before it offers its Apply; the half second an Apply's own change has; and the
second the page has to answer once a project is opened. A figure over its budget says the page
cannot meet it, the page's own work coming on top of the server's.

Run on the Linux development PC over generated projects held in ``/tmp``, a file system kept in
memory where no write waits for a disk - at 35,000 declarations the ``mixed`` shape, clean and
findings-heavy, and ``many``, clean; at 100,000 the ``mixed``, ``large`` and ``many`` shapes, clean
and findings-heavy - the plan in the largest file took 34 to 72 ms at 35,000 declarations and 97 to
213 ms at 100,000 where that file is a large component, holding 1,168 declarations over 16,359 to
16,943 lines at 35,000 and 3,334 over 46,683 to 48,350 lines at 100,000, and 1 to 3 ms where it is a
small one, every one within its second, the plan's lines read off the places its edit replaces and
not found by comparing the whole file; the open of the project named on the command line answered in
9 to 17 ms and in 1 to 51 ms, within its second. The rename's plan took 1,211 to 1,311 ms and 3,459
to 4,073 ms, and its Apply 2,242 to 2,388 ms and 6,635 to 7,261 ms, each missing its budget. An edit
asked halfway through an analysis is held to the half second an Apply's own change has, as the
rename's Apply is, and missed it at 100,000 declarations in four of the seven runs, which took 540,
580, 775 and 940 ms where the other three took 121 to 170 ms, and at 35,000 in one run, of 547 ms.
The applied rename's body was 505,526 to 647,308 bytes at 35,000 declarations and 1,029,010 to
1,948,716 bytes at 100,000, the most from the ``mixed`` shape, findings-heavy. The ``chain``
shape's, which these runs leave out, is 4,213,186 bytes at 100,000 declarations clean and 4,706,936
findings-heavy, its rename changing 12,502 files, replayed with the benchmark's own steps up to the
body. The most the generator makes at any density of findings is the chain shape's at ``--unread
0.625`` or ``0.875``, 4,725,352 bytes, where the unit renamed is ``Nm`` rather than ``A``; the
``many`` shape's most is 2,352,764 bytes, at ``--unread 0.375``. Each is held, as the runs' bodies
are, by the 8,388,608 bytes ``POST /api/edit`` takes (``ddd.gui.server.EDIT_BODY``).

Measured on the same machine over a generated project of 100,000 declarations, each asked
halfway through an analysis: the state of a revision just analysed was answered in 0.19 to 0.61 s,
while the Files tab, which lists every file its patterns reach on disk at each request, and the
panel of a unit every component states, which reads each file stating it, each took about two
seconds; and an analysis took 5.1 to 6.0 s beside a page of findings asked every tenth of a second,
as scrolling the Findings tab asks them, against 3.8 to 4.5 s alone. Asked the same way on the same
machine, over generated projects of 100,000 declarations in the mixed, large and many shapes, clean
and findings-heavy, each held in memory, a variable's plan was answered in 43 to 493 ms, within the
second a panel has, and an edit in 121 to 940 ms, as above.

The page half needs the pages built first, and a channel naming an installed browser: ``cd gui &&
npm run build && PLAYWRIGHT_CHANNEL=chrome npm run bench`` (``playwright test -c
playwright.bench.config.ts``) times it the same way a reader would meet it, against a running ``ddd
gui`` - ``DDD_BENCH_PROJECT`` naming the ``project.ddd.json`` to start it over and ``DDD_PYTHON``
the interpreter to start it with - timing the page answering after opening, the first analysed
screen and, apart, the layout worker's own laying out of its graph, each tab's own first drawing but
the Compare tab's, typing in a panel, scrolling a long table, and an Apply until its own change
shows and until the findings are current: the heading no longer saying they are updating, and the
edit's own finding drawn in its component's list. Each of those last two starts timing only once
that heading already says the page is up to date, not while it may still be catching up on an
earlier measure's own analysis, and each is followed by an Undo that puts the edit back and waits
for the same heading before it returns, so the project it leaves behind is analysed, not merely
restored, for whichever measure runs next. Every measure's own row is printed and, where
``DDD_BENCH_OUT`` names a file, appended to it too. The server half is checked by a smoke test on a
small generated project (``tests/test_bench_gui.py``); nothing checks the page half beyond ``gui``'s
own type checking and linting - nothing runs ``gui/bench/page.bench.ts`` outside ``npm run bench``
itself. The generator both halves start from is checked on its own
(``tests/test_generate_project.py``). Only the figures above are kept here.

.. _building-the-editor-extension:

Building the editor extension
-----------------------------

``editors/vscode`` is a launcher and stays one: what it shows is the answer of ``ddd lsp``, so a
feature the server could serve belongs in the server, where every editor has it
(:doc:`editor_integration`). Working on the extension takes Node.js 24, since its tests and its
package are npm scripts of ``editors/vscode`` and 24 is what ci runs them on, and DDD installed,
because its tests include one that starts the real server through the command the extension
builds, ``ddd lsp`` with the ``-b`` flags its settings produce. That is the half of the agreement
between the extension and the command that neither side would otherwise notice breaking. The
commands are those of the ``extension`` job of ci:

.. code-block:: text

   cd editors/vscode
   npm ci
   npm test            # compiles, then runs the tests
   npm run package     # writes ddd-<version>.vsix

The extension is not in the docker image, on purpose: a second toolchain there would cost everyone
who only wants to compile c or build the documentation, and ci can put python and node side by side
with two actions (:ref:`continuous-integration`). The ``extension`` job, which a run asked to repeat
the journeys leaves out, uploads the ``.vsix`` as the artifact ``ddd-vscode-extension``, so that a
change can be tried before there is a release. That artifact expires and needs a GitHub account to
reach, so it is never what anybody is handed; a release attaches the file instead
(:ref:`Delivering the editor extension <delivering-the-editor-extension>`).

.. _continuous-integration:

Continuous integration
----------------------

``.github/workflows/ci.yml`` runs the commands listed under :ref:`running-the-checks` - the
suite with its coverage gate, ``ruff`` twice and ``mypy`` - on every push to ``master`` and
every pull request, in two jobs, ``test`` and ``lint``, and seven more those commands do not
cover. ``extension`` installs node and the package, runs ``npm ci``, ``npm test`` and
``npm run package`` in ``editors/vscode``, and uploads the ``.vsix`` it produced. Its tests
start a real language server, which is why it installs the python package as well as compiling
typescript, and packaging the extension there proves that the artefact a customer is handed can
be produced at all.

``cmake`` runs ``tests/test_cmake.py`` with the oldest CMake that the module takes: 3.20.2, and
3.30.0 where it collects the components of an image, each the first of its line that comes as a
wheel. ``test`` installs the newest one, so it says nothing of a module that uses what an older
one does not have: one line that CMake refuses before 4.1 passed every test there while a change
was being written, and would have stopped the configure of whoever has an older one. With 3.20.2
it leaves out the tests marked ``needs_cmake_3_30``, which are those of a call that collects or
registers a component; a test that takes 3.30 and is not marked fails there, refused by the
module as a user's call would be. It runs on ubuntu and on windows, since an old CMake is not the
same on both: before 4.0 it follows no link on windows. One python is enough, the tool not changing
with the CMake. The same run on a PC:

.. code-block:: bash

   python -m pip install cmake==3.20.2
   python -m pytest tests/test_cmake.py --no-cov -m "not needs_cmake_3_30"
   python -m pip install --upgrade cmake  # the newest again

``gui`` builds and tests the browser interface, on three legs: ubuntu with Playwright's own
Chromium, windows with the same Chromium, and windows with the windows runner's own Edge, driven
through ``PLAYWRIGHT_CHANNEL=msedge``, which needs no download. Each leg installs the package and
node, generates the TypeScript types in ``gui/src/generated`` from the json schema of the server's
contract (``npm run schemas``, which asks the installed package's ``ddd.gui.contract.api_schema``
for it), runs Biome, the type check and Vitest with its coverage gate, compiles the pages, and
drives them against a real ``ddd gui`` with Playwright. On the ubuntu leg of the workflow's own
runs it then stamps a development version into its checkout, as ``dev-build`` stamps its own,
builds the wheel and the sdist with the pages it compiled, checks that the wheel carries them the
way the release build checks its own, and uploads both as ``ddd-tool-<commit>``: what installs a
branch without node, under a version that says it is a build of that commit and not a release. The
release build still compiles the pages again, into the wheel it publishes - an artifact expires,
and needs a GitHub account to reach.

A manual run of the workflow (``workflow_dispatch``) takes a ``repeat`` input, one by default;
above that it is a hunt, and only these three legs run, each journey repeated that many times
(``--repeat-each``) while every other job is skipped.

``gui-screenshots`` photographs every story of ``gui/`` and compares each with its reference
image, committed in ``gui/screenshots/references`` beside the spec that photographs them, in
Playwright's own Linux image, of the version ``gui/package.json`` pins, which is the one place
those images are made: a look that changes by accident fails here, and one changed on purpose
arrives with its new references in the same pull request. A run of it that fails uploads the
differences as ``screenshots-diff``.

``container`` builds the image behind ``docker compose``, checks that the package installed in
it carries the pages of ``ddd gui`` and that neither node nor npm reached it, and runs the
``generate`` service in it. No other job comes near the image, ci installing the package
itself, so one that no longer builds, a ``COPY`` in its ``Dockerfile`` naming a directory that
is gone, would fail every service run in it and leave ci green. An image that builds can still
hold a service that exits with a usage error, over an option ``ddd`` no longer takes, which is
why one is run. The image's other services are not run here; what they exercise is covered by
another job, of this workflow or the documentation's, or, for ``compile``, is the run a
contributor does locally. The pages are asked for with ``python -I``, which leaves out
the working tree a service puts first on the path: a clean checkout has no compiled pages, so
without it the check would read the checkout rather than the image.

``dev-build`` and ``dev-publish`` put a development build of the last commit of every push to
``master``, and of every push to this repository's own pull requests, on TestPyPI, as
:ref:`development-builds` below describes.

The suite runs across a matrix of ubuntu and windows on python 3.12, 3.13 and 3.14, which is
the six combinations the classifiers in ``pyproject.toml`` advertise: Windows and Linux, and not
macOS, which no cell runs. That is not thoroughness for its own sake: a defect in how a path is
handled can pass the whole suite on one system and show on the other alone. A test in
``tests/test_documentation.py`` keeps the matrix and those classifiers in agreement, so
advertising a new interpreter or a new system without testing it fails.

The python jobs install the project with ``pip install -e ".[dev]"`` rather than running
it out of ``src`` - the extension job installs ``pip install -e .``, since what it needs is a
``ddd`` on the path to launch. That is deliberate too, and it is the cheapest check in the
file: it exercises the packaging metadata, which the tests themselves never touch, so a
dependency list that no longer builds fails here rather than for whoever installs the
distribution.

Style and types are checked once rather than per platform, since neither varies by platform.

``publish.yml`` runs this whole workflow again before it builds a release, on the release's own
commit, which is not redundant: a release can be cut from a commit this workflow never saw, and
an upload to an index is permanent. It calls ``ci.yml`` as a reusable workflow
(``workflow_call``) rather than keeping a copy of its jobs, so the two cannot drift, and builds
nothing for upload until every job of it has passed - the six cells of the suite, the
four of the cmake module, the lint, the image, the extension, the three legs of the browser
interface and its screenshots. A run
called so is given Publish's ``github`` context - its event, its tag and its commit, and its
name and run id, which is how the workflow tells Publish's run from one of its own - and only
the inputs Publish passes, which are none, so the journeys run once each and nothing is skipped
as in a hunt. Three things differ there: the concurrency group is Publish's run's own, so that
no push or dispatch cancels a release's gates, nor has its own cancelled by them; the ``gui``
job builds no wheel, Publish building, installing and checking the one it ships; and
``dev-build`` and ``dev-publish``, which run on a push or a pull request alone, never run for a
release. The call allows ``id-token: write``, which ``dev-publish`` asks for: a called
workflow's jobs can only lower the permissions they are given, and GitHub checks what each asks
for as the run starts, whatever its ``if:``. ``dev-publish`` cannot run in Publish's run, and
every other job of it is held to reading by the workflow's own ``permissions``.

A release waits on every job of ``ci.yml``, then, its windows cells and its journeys included,
and its documentation waits on the release. When one of them fails - a journey that fails only
now and then, say - *Re-run failed jobs* on Publish's run runs that job again, on the release's
commit, and with it every job that depends on it: the build, its checks and the uploads, none
of which had run. The jobs that passed keep their results.

Nothing in the toolchain moves on its own. Every ``uses:`` is pinned by a major tag, the
extension's and the browser interface's lock files pin their dependencies exactly, and
``ruff`` and ``mypy`` are capped to a minor in ``requirements-dev.txt`` - those two are gates
rather than libraries, so a release of either fails the lint job on the day it is published
rather than on the day somebody upgrades it. ``sphinx`` is pinned to one release in
``requirements-docs.txt`` for the same reason: the documentation is built with ``-W``, so a
sphinx that warns about anything new fails the documentation's build, and on the wrong day
that build is a release's. So is every tool a release is built and checked with: ``build`` and
``twine`` in ``requirements-release.txt``, which ``publish.yml`` installs them from,
``hatchling`` and ``hatch-requirements-txt`` in the ``[build-system]`` table of
``pyproject.toml``, and ``@vscode/vsce`` in the scripts of ``editors/vscode/package.json``.
What proposes the moves instead is ``.github/dependabot.yml``, weekly, for the actions, the
requirements files, the extension and the browser interface: a bump then arrives as a pull
request that ci has already run, which is the difference between upgrading a tool and
discovering on a release day that one has moved on without you. Dependabot may not reach the
backend, since its documentation says nothing of ``[build-system]`` - its first weekly run shows
whether it does - and cannot reach vsce, since a version written into an ``npx`` command is no
dependency it reads: vsce is moved by hand, and the backend may have to be. A test holds every
action to one version across the three workflows, both caps to being caps, and sphinx and the
release's tools each to one version.

.. _development-builds:

Development builds
~~~~~~~~~~~~~~~~~~

The last commit of every push to ``master``, and of every push to one of this repository's own
pull requests, is published to `TestPyPI <https://test.pypi.org/project/ddd-tool/>`_ as a
development build, so that such a commit installs with ``pip install`` - its compiled pages
included, and no Node.js anywhere - without the GitHub account an artifact needs, and after the
artifact has expired; TestPyPI is itself pruned now and then, though, so a development build is
no archive. A commit that was not the last of its push has no build of its own. A run in which
any other job fails publishes nothing, and neither does one that a newer push cancels before its
upload has begun; a ``dev-publish`` that fails once its upload has begun leaves on TestPyPI
whatever it had uploaded.

``dev-build`` waits for every other job of the run - ``test``, ``cmake``, ``lint``, ``container``,
``extension``, ``gui`` and ``gui-screenshots`` - so that a commit any of them fails is never a
build anybody is pointed at; a test holds a job added to ``ci.yml`` to joining the list, and
another holds this one to it. It checks the commit out - a pull request's own head, not the
merge ``gui`` tests it as - and fails at once, with an error saying to merge ``master`` into the
branch, when that head has no ``tools/dev_version.py``: a pull request whose branch was cut
before development builds existed. It then stamps the development version into the checkout,
compiles the pages and builds the wheel and the sdist as the release build does, type check
included, and checks that the wheel carries the pages. ``dev-publish`` uploads what it built,
and writes the run's summary. They are two jobs for the reason ``publish.yml`` builds a release
in one job and uploads it in another: ``npm ci`` runs the install scripts of every package the
pages depend on, and a build runs whatever its backend is, so none of that runs in the job that
can ask for a token to publish with. That job checks nothing out, and takes nothing it is handed
on trust: the version has to be this run's; ``dist/`` has to hold that version's wheel and sdist
and nothing else - a file left there for a later run's version would otherwise be uploaded under
it, and that run's own upload refused; and the wheel has to name this run's commit and declare
requirements an install line can print as they are. All of it is checked before the upload.

**The version is the next patch, as a development release numbered by the run.** After 0.10.0,
run 57 publishes ``0.10.1.dev57``. After a release candidate it is the next candidate's: after
``0.11.0rc1``, run 57 publishes ``0.11.0rc2.dev57``, which sorts after the candidate and before
both of what can follow it, ``0.11.0rc2`` and ``0.11.0``. The commit cannot be part of the
version: PEP 440 refuses
``0.10.0-<sha>``, and PyPI and TestPyPI both refuse a local label such as ``0.10.0+g<sha>``. The
build's metadata carries it instead, as the ``Commit`` link of the project, and the run's
summary maps the version to it. The base is the next patch because ``0.10.0.dev57`` would sort
before 0.10.0 itself, beneath the release every such commit came after. The run number grows
across every branch, so every run publishes a version of its own; a re-run keeps its number,
and turns ``skip-existing`` on. That is on for any second attempt, not only one where
``dev-publish`` itself had already failed: a first attempt that fails in a job ``dev-build``
waits for never reaches ``dev-publish`` at all, and the re-run that finally does reach it is on
``skip-existing`` as well - so it passes over a file already there under that version even
though it is trying to upload it for the first time. A first attempt skips nothing: a file
already on TestPyPI under its version came from another run, and the upload fails on it rather
than passing over it with a summary naming somebody else's build. So a first attempt whose
upload is refused because the file exists means investigate before re-running - not with
*Re-run failed jobs*, not with *Re-run all jobs*, and not by re-running ``dev-publish`` alone:
any second attempt would pass over the file and write a summary naming it as its own build.
Find out why the number was reused instead.
Renaming ``ci.yml`` is one way: it restarts the run numbers - and its registration below names
the file - so its uploads are refused until the numbers, or the next release, move past the
versions already published.

``tools/dev_version.py`` writes that version into the checkout of the job running it, and
nothing it rewrites is committed. It writes it into the three places the installed package
compares at run time: ``pyproject.toml``; ``src/ddd/__init__.py``, so that ``ddd --version``
prints ``ddd 0.10.1.dev57``, in the format it always has; and ``cmake/Ddd.cmake``, whose
``DDD_MODULE_VERSION`` the module compares with that output by exact string, refusing a tool of
any other release. Nothing compares the other spellings, listed under
:ref:`publishing-a-release`, at run time: the extension's manifest and lock file reach no
installed package, and the rest is prose - the README's included, which the wheel carries as
its description. The script refuses a version it cannot number after: an alpha or a beta, and a
development, post or local release, none of which a commit of ``master`` states. A run whose
commit states one fails ``dev-build``, and the ubuntu leg of ``gui``, which stamps the wheel it
uploads the same way. A release candidate it numbers, so its stamp fails no job on one. The
extension's manifest states the version too, held equal to ``__version__`` by a test, and
``0.12.0rc1`` is no semver version, which semver would spell ``0.12.0-rc.1``: npm installs a
manifest of that version as it is, but whether vsce packages one is untried, so a candidate
stated on ``master`` may still fail the ``extension`` job, in ci's own runs and in Publish's,
before anything is uploaded. ``tests/test_documentation.py`` holds the script to all of this,
and runs the checks ``dev-publish`` makes.

**Every wheel ci builds is stamped so, and no other.** ``dev-build``'s is, and so is the one the
``gui`` job uploads as ``ddd-tool-<commit>``, with ``dev-build``'s run number, and naming the
commit it was built from - for a pull request, the merge ``gui`` tests, where ``dev-build``
builds the head. Each is numbered after the version its own commit states: the two are one on a
push, and on a pull request they part only where its head and the merge it is tested as state two
versions - a branch cut before a release's commit, say - and not on the release's own pull
request, whose head and merge both state the release. A wheel built anywhere else, by
``python -m build`` in a checkout, carries the version its ``pyproject.toml`` states, and
``master`` states the last release's until the next release commit: built between releases, such
a wheel holds every commit since that release and says it is that release - to
``ddd --version``, to the banner of every file it generates, to the module's handshake and to
pip - and its metadata names no commit. Only the release's own build, from its tag, is the
release.

The run's summary gives the two commands that install the build, for instance:

.. code-block:: text

   pip install "jinja2<4,>=3.1" "pydantic<3,>=2.7" "pyelftools<1,>=0.32"
   pip install --no-deps --index-url https://test.pypi.org/simple/ ddd-tool==0.11.1.dev573

The first installs the three runtime dependencies from PyPI; the second installs ddd-tool alone,
from TestPyPI. They are two on purpose: given both indexes at once, pip takes each name's
highest version from either, and anybody can upload a lookalike to TestPyPI. ``dev-publish``
writes both, and nothing of it is taken from ``dev-build`` unchecked: an output of a job can span
lines, and the build could have handed over one that closes the code fence and prints an
install line of its own. The first line is read off the ``Requires-Dist`` of the checked
wheel, by the runner's own python reading the workflow's own lines, and held to quoted
requirements of letters, digits and the signs a specifier needs - so a runtime requirement with
an environment marker, whose strings need quotes, would be refused until the pattern is widened
for it. The second is written from the version the job checked.

**The publisher is a third registration.** The upload authenticates with trusted publishing,
as a release does, so TestPyPI has to know this workflow as well as ``publish.yml``. Register,
on ``test.pypi.org``, project ``ddd-tool``, owner ``Sauci``, repository ``ddd``, workflow
``ci.yml`` and environment ``testpypi-dev``, which GitHub creates the first time the job names
it. Leave that environment without a deployment branch policy, since a pull request's run
publishes from it as well as a push to ``master``. Until the registration exists the upload
fails with ``invalid-publisher`` and every job before it passes; once it does, re-running the
run publishes it, as it does for a release.

Only this repository's runs publish. A pull request from a fork is given no token to publish
with, and a fork's own push to its ``master`` has no publisher, so both skip the two jobs rather
than failing at the upload; a dispatch publishes nothing either. Within the repository,
``testpypi-dev`` is anybody's who can push a branch, as every environment here is:
:ref:`publishing-a-release` says what that means for pypi.org, and what closes it.

Publishing this documentation
-----------------------------

``.github/workflows/docs.yml`` builds the html and publishes it to
`GitHub Pages <https://sauci.github.io/ddd/>`_. It runs on every pull request, and deploys on
a push to ``master`` and for a release - the release once ``publish.yml`` has published it.
The deployment is a push to the ``gh-pages`` branch with the workflow's own token, and Pages
serves that branch directly; nothing else authenticates, and no deployment environment is
involved.

A release's documentation waits for Publish, because a release can be one Publish refuses -
its tag names a version ``pyproject.toml`` does not - or one whose tests or build fail. Were both
workflows started on the release itself, neither waiting for the other, such a release would be
published on the site all the same, and become the version its root redirects to, though PyPI
never received it. So the release starts no documentation run. Publish's run completing
starts one, which builds and deploys only if Publish's run was a release's and succeeded -
from the commit the release's tag names, and under the tag. A release tagged on a commit older
than this arrangement - a fix on a line branched before it - is the exception: GitHub runs a
release's workflows from its tag, so that commit's own ``docs.yml`` still publishes it on the
release event, whatever Publish then does, and once Publish succeeds this one publishes it
again.

A release Publish failed is published when a re-run of that Publish run passes, with *Re-run
failed jobs*, which runs again only the jobs that failed. *Re-run all jobs* cannot pass once the
release is on PyPI: it runs the upload again, an index accepts a file name once and for ever,
and ``publish.yml`` asks for no ``skip-existing``, so every such attempt fails the same way. A
release pypi.org holds whose Publish no re-run can finish - what failed is in the tagged commit,
which every re-run builds again, or every attempt left would repeat the upload - is published
by hand: run *Documentation* from ``master`` with the release's tag as ``tag``. That run builds
the commit the tag names, refuses a tag that is not ``v`` followed by the version
``pyproject.toml`` states at that commit, as Publish does, and refuses, before anything is
built, a version pypi.org holds no file of, read off the index's json. What it cannot check is
what a release's run reads besides, Publish's success, every job of it: there is no such run to
read, so a release whose ``.vsix`` was never attached is published all the same. A release that
never reached pypi.org is not published by hand, which would put the documentation of a version
pip cannot install on the site, crowned stable were it the newest: it is deleted with its tag
and created again, as :ref:`the steps of a release <the-steps-of-a-release>` say.

A release's run is alone in a concurrency group of its own, so a push to ``master`` cannot
cancel it. GitHub keeps one run going and one waiting in a group, and cancels the waiting one
when another arrives: ``master``'s runs share a group, where that costs nothing, since the
newer push builds everything the older one would have, but a release's run waiting there would
be cancelled by the next merge, with nothing red and no directory for the release. A dispatch on
another branch naming no tag waits in ``master``'s group as well, and deploys nothing, so when
it replaces ``master``'s waiting run, ``latest`` stays a push behind until the next push. A
release's deploy and ``master``'s can therefore run at once, and neither takes the branch to be
where it found it: a push refused because ``gh-pages`` moved takes the branch as it now stands,
puts its own directory back on it, rewrites the index from that, and pushes again.

The site keeps one directory per version, and a menu in the bottom left corner of every page
switches between them:

.. list-table::
   :header-rows: 1

   * - Directory
     - Written by
     - Rewritten
   * - ``latest``
     - a push to ``master``
     - every push
   * - ``v0.5.0``, ``v0.6.0``, ...
     - that release, once Publish has published it
     - only by a re-run of that release's run, or by a dispatch naming its tag

Old documentation describes old code, so nothing rebuilds a released version but a re-run of
that release's run, or a dispatch naming its tag, which builds the tag's commit with what its
requirements allow that day and replaces the directory whole, so that a dispatch naming the
wrong tag rewrites that release's documentation. That is not only a saving: a tag from two
years ago would have to keep building under the sphinx of the day, and the run that failed
would be the one publishing the *current* release.

A build produces one version and the site is all of them, so the versions that are not being
built have to come from somewhere: the ``gh-pages`` branch holds them. The branch is the site
rather than an archive of it - Pages is configured to serve it, so the job's push is the
publish, and there is no second copy to disagree with. A push that lands does not say that the
site serves it, so the run ends by reading back from the site what it published, the version's
page and the index of versions naming it, and fails if the two are not served within five
minutes. The first deployment creates the branch, so nobody has to.

The menu cannot be baked into a page at build time, or a version released today would be
missing from the menu of every page built before it - which is the menu somebody reading an
old page is looking at. So ``docs/_templates/versions.html`` renders an empty menu and
``docs/_static/js/versions.js`` fills it in on load from ``versions.json`` at the root of the
site, which the workflow rewrites from what is on disk on every deployment. A build with no
such file above it - a local one, a pull request one - shows no menu at all, which is honest:
there is nothing to switch to.

The root of the site redirects to the newest release rather than to ``latest``. Somebody
arriving without a version in the url wants the documentation of what they can install, not
``master``'s account of features that are not released yet - and not a release candidate
either: the newest *release* is the newest tag whose version carries nothing after the
numbers, so ``v0.10.0rc1`` is published, listed in the menu under its own version, and left
out of that choice until ``v0.10.0`` follows it. Before the first release there is nothing
else to land on, so the root points at ``latest``.

That rule is ``tools/site_versions.py``, which the deploy job runs, rather than a heredoc
inside the workflow, where no test could call it: ``tests/test_documentation.py`` pins the
orderings it produces - the candidate, the release it leads to, and a hotfix on the older line
published after it.

The workflow installs graphviz and plantuml from apt, so publishing needs nothing but a stock
runner: there is no prepared image to keep in step with the sources. Only html is built. A pdf
would want a LaTeX distribution, roughly a gigabyte of packages, and nothing asks for one -
``docs/conf.py`` still carries the LaTeX settings, so ``sphinx-build -M latexpdf docs output``
produces one for whoever does.

Two things are worth knowing before the first run.

**Pages has to be pointed at the branch by hand, once.** In *Settings* → *Pages*, set
*Source* to *Deploy from a branch* and choose ``gh-pages`` at its root. The workflow pushes
the branch whether or not anything serves it, so with the setting missing the push succeeds
and the *Read back what was published* step fails five minutes later, naming that setting.
There is nothing to change in the repository to fix it: correct the setting and re-run.

**A pull request builds but never deploys.** The deploy job names the branch it publishes and
the Publish run it waits for, rather than resting on the event alone, because a pull request
from a fork proposes arbitrary content: without that condition, opening one would be enough to
publish somebody else's revision as the product's documentation. The Publish run has to have
been a release's, too, since a workflow called Publish in a pull request from a fork completes
as well.

.. _publishing-a-release:

Publishing a release
--------------------

``.github/workflows/publish.yml`` builds, checks and uploads the distribution. It never
holds an API token: the upload authenticates with `trusted publishing
<https://docs.pypi.org/trusted-publishers/>`_, where GitHub mints a short lived OIDC token
and the index decides whether the claims in it match a publisher somebody registered.

Two things follow from that, and both have bitten this project.

**The two indices are separate registrations.** TestPyPI and PyPI are different services with
different accounts and different publisher configurations. A publisher registered on
``pypi.org`` has no effect whatsoever on ``test.pypi.org``, even though the pages look
identical. The workflow uploads to whichever the job names, so each needs its own:

.. list-table::
   :header-rows: 1

   * - field
     - ``test.pypi.org`` registration
     - ``pypi.org`` registration
   * - PyPI project name
     - ``ddd-tool``
     - ``ddd-tool``
   * - owner
     - ``Sauci``
     - ``Sauci``
   * - repository
     - ``ddd``
     - ``ddd``
   * - workflow name
     - ``publish.yml``
     - ``publish.yml``
   * - environment name
     - ``testpypi``
     - ``pypi``

The environment name is the field most easily got wrong, because it is the GitHub
*deployment environment* of the job rather than anything about the index: the job publishing
to TestPyPI declares ``environment: name: testpypi``, so the registration has to say
``testpypi`` too.

Until the project exists on an index, its registration is a **pending** publisher, which is
also what creates the project on first upload. Note what the page itself warns: a pending
publisher does not reserve the name, so anybody may take it first. Once the project exists
the registration becomes an ordinary publisher, and a project that already exists needs the
publisher configured *on the project* rather than as a pending one.

**The configuration is read at upload time, not at commit time.** A run that failed with
``invalid-publisher`` will succeed on a plain re-run once the registration is corrected -
there is nothing to change in the repository and no new commit to push.

A ``workflow_dispatch`` run with ``target: testpypi`` is the dry run; publishing to PyPI
happens on a published GitHub release tagged ``v<version>``, and the build refuses to go on
unless that tag is exactly ``v`` followed by the version in ``pyproject.toml``. The prefix is
checked rather than stripped, because the documentation site publishes a release under a
directory named after its tag and lists only the ones beginning with ``v``.

A dispatch with ``target: pypi`` runs only from a ``v*`` tag, and is checked against
``pyproject.toml`` there exactly as a release is. On any other ref the job is skipped: the
same run started on a branch would have built whatever that branch's ``pyproject.toml`` said
and uploaded it under no tag, with no ``.vsix`` and no documentation directory - and an index
accepts a file name once and for ever, so the only way back is the next version number.

**Nothing is uploaded until the wheel has been installed and run.** Every job of ``ci.yml`` has
passed on the release's commit first, as :ref:`continuous integration <continuous-integration>`
says. The build then installs the wheel it built into a fresh virtual environment, its
dependencies from the index, and ``tools/installed_wheel.py`` runs the installed ``ddd`` in an
empty directory, holding what it answers to the wheel itself: ``ddd --version`` the version the
run publishes - the tag's on a release, ``pyproject.toml``'s on a dry run from a branch - which
the wheel's metadata and the module's ``DDD_MODULE_VERSION`` have to state as well; ``ddd
templates-dir`` a directory holding exactly the templates the wheel carries; ``ddd cmake-dir``
one whose ``Ddd.cmake`` is the wheel's; and ``ddd gui``, started, the wheel's ``index.html`` at
the address it prints. Only then is the wheel handed to the jobs that upload it.

**A release's page on the index links its own documentation.** The README is the description
PyPI shows for a release, and in the tree its links into the documentation point into
``latest/``, which follows ``master``: the right pages for the tree, and for a reader of the
release, pages of what it may not have. So the build points each of them at ``v<version>/``, of
the version ``pyproject.toml`` states, the link to the root of the site among them, and with them
``pyproject.toml``'s ``Documentation`` url, which the index shows beside the description, in its
checkout and before ``python -m build`` reads the two; nothing of that is committed. The
installed check then refuses a wheel whose ``Documentation`` url is not that directory, whose
description links the documentation anywhere else or nothing of it, or that names no
``Documentation`` url at all. That directory is written once Publish has succeeded, so for as
long as Documentation takes after it - longer, for a release waiting on a re-run - the
release's page links pages that are not served yet.

**The version is spelled in eleven files, and a test holds five of them together.**
``src/ddd/__init__.py`` is where it lives: ``docs/conf.py`` imports ``__version__`` rather than
restating it, and the banner of every generated file carries it from there. ``pyproject.toml``,
which the release tag is checked against, and ``editors/vscode/package.json``, which the
extension is packaged with, repeat it, and a test each asserts that they agree with
``__version__``. ``editors/vscode/package-lock.json`` records it twice more - in its own header
and in the entry for the root package - and a test asserts that both agree with ``__version__`` as
well. Nothing else would: what ``npm ci`` compares with the manifest is the *dependencies*, not
the root package's own version, so a bump that edits only the manifest would release a ``.vsix``
of the new version out of a tree whose lock file states the old one. ``cmake/Ddd.cmake`` states
it as ``DDD_MODULE_VERSION``, because the module refuses a ``ddd`` of another release and so
has to know its own - a release that bumps the package and not the module refuses itself - and
a test asserts that too. The other six files spell it out as text and nothing
derives it for them: the wheel file name in ``README.md`` and in :doc:`getting_started`, the two
``ddd --version`` transcripts of that page - only the first of which the transcript test re-runs,
since the second carries a trailing comment and is shown rather than run - and the banner of a
generated file quoted in :doc:`getting_started`, :doc:`generated_artefacts`, :doc:`a2l`,
:doc:`faq` and :doc:`templates`. Bumping the version means walking all eleven in the release
commit.

The publishing jobs name a deployment environment - ``pypi`` and ``testpypi`` in
``publish.yml``, ``testpypi-dev`` in ``ci.yml``. As this repository stands, none carries a
deployment branch policy and none has a protection rule, so nothing in the settings decides
which ref may publish: the workflow does, and a workflow is whatever the ref it runs from says.
A pull request from one of this repository's branches runs that branch's own ``ci.yml``, and a
dispatch runs the dispatched branch's own ``publish.yml`` - where the condition keeping
``publish-pypi`` to a release or a ``v*`` tag lives, so a branch that edits it out publishes to
pypi.org. Anybody who can push a branch here can therefore publish to TestPyPI through
``testpypi-dev`` or ``testpypi``, and to pypi.org through ``pypi``. The development builds add no
route to pypi.org: the token ``ci.yml`` is given names ``ci.yml``, and the publisher on
``pypi.org`` names ``publish.yml`` and ``pypi`` alone. What stands between a pushed branch and
pypi.org is the ``pypi`` environment's protection, and today there is none.

That protection is the maintainer's to set, in *Settings* → *Environments* → ``pypi``: a
required reviewer, who approves every deployment to it, or a deployment rule limited to ``v*``
tags, under *Selected branches and tags*. Against somebody who can push a branch it is the only
lock, not a second one - the workflow's condition is theirs to edit. A tag rule stops a branch
but not a pushed tag, unless a tag ruleset also restricts who may create ``v*`` tags; a required
reviewer stops both. An environment restricted to the default branch instead is the whole of
what a release is not - a release runs from its tag - and rejects the release after a green
build, with *not allowed to deploy ... due to environment protection rules*.

.. _the-steps-of-a-release:

The steps of a release
~~~~~~~~~~~~~~~~~~~~~~

In order, each step waiting for the one before it:

#. **Merge** into ``master`` everything the release is to carry, each change through its pull
   request.
#. **Wait for ci** on ``master``'s newest commit, every job of ``ci.yml`` passing. Publish runs
   all of them but the development builds again on the release's commit and uploads nothing
   until they pass, so what would fail there fails here first, where it costs a pull request
   rather than a release to delete and create again.
#. **Bump the version** in a commit of its own, on a branch, in the eleven files listed above, and
   in no other commit: ``master`` states the release's version from the moment that commit
   lands.
#. **Write the notes** in that commit: ``## Unreleased`` in ``CHANGELOG.md`` becomes
   ``## <version>``, and that section is the release's notes. Merge the commit through its pull
   request, and wait for ci on ``master`` once more: the commit it runs on is the one the tag
   names.
#. **Rehearse the release**, optionally, before it is created: dispatch *Publish* from
   ``master`` with ``target: testpypi``, the dry run above. It is the one rehearsal of the
   release path before a tag exists. On the commit the tag will name, it runs ``ci`` through the
   call, then ``build`` - the pages, the description's links pointed at ``v<version>/``, the
   wheel and the sdist, ``twine check`` and the installed check - and uploads to TestPyPI alone,
   which spends the version there and nowhere else: a second rehearsal of that version is refused
   at its upload, and pypi.org is untouched. It shows GitHub starting Publish with the call - the
   permissions the call grants, checked as the run starts, and ``build`` waiting on ``ci`` with
   the development builds skipped - and the build's checks passing on a runner. It does not show
   the tag check, which a dispatch from a branch skips, the ``.vsix``, which ``extension``
   attaches to a release alone, the upload to pypi.org and the ``pypi`` environment's
   protection, or *Documentation*, which publishes nothing for a dry run.
#. **Create the release** on GitHub, on that commit, with a new tag ``v<version>`` - ``v`` and
   the version ``pyproject.toml`` states, exactly, or Publish refuses it - and the notes of
   ``## <version>``, and publish it.
#. **Publish runs**, on the tag's commit, in this order: ``ci``, every job of ``ci.yml`` but the
   development builds; then ``build``, which compiles the pages, points the description's links
   into the documentation, and the ``Documentation`` url, at ``v<version>/``, builds the wheel
   and the sdist, checks that the wheel carries the pages and that the tag is the version, runs
   ``twine check``, and installs the wheel into a fresh environment and checks the
   installation; then, each waiting for ``build``, ``extension``, which attaches
   ``ddd-<version>.vsix`` to the release, and ``publish-pypi``, which uploads the wheel and the
   sdist to pypi.org. Where the ``pypi`` environment has a required reviewer, as the protection
   above describes, ``publish-pypi`` waits for that reviewer's approval before it uploads, and
   Publish's run, and so the documentation, waits with it.
#. **Documentation publishes** once Publish's run has succeeded - every job of it, the
   ``.vsix``'s included: a run of ``docs.yml`` builds the commit the tag names, publishes it
   under ``v<version>``, lists it in the menu of every page, and reads it back from the site.
   The root of the site lands on it if it is the newest release, which a release candidate
   never is.
#. **Check** what was published: the version on pypi.org, whose page links ``v<version>/`` of
   the documentation; ``ddd-<version>.vsix`` on the release; ``v<version>`` in the menu of the
   site; and, in a fresh environment, ``pip install ddd-tool==<version>`` installing a ``ddd``
   whose ``--version`` answers ``ddd <version>``.
#. **When a job fails**, what to do depends on whether anything has reached pypi.org. Until
   ``publish-pypi`` has uploaded, nothing has - whether a gate failed, the build, one of its
   checks, or the upload itself, refused before it began, as for ``invalid-publisher`` until the
   registration is corrected: *Re-run failed jobs* on Publish's run, for a failure that comes and
   goes or one corrected outside the tree; for one in the tagged commit, delete the release and
   its tag, fix ``master``, and create the release again, its version unchanged, since pypi.org
   does not hold it. A tag Publish refused is remade so too. Once a file is on pypi.org no run of
   the upload passes again, an index taking a file name once: *Re-run failed jobs* runs again
   only what failed and what waits for it, so it serves a failed ``extension`` beside an upload
   that passed, and *Re-run all jobs* cannot pass. A release on pypi.org that no re-run can
   finish has its documentation published by hand: *Documentation*, run from ``master`` with
   the release's tag as ``tag``, which refuses a version pypi.org holds no file of. A run of
   *Documentation* that fails on its own is re-run as it is. A file no re-run can upload - the
   wheel on pypi.org and the sdist refused, say - waits for the next version: every route here
   uploads the whole of ``dist``, and an index takes a file that landed once.
#. **Leave master's version** as the release's: nothing is bumped after a release. ``master``
   states it until the next release commit, and its development builds number themselves after
   it: ``<next patch>.dev<run>`` after a release, and after a release candidate the next
   candidate's, ``0.12.0rc2.dev<run>`` after ``0.12.0rc1``.

.. _delivering-the-editor-extension:

Delivering the editor extension
-------------------------------

The same workflow packages ``editors/vscode`` and attaches the ``ddd-<version>.vsix`` to the
release. That asset is the whole of how the extension is delivered: a permanent url needing
no account and no network policy exception, installed with ``code --install-extension
ddd-<version>.vsix`` or through **Install from VSIX...** in the Extensions view.

The job runs after the tag check rather than beside it, because it names the file it uploads
after the tag; a test pins that ordering.

**It is deliberately not published to the Visual Studio Marketplace.** The marketplace has no
equivalent of trusted publishing, so a step publishing there needs a personal access token from
an Azure DevOps organisation owning a ``sauci`` publisher, and neither the organisation nor the
publisher has been created. So the four pages that say how to install it - the extension's own
README, :doc:`editor_integration`, :doc:`faq` and this one - lead a reader to the release's
asset, and none to a search of the Extensions view, which does not list it.

Publishing there has a prerequisite, which a maintainer creates first: the publisher, once, at
https://marketplace.visualstudio.com/manage, against an Azure DevOps organisation. Its id has to be
the ``publisher`` field of ``editors/vscode/package.json``, which is what makes the extension
``sauci.ddd``. The token is a personal access token scoped *Marketplace* → *Manage*, issued against
*All accessible organizations* rather than a single one - a token scoped to one authenticates and
is then refused when it publishes, which reads as a wrong password rather than a wrong scope. It
expires within a year, and the failure would land on a release PyPI may already hold. Whoever
takes that on puts the install instructions onto the pages named above in the same change; a
test refuses the two halves separately.
