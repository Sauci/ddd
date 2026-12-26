# One Enum, One List of Enumerators

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** where a project relaxes `enum-conflict` and two declarations state one enum with different enumerators, every output of a run, and everything weighed against the enum, goes by one list, the one the types header declares.

**Architecture:** the analysis already keeps one copy of each enum, the first it meets, and writes it as the dictionary's `enums`, which the types header is made from. The objects and the members keep the copy their own declaration states, and the A2L, the derived limits and the comparison read it there. The kept copy is put in its place where an object or a member is resolved, so whatever reads the dictionary reads one list, and no output is told of the rule.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pydantic 2, pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages.

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 3.4 and 4 (`enum-conflict`, `init-invalid`, `limits-out-of-range`, `init-outside-limits`, `enum-duplicate-value`), 5.2 and 5.3.

## What this answers

The second fix of the review of the code against the specification, made on 2026-12-25. The maintainer asked for it on the same day, once [#111](https://github.com/Sauci/ddd/pull/111) was merged, with its one decision: the specification takes the order the tool goes by.

`Pump` says that `M_ON` of `Mode_e` is 2, `Panel` that it is 1, `Pump` is included first, and the project builds with `-W enum-conflict=ignore`.

| | Today | Asked |
| --- | --- | --- |
| 1 | The header says `M_ON = 2` and the A2L's one table of `Mode_e` says 1: the table is made from the object whose name sorts first | the table says 2 |
| 2 | Which copy is the first: 4 says the first declaration in load order, the tool takes a declared type's before any component's, whatever the includes say | 3.4 and 4 say what the tool does |
| 3 | A copy that differs from the first is held to the datatype and to nothing else: a value past a C `int` and two enumerators of one value pass | each such copy answers for its values |

Reproducing the first row showed the same cause in four more places. They are part of it: with the table alone put right, the A2L would contradict itself.

| | Today |
| --- | --- |
| 4 | The limits nobody states are the span of the object's own copy: `Panel`'s object is offered 0 to 1, and `M_ON` is 2 |
| 5 | The dictionary's object states one list and its `enums` another |
| 6 | Two deliveries that differ in the order of their includes alone: the header's `M_ON` goes from 2 to 1 under every reader, and `ddd compare` says that the one can replace the other |
| 7 | `Pump`'s `M_ON` is 300, in a `uint16`, and `Panel`'s object is a `uint8`: the header hands `Panel` a constant its variable cannot hold, and nothing says so |

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/one-enum-one-table`, cut from `origin/master` at `36bebc3f`. The main checkout and the other worktrees are not touched.
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A finding is asserted by its whole message**, and a test of a verdict by the exit code and the verdict line.
- **A project whose copies agree is told what it was told**, and its header and its A2L stay byte for byte what they were.
- **No finding has the check and the words of another's at a place a note of the other leads to:** `ddd.file_plans` tells an editor's mirror of a finding by that shape.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Code <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

Projects a user is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **The enum stated by a scalar type and by a component**, the component included first (Task 1). The type's list is the one carried.
2. **Copies that agree in their values and differ in their texts** (Task 1). An object states the best documented one, as the header does, and nothing is reported.
3. **A bitfield narrower than the first list needs** (Task 2). The field is what is weighed, not the datatype it sits in.
4. **One value wrong in both lists** (Task 2). It is one finding, about the list written there.
5. **A baseline archived by an earlier version** (Task 1). It holds each object's own list beside the header's, and is read by the header's; the changelog says what a comparison against it can still show.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/analysis.py` | which list an enum is carried with, and what is weighed against it | 1 to 3 |
| `tests/test_analysis.py`, `tests/test_structures.py` | the dictionary and the findings | 1 to 3 |
| `tests/test_a2l.py`, `tests/test_compare.py` | the table and the limits beside the header; two orders of the includes | 1 |
| `tests/test_file_plans.py` | what a removal moves, now that a copy that differs is weighed | 3 |
| `SPEC.md`, `docs/`, `CHANGELOG.md` | what a user reads, with the task that changes it | 1 to 3 |

## Interfaces Between Tasks

```python
# ddd.analysis, Task 1
class _Analysis:
    def _carrying[Stated: (DataObject, Member, ScalarType)](self, stated: Stated) -> Stated
        # `stated` as every output describes it: under an enum, with the enum's one list

# Task 2
class _EnumRegistry:
    def first(self, conversion: Conversion) -> tuple[EnumConversion, Location] | None
        # the list the enum `conversion` names is carried with and where it is stated, or None
        # where `conversion` states that list itself, or is no enum
```

---

### Task 1: Every output carries one list

- [ ] **Step 1: The failing tests.** The A2L of the project above says 2 in its table and `0 2` as the limits of both objects. The dictionary's `objects` and `leaves` state the entry of `enums`, for a plain object, one under a scalar type, a member and a member under a scalar type, a text included. The limits nobody states follow it, stated ones stay. The two orders of the includes: `changed-interface`, and "cannot replace".
- [ ] **Step 2: `_Analysis._carrying`**, asked in `_build_variable` and `_meaning_of`.
- [ ] **Step 3: The words**: 3.4, 4 and 5.3 of the specification, the pages on the A2L, the conversions, the checks and the dictionary, the changelog.
- [ ] **Step 4: Commit.**

### Task 2: What an object asks of its enum is asked of that list

- [ ] **Step 1: The failing tests.** At a copy that differs, the first list's enumerators that its storage cannot hold: `init-invalid` in words of its own, with a note at the first list. Stated limits: `limits-out-of-range` against the first list's span, with that note. An initial value: `init-outside-limits` against the same span, its note at the first list.
- [ ] **Step 2: The three checks** ask `_EnumRegistry.first`.
- [ ] **Step 3: The words, and commit.**

### Task 3: A copy that differs answers for its own values

- [ ] **Step 1: The failing tests.** A value past a C `int`, and two enumerators of one value, in a copy that differs from the first; a copy that agrees with the first is not told again.
- [ ] **Step 2: `_register_enum`** weighs the values of a copy it finds in conflict.
- [ ] **Step 3: The words, and commit.**

### Task 4: Verification

- [ ] **Step 1: The gate**, whole, in the background, then ruff, the format, mypy and the documentation build.
- [ ] **Step 2: Each new branch ablated** in a scratch worktree, `__pycache__` cleared: a test dies, and the unmutated copy passes.
- [ ] **Step 3: The review's own instruments** over the finished code: its cases, the outputs of one run held to each other with every check relaxed, and its oracle of section 4 with the new sentences taught to it.
- [ ] **Step 4: One independent reviewer** over the whole branch, given the specification and not this plan's conclusions.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **The list is put right where an object is resolved**, not where the A2L is written. The other way, the A2L reading `enums` for its table, leaves the limits, the dictionary's objects and the comparison on the object's own copy (rows 4 to 6). Cost: the dictionary of a project whose copies differ in their texts alone states the best documented texts at each object, where it stated the declaration's own.
2. **What is weighed against an enum's enumerators is weighed against that list whether or not `enum-conflict` is relaxed.** A rule that turned on a severity would say of one project two things. Cost: a project whose copies disagree, which is an error, can be told a consequence beside it: an initial value outside the first list's span, or a value of that list its storage cannot hold.
3. **A copy that differs from the first is told of its own faults each time it is stated**, as `enum-conflict` is, and one that agrees with the first is not told again. Cost: fifty components with one wrong copy are told of it fifty times, where each has to be corrected.
4. **A dictionary of an earlier version is read by its `enums`**, which is what its types header declared in every release. Compared by what stands at the object, a value the header changed passes unsaid where the object's declaration had stated the new one all along. Cost: the A2L of such a delivery had its table from the object written first, a third list at times, which the dictionary does not record. A table that changes with the upgrade is said in the changelog, and by no comparison.

## Left open

- **`name-collision` says "both become the same c identifier"** also of an enumerator that only a copy has which is not the first, and which no header declares. The words are older than this plan. Such a name is still worth a finding, since the project may keep that copy; what it says is for the review of the documentation.
- **An archive of an earlier version keeps the limits it recorded.** Where nobody states limits, those of an object whose copy was not the first are the span of its own list, which is what that delivery's A2L offered, so a comparison reports them once as changed: a warning at most, which stops a `--strict` run until the baseline is dumped again.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 36bebc3f | The merge of [the plan before this one](2026-12-25-compare-pairs-variables.md), whose gate is in it: 15221 passed, 100 % |
| 1 | 8c78b400 | Done. Six of its nine tests failed for want of the one list, and the three that say which copy is the first passed before the change, which leaves the order as it was |
| 2 | 290dce2f | Done. Seventeen of its eighteen tests failed first; the other holds a copy that agrees to being told of the list beside it |
| 3 | 64a569f2 | Done. A test of the editor's removals held that nobody checks a second copy, and now holds the opposite: the removal is refused for the finding a reader already has |
| 4, what an older dictionary holds | 938d4733 | The schema described an object's enumerators as its declaration's own, and 4.1 did not say that a dictionary of format 10 or older holds them so. Both do. The rule it gave them, to compare such an object by its own list, was wrong: see the review |
| 4, the ablation | 4b736f6a | 24 mutations. The first run found five that no test died of: a copy that agrees in all but its texts, an enumerator told of by its value alone, either end of a storage, and a type a member names keeping its own copy. Each has a test, and one sentence of the specification was looser than the code. The one mutation left alive is the same program |
| 4, the instruments | 53f7ad32 | 15,600 random projects whose enums are stated several times over, held to the sentences of the specification written a second time: no difference, where master shows the old behaviour in half of them. 8,186 whose copies agree: every message and every file is master's, but for an enumerator's description at an object of the dictionary. 4,200 pairs whose old side the real 0.11.0 generated and dumped, judged by the text of both headers: every change told, no other, and no unchanged project refused without `--strict`. One project through each of the seven releases: `enums` is what the header declares in all of them |
| 4, the review | cee254ed, 9d56bdb0, 53f7ad32 | One independent reviewer over the whole branch. Its first finding was the worst of this plan: an archive of 0.11.0 was compared by the object's own list, so a changed `M_ON` passed as "can replace". The comparison reads `enums` now. The second: two findings were untrue in the file of the first list, where an editor repeats them, and name their object now. Three pages said that the producer's declaration is all that is generated |
| 4, the second look | 72e6c9e2, 1044c2ce | The same reviewer, over the answers. No fault in the code, and five sentences that were not exact: the changelog said that an unchanged delivery is not refused, which `--strict` does over limits; nothing said that the A2L's table can change with the upgrade; an enum could be missing from `enums` up to 0.8.0, where a test said it could not; and two about which copy is the first |
| 4, the gate | 1044c2ce | 15258 passed, 100 %. 36 mutations by then, the same one alive; those of the reading of an archive ran again once its test had changed. ruff, the format, mypy and the documentation build clean. Python 3.12: the ten files that ask an enum, a comparison or the documents, 6,349 passed; the 8 that fail there need `git`, which its image lacks |
