# Examples

Each directory here is an example the documentation uses. Begin with [`demo`](demo), a whole project
in which the checks find nothing, then look at [`inconsistent`](inconsistent) to see what they
report.

The table says what each directory shows, and links pages that use it.

| Directory | What it shows | Pages that use it |
| --- | --- | --- |
| [`cmake`](cmake) | a CMake build whose libraries are the components of `demo`, and which generates the c and the a2l | [Build integration], [Developer documentation] |
| [`demo`](demo) | a project of four components, one of them in a project it includes, with every kind of data object | [Getting started], [Concept], [Project description], [Component description], [Variable definition], [Conversions], [Consistency checks], [Generated artefacts], [The a2l file], [Templates], [Command line interface], [Build integration], [Editor integration], [The browser interface], [Data contracts], [Data dictionary], [Developer documentation], [FAQ] |
| [`firmware`](firmware) | a linked image for a Cortex-M4, which `ddd tool from-elf` reads variables out of | [The toolbox], [Developer documentation] |
| [`inconsistent`](inconsistent) | a project broken on purpose, so that the checks have something to report | [Consistency checks], [Concept], [Component description] |
| [`layout`](layout) | a project that names the plugin of `plugins` and states its blocks | [Plugins], [Command line interface], [Developer documentation] |
| [`plugins`](plugins) | `ddd_layout.py`, a plugin with checks, comparison rules and a generated file of its own | [Plugins], [Developer documentation] |
| [`pressure`](pressure) | three states of one project, to compare: the delivery that went out (`release`), an older one (`v1.3`) and the next one (`work`) | [Comparing deliveries] |
| [`structures`](structures) | a project with structured datatypes, and with a type that a c header defines | [Type description], [Developer documentation] |
| [`templates`](templates) | the c templates DDD ships for a project to copy; `ddd templates-dir` prints where they are | [Templates], [Generated artefacts], [The a2l file], [Getting started], [Concept], [Variable definition], [Consistency checks], [Command line interface], [Build integration], [FAQ] |
| [`vocabulary`](vocabulary) | a project that declares its units, memory sections, constants and measurement rasters, each in a file of its own | [Unit vocabulary], [Memory sections], [Constant vocabulary], [Measurement rasters], [Component description], [Consistency checks], [The a2l file], [Developer documentation] |

[Build integration]: https://sauci.github.io/ddd/latest/build_integration.html
[Command line interface]: https://sauci.github.io/ddd/latest/command_line_interface.html
[Comparing deliveries]: https://sauci.github.io/ddd/latest/comparing_deliveries.html
[Component description]: https://sauci.github.io/ddd/latest/file_formats/component.html
[Concept]: https://sauci.github.io/ddd/latest/concept.html
[Consistency checks]: https://sauci.github.io/ddd/latest/consistency_checks.html
[Constant vocabulary]: https://sauci.github.io/ddd/latest/file_formats/constants.html
[Conversions]: https://sauci.github.io/ddd/latest/file_formats/conversions.html
[Data contracts]: https://sauci.github.io/ddd/latest/data_contracts.html
[Data dictionary]: https://sauci.github.io/ddd/latest/data_dictionary.html
[Developer documentation]: https://sauci.github.io/ddd/latest/developer_documentation.html
[Editor integration]: https://sauci.github.io/ddd/latest/editor_integration.html
[FAQ]: https://sauci.github.io/ddd/latest/faq.html
[Generated artefacts]: https://sauci.github.io/ddd/latest/generated_artefacts.html
[Getting started]: https://sauci.github.io/ddd/latest/getting_started.html
[Measurement rasters]: https://sauci.github.io/ddd/latest/file_formats/rasters.html
[Memory sections]: https://sauci.github.io/ddd/latest/file_formats/sections.html
[Plugins]: https://sauci.github.io/ddd/latest/plugins.html
[Project description]: https://sauci.github.io/ddd/latest/file_formats/project.html
[Templates]: https://sauci.github.io/ddd/latest/templates.html
[The a2l file]: https://sauci.github.io/ddd/latest/a2l.html
[The browser interface]: https://sauci.github.io/ddd/latest/gui.html
[The toolbox]: https://sauci.github.io/ddd/latest/toolbox.html
[Type description]: https://sauci.github.io/ddd/latest/file_formats/types.html
[Unit vocabulary]: https://sauci.github.io/ddd/latest/file_formats/units.html
[Variable definition]: https://sauci.github.io/ddd/latest/file_formats/variable_definition.html
