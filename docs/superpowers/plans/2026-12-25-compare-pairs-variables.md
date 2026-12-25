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

1. **A baseline archived before ids existed**, format 5 or older, whose plain object has become a structure (Task 1). It pairs by name, so it is the one `changed-interface`, and never a rename.
2. **Two variables that swap names and forms** in one delivery, each keeping its `id` (Task 1). Two renames, two reused names and two changes of form, each at its variable, and no member of the one taken for a member of the other.
3. **An input and an output of a component read alone that change form** (Task 1). The input names its one reader, the output says that its readers are not known, and both are errors.
4. **A naming sweep over thousands of structured variables** (Task 1). The comparison stays linear in the number of members.
5. **A dictionary edited by hand whose members name a variable it does not list** (Task 1). Its members pair as before, by the variable name and `id` each of them states, and nothing that compared clean reads as gone and new.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/compare.py` | the pairing, the change of form, the two rules on constants and conditions | 1 to 3 |
| `src/ddd/diagnostics.py` | the texts of the checks whose reach changes | 1, 3 |
| `tests/test_compare.py` | the behaviour, through `resolve` and `ddd compare` | 1 to 3 |
| `tests/test_comparison_tables.py` | no property both forms state is left out of the comparison across them | 1 |
| `tests/test_documentation.py` | what the pages and the specification say, against what the tool prints | 1 to 3 |
| `SPEC.md` | the sentences of 4.1 that say where a member is looked for, and what is said at the variable | 1 |
| `docs/comparing_deliveries.rst`, `docs/consistency_checks.rst`, `CHANGELOG.md` | what a user reads | with the task that changes the behaviour |

## Interfaces Between Tasks

```python
# ddd.compare, Task 1
type _Variable = ResolvedObject | ResolvedInstance

def _pair(was: Mapping[str, str | None], now: Mapping[str, str | None]) -> dict[str, str]
    # what the candidate calls each variable of the baseline that it still has, each side given as
    # the names of its variables and the id each states: by id first, then by name

class _Variables:
    was: _Side                      # the variables of the baseline by name, and the members of each
    now: _Side                      # of the candidate
    called: dict[str, str]          # what `_pair` answers
    matched: list[tuple[_Variable, _Variable]]   # each variable both sides have
    pairs: Pairing                  # what a rename and the migration map are said of
    removed: list[_Joined]          # in the order `ddd list` gives, as the lists above are
    added: list[_Joined]
    def __init__(self, baseline: DataDictionary, candidate: DataDictionary) -> None
    def same(self, before: str, after: str) -> bool    # do two references name one object?

# unchanged for their callers
def compare(baseline, candidate, bag, *, location, baseline_alone, candidate_analysed) -> Pairing
def renames(paired: Sequence[tuple[_Joined, _Joined]]) -> list[dict[str, str]]
```

---

### Task 1: The variables are paired before their members

**Files:** modify `src/ddd/compare.py`, `src/ddd/diagnostics.py`, `SPEC.md` (4.1: a member's identity, `renamed-read-object`, `reused-name`, `--renames`, the paragraph on a variable without a leaf; the glossary's instance), the two pages, `CHANGELOG.md`. Test: `tests/test_compare.py`, `tests/test_comparison_tables.py`, `tests/test_documentation.py`.

- [ ] **Step 1: Write the failing tests of where a member is looked for**, in `TestAMemberIsLookedForInItsOwnVariable` and `TestAReferenceFollowsThePairing`:
  - row 1 through `ddd compare`: `Inlet` {`raw`} with an `id`, `Outlet` {`level`} without one and read by `Panel`; the candidate holds `Outlet` with the `id` of `Inlet` and {`raw`, `level`}. Exactly `renamed-object` for `Inlet.raw`, `reused-name` for `Outlet.level` with the note `the object now under it is the baseline's 'Inlet'`, `removed-object` for `Outlet.level`, read by `Panel`, and `added-object` for `Outlet.level`; exit 1 and "cannot replace";
  - its mirror: `Outlet` {`level`} renamed under its `id`, and another structured variable without an `id` taking the name with {`level`}: the member pairs with the renamed variable's;
  - row 3, through `ddd compare`, with `reused-name` as it is and relaxed to a warning: `changed-interface` naming `axis=Speed_ax (now names a different object) != axis=Speed_ax`, whichever of the two axes states an `id`;
  - the smaller point: one `id` on two axes under `-W duplicate-id=ignore`, the curve moved from `Ax` to `Bx`, is `changed-interface` with `references: axis=Bx != axis=Ax`;
  - review focus 5, a dictionary read back whose `instances` were taken out: compared with itself it is clean, and with its variable renamed under the `id` its members state it is a rename of each;
  - review focus 4: 4,000 structured variables of two members, all renamed under their `id`, compared within the time bound `TestTheLostIdentityNoteIsBounded` uses.
- [ ] **Step 2: Write the failing tests of what no shared path can say**, in `TestAVariableThatSharesNoMemberPathIsSaidAtTheVariable`:
  - `State`, an `Inlet_t` {`latest`, `raw`}, becomes a `Fan_t` {`duty`} under another `id`: `reused-name` for `State`, once, and "cannot replace";
  - `State` renamed `Status` under its `id`, its one member renamed as well: `renamed-object` for `State`, `renamed-read-object` where `Panel` reads it, and `--renames` holds `[{"id": "<id>", "from": "State", "to": "Status"}]`;
  - a structured variable taking the name of a leafless one, and the reverse: one `reused-name` at the variable;
  - the two share one path of three: said at that path, and not at the variable.
- [ ] **Step 3: Write the failing tests of the change of form**, in `TestAVariableThatChangesFormIsOneVariable`:
  - `Flags`, a `uint8` read by `Panel`, becomes a `Flags_t` of two bits under its name, with an `id` and without: exactly `changed-interface` with `'Flags' is not the same object any more (form: structure 'Flags_t' != plain uint8), read by Panel`, and an `added-object` for each leaf; "cannot replace";
  - the reverse: the same finding with the two forms exchanged, and a removal for each leaf;
  - another `id` under the name, in both directions: `reused-name` at `Flags`, once, the removals and the additions, and no `changed-interface`;
  - a rename with the change of form: `renamed-object`, or `renamed-read-object` where it is read, once at the variable, and one row of the map under the variable's `id`;
  - beside the change of form, each as for any variable: `volatile` turned on where it is read, inside the one `changed-interface`, and where it is not, `changed-storage`; the section and the raster; the producer; the condition; `kind`, shape and `local` inside the one `changed-interface`;
  - limits, an `init` and an `a2l` block of the plain object: nothing said of them;
  - review focus 1, 2 and 3.
- [ ] **Step 4: Write the failing guard** in `tests/test_comparison_tables.py`: every field that `ResolvedObject` and `ResolvedInstance` both have is compared across the forms, or is excused there with its reason.
- [ ] **Step 5: Run them**, `$PY/python -m pytest tests/test_compare.py --no-cov -k <class>`, and read each failure: a missing finding, not an error of the fixture.
- [ ] **Step 6: Implement** `_pair` over names and ids, and `_Side` and `_Variables`. A member is looked for in the variable its own is paired with; the pair of variables stands in `pairs` where no path is shared; `_report_reused_names` walks the names the two sides share. The table of a pair across the forms holds `form`, `kind`, `shape` and `local`, and the shape defers to its values where a side records no spelling. `_compare_references` and `_lost_identity_note` take the `_Variables` in place of the two maps; `_same_referent`, `_referent_identity` and `_states_different_identities` go.
- [ ] **Step 7: Complete the text** in the registry, `SPEC.md`, the two pages and the changelog, with the tests that hold it.
- [ ] **Step 8: Run** the files that ask the comparison: `tests/test_compare.py`, `test_compare_deliveries.py`, `test_comparison_tables.py`, `test_gui_compare.py`, `test_structures.py`, `test_constants.py`, `test_point_counts.py`, `test_sections.py`, `test_plugins.py`, `test_dictionary_round_trip.py`, `test_documentation.py`, `test_transcripts.py`, all with `--no-cov`, then mypy and the documentation build, and commit `pair the variables of two deliveries before their members`.

### Task 2: A constant is compared as the outputs spell it

**Files:** modify `src/ddd/compare.py`, the two pages, `CHANGELOG.md`. Test: `tests/test_compare.py`.

- [ ] **Step 1: Write the failing tests** in `TestConstantsAndRastersAreComparedAsEntries`, each with a described and a dumped baseline: `2` to `2.0` is `(value: 2.0 != 2)`, and the reverse; `0.0` to `-0.0` is `(value: -0.0 != 0.0)`; `2.0` to `2.00`, `1000.0` to `1e3` and `0` to `-0` are clean; a constant that arrived as `2.0` is told as `2.0`.
- [ ] **Step 2: Run them**; the first two say nothing, and the last says `2`.
- [ ] **Step 3: Implement**: the value is compared and told as the header's macro and the `SYSTEM_CONSTANT` spell it.
- [ ] **Step 4: Bring the pages and the changelog in step, run the files, and commit** `compare a constant as the outputs spell it`.

### Task 3: The condition of an input is its reader's

**Files:** modify `src/ddd/compare.py`, `src/ddd/diagnostics.py`, the two pages, `docs/command_line_interface.rst`, `CHANGELOG.md`. Test: `tests/test_compare.py`, `tests/test_documentation.py`.

- [ ] **Step 1: Write the failing tests** in `TestTheConditionOfAnInputReadAloneIsItsReaders`, a component read alone on both sides with its one input `Speed`, plain, structured and changing form:
  - a condition added: `removed-input`, `'Speed': condition none became 'defined(TURBO)', so Sup no longer reads it in a build where that condition is false, which harms nobody`, and "can replace";
  - replaced: `changed-condition`, `…, so the builds Sup reads it in have changed`; dropped: `changed-condition`, `…, so Sup now reads it in every build`;
  - a candidate that holds a producer, the project or the component producing it now: `narrowed-condition` where added, as today;
  - a project as the candidate that holds none, `missing-producer` relaxed, whether the condition is the component's own or another one's declared before it, and an archived dump as the candidate: `narrowed-condition` where added, as today (ruling 6; added after the review);
  - a project as the baseline, one that relaxes `missing-producer`: `narrowed-condition`, as the maintainer decided on 2026-12-25;
  - `ddd check --standalone --baseline` over the same pair: the same finding.
- [ ] **Step 2: Run them**; the first three fail on `narrowed-condition` or on the words.
- [ ] **Step 3: Implement** in `_compare_declaration`, where both sides are a component read alone and neither holds a producer.
- [ ] **Step 4: Bring the registry, the pages and the changelog in step, run the files, and commit** `grade the condition of a lone component's input as its reader's`.

### Task 4: Verification

- [ ] **Step 1: The gate**, whole, in the background, then ruff, the format, mypy and the documentation build.
- [ ] **Step 2: Each new branch ablated** in a scratch worktree, `__pycache__` cleared: the named test dies.
- [ ] **Step 3: The review's own instruments** again, over the finished code: its cases, its oracle of 4.1 over pairs of generated deliveries with the owed rules taught to it, and what a reader compiled against the baseline finds.
- [ ] **Step 4: One independent reviewer** over the whole branch, given the specification and not this plan's conclusions.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **Where no path is shared, the variable speaks.** Section 4.1 had a variable with leaves say a rename and a reused name at each of its leaves' paths, and left the case of two structures with no path in common to nobody. It is said once at the variable, as for a variable with no leaf. Cost: a script that expects every row of the migration map for a structured variable to hold a member's path meets one that does not, in the case that had no row at all.
2. **The change of form is spelled as a property**, `form: structure 'Flags_t' != plain uint8`, in the finding's own way of naming what differs. Cost: a word no description file holds.
3. **A constant is told as the outputs write it**, `2.0` and not `2`, in `added-constant` too. Cost: none seen; a whole number reads as it did.
4. **A referent one side does not hold is compared as it is written.** The pairing can only speak of an object both sides have. A reference to a name neither delivery declares, which only a dictionary written by hand or by a forced dump holds, is the same reference where it is spelled the same. Cost: none seen; it is what the comparison did before.
5. **The entries of the changelog that describe these checks are amended, not added to**, where the check or the rule has not been released: a reader of the next release meets each of them once, as it is. What 0.11.0 already did and this changes has an entry of its own. Cost: the history of an unreleased sentence is in the commits alone.
6. **The condition of an input is its reader's between two component files alone.** Task 3 first graded it so wherever the candidate held no producer, which is how 4.1 had put it since [#110](https://github.com/Sauci/ddd/pull/110), and which takes in a project that relaxes `missing-producer`. The review of this branch showed what that lets through. `Panel` reads `Speed` in every build; the project lists `Dash` before it, which reads `Speed` where `TURBO` is defined, and nobody produces it. DDD defines it there, under the condition of its first declaration, `Dash`'s. The comparison of `Panel`'s file with that project said that `Panel` no longer reads `Speed` where `TURBO` is not defined, and "can replace", where the very same `Panel` does not link; the tool before this branch refused it. So the rule asks for a component file on both sides, and 4.1 says so. A project defines its objects, which is the reason the maintainer gave for a project as the baseline, and an archived dictionary does not say how it was read and is taken for a project's. This narrows ruling 12 of the plan before this one. Cost: the next version of a component, given inside a project of its own that still lacks the producer, is refused where the same file given by itself passes.

## Left open

- **A component compared with the project it comes from.** What a reader may not state of its input is told as changed there, the `init`, the section and the producer that the project gives it, and where the project's tables keep their point counts. Whether it should be is the maintainer's to decide, and nothing here touches it.
- **Smaller points of the comparison** that the same review found, and that share no cause with these: how an `init` respelled, or resized with its text, is told; whether `export` is weighed as stated or as the file carries it; whether an input that went is said against a project as well; an enumerator of a type no object names; the member shapes of a dictionary of format 2 or 3. They wait for the maintainer's word.
- **A count in a comment.** `src/ddd/gui/compare.py` speaks twice of the thirteen built-in comparison checks. There are twenty, and were before this work.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | ee2e8a6e | The tree of the last merge; its gate is in [the plan before this one](2026-12-25-spec-review-fixes.md): 15104 passed, 100 % |
| 1 | d2a85b30 | Done. The pairing, the variables that share no path and the change of form were three tasks in the first draft; they stand on one class and were built as one. 4232 passed in the twelve files that ask the comparison |
| 2 | e3ef88b1 | Done; 3374 passed in the four files that hold it |
| 3 | 7d31acf7 | Done; 4179 passed in the seven files that ask the comparison or print its checks |
| 4, the review | 4baa062f, 7bb1f78c | One independent reviewer over the branch at 0223292c. One finding of weight, that a component file passed against a project in which the same component does not link, answered by narrowing the rule of Task 3 (ruling 6). Five smaller points: sentences that were not quite so, and behaviours no test held |
| 4, the ablation | d1d642a8 | 84 mutations of the code this changes. The first run of them called every one dead and was wrong: three tests failed in its copies of the tree without any mutation. Run again over copies that pass, it found the order of two lists and a candidate without ids held by nothing; they have tests, and all 84 die in the comparison's own two files |
| 4, the second look | ecaf75c6, b5e3761b | The same reviewer over the answers: ready, no pair found that passes and does not link in 40,000, four sentences that could be read two ways, and a time bound too tight for a slow runner |
| 4, the instruments | b5e3761b | 35,628 generated pairs held to a second reading of 4.1: no difference. 64,999 tiny pairs by the storage a compiler gives them: no wrong pass. 5,359 deliveries built with gcc, the readers against the old headers and the storage of the new one, linked and run: every reader of the 2,291 that pass is served, where the tree of the last merge lets 62 of 1,680 pass that are not. 36,000 comparisons by the preprocessor alone: every build that loses a definition is named by an error, which the tree the reviewer was given fails. 24,000 entries compare in under a second, no slower than before |
| 4, the gate | b5e3761b | 15221 passed, coverage 100 % of lines and of branches; ruff, its format check, mypy and the `dummy` build of the documentation without a warning. Only this record changed after it |
