# Two Faults of the CMake Module

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a project may call an option as it likes, and a build notices a new description that an `includes` entry finds above the checkout or behind a link. A third was to be mended with them, the order of a unit test's headers, and is described in place of that (ruling 2).

**Architecture:** a property that may not be set is read by a function of the module, which leaves its variable empty where `get_property()` takes it away. The glob that watches an `includes` entry starts where the entry has gone up to, and one with `**` gets a second, at the directories before the `**`.

**Tech Stack:** CMake 3.20 to 4.5, 3.30 where components are collected; pytest with the 100 % line and branch gate. No code of the tool changes.

**Spec:** [`SPEC.md`](../../../SPEC.md) section 7.1. One of its sentences says now what is not watched (ruling 3). What it says of the order of a unit test's headers stays.

## What this answers

| A project | Before | After |
| --- | --- | --- |
| has `option(images "..." ON)` | the configure stops: `get_property could not find TARGET ON` | as with any other name |
| is in `checkout [v2]`, and includes `../shared/*.ddd.json`, where a new description comes | `ninja: no work to do.` | the description is taken in |
| includes `parts/*/**/*.ddd.json`, where `parts/linked` is a link and a description comes behind it | `ninja: no work to do.` | the description is taken in |
| gives its product a `PROJECT`, and has a unit test of one of its components, where a vendor's package has a default of the project's `cfg.h` | the test may reserve 4 bytes for a variable that the component fills with 64, and nothing says so | the same; the build page says so, and names the line that mends it |

The first came after release 0.11.0, which configures such a project. The watch of the entries came after it too, and had the next two from the start. The last is in that release.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/cmake-option-names`, cut from `b0a7898a`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **Each release of CMake that is at hand runs the tests of the module**, as one line may stop every configure with an older one while all tests pass here.

## Tasks

- [x] **The tests**, in `tests/test_cmake.py`: every word of the module as an option of a project, in three shapes, against the whole of what a configure leaves for the build; the rule for what a property is read into; the two exemptions that the older test of the order had; and the ways in which a file went unnoticed.
- [x] **`cmake/Ddd.cmake`**: `_ddd_get_property()` and the places that use it, two lists in quotes, and `_ddd_watch_includes()`.
- [x] **The specification, the build page and the changelog**, whose entry on the watch of the wildcards gets a clause. The first fault is in no release, and needs none.
- [x] **The order of a unit test's headers**: tried twice and taken out again. The page names the line with which a project chooses, and a test holds that it does.
- [x] **The comparisons** of the progress log, two independent reviewers, and the gate.

## Rulings taken

1. **A function, and not a rule for the names.** What is read from a property into `its_` or `is_` something stays so, as no project has an option of such a name. The others, more than seventy, would all need another name. Cost: a function more. A configure of 300 components takes about 0.2 seconds more for it, on 2.
2. **The headers of a unit test stay in the order of the registrations where the product is given a `PROJECT`.** What is generated for the test then finds the header that is registered first, and the component under test finds the one that it links, which may be another. Nothing tells the module which component reads the header, so each order is a guess, and a wrong one is silent. Two were tried. With the packages last of everything, as in a single image, a test went wrong that was right: its component links the package alone, and a fake has a header of that name. With what each component searches first that both link, one went wrong as well: a driver links the package and never reads the header, and is registered before the component that reads the project's. The page now names the line that has the right one found, `target_include_directories(<stem>_ddd_headers BEFORE INTERFACE ...)`. Cost: a project that does not know of it is told by nobody, as before. Whether the packages are to come last there all the same is the maintainer's to say.
3. **A second glob for an entry with `**`, beside the one that it has.** That one starts at the directory before the first wildcard and goes through no link. The new one starts at the directories before the `**`, whose wildcards lead through links. It could not take the place of the first: CMake reads `[^a]` otherwise than the tool, and finds no `.` behind a wildcard, and such files were noticed. To follow every link instead would make CMake warn at every build of one that leads back up. Cost: where a wildcard stands before the `**`, each build scans the tree twice.

## Left open

- **A file that is found through a link below a `**`** is noticed by the next configure alone, as before: in `parts/**/vendor/*.ddd.json`, where `vendor` is a link. Both texts say so now.
- **A `.` or a `..` behind a wildcard**, as in `parts/*/../*.ddd.json`, is found by no glob of CMake's, as before; the specification says so now. Nor is one found behind a name, as in `parts/../shared/*.ddd.json`, where the folder of the checkout has a bracket in its name.
- **The header that a unit test finds beside a product with a `PROJECT`**, as ruling 2 says.
- **An option called `its_` or `is_` something, or `arg_` something**, the names of the arguments of a call, still changes what the module does.

Two more were seen in the module and are not touched: on Windows it asks whether the target is Windows, where it means the machine, before it turns the `\` of an entry into a `/`, which counts for a project that is compiled for another system; and in a build inside the source tree `ddd-resolved.json` is written where a file of that name may stand.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | b0a7898a | the merge of [the plan before this one](2027-01-01-several-values-of-one-text.md), whose gate is in it: 17759 passed, 100 % |
| the change | the first commit | 12 cases more. 8 of them fail with the module before, each for its own reason, and so does the older one that holds more now. The other 4 hold what was right already. Of 14 parts taken out of the change one at a time, each is noticed by a test |
| names | in the first commit | all words of the module as options, some 1,200, without those in `its_` and `is_`: at once in seven shapes of a project, and one at a time in an eighth, a product with a `PROJECT` and its unit test. Nothing differs in what a configure leaves for the build |
| watch | in the first commit | 2,000 random trees with `includes`, held to what the tool finds: 87 had a file that nothing watched, and 40 have one now, each through a link below a `**` or by a `.` or a `..` behind a wildcard. Nothing goes unwatched that was watched |
| the order that was tried | not in a commit | the packages last of everything mended 37 of 51 random unit tests that were wrong, and a reviewer wrote one by hand that it made wrong. What each component searches first mended 17 of 27, and the second reviewer wrote several that it made wrong, in layouts that the random projects had not. With both taken out, 400 random projects, 220 of them built, come out as with the module before, line for line. And with the line that the page names, what is generated finds the header of the components under test in all of 160 random projects, and in 100 without it |
| other releases | in the first commit | all 652 tests of the module pass with 3.31.7, 4.4.3 and 4.5.1, and with 3.25.2 the 154 that take no newer one. On GitHub's runners those of the names and of the watch passed on Linux and on Windows with 3.20.2, 3.30.0 and the newest, while the second order was still in the module |
| gate | each commit | 17771 passed, 100 % of 22131 statements and 6678 branches, ruff, mypy and Sphinx clean |
| review | both commits | two independent reviewers, one after the other. The first found that an entry with `**` was watched less than before, which the second glob mends, and a unit test that the first order broke. The second found unit tests that the second order broke, and that the specification did not name the `..` behind a wildcard. Every case was built again here before it was believed |
