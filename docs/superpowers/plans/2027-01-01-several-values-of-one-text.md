# Each Value That a Plugin Reads in One Text Is Told

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** where a model reads one value of the file as several, a text `"PZ99"` as the port `Z` and the bit `99`, each of them that is refused is told, in the same run.

**Architecture:** DDD gathers what pydantic refused by the place of the file, and says one sentence of each place, since a value that may be of several types is refused by each of them. What a model makes of a text has places of its own, which the file does not have: they all came to the text, and were taken for the types of one value. The steps beneath the value of the file are kept now, each marked as `_Made`, while the errors are gathered, and are left out of the place that is told.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pydantic 2, pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages. No schema and no file of the page of `ddd gui` changes.

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 3 and 3.11. It stays as it is.

## What this answers

| In the file | `ddd check` before | `ddd check` after |
| --- | --- | --- |
| `"pin": "PZ99"`, which a plugin reads as a port and a bit | `pin: Input should be 'A' or 'B' (got: "Z")` | the same, and `pin: Input should be less than or equal to 15 (got: 99)` |
| `"pin": "PA"`, which has no bit | `pin: Field required` | `pin: the key "bit": Field required` |
| `"enumerators": {"1st": "x"}`, one of DDD's own | the name `1st` | the name, and that `"x"` is no whole number |
| `"extensions": {"My-Plugin": 1}`, another | the name `My-Plugin` | the name, and that `1` is no object |

Release 0.11.0 told both of the first, at `pin.port` and `pin.bit`, which the file does not have. The entry of the changelog that moved them to the `pin` is of the coming release, so no release has hidden the second. The last two were told so in 0.11.0 as well, and were left open by [the plan on keys named like a kind](2026-12-31-keys-named-like-a-kind.md).

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/second-mistake-of-one-text`, cut from `465b3025`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **What is told of an object written out stays**, word for word. Nothing that was told is lost.

## Tasks

- [x] **The tests**, in `tests/test_models.py` for what a plugin's model may be, and in `tests/test_loading.py` for DDD's own two cases.
- [x] **`src/ddd/models/refusals.py`**: `_Made`, and the steps that `place` ends on with it; `_meaningful`, where another type refused the text whole; `_told`, which names a value that is lacking; `_AT_A_KEY`, the refusals whose last step is a key whatever it looks like.
- [x] **`src/ddd/models/kinds.py`**: an element of an array is read by its own type, and a step that the schema does not tell from a key is a type where it looks like one. Else each type that refuses a value would be told by itself, now that the steps are kept.
- [x] **The changelog and the page on plugins**, held to what a run prints by `tests/test_documentation.py`.
- [x] **The comparisons** of the progress log, one independent reviewer, and the gate.

## Rulings taken

1. **Each finding is at the text**, and does not say which of the values it is about. The sentence has the value, and that tells it in most cases. To put the name of the key before every sentence would change the words for DDD's own formats, where the key is the plugin's affair here. Cost: of `"9-9"`, read as two numbers with different bounds, two sentences are told that differ in the bound alone.
2. **A value that the text lacks is named**, `the key "bit": Field required`, in the words that DDD has for a key no pointer can spell. Nothing else says what is missing: `pin: Field required` was told of a `pin` that is there. Cost: a script that matches that sentence whole.
3. **A type that takes no text adds nothing** where another type has read the text. Of a pin that is a number or a text, `"PZ99"` is told for its port and its bit, and not for being no number. A type that takes another text, a name by a pattern or a date, says so beside them, since the author may have meant that, and so does a rule over what a type has made. Cost: three findings of one text there.
4. **The name of an enumerator or of an `extensions` block, and what it holds, are two findings** at one key. Cost: a script that counts findings.

## Left open

- **An element that an array lacks is not named.** Of `"1"`, read as two numbers, `pin: Field required` is told as before. Nor is a part that a named tuple lacks, by releases of pydantic before 2.14: `pin: Missing required argument`, as before.
- **What the schema of the plugin's model does not tell.** So it is where a validator of the plugin's own asks another model, and where a value may also be an object with keys of any name. A step is taken for a type there by its looks:
  - a type that looks like a key, a `date` or a class, is told beside the others that refuse the same text, or in their place, where one sentence was told. Of 348,170 random blocks made for it, 914 were told so. The plain case is a setting or settings by name, `Setting | dict[str, Setting]`, where `type Setting = Level | Ramp` and `Ramp` is a class: of the text `"big"`, `Input should be 'off' or 'on'` is told, and beside it `Input should be an object`. Both are true of it, and the second is one too many;
  - of two mistakes, one of them at a key that looks like a type, `int` or `sample-time`, one is told, as before, though it may be the other one.
- **A number, or numbers by name**, `Number | dict[str, Number]`: a text is told `Input should be an object`, as before, with no word of the number that would do.
- **An array whose elements are of one type in the middle and of their own at the ends**, which a plugin can have only by a core schema of pydantic's that it writes by hand: each element is read by its position, and the name of a kind stays in the place of one after the middle, `pin.2.adc.size`.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 465b3025 | the merge of [the plan before this one](2026-12-31-a-plugins-own-kinds.md), whose gate is in it: 17707 passed, 100 % |
| the change | the first commit | 52 cases more: 43 fail on the code before, each for its own reason, and 9 are controls, of what was told rightly before. 4 older ones hold what is told now beside what they held. Of 67 faults let into the change one at a time, each is noticed: 56 by rule, a condition forced true, forced false or dropped, and 11 by hand, the words of its two lists among them |
| comparisons | in the plan's commit | 1,194,258 damaged descriptions of DDD's own formats: nothing that was told is lost, and what is told besides is the value of an enumerator and the block of a plugin whose names are wrong. 894,165 edits of a definition or a type that are refused: the same answers. 291,828 random blocks of plugins written out: as before, but for a wrong name and what it names, 16,128. 169,680 written short, with texts for objects and arrays: each is told what the same block written out is told, and on the code before 166,374 of 355,498 were not. The 24,000 mistakes of one component are told in 0.2 s here, where 16,000 of them were told in 0.1 s |
| review | in both | One independent reviewer, who looked twice, with models and descriptions of their own. One thing held the change up: a rule over what one type had made was dropped where another type lacked something. A date was silenced as a number is, and a union that a validator asks was told once for each type. The mend of that last one lost a key that is one too many where it looks like a type, `pull-up`, which the second look found. All are mended, and so is the name of a key that is there, told as lacking. Conditions that no test held have one now |
| gate | each commit | 17759 passed, 100 % of 22131 statements and 6678 branches, ruff, mypy and Sphinx clean. The tests of the models, the loader and the plugins, 2460, pass in Python 3.12.16 with pydantic 2.14.4 as well |
