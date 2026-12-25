# Pairing the Variables of Two Deliveries

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a comparison of two deliveries decides which variable is which before it looks at a member, and says of each what section 4.1 of the specification says: one variable under two forms, a name another object took, a constant respelled, the condition of an input a component reads alone.

**Architecture:** one class of `ddd.compare` pairs the variables of the two sides, plain and structured in one map, by `id` and then by name. A member is looked for only inside the variable its own is paired with. What is said of a pair, what is gone, what is new, which name another object took and whether two references name one object are all read from that one pairing, where today three places answer them, each by itself.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pydantic 2, pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages.

**Spec:** [`SPEC.md`](../../../SPEC.md) section 4.1, and the decisions recorded in [the plan that corrected it](2026-12-25-spec-review-fixes.md), findings 3, 4 and 5 with rulings 5, 12, 13 and 14.

## What this answers

The review of the code against the corrected specification, made on 2026-12-25. Its report is not kept in the repository. The maintainer asked for its first three findings and for the three rules the specification has bound since [#110](https://github.com/Sauci/ddd/pull/110) and the tool did not follow.

| | Today | Asked |
| --- | --- | --- |
| 1 | A structured variable renamed, under its `id`, onto the name of one deleted in the same delivery: a member path the two share is paired by its spelling although the variables are two, and the candidate "can replace" a baseline whose readers then read the other object's storage | `reused-name`, and the members of the deleted variable gone |
| 2 | A structured variable's name taken by another structured variable, or a structured variable renamed, where the two share no member path: said nowhere, and the rename is missing from the migration map | said at the variable |
| 3 | A reference that keeps its spelling while the name passed to another object: said only where the newcomer states an `id` | `changed-interface`, `now names a different object`, whatever the newcomer states |
| 4 | A `uint8` that becomes a structure under its name and `id`: one object gone, the leaves new, and a replacement where nobody read it | one `changed-interface` at the variable |
| 5 | A constant respelled `2` to `2.0`, or `0.0` to `-0.0`: silence, and a replacement | `changed-interface` |
| 6 | A condition added to an input of a component read alone, or replaced: `narrowed-condition`, an error | `removed-input` where added, `changed-condition` where replaced |

One smaller point of that review comes with the first row, being the same cause: with `duplicate-id` relaxed and one `id` on two axes, a curve moved from the one to the other said nothing.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/compare-pairs-variables`, cut from `origin/master` at `ee2e8a6e`. The main checkout and the other worktrees are not touched.
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A finding is asserted by its whole message**, and a test of a verdict by the exit code and the verdict line.
- **What a comparison said rightly, it still says**, in the same words: no test of `tests/test_compare.py` that holds a finding changes, but for one that holds a sentence section 4.1 no longer has.
- **The scope** is the six rows above. What the review found beside them stays where it is, a component compared with the project it comes from included, which is the maintainer's to decide.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Code <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

Deliveries a user is likely to have that section 4.1 does not name. Each is pinned in the task that owns it.

1. **A baseline archived before ids existed**, format 5 or older, whose plain object has become a structure (Task 3). It pairs by name, so it is the one `changed-interface`, and never a rename.
2. **Two variables that swap names and forms** in one delivery, each keeping its `id` (Task 3). Two renames, two reused names and two changes of form, each at its variable, and no member of the one taken for a member of the other.
3. **An input and an output of a component read alone that change form** (Task 3). The input names its one reader, the output says that its readers are not known, and both are errors.
4. **A naming sweep over thousands of structured variables** (Task 1). The comparison stays linear in the number of members.
5. **A dictionary edited by hand whose members name a variable it does not list** (Task 1). Its members pair as before, by the variable name and `id` each of them states, and nothing that compared clean reads as gone and new.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/compare.py` | the pairing, the change of form, the two rules on constants and conditions | 1 to 5 |
| `src/ddd/diagnostics.py` | the texts of the checks whose reach changes | 3, 5 |
| `tests/test_compare.py` | the behaviour, through `resolve` and `ddd compare` | 1 to 5 |
| `tests/test_comparison_tables.py` | no property both forms state is left out of the comparison across them | 3 |
| `SPEC.md` | the sentences of 4.1 that findings 1 and 2 complete | 1, 2 |
| `docs/comparing_deliveries.rst`, `docs/consistency_checks.rst`, `CHANGELOG.md` | what a user reads | with the task that changes the behaviour |

## Interfaces Between Tasks

```python
# ddd.compare, Task 1
type _Variable = ResolvedObject | ResolvedInstance

def _pair(was: Mapping[str, str | None], now: Mapping[str, str | None]) -> dict[str, str]
    # the names of the baseline's variables and their ids against the candidate's: which name of
    # the candidate each name of the baseline is, by id and then by name

class _Variables:
    was: dict[str, _Variable]       # by name, the plain and the structured of the baseline
    now: dict[str, _Variable]       # of the candidate
    def __init__(self, baseline: DataDictionary, candidate: DataDictionary) -> None
    def same(self, before: str, after: str) -> bool    # do two references name one object?
    pairs: Pairing                  # what a rename and the migration map are said of
    removed: list[_Joined]          # in the order `ddd list` gives, as the two others are
    added: list[_Joined]

# unchanged for their callers
def compare(baseline, candidate, bag, *, location, baseline_alone, candidate_analysed) -> Pairing
def renames(paired: Sequence[tuple[_Joined, _Joined]]) -> list[dict[str, str]]
```

---

### Task 1: Members inside their variable, references through the pairing

**Files:** modify `src/ddd/compare.py`, `SPEC.md` (4.1, the paragraph on a member's identity), `docs/comparing_deliveries.rst`, `CHANGELOG.md`. Test: `tests/test_compare.py`, `tests/test_documentation.py`.

- [ ] **Step 1: Write the failing tests** in a new class `TestAMemberIsLookedForInItsOwnVariable`:
  - row 1 through `ddd compare`: `Inlet` {`raw`} with an `id`, `Outlet` {`level`} without one and read by `Panel`; the candidate holds `Outlet` with the `id` of `Inlet` and {`raw`, `level`}. Exactly `renamed-object` for `Inlet.raw`, `reused-name` for `Outlet.level` with the note `the object now under it is the baseline's 'Inlet'`, `removed-object` for `Outlet.level`, read by `Panel`, and `added-object` for `Outlet.level`; exit 1 and "cannot replace";
  - its mirror: `Outlet` {`level`} renamed under its `id`, and another structured variable without an `id` taking the name with {`level`}: the member pairs with the renamed variable's;
  - row 3, through `ddd compare`, with `reused-name` as it is and relaxed to a warning: `changed-interface` naming `axis=Speed_ax (now names a different object) != axis=Speed_ax`, whichever of the two axes states an `id`;
  - the smaller point: one `id` on two axes under `-W duplicate-id=ignore`, the curve moved from `Ax` to `Bx`, is `changed-interface` with `references: axis=Bx != axis=Ax`;
  - review focus 5, a dictionary read back whose `instances` were taken out: compared with itself it is clean, and with its variable renamed under the `id` its members state it is a rename of each;
  - review focus 4: 4,000 structured variables of two members, all renamed under their `id`, compared within the time bound `TestTheLostIdentityNoteIsBounded` uses.
- [ ] **Step 2: Run them**, `$PY/python -m pytest tests/test_compare.py --no-cov -k <class>`, and read each failure: a missing finding, not an error of the fixture.
- [ ] **Step 3: Implement** `_pair` over names and ids, and `_Variables` with `was`, `now`, `pairs`, `removed`, `added` and `same`. `_compare_references` and `_lost_identity_note` take the `_Variables` in place of the two maps; `_same_referent` and `_referent_identity` go.
- [ ] **Step 4: Run** the files that ask the comparison: `tests/test_compare.py`, `test_compare_deliveries.py`, `test_comparison_tables.py`, `test_gui_compare.py`, `test_structures.py`, `test_constants.py`, `test_point_counts.py`, `test_sections.py`, `test_plugins.py`, `test_dictionary_round_trip.py`, `test_documentation.py`, all with `--no-cov`, then mypy.
- [ ] **Step 5: Complete the text**: a member is looked for only in the variable its own is paired with, at the same path below it. The page says the same, the changelog has its entry and its line in the index of what the entries ask.
- [ ] **Step 6: Commit** `pair the variables of two deliveries before their members`.

### Task 2: What no shared path can say is said at the variable

**Files:** modify `src/ddd/compare.py`, `SPEC.md` (4.1: `renamed-read-object`, `reused-name`, `--renames`, the paragraph on a variable without a leaf), the two pages, `CHANGELOG.md`. Test: `tests/test_compare.py`.

- [ ] **Step 1: Write the failing tests** in a new class `TestAVariableThatSharesNoMemberPathIsSaidAtTheVariable`:
  - `State`, an `Inlet_t` {`latest`, `raw`}, becomes a `Fan_t` {`duty`} under another `id`: `reused-name` for `State`, once, and "cannot replace";
  - `State` renamed `Status` under its `id`, its one member renamed as well: `renamed-object` for `State`, `renamed-read-object` where `Panel` reads it, and `--renames` holds `[{"id": "<id>", "from": "State", "to": "Status"}]`;
  - a structured variable taking the name of a leafless one, and the reverse: one `reused-name` at the variable;
  - the two share one path of three: said at that path, and not at the variable.
- [ ] **Step 2: Run them**; the first two fail for want of the finding.
- [ ] **Step 3: Implement**: the pair of variables stands in `pairs` where no path is shared, and `_report_reused_names` walks the names the two sides share.
- [ ] **Step 4: Complete the text** in the four places, with the tests that hold them.
- [ ] **Step 5: Run the files of Task 1**, and commit `say at the variable what no member path can carry`.

### Task 3: One variable in two forms

**Files:** modify `src/ddd/compare.py`, `src/ddd/diagnostics.py`, the two pages, `CHANGELOG.md`. Test: `tests/test_compare.py`, `tests/test_comparison_tables.py`.

- [ ] **Step 1: Write the failing tests** in a new class `TestAVariableThatChangesFormIsOneVariable`:
  - `Flags`, a `uint8` read by `Panel`, becomes a `Flags_t` of two bits under its name, with an `id` and without: exactly `changed-interface` with `'Flags' is not the same object any more (form: structure 'Flags_t' != plain uint8), read by Panel`, and an `added-object` for each leaf; "cannot replace";
  - the reverse: the same finding with the two forms exchanged, and a removal for each leaf;
  - another `id` under the name, in both directions: `reused-name` at `Flags`, once, the removals and the additions, and no `changed-interface`;
  - a rename with the change of form: `renamed-object`, or `renamed-read-object` where it is read, once at the variable, and one row of the map under the variable's `id`;
  - beside the change of form, each as for any variable: `volatile` turned on where it is read, inside the one `changed-interface`, and where it is not, `changed-storage`; the section and the raster; the producer; the condition; `kind`, shape and `local` inside the one `changed-interface`;
  - limits, an `init` and an `a2l` block of the plain object: nothing said of them;
  - review focus 1, 2 and 3.
- [ ] **Step 2: Write the failing guard** in `tests/test_comparison_tables.py`: every field that `ResolvedObject` and `ResolvedInstance` both have is compared across the forms, or is excused there with its reason.
- [ ] **Step 3: Implement** the table of a pair across the forms, `form`, `kind`, `shape` and `local`, the storage fields both forms share, and `_compare_declaration` as it stands. The shape defers to its values where a side records no spelling.
- [ ] **Step 4: Bring the text of `changed-interface`** in the registry, the two pages and the changelog in step.
- [ ] **Step 5: Run the files of Task 1**, and commit `report a variable that changes form as one changed interface`.

### Task 4: A constant is compared as the outputs spell it

**Files:** modify `src/ddd/compare.py`, the two pages, `CHANGELOG.md`. Test: `tests/test_compare.py`.

- [ ] **Step 1: Write the failing tests** in `TestConstantsAndRastersAreComparedAsEntries`, each with a described and a dumped baseline: `2` to `2.0` is `(value: 2.0 != 2)`, and the reverse; `0.0` to `-0.0` is `(value: -0.0 != 0.0)`; `2.0` to `2.00`, `1000.0` to `1e3` and `0` to `-0` are clean; a constant that arrived as `2.0` is told as `2.0`.
- [ ] **Step 2: Run them**; the first two say nothing, and the last says `2`.
- [ ] **Step 3: Implement**: the value is compared and told as the header's macro and the `SYSTEM_CONSTANT` spell it.
- [ ] **Step 4: Bring the pages and the changelog in step, run the files, and commit** `compare a constant as the outputs spell it`.

### Task 5: The condition of an input is its reader's

**Files:** modify `src/ddd/compare.py`, `src/ddd/diagnostics.py`, the two pages, `CHANGELOG.md`. Test: `tests/test_compare.py`.

- [ ] **Step 1: Write the failing tests** in `TestWhatAComponentReadAloneKeepsToItself`, `Panel` read alone on both sides with its one input `Speed`, plain, structured and changing form:
  - a condition added: `removed-input`, `'Speed': condition none became 'defined(TURBO)', so Panel no longer reads it in a build where that condition is false, which harms nobody`, and "can replace";
  - replaced: `changed-condition`, `…, so the builds Panel reads it in have changed`; dropped: `changed-condition`, `…, so Panel now reads it in every build`;
  - a candidate that holds a producer, the project or `Panel` producing it now: `narrowed-condition` where added, as today;
  - a project that relaxes `missing-producer`: `narrowed-condition`, as the maintainer decided on 2026-12-25;
  - `ddd check --standalone --baseline` over the same pair: the same finding.
- [ ] **Step 2: Run them**; the first three fail on `narrowed-condition` or on the words.
- [ ] **Step 3: Implement** in `_compare_declaration`, where neither side holds a producer and the baseline is a component read alone.
- [ ] **Step 4: Bring the registry, the pages and the changelog in step, run the files, and commit** `grade the condition of a lone component's input as its reader's`.

### Task 6: Verification

- [ ] **Step 1: The gate**, whole, in the background, then ruff, the format, mypy and the documentation build.
- [ ] **Step 2: Each new branch ablated** in a scratch worktree, `__pycache__` cleared: the named test dies.
- [ ] **Step 3: The review's own instruments** again, over the finished code: its cases, its oracle of 4.1 over pairs of generated deliveries with the owed rules taught to it, and what a reader compiled against the baseline finds.
- [ ] **Step 4: One independent reviewer** over the whole branch, given the specification and not this plan's conclusions.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **Where no path is shared, the variable speaks.** Section 4.1 had a variable with leaves say a rename and a reused name at each of its leaves' paths, and left the case of two structures with no path in common to nobody. It is said once at the variable, as for a variable with no leaf. Cost: a script that expects every row of the migration map for a structured variable to hold a member's path meets one that does not, in the case that had no row at all.
2. **The change of form is spelled as a property**, `form: structure 'Flags_t' != plain uint8`, in the finding's own way of naming what differs. Cost: a word no description file holds.
3. **A constant is told as the outputs write it**, `2.0` and not `2`, in `added-constant` too. Cost: none seen; a whole number reads as it did.
