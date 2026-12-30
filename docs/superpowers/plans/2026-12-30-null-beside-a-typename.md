# A Key Written `null` Is a Key Left Out

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a key that may be `null` and is written so counts as left out in the two places where it did not: a `conversion` or `limits` beside a `typename`, which was refused, and the fixes of a `definition-mismatch`, which took a `null` for a stated value.

**Architecture:** a variable or a structure member that names a type may not state what the type fixes. That rule was handed the set of keys that the file writes, in which a key written `null` is like any other. It is handed the keys that hold a value now, by one function that both models call. The fixes read a declaration by its json text, in which `null` is a text like any other. They ask the document what a key states now, by one method that the page's variable panel uses too, and only the edit that writes a key still asks for the text, since it has a `null` to replace.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pydantic, pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages. No schema and no file of the page of `ddd gui` changes.

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 3, 3.3.2 and 7.2.

## What this answers

The review of the code against the specification, made on 2026-12-25. Section 3 says that a key the contract lets carry `null` and that is written `null` counts as not written, whichever key it is. With `Speed_t` a declared scalar type:

| In the file | `ddd check` before | `ddd check` after |
| --- | --- | --- |
| a variable with `"typename": "Speed_t", "conversion": null` | `'Speed_t' is a declared type and already fixes what this value means, so 'conversion' may not be stated here as well` | ok |
| a variable with `"typename": "Speed_t", "limits": null` | the same of `'limits'` | ok |
| a member of a structure with either | the same | ok |
| a variable with `"typename": "Speed_t", "datatype": null` | ok | ok |
| a variable with a `datatype`, a `conversion` and `"limits": null` | ok | ok |
| a variable with `"typename": "Speed_t", "unit": ""` | the same of `'unit'` | the same of `'unit'` |

The refusal is a `schema` error, which no severity relaxes, and nothing is generated.

The fixes had the same fault, and there it did harm. With a writer that has `"limits": null` and a reader that has limits of 0 to 50, both `uint16`:

| What | Before | After |
| --- | --- | --- |
| `ddd check` | ok, the limits are 0 to 50 | the same |
| offered at the writer, by the editor | "Apply this limits to 1 other declaration of 'V'" | nothing |
| the project once it is taken | ok, the limits are those of the datatype, 0 to 65535 | |
| offered first at the writer where the reader states a unit besides, and the writer none | the same, by the editor, as the preferred fix, and in the Findings tab; the unit differs as before once it is taken | "Remove the unit from 1 other declaration of 'V'" |

A type did the same: where the writer names one with `"limits": null`, that `null` was offered to the reader. A `"typename": null` and an `"input": null` were offered for removal, as keys that the other declaration does not have. In the variable's panel, limits picked where no declaration states any went to a reader that writes `null`, and not to the writer, and were refused where the reader names a type with `"limits": null`, as though the type fixed them.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/null-beside-a-typename`, cut from `13ed1c3c`, the merge of [#122](https://github.com/Sauci/ddd/pull/122).
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A project with such a key says, makes and is offered what it is without the key**: the same findings, the same dictionary, the same files and the same fixes in the same order. The key itself shows in two places: in the piece of the file that a refusal quotes, `(got: …)`, and in the declaration that the page writes for a new reader, which copies the writer's as its author wrote it.
- **What was accepted stays accepted, and a key that holds a value beside a `typename` stays refused**, in the same words.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, through `git commit -F`.

## Review Focus

What a user is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **An empty `unit` beside a `typename`** (Task 1): it is a value, the one that says there is no unit, and is refused as before.
2. **A key written `null` beside one that holds a value** (Task 1): the message names the second alone, since removing the first would change nothing.
3. **A key that may be `null` in a model written later** (Task 1): the test that reads each such key as left out takes the keys from the published schemas, so that a new one is asked, or fails the test for want of a place to write it in.
4. **The writer with the key and the reader without it, or the other way round** (Tasks 1 and 2): the two agree, and no fix is offered.
5. **A fix that sets a key which the file holds as `null`** (Task 2): it replaces the `null`. A second key of that name would be a file that no longer loads.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/models/objects.py` | which keys a definition states, and the rule for a declaration | 1 |
| `src/ddd/models/types.py` | the rule for a structure member | 1 |
| `tests/test_models.py` | every key that may be `null`, in every model, read as left out | 1 |
| `tests/test_structures.py` | a whole project with such keys, at the writer, at the reader and at both | 1 |
| `src/ddd/ranges.py` | what a key of a document states, beside the text it holds | 2 |
| `src/ddd/lsp/edits.py`, `src/ddd/variables.py` | the fixes of the editor and of the page, and the variable's panel, asking it | 2 |
| `tests/test_fix_matrix.py` | every pair of a set of declarations with such keys, offered what it is without them | 2 |
| `tests/test_lsp.py`, `tests/test_finding_fixes.py` | the harm, by name | 2 |
| `docs/file_formats/types.rst`, `CHANGELOG.md`, `tests/test_documentation.py` | what a user reads, and its pins | 3 |

## Interfaces Between Tasks

```python
# ddd.models.objects, Task 1: for DataObject and for ddd.models.types.Member
def stated_keys(definition: BaseModel) -> frozenset[str]

# ddd.ranges.Document, Task 2: for ddd.lsp.edits and ddd.variables
def stated_at(self, pointer: str) -> str | None
```

---

### Task 1: The keys a definition states

- [ ] **Step 1: The failing tests.** In `tests/test_models.py`, each key that the published schemas let carry `null`, of each model, once written `null` and once left out: read alike or refused alike, a definition and a member both with a `datatype` and with a `typename`. Each place it is written in loads as it stands, so that no two refusals are compared for a reason of their own. Beside a `typename`, a key that holds a value is the one named. In `tests/test_structures.py`, a project whose writer, reader, structured variable and member name types and have the keys, and the same with the keys at the writer alone and at the reader alone: the dictionary of the project without them. In `tests/test_fix_matrix.py`, one more variant for every pair.
- [ ] **Step 2: Run them.** Of the keys, only `conversion` and `limits` beside a `typename` fail.
- [ ] **Step 3: `stated_keys`**, and both models handing it to `refuse_restating`. Commit.

### Task 2: What a declaration states, to a fix

- [ ] **Step 1: The failing tests.** In `tests/test_lsp.py`, the range that a `null` was sent over, and two declarations that agree and are offered nothing, for `limits`, `typename` and `input`, with the `null` at either end. In `tests/test_fix_matrix.py`, eight declarations in every pair, some with `null` at each key the declarations of a variable agree on that may hold it, and a type with `"limits": null`: what is offered, in its order, what each file states once a fix is taken, and what each key picked in the panel changes are those of the pair without the keys. A file that a fix writes is read as the loader reads it, which refuses a key written twice.
- [ ] **Step 2: `Document.stated_at`**, and every question about what a key states asking it: six in `ddd.lsp.edits`, and the one in `ddd.variables` that had the rule already, spelled out. `interface_keys` leaves a key written `null` out. The edit that writes a key goes on asking for the text.
- [ ] **Step 3: The one test that expected the wrong offer**, of a `"typename": null` to be removed, expects the right one alone. Commit.

### Task 3: What a user reads

- [ ] **Step 1: The pins**: the sentence of section 3, which no test held, and one on the page of declared types.
- [ ] **Step 2: The page and the changelog**, with an entry for each task before. Commit.

### Task 4: Verification

- [ ] **Step 1: The two keys at every place that names a type**, alone and together, first and last, and `"datatype": null` with them: what `check`, `list`, `dump`, `generate all`, `sources` and `compare` print and write, held to the project without them.
- [ ] **Step 2: The same over every example, and over projects drawn at random**, sound and faulty.
- [ ] **Step 3: The language server and the api of `ddd gui`**, asked at every key and for every variable, type, unit and file, over every key that may be `null`.
- [ ] **Step 4: Faults put into the new code and into its tests**, one at a time: each is noticed, or shown to change nothing.
- [ ] **Step 5: One independent reviewer** over the branch, then the gate, whole.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **`null` alone counts as not written.** An empty `unit` beside a `typename` stays refused, although an empty unit is what a declaration without the key has: it says that there is no unit, and the type may state one. Cost: a script that writes `"unit": ""` for every variable leaves it out where it writes a `typename`.
2. **The contract is not widened.** `unit`, `description`, `dimensions`, `a2l` and `extensions` may not be `null`, and are refused as before when they are. Cost: a script that writes every key of a definition, `null` where it has nothing to say, is refused for these five, with or without a `typename`.
3. **The fixes are mended in the same work**, although the review had named the refusal alone. It is one rule, and there it did the harm: a range was lost without a word, in files that load already. A file that loads only now would have been offered its fixes in another order, at most. Cost: two changes to read in one pull request, each in a commit of its own.
4. **No fix takes a `null` out.** It says nothing, so there is nothing to settle, and a fix that sets the key replaces it. Cost: a file keeps a key that means nothing until somebody deletes it.
5. **The specification does not change.** Section 3 says the rule of every key. Cost: sections 3.3.2, on naming a type, and 7.2, on the fixes, do not repeat it.

## Left open

- **An empty `unit` and one that is left out mean the same** (section 3.3.1.1), and so do empty `dimensions` (section 3.3), but the fixes tell them apart, as before. Where one declaration writes `"unit": ""` and another has no `unit`, "Remove this unit, which W does not declare" is offered. No meaning changes when it is taken, but there was nothing to settle.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 13ed1c3c | `master` after [the plan before this one](2026-12-30-characters-in-conditions.md), whose gate is in it: 16733 passed, 100 % |
| 1 | 3c0e7047 | `stated_keys`, which a declaration and a member both hand to the rule. 132 cases ask each key that a published schema lets carry `null`, in each of the 21 models that have one. On `master` two of the keys fail, `conversion` and `limits` beside a `typename` |
| 2 | 35568115 | `Document.stated_at`, asked by the fixes in six places and by the variable's panel. This task came after the first look of the review. One older test had expected a `"typename": null` to be offered for removal |
| 3 | f6cf5454 | The page on declared types, two entries in the changelog, and a pin on the sentence of section 3 |
| review | in the three | An independent reviewer. The first look could not break the loader, and found two faults beside it. The fixes read a `null` as a value and could take away the only stated range. This work had seen that they differ and called it harmless, having judged a fix by the findings it leaves and not by the dictionary; mending it became Task 2. And three entries in the table of places were refused for themselves, so that their cases compared two refusals. Each entry has to load now, the keys are taken from the published schemas, and a `null` at one end alone is asked too |
| review | in the four | The second look could not break the fixes, with up to five declarations of a variable, two writers or none, several projects over one file and buffers that differ from the disk. It found five passages in the changelog, a commit message, the pull request and this plan that said more than is so, or less. None said, for one, that a type with `"limits": null` lost the range as well |
| 4 | in the plan's commit | The two keys in 253 placements and in 5,699 projects drawn at random, and every key that may be `null` in the nine examples: `check`, `list`, `dump` and `generate all` say and write what they do without them, where `master` refuses the two. With every key that may be `null` in random projects, 1.9 million answers of the page's api and 204,000 of the language server are those without the keys, their order and the preferred fix among them. Of 648 pairs of a writer and a reader, `master` answers 361 questions otherwise, and none is left. 3,538 fixes and plans were taken for real and left the same project, and 3,441 renames were made or refused alike. 430,000 answers on projects without a `null` are those of `master`. Of 34 faults put into the code, its tests and its texts, and 31 of the reviewer's, a test notices each but one, which is in both lists: `_remove_here` asking for the text changes nothing, since the question after it has the same answer |
| gate | on each commit | 16875 passed on the first, 16892 on the second and 16894 on the two after it, 100 % of 21,635 lines, three fewer on the first, and 6,498 branches; ruff, mypy and the Sphinx `dummy` builder clean. The tests of the loader and of the fixes pass under Python 3.12 as well, 2,472 of them |
