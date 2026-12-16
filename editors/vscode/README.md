# DDD for VS Code

Reports the DDD consistency checks while a `*.ddd.json` is being written, and navigates between
the components that share a variable. It is a launcher: it starts `ddd lsp`, the language server
that ships with the DDD python package, and everything on screen is that server's answer.

## Requirements

DDD has to be installed (`pip install ddd-tool`), at the extension's version, on the PATH the
editor sees, or named by the `ddd.executable` setting below.

## Trust

A description file names plugins, which are python, and the server imports them as soon as a file
is opened or changes on disk: those of each description in the file's directory or in one above
it, up to the workspace folder, even one that leaves the file out, and those of each project that a
build record of the workspace names. Opening a repository therefore runs the python it ships. The
extension does not start in a workspace VS Code has not been told to trust (*Restricted Mode*):
trust the workspace when you would run its build, and not before.

## Installing it

Every release attaches a `ddd-<version>.vsix` to its
[GitHub release](https://github.com/Sauci/ddd/releases). Install it with
`code --install-extension ddd-<version>.vsix`, or from the `...` menu of the Extensions view with
**Install from VSIX…**.

## Settings

| setting | what it does |
| --- | --- |
| `ddd.executable` | the `ddd` command; a bare name is looked up on the PATH. A change takes a restart: **DDD: Restart Language Server** |
| `ddd.buildDirectories` | directories holding a build, each searched for the `ddd-build.json` that `ddd_generate()` writes; a relative entry is read against each workspace folder. Empty searches the usual names in each workspace folder. A change takes a restart: **DDD: Restart Language Server** |

## More

- [What the server offers](https://sauci.github.io/ddd/latest/editor_integration.html):
  the findings, the hover, go to definition, rename and the quick fixes, and which project a file
  belongs to.
- [Building the extension](https://sauci.github.io/ddd/latest/developer_documentation.html#building-the-editor-extension),
  for working on it.
- [Issues](https://github.com/Sauci/ddd/issues), for what does not work.
