# Reading the Images clang Writes

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `ddd generate a2l --image` and `ddd tool from-elf` give every variable of an image clang built with `-Oz`, `-O3` or `-flto` its address and its type, and say so where two units of any image give one variable two types.

**Architecture:** three things clang writes are read where the reader meets them, in `ddd.elf`: a type that lies in another unit, a location that is a block's address and an offset, and a variable whose symbol was renamed. Which descriptions are of one variable, and whether they agree on its type, moves into a module of its own, `ddd.image_types`: it walks two types side by side to the first place where they differ, and a finding quotes each unit there.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pyelftools 0.32 or newer, pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages, Docker for the images (clang 19.1.7, lld 19, gcc 14.2, GNU ld and gold 2.44).

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 4 (`elf-mismatch`), 6 and 7.3.

## What this answers

The third fix of the review of the code against the specification, made on 2026-12-25. The maintainer asked for it on 2026-12-26, with its one decision: two units that give one variable two types of one size are reported.

| | Today | Asked |
| --- | --- | --- |
| 1 | clang puts variables a function uses together into one block (`-O3` and `-Oz`, for ARM) and states each as "the block's address, plus 4". The reader takes an address alone: `Torque`, really at `0x3017c`, reaches the A2L at address 0, with a warning that calls its location not a fixed address | the address the symbol table has |
| 2 | Under `-flto` a type two units share is written once, and the second unit refers to the first one's. The reader looks inside the unit it is in: the image is refused, or read, by which variable is asked for first | read, whatever the order |
| 3 | `unsigned int Gain` in one unit and `float Gain` in another, one weak: the first unit by name is taken without a word | `elf-type-conflict` in the toolbox, and `elf-mismatch` beside an A2L, naming both |

Building the first two with real clang showed what else stands in the way of the same images. It is part of this:

| | Today |
| --- | --- |
| 4 | Link-time optimisation renames a `static`: its symbol is `Count.5` or `Count.llvm.7`, and its debug information says `Count`. A structure reduced to its one member becomes `Box.0`, a `static` one without that optimisation too. The tool says that the linker discarded it |
| 5 | A block the linker dropped sits at 0, and its second variable at 4: read by the variable's address, it is one the linker kept |
| 6 | Linked with `-Wl,-x`, gold and lld drop the symbols of the statics and keep those of hidden variables as local ones: one hidden variable, and every `static` counts as discarded. gcc's images do the same |
| 7 | A variable whose first unit was built with `-g1` is refused for want of a type that the second unit states |
| 8 | Link-time optimisation keeps one definition of two, and the unit of the other still describes the variable, without an address: the tool asks for a unit prefix, though there is one variable |
| 9 | Two variables of one name at one address, one on each page of an overlay, are told apart by nothing the tool keeps of the symbol table: the first is printed with the second's initial value |

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/clang-images`, cut from `e2d16fb3`, the head of [#112](https://github.com/Sauci/ddd/pull/112), which is open. The main checkout and the other worktrees are not touched.
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A finding is asserted by its whole message.**
- **An image the reader reads today is read the same**, but for a variable whose types two units dispute: same descriptions, same A2L, same findings.
- **An image is untrusted input:** whatever it holds is read, or refused as a usage error that names it.
- **The images committed today stay byte for byte what they are** where their sources do.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Code <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

Images a user is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **One type that gcc and clang, or two versions of DWARF, spell differently** (Task 4). An array of a typedef'd array, `const` on the array or on its element: no conflict.
2. **A `static` of a function, which gcc names `Count.0`, beside one of the file** (Task 3). Each symbol answers for its own address.
3. **Two `static`s of one name whose equal bytes the linker keeps once** (Task 5). They are two variables, and a prefix chooses.
4. **A glob over a large image** (Task 5). Types are compared only where two units describe one address.
5. **A definition link-time optimisation dropped in favour of another unit's** (Task 5). The one with an address is the variable.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/elf.py` | what clang writes: the unit that holds an entry, a block's address, a renamed `static` | 1 to 3 |
| `src/ddd/image_types.py`, new, of the `analysis` layer | a type in words; whether the units of an image agree on a variable | 4 |
| `src/ddd/addresses.py`, `src/ddd/agreement.py` | the unit whose description stands for the variable; the words of `elf-mismatch` | 4 |
| `src/ddd/toolbox/selection.py` | which descriptions are of one variable; the words of `elf-type-conflict` | 5 |
| `docker/build_elf_fixtures.py`, `tests/fixtures/elf/` | real images of each: blocks kept and dropped, `-flto` in full and thin, pairs of units of one size | 1 to 5 |
| `tests/test_elf.py`, `tests/test_image_types.py`, `tests/test_addresses.py`, `tests/test_image_agreement.py`, `tests/test_toolbox_from_elf.py`, `tests/test_elf_fixtures.py`, `tests/test_layers.py` | the tests | 1 to 5 |
| `SPEC.md`, `docs/`, `CHANGELOG.md` | what a user reads, with the task that changes it | 1 to 5 |

## Interfaces Between Tasks

```python
# ddd.elf, Task 1
class Unit(Protocol):
    def holding(self, entry: Entry) -> Unit
        # the unit `entry` lies in, which is another one where a reference crosses units

# ddd.elf, Task 2
def _address(value: Any, unit: Unit) -> tuple[int | None, int, str]
    # the address of the block a location names, the offset in it, and why there is neither

# ddd.elf, Task 3
Image.renamed: dict[tuple[str, int], str]       # the symbol of a variable clang renamed, by the
                                                # name in C and the address
def Image.symbol_of(name: str, address: int) -> str
def Image.symbol_size(name: str, address: int) -> int | None    # where the table states one
Image.objects, Image.local_objects              # a renamed one is here under its name in C too;
                                                # local_objects is empty where the link dropped the
                                                # symbols of the statics
def without_symbol(name: str, address: int) -> str      # why a symbol the table lacks is lacking
DROPPED: str          # Variable.missing of a definition clang's link-time optimisation dropped
Unsupported.of: CType | None    # what an _Atomic type is of
Unit.producer: str    # the compiler, as the unit names it

# ddd.image_types, Task 4
class Peeled          # core, dimensions, const, volatile, typedef; stated: whether a unit says what
                      # the type is
def peeled(ctype: CType, *, atomic: bool = False) -> Peeled     # atomic: _Atomic is peeled off too
def kind_of(core: CType) -> str | None          # moved from ddd.agreement
def counted(count: int, what: str) -> str       # "1 byte", "2 bytes"
def listed(parts: Sequence[str]) -> str         # joined by commas, the last by "and"
class Apart           # said: each description and its words; accounts; symbol
def fullest(variables: Sequence[Variable]) -> Variable
class Comparison(*, enumerators: bool)          # one for a run: a pair of structures is walked once
def described_apart(variables: Sequence[Variable], image: Image, comparison: Comparison) -> Apart | None
    # `variables`: the descriptions of one variable, one of them at least with an address
Held.link: str        # what SYMBOL_LINK names
Placed.apart: dict[str, tuple[Variable, Apart]]     # by the name of each variable asked for whose
                                                    # units do not agree, placed or not

# ddd.image_types, Task 5
def globals_of(external: Sequence[Variable]) -> list[list[Variable]]     # by the variable
def alike(first: Variable, second: Variable, comparison: Comparison) -> bool     # one declaration
```

---

### Task 1: A type that lies in another unit

- [ ] **Step 1: The failing tests.** With doubles: a type, a structure's members, an enum's enumerators and a file index read through the unit that holds them. With the new image `clang-lto` (two units, one structure, whose header has another index in each file table): both orders of asking, the member and its declaration's line.
- [ ] **Step 2: `Unit.holding`**, asked in `_Types.inner` and in `_declared`.
- [ ] **Step 3: The words, and commit.**

### Task 2: A variable in a block

- [ ] **Step 1: The failing tests.** With doubles: `addr` and `addrx` with an offset, two offsets, an offset before a piece; a block at 0 and at all ones, with and without a symbol of the variable at its own address. With the new image `clang-merged` (`-Oz`, Cortex-M4, one block kept and one dropped): every address is its symbol's, every initial value the source's, the dropped ones say that the linker discarded them, and `--image` places a member of a structure in a block.
- [ ] **Step 2: `_address`** and the test of the tombstone.
- [ ] **Step 3: The words, and commit.**

### Task 3: A `static` whose symbol was renamed

- [ ] **Step 1: The failing tests.** On `clang-lto` and on thin images linked by lld with `-Wl,-x` and by GNU ld: each `static` is described with its value; one the linker did discard still is not.
- [ ] **Step 2: The symbol table read once**, into what `Image` states of it.
- [ ] **Step 3: The words, and commit.**

### Task 4: Two types of one size, beside an A2L

- [ ] **Step 1: The failing tests.** `ddd.image_types` on its own: every row of what counts and what is seen through, as two types and the words that differ. `elf-mismatch`: both types named, held to neither. A unit without a type is no second description, and the unit that has one stands for the variable.
- [ ] **Step 2: The module**, with what `ddd.agreement` had of it, and `described_apart` in it.
- [ ] **Step 3: The words, and commit.**

### Task 5: Two types of one size, in the toolbox

- [ ] **Step 1: The failing tests.** `elf-type-conflict` for a scalar, an array, a structure's member, an enumerator, an enum beside an integer; two statics at one address; a dropped definition; pairs of one size in `units-disagree`.
- [ ] **Step 2: `ddd.toolbox.selection`.**
- [ ] **Step 3: The words, and commit.**

### Task 6: Verification

- [ ] **Step 1: The gate**, whole, in the background, then ruff, the format, mypy and the documentation build.
- [ ] **Step 2: Each new branch ablated** in a scratch worktree, `__pycache__` cleared: a test dies, and the unmutated copy passes.
- [ ] **Step 3: The review's own instruments** over the finished code: random projects built by clang in eight ways and by gcc, held to the addresses, the masks and the types the compiler states of itself; pairs of units with one type exchanged; damaged images.
- [ ] **Step 4: One independent reviewer** over the whole branch, given the specification and not this plan's conclusions.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **Two descriptions are of one type where DDD would state one declaration from either, names aside.** Typedefs, tags, the spelling of a base type, a member's own qualifiers and the nesting of arrays are seen through; the encoding and the size of an element, the shape, `const` and `volatile` on the variable, and the name, place, width and type of each member count. C asks for more in places, a structure's tag say, and nothing DDD writes would tell. Cost: the names in a description still depend on the unit, and a prefix chooses them.
2. **An enum beside an integer of its size is two types in the toolbox and one beside an A2L.** C calls the two compatible, but only one of them states the enumerators the toolbox prints; the A2L has its enumerators from the description. The same goes for two lists of enumerators. Cost: a weak default written as a plain integer, over an enum, has to be written as the enum before the tool describes it.
3. **Two `static`s at one address are one variable where they are described alike, and two otherwise.** The linker keeps equal constants once, whatever their types, and calling that a conflict would be untrue; described alike, it does not matter which is printed. Cost: two statics of two sizes at one address, which an overlay can make, are `elf-symbol-ambiguous` where they were `elf-type-conflict`.
4. **The dot is what tells a renamed symbol**, not its binding: GNU ld leaves a `static` that thin link-time optimisation renamed global, gold and lld make it local. No C identifier holds a dot. The first writing of this ruling said that an external is never renamed, which is untrue: link-time optimisation reduces a global structure to its one member as well (`Box.0`), so both are looked for. A symbol of the variable's own name goes before a renamed one at the same address. Cost: none known.
5. **`SYMBOL_LINK` names the symbol the image has**, `Count.5` and not `Count`, since it is there for a tool to find the variable in the image's symbol table again. Cost: the name changes with the build, as the address does.
6. **The size of a renamed symbol is held against the description, as any other's.** The first writing of this ruling excepted it, for fear that `Box.0` is what is left of a larger structure. In 280 images for seven targets each of the 1,372 renamed variables that have an address has a symbol of its own size, and none of the 1,960 reduced to a part of themselves has an address. Cost: none known.
7. **The symbols of the statics are there where the table has both a local object symbol and a file symbol.** A local object symbol by itself may be the linker's own or a hidden variable's, which is what row 6 tripped over. Cost: an image whose file symbols were stripped and whose local ones were not is read by the addresses alone.
8. **What one unit leaves out contradicts no other**, and is not quoted: the variable without a type of `-g1`, a structure declared and never defined. The first unit that leaves nothing out stands for the variable, or, where each leaves something out, as the length of a structure's last array, the first that gives it a type. `_Atomic` is one of these: DWARF has a word for it from version 5 on, so a unit built at version 4 says nothing by leaving it out. What an atomic type is of is held as if it were not atomic, and so is a qualifier on either side: gcc nests `volatile` and `_Atomic` in either order, by what else the unit declares, so one declaration of a header is stated in both ways in one image. A path sees through it as through any qualifier, so that the members of such a structure have their addresses under DWARF 5 as under DWARF 4, which they had not. How large an `_Atomic` type is DWARF does not say, and clang makes one of 3 bytes 4 large, where gcc adds nothing: that is left out, and a plain description stands for the variable before an `_Atomic` one, whichever is linked first. Cost: an `_Atomic` definition beside a plain one of its type is described as the plain one, and nothing is said of it.
9. **A definition without a location beside one that has an address is that one's variable, where clang's link-time optimisation dropped it.** That is how it leaves the loser of two definitions, and the loser's unit describes the winner, by its prefix as well. It is not so where the linker discarded a definition, which is a variable of its own: a tool can make the symbols of a module local before it is linked. Nor where gcc removed one: gcc does so to a program it is given whole, where the variable was for no other, and its link-time optimisation is refused before this is asked. Beside two addresses the dropped one is of neither, since nothing says for which it was dropped. Cost: a definition clang dropped for want of a reader, beside a global of the same name in another module, is taken for the other's, and named if their types differ.
10. **Sizes are told first, in today's words.** Where two units differ in size, whatever else differs, the finding says the sizes, and the one the symbol table states beside them. Cost: none known.
11. **A member is quoted at its place in the structure that holds it**, as the warnings of the layout count it, and not from the start of the variable. Cost: a member deep in a variable takes its reader a sum.
12. **A member of a variable with two types is placed where every unit that has it puts it at one place**, and nowhere where two put it at two. By the first unit alone, its address depends on the order of the link, and may be another member's. By the unit whose size is the symbol's, a stale header that is the larger one wins under `-fcommon`. Placing nothing of the variable loses the members nobody disputes. Cost: a header that swaps two members leaves both out of the A2L, each with its reason, until it is mended.
13. **No member is placed past the end the symbol table states for its variable**: what lies there is another variable. It was, before, in one order of the link, and ruling 12 would have made it so in both. Where two units give the member two sizes at one place, one that ends inside the variable is enough, and a member whose type states no size, as a union, has to start inside. The end is asked only where the descriptions and the symbol do not agree, so an image whose units do is read as before. Cost: none known; a symbol that states no size, as one written in assembly, bounds nothing.
14. **A symbol without a type is a variable's where it states a size.** gcc for Arm writes those of the statics that start at zero so, at `-O0`, and a label states none. Cost: none known.

## Left open

- **An image linked with `-flto` and `-Wl,-x` holds no symbol of most of its external variables either**, and those are not placed: that optimisation makes them local before the linker drops the local ones. The build page says so.
- **`elf-mismatch` is still one finding per member**, which the specification calls one per variable: a decision the review put to the maintainer.
- **A consumer's `extern` is held to the qualifiers of its kind and to nothing else**, as before: `extern float Gain;` beside `unsigned int Gain;` passes, in the toolbox without a word and beside an A2L too, which the page on adopting DDD says. Whether its type is to be compared is the maintainer's to say.
- **Of two constants of one content clang keeps one**, and states the address of the kept one for the other as well, which has no symbol: `elf-no-storage` and `address-missing`, as before, for a reason that now names this beside the linker's discarding. Nothing in the image tells the two apart.
- **The elements of an array of `_Atomic` structures have no address where the image states DWARF 5**, as before, since it leaves out how large one is. Under DWARF 4 the image states the plain element, and where clang made it larger, as it does one of 3 bytes, the elements past the first are placed as if it had not: of a variable the finding is then that its symbol has another size, and of an array inside a structure there is none. Where two units each call another part of one variable `_Atomic`, which no program met so far does, an element may have its address in one order of the link alone.
- **gcc states a `const volatile` variable as `volatile` alone** in a unit that declares both a `const _Atomic` and an `_Atomic volatile` of the variable's type before it, at either version of DWARF; clang does not. Such a unit beside one that states the variable whole is two types, and nothing in the image says which is the compiler's fault. Before, the first unit's was taken.
- **A variable that every unit gives another type costs the square of their number**: 3,000 units with 3,000 types take 26 seconds beside an A2L, where they took 1.4. No program does that, and one header in any number of units costs one comparison each.
- **A structure that ends in a flexible array member, with an initialiser for it**, is as large as its symbol and larger than its type: told as two sizes, as before.
- **A definition link-time optimisation dropped for one of a unit built without `-g`** is said to have lost its storage to it, which is so of that definition, and nothing says that the image holds the other. The variable is refused either way, as before.
- **Types that nest or chain about a thousand deep** end the reading of an image in python's own error, exit 2, as before: a chain of 3,000 typedefs does. No image met so far comes near it.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | e2d16fb3 | The head of [the plan before this one](2026-12-25-one-enum-one-list.md), whose gate is in it: 15258 passed, 100 % |
| the images | 47e333c9 | Done. Four of clang's, at `-Oz` for Arm and under `-flto` whole, thin and thin with `-Wl,-x`; one of gcc's without the symbols of its statics; six more names in `units-disagree`. Rebuilt, the images of before are byte for byte what they were, but for the two of `-gsplit-dwarf`, which hold the name of a temporary folder and were left alone |
| 1 | d985365d | Done. Five tests with doubles failed first, in the words a real image is refused with; those over the real image came after |
| 2 | e7b06625 | Done. Fourteen tests failed first; the controls, a location with a piece and one of a pointer, held before |
| 3 | fbe6fc09 | Done. Twelve tests failed first, and one for `SYMBOL_LINK`. Two of the twelve are not about renaming: a local symbol of the linker's own made every `static` of an image linked with `-Wl,-x` count as discarded, gcc's too. One program built by clang in 72 ways, for Arm and x86-64, at every level, with link-time optimisation whole, thin and off, then had every variable with storage at its symbol's address |
| 4 | a974682c | Done. The tests of the module were written before the module; 21 of the placement and the comparison failed first. A type is not put into words whole, as the first writing of this plan had it, but walked beside the other: a finding has to say where two structures differ |
| 5 | 0e93ffc9 | Done. 29 tests failed first. Which descriptions are of one variable had to be settled before their types, and both commands ask it now; five tests of that came after the code, and five mutations of it die of them |
| 4 and 5, the words | e648d644 | Done. Section 7.3 says what one type is, and the others refer to it. Three tests of the words failed first |
| 6, pairs of definitions | e648d644 | 18 pairs of units that define one name, by gcc and by clang in four ways, linked in both orders: the 12 that differ in what counts are named with what differs (11 by gcc, which gives an array without a length the length of the other), the two statics of two types ask for a prefix, and the other 5 are described. Under link-time optimisation the order of the link chooses the definition that is kept, and the name of a structure goes with it: the specification now says that the unit that describes a variable is one that states its address |
| 6, one header in many builds | e648d644 | 54 variables of as many types, each defined in 21 units: gcc and clang, DWARF 2 to 5, strict and not, C17 and C23, at three levels of optimisation, linked with `-fcommon` for x86-64, Arm and PowerPC. One was told as two types, `_Atomic`, which ruling 8 answers since |
| 6, a member two units disagree on | 733ee5a9, 92e8773c, 7e46b156, 864fc870 | Done. Placed by the first unit alone, a member had another member's address in one order of the link, and the first answer to that gave it the next variable's in both. Each step failed a test first. The instrument that found the last two takes what is right from the compilers: each unit holds, for every member, a constant in which that member is all ones. 7,200 images of 1,200 programs, linked in both orders, had 551,811 members at their place, 191,082 disputed ones and 30,768 past the end without one, and none wrong |
| 6, `_Atomic` | b74d0cbe, e93dfb9c | Done. Twelve tests failed first. One declaration, `volatile _Atomic uint32_t`, was two types to a program of gcc's, and an `_Atomic uint32_t` one type with a `float`. Under DWARF 5 no member of an `_Atomic` structure had an address, before this plan either, nor had its unit a say in where a disputed member lies. Such structures whole, nested and in arrays, in 2,160 images where one unit uses the word, had every member where `offsetof` of the compilers puts it, or nowhere; in 720 more where both use it none was wrong, and of some 40,000 asked in both orders of the link 1,510 were placed in one alone. 18 members are not in that count: they lie in elements of an array that clang pads and DWARF 4 states without the padding, so that they may be placed wrongly. *Left open* has both |
| 6, the review | cfa9a68b to b1a81078 | An independent reviewer read the branch at `deecad28` and held it to images of its own: nine findings, each reproduced here before it was answered. Eight are mended: a disputed member placed by the first unit, structures nested 600 deep that ended in python's own error, a type called two for its `_Atomic`, a prefix that names the unit of a dropped definition, a `static` without a type in the symbol table, a program gcc is given whole, and words. The ninth, the type of an `extern`, is the maintainer's to decide and in *Left open* |
| 6, the second look | a80c9639, c5d1ec62, b74673ee | The same reviewer followed the branch from `b1a81078` to `e93dfb9c`, over some 22,000 images of its own. One finding was a step back from master: an image without a line table was refused for a plain number, since a copy of a variable read all of it. Two tests failed first. Of 132 changes to the new code it made, five passed every test, and have a test each now. Five sentences were untrue of some image. The rest is in *Left open* |
| 6, the ablation | 705b1552 | Done. 268 changes to the new code, one at a time, over the six test files of the images: 263 are noticed, and the other five make no difference to what the program does. All of them were made again on this commit, since one that had been noticed was not after a later change: the test had stopped testing its sentence, and does again (`b58ae7cc`). Made on the lines as they are now, one more showed a gap, which `705b1552` closes |
| 6, the instruments | b74673ee | Done. 26,000 images of two units whose header differs in one thing, or in nothing that counts, `_Atomic` among it, built in ten ways by gcc and clang, with link-time optimisation and without: every finding, and the words of it, as worked out apart. The instruments of the code review over images of gcc, and two of them over 2,900 of clang's: as before. 40,000 damaged images: an answer or a refusal of each, the slowest in 0.2 s |
| 6, a large program | 705b1552 | Done. 400 units that define 500 variables of 60 structures under `-fcommon`, 200,000 descriptions: placing them all takes 18.0 s where it took 15.4, and `from-elf` 3.2 s where it took 0.6. With one object of an older header it is the same |
| 6, the gate | 705b1552 | Done. 15533 passed, 100 % line and branch, on python 3.14; on 3.12 the nine files that read an image or drive the command line, 2257 passed, in a local image whose `PYTHONUNBUFFERED` was emptied, since one test of a closed pipe fails with it set, without this branch too; ruff, its format, mypy, and the documents with warnings as errors |
