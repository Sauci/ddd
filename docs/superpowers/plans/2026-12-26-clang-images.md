# Reading the Images clang Writes

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `ddd generate a2l --image` and `ddd tool from-elf` give every variable of an image clang built with `-Oz`, `-O3` or `-flto` its address and its type, and say so where two units of any image give one variable two types.

**Architecture:** three things clang writes are read where the reader meets them, in `ddd.elf`: a type that lies in another unit, a location that is a block's address and an offset, and a `static` whose symbol was renamed. What a variable's types come to moves into a module of its own, `ddd.image_types`, which puts a type into words: two descriptions are of one type where their words are the same, and a finding quotes the first words that differ.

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
| 4 | Link-time optimisation renames a `static`: its symbol is `Count.5` or `Count.llvm.7`, and its debug information says `Count`. The tool says that the linker discarded it |
| 5 | A block the linker dropped sits at 0, and its second variable at 4: read by the variable's address, it is one the linker kept |
| 6 | Linked with `-Wl,-x`, gold and lld drop the symbols of the statics and keep those of hidden variables as local ones: one hidden variable, and every `static` counts as discarded. gcc's images do the same |
| 7 | A variable whose first unit was built with `-g1` is refused for want of a type that the second unit states |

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
Image.local_objects   # also a renamed static, under the name before the dot, whatever its binding;
                      # empty where the link dropped the symbols of the statics
Image.object_sections # the same

# ddd.image_types, Task 4
class Peeled          # core, dimensions, const, volatile, typedefs
def peeled(ctype: CType) -> Peeled
def kind_of(core: CType) -> str | None          # moved from ddd.agreement
def stated(ctype: CType) -> bool                # whether a unit states the type at all
def outline(name: str, ctype: CType, *, enumerators: bool) -> tuple[str, ...] | None
class Apart           # variables, accounts, symbol
def described_apart(variables: Sequence[Variable], image: Image, *, enumerators: bool) -> Apart | None
    # `variables`: the descriptions of one external name at one address
Held.apart: Apart | None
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
3. **Two `static`s are two variables at one address as well.** The linker keeps equal constants once, whatever their types, and calling that a conflict would be untrue. Described alike they are described once, as today. Cost: two statics of two sizes at one address, which an overlay can make, are `elf-symbol-ambiguous` where they were `elf-type-conflict`.
4. **The dot is what tells a renamed `static`**, not the binding of its symbol: GNU ld leaves the ones thin link-time optimisation renamed global, gold and lld make them local. No C identifier holds a dot, and an external is never renamed. Cost: none known.

## Left open

- **An image linked with `-flto` and `-Wl,-x` holds no symbol of its external variables either**, and none is placed: the tool says that the symbol table holds no object of the name, which is so, and that a linker leaves a discarded variable like that, which is not what happened.
- **`elf-mismatch` is still one finding per member**, which the specification calls one per variable: a decision the review put to the maintainer.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | e2d16fb3 | The head of [the plan before this one](2026-12-25-one-enum-one-list.md), whose gate is in it: 15258 passed, 100 % |
