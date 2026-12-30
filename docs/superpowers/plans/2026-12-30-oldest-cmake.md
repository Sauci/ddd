# The Module Tested With the Oldest CMake It Takes

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** ci fails a change of `cmake/Ddd.cmake` that an old CMake refuses, or takes otherwise than the newest one, before a user with that CMake finds out.

**Architecture:** the module has two floors, 3.20 for a call that is given a `PROJECT` and 3.30 for one that collects the components of an image. A job of `ci.yml`, `cmake`, installs the first release of each that comes as a wheel, on Linux and on Windows, and runs `tests/test_cmake.py` with it. A marker tells the tests that take 3.30 from the others, and the older one leaves these out. A test holds the job's releases and the module's floors to each other. What the job shows broken is mended with it: on Windows an old CMake follows no link, so the tool resolves the two paths that decide whether a file may be written over, on every system. The tests give each CMake a console of its own on Windows, as a user's is, since that of a runner hides what is read in another encoding than it was written in.

**Tech Stack:** GitHub Actions, the `cmake` wheels of PyPI, CMake, pytest. No file of `src/` changes.

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 3.6 and 7.1.

## What this answers

A proposal of [the plan on a vendor's default header](2026-12-28-cmake-system-include-directories.md), whose *Left open* has it. ci installs the newest CMake alone. While that plan was carried out, one line of the module took four forms of an expression in one replacement:

```cmake
string(REGEX REPLACE "^(0:.*|IF:0,[^,]*,(.*)|IF:1,([^,]*),.*|[^:]*:(.*))$" "\\2\\3\\4" held "${held}")
```

Before 4.1 CMake refuses a replacement that names a group which matched nothing. So with 3.31 every configure stopped, of a project that has nothing of what the line is for as well, and every test passed, since they ran with 4.4. Put back into the module, the line fails 475 of the 598 tests that `tests/test_cmake.py` had with 3.31.7, and none with 4.5.1.

| Case | Before | After |
| --- | --- | --- |
| a line that CMake refuses before 4.1, wherever it stands in the module | every job passes | the two legs of 3.30.0 fail |
| a line that takes more than 3.20, on the way of a call that is given a `PROJECT` | every job passes | the two legs of 3.20.2 fail |
| a floor raised in the module and not in ci, or in ci and not in the module | nothing says so | a test names the two |
| on Windows, a collected description that a build was given with `PROJECT`, in a directory reached by a link, with CMake 3.30 or 3.31 | the configure that collects it writes over it, and over what somebody changed in it | the configure stops, as it does everywhere else |
| the same in a directory on a drive that `subst` makes, with any CMake | written over | the configure stops |
| on Windows, a line that reads what the tool says in the code page of the console, and not in UTF-8 | every job passes, the console of a runner being in UTF-8 | the legs on Windows fail |
| on Windows, a refusal of `ddd schema` or `ddd build-info` that names `Müller`, in a console that is not in UTF-8, unless the project asks for the policies of CMake 3.31 | the module passes it on with two other characters in the place of the `ü` | as the tool wrote it |
| on Windows, a package's include directory that one target names by its path and another through a link, with CMake 3.30 or 3.31, or on such a drive, with any | two directories to the module, which lists the package's last and does not say that it could not tell | the same, and the build page and the specification say so, and what to do |

The two floors, tried with the module and the tests of `0345095f`, their listings lowered to 3.20 for the older one:

| CMake | Linux | Windows |
| --- | --- | --- |
| 3.20.2 | 94 of 598 pass; the others are refused by the module as too old, but for one that looked into a file of Ninja's | the same 94 |
| 3.30.0 | 598 of 598 | 596; the two others are the two cases of a link in the table above |

Which release follows a link on Windows, a junction or a symbolic link, in `file(REAL_PATH)` and `get_filename_component(... REALPATH)`: none of the 24 tried from 3.20.2 to 3.31.10, and each of the 7 from 4.0.0 to 4.5.2. No release note says it. On Linux each of the 31 does. A drive that stands for a directory none follows, where python's `resolve()` does.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `ci/oldest-cmake`, cut from `0345095f`, the merge of [#119](https://github.com/Sauci/ddd/pull/119).
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **Nothing in the suite skips**, and no test expects to fail. What a CMake is too old for is left out by the run that has it, and by no test.
- **Every test runs with the newest CMake**, marked or not: the job `test` gives pytest no argument, as before.
- **A user's call says what it says today**, but for what was wrong: on Windows, letters outside ASCII in what the tool says; and a configure where nothing tells whether a file may be written over, which stops (Tasks 3 and 4).
- **No old CMake is downloaded to a developer's machine for this.** What ci has to show is shown on its runners.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

What is likely to go wrong and that no wording of the request names. Each is pinned in the task that owns it.

1. **A test that takes 3.30 and that nobody marked** (Task 2). It fails with 3.20.2, refused by the module; it is never left out in silence.
2. **A test marked that need not be** (Task 2). It is lost to the older CMake. Each keyword of a call given a `PROJECT`, and each refusal of one, has a test without the mark.
3. **A run that says 3.20.2 and has another CMake** (Task 2). A test holds the program that the tests call to the release that pip installed.
4. **A file in the way whose record was written before its directory became a link** (Task 3). Both paths are resolved now, and not the one of the call alone.
5. **A record beside a description that names another file, one that is gone, or none** (Task 3). It says nothing of this one, and the configure goes on.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `.github/workflows/ci.yml` | the job `cmake`, which `dev-build` waits for, and Publish with it | 1 |
| `pyproject.toml`, `requirements-dev.txt` | the marker `needs_cmake_3_30`; what the job installs in place of the newest | 1, 2 |
| `tests/test_documentation.py` | the job held to the module's floors, to the systems of `test` and to the marker; the pages' pins | 1, 3, 5 |
| `tests/test_cmake.py` | the marks; the keywords of a call given a `PROJECT`; the two refusals of a CMake that is too old; the tests on links and drives; the console of each cmake | 2, 3, 4 |
| `tests/conftest.py` | `directory_drive`, a drive that stands for a directory, beside `directory_link` | 3 |
| `cmake/Ddd.cmake` | `_ddd_resolve_as_the_tool`; the encoding of what the tool says | 3, 4 |
| `docs/developer_documentation.rst`, `docs/build_integration.rst`, `SPEC.md`, `CHANGELOG.md` | what a developer and a user read | 5 |

## Interfaces Between Tasks

```yaml
# ci.yml, Task 1: four legs, on python 3.12
os: [ubuntu-latest, windows-latest]
cmake: ["3.20.2", "3.30.0"]
- run: pip install -e ".[dev]"
- run: pip install cmake==${{ matrix.cmake }}
- run: pytest tests/test_cmake.py --no-cov ${{ matrix.options }}   # -m "not needs_cmake_3_30" for 3.20.2
```

```python
# tests/test_cmake.py, Task 2
@pytest.mark.needs_cmake_3_30   # on a class, a test or a parameter: it registers a component, or has the module collect
```

```cmake
# Ddd.cmake, Task 3: `path` as `ddd build-info` spells it in a record; fatal where the tool fails
function(_ddd_resolve_as_the_tool variable path)
```

---

### Task 1: The job

- [ ] **Step 1: The failing tests**, in `tests/test_documentation.py`: the releases that the job lists are the floors that the module refuses a CMake below, in order, and its systems are those of `test`; the older one is given `-m "not needs_cmake_3_30"` and the other nothing; the three commands of the job, whole; each line of a workflow that names pytest; the job's limit; what a release waits for and `dev-build`.
- [ ] **Step 2: Run them.** Each fails for want of the job.
- [ ] **Step 3: The job**, with the marker registered. `--no-cov`, since the coverage gate is on the whole suite. Commit with Task 2.

### Task 2: The tests told apart by the CMake they take

- [ ] **Step 1: What takes 3.30**, found by running: the whole file with 3.20.2 on ci's runners, every listing lowered to 3.20. Whatever the module refuses there is marked, by its class where all of it does.
- [ ] **Step 2: What 3.20 is left to run.** The keywords of `ddd_generate` were tested in the collected mode for the most part. `TestTheKeywordsOfACallGivenAProject` gives each its test with a `PROJECT`: the byte order and the fragment before the link and after it, `LINK_LIBRARIES`, `DEPENDS`. `TestACallThatIsRefused` has the refusals that no test reached with any CMake, ten of them on the way of such a call and four of a registration, and those that a marked test alone did. Those of a keyword without a value, and of a project that enables no C, are told in both modes.
- [ ] **Step 3: `TestTheOldestCMake`**: the module included by 3.19.8 says that it needs 3.20, and a call that registers or collects says with 3.29.9 that it needs 3.30. The two are played, by `CMAKE_VERSION`, so that every run has them.
- [ ] **Step 4: The run is of the CMake it says**: the version that the program prints is that of the wheel that is installed.
- [ ] **Step 5: Faults put into the module**, one at a time, on the way of a call given a `PROJECT`, and a command that the older CMake does not have in front of each place where such a call can stop: each is noticed by an unmarked test. And each refusal of the module made a warning, and then a note: each is noticed. `stopped()` answers with the error that a configure stopped on and nothing said before it, since a call whose refusal only warns goes on, and may stop on something else a step later. Commit.

### Task 3: What a path leads to on Windows

- [ ] **Step 1: The failing tests**, in `tests/test_cmake.py`: a collected description that a build was given is kept where its directory is on a drive that stands for one, and where the call spells it in another case, on a disk that takes the two for one file; a record that names the same file in another directory, one that is gone, or none, says nothing of this one; and where the tool cannot tell, the configure stops. Of the include directories: what comes of a link and of a drive, per system and release.
- [ ] **Step 2: Run them on Windows runners** with 3.30.0, 3.31.10, 4.0.0 and 4.5.2. The drive fails with each, and the link of the test that is there already with the first two.
- [ ] **Step 3: `_ddd_resolve_as_the_tool`**, for the path in the record and for the one of the call. `file(REAL_PATH)` and the lowering of both for Windows go.
- [ ] **Step 4: Run them there again**, and the whole file here. Commit.

### Task 4: The words of the tool

- [ ] **Step 1: A console as a user has it**, in `tests/test_cmake.py`: `CREATE_NO_WINDOW` gives each cmake one of its own, in the code page of the system. The test of a checkout under `Müller-project` was there to hold that the listing is read as UTF-8. With that taken out of the module it passed on a runner, and fails so.
- [ ] **Step 2: The failing tests**: `ddd schema` and `ddd build-info`, each with something it refuses in a directory of that name; the module names the directory as the tool did. And a program that answers `--version` with such a letter, which the module warns of.
- [ ] **Step 3: `ENCODING UTF-8`** for the three, as for the listing. Run the tests on Windows runners with the encodings and without them. Commit.

### Task 5: What is read

- [ ] **Step 1: The pins**, changed first.
- [ ] **Step 2: The developer page**, on the job, the marker, the same run on a PC and what a release waits for; the build page and section 7.1, on what counts as one directory; the changelog. Commit.

### Task 6: Verification

- [ ] **Step 1: The job as the branch has it**, on ci's runners, four legs.
- [ ] **Step 2: The whole of `tests/test_cmake.py`** here with 4.4.3, 3.31.7, 4.5.1 and 3.25.2.
- [ ] **Step 3: Each fault of Task 2 again**, on the last code, and the line at the head of this plan.
- [ ] **Step 4: One independent reviewer** over the branch.
- [ ] **Step 5: The gate**, whole.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **Two releases, each the first of its floor that comes as a wheel**, 3.20.2 and 3.30.0, and none between them and the newest. Cost: a line that a release between two that are run refuses alone is not seen. None such is known.
2. **On Windows as well as on Linux.** It takes up to twice the time there, and it is where the one difference was. Cost: two runners more in each run, for some 20 minutes and 8, beside legs of the suite that take 43. With the four of the job a run has 17 jobs at once, up from 13, and GitHub runs 20 at a time for a free account: two runs at once wait more for each other.
3. **The whole file with 3.30.0**, and not a part of it: the line at the head of this plan fails four tests of five, and the difference on Windows two of 598. Cost: the time above.
4. **A marker, and not a skip.** A test that skips reports success without having run, and nothing in this suite does. Cost: whoever writes a test that takes 3.30 and forgets the mark learns it from ci.
5. **The tool resolves the path of a file in the way**, and the module does not walk along its links by itself. `IS_SYMLINK` and `file(READ_SYMLINK)` do tell of a link on Windows in every release, so 25 lines of CMake get where `resolve()` gets, but for a drive that stands for a directory, which nothing in CMake tells of. The record has its path from the tool in any case. Where the tool fails, the configure stops: the file may be the one that was given. Cost: two runs of `ddd`, of 0.2 seconds each here, at a configure that finds a collected description with the record of a build that was given one beside it, which is refused or done once.
6. **An include directory is not resolved so**: there are hundreds, and a run of the tool for each at every configure would cost more than the case is worth, which takes a package named in two ways, a header of one name in the package and in the project, Windows, and an old CMake or a drive. Cost: the module takes one directory for two there, in silence, and the pages say so.
7. **A checkout under a directory whose name has a letter outside ASCII is not built with 3.20 on Windows**, by the test that builds one everywhere else. No project does there, with DDD or without: that CMake writes what Ninja has to run in the code page of the system, and Ninja reads it as UTF-8. 3.21 is the first that writes UTF-8, and under `mingw32-make` no release builds there, 4.5.2 included. The test looks at what the module read, in the file that CMake writes for Ninja, as it does everywhere. Cost: none known.
8. **The encoding of three more runs of the tool is mended here**, though no old CMake is needed to see it: it is the test of the first of its kind that could not fail on a runner, and it was found by asking why. Cost: a commit more to read.

## Left open

- **The releases in between.** 3.31, 4.0 and the others up to the newest are not run. The first and the last are, and [ruling 1](#rulings-taken) says what that leaves out.
- **A disk that takes two cases of a name for one file, on macOS.** python's `resolve()` keeps the case that it was given there, so a call that spells the directory in another case than the record is not known for the same. It was not before either, and macOS is not among the systems that DDD is tested on.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 0345095f | `master` after [the plan before this one](2026-12-29-compare-tab-verdict.md), whose gate is in it: 16484 passed, 100 % |
| 3 | 90bc480d | `_ddd_resolve_as_the_tool`, and `directory_drive` for the tests. On Windows runners, before it, the test on a drive failed with 3.30.0, 3.31.10, 4.0.0 and 4.5.2, and the one on a link, which was there already, with the first two. After it both pass with all four. Six tests in the place of one parameter |
| 4 | 378e73b7 | The three encodings, and the console. With each `ENCODING UTF-8` taken out of the module, the tests of what the tool says with a letter outside ASCII fail on Windows runners, all five with 3.30.0 and 3.31.10, and with 3.20.2 the four that it runs. In the console of the runner itself the one of them that was there passed |
| 1, 2, 5 | 08342c12 | The job, the marker on 495 of the 640 tests, the keywords and the refusals of a call given a `PROJECT`, the pages. 598 tests before the branch, so 42 more, and 4 more on the pages |
| review | in the three | The first look of an independent reviewer found eight things. The older CMake ran neither `NO_A2L`, `NO_DICTIONARY` nor `NO_PROPAGATE_HEADERS`, nor most of what stops a call: a trace then showed sixteen refusals that no test ran with any CMake. Where the tool failed for a moment the file was written over, so the configure stops there now. The others were a test marked for nothing, one that failed where the environment asks for `compile_commands.json`, a file that could not be collected where no wheel brings cmake, and words |
| review | in the three | The second look found nothing critical and nothing important, and six small things: a commit that did not stand alone on Windows, the run of `ddd --version`, which passed on what it read in the console's code page as well, words of this plan, and that a test which looks for what a refusal says is content with one that only warns. To see how many do, each of the 37 refusals was made a warning, and then a note: no test noticed 23 of the 74 changes, and four of the tests that let one pass are older than this branch. `stopped()` closes it |
| 6 | the last code | The job as the branch has it, on GitHub's runners: with 3.20.2 145 tests pass on Linux (3 minutes) and on Windows (8), with 3.30.0 all 640 on both (11 and 21); so do they on Windows with the newest, 4.5.2 (27). Here 640 pass with 3.31.7, 4.4.3 and 4.5.1, and the 145 with 3.25.2. The thirteen faults of Task 2 are each noticed by an unmarked test with 3.25.2, and nine in the function of Task 3 with 3.31.7. Each of the 37 refusals made a warning, and then a note, is noticed with 3.31.7. With 3.25.2 so is each of the 31 that an unmarked test reaches, and a newer command in front of it too. The line at the head of this plan fails 483 of the 640 with 3.31.7, none with 4.5.1. The gate: 16530 passed, 100 % of lines and branches; ruff, mypy and Sphinx clean; each commit alone as well |
