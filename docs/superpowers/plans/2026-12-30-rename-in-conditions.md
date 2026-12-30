# A Constant's Rename That Reads a Condition as a Preprocessor Does

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a constant's rename, and the list of its uses, take a name in a `condition` for the constant only where a preprocessor does.

**Architecture:** two readers of a condition were in the tool. The loader's, in `ddd.models.component`, knows a character constant, a string literal, a header's name and an identifier from each other. The rename and the list of uses had one of their own, a pattern for a run of letters, which knows none of these. The pattern goes, and the loader's reader says which names a condition holds and where. The editor and the page ask the same function, as before.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pytest with the 100 % line and branch gate, ruff, mypy, gcc and clang as the judges of what a condition says, Sphinx for the pages. No file of the page itself changes.

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 3.2 and 7.2.

## What this answers

The review of the code against the specification, made on 2026-12-25. Section 3.2 says that a character constant and `__has_include(<x.h>)` in a condition are taken as written, and the shipped templates define a constant as a macro, which `#if` reads. A project has the constant `N`, of 3, and these four variables:

```text
Table  KIND == 'N'                  -DKIND=78, which is 'N'
Lamp   __has_include(<N.h>)         N.h is a header of the build
Fan    defined(N) && N > 2
Off    N > 3
```

`N` is renamed to `COUNT`, by `F2` or on the Shared files tab:

| | Before | After |
| --- | --- | --- |
| `Table` | `KIND == 'COUNT'`: left out of the build, with gcc's warning about a character constant of five letters, and with none where the new name is one letter | as it was |
| `Lamp` | `__has_include(<COUNT.h>)`: left out of the build, and nothing is said | as it was |
| `Fan`, `Off` | `defined(COUNT) && COUNT > 2`, `COUNT > 3` | the same |
| the uses that the page counts | all four, so that a constant which nothing else names cannot be removed for `Table` or `Lamp` | `Fan` and `Off` |

`ddd check` says nothing of it, before or after: each condition is still an expression.

Over 49,000 conditions drawn at random that the loader takes, each renamed by the tool's own code and asked of gcc before and after in eight kinds of build (`c11`, `gnu11`, `gnu23` and `gnu23` with trigraphs, each with `<iso646.h>` and without it) over two sets of headers, 5,949 said something else afterwards in at least one, and 723 left a file that no longer loads. Now one does, which says one thing to a build that reads trigraphs and another to one that reads none, and none leaves such a file.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/rename-in-conditions`, cut from `f44c16dc`, the merge of [#120](https://github.com/Sauci/ddd/pull/120).
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **The loader takes and refuses the conditions it did.** A project that loads today loads, and one that does not is told the same, but for a string literal with a prefix, which the message now names whole.
- **What a rename says and does elsewhere is as it was**, in a shape, in an entry and in every other file.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

What a user is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **A header's name inside a macro's arguments** (Task 2). `HAS(__has_include(<N.h>))` asks for `3.h`, with gcc and with clang, since a macro's arguments are expanded before anything reads a header's name: `N` is the constant there, and is renamed.
2. **A condition that somebody is in the middle of typing**, in an open file (Task 2). No word of it can be told from another, and the rename is refused as it is for any file that changed since.
3. **A word of `<iso646.h>` before a parenthesis** (Task 2). In `not (__has_include(<N.h>))` it is an operator, and no macro whose arguments the header's name would stand in.
4. **Spaces and escapes in the file** (Task 2): a no-break space around a condition or beside the name, where clang compiles it as a space; `\t`, `\"`, a letter that json writes as two escapes. The name is placed where the file has it.
5. **A project of 35,000 declarations with conditions** (Task 2). An index of it, made at every analysis, takes no longer than before.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/models/component.py` | the loader's reader: a string literal with its prefix; the eight ways a build may read a condition, in one place; which names a condition holds, and where | 1, 2 |
| `src/ddd/ranges.py` | where a part of a json string is written in the file, whatever finds the part | 2 |
| `src/ddd/lsp/navigation.py` | the index of the uses, where a condition reads a constant, the rename and what refuses it | 2 |
| `src/ddd/shared_plans.py` | the page's rename, by the same function | 2 |
| `tests/test_models.py`, `tests/test_lsp.py`, `tests/test_shared_plans.py`, `tests/test_project_shared.py` | the tests | 1, 2 |
| `SPEC.md`, `docs/`, `CHANGELOG.md`, `tests/test_documentation.py` | what a user reads, and its pins | 3 |

## Interfaces Between Tasks

```python
# ddd.models.component, Task 2
def _readings(condition: str) -> Iterator[_Reading]
    # the eight ways a build may read a condition, in the order they are tried;
    # _Reading.problem() is what one of them refuses in it
def macro_names(condition: str) -> Mapping[str, Sequence[tuple[int, int]]]
    # the names that a preprocessor looks up as macros', and the offsets of each time one is spelled

# ddd.ranges, Task 2: in the place of word_spans and of the pattern WORD
def string_spans(document: Document, pointer: str, find: Callable[[str], Iterable[tuple[int, int]]]) -> list[tuple[int, int]]
    # where the parts that `find` finds in the string at `pointer` are written, in the document's text

# ddd.lsp.navigation, Task 2
def constant_spans(document: Document, pointer: str, name: str) -> list[tuple[int, int]]
    # where the condition at `pointer` reads the constant, in the document's text
```

---

### Task 1: A string literal with its prefix

- [ ] **Step 1: The failing test**, in `tests/test_models.py`: `A == L"x"` is refused for `L"x"`, and not for `"x"`.
- [ ] **Step 2: Run it.** The message names `"x"`.
- [ ] **Step 3: The prefix**, `u8`, `L`, `u` or `U`, in the token of a string literal, as it is in that of a character constant. Without it a constant called `L` would be renamed in `L"x"`. Commit.

### Task 2: One reader

- [ ] **Step 1: The failing tests.** In `tests/test_models.py`, a table of conditions, each with what a rename of `N` to `COUNT` makes of it, held to the function, and to gcc, which says the same of each before and after, and not of the same condition with every letter `N` rewritten, or none; the names that a condition holds; none in what no preprocessor takes; a condition read once however often it is asked for. In `tests/test_lsp.py`, the same letters in a character constant, a string literal and a header's name left alone by the rename, and no use of the constant; a condition respelled since the project was read, or unfinished, refuses it. In `tests/test_shared_plans.py` and `tests/test_project_shared.py`, the same on the page: the plan of a rename, the removal, the count of the uses.
- [ ] **Step 2: Run them.** Each fails: the names are rewritten or counted where they are none.
- [ ] **Step 3: `macro_names`** over `_readings`, which `_condition_problem` goes through too; `string_spans` and `constant_spans`; `WORD` and `word_spans` go.
- [ ] **Step 4: Run them, and the suites of the editor and of the page.** Commit.

### Task 3: What a user reads

- [ ] **Step 1: The pins**, changed first: section 7.2, the page on the editor and the guide to `ddd gui`. The example on the editor's page is held to the function.
- [ ] **Step 2: The texts**, and the changelog, where the rename in a condition is not released yet. Commit.

### Task 4: Verification

- [ ] **Step 1: The drawn conditions** again, with gcc, on the last code.
- [ ] **Step 2: The loader's answers**, over 700,000 drawn texts, against those of `f44c16dc`: the same taken and the same refused.
- [ ] **Step 3: Faults put into the new code**, one at a time: each is noticed.
- [ ] **Step 4: The case at the head of this plan**, by the editor's server and by the page's api, generated and compiled.
- [ ] **Step 5: The index of a project of 35,000 declarations**, against the time it took.
- [ ] **Step 6: One independent reviewer** over the branch, then the gate, whole.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **One reading that takes a condition says what its names are**: in the order the loader tries them, the first of those that include `<iso646.h>`, or else the first of all. Several kinds of build may take one text for two expressions. `AT_LEAST(1'000) and N and AT_LEAST(2'000)` holds `N` to a build that reads C23's digit separators, and one character constant from quote to quote to one that reads none. Then as written goes before with trigraphs replaced, and with digit separators before without them. Cost: a condition written for another kind of build than the one that decides, which reads other names in it, is renamed for the wrong one. Of the 49,000 one was such, with trigraphs.
2. **A rename that reaches a condition no preprocessor takes is refused**, and does not fall back on runs of letters. Only a file changed since the project was read can hold one. Cost: whoever is typing a condition finishes it first.
3. **A word of `<iso646.h>` is the operator where any kind of build that includes the header takes the condition**, and opens no macro's arguments. Cost: in a build that defines a macro of its own called `not` and gives it a `__has_include(<N.h>)`, the header's name is not renamed.
4. **A character past ASCII that clang compiles as a space is one**, and no letter of the name beside it: the no-break space, and the nineteen others that clang 19 takes so, with a warning. Its universal character name, `\u00a0` written out, is read so too. gcc refuses one that stands between the tokens of an `#if`. The loader goes on taking them for letters, so that it takes and refuses the conditions it did. Cost: with a compiler that takes one for a letter, the name beside it is another, and is renamed all the same. Neither does.
5. **The conditions that were read are kept**, up to 65,536, since an index asks for all of a project's each time it is made. One weighs about 1 KB. Cost: a project where each of 35,000 declarations has a condition of its own waits longer for its first index, 1.3 seconds here on a quiet computer and 4 on a busy one, and no longer for the next.

## Left open

- **Three cases of a header's name.** gcc 8.3 puts 3 for `N` in `__has_include(<N.h>)` as well, and looks for `3.h`, which gcc 10.2 no longer does: there the rename, which leaves this as written, changes what the condition says. In `__has_include(ID(<N.h>))` gcc puts 3 for `N` and clang reads a header's name: it is renamed, as gcc has it. And in `NOT (__has_include(<N.h>))`, where the build defines `NOT` as `!`, no macro takes the parenthesis for its arguments, which DDD does not know: it is renamed, and should not be.
- **A macro that glues its argument**, as `#define ENABLED(x) CONFIG_##x`, does not read the constant in `ENABLED(N)`, but its letters; and neither does clang in `__has_feature(N)`, `__has_extension(N)` and `__has_builtin(N)`, where gcc does. DDD knows no macro of the build, and renames `N` there, as before.
- **A constant renamed to a name that a condition reads as a macro of the build**, `WITH_TRACE` say, is not refused, as before.
- **Find references** of a constant lists its shapes and not the conditions, which a rename does reach.
- **A raw string literal**, `R"(...)"`, which gcc takes in C as an extension, is read as the name `R` and a string.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | f44c16dc | `master` after [the plan before this one](2026-12-30-oldest-cmake.md), whose gate is in it: 16530 passed, 100 % |
| 1 | 32cc3fa0 | The prefix in the token of a string literal: one row in a table that two tests run |
| 2 | fe764a6f | `macro_names`, over `_readings`, and who asks it: `constant_spans` for the editor and the page, `string_spans` for the place in the file. `WORD` and `word_spans` are gone. 94 tests more, 26 of which hold the table that the others use to gcc |
| 3 | dc6273c2 | The pages, the changelog and their pins, and one test more: the example on the editor's page is what the rename does |
| review | in the three | The first look of an independent reviewer found seven things. Two were renames that still went wrong. Beside a space past ASCII the name was taken for a longer one: `clang -E`, which had been asked, refuses such a space, and the compiler does not. And `AT_LEAST(1'000) and N and AT_LEAST(2'000)` was read as C11 has it, by a reading without the header. The others were three cases now under *Left open*, a table of tests of which gcc told only half the rows from a wrong rename, two passages of the changelog on names that no release had, and words |
| review | in the three | The second look found that those mends had brought one in: where the reading that decided and the one with the header were two, the names came from a mixture of both, which no build reads, and in `not (F(1'0) \|\| __has_include(<) \|\| F(2'0) && !N)` nothing was renamed. They come from one reading now, which settles the second case of the first look as well, so the loader's readings are in the order they had. The others were a space written by its universal character name, and a sentence on gcc that was not true of a character constant |
| 4 | the last code | The 49,000 conditions: one says something else afterwards, against 5,949, and none stops loading, against 723. 70,000 more by the reviewer's generator and judge, 20,000 of them compiled with clang 19 and 12,000 of those with spaces past ASCII: none, against 8,307. The loader says of 716,931 drawn texts what it said, but that 22,652 refusals name a string literal with its prefix. 49 faults put into the new code are each noticed. To gcc 10.2, 12.2, 15.2 and 16.2 and to clang 19, no condition of the tests' tables says anything else once it is renamed. The case at the head of this plan, by the editor's server and by the page's api: before, one of its three variables was left in the object file, now all three are. The index of 35,000 declarations: 0.14 s with twenty different conditions, against 0.17; with 35,000 different ones 1.5 s, and 0.13 after that. The gate: 16627 passed, 100 % of lines and branches; ruff, mypy and Sphinx clean; each commit alone as well, and the suites that changed under Python 3.12 with gcc 12 |
