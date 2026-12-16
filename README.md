# DDD

![DDD](https://raw.githubusercontent.com/Sauci/ddd/master/assets/logo/ddd-icon-128.png)

DDD manages the **global variables** of a component based embedded software project.

Components are often written by different teams or companies and talk to each other by
reading and writing global variables.  DDD makes that interface explicit: every component
describes the variables it produces and consumes in a small json file. DDD checks that the
descriptions agree, with one writer at most for each variable, and generates the c code: one
definition of each, and a header per component with its own declarations alone. Code that writes
what its component only consumes can still compile: finding it is for [a review of the code](https://sauci.github.io/ddd/latest/concept.html#who-can-write-a-variable).

[SPEC.md](https://github.com/Sauci/ddd/blob/master/SPEC.md) is the authoritative contract: it
states the file formats, the checks, the command line and the generated artefacts this
implementation is measured against, and the test suite holds the two together. Where this
README summarises and the specification binds, the specification wins.

The **full documentation is at <https://sauci.github.io/ddd/>** - a guided introduction, the
reference for every command, every check and every json field, and the reasoning behind the
design. It is generated from these sources, a directory of the site for each version: the root
lands on the newest release, and `latest/` follows `master`. The links to its pages point into the
version this README describes - in the repository, `latest/`, so that they describe the tree
this README sits in rather than whatever was true when somebody last wrote it down, and in the
description PyPI shows for a release, that release's own directory, which its build points them
at. This README is the short version.

`ddd --version` prints the release, and [CHANGELOG.md](https://github.com/Sauci/ddd/blob/master/CHANGELOG.md) says what changed in
it - including what a migration costs, since a minor release may still change the file format
while the major version is `0`. The tool's public interface is listed at the
[head of that file](https://github.com/Sauci/ddd/blob/master/CHANGELOG.md#changelog); the
generated a2l is ASAP2 1.6.1.
Licence terms are in [LICENSE](https://github.com/Sauci/ddd/blob/master/LICENSE), and problems belong in the
[issue tracker](https://github.com/Sauci/ddd/issues).

## Installation

Requires Python 3.12 or newer, on Windows and Linux; the runtime dependencies are pydantic,
jinja2 and pyelftools.

```bash
pip install ddd-tool                 # from the index
pip install ./ddd_tool-0.11.0-py3-none-any.whl   # a delivered wheel; requirements from the index
ddd --version
```

The distribution is called `ddd-tool`, the command and the `*.ddd.json` files are `ddd`. The
[getting started guide](https://sauci.github.io/ddd/latest/getting_started.html) has the rest:
installing without a network, the development build, running from a source checkout and the
examples, and PowerShell.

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

The [getting started guide](https://sauci.github.io/ddd/latest/getting_started.html) walks
through a complete two-component project, and
[the checks](https://sauci.github.io/ddd/latest/consistency_checks.html) say what each finding
means.

## Where everything is

The documentation, one page for each question:

| to learn | read |
| --- | --- |
| what DDD is for, and how its parts fit | [Concept](https://sauci.github.io/ddd/latest/concept.html) |
| taking up DDD where the code is already written | [Adopting DDD in an existing project](https://sauci.github.io/ddd/latest/adopting.html) |
| the json files: project, component, variable definitions, types, units, sections, constants, rasters | [File formats](https://sauci.github.io/ddd/latest/file_formats/index.html) |
| every consistency check, and how to relax one | [Consistency checks](https://sauci.github.io/ddd/latest/consistency_checks.html) |
| whether a delivery can replace the last one | [Comparing deliveries](https://sauci.github.io/ddd/latest/comparing_deliveries.html) |
| extending the checks and the generators in python | [Plugins](https://sauci.github.io/ddd/latest/plugins.html) |
| the c and a2l files DDD writes | [Generated artefacts](https://sauci.github.io/ddd/latest/generated_artefacts.html), [The a2l file](https://sauci.github.io/ddd/latest/a2l.html) and [Templates](https://sauci.github.io/ddd/latest/templates.html) |
| every command and its options | [Command line interface](https://sauci.github.io/ddd/latest/command_line_interface.html) and [The toolbox](https://sauci.github.io/ddd/latest/toolbox.html) |
| the CMake functions, and compiling the generated code | [Build integration](https://sauci.github.io/ddd/latest/build_integration.html) |
| having an editor check each file you open or save, with `ddd lsp` or the VS Code extension, and complete what you type, with `$schema` | [Editor integration](https://sauci.github.io/ddd/latest/editor_integration.html) |
| seeing and editing a project in the browser: `ddd gui`, and who can reach it | [The browser interface](https://sauci.github.io/ddd/latest/gui.html) and [GUI security](https://sauci.github.io/ddd/latest/gui_security.html) |
| the exact form of the json files and of the data DDD resolves from them, and the dictionary every backend reads | [Data contracts](https://sauci.github.io/ddd/latest/data_contracts.html) and [Data dictionary](https://sauci.github.io/ddd/latest/data_dictionary.html) |
| working on DDD itself: setting up, what a change touches, tests, layers, ci | [Developer documentation](https://sauci.github.io/ddd/latest/developer_documentation.html) |
| common questions | [FAQ](https://sauci.github.io/ddd/latest/faq.html) |
| what an abbreviation or an a2l keyword stands for | [Acronyms](https://sauci.github.io/ddd/latest/acronyms.html) |

Beside the documentation, in this repository:

- [SPEC.md](https://github.com/Sauci/ddd/blob/master/SPEC.md), the specification;
- [examples/](https://github.com/Sauci/ddd/tree/master/examples), projects to try every command
  on, and [schemas/](https://github.com/Sauci/ddd/tree/master/schemas), the json schemas the
  examples are bound to;
- [editors/vscode](https://github.com/Sauci/ddd/tree/master/editors/vscode), the VS Code extension;
- [CHANGELOG.md](https://github.com/Sauci/ddd/blob/master/CHANGELOG.md), what changed in each
  release.
