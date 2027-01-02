# No Outdated Finding in the Editor

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** what the editor shows is what a check says now. After a `git pull`, a finding could stay on screen until the server was started again, though the pull had mended what it was about.

**Architecture:** every check is of everything the reader has in front of them, and not of the document that asked for it alone. So nothing has to be kept from one check to the next, and nothing that is kept can be outdated. `Server.refresh` in `ddd.lsp.server` says what a check is of, and `collect` in `ddd.lsp.diagnostics` makes it, as before.

**Tech Stack:** Python 3.12 or later; pytest with the 100 % line and branch gate.

**Spec:** [`SPEC.md`](../../../SPEC.md) section 7.2. What a check is of, and which of two descriptions answers, are said anew there.

## What this answers

A project is *closed* here when none of its documents is open any more. Its findings stay in the list of problems, as `ddd check` would still report them.

| In the editor | Before | After |
| --- | --- | --- |
| a pull mends a closed project, by a file that has no finding itself: the size of a table in another file, a second declaration deleted, the writer that was missing added. A document of another project is open | the finding stays until the server is started again, or a file of that project is opened | it goes |
| a pull breaks a closed project that had nothing to show | nothing is shown until a file of it is opened | the new finding is shown |
| two projects share a component, and each has a finding about it | the component shows the findings of the project checked last | it shows those of both |
| a folder is added to the workspace | a component of the open project gets findings of a project that nobody opened | nothing changes |
| a project is saved without one of its components, and that component is open | the component loses its own findings, until the next save | it keeps what is wrong in the file itself |
| a types file, in a folder beside its project, is opened before the project | `file-kind`: it is no component. It goes or stays by how the two paths sort | the project answers for it, once it is open |

In release 0.11.0 a check took everything else off the screen, so findings were missing there rather than outdated. The rule that mended that, in no release yet, is the one that is replaced here.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/outdated-editor-findings`, cut from `68e3a212`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **A finding that `ddd check` reports is not taken off the screen**, and one that it does not report does not stay there.

## Tasks

- [x] **What a check is of**: `Answer` and `collect()` in `src/ddd/lsp/diagnostics.py`, `Server.refresh()` in `src/ddd/lsp/server.py`, with `_checked()`, `_kept()` for the documents closed since and `_left()` for the projects that an open document is in no longer. `_withdraw_deleted` and the rules on what a check withdraws are gone.
- [x] **What asks for one**: a pull, a change of the folders and the close of a document never saved.
- [x] **The cost**: what was filed is looked up by file in `group_findings()`, and a description by its path as it is in `_read_once()`.
- [x] **The specification, the page on editors and the changelog.**
- [x] **The comparisons** of the progress log, an independent reviewer, and the gate.

## Rulings taken

1. **A check is of everything on screen**: every build, every open document, and each closed project that still has a finding on screen or reads an open document. The other way was one more rule on what a check withdraws. There were three already, and each fault above had passed between them. Cost: a save checks each project on screen, and not the saved file's alone. The progress log has the times.
2. **Of two descriptions in one check, the one that reads the other answers for it**, unless a build names the other or each reads the other. It was so for a project in a folder above another. Now it is so wherever the two lie, since the order of the two in a check decided it otherwise. Cost: what a sub-project says read on its own is not shown beside the outer project, as before.
3. **A closed project with nothing on screen is checked again only when one of its files is reported changed.** So a check costs what is on screen, and not what was opened in the whole session. Cost: a client that reports no file shows what a pull broke there once a file of it is opened.
4. **Where the record of a build is gone, or names another project, each file that the build had a finding on is checked as a file no build claims.** The description that the record named is not asked about. Given another name, a project leaves its old description on the disk, and that one would say again what the build still says. Cost: what was wrong with the project as a whole leaves the screen with its record.
5. **A project that the open document has left is as good as closed.** A pull took the document out of it, or left a conflict in its own file, and it is reported for as long as `ddd check` does. It gives way where a build claims the document now, or a project further up holds it, as it does for a document opened at that moment. Cost: the check that meets this is made twice.
6. **What is off the disk shows nothing, and is asked about again when it is back.** So a branch switched and switched back shows what it showed.
7. **One project that meets a defect of DDD's own does not stop the check of the others.** The files that the message names are then checked alone, and what is on screen of the rest stays, since nothing is known of it.

## Left open

- **Many large projects on screen make a save slow**: ten of 133 components each, all with findings, take 1.2 s. 300 components that no project holds take about a second, and there the time grows with the square of their number. What has not changed since the last check could be kept, if somebody meets this. A project leaves the list with its last finding.
- **A closed project that a pull renames** leaves the screen while a document of another project is open: the new name is a description that nobody has opened. With no document open it is checked, as is every description that changed.
- **A file that a pull adds to a closed project with nothing on screen** is not noticed, since the last check of the project did not read it. What is wrong with it is shown once a file of the project is opened, as before.
- **A closed project that another one on screen includes** says nothing of its own, and is forgotten. Where the other drops it later, its findings are back once a file of it is opened, as before.
- **A project that a build took the open document from** leaves the screen, and with it what was wrong in its other files (ruling 5).
- **A record that changes while nothing is open and nothing is on screen** asks for no check, as before.
- **A component with a file link to it in a folder above** is taken for a project that holds it, and then told that nobody writes what it reads. It was so before. Seen on the way, and not part of this.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 68e3a212 | the merge of [the plan before this one](2027-01-01-seven-small-faults.md), whose gate is in it: 17877 passed, 100 % |
| the change | the first commit | 70 cases more. 54 cases, the changed ones among them, fail with the code and the texts of `68e3a212`: 35 by what is on screen, 13 by the texts, and six since they ask about what is new. The others hold what was right already, or the new rule's own limits. Of 67 parts taken out of the change one at a time, each is noticed by a test |
| random sessions | in the first commit | 7,627 sessions of an editor drawn at random, 112,832 messages and changes on disk in them: after each, what is on screen is what a plain second writing of the rule says, which reads each project with `ddd check`'s own analysis. And 7,631 sessions of a reviewer's, with links, plugins, capitals and branches in them: after each of 72,002 checks, every finding on screen is one that the files give as they are at that moment. The code before fails the first within six sessions in each of three runs, and the second 497 times in 2,050 sessions |
| the cost of a save | in the first commit | one project of 13 components 13 ms before and after, one of 133 components 129 ms before and after. 50 open documents of it: 148 ms and 167 ms. Three projects of 133 components, each with a finding: 132 ms and 365 ms; ten of 33: 32 ms and 303 ms; ten of 133: 131 ms and 1218 ms. Components of no project, each with a finding: 100 of them 20 ms and 271 ms, 300 of them 59 ms and 1068 ms |
| gate | each commit | 17947 passed, 100 % of 22246 statements and 6706 branches; ruff, the format, mypy and Sphinx clean |
| review | the first commit | an independent reviewer read its first form: ten points. Five were faults that the code before did not have: a project lost its findings once the open document had left it, or once its own file held a conflict; one that was off the disk for a single check was forgotten; one that met a defect, or lay in a folder that may not be read, stopped every check; a record that names another project left the findings of the first beside its own; a project that a plugin stops lost its other findings beside another open file. A sixth took a finding off the screen for one check where a file has two spellings. All are mended, each by a test that was seen failing. A seventh was a sentence of the specification, corrected. The other three are in *Left open*: the time of many components without a project, and two that were so before |
