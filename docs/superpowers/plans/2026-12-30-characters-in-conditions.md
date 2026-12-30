# A Condition That Holds a Character C Does Not Take

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a `condition` with a character past ASCII that C has in no name, as one copied from a document holds, is refused where it is written, and the message names the character.

**Architecture:** the loader reads a condition into tokens before it weighs them, and took any character past ASCII for a letter of a name. The pattern of a name now holds the characters that C11 lists for one, in the notation of the standard. Any other is a token of its own, which the reader refuses by its number and its Unicode name, but in a macro's arguments, a character constant or a header's name. A condition that holds one is read with the words of `<iso646.h>` as the operators they are and with digit separators only, so that it cannot stand in the arguments of a macro named `not` (ruling 4). A universal character name, `\u2265`, becomes the character it names before the tokens are read, as a trigraph does.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pytest with the 100 % line and branch gate, ruff, mypy, gcc and clang as the judges of what a condition may hold, Sphinx for the pages. No file of the page itself changes.

**Spec:** [`SPEC.md`](../../../SPEC.md) section 3.2.

## What this answers

The review of the code against the specification, made on 2026-12-25. Section 3.2 says that a condition is an expression a preprocessor takes, or the compiler stops in a generated file. Here are four conditions as they come out of a document or a chat, in a build where `CFG_A` is 5 and `CFG_ÉTÉ` is 1:

| Variable | Condition | `ddd check` before | gcc 15 | clang 19 | `ddd check` after |
| --- | --- | --- | --- | --- | --- |
| `Torque` | `CFG_A≥3` | ok | an error in every file that includes the header | no error and no warning, and `Torque` is not in the object file | `'≥' (U+2265 GREATER-THAN OR EQUAL TO) is not valid in an '#if' expression` |
| `Speed` | `CFG_A == 5`, with a no-break space before `==` | ok | the same error | a warning, and `Speed` is there | `U+00A0 NO-BREAK SPACE is not valid in an '#if' expression` |
| `Power` | `CFG_A > 3–1`, with a dash that is no minus sign | ok | the same error | an error | `'–' (U+2013 EN DASH) is not valid in an '#if' expression` |
| `Light` | `CFG_ÉTÉ` | ok | `Light` is there | `Light` is there | ok |

clang takes any character inside a name in an `#if`, so `CFG_A≥3` is the name of a macro to it, which nobody defines and which therefore counts as 0. Only `-Wundef`, which neither `-Wall` nor `-Wextra` turns on, says so.

A no-break space after a parenthesis, `defined(CFG_A) && CFG_B`, was refused before too, by a message that nobody could act on: `an operator is missing before ' '`.

Of 60,000 conditions drawn at random with such characters put anywhere into them, the loader took 29,009 that gcc refuses in each of eight kinds of build (`c11`, `gnu11`, `gnu23` and `gnu23` with trigraphs, each with `<iso646.h>` and without it). It takes 8,295 of those now, each for something that the specification leaves to the compiler: a macro that nobody defines, a number that is none, or what stands in a macro's arguments, in a character constant or in `__has_include(...)`. It refuses none of the 60,000 that gcc takes.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/characters-in-conditions`, cut from `71b8196d`, the merge of [#121](https://github.com/Sauci/ddd/pull/121).
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A condition in ASCII is taken or refused as it was**, unless it writes a character by its number: `CFG_A\u22653` is refused now, and so are `CFG_\u0041` and `CFG_\ud800`, numbers that C allows no name to be written with. Where it writes none, the words of a refusal differ in two places. After `defined(` a header's name is read as one now, so `defined(__has_include(<a'b.h>))` is refused for what `defined` takes, and no longer for an open quote. And a control character is written out, as `\u0001`. A condition with a letter of the author's own script in a name still loads.
- **No character is written into the code or a test that a reader of it cannot see**: such characters are written by their names or their numbers.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

What a user is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **A name in the author's own script** (Task 1): `CFG_ÉTÉ`, its letters as one character each or as a letter and an accent, and by its numbers, `CFG_\u00c9T\u00c9`. It is taken, as before.
2. **The character in the parentheses after a word of `<iso646.h>`, or beside a second fault** (Task 1): `defined(A) and (CFG_B≥2)` and `not (CFG_A≥3)`, which one reading takes for the call of a macro named `and` or `not`; `AT_LEAST(1'000) && CFG_A≥3 && (CFG_B < 2'000)`, where another takes it for a part of a character constant; and `(CFG_A && CFG_B` with a no-break space in it. The character is what the message names, since the author sees the other fault without help.
3. **The same characters in a macro's arguments, in a character constant and in a header's name** (Task 1). They are taken there, by both compilers.
4. **A constant beside such a character, in a file that somebody is editing** (Task 1). The rename is refused as for any file that changed since, and touches nothing.
5. **A character nobody sees in the token that a message names** (Task 1): `an operator is missing before '\u200bB'` shows the zero-width space, and no refusal of a condition sends a character to the terminal that turns the line around.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/models/component.py` | which characters a name in a condition holds, what becomes of any other, and how the message names it | 1 |
| `src/ddd/models/refusals.py` | how a text is shown whose characters may not print, for the value quoted and now for the problem of a condition as well | 1 |
| `tests/test_models.py`, `tests/test_lsp.py` | the tests | 1 |
| `schemas/ddd_component.schema.json` | the published description of `condition` | 1 |
| `SPEC.md`, `docs/file_formats/component.rst`, `CHANGELOG.md`, `tests/test_documentation.py` | what a user reads, and its pins | 1, 2 |

## Interfaces Between Tasks

```python
# ddd.models.component, Task 1: Annex D of C11, D.1 and D.2, as ranges of plain numbers
_PAST_ASCII: Final = "00A8 00AA 00AD 00AF 00B2-00B5 ... E0000-EFFFD"
_PAST_ASCII_NOT_FIRST: Final = "0300-036F 1DC0-1DFF 20D0-20FF FE20-FE2F"

# ddd.models.refusals, Task 1: what `written` did to the text of a string, for anyone
def printable(text: str) -> str
```

What the last plan brought in for the twenty spaces that clang takes, `_SPACES_PAST_ASCII` and `_SPACE_PAST_ASCII`, goes: no condition that loads holds one between its tokens any more.

---

### Task 1: The characters of a name

- [ ] **Step 1: Ask the compilers.** Each of the 1.1 million characters past ASCII, as it is and by its number: inside a name, at its start, alone, in a macro's arguments, in a character constant, in a string and in a header's name; `c90` to `gnu23`, with `-pedantic-errors` and without.
- [ ] **Step 2: The failing tests**, in `tests/test_models.py`. A table of conditions with what the refusal names in each, every row held to gcc, which refuses it. The list itself held to gcc: every character of the basic plane and the ends of every other, inside a name and at its start, under `-std=c11 -pedantic-errors`. The rows of what is taken: names, arguments, literals, a header's name. A token named in a problem shows what does not print. In `tests/test_lsp.py`, a rename that meets such a character beside the constant.
- [ ] **Step 3: Run them.** The rows of what is refused fail; those of what is taken pass, and guard against refusing too much.
- [ ] **Step 4: The two lists, the pattern, the refusal.** Commit, with the schema written again and the pins of the docstrings.

### Task 2: What a user reads

- [ ] **Step 1: The pins**, changed first: section 3.2, the page on component files with one more line in its example, which a test runs.
- [ ] **Step 2: The texts**, and the changelog's entry on the conditions that no preprocessor takes, which is not released yet. Commit.

### Task 3: Verification

- [ ] **Step 1: Conditions drawn at random** with such characters in them, each asked of gcc and of clang.
- [ ] **Step 2: The loader's answers** over 700,000 drawn texts, against those of `71b8196d`: for a text in ASCII that writes no character by its number, the same taken and the same refused.
- [ ] **Step 3: The renames** of the last plan again, and with these characters among the drawn ones.
- [ ] **Step 4: Faults put into the new code**, one at a time: each is noticed.
- [ ] **Step 5: The table at the head of this plan**, generated and compiled. Other releases of gcc. The time a large project takes.
- [ ] **Step 6: One independent reviewer** over the branch, then the gate, whole.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **C11's Annex D is the list.** gcc 10, 12, 15 and 16 take exactly these characters in a name, in every dialect from `c99` on, and two more, U+FD3E and U+FD3F, which are refused here. C23 has a shorter list, which gcc asks for only under `-pedantic-errors`. Cost: a build under `-std=c23 -pedantic-errors` or under `-std=c90` still meets names that its compiler refuses.
2. **The twenty spaces that clang compiles as spaces are refused.** gcc stops at them, and C has no such space. The plan before this one took them for spaces in a rename, since a condition that loaded could hold them; now none does. Cost: a project built with clang alone, where a condition holds one, loads again once the space is typed anew.
3. **A macro's arguments may hold any character**, as they may hold any token: a macro may throw them away, and then every compiler takes the condition. Cost: the fault that this work is about remains there. In `ENABLED(CFG_A≥3)`, with a macro that uses its argument, gcc stops as before, and clang leaves the variable out without a word. DDD expands no macro, so it reads a call in `NOT (CFG_A≥3)` too, where `NOT` stands for `!`: gcc stops, and clang puts the variable in. The same goes for a parameter of `__has_embed`, as in `limit(ROWS×COLS)`. gcc also refuses two things in arguments that clang takes: a character by its number that no name has, and an accent that starts a name.
4. **A condition that holds such a character is read with `<iso646.h>` and with digit separators only.** The words of that header are the operators in it, and a quote within a number is a digit separator, whatever the build does: whoever writes `not (CFG_A≥3)` or `1'000` means nothing else. Read another way, the character could stand in the arguments of a macro named `not`, or in a character constant that reaches from one number to the next, as it would in `AT_LEAST(1'000) && CFG_A≥3 && (CFG_B < 2'000)`. The condition would load, and clang would build it without a word. It is still read with its trigraphs replaced and without, and every other condition in all eight ways. Cost: where such a character stands in a condition, even at a place where C allows one, a macro or a constant that is called `not` or `or` is taken for the operator, and a quote after a digit for a separator. `F(1'a', '°')` is refused, which gcc takes in C11 where `F` throws its arguments away. Of 458,000 random conditions 182 are refused for that.

## Left open

- **Characters nobody sees that C11 has in a name.** The zero-width space, the soft hyphen, the word joiner and the byte order mark are among them, and so are the full-width `＞` and `＝`, which look like operators. With one of them after it, `CFG_A` is the name of another macro, which nobody defines: gcc leaves the variable out and says nothing without `-Wundef`; clang leaves it out too, with a warning, but in C23 without one. These load, as before, and where two components disagree about a condition, DDD prints it with such a character as it is, one that turns the line around among them. Refusing them would be a rule of DDD's own, stricter than C, and is the maintainer's to decide.
- **The same question about a macro's arguments** (ruling 3), which C lets hold anything.
- **`$` and the dialects.** gcc takes `$` in a name, and so does the loader, as before. `\u0024` for it is refused by clang, and by gcc in `gnu23`.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 71b8196d | `master` after [the plan before this one](2026-12-30-rename-in-conditions.md), whose gate is in it: 16627 passed, 100 % |
| 1 | bba443bf | The two lists of C11 as ranges of plain numbers, the pattern of a name made of them, and the refusal. A character by its number becomes the character before the tokens are read, so that the rename no longer needs a form of a name of its own for it. The list is held to gcc in a test: the basic plane whole, and the ends of the others |
| 2 | 48836d3a | Section 3.2, the page on component files with a sixth condition in its example, and the changelog's entry on conditions, which no release has yet |
| review | in the two | An independent reviewer asked gcc about each of the 1.1 million characters again, and drew 268,000 conditions of their own. The first look found one hole: `not (CFG_A≥3)` still loaded, by the reading that takes `not` for a macro, and clang put the variable into a build that should not have it, without a word. The rule that named the character whichever reading met it is gone: where digit separators stand before a character constant, it named a character that was right. The others were a test that read what gcc prints in the encoding of the console, which fails on a console with ASCII alone, and seven sentences that said more than is so, three of them in this plan |
| review | in the two | The second look found that the first mend, a second count of open parentheses, still let `not (1'000 > CFG_A≥3 && B < 2'000)` through, whose digit separators are quotes to a build that does not know them, and that it named a character that was right where a header's name stood in such parentheses |
| review | in the two | The third look found the same fault without any `not`: `AT_LEAST(1'000) && CFG_A≥3 && (CFG_B < 2'000)`. No random draw had shown it, for every macro in them threw its arguments away. Each mend so far had closed one way of reading and left another, so ruling 4 leaves one, with trigraphs or without. It brought two smaller things: a problem names a word of the header as it is written, `'not'` and not `'!'`, and a constant that is called `or` is still renamed in such a condition |
| review | in the two | The fourth look found nothing in the code to mend. It built `NOT (CFG_A≥3)`, which ruling 3 names since, and found six sentences that said more than is so, or less, in a docstring, the changelog, the published schema, a commit message and this plan |
| 3 | in the plan's commit | Of 60,000 conditions drawn at random gcc refuses 29,009 that `master` takes, and 8,295 that the loader takes now; gcc takes none that the loader refuses. Of 458,000, the reviewer's among them, 182 are refused that gcc takes in C11, for ruling 4. Of 37,214 with such a character outside everything and macros that use their arguments, clang 19 built 13,062 of those `master` takes without a word, and none now. Of 673,293 texts in ASCII none is judged otherwise. 169,000 renames change the meaning of one condition, the one that the last plan left; seven leave a file that no longer loads, each of a constant called `not`, `and` or `or`. 76 faults put into the code are each noticed. 8,000 conditions are read in 144 ms, 138 before |
| gate | on each commit | 16731 passed on the first and 16733 on the two after it, 100 % of 21,629 lines and 6,498 branches; ruff, mypy and the Sphinx `dummy` builder clean. The tests on conditions pass under Python 3.12 with gcc 12.2 as well, 1,091 of them |
