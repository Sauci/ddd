# Warning of an `extern` of Another Type

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `ddd tool from-elf` and `ddd generate a2l --image` warn where a unit's `extern` gives a variable another type than its definition has.

**Architecture:** the reader lists already what each unit declares of a variable another one defines (`Image.declarations`), and `ddd.image_types` walks two types side by side to the first place where they differ. The two meet in one function of `ddd.image_types`, which both commands ask, so that they judge an `extern` by one rule and in one sentence. The reader learns four things about a declaration it gets wrong today: which unit makes it, which symbol it means, whether one variable alone can be meant, and what an array declared without its length is an array of.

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

class Image:
    declarations: tuple[Variable, ...]
        # of every name that the units define as one global
    undescribed: Mapping[str, frozenset[int]]
        # of each of those names, the sizes of its symbols that no unit describes
    def may_be_of_another(self, declaration: Variable) -> bool
        # whether one of those symbols may be of the variable the declaration means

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
                   comparison: ExternComparison) -> list[DeclaredApart]
        # one for each line of the source that declares it otherwise

class Comparison:               # of two definitions, as it was
    def __init__(self, *, enumerators: bool) -> None

class ExternComparison(Comparison):     # of a definition and an extern
    def __init__(self, numbers: Container[str] = ()) -> None
        # the parts of the variables that the description states a number for, V, V.on and
        # V.cell[0].on, spelled as the A2L names them; none in the toolbox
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

1. **An `extern` is held to the definition, and not to the description.** It is wrong C whatever a description says, and one sentence serves both commands. Held to the description, a wrong header that the definition and every consumer include would be told once for each unit, for one mistake. Where the definitions do not agree among themselves that is what is told, and no `extern` is held to either. Cost: where the definition is what is wrong, the reader gets two findings beside an A2L, the definition's and the `extern`'s, and has to see which of the two is the odd one.
2. **The toolbox has a warning of its own for it, `elf-extern-conflict`.** `elf-type-conflict` is an error and leaves the variable out, since no one description of it is right. Here one is, the definition's, and it is described. Beside an A2L it is `elf-mismatch`, which names already a consumer's `extern` that leaves out `volatile`. Cost: a project that ignores `elf-mismatch` for one of the two hides the other, and a `STRICT` build that passed stops at a header nobody had looked at.
3. **`const` and `volatile` are no part of this finding.** Beside an A2L a declaration is held to the qualifiers of the description as before, in a finding of its own. The toolbox says nothing of them, as before: code that gives a unit a read-only view with `extern const` means it. Cost: the toolbox does not say that an `extern` leaves out `volatile`.
4. **Two types that read the same bytes alike are one where one of them is an `extern`'s:** an enum and the integer of its size and sign, whatever the enum lists, and a boolean and the unsigned integer of one byte, which AUTOSAR's own code has for a boolean. An image does not say of such a byte whether it is a flag or a number, and a description does: beside an A2L an `extern bool` of what the description states a number for is named. Two definitions are compared as before. Cost: a unit built against an older list of an enum is not named, nor, in the toolbox, one that takes a number for a flag.
5. **One finding for each line of the source that declares a variable so, and for each type where a macro has the line declare several**, naming the units it was compiled into, five of them and how many more there are: the line is what a reader has to mend. A header in two hundred units is one finding, and one wrong line pasted into three files is three. A line is told by its file and not by the path a unit gives it, which starts at the directory the unit was compiled in: `../inc/old.h` of one and `../../inc/old.h` of another may be one file, and `decl.h` of two directories is two. Cost: a structure that a header has out of date is told at each variable declared with it, forty times for forty; and a line that a unit's debug information does not state is told with the others that state none.
6. **An array without a length is compared by its elements**, and by the dimensions that are stated. C calls `float Table[]` and `float Table[8]` one type, so its missing length is no difference. The definitions of a variable are compared the same way, where a unit leaves the length out: `int Table[];` beside `float Table[8];`, which `-fcommon` links, is `elf-type-conflict` now, where it was passed over. Cost: `extern uint8_t Block[];` over a structure is named, which some code writes to read the structure as bytes; C leaves it undefined.
7. **A declaration that states another linkage name is left out.** `__asm__("Raw_Gain")` makes it one of the symbol `Raw_Gain`, whatever its name in C. Cost: it is held to no variable at all, `Raw_Gain` included.
8. **An `extern` is held to a definition only where it can be of no other variable**, by its type and by its qualifiers. A tool can make the symbols of a module local before it is linked, as a library is delivered that keeps its names to itself, and the application may have a global of the same name. Nothing in the image says which of the two a unit was given. So nothing is held against an `extern` whose name the units define as two globals, whether the linker kept both or one. What a compiler left out of its unit is no second one, no other unit having been given it. Often one of the two alone is described, the other's unit being built without `-g` or written in assembly, and of that one there is a symbol, which says of its type the size, if anything. So a symbol of the name that no unit describes counts as well, at another address or undefined, a local one as a global one, unless it is a function's or its size is another than that of the `extern`'s type, which would be wrong of that variable too. The reader notes the sizes, and a type is asked for only where there is one to hold it to, so that opening an image still builds none. Cost: a wrong `extern` of such a name is not told. A symbol that silences one is far more often of a `static` in a library without `-g`, which no unit was given, and that costs little: of 26 wrong ones in a program linked with a static glibc one is not told. An image that holds a boot loader built without `-g` with the same 40 variables costs all 40.
9. **A type of C++ that the reader does not take apart contradicts nothing where one of the two is an `extern`'s:** a class, and a structure with a base class or a static member, which one header may give a unit of C as a plain structure, or as the number a `std::atomic` is of. A `char16_t` or a `char32_t` is the unsigned integer it is in C. Between two definitions both count, as before. Cost: a unit of C that gives such a variable another type or size is not named.

## Left open

- **clang does not record an `extern`**, so its images say nothing of one, right or wrong. gcc records those a unit uses.
- **Two pointers count as one type, whatever they point to, and so do two unions**, whatever they hold and however large they are, here as between two definitions. DDD describes neither, and the reader does not look into them.
- **An `extern` written inside a function is not read.** gcc puts it inside the function's entry, and the reader looks at the top of a unit, for the variables as for these. Reading every function of an image for it would cost most of the time a large image takes.
- **An `extern` whose own variable left no trace in the image is held to the other one of its name**, a false alarm where the two differ. The variable is in a unit without `-g`, and the linker dropped it with all the code that used it, or its symbol was renamed (`objcopy --redefine-sym`, `ld --wrap`) or left out (`-Wl,-x`); or the `extern` is weak and nothing defines it.
- **Nothing says that an `extern` was passed over**, as all of those are whose names a boot loader has as well that is linked in without `-g`. The toolbox and `--image` could say how many.
- **An `extern` that fits neither of two variables of its name is not told where units describe both**, though it is wrong of either. Where they describe one alone it is held to that one, its qualifiers as well, whichever it is of.
- **One structure of C to which the description gives two types**, with a flag in one and a number in the other for the same member, is judged by the first of its variables, since the members of a pair of structures are walked once.
- **A thread-local `static` silences an `extern` of its name and size**, though a unit describes it: it has no address by which its symbol is known to be of it.
- **A unit whose code the linker dropped is told as well.** Its line of the source is wrong, and no code compiled with it is in the program.
- **An older mistake about the same images, not touched here:** `ddd generate a2l --image` takes the address of a variable from the unit that describes it. Where a module's `Gain` was made local and the application's own is in a unit without `-g`, the A2L gets the module's address for the application's `Gain`, and nothing is said where the two are of one type. `tests/fixtures/elf/module-localized.elf` holds the case, `Module_Undescribed`.
- **The time a large image takes in the toolbox.** `from-elf` reads what every unit says of a variable now, as `generate a2l --image` did before: an image of 900 units and 7 MB takes it 9.4 s, where it took 2.8, and 960 MB of memory, where it took 440. One structure of 200 members, defined in 100 units and used in 200 others, takes either command 13 s, where they took 1.4 and 2.4.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | a4717d42 | The head of [the plan before this one](2026-12-26-clang-images.md), whose gate is in it: 15533 passed, 100 % |
| 1 | bdee4bcc, 6e83a56d | The fixture image `externs-disagree`, and the reader: a declaration is told by the unit it lies in and by the symbol it means, and an array without a length says what it is of |
| 2 | dfb064f9 | `declared_apart`, one finding for each wrong line |
| 3 | fb766977 | `elf-mismatch` beside an A2L, with sections 4 and 6 of the specification, the pages and the changelog |
| 4 | e1a74f50 | `elf-extern-conflict` in the toolbox, with section 7.3 and its pages |
| 5 | 5960813a, f7dc744d, 209d0224 | What the checks of real programs brought up: one line named by two paths was told twice, seven lines no test held, and row 6 of the table above |
| review | 29bee61d, 9aa65c1e, 1e5b4b3f | An independent reviewer found false alarms of four kinds, each measured on images: AUTOSAR's `boolean` beside C's own, a class of C++ beside its view in C, a `char16_t`, and a name two globals had before the link. The last has an image of its own, `module-localized.elf`, and moved the rule from the toolbox into the reader, so that both commands follow it |
| review | c1b74dd5 | What the pages said and the tool does not do: which lines are one finding, and what is not compared. The place of the definition is a note of its own beside an A2L |
| review | 7783ca52, e3c14cc7, 35076ccb | Five mutations no test held, and the path of a file, which was put together again for every member of a structure |
| review | fa456cc9 | The reviewer's second look. The first fixes had changed as well how two definitions are compared, so that a class of C++ beside a `float`, which `-fcommon` links, was described as the `float`. An `extern` has a comparison of its own now |
| review | 34d2eee4 | An `extern bool` of a number was passed over beside an A2L too, where the description says which of the two it is |
| review | 0c5a9dd5 | A `static` of a library without `-g` silenced every `extern` of its name, and a symbol that is only asked for did not. A symbol counts by its size now (ruling 8) |
| 5 | 62a058dd | The kind of a type was asked for twice in each comparison: 17 s, where it takes 13, for the structure of 200 members under *Left open* |
| 5 | c99cb866, d1a91c99 | A sentence of section 7.3 that said what does not count and not why, and a mutation no test held |
| 5 | d1a91c99 | The checks again, over 0c5a9dd5, and a shorter round over 62a058dd. Generated programs, 1,380 images of gcc for six targets, at DWARF 2 to 5 and three levels of optimisation, and of clang: the 50,490 wrong lines are told and no other, and beside an A2L the 9,360 as well that take a number for a flag. Such programs linked with a module whose symbols were made local, 450 images: all 14,660 wrong lines are told of the names that one side has alone, 4,294 of the 16,780 of names that both have, and 15 right ones, each of an `extern` whose own variable left no trace. 38,000 damaged images: each is answered or refused. Real programs of 9, 19, 59 and 113 units: one has four wrong lines, which are told, and the description and the A2L of each are what they were. 4,201 images are read as before this branch. Of 234 mutations of the lines it changes five live, none of which changes an answer. The gate: 15797 passed, 100 % |
