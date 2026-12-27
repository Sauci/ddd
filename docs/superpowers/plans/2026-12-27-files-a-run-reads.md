# Writing Over No File a Run Read

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** no command of DDD writes over a file that the same run has read, or takes one away: not a module that a plugin imports, not a helper that a template imports, and not a description spelled in another case.

**Architecture:** today each command compares its output path with a list of the files it knows it read. The list lacks what is opened behind the command line, and there are two libraries that do so: jinja opens what a template imports or includes, and python what a plugin imports. The first are noted by the loader of the templates as it opens them, and python is asked for the second. And a file is told by what it is on the disk, its device and its file number, as the record of an output directory already tells it, and no longer by its path alone. One class in `ddd.paths` does that for both.

**Tech Stack:** Python 3.12+ (the venv is 3.14), jinja2 3.1, pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages. A hard link stands in for a disk that does not tell case apart, as in the tests there are; a real one, a tmpfs mounted with `casefold`, is for the tries.

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 5 and 7.

## What this answers

The review of the code against the specification, made on 2026-12-25. Section 7 says that nothing DDD writes is ever a file it read. The maintainer asked on 2026-12-27 for that to hold:

```text
$ ddd compare a.json b.json --plugin plug.py --renames plug.py
b.json can replace a.json
$ echo $?; cat plug.py
0
[]
```

| The output names | Today | After |
| --- | --- | --- |
| the plugin of `ddd compare --plugin` or `ddd schema --plugin` | written over, exit code 0 | refused, exit code 2 |
| a module that a plugin imports | the same, of every command | the same |
| a file that a template imports or includes, where it is not named `*.jinja2`, or lies behind a linked folder | the same | the same |
| a description or any other file the run read, in another case of its letters on a disk that does not tell case apart | the same | the same, and the message says which file it is |
| a hard link to one | written into by `ddd schema -o`; replaced by a file of its own by the others, the file the run read staying as it was | the same as the row above |

A file that a run read and that an earlier run of it had written is lost another way. It is recorded in the output directory, and a run takes back what it recorded and no longer writes:

```text
$ ddd generate c Pump.ddd.json -t t -o t      # defs.h.jinja2 is gone, and {component}.h.jinja2 includes the defs.h it left
wrote       t/Pump.h (updated)
removed     t/defs.h
$ ddd generate c Pump.ddd.json -t t -o t
ddd: cannot render template '{component}.h.jinja2' for component 'Pump', line 2: 'defs.h' not found in search path: '/work/t'
```

Whoever is told that a run reads the file it would write, and keeps that file by hand from then on, gets exactly there. So a run takes away no file it read either.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/files-a-run-reads`, cut from `b37952f2`, the merge of [#115](https://github.com/Sauci/ddd/pull/115).
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A refusal is asserted by its whole message**, and the file by its bytes.
- **What is refused today is refused after**, in the same words, and nothing else is but what the table above says.
- **`ddd sources` lists what it lists today**: a build waits for those files, and a module that a plugin imports is not among them.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Code <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

What a user is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **A run into its own template directory, the second time** (Task 3). What it wrote there is not read, and is written again.
2. **A first run**, into a directory that is not there (Tasks 1 and 3). No file that was read is asked for its number, since nothing stands where the run writes.
3. **A system that gives no file numbers**, as some network disks do (Task 1). A file is told by its path, as before, and no two are taken for one.
4. **What python calls a module and is none** (Task 2): `sys.modules` may hold `None`, any object, or one that loads something as soon as it is looked at.
5. **A template that names a file it does not take** (Task 2): `ignore missing`, or an `include` in a branch that is not rendered. It is not read.
6. **A project of thousands of components** (Task 6). The refusal is asked for each file the run writes.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/paths.py` | `Files`: files told by what they are on the disk | 1 |
| `src/ddd/backends/base.py` | the record tells files by it; the loader that notes the templates it opens; a run takes away no file it read | 1, 2, 4 |
| `src/ddd/plugins.py` | the files python imported modules from | 2 |
| `src/ddd/cli.py` | what a run read, the refusal, and every command asking it; the note of a file left in place | 3, 4 |
| `tests/test_paths.py`, `tests/test_generation.py`, `tests/test_backends.py`, `tests/test_plugins.py`, `tests/test_cli.py` | the tests | 1 to 4 |
| `SPEC.md`, `docs/`, `CHANGELOG.md` | what a user reads | 5 |

## Interfaces Between Tasks

```python
# ddd.paths, Task 1
class Files:
    def __init__(self, paths: Iterable[Path] = ()) -> None: ...
    def find(self, path: Path) -> Path | None:
        # path, resolved, as one of these files is spelled; None where it is none of them

# ddd.backends.base, Task 2
@contextmanager
def templates_opened(into: list[Path]) -> Iterator[None]:
    # keep in `into` every file that an environment of make_environment opens, while the block lasts

# ddd.plugins, Task 2
def imported_files() -> list[Path]:
    # the file of every module imported into this process

# ddd.backends.base, Task 4
class Manifest:
    read: Files = field(default_factory=Files)
        # the files the run read, none of which it takes back

# ddd.cli, Task 3
def _files_read(*read: Path) -> Files
    # what a command knows it read, each resolved, and the file of every module python holds; an
    # archive on python's path by a relative path, from where the run started as well
def _refuse_a_file_read(path: Path, option: str, reads: Files, *, advice: str = ..., typed: Path | None = None) -> None
```

The sentence stays what it is, and names the file as well where it goes by another name than the path that leads to it:

```text
ddd: --renames would write over 'plug.py', which this run reads; give it a file of its own
ddd: -o would write over 'pump.ddd.json', which this run reads as 'Pump.ddd.json'; give it a file of its own
```

And the note of a file left in place:

```text
note: 't/defs.h' is a file this run read: it is left in place, and no longer recorded
```

---

### Task 1: A file told by what it is on the disk

- [ ] **Step 1: The failing tests** of `Files`, in `tests/test_paths.py`: a path it was given is found, and as itself; a hard link of one is found as the one it was given, the first where two of them are one file; a path that is not there, one that cannot be looked at (a NUL byte), another file and a directory are not; where the system gives a file number of 0, only what is spelled alike is. None of its files is looked at before a path that is there and is none of their spellings is asked for, and then once.
- [ ] **Step 2: `Files`** in `ddd.paths`, and `Manifest.stale` weighs what the run writes by it. The tests of the record stay as they are.
- [ ] **Step 3: Commit.**

### Task 2: What is opened behind the command line

- [ ] **Step 1: The failing tests** of `templates_opened`: over a directory with one template that imports, includes and extends others, by a name with a folder, with a leading slash and through a linked folder, the files are those and no other; a name that `ignore missing` misses, a branch not rendered and a file nobody names are not among them; a directory spelled through `..` after a link gives the file that was opened; nothing is kept outside the block.
- [ ] **Step 2: The loader** of `make_environment`.
- [ ] **Step 3: The failing tests** of `imported_files`: the file of a plugin and of a module it imports, one imported in a hook; `sys.modules` holding `None`, an object that has no `__dict__`, one that raises when it is looked at, and a module whose `__file__` is `None` or no text: they are passed over, and none is loaded by being looked at.
- [ ] **Step 4: `imported_files`.** Commit.

### Task 3: Every command asks

- [ ] **Step 1: The failing tests**, each by the whole message, the exit code and the bytes of the file: `ddd compare --plugin`, `ddd schema` of one kind and of `all`, onto the plugin; `ddd dump`, `ddd compare`, `ddd schema`, an artefact and a `--dictionary` of `ddd generate` onto a module that a plugin imports, one named by its path, one as a module of a package; an artefact and a `--dictionary` onto a file that a template imports, of another ending, in the template directory and behind a linked folder, on a dry run too; each command onto a second name of what it read, through a folder that is not there as well. The controls: a file of the template directory that no template takes, a module that nothing imported, a second run into its own template directory.
- [ ] **Step 2: `_files_read` and `_refuse_a_file_read`**, asked by `generate`, `dump`, `compare`, `schema`, `build-info` and `from-elf`. `ddd schema all` asks for each of its files before it writes the first.
- [ ] **Step 3:** with Task 5, whose words say what this does.

### Task 4: And takes none away

- [ ] **Step 1: The failing tests:** a recorded file that the run no longer writes and has read, a helper of a template and a module a plugin imports, is left in place, reported `kept` and named in the note, on a dry run too, and the record no longer names it, so that the next run leaves it as well; one that the run did not read is removed as before.
- [ ] **Step 2: `Manifest.read`**, and the note. Commit.

### Task 5: The words

- [ ] **Step 1: The specification**, sections 5 and 7: what a run read, that none of it is written over or taken away, how a file is told, and what DDD does not see. Each sentence with its pin, changed first.
- [ ] **Step 2: The pages** on the command line, the generated files, the templates and the plugins, and the changelog, whose entry on this rule is not released yet. Commit, with Task 3.

### Task 6: Verification

- [ ] **Step 1: A judge that does not know the rule**: a run watched for the files it opens or runs as code (`sys.addaudithook`), over generated worlds of descriptions, plugins, templates and links, and asked again with its output at every file of the world. At one it read it refuses and changes nothing, at another it writes.
- [ ] **Step 2: Disks**: a tmpfs mounted with `casefold`, hard links, linked folders, for each command.
- [ ] **Step 3: Time**: a project of some thousand components, generated twice, before and after.
- [ ] **Step 4: Each new branch ablated**: a test dies.
- [ ] **Step 5: One independent reviewer** over the branch, given the specification and not this plan's conclusions; and again over what its findings changed.
- [ ] **Step 6: The gate**, whole.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **A hard link counts as the file it is a second name of**, though the writer, which makes a new file and renames it into place, would leave the other name as it was. The record of an output directory reads the two alike, `ddd schema -o` writes into the file that is there, and to tell a hard link from another spelling of one name takes a look through the directory of each. Cost: a template with nothing to fill in, which a tool that links equal files (`hardlink`) made one with the file it was rendered to, is refused where it went through before; the message names both, and deleting the rendered one ends it, which the page on the command line says.
2. **A module is read whatever imported it, and though DDD wrote it**, as is a file that a template takes out of the output directory. Cost: a plugin that imports a module it writes itself, to go on from its last run, is refused; it reads that file by itself, or as json.
3. **What a plugin opens or runs by itself is not seen.** Python can report every file that is opened or run (`sys.addaudithook`), and that was left out: it cannot be taken off again, and it would refuse a plugin that reads its last output to keep what was edited in it, which is a good reason to read it. So DDD knows the code whose file `sys.modules` names when the run writes: not that of a module whose import failed, nor what a plugin ran without entering it there, nor a module that put something else in its place or calls another file its own. Cost: such a file, or a table that a plugin reads, can still be written over, and is taken back where an earlier run of DDD wrote it. Nobody is known to write a plugin that does one of the last two; the file of one that does is lost even where `--plugin` names it. The specification and the pages say so, and the page on plugins says how a helper loaded by its path is entered.
4. **Every `*.jinja2` under the template directory stays refused**, whether or not the run opened it, but for one behind a symbolic link to a directory that no template took, and every `.py` file of a package that the project names as its plugin. Cost: none known, it is what holds today.
5. **A file the run read is the project's from then on**: the run leaves it and records it no longer, as it does one that was edited. Cost: a header that a template takes for one run, and no longer for the next, stays for good, and only the note of the first run names it.
6. **The names DDD keeps for itself are not asked for**: a file of the project named as the stage of an output, `<target>.ddd-staging`, or as the manifest of the output directory, is lost though the run read it. The specification calls these names that only DDD gives a file. Cost: it is lost unsaid; the specification and the page say now that a project keeps none of its files under them.

## Left open

- **A module that a plugin imports is in no list of `ddd sources`**, so a build does not run again when it changes. The specification says which files the list holds, and these are not among them. And a plugin out of an archive is listed by a path into the archive, which is no file, and a package out of one not at all.
- **`ddd generate --dictionary` tells an artefact of its own run by its spelling alone**, so that on a disk that does not tell case apart `-o gen --dictionary gen/p.A2L` leaves the dictionary in the place of `gen/P.a2l`, at exit code 0, from the second run on. That is an output over another output rather than over a file that was read, it was so before, and a first run, where neither is there yet, needs an answer of its own.
- **A `--dictionary` named as the stage of an artefact**, `gen/P.a2l.ddd-staging`, is reported written and is not there when the run ends, at exit code 0: the run puts it in place, and then takes it away as what a run killed before it was done had left there. The name of the manifest is refused, and this one is not. It was so before as well.
- **An overlay file system gives one file two numbers** where the file comes from a lower layer and got its second name afterwards. Such a hard link is not told, and `ddd schema -o` writes into the file through it.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | b37952f2 | `master` after [the plan before this one](2026-12-26-address-of-another.md), whose gate is in it: 15941 passed, 100 % |
| 1 | f60639b5 | `Files`, and the record of an output directory tells files by it |
| 2 | 8ec54b36 | What jinja opens for a run, and what python imports |
| 3, 5 | 28cf7256 | Every command asks, with the specification, the pages and the changelog |
| 4 | 82d180db | A recorded file that the run read stays, and a note names it |
| review | 6fc5fe94, 43cd764f, 3369b5da, 79ab8f7d, f411a782 | An independent reviewer found three ways past the first form: the question came before the writer was imported, so that DDD's own files could be written over; a module found through a link was told by the link where the disk numbers no file; and a module out of an archive was named by a path into it. And a refusal did not name the file behind a link that has the file's own name. The rest was words: what a plugin runs unseen, the names DDD keeps, and `hardlink` |
| review | 66784272, 6edf9ce5, 28d36c66 | Its second look: an object that somebody put where python keeps how a module was loaded ended every command, an archive on a relative path was looked for in the directory a plugin had moved to, and the texts still said the rule without what DDD does not see, which is taken back as well |
| 6 | 0b3c1fdc | The checks on the last code. 79 generated projects, three commands over each, and each command again with its output at every file and folder of the project, by a path or through a link: 4,385 runs. In 265 a file was lost that the run had read, and now in none; the 3,169 that wrote without harm still write. The same on a disk that does not tell case apart, 4,428 runs: 677 before, none now, and 19 that wrote are refused, each at a file that was refused before by its own spelling, as every file of a plugin's package is. 474 runs into 79 directories took away 219 files they had just read, and now none. Of 63 mutations of the new lines one lives, the case of a name, which only Windows can tell. A project of 3,000 components takes 0.90 s of processor time to generate, 1.27 s before, and 0.82 s again, 1.18 s before. The gate: 16053 passed, 100 % |
