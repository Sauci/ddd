# A Leftover Key Named Like Its Object's Kind Hides Nothing

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** an object with a leftover key that is named like the object's own kind, such as an `axis` in an axis, is told everything that is wrong with it, each finding at the key it is about.

**Architecture:** pydantic says where it refuses something in the terms of the models, and that way has a step the file does not have: the kind of an object that is one of several. `place` takes such a step out, but it looked every step up in the file first, and so took the kind's name for the key of that name. It asks the refusals themselves now. DDD's models refuse every key they do not have, and pydantic hands back the value of each, which tells such a key from the kind in front of it. pydantic also names the type it tried, `init.bool`, where a value may be of several, and that name is told from a key by what is refused there and how: the whole value, for being no boolean.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pydantic 2, pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages. No schema and no file of the page of `ddd gui` changes.

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 3 and 3.11.

## What this answers

The review of the code against the specification, made on 2026-12-25. Section 3 says that a finding of the contract points at the key it is about, a missing one included. A curve names its `axis` and has no `size`, so a curve whose `kind` is changed to `axis` is left with the first and lacks the second:

| In the file | `ddd check` before | `ddd check` after |
| --- | --- | --- |
| an axis with `"axis": "Speed_x"` and no `size` | `definition.axis: Field required` | `definition.axis: Extra inputs are not permitted (got: "Speed_x")` and `definition.size: Field required` |
| the same with `"axis": {"size": 3}` | `definition.axis.size: Field required` | the same two, the first with `(got: {"size": 3})` |
| `"conversion": {"kind": "linear", "linear": 1, "offset": []}` | `conversion.linear: Extra inputs are not permitted (got: 1)` | that, and `conversion.offset: Input should be a valid number (got: [])` |
| a structure type with `"struct": true` and no `members` | `types[0].struct: Field required` | `types[0].struct: Extra inputs are not permitted (got: true)` and `types[0].members: Field required` |
| `"init": {"bool": 1}` | `definition.init.bool: Input should be a valid boolean (got: {"bool": 1})` | `definition.init: Input should be a number, a boolean, a string or an array (got: {"bool": 1})` |
| an axis with `"axes": "Speed_x"` and no `size` | `definition.axes: Extra inputs are not permitted (got: "Speed_x")` and `definition.size: Field required` | the same |

The first line said that the `axis` was missing, which was there, and nothing of the `size`, which was missing. One sentence is said of a place, however much is refused there. Where the leftover key held a single value, such as a name, everything refused of the object landed at that key and became one finding, the first, and the rest came on the next run. Where it held an object or an array, the rest was placed inside it and the leftover key was not told of. So it was for every kind of variable, type and conversion of a description, whether the conversion states its kind or leaves it out, for the conversions of an archived dictionary, and for the kinds a plugin's block may have. The editor underlined the leftover key with "Field required".

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/stray-key-hides-a-finding`, cut from `555c2b68`, the merge of [#123](https://github.com/Sauci/ddd/pull/123).
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A leftover key is told of as it would be under a name that nothing has**, and so is all else that is wrong with its object: the same findings, but for the name.
- **What is refused stays refused, and what is accepted stays accepted.** Only the place of a finding moves, and with it the findings that shared a place.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, through `git commit -F`.

## Review Focus

What a user is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **A leftover key that holds an object with the missing key in it** (Task 1): `"axis": {"size": 3}` in an axis. The `size` in there is not the axis's own.
2. **A conversion that leaves its kind out** (Task 1): the kind is the one that its other keys come to, and the file does not have it.
3. **A key of that name where there are no kinds** (Task 1): a `struct` in a structure's member, or in one of the `types` of an archived dictionary, which are all structures. It is a key and nothing else.
4. **A key holding an unknown key of its own name** (Task 1): `limits.limits`. Both steps are keys.
5. **A plugin's own kinds** (Task 1), which DDD knows no list of, and a key that a plugin refuses by itself. The plugin may hand back the whole block for it.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/models/refusals.py` | where in the file a refusal is: which step of its way names a kind or a branch, and which a key | 1 |
| `tests/test_loading.py` | every kind, at every place that holds one of several, beside a key named like it | 1 |
| `CHANGELOG.md`, `tests/test_documentation.py` | what a user reads, held to what a run prints | 2 |

## Interfaces Between Tasks

```python
# ddd.models.refusals: `leftover` holds the value of each key its own model does not have that is
# refused right after a step of its name, by the location of that step
def place(
    item: ErrorDetails,
    document: Any,
    tags: Collection[str],
    leftover: Mapping[tuple[int | str, ...], Any],
) -> Place
```

---

### Task 1: The kind, and the key of its name

- [ ] **Step 1: The failing tests.** In `tests/test_loading.py`, an axis with an `axis` holding each sort of value and no `size`: two findings. Every kind of variable, of type and of conversion, taken from the unions themselves, at every place of a description that holds one: what is said beside a key of its name is what is said beside a key of another name. The same of a conversion that leaves its kind out, of one in an axis that has such a key as well, of one of a kind nobody declares, of an archived dictionary, and of a plugin's kinds. An `init`, and an element of one, written as an object with a key named like a type.
- [ ] **Step 2: The controls**, which pass before and after: a key named like a kind where nothing is told apart by kind, in a member and in a dictionary's type, one that holds an unknown key of its own name, and the keys of a plugin's block that are named like a type or refused by the plugin itself.
- [ ] **Step 3: Run them.** All but the controls fail, each at the place of the leftover key.
- [ ] **Step 4: `place`** takes a step for the kind where the same name follows it as a key that its model does not have, with the value the object has at it, and for a type where what was refused is the object itself, for being none of that type. Commit, with Task 2.

### Task 2: What a user reads

- [ ] **Step 1: The pin**: a run over an axis with an `axis` and an `init` of each sort, and the sentences of the changelog that say where their findings are.
- [ ] **Step 2: The changelog**, in the entry on the place of a model's refusals, which no release has had yet.

### Task 3: Verification

- [ ] **Step 1: Every place against the schema.** Damage descriptions of each format, a dictionary and a plugin's block, and hold the place of every refusal to one read from pydantic's own schema of the models, which says of each step whether it names a kind, a branch or a key.
- [ ] **Step 2: Every finding through the loader**, before and after, and under the key's own name and a neutral one.
- [ ] **Step 3: Faults put into the new code**, one at a time: each is noticed.
- [ ] **Step 4: One independent reviewer** over the branch, then the gate, whole.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **The refusals tell the kind from the key, and not a list of the keys that hold one of several kinds.** The review had tried the list: after `definition`, `conversion` and `types`, a step is the kind. It is shorter, and wrong for an archived dictionary, whose `types` are of one kind: two unknown keys of a type, `struct` and `scalar`, are two findings there and would become one. Cost: the walk rests on a model refusing the keys it does not have, as each of DDD's own does. A plugin's need not.
2. **The kind that an object states is not asked.** A conversion may leave it out, and an object of a dictionary states one that no union of the dictionary is told apart by. Cost: none known.
3. **An `init` written as an object is mended in the same work**, although the review had named the kinds alone. It is one confusion, a name of pydantic's taken for a key, in one function. The name is held to the refusal that goes with it, `bool` to `bool_type`, and the object handed back does not settle it alone: a plugin that refuses the keys of its block by itself may hand back the block for each, and its findings would fall together there. Cost: a second sentence in the changelog, and two rare cases. A plugin's key that is named like a type, `str`, and that the plugin refuses by itself as pydantic refuses that type, `string_type`, handing back the whole object, is taken for the type. It is told of at the object, and two such keys as one finding, where `master` told both at their keys. Nothing in the refusal tells it from pydantic's own. And a key spelled `constrained-int`, pydantic's name for a whole number with bounds, is still the place of the finding in a number written as an object with one, such as an `init` or a limit. No file has such a key.
4. **The specification and the pages do not change.** Section 3 has the rule, and the page on the file formats says that both halves of such a mistake are reported. Cost: neither shows a leftover key that is named like a kind.
5. **A value is known by being the very object that was refused, and not by being equal to it.** The loader hands over the data that it had checked, no copy. Equality reads an object key by key: with 20,000 unknown keys beside a leftover key that holds as many, the findings took 4.4 seconds instead of 0.08. Cost: where a plugin hands on copies of the values of its block, a leftover key that is named like one of its kinds and holds an object or an array is told as on `master`.

## Left open

- **Two mistakes at one key are one finding**, as before. `"enumerators": {"1bad": "x"}` is told of the name alone and `"extensions": {"Bad": 1}` of the key alone, and what each holds comes on the next run. In the list form of `enumerators` the two are two keys, and both are told.
- **A plugin's own kinds stay in the place of a finding.** Where the model of a plugin's block is told apart by a key, a missing `size` of its kind `first` is reported at `…extensions.pl.picked.first.size`, though the file has no `first`, and section 3.11 wants the failing key. DDD is handed the names of its own kinds alone.
- **A key named like a plugin's kind can still hide a finding where the kind is not built as DDD's are.** What is refused of the object is at that key then, where it holds a single value, and one sentence is said there, as on `master`: `{"map": "first", "first": 1}` with no `size` is told only `…picked.first: Field required`. It is so where the kind is a dataclass of pydantic's, where it is one of several kinds again, where it lets unknown keys pass, which the page on plugins advises against, and where it has a field of its own name, as a kind `adc` with an `adc` and a `size` does: `{"type": "adc", "adc": 3, "size": "big", "odd": 1}` is told of the `odd` alone, at the `adc`. Release 0.11.0 told each finding, at `…picked.first.size` and the like. Which step of a location names a kind can be read from pydantic's own schema of the model, as the check of this work does (Task 3). That would settle these and the point above, and rest on pydantic's inner workings.
- **The editor does not name a missing key.** It underlines the object that lacks it and says "Field required", where `ddd check` has the key in the place.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 555c2b68 | `master` after [the plan before this one](2026-12-30-null-beside-a-typename.md), whose gate is in it: 16894 passed, 100 % |
| 1, 2 | the first commit | `place` and what it is handed, and the two sentences of the changelog. 62 cases: 48 fail on `master`, 8 are the controls, and 6 hold the names that pydantic gives the types it tries, and the refusals that go with them, to pydantic |
| 3 | in the plan's commit | 276,928 damaged descriptions of every format, dictionaries and blocks of a plugin, with 449,729 refusals, each place held to the one read from pydantic's schema of the model. `master` has 1,943 wrong, in 1,733 documents, and in 661 of these two findings had fallen together. 63 are left, each at a key `constrained-int`, which was put there to see (ruling 3). Through the loader, 86,892 damaged files: 893 are told otherwise than on `master`, 663 with more findings and none with fewer. Of the 52,672 with a leftover key that no model has, each is told as it would be under a name that nothing has, where 848 were not. Of 37 faults put into the code, a test notices each. Under Python 3.12, with pydantic 2.13 and with 2.14, the tests of the loader, of the models and of the plugins pass, and with 2.14 the places are the same |
| review | in both | One independent reviewer, who looked twice, and could not break the change on DDD's own formats in 1.8 million damaged documents. The first look found a fault that the change had made in a plugin's block. A plugin that refuses the keys of its block by itself, and hands back the block for each, was told of the first alone, at the block. The name of a type is held to its refusal since, and the second look found the case that this leaves (ruling 3). Nine faults put into the code went unnoticed by the tests as they were, two in the first look and seven in the second, and a few sentences here, in the code, in the changelog and in a commit message were not quite so. On 3.3 million blocks drawn at random for 18 models of a plugin's, with 8.1 million refusals, nothing that `master` places right is wrong now |
| gate | in both | On each of the two commits: 16956 passed, 100 % of 21643 statements and 6504 branches, ruff, mypy and Sphinx clean |
