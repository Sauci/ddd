"""DDD - a data dictionary for the global variables of an embedded software project.

The package is organised in layers, each importing only what is below it but for the exceptions
named at the end. From the bottom up, in the order ``tests/test_layers.py`` holds them:

* the leaves - :mod:`ddd.names`, :mod:`ddd.paths`, :mod:`ddd.pointers`, :mod:`ddd.elf` and a few
  more - import nothing of ddd, so that ``ddd --version`` answers without building a single
  contract
* :mod:`ddd.ranges`   - where a json pointer points in the text of a document
* :mod:`ddd.models`   - the pydantic contracts describing the json file formats
* :mod:`ddd.diagnostics` - the severity policy and the registry of every check
* :mod:`ddd`          - this module: the diagnostics, offered under the package's name
* :mod:`ddd.ir`       - the resolved dictionary, the contract the backends consume
* :mod:`ddd.plugins`  - the plugin contract: the blocks and the hooks
* :mod:`ddd.loading`  - reads a project/component tree from disk into those contracts
* :mod:`ddd.analysis` - resolves the data objects and runs the consistency checks
* :mod:`ddd.backends` - renders the dictionary: ``backends.c`` and ``backends.a2l``
* :mod:`ddd.toolbox`  - turns what a project already has into descriptions
* :mod:`ddd.editing`  - changes a description file as a person would, and the plans, read
  models and finders of findings built on it
* :mod:`ddd.lsp` and :mod:`ddd.gui` - the language server and the browser interface; the
  language server imports nothing of the browser interface, and the browser interface imports
  only the language server's shared half (``navigation``, ``edits``, ``units``,
  ``diagnostics`` and ``discovery``)
* :mod:`ddd.cli`      - the command line, where the pieces are put together
* ``ddd.__main__``    - ``python -m ddd``, which runs it

The exceptions are listed in that test and only ever shrink: some plans and read models of the
edit layer, and some modules of the browser interface, still import the language server's shared
half. The developer documentation has the whole table.
"""

from ddd.diagnostics import Diagnostic, DiagnosticBag, Severity

__all__ = ["Diagnostic", "DiagnosticBag", "Severity", "__version__"]

__version__ = "0.11.0"
