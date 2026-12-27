# Giving no Address of Another Variable

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `ddd generate a2l --image` no longer writes the address of a library's own variable for a variable of the application that has the same name, and writes the application's where the image describes it.

**Architecture:** a linker leaves a program one global symbol of a name, and the reader knows already where every symbol is. It keeps two things more: where the one global of each name is (`Image.globals`), and where a hidden one is whose symbol was made local since (`Image.hidden`). The function of `ddd.addresses` that finds the variable of an object asks them before it believes what the units describe. The object is the global that the units describe at the address of the global symbol, and where they describe none there it is not placed. Where the table has no global of the name, the object is the one that the image shows, be it by what the units describe or by a hidden symbol, and where it shows two it is not placed.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pyelftools 0.32 or newer, pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages. `tests/fixtures/elf/module-localized.elf` holds the case, and two new images the same module beside another application: in `module-described.elf` it is built with `-g` throughout, and in `module-hidden.elf` its own variables are hidden.

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 4 (`address-missing`) and 6.

## What this answers

What [the plan before this one](2026-12-26-externs-of-another-type.md) found and left open. A library is delivered as one object whose symbols were made local (`objcopy --localize-symbol`), so that its names clash with nobody's. It has a `Gain` of its own and was built with `-g`. The application has another `Gain`, in a file built without `-g`. The program links, and:

```text
$ nm firmware.elf | grep Gain
0000000000403004 D Gain        the application's
000000000040300c d Gain        the library's
```

The debug information describes the library's alone, and still calls it a global. So the A2L gets `ECU_ADDRESS 0x0040300C` for the application's `Gain`, and nothing is said where the two are of one type. A calibration tool then writes the library's variable. The maintainer answered on 2026-12-26: mend it.

The same cause gives two more answers that are not true, both without an address:

| What the units describe of the name | Today | After |
| --- | --- | --- |
| a variable of a module whose symbols were made local | its address, without a word | `address-missing`: the global one is not described |
| the same, and the linker discarded it | "the linker discarded its storage" | the same of the `Gain` of `lib.c`, and that the symbol table holds one, and where |
| a `static` | "only as a static" | as in the first row |

Measured on images of gcc 14.2 and clang 19, linked by GNU ld, gold and lld, with the application's variable plain, common, weak, hidden, in assembly and in a unit whose debug information is split.

The independent review of these three found four more of the same cause, which Tasks 4 to 6 answer:

| What the image holds of the name | After Task 3 | After Task 6 |
| --- | --- | --- |
| both described: the file is built with `-g`, as the note says to | refused, as "globals at 2 addresses" | the application's address |
| both described, and the linker discarded the application's, which nothing uses | the library's address, without a word | `address-missing`: nothing says which of the two is the program's |
| the global is a function, thread-local, or a shared library's | the library's address, without a word | `address-missing`: the global one is no variable at an address |
| the global one is described as a `static`, whose symbol a tool made global | the library's address, without a word | `address-missing`: it is a `static` |

Its second look found the case of the maintainer again, with another linker and one flag more, and notes that said what the image does not show. Tasks 7 and 8 answer them:

| What the image holds of the name | After Task 6 | After Task 8 |
| --- | --- | --- |
| the application's is hidden (`-fvisibility=hidden`), which gold and lld make local, and has no `-g` | the library's address, without a word | `address-missing`: a hidden one is there that no unit describes |
| the global is thread-local or a function, and the linker discarded the library's | "the linker discarded its storage" | what the global is |
| the global is a name given with `--defsym` | "built without debug information (-g)" | where it is, and no more |
| two described, and the table holds no symbol where one of them is | the address of each | the same, and that the table holds none there |

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/address-of-another`, cut from `48666733`. That is the merge of [#114](https://github.com/Sauci/ddd/pull/114) into the branch of [#113](https://github.com/Sauci/ddd/pull/113), which was merged into `master` 21 seconds before: #114 is not on `master` yet, and gets there with this branch.
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A finding is asserted by its whole message.**
- **Only a wrong address is taken away.** An object whose address is right today keeps it, byte for byte in the A2L, but where nothing in the image tells the right one from a wrong one (ruling 5).
- **`ddd tool from-elf` is not touched.**
- **The images committed today stay what they are.** Two join them.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Code <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

What a user's image is likely to hold that the specification does not name. Each is pinned in the task that owns it.

1. **A `static` of the object's name in a library without `-g`**, as every static C library has some (Task 2). The project's variable is placed as before.
2. **A project whose own symbols are local**: linked by clang's link-time optimisation, by gold or lld with hidden visibility, or with a version script (Tasks 1, 2, 6 and 8). Its variables are placed as before, but where the image shows a second global of the name.
3. **A global that the table states twice, weak, common, without a type, or at address 0** (Tasks 1 and 5). It is one global.
4. **A member of a structure, and a bitfield, of such an object** (Task 2). The reason of the object, once.
5. **An object that states a condition** (Task 3). The image holds a variable of its name, so it is reported, and not left out as compiled out.
6. **The build that follows the note**, the file built with `-g` now (Tasks 4 and 5). The object has its address, and is held to its own type and not to the library's.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/elf.py` | where the one global of each name is, and where a hidden one is that was made local | 1, 5, 8 |
| `src/ddd/addresses.py` | which variable is the object, and the sentences that say why none is | 2, 5 to 8 |
| `src/ddd/image_types.py` | the parts of a sentence, five of them and how many more | 2, 6 |
| `docker/build_elf_fixtures.py`, `tests/fixtures/elf/` | the image that describes both, and the one whose application hides its own | 4, 8 |
| `tests/test_elf.py`, `tests/test_addresses.py`, `tests/test_image_agreement.py`, `tests/test_elf_fixtures.py` | the tests | 1 to 8 |
| `SPEC.md`, `docs/`, `CHANGELOG.md` | what a user reads | 3, 5, 6, 8 |

## Interfaces Between Tasks

```python
# ddd.elf, Tasks 1 and 5
class Image:
    globals: dict[str, int | None]
        # where the one global of each name is, by the symbols of other than local binding; None
        # where that is no variable at an address: a function, a thread-local one, one that the
        # image does not define; no name of which two symbols say two things

# ddd.elf, Task 8
class Image:
    hidden: dict[str, frozenset[int]]
        # where the hidden symbols of each name are that are local, of variables with an address

# ddd.image_types, Tasks 2 and 6
def some(parts: Sequence[str]) -> str
        # "this, that and 3 others": five of the parts, and how many more
def some_units(names: Sequence[str]) -> str
        # the same of units, each in quotes
```

The sentence of Task 2, whose ending is the one of a name that no unit describes at all, and says `.dwo` files where the debug information is split:

```text
the image's debug information describes only the 'Gain' of 'lib.c', and not the global one, at 0x403004; the symbol table holds it, so the unit defining it was built without debug information (-g)
```

And the one of a variable that is described without an address, which may be the program's own (ruling 4):

```text
the image's debug information has no address for the 'Gain' of 'lib.c': the linker discarded its storage; the symbol table holds one at 0x402000
```

And the one of a variable that the symbol table does not hold where it is described, which may be the program's own as well:

```text
the symbol table holds no object named 'Gain' at 0x18038, where the debug information of 'cal.c' puts it; it holds one at 0x28038
```

The sentences of Tasks 5 to 8, which replace the one of "globals at 2 addresses":

```text
the image's debug information describes only the 'Gain' of 'lib.c', and not the global one, which is a function, thread-local or not defined in the image
at 0x403004, where the symbol table holds the global 'Gain', the image's debug information describes only the static one of 'cal.c', and every object a dictionary describes is a global
more than one 'Gain' may be the program's, and the symbol table does not say which is: the one of 'lib.c' at 0x403008 and the one of 'cal.c' without an address (the linker discarded its storage)
more than one 'Gain' may be the program's, and the symbol table does not say which is: the one of 'lib.c' at 0x202268 and a hidden one at 0x202260 (which no unit describes)
```

---

### Task 1: Where the global of a name is

- [ ] **Step 1: The failing tests**, over `module-localized.elf` with one symbol edited: `open_image(...).globals` has `Module_Undescribed` at `0x403004` and `Module_Dropped`, and not `Module_Own`, which is local; a weak one, a label without a type or a size, an absolute one and a hidden one of global binding count; a local one, hidden or not, a function, a thread-local and one the image only asks for do not; two at two addresses are none.
- [ ] **Step 2: `_symbol_table`** gathers them, and `_image` hands them on.
- [ ] **Step 3: Commit.**

### Task 2: No other variable stands for it

- [ ] **Step 1: The failing tests** of `addresses_from_image` over images built by hand: the three rows of the table above, each by the whole sentence; two units and seven; a split image; a member and a bitfield; a name with a described variable at the global's address, beside a `static` and beside no other, placed as before; a name without a global, placed as before; a name the units only declare, told as before; a variable described without an address, for each of the reasons there are, which may be the global one: the second sentence, and no other variable of the name is placed for it; one that the symbol table does not hold where it is described: the third.
- [ ] **Step 2: `_root`** asks `image.globals` first.
- [ ] **Step 3:** with Task 3, whose words say what this does.

### Task 3: The command and the words

- [ ] **Step 1: The failing tests:** `ddd generate a2l --image module-localized.elf` of a project with `Module_Undescribed` writes `ECU_ADDRESS 0x00000000`, says `address-missing` with the sentence, and no `elf-mismatch`; the same of an object that states a condition; exit code 1 under `--strict`, and nothing written.
- [ ] **Step 2: The words**: section 6 of the specification, the page on the A2L, the one on the build, the changelog, each with its pin. Commit, with Task 2.

### Task 4: An image that describes both

- [ ] **Step 1: `module_described.c`**, an application of one unit with a variable of each of the module's three names, one of which nothing reads; a row of `NEGATIVES`, `module-described`, built with the flags of `module-localized` and linked with its module.
- [ ] **Step 2: Rebuild** both sets of fixtures and commit what is new: every other image is byte for byte what it was, but the two of `-gsplit-dwarf`, which hold the name of a temporary folder and are left alone.
- [ ] **Step 3: A test of what the image is there for**, by its symbols and its debug information; the page for developers names it. Commit.

### Task 5: The one the table names

- [ ] **Step 1: The failing tests:** the program's own beside a library's, a `static` and one the linker discarded, at `0x100` and at 0, is placed and held to its own type; a `static` at the global's address, alone and beside a library's; a global that is a function, thread-local or undefined, beside a library's and a `static`; a thread-local one that a unit describes, told as one; a label, of which nothing is said of `-g`. Over the new image, a strict run writes the application's address, and compares the description with the application's type.
- [ ] **Step 2: `Image.globals`** has None for a global that is no variable at an address, and `_root` takes the global described at the address it has.
- [ ] **Step 3: The words**, each with its pin. Commit.

### Task 6: Two that nothing tells apart

- [ ] **Step 1: The failing tests:** two at two addresses, and one at an address beside one without, for each reason but the one of clang's link-time optimisation, in either order, at 0 as well: none is placed, and the note names both; seven of a name; over the new image, a strict run stops at the variable nothing reads.
- [ ] **Step 2: `_root`** asks how many globals the units describe, and no longer at how many addresses.
- [ ] **Step 3: The words**, each with its pin, and what this costs in the changelog. Commit.

### Task 7: What the image shows, and no more

- [ ] **Step 1: The failing tests:** a global that is thread-local, a function's or undefined, beside a library's that the linker discarded, is told by what it is, and as thread-local alone where a unit describes one; one that `--defsym` gives has its address and nothing of `-g`, its symbol stating no size; what lld folded into a `static` is told by what is described at the address, and not as that `static`; of several, one at an address where the table holds nothing is told so, and they are not counted.
- [ ] **Step 2: `_elsewhere` and `_several`** say it. No address changes. Commit.

### Task 8: A hidden one that no unit describes

- [ ] **Step 1: `module_hidden.c`**, an application of two units, one without `-g`, whose own variables are hidden; a row of `NEGATIVES`, `module-hidden`, linked by lld with the module of `module-localized`; a test of what it is there for. The other images as in Task 4. Commit.
- [ ] **Step 2: The failing tests:** `Image.hidden` of the new image, and of `module-localized.elf` with one symbol edited: hidden and internal ones that are local count, a label, an absolute one and one at 0 among them, and no `static`'s, protected, global, function's or thread-local one; two of a name are both there, and one beside the global of its name. An object is not placed where a hidden symbol of its name is at an address at which no global is described, beside a global at another address, one without an address, and a `static`; it is placed where a unit describes the hidden one, and where the table has a global of the name.
- [ ] **Step 3: `Image.hidden`**, and `_root` asks `_hidden` where `Image.globals` has no such name.
- [ ] **Step 4: The words**, each with its pin; the way out that the page names, tried with each linker. Commit.

### Task 9: Verification

- [ ] **Step 1: The matrix** the fault was measured on, and the images of the plan before this one: what changes is a wrong address, a refusal or a false reason, and besides those only what rulings 5 and 7 cost.
- [ ] **Step 2: Generated programs** with a module whose symbols were made local, for six targets, at DWARF 2 to 5, by gcc and clang: every address the A2L states is held to a table of pointers in the program; and, where the linker discards what nothing uses, to the contents of the variables, each of which says whose it is.
- [ ] **Step 3: Real programs**: the A2L before and after.
- [ ] **Step 4: Each new branch ablated**: a test dies.
- [ ] **Step 5: One independent reviewer** over the branch, given the specification and not this plan's conclusions; and again over what its findings changed.
- [ ] **Step 6: The gate**, whole.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **The global symbol says which variable the object is.** A link has one global of a name, so what is described at its address is the program's, and what is described elsewhere is not. A local symbol does not say whose it is: gold and lld make the project's own local where it is hidden or a version script says so, and clang's link-time optimisation in every case. Cost: none known where the description is the application's; ruling 3 is the other case.
2. **An object that no unit describes gets no address, rather than the one of the symbol.** The table says where the variable is and how large, and not what it is: whether it is the variable of the description at all cannot be held against anything. A name that no unit describes is told the same way today. Cost: an object whose address is known stays at 0, and the sentence gives the address.
3. **It holds for a supplier's project too.** One that describes the library's own `Gain` got its address, by luck, where the application's `Gain` was not described, and none where it was. It gets none in the first case now, and the application's in the second, an object being a global of the program. Cost: in the second case nothing is said where the two are of one type, and such a project was refused there before. It reads its addresses out of an image in which its symbols are not local yet.
4. **A variable described without an address, or where the symbol table holds nothing of its name, may be the program's own**, so nothing is said of `-g` there, and the sentence states what the image holds. Found while the sentence was tried on more images. lld folds a constant into another of its content (`--icf=safe` is enough for two equal tables that clang compiled) and leaves its debug information as that of a variable it discarded. gcc describes an alias of a variable without saying where it is. A tool that moves an image after the link (`objcopy --change-addresses`) moves its symbols and not its debug information. And GNU ld's `--wrap` leaves the program's own described at the address of the variable it replaces. The symbol of each is global all the same. Cost: where it is a library's own, which the linker discarded or whose symbol was dropped (`-Wl,-x`) or renamed, the sentence names its file and the address of the other, and leaves it to the reader that the other's file has no `-g`.
5. **Where two globals are described and the table names neither, none is placed**, even where a single one has an address. The linker discards what nothing uses, and the one that is left may be the library's: an address that is wrong without a word is worse than one that is missing and told. Over 4,200 programs whose variables hold bytes that say whose they are, it takes away 4,405 wrong addresses and 769 right ones. Asking whether the symbol is hidden as well would keep 418 of the 769, and leave 1,326 more wrong ones. Cost: those 769, of programs whose own names the link made local.
6. **A global that is a function, thread-local or undefined counts**: it is what the program means by the name. Cost: none known.
7. **A hidden symbol that no unit describes is one more global of the name, and not the program's for certain.** No compiler hides a `static`, so it was a global of some unit; but a library's names may have been hidden before they were made local (`objcopy --localize-hidden`), so it does not say whose. To take the described one for the program's where it is hidden as well was tried: over the three sets of generated programs of Task 9 that keeps 456 more right addresses and leaves 432 more wrong ones, and a wrong one is not told. Cost: 909 right addresses of those programs, for 2,099 wrong ones. Each is of a program that is built with `-g` and whose own names the link made local, 511 by hiding them or by a version script and 398 by link-time optimisation, beside a library's hidden variable of the name that no unit describes. The way out that the page names, `-g` without `-fvisibility=hidden` and `-flto` for the file that defines the object, was tried with GNU ld, gold and lld.
8. **What counts as hidden** is what a linker makes local by itself, `STV_HIDDEN` and `STV_INTERNAL`, and not `STV_PROTECTED`; and variables at an address, not functions: a library's hidden function of the name is likely enough, and a description that names the program's own function is wrong anyway. Cost: none known.
9. **Only a global that a unit describes at its address explains a hidden symbol**, and a `static` described there does not: lld folds a constant into another of its content, and what lies there is then both. Cost: none known.

## Left open

- **An application's variable of which the image shows nothing.** Its file has no `-g`, and nothing uses it, so that the linker discarded it; or it made its name local by a version script or by link-time optimisation, which leaves it the symbol of a `static`, the latter even where it is hidden; or GNU ld dropped its whole unit, with the debug information. The library's is taken for it, as before, and the specification and the page say so. Of the second the symbol table shows another local symbol of the name that no unit describes; it shows the very same of a project's own hidden variable beside a `static` of a library without `-g`, of which every static C library has some.
- **What clang's link-time optimisation removed** is taken for a definition dropped in favour of the one that is kept, as a weak one is. Where the application's was removed because nothing uses it, the one that is kept may be a library's, and is placed for it. That the library's was no part of the optimised program shows in one place: its unit has a table of abbreviations of its own, where the optimised units share one. A rule by that took 442 wrong addresses of the generated programs and one right one; it rests on how one linker writes its output, and was left out.
- **Two described, where the table holds a symbol of the name at one of them alone**, as after a tool that renamed or removed the library's symbols: the one it holds would be the program's. That would place 359 more of the generated programs, none of them wrong, where `address-missing` is said now.
- **A name that a library alone has** is placed at the library's, where the project describes it and the program never defines it.
- **The ending about `-g`** is also said of an object of a shared library that the program copies, of one that `-R` takes from another image, and of `extern "C"` in a namespace, which this tool does not read as a global. It is the ending of a name that no unit describes at all, and says it there today.
- **`ddd tool from-elf Gain`** describes the library's variable, and does not say that the program's own is not described.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 48666733 | The merge of [the plan before this one](2026-12-26-externs-of-another-type.md), whose gate is in it: 15797 passed, 100 % |
| 1 | 7d03ae8b | `Image.globals` |
| 2, 3 | 8839d5ef, a4ea647d, 05787b49 | `_root` asks it first, with the specification, the pages and the changelog. A test of a strict run had looked for an A2L of another name, and held nothing |
| 9 | f5597874, 908fefb3 | What more images brought up: a tool that moves an image after the link, and `--wrap`, of which `-g` was said, and that a supplier's own project loses the address too (rulings 3 and 4) |
| review | 6c3e84c7, fc614ab5, b30ef32b | An independent reviewer did what the note says and built the application's file with `-g`: the object was refused as one at two addresses. Tasks 4 to 6 answer that and three more of the same cause |
| review | 31b4b8f2 | The reviewer's second look: four notes said more than the image does, which is Task 7 |
| review | 8a93561f, b848b277, 8d815d2a | The second look found the first case again, hidden and linked by gold or lld, which is Task 8. The second of two hidden ones was not named |
| 9 | edf7330e | The way out that the page named did not help an object that link-time optimisation made local. `-flto` left out for the file that defines it does, tried with GNU ld, gold and lld |
| 9 | 47046056 | The wrong addresses that are left, sorted by what each image holds, showed that the specification did not name the most common reason |
| 9 | 47046056 | The checks on the last code. 14 real programs with 6,305 names are read as before; of 19,559 names of 1,477 other images, kept from the tries of this plan and the ones before it, 469 are answered otherwise, and no address turned into another one. 14,567 generated programs of three generators, of gcc and clang for six targets and linked by GNU ld, gold and lld, each with a module whose symbols were made local: 31,196 wrong addresses before and 5,922 now, none of them new; 125,728 right ones before and 155,052 now, 2,310 of the first given up (rulings 5 and 7). The wrong ones that are left are the first two cases under *Left open*. Of 143 mutations of the lines this branch changes three live, each of which takes the one element of a list of one. The gate, at 3f2d6e33: 15941 passed, 100 % |
