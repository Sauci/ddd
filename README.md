# DDD

![DDD](https://raw.githubusercontent.com/Sauci/ddd/master/assets/logo/ddd-icon-128.png)

DDD manages the **global variables** of a component based embedded software project.

Components are often written by different teams or companies and talk to each other by
reading and writing global variables.  DDD makes that interface explicit: every component
describes the variables it produces and consumes in a small json file, DDD checks that all
components agree, and then generates the c code so that nobody can write a variable that
belongs to somebody else.

See [SPEC.md](https://github.com/Sauci/ddd/blob/master/SPEC.md) for the specification this implementation follows.

```text
   *.ddd.json  --->  load  --->  resolve + check  --->  DataDictionary
                   (pydantic)      (ddd.analysis)      (the contract)
                                                              |
                          +-----------------------------------+
                          |                                   |
                     c backend                           a2l backend
                          |                                   |
        +-----------------+--------------+                    v
        v                                v               project.a2l
   ddd_globals.c                   <Component>.h
   (definitions)                   (declarations)
```

The front end never mentions c or a2l; a backend never touches the loader or the checks.
Everything they share is the [DataDictionary](https://github.com/Sauci/ddd/blob/master/src/ddd/ir.py) - `ddd dump` writes it out and
`ddd schema dictionary` publishes its schema.

The **full documentation is at <https://sauci.github.io/ddd/>** - a guided introduction, the
reference for every command, every check and every json field, and the reasoning behind the
design. It is generated from these sources, a directory of the site for each version: the root
lands on the newest release, and `latest/` follows `master`. The links below point into the
version this README describes - in the repository, `latest/`, so that they describe the tree
this README sits in rather than whatever was true when somebody last wrote it down, and in the
description PyPI shows for a release, that release's own directory, which its build points them
at. This README is the short version.

`ddd --version` prints the release, and [CHANGELOG.md](https://github.com/Sauci/ddd/blob/master/CHANGELOG.md) says what changed in
it - including what a migration costs, since a minor release may still change the file format
while the major version is `0`. The check identifiers, the command names and their options,
the json file formats - the description files and, beside them, the address map, the dumped
dictionary, the `--renames` file and `ddd-build.json` - the `ddd_generate()` and
`ddd_add_component()` signatures and the names a c template renders from are the tool's
public interface; the generated a2l is ASAP2 1.6.1.
Licence terms are in [LICENSE](https://github.com/Sauci/ddd/blob/master/LICENSE), and problems belong in the
[issue tracker](https://github.com/Sauci/ddd/issues).

## Installation

Requires Python 3.12 or newer; the runtime dependencies are pydantic, jinja2 and pyelftools,
which reads ELF images for `ddd tool from-elf` and `ddd generate --image`.

```bash
pip install ddd-tool                 # from the index
pip install ./ddd_tool-0.11.0-py3-none-any.whl   # from a delivered wheel, no network
ddd --version
```

The distribution is called `ddd-tool` because `ddd` was taken; the command, the importable
package and the `*.ddd.json` files are all still `ddd`.  Before it is released, the last
commit of a push to `master`, or to a pull request from a branch of this repository, installs
from TestPyPI as the development build ci publishes of it once its checks pass:
[the developer documentation](https://sauci.github.io/ddd/latest/developer_documentation.html#development-builds)
gives the two commands.

**Platform support**: Python 3.12 or newer, on Windows and Linux - both are exercised by the
ci on every change.  The [CMake integration](#cmake-integration) needs CMake 3.20 when a
hand-written project description is passed with `PROJECT`, and CMake 3.30 when the project is
collected from the link graph.

The examples used below are part of the source distribution rather than the wheel. To follow
along, clone the repository or unpack the sdist: from there the tool also runs without being
installed, once its runtime dependencies are. Without them, `--version` and `--help` still
answer, and `check` fails, naming the `pydantic` it cannot import.

```bash
git clone https://github.com/Sauci/ddd && cd ddd
pip install -r requirements.txt      # pydantic, jinja2 and pyelftools, and nothing of ddd
PYTHONPATH=src python -m ddd check examples/demo/demo.ddd.json
```

The transcripts in this readme are bash. The one spelling PowerShell reads differently, running
the tool from a checkout as `PYTHONPATH=src python -m ddd`, is
`$env:PYTHONPATH = "src"; python -m ddd` there.

## Quick start

```bash
ddd check    examples/demo/demo.ddd.json
ddd list     examples/demo/demo.ddd.json
cp -r "$(ddd templates-dir)" templates    # the c templates belong to the project: copy, then adapt
ddd generate all examples/demo/demo.ddd.json -o build/gen -t templates
```

`ddd check` on a project with problems prints one line per finding and exits with 1:

```text
$ ddd check examples/inconsistent/project.ddd.json
examples/inconsistent/component_b.ddd.json#component.interface[0]: error[multiple-producers]: 'SharedValue' is written by component 'ComponentB' and by component 'ComponentA'; exactly one writer is allowed
    note: examples/inconsistent/component_a.ddd.json#component.interface[0]: also written here
...
4 errors, 1 warning
```

Each finding is one line, however long, so that `grep` and a ci log parser see one record
per finding; only a `note:` continues on its own line.

## File formats

All files are plain json and **must be named `*.ddd.json`**.  In a repository full of json,
that double extension says at a glance which files belong to DDD, and it lets a build
script, a linter or an editor match them with one pattern.  A description file with any
other name is reported as `file-extension`; the check can be relaxed with
`-W file-extension=warning` while a project is being migrated.

The top level key decides what a file is: `project`, `component`, `types`, `units`,
`sections`, `constants` or `rasters`.
Unknown keys are rejected, so typos are found instead of silently ignored - with one
deliberate exception: a top level `$schema` key is allowed and ignored, because it is how an
editor binds a file to its schema.  The machine readable contract of each kind is available
with `ddd schema <kind>`, and writing it out turns the editor into the authoring aid:

```bash
ddd schema all -o schemas          # writes one file per format, to commit
```

Then point each description at the schema of its own kind.  The path is relative to the file,
and it has to be per file rather than an editor wide setting, because a project, a component
and a types file all end in `*.ddd.json` and only the content says which is which:

```json
{
  "$schema": "../../schemas/ddd_component.schema.json",
  "component": { ... }
}
```

With that binding in place the editor completes the keys, offers the datatypes, scopes and
kinds as dropdowns, and flags an unknown key while it is being typed rather than at the next
`ddd check`.  The documentation comes with it: every key explains itself on hover, and so does
every value of a dropdown - `uint16` says how much storage it costs and which values fit in
it, `"kind": "curve"` says what a curve is as against a value block.

### The checks in the editor too

A schema is per file and static, so there is a whole class of mistake it cannot see: that an
`axis` names an axis no component declares, that two components disagree about a unit, that
nobody produces an input.  Those need the whole
project resolved, which is what `ddd lsp` brings into the editor:

```bash
ddd lsp                      # speaks the Language Server Protocol on stdin and stdout
```

Editors that launch a server themselves - Neovim, Helix, Emacs - need only that command,
which runs the plugins a project names: for a repository not yet trusted, start it as
`ddd lsp --no-plugins`.
VS Code cannot start one without an extension, so there is one in
[editors/vscode](https://github.com/Sauci/ddd/tree/master/editors/vscode); it is a launcher and nothing more, which is why everything
below works the same either way, in any editor that watches the files the server asks it to.
Every release attaches a `ddd-<version>.vsix` to its
[GitHub release](https://github.com/Sauci/ddd/releases), which is a permanent link needing no
account and no network policy exception: that installs with
`code --install-extension ddd-<version>.vsix` or through **Install from VSIX…** in the
Extensions view.  It updates no more automatically than any other file, so reinstall it when
the python package is upgraded - the two share a version number.

The server reports on open, on save, and when a description file or a build record changes on
disk behind your back - a build writes them, a branch switch rewrites them all - which it asks
the editor to watch, and it publishes for
**every** file of the project rather than only the one in front of you, because half of a
disagreement is always in the other component.  A component linked into two images is checked
under both and one mistake in it is drawn once, unless the two images disagree about how
loudly to report it, in which case both are shown.

Hovering anywhere in a declaration shows what the **project** made of that variable, which
the file under the cursor does not say: the shape a curve got from its axis, limits derived
from a datatype and a conversion nobody wrote down, who writes it and who reads it in every
image holding the file, what an enum's numbers mean, and the initial values as a sparkline.
Where a plugin stops the analysis of one of those images, the hover names the image, since who
writes and reads the variable there is not counted.

```text
CurveA — curve, uint16          |  unit        ms
Calibratable curve over AxisA   |  limits      0 .. 655.35 - the full range of the datatype
                                |  conversion  linear(factor=0.01, offset=0)
Local to Controller.            |  shape       [6]
                                |  axis        AxisA - 0 .. 8000 Hz
   █▄▃▂▁▁   6.5 .. 12 ms
```

Those are *initial* values: DDD describes an interface, and what an engineer calibrates lives
in the calibration tool, the hex file and the a2l.  A map is drawn a row at a time against one
shared scale, and an object whose values are all the same is stated rather than drawn - a row
of identical bars looks like a reading of the data rather than the absence of one.

Inside a types file, where there is no variable to describe, hovering a type name shows the
type: a structure and its members, a scalar type's storage and conversion, an external type
and the header that defines it.

It also navigates, which is where a data dictionary stops being a pile of files:

| from | go to definition | find references |
| --- | --- | --- |
| anywhere in a declaration - the name, the datatype, a number | the declaration that **writes** that object, in whichever component that is | every declaration of it |
| a structure name in a `typename` | where the structure is declared | every member nesting it |
| an `includes` entry | the file - wildcards land on every match | |

**Quick fixes** reconcile a `definition-mismatch`. They change descriptions only: the code
of the readers is not touched, and each fix says so in its title, in the editor as in `ddd gui`.
Put the cursor on a `unit`, a `conversion`, a `datatype` or any other key the declarations have
to agree on, and the editor offers every way of reconciling it, ordered by which component owns
the variable: a consumer is shown the producer's value first, the producer its own.  A key
nobody else states can be **removed** instead of spread - two declarations disagree just as much
when one says nothing, and which way to settle it is yours.  The value is copied as you wrote it
rather than re-serialised, so `{ "kind": "linear", "factor": 0.25 }` arrives looking like
itself; a declaration that never mentioned the key gets it inserted, on one line or its own
depending on how that file is written.  Nothing is offered when everybody already agrees - and
`limits` nobody else states are agreement, since a declaration that leaves them out defers to
the one that states them, exactly as the checker reads it.  A component linked into two images
is offered each fix once, and a value sent out from it reaches the declarations of every image
holding a file the fix writes.

**Rename** (`F2`) on a variable name rewrites it in every component that declares it and in
every `axis`, `x_axis`, `y_axis` or `input` that names it; on a declared type, in its
declaration and in every `typename` naming it; on a declared constant, in its declaration, in
every dimension or axis `size` spelling it and in every `condition` spelling it as a word -
that word alone, and never a longer identifier holding it.  It reaches every project holding a
file it rewrites, and in turn every project holding a file those projects' edits rewrite, so a
component linked into two images is renamed with the readers of both, whichever image the
file you start from is in - as long as the server finds both images for it: through their
build records, or, without records, through a project description above it.  A name c
reserves, one that is not a usable identifier, or one a project it reaches already declares
is refused with the reason before a single file is touched - a rename writes into several at
once, and an unusable name is otherwise noticed a build later.  An external type is not renamed
at all: its name is the one the header defining it spells, which no rename of a description
reaches.  Free text is left alone: a
`description` that mentions the old name still mentions it, because rewriting prose by
substring is how a rename tool starts corrupting files.  A rename is refused outright, naming
the file, while a document has unsaved changes that moved a declaration it would touch, or a file
changed on disk since the project was read has moved one, and a quick fix that would touch one is
not offered; while a file of the project did not load, or loaded with an error that stops the
project being analysed, a rename is refused the same way and the quick fixes offer nothing, the
server's log saying why once: the
project the edit would be computed from is not the project on disk, and rewriting the rest of it
around the gap is exactly the half-done rename the refusal exists to prevent.  A rename is refused
too while an open document of a project it reaches holds what its file on disk does not,
naming it, and when it would rewrite nothing.  It is refused, saying that no project is known,
for anything but a local variable while none is: a component no record claims, that no
description above it includes and that declares no project itself is read on its own.  And it
is refused for anything but a local variable, naming the description and why, where a
description it needs could not be read: a plugin stops it.  Where an image the file you started
from is not in already declares the name, declares the type an external one, or holds a file
that did not load, or loaded with an error that stops the project being analysed, the refusal names
that image, or its project description where no build record names one.

Which project a file belongs to is not something the file can say, so the server reads the
`ddd-build.json` that `ddd_generate` leaves in the build tree, and applies the same severities
the build applies.  Point it at an out-of-tree build with `-b DIR`, a relative one read against
each workspace folder; without it the usual build directory names are searched in each workspace
folder.  The records it finds are listed in the editor's log, and so is a record it declines - one
written by a newer DDD, naming a check this one has not got, or naming its project by a relative
path - because a record nothing can use looks, in silence, exactly like a workspace nobody
configured a build in.

Everything published or edited is spelled the way your editor spelled it, so a workspace
opened through a junction, a `subst` drive, a symlink or with a different case gets its
squiggles on the document you actually have open, and none left behind under the spelling a
file went out under before you opened it.

A file no build claims is looked for in a project instead: the server walks up from it to the
workspace folder and checks it through the outermost project description that includes it
(a sub-project nearer the file is dropped, so the file shows what `ddd check` of the outer
project shows), under the **default** severities - a `-W` or a `--strict` belongs to a build,
and no build record named this file.  A project description no description above includes is
checked as the project it is, which is what makes opening `project.ddd.json` in a tree
nobody has built yet show the missing producers and the unused outputs rather than hide
them.

A file that no build and no project above it claims is still checked, on its own, but only
for what one file can decide.
Read alone a component has inputs nobody writes, outputs nobody reads and types, units,
sections, constants and axes declared in files nobody handed over, so the nine checks that need
every component of a project - `unknown-type`, `unknown-unit`, `unknown-section`,
`unknown-constant`, `unknown-raster`, `unknown-extension`, `missing-producer`,
`unknown-reference` and `unused-output` - are left out rather than
reported about every declaration in it.  A declaration one of them drops is left out in
silence as well: `incomplete-project`, which says that the dictionary is a variable short,
has nothing to report where the missing file is the reason.  Everything a single file settles by itself - an
initial value that does not fit, a name c reserves, a duplicate declaration - is reported as
usual.  `ddd check --standalone` is the same policy on the command line.

There are two ways to keep the schemas there, and the choice is about *when* they have to
exist:

* **Commit them.** An editor cannot bind to a file that is not there, so a colleague who
  clones the project finds validation working before building anything.  The cost is that
  they describe whichever DDD wrote them, so `ddd schema all -o schemas` has to be re-run
  after an upgrade.
* **Let the build write them**, with `SCHEMA_DIRECTORY` on `ddd_generate` (see
  [CMake integration](#cmake-integration)).  They are rewritten every time the project is
  configured, so they cannot describe a version that is no longer installed - but they only
  exist after the first configure, so add that directory to `.gitignore` and expect a fresh
  clone to have no validation until then.

Every file under [examples/](https://github.com/Sauci/ddd/tree/master/examples) is bound this way, against the [schemas/](https://github.com/Sauci/ddd/tree/master/schemas) of
this repository, so cloning it is enough to see the effect.

### Project description

```json
{
  "project": {
    "name": "DemoDevice",
    "description": "optional",
    "includes": ["components/*.ddd.json", "subsystems/logging/logging.ddd.json"]
  }
}
```

`includes` lists components **or other projects**, and the types, units, sections,
constants and rasters files below; the kind of each file is detected from its content.
Paths are relative to the file that contains them, `*`, `?`, `[...]` and `**` wildcards are
expanded - an entry that names an existing file being that file, whatever characters are in
its name - and a file reached over two different paths is loaded once.  Include cycles are
reported instead of hanging.

`plugins` names the python modules the project extends itself with, and `extensions` holds
each one's settings, keyed by plugin name; see [Plugins](#plugins) below.

### Software component description

```json
{
  "component": {
    "name": "Controller",
    "description": "optional",
    "interface": [
      {
        "scope": "output",
        "condition": "defined(FEATURE_X)",
        "definition": {
          "kind": "measurement", "name": "ValueG", "datatype": "uint16",
          "conversion": {}, "volatile": false
        }
      }
    ]
  }
}
```

| key | meaning |
| --- | --- |
| `scope` | `input` (read), `output` (written, exactly one per variable), `local` (private to this component) |
| `condition` | c preprocessor expression wrapping the generated declaration; optional |
| `definition` | the variable definition object below |

A component may also declare the types and constants it publishes inside its own
description, in two optional keys - `types` and `constants` - whose entries are exactly
those of the standalone files below.  That co-locates a library's contract in one file
without scoping it: the names join the same project wide namespace, every check applies
unchanged, and any component may name them
([documentation](https://sauci.github.io/ddd/latest/file_formats/component.html)).

### Variable definition object

```json
{
  "kind": "measurement",
  "name": "ValueE",
  "description": "A measurement of the device",
  "datatype": "uint16",
  "unit": "Hz",
  "dimensions": [4],
  "conversion": { "kind": "linear", "factor": 0.25, "offset": 0.0 },
  "limits": { "min": 0, "max": 8000 },
  "init": 0,
  "volatile": true,
  "a2l": { "export": true, "format": "%8.3", "display_identifier": "ValE" }
}
```

| key | default | meaning |
| --- | --- | --- |
| `name` | required | c identifier of the object |
| `id` | none | identity of the object, twelve lowercase base32 characters, stated by the producer only; survives a rename and is compared by nothing |
| `kind` | required | see the next section |
| `datatype` | one of the two | `boolean`, `uint8`, `sint8`, `uint16`, `sint16`, `uint32`, `sint32`, `uint64`, `sint64`, `float32`, `float64`.  Exactly one of `datatype` and `typename` is stated |
| `typename` | one of the two | the name of a declared type, stated instead of `datatype`: a scalar type fixes what the value means, a structure makes this a structured variable |
| `description` | `""` | offered to the c templates as the text of a comment, and used as the a2l long identifier |
| `unit` | `""` | physical unit, as free text; components sharing a variable must agree on it, and where the project has a [units file](https://sauci.github.io/ddd/latest/file_formats/units.html) the spelling is checked against the unit vocabulary too (`unknown-unit`) |
| `conversion` | required beside `datatype` | raw to physical conversion, see below.  Stated by the declared type instead when `typename` names one |
| `limits` | derived | physical `min`/`max`.  Omitted, they follow from the datatype and the conversion - except for an `enum`, where they are the smallest and largest enumerator |
| `section` | none | the linker section the object is placed in, named in the project's sections file.  A storage key like `init`: the producer states it, and an object without one goes wherever the toolchain's defaults put it |
| `raster` | the component's | the measurement raster the producer updates the object in, written into the a2l as the DAQ event a tool preselects; stated by the producer only, on a measurement only, and defaulting to what its component declares |
| `init` | `null` | raw initial value; `null` means implicit zero initialisation |
| `volatile` | required | whether the generated declaration carries the c keyword of the same name.  Stated on every kind, and with no default, because nothing in the description derives it - see below |
| `a2l` | export | per object a2l tuning |
| `extensions` | `{}` | settings for a [plugin](#plugins)'s block, keyed by plugin name, stated by the producing declaration only |

`init` accepts a scalar or a nested list matching the shape of the object.  A scalar given
for an array initialises **every** element, so `"dimensions": [10], "init": 1` is enough.

### Kinds of data object

Every definition states its `kind`.  A `measurement` is an online value that the software
writes and a calibration tool measures - and may itself write, which is one of the reasons
to declare one `volatile`; everything else is calibration data, which the software never
writes, so it is generated `const`.  (`kind` is stated rather than defaulting to
`measurement`, so that a file bound to `ddd schema` in an editor validates without the
ambiguity a defaulted discriminator leaves in the schema.)

| kind | extra keys | generated c | a2l |
| --- | --- | --- | --- |
| `measurement` | `dimensions` | `volatile uint16_t Speed;` | `MEASUREMENT` |
| `parameter` | - | `const volatile uint16_t Kp = 100U;` | `CHARACTERISTIC ... VALUE` |
| `value_block` | `dimensions` | `const volatile uint8_t Tbl[8] = ...;` | `CHARACTERISTIC ... VAL_BLK` |
| `axis` | `size`, `input` | `const volatile uint16_t Ax[6] = ...;` | `AXIS_PTS` |
| `curve` | `axis` | `const volatile uint16_t C[6] = ...;` | `CHARACTERISTIC ... CURVE` |
| `map` | `x_axis`, `y_axis` | `const volatile int8_t M[4][6] = ...;` | `CHARACTERISTIC ... MAP` |

The two qualifiers in that column are decided separately.  The `const` is the kind's doing,
and no description can take it off calibration data; the `volatile` next to it is what the
definition asked for, so the same parameter stating `"volatile": false` is generated
`const uint16_t Kp = 100U;`, and a measurement that states `false` is generated
`uint16_t Speed;`.

```json
{ "kind": "axis",  "name": "AxisA", "datatype": "uint16", "unit": "Hz",
  "conversion": { "kind": "linear", "factor": 0.25, "offset": 0.0 },
  "size": 6, "input": "ValueE", "init": [0, 3200, 6400, 12800, 19200, 32000],
  "volatile": false }

{ "kind": "map",   "name": "MapA", "datatype": "sint8", "unit": "%",
  "conversion": {}, "x_axis": "AxisA", "y_axis": "AxisB",
  "init": [[20, 24, 28, 30, 32, 30], [18, 22, 26, 28, 30, 28]], "volatile": false }
```

A curve or a map does not repeat the size of its tables: DDD takes the shape from the axes
it refers to, checks the init data against it and emits `[size of y][size of x]`, the layout
the a2l calls `ROW_DIR`.  Axes are shared (a2l `COM_AXIS`), so several curves and maps over
the same break points store them once.

#### Volatile

`volatile` is a key of every kind, it is required, and it has no default, because there is no
answer DDD could derive the way it derives limits from a datatype - the two answers cost
different things and only the project knows which of them it is paying for.  A measurement
needs it when something outside the reading component writes the variable: an interrupt, a
second core, a peripheral, or a calibration tool.  Calibration data needs it when a tool is
to change the value in a running ecu, because with plain `const` the compiler is entitled
to fold the initialiser into the code that reads it, and gcc does wherever it can see that
initialiser - within one translation unit that is not an optimisation a debug build escapes
but a substitution the front end makes while parsing, so it happens at `-O0` as much as at
`-O2`, to an array element at a constant index as much as to a scalar, and to a value read
once at startup as much as to one read in a loop; across translation units it is what `-flto`
does.  Where the load survives, `const` still lets the compiler serve two reads from one of
them and move it across a call.  Either way, a store through such an object's address is not
what the code goes on computing with: a hosted program built by gcc 15.2.0 that stores 7 into a
`const` object of 3 faults at `-O0`, `-O2` and `-Os`, and with the page made writable first the
object still reads 3 at all three, where a `const volatile` one reads the 7.

Where the object lies is a separate question: `volatile` does not move a value to RAM on any
toolchain measured.  The ELF images this project's test suite is built on - gcc 14.2.0 (x86_64,
i686, aarch64, powerpc and s390x), arm-none-eabi-gcc 14.2.1 and clang 19.1.7 - hold every
`const volatile` object in `.rodata`, which is not writable, except the small ones on powerpc,
which lie in `.sdata`, a writable section, as the plain `const` objects of their size do.  Where
the compiler places such an object depends on the target and on the compiler's version, and no
other version was measured, so confirm it once on the toolchain you actually ship with.  Where a
calibration parameter lives is the project's to decide, through the `section` DDD writes and the
linker script, and a tool writes a parameter that stays in flash through an overlay or an
emulation memory; a project that calibrates from RAM places the object there itself, with the
startup copy that implies.  **DDD states no preference and reports nothing about the choice** -
it generates what the description says.

Two smaller consequences are worth knowing before writing `true`.  Handing a `const volatile`
array to a helper that takes a plain `const` one is
`error: passing argument 1 of 'sum' discards 'volatile' qualifier`, and the cast that would
paper over it is refused by the `-Wcast-qual` this project compiles with, so hand written
consumer code may need its helpers re-typed.  And the qualifier buys freshness by giving up
coherence: the compiler must re-read the object at every mention, so a parameter set read at
several points of one control step can straddle a calibration write, and a loop over a
`volatile` gain does not vectorise.

#### Conversions

The scaling of fixed point values and the enumerations live in `conversion`.  `kind` may be
omitted when the shape is unambiguous.

```json
{ "kind": "identity" }
{ "kind": "linear", "factor": 0.25, "offset": -40.0 }
{ "kind": "enum", "name": "StateA_t", "enumerators": { "STATE_OFF": 0, "STATE_FAULT": 15 } }
{ "kind": "string" }
```

* `linear` means `physical = raw * factor + offset`
* `enum` requires an integer datatype and may also be written as a list of
  `{"name": ..., "value": ..., "description": ...}` objects to document each enumerator
* `string` reads a one dimensional `uint8` or `sint8` array as text; `kind` is always written
  for it, and its `init` may be a string

### Types, units, sections, constants and rasters

Beside the project and the component there are five more file kinds, each listed in a
project's `includes` like a component and each with its own page in the documentation:

* a **types** file declares scalar types, structures and external types the project shares
  by name: a declaration states `"typename": "Sensor_t"` instead of `datatype`, the type
  fixes the datatype, unit, conversion and limits, so two components have nothing to
  disagree about, which also means `ddd check` cannot see a rescale of the type (the
  example templates write its factor and offset as macros in each reader's header, and
  `ddd compare` against a baseline names it); an external type names a c type a hand written header
  defines, which a structure member carries verbatim
  ([documentation](https://sauci.github.io/ddd/latest/file_formats/types.html));
* a **units** file pins the unit spellings the project allows, so `Nm` here and
  `newton_meter` there is an `unknown-unit` finding instead of two quiet spellings of one
  quantity; declaring one is opt-in
  ([documentation](https://sauci.github.io/ddd/latest/file_formats/units.html));
* a **sections** file declares the linker sections of the project - the name, whether the
  running software can write it, the alignment it guarantees - and a definition places its
  object with `section`
  ([documentation](https://sauci.github.io/ddd/latest/file_formats/sections.html));
* a **constants** file declares named numbers - whole or fractional, of either sign - and a
  shape names one holding a whole number of at least 1 where it would state a size -
  `"dimensions": ["PRESSURE_CELLS"]` - so that size lives in one place,
  the generated c declares the array by the name, and the a2l records it as a
  `SYSTEM_CONSTANT`
  ([documentation](https://sauci.github.io/ddd/latest/file_formats/constants.html));
* a **rasters** file declares the DAQ events a target's XCP configuration offers - a short
  name (eight characters at most), an event channel number and, optionally, a cyclic period -
  and a definition or its producing component names the one a measurement is updated in, so
  the generated a2l preselects the right event for a calibration tool
  ([documentation](https://sauci.github.io/ddd/latest/file_formats/rasters.html)).

Types and constants have a second home: the component that publishes them may declare them
inside its own description, with entries exactly as the standalone files write them, and the
standalone files remain the home of entries shared between components.  Units, sections and
rasters are project wide vocabularies and stay in files of their own.

[examples/structures](https://github.com/Sauci/ddd/tree/master/examples/structures) is a ready to run project declaring and consuming
structured types, and [examples/vocabulary](https://github.com/Sauci/ddd/tree/master/examples/vocabulary) is one that pins its unit
spellings, places its objects into declared memory sections, measures some of them on
declared rasters and dimensions its arrays by declared constants - one embedded in the pump
component, one shared in a standalone file; both projects check clean.

### Plugins

What is true of one project and of no other - a storage key, a layout version, a tag another
tool reads - lives in a **plugin**: a python module the project names under `plugins`, which
owns an `extensions` block on a definition and on the project, validates it with a pydantic
model of its own, and contributes checks (`-W layout/duplicate-key=warning` targets one),
comparison rules and an artefact (`ddd generate layout`). DDD carries the block into the
dictionary and never interprets it. The api is documented at
<https://sauci.github.io/ddd/latest/plugins.html>; [examples/plugins/ddd_layout.py](https://github.com/Sauci/ddd/blob/master/examples/plugins/ddd_layout.py)
is a worked example and [examples/layout](https://github.com/Sauci/ddd/tree/master/examples/layout) a project that names it.

Naming a plugin runs its module: every command over a project imports each plugin the
project names, as `ddd gui` and `ddd lsp` do, so a repository's plugins are its python
running on your machine.  `--no-plugins` on `check`, `list`, `dump`, `sources`, `compare`
and `lsp` imports none of them and reports each as `plugin-skipped`.

## Consistency checks

`ddd checks` lists all of them.  Every check has an identifier and a default severity that
can be changed with `-W check=error|warning|info|ignore`; `--strict` turns all warnings into
errors.  Eight of them cannot be relaxed, because a file that cannot be read has nothing
further to say, or because a project cannot be interpreted without the plugins it names:
`file-not-found`, `json-syntax`, `file-kind`, `schema`, `include-cycle`, `include-depth`,
`plugin-not-found` and `plugin-invalid`.  `ddd checks` marks them `(fixed)`, marks a check
that needs every component of the project - the ones `--standalone` holds back - `(project)`,
and one that grades a delivery comparison rather than a project `(comparison)`; `--format json`
carries the same three as `overridable`, `needs_every_component` and `comparison`.

| severity | check | reported when |
| --- | --- | --- |
| error | `multiple-producers` | a variable is written by more than one component |
| error | `missing-producer` | an input is written by nobody |
| error | `local-conflict` | a component local variable is used by another component |
| error | `definition-mismatch` | components disagree on kind, datatype, unit, scaling, shape, volatility, limits or axes.  Limits are compared only where both sides state them: a consumer that leaves them out defers to the producer; `volatile` is not relaxed that way, since every declaration states it and there is no silence to interpret |
| error | `duplicate-declaration` | a component declares the same variable twice |
| error | `duplicate-component` | two files use the same component name |
| error | `duplicate-type` | two files declare the same type name, whichever of the three kinds it is: structure, scalar type or external type |
| error | `duplicate-unit` | a unit is declared more than once, in one file or across files |
| error | `duplicate-section` | a memory section is declared more than once, in one file or across files |
| error | `duplicate-constant` | a constant is declared more than once, in one file or across files |
| error | `duplicate-raster` | a measurement raster is declared more than once, in one file or across files |
| error | `duplicate-id` | two data objects of one project carry the same id |
| error | `duplicate-event` | two measurement rasters claim the same event channel number |
| error | `unknown-type` | a typename names no type any file declares |
| error | `unknown-unit` | a unit is not in the vocabulary the project declares |
| error | `unknown-section` | a definition names a memory section no file declares |
| error | `unknown-constant` | a shape names a constant no file declares |
| error | `dimension-value` | a shape names a constant whose value is no array length |
| error | `unknown-raster` | a definition or a component names a measurement raster no file declares |
| error | `section-access` | a measurement is placed in a section the software cannot write, or shares a read-write one with calibration data, which the example templates define const |
| error | `type-kind` | a declared type is used where its shape does not fit |
| error | `type-cycle` | structures nest each other, so neither has a size |
| error | `enum-conflict` | one enum name, two different sets of enumerators |
| error | `init-invalid` | an initial value or enumerator does not fit the datatype or the shape - `true` on a number and `1.0` on a `boolean` among them - or the points of an axis do not rise |
| error | `point-counts-unrepresentable` | a table stores its point counts in a datatype that cannot hold them |
| error | `unknown-reference` | a curve, map or axis refers to an object nobody declares |
| error | `reference-kind` | a reference points at an object of the wrong kind |
| error | `reserved-identifier` | a name is a c keyword, one of the names `<stdint.h>` or `<stdbool.h>` declares or brings in (`<stddef.h>`'s `size_t` among them), or one C11 7.1.3 reserves where it is written: one starting with two underscores, or with one underscore and a capital letter, anywhere, and at file scope - a variable, a structure, an enum, an enumerator, a constant - one starting with an underscore, or a name of the C library such as `time` or `log`, which a source including its header beside a generated one meets declared twice; or a name holding a double underscore, which DDD keeps for the names it generates, a rule of its own and not c's; an external type's name only as a keyword |
| error | `a2l-keyword` | a name reaching the a2l, as an identifier or a part of one, is a keyword or an enumeration value of ASAP2 1.6.1 (`MAP`, `VALUE`, `IDENTICAL`, `ROOT` and `MODULE` among them) |
| error | `name-collision` | two generated names would be the same c identifier or the same header, a scalar type is named like a variable or a constant, a component's header is a header of the C library or an external type's, or a name is one Windows keeps for a device |
| error | `consumer-storage` | an `input` declaration states `init` or `section`, which only the producing component decides |
| error | `consumer-raster` | an input declaration states a measurement raster only the producer decides |
| error | `consumer-identity` | an `input` declaration states an `id`, which only the producing component decides |
| error | `consumer-extension` | an `input` declaration states a plugin's `extensions` block, which only the producer decides |
| error | `raster-kind` | a raster is stated on a calibration object, which no daq list carries |
| error | `file-extension` | a description file is not named `*.ddd.json` |
| error | `include-cycle`, `include-depth`, `file-not-found`, `file-kind`, `json-syntax`, `schema`, `plugin-not-found`, `plugin-invalid` | the file tree cannot be read, or nests deeper than the 64 levels of includes DDD follows; these eight cannot be relaxed |
| error | `include-empty` | an include pattern matches no file; relaxable, unlike the eight above |
| error | `unknown-extension` | an `extensions` block names a plugin the project does not load |
| error | `plugin-changed` | filed by `ddd gui` alone: a plugin named by its path changed since the server imported it, so the server runs the old code until it is restarted |
| warning | `plugin-skipped` | a project names a plugin that `--no-plugins` kept from running, so its checks did not run and its blocks were not validated |
| warning | `storage-mismatch` | components disagree on how the a2l shows the object; the producer wins |
| warning | `section-alignment` | an object needs stricter alignment than its section guarantees |
| warning | `condition-mismatch` | declarations of one variable, or an object and what it refers to, use different conditions |
| warning | `unused-output` | an output nobody declares as input |
| warning | `limits-out-of-range` | limits exceed what the datatype can represent |
| warning | `init-outside-limits` | an initial value reads, through its conversion, outside the limits stated for its object, or, where none are, outside the span of its enumeration |
| warning | `enum-duplicate-value` | two enumerators share a value |
| warning | `name-similar` | two variables differ only in upper/lower case |
| warning | `a2l-unrepresentable` | an object needs more dimensions than the generated a2l version has, or a size past 65,535 for a `MATRIX_DIM`, `NUMBER` or `MaxAxisPoints`, or the a2l carries a string past 255 characters, an identifier past 1024 or a part of one past 128 (an array index counted within it) |
| warning | `reference-left-out` | a curve or map is left out of the a2l with its axis, which the build left out, while the build holds it |
| warning | `input-mismatch` | an axis and the measurement its `input` names state different units |
| warning | `point-counts-mismatch` | a curve or map and one of its axes store their point counts differently |
| warning | `address-missing` | an object in the a2l gets no address from the address map or the image the run was given |
| warning | `elf-mismatch` | the image the a2l takes its addresses from holds a variable with another size, encoding, qualifiers or shape than its description states, or describes it in two ways |
| info | `byte-order-defaulted` | the a2l is written with neither `--byte-order` nor `--image`, so its byte order is a default rather than a choice |
| info | `image-load-relative` | the image the a2l takes its addresses from is position independent, so they are offsets from where it loads |
| info | `condition-left-out` | the build holds nothing of an object stating a condition (the image defines neither a variable nor a symbol of its name, the map names none of it), and the a2l leaves it out |
| info | `empty-component` | a component declares no variable |
| info | `empty-vocabulary` | a types, units, constants, sections or rasters file declares nothing |
| info | `incomplete-project` | a variable is missing from the dictionary and the finding that says why is silenced |
| info | `missing-id` | a producing declaration or instance states no `id` |
| info | `presentation-ignored` | an `input` declaration states an a2l `format` or `display_identifier` that its producer leaves unstated, which the a2l does not use |

When components disagree, the declaration of the **producing** component is the reference:
its definition is the one that gets generated, and the diagnostics point at the deviating
consumer.

## Comparing two deliveries

`ddd check` answers "do these components fit together". A different question is "can this
delivery replace the one already out there", and that one cannot be answered from the
sources alone: the previous delivery has moved on. So archive its dictionary next to the
binary, and compare against it later:

```bash
ddd dump project.ddd.json > baseline.json     # at release time
ddd compare baseline.json project.ddd.json    # later, for the next delivery
ddd compare baseline.json project.ddd.json --renames renames.json   # ...and list what moved
ddd check project.ddd.json --baseline baseline.json   # both questions, one exit code
```

`--renames` writes the old-to-new name pairs of the comparison - each object's `id` (a member
of a renamed structure under the instance's id followed by its access path below it,
`abcdefghjkmn.latest` or `abcdefghjkmn[2].raw`), its old
name and its new name - to a json file, so a migration tool can update the calibration
datasets, recordings, test scripts and requirement documents that key on the old spelling
without having to parse the findings above.

Either side may be an archived dictionary or a project description, so nothing has to be
staged into a temporary file. The comparison is **directional** - can the candidate stand in
for the baseline - and graded, because the changes are not equally bad:

| severity | check | reported when |
| --- | --- | --- |
| error | `removed-object` | an object is gone and a component read it, or an output of a component read alone, whose readers the run was not shown |
| error | `changed-interface` | kind, datatype, unit, scaling, shape, axes, locality or where a table keeps its point counts changed, or the value of a constant, or the layout a released structure fixed: a bitfield's width, the type a structured variable names, or the members of that structure in order, each with what it holds and its dimensions, nested and external ones included, an external one by its header too, save a member added at the end of it when the variable is no array, or volatile turned on for an object a component reads or an output of a component read alone |
| error | `renamed-read-object` | an object of the baseline that a component read, or an output of a component read alone, is offered under a different name, so a reader compiled against the baseline looks for a spelling that is gone; its `id` is what says so. A `-W renamed-object` relaxation does not reach it |
| error | `narrowed-condition` | the preprocessor condition of an object a component reads, or of any output of a component read alone, was added or replaced, so a reader compiled against the baseline does not link in a build where the new condition is false. A `-W changed-condition` relaxation does not reach it |
| error | `removed-constant` | a constant of the baseline is gone, so a reader that uses its macro no longer builds |
| error | `reused-name` | a name of the baseline now names a different object |
| warning | `renamed-object` | an object of the baseline is offered under a different name and no component read it; its `id` is what says so |
| warning | `removed-unused-object` | an object is gone that no component read |
| warning | `changed-storage` | the initial value, `volatile`, the memory `section` or the measurement `raster` of an object changed, or the event or cycle of a raster; volatile turned on for an object a component reads or an output of a component read alone is changed-interface instead; on calibration data the volatility also decides whether a tool can still change the value in a running target, the section says which memory the object ends up in, and the raster which event a measuring tool receives it in. An initial value compares as the bytes it produces, and on a structured variable the three are the variable's own and reported at it once |
| warning | `narrowed-limits` | the limits got tighter, so calibrated data may no longer fit; on a measurement a component reads, or on an output measurement of a component read alone, it is widened-limits or narrowed-read-limits instead |
| warning | `widened-limits` | the limits of a measurement a component reads, or of an output measurement of a component read alone, got wider, so a reader sized for the baseline's range may meet a value it was not written for |
| warning | `changed-owner` | another component produces it now |
| warning | `changed-condition` | the preprocessor condition changed; one added or replaced on an object a component reads, or on an output of a component read alone, is narrowed-condition instead |
| warning | `changed-a2l` | the a2l entry changed |
| warning | `project-mismatch` | the two sides name different projects, so the baseline may be the wrong file |
| warning | `missing-plugin` | a compared dictionary records a plugin that is not among the candidate's, so that plugin's comparison rules did not run; none is filed while the candidate's read skipped a plugin |
| info | `added-object` | the candidate declares something new |
| info | `added-constant` | the candidate declares a constant the baseline did not |
| info | `narrowed-read-limits` | the limits of a measurement a component reads, or of an output measurement of a component read alone, got tighter: a reader still gets values inside the range it was written for |
| info | `removed-input` | an input of a component read alone is gone: the component stops reading it, which harms nobody |

[examples/pressure](https://github.com/Sauci/ddd/tree/master/examples/pressure) ships the three deliveries of the documentation's worked
example - the release that went out, a working tree with five changes to it and an older tree -
so `ddd compare examples/pressure/release/pressure.ddd.json examples/pressure/work/pressure.ddd.json`
can be tried from a checkout; the
[documentation](https://sauci.github.io/ddd/latest/comparing_deliveries.html) walks through
what it reports.

Three details worth knowing. **A limit is graded by the direction the data flows.** On calibration
data widening is silent - every value the baseline allowed still fits - while narrowing it is a
warning; on a measurement a component reads it is the other way round, because its limits are
what it states for its readers, and widening it is a warning while narrowing it is an information.
And when the interface already changed, the
limits that follow from it are not reported separately, so the cause is not buried
under its own symptom. A rescaled conversion is an **error**, because that is the failure
which compiles, links, runs, and reports every value wrong by a constant factor. And
`reused-name` is an error for the same reason - a calibration dataset or a recorded
measurement keyed by that spelling binds to the new object exactly as readily as to the old
one - but a project that reuses names deliberately can relax it with `-W reused-name=warning`.

The two questions stay separate on purpose: a project can be internally consistent and still
not be a valid replacement, and the other way round. `ddd compare` on a project description
reports both.

## Generated files

**The c templates belong to the project.** What the generated sources look like - the comment
convention, the banner, the include guards, whether a variable is commented at all - is a
house style that does not follow from the data, so DDD renders jinja2 templates the project
supplies and `--template-dir` is required.  `ddd templates-dir` prints a working set to copy
and adapt; nothing falls back to it.

The templates also decide what the files are *called*, which is why there is no prefix
option: every `*.jinja2` in the directory renders to a file named like it without that
extension, a name starting with `_` is a helper that renders nothing on its own, and a name
containing `{component}` renders once per component.  Renaming a template renames its output.

With the example templates, `ddd generate all -o DIR -t DIR` writes - and rewrites only what
actually changed, so unchanged output does not trigger a rebuild.  A run owns the directory
it writes into: it records its own files in `.ddd-manifest.json` beside them, with a digest of
what it wrote, and removes, on the next run, those it no longer writes - a component that leaves
the project takes its header with it, and nothing the tool did not write is ever touched, nor a
recorded file that no longer holds the bytes recorded for it, or cannot be read, which a note
names instead.

| file | from | content |
| --- | --- | --- |
| `ddd_types.h` | `ddd_types.h.jinja2` | `<stdint.h>`/`<stdbool.h>`, the headers declaring the external types in use, one `#define` per declared constant, one `typedef enum` per enum conversion and one `typedef struct` per declared structure |
| `ddd_globals.h` | `ddd_globals.h.jinja2` | `extern` declaration of every variable, for `ddd_globals.c` only |
| `ddd_globals.c` | `ddd_globals.c.jinja2` | the single definition of every global variable, grouped by owner |
| `<Component>.h` | `{component}.h.jinja2` | the interface of one component: nothing else is visible |
| `<Project>.a2l` | built in | the calibration description |

The a2l is the exception: its structure is dictated by ASAM MCD-2 MC rather than by a project,
and a malformed one is refused by the calibration tool, so that generator stays inside DDD.

```c
/* ddd_globals.c, as the example templates render it */
/** Measurement used as the input quantity of AxisA [Hz] */
DDD_RETAIN volatile uint16_t ValueE = 0U;
/** Signed measurement with a fixed point conversion [degC] */
DDD_RETAIN int16_t ValueF = -400;
#if defined(FEATURE_X)
/** Measurement that only exists when FEATURE_X is defined [V] */
DDD_RETAIN uint16_t ValueG = 1000U;
#endif /* defined(FEATURE_X) */
```

How that reads is the *example* templates' choice, not DDD's: a project that wants a
different comment convention, a different banner, or no comments at all, says so in its own
copy.  The `DDD_RETAIN` before each definition is theirs too, a macro the file defines empty
unless the build defines it first, which a build linking with `--gc-sections` on ELF does so
that the linker keeps what no code references.

```c
/* UserInterface.h - only what UserInterface declared */
/* inputs - produced elsewhere, UserInterface may only read them */
/** Measurement used as the input quantity of AxisA [Hz] */
extern volatile uint16_t ValueE;  /* produced by Controller */
#define ValueE__FACTOR (0.25)
#define ValueE__OFFSET (0.0)
/** Signed measurement with a fixed point conversion [degC] */
extern int16_t ValueF;  /* produced by Controller */
#define ValueF__FACTOR (0.1)
#define ValueF__OFFSET (0.0)
```

Access rules are enforced by visibility: a component includes its own header, and that
header declares only what the component declared.  The enforcement is the include path -
`ddd_globals.h` sits next to the component headers and declares everything, and only asks
in a comment not to be included; the cmake integration is what makes the path narrow in
practice.  An input is declared as its producer defines it: a header that declared it `const`
while the definition is not would leave two declarations that c leaves undefined, so a write to
a foreign variable is a matter for review.  (`--const-inputs`, `CONST_INPUTS` and the template
pieces that served them were removed in 0.12.0 and are refused with that reason; delete them.)

The artefact is part of the command: `ddd generate c` renders the c sources alone,
`ddd generate a2l` writes the a2l alone - no c, no template directory; the second run of a
build, once the linker has decided the addresses - and `ddd generate all` produces both, and
the artefact of every plugin the project names that provides one, in one run.  `all` alone
takes `--without c` or `--without a2l`, repeatable, which leaves that built-in artefact out of
the run and produces everything else, the plugins' artefacts included; naming `c` instead
produces no plugin artefact at all, so a project that names a plugin and used to spell
`ddd generate c` wants `ddd generate all --without a2l`.  Each artefact takes only its own
options, and subtracting an artefact takes its options with it, so `--without a2l` beside an
`--address-map` is refused rather than quietly ignored.  Useful ones: `--dry-run` (reports
what would be written and exits `0` either way, so it is not a staleness gate on its own),
`--force` (generate despite the errors of the analysis - the files are written using the
producing component's definition, but the command still reports every finding and still exits
`1`; a file that cannot be read or does not fit its format leaves no dictionary, and nothing to
write),
`--byte-order big`, `--address-map addresses.json`, `--image firmware.elf` (the a2l's
addresses read out of the linked image, below), `--a2l-module-fragment module.a2l` (a project's
text at the head of the a2l's `MODULE`, below).

## A2L support

The a2l file is ASAP2 1.6.1 and contains a `MEASUREMENT` per measurement, a `CHARACTERISTIC`
per parameter, value block, curve and map, an `AXIS_PTS` per axis, the `RECORD_LAYOUT`s they
deposit into, `COMPU_METHOD`s shared between objects with the same conversion, unit and
display format, a `COMPU_VTAB` per enum and one `GROUP` per component that exports anything.

* a linear conversion becomes `RAT_FUNC` with `COEFFS 0 1 -offset 0 0 factor`, which is the
  a2l way of writing `raw = (physical - offset) / factor`
* an identity conversion without unit uses `NO_COMPU_METHOD`
* a value block under a string conversion becomes a `CHARACTERISTIC` of type `ASCII` with a
  `NUMBER`; a string measurement stays the byte array it is, with an `ANNOTATION` saying so,
  because the format has no string measurement
* a measurement or a value block with dimensions gets a `MATRIX_DIM`, listing the fastest
  running index **first** - the reverse of the c declaration, so `uint8_t T[2][3]` becomes
  `MATRIX_DIM 3 2 1`.  A curve and a map carry none: their shape is already given by the
  point counts of the axes they refer to
* a curve or map points at its axes with an `AXIS_DESCR` of attribute `COM_AXIS` plus an
  `AXIS_PTS_REF`; an axis referenced this way is always exported, because a dangling
  `AXIS_PTS_REF` would make the file invalid
* the address of an object is `0x00000000` unless the linked image or an address map gives
  it (`ECU_ADDRESS` is simply the keyword the format uses), and a file written with neither -
  or with a map that has no entry - says so on the line under its `ASAP2_VERSION`;
  `SYMBOL_LINK` is always emitted, so a2l address patchers can fill them in after linking; with
  `--image` a structure member's names the variable's linker symbol and the member's offset from
  it, and before the link, or with a map, it names the member's path at offset 0, which no
  linker map can answer.
  `--image firmware.elf` reads every address out of the linked ELF image's DWARF - an object
  by its name, a structure member by its access path - and takes the image's byte order; a
  symbol the image cannot place keeps address 0 and is reported, its reason a note - unless
  its object states a condition and the image defines none of it, which the a2l then leaves
  out - and in
  cmake `ADDRESSES_FROM_IMAGE` makes the a2l one step after the link.  `--address-map` serves
  an image without debug information, and in cmake `ADDRESS_MAP` makes the a2l the same step,
  reading the map.
  The map is a flat json object of symbol to address, decimal or hexadecimal, produced from
  the linker output after the link; a symbol that is not in it keeps address 0 (a conditional
  object not in it is left out), and
  an address outside `0` .. `0xFFFFFFFF` is refused rather than written out malformed:

  ```json
  { "ValueE": "0x20000100", "AxisA": "0x08004000", "Kp": 134234128 }
  ```

* a2l has no notion of preprocessor conditions, so a conditional variable is exported with a
  comment stating the condition
* `"a2l": {"export": false}` keeps a variable out of the file
* what the file cannot state itself - the `A2ML` that describes an `IF_DATA`, a module level
  `IF_DATA`, an `EPK`, a `MEMORY_SEGMENT` - is a text file of the project's, which
  `--a2l-module-fragment FILE` (cmake `A2L_MODULE_FRAGMENT`) pastes unchanged at the head of the
  `MODULE`; where the project declares a named constant, DDD writes the one `MOD_PAR` the module
  may hold, so a fragment holding another is refused

## Command line

| command | purpose |
| --- | --- |
| `ddd check FILE` | run all checks, exit 1 on errors; `--baseline` also compares, `--standalone` checks a component alone |
| `ddd compare BASELINE CANDIDATE` | report whether one delivery can replace another; `--plugin` loads the plugins of an archived candidate |
| `ddd generate all\|c\|a2l\|<plugin> FILE -o DIR` | check and generate; `--dictionary FILE` also writes the resolved dictionary, in the same write as the artefacts; `--image ELF` reads the a2l's addresses out of the linked image; `--a2l-module-fragment FILE` pastes a file at the head of the a2l's `MODULE` |
| `ddd list FILE` | table (or `--format json`) of variables, producers and consumers; `--standalone` lists a component alone |
| `ddd dump FILE [-o FILE]` | print the resolved dictionary, the contract the backends consume; `-o` writes it into a file, left untouched when its content would not change; `--standalone` dumps a component alone |
| `ddd id --assign FILE...` | write an identity into every producing declaration that has none; a pattern the shell leaves unexpanded is expanded by the command, as `cmd` and PowerShell leave one |
| `ddd schema component\|constants\|dictionary\|project\|rasters\|sections\|types\|units\|all` | json schema of the file formats and of the contract; `all` writes them into a directory; `--plugin` closes the extension blocks over the named plugins' models |
| `ddd sources FILE` | list every file the project is built out of - the descriptions and the plugin modules - for a build system |
| `ddd artefacts [FILE]` | list the artefacts `generate` accepts: `c`, `a2l`, and each plugin of the project that provides one |
| `ddd build-info FILE -o FILE` | record which project a build runs DDD on and with which severities, for the language server and `ddd gui` |
| `ddd lsp` | run the language server, reporting the checks in the editor while a file is written |
| `ddd gui [PROJECT]` | preview: a browser interface over one project's description files, on this computer by default; a change is written into the files in their own layout and checked the way `ddd check` checks it |
| `ddd checks` | list the checks and their default severity, marking the ones that cannot be relaxed `(fixed)`, need every component of a project `(project)` or grade a delivery comparison `(comparison)`; `--plugin` lists a plugin's checks after the built-in ones |
| `ddd cmake-dir` | print the directory holding the cmake integration module |
| `ddd templates-dir` | print the directory holding the example c templates, to copy into a project |
| `ddd tool from-elf IMAGE SYMBOL...` | print the declarations of C variables a linked ELF image's DWARF describes, checked by DDD itself; `--component NAME` prints a component file with the types its structures need |

`FILE` may be a project or a single component file, which makes it possible to check, list
or dump a component on its own before integrating it - add `--standalone` in that case, which
holds back the checks that need the components the file does not contain.

`--format json` prints machine readable diagnostics for a ci job. It is available on every
command that produces findings - `check`, `compare`, `generate`, `list`, `dump`, `sources`,
`artefacts`, `checks` and `tool`. The rest have nothing to format: `ddd schema` and
`ddd build-info` emit json already, `ddd lsp` speaks json-rpc on its own, `ddd cmake-dir` and
`ddd templates-dir` print a single path, and `ddd id --assign` reports which files it could
not read or write and one total of ids written across all of them, not a list of findings.
`ddd dump` is the one command whose stdout is *itself* the payload, so there the diagnostics
go to stderr and `--format` chooses how they are written; `ddd dump project.ddd.json >
baseline.json` works in either format, and `ddd dump project.ddd.json -o baseline.json` writes
the same text without the shell in between - the same bytes on every platform, stdout left
empty.

Exit codes: `0` clean, `1` findings, `2` wrong usage.  `1` means at least one finding was
reported **as an error**: a run with only warnings exits `0`, which is what `--strict` is
for.

In the text format the findings, the summary and the verdict line all go to **stderr**, so
that `ddd dump > baseline.json` and `ddd list | ...` carry only the payload.  With
`--format json` the report is the payload and goes to stdout.

## CMake integration

[cmake/Ddd.cmake](https://github.com/Sauci/ddd/blob/master/cmake/Ddd.cmake) turns the whole workflow into two calls.  A component
registers its description on its own target, and the image collects the descriptions of the
components it links:

```cmake
list(APPEND CMAKE_MODULE_PATH "/path/to/ddd/cmake")   # `ddd cmake-dir` prints it
include(Ddd)

add_library(sensor_hub STATIC sensor_hub.c)
ddd_add_component(sensor_hub JSON sensor_hub.ddd.json)

add_library(controller STATIC controller.c)
target_link_libraries(controller PRIVATE sensor_hub)
ddd_add_component(controller JSON controller.ddd.json)

add_executable(firmware.elf main.c)
target_link_libraries(firmware.elf PRIVATE controller)
ddd_generate(firmware.elf NAME DemoDevice TEMPLATE_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}/templates")
```

`sensor_hub.c` then simply writes `#include "SensorHub.h"` - the header DDD generated for
that component, and the one it is meant to include.  What the build hands it is the output
directory, which holds the headers of every component of *this image* and no others, so the
isolation is a convention a reviewer can see broken rather than one the compiler enforces.
A complete, buildable example is in [examples/cmake/](https://github.com/Sauci/ddd/tree/master/examples/cmake).

**Collection follows the link graph.**  The descriptions travel as a transitive usage
requirement (`TRANSITIVE_LINK_PROPERTIES`, hence CMake **3.30**), so an image gets exactly
the components it links: an image linking only `sensor_hub` gets `SensorHub.h` and an a2l
with SensorHub's variables, and `controller` does not appear at all.  A project that would
rather keep a hand-written project description can pass `PROJECT <file>` instead, which
needs no 3.30 and no `ddd_add_component`.

`ddd_generate` creates three helper targets, named after the image without its extension:

| target | what it is |
| --- | --- |
| `firmware_ddd_generation` | runs the generator |
| `firmware_ddd_headers` | interface library carrying the include directory, and the compile usage of the registered components; linked into every registered component |
| `firmware_ddd_globals` | object library compiling every generated definition file, linked into the image; links `firmware_ddd_headers` for that compile usage |

plus `firmware_ddd_check` to run the consistency check on its own in ci, `firmware_ddd_list`
to print the table of the image's variables, `firmware_ddd_a2l` - with `ADDRESSES_FROM_IMAGE`
or `ADDRESS_MAP`, built by default - to write the a2l once the image is linked (a build that
names its targets does not build it, and leaves the a2l of the last build that did, or none on a
first build), and one
`<target>.ddd` per component that checks a single component before it is integrated.  The
path of the generated a2l is available as the `DDD_A2L` property of the image, and that of
`<project name>.dictionary.json` - the resolved dictionary the generation writes beside the
artefacts, under the name the a2l takes,
in the same write as them (`ddd generate --dictionary`) - as its `DDD_DICTIONARY` property.

In the collected mode `firmware_ddd_headers` carries more than the include directory: the
interface include directories, compile definitions and compile options of every registered
component travel with it, so that a header an external type names is found *and read the way
the component declaring it reads it*.  Linking that one target is therefore all a consumer
has to do.  The other side of the bargain is that every registered component then compiles
under the union of those flags, including ones it does not link itself - `ddd_types.h` holds
the external includes of the whole project and every component header includes it, so all of
them have to read those headers alike.

A `ddd-build.json` is written into the output directory at configure time as well.  It names
the project description this image is generated from and the severity policy it is generated
under - the two things no `*.ddd.json` records, since without `PROJECT` the project
description is collected out of the link graph and does not exist in the source tree at all.
Nothing in the build reads it; it is there so that the language server and `ddd gui` can
report what the build reports.  For a description handed to the module as `PROJECT` it says
so as well, `"origin": "given"`, and is stamped format 2: `ddd gui` edits such a project, and
refuses to write into any other, a collected description being written again at every
configure.

Options: `PROJECT`, `NAME`, `OUTPUT_DIRECTORY`, `TEMPLATE_DIRECTORY`, `SCHEMA_DIRECTORY`,
`PLUGINS` (the collected project's plugins, written into the generated description and closing
the schemas), `ADDRESS_MAP` and `ADDRESSES_FROM_IMAGE` (the a2l written after the link, its
addresses read out of the map a step of the project's extracts, or out of the linked image),
`BYTE_ORDER`, `A2L_MODULE_FRAGMENT` (a file of the project's own pasted at the head of the a2l's
`MODULE`), `SEVERITY`, `LINK_LIBRARIES`, `DEPENDS`, `NO_A2L`, `NO_DICTIONARY`, `STRICT` and
`NO_PROPAGATE_HEADERS`.  The last one matters for a project building **several** images from
the same components: their generated headers differ, so two automatic sets would leave an
include order to decide which set a component compiles against.  DDD refuses that rather than
letting the order decide it - the second `ddd_generate` stops the configure step.  Such a
project gives `NO_PROPAGATE_HEADERS` to **both** calls and links the wanted
`<stem>_ddd_headers` into each component explicitly - the helper targets are named after the
image without its extension, so `firmware.elf` gives `firmware_ddd_headers`.  Opting out of
only one of the two leaves the same ambiguity in place, because the automatic set still
reaches every registered component rather than only the ones that image links.

The declared outputs are derived from the template names, the a2l and the dictionary; the files of a
`{component}` template are declared as byproducts, one for each component of the image - each
one it links, or with `PROJECT` each one the project names - under the names the module reads
out of the descriptions when the build is configured.  A link made behind `$<CONFIG:...>`
alone is read for the `CMAKE_BUILD_TYPE` the build is configured with, as CMake reads it; a link
behind any other generator expression cannot be evaluated then, so every component it names is
declared, whatever the expression comes to.  Under a Makefile generator, since make
looks at no file again once a step has run, a stamp is the step's one output, and each shared
file a rule of its own depending on `firmware_ddd_generation` - on `firmware_ddd_a2l` for the
a2l written after the link, which `ADDRESSES_FROM_IMAGE` or `ADDRESS_MAP` give - so that a step
reading the dictionary or the a2l by its path, in the directory calling `ddd_generate`, runs
after the step that writes it.  A `{component}` header, or a file read from another directory,
is read after depending on `firmware_ddd_generation` instead - which, for the a2l written after
the link, is the a2l of the build before, `firmware_ddd_a2l` being the target to depend on.  So
the build after a description change recompiles exactly the components whose header changed,
and in the collected mode a component renamed in its description needs a reconfigure, until
which, under Ninja, a change of its header reaches the components reading it a build late.
Consumers find the headers through `firmware_ddd_headers`, which carries their include
directory.

Beside the module, this repository publishes a [pre-commit](https://pre-commit.com) hook,
`ddd-id`, which runs `ddd id --assign` over the staged `*.ddd.json` files so that no object
reaches a commit without an identity.  It is a `language: python` hook and ddd needs Python
3.12 or newer, so a machine whose default `python3` is older needs a `language_version` in its
own hook entry
([documentation](https://sauci.github.io/ddd/latest/build_integration.html)).

## Compiling the generated code (docker / WSL)

The generated c code is only worth something if a compiler accepts it, so the repository
ships a small linux image that does exactly that.  Run it from a WSL shell, where docker
speaks linux containers:

```bash
wsl -d Ubuntu
cd /mnt/c/path/to/ddd        # the working tree, seen from inside WSL

docker compose build
docker compose run --rm check            # ddd check on the demo project
docker compose run --rm generate         # ddd generate on the demo project, into build/gen
docker compose run --rm compile          # generate + compile + link + verify
docker compose run --rm cmake            # build examples/cmake through cmake/Ddd.cmake
docker compose run --rm test             # pytest with the coverage gate
docker compose run --rm coverage         # same, plus an html report
docker compose run --rm lint             # ruff + mypy
docker compose run --rm docs             # the html documentation, into build/docs/html
docker compose run --rm shell            # an interactive shell in the image
docker compose run --rm ddd ddd list examples/demo/demo.ddd.json
docker compose up gui                    # ddd gui on the demo: open the address it prints
docker compose run --rm gui-screenshots  # the gui's stories, photographed and compared
```

The image serves `ddd gui` too. A stage of its own compiles the pages, so the image carries
them and holds no Node.js.

`docker compose up gui` serves the demo project; open the address it prints in a browser on the
host. With the engine inside WSL, Windows reaches it through WSL's localhost forwarding, which
is on by default. `up` rather than `run --rm`, because `run` does not publish the port.

The `gui` service runs the image's own code and pages, so `up` builds the image first, from
the cache when nothing changed: an image built earlier would serve what it was built from. The
project files it serves are the working tree's, though: an edit made in the browser is
written into your checkout, and the file keeps its owner and permissions although every
service runs as root.

It listens on every interface of the container and publishes port 8123 on the host's loopback
only, with the same number on both sides: `ddd gui` checks that each request names the port it
listens on, and refuses any other.

The other services run the working tree rather than the image's install, so `ddd gui` started
from one of them serves whatever pages the checkout itself compiled.

`compile` runs [docker/compile.sh](https://github.com/Sauci/ddd/blob/master/docker/compile.sh), which

1. generates the demo project into `build/gen`,
2. writes one translation unit per generated header that includes it **twice**, proving
   that every header is self contained and that its include guard works,
3. compiles everything with
   `-std=c11 -Wall -Wextra -Wpedantic -Werror -Wconversion -Wshadow -Wcast-qual -Wstrict-prototypes`,
4. links all objects into one binary, which is where a duplicated definition or a
   declaration without a definition would show up, and
5. compares `nm` against `ddd dump --format json` so that every variable DDD promised is
   defined exactly once and nothing else is ([docker/verify_symbols.py](https://github.com/Sauci/ddd/blob/master/docker/verify_symbols.py)).

Steps 2 to 5 run twice, once plain and once with `-DFEATURE_X`, so the conditional
declarations are covered in both states:

```text
== symbols   [base]
22 of 23 declared variables are defined
  conditional, absent : ValueG
== symbols   [defines]
23 of 23 declared variables are defined
  conditional, present: ValueG
```

Point it at your own project with
`docker compose run --rm compile ddd-compile path/to/project.ddd.json build/mine`, and use the
`CDEFS`, `GENFLAGS`, `TEMPLATES`, `CFLAGS`, `CC` and `INCLUDES` environment variables to change
the defines, the `ddd generate` flags, the c templates, the warning set, the compiler, and
where the headers of the project's external types are looked for on top of the nearest
`include` directory.  `TEMPLATES` defaults to the output of `ddd templates-dir`, which is what
makes the plain invocation work at all - the generator itself has no templates to fall back
on.

The working tree is bind mounted at `/work` and `PYTHONPATH=/work/src` shadows the copy
installed in the image, so code changes take effect without rebuilding.  The container runs
as root, so output under `build/` belongs to root when the mount is a real linux filesystem.

## Development

```bash
python -m pytest              # the suite, the coverage gate and the doc checks
python -m pytest --no-cov     # quicker, while working on a single test
python -m ruff check .
python -m ruff format .
python -m mypy
```

Coverage runs with every test run and **a gap fails the run**: `--cov-fail-under=100` over
statements *and* branches, configured in [pyproject.toml](https://github.com/Sauci/ddd/blob/master/pyproject.toml).  The reasoning is
that a line nobody executes is a line nobody has ever seen behave - and in a code generator,
an unexercised branch means an output nobody has ever looked at.  Two consequences worth
knowing:

* the gate is what found the dead code this project used to carry (unused properties on the
  analysis and contract types); the fix was deleting them, not writing tests for them,
* the paths that only a coverage run reaches - unreadable files, malformed json, relaxed
  severities, odd float literals - live together in
  [tests/test_edge_cases.py](https://github.com/Sauci/ddd/blob/master/tests/test_edge_cases.py).

Six more suites guard things a type checker cannot:
[tests/test_layers.py](https://github.com/Sauci/ddd/blob/master/tests/test_layers.py) walks every module's imports against a table of
layers, with a list of today's violations that only shrinks,
[tests/test_backends.py](https://github.com/Sauci/ddd/blob/master/tests/test_backends.py) keeps its own import rules and the ones that are not about imports,
[tests/test_cmake.py](https://github.com/Sauci/ddd/blob/master/tests/test_cmake.py) configures and builds the cmake module
over the examples with the `cmake` the development requirements install,
[tests/test_hardening.py](https://github.com/Sauci/ddd/blob/master/tests/test_hardening.py) holds one test per defect that
once reached a customer-facing artefact or verdict, and
[tests/test_documentation.py](https://github.com/Sauci/ddd/blob/master/tests/test_documentation.py) with
[tests/test_transcripts.py](https://github.com/Sauci/ddd/blob/master/tests/test_transcripts.py) hold the documentation to the tool:
every check, command, object kind and datatype is named where it should be, no link points at
a file that no longer exists, and every command a page runs over the examples prints what the
page shows.

`docker compose run --rm coverage` writes a browsable report to `build/htmlcov/index.html`.

### Layout

| layer | knows about | does not know about |
| --- | --- | --- |
| [models/](https://github.com/Sauci/ddd/tree/master/src/ddd/models) | the json file formats, storage sizes, value ranges | c, a2l, the loader |
| [loading.py](https://github.com/Sauci/ddd/blob/master/src/ddd/loading.py) | files, includes, globs | what the data means |
| [analysis.py](https://github.com/Sauci/ddd/blob/master/src/ddd/analysis.py) | ownership, agreement, references | any output format |
| [ir.py](https://github.com/Sauci/ddd/blob/master/src/ddd/ir.py) | **the contract**: the resolved dictionary | how it is rendered |
| [plugins.py](https://github.com/Sauci/ddd/blob/master/src/ddd/plugins.py) | the plugin api: the blocks, the hooks | the loader, the analysis, any backend |
| [backends/c/](https://github.com/Sauci/ddd/tree/master/src/ddd/backends/c) | `uint16_t`, literals, include guards, templates | a2l, the loader |
| [backends/a2l/](https://github.com/Sauci/ddd/tree/master/src/ddd/backends/a2l) | `UWORD`, compu methods, record layouts, templates | c, the loader |
| [toolbox/](https://github.com/Sauci/ddd/tree/master/src/ddd/toolbox) | turning what a project already has into descriptions, once | any output format |
| [elf.py](https://github.com/Sauci/ddd/blob/master/src/ddd/elf.py) | ELF images and their DWARF | every other `ddd` module |
| [addresses.py](https://github.com/Sauci/ddd/blob/master/src/ddd/addresses.py) | a build's addresses, and where an image places each symbol | any output format |
| the edit layer: [editing.py](https://github.com/Sauci/ddd/blob/master/src/ddd/editing.py), the plans, the read models | changing a description file as a person would, in its own layout | how an editor or a browser asks for a change, bar the language server's shared half, which it still imports |
| [lsp/](https://github.com/Sauci/ddd/tree/master/src/ddd/lsp) | the language server protocol, and what an editor underlines and offers | any output format, the browser interface |
| [gui/](https://github.com/Sauci/ddd/tree/master/src/ddd/gui) | `ddd gui`: the session, the requests the page makes, the web server | any output format; it still imports the language server's shared half |

The [developer documentation](https://sauci.github.io/ddd/latest/developer_documentation.html#layers)
holds the whole table, with each layer's modules and the layers it may import.

A backend is anything with a `name` and a `generate(dictionary, output_dir)` method
([backends/base.py](https://github.com/Sauci/ddd/blob/master/src/ddd/backends/base.py)); an output format DDD does not ship is a
[plugin](#plugins)'s backend, which touches nothing inside the tool, and a built-in one is a
package next to the two existing ones, registered as an artefact of `ddd generate`, as the
developer documentation describes.  `tests/test_layers.py` enforces the
layering by walking every module's imports against a table of layers; the imports that
break the table today are listed there, and the list only shrinks.

Diagnostics never raise: the loader and the analysis collect as many findings as possible in
one run.

## The specification

[SPEC.md](https://github.com/Sauci/ddd/blob/master/SPEC.md) is the authoritative contract: it states the file formats, the checks,
the command line and the generated artefacts this implementation is measured against, and
the test suite holds the two together.  Where this README summarises and the specification
binds, the specification wins.
