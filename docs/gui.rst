The browser interface
=====================

``ddd gui`` serves a browser interface over one project's description files, on this computer
by default, and opens the browser on it. It reads the project as ``ddd check`` does, draws it as
a graph of its modules, lists its findings, and writes a change made on the page into the
description files when the change's own button is pressed, having said first which files it writes.
It is a preview: its options are not yet part of the stable interface. Section 7.4 of
`SPEC.md <https://github.com/Sauci/ddd/blob/master/SPEC.md#74-browser-interface>`_ says what a
project may rely on from it.

This page names everything as the screen names it: a button, a tab, a field or a heading as
:guilabel:`Show changes`, and a sentence the page or the server says as
``Analysing the project…``.

What it is for
--------------

It is for the work that is a chore by hand across several files: making the components that
share a variable agree on it, typing a curve's values, keeping a vocabulary of units, taking
files in and out of the project, and asking whether the project can replace a delivery made
before. Every change keeps each file's own layout, so an editor open on the same files goes on
working beside it, and once it is written the project is analysed again, as ``ddd check`` would
analyse it.

It does not stand in for ``ddd check`` in a build, nor generate code
(:doc:`generated_artefacts`), and some changes stay a text editor's (:ref:`gui-guide-cannot`).

.. _gui-guide-starting:

Starting it
-----------

.. code-block:: text

   $ ddd gui examples/demo/demo.ddd.json  # serves until Ctrl+C

``ddd gui`` opens the project description it is given, or, without one, the start page. It
prints ``ddd gui (preview) serving`` and the address it serves, opens a browser on the page,
signed in, and serves until it is interrupted with Ctrl+C. A released ``ddd-tool`` carries
the pages it serves; a source checkout builds them first, with ``npm ci`` and ``npm run build``
in its ``gui`` directory.

To use another browser on this computer, paste the printed address into that browser's own
address bar. A page that has lost its sign-in says what to do: open the address ``ddd gui``
printed in its terminal, or, if that address was opened already, stop ``ddd gui`` (Ctrl+C),
start it again and open the address it prints then. :doc:`gui_security` says what the address
and the sign-in protect, and from whom.

Its options:

* ``-b DIR`` names a build directory as for ``ddd lsp``, and may be given again for another. The
  build records under it say which severities apply and which image each project is built as.
  Without it, ``build``, ``out`` and ``cmake-build-*`` in the directory ``ddd gui`` was started in
  are searched.
* ``--no-browser`` opens no browser and prints the address, which signs in: paste it into the
  address bar of the browser, or of the profile, to sign in. Without it, ``ddd gui`` opens the
  browser Python's ``webbrowser`` module picks for this computer, and hands it a one-time address
  of its own instead of the printed one, so that the printed address never reaches a browser's
  command line. The ``BROWSER`` environment variable names the browser to open instead: a program,
  run with that one-time address as its one argument, or a command line holding ``%s``, run with
  the address in place of ``%s`` - which is how a browser is started with a profile of its own,
  with the option that browser takes for it. A Windows path in that form has to be quoted or
  written with forward slashes, since the command line is split as a POSIX shell splits it, which
  drops a backslash outside quotes. If that program cannot be run, or exits with a failure,
  ``webbrowser`` goes on to the next browser it knows: the next one ``BROWSER`` names, and after
  the last the browser it picks for this computer, which is the one :doc:`gui_security` asks not
  to open ``ddd gui`` in unless it has a profile of its own. ``--no-browser`` opens none of them.
* ``--port N`` fixes the port, which the system otherwise picks.
* ``--host 0.0.0.0`` listens beyond this computer for a container, on a fixed ``--port`` that the
  container publishes on its host's loopback alone, as :doc:`gui_security` shows. ``--host``
  takes that address, the default ``127.0.0.1`` or a name resolving to either, and refuses any
  other. Listening beyond this computer, ``ddd gui`` opens no browser, and prints a second line,
  ``ddd gui: listening on`` the address and the port, which tells the reader to publish the port
  only on the host's loopback.

The start page, :guilabel:`Open a project`, lists the project descriptions found under the directory
``ddd gui`` was started in, at most four directories down, hidden directories, ``node_modules`` and
build directories left out, and the projects the build records name: each by its name and its path,
with the image a build record says it is built as. It says above the list that ``Opening a project
runs the plugins its descriptions name.``, and lists after the projects the descriptions it could
not read, under :guilabel:`Project descriptions that could not be read`, then the build records
it cannot use, under :guilabel:`Build records not used`, each with why. With no project to list, it
says ``No project description was found here. Start ddd gui with the path of one.`` instead, or,
where it found descriptions and could read none, that none could be read. The project open is
marked :guilabel:`Already open`: pressing it goes back to that project as it stands, its analysis
and what can be undone kept, where opening another starts afresh. The masthead's
:guilabel:`Projects` button leads back to the start page.

Opening a project answers at once with its name, read from its description as it stands and kept in
the heading until another project is opened, in that page or another: the server has one project
open at a time, and every page names the new one from then on, by its description's file until the
server has said its name. Until the first analysis lands, ``Analysing the project…`` stands where
the tab's own content goes, and nothing does once one has failed or ``ddd gui`` has stopped, which a
banner under the masthead says. What needs the analysis is refused before then, saying ``the open
project has not been analysed yet``.

Finding your way
----------------

Every page of a project has one masthead: :guilabel:`ddd gui` and :guilabel:`preview`, the
:guilabel:`Projects` button, a button named after the open project, which leads to its Graph,
and :guilabel:`Go to a variable`. That field goes to a variable by a part of its name, listing
at most fifty of the names holding it and saying how many more do, and opens its panel on the
page of the component producing it, or of the first declaring it where none does. Under the
project's name stand its eight tabs: :guilabel:`Graph`, :guilabel:`Table`, :guilabel:`Units`,
:guilabel:`Types`, :guilabel:`Shared files`, :guilabel:`Files`, :guilabel:`Findings` and
:guilabel:`Compare`.

On a component's page and on every tab but the Graph and the Table, selecting a row opens its
panel beside the table. A panel that changes something says first, in one line, which files the
change writes - past four, three of them and a count of the rest. :guilabel:`Show changes` shows
the lines it removes and adds, each under its file's name and its line, and the button under
them writes them: :guilabel:`Apply to 1 file`, say, or the panel's own word for its change.

A tour by task
--------------

Settle a disagreement
~~~~~~~~~~~~~~~~~~~~~

On the :guilabel:`Graph`, an arrow joins two modules sharing variables, labelled with how many,
and coloured by the worst disagreement between them. Pressing an arrow whose ends disagree about
one variable opens that variable's panel; about several, a list titled after the two modules
asks which. An arrow whose ends agree opens nothing.

A variable's panel shows every key its declarations share, says which of them they disagree
about, and settles one on every declaration at once. Limits that no declaration states are
written on the producer - on each of two, where two produce the variable - its readers leaving
them to it as ``ddd check`` reads them; a variable no declaration produces is refused them, since
none is the one to state them. The panel opens on the first key in disagreement, and any other
row can be selected instead; choose a value in the field under the table, and the panel says
what the change writes, ``Planning…`` standing in its place while it is worked out.

.. figure:: ../gui/screenshots/references/components--variablepanelview--disagreeing.png
   :alt: The panel of the variable ValueA: a table of its keys with a column for each of the
         three components declaring it, the unit row selected and marked as changing in
         Controller, a field choosing the unit percent, the line naming controller.ddd.json as
         the one file changed, and the Apply to 1 file button.

   ``ValueA``'s three declarations disagree about its unit and its conversion. The unit row is
   selected, ``%`` is chosen, and Controller's ``rpm`` will change: one file is written, and the
   code of the components reading the variable is not touched.

The panel says what it does not do: ``Renaming the variable and changing its scope are done in
its file, in the editor.`` A declaration naming a type and one spelling what that type fixes
agree, as ``ddd check`` reads them: the ``typename`` row disagrees only where two declarations
name different types, and a unit of no text beside none is no disagreement.

The ``limits`` key is typed into two fields, :guilabel:`Min` and :guilabel:`Max`, whose bounds
are read and sent as :ref:`gui-guide-numbers` says. Before a value is applied the panel asks
whether each file it would change would still load, which :ref:`gui-guide-unasked` says more
of.

The same settlement waits on the :guilabel:`Findings` tab. A ``definition-mismatch`` finding carries
a button for each key in disagreement that one change settles on every declaration, bringing every
declaration that disagrees to the producer's value: ``Use the unit declared in controller (the code
of the readers is not touched)``. The direction is never the reader's to choose, and what a finding
offers, and where it offers nothing, is in :ref:`gui-guide-settling`.

.. figure:: ../gui/screenshots/references/components--findingpanelview--mismatch-with-two-fixes.png
   :alt: The panel of a definition-mismatch finding on user_interface.ddd.json, with a button
         opening ValueE, two buttons settling its datatype and its unit as declared in
         controller, and the lines changed in two files.

   A ``definition-mismatch`` finding on ``ValueE`` offers to settle its datatype or its unit as
   the producer declares it. The unit is chosen, and the change writes the two files that
   disagree with the producer.

Edit a curve
~~~~~~~~~~~~

The :guilabel:`Table` tab lists the components, each with its errors and its warnings, and a row
opens the component's page. Its table lists the component's declarations, by :guilabel:`Scope`,
:guilabel:`Name`, :guilabel:`Kind`, :guilabel:`Type`, :guilabel:`Shape`, :guilabel:`Unit` and
:guilabel:`Findings`. A unit opens the variable's panel with its unit selected; a shape the page can
draw as a grid opens the declaration's values, on a page of its own with a way back,
:guilabel:`Back to Controller`. Which shapes offer it is in :ref:`gui-guide-values-offered`.

.. figure:: ../gui/screenshots/references/components--componenttableview--every-column.png
   :alt: A component's table of eight declarations, with the columns Scope, Name, Kind, Type,
         Shape, Unit and Findings, some shapes and units drawn as links, and the findings of one
         row as chips.

   A component's eight declarations. Each shape in a link's colour opens the declaration's
   values, and every unit, a grey ``none`` as well, opens the variable's panel on its unit;
   ``PairCurve`` ends with its two findings.

The values page shows a grid, in :guilabel:`Physical` or in :guilabel:`Raw`, labelled by its
axes' breakpoints, or by plain indices where it has none. An object converted by a table of points,
or laid against an axis that is, is shown in raw alone, and a sentence says so where the two buttons
stand otherwise. The grid has a column for each its shape has, and a row for each: a breakpoint only
labels its column, so the columns past an axis's last breakpoint are drawn unlabelled and a
breakpoint past the shape labels none. A cell the file does not state - past the end of a short
``init``, or any cell of a declaration stating none - is drawn hollow, empty under a dashed border,
its name saying it is not stated. Under the grid the values are drawn as a picture, which changes
nothing. It draws what the file states, as the cells do: a scalar's one value draws none, and nor
does a grid whose file states nothing, every cell of it hollow.

Cells typed into are held together, each showing what was typed into it, and previewed as one
change - in a sentence naming how many elements it sets, the first five of them and what each is set
to, then how many more, and the producing file it lands in - that one Apply writes, like every other
change here, and one undo puts back. The sentence and Apply stay at the foot of the window while
they are offered, however tall the grid. A table copied from a spreadsheet and pasted into the grid
replaces every value at once, as the line under the grid says; :ref:`gui-guide-values` says how a
cell typed or pasted is planned. One value pasted into a cell - a single cell of text, a trailing
line break aside - is no table: it sets that cell as if typed into it, held with the cells typed
before it; anything more, pasted into a cell or anywhere else in the grid, is a table.

.. figure:: ../gui/screenshots/references/components--valuesgridview--three-cells-typed-as-one-change.png
   :alt: The values page of the curve CurveA: Physical selected, the axis AxisA in hertz above
         six cells in milliseconds, the picture of the curve, and at the foot a sentence setting
         three elements, the lines changed in controller.ddd.json and Apply to 1 file.

   Three cells of ``CurveA`` typed, held as one change: the sentence names the three elements
   and their values in physical, and the preview the one line of ``init`` that changes, in raw
   counts.

Adopt a vocabulary
~~~~~~~~~~~~~~~~~~

The :guilabel:`Units` tab lists every unit the project states, with what states it. A project
with no units file checks no unit against a vocabulary, and the tab offers to adopt one:
``units.ddd.json``, written beside the project description with every unit in use and included
in the project. A project whose units files list no unit is offered the same, the units going
into the first of them. :guilabel:`Show changes` opens the preview, :guilabel:`Adopt a
vocabulary`, and :guilabel:`Adopt 8 units` writes it. Adopting reports nothing that is not
reported already.

.. figure:: ../gui/screenshots/references/components--adoptbannerview--preview-shown.png
   :alt: The Units tab of a project with no units file: a banner offering to adopt the eight
         units in use, the table of units, and the Adopt a vocabulary panel showing the line
         added to demo.ddd.json and the new units.ddd.json, with the Adopt 8 units button.

   Adopting writes two files: the project description gains an include, and ``units.ddd.json``
   is new.

A unit's panel lists where it is stated, and renames it wherever it is stated, merging it into
the unit it is renamed to where that one is in the vocabulary already. Where the project has a
vocabulary, a unit not in it is offered :guilabel:`Add to the vocabulary`; a unit in it takes a
description, saved with :guilabel:`Save`; and one in it that nothing states is offered
:guilabel:`Remove from the vocabulary`.

.. figure:: ../gui/screenshots/references/components--unitpanelview--outside-the-vocabulary.png
   :alt: The panel of the unit RPM, not in the vocabulary and stated in two places, with an
         unknown-unit error, the Add to the vocabulary button, and a rename to rpm offered with
         Apply to 2 files.

   ``RPM`` is not in the vocabulary. It can be added to it, writing ``units.ddd.json``, or
   renamed to ``rpm``, which is, merging the two in the two files stating it.

Undo
~~~~

Every change applied here can be undone while ``ddd gui`` runs, the newest first: a button beside
the project's name says what it would put back, :guilabel:`Undo the vocabulary adopted` for one.
Pressed, it opens a strip saying which files it puts back and which it removes, the lines on
request, and its own button writes them. A file saved elsewhere since cannot be put back: the strip
names it, nothing is written, and that change leaves the list, the one before it offered in its
place. A change whose file cannot be read or written is not taken off the list: it waits there, to
be put back once the file can be. The list keeps the last fifty changes, lives in the running server
and ends with it. Changes made in an editor are the editor's to undo.

.. figure:: ../gui/screenshots/references/components--undostripview--changes-shown.png
   :alt: The heading of the project DemoDevice with the Undo the vocabulary adopted button, the
         line saying it puts back demo.ddd.json and removes units.ddd.json, both files' lines,
         and the Put back 1 file and remove 1 file button.

   Undoing an adoption of one unit, ``rpm``: the project description is put back without its
   include of ``units.ddd.json``, and that file is removed.

Compare with a delivery
~~~~~~~~~~~~~~~~~~~~~~~

The :guilabel:`Compare` tab asks whether the open project can replace a baseline: a dumped
dictionary, or a project or component description, at a path under the directory ``ddd gui``
was started in, typed into :guilabel:`Baseline`. :guilabel:`Compare` answers with a verdict and
the findings. Its verdict is the one ``ddd compare`` exits on, and the project's own errors count
in it as the baseline's and the comparison's do, so that a project the Findings tab shows errors
on cannot replace a baseline; the answer says how many errors the project has of its own. While
``plugin-changed`` stands as an error, as it does by default, it is one of them, so the verdict
is a refusal until the server is restarted or the plugin's file holds the bytes it was imported
from again, where ``ddd compare``, which imports every plugin afresh, never files it. A plugin that
a baseline names by its path is held to the same, and told among the baseline's findings.

:guilabel:`Renamed objects` lists the objects the comparison found renamed, by id, old name and new:
the pairs ``ddd compare --renames`` writes to a file, for migrating datasets and recordings. A
project or component given as the baseline runs the plugins it names; a dumped dictionary runs none.
What the tab does with a finding, and with a baseline it refuses, is in :ref:`gui-guide-compare`.

.. figure:: ../gui/screenshots/references/components--compareview--cannot-replace-the-baseline.png
   :alt: The Compare tab: a baseline path, the verdict that this project cannot replace it,
         four findings with one of the baseline's own open in a panel, and the renamed objects.

   The project cannot replace its baseline: four findings, one of them the baseline's own, and
   one object renamed.

The tabs
--------

:guilabel:`Graph`
   The project opens on a graph of its modules, with an arrow per pair coloured by the worst
   disagreement between them, as above and as :ref:`gui-guide-graph` says. A module opens its
   component's page, and hovering one keeps it and its neighbours bright. :guilabel:`Search modules`
   dims every module whose name does not hold the text, counting the others, and Enter centres the
   first. Modules dragged keep their place in this browser; :guilabel:`Tidy` forgets the places and
   lays the graph out again, :guilabel:`Fit` brings every module into view, and the plus and minus
   buttons at the graph's lower left zoom it in and out. A project too large for the full layout is
   laid out in ranks only, and says so. A line above the graph says when the project has no
   dictionary: its modules are then drawn without arrows, and none at all where its own description
   did not load.

:guilabel:`Table`
   The components, each with its errors, its warnings and its file, and a filter
   (:ref:`gui-guide-tables`). A component's page adds a declaration with :guilabel:`Add a
   declaration` - a variable the project declares already, or a new object of one of six kinds,
   ``measurement``, ``parameter``, ``value_block``, ``curve``, ``map`` or ``axis`` - whose
   :guilabel:`Name` list offers at most fifty of the project's variables at a time, and says how
   many more match. On a component's page, the panel a row opens also takes the declaration's own
   description, typed into :guilabel:`Description in Controller` and applied, and :guilabel:`Remove
   from Controller` takes the declaration out of that component (:ref:`gui-guide-component`).

:guilabel:`Units`
   The units, and the vocabulary, above.

:guilabel:`Types`
   The types the project declares, with what each fixes and what names it; what a scalar type fixes
   is changed there, and renaming a type rewrites every declaration and member naming it in one
   edit, but an external type is refused, its name being the one the header defining it spells. A
   structure's members are shown, and not changed. :ref:`gui-guide-types` has the rules a type's
   values are held to there.

   .. figure:: ../gui/screenshots/references/components--typepanelview--a-structure.png
      :alt: The panel of the structure Sensor_t: its description, a rename field, where it is
            used, its four members, and a duplicate-type error.

      A structure's panel: its description and its name can be changed, its members only read.

:guilabel:`Shared files`
   The constants, the memory sections and the measurement rasters, each with what it states and what
   names it. What an entry states is changed in its panel; :ref:`gui-guide-shared` says what
   renaming, removing and declaring one does, and what each refuses. :guilabel:`Declare an entry`
   declares a new one.

   .. figure:: ../gui/screenshots/references/components--sharedtableview--all-three-vocabularies.png
      :alt: The Shared files tab: two constants, three rasters and two sections, each with its
            vocabulary, what it states and how many places use it, under the Declare an entry
            button.

      Two constants, three rasters and two sections, and what each states.

:guilabel:`Files`
   The project description's own ``includes``, an entry per row, a pattern followed by the files it
   matched. :guilabel:`New file` creates a description of the kind chosen beside the project
   description and includes it. :guilabel:`Add a file` includes a file that is there already, by its
   path from the project description's directory, and lists the errors it would bring rather than
   refusing for them, one that keeps a file from loading with its place in that file. Selecting a
   row offers :guilabel:`Remove from the includes`, which leaves the file on disk, and is refused
   where it would bring an error the project has not got now. What each action does, and refuses, is
   in :ref:`gui-guide-files` and :ref:`gui-guide-refusals`.

   .. figure:: ../gui/screenshots/references/components--filestableview--a-pattern-with-its-matched-files.png
      :alt: The Files tab's table: five files, then the pattern sensors/*.ddd.json with the two
            files it matched indented beneath it, each with its kind.

      A pattern's row, with the two files it matched beneath it.

:guilabel:`Findings`
   Every finding, worst first, with a filter; a component's page lists its own file's under
   :guilabel:`Findings in this component`, below its declarations. The Findings and Compare tabs
   list a disagreement on each file it concerns, as the component table counts it on each, and
   the line above each of the three tables counts it once, as ``ddd check`` and ``ddd compare``
   do. The Findings tab's File column, a plan's consequence and the lines a change prints name
   two files of one name in different folders by as much of their paths as tells them apart. A
   finding's panel leads to what it names. A ``missing-id`` finding offers an id, and a
   ``definition-mismatch`` one its settlements, as the language server offers them in an editor.

:guilabel:`Compare`
   The comparison with a baseline, above.

What it writes, and when
------------------------

Nothing is written before a change's own button is pressed, and every change says first which files
it writes. A change writes every file it changes, or none of them: a file saved from elsewhere since
the change was planned refuses it whole - ``A file changed on disk, so nothing was written.``, the
page then showing the files as they are - and so does a file that is read-only, named in the
refusal. A change keeps each file's own layout, and :ref:`gui-guide-writes` says how it is written.
A file it creates is written beside the project description, with that description's indentation and
line endings, and included in it by the same change. Only the open project's description files are
written, and new ones beside its description, under the directory ``ddd gui`` was started in, or
under the project's own where it lies elsewhere, which :ref:`gui-guide-served` describes. The
heading says what the last change wrote, and where findings are listed, ``Updating the findings…``
stands until the project has been analysed again. :ref:`gui-guide-waiting` has what is answered
while the project is analysed again, and which plans wait for it.

Two changes are never made here. One that would change which plugins the descriptions name is
refused: that change is made in a text editor. And no change is written under the build tree of a
project a build generates, which :ref:`gui-guide-generated` describes. Neither holds for an undo,
which puts the files of its change back as they were before it.

Working beside an editor and a build
------------------------------------

``ddd gui`` looks at the files the project reads about every second, and analyses the project again
when one has changed, whoever changed it: a save from an editor shows on the page without a reload.
Where the save takes away what an open panel shows, the panel closes and the page says so: ``This
finding is no longer reported.`` for a finding on the Findings tab (the Compare tab closes a
finding's panel without a word), the name and ``is no longer declared in the open project.`` for a
variable, a type or a shared file's entry, and the name and ``is no longer stated or listed in the
open project.`` for a unit.

Every page of the open project, a component's among them, says under its masthead why the last
analysis failed, and, while ``ddd gui`` runs, that it tries again about every second until one
succeeds; the files that did not load, each named as a refusal names it and leading to the Findings
tab filtered by the name its File column draws it by, where the finding saying why is listed - past
four, three of them and a count of the rest, which leads to the Files tab; and each build record
this DDD cannot use, by its path from the project's directory, with its reason. While a file did not
load, the Graph's line on a project with no dictionary names it as the cause.
:ref:`gui-guide-failed` says what is printed in the terminal and what a record not used says.

The language server and ``ddd gui`` run the same analysis, so an editor and a browser open on
one project agree on what is wrong. Both read a build's records, so that the severities the build
sets apply on the page as they do in the editor and in the build (:doc:`build_integration`).

A plugin named by its path that is saved with other bytes than the server imported it from is
reported with ``plugin-changed`` on its file, until the server is restarted
(:ref:`gui-guide-watching`).

When ``ddd gui`` stops, the page says so under its masthead - ``ddd gui has stopped. Start it
again and open the address it prints.`` - and a tab whose project had not been analysed yet
shows nothing at all.

.. _gui-guide-cannot:

What it cannot do
-----------------

* Rename a variable or change its scope, which is done in its file, in an editor.
* Change a declaration's kind, which is done in its component's file, in an editor.
* Give a declared variable a conversion or dimensions none of its declarations states, or a type
  a conversion it does not state: a panel offers only those stated, and any other is written in
  an editor.
* Place a definition in another section or raster, which is done in its file, in an editor.
* Edit a ``condition``, an ``a2l`` block or ``extensions``, which is done in the file stating
  them, in an editor.
* Declare a type or remove one, which is done in a types file or a component's ``types``, in an
  editor.
* Rename an external type, or change a structure's members.
* Repair a file whose text does not parse, which the page names as not loaded: that is done in
  an editor.
* Change which plugins the descriptions name, or write under the build tree of a generated
  project, an undo aside.
* Take a large table whole. A table past about 10,000 counts is not one ``ddd gui`` takes: one whose
  counts outgrow the address a request carries - past about 8,000 counts of five digits each - is
  refused as it is pasted, before anything is asked of the server, in a sentence naming the object
  and saying to set its values cell by cell, or in its file in an editor. Any other plan whose
  request would outgrow that address is refused the same way, naming its route.
* Open two projects at once.
* Undo a change once ``ddd gui`` has stopped, or one made in an editor.


.. _gui-guide-details:

What each screen does, in detail
--------------------------------

The sections above follow what a reader does. What follows is what the screens do in each case, one
section to a topic, for the reader who needs the rule: the sections above point here.

.. _gui-guide-graph:

What the Graph draws
~~~~~~~~~~~~~~~~~~~~

The project opens on a graph of its modules - its components, and each description of it but its own
whose text does not parse, which no reading tells from one, named by its file and drawn as not
loaded - an arrow per pair coloured by the worst disagreement between them, with the component
table, a Units tab - listing the project's units and maintaining its vocabulary - a Findings tab of
every finding, worst first, and a Compare tab asking whether the open project can replace a baseline
delivery the reader names, one tab away.

``Laying the project out…`` stands in the graph's place until it is first drawn, the rest of the
page in use meanwhile. Where the components read one another in a chain too long for the full
layout, the graph is laid out in ranks alone, and the page says so: ``Laid out in ranks only: the
project is too large for the full layout.``

.. _gui-guide-settling:

Settling a key on every declaration
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A ``definition-mismatch`` finding carries the settlement of a key as a button of its own, one per
disagreeing key, reaching every declaration that disagrees, not only the one the finding names.

Opened on a consumer it takes the producing component's value; opened on the producer's own row,
where the same disagreement is filed a second time, it sends that value outward - never a direction
the reader chooses.

That value may be silence: a producer stating no unit where its readers state one is settled by
taking it out of all of them, from either row.

Nothing is offered where the variable has no single producer - several components writing it, or
none, leaves no owner to take a direction from; the variable's own panel, one click from the
finding, still takes a value the reader chooses. It refuses one that a declaration cannot take, such
as a value for a key its named type fixes, a second name for its storage, or a value for a key its
kind does not have. One that would keep a file from loading it plans, saying so first
(:ref:`gui-guide-unasked`).

A key is offered only where one change settles it for every declaration: never ``kind``, the one key
no edit may carry between declarations, and not a key some declaration could neither take nor drop -
one its named type fixes, one its kind does not allow, or the ``datatype``, ``conversion`` or
``typename`` its own storage is made of.

Nor is a button the cause of a ``schema`` error that the declaration and the type it names can say,
which no severity turns down: the writer's ``float32`` is not offered under a reader's enumeration,
nor a unit beside a string, nor a ``float64`` under a factor of two where the declaration states no
limits, nor a dimension taken out of a declaration naming a string type, because the file that
writes it would not load.

.. _gui-guide-unasked:

What the panel's check does not ask
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Before a value is applied, the panel asks of each declaration it changes whether its file would
still load, from that declaration and the type it names alone. Where one would not, a sentence
above Apply names the declaration and says why, in the words ``ddd check`` would file it in, and
Apply writes the value all the same: the file then does not load, and nothing more is settled
until it is mended. What needs more of the project than the declaration and the type it names
is not asked: whether a type or an axis it names is declared, the number a constant a shape
names comes to, the leaves of an array of structures, the elements of a map over its axes, and a
plugin's ``extensions``. The next analysis reports those, as it reports them of a change made in
an editor.

.. _gui-guide-component:

A component's page
~~~~~~~~~~~~~~~~~~

A component's page adds a declaration to its interface - a variable already declared, carrying the
producer's keys where there is one and the project's own where there is not, or a new object of one
of six kinds - and takes one away.

A variable another component declares ``local`` is not offered: no other component may declare it in
any scope, and writing the declaration would be a ``local-conflict``; its name typed in as a new
object's all the same is refused, naming the component that keeps it.

A component's page also holds the description of that component's own declaration of the variable,
in the variable's panel, as a text field: a description is the declaration's and not a key the
declarations share, two components describing one variable in their own words.

A change of it is planned, previewed, applied and undone as that of any key the panel writes, and is
made in that declaration's file alone; emptying the field takes the key away, the default being the
empty text.

The panel of the project screen, where no component is in view, offers none.

.. _gui-guide-values-offered:

A component's table, and the values it leads to
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A component's table has a row for each declaration of its interface. Its Shape column spells the
shape - the dimensions, each as the Types tab spells a member's, the kind's own word for a curve, a
map or an axis, ``scalar`` for a number of no dimensions, which is a declaration stating its own
datatype or naming a scalar type - and its Unit column reads the unit the declaration means, its own
or the one a type it names fixes, as its panel does.

The Shape text is a button to the declaration's page where its values make a grid that has a cell to
draw, and plain text where they do not.

The page shows its values as a grid, laid against its axes' breakpoints or plain indices and named
with the axis on each edge, in physical or in raw by a toggle.

An object whose conversion is a :doc:`table of points <file_formats/conversions>`, or one laid
against an axis whose conversion is, has no such toggle: the page works out no physical value from a
table, so the grid shows raw counts and takes raw counts, typed or pasted, and a sentence in the
toggle's place names the one of the two that is under the table.

A scalar, a number of no dimensions, reads ``scalar`` there and opens the same page as a grid of one
cell, its ``init``: the cell reads 3200 in raw and 800 in physical for ``ParameterA`` of
``examples/demo``, a value typed into it changes the declaration's own ``init`` alone - added, and
shown as a line of the preview, where the file states none - and nothing is drawn of one point, nor
a table pasted into it.

A declaration a file initialises with text, whether a number of no dimensions or a block of them,
has no cell for a value, and nor has a declaration of no shape initialised with a list: the Shape
column offers no button for either, for a reader of such a variable as for its producer.

It offers none for any row while the project does not resolve, whether a file does not parse or a
datatype is one the schema refuses, nor for a declaration with an ``init`` its shape cannot hold,
nor for one the analysis dropped - a dimension naming a constant nothing declares, or a curve over
an axis it dropped - nor for a reader of any of them.

A variable produced in more than one place keeps its button at each producer and at a reader, and
opens its page; an edit of it alone is refused.

A grid holding a whole number the page cannot show exactly, at or past 2^53, still opens its page,
which says why it draws none.

A declaration naming a type is offered the page as soon as the table is read, the project's types
not waited for: a scalar naming a scalar type reads ``scalar`` and a value block naming it keeps its
dimensions.

No button is offered either where the values make no grid: a declaration naming a structure or an
external type, whose values are its members' or the target's, a shape of more than two dimensions,
or a curve, a map or an axis naming a structure.

A row whose shape the table cannot read has no button either, the shape being its label.

The values page of a name the project declares and has no grid for says why: a structured variable's
values are its members', and an object the analysis dropped, or a curve over an axis it dropped, is
left out by a finding, which the page quotes. Only of a name nothing declares does it say that the
project declares no such name.

.. _gui-guide-values:

Cells typed and pasted
~~~~~~~~~~~~~~~~~~~~~~

A cell the file does not state, typed into, is planned as any cell is, the whole ``init`` written
where the array lacks it, and the preview shows what is written.

Each cell typed is written where it stands, the rest of the file staying as it was, its spellings
and its layout too, where the file writes its ``init`` out far enough to hold them; where it states
one value for every cell, states none, or writes too short an array, the whole ``init`` is written
instead - the cells typed set in it, every other holding the value the file states for it, or zero -
and the preview shows it.

A cell keeps the reading it was typed in: turned from physical to raw, the grid shows the count it
sets. A physical value, typed or pasted, is read again as the file changes: a new factor gives it
another count, and a conversion that is now a table has it refused, as the page works out no raw
count from one.

A cell typed back to its file's value - a ``float32``'s to the same float32 - drops out of the
change, and a cell the page refuses holds Apply back for them all, named in the sentence.

A plan whose edit would leave its file as it was, every byte the same - a table pasted over the
values the file spells, a description typed as it stands - is no change, and is offered as none.

A table copied from a spreadsheet is pasted anywhere in the grid to replace every value of the
object at once - the object's own shape, or exactly one row and one column larger for the header
pasted along with it - previewed and undone the same way, in place of any cells typed before it, as
a cell typed after it takes the table's place.

Its header is discarded unread, and the preview's sentence says that the first row and column pasted
are taken for a header and not written: a table of that size is read so whatever it holds, and one
whose header names a different axis is caught by that preview, not by the paste itself.

A paste of no text at all - nothing, or an image alone - changes nothing: the cell it is pasted into
keeps what was typed there, as any text field keeps its text.

Under the grid, the object's values are drawn as a picture too: a marker at each point and a line
joining them where a row holds more than one, laid against its axis's own breakpoints - unevenly
spaced, exactly as those breakpoints are - or over plain indices where it has no axis, or one
stating fewer breakpoints than the shape has columns, its ticks then reading the indices too, and no
axis named under them, with its declared limits ruled across it wherever they fall inside the drawn
range - none for an object under a table, whose limits are physical and come to no raw count the
page works out.

It follows the same toggle, offers no control of its own, changes nothing, and is drawn under a
read-only grid exactly as under a writable one.

The toggle always rescales to its own range: for a positive conversion the same numbers in a
different unit draw the very same picture, only the readings along its edges changing; a negative
one - legal here - mirrors the curve instead of leaving it alone.

.. _gui-guide-numbers:

How a number is read and written
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Every field of the page reads a number the same way, in decimal notation: an optional sign, digits
with an optional fraction or a fraction alone, and an optional exponent, the white space around it
ignored.

A number written in hexadecimal, binary or octal, ``Infinity``, ``NaN`` and digits parted by
underscores are refused in one sentence, the same in every field, and no change is planned from
them - but a size and a dimension, which may name a constant, read ``Infinity`` and ``NaN`` as
names, as they read any name.

A comma is a decimal point where it cannot group thousands - after a first group of 0 or of more
than three digits, or before anything but exactly three digits - and groups thousands where it
cannot be a decimal point, two of them or a point after it; text holding both has its decimal point
last, so ``1.234,5`` and ``1,234.5`` both read 1234.5.

Values read together - a block pasted, the cells typed into a grid, a range's two fields - read a
comma that could be either as the others show theirs, where they all show one reading: ``0,5`` makes
``1,250`` beside it one and a quarter, and ``1,234,567`` makes ``1,500`` beside it fifteen hundred.

A block pasted whose values show both readings is refused, in a sentence saying what it mixes, and
so is one whose decimal comma stands beside a point that is the decimal point; cells typed are each
read as they are written.

A comma that could be either, ``1,200``, is refused with the choice of what it means one press away
where nothing else decides it, the same for a cell typed into and for a block pasted, and an answer
given stands, whatever is typed after it.

Only the grid offers that choice: a range's two fields, a size, a dimension, a constant's value, a
section's alignment and a raster's event refuse such a comma in the same sentence, and a range's
sentence names the field it is about.

A boolean takes 0 and 1 alone, in physical as in raw.

An axis whose points rise, each above the one before it - a cell the file does not state counting as
the zero the startup code makes of it - keeps them rising where its storage holds every one of them:
a cell typed, the cells typed together or a table pasted that would leave them not rising is
refused, in the sentence ``init-invalid`` reports such points in.

An axis whose points do not rise, or one holding a point its storage does not hold, is mended a cell
at a time, whatever each cell leaves.

The page holds a number as a double, which past 2^53 no longer holds every whole number, so a cell
of an integer datatype refuses a number past 2^53 either side of zero, however it is spelled, where
it is typed or pasted in raw, and a fraction the double would drop with it; in physical it refuses a
value whose raw count lies past 2^53.

A float's cell takes every number as the double it is, but none past what its float holds, nor one
rounding to zero in it; typed or pasted in raw into a ``float32`` cell, a number is planned as the
float32 it rounds to, so C's ``3.4028235e38`` is FLT_MAX's own double.

A physical value comes to its raw count exactly, worked out on the decimals typed and the
conversion's own: a whole datatype's count is the nearest one, an exact half going to the even
count, either side of zero; a float's is the float its datatype stores nearest, spelled as briefly
as it reads back, so 0.3 at a factor of 0.1 is 3.

FLT_MAX, either side of zero, is its own double, 3.4028234663852886e+38, planned so and shown so in
raw: its briefest spelling, 3.4028235e+38, is a double past it, which ``ddd check`` refuses a
``float32``.

A float's value is written as a float, its whole numbers too, and a boolean's as ``true`` or
``false``.

Physical shows a whole datatype's raw count as the exact product, the count times the factor plus
the offset, and a float's as the shortest decimal whose plan comes to that same float - a
``float32``'s being the float32 its file's number rounds to, which raw shows the same way, so a
``float32`` its file spells ``0.10000000149011612`` reads 0.1 - never cut at twelve significant
digits and never with the tail of the double arithmetic: 255 counts of 0.03 read 7.65, and a float64
of 1234567890123 reads so.

A grid holding a whole number past 2^53, among its values or its axis's breakpoints, or one at 2^53
in a ``uint64`` or ``sint64``, says it cannot show it rather than draw another number.

A ``uint64`` or ``sint64`` value that large is set in the file; from the page neither takes a whole
number at 2^53 or past it, as a value or as a limit, whether it is written in digits or as a float.

The two fields a variable's or a type's range is typed into, :guilabel:`Min` and :guilabel:`Max`,
show a bound past 2^53 in its file's own digits and weigh a bound by the datatype the declarations
state: a float's as the double it is, refused past every double or where it rounds to zero in one,
and any other's refused past 2^53 however it is spelled, and where it has a fraction the page cannot
hold exactly. A bound is sent in the digits it was typed in, ``1e3`` as ``1e3`` and ``12.50`` as
``12.50``, a float's given a point where it was typed whole.

.. _gui-guide-types:

The Types tab
~~~~~~~~~~~~~

A value the type's entry would not load with - a datatype that is none, a maximum below its minimum,
a factor of 0 - is refused there before it is planned, in the words ``ddd check`` files it in, since
a types file that does not load takes every type it declares with it.

A type saved since the analysis, and still json, is shown as it is saved until the next analysis
files what is wrong with it: a member without its ``name``, or whose ``bits`` is no integer, is
listed with the keys that read and the others empty, and a ``header`` that is no text is left off an
external type's panel.

A type ``ddd check`` refuses already is not refused again for it: a change that leaves that refusal
as it was is planned, the value a row holds among them, and so is one that mends it.

A type a second file declares again is the first's, as a repeated entry of a shared file is: the
repetition is listed on its panel and counted on its row at both places it is filed.

.. _gui-guide-shared:

The Shared files tab
~~~~~~~~~~~~~~~~~~~~

The Shared files tab lists what the project declares in its shared files: every constant, from a
constants file or a component's own list, every memory section, declared in a sections file and
nowhere else, and every measurement raster, declared in a rasters file and nowhere else.

A row says which vocabulary an entry belongs to, what it states - a constant its value, a section
the access the running software has to it and the alignment it guarantees, a raster its event and
its cycle, stated together as ``event 1, 10ms`` or as ``event 2`` alone where it states none - and
what names it.

What an entry states is changed there: a constant's value and its description, a section's access,
its alignment and its description, a raster's event, its cycle and its description.

Renaming one rewrites every place naming it in one edit - for a constant every shape spelling it and
its name in every ``condition`` that reads it; for a section its own entry and every definition
placing data in it; for a raster its own entry, every definition measured in it and a component's
own default naming it for everything it produces - since a rename reaching the entry alone would
leave those definitions, or that default, naming a section or a raster nothing declares.

A section's name is judged as the linker string it is rather than as a c identifier, which is why a
leading dot is an ordinary spelling; a name outside the letters, digits, ``.``, ``_`` and ``$`` that
spelling allows is refused, being one whose file would then not load, and so is a name the project
already declares as a section, for a rename and for a new entry alike, because each entry carries
its own access and alignment and merging two would move data into memory with different properties.

A raster's name is judged as the short name of an XCP event it is, rather than as a c identifier
either: a name outside the printable ASCII, with no space, that a short name allows, or one longer
than the eight characters the a2l field holds, is refused, being one whose file would then not load,
and so is a name the project already declares as a raster - ``'10ms' is already a raster this
project declares`` - for a rename and for a new entry alike, because each entry carries its own
event and cycle and merging two would sample one signal on another's channel.

One of the three is declared there too, writing ``constants.ddd.json``, ``sections.ddd.json`` or
``rasters.ddd.json`` beside the project description and adding it to ``includes`` where the project
has no file of that kind - refused instead of written while a file the project includes could not be
read at all, since one of those may be the file the new one would be a second of.

A section is declared with both an access and an alignment, the format defaulting neither: an entry
missing one is an entry whose file would not load.

What each may say is the file format's rule, and a refusal names it - the access is one of two
words, the alignment a power of two written as a whole number.

A raster is declared with an event alone, the format defaulting its cycle and its description both:
a raster whose cycle is left unstated is not cyclic - crank synchronous, on change, on demand - a
real kind of raster and not an omission.

A refusal names what either may say - the event a channel number from 0 to 65535 written without a
decimal point, the cycle a count of 1 to 255 times a decade from 1ns to 1s written as one string.

Making a raster that is already declared acyclic is not something the tab does: a raster states no
cycle by leaving the key out of its entry, and an emptied Cycle field asks for the empty string
instead, which is no period and is refused as one.

An event another raster already states is refused too, naming which one - ``event 1 is already
claimed by raster '10ms'`` - whether it is being declared or changed: an event is a property of the
target's XCP configuration, distinct across the project, so not free for a second raster to claim.

Removing one is refused while anything still names it - a shape spelling it or a ``condition`` that
reads it, for a constant; a definition placing data there, for a section; a definition measured in
it or a component's own default naming it, for a raster, its own refusal counting every shape rather
than naming one: ``2 shapes name 10ms, so it cannot be removed.``

The last one a file declares is removed like any other, leaving a file that declares nothing, which
loads and is reported as ``empty-vocabulary``; the last constant a component declares takes the
component's ``constants`` key with it, since a component that publishes none leaves the key out.

A constant value no shape can use is reported there by ``dimension-value`` rather than refused: the
interface does not invent a rule the format itself does not have.

A finding naming a constant, a section or a raster leads to the tab, a name no file declares landing
on the form that declares it.

An entry repeating a name declared before it, which the analysis leaves out, is that name's: the
repetition, filed at the entry and again at the first, is listed on that name's panel and counted on
its row at both, as the Units tab lists a unit listed twice.

.. _gui-guide-files:

The Files tab
~~~~~~~~~~~~~

The Files tab lists the root project's own ``includes``, one row per entry in the description's own
order - a pattern's own row followed immediately by every file it matched, indented beneath it -
each named as the description spells it, or, for one of a pattern's files, by its path relative to
the project's own directory, or by its base name where it lies outside that directory.

A file that an ``includes`` entry names by a plain path, and that is not there, counts as a file
that did not load, and the description holding the entry, which parsed and matched its shape, as one
that did: a refusal naming the files that did not load names the missing file, never the
description, and the finding stays filed at the entry, in the description.

An entry that is a pattern naming several files does not say which of them could not be read, and
its error stays the description's.

A row's Kind is its file's, and its Findings column counts what is filed on that file, and on an
entry's own row what is filed on the entry itself as well: a pattern's own row adds up every file it
matched, and a row naming nothing has only its entry's.

Its State is blank for a file that loaded and for the row of a pattern that matched a file,
``did not load`` for a file that did not, ``names no file`` for an entry naming nothing at all, a
plain path to no file or a pattern matching none, and ``not read by the last analysis`` for a file
an entry names that the last analysis did not read.

Among the causes of that last: the project description breaking its own schema, so that its includes
are not read, a plugin failing while the project is read, a pattern matching a file created since,
or an entry the description gained since. The row a New file or an Add makes shows as soon as the
change is written, and reads ``not read by the last analysis`` until the project has been analysed
again, save where a sub-project brought the file in already.

The rows of the entries a Remove takes out go as soon as the change is written; a pattern keeping
the file in keeps its own row, and the file's beneath it.

New file, Add a file and Remove are its three actions, the first two above the table and the third
opened by selecting a row.

New file takes a kind - ``component``, ``types``, ``units``, ``constants``, ``sections`` or
``rasters`` - and a name, creating the file beside the project description, written in the newline
and the indentation the description is written in, and adding it to the includes in the same edit: a
vocabulary file declares nothing and a component takes a second name of its own, while a units file
is the exception, listing every unit the project states where no file of its tree is a units file
already, so the one click cannot fail a passing project with ``unknown-unit`` at once, and created
empty where a sub-project's own units file has opted the whole tree in already.

Add a file takes a path, written from the project description's own directory or absolute, appended
to the includes with ``/`` for every separator and relative to that directory, since an entry naming
a file absolutely or with a backslash names it on one machine only, and previews the errors the
analysis counts it bringing rather than refusing for them: it informs rather than refuses.

Remove offers to take every entry of the selected row's own key out of the includes - the files stay
on disk - refused where the analysis counts an error more at some place than the project has there
now, naming the first and how many.

Both count place by place, so an error that takes the place of another of its check at a place
within a file is not counted: Add's preview can leave it out, and a removal can let it through, but
never in a project with no errors.

On a whole file, or on no place at all, the two are told apart by their words as well, and such an
error is counted.

An allowed removal a pattern still keeps in the project all the same says so, naming the pattern.

.. _gui-guide-refusals:

What the Files tab's actions refuse
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Each refusal below is quoted as the page shows it.

New file is refused for:

* a kind it does not create: ``no file of kind 'project' can be created here; the kinds that can are
  component, types, units, constants, sections and rasters``
* a name outside what a file may be called: ``'a.b' cannot name a new file: a name is one or more of
  the letters a to z and A to Z, the digits 0 to 9, '_' and '-', and .ddd.json is added to it``
* a file of that name there already, naming both: ``units.ddd.json is there already, beside
  project.ddd.json``
* a first units file, where a file of the project did not load: ``b.ddd.json did not load, so a
  first units file could not list every unit in use``

and, for a component's name, for:

* a component with no second name: ``a new component needs a name, besides its file's``
* one no c identifier: ``'2Motor' cannot name a component, not being a usable c identifier``
* one c or a generated header reserves: ``'int' cannot name a component, being reserved by c or by a
  header DDD generates``
* one holding a double underscore, which DDD keeps for itself: ``'Pump__x' cannot name a component,
  holding a double underscore, which DDD keeps for the names it generates``
* one whose header would take the place of the C library's: ``'Signal' cannot name a component: its
  header, Signal.h, would take the place of the C library's <signal.h>, wherever a generated header
  comes first on the include path or the file system compares without regard to case``
* one whose header would take the place of the header an external type of the project is included
  from, where the project loaded: ``'driver' cannot name a component: its header, driver.h, would
  take the place of driver.h, the header the external type 'Drv_t' is included from``
* one Windows keeps for a device: ``'Con' cannot name a component: Windows reads the name as the
  device CON, which it would open instead of the header's file``
* one taken already, naming the component that has it: ``this project has a component called 'Pump'
  already``
* one taken already, naming it and the case-folded spelling offered: ``this project has a component
  called 'Pump' already, and 'pump' differs from it only in upper and lower case, so the two would
  ask for the same generated header``

Add a file is refused for:

* a path lying outside what ``ddd gui`` serves, naming the path and the directories served:
  ``../outside.ddd.json lies outside what ddd gui serves, /home/you/project; start it in a directory
  holding this file to add it here``
* one naming no file: ``missing.ddd.json names no file; a file not there yet is created, not added``
* the project's own description: ``p.ddd.json is this project's own description, which it cannot
  include``
* on Windows, a file on another drive than the description, which no entry can name:
  ``D:/x/b.ddd.json is on another drive than p.ddd.json, so no entry can name it``
* a file the project has already, naming the entry: ``./a.ddd.json is part of this project already,
  as the entry 'a.ddd.json'``
* a file the project has already, naming the pattern that brings it in: ``lib/l.ddd.json is part of
  this project already: the pattern 'lib/*.ddd.json' brings it in``
* a python file: ``tool.py is a python file, which a project names among its plugins rather than its
  includes``
* one no kind the loader recognises at all: ``notes.json is no kind of file a project includes: it
  cannot be read as json, or its top level holds none of project, component, types, units, sections,
  constants and rasters``

Remove is refused for:

* a file only a pattern brings in, naming it: ``a.ddd.json has no entry of its own: the pattern
  'lib/*.ddd.json' brings it in, and only the whole pattern can be removed``
* a path no entry or pattern reaches: ``no entry of p.ddd.json's includes names other.ddd.json, and
  none of its patterns matches it``
* where the analysis counts more errors at their places without it, naming the first and how many:
  ``removing constants.ddd.json would leave one error more than the project has now at its place, in
  pump.ddd.json: 'PressureTrend' is dimensioned by 'TREND_SAMPLES', which is not a constant any file
  of this project declares`` for one, and, for several, ``removing sections.ddd.json would leave 3
  errors more than the project has now at their places, the first in pump.ddd.json: 'PumpSpeed' is
  placed in '.fast_ram', which is not a section any file of this project declares``

Adding and removing alike are refused ``stale`` sooner than judged where a file changed since the
project was analysed, naming every one changed:

* ``pump.ddd.json, rasters.ddd.json changed since the project was analysed, so the change cannot be
  judged until the project is analysed again``
* or, where a pattern reaches a file created since, naming every one that appeared: ``new.ddd.json
  appeared since the project was analysed, so the change cannot be judged until the project is
  analysed again``

They are allowed unjudged instead of refused, with the same reason stated rather than a verdict,
where the project's own last analysis did not run to its end at all - ``not every analysis of this
project ran to its end, so what removing lib/b.ddd.json leaves cannot be judged``, adding answered
the same way about what it would bring.

.. _gui-guide-compare:

The Compare tab
~~~~~~~~~~~~~~~

A baseline is refused, and told why, when it lies outside the directory ``ddd gui`` was started in,
which a relative path starts from, or is unreadable, not valid json, a description or a dictionary
this DDD could not read, or json that is neither. Of a baseline that could not be read, the sentence
gives the first error with its place, naming the file where it is another one of the baseline's
project, and how many errors more there are; ``ddd compare`` of the same two lists every one. A
refusal gives, as far as the baseline could be read, the path of each plugin of it that changed
since the server imported it: the server goes on running the old code, so a description refused for
what such a plugin does is refused for it still once the plugin is mended, until ``ddd gui`` is
restarted. A plugin whose import failed is imported again at each ask, and needs no restart; but a
module that it had imported by then is kept as it was, so a mistake in that one takes a restart.

What the comparison finds is graded by the project's build records, each finding at the strictest
severity any of them gives it, as ``-W`` and ``--strict`` grade it for ``ddd compare``.

A finding that names a place in this project leads there, as on the Findings tab: a plugin's
comparison rule files at the declaration it is about.

The comparison's own findings name the whole delivery rather than a place in one file, and the
baseline's own, marked ``in the baseline:``, name a place in the baseline's files rather than in
this project's - for those the panel says so rather than offering to go anywhere.

The renames the comparison finds are drawn here as a table, exactly what ``ddd compare --renames``
would write to a file, and are not written from this tab.

.. _gui-guide-writes:

How a change is written
~~~~~~~~~~~~~~~~~~~~~~~

Every change is written into the files in their own layout and checked the way ``ddd check`` checks
them.

A change is refused as a whole, every file left as it was, where a file it changes was saved from
elsewhere since it was planned - all but a save landing in the instant between the last look at the
file and its rename, which is still written over - or is read-only, on every system alike, and where
a file cannot be written the ones already written are put back, the sentence naming any that cannot
be.

Each file's new bytes are synced to the disk before they are renamed onto it, where the file system
has a sync to offer, so that on a journaling file system a power cut leaves a file as it was or as
the change made it, and not empty.

A refusal is what a change is made all at once against: a server stopped while it writes, by a
closed terminal or a ``kill``, can leave some of the files renamed as the change made them, the
others as they were and, beside them, the ``.ddd-staging`` files it was writing, and the next ``ddd
gui`` has nothing of it to undo.

.. _gui-guide-generated:

A project a build generates
~~~~~~~~~~~~~~~~~~~~~~~~~~~

A project a build generates is changed in its components alone.

Without ``PROJECT``, ``ddd_generate()`` writes the project description into its output directory,
beside the ``ddd-build.json`` naming it, out of what ``ddd_add_component()`` registers on what the
image links, and writes it again at every configure: an entry added or taken out here would be
undone then, and a file created beside it would no longer be included, and be deleted with the build
tree.

So no change is written under its build tree: one of the description, of a file beside it or of any
other file of that tree is refused, in a sentence saying where the project's membership is decided.
An undo may still write there: a change made before the build wrote its record beside the
description is undone as any other, its files put back as they were before it.

A new file refused there is offered a place instead, and nothing is written. The refusal names the
first description the build collects from outside the build tree, under the directory ``ddd gui``
was started in, that has a ``CMakeLists.txt`` beside it - or, where none has, the source tree - and
the ``ddd_add_component`` line that registers the file, to add to the ``CMakeLists.txt`` beside it.

A project given to ``ddd_generate()`` with ``PROJECT`` is edited as any other where its record says
so, ``"origin": "given"``, whether the record lies in the build tree or, where ``OUTPUT_DIRECTORY``
is the description's own directory, beside it. Any other record beside a description makes it a
generated one, one without the key included, as every record is that a module wrote before the key
existed: a project given with such a record beside it stays refused until the build is configured
again, and the module writes the key. The build tree is the nearest directory at or above the build
record that holds a ``CMakeCache.txt``, and the record's own directory alone where no directory
does, where the source tree that cache was configured from lies at or under it, or where the cache
cannot be read or does not say which source tree it was configured from. An in-source build is the
case where the source tree lies at or under it.

The changes refused, and the words the page gives for each:

* New file, Add a file, Remove, adopting a unit vocabulary, a first constants, sections or rasters
  file, and any change of a file lying under the tree are each refused: ``Fw.ddd.json is generated
  by the build of fw at every configure, so which files belong to it is ddd_add_component's to say,
  and nothing under /home/you/project/build is written from here``
* the first file lying under the tree is named instead where the change leaves the description
  alone: ``gen.ddd.json lies under /home/you/project/build, where Fw.ddd.json is generated by the
  build of fw at every configure: which files belong to it is ddd_add_component's to say, and
  nothing there is written from here``
* a new file is offered the place the paragraph above names: ``; create newcomp.ddd.json beside
  /home/you/project/src/pump/pump.ddd.json instead, and add ddd_add_component(<target> JSON
  newcomp.ddd.json) to the CMakeLists.txt there, replacing <target> with your component's target``
* an existing description added with Add a file is offered the same line, in the ``CMakeLists.txt``
  beside it, where it lies outside the build tree: ``; add ddd_add_component(<target> JSON
  spare.ddd.json) to the CMakeLists.txt beside /home/you/project/src/spare/spare.ddd.json instead,
  replacing <target> with your component's target``

The record beside the description is what says so, read for the project it names whatever its format
and its severities, and whether or not ``-b`` names the build directory.

A record there that does not read as one, a write of it cut short among them, says nothing either
way, and the description is refused until the record reads, the refusal naming it - ``Fw.ddd.json
may be generated by a build: the build record beside it,
/home/you/project/build/ddd/fw/ddd-build.json, does not read as one, so nothing under
/home/you/project/build is written from here until it does``.

.. _gui-guide-served:

The directories it serves
~~~~~~~~~~~~~~~~~~~~~~~~~

What the page reads and writes is bounded by the directory ``ddd gui`` was started in, and by the
project's own where a project elsewhere was named on the command line.

A file the project includes from outside those is read by ``ddd check`` like any other and named by
the findings on it, but is not opened, edited or drawn into a preview here: the refusal names the
directories served, and starting ``ddd gui`` in one that holds them all opens them together.

.. _gui-guide-watching:

Watching the files
~~~~~~~~~~~~~~~~~~

A pattern of ``includes`` is watched in each directory it expands in, and a ``**`` expands in every
directory it walks, hidden ones among them: at a project's root, as in ``**/*.ddd.json``, it watches
the checkout's ``.git``, its ``node_modules`` and its build trees, so committing, checking out,
installing a package or building there asks for an analysis - no plan or edit is refused for it -
and every directory under that root is looked at each time ``ddd gui`` looks for changes on disk, as
each file an analysis reads is.

A plugin named by its path that changed since the server imported it is reported with
``plugin-changed`` on its file, an error by default: a module is imported once per process, so the
server goes on running the old code until it is restarted. A module a plugin imports is not watched,
and a plugin named as a module is not compared, so editing either takes a restart unsaid.

The baseline of the Compare tab is looked at each time it is asked for, its files and each directory
a pattern of its ``includes`` expands in, so a component saved where one matches counts at the next
ask, and whatever else is made or removed in such a directory has the baseline read again.

Some changes are noticed only once something else of the project, or of the baseline, changes too:

* a build record written where the last analysis found none, elsewhere than beside the project
  description
* a link on the way to a file that ``includes`` or ``plugins`` names, pointed at another file, and a
  link that a pattern matches, whose file is written afterwards
* a file that a plugin's hook opens, such as a table beside the plugin

.. _gui-guide-waiting:

While an analysis runs, and a plan that waits for one
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A change shows where it was made as soon as its files are written, before the project is analysed
again; its findings follow once it has been, the heading saying ``Updating the findings…`` until
then, and every panel listing findings saying so too, in its own place.

The page goes on answering while an analysis runs, more slowly where the project is large.

A plan that would change a file an earlier change wrote is refused until the project has been
analysed with that change, naming the file - ``an edit that wrote pump.ddd.json has not been
analysed yet, so this change can be planned once it has`` - and so is a plan refused for a place
that moved, below, where it reads a file such a change wrote, whichever file the place is in, rather
than refused ``stale``.

Renaming, describing or taking out a unit, changing or renaming a type, changing, renaming or taking
out a constant, a section or a raster, setting an object's values, reading a variable into a
component and describing a declaration are refused ``stale`` where a file no longer holds, at a
place the plan points at, what the analysis found there - the file saved from elsewhere since, an
entry or a declaration put in above or taken out - until the project is analysed again, naming the
file - ``units.ddd.json changed since the project was analysed, so renaming 'rpm' cannot be planned
until the project is analysed again`` - rather than made where another now stands.

While a file of the project did not load, a plan that renames a type, a constant, a section, a
raster or a unit, takes out a constant, a section, a raster, a unit or a declaration, or settles a
key on every declaration of a variable, is refused, naming each file that did not, two of one name
by as much of their paths as tells them apart - ``b.ddd.json did not load, so renaming 'Speed_t'
could not reach every place that names it`` - rather than made over the files that did, which would
leave the old name in the one that did not, or take out what it still names.

So is a plan that declares an object, or reads a variable, as an output or a local, which a file
that did not load may produce or declare already; and one that writes into the file that did not
load, whatever its scope, is refused naming that file alone - ``b.ddd.json did not load, so what it
declares is unknown and nothing can be declared in it``.

One that declares or reads an input into a file that loaded is not refused for that.

A plan for a name only such a file declares says what its panel says, that no file that loaded
declares it and which did not load, and not that no file declares it.

.. _gui-guide-tables:

Long tables and filters
~~~~~~~~~~~~~~~~~~~~~~~

What a field's change would write is worked out at once the first time the field changes; text typed
after that waits for a pause in the reader's typing; a pick from a list, or Enter, never waits,
first time or later.

The Findings tab asks for its findings a page at a time as the reader scrolls it, rather than every
one at once, and every long table - the component table, the Types, Units, Shared files, Files and
Compare tabs' own, a component's own declarations, a unit's own places and a variable's keys - draws
only the rows in view, in a box of its own.

The component table, a component's own declarations, a unit's own places and the Findings tab each
take a filter, which leaves the rows holding the text typed, whatever its case - a component by its
name or its file, a declaration by its name, a place by its name or its file's, and a finding by its
check, its words or its file's name as the File column draws it - by its own name, and by as much of
its path as tells it apart from another file of that name - and says how many rows it leaves of how
many.

A text that is a whole name the File column draws leaves that file's findings, and of every other
file only those whose check or words hold it, where part of a name is found wherever it stands.

.. _gui-guide-failed:

A failed analysis, an unusable build record, a stopped server
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

An analysis that raises - a plugin failing while the project is read, say - is printed in the
terminal ``ddd gui`` runs in, ``ddd gui: analysing the project failed:`` and its reason, and every
page of the open project gives the same reason until an analysis succeeds: the last analysis that
finished stands meanwhile, or none, and another is tried about every second.

A build record this DDD cannot use - written by a newer DDD, or naming a check this one has not
got - applies its severities to no analysis: the start page lists it with its reason, as the
language server logs one, every page of the open project names it under its masthead, and the
terminal is told of it once, and again whenever its reason changes - ``ddd gui:
/home/you/project/build/ddd/fw/ddd-build.json: written in format 3 by a newer DDD, and this one
understands up to format 2; this record is ignored, so its severities apply to no analysis``.

The page says that ``ddd gui`` has stopped once two tries in a row to reach it have failed outright,
the connection refused or reset, and not after the first by itself. A slow answer is never taken for
a stop: nothing here times out.
