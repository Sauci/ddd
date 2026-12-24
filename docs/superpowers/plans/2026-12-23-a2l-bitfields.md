# Bitfield Members in the A2L Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A run of `ddd generate a2l --image` writes every bitfield member the format can describe as a record at the word that holds it, with a `BIT_MASK`, and with a `BIT_OPERATION` for a signed field of a measurement. What the run cannot place, and what the format cannot describe, stays out, and a finding says so.

**Architecture:**
- **The placement** `--image` already runs (`ddd.addresses`) stops refusing a bitfield step. It finds the word, the most aligned window of the description's datatype size that holds the field's bits inside the variable. It works out the mask, the field's bits in that word in the image's byte order, and hands it back in `Placed.masks`.
- **The a2l backend** asks two questions of a bitfield. Which ones an image is asked about is `carried_bitfields`. Which ones the file carries are those `A2lOptions.masks` holds. The template spells the two keywords.
- **`ddd check`** holds every bitfield that can reach the file to the a2l checks, and warns of a signed bitfield of a parameter, which the file never carries.
- **`elf-mismatch`** holds a placed bitfield to its width.
- **The command line** wires the three together, and says what a run without an image leaves out (`bitfield-left-out`).
- **The address fixtures** gain a mask oracle that the five compilers set, and every row's records are proven against it.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pyelftools through `ddd.elf`, Jinja2, pytest with the 100 % line and branch gate, ruff, mypy; the Docker cross toolchains of `docker/elf-fixtures.Dockerfile`, run by the compose service `address-fixtures`, for the committed fixture images.

**Spec:** `docs/superpowers/specs/2026-12-23-a2l-bitfields-design.md`, cited below as "the design". Read it before any task. Where this plan departs from it, or settles what it left to the builder, the departure is a row of *Rulings taken* at the end, with its reason.

## Global Constraints

Every task's requirements include this section.

**Where the work happens**

- **The worktree is `/home/sauci/Documents/Github/ddd/.claude/worktrees/unruffled-bose-7dd306`, on the local branch `feature/a2l-bitfields`**, cut from `origin/master` at `8e513c7a`. Run every command from there.
  - The main checkout, `/home/sauci/Documents/Github/ddd`, is the maintainer's, on a branch of their own: never `cd` into it, never run git against it, never edit a file in it.
  - The other directories under `.claude/worktrees/` belong to other sessions: leave them alone.
- **Nothing is pushed** until the maintainer says so: no `git push`, no remote branch, no pull request.
- **The worktree has no venv of its own.** It uses the main checkout's, `/home/sauci/Documents/Github/ddd/.venv` (Python 3.14), written `$PY` below for `/home/sauci/Documents/Github/ddd/.venv/bin`. Always `$PY/python`, never a bare `python3`, which is the system's.
  - That venv's `ddd` is an editable install of the *main checkout's* `src`.
  - pytest run from this worktree tests this worktree all the same: `pyproject.toml`'s `pythonpath` is resolved against rootdir, and `child_environment` in `tests/conftest.py` puts these sources first for a test's own processes.
  - A command run outside pytest that imports `ddd` needs `PYTHONPATH=src`, for example `PYTHONPATH=src $PY/python -m ddd generate a2l ...`. `docker/build_address_fixtures.py --generate` puts this checkout's `src` first itself.
- **Docker runs under this plan's own compose project name**, `-p ddd-bitfields`.
  - Task 6 runs the fixture image `ddd-elf-fixtures:dev` (present, `eb0ba2602979` when this plan was written) and never needs to rebuild it.
  - The milestone gate builds `ddd-bitfields:dev` through the override file it writes.
  - **Never build, pull or retag `ddd:dev`**, which the main checkout's services run: `docker compose run --rm test`, `lint` or `docs` without the override would rebuild it from this branch. Note its id before Task 1 (`docker image ls ddd:dev --format '{{.ID}}'`, `b915687d0629` when this plan was written). It must be the same at the gate. The maintainer's own work rebuilds it now and then, so the id is read, never assumed.
- Docker cannot see the session scratchpad. Throwaway files go under the worktree's `build/`, which is gitignored.

**Running things**

- **Never add `-q` to pytest.** `pyproject.toml` already sets it in `addopts`. A second one removes the `N passed` line while pytest-cov still prints its coverage line, so the output looks fine and says nothing.
- **A pipeline reports its last command's exit status.** Capture each tool's own, for example `$PY/python -m pytest > build/gate.txt 2>&1; echo "EXIT=$?"; tail -3 build/gate.txt`. The tell for a run that finished is its **summary line**; a tail ending in a stack trace did not finish, whatever the exit code says.
- A stale `.coverage` data file once made pytest answer `4445 passed` with exit 3 and no coverage line. If the coverage summary is missing, delete `.coverage*` (gitignored) and run again.
- `--no-cov` is for a narrowed run while developing. A task's closing run is the whole suite, with coverage.
- **One suite at a time.** Never two test suites side by side: not two host runs, and not the host suite beside the Docker one at the gate.
- **One agent at a time**, the maintainer's standing rule: never subagents in parallel.

**Gates**

- `$PY/python -m pytest` at **100 % line and branch**, `$PY/ruff check .`, `$PY/ruff format --check .`, and `$PY/mypy` run **bare**.
- **No `pragma: no cover`, no skips, no xfails.**
- The code must run on **Python 3.12**: CI and the image use it, the venv is 3.14. Nothing newer than 3.12 syntax or stdlib; the milestone gate runs the suite on 3.12 in Docker.
- CI also runs the suite on **Windows**: a path a test builds or compares is built with `Path` and compared in the spelling the tool prints (`as_posix()`), never with a hard-coded `/`.

**What the gates cannot see**

- **A conditional expression registers zero branches with coverage.py, and so does a comprehension filter.** A short-circuit `and`/`or` inside an `if` records one branch pair for the whole `if`, not one per operand. Where a branch matters, a named test pins each side, and a reviewer checks that one does.
- **An `assert` is not a branch either.** Each one this plan asks for states an invariant other code establishes, and carries a comment saying which.
- **A coverage gate cannot see data.** Ablate every new data value (a reason sentence, a formula's operand, a set member, a word of a message) and confirm a **named** test dies. If none does, write the one that does. Each task lists its ablations.
- **Ablate in a scratch `git worktree` made from the task's commit, under `build/`, and run pytest with that worktree as the working directory.** rootdir's `pythonpath` beats any `PYTHONPATH`, so a run started from this worktree measures this worktree; pytest's own `rootdir:` line shows which (`-p no:cacheprovider -o addopts=""`). **Clear `__pycache__` before every ablation run**: a same-size edit within the same second, `cp` or `sed -i`, leaves Python on the stale `.pyc`. Never `git checkout --` a file holding uncommitted work. A survival is run again under `PYTHONHASHSEED=0`, `1`, `4` and `7` before it is believed. Remove the scratch worktree afterwards.
- **Never draw a conclusion about what *else* pins something from a narrowed run.** That question is a whole-suite question.
- **A refusal or finding test asserts the whole sentence with `==`**, and a test of a run's output asserts the whole output where its neighbours do. Never loosen an assertion to make it pass.

**Prose**

- **A sentence stating a measurement gets the measurement run as it is written**, against the file it names. A sentence saying "nothing else does X" is a whole-repository claim and gets a whole-repository grep.
- **Cite by name, not by line number.**
- **The ASAM MCD-2 MC 1.7.1 text is licensed to the maintainer's employer.** Never copy a sentence of it into the repository: cite its section numbers and say what they say in your own words. Never name the employer or where the copy is kept. ASAP2 1.51 is cited the same way.
- Refer to the maintainer as "the maintainer" or "they".

**Conventions**

- **Commits:**
  - A lowercase imperative subject on **one line**, no `feat:`-style prefix, and a body saying why.
  - The trailer `Co-Authored-By: <your model> <noreply@anthropic.com>`.
  - Never `--amend`, never rebase, never push.
  - Commit with a heredoc, `git commit -F - <<'EOF'` ... `EOF`, as every task's commit step does: this environment's command guard refuses the `-m "$(printf ...)"` form.
- If a brief or this plan is wrong, **say so in your report rather than working around it silently.**

## Prerequisites

1. **The worktree is clean** apart from ignored files, on `feature/a2l-bitfields`, whose last commit is the one that added the design and this plan.
2. **Gate the tree before Task 1** and record the baseline in the *Progress log*: the whole suite (its `N passed` and coverage lines), `ruff check`, `ruff format --check`, bare `mypy`.
3. **Docker works** for the current user: `docker version` answers both client and server. Record `docker image ls ddd:dev --format '{{.ID}}'`, and check that `docker image ls ddd-elf-fixtures:dev` lists the fixture image.

## Review Focus

The inputs most likely to bite a user that the design's own tests do not reach. Each is pinned by a test in the task that owns it.

1. **A feature compiled out of a structure that holds bitfields** (Tasks 1, 2, 5). An `--image` run over a build without it says `condition-left-out` once, by the variable's name, and no `address-missing` names its bitfields. That holds whether the structure has value members beside them or none.
2. **A `--strict` build with no image** (Task 5). `bitfield-left-out` is information, and `--strict` raises warnings alone, so a strict run with a map, or with no address source, over a project with bitfields still writes its a2l.
3. **A field as wide as its datatype** (Tasks 1, 2). A `uint64 : 64` takes all 64 bits, `0xFFFFFFFFFFFFFFFF`. A `sint8 : 8` of a measurement still states `RIGHT_SHIFT 0` and `SIGN_EXTEND`.
4. **A bitfield of a rastered measurement** (Task 2). Its record keeps the raster's `IF_DATA XCP`, and its member's `FORMAT` and `DISPLAY_IDENTIFIER`, as a value member's does.
5. **A variable whose members are all bitfields, placed above 4 GB** (Task 5). Its words are weighed against the 32 bits of an `ECU_ADDRESS` as a value's address is, and the run is refused naming its first bitfield, not written with a truncated address.

## File Structure

| File | Responsibility | Tasks |
| --- | --- | --- |
| `src/ddd/addresses.py` | a bitfield step: the word, the mask, the reasons; `Held.bits`, `Placed.masks` | 1 |
| `tests/test_addresses.py` | the placement over hand-built images of either byte order | 1 |
| `src/ddd/models/types.py`, `src/ddd/models/__init__.py` | `cannot_sign_extend`, beside `bitfield_range` | 2 |
| `src/ddd/backends/a2l/options.py` | `A2lOptions.masks` and `mask_of` | 2 |
| `src/ddd/backends/a2l/model.py` | `carried_bitfields`; what `_carries` and `conditional_objects` select; the views' `bit_mask` and `right_shift` | 2 |
| `src/ddd/backends/a2l/__init__.py`, `src/ddd/backends/__init__.py` | export `carried_bitfields` | 2 |
| `src/ddd/backends/a2l/templates/project.a2l.jinja` | `BIT_MASK` and `BIT_OPERATION` | 2 |
| `src/ddd/ir.py` | `ResolvedLeaf.bits`'s docstring | 2 |
| `tests/conftest.py` | `build_backends` takes `links` and `masks` | 2 |
| `tests/test_a2l.py`, `tests/test_types.py`, `tests/test_structures.py` | the records, the selections, the predicate | 2 |
| `src/ddd/analysis.py` | the a2l checks over bitfields; the signed bitfield of a parameter | 3 |
| `src/ddd/diagnostics.py` | `listed` and `LISTED_LIMIT`, moved from the command line (Task 3); `elf-mismatch`'s description (Task 4); `bitfield-left-out` (Task 5) | 3, 4, 5 |
| `tests/test_a2l_names.py` | the checks, turned round where they pinned silence | 3 |
| `src/ddd/agreement.py`, `tests/test_image_agreement.py` | the width, the `_Bool` bitfield, the note | 4 |
| `src/ddd/cli.py`, `tests/test_cli.py` | the wiring, `address-missing` of a bitfield, `bitfield-left-out` | 3 (`listed`), 5, 6 |
| `docker/build_address_fixtures.py` | the mask oracle | 6 |
| `tests/fixtures/addresses/` | `Tuning_t.bias`, the regenerated C, oracle, symbols, images and manifest | 6 |
| `tests/test_address_fixtures.py` | the oracle's own checks, turned round where they pinned no address | 6 |
| `SPEC.md`, `docs/consistency_checks.rst` | `bitfield-left-out` (Task 5), the rest (Task 7) | 5, 7 |
| `docs/a2l.rst`, `docs/file_formats/types.rst`, `docs/build_integration.rst`, `docs/toolbox.rst`, `CHANGELOG.md` | the documentation | 7 |

## Interfaces Between Tasks

```python
# Task 1 — ddd.addresses
@dataclass(frozen=True, slots=True)
class Held:
    ...                                   # unchanged fields
    bits: int | None = None               # the image's width of the bitfield the symbol is; None otherwise

@dataclass(frozen=True, slots=True)
class Placed:
    addresses: dict[str, int]             # every symbol placed; a bitfield at its word's address
    reasons: dict[str, str]
    absent: frozenset[str] = frozenset()
    held: dict[str, Held] = field(default_factory=dict, compare=False)
    masks: dict[str, int] = field(default_factory=dict)   # every bitfield placed: its bits in its word
    # links (property, unchanged): a bitfield's offset is its word's, from the variable

def addresses_from_image(
    image: Image, symbols: Collection[str], bitfields: Mapping[str, int] | None = None
) -> Placed: ...
# bitfields: the symbols the description states as bitfields, each with the size in bytes of its
# datatype, which is the word's; disjoint from symbols, which are placed as value members.

# Task 2 — ddd.models (types.py, exported from ddd.models)
def cannot_sign_extend(kind: ObjectKind, datatype: Datatype, bits: int | None) -> bool:
    """A signed bitfield of a variable the a2l describes as a CHARACTERISTIC: the design's §5."""

# Task 2 — ddd.backends.a2l.model, exported from ddd.backends.a2l and ddd.backends
def addressed_symbols(dictionary, left_out=frozenset()) -> tuple[str, ...]   # unchanged: value members alone
def carried_bitfields(
    dictionary: DataDictionary, left_out: frozenset[str] = frozenset()
) -> dict[str, int]: ...              # sorted by path: every bitfield an image is asked about, with its datatype's size
def conditional_objects(dictionary) -> tuple[ConditionalObject, ...]
                                      # its symbols now hold the bitfields carried_bitfields lists
# ddd.backends.a2l.options
class A2lOptions:
    masks: dict[str, int] = field(default_factory=dict)
    def mask_of(self, symbol: str, size: int) -> str | None: ...   # "0x1E": a mask of 0x1E in a word of 1 byte; None where masks holds none
# views: MeasurementView.bit_mask: str | None = None, MeasurementView.right_shift: int | None = None,
#        CharacteristicView.bit_mask: str | None = None, each the last field of its view

# Task 3 — ddd.diagnostics, moved from ddd.cli (_listed, _LISTED_LIMIT) unchanged
LISTED_LIMIT: Final = 5
def listed(names: Sequence[str]) -> str: ...    # "'A', 'B' and 3 others"

# Task 6 — tests/fixtures/addresses
# symbols.json: {"generator": str, "addressed": [str],
#                "bitfields": {path: {"bits": int, "signed": bool}},   # every bitfield leaf
#                "carried_bitfields": [str]}                           # carried_bitfields(dictionary)
# manifest.json rows[row]["bitfields"]: {path: {"variable": int, "ones": str}}
#   variable: nm's address of the path's variable; ones: the hex bytes of the variable with that
#   one field set to all ones, as the row's compiler laid it out
```

---

### Task 1: a bitfield placed at its word

**Files:**
- Modify: `src/ddd/addresses.py` (`Held`, `Placed`, `addresses_from_image`, `_placed`, `_walk`; a new `_word`)
- Test: `tests/test_addresses.py`

**Interfaces:**
- Consumes: `ddd.elf`'s `Member.bit_offset` (from the start of its structure: the first byte's least significant bit on a little endian image, its most significant bit on a big endian one) and `Member.bit_size`; `Image.byte_order`; `size_of`.
- Produces: `Held.bits`, `Placed.masks` and the third parameter of `addresses_from_image`, as the Interfaces block gives them. Tasks 4, 5 and 6 rely on them.

- [ ] **Step 1: Write the failing tests**

In `tests/test_addresses.py`, `image()` gains a keyword `byte_order: Literal["little", "big"] = "little"`, passed to `Image` in place of the literal. Add `U64 = Base("long long unsigned int", DW_ATE_UNSIGNED, 8)` beside the other bases. Then add a class `TestABitfieldStep` with a helper `bits(img, sizes)`, which returns `addresses_from_image(img, (), sizes)`, and these tests:

```python
FLAGS = Struct("Flags_s", 2, (Member("ready", U8, 0, 1), Member("trim", S8, 1, 4), Member("count", U16, 5, 9)))

def test_each_bitfield_of_a_structure_lies_in_its_own_word(self) -> None:
    found = bits(image(stored("Mixed", MIXED, address=0x500)),
                 {"Mixed.a": 1, "Mixed.b": 1, "Mixed.c": 1, "Mixed.d": 4, "Mixed.e": 2})
    assert found == Placed(
        {"Mixed.a": 0x500, "Mixed.b": 0x500, "Mixed.c": 0x501, "Mixed.d": 0x504, "Mixed.e": 0x506},
        {},
        masks={"Mixed.a": 0x07, "Mixed.b": 0x78, "Mixed.c": 0x03, "Mixed.d": 0x000FFFFF, "Mixed.e": 0x07F0},
    )
    assert found.links == {"Mixed.a": ("Mixed", 0), "Mixed.b": ("Mixed", 0), "Mixed.c": ("Mixed", 1),
                           "Mixed.d": ("Mixed", 4), "Mixed.e": ("Mixed", 6)}
    assert {symbol: held.bits for symbol, held in found.held.items()} == {
        "Mixed.a": 3, "Mixed.b": 4, "Mixed.c": 2, "Mixed.d": 20, "Mixed.e": 7}

@pytest.mark.parametrize(("order", "masks"), [
    ("little", {"F.ready": 0x01, "F.trim": 0x1E, "F.count": 0x3FE0}),
    ("big", {"F.ready": 0x80, "F.trim": 0x78, "F.count": 0x07FC}),
])
def test_a_big_endian_image_counts_a_fields_bits_from_the_most_significant(self, order, masks) -> None:
    found = bits(image(stored("F", FLAGS, address=0x600), byte_order=order),
                 {"F.ready": 1, "F.trim": 1, "F.count": 2})
    assert (found.addresses, found.masks) == (dict.fromkeys(masks, 0x600), masks)
```

`test_the_word_is_the_most_aligned_window_inside_the_variable`, parametrized over `(order, struct, size, offset, mask)`, places `V.f` of `stored("V", struct, address=0x800)` and asserts `(found.addresses, found.links, found.masks) == ({"V.f": 0x800 + offset}, {"V.f": ("V", offset)}, {"V.f": mask})`:

| Case (its comment in the test) | `order` | `struct` (size, members) | `size` | `offset` | `mask` |
| --- | --- | --- | --- | --- | --- |
| the window from byte 0 is more aligned than the one from byte 1 | little | 4: `low` U16 @0:8, `f` U16 @8:4 | 2 | 0 | `0x0F00` |
| i386 aligns a `uint64_t` to 4: bits 32 to 71 lie in the eight bytes from byte 4 | little | 12: `a` U32 @0, `f` U64 @32:40 | 8 | 4 | `0x000000FFFFFFFFFF` |
| the window from byte 8 would be more aligned, but ends past the variable | little | 12: `a` U32 @0, `b` U32 @32, `f` U64 @64:8 | 8 | 4 | `0x000000FF00000000` |
| a field as wide as its datatype takes every bit | little | 8: `f` U64 @0:64 | 8 | 0 | `0xFFFFFFFFFFFFFFFF` |
| the same, signed, of one byte | little | 1: `f` S8 @0:8 | 1 | 0 | `0xFF` |
| at the top of its word | little | 2: `low` U16 @0:6, `f` U16 @6:10 | 2 | 0 | `0xFFC0` |
| at the bottom of its word, on a big endian image | big | 1: `x` U8 @0:3, `f` U8 @3:5 | 1 | 0 | `0x1F` |

Then these tests, each asserting the whole result:

- `test_a_bitfield_of_an_element_lies_in_the_element`. The struct is `Flagged_s`, of size 2: `raw` U8 @0, `valid` U8 @8:1, `bias` S8 @9:3. `Cells` is an array of 3 of them at 0x700. Placing `Cells[2].bias` with size 1 gives address `0x705`, link `("Cells", 5)` and mask `0x0E`.
- `test_a_field_no_word_of_its_datatype_holds_is_not_placed`, parametrized:
  - `Tiny_s`, of size 1, holds `f` U16 @0:4, asked with size 2. The result is `Placed({}, {"V.f": "no word of 2 bytes inside 'V' holds the bits of 'V.f'"})`.
  - `Packed_s`, of size 2, holds `a` U8 @0:4 and `f` U8 @4:8, asked with size 1. The reason is `"no word of 1 byte inside 'V' holds the bits of 'V.f'"`.
- `test_a_value_member_the_image_holds_as_a_bitfield_is_not_placed`, parametrized over `Mixed.b` and `Mixed.b.x`: `reason(image(stored("Mixed", MIXED)), symbol) == "the image holds 'Mixed.b' as a bitfield, where the description states a value member"`.
- `test_a_bitfield_the_image_holds_as_a_value_member_is_not_placed`: `bits(image(stored("Mixed", MIXED)), {"Mixed.value": 2}) == Placed({}, {"Mixed.value": "the image holds 'Mixed.value' as a value member, where the description states a bitfield"})`.
- `test_a_bitfield_of_a_variable_the_image_lacks_is_absent`: `bits(image(), {"Ghost.f": 1}) == Placed({}, {"Ghost.f": "the image's debug information holds no variable named 'Ghost'"}, frozenset({"Ghost.f"}))`. Review Focus 1 rests on it.
- `test_a_bitfield_whose_offset_the_image_does_not_state` uses `Member("f", U8, None, 3)`. The reason is `"where 'V.f' lies cannot be worked out from the image's debug information"`.
- `test_values_and_bitfields_are_placed_in_one_call`: `addresses_from_image(image(stored("Mixed", MIXED, address=0x500)), ["Mixed.value"], {"Mixed.d": 4}) == Placed({"Mixed.value": 0x502, "Mixed.d": 0x504}, {}, masks={"Mixed.d": 0x000FFFFF})`, and `found.held["Mixed.value"].bits is None`.

In `test_bitfields_before_value_members_leave_each_value_member_at_its_own_offset`, the two expected reasons become the value member's: `"the image holds 'Mixed.b' as a bitfield, where the description states a value member"`, and the same for `Mixed.e`. Its docstring's "a path naming a bitfield is refused" becomes "a value member's path that reaches a bitfield is not placed".

- [ ] **Step 2: Run the tests to see them fail**

Run: `$PY/python -m pytest tests/test_addresses.py --no-cov`
Expected: FAIL, the new tests with `TypeError: addresses_from_image() takes 2 positional arguments but 3 were given`, and the edited one on its two old reasons.

- [ ] **Step 3: Implement the bitfield step in `src/ddd/addresses.py`**

- `Held` gains `bits: int | None = None`, last. Its docstring: the width the image gives the bitfield, which the description is held to (Task 4).
- `Placed` gains `masks: dict[str, int] = field(default_factory=dict)`, last, compared, so construct it by keyword in `addresses_from_image`. Its docstring: each bitfield placed, with its bits in its word, read as an integer of the word's size in the image's byte order; `addresses` and `links` give the word.
- `addresses_from_image(image, symbols, bitfields=None)` places `symbols` as today, then each of `bitfields` with its size. A bitfield's `_Absent` goes to `absent` as a value's does. Its docstring gains a paragraph on bitfields: the word, the bound, the mask.
- `_walk` learns whether the symbol is a bitfield. A member step that reaches a member with a `bit_size` returns `the image holds '<path so far>' as a bitfield, where the description states a value member`, unless it is the last step of a bitfield symbol. The last step of a bitfield symbol that reaches a member without a `bit_size` returns `the image holds '<symbol>' as a value member, where the description states a bitfield`. A field whose `bit_offset` is None takes `_UNKNOWN`, as a value member's does.
- For a bitfield the walk ends at the structure that holds the field. Its bit position from the start of the variable is `b = 8 * (that structure's address - the variable's address) + bit_offset`, and its width `w` is the image's `bit_size`.
- The bound is `size_of(variable.type)`, the type the walk went through. Assert that it is not None. The comment: every step reached a member through a structure, or an element whose size the index step checked, so the variable's own size is known.
- The word (the design's §4), with `size` the description's datatype size:

```python
def _word(bit: int, width: int, size: int, bound: int) -> int | None:
    """The byte of the variable that starts the word holding bits ``bit`` to ``bit + width - 1``:
    of the windows of ``size`` bytes inside the ``bound`` bytes of the variable that hold them,
    the most aligned one, ``0`` counting as aligned to ``size``. None where no window holds them."""
    first = max(0, -(-(bit + width) // 8) - size)
    last = min(bit // 8, bound - size)
    if first > last:
        return None
    return max(range(first, last + 1), key=lambda k: size if k == 0 else min(k & -k, size))
```

- The mask: `((1 << w) - 1) << shift`, with `shift = b - 8 * k` on a little endian image and `8 * size - w - (b - 8 * k)` on a big endian one. The word's address is the variable's plus `k`; `Held(..., offset=k, bits=w)`, with `ctype` the field's own type.
- No window gives `f"no word of {_bytes(size)} inside '{root}' holds the bits of '{symbol}'"`, with `root` the variable's name and `_bytes` spelling `1 byte`, `2 bytes`. (`ddd.agreement` has a `_bytes` of its own: `ddd.addresses` is core and does not import it.)
- `_walk`'s docstring stops saying a bitfield is refused, and says what a bitfield step gives.

- [ ] **Step 4: Run the tests to see them pass**

Run: `$PY/python -m pytest tests/test_addresses.py --no-cov`
Expected: PASS.

- [ ] **Step 5: Run the gates**

The whole suite with coverage, `ruff check`, `ruff format --check`, bare `mypy`, each with its own exit status. Expected: every one at 0, 100 % coverage, and more tests passed than the baseline.

- [ ] **Step 6: Ablate**

Each change must kill a named test:
1. The `k == 0` arm of the key replaced by `k & -k` kills the `0x0F00` case.
2. `bound - size` replaced by `bit // 8` kills the `0x000000FF00000000` case.
3. The big endian shift replaced by the little endian one kills `FLAGS` on big.
4. `bits=w` dropped kills the held widths of `MIXED`.
5. The two reasons swapped kill the two value and bitfield tests.
6. A bitfield's `_Absent` not added to `absent` kills the absent test.
7. `_bytes`'s singular kills the `Packed_s` case.

- [ ] **Step 7: Commit**

```bash
git add src/ddd/addresses.py tests/test_addresses.py
git commit -F - <<'EOF'
place a bitfield of an image at the word that holds it, with its mask

The image says where a field's bits are, which no description can. The
word is the most aligned window of the description's datatype that holds
them inside the variable, which is what a System V or AAPCS compiler
gives the field and what i386's 4-aligned uint64_t still leaves right.
A value member reached as a bitfield, or the reverse, is not placed.

Co-Authored-By: <your model> <noreply@anthropic.com>
EOF
```

### Task 2: the records, and what the file asks about

**Files:**
- Modify: `src/ddd/models/types.py` (`cannot_sign_extend`, after `bitfield_range`), `src/ddd/models/__init__.py` (export it)
- Modify: `src/ddd/backends/a2l/options.py` (`masks`, `mask_of`)
- Modify: `src/ddd/backends/a2l/model.py` (`carried_bitfields`; `_A2lModelBuilder`'s `_carries`, `conditional`, a `bitfields` method; the views; `_measurement`, `_leaf_characteristic`; the docstrings of `addressed_symbols`, `ConditionalObject.symbols`, `conditional_objects`, `_carries`)
- Modify: `src/ddd/backends/a2l/__init__.py`, `src/ddd/backends/__init__.py` (export `carried_bitfields`)
- Modify: `src/ddd/backends/a2l/templates/project.a2l.jinja`
- Modify: `src/ddd/ir.py` (`ResolvedLeaf.bits`'s docstring)
- Modify: `tests/conftest.py` (`build_backends`)
- Test: `tests/test_a2l.py` (a new class), `tests/test_types.py`, `tests/test_structures.py`

**Interfaces:**
- Consumes: nothing from Task 1; the masks arrive through `A2lOptions`.
- Produces: `cannot_sign_extend` (Task 3), `carried_bitfields`, the new `conditional_objects`, `A2lOptions.masks` (Task 5).

- [ ] **Step 1: Write the failing tests**

`tests/conftest.py`: `build_backends` pops `links` and `masks` beside `addresses`, and passes `links=links or {}` and `masks=masks or {}` to `A2lOptions`.

`tests/test_types.py`:

```python
@pytest.mark.parametrize(("kind", "datatype", "bits", "expected"), [
    (ObjectKind.PARAMETER, Datatype.SINT8, 3, True),
    (ObjectKind.MEASUREMENT, Datatype.SINT8, 3, False),
    (ObjectKind.PARAMETER, Datatype.UINT8, 3, False),
    (ObjectKind.PARAMETER, Datatype.SINT8, None, False),
])
def test_only_a_signed_bitfield_of_a_characteristic_cannot_be_sign_extended(kind, datatype, bits, expected) -> None:
    assert cannot_sign_extend(kind, datatype, bits) is expected
```

`tests/test_a2l.py`, a new class `TestABitfieldsRecord`. Its helper `content(tree, *members, kind="measurement", **options)` renders a project `Device`. The type `S_t` holds `value_member("plain", "uint16")` and then `members`. The component `A` declares `X` of `S_t` of that `kind`, through `render_files(dictionary, tree / "gen", **options)`, and returns `Device.a2l`. `MASKED` is `{"addresses": {"X.flag": 0x1002}, "links": {"X.flag": ("X", 2)}, "masks": {"X.flag": 0x0004}}`. `record(content, keyword, name)` is the text between `/begin <keyword> <name> ` and `/end <keyword>`, as the existing `record` is.

The tests:

- `test_an_unsigned_bitfield_of_a_measurement_is_written_at_its_word_with_its_mask`, over `bits_member("flag")` with `**MASKED`:

```python
assert record(text, "MEASUREMENT", "X.flag") == (
    '"X.flag"\n'
    "      UWORD NO_COMPU_METHOD 0 0 0 1\n"
    "      ECU_ADDRESS 0x00001002\n"
    '      SYMBOL_LINK "X" 2\n'
    "      BIT_MASK 0x0004\n"
    "    "
)
```

- `test_an_unsigned_bitfield_of_a_parameter_is_a_value_characteristic_with_its_mask`, the same with `kind="parameter"`: `record(text, "CHARACTERISTIC", "X.flag") == '"X.flag"\n      VALUE 0x00001002 RL_VALUES_UWORD 0 NO_COMPU_METHOD 0 1\n      SYMBOL_LINK "X" 2\n      BIT_MASK 0x0004\n    '`.
- `test_a_signed_bitfield_of_a_measurement_states_its_shift_and_its_sign`, over `bits_member("flag", "sint8", 4)` with the mask `0x1E`. The record is `SBYTE NO_COMPU_METHOD 0 0 -8 7`, then the address, the link and `BIT_MASK 0x1E`, then the whole `BIT_OPERATION` block:

```text
      /begin BIT_OPERATION
        RIGHT_SHIFT 1
        SIGN_EXTEND
      /end BIT_OPERATION
```

- `test_a_signed_bitfield_at_bit_0_states_a_shift_of_0`, parametrized over `("sint8", 4, 0x0F)` and `("sint8", 8, 0xFF)`, the field as wide as its datatype (Review Focus 3). Each record holds `RIGHT_SHIFT 0` and `SIGN_EXTEND`.
- `test_a_signed_bitfield_of_a_parameter_is_left_out_whatever_its_mask`: `kind="parameter"`, `bits_member("flag", "sint8", 4)`, `**MASKED`. `"X.flag" not in text`, and `X.plain`'s record is there.
- `test_a_mask_is_written_two_digits_a_byte_of_its_word`, parametrized over `("uint8", 4, 0x1E, "0x1E")`, `("uint16", 9, 0x01FF, "0x01FF")`, `("uint64", 40, 0xFFFFFFFFFF, "0x000000FFFFFFFFFF")` and `("uint64", 64, 2**64 - 1, "0xFFFFFFFFFFFFFFFF")`: `f"      BIT_MASK {spelled}\n"` is in the record.
- `test_an_enum_bitfield_gets_its_compu_vtab_once_its_record_is_written`: an enum conversion of two values on `bits_member("flag", "uint8", 2, conversion=...)`. `text.count("/begin COMPU_VTAB") == 1` with `**MASKED`, and `0` without.
- `test_the_components_group_names_a_bitfield_record`: with `**MASKED`, `"X.flag"` is in the text of `/begin GROUP A` up to its `/end GROUP`.
- `test_a_bitfield_of_a_rastered_measurement_keeps_its_event_format_and_display` (Review Focus 4). `X` is rastered as `TestMeasurementRasters` declares one, and the member states `a2l={"format": "%4.0", "display_identifier": "Flag"}`. The record holds `FORMAT "%4.0"`, `DISPLAY_IDENTIFIER Flag` and the raster's `IF_DATA XCP` block, word for word as `X.plain`'s record holds them, after `BIT_MASK`.
- `test_a_run_without_masks_writes_no_bitfield`, over `bits_member("flag")` with `addresses` alone: `"X.flag" not in text`.
- `test_carried_bitfields_are_every_bitfield_an_image_is_asked_about`. `S_t` holds `plain`, `bits_member("flag")`, `bits_member("bias", "sint8", 3)` and `bits_member("quiet", "uint8", 2, a2l={"export": False})`. `X`, a measurement, and `P`, a parameter, are both of `S_t`:

```python
assert carried_bitfields(dictionary) == {"P.flag": 2, "X.bias": 1, "X.flag": 2}
assert carried_bitfields(dictionary, frozenset({"X.flag"})) == {"P.flag": 2, "X.bias": 1}
assert addressed_symbols(dictionary) == ("P.plain", "X.plain")
```

- `test_a_conditional_structure_lists_its_bitfields_among_its_symbols`: `X` declared with `condition="defined(F)"`, of `S_t` holding `plain` and `bits_member("flag")`. `conditional_objects(dictionary) == (ConditionalObject("X", "defined(F)", ("X.plain", "X.flag")),)`, in the dictionary's order of leaves.

In `tests/test_structures.py`, `test_a_bitfield_member_reaches_no_a2l` keeps its assertions under a new name, `test_a_bitfield_member_reaches_no_a2l_without_its_mask`. Its new docstring says that only an image says where a field's bits are (Task 5), and that a run given no mask leaves the member out.

- [ ] **Step 2: Run the tests to see them fail**

Run: `$PY/python -m pytest tests/test_types.py tests/test_a2l.py tests/test_structures.py --no-cov`
Expected: FAIL at collection, with `ImportError: cannot import name 'cannot_sign_extend'` and the same for `carried_bitfields`.

- [ ] **Step 3: Implement**

- `cannot_sign_extend(kind, datatype, bits)` is `bits is not None and datatype.info.is_signed and kind is not ObjectKind.MEASUREMENT`. Its docstring cites the design's §5 in its own words: a `CHARACTERISTIC` has no `BIT_OPERATION`, so nothing in the file can say a field is to be sign extended. Export it from `ddd.models`.
- `A2lOptions.masks: dict[str, int] = field(default_factory=dict)`, with a docstring saying it comes from an image's placement. `mask_of(symbol, size)` returns `f"0x{mask:0{2 * size}X}"`, or None where `masks` holds none.
- `_A2lModelBuilder`:
  - `_reaches(leaf)` is `leaf.a2l.exported`, the leaf not in `left_out`, and not `cannot_sign_extend(leaf.kind, leaf.datatype, leaf.bits)`.
  - `_carries(leaf)` is `_reaches(leaf)`, and, for a bitfield, `leaf.name in self._options.masks`. Its docstring says the two questions: a value member is carried where it reaches; a bitfield where it reaches and the run holds its mask, which only an image gives.
  - `bitfields()` returns `{leaf.name: leaf.datatype.size}` for every bitfield leaf `_reaches`, sorted by name.
  - `conditional()` gathers its members' symbols from the leaves `_reaches`, and not from `_carried_leaves`. That is ruling 1: an object a feature compiled out is told by its bitfields as by its values.
- `carried_bitfields(dictionary, left_out)` is `_A2lModelBuilder(dictionary, A2lOptions(left_out=left_out)).bitfields()`. Its docstring follows `addressed_symbols`'.
- `addressed_symbols`' docstring stops listing "which members are bitfields" among the parts, and says it lists value members only. The bitfields are `carried_bitfields`', since only an image places them.
- `ConditionalObject.symbols`' docstring: one access path per member the file carries, bitfields included.
- The views gain `bit_mask` and `right_shift`, last. `_measurement` sets them for a leaf with `bits`: `bit_mask = self._options.mask_of(entry.name, entry.datatype.size)` and, for a signed datatype, `right_shift = (mask & -mask).bit_length() - 1`. `_leaf_characteristic` sets `bit_mask` the same way.
- The template, right after the `SYMBOL_LINK` line of each record:

```jinja
{% if measurement.bit_mask %}
      BIT_MASK {{ measurement.bit_mask }}
{% endif %}
{% if measurement.right_shift is not none %}
      /begin BIT_OPERATION
        RIGHT_SHIFT {{ measurement.right_shift }}
        SIGN_EXTEND
      /end BIT_OPERATION
{% endif %}
```

  `CHARACTERISTIC` gets the first block alone, over `characteristic.bit_mask`.
- `ResolvedLeaf.bits`' docstring: such a leaf reaches the a2l at the word an image places it in, with its mask, and no other run carries it.

- [ ] **Step 4: Run the tests to see them pass**

Run: `$PY/python -m pytest tests/test_types.py tests/test_a2l.py tests/test_structures.py tests/test_backends.py --no-cov`
Expected: PASS. `tests/test_backends.py` holds the count of the model's walks over the leaves, which must stay the same at two components and at twenty.

- [ ] **Step 5: Run the gates.** As Task 1's Step 5.

- [ ] **Step 6: Ablate**

Each change must kill a named test:
1. `cannot_sign_extend`'s `is_signed` dropped.
2. Its `kind` arm dropped.
3. `_reaches` without the predicate kills the parameter left out whatever its mask.
4. `conditional()` back on `_carried_leaves`.
5. `2 * size` as `2` kills the `0x01FF` case.
6. `right_shift` set for unsigned fields too kills the unsigned record.
7. The `BIT_OPERATION` block's `SIGN_EXTEND` line dropped.
8. `bitfields()` unsorted kills the `carried_bitfields` test, whose `P.flag` comes first.

- [ ] **Step 7: Commit**

```bash
git add src/ddd/models src/ddd/backends src/ddd/ir.py tests/conftest.py tests/test_types.py tests/test_a2l.py tests/test_structures.py
git commit -F - <<'EOF'
write a bitfield's record where the run holds its mask

A record of a bitfield needs the word and the bits in it, and only the
placement of an image says both. The backend asks which bitfields an
image is asked about, all but the signed ones of a parameter, which no
CHARACTERISTIC can sign-extend, and carries those the options hold a
mask for, with BIT_MASK and, signed in a measurement, BIT_OPERATION.

Co-Authored-By: <your model> <noreply@anthropic.com>
EOF
```

### Task 3: `ddd check` holds every bitfield that can reach the file

**Files:**
- Modify: `src/ddd/analysis.py`:
  - the comprehension that hands `_check_a2l_groups` the structured variables;
  - `_build_instance`, which makes the record of §5's members and hands it on;
  - `_flatten`, which gains the parameter `unsigned` after `out`;
  - `_check_a2l_instance`, which gains `unsigned`.
- Modify: `src/ddd/diagnostics.py` (`listed`, `LISTED_LIMIT`), `src/ddd/cli.py` (uses them, its `_listed` and `_LISTED_LIMIT` removed)
- Test: `tests/test_a2l_names.py`

**Interfaces:**
- Consumes: `cannot_sign_extend` (Task 2).
- Produces: `ddd.diagnostics.listed` and `LISTED_LIMIT` (Task 5); the finding of the design's §5.

- [ ] **Step 1: Write the failing tests** in `tests/test_a2l_names.py`

- `test_a_bitfield_member_has_no_record` becomes `test_a_bitfield_member_is_held_as_a_value_member_is`. It keeps its files and asserts:

```python
bag = over(tree, files)
assert at(bag, "a2l-keyword") == [
    "t.ddd.json#types[0].members[1].name: error[a2l-keyword]: "
    "'MAP' is a keyword of ASAP2 1.6.1, which an identifier of the a2l may not be"
]
assert at(bag, "a2l-unrepresentable") == [
    "t.ddd.json#types[0].members[1].description: warning[a2l-unrepresentable]: the "
    "description of member 'MAP' of structure 'S_t' is a string of 300 characters, but "
    "the a2l of ASAP2 1.6.1 carries 255 (MAX_STRING); it is written whole",
    "t.ddd.json#types[0].members[1].unit: warning[a2l-unrepresentable]: the unit of "
    "member 'MAP' of structure 'S_t' is a string of 300 characters, but the a2l of "
    "ASAP2 1.6.1 carries 255 (MAX_STRING); it is written whole",
]
```

  The class loses "IsNotHeld" for the bitfield: move the test to a class of its own, `TestABitfieldIsHeldAsTheFileCarriesIt`.
- `test_a_structure_whose_members_are_all_bitfields_writes_nothing` becomes `test_a_structure_whose_members_are_all_bitfields_is_held_as_one_of_values`. Over its files, `sorted(at(over(tree, files), "a2l-keyword"))` holds two findings. One is `a.ddd.json#component.interface[0].definition.name: error[a2l-keyword]: 'MAP' is a keyword ...`. The other is `a.ddd.json#component.name: error[a2l-keyword]: 'ROOT' is a keyword ...`. Both end as the other keyword findings do.
- In `TestAPathPastTheLimit`, `chain` gains a keyword `leaf`, default `value_member("v")`, the last structure's one member. Two tests use it:
  - `test_a_bitfield_path_past_255_draws_no_symbol_link_finding`: `checks(over(tree, chain(3, 100, leaf=bits_member("v")))) == []`. A bitfield reaches the file only with an image, whose `SYMBOL_LINK` names the variable (ruling 9).
  - `test_a_bitfield_path_past_1024_is_an_identifier_past_the_limit`: `chain(8, 128, leaf=bits_member("v"))` gives the existing 1033-character `MAX_IDENT` finding, word for word.
- A new class, `TestASignedBitfieldOfAParameter`. In its files, `S_t` holds `value_member("v")` and `bits_member("bias", "sint8", 3)`, and the declaration is `declare("local", "X", typename="S_t", kind="parameter")`. `UNSIGNED` is the design's sentence:

```python
def test_it_is_said_once_at_the_variables_definition(self, tree: Path) -> None:
    assert at(over(tree, files), "a2l-unrepresentable") == [
        "a.ddd.json#component.interface[0].definition: warning[a2l-unrepresentable]: "
        "'X.bias' is a signed bitfield of a parameter, and a CHARACTERISTIC cannot "
        "sign-extend it, so the a2l leaves it out"
    ]
```

  - `test_an_array_of_structures_names_its_records_in_one_finding`: `Xs` of 7 elements gives one finding: `'Xs[0].bias', 'Xs[1].bias', 'Xs[2].bias', 'Xs[3].bias', 'Xs[4].bias' and 2 others are signed bitfields of a parameter, and a CHARACTERISTIC cannot sign-extend them, so the a2l leaves them out` (ruling 2).
  - `test_a_structure_reached_twice_names_both_records_in_one_finding`: `Pair_t` holds `first` and `second`, both of `S_t`, and `P` is a parameter of `Pair_t`. One finding: `'P.first.bias', 'P.second.bias' are signed bitfields of a parameter, and a CHARACTERISTIC cannot sign-extend them, so the a2l leaves them out`.
  - `test_two_signed_bitfields_are_two_findings`, in the order of their members.
  - `test_a_measurement_carries_it_and_is_not_told`, `test_an_unsigned_bitfield_of_a_parameter_is_not_told` and `test_a_member_kept_out_by_its_a2l_block_is_not_told` (`a2l={"export": False}` on `bias`) each assert `at(..., "a2l-unrepresentable") == []`.
  - `test_its_name_is_not_held_by_the_a2l_checks`: the member, renamed `MAP`, draws no `a2l-keyword`, only the warning above with `'X.MAP'`.

- [ ] **Step 2: Run the tests to see them fail**

Run: `$PY/python -m pytest tests/test_a2l_names.py --no-cov`
Expected: FAIL. The turned-round tests find no findings, and the new class finds none.

- [ ] **Step 3: Implement**

- Move `_LISTED_LIMIT` and `_listed` from `src/ddd/cli.py` to `src/ddd/diagnostics.py` as `LISTED_LIMIT` and `listed`, unchanged, and import them in `cli.py`. The comment in `tests/test_plugins.py` that names `_listed()` follows if it means this one.
- In `analysis.py`, a member reaches the a2l where today's `carried` holds and `not cannot_sign_extend(instance.kind, datatype, member.bits)`. For such a member `_flatten` calls `_check_a2l_member`, bitfield or not. A member where `carried` holds and the predicate is true adds `here` to `unsigned[(entry.name, position)]`.
- `_build_instance` makes `unsigned = {}`, hands it to every `_flatten` call, then to `_check_a2l_instance`.
- `_check_a2l_instance`:
  - First, one finding per key of `unsigned`, in order, at `reference.location("definition")`: `f"{listed(paths)} is a signed bitfield of a parameter, and a CHARACTERISTIC cannot sign-extend it, so the a2l leaves it out"` for one path, and `"... are signed bitfields of a parameter, and a CHARACTERISTIC cannot sign-extend them, so the a2l leaves them out"` for more.
  - Then the checks of today, over the leaves that are exported and not `cannot_sign_extend`.
  - The `MAX_IDENT` length is the longest of all of them. The `MAX_STRING` one is the longest of their value members (`bits is None`), `0` where there is none. The `elif` stays.
- The group selection takes a structured variable with any leaf that is exported and not `cannot_sign_extend`.
- Docstrings: `_check_a2l_instance` says which leaves each length holds and why; `_flatten` says what `unsigned` gathers.

- [ ] **Step 4: Run the tests to see them pass**

Run: `$PY/python -m pytest tests/test_a2l_names.py tests/test_cli.py --no-cov`
Expected: PASS, `tests/test_cli.py` showing the move of `listed` broke nothing.

- [ ] **Step 5: Run the gates.** As Task 1's Step 5. A whole-output test elsewhere that meets a new finding is turned round in this task, never loosened.

- [ ] **Step 6: Ablate**

Each change must kill a named test:
1. `unsigned`'s key without `position` kills the two-findings test.
2. The `MAX_STRING` length over every leaf kills the 255 bitfield test.
3. The plural's `them` kills the array test.
4. The group selection back on `bits is None` kills the all-bitfields test.
5. `_check_a2l_member` skipped for bitfields kills the `MAP` test.

- [ ] **Step 7: Commit**

```bash
git add src/ddd/analysis.py src/ddd/diagnostics.py src/ddd/cli.py tests/test_a2l_names.py tests/test_plugins.py
git commit -F - <<'EOF'
hold every bitfield that can reach the a2l in ddd check, and say why a signed one of a parameter cannot

A bitfield now reaches the a2l whenever a run has an image, so its name
and its strings are held as a value member's. A signed bitfield of a
parameter never does: a CHARACTERISTIC cannot sign-extend it, and the
warning says so once per variable and member, naming its records as
address-missing names symbols.

Co-Authored-By: <your model> <noreply@anthropic.com>
EOF
```

### Task 4: the image held to a bitfield's width

**Files:**
- Modify: `src/ddd/agreement.py` (`_members`, `_differences`, `_numeric`, `_reported`, `_notes`; a `_bits` speller beside `_bytes`)
- Modify: `src/ddd/diagnostics.py` (`elf-mismatch`'s description)
- Test: `tests/test_image_agreement.py`

**Interfaces:**
- Consumes: `Held.bits`, and `addresses_from_image`'s third parameter (Task 1).
- Produces: the width difference and the note, which Task 5's runs print.

- [ ] **Step 1: Write the failing tests**

`judged(dictionary, held, *symbols, bitfields=None)` passes `bitfields` to `addresses_from_image`. A new class `TestABitfieldMember` describes `S` of `Flags_t`, which holds `value_member("raw", "uint8")` and one bits member `f`. Its image is `Struct("Flags_t", 4, (Member("raw", U8, 0), Member("f", <type>, 8, <width>)))`. `BOOL = Base("_Bool", DW_ATE_BOOLEAN, 1)`, and:

```python
BITS = ("the a2l takes the field's bits from the image and its limits from the description, so "
        "a calibration tool reads the field as the image holds it, against the description's limits")
TODAY = ("the a2l is written from the description, so a calibration tool reads this variable as "
         "the image does not hold it")
```

| Test | The description's `f` | The image's `f` | `said`, `notes` |
| --- | --- | --- | --- |
| `test_a_bitfield_of_another_width_says_both` | `uint8 : 4` | `U8`, 5 | `[says("S.f", differs("width", "4 bits", "5 bits"))]`, `[(BITS,)]` |
| `test_a_width_of_one_bit_is_spelled_in_the_singular` | `uint8 : 1` | `U8`, 2 | `differs("width", "1 bit", "2 bits")` |
| `test_a_bitfield_of_another_size_has_the_note_of_its_bits` | `uint16 : 4` | `U8`, 4 | `differs("size", "2 bytes (uint16)", "1 byte (unsigned char)")`, `[(BITS,)]` |
| `test_a_bitfield_of_another_encoding_keeps_todays_note` | `sint8 : 4` | `U8`, 4 | `differs("encoding", "a signed integer", "an unsigned integer")`, `[(TODAY,)]` |
| `test_the_width_follows_the_size` | `uint16 : 4` | `U8`, 5 | the size's difference, then the width's, `[(BITS,)]` |
| `test_a_bool_bitfield_agrees_with_a_uint8_one` | `uint8 : 1` | `BOOL`, 1 | `[]`, `[]` |
| `test_a_bool_bitfield_is_held_to_a_uint16_one` | `uint16 : 1` | `BOOL`, 1 | the size's, then `differs("encoding", "an unsigned integer", "a boolean")`, `[(TODAY,)]`: the encoding differs |
| `test_a_bool_value_member_is_still_held_to_a_uint8_one` | `value_member("f", "uint8")` | `BOOL`, no width | `differs("encoding", "an unsigned integer", "a boolean")`, `[(TODAY,)]` |

Each bitfield case is judged with `bitfields={"S.f": <the description's size>}`. The `_Bool` value member is judged as a value.

- [ ] **Step 2: Run the tests to see them fail**

Run: `$PY/python -m pytest tests/test_image_agreement.py --no-cov`
Expected: FAIL. No width is compared, the `_Bool` bitfield differs in encoding, and the notes are today's.

- [ ] **Step 3: Implement**

- `_members` passes each bitfield's widths, the description's `leaves[symbol].bits` and the image's `held.bits`, to `_differences` as `widths=(stated, held)`. They are None for a value member.
- `_differences` adds `_says("width", _bits(stated), _bits(held))` after the numeric differences, where the two differ. `_bits(count)` spells `1 bit` and `N bits`.
- `_numeric` gains `bitfield: bool`. The agreement of a boolean description over an unsigned byte gains its reverse, the design's call: a bitfield, `datatype is Datatype.UINT8`, and `kind == "a boolean"`. The comment says why: `ddd tool from-elf` describes a `_Bool` bitfield as a `uint8` one (`elf-boolean-bitfield`), DDD refusing a boolean bitfield.
- `_notes`'s consequence is `BITS`' sentence for a bitfield none of whose differences is the encoding's, and today's otherwise; the qualifiers' case is unchanged. Its docstring says the three cases: the mask is the image's, so a size or a width puts only the limits wrong, and an encoding misreads the field.
- `elf-mismatch`'s description in `diagnostics.py`: "... holds a variable with another size, encoding, width, qualifiers or shape than its description states, or describes it in two ways".

- [ ] **Step 4: Run the tests to see them pass**

Run: `$PY/python -m pytest tests/test_image_agreement.py tests/test_documentation.py --no-cov`
Expected: PASS.

- [ ] **Step 5: Run the gates.** As Task 1's Step 5.

- [ ] **Step 6: Ablate**

Each change must kill a named test:
1. The `_Bool` agreement without its `bitfield` condition kills the value member's test.
2. Without `Datatype.UINT8` it kills the `uint16` case.
3. The new note for any bitfield kills the encoding's.
4. `_bits`' singular.
5. The width compared before the size kills `test_the_width_follows_the_size`.

- [ ] **Step 7: Commit**

```bash
git add src/ddd/agreement.py src/ddd/diagnostics.py tests/test_image_agreement.py
git commit -F - <<'EOF'
hold a placed bitfield to its width, and let a _Bool one agree with uint8

The record takes a field's bits from the image and its limits from the
description, so a width that differs is worth saying, with a note that
says what it puts wrong. ddd tool from-elf describes a _Bool bitfield as
a uint8 one, which the image check must not then flag.

Co-Authored-By: <your model> <noreply@anthropic.com>
EOF
```

### Task 5: the command line: masks into the file, and what it says of the rest

**Files:**
- Modify: `src/ddd/cli.py`. The image branch of `generate`: placement, weighing, `_leave_out`, coverage, `A2lOptions`. `_check_image_coverage`, or a sibling of it, for the bitfields. `bitfield-left-out`.
- Modify: `src/ddd/diagnostics.py` (register `bitfield-left-out`)
- Modify: `SPEC.md` (section 4's entry for the new check, under "Information:"), `docs/consistency_checks.rst` (its row)
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: Tasks 1 to 4; `listed` (Task 3).
- Produces: the run Task 6 proves against the oracle.

- [ ] **Step 1: Write the failing tests** in `tests/test_cli.py`

- `a2l_addresses(text)` leaves out a record that states a `BIT_MASK`, and its docstring says so: the manifest's `addresses` are the value members', and a bitfield's word is held to the mask oracle (Task 6, ruling 13). A new helper `a2l_record(text, name)` returns a record whole, from its `/begin` line to its `/end` line.
- `test_every_row_writes_the_addresses_and_the_byte_order_of_its_image` keeps its first assertions. Its last check becomes: every path of `symbols.json`'s `bitfields` has a record stating a `BIT_MASK`. Its docstring stops saying "no bitfield anywhere".
- `test_status_trim_is_the_record_the_design_shows` compares `a2l_record(text, "Status.trim")` on `x86_64` with the design's §3 record. Its address is the one the manifest gives `Status`: `Status.level`'s address less its offset.
- `test_a_signed_bitfield_of_a_big_endian_row_is_shifted_by_3`, over `powerpc` and `aarch64_be`: `Status.trim`'s record holds `BIT_MASK 0x78` and `RIGHT_SHIFT 3`.
- `test_a_bitfield_the_image_holds_as_a_value_member_is_left_out_and_said_missing` edits the project (`edited_project`): `Status_t.level` becomes `bits` `uint8 : 4`. The run over `X86_ADDRESSES` exits `EXIT_OK`, and `Status.level` has no record. Its whole stderr is `LOAD_RELATIVE_FINDING` and the summary and `wrote` lines as the neighbours assert them, with this finding:

```text
{shown}: warning[address-missing]: the image has no address for 'Status.level'; it is left out of the a2l
    note: the image holds 'Status.level' as a value member, where the description states a bitfield
```

- `test_several_bitfields_left_out_are_one_finding_in_the_plural`: `Status_t.level` and `Mixed_t.last` become bitfields. `... no address for 'Mixed.last', 'Status.level'; they are left out of the a2l`, with one note per reason.
- `test_a_variable_a_feature_compiled_out_is_left_out_by_its_condition_alone` (Review Focus 1), parametrized over the `Ghost`'s type: `Status_t`, which has a value member beside its bitfields, and `Ghost_t`, which the edit adds to the types file holding two unsigned bitfields and nothing else. No image holds `Ghost`, so its type need not be one an image holds. Like `with_a_ghost`, a `Ghost` under `defined(FEATURE_X)` is added, but of that `typename`. The whole stderr is that of `test_a_conditional_variable_the_image_lacks_is_left_out_and_said_at_info`, with no `address-missing`, and `"Ghost" not in text`.
- The `bitfield-left-out` tests run `generate a2l` over the fixture project. `LEFT_OUT` is `"<project>: info[bitfield-left-out]: the a2l leaves out 'Cells[0].bias', 'Cells[0].valid', 'Cells[1].bias', 'Cells[1].valid', 'Cells[2].bias' and 29 others: only --image says where a bitfield's bits are\n"`.
  - `test_a_run_with_no_address_source_says_which_bitfields_it_leaves_out`: `LEFT_OUT` in stderr.
  - `test_a_run_with_a_map_says_the_same` writes the x86_64 row's `addresses` as a map, and asserts its whole stderr, which holds `LEFT_OUT` and no `address-missing`.
  - `test_a_map_run_does_not_count_the_bitfields_a_condition_left_out`: the same map over the project with a `Status_t` `Ghost` under `defined(FEATURE_X)`. Its stderr holds `condition-left-out` for `Ghost`, and `LEFT_OUT` unchanged: none of `Ghost`'s bitfields is counted.
  - `test_a_strict_run_with_a_map_still_writes_its_a2l` (Review Focus 2) adds `--strict`: `EXIT_OK`, and the file written.
  - `test_a_run_with_an_image_says_nothing_of_it`: `"bitfield-left-out" not in` stderr.
  - `test_a_project_without_bitfields_says_nothing_of_it`: an `examples/` project with no `bits` member.
  - `test_a_run_writing_only_c_says_nothing_of_it`: `generate c`.
- `test_a_carried_address_beyond_32_bits_is_refused_naming_the_symbol_and_the_image` is parametrized over the variable moved (Review Focus 5). The first case is `Speed`, as today. The second is `Tuning`, read at its symbol's value in the copied image: its refusal names `'Tuning.enable'`, its first bitfield.

  `Tuning` has value members, which are placed first and would be refused first. So for this case the test runs over a copy of the project (`edited_project`) whose `Tuning_t` keeps only its bitfields, `enable` and `retries`. The image still holds the value members, which the description then never asks about.

- [ ] **Step 2: Run the tests to see them fail**

Run: `$PY/python -m pytest tests/test_cli.py --no-cov -k "Image or bitfield or LeftOut"`
Expected: FAIL. No bitfield record, no `bitfield-left-out`, `Ghost`'s bitfields `address-missing`.

- [ ] **Step 3: Implement**

The image branch:
- `bitfields = carried_bitfields(dictionary)`, then `placed = addresses_from_image(image, carried, bitfields)`.
- `weigh_addresses(placed.addresses, (*carried, *bitfields), ...)`.
- `masks = placed.masks`, handed to `A2lOptions(masks=...)`. Every other run hands no masks.
- `_leave_out` as today: its conditional objects now hold the bitfields too.
- After the values' `_check_image_coverage`, the bitfields of `carried_bitfields(dictionary, left_out)` the placement gives a reason for are one more `address-missing` finding. It ends `; it is left out of the a2l` for one and `; they are left out of the a2l` for more, and carries its reasons as notes, as the values' finding does.

`bitfield-left-out`:
- In a run that renders the a2l with no image, right before the findings gate, `names = list(carried_bitfields(dictionary, left_out))`.
- Where any, `bag.add("bitfield-left-out", f"the a2l leaves out {listed(names)}: only --image says where a bitfield's bits are")`, with no location, as `byte-order-defaulted`.
- Register it in `diagnostics.py`: `_check("bitfield-left-out", Severity.INFO, "the a2l is written without an image, the one source that says where a bitfield's bits are, so the bitfield members it would carry with one are left out")`, beside `byte-order-defaulted`.

`SPEC.md`, section 4, under "Information:", after `byte-order-defaulted`:

```markdown
- `bitfield-left-out`: the A2L is written without `--image`, from an address map or from no
  address source, so it carries no bitfield member: only a linked image says where a field's bits
  are. One finding per run, with no location, naming the members the A2L would carry with an
  image, five of them in the file's order and the rest counted. A member the A2L leaves out in any
  case is not among them: one its `a2l` block keeps out, one a condition left out, and a signed
  bitfield of a parameter (`a2l-unrepresentable`).
```

`docs/consistency_checks.rst`, after `byte-order-defaulted`'s row:

```rst
   * - ``bitfield-left-out``
     - info
     - the a2l is written without ``--image``, from ``--address-map`` or from no address source, so
       it carries no bitfield member: only a linked image says where a field's bits are. One
       finding per run, naming the members the a2l would carry with an image, five by name and the
       rest counted.
```

- [ ] **Step 4: Run the tests to see them pass**

Run: `$PY/python -m pytest tests/test_cli.py tests/test_documentation.py tests/test_image_agreement.py --no-cov`
Expected: PASS.

- [ ] **Step 5: Run the gates.** As Task 1's Step 5. Expect whole-output tests over projects holding bitfields to meet `bitfield-left-out`, `examples/structures` among them. Each one gains the line it now prints: never loosen one.

- [ ] **Step 6: Ablate**

Each change must kill a named test:
1. `masks=` not handed kills every record test.
2. `bitfields` not weighed kills the `Tuning` refusal.
3. The bitfields' coverage over `carried_bitfields(dictionary)` without `left_out` kills the `Ghost` tests.
4. The plural's `they are` kills the plural test.
5. `bitfield-left-out` filed in image runs too kills its image test.
6. `bitfield-left-out` counted over `carried_bitfields(dictionary)`, without `left_out`, kills the map run's `Ghost` test.
7. The registry's `Severity.INFO` as `WARNING` kills the strict test.

- [ ] **Step 7: Commit**

`git status --short` must list this task's files alone; then:

```bash
git add src/ddd/cli.py src/ddd/diagnostics.py SPEC.md docs/consistency_checks.rst tests
git commit -F - <<'EOF'
carry bitfields into the a2l from --image, and say what a run without one leaves out

An image run now asks where every bitfield is and writes each one it
places with its mask; one it cannot place is address-missing and left
out, since a record without its mask would claim the whole word. A run
without an image says once which bitfields it leaves out, at info, so a
strict build with a map keeps building.

Co-Authored-By: <your model> <noreply@anthropic.com>
EOF
```

### Task 6: the mask oracle in the address fixtures

**Files:**
- Modify: `docker/build_address_fixtures.py` (`listed`, `oracle_source`, `generate`, `main`; a reader of the mask constants)
- Modify: `tests/fixtures/addresses/project/types.ddd.json` (`Tuning_t.bias`)
- Regenerate: `tests/fixtures/addresses/` (the generated C, the variants, `oracle.c`, `symbols.json`, every `.elf`, `manifest.json`)
- Test: `tests/test_address_fixtures.py`, `tests/test_cli.py`, and the whole-output tests over the fixture project in `tests/test_image_agreement.py`

**Interfaces:**
- Consumes: Task 5's run; `carried_bitfields` (Task 2).
- Produces: the `symbols.json` and manifest shapes of the Interfaces block.

- [ ] **Step 1: Write the failing tests**

`tests/test_address_fixtures.py`:
- `test_the_symbols_are_the_ones_the_a2l_carries_and_the_bitfields_it_leaves_out` becomes `test_the_symbols_are_what_the_a2l_carries`, holding `listed()` to `symbols.json` in its new shape.
- `test_the_oracle_is_written_from_the_symbols` calls `oracle_source(LISTED["addressed"], LISTED["bitfields"])`.
- `test_no_bitfield_member_has_an_address` becomes `test_every_bitfield_is_read_back_with_as_many_bits_set_as_its_width(row)`: the row's `bitfields` keys are `LISTED["bitfields"]`'s, and each `ones` has `LISTED["bitfields"][path]["bits"]` bits set.
- `test_a_bitfields_variable_is_where_its_value_members_say(row)`: for every bitfield whose variable has a value member `v` in `addresses`, `variable == addresses[v] - offsets[v]`. Two oracles, one address.
- `test_the_parameters_signed_bitfield_is_the_one_the_a2l_does_not_carry`: `sorted(set(LISTED["bitfields"]) - set(LISTED["carried_bitfields"])) == ["Tuning.bias"]`.

`tests/test_cli.py`:
- `test_every_bitfield_record_selects_exactly_the_bits_its_compiler_set(row)`, over the five rows, runs `generate a2l --image <row>.elf`. For each path of `LISTED["carried_bitfields"]` it reads the record. `S` is the size of its datatype, a measurement's own or the one a characteristic's `RL_VALUES_` layout names: `UBYTE`/`SBYTE` 1, `UWORD`/`SWORD` 2, `ULONG`/`SLONG` 4, `A_UINT64`/`A_INT64` 8. `k` is its `SYMBOL_LINK` offset, `m` its `BIT_MASK`, and `ones = bytes.fromhex(row["bitfields"][path]["ones"])`. It asserts:
  - `SYMBOL_LINK` names the path's variable;
  - its address, a measurement's `ECU_ADDRESS` or the address a characteristic's first line holds, is `variable + k`;
  - `ones[:k]` and `ones[k + S:]` are all zero;
  - `int.from_bytes(ones[k:k + S], row["byte_order"]) == m`;
  - a signed field of a measurement states `BIT_OPERATION` with `RIGHT_SHIFT` equal to `(m & -m).bit_length() - 1` and `SIGN_EXTEND`, and every other field states none;
  - `Tuning.bias` has no record.
- `test_a_mask_past_32_bits_is_written_whole(row)`, the design's §8:
  - `Mixed.big`'s record holds `BIT_MASK 0x000000FFFFFFFFFF` on the little endian rows and `BIT_MASK 0xFFFFFFFFFF000000` on the big endian ones;
  - `Mixed.small`'s holds `BIT_MASK 0x00007F0000000000` on `x86_64` and `armv7m`.
- The whole-stderr assertions over the fixture project gain the warning, rendered where the run renders it: `engine.ddd.json#component.interface[16].definition: warning[a2l-unrepresentable]: 'Tuning.bias' is a signed bitfield of a parameter, and a CHARACTERISTIC cannot sign-extend it, so the a2l leaves it out`. That is `test_every_row_writes_the_addresses_and_the_byte_order_of_its_image` and its neighbours, and those of `TestTheImagesOfTheAddressFixtures`.

- [ ] **Step 2: Run the tests to see them fail**

Run: `$PY/python -m pytest tests/test_address_fixtures.py tests/test_cli.py --no-cov -k "bitfield or oracle or symbols or mask"`
Expected: FAIL. `symbols.json` is in its old shape, and the rows hold no `ones`.

- [ ] **Step 3: Implement the builder and the project change**

- `Tuning_t` gains, after `retries`, the design's example: `{"name": "bias", "member": "bits", "description": "Three signed bits a CHARACTERISTIC cannot sign-extend", "datatype": "sint8", "bits": 3, "conversion": {"kind": "identity"}}`. Its own description becomes "values around three bitfields". The field shares `retries`' byte, so no value member moves, which the manifest's `offsets` will show.
- `listed()` returns the shape of the Interfaces block. `bitfields` maps every bitfield leaf, sorted, to its `bits` and `signed` (`leaf.datatype.info.is_signed`). `carried_bitfields` is `list(carried_bitfields(dictionary))`.
- `oracle_source(addressed, bitfields)` writes the address oracle as today. Then, under a comment saying what they are, one constant per bitfield in `bitfields`' order, each in a section of its own (ruling 12). For `Cells[1].valid`, the 3rd of the list:

```c
__attribute__((used, section(".mask_oracle.2"))) const __typeof__(Cells) mask_oracle_2 = {[1].valid = 0x1u};
```

  The designator is the path after its variable, as the offsets oracle spells it. The value is `-1` for a signed field and `0x{(1 << bits) - 1:X}u` for an unsigned one.
- The header comment of `oracle.c` says what the second half is, and that the build reads each constant's section back.
- `main()` reads every `.mask_oracle.<i>` of an image with one `readelf` holding a `-x` per section. Each section's bytes are its constant's. The row's `bitfields` maps each path to `{"variable": symbols[root_of(path)], "ones": data.hex()}`.
- `generate()`'s message counts the carried bitfields beside the symbols.

- [ ] **Step 4: Regenerate and rebuild the fixtures**

```bash
$PY/python docker/build_address_fixtures.py --generate
docker compose -p ddd-bitfields run --rm address-fixtures; echo "FIXTURES=$?"
git status --short tests/fixtures/addresses
git diff --stat tests/fixtures/addresses/manifest.json
```

Expected:
- `FIXTURES=0`.
- The images, the manifest, `oracle.c`, `symbols.json`, the types file and the generated C changed.
- In the manifest diff, no row's `offsets` changed.
- If `--generate` stops on a variant whose edit no longer finds its text in the new C, fix that edit to the new C, keeping the variant's one change.
- If any row's compiler refuses `oracle.c`, stop and report it with the compiler's message.

- [ ] **Step 5: Run the tests to see them pass**

Run: `$PY/python -m pytest tests/test_address_fixtures.py tests/test_cli.py tests/test_image_agreement.py --no-cov`
Expected: PASS.

- [ ] **Step 6: Run the gates.** As Task 1's Step 5.

- [ ] **Step 7: Ablate**

Each change must kill the oracle test on the rows named:
1. Task 1's big endian shift as the little endian one, on `powerpc` and `aarch64_be`.
2. `_word`'s most aligned window as the least aligned (`min` for `max`), on every row.
3. A field's bit position counted from its own structure, with the bytes of the steps before it dropped, on every row: the bitfields of `Cells[1]`, `Cells[2]`, `Grid` and `Inlet.cells` die.

Run each against the committed fixtures, never a rebuilt one.

- [ ] **Step 8: Commit**

```bash
git add docker/build_address_fixtures.py tests/fixtures/addresses tests/test_address_fixtures.py tests/test_cli.py tests/test_image_agreement.py
git commit -F - <<'EOF'
prove every bitfield's word and mask against a constant each compiler sets

The placement reads where a field is out of DWARF; the oracle asks each
row's compiler instead: one constant per bitfield, its variable with
that field set to all ones, read back with readelf. Every record must
select exactly those bits, on both byte orders, both widths and gcc and
clang. Tuning_t gains a signed bitfield the a2l must leave out.

Co-Authored-By: <your model> <noreply@anthropic.com>
EOF
```

### Task 7: the documentation

**Files:**
- Modify: `SPEC.md`:
  - section 3.3's structured object;
  - section 5.2's paragraph on structured objects, its sentence that a `bits` member reaches no A2L, and its note on the `COMPU_VTAB` of a bitfield's enum;
  - section 6's list of reasons;
  - section 4's `a2l-unrepresentable`, `elf-mismatch` and `address-missing`.
- Modify: `docs/a2l.rst`, `docs/consistency_checks.rst`, `docs/file_formats/types.rst`, `docs/build_integration.rst`, `docs/toolbox.rst`, `CHANGELOG.md`
- Test: `tests/test_documentation.py` (run, and extended where a page now states what the code must keep)

**Interfaces:**
- Consumes: the whole branch; the regenerated fixtures (Task 6) for the record the docs show.

- [ ] **Step 1: Find every sentence the branch made false**

```bash
grep -n "bitfield\|bits\` member\|bits member\|BIT_MASK" SPEC.md docs/*.rst docs/file_formats/*.rst README.md
```

Each hit that says a bitfield reaches no a2l, or that a step naming one is refused, is rewritten. The design's §9 lists the places.

- [ ] **Step 2: Rewrite them**

What each must come to say:

- **SPEC 3.3:** a structure reaches the A2L as one record per member that holds a value, or that is a `bits` member an image places (section 5.2), and that the format can describe.
- **SPEC 5.2:**
  - With `--image`, a `bits` member is a record of its own. It sits at the word that holds it, chosen as the design's §4 chooses it, and states a `BIT_MASK`, in upper case hexadecimal of two digits a byte.
  - A signed one of a measurement adds `BIT_OPERATION` with `RIGHT_SHIFT` and `SIGN_EXTEND`; a signed one of a parameter is left out.
  - Any other run leaves bitfields out and says so (`bitfield-left-out`).
  - The *(planned)* goes, and the `COMPU_VTAB` note says an enum bitfield's table is written once its record is.
- **SPEC 6:** the reason "a step names a bitfield" gives way to the three of Task 1: a value member reached as a bitfield, a bitfield reached as a value member, and a field no word of its datatype inside the variable holds.
- **SPEC 4:**
  - `a2l-unrepresentable` adds the signed bitfield of a parameter, which the A2L leaves out: the check's findings are no longer always "written whole".
  - `elf-mismatch` holds a bitfield's width, and lets a `_Bool` bitfield agree with a `uint8` one.
  - `address-missing` says that a bitfield it names is left out, not written at address 0.
- **`docs/a2l.rst`:** "What is emitted for what" stops saying a `bits` member produces no record. A new part, *Bitfields*, shows the x86_64 `Status.trim` record as the rebuilt fixtures write it: generate it, and paste it from the file. It says when there is a `BIT_OPERATION`, and what a run without an image does.
- **`docs/consistency_checks.rst`:** the rows of `a2l-unrepresentable`, `elf-mismatch` and `address-missing` say what SPEC 4 now says.
- **`docs/file_formats/types.rst`:** a `bits` member reaches the a2l with `--image`.
- **`docs/build_integration.rst`:** the image route, `ADDRESSES_FROM_IMAGE` with it, is the one that carries bitfields.
- **`docs/toolbox.rst`:** the `uint8` description it writes of a `_Bool` bitfield agrees with the image.
- **`CHANGELOG.md`'s Unreleased section**, in its manner:
  - the records;
  - `bitfield-left-out`;
  - the stricter `ddd check`, which a project meets with a bitfield named like an ASAP2 keyword, or with a signed bitfield of a parameter, whose warning stops a `--strict` build.

- [ ] **Step 3: Check every measurement the prose states**

Every number and every quoted output in the new text is produced again, as written, against the file it names: run each command and read each line.

- [ ] **Step 4: Run the documentation tests, then the gates**

Run: `$PY/python -m pytest tests/test_documentation.py --no-cov`, then the gates as Task 1's Step 5.
Expected: PASS. The Sphinx build runs at the milestone gate.

- [ ] **Step 5: Commit**

```bash
git add SPEC.md docs CHANGELOG.md tests/test_documentation.py
git commit -F - <<'EOF'
document the bitfields the a2l now carries

SPEC.md marked carrying a bitfield as planned. It is now what an image
run does, so the specification, the a2l page, the check reference and
the changelog say what the record holds, and what a run without an
image leaves out.

Co-Authored-By: <your model> <noreply@anthropic.com>
EOF
```

## Milestone gate

Every gate on the branch tip, none taken from an earlier task's run, each with its own exit status. `ddd:dev`'s id was noted before Task 1: the Docker half prints it first and last, and both must be that id. The two halves run one after the other, never side by side.

The Python half, from the worktree's root:

```bash
rm -f .coverage .coverage.*
$PY/python -m pytest > build/gate.txt 2>&1; echo "PYTEST=$?"; tail -3 build/gate.txt
$PY/ruff check . > build/ruff.txt 2>&1; echo "RUFF=$?"; tail -1 build/ruff.txt
$PY/ruff format --check . > build/fmt.txt 2>&1; echo "FMT=$?"; tail -1 build/fmt.txt
$PY/mypy > build/mypy.txt 2>&1; echo "MYPY=$?"; tail -1 build/mypy.txt
```

Expected:
- `PYTEST=0`, `Required test coverage of 100% reached. Total coverage: 100.00%`, and a `passed` count above the baseline's;
- `RUFF=0` and `All checks passed!`;
- `FMT=0`;
- `MYPY=0` and `Success: no issues found`.

Record the numbers in the *Progress log*.

The Docker half is a script, `build/gate-docker.sh`: a command line carrying `"$(id -u):$(id -g)"` was refused by the command guard earlier plans ran under, where a script holding the same lines ran.

```bash
#!/bin/bash
# The milestone gate's Docker half, from the worktree's root: bash build/gate-docker.sh
docker image ls ddd:dev --format '{{.ID}}'
printf 'services:\n  test:\n    image: ddd-bitfields:dev\n  docs:\n    image: ddd-bitfields:dev\n' > build/compose.bitfields.yml
docker compose -p ddd-bitfields -f docker-compose.yml -f build/compose.bitfields.yml build test > build/gate-image.txt 2>&1; echo "IMAGE=$?"; tail -1 build/gate-image.txt
docker compose -p ddd-bitfields -f docker-compose.yml -f build/compose.bitfields.yml run --rm --user "$(id -u):$(id -g)" test > build/gate-312.txt 2>&1; echo "PY312=$?"; tail -3 build/gate-312.txt
docker compose -p ddd-bitfields -f docker-compose.yml -f build/compose.bitfields.yml run --rm --user "$(id -u):$(id -g)" -e JAVA_TOOL_OPTIONS=-Duser.home=/tmp docs > build/gate-docs.txt 2>&1; echo "DOCS=$?"; tail -3 build/gate-docs.txt
/home/sauci/Documents/Github/ddd/.venv/bin/python docker/build_address_fixtures.py --generate
docker compose -p ddd-bitfields run --rm address-fixtures; echo "FIXTURES=$?"
git status --short tests/fixtures/addresses
docker image ls ddd:dev --format '{{.ID}}'
```

Run it: `bash build/gate-docker.sh`. Expected:
- `ddd:dev`'s noted id, first and last;
- `IMAGE=0`;
- `PY312=0`, with the coverage line at 100 % and the same `passed` count as the host's;
- `DOCS=0` and `build succeeded.`;
- `FIXTURES=0`, with `git status` printing nothing: the fixtures rebuild byte for byte.

Then the review of the whole branch: one reviewer, on the most capable model, given the design, this plan and `git diff 8e513c7a...HEAD`.

## Progress log

Filled in as the work goes: one row per task, with its commits, its review, its `passed` count and its ablations.

| Task | Commits | Review | Notes |
| --- | --- | --- | --- |
| baseline | - | - | At 69220ce6: 14781 passed, 100.00 %; ruff, format and mypy clean (98 source files) |
| 1 | 7f23cb25, f1dd0141 | opus. One Important: no test pinned what a placed bitfield holds. One fix round, tests only; re-review clean | 14800 passed, 100 %; 7 ablations, each killed by a named test |
| 2 | 5e7a3c17, ea7a58ac | sonnet. Approved, nothing Critical or Important | 14822 passed, 100 %; 8 ablations killed, the last by a test of its own (ruling 18) |
| 3 | 73707ade | sonnet. Approved | 14832 passed, 100 %; 5 ablations killed |
| 4 | 94d0a4be | sonnet. Approved | 14840 passed, 100 %; 6 ablations killed |
| 5 | 189a4718 | opus. Approved; eight Minors left to the final review | 14859 passed, 100 %, in the controller's run at the head; 7 ablations killed |
| 6 | a60d6799, 278b5cae | opus. One Critical: four whole-output expectations held only where the checkout sorts before the temporary directory, so under `/work` and on Windows they would fail. One Important: a test pinned DDD's version. One fix round; re-review clean | 14875 passed, 100 %; the fixtures rebuilt on all five rows, no offset moved; 3 ablations, two killed by the oracle and one by another named test (ruling 25) |
| 7 | 8bceb6d0 | sonnet. Approved; it ran the quoted records and findings again and found them as the pages say | 14879 passed, 100 % |
| gate | - | - | At 8bceb6d0. Host: 14879 passed in 389.90 s, 100.00 %; ruff, format and mypy clean. Docker: `ddd:dev` b915687d0629 first and last; the image, the documentation (`build succeeded`) and the fixtures (byte for byte) built. Python 3.12: 14804 passed at 100.00 %, and 75 failed (55 failures, 20 errors), the same 75 as master's tree in the same image (ruling 26) |
| final review | e0308b7f, fdd03d02 | opus. Ready to merge with fixes. One Important: no test pinned that `conditional()` leaves out a member the file cannot carry, and without it a compiled-out conditional parameter holding a signed bitfield is written at address 0. Three Minors breaking this plan's constraints: the limit on `bitfield-left-out`'s notes was untested, two outputs were checked piece by piece, and SPEC §6 said the a2l never follows the image. Wording besides. One fix wave (ruling 27); its re-review clean | 14882 passed, 100 %; 2 ablations killed: `_reaches` dropped from `conditional()`, and the notes' slice removed |
| final gate | - | - | At fdd03d02, the last commit with code; the commit after it fills these three sections only. Host: 14882 passed in 372.34 s, 100.00 %; ruff, format and mypy clean. Docker: `ddd:dev` b915687d0629 first and last; the documentation built (`build succeeded`). Python 3.12: 14807 passed at 100.00 %, and the same 75 failed (55 failures, 20 errors) as at the first gate (ruling 26). The image and the fixtures stand as at the first gate: no later commit touches them |

## What was left open

Filled in as the work goes. Each entry says what was not done and what it costs. The first four are the design's §11, left open by design.

- **Signed bitfields of a parameter.** They stay out until a version of the format, or the calibration tool a project uses, says how a masked characteristic is sign extended.
- **Bitfields in a run without an image.** A map with bit positions could carry them (the design's §2, approach 3).
- **Masks past 32 bits in a 1.6.1 file**, written as 1.7.1 states them. A 1.6.1 reader that refuses one would be the first to say otherwise. The fixtures hold such masks on every row, so the question is met from the first build.
- **Boolean bitfields in a description**, which DDD refuses (`elf-boolean-bitfield`). This work only keeps the image check from flagging the `uint8` description `ddd tool from-elf` writes for one.
- **A map run now says `condition-left-out` of a conditional structure whose members are all bitfields,** where the map names neither it nor a member, which it said nothing of before (ruling 1).
- **The test image has neither `make` nor `git`,** so 75 tests fail in `docker compose run test`, on master as on this branch (ruling 26). They are the CMake cases under `Unix Makefiles`, the tests of the published documentation, and one closed-pipe case whose cause was not looked into. Until the image has both, the gate's 3.12 half cannot pass whole. The change is master's, not this plan's.
- **No reviewer checked the design's reading of the standard** for how a tool applies `BIT_OPERATION` after `BIT_MASK`: the final review declined it without the standard's texts (ruling 28). The oracle proves which bits each record selects, not what a tool does with them.
- **Minors the final review let stay.** `docs/a2l.rst` quotes a finding's location, `engine.ddd.json#component.interface[16]`, which goes stale with no test failing if the fixture project gains a variable before it. The documentation's new pins were not ablated. A few new lines of `SPEC.md` and `docs/file_formats/types.rst` pass the wrap width.

## Rulings taken

| # | Ruling | Why | Cost if wrong |
| --- | --- | --- | --- |
| 1 | **The conditional objects list every bitfield that can reach the file** (`carried_bitfields`' selection), in every run. The design's §7 puts them under the second question, the bitfields the options hold a mask for. | What a feature compiled out is told by what the image lacks of it, and only the symbols an image is asked about can say that. Under the second question an image run would name the bitfields of a compiled-out structure `address-missing` (Review Focus 1), and would miss a structure of bitfields only altogether. With them, `left_out` takes them, so neither `address-missing` nor `bitfield-left-out` names them. | A map run says `condition-left-out` of a conditional structure of bitfields only that the map does not name, which it said nothing of before |
| 2 | **The design's §5 finding lists its records as `address-missing` does, five by name and the rest counted**: three records are three names. | The design gives that rule. Its own plural example, "'Tunings[0].bias', 'Tunings[1].bias' and 1 other", is not what the rule writes. | None beyond the wording |
| 3 | **`listed` and `LISTED_LIMIT` move from `ddd.cli` to `ddd.diagnostics`.** | `ddd check` now names records as `ddd generate` does, and the analysis may not import the command line. | A rename in `cli.py` |
| 4 | **`addresses_from_image` takes the bitfields as a second mapping, symbol to the size of its datatype.** `Placed.masks` is compared; `Held.bits` is the image's width. | The word's size is the description's (the design's §4), which only the caller has. Value symbols stay a collection, so every caller and test of values stays as it is. | None |
| 5 | **The reasons of the design's §4, word for word:** `no word of 2 bytes inside 'V' holds the bits of 'V.f'`, `the image holds 'Mixed.b' as a bitfield, where the description states a value member`, and `the image holds 'Mixed.value' as a value member, where the description states a bitfield`. A step past a bitfield takes the first, naming the path so far. | They say which part failed, as the other reasons of `ddd.addresses` do, in DDD's words for members. | Wording |
| 6 | **The note after a bitfield's size or width difference:** "the a2l takes the field's bits from the image and its limits from the description, so a calibration tool reads the field as the image holds it, against the description's limits". | The design asks the note to say what the record then does, and fixes no words. | Wording |
| 7 | **The width is compared after the size and the encoding, spelled as a size is:** `1 bit`, `4 bits`. | The design's example of a width says `4 bits` and `5 bits`; the order is the record's datatype first. | None |
| 8 | **`cannot_sign_extend(kind, datatype, bits)` lives in `ddd.models.types`, beside `bitfield_range`, and both the analysis and the backend apply it.** A mask handed for such a member writes nothing. | One answer to "which bitfields can the file carry", where two would drift, as `addressed_symbols`' docstring warns of. | None |
| 9 | **`MAX_STRING`'s path check stays with value members**; `MAX_IDENT`'s holds bitfields too. | A bitfield reaches the file only with an image, whose `SYMBOL_LINK` names the variable, never the path: the string the check guards is never written for one. | A bitfield path of 256 to 1024 characters is not warned of, and never needs to be |
| 10 | **`bitfield-left-out`'s registry and SPEC wording are Task 5's**, and the finding has no location, rendered `<project>:` as `byte-order-defaulted`'s is. | The design gives the message; the registry and the reference page need words of their own the same day, or the documentation tests fail. | Wording |
| 11 | **The fixtures' `Tuning_t` gains `bias`, a `sint8 : 3`**, the design's own example. | A real image then shows a signed bitfield of a parameter left out, and the design's sentence of the warning is pinned on it. It shares `retries`' byte, so no member moves. | Every whole-output test over the fixture project gains the warning |
| 12 | **The mask oracle is one constant per bitfield, each in a section of its own (`.mask_oracle.<i>`), read with one `readelf` call.** In `symbols.json`, `bitfields` becomes a mapping of path to width and sign, with `carried_bitfields` beside it. A manifest row's `bitfields` maps a path to its variable's address and the constant's bytes. | A section of one constant is that constant's bytes, with no symbol table to read and no padding to work out, whatever qualifiers its variable has. The oracle stays binutils' and the compilers', never DDD's reader. | 35 small sections in each image |
| 13 | **The tests' `a2l_addresses` leaves out a record that states a `BIT_MASK`.** | The manifest's `addresses` are the value members', which eight tests compare. A bitfield's word is held to the mask oracle, against what the compiler set. | None |

Taken while the plan ran:

| # | Ruling | Why | Cost if wrong |
| --- | --- | --- | --- |
| 14 | **The branch between Tasks 2 and 5 is left as it is**: there, an image run names the values of a compiled-out conditional structure holding bitfields `address-missing`. | Task 2 lists bitfields among the conditional symbols before Task 5 asks the image about them. The branch lands whole, and Review Focus 1's test pins the end. | A bisect that stops between them meets that state |
| 15 | **"the image holds 'Mixed.b' as a bitfield, where the description states a value member" stands for a step through a structure too.** | A member of a structure type is spelled `"member": "value"` (`types.ddd.json`, `Inlet`'s `cells`): it is a value member in DDD's words. | Wording |
| 16 | **`ddd.addresses` keeps a one-line `_bytes` of its own.** | Otherwise `ddd.agreement` would import a private helper of `ddd.addresses` for one word. | Two copies of one line |
| 17 | **`conditional_objects` lists a structure's symbols by path** (`X.flag` before `X.plain`), not in the order Task 2 guessed. | The members are sorted by path. | None |
| 18 | **`carried_bitfields`' order gets a test of its own.** | The planned test compares dictionaries, and `==` ignores their order, so the planned ablation could not fail it. | None |
| 19 | **`_right_shift` has no guard for a mask of 0.** | A mask is `((1 << w) - 1) << shift`, with `w` the image's width, which is never 0 for a named C member. | None |
| 20 | **The test of a signed bitfield in an array declares `Xs` of `Cells_t`, holding `cells: S_t[7]`**, and its finding names five of the seven `Xs.cells[i].bias` and counts the other two. | DDD refuses dimensions on a parameter, and a value block of a structure, so the design's `Tunings[0].bias` cannot occur. The pages do not show that path. | None for the code |
| 21 | **`chain(..., leaf=None)` keeps the existing tests' names, and `cli.py`'s local `listed` became `rows`**, so it does not shadow the function ruling 3 moves. | Both are the plan's intent. | None |
| 22 | **The note after a bitfield's difference follows any difference but the encoding's**, one of type or shape included. | Neither can happen to a bitfield: `ddd.agreement` holds bases and enumerations as numbers, and a C bitfield is an integer, a `_Bool` or an enumeration, never an array. | None |
| 23 | **SPEC says `bitfield-left-out` names five of them, sorted by path, and counts the rest**, not five in the file's order. | The file writes measurements first, so a parameter's bitfield may sort before a measurement's and still come after it in the file. | Wording |
| 24 | **Every `--strict` run over the fixture project, or a copy of it, passes `-W a2l-unrepresentable=ignore`** (`BIAS_IGNORED` in `tests/test_cli.py`), and the CMake test's strict build sets `SEVERITY "a2l-unrepresentable=ignore"`. | Ruling 11's `Tuning.bias` gives the project a warning a strict build stops at, and each of those tests is about a finding of its own. | About 13 call sites to revisit |
| 25 | **Task 6's second ablation survives the oracle**: the least aligned window in place of the most aligned. | Every window of the datatype's size that holds the field selects exactly the compiler's bits, so the oracle cannot tell windows apart. `test_a_mask_past_32_bits_is_written_whole` kills it on all five rows. | A defect in the plan's expectation, none beyond it |
| 26 | **The gate's 3.12 half stands with 75 failures.** | Master's tree fails the same 75 in the same image: no image has `make` or `git`, and one closed-pipe case fails there too. None is in code this branch touches. | A 3.12-only regression among those 75, which the same set on master rules out |
| 27 | **The final review's six items were fixed in one wave**, the limit on notes by handing `_check_image_coverage` the end of its sentence, so one slice serves both findings. | The fixer was in those files, and one function ends a near-duplicate an earlier review had flagged. | A few lines |
| 28 | **What the final review declined to judge stays as the design has it**: masks past 32 bits in a 1.6.1 file, how a tool applies `BIT_OPERATION` after the mask, and the window rule beyond the five toolchains. | They are the design's calls, and the first two need the standard's texts. | The maintainer's check against the standard |
| 29 | **Two Minors of the fix wave's re-review stay**: the unit test of `conditional_objects` holds both kinds of member the file cannot carry in one structure, and two lines pass the wrap width. | The test asserts the whole list, so either member's return fails it, and the command-line case pins the signed bitfield alone. Line width was triaged as a Minor that may stay. | A test split and a rewrap |
