# Seven Small Faults of the Second Review

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** seven findings of the second review of the code against the specification are mended. Three told what is not so, two named a way out that leads nowhere, and two did not say where or why. Three sentences that the specification lacked are added with them.

**Architecture:** each has a place of its own. Two conditions are compared by the parts that a preprocessor reads in them, in `ddd.models.component`, and the checks, the comparison and `condition-left-out`, which compared their text, ask there. The other six are a few lines each, where the finding is made.

**Tech Stack:** Python 3.12 or later, pyelftools; pytest with the 100 % line and branch gate. gcc, g++ and objcopy make the images of the tests.

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 3.3.1, 4, 4.1, 7.2 and 7.3. The rule on the spaces of a condition is new, and agreed with the maintainer on 2027-01-01 (ruling 1).

## What this answers

| A project | Before | After |
| --- | --- | --- |
| writes `CFG_A > 1` where the last delivery has `CFG_A>1` | `narrowed-condition`, an error: it cannot replace that delivery | the two are one condition |
| compares in `ddd gui` with a description that does not load, or adds a file that does not | `Field required`, and neither the file nor the key | both, and how many more errors there are |
| has a variable whose writer names a type with the unit, and a reader that states another | the editor offers to send the reader's unit to the other readers: its finding stays, and each of them gets one | the fix is not offered |
| has a `volatile _Atomic` variable, and an image made by gcc | `elf-mismatch`: the image holds no `volatile` | nothing |
| has a `char16_t` in a unit of C++ | `elf-mismatch`: the image holds `a base type of DWARF encoding 0x10` | nothing |
| asks `from-elf` for a name that two units have, and the image has lost the symbol of the first | `elf-symbol-ambiguous` says to write `l0.c:Ee`, which is then refused | it says to write `l1.c:Ee`, which is described |
| asks it for one that `gain.c` and `lib/gain.c` have | it says to write `gain.c:Twin`, which takes both, and says so again | it says to write `lib/gain.c:Twin` |
| has debug information compressed in GNU's old form, with a section left as it was | `AttributeError: 'NoneType' object has no attribute 'stream'` | a sentence that names `objcopy --decompress-debug-sections` |

All are in the version before this one. Release 0.11.0 has the third, and the first as a warning.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/seven-small-faults`, cut from `7f74da6e`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A change that is hidden is worse than one told for nothing.** Where the first rule is in doubt, two conditions are two.

## Tasks

- [x] **The spaces of a condition**: `compared_as()` in `src/ddd/models/component.py`, asked by `condition-mismatch`, by the comparison and by `condition-left-out`. Both tables of its tests are held to gcc.
- [x] **The place on the page**: `Location.inside`, and its two users in `src/ddd/gui/`.
- [x] **The quick fix**: `_measured_against()` in `src/ddd/lsp/edits.py`, and `_spread()`, which withholds the fix.
- [x] **The image**: the qualifiers inside an `_Atomic` and the characters of C++ in `src/ddd/agreement.py` and `src/ddd/image_types.py`, the unit offered in `src/ddd/toolbox/selection.py`, and `_NotFound` in `src/ddd/elf.py`.
- [x] **The specification, five pages and the changelog**, with the three sentences that were missing.
- [x] **The comparisons** of the progress log, an independent reviewer, and the gate.

## Rulings taken

1. **Two conditions are one where a preprocessor reads the same parts in both**, with and without trigraphs, and with and without the digit separators of C23. So a space in a character, in a string or in the name of a header counts, and one between two parts does not. `A && B` and `B && A` are two, and so are `A` and `(A)`: that they hold in the same builds would take a preprocessor to say. The maintainer agreed to this on 2027-01-01. Where a space may mean what the parts do not show, two texts are two conditions: where a macro is given the name of a header, as in `HAS(<a b.h>)`, and where a sign follows `0xE`, since C reads `0xE+1` as one number, and a wrong one. The specification says so. Cost: such a condition is another one whichever of its spaces moves, and so may be one with two numbers written as `1'000`, since a C11 compiler reads what stands between their apostrophes as a character constant.
2. **A quick fix whose finding would stay is not offered.** It was offered with the finding named as settled. The declaration that the others are held to is found as the analysis finds it: the writer, of two the local one or the first by name, and where nothing writes the variable the first one read. For the limits, which a declaration may leave out, it is the one that the object has them from. Cost: of 6210 fixes in 525 random projects 374 are gone. 242 of them left their finding, 34 added a key to it, and 98 were about a key that it does not name, of which 6 would have settled another declaration.
3. **The place goes before the words of the message**, and not into a field of its own. The page draws one sentence, and the contract has one for it. Cost: the place is no link.
4. **A section that is not found is refused when it is asked for**, and the image is not decompressed here. The linker leaves a section as it was where compressing it gains nothing, which only happens in a small program. Cost: whoever has such an image runs one command.

## Left open

- **The names of variables in which nobody sees a character**, as a zero-width space: to C11 such a character is part of the name, so a condition with one is another condition, as before.
- **The export of an output**, which is compared as each side resolves it, and **the errors of a baseline beside a project that does not load** are as before. The specification now says both.
- **The name of a header that a macro is given without brackets and without a point**, as in `HAS(sys/types)`, is read as a division, whose spaces do not count.
- **A quick fix beside a declaration that the analysis leaves out**, as one that names a type nobody declares. The rule takes it for the one that the others are held to, and so withholds a fix that would settle the rest, or offers one that does not. That declaration is an error of its own, and once it is mended the fixes are right.
- **The variable of `gain.c`, where `lib/gain.c` has one of its name.** No prefix takes it alone, since a prefix is the end of a path. Nor does one tell two units apart that are both recorded as `gain.c`, as a make in each folder records them.
- **`ddd tool from-elf` still refuses a `char16_t`.** It writes a declaration that the unit has to agree with, and to C++ `uint16_t` is another type.
- **An image with the 64-bit form of DWARF 5**, which gcc writes for `-gdwarf-5 -gdwarf64` alone, is refused in the words of pyelftools, as before.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 7f74da6e | the merge of [the plan before this one](2027-01-01-two-faults-of-the-cmake-module.md), whose gate is in it: 17771 passed, 100 % |
| the change | the first commit | 106 cases more. Of 65 parts taken out of the change one at a time, each is noticed by a test |
| spaces | in the first commit | more than 200,000 random pairs that are called one condition, held to gcc in four dialects, with and without `<iso646.h>`: it answers otherwise in two, both for a raw string, `R"a b"`, which only GNU C reads, and as the argument of a macro. 1,800 random pairs of deliveries, compared again with only the spaces of their conditions moved: every finding of `ddd check` and of `ddd compare` is the same |
| quick fixes | in the first commit | 525 random projects of one variable, each fix applied by itself: none that is offered leaves its finding, and none that cleared it is withheld. The first form of the rule withheld some, where the writer leaves the limits to the others. In 1,200 projects of the reviewer's 7 were withheld that would have helped and one was offered that does not, each beside a declaration that the analysis leaves out |
| the page | in the first commit | 880 random deliveries with faults: each of the 279 that the page refuses is told with one error of the command line, at its place and with the number of the others. 600 random files to add: each of the 70 errors that the Files tab foretells is one of the command line's, at its place. The 54 journeys of the Files and the Compare tab pass |
| the rest | in the first commit | 220 random descriptions held to a compiled program, 220 programs read back by `from-elf` and 1,800 pairs of deliveries: what is printed is what the version before prints, byte for byte |
| gate | each commit | 17877 passed, 100 % of 22191 statements and 6694 branches; ruff, the format, mypy and Sphinx clean |
| review | the first commit | an independent reviewer, whose findings were built again one by one. Three were conditions called one that gcc tells apart: `0xE + N` and `0xE+N`, the name of a header given to a macro, and a copied space in a macro's arguments. Two were of the quick fix for limits, mended by then. The others: `condition-left-out` grouped by the text, a prefix that takes two units, an entry of the page's guide whose first line had run into its title, and a sentence of the changelog that promised too much. All are mended, and the one of the quick fix beside a declaration that the analysis leaves out is above |
