# Warning of an `extern` of Another Type

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `ddd tool from-elf` and `ddd generate a2l --image` warn where a unit's `extern` gives a variable another type than its definition has.

**Architecture:** the reader lists already what each unit declares of a variable another one defines (`Image.declarations`), and `ddd.image_types` walks two types side by side to the first place where they differ. The two meet in one function of `ddd.image_types`, which both commands ask, so that they judge an `extern` by one rule and in one sentence. The reader learns three things about a declaration it gets wrong today: which unit makes it, which symbol it means, and what an array declared without its length is an array of.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pyelftools 0.32 or newer, pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages, Docker for the images (gcc 14.2 for six targets, clang 19.1.7).

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 4 (`elf-mismatch`), 6 and 7.3.

## What this answers

A question that [the plan before this one](2026-12-26-clang-images.md) left to the maintainer. `def.c` has `unsigned int Gain;` and `use.c` has `extern float Gain;`. The program links, and `use.c` reads the integer as a float. The maintainer answered on 2026-12-26: warn about it.

| | Today | Asked |
| --- | --- | --- |
| 1 | `ddd tool from-elf` describes `Gain` as `uint32` without a word | described the same, with a warning |
| 2 | `ddd generate a2l --image` holds such a declaration to the `const` and `volatile` of the description and to nothing else | a warning, `elf-mismatch` |

Real images showed what else stands in the way of the same answer. It is part of this:

| | Today |
| --- | --- |
| 3 | Of two units named `config.c`, each compiled in its own directory, one defines `Gain` and the other declares it. The reader tells units apart by their names, takes the two for one, and lists no declaration |
| 4 | `extern float Table[];`, the usual way a header declares a table, is read as an array of nothing in particular, though the image says what its elements are |
| 5 | `extern float Gain __asm__("Raw_Gain");` is a declaration of the symbol `Raw_Gain`, and is listed as one of `Gain` |
| 6 | A unit that also uses a `const volatile short` has gcc 14 state `extern const volatile _Atomic(short) Gain;` as an atomic `const volatile short`. The check of an `extern`'s qualifiers stops at the `_Atomic`: beside an A2L it says of this one, which is right, that it holds none, and of one that adds a `volatile` nothing |

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/extern-types`, cut from `a4717d42`, the head of [#113](https://github.com/Sauci/ddd/pull/113), which is open. The main checkout and the other worktrees are not touched.
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A finding is asserted by its whole message.**
- **What is described and what is written stays the same:** the same descriptions, the same A2L, the same exit codes, but under `--strict`. This adds findings and takes none away.
- **An image is untrusted input:** whatever it holds is read, or refused as a usage error that names it.
- **The images committed today stay byte for byte what they are.**
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Code <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

What a user's image is likely to hold that the specification does not name. Each is pinned in the task that owns it.

1. **One wrong header, compiled into hundreds of units** (Task 2). One finding, which names a few of them and counts the rest.
2. **An enum declared as an integer**, `extern unsigned int Mode;` (Task 2). It is right C, and nothing is said.
3. **A table declared without its length** (Tasks 1 and 2). Nothing is said for the length, and its elements are compared.
4. **A `static` of the name in one unit beside the global of another** (Task 4). The `extern` is of the global, and nothing is said of the `static`.
5. **A unit built with `-g1`, or a structure the unit only names** (Task 2). What is not stated contradicts nobody.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/elf.py` | which declarations are of which variable; what an array without a length holds | 1 |
| `src/ddd/image_types.py` | which declarations give a variable another type, and the sentence that says so | 2 |
| `src/ddd/agreement.py` | `elf-mismatch` beside an A2L | 3 |
| `src/ddd/toolbox/selection.py`, `src/ddd/toolbox/findings.py` | `elf-extern-conflict` in the toolbox | 4 |
| `docker/build_elf_fixtures.py`, `tests/fixtures/elf/` | one real image of gcc's whose second unit declares otherwise | 1 |
| `tests/test_elf.py`, `tests/test_image_types.py`, `tests/test_image_agreement.py`, `tests/test_toolbox_from_elf.py`, `tests/test_elf_fixtures.py` | the tests | 1 to 4 |
| `SPEC.md`, `docs/`, `CHANGELOG.md` | what a user reads, with the task that changes it | 3, 4 |

## Interfaces Between Tasks

```python
# ddd.elf, Task 1
@dataclass(frozen=True, slots=True)
class Unsupported:
    what: str
    of: CType | None = None
    element: CType | None = None
        # of an array without a stated length, what it is an array of: an array itself where the
        # source states further dimensions

# ddd.image_types, Task 2
@dataclass(frozen=True, slots=True)
class DeclaredApart:
    definition: Variable
    by: tuple[Variable, ...]        # one declaration of each unit that makes it, in link order
    declared: str                   # "as a floating point number of 4 bytes"
    defined: str                    # "as an unsigned integer of 4 bytes"
    message: str                    # a property: the sentence both commands print

UNCOMPARED: Final[str]              # what follows from it, the same in both

def declared_apart(definition: Variable, declarations: Sequence[Variable],
                   comparison: Comparison) -> list[DeclaredApart]
        # one for each line of the source that declares it otherwise
```

---

### Task 1: What a declaration is of

- [ ] **Step 1: The failing tests**, over doubles of the entries: two units of one name, one defining and one declaring; a declaration that states a linkage name, by either attribute, and one whose linkage name is its own; an array without a length, of one dimension and of two.
- [ ] **Step 2: `read_variables`** keeps the unit a declaration lies in, not its name, and leaves out a declaration of another symbol. **`_Types._array`** states the element.
- [ ] **Step 3: The image** `externs-disagree`, two units of gcc's, through `docker/build_elf_fixtures.py`: every case of Task 2 that C can write.
- [ ] **Step 4: Commit.**

### Task 2: Two types, one of them an `extern`'s

- [ ] **Step 1: The failing tests** of `declared_apart`: what counts and what does not, an array without a length, the units of one line and those of two, more units than a finding names.
- [ ] **Step 2: `Comparison.of`** takes `qualified=False`, which leaves out the `const` and the `volatile` of the variable, and compares an array without a length by its elements. **`declared_apart`** and its sentence.
- [ ] **Step 3: Commit.**

### Task 3: Beside an A2L

- [ ] **Step 1: The failing tests:** `'Gain' is declared as a floating point number of 4 bytes by 'use.c', and defined as an unsigned integer of 4 bytes by 'def.c'`, `elf-mismatch`, with two notes, for a plain variable and for a member of a structure; nothing where the definitions disagree among themselves; the qualifiers told as before.
- [ ] **Step 2: `ddd.agreement`** asks `declared_apart`.
- [ ] **Step 3: The words**, sections 4 and 6 of the specification, the pages, the catalogue, the changelog. Commit.

### Task 4: In the toolbox

- [ ] **Step 1: The failing tests:** `elf-extern-conflict`, a warning at the line of the `extern`; the variable is described all the same and the exit code is 0; nothing for a `static`, for a name with two globals, or for a variable whose definitions disagree.
- [ ] **Step 2: `ddd.toolbox.selection`** asks `declared_apart` for each variable it chooses.
- [ ] **Step 3: The words**, section 7.3, the page of the toolbox and the one on adopting DDD, the changelog. Commit.

### Task 5: Verification

- [ ] **Step 1: The gate**, whole, in the background, then ruff, the format, mypy and the documentation build.
- [ ] **Step 2: Each new branch ablated** in a scratch worktree, `__pycache__` cleared: a test dies, and the unmutated copy passes.
- [ ] **Step 3: Real compilers.** Generated programs whose `extern`s are right or wrong in one known way, built by gcc for each target, at DWARF 2 to 5 and three levels of optimisation, and by clang: exactly the wrong ones are told. Damaged images: an answer or a refusal. A large program of many `extern`s: the time.
- [ ] **Step 4: One independent reviewer** over the whole branch, given the specification and not this plan's conclusions.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **An `extern` is held to the definition, and not to the description.** It is wrong C whatever a description says, and one sentence serves both commands. Held to the description, a wrong header that the definition and every consumer include would be told once for each unit, for one mistake. Cost: where the definition is what is wrong, the reader gets two findings beside an A2L, the definition's and the `extern`'s, and has to see which of the two is the odd one.
2. **The toolbox has a warning of its own for it, `elf-extern-conflict`.** `elf-type-conflict` is an error and leaves the variable out, since no one description of it is right. Here one is, the definition's, and it is described. Beside an A2L it is `elf-mismatch`, which names already a consumer's `extern` that leaves out `volatile`. Cost: a project that ignores `elf-mismatch` for one of the two hides the other.
3. **`const` and `volatile` are no part of this finding.** Beside an A2L a declaration is held to the qualifiers of the description as before, in a finding of its own. The toolbox says nothing of them, as before: code that gives a unit a read-only view with `extern const` means it. Cost: the toolbox does not say that an `extern` leaves out `volatile`.
4. **The enumerators of an enum are not compared, in either command.** An integer of its size is right C for an enum, and a unit that lists other enumerators still reads the number that is there. The toolbox prints the definition's. Cost: a unit built against an older list of an enum is not named.
5. **One finding for each line of the source that is wrong**, naming the units it was compiled into: that is what a reader has to mend. A header in two hundred units is one finding, and one wrong line pasted into three files is three. A line is told by its file and not by the path a unit gives it, which starts at the directory the unit was compiled in: `../inc/old.h` of one and `../../inc/old.h` of another may be one file, and `decl.h` of two directories is two. Cost: a line that a unit's debug information does not state is told with the others that state none.
6. **An array without a length is compared by its elements**, and by the dimensions that are stated. C calls `float Table[]` and `float Table[8]` one type, so its missing length is no difference. The definitions of a variable are compared the same way, where a unit leaves the length out. Cost: `extern uint8_t Block[];` over a structure is named, which some code writes to read the structure as bytes; C leaves it undefined.
7. **A declaration that states another linkage name is left out.** `__asm__("Raw_Gain")` makes it one of the symbol `Raw_Gain`, whatever its name in C. Cost: it is held to no variable at all, `Raw_Gain` included.
8. **Nothing is said where it is not certain which variable the `extern` means:** where the image has globals of the name at two addresses, which a tool makes by hiding the symbols of a module, a prefix chooses one of them and the `extern` belongs to either. Cost: a wrong `extern` in such an image is not named.

## Left open

- **clang does not record an `extern`**, so its images say nothing of one, right or wrong. gcc records those a unit uses.
- **Two pointers count as one type, whatever they point to, and so do two unions**, here as between two definitions. DDD describes neither, and the reader does not look into them.
- **An `extern` written inside a function is not read.** gcc puts it inside the function's entry, and the reader looks at the top of a unit, for the variables as for these. Reading every function of an image for it would cost most of the time a large image takes.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | a4717d42 | The head of [the plan before this one](2026-12-26-clang-images.md), whose gate is in it: 15533 passed, 100 % |
| 1 | bdee4bcc, 6e83a56d | The fixture image `externs-disagree`, and the reader: a declaration is told by the unit it lies in and by the symbol it means, and an array without a length says what it is of |
| 2 | dfb064f9 | `declared_apart`, one finding for each wrong line |
| 3 | fb766977 | `elf-mismatch` beside an A2L, with sections 4 and 6 of the specification, the pages and the changelog |
| 4 | e1a74f50 | `elf-extern-conflict` in the toolbox, with section 7.3 and its pages |
| 5 | 5960813a, f7dc744d, 209d0224 | What the checks of real programs brought up: one line named by two paths was told twice, seven lines no test held, and row 6 of the table above |
