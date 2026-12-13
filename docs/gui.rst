The browser interface
=====================

``ddd gui`` serves a browser interface over one project's description files, on this computer
by default, and opens the browser on it. It reads the project as ``ddd check`` does, draws it as
a graph of its modules, lists its findings, and writes a change made on the page into the
description files when the change's own button is pressed, having said first which files it writes.
It is a preview: its options are not yet part of the stable interface.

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

* ``-b DIR`` names a build directory, and may be given again for another. The build records
  under it say which severities apply and which image each project is built as. Without it,
  ``build``, ``out`` and ``cmake-build-*`` in the directory ``ddd gui`` was started in are
  searched.
* ``--no-browser`` only prints the address.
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

Opening a project answers at once with its name, read from its description as it stands and kept
in the heading until another project is opened, in that page or another: the server has one
project open at a time, and every page names the new one from then on, by its description's file
until the server has said its name. Until the first analysis lands, ``Analysing the project…``
stands where the tab's own content goes, and nothing does once one has failed or ``ddd gui`` has
stopped, which a banner under the masthead says. Anything asked of the project before then is
refused with ``the open project has not been analysed yet``.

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

The ``limits`` key is typed into two fields, :guilabel:`Min` and :guilabel:`Max`, which weigh a
bound by the datatype the declarations state: a float's as the double it is, refused past every
double or where it rounds to zero in one, and any other's refused past 2^53 however it is
spelled, and where it has a fraction the page cannot hold exactly. A bound is sent in the digits
it was typed in, ``1e3`` as ``1e3`` and ``12.50`` as ``12.50``, a float's given a point where it
was typed whole.

The same settlement waits on the :guilabel:`Findings` tab. A ``definition-mismatch`` finding
carries a button for each key in disagreement that one change settles on every declaration,
bringing them all, not only the one the finding names, to the producer's value: ``Use the unit
declared in controller (the code of the readers is not touched)``. The direction is never the
reader's to choose, and nothing is offered where the variable has no single producer: its panel,
one click from the finding, settles it to any value instead. Nor is a button offered where a
file it writes would no longer load: the writer's ``float32`` under a reader's enumeration, a
unit beside a string, a ``float64`` under a factor of two where the declaration states no
limits, or a dimension taken out of a declaration naming a string type.

.. figure:: ../gui/screenshots/references/components--findingpanelview--mismatch-with-two-fixes.png
   :alt: The panel of a definition-mismatch finding on user_interface.ddd.json, with a button
         opening ValueE, two buttons settling its datatype and its unit as declared in
         controller, and the lines changed in two files.

   A ``definition-mismatch`` finding on ``ValueE`` offers to settle its datatype or its unit as
   the producer declares it. The unit is chosen, and the change writes the two files that
   disagree with the producer.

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

Edit a curve
~~~~~~~~~~~~

The :guilabel:`Table` tab lists the components, each with its errors and its warnings, and a row
opens the component's page. Its table lists the component's declarations, by :guilabel:`Scope`,
:guilabel:`Name`, :guilabel:`Kind`, :guilabel:`Type`, :guilabel:`Shape`, :guilabel:`Unit` and
:guilabel:`Findings`. A unit opens the variable's panel with its unit selected; a shape the page
can draw as a grid opens the declaration's values, on a page of its own with a way back,
:guilabel:`Back to Controller`.

.. figure:: ../gui/screenshots/references/components--componenttableview--every-column.png
   :alt: A component's table of eight declarations, with the columns Scope, Name, Kind, Type,
         Shape, Unit and Findings, some shapes and units drawn as links, and the findings of one
         row as chips.

   A component's eight declarations. Each shape in a link's colour opens the declaration's
   values, and every unit, a grey ``none`` as well, opens the variable's panel on its unit;
   ``PairCurve`` ends with its two findings.

The values page shows a grid, in :guilabel:`Physical` or in :guilabel:`Raw`, labelled by its
axes' breakpoints, or by plain indices where it has none. The grid has a column for each its shape
has, and a row for each: a breakpoint only labels its column, so the columns past an axis's last
breakpoint are drawn unlabelled and a breakpoint past the shape labels none. A cell the file does
not state - past the end of a short ``init``, or any cell of a declaration stating none - is drawn
hollow, empty under a dashed border, its name saying it is not stated. Under the grid the values
are drawn as a picture, which changes nothing. It draws what the file states, as the cells do: a
scalar's one value draws none, and nor does a grid whose file states nothing, every cell of it
hollow.

Cells typed into are held together, each showing what was typed into it, and previewed as one
change - in a sentence naming how many elements it sets, the first five of them and what each is
set to, then how many more, and the producing file it lands in - that one Apply writes, like
every other change here, and one undo puts back. The sentence and Apply stay at the foot of the
window while they are offered. A table copied from a spreadsheet and pasted into the grid
replaces every value at once, as the line under the grid says. One value pasted into a cell - a
single cell of text, a trailing line break aside - is no table: it sets that cell as if typed
into it, held with the cells typed before it; anything more, pasted into a cell or anywhere else
in the grid, is a table.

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

Every change applied here can be undone while ``ddd gui`` runs, the newest first: a button
beside the project's name says what it would put back, :guilabel:`Undo the vocabulary adopted`
for one. Pressed, it opens a strip saying which files it puts back and which it removes, the
lines on request, and its own button writes them. A file saved elsewhere since cannot be put
back: the strip names it, nothing is written, and that change leaves the list, the one before it
offered in its place. The list keeps the last fifty changes, lives in the running server and
ends with it. Changes made in an editor are the editor's to undo.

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
from again, where ``ddd compare``, which imports every plugin afresh, never files it.

A finding in the project leads there; one of the baseline's own, or one about the whole
delivery, says so instead. :guilabel:`Renamed objects` lists the objects the comparison found
renamed, by id, old name and new: the pairs ``ddd compare --renames`` writes to a file, for
migrating datasets and recordings. A project or component given as the baseline runs the
plugins it names; a dumped dictionary runs none.

.. figure:: ../gui/screenshots/references/components--compareview--cannot-replace-the-baseline.png
   :alt: The Compare tab: a baseline path, the verdict that this project cannot replace it,
         four findings with one of the baseline's own open in a panel, and the renamed objects.

   The project cannot replace its baseline: four findings, one of them the baseline's own, and
   one object renamed.

The tabs
--------

:guilabel:`Graph`
   The project opens on a graph of its modules - its components, and each description of it but
   its own whose text does not parse, which no reading tells from one, named by its file and
   drawn as not loaded - an arrow per pair coloured by the worst disagreement between them, as
   above. A module opens its component's page, and hovering one keeps it and its neighbours
   bright. :guilabel:`Search modules` dims every module whose name does not hold the text,
   counting the others, and Enter centres the first. Modules dragged keep their place in this
   browser; :guilabel:`Tidy` forgets the places and lays the graph out again, :guilabel:`Fit`
   brings every module into view, and the plus and minus buttons at the graph's lower left zoom
   it in and out. A project too large for the full layout is laid out in ranks only, and says
   so. A line above the graph says when the project has no dictionary: its modules are then
   drawn without arrows, and none at all where its own description did not load.

:guilabel:`Table`
   The components, each with its errors, its warnings and its file, and a filter. A component's
   page adds a declaration with :guilabel:`Add a declaration` - a variable the project declares
   already, or a new object of one of six kinds, ``measurement``, ``parameter``,
   ``value_block``, ``curve``, ``map`` or ``axis`` - whose :guilabel:`Name` list offers at most
   fifty of the project's variables at a time, and says how many more match. On a component's
   page, the panel a row opens also takes the declaration's own description, typed into
   :guilabel:`Description in Controller` and applied, and :guilabel:`Remove from Controller` takes
   the declaration out of that component.

:guilabel:`Units`
   The units, and the vocabulary, above.

:guilabel:`Types`
   The types the project declares, with what each fixes and what names it; what a scalar type
   fixes is changed there, and renaming a type rewrites every declaration and member naming it
   in one edit, but an external type is refused, its name being the one the header defining it
   spells. A structure's members are shown, and not changed.

   .. figure:: ../gui/screenshots/references/components--typepanelview--a-structure.png
      :alt: The panel of the structure Sensor_t: its description, a rename field, where it is
            used, its four members, and a duplicate-type error.

      A structure's panel: its description and its name can be changed, its members only read.

:guilabel:`Shared files`
   The constants, the memory sections and the measurement rasters, each with what it states and
   what names it. What an entry states is changed in its panel. Renaming one rewrites every
   place naming it in one edit - for a constant every shape spelling it and its word in every
   ``condition`` spelling it; for a section its own entry and every definition placing data in
   it; for a raster its own entry, every definition measured in it and a component's own default
   naming it for everything it produces - since a rename reaching the entry alone would leave
   those definitions, or that default, naming a section or a raster nothing declares. Removing
   one is refused while anything still names it - a shape or a ``condition`` spelling it, for a
   constant; a definition placing data there, for a section; a definition measured in it or a
   component's own default naming it, for a raster. :guilabel:`Declare an entry` declares a new
   one, writing the file of its kind beside the project description where the project has
   none.

   .. figure:: ../gui/screenshots/references/components--sharedtableview--all-three-vocabularies.png
      :alt: The Shared files tab: two constants, three rasters and two sections, each with its
            vocabulary, what it states and how many places use it, under the Declare an entry
            button.

      Two constants, three rasters and two sections, and what each states.

:guilabel:`Files`
   The project description's own ``includes``, an entry per row, a pattern followed by the files
   it matched. :guilabel:`New file` creates a description of the kind chosen beside the project
   description and includes it. :guilabel:`Add a file` includes a file that is there already, by
   its path from the project description's directory, and lists the errors it would bring
   rather than refusing for them. Selecting a row offers :guilabel:`Remove from the includes`,
   which leaves the file on disk, and is refused where it would bring an error the project has
   not got now.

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

Nothing is written before a change's own button is pressed, and every change says first which
files it writes. A change writes every file it changes, or none of them: a file saved from
elsewhere since the change was planned refuses it whole - ``A file changed on disk, so nothing
was written.``, the page then showing the files as they are - and so does a file that is
read-only, named in the refusal. A change keeps each file's own layout. A file it creates is
written beside the project description, with that description's indentation and line endings,
and included in it by the same change. Only the open project's description files are written,
and new ones beside its description, under the directory ``ddd gui`` was started in, or under the
project's own where it lies elsewhere. The heading says what the last change wrote, and where
findings are listed, ``Updating the findings…`` stands until the project has been analysed
again.

Two changes are never made here. One that would change which plugins the descriptions name is
refused: that change is made in a text editor. And nothing is written under the build tree of a
project a build generates: ``ddd_generate()`` without ``PROJECT`` writes the description there,
and writes it again at every configure, so the description, a file beside it and every other
file of that tree are refused, in a sentence saying where the project's membership is decided. A
new file refused there is offered a place instead, and nothing is written. The refusal names the
first description the build collects from outside the build tree, under the directory ``ddd gui``
was started in, that has a ``CMakeLists.txt`` beside it - or, where none has, the source tree -
and the ``ddd_add_component`` line that registers the file, to add to the ``CMakeLists.txt``
beside it.

A project given to ``ddd_generate()`` with ``PROJECT`` is edited as any other where its record
says so, ``"origin": "given"``. Any other record beside a description makes it a generated one,
one without the key included, as every record is that a module wrote before the key existed: a
project given with such a record beside it stays refused until the build is configured again,
and the module writes the key. The build tree is the nearest directory at or above the build
record that holds a ``CMakeCache.txt``, and the record's own directory alone where no directory
does, where the source tree that cache was configured from lies at or under it, or where the
cache cannot be read or does not say which source tree it was configured from.

Working beside an editor and a build
------------------------------------

``ddd gui`` looks at the files the project reads about every second, and analyses the project
again when one has changed, whoever changed it: a save from an editor shows on the page without
a reload. Where the save takes away what an open panel shows, the panel closes and the page says
so: ``This finding is no longer reported.`` for a finding, the name and ``is no longer declared
in the open project.`` for a variable, a type or a shared file's entry, and the name and ``is no
longer stated or listed in the open project.`` for a unit.

Every page of the open project, a component's among them, says under its masthead why
the last analysis failed, and, while ``ddd gui`` runs, that it tries again about every second
until one succeeds; the files that did not load, each named as a refusal names it and leading to
the Findings tab filtered by the name its File column draws it by, where the finding saying why
is listed - past four, three of them and a count of the rest, which leads to the Files tab; and
each build record this DDD cannot use, by its path from the project's directory, with its
reason. While a file did not load, the Graph's line on a project with no dictionary names it as
the cause.

The language server and ``ddd gui`` run the same analysis, so an editor and a browser open on
one project agree on what is wrong. Both read a build's records, so that the severities the build
sets apply on the page as they do in the editor and in the build (:doc:`build_integration`).

A plugin named by its path that changed since the server imported it is reported with
``plugin-changed`` on its file, an error by default: a module is imported once per process, so
the server goes on running the old code until it is restarted. A module a plugin imports is not
watched, and a plugin named as a module is not compared, so editing either takes a restart
unsaid. A change is answered once its files are written, before the project is analysed again,
and its findings follow that analysis.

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
  project.
* Take a large table whole. A table past about 10,000 counts is not one ``ddd gui`` takes: one
  whose counts outgrow the address a request carries is refused as it is pasted, in a sentence
  naming the object and saying to set its values cell by cell, or in its file in an editor. Any
  other plan whose request would outgrow that address is refused the same way, naming its
  route.
* Open two projects at once.
* Undo a change once ``ddd gui`` has stopped, or one made in an editor.
