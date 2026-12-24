# Table Conversion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A description states a table of raw and physical values as a conversion, the a2l carries it as a `COMPU_TAB`, and every check and consumer of a conversion reads it.

**Architecture:** `TableConversion` joins the tagged union of `ddd.models.conversion`. It answers `to_physical` like the others, except that the answer may be `None`, and mypy leads to every caller that has to handle it. The analysis checks a table where it checks an enum, plus one rule of its own, `table-not-invertible`. The a2l builder writes one `COMPU_TAB` per method. `ddd gui` reads no table: it withholds the physical view and says so.

**Tech Stack:** Python 3.12+ (the venv is 3.14), pydantic 2, Jinja2, pytest with the 100 % line and branch gate, ruff, mypy; React, TypeScript, Vitest, Ladle and Playwright for the page.

**Spec:** [`docs/superpowers/specs/2026-12-24-table-conversion-design.md`](../specs/2026-12-24-table-conversion-design.md), cited below as "the design". Where this plan departs from it, the departure is a row of *Rulings taken*.

## Global Constraints

- **The worktree** is `/home/sauci/Documents/Github/ddd/.claude/worktrees/unruffled-bose-7dd306`, on `feature/table-conversion`, cut from `origin/master` at `e0ba93d1`. The main checkout and the other worktrees are not touched.
- **Python** is `/home/sauci/Documents/Github/ddd/.venv/bin/python`, `$PY/python` below. Its `ddd` is the main checkout's, so a command outside pytest needs `PYTHONPATH=src`.
- **Gates:** `$PY/python -m pytest` at 100 % line and branch, `$PY/ruff check .`, `$PY/ruff format --check .`, bare `$PY/mypy`; in `gui/`: `npm run schemas`, `typecheck`, `lint`, `test`, `build`, `e2e`. Never add `-q` to pytest. One suite at a time, one agent at a time.
- **No `pragma: no cover`, no skips, no xfails.** Python 3.12 syntax and stdlib only. The tests also run on Windows.
- **A finding or a refusal is asserted whole, with `==`.** Each new data value (a word of a sentence, a set member, an operand) is ablated in a scratch worktree under `build/`, with `__pycache__` cleared, and a named test has to die.
- **`examples/demo` is not changed.** The documentation shows a table in a project of its own.
- **The ASAM and ASAP2 texts are licensed:** cite the section number, in our own words.
- **Commits:** a lowercase imperative subject on one line, a body saying why, the trailer `Co-Authored-By: Claude Code <noreply@anthropic.com>`, through `git commit -F - <<'EOF'`.

## Review Focus

Inputs a user is likely to have that the design's own rules do not name. Each is pinned in the task that owns it.

1. **A table copied from an a2l with its raw values as floats**, `[1024.0, 25]`, on a `uint16` (Task 2). `init-invalid` says the inputs are written as fractional numbers and the datatype holds whole ones, as it says of an init, once and not once per point.
2. **A table copied with its raw values falling** (Task 1). Refused naming the first pair that does not rise, so the reader knows to reverse the list.
3. **One scalar type under a table that rises and falls, named by a measurement and by a parameter** (Task 2). One finding, at the parameter's declaration, with a note to the type.
4. **`60` in one component and `60.0` in the other** (Tasks 1, 2 and 4). One table: no `definition-mismatch`, one value in `ddd gui`'s panel, no `changed-interface` against a dictionary read back.
5. **A long table on a large array** (Task 1). A reading looks a raw value up by bisection, so an init of a hundred thousand elements under a table of 65,535 points is checked in seconds.

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `src/ddd/models/common.py` | `StatedNumber`, a number no text and no truth value spells | 1 |
| `src/ddd/models/conversion.py`, `models/__init__.py` | `TableConversion`, inference, reading, range, identity | 1 |
| `src/ddd/models/objects.py`, `models/types.py` | the rule on the datatype, in the enum's three places | 1 |
| `src/ddd/value_identity.py` | one text for `60` and `60.0` | 1 |
| `schemas/*.json`, `docs/data_contracts.rst` | the published contract | 1 |
| `src/ddd/analysis.py`, `src/ddd/diagnostics.py` | the checks of the design's section 5 | 2 |
| `src/ddd/backends/a2l/model.py`, `templates/project.a2l.jinja`, `src/ddd/models/a2l_keywords.py` | the records | 3 |
| `src/ddd/compare.py`, `src/ddd/ir.py` | where two tables part; format 11 | 4 |
| `src/ddd/backends/c/model.py`, `src/ddd/lsp/hover.py` | the view, the hover | 5 |
| `gui/src/lib/objectValues.ts`, `valuePlot.ts`, `variableKeys.ts`, `gui/src/components/ValuesGridView.tsx`, `gui/src/screens/ValuesPage.tsx` | the phrase, the sentence, the withheld choice | 6 |
| `SPEC.md`, `docs/`, `README.md`, `CHANGELOG.md` | the documentation | with the task that changes the behaviour; the rest in 7 |

## Interfaces Between Tasks

```python
# Task 1 - ddd.models.common
StatedNumber   # Annotated int | float, both strict, finite, a whole one within 64 bits

# Task 1 - ddd.models.conversion, exported from ddd.models
class TableConversion(_Frozen):
    kind: Literal["table"] = "table"
    interpolate: bool                                    # strict, required
    points: tuple[tuple[StatedNumber, StatedNumber], ...]  # 1 .. 65535, raw values strictly rising
    default: StatedNumber | None = None
    def covers(self, raw: float) -> bool: ...            # whether the points give raw a reading
    def to_physical(self, raw: float) -> float | None: ...  # the reading, else the default
    def describe(self) -> str: ...                       # "table(4 points, interpolate=true, default=-40)"
    def ambiguous_points(self) -> tuple[int, int] | None: ...
        # the two points whose outputs keep a physical value from naming one raw value, or None

# Task 1 - ddd.models.objects
def refuse_listed_values_on_non_integer(datatype, conversion) -> None  # was refuse_enum_on_non_integer

# Task 2 - ddd.compare, beside the other clauses two reports share
def where_the_tables_part(reference: Conversion | None, other: Conversion | None) -> str | None
    # "first differs at points[2]: [2048, 60] != [2048, 61]"; None unless both are tables that
    # differ in a point both have

# Task 3 - ddd.backends.a2l.model
@dataclass(frozen=True, slots=True)
class CompuTabView:
    name: str; description: str; conversion_type: str
    points: tuple[tuple[str, str], ...]; default: str | None
CompuMethodView.table: str = ""                          # the CompuTabView's name, "" for none
ProjectView.compu_tabs: tuple[CompuTabView, ...]

# Task 5 - ddd.backends.c.model.ConversionView
interpolate: bool | None = None; points: tuple[tuple[float, float], ...] = (); default: float | None = None
```

```ts
// Task 6 - gui/src/lib/objectValues.ts
export function rawOnlyNote(reply: ValuesReply): string | null  // the sentence, or null where the page reads the object
```

---

### Task 1: The model

**Files:** modify `src/ddd/models/common.py`, `conversion.py`, `objects.py`, `types.py`, `schema.py`, `__init__.py`, `src/ddd/value_identity.py`, `src/ddd/variable_keys.py` (a docstring counting the kinds), `docs/data_contracts.rst`, `schemas/*.json`. Test: `tests/test_models.py`, `tests/test_types.py`, `tests/test_variable_keys.py`, `tests/test_schema.py`.

- [ ] **Step 1: Write the failing tests** in a new class `TestATableConversion` of `tests/test_models.py`, over `CURVE = {"interpolate": True, "default": -40, "points": [[0, -40], [1024, 25], [2048, 60], [4095, 150]]}`:
  - the kind is inferred from `points` alone and from `interpolate` alone; `interpolate` and `points` are each required;
  - the refusals, each as the loader words it and at its pointer: one interpolated point, `a conversion table that interpolates needs at least two points`; raw values that do not rise, `the raw values of a conversion table must rise strictly: [1] is 1024 and [2] is 512`, for a fall and for a repeat; a quoted number, a truth value, an infinity, a whole number past 64 bits, a triple, no point at all, 65,536 points;
  - `to_physical` at a point (the number as written, an `int` staying one), between two points, below the first and above the last with a default and without; without interpolation, between two points; `covers` beside each;
  - the exact line: points `[0, -0.1], [8, 0.7]` read `0.0` at 1;
  - `physical_range` is the span of the outputs in whole numbers where they are whole, the default left out;
  - `describe()` of a table of one point, of four, with a default and without;
  - `conversion_identity` equal for `60` and `60.0`, different for a changed point, default or `interpolate`; `same_value` one text for the first pair and two for the others;
  - `raw_reading` at a point, by the default, and `None` where the table has none;
  - `ambiguous_points`: a rise, a fall, a rise then a fall, two equal neighbours; without interpolation, any two equal outputs, and none for an unordered table of distinct ones;
  - a table of 65,535 points reads 100,000 raw values in under two seconds.
- [ ] **Step 2: Write the failing tests of the datatype rule** beside the enum's: a definition, a member and a scalar type under a table without interpolation on `float32` are refused with `a conversion table without interpolation requires an integer datatype, got 'float32'`; `boolean` too; an interpolating one is taken on `float32`.
- [ ] **Step 3: Run them**, `$PY/python -m pytest tests/test_models.py tests/test_types.py --no-cov`; they fail on the missing name.
- [ ] **Step 4: Implement** the interfaces above. The line is `Fraction` arithmetic on the shortest decimal of each number, rounded once by `float()`; the lookup is `bisect_right` with a key. `reads_outside` answers `False` for a raw value with no reading, which the check tells apart first.
- [ ] **Step 5: Regenerate the schemas**, `PYTHONPATH=src $PY/python -m ddd schema all -o schemas`, and read the diff: one new entry of the union wherever a conversion is published.
- [ ] **Step 6: Run the two test modules, `tests/test_schema.py`, `tests/test_variable_keys.py` and mypy**, then commit: `state a conversion as a table of points`.

### Task 2: The checks

**Files:** modify `src/ddd/analysis.py`, `src/ddd/diagnostics.py`, `SPEC.md` (section 4), `docs/consistency_checks.rst`. Test: `tests/test_analysis.py`, `tests/test_types.py`, `tests/test_a2l_names.py`'s neighbours for a structure.

- [ ] **Step 1: Write the failing tests** in a new class `TestATable` of `tests/test_analysis.py`, one per row, each asserting severity, message, location and notes:

| Case | Finding |
| --- | --- |
| input 70000 on `uint16`; inputs 4 and 5 on a member of 2 bits; the same on a scalar type nobody names | `init-invalid`: `raw value(s) 70000 of the conversion table do not fit into uint16`, at the conversion |
| inputs `1024.0`, `2048.5` on `uint16` | `init-invalid`: `raw value(s) 1024.0, 2048.5 of the conversion table are written as fractional numbers, but uint16 holds whole ones` |
| input `1e-50` on `float32` | `init-invalid`: `raw value(s) 1e-50 of the conversion table round to zero in float32` |
| ten inputs too large | the first five, then `and 5 others` |
| `limits` a hair past the outputs, `150.0000000001` | `limits-out-of-range`, held exactly |
| init past the points, no default, and with one | `init-outside-limits`: `init value 5000 is outside the points of its conversion table, 0 to 4095, and the table states no default for it`; `…, so a calibration tool shows the default -40 for it`; a note at the conversion, `the table is stated here` |
| init that is no point, without interpolation | `init value 3 is no point of its conversion table, and the table states no default for it` |
| init covered, outside stated limits | `init-outside-limits` as for any conversion, with the reading beside the value |
| a parameter whose table rises then falls | `table-not-invertible`: `a calibration tool cannot turn a value entered for 'TempA' back into one raw value: the physical values of its conversion table must rise or fall throughout, and points[2] states 60 before points[3] states 50` |
| the same without interpolation, a repeated output | `…: the physical values of its conversion table must differ, and points[1] and points[3] both state 60` |
| the same on a measurement, on an object kept out of the a2l, on an input whose producer is elsewhere | nothing; one finding at the producer |
| the same on a member of a parameter-kind structure, in an array of it | one finding per variable and member, naming the paths |
| the same fixed by a scalar type a measurement and a parameter name | one, at the parameter's declaration, with a note `the table is fixed here, by the type 'Temp_t'` |
| two components, `60` against `61` in one point; `60` against `60.0` | `definition-mismatch` with `(first differs at points[2]: …)`; nothing |

- [ ] **Step 2: Run them**; they fail for want of the findings and of the id.
- [ ] **Step 3: Register** `table-not-invertible`, an error, `overridable=True`: "a calibration object's table gives one physical value for several raw ones, so a tool cannot turn a typed value back into raw". Extend the texts of `init-invalid` and `init-outside-limits`.
- [ ] **Step 4: Implement.** `_check_table_fits(conversion, storage, location)` is called where `_check_enum_fits` is. `_flatten`'s `unsigned` becomes a small dataclass that also collects the ambiguous tables of a member. The init's uncovered values are reported before its values outside the limits, and the check no longer returns early for a table nobody states limits for.
- [ ] **Step 5: Document** the id in `SPEC.md` section 4 and `docs/consistency_checks.rst`, with a transcript.
- [ ] **Step 6: Run** `tests/test_analysis.py`, `tests/test_types.py`, `tests/test_a2l_names.py`, `tests/test_documentation.py`, and commit: `check a table against its storage and what a tool needs of it`.

### Task 3: The records

**Files:** modify `src/ddd/backends/a2l/model.py`, `templates/project.a2l.jinja`, `src/ddd/models/a2l_keywords.py`, `SPEC.md` (section 5.2), `docs/a2l.rst`. Test: `tests/test_a2l.py`, `tests/test_a2l_names.py`, `tests/a2l_reader.py`.

- [ ] **Step 1: Write the failing tests** in a new class `TestTables` of `tests/test_a2l.py`: the two records of the design's section 6, whole; `TAB_NOINTP`; no default line where none is stated; `%8.0` for a table without interpolation whose outputs and default are whole, `%8.3` where one is not or the table interpolates; two objects sharing one method and one table; a second table of the same unit, `CM_TAB_DEGC_2` with `CTAB_DEGC_2`; no unit, `CM_TAB_NONE`; `60` and `60.0` sharing one; the order `COMPU_VTAB`, `COMPU_TAB`, `COMPU_METHOD`; a unit past 128 characters leaving both names within the cap. In `tests/test_a2l_names.py`: `DEFAULT_VALUE_NUMERIC` is refused as a variable's name.
- [ ] **Step 2: Run them**; they fail.
- [ ] **Step 3: Implement.** The table's name is the method's with `CM_TAB_` replaced by `CTAB_`. Teach `tests/a2l_reader.py` the block if it does not read one.
- [ ] **Step 4: Document** section 5.2 and `docs/a2l.rst`. Run both test modules and commit: `write a table conversion as a COMPU_TAB`.

### Task 4: Deliveries and the dictionary

**Files:** modify `src/ddd/compare.py`, `src/ddd/ir.py`, `SPEC.md` (sections on `changed-interface` and 5.3), `docs/data_dictionary.rst`. Test: `tests/test_compare.py`, `tests/test_dictionary_round_trip.py`, `tests/test_models.py`.

- [ ] **Step 1: Write the failing tests:** a changed point is `changed-interface` with the clause that names it; a point added says the two counts; `interpolate` or the default changed shows in the spelling; the same table compares clean against a dictionary written and read back, `60` against `60.0` too; a member's table likewise; a dictionary with a table round-trips, and its `format` is 11; a format 10 dictionary reads back.
- [ ] **Step 2: Run them**, implement (`ComparedField.detail` of the conversion is `where_the_tables_part`), and add the paragraph of format 11.
- [ ] **Step 3: Update** every transcript and page that states format 10, run the test modules above with `tests/test_transcripts.py`, and commit: `tell where two tables part, and dump one as format 11`.

### Task 5: The template view and the hover

**Files:** modify `src/ddd/backends/c/model.py`, `src/ddd/lsp/hover.py`, `docs/templates.rst`. Test: `tests/test_backends.py`, `tests/test_lsp.py`, `tests/test_generation.py`.

- [ ] **Step 1: Write the failing tests:** the view of a table holds its points, `interpolate` and `default`, and a table of an object generates the same c as an identity does; the hover says `table(4 points, …)` and a line ``**Points**: `0` -40 · `1024` 25 · …`` capped at 12 with `… N more`; derived limits read `the full range of the table`; the drawing takes the readings; an init with an element the table does not cover draws nothing rather than ending the session; an axis under a table gives its span, and none where a breakpoint has no reading.
- [ ] **Step 2: Run them, implement, document the view**, and commit: `give templates and the hover the points of a table`.

### Task 6: The page

**Files:** modify the files of the table above. Test: the `*.test.ts` beside each, `gui/src/components/ValuesGridView.stories.tsx`, `gui/src/stories/fixtures.ts`, `gui/e2e/values.spec.ts`.

- [ ] **Step 1: Write the failing tests:** `shortValue("conversion", …)` of a table says `table, 4 points`, with the kind left out too, and `table, 1 point`; `rawOnlyNote` is null for the other kinds, and names the object, else the axis, under a table; the plot of such an object has no limit lines.
- [ ] **Step 2: Implement.** Where the note stands, the choice between physical and raw is not drawn, the note is, and the page passes `physical` as false whatever the reader last chose.
- [ ] **Step 3: Add** two stories, an object under a table and one against an axis under a table, and a journey that opens such an object, sees no choice, reads the raw counts and writes one.
- [ ] **Step 4: Run the page's gate** and commit: `show the values under a table as the raw counts they are`.

### Task 7: The rest of the documentation

- [ ] **Step 1:** `docs/file_formats/conversions.rst`: the fifth kind in the opening block, the inference, a section `table` with its keys, its readings, its records and its checks, over a project of its own; the limits; the method shared per table.
- [ ] **Step 2:** `SPEC.md` section 3.4, the rows of `conversion`, `limits` and `init`, section 5.1; the pages that count or list the kinds (`grep -rn "four kinds\|identity, linear"` over `docs`, `README.md`, `src`); `CHANGELOG.md`; the row of `docs/superpowers/README.md`.
- [ ] **Step 3:** Run `tests/test_documentation.py` and `tests/test_transcripts.py`, build the documentation where the tools are present, and commit: `document table conversions`.

### Task 8: The whole branch

- [ ] **Step 1:** The whole gate, the page's gate, and the ablations of every task.
- [ ] **Step 2:** Run the real commands over a project with tables: `check`, `list`, `generate all`, `dump`, `compare`, and open its values in `ddd gui`.
- [ ] **Step 3:** One fresh reviewer on the whole branch against the design, then the fixes.
- [ ] **Step 4:** The reference pictures of the new stories, looked at one by one.

## Rulings taken

| # | Where | Ruling |
| --- | --- | --- |

## Left open

Kept as the work goes.

## Progress log

| Task | Commit | State |
| --- | --- | --- |
