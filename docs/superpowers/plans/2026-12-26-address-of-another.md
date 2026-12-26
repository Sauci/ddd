# Giving no Address of Another Variable

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `ddd generate a2l --image` no longer writes the address of a library's own variable for a variable of the application that has the same name.

**Architecture:** a linker leaves a program one global symbol of a name, and the reader knows already where every symbol is. It keeps one thing more, the address of the one global of each name (`Image.globals`). The function of `ddd.addresses` that finds the variable of an object asks it before it believes what the units describe.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pyelftools 0.32 or newer, pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages. No new image: `tests/fixtures/elf/module-localized.elf` holds the case.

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

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/address-of-another`, cut from `48666733`. That is the merge of [#114](https://github.com/Sauci/ddd/pull/114) into the branch of [#113](https://github.com/Sauci/ddd/pull/113), which was merged into `master` 21 seconds before: #114 is not on `master` yet, and gets there with this branch.
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A finding is asserted by its whole message.**
- **Only a wrong address is taken away.** An object whose address is right today keeps it, byte for byte in the A2L.
- **`ddd tool from-elf` is not touched.**
- **The images committed today stay what they are.**
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Code <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

What a user's image is likely to hold that the specification does not name. Each is pinned in the task that owns it.

1. **A `static` of the object's name in a library without `-g`**, as every static C library has some (Task 2). The project's variable is placed as before.
2. **A project whose own symbols are local**: linked by clang's link-time optimisation, by gold or lld with hidden visibility, or with a version script (Tasks 1 and 2). Its variables are placed as before.
3. **A global that the table states twice, weak, common or without a type** (Task 1). It is one global.
4. **A member of a structure, and a bitfield, of such an object** (Task 2). The reason of the object, once.
5. **An object that states a condition** (Task 3). The image holds a variable of its name, so it is reported, and not left out as compiled out.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/elf.py` | where the one global of each name is | 1 |
| `src/ddd/addresses.py` | that no other variable stands for it, and the sentence that says so | 2 |
| `src/ddd/image_types.py` | the units of a sentence, five of them and how many more, which two sentences need now | 2 |
| `tests/test_elf.py`, `tests/test_addresses.py`, `tests/test_image_agreement.py` | the tests | 1 to 3 |
| `SPEC.md`, `docs/`, `CHANGELOG.md` | what a user reads | 3 |

## Interfaces Between Tasks

```python
# ddd.elf, Task 1
class Image:
    globals: dict[str, int]
        # the address of the one global of each name that may be a variable's: defined, of other
        # than local binding, no function and not thread-local; no name whose global symbols are
        # at two addresses

# ddd.image_types, Task 2
def some_units(names: Sequence[str]) -> str
        # "'a.c', 'b.c' and 3 others": five of the units, and how many more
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

### Task 4: Verification

- [ ] **Step 1: The matrix** the fault was measured on, and the images of the plan before this one: what changes is a wrong address or a false reason, and nothing else.
- [ ] **Step 2: Generated programs** with a module whose symbols were made local, for six targets, at DWARF 2 to 5, by gcc and clang: every address the A2L states is the one the program itself reads its variable at.
- [ ] **Step 3: Real programs**: the A2L before and after.
- [ ] **Step 4: Each new branch ablated**: a test dies.
- [ ] **Step 5: One independent reviewer** over the branch, given the specification and not this plan's conclusions.
- [ ] **Step 6: The gate**, whole.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **Only a global symbol tells.** A link has one global of a name, so a variable described at another address than its symbol's is certainly not the program's. Two local symbols of a name tell nothing, and one of them is enough to be right today: the project's variable, which gold and lld make local where it is hidden or a version script says so, and link-time optimisation of clang's in every case, beside a `static` of a library. Cost: the first item under *Left open*.
2. **The object gets no address, rather than the one of the symbol.** The table says where the variable is and how large, and not what it is: whether it is the variable of the description at all cannot be held against anything. A name that no unit describes is told the same way today. Cost: an object whose address is known stays at 0, and the sentence gives the address.
3. **It holds for a supplier's project too.** One that describes the library's own `Gain` got its address, by luck, where the application's `Gain` was not described, and none where it was. It gets none in both now, and is told. Cost: such a project reads the library's address elsewhere, or asks for the module before its symbols are made local.
4. **A variable described without an address, or where the symbol table holds nothing of its name, may be the program's own**, so nothing is said of `-g` there, and the sentence states what the image holds. Found while the sentence was tried on more images. lld folds a constant into another of its content (`--icf=safe` is enough for two equal tables that clang compiled) and leaves its debug information as that of a variable it discarded. gcc describes an alias of a variable without saying where it is. A tool that moves an image after the link (`objcopy --change-addresses`) moves its symbols and not its debug information. And GNU ld's `--wrap` leaves the program's own described at the address of the variable it replaces. The symbol of each is global all the same. Cost: where it is a library's own, which the linker discarded or whose symbol was dropped (`-Wl,-x`) or renamed, the sentence names its file and the address of the other, and leaves it to the reader that the other's file has no `-g`.

## Left open

- **An application's variable that is local itself**, hidden and linked by gold or lld, made local by a version script, or by clang's link-time optimisation, still gets the address of a library's own where no unit describes it. The symbol table shows the very same of an image in which the variable described is the right one: a described one of local binding beside a hidden one of local binding is a library's with `-g` beside an application's in one image, and an application's with `-g` beside a library's in the next. Nor is one mended that is described and local, and that lld folded into another constant of its content: of the two described, the library's alone has an address.
- **An object that the program does not have**, or has as a function or a thread-local, still gets the address of a library's variable of the name.
- **Two described globals of a name** are placed nowhere, as before, though the symbol table could tell which of the two is the program's.
- **`ddd tool from-elf Gain`** describes the library's variable, and does not say that the program's own is not described.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 48666733 | The merge of [the plan before this one](2026-12-26-externs-of-another-type.md), whose gate is in it: 15797 passed, 100 % |
