# A Component Compared Alone Says What It Was Not Shown

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a comparison of a component that was read without the rest of its project names what it cannot know, where it answered "can replace", and no longer calls a change what only the project can state.

**Architecture:** the analysis stays as it is, and leaves out of the dictionary what it cannot resolve. A new module, `ddd.unshown`, says what was left out and for want of what, from the files given and the dictionary they made. A side of a comparison carries that beside its dictionary, and the comparison pairs a variable that was left out by its name and its id, as it pairs any other.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages. No schema, no file of the page of `ddd gui` and no format changes.

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 4, 4.1 and 7.

## What this answers

The review of the code against the specification, made on 2026-12-25, left one question for the maintainer: what a comparison should say of a component file that is given without its project. A component file names types, sizes and axes that other files declare, and says nothing of where a table stores its number of points. Three things were wrong with the answers.

**A variable that the file alone does not resolve was passed over.** `Pump` has three outputs: `Speed`, a plain number; `Temps`, an array whose size is a constant of a shared file; `Inlet`, a structure of a shared type. This is `ddd check <new> --standalone --baseline <old>`, the check a supplier runs before handing over a new version:

| The new version of `Pump` | Given as its file: before | after | Given as a project file that lists it and the shared files: before | after |
| --- | --- | --- | --- | --- |
| the same | ok | 2 errors: `Temps` and `Inlet` cannot be compared | ok | ok |
| `Temps` is gone | **ok** | 2 errors: gone, and `Inlet` cannot be compared | a warning | an error |
| `Temps` has another datatype | **ok** | 2 errors, as in the first row | an error | an error |
| the two members of the shared type are swapped | **ok** | 2 errors, as in the first row | an error | an error |
| the shared size is 8 and not 4 | **ok** | 2 errors, as in the first row | 2 errors | 2 errors |
| `Speed` is gone, renamed or made `volatile` | an error | the same error, and the 2 | a warning | an error |

The same holds of `ddd compare` with a component file and a project: the project of a `Panel` compiled with another type, another size or another datatype "can replace" it, and DDD says now that it cannot tell.

**Where a table stores its number of points was taken for known.** A component file that does not say it is read as one that stores none. Against a project that stores them this is an error, and it stays one, because a reader that was compiled without the counts takes every value from the wrong place. The error says now what was assumed, and what to give if that is wrong. Against a project that stores none there was no word, and now there is an information.

**What the project shows for the first time was called a change.** The component `user_interface` of the demo against the demo's project had fourteen warnings, and has one, which is on the two names of the projects. The initial value, the section and the raster of an input, how the a2l shows it and which component produces it are in no component file that reads it.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/component-compared-alone`, cut from `6ac9291e`, the head of `master`.
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **The analysis finds what it found.** `ddd check`, `ddd list`, `ddd dump` and `ddd generate` without a baseline give the same findings, the same exit status and the same bytes.
- **Two whole projects, and two archived dictionaries, compare as they did.**
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, through `git commit -F`.

## Review Focus

What a user is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **A variable that needs the missing file through something else** (Task 1): a structure with a member of a type nobody gave, a curve over an axis whose size nobody gave, a type that leads back to itself.
2. **A name that several components declare** (Task 1): the producer's declaration decides, or, with no producer, any one that resolves.
3. **A variable that one side resolves and the other does not have, or does not resolve** (Task 2), and a side that is an archived dictionary.
4. **A component of the baseline that produces now what it did not** (Task 3): it did change, and every warning on it stays, whether or not it read the variable, and whatever name it goes by now.
5. **A project file that lists two components beside the shared files** (Tasks 2 and 3): a reader among them is known and is named.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/unshown.py` (new) | what the dictionary of one side does not say of its files: the variables left out, each with what it needs, the tables whose counts nobody states, and the variables nobody asks for in the a2l | 1 |
| `src/ddd/deliveries.py`, `src/ddd/cli.py`, `src/ddd/lsp/diagnostics.py` | whether a side was read alone, and what it was not shown, beside its dictionary | 2 |
| `src/ddd/compare.py` | the pairing, the two new findings, the note, and what is no change | 2, 3 |
| `src/ddd/diagnostics.py` | the two new checks and six descriptions | 2, 3 |
| `tests/test_compare_alone.py` (new) | the rule, by the commands, over files | 1, 2, 3 |
| `tests/test_compare.py`, `tests/test_compare_deliveries.py`, `tests/test_layers.py` | what an older rule said, the Compare tab, the new module's layer | 2, 3 |
| `SPEC.md`, six pages, `CHANGELOG.md`, `tests/test_documentation.py` | what a user reads, held to what a run prints | 4 |

## Interfaces Between Tasks

```python
# ddd.unshown
@dataclass(frozen=True, slots=True)
class LeftOut:
    name: str; id: str | None; kind: ObjectKind; owner: str | None
    consumers: tuple[str, ...]; local: bool
    needs: tuple[tuple[str, str], ...]      # ("constant", "N_TEMPS"); empty where no file is missing

@dataclass(frozen=True, slots=True)
class Unshown:
    left_out: tuple[LeftOut, ...] = ()
    point_counts: frozenset[str] = frozenset()   # the tables whose counts no file given states
    exports: frozenset[str] = frozenset()        # the variables no file given asks for in the a2l

def unshown(workspace: Workspace, dictionary: DataDictionary, *, alone: bool) -> Unshown

# ddd.deliveries.Resolved
alone: bool        # a component file, or anything read under --standalone
unshown: Unshown   # NOTHING for an archived dictionary; what a project read whole left out as well
```

---

### Task 1: What a run was not shown

- [ ] **Step 1: The failing tests**, through `ddd check --standalone --baseline`: a type, a size, an axis and the measurement of an axis, each missing by itself and through something else, and the declaration that decides where there are several.
- [ ] **Step 2: `ddd.unshown`.** It reads the declarations and the dictionary and asks nothing of the analysis: what is declared and not in the dictionary was left out of it, for want of the files that declare what it names, or, where none is missing, by a fault of those given.

### Task 2: A variable that cannot be compared

- [ ] **Step 1: The failing tests**: the supplier's check and `ddd compare`, a file against itself, one side resolved and the other not, a project that lacks a file as well or is at fault, gone and new, an archived dictionary on either side, renamed, a reused name, a constant that moved to a shared file, relaxed.
- [ ] **Step 2: `Resolved.alone` and `Resolved.unshown`**, given by the one place that puts a workspace and its dictionary together.
- [ ] **Step 3: `uncompared-object`**, an error, with a note on what to give. The pairing holds such a variable as any other.

### Task 3: The point counts, and what is no change

- [ ] **Step 1: The failing tests**: a table against a project that stores the counts, and against one that stores none; who can say it; each thing that only a producer states, and each that every declaration states.
- [ ] **Step 2: `uncompared-point-counts`**, an information, and the note of the error.
- [ ] **Step 3: `_producer_shown`**, which is asked by the storage, the a2l entry and the owner, and by nothing else.

### Task 4: What a user reads

- [ ] **Step 1: The pins**: both checks in the registry and the two tables, the definition, the ways out, the two transcripts over the examples.
- [ ] **Step 2: The specification, the pages and the changelog.** The comparing page gets a section of its own on a component compared alone.

### Task 5: Verification

- [ ] **Step 1: Before and after side by side**, over the cases of the table above, and over every component file and project of the examples.
- [ ] **Step 2: Each way out that a note or a page names, tried.**
- [ ] **Step 3: Faults put into the new code**, one at a time: each is noticed.
- [ ] **Step 4: One independent reviewer** over the branch, then the gate, whole.

## Rulings taken

That the point counts stay an error, that a variable that cannot be compared is an error, and which warnings go, is the maintainer's choice. The rest is this work's, each with what it costs if it is the wrong one.

1. **A project file given under `--standalone` is read alone as the component's file is.** The maintainer's answer was on a component file. The way out that the new error names is a project file that lists the component and the shared files, and until now that way lost the errors the check is for: an output that is gone, renamed, made `volatile` or put under a condition was a warning there, because no component of the small project reads it. Cost: `ddd check <project> --standalone --baseline <project>` calls these an error now, and an input that is gone or put under a condition an information, where it was an error. A project that is whole and is given with the option all the same gets errors on outputs that nobody reads, and an information on the tables whose counts it does not state.
2. **A variable that needs a missing file is an error even where both versions declare it word for word alike.** What the file declares may have changed between the two, and no word of the component shows it. Cost: a component file that needs a shared file fails even against itself, until it is given with that file, declares the type or the size itself, or the project relaxes `uncompared-object`.
3. **One that the other side does not declare at all is gone or new, as before.** That much is in the file. Where the other side declares it and does not resolve it either, a whole project that lacks a file or is at fault among them, it is `uncompared-object`, whatever the run makes of the project's own finding; and so it is where the other side is an archived dictionary, because one written under `--standalone` leaves such a variable out without a word. A constant that one side declares, and that the other lacks for a variable that cannot be compared, is told with that variable, and is neither gone nor new. Where a variable that is new, or gone, is all that names it, it is gone, or new: what is said of such a variable names no constant. Cost: against the dictionary of a whole project, an output that is new and needs a missing file is told as one that cannot be compared.
4. **A `local` variable is named as well.** What changes in it is graded as in any other, and the a2l has it. Cost: an error on a variable that no other component sees.
5. **The counts are told once for each side, and not at all between two files that both leave them open.** Neither says it, and a supplier whose customer stores the counts would read the same line at every delivery. Cost: two component files say nothing of a convention that changed between them.
6. **What only a producer states is no change where the baseline is read alone and a component that it does not list produces the variable now.** That is known only where each component the baseline does list is still there by its name, however the candidate was read: one that is not may be the producer, renamed. One of them that produces the variable now did not before, whether or not it read it, and what it states is told. Cost: a project that takes the component in under a name of its own, or without a component that was handed over beside it, has the warnings still.
7. **The condition of an input is its reader's own only where one component reads it on each side.** The dictionary holds one condition for a variable and does not say whose it is. The reader is named where it is the same one. Cost: with two readers listed, a condition that one of them changed is graded as the variable's.
8. **An archived dictionary counts as one of a whole project**, since it has no mark of how it was made. Cost: see the first point of *Left open*.
9. **That an input goes out of the a2l is told where the component asked for it there.** The maintainer's answer was on the a2l entry as a whole. The format and the name shown are the producer's alone, but any component may ask for the entry (`export: true`), and one is enough: that the project takes it out is a change of what the component was compiled for. That the a2l carries it now is none, whoever asked. The entry of a structure's member is stated by its type, which both sides hold, and is compared too. Cost: a warning that the approved text would have dropped.
10. **The way out is one command, `ddd check --standalone --baseline`, on both questions**: with the component's next version, and with a project that takes the component in. It reads an archived dictionary for its baseline alone, so in place of an archived candidate a project file is asked for as well. The archived dictionary of the project the component was compiled in was named here first, and it asks more: a project that lacks another component of the old one fails against it. Cost: the option holds back nine checks that need every component, so a plain `ddd check` of the project stays beside it.

## Left open

- **A dictionary written by `ddd dump --standalone`** says neither how it was read nor which variables it leaves out, and the command does not say it either. Two of them that lack the same variable compare without a word. The specification puts the mark off, because it changes the format.
- **Two whole projects, one of which relaxes `unknown-type` or `unknown-constant`.** What it leaves out of its dictionary for that is told as gone or new where the other project holds it, and is passed over where neither does. The run says of the candidate that it is incomplete (`incomplete-project`), and nothing of the baseline. A comparison of two projects stays as it was here.
- **A component file against a project** still has an information for every object and every constant that only the project has, and the warning that the two have different names.
- **Two component files are compared without what only a project names**: the event and the cycle of a raster, and a plugin's blocks. The page says so, and the run does not.
- **A plugin's comparison hook is not told what was left out.** The hook of the example plugin calls a key gone whose variable the candidate declares and did not resolve.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 6ac9291e | [the plan on one warning for each variable](2026-12-31-one-mismatch-per-variable.md) is the last merged, and its gate is in it: 17088 passed, 100 % |
| 1 to 4 | the first commit | the rule, the pages and the changelog. `tests/test_compare_alone.py` has 152 cases: 118 fail on the code before, given the new names alone, and each of the 34 that pass there fails under a fault put into the code. 25 cases of the comparison's other tests and twelve of the texts are new or expect another answer: all fail on the code or the texts before. One more holds the order in which constants gone and new are told, which no test did |
| 5, before and after | in the plan's commit | The table above, and the same cases with release 0.11.0. All 20 component files and 9 projects of the examples, each compared with itself, and each component with the projects around it: of 59 pairs 43 are as before, and the rest differ as the rulings say. Three of the component files need a shared file and fail against themselves now: `monitoring` and `sensing` of the structures, and `pump` of the vocabulary |
| 5, ways out | in the plan's commit | Each was tried: a project file for each side, the project that takes the component in against such a file, the type and the size declared in the component, the axis declared as an input, and `point_counts` in a project file. Then each note that 1,789 generated pairs of deliveries get, over the forms a side can be given in, was followed to the letter, some 82,000 times: the finding it stands beside is gone each time, and the counts are told where they do differ |
| 5, at random | in the plan's commit | 11,952 components with their next versions, generated with the types, sizes and axes they share, and held to 21 relations that use nothing of the new code, such as: a file names against itself exactly the variables that are missing from its own dictionary and present in that of the small project, and every other variable is graded word for word as the small project grades it. None is broken. On `master` 14 of them are, for 195 of 197 components, and each of the 21 but two breaks there or under a fault put into the code: those two state what this work does not touch. For 4,479, all that is to stay as it was is byte for byte the same as before: check, list and dump, whole projects and archived dictionaries |
| 5, faults | in the plan's commit | 159 faults put into the code, one at a time, and a test notices each. So it does of each condition of the changed code forced true, forced false, or short of one of its parts: 209 |
| review | in both commits | One independent reviewer over the first form, with 5,500 generated pairs of deliveries and 222 faults of their own: ready with fixes, 13 findings. Two were wrong answers against a whole project: a variable that the project declares and does not resolve was told as gone, and a change of the a2l entry that the component's own file shows was passed over. Two notes led to a command that answers another question, and eleven faults were noticed by no test. All is mended but what two component files leave unsaid and a plugin's hook, which are in *Left open*. The same reviewer looked again at what it had become: ready with fixes, nine findings more. Two were wrong answers: a constant that was gone was told nowhere where a new variable alone named it, and a variable that another component of the baseline produces now was passed over (rulings 3 and 6). Two notes asked for what the command does not take, or led to the archived dictionary again. The rest were sentences that do not always hold, and a test that was wanting. All is mended. The faults put in again after it showed four that no test noticed any more, or not yet, and each has its test |
| gate | in both | On each of the two commits: 17263 passed, 100 % of 21901 statements and 6602 branches, ruff, mypy and Sphinx clean |
