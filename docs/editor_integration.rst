Editor integration
==================

A json schema validates one file, statically, and that is where its usefulness ends: whether
an ``axis`` names an axis some component declares, whether exactly one component produces a
variable, whether two components agree on a unit - none of that is visible from a single
file. Those questions need the whole project resolved, which is what ``ddd lsp`` brings into
the editor: a language server that runs the same loader, the same analysis and the same
severity policy as ``ddd check``, so the editor never disagrees with the build about what is
wrong.

.. The '-b' invocation line is elided: argparse spells it differently on python 3.12 and 3.13.

.. code-block:: text

   $ ddd lsp --help
   usage: ddd lsp [-h] [-b DIR] [--no-plugins]

   Speaks the Language Server Protocol on stdin and stdout. It reports the
   consistency checks while a description file is being written, which a json
   schema cannot do: whether an axis names a declared axis, whether exactly one
   component produces a name, whether two components agree on a unit. Which
   project a file belongs to is read from the 'ddd-build.json' that ddd_generate
   writes, so the editor and the build apply the same severities.

   options:
     -h, --help            show this help message and exit
     ...
                           directory holding a build of this project; repeatable.
                           A relative one is read against each workspace folder,
                           and without one the usual build directory names are
                           searched in each, the directory the server is started
                           in standing for the folders while the editor names
                           none
     --no-plugins          import none of the plugins the project names,
                           reporting each as plugin-skipped, a warning: its
                           checks do not run and its blocks are not validated; at
                           every read the server makes

The command is not meant to be run by hand: it speaks the Language Server Protocol on stdin and
stdout and expects an editor on the other end. A plugin's ``print`` is bound to standard error, so
it never lands on the wire, but a child process of its own or a write to descriptor 1 is not, and
corrupts the stream between two messages (:doc:`plugins`). Editors that launch language servers
themselves - Neovim, Helix, Emacs - need only the command, and to be told which files to hand it:
:ref:`their section <editor-other-editors>` gives each one's configuration. VS Code needs the
extension described in :ref:`its own section <editor-vscode>`.

A request the server fails on, through a defect of its own rather than anything in the files,
is answered with the protocol's internal error, and the session goes on with every finding on
screen. A client shows such a request as a failed request - VS Code with a notification - and
the trace is in the server's log, its standard error, which VS Code shows in the **DDD**
output channel.

What the server offers
----------------------

.. _editor-diagnostics:

**Diagnostics.** The findings of the :doc:`consistency checks <consistency_checks>`, reported
on open, on save, and when a description file or a build record changes on disk - a build
writes them and a branch switch rewrites them all, and neither is something a document event
would report. Each is drawn over the key it is about rather than over the whole file. The
findings are the disk's, and an open document's are drawn in its text as the editor holds it:
over the key a finding is about where the unsaved buffer holds it, over the nearest key around
it that the buffer holds where it does not, and at the top of a buffer that is not json. A
finding names its key by its place in the file, so a declaration typed above the one it is
about, in the same list, takes the finding's place until the file is saved. A document closed
without saving, its findings drawn in a buffer whose lines are not its file's, is checked
again, and they are drawn where the file holds their keys. Opens, saves and
watched changes that arrive together are checked together, each project once for all of them:
the server makes that check once it has handled every message already waiting
behind the first of them, and before it answers a request that came after them, never waiting
for a message not yet sent. A save and the change the editor's watcher reports for it,
arriving together, are one analysis of the project however many of its documents are open. A
check is of everything on screen, whichever document asked for it: of the project of every build,
of every open document, and of each project that answered for a document closed since - or of
that document, where it was checked on its own - while a finding of it is on screen or it reads a
document still open. What the check says replaces what was on screen: a component taken out of
its project's ``includes`` keeps no finding of that project, a file mended or deleted behind the
editor keeps none of what was wrong with it, and a project whose documents are closed keeps its
findings for as long as ``ddd check`` reports them. So does a project that an open document is in
no longer, because a pull took the document out of it or left the project's own file with a
conflict, which is reported there, unless a build or a project further up answers for the
document now. A project gone from the disk shows nothing, and is checked again once it is back,
as when a branch is switched and switched back. The server publishes for **every** file of the
project rather than only the one on screen, because half of a disagreement is always in the other
component, and each finding is also published at the locations of its notes - of two components
declaring the same output, neither is the innocent one, so both carry a mark. A component linked
into two images is checked under both, and one mistake in it is drawn once: two images reporting
the same finding in the same words are not two mistakes. Where their severities differ they are
saying two different things, and both are published.

The server asks the editor to watch every description file and every build record of the workspace,
once the editor has said it is initialized, where its client takes such a registration while the
session runs, as VS Code's does; a client that does not is asked for nothing, and a file changed
behind it is read again at the next open or save. A file it reports changed asks for a check as a
save does: a pull that mends a project nobody has open clears its findings, whichever of its files
it mends and whatever document is open. A project nobody has open, with nothing on screen, is
checked as well where its last check read a file that changed, and while no document is open so is
every description that changed. A build record changing is a change of which projects there are
and of their severities, and the check is made under the records as they now read: where one is
gone, or names another project, each file its build had a finding on is checked as a file no build
claims.

Everything the server publishes, answers and edits is spelled the way the client spelled the
document it opened, and resolved for every file it never opened. An editor matches a
publication to what is on screen by comparing the uri *string*, and a workspace opened
through a junction, a substituted or mapped drive, a symlinked directory or with a different
case spells every path in it differently from the way the loader resolves it. A file's findings
are on screen under one spelling at a time: published under its resolved path before it was
opened, they are withdrawn there once they go out under the spelling it was opened with.

**Hover.** On any key of a declaration the answer is for the object it declares, and on an ``axis``,
``x_axis``, ``y_axis`` or ``input`` for the object that key names. A dimension that names a
:doc:`declared constant <file_formats/constants>` is the exception: there the answer is the
constant's value and its description, because the number is declared somewhere else, next to the one
statement of what is being counted. What the server says of an object is a summary, resolved against
the whole project rather than read off the file: the shape a curve took from its axis, the limits
derived from a datatype and a conversion nobody wrote down, who writes it and who reads it in every
project holding the file, what an enum's numbers are called, what a table's points stand for, the
physical reading of a scalar ``init`` beside the raw value the file states, and the initial values
as a sparkline. Those are the
*initial* values - DDD describes an interface, and what an engineer calibrates lives in the
calibration tool. A map is drawn a row at a time against one shared scale, and an object whose
values are all the same is stated rather than drawn - a row of identical bars looks like a reading
of the data rather than the absence of one. A component linked into two images is in two projects,
and a variable it writes is read by the readers of both: the hover names each component once, and
both components where two write one variable. Where it says that no component produces the variable,
or that none reads it, it names under that line every file of those projects that did not load,
since what such a file declares is in no project's answer. Where a plugin stops the analysis of a
project holding the file, the hover names that project under the line - by its image, or by its
description where no build record names one - since who writes the variable there, and who reads it,
is in no answer. A name that names a declared type and no data object - a type's own entry, or a
``typename`` on a structure member inside a :doc:`types file <file_formats/types>` - hovers as the
type: a structure and its members, a scalar type's storage and conversion, an external type and the
header that defines it.

The server answers a hover in markdown, and the editor draws it. Over ``CurveA``, the curve of the
Controller component of ``examples/demo``, the server answers with this, which has what the
paragraph names: the shape the curve took from its axis, the limits its datatype and conversion
derive, and the initial values as a sparkline:

.. code-block:: text

   **CurveA** — curve, `uint16`

   Calibratable curve over AxisA

   Local to **Controller**.

   | | |
   |---|---|
   | unit | `ms` |
   | limits | 0 .. 655.35 — the full range of the datatype |
   | conversion | `linear(factor=0.01, offset=0)` |
   | shape | `[6]` |
   | axis | `AxisA` — 0 .. 8000 Hz |
   | volatile | no |

   ```text
   █▄▃▂▁▁
   6.5 .. 12 ms
   ```

**Go to definition and find references.** From anywhere in a declaration - or from an
``axis``, ``x_axis``, ``y_axis`` or ``input`` reference - go to definition lands on the
declaration that *writes* the object, in whichever component that is, and find references
lists every declaration of it. The same works from a type name to the structure it names and
back, from a dimension spelled as a constant name to the entry that declares it - in a
constants file, or inside the component that publishes it - and back to every shape that
spells it, and from an ``includes`` entry to the files it matches, wildcards included.

**Rename.** ``F2`` on a variable renames it in every declaration and in every reference that names
it, across as many files as that takes once the server knows the project holding them - a ``local``
variable needs none. A declared type is renamed the same way, from the ``name`` of its entry or from
any ``typename`` spelling it, in the file declaring it and in every definition and structure member
naming it; a declared constant from its entry or from any dimension or axis ``size`` spelling it, in
its entry, in every one of those and in every ``condition`` that reads it, where its name alone is
rewritten: ``#if`` reads a name nothing defines as 0, so a condition left with the old name would
compile its object out with every check clean. The same letters in a character constant, in a string
literal or in a header's name are not the constant: with ``N`` renamed to ``COUNT``,
``KIND == 'N' && N > 2`` becomes ``KIND == 'N' && COUNT > 2``.
For a variable, a type and a constant alike, a name c reserves, one
that is not a usable identifier, or one a project it reaches already uses - for another object, an
enum, an enumerator, a type or a declared constant - is refused with the reason before anything is
written, since a rename writes into several files at once, and an unusable name is otherwise noticed
a build later. A name already in use is refused because a rename that silently merges two objects
compiles, links, and shares storage nobody intended to share; a type may not take the spelling of a
base datatype either, which the loader would refuse. An external type is not renamed at all, from
its entry or from any ``typename``: its name is the one the header defining it spells, which no edit
of a description reaches, so a rename would leave that header defining the old name and stop the
build at its first compile. It is refused, naming the header, wherever a project the rename reaches
declares the type so. A constant is refused the name of a structure's member too, which the header's
definition of the constant would replace where the structure declares it; a variable, a type or an
enum may take one. A scalar type's name is refused to a variable, a constant or a type by DDD's own
rule, which keeps a project's types in one namespace with its variables and its constants - no
generated file holds it, so c's namespace is not the reason given. A memory section is renamed from
its entry in a :doc:`sections file <file_formats/sections>`, or from the ``section`` key of any
definition placing its data there, and both ends are rewritten together: a rename reaching the entry
alone would leave every one of those definitions naming a section nothing declares. A measurement
raster is renamed the same way, from its entry in a :doc:`rasters file <file_formats/rasters>`, from
the ``raster`` key of any definition measured in it, or from a component's own ``raster`` default
naming it for everything it produces, and every one of those is rewritten together too: a rename
reaching the entry alone would leave the definitions, or the default, naming a raster nothing
declares. One no file declares - what ``unknown-section`` reports - is renamed at its uses alone, so
that the definitions naming it go on agreeing with each other; what ``unknown-raster`` reports is
renamed the same way, at every definition and every component default naming it, so that those go on
agreeing with each other too. None of the refusals above is about either: a section's name is a
linker string spliced into an attribute rather than a c identifier emitted as one - letters, digits,
``.``, ``_`` and ``$``, and no length limit - so a leading dot is an ordinary spelling, and a
section may be spelled exactly as a variable is, sharing no namespace with it; a raster's name is
the short name of its XCP event rather than a c identifier either - printable ASCII with no space,
eight characters at most - and it may be spelled exactly as a variable is too, sharing no namespace
with it. What is refused is a name those characters do not spell, and one a project it reaches
already declares as a section: the format permits two, reporting them as ``duplicate-section``, but
each carries its own ``access`` and ``alignment``, and a rename that merged them would move data
into memory with different properties. A raster answers the same way: a name outside its own
alphabet, or one a project it reaches already declares as a raster, is refused - the format permits
two there as well, reporting them as ``duplicate-raster``, but each carries its own ``event`` and
``cycle``, and a rename that merged them would sample one signal on another's channel. A unit is
renamed from any place it is stated, or from its entry in a units file; renaming onto a unit that
already exists merges the two instead of refusing the collision, as a variable's rename would. It is
refused, naming the file, while a file of a project it reaches does not load at all, and for no
lesser error of a file - a unit listed twice, reported as ``duplicate-unit``, does not stop it,
because renaming may be how such a mistake is fixed. A file that no longer holds the unit where the
project was read - an open document with unsaved changes that moved or respelled it, or a closed
file changed on disk since - refuses it as well, naming the file. Only the characters between the
quotes are replaced - in a ``condition``, the constant's own name, never a longer identifier holding
it - and the new name is written there as json spells it, escaping the quote or the backslash a
raster's name may hold, so formatting survives and free text is left alone. A ``description`` that
mentions the old name still mentions it, because rewriting prose by substring is how a rename tool
starts corrupting files.

A variable's, a type's, a constant's, a section's or a raster's rename is also refused - naming
the file, and before anything is written - and a quick fix below is not offered, while the
project on disk is not the project the edit would be computed from: while an open document has
unsaved changes that moved a declaration the edit would touch, or a closed file changed on disk
since the project was read has moved one, and while a file of the project did not load, or
loaded with an error that stops the project being analysed. A project is indexed from what
loaded, so a file a ``schema`` error dropped mid edit declares nothing as far as the index knows:
the rename would rewrite every other file and leave that one holding the old name, and a fix would
offer to remove a key "no other declaration has" while the unloaded producer states exactly that
key.
In the first state a quick fix is not offered rather than offered for the declarations a buffer, or
a closed file changed on disk, left in place, and nothing is said: a buffer is the reader's own, and
saving it brings the fix back, as the server's reading the file again does for the other. A rename
refused for a closed file changed on disk says so, and goes through once the server has read the
project again: at the next open or save of a document, or when the editor reports the change. In the
second state a request for the quick fixes, which the editor makes at every move of the caret, is
answered with none rather than with an error, which it would show as a failed request each time: an
empty lightbulb in such a project has its reason in the finding of the file that did not load, or
loaded with an error, and in the server's log, which says it once for as long as it stands.
A rename is refused as well, naming the document, while an open document of a project it
reaches holds what its file on disk does not, since the rename is planned from the files and a
mention typed and not saved is one it cannot see; and it is refused when it would rewrite
nothing, which an editor applies without a word. Fix or save the file and ask again.
A rename of anything but a local variable is refused as well, saying that no project is known,
while none is: a component that no build record claims, that no description above it includes
and that declares no project itself is read on its own, and renaming what it shares would
rewrite that one file and leave every other file spelling the name holding it. Put a project
file above it that includes it, or configure the build. And a rename of anything but a local
variable is refused, naming the description and why, where a description it needs could not be
read - one a plugin stops, whether a build record names it or the search above a file found it:
the files it holds would be rewritten for no image, and the others left reading a name nothing
declares, where a local variable's rewrites the one file that spells it, whichever image holds
that file.

A rename reaches every project that holds a file it rewrites: the projects of the file it
starts from, then every project holding a file their edits rewrite, until none is new. A
component linked into two images is in two projects where both are found for it, as
*Which project a file belongs to* below says - by their build records, or, where no record
claims it, by the search above it - and a variable it writes is then renamed in the readers of
both images, whichever of the two the file the rename starts from is in; so is a type, a
constant, a section, a raster or a unit that a file of both spells. Every project the rename
reaches is asked each refusal above before anything is written. Where a project the file it
starts from does not belong to already uses the name, declares the type an external one, or
holds a file that did not load, or loaded with an error that stops the project being analysed, the
refusal names that project's image, or its description where no build record names it - asked from
one image, a name "already declared by this project" in the other sends the reader looking in the
wrong one; unsaved changes are refused naming the file that holds them, wherever it is. A unit's
rename is refused as well, naming both, where two projects it reaches would rewrite a units file
they share two ways: the one listing the unit renamed onto merges the old spelling into it, and the
other respells it.

An edit reaching two files or more, a rename's or a quick fix's, is sent marked
``needsConfirmation`` to a client that announced both ``documentChanges`` and
``changeAnnotationSupport``, so that the client shows it before applying and saving it. The reader
can then leave a file out of the edit, which applies it in part, by the reader's choice; a client
that announced only one of the two is sent the edit unmarked, and applies it at once. VS Code is a
client that announced both, and shows the edit in a preview first, so that nothing changes without
being seen.

**Quick fixes.** They change descriptions: the code of the components that read the variable is not
touched, and the title of each fix reconciling a ``definition-mismatch`` says so, as the one a
finding of ``ddd gui`` carries does. On a key the declarations of one object have to agree on - a
``unit``, a ``conversion``, a ``datatype`` - a ``definition-mismatch`` offers every way of
reconciling it, since two declarations disagree just as much when one says nothing, and which way to
settle it is yours: take the producing component's value, spread this one to the others, or, when
nobody else states the key, remove it. ``limits`` are the exception to the last: a declaration that
leaves them out defers to the one that states them, which the checker counts as agreement, so only
two stated ranges that differ are offered a fix. A declaration naming a declared type is an
exception of its own: the type fixes its ``datatype``, ``unit``, ``conversion`` and ``limits``,
which may not be stated beside the ``typename``, so none of them is offered to it, and spreading one
of them to the other declarations leaves it out. It states them all the same, as the checker reads
it: the producing component's value is the one its type states, where it names one, and no key is
offered for removal while a type one of the declarations names states it, since that declaration
would go on stating it and the removal would settle nothing. Neither taking a value nor spreading
one writes to a declaration that already means it, however differently spelled: a conversion written
over four lines and the same conversion written on one are one value, as the checks count them. The
value is copied as source text rather than re-serialised, so the project's formatting survives the
fix. A declaration that never mentioned the key gets it inserted on a line of its own where the
declaration is written one member per line, and on the line already there where it is written on
one. The fixes are listed by which component owns the variable: a component that reads it is offered
the producer's value first, and the producer its own, sent out. The first is marked as the preferred
fix, the one the editor's automatic fix applies, only where it goes the owner's way: where that way
is not offered, none is marked, rather than the other way round, and none is where two components
write the variable, or none does, which leaves it no owner.

.. _editor-a-file-that-does-not-load:

A fix is offered only where every file it writes still loads, as far as the declaration and the type
it names can say. Some rules hold between keys, and the models say them: an enumeration, or a table
that does not interpolate, needs an integer datatype, and a string a byte datatype, one dimension,
no unit and no limits. Three more are the analysis's, and need no more of the project to be asked:
the limits a datatype and a conversion derive have to stay finite where the declaration states none,
which a ``float64`` under a factor of two does not; a shape stays within the caps on its dimensions
and on the elements its numbers come to, a constant it names counted as one; and a declaration
naming a string type states exactly one dimension and no display format, which only the type says. A
fix that would write a ``float32`` under an enumeration, a unit beside a string, or a ``float64``
under a factor of two into a declaration stating no limits, or take the one dimension out of a
declaration naming a string type, would leave a file the project refuses - a ``schema`` error, which
no severity turns down, after which the project is no longer analysed and every further fix is
refused - so it is not offered. A fix that reaches several declarations is offered for those that
load, unless one of those it would leave out is the declaration that the others are held to, the
producing component's, or the first one read where none produces the variable, or, for the limits,
the first that states them where the producing component does not: the finding would stay, and each
declaration the fix wrote would have one of its own. What needs more of the project than the
declaration and its type is not asked: whether a type or an axis it names is declared, the number a
constant a shape names comes to, the leaves of an array of structures, the elements of a map over
its axes, a plugin's ``extensions``. A fix may reach one of those, and the next analysis reports
it - as it reports a range wider than the datatype, which only loads.

A component linked into two images is in two projects, and a fix the two offer alike is offered
once. A fix sending this declaration's value out, or taking a key out of the others, reaches the
declarations of both images, and of every image holding a file it writes, until none is new, as a
rename does. Where two images offer one fix under one title with different edits - two values one
type states in two images, say - neither is offered; and every fix is withheld where one reaches
an image holding a file that did not load, or loaded with an error that stops the project being
analysed, or a description, beyond the document's own images, that cannot be read.

A ``missing-id`` offers one fix of its own: give this object an identity. It writes the same
key ``ddd id --assign`` would write, in the same place - right after the declaration's ``name``
- and which declarations want one is decided by the same code: the command stamps a whole file,
the fix stamps the declaration you are looking at. It is offered only
where the finding is: a project that has silenced ``missing-id`` has said it is not adopting
ids yet, and the editor does not argue with that.

An ``unknown-unit`` finding, which only a project with a units file reports, offers two fixes
of its own: "Add 'RPM' to the vocabulary", and, for each spelling close enough to suggest,
"Rename 'RPM' to 'rpm' everywhere" - the same rename ``F2`` makes, merging into a unit that
exists. Both are the plans ``ddd gui`` previews and applies, made as text edits: for one project
the editor and the page do the same, but the page plans over the one project it is open on and
the editor's rename over every image it reaches, so across images the editor's reaches files the
page's does not; a plan that is refused is not offered. The rename is the one ``F2`` makes from
the unit, over every image it reaches, and is not offered where that rename is refused; the unit
is added only where every image planning it adds it to the same file, since an image holding both
files would list it twice.

.. _editor-project-of-a-file:

Which project a file belongs to
-------------------------------

A description file cannot say which project it belongs to - in the collected CMake mode the
project description exists only in the build tree - so the server reads the
``ddd-build.json`` record that ``ddd_generate()`` writes at configure time (see
:doc:`build_integration`), and applies the severities the build applies. The search runs in
three stages:

* **Build records.** The directories named with ``-b`` are searched recursively for
  ``ddd-build.json``; unconfigured, the conventional directories ``build``, ``out`` and
  ``cmake-build-*`` under each workspace folder are. A relative ``-b`` path is read against each
  workspace folder, which is what makes a bare ``build`` mean the one beside the sources of each, a
  folder added later included, and against the directory the server was started in only while the
  editor names no folder. A file claimed by several builds is checked under each of them and the
  findings are published together - a component linked into two images is in two projects, and the
  answer to which one the reader cares about is both. Each record is counted under the path it
  resolves to, and once however many folders reach it, so a link inside a build tree does not turn
  one record into a record per way of spelling it. The records a search discovers are announced as
  log messages (:ref:`where each editor shows them <editor-server-log>`), and a record written by a
  newer DDD, that names a check this version of DDD has not got, or that names its project by a
  relative path, which a build never writes, is skipped and the reason announced with it - skipped
  in silence, a record nothing can use looks exactly like a workspace nobody ever configured a build
  in. A file that is not a build record at all is skipped without a word: a build wrote it, and
  nobody fixes it in an editor. A record whose severities name a *plugin's* check that no plugin of
  the project registers, or change the severity of one its plugin registers as fixed, is reported as
  a ``plugin-invalid`` finding on the project file, which is what ``ddd check`` refuses the same
  ``-W`` for.
* **A containing project.** A file no build record claims is looked for in a containing
  project instead: the server walks from the file's directory up to the workspace folder
  holding it and checks the file under the project descriptions of the outermost directory
  that include it.
  A description nearer the file that includes it as well is a sub-project of the outer one
  and is dropped: it does not know what the rest of the outer project produces, so the
  file shows what ``ddd check`` of the outer project shows. So is a description no build
  names, or a file read on its own, that another project in the same check reads, wherever
  the two lie: a types file in a folder beside its project is that project's once the
  project has been opened.
  A file that is itself a project description is searched for above like any file, and is
  checked as the project it is where no description above includes it: it lists its
  components, so every check has what it needs, and the checks that need the whole project
  are exactly the ones somebody opening a project file is asking about.
  This stage applies the **default** severities of the :doc:`checks <consistency_checks>` -
  no ``-W``, no ``--strict`` - because those are properties of a build and no build record
  named this file.
  A description the server cannot read, because a plugin of its own raises, is named as a
  ``plugin-invalid`` finding on that description, and the opened file falls through to the
  standalone checks below - so the thinner answer is never given silently.
* **Standalone.** A file belonging to no build, to no such project, and declaring no project
  of its own is still checked, on
  its own, but only for what one file can decide. The nine checks that need every component
  of a project - ``unknown-type``, ``unknown-unit``, ``unknown-section``,
  ``unknown-constant``, ``unknown-raster``, ``unknown-extension``, ``missing-producer``,
  ``unknown-reference`` and ``unused-output`` - are held back, because a component read alone
  has inputs nobody produces and outputs nobody reads by construction rather than by mistake.
  A declaration one of them drops is dropped in silence too: ``incomplete-project`` says that
  the dictionary is a variable short, and the file that declares the constant, the raster or
  the type is simply one this server was not shown. Each check declares whether it needs the
  whole project, so the two modes cannot drift apart. A plugin's check that declares it needs
  every component is held back with them.

The workspace folders are those the editor names when it starts the server, and those it adds
and removes afterwards, which the server says it follows: a folder added is searched as one
named from the start, its build records found and the open documents checked again; a folder
removed is answered as if it had never been named - the findings of a closed project under
it alone are withdrawn, and an open document under it is checked as one outside every
folder.

.. _editor-what-the-server-runs:

What the server runs
--------------------

A project names its :doc:`plugins <plugins>` in its description, and the server runs the plugins of
every project it reads: the ones the build records name, the ones lying at or above an opened file
that turn out to include it, and, in the asking, every description file it opens at or above that
file to find out whether it does: a plugin is imported when its project is read, whether or not that
project is then analysed. A description file changing on disk is read in the same way while no file
is open. Opening a description file in a checked out repository is therefore running the python that
repository ships, as ``ddd check`` does for the one project it is given - the server does it for
each project it reads, and nobody typed the command. Open a repository in the editor only when you
would run its build. The VS Code extension declines a workspace that has not been trusted (VS Code's
*Restricted Mode*), so the server starts only once you have said so; an editor that launches the
server itself has to make the same decision. Started as ``ddd lsp --no-plugins``, the server runs
none of them: no plugin a description names is imported, at any read the server makes, and each
entry naming one is drawn as ``plugin-skipped``, a warning, its checks not run and its blocks not
validated.

.. _editor-schema:

Binding a file to its schema
----------------------------

A key DDD does not know is rejected (see :doc:`file_formats/index`), with one deliberate
exception: a top level ``$schema`` key is allowed and ignored, because it is how an editor
binds a file to its schema. The contract ``ddd schema`` publishes for each kind, written out,
turns the editor into the authoring aid:

.. code-block:: bash

   ddd schema all -o schemas          # writes one file per format, to commit

Then point each description at the schema of its own kind. The path is relative to the file,
and it has to be per file rather than an editor wide setting, because a project, a component
and a types file all end in ``*.ddd.json`` and only the content says which is which:

.. code-block:: text

   {
     "$schema": "../../schemas/ddd_component.schema.json",
     "component": { ... }
   }

With that binding in place the editor completes and validates the file while it is typed, and
shows on hover the documentation :doc:`the schema carries <file_formats/index>`. There are two
ways to keep the schemas there, and the choice is about *when* they have to exist:

* **Commit them.** An editor cannot bind to a file that is not there, so a colleague who clones
  the project finds validation working before building anything. The cost is that they
  describe whichever DDD wrote them, so ``ddd schema all -o schemas`` has to be re-run after an
  upgrade.
* **Let the build write them**, with ``SCHEMA_DIRECTORY`` on ``ddd_generate`` (see
  :doc:`build_integration`). They are rewritten every time the project is configured, so they
  cannot describe a version that is no longer installed - but they only exist after the first
  configure, so add that directory to ``.gitignore`` and expect a fresh clone to have no
  validation until then.

Every file under ``examples/`` is bound this way, against the ``schemas/`` of this repository,
so cloning it is enough to see the effect. VS Code's own json support shows the schema's hover
beside the server's, so the schema explains what ``datatype`` *is* while the server's, described
above, says what this particular object turned out to be.

.. _editor-vscode:

VS Code
-------

VS Code cannot start a language server without an extension, so one is shipped in
``editors/vscode``. It is a launcher and deliberately nothing more - everything a reader sees
is the server's answer, so an editor DDD ships nothing for is not at a disadvantage. It starts
the server once a description file is open or the workspace holds one, so that a json file of
another name starts nothing, and it watches nothing itself: the server asks for the watcher it
needs, as it asks any other editor that announced it takes such a registration while the
session runs. It contributes two settings and one command:

.. list-table::
   :header-rows: 1
   :widths: 34 66

   * - setting
     - meaning
   * - ``ddd.executable``
     - the ``ddd`` command to run the server with. Left as the bare name it is looked up on
       the ``PATH``; set it to an absolute path to use the interpreter of a virtual
       environment. A change takes effect once the server is restarted.
   * - ``ddd.buildDirectories``
     - the directories handed to the server as ``-b``, each searched for a
       ``ddd-build.json``; a relative entry is read against each workspace folder. Left
       empty, the conventional build directory names in each workspace folder are searched.
       A change takes effect once the server is restarted.

The command is **DDD: Restart Language Server**, for picking up a newly installed tool, or a
change of the settings, without reloading the window.

Every release attaches a ``ddd-<version>.vsix`` to its `GitHub release
<https://github.com/Sauci/ddd/releases>`_, which is a permanent link needing no account and
no network policy exception. That installs with ``code --install-extension
ddd-<version>.vsix`` or through **Install from VSIX...** in the Extensions view, and updates
no more automatically than any other file, so reinstall it when the python package is
upgraded - the extension and the python package share a version number, and an update to one
is worth the other. Nothing checks at run time that the two match: a mismatch usually still
works, but a server older than the extension is the case nobody has tried.

The server is ``ddd lsp``, so DDD has to be installed (``pip install ddd-tool``) where the editor
can start it: the command is looked up on the ``PATH`` the editor sees, and one that only the
terminal finds, as in a virtual environment, is named by its full path in ``ddd.executable``.

.. _editor-other-editors:

Editors that start the server themselves
-----------------------------------------

Whichever the editor, it has to be told two things. The command is ``ddd lsp``, with ``-b DIR``
after it where the build directory has none of the names the server searches by itself (``build``,
``out`` and ``cmake-build-*``): the directories the VS Code setting ``ddd.buildDirectories`` passes.
And the files to send it are those named ``*.ddd.json``, and no others. The server checks any
document it is sent as a description, so a ``package.json`` it is handed is answered with two
errors, ``file-extension`` and ``file-kind``. The extension sends only the descriptions, and each
configuration below does the same by giving that name pattern a filetype, a language or a major mode
of its own, rather than attaching the server to every json file. The patterns are written for lower
case names; the server and the extension also read any other case of ``.ddd.json`` as a description.

**Neovim**, written for 0.11, the release that added ``vim.lsp.config`` and ``vim.lsp.enable``.
Neovim 0.11 ships no json parser for treesitter, so the new filetype has no colours of its own: the
syntax file given after the block gives it json's, and the ``register`` line lets treesitter
highlight a description as json where a json parser is installed and treesitter's highlighting is
started for the buffer. ``root_markers`` makes the directory holding ``.git`` the workspace folder,
which is where the build directories are searched:

.. code-block:: lua

   vim.filetype.add({ pattern = { ['.*%.ddd%.json'] = 'ddd' } })
   vim.treesitter.language.register('json', 'ddd')

   vim.lsp.config['ddd'] = {
     cmd = { 'ddd', 'lsp' },
     filetypes = { 'ddd' },
     root_markers = { '.git' },
   }
   vim.lsp.enable('ddd')

The syntax file is ``syntax/ddd.vim`` in the directory that holds ``init.lua``, which is
``stdpath('config')``. It has one line, the same one Neovim's own ``jsonc`` syntax loads json's
with:

.. code-block:: vim

   runtime! syntax/json.vim

**Helix**, in ``languages.toml``, written for 24.03 and later, which read a ``glob`` in
``file-types`` and whose language servers are tables named ``language-server.NAME`` that a language
lists in ``language-servers``. Globs are checked against the full path before the extensions are
looked at, so a description is read as this language and not as json. It is not coloured under it:
Helix keeps the highlight queries of a language in a directory named for the language, and none is
shipped for ``ddd``:

.. code-block:: toml

   [language-server.ddd]
   command = "ddd"
   args = ["lsp"]

   [[language]]
   name = "ddd"
   scope = "source.ddd"
   file-types = [{ glob = "*.ddd.json" }]
   language-servers = ["ddd"]

**Emacs**, in the init file, written for Emacs 29, the first to include eglot. The major mode is the
json one under another name, so that the server's entry in ``eglot-server-programs`` and the start
of eglot name that mode alone:

.. code-block:: elisp

   (define-derived-mode ddd-mode js-json-mode "DDD")
   (add-to-list 'auto-mode-alist '("\\.ddd\\.json\\'" . ddd-mode))
   (with-eval-after-load 'eglot
     (add-to-list 'eglot-server-programs '(ddd-mode . ("ddd" "lsp"))))
   (add-hook 'ddd-mode-hook 'eglot-ensure)

For a build directory the server does not search by itself, put ``-b`` and the directory after
``lsp`` in the command: ``'-b', 'out/ci'`` in the Lua list, ``"-b", "out/ci"`` in the ``args`` of
Helix, ``"-b" "out/ci"`` in the list of Emacs.

.. _editor-nothing-drawn:

When a description shows no finding
-----------------------------------

A description with nothing drawn on it, where a finding was expected, may be any of the cases below,
which are in the order to look at them. They are the usual ones, and the list does not claim to hold
every case.

* **A change is not saved.** The server checks each file as it is on disk, at an open, at a save and
  at a change that came from elsewhere, and never while the reader types, so a finding about text
  not yet saved is drawn at the save (:ref:`Diagnostics <editor-diagnostics>`).
* **The server is not running.** VS Code runs it only in a trusted workspace, and declines
  *Restricted Mode* (:ref:`What the server runs <editor-what-the-server-runs>`); in a trusted one it
  starts the server once a description is open or the workspace holds one, so a json file of another
  name starts nothing. Where ``ddd`` cannot be started it shows a message naming ``ddd.executable``,
  the setting to give the full path of the command (:ref:`VS Code <editor-vscode>`). The other
  editors show a start that failed in their own way. Neovim's ``:checkhealth vim.lsp`` says whether
  the server is attached to the buffer; Helix's ``hx --health`` is its check of the language support
  of the installed release, and its log, below, is where a server that did not start is looked for;
  in Emacs the events and stderr buffers, below, are where to look.
* **The file is not sent.** Its name has to end in ``.ddd.json``, as each configuration above and
  the extension's selector have it: a file of another name is not sent to the server when it is
  opened, so opening it starts no check of it. A project's analysis does check every file its
  ``includes`` list, open or not and whatever it is called, and draws one with the wrong suffix with
  ``file-extension``. In VS Code the document is also a json document read from a file.
* **The file is checked alone.** Where no build record claims it and no description above it
  includes it, a file is checked on its own, and the nine checks that need the whole project are
  held back, so a finding of one of them is not drawn (:ref:`Which project a file belongs to
  <editor-project-of-a-file>`). Where the server found no record at all it says so in its log. A
  build directory under another name is named with ``-b``, or with ``ddd.buildDirectories`` in VS
  Code.
* **A record was skipped.** A build record written by a newer DDD, one naming a check this release
  lacks, one naming its project by a relative path, and one whose project file is missing from the
  disk - as when a build inside a container wrote the project's path there - are skipped, and the
  server gives the reason in its log: the first three end in "this record is ignored, so the project
  it names is not analysed", and the last names the image and the project and says "no such file, so
  this project cannot be analysed". The project is not analysed from the record.
* **A file of the project does not load.** A file of the project that does not load - a ``schema``
  error in one - ends the analysis of the project, so a disagreement between two other files of it
  is not drawn (:ref:`what a schema error ends <editor-a-file-that-does-not-load>`). Its findings
  are on the file that failed, which need not be the one on screen, and VS Code lists them in its
  Problems view.
* **A plugin raises.** A project whose plugin raises is not analysed, and its description is drawn
  with ``plugin-invalid``. Under ``ddd lsp --no-plugins`` every plugin entry is drawn as
  ``plugin-skipped``, a warning, and the checks of a plugin do not run (:ref:`What the server runs
  <editor-what-the-server-runs>`).

.. _editor-server-log:

Where the server's log is
~~~~~~~~~~~~~~~~~~~~~~~~~

The server writes what it announces - the records it found, the ones it skipped and why, a fix it
withholds - as log messages, and a trace of a failed request to its standard error. Where an editor
shows either is its own:

* **VS Code:** the **DDD** output channel, which is the name the extension gives its client.
* **Neovim:** the report of ``:checkhealth vim.lsp`` gives the path of the client's log, which
  ``vim.lsp.get_log_path()`` also returns, and the file is opened as any other.
  ``vim.lsp.log.set_level('trace')`` makes the client record every message it exchanges with the
  server, the server's log messages among them. A trace slows the editor down, and the report warns
  of any level below a warning's: put the level back once the looking is done.
* **Helix:** ``:log-open`` opens Helix's log file. Helix records the server's log messages there at
  the info level only, which it writes only when started with ``hx -v``: without it the file holds
  the server's standard error and none of its log messages - not the lines about the records, and
  not the one saying that no record was found.
* **Emacs:** ``M-x eglot-events-buffer`` shows the messages exchanged with the server, its log
  messages among them, and ``M-x eglot-stderr-buffer`` its standard error.

The commands are those of the releases the configurations above were written for: Neovim 0.11, Helix
24.03 and later, and Emacs 29.
