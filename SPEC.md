# DDD Specification

- [DDD Specification](#ddd-specification)
  - [1 Introduction](#1-introduction)
    - [1.1 Requirement words](#11-requirement-words)
    - [1.2 Interface specification](#12-interface-specification)
    - [1.3 Consistency check](#13-consistency-check)
    - [1.4 Source code generation](#14-source-code-generation)
    - [1.5 Calibration tool support](#15-calibration-tool-support)
    - [1.6 Position in the build process](#16-position-in-the-build-process)
  - [2 Concepts](#2-concepts)
    - [2.1 Scope](#21-scope)
  - [3 File formats](#3-file-formats)
    - [3.1 Project description](#31-project-description)
    - [3.2 Software component description](#32-software-component-description)
    - [3.3 Data object definition](#33-data-object-definition)
      - [3.3.1 One object, several declarations](#331-one-object-several-declarations)
        - [3.3.1.1 Interface](#3311-interface)
        - [3.3.1.2 Storage](#3312-storage)
        - [3.3.1.3 Presentation](#3313-presentation)
        - [3.3.1.4 Description and condition](#3314-description-and-condition)
      - [3.3.2 Naming a declared type](#332-naming-a-declared-type)
    - [3.4 Conversions](#34-conversions)
    - [3.5 Memory placement](#35-memory-placement)
    - [3.6 Build record](#36-build-record)
    - [3.7 Type description](#37-type-description)
    - [3.8 Unit vocabulary](#38-unit-vocabulary)
    - [3.9 Constant vocabulary](#39-constant-vocabulary)
    - [3.10 Measurement rasters](#310-measurement-rasters)
    - [3.11 Plugins](#311-plugins)
  - [4 Consistency checks](#4-consistency-checks)
    - [4.1 Comparing two deliveries](#41-comparing-two-deliveries)
  - [5 Generated artefacts](#5-generated-artefacts)
    - [5.1 C code](#51-c-code)
    - [5.2 A2L](#52-a2l)
    - [5.3 Data dictionary](#53-data-dictionary)
  - [6 Address information](#6-address-information)
  - [7 Tool interface](#7-tool-interface)
    - [7.1 Build system integration](#71-build-system-integration)
    - [7.2 Editor integration](#72-editor-integration)
    - [7.3 Toolbox](#73-toolbox)
    - [7.4 Browser interface](#74-browser-interface)

## 1 Introduction

The objective of DDD is to handle global data in the scope of an embedded software
development project. It **shall** support component based development methods, in which
individual components can be developed by different developers working in separate teams or
companies.

The interfaces between software components consist of reading and writing global data. DDD
**shall** provide tools to avoid the issues commonly associated with extensive use of
global data.

DDD occupies a central role in the firmware build process. It is the single place where the
data of a project is declared, it emits the C code that allocates that data, and it emits
the ASAM MCD-2 MC description that lets measurement and calibration tools work with that
data. In addition, it holds the descriptions to the component interface rules: ownership,
scope and agreement between the components that share the data.

DDD is not tied to any industry. The terms used throughout this document, such as target,
firmware, measurement and calibration parameter, describe the roles the data plays, not the
kind of device the software runs on.

### 1.1 Requirement words

This specification uses its requirement words with fixed meanings:

| word | meaning |
| --- | --- |
| **shall**, **shall not** | a binding requirement on DDD; an implementation that behaves otherwise does not conform |
| **must**, **must not** | a validity constraint on data handed to DDD; a violation is reported under the named check for description data, or as a usage error for a command line input, and does not make the tool non-conforming |
| **should**, **should not** | a recommendation; deviation is allowed but requires a reason, and it is addressed to whoever the sentence is about |
| **may** | a permission: genuinely optional, neither required nor recommended |
| **can** | a statement of capability or possibility, carrying no requirement |

Plain present tense describes the specified behaviour of DDD and binds like **shall**: the
sentence "the matches are processed in sorted order" requires exactly that. The explicit
words mark the sentences in which the kind of obligation is the point. They are set in bold
wherever they bind; set plain, they are ordinary English.

A sentence marked *planned* names something DDD does not do yet. It is a statement of
intent and no requirement: nothing in it binds DDD, no release is promised for it, and the
tool does what the plain present tense around it says. The mark is set in italics, and what
is done is never marked.

DDD is not only the command line tool. **shall** binds everything that has to hold for the
method to work: the tool, what DDD ships beside it - the CMake module
([section 7.1](#71-build-system-integration)) and an editor extension
([section 7.2](#72-editor-integration)) - a build that drives DDD
([section 3.6](#36-build-record)), a reader of the data dictionary
([section 5.3](#53-data-dictionary)), and the code that defines the project's objects
([section 1.4](#14-source-code-generation)). Each such sentence names its subject, and a
requirement DDD cannot check is still a requirement: what a build or a foreign reader does
wrong, DDD reports nothing about.

### 1.2 Interface specification

DDD allows the software developer to specify the global data interface of a software
component. The scope of each data object can be defined as input, output or local to the
component ([section 2.1](#21-scope)). The specification also includes, among the
other properties of [section 3.3](#33-data-object-definition), physical units, scaling
information for fixed point datatypes, and enumerations.

### 1.3 Consistency check

When several components are assembled into a complete project, DDD ensures the consistency
of the global data interfaces. It checks that each data object is produced by exactly one
component, and that the components which consume an object agree on its datatype, unit,
scaling and the other interface properties ([section 4](#4-consistency-checks)).

### 1.4 Source code generation

So that each global data object has one definition, and each component the declarations its
description asks for, the global data objects **shall** be defined and declared by code DDD
renders rather than by hand. DDD renders that code from templates the project provides
([section 5.1](#51-c-code)), offering them every global data object of the project; the
example templates emit the definitions as a single file, for the reasons given there, and
that file is compiled and linked into the firmware exactly once.

DDD **shall** also offer each component's data separately, so that a template renders a
declaration header per component containing declarations only for the data objects
specified in the interface description of that component. The example templates render
that header, and the build integration of
[section 7.1](#71-build-system-integration) expects it.

### 1.5 Calibration tool support

DDD **shall** support the A2L file format (ASAM MCD-2 MC), so that the resulting software
integrates into common measurement and calibration tools ([section 5.2](#52-a2l)). This
support covers both directions of the data model: the values the tool *measures*, and the
values the tool *calibrates*, namely single parameters, value blocks, curves, maps and
their axes.

### 1.6 Position in the build process

```text
  component JSON files
          |
          v
    +-----------+   .c/.h    +--------------+   .elf    +---------------+
    |    DDD    |----------->| compile/link |---------->| address import|
    +-----------+            +--------------+           +-------+-------+
          |                                                     |
          |  A2L  <-------------------------------------------- +
          v
   calibration tool
```

DDD is run once per build to generate the artefacts, the A2L among them. Without address
information, every object in the A2L carries address zero, and `SYMBOL_LINK` is written in
every case ([section 6](#6-address-information)). A build that requires the A2L
to carry the real addresses, which exist only after linking, runs DDD a second time, after
the link, reading them out of the linked image or out of a map taken from the linker output.
A build that does not require them stops after the first run.

## 2 Concepts

| term | meaning |
| --- | --- |
| **project** | a named set of components and/or sub-projects |
| **component** | a software unit with an explicitly declared data interface; it **may** also declare the types and constants it publishes ([section 3.2](#32-software-component-description)) |
| **image** | one linked binary; the components it actually links decide which objects it carries, and one component can be linked into several images ([section 3.6](#36-build-record)) |
| **declaration** | one entry of a component interface: a scope, an optional condition and a definition |
| **definition** | the part of a declaration that says what the object is: kind, datatype, shape, conversion and the remaining keys of [section 3.3](#33-data-object-definition) |
| **data object** | the subject of a declaration: a measurement, parameter, value block, curve, map or axis |
| **instance** | the data object of a declaration naming a structure type ([section 3.7](#37-type-description)): one C object, which [section 3.3.2](#332-naming-a-declared-type) calls a structured object, whose members are data objects in their own right, each reached by its access path. It is a data object like any other - it has a producer, consumers and an `id`, and the dictionary records it as its own kind of entry ([section 5.3](#53-data-dictionary)) - so the rules this specification states about a data object bind an instance too, except where its leaves stand in for it. Its `kind` is reported at the instance, but its removal, its rename, its reuse of a name and its addition are reported there only where no leaf says them ([section 4.1](#41-comparing-two-deliveries)); and it is no row of `ddd list`, whose rows are its leaves, an instance with no leaf having none ([section 7](#7-tool-interface)) |
| **leaf** | one member of an instance that holds a value, a `value` member or a `bits` one, as the dictionary sees it; a member naming an external type is opaque and is no leaf |
| **variable** | the C object a data object is generated as, as the image, a build and a calibration tool know it, an instance being one; and also, where `ddd list` and the `ok:` line of `ddd check` speak of variables, each row of that listing: a plain data object or a leaf of an instance, an instance being listed by its leaves ([section 7](#7-tool-interface)) |
| **table** | a curve, map or axis: a data object whose value is a set of points, so that a sentence setting a table beside an axis means a curve or a map. Where this specification means something else by the word, a conversion table, a table of keywords, a symbol table or the table `ddd list` prints, it says which |
| **reference** | the `axis`, `x_axis`, `y_axis` or `input` of a definition, which names another data object: a use of it, and no read ([section 3.3](#33-data-object-definition)). The declaration the others of one object are held against is its reference declaration, the producer's or the first one loaded ([section 3.3.1](#331-one-object-several-declarations)) |
| **measurement** | a data object the software writes and reads, the producer writing and the consumers reading; a calibration tool reads it and, by the A2L DDD writes, does not write it ([section 5.2](#52-a2l)) |
| **calibration object** | a data object the software never writes: a parameter, value block, curve, map or axis, generated `const` and changed, if at all, by a calibration tool |
| **scope** | ownership and visibility of a data object with respect to the declaring component |
| **producer** | the component that owns a data object; its declaration is the authoritative one |
| **consumer** | a component that declares a data object as its `input`; it reads what another component produces |
| **declared type** | a scalar, structure or external type declared by a types file, or inside the component that publishes it ([sections 3.2](#32-software-component-description) and [3.7](#37-type-description)), and named by `typename` where a definition's datatype is stated by name |
| **constant** | a named number declared by a constants file, or inside the component that publishes it ([sections 3.2](#32-software-component-description) and [3.9](#39-constant-vocabulary)); a shape names one holding a whole number of at least 1 where it would state a size |
| **access path** | the C expression that reads a member of a structured object, for example `Inlet.latest`, or `Inlet[2].raw` for an element of an array of structures; it is the name under which the A2L and the address map know the member ([section 5.2](#52-a2l)) |
| **conversion** | the rule that maps the raw (implementation) value to the physical value |
| **conversion table** | the points of a `table` conversion ([section 3.4](#34-conversions)), a raw value beside the physical value it stands for. It is no table in the sense above: an object of any kind **may** read its values by one |
| **check** | one consistency rule, with a stable identifier and a default severity ([section 4](#4-consistency-checks)) |
| **finding** | one reported violation of a check, located where it is written; one reported as an error fails the run of `ddd check`, `ddd compare`, `ddd generate`, `ddd list`, `ddd dump` and `ddd tool from-elf`, and not that of `ddd sources` or `ddd artefacts`, which report findings as well ([section 7](#7-tool-interface)) |
| **data dictionary** | the resolved result: every object with its owner, users, shape and limits worked out. It is the contract between the checking front end and the output backends, and DDD publishes it; [section 5.3](#53-data-dictionary) says what it leaves out, the access and the alignment of a section |
| **delivery** | the archived data dictionary of one shipped state of a project; [section 4.1](#41-comparing-two-deliveries) compares two of them |

### 2.1 Scope

| scope | meaning |
| --- | --- |
| `input` | the component reads the object; another component has to produce it (`missing-producer`) |
| `output` | the component owns the object; a second component **must not** produce it (`multiple-producers`) |
| `local` | the component owns the object exclusively; another component **must not** use it, by a declaration or by a reference (`local-conflict`) |

For measurements, `output` means that the component writes the variable. For calibration
objects, which the software never writes, `output` means that the component provides the
data and other components **may** read it; `local` is the normal choice for data that only
parametrises the owning component.

## 3 File formats

All description files used by DDD contain plain JSON, encoded UTF-8; a byte order mark is
tolerated on reading, because Windows editors commonly prepend one. A file Windows
PowerShell 5.1's `>` wrote is UTF-16, with its own mark, and is refused as any file that is
not UTF-8 text is; `ddd dump -o FILE` writes the file itself, as UTF-8. A description file
**must** be named `*.ddd.json` (`file-extension`), compared without regard to case wherever
a description is told by its name - by the loader, the build system integration
([section 7.1](#71-build-system-integration)), the pre-commit hook, `ddd gui` and the language
server alike - so that it is recognisable as a DDD description in a project that contains JSON
for other purposes. The top level key of a file
decides what the file is: `project` ([section 3.1](#31-project-description)),
`component` ([section 3.2](#32-software-component-description)),
`types` ([section 3.7](#37-type-description)), `units` ([section 3.8](#38-unit-vocabulary)),
`sections` ([section 3.5](#35-memory-placement)),
`constants` ([section 3.9](#39-constant-vocabulary)) or
`rasters` ([section 3.10](#310-measurement-rasters)); only the first two can be the root of
a run. Handed any other kind as the root, the tool reports `file-kind` with a hint that the
file belongs in a project's `includes`, and exits 1 ([section 7](#7-tool-interface)).
A file stating none of these keys, or several at once, is refused (`file-kind`).
JSON allows one object to spell the same key twice, as in `"init": 0, "init": 255`,
and parsers generally resolve the duplication silently in favour of the last spelling, so
the value the author reads first is not the value a tool would use, and in a grown
description file such a divergence is costly to locate. A key **must not** be
repeated inside one object; the file is refused (`json-syntax`) rather than read with the
surviving value, the finding pointing at the key that is repeated. A file that is not valid
UTF-8, that begins with a second byte order mark, or whose nesting exceeds the depth the
parser accepts, is refused the same way (`json-syntax`). So is a file spelling `NaN` or
`Infinity`, which JSON does not define, the finding pointing at the value; a number too large
for the parser's floating point, such as `1e400`, reads as infinity and is refused as `schema`
where it is written, and a number whose digits are not zero but which the parser reads as zero,
such as `1e-400`, is refused by name where it is written (`json-syntax`). A string holding a
lone surrogate - one half of the pair of `\u` escapes JSON writes for a character beyond the
basic plane, without the other, as in `"\ud83d"` - is refused where it is written
(`json-syntax`), and a key holding one is named at the object holding it: no UTF-8 text holds
that half, so no file, report or answer DDD writes could carry it. A whole number of
more digits than the parser converts (4300 by default) is refused as `schema` where it is
written, wherever it stands: no datatype holds it ([section 3.3](#33-data-object-definition)),
and none of its digits is read. Nothing else of its file is read either, so the file's other
findings wait for the next run. Where the text after one of these refusals is not JSON, or nests
deeper than the parser reads, there is no place to point at: the refusal is reported at the file,
except that of a number refused as `schema`, for which the file is refused as its text stands -
at the line and column where it stops being JSON, or for its nesting. A repeated key and a lone
surrogate are seen where the object holding them ends: where the text stops being JSON before that,
it is refused for that instead.
A file whose top level is not an object is `file-kind`. Unknown keys are rejected, with one
exception: a top level `$schema` key **shall** be accepted and ignored, because it is the
standard way an editor binds a JSON file to its schema and thereby turns the published
contract into completion, hover documentation and validation while typing. The key carries
a string or `null`; any other value is `schema`. A finding of the contract points at the key it
is about, a missing one included. A key a pointer cannot spell - one holding a `.`, a `[` or a
`]`, or no character at all - is named in the message of a finding at or under it, of the
contract or of the reader, and the finding points at the object holding it. A key the contract
lets carry `null` and that is written `null` counts as not written, whichever key it is:
`"init": null` on a consumer's declaration states no initial value, and a `conversion` written
`null` beside a `datatype` is a conversion left out. The formal contract
is published by the tool itself as a JSON schema
(`ddd schema`), in one file per format, covering project, component, types, units, sections,
constants, rasters and the data dictionary, and every authored field of it **shall** carry its
documentation. The schema is not the loader's verdict, and neither is the stricter throughout:
it does not state every rule the models hold, so it accepts a few files the loader refuses (a
declaration stating both `datatype` and `typename`, a `factor` of zero), and it publishes the
keys of an `extensions` block as `propertyNames`, as the loader holds them. The other way round
the loader reads a few values the schema refuses, and refusing them is *planned*: `volatile` and
`a2l.export` as `0`, `1`, `0.0`, `"1"`, `"no"` or `"true"`, a `factor`, an `offset` or a
limit's `min` or `max` as `true` or a string, and `bits` as `true` or `"1"`. The binding is per
file rather than per directory because the kind of a description is stated in its content, not
in its name.

### 3.1 Project description

Contains a list of components, types files, units files, sections files, constants files,
rasters files and/or other (sub-)projects, and names the plugins the project runs with
([section 3.11](#311-plugins)).

```json
{
  "project": {
    "name": "DemoDevice",
    "description": "optional",
    "includes": ["components/*.ddd.json", "subsystems/logging/logging.ddd.json"]
  }
}
```

- `"name"` (required): the C identifier of the project, also used as the A2L project and
  module name. It is not a name Windows keeps for a device (`NUL`, `CON`, `AUX`, `COM1`,
  `LPT1` and the rest, in any case), the name of its A2L file being its own: `name-collision`
  ([section 4](#4-consistency-checks)).
- `"description"` (optional): free text.
- `"includes"` (optional): paths to component, types, units, sections, constants, rasters
  or sub-project files,
  relative to this file; an absolute path is taken as written. The kind of each included
  file is detected from its content. A
  file reached through several paths is loaded once; file identity is the resolved path,
  that is the absolute path with symbolic links followed, compared as the platform compares
  paths. Include cycles are an error (`include-cycle`). Includes nest at most 64 levels, a
  file that several routes reach counting at the shallowest of them, whichever entry is
  written first, and what it includes being followed from there: an entry that crosses the
  limit is `include-depth` only where no route reaches the file it names within the limit,
  and then that file is not read, nor anything else through that entry. The root of the run
  is the first level, and a level of any kind counts, a component file as much as a
  sub-project.
- `"plugins"` (optional): python modules that extend DDD for this project
  ([section 3.11](#311-plugins)).
- `"extensions"` (optional): the settings of those plugins, keyed by plugin name - so
  each key matches `[a-z][a-z0-9_]*`, and one that does not is `schema`
  ([section 3.11](#311-plugins)).
- `"point_counts"` (optional): `"none"` or `"leading"`, the default for every curve, map and
  axis of the project; `"none"` when the root of the run does not state it. A sub-project
  **must not** state it, whatever the root states (`schema`, at the sub-project's
  `point_counts`): its value would reach every component of the run, those outside the
  sub-project as well. A file that is the root of one run and a sub-project of another is
  refused only in the run that includes it. A component overrides it for the curves, maps and
  axes it defines.

An entry of `includes` that names an existing file **shall** be read as that file, whatever
characters it contains; only an entry naming no file is read as a pattern. The two readings
overlap only over the three characters below, and a directory carrying one of them - a
checkout under `C:/work/proj [v2]` - is not something a project chooses, while an absolute
path written into `includes` by a build system ([section 7.1](#71-build-system-integration))
is. An entry of `includes` containing one of `*`, `?` or `[` and naming no file is a wildcard
pattern, expanded
with the usual shell rules: `*` and `?` match within one path component, `[...]` is a
character class, and `**`, which **must** be a whole path component, matches directories
recursively, on every Python: an entry ending in `**` names no file and is `include-empty`, and
one holding `**` among other characters, `components/**.ddd.json`, is a pattern the tool cannot
expand, which counts as matching nothing. `**/*.ddd.json` reaches every depth. A dot prefixed
file is matched like any other file, and whether matching honours case follows the platform,
like the file identity above. Only regular files are matched, the file stating the pattern is
never among the matches, and the matches are processed in sorted
order of their resolved paths, compared by code point of their POSIX spelling as names are
([section 5.1](#51-c-code)), so that which component loads first depends neither on how a
file system happens to enumerate a directory nor on which platform reads it: `Zeta.ddd.json`
loads before `alpha.ddd.json` everywhere. A pattern that matches nothing is
`include-empty`, and a pattern the platform
cannot expand counts as matching nothing. An entry without a wildcard
character is a literal path naming exactly one file, and if that file does not exist, or
names a directory, the
finding is `file-not-found` rather than `include-empty`: a pattern can legitimately be
empty, which is why `include-empty` is relaxable ([section 4](#4-consistency-checks)), while a
named file **must not** be missing. A file that is not named `*.ddd.json`
is `file-extension`, reported after the file is read; loading continues.

### 3.2 Software component description

The top level key `"component"` is required, and it contains the following elements:

- `"name"` (required): the name of the component. It is a C identifier, because it becomes
  the name of a generated header and of an A2L group, and every component of a project
  needs a distinct one. The header is `<name>.h` with the example templates (a template may
  name it otherwise, [section 5.1](#51-c-code)), in a directory the components compile
  with as an include path, ahead of the system's: the name is neither that of a header of
  the C library nor the bare name of a header an external type is included from - no
  directory, a leading `./` ignored - compared without regard to case, and not a name
  Windows keeps for a device (`NUL`, `CON`, `AUX`,
  `COM1`, `LPT1` and the rest, in any case), all of them `name-collision`
  ([section 4](#4-consistency-checks)).
- `"description"` (optional): free text.
- `"raster"` (optional): the measurement raster every measurement this component produces
  is updated in, unless its definition states one of its own
  ([section 3.10](#310-measurement-rasters)); it applies to nothing the component reads.
- `"point_counts"` (optional): `"none"` or `"leading"`, overriding the project's default for
  the curves, maps and axes this component defines; it applies to nothing the component reads.
- `"interface"` (required): the data interface, a list of declarations, each declaring one
  data object. The key is required with no default, so that a component with nothing to
  declare states an empty list rather than omitting a key that might merely have been
  forgotten. The same reasoning makes `volatile` and `kind` required on a definition.
- `"types"` (optional): declared types the component publishes, a non-empty list whose
  entries are exactly those of a types file ([section 3.7](#37-type-description)).
- `"constants"` (optional): declared constants the component publishes, a non-empty list
  whose entries are exactly those of a constants file
  ([section 3.9](#39-constant-vocabulary)).

Declaring types and constants inside the component co-locates a library's contract in one
file; it does not scope it. The declared names live in the same project wide namespace as
those a types or constants file of its own declares, every check of
[section 4](#4-consistency-checks) applies unchanged, and any component **may** name them.
Types and constants shared between several components, with no single owner to live
inside, stay in a file of their own. `units`, `sections` and `rasters` are project wide
vocabularies and have no place inside a component ([sections 3.5](#35-memory-placement),
[3.8](#38-unit-vocabulary) and [3.10](#310-measurement-rasters)).

Each declaration contains:

- `"scope"` (required): one of `input`, `output` or `local`, the scope of the declaration
  ([section 2.1](#21-scope)).
- `"condition"` (optional): a C preprocessor conditional expression which wraps the
  generated declarations of the object
  ([section 3.3.1](#331-one-object-several-declarations)). The expression **must** be a
  single line, **must not** contain `#` or a comment token (`//`, `/*`, `*/`) and
  **must not** end in `\`, or in `??/`, which a compiler reading trigraphs takes for one
  (`schema`): the text is emitted verbatim behind `#if`, where any of them could change the
  meaning of the generated file - a trailing backslash splices the line after the directive
  into it. It **must** also be an expression a preprocessor takes (`schema`), or the compiler
  stops in a generated file: its parentheses balance, an operand stands at either end and on
  either side of every binary operator, no two operands stand side by side, `defined` takes
  one identifier, bare or in parentheses, every token outside a macro's arguments is one an
  `#if` expression holds, and no character constant, string literal or header name is left
  open. DDD expands no macro of the build's, so an identifier is an operand and one followed
  by `(` the call of a function-like macro, whose arguments may be any tokens that balance
  their parentheses; a character constant and `__has_include(<x.h>)` are taken as written.
  An identifier may hold the characters past ASCII that C11 has in one (its Annex D), as they
  are or by their universal character names: `CFG_ÉTÉ` is one. Any other is no token of an
  `#if` expression, whatever a compiler makes of it, and is refused, but in a macro's
  arguments, a character constant or a header's name. A condition copied from a document
  brings such characters along: gcc stops at a no-break space, which clang compiles as a
  space, and at the sign of `CFG_A≥3`, which clang takes whole for the name of a macro nobody
  defines, and so leaves the object out without a word.
  The words `<iso646.h>` defines as operators - `and`, `or`, `not`, `bitand`, `bitor`, `xor`,
  `compl`, `not_eq` and the assignments `and_eq`, `or_eq` and `xor_eq` - are read as those
  operators too, except as the identifier `defined` takes. A build reads trigraphs or does not,
  reads C23's digit separators in a number or does not, and includes `<iso646.h>` or does not,
  so the condition is read each of those ways, every one with every other, and refused only
  where no reading is an expression. Where a condition holds a character C11 has in no
  identifier, these words are the operators and a quote within a number is a digit separator,
  whatever the build reads: `not (CFG_A≥3)` is refused, although a build without the header
  could have a macro of its own named `not`. The reading is no full grammar, and some forms it
  takes are the compiler's to refuse: an unmatched `?` or `:`, a number that is no integer
  constant (`1e5`, `08`), the empty character constant `''`, and a call of a macro the build
  does not define. A condition consisting only of whitespace counts as no condition.
- `"definition"` (required): a definition object
  ([section 3.3](#33-data-object-definition)).

### 3.3 Data object definition

A definition describes one data object. The key `"kind"` selects the type of object and is
required on every definition, including a `"measurement"`: a defaulted discriminator leaves
the published JSON schema unable to say which variant an unmarked definition is, which an
editor validating a file against that schema reports as an ambiguity.

Attributes common to every kind:

| key | default | meaning |
| --- | --- | --- |
| `name` | required | C identifier of the object |
| `id` | none | identity of the object, twelve characters written by `ddd id --assign` ([section 7](#7-tool-interface)), stated by the producer only; it survives a rename, takes no part in any definition comparison, and is what a delivery comparison pairs objects on ([section 4.1](#41-comparing-two-deliveries)) |
| `kind` | required | `measurement`, `parameter`, `value_block`, `curve`, `map` or `axis` |
| `datatype` | one of the two | `boolean`, `uint8`, `sint8`, `uint16`, `sint16`, `uint32`, `sint32`, `uint64`, `sint64`, `float32`, `float64`; exactly one of `datatype` and `typename` is stated ([section 3.3.2](#332-naming-a-declared-type)) |
| `typename` | one of the two | the name of a declared type ([section 3.7](#37-type-description)), stated instead of `datatype` |
| `description` | `""` | offered to the C templates as the text of a comment, long identifier in the A2L |
| `unit` | `""` | physical unit; checked against the vocabulary where the project has a units file, even one declaring nothing ([section 3.8](#38-unit-vocabulary)); a `string` has none (`schema`) |
| `conversion` | required beside `datatype` | raw to physical conversion ([section 3.4](#34-conversions)); a `typename` fixes it instead |
| `limits` | derived | physical `min`/`max` with `min` not above `max`, stated together or not at all; when omitted they follow from the datatype and the conversion, and for an `enum` from the smallest and largest enumerator, for a `table` from the least and greatest physical value of its points; a `string` states none, its range being the byte range of its datatype (`schema`) |
| `init` | `null` | raw initial value, or the text of a `string` ([section 3.4](#34-conversions)); `null` means implicit zero initialisation, of the values alone where a curve, map or axis stores its point counts ahead of them (below) |
| `section` | none | linker section the object is placed in ([section 3.5](#35-memory-placement)); a storage key the producer states |
| `raster` | none | measurement raster the object is updated in ([section 3.10](#310-measurement-rasters)), else the producing component's default; a key the producer states, on a measurement only |
| `a2l` | `{}`; exported unless every stated `export` is `false` ([section 3.3.1.3](#3313-presentation)) | `export`, `format`, `display_identifier`; a `string` takes no `format` (`schema`) |
| `extensions` | `{}` | one block per plugin the project names, keyed by plugin name, spelled the way a plugin's `name` is ([section 3.11](#311-plugins)); a key the producer states |
| `volatile` | required | whether the generated C carries `volatile`, that is whether the value can change without the reading code having written it |

`volatile` has no default because there is nothing to derive one from. Unlike `limits`,
which follow from the datatype and the conversion, it states something about the running
system that only the project knows. A measurement needs it when an interrupt, a second
core or a peripheral writes the variable; a calibration object needs it
when a calibration tool is to change the value while the software runs. Both answers have a
cost, and the tool therefore asks instead of choosing one silently.

The `a2l` block holds what only the calibration tool sees. `export` decides whether the
object appears in the A2L at all
([section 3.3.1](#331-one-object-several-declarations)). `format` is the display format,
written as `%`, an optional total width, `.` and the number of decimals, for example
`"%5.2"` or `"%.3"`. `display_identifier` is an alternative display name, a C identifier.
The latter two are emitted as the A2L keywords of the same names when stated, and left out
of the A2L when not stated.

An `id` is twelve characters drawn from the lowercase letters without `i`, `l`, `o` and `u`
and the ten digits, a base32 alphabet chosen so that an id read off a screen or a review
comment can be typed back without ambiguity; a value outside it is refused (`schema`). The
key is written by `ddd id --assign` ([section 7](#7-tool-interface)) rather than typed, and
it is one object's alone: two objects sharing one is `duplicate-id`
([section 4](#4-consistency-checks)).

The datatypes map to C and to the A2L as follows, and their raw ranges are the starting
point of derived limits:

| datatype | C type | raw range | A2L type |
| --- | --- | --- | --- |
| `boolean` | `bool` (`<stdbool.h>`) | 0..1 | `UBYTE` |
| `uint8` | `uint8_t` | 0..255 | `UBYTE` |
| `sint8` | `int8_t` | -128..127 | `SBYTE` |
| `uint16` | `uint16_t` | 0..65535 | `UWORD` |
| `sint16` | `int16_t` | -32768..32767 | `SWORD` |
| `uint32` | `uint32_t` | 0..4294967295 | `ULONG` |
| `sint32` | `int32_t` | -2147483648..2147483647 | `SLONG` |
| `uint64` | `uint64_t` | 0..18446744073709551615 | `A_UINT64` |
| `sint64` | `int64_t` | -9223372036854775808..9223372036854775807 | `A_INT64` |
| `float32` | `float` | ±3.4028234663852886e38 | `FLOAT32_IEEE` |
| `float64` | `double` | ±1.7976931348623157e308 | `FLOAT64_IEEE` |

The C column is the ISO spelling the tool offers to the templates as `c_type`; the
datatype's own name is offered beside it as `datatype`, so a platform whose header already
provides these names - AUTOSAR's `Platform_Types.h` spells them exactly like the first
column - renders them without any mapping. A `boolean` initial value is written as
`true`/`false` or as `1`/`0`, and is emitted as `1`/`0`, which is a valid initialiser for
either spelling of the type and requires no header in any C dialect. It is written in no other
way: `1.0` is a number written with a fraction, which no truth value is, as no integer is
(`init-invalid`). Every other datatype's initial value is a number, never `true` or `false`
(`init-invalid`), which the generated C would carry as a count, `1U` or `1.0F`, that the
description never wrote.

Derived limits are the raw range pushed through the conversion: under the identity they are
the raw ends themselves, and under a linear conversion each end is converted, the pair
being swapped into order when `factor` is negative. An `enum` and a `table` list what they
read, so theirs are the least and the greatest of the list: of the enumerators, or of the
physical values of the points, the `default` of a conversion table left out. A pairing of datatype
and conversion whose derived limits are not finite, the converted raw range overflowing
the largest finite floating point value, is refused where it is written (`schema`) unless
limits are stated in the same place: infinite limits are no range the dictionary, the A2L or a
calibration tool could carry, and stated ones are what the object resolves to, so a
`float64` in `degF` under `{"factor": 1.8, "offset": 32}` is written with its limits. Each
place is asked on its own, as whatever writes a definition asks it of that definition alone,
so a declaration of such an object that leaves its limits to another states them too.
`boolean` does not count as an integer datatype: an enum conversion refuses it, and so do
a conversion table that does not interpolate ([section 3.4](#34-conversions)) and a `bits` member
([section 3.7](#37-type-description)).

Every integer a description states - an initial value, a limit, an enumerator's value, a
constant, a dimension, a conversion's `factor` or `offset`, a number of its conversion table, a
whole number in an `extensions` block - fits 64 bits; a larger one is `schema` where it is written,
because no datatype could hold it, rather than read as the floating point number nearest it
or carried as its digits.

Every name is a C identifier of at most 128 characters, the bound the A2L format places on
a part of an identifier ([section 4](#4-consistency-checks)), which is
tighter than the bound of C. The cap holds wherever a name is
written: objects, components, projects, enums, enumerators, types, members, constants
([section 3.9](#39-constant-vocabulary)) and `display_identifier`. The A2L counts an array
index within the part of the identifier it ends, so the name of an array of structures that
fits with no index can pass the bound with it (`a2l-unrepresentable`).

Kind specific attributes:

| kind | additional keys | storage | A2L |
| --- | --- | --- | --- |
| `measurement` | `dimensions` (optional) | writable RAM variable | `MEASUREMENT` |
| `parameter` | none | `const` or `const volatile` scalar | `CHARACTERISTIC ... VALUE` |
| `value_block` | `dimensions` (required) | `const` or `const volatile` array | `CHARACTERISTIC ... VAL_BLK` |
| `axis` | `size` (required), `input` (optional) | `const` or `const volatile` array `[size]`, or `[1 + (size)]` when it resolves `point_counts` to `leading` | `AXIS_PTS` |
| `curve` | `axis` (required) | `const` or `const volatile` array `[size of the axis]`, or `[1 + (size of the axis)]` when it resolves `point_counts` to `leading` | `CHARACTERISTIC ... CURVE` |
| `map` | `x_axis`, `y_axis` (both required) | `const` or `const volatile` array `[size of y][size of x]`, or `[2 + (size of y) * (size of x)]` when it resolves `point_counts` to `leading` | `CHARACTERISTIC ... MAP` |

- `dimensions` is a list of sizes, `[]` or absent for a scalar, each an integer of at least
  1 (`schema`) or the name of a declared constant ([section 3.9](#39-constant-vocabulary)),
  for example `[3, 4]` or `["PRESSURE_CELLS", 4]`; the `size` of an axis follows the same
  rule, and a value block, which is an array, states at least one size (`schema`). An array,
  or a map over its two axes, holds at most 10 000 000 elements, the product of its
  dimensions: an array of values is one A2L record and one `MATRIX_DIM` however long it is,
  but the generated C writes one literal per element of an `init` a scalar fills, and the
  dictionary and the A2L carry an entry per member per element of an array of structures; a
  larger one is `schema` where the shape is written, at `dimensions`, at the `size` of an axis
  or, for a map, at the whole declaration, and the declaration is dropped. A shape states at
  most 64 dimensions, a limit on the list and not on what it multiplies out to, because the
  walks that expand a shape descend once per dimension; a longer one is `schema` at
  `dimensions`, and the declaration is dropped. A structure member's shape is held to the
  same two limits, over the member alone ([section 3.7](#37-type-description)). In the A2L the same
  object is described by a
  `MATRIX_DIM` listing the fastest running index first, that is in the reverse order,
  because describing it in C order would state a transposed object; the list is padded with
  ones to the three entries version 1.6.1 expects.
- `init` is a scalar or a nested list matching the shape of the object, the values alone
  where a curve, map or axis stores its point counts ahead of them (below). A scalar given
  for an array shaped object initialises every element; the scalar fill applies to the
  whole object only, not to a nested position. It nests at most 64 levels of lists, one per
  dimension of the most a shape states, and a deeper one is `schema` at the `init`, before its
  shape is weighed. An initial value **must** fit the raw range of its datatype and **must**
  match the shape of the object (`init-invalid`). On a
  floating point datatype it **must** also be a magnitude that datatype can hold: a value
  that is not zero and that the storage rounds to zero is `init-invalid`, because the value
  the object would start with is not the value the description states - `1e-50` on a
  `float32`, whose smallest magnitude is about 1.4e-45, and which the generated C would carry as
  a literal a compiler reads as zero: gcc warns and compiles it, and only `-Werror` refuses it.
  A literal that no `float64`
  holds either, such as `1e-400`, is refused where it is written (`json-syntax`) as `NaN` is,
  because the reader would otherwise take it for the zero it rounds to before this rule saw
  it; a zero in any spelling is kept. It is weighed against the limits through its
  conversion: a value the storage holds whose reading lies outside the limits the object
  resolves to - stated by the declaration, by another declaration of the object or by the
  scalar type it names - is `init-outside-limits`, a warning, since the value can be stored
  and the limits are the range a calibration tool offers. The reading is weighed exactly
  where it is a whole number, and where a conversion computed it with the relative tolerance
  of `limits-out-of-range` taken of the magnitudes that produced it - the count times the
  factor, the offset - and of the limit, so a reading at a limit is no finding for rounding,
  a limit of 0 among them: 3 counts of 0.7 less 2.1 compute -4.4e-16, and are on it; limits
  nobody states are derived from the storage and hold every value it does, but an enum
  conversion's, which are the span of its enumerators and are weighed as stated ones are, and
  an object stating no `init` states nothing to weigh. Within that span it is not compared
  against the enumerators themselves: a value no enumerator names is no finding. A value its
  conversion table does not cover ([section 3.4](#34-conversions)) has no reading to weigh, and is
  `init-outside-limits` for that.
  On an `axis` the points the `init` states **must** rise strictly, each above the one before
  (`init-invalid`). The rule is DDD's own, for the interpolation that searches an axis's points
  in rising order: the A2L DDD writes states no `MONOTONY` for an axis, and the rule claims
  nothing about what a calibration tool assumes without one. They are weighed raw, as
  written, so under a negative `factor` rising points read as falling values; a scalar fills
  every point with one value, which does not rise once there are two, and an axis stating no
  `init` states no points to weigh. Listed points are compared only where the storage holds
  every one of them: a point it does not hold is `init-invalid` already, one mistake and one
  finding, while a scalar's fill, which compares no point with another, is told beside it.
  A `string` object ([section 3.4](#34-conversions)) **may** state its `init` as a JSON
  string instead: printable ASCII, code points 0x20 to 0x7E, and shorter than its dimension
  so that the terminating zero fits, else `init-invalid`; the empty string is allowed, an
  explicit initialiser of zeros rather than no initialiser; the integer and the list spelling
  stay open to it, the list being how a fixed width field without a terminator is written.
  A string spelling on any other object is `init-invalid`, and a quoted number is text, not
  the number.
  The value is raw rather than physical because the generated C carries it verbatim, and
  because under a linear conversion most physical values are the exact image of no raw
  count, so a physical spelling would either round silently or refuse ordinary values.
  The hover of [section 7.2](#72-editor-integration) and the table of `ddd list` state
  the physical reading beside the raw value.
- `axis`, `x_axis` and `y_axis` name an object of kind `axis` declared anywhere in the
  project; the axis is shared between all curves and maps referring to it (A2L `COM_AXIS`).
  Referring is not reading: the reference resolves against every declaration of the project
  and makes the referring component no consumer, so an axis that no `input` declaration
  reads is still `unused-output`, and a component that wants the axis in its own header
  declares it as its `input`. It is a use of the object all the same, so a reference into
  another component's `local` object is `local-conflict`
  ([section 4](#4-consistency-checks)).
- `input` names the measurement that indexes an axis (A2L input quantity). It **must** name
  a plain measurement: an instance of a structure is of kind `measurement` and is still
  refused (`reference-kind`), because it has no A2L record of its own to be indexed by. It
  **must** be a scalar one as well: an array is refused the same way, because the input
  quantity names a measurement whole and never one of its elements, and so is a `string`
  object, which holds text rather than a number. When omitted, the A2L uses
  `NO_INPUT_QUANTITY`, and so it does for a name the dictionary being
  written does not carry - which no project DDD resolves itself can produce, only a
  dictionary read back from elsewhere ([section 5.2](#52-a2l)). The axis and the measurement
  are one quantity, so they **should** state one unit: two that differ are `input-mismatch`
  ([section 4](#4-consistency-checks)).
- A curve, a map or an axis that resolves `point_counts` to `leading`
  ([section 3.1](#31-project-description), [section 3.2](#32-software-component-description))
  stores its point counts ahead of its values, in its own datatype: one count for an axis,
  its size, and for a curve, the size of its axis; two for a map, the size of x, then that of
  y. It is declared in C as one flat array, the counts followed by the values, as the kind
  table gives it, each size in parentheses since it may be the name of a constant. Its
  initialiser is always written, since the counts cannot be left to implicit zero
  initialisation: the counts, each by the constant's name where a constant sizes that axis,
  then the values of its `init` in the order a `[y][x]` declaration would hold them, x
  running fastest, a scalar repeated for every value; with no `init`, the counts alone, the
  values then being zero. Its `init` states the values alone, in the shape of the object: one
  that writes the counts ahead of them does not match that shape and is `init-invalid`.
- Calibration objects (every kind except `measurement`) are always generated `const`,
  because the software never writes them, and additionally `volatile` when the declaration
  says so. An object a calibration tool changes in a running target needs both qualifiers.
  Plain `const` entitles the compiler to fold the initial value into the code that reads it
  wherever that value is visible at the point of the read; within one translation unit that
  holds at every optimisation level, `-O0` included, because the substitution happens in
  the C front end rather than in an optimiser, and link time optimisation extends it across
  translation units. Where the load does survive, for example in a component reading
  through the generated header of another and compiled without `-flto`, `const` still lets
  the compiler serve two reads from one load and move that load across a call. In either
  case the tool writes a value the software does not pick up. Where the object lies is a
  separate question: `volatile` does not move a value to RAM on any toolchain measured. The
  ELF images the test suite is built on, by gcc 14.2.0 (x86_64, i686, aarch64, powerpc and
  s390x), arm-none-eabi-gcc 14.2.1 and clang 19.1.7, hold every `const volatile` object in
  `.rodata`, which is not writable, except the small ones on powerpc, which lie in `.sdata`,
  a writable section, as the plain `const` objects of their size do. Where the compiler
  places such an object depends on the target and on the compiler's version, and no other
  version was measured. Where a calibration parameter lives is the project's to decide, by
  the `section` DDD writes and by the linker script, and a tool writes a parameter that
  stays in flash through an overlay or an emulation memory. DDD states no preference between
  the two and reports nothing about the choice: a project that calibrates online states
  `true` and places the object through its linker script or by naming a `section`
  ([section 3.5](#35-memory-placement)), and a project that does not calibrate online states
  `false` and keeps its data in flash.
- `volatile` buys freshness and gives up coherence, which is worth knowing before it is
  turned on for a whole dictionary: the compiler has to re-read the object at every
  mention, so a set of parameters read at several points of one control step can straddle a
  calibration write and be used partly old and partly new, and a loop over a
  `const volatile` value is not vectorised.

#### 3.3.1 One object, several declarations

Several components declare the same object, and the keys of a definition do not all mean
the same thing on each of those declarations. They fall into three groups, interface,
storage and presentation, and two keys, `description` and `condition`, stand outside them.

A project that relaxes `missing-producer` can hold objects that no component produces
([section 5.1](#51-c-code)). Wherever the rules below say "the producer", such an object
falls back to its first declaration in load order, that is includes order with wildcard
matches sorted ([section 3.1](#31-project-description)), so that the resolved answer is
stable rather than an accident of the file system.

##### 3.3.1.1 Interface

The interface keys are `kind`, the datatype, stated as `datatype` or as `typename`, `unit`,
`conversion`, `limits`, the shape (`dimensions`
or `size`), the referenced objects (`axis`, `x_axis`, `y_axis` and the `input` of an axis) and
`volatile`. Every declaration **must** state the same thing, and a
disagreement is `definition-mismatch`. `volatile` is interface rather than storage because it
reaches every consumer's header as a type qualifier and tells their code whether the value can
change under it; two components disagreeing about it would compile different assumptions about the
same address. Being required on every definition, it is stated by every declaration, so there is
always an answer to compare rather than a silence to interpret. `limits` are the one interface key a
declaration **may** leave out, because DDD derives them from the datatype and the conversion:
omitting them defers to whoever states them, and only two *stated* sets of limits can disagree
(`definition-mismatch`). The resolved limits come from the producer when it states them, otherwise
from the first declaration in load order that states them, and otherwise they are derived; every
other declaration that states limits is compared against those. A derived end holds the physical
value of its raw count, and where it is rounded it lies within the arithmetic's tail of four units
in the last place of the computed product, on whichever side of it the end falls. The tail of the
arithmetic is taken off a short decimal, because a decimal factor has no exact binary float: a
`uint8` under `{"factor": 0.03}` covers 0 .. `7.65`, the number its own largest raw count reads as,
rather than the `7.6499999999999995` the multiplication produces. That may take the end to either
side of the float, by at most four units in its last place: `7.65` is outward of the
`7.6499999999999995` it replaces, and `sint16` under `{"factor": 0.1}` states `3276.7`, inward of
the product `3276.7000000000003`, which the tolerance below treats as the same number. An end whose
digits run past twelve keeps them: a `uint64` under `{"factor": 1}` covers 0 ..
`1.8446744073709552e+19`, and a `uint32` under 2^-10 up to `4194303.9990234375`, where twelve digits
stated a number short of the top count. Under the identity the ends are the raw ends and are not
rounded, so a `float32` stops at `FLT_MAX`, `3.4028234663852886e+38`, and a `float64` at its largest
value. The A2L and the dumped dictionary state the end. The relative tolerance of
`limits-out-of-range` ([section 4](#4-consistency-checks)) spans the difference, so limits copied
out of a file an earlier version wrote are still on the range. An omitted `unit` is the empty unit
and compares as such: a consumer stating none against a producer stating `rpm` is
`definition-mismatch`. A `typename` compares as what it fixes - the `datatype`, `unit`, `conversion`
and `limits` of the scalar type - so a declaration naming `Speed_t` and one spelling `uint16` with
the same unit, conversion and limits agree, because a scalar type reaches no generated header: the
datatype it fixes does; a structured object compares by its type name.

##### 3.3.1.2 Storage

The storage keys are `init` and `section` ([section 3.5](#35-memory-placement)); the group
also holds `id`, `raster` and `extensions`, and holds exactly the keys a consumer
**must not** state. What an object starts out as, and where it lives, is decided by the
component that produces it, so a declaration whose scope is `input` **must not** state
either key (`consumer-storage`).
This is not an opinion to be outvoted: it is a claim over storage the component does not
own, and it is reported where it is written rather than where it is overruled. `id` is
decided by the same component for the same reason, so a declaration whose scope is `input`
**must not** state it either (`consumer-identity`). The measurement raster
([section 3.10](#310-measurement-rasters)) and a plugin's `extensions` block
([section 3.11](#311-plugins)) are the producer's on the same reasoning, reported as
`consumer-raster` and `consumer-extension`.

##### 3.3.1.3 Presentation

The presentation keys are those of the `a2l` block, on which no generated C depends.
`format` and `display_identifier` are taken from the producer, and a consumer stating
a different answer is told so by `storage-mismatch`. A declaration stating neither key
defers: only two stated answers can disagree, and a consumer's statement never replaces a
producer's silence in the output, which keeps the emitted presentation the producer's
alone. A consumer stating a key the producer leaves unstated is told so by
`presentation-ignored`, an information, since its answer then reaches nothing. A structured
object is told by neither: the A2L describes its members, and uses the presentation of no
declaration of the object. The check names of
[section 4](#4-consistency-checks) use *storage* more broadly than this section's groups:
`storage-mismatch` polices presentation, and `changed-storage` of
[section 4.1](#41-comparing-two-deliveries) covers the volatility as well. Identifiers are
pinned once published; where the words differ, the groups of this section are the precise
statement. `export` is the exception, and in the other direction: any component **may**
state it, whether it produces the object or not, because which signals a calibration
engineer needs to see is not a property of whoever happens to produce the object, and a
component reading a value out of a library it does not own has an equal claim to measuring
it. The stated answers are combined rather than ranked: the object is exported if any
declaration states `true`, and it is left out only when every stated answer is `false`, with
one exception the A2L needs: an axis an exported curve or map refers to, and the measurement
an axis in the file - exported in its own right or pulled in - is indexed by, are carried
whatever they state ([section 5.2](#52-a2l)).
When no declaration states it, the object is exported. `export` **may** also be stated as
`null`, which counts as unstated. Two consumers can therefore never conflict over it, there
is no finding to invent for a disagreement between them, and the verdict does not depend on
which components an image happens to link. A dictionary that omits the `a2l` block
altogether therefore exports its objects, which is what makes an older or third party
dictionary readable without rewriting it.

##### 3.3.1.4 Description and condition

`description` is per declaration and free: two components **may** describe the same object
in their own words, and DDD does not compare the texts. The producer's text is the one that
reaches the generated C comment and the A2L long identifier; a consumer's text reaches no
output. `condition` is per declaration as well but **should** agree, and
`condition-mismatch` says so as a warning rather than an error, because components
guarded by legitimately different expressions occur in practice. Conditions are
compared as they are written, but for the spaces between their parts: `CFG_A>1` and
`CFG_A > 1` are one condition. A space that keeps two parts from being one counts, as in
`defined CFG_A`, and so does one within a character constant or a header's name. Every space
of a condition counts where a macro in it is given a header's name, as in `HAS(<a.h>)`, or a
sign follows a number that ends in `E`, as in `0x1E - 1`, since one may change there what C
reads. `A && B` and `B && A` are different conditions, because deciding their equivalence
would require a preprocessor, and a declaration stating no condition disagrees with one
stating some. A reference is held to the same agreement: an object that refers to another
one, a curve or a map to its axes and an axis to its input, **should** state the condition
the other one does, or a condition of its own over an unconditional one; `condition-mismatch`
says so, naming both, when the object referred to states a condition the referrer does not
state. The dictionary records the producer's condition on the object, and every declaration's
own condition with its declaring component.

#### 3.3.2 Naming a declared type

A definition states its datatype exactly once, as `datatype` or as `typename`: `datatype`
names one of the eleven base datatypes, and `typename` names a type the project declares, in
a types file or inside a component ([sections 3.7](#37-type-description) and
[3.2](#32-software-component-description)); stating both, or neither, is refused
(`schema`). Two keys are used rather than one union so that each key keeps a single meaning.
The published schema keeps `datatype` at exactly eleven values: an editor completes and
documents precisely them, and a mistyped `uint166` is refused as it is typed rather than
reported as a type nobody declares one build later. In addition, the use site tells a base
datatype from a declared type at a glance, which one key accepting both never could.

A `typename` **must not** spell a base datatype, compared without regard to case
(`schema`): a type called `uint16`, or `UINT16`, wears the name of a datatype it is not, and
every declaration naming it would read like a typo. Any other name is simply a name;
`Int16_t` is unambiguous, because the key already says that it is declared. The same rule
holds where a type is named into being, that is on the `name` of a types file entry. A
`typename` naming no type any file of the project declares is `unknown-type`, and the
nearest name is suggested: `unit16` receives the suggestion `uint16`.

Naming a type and then restating what it fixes is an error rather than an override, so that
the question "where is this object's unit written down" has exactly one answer.

A declaration naming a **scalar type** is an ordinary object whose datatype, unit,
conversion and limits come from the type. A declaration naming a **structure** is a
structured object: it generates one C object, and it reaches the A2L as one record per leaf
([section 2](#2-concepts)) that the format can describe - each member that holds a value, however
deep in the structure, but a `bits` member only in a run given `--image`
([section 5.2](#52-a2l)), and never a member of an external type, whose layout DDD does not know.

### 3.4 Conversions

```json
{ "kind": "identity" }
{ "kind": "linear", "factor": 0.25, "offset": -40.0 }
{ "kind": "enum", "name": "StateA_t", "enumerators": { "STATE_OFF": 0, "STATE_FAULT": 15 } }
{ "kind": "table", "interpolate": true, "default": -40,
  "points": [[0, -40], [1024, 25], [2048, 60], [4095, 150]] }
{ "kind": "string" }
```

- `identity` has no further keys.
- `linear` means `physical = raw * factor + offset`; `factor` defaults to 1.0 and **must
  not** be zero, `offset` defaults to 0.0, and both **must** be finite.
- `enum` requires an integer datatype. `name` is required: it is the C identifier of the
  generated `typedef enum`, the identity under which `enum-conflict` compares enumerator
  lists, and what the A2L names the `COMPU_VTAB` after, `VTAB_<name>`
  ([section 5.2](#52-a2l)). `enumerators` is required and non-empty;
  it **may** also be given as a list of `{"name", "value", "description"}` objects. The
  textual order of the enumerators counts in both forms: two declarations listing the same
  pairs in a different order disagree (`enum-conflict`). An enumerator name **must not**
  repeat within one conversion (`schema`), and every enumerator value **must** fit the
  datatype of the object naming the conversion and, even where that datatype would hold
  more, a 32 bit C `int`, the type C gives an enumerator (`init-invalid`); a value outside
  the datatype earns one finding, against the datatype. The variable itself is declared
  with its base datatype, never with the enum type; the `typedef enum` exists for the
  enumerators ([section 5.1](#51-c-code)). An enum converts nothing: physical and raw value
  coincide, so the limits of an enum object, stated or derived, lie within the span of its
  enumerators (`limits-out-of-range`): derived, they are the smallest and the largest of them,
  and stated ones need name no enumerator.
- `table` lists raw values beside the physical ones they stand for, where no `factor` and
  `offset` describe them: a conversion table, which this item calls the table. `points` is required:
  pairs of a raw value and its physical value, one at least and 65,535 at most, which is as many as
  the A2L counts, the raw values rising strictly from one point to the next. `interpolate`
  is required as well, since the points do not say which is meant. `true` reads a raw value between
  two points on the line through them, worked out exactly on the numbers as written and rounded
  once, and takes at least two points; `false` reads the points alone, and takes an integer
  datatype, as an enum does. `default` is optional: the physical value a calibration tool shows for
  a raw value the table does not cover, which is one outside the points or, where `interpolate` is
  `false`, one that is no point. Each of these numbers is finite and written as a number: neither
  text nor `true` stands for one. A table that breaks one of these rules is `schema`. Every raw
  value listed **must** be one the storage holds (`init-invalid`), and the table of a calibration
  object the A2L carries **must** lead back from each physical value to one raw value
  (`table-not-invertible`). The limits of an object that states none are the least and the greatest
  physical value of the points; the `default` stays out of them, since a tool shows it and never
  writes it. The generated C declares the object as it would under the identity
  ([section 5.1](#51-c-code)), and the A2L carries the points ([section 5.2](#52-a2l)).
- `string` reads a one dimensional array of `uint8` or `sint8` as text, one byte per
  character. A conversion is a string only where `kind` says so: it has no key of its own
  to be inferred from, and a conversion stating nothing is the identity rather than a
  string. It sits on a `measurement` or a `value_block` stating exactly one
  dimension, on a `value` member of one dimension ([section 3.7](#37-type-description)), or
  on a scalar type, whose declarations and members then state the dimension. Any other
  datatype, kind or shape, a `bits` member, and a `unit`, `limits` or `a2l.format` beside
  it are `schema`, where they are written; for a declaration or member naming a string
  type, at that declaration or member, with a note at the type. Physical and raw value
  coincide, so the limits of a string are the raw range of its datatype. An array of
  strings is written as an array of structures with a string member, because the A2L
  format has no string arrays.
- `kind` **may** be omitted, unlike the `kind` of a definition, because the other keys
  decide it: a conversion stating `enumerators` or `name` is an `enum`, one stating
  `factor` or `offset` is `linear`, one stating `points` or `interpolate` is a `table`, and
  one stating nothing, `{}`, is the identity; a `string` is never inferred. Unknown keys are
  rejected here as everywhere, so a conversion cannot match two kinds at once.

A conversion **must** be stated wherever the datatype is stated as `datatype`, that is on a
definition, on a member and on a scalar type, although the identity would be derivable
(`schema`). That it is derivable is exactly why it is asked for: raw equalling physical is
an engineering claim about the data, not a formatting accident, and a forgotten scaling on
a fixed point value displays raw counts without any visible failure. A definition or
member naming a `typename` states no conversion, because the type fixes it
([section 3.3.2](#332-naming-a-declared-type)).

`linear` with `factor` 1 and `offset` 0 is not the identity: conversions compare as written
(`definition-mismatch`), and the A2L carries what was written, a `RAT_FUNC` against an
`IDENTICAL` ([section 5.2](#52-a2l)). One mapping, spelled two ways, is a disagreement
about the spelling, and the spelling is what every consumer's tooling sees. Two conversion
tables are one where they state the same `interpolate`, the same `default` and the same points,
each a number and not a spelling, `60` and `60.0` alike; a point more on the line through its
neighbours makes another.

An enum has one list of enumerators, however many declarations state it, and every output carries
that one: the generated header, the dictionary, for each object under the enum as for the enum
itself, and the A2L, in its `COMPU_VTAB` and in the limits nobody states. Where declarations state
different enumerators, which is `enum-conflict`, it is the list of the enum's first declaration,
whether or not the check is relaxed: a declared type's before a component's, the types in the order
of their names, by code point, the components in load order
([section 3.3.1](#331-one-object-several-declarations)), and within a type or a component as it is
written. Between two components the order of the includes does decide there. Among the declarations
that state that list, its descriptions are those of the one that documents the most enumerators, the
count of stated enumerator descriptions deciding and their texts breaking ties - the descriptions
are compared enumerator by enumerator, by code point, and the declaration whose first differing text
sorts later is carried - so that they do not depend on the order in which the project includes its
components.

An object is held to that list whatever its own declaration states, and whether or not
`enum-conflict` is relaxed: its storage **must** hold every value of the list (`init-invalid`), its
stated limits lie within the span of the list (`limits-out-of-range`), and so does its initial value
where nobody states limits (`init-outside-limits`). A declaration that states another list answers
for the values written there as well, as the first one does for its own (`init-invalid`,
`enum-duplicate-value`).

### 3.5 Memory placement

Each data object of an embedded project lives in a memory with a character of its own, such
as RAM, flash, calibratable ROM behind an emulation overlay, or non-volatile memory (NVM),
and the linker places the object there by section. DDD carries that placement: a `sections` file declares the
sections a project uses, as an includable vocabulary like the units file
([section 3.8](#38-unit-vocabulary)), and a definition names one of them.

```json
{
  "sections": [
    { "section": ".data", "access": "read-write", "alignment": 4 },
    { "section": ".calib", "access": "read-only", "alignment": 4,
      "description": "calibration flash, tool writable through the emulation overlay" },
    { "section": ".nvm", "access": "read-write", "alignment": 8 }
  ]
}
```

A sections file **may** declare no section; it loads, and is `empty-vocabulary`.

- `"section"` (required): the name as the linker script spells it. It is a linker name
  rather than a C identifier, so `.calib` is a normal spelling, and it contains no
  whitespace, only letters, digits, `.`, `_` and `$`, because the generated C writes it
  into a string literal (`schema`). A section is declared exactly once: every declaration but
  the one kept ([section 4](#4-consistency-checks)), whether it appears in the same file or in
  another, is `duplicate-section`, with a note at the one kept.
- `"access"` (required): `read-write` or `read-only`, from the point of view of the running
  software. Whether a calibration tool can write a read-only section, for example through
  an emulation overlay or a calibratable flash, is a property of the target and is
  deliberately not modelled: DDD cannot tell a plain ROM from a calibratable one, and the object's
  `volatile` already states what the software has to assume
  ([section 3.3](#33-data-object-definition)).
- `"alignment"` (required): the alignment the section guarantees, in bytes, a power of two.
- `"description"` (optional): free text.

A definition **may** then state its `section`, a storage key like `init`
([section 3.3.1.2](#3312-storage)): the producer states it, a consumer stating one claims
storage it does not own (`consumer-storage`), and a structured object is placed whole, its
members having no placement of their own for the same reason they carry no `volatile`. A
`section` names a declared section the way a `typename` names a declared type: it is
spelled the way a declaration spells it, so a name no sections file could ever declare
is `schema` where it is written, and naming one
that no file declares is `unknown-section`, with the nearest name suggested; there is
no free text fallback, because a section without declared properties would be a name the
checks can say nothing about. An object without a `section` is placed by the toolchain's
defaults, which is what makes the vocabulary adoptable gradually.

Two checks tie placement to what the description already says. A measurement is written by
the software, so placing one in a `read-only` section is `section-access`. A `read-write`
section takes calibration data, `const` data in RAM being a mirrored calibration, but not
beside a measurement: the example templates define calibration data `const` and a measurement
without it, and gcc and clang refuse a `const` and a writable object in one section, a section
type conflict. So a calibration object placed in a `read-write` section that also holds a
measurement is `section-access` too, at its `section`, naming that measurement; a project
whose templates spell the qualifier otherwise relaxes the check. A reader's `section`, which
`consumer-storage` refuses, places nothing, so it is not weighed in the pair. An object whose
datatype needs stricter alignment than its section guarantees is `section-alignment`. The
need of a base datatype is its size in bytes, `boolean` counting one; an array needs what
its element needs; a structure the strictest of its members, nested structures included. A
structure reaching an external type, whose alignment DDD cannot see, or one that nests
itself, has no known need and earns no `section-alignment`. The compiler's word is final,
because reading the real layout back is what the address information of
[section 6](#6-address-information) is for.

The generated C carries the placement in whatever spelling the toolchain wants, such as an
`__attribute__((section(...)))` or a pragma; the spelling is left to the templates, exactly
as the rest of the house style is ([section 5.1](#51-c-code)): DDD resolves the section name
per object, the dictionary records it, and the templates receive both the name on every
placed object and the objects grouped per section, ordered strictest alignment first with
names breaking ties, so that data of one section packs without padding. The example
templates spell the GCC attribute. Describing the layout in the A2L with `MEMORY_SEGMENT`
is *planned*: a segment's address and size exist only after linking, so they will arrive
with the address information rather than being restated in the vocabulary, because the
linker script already owns them and a copy would drift. The
`MOD_PAR` block that will carry them already exists for the constant vocabulary
([section 5.2](#52-a2l)).

### 3.6 Build record

A build knows two things that no description file records: which project description DDD is
run on, and under which severity policy. In the collected mode of the CMake integration
([section 7.1](#71-build-system-integration)) the project description is not even in the
source tree: it is assembled in the build directory out of the C link closure, so which
components belong together is a property of the build rather than of any authored file. A build **shall** therefore write a record of how it runs DDD (`ddd build-info`), so
that a tool outside the build can check exactly what the build checks instead of
re-deriving a project from the file tree and guessing at the severities. The language
server of [section 7.2](#72-editor-integration) is the reader this record exists for, and
the browser interface (`ddd gui`, [section 7](#7-tool-interface)) reads it the same way.

The file is named `ddd-build.json` and lives beside the artefacts of the target that wrote
it. `ddd build-info` writes wherever its `-o` argument points; `ddd-build.json` is the
name under which the language server searches ([section 7.2](#72-editor-integration)), so
a record that wants to be found keeps it. It is deliberately *not* named `*.ddd.json`: that extension means a DDD description
file, `file-extension` enforces it, and `file-kind` would then reject this content for
having none of the top level keys that say what a description is. It is a document *about* a
project rather than a description of one.

| key | meaning |
| --- | --- |
| `format` | version of this document format, raised only when its shape changes; `1`, or `2` for a record with an `origin`, which is the highest this version understands |
| `project` | absolute path of the project description the build runs DDD on; absolute because this file lives in the build tree while the project need not |
| `image` | the build target the record was written for, by name, for example `firmware.elf`; a component linked into both a firmware and a test binary belongs to two projects, which need not agree about it. Optional on the command line (`--image` of `ddd build-info`, which names a target and is not the `--image` of `ddd generate`, the path of a linked image, [section 6](#6-address-information)) and written as the empty string `""`, never as `null`, when no target is named; the build integration of [section 7.1](#71-build-system-integration) always names one |
| `origin` | present only for a project description given to the build as `PROJECT`, a file somebody wrote and the build only reads, and then `given`; `ddd build-info` takes it as `--origin` and writes it for `given` alone, and the CMake integration passes the one of the mode `ddd_generate` was called in. A record of a description the build collected out of the C link closure, and writes again at every configure, has no such key, as no record of format `1` has; `collected` is what `--origin` says for it and what a record without the key is read as everywhere, and is never written |
| `strict` | whether the build reports warnings as errors |
| `severity` | the severity overrides the build applies, as `check=severity` ([section 4](#4-consistency-checks)), in the order given |

The `origin` key is what lets a tool tell a description the build writes from one it was given:
where `ddd_generate` is given a `PROJECT` and an `OUTPUT_DIRECTORY` that is the description's own
directory, the record lies beside a hand-written project and names it. The browser interface edits a
project whose record says `given` and refuses a change to any other named by its record, the next
configure writing a collected description again; a record beside a description that does not read as
one, a write of it cut short among them, cannot say whether the build writes it, and the interface
refuses a change to that description too, naming the record, until the record reads. A record
without the key is read as `collected`, which is what it was taken for before the key existed:
reading it as `given` would open every build made before to edits the next configure undoes, and a
project given with such a record beside it stays refused until the build is configured again. An
undo is held to none of these refusals: it puts the files of its change back as that change found
them ([section 7.4](#74-browser-interface)). The key is named `origin` and not `description`, which
is a declaration's free text in the description files
([section 3.2](#32-software-component-description)).

The key is written for a given description alone, and that record is stamped `2`: the record is
a closed object, so a reader that does not know the key fails the record. A DDD from 0.11.0 on
declines a record stamped past its format as written by a newer DDD and says so, and an older one
skips it in silence, as it skips any record it cannot validate. The record of a collected
description keeps the shape of format `1` and is stamped `1`, which every DDD that read a record
before reads still, so what this costs is a given description's record alone. A reader of this
version reads a record of format `1` and of format `2` alike.

The path in `project` is recorded and never checked when the record is written: in the
collected mode the description is produced at the end of the configure run, after the
process that writes this file, so requiring it to exist would fail every first configure.

Unlike the description formats and the data dictionary, this document has no published JSON
schema. Nobody authors it: a build writes it and a tool reads it, so a schema would serve
neither an editor nor an author. Its `format` key is what a reader checks instead: a whole
number of at least 1, so that `0`, `-1`, `"1"` and `true` are no format, and a record it
does not understand, those included, is one it declines rather than misreads.

### 3.7 Type description

A `types` file declares the types a project names, so that components agree by naming
rather than by each copying out the same answer. A component **may** instead declare the
types it publishes inside its own description, with entries of exactly this form
([section 3.2](#32-software-component-description)); a types file of its own is the home
of types shared between components. It is listed in the `includes` of a
project ([section 3.1](#31-project-description)) like a component file, and only there:
handed to the tool as the root of a run, it is refused, with a hint that it belongs in a
project's `includes`. It is recognised by its top level key: `types`, a list of entries,
each stating its `type`: `scalar`, `struct` or `external`. The list **may** be empty; such a file
loads, and is `empty-vocabulary`.

```json
{
  "types": [
    {
      "type": "scalar",
      "name": "Temperature_t",
      "datatype": "uint16",
      "unit": "degC",
      "conversion": { "kind": "linear", "factor": 0.1, "offset": -40.0 }
    },
    {
      "type": "external",
      "name": "DriverStatus_t",
      "header": "my_driver.h"
    },
    {
      "type": "struct",
      "name": "Inlet_t",
      "members": [
        { "name": "raw", "member": "value", "datatype": "uint16", "conversion": {}, "dimensions": [4] },
        { "name": "latest", "member": "value", "typename": "Temperature_t" },
        { "name": "status", "member": "value", "typename": "DriverStatus_t" },
        { "name": "ready", "member": "bits", "datatype": "uint8", "conversion": {}, "bits": 2 }
      ]
    }
  ]
}
```

- A **scalar** type fixes `datatype`, `unit`, `conversion` and `limits`, which is exactly
  what makes two declarations interchangeable, and nothing else; `name`, `datatype` and
  `conversion` are required, `unit`, `limits` and `description` are optional. It **may**
  carry a `string` conversion, under the rules of [section 3.4](#34-conversions), the
  length being the naming declaration's or member's to state. `kind`, `dimensions`,
  `init`, `volatile` and `a2l` stay on the declaration, because two
  measurements of one type can differ in whether an interrupt writes one of them. Its
  `datatype` is a base datatype: a scalar type cannot be declared in terms of a second
  one, so a chain of aliases, and with it a scalar cycle, cannot be written at all. Its
  `limits`, its enumerators and the raw values of its conversion table are checked where the type is
  declared, once and whether or not any declaration names it: `limits-out-of-range` at its
  `limits`, and the names and values of an enum or the raw values of a conversion table at its
  `conversion`; its enum reaches the types header on the same terms as a structure member's
  ([section 5.1](#51-c-code)). A declaration naming the type restates none of what the type
  fixes ([section 3.3.2](#332-naming-a-declared-type)), so what is checked there is what it
  adds of its own, its `init`, and what its `kind` asks of the type's conversion table
  (`table-not-invertible`).
- A **struct** type declares `members` (required and non-empty), in the order they are
  laid out; `description` is optional. Two members of one structure **must not** share a
  name (`schema`). Every member states `name`, `member` and its datatype, as `datatype` or
  as `typename`, and beside a `datatype` also its `conversion` (required); a member's
  `description` is optional as well. `member` says which of two forms the member has. A `value`
  member holds a base `datatype` or a declared `typename`, optionally as an array
  (`dimensions`). A `bits` member holds a base integer `datatype` (a declared type carries no
  bitfield) and a width (`bits`, required there) of at least one bit and at most what that
  datatype holds; a `bits` member takes no `dimensions`, and a `value` member no `bits`. A
  `value` member under a `string` conversion, stated or fixed by the scalar type it names,
  states exactly one dimension, and a `bits` member carries no string (`schema`).
- An **external** type names a C type that DDD does not declare: `name` (required) is the
  type's C identifier, which `reserved-identifier` holds to the C keywords alone, since the
  header declares it ([section 4](#4-consistency-checks)): `size_t` from `<stddef.h>` is a
  name an entry may take. `header` (required) is the header that defines it, spelled as
  the generated `#include` writes it, `"my_driver.h"` for the quoted form and
  `"<os_types.h>"` for the angle form; a spelling containing whitespace, a quote inside
  the name, or angle brackets that do not wrap the whole name is `schema`. `description`
  is optional. DDD generates no typedef for an external type and knows neither its layout
  nor its meaning: only a structure member **may** name it, and a definition naming one is
  `type-kind`.

Two entries of one file **must not** share a name (`schema`); the same name declared by
two files is `duplicate-type` ([section 4](#4-consistency-checks)).

A structure nests at most 64 levels; a deeper one is `schema` at the type that crosses the
limit. One level is one structure: a structure whose members all hold values is one level
deep, and one nesting an *n* level structure is *n* + 1, a member naming a scalar or an
external type adding none. The type the finding sits at is the innermost one that is
already over the limit, and every type nesting it is unusable for the same reason, so a
declaration naming any of them is dropped.

An array of structures contributes at most 100 000 leaves, because the dictionary holds one entry
per leaf and the A2L holds one per leaf it is able to describe. A leaf is one member of one element
that holds a value, a `value` member or a `bits` one: a member holding a value is one leaf however
many dimensions it has, since an array of values is described by a single `MATRIX_DIM`, a member
naming an external type is none, and a member nesting a structure contributes that structure's
leaves once per element of the member. A structure of more leaves than the limit is `schema` where
it is declared, at the innermost type that is already over it and with every type nesting it
unusable for the same reason, exactly as a structure nesting too deep is; a declaration whose
elements times the leaves of its structure are more is `schema` at its `dimensions`, and is dropped.

A member's shape is held to the limits of a declaration's
([section 3.3](#33-data-object-definition)), at most 64 dimensions and 10 000 000 elements,
counted over the member alone and not over the variables of its structure, which their own
shapes and the leaves bound. A longer or a larger one is `schema` at the member's
`dimensions`, whether or not anything declares a variable of the structure, and the structure
is unusable, as is every type nesting it, so a declaration naming any of them is dropped. A
structure that has no leaf, every member below it opaque, is not spread out at all, whether a
member nests it or a declaration names it: it would add nothing at any of its elements.

A member naming an external type is opaque bytes: it **must not** state `unit`,
`conversion`, `limits` or an `a2l` block (`schema`), because DDD does not check meaning it
cannot see, and no A2L record exists for the block to shape. It **may** carry
`dimensions`. The member reaches the generated structure verbatim, through the header the
type names.

A member says what its bytes mean as well as where they are: it carries `unit`,
`conversion` and `limits` of its own, or it names a scalar type that fixes them, never
both. Its `a2l` block stays its own either way, because a scalar type fixes what a value
means, not how a tool displays it. A member carries no `init` and no `volatile`, which
belong to a declaration rather than to a type, and no `kind`: a storage class qualifies a
whole C object, so the declaration decides, and a structure mixing measured and calibrated
members is not something this format can express.

A declaration naming a structure is a `measurement` or a `parameter`, the two kinds that
are plain storage; a `value_block`, `curve`, `map` or `axis` refers to other objects or is
an array of one datatype, and a structure is neither (`type-kind`). A structured
measurement **may** carry `dimensions`: an array of structures contributes its members once
per element, each at its own path. A declaration naming a structure **must not** carry
`init` (`type-kind`): an initial value spelled out per member would restate the structure
the type already fixes, so a structured object is zero initialised, and its values are put
there by the running system, by the starting code for a measurement and by the calibration
tool for a parameter. Of its `a2l` block, `export` decides for the whole object
([section 3.3.1](#331-one-object-several-declarations)) and each member's own `export` for
the member. The `a2l` block of a member that names a structure is honoured for every record
below it: `export: false` keeps the whole subtree out of the A2L, in every instance of the
type, and nothing deeper brings a leaf back, an inner `export: true` included; `format`
reaches each leaf below; a `display_identifier` on it stands for that member's own segment
of the path of each record below it, so `V[1].j.b` with `j` displayed `J` is displayed
`V[1].J.b`, and the identifiers of several members compose, `V.J[0].Inner.x` for `j` displayed
`J` and `n` below it `Inner`. A leaf's own `display_identifier`, on a member that names no
structure, is written as stated and is not composed into a path, so the elements of an array
of structures share it. Where a deeper member states its own `format`, it wins for its own
subtree, and a `format` does not reach a string. Each identifier a member states is held as
a name is (`a2l-keyword`, and `a2l-unrepresentable` for a part past `MAX_PARTIAL_IDENT` and for
a composed identifier past `MAX_IDENT`), at the member that states it. Two members displayed
alike give records alike, and DDD does not warn of it, as it does not of two leaves so
displayed. One stated on the declaration of a structured object, and a `format` stated there,
are neither refused nor used: the dictionary's instance record carries each as the declaration
wrote it ([section 5.3](#53-data-dictionary)), and the A2L, whose records are the members, writes
neither anywhere.

Bit positions and member offsets are not stated, and this specification will not add them.
C leaves both to the compiler, so DDD reads them back out of the build rather than
predicting them, which is why the address map of
[section 6](#6-address-information) is keyed on access paths. The limits
of a bitfield do follow from its stated width, because offering a two bit field over the
whole range of the word carrying it would invite a value the field cannot hold. The range of
the width - 0 .. 2^w - 1 for a field of w bits, and -2^(w-1) .. 2^(w-1) - 1 under a signed
datatype - stands for the range of the datatype wherever a rule weighs a value against it: the
enumerators of an enum on the member and the raw values of its conversion table (`init-invalid`),
and the limits it states (`limits-out-of-range`).

### 3.8 Unit vocabulary

A `units` file declares the units a project spells, so that one quantity cannot drift into
two spellings. `unit` is free text wherever it is written, because DDD cannot know that
`Nm` and `newton_meter` mean the same thing, and without a vocabulary the drift is
invisible: each object agrees with itself, the A2L grows one `COMPU_METHOD` per spelling
([section 5.2](#52-a2l)), and the calibration tool shows two units for one quantity.

```json
{
  "units": [
    "rpm",
    { "unit": "Nm", "description": "torque, newton metre" },
    { "unit": "degC", "description": "temperature" }
  ]
}
```

The file is listed in the `includes` of a project ([section 3.1](#31-project-description))
like a types file, and only there: handed to the tool as the root of a run, it is refused,
with a hint that it belongs in a project's `includes`. The file **may** declare no unit; it
loads, and is `empty-vocabulary`. An entry is a bare spelling, or an object
adding a `description`, which is where the meaning of a unit is written down once, instead
of being implied by every object that happens to use it. An empty spelling is `schema`.
Case counts: `mV` and `MV` are different units. A unit is declared exactly once: every
declaration but the one kept ([section 4](#4-consistency-checks)), whether it appears in the
same file or in another, is `duplicate-unit`, with a note at the one kept.

Declaring the vocabulary is opt-in: a project without a units file keeps its units free. A
units file opts the project in whatever it declares, one declaring nothing included, and then
every stated unit, whether on a definition, on a structure member or on a scalar type, is
checked where it is written (`unknown-unit`), with the nearest declared spelling suggested.
The file decides rather than what it lists, so that taking out a unit nothing states never
changes what is checked. The empty unit is always allowed: a dimensionless value states no
unit rather than a spelling of one.

### 3.9 Constant vocabulary

A `constants` file declares named numbers, so that a number the project depends on lives in
one place and is shared by name. A component **may** instead declare the constants it publishes inside
its own description, with entries of exactly this form
([section 3.2](#32-software-component-description)); a constants file of its own is the
home of constants shared between components. An array dimension is commonly a named
constant of the C project, stated once and used by every loop that walks the array; a bare number in a description
restates that constant and drifts from it silently. The file is an includable vocabulary
like the units file ([section 3.8](#38-unit-vocabulary)): it is listed in the `includes`
of a project ([section 3.1](#31-project-description)) and only there, and handed to the
tool as the root of a run it is refused, with a hint that it belongs in a project's
`includes`. The file **may** declare no constant; it loads, and is `empty-vocabulary`.

```json
{
  "constants": [
    { "name": "PRESSURE_CELLS", "value": 8, "description": "cells of the pressure manifold" },
    { "name": "AXIS_POINTS", "value": 16 }
  ]
}
```

- `"name"` (required): a C identifier. The name reaches the generated C, so the length cap
  of [section 3.3](#33-data-object-definition), `reserved-identifier` and `name-collision`
  apply to it. A constant is declared exactly once: every declaration of its name but the
  one kept ([section 4](#4-consistency-checks)), whether it appears in the same file or in
  another, is `duplicate-constant`, with a note at the one kept.
- `"value"` (required): a number, written as one - a whole number of either sign that a 64
  bit target can hold, signed or unsigned, or a finite number written with a fraction. How
  the number is written decides which it is: `2` is a whole number, and anything carrying a
  decimal point or an exponent is fractional, so `2.0` and `1e3` both are - which is why a
  shape naming `1e1` is `dimension-value`. What the outputs carry is the number in its
  shortest spelling that reads back as the same number, a whole number without a point and
  any other with a point or an exponent: `2.50` reaches the C and the A2L as `2.5` and `1e3`
  as `1000.0`. The C gives a whole number the suffix its range asks for - none from `-2147483648`
  to `2147483647`, `LL` past that up to the ends of 64 bits signed, `ULL` above them - so
  `2147483648` reaches it as `2147483648LL` and `18446744073709551615` as
  `18446744073709551615ULL`, and the smallest 64 bit signed number as
  `(-9223372036854775807LL - 1)`, since C has no literal for it. The A2L carries the
  spelling alone, as the text of a `SYSTEM_CONSTANT`. So the author picks the type a template
  emits, not its format, and a delivery that turns a whole number into a fractional one, or the
  reverse, has changed the constant ([section 4.1](#41-comparing-two-deliveries)).
  Every declared constant reaches the outputs whether or not a shape names it - one
  `SYSTEM_CONSTANT` each in the A2L, and the whole vocabulary handed to the C templates - so
  a gain, an offset or a count of zero belongs here as much as a size does. The value is a
  literal only: an expression would put a parser and an evaluation order into a
  description format, and a constant cannot name another constant, for the reason a scalar
  type cannot be declared in terms of a second one
  ([section 3.7](#37-type-description)): what cannot be written cannot cycle.
- `"description"` (optional): free text.

A shape then names a constant where it would state a number: an entry of `dimensions`, or
the `size` of an axis, is either an integer or the name of a declared constant
([section 3.3](#33-data-object-definition)), and a list mixes the two freely. Naming a
constant that no file of the project declares is `unknown-constant`, with the nearest name
suggested. A constant a shape names **must** be a whole number of at least 1, the rule a
dimension written as a literal obeys; naming one that is not is `dimension-value`, reported
where the name is written. The rule is checked there rather than on the declaration because
only that use needs it: a constant nothing dimensions is any number. Either finding drops the
declaration, as a typename naming no type does. A structure member's `dimensions` **may**
name a constant as well, and both findings are then reported at the member; either one there
makes the whole type unusable, the way a member naming an unknown type does - a member of no
known length leaves the structure without a size - so every declaration naming that type is
dropped as well ([section 3.7](#37-type-description)). A name and
its value are different spellings of one size: declarations of one object **must** agree on
the spelling (`definition-mismatch`), exactly as conversions compare as written
([section 3.4](#34-conversions)), because the spelling is what reaches every consumer's
header. In a delivery comparison a dimension likewise compares as its spelling and its
value ([section 4.1](#41-comparing-two-deliveries)); a baseline archived before the
dictionary carried spellings states none, so against it the values alone compare, exactly
as an unstated answer defers everywhere else.

A declaration whose shape does not resolve is dropped from the resolved dictionary
whatever severity the finding is reported with; its shape independent validity, such as an
initial value against its datatype, is still checked.

The generated C renders a constant-dimensioned object by the constant's name, and the
templates receive the declared constants to emit ([section 5.1](#51-c-code)); the A2L
states one `SYSTEM_CONSTANT` per declared constant and resolved numbers in every record
([section 5.2](#52-a2l)).

### 3.10 Measurement rasters

A calibration tool measuring over XCP receives values in a *DAQ event*, and each event belongs
to a task of the running software. A `rasters` file declares the events a target offers; a
measurement names the one it is updated in, and the A2L carries that event so that the tool
preselects it.

```json
{
  "rasters": [
    { "raster": "10ms", "event": 1, "cycle": "10ms", "description": "control task" },
    { "raster": "crank", "event": 3, "description": "crank synchronous, not cyclic" }
  ]
}
```

A rasters file **may** declare no raster; it loads, and is `empty-vocabulary`.

`raster` is the name a definition refers to and the short name of the XCP event, so it is at
most eight characters, all of them printable ASCII and none of them a space - the width of
that field in the A2L, in bytes rather than characters, not a
limit of the protocol, which length-prefixes an event channel name and carries far more. A
longer one is refused rather than shortened (`schema`), because two names shortened to the
same eight would collide in a calibration tool instead of here. No file DDD writes carries an event
name: the XCP block that would name one is *planned* ([section 5.2](#52-a2l)). The limit applies
anyway, so that a rasters file written today still loads once that block is written. `event` is
the event channel number the target's XCP configuration assigned, in `0 .. 0xFFFF` and
distinct across the project: two rasters claiming one number is `duplicate-event`. `cycle` is
the period, written as digits with one of the units `ns`, `us`, `ms`, `s` straight after them -
lower case, no sign, no fraction and no space, `1500us` rather than `1.5ms` - and it **must** be a
period XCP carries (`schema`) - a count of 1 to 255 times a decade from 1 ns to 1 s, so
`1500us` is one and `1234ms` is not. It is optional, and an event without one is not cyclic.
Declaring a raster twice, in one file or across files, is `duplicate-raster`.

Like a memory section ([section 3.5](#35-memory-placement)) and unlike a unit, a raster is a name
rather than a spelling, and it obeys the declaration's own rule - eight printable ASCII characters
at most, no space - so a name no rasters file could declare is `schema` where it is written: naming
one no file declares is `unknown-raster` whether or not a rasters file exists, because an event
nothing describes is a name the A2L could only write as a number nobody chose. The vocabulary is
project wide and has no place inside a component, an event channel number being a property of the
target's XCP configuration rather than of any component that measures.

A definition states its `raster`, and a component states one default for everything it
produces. The resolution has two levels: the producing declaration's key, else the producing
component's default, else nothing - and a measurement that resolves to nothing reaches the A2L
without an `IF_DATA` section. There is no project wide level, because one image mixes
components running at different rates and such a default would be wrong for most of them.

The raster follows the producer, since it is the producing task that updates the value. A
consumer stating one is refused as `consumer-raster`, the way it is refused for `init` and
`section`, and a consumer's own default never applies to a variable it merely reads. No DAQ
list carries a calibration object, so a `raster` stated on one is `raster-kind`, while a
component default that happens to cover one does not apply to it. An `input` declaration of
a calibration object stating a `raster` earns both `consumer-raster` and `raster-kind`,
because both rules are broken. An instance carries one raster for the whole object
and every member inherits it.

### 3.11 Plugins

DDD is generic, and a project regularly needs one more thing per variable that is true of
that project and of no other. A **plugin** is how the project adds it without DDD learning
it: a python module the project names, owning one `extensions` block on a definition and
one on the project, and contributing checks, comparison rules and an artefact of its own.

```json
{
  "project": {
    "name": "LayoutDevice",
    "includes": ["storage.ddd.json"],
    "plugins": ["../plugins/ddd_layout.py"],
    "extensions": { "layout": { "max_key": 4095 } }
  }
}
```

- `"plugins"` (optional): module spellings, each a `.py` path relative to this file or a
  dotted module name imported from the environment. A plugin acts on a project because the
  project names it, never because it is installed. A sub-project **may** name plugins too;
  the set in play is the union, because the blocks a plugin interprets may sit in any
  component, and the hooks run in the order the project files name the plugins, a module
  named twice keeping its first place. Naming a plugin runs its module: with each command
  that loads the project, and in the language server at each check of the project, whichever
  file was opened, saved or changed on disk, and whenever the server reads the project
  description to find out whether it includes a file it checks
  ([section 7.2](#72-editor-integration)). `ddd id --assign` and `ddd build-info` load no
  project, so neither runs a plugin. A run given `--no-plugins`
  ([section 7](#7-tool-interface)) runs none: no module a description names is imported, and
  each entry of a `plugins` list is reported as `plugin-skipped`, a warning, at the entry
  ([section 4](#4-consistency-checks)), so that plugin's checks do not run and its blocks are
  not validated. A read that skipped one - each side of a comparison being a read of its own -
  carries a block naming no loaded plugin into the dictionary as written rather than reporting
  it as `unknown-extension`, since which plugin owns a block is known only once the plugins are
  imported, and the dictionary's `plugins` names none that was skipped. A module is imported
  once per process; an edit
  takes effect in the next run, and in the editor and in `ddd gui` after the server is
  restarted, which `ddd gui` says meanwhile with `plugin-changed` on the file of a plugin
  named by its path. A module a plugin imports is not watched, and a plugin named as a
  module is not compared, so an edit of either takes the restart unsaid. A thread meeting a
  module while another imports it waits for that import to end, so that it is handed the
  whole module, never one half run. A module
  that cannot be found is `plugin-not-found`, and so is a `.py` path the system refuses to
  resolve, one holding a NUL for instance; one that raises, or exits the interpreter, during
  import, whatever it raises but the user's own interrupt, or whose `PLUGIN` cannot be read
  because the module raises when asked for it, exposes no `PLUGIN`, exposes a malformed one, or
  claims a name another plugin already has is `plugin-invalid`. A plugin's `name` matches
  `[a-z][a-z0-9_]*` as a whole, a name ending in a newline matching none, and
  is none of `c`, `a2l` and `all`, which `ddd generate` already takes: the two built-in
  artefacts and `all`; each check identifier it registers is `<name>/<check>` with
  `<check>` matching `[a-z][a-z0-9]*(-[a-z0-9]+)*`, as a whole.
  Malformed means: no `PLUGIN`, a `PLUGIN` that is not a `Plugin`, a name outside the
  grammar or reserved, a check identifier outside its grammar, a check registered twice, or a
  check whose default severity is no `Severity` - `"warning"` is a string - which its
  `CheckInfo` refuses as it is made, so that the module making it fails to import, with the
  reason. `plugin-not-found` and `plugin-invalid` have a fixed severity, because a project
  cannot be interpreted without the plugins it names.
- `"extensions"` (optional): the settings of each plugin, keyed by plugin name - a key
  outside the `[a-z][a-z0-9_]*` a plugin's `name` matches is one no plugin could claim, and
  is `schema` - validated
  against the plugin's project model with defaults filled in. A plugin with a project model
  and no stated settings is validated as if the project stated `{}`, so a setting the plugin
  requires and the project omits is `schema`, located where the block would be written; a
  block stated for a plugin that declares no project model is `schema` as well, as any
  unknown key is. A project block keyed by a name no loaded plugin has is
  `unknown-extension`, as on a definition. Stated by one project file; a second file stating
  a plugin's settings is `schema`, with a note at the first.

A definition states its block under the same key, `"extensions": {"layout": {"key": 12,
"version": 3}}`, on any kind, and therefore on an instance of a declared type. Only the
producing declaration states one: an `input` stating a block is `consumer-extension`, on
the reasoning that makes `init`, `section` and `id` producer keys, and this is what keeps
`definition-mismatch` out of it, since there is never a second block to disagree with. A
block is validated against the model of the plugin that owns it, in one pass once every file
is read, and a failure is `schema` at the failing key inside the block, as is a block for a
loaded plugin that declares no model for a definition. A block naming no
loaded plugin is `unknown-extension`, an error; relaxing it is how a project carries a block
no installed plugin interprets, which then reaches the dictionary as written. The check
needs every component, because a component read on its own sees no plugin list. A block,
on a definition or on the project, holds only what the dictionary carries, whoever reads it:
a number too large for the parser's floating point, such as `1e400`, which reads as infinity,
and a whole number past 64 bits are each `schema` where they are written, and a block nesting
more than 64 levels of arrays and objects, its own among them, is `schema` at the block - the
bound and the depth an `init` is held to ([section 3.3](#33-data-object-definition)). Each is
refused before the plugin's model reads the block, and in a read that runs no plugin as well.

A plugin module exposes `PLUGIN`, a `ddd.plugins.Plugin` with a `name`, optional pydantic
models for the two blocks, the `CheckInfo` entries it reports - each identifier spelled
`<name>/<check>`, so that a plugin cannot shadow a built-in check and a severity override
targets it as `-W layout/duplicate-key=warning` - and three optional hooks, each receiving
one context object: `check`, run at the end of every analysis over the resolved dictionary
with the settings, the diagnostic bag and a locator that answers where an object's producing
declaration is written; `compare`, run after the built-in comparison with both dictionaries;
and `backend`, returning a backend selected as `ddd generate <name>` and run by
`ddd generate all` after the built-in backends, in the order the project names the plugins
([section 7](#7-tool-interface)). A backend's files lie inside the output directory, which
it is handed resolved; one that names a path outside it, or a path another artefact writes,
is a usage error before anything is written. The files of a plugin's backend are recorded in
the manifest of the output directory ([section 5](#5-generated-artefacts)) under the plugin's
name, whatever name the backend gives itself: a backend calling itself `c` keeps nothing under
`c`, and a run that produces the plugin takes none of the c sources back. A hook reports through
the bag exactly as a built-in check does, and a hook that raises, or exits the interpreter rather
than returning, is a usage error naming the plugin and the hook; the language server, which has
no usage error to give and does not stop, reports the same failure as a `plugin-invalid`
finding at the project file ([section 7.2](#72-editor-integration)). A failure of a plugin's
own code, at its import, in a hook or in one of its models, is said as what the plugin was
doing, where it failed and what it raised:
`plugin 'layout' failed in its check hook at line 12 of '/src/layout.py': KeyError: 'key'`.
Where is the last line of a plugin's own code the failure passed through - a module
loaded as a plugin, or a module of the package one is - which is the line that
called the standard library, or the bag, when the raise came from there; where none of
that code ran, as for a `SyntaxError` found before the module runs or a hook that is
another module's function, the line says what alone, and a `SyntaxError` names its own
file and line. What is the type of what was raised and its message, the type alone for
an empty one, and the code an exit carries, `SystemExit(3)`. Under `DDD_TRACEBACK`, set to
any value but the empty one, a command prints the traceback of each such failure on standard
error at the end of its run, after the line or the finding that reports it; `ddd lsp`
and `ddd gui`, which report for as long as they run, print none. The bag holds a finding
to its shape where it is added - a `check` and a `message` that are strings, a location that
is a `Location` or `None` whose `path` is a `Path`, whose `pointer` is a string and whose `line`
and `column` are integers or `None`, a severity that is a `Severity` or `None`, notes that
are pairs of a string and such a location - and refuses one that is none with a `TypeError`,
which is raised inside the hook that filed it and so is that hook's failure, reported as
above; the findings gathered before it are still reported. A `check` or `compare` hook
returns nothing. One that returns a generator, or the coroutine of an `async` hook, ran none
of what it was written to run, and one that returns its findings rather than filing them
reported none of them, so that a rule that never applied would read as a rule that passed;
each is refused as a failure of the hook naming what it returned, as is any other value a
hook returns, among them a list of what `add` handed back, though the findings in it were
filed and are reported. What the bag's `add` hands back is the one thing it may return:
`check=lambda context: context.bag.add(...)` ran and filed, and the finding it returns is the
very one its bag recorded, told by identity; a finding the bag never recorded is still refused.
The `name` and the `generate` of the backend a hook returns are read once, as plugin code: one
that raises is a failure of the plugin's `backend` hook too. Every hook and every
backend a hook returns runs with standard output bound to standard error, because standard
output is a document wherever DDD writes one there - a `--format json` report, the
dictionary `ddd dump` prints, the protocol wire of the language server - and a plugin is
under no discipline about what it prints; what a plugin writes there is therefore read on
standard error rather than lost, and never inside a document
([section 7](#7-tool-interface)). The same binding holds wherever DDD runs a plugin's own
code: while its module is imported, while a block or the settings are validated against, or
copied from, one of its models, and while the schema of its models is rendered. A plugin's own
models are also held to the rule on what they raise: a validator on one of them refusing a
block is the `schema` finding above, but one that raises anything else, or exits the
interpreter, is the plugin's failure and is reported exactly as a hook's is.

What is bound is `sys.stdout`, and no more: a `print` or a write to `sys.stdout` goes to
standard error, but a child process the plugin starts without capturing its output, a write to
descriptor 1 (`os.write(1, ...)`) and a write to `sys.__stdout__` still reach standard output,
inside the document, and on the wire of `ddd lsp` between two messages, and are the plugin's to
keep off it. The binding is the interpreter's, so it holds for every thread of the process
while it lasts, a thread of the plugin's own and the language server's included. Under
`ddd dump --format json` standard error carries the findings document, so what a hook prints
shares it, ahead of the document. Plugin checks are registered per run rather
than in the built-in registry, and an override naming a plugin check is accepted
provisionally and held, once the project is read, to the checks the loaded plugins
registered: one that no loaded plugin registers is then the usage error an unknown built-in
check is, and one naming a check its plugin registers as fixed (`overridable` false) the usage
error an override of a fixed built-in check is. It is held to them whether or not the read
reported findings of its own, the plugins being loaded before the rest of the project is;
where a plugin the run names was
skipped, which checks it registers is not known, and the override is accepted unverified;
and where a run reads a baseline as
well ([section 4.1](#41-comparing-two-deliveries)), the plugins it is held to include the
baseline's own, which that run loaded to analyse it.

The dictionary carries every block in resolved form on the object and on the project, and
records the names of the plugins in play (`plugins`), so that an archived dump keeps every
question a plugin can ask answerable. A block in resolved form is its model's dump,
`model_dump(mode="json", by_alias=True, round_trip=True)`: validated, with its defaults
filled in, keyed by alias as the file keys it, without the model's computed fields,
and with a `Json` field written back as json text. A hook reading a block from the
dictionary validates that dump, by alias as the loader reads the file, so a plugin's
model has to read back its own dump. The settings a hook is handed are not read back from the
dictionary: each hook over a project is handed a shallow copy of the instance the block the
project states was validated into against the plugin's project model, once, while the files
were read - the instance the dictionary's dump of them is written from, so that a default drawn
afresh is drawn once - and only a comparison whose candidate is an archived dump validates
the block the dump carries, so that the settings of a model which does not read back its own
dump fail, or differ, only there: one that cannot validate its dump is a usage error naming
the plugin, and one whose dump validates into another value - a validator changing what it
is given and taking what it handed back - reads a value nobody stated. A hook **should not**
change its settings: a field it assigns is its own copy's, but a value it changes in place
is the instance's, seen by the hooks after it and, in `ddd gui`, by every comparison of the
revision while the revision stands. A leaf of an instance carries no block; the
instance carries one for the whole structure. `ddd schema --plugin` publishes a kind's
schema with the `extensions` property closed over the named plugins' models, so that an
editor validates a block as it is typed; the dictionary schema stays open. A comparison whose
candidate is a project runs that project's plugins, and one whose candidate is an archived
dump loads them with `ddd compare --plugin`, which beside a project candidate is a usage
error, because the project names its own, and so is it beside `--no-plugins`, which runs none
on either side; a compared dictionary recording a plugin that is not among the
candidate's plugins is `missing-plugin` ([section 4.1](#41-comparing-two-deliveries)), save one
the baseline records while the candidate's read skipped a plugin, which may be that one. The
api is documented in the plugins page of the documentation; `examples/plugins/ddd_layout.py`
is a worked example, and `examples/layout` a project that names it.

## 4 Consistency checks

Every check has a stable identifier and a default severity. The identifiers are part of the
tool interface, because a build script pins them in its severity overrides, so they **shall
not** change once published. The severity of a check can be changed per project run, so
that a team can fine tune its error management policy; the checks that make a file
unreadable, and the two that make a project uninterpretable
([section 3.11](#311-plugins)), cannot be relaxed. The authoritative list is the one the
tool prints itself (`ddd checks`).

A run has two stages. The first stage reads every file: it follows the includes of the project,
loads the plugins the descriptions name, validates each file against its format and the
vocabularies' entries and each extension block against the plugin that owns it, and keeps one of the
entries a name is declared under twice, within a file or between files, with the finding for the
rest. An error there stops the second, so that nothing is analysed, no dictionary is resolved and
`--force` has nothing to write ([section 7](#7-tool-interface)). The second stage is the analysis,
which makes the other checks, and an identifier can be reported by either.

An override is written `check=severity` (`ddd check -W unused-output=info`), with `error`,
`warning`, `info` and `ignore` as the severities; `ignore` drops the finding entirely. The
option is repeatable, and for one check the last override wins; `--strict` then promotes
what is still a warning to an error. Overriding a check that cannot be relaxed is a usage
error rather than a finding, as is naming an unknown check or severity.

Nine checks need every component of a project to mean anything: `unknown-type`, `unknown-unit`,
`unknown-section`, `unknown-constant`, `unknown-raster`, `unknown-extension`, `missing-producer`,
`unknown-reference` and `unused-output`. Exactly these, and each check a plugin registers as needing
every component (`needs_every_component`, [section 3.11](#311-plugins)), are the checks held back by
`--standalone` - on `ddd check`, `ddd list` and `ddd dump` - by the CMake module's per-component
target, which runs `ddd check --standalone` ([section 7](#7-tool-interface)), and by the language
server for a file belonging to no project ([section 7.2](#72-editor-integration)). A plugin's check
is held back whether or not its severity can be changed; a `-W` naming one whose severity can be
changed, on the same run, as one naming a built-in check does, asks for it back, and a `-W` naming
one whose severity cannot be changed is the usage error an override of a fixed check is
([section 3.11](#311-plugins)). `point-counts-mismatch` is not one of them: it compares only a curve
or a map and an axis that each have a producer in the run, so what a run was not shown has no say in
it.

`incomplete-project` is not one of them, although three of the nine can be its cause, the three
whose finding drops a declaration, `unknown-type`, `unknown-constant` and `unknown-reference`: a
run that holds them back for a component read alone weighs the cause instead, and reports
nothing where it is itself the reason nobody did - a declaration dropped because its constant
lives in a file nobody handed over is not an omission. What is left is a declaration a caller's
own `-W` took out of the dictionary, which is as true of a component read alone as of a whole
project. A project root under `--standalone` keeps the nine held back, and a declaration one of them
drops there is `incomplete-project` all the same: the run was handed every file the project lists,
so what none of them declares is missing from the project and not from the run. A comparison grades
such a root as it grades a component read alone, since who else reads and produces its objects is
what the run was not shown ([section 4.1](#41-comparing-two-deliveries)).

A declaration dropped as unresolvable still counts for the ownership checks: a consumer of
an object whose producing declaration was dropped is not `missing-producer`, an output
whose only reader was dropped is not `unused-output`, and two dropped producers are still
`multiple-producers`. Where one producer resolved and another was dropped, the object is
built from the one that resolved rather than from whichever the project includes first. An
object whose producing declaration was dropped is left out of the dictionary whole, every
declaration of it with it, because the consumers' copies describe storage nothing defines;
a second declaration of a dropped name is `duplicate-declaration` as it would be of any other.

A name the files declare more than once - a component by two files, or a type, a unit, a
section, a constant or a raster by two entries - is `duplicate-component`, `duplicate-type`,
`duplicate-unit`, `duplicate-section`, `duplicate-constant` or `duplicate-raster`, reported by
the first stage, and whatever its severity, one declaration of the name is kept: the one in the
file whose resolved path sorts first by code point, and of two in one file the one written
first, so that the order the includes are read in decides nothing. Each other declaration is
dropped and is the finding, with a note at the one kept and a note naming what was dropped,
for a component everything its file declares. Relaxed to `ignore`, each declaration dropped
is `incomplete-project` instead: an entry of a vocabulary, and each declaration, type and
constant of a component.

The `schema` check carries every violation of the published file contracts
([section 3](#3-file-formats)), including the rules this document states in prose, such as
a zero `factor`, an enum conversion, or a conversion table that does not interpolate, on a
non-integer datatype, a `string` conversion where [section 3.4](#34-conversions) refuses
one, or a key restated that a named type already fixes: they are shape errors of one file,
located where they are written, and need no identifier of their own.

A finding about several declarations of one object is reported once per declaration that deviates,
anchored where the deviation is written, with a note pointing at the reference declaration, which is
the producer's declaration or the first loaded one
([section 3.3.1](#331-one-object-several-declarations)); for `limits`, at the producer's declaration
when it states them and otherwise at the first declaration that does
([section 3.3.1.1](#3311-interface)). `multiple-producers` is therefore reported on every producer
after the first, `missing-producer` once per consumer, and `unused-output` once, on the producer. A
scope clash involving a `local` declaration is `local-conflict` alone, never `multiple-producers` as
well: it is reported at each other declaration of the object, with a note at the `local` one, and
where two declarations are `local` the first in load order is the one the others are held against.

Errors:

- `multiple-producers`: an object is produced by more than one component.
- `missing-producer`: an input object is produced by nobody.
- `local-conflict`: a component local object is declared by another component as well, or is
  referred to - as an `axis`, an `x_axis`, a `y_axis` or an `input` - by a curve, map or axis
  that another component produces. A reference is a use as much as a declaration is, so the finding
  sits at the reference, with a note at the local declaration, and nothing is dropped: the
  mistake is the ownership violation, not a missing object.
- `definition-mismatch`: components disagree on kind, datatype, unit, conversion (compared
  by kind and parameters, an enum by its name - `enum-conflict` compares the enumerators),
  shape, volatility, referenced objects (axes and the `input` of an axis), or on limits where
  both of them state limits. A declaration that omits limits defers to the producer rather
  than disagreeing with it, a relaxation `volatile` has no use for, being required on every
  definition ([section 3.3.1](#331-one-object-several-declarations)).
- `duplicate-declaration`: a component declares the same object more than once. The declaration
  written first is the component's and builds the object; each later one is the finding, with a
  note at the first, and counts for nothing, so an `input` followed by an `output` of one object
  in one component is `missing-producer` as well. Relaxed to `ignore`, a later one goes
  unreported: `incomplete-project` does not count it, the component's declaration of the object,
  the first, being in the dictionary.
- `consumer-storage`: an `input` declaration states `init` or `section`. What an object
  starts out as, and where it lives, is decided by the component that produces it, so a
  reader stating either is claiming storage it does not own, rather than holding an opinion
  to be outvoted.
- `consumer-raster`: an `input` declaration states a measurement raster
  ([section 3.10](#310-measurement-rasters)). Which event updates a variable is decided by
  the component that produces it, exactly as `init` and `section` are, so a reader stating
  one is claiming an authority it does not have. Kept a separate identifier from
  `consumer-storage`, whose published description says storage, which a raster is not.
- `consumer-identity`: a declaration whose scope is `input` states an `id`. Which earlier
  delivery this object continues is decided by the component that produces it, exactly as
  `init` and `section` are, so a reader stating one is claiming an identity it does not have.
  Kept a separate identifier from `consumer-storage`, whose published description says
  storage, which an identity is not.
- `consumer-extension`: a declaration whose scope is `input` states an `extensions` block
  ([section 3.11](#311-plugins)). What a plugin knows about an object is decided by the
  component that produces it, exactly as `init`, `section` and `id` are, so a reader stating
  a block is claiming something it does not own. Kept a separate identifier from
  `consumer-storage`, whose published description says storage, which a block is not.
- `duplicate-component`: two files declare the same component name.
- `duplicate-type`: two files declare the same type name. Unlike the four vocabulary checks
  below, it is the across-files case alone: one file declaring a name twice is refused as it
  is read, `schema` at the second `name` ([section 3.7](#37-type-description)), because a types
  file is validated as a whole before anything looks at what other files declare.
- `duplicate-unit`: a unit is declared more than once, within one file or across files
  ([section 3.8](#38-unit-vocabulary)).
- `duplicate-section`: a memory section is declared more than once, within one file or
  across files ([section 3.5](#35-memory-placement)).
- `duplicate-constant`: a constant is declared more than once, within one file or across
  files ([section 3.9](#39-constant-vocabulary)).
- `duplicate-raster`: a measurement raster is declared more than once, within one file or
  across files ([section 3.10](#310-measurement-rasters)).
- `plugin-not-found`: a project names a plugin ([section 3.11](#311-plugins)) that cannot be
  found, or by a path the system refuses to resolve. Fixed severity, because a project cannot
  be interpreted without the plugins it names.
- `plugin-invalid`: a plugin module raises, whatever it raises but an interrupt, or exits the
  interpreter on import, or raises when its `PLUGIN` is read, exposes no `PLUGIN`, exposes one
  that is malformed, or claims a name another plugin already has, and, in
  the language server, and beside the listing of `ddd sources` and `ddd artefacts`, a hook or a
  model of the plugin's own that raises or exits while a file is checked or while a project is
  read to find out whether it contains an open file, or while a block is validated
  ([section 3.11](#311-plugins)). Fixed severity, for the same reason.
- `plugin-changed`: filed by `ddd gui` alone, on the file of a plugin named by its path
  ([section 3.11](#311-plugins)) that holds other bytes than the server imported it from. A
  module is imported once per process, so the server goes on running the old code until it
  is restarted, and every finding of an analysis after the edit is that code's: an error by
  default, for that reason. The same bytes written again are no change, and `ddd check`, which
  imports every plugin afresh, never files it. The Compare tab of `ddd gui` files it of a
  baseline's plugins as well ([section 4.1](#41-comparing-two-deliveries)).
- `unknown-extension`: an `extensions` block names a plugin the project does not load. A block
  only means something to the plugin that owns it; relaxing the check is how a project
  deliberately carries a block no installed plugin interprets, which then reaches the
  dictionary as written.
- `duplicate-id`: two data objects of one project carry the same `id`, most often because a
  declaration was copied to make a new object with the original's `id` still on it. An `id`
  is one object's alone; two objects sharing one would make a later comparison
  ([section 4.1](#41-comparing-two-deliveries)) pair the wrong pair. Reported on the second
  object in name order rather than on both, so the finding does not depend on the order the
  includes are read in; the first object is named in the message.
- `unknown-type`, `type-kind`, `type-cycle`: a `typename` names no type any file of the
  project declares, a declared type is used where its shape does not fit or a structured
  declaration carries the one key a structure cannot take, `init`
  ([section 3.7](#37-type-description)), or structures nest each other so that neither has
  a size.
- `unknown-unit`: a unit is not in the vocabulary the project declares
  ([section 3.8](#38-unit-vocabulary)); without a units file, units stay free text and the
  check never fires, while a units file opts the project in even when it declares nothing.
- `unknown-section`: a definition names a memory section no file declares
  ([section 3.5](#35-memory-placement)). Unlike a unit there is no free text fallback,
  because a section without declared properties is a name the placement checks can say
  nothing about.
- `section-access`: a measurement, which the software writes, is placed in a `read-only`
  section, or a calibration object in a `read-write` section that also holds a measurement,
  which the example templates make a section type conflict for gcc and clang: they define
  the one `const` and the other not ([section 3.5](#35-memory-placement)).
- `raster-kind`: a raster is stated on a calibration object
  ([section 3.10](#310-measurement-rasters)). A calibration object becomes a
  `CHARACTERISTIC` rather than a `MEASUREMENT` in the generated A2L, and no DAQ list - the
  schedule a raster names - carries one.
- `unknown-constant`: a shape names a constant that no file of the project declares
  ([section 3.9](#39-constant-vocabulary)); the nearest declared name is suggested.
- `dimension-value`: a shape names a constant whose value is no array length - zero, negative,
  or not a whole number ([section 3.9](#39-constant-vocabulary)). A constant **may** hold any
  number; one that dimensions something has to be what a literal dimension is.
- `unknown-raster`: a definition or a component names a measurement raster no file declares
  ([section 3.10](#310-measurement-rasters)). Like a section and unlike a unit there is no
  free text fallback: an event nothing describes is a name the A2L could only write as a
  number nobody chose.
- `duplicate-event`: two measurement rasters claim the same event channel number
  ([section 3.10](#310-measurement-rasters)), which would put two rasters on one event.
- `enum-conflict`: one enum name is used with different enumerators. The ordered name and
  value pairs are compared, in the textual order of the file, for the list form and the
  mapping form alike, so a reordering conflicts and the free text descriptions do not. It is
  reported at each `conversion` whose enumerators differ from those of the enum's first
  declaration, in the order of [section 3.4](#34-conversions), with a note spelling out the list
  stated there and a note, at that first declaration, spelling out the list it differs from.
- `init-invalid`: an initial value or an enumerator does not fit the datatype or the shape,
  or a `boolean`'s initial value is written other than `true`, `false`, `1` or `0` - `1.0`
  among them - or another datatype's as `true` or `false`, or a non-zero initial value
  rounds to zero in a floating point datatype, or the points an axis's initial value states
  do not rise strictly, or a string init is not printable ASCII, leaves no room for its
  terminator, or is written on an object that is not a string. A storage is held to the
  enumerators the `conversion` beside it states and to those of the enum's one list
  ([section 3.4](#34-conversions)): an enumerator that list alone has, by its name and its value
  together, is reported at the `conversion` that states another list, naming the object, the member
  or the type whose storage it is, with a note at the enum's first declaration. The raw values a
  conversion table lists ([section 3.4](#34-conversions)) are held to the storage they are read from
  as an initial value is, a bitfield's width included: such a table is refused for one out of its
  range, one written as a fraction on an integer, or one a floating point datatype rounds to zero.
- `table-not-invertible`: a calibration object the A2L carries reads its values by a conversion
  table ([section 3.4](#34-conversions)) that gives several raw values one physical value: with
  `interpolate`, the physical values turn round or stand still from one point to the next, and
  without it, two points state the same one. A calibration tool turns a value entered into it back
  into a raw one, and nothing in the file says which of the several it writes. The rule is DDD's
  own: the standard asks it of a `RAT_FUNC` (ASAM MCD-2 MC 1.7.1, 4.7.42) and nothing of a
  `COMPU_TAB`. An error, and `-W table-not-invertible=warning` relaxes it, for a tool known to pick
  the raw value the project wants. A `measurement` is only read, so any table does, and so does the
  table of an object kept out of the A2L. Filed once per object, at the `conversion` its producing
  declaration states, or at its `typename` with a note leading to the scalar type that fixes it,
  since the same type may serve a measurement well; where the run holds no producer of the object,
  the declaration is the one the object is built from
  ([section 3.3.1](#331-one-object-several-declarations)). For a structured `parameter` it is filed
  once per member under such a table, naming the records: one finding per variable and member
  declaration, located at the variable's definition, with a note
  at the member's table, five records by name and the rest counted, as `a2l-unrepresentable` names
  them. A bitfield under such a table is held as a `value` member is, with an image or without one,
  the check weighing what the descriptions state and not what one run writes, but for a signed
  bitfield of a parameter, which the A2L leaves out in every run (`a2l-unrepresentable`).
- `point-counts-unrepresentable`: a table stores its point counts in a datatype that cannot
  hold them - a `boolean` table, or an integer one whose range stops short of a count. Only
  a counted table is checked; a float holds any count a shape can have.
- `unknown-reference`, `reference-kind`: a curve, map or axis refers to an object that does
  not exist or has the wrong kind. A structured object ([section 3.3.2](#332-naming-a-declared-type))
  is the wrong kind for the `input` of an axis as well, although an instance of a structure
  is of kind `measurement`: it reaches the A2L as the records of its members and
  none of its own ([section 5.2](#52-a2l)), so an axis indexed by it would name a record the
  file does not carry. So are an array and a `string` object, though each has a record: the
  input quantity names a measurement whole, never one of its elements, and a string holds
  text, where an axis is indexed by one number. The referring object is dropped as
  unresolvable whatever severity the finding is given, because a curve without its axis has
  no shape and an axis
  naming an absent measurement would leave a dangling name in the A2L; `incomplete-project`
  says so when the finding is silenced. A reference to an object that was declared but
  dropped as unresolvable is not reported a second time: the finding at the declaration is
  the one to act on, and the referring object is dropped with it.
- `reserved-identifier`: a name is one C keeps from a program where the generated C writes
  it, by the scopes of C11 7.1.3, or one DDD keeps for itself. Wherever it is written, a
  name is refused that is a keyword of C11 or of C23, `nullptr`, `typeof` and `constexpr` among
  those the later standard added, that `<stdint.h>` or `<stdbool.h>` declares or brings
  in with it - `<stddef.h>`'s `size_t`, `ptrdiff_t`, `wchar_t`, `max_align_t`, `NULL` and
  `offsetof` among them - or that begins with two underscores, or with one and a capital
  letter, which C reserves for any use. Data objects, structures, enums, enumerators and
  constants share the file scope of the generated C, where C reserves two families more,
  both refused there: a name beginning with an underscore, such as `_speed`, and a name the
  C library declares with external linkage, which a source including the library's header
  beside a generated one meets declared twice. That is each function of the library, such
  as `<time.h>`'s `time` and `<math.h>`'s `log`, with `errno` and the names an
  implementation may declare as a macro instead: `setjmp`, `va_copy`, `va_end`,
  `math_errhandling` and the generic functions of `<stdatomic.h>`. Neither the functions of
  Annex K nor the library's future directions are refused, the prefixes of the latter (`str`,
  `mem`, `is` or `to` and a lowercase letter, among others) taking `total` and `strength`. A
  structure member, a scalar type, a component and a project are held to what C reserves
  wherever a name is written: a member is declared inside its structure, a scalar type
  reaches no generated header ([section 3.3.1.1](#3311-interface)), and the name of a
  component or of a project names files and the A2L, no identifier at the file scope of the
  generated C. A member named after a macro of the C library that takes no arguments, such
  as `EOF`, is left to the project: C reserves it only where the macro's header is included,
  and a source including that header ahead of the generated one breaks. `errno` is refused
  wherever it is written, though: it is such a macro in glibc and in MinGW alike,
  `(*__errno_location ())` and `(*_errno())`, and MinGW's headers, which the generated
  header includes, define it, so that a member of that name stops the generated header
  itself. A double underscore anywhere in a name is refused too, as DDD's own rule and not
  C's, which reserves only a name beginning with one: the names DDD generates beside a
  project's rely on it, the example templates' scale macros `<name>__FACTOR` and
  `<name>__OFFSET` and the include guard of a component's header, which joins a run of
  underscores into one. So `Speed__raw` is refused, for that reason. An external type's name
  is refused only as a C keyword: its header declares it and DDD declares nothing of that
  name, so an entry may name `size_t` from `<stddef.h>`, or a vendor's type whose name
  begins with two underscores. The sets are fixed by the standard rather than read out of
  any header, so the verdict does not depend on a toolchain. It applies to the names that
  reach the generated C, as above; not to `display_identifier`, which reaches only the A2L.
- `a2l-keyword`: a name that reaches the A2L as an identifier, or as a part of one, is a
  keyword or an enumeration value of ASAP2 1.6.1, which the standard keeps identifiers off
  (table 5, the index of keywords): `MAP`, `VALUE`, `IDENTICAL`, `ROOT` and `MODULE` are
  among them. The list is DDD's own, written from the 1.6.1 grammar, and the match is exact
  and case sensitive, so `map` is a name. It holds the project, a component that gets a group,
  an object the A2L carries, each member of a path, and a `display_identifier`, judged from the
  descriptions alone. It skips what the A2L keeps out and holds what the closure over
  references brings in: an object that states `export: false` for the A2L is skipped,
  unless an exported object names it, an axis under an exported curve or a measurement an
  exported axis names as its `input`, and is held then; a member that states it stays skipped,
  since nothing names a member from outside. It reads neither the
  image nor the map, so an object a run drops because its build holds none of it
  (`condition-left-out`) still draws the error, and `-W a2l-keyword=ignore` relaxes it for
  that run. A member is the finding of the file declaring its structure, once however many
  variables use it. It is an error, so a build that passed can stop on it, and it is not the c
  half of `reserved-identifier`: a name can be fine for the compiler and forbidden by the A2L,
  and the reverse.
- `name-collision`: two names that are distinct in the description files become the same C
  identifier or the same generated file, or a generated file's name is one that a header already on
  the include path, or a system, keeps, or a scalar type is named like a data object or a declared
  constant. Exactly these pairs are compared: enumerators of different enums, an enumerator and a
  data object, an enum and an enumerator of one name, of that enum or of another, whose typedef name
  and enumerator share the namespace of the types header, a data object and the name of an enum or
  of a declared type, a declared constant and a data object, an enum, an enumerator or a declared
  type, a declared constant and the member of a structure, two component names differing only in
  case, a component's header, `<name>.h`, and a header of the C library or the bare name of a header
  an external type is included from (no directory, a leading `./` ignored), without regard to case,
  and the name of a component or of a project and the names Windows keeps for its devices, without
  regard to case either: `CON`, `PRN`, `AUX`, `NUL`, and `COM` or `LPT` followed by one digit,
  `COM0` to `COM9` and `LPT0` to `LPT9`. Of a
  declared type, the shipped types header makes a structure's name a typedef name and an external
  type's header declares its own, while no generated file holds a scalar type's name: a data object
  or a constant named like one is refused by a rule of DDD's own, which keeps a project's types in
  one namespace with its data objects and its constants. Of the pairs of identifiers, the member is
  the one that is not a clash of identifiers - a member has a namespace of its own in C - but of a
  macro with the text it replaces: a constant is emitted as a preprocessor definition in the same
  types header, so it rewrites the member where the structure declares it. Two pairs that share one
  C namespace in the types header are not compared yet: an enum and a structure or an external type
  of one name, and an enumerator and a structure or an external type of one name *(planned)*. A
  project holding one is let through by this check. The shipped types header then fails to compile
  for it with a structure of that name, and with an external type of that name wherever that type's
  header is included. The example templates include every header named by an external type that some
  member is of, so the header is included for a member of that type and equally for a member of any
  other external type naming the same header. A scalar type's name is held by no generated file, so
  it is a member of neither pair.
- `file-extension`: a description file is not named `*.ddd.json`.
- `json-syntax`, `schema`, `file-kind`, `file-not-found`, `include-cycle`: the file tree
  cannot be read. These five, with `include-depth` below and `plugin-not-found` and
  `plugin-invalid` above, are the eight checks whose severity cannot be changed.
- `include-depth`: the include tree of a project goes deeper than DDD reads
  ([section 3.1](#31-project-description)). The entry that crosses the limit is not
  followed, and the rest of the project is read as usual, so the finding is one rather than
  one per file below it. Fixed severity, because the entry is not followed whatever the
  finding is reported as: relaxing it would hide an absence instead of allowing it.
- `include-empty`: a wildcard include matches no file. It is relaxable, because a pattern
  that is empty in one variant of a project is legitimate. A
  literal include naming a missing file is `file-not-found` instead
  ([section 3.1](#31-project-description)).

Warnings:

- `plugin-skipped`: a project names a plugin ([section 3.11](#311-plugins)) that the run did
  not import, as `--no-plugins` asks, so its checks did not run and its blocks were not
  validated: reported once for each entry of a `plugins` list, at the entry. A read that
  skipped one carries a block naming no loaded plugin into the dictionary as written rather
  than reporting it as `unknown-extension`.
- `storage-mismatch`: components disagree on how the A2L presents the object; the producer
  wins. A structured object is not compared: the A2L describes its members, and uses the
  presentation of no declaration of the object.
- `section-alignment`: an object needs stricter alignment than its section guarantees. This
  is a warning rather than an error because the need is the description's estimate, and the
  compiler's word on the real layout is final.
- `condition-mismatch`: declarations of one object use different preprocessor conditions,
  or an object refers to another one whose condition it does not state: an unconditional
  curve over a conditional axis, an axis over a conditional input, a curve under one
  condition over an axis under another. A build without the condition holds the referrer
  and not the object, so the A2L of that build, written by a run that finds the object
  compiled out (`condition-left-out`), leaves the referrer out too, or writes an axis with
  no input quantity. The one id serves both comparisons: `-W condition-mismatch=ignore`
  silences both.
- `unused-output`: an output is declared as input by nobody: a curve, a map or an axis
  naming it is no `input` declaration.
- `limits-out-of-range`: limits exceed what the datatype can represent under the
  conversion; for an enum that is the span of its enumerators, and for a conversion table the span
  of the physical values its points state. An enum's enumerators are its one list's
  ([section 3.4](#34-conversions)), which a note leads to, at the enum's first declaration, where
  the `conversion` beside the limits states another; the finding then names the object, the member
  or the type whose limits they are. The raw end of an integer
  datatype under the identity, and an end of an enum's span or a conversion table's, an enumerator's
  value or a point's, computed nothing and are compared exactly, so a `uint32` whose `max` is
  4294967296 is one count past its storage, and an enum of 0 .. 3 a `max` of 3.000000001 past its
  span. Any other end allows a relative tolerance of 1e-11, taken of the largest term of the sum
  that computed it - the raw end times the factor, or the offset - and of the limit, so a limit
  spelled exactly at the edge of a floating point range is not refused for rounding, nor a limit of
  0 that a raw end and an offset cancel to: a `sint8` under factor `0.7` and offset
  `-88.9` computes a top of `-1.4e-14`, and a `max` of 0 is on it.
- `init-outside-limits`: an initial value the storage holds reads, through its conversion,
  outside the limits the object resolves to: those its declaration states, those another
  declaration of the object states, or those of the scalar type it names
  ([section 3.3](#33-data-object-definition)), and where nobody states any, the span of the
  enumerators of its enum conversion. The value can be stored, so it is no
  `init-invalid`, but the limits are the range the A2L gives a calibration tool, which then
  offers no value the object starts at; a warning, so a `--strict` build stops at it, and
  `-W init-outside-limits=ignore` relaxes it. The reading is weighed exactly where it is a
  whole number, an integer under a conversion that computes nothing, and otherwise with the
  relative tolerance of `limits-out-of-range` taken of the magnitudes that produced it and of
  the limit, not of the reading alone, so a reading at a limit is no finding: `32767` counts
  of `0.1` against a `max` of `3276.7`, or 3 counts of `0.7` less `2.1`, which compute
  `-4.4e-16`, against a `min` of 0. A value the storage does not hold is `init-invalid`
  alone, and limits nobody states hold every value the storage does, but an enum
  conversion's: a note names the enum whose span an init is weighed against, at the object's
  `conversion`, or its type's, or, where that is not the enum's one list
  ([section 3.4](#34-conversions)), at the enum's first declaration. An initial value its
  conversion table does not cover ([section 3.4](#34-conversions)) - outside the points, or, without
  `interpolate`, no point - is reported as that, with a note leading to that table, and not weighed
  against the limits: it has no reading of its own, and a `default` the table states is what a
  calibration tool shows in its place.
- `enum-duplicate-value`: two enumerators of one list share a value: reported at the enum's first
  declaration, and at each `conversion` that states another list ([section 3.4](#34-conversions)).
- `name-similar`: two object names differ only in upper and lower case.
- `a2l-unrepresentable`: an object, or a member of a structured object, cannot be fully described by
  the A2L version DDD writes, or the A2L carries a string, an identifier or a part of one past what
  the format holds, or a signed bitfield of a parameter, which the A2L leaves out. It is a warning,
  and the file is written whole but for that last cause, whose member the file leaves out. An
  array of more than three dimensions is the first: the `MATRIX_DIM` of version 1.6.1 cannot carry
  it, and a 1.7 reader accepts the dimensions written out; a member with too many is named once at its type, however many
  variables reach it. A size past 65,535 is the second: the `MATRIX_DIM` of an array, a string
  measurement's among them, the `NUMBER` of a string characteristic and the `MaxAxisPoints` of an
  axis are a `uint` of two bytes in ASAP2 1.6.1, and the record is written with the number whole;
  the finding names the field the record writes. A curve or a map is named at its axis, and a member
  of a structure at its type, once, a string member naming both of its fields, since its record is a
  measurement or a characteristic as the variable holding it is. The limits are those of ASAP2
  1.6.1, table 5: a string, which is a description of an object, a member, a component or the
  project (written on `PROJECT`, `HEADER` and `MODULE`), a unit - 237 characters at most under an
  identity conversion, whose method describes itself as `physical value in` and the unit - and the
  `SYMBOL_LINK` a record holds until the image names the variable, is at most `MAX_STRING` 255
  characters; a record's name is at most `MAX_IDENT` 1024; and a part of that name, an index counted
  within it, is at most `MAX_PARTIAL_IDENT` 128, so an array of structures named with the full 128
  characters passes it. A path made of members is held once per variable. A string or a name of a
  member is the finding of the file that states it. The check fires for what the descriptions send
  to the A2L ([section 5.2](#52-a2l)): it skips what the A2L keeps out and holds what the closure
  over references brings in, so an object kept out of the A2L on its own is skipped unless an
  exported object names it, an axis under an exported curve or a measurement an exported axis names
  as its `input`, while a member that states `export: false` is always skipped, since nothing names
  a member from outside. A bitfield is held as a value member is, by `a2l-keyword` and by the length
  causes above, as far as it can reach the file: a signed bitfield of a parameter is skipped by them,
  as is anything else the file never carries. Judged from the descriptions alone, it reads neither the image nor the map,
  so an object a run drops because its build holds none of it (`condition-left-out`) is named all
  the same, and stops a `--strict` run; `-W a2l-unrepresentable=ignore` relaxes it for that run. The
  text of a module fragment is the project's own A2L and is never checked. The last cause named is a
  signed bitfield of a parameter: a `CHARACTERISTIC` has no `BIT_OPERATION`, so nothing in the file
  could say that the field is to be sign extended, and a tool that follows the format would read a
  `-3` in a `sint8 : 4` as 13, past the limits the record states. The A2L leaves the member out, in
  every run, with or without an image, and the finding says so: one per variable and member
  declaration, located at the variable's definition, naming its records, five by name and the rest
  counted, however many the member gives the variable: the member `bias` of the seven elements of a
  structure array `Xs.cells` is named `'Xs.cells[0].bias'` to `'Xs.cells[4].bias'` and 2 others, in
  one finding. The same member of a measurement is carried, with a `BIT_OPERATION`.
- `input-mismatch`: an axis and the measurement its `input` names state different units, as
  `Hz` and `rpm`, compared to the letter as every unit is. The A2L writes both conversions, a
  `COM_AXIS` and a `MEASUREMENT`, and ASAP2 1.6.1 (3.5.17) expects the two to lead to the same
  result; a project that states two units says otherwise, and the operating point of a
  calibration tool lands on the wrong cell. A side stating no unit defers to the other, and
  one unit over two datatypes or two scalings is no finding: a note of the warning names both
  conversions where they differ besides the units, and a project that means the two to differ
  relaxes it with `-W input-mismatch=ignore`.
- `point-counts-mismatch`: a curve or a map stores its point counts one way and one of its
  axes the other. The A2L describes each as resolved; an interpolation routine is unlikely
  to read both. Only a curve or a map and an axis that each have a producer in the run are compared:
  one that has none, such as an axis or a curve a component read alone reads from another,
  resolves to the default because nothing in the run states another, not because anybody
  chose it.
- `reference-left-out`: a curve or a map is left out of the A2L because the axis it refers
  to was (`condition-left-out`), the build holding the curve or the map all the same. It is
  one finding per axis, naming the axis, its condition and what goes with it, a map over two
  such axes named under each. It is a warning, so that a `--strict` build stops for it even
  where `condition-mismatch`, which reports the cause at `ddd check`, is ignored.
- `address-missing`: an object the A2L carries gets no address from the address map or the
  image the run was given. An object that states a condition, and of which the build holds
  nothing, is not carried: the A2L leaves it out, as `condition-left-out` says. One the build
  holds, and the map or the image does not place, is `address-missing` whatever condition it
  states. What the A2L leaves out with it is not carried either: a curve or a map over an
  axis left out, which `reference-left-out` names, and a measurement that asked to stay out of
  the A2L and was in it only as the input of such an axis, which no finding names. It fires for a map only when the map has at least one entry:
  without a map, or with an empty one, every address is zero by construction. That is the run
  a build makes before it has linked anything, and it is as well the step after the link
  when the map it reads has no entry, one the project's step extracted nothing into among
  them ([section 7.1](#71-build-system-integration)): neither is `address-missing`, so
  `--strict` does not fail either, and the A2L says so itself
  ([section 6](#6-address-information)). With one, a
  symbol the map omits is written at address zero, and a calibration tool reads and writes
  there as readily as anywhere else. It is one finding per run, naming up to five of the
  uncovered objects, the first by code point of their paths, and counting
  the rest, with a note naming, the same way, the entries of
  the map that name nothing the A2L carries, because those are usually the old spellings of
  the same objects. A map is never asked about a bitfield, which only an image places, so the one
  finding per run stays that. Given an image instead ([section 6](#6-address-information)), it
  fires for every object the image does not place, located at the image, and its notes say why:
  one per reason, said once however many of the objects named share it, for the objects the
  finding names. A bitfield the image does not place is a finding of its own, beside the one for
  the values and located the same way, its reasons notes the same way: the image has no address for
  the bitfields it names, and its last words are `left out of the a2l`, where the values' finding
  ends `they reach the a2l at address 0`. A record at address 0 without its `BIT_MASK` would claim
  the whole word, so the file leaves a bitfield out and does not write it there.

- `elf-mismatch`: the image `--image` was given holds a variable it places otherwise than the
  description states. Each variable the image places is compared on four things: the size of
  one element, its encoding (a signed or an unsigned integer, a floating point number, a
  boolean or an enumeration), its shape (a scalar, or the extent of each dimension, a table that
  stores its point counts being the one run of them and its values) and the qualifiers the generated
  C gives its kind, `const` on everything but a measurement and `volatile` where the description
  says so. A type is compared by what it resolves to, typedefs and qualifiers seen through: a
  `UWORD` defined as `uint16_t` agrees with a `uint16`, and a `uint32_t` behind a `uint16` does not.
  A one byte unsigned integer agrees with a `boolean`, as AUTOSAR's does, a `char16_t` or a
  `char32_t` of a unit of C++ with the unsigned integer that it is in C, and an enumeration of the
  image with the integer of its size and its sign, which is what a description states for an enum
  object, an integer under an `enum` conversion; its enumerators are not compared.
  The member a path ends at is compared on its size, its encoding and its shape, its variable
  carrying the qualifiers, and an instance on its qualifiers and its shape. A bitfield the image
  places is compared on its size and its encoding and also on its width, in the words a size is
  given: `as the width of its member 'mode', the description states 4 bits and the image holds 5
  bits`. A `_Bool` bitfield of the image agrees with a `uint8` one of the description, which is
  how `ddd tool from-elf` describes it ([section 7.3](#73-toolbox)), since DDD refuses a boolean
  bitfield. Where a bitfield differs in its size or width alone, a note names the field and says
  that the A2L takes its bits from the image and its limits from the description, so that a
  calibration tool reads it as the image holds it, against the description's limits. Any other
  difference but one of qualifiers has the note that a tool reads the variable as the image does
  not hold it; a bitfield's encoding is one, since only the description decides that the field is
  sign extended. A finding with differences of both kinds has both notes. It is one finding per
  variable, naming each difference with what the description states and what the image holds,
  located at the image, and a note gives the declaration the debug information names. A member is
  named by its path from the variable on, without the indices (`cells.raw`), and so once for all
  the elements of an array, which are of one type and differ alike. Members with the same
  difference are named together, every one of them. Where the units of the image describe
  one name at one address with two types, by the comparison [section 7.3](#73-toolbox) states but
  for the enumerators of an enum, which the description states, or a description and the symbol
  table's size for it disagree, the finding says that instead, whether or not a member of the
  variable is placed, and the variable is compared with none of them, since none is the one
  description. A variable no unit of the image gives a type (`-g1`) is not compared. A unit that
  declares the variable without defining it, as a consumer does through a component header, is held
  to the qualifiers of the kind as well, since a header that leaves out `volatile` lets that unit's
  compiler read the variable once where the description says something else writes it: the finding
  names the unit and the qualifier it lost. A declaration that adds `const` is named too, since the
  definition is not `const` and two declarations of one object that disagree about it are undefined;
  every difference is judged as the definition's is. The type it declares is held to the one the
  variable is defined with, by what [section 7.3](#73-toolbox) holds it to: the linker compares no
  type, so a unit declaring `extern float Gain;` links with the one that defines `unsigned int
  Gain;`, and reads its bytes as what they are not. The description adds what an image does not say,
  whether an unsigned byte is a number or a flag: a boolean is another type than one it states a
  number for, a bitfield aside, for which it has no `boolean`. That is a finding of its own, one for
  each line of the source that declares the variable so, and for each type where a macro has the
  line declare several, naming the units compiled with it, five by name and the rest counted, what
  each of the two is where they first differ, and in notes the line and the definition's. The
  declarations are those the image's debug information states at the top of a unit, of which gcc
  writes one for a variable the unit uses and clang none, so the images of clang say nothing of
  them, and one written inside a function is not read. Nor is one held to anything, by its type or
  by its qualifiers, where it may be of another variable of the name ([section 7.3](#73-toolbox)).
  It is a warning, so a `--strict` build stops at it; the A2L is written from the description either
  way, and a calibration tool reads the image by it.

Information:

- `image-load-relative`: the image `--image` was given is position independent (`ET_DYN`),
  so the addresses the A2L takes from it are offsets from where the image loads, which only
  the loader knows. The A2L states them as they are, which is right for a project that adds
  its load base when it reads the file and wrong for one that does not; the finding is
  located at the image, and says so in a note.
- `byte-order-defaulted`: the A2L is written with neither `--byte-order` nor `--image`, so
  `MSB_LAST` is a default and not a choice, which a big endian target that forgot the option
  would not notice. The finding says what the run assumed and how to state the other
  (`--byte-order big`, `BYTE_ORDER` of `ddd_generate` in cmake). An image states its own, and
  a run writing no A2L has none to default.
- `bitfield-left-out`: the A2L is written without `--image`, from an address map or from no
  address source, so it carries no bitfield member: only a linked image says where a field's bits
  are. One finding per run, with no location, naming the members the A2L would carry with an
  image, five of them, sorted by path, and the rest counted: a path is compared by code point
  here, as `address-missing` compares one, so `Cells[10]` comes before `Cells[2]`, where
  `a2l-unrepresentable` and `table-not-invertible` name the records of one member in the order of
  their indices, an index counting as a number. A member the A2L leaves out in any
  case is not among them: one its `a2l` block keeps out, one a condition left out, and a signed
  bitfield of a parameter (`a2l-unrepresentable`).
- `condition-left-out`: an object the A2L would carry states a condition, and the build
  does not hold it: the image defines no variable of its name, nor holds a symbol of it,
  or the address map with entries names neither the object nor any of its members. The A2L
  then has no record of it, as for a build without the feature. One finding per condition,
  naming the objects it guards, located at the image or the map. A condition cannot be told
  true or false from here, so what counts is absence, and every other reason an image gives - the
  variable is only a `static`, its unit built without `-g`, it is one of several of the
  name, the image not saying which, its type lacks a member the declaration names, the
  linker discarded it and the image still shows so, at an address of 0 or all ones or at
  one no symbol of its name holds - is a defect in what the build
  holds and stays `address-missing`, as does an object that states no condition. A unit GNU ld
  discards whole loses its debug information too ([section 6](#6-address-information)), so a
  variable of it reads as absent and is left out as one a condition compiled out is, the run having
  nothing to tell the two apart by. A structured object is decided as one: left out only where none
  of its members is placed, and kept, its unplaced members `address-missing`, where the build holds
  some of it. A curve or a map over an axis left out cannot be described without it and goes with
  it, which `reference-left-out` names as a warning; an axis whose input was left out is written
  with `NO_INPUT_QUANTITY`.
- `empty-component`: a component declares no data object at all.
- `empty-vocabulary`: a types, units, constants, sections or rasters file declares nothing,
  its own list being empty. The file loads: emptying one is how a project goes from one entry
  of a vocabulary to none. The finding is drawn at that list. A units file declaring nothing
  still opts the project into the unit check ([section 3.8](#38-unit-vocabulary)), so every
  stated unit no other units file declares is `unknown-unit`.
- `incomplete-project`: a declaration was dropped and the finding that explains why is
  set to `ignore`. Dropping is not a severity decision: a variable of an unknown type,
  or one dimensioned by a constant nothing declares, has no storage anything downstream
  can reason about, so it stays out of the dictionary whatever the cause is reported as.
  Relaxing the cause therefore does not restore the variable, it only hides its absence -
  and an absence nothing mentions reaches `ddd list` as a listing one row short, `ddd dump`
  as an archived dictionary missing an object, and every backend as generated files that
  never declare it. This check fires only when the cause is silenced; a reported cause
  already says the declaration could not resolve. It is reported for every declaration
  the dictionary omits on that account: the dropped declaration itself, a variable of a
  type whose cycle, unknown member type, unknown member constant or member `dimension-value`
  was silenced, the
  consumers of an object whose producing declaration was dropped, an object whose own
  reference names nothing or names the wrong kind, and an object referring to one that
  went - a curve over such an axis, an axis indexed by such a measurement - at the
  reference that pulled it down on its producing declaration, and
  at the declaration on every other declaration of it. A declaration the loader drops as the
  duplicate of another is one too, said where it is written: an entry of a vocabulary, which
  the message says is dropped for the one kept, and each declaration, type and constant of a
  component dropped. Of those, the message says that one the component kept declares too is
  dropped for that one, which the dictionary carries, that a declaration the component kept
  lacks is not in the data dictionary, and that a type or a constant it lacks goes with its
  component. A later declaration of an object its component already declares is none of these,
  as `duplicate-declaration` says.
- `missing-id`: a producing declaration states no `id`, an instance's among them. The key
  is an adoption a project takes up one component at a time, so its absence is reported at
  `info` rather than held against a project that has not started; `-W missing-id=error` is how a project that has
  finished migrating turns the same finding into its gate. Left unstated, a later delivery
  that renames the object reports a removal and an unrelated addition rather than the rename
  it was.
- `presentation-ignored`: an `input` declaration states `format` or `display_identifier` in
  its `a2l` block, and the declaration producing the object leaves that key unstated. The A2L
  takes how it presents an object from the producer alone
  ([section 3.3.1.3](#3313-presentation)), so the answer reaches nothing; one the producer
  states too is `storage-mismatch`'s. One finding per key, at the key. A structured object is
  not told: the A2L describes its members, and uses the presentation of no declaration of the
  object.

### 4.1 Comparing two deliveries

The checks above answer whether a set of components fits together. DDD **shall** also answer whether
one delivery can replace another, which is a different and directional question, and one that cannot
be answered from the description files alone, because the delivery being replaced has moved on. The
data dictionary of a delivery is therefore the artefact to archive (`ddd dump`,
[section 7](#7-tool-interface)), and the comparison is a function of two of them. Either side
**may** also be given as a project or component description, which is resolved to its dictionary on
the spot; the archived dictionary is what keeps the question answerable after the descriptions have
moved on. The baseline is analysed in its own right, under neither `--strict` nor the promotions of
the `-W` of this run, its findings being its own; only its error findings are carried into the
report, each prefixed with "in the baseline:" and at the severity its own analysis gave them, so
that a broken baseline is visible without drowning the comparison and without this run's strictness
promoting its warnings. The one exception is `plugin-skipped`, which a run given `--no-plugins`
files for a plugin the baseline names ([section 3.11](#311-plugins)): carried and prefixed alike, it
is graded as this run grades its own findings, since that the plugin did not run is this run's doing
rather than the baseline's. What does reach it is the relaxations of the project's `-W`, an override
grading a check below the grade it has by default - a plugin's check, whose grade is not known until
its plugin is loaded, only as `ignore` - because a project that decided it can live with a finding
decided it of the delivery it compares against as much as of its own: a project that builds with
`-W missing-producer=ignore` can compare its branch against its trunk, as `ddd check` of either is
clean. The Compare tab reads it under the relaxations that every build record of the project makes.
What reaches it as well is `--standalone`, which states how the file was handed over rather than how
strictly the run grades.

A side given as a description is **read alone** where the run was not shown the rest of its project:
a component file, which has no project around it, and whatever is read under `--standalone`, that
being what the option says. A project root under the option is read alone too: it lists a component
and the files it shares, which is how a component that names their types and constants is handed
over (`uncompared-object`, below), and what is said here of a component read alone is said of each
component it lists.

The readers the dictionary of a baseline read alone records are the component's own and nobody
else's, because the run was not shown the rest. An output of it is therefore taken as read by every
grade that waits on a reader, with a message that does not claim to know who read it, where "no
component read it" is a claim about components the run never saw: gone it is `removed-object`,
renamed `renamed-read-object`, given a condition or another one `narrowed-condition`, turned
`volatile` `changed-interface`, and the limits of a measurement widened are `widened-limits` and
narrowed `narrowed-read-limits`. A reader that a project root lists beside the component, and whose
declaration resolves, is known, and is the one named. An input the component stopped reading is
`removed-input`, an information, because a component that reads less harms nobody, and any other
change of an input is graded as one of an object its component reads, but for its condition, below.
An object it declares `local` keeps its grade, `removed-unused-object`, because no other component
can read it, as it keeps every grade of an object nobody reads.

The condition of an input is graded apart. The baseline holds no producer of the object an input
names, so the condition its dictionary records on it is the reader's own
([section 3.3.1](#331-one-object-several-declarations)): it says in which builds the component
reads the object, and not in which builds the object is there, which is its producer's to say and
which that run was not shown. Where the candidate is read alone too, the component's next version,
and does not produce the object, a condition added to the input **shall** therefore be
`removed-input`, the component reading the object in fewer builds, and one replaced by another, or
dropped, **shall** be `changed-condition`, since the component may then read the object in a build
where it did not. Neither is `narrowed-condition`, whose reason is a reader that looks for an object
that is not there: these conditions say where the component looks, and not where the object is.
Every other candidate says where the object is, and the condition it records is graded as that of
any object the component reads, one the baseline did not state being `narrowed-condition`. A
component that produces the object itself now states the condition on its output. A project defines
every object it holds, under its producer's condition or, where `missing-producer` is relaxed and
nobody in it produces the object, under that of its first declaration
([section 3.3.1](#331-one-object-several-declarations)), which another component than the one handed
over may have stated. A project root read alone records the condition of an object that several of
its components read in the same way, and it is graded as a project's. An archived dictionary does
not say how it was read, and is taken for a project's.

What only its producer states of an object - the initial value, the section, the raster, the format
and the name the A2L shows it by, and that it is the producer - a baseline read alone does not hold
of an input whose producer it was not given. The project the component is taken into shows it for
the first time, which is no word on what it was. Where a component that the baseline does not list
produces the object in the candidate, it **shall** therefore be no `changed-storage`, no
`changed-a2l` and no `changed-owner`. It is known not to be listed only where the candidate has
every component of the baseline by its name: one that is not there may be the producer, under a new
name. Whether the A2L carries such an input is not its producer's alone to state, one component that
asks for it being enough ([section 3.3.1.3](#3313-presentation)): where a component of the baseline
asked for it and the candidate leaves it out, that **shall** be `changed-a2l`, and where none did,
it is no change. An output is compared as each side resolves it, so an `export: false` that a reader
states, which the baseline was not shown, is `changed-a2l` there although nobody asked for the
object. What the A2L shows of a member is its type's to state, which both sides hold, and is
compared. The volatility, which every declaration states, is still compared, and so are the
interface, the limits and the condition. A component of the baseline that produces the object now
did change, whether or not it read the object before, and each of them is reported.

What a run was not shown can also be what a variable is made of. One whose size is a constant, whose
type, or whose axis no file given for a side declares is in no dictionary
([section 4](#4-consistency-checks)), and a verdict that passed over it would be a verdict on the
other variables alone: it **shall** be `uncompared-object`, an error. Where a table stores its
number of points is the project's to say too, and a component read alone that does not say it leaves
it open, which is `uncompared-point-counts`. The first is asked of either side of a comparison in
which one is read alone. Of two projects read whole it is asked of neither: what one of them left
out is a fault of its own, which its analysis reports.

`ddd check --standalone --baseline`, `ddd compare` and the Compare tab of `ddd gui` tell from the
file itself that a baseline is one component, and read it under the floor `ddd check --standalone`
reads a component under - the checks that need every component, held back
([section 4](#4-consistency-checks)) - whether or not the run said so, because a component given as
the baseline is read one way by every caller. A project root does not show that it is a part of
another project, and is read alone only where the run is given the option. `ddd compare` has no
`--standalone` of its own: a component file given as the baseline is read under that floor, as
above, and one given as the candidate is read as a project's file is, an input nobody in it produces
being its own error, though the condition of that input is graded as above. Two versions of a
component with inputs are therefore compared with `ddd check --baseline --standalone`, the command
that takes the option. An archived dictionary carries no mark of how it was read,
`ddd dump --standalone` included: the mark is a change of the format and is *planned*, so a
comparison with such a dump on either side takes it for a whole project's, whose readers it records
as they were and whose conditions say where its objects are. Nor does it say which variables were
left out of it: two such dumps that both lack one are compared without a word on it.

A candidate given as a description is analysed too, and all of its findings are reported at their
own severities, and its renames are written, whatever errors the baseline carries: a broken baseline
withholds nothing of the candidate's, and one that could not be read at all, which leaves nothing to
compare, still lets the candidate's findings be reported. A file that is neither a dictionary nor a
description - it states no `format`, no `project` and no `component`, a file holding only a `name`
among them - is no delivery, and is refused on either side in those words rather than read as an
empty dictionary: the finding is `schema`, and the side is one that could not be read. The verdict
is that the candidate can replace the baseline exactly when no finding of the run is reported as an
error - the candidate's own, the baseline's carried ones and the comparison's alike - and the exit
code follows the verdict ([section 7](#7-tool-interface)). `ddd compare`, `ddd check --baseline` and
the Compare tab of `ddd gui` give one pair one verdict, since they ask one function: the tab counts
the open project's own errors in it as the commands do, under the strictest reading of the build
records that grade it, and says how many the project has of its own. A finding of the comparison,
whichever check it is of, is graded so too: each record grades it by its `-W` and `--strict`, as a
command given these options does, and the strictest of their severities counts. A record's `-W`
naming a check that only a plugin of the baseline registers is one of the project's own errors in
the tab, `plugin-invalid`, since the analysis of the project alone knows no such check, as
`ddd check` given no baseline knows none; a command comparing with that baseline accepts it. While
`plugin-changed` stands as an error, as it does by default, the tab counts it as one of the open
project's own errors, so its verdict is a refusal until the server is restarted or the plugin's file
holds the bytes it was imported from again, where the commands, which import every plugin afresh,
never file it. A plugin that a baseline given as a description names by its path is held to the
same: the tab files `plugin-changed` among the errors the baseline carries, prefixed as they are and
graded as a finding of the comparison is. Where the tab refuses a baseline, it gives beside the
reason, as far as the baseline could be read, the path of each such plugin that changed since the
server imported it, since one mended meanwhile goes on being run by its old code. When the baseline
carries an error, the comparison is made and the verdict is a refusal; when a side cannot be read,
no verdict is printed and the exit code is 1. `ddd compare` reports the errors of both sides at
once. `ddd check --baseline` does not read the baseline of a project that did not load, or loaded
with an error that stops it being analysed: that run has the project's errors to report, and the
baseline's come once they are mended.

In plain text the report closes with a verdict line naming the two files and saying whether the
candidate can replace the baseline; it names them by file name, and by the paths as they were typed
where the two file names are the same, as they are for two deliveries of one project kept in a
directory each. `ddd compare --renames <file>` writes beside it the old-to-new name pairs the
comparison established, so that a calibration dataset, a recording or a test script keyed by the old
spelling can be migrated without parsing the findings: a JSON list of objects
`{"id", "from", "to"}`, one entry per paired object whose name changed, sorted by `to` with an index
counted as a number, `[]` when nothing was renamed; an instance is listed once per leaf that both
sides have, the `id` of each entry being the instance's `id` followed by the member's path below the
instance as the access path spells it - `.latest` for a member of a single structure, `[2].raw` for
a member of the third element of an array of them, with no `.` before the index - and once, under
its own `id`, where the two sides have no leaf in common. A variable renamed as it passed from one
form to the other (below) is listed once as well, under its own `id`. The file is written as
`ddd dump -o` writes a dictionary: its directory is made, it is staged beside its target and renamed
onto it, and it is left alone when it would not change. It is written whether or not the comparison
found errors, because a delivery that cannot be accepted still needs its renames listed - and not at
all when a side could not be read. Both `--renames` and `--plugin` belong to `ddd compare`;
`ddd check --baseline` runs the candidate's own plugins and writes no rename list.

A change **shall** be graded by what it costs the consumers.

Errors, because the consumers of the object become wrong, whether or not they still
compile:

- `removed-object`: an object is gone that a component read, or an output of a component
  read alone, whose readers the run was not shown. An instance with no leaf is one,
  said at the variable; one that has leaves is said by its leaves, and not a second time.
- `changed-interface`: kind, datatype, unit, scaling, shape, referenced objects, locality, where a
  table keeps its point counts, the width of a bitfield, the `type` an instance names, the layout of
  an instance or the value of a constant changed. Scaling is the conversion, compared by its kind
  and by its parameters, and an enum by its name together with its enumerators in order; a
  description, of an object or of an enumerator, is documentation and is never compared. A
  conversion table compares by its `interpolate`, its `default` and every one of its points, a
  number by its value and not by its spelling; a message states how many points such a table has,
  not each, and so names the first one that differs. An enum inside a project compares by its name
  alone ([section 4](#4-consistency-checks)), because `enum-conflict` owns the enumerators there and
  reporting them twice said nothing; a comparison of two deliveries has no such finding to leave
  them to, so it compares them itself. A referenced object is compared as the object the reference
  names and not as its spelling: where the two referents pair as one object, by `id`, or by name
  where no `id` says otherwise, nothing changed, so an axis renamed under its `id`, the curve
  following, is the axis's rename alone; and a spelling kept while the name passed to another object
  is a change, which the message says in so many words, `now names a different object`. Locality is
  whether the object is local to its component ([section 2.1](#21-scope)); a local object becoming
  shared, or the reverse, changes who **may** use it. A bitfield's width and the layout of an
  instance are what a released structure fixed for its consumers
  ([section 3.7](#37-type-description)), and a consumer may be a binary compiled against the
  baseline's headers: narrowing a field changes the value every reader takes out of the word, and
  widening one moves every member after it. The layout is read from the dictionary's `types`
  ([section 5.3](#53-data-dictionary)): the members of the variable's structure in order, each by
  its name and by what it holds, a nested structure expanded into its own members whatever it is
  called, an external member by its type's name, its header and its `dimensions`, and each dimension
  of a nested or an external member by its spelling and by its value, a constant's being the value
  the dictionary's `constants` give it. A member holding a value answers for its datatype, its width
  and its `dimensions` at its leaf, which compares them. Any other difference of the layout may
  leave a reader of the baseline reading a member, or an element, other than the one it was built to
  read, while each leaf the two share still compares identical to the byte - a member inserted,
  removed, renamed or reordered, a nested structure grown or rearranged, a nested array resized, an
  external member retyped, given another header or resized - and is reported once, at each variable
  whose layout it changes, naming the variable's structure and where the two layouts part; a
  structure in no variable's layout changes nothing a reader reads. The one exception is a member
  added after every member of the structure of a single variable, which moves nothing a reader of
  the baseline reads and is the addition of the leaves it contributes; added to the structure of an
  array of structures, it moves every element after the first, and added to a nested structure, it
  is a nested structure grown. An instance's `type` is what every consumer's header declares, so
  renaming the structure changes the interface even when its members are untouched, while a
  structure nested in it is reached through the member that holds it, so renaming that one with its
  layout kept changes nothing. Turning `volatile` on, from false to true, is a change of interface
  for an object a component reads or an output of a component read alone; it is reported here once,
  at the variable for a structured one, and not again as `changed-storage`: a reader compiled
  against the baseline's headers reaches the object through an lvalue that is not volatile, which C
  leaves undefined. A constant is compared as an entry, by its name, on its value: every constant
  reaches the generated header as a macro and the A2L as a `SYSTEM_CONSTANT`, whether or not an
  object is dimensioned by it, so a changed value is a changed interface, said at the constant. The
  value is the number and also which of the two it is, a whole number or a fractional one
  ([section 3.9](#39-constant-vocabulary)), since that is what the macro expands to: `2` respelled
  `2.0` **shall** be `changed-interface` as a changed number is, a reader's `#if N == 2` or
  `x[N]` no longer compiling and its `a / N` turning from an integer division into a floating
  one, and so **shall** `0.0` respelled `-0.0`, the macro carrying the sign as the stored bytes
  of an initial value do, while `2.0` respelled `2.00`, `1000.0` respelled `1e3` or a whole `0`
  respelled `-0` reaches the outputs as it did and is no change. An
  object it dimensions says its own shape at the object as well, because the macro and the size are
  two facts and neither stands for the other, and that shape is told with the size each constant
  gives, `[N=8] != [N=4]`, since the spelling alone reads the same on both sides of a size that
  changed behind it. The description of a constant is documentation and is never compared, and a
  baseline of format 3 or older, which recorded no constants, has none to compare them with. The
  header of an external member is part of the layout above, and is said once, at the variable. A
  variable that passes between a plain object and a structured one is this check too, said once,
  at the variable (below).
- `renamed-read-object`: an object of the baseline that a component read, or an output of a
  component read alone, is offered under a different name. A reader may be a binary compiled against
  the baseline's headers, and it looks for a spelling that is gone. It is found as `renamed-object`
  is, by the `id` ([section 3.3](#33-data-object-definition)), and reported with the readers named,
  or said not to be known where it is an output of a component read alone; an instance's rename is
  said under the path of each leaf that both sides have, each leaf answering for the readers of its
  variable, and at the variable where the two sides have no leaf in common. A check has one
  severity, so a project's `-W renamed-object` relaxes only the warning below and does not reach
  this error; that is why the rename's pair of ids runs the other way from the removals', and
  `renamed-object` keeps the plain id for the unread rename.
- `narrowed-condition`: a condition added to an object a component reads or an output of a component
  read alone, or one replaced by another, so the builds the object is present in changed. A reader
  may be a binary compiled against the baseline's headers, and in a build where the new condition is
  false it looks for an object that is not there and does not link. DDD cannot weigh one condition
  against another, so it takes a replacement as the builds changing, and it names the readers, or
  says they are not known. One written with other spaces between its parts is the same condition,
  and no change ([section 3.3.1.4](#3314-description-and-condition)). A check has one severity, so a
  project's `-W changed-condition` relaxes only the warning below and does not reach this error; the
  same narrowing of an object nobody reads, and a condition going away, stay `changed-condition`.
  The condition of an input of a component read alone is the reader's own and not the object's where
  the candidate is read alone too and does not produce the object, and is then never this check
  (above).
- `reused-name`: a name of the baseline now names a different object. Three things prove it,
  and a rename proves it from either end. Two ids stated under one name that differ prove it
  outright. So does the baseline's object under that name having already been paired, by `id`,
  to a *different* name elsewhere in the candidate - which proves that whatever still answers
  to the name in the candidate is not it. And so does the candidate's entry under that name
  having been paired, by `id`, to a *different* name in the baseline - which proves the same
  thing from the other side: what the candidate publishes under the name is something the
  baseline called something else, so the name was freed by a removal and taken by a rename in
  the same delivery. In the second and the third, the entry that states no `id` of its own is
  the one nobody has to read: the pairing has already settled it. It is reported above the
  removal it accompanies - findings at one location keep the order they were reported in -
  because it is the failure that compiles, links, runs and reads the wrong storage: a
  calibration dataset or a recorded measurement keyed by that spelling binds to the new object
  exactly as readily as it did to the old one, and nothing about the delivery looks broken.
  When the baseline's object survives elsewhere in the candidate under a new name, the finding
  carries a note saying so, and when the object now under the name arrived there by a rename,
  a note names what the baseline called it; a swap carries both. A project that reuses names
  deliberately relaxes the check with `-W reused-name=warning`. It is said once, at the name; two
  instances that have a leaf in common are told instead at each path at which both have one, that
  being what a dataset is keyed by.
- `uncompared-object`: a variable of a component read alone names a constant, a type, an axis or a
  measurement that no file given for that side declares, itself or through what it names: a
  structure with a member of such a type, a curve over an axis of such a size. The dictionary of
  that side then holds neither its size nor its datatype, so whether it changed is not known, and
  what is not known cannot be said to replace anything. It is said of two declarations that read the
  same as well, since what they name may have changed behind them: once for each variable, with what
  is missing (five names at most, and how many more), the side it is missing on, and a note on what
  to give for the variable to be compared. The side that such a component is compared with is asked
  as well, a project read whole among them. A variable that the files given leave unresolved by a
  fault of their own - a size that is no whole number, an axis that is a curve - is told too,
  without that note where neither side lacks a file: the analysis of that side names the fault, and
  a run that relaxes that finding knows no more of the variable. The variable is paired as any other
  is, by the `id` its declaration states or by its name, so its rename, and its name's passing to
  another variable, are told beside it. One that the other side does not declare is gone or new, and
  graded so, unless that side is an archived dictionary, which may lack the variable for the same
  reason and does not say so: it is then this check. A component that declares the type or the
  constant itself, or the axis or the measurement as an input
  ([section 3.2](#32-software-component-description)), is compared whole, and so is one handed over
  with the files it shares, by a project root listing them, under `--standalone`. A project that the
  component is taken into is compared with that root by `ddd check --standalone --baseline`, and a
  plain `ddd check` of the project stays beside it, since the option holds back the checks that need
  every component. A project that can live with not knowing relaxes the check, and is then told of
  such a variable that it is gone, new or renamed, and nothing else that its declaration shows. Of
  one that an archived dictionary does not hold it is told nothing, nor of a constant that is told
  with such a variable (`removed-constant`, below).
- `missing-producer`: an object or an instance had a producer in the baseline, and the candidate,
  given as a dumped dictionary, has a component that still reads it and none that produces it. A
  dictionary dumped from a project that failed is written all the same, and with no producer the
  object compared as `changed-owner` alone, a warning, and a replacement. It is the id `ddd check`
  gives the same fault ([section 4](#4-consistency-checks)), with its one severity and under the
  run's own `-W`, so that a project that relaxes it has chosen to hold such objects, and it is said
  in place of that pair's `changed-owner`, being the one fact. An object with no producer on both
  sides is no change the comparison makes: a dump of a component read alone holds every input it
  reads so, and a dictionary carries no mark of which a dump is. An input that arrived with no
  producer is `added-object` alone. A candidate given as a description has it said by its analysis,
  and `changed-owner` is not said beside it there either. The one exception is the floor of
  `ddd check --standalone`, which silences that analysis for what a component read alone was never
  shown and does not reach a producer the baseline had: the comparison then says it, once, as an
  error whatever the floor says - the grade an output gone from a component read alone has, and what
  fails the gate for a component that turns an output into an input - and a project's own
  `-W missing-producer=ignore` still silences it.
- `removed-constant`: a constant of the baseline is gone. A reader that uses its macro no
  longer builds, so it is an error whether or not an object is dimensioned by it. A constant
  has no `id`, so one renamed is this finding for the old name and `added-constant` for the
  new one. In a comparison with a component read alone, a constant that one side declares, and that
  the other lacks for a variable told as `uncompared-object`, is told with that variable and is
  neither gone nor new: it may be there in a file the run was not shown, a component taking from a
  shared file now what it declared itself before. Where a variable that is new, or gone, is all that
  names it, what is said of that one names no constant, and the constant is gone, or new.

Warnings, because behaviour or tooling changes while no consumer is certain to become wrong,
`widened-limits` being the one where a consumer can:

- `renamed-object`: an object of the baseline is offered under a different name and no component
  read it; its `id` is what says so ([section 3.3](#33-data-object-definition)). A rename that also
  changed the interface **shall** report both findings rather than only one, and a baseline recorded
  before an id existed on either side **shall** infer no rename - it is reported as a removal and an
  addition, exactly as `missing-id` warns it would be ([section 4](#4-consistency-checks)). Warning
  rather than error for an object nobody reads: every consumer names the object it reads, so a
  rename that left one behind already failed `ddd check`; what breaks is outside DDD's sight -
  calibration datasets, recordings, test scripts and requirement documents keyed by the old
  spelling.
- `removed-unused-object`: an object is gone that no component read, an instance
  with no leaf included.
- `changed-storage`: the initial value, the volatility, the section or the measurement raster
  ([section 3.10](#310-measurement-rasters)) of an object changed, or the event or cycle of a
  raster, which are compared as entries by name and said at the raster, the cycle by the period it
  resolves to and not by its spelling; a raster that came or went is not said, because an object
  that names it says its own change of raster; `volatile` turned on for an object a component reads
  or an output of a component read alone is `changed-interface` instead, and turned off it is this
  check whoever reads. On a calibration object the volatility also decides whether a tool can still
  change the value in a running target, the section says literally which memory the object ends up
  in, and the raster which event a measuring tool receives the value in. An `init` is compared as
  the storage it produces and not as it was spelled: a scalar written for an array is the array it
  fills, and a string's text is the character codes it stands for followed by the zeros that pad the
  array ([section 3.3](#33-data-object-definition)), so a delivery that respells an initial value
  without moving a byte of it replaces its predecessor. A scalar is the array it fills only when
  every element of the array holds it: two arrays that differ in any element, such as a square map
  and its transpose, are two initial values, and the finding names the first index where they part,
  the elements taken in the order C lays them out. A floating point `-0.0` is not `0.0`, since the
  sign bit is a stored byte, so an initial value changing from one to the other is a change; in an
  integer datatype `-0` is `0`. Two spellings are the tool's own offer, the scalar that fills a
  whole array and the text a string's codes spell, and a finding naming them is what the description
  writes: the two values as JSON, cut short past a few elements when the array is long, with the
  first index at which they part named beside them. An object stating no `init` stores zeros, so
  adding `0`, `[0, 0]` or `""` to one that had none moves no byte and is no change, in either
  direction. What the project of a component read alone states of an input of it is no change of any
  of these but the volatility (above).
- `narrowed-limits`: the physical limits got tighter, so calibrated data may no longer
  fit; it is the grade of calibration data and of a measurement nobody reads. The two ends
  are compared with the relative tolerance of `limits-out-of-range`
  ([section 4](#4-consistency-checks)), 1e-11 of the larger end or of the larger of the two
  terms the conversion adds up to either end, a stated end included - its offset, and the end
  less that offset - because most limits are derived and a derived end is the product of a
  float: a candidate that writes
  down the limits its datatype and conversion imply is not narrowing the range of a
  baseline archived before those ends were rounded, nor is one stating the round number
  an end a sum cancels near stands for, `0.001` where a `uint16` under factor `0.1` and
  offset `-6553.499` computes `0.0010000000002037268`; and an end whose digits run past
  twelve, which this version keeps whole, is not narrowing the twelve digit decimal
  nearest it that a baseline archived before carries
  ([section 3.3](#33-data-object-definition)). The tolerance is never less than a unit of
  the larger end's twelfth digit, twice the most such an end lies from that decimal.
  A `uint32` whose `max` goes from 4294967295 to 4294967291 is `narrowed-limits`, as is a
  `float64` whose `max` goes from 1000000 to 999999.9995.
- `widened-limits`: the physical limits of a measurement somebody reads, or of an output measurement
  of a component read alone, got wider, so a reader sized for the range of the baseline may meet a
  value it was not written for. The ends are weighed as `narrowed-limits` weighs them.
- `changed-owner`: another component produces the object now, or one does where none did. The
  producer that the project of a component read alone has for an input of it is no change (above).
- `changed-condition`: the preprocessor condition changed, namely the producer's, which is
  the one the dictionary records on the object
  ([section 3.3.1](#331-one-object-several-declarations)). A condition going away is this
  check whoever reads the object, because the object is then in every build; one added or
  replaced is this check only for an object nobody reads, and `narrowed-condition` where a
  component reads it or it is an output of a component read alone. On an input of a component read
  alone, where the candidate is read alone too and does not produce the object, the condition is the
  reader's own (above): replaced or dropped it is this check, and added it is `removed-input`.
- `changed-a2l`: the resolved A2L presentation changed, that is the export (compared as resolved,
  [section 3.3.1](#331-one-object-several-declarations)), `format` or `display_identifier`. The
  instance's name at the head of a composed `display_identifier` is not a change of it, a rename of
  the variable being the leaf's `renamed-object` or `renamed-read-object`; one a leaf's own member
  states has no such head. A changed unit is `changed-interface`, and descriptions, of objects and
  of enumerators alike, are not compared. What the project of a component read alone states of the
  entry of an input of it is no change, unless it leaves out of the A2L what the component asked for
  there (above).
- `project-mismatch`: the two dictionaries name different projects, so the baseline is
  probably not the predecessor of this candidate.
- `missing-plugin`: the baseline or the candidate records a plugin
  ([section 3.11](#311-plugins)) that is not among the candidate's, so that plugin's
  comparison rules did not run. Once per plugin and side, reported at the file that records
  it, because a comparison that silently skipped a rule would be a confident verdict with a
  hole in it. Each side given as a description runs the plugins it names for its own analysis
  (a run given `--no-plugins` runs none); the comparison hooks are the candidate's (or
  `--plugin`'s for a dumped candidate), and `missing-plugin` is reported for a plugin either
  side records that the comparison did not run - including one this run did load, for the
  baseline's own analysis, whose comparison rules are therefore not in play. A severity
  override naming a check of such a plugin is accepted, since the run knows it. A plugin the
  candidate names and its read skipped (`--no-plugins`) is not missing: a plugin's name is
  known once it ran, so while the candidate's read skipped one, none is reported for a plugin
  the baseline records, any of them being possibly that one, and `plugin-skipped` says that it
  did not run.

Information:

- `added-object`: the candidate declares an object the baseline did not, an instance with no
  leaf included.
- `added-constant`: the candidate declares a constant the baseline did not, which no reader
  of the baseline can be disturbed by.
- `narrowed-read-limits`: the physical limits of a measurement somebody reads, or of an output
  measurement of a component read alone, got tighter, which is an information, because a reader
  still gets values inside the range it was written for.
- `removed-input`: an input of a baseline that is a component read alone is gone, or, where the
  candidate is read alone too and does not produce the object, is put under a condition where it had
  none: the component stops reading it, in every build or in some, which harms nobody. Reported only
  against a baseline read alone.
- `uncompared-point-counts`: neither side stores the number of points of a curve, a map or an axis,
  and no file given for a component read alone says so of it: not its project, which was not given
  or states no `point_counts` ([section 3.1](#31-project-description)), and not the component
  producing it ([section 3.2](#32-software-component-description)). DDD takes such a table to store
  none, as in a project that says nothing, and the project the component comes from may say
  otherwise, so whether that changed is not known. It is said once for a side, naming the tables
  (five at most, and how many more), and not where neither side says it, as two component files
  delivered to one project do. Where the other side does store the counts, the table is
  `changed-interface` whether or not it stored them all along, because a reader built without them
  takes every value from the wrong place, and a note says what the silent side was taken to store,
  and what to give if that is wrong.

A `removed-object` or `removed-unused-object` finding, or a `removed-input` one of an input that is
gone, carries a note when exactly one addition in the candidate is identical to it in interface,
storage and references, and under a different name:
`'X' was added with an identical interface; if that was a rename, the id did not travel with it`. It
asserts nothing and pairs nothing - the two may simply be different objects - and stays silent the
moment more than one addition matches equally well. It stays silent too where a delivery offers
more than eight additions that match it in interface and storage, whatever each of them refers
to: such a crowd is not searched, the note being advisory where the answer to it is not. A
removed instance with no leaf carries no such note, since it has no interface to match an
addition on. This is the only part of the feature that helps a project which never adopts `id`
at all.

A member of a structured object ([section 3.7](#37-type-description)) has no declaration of its own
to carry an `id`. The variables are therefore paired first, by `id`, or by name where no `id` says
otherwise, and a member **shall** be looked for in the variable its own is paired with, at the same
path below it, and nowhere else. Its whole path is no identity, since it begins with the variable's
name: where the name of a deleted variable passes to a renamed one in the same delivery, one path
can reach a member of each, and the deleted variable's is gone all the same, and reported as gone.
Renaming the instance keeps every member paired, each reported as a `renamed-object`, or a
`renamed-read-object` where a component reads it, under its path, which is what a migration tool
needs, while renaming a member of the *type* changes the path and is reported as a removal and an
addition, exactly as an object without an `id` is, and as the changed layout of each variable whose
layout holds the type. The gap is known; closing it would mean an identity on a type's member.

A structured object **shall** be compared as the variable it is and not only through its members.
The variable answers for what no member carries - its `type` and its layout - and for what every
member carries only because the variable states it: its `kind`, its array shape and its locality as
interface, and its volatility, its section, its raster, its producer and its condition as storage
and as their own findings. Each of those is therefore reported once, at the variable, where the
declaration that states it is. Reported under the members instead, one edit on one declaration was
one finding per member of the structure, and one per member of every element of an array of them,
each naming a path for a change that is on one line. A member's own change is told at every path
that reaches it, and the paths are in the order `ddd list` gives them, an index counted as a
number - `[2]` before `[10]` - as are the removals, the additions and the renames. What is left at a
member is what the member itself states: its datatype, its meaning, its shape, its width in bits and
the A2L entry it asks for. The `export` of the instance's own `a2l` block is the exception among
what the variable states: it is folded into each leaf's ([section 5.3](#53-data-dictionary)), so a
change of it is told at every leaf it changes, as that leaf's `changed-a2l`. The block's `format`
and `display_identifier` reach no record ([section 3.7](#37-type-description)) and are not
compared.

A structure holding only members of external types, at any depth, holds nothing DDD can see
into, and its variable has no leaf. What a leaf says of a variable - that it is gone, that it
went under another name, that its name is another object's, that it is new - is then said by
nothing, and a variable could be removed, renamed or reused with no finding at all while every
reader's header lost the declaration, or found another object where the name was. Such a
variable **shall** therefore be reported as an object is, at the variable, and graded as one:
its removal is `removed-object`, or `removed-unused-object` where no component read it, and
where the baseline is a component read alone it is graded by its scope as an object's is; its
rename is `renamed-read-object`, or `renamed-object` where no component read it, and is in the
migration map; another `id` under its name is `reused-name`; and a variable that arrived is
`added-object`. Which leaves can say it depends on the finding: for a removal those of the
baseline's variable, for an addition those of the candidate's, and for a rename or a reused name,
which are said of two variables, those the two have in common. A variable whose leaves say it is not
said a second time at the variable. Two variables that have leaves and none in common - every member
renamed together with the variable, or the name passed to a structure of other members - **shall**
have the rename or the reuse said at the variable, as one with no leaf has.

A plain data object and a structured one are two forms of one thing, a variable with a name and
an `id`, and the two forms share one space of names and one of ids. A variable that passes from
one form to the other - a `uint8` of flags turned into a structure of `bits` members is the
ordinary case - **shall** therefore be paired as any object is, by its `id`, or by its name where no
`id` says otherwise, and reported as `changed-interface`, once, at the variable, naming what it
was and what it is: every reader's header declares another type, as it does where a `uint8`
becomes a `uint16`. It is not one name gone and the same name new. The leaves the structure
brings are the additions they are, and the leaves a structure takes away with it the removals. A
name that the two forms state under two different ids **shall** be `reused-name`, as it is between
two objects of one form. Across the two forms a finding **shall** be said once, at the variable,
whichever form the baseline has, since no leaf of the one answers to anything in the other: the
change of form, a name reused, and a rename of the variable, which is graded as any variable's is
and is in the migration map under the variable's `id`. Beside the change of form the two are
compared on what both forms state at the variable - its volatility, its section, its raster, its
producer and its condition - each reported as it is for any variable, its `kind`, its array shape
and its locality being part of the one `changed-interface`. What a plain object states and a
structure leaves to its members - limits, an initial value and an entry in the A2L - has nothing
to be compared with and is not reported, the change of form being the finding to act on.

Limits **shall** be graded by the direction the data flows. Calibration data flows into the
software, so widening its limits **shall** be silent, because every value the baseline
allowed still fits, and narrowing them is `narrowed-limits`. The limits of a measurement
somebody reads are what the producer states for its readers, which may hold a lookup indexed
by the value or a clamp sized for it, so widening them **shall** be `widened-limits`, a
warning, and narrowing them **shall** be `narrowed-read-limits`, an information, because a
reader still gets values inside the range it was written for. A range that moved both ways
is a widening for such a measurement, whose reader may meet a value on the side that grew, and
a narrowing for calibration data, of which a value the baseline allowed no longer fits. A
measurement nobody reads has no reader to promise anything to, and keeps the
grades of calibration data. Limits that changed **shall not** be reported on an object whose
interface changed as well: the interface change is the finding to act on, and the limits
would only bury it. This is deliberately coarser than reporting only a change of limits that
is a consequence of the interface change, which nothing can decide; an independent change of
the limits of the same object is therefore also held back until the interface change is
resolved. The interface meant is what `changed-interface` compares of the object itself - its
kind, datatype, unit, scaling, shape, referenced objects, locality, where a table keeps its
point counts and the width of a bitfield - and, for a leaf, also what its variable answers for as
interface: the variable's kind, its locality, its `type`, its array shape and its layout.
`volatile` turned on is not part of it, although it is reported as `changed-interface`: it
changes how a reader may reach the value and nothing the limits bound, so limits that changed
beside it are reported.

A dictionary of an older format is read with the defaults of that format: a baseline at format 3 or
older states no `dimensions`, so shapes compare by value alone, and one that holds a structure,
whose members it spelled another way, is refused, no release having written a format before 4; one
at format 4 or older records no raster, so each of its objects reads as placed in none, and one the
candidate places in a raster is `changed-storage`; one at format 5 or older records no `id`, so its
objects pair by name and no rename is read against it; one at format 6 or older records no
`plugins`, so `missing-plugin` cannot fire for it; and one at format 8 or older records no
`point_counts`, so its curves, maps and axes read as `none`, the layout it described, and each of
them the candidate resolves to `leading` is `changed-interface`. What the later formats added beside
that needs no default, an older dictionary holding none of it and reading back unchanged: one at
format 7 or older holds no `string` conversion, no `init` written as text and no constant that is
not a whole number of at least 1, one at format 9 or older no leaf whose `display_identifier` is a
path, and one at format 10 or older no `table` conversion. One at format 10 or older records an
object under an enum with the enumerators of the object's own declaration, which are another list
than the enum's one ([section 3.4](#34-conversions)) where declarations of the enum disagreed. Its
`enums` hold the list the types header of that delivery declared, and a reader was built with that
header, so each object of such a dictionary **shall** be compared by the entry its enum has there;
an enum without one, which that header did not declare either, is compared as each object records
it. The limits such a dictionary records are what that delivery's A2L offered, and stay as they are.
The `COMPU_VTAB` of that A2L held the list of whichever object was written first, which the
dictionary does not record, so a table that differs is no finding. Adopting a scalar type is not a
change of interface, because the dictionary records the datatype a type resolves to
([section 5.3](#53-data-dictionary)).

## 5 Generated artefacts

`ddd generate` **shall** own the directory it writes into. It records the files it wrote
there, the artefact each of them came from and a SHA-256 of the bytes written, in a manifest
named `.ddd-manifest.json` beside them, and on a later run it removes the recorded files it no
longer writes: a component dropped from a project stops being rendered, and its header - which
no build system can declare, its name coming out of a description file rather than out of the
template directory ([section 7.1](#71-build-system-integration)) - must not stay on every
component's include path. Three rules bound this. Only files the tool itself wrote are ever
removed: a file the manifest does not name is left alone, whatever it looks like - but for the
stage of a run, a file DDD itself wrote under a name only DDD gives a file
([section 7](#7-tool-interface)) - and so is a file it names that no longer holds the bytes
recorded for it - edited or replaced by hand, or renamed into place by a run that then failed -
or that cannot be read, which the run leaves in place, names in a note, and records no longer,
so that no later run takes it back. A recorded
file is weighed by what it is on the disk, not by its spelling alone: one that is, under another
name, a file the run writes - a disk that does not tell case apart names one file both
`Sensor.h` and `SENSOR.h` - is no file the run no longer writes, and stays. A file that DDD knows
the run read ([section 7](#7-tool-interface)) is not removed either, though the tool wrote it: a
header that a template now includes, or a module that a plugin now imports, has become one of the
project's sources, and is left in place, named in a note and recorded no longer in the same way. And
only the artefacts the run produced are weighed, so `ddd generate a2l` into the directory a
`generate all` filled regenerates the A2L without touching the C sources
([section 6](#6-address-information)), and so does a run that subtracts an artefact with
`--without` or stops naming a plugin. A dictionary a run writes into that directory, at any
depth, with `--dictionary` ([section 7](#7-tool-interface)) is recorded as an artefact of its own:
a later run that names no `--dictionary` leaves it on the disk and in the manifest, and one that
names another path removes it, while a dictionary written outside the directory is not recorded,
and no run removes it. The manifest is written in the same all-or-nothing
step as the artefacts and renamed after them and after the removals, so a run that fails
before its manifest is in place records nothing, removes no file before every artefact is in
place, and of what it wrote keeps only what a failure cannot take back
([section 7](#7-tool-interface)): a file it had renamed over one that existed, and a fifo or a
device it had written through. Once the manifest's rename is made the run is whole: an interrupt
arriving then leaves the manifest and the files in place, though the run still ends as
interrupted. A run whose output has not changed rewrites nothing, the manifest included; and
`--dry-run` reports what it would remove without removing it. Once its manifest is in place, a
run that writes also takes away the stage ([section 7](#7-tool-interface)) a run killed before it
was done left beside a file the last manifest or the new one names, or beside the manifest
itself. A run that fails before then takes away no such stage but the one at the name of a stage
it makes itself, which every run that stages a file takes away first; a dry run takes none away.
A manifest whose `format` this version does not know is one it declines rather than misreads
([section 3.6](#36-build-record)): it removes nothing that run and records what it wrote. A
manifest of `format` 1, which a DDD before this one wrote without digests, names files the run
has no bytes to weigh against: it removes none of them either, and records what it wrote. Two
`generate` runs into one directory at once are not supported, even of artefacts that share no
file: they share the manifest, which each may read before the other has written it, and its
stage, which both write under one name, so one of the two can fail, and the record left behind
can name the files of one run alone - a file it leaves out is one no later run removes. The
CMake module never starts its two runs at once: the A2L's step after the link waits for the
image, which is built from what the generation before the link wrote
([section 7.1](#71-build-system-integration)).

### 5.1 C code

The C sources **shall** be rendered from templates the *project* provides, and DDD
**shall** ship no default set. What the generated code looks like, that is the comment
convention, the banner, the include guards, and whether an object is commented and in which
form, does not follow from the declared data: it is the house style of the software the
code is generated into, it differs between projects, and a generator that fixes it imposes
one project's habits on every other. DDD therefore owns the data, and the project owns its
presentation. Example templates **shall** be shipped and locatable, as a starting point to
copy rather than as a fallback.

The set of generated files **shall** follow from the template directory alone, so that a
build system can declare its outputs without running the generator first:

| template | renders to |
| --- | --- |
| `<name>.jinja2` | `<name>`, once per project |
| `_<name>.jinja2` | nothing; a helper the other templates **may** import |
| any other name holding `{component}` | one file per component, the component's name replacing the placeholder |

The component name replaces every occurrence of the placeholder verbatim, wherever in the name it
stands, so a component `SensorHub` renders `{component}.h.jinja2` to `SensorHub.h` and
`x_{component}.h.jinja2` to `x_SensorHub.h`, and the case of a generated
file is the case of the component's name. A component's header, `<name>.h`, takes the place
of a header of the C library or of an external type's wherever the include path finds it
first, so `name-collision` refuses a component named after either, without regard to case,
and after a Windows device ([section 4](#4-consistency-checks)). A template in a
subdirectory of the template directory is importable but never rendered. A project template
receives two variables: `filename`, the name of the file being rendered, and `model`, the
resolved view of the dictionary; a `{component}` template additionally receives `header`,
the view of its component. The names those views give a template - the attributes of the model,
of a variable and of a component's header - are documented in the templates page of the
documentation, under *What a template receives*, and that page is the contract a project's
templates are written against, as the plugins page is a plugin's ([section 3.11](#311-plugins)); the
example templates are a worked set. The rendering is strict: a name a template misspells, or a
template that does not parse, is a usage error naming the template, the line and, for a
template rendered per component, the component ([section 7](#7-tool-interface)), not
silently empty output; so is any other exception a template's own body raises - a division
by zero, a filter handed the wrong type - reported the same way rather than as a python
traceback. A template directory containing no template, and two artefacts claiming the same
output path, are usage errors rather than findings ([section 7](#7-tool-interface)). A
template is code: it is rendered in an unsandboxed template environment, so naming a
template directory runs what is in it, exactly as naming a plugin runs its module
([section 3.11](#311-plugins)).

Whatever the templates spell, the *data* they are given is fixed: measurements are writable
variables and calibration objects are `const`, each of them additionally `volatile` when
its declaration states so; a declaration that carries a condition is offered with that
condition, so that it can be wrapped in `#if` / `#endif`; and an input is declared as its
producer defines it, never `const` where the definition is not, since two declarations of one
object that disagree about their qualifiers are undefined (C11 6.2.7, 6.7.3); `ddd generate c
--const-inputs`, which wrote the disagreement, was removed in 0.12.0. The qualifier
reaches the hand written code that reads the object, so a project that turns `volatile` on
for an array finds that passing it to a helper typed for a plain `const` one no longer
compiles, and re-types the helper; the cast that would silence it is itself refused by a
warning set containing `-Wcast-qual`. Each object's unit, conversion and
limits are offered as well, the values the A2L states for it, so that a project can write
a scale macro of its own, and the example `{component}` template writes the factor and the
offset of a linear conversion as two macros beside each input and output, so that a rescale
changes the header every reader includes and the readers are compiled again; code that wrote
the number itself is not read, and a check compares descriptions and never a description with
code. The points of a conversion table are offered as well, and no example template writes them:
how the software reads such a table is its own. The declared constants
([section 3.9](#39-constant-vocabulary)) are offered to the templates as well, and an
object dimensioned by a constant carries the constant's name in its definition and in
every declaration; the example templates emit each constant as a `#define`. The enum
conversions a declaration states, or a structure member carries, or a declared type carries
whether or not any declaration names it ([section 3.4](#34-conversions)), are offered with
their enumerators, and the example templates emit a `typedef enum` for each; a variable
under an enum conversion is declared with its base datatype, the `typedef enum` being for
the enumerators alone. The declared structures ([section 3.7](#37-type-description)) are offered
too, each after every structure it nests, with its members in declared order and a `bits` member
with its width, and the example templates emit each as a `typedef struct` in the types header,
a bitfield as `uint8_t ready : 2`. A `string` object is declared as the byte array it is, and a text
`init` is offered as a C string literal with `"`, `\` and `?` escaped, the rest of the
array being zero by the rules of C. A curve, map or axis that stores its point counts ahead
of its values is offered flat, as [section 3.3](#33-data-object-definition) declares it,
with an initialiser even where it states no `init`. The headers of the external types in use
([section 3.7](#37-type-description)) are offered too, deduplicated and in the sorted order
of the spellings the types files give, compared character by character, so that an angle
form comes after a spelling that begins with a digit, a dot or a slash and before one that
begins with a letter, and the example
templates emit them as `#include` lines in the types header, so that a structure whose
member comes from a hand written header compiles without the template being edited.

The example templates generate the definitions into one file per project and the
declarations into one header per component, and the build integration of
[section 7.1](#71-build-system-integration) expects that arrangement. The asymmetry is
deliberate: splitting the declarations carries the scopes to the compiler, because in a
source that includes its own component's header alone a reference to a global the component
did not declare is an undeclared identifier, whereas splitting the definitions would carry
nothing, because after linking there are only symbols. Three things argue for the single
file instead.

Every object has a definition site. The objects of a project partition by owner, so a file
per owner would cover all of them but the ones no component owns, which arise whenever
`missing-producer` is relaxed, to generate a single component on its own or an image that
deliberately links a subset of the project. Those objects have no component and would have
no file; the project wide file defines them like any other.

The build system can name what it compiles. The rule above lets it derive the generated
files from the template directory, and a `{component}` template is the one entry it cannot
resolve, because the component names come out of the description files and, for an image,
the subset that matters comes out of its link graph. A generated header survives that: a
consumer finds it through the directory it lives in, and the build integration declares it
under the name it reads when the build is configured, so that its readers are compiled again
when it changes ([section 7.1](#71-build-system-integration)). A source has to be named
before it can be compiled, and a name read at configure time is one a renamed component
makes stale until the build is configured again.

The definitions reach the link whole. An object that no compiled code references, for
example a measurement only the calibration tool reads, has nothing to pull it out of a
library archive, so the definitions are compiled as a unit of their own and linked into the
image rather than into the libraries of the components that own them. A definition file per
component invites the second arrangement, in which the linker drops precisely the objects
nobody but the calibration tool reads, and the A2L is left describing storage the image
does not contain.

That holds for an archive and not for the linker's own collection of sections. A link with
`--gc-sections` drops a definition no code references once nothing else its section holds is
referenced either, the linker collecting sections and not objects. Compiled with
`-fdata-sections` each definition is a section of its own, and an object nobody but the
calibration tool reads goes; without it the definitions share the sections of their unit, and
such an object stays for as long as code references another object of its section. Where one
goes, the A2L then carries its object at address 0 or, given the image with `--image`, reports it
`address-missing`. Linking the demo this way with gcc 15.2.0 and GNU ld 2.46, as
`examples/cmake` builds it, dropped the four of its 22 definitions that no code references
with `-fdata-sections`, and none without it. The example template `ddd_globals.c.jinja2`
puts `DDD_RETAIN` before every definition, and it is empty unless the project defines it, so
that the C is what it was. On ELF a project that links with `--gc-sections` defines it as
`__attribute__((used, retain))`, which with gcc 15.2.0, binutils 2.46 and `-fdata-sections`
kept every object of the demo where the empty macro lost those four, and `used` alone lost them too;
it needs a gcc that knows `retain` and a binutils that keeps such a section. On PE gcc
ignores `retain`, so the macro does not keep a definition there, and a reference to the
object from code that is linked, or a linker script that keeps the section, does.

None of this forbids the arrangement: a `{component}` template renders a `.c` as readily as
a `.h`. A project that wants its definitions spread over several files **may** also write
several project wide templates, each rendering the part it selects, and the build
integration compiles every one of them; per-component sources it does not compile, for the
reason above.

Generated output is deterministic to the byte: objects are sorted by name within their
component's group, member paths by path, components keep the include order of the project,
and wildcard includes expand in sorted order ([section 3.1](#31-project-description)), so
the same project generates the same bytes on any machine. A component's own header keeps
the author's declaration order within each scope, and an object no component owns - one of
those that arise where `missing-producer` is relaxed - is grouped under `<unresolved>` in
the definition file rather than under a component. Names sort by code point, an
upper case name before every lower case one, which is a spelling rule rather than a
locale's, and the paths a wildcard include matched sort the same way, by the code point of
their POSIX spelling: nothing in a generated file is ordered by what the platform running
the tool thinks of a name. The one exception is an index within a member path, which counts
as a number: the members of an array of structures run `cell[2]` before `cell[10]`, in the
A2L's records and in its `GROUP` alike, and in the dictionary and `ddd list`. Whether two
paths are the *same* file still follows the platform ([section 3.1](#31-project-description)),
because that is a property of the file system rather than of the output.
Files are written UTF-8 with LF line endings, and the tool gives none a byte order mark but the
A2L of [section 5.2](#52-a2l), whose own format has no other way of stating an encoding. A rendered
file whose content has not changed is left untouched, so that a regeneration does not cascade into
a rebuild. A template that begins with a byte order mark hands it to the file it renders, the tool
stripping none.

Assignment of objects to freely chosen generated `.c`/`.h` files is *planned*.

### 5.2 A2L

ASAM MCD-2 MC output containing:

- `MEASUREMENT` for every measurement, `CHARACTERISTIC` for parameters, value blocks, curves and
  maps, `AXIS_PTS` for axes, except for an object that states `export: false`, unless the closure
  below brings it in, an object the build does not hold, a curve or a map whose axis the build
  leaves out, and an instance, which reaches the file as its leaves. No `MEASUREMENT` carries
  `READ_WRITE`: the file gives a calibration tool a measurement to read, and none to write.
  A value block under a `string` conversion is a `CHARACTERISTIC` of type `ASCII` whose length is a
  `NUMBER`, deposited through the value layout of its datatype, with `NO_COMPU_METHOD`, the raw
  range of the datatype as limits and no `MATRIX_DIM`; a string measurement is the `UBYTE` or
  `SBYTE` array it is, with its `MATRIX_DIM` and an `ANNOTATION` labelled `string` saying that the
  format has no string measurement, which no version of it has.
- `RECORD_LAYOUT` per datatype and storage category - the values of an object, the points of
  an axis, or, when a curve, map or axis resolves `point_counts` to `leading`, its own count
  ahead of that same data; maps are stored row wise, that is the C declaration is `[y][x]`,
  or, for one that stores its point counts, holds the values in that order behind them, and
  the A2L index mode is `ROW_DIR`. An axis layout states `INDEX_INCR DIRECT` and a value
  layout `ROW_DIR DIRECT`. A counted layout states `NO_AXIS_PTS_X` (and, for a map,
  `NO_AXIS_PTS_Y`) ahead of `FNC_VALUES` or `AXIS_PTS_X`, each in the object's own datatype,
  matching the C declaration, which puts the counts first
  ([section 3.3](#33-data-object-definition)); no `STATIC_RECORD_LAYOUT` is
  written for one, since a tool removing points compacts the data behind the new count.
- `AXIS_DESCR` with `COM_AXIS` and `AXIS_PTS_REF` for the axis of a curve or map.
- `COMPU_METHOD` shared between objects with the same conversion, unit and default display
  format - an integer and a float object under one conversion therefore share a method
  unless that conversion is an identity with a unit or a linear one whose `factor` and
  `offset` are whole numbers, where the integer defaults to `%8.0` and the float to `%8.3`
  and each gets its own method - and one `COMPU_VTAB` per enum a record in the file refers
  to, and one `COMPU_TAB` per method of a conversion table; a string gets no method. An enum some
  declaration names and no exported record uses is
  in the dictionary and not in the A2L, and gets no `COMPU_VTAB`: the conversion of a bitfield
  member a run leaves out, say. An enum bitfield the file carries gets its `COMPU_VTAB` as any
  record's enum does.
- `IF_DATA XCP` on every `MEASUREMENT` whose object resolves to a measurement raster
  ([section 3.10](#310-measurement-rasters)), naming the raster's event channel in the
  `DEFAULT_EVENT_LIST` of a `DAQ_EVENT VARIABLE` block, so that a tool preselects the event
  and an engineer can still pick another; a measurement resolving to no raster carries no
  `IF_DATA`.
- one `GROUP` per component one of whose declarations reaches the file, in any scope: one that
  only reads an object the file carries has its `GROUP`, and so has one whose only record is an
  axis it keeps out with `export: false` and another component's curve pulls in. The `GROUP`
  references every such declaration within its `REF_MEASUREMENT` and `REF_CHARACTERISTIC` blocks,
  the plain objects in declaration order and after them, in each, the leaves of the structured
  objects it declares by access path, an index counting as a number ([section 5.1](#51-c-code));
  a component none of whose declarations reaches the file gets no empty `GROUP`.
- the address field of every object taken from the address information (`ECU_ADDRESS` is
  the keyword the format uses for it), `SYMBOL_LINK` always, naming the linker symbol and the
  offset from it where the image placed the record ([section 6](#6-address-information)); an object the address
  information does not cover keeps address `0x00000000`
  ([section 6](#6-address-information)).
- deterministic order: records sorted by object name, member paths by path, `GROUP`s in the
  component order of the project. Inside the `MODULE` the record kinds come in a fixed
  order: `MOD_COMMON`, `MOD_PAR`, the `RECORD_LAYOUT`s, the `COMPU_VTAB`s, the `COMPU_TAB`s, the
  `COMPU_METHOD`s, the `MEASUREMENT`s, the `AXIS_PTS`s, the `CHARACTERISTIC`s and the
  `GROUP`s; within `MEASUREMENT`, `AXIS_PTS` and `CHARACTERISTIC` the plain objects by
  name, then the leaves of structured objects by access path; the `RECORD_LAYOUT`s,
  `COMPU_VTAB`s, `COMPU_TAB`s and `COMPU_METHOD`s by their generated names; the `GROUP`s as said.

The A2L is written as `<project name>.a2l` into the output directory (`-o`), beside the C
sources; a component generated on its own names the file after the component. Such a component
stands for the project wherever one is named: its name and its description are those of the
`PROJECT` and of the `MODULE`, its name the `PROJECT_NO` and its description the `HEADER`'s, as
they are the `name` and the `description` of the dictionary ([section 5.3](#53-data-dictionary))
and its name the `project` of `ddd list --format json` ([section 7](#7-tool-interface)). The file is
UTF-8 and opens with a UTF-8 byte order mark, then the generator comment and
`ASAP2_VERSION 1 61` - followed, in a file written with no address source, by a comment
saying so ([section 6](#6-address-information)) - and holds one `PROJECT` holding one
`MODULE`, both named after the project ([section 3.1](#31-project-description)). The mark
is the encoding declaration: ASAP2 1.6.1 section 1.5 says a reader detects the encoding from
a byte order mark and otherwise reads the file as ISO-8859-1, and the `ENCODING` keyword that
would say it in words arrives only with 1.7. Without the mark a unit such as `°C`, written UTF-8,
reaches a tool as `Â°C` or stops its parser; the A2L alone is given a mark by the tool, and
a template's own reaches the file it renders ([section 5.1](#51-c-code)). The `PROJECT` carries a
`HEADER` stating the project description, the project name as `PROJECT_NO` and the
generator with its version; the `MODULE` carries a `MOD_COMMON` stating the
byte order and the alignments (1/2/4/8, floats 4/8 by default; with `--image`, the
64 bit ones are the image's machine's, 4 on i386, where the tool holds the machine's ABI, and
the defaults stand for a machine it does not) and, when the project declares
constants ([section 3.9](#39-constant-vocabulary)), a `MOD_PAR` stating one
`SYSTEM_CONSTANT` per declared constant in name order. Every record spells its sizes as
resolved numbers, because the format accepts no symbol where a `MATRIX_DIM` expects a
count. The byte order is the build's to
state (`ddd generate a2l --byte-order little|big`, default little, emitted as
`MSB_LAST`/`MSB_FIRST`): it is a property of the target the description files cannot know,
and a tool reading multi byte values under the wrong one misreads every value, so a run that
gave neither the option nor an image reports the default (`byte-order-defaulted`).

Generated identifiers are deterministic: record layouts `RL_VALUES_<TYPE>` and `RL_AXIS_<TYPE>` per
datatype and storage category, or, for one whose objects resolve `point_counts` to `leading`,
`RL_MAP_COUNTED_<TYPE>`, `RL_CURVE_COUNTED_<TYPE>` and `RL_AXIS_COUNTED_<TYPE>`; computation methods
`CM_<enum>`, `CM_LIN_<unit>`, `CM_TAB_<unit>` and `CM_IDENT_<unit>`, the unit slugged into
identifier characters with `_2`, `_3` appended on a collision, one `COMPU_VTAB` named `VTAB_<enum>`
per enum a record refers to, and one `COMPU_TAB` per `CM_TAB_<unit>`, named `CTAB_<unit>` with the
suffix of its method. The slug of a unit spells `%` as `PCT`, `°` as `DEG`, `µ` as `MICRO`, `Ω` as
`OHM`, `/` as `_PER_` and `²` and `³` as their digits, drops `^`, turns every other character that
is no ASCII letter, digit or underscore into an underscore, makes one of a run of underscores,
drops those at either end and is in upper case: `m/s^2` is `M_PER_S2`, and a unit that leaves
nothing, the empty one among them, is `NONE`. A generated name is cut to 128 characters, the bound
of a name ([section 3.3](#33-data-object-definition)), and before a suffix to what leaves the
suffix room: `CM_` before an enum of 128 characters loses the enum's last three. The suffix is added
when the generated name collides - two linear conversions in one unit, or two conversion tables,
or one identity with a unit, or one linear conversion with whole `factor` and `offset`, used
by an integer and by a float object, or one enum met under two units - and the unsuffixed name goes
to the method of the object whose record the file writes first: the measurements, then the axes,
then the other calibration objects, curves and maps among them, the plain objects of each kind in
the dictionary's name order and the structure members after them. An axis a curve reaches is met
as an axis, not as the curve's, so a measurement that comes earlier in the file keeps the plain
name. An enum is a `TAB_VERB` referring to its `COMPU_VTAB`. A linear conversion is a
`RAT_FUNC` whose `COEFFS` state raw as a function of physical, `0 1 -offset 0 0 factor`, which
reads raw = (physical - `offset`) / `factor`, so the stated slope is the inverse of
`factor`. That is a choice: ASAP2 1.6.1 asks for `LINEAR` for a linear function, whose
`COEFFS_LINEAR a b` would state physical as `a` times raw plus `b`, and DDD writes `RAT_FUNC` all
the same: a file written by an earlier version keeps the type of its methods, and the choice is not
an option of the tool. A conversion table is a `TAB_INTP`, or a `TAB_NOINTP` where `interpolate` is
`false`,
referring to its `COMPU_TAB`, which states the same type and how many points it holds, then a point
to a line, the raw value first, and at the end a `DEFAULT_VALUE_NUMERIC` where the table states a
`default` (ASAM MCD-2 MC 1.7.1, 4.7.43; ASAP2 1.51 has no such keyword). An identity with a unit is
`IDENTICAL`, and one without a unit gets no method
at all: the record says `NO_COMPU_METHOD`. What the description files do not carry is emitted
neutrally: resolution and accuracy of a `MEASUREMENT` and the `MaxDiff` of a `CHARACTERISTIC` and of
an `AXIS_PTS` are 0. The display format defaults to `%8.0` for an integer or `boolean` datatype
under an identity or under a linear conversion whose `factor` and `offset` are whole numbers, and to
`%8.3` otherwise, but for an enum's method, which is always `%8.0`. A conversion table's is `%8.0`
where `interpolate` is `false` and every physical value the table states is whole, its `default`
among them, and `%8.3` otherwise, whatever the datatype. The default is stated on the
`COMPU_METHOD`, so an object with no method (`NO_COMPU_METHOD`: an identity without a unit, or a
string, which has neither ([section 3.4](#34-conversions))) carries no format unless its own
`format` states one ([section 3.3](#33-data-object-definition)), which is written on the record. An
object stating no `description` carries its name as the A2L long identifier. Quoted strings escape
backslash and quote and replace control characters by a space, and numbers are written in their
shortest round trip form, an integral value without a decimal point, but for the value of a
`SYSTEM_CONSTANT`, which holds the constant spelled as [section 3.9](#39-constant-vocabulary) writes
it, a fractional constant keeping its decimal point: a constant written `1e3` is `"1000.0"` there.

Export is closed over references: an exported curve or map pulls the axes it refers to into
the A2L, and an axis in the file, exported in its own right or pulled in, pulls the
measurement indexing it, whatever their own `export` says, because an `AXIS_PTS_REF` to an
absent axis would be an invalid file rather than a smaller one. An axis whose `input` names
an object the dictionary does not carry states `NO_INPUT_QUANTITY` instead of the name: the
checks leave no such reference in a project DDD resolves itself
([section 4](#4-consistency-checks)), and a dictionary read back from a dump or written by
another producer is not checked again, where a dangling name would make the module invalid.

A record whose object is declared under a preprocessor condition is preceded by a comment
naming that condition, because the format has no conditional construct of its own. When
the run has an address source that shows the build does not hold the object, an image that
defines no variable of its name and holds no symbol of it, or a map with entries that names
neither it nor a member of it ([section 6](#6-address-information)), the record is left out
of the file, which `condition-left-out` says at `info`. A curve or a map over an axis so left
out goes with it, and since the build holds the curve or the map, `reference-left-out` names
it at `warning` ([section 4](#4-consistency-checks)).

A structured object ([section 3.3.2](#332-naming-a-declared-type)) reaches the A2L as one object per
leaf, a `bits` member only in a run given `--image`, named by its C access
path: an `Inlet` of the `Inlet_t` of [section 3.7](#37-type-description) contributes `Inlet.latest`
and `Inlet.raw`, and `Inlet.ready` as well in a run given `--image`, and a member that is
itself a structure contributes its members beneath its own name. The path is at once the A2L name
and the key of the address map ([section 6](#6-address-information)). `SYMBOL_LINK` names the linker
symbol and the offset from it, as ASAP2 defines the record: with `--image`, `Inlet.latest`
carries the variable's own symbol, `Inlet`, and the member's offset from that symbol's address in
bytes, both taken from where the image placed the member. Before the link, and with an address map,
which gives a symbol's address and nothing of a member's offset, the record of a member names its
path at offset 0, and that is a path no linker map can answer. A tool that reads the debug
information of the linked image may resolve it; no such tool was tried. A member of a
measurement-kind object becomes a `MEASUREMENT`, and a member of a parameter-kind object becomes a
`CHARACTERISTIC`, as `VALUE` when scalar and as `VAL_BLK` with `MATRIX_DIM` when an array. A member
under a `string` conversion follows the string records of the first bullet of this section instead:
a parameter-kind member is the `ASCII` characteristic with its `NUMBER`, and a measurement-kind
member the byte array with its `ANNOTATION`. An array of structures is expanded element by element
instead, one set of members per `[index]`, `Inlet[2].raw` for the third element. Members use the
ordinary per-datatype `RECORD_LAYOUT`, the structure itself getting no record of its own, and the
component's `GROUP` references the member paths. A member of an external type
([section 3.7](#37-type-description)) reaches no A2L: the format cannot describe storage whose
layout DDD does not know.

A `bits` member is a record of its own in a run given `--image`, because only an image says where
its bits are, and no other run writes one. The record sits at the *word* that holds the field: as
many bytes as the member's `datatype`, the most aligned window of that size which starts at a byte
of the variable, ends inside it and holds the field's bits. The image's offsets and byte order give
the window and the bits, and a field no such window holds is not placed
([section 6](#6-address-information)). `ECU_ADDRESS` is the word's address, and `SYMBOL_LINK` names
the variable and the word's offset in it, in bytes. A `BIT_MASK` follows the `SYMBOL_LINK`: the
field's bits in the word, read as an integer of the record's datatype in the image's byte order, in
upper case hexadecimal with two digits for each byte of the word, `0x1E` for a `UBYTE` and
`0x000000FFFFFFFFFF` for an `A_UINT64`. A tool masks what it reads and shifts it right to the
mask's lowest set bit, so the field reads as its own number, whose limits are those of its width and
not of its datatype. A signed field of a measurement adds a `BIT_OPERATION` stating `RIGHT_SHIFT` by
that position, 0 included, and `SIGN_EXTEND`, which copies the field's top bit into every bit on its
left. Where a record states a `BIT_OPERATION`, DDD reads the format as having the operation's own
`RIGHT_SHIFT` replace the shift the mask implies and not add to it, which is why it states the shift
even where it is 0. A `CHARACTERISTIC` has no `BIT_OPERATION`, so a signed field of a
parameter cannot say that it is to be sign extended: it is left out of every run, and
`a2l-unrepresentable` says so at `ddd check` ([section 4](#4-consistency-checks)). The format
allows a `BIT_MASK` on a `MEASUREMENT` and on a `CHARACTERISTIC`, and a `BIT_OPERATION` on a
`MEASUREMENT` alone (ASAM MCD-2 MC 1.7.1, 4.7.29, 4.7.37 and 4.7.99 for the mask, 4.7.30 and 4.7.99
for the operation; ASAP2 1.51, 6.3.21 and 6.3.22). Everything else a bitfield's record holds is any
member's: the conversion and its method, the limits, `FORMAT`, `DISPLAY_IDENTIFIER`, the raster's
`IF_DATA XCP`, the condition comment and the component's `GROUP`. A run without `--image`, with an
address map or with no address source, leaves every bitfield out of the file and says so once, as
`bitfield-left-out` at `info`.

What the A2L cannot state itself - the `A2ML` that describes an `IF_DATA` (the format asks
for it), a module level `IF_DATA`, the `EPK` and its `ADDR_EPK`, a `MEMORY_SEGMENT` - is the
project's to state, in a text file `--a2l-module-fragment FILE` names (`A2L_MODULE_FRAGMENT` in
the cmake module). The A2L holds it **once**, as the first thing inside the `MODULE`, before
the `MOD_COMMON` and so before every `IF_DATA` of the file; it is the file's text, read as UTF-8
with or without a byte order mark, which the A2L does not repeat, and unchanged but for its line
ends, written as LF as every line of the file is ([section 5.1](#51-c-code)), and for a final
newline added where it has none. A fragment that cannot be read or is not UTF-8 text is a usage
error naming it. ASAP2 allows one `MOD_PAR` in a `MODULE` and `EPK`, `ADDR_EPK` and `MEMORY_SEGMENT`
live inside it, and DDD writes a `MOD_PAR` of its own wherever the project declares a named constant
([section 3.9](#39-constant-vocabulary)): a fragment holding a `/begin MOD_PAR` beside one **shall** be
refused, as a usage error naming the fragment, and where the project declares none the
fragment's `MOD_PAR` is the module's. DDD reads nothing else of the fragment; it is not checked
against the A2L's own text.

Selectable output versions (1.5.1, 1.6, 1.7), `FUNCTION` and nested groups, a model of
`MEMORY_SEGMENT`, `EPK` and the XCP block as DDD's own output, `IF_DATA` for CCP, and A2L
*import* for migration and merging are *planned*.

### 5.3 Data dictionary

`ddd dump` publishes the resolved project as one JSON document, the contract between the checking
front end and every backend, DDD's own and a project's, but for the sections a project declares:
it carries the name of the section an object is placed in, and neither the access nor the
alignment of that section (below). Its `format` is `11`: a whole number of at
least 1, written as a number and not as text, of which a reader **shall** refuse a higher one and
reads a lower one with the defaults of that format ([section 4.1](#41-comparing-two-deliveries)). A
dictionary is read under the JSON rules a description file is read under
([section 3](#3-file-formats)) - a key spelled twice in one object is refused rather than resolved
to its last spelling - because a document archived beside a delivery is as open to a hand edit as
the description it was dumped from. Its schema is published by `ddd schema dictionary`. A reader of
a delivery takes a file for a dictionary by its `format`, which every dump states: a file stating
neither it, nor `project`, nor `component` is no delivery
([section 4.1](#41-comparing-two-deliveries)). The top level carries `format`, `name`,
`description`, `source` (the file name of the root description), `components`, `objects`, `enums`,
`constants`, `rasters`, `types`, `instances`, `leaves`, `plugins` and `extensions`.

A component records `name`, `description`, `source` and its `declarations`, each a `name`, a `scope`
and a `condition`; only declarations whose object resolved are listed. An object records what its
producing declaration states, resolved: `name`, `id`, `extensions`, `kind`, `datatype`,
`description`, `unit`, `conversion` with its `kind` spelled out and each number of a conversion
table as the declaration wrote it, `limits` (`min`, `max`, the stated
ones or the ones the datatype and conversion imply), `shape` (the numbers) and `dimensions` (the
spelling, constant names kept), `init` as the declaration wrote it - a list nested one level per
dimension, a scalar left a scalar even on an array, which is the broadcast the declaration states
once and the reader repeats over `shape`, and the text of a string object where the declaration
wrote text ([section 3.4](#34-conversions)), which a consumer reads as the character codes it stands
for followed by the zeros that pad the array, exactly as a delivery comparison does
([section 4.1](#41-comparing-two-deliveries)) - `section`, `raster` (the declaration's own, else its
component's default), `volatile`, `condition` (the producer's), `references` (the objects this one
names, keyed by the role it names them in - `axis` for a curve, `x_axis` and `y_axis` for a map,
`input` for an axis - and `{}` on an object that names none), `owner` (the component producing it,
`null` only where no component does, which a consistent project has none of, and which a delivery
comparison says as `missing-producer` of a candidate whose object lost its producer
([section 4.1](#41-comparing-two-deliveries))), `consumers`, `local`, `point_counts` (`"none"` or
`"leading"`, resolved for a curve, a map or an axis, `"none"` for every other kind; a table resolved
to `"leading"` stores its counts ahead of its values ([section 3.3](#33-data-object-definition)),
its `shape` and `init` being those of the values alone) and `a2l` with `export` resolved to a
boolean. An instance records `name`, `id`, `extensions`, `type`, `kind`, `description`, `shape`,
`dimensions`, `volatile`, `section`, `raster`, `condition`, `owner`, `consumers`, `local` and `a2l`,
and is the only record of a variable of a structure holding members of external types alone, which
has no leaf: a delivery comparison reads the removal, the rename and the reuse of such a variable
from it ([section 4.1](#41-comparing-two-deliveries)); a leaf records `path`, `instance`,
`instance_id`, `kind`, `datatype`, `description`, `unit`, `conversion`, `limits`, `shape`,
`dimensions`, `bits`, `volatile`, `section`, `raster`, `condition`, `owner`, `consumers`, `local`
and `a2l`, whose `export` is the instance's and the members' folded into one - true only where all
are, so keeping a structure out of the A2L keeps every member of it out - while its `format` is the
innermost one a member states on the way down, none reaching a string, and its
`display_identifier` the member's own, or the path that the members above it compose
([section 3.7](#37-type-description)), as `V[1].J.b`: identifiers joined by dots, each with its
indices. It is the one display identifier of the document that may hold more than one identifier,
and it is held to no length. `types` lists the structures in dependency order with their members,
which a delivery comparison reads the layout of an instance from, a dimension spelled by a constant
being read at the value `constants` gives it ([section 4.1](#41-comparing-two-deliveries)), an
external member by its header as well; `enums` the enum conversions, one per name, each with the
one list an enum has ([section 3.4](#34-conversions)), which the `conversion` of every object and
leaf under it states too, whatever its own declaration says; `constants` and `rasters` the declared
entries, which a delivery comparison compares by name, a raster carrying its period in nanoseconds
as `cycle_ns` beside the `cycle` as written.
A structure of `types` records `name`, `description` and `members`, and a member `name`,
`description`, `dimensions` as spelled, `bits`, which is the width of a bitfield and `null` on any
other member, and one of three, the two others being `null`: `datatype`, the base datatype it holds,
its own or that of the scalar type it names, `type`, the structure it is, or `external`, the
external type it is, beside which `header` names the header that defines it. The sections a project
declares are not carried, so a change of a section's access or alignment is not compared; carrying
them is *planned*. Nothing in the document depends on the machine that wrote it.

## 6 Address information

The addresses of the generated objects are only known after linking. DDD takes them from
one of two sources, each an option of `ddd generate a2l` and `all`: the linked image itself
(`--image`), or a symbol to address map the build writes (`--address-map`). Both are a
usage error, as is either given to a run that does not write the A2L. A symbol is the C
identifier of an object or, for the member of a structured object, its access path, for
example `Inlet.latest` or `Inlet[2].raw`, exactly as the A2L names it
([section 5.2](#52-a2l)).

`--image FILE` reads a linked ELF image, `ET_EXEC` or `ET_DYN`, and its DWARF debug information,
versions 2 to 5: the images the reader of `ddd tool from-elf` reads ([section 7.3](#73-toolbox)),
any other being a usage error in that reader's words. One image that tool refuses is read here: a
debug-only companion (`objcopy --only-keep-debug`), which holds the debug information and none of
the program's contents, gives every address the A2L states, an address needing no contents; what
`from-elf` cannot read from it is an initial value. The addresses of an `ET_DYN` image, which a
position independent link writes, are offsets from where it loads: the A2L states them as they are,
and `image-load-relative` says so at `info`. Each symbol the A2L states an address for is placed on
its own. An object is the image's variable of that name with external linkage: the units describing
one variable at one address, as `-fcommon` makes them, describe one variable, which is read from the
first of them that leaves nothing of its type out, or, where each leaves something out, from the
first that gives it a type, and a `static` of the same name never stands for it, every object
a dictionary describes being a global. Which global of the name it is, the symbol table says.
A link has one, but a library may have had its symbols made local before that (`objcopy
--localize-symbol`), so that its names clash with nobody's, and its debug information calls
its variables globals all the same. So where the symbol table holds a symbol of the name that
is not local, the object is the global the units describe at its address, and where they
describe none there, or the symbol is a function's, a thread-local variable's or undefined,
the object is not placed, whatever units describe of the name elsewhere. A local symbol does
not say whose it is: a link can make the program's own local, as gold and lld do with a hidden
one and link-time optimisation or a version script with any. Where the table holds no other,
the object is therefore the one global of the name that the image shows, and is not placed
where it shows several. It shows each one the units describe, even without an address: a linker
that discards what nothing uses can leave its debug information, and the one it kept may be the
library's. And a hidden symbol at an address where they describe no global is one more, no
`static` being hidden. Where it shows nothing of the program's own, the library's is taken for
it: a variable built without `-g` leaves nothing where the linker discards it, and the symbol
of a `static` where link-time optimisation or a version script makes it local, and GNU ld drops
the debug information of a unit it discards. So it is where clang's link-time optimisation
removed the program's own, a description it leaves without an address being read as one of the
variable it kept. A member is found along its access path, typedefs and qualifiers, `_Atomic`
among them, seen through before each step: `.name` adds the member's offset within its
structure, and `[i]`, one per dimension, `i` times the size of what the index steps over, so
that an array of several dimensions is indexed row-major, as C lays it out. Where the units
describe the variable with two types, the path is followed in each: the member is
placed where every unit that has it puts it at one place, whichever is linked first, and is not
placed where two put it at two, nor where it reaches past the end of the variable, by the size the
variable's symbol states, in every unit that has it: what lies there is another variable. One whose
size this tool does not read, as a union's or a pointer's, only has to start before that end. A
`bits` member is placed in the same walk, at its word ([section 5.2](#52-a2l)): the bits the image
gives it, counted from the start of its variable, and the window of the member's datatype that holds
them, the most aligned one of those that end inside the variable. The mask is that of the image's
position and width, so where a build puts the field is the build's to say; the description's width
gives the limits, and where the two differ `elf-mismatch` says so. A path is placed only as the
description states it: a step that reaches a bitfield where the description states a value member,
or a member where it states a bitfield, is not placed. The type a path ends at is held to the
declaration afterwards, as `elf-mismatch`
([section 4](#4-consistency-checks)). An object is placed where the image's symbol table holds an
object symbol of its name - or one clang renamed, which `SYMBOL_LINK` then names as the table does
([section 7.3](#73-toolbox)) - at the address its debug information gives it, and where a section of
the image holds that address: a linker that discards a unit under `--gc-sections` leaves one of two
things: gold keeps the debug information of the unit and leaves each variable at its offset in the
section it dropped; GNU ld drops it, and the reader holds no variable of that name. Where the symbol
table holds no symbol of the name at that address and no section need lie there, the object is not
placed. A toolchain that prefixes the names of C symbols, with an underscore say, therefore has none
placed. The linkers this is tested with are GNU ld 2.44, gold 2.44 and lld 19, the ones the fixtures
of the suite are linked by, and none of the toolchains they are built with prefixes the names of C
symbols; an image another linker wrote is read as these are, and no further. The A2L takes the byte
order the image states: a `--byte-order` that agrees is accepted, and one that contradicts the image
is a usage error. A symbol the image does not place keeps address `0x00000000` and is reported by
`address-missing` ([section 4](#4-consistency-checks)); a `bits` member the image does not place is
left out of the A2L instead, since a record without its `BIT_MASK` would claim the whole word, and
`address-missing` names it in a finding of its own. Only where its object states a condition and
the image defines no variable of that name, and holds no symbol of it, is the object taken for one
the build left out of the A2L and reported by `condition-left-out` instead; every other reason below
is a defect in what the build holds. Why a symbol is not placed is a note of the finding: the image
holds no variable of that name, or only a `static` of it; the variable has no storage - only
declared, folded into a constant, removed by the compiler or by link-time optimisation, discarded by
the linker, thread-local, or at no fixed address; its symbol table holds no object of that name at
the address the debug information gives, as a linker leaves a variable of a unit it discarded and
clang one of two constants of one content, or no section of the image holds that address; a variable
of a C++ namespace or class, which DDD does not read; the image's debug information only declares
it, or describes only another variable of the name, while the symbol table holds it, the
unit defining it built without `-g`, or the debug information split into `.dwo` files
(`-gsplit-dwarf`), which the reader does not read; it describes only another variable of the name,
and the symbol table holds the name as a function's, a thread-local variable's or an undefined one;
more than one global of the name may be the program's, and the symbol table does not say which is;
the units describe the variable with two types and put the member at two places, or it reaches past
the end of the variable, by the size its symbol states; its type has no member of that name, the C
code and the declaration disagreeing; a step indexes what is not an array, or names
a member of what is not a structure; the variable has no type, which `-g1` leaves; an index is out
of range; where a step lies cannot be worked out from the image's debug information; a path reaches
a bitfield of the image where the description states a value member, or a value member of the image
where it states a bitfield; or no window of the bitfield's datatype inside the variable holds its
bits, as a packed structure can leave it. An address outside `0 .. 0xFFFFFFFF` for a symbol the A2L
states an address for, the word of a bitfield included, is a usage error naming the symbol and the
image, and nothing is written.

The image is also the place where the description is held to the C that was compiled, which the
generator cannot promise of what a project's own templates or a hand edit write. Each variable
placed is compared with its object on the size and the encoding of an element, its shape and
the qualifiers its kind carries, and each member placed on its size, its encoding and its shape,
and a bitfield on its width as well; a difference is `elf-mismatch`, a warning, naming the
variable, what the description states and what the image holds
([section 4](#4-consistency-checks)). What is placed is what the A2L states an address for, so an
object the A2L does not carry, one that states `export: false` and that no exported object brings
in, or a signed bitfield of a parameter, is not held to the image, whatever the build compiled it
as. A unit's declaration of a variable it does not define, a
consumer's `extern`, is held to the qualifiers of its kind the same way, and to the type the
variable is defined with, where the image's debug information records it, which gcc's does for a
variable a unit uses and clang's does not. The A2L is written from the description whatever the
image holds, but for where a bitfield's bits lie, which only the image says.

`--address-map FILE` names one flat JSON object mapping each symbol to its address, for an image the
build reads itself - one without debug information, say. A symbol **must** be stated once: a map
naming one twice is a usage error rather than the last of the two addresses silently winning. The
address is a JSON integer, or a string: one that begins with `0x` or `0X` is read as hexadecimal,
its digits in either case, and any other as decimal, of the ASCII digits `0` to `9` alone, whatever
whitespace surrounds the string. In a string, a sign, a digit separator and a digit of another
script are refused. A map that is not a JSON object is a usage error and nothing is written, and so
is a value that is none of those spellings, under any key, and an address outside
`0 .. 0xFFFFFFFF` for a symbol the A2L states an address for: the `ECU_ADDRESS` is an unsigned 32
bit field, and the address **must** fit it. So is a file that is not UTF-8 text, as one Windows
PowerShell's `>` writes is UTF-16, one nested deeper than the reader takes, and a number written in
decimal with more digits than the interpreter converts (4300 by default): each names the file. The
address of any other symbol is never formatted into anything and is therefore not held to that
range: extracting every defined symbol of an image - which is what
[section 7.1](#71-build-system-integration) describes - legitimately yields entries a 32 bit field
could not hold, and refusing them would make the two-run flow impossible to complete on a 64 bit
host. The file **may** begin with a byte order mark, as a description file may
([section 3](#3-file-formats)): it is written by a build step, and on Windows that is exactly where
one comes from. Beyond the spelling of its value, a key the project does not know is ignored, and an
object the map does not cover keeps address `0x00000000` rather than failing the run: a map
extracted from a linker output legitimately omits some objects, and `SYMBOL_LINK` names what a
downstream tool resolves those it cares about by. An object that states a condition, of which the
map names neither the object nor any member, is the exception: it is left out of the A2L, as it is
for an image, because a map extracted from a linker output omits the objects a condition compiled
away. A map that names the structure by its own name, as a symbol lister writes it, or some of its
members, holds the object, and the members it lacks are `address-missing`.

A map with entries, or an image, that leaves an object of the A2L uncovered is `address-missing`
([section 4](#4-consistency-checks)), an object that states a condition among them wherever the
build holds anything of it, one it holds nothing of being left out as above: a warning by default,
an error under `--strict`, and a run that reports it as an error writes nothing rather than a file
whose addresses it has just been told are incomplete, unless `--force` asks for the file anyway
([section 7](#7-tool-interface)). A run given neither, or given a map with no entry, has no address
source: every address of its A2L is `0x00000000`, and no `address-missing` reports it, an empty map
naming no object for the A2L to miss, and `--strict` does not fail it, so the file says so itself,
on the line under `ASAP2_VERSION`:
`/* written with no address source: every address below is 0x00000000 */`. `ddd generate a2l` writes
the A2L alone - no C is rendered and no template directory is accepted - so the post-link run
regenerates the A2L without touching the sources the image was built from. Reading IEEE-695 images
is *planned*.

## 7 Tool interface

DDD is a command line tool, so that it can be driven from make, batch and CI jobs. It offers at
least:

- `ddd check`: checking a project ([section 4](#4-consistency-checks)). With `--standalone` and
  `--baseline` together it compares two versions of a component without the rest of their project,
  or a project with the component it takes in, the component given as its file or as a project root
  listing it and the files it shares ([section 4.1](#41-comparing-two-deliveries)).
- `ddd compare`: comparing two deliveries ([section 4.1](#41-comparing-two-deliveries)), the
  baseline before the candidate, or `ddd check --baseline` for both questions in one exit code;
  `--plugin` loading the plugins of an archived candidate, `--renames` writing the old-to-new name
  pairs to a file.
- `ddd generate`: generating the artefacts ([section 5](#5-generated-artefacts)), the artefact named
  on the command line: `c`, `a2l`, `all` for the two built-in artefacts and the artefact of every
  plugin the project names that provides one, in one run, or the name of such a plugin for its
  artefact alone, each carrying only the options of what it produces - a plugin's artefact takes the
  output directory, `--dry-run`, `--force` and the severity and format options, and none of the
  built-in artefacts' own. `a2l` and `all` take `--byte-order`, one source of the addresses,
  `--image` or `--address-map` ([section 6](#6-address-information)), and `--a2l-module-fragment`
  ([section 5.2](#52-a2l)), each refused with `--without a2l`. `all` additionally takes a repeatable
  `--without c|a2l`, which leaves that built-in artefact out of the run while still producing the
  plugins'. What it subtracts it subtracts entirely: the options of an artefact left out are refused
  rather than accepted and ignored, the one it needs is asked for only if it stayed, and a run left
  with nothing to write is refused rather than reporting success. Every artefact also takes
  `--dictionary FILE`, a path relative to the working directory, which writes the resolved
  dictionary - the text `ddd dump` prints - in the same write as the artefacts, all of them or none;
  it counts as something to write, and a path an artefact of the run is written to is refused, as is
  a file the run read, a dry run refusing either as a run does.
  The path the run keeps its manifest under ([section 5](#5-generated-artefacts)) is refused as
  well, there being a manifest yet or not.
- `ddd list`: listing the resolved data objects, as a table whose rows, sorted by variable name, are
  the plain objects and the leaves of the instances, the instance itself being unlisted, stating the
  physical reading of a stated initial value beside the raw one - of a value its conversion table
  does not cover ([section 4](#4-consistency-checks)) the `default` that table states, and the raw
  value alone where it states none - or, in JSON, as an object carrying `project`, `components` and
  `variables` beside the findings. A `components` entry is the component record of the dictionary
  and a `variables` entry the record of one data object or of one leaf of a structured one
  ([section 5.3](#53-data-dictionary)), so a row carries `path`,
  `instance` and `instance_id` where a plain one carries `id`; both shapes **shall** carry `name`, a
  leaf's being its access path, so that one key says what a row is about.
- `ddd artefacts`: reporting what a project can be asked to generate: `c`, `a2l`, then the plugins
  with a backend in the order the project names them, a plugin without a backend being named in a
  note instead - in JSON the listing is `artefacts`, one `{name, kind}` per entry with `kind` either
  `built-in` or `plugin`, and the note is `plugins_without_artefact` - its block being part of what
  the `c` templates render. Given `--plugin` instead of a project it answers for those plugins
  beside the two built-in artefacts, and given neither it lists the built-in artefacts alone. It
  does not say which files an artefact is written to: a plugin's file names follow from the resolved
  dictionary, and a dry run of `ddd generate all` reports them.
- `ddd dump`: writing out the data dictionary itself, to stdout or, with `-o`, into a file written
  the way `generate` writes an artefact - the same bytes on every platform, left untouched when its
  content would not change - and left as it was where there is no dictionary to write:
  an error of the first stage ([section 4](#4-consistency-checks)) leaves none. Past that
  stage findings do not hold the dictionary back: `dump` prints one and `dump -o` writes one
  whatever the analysis reported, errors included, which is where it parts from `generate`
  ([section 5](#5-generated-artefacts)), and a build archiving a delivery therefore gates on the
  exit code rather than on the file appearing.
- `ddd id --assign FILE...`: writing an identity into every producing declaration that has none, so
  that a later `ddd compare` reports a rename as a rename rather than a removal and an unrelated
  addition. It edits the named description files textually - the new key goes right after
  the declaration's `name`, and is staged in a sibling file under a name of its own and
  renamed onto the description, which keeps its mode and, for a symbolic link, is the file
  the link names, so a run that dies leaves it as it was. A declaration already carrying an identity
  is left untouched, so running it again changes nothing, an explicit `"id": null` is filled in
  place, a file that is not a component description is left alone, and a file that is not json as
  `ddd check` reads it - one that spells a key twice in an object, or holds `NaN`, among them - that
  nests more deeply than a position in it can be located, or that cannot be written back, a
  read-only file among them, is reported while the others are stamped, the run exiting 1, each with
  the reason it was skipped: `does not exist` for a file that is missing, the loader's own for a
  file that is not read as json, `changed while it was being stamped` for one saved while the
  command was at it, and `cannot be written` for the others, so that a read-only file is reported
  where it has an id to write into it, and a read-only file with nothing to stamp is left alone, the
  run exiting 0. An argument naming no file but holding one of `*`, `?` and `[` is read as a
  pattern, against the directory the run started in, as `cmd` and PowerShell, which leave it
  unexpanded, need it to be: its matches are sorted, `**` is read as an `includes` entry reads it,
  and a pattern matching no file is reported as such, the run exiting 1.
- `ddd schema`: printing the JSON schema of the file formats and of the dictionary, one kind to
  stdout or, with `-o FILE`, into a file, or every kind written into a directory, there already
  or not, with `ddd schema all -o`, each file named `ddd_<kind>.schema.json`; `--plugin` closing the
  extension blocks over the named plugins' models.
- `ddd sources`: listing the description files a project is built out of, one absolute POSIX path
  per line, sorted by code point of that spelling as the matches of an `includes` entry are, which
  lets a build system re-run its configure step when one changes. In JSON the paths are a `sources`
  list beside the findings, and in text the findings follow the listing on stderr the same way. The
  plugin modules the project names ([section 3.11](#311-plugins)) are among them, each by the file
  it was imported from, and every `.py` file of one that is a package, so that an edited plugin
  re-runs the generation as an edited component does. A plugin named by a `.py` path is listed
  whether or not it imports, as a missing include is, and so is one named as a module, by the file
  the finder locates for it. Under `--no-plugins`, one named as a module is listed only where its
  name holds no dot, since the finder imports the packages above a dotted name to locate it. A
  plugin that does not import or whose model raises is a `plugin-invalid` finding beside the listing
  (a missing one, `plugin-not-found`), so that the edit repairing it is heard of. `-W` and
  `--strict` grade those findings as they grade `check`'s, so that a check a build relaxed is not
  reported by it, and change neither the listing nor the exit code.
- `ddd build-info`: recording how a build is configured to run DDD
  ([section 3.6](#36-build-record)), so that a tool outside the build can apply the same project and
  the same severities.
- `ddd lsp`: serving the checks to an editor over the Language Server Protocol
  ([section 7.2](#72-editor-integration)).
- `ddd gui`, a preview beyond what [section 7.4](#74-browser-interface) states: editing a project's
  description files in a browser on the developer's own computer, or, from a container, on its host
  once a fixed port is published there.
- `ddd checks`: listing the available checks, each with its default severity, the unrelaxable ones
  marked, the ones that need every component of a project marked `(project)` and the ones only a
  delivery comparison files marked `(comparison)`, which leaves out `missing-producer`, a check of
  the analysis that a comparison files too ([section 4.1](#41-comparing-two-deliveries)); in JSON
  a list rather than an object, one entry per check carrying `check`, `default_severity`,
  `description`, `overridable`, `needs_every_component` and `comparison`, the built-in ones in the
  order of the registry and then each `--plugin`'s checks in their declared order.
- `ddd cmake-dir`: reporting where its build system integration lives; a piece not installed is a
  usage error.
- `ddd templates-dir`: reporting where its example templates live; a piece not installed is a usage
  error.
- `ddd tool from-elf`, the first tool of a toolbox: describing the C variables of a linked ELF image
  as declarations ([section 7.3](#73-toolbox)).
- `ddd --version`: printing its own version.

Beside the command line, the package publishes a pre-commit hook, `ddd-id`, that runs
`ddd id --assign` on the staged description files. The root handed to a command is a project
or a single component file; a component alone is checked, listed and dumped with every check
unless `--standalone` is given to `ddd check`, `ddd list` or `ddd dump`, which holds back
the nine checks that need every component of a project, and every plugin check registered
as needing one ([section 4](#4-consistency-checks)), the same set the editor holds back
([section 7.2](#72-editor-integration)); an explicit `-W` on the same run still wins.
Given a project root, `--standalone` holds the same checks back project-wide, which, outside a
comparison ([section 4.1](#41-comparing-two-deliveries)), is rarely wanted, and a declaration one of
them drops is `incomplete-project` all the same, the run having been handed every file the project
lists ([section 4](#4-consistency-checks)).

`ddd check`, `ddd list`, `ddd dump`, `ddd sources`, `ddd compare` and `ddd lsp` take
`--no-plugins`, which imports none of the plugins a project names and reports each as
`plugin-skipped` ([section 3.11](#311-plugins)), on both sides of a comparison:
`ddd check --baseline` applies it to the baseline as to the project, a baseline's finding
prefixed as its carried errors are and graded as the run grades its own, and `ddd compare`
refuses `--plugin` beside it as a usage error, before anything is read; `ddd lsp` applies it
to every read it makes ([section 7.2](#72-editor-integration)). `ddd generate`,
`ddd artefacts` and `ddd gui` do not take it, each running what the project names as a build
does.

A relative path on the command line names a file in the directory the command was started in,
and is made absolute before any plugin is imported: a plugin that changes the working directory,
at its import or in a hook, moves no path the run reads or writes, a later `--plugin` included,
nor the directory the text report spells the findings' paths against. The lines DDD writes
itself about such a path keep it as it was typed: a file written, updated or removed, a path
refused, the deliveries a comparison weighed. A message that a file named on the command line
could not be read, or is not what it should be, may also name that file in full, by its absolute
path, beside the spelling typed or in place of it. `ddd lsp` takes a relative `-b` against each
workspace folder instead ([section 7.2](#72-editor-integration)).

A path option given the empty string, `-o ""` for one, names no path and is refused by the
parser, a usage error and exit 2, before anything runs: `Path("")` is the working directory, which
the empty spelling of an unset variable would otherwise have made the place the files are written.
An output path that names a directory that is there, `dump -o sub`, `-o ..` or `-o .`, is refused in
the tool's own words, `-o names a directory`, by `ddd dump`, `ddd build-info`, `ddd schema` of one
kind, `ddd compare --renames`, `ddd generate --dictionary` and `ddd tool from-elf -o`. `ddd gui`
refuses, before it binds anything, a `-b` naming no directory, a `-b` naming a file and a
project path naming no file, each with the path as it was typed, spelled with forward slashes,
as it refuses a `--host` it cannot serve; a build directory the first configure has not made
yet is left out of the command.

Every command that reports findings can produce machine readable JSON (`--format json`): a
`diagnostics` list, each finding carrying `check`, `severity`, `message`, a `location` and `notes`,
and a `summary` counting by severity. A `location` is `null` for a finding that has none, which the
text report places at `<project>`; otherwise it is `path`, `pointer`, `line` and `column`, the last
three `null` where they are not known. A note is a `message` and a `location` of that shape, `null`
for a note that has none, and carries no `check` and no `severity`.
In plain text, a finding is written `path:line:column#pointer: severity[check]: message`, the pieces
of the location present as far as they are known and its notes indented beneath it, each one line: a
control character in either, a line feed or the escape that opens a terminal sequence, is written
`\xNN`, where the JSON carries the text as it is; findings are ordered by severity, then path, then
location, numeric parts of a pointer compared as numbers; findings at one location keep the order
they were reported in; and a `ddd check` with no finding at all closes with an `ok:` line that
counts as variables the rows of `ddd list`, which hold plain objects and leaves and never an
instance, and counts the components it found consistent, and `compare` with a verdict line saying
whether the candidate file can replace the baseline file
([section 4.1](#41-comparing-two-deliveries)). `generate` adds the files it wrote under `generated`,
one `{path, status}` per file with `status` one of `created`, `updated`, `unchanged`, `removed` and
`kept` - the last two being files an earlier run wrote that this one no longer writes, `removed`
taken away and `kept` left in place because the run read it, or because it no longer holds the bytes
recorded for it or cannot be read, which the text report names in a note
([section 5](#5-generated-artefacts)) - and `path`
spelled as the run was asked for it, and `dump` and `tool from-elf` keep their stdout for their
payload, the dictionary and the declarations, reporting findings on stderr - with `--format json`
the findings document goes there too, so stdout carries the payload alone in both formats; given
`-o`, stdout stays empty and the report on stderr adds the file written under the same `generated`
key, as `generate`'s does. Where a run stops short - at a project it could not resolve, or, for
`generate`, at the errors that keep it from writing - `list` carries `project` null and `components`
and `variables` empty, and `generate` carries `generated` empty, so that a script finds those keys
on such a run too. One rule holds for the two streams. In text, stdout carries what a command
produces - the table of `list`, the dictionary, a schema, the source list, the artefacts a project
can be asked for, the checks `ddd checks` lists, the directory `ddd cmake-dir` or
`ddd templates-dir` names, the address `ddd gui` serves - and stderr everything the tool says
about a run: the findings and their summary, the `ok:` line, the verdict line, and the line a
command prints for what it wrote. With `--format json` the one document
of a run is on stdout, `dump` and `tool from-elf` excepted as said.
What a command prints to stdout is flushed before its findings reach stderr, so
that a run redirecting both into one file shows its listing, its dictionary or its source list ahead
of the findings about it rather than behind them.
Both streams carry UTF-8 on every system, and standard output ends each line with a line feed alone,
on Windows as well, so that a listing read line by line carries no carriage return and
`ddd dump > d.json` writes the bytes `ddd dump -o d.json` writes. Standard error writes a character
it cannot encode as its escape, `\ud800` for a lone surrogate, so that a finding or a refusal of the
command line quoting one is still said. The exit code distinguishes clean runs (0), findings (1),
usage errors (2) and a run stopped by the user (130, the code a shell reports for a command killed
by SIGINT: an interrupt ends the run with `ddd: interrupted` on stderr rather than with a traceback,
and is not a finding). The two commands that keep running end otherwise: `ddd gui` serves until it
is interrupted and ends at 0 there, without that line, though an interrupt while it opens its
project, before it serves, ends it at 130 with that line, as it ends every other command, and what
it refuses before it serves is a usage error, 2 ([section 7.4](#74-browser-interface)); `ddd lsp`
ends at 0 when `exit` follows `shutdown` or its input ends, and at 1 when `exit` comes without
`shutdown` or what it reads cannot be read as the protocol ([section 7.2](#72-editor-integration)),
and an interrupt that reaches it ends it at 130, as it ends every other command. An `Exception` that
no command reports in words ends the run at 2 with one line, `ddd: unexpected` and its type,
followed by its traceback under `DDD_TRACEBACK` alone
([section 3.11](#311-plugins)), rather than at 1, which means findings. A closed pipe is not this
run's error, and it changes no verdict either: a reader of the tool's standard output that stops
reading - `ddd schema component | head -1` - or is gone before the first line ends the run at the
code it would have ended at had the reader read on, so that a check of a project with errors still
fails under `set -o pipefail` however early its reader stopped, and a command with no verdict to
keep - `schema`, `checks`, `cmake-dir`, `--version` and `--help` among them - ends at 0. The run
says nothing of the pipe its reader left; the traceback of a plugin's failure that `DDD_TRACEBACK`
asks for still follows on standard error. A standard error whose reader has gone by the time the run
writes its report there is never 0, since that report was not made: the run ends at 1 where it would
have, and at 2 otherwise. The one line a usage error, an interrupt or an `Exception` no command
reports in words ends a run with is given up where that reader has gone, and the run ends at the
code it would have ended at: 130 for the interrupt, and 2 for the other two. That line is one line
whatever its message holds, a control character in it written `\xNN` as in a finding; a command line
the parser itself refuses is answered in the parser's own words instead, its usage and then its
error, printed as it writes them. Every long option **must** be spelled in full; no abbreviation of
one is accepted, so that adding an option cannot change what an existing command line means. A usage
error raised by a step that follows the analysis - a plugin hook that raises, an override naming a
plugin check that no loaded plugin registers, or one its plugin registers as fixed, which is held
until the project is read ([section 3.11](#311-plugins)) and not held at all by a
`ddd check --baseline` run whose project could not be opened, which has no plugin to hold it to, an
address map or an image that cannot be read, a `--renames` file, a dumped dictionary or an artefact
that cannot be written, an output path naming a file the run itself read, by the rule stated below -
`ddd dump -o`, `ddd compare --renames`, `ddd generate --dictionary`, an artefact of `ddd generate`,
`ddd schema -o`, `ddd build-info -o` and `ddd tool from-elf -o` each refuse one, naming it, and
`ddd schema -o` and `ddd build-info -o`, neither of which writes a description, refuse any path
named `*.ddd.json` besides - a `ddd compare --plugin` refused beside a *candidate* given as a
project description, which names its own plugins ([section 3.11](#311-plugins)), or a run that would
write nothing - is printed after the findings gathered so far - a comparison's own findings and a
baseline's carried errors included - are reported in the requested format first, because a failed
run is exactly the run whose findings its reader needs; the exit code is still 2. `dump` reports
them on stderr, as it reports everything. A findings exit is reserved for findings reported *as
errors*: a run whose findings are all warnings is a clean run unless `--strict` says otherwise.
`ddd sources` and `ddd artefacts` exit 0 whatever the findings, a plugin whose model raises among
them, because what a project is built out of does not depend on whether it is consistent; they exit
1 only when the root cannot be read. A plugin's model that raises ends the other commands with exit
2 as a hook that raises does, the findings gathered first reported first, in json as the document.

`ddd generate` with error findings writes nothing, because a stale artefact is
preferable to a wrong one written halfway into a build, unless `--force` asks for the
outputs anyway, which it can only where the analysis ran: an error of the first stage
([section 4](#4-consistency-checks)) leaves no dictionary and nothing to write; the exit
stays a findings exit in either case. `ddd generate --dry-run`
reports what it would write and writes nothing. A run that does write writes every artefact
or none: each is staged beside its target and renamed into place only once all of them are
staged, so a failure to write one leaves the others as they were - except one this run had
already renamed over a file that existed before it, which keeps its new content, and a fifo or
a device it had already written through, which keeps what reached it. The failure names the
artefact and is a usage error. A stage is named after its target and `.ddd-staging`, a name
only DDD gives a file, and made afresh: a regular file there - the stage of a run killed before
it was done - or a symbolic link is taken away first, the link never followed, and whatever else
stands at that name fails the run at once, naming the artefact. A target that is a symbolic
link is followed: the file it names is the one written, staged beside it and renamed onto it,
and the link stays a link. A
file that is there keeps its mode, and its owner and group where the run may give them; on
Windows a read-only one refuses the rename onto it, and the run fails naming it. A target that
is no regular file - a fifo, or a device such as `/dev/null` or `NUL` - is written through, with
no stage and no rename, and reported `updated`. A directory where a file is to go is no file to
write through: the write is refused at once, and the run stops there with an error naming it.
These rules hold of every file written the way `generate` writes an artefact: its
`--dictionary`, and `ddd dump -o`, `ddd build-info -o` and `ddd tool from-elf -o`.

A run **shall** write no output over a file it read. It reads the files its command line names - a
description, a dictionary, an image, an address map, an A2L module fragment, a plugin - and those
they lead to: the descriptions a project includes and the plugins it names; the file of every module
that Python holds as imported when the run writes, one that a plugin imports among them, or the
archive it came out of; and, where the run renders C, every template under the template directory,
at any depth though not through a symbolic link to a directory, and every file a template imports,
includes or extends, whatever it is called and wherever a link in the directory leads. A file is
told by what it is on the disk, not by its spelling alone: a hard link to it is that file, and so is
another spelling of its name on a disk that does not tell case apart. An output path that leads to
one is refused before anything is written, a usage error naming the path and, where the file goes by
another name, that one as well. DDD does not see what a plugin opens by itself, nor code whose file
`sys.modules` does not name: what a plugin runs without entering it there, a module whose import
failed, one that put something else in its place. Such a file is written over where an output path
names it, and taken back as any other where an earlier run wrote it and this one no longer does
([section 5](#5-generated-artefacts)). A stage, named as stated above, and the manifest
([section 5](#5-generated-artefacts)) have names only DDD gives a file, and a project keeps no file
of its own under one: what stands there is taken away or written over, read or not.

The data dictionary **shall** be writable and readable as JSON, so that a generator DDD
does not ship can consume it without depending on the implementation. The dictionary names
its own format (`format`, today `11`), raised only when the document's shape changes, so
that an archived delivery says which shape it carries, which is what the build record's
`format` does for it ([section 3.6](#36-build-record)). A reader handed a dictionary whose
`format` is newer than the one it implements refuses it (`schema`), located at the file;
formats up to its own it validates strictly.

### 7.1 Build system integration

DDD ships a CMake module with two calls: `ddd_add_component(<target> JSON <file>...)`
registers descriptions on their target, components and *vocabulary files* alike - a
vocabulary file being one of the five kinds that declare no interface of their own but are
named by the ones that do: `types`, `units`, `sections`, `constants` and `rasters`
([section 3](#3-file-formats)) - and
`ddd_generate(<image> ...)` generates every artefact of an image - the built-in ones and
those of the plugins the call names with `PLUGINS` ([section 3.11](#311-plugins)), which it
writes into the collected project description; a plugin's files are produced beside the
built-in ones without being declared as outputs, their names being the plugin's own, which
the module cannot know before it runs (below). `ddd_add_component` needs CMake 3.30. A
registered file not named `*.ddd.json`, compared without regard to case as everywhere
([section 3](#3-file-formats)), is a configure error, and so is one whose top level key
is `project`, where the file exists when the build is configured - one the build writes later
passes, saying nothing of its kind. A project file is named with `PROJECT` of `ddd_generate`,
which follows what it includes, where nothing follows the includes of a registered file. So,
in both calls, is a keyword given no value, which the error names: a variable that expanded to
nothing reads exactly like a keyword nobody gave, and each one silently changes what the call
does - the quoted form `ADDRESS_MAP "${DDD_MAP}"`, a keyword followed by an empty argument,
included, and so is an empty argument among the values of a keyword taking several, which
would otherwise drop out of the list without a word. `ddd_add_component` defines an on-demand
target `<target>.ddd` that runs `ddd check <file> --standalone` on each registered
component file under the default severity policy, a vocabulary file getting none because it
declares no interface of its own; a registered file whose JSON does not parse at all is
checked like a component, what is wrong with it being exactly what that check reports.
`ddd_generate` generates into the build tree and defines
two libraries, named after the image without its extension: an interface library
`<stem>_ddd_headers`, carrying the output directory as an include directory and, in the
collected mode, the compile usage described at the end of this section; and an object
library `<stem>_ddd_globals` compiling the definition files, which links the first and is
linked into the image, so that an object no compiled code references is not dropped
([section 5.1](#51-c-code)). Where a target that compiles sources is registered after the call, and
`NO_PROPAGATE_HEADERS` is not given, a third, the interface library `<stem>_ddd_late_headers`, hands
it what the first gives, as described there too.

`ddd_generate` knows two modes. In the collected mode, which is the default, the registered
descriptions travel the link graph as a transitive target property, and the project
description is assembled in the build directory from the closure the image actually links
([section 3.6](#36-build-record)); it needs a CMake new enough to carry properties across
links - CMake 3.30, the floor the module refuses a configure below with a message naming it;
the module as a whole needs 3.20, which is what the hand written `PROJECT` mode asks for.
The assembled project is named by `NAME`, defaulting to the image's name without its extension,
`firmware` for `firmware.elf`, sanitised
into an identifier - every character outside `[A-Za-z0-9_]` replaced by `_`, a leading digit
prefixed with `N` - and that name becomes the A2L project, module and file name
([section 5.2](#52-a2l)) and names the dictionary written beside it; its includes keep the link graph's traversal order - the order
CMake evaluates the transitive `DDD_JSON` property in, a depth-first walk of
`target_link_libraries` in declaration order - first occurrence kept, which orders the
components and with them the `GROUP`s, while the objects themselves sort by name regardless
([section 5.1](#51-c-code)). With `PROJECT <file>` a
hand written project description is used instead, which is the mode for an older CMake, or
for a project layout the link graph does not mirror; `NAME` is then ignored in favour of
the name written inside the file. That file is read when the build is configured - the files
it is made of, its plugins and its name - so it has to exist, parse and name its project by
then, and one that does not, a file the build has yet to write among them, is a configure
error naming it; one that does all three and that the tool cannot resolve all the same, a
root failing its schema otherwise, is warned of, and the generation then depends on that
file alone, as does the configure step.
The output directory holds what the configure step writes there - the build record and, in
the collected mode, the project description - which no step of the build writes again, so
the configure step watches the record: a build that finds it gone configures again first, and writes
both back. Each configure writes that description, as `<NAME>.ddd.json`, over the one an earlier
configure collected there or an empty file, and over nothing else: anything else at that path is a
configure error, which names it and leaves it as it is. A collected description is told by what it
holds, the `description` the module gives it and no key that the module does not write, unless the
record beside it says that a build was given this very file. An `ADDRESS_MAP <file>` names the
address map of [section 6](#6-address-information), which a step of the project's extracts from the
image after the link: the A2L is written after the link out of the map, as `ADDRESSES_FROM_IMAGE`
below writes it out of the image, so that the A2L of a build holds the addresses of the
image that build linked ([section 1.6](#16-position-in-the-build-process)). A map named
inside the build tree that does not exist yet is seeded empty at configure time, a build
refusing to start for want of an input nothing produces, and the step after the link reads
it once the project's step has written it; an empty map raises no `address-missing`
([section 4](#4-consistency-checks)), and the A2L written with it says so
([section 6](#6-address-information)). With `NO_A2L` the map is neither seeded nor read, the
A2L being the only artefact that reads it.

The generation declares as its outputs the files the template names give away, the A2L
(unless `ADDRESSES_FROM_IMAGE` or `ADDRESS_MAP` has the step after the link write it) and
the dictionary, and as its byproducts the files of each `{component}` template, one for every
component of the image - in the collected mode every component it links, with `PROJECT` every
component the project names, whatever the image links - named when the build is configured:
`ddd_add_component` reads the component name of each file it registers, and `ddd_generate`
follows the image's link graph to the components it links once the directory calling it is done, its
deferred calls included, so that an image may be linked after the call, in that directory or one it
adds; with `PROJECT` the names are read off the files `ddd sources` lists. A link behind
`$<CONFIG:...>` alone is read for the `CMAKE_BUILD_TYPE` configured, as CMake reads it for the
one configuration of a single-config generator; a link behind any other generator expression,
one nested in that `$<CONFIG:...>` among them, cannot be evaluated when the names are read,
so every component it names is declared
whatever the expression comes to, and one whose header is then never written makes the
generation run at every build under Ninja. A component the image reaches only through a link
made, or a library defined, after that directory is done is a configure error naming the
component, raised once the top directory is done, and so is one registered on a target the
image reached in time only once that directory was done, the error naming it as registered
late: the generation was added without its header, which a command cannot be given
afterwards. A declared header is one the build looks at again after
the generation ran, so the build after a description change compiles the components whose
header changed, and only those, rather than linking the new definitions with readers compiled
against the old header. A component renamed in its description therefore needs the build
configured again, until which, under Ninja, the generation runs at every build and a change of
that component's header reaches its readers a build late; with `PROJECT` that happens by
itself, the files of the project being dependencies of the configure step. A plugin's files are
declared by nothing, so under Ninja a change of one reaches a component compiling it a build
late, however that component is ordered after the generation; a description change reaching
one reaches the dictionary too, which the generation declares, so a component whose object
depends on the dictionary - `OBJECT_DEPENDS` on the path of `DDD_DICTIONARY` - is compiled
again in that build, while an edit of the plugin's own code that changes only what it writes,
and not its model, leaves the dictionary as it was and still reaches it a build late. Under a
Makefile generator the build after either is right, and a clean leaves a plugin's files under
either generator. With `PROJECT` each `includes` entry is also globbed with `CONFIGURE_DEPENDS`,
those of the projects it includes among them, so that a file a wildcard starts or stops matching
runs the configure step, unless it is found through a link below a `**`, or by a `.` or a `..`
behind a wildcard; and the list of the files the project is made of, which the configure step
keeps in the build tree, as `<stem>_ddd_sources.txt` and rewrites only when it differs, is an input
of the generation: the build after a file left a wildcard regenerates, and the one after has nothing
to do. A relative entry is read from the directory of the file naming it whatever characters that
directory has. A registered file that does not parse when the build is configured names no
component and is a dependency of the configure step until it does. One that does not exist
yet, being generated into the build tree later, names no component either and says nothing of its
kind, and no file the build writes is a dependency of the configure step; it is watched instead,
as a glob of its own path with `CONFIGURE_DEPENDS`, so that the first build to find it there
configures again before anything else and reads both, and the configure step says so, naming the
file. Until then its `<target>.ddd` checks it as a component. The generation depends on every
`*.jinja2` below the template directory, which it reads as a directory whatever characters it has -
a template in a subdirectory is never rendered and may be imported or included - and on the
list of them, which the configure step keeps in the build tree as `<stem>_ddd_templates.txt` and
rewrites only when it differs, so that a template removed runs the generation, which takes back
the file it rendered. Under a Makefile generator, which decides what to run by the files' times
alone, each of the two steps - the generation and the A2L's after the link - has a stamp in the
output directory for its one output, touched by every run that succeeds: a run that changed
nothing leaves the build after it nothing to do, and a file it left as it was compiles nothing
again. Each file a step of the project may read by its path - the A2L, the dictionary and the
files the template names give away - is the output of a rule of its own there, which does nothing
and depends on the step's target, so that a step depending on the file, in the directory calling
`ddd_generate`, runs once the step writing it has, the generation or, for the A2L written after
the link, `<stem>_ddd_a2l`; a `{component}` file, and any file read from another directory, is
known to make by no rule, and a step reading one depends on `<stem>_ddd_generation`, or on
`<stem>_ddd_a2l` for that A2L, instead. A file of the step deleted by hand under make is not
written again until the step runs for another reason - every build reading it stops on it until
then - and deleting the stamp, or a clean, runs it.

`ADDRESSES_FROM_IMAGE` takes the addresses out of the linked image instead
([section 6](#6-address-information)). With either keyword one build gives the complete A2L:
the generation before the link leaves the A2L out, as `NO_A2L` does, and a second step after
the link runs `ddd generate a2l` over the image with `--image`, or over the map with
`--address-map`, the A2L its output. The step depends on the image, on the map with
`ADDRESS_MAP`, on the `A2L_MODULE_FRAGMENT` file, and on what the project is read from - its description, the files it is
collected or included from, the `.py` plugins, the list of those files that `PROJECT` keeps in
the build tree, and the tool - so it runs again when the image relinks, the map changes or a
description does, and never otherwise. A target `<stem>_ddd_a2l`, built by default,
drives it; a build that names its targets, `cmake --build --target <image>` or
`<stem>_ddd_generation` say, does not build it and leaves the A2L of the last build that did,
or none on a first build. The A2L keeps its path and its `DDD_A2L` property, and the step
writes it into the directory the generation before the link writes into, whose manifest keeps
either run from taking back the other's files ([section 5](#5-generated-artefacts)). `STRICT`,
`SEVERITY` and `BYTE_ORDER` apply to the step, so that under `STRICT` a symbol the image cannot
place, or a map with entries leaves out, stops the build; a map with none, read after the link,
does not. `ADDRESSES_FROM_IMAGE` beside `ADDRESS_MAP` or beside `NO_A2L` is a configure error
naming both.

The remaining keywords mirror the command line: `TEMPLATE_DIRECTORY` (required,
`--template-dir`), `OUTPUT_DIRECTORY` (`-o`, defaulting into the build tree), `BYTE_ORDER`
(`--byte-order`, accepted beside `NO_A2L` and then passed to no run, where the command line refuses
the option beside `--without a2l`), `A2L_MODULE_FRAGMENT` (`--a2l-module-fragment`, refused beside
`NO_A2L`), `NO_A2L` - which subtracts the A2L from the run rather than narrowing it to
the c artefact, so the plugins' artefacts are produced either way - `STRICT` and repeatable
`SEVERITY` entries written
`check=severity` ([section 4](#4-consistency-checks)), the latter two also recorded in the
build record, plus `LINK_LIBRARIES` for compiling the generated definitions, `DEPENDS` for
extra generation dependencies, `PLUGINS <spec>...` for the plugins of a collected project -
a `.py` spec resolved against the calling directory and depended on, any other passed
through as a module name; refused beside `PROJECT`, whose file names its own - and
`NO_PROPAGATE_HEADERS` to stop that interface library being linked into the registered targets.
`SCHEMA_DIRECTORY <dir>` writes the JSON schemas of
[section 3](#3-file-formats) into that directory at configure time, so that they describe
the installed DDD rather than a version that is no longer there, closed over the project's
plugins - from `PLUGINS`, or, beside `PROJECT`, from the plugins that one file names and
not a sub-project's - so that an editor validates a plugin's block as it is typed
([section 3.11](#311-plugins)). A plugin only a sub-project names is therefore not closed
over; a project that wants it in the editor's schema names it in the root file as well.
Beside the generation step, the call defines a
`<stem>_ddd_check` target that runs `ddd check` under the same severity policy, so that a
CI job can check without generating, and a `<stem>_ddd_list` target that runs `ddd list`
on the same project under the same policy, printing the listing on the console. The path of
the A2L, where the run writes one, is
published as the image's `DDD_A2L` property. The generation also writes the resolved
dictionary beside the artefacts as `<project name>.dictionary.json` - the name the A2L takes,
which beside `PROJECT` is the one written inside that file rather than `NAME` - by passing
`--dictionary` to
its one `ddd generate`, so that the dictionary is part of the same write as the artefacts and
a run failing its checks writes none of them; its path is published as the image's
`DDD_DICTIONARY` property, and `NO_DICTIONARY` leaves the file and the property out, a dictionary
an earlier generation wrote into the same build tree staying where it is, since a run that names
no `--dictionary` leaves one ([section 5](#5-generated-artefacts)). The tool
itself is found by `find_program`
into the cache variable `DDD_EXECUTABLE` and that file is a dependency of the generation, so
an executable replaced by an upgraded DDD regenerates, and a wrapper script running
`python -m ddd` is the file depended on, so an upgrade behind it does not; multi-config
generators are refused at configure time, because
the generated files have one path that every configuration would write to, and so is a
directory calling `ddd_generate` in which C is not enabled by the time it is done, the
definitions the templates render being C and compiled there. The module and
the tool **shall** be one release: including the module runs `ddd --version` and refuses,
naming both, a tool spelling another version than the module does, because every option the
module passes is checked when the build runs it and a mismatch is otherwise an unrecognised
argument at build time, or a silent build under the option set of a release nobody is
running. The answer is kept for one configure run alone, however many directories include the
module: the next configure asks again, so that a tool upgraded where it stands - another
release installed at the same path - is refused too.

In the collected mode the interface library carries the compile usage of the registered targets -
include directories, compile definitions and compile options, never link edges - so
that a header an external type names ([section 3.7](#37-type-description)) is found *and read
the way the target declaring it reads it* without further wiring. The generated definition
sources receive that usage by linking the library, and so does every component the library is
propagated to: `ddd_types.h` names the external includes of the whole project and every
component header includes it, so a component parses those headers whether it declares an
external type or not, and all of them have to read them alike. The price is that a component
also compiles under compile definitions and compile options of components it does not link.
`LINK_LIBRARIES` remains for the hand written project mode and for headers the link graph
does not carry.

CMake has *system* directories searched after all others: those of an imported target, those of a
target whose `SYSTEM` property is set, and those stated with `SYSTEM`. So a component that links a
vendor's package reads the project's own header where the package brings a default of that name. The
library lists the system directories that the components bring after all others that they bring, so
that what is generated reads the project's header too, as does a component that links no package,
whichever of them is registered first. It lists them as plain directories all the same, and tells no
target that one is a system directory: a component told so would search the packages that it links
itself behind those of the others, and two packages may have a header of one name as well. The order
among the system directories, and that among the others, stays the order of the registrations. What
the project itself has the library list stays before the generated headers if it stands there.
Behind them it is one of the others, or one of the system directories where the project has the
library make it one.

Either all of them are listed last or none is, since one that was left where it was would change
places with another of its package. The module reads, once the top directory is done, what each
component, each image, each target that links the definitions generated for one, by way of others
too, and each target that these reach by their links or whose objects their sources name says of its
include directories: of those that it publishes, and of those that its own sources are compiled
with. In a library that is no component, a directory that it publishes as a system one does not
count for its sources, and none does where its `SYSTEM` property is set, as that of a vendor's
library built here is. A program that comes to the definitions by way of an imported target is not
seen where neither the top directory nor one that calls the module knows that target. A directory
is told by where it is, whatever link is on the path that a target names. On Windows CMake follows a
link only from its release 4.0 on, and never a drive that stands for a directory: a directory named
by a path that it does not follow, and by its own, counts as two, and nothing says so. Every
directory stays where the registrations put it where

- a directory that the components bring is a system one by one of these targets, and another has it
  among its own, no property telling whether it states that with `SYSTEM`;
- the project itself has the library of an image list, as a plain one, a directory that is a system
  one by one of these targets, or one that CMake has to evaluate first;
- a component is compiled with a directory that it publishes as a system one, no property telling
  which of the two its own sources take it for;
- the sources of one are compiled with `NO_SYSTEM_FROM_IMPORTED`;
- one states its directories or its links in a way that CMake has to evaluate first, by a property
  of a target say; conditions are read, and each directory and each target under one counts, but
  where it is known while CMake configures that the condition is not met, for an option of the
  project, the system or the compiler; the build type is not, since each directory may set its own
  and an imported target may be used with another;
- a link that another directory than the top one states names a target that the top one does not
  know, unless the directory that imports it, or one below that, calls the module; or a source
  directory below the top one imports one and is added again without calling it;
- a directory that the components bring does not exist, and an imported target that something links
  hands the library on, by its links or as a component that compiles nothing: CMake stops where such
  a target brings a directory that is missing;
- the `SYSTEM` property of the library of an image is set, as it is where the directory of the image
  is added with `SYSTEM`: all that it carries are system directories then, and a component finds the
  package that it links before them;
- an image links components that are compiled against the library of another image, except as said
  below.

The configure says so then, with five of the reasons at most, each naming the directory or the
targets that it is about. Where the components bring no system directory, each stays as well, one
that the project has the library make such a one among them, and nothing is said.

Where an image links components that are compiled against the library of another, those of the
product under a unit test say, what is generated for it has to find what these found. So its library
lists first what was registered before the call of the other, and then what was registered after it,
the fakes of the test among it, each with the system directories last. That takes the call of the
other to come first, and after the registration of each component that the other links; neither
image to link a component that is compiled against the library of a third; the library of the other
neither to be handed that of a third nor to list, behind the generated headers, a directory that no
component brings; and both libraries to list first, behind the generated headers, what was
registered before that call, as they do unless the project makes another list of either. An image
that links compiled components, none of them against generated headers, keeps the order of the
registrations. A target that is compiled without any of these libraries, a library that is no
component say, finds what its own links bring, and the package's header where it links the package
alone.

What is registered when `ddd_generate` is called counts whether or not the image links it: its usage
is carried, and the library is linked into it. A target registered later counts where the image
links it, as CMake evaluates the links, so that the double of a unit test written below the product
gives the product no flag and is handed none of its headers. Its usage is carried whenever it was
registered, a target that registers vocabulary files alone being free to come once the directory of
the call is done; and it is handed what the library gives where it compiles sources of its own and
links the headers of no image itself, and so not where it is an interface library, which would pass
the headers on to whatever links it. The module finds whom to hand them by the names in the link
lists, as it finds the headers to declare: a registered target named there that the image does not
link, behind an expression that comes to nothing say, is given nothing and waits for the generation,
and another image takes it for one compiled against the library, be it one that links the target or
the target itself (below); one that the image links and that the module does not find there in time,
the link coming from a property of a target or from a call that a deferred call defers, is handed
nothing, so that its build stops at its own header, until a link made in time names it. With
`PROJECT` the library carries the usage of none of them, and is handed to the same targets.

Two images may link one target, which is compiled once, against the library of one of them. The
compile definitions and compile options that came to that library after its call, be they those of a
target registered later or what this rule brought it, come to the library of the other image as
well, with `PROJECT` too, options behind those which that image has of its own: what is generated
for either lays out a type that such a flag changes as the target does, unless that image gives the
same macro another value. An image that is such a target itself, being a component of another, has
them likewise. The include directories stay with their image: a unit test would find a header of the
product in place of its own fake of it, with nothing to show for it. A static or object library
passes the flags on, and so does a shared one that the module handed the library after the call; any
other does not say what it was compiled against. What the library carried from its call on stays
with its image, so that a unit test whose call comes before the rest of the product is registered,
the product's coming after, is compiled under none of the flags of that rest for the component that
it links; and a flag that the other image alone carries does not reach the target. Where such a
flag, or a header in a directory that stayed, changes a type that the target reads, the project
registers its owner before the first of the calls. An image given a `PROJECT` links the owner and
names it in `LINK_LIBRARIES` besides, and a target compiled against the library of such an image
links the owner too.

### 7.2 Editor integration

The checks **shall** also be served over the Language Server Protocol (`ddd lsp`), so that
a project is checked as its files are saved rather than when it is built. The same loader,
the same analysis and the same severity policy answer both, because an editor that
disagrees with the build about what is wrong is worse than an editor that says nothing.

The server offers, from a description file: the findings of
[section 4](#4-consistency-checks), drawn over the key they are about rather than over the
file; go to definition and find references across files, which is the question a schema
cannot answer at all, because the producer of an `input` is in a file the author might not
know the name of; a summary of a data object on hover, the physical reading of its
initial value included, as the listing of `ddd list` states it
([section 7](#7-tool-interface)); renaming an object, a declared type or a declared constant
everywhere the projects it reaches write it - the declaration and every reference,
`typename`, dimension or axis `size` spelling it, and a constant's name wherever a `condition`
reads it, not the same letters in a character constant, a string literal or a header's name -
refused up front for a name the C language
does not allow, a type name spelling a base datatype, or one a project it reaches already
uses, whether for another object, an enum, an enumerator, a type or a constant, because a
rename that silently merges two objects compiles, links, and shares storage nobody intended
to share, and refused for an external type that a project it reaches declares, since its name is
the one the header defining it spells and a rename of the descriptions would leave that header
defining the old one; renaming a memory section ([section 3.5](#35-memory-placement)) or a
measurement raster ([section 3.10](#310-measurement-rasters)) from its entry, from any definition
that names it or, for a raster, from a component's own default naming it, which rewrites the entry
and every one of those together, since a rename that reached the entry alone would leave definitions
naming a section or a raster nothing declares; renaming a unit from any place it is stated or from
its entry in a units file, which, onto a unit that already exists, merges the two rather than
refusing the collision; and quick fixes that reconcile one key across the declarations of one
object, in either direction, including removing a key the others do not have - a declaration
naming a declared type having every key the type fixes, as the checks read it - which change
descriptions and never the code of the components that read the variable, and none of which is
offered where writing it would leave a file the loader refuses, or where the declaration that the
others are held to, the producer's or the first one read where nothing produces the object, and for
the limits the one that the object has them from, could not take it, so that the finding would stay;
on a `missing-id`, a fix that gives the declaration an identity, writing what `ddd id --assign`
would write and offered only where that finding is reported; and, on an `unknown-unit`, a fix that
adds the spelling to the vocabulary, and one for each close spelling that renames the unit to it,
which is the rename `F2` makes from the unit.

A rename is also refused, naming the file, and a quick fix is not offered, in two states where
the project the edit would be computed from is not the project on disk: while an open document
has unsaved changes that moved a declaration the edit would touch, or a closed file changed on
disk since the project was read has moved one, and while a file of the project did not load, or
loaded with an error that stops the project being analysed. Neither is performed in part. In the
first state a quick fix is not offered rather than offered for the declarations a buffer, or a
closed file changed on disk, left in place, and nothing is said: a buffer is the reader's own, and
saving it brings the fix back, as the server's reading the file again does for the other. A rename
refused for a closed file changed on disk says so, and goes through once the server has read the
project again: at the next open or save of a document, or when the editor reports the change. In the
second state a request for the quick fixes, which a client makes at every move of the caret, is
answered with none rather than with an error: the reason is in the finding of the file that did
not load, or loaded with an error, and the server's log says it once, and again only once the
project has been read whole and is found broken anew. A project is indexed from what loaded, so
a file a `schema` error dropped mid edit declares nothing as far as the index knows: the rename
would rewrite every other file and leave that one holding the old name, and a fix would offer
to remove a key "no other declaration has" while the unloaded producer states exactly that key.
A unit's rename is refused in this second state only while a file of the project did not load at
all: a file that loaded with an error is in the index, and does not stop it.
A rename is refused as well, naming the document, while an open document of a project it
reaches holds what its file on disk does not, since the rename is planned from
the files and a mention typed and not saved is one it cannot see; and it is refused when it
would rewrite nothing, which an editor applies without a word.
A rename of anything but a local variable is refused as well, saying that no project is known,
while none is: a component that no build record claims, that no description above it includes
and that declares no project itself is read on its own, and renaming what it shares would
rewrite that one file and leave every other file spelling the name holding it. And a rename of
anything but a local variable is refused, naming the description and why, where a description it
needs could not be read - one a plugin stops, whether a build record names it or the search above
a file found it: the files it holds would be rewritten for no image, and the others left reading a
name nothing declares, where a local variable's rewrites the one file that spells it, whichever
image holds that file.

A rename reaches every project that holds a file it rewrites: the projects the file it starts from
belongs to, then every project holding a file their edits rewrite, until none is new. A component
linked into two images is in two projects where both are found for it as below - by their build
records, or, where no record claims it, by the search above it - and a rename that rewrites it then
rewrites the readers of both images, whichever of the two the file it starts from is in; reaching
only the projects of that file would leave the other image reading a name nothing declares. Every
project the rename reaches is asked each refusal above before anything is written. Where a project
the file it starts from does not belong to already uses the name, declares the type an external one,
or holds a file that did not load, or loaded with an error that stops the project being analysed,
the refusal names that project's image, or its description where no build record names it; unsaved
changes are refused naming the file that holds them, wherever it is. A unit's rename is refused as
well, naming both, where two projects it reaches would rewrite a units file they share two ways: the
one listing the unit renamed onto merges the old spelling into it, and the other respells it.

A quick fix is offered once however many projects holding the document offer it, and a fix
sending the declaration's own answer out - its value applied to the other declarations of the
object, or a key taken out of them - reaches the declarations of each of those projects, and of
every project holding a file it writes, until none is new, as a rename does. Where two of them
offer one fix under one title with different edits, it is not offered; and every fix is withheld
where one reaches a project holding a file that did not load, or loaded with an error that stops the
project being analysed, or a description, beyond the document's own projects, that cannot be read. A
fix renaming a unit is the rename of that unit (`F2`), over every project it reaches, and is not
offered where that rename is refused.

An edit reaching two files or more, a rename's or a quick fix's, is sent marked `needsConfirmation`
to a client that announced both `documentChanges` and `changeAnnotationSupport`, so that the client
shows it before applying and saving it. The reader can then leave a file out of the edit, which
applies it in part, by the reader's choice; a client that announced only one of the two is sent the
edit unmarked, and applies it at once.

A hover on a data object says who writes it and who reads it in every project holding the file,
each component named once: an object a component linked into two images writes is read by the
readers of both, and one two components write is written by both. Where it says that no
component produces the object, or that none reads it, it names under that sentence every file of
those projects that did not load, since what such a file declares is in no project's answer. Where
a plugin stops the analysis of a project holding the file, the hover names that project under who
writes the object and who reads it - by the image its build record names, or by its description in
the workspace folder where none does - since what that project says of either is in no answer.

A hover on a name naming a declared type describes the data object that names it where
there is one, and otherwise the type itself: a structure and its members, a scalar type's
storage and conversion, an external type and the header that defines it. Inside a types file
there is no data object, and the one place a name is defined is the last place a reader
should be told nothing about it.

Which project a file belongs to comes from the build records of
[section 3.6](#36-build-record), found by searching the build directories the client names,
or, unconfigured, the conventional directories `build`, `out` and `cmake-build-*` under each
workspace folder, recursively for `ddd-build.json`. Each record found is counted under the
path it resolves to, and once however many folders reach it, so a link inside a build tree
does not turn one record into a record per way of spelling it. A file claimed by several
builds is checked under each of them and the findings published together: a component linked
into two images is in two projects, and the answer to which one the reader cares about is
both. A finding equal in check, message, place and severity to one already published for that
file is published once, because two images reporting the same mistake in the same words are
not two mistakes; where their severities differ they really are saying two different things
and both are published. A file no
build record claims is looked for in a containing project instead: the server walks from the
file's directory up to the workspace folder holding it, and the file is checked under the
project descriptions of the outermost directory that include it - the candidates of a
directory being its `*.ddd.json` files in sorted order, the opened file itself excluded -
under the default severities of [section 4](#4-consistency-checks), since the `-W` and
`--strict` of a build are properties of a build and no record named this file. A description
nearer the file that includes it as well is a sub-project of the outer one and is dropped: it
does not know what the rest of the outer project produces, and `ddd check` of the outer project
is what the file shows. So is a description no build names, or a file read on its own, that
another project in the same check reads, wherever the two lie, except where each reads the
other. A file that is itself a project description is searched for
above like any file, and is checked as the project it is, under those same default severities,
where no description above includes it: it lists its components, so every check has what it
needs, and the checks that need the whole project are exactly the ones somebody opening a
project file is asking about. A file
belonging to no build, to no such project and declaring no project of its own is still
checked, on its own, with the nine checks that
need every component of a project ([section 4](#4-consistency-checks)), and a plugin's check
registered as needing one, held back: a
component read alone has inputs nobody produces and outputs nobody reads by construction
rather than by mistake, and reporting those buries the findings that are about the file in
front of the reader. Each check declares whether it needs the whole project, so the two
modes cannot drift apart.

The server publishes, answers and edits under the spelling the client used for every
document it opened, and under the resolved path for every file it never opened. A client
keys what it draws on the uri *string*, and a workspace opened through a junction, a
substituted or mapped drive, a symlinked directory or with a different case spells every path
in it differently from the way the loader resolves it - so the resolved spelling sent the
findings to a resource the editor was not showing and handed a rename to a document that was
not on screen. A file's findings are published under one spelling at a time: a file whose
findings went out under its resolved path before the client opened it has them withdrawn there
once they go out under the client's spelling, since nothing publishes under the first again. A
document whose uri names a scheme other than `file:` is refused with the protocol's
invalid-parameters error rather than read for whatever path-like text it holds: there is nothing
on disk to check.

The server re-reads a file from disk when it is opened, when it is saved, and when the client
reports that a file it watches changed - a build writes description files and a branch switch
rewrites them, and neither is a document event - and analyses nothing per
keystroke: read from disk, the editor and the server agree exactly at the moment of a save,
and a half-typed document never produces a screenful of findings about a mistake nobody has
finished making. The findings are therefore the disk's. The text of every open document is
nonetheless kept current as it is typed, and every position the client sends and every edit
the server answers - a rename, a quick fix - is read from and written for that text, so that
an edit lands where the editor shows it; a client that takes versioned edits is told which
version of each document an edit was computed for. An open document's findings are drawn
in that text as well: over the key a finding is about where the text holds it, over the
nearest key around it that the text holds where it does not, and at the top of a text that
is not json - the place read from that text, and never from the file on disk. A finding
names its key by its place in the file, so where unsaved changes put another item at that
place of a list - a declaration typed above the one it is about - the finding is drawn
over that item until the file is saved. A document closed without saving, its findings drawn
in a text whose lines are not its file's, is checked again, and they are drawn where the file
holds their keys. Opens, saves and watched changes that arrive
together are checked together, each project once for all of them: the server makes that
check once it has handled every message already waiting behind the first of them,
and before it answers a request that came after them, never waiting for a message not yet sent.
A save and the change the client's watcher reports for it, arriving together, are one analysis
of the project however many of its documents are open. A check is of everything on screen,
whichever message asked for it: of the project of every build, of every open document, and of
each project that answered for a document closed since - or of that document, where it was
checked on its own - while a finding of it is on screen or it reads a document still open. What
the check says replaces what was on screen: a component taken out of its project's `includes`
keeps no finding of that project, a file mended or deleted behind the editor keeps none of
what was wrong with it, and a project whose documents are closed keeps its findings for as
long as `ddd check` reports them. So does a project that an open document is in no longer -
its `includes` name the document no more, or it can no longer be read, which is reported at
its own file - unless a build or a project further up answers for the document now. A
project gone from the disk shows nothing, and is checked again once it is back. Where the
record of a build is gone, or names another project, each file that build had a finding on
is checked as a file no build claims. Each finding is also published at the
locations of its notes - a note stating no place of its own being published at the first line
of the file its finding is on, the protocol having no way to say "here". The build records a
search discovers are announced as log messages, and a record written by a newer DDD - its
`format` higher than this version reads, whether or not its keys are ones this version knows -
or naming a check this version has not got or its project by a relative path, which a build
never writes, is skipped and the reason announced with them. A record that is not a build
record at all is skipped without one: a build wrote it, and nobody fixes it in an editor. A
record whose severities name a plugin's check that no plugin of the project registers, or
change the severity of one its plugin registers as fixed, is
reported as a `plugin-invalid` finding at the project file, which is the editor's answer to
what `ddd check` refuses a `-W` for: silently accepted, a build silencing a check by a name
nothing registers looks exactly like a build silencing one that exists, and a build relaxing
a fixed check like a build that relaxed it.
A plugin hook that raises or exits the interpreter while a file is checked is reported as a
`plugin-invalid` finding at the project file rather than ending the session, and so is a model
of the plugin's own that raises or exits while a block is validated against it
([section 3.11](#311-plugins)). A project read only to find out whether it contains an open
file is reported the same way, at that project file, and the open file is still checked for
what one file can settle, so that a broken plugin is never the reason a reader is quietly
given the thinner answer. Each file is published with the findings of one run of it: a run
that a plugin defect stopped has already reported on every file it read, and those files are
not read a second time on their own.

The server asks the client to watch every description file and every build record of the workspace,
`**/*.[dD][dD][dD].[jJ][sS][oO][nN]` - every `*.ddd.json` in any case, a range of characters
for each letter - and `**/ddd-build.json`, once the client has said it is initialized, wherever the
client announced that it takes such a registration while the session runs; a client that did not is
asked for nothing, and a file changed behind the editor's back is read again at the next open or
save. A change the client reports asks for a check as a save does: a pull that mends a project
nobody has open clears its findings, whichever of its files it mends and whatever document is
open. A project nobody has open, with nothing on screen, is checked as well where its last check
read a file that changed, and while no document is open so is every description that changed. A
change of a build record is a change of which projects there are and of their severities: the
records are searched for again, and the check is made under them. A record is never checked as a
description, nor is any other file the
client reports that is not one.

A message body the server cannot parse is answered with the protocol's parse or
invalid-request error and does not stop the server, and a request whose parameters are not
the shape its method takes - a field of another type than the protocol gives it, a position
before the start of the document, a uri whose path holds a null character - is answered with
the invalid-parameters error naming what is wrong, while a notification is answered with
nothing, which is what a notification always gets. A message the
server fails to answer through a defect of its own does not stop it either: a request is
answered with the protocol's internal error, a notification with nothing, and the trace is
written to the server's standard error, which is its log. A frame header whose
`Content-Length` is not a count of bytes written in decimal digits - after which no message
boundary can be trusted - ends the session with a message rather than a failure trace, and a
header block without a length is read as the end of the conversation. The client's answer to a
request of the server's - a message carrying an `id` and no `method` - is answered with
nothing.

The session has a beginning and an end. A request arriving before `initialize` is answered
with the protocol's server-not-initialized error and a notification is dropped, because until
then the server has not been told what the workspace is; a second `initialize`, and any
request after `shutdown`, is answered with the invalid-request error. `exit` ends the run
whenever it arrives, with the exit code 0 if `shutdown` came first and 1 if it did not, so
that a client watching the process can tell a stop that was prepared for from one that was
not.

The server speaks the protocol on stdin and stdout, and takes the build directories as
repeatable `-b` arguments, a relative one read against each workspace folder, or against the
server's working directory while the client names none; the shipped VS Code extension exposes
them as the setting `ddd.buildDirectories`, and the executable to launch as `ddd.executable`.
Given `--no-plugins`, it imports no plugin a description names at any read it makes - a build's
project, a description read to find out whether it includes an opened file, the opened file
itself - and publishes each entry naming one as `plugin-skipped`
([section 3.11](#311-plugins)).
The extension starts the server once a description file is open or the workspace holds one, so
that a json file of another name starts nothing.

The workspace folders are those the client names at `initialize`, and those it adds and
removes while the session runs, which the server says it follows: a folder added is searched
as one named from the start, its build records found and the open documents checked again,
and a folder removed is answered as if it had never been named - the findings of a closed
project under it alone are withdrawn, and an open document under it is checked as one outside
every folder.

An editor extension **shall** do no more than launch the server, point it at the build
directories and offer to restart it: everything a reader sees is the tool's answer, and the
server asks the client itself for what it needs to hear of the files, so that an editor DDD
ships nothing for is not at a disadvantage. It **shall** launch the server only in a workspace
the reader has trusted, where the editor has such a notion: the server runs the plugins of
every project it reads ([section 3.11](#311-plugins)), so opening a repository is running
its python, and that is a decision the reader makes, not the extension. A server started with
`--no-plugins` runs none of them.

### 7.3 Toolbox

`ddd tool` holds the tools run once rather than in every build, on the way into DDD or out of
it. Its one tool is `from-elf`.

`ddd tool from-elf IMAGE SYMBOL...` reads a linked ELF image, `ET_EXEC` or `ET_DYN`, and its
DWARF debug information, versions 2 to 5, and prints the declarations of the C variables named
or matched (a separate debug file is out of scope: one whose program sections hold no
contents is refused, and `--image` of `ddd generate` places the addresses it gives all the
same), as json on standard output: a list of interface entries, or with `--component NAME`
a component file whose `types` holds the structures the variables name; the list has no place
for them, and `elf-types-omitted` says so where a variable it prints names one. A `SYMBOL` is
`[UNIT:]PATTERN`: a C identifier matched exactly, or a glob matched case sensitively, narrowed
to the compilation unit whose name is `UNIT` or ends in `/UNIT`, `/` and `\` separating alike.
A candidate is a variable at the top of a unit with a static address; the `static` locals of a
function are not candidates. One name at one address is one variable, however many units
define it, as a tentative definition `-fcommon` merges is, and so is the definition that clang's
link-time optimisation kept of several, which the units of the others describe without an address;
where they describe it with two types, or one description is of another size than the symbol table
states for the name - a common symbol declared at two sizes, an array of two lengths, a weak
definition over a strong one of another type - the variable is `elf-type-conflict`, naming both,
and is not described. Two descriptions are of one type where DDD would make one declaration of
either, the names of types aside: what counts is the size and the encoding of an element, the
shape, the variable's `const` and `volatile`, the enumerators of an enum, and of a structure its
size and the name, the place, the width and the type of each member. A typedef, a tag and a
member's own qualifiers do not, nor does what a union holds or a pointer points to: two unions are
of one type here, and so are two pointers. Each unit is quoted at the first place where they differ.
What a unit leaves out, as `-g1` leaves out every type and `float Table[];` the length, is held
against none, and neither is `_Atomic`, which DWARF states from version 5 on: `_Atomic uint32_t` is
of one type with `uint32_t`, and of another than `float`. A unit that declares the variable and does
not define it, as an `extern` does, is none of them. The variable is described by the first unit, by
name, that leaves nothing of its type out, the ones that state its address first, or, where each
leaves something out, as the length of a structure's last array or how large an `_Atomic` type
is, by the first that gives it a type. A `static` is its unit's own, but for one that a linker put
at the address of another variable of its name, as it may two constants of one content: where the
two are described with one type they are one variable, and otherwise two, for a unit prefix to
choose from. The reader is for the C that gcc and clang write, and C++ is refused rather than
described wrongly, each in a sentence of its own: a structure with a base class
(`elf-type-unsupported`), a structure with a static member, where DWARF writes the static as a
member of the structure, as DWARF 4 does with no location (`elf-type-unsupported`; at DWARF 5 gcc
writes it apart, and the structure is described by its storage), and a variable whose definition
belongs to another scope, a namespace's or a class's, which gcc writes at the top of its unit with a
reference to its declaration inside the scope, so that it is no candidate by its short name
(`elf-no-storage`). A unit prefix chooses the unit and nothing more: the types are judged over
every unit of the image that defines the variable, and the unit of a definition that was dropped
describes the one that was kept. A variable without an address - only declared, folded into a
constant, removed by the compiler or by link-time optimisation, thread-local, at no fixed address,
or discarded by the linker - or at an address no section of the image holds is `elf-no-storage`. A
fixed address is one the debug information states, or one and an offset to add, which is how
clang states a variable it put into one block with others, as it does for Arm at `-O3` and
`-Oz`. A linker leaves the DWARF address of a variable it discarded, or of its block, at 0, at
all ones, or, under gold, at an offset into the section it dropped, so that an external variable
with no object symbol of its name at its address is one the linker discarded whatever the
address, or one of two constants of one content, of which clang keeps one, and so is a `static` with
none there where the image holds the symbols of its `static` variables: a link made with `-Wl,-x`
drops them all, and leaves a `static` to be read by its address alone. The image holds them where
its symbol table has a local object symbol and a file symbol (`STT_FILE`), which goes with them: a
local symbol by itself may be the linker's own, or a hidden variable's. A symbol without a type that
states a size is an object's: gcc for Arm writes that of a `static` that starts at zero so at `-O0`.
A symbol named as a variable, a dot and more, at the variable's address, is that variable's, no name
of C holding a dot: clang names one so where its link-time optimisation moved a `static`, as
`Count.5` or `Count.llvm.7`, and, for a `static` without that optimisation too, where it reduced a
structure to its one member, as `Box.0`. A global the symbol table holds and no unit with debug
information defines, one written in assembly or built without `-g`, is said to be defined where
the debug information does not describe it. A name the symbol table holds and no unit's debug
information describes at all is `elf-symbol-missing`, its unit said to be built without `-g`,
or, where the image's debug information is split into `.dwo` files (`-gsplit-dwarf`), which the
reader does not read, to be described there; and a variable `-g1` leaves without a type is
`elf-type-unsupported`, in a sentence saying so. A name each of several units leaves without an
address, as a header's `static const` each folded, is `elf-no-storage` once, naming the units,
for a unit prefix would take none of them.

A variable is described as it is defined, and an `extern` that gives it another type is
`elf-extern-conflict`: the linker compares no type, so a unit declaring `extern float Gain;` links
with the one that defines `unsigned int Gain;`, and reads its bytes as what they are not. It is one
finding for each line of the source that declares a variable so, and for each type where a macro has
the line declare several, naming the units compiled with it, five by name and the rest counted. The
two types are held to each other as those of two definitions are, but that a unit may state in other
words what the variable is. An enum and the integer of its size and sign are one type here, whatever
the enum lists, and so are a boolean and the unsigned integer of one byte: AUTOSAR's `boolean` is
one, and an image does not say of such a byte whether it is a flag, so that an `extern bool` of a
number is told by `--image` alone, where the description states one
([section 4](#4-consistency-checks)). Nothing is held against a type of C++ that the reader does not
take apart, a class or a structure with a base class or a static member, since one header may give a
unit of C the variable as a plain structure, or as the number that a `std::atomic` is of. A
`char16_t` or a `char32_t`, each a type of its own in C++, is the unsigned integer it is in C. The
variable's `const` and `volatile` do not count either, which `--image` holds to the description. An
array whose length one of them leaves out, as `extern float Table[];` does, is compared by its
elements and by the dimensions both state.

The declarations are those the debug information states at the top of a unit, of which gcc writes
one for a variable the unit uses and clang none. One that names another symbol, with `__asm__`, is
not of the variable. Nor is an `extern` held to a definition where the definitions do not agree, no
one of them being right, or where it may be of another variable. Two have one name where a tool made
the symbols of a module local before the link, as a library is delivered that keeps its names to
itself, and nothing says which of the two a unit was given. So none is compared whose name units
define as two globals, whether the linker kept both or one. Nor is one whose name has a second
symbol that may be of the variable the unit was given: at another address or undefined, described by
no unit, its variable being defined without `-g` or in assembly, and no function's. Of the type such
a symbol says the size, or nothing. One of another size than the `extern`'s type does not count,
since the `extern` would be wrong of that variable too; an array without its length can be of any
size, and so can a structure that ends in one, and a type the reader does not take apart, as a
pointer is. A `static` that a unit describes is no such variable, since no other unit is given it.
An `extern` whose own variable left no trace in the image, the linker having dropped it, or its
symbol having been renamed or left out (`objcopy --redefine-sym`, `-Wl,-x`), is held to the one of
its name that a unit describes.

What the image states, the declaration states:

- `kind`: a `measurement` without `const`; with it a `parameter`, or a `value_block` for an
  array. A `const` array of structures is refused, since a `parameter` has no `dimensions` and
  a `value_block` holds no structure ([section 3.7](#37-type-description)). A curve, a map or
  an axis is never inferred.
- `datatype`: from the DWARF encoding and size - `boolean` of one byte, `uint8` to `uint64`,
  `sint8` to `sint64`, `float32` and `float64`. Any other pairing, a pointer, a union, a
  function, or an `_Atomic` type where the debug information states it, is refused: gcc states
  it from DWARF 5 only, and under `-gdwarf-4` (strict or not) writes `_Atomic uint32_t` as the
  plain type, which is then read as one.
- `conversion`: an `enum` conversion carrying the enumerators in declaration order, named by
  the typedef closest to the enum, else by its tag, else by a name made from what first reaches
  it, which `elf-name-synthesized` says; for anything else none. That raw equals physical is an
  engineering claim the author states ([section 3.4](#34-conversions)), and an image says nothing of
  it, so an entry or a structure member the tool prints without one is a `schema` error until its
  author states it. `--identity-conversions` writes the identity on every entry and member that is
  not an enum, on the author's word for all of them, and `elf-not-inferred` says which it was. DDD's
  own check of the declarations sees the identity either way. Only an enumerator of a signed enum,
  written as a fixed-width constant as wide as the enum, with its top bit set, is negative. Any
  other fixed-width constant is the unsigned value it holds, whatever the sign of the enum and
  whether its form is narrower or wider than the enum: 200 and 40000 in a signed 32 bit enum, and
  200 in a 1 byte unsigned one, stay positive.
- a structure: its `typename`, named as an enum is, under the same `elf-name-synthesized` where
  it has neither typedef nor tag, and one `struct` entry of `types`, members in declaration
  order, a bitfield a `bits` member. `const` or `volatile` on a member cannot be stated, DDD
  qualifying whole objects, which `elf-qualifier-dropped` says, and a `_Bool` bitfield is
  described as a `uint8` one of the same width, which `elf-boolean-bitfield` says.
- `init`: from the image's bytes in its byte order - an array whose elements are all equal as
  that one value, a `float32` as the shortest decimal that reads back to it, except FLT_MAX
  and its negative, which are written as the double each is, because their shortest spelling
  lies past the `float32` range DDD holds it to - and none for a variable in a section without contents, whose bytes the image does not hold. A structured
  object states none ([section 3.7](#37-type-description)), and one whose bytes in the image are
  not all zero is `elf-init-dropped`. A variable that runs past the end of its section, or that
  starts as a value DDD has no spelling for, a `boolean` byte that is neither 0 nor 1, a NaN or
  an infinity, is `elf-init-unsupported` and is not described.
- `section`: where the variable's section is not one of the toolchain's defaults, `.data`, `.bss`,
  `.rodata`, `.sdata`, `.sbss`, `.sdata2`, `.sbss2`, `.srodata`, `.data1` and `.rodata1`. It is the
  image's output section, which the project **must** declare ([section 3.5](#35-memory-placement))
  and which a linker script may have named otherwise than the source did: `elf-section` says so once
  for each section stated. It is the section the variable's symbol names
  (`st_shndx`) where that holds its address; where two sections hold the address, as a linker
  script that overlays them makes it, and the symbol names neither, or two symbols of its name name
  both, the variable is refused, `elf-section-ambiguous`, since its section and its initial value
  cannot be stated.
- `volatile`: from the qualifier.

A name two arguments each reach, by two unit prefixes, is refused as `elf-symbol-ambiguous`
naming both arguments, since DDD names an object once.

`--scope` is `output`, the default, `local` or `input`; an `input` entry states neither `init`
nor `section` (`consumer-storage`, [section 3.3.1.2](#3312-storage)). Nothing else is stated:
no `unit`, `description`, `limits`, `id`, `raster` or `a2l` block.

Before anything is printed, DDD's own loader and analysis check the declarations, under the
policy of `ddd check --standalone` with `missing-id` ignored. A variable one of their errors
concerns is left out, and the check is repeated until none remains, since a load error stops
DDD before its analysis. Their findings are reported with the tool's own, under their own
identifiers.

The tool's own findings are not checks of [section 4](#4-consistency-checks) and take no `-W`:
`elf-symbol-missing`, `elf-symbol-ambiguous`, `elf-no-storage`, `elf-section-ambiguous`,
`elf-type-unsupported`, `elf-type-conflict` and `elf-init-unsupported` are errors;
`elf-extern-conflict`, `elf-init-dropped`, `elf-bitfield-gap`, `elf-alignment`, `elf-layout`,
`elf-qualifier-dropped`, `elf-section`, `elf-name-synthesized` and `elf-types-omitted` warnings;
`elf-boolean-bitfield`, `elf-not-inferred` and `elf-layout-unchecked` infos. A finding about a
variable is located at its declaration in the C source, as the image recorded the path, and
`elf-extern-conflict` at the `extern`, with a note at the definition.

DDD states no offsets ([section 3.7](#37-type-description)), and DWARF records only some
requests for a layout directly (DWARF 5's alignment attribute records one), but it records where
each member is and how large the structure is. The tool lays each structure out as DDD's
generated C would, every member at the next offset its alignment allows, a scalar's alignment
held to the cap of the image's ABI (`e_machine` and `e_flags`: 4 on i386, 8 on the other
machines the tool holds), and states `elf-layout` where a member's offset or the structure's
size differs, once per structure. Packing, `#pragma pack`, a packed member and an unnamed or
zero width bitfield are found this way; the gap such a bitfield leaves where the next one would
have fit is `elf-bitfield-gap` instead, an alignment the source states is `elf-alignment` as
well, and a structure laid out as the target would is not warned. `elf-alignment` is also
stated on a variable, where its debug entry states an alignment (`DW_AT_alignment`, as `_Alignas`
writes it) other than the one the generated C gives its type, and for a GNU vector
(`DW_AT_GNU_vector`), described as the array it holds, that is a variable or a member: the
target aligns it as a whole, the generated array by its elements. An alignment a producer
writes no attribute for (`-gstrict-dwarf` at DWARF 4 and before) is not read. A layout a build flag gives
every structure (`-fpack-struct`, `-malign-double`) is warned too, although the generated C,
built the same way, repeats it. The machines the tool holds are x86-64, i386, 32-bit PowerPC,
S/390, ARM under an EABI, AArch64 and RISC-V other than RV32E; an image of another machine or
ABI is not checked, and `elf-layout-unchecked` says so once. Two structures of one name that
differ in a member's offset or in size are `elf-type-conflict`, as two that differ in their
members are.

The exit code is `0` when every argument was described, and `1` when one was not; nothing is written
then unless `--force`, which writes what was described. An image that cannot be read, is not ELF,
carries no DWARF or is not linked, a debug-only companion (`objcopy --only-keep-debug`: the DWARF,
with no allocated section of code or data holding contents, so that no initial value can be read; an
image whose code alone has none is read), an image whose DWARF holds type units
(`-fdebug-types-section`), comes from gcc's link-time optimisation (`-flto`; clang's is read), is
compressed with zstd rather than zlib, or is compressed in GNU's old form (`.zdebug_info`) but for a
section the reader needs, which that form leaves as it was where it would not get smaller, a
malformed `SYMBOL` and an `-o` naming the image - both refused before the image is read - and a
pyelftools missing or older than 0.32 are usage errors, `2`. The refusals of the debug-only
companion, of a malformed `SYMBOL` and of the `-o` are this tool's own; every other is the reader's,
which `--image` of `ddd generate` makes in the same words ([section 6](#6-address-information)).

### 7.4 Browser interface

`ddd gui` edits a project's description files in a browser. This section states what a project
may rely on from it. The rest - its screens, the API its page asks and its options - is a preview,
as `ddd gui` calls itself, and can change from one release to the next. What other sections say of
`ddd gui` by name binds as this section does - how it tells a description by its name
([section 3](#3-file-formats)), the build record it reads ([section 3.6](#36-build-record)), the
plugins it runs and its `plugin-changed` ([section 3.11](#311-plugins),
[section 4](#4-consistency-checks)), the verdict of its Compare tab
([section 4.1](#41-comparing-two-deliveries)), and what [section 7](#7-tool-interface) says of the
option it does not take, of the stream its address is printed on, of the paths it refuses and of
how it ends.

It writes a description file only when the reader applies a change, or undoes one, and changes it
textually, in its own layout, as `ddd id --assign` writes one ([section 7](#7-tool-interface)). A
change writes only description files of the open project that lie under the directory `ddd gui`
was started in or the project description's own, and creates only a description beside the
project description, named in its includes once the change is made. An undo puts back the files
of the change it undoes, and removes those it created.

A change, and an undo, is written to every file or to none: a refusal leaves every file as it
was, or names those it could not put back. Either is refused before any file is written where one
of its files is read-only, on any system; so is a change where one of its files lies under the
build tree the open project's description is generated in, its build record beside it
([section 3.6](#36-build-record)), since which files belong to such a project is
`ddd_add_component`'s to say ([section 7.1](#71-build-system-integration)). Killed while it
writes, `ddd gui` has no refusal to put files back with: it can leave some of them written, the
others as they were, and beside them the files it was staging.

It runs what the project names, as `make` runs what a Makefile names: opening a project, and each
analysis of it after, runs the plugins its descriptions name ([section 3.11](#311-plugins)), and
comparing it with a baseline runs those the baseline's descriptions name. A change after which
the descriptions would name other plugins - a `plugins` list changed, a file created naming
plugins, or a description naming them brought in or dropped through `includes` - is refused
before any file is written: that change is made in a text editor. Neither this refusal nor the
one under a build tree applies to an undo, which puts the files of its change back as that change
found them.

By default it listens on this computer's loopback alone, at a port the system picks unless one is
fixed. It listens on every interface only when asked to, for a container, and then only at a
fixed port. Any other address it is asked for is refused before anything binds, a name being
taken for the address it resolves to. It is asked where to listen through `--host` and `--port`:
`--host 127.0.0.1`, the default, for the loopback, and `--host 0.0.0.0` for every interface. How
the two are spelled stays part of the preview.

Whom it answers is part of what a project relies on, since it writes source files and runs a
project's plugins. A request to its API is answered only with the token `ddd gui` mints afresh at
each start and states in the address it prints; the browser it opens itself is signed in through a
code good for one use. Whoever holds the token acts as the reader does: makes the changes this
section bounds, and has `ddd gui` run the plugins the descriptions already name. A request without
it reads nothing of the project and changes nothing, and that holds for one a page of another origin
sends through the reader's browser, the token being no cookie a browser attaches unasked. Asked to
listen on every interface, `ddd gui` has the token as its one barrier, and says so on its
terminal. The page of the documentation on the security of `ddd gui` states the rest - what it
defends against, what it trusts, which browsers it protects and what it leaves open, a process
running as the same user among that - and is where those are kept.
