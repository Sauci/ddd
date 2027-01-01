# What a Plugin Refuses of an Object of a Kind Is Told at the Key the File Has

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** where a plugin's model refuses something of an object that is one of several kinds, the finding is at the key of the file, without the name of the kind on the way, and no key that is spelled like the kind hides another finding.

**Architecture:** pydantic says where it refuses something in the terms of the model, and puts the kind it chose on the way. DDD knows the names of its own kinds and takes them out. A plugin's kinds are its own, and are built in any of the ways pydantic has, so they are read where pydantic reads them: in the schema it made of the model. A new module, `ddd.models.kinds`, follows the locations through that schema, and marks each step that may name a kind. Such a step may be a key all the same, where a validator of the plugin's or another type of the value has a say in it. So where the file has a key of that name, the way is read both ways in the file, with the step for the kind and with it for the key, and the reading is taken that comes to the value that was refused. A step that is a kind tells one finding from another, as its name did, and is left out of the place that is told.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pydantic 2, pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages. No schema and no file of the page of `ddd gui` changes.

**Spec:** [`SPEC.md`](../../../SPEC.md) section 3.11. It stays as it is.

## What this answers

The review of the code against the specification, made on 2026-12-25. Section 3.11 says of a block that a plugin's model refuses: a failure is `schema` at the failing key inside the block. [The plan on keys named like a kind](2026-12-31-keys-named-like-a-kind.md) left two points open for the kinds of a plugin, and one of them is worse than in release 0.11.0. The plugin `hw` takes a `pin` that is an `adc` or a `pwm`, told apart by its `type`, and both have a `size`:

| The block in the file | Release 0.11.0 | `ddd check` before | `ddd check` after |
| --- | --- | --- | --- |
| `{"type": "adc", "adc": 3, "size": "big", "odd": 1}`, where the kind `adc` has a field `adc` | two findings, at `pin.adc.odd` and `pin.adc.size` | **one**, at `pin.adc`, which is right: `Extra inputs are not permitted (got: 1)` | two, at `pin.odd` and `pin.size` |
| `{"type": "adc", "adc": "three", "odd": 1}`, where the kinds are dataclasses | three, at `pin.adc.adc`, `pin.adc.odd` and `pin.adc.size` | **one**, at `pin.adc`, which is there: `Field required` | three, at `pin.adc`, `pin.odd` and `pin.size` |
| the first, where that field has another name | two, at `pin.adc.odd` and `pin.adc.size` | the same | two, at `pin.odd` and `pin.size` |

The file has no `pin.adc.size`. Where it has a `pin.adc`, the step was taken for that key, and all that was refused of the pin was told there, in one sentence, since DDD says one sentence at a place.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/plugin-kinds`, cut from `8fff01e2`, the head of `master`.
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **DDD's own formats are refused as they were**: the same findings, at the same places, in the same words.
- **What is refused stays refused, and what is accepted stays accepted.**
- **Any pydantic that DDD allows** (`>=2.7,<3`) says the same. Its schema of a model has a different form from release to release.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, through `git commit -F`.

## Review Focus

What a user is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **A key of the block spelled like a kind** (Task 1): in the object of that kind, in another one, as the key of a dictionary, and as a key of the plugin's model.
2. **The ways to build a kind** (Task 1): models, dataclasses and typed dicts; told apart by a key, by an alias of it, by a number, or by a function; one kind that is one of several again; a kind that holds such objects itself.
3. **What holds the object** (Task 1): an array, an array with a type for each element, a named tuple, a dictionary, a key with one or several aliases, a path as an alias, unknown keys of a stated type.
4. **A value that may be of another type as well** (Task 2): a number, a list, a class, another object told apart by a key, such objects by name.
5. **A validator of the plugin's own** (Task 1), which gives the place of what it refuses, asks another model for it, or has the object written in another form and makes a pin of that: under the name of its kind, `{"adc": {"size": 12}}`, or with that beside its `type`, `{"type": "adc", "adc": {"size": 12}}`. It may be one of the pin, of what holds it, of the kind or of a kind in the kind, and it may change in place what it is given.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/models/kinds.py` (new) | which steps of a location may name a kind, by the schema of the model, which only name a type, and which keys the model of a kind was given | 1 |
| `src/ddd/models/refusals.py` | asks it where it is given the model, tells the keys among them by the file, and leaves the kinds out of the places it tells; the key that tells the kinds apart, by the name the file has | 1, 2 |
| `src/ddd/loading.py` | hands on the model of a plugin's block, and no kind of DDD's own with it; the block as the file has it, where a validator has changed it in place | 1 |
| `tests/test_loading.py`, `tests/test_models.py`, `tests/test_layers.py` | each way to build, tell apart and hold a kind; pins that a plugin reads in other forms; what several types refuse; a type that another pydantic calls otherwise; the new module's layer | 1, 2 |
| `CHANGELOG.md`, `docs/plugins.rst`, `tests/test_documentation.py` | what a user and a plugin's author read, held to what a run prints | 3 |

## Interfaces Between Tasks

```python
# ddd.models.kinds
@dataclass(frozen=True, slots=True)
class Kind:  # equal by its name alone
    name: int | str
    knows: Callable[[int | str], bool]  # whether the model of the kind has a key
    refused: Collection[int | str]  # the keys of the object that something was refused at

    def was_given(self, key: int | str) -> bool  # one of the two: the key went by that name

class Tried(str): ...  # what pydantic calls one of several types, which is no key either

type Way = tuple[int | str | Kind, ...]

def with_kinds(locations: Collection[tuple[int | str, ...]], model: type[BaseModel]) -> list[Way]

# ddd.models.refusals.refusals and ddd.loading.report_validation_error take the model that refused,
# where its kinds are not DDD's own
model: type[BaseModel] | None = None
```

---

### Task 1: The steps that name a kind

- [ ] **Step 1: The failing tests.** A plugin with a pin of a kind in every shape of the *Review Focus*. Each is asked twice: a pin of the kind `adc`, whose own key is `adc`, has two mistakes, and both are told, each at its key; one of the kind `pwm`, which has no such key, has one, at a place without the `pwm`.
- [ ] **Step 2: `ddd.models.kinds`.** Follow the locations through `model.__pydantic_core_schema__`, by the keys a node has and not by the name of its sort, so that a sort that a later pydantic adds is followed as well. Where a value may be of several types, follow all of them, whatever pydantic calls the one it tried. A step is marked where any of what is followed has it for a kind. With it goes which keys the model of the kind was given by their names: those it has, as a field, by an alias or along a path, or as a free key of a type, and those that it refused the object for, as unknown to it. A step that only names a type is marked as that. What the schema does not have is no kind. Each place is come to once, and each node of the schema looked at once there.
- [ ] **Step 3: The file tells a key from a kind**, where it has a key of that name. The way is read with the step as the key and with it as the kind. Of all these readings the one is taken that comes to the very value that was refused. Else it is the one with the least against it, by ruling 7. At the last step what was refused tells by itself. It is the object of the kind where the file has no object under the name of the kind, or where it has the key as often as the object in the file has it, one under the other. Otherwise it is what the key holds. The last step to what is missing is the key that is. An index into an array that the file does not have is told as it is, and is no key of the object that lacks the array.
- [ ] **Step 4: The key that tells the kinds apart** is the one the object has, or the alias where it has none: pydantic names the field of the plugin's code first.
- [ ] **Step 5: A plugin that reads its pins in another form.** A second plugin mends what it reads (`sample-time` for `sample_time`, a comment, `ADC` for `adc`), so that nothing it hands on is a value of the file. Pins written under their kind, with common keys beside, with the settings of the kind under its name beside the `type`, as a short text and as an object of python; pins that the kind reads by itself, or a kind in the kind; pins that a validator changes in place, for which the loader keeps a copy of the block, and tells the place by that where the two differ; pins that state their kind, have it from their keys, or are told apart by a function; a key that the plugin renames, in a copy or in place, or whose value it works out; another model that is asked about a pin. What the plugin hands on may refuse to be compared, or to say what it is: nothing of it is compared.
- [ ] **Step 6: A plugin's block has none of DDD's own kinds**, so that a key of it named `axis` is one, whether the file has it or not.

### Task 2: What several types refuse at one key

- [ ] **Step 1: The failing tests.** One pin, or pins by name: what is wrong with the pin is told, whatever is wrong with the same keys as pins of that name. The same of a rule over the whole pin, and of a pin among pins or boards.
- [ ] **Step 2: The findings are those of before**, each at its place less the kind. Two types may refuse one key in the same words, and that is one finding.

### Task 3: What a user reads

- [ ] **Step 1: The pins**: the changelog's sentence and the page's, each held to what a run says.
- [ ] **Step 2: The changelog and the page on plugins**, the page also on classes that no key tells apart.

### Task 4: Verification

- [ ] **Step 1: Models drawn at random**, with blocks that have mistakes at places the generator knows, over two releases of pydantic. The same over values that may be of several types, against `master`.
- [ ] **Step 2: DDD's own formats**, damaged at random: word for word as before.
- [ ] **Step 3: Faults put into the new code**, one at a time: each is noticed.
- [ ] **Step 4: One independent reviewer** over the branch, then the gate, whole.

## Rulings taken

Each is this work's own, with what it costs if it is the wrong one.

1. **The kinds are read from pydantic's schema of the model**, followed step by step. The names of the kinds alone, with the file to tell the keys, would be a hundred lines less. They were tried with the rule that stands now, on blocks drawn at random that spell nearly every key like a kind: of 970,728 blocks, 2,102 were told at a wrong place, and none with the schema. Most are of a value that may be of several types, where a step is a key for the one and a kind for the other. Cost: pydantic [keeps the right](https://github.com/pydantic/pydantic/blob/main/docs/version-policy.md) to change what the schema holds between releases, as it does for the location of a refusal. Where a release says something in another way, the step stays in the place, as before this work, and the test of that shape fails.
2. **Only a plugin's blocks are read so.** DDD's own kinds stay known by name, and are no longer looked for in a plugin's block. Cost: two ways to one answer. See *Left open*.
3. **The name of a class stays in the place**, where a value may be of several classes that no key tells apart, as in `Row | RowOfPins`. It is no step of the file either. It says which of the classes wants what: `row.Row.pins[0].type` is not permitted, and `row.RowOfPins.pins[0].size` is missing. Without it the two read as one demand that no file can meet. Cost: a place that the file does not have, and an editor that underlines the whole object. See *Left open*.
4. **What two types refuse at one key stays two findings.** They were two before, since the name of the kind kept them apart: of a pin with an unknown `odd`, where there may be pins by name as well, `pins.pwm.odd: Extra inputs are not permitted` and `pins.odd: Input should be an object`. The first form of this work told one of the two, as DDD does of a value that several types of its own refuse. The review showed that it was too often the one that helps less. Cost: two sentences at one key, and nothing says which type wants which.
5. **All the types that a value may be of are followed**, and not the one alone that pydantic names on the way. The first two forms of this read that name, which pydantic builds in words of its own, and which releases 2.9 and 2.10 have otherwise for a typed dict. A few blocks in a million are still told at a wrong place, 4 of 567,997 in an earlier draw, and all are of this sort: a value that may be of several types, where the file does not tell which of them has the step for a kind and which for a key. Cost: these, and a field that is read along a path. See *Left open*.
6. **The key that tells the kinds apart is named as the file has it.** With `kind: Literal["adc"] = Field(alias="type")`, a pin without either lacks a `type`. Cost: none known. A pin that has the key by its name in the code is told of that one, since pydantic reads either to tell the kind.
7. **Where the file has a key named like the kind, the reading that fits the file better is taken.** A plugin may have a pin written under its kind, `{"adc": {"size": 12}}`, and make a pin of it by a validator, or ask another model about a short form. `pin.adc.size` is right then, and was told so before this work. Such a validator may change whatever it likes on the way: a key, a text, a number, the whole object. So the rule asks first for the very value that was refused, and then for what fits it best, in this order:
   - a pin that has the very value under a key that its model was not given by that name: the plugin has given it another one;
   - the fewest keys that the file lacks;
   - where the file lacks the key at both places, what is under the name of the kind. A short form stands there, as in `{"gpio": "PC7", "label": "led"}`, and the plugin has made the value of it: a `number` from a table that does not have the pin is told at the `gpio`, as before this work. Only where the model has refused that key as unknown is it the pin, since the plugin has left the key there and made nothing of it;
   - the pin itself, where the other is a number that the model is likely to have read by itself;
   - a value of the same type;
   - an object whose keys are all in the one refused. What is under the name of the kind is not held to that: the plugin makes a pin of it, and may leave a comment out;
   - the pin itself where it states its kind and has a key of that name, which the model reads then. Else a validator has read that key, or another type, and it is the place, as before this work.

   Ten other rules came first, and the review found a fault in each:
   - The first looked at the value alone, and told a pin written under its kind at the wrong key as soon as the validator changed anything in it.
   - The second took the likelier reading, by whether the object has the key that tells its kind. It told `{"type": "adc", "adc": {"size": 12}}`, which a validator flattens, at the wrong key.
   - The third held a step for a kind for certain where no validator stood on the way to the pin, and did not look at the file there. A pin that unfolds itself is as natural as one that is unfolded before, and was told at the wrong key again.
   - The fourth asked whether the kind had a validator as well, and took one that runs when the keys are read for another. Of two pins of one kind, one in the other, with the same mistake, it told one. And it told a number that the plugin reads from a key of another name, `{"type": "adc", "adc": 1, "width": 99}`, at the `adc`.
   - The fifth held every number that is not the one refused against a reading, whoever reads it. It told a short form whose number the plugin works out, `{"adc": 99}` for the channel 98, at a `channel` that the file does not have. And of two pins of one kind, one in the other, that a validator copies, it told one mistake where both have the same.
   - The sixth counted the keys that the file lacks before it asked what else the pin has. Of two pins one in the other, each under its kind, it told a key that the plugin renames in the inner one at the outer one, which has a key by the new name. And it told the `gpio` above at a `bit` that the file does not have.
   - The seventh weighed a reading where it was the only one left, which took four seconds for 8000 pins by name.
   - The eighth took a value for made of another key as soon as the pin had one that can have made it. It told `{"pwm": "medium", "label": "fan"}`, read as the mode `"MEDIUM"`, at a `mode` that the file does not have, for the `label` beside it.
   - The ninth did so where the model keeps the short form, and took any figure or letter for one that another key has. It told the `gpio` above at a `number`, and the index 1 of `{"uart": "B", "width": 16}` at an `index`, for the 1 in the 16.
   - The tenth wanted the value there as a whole, and nothing like it in the short form. It told `{"uart": 1, "label": "UART1"}`, read as the instance `"UART1"`, at an `instance`, for the `label` that names the same thing. And it told the index 1 of `{"gpio": "PB7", "options": {"invert": true}}` at a `port`, since python has the 1 and the truth for equal.

   The eighth, the ninth and the tenth asked what another key has, and each answered for it by chance. Now that is not asked: what a plugin makes by itself is told at the key it was told at before this work. Nothing is held for certain, every plugin is asked the same, and what counts is which keys the model was given and who reads the one in question. Cost: most of what is new in `refusals.py`, the blocks that *Left open* names, and time: 62 pins one in the other, as deep as a block may nest, each made by a validator and each with a mistake, take 0.2 seconds.
8. **The loader keeps a copy of the block, to tell the place by.** A validator may change the block in place, as `pin.update(pin.pop("adc"))` does, and what DDD looked at then had no `adc` any more. Cost: a microsecond or two for each block. The model is still given the block itself, and reads it once more for the dictionary, as the first run has left it. The specification asks a model to read back what it has handed on.
9. **What lacks a key is the pin, where no object is under the name of its kind.** Of a short form `{"adc": 3}`, read as a pin with no channel, the channel is missing at `pin.channel`. Before, the file was told `Field required` at `pin.adc`, where it has the 3. So it is with a rule over the whole pin: of `{"adc": 7}` the sentence that there are six channels is told of the `pin`, and was told at the `pin.adc`. Cost: the place has no `adc` in it, which the plugin's author may look for.

## Left open

- **DDD's own kinds could be read the same way**, and the lists of their names dropped, with the rules on a key named like one. It would be less code. It would also move the answer for every format of DDD's onto pydantic's schema.
- **The name of a class in a place** (ruling 3), and the type that wants something at a key where another wants something else (ruling 4). Both could go into the sentence. That is a change of what a finding says, and the maintainer's choice.
- **What the file cannot tell**, where a validator of the plugin's stands on the way and the file has a key named like the kind. All of these were told at the right key before:
  - a pin that is written under its kind, to which the plugin adds a key of the kind's very name: of `{"pin": {"size": {"width": 1}}}`, read as a `size` whose size is 1, a missing `name` is told at `pin.name`. It was at `pin.size.name`, which is right. A default of that name that is refused is told at `pin.size`, and was at `pin.size.size`. So it is where the plugin unfolds a pin and leaves the `adc` in it, which its model takes no notice of: of `{"pin": {"adc": {"size": 2}}}` a missing `channel` is told at `pin.channel`, and was at `pin.adc.channel`. A `size` that is refused there is told at `pin.adc.size`, as before;
  - a small number or a letter that a key has by chance which the model does not know, since python has one value for both: of `{"uart": "B", "note": 1}`, whose letter is read as the index 1, the index is told at `pin.index`, and was at `pin.uart`. The `note` might be the old name of the index;
  - two pins one in the other, each under its kind, where the plugin renames a key of the inner one, and the outer one has a key by the new name. The inner one is told at the outer one's where the plugin changes the value as well: of `{"mux": {"size": 2, "mux": {"pwm": {"bits": " big "}}}}`, whose blanks are taken off, the `"big"` is told at `pin.mux.size`, and was at `pin.mux.mux.pwm.size`. So it is where both have the same small number or the same letter, and one finding is told of the two;
  - a kind that asks another model about what the `adc` of its pin holds, where the pin has a key of the same name itself. What is wrong under the `adc` is told of the pin's own where both are the same small number, or where the plugin has changed a text on the way: of `{"type": "adc", "channel": "Y", "adc": {"channel": "X"}}`, put in lower case, the `"x"` is told at `pin.channel`, and was at `pin.adc.channel`;
  - a field that is read along a path from the kind, `AliasPath("adc", "channel")`, in a model that has its places told by the names of the code (`loc_by_alias=False`): where the file lacks it, it is missing at `pin.channel`, and was at `pin.adc.channel`.
- **Told at a wrong key as before**, at the one that is named like the kind:
  - a value that the plugin makes of another key: of `{"type": "adc", "adc": 1, "bytes": 7}` the size of 56 bits is told at `pin.adc` for `pin.size`, of `{"type": "adc", "adc": 1, "width": "99"}` the size that is a number then, and of `{"type": "delay", "delay": "20 ms", "jitter": "5 xs"}`, split into numbers and units, the `"xs"` at `pin.delay`. Nothing says that they were not made of the 1 and of the `"20 ms"`;
  - a key that the plugin renames and that has an array under it, where one of the array is refused, or where the plugin renames it in the block itself: of `{"type": "adc", "adc": 1, "widths": [1, "x"]}`, read as its `sizes`, the `"x"` is told at `pin.adc`;
  - a key that the plugin renames in the block itself, where python has one value for it and the `adc`, as it has for a small number: of `{"type": "adc", "adc": 99, "bits": 99}`, whose kind knows no `adc`, the `bits` are told at `pin.adc`, and were at `pin.adc.size`;
  - a default of the plugin's own that its own model refuses: at `pin.adc` for `pin.size`. That is a fault of the plugin and not of the file.
- **An object by name that a plugin reads as an array under another key.** Of `{"channels": {"left": {"gain": 1}, "right": {"gain": 99}}}`, read as the `items` of the `channels`, the 99 is told at `channels.items[1].gain`. It was at `channels.items.right`, which names the entry; `channels.right.gain` is right. An index into an array that the file does not have is told as it is now. It was taken for the place of a key in the object round it, which is the entry here, and is some other key where a pin has `inputs` that are read as its `channels`.
- **A kind that is a class or a plain number**, which only a function can tell, where the class has a validator that unfolds the pin. Beside the mistake, at its right key, it is told that the pin is no number, which goes without saying and was not said before.
- **Where the pin does not say its kind**, and the plugin has it from its keys, a value that is at both places is told under the `adc`, as before: of `{"adc": {"size": 99}, "size": 99}` the pin's own `size`, which python has once with the other, at `pin.adc.size`.
- **A field that is read along a path** (`AliasPath`), in two shapes that take three rare things at once. A free key that is the first step of the path as well, in a model that takes free keys of a type with kinds: where the path is not there, the kind stays in the place, as before. And a path whose first key is spelled like a kind of another type that the value may be of, where the file lacks that key (ruling 5): that is told without the key, and was told with it.
- **The kinds of another model that a validator asks by itself** stay in the place, as before: the schema of the plugin's model does not have them. Of a pin with `{"adc": {"channel": "X"}}`, whose kind asks such a model about what its `adc` holds, `pin.adc.adc.channel` is told, where it was `pin.adc.adc.adc.channel`.
- **An array that a plugin's model reads as an object**, `{"pin": {"adc": [3]}}` for `bits: [3]`: what is refused of the `bits` is told at `pin.adc.bits`, a key that the file does not have. DDD stops at a text, a number and a `null` for this reason, and not at an array. It was so before.
- **Releases of pydantic before 2.13.5 were not run.** What 2.9 and 2.10 call a typed dict was read in their source, and a test writes such a location by hand.
- **Found on the way, and not touched.** Of kinds that are numbers in part, the sentence names the texts alone: `Input should be 'adc'`, where 1 and 2 are kinds too. And a plain `Enum` as the value that tells the kinds apart never matches the text of the file, since pydantic wants the member itself. A plugin's author sees every block refused, and uses a `StrEnum`. Of a named tuple that lacks an element, pydantic before 2.14 says `Missing required argument`, and DDD hands that on with the whole tuple quoted, where a missing key of a model is `Field required`. A plugin that makes several values of one text, as the port and the bit of `"PZ99"`, and whose model refuses two of them, has the first alone told at the text, with a kind or without one: release 0.11.0 told both, each with the name of its key. And a validator that changes its block in place is run over it twice, by the loader and for the dictionary: one that multiplies a `size` by 8 makes 128 of 2. The specification asks a model to read back what it has handed on, which that one does not.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 8fff01e2 | [the plan on a component compared alone](2026-12-31-a-component-compared-alone.md) is the last merged, and its gate is in it: 17263 passed, 100 %. [#128](https://github.com/Sauci/ddd/pull/128), merged after it, adds one test to them |
| 1 to 3 | the first commit | the rule, the pages and the changelog. There are 296 new cases on the findings of a plugin's block: 172 fail on the code before, and each of the others fails under a fault put into the code. 145 more ask the two modules by themselves, and two hold the page and the changelog to what a run prints |
| 4, before and after | in the plan's commit | The table above, and the same with release 0.11.0. Ten more small projects by `ddd check`, and 23 blocks for five plugins as an author would write them: each differs as the goal says, or not at all. The editor underlines `"size": "big"` and `"odd": 1` in the first case, where it underlined `"adc": 3` |
| 4, at random | in the plan's commit | The table below. The new tests pass with pydantic 2.14.4 on Python 3.12 as well. What is told worse than before is in *Left open* |
| 4, DDD's own formats | in the plan's commit | Word for word as before: 224,261 damaged documents of every format that are refused, and 6,694,346 definitions and types as an edit asks about them |
| 4, faults | in the plan's commit | 370 faults put into the code by hand and 134 by rule, one at a time. Of those by hand 344 are noticed. Of the 26 others 21 change nothing in more than 100,000 blocks drawn for them, and five change between 1 and 26 of these. Of those by rule one is not noticed, a shortcut that is there for speed. |
| review | in both commits | One independent reviewer, who looked eleven times, each time at what the fix had become. The first form was right for every plugin that reads its pins as they are written, and took a time that doubled with each model that holds another. Each look from the second to the tenth found a plugin as an author would write it whose findings went to a wrong key. Ruling 7 tells of each. The eleventh found five ordinary pins told worse than before, since another key had the same value by chance. So that question went out whole, and some pins that the looks had found are told as before this work again: *Left open* has them. Nobody but its author has looked at this last form. It asks less than the one before, and the reviewer's cases were run on it, 346 of them: four are told worse than before by the reviewer's reading, and they are what ruling 9 is about. A test written last found one more pin that is told one level too high, where the plugin unfolds it and leaves the key in. That is in *Left open* as well |
| gate | in both | On each of the two commits: 17707 passed, 100 % of 22096 statements and 6664 branches, ruff, mypy and Sphinx clean |

Blocks drawn at random, with nearly every key spelled like a kind on purpose, and with what is wrong at places that are known. Wrong is a block that has a finding at a wrong key:

| What the plugin does with its pins | Blocks | Wrong before | Wrong now | Wrong now, and right before |
| --- | --- | --- | --- | --- |
| It reads them as they are written | 970,728 | each has the name of the kind in it | none, and 4 of 567,997 in an earlier draw (ruling 5) | none |
| The same, with fields that are read along a path | 440,947 | the same | 21 | none |
| It unfolds them as an author would write it, by the kind, by a kind in it or by what holds the pin, in a copy or in place | 43,293 | 25,732 | 293 | 1 |
| It renames a key, or puts in a default that is refused | 41,471 | 37,153 | 1,936 | 58 |
| It makes them of any other form | 65,423 | 30,450 | 4,586 | 225 |
| The hardest on purpose: most of the kinds know a key of their own name, and the plugin takes a value apart, works a number out, or makes a key of another one | 257,071 | 173,879 | 69,660 | 439 |
