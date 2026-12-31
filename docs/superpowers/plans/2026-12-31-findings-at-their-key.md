# What a Rule Refuses Is Told at the Key It Is About

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a finding of a rule that DDD's models hold beside the types of their keys, such as a `factor` of zero or a `unit` on a string, points at the key that is wrong and shows what that key holds.

**Architecture:** pydantic says where it refuses something, and for a rule over a whole object that is the object. A rule that reads one key becomes a validator of that key, and pydantic places it there by itself. A rule across several keys raises `RefusedAtError`, a `ValueError` that carries the way from the object down to the key, and `place` and `_said_one` in `refusals.py` go that way: to say where the finding is, and what it quotes.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pydantic 2, pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages. No schema and no file of the page of `ddd gui` changes.

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 3, 3.4 and 4.

## What this answers

The review of the code against the specification, made on 2026-12-25. The specification says it in three places. Section 3: a finding of the contract points at the key it is about, a missing one included. Section 3.4: a `unit`, `limits` or `a2l.format` beside a string is `schema`, where it is written. Section 4: a zero `factor`, an enum conversion on a non-integer datatype or a key restated beside a `typename` is located where it is written. DDD pointed at the object around the key:

| In the file | `ddd check` before | `ddd check` after |
| --- | --- | --- |
| `"conversion": {"factor": 0}` | `definition.conversion: factor must not be zero (got: {"factor": 0, "kind": "linear"})` | `definition.conversion.factor: factor must not be zero (got: 0)` |
| `"unit": "rpm"` on a string | `definition: a string has no unit, got 'rpm' (got: {"name": "V", "kind": …)` | `definition.unit: a string has no unit, got 'rpm' (got: "rpm")` |
| a `datatype` with no `conversion` | `definition: a 'datatype' comes with a 'conversion': …` | `definition.conversion: a 'datatype' comes with a 'conversion': …` |
| a member of 9 `bits` in a `uint8` | `types[0].members[0]: a bitfield of 9 bits does not fit in 'uint8', which holds 8 (got: {"name": "m", …)` | `types[0].members[0].bits: a bitfield of 9 bits does not fit in 'uint8', which holds 8 (got: 9)` |
| two types named `T_t` in one component | `component: type 'T_t' is already declared in this file (got: {"name": "A", …)` | `component.types[1].name: type 'T_t' is already declared in this file (got: "T_t")` |
| `"conversion": {"factor": 0, "offset": "x"}` | the `offset` alone | the `factor` and the `offset` |
| `"limits": {"min": 1, "max": 0}` | `definition.limits: min (1) is greater than max (0) (got: {"min": 1, "max": 0})` | the same |

An editor underlined the whole declaration, and what was quoted was the beginning of it, cut at sixty characters, which seldom held the key.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/findings-at-their-key`, cut from `c6a285b5`, the head of [#124](https://github.com/Sauci/ddd/pull/124), since both change `refusals.py`.
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **What is refused stays refused, and what is accepted stays accepted.** The sentences stay as they are, but for the one case of ruling 8. Only the place of a finding moves, with the value it quotes, and always to a place under the one it had.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, through `git commit -F`.

## Review Focus

What a user is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **A key the object lacks** (Task 1): the `conversion` a `datatype` comes with, or the `bits` of a `bits` member. The finding points at the key all the same, and quotes nothing.
2. **The key written `null`** (Task 1): it is there, and the finding quotes `null`.
3. **Two mistakes in one object** (Task 1): a `factor` of zero beside an `offset` that is no number. Both are told now, as they are of two different keys.
4. **A rule of a plugin's own model** (Task 1): it stays at the block, and an error of the plugin's that happens to have an `at` is not read for a key.
5. **An archived dictionary** (Task 1): `ddd compare` reads one with rules of its own, on the shapes and on what a member holds.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/models/refusals.py` | `RefusedAtError`; where a refusal is and what it quotes, down to the key a rule names | 1 |
| `src/ddd/models/conversion.py`, `objects.py`, `types.py`, `component.py`, `rasters.py`, `sections.py`, `src/ddd/ir.py` | the rules, each with its key | 1 |
| `src/ddd/project_shared.py` | three docstrings that said how two of the rules are held | 1 |
| `tests/test_loading.py`, `tests/test_lsp.py` | every rule at every place that has it, and what the editor underlines | 1 |
| `tests/test_external.py`, `tests/test_models.py`, `tests/test_structures.py`, `tests/test_shared_plans.py` | older tests that held an old place, or said how a rule is held | 1 |
| `SPEC.md` | the one sentence that placed a type declared twice at its file (ruling 9) | 2 |
| `docs/faq.rst`, `docs/file_formats/conversions.rst`, `docs/file_formats/types.rst`, `docs/consistency_checks.rst`, `docs/plugins.rst`, `CHANGELOG.md`, `tests/test_documentation.py` | what a user reads, held to what a run prints | 2 |

## Interfaces Between Tasks

```python
# ddd.models.refusals: `at` is the way from the value a rule was handed down to the key it refuses
class RefusedAtError(ValueError):
    def __init__(self, message: str, *at: int | str) -> None
```

---

### Task 1: The key of each rule

- [ ] **Step 1: The failing tests.** In `tests/test_loading.py`, each rule by a run over a file that breaks it, at every place that has the rule: a definition, a member and a scalar type for what a value means, a definition and a member for what a `typename` fixes, and the entries of an archived dictionary. Each asks for the place, the sentence and the value quoted. In `tests/test_lsp.py`, what the editor underlines.
- [ ] **Step 2: The controls**, which pass before and after: a `min` above its `max`, which stays at the `limits`; a plugin's own rule; and the editor for a key that is missing, where it underlines the object.
- [ ] **Step 3: Run them.** All but the controls fail, each at the place it had.
- [ ] **Step 4: The rules of one key** become validators of that key: `factor`, `enumerators`, `alignment`, `cycle`, and the `types` of a file and of a component.
- [ ] **Step 5: `RefusedAtError`** and the two functions of `refusals.py` that go its way, then the key of each rule across keys, as ruling 1 has them.
- [ ] **Step 6: The order of two rules**, as ruling 8 has it.
- [ ] **Step 7: The guard.** Every rule given to a model as a whole raises `RefusedAtError`, but for the one on `limits`: a test reads the sources for it, so that a rule written later names its key too. Commit, with Task 2.

### Task 2: What a user reads

- [ ] **Step 1: The pins.** Each run shown on a page, made again and held to what the page prints, and one run over every example that the changelog's entry gives of these rules.
- [ ] **Step 2: The pages, the sentence of the specification and the changelog**, the latter in the entry on the place of a model's refusals, which no release has had yet.

### Task 3: Verification

- [ ] **Step 1: Every combination of valid values** of the keys of a definition, a member, a scalar type and the entries of an archive, before and after: the same sentences, each at the place it had or at a key under it, and each finding goes away when that key alone is changed.
- [ ] **Step 2: Whole descriptions of every format, damaged once and twice**, before and after.
- [ ] **Step 3: Faults put into the new code**, one at a time: each is noticed.
- [ ] **Step 4: One independent reviewer** over the branch, then the gate, whole.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one. That DDD changes, and not the specification, is the maintainer's choice.

1. **Which key a rule across keys is about.** It is the one that has no business there, or that is missing: the `unit`, the `limits` or the `a2l.format` of a string, the `conversion` that a `datatype` comes with, the `bits` of a member that is no bitfield. Where two keys do not go together and either could be the wrong one, it is the one that the sentence complains of: the `datatype` under an enum, a string or a table that does not interpolate, and that of a bitfield; the `bits` a `datatype` does not hold; the `points` of a table that interpolates; the `kind` of a variable, or the `member` of a member, that holds no string; and in an archive the `dimensions` that do not spell the `shape`. A name given twice is told where it is given the second time. `limits` whose `min` is above their `max` stay at the `limits`, since neither of the two is the wrong one. Cost: a user whose `datatype` was right and whose `conversion` was not is sent to the `datatype`, and the sentence names both.
2. **`datatype` and `typename` stated together, or neither, are told at the `datatype`.** Beside a `typename`, the `datatype` restates what the type fixes, as a `unit` there does, and where neither is stated it is the one that most definitions need. Cost: an author who meant to name a type reads of a `datatype`, in a sentence that names both.
3. **Keys restated beside a `typename` are one finding**, as before, at the first of them that the sentence names. Cost: two keys to remove, one of them pointed at. The sentence lists both.
4. **A rule of one key is a validator of that key.** pydantic runs it beside the checks of the other keys, so what it refuses is told in the same run as they are. Cost: a file may have a finding more than before, 270 in 170,962 damaged files.
5. **`RefusedAtError` is DDD's own**, and the pages do not offer it to a plugin. Cost: a plugin's rule across keys is told at the block, as before, though section 3.11 wants the failing key. And a plugin whose rule calls one of DDD's, which no page offers it either, is told at the key that DDD's rule names, which its block may not have.
6. **The sentences stay**, although many of them name the value that is now quoted after them: `a string has no unit, got 'rpm' (got: "rpm")`. The editor's and `ddd gui`'s refusals of an edit use the same sentences and quote nothing. Cost: the value is read twice.
7. **A declaration or member that names a string type keeps its place**, the declaration or the member, with the note at the type. Section 3.4 says so. The rule is the same function, and the analysis that asks it there files the sentence itself.
8. **A string stated beside a `typename` is refused as a key restated**, at the `conversion`. The rule on strings was asked first, and where there was no `dimensions` it told of the one that a string needs. At the `definition` that was only odd; at `definition.dimensions` it would have sent the reader to a key that has nothing to do with the mistake. It is asked after the rule on restated keys now, in a definition and in a member. Cost: a definition that breaks a rule on strings and names no storage either is told of the storage first, and of the string on the next run.
9. **The specification says of a type declared twice in one file that it is `schema` at the second `name`**, where it said "at that file". The page on the checks said the same, and is corrected as well. The maintainer chose that DDD changes and not the specification, but this sentence was not among those the choice was about, and it contradicts section 3 otherwise. Cost: one sentence of the specification to be read by the maintainer.

## Left open

- **An object with two mistakes across its keys is told one a run**, as before: pydantic stops at the first rule over the whole object that refuses it. A string with a `unit` and `limits` takes two runs.
- **A name given three times is told once**, at the second.
- **The points of a table that do not rise** are told at the `points`, and the sentence has the two that fall.
- **A plugin's plain union of DDD's conversions has the name of a class in the place.** `LinearConversion | EnumConversion` in a plugin's block is told `…what.LinearConversion.factor: factor must not be zero`, though the file has no `LinearConversion`. The code before said `…what.factor: Extra inputs are not permitted`, which is not the mistake. pydantic names the branch of such a union by its class where the class has no rule over the whole of it, and so it did of a plugin's own classes before. `Conversion`, which is told apart by its `kind`, has no such step, and its `factor` is at `…what.factor`. To leave out every step that the file does not have was tried. It mends the place, but where one class of a union refuses a value and another does not know the key, the less useful sentence of the two is told. It belongs to the work on a plugin's own kinds, which [the plan before this one](2026-12-31-keys-named-like-a-kind.md) leaves open.
- **The editor does not name a missing key.** It underlines the object that lacks it, where `ddd check` has the key in the place.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | c6a285b5 | the head of [the plan before this one](2026-12-31-keys-named-like-a-kind.md), whose gate is in it: 16956 passed, 100 % |
| 1, 2 | the first commit | the rules, the pages and the changelog. 105 cases more: 97 fail on the code before, each at the place it had, and 8 are controls. 8 older ones held an old place |
| 3 | in the plan's commit | 395,064 objects, each a combination of valid values: 376,769 are refused, before and now, with 413,690 findings, before and now. 294,750 of them moved to a key under the place they had, 34,016 of these to one that is missing, and 114,018 stayed where they were, all in the same words. In the other 4,922, each a string beside a `typename` or without any storage, another rule is asked first (ruling 8). Of 2,704 taken from every rule at every place, each goes away when that key alone is changed. In 170,962 descriptions damaged once or twice, none is lost, 1,984 moved, 20 are told by the other rule, and 270 more are told, all by rules of one key. Of 63 faults put into the code, a test notices each. The published schemas are the same bytes. Under Python 3.12, with pydantic 2.13 and with 2.14, the tests of the loader, of the models and of the plugins pass |
| review | in both | One independent reviewer, who compared 125,000 descriptions and 4,000 archived dictionaries of their own, before and now, and found nothing that holds the change up. Seven small points: the order of the two rules (ruling 8) and the sentence of the specification (ruling 9), both mended; a guard that saw one way of writing a rule and sees five now; two behaviours that no test held; a few sentences that were not quite so; and the name of a class in a plugin's place, which is left open |
| gate | in both | On each of the two commits: 17061 passed, 100 % of 21662 statements and 6506 branches, ruff, mypy and Sphinx clean |
