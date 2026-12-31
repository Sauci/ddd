# One Warning for a Variable the Image Holds Otherwise

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `ddd generate a2l --image` gives one `elf-mismatch` for a variable that the image holds otherwise than its description says, whatever differs in it and however many elements it has.

**Architecture:** the comparison hands back each difference as three values, what differs, what the description states and what the image holds, where it handed back a finished sentence. The members of a structured variable are gathered by their path without its indices, so that one element of an array speaks for all. One function then words the finding and what follows from it.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages. No schema and no file of the page of `ddd gui` changes, and no byte of any output.

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 4 (`elf-mismatch`) and 6.

## What this answers

The review of the code against the specification, made on 2026-12-25. Section 4 promises "one finding per variable, naming each difference with what the description states and what the image holds". DDD gave one for the variable, and one more for each member of each element of an array that differs:

| What the image holds otherwise | Warnings before | Warnings after |
| --- | --- | --- |
| `Speed`, four `int32_t` where the description states `uint16` | 1 | 1, in the same words |
| `Cells`, eight structures: the array is `const`, and of each element `volt` has 4 bytes and not 2 and `temp` is signed | 17 | 1 |
| the project of the address fixtures, after three members of `Cell_t` were changed in its description | 33 | 3, one for each of `Cells`, `Grid` and `Inlet` |

What it says of `Cells` now:

```text
image: warning[elf-mismatch]: 'Cells' is not held by the image as its description states: as its qualifiers, the description states none and the image holds const; as the encoding of its member 'temp', the description states an unsigned integer and the image holds a signed integer; as the size of its member 'volt', the description states 2 bytes (uint16) and the image holds 4 bytes (uint32_t)
    note: the a2l is written from the description, so a calibration tool reads this variable as the image does not hold it
    note: the image's debug information declares it at /work/image.c:3
```

`elf-mismatch` is in no release yet, so the change is of no released behaviour.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/one-mismatch-per-variable`, cut from `112a282d`, the head of `master`.
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **What is compared stays what is compared.** Every difference that was told is told, in the words it had but for whose it is. Every other finding, the exit status and the a2l stay as they were, byte for byte.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, through `git commit -F`.

## Review Focus

What a user is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **An array of structures in a structure of an array** (Task 1): its member is `cells.raw`, whichever of the two arrays the index was of, and two members of one last name are told apart.
2. **Differences of several kinds in one variable** (Task 1): each consequence is said once, and a bitfield that is read as the image holds it is not called misread because of another member.
3. **A `typedef` that changed under many members** (Task 1): one difference of many members, and each of them is named.
4. **An image with fewer elements than the description** (Task 1): the elements that are there speak for the member, and those that are not are `address-missing`, as before.
5. **A member with two differences** that shares each of them with another one (Task 1): it is named in both.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/agreement.py` | the comparison, and the one finding of a variable | 1 |
| `tests/test_image_agreement.py` | the finding, its members, its notes, and the five linked images of the address fixtures | 1 |
| `SPEC.md`, `docs/consistency_checks.rst`, `CHANGELOG.md`, `tests/test_documentation.py` | what a user reads, held to what a run prints | 2 |

## Interfaces Between Tasks

```python
# ddd.agreement: one difference, equal to another where the same differs in the same way
@dataclass(frozen=True, slots=True)
class _Difference:
    what: str
    stated: str
    holds: str

    def said(self, members: Sequence[str] = ()) -> str
```

---

### Task 1: One finding

- [ ] **Step 1: The failing tests.** The tests that gave a member a finding of its own expect one of the variable, and new ones have what is under *Review Focus*, each with the whole sentence. The notes get a table of their own: a value, two bitfields, the shape and the qualifiers, in thirteen combinations. One test changes a structure in the description of the address fixtures' project and reads each of its five images.
- [ ] **Step 2: Run them.** Every one fails for its own reason but for the three rows of the table that no member is part of, which are controls.
- [ ] **Step 3: `_Difference`**, in the place of the sentences that `_differences` and `_numeric` built.
- [ ] **Step 4: `_members`** gives each member once: its path without the indices, whether it is a bitfield, and what differs of it.
- [ ] **Step 5: `_reported`** words the one finding, as rulings 1, 2 and 5 have it, and `_consequences` the notes, as rulings 3 and 4 have them. Commit, with Task 2.

### Task 2: What a user reads

- [ ] **Step 1: The pins.** The sentences on the finding, and a run that has to say what the specification and the page quote of a bitfield's width: `mode` of the address fixtures' `Status` is five bits wide.
- [ ] **Step 2: The specification, the page on the checks and the changelog.** The specification keeps its rule, and says how a member is named. The changelog has no entry of its own for this: the one on the new check says it.

### Task 3: Verification

- [ ] **Step 1: The code before beside the code after**, over programs that are generated, compiled and linked, and over images made in memory. A reader of the two outputs that shares no code with DDD holds the one to the other: the same differences of the same members, one finding for each variable, the notes of the rule, and everything else the same bytes.
- [ ] **Step 2: Faults put into the new code**, one at a time: each is noticed.
- [ ] **Step 3: One independent reviewer** over the branch, then the gate, whole.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one. That DDD changes, and not the specification, is the maintainer's choice.

1. **A member is named by its path from the variable on, without the indices**, and no number of elements is told. The elements of an array are of one type, in the description as in the image, so what differs in one differs in all. Cost: `Cells[3].volt`, as the a2l has it, is not in the text. It reads `'volt'`, a member of `'Cells'`.
2. **Members with the same difference are named together, and every one of them.** `address-missing` names five and counts the rest. Here each is one to mend, and the specification wants each difference named. Cost: one long line where a large structure changed as a whole.
3. **Each consequence is said once.** Where anything differs that the a2l takes from the description, a calibration tool misreads the variable. Where a bitfield differs in its size or width alone, it is read as the image holds it, against the limits of the description, and this note names the bitfields, since the other one may stand beside it. What follows from the qualifiers is said where nothing else differs, as it is of a variable without members. Cost: the finding on `Cells` above does not say that the `const` changes the compiled code alone.
4. **A bitfield whose type DDD reads as no number gets the note of a variable that is misread**, as a value member of such a type does. It had the note on its bits. The a2l takes the encoding from the description, and there is none from the image to hold it to. The field of an enum that its unit only declares is one (`enum E : unsigned char;`, by g++ and by clang). Cost: where that enum is unsigned, as the description of the field is, the field is read right and the note says that it is not. Where it is signed, the note of before was the wrong one.
5. **The variable's own differences come first, then those of the members in the order of their paths.** Cost: the members are not in the order the structure declares them in, which they were not before either.
6. **What is said of an `extern` stays as it is**: one finding for each unit whose declaration has other qualifiers, and one for each line that declares another type. The specification says so of both, in sentences of their own. Cost: see *Left open*.

## Left open

- **A header that leaves out `volatile` is one warning for each unit that includes it** and uses the variable, each naming the unit and, in a note, the same line of the header. An `extern` of another type is one finding for that line, naming the units. The specification has it so.
- **An enum that a unit declares and never defines** (`enum E : unsigned char;`) is read as no number, in a variable, a member and a bitfield alike, though g++ writes its size and its sign into the debug information, and clang its size. Where the description states that very number, the warning is a false one. It was so before.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 112a282d | [the plan on a finding at its key](2026-12-31-findings-at-their-key.md) is the last merged, and its gate is in it: 17061 passed, 100 % |
| 1, 2 | the first commit | the finding, the pages and the changelog. 36 cases of the finding are new or expect another text: 33 fail on the code before, and 3 are the controls. Of the pages, two tests, which failed as well |
| 3 | in the plan's commit | 5,799 programs that were generated, compiled and linked, by gcc for x86-64 and by gcc and clang in fourteen set-ups for other machines, in both byte orders. Of 33,131 warnings on a variable or a member 8,494 are left, one for each variable, with the same differences of the same members. Every other finding, the exit status and the a2l are the same. The same holds of 1,424 runs over the linked images of the address fixtures, with members changed at random in the description (37,627 and 10,800), and of 62,638 images made in memory (240,670 and 64,447). Of 51 faults put into the code, a test notices each |
| review | in both | One independent reviewer, who compared 3,964 programs and 3,200 images in memory of their own, before and now, read the members of 225 programs through the a2l alone, and found no fault in the code. Five small points, all mended: the specification, the page and the changelog had the note on a field's bits after every difference of its size or width, and it is there where nothing else of the field differs; they had a member named once, and it is once for each difference; ruling 4 had a wrong reason; no test noticed when two members that the image holds alike, and the description does not, were told as one; and the message of the plan's commit promised a comparison that the plan did not have yet |
| gate | in both | On each of the two commits: 17088 passed, 100 % of 21695 statements and 6522 branches, ruff, mypy and Sphinx clean. An earlier run on the first commit had one failure, by chance, which `master` can have as well: `test_the_folded_finding_names_three_of_the_others_and_no_more` looks for `304` in a text that begins with the path of the temporary folder, and the name of that folder held it |
