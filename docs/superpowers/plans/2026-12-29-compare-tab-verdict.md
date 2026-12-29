# The Compare Tab Says What the Commands Say

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the Compare tab of `ddd gui` never says that a project can replace a baseline where `ddd compare` and `ddd check --baseline` say that it cannot, and never the other way round, but for what it says of a plugin that changed while it runs.

**Architecture:** the three ask one function, `ddd.deliveries.compare_deliveries`, and file what it finds in a bag that grades each finding. The bag of the tab grades by a list of severities made beforehand, which holds the checks of DDD's own comparison and those a plugin flags as comparison checks, and nothing else. It gets a policy that asks every build record for whatever check comes, and takes the strictest answer. The checks that a plugin of the baseline registers are known to the bag through the shared function, for every caller. What a server that goes on running has and a command has not, code that was imported before the plugin changed, is told of the baseline's plugins as it is told of the project's. What is kept of a baseline in memory is watched as the open project is, by the same function, so that a component one of its patterns comes to match counts as it counts there. And the path of a baseline is read from the directory that `ddd gui` was started in, whatever a plugin did to the working directory since.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pytest with the 100 % line and branch gate, ruff, mypy, Sphinx for the pages. No file of the page itself changes.

**Spec:** [`SPEC.md`](../../../SPEC.md) sections 3.11, 4 and 4.1.

## What this answers

The review of the code against the specification, made on 2026-12-25. Section 4.1 says that `ddd compare`, `ddd check --baseline` and the Compare tab give one pair one verdict, since they ask one function. A project has a rule of its own, a warning where a signal loses its description, and is built with `--strict`:

```text
$ ddd compare old.json project.ddd.json --strict
project.ddd.json: error[rules/undescribed]: 'Speed' lost its description
1 error
project.ddd.json cannot replace old.json
```

The tab, on the same pair and with the build record that says `--strict`, answers "This project can replace the baseline", with a warning beneath.

| Case | Before | After |
| --- | --- | --- |
| a plugin's `compare` hook files a check that the plugin does not flag as a comparison check, and a build record grades it by `-W`, or by `--strict` | at its default severity, so that the tab accepts what the commands refuse, or refuses what they accept | as the record grades it |
| the same of a check whose severity is fixed, under `--strict`, of a check of another plugin, and of one of DDD's own that is no comparison check | the same | the same |
| the hook files a check that a plugin of the baseline registers, and no plugin of the project | an error, as for a check nobody knows | as that plugin registers it, which is what the commands have |
| a baseline, given as a description, names a plugin by its path, and the plugin's file is edited while `ddd gui` runs | the old code reads the baseline, and nothing says so | `plugin-changed` among the baseline's findings, an error unless the records say otherwise, until `ddd gui` is restarted or the file has its bytes back |
| a baseline is refused for what a plugin of its own does, and the plugin is mended | refused with the same words until `ddd gui` is restarted | the refusal says that the plugin changed since it was imported |
| a component is saved where a pattern of the baseline's `includes` matches, by a worktree moved to the next release say, and no other file of the baseline changes | the tab goes on answering from the baseline without it, "can replace" where the commands refuse | the baseline is read again |
| a plugin moves the working directory of `ddd gui`, and the baseline is named by a relative path | looked for where the plugin went: unreadable, or another file of that name | looked for in the directory `ddd gui` was started in |

Over 3,200 pairs of deliveries drawn at random, with plugins of every kind and up to three build records, the tab accepts 46 that a command refuses and refuses 8 that the commands accept, and in 193 more it lists a finding at another severity. Over 1,800 more, in each of which a plugin's file is edited while the server runs, it accepts 34 that a command refuses by the edited plugin. And of 1,200 in which files come and go four times under patterns of every shape, it answers 275 wrongly at some point, 24 of them with "can replace" where the commands refuse.

## Global Constraints

- **The worktree** is `.claude/worktrees/unruffled-bose-7dd306`, on `fix/compare-tab-verdict`, cut from `36a1fb8f`, the merge of [#118](https://github.com/Sauci/ddd/pull/118).
- **Python** is the venv of the main checkout, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`, and the Sphinx `dummy` builder under `-W`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Every test is watched failing for its own reason before the code that answers it is written.
- **The two commands say what they say today**, byte for byte: only the tab changes.
- **`ddd gui` alone files `plugin-changed`**, as the specification has it.
- **The answer of `GET /api/compare` keeps its fields**, and a refused baseline stays a `400` that names its file.
- **A plugin's module is imported once per process**, and nothing here imports one again.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

What a user is likely to have that the specification does not name. Each is pinned in the task that owns it.

1. **Two build records of which one is strict and one relaxes the check** (Task 1). Each record is asked by itself, and the strictest answer counts: a record that is strict and grades the check an information, beside one that is not and leaves it a warning, gives a warning and no error.
2. **A baseline that is another checkout with a copy of the plugin** (Task 2). The two files are two modules: an edit of one is told of that one.
3. **A baseline asked for again, whose answer is held in memory** (Task 2). Whether its plugins changed is asked each time, and not when the baseline was read.
4. **A baseline that includes a sub-project with a plugin of its own** (Task 2). It counts as the baseline's.
5. **A baseline that is a dumped dictionary** (Task 2). It runs no plugin, and nothing is said of one.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/deliveries.py` | the checks of the baseline's plugins known to every caller's bag; what a read of a delivery opened, for a caller that asks | 1, 2 |
| `src/ddd/cli.py` | the commands verify a `-W` against those checks, and leave it to the shared function to register them | 1 |
| `src/ddd/gui/compare.py` | the strictest answer of the build records for whatever check; `plugin-changed` for the baseline's plugins, in its findings or in the refusal; the path of a baseline; what is stamped of one | 1, 2, 3, 5 |
| `src/ddd/gui/session.py` | what is watched of a delivery, its patterns' directories and its plugins, and the words of `plugin-changed`, for both sides | 2, 5 |
| `tests/test_compare_deliveries.py`, `tests/test_gui_compare.py`, `tests/test_gui_api.py` | the tests | 1 to 3 |
| `SPEC.md`, `docs/`, `src/ddd/gui/contract.py`, `CHANGELOG.md`, `tests/test_documentation.py` | what a user reads, and its pins | 4 |

## Interfaces Between Tasks

```python
# ddd.gui.compare, Task 1
@dataclass(frozen=True, slots=True)
class _Strictest(SeverityPolicy):
    policies: tuple[SeverityPolicy, ...] = ()
    def resolve(self, check: str, info: CheckInfo | None = None) -> Severity
        # the strictest of what each of `policies` resolves the check to

# ddd.deliveries, Task 1: compare_deliveries registers on `bag` the checks of the baseline's plugins,
# each where nothing on the bag claims the identifier. Task 2:
class Reading:
    refusal: Refusal | None = None
    files: dict[Path, FileRead] = field(default_factory=dict)
        # what each file of a description was read as, whatever came of the read; none for a dump

# ddd.gui.session, Tasks 2 and 5
def words_of_change(names: Sequence[str]) -> str
    # what is said of the plugin files `names`, which changed since the server imported them
def watched_by(descriptions: Iterable[Path], records: Iterable[Path] = ()) -> tuple[tuple[Path, ...], tuple[Path, ...]]
    # what is watched of a delivery beside the files it was read out of, and the plugin files among it
def named_by(project: Path) -> set[Path]
    # what a first read can stamp beforehand: the files the description names, and where its patterns expand

# ddd.gui.compare, Tasks 2 and 3
class Cached:
    file: Path                  # the baseline's own file, resolved
    plugins: tuple[Path, ...]   # the files its descriptions name as plugins by their path
    stamps: dict[Path, tuple[int, int] | None]  # of every file it was read out of, and of all that is watched
def _resolved_baseline(path: Path, root: Path, cache: BaselineCache, relaxed: dict[str, Severity]) -> Cached
```

The finding, on the plugin's file, among the baseline's:

```text
in the baseline: '/work/old/rules.py' changed since ddd gui imported it: a module is imported once per process, so ddd gui runs the old code until it is restarted
```

And a refusal, where a plugin of the baseline changed:

```text
the baseline '/work/old/p.ddd.json' is a description that could not be read: plugin 'rules' failed in its check hook at line 6 of '/work/old/rules.py': RuntimeError: this hook is broken; '/work/old/rules.py' changed since ddd gui imported it: a module is imported once per process, so ddd gui runs the old code until it is restarted
```

---

### Task 1: Every finding graded as the commands grade it

- [ ] **Step 1: The failing tests**, in `tests/test_compare_deliveries.py`, each holding the tab to both commands under the options that the record states, by the verdict and by the severity of the finding: a check that is not flagged, a warning under `--strict`, an error relaxed to a warning, an information made an error, one silenced; a check whose severity is fixed, under `--strict`; a check of another plugin of the project, and one of DDD's own that is no comparison check; a check that only a plugin of the baseline registers. A flagged check beside them as the control. And of two records, one strict that makes the check an information and one that leaves it a warning, for a check that is not flagged.
- [ ] **Step 2: Run them.** Every case but the controls fails, by the verdict or the severity.
- [ ] **Step 3: `_Strictest`** in `ddd.gui.compare`, always used, a project without a record having the default policy alone in it; `_graded` and `_COMPARISON_CHECKS` go. `compare_deliveries` registers the checks of the baseline's plugins, and `_verify_overrides` only verifies.
- [ ] **Step 4: Run them, and the suites of the comparison, the commands and the page.** Commit.

### Task 2: A plugin of the baseline that changed

- [ ] **Step 1: The failing tests**, in `tests/test_gui_compare.py`, over a project beside a checkout with its own copy of a plugin: edited between two asks, it is told on its own file among the baseline's findings, by its whole path, prefixed, an error, counted once in the statements and not among the project's own errors, and the verdict refuses; so it is where the baseline is served from memory, by an edit that keeps the time and the size of the file; with its bytes back, and with the same bytes written again, nothing is told; under one record it is a warning and the verdict accepts, under another nothing, and of two records the stricter counts; a plugin that a sub-project of the baseline names is told, one named as a module and a dump are not; compared with itself, a project whose plugin changed has it on both sides. And a baseline refused for its plugin's hook, and for its plugin's model, says once the plugin is mended that it changed, and before that does not.
- [ ] **Step 2: Run them.** Each fails for want of the finding or of the words.
- [ ] **Step 3: `Reading.files`, `words_of_change`, `Cached.plugins`**, and the finding and the refusal in `ddd.gui.compare`. Both give the whole path of a plugin that changed: nothing beside a refusal says which `__init__.py` it means, and the page has the name alone beside a finding of the baseline. A refusal says why once for all of them. Commit.

### Task 3: The path of a baseline

- [ ] **Step 1: The failing tests:** with a plugin that moves the working directory as it is imported, a relative baseline is the file in the directory `ddd gui` serves, and not one of that name beside the plugin; a `missing-plugin` that the baseline earns is filed on that file; and one that is not there is refused by the path in that directory.
- [ ] **Step 2: The path** joined to the directory served before it is resolved, once, for the read and for the place of a finding. Commit.

### Task 4: What a user reads

- [ ] **Step 1: The pins**, changed first: section 4.1 on how the tab grades and on a plugin of the baseline, section 4 on `plugin-changed`; the guide to `ddd gui`, the pages on the checks, the plugins and the comparison; the contract of `GET /api/compare`.
- [ ] **Step 2: The texts**, and the changelog, whose entries on the tab and on `plugin-changed` are not released yet. Commit.

### Task 5: What a pattern of the baseline comes to match

Found by the independent review of tasks 1 to 4, and older than this work.

- [ ] **Step 1: The failing tests**, in `tests/test_gui_compare.py`: of a baseline held in memory, a component saved where its own pattern matches, one with a `**` in it, and a sub-project's, is read at the next ask, and the verdict is that of `ddd compare`; one saved while the baseline is being read is not missed; and a flat baseline with a pattern is still kept from its first read.
- [ ] **Step 2: `watched_by`**, which the session asks for its own project, asked of the baseline's descriptions, its answer stamped with the files; `named_by` with the directories in it, for the first read. Commit.

### Task 6: Verification

- [ ] **Step 1: The pairs drawn at random**, 10,000 and more, on the last code: the tab and the commands agree, but for the first two cases of *Left open*; and with a plugin's file edited in between, every answer and every refusal tells it; and with files coming and going under patterns, every answer is that of the commands.
- [ ] **Step 2: The example of the review** and its three others, on the page itself, in a browser.
- [ ] **Step 3: The two commands** on the same pairs, before and after: not a byte differs.
- [ ] **Step 4: Each new line ablated**: a test dies.
- [ ] **Step 5: One independent reviewer** over the branch, given the specification and not this plan's conclusions; and again over what its findings changed.
- [ ] **Step 6: The gate**, whole.

## Rulings taken

Each is a choice this work made where neither the specification nor the maintainer had settled it, with what it costs if it is the wrong one.

1. **The strictest answer of the records, whatever the check.** So the tab grades the comparison checks today, and the project's own errors are counted. Cost: a project whose images disagree is refused where one image alone would accept.
2. **A plugin of the baseline is told among the baseline's findings, and graded as the tab grades the comparison's own.** That the server runs old code is the server's doing and not the baseline's, as it is this run's doing where `--no-plugins` skips a plugin of the baseline, which the commands carry over and grade so. Cost: one row more in that list, which held errors alone.
3. **It is told on both sides where both name the file.** So `--no-plugins` tells of a plugin on both, and so a project compared with itself has each of its errors twice. Cost: two rows for one edit, where a project is compared with itself or shares the plugin with its baseline.
4. **A refusal says that a plugin changed whatever the records make of `plugin-changed`.** It is no finding, and it is the one way to learn that the reason may be out of date. Cost: a project that silences the check reads it there.
5. **The checks of the baseline's plugins are registered by the function that all three ask**, and not by the commands on their own. Cost: none known.
6. **A baseline is watched by what the open project is watched by**, the directories its patterns are matched in, each one that a `**` walks included. Cost: those directories are walked once more at each read and looked at at each ask. Over 4,000 of them the first ask takes 0.28 s where it took 0.22 and the next 34 ms where they took 29, over 16,000 it is 0.79 s for 0.51 and 82 ms for 61, and 3,000 components in one directory cost 2 % more. And whatever is made or removed in one of them, a `.git` under a `**` included, has the baseline read again.

## Left open

- **A build record whose `-W` names a check that only a plugin of the baseline registers.** `ddd compare` accepts that option, since the run knows the check. The build that the record is of does not, since the project names no such plugin: `ddd check` ends there with a usage error, and the page files `plugin-invalid`, which counts among the project's own errors. So the tab refuses where `ddd compare` under these options may accept.
- **A hook that reads what the bag holds.** The bag that a plugin's `compare` hook is handed by a command holds the findings of the project and what the baseline carries over as well; the tab's holds those of the comparison. A hook that files where the bag has no error yet, say, answers otherwise. What a plugin may rely on is the bag's `add`.
- **A module that a plugin of the baseline imports, and a plugin named as a module**, are not told, as they are not for the project's own. Nor is such a module imported again where the plugin's own import failed after it: python keeps it, so a package mended in the file beside its `__init__.py` stays refused with the same words, for the project as for the baseline, until `ddd gui` is restarted. The guide says it now, and a test holds it. A loader that forgot the package whole would mend it, for every command and the language server at once.
- **A file that a plugin's hook opens by itself**, a table beside it say, is on no list: an edit of it counts once something else of that project or baseline changes. The guide says it now.
- **A link pointed at another file.** Files are stamped by the path they resolve to, so where a link is on the way to a file that an entry of `includes` or `plugins` names, pointing it elsewhere changes nothing that is looked at, of the baseline or of the project: the page goes on with the old file until something else changes. Not so for what a pattern matches, whose directory changes, nor for a link on the way to the baseline itself. But a link that a pattern matches and that leads nowhere yet is not seen to get its file, and a pattern through a link sees no difference between two directories of one time and size. The guide says it now, but for the last. A repair would look at the path as it is spelled as well, where the two differ, and asks the system once more for each entry at each analysis.
- **A build record written where the last analysis found none** counts once something else of the project changes, as the session has it; and the tab grades by the records of the last analysis. The guide says it now.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
| baseline | 36a1fb8f | `master` after [the plan before this one](2026-12-28-cmake-system-include-directories.md), whose gate is in it: 16430 passed, 100 % |
| 1 | 3c960063 | `_Strictest` asked of every finding, and the checks of the baseline's plugins registered by the function that all three ask. 14 tests |
| 2 | 6c21926a | `Reading.files`, `words_of_change` and `Cached.plugins`, with the finding and the refusal. 16 tests |
| 3 | 196b6d09 | The path of a baseline, for the read and for the place of a finding. 4 tests, with a plugin that moves the working directory as it is imported |
| 4 | bfe6288f | Sections 4 and 4.1, the pages, the contract, the changelog, and their pins |
| tests | e4904e29, 5ca0d0f7, 5a86a278 | What the ablation and the first review asked for: the order of the names in a refusal, whose check counts where both sides register one, the route, a baseline of two plugins, and a plugin written alike on every system |
| 5, review | 1eef0e1c, cf89f0fa, 1f5109c4, a3b0fa82 | The first look of an independent reviewer found ten things. One was a fault older than this work, the component that a pattern of the baseline comes to match, which is Task 5. A refusal named a plugin by its file's name alone, twice the same for two packages. The others were tests, words, and two ways that are left open |
| review | a6d2bfd7, b7d736e1 | The second look, over all of it, found nothing wrong in what the tab answers. Among the findings as well two packages gave two rows that read the same. The guide said of a plugin whose import failed that it needs no restart, which is false where the mistake is in a module it had imported, and it counted two changes that are noticed late where there are more |
| 6 | b7d736e1 | The checks on the last code. **Pairs drawn at random**, the tab beside both commands: 8,000, with one verdict for all three in each, and the same findings where one build record at most grades them; 5,440 more with a plugin's file edited between two asks, where each answer is the commands' or tells the plugin, and each refusal names it; and 7,180 stories in which files come and go four times under patterns, a sub-project's among them, where each answer is the commands'. `master`'s code goes wrong in all three as said at the top. 1,800 pairs that have the first two cases of *Left open* in them show those and nothing else. **The two commands** print the same bytes as `master`'s over 1,500 pairs, 6,000 runs. **The page**: the example above and a component saved on a pattern, in a browser, with `master`'s server and with this one; and 116 of its journeys, those that open a project, watch it and compare. **51 changes** to the new lines, one at a time: a test dies for each but two, one that only looks at files once more and one that only Windows can tell. Of the 54 new tests, 38 fail with `master`'s code. The gate: 16484 passed, 100 % |
